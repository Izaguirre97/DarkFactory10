# Stage 1 diagnosis (auditor), first version, at STAGE: against the §14 starting policy

The measure is the quarter's loss (§11); lower is better. The product does not exist yet, so this first version measures the shortfalls of the starting policy, the base every product starts from. The ledger against the product follows its first READY.

## References (the auditor's in-process model; it passes the simulator's `compare` and `audit` every day)

- **base**: §14 exactly. On every case, this is what the product's `POLICY=baseline` mode must lose.
- **unit**: no foresight. One upgrade per (deployment, package), to the newer release that leaves the least open weight on that package. Units are ranked by the weight they remove over the days until the deployment's next window, per day of that span. Rule 4 fill: while slots remain, add the best closing upgrade even when it removes nothing net.
- **foresight**: like unit, but it knows the whole case: future advisories (it may upgrade before publication) and exploit days.

| case | base | unit | foresight | unit vs base | foresight vs base |
|---|---|---|---|---|---|
| tuning/t1-default | 63,772,409 | 30,728,174 | 30,060,799 | −51.8% | −52.9% |
| tuning/t2-default | 76,019,721 | 31,186,303 | 30,369,229 | −59.0% | −60.1% |
| tuning/t3-largest | 263,485,461 | 88,141,124 | 85,508,574 | −66.5% | −67.5% |
| tuning/t4-small | 134,851 | 110,489 | 104,590 | −18.1% | −22.4% |
| quick/q1-small | 1,332,088 | 979,945 | 889,749 | −26.4% | −33.2% |
| quick/q2-small | 679,145 | 482,993 | 415,155 | −28.9% | −38.9% |

The acceptance cases show the same pattern (unit −39% to −56% on the default-size cases measured so far); their figures stay with the auditor until an AUDIT.

## Where the starting policy loses (t1, the default size)

- On 87 of 90 days the plan uses all its slots: capacity binds. 2,571 upgrades are made out of 2,640 slots.
- Of the loss, 74.1% is held on deployments outside their windows that day. 23.1% is windowed and closable but left out because the slots ran out. 1.8% is opened or kept by that day's own planned upgrade. 1.0% has no closing release yet.
- Because slots bind, each slot that closes less than it could costs a day or more of another exposure's weight.

## Shortfalls of structure, ranked by cost

- **D1 (valuation: target version), about 49% of base loss on t1.** §14 upgrades to the oldest release newer than the running one that lies outside the ranges of the single advisory taken. Other open advisories on the same deployment and package stay open: on t1 that release is still inside or newly inside another advisory's range. They then need another slot on a later window day; for a deployment with one window a week, that is at least 7 more days of their weight.
  - Isolated on t1: §14's ranking and stop rule unchanged, only the target replaced by the newer release leaving the least open weight on the package (newest on a tie): 63,772,409 → 32,533,352.
  - The "planned" class (1.8%) is part of this: a target inside another advisory's range opens a new exposure, with a new fix_by, the same day.
- **D2 (candidates: per exposure, not per (deployment, package)), with D1.** §14's candidates are single exposures ranked by their own weight. A package with three open advisories of medium weight ranks below one exposure of high weight, although one upgrade would remove all three. Valuing the unit by the sum it removes is part of the gap between 32.5M and the unit reference's 30.7M.
- **D3 (valuation: time), about 2.8% of base loss on t1 (32.5M → 30.7M together with D2).** §14 ranks by today's weight only. It ignores two things: the fix_by day falling inside the span until the deployment's next window (×5 from then on), and how many days that span covers. Ranking by total weight over the next g days was worse (35.4M): ranking by weight per day of that span is what pays.
- **D4 (inputs not available without foresight), about 1% of base loss.** Upgrading before an advisory is published, and knowing exploit days in advance, gain only 0.7M on t1. This is not reachable by the product and is listed only to bound the rest.

## What remains (for the product to judge itself against)

With D1 to D3 removed, about 72% of what remains is exposures waiting for a window and about 25% is slots, so the bound is mostly capacity. The foresight reference shows about 2 to 3% more is available on the default size.

## How to run

Only the figures are shared, not the reference's code. Any product's figures can be compared on the tuning cases with:
`dfquality --direction min --clamp --limit 1 --cmd '/root/df-ops/oficial10/run/product/tools/adapters/worldcase {url} {case}' --cases audit/stage-1/tuning --folder stage-1 --base-env POLICY=baseline`
