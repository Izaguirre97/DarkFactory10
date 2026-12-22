"""Auditor's reference model of the stage-3 Exposure service, in process (stage 2's model2.Ref
with requirements, via, as_of reads and the stage-3 starting policy).

Written from the stage-3 specification and the readings S-3.38 (ties: oldest versions,
package by package in package order) and S-3.47 (a walk runs to the end of the list; a walk
that added something is followed by one from the top).
"""
from __future__ import annotations

import bisect
import copy
import itertools
import json
import sys

sys.path[:0] = ["/root/df-ops/oficial10/run/seats/auditor/oracle",
                "/root/df-ops/oficial10/run/seats/auditor/oracle/stub",
                "/root/df-ops/oficial10/run/material"]
import model2  # noqa: E402
from model2 import State, cost, fix_by, inside, keyof, split, up  # noqa: E402
from orders2 import order  # noqa: E402


def base_of(ups):
    g = {(u["ecosystem"], u["package"], order(u["ecosystem"], u["version"])) for u in ups if u["ecosystem"] != "plain"}
    return g, sum(u["ecosystem"] == "plain" for u in ups)


def cost_with(base, extra):
    g, n = base
    new = set()
    for u in extra:
        if u["ecosystem"] == "plain":
            n += 1
        else:
            k = (u["ecosystem"], u["package"], order(u["ecosystem"], u["version"]))
            if k not in g:
                new.add(k)
    return len(g) + len(new) + n


def needs(s, key, v):
    """What the release of `key` that `v` is the same version as requires: [(dep key, range)]."""
    return s.req.get((key, order(split(key)[0], v)), [])


def holds(key, v, rng):
    return v is not None and inside(split(key)[0], v, [rng])


def via_of(s, running):
    """{key: sorted top-level package names reaching it}."""
    ck = (s.relver, tuple(sorted(running.items())))
    hit = s.viacache.get(ck)
    if hit is not None:
        return hit
    out = _via(s, running)
    s.viacache[ck] = out
    return out


def _via(s, running):
    edges = {k: [d for d, _ in needs(s, k, v) if d in running] for k, v in running.items()}
    required = {d for ds in edges.values() for d in ds}
    out = {k: set() for k in running}
    for top in set(running) - required:
        seen, stack = set(), [top]
        while stack:
            k = stack.pop()
            if k in seen:
                continue
            seen.add(k)
            out[k].add(split(top)[1])
            stack.extend(edges[k])
    return {k: sorted(v) for k, v in out.items()}


def broken(s, d, ups):
    """True when, after `ups` of deployment d are carried out together, a requirement on or
    of a moved package does not hold."""
    running = dict(s.running[d])
    moved = set()
    for u in ups:
        if u["deployment_id"] == d:
            k = keyof(u)
            running[k] = u["version"]
            moved.add(k)
    for k, v in running.items():
        for dep, rng in needs(s, k, v):
            if (k in moved or dep in moved) and not holds(dep, running.get(dep), rng):
                return k, dep, rng
    return None


