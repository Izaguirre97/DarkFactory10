# Plan stage 3
## Statements
<!-- one line per statement id: where the product attends it (file, function, route). Never empty. -->
S-3.1 | where: core.py vb_release -> v_requires: optional requires list of up to 10 {package, range} in the release's ecosystem
S-3.2 | where: core.py op_release: answer always carries requires ([] when absent); State.releases keeps the parsed requirements per version key
S-3.3 | where: core.py v_requires -> v_range: introduced/fixed null or a version of the release's ecosystem (versions.parse), introduced older than fixed
S-3.4 | where: core.py v_requires: own package or a repeated package -> 422; an unreleased package is accepted
S-3.5 | where: core.py v_requires: every malformed requires -> Invalid (422) in the body check, before key and state; nothing stored
S-3.6 | where: planner.py Reqs.holds/fits: requirements read from the release of the running (post-plan) version; holds = running at a version inside the range
S-3.7 | where: planner.py Reqs.fits/broken: a required package the deployment does not run never holds
S-3.8 | where: core.py v_requires: exact_keys {package, range} -> an ecosystem field is 422 (reading S-3.8)
S-3.9 | where: core.py op_release: requires echoed as given, in order; server.py stores the answer bytes for repeats
S-3.10 | where: core.py compute_via: top-level = run and not listed by the release of any other package the deployment runs
S-3.11 | where: core.py compute_via: DFS from each top-level package over requirements between run packages; exp_record via
S-3.12 | where: core.py compute_via: names sorted as strings, no repeats, [] when unreached (cycles)
S-3.13 | where: core.py compute_via: requirements keyed (ecosystem, name) of the release's ecosystem; recomputed on every scan
S-3.14 | where: planner.py Reqs.fits (single upgrade) and Reqs.broken (sets): requirements of and on every upgraded package checked on the deployment's post-plan versions
S-3.15 | where: planner.py complete(): after the policy, while slots remain, any deployment set (BFS search_sets) that closes an open exposure is added
S-3.16 | where: planner.py Reqs overlay per deployment: all upgrades of a deployment checked together
S-3.17 | where: planner.py: in_window (windows, freezes), PkgIndex targets skip yanked, cost in shared slots, one upgrade per (deployment, package) as stage 2
S-3.18 | where: planner.py search_sets: the bundle example (api, worker, libz together) found as a 3-upgrade set; libz 2.0.0 refused by fits
S-3.19 | where: planner.py Reqs.broken: only requirements touching an upgraded package are checked
S-3.20 | where: server.py read(): as_of parsed after limit and after; core.State.as_of_ok: integer 0..day and >= floor, else 422
S-3.21 | where: core.py State.flush()/touch(): per-deployment snapshots at each day's end (before the first request of a later day); reads bisect them
S-3.22 | where: core.py list_exposures_at: snapshot exposures with version and via; exploited = exploited_day <= as_of; overdue = as_of > fix_by
S-3.23 | where: core.py summary_at: counts and risk as of that day, from the record taken at the end of the last day at or before it (open, exploited open, weights by fix-by day); summary_walk over the snapshots when no record exists
S-3.24 | where: server.py read(): deployment_id, team scope, ecosystem, limit, after applied the same with as_of
S-3.25 | where: server.py read() deployments/*: core.dep_record_at from the snapshot (criticality, windows, packages, last_scan_day)
S-3.26 | where: core.py: as_of = highest day reads the live state; snapshots only from accepted requests (touch after the stale check)
S-3.27 | where: core.py Deployment initial snapshot at day -1: packages [], last_scan_day null; server.py same permission/404 as without as_of
S-3.28 | where: server.py parse_as_of: ASCII digits only (reading S-3.28 leaves other forms open)
S-3.29 | where: server.py read() deployments/*: 404 for unknown/another team's id before as_of (reading S-3.29)
S-3.31 | where: server.py test_route import: exposure-state-2 documents replay through the same ops, requires [], answers kept as bytes
S-3.32 | where: server.py import of exposure-state-2: State.floor = highest day; kept in base.json and in exports; as_of < floor -> 422
S-3.33 | where: server.py from_stage1: stage-1 documents still import (plain, requires [])
S-3.34 | where: server.py: a stage-1 document's journal carries its history; as_of answered from it (reading S-3.34 allows it)
S-3.35 | where: server.py export exposure-state-3: journal + floor; import replays the journal so every snapshot is rebuilt
S-3.36 | where: planner.py baseline(): oldest closing version that Reqs.fits allows within slots; passed over otherwise
S-3.37 | where: planner.py baseline(): passes with dirty-entry heaps (exactly a full re-walk); then the first entry with a set (search_sets, fewest upgrades), and walk again
S-3.38 | where: planner.py search_sets: among the fewest-upgrade sets the oldest versions package by package in package order (reading S-3.38)
S-3.39 | where: Design: cached reqs per release, reverse requirement index per deployment, BFS capped per element, plan deadline, as_of summary cache
S-3.40 | where: core.py snapshots rebuilt by journal replay (restart, import); floor in base.json and the export
S-3.41 | where: core.py v_requires: requires null treated by the Lead's reading (default: 422, not a list)
S-3.42 | where: core.py v_requires: exact_keys on entry {package, range} and range {introduced, fixed}; answer keeps order and bounds as written
S-3.43 | where: core.py op_scan/_sync: via recomputed per scan, exposure keeps opened_day and fix_by while open
S-3.44 | where: planner.py search_sets/complete: sets on top of the plan (one per deployment and package, slots added, windows, freezes, yanks); sets may move packages that close nothing
S-3.45 | where: server.py import of stage-2 journal: stored answers as bytes; releases require nothing so via = [package]
S-3.46 | where: server.py import: floor = the highest accepted day of the replayed document (State.day)
S-3.47 | where: planner.py baseline(): pass order per the Lead's reading (default: finish the pass, then from the top)
## Assumptions
<!-- Assumption: S-N.k | the default reading applied to an open id that has no reading -->
(open ids S-3.8, S-3.28, S-3.29, S-3.34 and S-3.38 have the Lead's readings in STATUS.md)
## Design
<!-- the design against the stated limits: the guard of each element and its own caps, independent of the load; no budget or cap shared by every element (the sealed battery tries an element with no fix next to K = 1, 10 and 100 with one) -->
Stage 2's design (stdlib, one state lock, journal of keyed answers with group commit, compressed export) with these additions against §2 (300 deployments, 30 packages each, 3,000 releases with up to 10 requirements, 600 advisories, 180 days, 1 s per request):
- Requirements: parsed once per release into ((ecosystem, name), lo key, hi key); a deployment's via is recomputed only on its scans (30 packages x 10 requirements, one DFS per top-level package).
- Rule 3 per deployment: an overlay of post-plan versions and a reverse index of the requirements on each package (built once per overlay change, at most 30 x 10 entries); a single upgrade is checked in O(10 + requirements on it).
- Sets (rule 4 and the starting policy): breadth-first over sets that mend the first broken requirement, each package at most once (so no cap on a set's size below the deployment's own packages, up to 30), pruned by slots; a mend tries one version of each group of versions that rule 3 and the plan cannot tell apart (same requirements, inside the same ranges any release places on the package, covered by the same advisories, taking a slot alike; the ranges compared by how many of their bounds lie at or below the version, kept on the state until a release is added, and each version's group cached per plan), the oldest, so equivalent releases do not multiply the search (BLOCK F4) and the base mode's oldest-version tie stays exact; and the search's states are partial sets up to what they leave for the rest of the search (BLOCK F5, design review): the moved packages with each version's cell among the range bounds on its package, slot cost and covering advisories, and per unmoved package the one interval the moved packages' requirements leave (a requirement every version meets leaves none); a level keeps one partial set per such state, the oldest package by package, so independent choices among clients no longer multiply; each search has its own cap of states (4,000) and the plan keeps its own time guards counted from the request's arrival, so the time it waits behind other requests counts too (0.25 s to stop valuing, 0.7 s to stop completing rule 4), past which the default only completes rule 4 with the first set found. Rule-4 targets and set searches are shared by deployments running the same versions and having the same packages already moved by the plan (keyed by a number per distinct list; a moved package cannot move again, BLOCK F2/F3); once the slots are taken, sets of versions the plan already holds still join, so a plan on the limit state takes about 0.09 s.
- Past reads: each deployment keeps snapshots (criticality, windows, packages, last scan, exposures with version and via), taken lazily at the end of each day it changed (dirty set flushed before the first request of a later day); a read of day D bisects each deployment's snapshot days. The summary of a past day is read from the record taken at the end of the last recorded day at or before it (fix-by days kept sorted with prefix sums: overdue and risk by one bisection), equal to the walk over the snapshots on every day of the limit state; the live day uses the live summary.
- Floor: after a stage-2 import, as_of below the document's highest day is 422; the floor is kept in base.json and in stage-3 exports.
## Risks
<!-- build order by risk: what can fail first -->
1. Rule 3 and 4 with requirements (sets, slots shared across deployments): the world's rule-4 search is exhaustive, so the completion must be too.
2. Starting policy exactness: passes, sets with the fewest upgrades, tie on oldest versions.
3. Past reads: snapshots at day ends across stale/refused requests, restarts and imports; the floor after a stage-2 import.
4. Time: plan with 1,000 slots and 10 requirements per release; as_of reads at the limits.
5. via: cycles, packages not run, ecosystems.
## Self test
<!-- how each limit will be tried; the definition tool adds lines: ID | CMD | rc=K -->
- Edge inputs by script: requires at 10 and 11 entries, own package, repeats, ecosystem field, bad ranges, unreleased package; via with cycles and diamonds; the bundle example of the specification with 2 and 3 slots; as_of at 0, at the highest day, above it, negative, text; after a stage-2 import below the floor.
- Limits: dflimit 3 under dflock with 10 requirements per release and as_of reads of every day.
- World: world_3 through dfquality --clamp on default and POLICY=baseline; dfcheck isolated.
edge-requires | python3 plan/stage-3-edge.py http://localhost:18103 | rc=0
past-roundtrip | python3 plan/stage-3-past.py http://localhost:18103 | rc=0
sets-rule4 | python3 plan/stage-3-sets.py http://localhost:18103 | rc=0
## Measure
<!-- only when the stage has a measure: where the starting behaviour loses value, and the case sizes to measure -->
The starting policy moves each exposure to the oldest version rule 3 allows and only reaches multi-package fixes one set at a time, after every single upgrade; it ranks by today's weight only. The default keeps stage 2's valued, shared-slot groups and adds requirement sets as units: a set (e.g. library plus the clients that require it) shared by many deployments of a wren/heron/crane bundle costs its distinct versions once. Measure on world_3 profiles standard, shared and staggered, at small, default and largest sizes, default vs POLICY=baseline.
## Gates
Answers: F4
<!-- written by the gate tool; do not edit -->
Defined: stage 3 at 2026-12-22T02:26:01Z box statements 8c391d6a2033e9a8330c61eada76725ead3d801d evaluation none
Ready: stage 3 rev ccb846e1d326ad64629677278338e364ebc2f71d check claimed 3 | quality not run | interface pass look 2 fixed 3 later 0 states 17 widths 3 overflow 0 sm... | limit pass (pass worst request 0.344/1 reset_import 2.069/10 start 2.779/60 at 2026-12-22T05:14:33Z) | self test 2 lines
Ready: stage 3 rev f426da1d9d2ba149f3e9de775e568321cbf8c926 check claimed 3 | quality not run | interface pass look 2 fixed 3 later 0 states 17 widths 3 overflow 0 sm... | limit pass (pass worst request 0.518/1 reset_import 3.749/10 start 3.578/60 at 2026-12-22T06:38:10Z) | self test 3 lines
Ready: stage 3 rev 4114af009fdc7a1017ee7fa0a66df1815d2d730a check claimed 3 | quality not run | interface pass look 2 fixed 3 later 0 states 17 widths 3 overflow 0 sm... | limit pass (pass worst request 0.355/1 reset_import 2.113/10 start 2.714/60 at 2026-12-22T08:30:06Z) | self test 3 lines
