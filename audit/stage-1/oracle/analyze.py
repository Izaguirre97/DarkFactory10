"""Break down a planner's loss on one case into causes, day by day.

usage: analyze.py CASE PLANNER
Causes of a held exposure's weight on a day (after the plan is carried out):
  nofix      no released version newer than the running one closes it (as of that day)
  window     the deployment is outside its windows that day
  slots      windowed and closable, not upgraded (the plan used all slots)
  planned    opened or kept by the day's planned upgrade (target still inside / newly inside)
  unseen     the service did not know it at plan time (opened by the plan's own upgrade etc.)
"""
import json
import sys

sys.path.insert(0, "/root/df-ops/oficial10/run/seats/auditor/oracle")
import model  # noqa: E402


def main():
    case = json.load(open(sys.argv[1]))
    planner = model.PLANNERS[sys.argv[2]]
    w = model.load_world()
    q = model.quarter_of(w, case)
    stats = {"slots_full_days": 0, "days": 0, "used": 0, "offered": 0}
    causes = {}
    ctx = {}

    def wrapped(s, day, slots):
        ups = planner(s, day, slots)
        stats["days"] += 1
        stats["used"] += len(ups)
        stats["offered"] += slots
        stats["slots_full_days"] += len(ups) >= slots
        ctx["s"], ctx["day"], ctx["ups"] = s, day, {(u["deployment_id"], u["package"]) for u in ups}
        return ups

    ref = model.Ref(wrapped)
    world = w.World(q, ref, 1)
    orig = world.risk

    def risk(day, exposures, truth=False, flags=None):
        total = orig(day, exposures, truth, flags)
        if truth and ctx.get("day") == day:
            s = ctx["s"]
            for d, a, due in exposures:
                wgt = orig(day, [(d, a, due)], truth)
                pkg = world.advisories[a]["package"]
                if (d, pkg) in ctx["ups"]:
                    c = "planned"
                elif a not in s.open[d]:
                    c = "unseen"
                elif day % 7 not in s.windows(d, day):
                    c = "window"
                else:
                    e = s.open[d][a]
                    closers = [v for v in s.newer(pkg, e["version"])
                               if not model.inside(v, s.adv[a]["ranges"])]
                    c = "slots" if closers else "nofix"
                causes[c] = causes.get(c, 0) + wgt
        return total

    world.risk = risk
    world.play()
    loss = world.result.loss
    print(json.dumps({"loss": loss, **stats,
                      "causes": {k: [v, round(100 * v / loss, 1)] for k, v in
                                 sorted(causes.items(), key=lambda kv: -kv[1])}}))


main()
