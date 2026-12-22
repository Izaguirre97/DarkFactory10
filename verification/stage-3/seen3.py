"""Values a closed set of stages 1-3 shows on a served stage-3 revision: one value per line (dfdefine seen 3).

usage: python3 seen3.py URL SET [stage2]   (stage2: the state starts from an imported stage-2 document)
  SET: error_codes | exposure_fields | deployment_fields | advisory_fields | summary_fields | upgrade_fields |
       error_codes_2 | ecosystems | exposure_fields_2 | package_entry_fields | upgrade_fields_2 |
       exposure_row_state | ecosystem_options | exposure_fields_3 | requirement_fields
The state holds every new element of stage 2: packages of all four ecosystems, versions written
differently, a yank, a freeze, shared slots, refusals of every kind; the last two sets are read from the
dashboard in a headless Chrome."""
import os
import sys

os.environ["DF_URL"] = sys.argv[1]
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "stage-3", "tests"))
import kit  # noqa: E402
from kit2 import advisory2, release2, scan2  # noqa: E402
import json  # noqa: E402

SET = sys.argv[2]
seen = set()
answers = []


def keep(a):
    answers.append(a)
    return a


P = kit.post
if len(sys.argv) > 3 and sys.argv[3] == "stage2":
    fx = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "stage-3", "tests", "stage2_export.json")))
    kit.reset()
    assert kit.request("POST", "/_test/import", raw=fx["export_raw"].encode()).status == 204
    for s_ in fx["answers"]:
        keep(kit.request(s_["method"], s_["path"], raw=s_["body_raw"].encode(), token=s_["token"], idem=s_["key"]))
    for path in ("/deployments/d1", "/deployments/d%3A2", "/advisories/H1", "/advisories/W1", "/summary", "/exposures?limit=500",
                 "/exposures?as_of=4", "/summary?as_of=4", "/deployments/d1?as_of=4", "/exposures?as_of=3", "/deployments/d1?as_of=3"):
        keep(kit.get(path))
    keep(P("/releases", {"ecosystem": "heron", "package": "libz", "version": "3.0", "day": 5, "requires": [{"package": "z", "range": {"introduced": None, "fixed": None}}]}, kit.FEED))
    keep(P("/plans", {"day": 5, "slots": 4}, kit.OPS))
    keep(kit.get("/exposures?limit=500&as_of=5"))
    SKIP = True
else:
    SKIP = False
