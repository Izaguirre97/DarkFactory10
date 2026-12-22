# Stage 2 diagnosis (auditor), first version, at STAGE: against the stage-2 starting policy

The measure is the quarter's loss (§11), lower is better. The cases come from world_2:
- slots are half of stage 1's (18 on weekdays, 6 at weekends);
- packages are spread over four ecosystems, and a third of the names exist in two of them;
- teams write a fifth of their deploys another way;
- on some days the feed yanks a recent release, and a team or ops freezes a deployment.

## References (the auditor's in-process model; it passes world_2's compare and audit every day)

- **base**: the stage-2 starting policy exactly (the product's `POLICY=baseline` must lose the same).
- **group**: no foresight. Every eligible (not frozen, windowed) deployment's (package, target) is valued by the weight it removes per day until the deployment's next window, as in stage 1. Then one slot at a time goes to the best of:
  - a plain unit (one deployment);
  - a non-plain group: one (ecosystem, package, version) and every eligible deployment it helps.
  Rule 4 fill: while a slot is free, every closable exposure is served, joining an existing group when one closes it.

| case | base | group | group vs base |
|---|---|---|---|
| tuning/t1-default | 47,114,713 | 17,282,053 | −63.3% |
| tuning/t2-default | 54,867,905 | 26,855,431 | −51.1% |
| tuning/t3-largest | 273,916,514 | 80,407,334 | −70.6% |
| tuning/t4-small | 188,149 | 169,328 | −10.0% |
| quick/q1-small | 1,084,538 | 811,672 | −25.2% |
| quick/q2-small | 883,195 | 667,778 | −24.4% |

On the 8 acceptance cases (figures stay with the auditor until an AUDIT), group is −51% to −64% at the default size, −58% at the largest, −60% on the wide case and −8% on the low case. The one-deployment case has no loss in either.

## Shortfalls of structure, ranked by cost

- **D1 (candidates: the slot group), the largest.** The starting policy ranks single exposures and gives each one upgrade. A non-plain upgrade joins the plan at no slot only when that exposure's oldest closing version happens to equal one already planned. It never asks which (package, version) would help the most deployments for one slot. With slots halved and up to 300 deployments sharing about 100 packages, one slot of a popular wren, heron or crane package can close dozens of exposures at once.
  - On t2: base 54.9M, group 26.9M.
- **D2 (valuation: the target), as stage 1's D1.** The oldest version that closes the one exposure taken leaves the package's other advisories open, or opens new ones. In a group, it splits deployments of one package over several versions, so several slots go where one would do.
- **D3 (valuation: time), as stage 1's D3.** The ranking ignores the fix-by day inside the span until the deployment's next window, and how many days that span covers. A frozen deployment's next eligible day is after its freeze.
- **D4 (inputs: the same version written another way).** A group is one version in the ecosystem's order, not one text. Deployments that run `1.4.0+build.3` and `1.4.0` are on the same version, and an upgrade to the same version written two ways is still one slot. A planner that groups by text pays two slots, or misses a free join under rule 4.
- **D5 (rules as constraints).**
  - Rule 4 counts slots. With a slot free, every closable exposure must be planned, so a group's free joins must be offered before the plan is cut.
  - A yanked release can never be a target. A frozen deployment is never upgraded. A plan breaking either rule makes the quarter invalid, and an invalid quarter scores 0.

## How to run

The figures are shared; the reference's code is not. Compare any product on the tuning cases with:
`dfquality --direction min --clamp --limit 1 --cmd '/root/df-ops/oficial10/run/product/tools/adapters/worldcase {url} {case}' --cases audit/stage-2/tuning --folder stage-2 --base-env POLICY=baseline`
