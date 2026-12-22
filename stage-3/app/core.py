"""Exposure service state: validation, the rules, and indexes. Standard library only."""
from __future__ import annotations

import bisect
import re

import versions as V
from versions import ECOSYSTEMS

NAME_RE = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
ID_RE = re.compile(r"[A-Za-z0-9_.:-]{1,64}")
BANDS = ((90, 7), (70, 30), (40, 90), (0, 180))


class Invalid(Exception):
    """422 validation_failed."""


class Refusal(Exception):
    """A refusal with its status and code."""

    def __init__(self, status: int, code: str, message: str = ""):
        super().__init__(message or code)
        self.status, self.code, self.message = status, code, message or code


# ---- validation -------------------------------------------------------------------------

def is_int(x) -> bool:
    return type(x) is int  # bool is not an int here


def exact_keys(obj, required: set, optional: set = frozenset()) -> None:
    if not isinstance(obj, dict):
        raise Invalid("expected an object")
    keys = set(obj)
    missing = required - keys
    if missing:
        raise Invalid(f"missing field(s): {', '.join(sorted(missing))}")
    extra = keys - required - optional
    if extra:
        raise Invalid(f"unknown field(s): {', '.join(sorted(extra))}")


def v_day(x) -> int:
    if not is_int(x) or x < 0:
        raise Invalid("day must be an integer 0 or more")
    return x


def v_int(x, lo: int, hi: int, name: str) -> int:
    if not is_int(x) or x < lo or x > hi:
        raise Invalid(f"{name} must be an integer from {lo} to {hi}")
    return x


def v_name(x) -> str:
    if not isinstance(x, str) or not NAME_RE.fullmatch(x):
        raise Invalid("invalid package name")
    return x


def v_id(x, name: str = "id") -> str:
    if not isinstance(x, str) or not ID_RE.fullmatch(x):
        raise Invalid(f"invalid {name}")
    return x


def ok_id(x) -> bool:
    return isinstance(x, str) and ID_RE.fullmatch(x) is not None


def v_eco(b) -> str:
    """The ecosystem a body names, plain when it names none."""
    eco = b.get("ecosystem", "plain")
    if not isinstance(eco, str) or eco not in ECOSYSTEMS:
        raise Invalid("ecosystem must be plain, wren, heron or crane")
    return eco


def parse_version(eco: str, x) -> tuple:
    if not isinstance(x, str):
        raise Invalid("version must be a string")
    k = V.parse(eco, x)
    if k is None:
        raise Invalid(f"not a {eco} version (or longer than 64 characters): {x[:80]!r}")
    return k


def v_windows(x) -> list:
    if not isinstance(x, list) or not x:
        raise Invalid("windows must be a non-empty list")
    for w in x:
        v_int(w, 0, 6, "window")
    if len(set(x)) != len(x):
        raise Invalid("windows must be distinct")
    return list(x)


def v_ranges(x, eco: str) -> list:
    """[(lo key|None, hi key|None)] from a ranges list, in the advisory's ecosystem."""
    if not isinstance(x, list) or not 1 <= len(x) <= 10:
        raise Invalid("ranges must hold 1 to 10 ranges")
    out = []
    for r in x:
        exact_keys(r, {"introduced", "fixed"})
        lo = None if r["introduced"] is None else parse_version(eco, r["introduced"])
        hi = None if r["fixed"] is None else parse_version(eco, r["fixed"])
        if lo is not None and hi is not None and not lo < hi:
            raise Invalid("introduced must be older than fixed")
        out.append((lo, hi))
    return out


def inside(v: tuple, ranges) -> bool:
    for lo, hi in ranges:
        if (lo is None or v >= lo) and (hi is None or v < hi):
            return True
    return False


def fix_by(opened: int, severity: int) -> int:
    for floor, days in BANDS:
        if severity >= floor:
            return opened + days
    raise AssertionError


def validate_reset(body) -> None:
    exact_keys(body, {"teams", "deployments", "feed_token", "scanner_token", "ops_token"})
    if not isinstance(body["teams"], list) or not isinstance(body["deployments"], list):
        raise Invalid("teams and deployments must be lists")
    tokens = []
    team_ids = set()
    for t in body["teams"]:
        exact_keys(t, {"team_id", "token"})
        v_id(t["team_id"], "team_id")
        if t["team_id"] in team_ids:
            raise Invalid("duplicate team_id")
        team_ids.add(t["team_id"])
        tokens.append(t["token"])
    for name in ("feed_token", "scanner_token", "ops_token"):
        tokens.append(body[name])
    for tok in tokens:
        if not isinstance(tok, str) or not tok:
            raise Invalid("tokens must be non-empty strings")
    if len(set(tokens)) != len(tokens):
        raise Invalid("tokens must be unique")
    dep_ids = set()
    for d in body["deployments"]:
        exact_keys(d, {"deployment_id", "team_id", "criticality", "windows"})
        v_id(d["deployment_id"], "deployment_id")
        if d["deployment_id"] in dep_ids:
            raise Invalid("duplicate deployment_id")
        dep_ids.add(d["deployment_id"])
        if not isinstance(d["team_id"], str) or d["team_id"] not in team_ids:
            raise Invalid("deployment team_id is not a listed team")
        v_int(d["criticality"], 1, 5, "criticality")
        v_windows(d["windows"])


