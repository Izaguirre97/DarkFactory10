"""Conformity tests of stage 2: ecosystems, versions, shared slots, yanks, freezes, the import of a
stage-1 document, the dashboard (verification/statements-2.md; each docstring names its ids)."""
from __future__ import annotations

import json
import os
import re
import unittest

from kit import (FEED, OPS, SCANNER, advisory, get, key, ok, post, q, release, request, reset, scan,
                 world)
from kit2 import (advisory2, check_plan2, compare, entries, plan, release2, scan2, valid)
from kit import exposures

ALL = [0, 1, 2, 3, 4, 5, 6]
HERE = os.path.dirname(os.path.abspath(__file__))


def err(a, status, code):
    assert a.status == status and a.code == code, f"expected {status} {code}, got {a}"
    assert isinstance(a.json["error"].get("message"), str), f"error without message text: {a}"


def pairs(rows):
    return [(e["deployment_id"], e["advisory_id"]) for e in rows]


class Base(unittest.TestCase):
    def setUp(self):
        reset()


# --- ecosystems -------------------------------------------------------------------------------

class TestEcosystems(Base):
    def test_default_and_invalid_ecosystem(self):
        """S-2.2 S-2.4"""
        a = post("/releases", {"package": "libz", "version": "1.0.0", "day": 0}, FEED)
        self.assertEqual(ok(a, 201), {"release": {"ecosystem": "plain", "package": "libz", "version": "1.0.0", "day": 0, "requires": []}})
        a = post("/releases", {"ecosystem": "plain", "package": "libz", "version": "1.1.0", "day": 0}, FEED)
        self.assertEqual(ok(a, 201)["release"]["ecosystem"], "plain")
        for bad in ("Plain", "", "npm", "wren ", 1, ["wren"], {"x": 1}):
            err(post("/releases", {"ecosystem": bad, "package": "libz", "version": "1.2.0", "day": 0}, FEED), 422, "validation_failed")
            err(post("/advisories", {"advisory_id": "A1", "ecosystem": bad, "package": "libz",
                                     "ranges": [{"introduced": None, "fixed": None}], "severity": 50, "likelihood": 1, "day": 0}, FEED),
                422, "validation_failed")
            err(post("/deployments/d1/scans", {"day": 0, "packages": [{"ecosystem": bad, "package": "libz", "version": "1.0.0"}]}, SCANNER),
                422, "validation_failed")
        self.assertEqual(ok(get("/deployments/d1"), 200)["deployment"]["last_scan_day"], None)
        err(get("/advisories/A1"), 404, "not_found")

    def test_records_carry_ecosystem(self):
        """S-2.4 S-2.1 S-2.20"""
        release2("heron", "libz", "1.9", 0)
        release2("heron", "libz", "2.0", 0)
        a = advisory2("A1", "heron", "libz", [(None, "2.0")], 75, 0, likelihood=30)
        want = {"advisory": {"advisory_id": "A1", "ecosystem": "heron", "package": "libz",
                             "ranges": [{"introduced": None, "fixed": "2.0"}], "severity": 75, "likelihood": 30,
                             "published_day": 0, "exploited_day": None}}
        self.assertEqual(a, want)
        self.assertEqual(ok(get("/advisories/A1"), 200), want)
        d = scan2("d1", [("heron", "libz", "1.9")], 0)["deployment"]
        self.assertEqual(d["packages"], [{"ecosystem": "heron", "package": "libz", "version": "1.9"}])
        self.assertEqual(exposures(), [{"deployment_id": "d1", "advisory_id": "A1", "ecosystem": "heron", "package": "libz",
                                        "version": "1.9", "via": ["libz"], "opened_day": 0, "fix_by": 30, "exploited": False, "overdue": False}])
        p = plan(0, 1)
        self.assertEqual(p, {"day": 0, "slots": 1, "upgrades": [{"deployment_id": "d1", "ecosystem": "heron",
                                                                 "package": "libz", "version": "2.0"}]})

    def test_same_name_two_ecosystems(self):
        """S-2.1 S-2.3"""
        for eco in ("plain", "wren", "crane"):
            release2(eco, "libz", "1.0.0", 0)
        release2("heron", "libz", "1.0", 0)
        err(post("/releases", {"ecosystem": "wren", "package": "libz", "version": "1.0.0", "day": 0}, FEED), 409, "already_released")
        advisory2("A1", "crane", "libz", [(None, None)], 50, 0)
        d = scan2("d1", [("wren", "libz", "1.0.0"), ("crane", "libz", "1.0.0"), (None, "libz", "1.0.0")], 1)["deployment"]
        self.assertEqual(d["packages"], [{"ecosystem": "crane", "package": "libz", "version": "1.0.0"},
                                         {"ecosystem": "plain", "package": "libz", "version": "1.0.0"},
                                         {"ecosystem": "wren", "package": "libz", "version": "1.0.0"}])
        got = exposures()
        self.assertEqual([(e["deployment_id"], e["advisory_id"], e["ecosystem"]) for e in got], [("d1", "A1", "crane")])
        err(post("/deployments/d2/scans", {"day": 1, "packages": entries([("crane", "libz", "1.0.0"), ("crane", "libz", "1.0.0")])},
                 SCANNER), 422, "validation_failed")
        err(post("/deployments/d2/scans", {"day": 1, "packages": entries([(None, "libz", "1.0.0"), ("plain", "libz", "1.0.0")])},
                 SCANNER), 422, "validation_failed")
        err(post("/deployments/d2/scans", {"day": 1, "packages": entries([("heron", "libz", "2.0")])}, SCANNER), 409, "unknown_release")
        release2("crane", "libz", "2.0", 1)
        err(post("/deployments/d2/scans", {"day": 1, "packages": entries([("wren", "libz", "2.0.0")])}, SCANNER), 409, "unknown_release")
        advisory2("A2", "wren", "libz", [(None, "1.0.1")], 50, 2)
        self.assertEqual(sorted((e["advisory_id"], e["ecosystem"]) for e in exposures()), [("A1", "crane"), ("A2", "wren")])

    def test_packages_order(self):
        """S-2.5"""
        items = [("wren", "b", "1.0.0"), ("plain", "m", "1.0.0"), ("heron", "a", "1.0"), ("crane", "zz", "1.0"),
                 ("crane", "a", "1"), ("plain", "a", "1.0.0"), ("wren", "a-b", "1.0.0")]
        for eco, p, ver in items:
            release2(eco, p, ver, 0)
        d = scan2("d1", items, 0)["deployment"]
        self.assertEqual([(e["ecosystem"], e["package"]) for e in d["packages"]],
                         [("crane", "a"), ("crane", "zz"), ("heron", "a"), ("plain", "a"), ("plain", "m"), ("wren", "a-b"), ("wren", "b")])
        self.assertEqual(ok(get("/deployments/d1"), 200)["deployment"]["packages"], d["packages"])

    def test_exposures_filter(self):
        """S-2.6"""
        reset(world(teams=["t1", "t2"], deployments=[("d1", "t1", 3, ALL), ("d2", "t2", 2, ALL), ("d3", "t1", 1, ALL)]))
        release2("heron", "libz", "1.0", 0)
        release2("crane", "libz", "1.0", 0)
        release2("plain", "libz", "1.0.0", 0)
        scan2("d1", [("heron", "libz", "1.0"), ("crane", "libz", "1.0"), ("plain", "libz", "1.0.0")], 0)
        scan2("d2", [("heron", "libz", "1.0")], 0)
        scan2("d3", [("heron", "libz", "1.0")], 0)
        advisory2("H", "heron", "libz", [(None, None)], 50, 0)
        advisory2("C", "crane", "libz", [(None, None)], 50, 0)
        advisory2("P", None, "libz", [(None, None)], 50, 0)
        self.assertEqual(pairs(exposures(ecosystem="heron")), [("d1", "H"), ("d2", "H"), ("d3", "H")])
        self.assertEqual(pairs(exposures(ecosystem="crane")), [("d1", "C")])
        self.assertEqual(pairs(exposures(ecosystem="plain")), [("d1", "P")])
        self.assertEqual(exposures(ecosystem="wren"), [])
        self.assertEqual(pairs(exposures(ecosystem="heron", deployment_id="d2")), [("d2", "H")])
        self.assertEqual(pairs(exposures(token="tok-t1", ecosystem="heron")), [("d1", "H"), ("d3", "H")])
        page = ok(get("/exposures?ecosystem=heron&limit=1"), 200)
        self.assertEqual((pairs(page["exposures"]), page["has_more"]), ([("d1", "H")], True))
        page = ok(get("/exposures?ecosystem=heron&limit=1&after=" + q("d1/H")), 200)
        self.assertEqual((pairs(page["exposures"]), page["has_more"]), ([("d2", "H")], True))
        page = ok(get("/exposures?ecosystem=crane&limit=5&after=" + q("d1/C")), 200)
        self.assertEqual((page["exposures"], page["has_more"]), ([], False))
        for bad in ("Heron", "npm", "heron%20", "plain,wren"):
            err(get("/exposures?ecosystem=" + bad), 422, "validation_failed")
        err(get("/exposures?ecosystem=Heron", "tok-t1"), 422, "validation_failed")


