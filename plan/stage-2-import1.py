"""imp.py URL1 URL2: drive a stage-1 service, export, import into stage 2, compare repeats."""
import json, sys, urllib.request
U1, U2 = sys.argv[1], sys.argv[2]
def req(u, m, p, body=None, tok=None, key=None, raw=None):
    h = {"Content-Type": "application/json"}
    if tok: h["Authorization"] = "Bearer " + tok
    if key: h["Idempotency-Key"] = key
    data = raw if raw is not None else (None if body is None else json.dumps(body).encode())
    r = urllib.request.Request(u + p, data=data, method=m, headers=h)
    try:
        with urllib.request.urlopen(r) as f: return f.status, f.read()
    except urllib.error.HTTPError as e: return e.code, e.read()
F, S, O, T1 = "feed", "scan", "ops", "tt1"
reset = {"teams": [{"team_id": "t1", "token": T1}], "deployments": [{"deployment_id": "d:1", "team_id": "t1", "criticality": 3, "windows": [0,1,2,3,4,5,6]}, {"deployment_id": "d2", "team_id": "t1", "criticality": 2, "windows": [1]}],
  "feed_token": F, "scanner_token": S, "ops_token": O}
calls = [("POST", "/releases", {"package": "libz", "version": "1.0.0", "day": 0}, F, "r1"),
 ("POST", "/releases", {"package": "libz", "version": "1.1.0", "day": 0}, F, "r2"),
 ("POST", "/releases", {"package": "libz", "version": "1.1", "day": 0}, F, "r3"),
 ("POST", "/advisories", {"advisory_id": "A1", "package": "libz", "ranges": [{"introduced": None, "fixed": "1.1.0"}], "severity": 80, "likelihood": 500, "day": 1}, F, "a1"),
 ("POST", "/deployments/d%3A1/scans", {"day": 1, "packages": [{"package": "libz", "version": "1.0.0"}]}, S, "s1"),
 ("POST", "/deployments/d2/scans", {"day": 1, "packages": [{"package": "libz", "version": "1.0.0"}]}, S, "s2"),
 ("POST", "/advisories/A1/exploited", {"day": 2}, F, "x1"),
 ("POST", "/tokens", {"role": "feed", "token": "feed2", "day": 2}, O, "t1"),
 ("POST", "/plans", {"day": 3, "slots": 1}, O, "p1"),
 ("POST", "/releases", {"package": "libz", "version": "1.0.0", "day": 3}, "feed2", "r4"),
 ("POST", "/releases", {"package": "libz", "version": "1.0.0", "day": 1}, "feed2", "r5"),
]
assert req(U1, "POST", "/_test/reset", reset)[0] == 204
first = []
for m, p, b, t, k in calls: first.append(req(U1, m, p, b, t, k))
first.append(req(U1, "POST", "/releases", raw=b'{"package": "libz", "version": "\xff"}', tok="feed2", key="bad1"))
st, doc = req(U1, "GET", "/_test/export")
s1sum = req(U1, "GET", "/summary", tok=O)
assert st == 200
st, b = req(U2, "POST", "/_test/import", raw=doc); print("import", st, b[:200])
fails = 0
for (m, p, b, t, k), f in zip(calls, first):
    t2 = "feed2" if t == F else t
    if t == F and k in ("r1","r2","r3","a1","x1"): t2 = F  # old token replaced: unknown now
    g = req(U2, m, p, b, t2, k)
    if t2 == F: continue
    if g != f: fails += 1; print("DIFF", k, f, g)
g = req(U2, "POST", "/releases", raw=b'{"package": "libz", "version": "\xff"}', tok="feed2", key="bad1")
if g != first[-1]: fails += 1; print("DIFF bad1", first[-1], g)
s2sum = req(U2, "GET", "/summary", tok=O)
if s1sum != s2sum: fails += 1; print("summary", s1sum, s2sum)
e = json.loads(req(U2, "GET", "/exposures", tok=O)[1]); print(e)
if any(x.get("ecosystem") != "plain" for x in e["exposures"]): fails += 1
d = json.loads(req(U2, "GET", "/deployments/d%3A1", tok=O)[1]); print(d)
r = req(U2, "POST", "/releases", {"package": "libz", "version": "2.0.0", "day": 2}, "feed2", "n1"); print("stale continues", r)
if r[0] != 409: fails += 1
r = req(U2, "POST", "/plans", {"day": 3, "slots": 1}, O, "p2"); print("planned day", r)
if r[0] != 409: fails += 1
print("fails", fails)
