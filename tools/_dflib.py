"""Shared helpers for the factory tools. Generic: no task vocabulary."""
import json, os, re, subprocess, sys

SEATS = ("lead", "builder", "verifier", "auditor")
KINDS = ("STAGE", "READY", "VERDICT", "AUDIT", "NOTE", "REPORT")
WORK_KINDS = ("STAGE", "READY", "VERDICT", "AUDIT", "REPORT")
# Room messages: "KIND stage N rev FULLHASH|none [PASS|BLOCK]".
# A NOTE may leave out "rev none" (seats write NOTEs by hand); every other kind carries rev.
HEADER = re.compile(r"^(STAGE|READY|VERDICT|AUDIT|NOTE|REPORT) stage (\d+)(?: rev ([0-9a-f]{40}|none))?( (PASS|BLOCK))?$")
# Commit subjects: a commit cannot name its own hash, so READY/STAGE/REPORT commits carry no rev
# (the commit is the rev); VERDICT and AUDIT name the revision they judged.
COMMIT_HEADER = re.compile(r"^(?:(STAGE|READY|REPORT) stage (\d+)|(VERDICT) stage (\d+) rev ([0-9a-f]{40}) (PASS|BLOCK)|(AUDIT) stage (\d+) rev ([0-9a-f]{40}))$")
STAGE_DIR = re.compile(r"^stage-(\d+)(/|$)")
# A degraded close may say why it is degraded: "degraded no revision within the limit" (MODELO_V12 R-12, C7).
CLOSED = re.compile(r"^Closed: stage (\d+) at rev ([0-9a-f]{40})( (?i:degraded)(?: no revision within the limit| no verdict)?)?\s*$", re.M)


def out(status, **kw):
    """Structured output every tool prints last."""
    print(f"STATUS {status}")
    for k, v in kw.items():
        if v is None:
            continue
        for line in (v if isinstance(v, list) else [v]):
            print(f"{k.upper()} {line}")


class _Out:
    """Standard output that survives a reader closing the pipe (| head): the tool goes on to its commits,
    records and receipts, and what it would still print is dropped."""
    def __init__(self, f):
        self.f = f

    def _gone(self):
        try:
            os.dup2(os.open(os.devnull, os.O_WRONLY), self.f.fileno())
        except Exception:  # noqa: BLE001
            self.f = open(os.devnull, "w")

    def write(self, x):
        try:
            return self.f.write(x)
        except BrokenPipeError:
            self._gone(); return len(x)

    def flush(self):
        try:
            self.f.flush()
        except BrokenPipeError:
            self._gone()

    def __getattr__(self, name):
        return getattr(self.f, name)


if not isinstance(sys.stdout, _Out):
    sys.stdout = _Out(sys.stdout)


def die(msg, code=1, **kw):
    out("fail", failed=msg, **kw)
    sys.exit(code)


def git(repo, *args, check=True, env=None):
    p = subprocess.run(["git", "-C", repo, "-c", "core.quotepath=off", *args], capture_output=True, text=True, errors="replace", env=env)
    if check and p.returncode:
        die(f"git {' '.join(args)[:80]}: {p.stderr.strip()[:400]}")
    return p.stdout


def toplevel(path="."):
    p = subprocess.run(["git", "-C", path, "rev-parse", "--show-toplevel"], capture_output=True, text=True)
    if p.returncode:
        die(f"{path} is not inside a git repository")
    return p.stdout.strip()


def staged_names(repo):
    """Paths staged in the index, exactly as named (no quoting: spaces and non-ASCII names stay whole)."""
    return [f for f in git(repo, "diff", "--cached", "--name-only", "-z").split("\0") if f]


def owner_ok(seat, path):
    """Ownership table of the factory (one place)."""
    path = path.lstrip("./")
    m = STAGE_DIR.match(path)
    if m:
        rest = path[len(m.group(0)):]
        in_tests = rest == "tests" or rest.startswith("tests/")
        if in_tests:
            return seat == "verifier"
        return seat == "builder"
    if path == "verification" or path.startswith("verification/"):
        return seat == "verifier"
    if path == "audit" or path.startswith("audit/"):
        return seat == "auditor"
    if path == "plan" or path.startswith("plan/"):
        return seat == "builder"
    if path == "STATUS.md":
        return seat == "lead"
    return False


def foreign_commits(repo, since, rev="HEAD"):
    """Commits after `since` up to rev that the ownership table does not allow and that the path's owner has not
    answered with a later commit of that path: [(hash, author email, path, owner or None)].
    A commit counts as its author's seat (<seat>@factory.local, what the commit tool writes); any other author,
    or a path the author does not own, is foreign. Merge commits are read by their own changes (none)."""
    rc, o = git_try(repo, "log", "--no-merges", "--format=@%H %ae", "--name-only", f"{since}..{rev}")
    if rc:
        raise RuntimeError("git log failed")
    out, h, ae = [], None, ""
    for l in o.splitlines():
        if l.startswith("@"):
            h, _, ae = l[1:].partition(" ")
            continue
        if not l.strip() or h is None:
            continue
        seat = ae[:-len("@factory.local")] if ae.endswith("@factory.local") else None
        if seat not in SEATS or not owner_ok(seat, l.strip()):
            out.append((h, ae, l.strip()))
    kept = []  # newest first: a later commit of the path by its owner (a revert or a re-commit) answers it
    for h, ae, path in out:
        owner = next((s for s in SEATS if owner_ok(s, path)), None)
        if owner is None:
            kept.append((h, ae, path, None))
            continue
        rc2, o2 = git_try(repo, "log", "-1", "--format=%H", f"--author=<{owner}@factory.local>", f"{h}..{rev}", "--", path)
        if rc2 or not o2.strip():
            kept.append((h, ae, path, owner))
    return kept


def closed_stages(repo, rev="HEAD"):
    if rev == "WORKTREE":
        try:
            with open(os.path.join(repo, "STATUS.md"), encoding="utf-8", errors="replace") as f:
                text = f.read()
        except OSError:
            text = ""
    else:
        p = subprocess.run(["git", "-C", repo, "show", f"{rev}:STATUS.md"], capture_output=True, text=True, errors="replace")
        text = p.stdout if p.returncode == 0 else ""
    return {int(n): h for n, h, _ in CLOSED.findall(text)}


# Credential shapes (same shapes the official check rejects). Name the file, never the value.
SECRETS = (
    ("bearer-token", r"(?i)\bbearer\s+(?=[A-Za-z0-9._\-]*\d)[A-Za-z0-9._\-]{20,}"),
    ("api-key", r"\bsk-[A-Za-z0-9._\-]{16,}"),
    ("aws-access-key", r"\bAKIA[0-9A-Z]{16}\b"),
    ("github-token", r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"),
    ("url-credentials", r"""(?<=://)[^/\s:@"'\\]+:(?!\[redacted\]@)[^/\s@"'\\]+(?=@)"""),
)
CONFIG_SECRET = ("env-assignment", r"(?i)\b[A-Z0-9_]*(?:KEY|TOKEN|SECRET|PASSWORD)\s*=\s*\S+")
CONFIG_SUFFIXES = (".env", ".ini", ".cfg", ".conf", ".toml", ".yaml", ".yml", ".json", ".properties")


CONFIG_NAMES = ("Dockerfile", "Makefile", ".envrc")  # read as configuration by the official check too


def secret_hits(name, text):
    hits = [n for n, pat in SECRETS if re.search(pat, text)]
    base = os.path.basename(name)
    if name.lower().endswith(CONFIG_SUFFIXES) or base.startswith(".env") or base in CONFIG_NAMES:
        if re.search(CONFIG_SECRET[1], text):
            hits.append(CONFIG_SECRET[0])
    return hits


# ---------------------------------------------------------------- HTTP helpers for the verification tools
# A request is a JSON object: {"method", "path", "headers"?, "body"?|"raw"?}. "body" is any JSON value and is
# sent serialized; "raw" is a string sent as written, with only the headers the line gives; neither sends nothing.

def load_json(path, what="file"):
    import json
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError) as e:
        die(f"{what} {path} unreadable: {e}")


def load_jsonl(path):
    import json
    rows = []
    try:
        with open(path, encoding="utf-8") as f:
            for n, line in enumerate(f, 1):
                if line.strip():
                    try:
                        rows.append(json.loads(line))
                    except ValueError as e:
                        die(f"{path}:{n} not JSON: {e}")
    except OSError as e:
        die(f"{path} unreadable: {e}")
    for n, r in enumerate(rows, 1):
        if not isinstance(r, dict) or "path" not in r:
            die(f"{path}:{n} has no path")
    return rows


def fill(value, mapping):
    """Copy of a JSON value with every {NAME} in strings (keys included) replaced from mapping."""
    if isinstance(value, str):
        for k, v in mapping.items():
            value = value.replace("{" + k + "}", str(v))
        return value
    if isinstance(value, list):
        return [fill(x, mapping) for x in value]
    if isinstance(value, dict):
        return {fill(k, mapping): fill(v, mapping) for k, v in value.items()}
    return value


def call(base, req, timeout=30.0, extra_headers=None):
    """Send one request. Returns (status, body_text, json_or_None, seconds); status is a string
    'error:NAME' when no HTTP response arrived."""
    import json, time, urllib.request, urllib.error
    headers = dict(req.get("headers") or {})
    headers.update(extra_headers or {})
    data = None
    if "raw" in req:  # body sent as written, with whatever headers the line gives (no default type)
        raw_body = req["raw"]
        data = raw_body.encode("utf-8", "surrogateescape") if isinstance(raw_body, str) else bytes(raw_body)
    elif "body" in req:
        data = json.dumps(req["body"]).encode()
        headers.setdefault("Content-Type", "application/json")
    r = urllib.request.Request(base.rstrip("/") + req["path"], data=data, headers=headers,
                               method=req.get("method", "GET"))
    t = time.perf_counter()
    try:
        with urllib.request.urlopen(r, timeout=timeout) as resp:
            status, raw = resp.status, resp.read()
    except urllib.error.HTTPError as e:
        status, raw = e.code, e.read()
    except Exception as e:  # connection refused, timeout, bad header value...
        return "error:" + type(e).__name__, "", None, time.perf_counter() - t
    secs = time.perf_counter() - t
    text = raw.decode("utf-8", "replace")
    try:
        js = json.loads(text) if text else None
    except ValueError:
        js = None
    return status, text, js, secs


def is2xx(status):
    return isinstance(status, int) and 200 <= status < 300


def short(text, n=160):
    text = " ".join(str(text).split())
    return text if len(text) <= n else text[:n] + "..."


def _ppid_of(pid):
    with open(f"/proc/{pid}/stat", encoding="utf-8") as f:
        s = f.read()
    return int(s[s.rindex(")") + 2:].split()[1])


# The operator's configuration and the lock witness (MODELO_V12 §11.44, §11.45): see _dfkit.
sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import _dfkit as KIT  # noqa: E402
operator_guard = KIT.guard
config_hash = KIT.config_hash


def lock_held():
    """True when this process runs inside a take of the machine lock: dflock handed it the inside witness through a
    descriptor (MODELO_V12 §11.45). DF_LOCK_HELD, DF_LOCK_HOLDER_PID or an ancestor named dflock prove nothing."""
    return KIT.lock_held()


TAKE_MAX_STAGE_DEFAULT = 180   # MODELO_V12 §11.57 i, R-41: DF_LOCK_TAKE_MAX_STAGE_N when operator.env gives none


def take_max(repo=None):
    """Seconds a class-3 (or class-0) take of a seat lasts at most. While stage N is the open stage of the repository
    (repo, else DF_REPO): DF_LOCK_TAKE_MAX_STAGE_N, the operator's in operator.env, 180 s by default in every stage
    (MODELO_V12 §11.57 d, i, R-41; seatenv writes it; no tool measures it: I59 watches it and the operator adjusts it
    between runs). With no open stage: DF_LOCK_TAKE_MAX, 60 (MODELO_V12 A5, R-06)."""
    base = _env_num("DF_LOCK_TAKE_MAX", 60)
    try:
        repo = repo or os.environ.get("DF_REPO", "")
        n = open_stage(repo) if repo and os.path.isdir(repo) else None
        if n is None:
            return base
        v = os.environ.get(f"DF_LOCK_TAKE_MAX_STAGE_{int(n)}", "").strip()
        return float(v) if v and float(v) > 0 else float(TAKE_MAX_STAGE_DEFAULT)
    except Exception:  # noqa: BLE001  a value that cannot be read: the run's cap
        return base


def judgement_class():
    """The class of a piece of the verifier's judgement (dfload, dfreplay, dfmutate, dfencode, MODELO_V12 §11.32,
    §11.49): 1 for the verifier (and the operator), 3 with its cap for any other seat."""
    return 1 if os.environ.get("DF_SEAT", "") in ("", "verifier") else 3


def under_lock(tool_path):
    """Re-run this tool under dflock unless the lock is already held: one take, class 1 for the verifier, class 3 (at
    most DF_LOCK_TAKE_MAX s) for another seat. The operator's configuration is checked first (§11.44)."""
    name = os.path.basename(tool_path)
    operator_guard(name)
    if lock_held():
        return
    k = judgement_class()
    seat = os.environ.get("DF_SEAT")
    KIT.exec_locked(k, f"{seat} {name}" if seat else name, None if k == 1 else take_max(), name,
                    [sys.executable, os.path.abspath(tool_path), *sys.argv[1:]])


# ---------------------------------------------------------------- Define phase: statement list, plan, box, receipts
# Everything below reads git without ever calling die(): a tool decides what a missing piece means.

STATEMENT = re.compile(r"^(S-(\d+)\.(\d+))\s*\|\s*((?i:explicit|implied|open))\s*\|\s*(\S.*?)\s*$")
STATEMENT_KINDS = ("explicit", "implied", "open")
PLAN_SECTIONS = ("Statements", "Assumptions", "Design", "Risks", "Self test", "Measure", "Gates")
WHERE = re.compile(r"^[\s>*\-`]*(S-\d+\.\d+)[*`]*\s*\|\s*[*`]*where:?[*`]*:?\s*(.*?)\s*$", re.I)  # list marks and emphasis tolerated
ASSUMPTION = re.compile(r"^\s*Assumption:\s*(S-\d+\.\d+)\s*\|\s*(.*?)\s*$")
DEFINED = re.compile(r"^Defined: stage (\d+) at (\S+) (ok|box) statements (\S+) evaluation (\S+)\s*$")
READY_LINE = re.compile(r"^Ready: stage (\d+) rev ([0-9a-f]{40})\b(.*)$")
SELFTEST = re.compile(r"^\s*(\S+) \| (.*) \| rc=(-?\d+)\s*$")
DEFAULT_BOX_MIN = 10


def warn(msg):
    """A check that could not be evaluated: say so and let the caller go on."""
    print(f"WARN {short(msg, 200)}")


def now():
    """Epoch seconds; DF_NOW replaces the clock (tests)."""
    v = os.environ.get("DF_NOW", "")
    try:
        return float(v) if v else __import__("time").time()
    except ValueError:
        return __import__("time").time()


def iso(epoch):
    import time
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(epoch))


def git_try(repo, *args):
    """(returncode, stdout). Never exits."""
    p = subprocess.run(["git", "-C", repo, "-c", "core.quotepath=off", *args], capture_output=True, text=True, errors="replace",
                       env=dict(os.environ, GIT_OPTIONAL_LOCKS="0"))  # a reader never takes the index lock of a shared tree
    return p.returncode, p.stdout


def show(repo, rev, path):
    """Text of path at rev (rev 'WORKTREE' reads the working tree), or None when it is not there."""
    if rev == "WORKTREE":
        try:
            with open(os.path.join(repo, path), encoding="utf-8", errors="replace") as f:
                return f.read()
        except OSError:
            return None
    rc, text = git_try(repo, "show", f"{rev}:{path}")
    return text if rc == 0 else None


def last_change(repo, path, rev="HEAD"):
    """Full hash of the last commit up to rev that changed path, or None."""
    rc, o = git_try(repo, "log", "-1", "--format=%H", rev, "--", path)
    return o.strip() or None if rc == 0 else None


def statements_path(n):
    return f"verification/statements-{n}.md"


def plan_path(n):
    return f"plan/stage-{n}.md"


def evaluation_path(n):
    return f"audit/stage-{n}/evaluation.md"


def parse_statements(text, n):
    """(items, errors). items: [{"id","k","kind","text","line"}] in file order (first of a duplicated id);
    errors: one string per bad line (format, wrong stage, k < 1, duplicate id). Lines starting with # are comments."""
    items, errors, seen, area = [], [], set(), ""
    for i, line in enumerate((text or "").splitlines(), 1):
        s = line.strip().lstrip("\ufeff").strip()
        if not s or s.startswith("#") or s.startswith("<!--"):
            continue
        m = STATEMENT.match(s)
        if not m:
            if LIMIT_ANY.match(s):   # a declared limit: read by parse_limits
                continue
            ma = AREA_LINE.match(s)
            if ma:                   # the area of the statements that follow: read by parse_defs too
                area = " ".join(ma.group(1).lower().split())
                continue
            if CLOSED_ANY.match(s):  # a closed set of values: read by parse_defs
                continue
            if NEW_ANY.match(s):     # an element this stage adds: read by parse_news
                continue
            errors.append(f"line {i}: not 'S-{n}.k | explicit|implied|open | text': {short(s, 50)}")
            continue
        sid, stage, k = m.group(1), int(m.group(2)), int(m.group(3))
        if stage != n:
            errors.append(f"line {i}: {sid} is not an id of stage {n}")
        elif k < 1:
            errors.append(f"line {i}: {sid} must number from 1")
        elif sid in seen:
            errors.append(f"line {i}: duplicate id {sid}")
        else:
            seen.add(sid)
            items.append({"id": sid, "k": k, "kind": m.group(4).lower(), "text": m.group(5), "line": i, "area": area})
    return items, errors


# Areas and closed sets: lines of the statement list beside the statements, written by the seat that writes it.
#   area: NAME                          the area of the statements that follow, up to the next area line
#   closed NAME: V1, V2, ... | source: WORDS OF THE SPECIFICATION     a set of values the specification closes
#   closed: none                        the specification closes no set of values
# The verdict of a READY then carries one line per area and per closed set of stages 1..N (the gate tool asks):
#   area: NAME | checks K | passed P | new J       J: checks of that area run on states that exist only since stage N
#   closed: NAME | ok        or        closed: NAME | outside VALUE, ...
AREA_LINE = re.compile(r"^area\s*:\s*(\S.*?)\s*$", re.I)
CLOSED_ANY = re.compile(r"^closed\b", re.I)
CLOSED_LINE = re.compile(r"^closed\s+([^:|]+?)\s*:\s*(\S.*?)\s*$", re.I)
CLOSED_NONE = re.compile(r"^closed\s*:\s*none\s*$", re.I)
DEFS_FORM = "area: NAME (before its statements) | closed NAME: V1, V2, ... | source: WORDS OF THE SPECIFICATION | closed: none"
AREA_MIN = 3  # default of DF_AREA_MIN: an area with fewer checks of its own is flagged
V_AREA = re.compile(r"^[\s>*\-]*area:\s*([^|]+?)\s*\|\s*checks\s+(\d+)\s*\|\s*passed\s+(\d+)(?:\s*\|\s*new\s+(\d+))?", re.I | re.M)
V_CLOSED = re.compile(r"^[\s>*\-]*closed:\s*([^|]+?)\s*\|\s*(\S.*?)\s*$", re.I | re.M)


def _name(text):
    return " ".join((text or "").lower().split())


def parse_defs(text, n=None):
    """{"areas": [name, ...] in file order, "closed": [{"name","values","source","line"}], "closed_none": bool,
    "errors": [...], "loose": [ids of statements before any area line]} of a statement list."""
    areas, closed, errors, none = [], [], [], False
    for i, line in enumerate((text or "").splitlines(), 1):
        s = line.strip().lstrip("\ufeff").strip()
        ma = AREA_LINE.match(s)
        if ma:
            name = _name(ma.group(1))
            if name not in areas:
                areas.append(name)
            continue
        if not CLOSED_ANY.match(s):
            continue
        if CLOSED_NONE.match(s):
            none = True
            continue
        m = CLOSED_LINE.match(s)
        if not m:
            errors.append(f"line {i}: not 'closed NAME: V1, V2, ... | source: WORDS': {short(s, 50)}")
            continue
        rest = LIMIT_SOURCE.split(m.group(2), 1)
        values = [v.strip().strip("`\"'") for v in rest[0].rstrip("| ").split(",") if v.strip()]
        source = " ".join(rest[1].split()).strip("\"'\u201c\u201d ") if len(rest) > 1 else ""
        if not values:
            errors.append(f"line {i}: a closed set lists its values: {short(s, 50)}")
            continue
        closed.append({"name": _name(m.group(1)), "values": values, "source": source, "line": i})
    loose = []
    if n is not None:
        items, _ = parse_statements(text, n)
        loose = [it["id"] for it in items if not it["area"]]
    return {"areas": areas, "closed": closed, "closed_none": none, "errors": errors, "loose": loose}


def read_defs(repo, n, rev="HEAD"):
    """Areas and closed sets declared for stage n: those of the statement lists of stages 1..n.
    {"areas": [{"name","stage","ids"}] (an area named again in a later stage keeps its first stage and adds ids),
    "closed": [{"name","values","source","stage"}] (a later line of the same name replaces an earlier one),
    "closed_declared": bool, "errors": [...]}. Never raises."""
    areas, closed, errors, declared = {}, {}, [], False
    for k in range(1, int(n) + 1):
        try:
            text = show(repo, rev, statements_path(k))
            if text is None:
                continue
            d = parse_defs(text)
            items, _ = parse_statements(text, k)
        except Exception:  # noqa: BLE001
            continue
        errors += [f"stage {k} {e}" for e in d["errors"]]
        for name in d["areas"]:
            a = areas.setdefault(name, {"name": name, "stage": k, "ids": []})
            a["ids"] += [it["id"] for it in items if it["area"] == name]
        for x in d["closed"]:
            closed[x["name"]] = dict(x, stage=k)
        declared = declared or bool(d["closed"]) or d["closed_none"]
    return {"areas": list(areas.values()), "closed": list(closed.values()), "closed_declared": declared, "errors": errors}


def area_min():
    try:
        v = int(os.environ.get("DF_AREA_MIN", "") or AREA_MIN)
        return v if v > 0 else AREA_MIN
    except ValueError:
        return AREA_MIN


def verdict_table(text):
    """The area and closed-set lines of a verdict file: ({area: (checks, passed, new or None)}, {set: text})."""
    areas = {_name(m.group(1)): (int(m.group(2)), int(m.group(3)), int(m.group(4)) if m.group(4) else None) for m in V_AREA.finditer(text or "")}
    closed = {_name(m.group(1)): m.group(2).strip() for m in V_CLOSED.finditer(text or "")}
    return areas, closed


def table_form(repo, n, rev="HEAD"):
    """The lines a verdict of stage n carries, one per area and per closed set of stages 1..n, as a template."""
    d = read_defs(repo, n, rev)
    lines = [f"area: {a['name']} | checks 0 | passed 0 | new 0" for a in d["areas"]]
    lines += [f"closed: {x['name']} | ok" for x in d["closed"]]
    return lines, d


def table_facts(repo, n, body, rev="HEAD"):
    """(missing, warns, facts) of a verdict's table against the areas and closed sets declared for stages 1..n.
    missing: lines a PASS cannot go without (an area or closed set with no line, an area with no check, a closed set
    with a value outside it); warns: an area with fewer than DF_AREA_MIN checks, an area with a failing check, an
    area of an earlier stage with no check on the states new in stage n. Never raises."""
    missing, warns, facts = [], [], []
    try:
        d = read_defs(repo, n, rev)
        if not d["areas"] and not d["closed"]:
            return missing, warns, ["areas: none declared in the statement lists"]
        areas, closed = verdict_table(body)
        low = area_min()
        rows = []
        for a in d["areas"]:
            got = areas.get(a["name"])
            if got is None:
                missing.append(f"area '{a['name']}' has no line")
                continue
            checks, passed, new = got
            rows.append(f"{a['name']} {passed}/{checks}")
            if checks == 0:
                missing.append(f"area '{a['name']}' has no check")
            elif checks < low:
                warns.append(f"area '{a['name']}' has {checks} check(s): an area with few checks loses most by one miss; "
                             "give it a normal case, a refusal, an edge and a state kept before deepening a larger area")
            if passed < checks:
                warns.append(f"area '{a['name']}' passes {passed} of {checks}: its rate, not the total, is what one miss costs")
            if a["stage"] < int(n) and not new:
                warns.append(f"area '{a['name']}' (stage {a['stage']}) has no check on states that exist only since stage {n}: "
                             "an earlier rule is checked again where the new elements meet it, not only on the earlier cases")
        for x in d["closed"]:
            got = closed.get(x["name"])
            if got is None:
                missing.append(f"closed set '{x['name']}' has no line")
            elif not re.match(r"^ok\b", got, re.I):
                missing.append(f"closed set '{x['name']}' is not ok ({short(got, 40)})")
        if rows:
            facts.append("areas " + short("; ".join(rows), 200))
        if d["closed"]:
            facts.append(f"closed sets {len(d['closed'])}: {sum(1 for x in d['closed'] if re.match(r'^ok', closed.get(x['name'], ''), re.I))} ok")
    except Exception as e:  # noqa: BLE001
        facts.append(f"WARN areas not evaluated ({type(e).__name__})")
    return missing, warns, facts


# What a stage adds, what was seen of the closed sets, and the cross pass (earlier areas against the new elements).
#   new NAME: WHAT            (statement list of stage N >= 2) an operation, event, field, parameter or state the stage adds
#   new: none
#   seen SET | rev R | with NEW, ... | values V xK, ... | outside V, ...|none | CMD     (verification/stage-N/seen.md,
#                             written by the definition tool's seen command: the values a command read from the product)
#   cross AREA | meets: NEW = CHECK; ... | apart: NEW = REASON; ...                     (verification/stage-N/cross.md)
NEW_ANY = re.compile(r"^new\b", re.I)
NEW_LINE = re.compile(r"^new\s+([^:|]+?)\s*:\s*(\S.*?)\s*$", re.I)
NEW_NONE = re.compile(r"^new\s*:\s*none\s*(?:\|\s*(.*?))?\s*$", re.I)
NEW_FORM = ("new NAME: WHAT IT IS (one line per operation, event, field, parameter or state this stage adds) | "
            "new: none | source: WORDS OF THE SPECIFICATION")
SEEN_LINE = re.compile(r"^seen\s+([^|]+?)\s*\|\s*rev\s+([0-9a-f]{7,40})\s*\|\s*with\s+([^|]*?)\s*\|\s*values\s+([^|]*?)\s*\|\s*outside\s+([^|]*?)\s*\|", re.I)
CROSS_LINE = re.compile(r"^cross\s+([^|]+?)\s*\|(.*)$", re.I)
TODO = "TODO"


def seen_path(n):
    return f"verification/stage-{n}/seen.md"


def cross_path(n):
    return f"verification/stage-{n}/cross.md"


def parse_news(text):
    """{"news": [name, ...], "none": bool, "errors": [...]} of a statement list: the elements the stage adds."""
    news, errors, none, source = [], [], False, ""
    for i, line in enumerate((text or "").splitlines(), 1):
        s = line.strip().lstrip("﻿").strip()
        if not NEW_ANY.match(s):
            continue
        mn = NEW_NONE.match(s)
        if mn:
            none = True
            rest = LIMIT_SOURCE.split("|" + (mn.group(1) or ""), 1)
            source = " ".join(rest[1].split()).strip("\"'\u201c\u201d ") if len(rest) > 1 else ""
            continue
        m = NEW_LINE.match(s)
        if not m:
            errors.append(f"line {i}: not 'new NAME: WHAT IT IS': {short(s, 50)}")
            continue
        if _name(m.group(1)) not in news:
            news.append(_name(m.group(1)))
    return {"news": news, "none": none, "none_source": source, "errors": errors}


def none_source(source, n, what, spec=None):
    """Why a declaration that there is none of something (no new element in a stage, no named element on a page) is not
    taken, or None: it quotes the words of the specification that it rests on (three or more, as written there), so
    that another seat can read them against it. Where the specification cannot be read here only the words are asked."""
    try:
        if len((source or "").split()) < 3:
            return (f"{what} names no source: end it with '| source:' and the words of the specification of stage {n} "
                    f"that show it (what the stage changes, as written there)")
        spec = spec_text(n) if spec is None else spec
        if spec and _plain(source) not in _plain(spec):
            return f"the source of {what} is not in the specification of stages 1..{n}: quote the words as they are written"
    except Exception:  # noqa: BLE001
        return None
    return None


def read_news(repo, n, rev="HEAD"):
    """The elements stage n adds, as its own statement list declares them. Never raises."""
    try:
        return parse_news(show(repo, rev, statements_path(n)) or "")
    except Exception:  # noqa: BLE001
        return {"news": [], "none": False, "none_source": "", "errors": []}


def _names(text):
    return [_name(x) for x in re.split(r"[;,]", text or "") if _name(x) and _name(x) != "none"]


def parse_seen(text):
    """[{"set","rev","with": [...],"outside": [...]}] of the receipts the seen command wrote."""
    rows = []
    for line in (text or "").splitlines():
        m = SEEN_LINE.match(line.strip())
        if m:
            rows.append({"set": _name(m.group(1)), "rev": m.group(2), "with": _names(m.group(3)),
                         "outside": [x.strip() for x in m.group(5).split(",") if x.strip() and x.strip().lower() != "none"]})
    return rows


def parse_cross(text):
    """{area: {"meets": {new: check}, "apart": [new, ...], "apart_why": {new: reason}}} of a cross file."""
    rows = {}
    for line in (text or "").splitlines():
        m = CROSS_LINE.match(line.strip())
        if not m:
            continue
        row = rows.setdefault(_name(m.group(1)), {"meets": {}, "apart": [], "apart_why": {}})
        for part in m.group(2).split("|"):
            key, _, val = part.partition(":")
            if _name(key) == "meets":
                for item in re.split(r"[;,]", val):
                    new, _, check = item.partition("=")
                    if _name(new):
                        row["meets"][_name(new)] = check.strip()
            elif _name(key) == "apart":   # NEW = REASON: why the element cannot reach the rule (a bare NEW places it, no PASS takes it)
                for item in re.split(r"[;,]", val):
                    new, _, why = item.partition("=")
                    if _name(new) and _name(new) != "none":
                        row["apart"].append(_name(new))
                        row["apart_why"][_name(new)] = why.strip()
    return rows


CHANGE_LINE = re.compile(r"^change\s+([^|]+?)\s*\|\s*hunks\s+(\d+)\s*\|\s*touches\s*:\s*([^|]*?)\s*\|\s*case\s*:\s*(.*?)\s*$", re.I)


def parse_changes(text):
    """{file: {"hunks": K, "touches": [area, ...], "case": TEXT}} of the change lines of a cross file."""
    rows = {}
    for line in (text or "").splitlines():
        m = CHANGE_LINE.match(line.strip())
        if m:
            touches = _names(m.group(3)) or (["none"] if _name(m.group(3)) == "none" else [])   # 'none' is an answer, an empty field is not
            rows[m.group(1).strip()] = {"hunks": int(m.group(2)), "touches": touches, "case": m.group(4).strip()}
    return rows


def stage_changes(repo, n, rev):
    """The files of folder stage-(n-1) that folder stage-n holds changed at rev (tests apart): [{"file","hunks"}], and
    the number of files only stage-n has. ([], 0) when it cannot be read. Never raises."""
    try:
        r = subprocess.run(["git", "-C", repo, "diff", "-U0", "--no-renames", f"{rev}:stage-{int(n) - 1}", f"{rev}:stage-{n}"],
                           capture_output=True, text=True, errors="replace")
        if r.returncode not in (0, 1):
            return [], 0
        rows, new, cur, fresh = [], 0, None, False
        for line in r.stdout.splitlines():
            if line.startswith("diff --git "):
                name = line.split(" b/", 1)[-1]
                cur = None if name.startswith("tests/") or "/tests/" in name else {"file": name, "hunks": 0}
                fresh = False
            elif line.startswith("new file mode") and cur is not None:
                new += 1; cur = None
            elif line.startswith("deleted file mode"):
                cur = None
            elif line.startswith("@@") and cur is not None:
                if not cur["hunks"]:
                    rows.append(cur)
                cur["hunks"] += 1
        return rows, new
    except Exception:  # noqa: BLE001
        return [], 0


def test_names(repo, n, rev="HEAD"):
    """Names of the test functions in the tests folder of stage n at rev."""
    rc, o = git_try(repo, "grep", "-h", "-o", "-E", r"def +test\w*", rev, "--", f"stage-{n}/tests")
    return {l.split()[-1] for l in o.splitlines()} if rc == 0 else set()


