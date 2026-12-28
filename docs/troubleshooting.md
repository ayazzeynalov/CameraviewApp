# Troubleshooting

The first seven cases were caused on purpose in the local k3d cluster. The others happened on their own while the project grew. The output is from those runs.

Start with these commands:

```bash
kubectl -n cameraview get pods
kubectl -n cameraview describe pod <pod>
kubectl -n cameraview logs <pod> --previous
kubectl -n cameraview get events --sort-by=.lastTimestamp
```

`logs --previous` shows the container that crashed. Without it, you may see the new one that has only just started.

| Pod status | Meaning | Look at |
|---|---|---|
| `ImagePullBackOff` | The image cannot be downloaded | events |
| `CrashLoopBackOff` | The process starts and exits again | logs |
| `OOMKilled` | The process used more memory than its limit | `describe`, `Last State` |
| `Running`, but `0/1` ready | The readiness probe fails | events |

## 1. Wrong image tag

**Cause:** the frontend image was set to `cameraview-frontend:typo`.

**Symptom:** the new pod is in `ImagePullBackOff`. The site still answers 200, because a rolling update keeps the old pod until the new one is ready.

**Found with:** `kubectl get events`

```text
Failed to pull image "cameraview-frontend:typo": failed to resolve reference
"docker.io/library/cameraview-frontend:typo": pull access denied
```

The name `docker.io/library/...` is a hint: the image was not in the cluster, so Kubernetes looked for it on Docker Hub. With k3d, that also happens when `k3d image import` was forgotten.

**Repair:** `kubectl -n cameraview rollout undo deployment/frontend`

## 2. Key missing from the secret

**Cause:** `SECRET_KEY` was removed from the `backend` secret and the backend was restarted.

**Symptom:** the new pod is in `CrashLoopBackOff`. The old pods keep working, because environment variables are read only when a container starts. The mistake stays hidden until the next restart.

**Found with:** `kubectl logs`

```text
pydantic_core._pydantic_core.ValidationError: 1 validation error for Settings
SECRET_KEY
  Field required [type=missing]
```

**Repair:** `terraform apply` restores the secret, then `kubectl -n cameraview rollout restart deployment/backend`.

This case also showed a real problem: the error message printed the other settings, including parts of secrets. `hide_input_in_errors` in `backend/app/core/config.py` now prevents that.

## 3. Wrong path in the readiness probe

**Cause:** the frontend probe asked for `/wrong` instead of `/login`.

**Symptom:** the pod is `Running` but `0/1` ready, with no restarts.

- During a rolling update the site keeps working and the rollout hangs.
- With no older pod left, the site answers **503**: the pod runs, but the service has no ready endpoint.

**Found with:** `kubectl get events` and `kubectl get endpointslices`

```text
Readiness probe failed: HTTP probe failed with statuscode: 404
```

**Repair:** correct the path in `k8s/app/frontend.yaml` and apply it.

A failed readiness probe only takes the pod out of the service. A failed liveness probe restarts the container.

## 4. Memory limit too low

**Cause:** the status worker got a limit of 32Mi.

**Symptom:** `OOMKilled` with a growing restart count. The log ends without an error, because the kernel kills the process.

**Found with:** `kubectl describe pod`

```text
Last State:  Terminated
  Reason:    OOMKilled
  Exit Code: 137
```

137 is 128 + 9, where 9 is SIGKILL.

**Repair:** `kubectl apply -f k8s/app/status-worker.yaml`

## 5. Broken release

**Cause:** the backend was updated to an image that exits at startup.

**Symptom:** the new pod is in `CrashLoopBackOff`, `kubectl rollout status` never finishes, and the API keeps answering from the old pods.

**Repair:** `kubectl -n cameraview rollout undo deployment/backend`

A rollback changes only the cluster. If the broken version is still in the manifest, the next `kubectl apply` brings it back, so the file has to be corrected as well. A rollback does not undo changes in the database either.

## 6. Secret changed by hand

**Cause:** `POSTGRES_PASSWORD` was changed directly in the cluster.

**Symptom:** nothing at first, because open pods keep the old value. The next pod that starts fails:

```text
FATAL:  password authentication failed for user "postgres"
```

**Found with:** `terraform plan`, which compares the real cluster with the state

