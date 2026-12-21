# STATUS

Run ends: 2026-12-22T14:51:00Z

## Stage 1
Start: 2026-12-21T21:21Z (approx, from dfspec)
Define box: stage 1, 20 min
First READY target: stage 1, 60 min
Stage ends: stage 1 at 2026-12-22T03:06:00Z
PLAN stage 1: 345 of the 1050 min left; held for stages 2..4: 705 min (A13)
Close: -
Closing revision: -
BLOCKs: 0
Quality vs baseline: -
Interface score: n/a
Open risks: -

## Readings
- Reading S-1.40 (stage 1): the POST /tokens body is `token`, `day`, and exactly one of `role` (value "feed" or "scanner") or `team_id`; both, neither, another role value or another field is 422 validation_failed. The 200 answer for a team is {"token": {"team_id", "day"}}; for a role it is {"token": {"role", "day"}}; checks require only the status and that the token is not repeated for a role answer (its exact shape stays open and unchecked).
- Reading S-1.44 (stage 1): an unknown team_id in the POST /tokens body is the state the request needs: checked after stale_time (a stale day with an unknown team is 409 stale_time).
- Reading S-1.57 (stage 1): order of `windows` in a deployment record is left open and unchecked; checks compare it as a set.
- Reading S-1.71 (stage 1): order of `upgrades` in a plan answer is left open and unchecked; checks compare it as a set (rules 3 and 4 still hold).
- Reading S-1.80 (stage 1): "the same body" is the same JSON value (key order and whitespace do not matter); checks use byte-identical repeats and value-different bodies; a key-order-only difference stays unchecked.
