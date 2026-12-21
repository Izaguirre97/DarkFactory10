"""The operator's configuration and the lock witness of the factory's tools (MODELO_V12 §11.44, §11.45).

Operator's configuration (§11.44). What a tool measures and how it takes the machine lock is set by the operator, in
the kit file operator.env beside the tools (NAME=VALUE lines; the seats' file tools and shell lines cannot write the
tools folder). The guarded names: the lock's (DF_LOCK, DF_LOCK_*), the measure's (DF_READY_SERVE, DF_WORLDCASE,
DF_WORLD_*, DF_SEAL_MIN, DF_QUICK_MAX, DF_CASE_*, DF_QUALITY_SERVE, DF_SIMULATOR_USE, DF_SERVE_CPUS, DF_SERVE_MEMORY,
DF_CHECK_CMD, DF_CHECK_CLAIM), the clock (DF_NOW), the cgroup root (DF_CGROUP_ROOT), and every other name the file
holds. Run by a seat (DF_SEAT), a tool takes each from the file; a value in the environment that differs from the
file's (or that the file does not set) is an error: STATUS error, exit 3, nothing measured. Run by the operator (no
DF_SEAT), the environment comes first and the file fills in what it leaves out. Test batteries use fakes only
through that file (a copy of the tools folder of their own).

Lock witness (§11.45). The class of a take is asked by a factory tool with a witness only it and dflock know: a
key in the kit file .dfwitness (created by the first tool that needs it, mode 600), with which the tool signs its
request (class, tool, its pid) and hands it to dflock through an inherited descriptor (--witness FD), never through
the command line or the environment. dflock hands the command it runs for a tool the same kind of witness ("you are
inside take P"), again through a descriptor; a tool honours "already inside the lock" only with it. The witness never
reaches a command a seat wrote: dflock closes every descriptor, and a tool does not pass it on.
"""
import hashlib, hmac, json, os, secrets, tempfile

KIT = os.path.dirname(os.path.realpath(__file__))
OPERATOR_FILE = os.path.join(KIT, "operator.env")
WITNESS_FILE = os.path.join(KIT, ".dfwitness")
DFLOCK = os.path.join(KIT, "dflock")
GUARDED = {"DF_OBJECTION_MIN", "DF_READY_SERVE", "DF_WORLDCASE", "DF_SEAL_MIN", "DF_QUICK_MAX", "DF_LOCK", "DF_LOCK_LOG", "DF_LOCK_TAKE_MAX",
           "DF_LOCK_HELD", "DF_LOCK_HOLDER_PID", "DF_NOW", "DF_CGROUP_ROOT", "DF_QUALITY_SERVE", "DF_SIMULATOR_USE",
           "DF_SERVE_CPUS", "DF_SERVE_MEMORY", "DF_CHECK_CMD", "DF_CHECK_CLAIM"}
