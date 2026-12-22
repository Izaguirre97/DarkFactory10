"""Patch plans. Rules 3 and 4 of §1 hold for every policy, counted in slots (stage 2, Plans):
the upgrades of one wren, heron or crane package to the same version share one slot; each
plain upgrade takes its own. Stage 3: after a deployment's upgrades are carried out together,
every requirement of and on an upgraded package holds, and a plan takes fewer than `slots`
slots only when no set of upgrades of one deployment that rule 3 allows would close an open
exposure."""
from __future__ import annotations

import bisect
import heapq
import math
import os
import threading
import time

DEADLINE = float(os.environ.get("PLAN_DEADLINE", "0.25"))   # seconds of the plan's own compute
TAU = float(os.environ.get("PLAN_TAU", "10"))               # mean days to exploitation
HORIZON_EXTRA = int(os.environ.get("PLAN_EXTRA", "0"))      # days added to the scoring window
OPENED = os.environ.get("PLAN_OPENED", "1") == "1"         # count what a target opens
MODE = os.environ.get("PLAN_MODE", "avg")                   # smith | gap | avg (experiment)
SETS = os.environ.get("PLAN_SETS", "1") == "1"             # value requirement sets as units

GAP_CAP = 60                                                # days looked ahead for a window
SEARCH_CAP = 4000                                           # sets tried per search (rule 4)
VALUE_CAP = 300                                             # sets tried per search (valuing)
STOP = float(os.environ.get("PLAN_STOP", "0.7"))            # seconds after which rule 4 stops

# The guards count from the request's arrival (set by the server for each request), so the time a
# plan waits for the state behind other requests counts too: the guard does not depend on the load.
ARRIVAL = threading.local()


def clock_start() -> float:
    now = time.perf_counter()
    t = getattr(ARRIVAL, "t", None)
    return t if t is not None and t <= now else now


def make_plan(state, day: int, slots: int, policy: str = "default") -> list:
    if slots == 0:
        return []
    if policy == "baseline":
        return baseline(state, day, slots)
    return default(state, day, slots)


def req_bounds(state) -> dict:
    """pkg -> sorted bounds of every range some release places on it; kept on the state until
    a release is added."""
    n = sum(len(r) for r in state.releases.values())
    got = getattr(state, "_req_bounds", None)
    if got is None or got[0] != n:
        acc: dict = {}
        for rels in state.releases.values():
            for r in rels.values():
                for d, lo, hi in r[3]:
                    b = acc.setdefault(d, set())
                    if lo is not None:
                        b.add(lo)
                    if hi is not None:
                        b.add(hi)
        got = (n, {d: sorted(b) for d, b in acc.items()})
        state._req_bounds = got  # pylint: disable=protected-access
    return got[1]


def in_window(dep, day: int) -> bool:
    return day % 7 in dep.windows and not (dep.freezes and dep.frozen(day))


def inr(k, lo, hi) -> bool:
    return (lo is None or k >= lo) and (hi is None or k < hi)


