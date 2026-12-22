# Statements stage 3
# One line per statement that is NEW in this stage (lines starting with # are comments):
#   S-3.k | explicit|implied|open | text (a quote or a faithful paraphrase of the specification)
# explicit = the specification says it. implied = it follows from it.
# open = the specification does not decide it: it needs a reading, and the reading names this id.
# k is a whole number from 1. Ids are unique and never reused.
# An amendment to an earlier stage is a new line whose text names the old id.
# Once the plan records "Defined:", this list only grows: never change or remove a line.
# Areas: write 'area: NAME' on a line of its own before the statements of each area. The areas are the
# specification's own headings plus what cuts across them (errors, access, repeats, concurrency, restart,
# what one stage hands to the next, interface, limits). Every statement sits under one. Checks are spread
# by area, not by number of cases: each area gets a normal case, a refusal, an edge and a state kept before
# any area is deepened, and the verdict reports the checks and the pass rate of each area of stages 1..3.
# Closed sets: where the specification fixes what the product may show or answer (the values of a field of an
# answer, the text of a cell, the options of a choice, a code, the fields of a record), one line per set, or
# 'closed: none'. What a request may carry is a limit or a statement, not a closed set:
#   closed NAME: V1, V2, ... | source: the words of the specification that close the set, as written there
# A closed set of an earlier stage is checked again in every later stage, on the states that stage adds: a
# value outside its set is a finding unless a sentence of the specification allows it.
# The verdict needs each closed set seen on the revision judged: dfdefine seen 3 NAME --with NEW,... -- CMD runs
# your command, takes each line it prints as a value the product showed, and compares.
# New elements: one line 'new NAME: WHAT IT IS' per operation, event, field, parameter or state this stage adds
# (or 'new: none | source: the words of the specification that show it'). The verdict crosses them with every area of the earlier stages: an earlier rule holds on the
# new elements too unless the specification changes it, and the earlier tests never ran on them: dfdefine cross 3
# open is also the kind of a point where two sentences of the specification meet and disagree: name both
# in the text, so the choice is recorded as a reading and not made in silence.
# The lines the verdict carries for all this: dfdefine table 3
# Stated limits are declared here too, one per line, each at the value the specification states; a later
# stage's list repeats only what changes (lines of stages 1..3 add up). The limit tool measures against them:
#   limit resource cpu: 1          limit resource memory: 512m   (what the product is given when judged)
#   limit time NAME: SECONDS       limit time NAME: SECONDS | METHOD PATH, ...   (each stated time; routes if it is theirs only)
#   limit bound NAME: COUNT | source: the words of the specification that state the count, as written there
#                                  (each stated count at its upper bound; "concurrent" is the requests in flight;
#                                   a count the specification does not state is not declared)
#   limits: none                   (the specification states no limit)
# Validate with: dfdefine check 3