class Ref(model2.Ref):
    def reset(self, body):
        super().reset(body)
        s = self.s
        s.req = {}
        s.snaps = {}          # day -> snapshot at the end of that day
        s.ver = 0
        s.relver = 0
        s.viacache = {}
        s.live = None
        s.rowcache = {}

    # --- snapshots for as_of ---------------------------------------------------------------
    def snap(self):
        s = self.s
        vias = {}
        rows = []
        for d in s.open:
            if s.open[d]:
                vias[d] = via_of(s, s.running[d])
            for a, e in s.open[d].items():
                rows.append((d, a, e["key"], e["version"], e["opened_day"], vias[d].get(e["key"], [])))
        deps = {d: (copy.deepcopy(s.running[d]), s.last_scan[d]) for d in s.deps}
        return {"rows": rows, "deps": deps}

    def post(self, path, token, body, key):
        s = self.s
        if isinstance(body, dict) and isinstance(body.get("day"), int) and body["day"] > s.day:
            # the day advances: what stands now is the end of every day before it
            s.snaps[s.day] = self.snap()
        s.ver += 1
        return super().post(path, token, body, key)

    def at(self, day):
        s = self.s
        if day >= s.day:
            if s.live is None or s.live[0] != s.ver:
                s.live = (s.ver, self.snap())
            return s.live[1]
        best = max(d for d in s.snaps if d <= day)
        return s.snaps[best]

    def row_at(self, r, day):
        d, a, key, ver, opened, via = r
        adv = self.s.adv[a]
        eco, pkg = split(key)
        due = fix_by(opened, adv["severity"])
        return {"deployment_id": d, "advisory_id": a, "ecosystem": eco, "package": pkg, "version": ver,
                "opened_day": opened, "fix_by": due,
                "exploited": adv["exploited_day"] is not None and adv["exploited_day"] <= day,
                "overdue": day > due, "via": via}

    def get(self, path, token, **params):
        s = self.s
        day = int(params["as_of"]) if "as_of" in params else s.day
        parts = path.strip("/").split("/")
        if parts[0] in ("exposures", "summary"):
            self.calls += 1
            snap = self.at(day)
            ck = (day, id(snap))
            if ck not in s.rowcache:
                if len(s.rowcache) > 8:
                    s.rowcache.clear()
                rows = sorted(snap["rows"], key=lambda r: (r[0], r[1]))
                s.rowcache[ck] = (snap, rows, [self.row_at(r, day) for r in rows])
            _, rows, full = s.rowcache[ck]
            if parts[0] == "summary":
                risk = 0
                for r, x in zip(rows, full):
                    adv = s.adv[r[1]]
                    risk += s.crit(r[0], day) * adv["severity"] * (10 if x["exploited"] else 1) * \
                        (5 if x["overdue"] else 1)
                return {"day": day, "open_exposures": len(full), "overdue": sum(x["overdue"] for x in full),
                        "exploited_open": sum(x["exploited"] for x in full), "risk": risk}
            if "deployment_id" in params:
                full = [x for x in full if x["deployment_id"] == params["deployment_id"]]
            if "ecosystem" in params:
                full = [x for x in full if x["ecosystem"] == params["ecosystem"]]
            if params.get("after"):
                after = tuple(params["after"].split("/", 1))
                full = [x for x in full if (x["deployment_id"], x["advisory_id"]) > after]
            limit = int(params.get("limit", 100))
            return {"exposures": full[:limit], "has_more": len(full) > limit}
        if parts[0] == "deployments" and "as_of" in params:
            self.calls += 1
            d, dep = parts[1], s.deps[parts[1]]
            running, last = self.at(day)["deps"][d]
            return {"deployment": {"deployment_id": d, "team_id": dep["team_id"], "criticality": s.crit(d, day),
                                   "windows": s.windows(d, day),
                                   "packages": [{"ecosystem": split(k)[0], "package": split(k)[1], "version": v}
                                                for k, v in sorted(running.items(), key=lambda kv: tuple(split(kv[0])))],
                                   "last_scan_day": last}}
        return super().get(path, token, **params)

    def _post(self, path, body):
        resp = super()._post(path, body)
        if path.strip("/") == "releases" and resp[0] == 201:
            key, eco = keyof(body), body.get("ecosystem", "plain")
            reqs = body.get("requires") or []
            self.s.req[(key, order(eco, body["version"]))] = [(f"{eco}/{r['package']}", r["range"]) for r in reqs]
            resp[1]["release"]["requires"] = copy.deepcopy(reqs)
            self.s.relver += 1
            if len(self.s.viacache) > 20000:
                self.s.viacache.clear()
        return resp


# --- the stage-3 starting policy ---------------------------------------------------------

def projected(s, d, ups):
    run = dict(s.running[d])
    for u in ups:
        if u["deployment_id"] == d:
            run[keyof(u)] = u["version"]
    return run