class Plan:
    """A plan being built: its upgrades, the slots they take, and each deployment's versions
    after them, with the requirements on each of its packages (rule 3)."""

    def __init__(self, state, slots: int):
        self.state, self.slots = state, slots
        self.used = 0
        self.groups: dict = {}        # shared-slot pkg -> indices holding a slot
        self.ggen = 0                 # count of slots taken by shared groups
        self.moved: dict = {}         # did -> {pkg: index}
        self._rev: dict = {}          # did -> {pkg: [(holder, lo, hi)]} on post-plan versions
        self.gen: dict = {}           # did -> count of its upgrades
        self.out: list = []
        self._px: dict = {}
        self.fresh: list = []         # shared slots taken since last drained: (pkg, index)
        self._cls: dict = {}          # (pkg, index) -> what rule 3 and the plan see of that version

    def px(self, pkg):
        got = self._px.get(pkg)
        if got is None:
            got = self._px[pkg] = self.state.pindex(pkg)
        return got

    def reqs(self, pkg, key):
        return self.state.releases[pkg][key][3]

    def key(self, dep, pkg):
        m = self.moved.get(dep.id)
        if m and pkg in m:
            return self.px(pkg).vers[m[pkg]]
        return dep.packages[pkg][0]

    def rev(self, dep) -> dict:
        got = self._rev.get(dep.id)
        if got is None:
            got = {}
            for h in dep.packages:
                for d, lo, hi in self.reqs(h, self.key(dep, h)):
                    got.setdefault(d, []).append((h, lo, hi))
            self._rev[dep.id] = got
        return got

    def done(self, dep, pkg) -> bool:
        m = self.moved.get(dep.id)
        return bool(m) and pkg in m

    def cost(self, pkg, j) -> int:
        if pkg[0] == "plain":
            return 1
        g = self.groups.get(pkg)
        return 0 if g and j in g else 1

    def fits(self, dep, pkg, j) -> bool:
        """Rule 3 for one more upgrade of dep: pkg to index j (requirements only)."""
        k = self.px(pkg).vers[j]
        run = dep.packages
        for d, lo, hi in self.reqs(pkg, k):
            if d not in run or not inr(self.key(dep, d), lo, hi):
                return False
        for _h, lo, hi in self.rev(dep).get(pkg, ()):
            if not inr(k, lo, hi):
                return False
        return True

    def add(self, dep, pkg, j):
        c = self.cost(pkg, j)
        self.used += c
        if pkg[0] != "plain" and c:
            self.groups.setdefault(pkg, set()).add(j)
            self.ggen += 1
            self.fresh.append((pkg, j))
        self.moved.setdefault(dep.id, {})[pkg] = j
        self._rev.pop(dep.id, None)
        self.gen[dep.id] = self.gen.get(dep.id, 0) + 1
        self.out.append({"deployment_id": dep.id, "ecosystem": pkg[0], "package": pkg[1],
                         "version": self.px(pkg).text[j]})

    # ---- sets of upgrades of one deployment ----
    def newer(self, dep, pkg):
        px = self.px(pkg)
        i = px.idx[dep.packages[pkg][0]]
        ys = px.yset
        return [k for k in range(i + 1, len(px.vers)) if k not in ys]

    def reps(self, pkg, ks: list) -> list:
        """The oldest of each group of versions in `ks` that rule 3 and the plan cannot tell
        apart: the same requirements, inside the same ranges that any release places on pkg
        (the same number of those ranges' bounds at or below them), covered by the same
        advisories, and taking a slot or not alike. A set valid with one of a group is valid
        with its oldest, so a search tries one of each."""
        if len(ks) < 2:
            return ks
        px = self.px(pkg)
        seen, out = set(), []
        for k in ks:
            g = self._cls.get((pkg, k))
            if g is None:
                v = px.vers[k]
                bounds = req_bounds(self.state).get(pkg, ())
                g = self._cls[(pkg, k)] = (self.reqs(pkg, v), bisect.bisect_right(bounds, v),
                                           frozenset(px.covering(k)))
            g = (g, self.cost(pkg, k))
            if g not in seen:
                seen.add(g)
                out.append(k)
        return out

    def skey(self, dep, ch: dict, q, k, base=None):
        """What a partial set leaves for the search: the packages it moves, each version's cell
        among the bounds of every range on its package (what any holder's range sees), its
        covering advisories and slot cost, and per package it does not move the one interval
        its moved packages' requirements leave (a requirement every version meets leaves
        none). Partial sets alike in all of it extend the same ways, so a level keeps one of
        them: the oldest package by package. Built from the key of `ch` without q (`base`),
        with q moved to index k: (moved entries, {unmoved package: interval}, hashable key)."""
        moved, cons = (frozenset(), {}) if base is None else (base[0], base[1])
        px = self.px(q)
        v = px.vers[k]
        moved = moved | {(q, bisect.bisect_right(req_bounds(self.state).get(q, ()), v),
                          self.cost(q, k), frozenset(px.covering(k)))}
        cons = dict(cons)
        cons.pop(q, None)                 # q moves: what others required of it is settled now
        for d, lo, hi in self.reqs(q, v):
            if d in ch:
                continue
            if lo is None and hi is None and d in dep.packages:
                continue
            c = cons.get(d)
            if c is None:
                cons[d] = (lo, hi)
            else:
                clo, chi = c
                cons[d] = (lo if clo is None or (lo is not None and lo > clo) else clo,
                           hi if chi is None or (hi is not None and hi < chi) else chi)
        return moved, cons, (moved, frozenset(cons.items()))

    def problem(self, dep, ch: dict):
        """The first requirement of or on a package of `ch` ({pkg: index}) that would not hold
        with dep's plan and ch carried out, as (holder, required, lo, hi), or None."""
        run = dep.packages

        def post(q):
            j = ch.get(q)
            return self.px(q).vers[j] if j is not None else self.key(dep, q)
        for c in sorted(ch):
            for d, lo, hi in self.reqs(c, self.px(c).vers[ch[c]]):
                if d not in run or not inr(post(d), lo, hi):
                    return c, d, lo, hi
        rv = self.rev(dep)
        for d in sorted(ch):
            k = self.px(d).vers[ch[d]]
            for h, lo, hi in rv.get(d, ()):
                if h not in ch and not inr(k, lo, hi):
                    return h, d, lo, hi
        return None

    def ch_cost(self, ch: dict) -> int:
        return sum(self.cost(p, j) for p, j in ch.items())

    def sets(self, dep, pkg, targets, cap: int, max_size: int | None = None) -> list:
        """Every set with the fewest upgrades of dep, moving pkg to one of `targets`, that rule 3
        lets join the plan together (within slots), or []. Breadth first over the sets that mend
        the first broken requirement (move the required package into the range, or the holder
        to any newer release), each package once: every valid set is reached that way."""
        room = self.slots - self.used
        level = [({pkg: j}, self.skey(dep, {pkg: j}, pkg, j)) for j in targets]
        seen = {st[2] for _c, st in level}
        tried = 0
        # a set moves each package of the deployment at most once: no size cap below that
        for _size in range(len(dep.packages) if max_size is None else max_size):
            valid, nxt = [], {}
            for ch, st in level:
                if self.ch_cost(ch) > room:
                    continue
                pr = self.problem(dep, ch)
                if pr is None:
                    valid.append(ch)
                    continue
                if valid or tried > cap:
                    continue
                h, d, lo, hi = pr
                opts = []
                if d in dep.packages and d not in ch and not self.done(dep, d):
                    pxd = self.px(d)
                    opts += [(d, k) for k in self.reps(d, [k for k in self.newer(dep, d)
                                                           if inr(pxd.vers[k], lo, hi)])]
                if h not in ch and not self.done(dep, h):
                    opts += [(h, k) for k in self.reps(h, self.newer(dep, h))]
                for q, k in opts:
                    n = dict(ch)
                    n[q] = k
                    nst = self.skey(dep, n, q, k, st)
                    f = nst[2]
                    if f in seen:
                        continue
                    old = nxt.get(f)
                    if old is None:
                        tried += 1
                        nxt[f] = (n, nst)
                    elif sorted(n.items()) < sorted(old[0].items()):
                        nxt[f] = (n, nst)   # alike: keep the oldest package by package
            if valid:
                return valid
            if not nxt:
                return []
            seen.update(nxt)
            level = list(nxt.values())
        return []

    def add_set(self, dep, ch: dict):
        for q in sorted(ch):
            self.add(dep, q, ch[q])


