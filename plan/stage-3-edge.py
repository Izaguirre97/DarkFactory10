"""stage-3-edge.py URL: stage-3 edge checks (builder's own): requires, via, plans with
requirements (the specification's example), reads of the past."""
import json
import sys
import urllib.request

URL = sys.argv[1]
fails = 0
n = 0
K = [0]


def req(m, p, body=None, tok=None, key=True):
    h = {"Content-Type": "application/json"}
    if tok:
        h["Authorization"] = "Bearer " + tok
    if key and m == "POST" and not p.startswith("/_test"):
        K[0] += 1
        h["Idempotency-Key"] = key if isinstance(key, str) else f"k{K[0]}"
    data = None if body is None else json.dumps(body).encode()
    r = urllib.request.Request(URL + p, data=data, method=m, headers=h)
    try:
        with urllib.request.urlopen(r) as f:
            b = f.read()
            return f.status, (json.loads(b) if b else None), b
    except urllib.error.HTTPError as e:
        b = e.read()
        return e.code, (json.loads(b) if b else None), b


def ok(cond, what):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("FAIL", what)


def code(r):
    return r[1]["error"]["code"] if r[1] and "error" in r[1] else None


F, S, O, T1, T2 = "feed", "scan", "ops", "tt1", "tt2"
reset = {"teams": [{"team_id": "t1", "token": T1}, {"team_id": "t2", "token": T2}],
         "deployments": [{"deployment_id": f"d{i}", "team_id": "t1" if i < 4 else "t2",
                          "criticality": 3, "windows": [0, 1, 2, 3, 4, 5, 6]} for i in range(1, 6)],
         "feed_token": F, "scanner_token": S, "ops_token": O}
ok(req("POST", "/_test/reset", reset)[0] == 204, "reset")


NONE = object()


def rel(pkg, v, requires=NONE, eco="wren", day=0):
    b = {"ecosystem": eco, "package": pkg, "version": v, "day": day}
    if requires is not NONE:
        b["requires"] = requires
    return req("POST", "/releases", b, F)


def rq(pkg, lo, hi):
    return {"package": pkg, "range": {"introduced": lo, "fixed": hi}}


# ---- requires: validation and record ----
r = rel("libz", "1.0.0")
ok(r[0] == 201 and r[1]["release"]["requires"] == [], f"requires [] when absent {r}")
for bad, why in [(None, "null"), ({}, "object"), ("libz", "string"),
                 ([rq(f"p{i}", None, None) for i in range(11)], "11 entries"),
                 ([rq("app", None, None)], "own package"),
                 ([rq("libz", None, None), rq("libz", "1.0.0", None)], "twice"),
                 ([{"package": "libz"}], "no range"), ([{"range": {"introduced": None, "fixed": None}}], "no package"),
                 ([{"package": "libz", "range": {"introduced": None, "fixed": None}, "ecosystem": "wren"}], "ecosystem field"),
                 ([{"package": "libz", "range": {"introduced": None}}], "range half"),
                 ([rq("libz", "2.0.0", "1.0.0")], "lo > hi"), ([rq("libz", "1.0.0", "1.0.0")], "lo == hi"),
                 ([rq("libz", "1.0", None)], "not wren"), ([rq("Libz", None, None)], "bad name"),
                 ([rq("libz", "1.0.0-" + "a" * 59, None)], "65 chars")]:
    r = rel("app", "0.9.0", bad)
    ok(r[0] == 422 and code(r) == "validation_failed", f"requires {why}: {r[0]}")
r = rel("app", "0.9.0", [rq(f"p{i}", None, None) for i in range(10)])
ok(r[0] == 201 and len(r[1]["release"]["requires"]) == 10, "10 requirements, unreleased packages")
given = [rq("zeta", None, "3.0.0"), rq("libz", "1.0.0+b", None)]
r = rel("app", "1.0.0", given)
ok(r[0] == 201 and r[1]["release"]["requires"] == given, f"requires as given, in order {r}")
# repeat with the same key answers the same bytes
K[0] += 1
k = f"rep{K[0]}"
b = {"ecosystem": "wren", "package": "lib-r", "version": "1.0.0", "day": 0, "requires": [rq("libz", None, None)]}
r1 = req("POST", "/releases", b, F, key=k)
r2 = req("POST", "/releases", b, F, key=k)
ok(r1[0] == 201 and r1[2] == r2[2], "repeat byte-identical")

