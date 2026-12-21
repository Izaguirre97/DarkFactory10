"""Black-box probes of the stage-1 HTTP contract, from the auditor's register.

usage: probes.py URL   -> one line per probe: PASS|FAIL id: what (expected / actual); last line a count
"""
import json
import sys
import urllib.request
import urllib.error

URL = sys.argv[1].rstrip("/")
RESULTS = []


def call(method, path, body=None, token=None, key=None, raw=None, headers=None):
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    h = {"Content-Type": "application/json"}
    if token:
        h["Authorization"] = f"Bearer {token}"
    if key:
        h["Idempotency-Key"] = key
    h.update(headers or {})
    req = urllib.request.Request(URL + path, data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            txt = r.read()
            return r.status, (json.loads(txt) if txt else None)
    except urllib.error.HTTPError as e:
        txt = e.read()
        try:
            return e.code, json.loads(txt) if txt else None
        except ValueError:
            return e.code, txt[:200]


def code(resp):
    try:
        return resp[1]["error"]["code"]
    except (TypeError, KeyError):
        return None


def check(pid, what, ok, detail=""):
    RESULTS.append(ok)
    print(f"{'PASS' if ok else 'FAIL'} {pid}: {what}{'' if ok else ' -- ' + str(detail)[:300]}")


def expect(pid, what, resp, status, err=None):
    ok = resp[0] == status and (err is None or code(resp) == err)
    check(pid, what, ok, f"expected {status} {err or ''}, got {resp[0]} {resp[1]}")
    return ok


K = [0]


def key():
    K[0] += 1
    return f"k{K[0]}"


RESET = {"teams": [{"team_id": "t1", "token": "T1"}, {"team_id": "t2", "token": "T2"}],
         "deployments": [{"deployment_id": "d1", "team_id": "t1", "criticality": 3, "windows": [0, 3]},
                         {"deployment_id": "d2", "team_id": "t2", "criticality": 5, "windows": [0, 1, 2, 3, 4, 5, 6]},
                         {"deployment_id": "d3", "team_id": "t1", "criticality": 1, "windows": [1]}],
         "feed_token": "F", "scanner_token": "S", "ops_token": "O"}


def reset(body=None):
    return call("POST", "/_test/reset", body or RESET)


def post(path, token, body, k=None):
    return call("POST", path, body, token, k or key())


def main():
    expect("health", "GET /health 200", call("GET", "/health"), 200)
    expect("reset", "reset 204", reset(), 204)
    bad = json.loads(json.dumps(RESET)); bad["deployments"][0]["criticality"] = 6
    expect("reset-422", "reset criticality 6 is 422", reset(bad), 422, "validation_failed")
    bad = json.loads(json.dumps(RESET)); bad["deployments"][0]["team_id"] = "tx"
    expect("reset-team", "reset unknown team is 422", reset(bad), 422, "validation_failed")
    bad = json.loads(json.dumps(RESET)); bad["deployments"][0]["windows"] = [0, 0]
    expect("reset-win", "reset duplicate window is 422", reset(bad), 422, "validation_failed")
    bad = json.loads(json.dumps(RESET)); bad["extra"] = 1
    expect("reset-field", "reset unknown field is 422", reset(bad), 422, "validation_failed")
    # state unchanged by the invalid resets: d1 still exists
    expect("reset-nochange", "an invalid reset changes nothing", call("GET", "/deployments/d1", token="O"), 200)

    # auth
    expect("auth-none", "no token 401", call("GET", "/summary"), 401, "unauthenticated")
    expect("auth-bad", "unknown token 401", call("GET", "/summary", token="nope"), 401, "unauthenticated")
    expect("auth-403", "team on /summary 403", call("GET", "/summary", token="T1"), 403, "forbidden")
    expect("auth-feed-scan", "feed cannot scan", post("/deployments/d1/scans", "F", {"day": 0, "packages": []}), 403, "forbidden")
    expect("auth-team-other", "team reads other team's deployment: 404", call("GET", "/deployments/d2", token="T1"), 404, "not_found")
    expect("auth-team-own", "team reads own deployment", call("GET", "/deployments/d1", token="T1"), 200)
    expect("adv-ops-only", "team GET advisory 403", call("GET", "/advisories/A1", token="T1"), 403, "forbidden")

    # idempotency key
    expect("key-missing", "missing Idempotency-Key 422",
           call("POST", "/releases", {"package": "libz", "version": "1.0.0", "day": 0}, "F"), 422, "validation_failed")
    expect("key-long", "Idempotency-Key of 201 chars 422",
           call("POST", "/releases", {"package": "libz", "version": "1.0.0", "day": 0}, "F", "x" * 201), 422, "validation_failed")

    # versions
    for v in ["01.0.0", "1.0", "1.0.0.0", "1.0.-1", "1.0.0 ", "1234567890.0.0", "a.b.c", "1..0", ""]:
        expect(f"ver-{v!r}", f"version {v!r} is 422", post("/releases", "F", {"package": "libz", "version": v, "day": 0}), 422, "validation_failed")
    for name in ["Libz", "-lib", "lib_z", "a" * 65]:
        expect(f"pkg-{name[:8]}", f"package {name[:10]!r} is 422", post("/releases", "F", {"package": name, "version": "1.0.0", "day": 0}), 422, "validation_failed")
    expect("rel-int", "a version as a number is 422", post("/releases", "F", {"package": "libz", "version": 1, "day": 0}), 422, "validation_failed")
    expect("rel-bool-day", "day true is 422", post("/releases", "F", {"package": "libz", "version": "1.0.0", "day": True}), 422, "validation_failed")
    expect("rel-neg-day", "day -1 is 422", post("/releases", "F", {"package": "libz", "version": "1.0.0", "day": -1}), 422, "validation_failed")
    expect("rel-malformed", "malformed JSON is 422", call("POST", "/releases", token="F", key=key(), raw=b"{nope"), 422, "validation_failed")
    r = post("/releases", "F", {"package": "libz", "version": "1.0.0", "day": 0})
    expect("rel-201", "release 201", r, 201)
    check("rel-echo", "release echo", r[1] == {"release": {"package": "libz", "version": "1.0.0", "day": 0}}, r[1])
    expect("rel-dup", "duplicate release 409", post("/releases", "F", {"package": "libz", "version": "1.0.0", "day": 0}), 409, "already_released")
    for v in ["1.2.0", "1.10.0", "1.9.0", "2.0.0"]:
        post("/releases", "F", {"package": "libz", "version": v, "day": 1})

    # retries
    body = {"package": "libq", "version": "1.0.0", "day": 1}
    r1 = post("/releases", "F", body, "same")
    r2 = post("/releases", "F", body, "same")
    check("key-repeat", "same key and body: the first answer", r1 == r2 and r1[0] == 201, (r1, r2))
    expect("key-reuse", "same key, another body: 409", post("/releases", "F", {**body, "version": "1.0.1"}, "same"), 409, "idempotency_key_reuse")
    rr = post("/releases", "F", body, "dupkey")  # a refusal (already released) repeated
    rr2 = post("/releases", "F", body, "dupkey")
    check("key-refusal", "a refusal repeats as a refusal", rr == rr2 and rr[0] == 409, (rr, rr2))
    expect("key-other-path", "same key on another path 409",
           post("/advisories", "F", {"advisory_id": "Z9", "package": "libq", "ranges": [{"introduced": None, "fixed": None}], "severity": 1, "likelihood": 1, "day": 1}, "same"),
           409, "idempotency_key_reuse")

    # advisories
    adv = {"advisory_id": "A1", "package": "libz", "ranges": [{"introduced": "1.0.0", "fixed": "1.2.0"}],
           "severity": 75, "likelihood": 120, "day": 2}
    for pid, mut in [("adv-range-empty", {"ranges": []}), ("adv-range-11", {"ranges": [{"introduced": None, "fixed": None}] * 11}),
                     ("adv-sev", {"severity": 101}), ("adv-lik", {"likelihood": 1001}),
                     ("adv-order", {"ranges": [{"introduced": "1.2.0", "fixed": "1.0.0"}]}),
                     ("adv-eq", {"ranges": [{"introduced": "1.2.0", "fixed": "1.2.0"}]}),
                     ("adv-range-field", {"ranges": [{"introduced": None, "fixed": None, "x": 1}]}),
                     ("adv-range-missing", {"ranges": [{"introduced": None}]})]:
        expect(pid, f"advisory {mut} is 422", post("/advisories", "F", {**adv, **mut}), 422, "validation_failed")
    r = post("/advisories", "F", adv)
    expect("adv-201", "advisory 201", r, 201)
    want = {"advisory_id": "A1", "package": "libz", "ranges": [{"introduced": "1.0.0", "fixed": "1.2.0"}],
            "severity": 75, "likelihood": 120, "published_day": 2, "exploited_day": None}
    check("adv-body", "advisory answer", r[1] == {"advisory": want}, r[1])
    expect("adv-dup", "known advisory id 409", post("/advisories", "F", adv), 409, "already_exists")
    post("/advisories", "F", {"advisory_id": "A2", "package": "libz", "ranges": [{"introduced": None, "fixed": "1.10.0"}],
                              "severity": 95, "likelihood": 10, "day": 2})

    # stale time
    expect("stale", "day 1 after day 2: 409 stale_time", post("/releases", "F", {"package": "libz", "version": "3.0.0", "day": 1}), 409, "stale_time")
    expect("stale-after-404", "unknown path id beats stale: 404", post("/deployments/zz/scans", "S", {"day": 0, "packages": []}), 404, "not_found")
    expect("stale-after-422", "bad body beats stale: 422", post("/releases", "F", {"package": "libz", "version": "x", "day": 0}), 422, "validation_failed")

    # scans and exposures
    expect("scan-unknown", "unknown release 409", post("/deployments/d1/scans", "S", {"day": 4, "packages": [{"package": "libz", "version": "9.9.9"}]}), 409, "unknown_release")
    expect("scan-dup", "package twice 422", post("/deployments/d1/scans", "S", {"day": 4, "packages": [{"package": "libz", "version": "1.0.0"}, {"package": "libz", "version": "1.2.0"}]}), 422, "validation_failed")
    r = post("/deployments/d1/scans", "S", {"day": 4, "packages": [{"package": "libz", "version": "1.0.0"}, {"package": "libq", "version": "1.0.0"}]})
    expect("scan-200", "scan 200", r, 200)
    dep = (r[1] or {}).get("deployment", {})
    check("scan-order", "packages in package order, last_scan_day", dep.get("packages") == [{"package": "libq", "version": "1.0.0"}, {"package": "libz", "version": "1.0.0"}] and dep.get("last_scan_day") == 4, dep)
    post("/deployments/d2/scans", "S", {"day": 4, "packages": [{"package": "libz", "version": "1.9.0"}]})
    ex = call("GET", "/exposures", token="O")
    rows = (ex[1] or {}).get("exposures", [])
    got = [(e["deployment_id"], e["advisory_id"], e["opened_day"], e["fix_by"]) for e in rows]
    check("exp-list", "exposures d1/A1 (fix 34), d1/A2 (fix 11), d2/A2", got == [("d1", "A1", 4, 34), ("d1", "A2", 4, 11), ("d2", "A2", 4, 11)], ex[1])
    ex = call("GET", "/exposures", token="T1")
    check("exp-team", "team sees only its own", [e["deployment_id"] for e in (ex[1] or {}).get("exposures", [])] == ["d1", "d1"], ex[1])
    ex = call("GET", "/exposures?limit=1&after=d1/A1", token="O")
    check("exp-page", "after d1/A1 limit 1 is d1/A2 with has_more", [(e["deployment_id"], e["advisory_id"]) for e in (ex[1] or {}).get("exposures", [])] == [("d1", "A2")] and (ex[1] or {}).get("has_more") is True, ex[1])
    expect("exp-limit", "limit 0 is 422", call("GET", "/exposures?limit=0", token="O"), 422, "validation_failed")
    expect("exp-limit501", "limit 501 is 422", call("GET", "/exposures?limit=501", token="O"), 422, "validation_failed")
    expect("exp-after", "after without / is 422", call("GET", "/exposures?after=d1", token="O"), 422, "validation_failed")
    expect("exp-dep-foreign", "a team filtering another team's deployment: 404", call("GET", "/exposures?deployment_id=d2", token="T1"), 404, "not_found")

    # exploited and summary
    r = post("/advisories/A2/exploited", "F", {"day": 5})
    expect("expl-200", "exploited 200", r, 200)
    check("expl-day", "exploited_day 5", ((r[1] or {}).get("advisory") or {}).get("exploited_day") == 5, r[1])
    expect("expl-dup", "already exploited 409", post("/advisories/A2/exploited", "F", {"day": 5}), 409, "already_exploited")
    expect("expl-404", "unknown advisory 404", post("/advisories/NOPE/exploited", "F", {"day": 5}), 404, "not_found")
    s = call("GET", "/summary", token="O")[1]
    # day 5: d1/A1 3*75=225; d1/A2 3*95*10=2850; d2/A2 5*95*10=4750
    check("summary", "summary day 5, 3 open, 0 overdue, 2 exploited, risk 7825",
          s == {"day": 5, "open_exposures": 3, "overdue": 0, "exploited_open": 2, "risk": 7825}, s)

    # changes
    expect("chg-empty", "change with neither field 422", post("/deployments/d1/changes", "O", {"day": 5}), 422, "validation_failed")
    expect("chg-team", "team cannot change 403", post("/deployments/d1/changes", "T1", {"day": 5, "criticality": 4}), 403, "forbidden")
    r = post("/deployments/d1/changes", "O", {"day": 6, "criticality": 4, "windows": [6]})
    expect("chg-200", "change 200", r, 200)

    # plans: day 6 -> d1 (windows [6]), d2 (every day)
    expect("plan-slots", "slots 1001 is 422", post("/plans", "O", {"day": 6, "slots": 1001}), 422, "validation_failed")
    r = post("/plans", "O", {"day": 6, "slots": 10})
    expect("plan-201", "plan 201", r, 201)
    plan = (r[1] or {}).get("plan", {})
    ups = plan.get("upgrades", [])
    pairs = {(u.get("deployment_id"), u.get("package")) for u in ups}
    check("plan-echo", "plan echoes day 6 and slots 10", plan.get("day") == 6 and plan.get("slots") == 10, plan)
    check("plan-rule4", "d1/libz and d2/libz are both upgraded", {("d1", "libz"), ("d2", "libz")} <= pairs, ups)
    okv = all(u.get("version") in ("1.2.0", "1.9.0", "1.10.0", "2.0.0") for u in ups)
    check("plan-rule3", "only released newer versions", okv, ups)
    d1 = [u for u in ups if u.get("deployment_id") == "d1" and u.get("package") == "libz"]
    check("quality-plan-closes", "(quality, not a rule) d1's libz target closes A1 and A2 (1.10.0 or 2.0.0)", d1 and d1[0]["version"] in ("1.10.0", "2.0.0"), ups)
    expect("plan-dup", "second plan for day 6: 409", post("/plans", "O", {"day": 6, "slots": 10}), 409, "already_planned")
    dep = call("GET", "/deployments/d1", token="O")[1]["deployment"]
    check("plan-nochange", "a plan changes nothing that runs", dep["packages"][1]["version"] == "1.0.0" and dep["criticality"] == 4 and sorted(dep["windows"]) == [6], dep)
    r = post("/plans", "O", {"day": 7, "slots": 0})
    check("plan-zero", "slots 0 gives no upgrades", r[0] == 201 and r[1]["plan"]["upgrades"] == [], r)

    # tokens
    expect("tok-both", "role and team_id both 422", post("/tokens", "O", {"role": "feed", "team_id": "t1", "token": "N", "day": 7}), 422, "validation_failed")
    expect("tok-taken", "a held token 409", post("/tokens", "O", {"team_id": "t1", "token": "T2", "day": 7}), 409, "token_taken")
    expect("tok-unknown-team", "unknown team 404", post("/tokens", "O", {"team_id": "tz", "token": "N1", "day": 7}), 404, "not_found")
    r = post("/tokens", "O", {"team_id": "t1", "token": "T1b", "day": 7})
    check("tok-200", "token 200 without the token", r[0] == 200 and "T1b" not in json.dumps(r[1]), r)
    expect("tok-old", "the old token is unknown", call("GET", "/deployments/d1", token="T1"), 401, "unauthenticated")
    expect("tok-new", "the new token acts as t1", call("GET", "/deployments/d1", token="T1b"), 200)
    expect("tok-reuse-old", "a token once held is taken", post("/tokens", "O", {"team_id": "t2", "token": "T1", "day": 7}), 409, "token_taken")
    r = post("/tokens", "O", {"role": "feed", "token": "F2", "day": 7})
    check("tok-feed", "feed gets a new token", r[0] == 200, r)
    rep = post("/releases", "F2", body, "same")
    check("key-scope", "keys follow the caller across a new token", rep == r1, (rep, r1))

    # export / import
    e = call("GET", "/_test/export")
    check("export", "export 200", e[0] == 200, e[0])
    expect("import-foreign", "a foreign document is 422", call("POST", "/_test/import", {"hello": 1}), 422, "validation_failed")
    s_before = call("GET", "/summary", token="O")
    reset()
    imp = call("POST", "/_test/import", e[1])
    check("import", "import 204", imp[0] == 204, imp)
    check("import-same", "summary after import equals before", call("GET", "/summary", token="O") == s_before, s_before)
    rep = post("/releases", "F2", body, "same")
    check("import-keys", "completed responses survive import", rep == r1, (rep, r1))

    print(f"PROBES {sum(RESULTS)} passed of {len(RESULTS)}")


main()
