# AUDIT stage 2 rev 03c738fbb936dae329f8fceb36976c06cb638b45 (auditor)

Revision: READY 03c738f (product stage-2/ at 4e6cf08), judged on the read-only checkout of `dfstage view 03c738f` (/tmp/df-views/03c738fbb936), served by dfserve at 2 CPU / 2 GiB. Oracle: audit/stage-2/oracle (register; orders2.py, agreeing with world_2 on 339,856 pairs; model2 and probes). Readings applied: S-1.*, A1-1, S-2.7, S-2.31, S-2.45, S-2.46 and the closed sets of 20aeb2a.

## Findings

No finding against a statement.
- probes_s2.py: 72 of 72. Ecosystems; versions of each ecosystem, valid and invalid; 64 and 65 characters; the same version written another way is 409 already_released; package order; exposures filtered by ecosystem; yanks, including a malformed version (422) and a respelled version (named as released); freezes (own, foreign, bounds, role); plans skip frozen deployments and yanked targets; one slot carries four deployments of one wren package (rule 4 in slots).
- Stage-1 probes: 93 of 96. The 3 that fail expect the stage-1 bodies without `ecosystem`; stage 2 adds that field by design, and the reading of 20aeb2a covers it.
- Kill and start (probes2): 11 of 11 before, 6 of 6 after. Encoded ids across a kill and an export/import (probes3): 8 of 8.
- **Stage-1 export imported into stage 2** (oracle/import1.py, the closed stage-1 service at 438e7b6 exporting): 16 of 16.
  - Import gives 204.
  - Seven keyed answers repeat byte for byte: release, advisory, scan, a keyed 422, plan and token.
  - The package becomes plain. The exposure keeps opened_day 2 and fix_by 32.
  - The day, the new token, the plan days and the next plan continue.

## Quality

Quick reading of this READY (audit/stage-2/quick.txt, 2 cases), signed:

STATUS ok ACCEPTABLE cases 2 direction min limit 1s

Full run on the auditor's 8 private acceptance cases, `--clamp --limit 1 --base-ref` (auditor reference stage-2 baseline):

STATUS ok ACCEPTABLE cases 8 direction min limit 1s

`SCORE mean 51.5868 of 100 over 7 case(s) with a gap; cases at 0: 0; lowest: a7-low.json`. `BASEREF 8 of 8 case(s) with the product base within 0 of the reference baseline`. `LATENCY max 0.0387 limit 1`.

| case | base | product | score | group ref | product − group |
|---|---|---|---|---|---|
| a1-default | 34,647,396 | 17,014,741 | 50.9 | 16,969,594 | +45,147 (+0.1% of base) |
| a2-default | 62,576,514 | 24,971,712 | 60.1 | 25,221,887 | −250,175 (−0.4%) |
| a3-default | 39,495,629 | 15,562,296 | 60.6 | 15,383,963 | +178,333 (+0.5%) |
| a4-default | 71,705,006 | 25,850,608 | 63.9 | 25,809,006 | +41,602 (+0.1%) |
| a5-largest | 138,930,450 | 58,135,529 | 58.2 | 57,968,685 | +166,844 (+0.1%) |
| a6-least | 0 | 0 | no gap | 0 | 0 |
| a7-low | 43,658 | 40,274 | 7.8 | 40,274 | 0 |
| a8-wide | 147,057,275 | 59,308,624 | 59.7 | 59,107,812 | +200,812 (+0.1%) |

The product's base equals my reference stage-2 baseline on every case.

**Shortfall, sorted by whether anything could have avoided it.** Against my no-foresight group reference, the product is within 0.5% of base on every case and better on a2. The avoidable share, larger first:
1. a3: 0.5% of base.
2. a8: 0.1%; a5: 0.1%; a1: 0.1%; a4: 0.1%.
3. a7 and a6: none.

D1, D2, D4 and D5 of the diagnosis are carried by this product. What remains is unavoidable by my reference: the windows, and slots that bind. My reference teaches little more until it gains foresight.

## Interface

Run first, before reading DESIGN.md: `dfui` at 375, 768 and 1280 on the Builder's states file (17 states, measures clean, look open in my run only; the Builder's receipt for 4e6cf08 is RESULT pass) and on my own (seeded world_2 fleets, the largest with 300 deployments over 40 days). I looked at every sheet and the full captures of fleet and largest; the files are in audit/stage-2/ui/03c738f/.

Judge (`dfwalk --judge`, state fleet of my states file): `NOTE interface 2.0/10, mean of 2 readings of the blind judge with fresh screens (2, 2)`.

Defects found:
- **I-1 (craft, 375 px): horizontal scroll.** In state largest, scrollWidth is 393 against a clientWidth of 375. The span "1.1.1-beta.11+build.4" runs 34 px past its panel (largest-375.png). A version with no break point does not wrap in the stacked row card.
- **I-2 (first look, every width): the answers sit under the required list.** The views (Today's "Fix first" and "Falls due next", Deployments, Advisories, Packages, and every detail view) render after the 50-row exposure list. They start about 3,500 px down at 1280 (fleet-1280.png) and further at 375 (largest-375.png).
  - A deployment or advisory link in a row changes that view out of sight. The blind judge read this as "links do nothing".
  - The first screen shows the summary and rows in the service's order, under a page that promises "what to fix first".
- **I-3 (readable values).** The summary counts 5 exploited, but none of the first 50 rows is exploited, and nothing on the first screen leads to them. Fix-by shows as an absolute day only in the rows; days left appear only in the lists far below.
- **I-4 (identity).** A generic navy header and white cards; nothing shows this product's own data (ecosystem, slot groups, windows).
- Fixed since walk 0: the empty "Try again" banner. `[hidden]{display:none!important}` now beats `.note{display:flex}`.

Rubric (0–10):

| line | score | what fails |
|---|---|---|
| First look | 4 | I-2: at every width the first screen is the form, the five figures and rows in service order; what to fix first is below 50 rows. |
| Readable values | 6 | Figures are grouped by spacing with the text plain (good). I-1 clips a version. I-3: fix-by is an absolute day in the rows. |
| Identity | 4 | I-4. |
| States | 7 | Before open, error (team and empty token), waiting (controls disabled, "Reading the fleet…"), empty, no match, refreshed (the change line) and failed (the note keeps the last reading with its time) are distinct, each with its action. |
| Craft | 6 | I-1 overflow at 375 in the largest state; otherwise the tool finds no small target, no contrast or focus fault and no inline style. |

## Interface lane

Walk 0 (base, 5849a7b): adopt 3/10. The judge note of this READY is 2/10.

The lane's first patch, T6 (a Teams view: one row per team with open, overdue and exploited counts and summed weight, totals checked against the summary, and a page per team), is being rebuilt on 4e6cf08 and goes to the Builder in a NOTE.
