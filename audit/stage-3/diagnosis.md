# Stage 3 diagnosis (auditor), first version: against the stage-3 starting policy

The measure is the quarter's loss (§11); lower is better. The cases come from world_3:
- half the packages require one to three more popular packages of their ecosystem;
- a requirement often stops below the next release of what it requires, so a fix may need the requiring package moved too;
- the `shared` and `staggered` profiles add bundle waves: about a fifth of the fleet at a time gets a library with an advisory (severity 85–100, likelihood 800–1000) plus an `api` and a `worker` that require it. The fixed library version is compatible with the clients only once both clients move to their 2.0.0. In `shared` the cohort has the same windows; in `staggered` each deployment has its own.

## References (my in-process model, `oracle/model3.py`; it passes world_3's own play and audit every day)

- **base**: the stage-3 starting policy, under readings S-3.38 and S-3.47 (`baseline3`). The product's `POLICY=baseline` must lose exactly the same; this is my `--base-ref`.
- **group3**: no foresight. For each eligible deployment and each package with an open exposure, for each closing version, the fewest-upgrade set that rule 3 allows, found by mending the first broken requirement. It is valued by the weight it removes per day until the deployment's next window. One slot at a time then goes to the best gain per slot among:
  - a set on one deployment;
  - a non-plain single, grouped across every eligible deployment it helps (one slot for all).
  Rule 4 is completed with the starting policy's set search.

| case | base | group3 | group3 vs base |
|---|---|---|---|
| tuning/t1 standard, default | 204,870,453 | 82,033,229 | −60.0% |
| tuning/t2 shared, default | 226,615,297 | over the 180 s take | — |
| tuning/t3 staggered, largest | 2,323,523,469 | — | — |
| tuning/t4 standard, small | 119,139 | 111,211 | −6.7% |
| quick/q1 shared, small | 173,513 | 160,985 | −7.2% |
| quick/q2 staggered, small | 166,396 | 149,383 | −10.2% |

On the acceptance cases I keep, group3 is −65% and −72% at the default size and −6% on the low case. Those cases stay with me.

## Shortfalls of structure, ranked by cost (first ranking, from the references; the product's figures follow in the AUDIT)

- **D1 (candidates: one set for a whole cohort), the largest.**
  - The starting policy builds a multi-upgrade set only after a whole walk adds nothing, and then for the first exposure on the list only.
  - A bundle wave's fix is three upgrades per deployment: library to its supported version, `api` and `worker` to 2.0.0. In wren, each (package, version) takes one slot for every deployment it is planned on.
  - So three slots can close the exposure on every eligible deployment of the cohort (about 40 at the default size, severity 85–100, soon exploited, ×10). The starting policy spends those slots one exposure at a time.
- **D2 (candidates: the slot group), as stage 2's D1.** A non-plain upgrade to one version should be valued over every eligible deployment it helps, not per exposure.
- **D3 (valuation: time), as in stages 1 and 2.** Value an upgrade by the weight it removes until the deployment's next window, including the exploited ×10 and overdue ×5 that arrive inside that span. In `staggered`, a cohort's deployments come into window on different days, so a group planned today covers only today's part of the cohort.
- **D4 (rules as constraints).**
  - Rule 3 now covers requirements on and of every moved package, after all of a deployment's upgrades are carried out together.
  - Rule 4 asks for any allowed set of one deployment, counted on top of the plan.
  - A plan breaking either rule makes the quarter invalid, and an invalid quarter scores 0. A set search must therefore stay exact enough that nothing allowed is missed while slots are free.

## How to run

- `python3 -I audit/stage-3/oracle/model3.py CASE [baseline]` gives the base reference, with `seats/auditor/oracle/stub` on the path for httpx.
- `planners3.py` registers group3 into model3. Ablations (nogroup, noratio, nogap) come next, to rank D1–D3 by measure.
