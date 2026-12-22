"""Stage-3 black-box probes: requirements, via, rules 3 and 4 with requirements, as_of reads.

usage: probes_s3.py URL
"""
import itertools
import sys

sys.path[:0] = ["/root/df-ops/oficial10/run/seats/auditor/oracle"]
from orders2 import order  # noqa: E402

src = open("/root/df-ops/oficial10/run/seats/auditor/oracle/probes.py").read().replace("\nmain()\n", "\n")
P = {}
exec(compile(src, "probes", "exec"), P)
call, post, expect, check, RESULTS = (P[k] for k in ("call", "post", "expect", "check", "RESULTS"))

ALL = [0, 1, 2, 3, 4, 5, 6]
R = {"teams": [{"team_id": "t1", "token": "T1"}, {"team_id": "t2", "token": "T2"}],
     "deployments": [{"deployment_id": "d1", "team_id": "t1", "criticality": 3, "windows": ALL},
                     {"deployment_id": "d2", "team_id": "t1", "criticality": 3, "windows": ALL},
                     {"deployment_id": "d3", "team_id": "t2", "criticality": 2, "windows": ALL},
                     {"deployment_id": "d4", "team_id": "t2", "criticality": 3, "windows": ALL}],
     "feed_token": "F", "scanner_token": "S", "ops_token": "O"}

REQ = {}     # (pkg, version) -> [(dep, introduced, fixed)]
VERS = {}    # pkg -> [versions]


def rng(i, f):
    return {"introduced": i, "fixed": f}


def rel(pkg, v, day=0, requires=None, eco="wren", raw=None):
    b = {"ecosystem": eco, "package": pkg, "version": v, "day": day}
    if requires is not None:
        b["requires"] = requires
    if raw is not None:
        b.update(raw)
    r = post("/releases", "F", b)
    if r[0] == 201 and eco == "wren":
        REQ[(pkg, v)] = [(q["package"], q["range"]["introduced"], q["range"]["fixed"]) for q in (requires or [])]
        VERS.setdefault(pkg, []).append(v)
    return r


def o(v):
    return order("wren", v)


def holds(v, i, f):
    return v is not None and (i is None or o(v) >= o(i)) and (f is None or o(v) < o(f))


def broken(running, moved):
    for k, v in running.items():
        for dep, i, f in REQ.get((k, v), []):
            if (k in moved or dep in moved) and not holds(running.get(dep), i, f):
                return True
    return False


def scan(d, day, pk):
    return post(f"/deployments/{d}/scans", "S", {"day": day, "packages": [
        {"ecosystem": "wren", "package": p, "version": v} for p, v in pk.items()]})


def exposures(q=""):
    r = call("GET", "/exposures" + q, token="O")
    return r[1]["exposures"] if r[0] == 200 else r


def cost(ups):
    return len({(u["package"], o(u["version"])) for u in ups})


