#!/usr/bin/env bash
# Deploy the digital twin to AWS.
#
#   ./deploy/aws/deploy.sh up       create everything (safe to re-run)
#   ./deploy/aws/deploy.sh update   push new images and restart the containers
#   ./deploy/aws/deploy.sh status   show the dashboard URL and instance state
#   ./deploy/aws/deploy.sh destroy  delete everything this script created
#
# Services: Amazon ECR (images), AWS IoT Core (MQTT with X.509 certificates),
# SSM Parameter Store (secrets), IAM (instance role), EC2 Graviton (runs the containers),
# Systems Manager (remote management, so no SSH port is opened).
set -euo pipefail

REGION="${AWS_REGION:-eu-central-1}"
NAME=digital-twin
INSTANCE_TYPE="${INSTANCE_TYPE:-t4g.small}"
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
export AWS_REGION="$REGION" AWS_PAGER=""

ACCOUNT="$(aws sts get-caller-identity --query Account --output text)"
REGISTRY="$ACCOUNT.dkr.ecr.$REGION.amazonaws.com"

say() { printf '\n==> %s\n' "$*"; }
thing_name() { if [ "$1" = simulator ]; then echo factory-simulator; else echo twin-backend; fi; }
param_exists() { aws ssm get-parameter --name "/$NAME/$1" >/dev/null 2>&1; }
put_secret() { aws ssm put-parameter --name "/$NAME/$1" --type SecureString --value "$2" --overwrite >/dev/null; }
instance_id() {
  aws ec2 describe-instances --filters "Name=tag:Name,Values=$NAME" \
    "Name=instance-state-name,Values=pending,running,stopping,stopped" \
    --query 'Reservations[].Instances[].InstanceId' --output text
}

push_images() {
  say "Pushing images to Amazon ECR ($REGISTRY)"
  for repo in backend simulator; do
    aws ecr describe-repositories --repository-names "$NAME-$repo" >/dev/null 2>&1 ||
      aws ecr create-repository --repository-name "$NAME-$repo" \
        --image-scanning-configuration scanOnPush=true >/dev/null
  done
  aws ecr get-login-password | docker login --username AWS --password-stdin "$REGISTRY"
  (cd "$ROOT" && docker-compose build backend simulator)
  for repo in backend simulator; do
    docker tag "$NAME-$repo:latest" "$REGISTRY/$NAME-$repo:latest"
    docker push "$REGISTRY/$NAME-$repo:latest"
  done
}

setup_iot() {
  say "Setting up AWS IoT Core things, certificates and policies"
  local topic="arn:aws:iot:$REGION:$ACCOUNT:topic/factory/motors"
  local filter="arn:aws:iot:$REGION:$ACCOUNT:topicfilter/factory/motors"
  local client="arn:aws:iot:$REGION:$ACCOUNT:client"
  # Least privilege: each side may only publish what it sends and subscribe to what it receives.
  local sim_policy backend_policy
  sim_policy=$(cat <<EOF
{"Version":"2012-10-17","Statement":[
 {"Effect":"Allow","Action":"iot:Connect","Resource":"$client/factory-simulator"},
 {"Effect":"Allow","Action":"iot:Publish","Resource":"$topic/*/telemetry"},
 {"Effect":"Allow","Action":"iot:Subscribe","Resource":"$filter/+/commands"},
 {"Effect":"Allow","Action":"iot:Receive","Resource":"$topic/*/commands"}]}
EOF
)
  backend_policy=$(cat <<EOF
{"Version":"2012-10-17","Statement":[
 {"Effect":"Allow","Action":"iot:Connect","Resource":"$client/twin-backend"},
 {"Effect":"Allow","Action":"iot:Subscribe","Resource":"$filter/+/telemetry"},
 {"Effect":"Allow","Action":"iot:Receive","Resource":"$topic/*/telemetry"},
 {"Effect":"Allow","Action":"iot:Publish","Resource":"$topic/*/commands"}]}
EOF
)
  for role in simulator backend; do
    local thing policy="$NAME-$role" document
    thing=$(thing_name "$role")
    if [ "$role" = simulator ]; then document="$sim_policy"; else document="$backend_policy"; fi
    aws iot describe-thing --thing-name "$thing" >/dev/null 2>&1 || aws iot create-thing --thing-name "$thing" >/dev/null
    aws iot get-policy --policy-name "$policy" >/dev/null 2>&1 ||
      aws iot create-policy --policy-name "$policy" --policy-document "$document" >/dev/null
    if ! param_exists "$role/cert"; then
      local out; out=$(mktemp -d)
      local arn
      arn=$(aws iot create-keys-and-certificate --set-as-active \
        --certificate-pem-outfile "$out/cert.pem" --private-key-outfile "$out/key.pem" \
        --query certificateArn --output text)
      aws iot attach-policy --policy-name "$policy" --target "$arn"
      aws iot attach-thing-principal --thing-name "$thing" --principal "$arn"
      put_secret "$role/cert" "$(cat "$out/cert.pem")"
      put_secret "$role/key" "$(cat "$out/key.pem")"
      aws ssm put-parameter --name "/$NAME/$role/cert-arn" --type String --value "$arn" --overwrite >/dev/null
      rm -rf "$out"
    fi
  done
  param_exists ca || aws ssm put-parameter --name "/$NAME/ca" --type String \
    --value "$(curl -fsSL https://www.amazontrust.com/repository/AmazonRootCA1.pem)" >/dev/null
  for s in influx-token influx-password control-token; do
    param_exists "$s" || put_secret "$s" "$(openssl rand -hex 24)"
  done
}