def cross_state(repo, n, rev, tree="HEAD"):
    """What the cross pass of stage n holds for the READY rev: {"news", "closed": [{"name","stage","seen","with",
    "without","outside"}], "areas": [{"name","stage","meets","apart","unplaced","untested"}], "revs"}.
    rev: the READY commit; receipts made on the product revision its Ready line names count too."""
    news = read_news(repo, n, tree)["news"]
    d = read_defs(repo, n, tree)
    revs = [rev] if rev else []
    try:
        ready = [x for x in parse_plan(show(repo, rev, plan_path(n)) or "")["ready"] if x["stage"] == int(n)] if rev else []
        revs += [ready[-1]["rev"]] if ready else []
    except Exception:  # noqa: BLE001
        pass
    seen = [x for x in parse_seen(show(repo, tree, seen_path(n)) or "") if any(r.startswith(x["rev"]) for r in revs)]
    closed = []
    for x in d["closed"]:
        mine = [y for y in seen if y["set"] == x["name"]]
        withs = {w for y in mine for w in y["with"]}
        closed.append({"name": x["name"], "stage": x["stage"], "seen": len(mine), "with": [w for w in news if w in withs],
                       "without": [w for w in news if w not in withs],
                       "outside": sorted({v for y in mine for v in y["outside"]})})
    cross = parse_cross(show(repo, tree, cross_path(n)) or "")
    tests = test_names(repo, n, tree) if tree != "WORKTREE" else None
    if tests is None:
        tests = set()
        try:
            folder = os.path.join(repo, f"stage-{n}", "tests")
            for f in os.listdir(folder):
                if f.endswith(".py"):
                    with open(os.path.join(folder, f), encoding="utf-8", errors="replace") as fh:
                        tests |= set(re.findall(r"def +(test\w*)", fh.read()))
        except OSError:
            pass
    areas = []
    for a in d["areas"]:
        if a["stage"] >= int(n):
            continue
        row = cross.get(a["name"], {"meets": {}, "apart": [], "apart_why": {}})
        meets = {w: row["meets"][w] for w in news if w in row["meets"]}
        opened = [w for w in meets if cross_open(meets[w])]   # met and left without a test, with its reason: a PASS may carry a few
        untested = [w for w in meets if w not in opened
                    and re.split(r"[.:\s]+", meets[w].strip() or TODO)[-1] not in tests]
        apart = [w for w in news if w in row["apart"] and w not in row["meets"]]
        areas.append({"name": a["name"], "stage": a["stage"], "meets": meets, "apart": apart,
                      "bare": [w for w in apart if len(row["apart_why"].get(w, "").split()) < 3],   # apart with no reason
                      "unplaced": [w for w in news if w not in row["meets"] and w not in row["apart"]], "untested": untested,
                      "open": opened, "tested": len(meets) - len(opened) - len(untested)})
    files, fresh = stage_changes(repo, n, rev) if rev else ([], 0)
    lines = parse_changes(show(repo, tree, cross_path(n)) or "")
    known = {a["name"] for a in d["areas"]}
    changes = []
    for f in files:
        row = lines.get(f["file"])
        state = ("unread" if row is None else "stale" if row["hunks"] != f["hunks"] else
                 "unplaced" if not row["touches"] or any(t != "none" and t not in known for t in row["touches"]) else
                 "untested" if row["touches"] != ["none"] and re.split(r"[.:\s]+", row["case"] or TODO)[-1] not in tests else "ok")
        changes.append({"file": f["file"], "hunks": f["hunks"], "state": state, "had": row["hunks"] if row else None})
    touched = {t for f in files for t in (lines.get(f["file"]) or {}).get("touches", []) if t != "none"}
    for a in areas:
        a["touched"] = a["name"] in touched
    return {"news": news, "closed": closed, "areas": areas, "revs": revs, "changes": changes, "fresh": fresh}


# A PASS needs every meeting (earlier area x new element) tested, and every element under apart with its reason
# ('apart: NEW = REASON', three words or more). A meeting left without a test: 'NEW = open REASON' on the area's line;
# it is an open risk the verdict states. A PASS may leave at most DF_CROSS_OPEN_MAX of the meetings open (default 0: a
# test for every meeting; 0.5 lets half go open), never an area's every meeting: each earlier area keeps one tested meeting.
CROSS_OPEN = re.compile(r"^open\b[\s:(\-]*(.*?)\)?\s*$", re.I)
CROSS_OPEN_MAX = 0.0


def cross_open(check):
    """The reason of a meeting marked 'open REASON' (three words or more), or None."""
    m = CROSS_OPEN.match((check or "").strip())
    return m.group(1).strip() if m and len(m.group(1).split()) >= 3 else None


def cross_open_max():
    try:
        v = float(os.environ.get("DF_CROSS_OPEN_MAX", "") or CROSS_OPEN_MAX)
        return v if 0 <= v <= 1 else CROSS_OPEN_MAX
    except ValueError:
        return CROSS_OPEN_MAX


def cross_budget(st):
    """(meetings, open, allowed open) of a cross state: how many meetings a PASS may leave open with a reason."""
    met = sum(len(a["meets"]) for a in st["areas"])
    return met, sum(len(a["open"]) for a in st["areas"]), int(met * cross_open_max())


def cross_order(st):
    """The meetings still without a test, the likeliest to break first: [(area, new, why)]. First the areas a changed
    file of the earlier stage touches, then the areas with no tested meeting yet (no verdict goes without one), then
    the areas more new elements reach; inside an area, the order of its cross line (the seat's own order). Meetings
    marked open come after every one not yet looked at."""
    rows = []
    for i, a in enumerate(st["areas"]):
        why = ("a changed file touches this area" if a.get("touched") else
               "no tested meeting in this area yet" if a["meets"] and not a["tested"] else f"{len(a['meets'])} new element(s) reach this area")
        for j, w in enumerate(list(a["untested"]) + list(a["open"])):
            rows.append(((w in a["open"], not a.get("touched"), bool(a["tested"]), -len(a["meets"]), i, j), a["name"], w, why))
    return [(n, w, y) for _k, n, w, y in sorted(rows)]


def cross_facts(repo, n, rev, result="PASS"):
    """(missing, warns, facts) of the cross pass for the verdict of the READY rev. missing: what no verdict goes
    without (a closed set not seen on the revision, an earlier area with a new element not placed or with none of
    its meetings tested, a changed file of the earlier stage without its change line and case) and what a PASS
    cannot go without (a value outside a closed set, a meeting with no test of that name). Never raises."""
    missing, warns, facts = [], [], []
    try:
        if int(n) < 2:
            return missing, warns, facts
        st = cross_state(repo, n, rev)
        if not st["news"]:
            nw = read_news(repo, n)
            if nw["none"]:   # nothing new is a claim about the specification: it quotes it
                why = none_source(nw["none_source"], n, "'new: none'")
                if why:
                    missing.append(f"the statement list of stage {n}: {why}")
                return missing, warns, [f"cross pass: the statement list of stage {n} says new: none ({short(nw['none_source'], 80) or 'no source'})"]
            items, _e = read_statements(repo, n)
            if items and not stage_carried(repo, n)["older"]:
                missing.append(f"the statement list of stage {n} declares no new element ({NEW_FORM})")
            return missing, warns, [f"cross pass: the statement list of stage {n} declares no new element"
                                    + (" (stage opened before the tools in use asked for them)" if items and not missing else "")]
        for x in st["closed"]:
            if not x["seen"]:
                missing.append(f"closed set '{x['name']}' was not seen on this revision")
            elif x["outside"] and result == "PASS":
                missing.append(f"closed set '{x['name']}' shows {short(', '.join(x['outside']), 40)} outside it")
            elif x["without"]:
                warns.append(f"closed set '{x['name']}' never seen with: {short(', '.join(x['without']), 90)} (see it in a state "
                             "that holds them, or it is not known what they do to it)")
        for a in st["areas"]:
            if a["unplaced"]:
                missing.append(f"area '{a['name']}': {short(', '.join(a['unplaced']), 60)} neither meets it nor is apart")
            elif a["meets"] and not a["tested"]:
                missing.append(f"area '{a['name']}': no test named for its meeting with {short(', '.join(a['untested'] + a['open']), 60)}"
                               " (any verdict needs one tested meeting per area: the likeliest to break first)")
            elif a["untested"] and result == "PASS":
                missing.append(f"area '{a['name']}': no test named for its meeting with {short(', '.join(a['untested']), 60)}"
                               " (a PASS needs each meeting tested" + (", or left as 'NEW = open REASON')" if cross_open_max() > 0 else ")"))
            elif a["untested"]:
                warns.append(f"area '{a['name']}' meets {short(', '.join(a['untested']), 60)} with no test yet: an open risk of the verdict")
            if a["bare"] and result == "PASS":
                missing.append(f"area '{a['name']}': {short(', '.join(a['bare']), 60)} apart with no reason (a PASS takes 'apart: NEW = REASON', "
                               "three words or more: why the element cannot reach the rule)")
            elif a["bare"]:
                warns.append(f"area '{a['name']}': {short(', '.join(a['bare']), 60)} apart with no reason (a PASS needs one)")
        for x in st["changes"]:
            if x["state"] != "ok":
                missing.append(f"changed file {x['file']}: " + {"unread": "no change line", "stale": f"its change line says hunks {x['had']}, the revision has {x['hunks']}",
                               "unplaced": "touches names no area of the lists (or none)", "untested": "case names no test"}[x["state"]])
        if st["changes"]:
            facts.append(f"changes: {len(st['changes'])} file(s) of stage {int(n) - 1} changed in stage {n}, {st['fresh']} added")
        met, opened, allowed = cross_budget(st)
        if opened > allowed and result == "PASS":
            missing.append(f"{opened} of {met} meetings left open, and a PASS may leave {allowed} (DF_CROSS_OPEN_MAX {cross_open_max():g}): "
                           f"test the likeliest to break first (the definition tool's cross command orders them)")
        elif opened:
            names = [f"{n_} x {w}" for n_, w, _y in cross_order(st) if any(a["name"] == n_ and w in a["open"] for a in st["areas"])]
            warns.insert(0, f"{result} with {opened} of {met} meetings open (met, not tested): {short('; '.join(names), 120)}: "
                            "each is an open risk of the stage, to be told in the verdict's message")
        facts.append(f"cross pass: {len(st['news'])} new element(s); closed sets seen {sum(1 for x in st['closed'] if x['seen'])}/{len(st['closed'])}; "
                     f"earlier areas {len(st['areas'])}, meetings {met}, untested {sum(len(a['untested']) for a in st['areas'])}"
                     + (f", open {opened} (a PASS may leave {allowed})" if met else ""))
    except Exception as e:  # noqa: BLE001
        facts.append(f"WARN cross pass not evaluated ({type(e).__name__})")
    return missing, warns, facts


# Declared limits: lines of the statement list, written by the seat that writes it.
#   limit resource NAME: VALUE          what the product is given when judged (cpu: a number of CPUs; memory: 512m, 4g)
#   limit time NAME: SECONDS [| METHOD PATH, ...]   a stated time; with routes, the time of those requests only
#   limit bound NAME: COUNT             a stated count at its upper bound (the name "concurrent": requests in flight)
#   limits: none                        the specification states no limit
LIMIT_ANY = re.compile(r"^limits?\b", re.I)
LIMIT_LINE = re.compile(r"^limit\s+(resource|time|bound)\s+([^:|]+?)\s*:\s*([^|]+?)\s*(?:\|\s*(.*?))?\s*$", re.I)
LIMIT_NONE = re.compile(r"^limits:\s*none\s*$", re.I)
LIMIT_FORM = ("limit resource NAME: VALUE | limit time NAME: SECONDS [| METHOD PATH, ...] | "
              "limit bound NAME: COUNT | source: WORDS OF THE SPECIFICATION | limits: none")
LIMIT_SOURCE = re.compile(r"(?:^|\|)\s*source:\s*", re.I)


def parse_limits(text):
    """(rows, errors, none). rows: [{"kind","name","value","routes","source"}]; none: the list says 'limits: none'.
    source: the words after '| source:' (always the last field of the line), the specification's own words."""
    rows, errors, none = [], [], False
    for i, line in enumerate((text or "").splitlines(), 1):
        s = line.strip().lstrip("﻿").strip()
        if not LIMIT_ANY.match(s):
            continue
        if LIMIT_NONE.match(s):
            none = True
            continue
        m = LIMIT_LINE.match(s)
        if not m:
            errors.append(f"line {i}: not '{LIMIT_FORM}': {short(s, 50)}")
            continue
        kind, name, raw = m.group(1).lower(), " ".join(m.group(2).lower().split()), m.group(3).strip()
        rest = LIMIT_SOURCE.split(m.group(4) or "", 1)
        source = " ".join(rest[1].split()).strip("\"'“” ") if len(rest) > 1 else ""
        routes = [tuple(r.split(None, 1)) for r in rest[0].replace("|", ",").split(",") if r.strip()]
        value = raw
        try:
            if kind == "time":
                value = float(raw.split()[0])
            elif kind == "bound":
                value = int(raw.replace(",", "").split()[0])
            elif name == "cpu":
                value = float(raw.split()[0])
            if kind != "resource" and value <= 0:
                raise ValueError
        except (ValueError, IndexError):
            errors.append(f"line {i}: the value of a {kind} is a number above 0: {short(s, 50)}")
            continue
        if kind == "resource" and name == "memory" and not re.match(r"^\d+(\.\d+)?[kmg]?b?$", raw.lower()):
            errors.append(f"line {i}: memory is a size such as 512m or 4g: {short(s, 50)}")
            continue
        if any(len(r) != 2 for r in routes):
            errors.append(f"line {i}: a route is 'METHOD PATH': {short(s, 50)}")
            continue
        rows.append({"kind": kind, "name": name, "value": value, "routes": [(a.upper(), b.strip()) for a, b in routes],
                     "source": source, "line": i})
    return rows, errors, none


def spec_text(n):
    """The specification text of stages 1..n as the specification tool finds it (DF_PACKAGE, DF_TRACK,
    DF_SPEC_PATTERNS), or None when it cannot be read here. Never raises."""
    import glob
    try:
        pkg, track = os.environ.get("DF_PACKAGE", ""), os.environ.get("DF_TRACK", "")
        if not pkg or not track:
            return None
        base = os.path.join(pkg, "challenges", track)
        pats = [p.strip() for p in os.environ.get("DF_SPEC_PATTERNS", "").split(":") if p.strip()] or ["spec/stage-{n}.*"]
        parts = []
        for k in range(1, int(n) + 1):
            for pat in pats:
                for f in sorted(glob.glob(os.path.join(base, pat.replace("{n}", str(k))))):
                    raw = open(f, "rb").read()
                    if b"\0" not in raw[:8192]:
                        parts.append(raw.decode("utf-8", "replace"))
        return "\n".join(parts) if parts else None
    except Exception:  # noqa: BLE001
        return None


def _plain(text):
    """Words of a text without markup or punctuation, for finding a quote in the specification."""
    return " ".join(re.sub(r"[^\w.%/:+-]+", " ", (text or "").lower()).split())


def limit_sources(rows, n, spec=None):
    """(errors, warnings) on where the declared bounds of a statement list come from: every `limit bound` line ends
    with `| source:` and the specification's own words; when the specification can be read here (spec, or
    spec_text(n)) those words must be in it, and a count the words do not show is a warning. Never raises."""
    errors, warns = [], []
    try:
        bounds = [x for x in rows if x["kind"] == "bound"]
        if not bounds:
            return errors, warns
        spec = spec_text(n) if spec is None else spec
        flat = _plain(spec) if spec else None
        unchecked = False
        for x in bounds:
            src = x.get("source") or ""
            if len(src.split()) < 2:
                errors.append(f"line {x['line']}: limit bound {x['name']} names no source: end the line with "
                              f"'| source:' and the words of the specification that state the count, as written there")
                continue
            if flat is None:
                unchecked = True
                continue
            if _plain(src) not in flat:
                errors.append(f"line {x['line']}: the source of limit bound {x['name']} is not in the specification of "
                              f"stages 1..{n}: quote the words that state the count as they are written; a count the "
                              f"specification does not state is not declared")
            elif f"{x['value']}" not in re.sub(r"(?<=\d)[,  ](?=\d{3}\b)", "", src):
                warns.append(f"limits: the source of limit bound {x['name']} does not show the count {x['value']}: check the line it quotes")
        if unchecked:
            warns.append("limits: the specification cannot be read here, so the sources of the bounds were not compared with it")
    except Exception as e:  # noqa: BLE001
        warns.append(f"limits: sources not evaluated ({type(e).__name__})")
    return errors, warns


def read_limits(repo, n, rev="HEAD"):
    """The limits declared for stage n: those of the statement lists of stages 1..n, a later line replacing an earlier
    one of the same kind and name. {"rows": [...], "none": bool, "declared": bool, "errors": [...]}; never raises."""
    rows, errors, none, declared, lists = {}, [], False, False, 0
    for k in range(1, int(n) + 1):
        try:
            text = show(repo, rev, statements_path(k))
        except Exception:  # noqa: BLE001
            text = None
        if text is None:
            continue
        lists += 1
        got, bad, nn = parse_limits(text)
        errors += [f"stage {k} {e}" for e in bad]
        if got:
            none, declared = False, True
            for x in got:
                rows[(x["kind"], x["name"])] = dict(x, stage=k)
        elif nn:
            declared = True
            none = not rows
    return {"rows": list(rows.values()), "none": none and not rows, "declared": declared, "errors": errors, "lists": lists}


def closed_sources(rows, n, spec=None):
    """(errors, warnings) on where the closed sets of a statement list come from: as limit_sources, for the
    `closed NAME: ...` lines (the specification's own words that close the set). Never raises."""
    errors, warns = [], []
    try:
        if not rows:
            return errors, warns
        spec = spec_text(n) if spec is None else spec
        flat = _plain(spec) if spec else None
        for x in rows:
            src = x.get("source") or ""
            if len(src.split()) < 2:
                errors.append(f"line {x['line']}: closed set {x['name']} names no source: end the line with "
                              f"'| source:' and the words of the specification that close the set, as written there")
            elif flat is not None and _plain(src) not in flat:
                errors.append(f"line {x['line']}: the source of closed set {x['name']} is not in the specification of "
                              f"stages 1..{n}: quote the words that close the set as they are written")
        if flat is None:
            warns.append("closed sets: the specification cannot be read here, so their sources were not compared with it")
    except Exception as e:  # noqa: BLE001
        warns.append(f"closed sets: sources not evaluated ({type(e).__name__})")
    return errors, warns


def limit_fact(repo, n, rev, declared=None):
    """(state, text) of the limit run of rev for the gates: state is one of none (no limit stated), undeclared,
    nolist (no statement list at all), missing, pass, thin (a pass with a warning: a worst time over the margin and
    within its limit), busy, fail. Never raises."""
    try:
        d = declared or read_limits(repo, n)
        if d["none"]:
            return "none", "no limit stated"
        if not d["declared"]:   # without any statement list nothing was defined: the gates say so, they do not stop on it
            return ("undeclared", "not declared") if d.get("lists") else ("nolist", "not declared (no statement list)")
        r = read_receipt(repo, "limit", rev)
        if not r:
            return "missing", "not run"
        res = str(r.get("result", "")).strip() or "unknown"
        text = f"{res}" + (f" worst {r.get('worst')}" if r.get("worst") else "") + (f" at {r.get('at')}" if r.get("at") else "")
        if res in ("pass", "thin") and r.get("served") != "limits":
            return "fail", text + " (not served under the declared resources)"
        return (res if res in ("pass", "thin", "busy") else "fail"), text
    except Exception as e:  # noqa: BLE001
        return "busy", f"not read ({type(e).__name__})"


# The limit exception: a stage is never held open by a stated limit alone. A run that is over a limit or short of a
# bound stops READY and PASS; once part of the stage's time has gone (DF_LIMIT_EXCEPT_SHARE of the time from the STAGE
# commit to Stage ends, 0.5) or the BLOCKs are counted out, the lead may record in the Readings section of the
# status file "Limit exception: stage N rev R | what fails", R being the revision with the fewest limit failures;
# the gates then let that revision through and say so in the Ready line and their facts.
LIMIT_EXCEPT_SHARE = 0.5


def limit_except_share():
    try:
        v = float(os.environ.get("DF_LIMIT_EXCEPT_SHARE", "") or LIMIT_EXCEPT_SHARE)
        return v if 0 < v <= 1 else LIMIT_EXCEPT_SHARE
    except ValueError:
        return LIMIT_EXCEPT_SHARE


def limit_failures(repo, rev):
    """(count, text) of the limit run of rev: 0 for a pass or a thin run, the number of failing limits (times over,
    bounds or times unreached) for a failing one, 99 for a run that did not finish; (None, text) without a judged run."""
    r = read_receipt(repo, "limit", rev)
    if not r:
        return None, "not run"
    res = str(r.get("result", "")).strip()
    text = res + (f" worst {r.get('worst')}" if r.get("worst") else "")
    if res in ("pass", "thin"):
        return 0, text
    if res in ("over", "unreached"):
        try:
            k = int(r.get("failures") or 1)
        except (TypeError, ValueError):
            k = 1
        return max(1, k), text + (f" ({'; '.join(r['failed'][:3])})" if isinstance(r.get("failed"), list) and r["failed"] else "")
    if res == "error":
        return 99, "the run did not finish"
    return None, text or "not judged"


def limit_least(repo, n, rev="HEAD"):
    """The revision of stage n (since its STAGE commit) with the fewest limit failures among those with a judged
    limit run, the most recent on a tie: {"rev", "failures", "text"}, or None. Never raises."""
    try:
        sc = stage_commit(repo, n, rev)
        d = os.path.dirname(receipt_path(repo, "limit", "x") or "")
        if not sc or not os.path.isdir(d):
            return None
        have = {f[:-5] for f in os.listdir(d) if f.endswith(".json")}
        rc, o = git_try(repo, "rev-list", f"{sc[0]}..{rev}")
        best = None
        for h in o.split() if rc == 0 else []:   # newest first: a strictly lower count displaces a newer one
            if h not in have:
                continue
            k, text = limit_failures(repo, h)
            if k is not None and (best is None or k < best["failures"]):
                best = {"rev": h, "failures": k, "text": text}
        return best
    except Exception:  # noqa: BLE001
        return None


def limit_except_from(repo, n, rev="HEAD"):
    """Epoch from which a limit exception of stage n is accepted, or None when the stage has no end time."""
    sc, se = stage_commit(repo, n, rev), stage_ends(repo, n, rev)
    if not sc or se is None:
        return None
    return sc[1] + max(0.0, se - sc[1]) * limit_except_share()


def limit_excepted(repo, n, rev, hrev="HEAD"):
    """Whether the status file excepts rev from the stated limits: {"ok", "text", "hint", "least", "from"}.
    ok needs a line "Limit exception: stage n rev E" in the Readings section (the whole file when it has none), E
    carrying the same stage-n/ as rev and no more limit failures than the revision with the fewest, and the line
    committed once DF_LIMIT_EXCEPT_SHARE of the stage's time had gone or the BLOCKs were counted out (with no end
    time recorded for the stage there is no clock to hold it to). hint: what the lead may record, and from when.
    Never raises: on a fault ok is False and the hint says so."""
    out_ = {"ok": False, "text": "", "hint": "", "least": None, "from": None}
    try:
        least = limit_least(repo, n, hrev)
        frm = limit_except_from(repo, n, hrev)
        out_.update(least=least, **{"from": frm})
        if least is None:
            out_["hint"] = f"no revision of stage {n} has a judged limit run yet"
            return out_
        blocks = counted_blocks(repo, n, hrev)
        when = (f"from {iso(frm)} ({limit_except_share():g} of the stage's time)" if frm is not None else "at any time (the stage has no end time recorded)")
        line = f"Limit exception: stage {n} rev {least['rev'][:12]} | {short(least['text'], 80)}"
        out_["hint"] = (f"a stated limit never holds a stage open alone: {when}, or from the {MAX_BLOCKS}th counted BLOCK, the lead may record "
                        f"in the Readings section of STATUS.md the line '{line}' (the revision with the fewest limit failures, "
                        f"{least['failures']}) and commit it; the READY of that revision then goes on with the exception stated")
        status = show(repo, hrev, "STATUS.md") or ""
        sec = readings_section(status)
        mine = stage_tree(repo, rev, n)
        for m in re.finditer(r"^[\s>*\-]*(Limit exception: stage %d rev ([0-9a-f]{7,40}))\b" % int(n), status if sec is None else sec, re.M):
            rc, full = git_try(repo, "rev-parse", "--verify", "-q", f"{m.group(2)}^{{commit}}")
            e = full.strip() if rc == 0 else None
            if not e:
                out_["text"] = f"the exception names {m.group(2)[:12]}, which is not a revision"
                continue
            if e != rev and (mine is None or stage_tree(repo, e, n) != mine):
                out_["text"] = f"the exception names {e[:12]}, whose stage-{n}/ is not that of {rev[:12]}"
                continue
            k, _t = limit_failures(repo, e)
            if k is None:
                k, _t = limit_failures(repo, rev)
            if k is None or k > least["failures"]:
                out_["text"] = (f"the exception names {e[:12]} ({'no judged limit run' if k is None else f'{k} limit failures'}), "
                                f"not the revision with the fewest, {least['rev'][:12]} ({least['failures']})")
                continue
            rc, o = git_try(repo, "log", "-1", "--format=%ct", "-S", m.group(1), hrev, "--", "STATUS.md")
            t = int(o.strip()) if rc == 0 and o.strip().isdigit() else now()
            if frm is not None and t < frm and blocks < MAX_BLOCKS:
                out_["text"] = f"the exception was recorded at {iso(t)}, before {iso(frm)} and with blocks counted {blocks}/{MAX_BLOCKS}"
                continue
            out_.update(ok=True, text=f"limit exception recorded for {e[:12]} ({short(_t, 60)})"
                        + ("" if frm is not None else "; no end time recorded for the stage"))
            return out_
        return out_
    except Exception as e:  # noqa: BLE001
        out_["hint"] = f"limit exception not evaluated ({type(e).__name__})"
        return out_


# A stage opened before the tools in use were installed: its lists were written when the gates asked for less (no
# declared limit, no area, closed set or new element). Two recorded ways bring it up to date, and the gates name both:
# the verifier adds the missing lines to its list (the definition tool's update command prints them), or the lead
# records in the Readings section of the status file "Carried: stage N | what its lists lack". The line is taken only
# for a stage whose STAGE commit is older than the last change of the gate tools in the repository; the next stage
# declares everything again. A carried stage is marked: its Ready line and its gates say "limit not declared (carried stage)".
CARRIED = r"^[\s>*\-]*(Carried: stage %d)\b\s*\|?\s*(.*?)\s*$"
CARRY_TOOLS = ("tools/dfgate", "tools/_dflib.py", "tools/dfdefine", "tools/dflimit")


def tools_since(repo, rev="HEAD"):
    """Epoch of the last commit that changed the gate tools held in the repository, or None when it holds none."""
    rc, o = git_try(repo, "log", "-1", "--format=%ct", rev, "--", *CARRY_TOOLS)
    return int(o.strip()) if rc == 0 and o.strip().isdigit() else None


def stage_carried(repo, n, rev="HEAD"):
    """{"older": the stage was opened before the tools in use were installed, "ok": and the lead recorded it as
    carried, "text", "hint": what to do when it is older and not recorded}. Never raises."""
    out_ = {"older": False, "ok": False, "text": "", "hint": ""}
    try:
        sc, ts = stage_commit(repo, n, rev), tools_since(repo, rev)
        status = show(repo, rev, "STATUS.md") or ""
        sec = readings_section(status)
        m = re.search(CARRIED % int(n), status if sec is None else sec, re.M)
        if not sc or ts is None or sc[1] >= ts:
            if m:
                out_["text"] = (f"'Carried: stage {n}' not taken: the stage was opened at {iso(sc[1]) if sc else 'no STAGE commit'}, "
                                f"with the tools in use already installed ({iso(ts) if ts else 'no tools in the repository'})")
            return out_
        out_["older"] = True
        line = f"Carried: stage {n} | <what its lists lack: limits, areas, closed sets, new elements>"
        out_["hint"] = (f"stage {n} was opened ({iso(sc[1])}) before the tools in use were installed ({iso(ts)}): either the verifier "
                        f"brings its list up to date (dfdefine update {n} prints the lines it lacks; the list only grows, so adding them is "
                        f"allowed) or the lead records in the Readings section of STATUS.md '{line}' and commits it: the gates then go "
                        f"on and mark the READY and the verdict as carried")
        if m and len(m.group(2).split()) >= 2:
            out_.update(ok=True, text=f"stage {n} carried: opened before the tools in use ({short(m.group(2), 80)})")
        elif m:
            out_["text"] = f"'Carried: stage {n}' says nothing after the bar: name what its lists lack"
        return out_
    except Exception as e:  # noqa: BLE001
        out_["text"] = f"carried stage not evaluated ({type(e).__name__})"
        return out_


LIMIT_QUIET_MIN = 10  # default of DF_LIMIT_QUIET_MIN: minutes one more limit reading needs before a close


def limit_quiet_min():
    return _env_min("DF_LIMIT_QUIET_MIN", LIMIT_QUIET_MIN)


def iso_epoch(text):
    """Epoch of an ISO time as the tools write it, or None."""
    m = re.search(_ISO, str(text or ""))
    return _utc_epoch(m.group(1), m.group(2), m.group(3)) if m else None


def read_statements(repo, n, rev="HEAD"):
    """(items, errors) of the statement list of stage n at rev; items is None when the list is not there."""
    text = show(repo, rev, statements_path(n))
    if text is None:
        return None, []
    return parse_statements(text, n)


def readings_section(status_text):
    """Text of the '## Readings' section of the status file, or None when it has no such section."""
    lines, on, seen = [], False, False
    for l in (status_text or "").splitlines():
        if l.startswith("## "):
            on = l[3:].strip().lower() == "readings"
            seen = seen or on
            continue
        if on:
            lines.append(l)
    return "\n".join(lines) if seen else None


def has_reading(status_text, sid):
    """An id has a reading when it appears as a whole word in the '## Readings' section of the status file (in the
    whole file when it has no such section): a mention among risks or lessons is not a reading."""
    sec = readings_section(status_text)
    return bool(re.search(r"(?<![\w.\-])" + re.escape(sid) + r"(?!\d)", (status_text if sec is None else sec) or ""))


def last_readings(status_text, limit=3):
    """Last non-empty lines of the '## Readings' section of the status file."""
    lines, on = [], False
    for l in (status_text or "").splitlines():
        if l.startswith("## "):
            on = l[3:].strip().lower() == "readings"
            continue
        if on and l.strip():
            lines.append(l.strip())
    return lines[-limit:]


def parse_plan(text):
    """Plan of a stage as a dict: sections {lower title: [lines]}, where {id: text}, assumptions {id: text},
    defined (dict stage/at/how/statements/evaluation of the first Defined line, or None),
    ready [{"stage","rev","rest"}], answers [ids of the last Answers line], selftest [{"id","cmd","rc"}]."""
    sections, cur = {}, None
    where, assumptions, defined, ready, answers, selftest = {}, {}, None, [], [], []
    for line in (text or "").splitlines():
        if line.startswith("## "):
            cur = line[3:].strip().lower()
            sections.setdefault(cur, [])
            continue
        if cur is not None:
            sections[cur].append(line)
        m = WHERE.match(line)
        if m and cur == "statements" and (m.group(2) or not where.get(m.group(1))):
            where[m.group(1)] = m.group(2)  # an empty repeat of an id never hides a filled line
        m = ASSUMPTION.match(line)
        if m:
            assumptions[m.group(1)] = m.group(2)
        m = DEFINED.match(line.strip())
        if m and defined is None:
            defined = {"stage": int(m.group(1)), "at": m.group(2), "how": m.group(3),
                       "statements": m.group(4), "evaluation": m.group(5)}
        m = READY_LINE.match(line.strip())
        if m:
            ready.append({"stage": int(m.group(1)), "rev": m.group(2), "rest": m.group(3).strip()})
        if line.strip().startswith("Answers:"):
            answers = line.split(":", 1)[1].replace(",", " ").split()
        m = SELFTEST.match(line)
        if m and cur == "self test":
            selftest.append({"id": m.group(1), "cmd": m.group(2), "rc": int(m.group(3))})
    return {"sections": sections, "where": where, "assumptions": assumptions, "defined": defined,
            "ready": ready, "answers": answers, "selftest": selftest}


def plan_design(plan):
    """The written lines of the plan's Design section (comments and blank lines left out): [] when there is none."""
    lines = ((plan or {}).get("sections") or {}).get("design") or []
    text = re.sub(r"<!--.*?-->", "", "\n".join(lines), flags=re.S)
    return [l for l in text.splitlines() if l.strip()]


def read_plan(repo, n, rev="HEAD"):
    """parse_plan() of plan/stage-n.md at rev ('WORKTREE' for the working tree), or None when it is not there."""
    text = show(repo, rev, plan_path(n))
    return None if text is None else parse_plan(text)


def plan_defined(text, n):
    """True when the plan text carries the line 'Defined: stage n' (written by the gate tool)."""
    return bool(re.search(rf"^Defined: stage {int(n)}\b", text or "", re.M))


def plan_append(text, title, line):
    """Plan text with line added as the last line of section '## title' (the section is created when missing)."""
    lines = (text or "").splitlines()
    start = next((i for i, l in enumerate(lines) if l.startswith("## ") and l[3:].strip().lower() == title.lower()), None)
    if start is None:
        return "\n".join(lines + [f"## {title}", line]) + "\n"
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
    while end > start + 1 and not lines[end - 1].strip():
        end -= 1
    return "\n".join(lines[:end] + [line] + lines[end:]) + "\n"


def stage_commit(repo, n, rev="HEAD"):
    """(full hash, committer epoch) of the first commit whose subject is 'STAGE stage n', or None."""
    rc, o = git_try(repo, "log", "--reverse", "--format=%H %ct %s", f"--grep=^STAGE stage {int(n)}$", rev)
    for l in o.splitlines() if rc == 0 else []:
        h, ct, subj = l.split(" ", 2)
        if subj.strip() == f"STAGE stage {int(n)}":
            return h, int(ct)
    return None


def open_stage(repo, rev="HEAD"):
    """Number of the newest stage with a 'STAGE stage N' commit that the status file does not record as closed, or None."""
    rc, o = git_try(repo, "log", "--format=%s", "--grep=^STAGE stage [0-9][0-9]*$", rev)
    nums = [int(m.group(1)) for m in (re.match(r"^STAGE stage (\d+)$", l.strip()) for l in o.splitlines()) if m] if rc == 0 else []
    if not nums:
        return None
    n = max(nums)
    return None if n in closed_stages(repo, rev) else n


