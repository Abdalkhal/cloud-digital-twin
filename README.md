# Cloud-Based Digital Twins: AI-Powered Simulation, Real-Time Monitoring and Predictive Maintenance

A working digital twin of an industrial motor fleet. Three simulated motors stream
sensor data to a cloud backend. For each motor, the backend keeps a digital twin that
mirrors its state live, uses machine learning to estimate hidden wear and predict when
the motor will fail, and can simulate "what-if" scenarios before anyone touches the
real machine.

![Dashboard of the digital twin: fleet status, 3D twin and live sensor charts](docs/images/dashboard.png)

| Document | Description |
|---|---|
| [Research report (PDF)](docs/research-report.pdf) | Full report: problem, previous work, methodology, equations, results, discussion |
| [Seminar slides (PDF)](docs/seminar-slides.pdf) | Presentation slides |
| [Cheat sheet](docs/cheat-sheet.pdf) | One-page summary |

Developed as a group project for the Cloud Computing Applications seminar and the
Scientific Research Methodology course, Department of Cybersecurity and Cloud Computing
Technical Engineering, Northern Technical University (2026).

## Run it

Requirements: Docker Desktop.

```bash
docker compose up --build      # or: docker-compose up --build
```

Then open:

| URL | What |
|---|---|
| http://localhost:8000 | Dashboard (3D twin, live charts, AI assessment, what-if, alarms) |
| http://localhost:8000/docs | Interactive API documentation |
| http://localhost:8086 | InfluxDB database UI (user `admin`, password `twin-admin-pass`) |

One simulation tick is one hour of motor operation, sent every second. To slow the
demo down, run `TICK_SECONDS=2 docker compose up`.

## Architecture

Deployed on AWS:

<img src="docs/images/architecture.png" alt="Architecture as deployed on AWS: simulator, AWS IoT Core, EC2 with backend and InfluxDB, dashboard" width="560">

Running locally with Docker Compose:

```
 Factory floor (edge)            Cloud
┌──────────────────┐   MQTT   ┌───────────┐   ┌──────────────────────────────────┐
│ Simulator        │ ───────► │ Mosquitto │──►│ Backend (FastAPI)                │
│ 3 motors with    │ telemetry│ broker    │   │  • Twin engine: one twin / motor │
│ physics + noise  │ ◄─────── │           │◄──│  • AI: wear, RUL, anomaly models │
└──────────────────┘ commands └───────────┘   │  • What-if simulator             │
                                              │  • Alarms with deadband          │
                                              └──────┬──────────────┬────────────┘
                                                     │              │ WebSocket + REST
                                              ┌──────▼─────┐  ┌─────▼──────────────┐
                                              │ InfluxDB   │  │ Dashboard (React,  │
                                              │ time series│  │ Three.js, Recharts)│
                                              └────────────┘  └────────────────────┘
```

| Folder | Contents |
|---|---|
| `twin/` | Shared library: motor physics model and feature engineering |
| `simulator/` | The "physical" motors; publishes telemetry, accepts fault/maintenance commands |
| `ml/` | Generates run-to-failure data and trains the three models |
| `models/` | Trained models and their accuracy report (`metrics.json`) |
| `backend/` | Twin engine, AI inference, alarms, what-if, REST + WebSocket API |
| `frontend/` | Operator dashboard |

## How each part of the title is covered

**Real-time monitoring.** Every motor reports temperature, vibration, current, speed,
power, load and ambient temperature once per operating hour. The dashboard shows them
live against ISO 10816 vibration limits and thermal limits. The 3D model spins at the
measured speed, shakes with measured vibration and glows as the motor heats up.

**Predictive maintenance.** Three models trained on 300 simulated run-to-failure histories:

| Model | Algorithm | Job | Accuracy on held-out motors |
|---|---|---|---|
| Wear estimator | Gradient boosting | Infers hidden wear, which no sensor measures | R² 0.982, MAE 0.027 |
| RUL predictor | Gradient boosting | Remaining useful life in hours | MAE 54.8 h in the last 300 h before failure (145 h over all samples) |
| Anomaly detector | Isolation forest on physics residuals | Flags behaviour unlike a healthy motor | 74.9% of new faults, 96.5% of degraded states, 0.87% false alarms |

