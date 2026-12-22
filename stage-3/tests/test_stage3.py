"""Conformity tests of stage 3: requirements of releases, top-level packages and via, plans that keep
requirements, reading the past with as_of, the import of a stage-2 document
(verification/statements-3.md; each docstring names its ids)."""
from __future__ import annotations

import json
import os
import unittest

from kit import (FEED, OPS, SCANNER, advisory, fix_days, get, key, ok, post, q, request, reset, scan,
                 weight, world, exposures)
from kit2 import advisory2, entries, plan
from kit3 import Catalog, check_plan3, exposures_at, read, release3, req, via_of

ALL = [0, 1, 2, 3, 4, 5, 6]
HERE = os.path.dirname(os.path.abspath(__file__))


def err(a, status, code):
    assert a.status == status and a.code == code, f"expected {status} {code}, got {a}"
    assert isinstance(a.json["error"].get("message"), str), f"error without message text: {a}"


def rel_body(eco, pkg, ver, day, requires=None):
    b = {"package": pkg, "version": ver, "day": day}
    if eco is not None:
        b["ecosystem"] = eco
    if requires is not None:
        b["requires"] = requires
    return b


def pairs(rows):
    return [(e["deployment_id"], e["advisory_id"]) for e in rows]


class Base(unittest.TestCase):
    def setUp(self):
        reset()
        self.cat = Catalog()
        self.running = {}
        self.adv = {}
        self.yanked = set()

    # requests that also keep the oracle's picture
    def rel(self, eco, pkg, ver, day, requires=None):
        r = release3(eco, pkg, ver, day, requires)
        self.cat.add(eco or "plain", pkg, ver, requires or [])
        return r

    def scan(self, dep, items, day):
        out = ok(post(f"/deployments/{q(dep)}/scans", {"day": day, "packages": entries(items)}, SCANNER), 200)
        self.running[dep] = {(e or "plain", p): v for e, p, v in items}
        return out

    def advise(self, aid, eco, pkg, ranges, severity, day):
        advisory2(aid, eco, pkg, ranges, severity, day)
        self.adv[aid] = (eco or "plain", pkg, [{"introduced": i, "fixed": f} for i, f in ranges])

    def plan_ok(self, day, slots, frozen=(), windows=None):
        p = plan(day, slots)
        open_exp = [(e["deployment_id"], e["advisory_id"]) for e in exposures()]
        wins = windows or {d: ALL for d in self.running}
        bad = check_plan3(p, day, slots, self.cat, self.running, wins, open_exp, self.adv, self.yanked, frozen)
        self.assertEqual(bad, [], p)
        return p

    def via(self, dep, aid):
        rows = [e for e in exposures() if (e["deployment_id"], e["advisory_id"]) == (dep, aid)]
        self.assertEqual(len(rows), 1, rows)
        return rows[0]["via"]


def ups(p):
    return sorted((u["deployment_id"], u["package"], u["version"]) for u in p["upgrades"])


# --- requirements ------------------------------------------------------------------------------