GUARDED_PREFIXES = ("DF_LOCK_", "DF_WORLD_", "DF_CASE_", "DF_READY_", "DF_QUICK_", "DF_SEAL_", "DF_LIMIT_", "DF_IMPROVE_", "DF_FULL_")
# The witness's own names (a descriptor number and a pid, worth nothing without the key) are not configuration.
WITNESS_VARS = {"DF_WITNESS_INSIDE"}
# MODELO_V12 §11.56(a) (A1, A2, A12-A14): every DF_* name is the operator's but this white list: who the seat is and
# where it works (DF_SEAT, DF_REPO), the challenge package and its track (DF_PACKAGE, DF_TRACK; the tools that run it
# take the operator's, see tool_env and dfcheck), the memory cap of the seat's machine (DF_MEM_CAP*), the witness, and
# the names of CHILD_VARS: they are no setting of the run.
PACKAGE_VARS = ("DF_PACKAGE", "DF_TRACK")
# MODELO_V12 §11.57(a), R-39: a tool gives another tool no order through the environment (an order is a visible
# argument, such as dfspec N --open-check). A DF_* name a tool puts in the environment of a program it starts is
# admitted only here: the name, who puts it, and why a seat that puts it itself changes no measure. A name a tool gives
# its child that is not here (nor in the white list) is refused by the child's guard: STATUS error. The static scanner
# (tests/check_childvars.py, test_v12_specchild.sh) fails on such a name, and on a name here that no tool puts any more.
CHILD_VARS = {
    "DF_URL": ("ready (the tests of a stage), dfratchet (the tests it tags)",
               "the address of the service the tool itself serves for the tests it runs; the tests only read it"),
    "DF_MODE": ("ready (the tests of a stage)",
                "the mode (base or default) of the service the tool serves for the tests; the tests only read it"),
    "DF_QUALITY_MODE": ("dfquality, dfcycle (the case command of a reading)",
                        "the mode of the reading the tool itself serves; the case command only echoes it in its line"),
    "DF_CYCLE": ("dfcycle (the guard's lines of a keep)", "a mark of the keep's command: no tool reads it"),
    "DF_PREFLIGHT_STAGE": ("dfspec (its light preflight)",
                           "the stage whose browser check the light preflight makes: a WARN or a FAILED line, no measure"),
    "DF_RESTORE_REV": ("dfstage restore (its commit)",
                       "lets through the READY hold only a commit whose stage folder is exactly that revision's, which "
                       "is in HEAD's history (_dflib.restore_exempt): it puts back a folder the stage already had"),
}
OPEN_VARS = {"DF_SEAT", "DF_REPO", *PACKAGE_VARS} | WITNESS_VARS | set(CHILD_VARS)
OPEN_PREFIXES = ("DF_MEM_CAP",)
# The operator's thresholds of the lead's watch (MODELO_V12 §11.57 c, f, i; R-40, R-42): guarded names of operator.env,
# which seatenv writes with these values when the operator gives none. A reader takes the file's value (the guard puts
# it in the environment); these defaults only stand in when the file has none (a kit made by hand).
OPERATOR_DEFAULTS = {
    "DF_WATCH_UNREAD_MIN": "3",    # R-40: an unread message of the lead older than this ends its wait
    "DF_WATCH_STALL_MIN": "20",    # R-42: no commit of any seat for this long, the lock idle: EVENT stall
    "DF_WATCH_TURN_MIN": "15",     # R-42: the cap of the lead's waits within one turn
    "DF_WATCH_BLOCK_MIN": "40",    # R-42 (§11.57 i): the watch writes BLOQUEO sala quieta (20 + 20)
    # §11.57 h: the paired rule of C5 and C7 (one reading per revision on the same seeds, once two readings of the
    # anchor agree): a win needs the mean up and no more than DF_PAIRED_WORSE_MAX of the DF_PAIRED_SEEDS seeds worse;
    # DF_PAIRED_TOL is how far two figures of one seed may be apart and still be the same (I17/I18 = 0)
    "DF_PAIRED_SEEDS": "6",
    "DF_PAIRED_WORSE_MAX": "1",
    "DF_PAIRED_TOL": "0",
    # R-60 (ANALISIS_RUN5 §5): 1 = the improvement lanes (the interface lane of stage 2, the quality lane of stages 3
    # and 4) open only after the stage's first PASS, for a short run; 0 (the default) = as before
    "DF_LANES_AFTER_PASS": "0",
    # R-61 (runs 10-11): the hard floor of stage 4 in minutes (dfspec A13_FLOOR4: the fastest PASS of stage 4, 150, plus
    # its close, 40); a run that wants more time for stage 4 raises it, and stage 3's Stage ends moves back by as much
    "DF_A13_FLOOR4": "190",
}


ZERO_OK = {"DF_PAIRED_TOL", "DF_PAIRED_WORSE_MAX", "DF_LANES_AFTER_PASS"}   # names whose 0 is a value, not "unset"


def operator_num(name, env=None):
    """A number of the operator's configuration: the environment's (the operator's file, after guard), else its default
    in OPERATOR_DEFAULTS. A value that is not a number above 0 (0 or more for ZERO_OK) is the default."""
    env = os.environ if env is None else env
    d = float(OPERATOR_DEFAULTS[name])
    try:
        v = float(str(env.get(name, "") or d).strip())
        return v if v > 0 or (v == 0 and name in ZERO_OK) else d
    except ValueError:
        return d


