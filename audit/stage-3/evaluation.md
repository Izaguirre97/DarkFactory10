# Evaluation note, stage 3 (auditor)

measure: yes
interface: no

## Measure

The measure is the one of stages 1 and 2. Quoted from §11: "A quarter's **loss** is the sum, over its days, of the weights of the exposures that hold once that day's plan has been carried out."

The baseline is stage 3's "A starting policy". It is §14 with one change: "an upgrade is added only when rule 3 allows it to be added to the plan; the version it moves to is the oldest that closes the exposure and that rule 3 allows. An exposure that no such version closes is passed over. When a walk adds an upgrade, walk the list again. When a walk adds nothing, take the first exposure on the list that a set of upgrades of its deployment, which rule 3 allows to be added to the plan together, would close; add such a set with the fewest upgrades and walk again. Stop when there is none."

Lower is better (`--direction min`). Each case is one quarter of the stage-3 simulator (`world_3`, profiles standard, shared and staggered), played through `worldcase {url} {case}`. `value` is the quarter's loss.

Score per case (`held.py`): `round(100 × min(1, max(0, (base − loss) / base)), 1)`, with `base` the starting policy's loss on that quarter. The bound is 0: the simulator states none.

### Arithmetic of a pass

Under `--clamp`, the run is ACCEPTABLE when all of these hold:
- every case is valid in both modes;
- the SCORE mean is above 0;
- no default-mode answer takes longer than 1 s;
- the base mode equals my reference baseline (`--base-ref`, tolerance 0).

A case where the product loses more than base scores 0, but does not fail the run. Example: base 1,000,000 and default 700,000 give 30.0. A second case at base 400,000 and default 500,000 gives 0. The mean is 15.0 > 0, so the run passes.

A case is invalid (it scores 0 officially) when the service breaks one of these, or cannot be reached:
- rule 3 with its new sentence: after a deployment's upgrades are carried out together, every requirement of an upgraded package holds, and so does every requirement on one;
- rule 4 as replaced (sets of upgrades of one deployment);
- frozen deployments and yanked releases (stage 2);
- `via`;
- an `as_of` read misreported (the world checks reads of the past);
- an answer later than 1 s.

### Base mode

`POLICY=baseline` gives the stage-3 starting policy; with no setting, the product's own planner runs.

### Limits

The limits are those of §2, with up to 10 requirements per release. The simulator's largest quarter is `world_3.largest(profile)`: standard 300/20/100/600/180; shared and staggered 300/20/85/595/180 (each bundle wave adds three packages and an advisory).

### Command

```
dfquality --direction min --clamp --limit 1 \
  --cmd '/root/df-ops/oficial10/run/product/tools/adapters/worldcase {url} {case}' \
  --cases <acceptance cases, kept by the auditor> --tuning audit/stage-3/tuning \
  --folder stage-3 --base-env POLICY=baseline --base-ref '<auditor reference baseline> {case}'
```

The quick reading on each READY uses `audit/stage-3/quick.txt`.

### Tuning cases

`audit/stage-3/tuning/`:
- t1 standard and t2 shared, at the simulator's default size;
- t3 staggered, at its largest size;
- t4 standard, small.

The acceptance cases are separate and kept by me: half at the default size across the three profiles, the rest across each range of §2, both ends included.

## Interface

None. The stage-3 specification asks for no change to the page, and the stage-2 dashboard continues as it is.