class TestRequires(Base):
    def test_record_and_default(self):
        """S-3.1 S-3.2 S-3.9 S-3.42"""
        a = post("/releases", rel_body(None, "libz", "1.0.0", 0), FEED)
        self.assertEqual(ok(a, 201), {"release": {"ecosystem": "plain", "package": "libz", "version": "1.0.0", "day": 0,
                                                  "requires": []}})
        given = [req("zed", "1.2.0", "2.0.0"), req("abc", None, None), req("libz", "1.0.0-rc.1+b", None)]
        a = post("/releases", rel_body("wren", "app", "2.1.0", 0, given), FEED)
        self.assertEqual(ok(a, 201), {"release": {"ecosystem": "wren", "package": "app", "version": "2.1.0", "day": 0,
                                                  "requires": given}})
        a = post("/releases", rel_body("heron", "app", "1.0", 0, []), FEED)
        self.assertEqual(ok(a, 201)["release"]["requires"], [])
        a = post("/releases", rel_body(None, "app", "1.0.0", 0, [req("libz", "1.0.0", None)]), FEED)
        self.assertEqual(ok(a, 201)["release"]["requires"], [req("libz", "1.0.0", None)])

    def test_count_limit(self):
        """S-3.1 S-3.5"""
        ten = [req(f"p{i}", None, None) for i in range(10)]
        self.assertEqual(ok(post("/releases", rel_body(None, "app", "1.0.0", 0, ten), FEED), 201)["release"]["requires"], ten)
        eleven = ten + [req("p10", None, None)]
        err(post("/releases", rel_body(None, "app", "1.1.0", 0, eleven), FEED), 422, "validation_failed")
        # nothing was released: the same version is free
        ok(post("/releases", rel_body(None, "app", "1.1.0", 0), FEED), 201)

    def test_self_and_duplicate(self):
        """S-3.4 S-3.5"""
        err(post("/releases", rel_body("wren", "app", "1.0.0", 0, [req("app", None, None)]), FEED), 422, "validation_failed")
        err(post("/releases", rel_body("wren", "app", "1.0.0", 0, [req("libz", None, "2.0.0"), req("libz", "2.0.0", None)]), FEED),
            422, "validation_failed")
        ok(post("/releases", rel_body("wren", "app", "1.0.0", 0, [req("libz", None, "2.0.0")]), FEED), 201)

    def test_fields_and_types(self):
        """S-3.5 S-3.8 S-3.42"""
        good = {"introduced": None, "fixed": "2.0.0"}
        for bad in ("libz", {}, 3, [3], [None], ["libz"], [{"package": "libz"}], [{"range": good}],
                    [{"package": "Libz", "range": good}], [{"package": "", "range": good}],
                    [{"package": "libz", "range": good, "x": 1}],
                    [{"package": "libz", "range": {**good, "x": None}}],
                    [{"package": "libz", "range": "1.0.0"}], [{"package": "libz", "range": [None, "2.0.0"]}],
                    [{"package": "libz", "range": good, "ecosystem": "plain"}],
                    [{"package": "libz", "range": good, "ecosystem": "wren"}],
                    [{"package": 7, "range": good}]):
            err(post("/releases", rel_body(None, "app", "1.0.0", 0, bad), FEED), 422, "validation_failed")
        ok(post("/releases", rel_body(None, "app", "1.0.0", 0, [{"package": "libz", "range": good}]), FEED), 201)

    def test_range_in_ecosystem(self):
        """S-3.3 S-3.5"""
        for eco, i, f in (("wren", "1.2", None), ("plain", "1.0", None), ("plain", None, "v2"),
                          ("heron", "2.0", "2.0.0"), ("heron", "3.0", "2.0"), ("wren", "1.0.0+a", "1.0.0+b"),
                          ("crane", "1.0", "0:1.0-0"), ("plain", "x" * 65, None)):
            err(post("/releases", rel_body(eco, "app", "1.0.0" if eco != "heron" else "1.0", 0, [req("libz", i, f)]), FEED),
                422, "validation_failed")
        ok(post("/releases", rel_body("heron", "app", "1.0", 0, [req("libz", "1.0", "1.0.post1")]), FEED), 201)
        ok(post("/releases", rel_body("crane", "app", "1:2.0-1", 0, [req("libz", "1:1.0~rc1-1", "1:1.0-1")]), FEED), 201)
        ok(post("/releases", rel_body("wren", "app", "1.0.0", 0, [req("libz", None, None)]), FEED), 201)

    def test_unreleased_package_ok(self):
        """S-3.4"""
        a = post("/releases", rel_body(None, "app", "1.0.0", 0, [req("ghost", "1.0.0", None)]), FEED)
        self.assertEqual(ok(a, 201)["release"]["requires"], [req("ghost", "1.0.0", None)])

    def test_repeat_and_already_released(self):
        """S-3.9 S-1.? repeats, already_released with other requires"""
        k = key()
        body = rel_body("wren", "app", "1.0.0", 0, [req("libz", "1.0.0", None)])
        first = post("/releases", body, FEED, idem=k)
        again = post("/releases", body, FEED, idem=k)
        self.assertEqual((again.status, again.raw), (first.status, first.raw))
        err(post("/releases", rel_body("wren", "app", "1.0.0+x", 0, []), FEED), 409, "already_released")
        err(post("/releases", rel_body("wren", "app", "1.0.0", 0, [req("libz", "2.0.0", None)]), FEED, idem=k),
            409, "idempotency_key_reuse")


# --- top-level packages and via -------------------------------------------------------------------

