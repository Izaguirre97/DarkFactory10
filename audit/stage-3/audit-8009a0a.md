# AUDIT stage 3 rev 8009a0a01d84e338fbfed5ba03359f3080dae9be

Judged on the read-only checkout from `dfstage view 8009a0a` (/tmp/df-views/8009a0a01d84), served with dfserve. The product tree is ccb846e (product 5307f69615ad).

## Findings

None against a statement.

## Checks (all on the served READY)

- `audit/stage-3/oracle/probes_s3.py`: **61 of 61**. Covers:
  - requires: shown as given; [] when absent; 10 allowed, 11 refused; own package, a package twice, an ecosystem field (S-3.8), another field, no range, a bound that is no version, not a list; plain and heron bounds;
  - via: two tops, one top, a cycle with no top ([]), a top-level package naming itself;
  - the specification's plan example at 2 and 3 slots, with my own rule-3 check and a brute-force rule-4 search over every allowed set of one deployment;
  - as_of: days 0 to 9 for exposures, summary and deployments; exploited and overdue on as_of; criticality on as_of; last_scan_day null before the first scan; a refused stale scan leaving no trace; 422 for x, −1, above the highest day, 1.5 and empty; 404 for an unknown deployment before as_of (S-3.29); a team's own past; limit, after and ecosystem with as_of.
- `audit/stage-2/oracle/probes_s2.py`: **72 of 72** (stage 2 continues).
- A2-1 recheck, with `audit/stage-2/oracle/inplace23.py`:
  - stage 3 starts in place on a data folder written by 03c738f (the closed stage 2): **pass**;
  - stage 3 starts in place on one written by 438e7b6 (the closed stage 1): **pass**. A2-1 is fixed (1e36aad).
- `audit/stage-3/oracle/inplace3b.py`: 03c738f takes 11 accepted keyed requests (wren and plain releases, scans, two advisories, an exploit, a yank, a plan); then stage 3 starts in place on its folder. **pass**:
  - all 11 repeat byte for byte;
  - exposures are equal apart from the added via, and the summary is equal;
  - a plan of the next day continues, and as_of reads work.
- `audit/stage-3/oracle/import2.py`: an export of 03c738f imported into stage 3, **22 of 22**:
  - every keyed answer repeats byte for byte, the package stays plain, and via is ["libz"];
  - as_of below the document's highest day is 422 for exposures, summary and deployments (S-3.32); at that day it is 200;
  - the same wren version written another way is 409, stale time continues, the renamed token holds, and plans continue.
- `audit/stage-3/oracle/past_keep.py` on the state probes_s3 leaves (days 0–9): 52 reads of the past are identical after a container kill and start, and after an export imported into a second service. **pass** (S-3.40, S-3.35).

## Quality

Full run on my 8 private acceptance cases. Command: `dfquality --direction min --clamp --limit 1 --cmd 'worldcase {url} {case}' --cases <acceptance> --tuning audit/stage-3/tuning --folder <view>/stage-3 --rev 8009a0a --base-env POLICY=baseline --base-ref '<my model3 baseline> {case}'`

STATUS ok ACCEPTABLE cases 8 direction min limit 1s

- SCORE mean 64.15 over 7 cases with a gap; cases at 0: none; the lowest is the low case (9.5).
- Default size: 69.6, 80.8, 69.8, 79.6. Largest: 81.7. Wide: 58.0. Least: no gap (base 0).
- BASEREF 8 of 8: the product's `POLICY=baseline` equals my model3 baseline exactly on every case, under readings S-3.38 and S-3.47.
- LATENCY max 0.281 s (limit 1).

Against my references: the product loses less than my group3 reference on every case where I have both.
- At the default size: 71.7M vs 82.8M, and 55.2M vs 81.4M.
- On the low case: 50,533 vs 52,439.

So group3 does not show an avoidable share. The product values the expected exploit, which group3 does not. A reference that knows the whole case (the true exploit days and later releases) is my next step for the diagnosis. Until then I name no avoidable share.

Quick reading of this READY (receipt of the message tool):

STATUS ok ACCEPTABLE cases 2 direction min limit 1s

## Interface

None this stage (evaluation note: interface no).