area: requirements
new requires: the "requires" list of a release (package and range of a required package of the same ecosystem)
S-3.1 | explicit | A release (POST /releases) may carry "requires": a list of up to 10 requirements, each {"package", "range"} naming another package of the same ecosystem and a range of its versions.
S-3.2 | explicit | A release without requires requires nothing; the release record always shows requires, [] when there is none.
S-3.3 | explicit | A requirement's range is as in §3 (introduced and fixed, either may be null), in the ecosystem's order ("Versions"); its bounds are versions of the release's ecosystem.
S-3.4 | explicit | A requirement names a package other than the release's own, at most once per release; the package it names need not have a release yet.
S-3.5 | implied | requires that is not a list, has more than 10 entries, an entry that is not {"package","range"} with a valid package name and range, names the release's own package, names a package twice, or a range whose introduced is not older than its fixed: 422 validation_failed, and nothing is released.
S-3.6 | explicit | A package requires another on a deployment when the release of the version the deployment runs lists it; the requirement holds when the deployment runs the required package at a version inside the requirement's range (introduced at or older, fixed newer, in the ecosystem's order).
S-3.7 | implied | A requirement on a package the deployment does not run does not hold.
S-3.8 | open | A requirement entry carrying "ecosystem" (equal to the release's, or another): accepted or 422 validation_failed. The text says each names a package "of the same ecosystem"; it shows no ecosystem field in an entry.
S-3.9 | implied | A release with requires is answered with the requires as given (ranges as written, in the order given); a repeat of it with the same Idempotency-Key answers the same.

S-3.41 | open | "requires": null on a release: the same as absent (201, requires []) or a wrong type (422 validation_failed). The text says only "A release without requires requires nothing".
S-3.42 | implied | A field other than package and range in a requirement, or other than introduced and fixed in its range, or a missing package or range, is 422 validation_failed (§4, unknown or missing field); the release record keeps requires in the order given with each bound as written.
area: top-level packages
new via: the "via" field of every exposure (top-level packages that reach the exposure's package)
S-3.10 | explicit | A package a deployment runs is top-level when no other package the deployment runs requires it (whether or not the requirement holds).
S-3.11 | explicit | Every exposure gains "via": the top-level packages from which the exposure's package can be reached by following requirements between packages the deployment runs, including the package itself when it is top-level.
S-3.12 | explicit | via names each by package name, in package order (as a string), without repeats; it is [] when no top-level package reaches it (as in a cycle of requirements with nothing above it).
S-3.13 | implied | Requirements follow within one ecosystem only: a wren app requiring libz reaches wren libz, never crane libz on the same deployment; via follows what the deployment's latest scan reports it runs.

S-3.43 | implied | A change of via (a later scan adds or drops a requiring package) neither opens nor closes the exposure: its opened_day and fix_by stay.
area: plans
new requirement_sets: plans keep requirements: a deployment's upgrades are carried out together and every requirement of or on an upgraded package holds after
S-3.14 | explicit | Rule 3 gains: after a deployment's upgrades in a plan are carried out together, every requirement of an upgraded package holds, and so does every requirement on an upgraded package (of a package the deployment runs whose release lists the upgraded package).
S-3.15 | explicit | Rule 4 is replaced: a plan's upgrades take fewer than slots slots only when no set of upgrades of one deployment, which rule 3 allows to be added to the plan together, would close an open exposure.
S-3.16 | explicit | A deployment's upgrades on one day are carried out at the same time.
S-3.17 | implied | Rule 3's other parts still hold with requirements: slots counted as in Plans of stage 2 (shared slots for wren, heron, crane), at most one upgrade per deployment and package, a released newer not yanked version, no upgrade of a frozen deployment, only on the deployment's windows.
S-3.18 | explicit | The example: libz, api, worker at 1.0.0; both require libz below 1.1.0; an advisory covers libz below 1.1.0; api 2.0.0 requires libz >= 1.1.0, worker 2.0.0 requires libz in [1.1.0, 2.0.0); with a window and three slots, api 2.0.0, worker 2.0.0 and libz 1.1.0 together close the exposure, so a plan taking fewer than three slots must close it; libz 2.0.0 would break the worker; with two slots no set fits and the exposure may stay open.
S-3.19 | implied | Requirements that do not involve an upgraded package are not constrained: a requirement that already fails before the plan and touches no upgraded package does not stop the plan.

S-3.44 | implied | Rule 4's set is counted on top of the plan: one upgrade per deployment and package across the plan and the set, the slots of the set added to the plan's within slots (shared slots counted as in stage 2), on a window of a deployment not frozen that day, targets released, newer and not yanked; a set may hold upgrades that close nothing; sets across deployments are never required.
area: reading the past
new as_of: the as_of query parameter of GET /exposures and GET /summary
new deployment_as_of: the as_of query parameter of GET /deployments/{deployment_id}
S-3.20 | explicit | GET /exposures and GET /summary accept as_of: a day, an integer from 0 to the highest accepted day; anything else is 422 validation_failed, checked after limit and after.
S-3.21 | explicit | With as_of the response shows the fleet as it stood at the end of that day, after every request whose day was at most as_of, and nothing later.
S-3.22 | explicit | With as_of, the exposures are those open at the end of that day, with the version and via they had then; exploited is whether the advisory's exploited_day is at most as_of; overdue whether as_of is greater than fix_by.
S-3.23 | explicit | With as_of, the summary's day is as_of, and its counts and risk are worked out from those exposures with weights on that day (§11).
S-3.24 | explicit | Every other query parameter of GET /exposures (deployment_id, limit, after, ecosystem) applies with as_of as without it.
S-3.25 | explicit | GET /deployments/{deployment_id} accepts as_of with the same rule and shows the deployment at the end of that day: the criticality and windows it had then, what its latest scan up to that day reported, that scan's day as last_scan_day (null when none).
S-3.26 | implied | With as_of equal to the highest accepted day the answer is the same as without as_of; requests refused (any 4xx) never enter the past; a request of an earlier day than the highest is stale and never changes the past.
S-3.27 | implied | A deployment with no scan up to as_of shows packages [] and last_scan_day null; access to GET /deployments/{id}?as_of and to GET /exposures?as_of is as without as_of (a team sees its own only, 404 for another's).
S-3.28 | open | as_of written as text that is an integer in another form ("07", "+7", "7.0", " 7"): "an integer from 0 to the highest accepted day" read as the decimal form only (422 for the others) or any integer form. Checks send only plain decimals and clearly non-integer text unless read.
S-3.29 | open | Precedence of an invalid as_of against an unknown or another team's deployment: GET /exposures?deployment_id=zz&as_of=x and GET /deployments/zz?as_of=x: 404 not_found (ids first, as in §?) or 422 validation_failed. The text orders as_of only after limit and after.

area: upgrades
new stage2_import: POST /_test/import of a document exported by the stage-2 service
S-3.31 | explicit | POST /_test/import also accepts a document exported by the stage-2 service: its releases require nothing, every package keeps its ecosystem, the quarter continues from where the export left it, and a response completed before the export is repeated exactly as it was.
S-3.32 | explicit | After a stage-2 import, as_of must also be at least the highest day the document records; earlier is 422 validation_failed.
S-3.33 | implied | A stage-1 document still imports (stage 2 continues to apply), as in stage 2 with every package in plain and requiring nothing.
S-3.34 | open | After the import of a stage-1 document, as_of earlier than the highest day the document records: 422 as after a stage-2 import, or answered from the history the document carries. The text states the bound for a stage-2 document only.
S-3.35 | implied | After an import of a document this stage-3 service exported, as_of reads every earlier day as the exporting service would (§13: after an import the service behaves as the exporting one would have).

S-3.45 | implied | After a stage-2 import, a repeat of a release completed before the export answers exactly as it was (without requires), and every package of an imported deployment is top-level: each exposure's via is [its package].
S-3.46 | open | "the highest day the document records": the highest accepted day of the exporting service, or any day the document holds (the day of a refused request recorded in a stored answer may be higher). Read as the highest accepted day unless read otherwise; checks send no refused request of a higher day before an export.
area: starting policy
S-3.36 | explicit | The policy of §14 applies with one change: an upgrade is added only when rule 3 allows it to be added to the plan; the version it moves to is the oldest that closes the exposure and that rule 3 allows; an exposure no such version closes is passed over.
S-3.37 | explicit | When a walk adds an upgrade, walk the list again; when a walk adds nothing, take the first exposure on the list that a set of upgrades of its deployment, which rule 3 allows together, would close; add such a set with the fewest upgrades and walk again; stop when there is none.
S-3.38 | open | The starting policy's set with the fewest upgrades when several sets tie (which versions, which packages); and whether the set's versions are the oldest. The text names only the fewest upgrades.

S-3.47 | open | Where the walk starts again after an upgrade is added: at the end of the list (stage 2: the walk goes on to the end of the list) and then from the top, or at the top at once. The two can give different plans; baseline checks accept either unless read.
area: limits
limit bound requires: 10 | source: a list of up to 10 requirements
S-3.39 | implied | Every stated count at its upper bound together, each release with 10 requires, keeps every request within the 1 s limit, as_of reads of any day included, and an import within its limit.

area: restart
S-3.40 | implied | requires, via and the past read by as_of survive a kill and a start and an export and import: every answer sent stays true after (S-1.13), as_of of every earlier day included.

closed exposure_fields_3: deployment_id, advisory_id, ecosystem, package, version, via, opened_day, fix_by, exploited, overdue | source: Every exposure gains `via`
closed exposure_fields: deployment_id, advisory_id, ecosystem, package, version, via, opened_day, fix_by, exploited, overdue | source: Every exposure gains `via`
closed exposure_fields_2: deployment_id, advisory_id, ecosystem, package, version, via, opened_day, fix_by, exploited, overdue | source: Every exposure gains `via`
closed requirement_fields: package, range | source: "requires": [{"package": "libz", "range": {"introduced": "1.2.0", "fixed": "2.0.0"}}]
