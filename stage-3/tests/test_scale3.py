"""Scale test of stage 3: the stated counts at their bounds with releases that carry requires (up to
10 each), via on every exposure at volume, plans checked against rules 3 and 4 with requirements
(a complete search of each deployment's sets), and as_of reads of a quarter of 180 days, each
answer within the 1 s limit (S-3.1 S-3.11 S-3.14 S-3.15 S-3.17 S-3.20 S-3.21 S-3.22 S-3.23 S-3.39
S-1.11 S-1.12)."""
from __future__ import annotations

import os
import unittest

from kit import FEED, OPS, SCANNER, fix_days, get, post, q, weight
from kit2 import compare, inside2
from kit3 import Catalog, check_plan3, via_of
from test_scale2 import PACKAGES, VERSIONS, Fleet2

SMALL = os.environ.get("SCALE3_SMALL") == "1"     # a smaller fleet and no clock, only to self-test this file
LIMIT = 1.0 if not SMALL else 1e9


class Fleet3(Fleet2):
    def __init__(self, seed):
        super().__init__(seed)
        rng = self.rng
        self.cat = Catalog()
        self.reqs = {}
        by_eco = {}
        for pk in self.pkgs:
            by_eco.setdefault(pk[0], []).append(pk[1])
        for pk in self.pkgs:
            others = [p for p in by_eco[pk[0]] if p != pk[1]]
            for j, ver in enumerate(self.versions[pk]):
                n = 10 if j % 10 == 9 else rng.choice((0, 0, 1, 1, 2, 3))
                out = []
                for p in rng.sample(others, n):
                    vs = self.versions[(pk[0], p)]
                    lo = rng.randint(0, VERSIONS - 1)
                    hi = rng.randint(lo + 1, VERSIONS) if rng.random() < 0.7 else None
                    rngd = {"introduced": vs[lo] if rng.random() < 0.6 else None,
                            "fixed": vs[hi] if hi is not None and hi < VERSIONS else None}
                    out.append({"package": p, "range": rngd})
                self.reqs[(pk, ver)] = out
                self.cat.add(pk[0], pk[1], ver, out)
        self.crit_hist = {}      # dep -> [(day, crit)]
        self.days = {}           # day -> (running copy, opened copy, crit, exploited)
        self.exploited = {}

    def build(self):
        # releases carry their requires; the rest as in stage 2
        orig = self.send

        def send(path, body, token, status):
            if path == "/releases" and "requires" not in body:
                body = dict(body, requires=self.reqs[((body["ecosystem"], body["package"]), body["version"])])
            return orig(path, body, token, status)
        self.send = send
        try:
            super().build()
        finally:
            self.send = orig
        for d, r in self.deps.items():
            self.crit_hist[d] = [(0, r["crit"])]
        self.remember(0)
        self.remember(1)

    def remember(self, day):
        self.days[day] = ({d: dict(r) for d, r in self.running.items()}, dict(self.opened),
                          {d: r["crit"] for d, r in self.deps.items()}, dict(self.exploited))

    def want_at(self, day):
        running, opened, crit, exploited = self.days[max(k for k in self.days if k <= day)]
        out = []
        for d, aid in sorted(opened):
            a = self.advisories[aid]
            fb = opened[(d, aid)] + fix_days(a["sev"])
            ex = exploited.get(aid)
            out.append({"deployment_id": d, "advisory_id": aid, "ecosystem": a["pk"][0], "package": a["pk"][1],
                        "version": running[d][a["pk"]], "via": via_of(self.cat, running[d], a["pk"][0], a["pk"][1]),
                        "opened_day": opened[(d, aid)], "fix_by": fb, "exploited": ex is not None and ex <= day,
                        "overdue": day > fb})
        risk = sum(weight(crit[e["deployment_id"]], self.advisories[e["advisory_id"]]["sev"],
                          exploited.get(e["advisory_id"]), day, e["fix_by"]) for e in out)
        summary = {"day": day, "open_exposures": len(out), "overdue": sum(e["overdue"] for e in out),
                   "exploited_open": sum(e["exploited"] for e in out), "risk": risk}
        return out, summary

    def read_all(self, tc, as_of=None):
        got, after = [], None
        while True:
            path = "/exposures?limit=500" + (f"&as_of={as_of}" if as_of is not None else "") + (f"&after={q(after)}" if after else "")
            page = self.read(path)
            got.extend(page["exposures"])
            if not page["has_more"]:
                return got
            after = f"{got[-1]['deployment_id']}/{got[-1]['advisory_id']}"

    def rescan(self, d, day):
        """move a few packages of d to other released versions and scan"""
        rng = self.rng
        for pk in rng.sample(sorted(self.running[d]), 3):
            self.running[d][pk] = rng.choice([v for v in self.versions[pk] if (pk[0], pk[1], v) not in self.yanked])
        self.send(f"/deployments/{q(d)}/scans", self.scan_body(d, day), SCANNER, 200)
        now = self.open_now(d)
        for k in [k for k in self.opened if k[0] == d and k[1] not in now]:
            del self.opened[k]
        for aid in now:
            self.opened.setdefault((d, aid), day)

    def plan_violations(self, plan, day, slots):
        windows = {d: r["windows"] for d, r in self.deps.items()}
        advs = {aid: (a["pk"][0], a["pk"][1], a["ranges"]) for aid, a in self.advisories.items()}
        return check_plan3(plan, day, slots, self.cat, self.running, windows, sorted(self.opened), advs,
                           yanked=self.yanked, frozen=self.frozen_on(day))


