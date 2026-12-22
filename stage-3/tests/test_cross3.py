"""Cross tests of stage 3: each element new in stage 3 (requires, via, requirement sets in plans,
as_of, as_of of a deployment, the stage-2 import) run through a rule of stages 1 and 2 that the
other tests do not run on it (verification/stage-3/cross.md names the meetings; each docstring
names its ids). test_restart_* kill and start the container when KILL_CONTAINER names it (the
judging run), and otherwise transfer the state through export and import."""
from __future__ import annotations

import gzip
import json
import os
import subprocess
import threading
import time
import unittest
import urllib.parse

import kit
from kit import FEED, OPS, SCANNER, exposures, get, key, ok, post, request, reset, world
from kit2 import entries, plan
from kit3 import exposures_at, read, release3, req

ALL = [0, 1, 2, 3, 4, 5, 6]
HERE = os.path.dirname(os.path.abspath(__file__))


def want(a, status, code=None):
    assert a.status == status and (code is None or a.code == code), f"expected {status} {code}, got {a}"
    return a.json


def rel(eco, pkg, ver, day, requires=None, token=FEED):
    b = {"package": pkg, "version": ver, "day": day}
    if eco:
        b["ecosystem"] = eco
    if requires is not None:
        b["requires"] = requires
    return post("/releases", b, token)


def scan(dep, items, day):
    return want(post(f"/deployments/{dep}/scans", {"day": day, "packages": entries(items)}, SCANNER), 200)


def adv(aid, eco, pkg, ranges, sev, day):
    b = {"advisory_id": aid, "package": pkg, "ranges": [{"introduced": i, "fixed": f} for i, f in ranges],
         "severity": sev, "likelihood": 10, "day": day}
    if eco:
        b["ecosystem"] = eco
    return want(post("/advisories", b, FEED), 201)


def example(eco=None, dep="d1", day=0, scan_day=1):
    for v in ("1.0.0", "1.1.0", "2.0.0"):
        want(rel(eco, "libz", v, day), 201)
    want(rel(eco, "api", "1.0.0", day, [req("libz", None, "1.1.0")]), 201)
    want(rel(eco, "worker", "1.0.0", day, [req("libz", None, "1.1.0")]), 201)
    want(rel(eco, "api", "2.0.0", day, [req("libz", "1.1.0", None)]), 201)
    want(rel(eco, "worker", "2.0.0", day, [req("libz", "1.1.0", "2.0.0")]), 201)
    adv("A1", eco, "libz", [(None, "1.1.0")], 50, day)
    scan(dep, [(eco, "api", "1.0.0"), (eco, "libz", "1.0.0"), (eco, "worker", "1.0.0")], scan_day)


def changed(raw):
    """the document with one character changed in the middle of its longest text value"""
    doc = json.loads(raw)
    best = [None, ""]

    def walk(x, path):
        if isinstance(x, dict):
            for k, v in x.items():
                walk(v, path + [k])
        elif isinstance(x, list):
            for i, v in enumerate(x):
                walk(v, path + [i])
        elif isinstance(x, str) and len(x) > len(best[1]):
            best[0], best[1] = path, x
    walk(doc, [])
    path, s = best
    i = len(s) // 2
    s2 = s[:i] + ("A" if s[i] != "A" else "B") + s[i + 1:]
    tgt = doc
    for k in path[:-1]:
        tgt = tgt[k]
    tgt[path[-1]] = s2
    return json.dumps(doc).encode()


def trio(p):
    return sorted((u["deployment_id"], u["package"], u["version"]) for u in p["upgrades"])


