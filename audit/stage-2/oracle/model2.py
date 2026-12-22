"""Auditor's reference model of the stage-2 Exposure service, in process (see model.py).

Packages are keys "eco/pkg"; versions compare by the auditor's own orders (orders2.py), checked
against the package simulator's world_2.order on generated versions (orders2.py selftest).
"""
from __future__ import annotations

import bisect
import copy
import json
import sys

sys.path[:0] = ["/root/df-ops/oficial10/run/seats/auditor/oracle",
                "/root/df-ops/oficial10/run/seats/auditor/oracle/stub",
                "/root/df-ops/oficial10/run/material"]
from orders2 import order  # noqa: E402

BANDS = ((90, 7), (70, 30), (40, 90), (0, 180))


def fix_by(opened, severity):
    return opened + next(d for f, d in BANDS if severity >= f)


def inside(eco, v, ranges):
    at = order(eco, v)
    return any((r["introduced"] is None or at >= order(eco, r["introduced"]))
               and (r["fixed"] is None or at < order(eco, r["fixed"])) for r in ranges)


def keyof(row):
    return f"{row.get('ecosystem', 'plain')}/{row['package']}"


def split(key):
    return key.split("/", 1)


class State:
    def __init__(self, body):
        self.teams = {t["team_id"]: t for t in body["teams"]}
        self.tokens = {t["token"]: ("team", t["team_id"]) for t in body["teams"]}
        for r in ("feed", "scanner", "ops"):
            self.tokens[body[f"{r}_token"]] = (r, None)
        self.deps = {}
        for d in body["deployments"]:
            self.deps[d["deployment_id"]] = {"deployment_id": d["deployment_id"], "team_id": d["team_id"],
                                             "criticality": d["criticality"], "windows": list(d["windows"]),
                                             "history": [(0, d["criticality"], list(d["windows"]))]}
        self.running = {d: {} for d in self.deps}     # d -> key -> text
        self.last_scan = dict.fromkeys(self.deps)
        self.rel = {}            # key -> sorted list of (order, text)
        self.yanked = {}         # key -> set of orders
        self.adv = {}
        self.by_pkg = {}
        self.open = {d: {} for d in self.deps}
        self.frozen = {d: [] for d in self.deps}
        self.day = 0
        self.plans = {}
        self.keys = {}

    def crit(self, d, day):
        return [c for s, c, _ in self.deps[d]["history"] if s <= day][-1]

    def windows(self, d, day):
        return [w for s, _, w in self.deps[d]["history"] if s <= day][-1]

    def eligible(self, d, day):
        return day % 7 in self.windows(d, day) and not any(a <= day <= b for a, b in self.frozen[d])

    def weight(self, d, a, day, e=None):
        adv = self.adv[a]
        e = e or self.open[d][a]
        due = fix_by(e["opened_day"], adv["severity"])
        ex = adv["exploited_day"] is not None and adv["exploited_day"] <= day
        return self.crit(d, day) * adv["severity"] * (10 if ex else 1) * (5 if day > due else 1)

    def recompute(self, d, day):
        held, now = self.open[d], {}
        for key, ver in self.running[d].items():
            eco = split(key)[0]
            for a in self.by_pkg.get(key, ()):
                if inside(eco, ver, self.adv[a]["ranges"]):
                    now[a] = (key, ver)
        for a in [a for a in held if a not in now]:
            del held[a]
        for a, (key, ver) in now.items():
            if a in held:
                held[a]["version"] = ver
            else:
                held[a] = {"key": key, "version": ver, "opened_day": day}

    def targets(self, key, ver):
        """Released, not yanked, newer than `ver`: [(order, text)] oldest first."""
        eco = split(key)[0]
        lst = self.rel.get(key, [])
        i = bisect.bisect_right(lst, (order(eco, ver), "\U0010ffff"))
        gone = self.yanked.get(key, set())
        return [(o, t) for o, t in lst[i:] if o not in gone]

    def row(self, d, a):
        e, adv = self.open[d][a], self.adv[a]
        eco, pkg = split(e["key"])
        due = fix_by(e["opened_day"], adv["severity"])
        return {"deployment_id": d, "advisory_id": a, "ecosystem": eco, "package": pkg,
                "version": e["version"], "opened_day": e["opened_day"], "fix_by": due,
                "exploited": adv["exploited_day"] is not None, "overdue": self.day > due}


