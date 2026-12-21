# Statements stage 1
# One line per statement that is NEW in this stage (lines starting with # are comments):
#   S-1.k | explicit|implied|open | text (a quote or a faithful paraphrase of the specification)
# explicit = the specification says it. implied = it follows from it.
# open = the specification does not decide it: it needs a reading, and the reading names this id.
# k is a whole number from 1. Ids are unique and never reused.
# An amendment to an earlier stage is a new line whose text names the old id.
# Once the plan records "Defined:", this list only grows: never change or remove a line.
# Areas: write 'area: NAME' on a line of its own before the statements of each area. The areas are the
# specification's own headings plus what cuts across them (errors, access, repeats, concurrency, restart,
# what one stage hands to the next, interface, limits). Every statement sits under one. Checks are spread
# by area, not by number of cases: each area gets a normal case, a refusal, an edge and a state kept before
# any area is deepened, and the verdict reports the checks and the pass rate of each area of stages 1..1.
# Closed sets: where the specification fixes what the product may show or answer (the values of a field of an
# answer, the text of a cell, the options of a choice, a code, the fields of a record), one line per set, or
# 'closed: none'. What a request may carry is a limit or a statement, not a closed set:
#   closed NAME: V1, V2, ... | source: the words of the specification that close the set, as written there
# A closed set of an earlier stage is checked again in every later stage, on the states that stage adds: a
# value outside its set is a finding unless a sentence of the specification allows it.
# The verdict needs each closed set seen on the revision judged: dfdefine seen 1 NAME --with NEW,... -- CMD runs
# your command, takes each line it prints as a value the product showed, and compares.
# open is also the kind of a point where two sentences of the specification meet and disagree: name both
# in the text, so the choice is recorded as a reading and not made in silence.
# The lines the verdict carries for all this: dfdefine table 1
# Stated limits are declared here too, one per line, each at the value the specification states; a later
# stage's list repeats only what changes (lines of stages 1..1 add up). The limit tool measures against them:
#   limit resource cpu: 1          limit resource memory: 512m   (what the product is given when judged)
#   limit time NAME: SECONDS       limit time NAME: SECONDS | METHOD PATH, ...   (each stated time; routes if it is theirs only)
#   limit bound NAME: COUNT | source: the words of the specification that state the count, as written there
#                                  (each stated count at its upper bound; "concurrent" is the requests in flight;
#                                   a count the specification does not state is not declared)
#   limits: none                   (the specification states no limit)
# Validate with: dfdefine check 1

area: scope
S-1.1 | explicit | What a deployment runs is what its latest scan reported; nothing else (plans, changes, advisories, releases) changes it.
S-1.2 | explicit | A deployment is exposed to an advisory exactly while it runs the advisory's package at a version inside one of the advisory's ranges.
S-1.3 | explicit | A plan upgrades only deployments whose windows include the plan's day, only packages the deployment runs, and only to a released version newer than the one it runs.
S-1.4 | explicit | A plan makes at most `slots` upgrades and at most one per deployment and package.
S-1.5 | explicit | A plan makes fewer than `slots` upgrades only when no further upgrade allowed by rule 3 would close an open exposure.
S-1.6 | explicit | An exposure's fix-by day is set when the exposure opens and never changes.
S-1.7 | explicit | Days are integers and all arithmetic is exact.

area: delivery
S-1.8 | explicit | Deliver an HTTP service, a Dockerfile and a RUN.md with a command that builds and starts the service without manual setup.
S-1.9 | explicit | The image is started with -e PORT=<port> and a port mapping and serves HTTP on that port; no outbound network at run time.

