"""Own artefacts across the upgrade (S-2.32 S-1.83): the stage-1 document of stage-2/tests/stage1_export.json,
changed one field at a time, is refused by the stage-2 service with its state unchanged; the genuine one is accepted.
usage: python3 mutate_stage1_doc.py URL [MAX]"""
import json, os, sys
os.environ["DF_URL"] = sys.argv[1]
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "stage-2", "tests"))
import kit  # noqa: E402
fx = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "stage-2", "tests", "stage1_export.json")))
doc = json.loads(fx["export_raw"])
MAX = int(sys.argv[2]) if len(sys.argv) > 2 else 200


def paths(v, p=()):
    yield p
    if isinstance(v, dict):
        for k in v:
            yield from paths(v[k], p + (k,))
    elif isinstance(v, list):
        for i, x in enumerate(v):
            yield from paths(x, p + (i,))


def get(v, p):
    for k in p:
        v = v[k]
    return v


def variants(x):
    if isinstance(x, bool):
        return [not x]
    if isinstance(x, int):
        return [x + 1, x - 1, str(x)]
    if isinstance(x, str):
        return [x + "x", "", 0] if x else ["x"]
    if x is None:
        return [0]
    if isinstance(x, list):
        return [x[:-1]] if x else [[0]]
    if isinstance(x, dict):
        return [{k: v for k, v in list(x.items())[:-1]}] if x else []
    return []


def setp(root, p, val):
    r = json.loads(json.dumps(root))
    t = r
    for k in p[:-1]:
        t = t[k]
    t[p[-1]] = val
    return r


kit.reset()
assert kit.request("POST", "/_test/import", raw=fx["export_raw"].encode()).status == 204
state = lambda: (kit.get("/summary").raw, kit.get("/exposures?limit=500").raw, kit.get("/deployments/d1").raw)
before = state()
sent = accepted = changed = 0
for p in list(paths(doc))[1:]:
    for val in variants(get(doc, p)):
        if sent >= MAX:
            break
        m = setp(doc, p, val)
        a = kit.request("POST", "/_test/import", raw=json.dumps(m, separators=(",", ":")).encode())
        sent += 1
        if a.status < 400:
            accepted += 1
            print("ACCEPTED", p, repr(val)[:60], a.status)
            kit.request("POST", "/_test/import", raw=fx["export_raw"].encode())
        elif state() != before:
            changed += 1
            print("CHANGED", p, repr(val)[:60])
print(f"RESULT sent {sent} accepted {accepted} refused-but-changed {changed}")
