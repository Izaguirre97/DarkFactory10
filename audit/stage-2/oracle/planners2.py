"""Stage-2 planners beyond the starting policy (registered into model2): slot groups."""
import sys

sys.path.insert(0, "/root/df-ops/oficial10/run/seats/auditor/oracle")
import model2  # noqa: E402
from model2 import inside, fix_by, split, up, cost  # noqa: E402
from orders2 import order  # noqa: E402


def gap(windows, day):
    for k in range(1, 8):
        if (day + k) % 7 in windows:
            return k
    return 7


def wsum(s, d, sev, exd, opened, day, g):
    due = fix_by(opened, sev)
    c = s.crit(d, day)
    return sum(c * sev * (10 if exd is not None and exd <= t else 1) * (5 if t > due else 1)
               for t in range(day, day + g))


def unit_gains(s, d, key, day, g):
    """{order: (text, gain per day, closes)} for moving (d, key) to each target."""
    eco = split(key)[0]
    cur = s.running[d][key]
    opened = {a: e for a, e in s.open[d].items() if e["key"] == key}
    costs = {a: wsum(s, d, s.adv[a]["severity"], s.adv[a]["exploited_day"], e["opened_day"], day, g)
             for a, e in opened.items()}
    total = sum(costs.values())
    out = {}
    for o, t in s.targets(key, cur):
        resid, closes = 0, False
        for a in s.by_pkg.get(key, ()):
            if inside(eco, t, s.adv[a]["ranges"]):
                resid += costs[a] if a in costs else wsum(s, d, s.adv[a]["severity"], s.adv[a]["exploited_day"],
                                                          day + 1, day, g)
            elif a in costs:
                closes = True
        out[o] = (t, (total - resid) / g, closes)
    return out


def group(s, day, slots):
    cand = {}          # key -> {d: gains}
    for d in s.deps:
        if not s.eligible(d, day):
            continue
        g = gap(s.windows(d, day), day)
        for key in {e["key"] for e in s.open[d].values()}:
            gains = unit_gains(s, d, key, day, g)
            if gains:
                cand.setdefault(key, {})[d] = gains
    ups, done, used = [], set(), 0
    while used < slots:
        best = None
        for key, per in cand.items():
            eco = split(key)[0]
            if eco == "plain":
                for d, gains in per.items():
                    if (d, key) in done:
                        continue
                    o, (t, gn, _) = max(gains.items(), key=lambda kv: (kv[1][1], kv[0]))
                    if gn > 0 and (best is None or (gn, key) > best[0]):
                        best = ((gn, key), key, o, t, [d])
            else:
                tally = {}
                for d, gains in per.items():
                    if (d, key) in done:
                        continue
                    for o, (t, gn, _) in gains.items():
                        if gn > 0:
                            x = tally.setdefault(o, [0, t, []])
                            x[0] += gn
                            x[2].append(d)
                for o, (gn, t, ds) in tally.items():
                    if best is None or (gn, key) > best[0] or ((gn, key) == best[0] and o > best[2]):
                        best = ((gn, key), key, o, t, ds)
        if best is None:
            break
        _, key, o, t, ds = best
        for d in ds:
            ups.append(up(d, key, t))
            done.add((d, key))
        used += 1
    # rule 4: while slots remain, every exposure some allowed upgrade closes must be served
    if cost(ups) < slots:
        for key, per in cand.items():
            for d, gains in per.items():
                if (d, key) in done:
                    continue
                closing = [(o, t) for o, (t, _, c) in gains.items() if c]
                if not closing:
                    continue
                inplan = [x for x in closing if cost(ups + [up(d, key, x[1])]) == cost(ups)]
                pick = (inplan or closing)
                o, t = max(pick, key=lambda x: (gains[x[0]][1], x[0]))
                u = up(d, key, t)
                if cost(ups + [u]) <= slots:
                    ups.append(u)
                    done.add((d, key))
    return ups


model2.PLANNERS["group"] = group
