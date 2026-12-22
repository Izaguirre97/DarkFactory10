# Stage 2 register of normative statements (auditor's own, from dfspec 2)

Stage 1's register (audit/stage-1/oracle/register.md) continues, with every package in its ecosystem. E = explicit, I = implied, O = open. Readings in force: S-1.40, S-1.44, S-1.57, S-1.71, S-1.80, A1-1, S-2.7 and S-2.31.

## Ecosystems
- E: an ecosystem is one of plain, wren, heron or crane; it is optional on a release, an advisory and each scan entry, with plain by default; any other value is 422.
- E: a package is (ecosystem, name); `libz` in wren and `libz` in crane have separate releases and advisories, and a deployment may run both.
- E: every record that names a package carries `ecosystem`: release, advisory, deployment packages, exposure and upgrade.
- E: a deployment's packages are ordered by (ecosystem, name) as strings.
- E: /exposures?ecosystem=X filters; any other value is 422. Reading S-2.7: an empty value stays open and unchecked.
- I: a scan listing the same name in two ecosystems is not a duplicate; the same (ecosystem, name) twice is 422.
- I: an ecosystem that is a number is 422. Reading S-2.45: null stays open and unchecked.

## Versions
- E: the version text of each ecosystem; the order of each ecosystem; text that is no version of its ecosystem, or longer than 64 characters, is 422 (release, range, scan).
- E: a range's bounds are in its advisory's ecosystem; introduced < fixed is in that order.
- E: the same version = neither older than the other. "Released" means the same version, so a release written another way is 409 already_released. A scan of a version written another way is a released version.
- E: records keep the text the request wrote: a release as released; ranges as published; packages and an exposure's version as the latest scan wrote them; an upgrade as the plan wrote it.
- I: a plan's upgrade names a release text (the starting policy: "as it was released").
- I: crane digit runs of at most 9 digits; leading zeros allowed; no revision = revision 0. heron: the release padded with zeros; at most 5 numbers; 1.0 = 1.0.0. wren: build metadata ignored in the order (1.0.0+a = 1.0.0+b = 1.0.0).
- Oracle: oracle/orders2.py, written from the specification, agrees with world_2.order on 1,527 versions (339,856 pairs, 0 disagreements), validity included.

## Plans
- E: the upgrades of one non-plain (ecosystem, package) to the same version share one slot across deployments; each plain upgrade takes a slot of its own; rules 3 and 4 count slots.
- I: two upgrades of one package to the same version written differently share the slot (it is the same version).
- I: rule 4 at slots: with a free slot, every closable exposure must be served; a closing upgrade that joins an existing group costs no slot and so is always available while any slot is free.

## Yanks
- E: POST /yanks (feed): `ecosystem` optional; `version` names a released version (the same version); the answer names the release as released; unknown is 409 unknown_release; a second yank is 409 already_yanked; it takes an Idempotency-Key.
- E: from the yank on, no plan upgrades to it; a scan may still report it.
- I: a yank of an unknown package is 409 unknown_release, not 404.
- R S-2.46: a yank version that is not a version of its ecosystem, or is over 64 characters, is 422 (the body check before the state).
- O: whether a yank on the day of an existing plan changes that plan: plans are fixed once made.

## Freezes
- E: POST /freezes (own team or ops): from ≥ day, until ≥ from; an unknown or foreign deployment is 404 (reading S-2.31: after stale_time, as the state needed); it takes an Idempotency-Key; 201 echo.
- E: frozen on every day in [from, until] of each freeze; no plan upgrade of it on such a day.
- I: freezes accumulate; none is removed.

## Upgrades (import)
- E: POST /_test/import also accepts a stage-1 export: every package becomes plain, the quarter continues, and completed responses repeat exactly (body as the stage-1 service gave it).
- O: whether the stage-1 answers are replayed in stage-1 form (no ecosystem field) or re-rendered: "repeated exactly as it was" means the stage-1 form.

## Dashboard
- E: GET /dashboard, no token, nothing from another host; the data-testids of the table; before open no summary-* or exposure-* is visible; the error is visible with a message and no fleet for a non-ops token; the five summary figures as plain decimal integers; the select with 5 options ("" and the four ecosystems); the first 50 exposures of /exposures in the chosen ecosystem, in order; package as "eco name"; version; due = fix_by; state exploited > overdue > open; refresh keeps the token and the filter.
- R S-2.7: the empty option sends no ecosystem parameter.
