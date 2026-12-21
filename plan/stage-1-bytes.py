import http.client, json, subprocess, sys, time
host, port, restart = sys.argv[1], int(sys.argv[2]), sys.argv[3]
def raw(m, p, b=None, tok=None, key=None):
    c = http.client.HTTPConnection(host, port, timeout=10); h = {}
    if tok: h["Authorization"] = "Bearer " + tok
    if key: h["Idempotency-Key"] = key
    c.request(m, p, body=None if b is None else json.dumps(b), headers=h); r = c.getresponse(); t = r.read(); c.close(); return r.status, t
reset = {"teams": [{"team_id": "t1", "token": "T"}], "deployments": [{"deployment_id": "d1", "team_id": "t1", "criticality": 3, "windows": [0]}], "feed_token": "F", "scanner_token": "S", "ops_token": "O"}
raw("POST", "/_test/reset", reset)
a = [raw("POST", "/releases", {"package": "libz", "version": "1.0.0", "day": 0}, "F", "b1"),
     raw("POST", "/deployments/d1/scans", {"day": 0, "packages": [{"package": "libz", "version": "1.0.0"}]}, "S", "b2"),
     raw("POST", "/plans", {"day": 0, "slots": 2}, "O", "b3")]
subprocess.run(restart, shell=True, check=True); time.sleep(1.5)
b = [raw("POST", "/releases", {"package": "libz", "version": "1.0.0", "day": 0}, "F", "b1"),
     raw("POST", "/deployments/d1/scans", {"day": 0, "packages": [{"package": "libz", "version": "1.0.0"}]}, "S", "b2"),
     raw("POST", "/plans", {"day": 0, "slots": 2}, "O", "b3")]
print("byte-identical after restart:", a == b)