def define_box(repo, n, rev="HEAD", at=None):
    """Define box of stage n: {"minutes", "declared", "start", "stage_rev", "ends", "left", "expired"}.
    It starts at the STAGE commit and lasts the minutes of 'Define box: stage n, M min' in the status file
    (10 when the line is missing). Without a STAGE commit the box counts as expired (start/ends/left are None)."""
    status = show(repo, rev, "STATUS.md") or ""
    m = re.search(rf"^[\s>*\-]*Define box: stage {int(n)}\b[^\n\d]*(\d+)\s*min", status, re.M)
    minutes = int(m.group(1)) if m else DEFAULT_BOX_MIN
    box = {"minutes": minutes, "declared": bool(m), "start": None, "stage_rev": None, "ends": None,
           "left": None, "expired": True}
    sc = stage_commit(repo, n, rev)
    if sc:
        t = now() if at is None else at
        box.update(stage_rev=sc[0], start=sc[1], ends=sc[1] + 60 * minutes, left=sc[1] + 60 * minutes - t)
        box["expired"] = box["left"] <= 0
    return box


def run_ends(repo, rev="HEAD"):
    """Epoch of 'Run ends: <ISO-8601 UTC>' in the status file, or None."""
    import calendar, time
    m = re.search(r"^[\s>*\-]*Run ends:\s*(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2})(?::(\d{2}))?", show(repo, rev, "STATUS.md") or "", re.M)
    if not m:
        return None
    try:
        return calendar.timegm(time.strptime(f"{m.group(1)} {m.group(2)}:{m.group(3) or '00'}", "%Y-%m-%d %H:%M:%S"))
    except ValueError:
        return None


def _utc_epoch(day, hm, sec=None):
    import calendar, time
    try:
        return calendar.timegm(time.strptime(f"{day} {hm}:{sec or '00'}", "%Y-%m-%d %H:%M:%S"))
    except ValueError:
        return None


def package_stages():
    """Number of stages of the package track (DF_PACKAGE, DF_TRACK, DF_SPEC_PATTERNS): stages 1..K all have a
    specification file. None when the package is not named or has no stage 1."""
    import glob
    pkg, track = os.environ.get("DF_PACKAGE", ""), os.environ.get("DF_TRACK", "")
    if not pkg or not track:
        return None
    base = os.path.join(pkg, "challenges", track)
    pats = [p.strip() for p in os.environ.get("DF_SPEC_PATTERNS", "").split(":") if p.strip()] or ["spec/stage-{n}.*"]
    k = 0
    while k < 99 and any(os.path.isfile(f) for p in pats for f in glob.glob(os.path.join(base, p.replace("{n}", str(k + 1))))):
        k += 1
    return k or None


def stage_count(repo, rev="HEAD"):
    """Stages of the run: 'Stages: K' in the status file, else the package's count, else None."""
    m = re.search(r"^[\s>*\-]*Stages:\s*(\d+)", show(repo, rev, "STATUS.md") or "", re.M)
    return int(m.group(1)) if m else package_stages()


WEIGHTS = re.compile(r"^[\s>*\-]*Stage weights:\s*([^\n]*)$", re.M)


def parse_weights(text):
    """Weights of a 'Stage weights: w1, w2, ...' line (positive numbers, one per stage, in stage order), or None
    when there is no such line or it is not a list of positive numbers."""
    m = WEIGHTS.search(text or "")
    if not m:
        return None
    parts = [x for x in re.split(r"[,;\s]+", m.group(1).strip().rstrip(".")) if x]
    try:
        ws = [float(x) for x in parts]
    except ValueError:
        return None
    return ws if ws and all(w > 0 and w < float("inf") for w in ws) else None


def stage_weights(repo, rev="HEAD"):
    """Weights of the 'Stage weights:' line of the status file, or None."""
    return parse_weights(show(repo, rev, "STATUS.md"))


def stage_budget(start, ends, stages, n, weights=None):
    """End of stage n's share of the time left. Equal shares: start + (ends - start) / (stages - n + 1). With one
    weight per stage, the share is w_n over the sum of w_n..w_stages (a list of another length is ignored: equal
    shares). None without the data."""
    if start is None or ends is None or not stages or n > stages:
        return None
    if weights and len(weights) == stages:
        rest = weights[n - 1:stages]
        return start + (ends - start) * rest[0] / sum(rest)
    return start + (ends - start) / (stages - n + 1)


def stage_ends(repo, n, rev="HEAD"):
    """Epoch of 'Stage ends: stage n at <ISO UTC>' in the status file. Without the line: the share of the time from
    the STAGE commit to Run ends (stage_budget), when the stage count is known. None otherwise."""
    status = show(repo, rev, "STATUS.md") or ""
    m = re.search(r"^[\s>*\-]*Stage ends: stage %d at (\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2})(?::(\d{2}))?" % int(n), status, re.M)
    if m:
        return _utc_epoch(m.group(1), m.group(2), m.group(3))
    sc = stage_commit(repo, n, rev)
    return stage_budget(sc[1] if sc else None, run_ends(repo, rev), stage_count(repo, rev), int(n), parse_weights(status))


# ---------------------------------------------------------------- stage measure and the cycle tool's places and work
_ISO = r"(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2})(?::(\d{2}))?"


def stage_measure(repo, n, rev="HEAD"):
    """Whether stage n has a measure: the evaluation note's 'measure: yes|no' line, else a quality run recorded in
    the plan's latest Ready line. None when nothing says."""
    note = show(repo, rev, evaluation_path(n)) or ""
    m = re.search(r"^[\s>*\-]*measure:\s*(yes|no)\b", note, re.M | re.I)
    if m:
        return m.group(1).lower() == "yes"
    lines = [x for x in (read_plan(repo, n, rev) or {}).get("ready", []) if x["stage"] == int(n)]
    q = re.search(r"\|\s*quality (.*?)(?:\||$)", lines[-1]["rest"]) if lines else None
    return (not q.group(1).strip().startswith("not run")) if q else None


def _env_num(name, default):
    try:
        v = float(os.environ.get(name, "") or default)
        return v if v > 0 else default
    except ValueError:
        return default


def cycle_places(repo, n):
    """The state folders of the cycle tool for stage n: the repository's own (git dir df/cycle/stage-n) and every
    copy the cycle tool registered for stage n (df/cycle/places-stage-n.json)."""
    rc, g = git_try(repo, "rev-parse", "--absolute-git-dir")
    if rc != 0:
        return []
    base = os.path.join(g.strip(), "df", "cycle")
    out = [os.path.join(base, f"stage-{int(n)}")]
    try:
        with open(os.path.join(base, f"places-stage-{int(n)}.json"), encoding="utf-8") as f:
            out += [p for p in json.load(f) if isinstance(p, str)]
    except (OSError, ValueError):
        pass
    seen, res = set(), []
    for p in out:
        if p not in seen and os.path.isdir(p):
            seen.add(p); res.append(p)
    return res


def _cycle_module():
    import importlib.machinery, importlib.util
    here = os.path.dirname(os.path.realpath(__file__))
    ld = importlib.machinery.SourceFileLoader("_dfcycle_mod", os.path.join(here, "dfcycle"))
    C = importlib.util.module_from_spec(importlib.util.spec_from_loader("_dfcycle_mod", ld)); ld.exec_module(C)
    return C


def _cycle_view(C, repo, n):
    """A class of read-only stand-ins for the cycle tool's Place, one per state folder of stage n."""
    class _P:
        def __init__(self, state):
            self.state, self.n, self.clock_repo = state, int(n), repo
            self.cfg = C.load(os.path.join(state, "config.json")) or {}
            own = os.path.basename(state) == f"stage-{int(n)}" and os.path.basename(os.path.dirname(state)) == "cycle"
            nb = self.cfg.get("notebook")
            self.notebook = os.path.realpath(nb) if nb else (os.path.join(repo, "plan", f"stage-{int(n)}-notebook.md") if own
                                                              else os.path.join(state, "notebook.md"))

        def path(self, name):
            return os.path.join(self.state, name)
    return _P


def lane_experiments(repo, n):
    """Every decided measurement of stage n's quality lane, oldest first (§11.52 g): the readings of the cycle tool in
    all its places (notebook lines; the starting point left out) and the improvement tool's gain receipts (done, win or
    no gain). [{"t", "family" ("-" for a gain receipt: a D-n is no family), "won", "source"}]. A reading won when it
    was kept with a gain over 0.5; a gain receipt when its result is win. Never raises."""
    res = []
    try:
        C = _cycle_module()
        _P = _cycle_view(C, repo, n)
        seen = set()
        for st in cycle_places(repo, n):
            P = _P(st)
            if P.notebook in seen:
                continue
            seen.add(P.notebook)
            for r in C.notebook_rows(P):
                if not r["start"]:
                    res.append({"t": r["t"], "family": r["family"], "won": r["decision"] == "kept" and (r["gain"] or 0) > LANE_MIN_GAIN,
                                "source": P.notebook})
    except Exception:  # noqa: BLE001
        pass
    try:
        for d in gain_receipts(repo, n):
            if d["run"] == "done" and d.get("result") in ("win", "no gain"):
                res.append({"t": float(d.get("ended") or d.get("started") or 0), "family": "-", "won": gain_wins(d),
                            "source": f"gain/{d.get('file')}"})
    except Exception:  # noqa: BLE001
        pass
    res.sort(key=lambda r: r["t"])
    return res


def lane_stagnation(repo, n):
    """The stagnation of stage n's quality lane (R-27, §11.52 g), over every measurement of the lane: the floor met
    (DF_CYCLE_MIN_EXPERIMENTS, 8, experiments and DF_CYCLE_MIN_FAMILIES, 3, families) and none of the last 3 won.
    The reason, or None."""
    ex = lane_experiments(repo, n)
    fams = {r["family"] for r in ex if r["family"] != "-"}
    ne, nf = int(_env_num("DF_CYCLE_MIN_EXPERIMENTS", 8)), int(_env_num("DF_CYCLE_MIN_FAMILIES", 3))
    last = ex[-3:]
    if len(ex) >= ne and len(fams) >= nf and len(last) == 3 and not any(r["won"] for r in last):
        return (f"stagnation: the floor is met ({len(ex)} experiments, {len(fams)} families) and none of the last 3 won "
                f"above the threshold (over every measurement of the lane)")
    return None


def cycle_work(repo, n):
    """What the cycle tool holds for stage n, over all its places: {"readings": decided notebook lines (the start
    included), "experiments", "families", "observations", "open": queue entries still open, "queue": entries,
    "last": epoch of the newest activity (a reading, a decision, an observation, a queue change), or None}.
    Only the cycle tool's own state counts: quality figures taken any other way are not work of the phase."""
    C = _cycle_module()
    w = {"readings": 0, "experiments": 0, "families": set(), "observations": 0, "open": 0, "queue": 0, "last": None}
    _P = _cycle_view(C, repo, n)

    for st in cycle_places(repo, n):
        P = _P(st)
        rows = C.notebook_rows(P)
        ex = [r for r in rows if not r["start"]]
        w["readings"] += len(rows); w["experiments"] += len(ex)
        w["families"] |= {r["family"] for r in ex if r["family"] != "-"}
        w["observations"] += len(C.load(P.path("observations.json")) or [])
        q = C.queue_state(P)
        w["queue"] += len(q); w["open"] += sum(1 for e in q if e["state"] == "open")
        for f in [P.notebook] + [os.path.join(st, x) for x in os.listdir(st)]:
            try:
                t = os.path.getmtime(f)
            except OSError:
                continue
            if os.path.basename(f) == "config.json":
                continue  # written by every call, even a summary: not work
            w["last"] = t if w["last"] is None else max(w["last"], t)
    w["families"] = len(w["families"])
    return w


CLOCK_WARN_MIN = 45  # default of DF_CLOCK_WARN_MIN


def clock_warn_min():
    """Minutes after a BLOCK without a READY past which the clock lines warn: DF_CLOCK_WARN_MIN, else 45."""
    try:
        v = float(os.environ.get("DF_CLOCK_WARN_MIN", "") or CLOCK_WARN_MIN)
        return v if v > 0 else CLOCK_WARN_MIN
    except ValueError:
        return CLOCK_WARN_MIN


def stage_clock(repo, n, rev="HEAD"):
    """Clock of an open stage: {"since", "what", "block", "ready_after", "ends"}: the time of the last VERDICT of
    stage n (or of its STAGE commit when there is none), whether that verdict is a BLOCK, whether the builder
    committed a READY of stage n after it, and the stage's end (stage_ends). None without a STAGE commit."""
    sc = stage_commit(repo, n, rev)
    if not sc:
        return None
    vs = verdicts(repo, n, rev)
    v = vs[0] if vs else None
    base = v["commit"] if v else sc[0]
    rc, o = git_try(repo, "log", "--format=%s", f"--author={BUILDER}", f"{base}..{rev}")
    ready = rc == 0 and any(l.strip() == f"READY stage {int(n)}" for l in o.splitlines())
    return {"since": v["at"] if v else sc[1], "what": f"the last VERDICT of stage {int(n)} ({v['result']})" if v else f"STAGE stage {int(n)}",
            "block": bool(v and v["result"] == "BLOCK"), "ready_after": ready, "ends": stage_ends(repo, n, rev)}


def clock_lines(repo, n, at=None, rev="HEAD"):
    """[fact, WARN?]: minutes since the last VERDICT of stage n (or its STAGE commit) and minutes left before
    Stage ends; a second line starting WARN when the last VERDICT is a BLOCK, no READY followed it and
    DF_CLOCK_WARN_MIN minutes (45) have passed. Never raises: [] when the clock cannot be read."""
    try:
        c = stage_clock(repo, n, rev)
        if not c:
            return []
        t = now() if at is None else at
        since = int(round(max(0, t - c["since"]) / 60))
        if c["ends"] is None:
            left = "Stage ends not known"
        elif c["ends"] >= t:
            left = f"{int(round((c['ends'] - t) / 60))} min left before Stage ends ({iso(c['ends'])})"
        else:
            left = f"Stage ends passed {int(round((t - c['ends']) / 60))} min ago ({iso(c['ends'])})"
        lines = [f"clock: {since} min since {c['what']}; {left}"]
        if c["block"] and not c["ready_after"] and since >= clock_warn_min():
            lines.append(f"WARN {since} min since the BLOCK with no READY: send READY as soon as what the BLOCK names "
                         "passes its checks; anything else waits for its own bounded round")
        return lines
    except Exception:  # noqa: BLE001  the clock informs, it never stops a tool
        return []


def stage_tree(repo, rev, n):
    """{path: blob} of stage-n/ outside its tests folder at rev, or None when rev cannot be read."""
    rc, o = git_try(repo, "ls-tree", "-r", rev, "--", f"stage-{int(n)}")
    if rc:
        return None
    rows = (l.split("\t", 1) for l in o.splitlines() if "\t" in l)
    return {p: meta.split()[2] for meta, p in rows if not p.startswith(f"stage-{int(n)}/tests/")}


# Receipts: local evidence under <git dir>/df/, one-line JSON, written atomically. Gates read them beside git; a fresh clone has none and rerunning the tool regenerates them.

def receipt_path(repo, kind, rev, stage=None):
    """Path of a receipt: kind 'check' -> check/<fullrev>-s<stage>.json; other kinds -> <kind>/<fullrev>.json."""
    rc, d = git_try(repo, "rev-parse", "--absolute-git-dir")
    if rc:
        return None
    name = f"{rev}-s{int(stage)}.json" if stage is not None else f"{rev}.json"
    return os.path.join(d.strip(), "df", kind, name)


def write_receipt(repo, kind, rev, data, stage=None):
    """Write a receipt; returns its path, or None when it could not be written (never raises)."""
    import json
    try:
        path = receipt_path(repo, kind, rev, stage)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = f"{path}.{os.getpid()}.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(json.dumps(dict(data, at=data.get("at") or iso(now()))) + "\n")
        os.replace(tmp, path)
        return path
    except Exception:
        return None


def read_receipt(repo, kind, rev, stage=None):
    """The receipt as a dict, or None when there is none, it is unreadable or it names another revision (never raises)."""
    import json
    try:
        with open(receipt_path(repo, kind, rev, stage), encoding="utf-8") as f:
            d = json.load(f)
        if not isinstance(d, dict):
            return None
        named = str(d.get("rev") or "")
        return d if not named or str(rev).startswith(named) else None  # a receipt that names another revision is not this one's
    except Exception:
        return None


# ---------------------------------------------------------------- Judge and close: verdict files, READY sequence
# Same rule as above: nothing here calls die().

VERDICT_SUBJECT = re.compile(r"^VERDICT stage (\d+) rev ([0-9a-f]{40}) (PASS|BLOCK)")
VERDICT_IN_BODY = re.compile(r"^VERDICT stage (\d+) rev ([0-9a-f]{40}) (PASS|BLOCK)", re.M)
CLAIMED = re.compile(r"claimed stage:\s*(\d+)")
AUDIT_LINE = re.compile(r"^[\s>*\-]*audit:\s*(\S+)", re.M)
COUNTS_LINE = re.compile(r"^[\s>*\-]*counts:\s*(yes|no)\b", re.M)
FINDING_ANY = re.compile(r"^[\s>*\-]*finding:", re.M)
# finding: ID | REF | family | one-line summary
FINDING = re.compile(r"^[\s>*\-]*finding:\s*([^|\s][^|]*?)\s*\|\s*([^|\s][^|]*?)\s*\|\s*([^|\s][^|]*?)\s*\|\s*(\S.*?)\s*$", re.M)
FINDING_REF = re.compile(r"^(S-\d+\.\d+|interface|quality|shape)$")
MAX_BLOCKS = 4
BUILDER = "<builder@factory.local>"  # anchored: git matches --author as a pattern


def parse_verdict(text):
    """Formatted lines of a verdict file: {"claimed": int|None, "audit": str|None, "counts": "yes"|"no"|None,
    "finding_lines": int (lines that start with 'finding:'), "findings": [{"id","ref","family","summary"}] (well formed)}."""
    text = text or ""
    k, a, c = CLAIMED.search(text), AUDIT_LINE.search(text), COUNTS_LINE.search(text)
    return {"claimed": int(k.group(1)) if k else None, "audit": a.group(1) if a else None,
            "counts": c.group(1) if c else None, "finding_lines": len(FINDING_ANY.findall(text)),
            "findings": [{"id": m.group(1), "ref": m.group(2), "family": m.group(3), "summary": m.group(4)}
                         for m in FINDING.finditer(text)]}


def verdicts(repo, n=None, rev="HEAD"):
    """Recorded verdicts, newest first: [{"commit","at","stage","rev","result","file","body", + parse_verdict()}].
    A verdict is a commit that changes a file under verification/ and names 'VERDICT stage N rev R PASS|BLOCK' in its
    subject (or, in older runs, at the start of a line of that file). The path of the verdict file is not fixed:
    among the files of the commit, the one with a claimed stage line is taken (a name with 'verdict' first)."""
    rc, o = git_try(repo, "log", "--format=%H %ct %ae %s", rev, "--", "verification")
    found = []
    others = None  # only the verifier passes or blocks: a verdict committed by any other author is not one
    for line in o.splitlines() if rc == 0 else []:
        c, ct, ae, subject = (line.split(" ", 3) + ["", "", ""])[:4]
        if ae != "verifier@factory.local":
            continue
        ms = VERDICT_SUBJECT.match(subject)
        rc2, names = git_try(repo, "show", "--name-only", "--format=", c)
        files = [f for f in names.splitlines() if f.startswith("verification/")] if rc2 == 0 else []
        files.sort(key=lambda f: (0 if "verdict" in os.path.basename(f).lower() else 1))  # stable: name order kept
        chosen = None
        for f in files:
            body = show(repo, c, f)
            if body is None:
                continue
            m = ms or VERDICT_IN_BODY.search(body)
            if not m:
                continue
            claims = CLAIMED.search(body) is not None
            if chosen is None or claims:
                chosen = (f, body, m)
            if claims:
                break
        if chosen is None:
            continue
        if ms and CLAIMED.search(chosen[1]) is None:
            # the commit changed only receipts (sets seen, cross lines) under the VERDICT subject: the verdict file is
            # the one already in the tree whose name carries the revision
            rc3, tree = git_try(repo, "ls-tree", "-r", "--name-only", c, "--", "verification")
            for f in sorted(tree.splitlines() if rc3 == 0 else [], key=lambda f: (0 if "verdict" in os.path.basename(f).lower() else 1)):
                if ms.group(2)[:7] in os.path.basename(f) and f not in files:
                    body = show(repo, c, f)
                    if body is not None and CLAIMED.search(body):
                        chosen = (f, body, ms)
                        break
        f, body, m = chosen
        if n is not None and int(m.group(1)) != int(n):
            continue
        found.append(dict(parse_verdict(body), commit=c, at=int(ct) if ct.isdigit() else 0, stage=int(m.group(1)),
                          rev=m.group(2), result=m.group(3), file=f, body=body))
    return found


def latest_per_rev(vs):
    """Newest verdict of each judged revision (input newest first; order kept)."""
    seen, res = set(), []
    for v in vs:
        if v["rev"] not in seen:
            seen.add(v["rev"])
            res.append(v)
    return res


def verdict_score(v):
    """Findings of a verdict: a PASS counts 0, a BLOCK its 'finding:' lines."""
    return 0 if v["result"] == "PASS" else v["finding_lines"]


def best_verdict(repo, n, rev="HEAD", vs=None):
    """Verdict of the best revision of stage n: among the revisions with a verdict whose claimed stage reaches n,
    the one with the fewest finding lines (a PASS counts 0) and, on a tie, the most recent. None when there is none."""
    vs = verdicts(repo, n, rev) if vs is None else vs
    claiming = latest_per_rev([v for v in vs if v["claimed"] is not None and v["claimed"] >= int(n)])
    best = None
    for v in claiming:  # newest first: a strictly lower score is needed to displace a newer one
        if best is None or verdict_score(v) < verdict_score(best):
            best = v
    return best


def first_pass(repo, n, rev="HEAD", vs=None):
    """The first PASS of stage n, or None: the anchor of the quality lane and the end of the rounds the cap counts
    (MODELO_V12 R-05, A4). It is the oldest VERDICT PASS that claims stage n (or more) and is still the newest verdict of
    its revision: a PASS that claims a lower stage, or that the verifier replaced by a BLOCK of the same revision, is no
    first PASS (§11.52 d)."""
    vs = verdicts(repo, n, rev) if vs is None else vs
    standing = [v for v in latest_per_rev(vs)
                if v["result"] == "PASS" and v.get("claimed") is not None and v["claimed"] >= int(n)]
    return min(standing, key=lambda v: v["at"], default=None)


def round_blocks(repo, n, rev="HEAD", vs=None):
    """The rounds of stage n that the cap of C8 counts, oldest last as in verdicts(): the judged revisions whose newest
    verdict is a BLOCK, up to the first PASS (MODELO_V12 R-05, §11.52 b). Every such BLOCK spends a round, whatever
    its 'counts:' line says (the line is ignored). The one count of dfgate, dfstage, dfwatch and dfreport."""
    vs = verdicts(repo, n, rev) if vs is None else vs
    fp = first_pass(repo, n, rev, vs)
    return [v for v in latest_per_rev(vs) if v["result"] == "BLOCK" and (fp is None or v["at"] <= fp["at"])]


def counted_blocks(repo, n, rev="HEAD", vs=None):
    """Number of rounds the cap counts: len(round_blocks())."""
    return len(round_blocks(repo, n, rev, vs))


def rounds_state(repo, n, rev="HEAD"):
    """The rounds of stage n's judgement (MODELO_V12 R-16): {"rounds": round_blocks(), counted, "passed": the first PASS
    or None, "families": finding families of those BLOCKs, "categories": battery categories that failed in the
    readiness receipts of their products}. Never raises: on a fault, None."""
    try:
        vs = verdicts(repo, n, rev)
        first = first_pass(repo, n, rev, vs)
        before = round_blocks(repo, n, rev, vs)
        fams, cats = [], []
        for v in before:
            for f in v.get("findings") or []:
                if f["family"] not in fams:
                    fams.append(f["family"])
            d, _st = ready_receipt(repo, n, v["rev"])
            for c, r in ((d or {}).get("categories") or {}).items():
                if r != "pass" and c not in cats:
                    cats.append(c)
        return {"rounds": len(before), "passed": first, "families": fams, "categories": cats}
    except Exception:  # noqa: BLE001
        return None


def ready_rev(repo, n, rev="HEAD"):
    """Full hash of the builder's latest 'READY stage n' commit, or None."""
    rc, o = git_try(repo, "log", "--author=" + BUILDER, f"--grep=^READY stage {int(n)}$", "--format=%H %s", rev)
    for l in o.splitlines() if rc == 0 else []:
        h, _, subj = l.partition(" ")
        if subj.strip() == f"READY stage {int(n)}":
            return h
    return None


def ready_pending(repo, n, rev="HEAD"):
    """True when the latest READY of stage n has no verdict of the verifier yet (it awaits its verdict). Never raises:
    on a fault, False."""
    try:
        r = ready_rev(repo, n, rev)
        return bool(r) and not any(v["rev"] == r for v in verdicts(repo, n, rev))
    except Exception:  # noqa: BLE001
        return False


def ready_hold(repo, n, rev="HEAD"):
    """MODELO_V12 §11.55(b): the builder's READY of stage n that holds the stage folder, or None. Between a READY and its
    verdict no commit of the builder touches stage-n/: the verdict of that READY releases it, and so does a later READY
    (the hold is always the latest one's), and Stage ends (the judge's answer to F6 (3): the clock rules). A READY sent
    after the stage's first PASS carries an improvement that the verifier may only object to (A4): its verdict is that
    objection, or the end of the objection window (DF_OBJECTION_MIN) without one. The restore of the stage folder
    (dfstage restore, a tool the lead asks for) is exempt: restore_exempt. Never raises: on a fault, None."""
    try:
        r = ready_rev(repo, n, rev)
        if not r:
            return None
        se = stage_ends(repo, n, rev)
        if se is not None and now() >= se:
            return None
        vs = verdicts(repo, n, rev)
        if any(v["rev"] == r for v in vs):
            return None
        at, fp = _ready_time(repo, r), first_pass(repo, n, rev, vs)
        if fp is not None and at is not None and fp["at"] <= at and now() >= at + objection_s():
            return None
        return r
    except Exception:  # noqa: BLE001
        return None


RESTORE_ENV = "DF_RESTORE_REV"   # set by dfstage restore for its commit: the revision whose stage folder it restores


def restore_exempt(repo, n, rev=None):
    """The judge's answer to F6 (3) (§11.55): the commit of dfstage restore is not held by a READY. True when rev (default:
    the environment's DF_RESTORE_REV, set by dfstage restore) is a commit of HEAD's history and the index holds exactly
    its stage-n/ outside tests: the commit puts back a folder the stage already had, nothing new. Never raises."""
    try:
        rev = rev if rev is not None else os.environ.get(RESTORE_ENV, "").strip()
        if not rev:
            return False
        rc, full = git_try(repo, "rev-parse", "--verify", "-q", f"{rev}^{{commit}}")
        if rc != 0 or not full.strip():
            return False
        full = full.strip()
        if git_try(repo, "merge-base", "--is-ancestor", full, "HEAD")[0] != 0:
            return False
        pre, tests = f"stage-{int(n)}/", f"stage-{int(n)}/tests/"
        rc1, a = git_try(repo, "ls-files", "-s", "--", pre)
        rc2, b = git_try(repo, "ls-tree", "-r", full, "--", pre)
        if rc1 != 0 or rc2 != 0:
            return False
        mine = {(l.split()[0], l.split()[1], l.split("\t", 1)[1]) for l in a.splitlines() if "\t" in l}
        theirs = {(l.split()[0], l.split()[2], l.split("\t", 1)[1]) for l in b.splitlines() if "\t" in l}
        cut = lambda xs: {x for x in xs if not x[2].startswith(tests)}
        return bool(cut(theirs)) and cut(mine) == cut(theirs)
    except Exception:  # noqa: BLE001
        return False


def ready_hold_text(n, r):
    """The refusal of a builder commit in a held stage folder (dfcommit and the pre-commit hook say the same)."""
    return (f"stage-{int(n)}/ is held: READY {r[:12]} of stage {int(n)} awaits its verdict, and no commit of the builder touches "
            "the stage folder between a READY and its verdict (MODELO_V12 §11.55(b)); nothing committed",
            "keep working without committing in the stage folder; the verdict of that READY releases it (dfwatch waits for it)")


def ready_commits(repo, n):
    """Full hashes of the builder's 'READY stage n' commits reachable from HEAD, newest first."""
    rc, o = git_try(repo, "log", "--author=" + BUILDER, f"--grep=^READY stage {int(n)}$", "--format=%H %s")
    return [l.split(" ", 1)[0] for l in (o.splitlines() if rc == 0 else []) if l.split(" ", 1)[-1].strip() == f"READY stage {int(n)}"]


def ready_carrying(repo, n, rev):
    """The READY commit of stage n whose plan records rev as its measured revision, else the newest whose
    stage-n tree equals that of rev, else None. Never raises."""
    try:
        for h in ready_commits(repo, n):
            plan = read_plan(repo, n, h) or {}
            lines = [x for x in plan.get("ready", []) if x["stage"] == int(n)]
            if lines and lines[-1]["rev"] == rev:
                return h
        t = stage_tree(repo, rev, int(n))
        for h in ready_commits(repo, n):
            if t is not None and stage_tree(repo, h, int(n)) == t:
                return h
    except Exception:  # noqa: BLE001
        pass
    return None


def not_a_ready(repo, n, rev):
    """None when rev may be named by a VERDICT or AUDIT of stage n (it is a READY commit, or the stage has none);
    else (what, next step). rev is a full hash or '' when it does not resolve."""
    readies = ready_commits(repo, n)
    if not readies or rev in readies:
        return None
    if not rev:
        return (f"that revision is not in this repository", f"name a READY commit of stage {int(n)}: the latest is {readies[0]}")
    h = ready_carrying(repo, n, rev)
    if h:
        return (f"rev {rev[:12]} is the product commit under the READY {h[:12]}, not a READY commit of stage {int(n)}",
                f"name the READY commit in the message and in the file name: {h}")
    return (f"rev {rev[:12]} is not a READY commit of stage {int(n)} and no READY carries it",
            f"judge a revision the builder sent as READY: the latest is {readies[0]}")


def check_receipt(repo, rev, n):
    """Receipt of the official check for rev that covers stage n: the one of stage n, else one of a later stage
    of the same revision. None when there is none."""
    d = read_receipt(repo, "check", rev, n)
    if d is not None:
        return d
    try:
        folder = os.path.dirname(receipt_path(repo, "check", rev, n))
        later = sorted(f for f in os.listdir(folder) if re.match(rf"^{rev}-s\d+\.json$", f)
                       and int(f[len(rev) + 2:-5]) > int(n))
    except Exception:
        return None
    for f in later:
        d = read_receipt(repo, "check", rev, int(f[len(rev) + 2:-5]))
        if d is not None:
            return d
    return None


def close_passed(repo, k, rev):
    """True when the close gate passed for stage k at the closed revision rev (its close receipt), False when it has
    not, None when the receipts folder cannot be located (an infrastructure fault: the caller warns). Never raises."""
    try:
        if receipt_path(repo, "close", rev, k) is None:
            return None
    except Exception:  # noqa: BLE001
        return None
    d = read_receipt(repo, "close", rev, k)   # written by gate 5 only: signed by the tools (MODELO_V12 §11.50 a)
    return bool(d) and str(d.get("stage")) == str(int(k)) and d.get("result") == "ok" and KIT.signed(d)


def unclosed_by_gate(repo, n, closed):
    """Stages k < n whose committed Closed line (closed: {k: rev}) has no passing close gate behind it:
    ([(k, rev)], warnings). Stages without a Closed line are not listed here."""
    missing, warns = [], []
    for k in range(1, int(n)):
        if k not in closed:
            continue
        ok = close_passed(repo, k, closed[k])
        if ok is None:
            warns.append(f"close receipt of stage {k} not readable (no git dir): not checked")
        elif not ok:
            missing.append((k, closed[k]))
    return missing, warns


def receipt_claimed(d):
    """Claimed stage of a check receipt as an int, or None."""
    try:
        return int(d.get("claimed"))
    except (AttributeError, TypeError, ValueError):
        return None


def ready_sequence(repo, n, r):
    """Check the READY sequence for the READY commit r of stage n. Returns (missing, facts, p): missing is a list
    of (what, next step) and is empty when the sequence holds; p is the measured revision or None.
    Raises when a component cannot be read (the caller lets the READY through with a WARN)."""
    n = int(n)
    missing, facts = [], []
    rc, o = git_try(repo, "rev-parse", "--verify", "-q", f"{r}^{{commit}}")
    if rc or not o.strip():
        raise RuntimeError(f"revision {r} unreadable")
    r = o.strip()
    record = f"dfgate 2 {n} --rev <product rev> --record, then dfcommit builder -m \"READY stage {n}\" -- {plan_path(n)}"
    plan = read_plan(repo, n, r)
    lines = [x for x in (plan or {}).get("ready", []) if x["stage"] == n]
    if plan is None:
        return [(f"{plan_path(n)} is not in the READY commit {r[:12]}", record)], facts, None
    if not lines:
        return [(f"the plan at {r[:12]} has no 'Ready: stage {n} rev ...' line", record)], facts, None
    p = lines[-1]["rev"]
    ta, tb = stage_tree(repo, r, n), stage_tree(repo, p, n)
    if ta is None or tb is None:
        raise RuntimeError(f"stage-{n} unreadable at {(r if ta is None else p)[:12]}")
    if ta != tb:
        diff = sorted(k for k in set(ta) | set(tb) if ta.get(k) != tb.get(k))
        missing.append((f"stage-{n}/ differs between the READY {r[:12]} and the measured rev {p[:12]} ({short(' '.join(diff[:3]), 100)})",
                        f"run the check tool on the last product commit, then {record}"))
    d = check_receipt(repo, p, n)
    if d is not None:
        k = receipt_claimed(d)
        if k is None:
            raise RuntimeError("check receipt has no claimed stage")
        if k < n:
            missing.append((f"the check receipt of {p[:12]} claims stage {k}, not {n}",
                            f"fix the product, run the check tool on the new commit, then {record}"))
        facts.append(f"measured rev {p[:12]} check claimed {k}")
    else:  # the Ready line is the builder's own text: only the check tool's receipt is evidence
        missing.append((f"no check receipt for {p[:12]} (the Ready line alone is not evidence)",
                        f"run the check tool on {p[:12]} (a fresh clone has no receipts; the same run regenerates it), then {record}"))
    return missing, facts, p