def still_open(s, d, a, ups):
    e = s.open[d][a]
    v = projected(s, d, ups).get(e["key"])
    return v is not None and inside(split(e["key"])[0], v, s.adv[a]["ranges"])


def best_set(s, d, a, ups, slots, moved):
    """The fewest upgrades of d, allowed by rule 3 together with `ups`, within slots, that
    close a; ties by oldest versions package by package in package order. None if none."""
    e = s.open[d][a]
    key = e["key"]
    eco = split(key)[0]
    running = s.running[d]

    def newer(k):
        if k in moved or k not in running:
            return []
        return [t for _, t in s.targets(k, running[k])]

    closers = [t for t in newer(key) if not inside(eco, t, s.adv[a]["ranges"])]
    if not closers:
        return None
    frontier = [{key: t} for t in closers]
    seen = set()
    base = base_of(ups)
    for _size in range(1, len(running) + 1):
        found, nxt = [], []
        for chosen in frontier:
            fz = frozenset(chosen.items())
            if fz in seen:
                continue
            seen.add(fz)
            extra = [up(d, k, v) for k, v in chosen.items()]
            if cost_with(base, extra) > slots:
                continue
            prob = broken(s, d, ups + extra)
            if prob is None:
                found.append(chosen)
                continue
            holder, dep, rng = prob
            opts = [(dep, v) for v in newer(dep) if dep not in chosen and holds(dep, v, rng)]
            opts += [(holder, v) for v in newer(holder) if holder not in chosen]
            for k, v in opts:
                nxt.append({**chosen, k: v})
        if found:
            def rank(ch):
                return [(split(k)[1], order(split(k)[0], v)) for k, v in sorted(ch.items(), key=lambda kv: split(kv[0])[1])]
            return min(found, key=rank)
        if not nxt:
            return None
        frontier = nxt
    return None


def baseline3(s, day, slots):
    ups, moved = [], {}   # moved: d -> set of keys

    def listing():
        cands = []
        for d in s.deps:
            if not s.eligible(d, day):
                continue
            for a in s.open[d]:
                if still_open(s, d, a, ups):
                    cands.append((-s.weight(d, a, day), d, a))
        cands.sort()
        return cands

    while True:
        added = False
        for _, d, a in listing():
            if not still_open(s, d, a, ups):
                continue
            key = s.open[d][a]["key"]
            if key in moved.get(d, set()):
                continue
            eco = split(key)[0]
            base = base_of(ups)
            for _, t in s.targets(key, s.running[d][key]):
                if inside(eco, t, s.adv[a]["ranges"]):
                    continue
                u = up(d, key, t)
                if cost_with(base, [u]) <= slots and broken(s, d, ups + [u]) is None:
                    ups.append(u)
                    moved.setdefault(d, set()).add(key)
                    added = True
                    break
        if added:
            continue
        for _, d, a in listing():
            ch = best_set(s, d, a, ups, slots, moved.get(d, set()))
            if ch:
                for k, v in sorted(ch.items(), key=lambda kv: split(kv[0])[1]):
                    ups.append(up(d, k, v))
                    moved.setdefault(d, set()).add(k)
                added = True
                break
        if not added:
            return ups


PLANNERS = {"baseline": baseline3}


def play(case, planner="baseline", audit=True):
    import world_3
    q = world_3.make_quarter(case["seed"], **(case.get("size") or {}), profile=case.get("profile", "standard"))
    ref = Ref(PLANNERS[planner] if isinstance(planner, str) else planner)
    world = world_3.World(q, ref, 3)
    world.play()
    if audit:
        world_3.audit(world)
    return world.result.loss, world


if __name__ == "__main__":
    c = json.load(open(sys.argv[1]))
    loss, _ = play(c, sys.argv[2] if len(sys.argv) > 2 else "baseline")
    print(json.dumps({"value": loss}))