def closing(px, aid, i) -> list:
    """Indices newer than i, not yanked and outside every range of advisory aid, oldest first."""
    out = []
    j = i + 1
    n = len(px.vers)
    for lo, hi in px.fcov[aid]:
        if hi <= j:
            continue
        if lo > j:
            out.extend(range(j, min(lo, n)))
        j = max(j, hi)
        if j >= n:
            break
    if j < n:
        out.extend(range(j, n))
    return out


def rows_of(state, day: int) -> list:
    """Each open exposure in window that a newer release would close: (-weight, deployment,
    advisory, package, running index), ranked as §14."""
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
    return rows


# ---- the starting policy (§14 with stage 2's and stage 3's changes), exactly ----------------

def baseline(state, day: int, slots: int) -> list:  # pylint: disable=too-many-locals,too-many-branches,too-many-statements
    """Walk the ranked list: for a (deployment, package) without an upgrade yet, the oldest
    newer, not yanked version outside that advisory's ranges that rule 3 allows (requirements,
    slots); otherwise passed over. A walk that added an upgrade is walked again; a walk that
    added nothing adds, for the first exposure that a set of upgrades of its deployment would
    close, such a set with the fewest upgrades (the oldest versions, package by package), and
    walks again. Walks again only re-try the entries whose deployment, or whose package's
    shared slots, changed since they last failed: any other entry fails again the same way."""
    rows = rows_of(state, day)
    if not rows:
        return []
    plan = Plan(state, slots)
    deps = state.deps
    by_dep: dict = {}
    by_pkg: dict = {}
    for k, (_w, did, _aid, pkg, _i) in enumerate(rows):
        by_dep.setdefault(did, []).append(k)
        if pkg[0] != "plain":
            by_pkg.setdefault(pkg, []).append(k)
    n = len(rows)
    cur = list(range(n))           # entries to evaluate in this walk (a heap of list positions)
    in_cur = [True] * n
    nxt: list = []
    in_nxt = [False] * n
    pos = [-1]

    def dirty(ks):
        for k in ks:
            if k > pos[0]:
                if not in_cur[k]:
                    in_cur[k] = True
                    heapq.heappush(cur, k)
            elif not in_nxt[k]:
                in_nxt[k] = True
                nxt.append(k)

    def added(dep):
        dirty(by_dep[dep.id])
        for q, _j in plan.fresh:
            dirty(by_pkg.get(q, ()))
        plan.fresh.clear()

    def walk_one(k) -> bool:
        _w, did, aid, pkg, i = rows[k]
        dep = deps[did]
        if plan.done(dep, pkg):
            return False
        px = plan.px(pkg)
        room = plan.slots - plan.used
        for j in closing(px, aid, i):
            if plan.cost(pkg, j) > room:
                continue
            if plan.fits(dep, pkg, j):
                plan.add(dep, pkg, j)
                added(dep)
                return True
        return False

    neg: dict = {}                  # entry -> (deployment's upgrades, shared slots) it had no set at
    while True:
        any_added = False
        while cur:
            k = heapq.heappop(cur)
            in_cur[k] = False
            pos[0] = k
            if walk_one(k):
                any_added = True
        if any_added:
            cur, nxt = nxt, []
            heapq.heapify(cur)
            for k in cur:
                in_cur[k] = True
                in_nxt[k] = False
            pos[0] = -1
            continue
        # a walk that added nothing: the first exposure some set of its deployment closes
        pos[0] = -1
        found = False
        for k in range(n):
            _w, did, aid, pkg, i = rows[k]
            dep = deps[did]
            if plan.done(dep, pkg):
                continue
            stamp = (plan.gen.get(did, 0), plan.ggen)
            if neg.get(k) == stamp:
                continue
            px = plan.px(pkg)
            got = plan.sets(dep, pkg, closing(px, aid, i), SEARCH_CAP)
            if not got:
                neg[k] = stamp
                continue
            best = min(got, key=lambda ch: tuple((q, plan.px(q).vers[ch[q]]) for q in sorted(ch)))
            plan.add_set(dep, best)
            added(dep)
            found = True
            break
        if not found:
            break
        for k in nxt:
            in_nxt[k] = False
            if not in_cur[k]:
                in_cur[k] = True
                heapq.heappush(cur, k)
        nxt = []
    return plan.out