# --- versions ---------------------------------------------------------------------------------

VALID = {
    "plain": ["0.0.0", "1.2.3", "999999999.0.999999999"],
    "wren": ["1.4.0", "1.4.0-rc.2", "1.4.0+exp.7", "1.4.0-rc.2+exp.7", "1.0.0-0", "1.0.0+01", "1.0.0-a-b.c--",
             "1.0.0-0a", "999999999.0.0", "1.0.0-x.999999999", "0.0.0+-"],
    "heron": ["2.0", "1.4.2", "1!0.3", "2.0rc1", "2.0.post3", "3.1.dev0", "0", "1.2.3.4.5", "2.0a0", "2.0b12",
              "999999999!1"],
    "crane": ["1.2", "1.2-3", "2:0.9~rc1-1", "1.10+dfsg.1", "0001", "1.0-~", "1.0-a", "1~", "1:1", "9A.b+c~d",
              "1.000000001"],
}
INVALID = {
    "plain": ["1.0", "1.0.0-rc.1", "01.0.0", "1.0.0.0", "1000000000.0.0", "v1.0.0", "1.0.0 ", ""],
    "wren": ["1.0", "01.0.0", "1.0.0-01", "1.0.0-", "1.0.0+", "1.0.0-a..b", "1.0.0-a_b", "1.0.0+a+b",
             "1.0.0-1234567890", "v1.0.0", "1000000000.0.0", "1.0.0-rc.1 ", "1.0.0+exp.7-rc.1+x", ""],
    "heron": ["1.2.3.4.5.6", "1.0rc", "1.0.post", "1.0-1", "1.0c1", "1.0a1.post1", "01.0", "1.0rc01",
              "v1", "1.0.dev", "!1.0", "1!", "1.0a1b", "1.0.rc1", "1.0post1", "1.0.a1", "01!1.0", "1.0.0-rc.1",
              "1.1234567890", ""],
    "crane": ["a1.0", "1.0-", "1.0_1", "01:1.0", ":1.0", "1.0-1-2", "1.0 ", "1.1234567890", "1:", "1:a",
              "-1", "1.0-1:2", "1.0-12345678901", ""],
}


