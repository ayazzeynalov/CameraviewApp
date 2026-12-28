# Security

This application shows the inside of a home. This page says what is protected against whom, how that was checked, and what is still open.

Found a problem? Please open an issue without details that would help an attacker, and I will get in touch.

## What is worth protecting

1. Live video and snapshots
2. The passwords of the cameras
3. The login of the owner
4. The activity list, which shows when nobody is at home
5. The computer and the home network behind it

## Who could be a threat

| Who | Can do |
|---|---|
| Somebody in the same network, for example a guest or a hacked TV | Reach the login page and send any request |
| A website the owner visits | Make the browser send requests to this application |
| A camera with bad or manipulated software | Answer with anything |
| Somebody with the owner's login | Everything in the dashboard, but nothing beyond it |
| Somebody who takes over one container | Whatever this container may do |
| A manipulated package or build tool | Run code during the build |

Not covered: somebody with access to the computer itself or to its administrator account.

## Trust boundaries

Everything that crosses one of these lines is checked on the receiving side.

```mermaid
flowchart LR
  subgraph home[Home network]
    browser([Browser])
    camera([Cameras])
  end
  subgraph app[Application]
    proxy[Proxy]
    backend[Backend, workers]
    media[Media server]
    db[(Database)]
  end
  browser -- "1: login, input" --> proxy
  proxy --> backend
  proxy -- "asks the backend first" --> media
  backend --> db
  backend -- "2: addresses from users" --> camera
  media -- "2" --> camera
```

## How it is protected

**Login.** Passwords are hashed with Argon2id. Old bcrypt hashes are still accepted and replaced at the next login. Attempts are counted in the database before the password is checked, per address and per username, and the delays grow. An unknown username takes as long as a wrong password. A browser that logged in before has its own counter, so an attack from elsewhere does not lock out the owner.

**Session.** The cookie cannot be read by scripts. Every session is a row in the database, so logging out also ends a copied token. Requests that change something must come from the application's own pages.

**Video and pictures.** Every video request passes the login check. The browser never learns the address of a camera.

**Camera addresses.** The server connects to an address that a user entered, which could be used to reach other services (SSRF). Only camera protocols are accepted, and addresses of the machine itself, link-local and similar ranges are refused, also when a name leads there. In Kubernetes, network rules block the way into the cluster a second time.

**Secrets.** Camera addresses and ONVIF passwords are encrypted in the database. Terraform generates all passwords. Error messages and logs do not repeat input or settings.

**Containers.** Nothing runs as root. Containers have no capabilities and no access to the Kubernetes API. All network connections are forbidden unless they are needed.

**Failures.** If the login check does not answer, there is no video. If a migration fails, the database stays as it was. If a backup cannot be restored, it does not count.

**Supply chain.** Packages are installed with exact versions and checksums, and their scripts do not run. Actions are pinned to commits. Published images carry a list of their contents and a signed statement about their origin.

## How it is checked

| Check | Where |
|---|---|
| Negative and boundary tests for login, sessions, input and addresses | `backend/tests` |
| Forbidden connections, tried from inside the pods | `scripts/test-network.sh` |
| No video without a login | `scripts/test-video.sh` |
| Secrets in the code and in the whole history | Gitleaks in CI |
| Risky patterns in the Python code | Bandit in CI |
| Known vulnerabilities in the images | Trivy in CI, stops the build |
| Code quality and security | SonarQube Cloud on every pull request |

Scanners do not understand what the application is supposed to do. The problems below were found by reading the code and by trying things out, not by a scanner:

- Video could be watched without a login.
- A missing setting made the backend write other settings, including secrets, to the log.
- The password of a camera could appear in status texts.
- A camera address could lead to the Kubernetes API, although the network rules were already in place.
- Docker Compose opened the port of the database to the whole home network.

## What is still open

- **No HTTPS.** In the home network, the password and the video cross the network unencrypted. Do not forward a port from the internet to this application; use a VPN.
- **No second factor**, and no page to change the password or to end all sessions. In an emergency, delete the rows of the table `user_sessions`.
- **Private networks are allowed** as camera addresses, because cameras are there. Somebody with the owner's login can find out through the camera status which devices in the home network answer.
- **Names can change.** The backend checks where a camera name leads before it connects. The media server and ffmpeg look the name up again and could get another answer by then. In Kubernetes, the network rules limit the damage.
- **The encryption key matters.** Whoever has `ONVIF_CREDENTIAL_KEY` and a backup can read the camera passwords. Whoever loses the key has to enter them again.
- **Old copies.** Backups from versions before the encryption contain camera addresses in plain text.
- **ONVIF** prescribes SHA-1 for its login, and most cameras offer it over plain HTTP only.
- **Terraform state** contains all secrets in plain text on the computer where it is used.