def complete(plan, state, day: int, stop_at: float | None = None):
    """Rule 4 (stage 3): add a set of upgrades of one deployment that rule 3 allows, that fits in
    the slots left (a set of versions the plan holds takes none) and that closes an open
    exposure, until none is left. Searched per (deployment,
    package) over every version that closes one of its open exposures; deployments that run the
    same versions after the plan share one search (cached on their versions, the slots held and
    the room left). Past `stop_at` (the plan's own guard) the completion ends."""
    deps = state.deps
    todo = []
    union: dict = {}                 # (package, running index, advisories) -> closing versions:
    #                                  deployments that run the same version share them
    for dep in deps.values():
        if not dep.exp or not in_window(dep, day):
            continue
        if stop_at is not None and time.perf_counter() > stop_at:
            break
        for pkg, exps in dep.exp_by_pkg.items():
            if plan.done(dep, pkg):
                continue
            px = plan.px(pkg)
            i = px.idx[dep.packages[pkg][0]]
            mf = px.max_free
            ak = (pkg, i, frozenset(aid for aid in exps if mf[aid] > i))
            tg = union.get(ak)
            if tg is None:
                acc = set()
                for aid in ak[2]:
                    acc.update(closing(px, aid, i))
                tg = union[ak] = tuple(sorted(acc))
            if tg:
                todo.append((dep, pkg, tg))
    sigs: dict = {}                  # did -> (its upgrades, versions after the plan)
    found: dict = {}                 # (versions, pkg, targets) -> (slots held, room, set or None)

    sig_ids: dict = {}               # versions after the plan -> a number shared by equal ones

    def sig(dep):
        g = plan.gen.get(dep.id, 0)
        got = sigs.get(dep.id)
        if got is None or got[0] != g:
            # the versions after the plan and which packages the plan already moves: a package
            # the plan moves cannot move again, so equal versions alone do not make equal searches
            vs = tuple((q, plan.key(dep, q), plan.done(dep, q)) for q in sorted(dep.packages))
            got = (g, sig_ids.setdefault(vs, len(sig_ids)))
            sigs[dep.id] = got
        return got[1]
    # once the slots are taken, a set whose versions the plan already holds still joins (no slot)
    while True:
        progress = False
        for dep, pkg, targets in todo:
            if stop_at is not None and time.perf_counter() > stop_at:
                return
            if plan.done(dep, pkg):
                continue
            room = plan.slots - plan.used
            ck = (sig(dep), pkg, targets)
            hit = found.get(ck)
            if hit is not None and hit[0] == plan.ggen and (
                    (hit[2] is None and room <= hit[1]) or
                    (hit[2] is not None and plan.ch_cost(hit[2]) <= room)):
                ch = hit[2]
            else:
                ch = None
                for j in targets:
                    if plan.cost(pkg, j) <= room and plan.fits(dep, pkg, j):
                        ch = {pkg: j}
                        break
                if ch is None:
                    got = plan.sets(dep, pkg, list(targets), SEARCH_CAP)
                    if got:
                        ch = min(got, key=lambda c: (plan.ch_cost(c), sorted(c.items())))
                found[ck] = (plan.ggen, room, ch)
            if ch is None or any(plan.done(dep, q) for q in ch):
                continue
            plan.add_set(dep, ch)
            progress = True
        if not progress:
            break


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


