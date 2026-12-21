"""Continuity check of stage 1 (S-1.13 S-1.14 S-1.82): one deterministic scenario, run without an
interruption and with one inserted midway; every later answer must match the uninterrupted run.

usage: python3 continuity.py URL MODE [NAME]   MODE: none | kill | transfer   (NAME: container, for kill)
Prints one JSON line per answer; compare the outputs of two modes with diff.
"""
import json
import random
import subprocess
import sys
import time
import urllib.parse
import os

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "stage-1", "tests"))
os.environ["DF_URL"] = sys.argv[1]
import kit  # noqa: E402

MODE = sys.argv[2]
NAME = sys.argv[3] if len(sys.argv) > 3 else None
rng = random.Random(7)
out = []
sent = []   # (path, body, token, key) for repeats


def rec(tag, a):
    out.append(json.dumps({"tag": tag, "status": a.status, "body": a.json}, sort_keys=True))


def send(path, body, token):
    k = f"cont-{len(sent)}"
    sent.append((path, body, token, k))
    rec(path, kit.post(path, body, token, idem=k))


def interrupt():
    if MODE == "kill":
        subprocess.run(["dfserve", "--kill", NAME], check=True, capture_output=True)
        st = subprocess.run(["dfserve", "--start", NAME], check=True, capture_output=True, text=True)
        for line in st.stdout.splitlines():   # the container may come back on another address
            if line.startswith("STATUS ok url "):
                u = urllib.parse.urlsplit(line.split()[3])
                kit.HOST, kit.PORT = u.hostname, u.port or 80
        kit._local.conn = None
        for _ in range(120):
            try:
                if kit.request("GET", "/health").status == 200:
                    break
            except Exception:  # pylint: disable=broad-except
                time.sleep(0.5)
    elif MODE == "transfer":
        doc = kit.request("GET", "/_test/export")
        kit.reset()
        assert kit.request("POST", "/_test/import", raw=doc.raw).status == 204


deps = [f"d{i}" for i in range(6)]
kit.reset(kit.world(teams=["t1", "t2"], deployments=[(d, "t1" if i % 2 else "t2", 1 + i % 5, sorted(rng.sample(range(7), 3)))
                                                     for i, d in enumerate(deps)]))
tokens = {"feed": kit.FEED, "scanner": kit.SCANNER, "t1": "tok-t1", "t2": "tok-t2"}
pkgs = ["liba", "libb", "libc"]
vers = ["1.0.0", "1.1.0", "1.9.0", "1.10.0", "2.0.0"]
for day in range(0, 40):
    if day == 20:
        interrupt()
        # repeats of every earlier write, after the interruption
        for path, body, token, k in list(sent):
            who = [n for n, t in tokens.items() if t == token]
            rec("repeat " + path, kit.post(path, body, token, idem=k))
    if day < 5:
        for p in pkgs:
            send("/releases", {"package": p, "version": vers[day], "day": day}, tokens["feed"])
    if day % 4 == 1:
        p = rng.choice(pkgs)
        lo = rng.randint(0, 2)
        send("/advisories", {"advisory_id": f"A{day}", "package": p,
                             "ranges": [{"introduced": vers[lo], "fixed": vers[lo + 2]}],
                             "severity": rng.choice([30, 50, 75, 95]), "likelihood": 10, "day": day}, tokens["feed"])
    if day % 7 == 3:
        send(f"/advisories/A{day - 2}/exploited", {"day": day}, tokens["feed"])
    d = rng.choice(deps)
    released = vers[:min(day + 1, 5)]
    send(f"/deployments/{d}/scans", {"day": day, "packages": [{"package": p, "version": rng.choice(released)}
                                                              for p in rng.sample(pkgs, 2)]}, tokens["scanner"])
    if day % 9 == 4:
        send(f"/deployments/{rng.choice(deps)}/changes", {"day": day, "criticality": rng.randint(1, 5)}, kit.OPS)
    if day % 11 == 5:
        who = rng.choice(["feed", "scanner", "t1"])
        new = f"rot-{who}-{day}"
        body = {"token": new, "day": day}
        body.update({"role": who} if who in ("feed", "scanner") else {"team_id": who})
        send("/tokens", body, kit.OPS)
        if out[-1].find('"status": 200') >= 0:
            tokens[who] = new
    send("/plans", {"day": day, "slots": 3}, kit.OPS)
    rec("summary", kit.get("/summary"))
    rec("exposures", kit.get("/exposures?limit=500"))
    rec("stale", kit.post("/releases", {"package": "liba", "version": "7.7.7", "day": max(day - 1, 0)}, tokens["feed"]))
for d in deps:
    rec("dep " + d, kit.get(f"/deployments/{d}"))
    rec("team dep " + d, kit.get(f"/deployments/{d}", tokens["t1"]))
print("\n".join(out))
