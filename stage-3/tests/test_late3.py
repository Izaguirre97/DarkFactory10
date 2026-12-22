"""Late tests of stage 3 (after the seal), from the verdict on 8009a0a: rule 4 with requirement sets
larger than a search might expect, and deployments whose versions after the plan are equal while one
of them has already moved a package. Each plan is judged by the oracle of kit3 (check_plan3), so
every plan that rules 3 and 4 allow passes; each docstring names its statement ids."""
from __future__ import annotations

import itertools
import unittest

from kit import reset, world
from kit3 import req
from test_stage3 import Base

ALL = [0, 1, 2, 3, 4, 5, 6]


class TestLate3(Base):
    def fleet(self, ids):
        self.setUp()   # a fresh oracle picture for each sub-test
        reset(world(teams=["t1"], deployments=[(d, "t1", 3, ALL) for d in ids]))

    def test_rule4_set_of_nine_upgrades(self):
        """S-3.15 S-3.14 S-3.44: the only closing set moves libz and the 8 packages that require it below 2.0.0"""
        self.fleet(["d1"])
        cl = [f"c{i}" for i in range(1, 9)]
        self.rel("wren", "libz", "1.0.0", 0)
        self.rel("wren", "libz", "2.0.0", 0)
        for c in cl:
            self.rel("wren", c, "1.0.0", 0, [req("libz", None, "2.0.0")])
            self.rel("wren", c, "2.0.0", 0, [req("libz", "2.0.0", None)])
        self.scan("d1", [("wren", "libz", "1.0.0")] + [("wren", c, "1.0.0") for c in cl], 0)
        self.advise("A", "wren", "libz", [(None, "2.0.0")], 90, 0)
        p = self.plan_ok(0, 9)
        self.assertEqual(len(p["upgrades"]), 9, p)

    def test_rule4_set_with_choices(self):
        """S-3.15 S-3.14: 12 packages require libz below 2.0.0, each with two newer releases that need libz 2.0.0;
        any set moving libz and all 12 (to either release) closes the exposure"""
        self.fleet(["d1"])
        cl = [f"c{i:02d}" for i in range(1, 13)]
        self.rel("wren", "libz", "1.0.0", 0)
        self.rel("wren", "libz", "2.0.0", 0)
        for c in cl:
            self.rel("wren", c, "1.0.0", 0, [req("libz", None, "2.0.0")])
            for v in ("2.0.0", "2.1.0"):
                self.rel("wren", c, v, 0, [req("libz", "2.0.0", None)])
        self.scan("d1", [("wren", "libz", "1.0.0")] + [("wren", c, "1.0.0") for c in cl], 0)
        self.advise("A", "wren", "libz", [(None, "2.0.0")], 90, 0)
        p = self.plan_ok(0, 13)
        self.assertEqual(len(p["upgrades"]), 13, p)

    def test_rule4_set_with_distinct_choices(self):
        """S-3.15 S-3.14: as test_rule4_set_with_choices, but each package's second newer release also requires
        xx, which d1 runs; both releases are allowed, so any set moving libz and all 12 closes the exposure"""
        self.fleet(["d1"])
        cl = [f"c{i:02d}" for i in range(1, 13)]
        for p, v in (("libz", "1.0.0"), ("libz", "2.0.0"), ("xx", "1.0.0")):
            self.rel("wren", p, v, 0)
        for c in cl:
            self.rel("wren", c, "1.0.0", 0, [req("libz", None, "2.0.0")])
            self.rel("wren", c, "2.0.0", 0, [req("libz", "2.0.0", None)])
            self.rel("wren", c, "2.1.0", 0, [req("libz", "2.0.0", None), req("xx")])
        self.scan("d1", [("wren", "libz", "1.0.0"), ("wren", "xx", "1.0.0")] + [("wren", c, "1.0.0") for c in cl], 0)
        self.advise("A", "wren", "libz", [(None, "2.0.0")], 90, 0)
        p = self.plan_ok(0, 13)
        self.assertEqual(len(p["upgrades"]), 13, p)

    def equal_after(self, ids):
        self.fleet(ids)
        self.rel("wren", "app", "1.0.0", 0)
        self.rel("wren", "app", "2.0.0", 0, [req("libz", "3.0.0", None)])
        for v in ("1.0.0", "2.0.0", "3.0.0"):
            self.rel("wren", "libz", v, 0)
        self.scan("db", [("wren", "app", "1.0.0"), ("wren", "libz", "1.0.0")], 0)
        for d in ids:
            if d != "db":
                self.scan(d, [("wren", "app", "1.0.0"), ("wren", "libz", "2.0.0")], 0)
        self.advise("Adv1", "wren", "libz", [(None, "2.0.0")], 50, 0)
        self.advise("Adv2", "wren", "app", [(None, "2.0.0")], 5, 0)
        self.advise("Adv3", "wren", "libz", [("3.0.0", None)], 95, 0)

    def test_rule4_equal_versions_after_the_plan(self):
        """S-3.15 S-3.44: da runs after the plan what db runs once db's libz moved; da's set still counts, in any reset order"""
        for ids in (["db", "da"], ["da", "db"]):
            with self.subTest(order=ids):
                self.equal_after(ids)
                self.plan_ok(0, 3)

    def test_rule3_one_upgrade_per_package_with_sets(self):
        """S-2.21 S-3.17 S-3.15: three deployments, two with equal versions; one upgrade per deployment and package, in any reset order"""
        for ids in itertools.permutations(["da", "db", "dc"]):
            with self.subTest(order=ids):
                self.equal_after(list(ids))
                self.plan_ok(0, 3)
                self.plan_ok(1, 4)


if __name__ == "__main__":
    unittest.main()