class TestScale3(unittest.TestCase):
    def test_hard_search_requires_full_volume(self):
        """S-3.1 S-3.11 S-3.14 S-3.15 S-3.17 S-3.20 S-3.21 S-3.22 S-3.23 S-3.39: every declared count, requires at 10"""
        f = Fleet3(47)
        if SMALL:
            f.deps = dict(list(f.deps.items())[:30])
        f.build()
        self.assertEqual(sum(len(x) for x in f.released.values()), PACKAGES * VERSIONS)
        self.assertEqual(max(len(r) for r in f.reqs.values()), 10)
        want, _ = f.want_at(1)
        self.assertEqual(f.read_all(self), want)
        for day, slots in ((2, 1000), (3, 40), (4, 1), (5, 0), (6, 300), (7, 8)):
            a = post("/plans", {"day": day, "slots": slots}, OPS)
            self.assertEqual(a.status, 201, a)
            self.assertLess(a.seconds, LIMIT, f"plan day {day} slots {slots}")
            self.assertEqual(f.plan_violations(a.json["plan"], day, slots), [], f"day {day} slots {slots}")
            f.slowest = max(f.slowest, a.seconds)
        # a quarter of history: every day to 179 some deployments rescan, a criticality changes,
        # an advisory is exploited now and then
        deps = sorted(f.deps)
        aids = sorted(f.advisories)
        for day in range(8, 180):
            batch = [deps[(day * 7 + i) % len(deps)] for i in range(4)]
            for d in batch:
                f.rescan(d, day)
            d = deps[day % len(deps)]
            crit = 1 + (day * 3) % 5
            f.send(f"/deployments/{q(d)}/changes", {"day": day, "criticality": crit}, OPS, 200)
            f.deps[d]["crit"] = crit
            if day % 9 == 0:
                aid = aids[(day * 11) % len(aids)]
                if aid not in f.exploited:
                    f.send(f"/advisories/{aid}/exploited", {"day": day}, FEED, 200)
                    f.exploited[aid] = day
            f.remember(day)
        for day in (179, 0, 1, 7, 8, 45, 90, 133, 178):
            want, summary = f.want_at(day)
            got = f.read_all(self, as_of=day)
            self.assertEqual(got, want, f"as_of {day}")
            self.assertEqual(f.read(f"/summary?as_of={day}"), summary, f"as_of {day}")
            for d in deps[:: max(1, len(deps) // 10)]:
                dv = f.read(f"/deployments/{q(d)}?as_of={day}")["deployment"]
                running = f.days[max(k for k in f.days if k <= day)][0][d]
                self.assertEqual({(p["ecosystem"], p["package"]): p["version"] for p in dv["packages"]}, running)
        self.assertEqual(f.read_all(self), f.want_at(179)[0])
        a = post("/plans", {"day": 179, "slots": 25}, OPS)
        self.assertEqual(a.status, 201, a)
        self.assertLess(a.seconds, LIMIT)
        self.assertEqual(f.plan_violations(a.json["plan"], 179, 25), [])
        self.assertLess(f.slowest, LIMIT, "slowest answer")


if __name__ == "__main__":
    unittest.main()
