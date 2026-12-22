"""stage-3-sets.py URL: rule 4 with large sets and with deployments that run equal versions
once the plan moves some of them (builder's own), in both modes, in every reset order."""
import itertools
import json
import sys
import time
import urllib.request

URL = sys.argv[1]
fails = 0
n = 0
K = [0]
F, S, O = "feed", "scan", "ops"


def req(m, p, body=None, tok=None):
    h = {"Content-Type": "application/json"}
    if tok:
        h["Authorization"] = "Bearer " + tok
    if m == "POST" and not p.startswith("/_test"):
        K[0] += 1
        h["Idempotency-Key"] = f"s{K[0]}"
    data = None if body is None else json.dumps(body).encode()
    r = urllib.request.Request(URL + p, data=data, method=m, headers=h)
    try:
        with urllib.request.urlopen(r) as f:
            b = f.read()
            return f.status, (json.loads(b) if b else None)
    except urllib.error.HTTPError as e:
        b = e.read()
        return e.code, (json.loads(b) if b else None)


def ok(cond, what):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("FAIL", what)


def reset(deps):
    body = {"teams": [{"team_id": "t1", "token": "tt1"}],
            "deployments": [{"deployment_id": d, "team_id": "t1", "criticality": 3,
                             "windows": [0, 1, 2, 3, 4, 5, 6]} for d in deps],
            "feed_token": F, "scanner_token": S, "ops_token": O}
    ok(req("POST", "/_test/reset", body)[0] == 204, "reset")


def rel(pkg, v, requires=()):
    r = req("POST", "/releases", {"ecosystem": "wren", "package": pkg, "version": v, "day": 0,
                                  "requires": list(requires)}, F)
    ok(r[0] == 201, f"release {pkg} {v} {r}")


def rq(pkg, lo, hi):
    return {"package": pkg, "range": {"introduced": lo, "fixed": hi}}


def scan(d, run, day=0):
    pk = [{"ecosystem": "wren", "package": p, "version": v} for p, v in run]
    ok(req("POST", f"/deployments/{d}/scans", {"day": day, "packages": pk}, S)[0] == 200, "scan " + d)


def adv(aid, pkg, lo, hi, sev):
    r = req("POST", "/advisories", {"advisory_id": aid, "ecosystem": "wren", "package": pkg,
                                    "ranges": [{"introduced": lo, "fixed": hi}], "severity": sev,
                                    "likelihood": 500, "day": 0}, F)
    ok(r[0] == 201, f"advisory {aid} {r}")


def plan(day, slots):
    t = time.monotonic()
    r = req("POST", "/plans", {"day": day, "slots": slots}, O)
    dt = time.monotonic() - t
    ok(r[0] == 201 and dt < 1.0, f"plan day {day} slots {slots}: {r[0]} in {dt:.3f} s")
    return [(u["deployment_id"], u["package"], u["version"]) for u in r[1]["plan"]["upgrades"]] if r[0] == 201 else []


def one_per_pair(ups, what):
    pairs = [(d, p) for d, p, _v in ups]
    ok(len(pairs) == len(set(pairs)), f"{what}: one upgrade per deployment and package {sorted(ups)}")


# ---- the largest set: libz and the 29 other packages a deployment may run, all at once ----
for clients in (8, 29):
    reset(["d1"])
    rel("libz", "1.0.0")
    rel("libz", "2.0.0")
    names = [f"c{i:02}" for i in range(clients)]
    for c in names:
        rel(c, "1.0.0", [rq("libz", None, "2.0.0")])
        rel(c, "2.0.0", [rq("libz", "2.0.0", None)])
    scan("d1", [("libz", "1.0.0")] + [(c, "1.0.0") for c in names])
    adv("A", "libz", None, "2.0.0", 90)
    size = clients + 1
    ok(plan(0, size - 1) == [], f"{size - 1} slots: no set of {size} fits")
    got = plan(1, size)
    ok(sorted(got) == sorted([("d1", "libz", "2.0.0")] + [("d1", c, "2.0.0") for c in names]),
       f"{size} slots: the set of {size} upgrades {sorted(got)}")

