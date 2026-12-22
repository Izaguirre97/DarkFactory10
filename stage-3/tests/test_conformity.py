"""Conformity tests of stage 1, carried into stage 2 (records carry "ecosystem", S-2.4), one or more statements of verification/statements-1.md each."""
from __future__ import annotations

import json
import threading
import unittest

from kit import (FEED, OPS, SCANNER, advisory, exposures, get, key, ok, post, q, release,
                 request, reset, scan, world)

ALL = [0, 1, 2, 3, 4, 5, 6]


def err(a, status, code):
    assert a.status == status and a.code == code, f"expected {status} {code}, got {a}"
    e = a.json["error"]
    assert isinstance(e.get("message"), str), f"error without message text: {a}"


class Base(unittest.TestCase):
    def setUp(self):
        reset()


class TestRuntime(Base):
    def test_health_200(self):
        """S-1.26"""
        self.assertEqual(request("GET", "/health").status, 200)

    def test_reset_clears_state(self):
        """S-1.32 S-1.34 S-1.35"""
        release("libz", "1.0.0", 5)
        k = key()
        ok(post("/releases", {"package": "libz", "version": "1.1.0", "day": 6}, FEED, idem=k), 201)
        reset()
        s = ok(get("/summary"), 200)
        self.assertEqual(s["day"], 0)
        ok(post("/releases", {"package": "libz", "version": "1.0.0", "day": 0}, FEED), 201)
        # the key is forgotten: the same key and body is a fresh request again
        a = post("/releases", {"package": "libz", "version": "1.1.0", "day": 6}, FEED, idem=k)
        self.assertEqual(a.status, 201, a)

    def test_reset_invalid_changes_nothing(self):
        """S-1.32 S-1.33"""
        release("libz", "1.0.0", 3)
        bad = []
        w = world()
        w["teams"].append({"team_id": "t1", "token": "x9"}); bad.append(w)
        w = world(); w["teams"][1]["token"] = w["teams"][0]["token"]; bad.append(w)
        w = world(); w["feed_token"] = w["ops_token"]; bad.append(w)
        w = world(); w["teams"][0]["token"] = FEED; bad.append(w)
        w = world(); w["teams"][0]["token"] = ""; bad.append(w)
        w = world(); w["teams"][0]["team_id"] = ""; bad.append(w)
        for crit in (0, 6, "3", 2.5, None):
            w = world(); w["deployments"][0]["criticality"] = crit; bad.append(w)
        for win in ([], [7], [-1], [1, 1], "0", [0.5]):
            w = world(); w["deployments"][0]["windows"] = win; bad.append(w)
        w = world(); w["deployments"][0]["team_id"] = "nope"; bad.append(w)
        w = world(); w["deployments"].append(dict(w["deployments"][0])); bad.append(w)
        w = world(); w["extra"] = 1; bad.append(w)
        w = world(); w["teams"][0]["extra"] = 1; bad.append(w)
        w = world(); w["deployments"][0]["extra"] = 1; bad.append(w)
        w = world(); del w["ops_token"]; bad.append(w)
        for body in bad:
            a = request("POST", "/_test/reset", body=body)
            err(a, 422, "validation_failed")
        a = request("POST", "/_test/reset", raw=b"{not json")
        err(a, 422, "validation_failed")
        # nothing changed: the release is still there, the day is still 3
        err(post("/releases", {"package": "libz", "version": "1.0.0", "day": 3}, FEED), 409, "already_released")
        self.assertEqual(ok(get("/summary"), 200)["day"], 3)

    def test_error_shape(self):
        """S-1.27"""
        a = get("/summary", token="nobody")
        err(a, 401, "unauthenticated")
        self.assertEqual(set(a.json), {"error"})
        self.assertEqual(set(a.json["error"]), {"code", "message"})


class TestAccess(Base):
    def test_401(self):
        """S-1.36"""
        body = {"package": "libz", "version": "1.0.0", "day": 0}
        err(request("POST", "/releases", body=body, idem=key()), 401, "unauthenticated")
        err(post("/releases", body, "unknown-token"), 401, "unauthenticated")
        err(request("GET", "/summary", headers={"Authorization": "Basic b3BzLXRvaw=="}), 401, "unauthenticated")
        err(request("GET", "/exposures"), 401, "unauthenticated")
        err(request("GET", "/deployments/d1"), 401, "unauthenticated")

    def test_403_per_caller(self):
        """S-1.37"""
        rel = {"package": "libz", "version": "1.0.0", "day": 0}
        for tok in (SCANNER, OPS, "tok-t1"):
            err(post("/releases", rel, tok), 403, "forbidden")
        adv = {"advisory_id": "A1", "package": "libz", "ranges": [{"introduced": None, "fixed": None}],
               "severity": 50, "likelihood": 10, "day": 0}
        for tok in (SCANNER, OPS, "tok-t1"):
            err(post("/advisories", adv, tok), 403, "forbidden")
        release("libz", "1.0.0", 0)
        advisory("A1", "libz", [(None, None)], 50, 0)
        for tok in (SCANNER, OPS, "tok-t1"):
            err(post("/advisories/A1/exploited", {"day": 0}, tok), 403, "forbidden")
        sc = {"day": 0, "packages": []}
        for tok in (FEED, OPS, "tok-t1"):
            err(post("/deployments/d1/scans", sc, tok), 403, "forbidden")
        for tok in (FEED, SCANNER, "tok-t1"):
            err(post("/plans", {"day": 0, "slots": 1}, tok), 403, "forbidden")
            err(post("/deployments/d1/changes", {"day": 0, "criticality": 2}, tok), 403, "forbidden")
            err(post("/tokens", {"team_id": "t1", "token": "new-1", "day": 0}, tok), 403, "forbidden")
            err(get("/summary", tok), 403, "forbidden")
            err(get("/advisories/A1", tok), 403, "forbidden")
        for tok in (FEED, SCANNER):
            err(get("/deployments/d1", tok), 403, "forbidden")
            err(get("/exposures", tok), 403, "forbidden")

    def test_team_reads_own_only(self):
        """S-1.38 S-1.64 S-1.66"""
        release("libz", "1.0.0", 0)
        scan("d1", {"libz": "1.0.0"}, 0)
        scan("d2", {"libz": "1.0.0"}, 0)
        advisory("A1", "libz", [(None, None)], 50, 0)
        self.assertEqual(ok(get("/deployments/d1", "tok-t1"), 200)["deployment"]["deployment_id"], "d1")
        err(get("/deployments/d2", "tok-t1"), 404, "not_found")
        err(get("/deployments/nope", "tok-t1"), 404, "not_found")
        mine = exposures(token="tok-t1")
        self.assertEqual([e["deployment_id"] for e in mine], ["d1"])
        err(get("/exposures?deployment_id=d2", "tok-t1"), 404, "not_found")
        err(get("/exposures?deployment_id=nope", "tok-t1"), 404, "not_found")
        err(get("/exposures?deployment_id=nope", OPS), 404, "not_found")
        self.assertEqual(len(exposures()), 2)
        self.assertEqual([e["deployment_id"] for e in exposures(deployment_id="d2")], ["d2"])

    def test_unknown_path_ids(self):
        """S-1.30"""
        err(get("/deployments/zz"), 404, "not_found")
        err(get("/advisories/zz"), 404, "not_found")
        err(post("/deployments/zz/scans", {"day": 0, "packages": []}, SCANNER), 404, "not_found")
        err(post("/deployments/zz/changes", {"day": 0, "criticality": 2}, OPS), 404, "not_found")
        err(post("/advisories/zz/exploited", {"day": 0}, FEED), 404, "not_found")