class TestVia(Base):
    def test_self_top_level(self):
        """S-3.11 S-3.12"""
        self.rel(None, "libz", "1.0.0", 0)
        self.advise("A1", None, "libz", [(None, "2.0.0")], 50, 0)
        self.scan("d1", [(None, "libz", "1.0.0")], 1)
        self.assertEqual(self.via("d1", "A1"), ["libz"])

    def test_chain_and_diamond(self):
        """S-3.11 S-3.12"""
        self.rel(None, "libz", "1.0.0", 0)
        self.rel(None, "api", "1.0.0", 0, [req("libz")])
        self.rel(None, "worker", "1.0.0", 0, [req("libz")])
        self.rel(None, "app", "1.0.0", 0, [req("api"), req("worker")])
        self.rel(None, "mid", "1.0.0", 0, [req("libz")])
        self.rel(None, "top", "1.0.0", 0, [req("mid")])
        self.advise("A1", None, "libz", [(None, "2.0.0")], 50, 0)
        self.advise("A2", None, "api", [(None, "2.0.0")], 50, 0)
        self.scan("d1", [(None, p, "1.0.0") for p in ("app", "api", "worker", "libz")], 1)
        self.scan("d2", [(None, p, "1.0.0") for p in ("top", "mid", "libz")], 1)
        self.assertEqual(self.via("d1", "A1"), ["app"])
        self.assertEqual(self.via("d1", "A2"), ["app"])
        self.assertEqual(self.via("d2", "A1"), ["top"])

    def test_failing_requirement_still_edge(self):
        """S-3.10"""
        self.rel(None, "libz", "1.0.0", 0)
        self.rel(None, "api", "1.0.0", 0, [req("libz", "1.1.0", None)])
        self.advise("A1", None, "libz", [(None, "2.0.0")], 50, 0)
        self.scan("d1", [(None, "api", "1.0.0"), (None, "libz", "1.0.0")], 1)
        self.assertEqual(self.via("d1", "A1"), ["api"])

    def test_rootless_cycle(self):
        """S-3.12"""
        self.rel(None, "libz", "1.0.0", 0)
        self.rel(None, "a", "1.0.0", 0, [req("b"), req("libz")])
        self.rel(None, "b", "1.0.0", 0, [req("a")])
        self.advise("A1", None, "libz", [(None, "2.0.0")], 50, 0)
        self.advise("A2", None, "a", [(None, "2.0.0")], 50, 0)
        self.scan("d1", [(None, "a", "1.0.0"), (None, "b", "1.0.0"), (None, "libz", "1.0.0")], 1)
        self.assertEqual(self.via("d1", "A1"), [])
        self.assertEqual(self.via("d1", "A2"), [])
        # the same cycle under a root
        self.rel(None, "app", "1.0.0", 1, [req("a")])
        self.scan("d2", [(None, p, "1.0.0") for p in ("app", "a", "b", "libz")], 1)
        self.assertEqual(self.via("d2", "A1"), ["app"])

    def test_unrun_middle(self):
        """S-3.13"""
        self.rel(None, "libz", "1.0.0", 0)
        self.rel(None, "mid", "1.0.0", 0, [req("libz")])
        self.rel(None, "app", "1.0.0", 0, [req("mid")])
        self.advise("A1", None, "libz", [(None, "2.0.0")], 50, 0)
        self.scan("d1", [(None, "app", "1.0.0"), (None, "libz", "1.0.0")], 1)
        self.assertEqual(self.via("d1", "A1"), ["libz"])

    def test_cross_ecosystem(self):
        """S-3.13"""
        self.rel("wren", "libz", "1.0.0", 0)
        self.rel("crane", "libz", "1.0", 0)
        self.rel("wren", "app", "1.0.0", 0, [req("libz")])
        self.advise("W", "wren", "libz", [(None, "2.0.0")], 50, 0)
        self.advise("C", "crane", "libz", [(None, "2.0")], 50, 0)
        self.scan("d1", [("wren", "app", "1.0.0"), ("wren", "libz", "1.0.0"), ("crane", "libz", "1.0")], 1)
        self.assertEqual(self.via("d1", "W"), ["app"])
        self.assertEqual(self.via("d1", "C"), ["libz"])

    def test_order_by_character(self):
        """S-3.12"""
        self.rel(None, "libz", "1.0.0", 0)
        for p in ("a1", "a-b", "2fa"):
            self.rel(None, p, "1.0.0", 0, [req("libz")])
        self.advise("A1", None, "libz", [(None, "2.0.0")], 50, 0)
        self.scan("d1", [(None, p, "1.0.0") for p in ("a1", "libz", "a-b", "2fa")], 1)
        self.assertEqual(self.via("d1", "A1"), ["2fa", "a-b", "a1"])

    def test_via_change_keeps_exposure(self):
        """S-3.43"""
        self.rel(None, "libz", "1.0.0", 0)
        self.rel(None, "api", "1.0.0", 0, [req("libz")])
        self.advise("A1", None, "libz", [(None, "2.0.0")], 50, 0)
        self.scan("d1", [(None, "libz", "1.0.0")], 1)
        before = exposures()[0]
        self.scan("d1", [(None, "api", "1.0.0"), (None, "libz", "1.0.0")], 2)
        after = exposures()[0]
        self.assertEqual(after, {**before, "via": ["api"]})
        self.assertEqual((after["opened_day"], after["fix_by"]), (1, 1 + fix_days(50)))

    def test_version_text_same_version(self):
        """S-3.6 S-2.9"""
        self.rel("wren", "libz", "1.0.0", 0)
        self.rel("wren", "app", "1.0.0", 0, [req("libz")])
        self.advise("W", "wren", "libz", [(None, "2.0.0")], 50, 0)
        self.scan("d1", [("wren", "app", "1.0.0+b"), ("wren", "libz", "1.0.0")], 1)
        self.assertEqual(self.via("d1", "W"), ["app"])


# --- plans ---------------------------------------------------------------------------------------

