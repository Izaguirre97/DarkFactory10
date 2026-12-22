import json,sys,urllib.request,subprocess,time
U=sys.argv[1]
def req(m,p,data=None,h=None):
    r=urllib.request.Request(U+p,data=data,method=m,headers=h or {})
    try:
        with urllib.request.urlopen(r) as f: return f.status,f.read()
    except urllib.error.HTTPError as e: return e.code,e.read()
Y=lambda: req("POST","/yanks",json.dumps({"ecosystem": "heron", "package": "libz", "version": "2.0.0", "day": 1}).encode(),{"Authorization":"Bearer feed","Idempotency-Key":"y1","Content-Type":"application/json"})
P=lambda: req("POST","/plans",json.dumps({"day":3,"slots":1}).encode(),{"Authorization":"Bearer ops","Idempotency-Key":"pp3"})
y0,p0=Y(),P()
s0=req("GET","/summary",h={"Authorization":"Bearer ops"})
st,doc=req("GET","/_test/export"); print("export",st,len(doc))
d=json.loads(doc); print(sorted(d))
bad=dict(d); bad["tag"]="0"*64
print("tampered", req("POST","/_test/import",json.dumps(bad).encode())[0])
bad=dict(d); bad["z"]=d["z"]+d["z"]
print("doubled", req("POST","/_test/import",json.dumps(bad).encode())[0])
print("reset", req("POST","/_test/reset",json.dumps({"teams":[],"deployments":[],"feed_token":"f","scanner_token":"s","ops_token":"o"}).encode())[0])
print("import",req("POST","/_test/import",doc)[0])
print("same yank", Y()==y0, "same plan", P()==p0, "same summary", req("GET","/summary",h={"Authorization":"Bearer ops"})==s0)
st,doc2=req("GET","/_test/export"); print("re-export same tag", json.loads(doc2)["tag"]==d["tag"])
