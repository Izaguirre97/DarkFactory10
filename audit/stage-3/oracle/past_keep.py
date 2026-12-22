"""Reads of the past survive a kill and start, and an export and import (S-3.40, S-3.35).
usage: past_keep.py URL CONTAINER [URL2]   (run after probes_s3.py left its state at URL)"""
import json, sys, subprocess, urllib.request, urllib.error
U, NAME = sys.argv[1], sys.argv[2]
def get(url, p, tok="O"):
    r = urllib.request.Request(url + p, headers={"Authorization": "Bearer " + tok})
    try:
        with urllib.request.urlopen(r, timeout=10) as f: return f.status, f.read()
    except urllib.error.HTTPError as e: return e.code, e.read()
def reads(url):
    out = {}
    for d in range(0, 10):
        for p in (f"/exposures?as_of={d}", f"/summary?as_of={d}", f"/deployments/d1?as_of={d}", f"/deployments/d3?as_of={d}", f"/exposures?as_of={d}&deployment_id=d1"):
            out[p] = get(url, p)
    out["/exposures"] = get(url, "/exposures"); out["/summary"] = get(url, "/summary")
    return out
before = reads(U)
print("reads", len(before), "all 200:", all(v[0] == 200 for v in before.values()))
subprocess.run(["dfserve", "--kill", NAME], check=True, capture_output=True)
st = subprocess.run(["dfserve", "--start", NAME], capture_output=True, text=True)
url = next((w.split()[0] for w in st.stdout.split("url ")[1:]), U)
after = reads(url)
diff = [p for p in before if before[p] != after[p]]
print("after kill and start (", url, "): differ", len(diff), diff[:4])
ok = not diff
if len(sys.argv) > 3:
    U2 = sys.argv[3]
    doc = get(url, "/_test/export")
    r = urllib.request.Request(U2 + "/_test/import", data=doc[1], method="POST", headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(r, timeout=20) as f: print("import", f.status)
    moved = reads(U2)
    diff2 = [p for p in before if before[p] != moved[p]]
    print("after export and import: differ", len(diff2), diff2[:4]); ok &= not diff2
print("RESULT", "pass" if ok else "fail")
