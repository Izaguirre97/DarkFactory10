# AUDIT stage 1 rev 438e7b65ba0d6cea659e04422c10cd905d49295e (auditor)

Revision: READY 438e7b6 (product stage-1/ at 3becd4e), judged on the read-only checkout of `dfstage view 438e7b6` (/tmp/df-views/438e7b65ba0d). This is the audit after the BLOCK of 4eaef75.

## What changed since 4eaef75

`git diff --stat 4eaef75 438e7b6 -- stage-1`: `app/server.py` (+69/−11) and `RUN.md` only; the planner and core are unchanged. The changes are three:
- paths are decoded once, and the canonical path is used for routing, the journal, replay and key comparison;
- 422 refusals under a valid key are stored;
- answers are written with sorted keys.

These touch every keyed request, restart replay and export/import, so I reran all of those. The plan and the measure should not move, and I confirmed they did not, case by case.

## Earlier findings

- **F1 (S-1.13, Verifier): fixed.** My probes3 resets with ids `dep:001`, `t:1` and `A:1` and sends them percent-encoded in paths: a scan on `dep%3A001`, exploited on `A%3A1`, and `/exposures?deployment_id=dep%3A001&after=dep%3A000/A%3A0`. Then SIGKILL (`dfserve --kill`) and `--start`. The service is back in 0.5 s, with the same deployment record and the same exposures, and the scan's key replays its first answer.
- **F2 (S-1.82, Verifier): fixed.** The same state, then export, reset and import: 204, the same deployment and exposures, and the scan's key replays.
- **A1-1 (S-1.78, reading A1-1): fixed.** As the feed, key A11 with version "bad" gives 422. After a kill and a start, the same key and body give the same 422. The same key with a valid body gives 409 idempotency_key_reuse. The same key with another invalid body gives a fresh 422, as §4 orders.

## Regressions

None found:
- probes.py: 96 of 96;
- probes2.py: 11 of 11 before the kill and 6 of 6 after it (summary, exposures, deployment, the plan's and a release's keys, and the highest day);
- probes3.py: 4, 3 and 8 checks, all pass.
The Builder's claim that two encodings of one id count as the same path for key reuse is not re-checked by me.

## Quality

Quick reading of this READY (audit/stage-1/quick.txt, 2 cases), signed:

STATUS ok ACCEPTABLE cases 2 direction min limit 1s

Full run, the auditor's 8 private acceptance cases, `--clamp --limit 1 --base-ref`:

STATUS ok ACCEPTABLE cases 8 direction min limit 1s

`SCORE mean 48.7531 of 100 over 7 case(s) with a gap; cases at 0: 0; lowest: a7-low.json`. `BASEREF 8 of 8 case(s) with the product base within 0 of the reference baseline`. `LATENCY max 0.04 limit 1`.

Each case's base and default loss equals the 4eaef75 run exactly, so the table and the shortfall ranking of audit/stage-1/audit-4eaef75.md stand. The avoidable share against the foresight reference, larger first:
1. a7-low: 16.3% of base, foresight only.
2. a2: 1.9%; a1: 1.8%.
3. a8: 0.7%; a3, a4 and a5: 0.6% each.

D5 (plausible, not traced): on the 300-deployment cases, a5 and a8, the product loses 0.4% and 0.2% of base more than my no-foresight reference.

## Interface

None at stage 1.
