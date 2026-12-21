"""Limit run of stage 1 (dflimit): every declared bound at once, then 50 in flight per kind of request.

usage: python3 limits_run.py URL
Fills 20 teams, 300 deployments x 30 packages, 100 packages, 3,000 releases, 600 advisories over days 0..179
(plans every day, upgrades carried out), then bursts of 50 requests in flight, each on an item of its own.
"""
import os
import sys
import threading

os.environ["DF_URL"] = sys.argv[1]
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "stage-1", "tests"))
import kit  # noqa: E402
import test_scale as ts  # noqa: E402

f = ts.Fleet(31)
f.build(late_share=0.2)
rng = f.rng
late = f.late
rng.shuffle(late)
# keep 50 releases and 50 advisories for the bursts on the last day
burst_rel = [x for x in late if x[0] == "r"][:50]
burst_adv = [x for x in late if x[0] == "a"][:50]
late = [x for x in late if x not in burst_rel and x not in burst_adv]
per_day = len(late) // 178 + 1
for day in range(1, ts.DAYS):
    f.day = day
    todays, late = late[:per_day], late[per_day:]
    for item in todays:
        if item[0] == "r":
            f.release(item[1], item[2], day)
        else:
            f.advisory(item[1], item[2], item[3], item[4], day)
    a = kit.post("/plans", {"day": day, "slots": 1000}, kit.OPS)
    assert a.status == 201, a
    touched = {}
    for u in a.json["plan"]["upgrades"]:
        if rng.random() < 0.5:
            touched.setdefault(u["deployment_id"], dict(f.running[u["deployment_id"]]))[u["package"]] = u["version"]
    for d, run in list(touched.items())[:30]:
        f.scan(d, run, day)
day = f.day
deps = list(f.deps)
advs = [a for a, r in f.advisories.items() if r["exploited"] is None]


def burst(make, rounds=1):
    barrier = threading.Barrier(50)
    out = []

    def one(i):
        kit.request("GET", "/health")          # the connection is open before the burst starts
        for _ in range(rounds):
            barrier.wait()
            out.append(make(i))
    ts_ = [threading.Thread(target=one, args=(i,)) for i in range(50)]
    [t.start() for t in ts_]
    [t.join() for t in ts_]
    return out


burst(lambda i: kit.post("/releases", {"package": burst_rel[i][1], "version": burst_rel[i][2], "day": day}, kit.FEED))
burst(lambda i: kit.post("/advisories", {"advisory_id": burst_adv[i][1], "package": burst_adv[i][2],
                                         "ranges": [{"introduced": a, "fixed": b} for a, b in burst_adv[i][3]],
                                         "severity": burst_adv[i][4], "likelihood": 500, "day": day}, kit.FEED))
burst(lambda i: kit.post(f"/deployments/{kit.q(deps[i])}/scans", {"day": day, "packages": [
    {"package": p, "version": x} for p, x in f.running[deps[i]].items()]}, kit.SCANNER))
burst(lambda i: kit.post(f"/deployments/{kit.q(deps[50 + i])}/changes", {"day": day, "criticality": 1 + i % 5,
                                                                         "windows": [0, 1, 2, 3, 4, 5, 6]}, kit.OPS))
burst(lambda i: kit.post(f"/advisories/{kit.q(advs[i])}/exploited", {"day": day}, kit.FEED))
burst(lambda i: kit.post("/tokens", {"team_id": f.teams[i % 20], "token": f"limit-tok-{i}", "day": day}, kit.OPS))
burst(lambda i: kit.get("/exposures?limit=500" + ("" if i % 2 else f"&deployment_id={kit.q(deps[i])}")), rounds=5)
burst(lambda i: kit.get("/summary"), rounds=5)
burst(lambda i: kit.get(f"/deployments/{kit.q(deps[i])}"), rounds=5)
burst(lambda i: kit.get(f"/advisories/{kit.q(advs[i])}"), rounds=5)
# costliest plan at the end, then export and import of the full state
a = kit.post("/plans", {"day": day + 0, "slots": 1000}, kit.OPS)
doc = kit.request("GET", "/_test/export")
assert doc.status == 200, doc
imp = kit.request("POST", "/_test/import", raw=doc.raw)
if imp.status != 204:
    print(f"FINDING import of the own export answered {imp.status} {imp.raw[:200]!r}", file=sys.stderr)
print("REFUSED POST /plans one plan per day: \"asking for a plan for a day that already has one is 409 already_planned\"; "
      "plans of distinct days in flight refuse the lower days with stale_time")
print(f"BOUND teams {len(f.teams)}")
print(f"BOUND deployments {len(f.deps)}")
print(f"BOUND packages {len(f.pkgs)}")
print(f"BOUND releases {sum(len(x) for x in f.released.values()) + len(burst_rel)}")
print(f"BOUND advisories {len(f.advisories) + len(burst_adv)}")
print(f"BOUND packages_per_deployment {max(len(r) for r in f.running.values())}")
print(f"BOUND days {day + 1}")
