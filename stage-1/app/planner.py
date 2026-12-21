"""Patch plans. Rules 3 and 4 of §1 hold for every policy: the candidate set is every
(deployment in window, package) pair with an open exposure some newer release would close,
and a plan takes min(slots, candidates) of them, one upgrade each."""
from __future__ import annotations

import math
import os
import time

from core import vtext

DEADLINE = float(os.environ.get("PLAN_DEADLINE", "0.35"))   # seconds of the plan's own compute
CAP_TARGETS = 64                                            # versions tried per pair
TAU = float(os.environ.get("PLAN_TAU", "10"))               # mean days to exploitation
HORIZON_EXTRA = int(os.environ.get("PLAN_EXTRA", "0"))      # days added to the deferral window


def make_plan(state, day: int, slots: int, policy: str = "default") -> list:
    if slots == 0:
        return []
    if policy == "baseline":
        return baseline(state, day, slots)
    return default(state, day, slots)


def in_window(dep, day: int) -> bool:
    return day % 7 in dep.windows


# ---- §14, exactly ----------------------------------------------------------------------

def baseline(state, day: int, slots: int) -> list:
    rows = []
    for dep in state.deps.values():
        if not dep.exp or not in_window(dep, day):
            continue
        for pkg, exps in dep.exp_by_pkg.items():
            px = state.pindex(pkg)
            i = px.idx[dep.packages[pkg]]
            for aid, e in exps.items():
                j = px.oldest_free_after(aid, i)
                if j >= 0:
                    rows.append((-state.weight(e, day), dep.id, aid, pkg, j))
    rows.sort()
    plan, done = [], set()
    for _w, did, _aid, pkg, j in rows:
        if len(plan) >= slots:
            break
        if (did, pkg) in done:
            continue
        done.add((did, pkg))
        plan.append({"deployment_id": did, "package": pkg,
                     "version": vtext(state.pindex(pkg).vers[j])})
    return plan


# ---- the default policy ------------------------------------------------------------------

def next_gap(windows, day: int) -> int:
    """Days from `day` to the next window day after it (1..7)."""
    ws = set(windows)
    for g in range(1, 8):
        if (day + g) % 7 in ws:
            return g
    return 7


def default(state, day: int, slots: int) -> list:  # pylint: disable=too-many-locals,too-many-branches
    started = time.perf_counter()
    advs = state.advisories
    cands = []          # (score, dep id, pkg, version index)
    plain = False
    for dep in state.deps.values():
        if not dep.exp or not in_window(dep, day):
            continue
        gap = next_gap(dep.windows, day) + HORIZON_EXTRA
        crit = dep.crit
        for pkg, exps in dep.exp_by_pkg.items():
            px = state.pindex(pkg)
            i = px.idx[dep.packages[pkg]]
            if not any(px.max_free[a] > i for a in exps):
                continue
            if not plain and time.perf_counter() - started > DEADLINE:
                plain = True
            if px.newest_safe > i:
                j = px.newest_safe
                closed = list(exps.values())
            else:
                j, closed = best_target(state, px, exps, i, day)
            if plain:
                score = sum(state.weight(e, day) for e in closed)
            else:
                score = 0.0
                for e in closed:
                    score += deferral(advs[e.adv], crit, e.fix_by, day, gap)
            cands.append((-score, dep.id, pkg, j))
    cands.sort()
    plan = []
    for _s, did, pkg, j in cands[:slots]:
        plan.append({"deployment_id": did, "package": pkg,
                     "version": vtext(state.pindex(pkg).vers[j])})
    return plan


def deferral(a, crit: int, due: int, day: int, gap: int) -> float:
    """Expected weight from `day` over the next `gap` days (what waiting to the next window
    costs)."""
    base = crit * a.severity
    total = 0.0
    if a.exploited is not None and a.exploited <= day:
        for s in range(gap):
            total += base * 10 * (5 if day + s > due else 1)
        return total
    q = a.likelihood / 1000.0
    age = max(0, day - a.published)
    surv = math.exp(-age / TAU)
    denom = 1 - q + q * surv
    qa = (q * surv / denom) if denom > 0 else 0.0
    for s in range(gap):
        p = qa * (1 - math.exp(-s / TAU))
        total += base * (1 + 9 * p) * (5 if day + s > due else 1)
    return total


def best_target(state, px, exps, i: int, day: int):
    """No version is outside every range: the newest of the CAP_TARGETS newest versions that
    closes the most current weight (and opens the least); else the oldest closer of the
    heaviest exposure."""
    n = len(px.vers)
    best, best_val, best_closed = -1, None, []
    others = [a for a in state.adv_by_pkg.get(state.advisories[next(iter(exps))].pkg, ())
              if a not in exps]
    weights = {a: state.weight(e, day) for a, e in exps.items()}
    tried = 0
    for j in range(n - 1, i, -1):
        if tried >= CAP_TARGETS:
            break
        tried += 1
        closed = [e for a, e in exps.items() if not px.covered(a, j)]
        if not closed:
            continue
        val = sum(weights[e.adv] for e in closed)
        opened = sum(1 for a in others if px.covered(a, j))
        key = (val, -opened)
        if best_val is None or key > best_val:
            best, best_val, best_closed = j, key, closed
    if best >= 0:
        return best, best_closed
    heavy = sorted(exps, key=lambda a: (-weights[a], a))
    for a in heavy:
        j = px.oldest_free_after(a, i)
        if j >= 0:
            return j, [e for b, e in exps.items() if not px.covered(b, j)]
    raise AssertionError("candidate without a closer")
