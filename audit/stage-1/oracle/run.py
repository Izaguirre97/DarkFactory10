"""usage: run.py CASE PLANNER...  -> one JSON line per planner {"planner","value"}"""
import json, sys, time
sys.path.insert(0, "/root/df-ops/oficial10/run/seats/auditor/oracle")
import model, planners  # noqa
case = json.load(open(sys.argv[1]))
for p in sys.argv[2:]:
    t = time.time()
    loss, _ = model.play(case, p)
    print(json.dumps({"case": sys.argv[1].rsplit("/", 1)[-1], "planner": p, "value": loss, "s": round(time.time() - t, 1)}), flush=True)
