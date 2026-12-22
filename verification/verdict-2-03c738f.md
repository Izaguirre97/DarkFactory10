VERDICT stage 2 rev 03c738fbb936dae329f8fceb36976c06cb638b45 PASS

claimed stage: 2
audit: 414ec68
counts: no
readings: S-2.7, S-2.31 (STATUS.md 7c0e9fa); S-2.45, S-2.46 (STATUS.md a6bf1dc); closed sets of stage 1 extended (STATUS.md 20aeb2a); stage-1 readings carried

## Commands run on 03c738f (dfstage view, dfserve 2 CPU / 3 GiB as declared)
- readiness receipt of this product (builder, 01:20:51Z, tree 6efc6697e45c; 4e6cf08 and 03c738f differ only in plan/): pass.
  - battery seal 340cc73: 156 of 156 in 2 modes (default, POLICY=baseline); worlds 22 of 22; limits pass; interface clean.
- own run, tools/ready 2 --rev 03c738f: readiness pass, own limit run pass, own conformity pass 144 of 144.
- own limit run, dflimit 2 --rev 03c738f (verification/limits-2.txt, limits_run2.py): STATUS ok pass.
  - every declared count at once with packages of all four ecosystems, other writings, 300 yanks and 60 freezes;
    a stage-1 export at full volume imported first; 50 in flight on every kind of write and read.
  - (same product run on a3775402a5ab: worst request 0.133 s of 1 s, reset/import 2.324 s of 10 s, start 1.376 s of 60 s.)
- the stage-1 export at full volume (stage1_big_export.json.gz, from 438e7b6) imported alone: 204 in 2.151 s; summary
  day 179, 10,255 open exposures, all plain; day 179 already_planned; a plan for day 180 in 0.013 s.
- late tests of stage-2/tests (after the seal), on the served revision with a real kill (KILL_CONTAINER):
  test_cross 15 of 15 (restart with kill and start, stage-1 import then kill, 50 concurrent yanks, freezes and plans,
  the stage-1 import and the dashboard timed), test_dashboard_browser 1 of 1 (headless Chrome: before open, wrong
  tokens, open, the five summary values, the first 50 rows in order, filter on every option, refresh keeping token and
  filter, a wrong token after open hides the fleet).
- continuity2.py, a 40-day scenario of 388 lines with all four ecosystems, other writings, yanks and freezes:
  - kill and start at day 20: 246 of 246 later answers the same as uninterrupted, 0 repeats differing;
  - export/import at day 20: 246 of 246 the same, 0 repeats differing;
  - upgrade: days 0-19 on the closed stage-1 service (438e7b6), its export imported at day 20: 246 of 246 the same,
    every stage-1 answer repeated exactly (0 differing).
- dfreplay replay-2.json: 12 of 12 stored-kept (yanks 200/409/422, freezes 201/404/stale, same-version 409, other
  writing in a scan, shared-slot plan).
- dfencode encode-2.json, 7 id values (a:b, dep:001, ., .., -x_y.z, A.b:c-d_e, x:y:z): 15 of 15 accesses each,
  freezes and the ecosystem filter included.
- dfmutate of a genuine stage-2 export (ecosystems, yank, freeze, plan): 126 of 126 refused, state unchanged, read
  through GET /exposures and through GET /deployments/d1 (the export itself changes form on import: the journal is
  recompressed, so the export is not used as the state read).
- mutate_stage1_doc.py: a genuine stage-1 document changed one field at a time, 200 of 200 refused by the stage-2
  service, state unchanged; the genuine document (and its compact re-serialisation) accepted.
- baseline_probe.py on POLICY=baseline: 3 of 3 (oldest closing version as released; yanked oldest skipped and a frozen
  deployment not planned; with the slots full an exposure joins a held slot, others passed over and the walk goes on).
