"""Plan tests of stage 1: rules 3 and 4 of §1 (S-1.3 S-1.4 S-1.5), §10 and the design case of an
exposure with no fix next to one with a fix."""
from __future__ import annotations

import unittest

from kit import (FEED, OPS, SCANNER, advisory, check_plan, exposures, get, ok, post, release, reset,
                 scan, world)

ALL = [0, 1, 2, 3, 4, 5, 6]


def err(a, status, code):
    assert a.status == status and a.code == code, f"expected {status} {code}, got {a}"


class TestPlanAnswer(unittest.TestCase):
    def setUp(self):
        reset()

    def test_plan_answer_one_per_day(self):
        """S-1.67 S-1.68 S-1.70 S-1.1"""
        release("libz", "1.0.0", 0)
        release("libz", "1.2.0", 0)
        scan("d1", {"libz": "1.0.0"}, 0)
        advisory("A1", "libz", [(None, "1.2.0")], 75, 0)
        a = ok(post("/plans", {"day": 7, "slots": 12}, OPS), 201)
        self.assertEqual(a, {"plan": {"day": 7, "slots": 12,
                                      "upgrades": [{"deployment_id": "d1", "ecosystem": "plain", "package": "libz", "version": "1.2.0"}]}})
        err(post("/plans", {"day": 7, "slots": 3}, OPS), 409, "already_planned")
        d = ok(get("/deployments/d1"), 200)["deployment"]
        self.assertEqual(d["packages"], [{"ecosystem": "plain", "package": "libz", "version": "1.0.0"}])
        self.assertEqual(len(exposures()), 1)
        for body in ({"day": 8, "slots": -1}, {"day": 8, "slots": 1001}, {"day": 8, "slots": "1"}, {"day": 8},
                     {"day": 8, "slots": 1.5}, {"day": 8, "slots": 1, "x": 1}, {"day": 8, "slots": None}):
            err(post("/plans", body, OPS), 422, "validation_failed")
        self.assertEqual(ok(post("/plans", {"day": 8, "slots": 1000}, OPS), 201)["plan"]["slots"], 1000)
        self.assertEqual(ok(post("/plans", {"day": 9, "slots": 0}, OPS), 201)["plan"]["upgrades"], [])

    def test_windows_packages_newer(self):
        """S-1.3 S-1.19 S-1.4 S-1.5 S-1.69"""
        reset(world(teams=["t1"], deployments=[("d1", "t1", 3, [3]), ("d2", "t1", 3, [0, 6]), ("d3", "t1", 1, ALL)]))
        for ver in ("0.9.0", "1.0.0", "1.1.0", "1.2.0", "2.0.0"):
            release("libz", ver, 0)
        release("other", "1.0.0", 0)
        for d in ("d1", "d2"):
            scan(d, {"libz": "1.0.0", "other": "1.0.0"}, 0)
        scan("d3", {"other": "1.0.0"}, 0)
        advisory("A1", "libz", [("0.9.0", "1.2.0")], 90, 0)
        advisory("A2", "other", [(None, None)], 90, 0)
        # day 10: 10 mod 7 = 3: only d1 has a window
        plan = ok(post("/plans", {"day": 10, "slots": 5}, OPS), 201)["plan"]
        self.assertEqual({(u["deployment_id"], u["package"]) for u in plan["upgrades"]}, {("d1", "libz")})
        self.assertIn(plan["upgrades"][0]["version"], ("1.2.0", "2.0.0"))
        # day 13: 13 mod 7 = 6: d2 and d3, d3 does not run libz; nothing closes A2
        plan = ok(post("/plans", {"day": 13, "slots": 5}, OPS), 201)["plan"]
        for u in plan["upgrades"]:
            self.assertIn(u["deployment_id"], ("d2", "d3"))
            self.assertNotEqual((u["deployment_id"], u["package"]), ("d3", "libz"))
        self.assertIn(("d2", "libz"), {(u["deployment_id"], u["package"]) for u in plan["upgrades"]})
        # day 11: 4: nobody
        self.assertEqual(ok(post("/plans", {"day": 11 + 7, "slots": 5}, OPS), 201)["plan"]["upgrades"], [])

    def test_slots_bound_and_one_per_package(self):
        """S-1.4 S-1.5"""
        reset(world(teams=["t1"], deployments=[(f"d{i}", "t1", 1 + i % 5, ALL) for i in range(6)]))
        for ver in ("1.0.0", "1.1.0", "1.2.0"):
            release("libz", ver, 0)
        for i in range(6):
            scan(f"d{i}", {"libz": "1.0.0"}, 0)
        advisory("A1", "libz", [(None, "1.1.0")], 50, 0)
        advisory("A2", "libz", [(None, "1.2.0")], 60, 0)
        plan = ok(post("/plans", {"day": 1, "slots": 4}, OPS), 201)["plan"]
        self.assertEqual(len(plan["upgrades"]), 4)
        pairs = [(u["deployment_id"], u["package"]) for u in plan["upgrades"]]
        self.assertEqual(len(pairs), len(set(pairs)))
        plan = ok(post("/plans", {"day": 2, "slots": 20}, OPS), 201)["plan"]
        pairs = [(u["deployment_id"], u["package"]) for u in plan["upgrades"]]
        self.assertEqual(sorted(pairs), sorted({(f"d{i}", "libz") for i in range(6)}))

    def test_two_packages_one_deployment(self):
        """S-1.4 S-1.5: one upgrade per deployment and package, not per deployment"""
        for pkg in ("liba", "libb"):
            release(pkg, "1.0.0", 0)
            release(pkg, "2.0.0", 0)
        scan("d1", {"liba": "1.0.0", "libb": "1.0.0"}, 0)
        advisory("A1", "liba", [(None, "2.0.0")], 50, 0)
        advisory("A2", "libb", [(None, "2.0.0")], 50, 0)
        advisory("A3", "libb", [("0.5.0", "1.5.0")], 50, 0)
        plan = ok(post("/plans", {"day": 1, "slots": 5}, OPS), 201)["plan"]
        self.assertEqual(sorted((u["deployment_id"], u["package"], u["version"]) for u in plan["upgrades"]),
                         [("d1", "liba", "2.0.0"), ("d1", "libb", "2.0.0")])

    def test_changed_windows_used_by_plan(self):
        """S-1.55 S-1.3"""
        reset(world(teams=["t1"], deployments=[("d1", "t1", 3, [0])]))
        release("libz", "1.0.0", 0)
        release("libz", "2.0.0", 0)
        scan("d1", {"libz": "1.0.0"}, 0)
        advisory("A1", "libz", [(None, "2.0.0")], 50, 0)
        self.assertEqual(ok(post("/plans", {"day": 1, "slots": 3}, OPS), 201)["plan"]["upgrades"], [])
        ok(post("/deployments/d1/changes", {"day": 2, "windows": [3]}, OPS), 200)
        self.assertEqual(len(ok(post("/plans", {"day": 3, "slots": 3}, OPS), 201)["plan"]["upgrades"]), 1)
        self.assertEqual(ok(post("/plans", {"day": 7, "slots": 3}, OPS), 201)["plan"]["upgrades"], [])

    def test_no_closing_version_is_not_needed(self):
        """S-1.5 S-1.69: a plan may be short when nothing closes"""
        release("libz", "1.0.0", 0)
        release("libz", "1.1.0", 0)
        scan("d1", {"libz": "1.0.0"}, 0)
        advisory("A1", "libz", [(None, None)], 50, 0)
        plan = ok(post("/plans", {"day": 1, "slots": 5}, OPS), 201)["plan"]
        for u in plan["upgrades"]:
            self.assertEqual((u["deployment_id"], u["package"], u["version"]), ("d1", "libz", "1.1.0"))