Inputs include *physics-informed residuals*: the gap between what a healthy motor
should read at the current load and what it actually reads. A rule layer on the same
residuals names the likely cause (bearing damage, cooling problem, overload, friction).
It also compares each motor with its own recent past: wear changes slowly, while a damaged
bearing makes vibration jump within hours. In the fault-injection test
([`evaluation/fault_test.py`](evaluation/fault_test.py)) it named 20/20 bearing faults within
6–8 operating hours and 20/20 cooling faults within 8–11 hours, often while readings were still
below the alarm limits. 3 of 20 healthy motors received a false diagnosis over 108 hours (see
[Evaluation](#evaluation)).

<img src="docs/images/bearing_fault_diagnosis.png" alt="AI assessment naming bearing damage while vibration is still below the ISO warning limit" width="320">

*A bearing fault diagnosed while vibration (3.4 mm/s) is still below the ISO 10816 warning limit of 4.5 mm/s.*

**AI-powered simulation.** The what-if panel takes the AI's estimate of the motor's
current state (wear, cooling condition) and runs the physics model forward under a
different load or ambient temperature, or after a repair. It returns time to failure,
peak temperature and energy use. This hybrid of ML state estimation and a physics model
is the core idea of a digital twin.

<img src="docs/images/what_if_panel.png" alt="What-if panel: 120% load at 35 °C gives 36 h until failure instead of 214 h" width="320">

**Cloud.** Every component runs as a container. The simulator only talks MQTT, so it
can run anywhere and point at a cloud broker or IoT hub.

## View-only links

Set `CONTROL_TOKEN` to make the public dashboard view-only:

```bash
CONTROL_TOKEN=some-long-secret docker compose up -d
```

Anyone can watch, but only a browser opened with `http://<host>:8000/?control=some-long-secret`
can damage bearings, change load or perform maintenance. The key is read from the URL once
and then removed from the address bar.

## Demo script (about 5 minutes)

1. Open the dashboard. Point out the three motors: one healthy, one ageing, one near end of life.
2. Select the **Air Compressor**. Show the live charts, the AI's health estimate tracking the
   true value, and its remaining-life prediction.
3. Select the **Cooling Water Pump** (healthy). Click **Damage a bearing**. Within a few seconds
   vibration jumps, the AI flags abnormal behaviour, names bearing wear as the cause, and the
   remaining-life estimate drops.
4. In **What-if**, set load to 120% and run it: the twin predicts failure much sooner. Tick
   **Repair the motor first** and run again to show the benefit of maintenance.
5. Click **Perform maintenance**. The motor returns to normal and its alarms clear.
6. Open **AI model report** to show how accurate the models are.

## Evaluation

All numbers come from 60 motors (27,815 samples) that were never used in training: the
data are split **by motor**, not by row, so the test measures performance on a new machine.
Training uses a fixed seed (42), so re-running it reproduces `models/metrics.json` exactly.

```bash
pip install -r backend/requirements.txt matplotlib
python -m ml.train --runs 300              # train and print accuracy
python evaluation/model_figures.py         # figures for the held-out motors
python evaluation/what_if.py               # what-if example for the Air Compressor
python evaluation/fault_test.py            # fault-injection test + latency (about 2 minutes)
```

Results are written to `evaluation/results/` and figures to `evaluation/figures/`.

| RUL error by remaining life | Feature importance |
|---|---|
| ![RUL error by true remaining life](evaluation/figures/rul_error_by_life.png) | ![Permutation importance of the top 8 features](evaluation/figures/feature_importance.png) |

The RUL error falls from about 200 h far from failure to 20 h in the last 100 hours,
the period in which maintenance is actually planned.

**Fault-injection test** (60 new motors, faults injected after 72 h):

| Group | Correctly diagnosed | Detection delay |
|---|---|---|
| Bearing fault | 20 / 20 | 6–8 h (mean 7.1 h) |
| Cooling failure | 20 / 20 | 8–11 h (mean 9.7 h) |
| Healthy | — | 1 false diagnosis within 8 h, 3 within 108 h |

The false diagnoses ("increased friction", "cooling problem") come from the hidden
manufacturing differences between motors; calibrating each motor's expected values during
its first hours would remove them. Processing one reading takes about 10 ms on a 2-vCPU
machine with one thread.

**Limitations.** All data come from a physics simulator, and the same physics generates the
training and test data, so accuracy on real motors will be lower.

## Retrain the models

```bash
docker compose run --rm --no-deps -v "$PWD/models:/app/models" backend python -m ml.train --runs 300
```

## Deploy to AWS

```bash
aws login --region eu-central-1     # sign in once
./deploy/aws/deploy.sh up           # create everything (about 10 minutes, mostly image upload)
./deploy/aws/deploy.sh status       # dashboard URL
./deploy/aws/deploy.sh control-key  # key for the presenter link: http://<host>/?control=<key>
./deploy/aws/deploy.sh update       # roll out code changes
./deploy/aws/deploy.sh destroy      # delete everything, stop all costs
```

| AWS service | Role |
|---|---|
| IoT Core | MQTT broker; the simulator and backend each connect over TLS with their own X.509 certificate and a least-privilege policy |
| EC2 (t4g.small, Graviton) | Runs backend, InfluxDB and simulator containers (`deploy/aws/docker-compose.aws.yml`) |
| ECR | Image registry with scan-on-push |
| SSM Parameter Store | Certificates, private keys, database and control secrets (SecureString) |
| Systems Manager | Remote commands without SSH; port 22 stays closed |
| IAM | Instance role limited to reading `/digital-twin/*` parameters and pulling images |

The instance requires IMDSv2 and has an encrypted disk. The public link is view-only unless
opened with the control key. Expected cost when running 24/7 is roughly $25 per month.
