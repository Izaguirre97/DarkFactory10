"""Patch plans. Rules 3 and 4 of §1 hold for every policy: the candidate set is every
(deployment in window, package) pair with an open exposure some newer release would close,
and a plan takes min(slots, candidates) of them, one upgrade each."""
from __future__ import annotations

import math
import os
import time

from core import vtext

DEADLINE = float(os.environ.get("PLAN_DEADLINE", "0.25"))   # seconds of the plan's own compute
CAP_TARGETS = 64                                            # versions tried per pair
TAU = float(os.environ.get("PLAN_TAU", "10"))               # mean days to exploitation
HORIZON_EXTRA = int(os.environ.get("PLAN_EXTRA", "0"))      # days added to the deferral window
MODE = os.environ.get("PLAN_MODE", "gap")                   # gap | look | smith (experiments)
HORIZON = int(os.environ.get("PLAN_HORIZON", "14"))         # days the lookahead schedules


def make_plan(state, day: int, slots: int, policy: str = "default") -> list:
    if slots == 0:
        return []
    if policy == "baseline":
        return baseline(state, day, slots)
    if MODE == "look":
        return lookahead(state, day, slots)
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
    prefix: dict = {}       # advisory id -> prefix sums of its expected factor per day
    memo: dict = {}         # (package index, version index, advisories) -> target index
    cands = []              # (score, dep id, pkg, version index)
    plain = False
    for dep in state.deps.values():
        if not dep.exp or not in_window(dep, day):
            continue
        gap = (1 if MODE == "smith" else next_gap(dep.windows, day)) + HORIZON_EXTRA
        crit = dep.crit
        for pkg, exps in dep.exp_by_pkg.items():
            px = state.pindex(pkg)
            i = px.idx[dep.packages[pkg]]
            mf = px.max_free
            if not any(mf[a] > i for a in exps):
                continue
            if not plain and time.perf_counter() - started > DEADLINE:
                plain = True
            if px.newest_safe > i:
                j = px.newest_safe
                closed = exps.values()
            elif plain:
                j, closed = quick_target(state, px, exps, i, day)
            else:
                j, closed = best_target(state, px, exps, i, day, memo)
            score = 0.0
            if plain:
                for e in closed:
                    score += state.weight(e, day)
            else:
                for e in closed:
                    a = advs[e.adv]
                    pre = prefix.get(e.adv)
                    if pre is None:
                        pre = prefix[e.adv] = factors(a, day, 7 + HORIZON_EXTRA)
                    total = pre[gap]
                    late_from = e.fix_by - day + 1      # first s with day + s > fix_by
                    if late_from < gap:
                        total += 4 * (total - pre[max(0, late_from)])
                    score += crit * a.severity * total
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


def best_target(state, px, exps, i: int, day: int, memo: dict | None = None):
    """No version is outside every range: among the CAP_TARGETS newest versions, the one
    that closes the most weight (severity x exploit factor) and opens the fewest; else the
    oldest closer of the heaviest exposure. Every deployment on the same version with the same
    advisories gets the same target, so it is computed once per plan (memo)."""
    key = (px, i, tuple(sorted(exps)))
    if memo is not None and key in memo:
        j = memo[key]
        return j, [e for a, e in exps.items() if not px.covered(a, j)]
    j = _best_index(state, px, exps, i, day)
    if memo is not None:
        memo[key] = j
    return j, [e for a, e in exps.items() if not px.covered(a, j)]


def _best_index(state, px, exps, i: int, day: int) -> int:
    advs = state.advisories
    n = len(px.vers)
    pkg = advs[next(iter(exps))].pkg
    others = [a for a in state.adv_by_pkg.get(pkg, ()) if a not in exps]
    weights = {}
    for a in exps:
        adv = advs[a]
        weights[a] = adv.severity * (10 if adv.exploited is not None and adv.exploited <= day
                                     else 1)
    best, best_val = -1, None
    tried = 0
    for j in range(n - 1, i, -1):
        if tried >= CAP_TARGETS:
            break
        tried += 1
        val = 0
        for a in exps:
            if not px.covered(a, j):
                val += weights[a]
        if not val:
            continue
        opened = sum(1 for a in others if px.covered(a, j))
        k = (val, -opened)
        if best_val is None or k > best_val:
            best, best_val = j, k
    if best >= 0:
        return best
    for a in sorted(exps, key=lambda a: (-weights[a], a)):
        j = px.oldest_free_after(a, i)
        if j >= 0:
            return j
    raise AssertionError("candidate without a closer")