def cost(ups):
    groups = {(u["ecosystem"], u["package"], order(u["ecosystem"], u["version"]))
              for u in ups if u["ecosystem"] != "plain"}
    return len(groups) + sum(u["ecosystem"] == "plain" for u in ups)


class Ref:
    def __init__(self, planner):
        self.planner, self.calls, self.slowest, self.s = planner, 0, 0.0, None

    def close(self):
        pass

    def reconnect(self):
        pass

    def reset(self, body):
        self.s = State(copy.deepcopy(body))

    def dep(self, d):
        s, dep = self.s, self.s.deps[d]
        return {"deployment": {"deployment_id": d, "team_id": dep["team_id"], "criticality": dep["criticality"],
                               "windows": dep["windows"],
                               "packages": [{"ecosystem": split(k)[0], "package": split(k)[1], "version": v}
                                            for k, v in sorted(s.running[d].items(), key=lambda kv: tuple(split(kv[0])))],
                               "last_scan_day": s.last_scan[d]}}

    def get(self, path, token, **params):
        self.calls += 1
        s, parts = self.s, path.strip("/").split("/")
        if parts[0] == "exposures":
            rows = sorted((d, a) for d in s.open for a in s.open[d])
            if "deployment_id" in params:
                rows = [r for r in rows if r[0] == params["deployment_id"]]
            if "ecosystem" in params:
                rows = [r for r in rows if split(s.open[r[0]][r[1]]["key"])[0] == params["ecosystem"]]
            if params.get("after"):
                after = tuple(params["after"].split("/", 1))
                rows = [r for r in rows if r > after]
            limit = int(params.get("limit", 100))
            return {"exposures": [s.row(d, a) for d, a in rows[:limit]], "has_more": len(rows) > limit}
        if parts[0] == "deployments":
            return self.dep(parts[1])
        if parts[0] == "summary":
            rows = [s.row(d, a) for d in s.open for a in s.open[d]]
            return {"day": s.day, "open_exposures": len(rows), "overdue": sum(r["overdue"] for r in rows),
                    "exploited_open": sum(r["exploited"] for r in rows),
                    "risk": sum(s.weight(d, a, s.day) for d in s.open for a in s.open[d])}
        if parts[0] == "advisories":
            return {"advisory": s.adv[parts[1]]}
        raise KeyError(path)

    def post(self, path, token, body, key):
        self.calls += 1
        s = self.s
        k = (s.tokens[token], key)
        if k in s.keys:
            p0, b0, resp = s.keys[k]
            return copy.deepcopy(resp) if (p0, b0) == (path, body) else \
                (409, {"error": {"code": "idempotency_key_reuse", "message": ""}})
        resp = self._post(path, body)
        s.keys[k] = (path, copy.deepcopy(body), copy.deepcopy(resp))
        if resp[0] in (200, 201):
            s.day = max(s.day, body["day"])
        return resp

    def _post(self, path, body):
        s, day = self.s, body["day"]
        if day < s.day:
            return 409, {"error": {"code": "stale_time", "message": ""}}
        parts = path.strip("/").split("/")
        head = parts[0]
        if head == "releases":
            key, eco = keyof(body), body.get("ecosystem", "plain")
            o = order(eco, body["version"])
            lst = s.rel.setdefault(key, [])
            if any(x == o for x, _ in lst):
                return 409, {"error": {"code": "already_released", "message": ""}}
            bisect.insort(lst, (o, body["version"]))
            return 201, {"release": {"ecosystem": eco, "package": body["package"], "version": body["version"], "day": day}}
        if head == "yanks":
            key, eco = keyof(body), body.get("ecosystem", "plain")
            o = order(eco, body["version"])
            hit = [t for x, t in s.rel.get(key, []) if x == o]
            if not hit:
                return 409, {"error": {"code": "unknown_release", "message": ""}}
            if o in s.yanked.setdefault(key, set()):
                return 409, {"error": {"code": "already_yanked", "message": ""}}
            s.yanked[key].add(o)
            return 200, {"yank": {"ecosystem": eco, "package": body["package"], "version": hit[0], "day": day}}
        if head == "freezes":
            s.frozen[body["deployment_id"]].append((body["from"], body["until"]))
            return 201, {"freeze": dict(body)}
        if head == "advisories" and len(parts) == 1:
            a, key = body["advisory_id"], keyof(body)
            if a in s.adv:
                return 409, {"error": {"code": "already_exists", "message": ""}}
            s.adv[a] = {"advisory_id": a, "ecosystem": body.get("ecosystem", "plain"), "package": body["package"],
                        "ranges": body["ranges"], "severity": body["severity"], "likelihood": body["likelihood"],
                        "published_day": day, "exploited_day": None}
            s.by_pkg.setdefault(key, []).append(a)
            for d, run in s.running.items():
                if key in run:
                    s.recompute(d, day)
            return 201, {"advisory": s.adv[a]}
        if head == "advisories":
            a = parts[1]
            if s.adv[a]["exploited_day"] is not None:
                return 409, {"error": {"code": "already_exploited", "message": ""}}
            s.adv[a]["exploited_day"] = day
            return 200, {"advisory": s.adv[a]}
        if head == "deployments" and parts[2] == "scans":
            d = parts[1]
            s.running[d] = {keyof(p): p["version"] for p in body["packages"]}
            s.last_scan[d] = day
            s.recompute(d, day)
            return 200, self.dep(d)
        if head == "deployments" and parts[2] == "changes":
            d, dep = parts[1], s.deps[parts[1]]
            if "criticality" in body:
                dep["criticality"] = body["criticality"]
            if "windows" in body:
                dep["windows"] = list(body["windows"])
            dep["history"].append((day, dep["criticality"], dep["windows"]))
            return 200, self.dep(d)
        if head == "tokens":
            who = (body["role"], None) if "role" in body else ("team", body["team_id"])
            for t, c in list(s.tokens.items()):
                if c == who:
                    del s.tokens[t]
            s.tokens[body["token"]] = who
            return 200, {"token": {k: v for k, v in body.items() if k != "token"}}
        if head == "plans":
            if day in s.plans:
                return 409, {"error": {"code": "already_planned", "message": ""}}
            ups = self.planner(s, day, body["slots"])
            s.plans[day] = ups
            return 201, {"plan": {"day": day, "slots": body["slots"], "upgrades": ups}}
        raise KeyError(path)


