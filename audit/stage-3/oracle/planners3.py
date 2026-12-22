"""Stage-3 planners beyond the starting policy (registered into model3): requirement-aware
sets, slot groups shared across deployments, gain by the weight saved until the next window."""
import sys

sys.path.insert(0, "/root/df-ops/oficial10/run/seats/auditor/oracle")
import model3  # noqa: E402
from model2 import inside, split, up, cost  # noqa: E402
from model3 import broken, holds, still_open, best_set, base_of, cost_with  # noqa: E402
from planners2 import gap, wsum  # noqa: E402
from orders2 import order  # noqa: E402


def mend(s, d, ups, slots, moved, key, t, limit=6):
    """The fewest upgrades of d starting from key -> t that rule 3 allows with ups (within
    slots); ties by oldest. None if none within `limit` upgrades."""
    running = s.running[d]

    def newer(k):
        if k in moved or k not in running:
            return []
        return [x for _, x in s.targets(k, running[k])]

    frontier, seen = [{key: t}], set()
    base = base_of(ups)
    for _ in range(limit):
        found, nxt = [], []
        for ch in frontier:
            fz = frozenset(ch.items())
            if fz in seen:
                continue
            seen.add(fz)
            extra = [up(d, k, v) for k, v in ch.items()]
            if cost_with(base, extra) > slots:
                continue
            prob = broken(s, d, ups + extra)
            if prob is None:
                found.append(ch)
                continue
            holder, dep, rng = prob
            opts = [(dep, v) for v in newer(dep) if dep not in ch and holds(dep, v, rng)]
            opts += [(holder, v) for v in newer(holder) if holder not in ch]
            nxt.extend({**ch, k: v} for k, v in opts)
        if found:
            return min(found, key=lambda ch: [order(split(k)[0], v) for k, v in sorted(ch.items())])
        if not nxt:
            return None
        frontier = nxt[:400]
    return None


def gain_of(s, d, ups, extra, day, g, cache):
    """Weight saved per day on d until its next window by adding `extra` to the plan."""
    before = [a for a in s.open[d] if still_open(s, d, a, ups)]
    after = ups + extra
    total = 0.0
    for a in before:
        if not still_open(s, d, a, after):
            if a not in cache:
                adv, e = s.adv[a], s.open[d][a]
                cache[a] = wsum(s, d, adv["severity"], adv["exploited_day"], e["opened_day"], day, g) / g
            total += cache[a]
    return total


def group3(s, day, slots, nogroup=False, noratio=False, nogap=False):
    ups, moved = [], {}
    elig = [d for d in s.deps if s.eligible(d, day) and s.open[d]]
    gaps = {d: (1 if nogap else gap(s.windows(d, day), day)) for d in elig}
    caches = {d: {} for d in elig}
    per = {}

    def options(d):
        out = []
        mv = moved.get(d, set())
        keys = {s.open[d][a]["key"] for a in s.open[d] if still_open(s, d, a, ups)}
        for key in sorted(keys):
            if key in mv:
                continue
            eco = split(key)[0]
            advs = [a for a in s.open[d] if s.open[d][a]["key"] == key and still_open(s, d, a, ups)]
            for _, t in s.targets(key, s.running[d][key]):
                if all(inside(eco, t, s.adv[a]["ranges"]) for a in advs):
                    continue
                ch = mend(s, d, ups, slots, mv, key, t)
                if ch is None:
                    continue
                extra = [up(d, k, v) for k, v in sorted(ch.items())]
                gn = gain_of(s, d, ups, extra, day, gaps[d], caches[d])
                if gn > 0:
                    out.append((gn, extra))
        return out

    for d in elig:
        per[d] = options(d)
    while True:
        base = base_of(ups)
        now = cost_with(base, [])
        room = slots - now
        if room <= 0:
            break
        # singles of a non-plain package to one version are grouped across deployments
        groups = {}
        best = None
        for d, opts in per.items():
            for gn, extra in opts:
                if not nogroup and len(extra) == 1 and extra[0]["ecosystem"] != "plain":
                    u = extra[0]
                    g = groups.setdefault((u["ecosystem"], u["package"], order(u["ecosystem"], u["version"])), {})
                    if gn > g.get(d, (0, None))[0]:
                        g[d] = (gn, extra)
                else:
                    m = cost_with(base, extra) - now
                    if m <= room:
                        score = (gn if noratio else (gn / m if m else float("inf")), gn)
                        if best is None or score > best[0]:
                            best = (score, [(d, extra)])
        for _, g in groups.items():
            items = [(d, ex) for d, (gn, ex) in g.items()]
            gn = sum(x for x, _ in g.values())
            m = cost_with(base, [e for _, ex in items for e in ex]) - now
            if m <= room:
                score = (gn if noratio else (gn / m if m else float("inf")), gn)
                if best is None or score > best[0]:
                    best = (score, items)
        if best is None:
            break
        touched = set()
        for d, extra in best[1]:
            if broken(s, d, ups + extra) is not None:
                continue
            ups.extend(extra)
            moved.setdefault(d, set()).update(f"{u['ecosystem']}/{u['package']}" for u in extra)
            touched.add(d)
        if not touched:
            break
        for d in touched:
            per[d] = options(d)
        # options of others are still valid except for their marginal cost, recomputed above
    # rule 4: while slots remain, every exposure some allowed set closes must be served
    while cost(ups) < slots:
        added = False
        for d in elig:
            for a in sorted(s.open[d], key=lambda a: -s.weight(d, a, day)):
                if cost(ups) >= slots:
                    break
                if not still_open(s, d, a, ups):
                    continue
                ch = best_set(s, d, a, ups, slots, moved.get(d, set()))
                if ch:
                    for k, v in sorted(ch.items()):
                        ups.append(up(d, k, v))
                        moved.setdefault(d, set()).add(k)
                    added = True
        if not added:
            break
    return ups


model3.PLANNERS["group3"] = group3

model3.PLANNERS["nogroup"] = lambda s, day, slots: group3(s, day, slots, nogroup=True)
model3.PLANNERS["noratio"] = lambda s, day, slots: group3(s, day, slots, noratio=True)
model3.PLANNERS["nogap"] = lambda s, day, slots: group3(s, day, slots, nogap=True)