class TestCross3(unittest.TestCase):
    def setUp(self):
        reset()

    # --- scope, days, deployments and scans --------------------------------------------------------
    def test_scope_runs_only_by_scans(self):
        """S-1.1 S-3.6 S-3.11 S-3.21: releases with requires, plans and changes never change what runs, via or the past"""
        example()
        before = (exposures(), want(get("/deployments/d1"), 200), [exposures_at(d) for d in range(2)])
        p = plan(2, 3)
        self.assertEqual(trio(p), [("d1", "api", "2.0.0"), ("d1", "libz", "1.1.0"), ("d1", "worker", "2.0.0")])
        want(rel(None, "libz", "3.0.0", 3, [req("api")]), 201)
        want(post("/deployments/d1/changes", {"day": 3, "windows": [1]}, OPS), 200)
        after = (exposures(), want(get("/deployments/d1"), 200), [exposures_at(d) for d in range(2)])
        self.assertEqual(after[0], before[0])
        self.assertEqual(after[1]["deployment"]["packages"], before[1]["deployment"]["packages"])
        self.assertEqual(after[2], before[2])

    def test_days_new_elements(self):
        """S-1.15 S-1.17 S-3.1 S-3.20: a release with requires obeys day and stale_time and leaves nothing when refused"""
        want(rel(None, "libz", "1.0.0", 5), 201)
        want(rel(None, "app", "1.0.0", 4, [req("libz")]), 409, "stale_time")
        want(post("/releases", {"package": "app", "version": "1.0.0", "requires": [req("libz")]}, FEED), 422, "validation_failed")
        want(post("/releases", {"package": "app", "version": "1.0.0", "day": -1, "requires": []}, FEED), 422, "validation_failed")
        self.assertEqual(want(rel(None, "app", "1.0.0", 5, [req("libz")]), 201)["release"]["requires"], [req("libz")])
        want(read("/summary", as_of=6), 422, "validation_failed")
        self.assertEqual(want(read("/summary", as_of=5), 200)["day"], 5)

    def test_scan_with_failing_requirements(self):
        """S-1.21 S-3.6 S-3.10: a scan whose requirements do not hold is accepted; its record and via follow it"""
        want(rel(None, "libz", "1.0.0", 0), 201)
        want(rel(None, "api", "1.0.0", 0, [req("libz", "2.0.0", None), req("ghost")]), 201)
        adv("A1", None, "libz", [(None, None)], 50, 0)
        d = scan("d1", [(None, "api", "1.0.0"), (None, "libz", "1.0.0")], 1)["deployment"]
        self.assertEqual([p["package"] for p in d["packages"]], ["api", "libz"])
        self.assertEqual([e["via"] for e in exposures()], [["api"]])
        want(post("/deployments/d1/scans", {"day": 1, "packages": [{"package": "api", "version": "9.9.9"}]}, SCANNER), 409, "unknown_release")
        self.assertEqual([e["via"] for e in exposures()], [["api"]])

    # --- access ----------------------------------------------------------------------------------
    def test_access_new_elements(self):
        """S-1.24 S-1.25 S-1.26 S-3.1 S-3.11 S-3.27: requires only by the feed; via and the past only to the caller's own"""
        for tok in (SCANNER, OPS, "tok-t1"):
            want(rel(None, "libz", "1.0.0", 0, [req("x")], token=tok), 403, "forbidden")
        want(rel(None, "libz", "1.0.0", 0, [req("x")], token="nobody"), 401, "unauthenticated")
        want(rel(None, "libz", "1.0.0", 0, [req("x")]), 201)    # nothing was recorded by the refusals
        want(rel(None, "app", "1.0.0", 0, [req("libz")]), 201)
        adv("A1", None, "libz", [(None, None)], 50, 0)
        scan("d1", [(None, "app", "1.0.0"), (None, "libz", "1.0.0")], 1)
        scan("d2", [(None, "libz", "1.0.0")], 1)
        self.assertEqual([(e["deployment_id"], e["via"]) for e in exposures(token="tok-t1")], [("d1", ["app"])])
        self.assertEqual([(e["deployment_id"], e["via"]) for e in exposures_at(1, token="tok-t2")], [("d2", ["libz"])])
        for tok in (FEED, SCANNER):
            for path in ("/exposures", "/summary"):
                want(read(path, tok, as_of=1), 403, "forbidden")
        want(read("/summary", "tok-t1", as_of=1), 403, "forbidden")
        want(read("/exposures", "nobody", as_of=1), 401, "unauthenticated")
        for tok in (FEED, "tok-t1"):
            want(post("/plans", {"day": 2, "slots": 3}, tok), 403, "forbidden")
        self.assertEqual(want(post("/plans", {"day": 2, "slots": 3}, OPS), 201)["plan"]["day"], 2)

    # --- versions in requirements -------------------------------------------------------------------
    def test_versions_in_requirements(self):
        """S-2.9 S-2.16 S-2.18 S-3.3 S-3.6 S-3.25: a requirement holds in the ecosystem's order, not by text"""
        for v in ("1.0", "2.0", "2.0.1"):
            want(rel("heron", "libz", v, 0), 201)
        want(rel("heron", "app", "1.0", 0, [req("libz", None, "2.0.0")]), 201)   # below 2.0 (padding)
        want(rel("heron", "app", "2.0", 0, [req("libz", "2.0.0", None)]), 201)
        adv("H", "heron", "libz", [(None, "2.0")], 50, 0)
        scan("d1", [("heron", "app", "1.0.0"), ("heron", "libz", "1.0.0")], 1)
        p = plan(2, 2)
        got = sorted((u["package"], u["version"]) for u in p["upgrades"])
        self.assertIn(got, ([("app", "2.0"), ("libz", "2.0")], [("app", "2.0"), ("libz", "2.0.1")]))
        dv = want(read("/deployments/d1", as_of=1), 200)["deployment"]
        self.assertEqual(dv["packages"], [{"ecosystem": "heron", "package": "app", "version": "1.0.0"},
                                          {"ecosystem": "heron", "package": "libz", "version": "1.0.0"}])
        for v in ("1:1.0-1", "1:1.0-2"):
            want(rel("crane", "z", v, 2), 201)
        want(rel("crane", "c", "1.0", 2, [req("z", "1:1.0-01", "1:1.0-2")]), 201)
        adv("C", "crane", "z", [(None, "1:1.0-2")], 50, 2)
        scan("d2", [("crane", "c", "1.0"), ("crane", "z", "1:1.0-1")], 3)
        self.assertEqual([u for u in plan(3, 5)["upgrades"] if u["deployment_id"] == "d2"], [])   # z 1:1.0-2 breaks c 1.0

    # --- repeats, concurrency --------------------------------------------------------------------
    def test_repeats_plans_with_requirements(self):
        """S-1.76 S-1.78 S-3.14: a plan with a requirement set is repeated as first answered"""
        example()
        k = key()
        first = post("/plans", {"day": 2, "slots": 3}, OPS, idem=k)
        want(first, 201)
        want(rel(None, "libz", "1.2.0", 2), 201)
        again = post("/plans", {"day": 2, "slots": 3}, OPS, idem=k)
        self.assertEqual((again.status, again.raw), (first.status, first.raw))
        want(post("/plans", {"day": 2, "slots": 2}, OPS, idem=k), 409, "idempotency_key_reuse")

    def test_concurrent_new_elements(self):
        """S-1.85 S-3.1 S-3.20: concurrent releases with requires and reads of the past keep the rules"""
        want(rel(None, "libz", "1.0.0", 0), 201)
        adv("A1", None, "libz", [(None, None)], 50, 0)
        scan("d1", [(None, "libz", "1.0.0")], 1)
        past = exposures_at(1)
        out, lock = [], threading.Lock()
        gate = threading.Barrier(40)

        def one(i):
            get("/health", None)
            gate.wait()
            if i % 2:
                r = rel(None, "app", "1.0.0", 2, [req("libz", f"0.{i}.0", None)])
            else:
                r = read("/exposures", as_of=1)
            with lock:
                out.append((i, r))
        ts = [threading.Thread(target=one, args=(i,)) for i in range(40)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        made = [r for i, r in out if i % 2 and r.status == 201]
        self.assertEqual(len(made), 1, [r for _, r in out][:4])
        self.assertTrue(all(r.code == "already_released" for i, r in out if i % 2 and r.status != 201))
        self.assertTrue(all(r.status == 200 and r.json["exposures"] == past for i, r in out if not i % 2))

    # --- yanks and freezes ------------------------------------------------------------------------
    def test_yank_freeze_keep_requires_and_past(self):
        """S-2.25 S-2.26 S-2.28 S-3.6 S-3.11 S-3.21: a yanked release's requires still count; yanks and freezes leave the past"""
        example()
        hist = [(exposures_at(d), want(read("/summary", as_of=d), 200), want(read("/deployments/d1", as_of=d), 200)) for d in range(2)]
        want(post("/yanks", {"package": "api", "version": "1.0.0", "day": 2}, FEED), 200)
        want(post("/freezes", {"deployment_id": "d1", "from": 2, "until": 3, "day": 2}, OPS), 201)
        self.assertEqual([e["via"] for e in exposures()], [["api", "worker"]])
        self.assertEqual(plan(2, 3)["upgrades"], [])
        self.assertEqual([(exposures_at(d), want(read("/summary", as_of=d), 200), want(read("/deployments/d1", as_of=d), 200))
                          for d in range(2)], hist)
        self.assertEqual(exposures_at(2), exposures())
        self.assertEqual(len(plan(4, 3)["upgrades"]), 3)

    # --- state transfer and restart -----------------------------------------------------------------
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

    def history(self, top):
        out = []
        for d in range(top + 1):
            out.append((exposures_at(d), want(read("/summary", as_of=d), 200),
                        [want(read(f"/deployments/{x}", as_of=d), 200) for x in ("d1", "d2")]))
        return out

    def test_restart_new_elements(self):
        """S-1.13 S-1.14 S-3.40 S-3.35: requires, via, requirement sets and the past survive an interruption"""
        sent = []

        def send(path, body, tok):
            k = key()
            a = post(path, body, tok, idem=k)
            sent.append((path, body, tok, k, a.status, a.raw))
            return a
        for v in ("1.0.0", "1.1.0", "2.0.0"):
            send("/releases", {"ecosystem": "wren", "package": "libz", "version": v, "day": 0}, FEED)
        send("/releases", {"ecosystem": "wren", "package": "api", "version": "1.0.0", "day": 0, "requires": [req("libz", None, "1.1.0")]}, FEED)
        send("/releases", {"ecosystem": "wren", "package": "api", "version": "2.0.0", "day": 0, "requires": [req("libz", "1.1.0", None)]}, FEED)
        send("/releases", {"ecosystem": "wren", "package": "api", "version": "2.0.0", "day": 0, "requires": []}, FEED)   # 409
        send("/advisories", {"advisory_id": "A1", "ecosystem": "wren", "package": "libz", "ranges": [{"introduced": None, "fixed": "1.1.0"}],
                             "severity": 80, "likelihood": 3, "day": 0}, FEED)
        send("/deployments/d1/scans", {"day": 1, "packages": entries([("wren", "api", "1.0.0"), ("wren", "libz", "1.0.0+b")])}, SCANNER)
        send("/deployments/d2/scans", {"day": 2, "packages": entries([("wren", "libz", "1.0.0")])}, SCANNER)
        send("/deployments/d1/changes", {"day": 3, "criticality": 5}, OPS)
        send("/plans", {"day": 3, "slots": 1}, OPS)
        send("/advisories/A1/exploited", {"day": 4}, FEED)
        send("/deployments/d2/scans", {"day": 4, "packages": entries([("wren", "libz", "1.1.0")])}, SCANNER)
        before = (self.history(4), exposures())
        self.interrupt()
        self.assertEqual((self.history(4), exposures()), before)
        for path, body, tok, k, st, raw in sent:
            a = post(path, body, tok, idem=k)
            self.assertEqual((a.status, a.raw), (st, raw), path)
        want(read("/summary", as_of=5), 422, "validation_failed")
        p = plan(5, 2)
        self.assertEqual(sorted((u["deployment_id"], u["package"], u["version"]) for u in p["upgrades"]),
                         [("d1", "api", "2.0.0"), ("d1", "libz", "1.1.0")])

    def test_restart_after_stage2_import(self):
        """S-1.13 S-3.31 S-3.32 S-3.40: the stage-2 answers and the as_of bound survive an interruption"""
        with open(os.path.join(HERE, "stage2_export.json")) as f:
            fx = json.load(f)
        self.assertEqual(request("POST", "/_test/import", raw=fx["export_raw"].encode()).status, 204)
        self.interrupt()
        for s in fx["answers"]:
            a = request(s["method"], s["path"], raw=s["body_raw"].encode(), token=s["token"], idem=s["key"])
            self.assertEqual((a.status, a.json), (s["status"], s["answer"]), s["path"])
        top = fx["highest_day"]
        want(read("/summary", as_of=top - 1), 422, "validation_failed")
        self.assertEqual(want(read("/summary", as_of=top), 200), fx["reads_stage2"]["/summary"][1])
        self.assertEqual({tuple(e["via"]) == (e["package"],) for e in exposures()}, {True})

    def test_transfer_new_elements(self):
        """S-1.81 S-1.82 S-1.83 S-3.35: an own export carries requires and the past; a changed document is refused, state unchanged"""
        example("heron")
        want(post("/deployments/d1/changes", {"day": 2, "criticality": 1}, OPS), 200)
        hist = self.history(2)
        doc = request("GET", "/_test/export")
        self.assertEqual(doc.status, 200)
        reset(world(teams=("t9",), deployments=[("x", "t9", 1, ALL)]))
        self.assertEqual(request("POST", "/_test/import", raw=doc.raw).status, 204)
        self.assertEqual(self.history(2), hist)
        want(rel("heron", "api", "2.0.0", 2, []), 409, "already_released")
        self.assertEqual(len(plan(3, 3)["upgrades"]), 3)
        # a document changed by one byte is refused and changes nothing
        now = (self.history(3), exposures())
        bad = changed(doc.raw)
        want(request("POST", "/_test/import", raw=bad), 422, "validation_failed")
        self.assertEqual((self.history(3), exposures()), now)

    def test_import_refusals(self):
        """S-1.83 S-3.31: a stage-2 document changed in one field is refused and changes nothing"""
        with open(os.path.join(HERE, "stage2_export.json")) as f:
            fx = json.load(f)
        doc = json.loads(fx["export_raw"])
        want(rel(None, "keep", "1.0.0", 0), 201)
        before = (exposures(), want(get("/summary"), 200))
        for change in ({"format": "exposure-state-3"}, {"tag": "0" * 64}, {"reset": {}}, {"z": []}, {"extra": 1}):
            bad = dict(doc, **change)
            want(request("POST", "/_test/import", raw=json.dumps(bad).encode()), 422, "validation_failed")
        self.assertEqual((exposures(), want(get("/summary"), 200)), before)
        want(rel(None, "keep", "1.0.0", 0), 409, "already_released")

    # --- stage-1 and stage-2 documents with stage-3 rules --------------------------------------------
    def test_stage1_import_then_new_elements(self):
        """S-2.32 S-3.33 S-3.14: after a stage-1 import releases require nothing, the past reads at the top, plans keep requirements"""
        with open(os.path.join(HERE, "stage1_export.json")) as f:
            fx = json.load(f)
        self.assertEqual(request("POST", "/_test/import", raw=fx["export_raw"].encode()).status, 204)
        top = want(get("/summary"), 200)["day"]
        self.assertEqual(want(read("/summary", as_of=top), 200), want(get("/summary"), 200))
        self.assertEqual(want(read("/deployments/d1", as_of=top), 200), want(get("/deployments/d1"), 200))
        want(rel(None, "libz", "1.3.0", top, [req("ghost")]), 201)
        p = plan(top + 1, 5)
        self.assertEqual(sorted((u["deployment_id"], u["ecosystem"], u["package"], u["version"]) for u in p["upgrades"]),
                         [("d1", "plain", "libz", "1.2.0"), ("d:2", "plain", "libz", "1.2.0")])

    def test_stage2_import_then_requirements(self):
        """S-3.31 S-3.14 S-2.20 S-2.28: after a stage-2 import a new release's requires are kept in plans with shared slots and freezes"""
        with open(os.path.join(HERE, "stage2_export.json")) as f:
            fx = json.load(f)
        self.assertEqual(request("POST", "/_test/import", raw=fx["export_raw"].encode()).status, 204)
        top = fx["highest_day"]
        want(rel("heron", "libz", "3.0", top + 1, [req("ghost")]), 201)
        want(post("/freezes", {"deployment_id": "d1", "from": top + 3, "until": top + 3, "day": top + 1}, OPS), 201)
        p = plan(top + 2, 5)
        self.assertNotIn(("d1", "heron", "libz", "3.0"), [(u["deployment_id"], u["ecosystem"], u["package"], u["version"]) for u in p["upgrades"]])
        self.assertEqual([u for u in plan(top + 3, 5)["upgrades"] if u["deployment_id"] == "d1"], [])

    # --- limits ----------------------------------------------------------------------------------
    def test_limits_stage2_import_full_volume(self):
        """S-1.11 S-1.12 S-3.31 S-3.39: a full-volume stage-2 document imports within 10 s; reads and the past within 1 s with 50 in flight"""
        with gzip.open(os.path.join(HERE, "stage2_big_export.json.gz")) as f:
            raw = f.read()
        a = request("POST", "/_test/import", raw=raw)
        self.assertEqual(a.status, 204, a)
        self.assertLess(a.seconds, 10)
        top = want(get("/summary"), 200)["day"]
        out, lock = [], threading.Lock()
        gate = threading.Barrier(50)

        def one(i):
            get("/health", None)
            gate.wait()
            r = (read("/exposures", as_of=top, limit=500), read("/summary", as_of=top), get("/exposures?limit=500"),
                 read("/deployments/dep.000", as_of=top), get("/summary"))[i % 5]
            with lock:
                out.append((r.status, r.seconds))
        ts = [threading.Thread(target=one, args=(i,)) for i in range(50)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual({s for s, _ in out}, {200})
        self.assertLess(max(t for _, t in out), 1.0)
        rows = exposures()
        self.assertGreater(len(rows), 1000)
        self.assertEqual({tuple(e["via"]) == (e["package"],) for e in rows}, {True})


if __name__ == "__main__":
    unittest.main()