class TestPrecedence(Base):
    def test_token_before_body_and_path(self):
        """S-1.31: token, then what the caller may do, then path ids, then the body"""
        err(request("POST", "/releases", raw=b"{bad", idem=key()), 401, "unauthenticated")
        err(post("/releases", None, "nobody", raw=b"{bad"), 401, "unauthenticated")
        err(post("/deployments/zz/scans", None, "nobody", raw=b"{bad"), 401, "unauthenticated")
        err(post("/deployments/zz/scans", None, FEED, raw=b"{bad"), 403, "forbidden")
        err(post("/releases", None, SCANNER, raw=b"{bad"), 403, "forbidden")
        err(post("/deployments/zz/scans", None, SCANNER, raw=b"{bad"), 404, "not_found")
        err(post("/advisories/zz/exploited", {"day": -1}, FEED), 404, "not_found")
        err(post("/deployments/zz/scans", {"day": 0, "packages": []}, SCANNER, idem=None), 404, "not_found")
        err(get("/deployments/d2", FEED), 403, "forbidden")
        err(get("/deployments/nope", SCANNER), 403, "forbidden")
        err(get("/advisories/nope", "tok-t1"), 403, "forbidden")
        err(post("/deployments/nope/changes", {"day": 0, "criticality": 2}, SCANNER), 403, "forbidden")
        err(post("/deployments/nope/changes", None, OPS, raw=b"{bad"), 404, "not_found")

    def test_body_before_key_reuse_and_stale(self):
        """S-1.31: the body, then a repeated key, then stale_time, then state"""
        k = key()
        ok(post("/releases", {"package": "libz", "version": "1.0.0", "day": 5}, FEED, idem=k), 201)
        # same key, invalid body: the body fails first
        err(post("/releases", {"package": "libz", "version": "1.0", "day": 5}, FEED, idem=k), 422, "validation_failed")
        # same key, other valid body with a stale day: key reuse comes before stale_time
        err(post("/releases", {"package": "libz", "version": "1.1.0", "day": 1}, FEED, idem=k), 409, "idempotency_key_reuse")
        # stale day and an invalid body: the body first
        err(post("/releases", {"package": "LIBZ", "version": "1.1.0", "day": 1}, FEED), 422, "validation_failed")
        # stale before the state (already released / unknown release / already exists)
        err(post("/releases", {"package": "libz", "version": "1.0.0", "day": 1}, FEED), 409, "stale_time")
        err(post("/deployments/d1/scans", {"day": 1, "packages": [{"package": "x", "version": "9.9.9"}]}, SCANNER), 409, "stale_time")
        advisory("A1", "libz", [(None, None)], 50, 5)
        err(post("/advisories", {"advisory_id": "A1", "package": "libz", "ranges": [{"introduced": None, "fixed": None}],
                                 "severity": 50, "likelihood": 1, "day": 4}, FEED), 409, "stale_time")
        ok(post("/advisories/A1/exploited", {"day": 6}, FEED), 200)
        err(post("/advisories/A1/exploited", {"day": 5}, FEED), 409, "stale_time")
        ok(post("/plans", {"day": 8, "slots": 1}, OPS), 201)
        err(post("/plans", {"day": 7, "slots": 1}, OPS), 409, "stale_time")
        # a missing key is a validation failure, after the path
        err(post("/releases", {"package": "libz", "version": "2.0.0", "day": 9}, FEED, idem=None), 422, "validation_failed")

    def test_token_unknown_team_after_stale(self):
        """S-1.31 S-1.44 (reading S-1.44: unknown team is the state, after stale_time)"""
        release("libz", "1.0.0", 5)
        err(post("/tokens", {"team_id": "nope", "token": "fresh-1", "day": 2}, OPS), 409, "stale_time")
        err(post("/tokens", {"team_id": "nope", "token": "fresh-1", "day": 5}, OPS), 404, "not_found")
        err(post("/tokens", {"team_id": "t1", "token": FEED, "day": 2}, OPS), 409, "stale_time")


