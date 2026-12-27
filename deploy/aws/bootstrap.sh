#!/bin/bash
# EC2 user data (first boot): install Docker, fetch secrets from SSM Parameter Store, start the twin.
# deploy.sh fills in the __PLACEHOLDERS__ before launching the instance.
set -euxo pipefail
exec > /var/log/twin-bootstrap.log 2>&1

REGION=__REGION__
REGISTRY=__REGISTRY__
IOT_ENDPOINT=__IOT_ENDPOINT__
COMPOSE_VERSION=v2.32.1

dnf install -y docker
mkdir -p /usr/local/lib/docker/cli-plugins
curl -fsSL "https://github.com/docker/compose/releases/download/${COMPOSE_VERSION}/docker-compose-linux-aarch64" \
  -o /usr/local/lib/docker/cli-plugins/docker-compose
chmod +x /usr/local/lib/docker/cli-plugins/docker-compose
systemctl enable --now docker

param() {
  aws ssm get-parameter --region "$REGION" --with-decryption --name "/digital-twin/$1" \
    --query Parameter.Value --output text
}

mkdir -p /opt/twin/certs/backend /opt/twin/certs/simulator
for thing in backend simulator; do
  param ca > "/opt/twin/certs/$thing/ca.pem"
  param "$thing/cert" > "/opt/twin/certs/$thing/cert.pem"
  param "$thing/key" > "/opt/twin/certs/$thing/key.pem"
done
chmod 600 /opt/twin/certs/*/key.pem

umask 077
cat > /opt/twin/.env <<EOF
REGISTRY=$REGISTRY
IOT_ENDPOINT=$IOT_ENDPOINT
INFLUX_TOKEN=$(param influx-token)
INFLUX_PASSWORD=$(param influx-password)
CONTROL_TOKEN=$(param control-token)
EOF
umask 022

cat > /opt/twin/docker-compose.yml <<'COMPOSE_EOF'
__COMPOSE__
COMPOSE_EOF

# Re-run by `deploy.sh update` through SSM Run Command to roll out new images.
cat > /opt/twin/update.sh <<EOF
#!/bin/bash
set -euo pipefail
aws ecr get-login-password --region $REGION | docker login --username AWS --password-stdin $REGISTRY
cd /opt/twin
docker compose pull
docker compose up -d --remove-orphans
docker image prune -f
EOF
chmod +x /opt/twin/update.sh
/opt/twin/update.sh
