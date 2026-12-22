# STATUS

Run ends: 2026-12-22T14:51:00Z

## Stage 1
Start: 2026-12-21T21:21Z (approx, from dfspec)
Define box: stage 1, 20 min
First READY target: stage 1, 60 min
Stage ends: stage 1 at 2026-12-22T03:06:00Z
PLAN stage 1: 345 of the 1050 min left; held for stages 2..4: 705 min (A13)
Close: 2026-12-21T23:55Z (PASS 438e7b6 by verifier, gate 3 ok)
Closing revision: 438e7b65ba0d6cea659e04422c10cd905d49295e
BLOCKs: 1 (4eaef75: F1 restart with encoded ids, F2 import with encoded ids, A1-1 stored 422)
Quality vs baseline: auditor 8 acceptance cases ACCEPTABLE, SCORE mean 48.75, none at 0; builder t1 63.8M->30.5M, t2 76.0M->31.5M, t3 263.5M->88.1M, t4 134851->110489
Interface score: n/a
Open risks: auditor D5 on 300-deployment cases (0.25 s plan guard fallback), not traced
Lessons: stage 1
- continuity: 1 (statement 1)
- stored answers: 1 (statement 1)
- transfer: 1 (statement 1)
- open risks: none
Closed: stage 1 at rev 438e7b65ba0d6cea659e04422c10cd905d49295e

## Stage 2
Start: 2026-12-21T23:57Z
Define box: stage 2, 10 min
First READY target: stage 2, 45 min
Stage ends: stage 2 at 2026-12-22T02:35:41Z
Interface lane: stage 2 ends at most 60 min after its first PASS (dfspec 2 --lane gives the time)
PLAN stage 2: 360 of the 895 min left; held for stages 3..4: 535 min (A13)
Close: 2026-12-22T02:15Z (first PASS 03c738f, gate 3 ok; restore 4d00ee2; ratchet free f8e0077, check of 03c738f rerun clean)
Closing revision: 03c738fbb936dae329f8fceb36976c06cb638b45
BLOCKs: 0
Quality vs baseline: auditor 8 acceptance cases ACCEPTABLE, SCORE mean 51.59, none at 0; builder t1 47.1M->17.1M, t2 54.9M->27.2M, t3 273.9M->80.0M, t4 188149->169903
Interface score: rubric first look 4, readable values 6, identity 4, states 7, craft 6 (27/50); walk 0 adopt 3/10; judge note 2/10; dfui RESULT pass
Open risks: interface lane cut at the close (anchor rule R-14: no full measure, close at the first PASS); auditor's I-1..I-4 and the T6 Teams view not in the closed product
Lessons: stage 2
- findings: none
- open risks: none
Closed: stage 2 at rev 03c738fbb936dae329f8fceb36976c06cb638b45

## Stage 3
Start: 2026-12-22T02:15Z
Define box: stage 3, 10 min
First READY target: stage 3, 45 min
Stage ends: stage 3 at 2026-12-22T09:51:00Z
PLAN stage 3: 329 of the 755 min left planned, its lane cut at its PASS by 3:4; the stage may run to its PASS until Stage ends, 300 min before the run ends (floor of stage 4) (A13)
Close: -
Closing revision: -
BLOCKs: 3 (8009a0a: F1-F3 rule-4 completion; 52d0208: F4 set search cap; 9d11049: F5 set search cap with differing releases); NOCONVERGE design-review NOTE sent
Quality vs baseline: -
Interface score: n/a
Open risks: builder seat permission refusal of timed runs (~02:45Z) cleared by ~03:50Z (dflimit 3 passes); flaky stage-2 test_dashboard_shows_the_fleet (2 of 3 fails on 37ebe89)

