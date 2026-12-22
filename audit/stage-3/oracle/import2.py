"""Stage-2 export imported into stage 3 (S-3.31, S-3.32): byte-exact repeats, plain packages, the quarter goes on.
usage: import1.py STAGE1_URL STAGE2_URL"""
import json, sys, urllib.request, urllib.error
S1, S2 = sys.argv[1], sys.argv[2]
ok = []
def raw(url, method, path, body=None, token=None, key=None):
    h = {"Content-Type": "application/json"}
    if token: h["Authorization"] = "Bearer " + token
    if key: h["Idempotency-Key"] = key
    req = urllib.request.Request(url + path, data=None if body is None else json.dumps(body).encode(), method=method, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=10) as r: return r.status, r.read()
    except urllib.error.HTTPError as e: return e.code, e.read()
def check(name, cond, detail=""):
    ok.append(cond); print(("PASS " if cond else "FAIL ") + name + ("" if cond else " -- " + str(detail)[:400]))
R = {"teams": [{"team_id": "t1", "token": "T1"}], "deployments": [{"deployment_id": "d1", "team_id": "t1", "criticality": 4, "windows": [0,1,2,3,4,5,6]}],
     "feed_token": "F", "scanner_token": "S", "ops_token": "O"}
raw(S1, "POST", "/_test/reset", R)
first = {}
for k, (path, tok, body) in {
    "r1": ("/releases", "F", {"package": "libz", "version": "1.0.0", "day": 0}),
    "w1": ("/releases", "F", {"ecosystem": "wren", "package": "wz", "version": "1.0.0", "day": 0}),
    "r2": ("/releases", "F", {"package": "libz", "version": "1.2.0", "day": 0}),
    "a1": ("/advisories", "F", {"advisory_id": "A1", "package": "libz", "ranges": [{"introduced": None, "fixed": "1.2.0"}], "severity": 80, "likelihood": 5, "day": 1}),
    "s1": ("/deployments/d1/scans", "S", {"day": 2, "packages": [{"package": "libz", "version": "1.0.0"}]}),
    "bad": ("/releases", "F", {"package": "libz", "version": "x", "day": 2}),
    "p1": ("/plans", "O", {"day": 3, "slots": 2}),
    "tk": ("/tokens", "O", {"team_id": "t1", "token": "T1b", "day": 3}),
}.items():
    first[k] = (path, tok, body, raw(S1, "POST", path, body, tok, k))
doc = raw(S1, "GET", "/_test/export")
check("s1-export", doc[0] == 200, doc[0])
raw(S2, "POST", "/_test/reset", R)
imp = raw(S2, "POST", "/_test/import", json.loads(doc[1]))
check("import-stage2", imp[0] == 204, imp)
for k, (path, tok, body, resp) in first.items():
    again = raw(S2, "POST", path, body, tok, k)
    check(f"repeat-{k}", again == resp, (again, resp))
dep = json.loads(raw(S2, "GET", "/deployments/d1", token="O")[1])["deployment"]
check("plain", dep["packages"] == [{"ecosystem": "plain", "package": "libz", "version": "1.0.0"}] and dep["last_scan_day"] == 2, dep)
ex = json.loads(raw(S2, "GET", "/exposures", token="O")[1])["exposures"]
check("exposure-kept", [(e["deployment_id"], e["advisory_id"], e["ecosystem"], e["opened_day"], e["fix_by"], e.get("via")) for e in ex] == [("d1", "A1", "plain", 2, 32, ["libz"])], ex)
check("asof-below-floor", raw(S2, "GET", "/exposures?as_of=2", token="O")[0] == 422, raw(S2, "GET", "/exposures?as_of=2", token="O"))
check("asof-summary-below-floor", raw(S2, "GET", "/summary?as_of=0", token="O")[0] == 422)
check("asof-dep-below-floor", raw(S2, "GET", "/deployments/d1?as_of=1", token="O")[0] == 422)
a3 = raw(S2, "GET", "/exposures?as_of=3", token="O")
check("asof-at-floor", a3[0] == 200 and len(json.loads(a3[1])["exposures"]) == 1, a3)
check("same-version-wren", json.loads(raw(S2, "POST", "/releases", {"ecosystem": "wren", "package": "wz", "version": "1.0.0+b", "day": 3}, "F", "w-again")[1])["error"]["code"] == "already_released")
check("stale-continues", json.loads(raw(S2, "POST", "/releases", {"package": "libz", "version": "2.0.0", "day": 2}, "F", "after1")[1])["error"]["code"] == "stale_time")
check("old-token-gone", raw(S2, "GET", "/deployments/d1", token="T1")[0] == 401)
check("new-token", raw(S2, "GET", "/deployments/d1", token="T1b")[0] == 200)
check("plan-day-taken", json.loads(raw(S2, "POST", "/plans", {"day": 3, "slots": 2}, "O", "p-again")[1])["error"]["code"] == "already_planned")
nx = raw(S2, "POST", "/plans", {"day": 4, "slots": 2}, "O", "p4")
check("plan-continues", nx[0] == 201, nx)
print(f"PROBES {sum(ok)} passed of {len(ok)}")
