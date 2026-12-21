# Exposure service — stage 1

Build and start (no manual setup; the service listens on `$PORT` on all interfaces):

```sh
docker build -t exposure stage-1 && docker run --rm -e PORT=8080 -p 8080:8080 exposure
```

`GET /health` answers 200 once the state on disk has been loaded.

## Settings (environment)

| Variable | Default | Meaning |
|---|---|---|
| `PORT` | 8080 | HTTP port, bound on 0.0.0.0 |
| `DATA_DIR` | `/data` | where the state is kept (inside the container: survives `docker restart`, including a kill) |
| `POLICY` | (unset: default planner) | `POLICY=baseline` makes `POST /plans` follow the starting policy of §14 exactly; nothing else changes |

## Design notes

- Python 3.12 standard library only; no runtime network.
- Every keyed answer is appended to an fsync'd journal before it is sent; a restart replays it
  (plans replay their stored upgrades). Reset and import replace the base file atomically.
- `GET /_test/export` returns `{"format", "reset", "entries", "tag"}`; `POST /_test/import` accepts
  only a document with a valid tag that replays cleanly (otherwise 422, nothing changed).
- Default planner: every closable (deployment, package) pair in its window is a candidate; the
  target is the newest released version outside every known range of the package (else the
  version among the newest 64 closing the most weight); candidates are ranked by the expected
  weight they would accrue until the deployment's next window day (exploit likelihood, overdue
  factor), and the plan takes min(slots, candidates). Readings: windows kept as given; upgrades
  sorted by score; role answer `{"token": {"role", "day"}}`.
