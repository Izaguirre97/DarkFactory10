"""The auditor's own version orders of stage 2 (written from the specification), and a self test
against the package's world_2.order.

usage: orders2.py selftest
"""
import functools
import re
import sys

N = r"(?:0|[1-9][0-9]{0,8})"
ID = r"[0-9A-Za-z-]+"
WREN = re.compile(rf"({N})\.({N})\.({N})(?:-({ID}(?:\.{ID})*))?(?:\+({ID}(?:\.{ID})*))?")
HERON = re.compile(rf"(?:({N})!)?({N}(?:\.{N}){{0,4}})(?:(a|b|rc)({N})|\.(post|dev)({N}))?")
CRANE = re.compile(r"(?:(" + N + r"):)?([0-9][0-9A-Za-z.+~]*)(?:-([0-9A-Za-z.+~]+))?")
PLAIN = re.compile(rf"({N})\.({N})\.({N})")


def _plain(t):
    m = PLAIN.fullmatch(t)
    if not m:
        raise ValueError(t)
    return tuple(int(x) for x in m.groups())


def _wren(t):
    m = WREN.fullmatch(t)
    if not m:
        raise ValueError(t)
    core = tuple(int(x) for x in m.groups()[:3])
    if m[4] is None:
        return (core, 1, ())
    ids = []
    for i in m[4].split("."):
        if i.isdigit():
            if not re.fullmatch(N, i):
                raise ValueError(t)
            ids.append((1, int(i), ""))
        else:
            ids.append((0, 0, i))
    return (core, 0, tuple(ids))


RANK = {"dev": 0, "a": 1, "b": 2, "rc": 3, None: 4, "post": 5}


def _heron(t):
    m = HERON.fullmatch(t)
    if not m:
        raise ValueError(t)
    ep, rel, pre, pn, oth, on = m.groups()
    nums = [int(x) for x in rel.split(".")]
    nums += [0] * (5 - len(nums))
    kind = pre or oth
    return (int(ep or 0), tuple(nums), RANK[kind], int((pn if pre else on) or 0))


def _cw(c):
    if c == "~":
        return -1
    if c == ".":
        return 1000
    if c == "+":
        return 1001
    return ord(c)          # letters: 65..122


def _cpart(text):
    out, i = [], 0
    while i < len(text):
        j = i
        while j < len(text) and not text[j].isdigit():
            j += 1
        k = j
        while k < len(text) and text[k].isdigit():
            k += 1
        out.append((tuple(_cw(c) for c in text[i:j]) + (0,), int(text[j:k] or 0)))
        i = k
    # the end of a part: an empty non-digit run (weight 0 = end) then 0
    out.append(((0,), 0))
    return tuple(out)


def _crane(t):
    m = CRANE.fullmatch(t)
    if not m or re.search(r"[0-9]{10}", t):
        raise ValueError(t)
    ep, up, rev = m.groups()
    return (int(ep or 0), _cpart(up), _cpart(rev or "0"))


ORD = {"plain": _plain, "wren": _wren, "heron": _heron, "crane": _crane}


@functools.lru_cache(maxsize=None)
def order(eco, text):
    if eco not in ORD or not isinstance(text, str) or not text.isascii() or len(text) > 64:
        raise ValueError(text)
    return ORD[eco](text)


def selftest():
    sys.path[:0] = ["/root/df-ops/oficial10/run/seats/auditor/oracle/stub", "/root/df-ops/oficial10/run/material"]
    import itertools
    import world_2
    versions = {e: set() for e in ORD}
    for seed in range(6):
        q = world_2.make_quarter(seed * 7919 + 13)
        for ev in q["days"]:
            for r in ev["releases"]:
                versions[r.get("ecosystem", "plain")].add(r["version"])
            for a in ev["advisories"]:
                for rg in a["ranges"]:
                    for b in (rg["introduced"], rg["fixed"]):
                        if b:
                            versions[a.get("ecosystem", "plain")].add(b)
        for d in [q["initial"]] + [{x["deployment_id"]: x["packages"] for x in ev["deploys"]} for ev in q["days"]]:
            for pk in d.values():
                for k, v in pk.items():
                    if v:
                        versions[k.split("/")[0]].add(v)
    extra = {"wren": ["1.0.0-alpha", "1.0.0-alpha.1", "1.0.0-alpha.beta", "1.0.0-beta", "1.0.0-beta.2",
                      "1.0.0-beta.11", "1.0.0-rc.1", "1.0.0", "1.0.0+x", "1.0.0-01", "1.0.0-a-b", "1.0.0-1.a",
                      "1.0.0-a.1.1", "01.0.0", "1.0", "1.0.0-", "1.0.0+"],
             "heron": ["1.0", "1.0.0", "1.0.0.0.0", "1.0.0.0.0.0", "1!0.1", "0!1.0", "1.0.dev0", "1.0a1", "1.0b2",
                       "1.0rc1", "1.0.post1", "1.0rc", "1.0.post", "1.0a1.post1", "01.0", "1.0-1"],
             "crane": ["1.0", "1.0-0", "0:1.0", "1.0~rc1", "1.0~", "1.0a", "1.0.", "1.0+", "1.0+dfsg1-1",
                       "1:0.1", "a1.0", "1.0-", "1.0-1-1", "0001.0", "1234567890", "1.0~~", "1.0~a", "1.0a~",
                       "1.0-1~", "1.0-a", "1.0-1.0"],
             "plain": ["1.0.0", "01.0.0", "1.0", "1.10.0", "1.9.0"]}
    for e, xs in extra.items():
        versions[e].update(xs)
    bad = 0
    total = 0
    for e, vs in versions.items():
        vs = sorted(vs)
        ok = {}
        for v in vs:
            a = b = None
            try:
                a = order(e, v)
            except ValueError:
                a = "invalid"
            try:
                b = world_2.order(e, v)
            except ValueError:
                b = "invalid"
            if (a == "invalid") != (b == "invalid"):
                bad += 1
                print("VALIDITY", e, repr(v), a == "invalid", b == "invalid")
            elif a != "invalid":
                ok[v] = (a, b)
        for x, y in itertools.combinations(ok, 2):
            total += 1
            mine = (ok[x][0] > ok[y][0]) - (ok[x][0] < ok[y][0])
            theirs = (ok[x][1] > ok[y][1]) - (ok[x][1] < ok[y][1])
            if mine != theirs:
                bad += 1
                if bad < 20:
                    print("ORDER", e, x, y, mine, theirs)
    print(f"SELFTEST {sum(len(v) for v in versions.values())} versions, {total} pairs, {bad} disagreements")


if __name__ == "__main__":
    selftest()
