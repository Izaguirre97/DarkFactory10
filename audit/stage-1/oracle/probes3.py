"""Ids with ':' sent percent-encoded in paths (S-1.24), across a kill and an export/import.

usage: probes3.py URL before|after|transfer
"""
import json, sys
spec_src = open("/root/df-ops/oficial10/run/seats/auditor/oracle/probes.py").read().replace("\nmain()\n", "\n")
P = {}
exec(compile(spec_src, "probes", "exec"), P)
call, post, expect, check = (P[k] for k in ("call", "post", "expect", "check"))
PHASE = sys.argv[2]
ST = "/root/df-ops/oficial10/run/seats/auditor/oracle/probes3.state.json"
R = {"teams": [{"team_id": "t:1", "token": "T1"}],
     "deployments": [{"deployment_id": "dep:001", "team_id": "t:1", "criticality": 2, "windows": [0]}],
     "feed_token": "F", "scanner_token": "S", "ops_token": "O"}
if PHASE in ("before", "transfer"):
    expect("enc-reset", "reset with ':' ids", call("POST", "/_test/reset", R), 204)
    post("/releases", "F", {"package": "libz", "version": "1.0.0", "day": 0}, "e-rel")
    sc = post("/deployments/dep%3A001/scans", "S", {"day": 1, "packages": [{"package": "libz", "version": "1.0.0"}]}, "e-scan")
    expect("enc-scan", "scan on dep%3A001", sc, 200)
    post("/advisories", "F", {"advisory_id": "A:1", "package": "libz", "ranges": [{"introduced": None, "fixed": None}], "severity": 50, "likelihood": 1, "day": 1}, "e-adv")
    ex = post("/advisories/A%3A1/exploited", "F", {"day": 2}, "e-ex")
    expect("enc-exploited", "exploited on A%3A1", ex, 200)
    dep = call("GET", "/deployments/dep%3A001", token="O")
    expo = call("GET", "/exposures?deployment_id=dep%3A001&after=dep%3A000/A%3A0", token="O")
    check("enc-exposures", "exposures for dep:001 listed", expo[0] == 200 and len(expo[1]["exposures"]) == 1, expo)
    json.dump({"dep": dep, "sc": sc, "expo": expo}, open(ST, "w"))
    if PHASE == "transfer":
        doc = call("GET", "/_test/export")
        call("POST", "/_test/reset", R)
        imp = call("POST", "/_test/import", doc[1])
        expect("enc-import", "import of a state with encoded-path requests", imp, 204)
        PHASE = "after"
if PHASE == "after":
    st = json.load(open(ST))
    check("enc-dep-after", "deployment the same", list(call("GET", "/deployments/dep%3A001", token="O")) == st["dep"], call("GET", "/deployments/dep%3A001", token="O"))
    again = post("/deployments/dep%3A001/scans", "S", {"day": 1, "packages": [{"package": "libz", "version": "1.0.0"}]}, "e-scan")
    check("enc-key-after", "the scan's key replays", list(again) == st["sc"], again)
    check("enc-expo-after", "exposures the same", list(call("GET", "/exposures?deployment_id=dep%3A001", token="O"))[1]["exposures"] == st["expo"][1]["exposures"], "")
print(f"PROBES {sum(P['RESULTS'])} passed of {len(P['RESULTS'])}")
