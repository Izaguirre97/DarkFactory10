"""Version text and order per ecosystem (stage 2, Versions). parse() gives a key: two
versions of one ecosystem compare as their keys compare, and are the same version when their
keys are equal. Keys of different ecosystems are never compared."""
from __future__ import annotations

import re

ECOSYSTEMS = ("plain", "wren", "heron", "crane")
LONGEST = 64
_N = r"(?:0|[1-9][0-9]{0,8})"
_ID = r"[0-9A-Za-z-]+"
_PLAIN = re.compile(rf"({_N})\.({_N})\.({_N})", re.ASCII)
_WREN = re.compile(rf"({_N})\.({_N})\.({_N})(?:-({_ID}(?:\.{_ID})*))?(?:\+({_ID}(?:\.{_ID})*))?",
                   re.ASCII)
_NUM = re.compile(_N, re.ASCII)
_DIGITS = re.compile(r"[0-9]+", re.ASCII)
_HERON = re.compile(rf"(?:({_N})!)?({_N}(?:\.{_N}){{0,4}})(?:(a|b|rc)({_N})|\.(post|dev)({_N}))?",
                    re.ASCII)
_CRANE = re.compile(rf"(?:({_N}):)?([0-9][0-9A-Za-z.+~]*)(?:-([0-9A-Za-z.+~]+))?", re.ASCII)
_LONG_RUN = re.compile(r"[0-9]{10}", re.ASCII)
_RUNS = re.compile(r"([^0-9]*)([0-9]*)", re.ASCII)
_RANK = {"dev": 0, "a": 1, "b": 2, "rc": 3, None: 4, "post": 5}
# crane, non-digit runs: "~" < end of the run < letters < "." < "+"
_CW = {"~": -1, ".": 300, "+": 301}
_END = ((0,), 0)


def _plain(t):
    m = _PLAIN.fullmatch(t)
    return None if m is None else (int(m[1]), int(m[2]), int(m[3]))


def _wren(t):
    m = _WREN.fullmatch(t)
    if m is None:
        return None
    core = (int(m[1]), int(m[2]), int(m[3]))
    if m[4] is None:
        return core + ((1,),)
    ids = []
    for ident in m[4].split("."):
        if _DIGITS.fullmatch(ident):
            if not _NUM.fullmatch(ident):
                return None             # a numeric identifier must be a number
            ids.append((1, int(ident)))
        else:
            ids.append((0, ident))
    return core + ((0, tuple(ids)),)


def _heron(t):
    m = _HERON.fullmatch(t)
    if m is None:
        return None
    epoch, release, pre, pre_n, other, other_n = m.groups()
    nums = [int(n) for n in release.split(".")]
    while nums and nums[-1] == 0:
        nums.pop()                      # the shorter release is taken as followed by zeros
    kind, n = (pre, pre_n) if pre else (other, other_n)
    return (int(epoch or 0), tuple(nums), _RANK[kind], int(n or 0))


def _part(text):
    runs = []
    for letters, digits in _RUNS.findall(text):
        if letters or digits:
            runs.append((tuple(_CW.get(c, ord(c)) for c in letters) + (0,), int(digits or 0)))
    runs.append(_END)
    return tuple(runs)


def _crane(t):
    m = _CRANE.fullmatch(t)
    if m is None or _LONG_RUN.search(t):
        return None
    epoch, upstream, revision = m.groups()
    return (int(epoch or 0), _part(upstream), _part(revision or "0"))


_PARSERS = {"plain": _plain, "wren": _wren, "heron": _heron, "crane": _crane}


def parse(eco: str, text) -> tuple | None:
    """The order key of `text` as a version of `eco`, or None when it is not one."""
    if not isinstance(text, str) or len(text) > LONGEST or not text.isascii():
        return None
    return _PARSERS[eco](text)
