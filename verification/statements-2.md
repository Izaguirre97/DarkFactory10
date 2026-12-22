# Statements stage 2
# One line per statement that is NEW in this stage (lines starting with # are comments):
#   S-2.k | explicit|implied|open | text (a quote or a faithful paraphrase of the specification)
# explicit = the specification says it. implied = it follows from it.
# open = the specification does not decide it: it needs a reading, and the reading names this id.
# k is a whole number from 1. Ids are unique and never reused.
# An amendment to an earlier stage is a new line whose text names the old id.
# Once the plan records "Defined:", this list only grows: never change or remove a line.
# Areas: write 'area: NAME' on a line of its own before the statements of each area. The areas are the
# specification's own headings plus what cuts across them (errors, access, repeats, concurrency, restart,
# what one stage hands to the next, interface, limits). Every statement sits under one. Checks are spread
# by area, not by number of cases: each area gets a normal case, a refusal, an edge and a state kept before
# any area is deepened, and the verdict reports the checks and the pass rate of each area of stages 1..2.
# Closed sets: where the specification fixes what the product may show or answer (the values of a field of an
# answer, the text of a cell, the options of a choice, a code, the fields of a record), one line per set, or
# 'closed: none'. What a request may carry is a limit or a statement, not a closed set:
#   closed NAME: V1, V2, ... | source: the words of the specification that close the set, as written there
# A closed set of an earlier stage is checked again in every later stage, on the states that stage adds: a
# value outside its set is a finding unless a sentence of the specification allows it.
# The verdict needs each closed set seen on the revision judged: dfdefine seen 2 NAME --with NEW,... -- CMD runs
# your command, takes each line it prints as a value the product showed, and compares.
# New elements: one line 'new NAME: WHAT IT IS' per operation, event, field, parameter or state this stage adds
# (or 'new: none | source: the words of the specification that show it'). The verdict crosses them with every area of the earlier stages: an earlier rule holds on the
# new elements too unless the specification changes it, and the earlier tests never ran on them: dfdefine cross 2
# open is also the kind of a point where two sentences of the specification meet and disagree: name both
# in the text, so the choice is recorded as a reading and not made in silence.
# The lines the verdict carries for all this: dfdefine table 2
# Stated limits are declared here too, one per line, each at the value the specification states; a later
# stage's list repeats only what changes (lines of stages 1..2 add up). The limit tool measures against them:
#   limit resource cpu: 1          limit resource memory: 512m   (what the product is given when judged)
#   limit time NAME: SECONDS       limit time NAME: SECONDS | METHOD PATH, ...   (each stated time; routes if it is theirs only)
#   limit bound NAME: COUNT | source: the words of the specification that state the count, as written there
#                                  (each stated count at its upper bound; "concurrent" is the requests in flight;
#                                   a count the specification does not state is not declared)
#   limits: none                   (the specification states no limit)
# Validate with: dfdefine check 2

