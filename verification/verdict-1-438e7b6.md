VERDICT stage 1 rev 438e7b65ba0d6cea659e04422c10cd905d49295e PASS

claimed stage: 1
audit: 08cf306
counts: no
readings: S-1.40, S-1.44, S-1.57, S-1.71, S-1.80 (STATUS.md 1835272); A1-1 refusal keys (STATUS.md 667eb11)

## The findings of the BLOCK of 4eaef75, rerun on 438e7b6
- F1 (S-1.13): fixed. `encoded_restart.py` gives kill_same true: dep:001 is scanned on `dep%3A001`, then kill and start.
  The record is the same and the scan's key replays its first answer.
- F2 (S-1.82): fixed. `encoded_restart.py` gives import_same true: export, reset, import, 204, and the same record.
- A1-1 (S-1.78): fixed. `a1_probe.py` passes 14 of 14:
  - a keyed 422 is replayed byte for byte;
  - the same key with a valid body, or on another path, is 409 idempotency_key_reuse;
  - this holds after a kill and start, after export/import, and on an encoded or lower-case-encoded path.
- The open risk of 4eaef75 (the same id encoded differently) is closed: the canonical decoded path is used, and
  `dep%3a001` after the restart is the same path.

## Commands run on 438e7b6 (dfstage view, dfserve 2 CPU / 2 GiB)
- readiness receipt (builder, tree 31eafa567480): pass.
  - battery seal 703f40c: 104 of 104 in 2 modes (default, POLICY=baseline).
  - worlds 22 of 22; limits pass.
- own conformity run (tools/ready 1 --rev 438e7b6): CONFORMITY pass 94 of 94.
- own limit run (dflimit 1 --rev 438e7b6, verification/limits-1.txt): STATUS ok pass.
  - 50 of 50 in flight; every declared count at once.
  - Worst request 0.146 s of 1 s, reset/import 2.170 s of 10 s, start after kill 2.271 s of 60 s.
- dfreplay replay-1.json: 12 of 12 stored-kept.
- dfmutate of the genuine export: 200 sent, 200 refused, 0 accepted, 0 state changes.
- dfencode encode-1.json, 7 values (a:b, dep:001, ., .., -x_y.z, A.b:c-d_e, x:y:z): 11 of 11 accesses each.
- continuity.py, a scenario of 318 answers:
  - kill midway: 318 of 318 the same as uninterrupted;
  - export/import midway: 318 of 318 the same.
- closed sets seen on 438e7b6: error_codes, exposure_fields, deployment_fields, advisory_fields, summary_fields,
  upgrade_fields: all inside.
- Diff read 4eaef75..438e7b6 (app/server.py, RUN.md): split_path and a canonical path; keyed 422 stored and journaled
  with its raw body; answers serialized with sorted keys. Nothing shaped to the checks.
- AUDIT 08cf306 accepted: no finding, F1, F2 and A1-1 reproduced as fixed, quality ACCEPTABLE (mean 48.75 over 8 cases).
  Its D5 is a plausible shortfall of quality against a reference, not a statement; not a finding.

Statements covered: S-1.1 to S-1.84, through the battery (register-1.md) and the commands above.
Modes passed: default and base (POLICY=baseline).

## Table
area: scope | checks 15 | passed 15 | new 15
area: delivery | checks 3 | passed 3 | new 3
area: limits | checks 3 | passed 3 | new 3
area: restart | checks 5 | passed 5 | new 5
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
area: repeats | checks 22 | passed 22 | new 22
area: state transfer | checks 6 | passed 6 | new 6
area: concurrency | checks 3 | passed 3 | new 3
closed: error_codes | ok
closed: exposure_fields | ok
closed: deployment_fields | ok
closed: advisory_fields | ok
closed: summary_fields | ok
closed: upgrade_fields | ok

warn: a keyed request whose body is not valid UTF-8 is stored as text with replacement characters. After a restart
its repeat may compare on a parsed value instead of its text. No plausible client sends such a body twice.
