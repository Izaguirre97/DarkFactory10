"""Planners beyond the starting policy, for the auditor's diagnosis (registered into model)."""
import sys

sys.path.insert(0, "/root/df-ops/oficial10/run/seats/auditor/oracle")
import model  # noqa: E402
from model import inside, fix_by  # noqa: E402


def gap(windows, day):
    for k in range(1, 8):
        if (day + k) % 7 in windows:
            return k
    return 7


def wt(s, d, a, t, opened, exploited_day):
    adv = s.adv[a]
    due = fix_by(opened, adv["severity"])
    ex = exploited_day is not None and exploited_day <= t
    return s.crit(d, t) * adv["severity"] * (10 if ex else 1) * (5 if t > due else 1)


def make(alpha=1.0, horizon=True, future=None, newest_tie=True, extra=0):
    """future: a function (s, pkg, day) -> list of advisory dicts published later (foresight),
    and exploit days known in advance via future_exploit(a)."""

    def plan(s, day, slots):
        units = []
        fill = []
        for d in s.deps:
            wins = s.windows(d, day)
            if day % 7 not in wins:
                continue
            g = gap(wins, day) + extra if horizon else 1
            bypkg = {}
            for a, e in s.open[d].items():
                bypkg.setdefault(e["package"], []).append(a)
            for pkg, advs in bypkg.items():
                ver = s.running[d][pkg]
                newer = s.newer(pkg, ver)
                if not newer:
                    continue
                # deferred cost of each open advisory over the next g days
                def cost_open(a):
                    e = s.open[d][a]
                    exd = s.adv[a]["exploited_day"]
                    if future is not None:
                        exd = future.exploit(a, exd)
                    return sum(wt(s, d, a, t, e["opened_day"], exd) for t in range(day, day + g))
                costs = {a: cost_open(a) for a in advs}
                total = sum(costs.values())
                best = None
                for v in newer:
                    resid = 0
                    closes = False
                    for a in s.by_pkg.get(pkg, ()):
                        if inside(v, s.adv[a]["ranges"]):
                            if a in costs:
                                resid += costs[a]
                            else:
                                exd = s.adv[a]["exploited_day"]
                                if future is not None:
                                    exd = future.exploit(a, exd)
                                resid += sum(wt(s, d, a, t, day + 1, exd)
                                             for t in range(day, day + g))
                        elif a in costs:
                            closes = True
                    if future is not None:
                        resid += future.later(s, d, pkg, v, day, g)
                    gain = total - resid
                    key = (gain, v and model.V(v) if newest_tie else tuple(-x for x in model.V(v)))
                    if closes and (best is None or key > best[0]):
                        best = (key, v, gain)
                if best is None:
                    continue
                _, v, gain = best
                score = gain * (g ** (alpha - 1)) if horizon else gain
                up = {"deployment_id": d, "package": pkg, "version": v}
                if gain > 0:
                    units.append((-score, d, pkg, up))
                else:
                    fill.append((-score, d, pkg, up))
        units.sort(key=lambda u: u[:3])
        fill.sort(key=lambda u: u[:3])
        ups = [u[3] for u in units[:slots]]
        if len(ups) < slots:
            ups += [u[3] for u in fill[:slots - len(ups)]]
        return ups

    return plan


model.PLANNERS.update({
    "smart": make(alpha=1.0),
    "smart0": make(alpha=0.0),
    "smart05": make(alpha=0.5),
    "greedyunit": make(horizon=False),
})


def baseline_target(s, day, slots):
    """§14 ranking and stop rule, but the target is the newer release leaving the least open
    weight on that package today (newest on a tie): isolates the target choice."""
    cands = []
    for d in s.deps:
        if day % 7 not in s.windows(d, day):
            continue
        for a, e in s.open[d].items():
            ranges = s.adv[a]["ranges"]
            if any(not inside(v, ranges) for v in s.newer(e["package"], e["version"])):
                cands.append((-s.weight(d, a, day), d, a, e["package"]))
    cands.sort()
    ups, done = [], set()
    for _, d, a, pkg in cands:
        if len(ups) >= slots:
            break
        if (d, pkg) in done:
            continue
        done.add((d, pkg))
        ranges = s.adv[a]["ranges"]
        def resid(v):
            return sum(s.weight(d, b, day, {"opened_day": day}) for b in s.by_pkg.get(pkg, ())
                       if inside(v, s.adv[b]["ranges"]))
        v = min((x for x in s.newer(pkg, s.running[d][pkg]) if not inside(x, ranges)),
                key=lambda x: (resid(x), tuple(-p for p in model.V(x))))
        ups.append({"deployment_id": d, "package": pkg, "version": v})
    return ups


model.PLANNERS["baseline_target"] = baseline_target
