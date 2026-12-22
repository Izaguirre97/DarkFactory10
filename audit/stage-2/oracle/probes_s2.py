"""Stage-2 black-box probes (ecosystems, versions, slots, yanks, freezes, dashboard basics).

usage: probes_s2.py URL
"""
import json
import sys

src = open("/root/df-ops/oficial10/run/seats/auditor/oracle/probes.py").read().replace("\nmain()\n", "\n")
P = {}
exec(compile(src, "probes", "exec"), P)
call, post, expect, check, reset, RESULTS = (P[k] for k in ("call", "post", "expect", "check", "reset", "RESULTS"))

R = {"teams": [{"team_id": "t1", "token": "T1"}, {"team_id": "t2", "token": "T2"}],
     "deployments": [{"deployment_id": "d1", "team_id": "t1", "criticality": 3, "windows": [0, 1, 2, 3, 4, 5, 6]},
                     {"deployment_id": "d2", "team_id": "t1", "criticality": 3, "windows": [0, 1, 2, 3, 4, 5, 6]},
                     {"deployment_id": "d3", "team_id": "t2", "criticality": 3, "windows": [0, 1, 2, 3, 4, 5, 6]},
                     {"deployment_id": "d4", "team_id": "t2", "criticality": 3, "windows": [0, 1, 2, 3, 4, 5, 6]}],
     "feed_token": "F", "scanner_token": "S", "ops_token": "O"}


def rel(eco, pkg, v, day=0):
    b = {"package": pkg, "version": v, "day": day}
    if eco:
        b["ecosystem"] = eco
    return post("/releases", "F", b)


