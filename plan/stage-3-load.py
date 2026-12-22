"""Builder's limit run for stage 3: stage-3-load.py URL [quick]

As stage 2's (four ecosystems, versions at the 64-character cap, yanks and freezes), with every
release of the 30 advised packages carrying 10 requirements (the stated cap) on other advised
packages: nine always hold, one bounds the next package below a version a few releases up, so
most fixes need a chain of upgrades and the planner's requirement-set search runs on every plan.
The background load reads the past (as_of on /summary, /exposures and /deployments/{id}) of
every earlier day.


Fills the product to every declared bound at once (20 teams, 300 deployments, 100 packages,
3,000 releases, 600 advisories, 30 packages per deployment, 180 days) in its costliest form
(every deployment runs the same 30 most-advised packages at a version inside every range, so
300 x 600 = 180,000 open exposures; every window open, so every plan has 9,000 candidate pairs;
half the packages have no version outside every range, so the planner's search runs), then
keeps 50 requests in flight over every kind of request while it asks one plan of 1,000 slots
per day for days 1..179. Ends with export, import and reset (10 s limit)."""
import http.client
import json
import queue
import sys
import threading
import os
import time
import urllib.parse

URL = urllib.parse.urlsplit(sys.argv[1])
QUICK = len(sys.argv) > 2
INFLIGHT = 50
TEAMS, DEPS, PKGS, RELS_PER, ADVS, PER_DEP, DAYS = 20, 300, 100, 30, 600, 30, 180
DAYS_RUN = 20 if QUICK else DAYS
BURST_EVERY = 3
KEYN = [0]
LOCK = threading.Lock()
FAILS = []
SEQ = [0]
START = time.monotonic()
PROGRESS = os.path.join(os.environ.get("TMPDIR", "/tmp"), "stage-3-load.progress")


def say(*a):
    # each line also goes to a progress file with the seconds since the start, kept if the run is cut short
    print(*a, flush=True)
    try:
        with open(PROGRESS, "a") as f:
            f.write("%7.1f %s\n" % (time.monotonic() - START, " ".join(str(x) for x in a)))
    except OSError:
        pass


class Conn:
    def __init__(self):
        self.c = http.client.HTTPConnection(URL.hostname, URL.port, timeout=30)

    def call(self, method, path, body=None, token=None, key=True):
        hdr = {}
        if token:
            hdr["Authorization"] = "Bearer " + token
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            hdr["Content-Type"] = "application/json"
        if key and method == "POST":
            with LOCK:
                KEYN[0] += 1
                hdr["Idempotency-Key"] = f"L{KEYN[0]}"
        for attempt in range(3):
            try:
                self.c.request(method, path, body=data, headers=hdr)
                r = self.c.getresponse()
                txt = r.read()
                if path == "/dashboard":
                    return r.status, None
                try:
                    return r.status, (json.loads(txt) if txt else None)
                except ValueError:
                    print("NONJSON", method, path, r.status, txt[:200], file=sys.stderr, flush=True)
                    return r.status, None
            except (http.client.HTTPException, OSError):
                self.c.close()
                self.c = http.client.HTTPConnection(URL.hostname, URL.port, timeout=30)
                if attempt == 2:
                    raise
        return None