area: ecosystems
new ecosystem: the "ecosystem" field (plain, wren, heron, crane) of releases, advisories, scan entries and every record that names a package
new exposures_ecosystem_param: the optional "ecosystem" query parameter of GET /exposures
S-2.1 | explicit | Every package belongs to an ecosystem plain, wren, heron or crane; a package is its ecosystem and its name together: libz in wren and libz in crane are two packages, each with its own releases and advisories; a deployment may run both.
S-2.2 | explicit | A release, an advisory and each entry of a scan's packages may carry "ecosystem"; without it the package is in plain; any other value is 422 validation_failed.
S-2.3 | explicit | Wherever §1-§14 speak of a package they mean a package in its ecosystem (exposures, plans, duplicate package in a scan, already_released, unknown_release).
S-2.4 | explicit | Every record that names a package carries its ecosystem beside it: release, advisory, deployment packages, exposure, plan upgrades (also for plain).
S-2.5 | explicit | A deployment's packages are in order of ecosystem name, then package name, each compared as a string.
S-2.6 | explicit | GET /exposures takes an optional ecosystem: only the exposures of packages in that ecosystem; any other value is 422 validation_failed.
S-2.7 | open | GET /exposures?ecosystem= with the empty string: "any other value" (422) or no filter (the dashboard's empty option means every ecosystem). Read: 422 is allowed and so is no filter; checks send no empty value.

area: versions
new wren_order: wren version text and order
new heron_order: heron version text and order
new crane_order: crane version text and order
S-2.8 | explicit | Where a version is expected (release, range, scan, yank), text that is not a version of the package's ecosystem, or is longer than 64 characters, is 422 validation_failed; a range's bounds are in its advisory's ecosystem.
S-2.9 | explicit | Two versions are the same version when neither is older than the other, even when written differently; every rule that compares versions uses this order, and every rule about a released version means the same version, not the same text.
S-2.10 | implied | Releasing a version that is the same version as an existing release of the package (written differently) is 409 already_released; a scan of a different writing of a released version is accepted (not unknown_release).
S-2.11 | explicit | Records keep a version as the request that gave it wrote it: a release as released, ranges as published, deployment packages and an exposure's version as the latest scan wrote them, an upgrade as the plan wrote it.
S-2.12 | explicit | A number is a non-negative decimal integer of at most 9 digits with no leading zero (0 allowed); plain versions are as §3.
S-2.13 | explicit | wren: MAJOR.MINOR.PATCH (numbers), optionally "-" and a pre-release, optionally "+" and build metadata; each is one or more dot-separated identifiers of [0-9A-Za-z-]; a pre-release identifier of only digits is numeric and must be a number.
S-2.14 | explicit | wren order: MAJOR.MINOR.PATCH as plain; a version without a pre-release is newer than one with; pre-releases compare identifier by identifier from the left at the first pair that differs: numeric as numbers, alphanumeric as strings, and a numeric identifier is newer than an alphanumeric one; a pre-release equal to the first identifiers of a longer one is older; build metadata is ignored.
S-2.15 | explicit | heron: optional epoch (number) and "!", a release of one to five numbers separated by dots, at most one suffix: a, b or rc followed by a number, or .post or .dev followed by a number; nothing else may follow.
S-2.16 | explicit | heron order: epoch as number; release component by component with the shorter padded with zeros; suffix .dev < a < b < rc < none < .post; same kind by number.
S-2.17 | explicit | crane: optional epoch (number) and ":", an upstream part starting with a digit, optionally "-" and a revision; upstream and revision are one or more of [0-9A-Za-z.+~]; digit runs at most 9 digits and may have leading zeros; no revision means revision 0.
S-2.18 | explicit | crane order: epoch, then upstream, then revision; parts split into alternating non-digit and digit runs; digit runs as numbers (empty is 0); non-digit runs character by character with ~ older than the end of a run, older than any letter, letters older than ".", older than "+"; letters compare as strings.
S-2.19 | implied | A range whose introduced is not older than its fixed in the ecosystem's order (equal versions written differently included) is 422 validation_failed.

area: plans
new shared_slot: upgrades of one wren, heron or crane package to the same version take one slot together
S-2.20 | explicit | In a plan, the upgrades of one wren, heron or crane package to the same version take one slot together, on however many deployments; each upgrade of a plain package takes a slot of its own.
S-2.21 | explicit | Rule 3: a plan's upgrades take at most slots slots, with at most one upgrade per deployment and package.
S-2.22 | explicit | Rule 4: a plan's upgrades take fewer than slots slots only when no further upgrade allowed by rule 3 would close an open exposure.
S-2.23 | implied | Two upgrades of one package to versions that are the same version but written differently count as one slot (same version, not the same text).
S-2.24 | explicit | The starting policy (base mode): §14 with ecosystems, slots counted as in Plans, no frozen deployment, no yanked release; the version moved to is the oldest that closes the exposure and leaves the plan within slots; an exposure no such version closes is passed over and the walk goes on; the upgrade names the release as it was released.

area: yanks
new yanks: POST /yanks (feed) and the yanked state of a release
S-2.25 | explicit | POST /yanks (feed) {"ecosystem"?, "package", "version", "day"} returns 200 {"yank": {"ecosystem", "package", "version" (the release as it was released), "day"}}.
S-2.26 | explicit | A yank of a version not released is 409 unknown_release; of a release already yanked is 409 already_yanked; a yank takes an Idempotency-Key as in §12.
S-2.27 | explicit | From the yank on, no plan upgrades to the yanked release: rule 3 allows only released versions that are not yanked (rule 4 likewise counts only those); a scan may still report a yanked release.

S-2.45 | open | An "ecosystem": null on a release, advisory or scan entry: "Without it, the package is in plain" (null as absent) or "Any other value is 422 validation_failed". Proposed: unchecked, checks send no null.
S-2.46 | open | POST /yanks with a version text that is not a version of its ecosystem, or longer than 64 characters: "Where a version is expected (a release, a range, a scan)" names no yank, against "version names a released version" (409 unknown_release). Proposed: 422 validation_failed (a version is expected; the body check comes first, §4).

area: freezes
new freezes: POST /freezes (team own, ops) and the frozen state of a deployment on a day
S-2.28 | explicit | POST /freezes (team for its own deployments, ops) {"deployment_id", "from", "until", "day"} returns 201 {"freeze": {"deployment_id", "from", "until", "day"}}; from is a day at least day, until a day at least from; otherwise 422.
S-2.29 | explicit | An unknown deployment, or another team's to a team, is 404 not_found; feed and scanner are 403; a freeze takes an Idempotency-Key as in §12.
S-2.30 | explicit | A deployment is frozen on every day from from to until of each of its freezes; on a day it is frozen a plan has no upgrade of it, whatever its windows.
S-2.31 | open | Precedence of the freeze's unknown deployment (404, named in the body) against stale_time: a body check (before stale_time) or the state the request needs (after it), as S-1.44.

area: stage-1 upgrade
new stage1_import: POST /_test/import of a document exported by the stage-1 service
S-2.32 | explicit | POST /_test/import also accepts a document exported by the stage-1 service; every package in it is in plain, and the quarter continues from where the export left it.
S-2.33 | explicit | A response completed before the export is repeated exactly as it was (status and body, as the stage-1 service sent it).
S-2.34 | implied | After a stage-1 import the records name the packages with ecosystem plain (S-2.4), the highest accepted day, tokens, plans and keys are those of the export.

area: interface
new dashboard: GET /dashboard, the operations page and its data-testid elements
S-2.35 | explicit | GET /dashboard serves a page for the operations team, needs no token, is served by the service itself and loads nothing from any other host.
S-2.36 | explicit | The page exposes dashboard-token (text input), dashboard-open (button: reads the fleet with the token and shows it) and dashboard-refresh (reads the fleet again, keeping the token and the ecosystem filter).
S-2.37 | explicit | dashboard-error is visible, with a message, when the token is not the ops token, and no part of the fleet is shown with it; absent or hidden otherwise.
S-2.38 | explicit | summary-day, summary-open-exposures, summary-overdue, summary-exploited-open and summary-risk show the five fields of GET /summary, each as a plain decimal integer.
S-2.39 | explicit | exposures-ecosystem is a select with five options of values "" and the four ecosystems; choosing one shows the matching exposures.
S-2.40 | explicit | The exposures container's children are the exposure rows: the first 50 exposures of GET /exposures in the chosen ecosystem, in that order; each row is exposure-{deployment_id}/{advisory_id}.
S-2.41 | explicit | A row's -package is the ecosystem and package as "heron libz"; -version the exposure's version; -due its fix_by as a plain decimal integer; -state "exploited" when exploited, else "overdue" when overdue, else "open".
S-2.42 | explicit | Before dashboard-open succeeds, no summary-* or exposure-* element is visible.

area: repeats
S-2.43 | implied | §12 holds for POST /yanks and POST /freezes as for the stage-1 writes: repeats return the first answer, other body or path is idempotency_key_reuse, kept across restart and import.

area: restart
S-2.44 | implied | Yanks, freezes and ecosystems survive a restart without warning and an export/import (S-1.13, S-1.81).

closed error_codes_2: validation_failed, not_found, unauthenticated, forbidden, stale_time, token_taken, already_released, already_exists, already_exploited, unknown_release, already_planned, idempotency_key_reuse, already_yanked | source: a release already yanked is `409 already_yanked`
closed ecosystems: plain, wren, heron, crane | source: Every package belongs to an **ecosystem**: `plain`, `wren`, `heron` or `crane`
closed exposure_fields_2: deployment_id, advisory_id, ecosystem, package, version, opened_day, fix_by, exploited, overdue | source: {"deployment_id": "d1", "advisory_id": "A1", "ecosystem": "heron", "package": "libz", ...}
closed package_entry_fields: ecosystem, package, version | source: "packages": [{"ecosystem": "heron", "package": "libz", "version": "1.9"}]
closed upgrade_fields_2: deployment_id, ecosystem, package, version | source: "upgrades": [{"deployment_id": "d1", "ecosystem": "heron", "package": "libz", "version": "2.0"}]
closed exposure_row_state: exploited, overdue, open | source: `exploited` when the exposure is exploited, else `overdue` when it is overdue, else `open`
closed ecosystem_options: (empty), plain, wren, heron, crane | source: `select` with five options, whose values are the empty string (every ecosystem) and the four ecosystems
closed error_codes: validation_failed, not_found, unauthenticated, forbidden, stale_time, token_taken, already_released, already_exists, already_exploited, unknown_release, already_planned, idempotency_key_reuse, already_yanked | source: a release already yanked is `409 already_yanked`
closed exposure_fields: deployment_id, advisory_id, ecosystem, package, version, opened_day, fix_by, exploited, overdue | source: Every record that names a package carries its ecosystem beside it
closed advisory_fields: advisory_id, ecosystem, package, ranges, severity, likelihood, published_day, exploited_day | source: Every record that names a package carries its ecosystem beside it
closed upgrade_fields: deployment_id, ecosystem, package, version | source: Every record that names a package carries its ecosystem beside it
