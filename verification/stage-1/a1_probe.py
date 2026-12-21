"""A1-1 (S-1.77 S-1.78, reading A1-1): a keyed 422 body refusal is a first response, kept across a kill and an import.

usage: python3 a1_probe.py URL NAME   (NAME: the container, killed and started midway)"""
import os
import subprocess
import sys
import time
import urllib.parse

os.environ["DF_URL"] = sys.argv[1]
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "stage-1", "tests"))
import kit  # noqa: E402

NAME = sys.argv[2]
bad = []


def expect(tag, a, status, code=None, raw=None):
    good = a.status == status and (code is None or a.code == code) and (raw is None or a.raw == raw)
    print(("ok   " if good else "FAIL ") + f"{tag}: {a.status} {a.raw[:160]!r}")
    if not good:
        bad.append(tag)


def kill_start():
    subprocess.run(["dfserve", "--kill", NAME], capture_output=True)
    st = subprocess.run(["dfserve", "--start", NAME], capture_output=True, text=True)
    for line in st.stdout.splitlines():
        if line.startswith("STATUS ok url "):
            u = urllib.parse.urlsplit(line.split()[3])
            kit.HOST, kit.PORT = u.hostname, u.port or 80
    kit._local.conn = None
    for _ in range(60):
        try:
            if kit.request("GET", "/health").status == 200:
                return
        except Exception:  # pylint: disable=broad-except
            time.sleep(1)
    bad.append("no health after restart")


BAD = {"package": "libz", "version": "bad", "day": 0}
GOOD = {"package": "libz", "version": "1.0.0", "day": 0}
SCAN_BAD = {"day": 0, "packages": [{"package": "libz", "version": "1.0"}]}
kit.reset(kit.world(teams=["t1"], deployments=[("dep:001", "t1", 3, [0, 1, 2, 3, 4, 5, 6])]))
first = kit.post("/releases", BAD, kit.FEED, idem="K1")
expect("first 422", first, 422, "validation_failed")
expect("same key same body replays", kit.post("/releases", BAD, kit.FEED, idem="K1"), 422, raw=first.raw)
expect("same key valid body", kit.post("/releases", GOOD, kit.FEED, idem="K1"), 409, "idempotency_key_reuse")
expect("same key other path", kit.post("/advisories", {"advisory_id": "A1", "package": "libz", "ranges": [
    {"introduced": None, "fixed": None}], "severity": 5, "likelihood": 5, "day": 0}, kit.FEED, idem="K1"), 409,
    "idempotency_key_reuse")
expect("other caller same key", kit.post("/plans", {"day": 0, "slots": 1}, kit.OPS, idem="K1"), 201)
s1 = kit.post("/deployments/" + kit.q("dep:001") + "/scans", SCAN_BAD, kit.SCANNER, idem="K2")
expect("scan 422 on encoded path", s1, 422)
expect("scan valid body same key", kit.post("/deployments/dep:001/scans", {"day": 0, "packages": []}, kit.SCANNER,
                                            idem="K2"), 409, "idempotency_key_reuse")
expect("release still not made", kit.post("/releases", GOOD, kit.FEED), 201)
kill_start()
expect("after kill: same body replays", kit.post("/releases", BAD, kit.FEED, idem="K1"), 422, raw=first.raw)
expect("after kill: valid body", kit.post("/releases", {"package": "libz", "version": "2.0.0", "day": 0}, kit.FEED,
                                          idem="K1"), 409, "idempotency_key_reuse")
expect("after kill: encoded scan key", kit.post("/deployments/dep%3a001/scans", {"day": 0, "packages": []},
                                                kit.SCANNER, idem="K2"), 409, "idempotency_key_reuse")
doc = kit.request("GET", "/_test/export")
kit.reset()
expect("import", kit.request("POST", "/_test/import", raw=doc.raw), 204)
expect("after import: same body replays", kit.post("/releases", BAD, kit.FEED, idem="K1"), 422, raw=first.raw)
expect("after import: valid body", kit.post("/releases", {"package": "libz", "version": "2.0.0", "day": 0}, kit.FEED,
                                            idem="K1"), 409, "idempotency_key_reuse")
print("RESULT", "pass" if not bad else "fail: " + "; ".join(bad))
sys.exit(1 if bad else 0)
