"""A reference planner that knows the whole quarter (future advisories and exploit days), for the
diagnosis: how much of the loss could anything avoid. Still obeys rules 3 and 4.

usage: foresight.py CASE [EXTRA] -> {"value": loss}
"""
import json
import sys

sys.path.insert(0, "/root/df-ops/oficial10/run/seats/auditor/oracle")
import model  # noqa: E402
from model import inside, fix_by  # noqa: E402
from planners import gap  # noqa: E402


def make(quarter, extra=0, preempt=True, hp=0, L=0):
    pub, exploit = {}, {}
    by_pkg = {}
    for ev in quarter["days"]:
        for a in ev["advisories"]:
            pub[a["advisory_id"]] = a
            by_pkg.setdefault(a["package"], []).append(a)
        for a in ev["exploited"]:
            exploit[a] = ev["day"]

    def w(s, d, sev, t, opened, exd):
        due = fix_by(opened, sev)
        return s.crit(d, t) * sev * (10 if exd is not None and exd <= t else 1) * (5 if t > due else 1)

    def plan(s, day, slots):
        units, fill = [], []
        for d in s.deps:
            wins = s.windows(d, day)
            if day % 7 not in wins:
                continue
            h = gap(wins, day) + extra
            for pkg, cur in s.running[d].items():
                newer = s.newer(pkg, cur)
                if not newer:
                    continue
                opened = s.open[d]
                futs = [a for a in by_pkg.get(pkg, ()) if day < a["day"] < day + max(h, hp)] if preempt else []
                if not any(e["package"] == pkg for e in opened.values()) and not futs:
                    continue

                def cost(v):
                    c = 0
                    for aid in s.by_pkg.get(pkg, ()):
                        adv = s.adv[aid]
                        if inside(v, adv["ranges"]):
                            op = opened[aid]["opened_day"] if (v == cur and aid in opened) else day + 1
                            exd = exploit.get(aid)
                            c += sum(w(s, d, adv["severity"], t, op, exd) for t in range(day, day + h))
                    for a in futs:
                        if inside(v, a["ranges"]):
                            exd = exploit.get(a["advisory_id"])
                            c += sum(w(s, d, a["severity"], t, a["day"], exd)
                                     for t in range(a["day"], day + h))
                            c += L * w(s, d, a["severity"], a["day"], a["day"], exd)
                    return c

                base = cost(cur)
                best = None
                closers = False
                for v in newer:
                    closes = any(aid in opened and opened[aid]["package"] == pkg
                                 and not inside(v, s.adv[aid]["ranges"]) for aid in opened)
                    closers = closers or closes
                    key = (base - cost(v), model.V(v))
                    if best is None or key > best[0]:
                        best = (key, v, closes)
                (gain, _), v, closes = best
                up = {"deployment_id": d, "package": pkg, "version": v}
                if gain > 0:
                    units.append((-gain / h, d, pkg, up, closes))
                elif closers:
                    # rule 4 fill: the best version among those that close something
                    cands = [x for x in newer if any(
                        aid in opened and opened[aid]["package"] == pkg
                        and not inside(x, s.adv[aid]["ranges"]) for aid in opened)]
                    vv = max(cands, key=lambda x: (base - cost(x), model.V(x)))
                    fill.append((-(base - cost(vv)) / h, d, pkg,
                                 {"deployment_id": d, "package": pkg, "version": vv}, True))
        units.sort(key=lambda u: u[:3])
        fill.sort(key=lambda u: u[:3])
        chosen = units[:slots]
        ups = [u[3] for u in chosen]
        if len(ups) < slots:
            ups += [u[3] for u in fill[:slots - len(ups)]]
        return ups

    return plan


def play(case, extra=0, preempt=True, hp=0, L=0):
    wmod = model.load_world()
    q = model.quarter_of(wmod, case)
    ref = model.Ref(make(q, extra, preempt, hp, L))
    world = wmod.World(q, ref, 1)
    world.play()
    wmod.audit(world)
    return world.result.loss


if __name__ == "__main__":
    c = json.load(open(sys.argv[1]))
    a = sys.argv[2:] + [None] * 4
    print(json.dumps({"value": play(c, int(a[0] or 0), a[1] != "0", int(a[2] or 0), int(a[3] or 0))}))
