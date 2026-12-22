"""Patch plans. Rules 3 and 4 of §1 hold for every policy, counted in slots (stage 2, Plans):
the upgrades of one wren, heron or crane package to the same version share one slot; each
plain upgrade takes its own. The candidates are every (deployment in window and not frozen,
package) pair with an open exposure some newer, not yanked release would close; a plan stops
short of `slots` slots only when no candidate is left."""
from __future__ import annotations

import math
import os
import time

import heapq

DEADLINE = float(os.environ.get("PLAN_DEADLINE", "0.25"))   # seconds of the plan's own compute
TAU = float(os.environ.get("PLAN_TAU", "10"))               # mean days to exploitation
HORIZON_EXTRA = int(os.environ.get("PLAN_EXTRA", "0"))      # days added to the scoring window
OPENED = os.environ.get("PLAN_OPENED", "1") == "1"         # count what a target opens
MODE = os.environ.get("PLAN_MODE", "avg")                   # smith | gap | avg (experiment)


GAP_CAP = 60                                                # days looked ahead for a window


def make_plan(state, day: int, slots: int, policy: str = "default") -> list:
    if slots == 0:
        return []
    if policy == "baseline":
        return baseline(state, day, slots)
    return default(state, day, slots)


def in_window(dep, day: int) -> bool:
    return day % 7 in dep.windows and not (dep.freezes and dep.frozen(day))


def upgrade(did, pkg, px, j) -> dict:
    return {"deployment_id": did, "ecosystem": pkg[0], "package": pkg[1], "version": px.text[j]}


# ---- the starting policy (§14 with stage 2's changes), exactly ---------------------------

def baseline(state, day: int, slots: int) -> list:  # pylint: disable=too-many-locals,too-many-branches
    """Every closable open exposure in window, ranked by weight (then deployment, advisory);
    in that order, for a (deployment, package) without an upgrade yet, the oldest newer, not
    yanked version outside that advisory's ranges that keeps the plan within `slots` slots;
    an exposure no such version closes is passed over and the walk goes on to the end."""
    rows = []
    advs = state.advisories
    for dep in state.deps.values():
        if not dep.exp or not in_window(dep, day):
            continue
        crit = dep.crit
        for pkg, exps in dep.exp_by_pkg.items():
            px = state.pindex(pkg)
            i = px.idx[dep.packages[pkg][0]]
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
    used = 0
    groups: dict = {}            # pkg -> sorted indices already holding a shared slot
    for _w, did, aid, pkg, i in rows:
        if (did, pkg) in done:
            continue
        shared = pkg[0] != "plain"
        if used >= slots and not (shared and groups.get(pkg)):
            continue
        px = state.pindex(pkg)
        j = px.oldest_free_after(aid, i)
        if used >= slots:
            # only a version whose slot the plan already holds: the oldest that closes it
            j = -1
            for g in groups[pkg]:
                if g > i and not px.covered(aid, g):
                    j = g
                    break
            if j < 0:
                continue
        elif shared:
            if j not in groups.get(pkg, ()):
                used += 1
                groups.setdefault(pkg, []).append(j)
                groups[pkg].sort()
        else:
            used += 1
        done.add((did, pkg))
        plan.append(upgrade(did, pkg, px, j))
    return plan


# ---- the default policy ------------------------------------------------------------------

def next_gap(dep, day: int) -> int:
    """Days from `day` to the next day after it the deployment may be upgraded."""
    ws = dep.windows
    for g in range(1, GAP_CAP + 1):
        d = day + g
        if d % 7 in ws and not (dep.freezes and dep.frozen(d)):
            return g
    return GAP_CAP


class Pair:  # pylint: disable=too-few-public-methods
    __slots__ = ("did", "pkg", "px", "i", "exps", "crit", "gap", "own")

    def __init__(self, did, pkg, px, i, exps, crit, gap, own):
        self.did, self.pkg, self.px, self.i, self.exps = did, pkg, px, i, exps
        self.crit, self.gap, self.own = crit, gap, own


