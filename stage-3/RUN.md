# Exposure service — stage 3

Build and start (no manual setup; the service listens on `$PORT` on all interfaces):

```sh
docker build -t exposure stage-3 && docker run --rm -e PORT=8080 -p 8080:8080 exposure
```

`GET /health` answers 200 once the state on disk has been loaded. `GET /dashboard` is the operations page (no token; it reads the fleet with the ops token typed into it, from this service only).

## Settings (environment)

| Variable | Default | Meaning |
|---|---|---|
| `PORT` | 8080 | HTTP port, bound on 0.0.0.0 |
| `DATA_DIR` | `/data` | where the state is kept (inside the container: survives `docker restart`, including a kill) |
| `POLICY` | (unset: default planner) | `POLICY=baseline` makes `POST /plans` follow the starting policy exactly (§14 with stage 2's and stage 3's changes: ecosystems, slots counted per shared version, no frozen deployment, no yanked release; the oldest closing version that rule 3 allows, requirements included, passed over otherwise; a walk that added an upgrade is walked again from the top after reaching the end; a walk that added nothing adds, for the first exposure some set of its deployment's upgrades closes, the set with the fewest upgrades and the oldest versions package by package (reading S-3.38), then walks again); nothing else changes |

## Design notes

Stage 3:
- Releases carry `requires` (up to 10, same ecosystem, one range each; `[]` when absent; `null`
  is 422 by the plan's assumption S-3.41); each is parsed once per release.
- `via` is recomputed on each scan: the top-level packages (run and listed by no other run
  package's release) followed down the requirements between run packages; names sorted.
- Rule 3 with requirements: every plan keeps each deployment's post-plan versions and the
  requirements on each package; one more upgrade is checked against both. Sets of upgrades are
  searched breadth first (mend the first broken requirement: the required package into its
  range, or the holder to any newer release, each package once), so the fewest-upgrade sets are
  all found. The default planner values a requirement set as one unit (shared-slot versions cost
  their slot once for all deployments that need the same set), then completes rule 4: while slots
  remain, any set of one deployment that closes an open exposure is added. Deployments that run
  the same versions share one search. The plan's own guards: 0.25 s of valuing, 0.6 s in all.
- Reads of the past (`as_of` on `GET /exposures`, `GET /summary`, `GET /deployments/{id}`): each
  deployment keeps a snapshot at the end of each day it changed (criticality, windows, packages,
  last scan, open exposures with version and via), taken when the first accepted-or-refused
  request of a later day arrives; a read bisects them. `as_of` is ASCII digits from the floor to
  the highest accepted day, else 422 (after `limit` and `after`; an unknown deployment id is 404
  first). The highest day reads the live state; a past day's summary is cached.
- Import: `exposure-state-3` (this stage: the journal and the floor), `exposure-state-2` (the
  stage-2 service's: replayed, so its answers repeat byte for byte; `as_of` below its highest day
  is 422 from then on, also after a later export, import or restart) and `exposure-state-1`
  (replayed with its history: reading S-3.34). A data folder of stage 1 or 2 is taken over in place.

Stage 2:
- Versions: `versions.py` parses each text once into an order key per ecosystem (plain, wren,
  heron, crane, as the specification orders them); equal keys are the same version. Records keep
  the text as written (release as released, ranges as published, packages and exposures as the
  latest scan wrote them, upgrades as the release was released).
- A package is (ecosystem, name) everywhere; a missing `ecosystem` is `plain`.
- Slots: upgrades of one wren/heron/crane package to the same version (same key) share a slot;
  plain upgrades take one each. The default planner plans shared-slot packages as groups (one
  version, many deployments) worth the sum of their members, takes groups and plain pairs by
  worth until the slots are used, then lets other deployments join a version whose slot the plan
  already holds when it gains. A deployment frozen on the plan's day is not a candidate; its
  wait to the next chance counts the freeze. Yanked releases are never a target.
- `POST /yanks` (feed, keyed) and `POST /freezes` (team for its own deployments, ops; keyed):
  an unknown or another team's deployment is 404 after stale_time (reading S-2.31).
- `GET /exposures?ecosystem=` with an empty value means no filter (reading S-2.7).
- Import accepts this stage's documents and the stage-1 service's (`exposure-state-1`): its
  packages are plain, its stored answers repeat byte for byte, and the quarter continues.
- A keyed 422 now journals the exact text its repeats are compared on, so a body that is not
  valid UTF-8 compares the same after a restart.

Stage 1:

- Python 3.12 standard library only; no runtime network.
- Every keyed answer is written to the journal (in the kernel, so a killed process loses
  nothing) before it is sent, then fsync'd by a group commit outside the state lock; a restart
  replays it (plans replay their stored upgrades). The port is bound dual-stack (IPv4 and IPv6). Reset and import replace the base file atomically.
- Paths are decoded once (`dep%3A001` is `dep:001`); the journal and the stored answers keep
  the decoded path, so a restart or an import replays it, and a repeat that encodes an id
  differently is the same request.
- A keyed request refused with 422 for its body is stored like any first answer (reading A1-1):
  the same key and body replays it, the same key with another body or path is 409
  idempotency_key_reuse. Not stored: 401, a missing or invalid key, 403 and 404.
- `GET /_test/export` returns `{"format", "reset", "entries", "tag"}`; `POST /_test/import` accepts
  only a document with a valid tag that replays cleanly (otherwise 422, nothing changed).
- Default planner: every closable (deployment, package) pair in its window today is a
  candidate; its target is the newer released version that leaves the least advisory weight
  (severity x exploit factor) covering it, then the fewest advisories, then the newest (a
  version outside every range when one exists); when that closes nothing, the oldest version
  closing the heaviest closable exposure. Targets come from a per-package index rebuilt only when
  the package's releases, advisories or flags change. Candidates are ranked by the expected weight
  per day of what the upgrade closes (less what its target would open), averaged over the days until the deployment's next window
  day (exploitation expected from `likelihood`, the x5 from each exposure's fix-by day), ties by deployment_id then package; past the plan's own
  time guard (0.25 s of compute) the rest are ranked by today's weight. The plan takes
  min(slots, candidates). Readings: windows kept as given; upgrades in rank order; role answer
  `{"token": {"role", "day"}}`.
- Experiment switches (not needed to run): `PLAN_MODE` (avg, smith, gap), `PLAN_OPENED`, `PLAN_EXTRA`,
  `PLAN_TAU`, `PLAN_DEADLINE` (seconds from a plan request's arrival after which the default
  stops valuing, 0.25), `PLAN_STOP` (seconds from the arrival after which rule 4's completion
  stops, 0.7), `PLAN_SETS` (1: the default values requirement sets as units; 0: only rule 4's
  completion adds sets), `SELFCHECK=1` (summary checked against a full pass).
