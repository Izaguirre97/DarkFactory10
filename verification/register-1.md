# Requirement register, stage 1

Written before any product code of stage 1 was read. Each line: statement | case | wrong implementation it catches.
Tests live in stage-1/tests (kit.py is the client and oracle). "verdict:" marks a check run at judging time
on the served revision (dfserve, dflimit, dfreplay, dfmutate, dfencode, dfload), not in the battery.

| Statement | Case | Wrong implementation caught |
|---|---|---|
| S-1.1 | test_record_and_scan_replace; test_plan_answer_one_per_day (packages unchanged after plan) | a plan or a change that edits what a deployment runs |
| S-1.2 | test_range_bounds; test_numeric_compare; test_hard_search_full_volume (oracle of every exposure) | exposure by package only, or by any version |
| S-1.3 | test_windows_packages_newer; test_changed_windows_used_by_plan; scale plan oracle | windows ignored, d mod 7 wrong, upgrades of packages not run, older or unreleased versions |
| S-1.4 | test_slots_bound_and_one_per_package; scale oracle | more than slots; two upgrades for one deployment and package (one per advisory) |
| S-1.5 | test_no_fix_beside_fix_k1/k10/k100; test_hard_search_full_volume; test_bounds_all_at_once | unfixable exposures counted against slots; stopping at the first unfixable; ranking that skips fixable ones |
| S-1.6 | test_changes (fix_by unchanged); test_version_move_inside_keeps_exposure | fix_by recomputed on a change or a version move |
| S-1.7 | test_overdue_and_summary (exact risk); scale summary oracle | float arithmetic, rounding of risk |
| S-1.8, S-1.9 | verdict: dfserve of the checkout builds the Dockerfile and serves on PORT | hard-coded port, manual setup |
| S-1.10 | verdict: dflimit start time | slow start |
| S-1.11, S-1.12 | test_bounds_all_at_once; test_hard_search_full_volume (every answer < 1 s); verdict: dflimit, dfload sweep | plan or listing quadratic in the data volume; global lock that stalls 50 in flight |
| S-1.13, S-1.14 | verdict: kill -9 midway through a scenario (dfserve --kill / --start), every later answer as the uninterrupted run; repeat of a key after restart | in-memory state; keys not persisted; unsynced writes |
| S-1.15 | test_day_validation | negative, string, float, boolean day accepted |
| S-1.16 | (no clock observable beyond S-1.17/S-1.18) | – |
| S-1.17 | test_stale_time_and_rise; test_body_before_key_reuse_and_stale | equal day refused; stale accepted; stale that changes state |
| S-1.18 | test_stale_time_and_rise | refusals (409/422) raise the highest day |
| S-1.19 | test_windows_packages_newer (day 10, 13, 18) | d mod 7 replaced by d or d mod 6 |
| S-1.20 | test_version_syntax | leading zeros, 10 digits, suffixes, whitespace, non-ASCII digits accepted |
| S-1.21 | test_numeric_compare | string comparison of versions |
| S-1.22 | test_range_bounds | inclusive fixed / exclusive introduced; null bounds mishandled |
| S-1.23 | test_range_validation; test_numeric_compare (1.9.0 < 1.10.0 accepted) | equal bounds accepted; string comparison refusing a valid range |
| S-1.24 | test_package_and_id_syntax; test_range_validation | upper case packages, 65-char ids, slash in ids |
| S-1.25 | test_order_and_pages (D10 < D9, B < a, - . : _) | natural or case-insensitive sort |
| S-1.26 | test_health_200 | – |
| S-1.27 | test_error_shape; err() in every refusal | error without message, other envelope |
| S-1.28, S-1.29 | test_range_validation; test_scan_refusals; test_reset_invalid_changes_nothing; test_changes; test_token_refusals; test_plan_answer_one_per_day | unknown fields ignored, wrong types coerced |
| S-1.30 | test_unknown_path_ids | 403/422 for unknown path ids |
| S-1.31 | test_token_before_body_and_path; test_body_before_key_reuse_and_stale; test_token_unknown_team_after_stale | body checked before auth; stale before key reuse; state before stale |
| S-1.32, S-1.33 | test_reset_invalid_changes_nothing | partial reset on invalid body; duplicate tokens across roles accepted |
| S-1.34, S-1.35 | test_reset_clears_state | keys or releases survive a reset |
| S-1.36 | test_401 | missing Bearer accepted; Basic accepted |
| S-1.37 | test_403_per_caller | ops may publish; feed may read; team may plan |
| S-1.38 | test_team_reads_own_only | 403 for another team's deployment |
| S-1.39 | test_team_token | token echoed; status 201 |
| S-1.40 | test_role_token (reading S-1.40) | role rotation unsupported; token echoed |
| S-1.41 | test_token_refusals | both role and team accepted; role ops accepted |
| S-1.42 | test_token_refusals | only current tokens checked for reuse; other callers' tokens not checked |
| S-1.43 | test_team_token; test_role_token | old token still valid |
| S-1.44 | test_token_unknown_team_after_stale (reading S-1.44) | – |
| S-1.45, S-1.46 | test_release | 200 instead of 201; duplicate release accepted |
| S-1.47, S-1.48, S-1.50 | test_advisory | release required; published_day missing |
| S-1.49 | test_exploited | second flag accepted; exploited not shown on exposures |
| S-1.51, S-1.53 | test_record_and_scan_replace | scans merged instead of replaced; package order by insertion |
| S-1.52 | test_scan_refusals | duplicate package accepted; unknown release accepted |
| S-1.54, S-1.55, S-1.56 | test_changes; test_changed_windows_used_by_plan | empty change accepted; risk with old criticality |
| S-1.57 | windows compared as a set (reading S-1.57) | – |
| S-1.58 | test_open_by_scan_and_publication | opened_day of a publication taken from an earlier scan |
| S-1.59 | test_reopen_is_new | reopened exposure keeps old opened_day |
| S-1.60 | test_version_move_inside_keeps_exposure | a move inside the ranges reopens |
| S-1.61, S-1.62 | test_fix_by_bands; test_open_by_scan_and_publication | off-by-one at 90/70/40 |
| S-1.63 | test_overdue_and_summary; test_exploited | overdue at day == fix_by |
| S-1.64, S-1.65 | test_order_and_pages; scale all_exposures pages | has_more wrong at exact page; after inclusive |
| S-1.66 | test_list_refusals; test_team_reads_own_only | limit 0/501 accepted |
| S-1.67, S-1.68, S-1.70 | test_plan_answer_one_per_day; test_concurrent_repeats_and_races | two plans for one day; slots 1001 |
| S-1.69 | test_numeric_compare; test_no_closing_version_is_not_needed | closing judged by fixed field only |
| S-1.71 | upgrades compared as a set (reading S-1.71) | – |
| S-1.72, S-1.73 | test_overdue_and_summary; test_changes; scale summary oracle | factors missing; exploited_day > d counted |
| S-1.74 | verdict: quality (AUDIT, dfquality --clamp) | – |
| S-1.75 | test_key_header | 201-char key accepted; missing key accepted |
| S-1.76 | test_role_token (keys kept across a new token); test_key_reuse (per caller) | keys scoped to tokens; global key space |
| S-1.77, S-1.79 | test_repeat_success_changes_nothing; test_repeat_refusal_is_kept; verdict: dfreplay | refusals not stored; repeat re-executed |
| S-1.78 | test_key_reuse | other body or path replayed |
| S-1.80 | byte-identical repeats only (reading S-1.80) | – |
| S-1.81, S-1.82 | test_export_import_roundtrip | keys, tokens or highest day lost in export |
| S-1.83 | test_import_foreign_document; verdict: dfmutate of a genuine export | foreign or altered documents accepted |
| S-1.84 | test_concurrent_repeats_and_races; test_bounds_all_at_once (50 in flight) | races making two releases or two plans |
