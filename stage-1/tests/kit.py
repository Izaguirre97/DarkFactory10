"""Test kit for the Exposure stage-1 tests: a stdlib HTTP client, a reset helper and an oracle.

Derived from the stage-1 specification only (verification/statements-1.md). The URL of the
service comes from DF_URL or BASE_URL (default http://127.0.0.1:8080).
"""
from __future__ import annotations

import http.client
import itertools
import json
import os
import re
import threading
import time
import urllib.parse
import uuid

URL = os.environ.get("DF_URL") or os.environ.get("BASE_URL") or "http://127.0.0.1:8080"
_parsed = urllib.parse.urlsplit(URL)
HOST = _parsed.hostname or "127.0.0.1"
PORT = _parsed.port or 80

FEED, SCANNER, OPS = "feed-tok", "scan-tok", "ops-tok"
_keys = itertools.count(1)


def key() -> str:
    """A fresh Idempotency-Key."""
    return f"k-{uuid.uuid4().hex}-{next(_keys)}"


class Answer:
    def __init__(self, status: int, body: bytes, seconds: float):
        self.status = status
        self.raw = body
        self.seconds = seconds
        try:
            self.json = json.loads(body) if body else None
        except ValueError:
            self.json = None

    @property
    def code(self):
        try:
            return self.json["error"]["code"]
        except (TypeError, KeyError):
            return None

    def __repr__(self):
        return f"<{self.status} {self.raw[:300]!r}>"


class _Holder:
    """A thread's connection, closed when the thread ends (its thread-local data is dropped), so
    no unclosed socket is left for the garbage collector to warn about on the test's output line."""

    def __init__(self, conn):
        self.conn = conn

    def __del__(self):
        try:
            self.conn.close()
        except Exception:  # pylint: disable=broad-except
            pass


class _Local(threading.local):
    @property
    def conn(self):
        h = getattr(self, "holder", None)
        return h.conn if h is not None else None

    @conn.setter
    def conn(self, value):
        old = getattr(self, "holder", None)
        if old is not None and old.conn is not value:
            old.conn.close()
        self.holder = _Holder(value) if value is not None else None


_local = _Local()


def _conn() -> http.client.HTTPConnection:
    c = _local.conn
    if c is None:
        c = http.client.HTTPConnection(HOST, PORT, timeout=15)
        _local.conn = c
    return c


def request(method: str, path: str, body=None, token: str | None = None, idem: str | None = None,
            raw: bytes | None = None, headers: dict | None = None) -> Answer:
    """One HTTP request; `body` is sent as JSON unless `raw` is given."""
    h = {}
    if token is not None:
        h["Authorization"] = f"Bearer {token}"
    if idem is not None:
        h["Idempotency-Key"] = idem
    data = raw
    if data is None and body is not None:
        data = json.dumps(body).encode()
    if data is not None:
        h["Content-Type"] = "application/json"
    if headers:
        h.update(headers)
    for attempt in range(3):
        c = _conn()
        start = time.monotonic()
        try:
            c.request(method, path, body=data, headers=h)
            r = c.getresponse()
            payload = r.read()
            took = time.monotonic() - start
            if r.getheader("connection", "").lower() == "close":
                c.close()
                _local.conn = None
            return Answer(r.status, payload, took)
        except (http.client.HTTPException, ConnectionError, OSError):
            c.close()
            _local.conn = None
            if attempt == 2:
                raise
            time.sleep(0.2)
    raise AssertionError("unreachable")


def get(path, token=OPS):
    return request("GET", path, token=token)


def post(path, body, token, idem="auto", raw=None):
    if idem == "auto":
        idem = key()
    return request("POST", path, body=body, token=token, idem=idem, raw=raw)


def q(text: str) -> str:
    """Percent-encode one path segment or query value."""
    return urllib.parse.quote(text, safe="")


def world(teams=("t1", "t2"), deployments=None, **extra) -> dict:
    """A reset body; deployments: list of (id, team, criticality, windows)."""
    if deployments is None:
        deployments = [("d1", "t1", 3, [0, 1, 2, 3, 4, 5, 6]), ("d2", "t2", 2, [0, 1, 2, 3, 4, 5, 6])]
    body = {
        "teams": [{"team_id": t, "token": f"tok-{t}"} for t in teams],
        "deployments": [{"deployment_id": d, "team_id": t, "criticality": c, "windows": list(w)}
                        for d, t, c, w in deployments],
        "feed_token": FEED, "scanner_token": SCANNER, "ops_token": OPS,
    }
    body.update(extra)
    return body


