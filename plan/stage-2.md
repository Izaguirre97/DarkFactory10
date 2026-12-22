# Plan stage 2
## Statements
<!-- one line per statement id: where the product attends it (file, function, route). Never empty. -->
S-2.1 | where: core.py State: packages keyed (ecosystem, name) everywhere (releases, advisories, PkgIndex, deployment packages, exposures)
S-2.2 | where: core.py vb_release/vb_advisory/vb_scan/vb_yank: optional ecosystem in ECOS, default plain, else 422
S-2.3 | where: core.py: duplicate scan entry, already_released, unknown_release, exposures, plans all keyed by (ecosystem, name)
S-2.4 | where: core.py dep_record/adv_record/exp_record/release answer, planner upgrade records: 'ecosystem' beside 'package'
S-2.5 | where: core.py dep_record: packages sorted by (ecosystem, package) as strings
S-2.6 | where: server.py READS /exposures + core.list_exposures(eco=...): optional ecosystem filter, other value 422
S-2.7 | where: server.py /exposures: empty ecosystem = no filter (reading S-2.7 allows it; dashboard omits it)
S-2.8 | where: versions.py parse(eco, text) -> key or None; len>64 -> 422 in every validator (release, range, scan, yank)
S-2.9 | where: versions.py keys: comparisons and equality only on parsed keys; releases indexed by key
S-2.10 | where: core.op_release: same key already released -> 409 already_released; op_scan: released check by key
S-2.11 | where: core.py: Release/range/scan/upgrade keep the request's text; answers print the stored text
S-2.12 | where: versions.py NUM regex (0|[1-9][0-9]{0,8}) for plain, wren, heron
S-2.13 | where: versions.py wren regex parse
S-2.14 | where: versions.py wren key: (maj,min,pat, (1,) or (0, ids...)) with ids (1,n)/(0,s) and prefix rule via tuple order
S-2.15 | where: versions.py heron regex parse
S-2.16 | where: versions.py heron key: (epoch, release padded/trimmed of trailing zeros, suffix rank, n)
S-2.17 | where: versions.py crane regex parse
S-2.18 | where: versions.py crane key: run tuples with ~ < end < letters < . < + mapping
S-2.19 | where: core.v_ranges: introduced key >= fixed key -> 422
S-2.20 | where: planner.py slots(): wren/heron/crane upgrades grouped by (eco, pkg, version key) count one slot; plain each one
S-2.21 | where: planner.py make_plan: count slots, <=1 upgrade per (dep, pkg)
S-2.22 | where: planner.py default/baseline: fill until no closable allowed upgrade left or slots used; shared slots reused at zero cost
S-2.23 | where: planner.py: group by version key, not text
S-2.24 | where: planner.py baseline(): §14 walk with ecosystems, oldest closing version that fits remaining slots (free if group already open), passed over otherwise
S-2.25 | where: core.op_yank + server KEYED /yanks feed: answer names release text
S-2.26 | where: core.op_yank: 409 unknown_release / already_yanked; keyed as §12 via server KEYED table
S-2.27 | where: core.PkgIndex: yanked releases excluded from targets (rule 3 and 4); scan unaffected
S-2.28 | where: core.vb_freeze/op_freeze + server KEYED /freezes team(own)/ops, 201
S-2.29 | where: server.py /freezes permission (feed/scanner 403), op_freeze 404 after stale_time
S-2.30 | where: core.Deployment.frozen(day) + planner in_window excludes frozen days
S-2.31 | where: core.op_freeze: unknown/foreign deployment checked after stale_time (reading S-2.31)
S-2.32 | where: server.test_route import: detects stage-1 doc (format exposure-state-1, stage-1 tag) and replays entries with plain ecosystem
S-2.33 | where: server.py stored answers of stage-1 entries replay their stored text as stage 1 sent it (raw answer kept)
S-2.34 | where: server.py import: replay keeps tokens, plans, keys, day; new records print ecosystem plain
S-2.35 | where: server.py GET /dashboard: inline HTML+JS page, no external host, no token
S-2.36 | where: dashboard.html: token input, open and refresh buttons, fetch /summary and /exposures with Bearer token
S-2.37 | where: dashboard.html: error box shown on 401/403 (or any non-ops token: checks /summary needs ops), fleet hidden
S-2.38 | where: dashboard.html: summary-* plain integers from /summary
S-2.39 | where: dashboard.html: select exposures-ecosystem with '', plain, wren, heron, crane; change re-reads
S-2.40 | where: dashboard.html: /exposures?limit=50[&ecosystem=] rows in order
S-2.41 | where: dashboard.html: row cells package 'eco pkg', version, due, state exploited>overdue>open
S-2.42 | where: dashboard.html: fleet section hidden (display none / not rendered) until open succeeds
S-2.43 | where: server.py KEYED table entries for /yanks and /freezes; journal replay; import
S-2.44 | where: server.py journal entries for yank/freeze ops replay through the same ops; export includes them
S-2.45 | where: core.v_eco: "ecosystem": null is 422 validation_failed (reading S-2.45 leaves null open; null is not one of the four values)
S-2.46 | where: core.vb_yank -> parse_version: a yank version that is not a version of its ecosystem or over 64 characters is 422 in the body check, before stale_time and unknown_release (reading S-2.46)
## Assumptions
<!-- Assumption: S-N.k | the default reading applied to an open id that has no reading -->
(none: open ids S-2.7 and S-2.31 have the Lead's readings in STATUS.md)
## Design
<!-- the design against the stated limits: the guard of each element and its own caps, independent of the load; no budget or cap shared by every element (the sealed battery tries an element with no fix next to K = 1, 10 and 100 with one) -->
Same architecture as stage 1 (Python stdlib, ThreadingHTTPServer, one state lock, fsync'd JSONL journal, atomic base rebase). Changes against the limits of §2 (unchanged; versions now up to 64 characters):
- Versions: versions.py parses each text once into a comparison key (tuple); every release, range bound and scan version stores (text, key). Parsing is linear in the 64-character cap; no comparison re-parses.
- Packages keyed (ecosystem, name): the PkgIndex per package is unchanged in cost (sorted by key, covered index intervals, per-advisory max free); yanked releases are excluded from the target candidate list, rebuilt only when that package changes (release, advisory, exploit, yank).
- Freezes: per deployment a sorted list of (from, until); in_window(day) also checks frozen, O(freezes of that deployment) with a cap of the deployment's own freezes, never a scan of the fleet.
- Slots: shared groups (eco, pkg, version key) counted with a dict in the plan; a candidate whose group already holds a slot costs 0 slots and is taken in rank order; the plan keeps the 0.25 s own-compute deadline per request (independent of load), past which candidates take the plain current-weight score so rules 3-4 still hold.
- Dashboard: one static HTML page with inline script, served from memory (no state read); its two reads are the existing /summary (cached per state version) and /exposures?limit=50 (bisect, at most 51 rows).
- Stage-1 import: the stage-1 document is the same format and tag; entries are replayed through the same ops with ecosystem plain, stored answers replayed by their stored text.
## Risks
<!-- build order by risk: what can fail first -->
1. Version parsing and order for wren/heron/crane (most rules depend on it) - property checks against hand cases from the specification.
2. Slot counting in rules 3 and 4 and in the baseline walk (oldest fitting version, passed-over rule).
3. Freezes and yanks in rule 3/4 (a frozen deployment or a yanked release in a plan breaks a case).
4. Stage-1 import with stored answers repeated exactly.
5. Dashboard states (before open, error, filter, refresh, 50 rows, long text wrapping).
## Self test
<!-- how each limit will be tried; the definition tool adds lines: ID | CMD | rc=K -->
- Edge inputs by hand script (work/s2/edge2.py): each ecosystem's versions at 64/65 chars, leading zeros, 10-digit numbers, same version written differently (1.0 vs 1.0.0 heron, 1.0.0+b wren), ranges with equal bounds, yank twice / unknown, freeze from<day, until<from, foreign team, stale day, repeats with keys, restart with kill -9.
- Limits: dflimit 2 --folder stage-2 under dflock (every bound at once, 50 in flight), with versions at 64 characters.
- World: world_2 via dfquality --clamp on default and POLICY=baseline; dfcheck isolated; dfui for the dashboard.
edge-ecosystems | python3 plan/stage-2-edge.py http://localhost:18102 | rc=0
export-roundtrip | python3 plan/stage-2-roundtrip.py http://localhost:18102 | rc=0
## Measure
<!-- only when the stage has a measure: where the starting behaviour loses value, and the case sizes to measure -->
Same loss as stage 1. The starting policy loses where it moves to the oldest closing version (often inside another range of the package), ranks by today's weight only, and ignores coming exploit/overdue factors; stage 2 adds shared slots: a version that several deployments of one wren/heron/crane package can share closes many exposures for one slot, so the default groups candidates by target version and scores a group by the sum of its members. Measure on the tuning cases t1-t4 (default, largest, small), default vs POLICY=baseline.
## Gates
<!-- written by the gate tool; do not edit -->
Defined: stage 2 at 2026-12-21T23:58:55Z ok statements 3234b1c850961603d83b64246383f27c5606295f evaluation a68e0e2e85fd973e313c0fd8fc6f147d8c689baa
Ready: stage 2 rev 4e6cf088e64e37c08692628e3ebdd09a6293d893 check claimed 2 | quality not run | interface pass look 2 fixed 5 later 0 states 17 widths 3 overflow 0 sm... | limit pass (pass worst request 0.236/1 reset_import 2.655/10 start 3.450/60 at 2026-12-22T01:15:18Z) | self test 2 lines
Ready: stage 2 rev c8ff50b7c1fe8d1dedf6fb0a035a8ed28253bb22 check claimed 2 | quality not run | interface pass look 2 fixed 5 later 0 states 17 widths 3 overflow 0 sm... | limit pass (pass worst request 0.308/1 reset_import 2.903/10 start 3.186/60 at 2026-12-22T02:00:22Z) | self test 2 lines