# ---------------------------------------------------------------- The AUDIT before a verdict: how long to wait, what it says
# Same rule as above: nothing here calls die() or raises.

AUDIT_WAIT_MIN, AUDIT_WAIT_MAX, AUDIT_WAIT_MARGIN = 30, 90, 10
AUDITOR = "<auditor@factory.local>"
QUALITY_STATUS = re.compile(r"^[\s>*`\-]*STATUS (?:ok|fail) (NOT ACCEPTABLE|ACCEPTABLE)\b", re.M)


def _env_min(name, default):
    try:
        v = float(os.environ.get(name, "") or default)
        return v if 0 < v <= 24 * 60 else default
    except ValueError:
        return default


def audit_lags(repo, rev, head="HEAD"):
    """Minutes from each READY commit of the builder committed before rev (any stage) to the first AUDIT of that READY:
    [(minutes, ready_rev)]. A READY without an AUDIT is left out."""
    rc, o = git_try(repo, "log", "--author=" + BUILDER, "--grep=^READY stage ", "--format=%H %ct", head)
    rc2, a = git_try(repo, "log", "--author=" + AUDITOR, "--grep=^AUDIT stage ", "--format=%ct %s", head)
    rc3, t = git_try(repo, "log", "-1", "--format=%ct", rev)
    if rc or rc2 or rc3 or not t.strip().isdigit():
        return []
    first = {}
    for l in a.splitlines():
        m = re.match(r"(\d+) AUDIT stage \d+ rev ([0-9a-f]{40})", l)
        if m:
            first[m.group(2)] = min(int(m.group(1)), first.get(m.group(2), 1 << 62))
    lags = []
    for l in o.splitlines():
        h, _, ct = l.partition(" ")
        if h != rev and ct.isdigit() and int(ct) < int(t) and h in first and first[h] >= int(ct):
            lags.append(((first[h] - int(ct)) / 60, h))
    return lags


def audit_wait(repo, rev, head="HEAD"):
    """(minutes, why): how long after the READY commit rev the verifier waits for its AUDIT before judging without it.
    DF_AUDIT_WAIT_MIN (30 by default), or the longest earlier READY-to-AUDIT time of the run plus 10 min when longer,
    never more than DF_AUDIT_WAIT_MAX (90 by default). Never raises: on any fault, the base."""
    base = _env_min("DF_AUDIT_WAIT_MIN", AUDIT_WAIT_MIN)
    cap = max(base, _env_min("DF_AUDIT_WAIT_MAX", AUDIT_WAIT_MAX))
    try:
        lags = audit_lags(repo, rev, head)
    except Exception:  # noqa: BLE001
        lags = []
    if not lags:
        return int(round(base)), f"{int(round(base))} min base"
    longest, h = max(lags)
    w = min(cap, max(base, longest + AUDIT_WAIT_MARGIN))
    return int(round(w)), (f"{int(round(base))} min base; longest earlier READY-to-AUDIT {int(round(longest))} min "
                           f"({h[:12]}) + {AUDIT_WAIT_MARGIN}; at most {int(round(cap))}")


def audit_quality(repo, n, rev, before="HEAD"):
    """The quality line of the latest AUDIT of READY rev by the auditor reachable from before: (audit_commit,
    'ACCEPTABLE'|'NOT ACCEPTABLE'|None), the last quality tool STATUS line quoted in the Markdown files that commit
    changed under audit/, the file named with the revision last; (None, None) without an AUDIT. Never raises."""
    try:
        rc, o = git_try(repo, "log", "-1", "--author=" + AUDITOR, f"--grep=^AUDIT stage {int(n)} rev {rev}", "--format=%H", before)
        h = o.strip() if rc == 0 else ""
        if not h:
            return None, None
        rc, names = git_try(repo, "show", "--name-only", "--format=", h)
        files = [f for f in (names.splitlines() if rc == 0 else []) if f.startswith("audit/") and f.endswith(".md")]
        files.sort(key=lambda f: (rev[:7] in os.path.basename(f), "audit" in os.path.basename(f).lower()))
        found = None
        for f in files:  # the AUDIT file itself (its name carries the revision) is read last and wins
            ms = QUALITY_STATUS.findall(show(repo, h, f) or "")
            found = ms[-1] if ms else found
        return h, found
    except Exception:  # noqa: BLE001
        return None, None


def reading_accepts(status_text, rev, word="quality"):
    """A line of the '## Readings' section naming rev (7 or more of its leading hex digits) and the word."""
    sec = readings_section(status_text) or ""
    pat = re.compile(r"(?<![0-9a-f])" + re.escape(rev[:7]) + r"[0-9a-f]{0,33}(?![0-9a-f])")
    return next((l.strip() for l in sec.splitlines() if pat.search(l) and word in l.lower()), None)


def audit_receipts(repo, n, rev):
    """(what is missing, next steps, text of the AUDIT's files) for the AUDIT message of READY rev: the AUDIT commit of
    that READY by the auditor; when the evaluation note says measure: yes, a quality tool STATUS line quoted in it;
    when it says interface: yes, the interface tool's run of the revision (or of the product revision its Ready line
    names), whatever its result; the done receipt of the READY's quick reading, its line quoted in the AUDIT file (the
    signature, MODELO_V12 §11.34). Never raises: what cannot be read is not asked."""
    missing, nexts, body = [], [], ""
    try:
        h, q = audit_quality(repo, n, rev)
        if not h:
            return (f"no 'AUDIT stage {n} rev {rev[:12]}...' commit of the auditor",
                    [f"commit the AUDIT file first: dfcommit auditor -m \"AUDIT stage {n} rev {rev}\" -- audit/..."], "")
        rc, names = git_try(repo, "show", "--name-only", "--format=", h)
        body = "\n".join(show(repo, h, f) or "" for f in (names.splitlines() if rc == 0 else []) if f.startswith("audit/") and f.endswith(".md"))
        note = show(repo, "HEAD", evaluation_path(n)) or ""
        said = {k: (re.search(r"^[\s>*\-]*%s:\s*(yes|no)\b" % k, note, re.M | re.I) or [None, ""])[1].lower() for k in ("measure", "interface")}
        revs = [rev]
        ready = [x for x in parse_plan(show(repo, rev, plan_path(n)) or "")["ready"] if x["stage"] == int(n)]
        if ready and ready[-1]["rev"] not in revs:
            revs.append(ready[-1]["rev"])
        if said["measure"] == "yes" and q is None:
            missing.append("the evaluation note says measure: yes and the AUDIT quotes no quality run (its STATUS line)")
            nexts.append(f"run the quality tool on the revision (--rev {revs[-1][:12]}) and quote its STATUS line in the AUDIT file")
        if said["interface"] == "yes" and not any(read_receipt(repo, "ui", x) for x in revs):
            missing.append(f"the evaluation note says interface: yes and the interface tool was not run on {revs[-1][:12]}")
            nexts.append(f"serve {revs[-1][:12]} and run the interface tool with --rev {revs[-1][:12]}; its DEFECT and MISSING lines are findings of the AUDIT")
        # the AUDIT signs the quick reading of its READY: it quotes the done receipt's line (MODELO_V12 §11.34)
        qd, qs = quick_receipt(repo, rev)
        if qs != "done":
            missing.append(f"no done quick reading receipt of READY {rev[:12]} ({qs}) for the AUDIT to quote")
            nexts.append(f"wait for the quick reading the message tool started at the READY (dfmsg AUDIT {n} again), or, when "
                         "it cannot be had, the line 'without receipts: WHY' in the AUDIT file")
        else:
            quote = str(qd.get("status") or qd.get("why") or qd.get("result") or "").strip()
            flat = " ".join(body.split())
            if not quote or " ".join(quote.split()) not in flat:
                missing.append(f"the AUDIT does not quote the quick reading receipt of its READY {rev[:12]}")
                nexts.append(f"quick reading of this READY (done): {short(quote, 200)} — quote this line in the AUDIT file to sign it")
        if said["interface"] == "yes":   # R-22: the AUDIT's interface note is the blind judge's, 2 readings of fresh screens
            W = walk_dir(repo)
            if not (W and os.path.exists(os.path.join(W, f"unavailable-stage-{int(n)}.json"))):
                notes = [judge_note(repo, n, x) for x in revs]
                if not any(x["done"] for x in notes):
                    missing.append(notes[-1]["line"])
                    nexts.append(f"serve {revs[-1][:12]} and run dfwalk --judge --stage {n} --rev {revs[-1][:12]} --url URL --states FILE "
                                 "--state NAME, each time with a fresh capture, until the note is complete; quote its NOTE line in the AUDIT file")
        if missing:
            nexts.append("then commit the AUDIT file again with the same AUDIT subject")
    except Exception:  # noqa: BLE001
        return "", [], body
    return "; ".join(missing), nexts, body


# ---------------------------------------------------------------- v12: sealed battery, product tree, run receipts
# Same rule as above: nothing here calls die() or raises.

SEAL_CATEGORIES = ("hard-search", "no-fix-beside-fix", "bounds", "conformity")
SEAL_KS = (1, 10, 100)
BATTERY_LINE = re.compile(r"^\s*test:\s*([^|\s]+)\s*\|\s*category:\s*([a-z-]+)\s*(?:\|\s*k:\s*(\d+)\s*)?(?:\|\s*limits:\s*([^|]*?)\s*)?$", re.I)
SEAL_SUBJECT = "SEAL stage {n}"
VERIFIER = "<verifier@factory.local>"


def battery_path(n):
    return f"verification/battery-{int(n)}.txt"