class TestDays(Base):
    def test_day_validation(self):
        """S-1.15"""
        for day in (-1, "3", 1.5, True, None, [1]):
            err(post("/releases", {"package": "libz", "version": "1.0.0", "day": day}, FEED), 422, "validation_failed")
        err(post("/releases", {"package": "libz", "version": "1.0.0"}, FEED), 422, "validation_failed")
        err(post("/plans", {"slots": 1}, OPS), 422, "validation_failed")
        err(post("/deployments/d1/scans", {"packages": []}, SCANNER), 422, "validation_failed")
        ok(post("/releases", {"package": "libz", "version": "1.0.0", "day": 0}, FEED), 201)

    def test_stale_time_and_rise(self):
        """S-1.17 S-1.18 S-1.16"""
        release("libz", "1.0.0", 5)
        err(post("/releases", {"package": "libz", "version": "1.1.0", "day": 4}, FEED), 409, "stale_time")
        release("libz", "1.1.0", 5)       # equal to the highest: accepted
        # refusals with a higher day do not raise it
        err(post("/releases", {"package": "libz", "version": "1.1.0", "day": 50}, FEED), 409, "already_released")
        err(post("/releases", {"package": "libz", "version": "x", "day": 60}, FEED), 422, "validation_failed")
        err(post("/deployments/d1/scans", {"day": 70, "packages": [{"package": "libz", "version": "9.0.0"}]}, SCANNER), 409, "unknown_release")
        self.assertEqual(ok(get("/summary"), 200)["day"], 5)
        release("libz", "1.2.0", 6)
        self.assertEqual(ok(get("/summary"), 200)["day"], 6)
        # every kind of 200/201 raises it
        scan("d1", {"libz": "1.0.0"}, 7)
        ok(post("/deployments/d1/changes", {"day": 8, "criticality": 1}, OPS), 200)
        advisory("A1", "libz", [(None, None)], 10, 9)
        ok(post("/advisories/A1/exploited", {"day": 10}, FEED), 200)
        ok(post("/tokens", {"team_id": "t1", "token": "t1-new", "day": 11}, OPS), 200)
        ok(post("/plans", {"day": 12, "slots": 0}, OPS), 201)
        self.assertEqual(ok(get("/summary"), 200)["day"], 12)
        for path, body, tok in (("/releases", {"package": "libz", "version": "3.0.0", "day": 11}, FEED),
                                ("/deployments/d1/scans", {"day": 11, "packages": []}, SCANNER),
                                ("/deployments/d1/changes", {"day": 11, "criticality": 2}, OPS),
                                ("/tokens", {"team_id": "t1", "token": "t1-n2", "day": 11}, OPS),
                                ("/plans", {"day": 11, "slots": 0}, OPS)):
            err(post(path, body, tok), 409, "stale_time")


class TestVersions(Base):
    BAD = ["1.2", "1.2.3.4", "01.2.3", "1.02.3", "1.2.03", "1.2.3 ", " 1.2.3", "v1.2.3", "1.2.3-rc1",
           "1234567890.0.0", "0.0.1234567890", "-1.0.0", "1..3", "", "1.2.3\n", "+1.2.3",
           "\uff11.2.3", "1.2.3+b", "a.b.c", "1.2.x", "00.0.0"]

    def test_version_syntax(self):
        """S-1.20"""
        for ver in self.BAD + [123, None, ["1.2.3"]]:
            err(post("/releases", {"package": "libz", "version": ver, "day": 0}, FEED), 422, "validation_failed")
        for ver in ("0.0.0", "999999999.999999999.999999999", "10.0.1", "100000000.0.0"):
            release("libz", ver, 0)
        for ver in self.BAD[:6]:
            err(post("/advisories", {"advisory_id": "A1", "package": "libz", "ranges": [{"introduced": ver, "fixed": None}],
                                     "severity": 1, "likelihood": 1, "day": 0}, FEED), 422, "validation_failed")
            err(post("/deployments/d1/scans", {"day": 0, "packages": [{"package": "libz", "version": ver}]}, SCANNER),
                422, "validation_failed")

    def test_numeric_compare(self):
        """S-1.21 S-1.22 S-1.23"""
        for ver in ("1.8.9", "1.9.0", "1.9.5", "1.10.0", "2.0.0"):
            release("libz", ver, 0)
        # introduced 1.9.0 is older than fixed 1.10.0 numerically (not as text)
        advisory("A1", "libz", [("1.9.0", "1.10.0")], 50, 0)
        scan("d1", {"libz": "1.9.5"}, 1)
        scan("d2", {"libz": "1.10.0"}, 1)
        got = exposures()
        self.assertEqual([(e["deployment_id"], e["advisory_id"]) for e in got], [("d1", "A1")])
        plan = ok(post("/plans", {"day": 2, "slots": 5}, OPS), 201)["plan"]
        ups = {(u["deployment_id"], u["package"]): u["version"] for u in plan["upgrades"]}
        self.assertIn(("d1", "libz"), ups)
        self.assertIn(ups[("d1", "libz")], ("1.10.0", "2.0.0"))

    def test_range_bounds(self):
        """S-1.22"""
        for ver in ("1.0.0", "1.1.0", "1.2.0", "0.9.9"):
            release("libz", ver, 0)
        advisory("A1", "libz", [("1.0.0", "1.2.0")], 50, 0)
        advisory("A2", "libz", [(None, None)], 50, 0)
        advisory("A3", "libz", [(None, "1.0.0")], 50, 0)
        advisory("A4", "libz", [("1.2.0", None)], 50, 0)
        cases = {"0.9.9": {"A2", "A3"}, "1.0.0": {"A1", "A2"}, "1.1.0": {"A1", "A2"}, "1.2.0": {"A2", "A4"}}
        for ver, want in cases.items():
            scan("d1", {"libz": ver}, 1)
            self.assertEqual({e["advisory_id"] for e in exposures()}, want, ver)

    def test_range_validation(self):
        """S-1.23 S-1.28 S-1.29 S-1.47"""
        def adv(ranges, **kw):
            body = {"advisory_id": "A1", "package": "libz", "ranges": ranges, "severity": 50, "likelihood": 1, "day": 0}
            body.update(kw)
            return post("/advisories", body, FEED)
        r = {"introduced": None, "fixed": None}
        for ranges in ([{"introduced": "1.2.0", "fixed": "1.2.0"}], [{"introduced": "1.10.0", "fixed": "1.9.0"}],
                       [], [r] * 11, [{"introduced": None}], [{"fixed": None}], [{"introduced": None, "fixed": None, "x": 1}],
                       "x", None, [None]):
            err(adv(ranges), 422, "validation_failed")
        for kw in ({"severity": 101}, {"severity": -1}, {"severity": "5"}, {"severity": 5.5}, {"likelihood": 1001},
                   {"likelihood": -1}, {"likelihood": None}, {"advisory_id": ""}, {"advisory_id": "a" * 65},
                   {"advisory_id": "a/b"}, {"advisory_id": "a b"}, {"package": "Libz"}, {"extra": 1}):
            err(adv([r], **kw), 422, "validation_failed")
        ok(adv([r] * 10, severity=100, likelihood=1000, advisory_id="A." + "x" * 62), 201)
        ok(adv([r], severity=0, likelihood=0, advisory_id="Az09_.:-"), 201)


