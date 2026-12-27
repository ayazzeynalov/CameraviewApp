# Home Camera Monitor (Personal MVP)

A personal, single-user home camera monitoring web app.

This project is designed for one house, a few IP cameras, and local browser access from phone and desktop. It is intentionally simple and practical: no multi-tenant SaaS complexity.

## 1) Project Overview

This MVP lets you:
- Sign in with username/password
- Manage cameras (create/read/update/delete)
- View camera online/offline status
- Open camera details with stream info, PTZ controls, and snapshots
- Use it from desktop and mobile browsers

## 2) Architecture Summary

- `Nginx`: single public entrypoint (port 80 by default)
- `Next.js`: frontend UI
- `FastAPI`: backend API + auth + camera logic
- `PostgreSQL`: application data
- `MediaMTX`: media server for HLS/RTSP paths
- `Docker Compose`: local orchestration

Request flow:
- Browser -> Nginx
- Nginx routes:
  - `/` -> frontend
  - `/api/*` -> backend
  - `/hls/*` -> MediaMTX HLS

## 3) Folder Structure (Summary)

```text
.
├─ backend/
│  ├─ app/
│  │  ├─ api/
│  │  ├─ core/
│  │  ├─ db/
│  │  ├─ models/
│  │  ├─ schemas/
│  │  └─ services/
│  ├─ Dockerfile
│  ├─ requirements.txt
│  └─ .env.example
├─ frontend/
│  ├─ app/
│  ├─ components/
│  ├─ lib/
│  ├─ Dockerfile
│  └─ .env.example
├─ infra/
│  ├─ nginx/nginx.conf
│  └─ terraform/
├─ k8s/
├─ scripts/
├─ tools/demo-camera/
├─ storage/snapshots/
├─ docker-compose.yml
├─ .env.example
└─ README.md
```

## 4) Required Tools / Prerequisites

Install:
- Docker Desktop (or Docker Engine + Compose plugin)
- `docker compose` command available

Optional but useful:
- Python 3 (for quick secret/key generation commands below)

## 5) Create and Fill `.env` Files

### Root `.env` (required for Docker Compose)

1. Copy example:

```bash
cp .env.example .env
```

2. Generate secure values:

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(48))"
python3 -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

3. Put outputs into `.env`:
- `SECRET_KEY` = output from first command
- `ONVIF_CREDENTIAL_KEY` = output from second command
- `MEDIA_API_PASSWORD` = another value from the first command

4. Set your preferred admin credentials:
- `DEFAULT_USERNAME`
- `DEFAULT_PASSWORD`

### Service-level `.env.example` files

- `backend/.env.example`
- `frontend/.env.example`

These are mainly for running services directly outside Docker. For standard Docker Compose usage, root `.env` is what matters.

## 6) Start with Docker Compose

From project root:

```bash
docker compose up --build -d
```

Check status:

```bash
docker compose ps
```

Check logs if needed:

```bash
docker compose logs -f nginx backend frontend postgres mediamtx
```

Stop stack:

```bash
docker compose down
```

## 7) Database Initialization

For this MVP, there is no manual migration step required.

On startup, the backend applies the migrations in `backend/migrations` (Alembic). Databases from older versions are recognised and keep their data.

After changing a model, create a migration and look at it before committing:

```bash
alembic revision --autogenerate -m "what changes"
```

If you want to reset everything (including DB volume):

```bash
docker compose down -v
docker compose up --build -d
```

## 8) Default User Creation

On backend startup, a single default user is created automatically if it does not already exist.

Values come from root `.env`:
- `DEFAULT_USERNAME`
- `DEFAULT_PASSWORD`

If the user already exists, startup keeps the existing account unchanged.

## 9) Access the App in Browser

Open:
- `http://localhost` (or `http://localhost:<NGINX_PORT>` if changed)

Login using `DEFAULT_USERNAME` and `DEFAULT_PASSWORD` from your `.env`.

## 10) Add Your First Camera

1. Login
2. Go to Dashboard -> **Add Camera**
3. Fill:
   - Name
   - Room
   - RTSP URL (required on create)
   - Optional ONVIF fields for PTZ
4. Save