# ---- body validators per route (raise Invalid) --------------------------------------------

def v_requires(x, eco: str, own: str) -> tuple:
    """((ecosystem, name), lo key|None, hi key|None) per requirement, in the order given."""
    if not isinstance(x, list) or len(x) > 10:
        raise Invalid("requires must be a list of at most 10 requirements")
    out, seen = [], set()
    for r in x:
        exact_keys(r, {"package", "range"})
        name = v_name(r["package"])
        if name == own:
            raise Invalid("a release cannot require its own package")
        if name in seen:
            raise Invalid("a package is required at most once per release")
        seen.add(name)
        (lo, hi), = v_ranges([r["range"]], eco)
        out.append(((eco, name), lo, hi))
    return tuple(out)


def vb_release(b):
    exact_keys(b, {"package", "version", "day"}, {"ecosystem", "requires"})
    eco = v_eco(b)
    v_name(b["package"]); parse_version(eco, b["version"]); v_day(b["day"])
    if "requires" in b:
        v_requires(b["requires"], eco, b["package"])


def vb_yank(b):
    exact_keys(b, {"package", "version", "day"}, {"ecosystem"})
    eco = v_eco(b)
    v_name(b["package"]); parse_version(eco, b["version"]); v_day(b["day"])


def vb_freeze(b):
    exact_keys(b, {"deployment_id", "from", "until", "day"})
    v_id(b["deployment_id"], "deployment_id")
    day, frm, until = v_day(b["day"]), v_day(b["from"]), v_day(b["until"])
    if frm < day:
        raise Invalid("from must be a day at least day")
    if until < frm:
        raise Invalid("until must be a day at least from")


def vb_advisory(b):
    exact_keys(b, {"advisory_id", "package", "ranges", "severity", "likelihood", "day"},
               {"ecosystem"})
    eco = v_eco(b)
    v_id(b["advisory_id"], "advisory_id"); v_name(b["package"]); v_ranges(b["ranges"], eco)
    v_int(b["severity"], 0, 100, "severity"); v_int(b["likelihood"], 0, 1000, "likelihood")
    v_day(b["day"])


def vb_day_only(b):
    exact_keys(b, {"day"})
    v_day(b["day"])


def vb_scan(b):
    exact_keys(b, {"day", "packages"})
    v_day(b["day"])
    if not isinstance(b["packages"], list):
        raise Invalid("packages must be a list")
    seen = set()
    for p in b["packages"]:
        exact_keys(p, {"package", "version"}, {"ecosystem"})
        eco = v_eco(p)
        v_name(p["package"]); parse_version(eco, p["version"])
        if (eco, p["package"]) in seen:
            raise Invalid("package listed twice")
        seen.add((eco, p["package"]))


def vb_change(b):
    exact_keys(b, {"day"}, {"criticality", "windows"})
    v_day(b["day"])
    if "criticality" not in b and "windows" not in b:
        raise Invalid("a change needs criticality or windows")
    if "criticality" in b:
        v_int(b["criticality"], 1, 5, "criticality")
    if "windows" in b:
        v_windows(b["windows"])


def vb_token(b):
    if not isinstance(b, dict):
        raise Invalid("expected an object")
    has_role, has_team = "role" in b, "team_id" in b
    if has_role == has_team:
        raise Invalid("name exactly one of role and team_id")
    exact_keys(b, {"token", "day", "role" if has_role else "team_id"})
    if has_role and b["role"] not in ("feed", "scanner"):
        raise Invalid("role must be feed or scanner")
    if has_team:
        v_id(b["team_id"], "team_id")
    if not isinstance(b["token"], str) or not b["token"]:
        raise Invalid("token must be a non-empty string")
    v_day(b["day"])


def vb_plan(b):
    exact_keys(b, {"day", "slots"})
    v_day(b["day"]); v_int(b["slots"], 0, 1000, "slots")


# ---- state ------------------------------------------------------------------------------

