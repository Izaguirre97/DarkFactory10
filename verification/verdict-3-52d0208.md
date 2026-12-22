VERDICT stage 3 rev 52d02087101b13bf68235621df1a435fe78da480 BLOCK

claimed stage: 3
audit: 008afa9
counts: no
readings: S-3.8, S-3.28, S-3.29, S-3.34, S-3.38, S-3.41, S-3.46, S-3.47 (STATUS.md); stage-1 and stage-2 readings carried

finding: F4 | S-3.15 | conformity | rule 4's set search stops after 4,000 tried sets: "a plan's upgrades take fewer than slots slots only when no set of upgrades of one deployment, which rule 3 allows to be added to the plan together, would close an open exposure"; a 13-slot plan is empty while 4,096 sets of 13 upgrades close the exposure (default and base mode)

## Fix round of the BLOCK on 8009a0a
- F1, F2, F3 rerun (stage-3/tests/test_late3.py, the three tests of 2adb912): pass in the default mode and with
  POLICY=baseline; sets of 9 and of 30 upgrades (libz + 29 clients, 30 packages, the stated bound) planned in both
  modes. Fixed.

## F4, with its failing case (stage-3/tests/test_late3.py, test_rule4_set_with_choices, committed in this round)
- statement: S-3.15 (base mode also S-3.37: "add such a set with the fewest upgrades and walk again").
- state: d1 (windows 0-6) runs wren libz 1.0.0 and c01..c12 1.0.0; each ci 1.0.0 requires libz {null, 2.0.0};
  each ci has two newer releases, 2.0.0 and 2.1.0, each requiring libz {2.0.0, null}; libz 2.0.0 released;
  advisory A on wren libz, ranges [{null, 2.0.0}], severity 90, day 0.
- command: POST /plans {"day":0,"slots":13} (DF_URL=URL python3 -m unittest test_late3.TestLate3.test_rule4_set_with_choices).
- expected: 13 upgrades: libz 2.0.0 and every ci to 2.0.0 or 2.1.0 (any of the 4,096 such sets: rule 3 allows each,
  each closes A, 13 slots free).
- actual: 201 with "upgrades": [] in 0.15 s, in both modes. With 11 clients (12 upgrades, 2,048 sets) both modes
  plan the set; with 12 they do not. My reference plans 13 of 13.
- cause seen in the diff: Plan.sets() is breadth first and stops expanding once SEARCH_CAP (4,000) sets are tried
  (planner.py sets(), `tried > cap`), so a set is never reached when the sets of one size outnumber the cap.
- family: conformity, not hard search: the state is far inside every stated bound (13 packages, 26 releases, one
  deployment), the answer comes in 0.15 s of the 1 s limit, and the closing set needs no search (move libz, then
  each client to any release that accepts libz 2.0.0).

## Commands run on 52d0208 (dfstage view /tmp/df-views/52d02087101b, dfserve 2 CPU / 2 GiB)
- readiness receipt of this product (builder, 07:08:01Z, tree 79a2bbedc123): pass; battery seal 6ec6c4d 268 of 268
  in 2 modes, limits worst 0.52, worlds 54 of 54.
- tools/ready 3 --rev 52d0208: readiness reused, own limit run pass, own conformity pass 254 of 254 (test_late3 as
  of 2adb912).
- late tests test_late3 (4 tests): default 3 of 4, base 3 of 4 (F4 fails in both); reference 4 of 4.
- late tests test_cross3 with KILL_CONTAINER: 14 of 14; the full-volume stage-2 import under dflock: pass (1.4 s).
- baseline_probe3.py on POLICY=baseline: 7 of 7.
- dfreplay replay-3.json: 10 of 10 stored-kept.
- closed sets (verification/stage-3/seen.md): 15 of 15 inside on 52d0208.
- cross pass: 106 of 106 meetings tested; RUN.md read again (5 hunks: the PLAN_* switches listed); planner.py
  change read (no set-size cap; the shared search keyed on versions and moved packages; a free set still joins
  once slots are taken).
- diff read 8009a0a..52d0208: nothing shaped to the checks.
- carried from the verdict on 8009a0a (the change touches only planner.py and RUN.md): continuity (kill, transfer,
  upgrade from stage 2), dfencode, dfmutate.
- not run in this fast tier: dflimit 3 with verification/limits-3.txt; it runs in the fix round.

## AUDIT 008afa9, taken in
- no finding against a statement: nothing to accept or reject. It reruns F1-F3 (3 of 3 in both modes) as I do; its
  probes (61 of 61 in both modes, 72 of 72), in-place starts, stage-2 import 22 of 22 and past reads agree with mine.
  Its brute-force rule-4 check runs on the specification's example, not on sets with choices, so it does not meet F4.
- quality ACCEPTABLE (mean 64.83 over 7 cases with a gap; base equal to its baseline on 8 of 8; latency max 0.37 s).

## Open risks (no failing case; not part of this BLOCK)
- open: rule 4's completion still ends at PLAN_STOP (0.7 s from the request's arrival).

Statements covered: S-1.1 to S-1.84, S-2.1 to S-2.46, S-3.1 to S-3.47 through the battery (register-3.md), the late
tests and the commands above; S-3.28, S-3.34, S-3.41 left unchecked by their readings.
Modes run: default and base (POLICY=baseline).
