"""inplace_test.py PHASE URL OUT: phase 'make' drives a fresh service and records the keyed answers;
phase 'check' repeats them (tokens as they stand after the run) and records the answers again."""
import json, sys, urllib.request
PH, U, OUT = sys.argv[1:4]
def req(m, p, body=None, tok=None, key=None):
    h = {"Content-Type": "application/json"}
    if tok: h["Authorization"] = "Bearer " + tok
    if key: h["Idempotency-Key"] = key
    r = urllib.request.Request(U + p, data=None if body is None else json.dumps(body).encode(), method=m, headers=h)
    try:
        with urllib.request.urlopen(r) as f: return [f.status, f.read().decode()]
    except urllib.error.HTTPError as e: return [e.code, e.read().decode()]
reset = {"teams": [{"team_id": "t1", "token": "tt1"}], "deployments": [{"deployment_id": "d:1", "team_id": "t1", "criticality": 3, "windows": [0,1,2,3,4,5,6]}, {"deployment_id": "d2", "team_id": "t1", "criticality": 2, "windows": [1]}],
  "feed_token": "feed", "scanner_token": "scan", "ops_token": "ops"}
calls = [("POST", "/releases", {"package": "libz", "version": "1.0.0", "day": 0}, "feed", "r1"),
 ("POST", "/releases", {"package": "libz", "version": "1.1.0", "day": 0}, "feed", "r2"),
 ("POST", "/advisories", {"advisory_id": "A1", "package": "libz", "ranges": [{"introduced": None, "fixed": "1.1.0"}], "severity": 80, "likelihood": 500, "day": 1}, "feed", "a1"),
 ("POST", "/deployments/d%3A1/scans", {"day": 1, "packages": [{"package": "libz", "version": "1.0.0"}]}, "scan", "s1"),
 ("POST", "/deployments/d2/scans", {"day": 1, "packages": [{"package": "libz", "version": "1.0.0"}]}, "scan", "s2"),
 ("POST", "/advisories/A1/exploited", {"day": 2}, "feed", "x1"),
 ("POST", "/plans", {"day": 3, "slots": 1}, "ops", "p1"),
 ("POST", "/releases", {"package": "libz", "version": "1.0.0", "day": 3}, "feed", "r4"),
 ("POST", "/releases", {"package": "libz", "version": "1.0.0", "day": 1}, "feed", "r5"),
 ("POST", "/releases", {"package": "libz", "version": "x"}, "feed", "bad")]
if PH == "make":
    assert req("POST", "/_test/reset", reset)[0] == 204
out = [req(m, p, b, t, k) for m, p, b, t, k in calls]
out.append(req("GET", "/summary", tok="ops")); out.append(req("GET", "/exposures", tok="ops")[0])
out.append(req("POST", "/plans", {"day": 3, "slots": 1}, "ops", "p-new")); out.append(req("POST", "/releases", {"package": "libz", "version": "2.0.0", "day": 2}, "feed", "n1"))
json.dump(out, open(OUT, "w"), indent=0)
print(PH, [o[0] if isinstance(o, list) else o for o in out])
