VERDICT stage 3 rev 8009a0a01d84e338fbfed5ba03359f3080dae9be BLOCK

claimed stage: 3
audit: a568eaf
counts: no
readings: S-3.8, S-3.28, S-3.29, S-3.34, S-3.38, S-3.41, S-3.46, S-3.47 (STATUS.md); stage-1 and stage-2 readings carried

finding: F1 | S-3.15 | conformity | rule 4 stops at sets of 8 upgrades: "a plan's upgrades take fewer than slots slots only when no set of upgrades of one deployment, which rule 3 allows to be added to the plan together, would close an open exposure"; a 9-slot plan is empty while the 9-upgrade set closes the exposure (default and base mode)
finding: F2 | S-3.15 | conformity | a deployment whose versions after the plan equal another's is skipped: "a plan's upgrades take fewer than slots slots only when no set of upgrades of one deployment, which rule 3 allows to be added to the plan together, would close an open exposure"; a plan of 1 of 3 slots leaves a 2-slot closing set of da
finding: F3 | S-2.21 | conformity | two upgrades of one package on one deployment: "a plan's upgrades take at most slots slots, with at most one upgrade per deployment and package"; db gets libz 2.0.0 and libz 3.0.0 in one plan

## Findings, each with its failing case (stage-3/tests/test_late3.py, committed 2adb912; run DF_URL=URL python3 -m unittest test_late3)

F1 (S-3.15; also S-3.37 in base mode: "add such a set with the fewest upgrades and walk again")
- case: test_late3.TestLate3.test_rule4_set_of_nine_upgrades.
- state: deployment d1 (windows 0-6) runs wren libz 1.0.0 and c1..c8 1.0.0; each ci 1.0.0 requires libz
  {introduced null, fixed 2.0.0}; ci 2.0.0 requires libz {introduced 2.0.0, fixed null}; libz 2.0.0 released;
  advisory A on wren libz, ranges [{null, 2.0.0}], severity 90, day 0.
- command: POST /plans {"day":0,"slots":9}.
- expected: the 9 upgrades libz 2.0.0 and c1..c8 2.0.0 (the only set rule 3 allows that closes A; 9 slots free).
- actual: 201 with "upgrades": [] (default mode and POLICY=baseline). With 7 clients (8 upgrades) both modes plan
  the set.

F2 (S-3.15, S-3.44)
- case: test_late3.TestLate3.test_rule4_equal_versions_after_the_plan, sub-test order ['db', 'da'].
- state: reset with deployments db then da (team t1, criticality 3, windows 0-6); wren app 1.0.0 (no requires),
  app 2.0.0 requiring libz {introduced 3.0.0}, libz 1.0.0, 2.0.0, 3.0.0; db runs app 1.0.0 + libz 1.0.0, da runs
  app 1.0.0 + libz 2.0.0; advisories Adv1 libz [{null, 2.0.0}] severity 50, Adv2 app [{null, 2.0.0}] severity 5,
  Adv3 libz [{3.0.0, null}] severity 95, all day 0.
- command: POST /plans {"day":0,"slots":3}.
- expected: 3 slots taken (e.g. db libz 2.0.0 + da {app 2.0.0, libz 3.0.0}, which rule 3 allows and which closes
  da/Adv2), or no closing set left.
- actual: upgrades [db libz 2.0.0] only (1 of 3 slots) while da's 2-slot set closes Adv2. The same state with the
  reset listing da before db gives the full plan.

F3 (S-2.21, S-3.17)
- case: test_late3.TestLate3.test_rule3_one_upgrade_per_package_with_sets, sub-tests ('da','dc','db') and
  ('dc','da','db').
- state: as F2 with a third deployment dc running app 1.0.0 + libz 2.0.0, reset order da, dc, db; plan day 0
  slots 3, then:
