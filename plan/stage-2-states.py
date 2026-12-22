"""Writes stage-2/states.json, the interface tool's states file (builder's generator)."""
import json
import os

OPS, FEED, SCAN, TEAM = "tok-ops", "tok-feed", "tok-scan", "tok-team-a"
K = [0]


def post(path, body, tok):
    K[0] += 1
    return {"method": "POST", "path": path, "body": body,
            "headers": {"Authorization": "Bearer " + tok, "Idempotency-Key": f"s{K[0]}"}}


def reset(deps):
    return {"method": "POST", "path": "/_test/reset", "body": {
        "teams": [{"team_id": "team-a", "token": TEAM}],
        "deployments": [{"deployment_id": d, "team_id": "team-a", "criticality": c,
                         "windows": [1, 3, 5]} for d, c in deps],
        "feed_token": FEED, "scanner_token": SCAN, "ops_token": OPS}}


ECOS = ("plain", "wren", "heron", "crane")
FIRST = {"plain": "1.0.0", "wren": "1.0.0-rc.1", "heron": "1.0", "crane": "1.0-1"}
FIX = {"plain": "1.1.0", "wren": "1.1.0", "heron": "1.1", "crane": "1.1-1"}


def many():
    """3 deployments x 20 packages over the four ecosystems = 60 exposures, some exploited,
    some overdue (day 20 is past the 7-day fix-by of severity 90+)."""
    deps = [("web-1", 5), ("api-2", 3), ("batch-3", 1)]
    s = [reset(deps)]
    pk = [(ECOS[i % 4], f"lib{i:02}") for i in range(20)]
    for e, p in pk:
        s.append(post("/releases", {"ecosystem": e, "package": p, "version": FIRST[e], "day": 0}, FEED))
        s.append(post("/releases", {"ecosystem": e, "package": p, "version": FIX[e], "day": 0}, FEED))
    for d, _c in deps:
        s.append(post(f"/deployments/{d}/scans", {"day": 1, "packages": [
            {"ecosystem": e, "package": p, "version": FIRST[e]} for e, p in pk]}, SCAN))
    for i, (e, p) in enumerate(pk):
        s.append(post("/advisories", {"advisory_id": f"ADV-{i:03}", "ecosystem": e, "package": p,
                                      "ranges": [{"introduced": None, "fixed": FIX[e]}],
                                      "severity": [95, 75, 50, 20][i % 4], "likelihood": 300,
                                      "day": 2 + i // 4}, FEED))
    for i in (0, 5, 10):
        s.append(post(f"/advisories/ADV-{i:03}/exploited", {"day": 8}, FEED))
    s.append(post("/plans", {"day": 20, "slots": 0}, OPS))
    return s


def one():
    s = [reset([("solo-1", 4)])]
    s.append(post("/releases", {"ecosystem": "heron", "package": "libz", "version": "2.0", "day": 0}, FEED))
    s.append(post("/releases", {"ecosystem": "heron", "package": "libz", "version": "2.1", "day": 0}, FEED))
    s.append(post("/deployments/solo-1/scans", {"day": 1, "packages": [
        {"ecosystem": "heron", "package": "libz", "version": "2.0.0"}]}, SCAN))
    s.append(post("/advisories", {"advisory_id": "A1", "ecosystem": "heron", "package": "libz",
                                  "ranges": [{"introduced": "2.0", "fixed": "2.1"}], "severity": 60,
                                  "likelihood": 100, "day": 2}, FEED))
    return s


def longest():
    d = "d" * 60 + "-001"
    d2 = "d" * 60 + "-002"
    p = "p" * 64
    a = "A" * 60 + "-001"
    v1 = "1.0.0-" + "alpha." * 9 + "x+b"      # wren, 64 characters
    v1 = (v1 + "b" * 64)[:64]
    v2 = "2.0.0"
    s = [reset([(d, 5), (d2, 2)])]
    s.append(post("/releases", {"ecosystem": "wren", "package": p, "version": v1, "day": 0}, FEED))
    s.append(post("/releases", {"ecosystem": "wren", "package": p, "version": v2, "day": 0}, FEED))
    for x in (d, d2):
        s.append(post(f"/deployments/{x}/scans", {"day": 1, "packages": [
            {"ecosystem": "wren", "package": p, "version": v1}]}, SCAN))
    s.append(post("/advisories", {"advisory_id": a, "ecosystem": "wren", "package": p,
                                  "ranges": [{"introduced": None, "fixed": v2}], "severity": 100,
                                  "likelihood": 1000, "day": 2}, FEED))
    return s


OPEN = [{"fill": {"selector": "[data-testid=dashboard-token]", "value": OPS}},
        {"click": "[data-testid=dashboard-open]"}, {"wait": "[data-testid=summary-day]"}]
ROWS = "[data-testid=exposures] > [data-testid^=exposure-]"
LARGE = {"day": 179, "open_exposures": 180000, "overdue": 180000, "exploited_open": 180000,
         "risk": 4500000000}

states = [
    {"name": "before-open", "covers": ["empty"], "sid": ["S-2.35", "S-2.36", "S-2.42"],
     "setup": many(), "actions": []},
    {"name": "error-team-token", "covers": ["failure"], "sid": ["S-2.37"], "setup": many(),
     "actions": [{"fill": {"selector": "[data-testid=dashboard-token]", "value": TEAM}},
                 {"click": "[data-testid=dashboard-open]"}, {"wait": "[data-testid=dashboard-error]"}]},
    {"name": "error-empty-token", "covers": ["failure"], "sid": ["S-2.37"], "setup": many(),
     "actions": [{"click": "[data-testid=dashboard-open]"}, {"wait": "[data-testid=dashboard-error]"}]},
    {"name": "opened-many", "covers": ["many"], "sid": ["S-2.36", "S-2.38", "S-2.40", "S-2.41"],
     "setup": many(), "actions": OPEN + [{"wait": "#fixfirst li"}]},
    {"name": "filter-heron", "covers": ["many"], "sid": ["S-2.39", "S-2.40"], "setup": many(),
     "actions": OPEN + [{"select": {"selector": "[data-testid=exposures-ecosystem]", "value": "heron"}},
                        {"wait": "[data-testid$='-package']"}]},
    {"name": "filter-no-match", "covers": ["empty"], "sid": ["S-2.39"], "setup": one(),
     "actions": OPEN + [{"select": {"selector": "[data-testid=exposures-ecosystem]", "value": "crane"}},
                        {"wait": "[data-testid=exposures].none"}]},
    {"name": "refreshed", "covers": ["many"], "sid": ["S-2.36", "S-2.38"], "setup": many(),
     "actions": OPEN + [{"select": {"selector": "[data-testid=exposures-ecosystem]", "value": "wren"}},
                        {"wait": "[data-testid$='-package']"},
                        {"click": "[data-testid=dashboard-refresh]"}, {"wait": "#compare span"}]},
    {"name": "empty-fleet", "covers": ["empty"], "sid": ["S-2.38", "S-2.40"],
     "setup": [reset([("idle-1", 2)])], "actions": OPEN + [{"wait": "[data-testid=exposures].none"}]},
    {"name": "one-exposure", "covers": ["one"], "sid": ["S-2.40", "S-2.41"], "setup": one(),
     "actions": OPEN + [{"wait": ROWS}]},
    {"name": "longest", "covers": ["longest"], "sid": ["S-2.41"], "setup": longest(),
     "actions": OPEN + [{"wait": ROWS}]},
    {"name": "largest", "covers": ["largest"], "sid": ["S-2.38"], "setup": many(),
     "actions": [{"route": {"pattern": "**/summary*", "status": 200, "body": LARGE}}] + OPEN},
    {"name": "waiting", "covers": ["waiting"], "sid": ["S-2.36", "S-2.42"], "setup": many(),
     "actions": [{"route": {"pattern": "**/summary*", "delay": 8000}},
                 {"fill": {"selector": "[data-testid=dashboard-token]", "value": OPS}},
                 {"click": "[data-testid=dashboard-open]"}, {"wait": 300}]},
    {"name": "refresh-failed", "covers": ["failure"], "sid": ["S-2.36"], "setup": many(),
     "actions": OPEN + [{"route": {"pattern": "**/exposures*", "abort": True}},
                        {"click": "[data-testid=dashboard-refresh]"}, {"wait": "#fail:not([hidden])"}]},
]
NO_FLEET = ["before-open", "error-team-token", "error-empty-token", "waiting"]
ERR = ["error-team-token", "error-empty-token"]
named = [{"selector": "[data-testid=dashboard-token]"}, {"selector": "[data-testid=dashboard-open]"},
         {"selector": "[data-testid=dashboard-refresh]"}, {"selector": "[data-testid=exposures-ecosystem]"},
         {"selector": "[data-testid=exposures]"}]
for t in ("summary-day", "summary-open-exposures", "summary-overdue", "summary-exploited-open",
          "summary-risk"):
    named.append({"selector": f"[data-testid={t}]", "except": NO_FLEET,
                  "source": "Before `dashboard-open` succeeds, no `summary-*` or `exposure-*` element is visible."})
named.append({"selector": "[data-testid=dashboard-error]",
              "except": [s["name"] for s in states if s["name"] not in ERR] + ["job-J1", "job-J2", "job-J3", "job-J4"],
              "source": "Visible, with a message, when the token is not the ops token. No part of the fleet is shown with it. Absent or hidden otherwise"})
brief = {
    "users": [{"who": "an operations engineer holding the ops token, at a desk or on a phone during an incident",
               "comes_to": "see what in the fleet to fix first, what falls due next, whether risk went up or down, and everything about one deployment or advisory"}],
    "views": [{"name": "Today", "at": "#/"}, {"name": "Deployments", "at": "#/deployments"},
              {"name": "Advisories", "at": "#/advisories"}, {"name": "Packages", "at": "#/packages"}],
    "jobs": [
        {"id": "J1", "kind": "decide", "asks": "Which exposure should we fix first, and why that one?",
         "reads": ["GET /exposures", "GET /advisories/{advisory_id}", "GET /deployments/{deployment_id}"],
         "walk": OPEN[:2], "setup": many(),
         "answer": {"selector": "#fixfirst", "says": "the heaviest open exposures by today's weight, each with its reason in words",
                    "items": "#fixfirst li"}},
        {"id": "J2", "kind": "watch", "asks": "What falls due next, before it turns overdue?",
         "reads": ["GET /exposures"], "walk": OPEN[:2], "setup": many(),
         "answer": {"selector": "#duesoon", "says": "open exposures still within their fix-by day, nearest first, with the days left",
                    "items": "#duesoon li"}},
        {"id": "J3", "kind": "compare", "asks": "Is the fleet's risk better or worse than at the reading before, and by how much?",
         "reads": ["GET /summary"], "walk": OPEN[:2] + [{"wait": "[data-testid=summary-day]"}, {"click": "[data-testid=dashboard-refresh]"}],
         "setup": many(),
         "answer": {"selector": "#compare", "says": "risk and open exposures up, down or unchanged since the reading before, with the amount"}},
        {"id": "J4", "kind": "find", "asks": "What does deployment api-2 run and what is it exposed to?",
         "reads": ["GET /deployments/{deployment_id}", "GET /exposures"],
         "walk": OPEN[:2] + [{"wait": "#findinput"}, {"fill": {"selector": "#findinput", "value": "api-2"}}, {"click": "#findgo"}],
         "setup": many(),
         "answer": {"selector": "#detail", "says": "the deployment's team, criticality, windows, last scan, packages and its open exposures ranked",
                    "items": "#detail ol li"}},
    ],
}
LOOK = [{"round": "L1-85e6", "answers": [
    {"q": "first", "at": "opened-many@375", "see": "the five summary cards stack one per row, so the first screen shows only three figures under a two-line header", "do": "fix"},
    {"q": "figures", "at": "largest@1280", "see": "figures are grouped by spacing the same way in every card and list; each value appears once", "do": "keep", "why": "the contract fixes the text as a plain integer; spacing groups it without a second copy"},
    {"q": "edges", "at": "opened-many@768", "see": "the summary wraps four cards and leaves the fifth alone on a row, a hole beside it", "do": "fix"},
    {"q": "states", "at": "waiting@375", "see": "while reading, the 'paste the token' hint still shows under 'Reading the fleet'; a failed re-read does not say how old the kept figures are; an empty list keeps its column headings", "do": "fix"},
    {"q": "meaning", "at": "error-team-token@375", "see": "the refusal message uses the red of the exploited pill and the failure note the amber of overdue", "do": "fix"},
    {"q": "extremes", "at": "longest@375", "see": "64-character ids, package and version wrap inside their own cells; nothing runs into the next part", "do": "keep", "why": "same layout, only fuller; the values cannot be shortened"},
    {"q": "kit", "at": "refresh-failed@768", "see": "the note, the error and the panels used literal spaces of their own", "do": "fix"},
    {"q": "source", "at": "app/dashboard.html:1", "see": "one file; styles by class and data-testid, no inline styles, no copied blocks", "do": "keep", "why": "spacing and radius now come from named variables"},
]}, {"round": "L2-98b7", "answers": [
    {"q": "first", "at": "opened-many@375", "see": "the header is one line and the five figures sit two by two with risk across the width; all five fit the first screen under the toolbar", "do": "keep", "why": "the fix left no hole and no second copy"},
    {"q": "figures", "at": "largest@375", "see": "180 000 and 4 500 000 000 grouped by spacing, each once, the text still the plain integer", "do": "keep", "why": "grouping is styling only, as the contract asks"},
    {"q": "edges", "at": "opened-many@768", "see": "five summary cards on one row sharing the toolbar's and the list's edges; no hole", "do": "keep", "why": "the middle width uses its room"},
    {"q": "states", "at": "refresh-failed@768", "see": "the dashed slate note says the service could not be reached and the time and day of the figures kept below, with Try again; waiting shows only 'Reading the fleet' with the controls disabled", "do": "keep", "why": "each state differs in more than words and offers its next action"},
    {"q": "meaning", "at": "error-team-token@375", "see": "the refusal is a violet box with a heavy left bar, no longer the exploited red; pills keep red exploited, amber overdue, green open on every row", "do": "keep", "why": "data colours are not reused for messages"},
    {"q": "extremes", "at": "longest@768", "see": "64-character ids, name and version wrap inside their cells; links stay 44 px tall and in line", "do": "keep", "why": "the layout stays the same with the longest values, only fuller, and the values themselves cannot be shortened"},
    {"q": "kit", "at": "refresh-failed@375", "see": "note, error, panels and cards share the named spaces and radius; disabled controls dim the same way", "do": "keep", "why": "every control and panel already takes its size and space from the one named scale"},
    {"q": "source", "at": "app/dashboard.html:12", "see": "colours, spaces and radius are named once in :root and used by class; no style tied to an id", "do": "keep", "why": "another developer changes each colour or space in one place and every use follows"},
]}]
for x in states + brief["jobs"]:
    x["path"] = "/dashboard"
doc = {"states": states,
       "closed": [{"selector": "[data-testid$='-state']", "values": ["exploited", "overdue", "open"]}],
       "named": named, "accept": [], "brief": brief, "look": LOOK, "review": [],
       "files": ["app/dashboard.html", "app/server.py"]}
out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "stage-2", "states.json")
with open(out, "w", encoding="utf-8") as f:
    json.dump(doc, f, indent=1)
print("wrote", os.path.normpath(out), len(states), "states")
