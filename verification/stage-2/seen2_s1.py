"""Values of the closed sets in a state taken over from a stage-1 document (S-2.32), then grown with stage-2 writes.
usage: python3 seen2_s1.py URL SET   (SET as for seen2.py, the API sets)"""
import json, os, sys
os.environ["DF_URL"] = sys.argv[1]
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "stage-2", "tests"))
import kit  # noqa: E402
SET = sys.argv[2]
fx = json.load(open(os.path.join(HERE, "..", "..", "stage-2", "tests", "stage1_export.json")))
kit.reset()
assert kit.request("POST", "/_test/import", raw=fx["export_raw"].encode()).status == 204
ans = []
P = kit.post
for s in fx["answers"]:                       # the stage-1 answers, repeated
    ans.append(kit.request(s["method"], s["path"], raw=s["body_raw"].encode(), token=s["token"], idem=s["key"]))
for b, path, tok in (({"ecosystem": "heron", "package": "libz", "version": "1.0", "day": 5}, "/releases", kit.FEED),
                     ({"ecosystem": "heron", "package": "libz", "version": "2.0", "day": 5}, "/releases", kit.FEED),
                     ({"day": 5, "packages": [{"package": "libz", "version": "1.0.0"}, {"ecosystem": "heron", "package": "libz", "version": "1.0.0"}]},
                      "/deployments/d1/scans", kit.SCANNER),
                     ({"advisory_id": "H1", "ecosystem": "heron", "package": "libz", "ranges": [{"introduced": None, "fixed": "2.0"}],
                       "severity": 50, "likelihood": 1, "day": 5}, "/advisories", kit.FEED),
                     ({"package": "libz", "version": "1.2.0", "day": 5}, "/yanks", kit.FEED),
                     ({"package": "libz", "version": "1.2.0", "day": 5}, "/yanks", kit.FEED),
                     ({"deployment_id": "d:2", "from": 6, "until": 6, "day": 5}, "/freezes", kit.OPS),
                     ({"day": 5, "slots": 3}, "/plans", kit.OPS),
                     ({"day": 2, "slots": 3}, "/plans", kit.OPS)):
    ans.append(P(path, b, tok))
for path in ("/deployments/d1", "/deployments/d%3A2", "/advisories/A1", "/advisories/H1", "/summary", "/exposures?limit=500",
             "/exposures?ecosystem=heron", "/exposures?ecosystem=plain", "/deployments/zz"):
    ans.append(kit.get(path, "tok-t1-new" if path == "/deployments/zz" else kit.OPS))
seen = set()


def recs(name):
    for a in ans:
        if isinstance(a.json, dict) and name in a.json:
            yield a.json[name]


if SET in ("error_codes", "error_codes_2"):
    seen.update(a.code for a in ans if a.status >= 400)
elif SET in ("exposure_fields", "exposure_fields_2"):
    for a in ans:
        if isinstance(a.json, dict) and "exposures" in a.json:
            for e in a.json["exposures"]:
                seen.update(e)
elif SET == "deployment_fields":
    for d in recs("deployment"):
        seen.update(d)
elif SET == "advisory_fields":
    for d in recs("advisory"):
        seen.update(d)
elif SET == "summary_fields":
    for a in ans:
        if a.json and isinstance(a.json, dict) and "risk" in a.json:
            seen.update(a.json)
elif SET in ("upgrade_fields", "upgrade_fields_2"):
    for p in recs("plan"):
        for u in p["upgrades"]:
            seen.update(u)
elif SET == "package_entry_fields":
    for d in recs("deployment"):
        for e in d["packages"]:
            seen.update(e)
elif SET == "ecosystems":
    for n in ("release", "advisory", "yank"):
        seen.update(r["ecosystem"] for r in recs(n) if "ecosystem" in r)
    for d in recs("deployment"):
        seen.update(e["ecosystem"] for e in d["packages"] if "ecosystem" in e)
for v in sorted(seen):
    print(v)