class TestVersions(Base):
    def test_syntax_per_ecosystem(self):
        """S-2.8 S-2.12 S-2.13 S-2.15 S-2.17"""
        i = 0
        for eco, texts in VALID.items():
            for t in texts:
                assert valid(eco, t), (eco, t)
                i += 1
                release2(eco, f"v{i}", t, 0)
        for eco, texts in INVALID.items():
            for t in texts:
                assert not valid(eco, t), (eco, t)
                i += 1
                err(post("/releases", {"ecosystem": eco, "package": f"v{i}", "version": t, "day": 0}, FEED), 422, "validation_failed")
        # the same text in another ecosystem
        err(post("/releases", {"ecosystem": "heron", "package": "x", "version": "1.0.0-rc.1", "day": 0}, FEED), 422, "validation_failed")
        err(post("/releases", {"package": "x", "version": "2.0", "day": 0}, FEED), 422, "validation_failed")
        release2("crane", "x", "2.0", 0)
        err(post("/deployments/d1/scans", {"day": 0, "packages": entries([("heron", "x", "1.0.0-rc.1")])}, SCANNER), 422, "validation_failed")
        err(post("/deployments/d1/scans", {"day": 0, "packages": entries([("crane", "x", "a2.0")])}, SCANNER), 422, "validation_failed")

    def test_length_limit(self):
        """S-2.8 (64 characters)"""
        cases = {"wren": ("1.0.0-" + "a" * 58, "1.0.0-" + "a" * 59),
                 "heron": ("1!" + ".".join(["999999999"] * 5) + ".post99999999", "1!" + ".".join(["999999999"] * 5) + ".post999999999"),
                 "crane": ("1" + "a" * 63, "1" + "a" * 64)}
        for n, (eco, (good, bad)) in enumerate(cases.items()):
            self.assertEqual((len(good), len(bad)), (64, 65))
            self.assertEqual(release2(eco, f"l{n}", good, 0)["release"]["version"], good)
            err(post("/releases", {"ecosystem": eco, "package": f"m{n}", "version": bad, "day": 0}, FEED), 422, "validation_failed")
            err(post("/advisories", {"advisory_id": f"L{n}", "ecosystem": eco, "package": "p",
                                     "ranges": [{"introduced": None, "fixed": bad}], "severity": 5, "likelihood": 1, "day": 0}, FEED),
                422, "validation_failed")
            advisory2(f"G{n}", eco, "p", [(None, good)], 5, 0)

    def order(self, eco, chain):
        for a, b in zip(chain, chain[1:]):
            assert compare(eco, a, b) < 0, (eco, a, b)
        n = 0
        for a, b in zip(chain, chain[1:]):
            n += 1
            advisory2(f"{eco}-{n}", eco, "nopkg", [(a, b)], 10, 0)
            err(post("/advisories", {"advisory_id": f"{eco}-r{n}", "ecosystem": eco, "package": "nopkg",
                                     "ranges": [{"introduced": b, "fixed": a}], "severity": 10, "likelihood": 1, "day": 0}, FEED),
                422, "validation_failed")
        for t in chain:
            release2(eco, "lib", t, 0)
        # inside a range: introduced is inside, fixed is not
        day = 1
        for k in (1, len(chain) // 2, len(chain) - 2):
            scan2("d1", [(eco, "lib", chain[k])], day)
            scan2("d2", [(eco, "lib", chain[k + 1])], day)
            advisory2(f"{eco}-in{k}", eco, "lib", [(chain[k], chain[k + 1])], 10, day)
            got = [e["deployment_id"] for e in exposures() if e["advisory_id"] == f"{eco}-in{k}"]
            self.assertEqual(got, ["d1"], (chain[k], chain[k + 1]))
            day += 1

    def test_wren_order(self):
        """S-2.14 S-2.19"""
        self.order("wren", ["1.0.0--", "1.0.0-1a", "1.0.0-A", "1.0.0-alpha", "1.0.0-alpha.beta", "1.0.0-alpha.0",
                            "1.0.0-alpha.1", "1.0.0-alpha.2", "1.0.0-alpha.10", "1.0.0-alpha.10.x", "1.0.0-alpha.10.x.1",
                            "1.0.0-beta", "1.0.0-0", "1.0.0-2", "1.0.0-10", "1.0.0-10.z", "1.0.0-10.0", "1.0.0",
                            "1.0.1-rc.1", "1.0.1", "1.2.0", "1.10.0", "2.0.0"])

    def test_heron_order(self):
        """S-2.16 S-2.19"""
        self.order("heron", ["0.9", "1.0.dev0", "1.0.dev5", "1.0a0", "1.0a1", "1.0b0", "1.0rc1", "1.0rc10", "1.0",
                             "1.0.post0", "1.0.post2", "1.0.1.dev0", "1.0.1", "1.0.1.1", "1.1", "1.10", "2", "2.0.0.0.1",
                             "1!0.1"])

    def test_crane_order(self):
        """S-2.18 S-2.19"""
        self.order("crane", ["0.9", "1~", "1", "1A", "1a", "1.0~~", "1.0~", "1.0~rc1", "1.0~rc1-1", "1.0", "1.0-1",
                             "1.0-1.1", "1.0-2", "1.0-10", "1.0a", "1.0z", "1.0.", "1.0.1", "1.0+", "1.0+dfsg",
                             "1.0+dfsg.1", "1.1", "1.9", "1.10", "2", "1:0.1"])

    def test_same_version_written_differently(self):
        """S-2.9 S-2.10 S-2.11 S-2.19"""
        same = [("wren", "1.0.0", "1.0.0+b1"), ("wren", "1.0.0-rc.1+x", "1.0.0-rc.1+y"), ("heron", "2.0", "2.0.0"),
                ("heron", "1.0", "0!1.0"), ("heron", "2", "2.0.0.0.0"), ("heron", "1.0rc1", "1.0.0rc1"),
                ("crane", "1.0", "1.00"), ("crane", "1.0", "1.0-0"), ("crane", "1.5", "0:1.5"), ("crane", "1.01-1", "1.1-01")]
        day = 0
        for n, (eco, a, b) in enumerate(same):
            assert compare(eco, a, b) == 0, (eco, a, b)
            p = f"s{n}"
            release2(eco, p, a, day)
            err(post("/releases", {"ecosystem": eco, "package": p, "version": b, "day": day}, FEED), 409, "already_released")
            d = scan2("d1", [(eco, p, b)], day)["deployment"]
            self.assertEqual(d["packages"], [{"ecosystem": eco, "package": p, "version": b}])
            err(post("/advisories", {"advisory_id": f"S{n}", "ecosystem": eco, "package": p,
                                     "ranges": [{"introduced": a, "fixed": b}], "severity": 10, "likelihood": 1, "day": day}, FEED),
                422, "validation_failed")
            day += 1

    def test_records_keep_text(self):
        """S-2.11 S-2.24 (as released)"""
        release2("heron", "libz", "2.0", 0)
        release2("heron", "libz", "2.1.0", 0)
        a = advisory2("A1", "heron", "libz", [("1.0.0", "2.1")], 75, 0)
        self.assertEqual(a["advisory"]["ranges"], [{"introduced": "1.0.0", "fixed": "2.1"}])
        d = scan2("d1", [("heron", "libz", "2.0.0")], 1)["deployment"]
        self.assertEqual(d["packages"][0]["version"], "2.0.0")
        self.assertEqual([(e["advisory_id"], e["version"]) for e in exposures()], [("A1", "2.0.0")])
        self.assertEqual(ok(get("/advisories/A1"), 200)["advisory"]["ranges"], [{"introduced": "1.0.0", "fixed": "2.1"}])
        self.assertEqual(plan(1, 1)["upgrades"], [{"deployment_id": "d1", "ecosystem": "heron", "package": "libz", "version": "2.1.0"}])
        self.assertEqual(ok(get("/deployments/d1"), 200)["deployment"]["packages"][0]["version"], "2.0.0")


# --- shared slots -----------------------------------------------------------------------------

def three():
    return world(teams=["t1"], deployments=[("d1", "t1", 3, ALL), ("d2", "t1", 2, ALL), ("d3", "t1", 1, ALL)])


WIN = {"d1": ALL, "d2": ALL, "d3": ALL}


class TestSlots(unittest.TestCase):
    def test_shared_slot_non_plain(self):
        """S-2.20 S-2.21 S-2.22 S-2.23"""
        reset(three())
        release2("heron", "libz", "1.0", 0)
        release2("heron", "libz", "2.0", 0)
        release2("crane", "libz", "1.0", 0)
        release2("crane", "libz", "2.0", 0)
        for d in ("d1", "d2", "d3"):
            scan2(d, [("heron", "libz", "1.0")], 0)
        advisory2("H", "heron", "libz", [(None, "2.0")], 50, 0)
        running = {d: {("heron", "libz"): "1.0"} for d in WIN}
        rel = {("heron", "libz"): ["1.0", "2.0"], ("crane", "libz"): ["1.0", "2.0"]}
        advs = {"H": ("heron", "libz", [(None, "2.0")]), "C": ("crane", "libz", [(None, "2.0")])}
        open_h = [(d, "H") for d in ("d1", "d2", "d3")]
        p = plan(0, 2)
        self.assertEqual(check_plan2(p, 0, 2, running, WIN, rel, open_h, advs), [])
        self.assertEqual(sorted(u["deployment_id"] for u in p["upgrades"] if u["package"] == "libz"), ["d1", "d2", "d3"])
        # one slot holds all three
        p = plan(1, 1)
        self.assertEqual(check_plan2(p, 1, 1, running, WIN, rel, open_h, advs), [])
        # crane libz is another package: its 2.0 is another slot
        scan2("d1", [("heron", "libz", "1.0"), ("crane", "libz", "1.0")], 2)
        running["d1"][("crane", "libz")] = "1.0"
        advisory2("C", "crane", "libz", [(None, "2.0")], 50, 2)
        opened = open_h + [("d1", "C")]
        p = plan(2, 2)
        self.assertEqual(check_plan2(p, 2, 2, running, WIN, rel, opened, advs), [])
        self.assertIn(("d1", "crane"), {(u["deployment_id"], u["ecosystem"]) for u in p["upgrades"]})
        p = plan(3, 1)
        self.assertEqual(check_plan2(p, 3, 1, running, WIN, rel, opened, advs), [])

    def test_two_versions_two_slots(self):
        """S-2.20 S-2.21"""
        reset(three())
        for ver in ("1.0", "2.0", "2.1"):
            release2("heron", "libz", ver, 0)
        scan2("d1", [("heron", "libz", "1.0")], 0)
        scan2("d2", [("heron", "libz", "2.0")], 0)
        advisory2("A", "heron", "libz", [(None, "2.0")], 50, 0)
        advisory2("B", "heron", "libz", [("2.0", "2.1")], 50, 0)
        running = {"d1": {("heron", "libz"): "1.0"}, "d2": {("heron", "libz"): "2.0"}}
        rel = {("heron", "libz"): ["1.0", "2.0", "2.1"]}
        advs = {"A": ("heron", "libz", [(None, "2.0")]), "B": ("heron", "libz", [("2.0", "2.1")])}
        opened = [("d1", "A"), ("d2", "B")]
        for day, slots in ((0, 1), (1, 2), (2, 3)):
            p = plan(day, slots)
            self.assertEqual(check_plan2(p, day, slots, running, WIN, rel, opened, advs), [], (day, slots, p))
        p = plan(3, 2)
        self.assertEqual(sorted(u["deployment_id"] for u in p["upgrades"]), ["d1", "d2"])

    def test_plain_slot_each(self):
        """S-2.20 S-2.21 S-2.22"""
        reset(three())
        release("libz", "1.0.0", 0)
        release("libz", "1.1.0", 0)
        for d in ("d1", "d2", "d3"):
            scan(d, {"libz": "1.0.0"}, 0)
        advisory("A1", "libz", [(None, "1.1.0")], 50, 0)
        running = {d: {("plain", "libz"): "1.0.0"} for d in WIN}
        rel = {("plain", "libz"): ["1.0.0", "1.1.0"]}
        advs = {"A1": ("plain", "libz", [(None, "1.1.0")])}
        opened = [(d, "A1") for d in WIN]
        for day, slots, n in ((0, 2, 2), (1, 1, 1), (2, 3, 3), (3, 5, 3)):
            p = plan(day, slots)
            self.assertEqual(check_plan2(p, day, slots, running, WIN, rel, opened, advs), [], (day, slots, p))
            self.assertEqual(len(p["upgrades"]), n)


# --- yanks ------------------------------------------------------------------------------------

class TestYanks(Base):
    def test_yank_answer(self):
        """S-2.25"""
        release2("heron", "libz", "2.0", 0)
        a = post("/yanks", {"ecosystem": "heron", "package": "libz", "version": "2.0.0", "day": 9}, FEED)
        self.assertEqual(ok(a, 200), {"yank": {"ecosystem": "heron", "package": "libz", "version": "2.0", "day": 9}})
        release("libz", "1.0.0", 9)
        a = post("/yanks", {"package": "libz", "version": "1.0.0", "day": 9}, FEED)
        self.assertEqual(ok(a, 200), {"yank": {"ecosystem": "plain", "package": "libz", "version": "1.0.0", "day": 9}})

    def test_yank_refusals(self):
        """S-2.26 S-2.8 S-1.37 (callers) S-1.75 (key)"""
        release2("heron", "libz", "2.0", 0)
        body = {"ecosystem": "heron", "package": "libz", "version": "2.0", "day": 1}
        for tok in (SCANNER, OPS, "tok-t1"):
            err(post("/yanks", body, tok), 403, "forbidden")
        err(request("POST", "/yanks", body=body, idem=key()), 401, "unauthenticated")
        err(request("POST", "/yanks", body=body, token=FEED), 422, "validation_failed")
        for bad in ({**body, "version": "2.0-x"}, {**body, "extra": 1}, {k: v for k, v in body.items() if k != "version"},
                    {**body, "ecosystem": "pypi"}, {**body, "day": -1}, {**body, "package": "Libz"}, {**body, "version": 2}):
            err(post("/yanks", bad, FEED), 422, "validation_failed")
        err(post("/yanks", {**body, "version": "2.1"}, FEED), 409, "unknown_release")
        err(post("/yanks", {**body, "ecosystem": "wren", "version": "2.0.0"}, FEED), 409, "unknown_release")
        err(post("/yanks", {"package": "libz", "version": "2.0.0", "day": 1}, FEED), 409, "unknown_release")
        ok(post("/yanks", body, FEED), 200)
        err(post("/yanks", {**body, "version": "2.0.0.0"}, FEED), 409, "already_yanked")
        err(post("/yanks", {**body, "version": "2.0-x"}, FEED), 422, "validation_failed")
        err(post("/yanks", {**body, "day": 0}, FEED), 409, "stale_time")

    def test_plan_skips_yanked(self):
        """S-2.27"""
        release2("heron", "libz", "1.0", 0)
        release2("heron", "libz", "2.0", 0)
        release2("heron", "libz", "2.1", 0)
        scan2("d1", [("heron", "libz", "1.0")], 0)
        advisory2("A1", "heron", "libz", [(None, "2.0")], 50, 0)
        ok(post("/yanks", {"ecosystem": "heron", "package": "libz", "version": "2.0", "day": 1}, FEED), 200)
        self.assertEqual(plan(1, 1)["upgrades"], [{"deployment_id": "d1", "ecosystem": "heron", "package": "libz", "version": "2.1"}])
        ok(post("/yanks", {"ecosystem": "heron", "package": "libz", "version": "2.1", "day": 2}, FEED), 200)
        self.assertEqual(plan(2, 3)["upgrades"], [])
        d = scan2("d2", [("heron", "libz", "2.0")], 3)["deployment"]
        self.assertEqual(d["packages"], [{"ecosystem": "heron", "package": "libz", "version": "2.0"}])
        release2("heron", "libz", "2.2", 3)
        ups = plan(3, 1)["upgrades"]
        self.assertIn({"deployment_id": "d1", "ecosystem": "heron", "package": "libz", "version": "2.2"}, ups)
        self.assertEqual({u["version"] for u in ups}, {"2.2"})


# --- freezes ----------------------------------------------------------------------------------

class TestFreezes(Base):
    def test_freeze_answer_and_validation(self):
        """S-2.28"""
        a = post("/freezes", {"deployment_id": "d1", "from": 12, "until": 15, "day": 10}, OPS)
        self.assertEqual(ok(a, 201), {"freeze": {"deployment_id": "d1", "from": 12, "until": 15, "day": 10}})
        a = post("/freezes", {"deployment_id": "d1", "from": 11, "until": 11, "day": 11}, "tok-t1")
        self.assertEqual(ok(a, 201), {"freeze": {"deployment_id": "d1", "from": 11, "until": 11, "day": 11}})
        base = {"deployment_id": "d1", "from": 13, "until": 14, "day": 12}
        for bad in ({**base, "from": 11}, {**base, "until": 12}, {**base, "from": "13"}, {**base, "until": 14.5},
                    {k: v for k, v in base.items() if k != "until"}, {k: v for k, v in base.items() if k != "from"},
                    {**base, "x": 1}, {**base, "deployment_id": 1}, {**base, "from": None}, {**base, "until": True}):
            err(post("/freezes", bad, OPS), 422, "validation_failed")
        err(request("POST", "/freezes", body=base, token=OPS), 422, "validation_failed")
        ok(post("/freezes", base, OPS), 201)

    def test_freeze_access(self):
        """S-2.29 S-2.31 (reading: unknown deployment after stale_time)"""
        body = {"deployment_id": "d1", "from": 3, "until": 4, "day": 2}
        for tok in (FEED, SCANNER):
            err(post("/freezes", body, tok), 403, "forbidden")
        err(request("POST", "/freezes", body=body, idem=key()), 401, "unauthenticated")
        err(post("/freezes", body, "tok-t2"), 404, "not_found")
        err(post("/freezes", {**body, "deployment_id": "zz"}, OPS), 404, "not_found")
        err(post("/freezes", {**body, "deployment_id": "zz"}, "tok-t1"), 404, "not_found")
        err(post("/freezes", {**body, "deployment_id": "zz", "until": 1}, OPS), 422, "validation_failed")
        ok(post("/freezes", body, "tok-t1"), 201)
        ok(post("/freezes", {**body, "deployment_id": "d2"}, "tok-t2"), 201)
        err(post("/freezes", {"deployment_id": "zz", "from": 3, "until": 4, "day": 1}, OPS), 409, "stale_time")
        err(post("/freezes", {"deployment_id": "d2", "from": 3, "until": 4, "day": 1}, "tok-t1"), 409, "stale_time")
        err(post("/freezes", {"deployment_id": "d1", "from": 0, "until": 4, "day": 1}, OPS), 422, "validation_failed")

    def test_frozen_days_no_upgrade(self):
        """S-2.30"""
        release("libz", "1.0.0", 0)
        release("libz", "1.1.0", 0)
        scan("d1", {"libz": "1.0.0"}, 0)
        scan("d2", {"libz": "1.0.0"}, 0)
        advisory("A1", "libz", [(None, "1.1.0")], 50, 0)
        ok(post("/freezes", {"deployment_id": "d1", "from": 3, "until": 4, "day": 1}, OPS), 201)
        ok(post("/freezes", {"deployment_id": "d1", "from": 7, "until": 7, "day": 1}, "tok-t1"), 201)
        ok(post("/freezes", {"deployment_id": "d2", "from": 4, "until": 5, "day": 1}, "tok-t2"), 201)
        want = {1: ["d1", "d2"], 2: ["d1", "d2"], 3: ["d2"], 4: [], 5: ["d1"], 6: ["d1", "d2"], 7: ["d2"], 8: ["d1", "d2"]}
        for day, deps in want.items():
            p = plan(day, 5)
            self.assertEqual(sorted(u["deployment_id"] for u in p["upgrades"]), deps, day)


# --- repeats and transfer ----------------------------------------------------------------------

class TestRepeats2(Base):
    def test_yank_freeze_repeats(self):
        """S-2.43 S-1.78"""
        release2("heron", "libz", "2.0", 0)
        k = key()
        yb = {"ecosystem": "heron", "package": "libz", "version": "2.0.0", "day": 1}
        first = post("/yanks", yb, FEED, idem=k)
        self.assertEqual(first.status, 200)
        again = post("/yanks", yb, FEED, idem=k)
        self.assertEqual((again.status, again.json), (first.status, first.json))
        err(post("/yanks", {**yb, "day": 2}, FEED, idem=k), 409, "idempotency_key_reuse")
        err(post("/yanks", yb, FEED), 409, "already_yanked")
        k2 = key()
        fb = {"deployment_id": "d1", "from": 2, "until": 3, "day": 2}
        first = post("/freezes", fb, OPS, idem=k2)
        self.assertEqual(first.status, 201)
        again = post("/freezes", fb, OPS, idem=k2)
        self.assertEqual((again.status, again.json), (first.status, first.json))
        err(post("/freezes", {**fb, "until": 4}, OPS, idem=k2), 409, "idempotency_key_reuse")
        k3 = key()
        first = post("/yanks", {**yb, "version": "9.0", "day": 2}, FEED, idem=k3)
        err(first, 409, "unknown_release")
        release2("heron", "libz", "9.0", 2)
        again = post("/yanks", {**yb, "version": "9.0", "day": 2}, FEED, idem=k3)
        self.assertEqual((again.status, again.json), (first.status, first.json))

    def test_transfer_keeps_yanks_freezes(self):
        """S-2.44 S-1.81"""
        release2("heron", "libz", "1.0", 0)
        release2("heron", "libz", "2.0", 0)
        release2("heron", "libz", "2.1", 0)
        scan2("d1", [("heron", "libz", "1.0")], 0)
        scan2("d2", [("heron", "libz", "1.0")], 0)
        advisory2("A1", "heron", "libz", [(None, "2.0")], 50, 0)
        k = key()
        yb = {"ecosystem": "heron", "package": "libz", "version": "2.0", "day": 1}
        first = post("/yanks", yb, FEED, idem=k)
        ok(post("/freezes", {"deployment_id": "d2", "from": 2, "until": 9, "day": 1}, OPS), 201)
        doc = request("GET", "/_test/export")
        self.assertEqual(doc.status, 200)
        reset()
        self.assertEqual(request("POST", "/_test/import", raw=doc.raw).status, 204)
        again = post("/yanks", yb, FEED, idem=k)
        self.assertEqual((again.status, again.json), (first.status, first.json))
        err(post("/yanks", yb, FEED), 409, "already_yanked")
        self.assertEqual(plan(2, 3)["upgrades"], [{"deployment_id": "d1", "ecosystem": "heron", "package": "libz", "version": "2.1"}])
        self.assertEqual(ok(get("/deployments/d1"), 200)["deployment"]["packages"],
                         [{"ecosystem": "heron", "package": "libz", "version": "1.0"}])


# --- a stage-1 document ------------------------------------------------------------------------

class TestStage1Import(Base):
    def test_import_stage1_document(self):
        """S-2.32 S-2.33 S-2.34"""
        with open(os.path.join(HERE, "stage1_export.json")) as f:
            fx = json.load(f)
        a = request("POST", "/_test/import", raw=fx["export_raw"].encode())
        self.assertEqual(a.status, 204, a)
        for s in fx["answers"]:
            again = request(s["method"], s["path"], raw=s["body_raw"].encode(), token=s["token"], idem=s["key"])
            self.assertEqual((again.status, again.json), (s["status"], s["answer"]), s["path"])
        r1 = fx["reads_stage1"]

        def plain(rows):
            return [{**{k: v for k, v in e.items() if k != "package"}, "ecosystem": "plain", "package": e["package"]} for e in rows]

        for path in ("/deployments/d1", "/deployments/d%3A2"):
            d = ok(get(path), 200)["deployment"]
            want = dict(r1[path][1]["deployment"])
            want["packages"] = plain(want["packages"])
            self.assertEqual(d, want)
        for path in ("/advisories/A1", "/advisories/A2"):
            self.assertEqual(ok(get(path), 200), {"advisory": {**r1[path][1]["advisory"], "ecosystem": "plain"}})
        self.assertEqual(ok(get("/summary"), 200), r1["/summary"][1])
        self.assertEqual(ok(get("/exposures?limit=500"), 200)["exposures"],
                         [{**e, "via": [e["package"]]} for e in plain(r1["/exposures?limit=500"][1]["exposures"])])
        # tokens and the day continue
        self.assertEqual(ok(get("/deployments/d1", "tok-t1-new"), 200)["deployment"]["deployment_id"], "d1")
        err(get("/deployments/d1", "tok-t1"), 401, "unauthenticated")
        err(post("/releases", {"package": "libz", "version": "1.4.0", "day": 3}, FEED), 409, "stale_time")
        err(post("/plans", {"day": 4, "slots": 1}, OPS), 409, "already_planned")
        err(post("/releases", {"package": "libz", "version": "1.2.0", "day": 4}, FEED), 409, "already_released")
        p = plan(5, 5)
        self.assertEqual(sorted((u["deployment_id"], u["ecosystem"], u["package"], u["version"]) for u in p["upgrades"]),
                         [("d1", "plain", "libz", "1.2.0"), ("d:2", "plain", "libz", "1.2.0")])
        ok(post("/yanks", {"package": "libz", "version": "1.2.0", "day": 5}, FEED), 200)


# --- the dashboard -----------------------------------------------------------------------------

REMOTE = [re.compile(r"""(?:\bsrc|\bdata|\bposter|\bsrcset)\s*=\s*["']?\s*(?:[a-z][a-z0-9+.-]*:)?//""", re.I),
          re.compile(r"""<link\b[^>]*\bhref\s*=\s*["']?\s*(?:[a-z][a-z0-9+.-]*:)?//""", re.I),
          re.compile(r"""url\(\s*["']?\s*(?:https?:)?//""", re.I),
          re.compile(r"""@import\s+["']?\s*(?:url\()?\s*["']?(?:https?:)?//""", re.I),
          re.compile(r"""(?:fetch|import|open|EventSource|WebSocket)\s*\(\s*["'`](?:[a-z][a-z0-9+.-]*:)?//""", re.I)]


class TestDashboard(Base):
    def test_served_without_token_no_other_host(self):
        """S-2.35"""
        a = request("GET", "/dashboard")
        self.assertEqual(a.status, 200, a)
        body = a.raw.decode("utf-8", "replace")
        self.assertIn("<", body)
        for rx in REMOTE:
            self.assertIsNone(rx.search(body), rx.pattern)
        self.assertEqual(request("GET", "/dashboard", token=OPS).status, 200)


if __name__ == "__main__":
    unittest.main()