if not SKIP:
    kit.reset(kit.world(teams=["t1", "t2"], deployments=[("d1", "t1", 3, [0, 1, 2, 3, 4, 5, 6]), ("d:2", "t2", 2, [0, 1, 2, 3, 4, 5, 6]),
                                                         ("d3", "t1", 1, [0, 1, 2, 3, 4, 5, 6])]))
    for eco, pkg, vers in (("plain", "libz", ("1.0.0", "1.2.0")), ("wren", "libz", ("1.0.0-rc.1", "1.0.0")),
                           ("heron", "libz", ("1.0", "2.0", "2.1")), ("crane", "app", ("1.0~rc1", "1.0-1"))):
        for v in vers:
            keep(P("/releases", {"ecosystem": eco, "package": pkg, "version": v, "day": 0}, kit.FEED))
    for d in ("d1", "d:2", "d3"):
        keep(P(f"/deployments/{kit.q(d)}/scans", {"day": 0, "packages": [
            {"package": "libz", "version": "1.0.0"}, {"ecosystem": "wren", "package": "libz", "version": "1.0.0-rc.1+b"},
            {"ecosystem": "heron", "package": "libz", "version": "1.0.0"}, {"ecosystem": "crane", "package": "app", "version": "1.00~rc1"}]},
            kit.SCANNER))
    keep(P("/advisories", {"advisory_id": "A1", "package": "libz", "ranges": [{"introduced": None, "fixed": "1.2.0"}],
                           "severity": 95, "likelihood": 5, "day": 1}, kit.FEED))
    for aid, eco, pkg, fixed, sev in (("W1", "wren", "libz", "1.0.0", 50), ("H1", "heron", "libz", "2.0", 75), ("C1", "crane", "app", "1.0-1", 30)):
        keep(P("/advisories", {"advisory_id": aid, "ecosystem": eco, "package": pkg, "ranges": [{"introduced": None, "fixed": fixed}],
                               "severity": sev, "likelihood": 5, "day": 1}, kit.FEED))
    keep(P("/advisories/A1/exploited", {"day": 2}, kit.FEED))
    keep(P("/yanks", {"ecosystem": "heron", "package": "libz", "version": "2.0.0", "day": 2}, kit.FEED))
    keep(P("/freezes", {"deployment_id": "d3", "from": 20, "until": 21, "day": 2}, kit.OPS))
    keep(P("/releases", {"package": "other", "version": "1.0.0", "day": 100}, kit.FEED))   # A1, W1 and H1 overdue now
    keep(P("/plans", {"day": 100, "slots": 3}, kit.OPS))
    # refusals of every kind
    k = kit.key()
    keep(P("/releases", {"package": "libz", "version": "3.0.0", "day": 100}, kit.FEED, idem=k))
    keep(P("/releases", {"package": "libz", "version": "3.0.1", "day": 100}, kit.FEED, idem=k))
    keep(P("/releases", {"ecosystem": "heron", "package": "libz", "version": "2.1.0", "day": 100}, kit.FEED))
    keep(P("/releases", {"package": "libz", "version": "9.0.0", "day": 1}, kit.FEED))
    keep(P("/releases", {"ecosystem": "crane", "package": "libz", "version": "x", "day": 100}, kit.FEED))
    keep(P("/releases", {"package": "libz", "version": "9.0.0", "day": 100}, "nobody"))
    keep(P("/releases", {"package": "libz", "version": "9.0.0", "day": 100}, kit.OPS))
    keep(P("/advisories", {"advisory_id": "A1", "package": "libz", "ranges": [{"introduced": None, "fixed": None}],
                           "severity": 1, "likelihood": 1, "day": 100}, kit.FEED))
    keep(P("/advisories/A1/exploited", {"day": 100}, kit.FEED))
    keep(P("/deployments/d1/scans", {"day": 100, "packages": [{"ecosystem": "wren", "package": "libz", "version": "8.0.0"}]}, kit.SCANNER))
    keep(P("/plans", {"day": 100, "slots": 1}, kit.OPS))
    keep(P("/tokens", {"team_id": "t1", "token": kit.FEED, "day": 100}, kit.OPS))
    keep(P("/yanks", {"ecosystem": "heron", "package": "libz", "version": "2.0", "day": 100}, kit.FEED))
    keep(P("/yanks", {"ecosystem": "heron", "package": "libz", "version": "7.0", "day": 100}, kit.FEED))
    keep(P("/freezes", {"deployment_id": "d:2", "from": 100, "until": 100, "day": 100}, "tok-t1"))
    keep(P("/freezes", {"deployment_id": "d1", "from": 100, "until": 100, "day": 100}, kit.FEED))
    keep(P("/freezes", {"deployment_id": "d1", "from": 99, "until": 100, "day": 100}, kit.OPS))
    # stage 3: requires, via, a requirement set, the past
    T = kit.request
    keep(P("/releases", {"package": "api", "version": "1.0.0", "day": 100, "requires": [{"package": "libz", "range": {"introduced": None, "fixed": "1.2.0"}}]}, kit.FEED))
    keep(P("/releases", {"package": "api", "version": "2.0.0", "day": 100, "requires": [{"package": "libz", "range": {"introduced": "1.2.0", "fixed": None}},
                                                                                         {"package": "ghost", "range": {"introduced": None, "fixed": None}}]}, kit.FEED))
    keep(P("/releases", {"package": "api", "version": "2.1.0", "day": 100, "requires": [{"package": "libz", "range": {"introduced": "1.2.0", "fixed": None}}]}, kit.FEED))
    keep(P("/releases", {"ecosystem": "wren", "package": "top", "version": "1.0.0", "day": 100, "requires": [{"package": "libz", "range": {"introduced": None, "fixed": None}}]}, kit.FEED))
    keep(P("/deployments/d3/scans", {"day": 101, "packages": [{"package": "libz", "version": "1.0.0"}, {"package": "api", "version": "1.0.0"},
                                                             {"ecosystem": "wren", "package": "top", "version": "1.0.0"},
                                                             {"ecosystem": "wren", "package": "libz", "version": "1.0.0-rc.1"}]}, kit.SCANNER))
    keep(P("/deployments/d1/changes", {"day": 101, "criticality": 5}, kit.OPS))
    keep(P("/plans", {"day": 102, "slots": 5}, kit.OPS))
    keep(P("/releases", {"package": "x", "version": "1.0.0", "day": 102, "requires": [{"package": "x", "range": {"introduced": None, "fixed": None}}]}, kit.FEED))
    keep(P("/releases", {"package": "x", "version": "1.0.0", "day": 102, "requires": [{"package": "y", "range": {"introduced": None, "fixed": None}, "ecosystem": "plain"}]}, kit.FEED))
    for d in (0, 1, 2, 100, 101, 102):
        for path in ("/exposures?limit=500&as_of=%d" % d, "/summary?as_of=%d" % d, "/deployments/d3?as_of=%d" % d, "/deployments/d1?as_of=%d" % d):
            keep(kit.get(path))
    keep(kit.get("/exposures?as_of=103"))
    keep(kit.get("/summary?as_of=x"))
    keep(kit.get("/deployments/nope?as_of=1"))
    keep(kit.get("/deployments/nope"))
    keep(kit.get("/summary", "tok-t1"))
    keep(kit.get("/exposures?limit=0"))
    keep(kit.get("/exposures?ecosystem=npm"))
    deps = [keep(kit.get(f"/deployments/{kit.q(d)}")) for d in ("d1", "d:2", "d3")]
    exps = keep(kit.get("/exposures?limit=500"))
    for eco in ("plain", "wren", "heron", "crane"):
        keep(kit.get(f"/exposures?ecosystem={eco}"))
    advs = [keep(kit.get(f"/advisories/{a}")) for a in ("A1", "W1", "H1", "C1")]
    summ = keep(kit.get("/summary"))


