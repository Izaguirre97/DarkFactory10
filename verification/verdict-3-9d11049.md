VERDICT stage 3 rev 9d11049671601076229d1fdb192dad2eabbbeee1 BLOCK

claimed stage: 3
audit: none
counts: no
readings: S-3.8, S-3.28, S-3.29, S-3.34, S-3.38, S-3.41, S-3.46, S-3.47 (STATUS.md); stage-1 and stage-2 readings carried

finding: F5 | S-3.15 | conformity | rule 4's set search still stops after 4,000 tried sets when the allowed releases differ: "a plan's upgrades take fewer than slots slots only when no set of upgrades of one deployment, which rule 3 allows to be added to the plan together, would close an open exposure"; a 13-slot plan is empty while 4,096 sets of 13 upgrades close the exposure (default and base mode)

## Fix round of the BLOCK on 52d0208
- F4 rerun (test_late3.TestLate3.test_rule4_set_with_choices): pass in the default mode and with POLICY=baseline;
  F1-F3 still pass in both. The fix groups versions rule 3 cannot tell apart; versions it can tell apart still
  branch the search, and F5 is that case.

## F5, with its failing case (stage-3/tests/test_late3.py, test_rule4_set_with_distinct_choices, committed in this round)
- statement: S-3.15 (base mode also S-3.37: "add such a set with the fewest upgrades and walk again").
- state: d1 (windows 0-6) runs wren libz 1.0.0, xx 1.0.0 and c01..c12 1.0.0; each ci 1.0.0 requires libz
  {null, 2.0.0}; each ci 2.0.0 requires libz {2.0.0, null}; each ci 2.1.0 requires libz {2.0.0, null} and xx
  {null, null}; libz 2.0.0 released; advisory A on wren libz, ranges [{null, 2.0.0}], severity 90, day 0.
- command: POST /plans {"day":0,"slots":13}
  (DF_URL=URL python3 -m unittest test_late3.TestLate3.test_rule4_set_with_distinct_choices).
- expected: 13 upgrades: libz 2.0.0 and every ci to 2.0.0 or 2.1.0 (xx 1.0.0 is run, so both releases are
  allowed; any of the 4,096 sets closes A; 13 slots free).
- actual: 201 with "upgrades": [] in 0.12 s, in both modes; with 11 clients both modes plan the set; with 12, 13
  and 20 they do not. My reference plans 13 of 13.
- family: conformity, as F4: far inside every stated bound (14 packages, 39 releases, one deployment), answered in
  0.12 s of the 1 s limit, and the set needs no search.

## Commands run on 9d11049 (dfstage view /tmp/df-views/9d1104967160, dfserve 2 CPU / 2 GiB)
- readiness receipt of this product (builder, tree 0daa72c8e557): pass; battery seal 6ec6c4d 268 of 268 in 2
  modes, limits worst 0.35, worlds 54 of 54.
- late tests test_late3 (5 tests): default 4 of 5, base 4 of 5 (F5 fails in both); reference 5 of 5.
- test_stage3 (39) on the default mode: pass; late test_cross3 with KILL_CONTAINER: 14 of 14.
- baseline_probe3.py on POLICY=baseline: 7 of 7.
- closed sets: 15 of 15 inside on 9d11049; cross pass 106 of 106; planner.py change read (versions grouped by
  requirements, bounds placed on the package, covering advisories and slot cost); nothing shaped to the checks.
- not run in this fast tier (a fast failure, stage 3 ends 09:51): my own tools/ready run (queued on the lock), dflimit 3
  with limits-3.txt, replay, continuity; the AUDIT had not arrived.

## Open risks (no failing case; not part of this BLOCK)
- open: rule 4's completion still ends at PLAN_STOP (0.7 s from the request's arrival).

Statements covered: S-1.1 to S-1.84, S-2.1 to S-2.46, S-3.1 to S-3.47 through the battery (register-3.md), the late
tests and the commands above; S-3.28, S-3.34, S-3.41 left unchecked by their readings.
Modes run: default and base (POLICY=baseline).