class TestNames(Base):
    def test_package_and_id_syntax(self):
        """S-1.24"""
        for name in ("Libz", "-libz", "lib_z", "lib.z", "", "a" * 65, "lib z", "libz/", "ä"):
            err(post("/releases", {"package": name, "version": "1.0.0", "day": 0}, FEED), 422, "validation_failed")
        for name in ("a", "0", "a-", "a" * 64, "9lib-z-"):
            release(name, "1.0.0", 0)
        body = world(teams=["T.1:x-y_z", "t" * 64],
                     deployments=[("D:1.a-b_c", "T.1:x-y_z", 1, [0]), ("x" * 64, "t" * 64, 5, [6])])
        reset(body)
        self.assertEqual(ok(get("/deployments/" + q("D:1.a-b_c")), 200)["deployment"]["team_id"], "T.1:x-y_z")
        for bad in ("a/b", "a b", "x" * 65, "é"):
            err(request("POST", "/_test/reset", body=world(teams=[bad], deployments=[])), 422, "validation_failed")
            err(request("POST", "/_test/reset", body=world(teams=["t1"], deployments=[(bad, "t1", 1, [0])])), 422, "validation_failed")


class TestReleasesAdvisories(Base):
    def test_release(self):
        """S-1.45 S-1.46"""
        a = post("/releases", {"package": "libz", "version": "1.2.0", "day": 0}, FEED)
        self.assertEqual(ok(a, 201), {"release": {"ecosystem": "plain", "package": "libz", "version": "1.2.0", "day": 0, "requires": []}})
        err(post("/releases", {"package": "libz", "version": "1.2.0", "day": 1}, FEED), 409, "already_released")
        release("libz", "1.2.1", 1)
        release("other", "1.2.0", 1)
        err(post("/releases", {"package": "libz", "version": "1.2.0", "extra": 1, "day": 1}, FEED), 422, "validation_failed")

    def test_advisory(self):
        """S-1.47 S-1.48 S-1.50"""
        a = post("/advisories", {"advisory_id": "A1", "package": "nopkg", "ranges": [{"introduced": "1.0.0", "fixed": "1.2.0"}],
                                 "severity": 75, "likelihood": 120, "day": 3}, FEED)
        want = {"advisory": {"advisory_id": "A1", "ecosystem": "plain", "package": "nopkg", "ranges": [{"introduced": "1.0.0", "fixed": "1.2.0"}],
                             "severity": 75, "likelihood": 120, "published_day": 3, "exploited_day": None}}
        self.assertEqual(ok(a, 201), want)
        self.assertEqual(ok(get("/advisories/A1"), 200), want)
        err(post("/advisories", {"advisory_id": "A1", "package": "other", "ranges": [{"introduced": None, "fixed": None}],
                                 "severity": 1, "likelihood": 1, "day": 3}, FEED), 409, "already_exists")

    def test_exploited(self):
        """S-1.49 S-1.63"""
        release("libz", "1.0.0", 0)
        scan("d1", {"libz": "1.0.0"}, 0)
        advisory("A1", "libz", [(None, None)], 50, 2)
        self.assertFalse(exposures()[0]["exploited"])
        a = ok(post("/advisories/A1/exploited", {"day": 9}, FEED), 200)
        self.assertEqual(a["advisory"]["exploited_day"], 9)
        self.assertEqual(a["advisory"]["published_day"], 2)
        self.assertEqual(ok(get("/advisories/A1"), 200)["advisory"]["exploited_day"], 9)
        self.assertTrue(exposures()[0]["exploited"])
        err(post("/advisories/A1/exploited", {"day": 10}, FEED), 409, "already_exploited")
        err(post("/advisories/A1/exploited", {"day": 10, "x": 1}, FEED), 422, "validation_failed")