- freeze_stress.py: every bound at once, then 6,000 freezes (20 per deployment): worst plan 0.064 s, worst freeze 0.047 s.
- closed sets seen on 03c738f (verification/stage-2/seen.md), with the new elements: all 13 sets inside, the
  stage-1 sets as extended by the reading of 20aeb2a (statements-2.md b43c6e9); again inside on a state taken over
  from a stage-1 document and grown with stage-2 writes (verification/stage-2/seen2_s1.py). The four first runs of error_codes, exposure_fields, advisory_fields and
  upgrade_fields were measured before that extension; they stay in seen.md marked superseded, the reruns beside them inside.
- cross pass (verification/stage-2/cross.md): 123 of 123 meetings tested, every element apart with its reason; the four
  changed files of stage 1 read whole (app/server.py 49 hunks, app/core.py 45, app/planner.py 20, RUN.md 5).
- diff read 438e7b6..03c738f (stage-2/app, by the verifier and by a separate blind reader): versions.py follows the
  three grammars and orders; nothing shaped to the checks (no literal ids, tokens or harness detection; environment
  limited to the stage-1 variables).

- AUDIT 414ec68 accepted: no finding against a statement (probes_s2 72 of 72; stage-1 probes 93 of 96, the 3 others
  expecting bodies without ecosystem, which the reading of 20aeb2a allows; kill, encoded ids and the stage-1 import 16 of
  16), quality ACCEPTABLE (mean 51.59 over 7 cases with a gap, base equal to the reference baseline on 8 of 8).
  Its interface items I-1 to I-4 are rubric lines of the interface lane, not statements: the specification leaves the
  visual design to the team, the interface tool gives RESULT pass on the Builder's states, and I-1 (a 34 px overflow of a
  long version at 375 px) was measured on the Auditor's own states. Taken as warn lines below.

Statements covered: S-1.1 to S-1.84 and S-2.1 to S-2.46, through the battery (register-2.md), the late tests and the
commands above; S-2.7 and S-2.45 left unchecked by their readings.
Modes passed: default and base (POLICY=baseline).

## Table
area: scope | checks 17 | passed 17 | new 2
area: delivery | checks 3 | passed 3 | new 3
area: limits | checks 6 | passed 6 | new 4
area: restart | checks 7 | passed 7 | new 6
area: days | checks 7 | passed 7 | new 4
area: versions | checks 18 | passed 18 | new 12
area: runtime contract | checks 14 | passed 14 | new 4
area: access | checks 10 | passed 10 | new 3
area: releases | checks 5 | passed 5 | new 3
area: advisories | checks 6 | passed 6 | new 3
area: deployments and scans | checks 6 | passed 6 | new 2
area: exposures | checks 13 | passed 13 | new 2
area: plans | checks 12 | passed 12 | new 8
area: risk and summary | checks 6 | passed 6 | new 2
area: repeats | checks 13 | passed 13 | new 7
area: state transfer | checks 7 | passed 7 | new 5
area: concurrency | checks 6 | passed 6 | new 4
area: ecosystems | checks 10 | passed 10 | new 10
area: yanks | checks 8 | passed 8 | new 8
area: freezes | checks 8 | passed 8 | new 8
area: stage-1 upgrade | checks 5 | passed 5 | new 5
area: interface | checks 4 | passed 4 | new 4
closed: error_codes | ok
closed: exposure_fields | ok
closed: deployment_fields | ok
closed: advisory_fields | ok
closed: summary_fields | ok
closed: upgrade_fields | ok
closed: error_codes_2 | ok
closed: ecosystems | ok
closed: exposure_fields_2 | ok
closed: package_entry_fields | ok
closed: upgrade_fields_2 | ok
closed: exposure_row_state | ok
closed: ecosystem_options | ok

warn: the service restarted on a stage-1 data directory in place would read its one-line journal as pairs and cut it;
the specification hands a stage-1 state over through POST /_test/import only, which passes, so this is no finding.
warn: I-1 of AUDIT 414ec68, at 375 px a version with no break point (1.1.1-beta.11+build.4) runs past its row card and
the page scrolls sideways; the interface lane can wrap it.
warn: I-2 to I-4 of AUDIT 414ec68 (the views below the 50 rows, fix-by as an absolute day, a generic look) are matters of
the interface rubric, left to the lane.