def parse_battery(text):
    """(rows, errors) of a battery file: rows [{"id","category","k","limits"}] from lines
    'test: ID | category: CAT[ | k: K][ | limits: NAME, NAME | all]' (limits: the declared limits the test tries at
    once, by name; None when the line names none); blank lines and lines starting with # are skipped; any other line
    is an error."""
    rows, errors = [], []
    for i, line in enumerate((text or "").splitlines(), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        m = BATTERY_LINE.match(line)
        if not m:
            errors.append(f"line {i}: not 'test: ID | category: CAT[ | k: K][ | limits: NAME, ...]': {short(line, 80)}")
            continue
        cat = m.group(2).lower()
        if cat not in SEAL_CATEGORIES:
            errors.append(f"line {i}: category {cat} is not one of {', '.join(SEAL_CATEGORIES)}")
            continue
        lim = None
        if m.group(4) is not None:
            lim = [" ".join(x.lower().split()) for x in m.group(4).split(",") if x.strip()]
        rows.append({"id": m.group(1), "category": cat, "k": int(m.group(3)) if m.group(3) else None, "limits": lim})
    return rows, errors


def limit_names(declared):
    """The names of the declared limits (read_limits): 'NAME' each, lower case."""
    return sorted({" ".join(str(x.get("name") or "").lower().split()) for x in (declared or {}).get("rows") or [] if x.get("name")})


def _row_limits(r, names):
    lim = r.get("limits") or []
    if "all" in lim:
        return set(names)
    out = set()
    for x in lim:
        parts = x.split(None, 1)   # 'NAME' or 'KIND NAME'
        out.add(parts[1] if len(parts) == 2 and parts[0] in ("resource", "time", "bound") and parts[1] in names else x)
    return out


def battery_missing(rows, names=None, limits=None):
    """What keeps a battery from being sealed: categories with no test, the K values of no-fix-beside-fix not covered,
    test ids that are not test functions of the stage's tests (names; None: not checked), and, against the declared
    limits (limits: their names, limit_names; None: not checked; none declared: nothing to cover), a declared limit
    no hard-search test tries (the hard search at every cap) and no bounds test that tries every declared limit at
    once (MODELO_V12 A3, D17). A test names the limits it tries with '| limits: NAME, ...' or '| limits: all'."""
    miss = [f"category {c}" for c in SEAL_CATEGORIES if not any(r["category"] == c for r in rows)]
    ks = {r["k"] for r in rows if r["category"] == "no-fix-beside-fix" and r["k"]}
    lack = [k for k in SEAL_KS if k not in ks]
    if lack and not any(m == "category no-fix-beside-fix" for m in miss):
        miss.append("no-fix-beside-fix at k: " + ", ".join(str(k) for k in lack))
    if names is not None:
        unknown = [r["id"] for r in rows if r["id"].split("::")[-1].split(".")[-1] not in names]
        if unknown:
            miss.append("ids that are no test of the stage: " + " ".join(unknown[:6]))
    if limits:
        want = set(limits)
        hard = set()
        for r in rows:
            if r["category"] == "hard-search":
                hard |= _row_limits(r, want)
        if any(r["category"] == "hard-search" for r in rows) and want - hard:
            miss.append("hard-search at the declared limit(s): " + ", ".join(sorted(want - hard))
                        + " (a hard-search test names the limits it tries: '| limits: NAME, ...')")
        if any(r["category"] == "bounds" for r in rows) and not any(
                r["category"] == "bounds" and want <= _row_limits(r, want) for r in rows):
            miss.append("bounds at once: no bounds test tries every declared limit together (" + ", ".join(sorted(want))
                        + "): '| limits: all' on the test that does")
    return miss


def seal_commit(repo, n, rev="HEAD"):
    """The valid seal of stage n reachable from rev: {"commit","at","rows","tests","id","repair"} of the FIRST (oldest)
    verifier commit whose subject is 'SEAL stage n' and whose battery file names every category; None when there is
    none. A later seal never replaces it: one seal per stage, the first valid one counts (MODELO_V12 A3, D4).
    R-52 (ANALISIS_RUN5): "tests" is the commit whose stage-n/tests the readiness tool runs: the seal's own, or the
    tests of its one valid repair (seal_repair); "id" names the pair for the receipts (the seal, or SEAL+TESTS)."""
    try:
        rc, o = git_try(repo, "log", "--reverse", "--author=" + VERIFIER, f"--grep=^SEAL stage {int(n)}$", "--format=%H %ct", rev)
        for l in o.splitlines() if rc == 0 else []:
            h, ct = l.split()
            rows, errors = parse_battery(show(repo, h, battery_path(n)) or "")
            if rows and not errors and not battery_missing(rows, test_names(repo, n, h), limit_names(read_limits(repo, n, h))):
                rep = seal_repair(repo, n, h, rows, rev)
                return {"commit": h, "at": int(ct), "rows": rows, "repair": rep,
                        "tests": rep["tests"] if rep else h, "id": f"{h}+{rep['tests']}" if rep else h}
    except Exception:  # noqa: BLE001
        pass
    return None


# R-51, R-52 (ANALISIS_RUN5 F1): a sealed test that breaks by itself, before it reaches the product.
REPAIR_SUBJECT = "SEAL stage {n} repair"
BROKEN_EXCEPTIONS = ("TypeError", "NameError", "ImportError", "ModuleNotFoundError", "SyntaxError", "IndentationError",
                     "UnboundLocalError", "TabError")
PROBE_URL = "http://127.0.0.1:9"   # the discard port: nothing answers, so a sound test can only fail on the connection


def repair_path(n):
    return f"verification/seal-repair-{int(n)}.json"


def broken_line(line):
    """True when a failure line is the test's own fault while no product answers: an exception of BROKEN_EXCEPTIONS
    that is not about a missing answer (NoneType, a helper that swallowed the connection error)."""
    m = re.match(r"^\s*(?:[\w.]+\.)?(\w+)(?::|$)", str(line or ""))
    return bool(m) and m.group(1) in BROKEN_EXCEPTIONS and "NoneType" not in str(line)


def battery_key(rows):
    return sorted((r["id"], r["category"], r["k"], tuple(r["limits"] or ())) for r in rows or [])


def seal_repair(repo, n, seal, rows, rev="HEAD"):
    """The one valid repair of the seal of stage n (R-52), or None: the FIRST verifier commit after the seal whose
    subject is 'SEAL stage n repair' and whose file verification/seal-repair-n.json is a receipt signed by the
    definition tool (dfdefine repair) naming this seal and a tests commit that is in the history of the repair, has
    the same battery rows and the same test names as the seal. Only the first VALID one counts: an invalid one
    (unsigned, another seal, other rows) is skipped, and any after the first valid one is ignored."""
    import json
    try:
        rc, o = git_try(repo, "log", "--reverse", "--author=" + VERIFIER, f"--grep=^{REPAIR_SUBJECT.format(n=int(n))}$",
                        "--format=%H %ct", f"{seal}..{rev}")
        for line in (o.splitlines() if rc == 0 else []):
            h, ct = line.split()
            try:
                d = json.loads(show(repo, h, repair_path(n)) or "{}")
            except ValueError:
                continue
            if not (KIT.signed(d) and int(d.get("stage") or 0) == int(n) and d.get("seal") == seal and d.get("broken")):
                continue
            t = str(d.get("tests") or "")
            if git_try(repo, "merge-base", "--is-ancestor", t, h)[0] != 0:
                continue
            trows, terr = parse_battery(show(repo, t, battery_path(n)) or "")
            if terr or battery_key(trows) != battery_key(rows) or test_names(repo, n, t) != test_names(repo, n, seal):
                continue
            return {"commit": h, "at": int(ct), "tests": t, "broken": list(d.get("broken") or [])}
    except Exception:  # noqa: BLE001
        return None
    return None


def seal_min():
    return _env_num("DF_SEAL_MIN", 45)


def seal_state(repo, n, at=None):
    """{"seal": seal_commit or None, "minutes": minutes since the STAGE commit (None without one), "due": past the seal
    time with no seal, "missing": what the battery in HEAD lacks to be sealed}. Never raises."""
    st = {"seal": None, "minutes": None, "due": False, "missing": []}
    try:
        st["seal"] = seal_commit(repo, n)
        sc = stage_commit(repo, n)
        t = now() if at is None else at
        if sc:
            st["minutes"] = int((t - sc[1]) // 60)
        rows, errors = parse_battery(show(repo, "HEAD", battery_path(n)) or "")
        st["missing"] = errors[:3] + battery_missing(rows, test_names(repo, n), limit_names(read_limits(repo, n)))
        st["due"] = st["seal"] is None and st["minutes"] is not None and st["minutes"] >= seal_min()
    except Exception:  # noqa: BLE001
        pass
    return st


def product_tree(repo, rev, n):
    """Hash of stage-n outside its tests folder at rev (the product a READY carries), or None. Two revisions with the
    same product have the same hash."""
    import hashlib
    t = stage_tree(repo, rev, n)
    if t is None:
        return None
    h = hashlib.sha1()
    for p in sorted(t):
        h.update(f"{p} {t[p]}\n".encode())
    return h.hexdigest()


RUN_STALE_S = 120


def run_state(d):
    """'done', 'running' or 'not measured' for a receipt of a measurement: done only with state done; running while its
    heartbeat is fresh (DF_RUN_STALE_S, 120 s) and its process lives; anything else, a cut measurement, is not measured."""
    if not isinstance(d, dict):
        return "not measured"
    if d.get("state") == "done":
        return "done"
    if d.get("state") == "running":
        try:
            beat = float(d.get("beat") or 0)
            pid = int(d.get("pid") or 0)
            if pid > 0:
                os.kill(pid, 0)
                try:   # a process that ended but was not reaped yet is no longer measuring
                    with open(f"/proc/{pid}/stat", encoding="utf-8") as f:
                        if f.read().rsplit(")", 1)[-1].split()[0] == "Z":
                            return "not measured"
                except (OSError, IndexError):
                    pass
            if __import__("time").time() - beat <= _env_num("DF_RUN_STALE_S", RUN_STALE_S):
                return "running"
        except (OSError, ValueError, TypeError):
            pass
    return "not measured"


def keyed_receipt(repo, kind, key):
    """A receipt stored under <git dir>/df/<kind>/<key>.json (keyed by product tree), as a dict, or None."""
    try:
        with open(receipt_path(repo, kind, key), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else None
    except Exception:  # noqa: BLE001
        return None


def ready_receipt(repo, n, rev):
    """(receipt, state) of the readiness tool for the product of rev in stage n: state 'pass', 'fail', 'running' or
    'not measured' (no receipt, or one cut before its end)."""
    tree = product_tree(repo, rev, n)
    d = keyed_receipt(repo, "ready", tree) if tree else None
    if d is None or int(d.get("stage") or 0) != int(n) or d.get("tree") != tree:   # bound to the product's tree (D9)
        return None, "not measured"
    s = run_state(d)
    if s != "done":
        return d, s
    if d.get("result") == "error" and d.get("unmeasured"):   # something was not measured: never a pass (D7, R-10)
        return d, "not measured"
    seal = seal_commit(repo, n)
    if d.get("seal") != (seal["id"] if seal else None):   # made under another seal (or repair), or before the seal (D10, R-52)
        return d, "stale seal"
    return d, ("pass" if d.get("result") == "pass" else "error" if d.get("result") == "error" else "fail")


def conformity_receipt(repo, n, rev):
    """(receipt, state) of the verifier's own conformity run for the product of rev: as ready_receipt."""
    tree = product_tree(repo, rev, n)
    d = keyed_receipt(repo, "conformity", tree) if tree else None
    if d is None or int(d.get("stage") or 0) != int(n) or d.get("tree") != tree:   # bound to the product's tree (D9)
        return None, "not measured"
    s = run_state(d)
    if s != "done":
        return d, s
    return d, ("pass" if d.get("result") == "pass" else "fail")


def case_receipts(repo, n=None):
    """Every receipt of the case tool (newest first), each with "state" from run_state as "run"."""
    res = []
    try:
        folder = os.path.dirname(receipt_path(repo, "case", "x"))
        for f in os.listdir(folder):
            if not f.endswith(".json"):
                continue
            try:
                d = json.load(open(os.path.join(folder, f), encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if not isinstance(d, dict) or (n is not None and int(d.get("stage") or 0) != int(n)):
                continue
            d["run"] = run_state(d)
            d["file"] = f
            res.append(d)
    except Exception:  # noqa: BLE001
        pass
    res.sort(key=lambda d: float(d.get("started") or 0), reverse=True)
    return res


def _case_states(repo, n):
    """[(case receipt, open?)] of the cases of stage n that said BLOCK (done), newest case first, one per id. A case is
    open until a later readiness run passed it in its cases step; a case that was cleared stays a regression test:
    the readiness tool replays it, and a later run in which it fails again opens it once more (MODELO_V12 §11.47)."""
    res = []
    try:
        cases = case_receipts(repo, n)
        readies = []
        folder = os.path.dirname(receipt_path(repo, "ready", "x"))
        for f in os.listdir(folder) if os.path.isdir(folder) else []:
            d = keyed_receipt(repo, "ready", f[:-5]) if f.endswith(".json") else None
            if d and int(d.get("stage") or 0) == int(n) and run_state(d) == "done":
                readies.append(d)
        readies.sort(key=lambda d: float(d.get("started") or 0))
        seen = set()
        for c in cases:
            if c["run"] != "done" or c.get("result") != "block" or c.get("id") in seen:
                continue
            seen.add(c.get("id"))
            state = True
            for d in readies:   # oldest first: the latest readiness run that replayed it decides
                if float(d.get("started") or 0) <= float(c.get("started") or 0):
                    continue
                step = next((s for s in d.get("steps") or [] if s.get("name") == "cases"), None)
                item = (step.get("items") or {}).get(c.get("id")) if step else None
                if item == "ok":
                    state = False
                elif isinstance(item, str) and item.startswith("fail"):
                    state = True
            res.append((c, state))
    except Exception:  # noqa: BLE001
        pass
    return res


def open_cases(repo, n, rev=None):
    """Cases of stage n that said BLOCK (done) and are open: no later readiness run passed them, or the latest one that
    replayed them failed them again (a case once cleared is reopened, MODELO_V12 §11.47). [receipt]."""
    return [c for c, o in _case_states(repo, n) if o]


def cleared_cases(repo, n):
    """Cases of stage n that said BLOCK and a later readiness run cleared: regression tests, replayed by every readiness
    run (MODELO_V12 §11.47). [receipt]."""
    return [c for c, o in _case_states(repo, n) if not o]


# The one ref besides a statement id that a finding without a case may carry: the interface (its findings block as in
# v11, MODELO_V12 A8). The refs quality and shape cite no statement: their exemption is not checked, so they are late.
LATE_EXEMPT_REFS = ("interface",)
# The case tool applies only to the families the worlds and the limit run can show: hard search and limits (MODELO_V12
# A3). A family is one of them when a word of it (split on spaces, '-', '_', '/') is one of these, or it is the
# battery's no-fix-beside-fix category (a load cap beside an element with no fix). Any other family (conformity,
# documentation, interface, ...) never asks for a case, sealed or not, and blocks as it always did.
CASE_FAMILY_WORDS = ("search", "limit", "limits", "bound", "bounds", "load", "latency", "timing")


def case_family(family):
    """True when a finding's family is one the case tool judges (hard search or limits)."""
    f = (family or "").strip().lower()
    return f == "no-fix-beside-fix" or any(w in CASE_FAMILY_WORDS for w in re.split(r"[\s\-_/]+", f) if w)


def frozen_statements_rev(repo, k):
    """The commit at which the statement list of stage k is read for the exemptions: the list as it stood at the STAGE
    commit of stage k (the STAGE commit itself when it carries the list, else the first commit of the list after it,
    and only if that commit comes before the seal of stage k: a list first committed after the seal gives no
    exemption); without a STAGE commit, the first commit of the list (before the seal). A list edited later does not
    widen the exemptions (MODELO_V12 §11.30, §11.46, §11.49). None when there is no such list."""
    path = statements_path(k)
    sc = stage_commit(repo, k)
    if sc and show(repo, sc[0], path) is not None:
        return sc[0]
    rng = [f"{sc[0]}..HEAD"] if sc else ["HEAD"]
    rc, o = git_try(repo, "log", "--reverse", "--format=%H", *rng, "--", path)
    first = (o.split() or [None])[0] if rc == 0 else None
    seal = seal_commit(repo, k) if first else None
    if first and seal and git_try(repo, "merge-base", "--is-ancestor", first, seal["commit"])[0] != 0:
        return None   # first committed after the seal (or beside it): no exemption stands on it
    return first


def statement_texts(repo, n, rev="HEAD"):
    """{id: text} of the statement lists of stages 1..n, each as frozen (frozen_statements_rev): the ids a finding
    without a case may cite, and the text a conformity finding quotes. rev: the newest commit considered."""
    texts = {}
    for k in range(1, int(n) + 1):
        try:
            h = frozen_statements_rev(repo, k)
            if not h or (rev != "HEAD" and git_try(repo, "merge-base", "--is-ancestor", h, rev)[0] != 0):
                continue
            items, _e = parse_statements(show(repo, h, statements_path(k)) or "", k)
        except Exception:  # noqa: BLE001
            continue
        for x in items:
            texts.setdefault(x["id"], x["text"])
    return texts


def statement_ids(repo, n, rev="HEAD"):
    """The ids of the statement lists of stages 1..n, each as frozen (statement_texts)."""
    return set(statement_texts(repo, n, rev))


def _ids_texts(repo, n, ids):
    if ids is None:
        return statement_texts(repo, n)
    return ids if isinstance(ids, dict) else {i: None for i in ids}


# A conformity finding quotes the words of the statement it breaks: "...", «...» or “...” (MODELO_V12 §11.46).
QUOTED = re.compile(r'"([^"]{3,})"|«([^»]{3,})»|“([^”]{3,})”')
CONFORMITY_WORDS = ("conformity", "conformance", "conform")


def _norm(t):
    return " ".join(str(t or "").lower().split())


def battery_families(repo, n):
    """{test id: category} of the battery of stage n: the sealed rows and the battery file in HEAD (the family of a
    finding that names a battery test is the battery's, whatever the verdict says, MODELO_V12 §11.46)."""
    fam = {}
    try:
        rows, _e = parse_battery(show(repo, "HEAD", battery_path(n)) or "")
        for r in rows:
            fam[r["id"]] = r["category"]
        for r in (seal_commit(repo, n) or {}).get("rows") or []:
            fam[r["id"]] = r.get("category") or fam.get(r["id"])
    except Exception:  # noqa: BLE001
        pass
    return fam


def finding_family(f, battery=None):
    """The family the tool gives a finding (MODELO_V12 §11.46): a battery test's own category (a hard-search or
    limits test cannot be relabelled conformity); else what the verdict writes."""
    cat = (battery or {}).get(f["id"])
    if cat and case_family(cat):
        return cat
    return f["family"]


def exempt_why(f, texts, battery=None):
    """None when a finding's exemption from the case tool is checked (MODELO_V12 A3, D3, §11.46), else why not:
    - a ref that is an id of the frozen statement lists permits any family the case tool does not judge; a
      finding of any family but interface and tool also quotes ("...") 8 words in a row of that statement (all of
      it when shorter, §11.56(a));
    - the ref interface permits interface findings (they block as in v11, A8), never conformity;
    - any other ref (quality, shape, an id added after the STAGE or the seal) is no ground."""
    fam = finding_family(f, battery)
    if case_family(fam):
        return None   # late by its family (late_findings), not by its exemption
    ref = f["ref"].strip()
    conf = any(w in _norm(fam) for w in CONFORMITY_WORDS)
    if ref.lower() in LATE_EXEMPT_REFS:
        return f"the ref {ref} permits an interface finding, never {fam}" if conf else None
    if ref not in texts:
        return f"cites {short(ref, 30)}, no id of the statement list"
    if _norm(fam) not in UNQUOTED_FAMILIES:
        # §11.56(a), A5: every family but interface and tool that cites a statement quotes it: QUOTE_MIN words in a
        # row of that statement (all of it when it is shorter), not a word that happens to be in it.
        stmt = texts.get(ref)
        quotes = [next(g for g in m.groups() if g) for m in QUOTED.finditer(f.get("summary") or "")]
        sw = _words(stmt) if stmt is not None else None
        need = min(QUOTE_MIN, len(sw)) if sw else QUOTE_MIN
        if not quotes:
            return (f"is {fam} on {ref} and quotes no words of it (write in quotes the {need} or more words in a row "
                    f"of the statement it breaks)")
        if not any(_quote_in(q, sw, need) for q in quotes):
            return (f"is {fam} on {ref} and quotes no {need} words in a row of it ({short(quotes[0], 40)!r}; "
                    f"MODELO_V12 §11.56(a))")
    return None


# §11.56(a): the family that cites a statement without quoting it (interface, R-36: its detections decide), and the length of a quote.
UNQUOTED_FAMILIES = ("interface",)   # B2: the tool family quotes too
QUOTE_MIN = 8


def _words(t):
    return re.findall(r"[a-z0-9]+(?:['’-][a-z0-9]+)*", str(t or "").lower())


def _quote_in(q, sw, need):
    """True when the quote q has at least `need` words and they stand in a row in the statement's words sw (sw None:
    the statement's text is not known, only the length counts)."""
    qw = _words(q)
    if len(qw) < need:
        return False
    if sw is None:
        return True
    return any(sw[i:i + len(qw)] == qw for i in range(len(sw) - len(qw) + 1))


def exempt_unchecked(repo, n, findings, ids=None, battery=None):
    """Findings that claim the exemption from the case tool (a family the case tool does not judge) without a checked
    ground (exempt_why): each a copy with "why". ids: the frozen statement texts ({id: text}) or ids."""
    texts = _ids_texts(repo, n, ids)
    battery = battery_families(repo, n) if battery is None else battery
    res = []
    for f in findings:
        why = exempt_why(f, texts, battery)
        if why:
            res.append(dict(f, why=why))
    return res


def late_findings(repo, n, findings, seal=None, ids=None, battery=None):
    """Findings of a verdict that are late: of a hard-search or limits family (finding_family: the battery's own
    category first) and not named by the seal of stage n (without a seal, every such finding), whatever their ref;
    and the findings whose exemption is not checked (exempt_unchecked). A finding of another family that has its
    ground (exempt_why) is never late: it blocks as it always did."""
    seal = seal_commit(repo, n) if seal is None else seal
    sids = {r["id"] for r in (seal or {}).get("rows") or []}
    battery = battery_families(repo, n) if battery is None else battery
    loose = {(f["id"], f["ref"], f["family"]) for f in exempt_unchecked(repo, n, findings, ids, battery)}
    return [f for f in findings if (case_family(finding_family(f, battery)) and f["id"] not in sids)
            or (f["id"], f["ref"], f["family"]) in loose]


def env_file_path(repo):
    try:
        rc, d = git_try(repo, "rev-parse", "--absolute-git-dir")
        return os.path.join(d.strip(), "df", "env.json") if rc == 0 else None
    except Exception:  # noqa: BLE001
        return None


# ---------------------------------------------------------------- the quality lane (MODELO_V12 R-05, R-13, R-19, R-27)
# The auditor writes an improvement as a patch of its own (audit/stage-N/patches/D<k>....patch, committed by the
# auditor: the authorship stays in git); the builder applies it to stage-N and cites it in the commit message
# ("Improvement: PATH"); the improvement tool (dfimprove) measures whether it wins and decides what the lane keeps,
# withdraws or refuses. Its receipts: <git dir>/df/gain/ID.json (a measured gain), <git dir>/df/improve/KEY.json (a
# decision: withdrawn or accepted) and <git dir>/df/lane/stage-N.json (the lane of stage N is active or closed, so a
# report tells zero withdrawals from a lane never measured). Only the tools write them.
LANE_STAGES = (3, 4)            # R-19, R-27: stages 1 and 2 have no quality lane
LANE_MIN_READINGS = 4           # per side, alternated (A5, R-13)
LANE_MIN_GAIN = 0.5             # a gain wins when it is above max(0.5, 2.8 x its standard error) (A5)
LANE_SE_FACTOR = 2.8
LANE_ATTEMPTS = 2               # measured patches per D-n (R-19)
LANE_IMPROVEMENT_BLOCKS = 1     # BLOCKs caused by an improvement before the PASS, per stage (R-19)
LANE_WITHDRAWALS = 2            # withdrawals in a row after the PASS close the lane (A4, R-13)
PATCH_RE = re.compile(r"^audit/stage-(\d+)/patches/(D(\d+)[A-Za-z0-9._-]*)\.patch$")
CITE_RE = re.compile(r"^[\s>*\-]*Improvement:\s*(audit/stage-\d+/patches/\S+?\.patch)\s*$", re.M)
AUDITOR_EMAIL = "auditor@factory.local"


def objection_s():
    """Seconds the verifier may object to an improvement after its READY: DF_OBJECTION_MIN (15) minutes (A4)."""
    return _env_num("DF_OBJECTION_MIN", 15) * 60


def lane_reserve_s():
    """Seconds of the closing reserve before Stage ends: DF_CLOSE_RESERVE_MIN (40) minutes (A4, A6, R-14)."""
    return _env_num("DF_CLOSE_RESERVE_MIN", 40) * 60


LANE_STAGE4_FLOOR = 190         # R-26, §11.38: stage 4 always keeps a hard floor of 190 min (its fastest PASS + close)


def lane_cut(repo, n, rev="HEAD"):
    """Epoch where the quality lane of stage 3 is cut once it has its first PASS (MODELO_V12 R-26, §11.38, the rule of
    modelo_v12/plan_run_suelo.py): past its PASS the stage may go on improving for 3/7 of what is left beyond what
    stage 4 holds (A13_HELD of the specification tool, 265 min) and stage 3's close (the closing reserve, 40 min),
    never into stage 4's hard floor of 190 min (the lane ends by Run ends less 190 min less the close), never before the
    PASS. None for another stage, before the PASS or without a Run ends line."""
    try:
        if int(n) != 3:
            return None
        fp, re_ = first_pass(repo, 3, rev), run_ends(repo, rev)
        if fp is None or re_ is None:
            return None
        import importlib.machinery, importlib.util
        ld = importlib.machinery.SourceFileLoader("_dfspec_mod", os.path.join(os.path.dirname(os.path.realpath(__file__)), "dfspec"))
        S = importlib.util.module_from_spec(importlib.util.spec_from_loader("_dfspec_mod", ld)); ld.exec_module(S)
        held4, split = S.A13_HELD[4] * 60, S.A13_SPLIT
        p, close = fp["at"], lane_reserve_s()
        spare = re_ - p - held4 - close
        cut = p + max(0.0, spare) * split[0] / sum(split)
        floor4 = getattr(S, "A13_FLOOR4", LANE_STAGE4_FLOOR)   # the specification tool's figure is the one source
        return max(p, min(cut, re_ - floor4 * 60 - close))
    except Exception:  # noqa: BLE001
        return None


def lane_threshold(se):
    """The gain an improvement must beat: max(0.5, 2.8 x se) (se None: 0.5)."""
    return max(LANE_MIN_GAIN, LANE_SE_FACTOR * se) if se is not None else LANE_MIN_GAIN


def lane_decision(diffs):
    """The gate's rule on K paired differences (with - without the patch) (A5, R-13): gain = their mean, se = their sample
    standard deviation / sqrt(K), threshold = max(0.5, 2.8 x se); "win" only when the gain is strictly above it.
    {"gain", "se", "threshold", "result": "win" | "no gain"}."""
    import statistics
    k = len(diffs)
    mean = sum(diffs) / k
    se = statistics.stdev(diffs) / k ** 0.5 if k > 1 else None
    thr = lane_threshold(se)
    return {"gain": mean, "se": se, "threshold": thr, "result": "win" if mean > thr else "no gain"}


# ---------------------------------------------------------------- the paired rule (MODELO_V12 §11.57 h; C5 and C7)
# The full measure is deterministic from stage 2 (the product decides by a budget of steps, not by the clock): what varies
# is the score between seeds. So, once two readings of the anchor under different load give the same score on every
# seed, one reading per revision is enough, always on the SAME seeds, and the decision is the paired difference seed by
# seed: a win when the mean goes up and no more than DF_PAIRED_WORSE_MAX (1) of the DF_PAIRED_SEEDS (6) seeds is worse.
# When the two readings of the anchor differ, the rule falls back to LANE_MIN_READINGS (4) readings per side with the
# rule each caller had (C5: lane_decision; C7: the candidate not below the anchor). The numbers are the operator's.
def paired_seeds():
    return int(KIT.operator_num("DF_PAIRED_SEEDS"))


def paired_worse_max():
    return int(KIT.operator_num("DF_PAIRED_WORSE_MAX"))


def paired_tol():
    return float(KIT.operator_num("DF_PAIRED_TOL"))


def reading_load():
    """The machine's load (1 min) when a reading is taken: the two readings of the anchor are compared under it."""
    try:
        return round(os.getloadavg()[0], 2)
    except OSError:
        return None


def anchors_agree(r1, r2, tol=None):
    """True when two readings of the anchor ({seed: score}, more is better) give the same score on the same seeds
    (within DF_PAIRED_TOL): the measure is deterministic and the paired rule may be used (I17/I18 = 0)."""
    tol = paired_tol() if tol is None else tol
    if not r1 or not r2 or set(r1) != set(r2):
        return False
    return all(abs(float(r1[k]) - float(r2[k])) <= tol + 1e-9 for k in r1)


def paired_decision(a, b, tol=None, worse_max=None):
    """The paired difference seed by seed of one reading of each side ({seed: score}, more is better, the SAME seeds):
    {"mean", "worse", "seeds", "diffs", "result": "win" | "no gain", "text"}. A win when the mean of the differences is
    above 0 and no more than DF_PAIRED_WORSE_MAX seeds are worse (by more than DF_PAIRED_TOL). Different seeds: no gain."""
    tol = paired_tol() if tol is None else tol
    worse_max = paired_worse_max() if worse_max is None else worse_max
    if not a or not b or set(a) != set(b):
        return {"mean": None, "worse": None, "seeds": 0, "diffs": {}, "result": "no gain",
                "text": "the two readings are not on the same seeds: no paired difference"}
    diffs = {k: float(b[k]) - float(a[k]) for k in sorted(a)}
    mean = sum(diffs.values()) / len(diffs)
    worse = sum(1 for v in diffs.values() if v < -tol - 1e-9)
    win = mean > 1e-9 and worse <= worse_max
    return {"mean": mean, "worse": worse, "seeds": len(diffs), "diffs": diffs, "result": "win" if win else "no gain",
            "text": (f"paired difference over {len(diffs)} seeds: mean {mean:+.3f}, {worse} seed(s) worse "
                     f"(at most {worse_max} of {paired_seeds()}): {'win' if win else 'no gain'}")}


def paired_plan(a_reads, b_reads):
    """What the paired rule needs next and what it decides, from the readings of each side so far (lists of
    {seed: score}; side A the anchor, B the other): {"mode": "check" | "paired" | "fallback", "need_a", "need_b",
    "decision"}. check: the anchor needs its second reading; paired: the two agree (one reading of B); fallback: they
    differ, LANE_MIN_READINGS per side (the caller's own rule decides, decision None)."""
    na, nb = len(a_reads), len(b_reads)
    if na < 2:
        return {"mode": "check", "need_a": 2 - na, "need_b": max(0, 1 - nb), "decision": None}
    if anchors_agree(a_reads[0], a_reads[1]):
        if nb < 1:
            return {"mode": "paired", "need_a": 0, "need_b": 1, "decision": None}
        return {"mode": "paired", "need_a": 0, "need_b": 0, "decision": paired_decision(a_reads[0], b_reads[0])}
    k = LANE_MIN_READINGS
    return {"mode": "fallback", "need_a": max(0, k - na), "need_b": max(0, k - nb), "decision": None}


def _lane_files(repo, kind, n=None):
    """Receipts under <git dir>/df/<kind>/ as dicts (with "file"), oldest first by "started"/"at"."""
    res = []
    try:
        folder = os.path.dirname(receipt_path(repo, kind, "x"))
        for f in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
            if not f.endswith(".json"):
                continue
            try:
                with open(os.path.join(folder, f), encoding="utf-8") as fh:
                    d = json.load(fh)
            except (OSError, ValueError):
                continue
            if isinstance(d, dict) and (n is None or int(d.get("stage") or 0) == int(n)):
                d["file"] = f
                res.append(d)
    except Exception:  # noqa: BLE001
        pass
    res.sort(key=lambda d: float(d.get("started") or d.get("t") or 0))
    return res


def gain_receipts(repo, n):
    """The improvement tool's gain receipts of stage n, oldest first, each with "run" (run_state)."""
    res = _lane_files(repo, "gain", n)
    takes = None
    for d in res:
        d["run"] = run_state(d)
        if d["run"] == "done":   # a finished gain counts only on its takes of the improvement tool (§11.50 a)
            takes = lock_log_takes() if takes is None else takes
            if receipt_take(d, takes)[0] == "no":
                d["run"] = "not measured"
                d["why_not"] = receipt_take(d, takes)[1]
    return res


def lane_signal(repo, n):
    """The lane signal of stage n (<git dir>/df/lane/stage-n.json) or None. It counts only signed by the tools (the
    kit's key, MODELO_V12 §11.50 a): one written by hand is no signal."""
    d = keyed_receipt(repo, "lane", f"stage-{int(n)}")
    return d if d and int(d.get("stage") or 0) == int(n) and KIT.signed(d) else None


def write_lane_signal(repo, n, state, reason=None):
    """Mark the lane of stage n active or closed. A closed lane stays closed; never raises."""
    try:
        old = lane_signal(repo, n)
        if old and old.get("state") == "closed":
            return old
        if old and old.get("state") == state and old.get("reason") == reason:
            return old
        d = {"tool": "dfimprove", "stage": int(n), "state": state, "reason": reason,
             "since": (old or {}).get("since") or now(), "t": now()}
        if state == "closed":
            d["closed_at"] = now()
        d = KIT.sign(d)   # written outside any take: signed by the tools (MODELO_V12 §11.50 a)
        write_receipt(repo, "lane", f"stage-{int(n)}", d)
        return d
    except Exception:  # noqa: BLE001
        return None


def patch_info(repo, path, rev="HEAD"):
    """{"path", "stage", "dn", "sha" (blob), "commit", "author", "files", "text"} of an improvement patch at rev, or
    None when path is no patch of the lane or is not there."""
    m = PATCH_RE.match(path or "")
    if not m:
        return None
    text = show(repo, rev, path)
    if text is None:
        return None
    rc, blob = git_try(repo, "rev-parse", f"{rev}:{path}")
    rc2, o = git_try(repo, "log", "-1", "--format=%H %ae", rev, "--", path)
    h, _, ae = (o.strip().partition(" ") if rc2 == 0 else ("", "", ""))
    files = patch_files(text)
    return {"path": path, "stage": int(m.group(1)), "dn": f"D{int(m.group(3))}", "sha": blob.strip() if rc == 0 else None,
            "commit": h or None, "author": ae.strip() or None, "files": files, "text": text, "key": patch_key(text)}


def patch_files(text):
    """The files a patch changes (its '--- a/' and '+++ b/' lines)."""
    return sorted({f for f in re.findall(r"^(?:\+\+\+ b/|--- a/)(\S+)", text or "", re.M) if f != "/dev/null"})


def patch_key(text):
    """The change a patch makes, whatever its name, its D-n or its header lines: a hash of the files it changes and of
    its added and removed lines (MODELO_V12 §11.52 a: a withdrawn patch does not come back under another name)."""
    import hashlib
    body = [l for l in (text or "").splitlines()
            if l[:1] in ("+", "-") and not l.startswith("+++ ") and not l.startswith("--- ")]
    return hashlib.sha1(("\n".join(patch_files(text)) + "\0" + "\n".join(body)).encode()).hexdigest()


def improve_receipts(repo, n):
    """The lane's decision receipts of stage n (<git dir>/df/improve/*.json: withdrawn | accepted), oldest first. With the
    gain receipts they are the lane's history (§11.52 a): they only grow, and a patch file taken out of HEAD erases
    nothing of them. Only the tools' own records count (signed with the kit's key, MODELO_V12 §11.50 a): one written by
    hand is no decision."""
    return [d for d in _lane_files(repo, "improve", n) if KIT.signed(d)]


def _receipt_patch(repo, n, d):
    """patch_info of a patch the lane knows only from a receipt (its file no longer in HEAD): its text from the blob the
    receipt names, its commit and author from the commit that added it. None when the blob is not in the repository."""
    path, sha = d.get("patch") or "", d.get("sha") or ""
    m = PATCH_RE.match(path)
    if not m or int(m.group(1)) != int(n) or not re.fullmatch(r"[0-9a-f]{40}", sha):
        return None
    rc, text = git_try(repo, "cat-file", "blob", sha)
    if rc != 0:
        return None
    commit = d.get("commit")
    if not commit:
        rc2, o = git_try(repo, "log", "--all", "--format=%H", "--find-object=" + sha)
        commit = (o.split() or [None])[-1] if rc2 == 0 else None
    ae = None
    if commit:
        rc3, o = git_try(repo, "show", "-s", "--format=%ae", commit)
        ae = o.strip() if rc3 == 0 and o.strip() else None
    return {"path": path, "stage": int(n), "dn": f"D{int(m.group(3))}", "sha": sha, "commit": commit, "author": ae,
            "files": patch_files(text), "text": text, "key": patch_key(text), "gone": True}


def lane_patches(repo, n, rev="HEAD"):
    """Every patch of stage n's lane: those in audit/stage-n/patches/ at rev, then those the lane's receipts (gain/,
    improve/) name that are no longer there (§11.52 a). One per change (patch_key): a copy under another name is the
    same patch. Never raises."""
    out_, keys, shas = [], set(), set()
    try:
        for p in stage_patches(repo, n, rev):
            if p["key"] in keys:
                continue
            keys.add(p["key"]); shas.add(p["sha"]); out_.append(p)
        for d in gain_receipts(repo, n) + improve_receipts(repo, n):
            if d.get("sha") in shas:
                continue
            p = _receipt_patch(repo, n, d)
            shas.add(d.get("sha"))
            if p is None or p["key"] in keys:
                continue
            keys.add(p["key"]); out_.append(p)
    except Exception:  # noqa: BLE001
        pass
    return out_


def stage_patches(repo, n, rev="HEAD"):
    """patch_info of every patch of stage n's lane at rev (audit/stage-n/patches/)."""
    rc, o = git_try(repo, "ls-tree", "-r", "--name-only", rev, "--", f"audit/stage-{int(n)}/patches")
    out_ = []
    for p in (o.splitlines() if rc == 0 else []):
        d = patch_info(repo, p, rev)
        if d:
            out_.append(d)
    return out_


def _index_env(tmpdir):
    return dict(os.environ, GIT_INDEX_FILE=os.path.join(tmpdir, "index"))


def patch_applies(repo, treeish, text, reverse=False):
    """True when the patch applies to treeish (reverse=True: its change is already in treeish), False when not, None
    on a fault. Works on a temporary index: neither the work tree nor the repository's index is touched."""
    import tempfile, shutil
    tmp = tempfile.mkdtemp(prefix="df-lane-")
    try:
        env = _index_env(tmp)
        r = subprocess.run(["git", "-C", repo, "read-tree", treeish], capture_output=True, env=env)
        if r.returncode:
            return None
        r = subprocess.run(["git", "-C", repo, "apply", "--cached", "--check"] + (["-R"] if reverse else []) + ["-"],
                           input=(text or "").encode(), capture_output=True, env=env)
        return r.returncode == 0
    except Exception:  # noqa: BLE001
        return None
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def apply_tree(repo, treeish, text, reverse=False):
    """The tree object of treeish with the patch applied (reverse=True: taken out), written to the object store, or None
    when it does not apply."""
    import tempfile, shutil
    tmp = tempfile.mkdtemp(prefix="df-lane-")
    try:
        env = _index_env(tmp)
        for cmd, inp in ((["read-tree", treeish], None), (["apply", "--cached"] + (["-R"] if reverse else []) + ["-"], (text or "").encode()),
                         (["write-tree"], None)):
            r = subprocess.run(["git", "-C", repo] + cmd, input=inp, capture_output=True, env=env)
            if r.returncode:
                return None
        return r.stdout.decode().strip() or None
    except Exception:  # noqa: BLE001
        return None
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _is_ancestor(repo, a, b):
    return git_try(repo, "merge-base", "--is-ancestor", a, b)[0] == 0


def previous_ready(repo, n, rev, vs=None):
    """The READY a product is compared with to tell what it brings new: the newest READY commit of stage n that is an
    ancestor of rev, carries another product and was not blocked (a blocked READY's content was sent back, so it is no
    base: after a withdrawal the builder goes back to the last product that stood), or None."""
    t = product_tree(repo, rev, n)
    vs = verdicts(repo, n) if vs is None else vs
    blocked = {v["rev"] for v in vs if v["result"] == "BLOCK"}
    for h in ready_commits(repo, n):
        if h != rev and h not in blocked and _is_ancestor(repo, h, rev) and product_tree(repo, h, n) != t:
            return h
    return None


def carried(repo, n, rev):
    """What rev's product carries of the lane: {"applied": patches whose change is in it, "new": those not in the
    previous READY's product, "cited": patch paths a builder commit since that READY cites, "prev": that READY}.
    Patches are read at HEAD. Never raises (empty on a fault)."""
    res = {"applied": [], "new": [], "cited": set(), "prev": None}
    try:
        prev = previous_ready(repo, n, rev)
        res["prev"] = prev
        for p in lane_patches(repo, n):
            if p["text"].strip() and patch_applies(repo, rev, p["text"], reverse=True):
                res["applied"].append(p)
                if prev is None or not patch_applies(repo, prev, p["text"], reverse=True):
                    res["new"].append(p)
        rc, o = git_try(repo, "log", "--author=" + BUILDER, "--format=%B", f"{prev}..{rev}" if prev else rev)
        res["cited"] = set(CITE_RE.findall(o if rc == 0 else ""))
    except Exception:  # noqa: BLE001
        pass
    return res


def _cites(text, files):
    """The first file of files a finding text names (its path or its file name as a word), or None."""
    for f in files:
        b = os.path.basename(f)
        if f in text or re.search(r"(?<![\w./-])" + re.escape(b) + r"(?![\w-])", text):
            return f
    return None


def _ready_time(repo, rev):
    rc, o = git_try(repo, "show", "-s", "--format=%ct", rev)
    return int(o.strip()) if rc == 0 and o.strip().isdigit() else None


def _decision_key(n, patch, ready):
    return f"s{int(n)}-{str(patch.get('sha') or 'x')[:12]}-{str(ready)[:12]}"


def withdrawn_in_a_row(events):
    """Withdrawals in a row at the end of the lane's decided events (withdrawn | accepted), counting only those after
    the PASS (MODELO_V12 R-13, §11.51 G-C (7)): a withdrawal before the PASS is the one BLOCK an improvement may cause
    there (R-19), never one of the two that close the lane."""
    run = 0
    for ev in reversed([e for e in events if e["phase"] == "after PASS" and e["state"] in ("withdrawn", "accepted")]):
        if ev["state"] != "withdrawn":
            break
        run += 1
    return run


def lane_events(repo, n, at=None, write=True):
    """The lane's decisions in stage n, from git and the receipts: {"anchor": the first PASS's READY or None,
    "events": [{"ready", "patch", "dn", "phase", "state" (withdrawn | accepted | pending | objected late | refused),
    "reason"}], "improvement_blocks": [events], "withdrawn_run": withdrawals in a row at the end after the PASS}.
    With write, a withdrawal or an acceptance is written as a receipt (<git dir>/df/improve/KEY.json). Never raises."""
    res = {"anchor": None, "anchor_tree": None, "events": [], "improvement_blocks": [], "withdrawn_run": 0}
    try:
        t = now() if at is None else at
        vs = verdicts(repo, n)
        fp = first_pass(repo, n, vs=vs)
        if fp:
            res["anchor"], res["anchor_tree"] = fp["rev"], product_tree(repo, fp["rev"], n)
        win = objection_s()
        for h in reversed(ready_commits(repo, n)):   # oldest first
            c = carried(repo, n, h)
            if not c["new"]:
                continue
            p = c["new"][0]
            rt = _ready_time(repo, h) or 0
            after = fp is not None and rt > fp["at"]
            own = [v for v in vs if v["rev"] == h]
            ev = {"ready": h, "patch": p["path"], "sha": p["sha"], "key": p["key"], "dn": p["dn"], "files": p["files"],
                  "phase": "after PASS" if after else "before PASS", "state": None, "reason": None, "t": rt}
            if not after:
                blk = next((v for v in own if v["result"] == "BLOCK"), None)
                if blk is None:
                    continue    # it travels; a PASS of this READY makes it part of the anchor
                hit = None
                for line in re.findall(r"^[\s>*\-]*finding:.*$", blk.get("body") or "", re.M):
                    f = _cites(line, p["files"])
                    if f:
                        hit = (line.strip(), f)
                        break
                if hit is None:
                    continue    # the BLOCK is not the improvement's: it stays
                ev.update(state="withdrawn", reason=f"a finding of the BLOCK of READY {h[:12]} touches {hit[1]} of the patch: it leaves the next READY")
            else:
                blk = [v for v in own if v["result"] == "BLOCK"]
                inwin = [v for v in blk if v["at"] <= rt + win and v["finding_lines"] > 0]
                if inwin:
                    ev.update(state="withdrawn", reason=f"objection of the verifier (VERDICT BLOCK {int(round((inwin[-1]['at'] - rt) / 60))} min after the READY)")
                elif t < rt + win:
                    ev.update(state="pending", reason=f"objection window open until {iso(rt + win)}")
                elif blk:
                    ev.update(state="objected late", reason="a BLOCK after the objection window: no withdrawal, and the close does not take it")
                else:
                    why = lane_admits(repo, n, h, p, anchor_tree=res["anchor_tree"])
                    ev.update(state="refused" if why else "accepted", reason=why or "won over the anchor, ready passed, no objection in the window")
            res["events"].append(ev)
            if write and ev["state"] in ("withdrawn", "accepted"):
                key = _decision_key(n, p, h)
                if not KIT.signed(keyed_receipt(repo, "improve", key)):   # a record by hand is replaced (§11.50 a)
                    write_receipt(repo, "improve", key, KIT.sign({"tool": "dfimprove", "stage": int(n), "state": ev["state"], "patch": p["path"],
                                                          "sha": p["sha"], "key": p["key"], "commit": p.get("commit"), "dn": p["dn"],
                                                          "ready": h, "phase": ev["phase"], "reason": ev["reason"], "t": t,
                                                          "ready_t": rt}))
        # The history is the receipts' (§11.52 a): a decision recorded once stays, whatever HEAD holds now. A withdrawal
        # recorded stays a withdrawal; a decision the receipts hold and git no longer shows is added as it was recorded.
        got = {(e["ready"], e["sha"]): e for e in res["events"]}
        for d in improve_receipts(repo, n):
            if d.get("state") not in ("withdrawn", "accepted") or not d.get("ready"):
                continue
            e = got.get((d["ready"], d.get("sha")))
            if e is not None:
                if d["state"] == "withdrawn" and e["state"] != "withdrawn":
                    e.update(state="withdrawn", reason=d.get("reason") or "withdrawn (receipt)", phase=d.get("phase") or e["phase"])
                continue
            kp = _receipt_patch(repo, n, d) or {}
            e = {"ready": d["ready"], "patch": d.get("patch"), "sha": d.get("sha"), "key": d.get("key") or kp.get("key"),
                 "dn": d.get("dn"), "files": kp.get("files") or [], "phase": d.get("phase") or "before PASS",
                 "state": d["state"], "reason": d.get("reason"),
                 "t": d.get("ready_t") or _ready_time(repo, d["ready"]) or float(d.get("t") or 0)}
            got[(e["ready"], e["sha"])] = e
            res["events"].append(e)
        res["events"].sort(key=lambda e: float(e.get("t") or 0))
        res["improvement_blocks"] = [e for e in res["events"] if e["phase"] == "before PASS" and e["state"] == "withdrawn"]
        res["withdrawn_run"] = withdrawn_in_a_row(res["events"])
    except Exception:  # noqa: BLE001
        pass
    return res


def gain_wins(d):
    """True when a gain receipt is a win by the improvement tool's rule (MODELO_V12 §11.51 G-C (1), (9), §11.57 h): written
    by dfimprove, done, and, recomputed here from its readings: with the paired rule (its two readings of side A agree)
    the paired difference seed by seed (mean up, at most DF_PAIRED_WORSE_MAX seeds worse); else the mean of its K >= 4
    paired differences above max(0.5, 2.8 x SE), SE = their deviation / sqrt(K). A keep of the cycle tool (2 x SE) is the auditor's exploration filter only:
    it lets nothing into the product."""
    try:
        if not isinstance(d, dict) or d.get("tool") != "dfimprove" or run_state(d) != "done" or d.get("result") != "win":
            return False
        if d.get("rule") == "paired":   # §11.57 h: the anchor's two readings agree, one reading with the patch
            plan = paired_plan(d.get("a_reads") or [], d.get("b_reads") or [])
            return plan["mode"] == "paired" and plan["decision"] is not None and plan["decision"]["result"] == "win"
        if d.get("rule") == "fallback" and paired_plan(d.get("a_reads") or [], d.get("b_reads") or [])["mode"] != "fallback":
            return False   # the readings say the paired rule held: a fallback decision on them is no win
        xs = [float(x) for x in d.get("diffs") or []]
        if len(xs) < LANE_MIN_READINGS:
            return False
        return lane_decision(xs)["result"] == "win"
    except Exception:  # noqa: BLE001
        return False


def gain_for(repo, n, sha, phase=None, tree=None, against=None):
    """The newest done gain receipt of stage n for the patch content sha that won (gain_wins; phase, measured tree and
    the tree it was measured against, when given), or None."""
    best = None
    for d in gain_receipts(repo, n):
        if (d["run"] == "done" and d.get("sha") == sha and gain_wins(d)
                and (phase is None or d.get("phase") == phase) and (tree is None or d.get("tree") == tree)
                and (against is None or (d.get("against") or {}).get("tree") == against)):
            best = d
    return best


def quality_patch_state(repo, n, rev, s=None):
    """Where the quality lane's patches of stage n stand for the closed revision rev (G-D, judge's answer to F5 (2): the
    close waits for every lane, §11.54(b)): {"pending": [{"patch", "why"}], "integrated": [paths], "withdrawn": [paths]}.
    A patch is withdrawn when a withdrawal receipt names it or the auditor took its file out of HEAD; integrated when rev
    carries it and no objection window of its READY is still open; settled ("measured") when rev does not carry it but the
    improvement tool recorded a measure of it (a done gain receipt, win or no gain: the judge's answer, F7 (1)); else
    pending (never measured nor withdrawn, or the verifier may still object to it). s: a lane_state() already read. Never raises."""
    res = {"pending": [], "integrated": [], "withdrawn": [], "measured": []}
    try:
        s = s if s is not None else lane_state(repo, n, write=False)
        measured = {x for d in gain_receipts(repo, n) if d.get("run") == "done" for x in (d.get("sha"), d.get("key")) if x}
        evs = s.get("events") or []
        out_keys = {d.get("key") for d in improve_receipts(repo, n) if d.get("state") == "withdrawn"} | \
            {e.get("key") for e in evs if e.get("state") == "withdrawn"}
        for p in lane_patches(repo, n):
            if p.get("gone") or p["key"] in out_keys:
                res["withdrawn"].append(p["path"])
                continue
            open_ = [e for e in evs if e.get("key") == p["key"] and e.get("state") == "pending"]
            if patch_applies(repo, rev, p["text"], reverse=True):
                if open_:
                    res["pending"].append({"patch": p["path"], "why": f"{p['path']}: {open_[-1]['reason']}"})
                else:
                    res["integrated"].append(p["path"])
            elif p["sha"] in measured or p["key"] in measured:
                res["measured"].append(p["path"])   # the judge (F7 (1)): a recorded measure, gain or not, settles it
            else:
                res["pending"].append({"patch": p["path"], "why": f"{rev[:12]} does not carry {p['path']}, the lane never measured it and did not withdraw it"})
    except Exception:  # noqa: BLE001
        pass
    return res


def lane_admits(repo, n, rev, p, anchor_tree=None):
    """Why the gate does not take the improvement p that rev carries after the PASS (None when it does): ready passes
    on the product (ready in the gate) and a gain receipt of the patch measured on that very product won over the
    anchor."""
    d, st = ready_receipt(repo, n, rev)
    if st != "pass":
        return f"no passing readiness receipt for the product ({st})"
    g = gain_for(repo, n, p["sha"], "after PASS", tree=product_tree(repo, rev, n), against=anchor_tree)
    if g is None:
        return "no gain receipt of this product that wins over the anchor (dfimprove measure)"
    return None


def lane_state(repo, n, at=None, write=True):
    """Where the quality lane of stage n stands: lane_events() plus {"phase", "closed" (why, or None), "signal"}.
    Closed: no lane in this stage (stages 3 and 4 only), the cycle tool closed it (stagnation, R-27), two withdrawals
    in a row after the PASS (R-13), or the closing reserve before Stage ends (A6). With write, the signal receipt says
    active or closed. Never raises."""
    n = int(n)
    t = now() if at is None else at
    s = lane_events(repo, n, t, write)
    s["phase"] = "after PASS" if s["anchor"] else "before PASS"
    s["closed"] = None
    try:
        sig = lane_signal(repo, n)
        if n not in LANE_STAGES:
            s["closed"] = f"stage {n} has no quality lane (stages {LANE_STAGES[0]} and {LANE_STAGES[1]} only)"
        elif s["phase"] == "before PASS" and lanes_after_pass():
            s["closed"] = "the lane opens only after the first PASS (R-60, DF_LANES_AFTER_PASS=1)"
            s["signal"] = sig
            return s   # no closed signal is written: it must not outlive the PASS
        elif sig and sig.get("state") == "closed":
            s["closed"] = sig.get("reason") or "closed"
        elif s["withdrawn_run"] >= LANE_WITHDRAWALS:
            s["closed"] = f"{s['withdrawn_run']} improvements withdrawn in a row after the PASS"
        elif lane_stagnation(repo, n):
            s["closed"] = lane_stagnation(repo, n)
        else:
            se, cut = stage_ends(repo, n), lane_cut(repo, n)
            if se is not None and t >= se - lane_reserve_s():
                s["closed"] = f"the closing reserve: {int(lane_reserve_s() / 60)} min before Stage ends {iso(se)}"
            elif cut is not None and t >= cut:
                s["closed"] = f"the 3:4 cut of stage 3's lane after its PASS at {iso(cut)} (stage 4 keeps its share and its floor of {LANE_STAGE4_FLOOR} min)"
        if write and n in LANE_STAGES:
            s["signal"] = write_lane_signal(repo, n, "closed" if s["closed"] else "active", s["closed"])
        else:
            s["signal"] = sig
    except Exception:  # noqa: BLE001
        pass
    return s


def lane_refusal(repo, n, rev, s=None):
    """Why rev's product may not go out as READY for what it carries of the lane (MODELO_V12 R-19, R-13), or None.
    Checked: a patch still applied that the lane withdrew; one improvement per READY; the stages of the lane; a closed
    lane; the cap of one BLOCK caused by an improvement before the PASS; the patch committed by the auditor and cited by
    the builder; its winning gain receipt (before the PASS: over the candidate; after it: of this product over the
    anchor). Never raises (None on a fault)."""
    try:
        c = carried(repo, n, rev)
        if not c["applied"]:
            return None
        s = s or lane_state(repo, n)
        gone = withdrawn_keys(repo, n, s)
        back = [p for p in c["applied"] if p["sha"] in gone or p.get("key") in gone]
        if back:
            return f"the lane withdrew {back[0]['path']}: it leaves this READY (revert it in stage-{n}/)"
        if not c["new"]:
            return None
        if len(c["new"]) > 1:
            return ("one improvement per READY, so that a BLOCK says which one it is: this product carries "
                    + ", ".join(p["path"] for p in c["new"][:3]))
        p = c["new"][0]
        if s.get("closed"):
            return f"the quality lane of stage {n} is closed ({s['closed']}): {p['path']} does not enter"
        if s["phase"] == "before PASS" and len(s["improvement_blocks"]) >= LANE_IMPROVEMENT_BLOCKS:
            return (f"an improvement already caused a BLOCK in stage {n} before the PASS ({s['improvement_blocks'][0]['patch']}): "
                    f"no other enters until the PASS")
        if p["author"] != AUDITOR_EMAIL:
            return f"{p['path']} was not committed by the auditor ({p['author'] or 'unknown'}): the patch is the auditor's, in its own path"
        if p["path"] not in c["cited"]:
            return f"no builder commit since the last READY cites it: commit the applied patch with the line 'Improvement: {p['path']}'"
        g = lane_gain(repo, n, rev, p, s)
        if s["phase"] == "before PASS":
            if g is None:
                if gain_for(repo, n, p["sha"], "before PASS") is not None:
                    return (f"{p['path']} won over another candidate, not over this product without it: a gain counts only "
                            f"against the candidate it was measured on (dfimprove measure {n} --patch {p['path']} on this candidate)")
                return f"{p['path']} has no gain receipt that wins over the candidate (dfimprove measure {n} --patch {p['path']})"
        else:
            if g is None:
                return (f"{p['path']} has no gain receipt measured on this very product that wins over the anchor "
                        f"(dfimprove measure {n} --patch {p['path']}, then send this product)")
        return None
    except Exception:  # noqa: BLE001
        return None


def withdrawn_keys(repo, n, s=None):
    """The changes the lane withdrew in stage n, as patch shas and patch_keys: from the decision receipts and the lane's
    events (§11.52 a: a withdrawn change never comes back, under any name). Never raises."""
    out_ = set()
    try:
        s = s or lane_state(repo, n)
        for e in s["events"]:
            if e["state"] == "withdrawn":
                out_ |= {e.get("sha"), e.get("key")}
        for d in improve_receipts(repo, n):
            if d.get("state") == "withdrawn":
                out_ |= {d.get("sha"), d.get("key") or (_receipt_patch(repo, n, d) or {}).get("key")}
    except Exception:  # noqa: BLE001
        pass
    out_.discard(None)
    return out_


def candidate_tree(repo, n, rev, p):
    """The product of rev without the patch p: the candidate a gain before the PASS must have been measured against."""
    obj = apply_tree(repo, rev, p["text"], reverse=True)
    return product_tree(repo, obj, n) if obj else None


def lane_gain(repo, n, rev, p, s=None):
    """The winning gain receipt that lets the patch p that rev's product carries go out, or None (§11.52 e: a gain counts
    only against what it was measured on): before the PASS, measured against rev's product without the patch (the
    candidate); after it, measured on rev's product against the anchor."""
    s = s or lane_state(repo, n, write=False)
    if s["phase"] == "before PASS":
        return gain_for(repo, n, p["sha"], "before PASS", against=candidate_tree(repo, n, rev, p))
    return gain_for(repo, n, p["sha"], "after PASS", tree=product_tree(repo, rev, n), against=s.get("anchor_tree"))


def ready_improvement(repo, n, rev):
    """The improvement a READY carries (its D-n, patch and gain receipt), for the READY prose; None when it carries
    none. Never raises."""
    try:
        c = carried(repo, n, rev)
        if not c["new"]:
            return None
        p = c["new"][0]
        g = lane_gain(repo, n, rev, p)
        if g is None:
            return f"{p['dn']} patch {p['path']} (auditor commit {str(p['commit'])[:12]}) receipt none: no winning gain receipt"
        what = (g.get('against') or {}).get('what', 'candidate')
        if g.get("rule") == "paired":   # §11.57 h
            return (f"{p['dn']} patch {p['path']} (auditor commit {str(p['commit'])[:12]}) receipt gain/{g['file']} "
                    f"gain {g.get('gain'):+.2f} paired: {g.get('worse')} of {g.get('seeds')} seeds worse, against the {what}")
        return (f"{p['dn']} patch {p['path']} (auditor commit {str(p['commit'])[:12]}) receipt gain/{g['file']} "
                f"gain {g.get('gain'):+.2f} > {g.get('threshold'):.2f} over {g.get('k')}+{g.get('k')} readings against the "
                f"{what}")
    except Exception:  # noqa: BLE001
        return None


def lane_accepted(repo, n, rev):
    """The accepted lane event of the READY rev after the PASS (the close may stand on it, A4), or None."""
    try:
        for ev in lane_events(repo, n)["events"]:
            if ev["ready"] == rev and ev["state"] == "accepted":
                return ev
    except Exception:  # noqa: BLE001
        pass
    return None


def case_fix_failed(repo, n, c, fp=None):
    """For an open case of stage n that said BLOCK after the first PASS (on the PASS's product or a later one): the
    readiness receipt of the one fix attempt the lane allows that did not clear it (a later run on another product
    whose cases step replayed it and failed), else None (MODELO_V12 R-05)."""
    try:
        fp = first_pass(repo, n) if fp is None else fp
        if fp is None:
            return None
        if c.get("tree") != product_tree(repo, fp["rev"], n) and float(c.get("started") or 0) <= fp["at"]:
            return None
        folder = os.path.dirname(receipt_path(repo, "ready", "x"))
        for f in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
            d = keyed_receipt(repo, "ready", f[:-5]) if f.endswith(".json") else None
            if not d or int(d.get("stage") or 0) != int(n) or run_state(d) != "done" or d.get("tree") == c.get("tree"):
                continue
            if float(d.get("started") or 0) <= float(c.get("started") or 0):
                continue
            step = next((s for s in d.get("steps") or [] if s.get("name") == "cases"), None)
            v = (step or {}).get("items", {}).get(c.get("id"))
            if v is not None and v != "ok":
                return d
    except Exception:  # noqa: BLE001
        pass
    return None


PROSE_KEYS = ("ready:", "passed:", "failed:", "regressions:", "improvement:")


def ready_prose(d):
    """The READY prose generated from a readiness receipt: what passed, what failed (and the warnings), the regressions
    against the stage's last passing receipt and the improvement it carries. One line each, in PROSE_KEYS order."""
    if not isinstance(d, dict):
        return []
    steps = d.get("steps") or []
    passed = [f"{s['name']} ({short(s.get('detail') or s.get('result'), 90)})" for s in steps if s.get("result") == "pass"]
    failed = [f"{s['name']} ({short(s.get('detail') or s.get('result'), 90)})" for s in steps if s.get("result") == "fail"]
    warns = [short(w, 100) for w in d.get("warns") or []]
    regs = [r.replace("REGRESSION: ", "", 1) for r in d.get("regressions") or []]
    imp = d.get("improvement")
    return [f"ready: {d.get('result') or d.get('state')} for rev {str(d.get('rev') or '')[:12]} (product {str(d.get('tree') or '')[:12]}) "
            f"in {d.get('duration_s', '?')} s" + (f", stopped at {d.get('stopped')}" if d.get("stopped") else ""),
            "passed: " + ("; ".join(passed) or "nothing"),
            "failed: " + ("; ".join(failed) or "none") + ("; warnings: " + "; ".join(warns) if warns else ""),
            "regressions: " + ("; ".join(regs) or "none"),
            "improvement: " + (short(imp, 200) if imp else "none")]


def ready_prose_missing(repo, text):
    """The generated prose lines a READY message lacks: [] when the message is no READY or carries them all. A READY
    whose product has no finished, passing readiness receipt (of this tree and the current seal) lacks it: that is a
    rule of content, not a fault, so it is not failed open (MODELO_V12 A3, D6). Only a fault of the reading itself
    gives [] (fail open)."""
    try:
        first = (text or "").split("\n")[0].strip()
        m = HEADER.match(first)
        if not m or m.group(1) != "READY" or not m.group(3) or m.group(3) == "none":
            return []
        n, rev = int(m.group(2)), m.group(3)
        if git_try(repo, "rev-parse", "--verify", "-q", rev + "^{commit}")[0] != 0:
            return []   # the header names no commit of this repository: the header check says so
        d, state = ready_receipt(repo, n, rev)
        body = [" ".join(l.split()) for l in text.split("\n")[1:]]
        if state == "error" and any(l.startswith("readiness not evaluated") for l in body):
            return []   # a fault of the readiness tool: the READY goes out marked, as dfmsg READY prints it
        if state != "pass":
            what = {"fail": f"it failed at {(d or {}).get('stopped')}", "error": "the readiness tool could not evaluate it",
                    "running": "it is still running"}.get(state, "there is none (or it was cut before its end)")
            if state == "not measured" and (d or {}).get("unmeasured"):
                what = "not measured: " + short("; ".join(d["unmeasured"][:2]), 120)
            return [f"a passing readiness receipt for the product of {rev[:12]}: {what}; run ready {n} --rev {rev[:12]} "
                    "and send the READY with dfmsg READY when it passes"]
        return [p for p in ready_prose(d) if " ".join(p.split()) not in body]
    except Exception:  # noqa: BLE001
        return []


# ---------------------------------------------------------------- v12: the lead's signals and each seat's open work
# MODELO_V12 R-09, R-16, R-20 and §11.3, 11.5, 11.13-14. Read from git, from the tools' receipts and from the watch's
# incident log (setup/vigia through setup/bandup: "UTC time | cause | command | result" per line), never from the room
# (it delivers at most once). Nothing raises. Only record_given and log_wake write (the watch tool's given signals in
# <git dir>/df/watch/given.json, and its NOTE records in the incident log, §11.36); --open and the hooks only read.

INC_SILENT = re.compile(r"^SILENT seat (lead|builder|verifier|auditor)\b")
# the wake NOTE the watch (setup/bandup) SAW in the room addressed to the seat; the watch tool's own record that it generated
# one ("wake NOTE generated by the watch tool") is not an answer (MODELO_V12 §11.48 a)
INC_WAKE = re.compile(r"^seat (lead|builder|verifier|auditor): wake NOTE (?!generated\b)")
# a NOTE of a watch-tool signal the watch saw in the room addressed to the seat, by the signal key it carries (§11.48 a, b)
INC_SEEN = re.compile(r"^seat (lead|builder|verifier|auditor): NOTE (\S+) seen in the room\b")
# the watch tool's own record that it generated the NOTE of a signal other than a wake NOTE (NOCONVERGE)
INC_GEN = re.compile(r"^seat (lead|builder|verifier|auditor): NOTE (\S+) generated by the watch tool\b")
NOTE_MARK = "watch signal"   # the NOTEs of the watch tool end with "[watch signal KEY]": the watch knows them by it
# back after its relaunch (a commit), or its unsettled messages all settled with no commit (H9): either ends a SILENT
INC_BACK = re.compile(r"^seat (lead|builder|verifier|auditor): back\b")
INC_RESTART = re.compile(r"(?:^|\s)restart\s.*--as\s+\S*?(lead|builder|verifier|auditor)(?:['\"]?\s|['\"]?$)")
INC_REPORT = re.compile(r"\bREPORT seat (lead|builder|verifier|auditor)\b.*$")
INC_STAGE = re.compile(r"\bin stage (\d+)\b")
OPEN_KINDS = ("ready", "conformity", "case")   # receipts of measurements a seat starts again when cut


def incident_log():
    """Path of the watch's incident log: DF_INCIDENT_LOG, else ~/df/incidents.log (as setup/bandup and vigia)."""
    return os.environ.get("DF_INCIDENT_LOG") or os.path.join(os.path.expanduser("~"), "df", "incidents.log")


def incidents(path=None):
    """The lines of the watch's incident log that the lead acts on, oldest first: [{"t", "what", "seat", "text"}] with
    what = silent (SILENT seat S), wake (its wake NOTE reached it), back (the relaunched seat committed), restart (a
    'restart --as ...S' command) or report (a 'REPORT seat S ...' result, the lead's action). [] when there is no log
    yet; None when it exists and cannot be read."""
    path = path or incident_log()
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            lines = f.read().splitlines()
    except FileNotFoundError:
        return []
    except OSError:
        return None
    res = []
    for l in lines:
        p = [x.strip() for x in l.split(" | ", 3)]
        if len(p) < 4:
            continue
        t = iso_epoch(p[0])
        if t is None:
            continue
        cause, cmd, result = p[1], p[2], p[3]
        m = INC_REPORT.search(result) or INC_REPORT.search(cause)
        for what, mm in (("report", m), ("silent", INC_SILENT.match(cause)), ("wake", INC_WAKE.match(cause)),
                         ("seen", INC_SEEN.match(cause)), ("generated", INC_GEN.match(cause)), ("back", INC_BACK.match(cause)), ("restart", INC_RESTART.search(cmd))):
            if mm:
                res.append({"t": t, "what": what, "seat": mm.group(1), "text": mm.group(0) if what == "report" else cause,
                            "key": mm.group(2) if what in ("seen", "generated") else None})
                break
    res.sort(key=lambda x: x["t"])
    return res


def log_wake(seat, handle, at=None, path=None, key=None, kind="wake"):
    """MODELO_V12 §11.36: write in the incident log (R8) that the watch tool generated a NOTE for the seat (the wake NOTE
    of a SILENT, or the NOTE of a NOCONVERGE), to whom, when and with which signal key. Generated is not seen: the signal
    goes off only when the watch (setup/bandup) sees that NOTE in the room addressed to the seat (§11.48 a). Returns
    None, or why not."""
    t = now() if at is None else at
    what = "wake NOTE generated" if kind == "wake" else f"NOTE {key} generated"
    line = (f"{iso(t)} | seat {seat}: {what} by the watch tool for {handle} | none (the lead sends it) | "
            f"NOTE to {handle} at {iso(t)}" + (f" [{NOTE_MARK} {key}]" if key else ""))
    path = path or incident_log()
    try:
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            f.write(line + "\n")
        return None
    except OSError as e:
        return f"{type(e).__name__}: {e}"


def seat_handles(repo, rev="HEAD"):
    """{seat: literal handle} from the 'Seats:' line of mandates/lead.md (as dfmsg prints the second line)."""
    handles = {}
    try:
        text = show(repo, rev, "mandates/lead.md") or ""
        line = next((l for l in text.splitlines() if l.lstrip("- ").startswith("Seats:")), "")
        for h in re.findall(r"@[\w.\-]+/[\w.\-]+", line):
            h = h.rstrip(".-")
            for s in SEATS:
                if h.endswith(s) and s not in handles:
                    handles[s] = h
    except Exception:  # noqa: BLE001
        pass
    return handles


def _commit_after(repo, seat, t, grep=None, strict=False):
    """True when the seat has a commit (with grep, whose subject matches it) committed at or after epoch t (strict: in a
    later second than t; both clocks are whole seconds, so a commit of the same second may come before t)."""
    args = ["log", f"--author=<{seat}@factory.local>", "--format=%ct"] + ([f"--grep={grep}"] if grep else [])
    rc, o = git_try(repo, *args)
    return rc == 0 and any(x.isdigit() and (int(x) > int(t) if strict else int(x) >= int(t)) for x in o.split())


def _commit_times(repo, seat, grep):
    """Commit times of the seat's commits whose subject matches grep, oldest first."""
    rc, o = git_try(repo, "log", f"--author=<{seat}@factory.local>", "--format=%ct", f"--grep={grep}")
    return sorted(int(x) for x in o.split() if x.isdigit()) if rc == 0 else []


def silent_open(repo, incs, seat):
    """The seat's newest SILENT line of the incident log that nothing answered yet: no later wake NOTE seen by the watch
    in the room (the watch tool's record that it generated one is not an answer, §11.48 a), no relaunch, no end of a
    fall, and no commit of the seat since. None otherwise."""
    last = None
    for x in incs or []:
        if x["seat"] != seat:
            continue
        if x["what"] == "silent":
            last = x
        elif x["what"] in ("wake", "back", "restart") and last is not None and x["t"] >= last["t"]:
            last = None
    if last is None or _commit_after(repo, seat, last["t"] + 1):
        return None
    return last


def last_stage(repo):
    """Number of the newest 'STAGE stage N' commit, closed or not, or None."""
    rc, o = git_try(repo, "log", "--format=%s", "--grep=^STAGE stage [0-9][0-9]*$")
    nums = [int(m.group(1)) for m in (re.match(r"^STAGE stage (\d+)$", l.strip()) for l in o.splitlines()) if m] if rc == 0 else []
    return max(nums) if nums else None


def report_pending(repo, incs=None):
    """REPORTs the lead owes, oldest first: [{"key", "stage", "text", "t", "source"}]. From the incident log, a REPORT line
    of the watch (a seat that fell twice in a stage, MODELO_V12 §11.3, 11.16) with no REPORT commit of the lead at or after
    it; from git, a stage at the cap of counted BLOCK rounds before any PASS with no revision that claims it (R-07) and no
    REPORT commit of the lead after its last verdict."""
    res = []
    try:
        incs = incidents() if incs is None else incs
        free = {}   # H7: one REPORT commit of the lead answers one REPORT line, the oldest still open at its time
        for x in incs or []:
            if x["what"] != "report":
                continue
            m = INC_STAGE.search(x["text"])
            k = int(m.group(1)) if m else None
            grep = f"^REPORT stage {k}$" if k is not None else "^REPORT stage "
            ts = free.setdefault(grep, _commit_times(repo, "lead", grep))
            hit = next((c for c in ts if c >= int(x["t"])), None)
            if hit is not None:
                ts.remove(hit)
            else:
                res.append({"key": f"report-{int(x['t'])}-{x['seat']}", "stage": k, "text": x["text"], "t": x["t"],
                            "source": "the watch's incident log"})
        n = open_stage(repo)
        if n is not None:
            vs = verdicts(repo, n)
            if vs and first_pass(repo, n, vs=vs) is None and counted_blocks(repo, n, vs=vs) >= MAX_BLOCKS \
                    and best_verdict(repo, n, vs=vs) is None:
                last = max(v["at"] for v in vs)
                if not _commit_after(repo, "lead", last, f"^REPORT stage {n}$"):
                    res.append({"key": f"cap-{n}-{last}", "stage": n, "t": last, "source": "git (gate 5)",
                                "text": f"stage {n} reached {MAX_BLOCKS} counted BLOCK rounds before any PASS and no revision claims it"})
    except Exception:  # noqa: BLE001
        pass
    return res


def watch_signals(repo, at=None, incs=None):
    """The signals the watch gives the lead, each with its generated action (MODELO_V12 R-16, R-20, §11.3):
    [{"key", "kind", "seat", "line"}], kind SILENT (with the wake NOTE for that seat, or, for the lead itself, end the
    turn: a message waits for it), REPORT (with the block) or NOCONVERGE (with the NOTE to the builder). The machine's
    occupation is never a signal (the lock's classes rule it). Never raises."""
    sig = []
    try:
        t = now() if at is None else at
        incs = incidents() if incs is None else incs
        handles = seat_handles(repo)
        hand = lambda s: handles.get(s) or f"@OWNER/df-{s} (the {s}'s handle on the Seats line of the mandates)"
        n = open_stage(repo)
        k = n if n is not None else (last_stage(repo) or 1)
        for seat in SEATS:
            s = silent_open(repo, incs, seat)
            if not s:
                continue
            since = f"since {iso(s['t'])}, {int(max(0, t - s['t']) // 60)} min ago, the watch's incident log"
            if seat == "lead":
                line = (f"SILENT seat lead ({since}): a message waits for you and the room delivers it only between turns. "
                        f"End the turn now: that message starts your next turn; then call the watch tool again")
            else:
                h = hand(seat)
                key = f"silent-{seat}-{int(s['t'])}"
                prose = (f"Needs: {h}, answer now: a message has waited for you with no commit or message of yours. Run "
                         f"`dfwatch --open` (your open work, from git and the receipts) and do its first item [{NOTE_MARK} {key}]")
                line = (f"SILENT seat {seat} ({since}): send it the wake NOTE now, as it is: first line \"NOTE stage {k} rev none\", "
                        f"second line \"{h}\", prose \"{prose}\". The watch relaunches a hung seat only after that NOTE goes unanswered; "
                        f"this line comes back at every call until the watch sees the NOTE in the room")
            sig.append({"key": f"silent-{seat}-{int(s['t'])}", "kind": "SILENT", "seat": seat, "line": line,
                        "handle": None if seat == "lead" else hand(seat)})
        for r in report_pending(repo, incs):
            st = r["stage"] if r["stage"] is not None else k
            sig.append({"key": r["key"], "kind": "REPORT", "seat": "lead",
                        "line": (f"REPORT pending ({r['source']}, {iso(r['t'])}): {short(r['text'], 220)}. Send the REPORT now "
                                 f"with that block: its header from `dfmsg REPORT {st}`, committed as \"REPORT stage {st}\" with "
                                 f"dfcommit lead; its prose names the block")})
        seen = {x["key"] for x in incs or [] if x["what"] == "seen" and x["seat"] == "builder"}
        # (judge, §11.48 b): a commit of the builder after the NOTE was generated also answers it (it acted: it got it);
        # a later second only: a commit of the same second as the record may be the READY the signal is about
        for x in incs or []:
            if x["what"] == "generated" and x["seat"] == "builder" and _commit_after(repo, "builder", x["t"], strict=True):
                seen.add(x["key"])
        if n is not None:
            rs = rounds_state(repo, n)
            lim = int(_env_num("DF_NOCONVERGE_ROUNDS", 3))
            key = f"noconverge-{n}-{rs['rounds']}" if rs else None
            # §11.48 b: once per round: off once the watch saw its NOTE in the room; back only with a new BLOCK (new key)
            if rs and rs["passed"] is None and rs["rounds"] >= lim and key not in seen:
                cats = ", ".join(rs["categories"]) or "none recorded"
                fams = ", ".join(rs["families"][:8]) or "none"
                prose = (f"Needs: review the design of stage {n} before the next READY: {rs['rounds']} BLOCK rounds without a PASS. "
                         f"Battery categories that fail: {cats}; finding families: {fams}. Patching case by case does not "
                         f"converge: change the design these categories try, then run ready [{NOTE_MARK} {key}]")
                sig.append({"key": key, "kind": "NOCONVERGE", "seat": "builder", "handle": hand("builder"),
                            "line": (f"NOCONVERGE stage {n}: {rs['rounds']} rounds without a PASS: send the builder this NOTE now, "
                                     f"as it is: first line \"NOTE stage {n} rev none\", second line \"{hand('builder')}\", "
                                     f"prose \"{prose}\". Once per round: this line comes back at every call until the watch "
                                     f"sees the NOTE in the room, then only with a new BLOCK")})
    except Exception:  # noqa: BLE001
        pass
    return sig


# MODELO_V12 §11.57 c, R-40: the watch (setup/bandup, run by setup/vigia) writes "seat S: unread message ID since T" for
# each unread message of a seat as soon as it sees it, and "seat S: message ID read" once it is no longer unread.
INC_UNREAD = re.compile(r"^seat (lead|builder|verifier|auditor): unread message (\S+) since (\S+)")
INC_READ = re.compile(r"^seat (lead|builder|verifier|auditor): message (\S+) read\b")
def unread_min():
    """R-40: minutes after which an unread message of the lead ends its wait (operator.env DF_WATCH_UNREAD_MIN, 3)."""
    return KIT.operator_num("DF_WATCH_UNREAD_MIN")


def unread_messages(seat="lead", at=None, path=None, older_min=None):
    """The seat's messages the watch's incident log has as unread, older than older_min minutes at `at`, oldest first:
    [{"key": "message-ID", "id", "since", "min"}]. Only a 'read' line of the watch takes one off, never a commit. [] on
    any fault (no log, a line it cannot read)."""
    t = now() if at is None else at
    older_min = unread_min() if older_min is None else older_min
    res = {}
    try:
        with open(path or incident_log(), encoding="utf-8", errors="replace") as f:
            for l in f:
                p = [x.strip() for x in l.split(" | ", 3)]
                if len(p) != 4:
                    continue
                m = INC_UNREAD.match(p[1])
                if m and m.group(1) == seat:
                    since = iso_epoch(m.group(3)) or iso_epoch(p[0])
                    if since is not None:
                        res[m.group(2)] = since
                    continue
                m = INC_READ.match(p[1])
                if m and m.group(1) == seat:
                    res.pop(m.group(2), None)
    except Exception:  # noqa: BLE001
        return []
    out_ = [{"key": f"message-{i}", "id": i, "since": v, "min": int(max(0, t - v) // 60)}
            for i, v in res.items() if t - v > older_min * 60]
    return sorted(out_, key=lambda x: (x["since"], x["id"]))


# MODELO_V12 §11.57 f, R-42: the room stands still and nobody wakes it. The lead's watch tool gives EVENT stall when no
# seat committed for DF_WATCH_STALL_MIN minutes and no take of the machine lock is in progress or queued; and each wait
# of the lead within one turn has a cap of DF_WATCH_TURN_MIN minutes in all (the operator's, operator.env).
def stall_min():
    """R-42: minutes without a commit of any seat (the lock idle) for EVENT stall (operator.env DF_WATCH_STALL_MIN, 20)."""
    return KIT.operator_num("DF_WATCH_STALL_MIN")


def turn_wait_min():
    """R-42: the cap of the lead's waits within one turn (operator.env DF_WATCH_TURN_MIN, 15)."""
    return KIT.operator_num("DF_WATCH_TURN_MIN")


def block_min():
    """R-42 (§11.57 i): minutes of a quiet room after which the watch writes BLOQUEO sala quieta (DF_WATCH_BLOCK_MIN, 40)."""
    return KIT.operator_num("DF_WATCH_BLOCK_MIN")


INC_BLOCK = re.compile(r"^BLOQUEO sala quieta\b")


def stall_owner(repo, n):
    """R-42 (§11.57 i): the seat that owns the next step when the room stands still: no READY pending and no PASS, the
    builder; a READY without its verdict, the verifier; a PASS of the stage, the auditor while its quality lane is open,
    else the lead itself (the close, gate 5). Never raises (a fault: the builder)."""
    try:
        if n is None:
            return "builder"
        if ready_pending(repo, n):
            return "verifier"
        if first_pass(repo, n) is not None:
            return "auditor" if not lane_state(repo, n, write=False).get("closed") else "lead"
    except Exception:  # noqa: BLE001
        pass
    return "builder"


def room_block(repo, path=None):
    """R-42: the watch's newest 'BLOQUEO sala quieta' line written after the last commit of any seat (the quiet spell it
    names is still on), as {"t", "text"}, else None. The lead puts it in STATUS.md (Open risks): that commit ends it."""
    try:
        rc, o = git_try(repo, "log", "-1", "--format=%ct", "--author=@factory.local>")
        last = int(o.split()[0]) if rc == 0 and o.split() and o.split()[0].isdigit() else 0
        found = None
        with open(path or incident_log(), encoding="utf-8", errors="replace") as f:
            for l in f:
                p = [x.strip() for x in l.split(" | ", 3)]
                if len(p) == 4 and INC_BLOCK.match(p[1]):
                    t = iso_epoch(p[0])
                    if t is not None and t >= last:
                        found = {"t": t, "text": p[1]}
        return found
    except Exception:  # noqa: BLE001
        return None


def lock_idle():
    """True when the machine lock is free and nobody waits for it (dflock --status), False when a take is in progress or
    queued, None when it cannot be read (then no stall is said)."""
    try:
        p = subprocess.run([KIT.DFLOCK, "--status"], capture_output=True, text=True, timeout=30)
        lines = p.stdout.splitlines()
        if p.returncode != 0 or not lines or not lines[0].startswith("STATUS "):
            return None
        return lines[0].strip() == "STATUS free" and not any(l.startswith("TICKET") for l in lines)
    except Exception:  # noqa: BLE001
        return None


def stall_state(repo, at=None):
    """R-42: {"key", "minutes", "owner", "since"} when no seat committed for stall_min() minutes and the lock is idle, else
    None. The owner of the next step: stall_owner. Never raises (a fault: None)."""
    try:
        t = now() if at is None else at
        rc, o = git_try(repo, "log", "-1", "--format=%ct", "--author=@factory.local>")
        last = int(o.split()[0]) if rc == 0 and o.split() and o.split()[0].isdigit() else None
        if last is None:
            return None
        if t - last < stall_min() * 60:
            return None
        if lock_idle() is not True:
            return None
        owner = stall_owner(repo, open_stage(repo))
        return {"key": f"stall-{last}", "minutes": int((t - last) // 60), "owner": owner, "since": last}
    except Exception:  # noqa: BLE001
        return None


def _turn_path(repo):
    gp = _given_path(repo)
    return os.path.join(os.path.dirname(gp), "turn.json") if gp else None


def turn_wait(repo, at):
    """R-42: seconds the lead has already waited in this turn (the series of its watch calls since the last one that told
    it to end the turn). Never raises (a fault: 0)."""
    try:
        with open(_turn_path(repo)) as f:
            d = json.load(f)
        return max(0.0, float(d.get("waited", 0))) if not d.get("ended") else 0.0
    except Exception:  # noqa: BLE001
        return 0.0


def turn_record(repo, waited, ended):
    """Keep the lead's waited seconds in this turn; ended: the call told it to end the turn (the next call starts anew)."""
    try:
        p = _turn_path(repo)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p + ".tmp", "w") as f:
            json.dump({"waited": round(float(waited), 1), "ended": bool(ended)}, f)
        os.replace(p + ".tmp", p)
    except Exception:  # noqa: BLE001
        pass


def _given_path(repo):
    rc, g = git_try(repo, "rev-parse", "--absolute-git-dir")
    return os.path.join(g.strip(), "df", "watch", "given.json") if rc == 0 and g.strip() else None


def given_signals(repo):
    """Keys of the signals the watch tool already gave the lead (they no longer end a wait at once). A set; empty on
    any fault."""
    try:
        with open(_given_path(repo)) as f:
            d = json.load(f)
        return set(d) if isinstance(d, list) else set()
    except Exception:  # noqa: BLE001
        return set()


def new_signal(repo, shown, at=None):
    """The key of the first signal not given before (it ends the lead's wait at once, in every mode), else None."""
    return next((s["key"] for s in watch_signals(repo, at=at) if s["key"] not in shown), None)


def record_given(repo, sg, at=None):
    """Keep the keys of the signals sg as given, and write in the incident log (R8) each NOTE the watch tool generates
    for the first time: the wake NOTE of a SILENT seat (not the lead's) and the NOTE of a NOCONVERGE (§11.36). Returns
    [(why, signal)] for each record that could not be written."""
    bad = []
    try:
        old = given_signals(repo)
        for s_ in sg:
            if s_["key"] in old or not s_.get("handle") or s_["kind"] not in ("SILENT", "NOCONVERGE"):
                continue
            why = log_wake(s_["seat"], s_["handle"], at=at, key=s_["key"], kind="wake" if s_["kind"] == "SILENT" else "note")
            if why:
                bad.append((why, s_))
        gp = _given_path(repo)
        if gp:
            os.makedirs(os.path.dirname(gp), exist_ok=True)
            with open(gp + ".tmp", "w") as f:
                json.dump(sorted(old | {s_["key"] for s_ in sg}), f)
            os.replace(gp + ".tmp", gp)
    except Exception:  # noqa: BLE001
        pass
    return bad


def case_risks(repo, n):
    """The risk register's lines of stage n that the case tool writes by itself (MODELO_V12 A7, R-20): every finished case
    that said warning (the finding does not show on what the graders generate: an open risk, never a BLOCK)."""
    res = []
    try:
        for c in case_receipts(repo, n):
            if c["run"] == "done" and c.get("result") == "warning":
                res.append(f"stage {n} case {c.get('id')} on {str(c.get('rev') or '')[:12]}: warning, "
                           f"{short(c.get('why') or 'nothing fails on the generated worlds', 120)} (case receipt; an open risk, a warn: line of a PASS, never a BLOCK)")
    except Exception:  # noqa: BLE001
        pass
    return res


def _receipts_of(repo, kind):
    out = []
    try:
        folder = os.path.dirname(receipt_path(repo, kind, "x"))
        for f in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
            if f.endswith(".json"):
                try:
                    with open(os.path.join(folder, f), encoding="utf-8") as fh:
                        d = json.load(fh)
                except (OSError, ValueError):
                    continue
                if isinstance(d, dict):
                    d["_file"] = f[:-5]
                    out.append(d)
    except Exception:  # noqa: BLE001
        pass
    return out


def _live_rev(repo, n):
    """MODELO_V12 §11.48 e: a function telling whether a receipt of stage n measures live work. A receipt of a READY
    (its commit, or the product tree that READY carries) counts only while that READY is the newest of the stage and has
    no verdict; on any other revision only when it started after the newest READY commit (else a READY superseded it),
    and, for a judging seat, while that newest READY still awaits its verdict."""
    readies = ready_commits(repo, n)
    judged = {v["rev"] for v in verdicts(repo, n)}
    newest = readies[0] if readies else None
    trees = {}
    for r in reversed(readies):   # oldest first: the newest READY wins a tree they share
        try:
            tr = product_tree(repo, r, n)
        except Exception:  # noqa: BLE001
            tr = None
        if tr:
            trees[tr] = r
    rct = git(repo, "log", "-1", "--format=%ct", newest, check=False).strip() if newest else ""
    since = int(rct) if rct.isdigit() else 0

    def live(d):
        rev = str(d.get("rev") or "")
        full = next((r for r in readies if rev and (r.startswith(rev) or rev.startswith(r))), None) or trees.get(d.get("tree"))
        if full is not None:
            return full == newest and full not in judged
        if float(d.get("started") or 0) < since:
            return False
        return d.get("seat") == "builder" or newest is None or newest not in judged
    return live


def cut_measures(repo, seat, n, since=0):
    """Measurements of the seat that were cut (a receipt without done whose heartbeat stopped: not measured) and that no
    later run of the same measurement replaced, started at or after epoch since: [line]. Detached runs (dfdetach, by
    command) and the readiness, conformity and case receipts of stage n (by kind and id)."""
    res = []
    try:
        groups = {}
        for d in _receipts_of(repo, "runs"):
            if d.get("seat") == seat and float(d.get("started") or 0) >= since:
                groups.setdefault(("runs", d.get("cmd")), []).append(d)
        for kind in OPEN_KINDS:
            for d in _receipts_of(repo, kind):
                if d.get("seat") == seat and int(d.get("stage") or 0) == int(n) and float(d.get("started") or 0) >= since:
                    groups.setdefault((kind, d.get("id") or d.get("rev")), []).append(d)
        live = _live_rev(repo, n)
        for (kind, _), ds in groups.items():
            d = max(ds, key=lambda x: float(x.get("started") or 0))
            if d.get("state") == "done" or run_state(d) != "not measured":
                continue
            if kind != "runs" and not live(d):
                continue   # §11.48 e: a cut measurement of a READY superseded by another one or already judged is no open work
            if kind == "runs":
                res.append(f"measurement {d.get('id') or d['_file']} was cut (no done, its heartbeat stopped): not measured; "
                           f"start it again: dfdetach start {d.get('id') or d['_file']} -- {short(d.get('cmd'), 160)}")
            elif kind == "case":
                res.append(f"case {d.get('id')} of stage {n} on {str(d.get('rev') or '')[:12]} was cut: not measured; run it again: "
                           f"case {n} --id {d.get('id')} --rev {str(d.get('rev') or '')[:12]}")
            else:
                res.append(f"{'readiness' if kind == 'ready' else 'conformity'} run of stage {n} on {str(d.get('rev') or '')[:12]} was cut: "
                           f"not measured; run it again: ready {n} --rev {str(d.get('rev') or '')[:12]}" + (" (as the verifier: it runs your conformity)" if kind == "conformity" else ""))
    except Exception:  # noqa: BLE001
        pass
    return res


def diagnosis_open(repo, n):
    """Items D1, D2, ... of the Auditor's diagnosis of stage n (audit/stage-N/diagnosis.md in HEAD) that no closed entry of
    the cycle tool's queue (FIXED, REFUTED or PARKED, in any of its places) names. None when the queue cannot be read."""
    text = show(repo, "HEAD", f"audit/stage-{int(n)}/diagnosis.md") or ""
    items = sorted({m for m in re.findall(r"^[\s>*\-#]*\**(D\d+)\b", text, re.M)}, key=lambda x: int(x[1:]))
    if not items:
        return []
    try:
        import importlib.machinery, importlib.util
        here = os.path.dirname(os.path.realpath(__file__))
        ld = importlib.machinery.SourceFileLoader("_dfcycle_open", os.path.join(here, "dfcycle"))
        C = importlib.util.module_from_spec(importlib.util.spec_from_loader("_dfcycle_open", ld)); ld.exec_module(C)

        class _P:
            def __init__(self, state):
                self.state, self.n, self.clock_repo = state, int(n), repo
                self.cfg = C.load(os.path.join(state, "config.json")) or {}
                own = os.path.basename(state) == f"stage-{int(n)}" and os.path.basename(os.path.dirname(state)) == "cycle"
                nb = self.cfg.get("notebook")
                self.notebook = os.path.realpath(nb) if nb else (os.path.join(repo, "plan", f"stage-{int(n)}-notebook.md") if own
                                                                  else os.path.join(state, "notebook.md"))

            def path(self, name):
                return os.path.join(self.state, name)
        closed = set()
        for st in cycle_places(repo, n):
            for e in C.queue_state(_P(st)):
                if e["state"] != "open":
                    closed |= set(re.findall(r"\bD\d+\b", str(e.get("text", ""))))
        return [i for i in items if i not in closed]
    except Exception:  # noqa: BLE001
        return None


def open_work(repo, seat, at=None):
    """(items, unchecked): the seat's open work, from git and the receipts only, never from the room (MODELO_V12 R-09,
    §11.5), what a seat runs when it starts or is relaunched. unchecked: what this list cannot read yet, said so.
      builder   the last BLOCK with no READY after it; a background case that said block (the next READY clears it); no
                READY yet in the open stage; its cut measurements. An accepted patch not integrated: unchecked (no tool
                records one yet, R-19).
      verifier  the READY without a VERDICT; the seal still due; its cut measurements.
      auditor   the READY without an AUDIT; the items of its diagnosis no closed queue entry names; its cut measurements.
      lead      every stage without its Closed line; the watch's signals without their action (SILENT, REPORT, no
                convergence), each with it."""
    items, unchecked = [], []
    t = now() if at is None else at
    try:
        n = open_stage(repo)
        sc = stage_commit(repo, n) if n is not None else None
        since = sc[1] if sc else 0
        if seat == "lead":
            closed = closed_stages(repo)
            rc, o = git_try(repo, "log", "--reverse", "--format=%s", "--grep=^STAGE stage [0-9][0-9]*$")
            seen = []
            for l in o.splitlines() if rc == 0 else []:
                m = re.match(r"^STAGE stage (\d+)$", l.strip())
                if m and int(m.group(1)) not in closed and int(m.group(1)) not in seen:
                    seen.append(int(m.group(1)))
            for k in seen:
                items.append(f"stage {k} is open: no 'Closed: stage {k}' line in STATUS.md yet; keep the watch tool running "
                             f"until it is closed (gate 5 decides the close)")
            for s in watch_signals(repo, at=t):
                items.append("signal without its action: " + s["line"])
            if incidents() is None:
                unchecked.append(f"the watch's incident log {incident_log()} cannot be read: SILENT and the REPORT of a seat "
                                 "that fell twice are not listed")
            return items, unchecked
        if n is None:
            return items, unchecked
        ready = ready_rev(repo, n)
        vs = verdicts(repo, n)
        if seat == "builder":
            if not ready:
                items.append(f"stage {n} is open and has no READY yet: build it, run `ready {n}`, then send the READY (dfmsg READY {n})")
            else:
                mine = [v for v in vs if v["rev"] == ready]
                if mine and mine[0]["result"] == "BLOCK":
                    ids = ", ".join(f["id"] for f in (mine[0].get("findings") or []) if f.get("id")) or "see its file"
                    items.append(f"VERDICT BLOCK on READY {ready[:12]} (stage {n}, {mine[0]['file']}; findings: {ids}) and no READY "
                                 f"after it: fix it, run `ready {n}`, then send the next READY")
            for c in open_cases(repo, n):
                items.append(f"case {c.get('id')} of stage {n} said block on {str(c.get('rev') or '')[:12]} ({c.get('mode')}): the next "
                             f"READY must clear it (ready replays it)")
            unchecked.append("an accepted improvement patch not integrated yet: no tool records one yet (R-19)")
        elif seat == "verifier":
            if ready and not any(v["rev"] == ready for v in vs):
                ct = git(repo, "log", "-1", "--format=%ct", ready, check=False).strip()
                ago = f", committed {int((t - int(ct)) // 60)} min ago" if ct.isdigit() else ""
                items.append(f"READY {ready} of stage {n} has no VERDICT{ago}: judge it (the readiness receipt of the tool, your "
                             f"own load and conformity runs; `dfwatch --audit {n}` for its AUDIT), then dfmsg VERDICT {n}")
            st = seal_state(repo, n, at=t)
            # H12: after the stage's first PASS the seal is no open work any more (the judgement it guards is over)
            if st["seal"] is None and not any(v["result"] == "PASS" for v in vs):
                lack = "; ".join(st["missing"][:4]) or "the SEAL commit"
                items.append(f"stage {n} has no sealed battery ({st['minutes']} min after its STAGE commit): `dfdefine seal {n}`, "
                             f"then the SEAL commit; missing: {lack}")
        elif seat == "auditor":
            if ready:
                rc, a = git_try(repo, "log", "-1", "--author=" + AUDITOR, f"--grep=^AUDIT stage {int(n)} rev {ready}", "--format=%H")
                if not (rc == 0 and a.strip()):
                    items.append(f"READY {ready} of stage {n} has no AUDIT: sign its quick reading (dfmsg AUDIT {n} prints the "
                                 f"receipt) and commit the AUDIT (dfcommit auditor -m \"AUDIT stage {n} rev {ready}\" -- audit/...)")
            dn = diagnosis_open(repo, n)
            if dn is None:
                unchecked.append(f"the items of audit/stage-{n}/diagnosis.md: the cycle tool's queue cannot be read")
            elif dn:
                items.append(f"diagnosis items open (audit/stage-{n}/diagnosis.md, no closed queue entry names them): {', '.join(dn)}")
        else:
            return items, unchecked
        items += cut_measures(repo, seat, n, since)
    except Exception as e:  # noqa: BLE001
        unchecked.append(f"open work not fully read ({type(e).__name__})")
    return items, unchecked


# ---------------------------------------------------------------- v12: receipts crossed with the lock log (R1)
# A receipt of ready, case or the quick reading counts only when the machine lock's log holds the take it was measured
# in: a START and its END of the same dflock process (pid=P) around it. A receipt written from inside an interpreter,
# which the hook cannot see, has no take and does not count (MODELO_V12 §11.35, risk accepted with this detection).
LOCK_LINE = re.compile(r"^(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ) (START|END) (.*?) (?:class=|rc=).*?\bpid=(\d+)\b")


def lock_log_path():
    return os.environ.get("DF_LOCK_LOG") or "/tmp/df-lock.log"


def lock_log_takes(path=None):
    """[{"pid","start","end","label"}] of the lock log's takes (a START paired with the next END of the same pid; an
    END never seen: end None), or None when the log cannot be read. Never raises."""
    import calendar
    try:
        with open(path or lock_log_path(), encoding="utf-8", errors="replace") as f:
            lines = f.read().splitlines()
    except OSError:
        return None
    takes, open_ = [], {}
    for l in lines:
        m = LOCK_LINE.match(l)
        if not m:
            continue
        try:
            t = calendar.timegm(time_strptime(m.group(1)))
        except ValueError:
            continue
        pid = int(m.group(4))
        if m.group(2) == "START":
            c = re.search(r" conf=([0-9a-f]+) ", l)
            k, tl, wi = re.search(r" class=(\d) ", l), re.search(r" tool=(\S+) ", l), re.search(r" witness=(yes|no) ", l)
            open_[pid] = {"pid": pid, "start": t, "end": None, "label": m.group(3), "conf": c.group(1) if c else None,
                          "class": int(k.group(1)) if k else None, "tool": tl.group(1) if tl else None,
                          "witness": wi.group(1) == "yes" if wi else False}
            takes.append(open_[pid])
        elif pid in open_:
            open_.pop(pid)["end"] = t
    return takes


def time_strptime(text):
    import time as _t
    return _t.strptime(text, "%Y-%m-%dT%H:%M:%SZ")


def lock_pid_now():
    """The pid of the dflock process whose take this process runs in (by the inside witness, as lock_held), or None:
    the receipts record it so that a gate finds their take in the lock log."""
    return KIT.lock_pid_now()


# The take a receipt stands on (MODELO_V12 §11.50 a): the take of THAT tool, asked with its witness, in its class and
# with its label, covering the receipt from start to end. {receipt tool: (tool of the take, classes, label pattern)}.
TAKE_OF = {"full": ("dfstage", (1,), r"\bclosing measure s\d+\b"), "ready": ("ready", (1,), r"\bready s\d+$"), "conformity": ("ready", (1,), r"\bready s\d+$"),
           "case": ("case", (1,), r"\bcase s\d+$"), "quick": ("dfmsg", (0,), r"\bquick s\d+$")}


def _take_fits(d, t, want, st, en):
    """None when take t is the one of receipt d (tool, class, label, witness, configuration), else why not."""
    tool, classes, lab = want
    if not t.get("witness"):
        return f"its take ({short(t['label'], 30)}) was asked by no tool (a seat's own take never validates a receipt)"
    if t.get("tool") != tool or t.get("class") not in classes or not re.search(lab, t["label"]):
        return (f"its take is of {t.get('tool')} in class {t.get('class')} labelled '{short(t['label'], 30)}', "
                f"not of the {tool} tool in class {'/'.join(map(str, classes))}")
    if t.get("conf") and d.get("config_hash") != t["conf"]:   # MODELO_V12 §11.44, N5
        return (f"its operator's configuration ({d.get('config_hash') or 'none recorded'}) is not the one of its take "
                f"({t['conf']})")
    return None


def receipt_take(d, takes=None):
    """('yes' | 'no' | 'unread', why) for a finished receipt: yes when the lock log holds its take: a START and END of
    the dflock process it names ("lock_pid") around its start and end (the log counts whole seconds), asked by the
    receipt's own tool with its witness, in its class and with its label (MODELO_V12 §11.35, §11.50 a); or, for a
    background case ("lock_label", one take per world), takes of that label asked by the case tool inside its span;
    no when the log has none (it does not count), and no too when the log cannot be read: a receipt whose take cannot
    be read does not count (MODELO_V12 §11.56(a), A10)."""
    takes = lock_log_takes() if takes is None else takes
    if takes is None:
        return "no", f"the lock log {lock_log_path()} cannot be read: no take can be shown for it, so it does not count"
    if not isinstance(d, dict):
        return "no", "no receipt"
    try:
        st, en = float(d.get("started") or 0), float(d.get("ended") or d.get("beat") or 0)
    except (TypeError, ValueError):
        return "no", "no times in the receipt"
    want = TAKE_OF.get(str(d.get("tool") or ""))
    if want is None and not (d.get("tool") == "dfimprove" and d.get("lock_label")):
        return "no", f"a receipt of {short(d.get('tool'), 20)} stands on no take of a measuring tool"
    pid = d.get("lock_pid")
    if pid:
        why = None
        for t in takes:
            if t["pid"] == int(pid) and t["start"] <= st + 1 and t["end"] is not None and t["end"] >= int(en) - 1:
                why = _take_fits(d, t, want, st, en)
                if why is None:
                    return "yes", f"take of pid {pid} ({t.get('tool')}, class {t.get('class')}) from {iso(t['start'])} to {iso(t['end'])}"
        return "no", why or f"no START and END of the lock's pid {pid} around it in the lock log"
    lab = d.get("lock_label")
    if lab and d.get("tool") == "dfimprove":   # a gain: one class-3 take per world of the improvement tool, inside it
        why, seen = None, 0
        for t in takes:
            if t["label"].startswith(lab) and st - 1 <= t["start"] <= en + 1 and t["end"] is not None:
                bad = _take_fits(d, t, ("dfimprove", (3,), r"\bimprove s\d+\b"), st, en)
                if bad:
                    why = bad
                else:
                    seen += 1
        return ("yes", f"{seen} take(s) of the improvement tool inside it") if seen else \
            ("no", why or f"no take labelled '{short(lab, 40)}' inside it in the lock log")
    if lab and d.get("tool") == "case":
        why = None
        for t in takes:
            if t["label"].startswith(lab) and st - 1 <= t["start"] <= en + 1 and t["end"] is not None:
                why = _take_fits(d, t, ("case", (1, 3), r"\bcase s\d+\b"), st, en)
                if why is None:
                    return "yes", f"take '{short(t['label'], 40)}' at {iso(t['start'])}"
        return "no", why or f"no take labelled '{short(lab, 40)}' inside it in the lock log"
    return "no", "the receipt names no take of the machine lock"


def simulator_off():
    """The run's switch: DF_SIMULATOR_USE=off. The steps of generated worlds are then 'not applicable: the simulator
    is off', by configuration, never 'not measured' (MODELO_V12 §11.33)."""
    return os.environ.get("DF_SIMULATOR_USE", "").strip().lower() == "off"


SIM_OFF = "not applicable: the simulator is off"


def quick_receipt(repo, rev):
    """(receipt, state) of the quick reading of the AUDIT for READY rev: state as run_state ('done', 'running', 'not
    measured'). Never raises."""
    try:
        d = read_receipt(repo, "quick", rev)
    except Exception:  # noqa: BLE001
        d = None
    s = run_state(d)
    if s == "done" and str(d.get("result") or "") not in ("done",):   # done but not measured (cut, refused): never done (§11.50 b)
        s = "not measured"
    return d, s


# ---------------------------------------------------------------- v12 registers (MODELO_V12 R-18, INDICADORES_V12 §1)
# Each register is a file of JSON lines under <git dir>/df/records/ (R1.jsonl ... R11.jsonl), appended only by the tools
# (the seats cannot write under the git dir: the hook). A line has "reg", "t" (epoch) and "at" (ISO UTC) and the fields of
# its register. R1 and R2 are the lock log (DF_LOCK_LOG) and R8 the incident log of the watch (DF_INCIDENT_LOG); R10 are
# the transcripts the report tool packs. A measurement writes an R3 "start" line and, at its end, an "end" line with the
# same id: a start without its end is a measurement that was cut (not measured).
RECORDS = {"R3": "measurement", "R4": "battery birth and seal", "R5": "case", "R6": "readiness", "R7": "READY to verdict",
           "R9": "stage event", "R11": "quick reading, full measure of the close and of the anchor"}


def records_path(repo, reg):
    p = receipt_path(repo, "records", "x")
    return os.path.join(os.path.dirname(p), f"{reg}.jsonl") if p else None


def record(repo, reg, **fields):
    """Append one line to register reg; returns True when written. Never raises (a register never stops a tool)."""
    try:
        path = records_path(repo, reg)
        if not path:
            return False
        os.makedirs(os.path.dirname(path), exist_ok=True)
        t = now()
        line = json.dumps(dict({"reg": reg, "t": round(t, 3), "at": iso(t)}, **fields), default=str)
        with open(path, "a", encoding="utf-8") as f:   # one write per line: lines of concurrent tools do not mix
            f.write(line + "\n")
        return True
    except Exception:  # noqa: BLE001
        return False


def read_records(repo, reg):
    """The lines of register reg as dicts (unreadable lines skipped), oldest first. Never raises."""
    try:
        with open(records_path(repo, reg), encoding="utf-8") as f:
            return [d for d in (json.loads(l) for l in f if l.strip().startswith("{")) if isinstance(d, dict)]
    except Exception:  # noqa: BLE001
        return []


def measure_id(tool, key=""):
    import time as _t
    return f"{tool}-{str(key)[:16]}-{os.getpid()}-{int(_t.time() * 1000)}"


def record_commit(repo, rev):
    """R9 (every stage event: STAGE, SEAL, READY, VERDICT, AUDIT, NOTE, REPORT, with the commit's own time), R7 (a
    verdict: its READY, the READY's time, the result and whether the BLOCK counts as a round) and R4 (at the seal: the
    birth of each sealed test, who wrote it, and the time of the seal). Called by the commit tool after a commit."""
    try:
        rc, o = git_try(repo, "log", "-1", "--format=%H%x09%ct%x09%ae%x09%s", rev)
        h, ct, ae, subj = (o.strip().split("\t", 3) + ["", "", "", ""])[:4] if rc == 0 else ("", "0", "", "")
        m = re.match(r"^(STAGE|READY|VERDICT|AUDIT|NOTE|REPORT|SEAL) stage (\d+)\b", subj)
        if not m:
            return
        kind, n, t, seat = m.group(1), int(m.group(2)), int(ct or 0), ae.split("@")[0]
        record(repo, "R9", event=kind, stage=n, commit=h, seat=seat, commit_t=t, subject=subj[:200])
        if kind == "VERDICT":
            mv = VERDICT_SUBJECT.match(subj)
            vs = verdicts(repo, n)
            v = next((x for x in vs if x["commit"] == h), None)
            rc2, rt = git_try(repo, "log", "-1", "--format=%ct", mv.group(2)) if mv else (1, "")
            counts = None
            if v is not None and v["result"] == "BLOCK":   # a BLOCK counts as a round before the first PASS only (R-05, C8)
                counts = any(x["commit"] == h for x in round_blocks(repo, n, vs=vs))
            record(repo, "R7", stage=n, ready=mv.group(2) if mv else None,
                   ready_t=int(rt.strip()) if rc2 == 0 and rt.strip().isdigit() else None,
                   result=mv.group(3) if mv else None, verdict_t=t, minutes=round((t - int(rt.strip())) / 60, 1) if rc2 == 0 and rt.strip().isdigit() else None,
                   counts=counts, findings=len((v or {}).get("findings") or []))
        if kind == "SEAL":
            rows, _errs = parse_battery(show(repo, h, battery_path(n)) or "")
            for row in rows:
                tid = row["id"]
                name = tid.split("::")[-1].split(".")[-1]   # the test function: the commit that first wrote it
                rc3, b = git_try(repo, "log", "--reverse", "--format=%ct %ae", "-S", name, h, "--", f"stage-{n}/tests")
                first_line = (b.splitlines() or [""])[0].split() if rc3 == 0 else []
                record(repo, "R4", stage=n, test=tid, category=row.get("category"),
                       born_t=int(first_line[0]) if first_line else None, by=first_line[1].split("@")[0] if len(first_line) > 1 else None,
                       sealed_t=t, seal=h)
    except Exception:  # noqa: BLE001
        pass


# ---------------------------------------------------------------- v12 C7: the close (R-12, R-07, R-14, R-31)
CLOSE_MARK = "no revision within the limit"
CLOSE_RESERVE_MIN = 40   # MODELO_V12 A4, A6: the reserve before Stage ends for the candidate's closing measure


NV_MARK = "no verdict"   # R-53 (ANALISIS_RUN5 F2): the clock closes a stage that no verdict claims
NV_STOPS = (None, "improvement", "battery", "limits", "worlds", "cases", "interface")


def no_verdict_close(repo, n, rev="HEAD"):
    """R-53: the revision a degraded close takes past Stage ends when no revision claims stage n (no READY could get a
    verdict): the newest revision of the stage, since its STAGE commit, whose readiness run of this stage is done with
    its check (claims n) and upkeep passed, so it stopped at the battery or later; one within the stated limits first.
    {"rev","tree","stopped","within"} or None. Never raises."""
    try:
        sc = stage_commit(repo, n, rev)
        if not sc:
            return None
        rc, o = git_try(repo, "rev-list", f"{sc[0]}..{rev}")
        seen, cands = set(), []
        for h in (o.split() if rc == 0 else []):
            tree = product_tree(repo, h, n)
            if not tree or tree in seen:
                continue
            seen.add(tree)
            d = keyed_receipt(repo, "ready", tree)
            if not d or int(d.get("stage") or 0) != int(n) or run_state(d) != "done":
                continue
            steps = {x.get("name"): x.get("result") for x in d.get("steps") or []}
            if steps.get("check") != "pass" or steps.get("upkeep") not in ("pass", "warn") or d.get("stopped") not in NV_STOPS:
                continue
            cands.append({"rev": h, "tree": tree, "stopped": d.get("stopped"), "within": not limit_over(repo, n, h)[0]})
        within = [x for x in cands if x["within"]]
        return (within or cands or [None])[0]
    except Exception:  # noqa: BLE001
        return None


def limit_receipt_of(repo, n, rev):
    """The newest limit receipt for the product of rev in stage n: rev's own, or that of a revision of the stage with
    the same stage-n/ (the builder measures the product commit, the verifier the READY that carries it). None without."""
    try:
        own = read_receipt(repo, "limit", rev)
        mine = stage_tree(repo, rev, n)
        d = os.path.dirname(receipt_path(repo, "limit", "x") or "")
        found = [own] if own else []
        sc = stage_commit(repo, n)
        if mine is not None and os.path.isdir(d):
            have = {f[:-5] for f in os.listdir(d) if f.endswith(".json")}
            rc, o = git_try(repo, "rev-list", f"{sc[0]}..HEAD" if sc else "HEAD")
            for h in (o.split() if rc == 0 else []):
                if h in have and h != rev and stage_tree(repo, h, n) == mine:
                    x = read_receipt(repo, "limit", h)
                    if x:
                        found.append(x)
        found.sort(key=lambda x: iso_epoch(x.get("at")) or 0, reverse=True)
        return found[0] if found else None
    except Exception:  # noqa: BLE001
        return None


# MODELO_V12 §11.51 G-B (1), §11.53 (a): a limit not measured is not within it (thin: too little measured to judge)
LIMIT_NOT_WITHIN = ("over", "unreached", "error", "thin")
LIMIT_NO_RUN = "no limit run, and the stage states limits: not measured"


def stage_states_limits(repo, n, rev="HEAD"):
    """True when the statement lists of stages 1..n state a limit (a limit line, not 'limits: none'). Never raises."""
    try:
        return bool(read_limits(repo, n, rev)["rows"])
    except Exception:  # noqa: BLE001
        return False


def limit_over(repo, n, rev):
    """(True, text) when rev's product is not within the limit (MODELO_V12 R-12 «over», §11.51 G-B (1), §11.53 (a)): its
    newest limit receipt says over, unreached, error or thin, or it has none while the stage states limits (a limit not
    measured is not within the limit); else (False, text)."""
    d = limit_receipt_of(repo, n, rev)
    if not d:
        return (True, LIMIT_NO_RUN) if stage_states_limits(repo, n) else (False, "no limit run")
    res = str(d.get("result") or "")
    k = d.get("failures")
    return res in LIMIT_NOT_WITHIN, res + (f" ({k} failing)" if res == "over" and k else "") + (f" worst {d.get('worst')}" if d.get("worst") else "")


LIMIT_UNMEASURED_RANK = 99


def best_close(repo, n, rev="HEAD", vs=None):
    """The revision the close may take (MODELO_V12 R-12, C7): best_verdict among the claiming revisions whose limit
    run is not over. When every claiming revision is over: the one with the fewest limit failures (then the fewest
    findings, then the most recent) and degraded True ("DEGRADED no revision within the limit").
    {"best": verdict|None, "degraded": bool, "excluded": [(verdict, text)]}. Never raises (on a fault: no filter)."""
    vs = verdicts(repo, n, rev) if vs is None else vs
    claiming = latest_per_rev([v for v in vs if v["claimed"] is not None and v["claimed"] >= int(n)])
    res = {"best": None, "degraded": False, "excluded": []}
    try:
        within = []
        for v in claiming:
            over, text = limit_over(repo, n, v["rev"])
            (res["excluded"].append((v, text)) if over else within.append(v))
    except Exception:  # noqa: BLE001
        within, res["excluded"] = claiming, []
    if within:
        res["best"] = best_verdict(repo, n, rev, vs=within)
    elif claiming:
        def fails(v):   # a limit not measured (error, thin, no run) ranks after every measured failure count
            d = limit_receipt_of(repo, n, v["rev"]) or {}
            if str(d.get("result") or "") not in ("over", "unreached"):
                return LIMIT_UNMEASURED_RANK
            try:
                return max(1, int(d.get("failures") or 1))
            except (TypeError, ValueError):
                return 1
        best = None
        for v in claiming:   # newest first: strictly fewer failures (then findings) displace a newer one
            if best is None or (fails(v), verdict_score(v)) < (fails(best), verdict_score(best)):
                best = v
        res.update(best=best, degraded=True)
    return res


def anchor_verdict(repo, n, vs=None):
    """The anchor of stage n: the first PASS within the limit (MODELO_V12 A4, §11.53 (a): not over, unreached, error,
    thin, nor without a limit run while the stage states limits), or None. A first PASS in the sense of §11.52 (d): it
    claims stage n (or more) and is still the newest verdict of its revision. Never raises (a fault: None)."""
    vs = verdicts(repo, n) if vs is None else vs
    try:
        standing = [v for v in latest_per_rev(vs)
                    if v["result"] == "PASS" and v.get("claimed") is not None and v["claimed"] >= int(n)]
        for v in sorted(standing, key=lambda v: v["at"]):
            if not limit_over(repo, n, v["rev"])[0]:
                return v
    except Exception:  # noqa: BLE001
        pass
    return None


def close_reserve(repo, n, rev="HEAD"):
    """(epoch, what) from which the closing reserve runs: DF_CLOSE_RESERVE_MIN (40) minutes before Stage ends, and for the
    last stage of the run before Run ends (MODELO_V12 R-14, G2). (None, why) without the time."""
    mins = _env_num("DF_CLOSE_RESERVE_MIN", CLOSE_RESERVE_MIN)
    k = stage_count(repo, rev)
    if k is not None and int(n) >= int(k):
        end, name = run_ends(repo, rev), "Run ends (the last stage)"
    else:
        end, name = stage_ends(repo, n, rev), "Stage ends"
    if end is None:
        return None, f"no {name.split(' (')[0]} recorded"
    return end - mins * 60, f"{mins:g} min before {name} {iso(end)}"


MEASURE_OPTIONS = {"--rule": 1, "--direction": 1, "--cases": 1, "--tuning": 1, "--target": 1, "--tolerance": 1,
                   "--min-score": 1, "--clamp": 0, "--limit": 1, "--env": 1, "--base-env": 1, "--default-env": 1, "--cmd": 1}
MEASURE_REFUSED = ("--base-ref", "--json", "--folder", "--url", "--base-url", "--default-url", "--rev", "--max")
MEASURE_ENV = re.compile(r"^[A-Z][A-Z0-9_]*=[\w.:,+-]*$", re.A)
MEASURE_ENV_REFUSED = re.compile(r"^(LD_|PATH=|PYTHON|DF_|BASH|SHELL|ENV=|HOME=)")


def measure_adapter(repo):
    """The job's world case adapter: DF_WORLDCASE, the repository's tools/adapters/worldcase, or the job's adapter shipped
    with the tools. None when there is none."""
    here = os.path.dirname(os.path.realpath(__file__))
    wc = os.environ.get("DF_WORLDCASE", "").strip()
    for c in ([wc] if wc else []) + [os.path.join(repo, "tools", "adapters", "worldcase"),
                                     os.path.join(here, "adapters", "worldcase"), os.path.join(here, "..", "job", "adapters", "worldcase")]:
        if c and os.path.isfile(c) and os.access(c, os.X_OK):
            return os.path.realpath(c)
    return None


def measure_argv(repo, spec, label="audit quick.txt"):
    """(arguments of dfquality, None) from the 'args: ...' line of an auditor's measure file (quick.txt, full.txt), or
    (None, why). The measure is a fixed command of the tools: the quality tool, measuring with the job's world case
    adapter ("ADAPTER {url} {case}", set by the tool; a --cmd, if written, must be exactly 'worldcase {url} {case}'),
    with the auditor's arguments as data. Any other option, shell syntax, a path out of the repository, or a 'run:'
    shell line is refused (MODELO_V12 R-33, D8)."""
    import shlex
    if re.search(r"^\s*run:", spec, re.M) and not re.search(r"^\s*args:", spec, re.M):
        return None, f"{label} has a 'run:' shell line: the measure runs no seat's command; write 'args: DFQUALITY ARGUMENTS'"
    m = re.search(r"^\s*args:\s*(\S.*)$", spec, re.M)
    if not m:
        return None, f"no 'args: DFQUALITY ARGUMENTS' line in {label}"
    try:
        argv = shlex.split(m.group(1))
    except ValueError as e:
        return None, f"args line not readable: {e}"
    bad = [x for x in argv if x.split("=")[0] in MEASURE_REFUSED]
    if bad:
        return None, f"args names {bad[0]}: the measure sets it itself"
    out_, i, cmd = [], 0, None
    top = os.path.realpath(repo)
    while i < len(argv):
        o = argv[i]
        if o not in MEASURE_OPTIONS:
            return None, f"args names {o[:40]}: the measure takes only {', '.join(sorted(MEASURE_OPTIONS))}"
        if MEASURE_OPTIONS[o] and i + 1 >= len(argv):
            return None, f"args: {o} needs a value"
        v = argv[i + 1] if MEASURE_OPTIONS[o] else None
        if o == "--cmd":
            if v.split() != ["worldcase", "{url}", "{case}"]:
                return None, ("--cmd carries shell syntax or another command: the measure runs a factory tool or "
                              "the job's adapter only, as 'worldcase {url} {case}' (or leave --cmd out)")
            cmd = v
        elif o in ("--cases", "--tuning"):
            p_ = os.path.realpath(v if os.path.isabs(v) else os.path.join(repo, v))
            if set(v) & set(";&|`$<>()\n\\\"'*?[]{}~!#") or not (p_ == top or p_.startswith(top + os.sep)):
                return None, f"args: {o} {v[:60]} is no file of the repository"
            v = p_
        elif o in ("--env", "--base-env", "--default-env"):
            if not MEASURE_ENV.match(v) or MEASURE_ENV_REFUSED.match(v):
                return None, f"args: {o} {v[:40]} is no plain mode setting (NAME=VALUE of letters and digits)"
        out_ += [o] + ([v] if v is not None else [])
        i += 2 if MEASURE_OPTIONS[o] else 1
    adapter = measure_adapter(repo)
    if adapter is None:
        return None, "no world case adapter of the job to measure with (DF_WORLDCASE or tools/adapters/worldcase)"
    if cmd is None:
        out_ += ["--cmd", ""]
    k = out_.index("--cmd") + 1
    out_[k] = f"{shlex.quote(adapter)} {{url}} {{case}}"
    if "--cases" not in out_:
        return None, "args has no --cases"
    return out_, None


def full_path(n):
    return f"audit/stage-{int(n)}/full.txt"


def full_receipt(repo, n, rev):
    """(receipt, state) of the full measure (closing measure, or the anchor's) of the product of rev in stage n: state
    'done', 'running', 'not measured' (cut, or it could not run) or None (never started). Keyed by the product tree."""
    import time as _t
    tree = product_tree(repo, rev, n)
    d = keyed_receipt(repo, "full", tree) if tree else None
    if d is None or int(d.get("stage") or 0) != int(n) or d.get("tree") != tree:
        return None, None
    if d.get("state") == "done":
        if d.get("result") != "done":
            return d, "not measured"
        took, why = receipt_take(d)   # its class-1 take of dfstage _measure, in the lock log (MODELO_V12 §11.50 a)
        if took == "no":
            d["why"] = f"no take of the full measure in the lock log: {why}"
            return d, "not measured"
        return d, "done"
    run = read_receipt(repo, "runs", d.get("run") or "-")   # the detached run's own heartbeat
    if run is None:
        return d, ("running" if _t.time() - float(d.get("started") or 0) < 30 else "not measured")
    s = run_state(run)
    return d, ("running" if s == "running" else "not measured")


FULL_RELAUNCH = 1   # MODELO_V12 §11.51 G-B (3): a cut measure of the anchor is started again once, by the tool


def full_cut(d, st):
    """True when the full measure of d was cut: started, its run gone, never ended (not a measure that ended without
    a figure, nor one that could not start)."""
    return st == "not measured" and isinstance(d, dict) and d.get("state") != "done" and bool(d.get("run"))


def full_relaunch_due(d, st):
    """True when the anchor's full measure was cut and the tool has not started it again yet (§11.51 G-B (3): once,
    on its own; cut again, it stays not measured)."""
    return full_cut(d, st) and d.get("role") == "anchor" and int(d.get("cuts") or 0) < FULL_RELAUNCH


def start_full(repo, n, rev, role, more=False):
    """Start the full measure of the product of rev (role anchor or candidate), detached from any seat's session, under
    the machine lock in class 1 (MODELO_V12 R-14, A5). Nothing starts when one is done or running for that product.
    Without the auditor's full.txt (or with one the measure refuses) its receipt says not measured at once. The anchor's
    measure, once cut, starts again only once (§11.51 G-B (3)): cut a second time it stays not measured.
    more (MODELO_V12 §11.57 h): one more reading of a product already measured (done): the paired rule of the close asks
    for a second reading of the anchor, or for 4 per side; the readings so far are kept in the receipt.
    Returns (receipt, state). Never raises."""
    import subprocess as _sp, time as _t
    try:
        d, st = full_receipt(repo, n, rev)
        keep = {}
        if st == "done" and more:
            keep = {"readings": list(d.get("readings") or []), "value": d.get("value"), "direction": d.get("direction")}
        elif st in ("done", "running"):
            return d, st
        if role == "anchor":   # §11.53 (c): inside the closing reserve only the candidate is measured
            rs, what = close_reserve(repo, n)
            if rs is not None and now() >= rs:
                return {"why": f"inside the closing reserve ({what}): only the candidate is measured, the anchor's measure is not started"}, None
        cuts = 0
        if full_cut(d, st) and d.get("role") == "anchor":
            if not full_relaunch_due(d, st):
                return d, "not measured"
            cuts = int(d.get("cuts") or 0) + 1
        tree = product_tree(repo, rev, n)
        if not tree:
            return None, None
        here = os.path.dirname(os.path.realpath(__file__))
        t0 = _t.time()
        mid = measure_id("full", tree)
        base = {"tool": "full", "stage": int(n), "rev": rev, "tree": tree, "role": role, "id": mid, "started": t0,
                "by": os.environ.get("DF_SEAT", "") or "operator", "cuts": cuts, **keep}
        spec = show(repo, "HEAD", full_path(n))
        argv, why = measure_argv(repo, spec, full_path(n)) if spec is not None else (None, f"no {full_path(n)} in HEAD (the auditor's cases of the full measure)")
        if argv is None:
            d = dict(base, state="done", result="not measured", why=why, ended=t0, duration_s=0)
            write_receipt(repo, "full", tree, d)
            record(repo, "R3", event="start", id=mid, tool="full", role=role, stage=int(n), rev=rev, tree=tree)
            record(repo, "R3", event="end", id=mid, tool="full", role=role, stage=int(n), rev=rev, tree=tree, duration_s=0, result="not measured", why=why)
            record(repo, "R11", kind=f"full {role}", stage=int(n), rev=rev, tree=tree, result="not measured", why=why)
            return d, "not measured"
        mx = str(int(full_max(repo, n)))
        run = f"full-s{int(n)}-{tree[:12]}-{int(t0)}"
        d = dict(base, state="running", run=run, beat=t0)
        write_receipt(repo, "full", tree, d)
        record(repo, "R3", event="start", id=mid, tool="full", role=role, stage=int(n), rev=rev, tree=tree, run=run)
        record(repo, "R9", event=f"MEASURE {role} start", stage=int(n), rev=rev)
        _sp.run([os.path.join(here, "dfdetach"), "start", run, "--repo", repo, "--max", mx, "--",   # dfstage _measure takes its class-1 take itself (§11.45)
                 sys.executable, os.path.join(here, "dfstage"), "_measure", str(int(n)), rev, "--repo", repo],
                capture_output=True, text=True, timeout=60, env=KIT.tool_env(repo, "auditor"))   # never the caller's (§11.44)
        return full_receipt(repo, n, rev)
    except Exception:  # noqa: BLE001
        return None, None


def full_max(repo, n):
    """Seconds a full measure may run: DF_FULL_MAX, never more than the closing reserve (MODELO_V12 §11.53 (b): 40 min)."""
    res = _env_num("DF_CLOSE_RESERVE_MIN", CLOSE_RESERVE_MIN) * 60
    return min(_env_num("DF_FULL_MAX", res), res)


def anchor_relaunch(repo, n, at=None):
    """§11.51 G-B (3): when the anchor's full measure of stage n was cut and the closing reserve has not begun, start it
    again (once). G-B, the judge's answer to F3 (2): likewise when the anchor's full measure was never started (its limit
    receipt came after the PASS, so the PASS had no anchor within the limit to measure) and the reserve has not begun:
    start it. Returns a line saying so, or None. The lead's watch calls it; gate 5 is the fallback. Never raises."""
    try:
        if not stage_measure(repo, n):
            return None
        anchor = anchor_verdict(repo, n)
        if anchor is None:
            return None
        d, st = full_receipt(repo, n, anchor["rev"])
        rs, _w = close_reserve(repo, n)
        if rs is not None and (now() if at is None else at) >= rs:
            return None
        if d is None and st is None:
            d2, st2 = start_full(repo, n, anchor["rev"], "anchor")
            if st2 is None:
                return None
            return (f"stage {int(n)}: the anchor's full measure ({anchor['rev'][:12]}) was never started (its limit receipt came "
                    f"after the PASS): started by the tool: {st2}")
        if not full_relaunch_due(d, st):
            return None
        _d, st2 = start_full(repo, n, anchor["rev"], "anchor")
        return f"stage {int(n)}: the anchor's full measure ({anchor['rev'][:12]}) was cut: started again by the tool, once: {st2}"
    except Exception:  # noqa: BLE001
        return None


def full_reads(d):
    """The readings of a done full measure as [{seed: score}] (MODELO_V12 §11.57 h), oldest first; a receipt written
    before the readings were kept counts as none."""
    if not isinstance(d, dict):
        return []
    return [r.get("seeds") or {} for r in d.get("readings") or [] if isinstance(r, dict) and r.get("seeds")]


def full_means(d):
    """The figure of each reading of a done full measure, oldest first."""
    return [float(r["value"]) for r in (d or {}).get("readings") or [] if isinstance(r, dict) and isinstance(r.get("value"), (int, float))]


def full_value(d):
    """The figure of a done full measure: the score mean when the cases give one, else the (default) mean; and the
    direction. (None, direction) without one."""
    if not isinstance(d, dict):
        return None, "max"
    v = d.get("value")
    return (float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None), (d.get("direction") or "max")


def close_unfinished(repo, k, closed_rev=None):
    """Why stage k is not closed «del todo» (MODELO_V12 R-31, A13): a full measure of the stage still running, or stage-k/
    in HEAD not the closed revision (the restore is not finished). [] when it is. Never raises (a fault: [])."""
    why = []
    try:
        d = os.path.dirname(receipt_path(repo, "full", "x") or "")
        for f in sorted(os.listdir(d)) if os.path.isdir(d) else []:
            if not f.endswith(".json"):
                continue
            x = keyed_receipt(repo, "full", f[:-5])
            if not x or int(x.get("stage") or 0) != int(k):
                continue
            _d, st = full_receipt(repo, k, x.get("rev"))
            if st == "running":
                why.append(f"the full measure of stage {k} ({x.get('role')}, {str(x.get('rev'))[:12]}) is still running")
        if closed_rev:
            a, b = stage_tree(repo, "HEAD", k), stage_tree(repo, closed_rev, k)
            if a is not None and b and a != b:   # a closed revision without the stage folder is gate 5's to refuse
                why.append(f"stage-{k}/ in HEAD is not the closed revision {closed_rev[:12]}: the restore is not finished")
    except Exception:  # noqa: BLE001
        pass
    return why



# ---------------------------------------------------------------- v12: the interface (MODELO_V12 A8, R-22, R-28, R-35..R-38)
# Same rule as above: nothing here calls die() or raises.
UI_STAGE = 2                 # the stage whose page every later folder carries (INTERFAZ.md §8)
UI_STATES = "states.json"    # the interface tool's states file, in the stage folder (DF_UI_STATES: another name in it)
# An area of the statement list is the interface's when a word of its name is one of these: its statements are the
# interface statements each state of the states file cites (R-37).
UI_AREA_WORDS = ("interface", "ui", "panel", "page", "dashboard", "browser", "screen")
SID = re.compile(r"\bS-\d+\.\d+\b")
LANE_WALKS = 15      # R-22: the lane's cap of walks
LANE_DROPS = 3       # R-22: dropped walks in a row that end it (the plateau)
LANE_AFTER_PASS = 30  # R-22: minutes after the stage's first PASS
LANE_RESERVE = 40    # R-22 "Stage ends - reserve": the closing measure's reserve (R-14, A4: 40 min)
LANE_R38_MIN = 45    # R-38: minutes needed between the quality lane's close and Stage ends - reserve


def ui_states_rel():
    return os.environ.get("DF_UI_STATES", "").strip() or UI_STATES


def ui_states_doc(repo, rev, n=UI_STAGE):
    """The states file of stage n as at rev (a dict), or None."""
    import json
    try:
        d = json.loads(show(repo, rev, f"stage-{int(n)}/{ui_states_rel()}") or "null")
        return d if isinstance(d, dict) else ({"states": d} if isinstance(d, list) else None)
    except Exception:  # noqa: BLE001
        return None


UI_AREA_DECLARED = "interface"   # the area the statement list declares as the interface's (MODELO_V12 §11.51 G-D (3))


def interface_area(area):
    return any(w in UI_AREA_WORDS for w in re.split(r"[\s\-_/]+", (area or "").lower()) if w)


def interface_sids(repo, rev="HEAD", n=UI_STAGE):
    """The ids of the interface statements of stage n as at rev. When the statement list declares the area 'interface'
    ('area: interface'), that declaration rules: its statements and no others (MODELO_V12 §11.51 G-D (3)). Only without
    it the words of UI_AREA_WORDS in an area's name are the fallback."""
    try:
        text = show(repo, rev, statements_path(int(n))) or ""
        items, _e = parse_statements(text, int(n))
        if UI_AREA_DECLARED in parse_defs(text)["areas"]:
            return [x["id"] for x in items if x.get("area") == UI_AREA_DECLARED]
        return [x["id"] for x in items if interface_area(x.get("area"))]
    except Exception:  # noqa: BLE001
        return []


def state_sids(doc):
    """{S-id: [state names]} of the ids the states of a states file cite ("sid": "S-2.3" or a list of them)."""
    out = {}
    states = doc.get("states") if isinstance(doc, dict) else doc
    for st in states if isinstance(states, list) else []:
        if not isinstance(st, dict):
            continue
        v = st.get("sid")
        for s in (v if isinstance(v, list) else [v]):
            if isinstance(s, str) and SID.fullmatch(s.strip()):
                out.setdefault(s.strip(), []).append(str(st.get("name")))
    return out


def uncovered_sids(repo, doc, rev="HEAD"):
    """The interface statements of stage 2 that no state of doc cites (R-37)."""
    have = state_sids(doc)
    return [s for s in interface_sids(repo, rev) if s not in have]


def ui_files(repo, rev, n, doc=None):
    """({path: blob} of stage-n at rev that are the interface's, how they were found): the files the states file names
    under "files" (paths or folders of the stage folder), else the folders of the page's static files (static, public,
    www, web, ui, frontend, assets); ({path: blob} of the whole folder, ...) when neither. R-35."""
    tree = stage_tree(repo, rev, n) or {}
    base = f"stage-{int(n)}/"
    names = (doc or {}).get("files") if isinstance(doc, dict) else None
    if isinstance(names, list) and names and all(isinstance(x, str) and x.strip() for x in names):
        pre = [base + x.strip().strip("/") for x in names]
        return {p: b for p, b in tree.items() if any(p == x or p.startswith(x + "/") for x in pre)}, "the files the states file names"
    dirs = ("static", "public", "www", "web", "ui", "frontend", "assets")
    got = {p: b for p, b in tree.items() if "/" in p[len(base):] and p[len(base):].split("/")[0] in dirs}
    return (got, "the static folders of the page") if got else (tree, "the whole stage folder (no files named, no static folder)")


def ui_detections(repo, n, revs):
    """What the tools detected on the interface of the revisions revs: the DEFECT and MISSING lines of the interface
    tool's runs on them and the failing lines of the interface step of the readiness receipt of their product. [line]"""
    import json
    out = []
    for rev in revs:
        try:
            with open(receipt_path(repo, "ui", rev)[:-5] + ".defects.json", encoding="utf-8") as f:
                d = json.load(f)
            if not KIT.signed(d):   # written by the interface tool only (MODELO_V12 §11.54 d, §11.50 a)
                continue
            out += [f"DEFECT {x}" for x in d.get("defects") or []] + [f"MISSING {x}" for x in d.get("missing") or []]
        except Exception:  # noqa: BLE001
            pass
        try:
            d, _st = ready_receipt(repo, n, rev)
            step = next((s for s in (d or {}).get("steps") or [] if s.get("name") == "interface"), None)
            out += [x for x in (step or {}).get("fails") or [] if x.startswith(("DEFECT", "MISSING"))]
        except Exception:  # noqa: BLE001
            pass
    return list(dict.fromkeys(out))


def cites_detection(summary, detections):
    """The detection a finding's summary quotes (the first 40 characters of a DEFECT or MISSING line after its word,
    whitespace aside), or None."""
    s = " ".join(str(summary or "").split())
    for d in detections:
        body = " ".join(d.split(" ", 1)[1].split()) if " " in d else d
        if len(body) >= 8 and body[:40] in s:
            return d
    return None


# §11.54(c): the class of a finding (interface, upkeep, conformity, ...) is the tool's, read from its ref and its content
# (family and summary) against these closed lists, never from the word the seat chose for its family. A word of a list
# anywhere in the family or the summary, or one of its phrases, puts the finding in that class.
INTERFACE_WORDS = ("interface", "ui", "ux", "gui", "usability", "usable", "visual", "visually", "layout",
                   "design", "page", "pages", "panel", "dashboard", "browser", "screen", "screens", "rubric", "presentation",
                   "css", "html", "button", "buttons", "navigation", "nav", "menu", "font", "fonts", "colour", "colours", "color",
                   "colors", "contrast", "accessibility", "a11y", "responsive", "cramped", "cluttered", "aesthetic", "aesthetics",
                   "adoption", "judge", "styling", "typography", "spacing", "whitespace", "polish")
INTERFACE_FAMILY_ONLY = ("look", "looks", "style", "styles")
INTERFACE_PHRASES = ("user experience", "user interface", "front end", "front-end", "frontend")
UPKEEP_WORDS = ("maintainability", "maintainable", "maintenance", "readability", "readable", "unreadable", "upkeep",
                "cleanliness", "leftover", "leftovers", "clarity", "refactor", "refactoring", "idiomatic", "messy", "tidy",
                "tidiness", "lint", "linting", "smell", "smells")
UPKEEP_FAMILY_ONLY = ("style", "structure", "naming", "dead", "duplication", "duplicate", "duplicated", "experiment",
                      "experimental", "complexity", "quality")   # words that, in a summary, also say what a service does
UPKEEP_PHRASES = ("code quality", "code style", "clean code", "hard to follow", "hard to read", "hard to understand",
                  "dead code", "duplicated code", "duplicated block", "copy paste", "copy-paste", "copied code", "unused code",
                  "unused function", "experiment file", "module names", "variable names", "function names")
# kept for the callers of v12 G-D: the old lists of the family words
INTERFACE_FAMILY_WORDS = INTERFACE_WORDS
STYLE_FAMILY_WORDS = UPKEEP_WORDS + UPKEEP_FAMILY_ONLY


def _family_has(family, words):
    return any(w in words for w in re.split(r"[\s\-_/]+", (family or "").lower()) if w)


def _content_has(text, words, phrases):
    t = " ".join(re.split(r"[^a-z0-9\-]+", (text or "").lower()))
    return any(w in words for w in re.split(r"[\s\-_/]+", t) if w) or any(ph in t for ph in phrases)


def quotes_statement(summary, text, k=5):
    """True when a finding's summary quotes the text of its statement (§11.46): the whole text, or a run of k words of
    it (case and punctuation aside)."""
    w = lambda x: re.findall(r"[a-z0-9]+", (x or "").lower())
    st, su = w(text), " " + " ".join(w(summary)) + " "
    if not st:
        return False
    runs = [st] if len(st) <= k else [st[i:i + k] for i in range(len(st) - k + 1)]
    return any(" " + " ".join(r) + " " in su for r in runs)


# statement_texts(repo, n[, rev]): defined once above (the frozen lists, §11.30, §11.46, §11.49), used by both gates.


def finding_class(f, texts=None):
    """The class of a finding, decided by the tool (§11.54(c), R-36, R-29): "conformity" (its ref is a statement id and
    its summary quotes the statement's text, §11.46), "case" (a family the case tool judges), "interface" (its ref is
    interface, or its content is the interface's), "upkeep" (its content is maintainability or style) or "other". A ref
    S-id whose summary does not quote its statement is classed by its content like any other; texts: {S-id: text}."""
    ref = (f.get("ref") or "").strip()
    content = f"{f.get('family') or ''} {f.get('summary') or ''}"
    if SID.fullmatch(ref) and texts is not None and ref in texts and quotes_statement(f.get("summary"), texts[ref]):
        return "conformity"
    if case_family(f.get("family")):
        return "case"
    fam = f.get("family") or ""
    if ref.lower() == "interface" or _content_has(content, INTERFACE_WORDS, INTERFACE_PHRASES) \
            or (_family_has(fam, INTERFACE_FAMILY_ONLY) and not _family_has(fam, UPKEEP_FAMILY_ONLY + UPKEEP_WORDS)):
        return "interface"
    if _content_has(content, UPKEEP_WORDS, UPKEEP_PHRASES) or _family_has(fam, UPKEEP_FAMILY_ONLY):
        return "upkeep"
    return "conformity" if SID.fullmatch(ref) else "other"


def interface_finding(f, texts=None):
    """A finding of the interface that stands only on a tool's detection (R-36, §11.54(c))."""
    return finding_class(f, texts) == "interface"


def style_finding(f, texts=None):
    """A finding of maintainability or style that stands only on the maintainability scan (R-29, §11.54(c))."""
    return finding_class(f, texts) == "upkeep"


def walk_dir(repo):
    """<common git dir>/df/walk: the same folder from the repository and from a worktree of it (the lane's copy)."""
    rc, d = git_try(repo, "rev-parse", "--path-format=absolute", "--git-common-dir")
    return os.path.join(d.strip(), "df", "walk") if rc == 0 else None


def walk_ledger_checked(repo, n):
    """(walks, why) of stage n: the walks of <git dir>/df/walk/stage-N.jsonl that the walk tool wrote (each line signed
    with the kit's key, numbered and chained to the one before it), oldest first, and why the ledger cannot be trusted
    (None when it can): a line not written by the tool, a line taken out, the ledger cut short of the tool's own count
    (stage-N.count), or no ledger while the lock log holds takes of that stage's walks. The ledger only grows; when it
    is missing or cut the cap of walks counts as spent (MODELO_V12 §11.54 d, §11.50 a). Never raises."""
    import json
    try:
        W = walk_dir(repo)
        p, cp = os.path.join(W, f"stage-{int(n)}.jsonl"), os.path.join(W, f"stage-{int(n)}.count")
        raw = [json.loads(l) for l in open(p, encoding="utf-8") if l.strip()] if os.path.exists(p) else []
    except Exception:  # noqa: BLE001
        return [], "the walk ledger cannot be read"
    good, prev = [], ""
    for i, d in enumerate(raw):
        if not KIT.signed(d) or d.get("k") != i or d.get("prev", "") != prev:
            return good, f"line {i + 1} of the walk ledger was not written by the walk tool (or a line before it was taken out)"
        good.append(d); prev = d["sig"]
    try:
        mark = json.load(open(cp, encoding="utf-8")) if os.path.exists(cp) else None
    except (OSError, ValueError):
        mark = {}
    if mark is not None:
        if not KIT.signed(mark):
            return good, "the walk ledger's count was not written by the walk tool"
        if int(mark.get("count") or 0) > len(good) or (good and int(mark.get("count") or 0) == len(good) and mark.get("last") != good[-1]["sig"]):
            return good, f"the walk ledger was cut: {len(good)} walk(s), the walk tool recorded {mark.get('count')}"
    elif not good:
        takes = lock_log_takes() or []
        if any(t["label"].startswith(f"dfwalk s{int(n)} ") for t in takes):
            return good, "the walk ledger is missing, and the lock log holds walks of this stage"
    return good, None


def walk_append(repo, n, rec):
    """Append one walk to the ledger of stage n, signed and chained, and the tool's own count beside it."""
    import json
    W = walk_dir(repo)
    led, _why = walk_ledger_checked(repo, n)
    rec = KIT.sign(dict(rec, k=len(led), prev=led[-1]["sig"] if led else ""))
    with open(os.path.join(W, f"stage-{int(n)}.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps(rec) + "\n")
    with open(os.path.join(W, f"stage-{int(n)}.count"), "w", encoding="utf-8") as f:
        json.dump(KIT.sign({"stage": int(n), "count": len(led) + 1, "last": rec["sig"]}), f)
    return rec


def walk_mark(repo, n):
    """Before a walk or a judge reading takes the lock: when the ledger can be trusted and the tool has no count beside
    it yet, write the tool's own count (signed) of the walks so far. A walk that then fails for a fault of the tool (no
    browser, a page that will not serve) leaves takes of the lock and no ledger line: with the count written, that is
    no longer read as a missing ledger (which spends the cap of walks, §11.54 d). A ledger taken out afterwards is still
    caught: the count is ahead of it, or the count is missing while the lock log holds takes (r4, run 2 fault)."""
    import json
    try:
        W = walk_dir(repo)
        os.makedirs(W, exist_ok=True)
        cp = os.path.join(W, f"stage-{int(n)}.count")
        if os.path.exists(cp):
            return
        led, why = walk_ledger_checked(repo, n)
        if why:
            return
        with open(cp, "w", encoding="utf-8") as f:
            json.dump(KIT.sign({"stage": int(n), "count": len(led), "last": led[-1]["sig"] if led else ""}), f)
    except Exception:  # noqa: BLE001
        return


def walk_ledger(repo, n):
    """The walks of stage n the walk tool wrote (walk_ledger_checked), oldest first."""
    return walk_ledger_checked(repo, n)[0]


def first_pass_at(repo, n):
    """Epoch of the first PASS verdict of stage n, or None."""
    try:
        fp = first_pass(repo, n)
        return fp["at"] if fp else None
    except Exception:  # noqa: BLE001
        return None


def quality_lane_close(repo, n):
    """How the quality lane of stage n closed (R-27, R-38): {"why": "stagnation" | the reason, "at": epoch}, read from the
    lane signal the quality lane writes (<git dir>/df/lane/stage-N.json: state closed, reason, closed_at), or None while
    it is open (or never recorded). One source for both lanes (integration fix: G-C writes it, G-D reads it)."""
    try:
        x = lane_signal(repo, n)
        if not x or x.get("state") != "closed":
            return None
        reason = str(x.get("reason") or "")
        at = x.get("closed_at") or x.get("t")
        if at is None:
            return None
        return {"why": "stagnation" if reason.startswith("stagnation") else (reason or "closed"), "at": float(at)}
    except Exception:  # noqa: BLE001
        return None


def lanes_after_pass():
    """R-60: True when the operator's DF_LANES_AFTER_PASS is 1: the improvement lanes open only after the first PASS."""
    try:
        return KIT.operator_num("DF_LANES_AFTER_PASS") >= 1
    except Exception:  # noqa: BLE001
        return False


def ui_lane(repo, n, at=None):
    """The interface lane of stage n (R-22, R-38): {"open": bool, "why": text, "walks", "drops" (dropped in a row),
    "cut_at": epoch or None, "cut": the reason it is cut or None}. Stage 2 has it from the start; stage 4 only when its
    quality lane closed by stagnation with more than LANE_R38_MIN minutes left to Stage ends - reserve; stages 1 and 3
    never. The tool cuts it, never a seat: LANE_WALKS walks, LANE_DROPS dropped in a row, or its clock
    min(first PASS + LANE_AFTER_PASS min, Stage ends - LANE_RESERVE min)."""
    t = now() if at is None else at
    n = int(n)
    walks, tampered = walk_ledger_checked(repo, n)
    drops = 0
    for w in reversed(walks):
        if w.get("result") != "dropped":
            break
        drops += 1
    lane = {"stage": n, "exists": False, "open": False, "walks": len(walks), "drops": drops, "cut_at": None, "cut": None, "why": ""}
    se = stage_ends(repo, n)
    end = se - LANE_RESERVE * 60 if se else None
    if n == UI_STAGE:
        lane["why"] = f"stage {n}: the interface lane runs from the start"
    elif n == 4:
        q = quality_lane_close(repo, n)
        if not q:
            lane["why"] = "stage 4: the quality lane is not closed (R-38: the interface lane opens only after it closes by stagnation)"
            return lane
        if q.get("why") != "stagnation":
            lane["why"] = f"stage 4: the quality lane closed by {q.get('why')}, not by stagnation (R-38)"
            return lane
        if end is None or end - float(q["at"]) <= LANE_R38_MIN * 60:
            lane["why"] = (f"stage 4: the quality lane closed by stagnation with {int((end - float(q['at'])) // 60) if end else '?'} min "
                           f"to Stage ends - reserve, not more than {LANE_R38_MIN} (R-38)")
            return lane
        lane["why"] = "stage 4: the quality lane closed by stagnation with time left: the interface lane opens (R-38)"
    else:
        lane["why"] = f"stage {n}: no interface lane (only stage {UI_STAGE}, and stage 4 under R-38)"
        return lane
    lane["exists"] = True
    fp = first_pass_at(repo, n)
    if not fp and lanes_after_pass():
        lane["exists"] = False
        lane["why"] = f"stage {n}: the interface lane opens only after the first PASS (R-60, DF_LANES_AFTER_PASS=1)"
        return lane
    clocks = [x for x in (fp + LANE_AFTER_PASS * 60 if fp else None, end) if x is not None]
    lane["cut_at"] = min(clocks) if clocks else None
    if tampered:   # the ledger only grows: missing or cut, the cap counts as spent (MODELO_V12 §11.54 d)
        lane["walks"] = max(len(walks), LANE_WALKS)
        lane["cut"] = f"{tampered}: the cap of {LANE_WALKS} walks counts as spent"
    elif len(walks) >= LANE_WALKS:
        lane["cut"] = f"{len(walks)} walks, the cap of {LANE_WALKS}"
    elif drops >= LANE_DROPS:
        lane["cut"] = f"{drops} walks dropped in a row (the plateau, {LANE_DROPS})"
    elif lane["cut_at"] is not None and t >= lane["cut_at"]:
        lane["cut"] = f"its clock ({iso(lane['cut_at'])}: min(first PASS + {LANE_AFTER_PASS} min, Stage ends - {LANE_RESERVE} min))"
    lane["open"] = lane["cut"] is None
    return lane


def ui_patch_rel(n):
    """The kept walks' cumulative patch of stage n, in the auditor's folder (R-22)."""
    return f"audit/stage-{int(n)}/ui/best.patch"


def ui_states_lost(repo, ref, rev, n=UI_STAGE):
    """The states of the states file of stage n at ref that rev no longer has: [state name or 'sid S-k.j'] (§11.54(a): at
    the lane's cut the states never go back). [] when ref has no states file."""
    a, b = ui_states_doc(repo, ref, n), ui_states_doc(repo, rev, n)
    if a is None:
        return []
    names = lambda d: [str(s.get("name")) for s in ((d or {}).get("states") or []) if isinstance(s, dict)]
    mine = set(names(b))
    lost = [x for x in names(a) if x not in mine]
    have = state_sids(b or {})
    return lost + [f"sid {s}" for s in state_sids(a) if s not in have]


def ui_cut_reference(repo, n, rev):
    """The revision whose states a READY after the lane's cut must keep (§11.54(a)): the best kept walk's, else the last
    READY of the stage before rev (its Ready line in the plan), else None."""
    kept = [w for w in walk_ledger(repo, n) if w.get("result") in ("base", "kept")]
    if kept:
        return kept[-1]["rev"]
    try:
        ready = [x["rev"] for x in parse_plan(show(repo, "HEAD", plan_path(n)) or "")["ready"] if x["stage"] == int(n)]
    except Exception:  # noqa: BLE001
        ready = []
    ready = [x for x in ready if not rev.startswith(x) and not x.startswith(rev)]
    return ready[-1] if ready else None


def ui_patch_state(repo, n, rev):
    """Where the lane's patch of stage n stands for rev (§11.54(b)): {"state": "none" (no walk kept after the base: no
    patch), "integrated" (rev carries it), "withdrawn" (the auditor took it out of HEAD, or left it empty) or "pending",
    "best": the best kept walk or None, "why": text}."""
    import subprocess as sp, tempfile
    kept = [w for w in walk_ledger(repo, n) if w.get("result") == "kept"]
    if not kept:
        return {"state": "none", "best": None, "why": "no walk kept after the base: the lane has no patch"}
    best, rel = kept[-1], ui_patch_rel(n)
    text = show(repo, "HEAD", rel)
    if text is not None and not text.strip():
        return {"state": "withdrawn", "best": best, "why": f"{rel} is empty in HEAD"}
    if text is None:
        rc, o = git_try(repo, "log", "--format=%H", "--diff-filter=D", "-1", "HEAD", "--", rel)
        if rc == 0 and o.strip():
            return {"state": "withdrawn", "best": best, "why": f"{rel} was taken out in {o.strip()[:12]}"}
    mine, _h = ui_files(repo, rev, n, ui_states_doc(repo, rev, n))
    theirs, _h2 = ui_files(repo, best["rev"], n, ui_states_doc(repo, best["rev"], n))
    if mine and mine == theirs:
        return {"state": "integrated", "best": best, "why": f"the interface files of {rev[:12]} are those of the best kept walk"}
    if text is None:
        try:
            text = open(os.path.join(repo, rel), encoding="utf-8").read()
        except OSError:
            text = None
    if text and text.strip():
        d = tempfile.mkdtemp(prefix="df-patch-")
        try:
            pf, idx = os.path.join(d, "p"), os.path.join(d, "index")
            open(pf, "w").write(text)
            env = dict(os.environ, GIT_INDEX_FILE=idx)
            ok = sp.run(["git", "-C", repo, "read-tree", rev], env=env, capture_output=True).returncode == 0 and \
                sp.run(["git", "-C", repo, "apply", "--cached", "--check", "-R", pf], env=env, capture_output=True).returncode == 0
        finally:
            import shutil
            shutil.rmtree(d, ignore_errors=True)
        if ok:
            return {"state": "integrated", "best": best, "why": f"{rev[:12]} carries {rel}"}
    return {"state": "pending", "best": best,
            "why": f"{rev[:12]} does not carry the lane's patch {rel} (best kept walk {best['rev'][:12]}) and it is not withdrawn"}


def limit_same_product(repo, n, rev):
    """R-59: the limit receipts of other revisions whose stage-n folder is the same product as rev's, newest first."""
    tree = product_tree(repo, rev, n)
    p = receipt_path(repo, "limit", "x")
    d = os.path.dirname(p) if p else None
    out_ = []
    if not (tree and d and os.path.isdir(d)):
        return out_
    for f in os.listdir(d):
        if not f.endswith(".json"):
            continue
        try:
            r = json.load(open(os.path.join(d, f)))
        except (OSError, ValueError):
            continue
        rv = str(r.get("rev") or "")
        if rv and rv != rev and int(r.get("stage") or 0) == int(n) and product_tree(repo, rv, n) == tree:
            out_.append(r)
    return sorted(out_, key=lambda r: float(r.get("ended") or 0), reverse=True)


def ui_patch_fit(repo, n, text=None, treeish="HEAD"):
    """R-57 (ANALISIS_RUN5 F6): does the lane's patch of stage n (text, else HEAD's or the work tree's best.patch) fit
    the builder's head (treeish)? The auditor writes it in a copy of its own, from the base walk to its walk; the builder
    keeps changing the stage meanwhile, and in run 5 the patch no longer applied (about one hour lost). Returns
    {"state": "none" (no patch, or empty) | "integrated" (treeish already carries it) | "applies" | "rebased" (it did
    not apply as written; a three-way merge on the files' history applies it cleanly: "text" is the patch made again
    against treeish) | "conflict" (not even the merge: "files" are the files in conflict) | "fault", "text", "why"}.
    Neither the work tree nor the repository's index is touched."""
    import tempfile, shutil
    rel = ui_patch_rel(n)
    if text is None:
        text = show(repo, "HEAD", rel)
        if text is None:
            try:
                text = open(os.path.join(repo, rel), encoding="utf-8").read()
            except OSError:
                text = None
    if not (text or "").strip():
        return {"state": "none", "text": text or "", "why": f"no patch in {rel}"}
    if patch_applies(repo, treeish, text, reverse=True):
        return {"state": "integrated", "text": text, "why": f"{treeish} already carries it"}
    if patch_applies(repo, treeish, text):
        return {"state": "applies", "text": text, "why": f"it applies to {treeish} as written"}
    tmp = tempfile.mkdtemp(prefix="df-fit-")
    try:
        env = _index_env(tmp)
        head = git(repo, "rev-parse", f"{treeish}^{{tree}}").strip()
        if subprocess.run(["git", "-C", repo, "read-tree", head], capture_output=True, env=env).returncode:
            return {"state": "fault", "text": text, "why": f"{treeish} cannot be read"}
        r = subprocess.run(["git", "-C", repo, "apply", "--cached", "--3way", "-"], input=text.encode(), capture_output=True, env=env)
        if r.returncode:
            u = subprocess.run(["git", "-C", repo, "diff", "--cached", "--name-only", "--diff-filter=U"], capture_output=True,
                               text=True, env=env).stdout.split()
            err = r.stderr.decode(errors="replace").strip().splitlines()
            return {"state": "conflict", "text": text, "files": sorted(set(u)),
                    "why": f"it does not apply to {treeish}, not even by a three-way merge: "
                           + (", ".join(sorted(set(u))) if u else (err[-1] if err else "git apply failed"))}
        new = subprocess.run(["git", "-C", repo, "write-tree"], capture_output=True, text=True, env=env).stdout.strip()
        d = subprocess.run(["git", "-C", repo, "diff", "--binary", head, new], capture_output=True, text=True).stdout
        return {"state": "rebased", "text": d, "why": f"made again against {treeish} by a three-way merge"}
    except Exception as e:  # noqa: BLE001
        return {"state": "fault", "text": text, "why": f"{type(e).__name__}"}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def judge_note(repo, n, rev):
    """The AUDIT's interface note of the product of rev: {"readings": [adopt of counted readings], "done": bool,
    "line": text}. Two readings (two equal captures of a deterministic page are two readings, §11.54(f)); a third when they
    differ by more than 1.5."""
    import json
    W = walk_dir(repo)
    tree = product_tree(repo, rev, n) or rev
    J = os.path.join(W or "", f"judge-stage-{n}.jsonl")
    try:
        jl = [json.loads(l) for l in open(J)] if W and os.path.exists(J) else []
    except (OSError, ValueError):
        jl = []
    rs = [int(x["adopt"]) for x in jl if x.get("tree") == tree and KIT.signed(x)]   # equal captures are readings of their own (§11.54(f)); the judge's own only (§11.54 d)
    need = 2 if len(rs) < 2 or max(rs[:2]) - min(rs[:2]) <= 1.5 else 3
    done = len(rs) >= need
    mean = sum(rs) / len(rs) if rs else None
    line = (f"interface {mean:.1f}/10, mean of {len(rs)} readings of the blind judge with fresh screens ({', '.join(map(str, rs))}); "
            "it informs the AUDIT and never blocks") if done else \
        (f"interface note incomplete: {len(rs)} of {need} readings of the blind judge with fresh screens"
         + (" (the first two differ by more than 1.5: a third)" if need == 3 else "") + "; run dfwalk --judge again")
    return {"readings": rs, "done": done, "line": line, "need": need}
