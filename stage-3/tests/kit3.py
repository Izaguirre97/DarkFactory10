"""Stage-3 additions to the test kit: releases with requires, the oracle of top-level packages
and via (verification/statements-3.md S-3.10 to S-3.13), and of rules 3 and 4 with requirements
(S-3.14 to S-3.19, S-3.44): rule 3 on each deployment's combined after-state, rule 4 by a complete
search of the sets of upgrades of one deployment."""
from __future__ import annotations

import urllib.parse

from kit import FEED, OPS, get, ok, post
from kit2 import compare, inside2, slots_taken


def req(pkg, introduced=None, fixed=None):
    return {"package": pkg, "range": {"introduced": introduced, "fixed": fixed}}


def release3(eco, pkg, ver, day, requires=None):
    body = {"package": pkg, "version": ver, "day": day}
    if eco is not None:
        body["ecosystem"] = eco
    if requires is not None:
        body["requires"] = requires
    return ok(post("/releases", body, FEED), 201)


def read(path, token=OPS, **params):
    if params:
        path += ("&" if "?" in path else "?") + urllib.parse.urlencode(params)
    return get(path, token)


def exposures_at(as_of, token=OPS, **params):
    """Every exposure of GET /exposures?as_of=..., following has_more pages."""
    out, after = [], None
    for _ in range(10000):
        p = dict(params, as_of=as_of)
        p.setdefault("limit", 500)
        if after:
            p["after"] = after
        body = ok(read("/exposures", token, **p), 200)
        out.extend(body["exposures"])
        if not body["has_more"]:
            return out
        last = body["exposures"][-1]
        after = f"{last['deployment_id']}/{last['advisory_id']}"
    raise AssertionError("pagination does not end")


# --- the oracle -----------------------------------------------------------------------------

class Catalog:
    """Releases as released with their requires: (eco, pkg) -> [(ver, [(pkg, range)])]."""

    def __init__(self):
        self.rel = {}

    def add(self, eco, pkg, ver, requires=()):
        self.rel.setdefault((eco, pkg), []).append((ver, [(r["package"], r["range"]) for r in requires]))

    def versions(self, eco, pkg):
        return [v for v, _ in self.rel.get((eco, pkg), ())]

    def as_released(self, eco, pkg, ver):
        for v, _ in self.rel.get((eco, pkg), ()):
            if compare(eco, v, ver) == 0:
                return v
        return None

    def requires(self, eco, pkg, ver):
        """The requires of the release of the version (same version, any writing)."""
        for v, rs in self.rel.get((eco, pkg), ()):
            if compare(eco, v, ver) == 0:
                return rs
        return []


def via_of(cat, running, eco, pkg):
    """via of the exposure of (eco, pkg) on a deployment running {(eco, pkg): ver}."""
    mine = {p: v for (e, p), v in running.items() if e == eco}
    edges = {p: [q for q, _ in cat.requires(eco, p, v) if q in mine and q != p] for p, v in mine.items()}
    required = {q for qs in edges.values() for q in qs}
    tops = [p for p in mine if p not in required]
    out = []
    for t in tops:
        seen, stack = {t}, [t]
        while stack:
            x = stack.pop()
            for y in edges[x]:
                if y not in seen:
                    seen.add(y)
                    stack.append(y)
        if pkg in seen:
            out.append(t)
    return sorted(out)


def _rng(r):
    return [(r["introduced"], r["fixed"])] if isinstance(r, dict) else [r]


def violations(cat, run, changed):
    """Rule 3 on one deployment: run is the after-state {(eco, pkg): ver}, changed the upgraded keys.
    Returns [(requirer key, required key, range)] for each requirement of or on an upgraded package
    that does not hold."""
    out = []
    for (eco, p), v in sorted(run.items()):
        for q, r in cat.requires(eco, p, v):
            if (eco, p) not in changed and (eco, q) not in changed:
                continue
            have = run.get((eco, q))
            if have is None or not inside2(eco, have, _rng(r)):
                out.append(((eco, p), (eco, q), r))
    return out


def _candidates(cat, eco, pkg, cur, yanked):
    return [v for v in cat.versions(eco, pkg) if (eco, pkg, v) not in yanked and compare(eco, v, cur) > 0]


class Undecided(Exception):
    pass


