"""Plans with many freezes (no count is stated for freezes; S-1.11 holds every request to 1 s): every declared
bound at once (test_scale2 Fleet2), then 20 freezes per deployment, then plans on 6 days.
usage: python3 freeze_stress.py URL      prints TIME lines and a RESULT"""
import os, sys
os.environ["DF_URL"] = sys.argv[1]
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "stage-2", "tests"))
import kit  # noqa: E402
import test_scale2 as ts  # noqa: E402
from concurrent.futures import ThreadPoolExecutor  # noqa: E402
f = ts.Fleet2(43)
f.build()
deps = list(f.deps)
day = 8
bodies = [{"deployment_id": d, "from": day + 3 * j, "until": day + 3 * j + (j % 2), "day": day} for d in deps for j in range(20)]
with ThreadPoolExecutor(16) as pool:
    res = list(pool.map(lambda b: kit.post("/freezes", b, kit.OPS), bodies))
assert all(a.status == 201 for a in res), [a for a in res if a.status != 201][:2]
worst = 0
for d in (day, day + 1, day + 2, day + 30, day + 31, day + 100):
    a = kit.post("/plans", {"day": d, "slots": 1000}, kit.OPS)
    assert a.status == 201, a
    print(f"TIME plan day {d}: {a.seconds:.3f} s, {len(a.json['plan']['upgrades'])} upgrades")
    worst = max(worst, a.seconds)
print(f"RESULT freezes {len(bodies)} worst plan {worst:.3f} s, worst freeze {max(a.seconds for a in res):.3f} s")