class TestDeployments(Base):
    def test_record_and_scan_replace(self):
        """S-1.51 S-1.53 S-1.1"""
        d = ok(get("/deployments/d1"), 200)["deployment"]
        self.assertEqual(set(d), {"deployment_id", "team_id", "criticality", "windows", "packages", "last_scan_day"})
        self.assertEqual((d["deployment_id"], d["team_id"], d["criticality"], sorted(d["windows"]), d["packages"], d["last_scan_day"]),
                         ("d1", "t1", 3, ALL, [], None))
        for p in ("zeta", "alpha", "mid", "alpha-2", "alpha2"):
            release(p, "1.0.0", 0)
        a = ok(post("/deployments/d1/scans", {"day": 4, "packages": [{"package": p, "version": "1.0.0"}
                                                                      for p in ("zeta", "alpha", "mid", "alpha2", "alpha-2")]}, SCANNER), 200)
        self.assertEqual([p["package"] for p in a["deployment"]["packages"]], ["alpha", "alpha-2", "alpha2", "mid", "zeta"])
        self.assertEqual(a["deployment"]["last_scan_day"], 4)
        scan("d1", {"mid": "1.0.0"}, 5)
        d = ok(get("/deployments/d1"), 200)["deployment"]
        self.assertEqual((d["packages"], d["last_scan_day"]), ([{"ecosystem": "plain", "package": "mid", "version": "1.0.0"}], 5))
        scan("d1", {}, 6)
        d = ok(get("/deployments/d1"), 200)["deployment"]
        self.assertEqual((d["packages"], d["last_scan_day"]), ([], 6))

    def test_scan_refusals(self):
        """S-1.52 S-1.28 S-1.29"""
        release("libz", "1.0.0", 0)
        release("libz", "1.1.0", 0)
        err(post("/deployments/d1/scans", {"day": 1, "packages": [{"package": "libz", "version": "1.0.0"},
                                                                  {"package": "libz", "version": "1.1.0"}]}, SCANNER), 422, "validation_failed")
        err(post("/deployments/d1/scans", {"day": 1, "packages": [{"package": "libz", "version": "1.2.0"}]}, SCANNER), 409, "unknown_release")
        err(post("/deployments/d1/scans", {"day": 1, "packages": [{"package": "nope", "version": "1.0.0"}]}, SCANNER), 409, "unknown_release")
        for body in ({"day": 1}, {"day": 1, "packages": None}, {"day": 1, "packages": {"libz": "1.0.0"}},
                     {"day": 1, "packages": [{"package": "libz"}]}, {"day": 1, "packages": [{"package": "libz", "version": "1.0.0", "x": 1}]},
                     {"day": 1, "packages": [], "x": 1}):
            err(post("/deployments/d1/scans", body, SCANNER), 422, "validation_failed")
        self.assertIsNone(ok(get("/deployments/d1"), 200)["deployment"]["last_scan_day"])

    def test_changes(self):
        """S-1.54 S-1.55 S-1.56 S-1.72 S-1.73"""
        release("libz", "1.0.0", 0)
        scan("d1", {"libz": "1.0.0"}, 0)
        advisory("A1", "libz", [(None, None)], 75, 2)
        fix_by = exposures()[0]["fix_by"]
        self.assertEqual(fix_by, 32)
        self.assertEqual(ok(get("/summary"), 200)["risk"], 3 * 75)
        a = ok(post("/deployments/d1/changes", {"day": 20, "criticality": 5}, OPS), 200)["deployment"]
        self.assertEqual((a["criticality"], sorted(a["windows"])), (5, ALL))
        self.assertEqual(ok(get("/summary"), 200)["risk"], 5 * 75)
        a = ok(post("/deployments/d1/changes", {"day": 21, "windows": [4, 1]}, OPS), 200)["deployment"]
        self.assertEqual((a["criticality"], sorted(a["windows"])), (5, [1, 4]))
        a = ok(post("/deployments/d1/changes", {"day": 22, "windows": [2], "criticality": 1}, OPS), 200)["deployment"]
        self.assertEqual((a["criticality"], a["windows"]), (1, [2]))
        self.assertEqual(exposures()[0]["fix_by"], 32)
        for body in ({"day": 23}, {"day": 23, "criticality": 0}, {"day": 23, "criticality": 6}, {"day": 23, "windows": []},
                     {"day": 23, "windows": [7]}, {"day": 23, "windows": [1, 1]}, {"day": 23, "criticality": None},
                     {"day": 23, "criticality": 2, "team_id": "t2"}, {"day": 23, "windows": "1"}):
            err(post("/deployments/d1/changes", body, OPS), 422, "validation_failed")
        d = ok(get("/deployments/d1"), 200)["deployment"]
        self.assertEqual((d["criticality"], d["windows"], d["team_id"]), (1, [2], "t1"))