class Exposure:
    __slots__ = ("dep", "adv", "pkg", "version", "opened", "fix_by", "snap")

    def __init__(self, dep, adv, pkg, version, opened, due):
        self.dep, self.adv, self.pkg, self.version = dep, adv, pkg, version
        self.opened, self.fix_by = opened, due
        self.snap = None


class Deployment:
    __slots__ = ("id", "team", "crit", "windows", "packages", "last_scan", "exp",
                 "exp_ids", "exp_by_pkg", "exp_eco", "freezes", "via", "hist", "hist_days",
                 "pk_snap")

    def __init__(self, did, team, crit, windows):
        self.id, self.team, self.crit, self.windows = did, team, crit, list(windows)
        self.packages: dict = {}      # (ecosystem, name) -> (version key, text as scanned)
        self.last_scan = None
        self.exp: dict = {}           # adv -> Exposure
        self.exp_ids: list = []       # sorted adv ids
        self.exp_by_pkg: dict = {}    # pkg -> {adv: Exposure}
        self.exp_eco: dict = {}       # ecosystem -> sorted adv ids
        self.freezes: list = []       # (from, until)
        self.via: dict = {}           # (ecosystem, name) -> tuple of top-level names reaching it
        self.hist: list = []          # snapshots at the end of each day it changed (Snap)
        self.hist_days: list = []     # their days, for bisect
        self.pk_snap = None           # the packages as a snapshot holds them (until a scan)

    def frozen(self, day: int) -> bool:
        for frm, until in self.freezes:
            if frm <= day <= until:
                return True
        return False


class Snap:  # pylint: disable=too-few-public-methods
    """A deployment as it stood at the end of a day: its record parts and its open exposures
    (sorted by advisory id) as (advisory, package, version text, via, opened_day, fix_by)."""
    __slots__ = ("crit", "windows", "packages", "last_scan", "exps")

    def __init__(self, dep: "Deployment"):
        self.crit, self.windows, self.last_scan = dep.crit, tuple(dep.windows), dep.last_scan
        pk = dep.pk_snap
        if pk is None:
            pk = dep.pk_snap = tuple((p[0], p[1], dep.packages[p][1]) for p in sorted(dep.packages))
        self.packages = pk
        out = []
        for aid in dep.exp_ids:         # an unchanged exposure shares its tuple across days
            e = dep.exp[aid]
            via = dep.via.get(e.pkg, ())
            t = e.snap
            if t is None or t[2] != e.version or t[3] != via:
                t = e.snap = (aid, e.pkg, e.version, via, e.opened, e.fix_by)
            out.append(t)
        self.exps = tuple(out)


class Advisory:
    __slots__ = ("id", "pkg", "ranges", "ranges_json", "severity", "likelihood", "published",
                 "exploited")

    def __init__(self, aid, pkg, ranges, ranges_json, severity, likelihood, published):
        self.id, self.pkg, self.ranges, self.ranges_json = aid, pkg, ranges, ranges_json
        self.severity, self.likelihood, self.published = severity, likelihood, published
        self.exploited = None


