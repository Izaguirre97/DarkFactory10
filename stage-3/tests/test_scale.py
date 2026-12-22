"""Scale tests of stage 1: every declared bound at once (S-1.11 S-1.12) with an oracle of
exposures, risk and the plan rules (S-1.2 S-1.3 S-1.4 S-1.5 S-1.62 S-1.72 S-1.73)."""
from __future__ import annotations

import random
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor

from kit import (FEED, OPS, SCANNER, fix_days, get, inside, post, q, request, reset, v,
                 weight)

TEAMS, DEPLOYMENTS, PACKAGES, VERSIONS, ADVISORIES, PER_DEP, DAYS = 20, 300, 100, 30, 600, 30, 180
LIMIT = 1.0


class Fleet:
    """The world as the tests tell it to the service, and what the specification says follows."""

    def __init__(self, seed: int):
        self.rng = random.Random(seed)
        self.slowest = 0.0
        self.lock = threading.Lock()
        rng = self.rng
        self.teams = [f"team-{i:02d}" for i in range(TEAMS)]
        self.deps = {}
        for i in range(DEPLOYMENTS):
            dep = f"dep:{i:03d}" if i % 2 else f"dep.{i:03d}"
            self.deps[dep] = {"team": self.teams[i % TEAMS], "crit": 1 + i % 5,
                              "windows": sorted(rng.sample(range(7), rng.randint(1, 3)))}
        self.pkgs = [f"pkg-{i:02d}" for i in range(PACKAGES)]
        self.versions = {p: [f"{j // 10}.{(j % 10) * 3 + (j % 2) * 7}.{(j * 13) % 17}" for j in range(VERSIONS)]
                         for p in self.pkgs}
        for p in self.pkgs:
            self.versions[p].sort(key=v)
        self.released = {p: [] for p in self.pkgs}
        self.advisories = {}
        self.adv_by_pkg = {p: [] for p in self.pkgs}
        self.running = {d: {} for d in self.deps}
        self.opened = {}          # (dep, aid) -> opened_day
        self.best_out = {}        # (pkg, aid) -> newest released version outside the ranges
        self.day = 0

    # --- requests, timed ------------------------------------------------------------------
    def send(self, path, body, token, status):
        a = post(path, body, token)
        with self.lock:
            self.slowest = max(self.slowest, a.seconds)
        assert a.status == status, f"{path} {body}: {a}"
        return a.json

    def read(self, path, token=OPS):
        a = get(path, token)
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
        assert a.seconds < 10, a.seconds

    # --- the oracle -----------------------------------------------------------------------
    def refresh_best(self, pkg):
        for aid in self.adv_by_pkg[pkg]:
            out = [r for r in self.released[pkg] if not inside(r, self.advisories[aid]["ranges"])]
            self.best_out[(pkg, aid)] = max(out, key=v) if out else None

    def release(self, pkg, ver, day):
        self.send("/releases", {"package": pkg, "version": ver, "day": day}, FEED, 201)
        self.released[pkg].append(ver)

    def advisory(self, aid, pkg, ranges, sev, day):
        body = {"advisory_id": aid, "package": pkg,
                "ranges": [{"introduced": i, "fixed": f} for i, f in ranges],
                "severity": sev, "likelihood": self.rng.randint(0, 1000), "day": day}
        self.send("/advisories", body, FEED, 201)
        self.advisories[aid] = {"pkg": pkg, "ranges": ranges, "sev": sev, "exploited": None}
        self.adv_by_pkg[pkg].append(aid)
        for d, run in self.running.items():
            if pkg in run and inside(run[pkg], ranges):
                self.opened[(d, aid)] = day

    def scan(self, dep, packages, day):
        self.send(f"/deployments/{q(dep)}/scans",
                  {"day": day, "packages": [{"package": p, "version": x} for p, x in packages.items()]}, SCANNER, 200)
        self.running[dep] = dict(packages)
        now = {aid for p, x in packages.items() for aid in self.adv_by_pkg[p] if inside(x, self.advisories[aid]["ranges"])}
        for (d, aid) in [k for k in self.opened if k[0] == dep]:
            if aid not in now:
                del self.opened[(d, aid)]
        for aid in now:
            self.opened.setdefault((dep, aid), day)

    def exposure(self, d, aid, top):
        a = self.advisories[aid]
        fb = self.opened[(d, aid)] + fix_days(a["sev"])
        return {"deployment_id": d, "advisory_id": aid, "ecosystem": "plain", "package": a["pkg"], "version": self.running[d][a["pkg"]], "via": [a["pkg"]],
                "opened_day": self.opened[(d, aid)], "fix_by": fb,
                "exploited": a["exploited"] is not None, "overdue": top > fb}

    def want_summary(self):
        top = self.day
        rows = [self.exposure(d, aid, top) for d, aid in self.opened]
        risk = sum(weight(self.deps[e["deployment_id"]]["crit"], self.advisories[e["advisory_id"]]["sev"],
                          self.advisories[e["advisory_id"]]["exploited"], top, e["fix_by"]) for e in rows)
        return {"day": top, "open_exposures": len(rows), "overdue": sum(e["overdue"] for e in rows),
                "exploited_open": sum(e["exploited"] for e in rows), "risk": risk}

    def all_exposures(self):
        out, after = [], None
        while True:
            path = "/exposures?limit=500" + (f"&after={q(after)}" if after else "")
            page = self.read(path)
            out.extend(page["exposures"])
            if not page["has_more"]:
                return out
            after = f"{out[-1]['deployment_id']}/{out[-1]['advisory_id']}"

    def check_reads(self, tc):
        tc.assertEqual(self.read("/summary"), self.want_summary())
        want = [self.exposure(d, aid, self.day) for d, aid in sorted(self.opened)]
        tc.assertEqual(self.all_exposures(), want)

    def plan_violations(self, plan, day, slots):
        bad = []
        ups = plan["upgrades"]
        if len(ups) > slots:
            bad.append(f"{len(ups)} upgrades for {slots} slots")
        seen = set()
        for u in ups:
            d, p, ver = u["deployment_id"], u["package"], u["version"]
            if (d, p) in seen:
                bad.append(f"two upgrades of {d}/{p}")
            seen.add((d, p))
            if d not in self.deps or day % 7 not in self.deps[d]["windows"]:
                bad.append(f"{d}: no window on day {day}")
            elif p not in self.running[d]:
                bad.append(f"{d} does not run {p}")
            elif ver not in self.released[p] or v(ver) <= v(self.running[d][p]):
                bad.append(f"{d}/{p}: {ver} is not a newer release than {self.running[d][p]}")
        if len(ups) < slots:
            for d, aid in self.opened:
                p = self.advisories[aid]["pkg"]
                if (d, p) in seen or day % 7 not in self.deps[d]["windows"]:
                    continue
                best = self.best_out.get((p, aid))
                if best is not None and v(best) > v(self.running[d][p]):
                    bad.append(f"short plan {len(ups)}/{slots} leaves {d}/{aid} open; {p} {best} closes it")
                    break
        return bad

    # --- building ---------------------------------------------------------------------------
    def ranges_for(self, pkg):
        vs = self.versions[pkg]
        rng = self.rng
        kind = rng.random()
        if kind < 0.1:
            return [(None, None)]                          # no fix at all
        if kind < 0.2:
            return [(vs[rng.randint(0, 5)], None)]         # no fix above
        n = rng.randint(1, 10)
        cuts = sorted(rng.sample(range(VERSIONS), min(VERSIONS, 2 * n)))
        out = []
        for i in range(0, len(cuts) - 1, 2):
            lo, hi = cuts[i], cuts[i + 1]
            out.append((None if (i == 0 and rng.random() < 0.3) else vs[lo], vs[hi]))
        return out or [(None, vs[1])]

    def build(self, late_share=0.0):
        """Every package, release, advisory and scan; a share of releases and advisories comes later."""
        self.reset()
        rng = self.rng
        early, self.late = [], []
        for p in self.pkgs:
            for j, ver in enumerate(self.versions[p]):
                (self.late if j >= VERSIONS - int(VERSIONS * late_share) else early).append(("r", p, ver))
        advs = []
        for i in range(ADVISORIES):
            p = self.pkgs[i % PACKAGES]
            sev = [0, 39, 40, 69, 70, 89, 90, 100][i % 8] if i < 80 else rng.randint(0, 100)
            item = ("a", f"ADV-{i:04d}", p, self.ranges_for(p), sev)
            (self.late if rng.random() < late_share else advs).append(item)
        with ThreadPoolExecutor(16) as pool:
            list(pool.map(lambda r: self.send("/releases", {"package": r[1], "version": r[2], "day": 0}, FEED, 201), early))
        for _, p, ver in early:
            self.released[p].append(ver)
        for d in self.deps:
            pk = rng.sample(self.pkgs, PER_DEP)
            self.running[d] = {p: rng.choice(self.released[p]) for p in pk}
        with ThreadPoolExecutor(16) as pool:
            list(pool.map(lambda d: self.send(f"/deployments/{q(d)}/scans", {"day": 0, "packages": [
                {"package": p, "version": x} for p, x in self.running[d].items()]}, SCANNER, 200), list(self.deps)))
        for _, aid, p, ranges, sev in advs:
            self.advisory(aid, p, ranges, sev, 0)
        for p in self.pkgs:
            self.refresh_best(p)