def main():
    expect("reset", "reset", call("POST", "/_test/reset", R), 204)
    expect("eco-bad", "ecosystem 'npm' is 422", rel("npm", "libz", "1.0.0"), 422, "validation_failed")
    # reading S-2.45: ecosystem null is open and unchecked
    r = rel(None, "libz", "1.0.0")
    check("eco-default", "release without ecosystem is plain", r[0] == 201 and r[1]["release"].get("ecosystem") == "plain", r)
    # versions per ecosystem: valid and invalid
    valid = {"wren": ["1.4.0", "1.4.0-rc.2", "1.4.0+exp.7", "1.4.0-rc.2+exp.7", "1.4.0-alpha-1"],
             "heron": ["2.0", "1.4.2", "1!0.3", "2.0rc1", "2.0.post3", "3.1.dev0", "1.2.3.4.5"],
             "crane": ["1.2", "1.2-3", "2:0.9~rc1-1", "1.10+dfsg.1", "007.1-0~a"]}
    invalid = {"wren": ["1.4", "01.4.0", "1.4.0-01", "1.4.0-", "1.4.0+", "1.4.0-rc..1", "1.4.0-rc_1"],
               "heron": ["2.0-1", "1.2.3.4.5.6", "2.0rc", "2.0.post", "01.0", "2.0rc1.post1", "v2.0", "2.0a1b1"],
               "crane": ["a1.0", "1.0-", "1:", "1234567890.0", "1.0_1", "-1.0", ""],
               "plain": ["1.0", "1.0.0-rc.1"]}
    n = 0
    for eco, vs in valid.items():
        for v in vs:
            n += 1
            expect(f"v-ok-{eco}-{v}", f"{eco} {v} is a version", rel(eco, f"lv{n}", v), 201)
    for eco, v in [("heron", "2.0"), ("wren", "1.4.0"), ("wren", "1.4.0-rc.2"), ("crane", "1.2")]:
        rel(eco, "libv", v)
    for eco, vs in invalid.items():
        for v in vs:
            expect(f"v-bad-{eco}-{v}", f"{eco} {v!r} is 422", rel(eco, "libv", v), 422, "validation_failed")
    expect("v-long", "a 65-char crane version is 422", rel("crane", "libv", "1." + "a" * 63), 422, "validation_failed")
    expect("v-64", "a 64-char crane version is accepted", rel("crane", "libv", "1." + "a" * 62), 201)
    # the same version written another way
    expect("same-heron", "heron 2.0 after 2.0.0 released: 409", rel("heron", "libv", "2.0.0"), 409, "already_released")
    expect("same-wren", "wren 1.4.0+other after 1.4.0: 409", rel("wren", "libv", "1.4.0+zz"), 409, "already_released")
    expect("same-crane", "crane 0:1.2-0 after 1.2: 409", rel("crane", "libv", "0:1.2-0"), 409, "already_released")
    expect("two-ecos", "plain libv 1.4.0 is another package", rel("plain", "libv", "1.4.0"), 201)

    # orders, through exposures: heron libh releases and an advisory on [1.0rc1, 1.0.post1)
    for v in ["1.0.dev0", "1.0a1", "1.0rc1", "1.0", "1.0.post1", "1!0.1"]:
        rel("heron", "libh", v)
    post("/advisories", "F", {"advisory_id": "H1", "ecosystem": "heron", "package": "libh",
                              "ranges": [{"introduced": "1.0rc1", "fixed": "1.0.post1"}], "severity": 50, "likelihood": 1, "day": 1})
    for d, v in [("d1", "1.0a1"), ("d2", "1.0.0")]:
        post(f"/deployments/{d}/scans", "S", {"day": 1, "packages": [{"ecosystem": "heron", "package": "libh", "version": v}]})
    ex = call("GET", "/exposures?ecosystem=heron", token="O")[1]["exposures"]
    check("order-heron", "1.0a1 is outside [1.0rc1, 1.0.post1); 1.0.0 is inside, shown as scanned",
          [(e["deployment_id"], e["version"], e["ecosystem"], e["package"]) for e in ex] == [("d2", "1.0.0", "heron", "libh")], ex)
    expect("eco-filter-bad", "ecosystem=npm is 422", call("GET", "/exposures?ecosystem=npm", token="O"), 422, "validation_failed")
    # deployment package order: ecosystem then name
    rel("wren", "liba", "1.4.0", 1)
    rel("crane", "libz", "1.2", 1)
    post("/deployments/d3/scans", "S", {"day": 1, "packages": [{"ecosystem": "wren", "package": "liba", "version": "1.4.0"},
                                                               {"ecosystem": "crane", "package": "libz", "version": "1.2"},
                                                               {"package": "libz", "version": "1.0.0"}]})
    dep = call("GET", "/deployments/d3", token="O")[1]["deployment"]
    check("dep-order", "packages ordered crane, plain, wren",
          [(p.get("ecosystem"), p["package"]) for p in dep["packages"]] == [("crane", "libz"), ("plain", "libz"), ("wren", "liba")], dep)
    expect("scan-same-name", "plain and wren libz in one scan is fine",
           post("/deployments/d4/scans", "S", {"day": 1, "packages": [{"ecosystem": "wren", "package": "libv", "version": "1.4.0"},
                                                                    {"package": "libv", "version": "1.4.0"}]}), 200)
    expect("scan-dup-eco", "wren libv twice is 422",
           post("/deployments/d4/scans", "S", {"day": 1, "packages": [{"ecosystem": "wren", "package": "libv", "version": "1.4.0"},
                                                                    {"ecosystem": "wren", "package": "libv", "version": "1.4.0-rc.2"}]}), 422)
    r = post("/deployments/d4/scans", "S", {"day": 1, "packages": [{"ecosystem": "heron", "package": "libh", "version": "0!1.0.0.0"}]})
    check("scan-respelled", "a scan of 0!1.0.0.0 (released as 1.0) is accepted and kept as written",
          r[0] == 200 and r[1]["deployment"]["packages"][0]["version"] == "0!1.0.0.0", r)

    # yanks
    y = post("/yanks", "F", {"ecosystem": "heron", "package": "libh", "version": "1.0.post1.0" if False else "1.0.post1", "day": 2})
    check("yank", "yank 200, names the release", y[0] == 200 and y[1]["yank"] == {"ecosystem": "heron", "package": "libh", "version": "1.0.post1", "day": 2}, y)
    expect("yank-dup", "yank again 409", post("/yanks", "F", {"ecosystem": "heron", "package": "libh", "version": "1.0.post1", "day": 2}), 409, "already_yanked")
    expect("yank-unknown", "unknown release 409", post("/yanks", "F", {"ecosystem": "heron", "package": "libh", "version": "9.9", "day": 2}), 409, "unknown_release")
    expect("yank-badver", "(reading S-2.46) a yank of a heron non-version is 422", post("/yanks", "F", {"ecosystem": "heron", "package": "libh", "version": "1.0-x", "day": 2}), 422, "validation_failed")
    expect("yank-long", "(reading S-2.46) a yank of a 65-char version is 422", post("/yanks", "F", {"ecosystem": "crane", "package": "libv", "version": "1." + "a" * 63, "day": 2}), 422, "validation_failed")
    expect("yank-scanner", "scanner cannot yank 403", post("/yanks", "S", {"package": "libz", "version": "1.0.0", "day": 2}), 403, "forbidden")
    y2 = post("/yanks", "F", {"ecosystem": "wren", "package": "libv", "version": "1.4.0+qq", "day": 2})
    check("yank-respelled", "a yank of 1.4.0+qq names 1.4.0 as released", y2[0] == 200 and y2[1]["yank"]["version"] == "1.4.0", y2)

    # freezes
    expect("frz-team-own", "team freezes its own", post("/freezes", "T1", {"deployment_id": "d1", "from": 3, "until": 3, "day": 2}), 201)
    expect("frz-team-other", "team freezes another team's: 404", post("/freezes", "T1", {"deployment_id": "d3", "from": 3, "until": 3, "day": 2}), 404, "not_found")
    expect("frz-from", "from < day is 422", post("/freezes", "O", {"deployment_id": "d1", "from": 1, "until": 3, "day": 2}), 422, "validation_failed")
    expect("frz-until", "until < from is 422", post("/freezes", "O", {"deployment_id": "d1", "from": 4, "until": 3, "day": 2}), 422, "validation_failed")
    expect("frz-feed", "feed cannot freeze 403", post("/freezes", "F", {"deployment_id": "d1", "from": 3, "until": 3, "day": 2}), 403, "forbidden")

    # plans on day 3: d1 frozen; d2 runs heron libh 1.0.0 inside H1; closers: 1!0.1 (1.0.post1 yanked)
    post("/deployments/d1/scans", "S", {"day": 3, "packages": [{"ecosystem": "heron", "package": "libh", "version": "1.0"}]})
    p = post("/plans", "O", {"day": 3, "slots": 5})
    ups = p[1]["plan"]["upgrades"] if p[0] == 201 else p
    check("plan-frozen", "no upgrade of frozen d1", all(u["deployment_id"] != "d1" for u in ups), ups)
    check("plan-yanked", "no upgrade to yanked 1.0.post1", all(u["version"] != "1.0.post1" for u in ups), ups)
    check("plan-d2", "d2 heron libh is upgraded (only 1!0.1 closes)", any(u["deployment_id"] == "d2" and u["version"] == "1!0.1" and u.get("ecosystem") == "heron" for u in ups), ups)

    # slot sharing: 4 deployments on wren libs 1.0.0, advisory fixed at 1.1.0, slots 1 on day 4
    for v in ["1.0.0", "1.1.0"]:
        rel("wren", "libs", v, 4)
    for d in ["d1", "d2", "d3", "d4"]:
        post(f"/deployments/{d}/scans", "S", {"day": 4, "packages": [{"ecosystem": "wren", "package": "libs", "version": "1.0.0"}]})
    post("/advisories", "F", {"advisory_id": "W1", "ecosystem": "wren", "package": "libs",
                              "ranges": [{"introduced": None, "fixed": "1.1.0"}], "severity": 90, "likelihood": 1, "day": 4})
    p = post("/plans", "O", {"day": 4, "slots": 1})
    ups = p[1]["plan"]["upgrades"] if p[0] == 201 else []
    check("plan-share", "one slot upgrades all four deployments of wren libs to 1.1.0 (rule 4 counts slots)",
          sorted(u["deployment_id"] for u in ups if u.get("package") == "libs") == ["d1", "d2", "d3", "d4"] and len({u["version"] for u in ups}) == 1, ups)
    print(f"PROBES {sum(RESULTS)} passed of {len(RESULTS)}")


main()