## Readings
- Reading S-1.40 (stage 1): the POST /tokens body is `token`, `day`, and exactly one of `role` (value "feed" or "scanner") or `team_id`; both, neither, another role value or another field is 422 validation_failed. The 200 answer for a team is {"token": {"team_id", "day"}}; for a role it is {"token": {"role", "day"}}; checks require only the status and that the token is not repeated for a role answer (its exact shape stays open and unchecked).
- Reading S-1.44 (stage 1): an unknown team_id in the POST /tokens body is the state the request needs: checked after stale_time (a stale day with an unknown team is 409 stale_time).
- Reading S-1.57 (stage 1): order of `windows` in a deployment record is left open and unchecked; checks compare it as a set.
- Reading S-1.71 (stage 1): order of `upgrades` in a plan answer is left open and unchecked; checks compare it as a set (rules 3 and 4 still hold).
- Reading S-1.80 (stage 1): "the same body" is the same JSON value (key order and whitespace do not matter); checks use byte-identical repeats and value-different bodies; a key-order-only difference stays unchecked.
- Reading A1-1 / §12 (stage 1, audit 4eaef75): §12 says explicitly that the replayed first response "includes a first response that was a refusal". A keyed request from a known caller, with a valid Idempotency-Key, refused with 422 validation_failed for its body is a first response: it is stored under that caller's key. The same key with the same body replays that 422; with a different body or on a different path it is 409 idempotency_key_reuse. This is consistent with the §4 order: the body check of the later request comes before its repeated-key check. A 401 (no known caller) and a missing or invalid key are never stored. Whether 403 and 404 refusals are stored stays open and unchecked. The finding stands.
- Reading S-2.7 (stage 2): GET /exposures?ecosystem= with the empty string stays open and unchecked: 422 and no filter are both allowed; checks send no empty value. The dashboard's empty option means every ecosystem, so its request omits the parameter.
- Reading S-2.31 (stage 2): as S-1.44, an unknown deployment named in the POST /freezes body is the state the request needs: checked after stale_time. Another team's deployment to a team is the same 404, at the same point.
- Reading interface lane (stage 2, auditor NOTE after d35931e): the auditor never commits in stage-2/. Each lane change is a patch in audit/stage-2/patches/ named after the walk question it answers (T1..T8), committed alone with `dfcommit auditor`, and handed to the Builder in a NOTE. The Builder applies it as it is, commits it with an Improvement line naming the patch path, and tells the auditor the revision. The auditor then walks that committed revision with --change citing the question; the tool decides whether the walk is kept. Walks of the Builder's own dashboard commits, with --change citing the question each answers, also count, as the auditor proposes. The lane's cut stays with the tool.
- Reading S-2.45 (stage 2): `"ecosystem": null` on a release, advisory or scan entry stays open and unchecked (plain and 422 both allowed); no check sends null.
- Reading S-2.46 (stage 2): a POST /yanks `version` that is not a version of its ecosystem, or is over 64 characters, is 422 validation_failed: a version is expected there, and the §4 body check comes before the state check (409 unknown_release is for a well-formed version that was never released).
- Reading closed sets (stage 2, verification/stage-2/seen.md on 03c738f): from stage 2 on, the stage-1 closed sets are extended by explicit stage-2 text: error_codes gains already_yanked ("a release already yanked is 409 already_yanked"); exposure_fields, advisory_fields and upgrade_fields gain ecosystem ("Every record that names a package carries its ecosystem beside it"). These four values are not findings; the stage-2 sets (error_codes_2, exposure_fields_2, upgrade_fields_2, ...) are the sets in force.
- Reading S-3.8 (stage 3): a requirement entry's fields are `package` and `range`; an `ecosystem` field in it is a field not named for it (§4) and is 422 validation_failed, whatever its value.
- Reading S-3.28 (stage 3): as_of in another integer form ("07", "+7", "7.0", " 7") stays open and unchecked; checks send plain decimals and clearly non-integer text only.
- Reading S-3.29 (stage 3): GET /deployments/{id}?as_of=x with an unknown or another team's id is 404 not_found (§4: ids in the path come before the rest). For GET /exposures?deployment_id=zz&as_of=x the order stays open and unchecked.
- Reading S-3.34 (stage 3): as_of earlier than the highest day of an imported stage-1 document stays open and unchecked (422 or an answer from the carried history are both allowed).
- Reading S-3.38 (stage 3): in the starting policy, among the sets with the fewest upgrades, take the one whose versions are oldest, compared package by package in package order; each upgrade names the release as released. Only the base mode follows this; the default planner is free.
- Reading S-3.46 (stage 3): "the highest day the document records" is the highest accepted day of the exporting service.
- Reading S-3.47 (stage 3): in the starting policy a walk goes on to the end of the list (stage 2); once a walk that added an upgrade ends, the next walk starts from the top. Only the base mode follows this.
- Reading S-3.41 (stage 3): `"requires": null` on a release stays open and unchecked (as S-2.45): 201 with `requires: []` and 422 are both allowed; no check sends null.
