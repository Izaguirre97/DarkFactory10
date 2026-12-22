"""Limit run of stage 3 (dflimit 3): every declared bound at once, releases carrying up to 10 requires,
a quarter of 178 days of plans and scans, then 50 in flight per kind of request, the reads of the past
(as_of on exposures, summary and deployments, at days spread over the quarter) included; first the import
of a stage-2 export at full volume (S-3.31 within the 10 s of POST /_test/import), then of a stage-1 one.

usage: python3 limits_run3.py URL
"""
import gzip
import os
import sys
import threading

os.environ["DF_URL"] = sys.argv[1]
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "stage-3", "tests"))
import kit  # noqa: E402
import test_scale3 as ts  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
for big in (os.path.join(HERE, "..", "..", "stage-3", "tests", "stage2_big_export.json.gz"), os.path.join(HERE, "..", "stage-2", "stage1_big_export.json.gz")):
    if not os.path.exists(big):
        print(f"NOTE the verifier's fixture {big} is missing: that import not tried")
        continue
    with gzip.open(big, "rb") as g:
        raw = g.read()
    imp = kit.request("POST", "/_test/import", raw=raw)
    if imp.status != 204:
        print(f"FINDING import of {os.path.basename(big)} answered {imp.status} {imp.raw[:200]!r}", file=sys.stderr)
    else:
        s = kit.get("/summary")
        if s.status != 200:
            print(f"FINDING summary after the import of {os.path.basename(big)} answered {s}", file=sys.stderr)
        e = kit.get("/exposures?limit=500&ecosystem=plain")
        if e.status != 200:
            print(f"FINDING exposures after the import of {os.path.basename(big)} answered {e}", file=sys.stderr)

f = ts.Fleet3(37)
f.build()
rng = f.rng
deps = list(f.deps)
for day in range(2, 179):
    f.day = day
    if day % 15 == 0:
        a = kit.post(f"/deployments/{kit.q(deps[day % len(deps)])}/changes", {"day": day, "criticality": 1 + day % 5}, kit.OPS)
        assert a.status == 200, a
    a = kit.post("/plans", {"day": day, "slots": 1000 if day % 3 else 25}, kit.OPS)
    assert a.status == 201, a
    touched = {}
    for u in a.json["plan"]["upgrades"]:
        if rng.random() < 0.5:
            pk = (u["ecosystem"], u["package"])
            touched.setdefault(u["deployment_id"], set()).add(pk)
            f.running[u["deployment_id"]][pk] = u["version"]
    for d in list(touched)[:30]:
        a = kit.post(f"/deployments/{kit.q(d)}/scans", f.scan_body(d, day), kit.SCANNER)
        assert a.status == 200, a
    if day % 10 == 0:
        d = deps[day % len(deps)]
        a = kit.post("/freezes", {"deployment_id": d, "from": day + 1, "until": day + 3, "day": day}, kit.OPS)
        assert a.status == 201, a
day = f.day
unyanked = [(pk, v) for pk in f.pkgs for v in f.versions[pk] if (pk[0], pk[1], v) not in f.yanked]
rng.shuffle(unyanked)


def burst(make, rounds=1):
    barrier = threading.Barrier(50)
    out = []

    def one(i):
        kit.request("GET", "/health")
        for _ in range(rounds):
            barrier.wait()
            out.append(make(i))
    ts_ = [threading.Thread(target=one, args=(i,)) for i in range(50)]
    [t.start() for t in ts_]
    [t.join() for t in ts_]
    return out


def check(name, answers, ok=(200, 201)):
    bad = [a for a in answers if a.status not in ok]
    if bad:
        print(f"FINDING burst {name}: {len(bad)} answers outside {ok}, first {bad[0]}", file=sys.stderr)


check("yanks", burst(lambda i: kit.post("/yanks", {"ecosystem": unyanked[i][0][0], "package": unyanked[i][0][1],
                                                  "version": f.alt[unyanked[i][0]][unyanked[i][1]] or unyanked[i][1], "day": day}, kit.FEED)))
check("freezes", burst(lambda i: kit.post("/freezes", {"deployment_id": deps[i], "from": day, "until": day + i % 3, "day": day},
                                          kit.OPS if i % 2 else f"tok-{f.deps[deps[i]]['team']}")))
check("scans", burst(lambda i: kit.post(f"/deployments/{kit.q(deps[100 + i])}/scans", f.scan_body(deps[100 + i], day), kit.SCANNER)))
check("changes", burst(lambda i: kit.post(f"/deployments/{kit.q(deps[200 + i])}/changes",
                                          {"day": day, "criticality": 1 + i % 5, "windows": [0, 1, 2, 3, 4, 5, 6]}, kit.OPS)))
check("tokens", burst(lambda i: kit.post("/tokens", {"team_id": f.teams[i % 20], "token": f"limit2-tok-{i}", "day": day}, kit.OPS)))
eco = ("plain", "wren", "heron", "crane")
check("exposures filter", burst(lambda i: kit.get(f"/exposures?limit=500&ecosystem={eco[i % 4]}"
                                                  + ("" if i % 3 else f"&deployment_id={kit.q(deps[i])}")), rounds=5))
check("exposures", burst(lambda i: kit.get("/exposures?limit=500"), rounds=3))
check("summary", burst(lambda i: kit.get("/summary"), rounds=5))
past = [0, 1, 2, 30, 60, 90, 120, 150, 177, day]
check("exposures as_of", burst(lambda i: kit.get(f"/exposures?limit=500&as_of={past[i % 10]}"
                                                 + ("" if i % 3 else f"&deployment_id={kit.q(deps[i])}")), rounds=3))
check("summary as_of", burst(lambda i: kit.get(f"/summary?as_of={past[i % 10]}"), rounds=5))
check("deployments as_of", burst(lambda i: kit.get(f"/deployments/{kit.q(deps[i])}?as_of={past[(i * 7) % 10]}"), rounds=5))
check("releases with requires", burst(lambda i: kit.post("/releases", {"ecosystem": f.pkgs[i][0], "package": f.pkgs[i][1], "version": "9.9.9" if f.pkgs[i][0] != "heron" else "9.9",
                                                                         "day": day, "requires": [{"package": f"r{j}", "range": {"introduced": None, "fixed": None}} for j in range(10)]}, kit.FEED)))
check("dashboard", burst(lambda i: kit.request("GET", "/dashboard"), rounds=5))
check("deployments", burst(lambda i: kit.get(f"/deployments/{kit.q(deps[i])}"), rounds=5))
check("advisories", burst(lambda i: kit.get(f"/advisories/ADV-{i:04d}"), rounds=5))
a = kit.post("/plans", {"day": day + 1, "slots": 1000}, kit.OPS)
check("last plan", [a])
doc = kit.request("GET", "/_test/export")
check("export", [doc])
imp = kit.request("POST", "/_test/import", raw=doc.raw)
check("import", [imp], ok=(204,))
print("REFUSED POST /plans one plan per day: \"asking for a plan for a day that already has one is 409 already_planned\"; "
      "plans of distinct days in flight refuse the lower days with stale_time")
print(f"BOUND teams {len(f.teams)}")
print(f"BOUND deployments {len(f.deps)}")
print(f"BOUND packages {len(f.pkgs)}")
print(f"BOUND releases {sum(len(x) for x in f.released.values())}")
print(f"BOUND advisories {len(f.advisories)}")
print(f"BOUND packages_per_deployment {max(len(r) for r in f.running.values())}")
print(f"BOUND days {day + 2}")
print(f"BOUND requires {max(len(r) for r in f.reqs.values())}")
