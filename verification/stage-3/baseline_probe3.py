"""The starting policy of stage 3 (S-3.36, S-3.37, readings S-3.38 and S-3.47), on a product
served in its base mode (POLICY=baseline). usage: python3 baseline_probe3.py URL   prints CHECK lines"""
import os, sys
os.environ["DF_URL"] = sys.argv[1]
os.environ.setdefault("BASE_URL", sys.argv[1])
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "stage-3", "tests"))
from kit import reset, world  # noqa: E402
from kit2 import advisory2, plan, scan2  # noqa: E402
from kit3 import release3, req  # noqa: E402
ALL = [0, 1, 2, 3, 4, 5, 6]
out = []


def check(name, got, want):
    out.append(f"CHECK {name} {'ok' if got == want else 'FAIL got ' + repr(got) + ' want ' + repr(want)}")


def ups(p):
    return sorted((u["deployment_id"], u["package"], u["version"]) for u in p["upgrades"])


def fresh(*deps):
    reset(world(teams=["t1"], deployments=[(d, "t1", 3, ALL) for d in deps]))


# 1 S-3.36: the oldest closing version that rule 3 allows (app 1.0 needs libz >= 2.1)
fresh("d1")
release3("heron", "libz", "1.0", 0)
release3("heron", "app", "1.0", 0, [req("libz", "2.1", None)])
for v in ("2.0", "2.1", "3.0"):
    release3("heron", "libz", v, 0)
scan2("d1", [("heron", "libz", "1.0"), ("heron", "app", "1.0")], 0)
advisory2("A", "heron", "libz", [(None, "2.0")], 50, 0)
check("oldest_closing_rule3_allows", ups(plan(0, 5)), [("d1", "libz", "2.1")])

# 2 S-3.37 + S-3.38: no single version allowed, the fallback set with the fewest upgrades,
# oldest versions package by package, named as released
fresh("d1")
release3("heron", "libz", "1.0", 0)
release3("heron", "app", "1.0", 0, [req("libz", None, "2.0")])
release3("heron", "libz", "2.0.0", 0)
release3("heron", "libz", "2.1", 0)
release3("heron", "app", "2.0", 0, [req("libz", "2.0", None)])
release3("heron", "app", "2.1", 0, [req("libz", "2.0", None)])
scan2("d1", [("heron", "libz", "1.0"), ("heron", "app", "1.0")], 0)
advisory2("A", "heron", "libz", [(None, "2.0")], 50, 0)
check("fallback_fewest_oldest", ups(plan(0, 5)), [("d1", "app", "2.0"), ("d1", "libz", "2.0.0")])
# 3 the same with one slot: no set fits, nothing is added
check("fallback_needs_slots", ups(plan(1, 1)), [])

# 4 S-3.47: a walk goes on to the end; the next walk starts from the top
fresh("d1", "d2")
release3("heron", "libz", "1.0", 0)
release3("heron", "libz", "2.0", 0)
release3("heron", "app", "1.0", 0, [req("libz", None, "2.0")])
release3("heron", "app", "2.0", 0)
release3("plain", "libq", "1.0.0", 0)
release3("plain", "libq", "1.1.0", 0)
scan2("d1", [("heron", "libz", "1.0"), ("heron", "app", "1.0")], 0)
scan2("d2", [("plain", "libq", "1.0.0")], 0)
advisory2("E1", "heron", "libz", [(None, "2.0")], 100, 0)   # first: needs app moved first
advisory2("E2", "heron", "app", [(None, "2.0")], 50, 0)     # second: allowed alone
advisory2("E3", "plain", "libq", [(None, "1.1.0")], 10, 0)  # third: a plain slot of its own
check("walk_to_end_then_top", ups(plan(0, 2)), [("d1", "app", "2.0"), ("d2", "libq", "1.1.0")])
check("walk_again_adds", ups(plan(1, 3)), [("d1", "app", "2.0"), ("d1", "libz", "2.0"), ("d2", "libq", "1.1.0")])

# 5 S-3.37: the fallback takes the first exposure on the list, not the smallest set
fresh("d1", "d2")
for p in ("libz", "app", "cli", "zz", "yy"):
    release3("heron", p, "2.0", 0)
release3("heron", "libz", "1.0", 0)
release3("heron", "app", "1.0", 0, [req("libz", None, "2.0")])
release3("heron", "cli", "1.0", 0, [req("app", None, "2.0")])
release3("heron", "zz", "1.0", 0)
release3("heron", "yy", "1.0", 0, [req("zz", None, "2.0")])
scan2("d1", [("heron", "libz", "1.0"), ("heron", "app", "1.0"), ("heron", "cli", "1.0")], 0)
scan2("d2", [("heron", "zz", "1.0"), ("heron", "yy", "1.0")], 0)
advisory2("F1", "heron", "libz", [(None, "2.0")], 100, 0)   # a set of 3 closes it
advisory2("F2", "heron", "zz", [(None, "2.0")], 50, 0)      # a set of 2 closes it
check("fallback_first_on_list", ups(plan(0, 3)),
      [("d1", "app", "2.0"), ("d1", "cli", "2.0"), ("d1", "libz", "2.0")])
check("fallback_then_next", ups(plan(1, 5)),
      [("d1", "app", "2.0"), ("d1", "cli", "2.0"), ("d1", "libz", "2.0"), ("d2", "yy", "2.0"), ("d2", "zz", "2.0")])
print("\n".join(out))
