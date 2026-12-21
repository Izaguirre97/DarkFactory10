"""Builder's own edge checks against a running service: edge.py URL [restart-cmd]."""
import json
import subprocess
import sys
import time
import urllib.request

URL = sys.argv[1].rstrip("/")
RESTART = sys.argv[2] if len(sys.argv) > 2 else None
FAILS = []
N = [0]


def req(method, path, body=None, token=None, key=None, raw=None):
    data = raw if raw is not None else (None if body is None else json.dumps(body).encode())
    r = urllib.request.Request(URL + path, data=data, method=method)
    if token:
        r.add_header("Authorization", "Bearer " + token)
    if key is not None:
        r.add_header("Idempotency-Key", key)
    if data is not None:
        r.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(r, timeout=10) as resp:
            txt = resp.read()
            return resp.status, (json.loads(txt) if txt else None)
    except urllib.error.HTTPError as e:
        txt = e.read()
        return e.code, (json.loads(txt) if txt else None)


def k():
    N[0] += 1
    return f"k{N[0]}"


def check(name, got, status, code=None):
    s, b = got
    ok = s == status and (code is None or (isinstance(b, dict) and b.get("error", {}).get("code") == code))
    if not ok:
        FAILS.append(f"{name}: want {status} {code or ''} got {s} {json.dumps(b)[:200]}")
    return b


RESET = {"teams": [{"team_id": "t1", "token": "T1"}, {"team_id": "t2", "token": "T2"}],
         "deployments": [{"deployment_id": "d1", "team_id": "t1", "criticality": 3, "windows": [0, 3]},
                         {"deployment_id": "d2", "team_id": "t2", "criticality": 5, "windows": [0, 1, 2, 3, 4, 5, 6]},
                         {"deployment_id": "d3", "team_id": "t1", "criticality": 1, "windows": [1]}],
         "feed_token": "F", "scanner_token": "S", "ops_token": "O"}

check("health", req("GET", "/health"), 200)
# reset validation
for bad in [{**RESET, "x": 1}, {**RESET, "ops_token": "F"},
            {**RESET, "deployments": [{**RESET["deployments"][0], "criticality": 6}]},
            {**RESET, "deployments": [{**RESET["deployments"][0], "windows": []}]},
            {**RESET, "deployments": [{**RESET["deployments"][0], "windows": [1, 1]}]},
            {**RESET, "deployments": [{**RESET["deployments"][0], "windows": [7]}]},
            {**RESET, "deployments": [{**RESET["deployments"][0], "team_id": "t9"}]},
            {**RESET, "deployments": [{**RESET["deployments"][0], "criticality": True}]},
            {**RESET, "teams": [{"team_id": "t1", "token": ""}]}]:
    check("reset bad", req("POST", "/_test/reset", bad), 422, "validation_failed")
check("reset bad json", req("POST", "/_test/reset", raw=b"{nope"), 422, "validation_failed")
check("reset", req("POST", "/_test/reset", RESET), 204)

# auth
check("no token", req("GET", "/summary"), 401, "unauthenticated")
check("bad token", req("GET", "/summary", token="zz"), 401, "unauthenticated")
check("feed summary", req("GET", "/summary", token="F"), 403, "forbidden")
check("team summary", req("GET", "/summary", token="T1"), 403, "forbidden")
check("scanner release", req("POST", "/releases", {"package": "libz", "version": "1.0.0", "day": 0}, "S", k()), 403, "forbidden")
check("forbidden before 404", req("POST", "/deployments/nope/scans", {"day": 0, "packages": []}, "F", k()), 403, "forbidden")
check("404 before body", req("POST", "/deployments/nope/scans", {"bad": 1}, "S", k()), 404, "not_found")
check("422 before key", req("POST", "/releases", {"package": "libz"}, "F"), 422, "validation_failed")
check("missing key", req("POST", "/releases", {"package": "libz", "version": "1.0.0", "day": 0}, "F"), 422, "validation_failed")
check("long key", req("POST", "/releases", {"package": "libz", "version": "1.0.0", "day": 0}, "F", "x" * 201), 422, "validation_failed")
check("200 key", req("POST", "/releases", {"package": "libz", "version": "1.0.0", "day": 0}, "F", "x" * 200), 201)