def records(name):
    for a in answers:
        if a.json and isinstance(a.json, dict) and name in a.json:
            yield a.json[name]



def report():
    if SET == "requirement_fields":
        for r in records("release"):
            for q_ in r.get("requires", []):
                seen.update(q_)
    elif SET in ("error_codes", "error_codes_2"):
        for a in answers:
            if a.status >= 400:
                seen.add(a.code)
    elif SET in ("exposure_fields", "exposure_fields_2", "exposure_fields_3"):
        for a in answers:
            if a.json and isinstance(a.json, dict) and "exposures" in a.json:
                for e in a.json["exposures"]:
                    seen.update(e)
    elif SET == "deployment_fields":
        for d in records("deployment"):
            seen.update(d)
    elif SET == "advisory_fields":
        for d in records("advisory"):
            seen.update(d)
    elif SET == "summary_fields":
        seen.update(summ.json)
    elif SET in ("upgrade_fields", "upgrade_fields_2"):
        for p in records("plan"):
            for u in p["upgrades"]:
                seen.update(u)
    elif SET == "package_entry_fields":
        for d in records("deployment"):
            for e in d["packages"]:
                seen.update(e)
    elif SET == "ecosystems":
        for name in ("release", "advisory", "yank"):
            for r in records(name):
                seen.add(r["ecosystem"])
        for d in records("deployment"):
            seen.update(e["ecosystem"] for e in d["packages"])
        for p in records("plan"):
            seen.update(u["ecosystem"] for u in p["upgrades"])
        for a in answers:
            if a.json and isinstance(a.json, dict) and "exposures" in a.json:
                seen.update(e["ecosystem"] for e in a.json["exposures"])
    elif SET in ("exposure_row_state", "ecosystem_options"):
        from cdp import Browser, find_chrome  # noqa: E402
        b = Browser(find_chrome())
        try:
            b.open(f"http://{kit.HOST}:{kit.PORT}/dashboard")
            if SET == "ecosystem_options":
                for v in b.eval("""Array.from(document.querySelector('[data-testid="exposures-ecosystem"]').options).map(function(o){return o.value;})"""):
                    seen.add(v if v else "(empty)")
            else:
                b.eval(f"""(function(){{var e=document.querySelector('[data-testid="dashboard-token"]');
                    var set=Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set;set.call(e,{kit.json.dumps(kit.OPS)});
                    e.dispatchEvent(new Event('input',{{bubbles:true}}));document.querySelector('[data-testid="dashboard-open"]').click();return 1;}})()""")
                b.wait("""document.querySelectorAll('[data-testid$="-state"]').length>0""")
                for eco in ("", "plain", "wren", "heron", "crane"):
                    b.eval(f"""(function(){{var e=document.querySelector('[data-testid="exposures-ecosystem"]');
                        var set=Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype,'value').set;set.call(e,'{eco}');
                        e.dispatchEvent(new Event('change',{{bubbles:true}}));return 1;}})()""")
                    import time
                    time.sleep(1.0)
                    for v in b.eval("""Array.from(document.querySelectorAll('[data-testid^="exposure-"][data-testid$="-state"]')).map(function(e){return e.textContent.trim();})"""):
                        seen.add(v)
        finally:
            b.close()
    for v in sorted(seen):
        print(v)


report()