area: limits
S-1.10 | explicit | Start to first healthy response within 60 s.
S-1.11 | explicit | Each request answers within 1 s (10 s for POST /_test/reset and POST /_test/import), with up to 50 requests in flight.
S-1.12 | explicit | Data volume up to 20 teams, 300 deployments, 100 packages, 3,000 releases, 600 advisories, 30 packages per deployment and 180 days is served within the limits (2 vCPU, 3 GiB).
limit resource cpu: 2
limit resource memory: 3g
limit time start: 60
limit time request: 1
limit time reset_import: 10 | POST /_test/reset, POST /_test/import
limit bound concurrent: 50 | source: up to 50 in flight
limit bound teams: 20 | source: up to 20 teams
limit bound deployments: 300 | source: 300 deployments
limit bound packages: 100 | source: 100 packages
limit bound releases: 3000 | source: 3,000 releases
limit bound advisories: 600 | source: 600 advisories
limit bound packages_per_deployment: 30 | source: 30 packages per deployment
limit bound days: 180 | source: and 180 days

area: restart
S-1.13 | explicit | State survives a restart of the container, including a kill without shutdown: every response the service has sent stays true after it.
S-1.14 | explicit | A repeat of a request with the same Idempotency-Key is recognised after a restart of the container.

area: days
S-1.15 | explicit | Every request that changes state carries `day`, an integer 0 or more; a missing, negative or non-integer day is 422 validation_failed.
S-1.16 | explicit | The service takes the day from the request and never from its own clock.
S-1.17 | explicit | A request whose day is lower than the highest day the service has accepted is refused with 409 stale_time, changing nothing; a day equal to it is accepted.
S-1.18 | explicit | The highest accepted day rises only with a 200 or 201 response.
S-1.19 | explicit | A day d is in a deployment's windows when d mod 7 is one of its windows.

area: versions
S-1.20 | explicit | A version is MAJOR.MINOR.PATCH: three non-negative integers of at most 9 digits each, dot separated, no leading zero (0 allowed), nothing else; any other text where a version is expected is 422 validation_failed.
S-1.21 | explicit | Versions compare component by component as numbers: 1.10.0 is newer than 1.9.0.
S-1.22 | explicit | A version v is inside a range when introduced is null or v >= introduced, and fixed is null or v < fixed.
S-1.23 | explicit | When both introduced and fixed are versions, introduced is older than fixed; otherwise 422 validation_failed.
S-1.24 | explicit | A package name matches ^[a-z0-9][a-z0-9-]{0,63}$ and ids (team_id, deployment_id, advisory_id) match ^[A-Za-z0-9_.:-]{1,64}$; others are 422 validation_failed.
S-1.25 | explicit | Wherever names or ids give an order, they compare as strings, character by character.

area: runtime contract
S-1.26 | explicit | GET /health returns 200 once the service is ready.
S-1.27 | explicit | Errors are {"error": {"code": "<code>", "message": "<text>"}} with the status given in the specification.
S-1.28 | explicit | A malformed body, a missing field, a wrong type or a value out of range is 422 validation_failed.
S-1.29 | explicit | A request body, or an object inside it, with a field that is not named for it is 422 validation_failed.
S-1.30 | explicit | An unknown id in a path is 404 not_found.
S-1.31 | explicit | A request is checked in this order, and the first failure is the response: the token, what the caller may do, the ids in the path, the body, a repeated key, stale_time, then the state the request needs.
S-1.32 | explicit | POST /_test/reset replaces all state with the body and returns 204; an invalid body is 422 validation_failed and changes nothing.
S-1.33 | explicit | Reset body: ids and tokens are unique non-empty strings, criticality an integer 1 to 5, windows a non-empty list of distinct integers 0 to 6, every deployment's team_id a listed team; otherwise 422.
S-1.34 | explicit | After a reset the highest accepted day is 0 and there are no releases, advisories, scans or plans.
S-1.35 | implied | A reset also forgets the completed responses of §12 and the tokens given before it (it replaces all state).

