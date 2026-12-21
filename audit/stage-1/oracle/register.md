# Stage 1 register of normative statements (auditor's own, from dfspec 1)

E = explicit, I = implied, O = open. Readings in force: S-1.40, S-1.44, S-1.57, S-1.71 and S-1.80 (Lead NOTE, STATUS.md 1835272), applied below where marked R.

## §1 invariants
- R1 E: what a deployment runs is its latest scan; nothing else (the plans included) changes it.
- R2 E: exposed iff it runs the advisory's package at a version inside one of its ranges.
- R3 E: plan upgrades: windowed deployment on the plan day (windows as of that day, §8), a package it runs, a released version strictly newer, ≤ slots upgrades, ≤ 1 per (deployment, package).
- R4 E: fewer than slots only when no further R3-allowed upgrade closes an open exposure. I: "closes" = target outside the advisory's ranges (§10); upgrades that close nothing are allowed while slots remain.
- R5 E: fix_by is fixed at opening; a change (§8) does not move it.
- I: an exposure that stays open across a scan to another version still inside the range keeps its opened_day; its `version` follows the scan.

## §2 delivery
- E: Dockerfile + RUN.md; image started with -e PORT; 2 vCPU, 3 GiB, healthy ≤ 60 s, 50 in flight, the data volume table, 1 s per request (10 s reset/import), no outbound network, disk kept.
- E: state survives a kill without shutdown; every response sent stays true (durable before answering).

## §3 days, versions, ranges, names
- E: every state-changing request carries day ≥ 0; day < the highest accepted is 409 stale_time and changes nothing; the highest rises only on 200/201.
- I: a request with day equal to the highest accepted is not stale.
- E: windows: d mod 7 ∈ windows.
- E: version grammar `(0|[1-9][0-9]{0,8})` ×3 joined by dots; anything else is 422; numeric comparison.
- E: range inside: (introduced null or v ≥ introduced) and (fixed null or v < fixed); both set ⇒ introduced < fixed (else 422, I).
- O: a range with both null (it covers every version): accepted.
- E: package name `^[a-z0-9][a-z0-9-]{0,63}$`; ids `^[A-Za-z0-9_.:-]{1,64}$`; ordering is by codepoint string comparison.

## §4 contract
- E: GET /health 200 when ready.
- E: error shape {"error":{"code","message"}}; malformed body, missing field, wrong type, out of range, unknown field (top level or nested) ⇒ 422 validation_failed; unknown path id ⇒ 404.
- E: check order: token (401), permission (403), path ids (404), body (422), repeated key (§12), stale_time (409), then state (409 / 404 of body ids, R S-1.44).
- E: reset replaces all state, 204; invalid body ⇒ 422 and nothing changes; ids and tokens unique, non-empty; criticality 1..5; windows non-empty, distinct, 0..6; deployment team listed; after a reset the day is 0 and nothing else remains.
- I: a reset with teams or deployments empty is valid.
- I: reset tokens must be unique across all roles (feed, scanner, ops and teams).

## §5 callers
- E: Bearer token on all but /health and /_test/; missing or unknown ⇒ 401; known but not allowed ⇒ 403; another team's deployment ⇒ 404 to a team.
- E (R S-1.40): POST /tokens body {token, day, exactly one of role ("feed"|"scanner") or team_id}; else 422; unknown team ⇒ 404 (after stale_time, R S-1.44); a token any caller holds or has held ⇒ 409 token_taken; the old token becomes unknown (401); the answer omits the token.
- O: a new token for ops itself is not offered (role is only feed or scanner).

## §6–§7 feed
- E: POST /releases 201 echo; a duplicate (package, version) ⇒ 409 already_released.
- E: POST /advisories: ranges 1..10, severity 0..100, likelihood 0..1000; the package need not exist; a known id ⇒ 409 already_exists; 201 with published_day = day, exploited_day null.
- E: exploited: 200 with exploited_day = day; already flagged ⇒ 409 already_exploited; GET /advisories/{id} is ops only.
- I: a publication opens exposures on every deployment whose latest scan runs an affected version, with opened_day = publication day.

## §8 deployments
- E: a scan replaces the package list; empty is allowed; a duplicate package ⇒ 422; an unreleased (package, version) ⇒ 409 unknown_release; 200 with the deployment.
- E: GET /deployments/{id}: team (own) or ops; packages in package order; last_scan_day null before a scan.
- O (R S-1.57): the order of windows is unchecked.
- E: changes: day plus at least one of criticality or windows; the new values apply from that day (record, weights, plans asked after it); open fix_by days do not move.
- O: a change with day equal to a plan day already made: the plan stays as it was.

## §9 exposures
- E: row fields; fix_by = opened + 7 / 30 / 90 / 180 for severity ≥ 90 / 70–89 / 40–69 / < 40; exploited once flagged; overdue when the highest accepted day > fix_by.
- E: GET /exposures: open only, ordered by (deployment_id, advisory_id); team sees its own, ops all; deployment_id filter (unknown or foreign ⇒ 404); limit 1..500, default 100; after = "<dep>/<adv>", strictly after; a malformed value ⇒ 422; has_more.
- O: an `after` whose ids do not exist is valid; the list continues after it.

## §10 plans
- E: slots 0..1000; one plan per day (409 already_planned); 201 {plan:{day,slots,upgrades}}; the plan changes nothing that runs.
- O (R S-1.71): the order of upgrades is unchecked.
- I: plans see the state as of the request (scans and changes of that day already accepted).

## §11 risk
- E: weight formula; exploited when exploited_day ≤ d; overdue factor when d > fix_by; criticality as of d.
- E: GET /summary (ops): day, open_exposures, overdue, exploited_open, risk at the highest accepted day.
- E (measure): the loss is the sum over days of the weights held after that day's plan is carried out.

## §12 retries
- E: Idempotency-Key 1..200 chars on the seven POSTs; missing or invalid ⇒ 422.
- E: keys scoped to the caller (they survive a new token); the same key and body ⇒ the first response (refusals included) and no change; the same key with another body or path ⇒ 409 idempotency_key_reuse; a repeat is recognised before stale_time and after a restart.
- R S-1.80: "the same body" means the same JSON value.
- R A1-1 (Lead, STATUS.md 667eb11): a 422 refusal of a known caller with a valid key is stored under that key (same body: the 422 again; another body or path: 409 idempotency_key_reuse). A 401 and a missing or invalid key are never stored. Whether 403 and 404 are stored is open and unchecked.
- O: the order of a repeated key relative to the body check: §4 puts the body (422) before the repeated key.

## §13 transfer
- E: export, then import (204) reproduces everything, the completed responses of §12 included; a foreign document ⇒ 422 and nothing changes.
