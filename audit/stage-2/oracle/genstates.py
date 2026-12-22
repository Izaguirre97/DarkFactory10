"""Write the auditor's states file for the stage-2 dashboard walk: realistic fleets made from a
seeded world_2 quarter (the first DAYS days of its feed and scans), plus edge states.

usage: genstates.py OUT [DAYS]
"""
import json
import sys

sys.path[:0] = ["/root/df-ops/oficial10/run/seats/auditor/oracle/stub", "/root/df-ops/oficial10/run/material"]
import world_2  # noqa: E402

OUT = sys.argv[1]
DAYS = int(sys.argv[2]) if len(sys.argv) > 2 else 15


def requests(seed, days, size):
    q = world_2.make_quarter(seed, **size)
    r = q["reset"]
    reqs = [{"method": "POST", "path": "/_test/reset", "body": r}]
    n = [0]

    def post(path, token, body):
        n[0] += 1
        reqs.append({"method": "POST", "path": path, "body": body,
                     "headers": {"Authorization": f"Bearer {token}", "Idempotency-Key": f"s{n[0]}"}})

    running = {d: dict(p) for d, p in q["initial"].items()}

    def scan(d, day):
        pk = []
        for k, v in sorted(running[d].items()):
            eco, name = k.split("/")
            pk.append({"ecosystem": eco, "package": name, "version": v})
        post(f"/deployments/{d}/scans", r["scanner_token"], {"day": day, "packages": pk})

    for day in range(days):
        ev = q["days"][day]
        for x in ev["releases"]:
            post("/releases", r["feed_token"], x)
        for x in ev["advisories"]:
            post("/advisories", r["feed_token"], x)
        for a in ev["exploited"]:
            post(f"/advisories/{a}/exploited", r["feed_token"], {"day": day})
        for y in ev.get("yanks", ()):
            post("/yanks", r["feed_token"], y)
        if day == 0:
            for d in running:
                scan(d, 0)
        else:
            for ch in ev["deploys"]:
                for k, v in ch["packages"].items():
                    if v is None:
                        running[ch["deployment_id"]].pop(k, None)
                    else:
                        running[ch["deployment_id"]][k] = v
                scan(ch["deployment_id"], day)
    return reqs, r["ops_token"], r["teams"][0]["token"]


def opened(token):
    return [{"fill": {"selector": "[data-testid=dashboard-token]", "value": token}},
            {"click": "[data-testid=dashboard-open]"},
            {"wait": "[data-testid=summary-risk]"}]


fleet, ops, team = requests(424242, DAYS, {"deployments": 60, "teams": 6, "packages": 40, "advisories": 160, "days": 90})
big, ops2, _ = requests(737373, 40, {"deployments": 300, "teams": 20, "packages": 100, "advisories": 600, "days": 180})
states = [
    {"name": "fleet", "covers": ["many"], "setup": fleet, "path": "/dashboard", "actions": opened(ops)},
    {"name": "before-open", "covers": ["empty"], "setup": fleet[:1], "path": "/dashboard", "actions": []},
    {"name": "team-token", "covers": ["failure"], "setup": fleet, "path": "/dashboard",
     "actions": [{"fill": {"selector": "[data-testid=dashboard-token]", "value": team}},
                 {"click": "[data-testid=dashboard-open]"}, {"wait": 800}]},
    {"name": "heron-filter", "covers": ["many"], "setup": fleet, "path": "/dashboard",
     "actions": opened(ops) + [{"select": {"selector": "[data-testid=exposures-ecosystem]", "value": "heron"}}, {"wait": 800}]},
    {"name": "slow", "covers": ["waiting"], "setup": fleet, "path": "/dashboard",
     "actions": [{"route": {"pattern": "**/exposures*", "delay": 4000}},
                 {"fill": {"selector": "[data-testid=dashboard-token]", "value": ops}},
                 {"click": "[data-testid=dashboard-open]"}, {"wait": 500}]},
    {"name": "largest", "covers": ["largest", "longest"], "setup": big, "path": "/dashboard", "actions": opened(ops2)},
]
json.dump({"states": states, "closed": [{"selector": "[data-testid$='-state']", "values": ["exploited", "overdue", "open"]}],
           "named": [{"selector": "[data-testid=dashboard-token]"}, {"selector": "[data-testid=dashboard-open]"}]},
          open(OUT, "w"))
print(OUT, len(fleet), "setup requests;", len(big), "for the largest")
