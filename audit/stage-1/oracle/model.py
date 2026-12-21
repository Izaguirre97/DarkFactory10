"""Auditor's reference model of the stage-1 Exposure service, in process (no HTTP, no limits).

It answers the simulator's World through the same interface as world_1.Http (reset, get, post,
calls, slowest, close, reconnect), so World(case, Ref(planner), 1).play() gives a quarter's loss
with a planner of our choice. Only what the simulator exercises is modelled with full
validation of the happy path; the rule checks of the HTTP contract live in probes.py.
"""
from __future__ import annotations

import bisect
import copy
import json
import sys

BANDS = ((90, 7), (70, 30), (40, 90), (0, 180))


def V(text):
    return tuple(int(p) for p in text.split("."))


def inside(v, ranges):
    at = V(v)
    return any((r["introduced"] is None or at >= V(r["introduced"]))
               and (r["fixed"] is None or at < V(r["fixed"])) for r in ranges)


def fix_by(opened, severity):
    return opened + next(d for f, d in BANDS if severity >= f)


class State:
    def __init__(self, body):
        self.teams = {t["team_id"]: t for t in body["teams"]}
        self.tokens = {t["token"]: ("team", t["team_id"]) for t in body["teams"]}
        self.tokens[body["feed_token"]] = ("feed", None)
        self.tokens[body["scanner_token"]] = ("scanner", None)
        self.tokens[body["ops_token"]] = ("ops", None)
        self.held_tokens = set(self.tokens)
        self.deps = {}
        for d in body["deployments"]:
            self.deps[d["deployment_id"]] = {"deployment_id": d["deployment_id"],
                                             "team_id": d["team_id"],
                                             "criticality": d["criticality"],
                                             "windows": sorted(d["windows"]),
                                             "history": [(0, d["criticality"], sorted(d["windows"]))]}
        self.running = {d: {} for d in self.deps}
        self.last_scan = dict.fromkeys(self.deps)
        self.releases = {}          # pkg -> sorted list of version tuples
        self.rel_text = {}          # pkg -> {tuple: text}
        self.adv = {}
        self.by_pkg = {}
        self.open = {d: {} for d in self.deps}   # d -> a -> {package, version, opened_day}
        self.day = 0
        self.plans = {}
        self.keys = {}

    # -- derived
    def crit(self, d, day):
        return [c for s, c, _ in self.deps[d]["history"] if s <= day][-1]

    def windows(self, d, day):
        return [w for s, _, w in self.deps[d]["history"] if s <= day][-1]

    def weight(self, d, a, day, e=None):
        adv = self.adv[a]
        e = e or self.open[d][a]
        due = fix_by(e["opened_day"], adv["severity"])
        ex = adv["exploited_day"] is not None and adv["exploited_day"] <= day
        return self.crit(d, day) * adv["severity"] * (10 if ex else 1) * (5 if day > due else 1)

    def recompute(self, d, day):
        held = self.open[d]
        now = {}
        for pkg, ver in self.running[d].items():
            for a in self.by_pkg.get(pkg, ()):
                if inside(ver, self.adv[a]["ranges"]):
                    now[a] = (pkg, ver)
        for a in [a for a in held if a not in now]:
            del held[a]
        for a, (pkg, ver) in now.items():
            if a in held:
                held[a]["version"] = ver
            else:
                held[a] = {"package": pkg, "version": ver, "opened_day": day}

    def newer(self, pkg, ver):
        lst = self.releases.get(pkg, [])
        i = bisect.bisect_right(lst, V(ver))
        return [self.rel_text[pkg][t] for t in lst[i:]]

    def exposure_row(self, d, a):
        e = self.open[d][a]
        adv = self.adv[a]
        due = fix_by(e["opened_day"], adv["severity"])
        return {"deployment_id": d, "advisory_id": a, "package": e["package"],
                "version": e["version"], "opened_day": e["opened_day"], "fix_by": due,
                "exploited": adv["exploited_day"] is not None, "overdue": self.day > due}


