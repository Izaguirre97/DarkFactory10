# Evaluation note, stage 2 (auditor)

measure: yes
interface: yes

## Measure

The measure is unchanged from stage 1. Quoted from §11: "A quarter's **loss** is the sum, over its days, of the weights of the exposures that hold once that day's plan has been carried out." The baseline is stage 2's "A starting policy": §14 with every package in its ecosystem, versions in their ecosystem's order, and slots counted as in "Plans". The target is "the oldest that closes the exposure and leaves the plan's upgrades taking at most `slots` slots". An exposure that no such version closes is passed over, and the walk goes on to the end of the list. Frozen deployments and yanked releases are excluded.

Lower is better (`--direction min`). Each case is one quarter of the stage-2 simulator (`world_2`) played through `worldcase {url} {case}`. `value` is the quarter's loss.

Score per case (`held.py`): `round(100 × min(1, max(0, (base − loss) / base)), 1)`, with `base` the starting policy's loss on that quarter. The bound is 0: the simulator states none.

### Arithmetic of a pass

Under `--clamp`, the run is ACCEPTABLE when all of these hold:
- every case is valid in both modes;
- the SCORE mean is above 0;
- no default-mode answer takes longer than 1 s;
- the base mode equals my reference baseline (`--base-ref`, tolerance 0).

A case where the product loses more than base scores 0, but does not fail the run. Example: base 1,000,000 and default 600,000 give 40.0. A second case at base 500,000 and default 550,000 gives 0. The mean is 20.0 > 0, so the run passes.

A case is invalid (it scores 0 officially) when the service breaks one of these, or cannot be reached:
- rule 3 counted in slots;
- rule 4 counted in slots;
- a plan upgrading a frozen deployment;
- a plan upgrading to a yanked release;
- an answer later than 1 s;
- an exposure, deployment, advisory or summary misreported.

### Base mode

`POLICY=baseline` (as in stage 1) gives the stage-2 starting policy; with no setting, the product's own planner runs.

### Limits

The limits are those of §2, unchanged. Versions are now up to 64 characters.

### Command

```
dfquality --direction min --clamp --limit 1 \
  --cmd '/root/df-ops/oficial10/run/product/tools/adapters/worldcase {url} {case}' \
  --cases <acceptance cases, kept by the auditor> --tuning audit/stage-2/tuning \
  --folder stage-2 --base-env POLICY=baseline --base-ref '<auditor reference baseline> {case}'
```

The quick reading on each READY uses `audit/stage-2/quick.txt`.

### Tuning cases

`audit/stage-2/tuning/`: t1 and t2 at the simulator's default size; t3 at the largest size §2 allows; t4 small. Acceptance cases are separate and kept by the auditor: half of the default size, the rest across each range of §2, both ends included.

## Interface: the states I will check

The page is `GET /dashboard`, with no token and nothing loaded from another host. I check it at widths 375, 768 and 1280, in each of these states:

1. **Before open.** The token input and the open button are shown. No `summary-*` or `exposure-*` element is visible.
2. **Error.** A team token, a feed token or an unknown token: `dashboard-error` is visible with a message and no part of the fleet shows. An empty token is checked too.
3. **Opened, many.** More than 50 open exposures: exactly the first 50 of `GET /exposures`, in its order. Each row shows:
   - its package as `ecosystem package`;
   - its version as the scan wrote it;
   - its fix-by as a plain integer;
   - its state, `exploited` before `overdue` before `open`.
   The five summary fields show as plain decimal integers equal to `GET /summary`.
4. **Filter.** Each of the five `exposures-ecosystem` options (empty and the four ecosystems) shows the matching rows. A filter with no match shows an empty list, not an error.
5. **Refresh.** After the state changes (a scan, a new day), `dashboard-refresh` keeps the token and the filter and shows the new figures.
6. **Empty.** A fleet with no exposures.
7. **Longest.** 64-character ids and package names, and 64-character versions (wren with pre-release and build metadata), wrapping at 375 px without horizontal scroll.
8. **Largest.** The largest figures the data volume reaches (risk with exploited ×10 and overdue ×5 on criticality 5, severity 100), shown readable and not cut.
9. **Waiting and failure.** A slow summary or exposures answer shows a wait. A refused or failed request loses no data already shown and offers an action.

Each state is scored on the five lines of the interface rubric (first look, readable values, identity, states, craft). The interface tool runs at its widths, and the user walk tool's judge runs on each READY.