def default(state, day: int, slots: int):  # pylint: disable=too-many-locals,too-many-branches,too-many-statements
    """Every closable pair in window, each with the version that leaves the least weight
    covering it; a pair is worth the expected weight of what it closes over the days to its
    next chance (less what the version would open), per day. Shared-slot packages are planned
    as groups (one version, many deployments) worth the sum of their members. Groups and plain
    pairs are taken by worth until the slots are used; then deployments that gain from a
    version whose slot the plan already holds join it. Past the plan's own time guard, worth
    is today's weight and pairs keep their own version."""
    started = time.perf_counter()
    advs = state.advisories
    prefix: dict = {}
    plain = [False]

    def late():
        if not plain[0] and time.perf_counter() - started > DEADLINE:
            plain[0] = True
        return plain[0]

    def value(p, j):
        """Worth of moving pair p to index j."""
        cov = p.px.covering(j)
        exps = p.exps
        score = 0.0
        closed = False
        if plain[0]:
            for aid, e in exps.items():
                if aid not in cov:
                    closed = True
                    score += state.weight(e, day)
            return score, closed
        gap = p.gap
        for aid, e in exps.items():
            if aid in cov:
                continue
            closed = True
            a = advs[aid]
            pre = prefix.get(aid)
            if pre is None or len(pre) <= gap:
                pre = prefix[aid] = factors(a, day, max(8, gap) + HORIZON_EXTRA)
            total = pre[gap]
            late_from = e.fix_by - day + 1
            if late_from < gap:
                total += 4 * (total - pre[max(0, late_from)])
            score += p.crit * a.severity * total
        if OPENED:
            for aid in cov:
                if aid not in exps:
                    a = advs[aid]
                    pre = prefix.get(aid)
                    if pre is None or len(pre) <= gap:
                        pre = prefix[aid] = factors(a, day, max(8, gap) + HORIZON_EXTRA)
                    score -= p.crit * a.severity * pre[gap]
        if MODE == "avg":
            score /= gap
        return score, closed

    pairs = []
    by_pkg: dict = {}
    for dep in state.deps.values():
        if not dep.exp or not in_window(dep, day):
            continue
        gap = (1 if MODE == "smith" else next_gap(dep, day)) + HORIZON_EXTRA
        for pkg, exps in dep.exp_by_pkg.items():
            px = state.pindex(pkg)
            i = px.idx[dep.packages[pkg][0]]
            hit = px.target(i, exps, state)
            if hit is None:
                continue
            p = Pair(dep.id, pkg, px, i, exps, dep.crit, gap, hit[0])
            pairs.append(p)
            by_pkg.setdefault(pkg, []).append(p)
    if not pairs:
        return []

    # units: (pkg, j) groups for shared-slot packages, single pairs for plain
    vals: dict = {}              # (id(pair), j) -> worth
    units = []                   # [neg worth, tiebreak, pkg, j, members or pair]
    for pkg, ps in by_pkg.items():
        if pkg[0] == "plain":
            for p in ps:
                late()
                v = value(p, p.own)[0]
                units.append([-v, (p.did, pkg), pkg, p.own, [p]])
            continue
        js = sorted({p.own for p in ps})
        cross = len(js) > 1 and not late()
        for j in js:
            members = []
            total = 0.0
            for p in ps:
                if p.i >= j:
                    continue
                if p.own != j and not cross:
                    continue
                v, closed = value(p, j)
                if not closed:
                    continue
                if p.own == j or v > 0:
                    vals[(id(p), j)] = v
                    members.append(p)
                    total += max(v, 0.0) if p.own != j else v
            if members:
                units.append([-total, ("", pkg, j), pkg, j, members])
    heapq.heapify(units)
    plan = []
    taken: set = set()
    held: dict = {}              # pkg -> indices holding a slot
    used = 0
    while units and used < slots:
        u = heapq.heappop(units)
        pkg, j, members = u[2], u[3], u[4]
        live = [p for p in members if (p.did, pkg) not in taken]
        if not live:
            continue
        if len(live) != len(members):
            total = 0.0
            for p in live:
                v = vals.get((id(p), j))
                if v is None:
                    v = value(p, j)[0]
                total += max(v, 0.0) if p.own != j else v
            u[0], u[4] = -total, live
            if units and u[0] > units[0][0]:
                heapq.heappush(units, u)
                continue
        used += 1
        held.setdefault(pkg, set()).add(j)
        for p in live:
            taken.add((p.did, pkg))
            plan.append(upgrade(p.did, pkg, p.px, j))
    # free joins: a deployment gains from a version whose slot is already held
    for pkg, js in held.items():
        if pkg[0] == "plain":
            continue
        for p in by_pkg[pkg]:
            if (p.did, pkg) in taken:
                continue
            best, best_j = 0.0, -1
            for j in js:
                if j > p.i:
                    v = vals.get((id(p), j))
                    if v is None:
                        v, closed = value(p, j)
                        if not closed:
                            continue
                    if v > best:
                        best, best_j = v, j
            if best_j >= 0:
                taken.add((p.did, pkg))
                plan.append(upgrade(p.did, pkg, p.px, best_j))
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