# versions
for v in ["01.0.0", "1.0", "1.0.0.0", "1.0.0 ", "1234567890.0.0", "-1.0.0", "a.b.c", "1.0.0-rc1", 100]:
    check(f"version {v}", req("POST", "/releases", {"package": "libz", "version": v, "day": 0}, "F", k()), 422, "validation_failed")
check("9 digits", req("POST", "/releases", {"package": "libz", "version": "123456789.0.0", "day": 0}, "F", k()), 201)
for p in ["Libz", "-a", "a" * 65, "a_b", ""]:
    check(f"name {p}", req("POST", "/releases", {"package": p, "version": "1.0.0", "day": 0}, "F", k()), 422, "validation_failed")
check("name 64", req("POST", "/releases", {"package": "a" * 64, "version": "1.0.0", "day": 0}, "F", k()), 201)
for v in ["1.2.0", "1.9.0", "1.10.0", "2.0.0"]:
    check("rel", req("POST", "/releases", {"package": "libz", "version": v, "day": 0}, "F", k()), 201)
check("dup rel", req("POST", "/releases", {"package": "libz", "version": "1.2.0", "day": 0}, "F", k()), 409, "already_released")
check("day float", req("POST", "/releases", {"package": "libz", "version": "3.0.0", "day": 1.0}, "F", k()), 422)
check("day neg", req("POST", "/releases", {"package": "libz", "version": "3.0.0", "day": -1}, "F", k()), 422)
check("day bool", req("POST", "/releases", {"package": "libz", "version": "3.0.0", "day": True}, "F", k()), 422)
check("extra field", req("POST", "/releases", {"package": "libz", "version": "3.0.0", "day": 0, "x": 1}, "F", k()), 422)

# advisories
adv = {"advisory_id": "A1", "package": "libz", "ranges": [{"introduced": "1.0.0", "fixed": "1.10.0"}],
       "severity": 75, "likelihood": 120, "day": 1}
check("adv bad range", req("POST", "/advisories", {**adv, "ranges": [{"introduced": "1.2.0", "fixed": "1.2.0"}]}, "F", k()), 422)
check("adv no ranges", req("POST", "/advisories", {**adv, "ranges": []}, "F", k()), 422)
check("adv 11 ranges", req("POST", "/advisories", {**adv, "ranges": [{"introduced": None, "fixed": None}] * 11}, "F", k()), 422)
check("adv range extra", req("POST", "/advisories", {**adv, "ranges": [{"introduced": None, "fixed": None, "x": 1}]}, "F", k()), 422)
check("adv range missing", req("POST", "/advisories", {**adv, "ranges": [{"introduced": None}]}, "F", k()), 422)
check("adv sev", req("POST", "/advisories", {**adv, "severity": 101}, "F", k()), 422)
check("adv lik", req("POST", "/advisories", {**adv, "likelihood": 1001}, "F", k()), 422)
check("adv id", req("POST", "/advisories", {**adv, "advisory_id": "a/b"}, "F", k()), 422)
check("adv id 65", req("POST", "/advisories", {**adv, "advisory_id": "a" * 65}, "F", k()), 422)

# scan before advisory
check("scan unknown release", req("POST", "/deployments/d1/scans", {"day": 1, "packages": [{"package": "libz", "version": "1.1.0"}]}, "S", k()), 409, "unknown_release")
check("scan dup", req("POST", "/deployments/d1/scans", {"day": 1, "packages": [{"package": "libz", "version": "1.0.0"}, {"package": "libz", "version": "1.2.0"}]}, "S", k()), 422)
b = check("scan d1", req("POST", "/deployments/d1/scans", {"day": 1, "packages": [{"package": "libz", "version": "1.0.0"}, {"package": "a" * 64, "version": "1.0.0"}]}, "S", k()), 200)
if b and [p["package"] for p in b["deployment"]["packages"]] != sorted(["libz", "a" * 64]):
    FAILS.append(f"package order {b}")