def main():
    expect("reset", "reset", call("POST", "/_test/reset", R), 204)

    # --- requirements: validation ------------------------------------------------------
    r = rel("libz", "1.0.0")
    check("req-absent", "a release without requires shows requires []", r[0] == 201 and r[1]["release"].get("requires") == [], r)
    rel("libz", "1.1.0")
    rel("libz", "2.0.0")
    r = rel("api", "1.0.0", requires=[{"package": "libz", "range": rng(None, "1.1.0")}])
    check("req-shown", "requires shown as given",
          r[0] == 201 and r[1]["release"].get("requires") == [{"package": "libz", "range": rng(None, "1.1.0")}], r)
    rel("api", "2.0.0", requires=[{"package": "libz", "range": rng("1.1.0", None)}])
    rel("worker", "1.0.0", requires=[{"package": "libz", "range": rng(None, "1.1.0")}])
    rel("worker", "2.0.0", requires=[{"package": "libz", "range": rng("1.1.0", "2.0.0")}])
    expect("req-11", "11 requirements: 422", rel("big", "1.0.0", requires=[
        {"package": f"p{i}", "range": rng(None, None)} for i in range(11)]), 422, "validation_failed")
    expect("req-10", "10 requirements on unreleased packages: 201", rel("big", "1.0.0", requires=[
        {"package": f"p{i}", "range": rng(None, None)} for i in range(10)]), 201)
    expect("req-self", "a requirement on the release's own package: 422",
           rel("selfy", "1.0.0", requires=[{"package": "selfy", "range": rng(None, None)}]), 422, "validation_failed")
    expect("req-twice", "the same package twice: 422", rel("twice", "1.0.0", requires=[
        {"package": "libz", "range": rng(None, None)}, {"package": "libz", "range": rng("1.0.0", None)}]), 422, "validation_failed")
    expect("req-eco", "an ecosystem field in a requirement: 422 (reading S-3.8)", rel("ecof", "1.0.0", requires=[
        {"package": "libz", "ecosystem": "wren", "range": rng(None, None)}]), 422, "validation_failed")
    expect("req-extra", "another field in a requirement: 422", rel("extra", "1.0.0", requires=[
        {"package": "libz", "range": rng(None, None), "why": "x"}]), 422, "validation_failed")
    expect("req-norange", "a requirement without range: 422", rel("norange", "1.0.0", requires=[
        {"package": "libz"}]), 422, "validation_failed")
    expect("req-badver", "a range bound that is no wren version: 422", rel("badver", "1.0.0", requires=[
        {"package": "libz", "range": rng("1.0", None)}]), 422, "validation_failed")
    expect("req-notlist", "requires that is not a list: 422", rel("notlist", "1.0.0", raw={"requires": {"package": "libz"}}),
           422, "validation_failed")
    expect("req-plain", "requires on a plain release: 201", rel("pl", "1.0.0", eco="plain", requires=[
        {"package": "pz", "range": rng("1.0.0", None)}]), 201)
    expect("req-heron", "heron bounds in heron order: 201", rel("hh", "1.0", eco="heron", requires=[
        {"package": "hz", "range": rng("1.0rc1", "2!0")}]), 201)
    expect("req-after-bad", "the refused releases left nothing: selfy 1.0.0 now 201",
           rel("selfy", "1.0.0"), 201)

    # cycle and a lone top
    rel("ca", "1.0.0", requires=[{"package": "cb", "range": rng(None, None)}])
    rel("cb", "1.0.0", requires=[{"package": "ca", "range": rng(None, None)}])

    # --- deployments, day 0 ----------------------------------------------------------------
    scan("d1", 0, {"libz": "1.0.0", "api": "1.0.0", "worker": "1.0.0"})
    scan("d2", 0, {"libz": "1.0.0", "api": "1.0.0"})
    scan("d4", 0, {"ca": "1.0.0", "cb": "1.0.0", "libz": "2.0.0"})

    # day 1: advisories
    post("/advisories", "F", {"advisory_id": "Z1", "ecosystem": "wren", "package": "libz", "day": 1,
                              "severity": 95, "likelihood": 1, "ranges": [rng(None, "1.1.0")]})
    post("/advisories", "F", {"advisory_id": "C1", "ecosystem": "wren", "package": "ca", "day": 1,
                              "severity": 40, "likelihood": 1, "ranges": [rng(None, None)]})
    post("/advisories", "F", {"advisory_id": "Z2", "ecosystem": "wren", "package": "libz", "day": 1,
                              "severity": 10, "likelihood": 1, "ranges": [rng("2.0.0", None)]})
    ex = {(e["deployment_id"], e["advisory_id"]): e for e in exposures()}
    check("via-two", "d1 libz is reached from api and worker",
          ex.get(("d1", "Z1"), {}).get("via") == ["api", "worker"], ex.get(("d1", "Z1")))
    check("via-one", "d2 libz is reached from api", ex.get(("d2", "Z1"), {}).get("via") == ["api"], ex.get(("d2", "Z1")))
    check("via-cycle", "a cycle with no top: via []", ex.get(("d4", "C1"), {}).get("via") == [], ex.get(("d4", "C1")))
    check("via-self", "a top-level package names itself", ex.get(("d4", "Z2"), {}).get("via") == ["libz"], ex.get(("d4", "Z2")))
    check("via-every", "every exposure carries via", all("via" in e for e in ex.values()), list(ex.values())[:2])

    # --- plans with requirements --------------------------------------------------------
    def verify(day, slots):
        r = post("/plans", "O", {"day": day, "slots": slots})
        if not expect(f"plan-{day}", f"plan day {day} slots {slots}: 201", r, 201):
            return None
        ups = r[1]["plan"]["upgrades"]
        check(f"plan-{day}-cost", f"plan day {day} takes at most {slots} slots", cost(ups) <= slots, ups)
        runs = {"d1": {"libz": "1.0.0", "api": "1.0.0", "worker": "1.0.0"}, "d2": {"libz": "1.0.0", "api": "1.0.0"},
                "d4": {"ca": "1.0.0", "cb": "1.0.0", "libz": "2.0.0"}}
        bad = []
        for d in runs:
            mine = [u for u in ups if u["deployment_id"] == d]
            run = dict(runs[d])
            for u in mine:
                run[u["package"]] = u["version"]
            if broken(run, {u["package"] for u in mine}):
                bad.append(d)
        check(f"plan-{day}-rule3", f"plan day {day}: every requirement on or of a moved package holds", not bad, ups)
        if cost(ups) < slots:
            # rule 4: no set of one deployment, allowed with the plan, would close an open exposure
            found = None
            for d, run0 in runs.items():
                mine = [u for u in ups if u["deployment_id"] == d]
                moved = {u["package"] for u in mine}
                free = [p for p in run0 if p not in moved]
                for n in range(1, len(free) + 1):
                    for pk in itertools.combinations(free, n):
                        for vs in itertools.product(*[[v for v in VERS.get(p, []) if o(v) > o(run0[p])] for p in pk]):
                            extra = [{"deployment_id": d, "package": p, "version": v} for p, v in zip(pk, vs)]
                            if cost(ups + extra) > slots:
                                continue
                            run = dict(run0)
                            for u in mine + extra:
                                run[u["package"]] = u["version"]
                            if broken(run, moved | set(pk)):
                                continue
                            if run0.get("libz") and o(run0["libz"]) < o("1.1.0") <= o(run["libz"]) and "libz" in pk:
                                found = extra
                            if run0.get("libz") == "2.0.0" and o(run["libz"]) < o("2.0.0"):
                                pass
            check(f"plan-{day}-rule4", f"plan day {day} uses {cost(ups)} of {slots}: no allowed set closes Z1", found is None,
                  {"plan": ups, "set": found})
        return ups

    ups = verify(2, 2)
    if ups is not None:
        z = {u["deployment_id"]: u for u in ups if u["package"] == "libz"}
        check("plan-2-d2", "slots 2: d2 libz moves past 1.1.0 with its api",
              "d2" in z and any(u["deployment_id"] == "d2" and u["package"] == "api" for u in ups), ups)
        check("plan-2-d1", "slots 2: d1 libz does not move alone", "d1" not in z or
              {u["package"] for u in ups if u["deployment_id"] == "d1"} >= {"api", "worker"}, ups)
        check("plan-2-worker", "no worker moves to 2.0.0 with libz 2.0.0", not any(
            u["deployment_id"] == "d1" and u["package"] == "libz" and u["version"] == "2.0.0" for u in ups), ups)
    ups = verify(3, 3)
    if ups is not None:
        d1 = {u["package"]: u["version"] for u in ups if u["deployment_id"] == "d1"}
        check("plan-3-example", "the example: three slots move d1's api, worker to 2.0.0 and libz to 1.1.0 (or close it otherwise)",
              d1.get("libz") is not None and o(d1["libz"]) >= o("1.1.0"), ups)

    # --- the past ------------------------------------------------------------------------
    post("/deployments/d3/changes", "O", {"day": 3, "criticality": 5})
    scan("d3", 3, {"libz": "1.0.0", "api": "1.0.0"})
    post("/advisories/Z1/exploited", "F", {"day": 4})
    scan("d2", 5, {"libz": "1.1.0", "api": "2.0.0"})
    scan("d1", 6, {"libz": "1.0.0", "api": "1.0.0"})
    expect("stale-refused", "a scan of day 2 after day 6: 409, and it leaves no trace",
           scan("d4", 2, {"ca": "1.0.0"}), 409, "stale_time")
    scan("d4", 9, {"ca": "1.0.0", "cb": "1.0.0", "libz": "2.0.0"})

    def at(day):
        return {(e["deployment_id"], e["advisory_id"]): e for e in exposures(f"?as_of={day}")}

    a0 = exposures("?as_of=0")
    check("past-0", "as_of 0: no exposure (advisories came on day 1)", a0 == [], a0)
    s0 = call("GET", "/summary?as_of=0", token="O")[1]
    check("past-0-sum", "summary as_of 0", s0 == {"day": 0, "open_exposures": 0, "overdue": 0, "exploited_open": 0, "risk": 0}, s0)
    a1 = at(1)
    check("past-1", "as_of 1: d1, d2 Z1; d4 C1, Z2", set(a1) == {("d1", "Z1"), ("d2", "Z1"), ("d4", "C1"), ("d4", "Z2")}, list(a1))
    check("past-1-flags", "as_of 1: Z1 not exploited, not overdue",
          a1.get(("d1", "Z1"), {}).get("exploited") is False and a1.get(("d1", "Z1"), {}).get("overdue") is False, a1.get(("d1", "Z1")))
    a3, a4, a5 = at(3), at(4), at(5)
    check("past-3-d3", "as_of 3: d3 Z1 opened on day 3", a3.get(("d3", "Z1"), {}).get("opened_day") == 3, a3.get(("d3", "Z1")))
    check("past-3-expl", "as_of 3: Z1 not yet exploited", a3.get(("d1", "Z1"), {}).get("exploited") is False, a3.get(("d1", "Z1")))
    check("past-4-expl", "as_of 4: Z1 exploited", a4.get(("d1", "Z1"), {}).get("exploited") is True, a4.get(("d1", "Z1")))
    check("past-4-d2", "as_of 4: d2 Z1 still open at 1.0.0", a4.get(("d2", "Z1"), {}).get("version") == "1.0.0", a4.get(("d2", "Z1")))
    check("past-5-d2", "as_of 5: d2 Z1 closed by the scan of day 5", ("d2", "Z1") not in a5, list(a5))
    check("past-5-via", "as_of 5: d1 via still api and worker", a5.get(("d1", "Z1"), {}).get("via") == ["api", "worker"], a5.get(("d1", "Z1")))
    a6 = at(6)
    check("past-6-via", "as_of 6: d1 via is api only (worker no longer runs)", a6.get(("d1", "Z1"), {}).get("via") == ["api"], a6.get(("d1", "Z1")))
    a8, a9 = at(8), at(9)
    check("past-8-due", "as_of 8: d1 Z1 (fix_by 8) not overdue", a8.get(("d1", "Z1"), {}).get("overdue") is False, a8.get(("d1", "Z1")))
    check("past-9-due", "as_of 9: d1 Z1 overdue", a9.get(("d1", "Z1"), {}).get("overdue") is True, a9.get(("d1", "Z1")))
    now = exposures()
    check("past-now", "as_of the highest day equals no as_of", exposures("?as_of=9") == now, now[:2])
    # risk as_of 4: d1 Z1 3*95*10, d2 Z1 3*95*10, d3 Z1 5*95*10, d4 C1 3*40, d4 Z2 3*10
    s4 = call("GET", "/summary?as_of=4", token="O")[1]
    check("past-4-sum", "summary as_of 4 with weights on day 4",
          s4 == {"day": 4, "open_exposures": 5, "overdue": 0, "exploited_open": 3,
                 "risk": 3 * 95 * 10 * 2 + 5 * 95 * 10 + 3 * 40 + 3 * 10}, s4)
    s9 = call("GET", "/summary?as_of=9", token="O")[1]
    s_ = call("GET", "/summary", token="O")[1]
    check("past-9-sum", "summary as_of 9 equals the summary", s9 == s_, (s9, s_))
    d2 = call("GET", "/deployments/d3?as_of=2", token="O")
    check("past-dep-2", "d3 as_of 2: criticality 2, no packages, last_scan_day null",
          d2[0] == 200 and d2[1]["deployment"]["criticality"] == 2 and d2[1]["deployment"]["packages"] == []
          and d2[1]["deployment"]["last_scan_day"] is None, d2)
    d3 = call("GET", "/deployments/d3?as_of=3", token="O")
    check("past-dep-3", "d3 as_of 3: criticality 5, last scan day 3",
          d3[0] == 200 and d3[1]["deployment"]["criticality"] == 5 and d3[1]["deployment"]["last_scan_day"] == 3, d3)
    d4 = call("GET", "/deployments/d4?as_of=8", token="O")
    check("past-dep-stale", "d4 as_of 8: the refused scan of day 2 left no trace; last scan day 0",
          d4[0] == 200 and d4[1]["deployment"]["last_scan_day"] == 0 and len(d4[1]["deployment"]["packages"]) == 3, d4)
    for bad in ["x", "-1", "10", "1.5", ""]:
        expect(f"asof-bad-{bad or 'empty'}", f"as_of={bad!r}: 422", call("GET", f"/exposures?as_of={bad}", token="O"),
               422, "validation_failed")
    expect("asof-sum-bad", "summary as_of=10: 422", call("GET", "/summary?as_of=10", token="O"), 422, "validation_failed")
    expect("asof-dep-bad", "deployment as_of=x: 422", call("GET", "/deployments/d1?as_of=x", token="O"), 422, "validation_failed")
    expect("asof-dep-404", "unknown deployment with as_of=x: 404 (reading S-3.29)",
           call("GET", "/deployments/zz?as_of=x", token="O"), 404, "not_found")
    t = call("GET", "/exposures?as_of=4", token="T1")
    check("asof-team", "a team reads only its own past", t[0] == 200 and
          {e["deployment_id"] for e in t[1]["exposures"]} <= {"d1", "d2"} and len(t[1]["exposures"]) == 2, t)
    p = call("GET", "/exposures?as_of=4&limit=2", token="O")[1]
    p2 = call("GET", f"/exposures?as_of=4&limit=2&after={p['exposures'][-1]['deployment_id']}/{p['exposures'][-1]['advisory_id']}",
              token="O")[1]
    check("asof-pages", "limit and after apply with as_of", p["has_more"] and len(p["exposures"]) == 2
          and [(e["deployment_id"], e["advisory_id"]) for e in p["exposures"] + p2["exposures"]][:4]
          == sorted(at(4))[:4], (p, p2))
    eco = exposures("?as_of=4&ecosystem=plain")
    check("asof-eco", "ecosystem filter applies with as_of", eco == [], eco)

    print(f"PROBES {sum(RESULTS)} passed of {len(RESULTS)}")


main()
