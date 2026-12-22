"""edge2.py URL SRVCMD: stage-2 edge checks (builder's own)."""
import json, sys, subprocess, time, urllib.request
URL = sys.argv[1]; SRV = sys.argv[2] if len(sys.argv) > 2 else None
fails = 0; n = 0; K = [0]
def req(m, p, body=None, tok=None, key=True, raw=None):
    h = {"Content-Type": "application/json"}
    if tok: h["Authorization"] = "Bearer " + tok
    if key and m == "POST" and not p.startswith("/_test"):
        K[0] += 1; h["Idempotency-Key"] = key if isinstance(key, str) else f"k{K[0]}"
    data = raw if raw is not None else (None if body is None else json.dumps(body).encode())
    r = urllib.request.Request(URL + p, data=data, method=m, headers=h)
    try:
        with urllib.request.urlopen(r) as f: b = f.read(); return f.status, (json.loads(b) if b else None), b
    except urllib.error.HTTPError as e:
        b = e.read(); return e.code, (json.loads(b) if b else None), b
def ok(cond, what):
    global fails, n
    n += 1
    if not cond: fails += 1; print("FAIL", what)
def code(r): return r[1]["error"]["code"] if r[1] and "error" in r[1] else None
F, S, O, T1, T2 = "feed", "scan", "ops", "tt1", "tt2"
reset = {"teams": [{"team_id": "t1", "token": T1}, {"team_id": "t2", "token": T2}],
  "deployments": [{"deployment_id": f"d{i}", "team_id": "t1" if i < 4 else "t2", "criticality": 3, "windows": [0,1,2,3,4,5,6]} for i in range(1, 6)],
  "feed_token": F, "scanner_token": S, "ops_token": O}
ok(req("POST", "/_test/reset", reset)[0] == 204, "reset")
r = req("POST", "/releases", {"ecosystem": "heron", "package": "libz", "version": "1.0", "day": 0}, F)
ok(r[0] == 201 and r[1]["release"] == {"ecosystem": "heron", "package": "libz", "version": "1.0", "day": 0}, f"heron release {r}")
r = req("POST", "/releases", {"ecosystem": "heron", "package": "libz", "version": "2.0", "day": 0}, F); ok(r[0] == 201, "2.0")
r = req("POST", "/releases", {"ecosystem": "heron", "package": "libz", "version": "2.0.0", "day": 0}, F); ok(r[0] == 409 and code(r) == "already_released", f"same version {r}")
r = req("POST", "/releases", {"ecosystem": "heron", "package": "libz", "version": "0!2.0", "day": 0}, F); ok(code(r) == "already_released", f"epoch same {r}")
r = req("POST", "/releases", {"ecosystem": "crane", "package": "libz", "version": "2.0", "day": 0}, F); ok(r[0] == 201, "crane other pkg")
r = req("POST", "/releases", {"package": "libz", "version": "1.0.0", "day": 0}, F); ok(r[0] == 201 and r[1]["release"]["ecosystem"] == "plain", f"plain default {r}")
r = req("POST", "/releases", {"ecosystem": "plain", "package": "libz", "version": "1.0.0", "day": 0}, F); ok(code(r) == "already_released", "plain explicit same")
for bad in ["pypi", None, 3, "", "Plain"]:
    r = req("POST", "/releases", {"ecosystem": bad, "package": "libq", "version": "1.0.0", "day": 0}, F); ok(r[0] == 422, f"eco {bad!r} {r[0]}")
for eco, v in [("wren", "1.0.0-01"), ("wren", "1.0"), ("wren", "1.0.0-"), ("wren", "1.0.0+"), ("wren", "01.0.0"), ("heron", "1.0.0.0.0.0"), ("heron", "1.0rc"), ("heron", "1.0post1"), ("heron", "1.0a1.post1"), ("heron", "01.0"), ("crane", "a1.0"), ("crane", "1.0-"), ("crane", "1:2:3"), ("crane", "1.1234567890"), ("crane", "01:1.0"), ("plain", "1.0"), ("plain", "1.0.0-rc1"), ("wren", "1.0.1234567890"), ("crane", "1.0_1")]:
    r = req("POST", "/releases", {"ecosystem": eco, "package": "libq", "version": v, "day": 0}, F); ok(r[0] == 422, f"bad version {eco} {v} {r[0]}")