check("scan d2", req("POST", "/deployments/d2/scans", {"day": 1, "packages": [{"package": "libz", "version": "1.9.0"}]}, "S", k()), 200)
check("scan d3", req("POST", "/deployments/d3/scans", {"day": 1, "packages": [{"package": "libz", "version": "1.10.0"}]}, "S", k()), 200)
b = check("adv", req("POST", "/advisories", adv, "F", "advkey"), 201)
if b and b["advisory"] != {"advisory_id": "A1", "package": "libz", "ranges": adv["ranges"], "severity": 75,
                           "likelihood": 120, "published_day": 1, "exploited_day": None}:
    FAILS.append(f"advisory record {b}")
check("adv repeat", req("POST", "/advisories", adv, "F", "advkey"), 201)
check("adv reuse", req("POST", "/advisories", {**adv, "severity": 76}, "F", "advkey"), 409, "idempotency_key_reuse")
check("adv reuse path", req("POST", "/releases", {"package": "libz", "version": "9.0.0", "day": 1}, "F", "advkey"), 409, "idempotency_key_reuse")
check("adv exists", req("POST", "/advisories", adv, "F", k()), 409, "already_exists")
check("adv nopkg", req("POST", "/advisories", {**adv, "advisory_id": "A2", "package": "nopkg", "ranges": [{"introduced": None, "fixed": None}]}, "F", k()), 201)
b = check("exp ops", req("GET", "/exposures", token="O"), 200)
if b:
    got = [(e["deployment_id"], e["advisory_id"], e["version"], e["opened_day"], e["fix_by"]) for e in b["exposures"]]
    want = [("d1", "A1", "1.0.0", 1, 31), ("d2", "A1", "1.9.0", 1, 31)]
    if got != want or b["has_more"]:
        FAILS.append(f"exposures {got} {b['has_more']}")
b = check("exp t1", req("GET", "/exposures", token="T1"), 200)
if b and [e["deployment_id"] for e in b["exposures"]] != ["d1"]:
    FAILS.append(f"team exposures {b}")
check("exp other team dep", req("GET", "/exposures?deployment_id=d2", token="T1"), 404, "not_found")
check("exp unknown dep", req("GET", "/exposures?deployment_id=zz", token="O"), 404, "not_found")
check("exp limit 0", req("GET", "/exposures?limit=0", token="O"), 422)
check("exp limit 501", req("GET", "/exposures?limit=501", token="O"), 422)
check("exp limit x", req("GET", "/exposures?limit=x", token="O"), 422)
check("exp after bad", req("GET", "/exposures?after=d1", token="O"), 422)
check("exp after bad2", req("GET", "/exposures?after=d1/A1/x", token="O"), 422)
b = check("exp page", req("GET", "/exposures?limit=1", token="O"), 200)
if b and (len(b["exposures"]) != 1 or not b["has_more"]):
    FAILS.append(f"page1 {b}")
b = check("exp page2", req("GET", "/exposures?limit=1&after=d1/A1", token="O"), 200)
if b and ([e["deployment_id"] for e in b["exposures"]] != ["d2"] or b["has_more"]):
    FAILS.append(f"page2 {b}")
b = check("exp after missing", req("GET", "/exposures?after=d1/ZZZ", token="O"), 200)
if b and [e["deployment_id"] for e in b["exposures"]] != ["d2"]:
    FAILS.append(f"after missing {b}")
check("dep other team", req("GET", "/deployments/d2", token="T1"), 404, "not_found")
check("dep feed", req("GET", "/deployments/d1", token="F"), 403, "forbidden")
b = check("dep own", req("GET", "/deployments/d1", token="T1"), 200)
check("adv get team", req("GET", "/advisories/A1", token="T1"), 403)
check("adv get unknown", req("GET", "/advisories/ZZ", token="O"), 404)

# version moves inside range: same exposure
check("scan d2 move", req("POST", "/deployments/d2/scans", {"day": 2, "packages": [{"package": "libz", "version": "1.2.0"}]}, "S", k()), 200)
b = req("GET", "/exposures?deployment_id=d2", token="O")[1]
if [(e["version"], e["opened_day"]) for e in b["exposures"]] != [("1.2.0", 1)]:
    FAILS.append(f"move inside {b}")