class Ref:
    """In-process service for world_1.World."""

    def __init__(self, planner):
        self.planner = planner
        self.calls = 0
        self.slowest = 0.0
        self.s = None

    def close(self):
        pass

    def reconnect(self):
        pass

    def reset(self, body):
        self.s = State(copy.deepcopy(body))

    def get(self, path, token, **params):
        self.calls += 1
        s = self.s
        parts = path.strip("/").split("/")
        if parts[0] == "exposures":
            rows = sorted((d, a) for d in s.open for a in s.open[d])
            if "deployment_id" in params:
                rows = [r for r in rows if r[0] == params["deployment_id"]]
            if params.get("after"):
                after = tuple(params["after"].split("/", 1))
                rows = [r for r in rows if r > after]
            limit = int(params.get("limit", 100))
            page = rows[:limit]
            return {"exposures": [s.exposure_row(d, a) for d, a in page],
                    "has_more": len(rows) > limit}
        if parts[0] == "deployments":
            d = parts[1]
            dep = s.deps[d]
            return {"deployment": {"deployment_id": d, "team_id": dep["team_id"],
                                   "criticality": dep["criticality"], "windows": dep["windows"],
                                   "packages": [{"package": p, "version": v}
                                                for p, v in sorted(s.running[d].items())],
                                   "last_scan_day": s.last_scan[d]}}
        if parts[0] == "summary":
            rows = [s.exposure_row(d, a) for d in s.open for a in s.open[d]]
            return {"day": s.day, "open_exposures": len(rows),
                    "overdue": sum(r["overdue"] for r in rows),
                    "exploited_open": sum(r["exploited"] for r in rows),
                    "risk": sum(s.weight(d, a, s.day) for d in s.open for a in s.open[d])}
        if parts[0] == "advisories":
            return {"advisory": s.adv[parts[1]]}
        raise KeyError(path)

    def post(self, path, token, body, key):
        self.calls += 1
        s = self.s
        role, team = s.tokens[token]
        scope = (role, team)
        k = (scope, key)
        if k in s.keys:
            p0, b0, resp = s.keys[k]
            if p0 == path and b0 == body:
                return copy.deepcopy(resp)
            return 409, {"error": {"code": "idempotency_key_reuse", "message": ""}}
        resp = self._post(path, body)
        s.keys[k] = (path, copy.deepcopy(body), copy.deepcopy(resp))
        if resp[0] in (200, 201):
            s.day = max(s.day, body["day"])
        return resp

    def _post(self, path, body):
        s = self.s
        day = body["day"]
        if day < s.day:
            return 409, {"error": {"code": "stale_time", "message": ""}}
        parts = path.strip("/").split("/")
        if parts[0] == "releases":
            pkg, ver = body["package"], body["version"]
            lst = s.releases.setdefault(pkg, [])
            t = V(ver)
            if t in s.rel_text.get(pkg, {}):
                return 409, {"error": {"code": "already_released", "message": ""}}
            bisect.insort(lst, t)
            s.rel_text.setdefault(pkg, {})[t] = ver
            return 201, {"release": dict(body)}
        if parts[0] == "advisories" and len(parts) == 1:
            a = body["advisory_id"]
            if a in s.adv:
                return 409, {"error": {"code": "already_exists", "message": ""}}
            s.adv[a] = {"advisory_id": a, "package": body["package"], "ranges": body["ranges"],
                        "severity": body["severity"], "likelihood": body["likelihood"],
                        "published_day": day, "exploited_day": None}
            s.by_pkg.setdefault(body["package"], []).append(a)
            for d, run in s.running.items():
                if body["package"] in run:
                    s.recompute(d, day)
            return 201, {"advisory": s.adv[a]}
        if parts[0] == "advisories":
            a = parts[1]
            if s.adv[a]["exploited_day"] is not None:
                return 409, {"error": {"code": "already_exploited", "message": ""}}
            s.adv[a]["exploited_day"] = day
            return 200, {"advisory": s.adv[a]}
        if parts[0] == "deployments" and parts[2] == "scans":
            d = parts[1]
            s.running[d] = {p["package"]: p["version"] for p in body["packages"]}
            s.last_scan[d] = day
            s.recompute(d, day)
            return 200, self.get(f"/deployments/{d}", None)
        if parts[0] == "deployments" and parts[2] == "changes":
            d = parts[1]
            dep = s.deps[d]
            if "criticality" in body:
                dep["criticality"] = body["criticality"]
            if "windows" in body:
                dep["windows"] = sorted(body["windows"])
            dep["history"].append((day, dep["criticality"], dep["windows"]))
            return 200, self.get(f"/deployments/{d}", None)
        if parts[0] == "tokens":
            if "role" in body:
                who = (body["role"], None)
            else:
                who = ("team", body["team_id"])
            for t, c in list(s.tokens.items()):
                if c == who:
                    del s.tokens[t]
            s.tokens[body["token"]] = who
            s.held_tokens.add(body["token"])
            return 200, {"token": {k: v for k, v in body.items() if k != "token"}}
        if parts[0] == "plans":
            if day in s.plans:
                return 409, {"error": {"code": "already_planned", "message": ""}}
            ups = self.planner(s, day, body["slots"])
            s.plans[day] = ups
            return 201, {"plan": {"day": day, "slots": body["slots"], "upgrades": ups}}
        raise KeyError(path)


# ---------------------------------------------------------------- planners

def baseline(s, day, slots):
    """Spec §14, exactly."""
    cands = []
    for d in s.deps:
        if day % 7 not in s.windows(d, day):
            continue
        for a, e in s.open[d].items():
            ranges = s.adv[a]["ranges"]
            closers = [v for v in s.newer(e["package"], e["version"]) if not inside(v, ranges)]
            if closers:
                cands.append((-s.weight(d, a, day), d, a, e["package"], closers[0]))
    cands.sort()
    ups, done = [], set()
    for _, d, a, pkg, v in cands:
        if len(ups) >= slots:
            break
        if (d, pkg) in done:
            continue
        done.add((d, pkg))
        ups.append({"deployment_id": d, "package": pkg, "version": v})
    return ups


PLANNERS = {"baseline": baseline}


def load_world():
    sys.path[:0] = ["/root/df-ops/oficial10/run/seats/auditor/oracle/stub",
                    "/root/df-ops/oficial10/run/material"]
    import world_1  # noqa: E402
    return world_1


def quarter_of(world_1, case):
    return world_1.make_quarter(case["seed"], **(case.get("size") or {}))


def play(case, planner="baseline"):
    w = load_world()
    q = quarter_of(w, case)
    ref = Ref(PLANNERS[planner] if isinstance(planner, str) else planner)
    world = w.World(q, ref, 1)
    world.play()
    w.audit(world)
    return world.result.loss, world


if __name__ == "__main__":
    # usage: model.py CASE [PLANNER]  -> last line {"value": loss}
    with open(sys.argv[1]) as f:
        c = json.load(f)
    loss, _ = play(c, sys.argv[2] if len(sys.argv) > 2 else "baseline")
    print(json.dumps({"value": loss}))