class TestPlans3(Base):
    def example(self, eco=None, deps=("d1",), libz_extra=()):
        self.rel(eco, "libz", "1.0.0", 0)
        self.rel(eco, "libz", "1.1.0", 0)
        self.rel(eco, "libz", "2.0.0", 0)
        for v in libz_extra:
            self.rel(eco, "libz", v, 0)
        self.rel(eco, "api", "1.0.0", 0, [req("libz", None, "1.1.0")])
        self.rel(eco, "worker", "1.0.0", 0, [req("libz", None, "1.1.0")])
        self.rel(eco, "api", "2.0.0", 0, [req("libz", "1.1.0", None)])
        self.rel(eco, "worker", "2.0.0", 0, [req("libz", "1.1.0", "2.0.0")])
        self.advise("A1", eco, "libz", [(None, "1.1.0")], 50, 0)
        for d in deps:
            self.scan(d, [(eco, "api", "1.0.0"), (eco, "libz", "1.0.0"), (eco, "worker", "1.0.0")], 1)

    def test_worked_example(self):
        """S-3.14 S-3.15 S-3.16 S-3.18"""
        self.example()
        self.assertEqual(self.via("d1", "A1"), ["api", "worker"])
        p = self.plan_ok(2, 2)
        self.assertNotIn(("d1", "libz", "2.0.0"), ups(p))
        p = self.plan_ok(3, 3)
        self.assertEqual(ups(p), [("d1", "api", "2.0.0"), ("d1", "libz", "1.1.0"), ("d1", "worker", "2.0.0")])

    def test_requirement_of_upgraded(self):
        """S-3.6 S-3.14"""
        self.rel(None, "libz", "1.0.0", 0)
        self.rel(None, "libz", "1.1.0", 0)
        self.rel(None, "api", "1.0.0", 0)
        self.rel(None, "api", "1.0.1", 0, [req("libz", "1.1.0", None)])
        self.advise("A1", None, "api", [(None, "1.0.1")], 50, 0)
        self.scan("d1", [(None, "api", "1.0.0"), (None, "libz", "1.0.0")], 1)
        p = self.plan_ok(2, 1)
        self.assertEqual(ups(p), [])
        p = self.plan_ok(3, 2)
        self.assertEqual(ups(p), [("d1", "api", "1.0.1"), ("d1", "libz", "1.1.0")])

    def test_target_requires_unrun_never(self):
        """S-3.7 S-3.14"""
        self.rel(None, "cache", "1.0.0", 0)
        self.rel(None, "api", "1.0.0", 0)
        self.rel(None, "api", "1.0.1", 0, [req("cache")])
        self.advise("A1", None, "api", [(None, "1.0.1")], 50, 0)
        self.scan("d1", [(None, "api", "1.0.0")], 1)
        self.assertEqual(ups(self.plan_ok(2, 5)), [])

    def test_requirement_on_upgraded_blocks(self):
        """S-3.14"""
        self.rel(None, "libz", "1.0.0", 0)
        self.rel(None, "libz", "1.1.0", 0)
        self.rel(None, "worker", "1.0.0", 0, [req("libz", None, "1.1.0")])
        self.advise("A1", None, "libz", [(None, "1.1.0")], 50, 0)
        self.scan("d1", [(None, "worker", "1.0.0"), (None, "libz", "1.0.0")], 1)
        self.assertEqual(ups(self.plan_ok(2, 1000)), [])

    def test_old_breakage_not_blocking(self):
        """S-3.19 S-3.15"""
        self.rel(None, "b", "1.0.0", 0)
        self.rel(None, "a", "1.0.0", 0, [req("b", "2.0.0", None)])
        self.rel(None, "libz", "1.0.0", 0)
        self.rel(None, "libz", "1.1.0", 0)
        self.advise("A1", None, "libz", [(None, "1.1.0")], 50, 0)
        self.scan("d1", [(None, "a", "1.0.0"), (None, "b", "1.0.0"), (None, "libz", "1.0.0")], 1)
        self.assertEqual(ups(self.plan_ok(2, 5)), [("d1", "libz", "1.1.0")])

    def test_shared_slot_sets_wren(self):
        """S-3.17 S-2.20"""
        self.example("wren", deps=("d1", "d2"))
        p = self.plan_ok(2, 4)
        self.assertEqual(len(p["upgrades"]), 6, p)

    def test_shared_slot_sets_plain(self):
        """S-3.17 S-3.44"""
        self.example(None, deps=("d1", "d2"))
        p = self.plan_ok(2, 3)
        self.assertEqual(len(p["upgrades"]), 3, p)
        self.assertEqual(len({u["deployment_id"] for u in p["upgrades"]}), 1, p)

    def test_frozen_and_yanked_companions(self):
        """S-3.17 S-3.44"""
        self.example(libz_extra=("1.5.0",))
        ok(post("/yanks", {"package": "libz", "version": "1.1.0", "day": 1}, FEED), 200)
        self.yanked.add(("plain", "libz", "1.1.0"))
        ok(post("/freezes", {"deployment_id": "d1", "from": 2, "until": 2, "day": 1}, OPS), 201)
        self.assertEqual(ups(self.plan_ok(2, 3, frozen={"d1"})), [])
        p = self.plan_ok(3, 3)
        self.assertEqual(ups(p), [("d1", "api", "2.0.0"), ("d1", "libz", "1.5.0"), ("d1", "worker", "2.0.0")])

    def test_rule4_set_counts_remaining_slots(self):
        """S-3.15 S-3.44"""
        self.example()
        self.rel(None, "zlib", "1.0.0", 1)
        self.rel(None, "zlib", "1.1.0", 1)
        self.advise("Z1", None, "zlib", [(None, "1.1.0")], 95, 1)
        self.scan("d2", [(None, "zlib", "1.0.0")], 1)
        p = self.plan_ok(2, 3)
        self.assertIn(ups(p), ([("d2", "zlib", "1.1.0")],
                               [("d1", "api", "2.0.0"), ("d1", "libz", "1.1.0"), ("d1", "worker", "2.0.0")]))