class PkgIndex:
    """Release order of one package and the known advisories' coverage in index space.
    Rebuilt only when the package's releases, advisories or exploit flags change."""

    def __init__(self, state: "State", pkg: str):  # pylint: disable=too-many-locals
        rel = state.releases.get(pkg, {})
        vers = sorted(rel)
        self.vers = vers
        self.text = [rel[v][0] for v in vers]          # each release as it was released
        self.idx = {v: i for i, v in enumerate(vers)}
        n = len(vers)
        # yanked releases are never a target: blocked like a covered version for "free"
        self.yanked = [i for i, v in enumerate(vers) if rel[v][2] is not None]
        self.yset = set(self.yanked)
        blocked = [(i, i + 1) for i in self.yanked]
        self.fcov: dict = {}          # adv -> merged intervals of versions that do not close it
        self.cov: dict = {}           # adv -> merged [(lo, hi)] covered index intervals
        self.max_free: dict = {}      # adv -> newest index not covered, or -1
        diff_w = [0] * (n + 1)        # weight (severity x exploit factor) covering each index
        diff_n = [0] * (n + 1)        # advisories covering each index
        allint = []
        for aid in state.adv_by_pkg.get(pkg, ()):
            a = state.advisories[aid]
            ints = []
            for lo, hi in a.ranges:
                i = 0 if lo is None else bisect.bisect_left(vers, lo)
                j = n if hi is None else bisect.bisect_left(vers, hi)
                if i < j:
                    ints.append((i, j))
            ints = merge(ints)
            self.cov[aid] = ints
            fints = merge(ints + blocked) if blocked else ints
            self.fcov[aid] = fints
            self.max_free[aid] = newest_free(fints, n)
            allint.extend(ints)
            w = a.severity * (10 if a.exploited is not None else 1)
            for lo, hi in ints:
                diff_w[lo] += w
                diff_w[hi] -= w
                diff_n[lo] += 1
                diff_n[hi] -= 1
        self.union = merge(allint + blocked)
        self.newest_safe = newest_free(self.union, n)
        # best_after[i]: the index j > i with the least weight still covering it, then the
        # fewest advisories, then the newest; -1 for the newest index
        best_after = [-1] * n
        run_w = run_n = 0
        rank = []
        for k in range(n):
            run_w += diff_w[k]
            run_n += diff_n[k]
            rank.append((run_w, run_n, -k))
        for k in self.yanked:
            rank[k] = (1 << 62, 1 << 62, -k)
        best = None
        for k in range(n - 1, -1, -1):
            best_after[k] = -best[2] if best is not None else -1
            if best is None or rank[k] < best:
                best = rank[k]
        self.best_after = best_after
        self._covering: dict = {}     # index -> set of advisories covering it
        self._targets: dict = {}      # running index -> (target index, closed advisory ids)

    def covering(self, j: int) -> set:
        got = self._covering.get(j)
        if got is None:
            got = {a for a, ints in self.cov.items()
                   if any(lo <= j < hi for lo, hi in ints)}
            self._covering[j] = got
        return got

    def target(self, i: int, exps: dict, state: "State"):
        """(target index, closed advisory ids, opened advisory ids) for a deployment at index i whose open exposures
        on this package are `exps` (the advisories covering i), or None when nothing newer
        closes any of them. The target leaves the least weight covering it; when that closes
        none of them, the oldest version that closes the heaviest closable one."""
        hit = self._targets.get(i)
        if hit is not None:
            return hit if hit[0] >= 0 else None
        closable = [a for a in exps if self.max_free[a] > i]
        if not closable:
            self._targets[i] = (-1, (), ())
            return None
        j = self.best_after[i]
        cov = self.covering(j)
        closed = [a for a in exps if a not in cov]
        if not closed:
            advs = state.advisories
            heavy = max(closable, key=lambda a: (advs[a].severity *
                                                 (10 if advs[a].exploited is not None else 1),
                                                 [-ord(ch) for ch in a]))
            j = self.oldest_free_after(heavy, i)
            cov = self.covering(j)
            closed = [a for a in exps if a not in cov]
        opened = tuple(sorted(a for a in cov if a not in exps))
        hit = (j, tuple(closed), opened)
        self._targets[i] = hit
        return hit

    def covered(self, aid: str, j: int) -> bool:
        for lo, hi in self.cov[aid]:
            if lo <= j < hi:
                return True
            if lo > j:
                return False
        return False

    def oldest_free_after(self, aid: str, i: int) -> int:
        """Oldest index > i, not yanked, not covered by aid, or -1."""
        j = i + 1
        for lo, hi in self.fcov[aid]:
            if hi <= j:
                continue
            if lo <= j:
                j = hi
            else:
                break
        return j if j < len(self.vers) else -1


def merge(ints):
    ints = sorted(ints)
    out = []
    for lo, hi in ints:
        if out and lo <= out[-1][1]:
            if hi > out[-1][1]:
                out[-1] = (out[-1][0], hi)
        else:
            out.append((lo, hi))
    return out


def newest_free(ints, n):
    j = n - 1
    for lo, hi in reversed(ints):
        if j >= hi:
            break
        if lo <= j:
            j = lo - 1
    return j


