"""A stage-2 service (03c738f) takes accepted requests; stage 3 starts in place on its data.
Keyed repeats must be byte-identical; exposures equal apart from the added via; new requests continue."""
import sys, os, json, time, subprocess, urllib.request, shutil
OLD, NEW, DATA, PORT = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4])
URL = f"http://127.0.0.1:{PORT}"
def req(m, p, body=None, tok=None, key=None):
    data = None if body is None else json.dumps(body).encode()
    r = urllib.request.Request(URL + p, data=data, method=m)
    if body is not None: r.add_header("Content-Type", "application/json")
    if tok: r.add_header("Authorization", "Bearer " + tok)
    if key: r.add_header("Idempotency-Key", key)
    try:
        with urllib.request.urlopen(r, timeout=10) as f: return f.status, f.read()
    except urllib.error.HTTPError as e: return e.code, e.read()
def start(app):
    env = dict(os.environ, DATA_DIR=DATA, PORT=str(PORT))
    p = subprocess.Popen([sys.executable, os.path.join(app, "server.py")], env=env, stdout=subprocess.DEVNULL, stderr=open(DATA + ".err", "a"))
    for _ in range(100):
        try:
            if req("GET", "/health")[0] == 200: return p
        except Exception: pass
        time.sleep(0.1)
    raise SystemExit("no start " + app)
shutil.rmtree(DATA, ignore_errors=True); os.makedirs(DATA); open(DATA + ".err", "w").close()
W = [0, 1, 2, 3, 4, 5, 6]
RESET = {"teams": [{"team_id": "t1", "token": "T1"}], "deployments": [
    {"deployment_id": "d1", "team_id": "t1", "criticality": 3, "windows": W},
    {"deployment_id": "d2", "team_id": "t1", "criticality": 4, "windows": W}],
    "feed_token": "F", "scanner_token": "S", "ops_token": "O"}
seq = [("POST", "/releases", {"ecosystem": "wren", "package": "libz", "version": "1.0.0", "day": 0}, "F", "r1"),
       ("POST", "/releases", {"ecosystem": "wren", "package": "libz", "version": "1.1.0", "day": 0}, "F", "r2"),
       ("POST", "/releases", {"package": "pk", "version": "1.0.0", "day": 0}, "F", "r3"),
       ("POST", "/releases", {"package": "pk", "version": "2.0.0", "day": 0}, "F", "r4"),
       ("POST", "/deployments/d1/scans", {"day": 1, "packages": [{"ecosystem": "wren", "package": "libz", "version": "1.0.0"}, {"package": "pk", "version": "1.0.0"}]}, "S", "s1"),
       ("POST", "/deployments/d2/scans", {"day": 1, "packages": [{"ecosystem": "wren", "package": "libz", "version": "1.0.0"}]}, "S", "s2"),
       ("POST", "/advisories", {"advisory_id": "A1", "ecosystem": "wren", "package": "libz", "day": 2, "severity": 80, "likelihood": 5, "ranges": [{"introduced": None, "fixed": "1.1.0"}]}, "F", "a1"),
       ("POST", "/advisories", {"advisory_id": "A2", "package": "pk", "day": 2, "severity": 30, "likelihood": 5, "ranges": [{"introduced": None, "fixed": "2.0.0"}]}, "F", "a2"),
       ("POST", "/advisories/A1/exploited", {"day": 3}, "F", "x1"),
       ("POST", "/yanks", {"package": "pk", "version": "2.0.0", "day": 3}, "F", "y1"),
       ("POST", "/plans", {"day": 4, "slots": 1}, "O", "p1")]
req("POST", "/_test/reset", RESET) if False else None
p = start(OLD); print("reset", req("POST", "/_test/reset", RESET)[0])
first = {}
for m, path, b, t, k in seq:
    first[k] = req(m, path, b, t, k); print("old", k, first[k][0], first[k][1][:90])
ex_old = json.loads(req("GET", "/exposures", None, "O")[1]); sm_old = req("GET", "/summary", None, "O")
p.terminate(); p.wait()
p = start(NEW)
ok = True
for m, path, b, t, k in seq:
    r = req(m, path, b, t, k); same = r == first[k]; ok &= same
    print("new", k, r[0], "SAME" if same else "DIFF " + repr(r[1][:200]))
ex_new = json.loads(req("GET", "/exposures", None, "O")[1])
strip = lambda ex: [{k: v for k, v in e.items() if k != "via"} for e in ex["exposures"]]
e_ok = strip(ex_new) == strip(ex_old) and all("via" in e for e in ex_new["exposures"]); ok &= e_ok
print("exposures same apart from via:", e_ok, [e.get("via") for e in ex_new["exposures"]])
s_ok = req("GET", "/summary", None, "O") == sm_old; ok &= s_ok; print("summary same:", s_ok)
r = req("POST", "/plans", {"day": 5, "slots": 1}, "O", "p2"); print("new plan day 5:", r[0], r[1][:200]); ok &= r[0] == 201
r = req("GET", "/exposures?as_of=4", None, "O"); print("as_of 4 after in-place start:", r[0], r[1][:160])
p.terminate(); p.wait()
print("RESULT", "pass" if ok else "fail"); print(open(DATA + ".err").read()[-800:])