# --- reading the past ----------------------------------------------------------------------------

def three_reads(as_of, token=OPS, dep="d1"):
    return (ok(read("/exposures", token, as_of=as_of, limit=500), 200), ok(read("/summary", OPS, as_of=as_of), 200),
            ok(read(f"/deployments/{q(dep)}", token, as_of=as_of), 200))


class TestAsOf(Base):
    def test_validation(self):
        """S-3.20 S-3.25"""
        self.rel(None, "libz", "1.0.0", 0)
        self.scan("d1", [(None, "libz", "1.0.0")], 3)
        for bad in ("-1", "4", "abc", "", "2.5", "1e1", "99999999999999999999"):
            for path in ("/exposures", "/summary", "/deployments/d1"):
                err(read(path, as_of=bad), 422, "validation_failed")
        for good in ("0", "3"):
            for path in ("/exposures", "/summary", "/deployments/d1"):
                ok(read(path, as_of=good), 200)
        err(read("/exposures", as_of="abc", limit=0), 422, "validation_failed")
        err(read("/exposures", as_of="1", limit=501), 422, "validation_failed")
        err(read("/exposures", as_of="1", after="x"), 422, "validation_failed")
        reset()
        err(read("/summary", as_of="1"), 422, "validation_failed")
        self.assertEqual(ok(read("/summary", as_of="0"), 200)["day"], 0)

    def test_highest_only_accepted(self):
        """S-3.20 S-1.18"""
        self.rel(None, "libz", "1.0.0", 0)
        self.scan("d1", [(None, "libz", "1.0.0")], 3)
        err(post("/releases", rel_body(None, "libz", "1.0.0", 9), FEED), 409, "already_released")
        err(post("/releases", rel_body("npm", "libz", "1.0.0", 9), FEED), 422, "validation_failed")
        err(read("/summary", as_of=9), 422, "validation_failed")
        err(read("/exposures", as_of=4), 422, "validation_failed")
        ok(read("/summary", as_of=3), 200)

    def test_closed_and_reopened(self):
        """S-3.21 S-3.22"""
        self.rel(None, "libz", "1.0.0", 0)
        self.rel(None, "libz", "1.1.0", 0)
        self.advise("A1", None, "libz", [(None, "1.1.0")], 50, 0)
        self.scan("d1", [(None, "libz", "1.0.0")], 2)
        self.scan("d1", [(None, "libz", "1.1.0")], 5)
        self.scan("d1", [(None, "libz", "1.0.0")], 7)
        fb = fix_days(50)
        self.assertEqual(exposures_at(1), [])
        for d in (2, 3, 4):
            self.assertEqual([(e["opened_day"], e["fix_by"]) for e in exposures_at(d)], [(2, 2 + fb)], d)
        self.assertEqual(exposures_at(5), [])
        self.assertEqual(exposures_at(6), [])
        self.assertEqual([(e["opened_day"], e["fix_by"]) for e in exposures_at(7)], [(7, 7 + fb)])

    def test_version_via_then(self):
        """S-3.22"""
        self.rel("wren", "libz", "1.0.0", 0)
        self.rel("wren", "api", "1.0.0", 0, [req("libz")])
        self.advise("W", "wren", "libz", [(None, "2.0.0")], 50, 0)
        self.scan("d1", [("wren", "libz", "1.0.0+a")], 2)
        self.scan("d1", [("wren", "api", "1.0.0"), ("wren", "libz", "1.0.0+b")], 4)
        e3 = exposures_at(3)
        self.assertEqual([(e["version"], e["via"]) for e in e3], [("1.0.0+a", ["libz"])])
        self.assertEqual([(e["version"], e["via"]) for e in exposures_at(4)], [("1.0.0+b", ["api"])])
        self.assertEqual({k: v for k, v in e3[0].items() if k not in ("version", "via")},
                         {k: v for k, v in exposures()[0].items() if k not in ("version", "via")})

    def test_same_day_last_scan(self):
        """S-3.21"""
        self.rel(None, "libz", "1.0.0", 0)
        self.rel(None, "libz", "1.1.0", 0)
        self.advise("A1", None, "libz", [(None, "1.1.0")], 50, 0)
        self.scan("d1", [(None, "libz", "1.0.0")], 3)
        self.scan("d1", [(None, "libz", "1.1.0")], 3)
        self.assertEqual(exposures_at(3), [])
        self.scan("d1", [(None, "libz", "1.0.0")], 4)
        self.assertEqual(exposures_at(3), [])
        self.assertEqual(len(exposures_at(4)), 1)

    def test_published_exploited_overdue_boundaries(self):
        """S-3.22"""
        self.rel(None, "libz", "1.0.0", 0)
        self.scan("d1", [(None, "libz", "1.0.0")], 1)
        self.advise("A1", None, "libz", [(None, None)], 95, 7)
        fb = 7 + fix_days(95)
        ok(post("/advisories/A1/exploited", {"day": 9}, FEED), 200)
        self.rel(None, "other", "1.0.0", fb + 2)
        self.assertEqual(exposures_at(6), [])
        e = exposures_at(7)[0]
        self.assertEqual((e["opened_day"], e["fix_by"], e["exploited"], e["overdue"]), (7, fb, False, False))
        self.assertEqual(exposures_at(8)[0]["exploited"], False)
        self.assertEqual(exposures_at(9)[0]["exploited"], True)
        self.assertEqual(exposures_at(fb)[0]["overdue"], False)
        self.assertEqual(exposures_at(fb + 1)[0]["overdue"], True)
        s = ok(read("/summary", as_of=8), 200)
        self.assertEqual(s, {"day": 8, "open_exposures": 1, "overdue": 0, "exploited_open": 0,
                             "risk": weight(3, 95, None, 8, fb)})
        s = ok(read("/summary", as_of=fb + 1), 200)
        self.assertEqual(s, {"day": fb + 1, "open_exposures": 1, "overdue": 1, "exploited_open": 1,
                             "risk": weight(3, 95, 9, fb + 1, fb)})

    def test_summary_weights_then(self):
        """S-3.23"""
        self.rel(None, "libz", "1.0.0", 0)
        self.advise("A1", None, "libz", [(None, None)], 50, 0)
        self.scan("d1", [(None, "libz", "1.0.0")], 1)
        ok(post("/deployments/d1/changes", {"day": 5, "criticality": 5}, OPS), 200)
        ok(post("/deployments/d1/changes", {"day": 5, "criticality": 4}, OPS), 200)
        ok(post("/advisories/A1/exploited", {"day": 6}, FEED), 200)
        fb = 1 + fix_days(50)
        self.assertEqual(ok(read("/summary", as_of=4), 200), {"day": 4, "open_exposures": 1, "overdue": 0,
                                                              "exploited_open": 0, "risk": weight(3, 50, None, 4, fb)})
        self.assertEqual(ok(read("/summary", as_of=5), 200)["risk"], weight(4, 50, None, 5, fb))
        self.assertEqual(ok(read("/summary", as_of=6), 200), {"day": 6, "open_exposures": 1, "overdue": 0,
                                                              "exploited_open": 1, "risk": weight(4, 50, 6, 6, fb)})
        self.assertEqual(ok(read("/summary", as_of=0), 200), {"day": 0, "open_exposures": 0, "overdue": 0,
                                                              "exploited_open": 0, "risk": 0})

    def test_params_apply(self):
        """S-3.24 S-3.27"""
        self.rel(None, "libz", "1.0.0", 0)
        self.rel(None, "libz", "1.1.0", 0)
        self.rel("wren", "app", "1.0.0", 0)
        self.advise("A1", None, "libz", [(None, "1.1.0")], 50, 0)
        self.advise("A2", None, "libz", [(None, None)], 50, 0)
        self.advise("W1", "wren", "app", [(None, None)], 50, 0)
        self.scan("d1", [(None, "libz", "1.0.0"), ("wren", "app", "1.0.0")], 2)
        self.scan("d2", [(None, "libz", "1.0.0")], 2)
        self.scan("d1", [], 5)
        self.scan("d2", [], 5)
        self.assertEqual(exposures(), [])
        self.assertEqual(pairs(exposures_at(3)), [("d1", "A1"), ("d1", "A2"), ("d1", "W1"), ("d2", "A1"), ("d2", "A2")])
        self.assertEqual(pairs(exposures_at(3, deployment_id="d2")), [("d2", "A1"), ("d2", "A2")])
        self.assertEqual(pairs(exposures_at(3, token="tok-t1")), [("d1", "A1"), ("d1", "A2"), ("d1", "W1")])
        self.assertEqual(pairs(exposures_at(3, ecosystem="wren")), [("d1", "W1")])
        self.assertEqual(pairs(exposures_at(3, ecosystem="plain", deployment_id="d1")), [("d1", "A1"), ("d1", "A2")])
        err(read("/exposures", "tok-t1", as_of=3, deployment_id="d2"), 404, "not_found")
        page = ok(read("/exposures", as_of=3, limit=2), 200)
        self.assertEqual((pairs(page["exposures"]), page["has_more"]), ([("d1", "A1"), ("d1", "A2")], True))
        page = ok(read("/exposures", as_of=3, limit=2, after="d1/A2"), 200)
        self.assertEqual((pairs(page["exposures"]), page["has_more"]), ([("d1", "W1"), ("d2", "A1")], True))
        page = ok(read("/exposures", as_of=3, limit=2, after="d2/A1"), 200)
        self.assertEqual((pairs(page["exposures"]), page["has_more"]), ([("d2", "A2")], False))
        err(read("/deployments/d2", "tok-t1", as_of=3), 404, "not_found")
        self.assertEqual(ok(read("/deployments/d1", "tok-t1", as_of=3), 200)["deployment"]["last_scan_day"], 2)

    def test_equal_highest_is_live(self):
        """S-3.26"""
        self.rel(None, "libz", "1.0.0", 0)
        self.rel("heron", "libz", "1.0", 0)
        self.advise("A1", None, "libz", [(None, None)], 95, 1)
        self.advise("H1", "heron", "libz", [(None, None)], 40, 1)
        self.scan("d1", [(None, "libz", "1.0.0"), ("heron", "libz", "1.0")], 2)
        self.scan("d2", [("heron", "libz", "1.0.0")], 2)
        ok(post("/advisories/A1/exploited", {"day": 30}, FEED), 200)
        for d in ("d1", "d2"):
            live = (ok(get("/exposures?limit=500"), 200), ok(get("/summary"), 200), ok(get(f"/deployments/{d}"), 200))
            self.assertEqual(three_reads(30, dep=d), live)

    def test_deployment_as_of(self):
        """S-3.25 S-3.27 S-3.29"""
        self.rel(None, "libz", "1.0.0", 0)
        self.rel(None, "libz", "1.1.0", 0)
        base = ok(get("/deployments/d1"), 200)["deployment"]
        self.scan("d1", [(None, "libz", "1.0.0")], 2)
        self.scan("d1", [(None, "libz", "1.1.0")], 8)
        ok(post("/deployments/d1/changes", {"day": 9, "criticality": 5, "windows": [1, 2]}, OPS), 200)
        for d in (0, 1):
            self.assertEqual(ok(read("/deployments/d1", as_of=d), 200), {"deployment": base})
        d7 = ok(read("/deployments/d1", as_of=7), 200)["deployment"]
        self.assertEqual(d7, {**base, "packages": [{"ecosystem": "plain", "package": "libz", "version": "1.0.0"}],
                              "last_scan_day": 2})
        d8 = ok(read("/deployments/d1", as_of=8), 200)["deployment"]
        self.assertEqual((d8["packages"][0]["version"], d8["last_scan_day"], d8["criticality"], d8["windows"]),
                         ("1.1.0", 8, base["criticality"], base["windows"]))
        d9 = ok(read("/deployments/d1", as_of=9), 200)["deployment"]
        self.assertEqual(d9, ok(get("/deployments/d1"), 200)["deployment"])
        self.assertEqual((d9["criticality"], d9["windows"]), (5, [1, 2]))
        err(read("/deployments/zz", as_of="x"), 404, "not_found")
        err(read("/deployments/d2", "tok-t1", as_of="x"), 404, "not_found")
        err(read("/deployments/d1", as_of="x"), 422, "validation_failed")
        err(read("/deployments/d1", "nobody", as_of="x"), 401, "unauthenticated")

    def test_stale_refused_never_in_past(self):
        """S-3.21 S-3.26"""
        self.rel(None, "libz", "1.0.0", 0)
        self.advise("A1", None, "libz", [(None, None)], 50, 0)
        self.scan("d1", [(None, "libz", "1.0.0")], 2)
        ok(post("/deployments/d2/changes", {"day": 5, "criticality": 1}, OPS), 200)
        before = [three_reads(d) for d in range(6)]
        err(post("/deployments/d1/scans", {"day": 3, "packages": []}, SCANNER), 409, "stale_time")
        err(post("/deployments/d1/scans", {"day": 5, "packages": [{"package": "nope", "version": "1.0.0"}]}, SCANNER),
            409, "unknown_release")
        err(post("/deployments/d1/changes", {"day": 5, "criticality": 9}, OPS), 422, "validation_failed")
        err(post("/advisories/A1/exploited", {"day": 4}, FEED), 409, "stale_time")
        ok(post("/plans", {"day": 5, "slots": 3}, OPS), 201)
        ok(post("/tokens", {"team_id": "t1", "token": "tok-t1-b", "day": 5}, OPS), 200)
        after = [three_reads(d) for d in range(6)]
        self.assertEqual(after, before)


