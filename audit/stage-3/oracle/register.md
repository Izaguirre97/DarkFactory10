# Oracle register, stage 3 (auditor)

This is my own reading of the stage-3 specification, written before I read the Builder's stage-3 code. Ids follow the Verifier's `verification/statements-3.md` where we name the same statement; "A3-n" marks points I add. Marks: E explicit, I implied, O open (with the reading in force, if any).

## What the oracle computes (`oracle/model3.py`, in process, behind the simulator's service interface)

- **Requirements:** stored per (package, version in the ecosystem's order). A running version requires what the release that is the same version lists; with no such release, nothing (S-3.6).
- **Holds:** the deployment runs the required package at a version inside the range. Not running means it does not hold (S-3.6, S-3.7).
- **via:** top-level means no package the deployment runs requires it, whether or not the requirement holds (S-3.10). Reachability follows edges between running packages only. Names are sorted as strings, with no repeats; a cycle with no top gives [] (S-3.11, S-3.12).
- **Rule 3:** after a deployment's upgrades are applied together, every requirement of a moved package, or on a moved package, holds (S-3.14). Slots are counted as in stage 2.
- **as_of:** a snapshot of what stands at the end of each day, taken when the first request of a later day is accepted. Its exposures carry the version and via they had then. exploited = exploited_day ≤ as_of, overdue = as_of > fix_by. Summary weights use as_of's criticality. A deployment shows the criticality and windows at as_of and its latest scan up to as_of (S-3.21..S-3.25).
- **Starting policy** (`baseline3`, the reference for `--base-ref`; S-3.36, S-3.37, S-3.38, S-3.47):
  1. The list is the open exposures on eligible deployments (in window, not frozen), heaviest weight first, then deployment id and advisory id, as in §14. An exposure the plan's upgrades already close is dropped from it.
  2. A walk goes through the list to its end. For each exposure whose package is not yet moved in the plan, it adds the oldest released, unyanked, newer version that closes the exposure, keeps the plan within slots, and leaves rule 3 holding. An exposure with no such version is passed over.
  3. After a walk that added something, the next walk starts from the top.
  4. After a walk that added nothing: take the first exposure on the list for which a set of upgrades of its deployment closes it, within slots and allowed by rule 3. Among the sets with the fewest upgrades, take the one with the oldest versions, compared package by package in package order (S-3.38). Add it and walk again.
  5. Stop when there is no such set.
  6. The set search mends the first broken requirement, by moving the required package into its range or the requiring package to a newer release, each package at most once. It searches breadth-first by set size, so it finds the fewest upgrades.
- **Agreement with the official tool:** `world_3.World(...).play()` and `world_3.audit` pass on every case I ran (t1–t4, q1–q2, the acceptance bench). That covers the simulator's rule 3, its exact rule-4 search on every day with free slots, the via of every listing, and the as_of reads of exposures, summary and every deployment on day 0, every seventh day and the day before the last.

## My marks, and points I add

- S-3.1..S-3.4: E. S-3.5: I. S-3.8: O (reading S-3.8: an `ecosystem` field in an entry is 422). S-3.41: O (reading: open and unchecked).
- S-3.10: E. The parenthetical "whether or not the requirement holds" is I: "requires" is defined by what the release lists, not by whether it holds.
- S-3.14: E. S-3.15: E. S-3.19: I. A requirement already broken that touches no moved package does not constrain the plan; the world checks only moved packages (`broken`: `key in moved or dep in moved`).
- **A3-1 (I):** a package may move at most once per deployment per plan (rule 3 of §1). A set for rule 4 therefore never moves a package the plan already moves (S-3.44).
- **A3-2 (I):** with as_of the state used is the one after every accepted request of days ≤ as_of. A refused request leaves no trace (S-3.26). A day with no request shows the state of the last earlier day, with exploited, overdue and weights taken on as_of itself.
- **A3-3 (I):** risk with as_of uses the criticality at the end of as_of (changes up to as_of). The world's `risk(day, …)` does the same.
- S-3.20, S-3.28, S-3.29: as read by the Lead (S-3.28 and the second half of S-3.29 open and unchecked).
- S-3.31, S-3.32: E. S-3.46: O (reading: the exporting service's highest accepted day). S-3.34: O (reading: open and unchecked).
- S-3.36: E. S-3.37: E. S-3.38 and S-3.47: O (readings in force, binding the base mode only).
