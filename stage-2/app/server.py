"""Exposure HTTP service: routing, the order of checks, retries, durability."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import socket
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qsl, unquote, urlsplit

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import core  # noqa: E402  pylint: disable=wrong-import-position
from core import Invalid, Refusal, State  # noqa: E402  pylint: disable=wrong-import-position

DATA = os.environ.get("DATA_DIR", "/data")
POLICY = "baseline" if os.environ.get("POLICY", "").strip().lower() == "baseline" else "default"
SELFCHECK = os.environ.get("SELFCHECK") == "1"
EXPORT_FORMAT = "exposure-state-2"
IMPORT_FORMATS = ("exposure-state-1", "exposure-state-2")   # stage 1 documents are accepted
DASHBOARD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "dashboard.html")
TAG_KEY = b"exposure-service-export-v1"
EMPTY_RESET = {"teams": [], "deployments": [], "feed_token": "\0feed", "scanner_token":
               "\0scanner", "ops_token": "\0ops"}


def canon(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def tag_of(reset, entries) -> str:
    return hmac.new(TAG_KEY, canon({"reset": reset, "entries": entries}).encode(),
                    hashlib.sha256).hexdigest()


def split_path(path: str) -> list:
    """The decoded segments of a request path (ids may hold ':' sent as %3A)."""
    return [unquote(s) for s in path.strip("/").split("/")] if path.strip("/") else []


def body_canon(raw: bytes) -> str:
    """What a repeat of a refused body is compared on: its JSON value when it parses, else its
    text."""
    try:
        return canon(loads(raw))
    except (ValueError, UnicodeDecodeError):
        return "raw:" + raw.decode("utf-8", "replace")


def _no_const(x):
    raise ValueError(f"not JSON: {x}")


def loads(raw: bytes):
    return json.loads(raw.decode("utf-8"), parse_constant=_no_const)


# ---- routes: (method, pattern) -> (permission, validator, op) -------------------------------
# permission: set of caller kinds ("feed", "scanner", "ops", "team")

KEYED = {
    ("POST", "releases"): ({"feed"}, core.vb_release, "op_release"),
    ("POST", "advisories"): ({"feed"}, core.vb_advisory, "op_advisory"),
    ("POST", "advisories/*/exploited"): ({"feed"}, core.vb_day_only, "op_exploited"),
    ("POST", "deployments/*/scans"): ({"scanner"}, core.vb_scan, "op_scan"),
    ("POST", "deployments/*/changes"): ({"ops"}, core.vb_change, "op_change"),
    ("POST", "tokens"): ({"ops"}, core.vb_token, "op_token"),
    ("POST", "plans"): ({"ops"}, core.vb_plan, "op_plan"),
    ("POST", "yanks"): ({"feed"}, core.vb_yank, "op_yank"),
    ("POST", "freezes"): ({"ops", "team"}, core.vb_freeze, "op_freeze"),
}
READS = {
    ("GET", "advisories/*"): {"ops"},
    ("GET", "deployments/*"): {"ops", "team"},
    ("GET", "exposures"): {"ops", "team"},
    ("GET", "summary"): {"ops"},
}


def match(segs):
    """(pattern, ids) for the path segments, or None."""
    n = len(segs)
    if n == 1 and segs[0] in ("releases", "advisories", "tokens", "plans", "exposures",
                              "summary", "yanks", "freezes"):
        return segs[0], []
    if n == 2 and segs[0] in ("advisories", "deployments"):
        return segs[0] + "/*", [segs[1]]
    if n == 3 and segs[0] == "advisories" and segs[2] == "exploited":
        return "advisories/*/exploited", [segs[1]]
    if n == 3 and segs[0] == "deployments" and segs[2] in ("scans", "changes"):
        return "deployments/*/" + segs[2], [segs[1]]
    return None


class Journal:
    """base.json names the reset body and the journal file of its generation; the journal
    holds one keyed answer per line, fsync'd before the answer is sent. A rebase writes the
    new journal under a new name first and replaces base.json last (atomic rename)."""

    def __init__(self, folder: str):
        self.folder = folder
        os.makedirs(folder, exist_ok=True)
        self.base = os.path.join(folder, "base.json")
        self.name = None
        self.fh = None
        self.written = 0
        self.sync_lock = threading.Lock()
        self.synced_fh, self.synced = None, 0

    def load(self):
        try:
            with open(self.base, "rb") as f:
                stored = loads(f.read())
        except FileNotFoundError:
            return None, []
        self.name = stored["journal"]
        entries = []
        try:
            with open(os.path.join(self.folder, self.name), "rb") as f:
                for line in f:
                    if not line.endswith(b"\n"):
                        break          # torn write: its answer was never sent
                    entries.append(loads(line))
        except FileNotFoundError:
            pass
        return stored, entries

    def _fsync_dir(self):
        fd = os.open(self.folder, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)

    def rebase(self, reset, entries):
        if self.fh:
            self.fh.close()
            self.fh = None
        old = self.name
        name = f"journal-{time.time_ns()}.jsonl"
        with open(os.path.join(self.folder, name), "wb") as f:
            for e in entries:
                f.write(canon(e).encode() + b"\n")
            f.flush()
            os.fsync(f.fileno())
        tmpb = self.base + ".tmp"
        with open(tmpb, "wb") as f:
            f.write(canon({"reset": reset, "journal": name}).encode())
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmpb, self.base)
        self._fsync_dir()
        self.name = name
        if old and old != name:
            try:
                os.remove(os.path.join(self.folder, old))
            except FileNotFoundError:
                pass

    def append_line(self, line: str):
        if self.fh is None:
            self.fh = open(os.path.join(self.folder, self.name), "ab")  # pylint: disable=consider-using-with
        self.fh.write(line.encode() + b"\n")
        self.fh.flush()               # in the kernel now: a killed process loses nothing
        self.written += 1
        return self.fh, self.written

    def sync(self, fh, seq: int):
        """Group commit, outside the state lock: one fsync covers every line written before
        it, so concurrent writers share it and a slow disk never queues the state lock."""
        with self.sync_lock:
            if self.synced_fh is fh and self.synced >= seq:
                return
            try:
                os.fsync(fh.fileno())
            except (OSError, ValueError):
                return                # the file was replaced by a rebase, which syncs itself
            self.synced_fh, self.synced = fh, seq


class Service:
    def __init__(self, folder: str):
        self.lock = threading.Lock()
        self.journal = Journal(folder)
        self.entries: list = []        # canonical text of each journal entry
        self.mac = None
        stored, entries = self.journal.load()
        if stored is None:
            self.reset_body = EMPTY_RESET
            self.state = State(EMPTY_RESET)
            self.journal.rebase(EMPTY_RESET, [])
        else:
            self.reset_body = stored["reset"]
            self.state = self.replay(self.reset_body, entries)
        self.set_entries([canon(e) for e in entries] if stored is not None else [])

    # ---- the export's running tag: HMAC over canon({"entries": [...], "reset": ...}) ----
    def set_entries(self, lines):
        self.entries = []
        self.mac = hmac.new(TAG_KEY, b'{"entries":[', hashlib.sha256)
        for line in lines:
            self.add_entry(line)

    def add_entry(self, line: str):
        if self.entries:
            self.mac.update(b",")
        self.mac.update(line.encode())
        self.entries.append(line)

    # ---- replay ----
    @staticmethod
    def replay(reset, entries) -> State:
        st = State(reset)
        for e in entries:
            Service.apply_entry(st, e)
        return st

    @staticmethod
    def apply_entry(st: State, e):
        caller, key, path, body = e["c"], e["k"], e["p"], e["b"]
        status, answer = e["s"], e["a"]
        segs = split_path(path)
        path = "/" + "/".join(segs)
        pattern, ids = match(segs)
        _perm, _val, opname = KEYED[("POST", pattern)]
        if status == 422:
            if isinstance(e.get("rc"), str):
                cb = e["rc"]               # the comparison text as first computed
            elif isinstance(e.get("r"), str):
                cb = body_canon(e["r"].encode())     # a stage 1 document
            else:
                raise ValueError("a stored refusal without its body")
            st.keys[(caller, key)] = (path, cb, status, answer)
            return
        if status in (200, 201):
            op = getattr(st, opname)
            if opname == "op_plan":
                got = op(body, ids, stored=[
                    u if "ecosystem" in u else {"ecosystem": "plain", **u}   # stage 1 plans
                    for u in answer["plan"]["upgrades"]])
            elif opname == "op_freeze":
                got = op(body, ids, team=caller[5:] if caller.startswith("team:") else None)
            else:
                got = op(body, ids)
            if got[0] != status:
                raise ValueError("replay diverged")
            st.day = max(st.day, body["day"])
        cbody = ("raw:" + e["r"]) if status == 422 else canon(body)
        st.keys[(caller, key)] = (path, cbody, status, answer)

    # ---- the request ----
    def handle(self, method, path, query, headers, raw):  # pylint: disable=too-many-return-statements,too-many-branches,too-many-arguments,too-many-positional-arguments
        segs = split_path(path)
        path = "/" + "/".join(segs)      # canonical: decoded ids, so a repeat that encodes an id
        #                                  differently is the same path, and the journal replays
        if method == "GET" and segs == ["health"]:
            return 200, {"status": "ok"}
        if method == "GET" and segs == ["dashboard"]:
            return 200, Page(PAGE)
        if segs and segs[0] == "_test":
            return self.test_route(method, segs, raw)
        m = match(segs)
        if m is None or ((method, m[0]) not in KEYED and (method, m[0]) not in READS):
            return err(404, "not_found", "no such route")
        pattern, ids = m
        auth = headers.get("Authorization")
        with self.lock:
            st = self.state
            caller = None
            if auth and auth.startswith("Bearer "):
                caller = st.tokens.get(auth[7:])
            if caller is None:
                return err(401, "unauthenticated", "missing or unknown token")
            kind = "team" if caller.startswith("team:") else caller
            if (method, pattern) in READS:
                if kind not in READS[(method, pattern)]:
                    return err(403, "forbidden", "not allowed")
                return self.read(st, pattern, ids, caller, kind, query)
            perm, validator, opname = KEYED[(method, pattern)]
            if kind not in perm:
                return err(403, "forbidden", "not allowed")
            # path ids
            if pattern.startswith("deployments/") and ids[0] not in st.deps:
                return err(404, "not_found", "unknown deployment")
            if pattern.startswith("advisories/") and ids[0] not in st.advisories:
                return err(404, "not_found", "unknown advisory")
            key = headers.get("Idempotency-Key")
            key_ok = key is not None and 1 <= len(key) <= 200
            # body
            bad = None
            try:
                body = loads(raw) if raw else None
                validator(body)
            except (Invalid, ValueError, UnicodeDecodeError) as exc:
                bad = str(exc)[:200] or "invalid body"
            if bad is not None:
                if not key_ok:
                    return err(422, "validation_failed", bad)
                # a keyed refusal of the body is a first response (reading A1-1, §12): stored
                cbody = body_canon(raw)
                prior = st.keys.get((caller, key))
                if prior is not None:
                    if prior[0] == path and prior[1] == cbody:
                        return prior[2], prior[3]
                    return err(422, "validation_failed", bad)   # §4: body before repeated key
                status, answer = err(422, "validation_failed", bad)
                entry = {"c": caller, "k": key, "p": path, "b": None, "s": status, "a": answer,
                         "r": raw.decode("utf-8", "replace"), "rc": cbody}
                fh, seq = self.record(st, entry, caller, key, path, cbody)
                self.journal.sync(fh, seq)      # rare: synced under the lock
                return status, answer
            if not key_ok:
                return err(422, "validation_failed", "Idempotency-Key of 1 to 200 characters")
            # repeated key
            cbody = canon(body)
            prior = st.keys.get((caller, key))
            if prior is not None:
                if prior[0] != path or prior[1] != cbody:
                    return err(409, "idempotency_key_reuse", "key used for another request")
                return prior[2], prior[3]
            # stale time, then the state the request needs
            if body["day"] < st.day:
                status, answer = err(409, "stale_time", "day is before the highest accepted")
            else:
                op = getattr(st, opname)
                try:
                    if opname == "op_plan":
                        status, answer = op(body, ids, policy=POLICY)
                    elif opname == "op_freeze":
                        status, answer = op(body, ids,
                                            team=caller[5:] if kind == "team" else None)
                    else:
                        status, answer = op(body, ids)
                except Refusal as r:
                    status, answer = err(r.status, r.code, r.message)
            entry = {"c": caller, "k": key, "p": path, "b": body, "s": status, "a": answer}
            fh, seq = self.record(st, entry, caller, key, path, cbody)
            if status in (200, 201):
                if body["day"] > st.day:
                    st.day = body["day"]
                    st.bump()
        self.journal.sync(fh, seq)
        return status, answer

    def record(self, st, entry, caller, key, path, cbody):  # pylint: disable=too-many-arguments,too-many-positional-arguments
        """Journal a keyed answer and keep it for repeats (under the state lock)."""
        line = canon(entry)
        fh, seq = self.journal.append_line(line)
        self.add_entry(line)
        st.keys[(caller, key)] = (path, cbody, entry["s"], entry["a"])
        return fh, seq

    def read(self, st, pattern, ids, caller, kind, query):  # pylint: disable=too-many-arguments,too-many-positional-arguments,too-many-return-statements
        if pattern == "summary":
            got = st.summary()
            if SELFCHECK and got != st.summary_slow():
                raise AssertionError(f"summary drift {got} {st.summary_slow()}")
            return 200, got
        if pattern == "advisories/*":
            a = st.advisories.get(ids[0])
            if a is None:
                return err(404, "not_found", "unknown advisory")
            return 200, {"advisory": st.adv_record(a)}
        team = caller[5:] if kind == "team" else None
        if pattern == "deployments/*":
            dep = st.deps.get(ids[0])
            if dep is None or (team is not None and dep.team != team):
                return err(404, "not_found", "unknown deployment")
            return 200, {"deployment": st.dep_record(dep)}
        # exposures
        q = {}
        for k, v in query:
            q.setdefault(k, v)
        if "deployment_id" in q:
            dep = st.deps.get(q["deployment_id"])
            if dep is None or (team is not None and dep.team != team):
                return err(404, "not_found", "unknown deployment")
            dep_ids = [dep.id]
        else:
            dep_ids = st.teams[team] if team is not None else st.all_deps
        eco = q.get("ecosystem") or None      # empty: every ecosystem (reading S-2.7)
        if eco is not None and eco not in core.ECOSYSTEMS:
            return err(422, "validation_failed", "ecosystem must be plain, wren, heron or crane")
        limit = 100
        if "limit" in q:
            s = q["limit"]
            if not (s.isascii() and s.isdigit()) or not 1 <= int(s) <= 500:
                return err(422, "validation_failed", "limit must be 1 to 500")
            limit = int(s)
        after = None
        if "after" in q:
            parts = q["after"].split("/")
            if len(parts) != 2 or not all(core.ok_id(p) for p in parts):
                return err(422, "validation_failed", "after must be <deployment_id>/<advisory_id>")
            after = (parts[0], parts[1])
        rows, more = st.list_exposures(dep_ids, limit, after, eco)
        return 200, {"exposures": rows, "has_more": more}

    def test_route(self, method, segs, raw):  # pylint: disable=too-many-return-statements
        if method == "POST" and segs == ["_test", "reset"]:
            try:
                body = loads(raw)
                core.validate_reset(body)
            except (Invalid, ValueError, UnicodeDecodeError) as exc:
                return err(422, "validation_failed", str(exc)[:200] or "invalid body")
            with self.lock:
                st = State(body)
                self.journal.rebase(body, [])
                self.state, self.reset_body = st, body
                self.set_entries([])
            return 204, None
        if method == "GET" and segs == ["_test", "export"]:
            with self.lock:
                reset = canon(self.reset_body)
                mac = self.mac.copy()
                lines = list(self.entries)
            mac.update(('],"reset":' + reset + '}').encode())
            text = ('{"entries":[' + ",".join(lines) + '],"format":"' + EXPORT_FORMAT +
                    '","reset":' + reset + ',"tag":"' + mac.hexdigest() + '"}')
            return 200, RawJSON(text.encode())
        if method == "POST" and segs == ["_test", "import"]:
            try:
                doc = loads(raw)
                core.exact_keys(doc, {"format", "reset", "entries", "tag"})
                if doc["format"] not in IMPORT_FORMATS or not isinstance(doc["entries"], list) \
                        or not isinstance(doc["tag"], str) \
                        or not hmac.compare_digest(doc["tag"], tag_of(doc["reset"],
                                                                      doc["entries"])):
                    raise Invalid("not a document this service produced")
                core.validate_reset(doc["reset"])
                st = self.replay(doc["reset"], doc["entries"])
            except Exception as exc:  # pylint: disable=broad-exception-caught
                return err(422, "validation_failed", str(exc)[:200] or "invalid document")
            with self.lock:
                self.journal.rebase(doc["reset"], doc["entries"])
                self.state, self.reset_body = st, doc["reset"]
                self.set_entries([canon(e) for e in doc["entries"]])
            return 204, None
        return err(404, "not_found", "no such route")


class RawJSON(bytes):
    """An answer already encoded as JSON."""


class Page(bytes):
    """An HTML page."""


with open(DASHBOARD, "rb") as _f:
    PAGE = _f.read()


def err(status, code, message):
    return status, {"error": {"code": code, "message": message}}


SERVICE: Service | None = None


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    disable_nagle_algorithm = True
    server_version = "exposure/1"
    sys_version = ""

    def log_message(self, format, *args):  # pylint: disable=redefined-builtin
        pass

    def _go(self, method):
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        raw = self.rfile.read(length) if length > 0 else b""
        parts = urlsplit(self.path)
        try:
            query = parse_qsl(parts.query, keep_blank_values=True)
            status, body = SERVICE.handle(method, parts.path, query, self.headers, raw)
        except Exception as exc:  # pylint: disable=broad-exception-caught
            status, body = 500, {"error": {"code": "internal", "message": str(exc)[:200]}}
        ctype = "application/json"
        if isinstance(body, RawJSON):
            data = bytes(body)
        elif isinstance(body, Page):
            data, ctype = bytes(body), "text/html; charset=utf-8"
        else:
            data = b"" if body is None else canon(body).encode()   # sorted keys: a replay after a restart is byte-identical
        self.send_response(status)
        if body is not None:
            self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self._headers_buffer.append(b"\r\n")
        self._headers_buffer.append(data)
        self.wfile.write(b"".join(self._headers_buffer))
        self._headers_buffer = []

    def do_GET(self):  # noqa: N802
        self._go("GET")

    def do_POST(self):  # noqa: N802
        self._go("POST")

    def do_PUT(self):  # noqa: N802
        self._go("PUT")

    def do_DELETE(self):  # noqa: N802
        self._go("DELETE")

    def do_PATCH(self):  # noqa: N802
        self._go("PATCH")


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = 512


class DualServer(Server):
    address_family = socket.AF_INET6

    def server_bind(self):
        self.socket.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
        super().server_bind()


def main():
    global SERVICE  # pylint: disable=global-statement
    started = time.time()
    SERVICE = Service(DATA)
    port = int(os.environ.get("PORT", "8080"))
    try:
        httpd = DualServer(("::", port), Handler)       # IPv4 and IPv6 on every interface
    except OSError:
        httpd = Server(("0.0.0.0", port), Handler)
    print(f"exposure listening on {port} policy={POLICY} "
          f"replayed={len(SERVICE.entries)} in {time.time() - started:.2f}s", flush=True)
    httpd.serve_forever()


if __name__ == "__main__":
    main()
