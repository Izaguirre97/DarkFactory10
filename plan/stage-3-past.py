"""stage-3-past.py URL: reads of the past across an export and import (builder's own).
1. A stage-3 history of days 0..4: every as_of read of every day is the same after export,
   reset and import.
2. A document of the stage-2 service (stage-2/app of this repository, started on a free port
   with a temporary data folder): after its import, as_of below its highest day is 422, the
   highest day reads, repeats answer as before, via is [package], and the floor survives a
   stage-3 export and import."""
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

URL = sys.argv[1]
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
fails = 0
n = 0


def req(base, m, p, body=None, tok=None, key=None, raw=None):
    h = {"Content-Type": "application/json"}
    if tok:
        h["Authorization"] = "Bearer " + tok
    if key:
        h["Idempotency-Key"] = key
    data = raw if raw is not None else (None if body is None else json.dumps(body).encode())
    r = urllib.request.Request(base + p, data=data, method=m, headers=h)
    try:
        with urllib.request.urlopen(r, timeout=30) as f:
            b = f.read()
            return f.status, b
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def ok(cond, what):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("FAIL", what)


F, S, O = "feed", "scan", "ops"
reset = {"teams": [{"team_id": "t1", "token": "tt1"}],
         "deployments": [{"deployment_id": f"d{i}", "team_id": "t1", "criticality": 1 + i % 5,
                          "windows": [0, 2, 4]} for i in range(1, 8)],
         "feed_token": F, "scanner_token": S, "ops_token": O}


def history(base, eco):
    """Days 0..4 of releases, advisories, scans, changes and plans."""
    k = 0
    sent = []

    def post(p, b, tok):
        nonlocal k
        k += 1
        r = req(base, "POST", p, b, tok, key=f"h{k}")
        sent.append((p, b, tok, f"h{k}", r))
        return r
    for v in ("1.0.0", "1.1.0", "1.2.0", "2.0.0"):
        post("/releases", {"ecosystem": eco, "package": "libz", "version": v, "day": 0}, F)
    post("/releases", {"ecosystem": eco, "package": "app", "version": "1.0.0", "day": 0}, F)
    for i in range(1, 8):
        post(f"/deployments/d{i}/scans", {"day": 0, "packages": [
            {"ecosystem": eco, "package": "libz", "version": "1.0.0" if i % 2 else "1.1.0"},
            {"ecosystem": eco, "package": "app", "version": "1.0.0"}]}, S)
    post("/advisories", {"advisory_id": "A1", "ecosystem": eco, "package": "libz",
                         "ranges": [{"introduced": None, "fixed": "1.2.0"}], "severity": 70,
                         "likelihood": 400, "day": 1}, F)
    post("/deployments/d3/changes", {"day": 2, "criticality": 5, "windows": [1]}, O)
    post("/plans", {"day": 2, "slots": 2}, O)
    post("/advisories/A1/exploited", {"day": 3}, F)
    post("/deployments/d1/scans", {"day": 3, "packages": [
        {"ecosystem": eco, "package": "libz", "version": "1.2.0"}]}, S)
    post("/advisories", {"advisory_id": "A2", "ecosystem": eco, "package": "app",
                         "ranges": [{"introduced": None, "fixed": None}], "severity": 20,
                         "likelihood": 10, "day": 4}, F)
    post("/plans", {"day": 4, "slots": 3}, O)
    return sent


def reads(base, days, extra=""):
    out = {}
    for d in days:
        q = f"as_of={d}" if d is not None else ""
        out[(d, "s")] = req(base, "GET", "/summary?" + q, tok=O)
        out[(d, "e")] = req(base, "GET", "/exposures?limit=500&" + q + extra, tok=O)
        for i in (1, 3):
            out[(d, f"d{i}")] = req(base, "GET", f"/deployments/d{i}?" + q, tok=O)
    return out