class TestExposures(Base):
    def test_open_by_scan_and_publication(self):
        """S-1.58 S-1.61 S-1.62 S-1.2"""
        release("libz", "1.0.0", 0)
        release("libz", "1.2.0", 0)
        scan("d1", {"libz": "1.0.0"}, 1)
        advisory("A1", "libz", [("1.0.0", "1.2.0")], 75, 3)
        scan("d2", {"libz": "1.0.0"}, 4)
        got = exposures()
        self.assertEqual(got, [
            {"deployment_id": "d1", "advisory_id": "A1", "ecosystem": "plain", "package": "libz", "version": "1.0.0", "via": ["libz"],
             "opened_day": 3, "fix_by": 33, "exploited": False, "overdue": False},
            {"deployment_id": "d2", "advisory_id": "A1", "ecosystem": "plain", "package": "libz", "version": "1.0.0", "via": ["libz"],
             "opened_day": 4, "fix_by": 34, "exploited": False, "overdue": False}])
        scan("d1", {"libz": "1.2.0"}, 5)
        self.assertEqual([e["deployment_id"] for e in exposures()], ["d2"])

    def test_reopen_is_new(self):
        """S-1.59 S-1.6"""
        release("libz", "1.0.0", 0)
        release("libz", "1.2.0", 0)
        advisory("A1", "libz", [("1.0.0", "1.2.0")], 95, 0)
        scan("d1", {"libz": "1.0.0"}, 1)
        self.assertEqual(exposures()[0]["fix_by"], 8)
        scan("d1", {"libz": "1.2.0"}, 3)
        scan("d1", {"libz": "1.0.0"}, 10)
        e = exposures()[0]
        self.assertEqual((e["opened_day"], e["fix_by"], e["overdue"]), (10, 17, False))
        # dropping the package closes it too
        scan("d1", {}, 11)
        scan("d1", {"libz": "1.0.0"}, 12)
        self.assertEqual(exposures()[0]["opened_day"], 12)

    def test_version_move_inside_keeps_exposure(self):
        """S-1.60 S-1.61 S-1.6"""
        for ver in ("1.0.0", "1.1.0", "2.0.0", "2.1.0"):
            release("libz", ver, 0)
        advisory("A1", "libz", [("1.0.0", "1.5.0"), ("2.0.0", "2.5.0")], 50, 0)
        scan("d1", {"libz": "1.0.0"}, 1)
        scan("d1", {"libz": "1.1.0"}, 2)
        scan("d1", {"libz": "2.1.0"}, 3)
        e = exposures()[0]
        self.assertEqual((e["version"], e["opened_day"], e["fix_by"]), ("2.1.0", 1, 91))

    def test_fix_by_bands(self):
        """S-1.62"""
        release("libz", "1.0.0", 0)
        scan("d1", {"libz": "1.0.0"}, 0)
        bands = {100: 7, 90: 7, 89: 30, 70: 30, 69: 90, 40: 90, 39: 180, 0: 180}
        for i, sev in enumerate(bands):
            advisory(f"A{i}", "libz", [(None, None)], sev, 2)
        got = {e["advisory_id"]: e["fix_by"] for e in exposures()}
        self.assertEqual(got, {f"A{i}": 2 + days for i, days in enumerate(bands.values())})

    def test_overdue_and_summary(self):
        """S-1.63 S-1.72 S-1.73"""
        release("libz", "1.0.0", 0)
        scan("d1", {"libz": "1.0.0"}, 0)   # crit 3
        scan("d2", {"libz": "1.0.0"}, 0)   # crit 2
        advisory("A1", "libz", [(None, None)], 95, 1)   # fix_by 8
        advisory("A2", "libz", [(None, None)], 20, 1)   # fix_by 181
        release("other", "1.0.0", 8)
        self.assertFalse(any(e["overdue"] for e in exposures()))
        s = ok(get("/summary"), 200)
        self.assertEqual(s, {"day": 8, "open_exposures": 4, "overdue": 0, "exploited_open": 0,
                             "risk": 3 * 95 + 3 * 20 + 2 * 95 + 2 * 20})
        release("other", "1.0.1", 9)
        self.assertEqual({(e["deployment_id"], e["advisory_id"]) for e in exposures() if e["overdue"]}, {("d1", "A1"), ("d2", "A1")})
        ok(post("/advisories/A1/exploited", {"day": 9}, FEED), 200)
        s = ok(get("/summary"), 200)
        self.assertEqual(s, {"day": 9, "open_exposures": 4, "overdue": 2, "exploited_open": 2,
                             "risk": 3 * 95 * 50 + 3 * 20 + 2 * 95 * 50 + 2 * 20})

    def test_order_and_pages(self):
        """S-1.64 S-1.65 S-1.25"""
        ids = ["D9", "D10", "a", "B", "b.1", "b-1", "b:1", "b_1"]
        body = world(teams=["t1"], deployments=[(d, "t1", 1, ALL) for d in ids])
        reset(body)
        release("libz", "1.0.0", 0)
        for d in ids:
            scan(d, {"libz": "1.0.0"}, 0)
        aids = ["X1", "X10", "X2", "x0", "Y"]
        for a in aids:
            advisory(a, "libz", [(None, None)], 10, 0)
        want = [(d, a) for d in sorted(ids) for a in sorted(aids)]
        got = exposures(limit=7)
        self.assertEqual([(e["deployment_id"], e["advisory_id"]) for e in got], want)
        page = ok(get("/exposures"), 200)
        self.assertEqual(len(page["exposures"]), 40)
        self.assertFalse(page["has_more"])
        page = ok(get("/exposures?limit=40"), 200)
        self.assertFalse(page["has_more"])
        page = ok(get("/exposures?limit=39"), 200)
        self.assertTrue(page["has_more"])
        page = ok(get("/exposures?limit=1&after=" + q("D9/X10")), 200)
        self.assertEqual([(e["deployment_id"], e["advisory_id"]) for e in page["exposures"]], [("D9", "X2")])
        # an after between existing entries, made of ids that exist nowhere
        page = ok(get("/exposures?limit=2&after=" + q("C/a")), 200)
        self.assertEqual([(e["deployment_id"], e["advisory_id"]) for e in page["exposures"]], [("D10", "X1"), ("D10", "X10")])
        page = ok(get("/exposures?limit=2&after=" + q("D10/zz")), 200)
        self.assertEqual([(e["deployment_id"], e["advisory_id"]) for e in page["exposures"]], [("D9", "X1"), ("D9", "X10")])
        page = ok(get("/exposures?after=" + q("b_1/x0")), 200)
        self.assertEqual((page["exposures"], page["has_more"]), ([], False))
        page = ok(get("/exposures?deployment_id=" + q("b:1") + "&limit=2&after=" + q("b:1/X1")), 200)
        self.assertEqual([e["advisory_id"] for e in page["exposures"]], ["X10", "X2"])
        self.assertTrue(page["has_more"])

    def test_list_refusals(self):
        """S-1.66"""
        for qs in ("limit=0", "limit=501", "limit=x", "limit=-1", "limit=1.5", "after=x", "after=a/b/c",
                   "after=" + q("a b/c"), "after=/a", "after=a/"):
            err(get("/exposures?" + qs), 422, "validation_failed")
        self.assertFalse(ok(get("/exposures?limit=500"), 200)["has_more"])
        ok(get("/exposures?limit=1"), 200)


class TestTokens(Base):
    def test_team_token(self):
        """S-1.39 S-1.43"""
        release("libz", "1.0.0", 0)
        a = ok(post("/tokens", {"team_id": "t1", "token": "t1-new", "day": 12}, OPS), 200)
        self.assertEqual(a, {"token": {"team_id": "t1", "day": 12}})
        err(get("/deployments/d1", "tok-t1"), 401, "unauthenticated")
        self.assertEqual(ok(get("/deployments/d1", "t1-new"), 200)["deployment"]["deployment_id"], "d1")
        err(get("/deployments/d2", "t1-new"), 404, "not_found")

    def test_role_token(self):
        """S-1.40 (reading) S-1.43 S-1.76"""
        k = key()
        body = {"package": "libz", "version": "1.0.0", "day": 1}
        first = post("/releases", body, FEED, idem=k)
        ok(first, 201)
        a = ok(post("/tokens", {"role": "feed", "token": "feed-new", "day": 2}, OPS), 200)
        self.assertNotIn("feed-new", json.dumps(a))
        err(post("/releases", {"package": "libz", "version": "1.1.0", "day": 2}, FEED), 401, "unauthenticated")
        again = post("/releases", body, "feed-new", idem=k)
        self.assertEqual((again.status, again.json), (first.status, first.json))
        release_new = post("/releases", {"package": "libz", "version": "1.1.0", "day": 2}, "feed-new")
        ok(release_new, 201)
        ok(post("/tokens", {"role": "scanner", "token": "scan-new", "day": 2}, OPS), 200)
        err(post("/deployments/d1/scans", {"day": 2, "packages": []}, SCANNER), 401, "unauthenticated")
        ok(post("/deployments/d1/scans", {"day": 2, "packages": []}, "scan-new"), 200)
        err(post("/releases", {"package": "libz", "version": "1.2.0", "day": 2}, "scan-new"), 403, "forbidden")

    def test_token_refusals(self):
        """S-1.41 S-1.42"""
        for body in ({"token": "n1", "day": 0}, {"team_id": "t1", "role": "feed", "token": "n1", "day": 0},
                     {"role": "ops", "token": "n1", "day": 0}, {"role": "team", "token": "n1", "day": 0},
                     {"feed": True, "token": "n1", "day": 0}, {"team_id": "t1", "day": 0}, {"team_id": "t1", "token": "", "day": 0},
                     {"team_id": "t1", "token": 5, "day": 0}, {"team_id": "t1", "token": "n1", "day": 0, "x": 1},
                     {"team_id": "t1", "token": "n1"}):
            err(post("/tokens", body, OPS), 422, "validation_failed")
        err(post("/tokens", {"team_id": "t9", "token": "n1", "day": 0}, OPS), 404, "not_found")
        for taken in (FEED, SCANNER, OPS, "tok-t1", "tok-t2"):
            err(post("/tokens", {"team_id": "t1", "token": taken, "day": 0}, OPS), 409, "token_taken")
        ok(post("/tokens", {"team_id": "t1", "token": "n1", "day": 0}, OPS), 200)
        # held before: the old one and the new one, for any caller
        for taken in ("tok-t1", "n1"):
            err(post("/tokens", {"team_id": "t2", "token": taken, "day": 0}, OPS), 409, "token_taken")
            err(post("/tokens", {"role": "feed", "token": taken, "day": 0}, OPS), 409, "token_taken")
        err(post("/tokens", {"team_id": "t1", "token": "tok-t1", "day": 0}, OPS), 409, "token_taken")
        err(get("/summary", "tok-t1"), 401, "unauthenticated")


