"""Values a closed set of stage 1 shows on a served revision: one value per line (dfdefine seen).

usage: python3 seen.py URL SET    SET: error_codes | exposure_fields | deployment_fields | advisory_fields |
                                       summary_fields | upgrade_fields
Builds a state with every kind of answer (refusals of every kind, exposures exploited and overdue, plans)."""
import os
import sys

os.environ["DF_URL"] = sys.argv[1]
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "stage-1", "tests"))
import kit  # noqa: E402

SET = sys.argv[2]
seen = set()
answers = []


def keep(a):
    answers.append(a)
    return a


P = kit.post
kit.reset()
keep(P("/releases", {"package": "libz", "version": "1.0.0", "day": 0}, kit.FEED))
keep(P("/releases", {"package": "libz", "version": "1.2.0", "day": 0}, kit.FEED))
keep(P("/deployments/d1/scans", {"day": 0, "packages": [{"package": "libz", "version": "1.0.0"}]}, kit.SCANNER))
keep(P("/advisories", {"advisory_id": "A1", "package": "libz", "ranges": [{"introduced": None, "fixed": "1.2.0"}],
                       "severity": 95, "likelihood": 5, "day": 1}, kit.FEED))
keep(P("/advisories/A1/exploited", {"day": 2}, kit.FEED))
keep(P("/releases", {"package": "other", "version": "1.0.0", "day": 20}, kit.FEED))   # A1 overdue now
keep(P("/plans", {"day": 20, "slots": 3}, kit.OPS))
# refusals of every kind
k = kit.key()
keep(P("/releases", {"package": "libz", "version": "3.0.0", "day": 20}, kit.FEED, idem=k))
keep(P("/releases", {"package": "libz", "version": "3.0.1", "day": 20}, kit.FEED, idem=k))        # key reuse
keep(P("/releases", {"package": "libz", "version": "1.0.0", "day": 20}, kit.FEED))                # already_released
keep(P("/releases", {"package": "libz", "version": "9.0.0", "day": 1}, kit.FEED))                 # stale
keep(P("/releases", {"package": "libz", "version": "x", "day": 20}, kit.FEED))                    # 422
keep(P("/releases", {"package": "libz", "version": "9.0.0", "day": 20}, "nobody"))                # 401
keep(P("/releases", {"package": "libz", "version": "9.0.0", "day": 20}, kit.OPS))                 # 403
keep(P("/advisories", {"advisory_id": "A1", "package": "libz", "ranges": [{"introduced": None, "fixed": None}],
                       "severity": 1, "likelihood": 1, "day": 20}, kit.FEED))                     # already_exists
keep(P("/advisories/A1/exploited", {"day": 20}, kit.FEED))                                        # already_exploited
keep(P("/deployments/d1/scans", {"day": 20, "packages": [{"package": "libz", "version": "8.0.0"}]}, kit.SCANNER))
keep(P("/plans", {"day": 20, "slots": 1}, kit.OPS))                                               # already_planned
keep(P("/tokens", {"team_id": "t1", "token": kit.FEED, "day": 20}, kit.OPS))                      # token_taken
keep(kit.get("/deployments/nope"))                                                                # 404
keep(kit.get("/summary", "tok-t1"))
keep(kit.get("/exposures?limit=0"))
dep = keep(kit.get("/deployments/d1"))
exps = keep(kit.get("/exposures"))
adv = keep(kit.get("/advisories/A1"))
summ = keep(kit.get("/summary"))
if SET == "error_codes":
    for a in answers:
        if a.status >= 400:
            seen.add(a.code)
elif SET == "exposure_fields":
    for e in exps.json["exposures"]:
        seen.update(e)
elif SET == "deployment_fields":
    seen.update(dep.json["deployment"])
    for a in answers:
        if a.json and "deployment" in a.json:
            seen.update(a.json["deployment"])
elif SET == "advisory_fields":
    seen.update(adv.json["advisory"])
    for a in answers:
        if a.json and "advisory" in a.json:
            seen.update(a.json["advisory"])
elif SET == "summary_fields":
    seen.update(summ.json)
elif SET == "upgrade_fields":
    for a in answers:
        if a.json and "plan" in a.json:
            for u in a.json["plan"]["upgrades"]:
                seen.update(u)
for v in sorted(seen):
    print(v)