def read_operator(path=None):
    """{NAME: VALUE} of the operator's file (missing file: {}). Raises OSError/ValueError on a file it cannot read."""
    path = path or OPERATOR_FILE
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except FileNotFoundError:
        return {}
    conf = {}
    for n, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].strip()
        k, sep, v = line.partition("=")
        k = k.strip()
        if not sep or not k.replace("_", "a").isalnum() or not k[0].isalpha():
            raise ValueError(f"line {n} is not NAME=VALUE")
        v = v.strip()
        if len(v) >= 2 and v[0] == v[-1] and v[0] in "'\"":
            v = v[1:-1]
        conf[k] = v
    return conf


def guarded(name, conf=()):
    if name in OPEN_VARS or name.startswith(OPEN_PREFIXES):
        return False
    return name.startswith("DF_") or name in GUARDED or name in conf


def config_hash(conf):
    return hashlib.sha256(json.dumps(sorted(conf.items())).encode()).hexdigest()[:16]


def operator_config(tool, env=None, path=None):
    """Apply the operator's file (path: another kit's, for seatenv's own check) to env (os.environ by default). Returns
    (used, None) with the guarded settings in force, or (None, reason) when a seat's environment differs from the file
    (the caller stops: STATUS error)."""
    env = os.environ if env is None else env
    path = path or OPERATOR_FILE
    try:
        conf = read_operator(path)
    except (OSError, ValueError) as e:
        return None, f"the operator's configuration {path} cannot be read ({e})"
    seat = env.get("DF_SEAT", "")
    bad = []
    for k in sorted(set(conf) | {k for k in env if guarded(k, conf)}):
        if not guarded(k, conf):
            continue
        ev, cv = env.get(k), conf.get(k)
        if seat and ev is not None and ev != cv:
            bad.append(k)
        elif ev is None and cv is not None:
            env[k] = cv
    # The challenge package and its track (MODELO_V12 §11.56(a), B1): a seat runs the operator's. When the operator's
    # file names them, a seat's other value is an error like any other name of §11.44, and a missing one is filled.
    for k in PACKAGE_VARS:
        cv, ev = conf.get(k), env.get(k)
        if cv is None:
            continue
        same = ev is not None and (ev == cv or (k == "DF_PACKAGE" and os.path.realpath(ev) == os.path.realpath(cv)))
        if seat and ev is not None and not same:
            bad.append(k)
        elif ev is None or seat:
            env[k] = cv
    if bad:
        return None, (f"{', '.join(bad[:6])} in the environment of the {seat} seat differ{'s' if len(bad) == 1 else ''} "
                      f"from the operator's configuration ({path}): what a tool measures and how it takes the "
                      f"lock are the operator's, a seat does not set them (MODELO_V12 §11.44); nothing was measured")
    return {k: env[k] for k in sorted(env) if guarded(k, conf)}, None


USED = {}


def guard(tool):
    """operator_config for a tool's own process: on a difference, print STATUS error and exit 3."""
    used, why = operator_config(tool)
    if used is None:
        print(f"STATUS error {tool}: {why}", flush=True)
        raise SystemExit(3)
    USED.clear()
    USED.update(used)
    return used


def config_fields():
    """The operator's configuration a receipt records (MODELO_V12 §11.44): the settings and their hash, which the
    START line of the take names too (conf=HASH)."""
    if not USED:
        used, _why = operator_config("receipt", dict(os.environ))
        USED.update(used or {})
    return {"operator_config": dict(USED), "config_hash": config_hash(USED)}


def tool_env(repo, seat="auditor"):
    """The environment of a measure a tool starts on its own (the quick reading, the full measure): never the
    caller's (MODELO_V12 §11.44). A fixed PATH (the tools first), the seat it runs as, the repository, a temporary
    folder, and the operator's configuration alone."""
    env = {"PATH": os.pathsep.join([KIT, "/usr/local/sbin", "/usr/local/bin", "/usr/sbin", "/usr/bin", "/sbin", "/bin"]),
           "HOME": os.environ.get("HOME", "/root"), "LANG": "C.UTF-8", "DF_SEAT": seat, "DF_REPO": repo}
    if os.path.isdir(os.environ.get("TMPDIR", "")):
        env["TMPDIR"] = os.environ["TMPDIR"]
    try:
        conf = read_operator()
    except (OSError, ValueError):
        conf = {}
    env.update({k: v for k, v in conf.items() if k not in PACKAGE_VARS})
    # The challenge package and its track (MODELO_V12 §11.56(a), A9, B4): the job's world adapter finds the simulator
    # through them; the operator's file names them (seatenv writes them), never the caller.
    if not conf.get("DF_PACKAGE"):   # never the caller's (B4): without the operator's package nothing is measured
        print(f"STATUS error the kit names no package: DF_PACKAGE is not in the operator's configuration "
              f"({OPERATOR_FILE}); a measure the tools start runs only the operator's package (MODELO_V12 §11.56(a))",
              flush=True)
        raise SystemExit(3)
    for k in PACKAGE_VARS:
        if conf.get(k):
            env[k] = conf[k]
    return env