class TestRepeats(Base):
    def test_key_header(self):
        """S-1.75"""
        body = {"package": "libz", "version": "1.0.0", "day": 0}
        err(post("/releases", body, FEED, idem=None), 422, "validation_failed")
        err(post("/releases", body, FEED, idem=""), 422, "validation_failed")
        err(post("/releases", body, FEED, idem="k" * 201), 422, "validation_failed")
        ok(post("/releases", body, FEED, idem="k" * 200), 201)
        ok(post("/releases", {"package": "libz", "version": "1.0.1", "day": 0}, FEED, idem="k"), 201)
        for path, b, tok in (("/advisories", {"advisory_id": "A", "package": "libz", "ranges": [{"introduced": None, "fixed": None}],
                                              "severity": 1, "likelihood": 1, "day": 0}, FEED),
                             ("/deployments/d1/scans", {"day": 0, "packages": []}, SCANNER),
                             ("/deployments/d1/changes", {"day": 0, "criticality": 1}, OPS),
                             ("/tokens", {"team_id": "t1", "token": "zz", "day": 0}, OPS),
                             ("/plans", {"day": 0, "slots": 1}, OPS)):
            err(post(path, b, tok, idem=None), 422, "validation_failed")
        self.assertIsNone(ok(get("/deployments/d1"), 200)["deployment"]["last_scan_day"])

    def test_repeat_success_changes_nothing(self):
        """S-1.77 S-1.79"""
        release("libz", "1.0.0", 0)
        release("libz", "1.2.0", 0)
        calls = [("/advisories", {"advisory_id": "A1", "package": "libz", "ranges": [{"introduced": None, "fixed": "1.2.0"}],
                                  "severity": 60, "likelihood": 5, "day": 1}, FEED),
                 ("/deployments/d1/scans", {"day": 2, "packages": [{"package": "libz", "version": "1.0.0"}]}, SCANNER),
                 ("/advisories/A1/exploited", {"day": 3}, FEED),
                 ("/deployments/d1/changes", {"day": 4, "criticality": 4}, OPS),
                 ("/plans", {"day": 5, "slots": 3}, OPS),
                 ("/tokens", {"team_id": "t2", "token": "t2-n", "day": 6}, OPS),
                 ("/releases", {"package": "libz", "version": "1.3.0", "day": 7}, FEED)]
        done = []
        for path, body, tok in calls:
            k = key()
            first = post(path, body, tok, idem=k)
            self.assertIn(first.status, (200, 201), first)
            done.append((path, body, tok, k, first))
        release("libz", "1.4.0", 9)
        before = (ok(get("/deployments/d1"), 200), exposures(), ok(get("/summary"), 200))
        for path, body, tok, k, first in done:
            again = post(path, body, tok, idem=k)
            self.assertEqual((again.status, again.json), (first.status, first.json), path)
        self.assertEqual((ok(get("/deployments/d1"), 200), exposures(), ok(get("/summary"), 200)), before)
        # no second release, advisory or plan
        err(post("/releases", {"package": "libz", "version": "1.3.0", "day": 9}, FEED), 409, "already_released")
        err(post("/plans", {"day": 5, "slots": 3}, OPS), 409, "stale_time")
        ok(get("/deployments/d2", "t2-n"), 200)

    def test_repeat_refusal_is_kept(self):
        """S-1.77"""
        k = key()
        body = {"day": 1, "packages": [{"package": "libz", "version": "1.0.0"}]}
        first = post("/deployments/d1/scans", body, SCANNER, idem=k)
        err(first, 409, "unknown_release")
        release("libz", "1.0.0", 2)
        again = post("/deployments/d1/scans", body, SCANNER, idem=k)
        self.assertEqual((again.status, again.json), (first.status, first.json))
        self.assertIsNone(ok(get("/deployments/d1"), 200)["deployment"]["last_scan_day"])
        k2 = key()
        rb = {"package": "libz", "version": "1.0.0", "day": 2}
        first = post("/releases", rb, FEED, idem=k2)
        err(first, 409, "already_released")
        again = post("/releases", rb, FEED, idem=k2)
        self.assertEqual((again.status, again.json), (first.status, first.json))
        k3 = key()
        sb = {"package": "libz", "version": "5.0.0", "day": 1}
        first = post("/releases", sb, FEED, idem=k3)
        err(first, 409, "stale_time")
        again = post("/releases", sb, FEED, idem=k3)
        self.assertEqual((again.status, again.json), (first.status, first.json))
        ok(post("/plans", {"day": 3, "slots": 1}, OPS), 201)
        k4 = key()
        first = post("/plans", {"day": 3, "slots": 2}, OPS, idem=k4)
        err(first, 409, "already_planned")
        again = post("/plans", {"day": 3, "slots": 2}, OPS, idem=k4)
        self.assertEqual((again.status, again.json), (first.status, first.json))

    def test_key_reuse(self):
        """S-1.78 S-1.76"""
        k = key()
        ok(post("/releases", {"package": "libz", "version": "1.0.0", "day": 0}, FEED, idem=k), 201)
        err(post("/releases", {"package": "libz", "version": "1.0.1", "day": 0}, FEED, idem=k), 409, "idempotency_key_reuse")
        err(post("/advisories", {"advisory_id": "A", "package": "libz", "ranges": [{"introduced": None, "fixed": None}],
                                 "severity": 1, "likelihood": 1, "day": 0}, FEED, idem=k), 409, "idempotency_key_reuse")
        err(post("/releases", {"package": "libz", "version": "1.0.0", "day": 1}, FEED, idem=k), 409, "idempotency_key_reuse")
        # keys are per caller: the scanner and ops may use the same key text
        ok(post("/deployments/d1/scans", {"day": 0, "packages": [{"package": "libz", "version": "1.0.0"}]}, SCANNER, idem=k), 200)
        ok(post("/plans", {"day": 0, "slots": 1}, OPS, idem=k), 201)
        # one caller's key on two paths with the same body text
        k2 = key()
        ok(post("/deployments/d1/changes", {"day": 0, "criticality": 2}, OPS, idem=k2), 200)
        err(post("/deployments/d2/changes", {"day": 0, "criticality": 2}, OPS, idem=k2), 409, "idempotency_key_reuse")
        self.assertEqual(ok(get("/deployments/d2"), 200)["deployment"]["criticality"], 2)
        ok(post("/deployments/d2/changes", {"day": 0, "criticality": 5}, OPS), 200)
        self.assertEqual(ok(get("/deployments/d2"), 200)["deployment"]["criticality"], 5)

    def test_concurrent_repeats_and_races(self):
        """S-1.84 S-1.77 S-1.46 S-1.68"""
        results = []
        k = key()
        body = {"package": "libz", "version": "1.0.0", "day": 1}

        def same_key():
            results.append(post("/releases", body, FEED, idem=k))
        ts = [threading.Thread(target=same_key) for _ in range(25)]
        [t.start() for t in ts]; [t.join() for t in ts]
        self.assertEqual({(a.status, json.dumps(a.json, sort_keys=True)) for a in results},
                         {(201, json.dumps(results[0].json, sort_keys=True))})
        results.clear()

        def other_keys():
            results.append(post("/releases", {"package": "libz", "version": "2.0.0", "day": 1}, FEED))
        ts = [threading.Thread(target=other_keys) for _ in range(25)]
        [t.start() for t in ts]; [t.join() for t in ts]
        self.assertEqual(sorted(a.status for a in results), [201] + [409] * 24)
        results.clear()

        def plans():
            results.append(post("/plans", {"day": 2, "slots": 1}, OPS))
        ts = [threading.Thread(target=plans) for _ in range(25)]
        [t.start() for t in ts]; [t.join() for t in ts]
        self.assertEqual(sorted(a.status for a in results), [201] + [409] * 24)
        self.assertTrue(all(a.code == "already_planned" for a in results if a.status == 409))