setup_role() {
  say "Creating the EC2 instance role"
  if ! aws iam get-role --role-name "$NAME-ec2" >/dev/null 2>&1; then
    aws iam create-role --role-name "$NAME-ec2" --assume-role-policy-document \
      '{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Principal":{"Service":"ec2.amazonaws.com"},"Action":"sts:AssumeRole"}]}' >/dev/null
    aws iam attach-role-policy --role-name "$NAME-ec2" --policy-arn arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore
    aws iam attach-role-policy --role-name "$NAME-ec2" --policy-arn arn:aws:iam::aws:policy/AmazonEC2ContainerRegistryReadOnly
    aws iam put-role-policy --role-name "$NAME-ec2" --policy-name read-twin-secrets --policy-document \
      "{\"Version\":\"2012-10-17\",\"Statement\":[{\"Effect\":\"Allow\",\"Action\":[\"ssm:GetParameter\",\"ssm:GetParameters\"],\"Resource\":\"arn:aws:ssm:$REGION:$ACCOUNT:parameter/$NAME/*\"}]}"
    aws iam create-instance-profile --instance-profile-name "$NAME-ec2" >/dev/null
    aws iam add-role-to-instance-profile --instance-profile-name "$NAME-ec2" --role-name "$NAME-ec2"
    sleep 10  # IAM is eventually consistent; EC2 rejects a brand-new profile for a few seconds
  fi
}

launch_instance() {
  if [ -n "$(instance_id)" ]; then
    say "Instance already exists: $(instance_id)"
    return
  fi
  say "Launching the EC2 instance ($INSTANCE_TYPE, Amazon Linux 2023, arm64)"
  local vpc sg ami endpoint userdata
  vpc=$(aws ec2 describe-vpcs --filters Name=is-default,Values=true --query 'Vpcs[0].VpcId' --output text)
  sg=$(aws ec2 describe-security-groups --filters "Name=group-name,Values=$NAME-web" "Name=vpc-id,Values=$vpc" \
    --query 'SecurityGroups[0].GroupId' --output text)
  if [ "$sg" = "None" ]; then
    sg=$(aws ec2 create-security-group --group-name "$NAME-web" --vpc-id "$vpc" \
      --description "Digital twin dashboard (HTTP only, no SSH)" --query GroupId --output text)
    aws ec2 authorize-security-group-ingress --group-id "$sg" --ip-permissions \
      'IpProtocol=tcp,FromPort=80,ToPort=80,IpRanges=[{CidrIp=0.0.0.0/0}],Ipv6Ranges=[{CidrIpv6=::/0}]' >/dev/null
  fi
  ami=$(aws ssm get-parameter --name /aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-arm64 \
    --query Parameter.Value --output text)
  endpoint=$(aws iot describe-endpoint --endpoint-type iot:Data-ATS --query endpointAddress --output text)
  userdata=$(mktemp)
  python3 - "$HERE/bootstrap.sh" "$HERE/docker-compose.aws.yml" "$userdata" "$REGION" "$REGISTRY" "$endpoint" <<'PY'
import sys
boot, compose, out, region, registry, endpoint = sys.argv[1:]
text = open(boot).read()
for key, value in {"__REGION__": region, "__REGISTRY__": registry, "__IOT_ENDPOINT__": endpoint,
                   "__COMPOSE__": open(compose).read().rstrip("\n")}.items():
    text = text.replace(key, value)
open(out, "w").write(text)
PY
  aws ec2 run-instances --image-id "$ami" --instance-type "$INSTANCE_TYPE" \
    --iam-instance-profile Name="$NAME-ec2" --security-group-ids "$sg" \
    --user-data "file://$userdata" \
    --metadata-options HttpTokens=required,HttpEndpoint=enabled \
    --block-device-mappings 'DeviceName=/dev/xvda,Ebs={VolumeSize=20,VolumeType=gp3,Encrypted=true}' \
    --tag-specifications "ResourceType=instance,Tags=[{Key=Name,Value=$NAME}]" \
    --query 'Instances[0].InstanceId' --output text
  rm -f "$userdata"
}