area: access
S-1.36 | explicit | Every endpoint except /health and /_test/ requires Authorization: Bearer <token>; a missing or unknown token is 401 unauthenticated.
S-1.37 | explicit | A token that is known but not allowed to make the call is 403 forbidden, per the caller table (feed: releases, advisories, exploited; scanner: scans; team: own deployments and exposures; ops: plans, changes, tokens, reads of every deployment, exposure, advisory and the summary).
S-1.38 | explicit | Another team's deployment is 404 not_found to a team, not 403.
S-1.39 | explicit | POST /tokens (ops) with {"team_id", "token", "day"} returns 200 {"token": {"team_id": ..., "day": ...}} and does not repeat the token.
S-1.40 | open | POST /tokens body "names exactly one of role, feed or scanner, and team_id": read as exactly one of "role" (value "feed" or "scanner") and "team_id"; the answer for a role is not given (read: {"token": {"role": ..., "day": ...}}).
S-1.41 | explicit | POST /tokens: a body naming anything else (both, neither, other role value) is 422 validation_failed; an unknown team is 404 not_found.
S-1.42 | explicit | A token that any caller holds or has held is 409 token_taken.
S-1.43 | explicit | After POST /tokens the caller's old token is unknown (401) and the new one acts as that caller.
S-1.44 | open | Precedence of the unknown team of POST /tokens (404) against stale_time: a body check (before stale_time) or the state the request needs (after it).

area: releases
S-1.45 | explicit | POST /releases (feed) {"package","version","day"} returns 201 {"release": {"package","version","day"}}.
S-1.46 | explicit | A package exists once it has a release; releasing a package and version already released is 409 already_released.

area: advisories
S-1.47 | explicit | POST /advisories (feed) with advisory_id, package, ranges (1 to 10), severity 0..100, likelihood 0..1000 and day returns 201 with the advisory, published_day = day and exploited_day null.
S-1.48 | explicit | The advisory's package need not have a release yet; a known advisory_id is 409 already_exists.
S-1.49 | explicit | POST /advisories/{id}/exploited (feed) {"day"} returns 200 with the advisory and exploited_day = day; an advisory already flagged is 409 already_exploited.
S-1.50 | explicit | GET /advisories/{advisory_id} (ops) returns {"advisory": {...}}.

area: deployments and scans
S-1.51 | explicit | POST /deployments/{id}/scans (scanner) {"day","packages"} returns 200 {"deployment": {...}}; the list replaces everything the deployment runs; an empty list means it runs nothing.
S-1.52 | explicit | In a scan, a package listed twice is 422 validation_failed; a package and version not released is 409 unknown_release.
S-1.53 | explicit | GET /deployments/{id} (own team, ops) returns deployment_id, team_id, criticality, windows, packages in package order, last_scan_day (null before the first scan).
S-1.54 | explicit | POST /deployments/{id}/changes (ops) carries day and at least one of criticality and windows, each as in §4; otherwise 422.
S-1.55 | explicit | From the change's day on the deployment has the new values: its record, its weights and the plans asked for after the change use them.
S-1.56 | explicit | A change does not move the fix-by day of an exposure already open.
S-1.57 | open | windows in a deployment record: order as given or sorted (the specification shows [0, 3] and [1, 4] only).