# --- a stage-2 document, a stage-1 document, an own document ------------------------------------------

class TestImport3(Base):
    def test_stage2_document(self):
        """S-3.31 S-3.32 S-3.45"""
        with open(os.path.join(HERE, "stage2_export.json")) as f:
            fx = json.load(f)
        a = request("POST", "/_test/import", raw=fx["export_raw"].encode())
        self.assertEqual(a.status, 204, a)
        for s in fx["answers"]:
            again = request(s["method"], s["path"], raw=s["body_raw"].encode(), token=s["token"], idem=s["key"])
            self.assertEqual((again.status, again.json), (s["status"], s["answer"]), s["path"])
        r2 = fx["reads_stage2"]
        for path in ("/deployments/d1", "/deployments/d%3A2", "/advisories/H1", "/advisories/W1", "/summary"):
            self.assertEqual(ok(get(path), 200), r2[path][1], path)
        want = [{**e, "via": [e["package"]]} for e in r2["/exposures?limit=500"][1]["exposures"]]
        self.assertEqual(ok(get("/exposures?limit=500"), 200)["exposures"], want)
        top = fx["highest_day"]
        for path in ("/exposures", "/summary", "/deployments/d1"):
            err(read(path, as_of=top - 1), 422, "validation_failed")
            err(read(path, as_of=0), 422, "validation_failed")
        self.assertEqual(ok(read("/summary", as_of=top), 200), r2["/summary"][1])
        self.assertEqual(ok(read("/exposures", as_of=top, limit=500), 200)["exposures"], want)
        # the quarter continues
        err(post("/releases", rel_body(None, "libz", "9.0.0", top - 1), FEED), 409, "stale_time")
        err(post("/plans", {"day": top, "slots": 1}, OPS), 409, "already_planned")
        err(get("/deployments/d1", "tok-t1"), 401, "unauthenticated")
        self.assertEqual(ok(get("/deployments/d1", "tok-t1-new"), 200)["deployment"]["deployment_id"], "d1")
        err(post("/releases", rel_body("heron", "libz", "2.0.0", top), FEED), 409, "already_released")
        err(post("/yanks", {"ecosystem": "wren", "package": "app", "version": "1.1.0-rc.1", "day": top}, FEED), 409, "already_yanked")
        self.rel("heron", "libz", "3.0", top + 2, [req("zz")])
        self.scan("d1", [("heron", "libz", "1.0")], top + 3)
        self.assertEqual(ok(read("/summary", as_of=top + 2), 200)["day"], top + 2)
        ok(read("/summary", as_of=top), 200)

    def test_stage1_document_still_imports(self):
        """S-3.33"""
        with open(os.path.join(HERE, "stage1_export.json")) as f:
            fx = json.load(f)
        a = request("POST", "/_test/import", raw=fx["export_raw"].encode())
        self.assertEqual(a.status, 204, a)
        for s in fx["answers"]:
            again = request(s["method"], s["path"], raw=s["body_raw"].encode(), token=s["token"], idem=s["key"])
            self.assertEqual((again.status, again.json), (s["status"], s["answer"]), s["path"])
        rows = ok(get("/exposures?limit=500"), 200)["exposures"]
        self.assertTrue(rows)
        for e in rows:
            self.assertEqual((e["ecosystem"], e["via"]), ("plain", [e["package"]]), e)

    def test_own_export_keeps_history(self):
        """S-3.35 S-1.82"""
        self.rel(None, "libz", "1.0.0", 0)
        self.rel(None, "libz", "1.1.0", 0)
        self.rel(None, "api", "1.0.0", 0, [req("libz", None, "1.1.0")])
        self.advise("A1", None, "libz", [(None, "1.1.0")], 75, 1)
        self.scan("d1", [(None, "api", "1.0.0"), (None, "libz", "1.0.0")], 2)
        ok(post("/deployments/d1/changes", {"day": 4, "criticality": 1}, OPS), 200)
        self.scan("d1", [(None, "libz", "1.1.0")], 6)
        self.scan("d2", [(None, "libz", "1.0.0")], 7)
        history = [three_reads(d) for d in range(8)]
        doc = request("GET", "/_test/export")
        self.assertEqual(doc.status, 200)
        reset(world(teams=("t9",), deployments=[("x", "t9", 1, ALL)]))
        self.assertEqual(request("POST", "/_test/import", raw=doc.raw).status, 204)
        self.assertEqual([three_reads(d) for d in range(8)], history)


if __name__ == "__main__":
    unittest.main()