# ---- 1. stage-3 history across export and import ----
ok(req(URL, "POST", "/_test/reset", reset)[0] == 204, "reset")
sent = history(URL, "wren")
ok(all(r[0] in (200, 201) for *_x, r in sent), "history accepted")
before = reads(URL, [0, 1, 2, 3, 4, None])
ok(json.loads(before[(1, "s")][1])["open_exposures"] == 7, "day 1: seven open")
ok(json.loads(before[(0, "s")][1])["open_exposures"] == 0, "day 0: none")
ok(json.loads(before[(2, "d3")][1])["deployment"]["criticality"] == 5, "day 2 criticality")
ok(json.loads(before[(1, "d3")][1])["deployment"]["criticality"] == 4, "day 1 criticality")
st, doc = req(URL, "GET", "/_test/export", tok=O)
ok(st == 200, "export")
ok(req(URL, "POST", "/_test/reset", reset)[0] == 204, "reset again")
ok(req(URL, "POST", "/_test/import", raw=doc)[0] == 204, "import")
after = reads(URL, [0, 1, 2, 3, 4, None])
ok(before == after, "every past read the same after import")
for p, b, tok, key, r in sent:
    ok(req(URL, "POST", p, b, tok, key=key) == r, f"repeat {p}")

# ---- 2. a stage-2 document ----
s = socket.socket()
s.bind(("127.0.0.1", 0))
port = s.getsockname()[1]
s.close()
tmp = tempfile.mkdtemp(prefix="s2doc-")
env = dict(os.environ, PORT=str(port), DATA_DIR=tmp)
proc = subprocess.Popen([sys.executable, os.path.join(HERE, "stage-2", "app", "server.py")], env=env,
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    B2 = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            if req(B2, "GET", "/health")[0] == 200:
                break
        except OSError:
            time.sleep(0.1)
    ok(req(B2, "POST", "/_test/reset", reset)[0] == 204, "stage-2 reset")
    sent2 = history(B2, "heron")
    st, doc2 = req(B2, "GET", "/_test/export", tok=O)
    ok(st == 200, "stage-2 export")
finally:
    proc.kill()
    proc.wait()
ok(req(URL, "POST", "/_test/import", raw=doc2)[0] == 204, "stage-2 document imports")
for d in (0, 3):
    ok(req(URL, "GET", f"/summary?as_of={d}", tok=O)[0] == 422, f"as_of {d} below the floor")
    ok(req(URL, "GET", f"/exposures?as_of={d}", tok=O)[0] == 422, f"exposures as_of {d} below the floor")
    ok(req(URL, "GET", f"/deployments/d1?as_of={d}", tok=O)[0] == 422, f"deployment as_of {d} below the floor")
ok(req(URL, "GET", "/summary?as_of=4", tok=O)[0] == 200, "as_of the highest day")
for p, b, tok, key, r in sent2:
    ok(req(URL, "POST", p, b, tok, key=key) == r, f"stage-2 repeat {p}")
ex = json.loads(req(URL, "GET", "/exposures?limit=500", tok=O)[1])["exposures"]
ok(ex and all(e["via"] == [e["package"]] for e in ex), "via is the package itself")
r = req(URL, "POST", "/releases", {"ecosystem": "heron", "package": "app", "version": "2.0", "day": 5,
                                   "requires": [{"package": "libz", "range": {"introduced": "1.2", "fixed": None}}]},
        F, key="n1")
ok(r[0] == 201, "the quarter continues")
st, doc3 = req(URL, "GET", "/_test/export", tok=O)
ok(req(URL, "POST", "/_test/reset", reset)[0] == 204, "reset")
ok(req(URL, "POST", "/_test/import", raw=doc3)[0] == 204, "import of the continued document")
ok(req(URL, "GET", "/summary?as_of=3", tok=O)[0] == 422, "the floor survives an export")
ok(req(URL, "GET", "/summary?as_of=5", tok=O)[0] == 200, "day 5 reads")
bad = json.loads(doc3)
bad["floor"] = 0
ok(req(URL, "POST", "/_test/import", raw=json.dumps(bad).encode())[0] == 422, "a changed floor is not ours")
print(f"{n - fails}/{n} ok")
sys.exit(1 if fails else 0)
