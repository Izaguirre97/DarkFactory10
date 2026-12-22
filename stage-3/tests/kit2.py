"""Stage-2 additions to the test kit: requests that name an ecosystem, and an oracle of the
version grammars and orders of plain, wren, heron and crane (verification/statements-2.md
S-2.8 to S-2.18), and of rules 3 and 4 with shared slots (S-2.20 to S-2.22, S-2.27, S-2.30)."""
from __future__ import annotations

import functools
import re

from kit import FEED, OPS, SCANNER, ok, post, q

ECOSYSTEMS = ("plain", "wren", "heron", "crane")
N = r"(?:0|[1-9][0-9]{0,8})"


def release2(eco, pkg, ver, day):
    body = {"package": pkg, "version": ver, "day": day}
    if eco is not None:
        body["ecosystem"] = eco
    return ok(post("/releases", body, FEED), 201)


def advisory2(aid, eco, pkg, ranges, severity, day, likelihood=100):
    body = {"advisory_id": aid, "package": pkg,
            "ranges": [{"introduced": i, "fixed": f} for i, f in ranges],
            "severity": severity, "likelihood": likelihood, "day": day}
    if eco is not None:
        body["ecosystem"] = eco
    return ok(post("/advisories", body, FEED), 201)


def entries(items):
    """[(eco, pkg, ver)] -> scan entries; eco None leaves the field out."""
    out = []
    for eco, pkg, ver in items:
        e = {"package": pkg, "version": ver}
        if eco is not None:
            e["ecosystem"] = eco
        out.append(e)
    return out


def scan2(dep, items, day):
    return ok(post(f"/deployments/{q(dep)}/scans", {"day": day, "packages": entries(items)}, SCANNER), 200)


def plan(day, slots):
    return ok(post("/plans", {"day": day, "slots": slots}, OPS), 201)["plan"]


# --- grammars ------------------------------------------------------------------------------

PLAIN = re.compile(rf"({N})\.({N})\.({N})")
_ID = r"[0-9A-Za-z-]+"
WREN = re.compile(rf"({N})\.({N})\.({N})(?:-({_ID}(?:\.{_ID})*))?(?:\+({_ID}(?:\.{_ID})*))?")
HERON = re.compile(rf"(?:({N})!)?({N}(?:\.{N}){{0,4}})(?:(a|b|rc)({N})|\.(post|dev)({N}))?")
CRANE = re.compile(rf"(?:({N}):)?([0-9][0-9A-Za-z.+~]*)(?:-([0-9A-Za-z.+~]+))?")


def valid(eco, text):
    if not isinstance(text, str) or len(text) > 64:
        return False
    if eco == "plain":
        return PLAIN.fullmatch(text) is not None
    if eco == "wren":
        m = WREN.fullmatch(text)
        if not m:
            return False
        if m.group(4):
            for ident in m.group(4).split("."):
                if ident.isdigit() and not re.fullmatch(N, ident):
                    return False
        return True
    if eco == "heron":
        return HERON.fullmatch(text) is not None
    if eco == "crane":
        m = CRANE.fullmatch(text)
        if not m:
            return False
        return all(len(run) <= 9 for part in (m.group(2), m.group(3) or "") for run in re.findall(r"[0-9]+", part))
    raise ValueError(eco)


def _cmp(a, b):
    return (a > b) - (a < b)


def _wren_key(text):
    m = WREN.fullmatch(text)
    core = tuple(int(x) for x in m.group(1, 2, 3))
    if not m.group(4):
        return core + ((1, ()),)
    ids = tuple((1, int(i), "") if i.isdigit() else (0, 0, i) for i in m.group(4).split("."))
    return core + ((0, ids),)


_HERON_RANK = {"dev": 0, "a": 1, "b": 2, "rc": 3, None: 4, "post": 5}


def _heron_key(text):
    m = HERON.fullmatch(text)
    epoch = int(m.group(1) or 0)
    rel = [int(x) for x in m.group(2).split(".")]
    rel += [0] * (5 - len(rel))
    kind = m.group(3) or m.group(5)
    num = int(m.group(4) or m.group(6) or 0)
    return (epoch, tuple(rel), _HERON_RANK[kind], num)


def _char_weight(c):
    if c == "~":
        return -1
    if c.isalpha():
        return 1 + ord(c)
    if c == ".":
        return 1000
    if c == "+":
        return 1001
    raise ValueError(c)


def _runs(part):
    out, i = [], 0
    while i < len(part):
        j = i
        while j < len(part) and not part[j].isdigit():
            j += 1
        k = j
        while k < len(part) and part[k].isdigit():
            k += 1
        out.append((part[i:j], int(part[j:k]) if k > j else 0))
        i = k
    return out


