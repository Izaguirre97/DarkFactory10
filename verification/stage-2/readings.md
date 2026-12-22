# Readings of stage 2: two blind readings, reconciliation, adversarial pass

Reading A and reading B were made by two passes that saw only the stage-2 text, not each other nor
statements-2.md. The reconciliation below compares them with statements-2.md and the text.

## Agreed with statements-2.md
Ecosystems (S-2.1..S-2.6), versions and the three orders (S-2.8..S-2.19), shared slots (S-2.20..S-2.23),
yanks (S-2.25..S-2.27), freezes (S-2.28..S-2.30), the stage-1 import (S-2.32..S-2.34), the dashboard
(S-2.35..S-2.42), the starting policy (S-2.24). Reading A's 27 example chains of the three orders were run
through the test oracle (stage-2/tests/kit2.py compare): no disagreement.

## Differences, argued against the text
- Empty `?ecosystem=` (A b, B): already open as S-2.7; the Lead's reading leaves it unchecked.
- Unknown deployment of a freeze against stale_time (B): already open as S-2.31; read as after stale_time.
- `"ecosystem": null` (A c, B): two readings survive ("Without it" / "Any other value"): new open S-2.45.
- A yank's version text that is not a version (A d): the list "(a release, a range, a scan)" names no
  yank, and a yank's version "names a released version": 422 or 409 unknown_release both survive: new
  open S-2.46, proposed 422.
- Import replay "exactly" against "every record carries its ecosystem" (A a): not open. "A response
  completed before the export is repeated exactly as it was" is specific to repeats; records read after
  the import carry the ecosystem (S-2.33, S-2.34).
- A yank's day and "from the yank on" (A e, B): the stage-1 day rules apply to every write; a plan asked
  after the yank does not use it. Plans asked before keep their answer (S-1.68). Not open.
- Starting policy when the slots are full (A f): "the oldest that closes the exposure and leaves the
  plan's upgrades taking at most slots slots" admits a newer version already holding a slot; passed over
  only when none does. Checked in POLICY=baseline at judging, not by the battery.
- Same version written differently in two releases (B): S-2.9 and S-2.10, already_released. Not open.
- Freeze overlaps, the precedence of 422 before 404 (B): §4 order (body before state); overlaps are
  each a freeze (S-2.30 "each of its freezes"). Not open.
- Dashboard: refresh token, loading display, filter before open (A i, B): no statement; the closed
  statements S-2.36..S-2.42 are what dfui/dfwalk check; the rest is undescribed (open risk at most).

## Adversarial pass: what the text requires that no supplied test asks
- Plain upgrades to one version never share a slot (test_plain_slot_each).
- Rule 4 counts slots: a plan stops short of a free shared slot (test_shared_slot_non_plain).
- The yank answer names the release as released (test_yank_answer); the upgrade likewise (test_records_keep_text).
- A repeated yank is the stored 200, not already_yanked (test_yank_freeze_repeats).
- Stage-1 answers replayed in their stage-1 shape after the import (test_import_stage1_document).
- Exposure rows of the chosen ecosystem are the first 50 of that ecosystem, not of all (dfwalk at judging).
- Every count at its bound with all four ecosystems, alternate writings, yanks and freezes (test_hard_search_ecosystems_full_volume).
