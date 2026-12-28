# Home Camera Monitor

A self-hosted dashboard for the cameras in one home. It shows live video in the browser, notices motion, moves cameras that can turn, and keeps everything on your own machine.

![Dashboard with one camera online](docs/images/dashboard.png)

I started it as a small Docker Compose project and then used it to learn how to run an application properly: Kubernetes, Terraform, CI, monitoring, backups and security. It is a personal project. It runs on a local cluster, not in production.

## What it does

- Live video in every current browser, with a delay of one to two seconds
- Motion detection with a snapshot, and optionally a message to a phone
- Pan, tilt and zoom over ONVIF
- Snapshots, camera status and a list of what happened
- One user, whose login also protects the video

No camera at hand? The project contains a virtual one: a small drawn scene with RTSP and ONVIF, where a visitor walks to the door once a minute.

![Camera page with live video, controls and status](docs/images/camera.png)

<img src="docs/images/camera-phone.png" alt="The same page on a phone" width="300">

## How it works

```mermaid
flowchart LR
  browser([Browser]) --> proxy[Nginx or Traefik]
  proxy --> frontend[Frontend<br/>Next.js]
  proxy --> backend[Backend<br/>FastAPI]
  proxy -- "video, after a login check" --> media[MediaMTX]
  backend --> db[(PostgreSQL)]
  worker[Status worker] --> db
  motion[Motion detector] --> db
  motion --> media
  worker -- "keeps the camera list in step" --> media
  media -- RTSP --> camera([Cameras])
  backend -- ONVIF --> camera
```

The browser never talks to a camera. MediaMTX connects to it when somebody is watching and turns the stream into HLS. Before every video request, the proxy asks the backend whether the visitor is logged in.

The status worker and the motion detector use the same image as the backend with another command. They run once, while the backend can run several times. With Docker Compose, the backend does the work of the status worker itself.

| Folder | Content |
|---|---|
| `backend/` | API, status worker, motion detector, database migrations, tests |
| `frontend/` | Next.js application |
| `e2e/` | Browser tests |
| `k8s/` | Manifests: `app`, `demo` with the virtual camera, `monitoring` |
| `infra/terraform/` | Namespace, secrets and PostgreSQL in the cluster |
| `infra/azure/` | A separate exercise with one small VM |
| `scripts/` | Checks and tools for a running installation |
| `tools/demo-camera/` | The virtual camera |

## Try it with Docker Compose

You need Docker with the Compose plugin.

```bash
cp .env.example .env
```

Fill in `.env`. These two commands create the values:

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(48))"
python3 -c "import base64, os; print(base64.urlsafe_b64encode(os.urandom(32)).decode())"
```

The first one is for `SECRET_KEY` and, run again, for `MEDIA_API_PASSWORD`. The second one is for `ONVIF_CREDENTIAL_KEY`, which encrypts the addresses and passwords of the cameras. Keep a copy of it. Also choose `DEFAULT_PASSWORD`.

```bash
docker compose --profile demo up --build -d
```

Open `http://localhost`, log in as `admin`, and add a camera:

| Field | Virtual camera |
|---|---|
| Source URL | `rtsp://camera:demo@demo-camera:8554/stream` |
| ONVIF host and port | `demo-camera`, `8000` |
| ONVIF user and password | `camera`, `demo` |

or let `ADMIN_PASSWORD=... scripts/add-demo-camera.sh http://localhost` do it.

Without `--profile demo`, everything runs except the virtual camera. On Linux, let the backend write to the snapshot folder once: `sudo chown -R 10001 storage/snapshots`.

## Run it in Kubernetes

You need Docker, `kubectl`, `k3d` and `terraform`.

```bash
k3d cluster create cameraview --agents 1 -p "8080:80@loadbalancer"
terraform -chdir=infra/terraform init
terraform -chdir=infra/terraform apply

docker build -t cameraview-backend:dev backend
docker build -t cameraview-frontend:dev frontend
docker build -t cameraview-demo-camera:dev tools/demo-camera
scripts/import-images.sh
kubectl apply -k k8s/demo
```

Open `http://localhost:8080` and log in as `admin` with the generated password:

```bash
terraform -chdir=infra/terraform output -raw admin_password
```

Terraform owns the platform: namespace, secrets, database. The manifests own the application. After building an image again, import it and run `kubectl -n cameraview rollout restart deployment`.

### Check it

The scripts test a running installation from the outside, and CI runs all of them:

```bash
export ADMIN_PASSWORD=$(terraform -chdir=infra/terraform output -raw admin_password)
scripts/smoke-test.sh          # login and pages
scripts/test-status-worker.sh  # background checks
scripts/add-demo-camera.sh     # adds the virtual camera
scripts/test-video.sh          # video, with and without a login
scripts/test-ptz.sh            # moves the camera
scripts/test-motion.sh         # waits for the visitor
scripts/test-monitoring.sh     # metrics up to Grafana
scripts/test-network.sh        # connections that must not work
scripts/test-backup.sh         # loses a camera and restores it
```

The last one replaces the database with a backup that is a few seconds old, so use it only on a test cluster.

### Monitoring

```bash
kubectl apply -k k8s/monitoring
kubectl -n cameraview port-forward service/grafana 3001:3000
terraform -chdir=infra/terraform output -raw grafana_password
```

Open `http://localhost:3001` and log in as `admin`.

![Grafana dashboard](docs/images/grafana.jpg)

Prometheus raises an alert when a camera is offline, the background checks stop, somebody tries many passwords, requests fail, a backup is missing or a part does not answer. The rules in `k8s/monitoring/alerts.yml` have their own tests.

### Backups

A job saves the database every night at 03:15 and restores the copy once into a second database. Only then does it count. The last 14 are kept.

```bash
scripts/restore-backup.sh           # lists the backups
scripts/restore-backup.sh latest    # replaces the database with the newest one
```

The backups are on the same disk as the database, so copy them somewhere else if they matter. Camera passwords in a backup are encrypted with `ONVIF_CREDENTIAL_KEY`, which is not part of it. Without that key they have to be entered again.

With Docker Compose:

```bash
docker compose exec postgres pg_dump -U postgres --format=custom camera_monitor > backup.dump
```

## Settings

| Variable | Meaning |
|---|---|
| `SNAPSHOT_RETENTION_DAYS` | Delete snapshots after this many days, 0 keeps them |
| `ACTIVITY_RETENTION_DAYS` | The same for the activity list |
| `NOTIFY_URL` | Receives a short text when something moves or a camera disappears, for example an [ntfy](https://ntfy.sh) topic. Pictures are never sent. |
| `CAMERA_STATUS_CHECK_INTERVAL_SECONDS` | How often the cameras are checked |
| `STAY_SIGNED_IN_DAYS` | How long "Stay signed in" lasts, 14 by default |
| `TRUSTED_PROXY_COUNT` | How many proxies stand in front of the backend. The login limit needs it to see the address of a visitor. |

In Kubernetes, set the address for messages with `terraform apply -var notify_url=...`.

## Development

Backend tests:

```bash
docker run --rm -v "$PWD/backend:/src" -w /src python:3.12-slim \
  sh -c "pip install -q -r requirements-dev.txt && python -m pytest"
```

Browser tests, against a running installation with the virtual camera:

```bash
cd e2e
npm ci
npx playwright install chromium
BASE_URL=http://localhost:8080 ADMIN_PASSWORD=... npx playwright test
```

After changing a package in `backend/requirements.in`, run `scripts/lock-requirements.sh`. After changing a model, create a migration with `alembic revision --autogenerate -m "what changes"` and read it before committing. The backend applies migrations when it starts.

Every pull request goes through CI: search for secrets, tests, image builds with a vulnerability scan, and an installation in a temporary cluster with all the checks above and the browser tests. On `main`, the tested images are published with the commit SHA as tag, a list of their contents and a signed statement about their origin:

```bash
gh attestation verify oci://ghcr.io/ayazzeynalov/cameraview-backend:<commit> --owner ayazzeynalov
```

## Good to know

- [SECURITY.md](SECURITY.md): what is protected, how, and what is not
- [docs/troubleshooting.md](docs/troubleshooting.md): failures that were caused on purpose or by accident, how they looked and how they were found
- `terraform.tfstate` contains the secrets in plain text. Git ignores it.
- `terraform destroy` removes the namespace, and with it the database, the snapshots and the backups.
- The network rules assume the address ranges of k3s. In another cluster they have to be adapted.
- Behind the load balancer of k3d, all visitors have the same address. The login limit then counts them together, but a browser that logged in before keeps its own count.

## Limits

- There is no HTTPS. In a home network that is a choice; from the internet, use a VPN.
- ONVIF works over plain HTTP. It was tested with the virtual camera and compared with an established library, but not with a physical camera.
- The motion detector compares pictures. It does not know what moves, so a tree in the wind can wake it up.
- Browsers without H.265 cannot play cameras that only send H.265.