class NoFixBesideFix(unittest.TestCase):
    """K exposures with no fix, heavier, next to one with a fix (S-1.5 S-1.3 S-1.69)."""

    def run_k(self, k: int, newer_inside: bool):
        deps = [(f"n{i:03d}", "t1", 5, ALL) for i in range(k)] + [("z-fix", "t1", 1, ALL)]
        reset(world(teams=["t1"], deployments=deps))
        rel = {"heavy": ["1.0.0"] + (["1.5.0", "1.9.0"] if newer_inside else []),
               "light": ["1.0.0", "1.1.0", "1.3.0"]}
        for p, vers in rel.items():
            for ver in vers:
                release(p, ver, 0)
        for i in range(k):
            scan(f"n{i:03d}", {"heavy": "1.0.0", "light": "1.3.0"}, 0)
        scan("z-fix", {"light": "1.0.0", "heavy": "1.0.0"}, 0)
        advisory("H1", "heavy", [(None, None)], 100, 0)            # no version is outside it
        advisory("H2", "heavy", [("1.0.0", "1.5.0"), ("1.5.0", "2.0.0")], 100, 0)  # every release inside
        advisory("L1", "light", [("1.0.0", "1.1.0"), ("1.1.0", "1.2.0")], 1, 0)   # only 1.3.0 closes it
        ok(post("/advisories/H1/exploited", {"day": 0}, FEED), 200)
        running = {f"n{i:03d}": {"heavy": "1.0.0", "light": "1.3.0"} for i in range(k)}
        running["z-fix"] = {"light": "1.0.0", "heavy": "1.0.0"}
        windows = {d: ALL for d, *_ in deps}
        ranges = {"H1": [(None, None)], "H2": [("1.0.0", "1.5.0"), ("1.5.0", "2.0.0")],
                  "L1": [("1.0.0", "1.1.0"), ("1.1.0", "1.2.0")]}
        open_exp = [(e["deployment_id"], e["advisory_id"], e["package"]) for e in exposures()]
        self.assertEqual(len(open_exp), 2 * (k + 1) + 1)
        for day, slots in ((1, 1), (2, k + 1), (3, k + 2), (4, 1000)):
            plan = ok(post("/plans", {"day": day, "slots": slots}, OPS), 201)["plan"]
            bad = check_plan(plan, day, slots, running, windows, rel, open_exp, ranges)
            self.assertEqual(bad, [], f"k={k} day={day} slots={slots}: {plan}")
            # the one pair that can close something must be on every plan with a free slot for it
            pairs = [(u["deployment_id"], u["package"]) for u in plan["upgrades"]]
            if not newer_inside or slots > k + 1:
                self.assertIn(("z-fix", "light"), pairs, f"k={k} slots={slots}")

    def test_no_fix_beside_fix_k1(self):
        """S-1.5"""
        self.run_k(1, False)
        self.run_k(1, True)

    def test_no_fix_beside_fix_k10(self):
        """S-1.5"""
        self.run_k(10, False)
        self.run_k(10, True)

    def test_no_fix_beside_fix_k100(self):
        """S-1.5"""
        self.run_k(100, False)
        self.run_k(100, True)


if __name__ == "__main__":
    unittest.main()