# stale and stored refusals
check("day 5", req("POST", "/releases", {"package": "libz", "version": "1.11.0", "day": 5}, "F", "r5"), 201)
check("stale", req("POST", "/releases", {"package": "libz", "version": "1.12.0", "day": 4}, "F", "st1"), 409, "stale_time")
check("stale repeat", req("POST", "/releases", {"package": "libz", "version": "1.12.0", "day": 4}, "F", "st1"), 409, "stale_time")
check("repeat before stale", req("POST", "/releases", {"package": "libz", "version": "1.0.0", "day": 0}, "F", "x" * 200), 201)
check("dup stored", req("POST", "/releases", {"package": "libz", "version": "1.11.0", "day": 5}, "F", "dupk"), 409, "already_released")

# changes
check("change none", req("POST", "/deployments/d1/changes", {"day": 5}, "O", k()), 422)
check("change bad", req("POST", "/deployments/d1/changes", {"day": 5, "criticality": 0}, "O", k()), 422)
b = check("change", req("POST", "/deployments/d1/changes", {"day": 5, "criticality": 5, "windows": [5, 1]}, "O", k()), 200)

# exploited
check("exploit", req("POST", "/advisories/A1/exploited", {"day": 6}, "F", k()), 200)
check("exploit again", req("POST", "/advisories/A1/exploited", {"day": 6}, "F", k()), 409, "already_exploited")
check("exploit unknown", req("POST", "/advisories/ZZ/exploited", {"day": 6}, "F", k()), 404)
b = check("summary", req("GET", "/summary", token="O"), 200)
# d1 crit 5 * 75 * 10, d2 crit 5 * 75 * 10
if b != {"day": 6, "open_exposures": 2, "overdue": 0, "exploited_open": 2, "risk": 7500}:
    FAILS.append(f"summary {b}")

# tokens
check("token both", req("POST", "/tokens", {"team_id": "t1", "role": "feed", "token": "N", "day": 6}, "O", k()), 422)
check("token neither", req("POST", "/tokens", {"token": "N", "day": 6}, "O", k()), 422)
check("token role ops", req("POST", "/tokens", {"role": "ops", "token": "N", "day": 6}, "O", k()), 422)
check("token unknown team", req("POST", "/tokens", {"team_id": "t9", "token": "N", "day": 6}, "O", k()), 404)
check("token taken", req("POST", "/tokens", {"team_id": "t1", "token": "T2", "day": 6}, "O", k()), 409, "token_taken")
check("token taken ops", req("POST", "/tokens", {"team_id": "t1", "token": "O", "day": 6}, "O", k()), 409, "token_taken")
b = check("token team", req("POST", "/tokens", {"team_id": "t1", "token": "T1b", "day": 6}, "O", k()), 200)
if b != {"token": {"team_id": "t1", "day": 6}}:
    FAILS.append(f"token answer {b}")
check("old team token", req("GET", "/deployments/d1", token="T1"), 401)
check("new team token", req("GET", "/deployments/d1", token="T1b"), 200)
check("token taken old", req("POST", "/tokens", {"team_id": "t2", "token": "T1", "day": 6}, "O", k()), 409, "token_taken")
check("feed key before rotate", req("POST", "/releases", {"package": "libz", "version": "1.13.0", "day": 6}, "F", "fk"), 201)
check("token feed", req("POST", "/tokens", {"role": "feed", "token": "F2", "day": 6}, "O", k()), 200)
check("feed key kept", req("POST", "/releases", {"package": "libz", "version": "1.13.0", "day": 6}, "F2", "fk"), 201)
check("old feed", req("POST", "/releases", {"package": "libz", "version": "1.14.0", "day": 6}, "F", k()), 401)

# plans: day 7 (7 % 7 = 0): d2 window (all days); d1 windows now [5,1] -> not
check("plan slots", req("POST", "/plans", {"day": 7, "slots": 1001}, "O", k()), 422)
b = check("plan", req("POST", "/plans", {"day": 7, "slots": 5}, "O", "p7"), 201)
if b:
    ups = b["plan"]["upgrades"]
    if [u["deployment_id"] for u in ups] != ["d2"]:
        FAILS.append(f"plan {b}")
check("plan again", req("POST", "/plans", {"day": 7, "slots": 5}, "O", k()), 409, "already_planned")
check("plan repeat", req("POST", "/plans", {"day": 7, "slots": 5}, "O", "p7"), 201)
b = check("plan 0", req("POST", "/plans", {"day": 8, "slots": 0}, "O", k()), 201)