```text
~ resource "kubernetes_secret_v1" "backend" {
    ~ data = (sensitive value)
Plan: 0 to add, 1 to change, 0 to destroy.
```

In scripts, `terraform plan -detailed-exitcode` returns 2 when something differs.

**Repair:** `terraform apply`, then restart the affected deployments.

## 7. Variables injected by Kubernetes

**Cause:** `enableServiceLinks: false` was removed from the backend.

**Symptom:** `CrashLoopBackOff`, although no setting of ours changed. For the service `postgres`, Kubernetes adds `POSTGRES_PORT=tcp://10.43.247.174:5432` to every pod, and the backend expects a number there.

**Found with:** `kubectl logs`

```text
postgres_port
  Input should be a valid integer, unable to parse string as an integer
```

**Repair:** keep `enableServiceLinks: false`, or give the service or the setting another name.

## 8. Healthy pods restarted under load

This one was not planned. While other containers kept the CPU busy, the frontend restarted three times without any error of its own. Its liveness probe used the default timeout of one second, and the page needed longer than that. The restarts then added more load.

**Repair:** a longer `timeoutSeconds` and a higher `failureThreshold` for liveness, and a `startupProbe` for slow starts.

## 9. Errors 502 during an update

**Cause:** when a pod is replaced, Kubernetes stops the process and removes the pod from the service at the same time. For a moment, the ingress still sends requests to a process that is already gone.

**Symptom:** short 502 errors during a rollout, although every pod is healthy. With constant requests during two restarts, 54 of 1788 API requests failed.

**Repair:** a `preStop` pause of five seconds. The pod keeps answering until the ingress has stopped using it. The same measurement then showed no failed requests out of 1897.

## 10. Image import that only claims to work

**Cause:** `k3d image import` copies images through a helper container. Once in CI, that container was not ready, both nodes answered `no such file or directory`, and k3d still printed `Successfully imported` and returned success.

**Symptom:** the import step is green, and the next step waits until it times out. All application pods are in `ImagePullBackOff`, while PostgreSQL runs, because its image comes from a registry.

**Found with:** the pod status in the CI log, then the lines marked `ERRO` in the import step before it

**Repair:** `scripts/import-images.sh` imports without the helper container, checks on every node that exactly these images arrived, and tries again if not. Starting the job again would have hidden the problem instead of solving it.

## 11. An alert that was wrong

**Symptom:** the alert `CameraChecksStopped` fired although the cameras were checked every 30 seconds.

**Found with:** the raw metric in Prometheus. It had three entries: one from the status worker with the right time, and one from each API pod with the value 0. The API contains the same code and therefore reports the same metric, but it never checks a camera.

**Repair:** the rule looks at the newest value of all, `max(...)`. A test in `alerts.test.yml` contains the API pods with 0.

## 12. Grafana is healthy, but shows nothing

**Symptom:** all pods were ready and Grafana's health check said "ok", but every panel was empty.

**Found with:** asking Grafana for data instead of for its health. The answer was `Plugin not registered`: the smaller "slim" image comes without the Prometheus data source.

**Repair:** the complete image, and a test that reads a value the way the dashboard does. "It answers" and "it works" are two different things.

## 13. A camera address that led to the Kubernetes API

**Symptom:** none. A test of the network rules tried what an attacker would try, and one connection succeeded.

**Cause:** the rules excluded the address ranges of pods and services. But the address of the Kubernetes API is translated to the address of a node, and that looks like any device in a home network.

**Repair:** the ports of the Kubernetes API and of the kubelet are excluded as well.

## 14. New pods without a network

**Symptom:** after the network rules were introduced, the backup job failed three times in a row with `Connection refused`, although the database was running.

**Cause:** a new pod is included in the rules only after a few seconds. A program that connects at once and gives up at once never gets through.

**Repair:** the backup and the backend wait for the database.

## 15. A restore that could not finish

**Symptom:** in CI, the restore stopped at the last step: `database "camera_monitor" is being accessed by other users`.

**Cause:** the script stopped the backend and the status worker, but not the motion detector, which was new.

**Repair:** the script stops it too, and closes connections that are left. The exchange of the two databases happens in one transaction, so a failure in the middle changes nothing. This is why the emergency is practised in CI and not only written down.