w64 = "1.0.0-" + "a" * 58; ok(len(w64) == 64, "len")
r = req("POST", "/releases", {"ecosystem": "wren", "package": "libw", "version": w64, "day": 0}, F); ok(r[0] == 201, "wren 64")
r = req("POST", "/releases", {"ecosystem": "wren", "package": "libw", "version": w64 + "a", "day": 0}, F); ok(r[0] == 422, "wren 65")
for eco, v in [("wren", "1.0.0-rc.1+b.7"), ("wren", "1.0.0+exp.7"), ("heron", "1!0.3"), ("heron", "3.1.dev0"), ("heron", "2.0.post3"), ("crane", "2:0.9~rc1-1"), ("crane", "1.10+dfsg.1"), ("crane", "1.0001")]:
    r = req("POST", "/releases", {"ecosystem": eco, "package": "libv", "version": v, "day": 0}, F); ok(r[0] == 201, f"good {eco} {v} {r}")
# ranges
r = req("POST", "/advisories", {"advisory_id": "Aeq", "ecosystem": "heron", "package": "libz", "ranges": [{"introduced": "1.0", "fixed": "1.0.0"}], "severity": 50, "likelihood": 100, "day": 0}, F); ok(r[0] == 422, f"equal bounds {r[0]}")
r = req("POST", "/advisories", {"advisory_id": "Abad", "ecosystem": "heron", "package": "libz", "ranges": [{"introduced": "1.0", "fixed": "2.0-1"}], "severity": 50, "likelihood": 100, "day": 0}, F); ok(r[0] == 422, f"range not heron {r[0]}")
r = req("POST", "/advisories", {"advisory_id": "A1", "ecosystem": "heron", "package": "libz", "ranges": [{"introduced": "1.0.0", "fixed": "2.0.0"}], "severity": 50, "likelihood": 100, "day": 0}, F)
ok(r[0] == 201 and r[1]["advisory"]["ecosystem"] == "heron" and r[1]["advisory"]["ranges"] == [{"introduced": "1.0.0", "fixed": "2.0.0"}], f"adv {r}")
# scans
pk = [{"ecosystem": "heron", "package": "libz", "version": "1.0.0"}, {"package": "libz", "version": "1.0.0"}, {"ecosystem": "crane", "package": "libz", "version": "2.0-0"}]
r = req("POST", "/deployments/d1/scans", {"day": 1, "packages": pk}, S)
ok(r[0] == 200 and [(p["ecosystem"], p["version"]) for p in r[1]["deployment"]["packages"]] == [("crane", "2.0-0"), ("heron", "1.0.0"), ("plain", "1.0.0")], f"scan order/text {r}")
r = req("POST", "/deployments/d2/scans", {"day": 1, "packages": [{"ecosystem": "heron", "package": "libz", "version": "1.0"}, {"ecosystem": "heron", "package": "libz", "version": "1.0.0"}]}, S); ok(r[0] == 422, "dup in eco")
r = req("POST", "/deployments/d2/scans", {"day": 1, "packages": [{"ecosystem": "heron", "package": "libz", "version": "1.5"}]}, S); ok(code(r) == "unknown_release", "unknown rel")
for d in ("d2", "d3", "d4"):
    r = req("POST", f"/deployments/{d}/scans", {"day": 1, "packages": [{"ecosystem": "heron", "package": "libz", "version": "1.0"}]}, S); ok(r[0] == 200, "scan " + d)