# ---- the largest set where every client has three newer releases alike (and one unlike) ----
for clients in (12, 29):
    reset(["d1"])
    rel("libz", "1.0.0")
    rel("libz", "2.0.0")
    names = [f"c{i:02}" for i in range(clients)]
    for c in names:
        rel(c, "1.0.0", [rq("libz", None, "2.0.0")])
        for v in ("2.0.0", "2.1.0", "2.2.0"):
            rel(c, v, [rq("libz", "2.0.0", None)])
        rel(c, "3.0.0", [rq("libz", "9.0.0", None)])       # never allowed: libz 9 is not released
    scan("d1", [("libz", "1.0.0")] + [(c, "1.0.0") for c in names])
    adv("A", "libz", None, "2.0.0", 90)
    size = clients + 1
    ok(plan(0, size - 1) == [], f"choices: {size - 1} slots: no set of {size} fits")
    got = plan(1, size)
    ok(len(got) == size and ("d1", "libz", "2.0.0") in got
       and all(v in ("2.0.0", "2.1.0", "2.2.0") for d, p, v in got if p != "libz"),
       f"choices: {size} slots: a set of {size} upgrades {sorted(got)}")

# ---- the largest set where each client's newer releases differ only in what holds anyway ----
for clients in (12, 28):
    reset(["d1"])
    for p, v in (("libz", "1.0.0"), ("libz", "2.0.0"), ("xx", "1.0.0"), ("yy", "1.0.0")):
        rel(p, v)
    names = [f"c{i:02}" for i in range(clients)]
    for c in names:
        rel(c, "1.0.0", [rq("libz", None, "2.0.0")])
        rel(c, "2.0.0", [rq("libz", "2.0.0", None)])
        rel(c, "2.1.0", [rq("libz", "2.0.0", None), rq("xx", None, None)])
        rel(c, "2.2.0", [rq("libz", "2.0.0", None), rq("yy", "1.0.0", "2.0.0")])
    scan("d1", [("libz", "1.0.0"), ("xx", "1.0.0"), ("yy", "1.0.0")] + [(c, "1.0.0") for c in names])
    adv("A", "libz", None, "2.0.0", 90)
    size = clients + 1
    ok(plan(0, size - 1) == [], f"distinct: {size - 1} slots: no set of {size} fits")
    got = plan(1, size)
    ok(len(got) == size and ("d1", "libz", "2.0.0") in got,
       f"distinct: {size} slots: a set of {size} upgrades {sorted(got)}")

# ---- equal versions once the plan moves one deployment, in every reset order ----
for order in itertools.permutations(["da", "db", "dc"]):
    reset(list(order))
    rel("app", "1.0.0")
    rel("app", "2.0.0", [rq("libz", "3.0.0", None)])
    for v in ("1.0.0", "2.0.0", "3.0.0"):
        rel("libz", v)
    scan("db", [("app", "1.0.0"), ("libz", "1.0.0")])
    scan("da", [("app", "1.0.0"), ("libz", "2.0.0")])
    scan("dc", [("app", "1.0.0"), ("libz", "2.0.0")])
    adv("A1", "libz", None, "2.0.0", 50)
    adv("A2", "app", None, "2.0.0", 5)
    adv("A3", "libz", "3.0.0", None, 95)
    for day, slots in ((0, 3), (1, 4)):
        ups = plan(day, slots)
        one_per_pair(ups, f"{order} day {day}")
        # rule 4: a deployment still on app 1.0.0 with libz unmoved has a closing set (app 2.0.0
        # with libz 3.0.0); the plan leaves it only when that set needs more slots than are left
        # (versions the plan already holds take none)
        moved = {(d, p) for d, p, _v in ups}
        new = {(p, v) for _d, p, v in ups}
        left = [d for d in ("da", "dc") if ("app" not in [p for dd, p in moved if dd == d])
                and (d, "libz") not in moved]
        extra = len({("app", "2.0.0"), ("libz", "3.0.0")} - new)
        ok(not left or extra > slots - len(new), f"{order} day {day}: {left} keep a closing set within {slots} {sorted(ups)}")

print(f"{n - fails}/{n} ok")
sys.exit(1 if fails else 0)