# ---- the specification's example: libz, api, worker ----
for v in ("1.0.0", "1.1.0", "2.0.0"):
    if v != "1.0.0":
        ok(rel("libx", v)[0] == 201, "libx " + v)
ok(rel("libx", "1.0.0")[0] == 201, "libx 1.0.0")
ok(rel("api", "1.0.0", [rq("libx", None, "1.1.0")])[0] == 201, "api 1")
ok(rel("worker", "1.0.0", [rq("libx", None, "1.1.0")])[0] == 201, "worker 1")
ok(rel("api", "2.0.0", [rq("libx", "1.1.0", None)])[0] == 201, "api 2")
ok(rel("worker", "2.0.0", [rq("libx", "1.1.0", "2.0.0")])[0] == 201, "worker 2")
pk = [{"ecosystem": "wren", "package": p, "version": "1.0.0"} for p in ("libx", "api", "worker")]
for d in ("d1", "d2"):
    ok(req("POST", f"/deployments/{d}/scans", {"day": 1, "packages": pk}, S)[0] == 200, "scan " + d)
r = req("POST", "/advisories", {"advisory_id": "AX", "ecosystem": "wren", "package": "libx",
                                "ranges": [{"introduced": None, "fixed": "1.1.0"}], "severity": 90,
                                "likelihood": 500, "day": 1}, F)
ok(r[0] == 201, f"advisory {r[0]}")
r = req("GET", "/exposures?deployment_id=d1", tok=O)
ok(r[0] == 200 and r[1]["exposures"][0]["via"] == ["api", "worker"], f"via api worker {r[1]}")
r = req("POST", "/plans", {"day": 2, "slots": 2}, O)
ok(r[0] == 201 and r[1]["plan"]["upgrades"] == [], f"two slots: no set fits {r[1]}")
r = req("POST", "/plans", {"day": 3, "slots": 3}, O)
ups = sorted((u["deployment_id"], u["package"], u["version"]) for u in r[1]["plan"]["upgrades"]) if r[0] == 201 else None
want = sorted((d, p, v) for d in ("d1", "d2") for p, v in (("libx", "1.1.0"), ("api", "2.0.0"), ("worker", "2.0.0")))
ok(ups == want, f"three slots: the set on both deployments {ups}")

# ---- via: cycles, diamonds, other ecosystems ----
ok(rel("ca", "1.0.0", [rq("cb", None, None)], day=4)[0] == 201, "ca")
ok(rel("cb", "1.0.0", [rq("ca", None, None)], day=4)[0] == 201, "cb")
ok(rel("top", "1.0.0", [rq("mid1", None, None), rq("mid2", None, None)], day=4)[0] == 201, "top")
ok(rel("mid1", "1.0.0", [rq("base", None, None)], day=4)[0] == 201, "mid1")
ok(rel("mid2", "1.0.0", [rq("base", None, None)], day=4)[0] == 201, "mid2")
ok(rel("base", "1.0.0", day=4)[0] == 201, "base")
ok(rel("base", "1.0.0", eco="crane", day=4)[0] == 201, "crane base")
pk = [{"ecosystem": "wren", "package": p, "version": "1.0.0"} for p in ("ca", "cb", "top", "mid1", "mid2", "base")]
pk.append({"ecosystem": "crane", "package": "base", "version": "1.0.0"})
ok(req("POST", "/deployments/d3/scans", {"day": 4, "packages": pk}, S)[0] == 200, "scan d3")
for adv, eco, pkg in (("AC", "wren", "ca"), ("AB", "wren", "base"), ("ACR", "crane", "base"), ("AT", "wren", "top")):
    r = req("POST", "/advisories", {"advisory_id": adv, "ecosystem": eco, "package": pkg,
                                    "ranges": [{"introduced": None, "fixed": None}], "severity": 10,
                                    "likelihood": 1, "day": 4}, F)
    ok(r[0] == 201, "adv " + adv)
r = req("GET", "/exposures?deployment_id=d3", tok=O)
via = {(e["ecosystem"], e["package"]): e["via"] for e in r[1]["exposures"]}
ok(via.get(("wren", "ca")) == [], f"cycle: no top-level {via}")
ok(via.get(("wren", "base")) == ["top"], f"diamond: top once {via}")
ok(via.get(("crane", "base")) == ["base"], f"other ecosystem: itself {via}")
ok(via.get(("wren", "top")) == ["top"], f"top-level: itself {via}")

