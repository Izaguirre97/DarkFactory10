"""Encoded ids across restart and import: enc.py URL RESTART-CMD"""
import json, subprocess, sys, time, urllib.request
sys.argv = sys.argv[:1] + sys.argv[1:]
URL, RESTART = sys.argv[1].rstrip("/"), sys.argv[2]
F = []
def req(m, p, b=None, tok=None, key=None):
    r = urllib.request.Request(URL + p, data=None if b is None else json.dumps(b).encode(), method=m)
    if tok: r.add_header("Authorization", "Bearer " + tok)
    if key: r.add_header("Idempotency-Key", key)
    try:
        with urllib.request.urlopen(r, timeout=10) as x:
            t = x.read(); return x.status, (json.loads(t) if t else None)
    except urllib.error.HTTPError as e:
        t = e.read(); return e.code, (json.loads(t) if t else None)
def want(name, got, status):
    if got[0] != status: F.append(f"{name}: want {status} got {got}")
    return got[1]
reset = {"teams": [{"team_id": "t:1", "token": "T"}], "deployments": [{"deployment_id": "dep:001", "team_id": "t:1", "criticality": 2, "windows": [0, 1, 2, 3, 4, 5, 6]}],
         "feed_token": "F", "scanner_token": "S", "ops_token": "O"}
want("reset", req("POST", "/_test/reset", reset), 204)
want("rel", req("POST", "/releases", {"package": "libz", "version": "1.0.0", "day": 0}, "F", "r1"), 201)
want("rel2", req("POST", "/releases", {"package": "libz", "version": "1.1.0", "day": 0}, "F", "r2"), 201)
want("adv", req("POST", "/advisories", {"advisory_id": "A:1", "package": "libz", "ranges": [{"introduced": None, "fixed": "1.1.0"}], "severity": 50, "likelihood": 5, "day": 0}, "F", "a1"), 201)
scan = {"day": 1, "packages": [{"package": "libz", "version": "1.0.0"}]}
first = req("POST", "/deployments/dep%3A001/scans", scan, "S", "s1")
want("scan encoded", first, 200)
want("scan plain same key", req("POST", "/deployments/dep:001/scans", scan, "S", "s1"), 200)
want("change encoded", req("POST", "/deployments/dep%3a001/changes", {"day": 1, "criticality": 4}, "O", "c1"), 200)
want("exploit encoded", req("POST", "/advisories/A%3A1/exploited", {"day": 1}, "F", "x1"), 200)
want("plan", req("POST", "/plans", {"day": 1, "slots": 3}, "O", "p1"), 201)
rec = req("GET", "/deployments/dep%3A001", tok="O")[1]
summ = req("GET", "/summary", tok="O")[1]
st, doc = req("GET", "/_test/export")
want("reset2", req("POST", "/_test/reset", reset), 204)
want("import", req("POST", "/_test/import", doc), 204)
if req("GET", "/deployments/dep:001", tok="O")[1] != rec: F.append("import record differs")
subprocess.run(RESTART, shell=True, check=True)
for _ in range(100):
    try:
        if req("GET", "/health")[0] == 200: break
    except Exception: time.sleep(0.1)
else:
    F.append("no health after restart")
if req("GET", "/deployments/dep%3A001", tok="O")[1] != rec: F.append("restart record differs")
if req("GET", "/summary", tok="O")[1] != summ: F.append("restart summary differs")
if req("POST", "/deployments/dep%3A001/scans", scan, "S", "s1") != first: F.append("restart key replay differs")
want("reuse other body", req("POST", "/deployments/dep:001/scans", {"day": 1, "packages": []}, "S", "s1"), 409)
print("FAILS", len(F)); [print(" ", f) for f in F]
