"""Patch plans. Rules 3 and 4 of §1 hold for every policy: the candidate set is every
(deployment in window, package) pair with an open exposure some newer release would close,
and a plan takes min(slots, candidates) of them, one upgrade each."""
from __future__ import annotations

import math
import os
import time

from core import vtext

DEADLINE = float(os.environ.get("PLAN_DEADLINE", "0.25"))   # seconds of the plan's own compute
TAU = float(os.environ.get("PLAN_TAU", "10"))               # mean days to exploitation
HORIZON_EXTRA = int(os.environ.get("PLAN_EXTRA", "0"))      # days added to the scoring window
OPENED = os.environ.get("PLAN_OPENED", "1") == "1"         # count what a target opens
MODE = os.environ.get("PLAN_MODE", "avg")                   # smith | gap | avg (experiment)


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
    """Every closable open exposure in window, ranked by weight (then deployment, advisory);
    in that order, one upgrade per (deployment, package) to the oldest newer version outside
    that advisory's ranges. Targets are found only for the rows taken."""
    rows = []
    advs = state.advisories
    for dep in state.deps.values():
        if not dep.exp or not in_window(dep, day):
            continue
        crit = dep.crit
        for pkg, exps in dep.exp_by_pkg.items():
            px = state.pindex(pkg)
            i = px.idx[dep.packages[pkg]]
            mf = px.max_free
            for aid, e in exps.items():
                if mf[aid] > i:
                    a = advs[aid]
                    w = crit * a.severity
                    if a.exploited is not None and a.exploited <= day:
                        w *= 10
                    if day > e.fix_by:
                        w *= 5
                    rows.append((-w, dep.id, aid, pkg, i))
    rows.sort()
    plan, done = [], set()
    for _w, did, aid, pkg, i in rows:
        if len(plan) >= slots:
            break
        if (did, pkg) in done:
            continue
        done.add((did, pkg))
        px = state.pindex(pkg)
        plan.append({"deployment_id": did, "package": pkg,
                     "version": vtext(px.vers[px.oldest_free_after(aid, i)])})
    return plan


# ---- the default policy ------------------------------------------------------------------

def next_gap(windows, day: int) -> int:
    """Days from `day` to the next window day after it (1..7)."""
    ws = set(windows)
    for g in range(1, 8):
        if (day + g) % 7 in ws:
            return g
    return 7


def default(state, day: int, slots: int) -> list:  # pylint: disable=too-many-locals
    """Every closable pair in window, each to the version that leaves the least weight covering
    it; ranked by the expected weight of what it closes over the next days. Past the plan's
    own time guard, the rest are ranked by today's weight."""
    started = time.perf_counter()
    advs = state.advisories
    prefix: dict = {}       # advisory id -> prefix sums of its expected factor per day
    cands = []              # (score, dep id, pkg, version index)
    plain = False
    for dep in state.deps.values():
        if not dep.exp or not in_window(dep, day):
            continue
        gap = (1 if MODE == "smith" else next_gap(dep.windows, day)) + HORIZON_EXTRA
        crit = dep.crit
        for pkg, exps in dep.exp_by_pkg.items():
            px = state.pindex(pkg)
            hit = px.target(px.idx[dep.packages[pkg]], exps, state)
            if hit is None:
                continue
            j, closed, opened = hit
            if not plain and time.perf_counter() - started > DEADLINE:
                plain = True
            score = 0.0
            if plain:
                for aid in closed:
                    score += state.weight(exps[aid], day)
            else:
                for aid in closed:
                    e = exps[aid]
                    a = advs[aid]
                    pre = prefix.get(aid)
                    if pre is None:
                        pre = prefix[aid] = factors(a, day, 8 + HORIZON_EXTRA)
                    total = pre[gap]
                    late_from = e.fix_by - day + 1      # first s with day + s > fix_by
                    if late_from < gap:
                        total += 4 * (total - pre[max(0, late_from)])
                    score += crit * a.severity * total
            if OPENED and not plain:
                for aid in opened:      # exposures the upgrade would open, from today
                    a = advs[aid]
                    pre = prefix.get(aid)
                    if pre is None:
                        pre = prefix[aid] = factors(a, day, 8 + HORIZON_EXTRA)
                    score -= crit * a.severity * pre[gap]
            if MODE == "avg":
                score /= gap
            cands.append((-score, dep.id, pkg, j))
    cands.sort()
    plan = []
    for _s, did, pkg, j in cands[:slots]:
        plan.append({"deployment_id": did, "package": pkg,
                     "version": vtext(state.pindex(pkg).vers[j])})
    return plan


def factors(a, day: int, length: int) -> list:
    """Prefix sums P[s] = sum over t < s of the expected exploit factor on day + t."""
    out = [0.0]
    if a.exploited is not None and a.exploited <= day:
        for _ in range(length):
            out.append(out[-1] + 10.0)
        return out
    q = a.likelihood / 1000.0
    surv = math.exp(-max(0, day - a.published) / TAU)
    denom = 1 - q + q * surv
    qa = (q * surv / denom) if denom > 0 else 0.0
    for t in range(length):
        out.append(out[-1] + 1 + 9 * qa * (1 - math.exp(-t / TAU)))
    return out