# export / import
exp_s, doc = req("GET", "/_test/export")
check("export", (exp_s, doc), 200)
summ = req("GET", "/summary", token="O")[1]
tampered = json.loads(json.dumps(doc))
tampered["entries"] = tampered["entries"][:-1]
check("import tampered", req("POST", "/_test/import", tampered), 422)
check("import junk", req("POST", "/_test/import", {"a": 1}), 422)
check("summary after bad import", (200, req("GET", "/summary", token="O")[1]), 200)
if req("GET", "/summary", token="O")[1] != summ:
    FAILS.append("bad import changed state")
check("reset2", req("POST", "/_test/reset", RESET), 204)
check("import", req("POST", "/_test/import", doc), 204)
if req("GET", "/summary", token="O")[1] != summ:
    FAILS.append("import differs")
check("import keeps keys", req("POST", "/plans", {"day": 7, "slots": 5}, "O", "p7"), 201)
check("import keeps tokens", req("GET", "/deployments/d1", token="T1b"), 200)

# A1-1 reading: a keyed 422 for the body is a first response
check("k422 first", req("POST", "/releases", {"package": "libz", "version": "bad", "day": 8}, "F2", "K422"), 422, "validation_failed")
check("k422 same body", req("POST", "/releases", {"package": "libz", "version": "bad", "day": 8}, "F2", "K422"), 422, "validation_failed")
check("k422 valid body", req("POST", "/releases", {"package": "libz", "version": "7.0.0", "day": 8}, "F2", "K422"), 409, "idempotency_key_reuse")
check("k422 other path", req("POST", "/advisories/A1/exploited", {"day": 8}, "F2", "K422"), 409, "idempotency_key_reuse")
check("k422 raw", req("POST", "/releases", raw=b"{nope", token="F2", key="KRAW"), 422)
check("k422 raw valid", req("POST", "/releases", {"package": "libz", "version": "7.0.1", "day": 8}, "F2", "KRAW"), 409, "idempotency_key_reuse")
check("no key not stored", req("POST", "/releases", {"package": "libz", "version": "bad", "day": 8}, "F2"), 422)
check("401 not stored", req("POST", "/releases", {"package": "libz", "version": "7.0.2", "day": 8}, "nobody", "K401"), 401)
check("401 key free", req("POST", "/releases", {"package": "libz", "version": "7.0.2", "day": 8}, "F2", "K401"), 201)
summ = req("GET", "/summary", token="O")[1]
exp_s, doc = req("GET", "/_test/export")
check("reset3", req("POST", "/_test/reset", RESET), 204)
check("import2", req("POST", "/_test/import", doc), 204)
check("import keeps 422", req("POST", "/releases", {"package": "libz", "version": "7.0.0", "day": 8}, "F2", "K422"), 409, "idempotency_key_reuse")

if RESTART:
    subprocess.run(RESTART, shell=True, check=True)
    for _ in range(100):
        try:
            if req("GET", "/health")[0] == 200:
                break
        except Exception:  # pylint: disable=broad-exception-caught
            time.sleep(0.1)
    if req("GET", "/summary", token="O")[1] != summ:
        FAILS.append("restart differs")
    check("restart keys", req("POST", "/plans", {"day": 7, "slots": 5}, "O", "p7"), 201)
    check("restart 422 kept", req("POST", "/releases", {"package": "libz", "version": "bad", "day": 8}, "F2", "K422"), 422)
    check("restart 422 reuse", req("POST", "/releases", {"package": "libz", "version": "7.0.0", "day": 8}, "F2", "K422"), 409, "idempotency_key_reuse")
    check("restart raw reuse", req("POST", "/releases", {"package": "libz", "version": "7.0.1", "day": 8}, "F2", "KRAW"), 409, "idempotency_key_reuse")
    check("restart stale stored", req("POST", "/releases", {"package": "libz", "version": "1.12.0", "day": 4}, "F2", "st1"), 409, "stale_time")
    check("restart tokens", req("GET", "/deployments/d1", token="T1"), 401)
    check("restart stale", req("POST", "/releases", {"package": "libz", "version": "1.15.0", "day": 7}, "F2", k()), 409, "stale_time")

print("FAILS", len(FAILS))
for f in FAILS:
    print(" ", f)