def reset(body=None) -> Answer:
    a = request("POST", "/_test/reset", body=body if body is not None else world())
    assert a.status == 204, f"reset: {a}"
    return a


def ok(a: Answer, status: int):
    assert a.status == status, f"expected {status}, got {a}"
    return a.json


def release(pkg, ver, day):
    return ok(post("/releases", {"package": pkg, "version": ver, "day": day}, FEED), 201)


def advisory(aid, pkg, ranges, severity, day, likelihood=100):
    body = {"advisory_id": aid, "package": pkg,
            "ranges": [{"introduced": i, "fixed": f} for i, f in ranges],
            "severity": severity, "likelihood": likelihood, "day": day}
    return ok(post("/advisories", body, FEED), 201)


def scan(dep, packages: dict, day):
    body = {"day": day, "packages": [{"package": p, "version": v} for p, v in packages.items()]}
    return ok(post(f"/deployments/{q(dep)}/scans", body, SCANNER), 200)


def exposures(token=OPS, **params) -> list:
    """Every open exposure, following has_more pages."""
    out, after = [], None
    for _ in range(10000):
        p = dict(params)
        p.setdefault("limit", 500)
        if after:
            p["after"] = after
        a = get("/exposures?" + urllib.parse.urlencode(p), token)
        body = ok(a, 200)
        out.extend(body["exposures"])
        if not body["has_more"]:
            return out
        last = body["exposures"][-1]
        after = f"{last['deployment_id']}/{last['advisory_id']}"
    raise AssertionError("pagination does not end")


# --- oracle --------------------------------------------------------------------------------

VERSION = re.compile(r"(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})")


def v(text):
    m = VERSION.fullmatch(text)
    assert m, text
    return tuple(int(x) for x in m.groups())


def inside(ver, ranges):
    at = v(ver)
    for r in ranges:
        i, f = (r["introduced"], r["fixed"]) if isinstance(r, dict) else r
        if (i is None or at >= v(i)) and (f is None or at < v(f)):
            return True
    return False


def fix_days(severity):
    return 7 if severity >= 90 else 30 if severity >= 70 else 90 if severity >= 40 else 180


def weight(crit, severity, exploited_day, day, fix_by):
    return (crit * severity * (10 if exploited_day is not None and exploited_day <= day else 1)
            * (5 if day > fix_by else 1))


def check_plan(plan: dict, day: int, slots: int, running: dict, windows: dict, releases: dict,
               open_exp: list, ranges_of: dict):
    """Rules 3 and 4 of §1 against an oracle state.

    running: dep -> {pkg: ver}; windows: dep -> windows on `day`; releases: pkg -> [ver];
    open_exp: [(dep, advisory_id, pkg)]; ranges_of: advisory_id -> ranges.
    Returns a list of violations (empty when the plan is allowed)."""
    bad = []
    ups = plan["upgrades"]
    if len(ups) > slots:
        bad.append(f"{len(ups)} upgrades for {slots} slots")
    seen = set()
    for u in ups:
        d, p, ver = u["deployment_id"], u["package"], u["version"]
        if (d, p) in seen:
            bad.append(f"two upgrades for {d}/{p}")
        seen.add((d, p))
        if d not in windows or day % 7 not in windows[d]:
            bad.append(f"{d} has no window on day {day}")
        if p not in running.get(d, {}):
            bad.append(f"{d} does not run {p}")
            continue
        if ver not in releases.get(p, ()):
            bad.append(f"{p} {ver} is not released")
        elif v(ver) <= v(running[d][p]):
            bad.append(f"{d}/{p} {ver} is not newer than {running[d][p]}")
    if len(ups) < slots:
        for d, aid, p in open_exp:
            if (d, p) in seen or day % 7 not in windows.get(d, ()):
                continue
            cur = running[d][p]
            fixes = [r for r in releases.get(p, ()) if v(r) > v(cur) and not inside(r, ranges_of[aid])]
            if fixes:
                bad.append(f"short plan ({len(ups)}/{slots}) leaves {d}/{aid} open though {p} {fixes[0]} closes it")
                break
    return bad
