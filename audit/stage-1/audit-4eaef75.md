# AUDIT stage 1 rev 4eaef75b99dd621f589ce70d571c14eddfa39ede (auditor)

Revision: READY 4eaef75 (product stage-1/ at a978c9c), judged on the read-only checkout of `dfstage view 4eaef75` (/tmp/df-views/4eaef75b99dd). Oracle: audit/stage-1/oracle (register, reference model, probes), built before the product's code was read.

## Findings

- **A1-1 (§12, open reading; not exercised by the simulator).** A key first used on a request refused with 422 (and, by the product's own note, 401/403/404) is not stored, so the same key with another body is accepted.
  - Statement: §12 "Repeating a request with the same key and the same body returns the first response again ... That includes a first response that was a refusal. The same key with a different body or on a different path is 409 idempotency_key_reuse."
  - Reproduce, as the feed: `POST /releases` with `Idempotency-Key: K422` and body `{"package":"libc","version":"bad","day":20}` gives 422. The same key with `{"package":"libc","version":"1.0.0","day":20}`: expected 409 idempotency_key_reuse, actual 201 and the release is made.
  - The Builder's READY names the choice ("401/403/404/422 are not stored"). §4 puts the body check before the repeated key, which leaves room for either reading. Lead: a reading is needed; it is not a quality matter.
- No other finding. My probes (oracle/probes.py, 96 checks) all pass: auth and permission order, the 422 forms (versions, names, ranges, unknown fields, reset), stale_time and its order after 404/422, the error codes of §5–§10, paging and team scoping of /exposures, summary arithmetic with exploited ×10, plan rules 3 and 4 on a hand case, tokens (old one unknown, held or once-held is token_taken, keys follow the caller), export and import (a foreign document is 422; summary and keys survive).
- Lifecycle probes (oracle/probes2.py) pass: opened by publication; a scan inside the range keeps opened_day and shows the new version; a change keeps fix_by; a closing scan, then a downgrade, open a new exposure; overdue ×5 in the summary; a stale refusal and a plan repeat with their keys after the day moved on.
- A kill (`dfserve --kill`, SIGKILL) then `--start`: summary, exposures, the deployment, keyed answers (a plan and a release) and the highest accepted day all survive.

## Quality (the measure of the evaluation note)

Quick reading of this READY (audit/stage-1/quick.txt, 2 cases), signed: `STATUS ok ACCEPTABLE cases 2 direction min limit 1s`

Full run, the auditor's 8 private acceptance cases (4 of the default size; the largest; the least, 1/1/1/1/1; a low one; a wide one), both modes, `--clamp --limit 1 --base-ref` (auditor reference baseline):

`STATUS ok ACCEPTABLE cases 8 direction min limit 1s`. `SCORE mean 48.7531 of 100 over 7 case(s) with a gap; cases at 0: 0; lowest: a7-low.json`. `BASEREF 8 of 8 case(s) with the product base within 0 of the reference baseline`. `LATENCY max 0.1275 limit 1`.

| case | base | product | score | unit ref (no foresight) | foresight ref | product − foresight |
|---|---|---|---|---|---|---|
| a1-default | 74,435,626 | 32,716,591 | 56.0 | 32,825,257 | 31,386,870 | 1,329,721 (1.8% of base) |
| a2-default | 67,980,321 | 40,767,202 | 40.0 | 41,417,907 | 39,476,817 | 1,290,385 (1.9%) |
| a3-default | 63,592,860 | 29,181,721 | 54.1 | 29,195,487 | 28,798,353 | 383,368 (0.6%) |
| a4-default | 70,686,052 | 32,376,853 | 54.2 | 32,585,998 | 31,935,306 | 441,547 (0.6%) |
| a5-largest | 221,283,783 | 78,342,036 | 64.6 | 77,423,357 | 76,910,503 | 1,431,533 (0.6%) |
| a6-least | 0 | 0 | no gap | 0 | 0 | 0 |
| a7-low | 51,970 | 40,000 | 23.0 | 40,000 | 31,519 | 8,481 (16.3%) |
| a8-wide | 144,593,649 | 73,371,845 | 49.3 | 73,139,786 | 72,410,978 | 960,867 (0.7%) |

The product's base mode equals my reference baseline on every case. That is evidence that `POLICY=baseline` is exactly §14, and that the score uses the scorer's baseline.

## Shortfall, sorted by whether anything could have avoided it

What remains of the product's loss is mostly not avoidable by either of my references: exposures waiting for a window, and slots that bind. The avoidable share, measured against the foresight reference, larger first:

1. **a7-low, 16.3% of base.** A small fleet with slack slots. Foresight gains by upgrading before advisories publish. My no-foresight reference loses exactly what the product loses (40,000), so nothing known at plan time avoids it.
2. **a2-default, 1.9%; a1-default, 1.8%.** Foresight only (D4). The product beats my no-foresight reference on both.
3. **a8-wide, 0.7%; a3, a4 and a5, 0.6% each.** Mostly foresight.
   - On a5-largest (by 918,679, 0.4% of base) and a8-wide (by 232,059, 0.2%), the product loses more than my no-foresight reference. These are the only two cases with 300 deployments.
   - Plausible cause, not traced: the plan's 0.25 s compute guard, past which RUN.md says the rest of the candidates are ranked by today's weight. That would be D5, a fallback answering instead of the main path. To confirm, count the plans that pass the guard on a5.

Diagnosis items: D1 to D3 (target, unit candidates, ranking over the span to the next window) are carried by this product. Its loss is within 0.6–1.9% of base of my foresight reference on the default and large sizes, so my references teach little more here. D4 is foresight only. D5 is the plausible guard fallback above. The quality lane is closed in stage 1 (`dfimprove status 1`).

## Interface

None at stage 1 (evaluation note: interface: no).