Notes:
- The backend intentionally redacts RTSP credentials in API responses.
- In edit mode, existing RTSP URL is not shown for safety; enter a new RTSP URL only if you want to replace it.
- Status check currently verifies reachability to the RTSP host/port from backend container.

## 11) What Is Fully Working

- Dockerized stack with Nginx as single web entrypoint
- JWT login flow (`/api/auth/login`, `/api/auth/me`)
- Frontend protected routes via middleware
- Camera CRUD (`/api/cameras/*`)
- Camera status endpoint + background polling loop
- Snapshot capture with `ffmpeg`, with an optional limit on their age (`SNAPSHOT_RETENTION_DAYS`)
- Live video in every current browser: the backend adds each camera to MediaMTX, and the player reconnects on its own
- Video only for signed-in users: the proxy checks the login on every request
- Pan, tilt and zoom over ONVIF
- Camera details page with live video, controls and snapshots
- Responsive UI for desktop and mobile browsers

## 12) Known Limits

- **ONVIF** works over plain HTTP with the WS-Security login. It was tested with the virtual camera and compared with an established ONVIF library, but not with a physical camera yet.

## 13) Practical Next Steps (To Make It Fully Usable at Home)

1. Add HTTPS for home access
- Terminate TLS in Nginx (self-signed for local testing or proper certs if exposed remotely/VPN).

2. Improve operations hygiene
- Copy the backups to another machine
- Add health/alerting (e.g., camera offline notifications)

3. Optional quality improvements

---

## 14) Quick Verification Checklist (After Startup)

Use this after:

```bash
docker compose up --build -d
```

1. Verify containers are healthy
- Run:
  ```bash
  docker compose ps
  ```
- Confirm `nginx`, `frontend`, `backend`, `postgres`, and `mediamtx` are up.
- Backend should report healthy status.

2. Verify backend health through Nginx
- Open `http://localhost/health`
- Expected response:
  ```json
  {"status":"ok"}
  ```

3. Verify login works
- Open `http://localhost`
- Login with `DEFAULT_USERNAME` / `DEFAULT_PASSWORD` from `.env`
- Expected: redirected to Dashboard

4. Add first camera
- Click **Add Camera**
- Fill `Name`, `Room`, `RTSP URL`, optional ONVIF fields, then save
- Expected: redirected to camera details page

5. Verify camera list + status
- Go back to Dashboard
- Confirm camera card appears
- Click **Refresh**
- Expected: status badge updates (`ONLINE`, `OFFLINE`, or `UNKNOWN`)

6. Verify camera detail data
- Open the camera card
- Confirm details page shows:
  - Status panel with last checked time
  - Stream info section
  - PTZ controls
  - Snapshot section

7. Verify live video
- The camera details page shows the picture and the word **Live** within a few seconds.
- No camera at hand? Start the virtual one with `docker compose --profile demo up -d` and add `rtsp://camera:demo@demo-camera:8554/stream`.

8. Verify snapshot flow
- Click **Take Snapshot**
- Expected:
  - New item appears in snapshot list
  - File appears in `storage/snapshots/` on host

9. Verify pan, tilt and zoom
- Press a direction. The picture moves a little, and a message confirms it.
- The virtual camera supports this too: ONVIF host `demo-camera`, port `8000`, user `camera`, password `demo`.

10. Verify persistence across restart
- Restart stack:
  ```bash
  docker compose down
  docker compose up -d
  ```
- Expected:
  - Cameras still exist (Postgres volume persisted)
  - Snapshot files remain in `storage/snapshots/`

## 15) Kubernetes, Terraform and CI

The same application also runs in a local Kubernetes cluster (k3d).

- **Terraform** (`infra/terraform/`) owns the platform: namespace, generated secrets, PostgreSQL.
- **Manifests** (`k8s/`) own the application: backend, frontend, status worker, media server, ingress.

The status worker checks the cameras in the background. It is the backend image with another command (`python -m app.worker`) and runs exactly once, while the API runs in two replicas. With Docker Compose there is no separate worker: the backend does the polling itself, which `CAMERA_STATUS_POLLING_ENABLED=false` turns off.