# ---------------------------------------------------------------- the witness
def _key():
    try:
        with open(WITNESS_FILE, "rb") as f:
            k = f.read().strip()
        if k:
            return k
    except FileNotFoundError:
        pass
    try:
        fd = os.open(WITNESS_FILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(secrets.token_hex(32))
    except FileExistsError:
        pass
    with open(WITNESS_FILE, "rb") as f:
        return f.read().strip()


def _mac(fields):
    return hmac.new(_key(), json.dumps(fields, sort_keys=True).encode(), hashlib.sha256).hexdigest()


def _fd_with(data):
    """A descriptor of an unlinked file holding data, inheritable (it is handed to the next program)."""
    fd, path = tempfile.mkstemp(prefix=".dfw-")
    os.unlink(path)
    os.write(fd, data.encode())
    os.set_inheritable(fd, True)
    return fd


def _read_fd(fd):
    try:
        data = os.pread(fd, 8192, 0).decode("utf-8", "replace")
        return json.loads(data)
    except (OSError, ValueError):
        return None


UNSIGNED = ("sig", "file", "run", "at")   # the signature, and what the readers and writers add


def sign(d):
    """d with "sig": the kit's key over its content. For the records a tool writes outside any take of the lock (the
    lane's signal and decisions, MODELO_V12 §11.50 a): a record without a valid signature was not written by a tool."""
    d = {k: v for k, v in d.items() if k not in UNSIGNED}
    d["sig"] = _mac(d)
    return d


def signed(d):
    if not isinstance(d, dict) or not d.get("sig"):
        return False
    try:
        return hmac.compare_digest(str(d["sig"]), _mac({k: v for k, v in d.items() if k not in UNSIGNED}))
    except OSError:
        return False


def request_fd(klass, tool, inside=True):
    """The witness of one request for the lock by this tool (for dflock --witness FD): class, tool, whether the
    command is the tool itself (then it gets the inside witness), and this process (dflock checks it is its caller)."""
    fields = {"kind": "request", "class": int(klass), "tool": str(tool)[:40], "inside": bool(inside), "pid": os.getpid(),
              "nonce": secrets.token_hex(8)}
    fields["mac"] = _mac({k: v for k, v in fields.items() if k != "mac"})
    return _fd_with(json.dumps(fields))


def read_request(fd):
    """The verified request behind descriptor fd (as dflock reads it), or None. Its pid must be this process (the tool
    exec'd dflock) or its parent (the tool started it)."""
    d = _read_fd(fd)
    try:
        os.close(fd)
    except OSError:
        pass
    if not isinstance(d, dict) or d.get("kind") != "request":
        return None
    mac = d.pop("mac", "")
    try:
        if not hmac.compare_digest(str(mac), _mac(d)):
            return None
    except OSError:
        return None
    if d.get("pid") not in (os.getpid(), os.getppid()) or d.get("class") not in (0, 1, 3):
        return None
    return d


def inside_fd(holder_pid, klass):
    fields = {"kind": "inside", "holder": int(holder_pid), "class": int(klass)}
    fields["mac"] = _mac({k: v for k, v in fields.items() if k != "mac"})
    return _fd_with(json.dumps(fields))


class Wrap(list):
    """A command prefix of one take of the lock; fds: the descriptors to hand over (subprocess pass_fds). Adding a
    command to it keeps them."""
    fds = ()

    def __add__(self, other):
        w = Wrap(list.__add__(self, list(other)))
        w.fds = self.fds
        return w


def lock_argv(klass, label, mx=None, tool="tool", inside=False):
    """The command prefix (a Wrap, up to and with '--') of one take of the machine lock asked by a factory tool; its
    .fds go to subprocess as pass_fds. inside: the command is the tool itself (it then gets the inside witness)."""
    fd = request_fd(klass, tool, inside)
    argv = Wrap([DFLOCK, "--witness", str(fd), "--label", str(label)[:80]])
    if mx is not None:
        argv += ["--max", f"{float(mx):g}"]
    argv.append("--")
    argv.fds = (fd,)
    return argv


def fds(wrap):
    return tuple(getattr(wrap, "fds", ()) or ())


def exec_locked(klass, label, mx, tool, argv):
    """Re-run this tool (argv) under the lock as one take of class klass: exec of dflock with the witness."""
    pre = lock_argv(klass, label, mx, tool, inside=True)
    os.execv(DFLOCK, list(pre) + list(argv))


def spawn_locked(klass, label, mx, tool, argv, log_path, cwd=None):
    """Start argv in the background under one take of the lock, in a session of its own, output to log_path: a child
    of this tool asks dflock with its own witness and becomes dflock (so the witness is its own, whatever the tool
    does next). Returns the child's pid."""
    pid = os.fork()
    if pid:
        return pid
    try:
        os.setsid()
        if cwd:
            os.chdir(cwd)
        fd = os.open(log_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o644)
        nul = os.open(os.devnull, os.O_RDONLY)
        os.dup2(nul, 0); os.dup2(fd, 1); os.dup2(fd, 2)
        exec_locked(klass, label, mx, tool, argv)
    finally:
        os._exit(127)


def _ppid(pid):
    with open(f"/proc/{pid}/stat", encoding="utf-8") as f:
        s = f.read()
    return int(s[s.rindex(")") + 2:].split()[1])


def is_ancestor(pid):
    try:
        p = os.getpid()
        for _ in range(64):
            pp = _ppid(p)
            if pp == pid:
                return True
            if pp <= 1:
                return False
            p = pp
    except (OSError, ValueError, IndexError):
        pass
    return False


_INSIDE = {"read": False, "value": None}


def inside():
    """The verified inside witness dflock handed this process ({"holder", "class"}), or None. Read once; the
    descriptor is then made non-inheritable, so nothing this tool starts receives it."""
    if _INSIDE["read"]:
        return _INSIDE["value"]
    _INSIDE["read"] = True
    raw = os.environ.get("DF_WITNESS_INSIDE", "")
    try:
        fd = int(raw.split(":")[0])
    except ValueError:
        return None
    d = _read_fd(fd)
    try:
        os.set_inheritable(fd, False)
    except OSError:
        pass
    if not isinstance(d, dict) or d.get("kind") != "inside":
        return None
    mac = d.pop("mac", "")
    try:
        if not hmac.compare_digest(str(mac), _mac(d)):
            return None
    except OSError:
        return None
    if not is_ancestor(int(d.get("holder") or 0)):
        return None
    _INSIDE["value"] = d
    return d


def lock_held():
    """True when this process runs inside a take of the machine lock, by the witness dflock handed it (§11.45)."""
    return inside() is not None


def lock_pid_now():
    d = inside()
    return int(d["holder"]) if d else None


def flock_holders(path):
    """Pids holding a flock on the file at path (/proc/locks), or set() when it cannot be read."""
    try:
        st = os.stat(path)
        with open("/proc/locks", encoding="utf-8") as f:
            lines = f.read().splitlines()
    except OSError:
        return set()
    res = set()
    for l in lines:
        w = l.split()
        if len(w) >= 6 and w[1] == "FLOCK" and w[5].rsplit(":", 1)[-1] == str(st.st_ino):
            try:
                res.add(int(w[4]))
            except ValueError:
                pass
    return res


def holder_ancestor(lock_path):
    """The pid of a dflock process (the kit's own file) that is an ancestor of this one and holds the machine lock
    now (by the kernel's lock table), or None."""
    holders = flock_holders(lock_path)
    if not holders:
        return None
    try:
        p = os.getpid()
        for _ in range(64):
            pp = _ppid(p)
            if pp in holders:
                with open(f"/proc/{pp}/cmdline", "rb") as f:
                    args = [a.decode("utf-8", "replace") for a in f.read().split(b"\0") if a]
                if any(os.path.realpath(a) == os.path.realpath(DFLOCK) for a in args[:3] if os.sep in a):
                    return pp
            if pp <= 1:
                return None
            p = pp
    except (OSError, ValueError, IndexError):
        pass
    return None
