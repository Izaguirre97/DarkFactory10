VERDICT stage 1 rev 4eaef75b99dd621f589ce70d571c14eddfa39ede BLOCK

claimed stage: 1
audit: 1b22ea8
counts: yes
readings: S-1.40, S-1.44, S-1.57, S-1.71, S-1.80 (STATUS.md 1835272); A1-1 refusal keys (STATUS.md 667eb11)

finding: F1 | S-1.13 | continuity | after a kill without warning the service never answers again once a path id was percent-encoded: "every response the service has sent stays true after it" fails, all state is lost
finding: F2 | S-1.82 | transfer | the service's own export is refused by its import (422) once a path id was percent-encoded: "After an import, the service behaves as the exporting one would have" fails
finding: A1-1 | S-1.78 | stored answers | a key whose first answer was a 422 body refusal runs a different body: "The same key with a different body or on a different path is 409 idempotency_key_reuse" fails (reading A1-1)

## F1 (S-1.13; also S-1.10 for the restart)
Ids may hold ':' (S-1.24); a client sends deployment `dep:001` in the path as `dep%3A001` (encodeURIComponent, Python quote).
The live path decodes it; the journal keeps the encoded path and the start-up replay does not decode it.
- Command: `python3 verification/stage-1/encoded_restart.py URL NAME` on `dfserve` of `dfstage view 4eaef75`.
- Steps: reset with deployment `dep:001`, release libz 1.0.0, then `POST /deployments/dep%3A001/scans` (200).
  Then `dfserve --kill NAME; dfserve --start NAME`.
- Expected: /health 200 within 60 s, GET the deployment as before the kill, and the repeat of the scan key 200 with the same answer.
- Actual: `STATUS fail no /health after restart`, container `Exited (1)`.
  Log: `File "/app/server.py", line 216, in apply_entry ... op_scan dep = self.deps[ids[0]] KeyError: 'dep%3A001'`.
- The limit tool says the same on its own: `RUN full: ... FAILED: the product did not come back after a kill and start
  with the run's state on disk` (dflimit 1 --rev 4eaef75, runs file verification/limits-1.txt).
- With plain ids, kill midway (verification/stage-1/continuity.py kill) matches the uninterrupted run (318 of 318 answers).

## F2 (S-1.82, S-1.81)
- Same state as F1: GET /_test/export 200, then POST /_test/reset, then POST /_test/import of that document.
- Expected: 204, and the deployment record as before.
- Actual: `422 {"error":{"code":"validation_failed","message":"'dep%3A001'"}}`, and the deployment is then 404.
- At full volume, the limit run's import of its own export: `422 ... 'dep%3A005'`.

## A1-1 (S-1.78 with S-1.77; AUDIT A1-1 accepted)
- As the feed: POST /releases, key K, `{"package":"libz","version":"bad","day":0}` → 422.
- The same key K with `{"package":"libz","version":"1.0.0","day":0}`: expected 409 idempotency_key_reuse (reading A1-1); actual 201.
- The same key with the same bad body replays the 422 (it would anyway).

## Commands run on 4eaef75 (dfstage view, served by dfserve, 2 CPU / 2 GiB)
- readiness receipt (builder): pass, battery 104 of 104 in 2 modes, worlds 22 of 22.
- own conformity run (tools/ready 1 --rev 4eaef75): CONFORMITY pass 94 of 94.
- own limit run (dflimit 1 --rev 4eaef75):
  - fail: the restart after the run is F1.
  - worst request 0.170 s of 1 s; reset/import 0.728 s of 10 s.
  - Every declared count reached at once; 39 to 50 in flight.
- dfreplay verification/stage-1/replay-1.json: 12 of 12 stored-kept.
  Covers successes, unknown_release, stale_time, already_released, already_planned and token_taken refusals.
- dfmutate of the genuine export: 200 mutations sent, 200 refused, 0 accepted, 0 state changes.
- dfencode verification/stage-1/encode-1.json, values a:b, dep:001, ., .., -x_y.z, A.b:c-d_e, x:y:z: 11 of 11 accesses each, live.
- continuity.py: kill midway 318 of 318 same as uninterrupted; export/import midway 318 of 318 same (plain ids).
- closed sets seen: error_codes, exposure_fields, deployment_fields, advisory_fields, summary_fields, upgrade_fields: inside.
- Diff read (app/server.py, core.py, planner.py): nothing shaped to the checks. The replay of journal paths without
  unquote is the cause of F1 and F2.
- AUDIT 1b22ea8: A1-1 accepted (reproduced above). Its quality reading ACCEPTABLE is noted, not judged here.

## Table
area: scope | checks 15 | passed 15 | new 15
area: delivery | checks 3 | passed 3 | new 3
area: limits | checks 3 | passed 2 | new 3
area: restart | checks 4 | passed 2 | new 4
area: days | checks 3 | passed 3 | new 3
area: versions | checks 6 | passed 6 | new 6
area: runtime contract | checks 16 | passed 16 | new 16
area: access | checks 14 | passed 14 | new 14
area: releases | checks 2 | passed 2 | new 2
area: advisories | checks 3 | passed 3 | new 3
area: deployments and scans | checks 4 | passed 4 | new 4
area: exposures | checks 11 | passed 11 | new 11
area: plans | checks 4 | passed 4 | new 4
area: risk and summary | checks 4 | passed 4 | new 4
area: repeats | checks 21 | passed 20 | new 21
area: state transfer | checks 5 | passed 4 | new 5
area: concurrency | checks 2 | passed 2 | new 2
closed: error_codes | ok
closed: exposure_fields | ok
closed: deployment_fields | ok
closed: advisory_fields | ok
closed: summary_fields | ok
closed: upgrade_fields | ok

warn: open risk, not a finding. The key-reuse comparison uses the raw path, so a retry that encodes the same id
differently (`d:1` against `d%3A1`) is answered idempotency_key_reuse. No plausible client changes its own encoding
between retries.
