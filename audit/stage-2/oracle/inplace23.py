"""03c738f writes a data folder; 9215c35 starts on it in place. Keyed repeats must be byte-identical."""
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
shutil.rmtree(DATA, ignore_errors=True); os.makedirs(DATA)
RESET = {"teams": [{"team_id": "t1", "token": "T1"}], "deployments": [{"deployment_id": "d1", "team_id": "t1", "criticality": 3, "windows": [0, 3]}],
         "feed_token": "F", "scanner_token": "S", "ops_token": "O"}
p = start(OLD)
seq = [("POST", "/_test/reset", RESET, None, None),
       ("POST", "/releases", {"package": "lib", "version": "1.0.0"}, "F", "r1"),
       ("POST", "/releases", {"package": "lib", "version": "1.1.0"}, "F", "r2"),
       ("POST", "/advisories", {"advisory_id": "A1", "package": "lib", "affected": [{"introduced": "1.0.0", "fixed": "1.1.0"}], "severity": 7, "fix_by": 5}, "F", "a1"),
       ("POST", "/scans", {"deployment_id": "d1", "packages": [{"package": "lib", "version": "1.0.0"}]}, "S", "s1"),
       ("POST", "/releases", {"package": "lib", "version": "bad version"}, "F", "r3")]
first = {}
for m, path, b, t, k in seq:
    first[k] = req(m, path, b, t, k); print("old", k, first[k][0], first[k][1][:100])
s_old = req("GET", "/exposures", None, "O"); p.terminate(); p.wait()
print("base.json old:", open(os.path.join(DATA, "base.json")).read()[:200] if os.path.exists(os.path.join(DATA, "base.json")) else os.listdir(DATA))
p = start(NEW)
ok = True
for m, path, b, t, k in seq[1:]:
    r = req(m, path, b, t, k); same = r == first[k]; ok &= same
    print("new", k, r[0], "SAME" if same else "DIFF " + repr(r[1][:160]))
s_new = req("GET", "/exposures", None, "O"); print("exposures same:", s_new == s_old, s_new[0]); ok &= s_new == s_old
p.terminate(); p.wait()
print("RESULT", "pass" if ok else "fail"); print(open(DATA + ".err").read()[-1500:])