status() {
  local id; id=$(instance_id)
  if [ -z "$id" ]; then echo "No instance."; return; fi
  aws ec2 describe-instances --instance-ids "$id" \
    --query 'Reservations[0].Instances[0].[InstanceId,State.Name,PublicDnsName]' --output text
  local dns; dns=$(aws ec2 describe-instances --instance-ids "$id" \
    --query 'Reservations[0].Instances[0].PublicDnsName' --output text)
  echo "Dashboard (view-only):  http://$dns/"
  echo "Presenter link:         http://$dns/?control=<run: $0 control-key>"
}

update() {
  push_images
  say "Rolling out the new images on the instance"
  aws ssm send-command --instance-ids "$(instance_id)" --document-name AWS-RunShellScript \
    --parameters 'commands=["/opt/twin/update.sh"]' --query Command.CommandId --output text
}

destroy() {
  say "Deleting everything created by this script"
  local id; id=$(instance_id)
  if [ -n "$id" ]; then
    aws ec2 terminate-instances --instance-ids $id >/dev/null
    aws ec2 wait instance-terminated --instance-ids $id
  fi
  aws ec2 delete-security-group --group-name "$NAME-web" 2>/dev/null || true
  for role in simulator backend; do
    local thing; thing=$(thing_name "$role")
    local arn; arn=$(aws ssm get-parameter --name "/$NAME/$role/cert-arn" --query Parameter.Value --output text 2>/dev/null || true)
    if [ -n "$arn" ]; then
      aws iot detach-thing-principal --thing-name "$thing" --principal "$arn" || true
      aws iot detach-policy --policy-name "$NAME-$role" --target "$arn" || true
      aws iot update-certificate --certificate-id "${arn##*/}" --new-status INACTIVE || true
      aws iot delete-certificate --certificate-id "${arn##*/}" || true
    fi
    aws iot delete-thing --thing-name "$thing" 2>/dev/null || true
    aws iot delete-policy --policy-name "$NAME-$role" 2>/dev/null || true
  done
  local names; names=$(aws ssm get-parameters-by-path --path "/$NAME" --recursive --query 'Parameters[].Name' --output text)
  [ -n "$names" ] && aws ssm delete-parameters --names $names >/dev/null
  aws iam remove-role-from-instance-profile --instance-profile-name "$NAME-ec2" --role-name "$NAME-ec2" 2>/dev/null || true
  aws iam delete-instance-profile --instance-profile-name "$NAME-ec2" 2>/dev/null || true
  aws iam delete-role-policy --role-name "$NAME-ec2" --policy-name read-twin-secrets 2>/dev/null || true
  for p in AmazonSSMManagedInstanceCore AmazonEC2ContainerRegistryReadOnly; do
    aws iam detach-role-policy --role-name "$NAME-ec2" --policy-arn "arn:aws:iam::aws:policy/$p" 2>/dev/null || true
  done
  aws iam delete-role --role-name "$NAME-ec2" 2>/dev/null || true
  for repo in backend simulator; do
    aws ecr delete-repository --repository-name "$NAME-$repo" --force >/dev/null 2>&1 || true
  done
  echo "Done."
}

case "${1:-}" in
  up) push_images; setup_iot; setup_role; launch_instance; status
      echo "First boot takes about 3 minutes (installing Docker, pulling images)." ;;
  update) update ;;
  status) status ;;
  control-key) aws ssm get-parameter --name "/$NAME/control-token" --with-decryption --query Parameter.Value --output text ;;
  destroy) destroy ;;
  *) sed -n '2,8p' "$0"; exit 1 ;;
esac