class State:  # pylint: disable=too-many-instance-attributes
    def __init__(self, reset: dict):
        self.reset_body = reset
        self.teams: dict = {}                  # team -> sorted dep ids
        self.deps: dict = {}
        self.tokens: dict = {}                 # token -> caller
        self.ever: set = set()
        for t in reset["teams"]:
            self.teams[t["team_id"]] = []
            self.tokens[t["token"]] = "team:" + t["team_id"]
        for role in ("feed", "scanner", "ops"):
            self.tokens[reset[f"{role}_token"]] = role
        self.ever = set(self.tokens)
        for d in reset["deployments"]:
            self.deps[d["deployment_id"]] = Deployment(d["deployment_id"], d["team_id"],
                                                       d["criticality"], d["windows"])
            self.teams[d["team_id"]].append(d["deployment_id"])
        for lst in self.teams.values():
            lst.sort()
        self.all_deps = sorted(self.deps)
        for dep in self.deps.values():
            dep.hist.append(Snap(dep))
            dep.hist_days.append(-1)
        self.dirty: set = set()                # deployments changed since the last day end
        self.floor = 0                         # lowest as_of (a stage-2 import sets it)
        self._past: dict = {}                  # as_of -> summary of that past day
        self._ends: list = []                  # days whose end is recorded for past summaries
        self._end_rec: list = []               # at each: (open, exploited open, dues, prefix w, prefix n, total w)
        self.day = 0
        self.releases: dict = {}               # pkg -> {version key: [text, day, yank day]}
        self.advisories: dict = {}
        self.adv_by_pkg: dict = {}             # pkg -> [adv ids]
        self.dep_by_pkg: dict = {}             # pkg -> set of dep ids running it
        self.plans: dict = {}                  # day -> slots (days that have a plan)
        self.keys: dict = {}                   # (caller, key) -> (path, canon, status, body)
        self.version = 0
        self.pkg_gen: dict = {}                # pkg -> generation
        self._pkg_cache: dict = {}             # pkg -> (gen, PkgIndex)
        self._summary = None
        self.n_open = 0
        self.n_xo = 0
        self.bucket_w: dict = {}               # fix_by -> sum of crit*sev*(10 if flagged)
        self.bucket_n: dict = {}               # fix_by -> count of open exposures

    # ---- the past ----
    def touch(self, day: int):
        """Before a request of `day` changes anything: a later day ends the current one, so the
        deployments changed during it keep a snapshot of how they stood at its end."""
        if day > self.day:
            self._end_day()
        if day > self.day and self.dirty:
            d = self.day
            for did in self.dirty:
                dep = self.deps[did]
                if dep.hist_days[-1] == d:
                    dep.hist[-1] = Snap(dep)
                else:
                    dep.hist.append(Snap(dep))
                    dep.hist_days.append(d)
            self.dirty.clear()

    def _end_day(self):
        """The summary figures at the end of the current day: every exploited flag in force then
        has a day at or before it, so any later day up to the next record is read from these."""
        dues = sorted(self.bucket_w)
        pw, pn = [0], [0]
        for due in dues:
            pw.append(pw[-1] + self.bucket_w[due])
            pn.append(pn[-1] + self.bucket_n[due])
        rec = (self.n_open, self.n_xo, dues, pw, pn)
        if self._ends and self._ends[-1] == self.day:
            self._end_rec[-1] = rec
        else:
            self._ends.append(self.day)
            self._end_rec.append(rec)

    def as_of_ok(self, d: int) -> bool:
        return self.floor <= d <= self.day

    def snap_at(self, dep: "Deployment", d: int):
        """The deployment's snapshot at the end of day d < self.day."""
        return dep.hist[bisect.bisect_right(dep.hist_days, d) - 1]

    def dep_record_at(self, dep: "Deployment", d: int) -> dict:
        if d >= self.day:
            return self.dep_record(dep)
        sn = self.snap_at(dep, d)
        return {"deployment_id": dep.id, "team_id": dep.team, "criticality": sn.crit,
                "windows": list(sn.windows),
                "packages": [{"ecosystem": e, "package": n, "version": v}
                             for e, n, v in sn.packages],
                "last_scan_day": sn.last_scan}

    def _past_record(self, did: str, t, d: int) -> dict:
        aid, pkg, v, via, opened, due = t
        x = self.advisories[aid].exploited
        return {"deployment_id": did, "advisory_id": aid, "ecosystem": pkg[0],
                "package": pkg[1], "version": v, "via": list(via), "opened_day": opened,
                "fix_by": due, "exploited": x is not None and x <= d, "overdue": d > due}

    def list_exposures_at(self, dep_ids: list, limit: int, after, eco, d: int):
        if d >= self.day:
            return self.list_exposures(dep_ids, limit, after, eco)
        out = []
        start = 0 if after is None else bisect.bisect_left(dep_ids, after[0])
        for k in range(start, len(dep_ids)):
            dep = self.deps[dep_ids[k]]
            skip = after[1] if after is not None and dep.id == after[0] else None
            for t in self.snap_at(dep, d).exps:
                if (eco is not None and t[1][0] != eco) or (skip is not None and t[0] <= skip):
                    continue
                if len(out) == limit:
                    return out, True
                out.append(self._past_record(dep.id, t, d))
        return out, False

    def summary_at(self, d: int) -> dict:
        if d >= self.day:
            return self.summary()
        k = bisect.bisect_right(self._ends, d) - 1
        if k >= 0:
            n, xo, dues, pw, pn = self._end_rec[k]
            j = bisect.bisect_left(dues, d)        # fix-by days before d: overdue on d
            return {"day": d, "open_exposures": n, "overdue": pn[j], "exploited_open": xo,
                    "risk": pw[-1] + 4 * pw[j]}
        return self.summary_walk(d)

    def summary_walk(self, d: int) -> dict:
        """The past summary from the deployments' snapshots (no end-of-day record before d)."""
        got = self._past.get(d)
        if got is not None:
            return got
        n = overdue = xo = risk = 0
        advs = self.advisories
        for did in self.all_deps:
            sn = self.snap_at(self.deps[did], d)
            crit = sn.crit
            for t in sn.exps:
                a = advs[t[0]]
                w = crit * a.severity
                n += 1
                if a.exploited is not None and a.exploited <= d:
                    w *= 10
                    xo += 1
                if d > t[5]:
                    w *= 5
                    overdue += 1
                risk += w
        got = {"day": d, "open_exposures": n, "overdue": overdue, "exploited_open": xo,
               "risk": risk}
        if len(self._past) >= 256:
            self._past.pop(next(iter(self._past)))
        self._past[d] = got
        return got

    def compute_via(self, dep: "Deployment"):
        """Each run package's top-level packages: those no other run package requires, followed
        down the requirements between run packages."""
        run = dep.packages
        rels = self.releases
        edges, required = {}, set()
        for p, (k, _t) in run.items():
            es = [q for q, _lo, _hi in rels[p][k][3] if q in run]
            edges[p] = es
            required.update(es)
        via = {p: set() for p in run}
        for top in sorted(set(run) - required):
            seen, stack = set(), [top]
            while stack:
                q = stack.pop()
                if q not in seen:
                    seen.add(q)
                    via[q].add(top[1])
                    stack.extend(edges[q])
        dep.via = {p: tuple(sorted(v)) for p, v in via.items()}

    # ---- helpers ----
    def bump(self, pkg: str | None = None):
        self.version += 1
        if pkg is not None:
            self.pkg_gen[pkg] = self.pkg_gen.get(pkg, 0) + 1

    def pindex(self, pkg: str) -> PkgIndex:
        gen = self.pkg_gen.get(pkg, 0)
        hit = self._pkg_cache.get(pkg)
        if hit and hit[0] == gen:
            return hit[1]
        idx = PkgIndex(self, pkg)
        self._pkg_cache[pkg] = (gen, idx)
        return idx

    def weight(self, e: Exposure, d: int) -> int:
        a = self.advisories[e.adv]
        w = self.deps[e.dep].crit * a.severity
        if a.exploited is not None and a.exploited <= d:
            w *= 10
        if d > e.fix_by:
            w *= 5
        return w

    # ---- exposures ----
    def _account(self, crit: int, a: Advisory, due: int, sign: int):
        w = crit * a.severity * (10 if a.exploited is not None else 1)
        self.bucket_w[due] = self.bucket_w.get(due, 0) + sign * w
        n = self.bucket_n.get(due, 0) + sign
        if n:
            self.bucket_n[due] = n
        else:
            del self.bucket_n[due]
            del self.bucket_w[due]
        self.n_open += sign
        if a.exploited is not None:
            self.n_xo += sign

    def _open(self, dep: Deployment, a: Advisory, v: str, day: int):
        e = Exposure(dep.id, a.id, a.pkg, v, day, fix_by(day, a.severity))
        self.dirty.add(dep.id)
        dep.exp[a.id] = e
        bisect.insort(dep.exp_ids, a.id)
        bisect.insort(dep.exp_eco.setdefault(a.pkg[0], []), a.id)
        dep.exp_by_pkg.setdefault(a.pkg, {})[a.id] = e
        self._account(dep.crit, a, e.fix_by, 1)

    def _close(self, dep: Deployment, aid: str):
        e = dep.exp.pop(aid)
        i = bisect.bisect_left(dep.exp_ids, aid)
        del dep.exp_ids[i]
        lst = dep.exp_eco[e.pkg[0]]
        del lst[bisect.bisect_left(lst, aid)]
        bp = dep.exp_by_pkg[e.pkg]
        del bp[aid]
        if not bp:
            del dep.exp_by_pkg[e.pkg]
        self._account(dep.crit, self.advisories[aid], e.fix_by, -1)

    def _sync(self, dep: Deployment, pkg: str, day: int):
        got = dep.packages.get(pkg)
        for aid in self.adv_by_pkg.get(pkg, ()):
            a = self.advisories[aid]
            holds = got is not None and inside(got[0], a.ranges)
            cur = dep.exp.get(aid)
            if holds:
                if cur is None:
                    self._open(dep, a, got[1], day)
                else:
                    cur.version = got[1]
            elif cur is not None:
                self._close(dep, aid)

    # ---- records ----
    def dep_record(self, dep: Deployment) -> dict:
        return {"deployment_id": dep.id, "team_id": dep.team, "criticality": dep.crit,
                "windows": list(dep.windows),
                "packages": [{"ecosystem": p[0], "package": p[1], "version": dep.packages[p][1]}
                             for p in sorted(dep.packages)],
                "last_scan_day": dep.last_scan}

    def adv_record(self, a: Advisory) -> dict:
        return {"advisory_id": a.id, "ecosystem": a.pkg[0], "package": a.pkg[1],
                "ranges": a.ranges_json,
                "severity": a.severity, "likelihood": a.likelihood,
                "published_day": a.published, "exploited_day": a.exploited}

    def exp_record(self, e: Exposure) -> dict:
        return {"deployment_id": e.dep, "advisory_id": e.adv, "ecosystem": e.pkg[0],
                "package": e.pkg[1], "version": e.version,
                "via": list(self.deps[e.dep].via.get(e.pkg, ())), "opened_day": e.opened,
                "fix_by": e.fix_by,
                "exploited": self.advisories[e.adv].exploited is not None,
                "overdue": self.day > e.fix_by}

    # ---- operations (after validation, key and stale checks) ----
    def op_release(self, b, _ids):
        eco = v_eco(b)
        pkg, v = (eco, b["package"]), parse_version(eco, b["version"])
        rel = self.releases.setdefault(pkg, {})
        if v in rel:
            raise Refusal(409, "already_released", "the same version is already released")
        given = b.get("requires", [])
        reqs = v_requires(given, eco, pkg[1])
        rel[v] = [b["version"], b["day"], None, reqs]
        self.bump(pkg)
        shown = [{"package": r["package"], "range": {"introduced": r["range"]["introduced"],
                                                     "fixed": r["range"]["fixed"]}}
                 for r in given]
        return 201, {"release": {"ecosystem": eco, "package": pkg[1], "version": b["version"],
                                 "day": b["day"], "requires": shown}}

    def op_yank(self, b, _ids):
        eco = v_eco(b)
        pkg, v = (eco, b["package"]), parse_version(eco, b["version"])
        r = self.releases.get(pkg, {}).get(v)
        if r is None:
            raise Refusal(409, "unknown_release", "that version has not been released")
        if r[2] is not None:
            raise Refusal(409, "already_yanked", "that release is already yanked")
        r[2] = b["day"]
        self.bump(pkg)
        return 200, {"yank": {"ecosystem": eco, "package": pkg[1], "version": r[0],
                              "day": b["day"]}}

    def op_freeze(self, b, _ids, team=None):
        dep = self.deps.get(b["deployment_id"])
        if dep is None or (team is not None and dep.team != team):
            raise Refusal(404, "not_found", "unknown deployment")
        dep.freezes.append((b["from"], b["until"]))
        self.bump()
        return 201, {"freeze": {"deployment_id": dep.id, "from": b["from"],
                                "until": b["until"], "day": b["day"]}}

    def op_advisory(self, b, _ids):
        aid = b["advisory_id"]
        if aid in self.advisories:
            raise Refusal(409, "already_exists", "advisory already exists")
        eco = v_eco(b)
        ranges = v_ranges(b["ranges"], eco)
        rj = [{"introduced": r["introduced"], "fixed": r["fixed"]} for r in b["ranges"]]
        a = Advisory(aid, (eco, b["package"]), ranges, rj, b["severity"], b["likelihood"],
                     b["day"])
        self.advisories[aid] = a
        self.adv_by_pkg.setdefault(a.pkg, []).append(aid)
        for did in sorted(self.dep_by_pkg.get(a.pkg, ())):
            dep = self.deps[did]
            v = dep.packages[a.pkg]
            if inside(v[0], ranges):
                self._open(dep, a, v[1], b["day"])
        self.bump(a.pkg)
        return 201, {"advisory": self.adv_record(a)}

    def op_exploited(self, b, ids):
        a = self.advisories[ids[0]]
        if a.exploited is not None:
            raise Refusal(409, "already_exploited", "advisory already flagged")
        held = []
        for did in self.dep_by_pkg.get(a.pkg, ()):
            dep = self.deps[did]
            e = dep.exp.get(a.id)
            if e is not None:
                held.append((dep, e))
                self._account(dep.crit, a, e.fix_by, -1)
        a.exploited = b["day"]
        for dep, e in held:
            self._account(dep.crit, a, e.fix_by, 1)
        self.bump(a.pkg)
        return 200, {"advisory": self.adv_record(a)}

    def op_scan(self, b, ids):
        dep = self.deps[ids[0]]
        new = {}
        for p in b["packages"]:
            eco = v_eco(p)
            pkg = (eco, p["package"])
            v = parse_version(eco, p["version"])
            if v not in self.releases.get(pkg, ()):
                raise Refusal(409, "unknown_release",
                              f"{eco} {p['package']} {p['version']} has not been released")
            new[pkg] = (v, p["version"])
        old = dep.packages
        changed = [p for p in set(old) | set(new) if old.get(p) != new.get(p)]
        dep.packages = new
        dep.pk_snap = None
        self.compute_via(dep)
        self.dirty.add(dep.id)
        for p in changed:
            if p in new:
                self.dep_by_pkg.setdefault(p, set()).add(dep.id)
            else:
                s = self.dep_by_pkg.get(p)
                if s is not None:
                    s.discard(dep.id)
        for p in sorted(changed):
            self._sync(dep, p, b["day"])
        dep.last_scan = b["day"]
        self.bump()
        return 200, {"deployment": self.dep_record(dep)}

    def op_change(self, b, ids):
        dep = self.deps[ids[0]]
        if "criticality" in b and b["criticality"] != dep.crit:
            advs = self.advisories
            for e in dep.exp.values():
                self._account(dep.crit, advs[e.adv], e.fix_by, -1)
            dep.crit = b["criticality"]
            for e in dep.exp.values():
                self._account(dep.crit, advs[e.adv], e.fix_by, 1)
        if "windows" in b:
            dep.windows = list(b["windows"])
        self.dirty.add(dep.id)
        self.bump()
        return 200, {"deployment": self.dep_record(dep)}

    def op_token(self, b, _ids):
        if "team_id" in b:
            if b["team_id"] not in self.teams:
                raise Refusal(404, "not_found", "unknown team")
            caller = "team:" + b["team_id"]
        else:
            caller = b["role"]
        tok = b["token"]
        if tok in self.ever:
            raise Refusal(409, "token_taken", "token already used")
        for old in [t for t, c in self.tokens.items() if c == caller]:
            del self.tokens[old]
        self.tokens[tok] = caller
        self.ever.add(tok)
        self.bump()
        ans = {"team_id": b["team_id"]} if "team_id" in b else {"role": b["role"]}
        ans["day"] = b["day"]
        return 200, {"token": ans}

    def op_plan(self, b, _ids, stored=None, policy="default"):
        from planner import make_plan  # pylint: disable=import-outside-toplevel
        day, slots = b["day"], b["slots"]
        if day in self.plans:
            raise Refusal(409, "already_planned", "this day already has a plan")
        self.plans[day] = slots       # its answer is kept, as sent, with its key
        self.bump()
        if stored:
            return 201, None            # replay: the stored answer stands
        ups = make_plan(self, day, slots, policy)
        return 201, {"plan": {"day": day, "slots": slots, "upgrades": ups}}

    # ---- reads ----
    def summary(self) -> dict:
        if self._summary and self._summary[0] == self.version:
            return self._summary[1]
        d = self.day
        overdue = risk = 0
        bn = self.bucket_n
        for due, w in self.bucket_w.items():
            if d > due:
                overdue += bn[due]
                risk += 5 * w
            else:
                risk += w
        s = {"day": d, "open_exposures": self.n_open, "overdue": overdue,
             "exploited_open": self.n_xo, "risk": risk}
        self._summary = (self.version, s)
        return s

    def summary_slow(self) -> dict:
        """The summary by a full pass (self-check only)."""
        d = self.day
        n = overdue = xo = risk = 0
        for dep in self.deps.values():
            for e in dep.exp.values():
                a = self.advisories[e.adv]
                n += 1
                xo += a.exploited is not None
                overdue += d > e.fix_by
                risk += self.weight(e, d)
        return {"day": d, "open_exposures": n, "overdue": overdue, "exploited_open": xo,
                "risk": risk}

    def list_exposures(self, dep_ids: list, limit: int, after, eco=None):
        out = []
        start = 0
        if after is not None:
            start = bisect.bisect_left(dep_ids, after[0])
        for k in range(start, len(dep_ids)):
            dep = self.deps[dep_ids[k]]
            ids = dep.exp_ids if eco is None else dep.exp_eco.get(eco, ())
            j = 0
            if after is not None and dep.id == after[0]:
                j = bisect.bisect_right(ids, after[1])
            while j < len(ids):
                if len(out) == limit:
                    return out, True
                out.append(self.exp_record(dep.exp[ids[j]]))
                j += 1
        return out, False