area: exposures
S-1.58 | explicit | An exposure is one deployment exposed to one advisory; it opens on the day rule 2 starts to hold, through a scan or through the advisory's publication, and closes on the day it stops holding.
S-1.59 | explicit | An exposure that closes and later holds again is a new exposure (new opened_day and fix_by).
S-1.60 | implied | A scan that moves a package from one version inside the advisory's ranges to another inside them keeps the same exposure (same opened_day, fix_by) and its version becomes the new one.
S-1.61 | explicit | Exposure fields: deployment_id, advisory_id, package, version (the version the deployment runs), opened_day, fix_by, exploited, overdue.
S-1.62 | explicit | fix_by = opened_day + 7 for severity 90 or more, +30 for 70 to 89, +90 for 40 to 69, +180 below 40.
S-1.63 | explicit | exploited is true once the advisory has an exploited_day; overdue is true when the highest accepted day is greater than fix_by.
S-1.64 | explicit | GET /exposures returns {"exposures", "has_more"}: the open exposures in deployment_id order then advisory_id; a team sees only its own deployments', ops sees all.
S-1.65 | explicit | GET /exposures query: deployment_id (only that deployment's), limit 1 to 500 default 100, after "<deployment_id>/<advisory_id>" continues with exposures sorting after it.
S-1.66 | explicit | A deployment_id query that is unknown, or another team's to a team, is 404 not_found; a limit outside its range or an after that is not two ids joined by / is 422 validation_failed.

area: plans
S-1.67 | explicit | POST /plans (ops) {"day","slots"} returns 201 {"plan": {"day","slots","upgrades":[{"deployment_id","package","version"}]}}; slots an integer 0 to 1000.
S-1.68 | explicit | There is one plan per day: asking for a plan for a day that already has one is 409 already_planned.
S-1.69 | explicit | An upgrade closes an exposure when the advisory's ranges do not contain the upgrade's version.
S-1.70 | explicit | A plan changes nothing a deployment runs.
S-1.71 | open | Order of the upgrades in a plan answer is not given (read: any order).

area: risk and summary
S-1.72 | explicit | weight on day d = criticality(on d) x severity x (10 if exploited_day <= d else 1) x (5 if d > fix_by else 1).
S-1.73 | explicit | GET /summary (ops) returns day (highest accepted), open_exposures, overdue, exploited_open, risk (sum of weights of open exposures on that day).
S-1.74 | explicit | A quarter's loss is the sum over its days of the weights of the exposures that hold once that day's plan has been carried out; a lower loss than the starting policy (§14) is a better plan.

area: repeats
S-1.75 | explicit | POST /releases, /advisories, /advisories/{id}/exploited, /deployments/{id}/scans, /deployments/{id}/changes, /tokens and /plans require an Idempotency-Key header of 1 to 200 characters; a missing or invalid one is 422 validation_failed.
S-1.76 | explicit | Keys are scoped to the caller, not to its token: a caller keeps its keys when it gets a new token.
S-1.77 | explicit | Repeating a request with the same key and the same body returns the first response again, status and body, and changes nothing, including a first response that was a refusal.
S-1.78 | explicit | The same key with a different body or on a different path is 409 idempotency_key_reuse.
S-1.79 | explicit | A repeat is recognised before the stale_time check, so a retry of an earlier request still returns its response.
S-1.80 | open | "the same body": byte-identical or the same JSON value (key order, whitespace); read: same JSON value is the same body.

area: state transfer
S-1.81 | explicit | GET /_test/export returns a JSON document from which POST /_test/import restores the service (teams, deployments, tokens, releases, advisories, scans, changes, new tokens, exposures, plans, highest day, completed responses); a successful import returns 204.
S-1.82 | explicit | After an import, the service behaves as the exporting one would have.
S-1.83 | explicit | An import of a document the service did not produce is 422 validation_failed and changes nothing.

area: concurrency
S-1.84 | explicit | The rules of §1 apply to all operations, including concurrent requests and retries.

closed error_codes: validation_failed, not_found, unauthenticated, forbidden, stale_time, token_taken, already_released, already_exists, already_exploited, unknown_release, already_planned, idempotency_key_reuse | source: Errors are {"error": {"code": "<code>", "message": "<text>"}} with the status given in this document
closed exposure_fields: deployment_id, advisory_id, package, version, opened_day, fix_by, exploited, overdue | source: {"deployment_id": "d1", "advisory_id": "A1", "package": "libz", "version": "1.0.0", "opened_day": 4, "fix_by": 34, "exploited": false, "overdue": false}
closed deployment_fields: deployment_id, team_id, criticality, windows, packages, last_scan_day | source: {"deployment": {"deployment_id": "d1", "team_id": "t1", "criticality": 3, "windows": [0, 3], "packages": [{"package": "libz", "version": "1.0.0"}], "last_scan_day": 4}}
closed advisory_fields: advisory_id, package, ranges, severity, likelihood, published_day, exploited_day | source: {"advisory": {"advisory_id": "A1", "package": "libz", "ranges": [{"introduced": "1.0.0", "fixed": "1.2.0"}], "severity": 75, "likelihood": 120, "published_day": 3, "exploited_day": null}}
closed summary_fields: day, open_exposures, overdue, exploited_open, risk | source: {"day": 41, "open_exposures": 212, "overdue": 9, "exploited_open": 14, "risk": 187400}
closed upgrade_fields: deployment_id, package, version | source: "upgrades": [{"deployment_id": "d1", "package": "libz", "version": "1.2.0"}]