class TestTransfer(Base):
    def test_export_import_roundtrip(self):
        """S-1.81 S-1.82"""
        release("libz", "1.0.0", 0)
        release("libz", "1.2.0", 0)
        scan("d1", {"libz": "1.0.0"}, 1)
        advisory("A1", "libz", [(None, "1.2.0")], 80, 2)
        ok(post("/advisories/A1/exploited", {"day": 3}, FEED), 200)
        ok(post("/deployments/d1/changes", {"day": 4, "criticality": 5}, OPS), 200)
        ok(post("/tokens", {"team_id": "t1", "token": "t1-x", "day": 5}, OPS), 200)
        k = key()
        pb = {"day": 6, "slots": 2}
        first = post("/plans", pb, OPS, idem=k)
        ok(first, 201)
        reads = (ok(get("/deployments/d1"), 200), exposures(), ok(get("/summary"), 200), ok(get("/advisories/A1"), 200))
        doc = request("GET", "/_test/export")
        self.assertEqual(doc.status, 200, doc)
        self.assertIsNotNone(doc.json)
        reset()
        self.assertEqual(request("POST", "/_test/import", raw=doc.raw).status, 204)
        self.assertEqual((ok(get("/deployments/d1"), 200), exposures(), ok(get("/summary"), 200), ok(get("/advisories/A1"), 200)), reads)
        again = post("/plans", pb, OPS, idem=k)
        self.assertEqual((again.status, again.json), (first.status, first.json))
        err(post("/releases", {"package": "libz", "version": "1.0.0", "day": 6}, FEED), 409, "already_released")
        err(post("/releases", {"package": "libz", "version": "3.0.0", "day": 5}, FEED), 409, "stale_time")
        err(get("/deployments/d1", "tok-t1"), 401, "unauthenticated")
        ok(get("/deployments/d1", "t1-x"), 200)
        err(post("/tokens", {"team_id": "t2", "token": "tok-t1", "day": 6}, OPS), 409, "token_taken")
        err(post("/plans", {"day": 6, "slots": 2}, OPS), 409, "already_planned")

    def test_import_foreign_document(self):
        """S-1.83"""
        release("libz", "1.0.0", 3)
        doc = request("GET", "/_test/export")
        for raw in (b"{", b"[]", b"{}", b'"x"', b"null", b'{"teams": []}'):
            err(request("POST", "/_test/import", raw=raw), 422, "validation_failed")
        d = json.loads(doc.raw)
        if isinstance(d, dict):
            d["not_produced_by_the_service"] = 1
            err(request("POST", "/_test/import", raw=json.dumps(d).encode()), 422, "validation_failed")
        err(post("/releases", {"package": "libz", "version": "1.0.0", "day": 3}, FEED), 409, "already_released")
        self.assertEqual(ok(get("/summary"), 200)["day"], 3)


if __name__ == "__main__":
    unittest.main()