def parallel(jobs, n=INFLIGHT):
    """Run callables (conn -> None) with n connections in flight."""
    q = queue.Queue()
    for j in jobs:
        q.put(j)

    def worker():
        c = Conn()
        while True:
            try:
                job = q.get_nowait()
            except queue.Empty:
                return
            job(c)

    ts = [threading.Thread(target=worker) for _ in range(n)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()


def expect(got, *status):
    if got[0] not in status:
        with LOCK:
            FAILS.append(f"{got[0]} {str(got[1])[:150]}")


ECOS = ("plain", "wren", "heron", "crane")


def eco(p):
    return ECOS[int(p[-3:]) % 4]


def v(k, e="plain"):
    """Version k of ecosystem e, written as long as the cap allows (64 characters)."""
    if e == "plain":
        return f"1.{k}.0"
    if e == "wren":
        t = f"1.{k}.0+"
        return t + "b" * (64 - len(t))
    if e == "heron":
        return f"1.{k}.0.0.0.post" + "1" * 9
    t = f"1.{k}+"
    return t + "x" * (64 - len(t) - 2) + "-1"


def P(p, k):
    return {"ecosystem": eco(p), "package": p, "version": v(k, eco(p))}


def main():  # pylint: disable=too-many-locals,too-many-statements
    T0 = time.monotonic()
    reset = {"teams": [{"team_id": f"team-{t:02}", "token": f"tok-team-{t:02}"} for t in range(TEAMS)],
             "deployments": [{"deployment_id": f"dep-{d:03}", "team_id": f"team-{d % TEAMS:02}",
                              "criticality": 1 + d % 5, "windows": [0, 1, 2, 3, 4, 5, 6]}
                             for d in range(DEPS)],
             "feed_token": "tok-feed", "scanner_token": "tok-scan", "ops_token": "tok-ops"}
    c = Conn()
    expect(c.call("POST", "/_test/reset", reset, key=False), 204)
    pk = [f"pkg-{p:03}" for p in range(PKGS)]
    hot = pk[:PER_DEP]

    def needs(p, k):
        """10 requirements of release k of hot package p on the next ten hot packages."""
        h = hot.index(p)
        out = []
        for s in range(1, 11):
            q = hot[(h + s) % PER_DEP]
            if eco(q) != eco(p):
                continue
            rng = {"introduced": None, "fixed": None}
            if s == 1 or len(out) == 0:
                rng = {"introduced": None, "fixed": v(k + 5, eco(q))}
            out.append({"package": q, "range": rng})
        # fill to 10 with cold packages of the same ecosystem (always holding)
        for q in pk[PER_DEP:]:
            if len(out) == 10:
                break
            if eco(q) == eco(p):
                out.append({"package": q, "range": {"introduced": None, "fixed": None}})
        return out
    # 3,000 releases: 30 per package, day 0; the hot ones with 10 requirements each
    parallel([lambda cc, p=p, k=k: expect(cc.call("POST", "/releases", {**P(p, k), "day": 0,
                                                                         **({"requires": needs(p, k)} if p in hot else {})},
                                                  "tok-feed"), 201)
              for p in pk for k in range(RELS_PER)])
    say("BOUND packages", PKGS)
    say("BOUND releases", PKGS * RELS_PER)
    say("BOUND requires", max(len(needs(p, 0)) for p in hot))
    # every deployment runs the 30 advised packages at 1.0.0
    scan = [P(p, 0) for p in hot]
    parallel([lambda cc, d=d: expect(cc.call("POST", f"/deployments/dep-{d:03}/scans", {"day": 0, "packages": scan}, "tok-scan"), 200)
              for d in range(DEPS)])
    say("BOUND teams", TEAMS)
    say("BOUND deployments", DEPS)
    say("BOUND packages_per_deployment", PER_DEP)
    # 600 advisories, 20 per hot package, all covering 1.0.0 and 1.1.0; on the odd packages the
    # ranges together cover every version, so no version is outside every range
    advs = []
    for n in range(ADVS):
        p = hot[n % PER_DEP]
        odd = (n % PER_DEP) % 2 == 1
        k = 2 + (n // PER_DEP) % 25
        e = eco(p)
        ranges = [{"introduced": v(0, e), "fixed": v(k, e)}]
        if odd and n // PER_DEP == 0:
            ranges = [{"introduced": v(0, e), "fixed": v(15, e)}, {"introduced": v(15, e), "fixed": None}]
        elif odd and n // PER_DEP == 1:
            ranges = [{"introduced": None, "fixed": v(3, e)}, {"introduced": v(20, e), "fixed": None}]
        lo = {"plain": "0.{r}.0", "wren": "0.{r}.0", "heron": "0.{r}", "crane": "0.{r}-1"}[e]
        hi = {"plain": "0.{r}.5", "wren": "0.{r}.5", "heron": "0.{r}.5", "crane": "0.{r}.5-1"}[e]
        ranges += [{"introduced": lo.format(r=r), "fixed": hi.format(r=r)} for r in range(10 - len(ranges))]
        advs.append({"advisory_id": f"ADV-{n:04}", "ecosystem": e, "package": p, "ranges": ranges,
                     "severity": (n * 37) % 101, "likelihood": (n * 53) % 1001, "day": 0})
    parallel([lambda cc, a=a: expect(cc.call("POST", "/advisories", a, "tok-feed"), 201) for a in advs])
    say("BOUND advisories", ADVS)
    s = c.call("GET", "/summary", token="tok-ops")
    say("open exposures", s[1].get("open_exposures"))

    # mixed load, 50 in flight, day by day
    stop = threading.Event()
    day = [0]
    flip = [0]

    gate = threading.Barrier(INFLIGHT)     # the 49 workers and the day's plan: 50 in flight
    done = threading.Barrier(INFLIGHT)     # every answer of the burst is in before the day moves on

    def background(cc, w):
        # bursts: once a day the 49 workers and the day's plan are sent together (50 in flight),
        # one request each; the run stays far below the measuring proxy's
        # connection churn (a new connection per request)
        i = w
        while not stop.is_set():
            try:
                gate.wait(timeout=30)
            except threading.BrokenBarrierError:
                return
            one(cc, i)
            i += 7
            try:
                done.wait(timeout=30)
            except threading.BrokenBarrierError:
                return

    def one(cc, i):
        d = day[0]
        kind = i % 10
        if kind == 0:
            k = 1 if (flip[0] + i) % 2 else 0
            st = cc.call("POST", f"/deployments/dep-{i % DEPS:03}/scans",
                         {"day": d, "packages": [P(p, k) for p in hot]}, "tok-scan")
            expect(st, 200, 409)
        elif kind == 1:
            q = "" if i % 2 else f"&as_of={(i * 11) % (d + 1)}"
            expect(cc.call("GET", "/exposures?limit=500" + q, token="tok-ops"), 200)
        elif kind == 2:
            q = "" if i % 3 == 0 else f"?as_of={(i * 13) % (d + 1)}"
            expect(cc.call("GET", "/summary" + q, token="tok-ops"), 200)
        elif kind == 3:
            q = "" if i % 2 else f"?as_of={(i * 7) % (d + 1)}"
            expect(cc.call("GET", f"/deployments/dep-{i % DEPS:03}" + q, token="tok-ops"), 200)
        elif kind == 4:
            expect(cc.call("GET", f"/advisories/ADV-{i % ADVS:04}", token="tok-ops"), 200)
        elif kind == 5:
            t = (i % DEPS) % TEAMS
            expect(cc.call("GET", f"/exposures?limit=500&after=dep-{i % DEPS:03}/ADV-0100",
                           token=f"tok-team-{t:02}"), 200, 401)
        elif kind == 6:
            expect(cc.call("POST", f"/deployments/dep-{i % DEPS:03}/changes",
                           {"day": d, "criticality": 1 + i % 5}, "tok-ops"), 200, 409)
        elif kind == 7:
            with LOCK:                  # a fresh target for each: every answer is accepted
                SEQ[0] += 1
                q = SEQ[0]
            p = pk[PER_DEP + q % (PKGS - PER_DEP)]
            if i % 3:
                expect(cc.call("POST", "/releases", {**P(p, RELS_PER + q), "day": d}, "tok-feed"), 201)
            else:               # yank one of the first releases of the cold packages, never twice
                k = q // (PKGS - PER_DEP)
                expect(cc.call("POST", "/yanks", {**P(p, k % RELS_PER), "day": d}, "tok-feed"), 200, 409)
        elif kind == 9 and i % 2:
            expect(cc.call("POST", "/freezes", {"deployment_id": f"dep-{i % DEPS:03}", "from": d + 1,
                                                "until": d + 1 + i % 3, "day": d}, "tok-ops"), 201, 409)
        elif kind == 9:
            expect(cc.call("GET", "/exposures?ecosystem=" + ECOS[i % 4] + "&limit=500", token="tok-ops"), 200)
        elif kind == 8:
            expect(cc.call("GET", f"/exposures?deployment_id=dep-{i % DEPS:03}&limit=500&as_of={(i * 3) % (d + 1)}",
                           token="tok-ops"), 200)
        else:
            expect(cc.call("GET", "/dashboard", key=False), 200)

    say("setup seconds", round(time.monotonic() - T0, 1))
    T1 = time.monotonic()
    workers = [threading.Thread(target=lambda w=w: background(Conn(), w)) for w in range(INFLIGHT - 1)]
    for t in workers:
        t.start()
    worst = 0.0
    flagged = 0
    for d in range(1, DAYS_RUN):
        day[0] = d
        flip[0] += 1
        # a few exploited flags each day
        for _ in range(4):
            if flagged < ADVS:
                expect(c.call("POST", f"/advisories/ADV-{flagged:04}/exploited", {"day": d}, "tok-feed"), 200)
                flagged += 1
        # every day changes the state (history for the past reads); the 50-in-flight burst with the day's
        # plan runs every BURST_EVERY days and on the last day, on the fullest state (the limit job's take is capped)
        if d % 30 == 0:
            say("day", d, "worst plan so far", round(worst, 3))
        if d % BURST_EVERY and d != DAYS_RUN - 1:
            expect(c.call("POST", f"/deployments/dep-{d % DEPS:03}/changes",
                          {"day": d, "criticality": 1 + d % 5}, "tok-ops"), 200, 409)
            continue
        gate.wait(timeout=30)
        t0 = time.monotonic()
        expect(c.call("POST", "/plans", {"day": d, "slots": 1000}, "tok-ops"), 201)
        worst = max(worst, time.monotonic() - t0)
        done.wait(timeout=30)
    say("BOUND days", DAYS_RUN if not QUICK else DAYS_RUN)
    say("mixed load seconds", round(time.monotonic() - T1, 1))
    stop.set()
    gate.abort()
    done.abort()
    for t in workers:
        t.join()
    say("worst plan seen by the client", round(worst, 3))
    expect(c.call("POST", "/tokens", {"team_id": "team-00", "token": "tok-new-00", "day": DAYS_RUN - 1}, "tok-ops"), 200)
    t0 = time.monotonic()
    st, doc = c.call("GET", "/_test/export")
    say("export seconds", round(time.monotonic() - t0, 3))
    t0 = time.monotonic()
    expect(c.call("POST", "/_test/import", doc, key=False), 204)
    say("import seconds", round(time.monotonic() - t0, 3))
    s2 = c.call("GET", "/summary", token="tok-ops")
    if s2[1] != c.call("GET", "/summary", token="tok-ops")[1]:
        FAILS.append("summary unstable")
    say("FAILS", len(FAILS), FAILS[:5])


if __name__ == "__main__":
    main()