- command: POST /plans {"day":1,"slots":4}.
- expected: at most one upgrade per deployment and package.
- actual: db gets both wren libz 2.0.0 and wren libz 3.0.0 (with app 2.0.0) in the one plan.
- the other four orders of the same sub-test show F2 again (a short plan, 1/3 or 3/4 slots, while da's or dc's
  set closes Adv2; at 4 slots that set costs no new slot).

## Commands run on 8009a0a (dfstage view /tmp/df-views/8009a0a01d84, dfserve 2 CPU / 2 GiB)
- readiness receipt of this product (builder, 05:39:11Z, tree 5307f69615ad): pass; battery seal 6ec6c4d 268 of 268
  in 2 modes, limits worst 0.34, worlds 54 of 54.
- tools/ready 3 --rev 8009a0a: readiness reused, own limit run pass, own conformity 253 of 254; the one failure,
  test_restart_new_elements (late), was my test accepting only one of two allowed plans; widened in 7f07d17 (either
  closing libz with api 2.0.0) and rerun with a real kill: pass. Not a finding.
- late tests stage-3/tests/test_late3.py: default 3 of 3 fail (8 sub-tests), base mode 1 of 3 fail (F1); my
  reference passes 3 of 3.
- late tests test_cross3 (14, the full-volume import test not run in this fast tier) with KILL_CONTAINER: 14 of 14
  after the widening above.
- baseline_probe3.py on POLICY=baseline: 7 of 7 (oldest version rule 3 allows; fallback set fewest and oldest,
  named as released; no set within slots; walk to the end then from the top; fallback on the first exposure;
  then the next).
- continuity3.py on POLICY=baseline, 754 lines: kill and start at day 20 the same as uninterrupted; export/import
  the same; upgrade from the closed stage-2 service (03c738f) at day 20: 481 of 481 later answers the same.
- dfreplay replay-3.json: 10 of 10 stored-kept.
- dfencode encode-3.json, 7 id values: 20 of 20 accesses each.
- dfmutate of a genuine stage-3 export (requires, yank, freeze, plan, a later scan): 130 of 130 refused, state
  unchanged, read through GET /exposures?as_of=1; 120 of 120 through GET /deployments/d2?as_of=1.
- closed sets (verification/stage-3/seen.md): 15 of 15 inside with the new elements; 3 again inside on a state
  taken over from a stage-2 document.
- cross pass (verification/stage-3/cross.md): 106 of 106 meetings tested; the six changed files read whole.
- diff read stage-2/app..stage-3/app (by the verifier and by a separate blind reader): nothing shaped to the
  checks; F1-F3 come from it (planner.py MAX_SET = 8 at line 25; complete() caches a set or None under the
  versions after the plan, without the packages the deployment already moved, lines 395-431).
- not run in this fast tier: dflimit 3 with verification/limits-3.txt, the full-volume stage-2 import test; both
  run in the fix round, as the fix touches the planner.

## AUDIT a568eaf, taken in
- no finding against a statement: nothing to accept or reject. Its checks (probes_s3 61 of 61, probes_s2 72 of 72,
  in-place starts from 03c738f and 438e7b6, import2 22 of 22, past_keep pass) agree with mine; its rule-4
  brute-force search covers the specification's example, not sets over 8 upgrades nor deployments with equal
  versions after the plan, so it does not meet F1-F3.
- quality ACCEPTABLE (mean 64.15 over 7 cases with a gap; base equal to its baseline on 8 of 8; latency max 0.281 s).

## Open risks (no failing case; not part of this BLOCK)
- open: rule 4 ends at PLAN_STOP (0.7 s after the request's arrival) and after SEARCH_CAP sets tried; a plan cut
  there can end short of slots while a set closes an exposure. No case under the stated limits shows it yet.

warn: PLAN_SETS and PLAN_STOP are read from the environment but not listed in RUN.md beside the other PLAN_*.

Statements covered: S-1.1 to S-1.84, S-2.1 to S-2.46, S-3.1 to S-3.47 through the battery (register-3.md), the late
tests and the commands above; S-3.28, S-3.34, S-3.41 left unchecked by their readings.
Modes run: default and base (POLICY=baseline).