r = req("GET", "/exposures?deployment_id=d1", tok=O)
ok(r[0] == 200 and r[1]["exposures"][0]["ecosystem"] == "heron" and r[1]["exposures"][0]["version"] == "1.0.0", f"exp {r}")
ok(req("GET", "/exposures?ecosystem=heron", tok=O)[1]["exposures"].__len__() == 4, "eco filter")
ok(req("GET", "/exposures?ecosystem=plain", tok=O)[1]["exposures"] == [], "eco plain none")
ok(req("GET", "/exposures?ecosystem=pypi", tok=O)[0] == 422, "eco bad")
ok(req("GET", "/exposures?ecosystem=", tok=O)[0] == 200, "eco empty")
# yanks
r = req("POST", "/yanks", {"ecosystem": "heron", "package": "libz", "version": "2.0.0", "day": 1}, F, key="y1")
ok(r[0] == 200 and r[1] == {"yank": {"ecosystem": "heron", "package": "libz", "version": "2.0", "day": 1}}, f"yank {r}")
r2 = req("POST", "/yanks", {"ecosystem": "heron", "package": "libz", "version": "2.0.0", "day": 1}, F, key="y1"); ok(r2[2] == r[2], "yank repeat")
r = req("POST", "/yanks", {"ecosystem": "heron", "package": "libz", "version": "2", "day": 1}, F); ok(code(r) == "already_yanked", f"yanked again {r}")
r = req("POST", "/yanks", {"ecosystem": "heron", "package": "libz", "version": "9.0", "day": 1}, F); ok(code(r) == "unknown_release", "yank unknown")
r = req("POST", "/yanks", {"ecosystem": "heron", "package": "libz", "version": "9.0.x", "day": 1}, F); ok(r[0] == 422, "yank bad version")
r = req("POST", "/yanks", {"ecosystem": "heron", "package": "libz", "version": "1.0", "day": 1}, O); ok(r[0] == 403, "yank ops 403")
r = req("POST", "/yanks", {"package": "libz", "version": "1.0.0", "day": 0}, F); ok(code(r) == "stale_time", f"yank stale {r}")
r = req("POST", "/plans", {"day": 1, "slots": 5}, O)
ok(r[0] == 201 and r[1]["plan"]["upgrades"] == [], f"no target after yank {r}")
r = req("POST", "/releases", {"ecosystem": "heron", "package": "libz", "version": "2.1", "day": 2}, F); ok(r[0] == 201, "2.1")
# freezes
r = req("POST", "/freezes", {"deployment_id": "d4", "from": 2, "until": 2, "day": 2}, T1); ok(r[0] == 404, f"freeze other team {r[0]}")
r = req("POST", "/freezes", {"deployment_id": "dx", "from": 2, "until": 2, "day": 2}, O); ok(r[0] == 404, "freeze unknown")
r = req("POST", "/freezes", {"deployment_id": "dx", "from": 2, "until": 2, "day": 1}, O); ok(code(r) == "stale_time", f"freeze stale before 404 {r}")
r = req("POST", "/freezes", {"deployment_id": "d2", "from": 2, "until": 2, "day": 2}, S); ok(r[0] == 403, "freeze scanner")
r = req("POST", "/freezes", {"deployment_id": "d2", "from": 1, "until": 2, "day": 2}, O); ok(r[0] == 422, "from<day")
r = req("POST", "/freezes", {"deployment_id": "d2", "from": 3, "until": 2, "day": 2}, O); ok(r[0] == 422, "until<from")
r = req("POST", "/freezes", {"deployment_id": "d2", "from": 2, "until": 3, "day": 2, "x": 1}, O); ok(r[0] == 422, "extra field")
r = req("POST", "/freezes", {"deployment_id": "d2", "from": 2, "until": 3, "day": 2}, T1)
ok(r[0] == 201 and r[1] == {"freeze": {"deployment_id": "d2", "from": 2, "until": 3, "day": 2}}, f"freeze {r}")
r = req("POST", "/plans", {"day": 2, "slots": 1}, O)
ups = r[1]["plan"]["upgrades"]
ok(r[0] == 201 and sorted(u["deployment_id"] for u in ups) == ["d1", "d3", "d4"] and all(u["version"] == "2.1" and u["ecosystem"] == "heron" for u in ups), f"shared slot + frozen {r}")
r = req("GET", "/summary", tok=O); ok(r[0] == 200, "summary")
print("OK" if not fails else "FAILED", fails, "of", n)
sys.exit(1 if fails else 0)
