# Stage 3: readings of the specification (verifier)

Two blind readings (A and B), each by a pass that saw only `dfspec 1..3` and nothing under verification/ or stage-3/.
Then the reconciliation against statements-3.md, and the adversarial pass (B was asked for the wrong implementation
each rule must catch).

## Reconciliation (A, B and the list against the text)
- Both readings agree with S-3.1..S-3.40 on every explicit point: requires (<= 10, other package, once, unreleased allowed,
  record shows [] ), holds (inside the range; never for an unrun package), top-level by listing not by holding, via in
  package order without repeats, [] in a rootless cycle; rule 3 checked on the combined after-state of one deployment;
  rule 4 by sets of one deployment; as_of 0..highest accepted, 422 after limit and after, end of day, exploited and
  overdue at as_of, weights with the criticality then; deployment as_of with last_scan_day null; stage-2 import.
- Added from the readings: S-3.41 (requires null, open, both readers), S-3.42 (unknown or missing fields of a requirement,
  §4; requires kept in order and as written), S-3.43 (a via change does not reopen), S-3.44 (rule 4's set counted on top of
  the plan, slots, freezes, yanks, one deployment), S-3.45 (stage-2 repeats without requires; via [package] after it),
  S-3.46 (open: "highest day the document records", reader A), S-3.47 (open: where the walk starts again, reader A).
- Kept open with two readings surviving: S-3.8 (ecosystem in a requirement: A says 422 as an unknown field, or accepted
  when equal), S-3.28 (as_of text forms), S-3.29 (404 against 422), S-3.34 (as_of bound after a stage-1 import),
  S-3.38 (policy ties).
- Dropped: reader A's "as_of on other endpoints" (no plausible client relies on it, the text names three routes); reader
  A's yank answer with requires (the yank record is not a release record: S-2.25 fields, unchanged).
- Where two sentences meet (A, a1-a12), each is placed: a1 -> S-3.45; a2 -> S-3.46; a3, a4, a6, a10 -> S-3.47 and S-3.38
  (baseline only); a5 -> S-3.10 and S-3.19; a7 -> S-3.22; a8 -> S-3.3; a9 -> S-3.29; a11 -> S-3.15 and S-3.44; a12 -> S-3.34.

## Adversarial pass: what the text requires that no supplied test is likely to ask
- via: diamond (one root, no repeat), chain (root only), failing requirement still an edge, unrun middle package,
  cross-ecosystem same name, ordering by character ('a-b' before 'a1'), rootless cycle [].
- rule 3: target requiring an unrun package never allowed; an old broken requirement between packages not upgraded does
  not block; a non-upgraded package's requirement on an upgraded one; the worked example exactly (slots 2 -> may be
  empty; slots 3 -> the trio, libz 2.0.0 never).
- rule 4: a set needing more slots than remain does not count; shared slots make the trio of two wren deployments fit
  in 3; frozen day and yanked companion.
- as_of: closed exposures shown at an earlier day, reopened ones with the old opened_day and fix_by, same-day last scan
  wins, publication and exploited boundaries, overdue at as_of == fix_by false, criticality changed later not used,
  refused and stale requests never in the past, pagination and ecosystem filter inside the past, as_of == highest equal
  to the live answer, history through a kill and an export/import.
- stage-2 import: repeats byte for byte without requires, via [package], as_of below the document's day 422.
