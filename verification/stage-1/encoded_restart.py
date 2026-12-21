"""S-1.13 S-1.82 with an id that needs encoding (S-1.24 allows ':' in ids).

usage: python3 encoded_restart.py URL NAME   (NAME: the container, killed and started midway)
Prints each step and its answer; exits 1 at the first answer that differs from before the interruption."""
import json
import os
import subprocess
import sys
import time

os.environ["DF_URL"] = sys.argv[1]
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "stage-1", "tests"))
import kit  # noqa: E402

NAME = sys.argv[2]
DEP = "dep:001"


def show(tag, a):
    print(f"{tag}: {a.status} {a.raw[:300].decode(errors='replace')}")
    return a


kit.reset(kit.world(teams=["t1"], deployments=[(DEP, "t1", 3, [0, 1, 2, 3, 4, 5, 6])]))
show("release", kit.post("/releases", {"package": "libz", "version": "1.0.0", "day": 0}, kit.FEED))
show("scan " + "/deployments/" + kit.q(DEP) + "/scans",
     kit.post("/deployments/" + kit.q(DEP) + "/scans", {"day": 1, "packages": [{"package": "libz", "version": "1.0.0"}]},
              kit.SCANNER, idem="enc-1"))
before = show("record before", kit.get("/deployments/" + kit.q(DEP)))
doc = kit.request("GET", "/_test/export")
print("export:", doc.status)

# 1. export -> reset -> import
kit.reset()
show("import of the genuine export", kit.request("POST", "/_test/import", raw=doc.raw))
after = show("record after import", kit.get("/deployments/" + kit.q(DEP)))
ok1 = (after.status, after.json) == (before.status, before.json)

# 2. kill without warning, start again
kit.reset(kit.world(teams=["t1"], deployments=[(DEP, "t1", 3, [0, 1, 2, 3, 4, 5, 6])]))
kit.post("/releases", {"package": "libz", "version": "1.0.0", "day": 0}, kit.FEED)
kit.post("/deployments/" + kit.q(DEP) + "/scans", {"day": 1, "packages": [{"package": "libz", "version": "1.0.0"}]},
         kit.SCANNER, idem="enc-1")
before = show("record before kill", kit.get("/deployments/" + kit.q(DEP)))
print(subprocess.run(["dfserve", "--kill", NAME], capture_output=True, text=True).stdout.strip())
st = subprocess.run(["dfserve", "--start", NAME], capture_output=True, text=True)
print(st.stdout.strip()[-400:], st.stderr.strip()[-400:])
kit._local.conn = None
up = False
for _ in range(60):
    try:
        if kit.request("GET", "/health").status == 200:
            up = True
            break
    except Exception:  # pylint: disable=broad-except
        time.sleep(1)
print("health after start:", up)
ok2 = False
if up:
    after = show("record after kill", kit.get("/deployments/" + kit.q(DEP)))
    again = show("repeat of the scan after kill", kit.post("/deployments/" + kit.q(DEP) + "/scans",
                 {"day": 1, "packages": [{"package": "libz", "version": "1.0.0"}]}, kit.SCANNER, idem="enc-1"))
    ok2 = (after.status, after.json) == (before.status, before.json) and again.status == 200
print(json.dumps({"import_same": ok1, "kill_same": ok2}))
sys.exit(0 if ok1 and ok2 else 1)