# ---- the past ----
ok(req("POST", "/deployments/d4/changes", {"day": 5, "criticality": 5}, O)[0] == 200, "change d4")
ok(req("POST", "/deployments/d4/scans", {"day": 5, "packages": [{"ecosystem": "wren", "package": "base", "version": "1.0.0"}]}, S)[0] == 200, "scan d4")
ok(req("POST", "/deployments/d4/scans", {"day": 6, "packages": []}, S)[0] == 200, "scan d4 empty")
r = req("GET", "/deployments/d4?as_of=4", tok=O)
ok(r[0] == 200 and r[1]["deployment"]["criticality"] == 3 and r[1]["deployment"]["packages"] == [] and r[1]["deployment"]["last_scan_day"] is None, f"d4 as of 4 {r[1]}")
r = req("GET", "/deployments/d4?as_of=5", tok=O)
ok(r[0] == 200 and r[1]["deployment"]["criticality"] == 5 and r[1]["deployment"]["last_scan_day"] == 5 and len(r[1]["deployment"]["packages"]) == 1, f"d4 as of 5 {r[1]}")
r = req("GET", "/exposures?deployment_id=d4&as_of=5", tok=O)
ok(r[0] == 200 and [e["advisory_id"] for e in r[1]["exposures"]] == ["AB"] and r[1]["exposures"][0]["via"] == ["base"], f"d4 exposures as of 5 {r[1]}")
ok(req("GET", "/exposures?deployment_id=d4&as_of=6", tok=O)[1]["exposures"] == [], "d4 as of 6: none")
s5 = req("GET", "/summary?as_of=5", tok=O)
s6 = req("GET", "/summary?as_of=6", tok=O)
s = req("GET", "/summary", tok=O)
ok(s5[0] == 200 and s5[1]["day"] == 5 and s5[1]["open_exposures"] == s6[1]["open_exposures"] + 1, f"summary as of 5 {s5[1]} {s6[1]}")
ok(s6[1] == s[1], "as of the highest day = now")
ok(req("GET", "/summary?as_of=0", tok=O)[1]["open_exposures"] == 0, "as of 0")
for bad in ("7", "-1", "x", "", "1.5", "99999999999999999999999"):
    ok(req("GET", f"/summary?as_of={bad}", tok=O)[0] == 422, f"summary as_of {bad!r}")
    ok(req("GET", f"/exposures?as_of={bad}", tok=O)[0] == 422, f"exposures as_of {bad!r}")
    ok(req("GET", f"/deployments/d1?as_of={bad}", tok=O)[0] == 422, f"deployment as_of {bad!r}")
ok(req("GET", "/deployments/zz?as_of=x", tok=O)[0] == 404, "unknown id before as_of")
ok(req("GET", "/deployments/d5?as_of=1", tok=T1)[0] == 404, "another team's id with as_of")
ok(req("GET", "/exposures?limit=0&as_of=x", tok=O)[0] == 422, "limit before as_of")
r = req("GET", "/exposures?as_of=4&limit=1", tok=T1)
ok(r[0] == 200 and len(r[1]["exposures"]) == 1 and r[1]["has_more"], "paging with as_of")
after = r[1]["exposures"][0]
r2 = req("GET", f"/exposures?as_of=4&limit=500&after={after['deployment_id']}/{after['advisory_id']}", tok=T1)
allr = req("GET", "/exposures?as_of=4&limit=500", tok=T1)
ok(r2[1]["exposures"] == allr[1]["exposures"][1:], "after with as_of")
ok(all(e["deployment_id"] in ("d1", "d2", "d3") for e in allr[1]["exposures"]), "team scope with as_of")
ok(req("GET", "/exposures?as_of=4&ecosystem=crane", tok=O)[1]["exposures"][0]["package"] == "base", "ecosystem with as_of")
# a refused request of a later day changes no past
r = req("POST", "/deployments/d1/scans", {"day": 9, "packages": [{"ecosystem": "wren", "package": "nope", "version": "1.0.0"}]}, S)
ok(code(r) == "unknown_release", "refused scan")
ok(req("GET", "/summary?as_of=7", tok=O)[0] == 422, "a refused request does not raise the day")
print(f"{n - fails}/{n} ok")
sys.exit(1 if fails else 0)
