"""Second set of probes: lifecycle, refusals under a key, kill and restart.

usage: probes2.py URL PHASE   (PHASE: before | after, run 'after' once the container was killed and started)
"""
import json
import sys

sys.argv = [sys.argv[0], sys.argv[1]] + sys.argv[2:]
PHASE = sys.argv[2] if len(sys.argv) > 2 else "before"
sys.path.insert(0, "/root/df-ops/oficial10/run/seats/auditor/oracle")
import importlib.util  # noqa: E402

spec = importlib.util.spec_from_file_location("p", "/root/df-ops/oficial10/run/seats/auditor/oracle/probes.py")
src = open(spec.origin).read().replace("\nmain()\n", "\n")
P = {}
exec(compile(src, "probes", "exec"), P)
call, post, expect, check, reset, RESET = (P[k] for k in ("call", "post", "expect", "check", "reset", "RESET"))
STATE = "/root/df-ops/oficial10/run/seats/auditor/oracle/probes2.state.json"


def rows(token="O", **q):
    qs = "&".join(f"{k}={v}" for k, v in q.items())
    r = call("GET", "/exposures" + ("?" + qs if qs else ""), token=token)
    return r[1]["exposures"] if r[0] == 200 else r


def before():
    reset()
    for v in ["1.0.0", "1.1.0", "1.2.0", "2.0.0"]:
        post("/releases", "F", {"package": "liba", "version": v, "day": 0})
    post("/deployments/d1/scans", "S", {"day": 1, "packages": [{"package": "liba", "version": "1.0.0"}]})
    post("/advisories", "F", {"advisory_id": "B1", "package": "liba", "ranges": [{"introduced": None, "fixed": "1.2.0"}],
                              "severity": 95, "likelihood": 5, "day": 2})
    e = rows()
    check("pub-opens", "publication opens d1/B1 on day 2, fix_by 9", [(x["deployment_id"], x["advisory_id"], x["opened_day"], x["fix_by"]) for x in e] == [("d1", "B1", 2, 9)], e)
    post("/deployments/d1/scans", "S", {"day": 3, "packages": [{"package": "liba", "version": "1.1.0"}]})
    e = rows()
    check("scan-in-range", "a scan to 1.1.0 (still inside) keeps opened_day 2 and shows version 1.1.0",
          [(x["opened_day"], x["version"]) for x in e] == [(2, "1.1.0")], e)
    post("/deployments/d1/changes", "O", {"day": 4, "criticality": 5})
    e = rows()
    check("change-fixby", "a change keeps fix_by 9", [x["fix_by"] for x in e] == [9], e)
    post("/deployments/d1/scans", "S", {"day": 5, "packages": [{"package": "liba", "version": "1.2.0"}]})
    check("close", "a scan to 1.2.0 closes it", rows() == [], rows())
    post("/deployments/d1/scans", "S", {"day": 6, "packages": [{"package": "liba", "version": "1.0.0"}]})
    e = rows()
    check("reopen", "a downgrade opens a new exposure on day 6, fix_by 13", [(x["opened_day"], x["fix_by"]) for x in e] == [(6, 13)], e)
    # overdue and summary at day 20
    post("/releases", "F", {"package": "libb", "version": "1.0.0", "day": 20})
    e = rows()
    check("overdue", "overdue at day 20", [x["overdue"] for x in e] == [True], e)
    s = call("GET", "/summary", token="O")[1]
    check("summary-overdue", "risk 5*95*5 = 2375 at day 20", s == {"day": 20, "open_exposures": 1, "overdue": 1, "exploited_open": 0, "risk": 2375}, s)
    # refusal under a key, then the same key with a valid body
    r1 = post("/releases", "F", {"package": "libc", "version": "bad", "day": 20}, "K422")
    r2 = post("/releases", "F", {"package": "libc", "version": "1.0.0", "day": 20}, "K422")
    check("key-after-422", "(reading A1-1) same key after a 422 with another body: 409 idempotency_key_reuse", r2[0] == 409, (r1, r2))
    r3 = post("/releases", "F", {"package": "libc", "version": "1.0.0", "day": 20}, "K409s")
    check("key-201", "release 201", r3[0] == 201, r3)
    # stale refusal stored, then retried
    s1 = post("/releases", "F", {"package": "libc", "version": "1.0.1", "day": 19}, "KST")
    post("/releases", "F", {"package": "libc", "version": "1.0.2", "day": 21})
    s2 = post("/releases", "F", {"package": "libc", "version": "1.0.1", "day": 19}, "KST")
    check("stale-replay", "a stale refusal repeats as itself", s1 == s2 and s1[0] == 409, (s1, s2))
    # repeat of an early request after the day moved on
    plan = post("/plans", "O", {"day": 21, "slots": 3}, "KPLAN")
    post("/releases", "F", {"package": "libc", "version": "1.0.3", "day": 22})
    again = post("/plans", "O", {"day": 21, "slots": 3}, "KPLAN")
    check("plan-replay", "a plan repeated with its key after day 22 returns the first answer", again == plan and plan[0] == 201, (plan, again))
    json.dump({"plan": plan, "r3": r3, "summary": call("GET", "/summary", token="O"),
               "exposures": rows(), "dep": call("GET", "/deployments/d1", token="O")}, open(STATE, "w"))


def after():
    st = json.load(open(STATE))
    check("restart-summary", "summary survives a kill", call("GET", "/summary", token="O") == [st["summary"][0], st["summary"][1]] or call("GET", "/summary", token="O") == tuple(st["summary"]), (call("GET", "/summary", token="O"), st["summary"]))
    check("restart-exposures", "exposures survive a kill", rows() == st["exposures"], rows())
    check("restart-dep", "deployment survives a kill", list(call("GET", "/deployments/d1", token="O")) == st["dep"], call("GET", "/deployments/d1", token="O"))
    again = post("/plans", "O", {"day": 21, "slots": 3}, "KPLAN")
    check("restart-key", "a key survives a kill", list(again) == st["plan"], (again, st["plan"]))
    again = post("/releases", "F", {"package": "libc", "version": "1.0.0", "day": 20}, "K409s")
    check("restart-key2", "a release key survives a kill", list(again) == st["r3"], again)
    expect("restart-stale", "the highest day survives: day 21 is stale", post("/releases", "F", {"package": "libd", "version": "1.0.0", "day": 21}, "after-stale"), 409, "stale_time")


before() if PHASE == "before" else after()
print(f"PROBES {sum(P['RESULTS'])} passed of {len(P['RESULTS'])}")
