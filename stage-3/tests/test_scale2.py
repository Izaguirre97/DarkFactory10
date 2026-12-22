"""Scale test of stage 2: the stage-1 counts at their bounds with packages in every ecosystem,
names shared between ecosystems, scans that write a released version differently, yanks and
freezes, and plans checked against rules 3 and 4 with shared slots (S-2.1 S-2.3 S-2.9 S-2.11
S-2.20 S-2.21 S-2.22 S-2.27 S-2.30 S-1.11 S-1.12)."""
from __future__ import annotations

import random
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor

from kit import FEED, OPS, SCANNER, fix_days, get, post, q, request, weight
from kit2 import ECOSYSTEMS, check_plan2, compare, inside2, key_of, valid

TEAMS, DEPLOYMENTS, PACKAGES, VERSIONS, ADVISORIES, PER_DEP = 20, 300, 100, 30, 600, 30
LIMIT = 1.0


def candidates(eco):
    """(release text, another writing of the same version or None)."""
    out = []
    for a in range(3):
        for b in range(5):
            if eco == "plain":
                out += [(f"{a}.{b}.{c}", None) for c in (0, 3, 7)]
            elif eco == "wren":
                out += [(f"{a}.{b}.0", f"{a}.{b}.0+b.7"), (f"{a}.{b}.0-alpha", f"{a}.{b}.0-alpha+x"),
                        (f"{a}.{b}.0-1", None), (f"{a}.{b}.0-alpha.2", None)]
            elif eco == "heron":
                out += [(f"{a}.{b}", f"{a}.{b}.0"), (f"{a}.{b}rc1", f"{a}.{b}.0rc1"), (f"{a}.{b}.post1", None),
                        (f"{a}.{b}.dev0", f"{a}.{b}.0.dev0")]
            else:
                out += [(f"{a}.{b}", f"{a}.0{b}-0"), (f"{a}.{b}~rc1", None), (f"{a}.{b}-1", f"{a}.{b}-01"),
                        (f"{a}.{b}+dfsg", None), (f"1:{a}.{b}", f"1:{a}.{b}-0")]
    return out


