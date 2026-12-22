"""The starting policy of stage 2 (S-2.24), on a product served with POLICY=baseline.
usage: python3 baseline_probe.py URL      prints CHECK lines"""
import os, sys
os.environ["DF_URL"] = sys.argv[1]
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "stage-2", "tests"))
from kit import FEED, OPS, ok, post, reset, world  # noqa: E402
from kit2 import advisory2, plan, release2, scan2  # noqa: E402
ALL = [0, 1, 2, 3, 4, 5, 6]
out = []


def check(name, got, want):
    out.append(f"CHECK {name} {'ok' if got == want else 'FAIL got ' + repr(got) + ' want ' + repr(want)}")


def ups(p):
    return sorted((u["deployment_id"], u["ecosystem"], u["package"], u["version"]) for u in p["upgrades"])


# 1 the oldest closing version, named as released
reset()
for v in ("1.0", "2.0.0", "2.1", "3.0"):
    release2("heron", "libz", v, 0)
scan2("d1", [("heron", "libz", "1.0")], 0)
advisory2("A", "heron", "libz", [(None, "2.0")], 50, 0)
check("oldest_closing_as_released", ups(plan(0, 1)), [("d1", "heron", "libz", "2.0.0")])
# 2 a yanked oldest is skipped; a frozen deployment is not planned
ok(post("/yanks", {"ecosystem": "heron", "package": "libz", "version": "2.0", "day": 1}, FEED), 200)
scan2("d2", [("heron", "libz", "1.0")], 1)
ok(post("/freezes", {"deployment_id": "d2", "from": 1, "until": 1, "day": 1}, OPS), 201)
check("yank_and_freeze", ups(plan(1, 5)), [("d1", "heron", "libz", "2.1")])
# 3 slots full: an exposure joins a version whose slot the plan holds, else it is passed over and the walk goes on
reset(world(teams=["t1"], deployments=[("d1", "t1", 5, ALL), ("d2", "t1", 1, ALL), ("d3", "t1", 1, ALL)]))
for v in ("1.0", "2.0", "3.0"):
    release2("heron", "libz", v, 0)
release2("plain", "libq", "1.0.0", 0)
release2("plain", "libq", "1.1.0", 0)
scan2("d1", [("heron", "libz", "1.0")], 0)
scan2("d2", [("heron", "libz", "2.0"), ("plain", "libq", "1.0.0")], 0)
scan2("d3", [("heron", "libz", "1.0")], 0)
advisory2("H1", "heron", "libz", [(None, "2.0")], 100, 0)     # d1, d3: oldest closing 2.0
advisory2("H2", "heron", "libz", [("2.0", "3.0")], 10, 0)     # d2: only 3.0 closes: a second slot, none left
advisory2("Q", "plain", "libq", [(None, "1.1.0")], 5, 0)       # d2 libq: a plain slot, none left
p = plan(0, 1)
check("full_slots_join_and_pass_over", ups(p), [("d1", "heron", "libz", "2.0"), ("d3", "heron", "libz", "2.0")])
print("\n".join(out))
