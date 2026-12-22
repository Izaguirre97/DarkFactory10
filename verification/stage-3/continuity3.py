"""Continuity check of stage 3 (S-1.13 S-1.14 S-1.82 S-3.31 S-3.32 S-3.35 S-3.40): one deterministic
scenario, run without an interruption and with one inserted at day 20; every later answer must match the
uninterrupted run, and every repeat of an earlier write must return that write's first answer.

usage: python3 continuity3.py URL MODE [NAME | URL1]
  MODE none | kill NAME | transfer | upgrade URL1
  upgrade: days 0-19 run on the stage-2 service at URL1 (no requires, as stage 2 allows), its export is
  imported into the service at URL, and days 20-39 run there. Lines tagged "asof-early" read days before
  20, which an upgrade does not carry (S-3.32): leave them out when comparing an upgrade.
Prints one JSON line per answer after "--- after" ; compare the outputs of two modes from that line on.
A line "MISMATCH ..." is a repeat whose answer differs from the first answer.
"""
import json
import os
import random
import subprocess
import sys
import time
import urllib.parse

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "stage-3", "tests"))
MODE = sys.argv[2]
EXTRA = sys.argv[3] if len(sys.argv) > 3 else None
os.environ["DF_URL"] = EXTRA if MODE == "upgrade" else sys.argv[1]
import kit  # noqa: E402

rng = random.Random(11)
out = []
sent = []   # (path, body, token, key, first status, first json)


def point(url):
    u = urllib.parse.urlsplit(url)
    kit.HOST, kit.PORT = u.hostname, u.port or 80
    kit._local.conn = None


def rec(tag, a):
    out.append(json.dumps({"tag": tag, "status": a.status, "body": a.json}, sort_keys=True))


def send(path, body, who):
    """who names the caller; a repeat uses the caller's token of that moment (keys belong to the caller)."""
    k = f"cont3-{len(sent)}"
    a = kit.post(path, body, tokens[who], idem=k)
    sent.append((path, body, who, k, a.status, a.json))
    rec(path, a)


def interrupt():
    if MODE == "kill":
        subprocess.run(["dfserve", "--kill", EXTRA], check=True, capture_output=True)
        st = subprocess.run(["dfserve", "--start", EXTRA], check=True, capture_output=True, text=True)
        for line in st.stdout.splitlines():
            if line.startswith("STATUS ok url "):
                point(line.split()[3])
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
    elif MODE == "upgrade":
        doc = kit.request("GET", "/_test/export")
        assert doc.status == 200, doc
        point(sys.argv[1])
        kit.reset()
        a = kit.request("POST", "/_test/import", raw=doc.raw)
        assert a.status == 204, a


deps = [f"d:{i}" if i % 2 else f"d.{i}" for i in range(6)]
kit.reset(kit.world(teams=["t1", "t2"], deployments=[(d, "t1" if i % 2 else "t2", 1 + i % 5, sorted(rng.sample(range(7), 4)))
                                                     for i, d in enumerate(deps)]))
tokens = {"feed": kit.FEED, "scanner": kit.SCANNER, "t1": "tok-t1", "t2": "tok-t2", "ops": kit.OPS}
PLAIN = {"liba": ["1.0.0", "1.1.0", "1.9.0", "1.10.0", "2.0.0"], "libb": ["0.1.0", "0.2.0", "1.0.0", "1.0.1", "3.0.0"]}
ECO = {("heron", "liba"): ["1.0", "1.1rc1", "1.1", "1.1.post1", "2!0.1"],
       ("crane", "liba"): ["1.0~rc1", "1.0", "1.0-1", "1.0+dfsg", "1:0.1"],
       ("wren", "libc"): ["1.0.0-alpha", "1.0.0-alpha.1", "1.0.0", "1.0.1-rc.1", "1.0.1"]}
ALT = {("heron", "1.0"): "1.0.0", ("heron", "1.1"): "1.1.0", ("wren", "1.0.0"): "1.0.0+b7", ("crane", "1.0-1"): "1.00-01",
       ("crane", "1.0"): "1.00"}
REQ = {("plain", "app"): (["1.0.0", "1.1.0", "2.0.0", "2.1.0", "3.0.0"], "liba", ["1.0.0", "1.1.0", "1.9.0", "1.10.0", "2.0.0"]),
       ("wren", "appw"): (["1.0.0", "1.1.0", "2.0.0", "2.1.0", "3.0.0"], "libc", ["1.0.0-alpha", "1.0.0-alpha.1", "1.0.0", "1.0.1-rc.1", "1.0.1"]),
       ("heron", "apph"): (["1.0", "1.1", "2.0", "2.1", "3.0"], "liba", ["1.0", "1.1rc1", "1.1", "1.1.post1", "2!0.1"]),
       ("crane", "appc"): (["1.0", "1.1", "2.0", "2.1", "3.0"], "liba", ["1.0~rc1", "1.0", "1.0-1", "1.0+dfsg", "1:0.1"])}
q = kit.q


def eco_body(eco, pkg, **kw):
    b = {"package": pkg, **kw}
    if eco != "plain":
        b["ecosystem"] = eco
    return b