class Fleet2:
    def __init__(self, seed):
        self.rng = rng = random.Random(seed)
        self.slowest = 0.0
        self.lock = threading.Lock()
        self.teams = [f"team-{i:02d}" for i in range(TEAMS)]
        self.deps = {}
        for i in range(DEPLOYMENTS):
            dep = f"dep:{i:03d}" if i % 2 else f"dep.{i:03d}"
            self.deps[dep] = {"team": self.teams[i % TEAMS], "crit": 1 + i % 5,
                              "windows": sorted(rng.sample(range(7), rng.randint(2, 5)))}
        # 100 packages: 25 per ecosystem, names shared between ecosystems
        self.pkgs = [(ECOSYSTEMS[i % 4], f"lib-{i // 2:02d}") for i in range(PACKAGES)]
        self.versions, self.alt = {}, {}
        for pk in self.pkgs:
            chosen = rng.sample(candidates(pk[0]), VERSIONS)
            chosen.sort(key=lambda c: key_of(pk[0])(c[0]))
            self.versions[pk] = [c[0] for c in chosen]
            self.alt[pk] = {c[0]: c[1] for c in chosen}
            for c in chosen:
                assert valid(pk[0], c[0]) and (c[1] is None or (valid(pk[0], c[1]) and compare(pk[0], c[0], c[1]) == 0)), c
        self.released = {pk: [] for pk in self.pkgs}
        self.advisories = {}
        self.running = {d: {} for d in self.deps}
        self.opened = {}
        self.yanked = set()
        self.freezes = {}
        self.day = 0

    def send(self, path, body, token, status):
        a = post(path, body, token)
        with self.lock:
            self.slowest = max(self.slowest, a.seconds)
        assert a.status == status, f"{path} {body}: {a}"
        return a.json

    def read(self, path):
        a = get(path, OPS)
        with self.lock:
            self.slowest = max(self.slowest, a.seconds)
        assert a.status == 200, f"{path}: {a}"
        return a.json

    def reset(self):
        body = {"teams": [{"team_id": t, "token": f"tok-{t}"} for t in self.teams],
                "deployments": [{"deployment_id": d, "team_id": r["team"], "criticality": r["crit"],
                                 "windows": r["windows"]} for d, r in self.deps.items()],
                "feed_token": FEED, "scanner_token": SCANNER, "ops_token": OPS}
        a = request("POST", "/_test/reset", body=body)
        assert a.status == 204, a

    def ranges_for(self, pk):
        vs, rng = self.versions[pk], self.rng
        kind = rng.random()
        if kind < 0.1:
            return [(None, None)]
        if kind < 0.2:
            return [(vs[rng.randint(0, 5)], None)]
        cuts = sorted(rng.sample(range(VERSIONS), 2 * rng.randint(1, 6)))
        out = []
        for i in range(0, len(cuts) - 1, 2):
            out.append((None if (i == 0 and rng.random() < 0.3) else vs[cuts[i]], vs[cuts[i + 1]]))
        return out

    def scan_body(self, d, day):
        return {"day": day, "packages": [{"ecosystem": e, "package": p, "version": x}
                                         for (e, p), x in self.running[d].items()]}

    def open_now(self, d):
        return {aid for aid, a in self.advisories.items() if a["pk"] in self.running[d]
                and inside2(a["pk"][0], self.running[d][a["pk"]], a["ranges"])}

    def build(self):
        self.reset()
        rng = self.rng
        rel = [(pk, ver) for pk in self.pkgs for ver in self.versions[pk]]
        with ThreadPoolExecutor(16) as pool:
            list(pool.map(lambda r: self.send("/releases", {"ecosystem": r[0][0], "package": r[0][1], "version": r[1],
                                                            "day": 0}, FEED, 201), rel))
        for pk, ver in rel:
            self.released[pk].append(ver)
        for d in self.deps:
            for pk in rng.sample(self.pkgs, PER_DEP):
                ver = rng.choice(self.versions[pk])
                alt = self.alt[pk][ver]
                self.running[d][pk] = alt if (alt and rng.random() < 0.4) else ver
        with ThreadPoolExecutor(16) as pool:
            list(pool.map(lambda d: self.send(f"/deployments/{q(d)}/scans", self.scan_body(d, 0), SCANNER, 200), list(self.deps)))
        for i in range(ADVISORIES):
            pk = self.pkgs[i % PACKAGES]
            sev = rng.randint(0, 100)
            ranges = self.ranges_for(pk)
            body = {"advisory_id": f"ADV-{i:04d}", "ecosystem": pk[0], "package": pk[1],
                    "ranges": [{"introduced": a, "fixed": b} for a, b in ranges], "severity": sev,
                    "likelihood": rng.randint(0, 1000), "day": 0}
            self.send("/advisories", body, FEED, 201)
            self.advisories[body["advisory_id"]] = {"pk": pk, "ranges": ranges, "sev": sev}
        for d in self.deps:
            for aid in self.open_now(d):
                self.opened[(d, aid)] = 0
        # day 1: yank one release in ten, freeze one deployment in five
        for pk, ver in rng.sample(rel, len(rel) // 10):
            self.send("/yanks", {"ecosystem": pk[0], "package": pk[1], "version": self.alt[pk][ver] or ver, "day": 1}, FEED, 200)
            self.yanked.add((pk[0], pk[1], ver))
        for i, d in enumerate(self.deps):
            if i % 5 == 0:
                lo = 2 + i % 4
                self.send("/freezes", {"deployment_id": d, "from": lo, "until": lo + i % 3, "day": 1}, OPS, 201)
                self.freezes.setdefault(d, []).append((lo, lo + i % 3))
        self.day = 1

    def frozen_on(self, day):
        return {d for d, fs in self.freezes.items() if any(lo <= day <= hi for lo, hi in fs)}

    def check_reads(self, tc):
        top = self.day
        want = []
        for d, aid in sorted(self.opened):
            a = self.advisories[aid]
            fb = self.opened[(d, aid)] + fix_days(a["sev"])
            want.append({"deployment_id": d, "advisory_id": aid, "ecosystem": a["pk"][0], "package": a["pk"][1],
                         "version": self.running[d][a["pk"]], "via": [a["pk"][1]], "opened_day": self.opened[(d, aid)], "fix_by": fb,
                         "exploited": False, "overdue": top > fb})
        got, after = [], None
        while True:
            page = self.read("/exposures?limit=500" + (f"&after={q(after)}" if after else ""))
            got.extend(page["exposures"])
            if not page["has_more"]:
                break
            after = f"{got[-1]['deployment_id']}/{got[-1]['advisory_id']}"
        tc.assertEqual(got, want)
        for eco in ECOSYSTEMS:
            n = sum(1 for e in want if e["ecosystem"] == eco)
            rows, after = [], None
            while True:
                page = self.read(f"/exposures?ecosystem={eco}&limit=500" + (f"&after={q(after)}" if after else ""))
                rows.extend(page["exposures"])
                if not page["has_more"]:
                    break
                after = f"{rows[-1]['deployment_id']}/{rows[-1]['advisory_id']}"
            tc.assertEqual(rows, [e for e in want if e["ecosystem"] == eco], eco)
            tc.assertGreater(n, 0)
        risk = sum(weight(self.deps[e["deployment_id"]]["crit"], self.advisories[e["advisory_id"]]["sev"], None, top, e["fix_by"])
                   for e in want)
        tc.assertEqual(self.read("/summary"), {"day": top, "open_exposures": len(want), "overdue": sum(e["overdue"] for e in want),
                                               "exploited_open": 0, "risk": risk})

    def violations(self, plan, day, slots):
        running = {d: dict(r) for d, r in self.running.items()}
        windows = {d: r["windows"] for d, r in self.deps.items()}
        advs = {aid: (a["pk"][0], a["pk"][1], a["ranges"]) for aid, a in self.advisories.items()}
        return check_plan2(plan, day, slots, running, windows, self.released, list(self.opened), advs,
                           yanked=self.yanked, frozen=self.frozen_on(day))


class TestScale2(unittest.TestCase):
    def test_hard_search_ecosystems_full_volume(self):
        """S-2.20 S-2.21 S-2.22 S-2.27 S-2.30 S-2.1 S-2.9 S-2.11 S-1.11 S-1.12: plans at every declared count, every ecosystem"""
        f = Fleet2(31)
        f.build()
        self.assertEqual(sum(len(x) for x in f.released.values()), PACKAGES * VERSIONS)
        f.check_reads(self)
        for day, slots in ((2, 1000), (3, 40), (4, 1), (5, 0), (6, 300), (7, 8)):
            f.day = day
            a = post("/plans", {"day": day, "slots": slots}, OPS)
            self.assertEqual(a.status, 201, a)
            self.assertLess(a.seconds, LIMIT, f"plan day {day} slots {slots}")
            plan = a.json["plan"]
            self.assertEqual((plan["day"], plan["slots"]), (day, slots))
            self.assertEqual(f.violations(plan, day, slots), [], f"day {day} slots {slots}")
        f.check_reads(self)
        self.assertLess(f.slowest, LIMIT)


if __name__ == "__main__":
    unittest.main()
