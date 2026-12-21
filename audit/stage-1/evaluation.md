# Evaluation note, stage 1 (auditor)

measure: yes
interface: no

The stage-1 specification asks only for an HTTP API ("Only the HTTP API is required", §1), so there is no interface to check.

## Measure

Quoted from the specification (§11): "A quarter's **loss** is the sum, over its days, of the weights of the exposures that hold once that day's plan has been carried out." Here "weight = criticality × severity × (10 if the advisory's exploited_day ≤ d else 1) × (5 if d > fix_by else 1)", with the criticality the deployment has on day d. Also quoted (§14): "A service that plans better than this policy ends the same quarter with a lower one."

Lower is better (`--direction min`). Each case is one quarter played by the package simulator through the job's adapter `worldcase {url} {case}`. `value` is the quarter's loss.

Score per case, as the official scorer computes it (`held.py`, `quarter_score`): `round(100 × min(1, max(0, (base − loss) / base)), 1)`. Here `base` is the loss of the starting policy of §14 on the same quarter. The simulator states no bound, so the bound is 0 (no loss at all).

### Arithmetic of a pass

- Each case is played twice: in base mode (the product running the §14 starting policy) and in default mode (the product's own planner).
- Under `--clamp`, the run is ACCEPTABLE when all four of these hold:
  - every case is valid in both modes;
  - the SCORE mean over the cases is above 0;
  - no default-mode answer takes longer than 1 s;
  - the base mode agrees with my reference baseline (`--base-ref`, tolerance 0; the policy is deterministic, so the loss must be equal).
- A case where default loses more than base scores 0 and is listed, but does not fail the run.
- Worked example: base loss 2,400,000 and default loss 1,800,000 give a case score of 100 × 600,000 / 2,400,000 = 25.0. A second case with base 900,000 and default 950,000 scores 0. The mean is 12.5 > 0, so the run is ACCEPTABLE if both cases are valid in both modes.
- A case is invalid, and scores 0 officially, when the service breaks a rule of §1, answers late (> 1 s), misreports exposures, deployments, advisories or the summary (the simulator's `compare` and `audit`), or cannot be reached.

### Base mode

The product needs a switch that makes `POST /plans` follow §14 exactly and changes nothing else. My command assumes `POLICY=baseline` for the base mode and no setting (the product's own planner) for the default mode. If the Builder names another switch in RUN.md, I adopt it.

### Limits (§2) under which the measure is taken

2 vCPU; 3 GiB of memory; first healthy response within 60 s of start; up to 50 requests in flight; data up to 20 teams, 300 deployments, 100 packages, 3,000 releases, 600 advisories, 30 packages per deployment and 180 days; a per-request timeout of 1 s (10 s for `POST /_test/reset` and `POST /_test/import`); no outbound network at run time; disk kept across a restart.

### Command

```
dfquality --direction min --clamp --limit 1 \
  --cmd '/root/df-ops/oficial10/run/product/tools/adapters/worldcase {url} {case}' \
  --cases <acceptance cases, kept by the auditor> --tuning audit/stage-1/tuning \
  --folder stage-1 --base-env POLICY=baseline \
  --base-ref '<auditor reference baseline> {case}'
```

The quick reading on each READY uses `audit/stage-1/quick.txt`.

### Tuning cases (shared; tune on these)

`audit/stage-1/tuning/`:
- `t1-default.json` and `t2-default.json`: the simulator's default size (200 deployments, 8 teams, 60 packages, 400 advisories, 90 days).
- `t3-largest.json`: the largest size §2 allows.
- `t4-small.json`: a small fleet.

The acceptance cases are separate, kept by the auditor and not derivable from anything published. Half of them are of the default size; the rest are spread over each range §2 gives, both ends included.