def _cmp_nondigit(a, b):
    for i in range(max(len(a), len(b))):
        wa = _char_weight(a[i]) if i < len(a) else 0
        wb = _char_weight(b[i]) if i < len(b) else 0
        if wa != wb:
            return _cmp(wa, wb)
    return 0


def _cmp_part(a, b):
    ra, rb = _runs(a), _runs(b)
    for i in range(max(len(ra), len(rb))):
        na, da = ra[i] if i < len(ra) else ("", 0)
        nb, db = rb[i] if i < len(rb) else ("", 0)
        c = _cmp_nondigit(na, nb) or _cmp(da, db)
        if c:
            return c
    return 0


def _crane_parts(text):
    m = CRANE.fullmatch(text)
    return int(m.group(1) or 0), m.group(2), m.group(3) or "0"


def compare(eco, a, b):
    """-1 when a is older than b, 0 when they are the same version, 1 when newer."""
    if eco == "plain":
        return _cmp(tuple(int(x) for x in PLAIN.fullmatch(a).groups()), tuple(int(x) for x in PLAIN.fullmatch(b).groups()))
    if eco == "wren":
        return _cmp(_wren_key(a), _wren_key(b))
    if eco == "heron":
        return _cmp(_heron_key(a), _heron_key(b))
    if eco == "crane":
        ea, ua, va = _crane_parts(a)
        eb, ub, vb = _crane_parts(b)
        return _cmp(ea, eb) or _cmp_part(ua, ub) or _cmp_part(va, vb)
    raise ValueError(eco)


def key_of(eco):
    return functools.cmp_to_key(lambda a, b: compare(eco, a, b))


def inside2(eco, ver, ranges):
    for r in ranges:
        i, f = (r["introduced"], r["fixed"]) if isinstance(r, dict) else r
        if (i is None or compare(eco, ver, i) >= 0) and (f is None or compare(eco, ver, f) < 0):
            return True
    return False


def slots_taken(upgrades):
    shared, own = set(), 0
    for u in upgrades:
        eco = u.get("ecosystem")
        if eco == "plain":
            own += 1
        else:
            shared.add((eco, u["package"], _norm(eco, u["version"])))
    return own + len(shared)


def _norm(eco, ver):
    try:
        if eco == "wren":
            return _wren_key(ver)
        if eco == "heron":
            return _heron_key(ver)
        if eco == "crane":
            e, u, r = _crane_parts(ver)
            return (e, tuple(_runs(u)), tuple(_runs(r)))
    except AttributeError:
        pass
    return ver


def check_plan2(plan, day, slots, running, windows, releases, open_exp, advisories, yanked=(), frozen=()):
    """Rules 3 and 4 with ecosystems, shared slots, yanks and freezes.

    running: dep -> {(eco, pkg): ver}; windows: dep -> windows; releases: (eco, pkg) -> [ver as released];
    open_exp: [(dep, aid)]; advisories: aid -> (eco, pkg, ranges); yanked: {(eco, pkg, ver)};
    frozen: deployments frozen on `day`. Returns the violations."""
    bad = []
    ups = plan["upgrades"]
    for u in ups:
        if set(u) != {"deployment_id", "ecosystem", "package", "version"}:
            bad.append(f"upgrade fields {sorted(u)}")
    taken = slots_taken(ups)
    if taken > slots:
        bad.append(f"{taken} slots taken of {slots}")
    seen = set()
    for u in ups:
        d, eco, p, ver = u["deployment_id"], u.get("ecosystem"), u["package"], u["version"]
        if (d, eco, p) in seen:
            bad.append(f"two upgrades for {d}/{eco} {p}")
        seen.add((d, eco, p))
        if d in frozen:
            bad.append(f"{d} is frozen on day {day}")
        if d not in windows or day % 7 not in windows[d]:
            bad.append(f"{d} has no window on day {day}")
        cur = running.get(d, {}).get((eco, p))
        if cur is None:
            bad.append(f"{d} does not run {eco} {p}")
            continue
        if ver not in releases.get((eco, p), ()):
            bad.append(f"{eco} {p} {ver} is not a release as released")
        elif (eco, p, ver) in yanked:
            bad.append(f"{eco} {p} {ver} is yanked")
        elif compare(eco, ver, cur) <= 0:
            bad.append(f"{d}/{eco} {p} {ver} is not newer than {cur}")
    if taken < slots:
        for d, aid in open_exp:
            eco, p, ranges = advisories[aid]
            if (d, eco, p) in seen or d in frozen or day % 7 not in windows.get(d, ()):
                continue
            cur = running[d][(eco, p)]
            fixes = [r for r in releases.get((eco, p), ()) if (eco, p, r) not in yanked
                     and compare(eco, r, cur) > 0 and not inside2(eco, r, ranges)]
            if fixes:
                bad.append(f"short plan ({taken}/{slots} slots) leaves {d}/{aid} open though {eco} {p} {fixes[0]} closes it")
                break
    return bad