def quick_target(state, px, exps, i: int, day: int):
    """Past the deadline: the oldest closer of the heaviest closable exposure (O(exposures))."""
    best = None
    for a, e in exps.items():
        w = state.weight(e, day)
        if px.max_free[a] > i and (best is None or (w, a) > best[0]):
            best = ((w, a), a)
    j = px.oldest_free_after(best[1], i)
    return j, [e for b, e in exps.items() if not px.covered(b, j)]


def cost_until(advs, prefix, closed, crit: int, day: int, d: int, length: int) -> float:
    """Expected weight of `closed` over days day .. day + d - 1."""
    total = 0.0
    for e in closed:
        a = advs[e.adv]
        pre = prefix.get(e.adv)
        if pre is None:
            pre = prefix[e.adv] = factors(a, day, length)
        t = pre[d]
        late_from = e.fix_by - day + 1
        if late_from < d:
            t += 4 * (t - pre[max(0, late_from)])
        total += crit * a.severity * t
    return total


def lookahead(state, day: int, slots: int) -> list:  # pylint: disable=too-many-locals,too-many-branches
    """Rank today's candidates by what waiting would cost, where the wait is the day a greedy
    schedule of every closable pair (heaviest first, earliest window day with a slot left)
    over the next HORIZON days would give it if it is not done today."""
    started = time.perf_counter()
    advs = state.advisories
    prefix: dict = {}
    memo: dict = {}
    length = HORIZON + 2
    jobs = []           # (-rate, dep id, pkg, j, closed, today?, windows, crit)
    for dep in state.deps.values():
        if not dep.exp:
            continue
        today = in_window(dep, day)
        for pkg, exps in dep.exp_by_pkg.items():
            px = state.pindex(pkg)
            i = px.idx[dep.packages[pkg]]
            mf = px.max_free
            if not any(mf[a] > i for a in exps):
                continue
            if px.newest_safe > i:
                j, closed = px.newest_safe, list(exps.values())
            elif today and time.perf_counter() - started < DEADLINE:
                j, closed = best_target(state, px, exps, i, day, memo)
            else:
                j, closed = quick_target(state, px, exps, i, day)
            rate = cost_until(advs, prefix, closed, dep.crit, day, 1, length)
            jobs.append((-rate, dep.id, pkg, j, closed, today, dep.windows, dep.crit))
    jobs.sort(key=lambda r: (r[0], r[1], r[2]))
    # capacity of the coming days: the slots of the same weekday a week before, else today's
    cap = [0] * (HORIZON + 1)
    for t in range(1, HORIZON + 1):
        prev = state.plans.get(day + t - 7)
        cap[t] = prev["slots"] if prev is not None else slots
    when = {}
    for job in jobs:
        ws = job[6]
        got = HORIZON + 1
        for t in range(1, HORIZON + 1):
            if cap[t] > 0 and (day + t) % 7 in ws:
                cap[t] -= 1
                got = t
                break
        if job[5]:
            when[(job[1], job[2])] = got
    cands = []
    plain = False
    for job in jobs:
        if not job[5]:
            continue
        if not plain and time.perf_counter() - started > DEADLINE:
            plain = True
        if plain:
            score = -job[0]
        else:
            score = cost_until(advs, prefix, job[4], job[7], day, when[(job[1], job[2])], length)
        cands.append((-score, job[1], job[2], job[3]))
    cands.sort()
    return [{"deployment_id": did, "package": pkg, "version": vtext(state.pindex(pkg).vers[j])}
            for _s, did, pkg, j in cands[:slots]]