class Unit:  # pylint: disable=too-few-public-methods
    """Upgrades taken together: one version of a package (or one requirement set) on every
    member deployment. Shared-slot versions cost one slot for all members; plain ones each."""
    __slots__ = ("sig", "members", "vals", "stamp", "tie")

    def __init__(self, sig, tie):
        self.sig, self.tie = sig, tie
        self.members: list = []       # (pair, {pkg: index})
        self.vals: dict = {}          # id(pair) -> worth (own target: as is; other: if > 0)
        self.stamp = 0


def default(state, day: int, slots: int):  # pylint: disable=too-many-locals,too-many-branches,too-many-statements
    """Every closable pair in window, each with the version that leaves the least weight
    covering it; a pair is worth the expected weight of what it closes over the days to its
    next chance (less what the version would open), per day. When the requirements of or on
    that version would not hold, the pair takes the requirement set (fewest upgrades) worth the
    most instead. Pairs and sets that move the same shared-slot versions are units worth the
    sum of their members; units are taken by worth per slot they still need until no slot is
    left, then units whose slots the plan already holds join for free. Rule 4 is completed at
    the end. Past the plan's own time guard, worth is today's weight, sets are not valued and
    pairs keep their own version."""
    started = clock_start()
    advs = state.advisories
    deps = state.deps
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

    plan = Plan(state, slots)
    pairs = []
    by_pkg: dict = {}
    for dep in deps.values():
        if not dep.exp or not in_window(dep, day):
            continue
        gap = (1 if MODE == "smith" else next_gap(dep, day)) + HORIZON_EXTRA
        for pkg, exps in dep.exp_by_pkg.items():
            px = plan.px(pkg)
            i = px.idx[dep.packages[pkg][0]]
            hit = px.target(i, exps, state)
            if hit is None:
                continue
            p = Pair(dep.id, pkg, px, i, exps, dep.crit, gap, hit[0])
            pairs.append(p)
            by_pkg.setdefault(pkg, []).append(p)
    if not pairs:
        return []

    def companion(p, q, j):
        """Worth of also moving package q of p's deployment to index j."""
        dep = deps[p.did]
        pxq = plan.px(q)
        c = Pair(p.did, q, pxq, pxq.idx[dep.packages[q][0]], dep.exp_by_pkg.get(q, {}),
                 p.crit, p.gap, -1)
        return value(c, j)[0]

    units: dict = {}             # sig (+ deployment for plain) -> Unit
    order = []

    def unit(sig, tie):
        u = units.get((sig, tie))
        if u is None:
            u = units[(sig, tie)] = Unit(sig, (len(order),))
            order.append(u)
        return u

    set_cache: dict = {}
    run_key: dict = {}           # did -> number of the versions it runs, once per plan
    run_ids: dict = {}
    for pkg, ps in by_pkg.items():
        shared = pkg[0] != "plain"
        js = sorted({p.own for p in ps})
        cross = shared and len(js) > 1 and not late()
        for p in ps:
            dep = deps[p.did]
            if plan.fits(dep, pkg, p.own):
                v = value(p, p.own)[0]
                u = unit(((pkg, p.own),), "" if shared else p.did)
                u.members.append((p, {pkg: p.own}))
                u.vals[id(p)] = v
                if cross:
                    for j in js:
                        if j == p.own or j <= p.i or not plan.fits(dep, pkg, j):
                            continue
                        v, closed = value(p, j)
                        if closed and v > 0:
                            u2 = unit(((pkg, j),), "")
                            u2.members.append((p, {pkg: j}))
                            u2.vals[id(p)] = v
                continue
            if not SETS or late():
                continue
            vk = run_key.get(dep.id)
            if vk is None:           # deployments running the same versions share one number
                vk = run_key[dep.id] = run_ids.setdefault(tuple(sorted(dep.packages.items())), len(run_ids))
            ck = (vk, pkg, p.own)
            got = set_cache.get(ck)
            if got is None:
                got = plan.sets(dep, pkg, [p.own], VALUE_CAP, 4)
                if not got:
                    heavy = max(p.exps, key=lambda a: (advs[a].severity, a))
                    tg = [j for j in closing(p.px, heavy, p.i) if j != p.own]
                    got = plan.sets(dep, pkg, tg, VALUE_CAP, 4) if tg else []
                set_cache[ck] = got
            best, best_v = None, 0.0
            for ch in got:
                v = value(p, ch[pkg])[0]
                for q, j in ch.items():
                    if q != pkg:
                        v += companion(p, q, j)
                if best is None or v > best_v:
                    best, best_v = ch, v
            if best is None or best_v <= 0:
                continue
            sig = tuple(sorted(best.items()))
            allshared = all(q[0] != "plain" for q in best)
            u = unit(sig, "" if allshared else p.did)
            if any(m[0].did == p.did for m in u.members):
                continue
            u.members.append((p, best))
            u.vals[id(p)] = best_v

    checked: dict = {}           # (id(unit), did) -> (its upgrades then, still valid)

    def evaluate(u):
        live = []
        total = 0.0
        gen = plan.gen
        for p, ch in u.members:
            did = p.did
            g = gen.get(did, 0)
            hit = checked.get((id(u), did))
            if hit is not None and hit[0] == g:
                if not hit[1]:
                    continue
            else:
                dep = deps[did]
                good = not (g and any(plan.done(dep, q) for q in ch))
                if good:
                    if len(ch) == 1:
                        q, j = next(iter(ch.items()))
                        good = plan.fits(dep, q, j)
                    else:
                        good = plan.problem(dep, ch) is None
                checked[(id(u), did)] = (g, good)
                if not good:
                    continue
            live.append((p, ch))
            total += u.vals[id(p)]
        cost = 0
        for q, j in u.sig:
            cost += plan.cost(q, j) * (len(live) if q[0] == "plain" else 1)
        return live, total, cost

    def prio(total, cost):
        return -(total / cost) if cost else -(1e200 + total)

    by_group: dict = {}
    heap = []
    for u in order:
        live, total, cost = evaluate(u)
        if not live or total <= 0:
            continue
        for q, j in u.sig:
            if q[0] != "plain":
                by_group.setdefault((q, j), []).append(u)
        heap.append((prio(total, cost), u.tie, u.stamp, u))
    heapq.heapify(heap)
    while heap:
        pr, _t, stamp, u = heapq.heappop(heap)
        if stamp != u.stamp:
            continue
        live, total, cost = evaluate(u)
        if not live or total <= 0:
            continue
        npr = prio(total, cost)
        if heap and npr > heap[0][0]:
            u.stamp += 1
            heapq.heappush(heap, (npr, u.tie, u.stamp, u))
            continue
        if cost > plan.slots - plan.used:
            continue
        for p, ch in live:
            dep = deps[p.did]
            if any(plan.done(dep, q) for q in ch):
                continue
            plan.add_set(dep, ch)
        for g in plan.fresh:
            for u2 in by_group.get(g, ()):
                if u2 is u:
                    continue
                live2, total2, cost2 = evaluate(u2)
                if live2 and total2 > 0:
                    u2.stamp += 1
                    heapq.heappush(heap, (prio(total2, cost2), u2.tie, u2.stamp, u2))
        plan.fresh.clear()
    complete(plan, state, day, started + STOP)
    return plan.out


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