def closing_set(cat, running_d, plan_d, root, ranges, yanked, others, slots, budget=200000):
    """A set of upgrades of one deployment (beside its upgrades plan_d) that rule 3 allows to be added
    together, closes the exposure of root (a key) and keeps the plan within slots; None when none exists.
    others: the plan's upgrades of every other deployment (for the slot count). d is the deployment."""
    d, eco, pkg = root
    nodes = [0]

    def run_with(assign):
        r = dict(running_d)
        r.update(plan_d)
        r.update(assign)
        return r

    def slots_of(assign):
        ups = list(others) + [{"deployment_id": d, "ecosystem": e, "package": p, "version": v}
                              for (e, p), v in list(plan_d.items()) + list(assign.items())]
        return slots_taken(ups)

    def dfs(assign):
        nodes[0] += 1
        if nodes[0] > budget:
            raise Undecided(f"search over {budget} nodes for {root}")
        if slots_of(assign) > slots:
            return None
        run = run_with(assign)
        bad = violations(cat, run, set(plan_d) | set(assign))
        if not bad:
            return dict(assign)
        x, y, r = bad[0]
        fixed = set(plan_d) | set(assign)
        tries = []
        if y not in fixed and y in running_d:
            for v in _candidates(cat, y[0], y[1], running_d[y], yanked):
                if inside2(y[0], v, _rng(r)):
                    tries.append((y, v))
        if x not in fixed:
            for v in _candidates(cat, x[0], x[1], running_d[x], yanked):
                tries.append((x, v))
        for k, v in tries:
            got = dfs({**assign, k: v})
            if got is not None:
                return got
        return None

    for v in _candidates(cat, eco, pkg, running_d[(eco, pkg)], yanked):
        if inside2(eco, v, ranges):
            continue
        got = dfs({(eco, pkg): v})
        if got is not None:
            return got
    return None


def check_plan3(plan, day, slots, cat, running, windows, open_exp, advisories, yanked=(), frozen=()):
    """Rules 3 and 4 of stage 3. running: dep -> {(eco, pkg): ver}; open_exp: [(dep, aid)] open before
    the plan; advisories: aid -> (eco, pkg, ranges). Returns the violations."""
    bad = []
    ups = plan["upgrades"]
    yanked = set(yanked)
    for u in ups:
        if set(u) != {"deployment_id", "ecosystem", "package", "version"}:
            bad.append(f"upgrade fields {sorted(u)}")
    taken = slots_taken(ups)
    if taken > slots:
        bad.append(f"{taken} slots taken of {slots}")
    per = {}
    for u in ups:
        d, eco, p, ver = u["deployment_id"], u.get("ecosystem"), u["package"], u["version"]
        if (eco, p) in per.get(d, {}):
            bad.append(f"two upgrades for {d}/{eco} {p}")
        per.setdefault(d, {})[(eco, p)] = ver
        if d in frozen:
            bad.append(f"{d} is frozen on day {day}")
        if d not in windows or day % 7 not in windows[d]:
            bad.append(f"{d} has no window on day {day}")
        cur = running.get(d, {}).get((eco, p))
        if cur is None:
            bad.append(f"{d} does not run {eco} {p}")
            continue
        if ver not in cat.versions(eco, p):
            bad.append(f"{eco} {p} {ver} is not a release as released")
        elif (eco, p, ver) in yanked:
            bad.append(f"{eco} {p} {ver} is yanked")
        elif compare(eco, ver, cur) <= 0:
            bad.append(f"{d}/{eco} {p} {ver} is not newer than {cur}")
    for d, mine in per.items():
        run = dict(running.get(d, {}))
        run.update(mine)
        for x, y, r in violations(cat, run, set(mine)):
            bad.append(f"rule 3: on {d} after the plan {x[1]} requires {y[1]} in {r}, it runs {run.get(y)}")
    if bad or taken >= slots:
        return bad
    for d, aid in open_exp:
        eco, p, ranges = advisories[aid]
        if (eco, p) in per.get(d, {}) or d in frozen or day % 7 not in windows.get(d, ()):
            continue
        others = [u for u in ups if u["deployment_id"] != d]
        got = closing_set(cat, running[d], per.get(d, {}), (d, eco, p), ranges, yanked, others, slots)
        if got is not None:
            bad.append(f"short plan ({taken}/{slots} slots) leaves {d}/{aid} open though the set "
                       f"{sorted((k[1], v) for k, v in got.items())} closes it")
            break
    return bad