def up(d, key, text):
    eco, pkg = split(key)
    return {"deployment_id": d, "ecosystem": eco, "package": pkg, "version": text}


def baseline(s, day, slots):
    """Stage 2's starting policy."""
    cands = []
    for d in s.deps:
        if not s.eligible(d, day):
            continue
        for a, e in s.open[d].items():
            eco = split(e["key"])[0]
            closers = [t for _, t in s.targets(e["key"], e["version"]) if not inside(eco, t, s.adv[a]["ranges"])]
            if closers:
                cands.append((-s.weight(d, a, day), d, a, e["key"], closers))
    cands.sort(key=lambda c: c[:3])
    ups, done = [], set()
    for _, d, a, key, closers in cands:
        if (d, key) in done:
            continue
        for t in closers:
            u = up(d, key, t)
            if cost(ups + [u]) <= slots:
                ups.append(u)
                done.add((d, key))
                break
    return ups


PLANNERS = {"baseline": baseline}


def load_world():
    import world_2  # noqa: E402
    return world_2


def play(case, planner="baseline"):
    w = load_world()
    q = w.make_quarter(case["seed"], **(case.get("size") or {}))
    ref = Ref(PLANNERS[planner] if isinstance(planner, str) else planner)
    world = w.World(q, ref, 2)
    world.play()
    w.audit(world)
    return world.result.loss, world


if __name__ == "__main__":
    c = json.load(open(sys.argv[1]))
    loss, _ = play(c, sys.argv[2] if len(sys.argv) > 2 else "baseline")
    print(json.dumps({"value": loss}))