for day in range(0, 40):
    second = day >= 20
    if day == 20:
        interrupt()
        out.append("--- after")
        for path, body, who, k, st, js in list(sent):
            a = kit.post(path, body, tokens[who], idem=k)
            if (a.status, a.json) != (st, js):
                out.append(f"MISMATCH repeat {path} {k}: first {st} {json.dumps(js, sort_keys=True)} now {a.status} {a.raw[:300]!r}")
    pk = {("plain", p): v for p, v in PLAIN.items()}
    pk.update(ECO)
    if second:
        pk.update({k_: v[0] for k_, v in REQ.items()})
    if day < 5:
        for (eco, p), vs in sorted(pk.items()):
            send("/releases", eco_body(eco, p, version=vs[day], day=day), "feed")
    if day in (20, 21, 22, 23, 24):
        j = day - 20
        for (eco, p), (vs, dep_on, dvs) in sorted(REQ.items()):
            lo, hi = rng.randint(0, 2), rng.choice([None, 3, 4])
            rq = [{"package": dep_on, "range": {"introduced": dvs[lo] if rng.random() < 0.7 else None,
                                                "fixed": dvs[hi] if hi is not None else None}}]
            if j % 2:
                rq.append({"package": "ghost", "range": {"introduced": None, "fixed": None}})
            send("/releases", eco_body(eco, p, version=vs[j], day=day, requires=rq), "feed")
    if day % 4 == 1:
        eco, p = rng.choice(sorted(pk))
        vs = pk[(eco, p)]
        lo = rng.randint(0, 2)
        send("/advisories", eco_body(eco, p, advisory_id=f"A{day}", ranges=[{"introduced": vs[lo], "fixed": vs[lo + 2]}],
                                     severity=rng.choice([30, 50, 75, 95]), likelihood=10, day=day), "feed")
    if day % 7 == 3:
        send(f"/advisories/A{day - 2}/exploited", {"day": day}, "feed")
    for d in rng.sample(deps, 2):
        items = []
        for eco, p in rng.sample(sorted(pk), min(3, len(pk))):
            vs = pk[(eco, p)]
            have = vs[:min(day - 19, 5)] if (eco, p) in REQ else vs[:min(day + 1, 5)]
            if not have:
                continue
            ver = rng.choice(have)
            ver = ALT.get((eco, ver), ver) if (eco != "plain" and rng.random() < 0.5) else ver
            e = {"package": p, "version": ver}
            if eco != "plain":
                e["ecosystem"] = eco
            items.append(e)
        send(f"/deployments/{q(d)}/scans", {"day": day, "packages": items}, "scanner")
    if day % 9 == 4:
        send(f"/deployments/{q(rng.choice(deps))}/changes", {"day": day, "windows": sorted(rng.sample(range(7), 3))}, "ops")
    if day % 11 == 5:
        who = rng.choice(["feed", "scanner", "t1"])
        new = f"rot-{who}-{day}"
        body = {"token": new, "day": day}
        body.update({"role": who} if who in ("feed", "scanner") else {"team_id": who})
        send("/tokens", body, "ops")
        if json.loads(out[-1])["status"] == 200:
            tokens[who] = new
    if day % 3 == 0 and day >= 3:
        eco, p = rng.choice(sorted(ECO))
        ver = rng.choice(ECO[(eco, p)][:min(day + 1, 5)])
        send("/yanks", eco_body(eco, p, version=ALT.get((eco, ver), ver), day=day), "feed")
    if day % 4 == 2:
        d = rng.choice(deps)
        team = "t1" if deps.index(d) % 2 else "t2"
        send("/freezes", {"deployment_id": d, "from": day + rng.randint(0, 2), "until": day + rng.randint(2, 5), "day": day},
             rng.choice(["ops", team]))
    send("/plans", {"day": day, "slots": 1 + day % 4}, "ops")
    rec("summary", kit.get("/summary"))
    rec("exposures", kit.get("/exposures?limit=500"))
    for eco in ("plain", "heron", "crane", "wren"):
        rec("exposures " + eco, kit.get(f"/exposures?limit=500&ecosystem={eco}"))
    if second:
        for d_ in sorted({19, 20, day - 1, day}):
            rec(f"asof {d_}", kit.get(f"/exposures?limit=500&as_of={d_}"))
            rec(f"asof summary {d_}", kit.get(f"/summary?as_of={d_}"))
            rec(f"asof dep {d_}", kit.get(f"/deployments/{q(deps[day % 6])}?as_of={d_}"))
        if MODE != "upgrade" and day in (20, 39):
            for d_ in (0, 3, 10, 18):
                rec(f"asof-early {d_}", kit.get(f"/exposures?limit=500&as_of={d_}"))
                rec(f"asof-early summary {d_}", kit.get(f"/summary?as_of={d_}"))
                rec(f"asof-early dep {d_}", kit.get(f"/deployments/{q(deps[d_ % 6])}?as_of={d_}"))
    rec("stale", kit.post("/releases", {"package": "liba", "version": "7.7.7", "day": max(day - 1, 0)}, tokens["feed"]))
for d in deps:
    rec("dep " + d, kit.get(f"/deployments/{q(d)}"))
for path, body, who, k, st, js in list(sent):
    a = kit.post(path, body, tokens[who], idem=k)
    if (a.status, a.json) != (st, js):
        out.append(f"MISMATCH final repeat {path} {k}: first {st} {json.dumps(js, sort_keys=True)} now {a.status} {a.raw[:300]!r}")
print("\n".join(out))