Requirements: Docker, `kubectl`, `k3d`, `terraform`.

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

Open `http://localhost:8080` and log in as `admin`. The password is generated:

```bash
terraform -chdir=infra/terraform output -raw admin_password
```

`k8s/demo` includes a virtual camera, `k8s/app` is the application alone.

Check a running deployment from the outside:

```bash
export ADMIN_PASSWORD=$(terraform -chdir=infra/terraform output -raw admin_password)
scripts/smoke-test.sh          # ingress, login, database
scripts/test-status-worker.sh  # background camera checks
scripts/add-demo-camera.sh     # adds the virtual camera to the dashboard
scripts/test-video.sh          # video, with and without a login
scripts/test-ptz.sh            # moves the virtual camera
```

After rebuilding an image under the same tag, import it again and run `kubectl -n cameraview rollout restart deployment`.

### Monitoring

```bash
kubectl apply -k k8s/monitoring
kubectl -n cameraview port-forward service/grafana 3001:3000
terraform -chdir=infra/terraform output -raw grafana_password
```

Open `http://localhost:3001` and log in as `admin`. The dashboard shows the cameras over time, requests, response times, failed logins and memory. Prometheus raises an alert when

- a camera is offline for three minutes,
- the background checks stop,
- somebody tries many passwords,
- more than 5% of the requests fail,
- a part of the application does not answer.

The rules are in `k8s/monitoring/alerts.yml`, and `alerts.test.yml` tests them.

### Backups

Every night at 03:15 a job saves the database, restores the copy once into a second database, and keeps it only if that worked. The last 14 are kept. The result appears in the activity list, and Prometheus raises an alert after a day without a backup.

```bash
scripts/restore-backup.sh           # lists the backups
scripts/restore-backup.sh latest    # replaces the database with the newest one
```

`scripts/test-backup.sh` practises the whole emergency, and CI runs it every time.

Two limits: the backups are on the same disk as the database, so copy them somewhere else if they matter. And camera passwords in a backup are encrypted with `ONVIF_CREDENTIAL_KEY`, which is not part of it. Without that key they have to be entered again.

With Docker Compose:

```bash
docker compose exec postgres pg_dump -U postgres --format=custom camera_monitor > backup.dump
```

### Network rules

Every connection inside the namespace is forbidden unless `network-policies.yaml` allows it. The frontend cannot reach the database, for example, and a camera address that points back into the cluster leads nowhere. `scripts/test-network.sh` tries such connections from inside the pods.

The rules assume the address ranges of k3s (`10.42.0.0/16` and `10.43.0.0/16`). In another cluster they have to be adapted.

Good to know:

- `terraform.tfstate` contains the secrets in plain text. It is ignored by Git and must stay that way.
- `terraform destroy` removes the namespace, and with it the application, the database and the snapshots.
- What breaks, how it looks and how to find the cause: [docs/troubleshooting.md](docs/troubleshooting.md).
- The backend runs as UID 10001. With Docker Compose on Linux, let it write to the snapshot folder once: `sudo chown -R 10001 storage/snapshots`. Docker Desktop on macOS does not need this.

### Azure exercise

`infra/azure/` is separate from the application: a resource group, a network, a firewall and one small VM without a public IP. The VM costs about 0.10 USD per hour, so remove everything right after trying it.

```bash
az login
export ARM_SUBSCRIPTION_ID=$(az account show --query id -o tsv)
terraform -chdir=infra/azure init
terraform -chdir=infra/azure apply
terraform -chdir=infra/azure destroy
```

### Tests

```bash
docker run --rm -v "$PWD/backend:/src" -w /src python:3.12-slim \
  sh -c "pip install -q -r requirements-dev.txt && python -m pytest"
```

### CI

`.github/workflows/ci.yml` runs on every pull request and on `main`:

1. `test`: pytest, `terraform fmt -check`, `terraform validate`
2. `build`: builds both images and fails if Trivy finds HIGH or CRITICAL vulnerabilities that already have a fix
3. `deploy-test`: creates a temporary k3d cluster, deploys these images and runs the smoke test
4. `publish` (only `main`): pushes the tested images to GHCR, tagged with the commit SHA