class TestScale(unittest.TestCase):
    def test_hard_search_full_volume(self):
        """S-1.5 S-1.3 S-1.4 S-1.12 S-1.11 S-1.64 S-1.73: plans at every declared count"""
        f = Fleet(11)
        f.build()
        self.assertEqual(sum(len(x) for x in f.released.values()), PACKAGES * VERSIONS)
        f.check_reads(self)
        for day, slots in ((1, 1000), (2, 50), (3, 1), (4, 0), (5, 400)):
            f.day = day
            a = post("/plans", {"day": day, "slots": slots}, OPS)
            self.assertEqual(a.status, 201, a)
            self.assertLess(a.seconds, LIMIT, f"plan day {day} slots {slots}")
            plan = a.json["plan"]
            self.assertEqual((plan["day"], plan["slots"]), (day, slots))
            self.assertEqual(f.plan_violations(plan, day, slots), [], f"day {day} slots {slots}")
        f.check_reads(self)
        self.assertLess(f.slowest, LIMIT)

    def test_bounds_all_at_once(self):
        """S-1.12 S-1.11 S-1.13 S-1.6 S-1.59 S-1.72 S-1.73 S-1.84: every declared bound at once over 180 days"""
        f = Fleet(23)
        f.build(late_share=0.2)
        rng = f.rng
        late = f.late
        rng.shuffle(late)
        per_day = len(late) // (DAYS - 1) + 1
        for day in range(1, DAYS):
            f.day = day
            todays, late = late[:per_day], late[per_day:]
            for item in todays:
                if item[0] == "r":
                    f.release(item[1], item[2], day)
                    f.refresh_best(item[1])
                else:
                    f.advisory(item[1], item[2], item[3], item[4], day)
                    f.refresh_best(item[2])
            if rng.random() < 0.3:
                flaggable = [a for a, r in f.advisories.items() if r["exploited"] is None]
                if flaggable:
                    aid = rng.choice(flaggable)
                    f.send(f"/advisories/{q(aid)}/exploited", {"day": day}, FEED, 200)
                    f.advisories[aid]["exploited"] = day
            if rng.random() < 0.2:
                d = rng.choice(list(f.deps))
                change = {"day": day, "criticality": rng.randint(1, 5)}
                if rng.random() < 0.5:
                    change["windows"] = sorted(rng.sample(range(7), rng.randint(1, 4)))
                f.send(f"/deployments/{q(d)}/changes", change, OPS, 200)
                f.deps[d]["crit"] = change["criticality"]
                f.deps[d]["windows"] = change.get("windows", f.deps[d]["windows"])
            slots = rng.choice([0, 5, 20, 60, 1000])
            a = post("/plans", {"day": day, "slots": slots}, OPS)
            self.assertEqual(a.status, 201, a)
            self.assertLess(a.seconds, LIMIT, f"plan day {day}")
            plan = a.json["plan"]
            self.assertEqual(f.plan_violations(plan, day, slots), [], f"day {day} slots {slots}")
            touched = {}
            for u in plan["upgrades"]:
                if rng.random() < 0.85:          # most teams carry out the plan
                    touched.setdefault(u["deployment_id"], dict(f.running[u["deployment_id"]]))[u["package"]] = u["version"]
            for d in rng.sample(list(f.deps), 2):  # teams deploying on their own
                run = touched.setdefault(d, dict(f.running[d]))
                p = rng.choice(list(run))
                run[p] = rng.choice(f.released[p])
            for d, run in touched.items():
                f.scan(d, run, day)
            if day % 45 == 0:
                f.check_reads(self)
        f.check_reads(self)
        self.assertLess(f.slowest, LIMIT)
        # 50 requests in flight against the full state
        deps = list(f.deps)
        answers = []

        def one(i):
            if i % 5 == 0:
                d = deps[i]
                a = post(f"/deployments/{q(d)}/scans", {"day": f.day, "packages": [
                    {"package": p, "version": x} for p, x in f.running[d].items()]}, SCANNER)
                want = 200
            elif i % 5 == 1:
                a = get("/summary")
                want = 200
            elif i % 5 == 2:
                a = get(f"/deployments/{q(deps[i])}", f"tok-{f.deps[deps[i]]['team']}")
                want = 200
            else:
                a = get("/exposures?limit=500")
                want = 200
            answers.append((i, a, want))
        barrier = threading.Barrier(50)

        def run(i):
            barrier.wait()
            one(i)
        ts = [threading.Thread(target=run, args=(i,)) for i in range(50)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        for i, a, want in answers:
            self.assertEqual(a.status, want, a)
            self.assertLess(a.seconds, LIMIT, f"request {i} in a burst of 50")
        self.assertEqual(len(answers), 50)


if __name__ == "__main__":
    unittest.main()
