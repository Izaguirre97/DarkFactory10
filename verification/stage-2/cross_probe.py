"""Cross pass probes of stage 2: new elements against stage-1 areas the battery does not meet.

usage: python3 cross_probe.py URL      prints one "CHECK NAME ok" or "CHECK NAME FAIL detail" per probe
Derived from verification/statements-1.md and statements-2.md (each probe names its ids)."""
import os
import sys
import threading

os.environ["DF_URL"] = sys.argv[1]
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "stage-2", "tests"))

from kit import FEED, OPS, SCANNER, get, key, ok, post, request, reset, world, exposures  # noqa: E402
from kit2 import advisory2, plan, release2, scan2  # noqa: E402

ALL = [0, 1, 2, 3, 4, 5, 6]
results = []


def check(fn):
    try:
        reset()
        fn()
        results.append((fn.__name__, "ok", ""))
    except Exception as e:  # noqa: BLE001
        results.append((fn.__name__, "FAIL", repr(e)[:400]))
    return fn


def want(a, status, code=None):
    assert a.status == status and (code is None or a.code == code), f"expected {status} {code}, got {a}"
    return a.json


@check
def eco_stale():
    """S-1.17 S-2.2: a write naming an ecosystem obeys stale_time; the refusal leaves no release"""
    release2("heron", "libz", "1.0", 5)
    want(post("/releases", {"ecosystem": "crane", "package": "libz", "version": "1.0", "day": 4}, FEED), 409, "stale_time")
    want(post("/deployments/d1/scans", {"day": 5, "packages": [{"ecosystem": "crane", "package": "libz", "version": "1.0"}]},
              SCANNER), 409, "unknown_release")
    want(post("/advisories", {"advisory_id": "A", "ecosystem": "wren", "package": "x", "ranges": [{"introduced": None, "fixed": None}],
                              "severity": 1, "likelihood": 1, "day": 4}, FEED), 409, "stale_time")
    want(get("/advisories/A"), 404, "not_found")


@check
def reset_forgets_yanks_freezes():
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


@check
def eco_access():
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


@check
def yank_no_exposure_change():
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


@check
def freeze_no_exposure_change():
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


@check
def change_during_freeze():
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


@check
def yank_freeze_summary():
    """S-1.73 S-2.25 S-2.28: yanks and freezes raise the highest accepted day as other writes"""
    release2("heron", "libz", "1.0", 0)
    want(post("/yanks", {"ecosystem": "heron", "package": "libz", "version": "1.0", "day": 4}, FEED), 200)
    assert want(get("/summary"), 200)["day"] == 4
    want(post("/freezes", {"deployment_id": "d1", "from": 7, "until": 8, "day": 6}, "tok-t1"), 201)
    assert want(get("/summary"), 200)["day"] == 6
    want(post("/freezes", {"deployment_id": "d1", "from": 9, "until": 8, "day": 9}, OPS), 422, "validation_failed")
    want(post("/yanks", {"ecosystem": "heron", "package": "libz", "version": "1.0", "day": 9}, FEED), 409, "already_yanked")
    assert want(get("/summary"), 200)["day"] == 6


@check
def eco_body_repeat():
    """S-1.77 S-1.78 S-2.2: a body that differs only in its ecosystem is another body"""
    k = key()
    a = want(post("/releases", {"package": "libz", "version": "1.0.0", "day": 0}, FEED, idem=k), 201)
    want(post("/releases", {"ecosystem": "wren", "package": "libz", "version": "1.0.0", "day": 0}, FEED, idem=k), 409,
         "idempotency_key_reuse")
    again = post("/releases", {"package": "libz", "version": "1.0.0", "day": 0}, FEED, idem=k)
    assert (again.status, again.json) == (201, a), again
    want(post("/releases", {"ecosystem": "wren", "package": "libz", "version": "1.0.0", "day": 0}, FEED), 201)


@check
def version_text_repeat():
    """S-1.77 S-1.78 S-2.9 S-2.11: the same version written differently is another body; the stored answer keeps the text"""
    k = key()
    a = want(post("/releases", {"ecosystem": "heron", "package": "libz", "version": "2.0", "day": 0}, FEED, idem=k), 201)
    want(post("/releases", {"ecosystem": "heron", "package": "libz", "version": "2.0.0", "day": 0}, FEED, idem=k), 409,
         "idempotency_key_reuse")
    again = post("/releases", {"ecosystem": "heron", "package": "libz", "version": "2.0", "day": 0}, FEED, idem=k)
    assert (again.status, again.json) == (201, a) and a["release"]["version"] == "2.0", again


@check
def concurrent_yanks():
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


@check
def concurrent_freeze_key():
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


@check
def concurrent_shared_slot_plans():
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


for name, status, detail in results:
    print(f"CHECK {name} {status} {detail}".rstrip())
print(f"RESULT {sum(1 for r in results if r[1] == 'ok')}/{len(results)}")
