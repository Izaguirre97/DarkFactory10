"""Exposure HTTP service: routing, the order of checks, retries, durability."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import socket
import sys
import threading
import time
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qsl, unquote, urlsplit

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import core  # noqa: E402  pylint: disable=wrong-import-position
import planner  # noqa: E402  pylint: disable=wrong-import-position
from core import Invalid, Refusal, State  # noqa: E402  pylint: disable=wrong-import-position

DATA = os.environ.get("DATA_DIR", "/data")
POLICY = "baseline" if os.environ.get("POLICY", "").strip().lower() == "baseline" else "default"
SELFCHECK = os.environ.get("SELFCHECK") == "1"
EXPORT_FORMAT = "exposure-state-3"
IMPORT_FORMATS = ("exposure-state-1", "exposure-state-2", "exposure-state-3")  # earlier stages' too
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
    """base.json names the reset body and the journal file of its generation. The journal holds
    one keyed answer per record: a header line (caller, key, path, body, status) and the answer
    line as sent; a record is written in one write before the answer is sent and fsync'd by a
    group commit. A rebase writes the new journal under a new name first and replaces base.json
    last (atomic rename)."""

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
        """(stored base, journal bytes of whole records), or (None, b"")."""
        try:
            with open(self.base, "rb") as f:
                stored = loads(f.read())
        except FileNotFoundError:
            return None, b""
        self.name = stored["journal"]
        path = os.path.join(self.folder, self.name)
        try:
            with open(path, "rb") as f:
                data = f.read()
        except FileNotFoundError:
            return stored, b""
        if stored.get("v") != 3 and is_stage1(data):  # one entry per line, the answer inside
            return stored, stage1_text(data)
        good = whole_records(data)
        if good < len(data):           # a torn last record: its answer was never sent
            with open(path, "r+b") as f:
                f.truncate(good)
                f.flush()
                os.fsync(f.fileno())
        return stored, data[:good]

    def _fsync_dir(self):
        fd = os.open(self.folder, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)

    def rebase(self, reset, text: bytes, floor: int = 0):
        if self.fh:
            self.fh.close()
            self.fh = None
        old = self.name
        name = f"journal-{time.time_ns()}.jsonl"
        with open(os.path.join(self.folder, name), "wb") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        tmpb = self.base + ".tmp"
        with open(tmpb, "wb") as f:
            f.write(canon({"reset": reset, "journal": name, "v": 3, "floor": floor}).encode())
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

    def append(self, data: bytes):
        if self.fh is None:
            self.fh = open(os.path.join(self.folder, self.name), "ab")  # pylint: disable=consider-using-with
        self.fh.write(data)
        self.fh.flush()               # in the kernel now: a killed process loses nothing
        self.written += 1
        return self.fh, self.written

    def sync(self, fh, seq: int):
        """Group commit, outside the state lock: one fsync covers every record written before
        it, so concurrent writers share it and a slow disk never queues the state lock."""
        with self.sync_lock:
            if self.synced_fh is fh and self.synced >= seq:
                return
            try:
                os.fsync(fh.fileno())
            except (OSError, ValueError):
                return                # the file was replaced by a rebase, which syncs itself
            self.synced_fh, self.synced = fh, seq


def floored(mac, floor: int):
    """The export tag of this stage: the running tag of the reset and journal, then the floor."""
    mac.update(b"\0floor=%d" % floor)
    return mac


def whole_records(data: bytes) -> int:
    """Length of the prefix of `data` made of whole records (pairs of complete lines)."""
    end = data.rfind(b"\n") + 1
    if end == 0:
        return 0
    if data.count(b"\n", 0, end) % 2:
        end = data.rfind(b"\n", 0, end - 1) + 1
    return end


def stage1_entry(e) -> bytes:
    """A stage 1 journal entry (the answer inside it) as a record of this journal."""
    h = {k: v for k, v in e.items() if k != "a"}
    return canon(h).encode() + b"\n" + canon(e["a"]).encode() + b"\n"


def is_stage1(data: bytes) -> bool:
    """Whether a journal file is the stage 1 service's (each line an entry with its answer "a")
    rather than records of header and answer lines (stage 2 on), told by its first line."""
    first = data.split(b"\n", 1)[0]
    if not first.strip():
        return False
    try:
        h = loads(first)
    except ValueError:
        return False
    return isinstance(h, dict) and "a" in h


def stage1_text(data: bytes) -> bytes:
    """The records of a stage 1 journal file (whole lines only: a torn last line was never
    answered)."""
    return b"".join(stage1_entry(loads(line)) for line in data.split(b"\n")[:-1])


def records(text: bytes):
    """(header dict, answer bytes) of each record of a journal text."""
    lines = text.split(b"\n")
    for k in range(0, len(lines) - 1, 2):
        yield loads(lines[k]), lines[k + 1]


class Service:
    """The state, its journal and what an export carries: the reset and the journal text,
    compressed as it grows (zlib streams, one per generation) and tagged with a running HMAC
    over the reset and that text."""

    def __init__(self, folder: str):
        self.lock = threading.Lock()
        self.journal = Journal(folder)
        stored, text = self.journal.load()
        if stored is None:
            self.reset_body = EMPTY_RESET
            self.state = State(EMPTY_RESET)
            self.journal.rebase(EMPTY_RESET, b"")
        else:
            self.reset_body = stored["reset"]
            self.state = self.replay(self.reset_body, text)
            self.state.floor = stored.get("floor", 0)
            if stored.get("v") != 3:       # taken over from stage 1 or 2 in place: now this format
                self.journal.rebase(self.reset_body, text, self.state.floor)
        self.start_export(self.reset_body, text)

    # ---- what an export carries ----
    def start_export(self, reset, text: bytes, chunks=None, mac=None):
        if mac is None:
            mac = hmac.new(TAG_KEY, canon(reset).encode() + b"\n", hashlib.sha256)
            mac.update(text)
        self.mac = mac
        self.zchunks = list(chunks) if chunks is not None else []
        self.z = zlib.compressobj(1)
        self.zcur = bytearray()
        if chunks is None and text:
            self.zcur += self.z.compress(text)

    def add_export(self, data: bytes):
        self.mac.update(data)
        self.zcur += self.z.compress(data)

    # ---- replay ----
    @staticmethod
    def replay(reset, text: bytes) -> State:
        st = State(reset)
        for h, answer in records(text):
            Service.apply_entry(st, h, answer)
        return st

    @staticmethod
    def apply_entry(st: State, h, answer: bytes):
        caller, key, path, body, status = h["c"], h["k"], h["p"], h["b"], h["s"]
        segs = split_path(path)
        path = "/" + "/".join(segs)
        pattern, ids = match(segs)
        _perm, _val, opname = KEYED[("POST", pattern)]
        if status == 422:
            if isinstance(h.get("rc"), str):
                cb = h["rc"]               # the comparison text as first computed
            elif isinstance(h.get("r"), str):
                cb = body_canon(h["r"].encode())     # a stage 1 document
            else:
                raise ValueError("a stored refusal without its body")
            st.keys[(caller, key)] = (path, cb, status, RawJSON(answer))
            return
        if status in (200, 201):
            op = getattr(st, opname)
            st.touch(body["day"])
            if opname == "op_plan":
                got = op(body, ids, stored=True)
            elif opname == "op_freeze":
                got = op(body, ids, team=caller[5:] if caller.startswith("team:") else None)
            else:
                got = op(body, ids)
            if got[0] != status:
                raise ValueError("replay diverged")
            st.day = max(st.day, body["day"])
        st.keys[(caller, key)] = (path, canon(body), status, RawJSON(answer))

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
                entry = {"c": caller, "k": key, "p": path, "b": None, "s": status,
                         "r": raw.decode("utf-8", "replace"), "rc": cbody}
                fh, seq, sent = self.record(st, entry, answer, cbody)
                self.journal.sync(fh, seq)      # rare: synced under the lock
                return status, sent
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
                st.touch(body["day"])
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
            entry = {"c": caller, "k": key, "p": path, "b": body, "s": status}
            fh, seq, sent = self.record(st, entry, answer, cbody)
            if status in (200, 201):
                if body["day"] > st.day:
                    st.day = body["day"]
                    st.bump()
        self.journal.sync(fh, seq)
        return status, sent

    def record(self, st, entry, answer, cbody):
        """Journal a keyed answer and keep it, as sent, for repeats (under the state lock)."""
        sent = RawJSON(canon(answer).encode())
        data = canon(entry).encode() + b"\n" + sent + b"\n"
        fh, seq = self.journal.append(data)
        self.add_export(data)
        st.keys[(entry["c"], entry["k"])] = (entry["p"], cbody, entry["s"], sent)
        return fh, seq, sent

    def read(self, st, pattern, ids, caller, kind, query):  # pylint: disable=too-many-arguments,too-many-positional-arguments,too-many-return-statements,too-many-branches
        q = {}
        for k, v in query:
            q.setdefault(k, v)
        if pattern == "summary":
            day = as_of(st, q)
            if day is False:
                return bad_as_of(st)
            if day is not None:
                return 200, st.summary_at(day)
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
            day = as_of(st, q)
            if day is False:
                return bad_as_of(st)
            if day is not None:
                return 200, {"deployment": st.dep_record_at(dep, day)}
            return 200, {"deployment": st.dep_record(dep)}
        # exposures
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
        day = as_of(st, q)
        if day is False:
            return bad_as_of(st)
        if day is not None:
            rows, more = st.list_exposures_at(dep_ids, limit, after, eco, day)
            return 200, {"exposures": rows, "has_more": more}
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
                self.journal.rebase(body, b"")
                self.state, self.reset_body = st, body
                self.start_export(body, b"")
            return 204, None
        if method == "GET" and segs == ["_test", "export"]:
            with self.lock:
                reset = canon(self.reset_body)
                floor = self.state.floor
                tag = floored(self.mac.copy(), floor).hexdigest()
                chunks = self.zchunks + [bytes(self.zcur) + self.z.copy().flush()]
            text = ('{"floor":' + str(floor) + ',"format":"' + EXPORT_FORMAT + '","reset":' +
                    reset + ',"tag":"' + tag +
                    '","z":[' + ",".join('"' + base64.b64encode(c).decode() + '"' for c in chunks)
                    + ']}')
            return 200, RawJSON(text.encode())
        if method == "POST" and segs == ["_test", "import"]:
            try:
                doc = loads(raw)
                if not isinstance(doc, dict) or doc.get("format") not in IMPORT_FORMATS:
                    raise Invalid("not a document this service produced")
                if doc["format"] == "exposure-state-1":
                    reset, text, chunks, mac = self.from_stage1(doc)
                    floor = 0                 # its journal carries the past (reading S-3.34)
                elif doc["format"] == "exposure-state-2":
                    reset, text, chunks, mac = self.from_stage2(doc)
                    floor = None              # the past before it is not read (S-3.32)
                else:
                    reset, text, chunks, mac = self.from_stage2(doc, with_floor=True)
                    floor = doc["floor"]
                st = self.replay(reset, text)
                st.floor = st.day if floor is None else floor
            except Exception as exc:  # pylint: disable=broad-exception-caught
                return err(422, "validation_failed", str(exc)[:200] or "invalid document")
            with self.lock:
                self.journal.rebase(reset, text, st.floor)
                self.state, self.reset_body = st, reset
                self.start_export(reset, text, chunks, mac)
            return 204, None
        return err(404, "not_found", "no such route")

    @staticmethod
    def from_stage2(doc, with_floor=False):
        """A journal document: of the stage 2 service, or of this one (with its floor)."""
        core.exact_keys(doc, {"format", "reset", "tag", "z"} | ({"floor"} if with_floor else set()))
        if not isinstance(doc["z"], list) or not isinstance(doc["tag"], str):
            raise Invalid("not a document this service produced")
        if with_floor and (not core.is_int(doc["floor"]) or doc["floor"] < 0):
            raise Invalid("not a document this service produced")
        core.validate_reset(doc["reset"])
        chunks = [base64.b64decode(c, validate=True) for c in doc["z"]]
        text = b"".join(zlib.decompress(c) for c in chunks)
        mac = hmac.new(TAG_KEY, canon(doc["reset"]).encode() + b"\n", hashlib.sha256)
        mac.update(text)
        tagged = floored(mac.copy(), doc["floor"]) if with_floor else mac
        if not hmac.compare_digest(doc["tag"], tagged.hexdigest()):
            raise Invalid("not a document this service produced")
        if whole_records(text) != len(text):
            raise Invalid("not a document this service produced")
        return doc["reset"], text, chunks, mac

    @staticmethod
    def from_stage1(doc):
        """A document of the stage 1 service: one entry per keyed answer, the answer inside."""
        core.exact_keys(doc, {"format", "reset", "entries", "tag"})
        if not isinstance(doc["entries"], list) or not isinstance(doc["tag"], str) \
                or not hmac.compare_digest(doc["tag"], tag_of(doc["reset"], doc["entries"])):
            raise Invalid("not a document this service produced")
        core.validate_reset(doc["reset"])
        return doc["reset"], b"".join(stage1_entry(e) for e in doc["entries"]), None, None

class RawJSON(bytes):
    """An answer already encoded as JSON."""


class Page(bytes):
    """An HTML page."""


with open(DASHBOARD, "rb") as _f:
    PAGE = _f.read()


def as_of(st, q):
    """The as_of day of a read: None when absent, False when it is not a day the past can be
    read for (an integer from the floor to the highest accepted day)."""
    if "as_of" not in q:
        return None
    s = q["as_of"]
    if not (s.isascii() and s.isdigit()) or len(s) > 18:
        return False
    d = int(s)
    return d if st.as_of_ok(d) else False


def bad_as_of(st):
    return err(422, "validation_failed",
               f"as_of must be an integer from {st.floor} to {st.day}")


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
        planner.ARRIVAL.t = time.perf_counter()    # the plan's guards count from here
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
          f"replayed={len(SERVICE.state.keys)} keys in {time.time() - started:.2f}s", flush=True)
    httpd.serve_forever()


if __name__ == "__main__":
    main()
