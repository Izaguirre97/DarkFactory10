"""Cross tests of stage 2: each new element of stage 2 run through a stage-1 rule the other tests do
not run on it (verification/stage-2/cross.md names the meetings; each docstring names its ids).

A restart cannot be made from inside a test: test_restart_* kill and start the container through
dfserve when KILL_CONTAINER names it (the judging run), and otherwise transfer the state through
export and import, the nearest interruption a test can make alone."""
from __future__ import annotations

import json
import os
import subprocess
import threading
import time
import unittest
import urllib.parse

import kit
from kit import FEED, OPS, SCANNER, exposures, get, key, ok, post, request, reset, world
from kit2 import advisory2, plan, release2, scan2

ALL = [0, 1, 2, 3, 4, 5, 6]
HERE = os.path.dirname(os.path.abspath(__file__))


def want(a, status, code=None):
    assert a.status == status and (code is None or a.code == code), f"expected {status} {code}, got {a}"
    return a.json


class TestCross(unittest.TestCase):
    def setUp(self):
        reset()

    def test_eco_stale(self):
        """S-1.17 S-2.2: a write naming an ecosystem obeys stale_time; the refusal leaves no release"""
        release2("heron", "libz", "1.0", 5)
        want(post("/releases", {"ecosystem": "crane", "package": "libz", "version": "1.0", "day": 4}, FEED), 409, "stale_time")
        want(post("/deployments/d1/scans", {"day": 5, "packages": [{"ecosystem": "crane", "package": "libz", "version": "1.0"}]},
                  SCANNER), 409, "unknown_release")
        want(post("/advisories", {"advisory_id": "A", "ecosystem": "wren", "package": "x", "ranges": [{"introduced": None, "fixed": None}],
                                  "severity": 1, "likelihood": 1, "day": 4}, FEED), 409, "stale_time")
        want(get("/advisories/A"), 404, "not_found")

    def test_reset_forgets_yanks_freezes(self):
        """S-1.34 S-1.35 S-2.25 S-2.28: a reset forgets yanks, freezes and their keys"""
        release2("heron", "libz", "1.0", 0)
        release2("heron", "libz", "2.0", 0)
        k = key()
        want(post("/yanks", {"ecosystem": "heron", "package": "libz", "version": "2.0", "day": 1}, FEED, idem=k), 200)
        want(post("/freezes", {"deployment_id": "d1", "from": 1, "until": 9, "day": 1}, OPS), 201)
        reset()
        release2("heron", "libz", "1.0", 0)
        release2("heron", "libz", "2.0", 0)
        scan2("d1", [("heron", "libz", "1.0")], 0)
        advisory2("A", "heron", "libz", [(None, "2.0")], 50, 0)
        ups = plan(1, 1)["upgrades"]
        assert ups == [{"deployment_id": "d1", "ecosystem": "heron", "package": "libz", "version": "2.0"}], ups
        want(post("/yanks", {"ecosystem": "heron", "package": "libz", "version": "2.0", "day": 1}, FEED, idem=k), 200)

    def test_eco_access(self):
        """S-1.36 S-1.37 S-1.38 S-2.4: callers on ecosystem records"""
        release2("wren", "libz", "1.0.0", 0)
        scan2("d1", [("wren", "libz", "1.0.0")], 0)
        advisory2("A", "wren", "libz", [(None, None)], 50, 0)
        d = want(get("/deployments/d1", "tok-t1"), 200)["deployment"]
        assert d["packages"] == [{"ecosystem": "wren", "package": "libz", "version": "1.0.0"}], d
        want(get("/deployments/d1", "tok-t2"), 404, "not_found")
        for tok in (SCANNER, OPS, "tok-t1"):
            want(post("/releases", {"ecosystem": "wren", "package": "libz", "version": "1.0.1", "day": 0}, tok), 403, "forbidden")
        want(post("/releases", {"ecosystem": "nope", "package": "libz", "version": "1.0.1", "day": 0}, SCANNER), 403, "forbidden")
        want(request("POST", "/releases", body={"ecosystem": "nope"}), 401, "unauthenticated")
        assert [e["advisory_id"] for e in exposures(token="tok-t1", ecosystem="wren")] == ["A"]
        assert exposures(token="tok-t2", ecosystem="wren") == []
        want(get("/exposures?ecosystem=wren&deployment_id=d1", "tok-t2"), 404, "not_found")

    def test_yank_no_exposure_change(self):
        """S-1.1 S-1.58 S-2.27: a yank changes no exposure, deployment or summary"""
        release2("crane", "libz", "1.0", 0)
        release2("crane", "libz", "2.0", 0)
        scan2("d1", [("crane", "libz", "1.0")], 0)
        advisory2("A", "crane", "libz", [(None, "2.0")], 75, 0)
        before = (exposures(), want(get("/deployments/d1"), 200), want(get("/summary"), 200))
        want(post("/yanks", {"ecosystem": "crane", "package": "libz", "version": "1.0", "day": 0}, FEED), 200)
        after = (exposures(), want(get("/deployments/d1"), 200), want(get("/summary"), 200))
        assert before == after, (before, after)
        d = scan2("d2", [("crane", "libz", "1.0")], 0)["deployment"]
        assert d["packages"][0]["version"] == "1.0"
        assert sorted(e["deployment_id"] for e in exposures()) == ["d1", "d2"]

    def test_freeze_no_exposure_change(self):
        """S-1.1 S-1.6 S-1.53 S-2.30: a freeze changes no exposure, record, fix_by or summary; scans go on"""
        release2("heron", "libz", "1.0", 0)
        release2("heron", "libz", "2.0", 0)
        scan2("d1", [("heron", "libz", "1.0")], 0)
        advisory2("A", "heron", "libz", [(None, "2.0")], 95, 0)
        before = (exposures(), want(get("/deployments/d1"), 200), want(get("/summary"), 200))
        want(post("/freezes", {"deployment_id": "d1", "from": 0, "until": 20, "day": 0}, OPS), 201)
        after = (exposures(), want(get("/deployments/d1"), 200), want(get("/summary"), 200))
        assert before == after, (before, after)
        d = scan2("d1", [("heron", "libz", "2.0")], 3)["deployment"]
        assert d["packages"][0]["version"] == "2.0" and exposures() == []

    def test_change_during_freeze(self):
        """S-1.54 S-1.55 S-2.30: new windows do not lift a freeze; after it ends the new windows apply"""
        reset(world(teams=["t1"], deployments=[("d1", "t1", 3, [1])]))
        release2("wren", "libz", "1.0.0", 0)
        release2("wren", "libz", "1.1.0", 0)
        scan2("d1", [("wren", "libz", "1.0.0")], 0)
        advisory2("A", "wren", "libz", [(None, "1.1.0")], 50, 0)
        want(post("/freezes", {"deployment_id": "d1", "from": 2, "until": 3, "day": 1}, OPS), 201)
        want(post("/deployments/d1/changes", {"day": 2, "windows": ALL}, OPS), 200)
        assert plan(2, 3)["upgrades"] == []
        assert plan(3, 3)["upgrades"] == []
        assert [u["deployment_id"] for u in plan(4, 3)["upgrades"]] == ["d1"]

    def test_yank_freeze_summary(self):
        """S-1.73 S-2.25 S-2.28: yanks and freezes raise the highest accepted day as other writes"""
        release2("heron", "libz", "1.0", 0)
        want(post("/yanks", {"ecosystem": "heron", "package": "libz", "version": "1.0", "day": 4}, FEED), 200)
        assert want(get("/summary"), 200)["day"] == 4
        want(post("/freezes", {"deployment_id": "d1", "from": 7, "until": 8, "day": 6}, "tok-t1"), 201)
        assert want(get("/summary"), 200)["day"] == 6
        want(post("/freezes", {"deployment_id": "d1", "from": 9, "until": 8, "day": 9}, OPS), 422, "validation_failed")
        want(post("/yanks", {"ecosystem": "heron", "package": "libz", "version": "1.0", "day": 9}, FEED), 409, "already_yanked")
        assert want(get("/summary"), 200)["day"] == 6

    def test_eco_body_repeat(self):
        """S-1.77 S-1.78 S-2.2: a body that differs only in its ecosystem is another body"""
        k = key()
        a = want(post("/releases", {"package": "libz", "version": "1.0.0", "day": 0}, FEED, idem=k), 201)
        want(post("/releases", {"ecosystem": "wren", "package": "libz", "version": "1.0.0", "day": 0}, FEED, idem=k), 409,
             "idempotency_key_reuse")
        again = post("/releases", {"package": "libz", "version": "1.0.0", "day": 0}, FEED, idem=k)
        assert (again.status, again.json) == (201, a), again
        want(post("/releases", {"ecosystem": "wren", "package": "libz", "version": "1.0.0", "day": 0}, FEED), 201)

    def test_version_text_repeat(self):
        """S-1.77 S-1.78 S-2.9 S-2.11: the same version written differently is another body; the stored answer keeps the text"""
        k = key()
        a = want(post("/releases", {"ecosystem": "heron", "package": "libz", "version": "2.0", "day": 0}, FEED, idem=k), 201)
        want(post("/releases", {"ecosystem": "heron", "package": "libz", "version": "2.0.0", "day": 0}, FEED, idem=k), 409,
             "idempotency_key_reuse")
        again = post("/releases", {"ecosystem": "heron", "package": "libz", "version": "2.0", "day": 0}, FEED, idem=k)
        assert (again.status, again.json) == (201, a) and a["release"]["version"] == "2.0", again

    def test_concurrent_yanks(self):
        """S-1.84 S-2.26: 50 concurrent yanks of one release: one 200, the rest already_yanked"""
        release2("crane", "libz", "1.0", 0)
        out = []
        lock = threading.Lock()
        gate = threading.Barrier(50)

        def one(i):
            get("/health", None)
            gate.wait()
            a = post("/yanks", {"ecosystem": "crane", "package": "libz", "version": "1.0" if i % 2 else "1.00", "day": 0}, FEED)
            with lock:
                out.append((a.status, a.code))
        ts = [threading.Thread(target=one, args=(i,)) for i in range(50)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        oks = [s for s, _ in out if s == 200]
        rest = [c for s, c in out if s != 200]
        assert len(oks) == 1 and rest == ["already_yanked"] * 49, out

    def test_concurrent_freeze_key(self):
        """S-1.84 S-2.43: 50 concurrent repeats of one keyed freeze: one freeze, 50 identical answers"""
        k = key()
        body = {"deployment_id": "d1", "from": 1, "until": 1, "day": 0}
        out = []
        lock = threading.Lock()
        gate = threading.Barrier(50)

        def one(i):
            get("/health", None)
            gate.wait()
            a = post("/freezes", body, OPS, idem=k)
            with lock:
                out.append((a.status, a.raw))
        ts = [threading.Thread(target=one, args=(i,)) for i in range(50)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        assert {s for s, _ in out} == {201} and len({r for _, r in out}) == 1, out[:3]

    def test_concurrent_shared_slot_plans(self):
        """S-1.84 S-1.68 S-2.20: concurrent plans for one day: one 201, the rest already_planned, the plan within its slots"""
        reset(world(teams=["t1"], deployments=[(f"d{i}", "t1", 1 + i % 5, ALL) for i in range(10)]))
        release2("heron", "libz", "1.0", 0)
        release2("heron", "libz", "2.0", 0)
        for i in range(10):
            scan2(f"d{i}", [("heron", "libz", "1.0")], 0)
        advisory2("A", "heron", "libz", [(None, "2.0")], 50, 0)
        out = []
        lock = threading.Lock()
        gate = threading.Barrier(20)

        def one(i):
            get("/health", None)
            gate.wait()
            a = post("/plans", {"day": 1, "slots": 2}, OPS)
            with lock:
                out.append(a)
        ts = [threading.Thread(target=one, args=(i,)) for i in range(20)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        made = [a for a in out if a.status == 201]
        assert len(made) == 1 and all(a.code == "already_planned" for a in out if a.status != 201), out[:3]
        assert len(made[0].json["plan"]["upgrades"]) == 10, made[0]

    # --- restart and limits on the new elements ------------------------------------------------
    def interrupt(self):
        name = os.environ.get("KILL_CONTAINER")
        if name:
            subprocess.run(["dfserve", "--kill", name], check=True, capture_output=True)
            st = subprocess.run(["dfserve", "--start", name], check=True, capture_output=True, text=True)
            for line in st.stdout.splitlines():
                if line.startswith("STATUS ok url "):
                    u = urllib.parse.urlsplit(line.split()[3])
                    kit.HOST, kit.PORT = u.hostname, u.port or 80
            kit._local.conn = None
            for _ in range(240):
                try:
                    if request("GET", "/health").status == 200:
                        return
                except Exception:  # noqa: BLE001
                    pass
                time.sleep(0.25)
            raise AssertionError("no health after restart")
        doc = request("GET", "/_test/export")
        self.assertEqual(doc.status, 200)
        reset()
        self.assertEqual(request("POST", "/_test/import", raw=doc.raw).status, 204)

    def reads(self):
        out = [want(get(f"/deployments/{d}"), 200) for d in ("d1", "d2")]
        out.append(exposures())
        out += [exposures(ecosystem=e) for e in ("plain", "wren", "heron", "crane")]
        out.append(want(get("/summary"), 200))
        out += [want(get(f"/advisories/{a}"), 200) for a in ("H", "C", "W")]
        return out

    def test_restart_new_elements(self):
        """S-1.13 S-1.14 S-2.44 S-2.43 S-2.11: ecosystems, other writings, yanks, freezes and their keys survive"""
        sent = []

        def send(path, body, tok):
            k = key()
            a = post(path, body, tok, idem=k)
            sent.append((path, body, tok, k, a.status, a.json))
            return a

        for eco, vers in (("heron", ("1.0", "2.0", "2.1")), ("crane", ("1.0~rc1", "1.0", "1:0.1")), ("wren", ("1.0.0-a", "1.0.0", "1.1.0"))):
            for ver in vers:
                send("/releases", {"ecosystem": eco, "package": "libz", "version": ver, "day": 0}, FEED)
        send("/deployments/d1/scans", {"day": 0, "packages": [{"ecosystem": "heron", "package": "libz", "version": "1.0.0"},
                                                               {"ecosystem": "crane", "package": "libz", "version": "1.00~rc1"}]}, SCANNER)
        send("/deployments/d2/scans", {"day": 0, "packages": [{"ecosystem": "wren", "package": "libz", "version": "1.0.0-a+b"}]}, SCANNER)
        send("/advisories", {"advisory_id": "H", "ecosystem": "heron", "package": "libz", "ranges": [{"introduced": None, "fixed": "2.0"}],
                             "severity": 95, "likelihood": 5, "day": 0}, FEED)
        send("/advisories", {"advisory_id": "C", "ecosystem": "crane", "package": "libz", "ranges": [{"introduced": None, "fixed": "1.0"}],
                             "severity": 50, "likelihood": 5, "day": 0}, FEED)
        send("/advisories", {"advisory_id": "W", "ecosystem": "wren", "package": "libz", "ranges": [{"introduced": None, "fixed": "1.0.0"}],
                             "severity": 20, "likelihood": 5, "day": 0}, FEED)
        send("/yanks", {"ecosystem": "heron", "package": "libz", "version": "2.0.0", "day": 1}, FEED)
        send("/yanks", {"ecosystem": "crane", "package": "libz", "version": "1.0-0", "day": 1}, FEED)
        send("/freezes", {"deployment_id": "d2", "from": 2, "until": 3, "day": 1}, OPS)
        send("/freezes", {"deployment_id": "d1", "from": 5, "until": 5, "day": 1}, "tok-t1")
        send("/plans", {"day": 1, "slots": 2}, OPS)
        before = self.reads()
        self.interrupt()
        self.assertEqual(self.reads(), before)
        for path, body, tok, k, st, js in sent:
            a = post(path, body, tok, idem=k)
            self.assertEqual((a.status, a.json), (st, js), path)
        want(post("/yanks", {"ecosystem": "heron", "package": "libz", "version": "2.0", "day": 2}, FEED), 409, "already_yanked")
        ups = plan(2, 3)["upgrades"]
        self.assertEqual(sorted((u["deployment_id"], u["ecosystem"], u["version"]) for u in ups),
                         [("d1", "crane", "1:0.1"), ("d1", "heron", "2.1")])
        self.assertEqual([u["deployment_id"] for u in plan(4, 3)["upgrades"]].count("d2"), 1)
        self.assertNotIn("d1", [u["deployment_id"] for u in plan(5, 3)["upgrades"]])

    def test_restart_after_stage1_import(self):
        """S-1.13 S-2.32 S-2.33: the stage-1 answers are still repeated exactly after an interruption"""
        with open(os.path.join(HERE, "stage1_export.json")) as f:
            fx = json.load(f)
        self.assertEqual(request("POST", "/_test/import", raw=fx["export_raw"].encode()).status, 204)
        self.interrupt()
        for s in fx["answers"]:
            a = request(s["method"], s["path"], raw=s["body_raw"].encode(), token=s["token"], idem=s["key"])
            self.assertEqual((a.status, a.json), (s["status"], s["answer"]), s["path"])
        self.assertEqual(want(get("/summary"), 200), fx["reads_stage1"]["/summary"][1])
        self.assertEqual({e["ecosystem"] for e in exposures()}, {"plain"})

    def test_limits_import_and_dashboard(self):
        """S-1.11 S-2.32 S-2.35 S-2.6: a stage-1 import within 10 s; the page and the filter within 1 s with 50 in flight"""
        with open(os.path.join(HERE, "stage1_export.json")) as f:
            fx = json.load(f)
        a = request("POST", "/_test/import", raw=fx["export_raw"].encode())
        self.assertEqual(a.status, 204)
        self.assertLess(a.seconds, 10)
        out = []
        lock = threading.Lock()
        gate = threading.Barrier(50)

        def one(i):
            get("/health", None)
            gate.wait()
            r = request("GET", "/dashboard") if i % 2 else get("/exposures?ecosystem=" + ("plain", "wren", "heron", "crane")[i % 4])
            with lock:
                out.append((r.status, r.seconds))
        ts = [threading.Thread(target=one, args=(i,)) for i in range(50)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual({s for s, _ in out}, {200})
        self.assertLess(max(t for _, t in out), 1.0)


if __name__ == "__main__":
    unittest.main()
