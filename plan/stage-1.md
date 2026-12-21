# Plan stage 1
## Statements
<!-- one line per statement id: where the product attends it (file, function, route). Never empty. -->
S-1.1 | where: core.py State.scan (only scans set runs; plans/changes never touch runs)
S-1.2 | where: core.py State._refresh_dep/_open_for_advisory, inside()
S-1.3 | where: planner.py candidates(): windows(day%7), running package, released newer target
S-1.4 | where: planner.py select(): <= slots, one per (deployment, package)
S-1.5 | where: planner.py: candidate set = every closable (dep,pkg); takes min(slots, all)
S-1.6 | where: core.py Exposure.fix_by set at open, never rewritten
S-1.7 | where: core.py ints only (bool rejected), exact integer weights
S-1.8 | where: stage-1/Dockerfile, stage-1/RUN.md
S-1.9 | where: server.py main(): PORT env, bind 0.0.0.0; no network calls
S-1.10 | where: server.py: journal replay before listen; /health
S-1.11 | where: server.py ThreadingHTTPServer + one state lock; planner deadline guard; cached reads
S-1.12 | where: core.py indexed structures (per-dep sorted advisories, per-package release index caches)
S-1.13 | where: store.py Journal: append+fsync before response; replay on start
S-1.14 | where: store.py journals completed keyed responses; core.py State.keys
S-1.15 | where: core.py v_day()
S-1.16 | where: core.py: day only from body
S-1.17 | where: server.py dispatch: stale check after key check (409 stale_time)
S-1.18 | where: server.py: accepted day raised only on 200/201
S-1.19 | where: planner.py in_window(): day % 7 in windows
S-1.20 | where: core.py parse_version() regex
S-1.21 | where: core.py versions as int tuples
S-1.22 | where: core.py inside()
S-1.23 | where: core.py v_ranges(): introduced < fixed
S-1.24 | where: core.py NAME_RE, ID_RE
S-1.25 | where: Python str ordering (code point) everywhere
S-1.26 | where: server.py GET /health
S-1.27 | where: server.py err()
S-1.28 | where: core.py validators raise Invalid -> 422
S-1.29 | where: core.py exact_keys()
S-1.30 | where: server.py route path ids -> 404
S-1.31 | where: server.py Handler.dispatch: auth, permission, path ids, body, key, stale, state
S-1.32 | where: server.py /_test/reset -> State.from_reset (validated first), store.rebase
S-1.33 | where: core.py validate_reset()
S-1.34 | where: core.py State.from_reset
S-1.35 | where: core.py State.from_reset: fresh tokens/keys
S-1.36 | where: server.py auth()
S-1.37 | where: server.py ROUTES permission table
S-1.38 | where: server.py: team + other team's deployment -> 404
S-1.39 | where: core.py State.give_token
S-1.40 | where: core.py v_token_body (reading S-1.40) (reading)
S-1.41 | where: core.py v_token_body; give_token 404
S-1.42 | where: core.py State.all_tokens_ever
S-1.43 | where: core.py give_token: remove old token
S-1.44 | where: core.py give_token: unknown team after stale (reading S-1.44) (reading)
S-1.45 | where: core.py State.release
S-1.46 | where: core.py State.release already_released
S-1.47 | where: core.py State.advisory
S-1.48 | where: core.py State.advisory already_exists
S-1.49 | where: core.py State.exploit
S-1.50 | where: server.py GET /advisories/{id}
S-1.51 | where: core.py State.scan
S-1.52 | where: core.py v_scan_body duplicates; State.scan unknown_release
S-1.53 | where: core.py dep_record()
S-1.54 | where: core.py v_change_body
S-1.55 | where: core.py State.change updates current values
S-1.56 | where: core.py State.change leaves exposures
S-1.57 | where: core.py dep_record: windows as given (reading S-1.57) (reading)
S-1.58 | where: core.py State._sync_dep / advisory publication
S-1.59 | where: core.py: closed exposure deleted; reopen gets new opened_day
S-1.60 | where: core.py _sync_dep keeps exposure, updates version
S-1.61 | where: core.py exp_record()
S-1.62 | where: core.py fix_by()
S-1.63 | where: core.py exp_record exploited/overdue
S-1.64 | where: core.py State.list_exposures
S-1.65 | where: core.py State.list_exposures paging
S-1.66 | where: server.py GET /exposures query validation
S-1.67 | where: core.py State.plan / planner.py
S-1.68 | where: core.py State.plan already_planned
S-1.69 | where: planner.py closes(): target outside ranges
S-1.70 | where: core.py State.plan stores plan only
S-1.71 | where: planner.py output sorted (reading S-1.71) (reading)
S-1.72 | where: core.py weight()
S-1.73 | where: core.py State.summary (cached per state version)
S-1.74 | where: planner.py default policy (deferral-cost ranking); POLICY=baseline is §14
S-1.75 | where: server.py key header check
S-1.76 | where: core.py keys by caller id (feed/scanner/ops/team:ID)
S-1.77 | where: server.py stored responses replayed incl. refusals
S-1.78 | where: server.py idempotency_key_reuse
S-1.79 | where: server.py: key lookup before stale_time
S-1.80 | where: server.py canonical JSON compare (reading S-1.80) (reading)
S-1.81 | where: server.py /_test/export, /_test/import; store.py
S-1.82 | where: core.py import replays the same journal entries
S-1.83 | where: store.py signed document; validation in fresh State -> 422
S-1.84 | where: server.py single state lock serialises mutations
## Assumptions
<!-- Assumption: S-N.k | the default reading applied to an open id that has no reading -->
(none: every open id S-1.40, S-1.44, S-1.57, S-1.71, S-1.80 has the Lead's reading in STATUS.md)
## Design
<!-- the design against the stated limits: the guard of each element and its own caps, independent of the load; no budget or cap shared by every element (the sealed battery tries an element with no fix next to K = 1, 10 and 100 with one) -->
Python 3 standard library only; one process, ThreadingHTTPServer (a thread per connection, keep-alive), all state in memory under one lock, durable journal.
- Persistence: every state-changing or keyed answer is appended to an fsync'd JSONL journal before the answer is sent; reset/import write a new base file atomically (tmp + fsync + rename + dir fsync). Start = load base + replay entries (plans replay their stored upgrades, never recomputed). Torn last line ignored (its answer was never sent).
- Indexes, so no request scans the whole state: per deployment dict advisory->exposure + sorted advisory id list; per team sorted deployment list; per package sorted release tuples with a cache (rebuilt only when the package's releases or advisories change) of release index, per-advisory covered index intervals, newest uncovered index per advisory and the newest version outside every range.
- Element guards, each its own cap, never a budget shared by all elements: scan touches only its own <=30 packages x that package's advisories; publication touches only deployments running that package (package->deployments index); exposure page = bisect + at most limit+1 rows over the caller's deployments; candidate target search per (deployment, package) capped at 64 versions newest first when no version is safe for all its advisories.
- Plan: each candidate's score O(exposures of that pair x 7 days); a per-request deadline (0.4 s of the plan's own compute time, measured from the plan's start, independent of load); past it the remaining candidates take a plain score (current weight) so the plan still fills min(slots, candidates) and keeps rules 3-4.
- Reads: /summary cached per state version; exposure and deployment reads are direct index lookups.
- Default policy: candidates = every (deployment in window, package) with an open closable exposure; target = newest released version outside all known ranges of the package (else the version among the 64 newest that closes the most weight); rank by the expected weight per day of what the upgrade closes, averaged over the days to the deployment's next window day (exploit expectation from likelihood, overdue x5 from fix_by), ties by deployment_id then package. Measured: ranking by the wait to the next window day (gap) and a 14-day greedy lookahead both did worse than this on the tuning cases. POLICY=baseline: §14 exactly.
- Import: the document is the base + journal entries with a SHA-256 tag over its canonical text; validated by replay into a fresh State; any failure -> 422, nothing changed.
## Risks
<!-- build order by risk: what can fail first -->
1. Rule 4 / rule 3 in the planner (a plan short of slots while a closable pair is left; a target not newer or not released) - build first with an internal checker.
2. Check order and idempotent repeats (stored refusals, reuse 409, repeats before stale_time, after restart).
3. Persistence under kill -9 (fsync before answer) and replay time at the data volume bound.
4. Plan time at every bound at once (300 deployments x 30 packages, 600 advisories, 3000 releases) under 50 in flight.
5. Export/import fidelity and 422 for foreign documents.
## Self test
<!-- how each limit will be tried; the definition tool adds lines: ID | CMD | rc=K -->
- Edge inputs by hand script (scripts/edge.py in the builder seat): versions (leading zero, 10 digits, 1.10.0 vs 1.9.0), ids at 64/65 chars, bool/float as int, unknown fields, both/neither of role/team_id, limit 0/1/500/501, after malformed, key 0/1/200/201 chars, stale day, repeats incl. refusals, restart with kill -9.
- Limits: dflimit 1 --folder stage-1 under dflock (every bound at once, 50 in flight).
- World: the supplied simulator world_1 via dfquality --clamp on default and POLICY=baseline; dfcheck isolated.
edge-restart | python3 /root/df-ops/oficial10/run/product/plan/stage-1-edge.py http://localhost:18102 /root/df-ops/oficial10/run/seats/builder/work/srv3.sh e4 | rc=0
## Measure
<!-- only when the stage has a measure: where the starting behaviour loses value, and the case sizes to measure -->
The starting policy loses value where (a) it picks the OLDEST closing version, which is often inside another advisory of the same package or soon covered by a new one, so the pair needs a second slot later; (b) it ranks by today's weight only, so a once-a-week deployment loses a week while an every-day deployment takes the slot; (c) it ignores that exploited (x10) and overdue (x5) factors are coming. Measure with dfquality --clamp on quarters across the allowed sizes (small, default 200 deployments/90 days, largest 300/180), default vs POLICY=baseline.
## Gates
Answers: F1 F2 A1-1
<!-- written by the gate tool; do not edit -->
Defined: stage 1 at 2026-12-21T21:27:26Z ok statements 881b110e7476910747fa1cd4f522b1c4e536bd81 evaluation 89ed501f63e42abc1f401bd38ebb584ded2ab2c8
Ready: stage 1 rev a978c9c2617795f92a7d69d9001913c881ca73b2 check claimed 1 | quality not run | interface not run | limit pass (pass worst request 0.285/1 reset_import 2.859/10 start 4.379/60 at 2026-12-21T22:38:06Z) | self test 1 lines
Ready: stage 1 rev 3becd4ed3dbaeac5c89e5368934d4834beb9e0ea check claimed 1 | quality not run | interface not run | limit pass (pass worst request 0.193/1 reset_import 2.262/10 start 2.213/60 at 2026-12-21T23:28:02Z) | self test 1 lines
