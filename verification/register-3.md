# Requirement register, stage 3

Written before reading the Builder's stage-3 code. One line per statement of verification/statements-3.md: the case
that tests it (stage-3/tests/test_stage3.py unless named otherwise, or a judging input in verification/stage-3/), and
the plausible wrong implementation the case catches. Registers 1 and 2 carry forward; the carried tests now expect
`via` in every exposure (S-3.11) and `requires` in every release record (S-3.2).

| id | case | wrong implementation caught |
|---|---|---|
| S-3.1 | TestRequires.test_record_and_default, test_count_limit | requires dropped, or refused on plain or wren releases |
| S-3.2 | TestRequires.test_record_and_default | requires omitted or null when absent; requires missing from the release answer |
| S-3.3 | TestRequires.test_range_in_ecosystem | a requirement range read in the plain grammar; null bounds refused; heron 2.0 / 2.0.0 accepted as introduced < fixed |
| S-3.4 | TestRequires.test_self_and_duplicate, test_unreleased_package_ok | own package or a package twice accepted; a requirement on a package with no release refused |
| S-3.5 | TestRequires.test_count_limit, test_fields_and_types | 11 entries accepted; a non-list, a non-object entry, a bad name, a bad range accepted; a refused release still recorded |
| S-3.6 | TestVia.test_version_text_same_version, TestPlans3.test_requirement_of_upgraded | holds tested on version text; range bounds inclusive at fixed |
| S-3.7 | TestPlans3.test_target_requires_unrun_never | an unrun required package counted as holding |
| S-3.8 | TestRequires.test_fields_and_types (reading: ecosystem in an entry is 422) | an ecosystem field in an entry accepted |
| S-3.9 | TestRequires.test_record_and_default (order and text kept); replay-3 | requires sorted or normalised; a repeat answering a different body |
| S-3.10 | TestVia.test_failing_requirement_still_edge | top-level decided by holding requirements only |
| S-3.11 | TestVia.test_self_top_level, test_chain_and_diamond | the package itself left out when top-level; direct parents given instead of top-level ones |
| S-3.12 | TestVia.test_chain_and_diamond, test_order_by_character, test_rootless_cycle | repeats in a diamond; discovery order; a cycle looping, crashing or naming its members |
| S-3.13 | TestVia.test_cross_ecosystem, test_unrun_middle | requirements followed across ecosystems by name; a path through an unrun package |
| S-3.14 | TestPlans3.test_requirement_of_upgraded, test_requirement_on_upgraded_blocks, test_worked_example | rule 3 without requirements; only requirements of the upgraded package checked, or only those on it |
| S-3.15 | TestPlans3.test_worked_example (slots 3), test_rule4_set_counts_remaining_slots | stage-2 rule 4 kept: a plan under slots that leaves a closable trio |
| S-3.16 | TestPlans3.test_worked_example | upgrades checked one at a time against the state before the plan (trio refused) |
| S-3.17 | TestPlans3.test_shared_slot_sets_wren, test_frozen_and_yanked_companions | sets counted one slot per upgrade in wren; a frozen deployment or a yanked companion used |
| S-3.18 | TestPlans3.test_worked_example | libz 2.0.0 taken; libz alone; an empty plan at slots 3 |
| S-3.19 | TestPlans3.test_old_breakage_not_blocking | every requirement of the deployment required to hold after the plan |
| S-3.20 | TestAsOf.test_validation, test_highest_only_accepted | as_of above the highest day accepted; -1, text, empty accepted; a refused request's day raising the bound |
| S-3.21 | TestAsOf.test_closed_and_reopened, test_same_day_last_scan, test_stale_refused_never_in_past | current exposures filtered by opened_day; a later request leaking into the past; a refused request applied |
| S-3.22 | TestAsOf.test_version_via_then, test_published_exploited_overdue_boundaries | today's version or via shown; exploited true for a later exploited_day; overdue at as_of == fix_by |
| S-3.23 | TestAsOf.test_summary_weights_then | today's criticality or exploitation used in risk; day not as_of |
| S-3.24 | TestAsOf.test_params_apply | limit, after, deployment_id, ecosystem or team scope ignored with as_of |
| S-3.25 | TestAsOf.test_deployment_as_of | today's windows or criticality; packages of a later scan; last_scan_day of a later scan; 0 for none |
| S-3.26 | TestAsOf.test_equal_highest_is_live, test_stale_refused_never_in_past | as_of == highest answering differently from the live read |
| S-3.27 | TestAsOf.test_deployment_as_of, test_params_apply | packages missing or last_scan_day absent before the first scan; another team's deployment shown in the past |
| S-3.28 | (reading: unchecked) | - |
| S-3.29 | TestAsOf.test_deployment_as_of (reading: GET /deployments/zz?as_of=x is 404) | as_of checked before the path id |
| S-3.31 | TestImport3.test_stage2_document | stage-2 document refused; ecosystems lost; the quarter restarted; repeats re-answered |
| S-3.32 | TestImport3.test_stage2_document | as_of below the document's day answered (from nothing) |
| S-3.33 | TestImport3.test_stage1_document_still_imports | stage-1 import dropped in stage 3 |
| S-3.34 | (reading: unchecked) | - |
| S-3.35 | TestImport3.test_own_export_keeps_history; continuity3 transfer | history lost by an export and import: as_of of an earlier day 422 or empty |
| S-3.36 | verification/stage-3/baseline_probe3.py (POLICY=baseline) | the oldest closing version taken although rule 3 forbids it; an exposure with no allowed version blocks the walk |
| S-3.37 | baseline_probe3.py | a single walk; no fallback set; a set with more upgrades than needed |
| S-3.38 | baseline_probe3.py (reading: oldest versions package by package among the fewest) | ties broken another way |
| S-3.39 | test_scale3.test_hard_search_requires_full_volume; dflimit 3 | as_of rebuilt from the start on each read (seconds at 180 days); plan search exponential in requires |
| S-3.40 | test_cross3.test_restart_new_elements; continuity3 kill and transfer | history or requires kept in memory only |
| S-3.41 | (open until read) | - |
| S-3.42 | TestRequires.test_fields_and_types | unknown fields in a requirement or its range accepted; a missing range read as null |
| S-3.43 | TestVia.test_via_change_keeps_exposure | a via change reopens the exposure (new opened_day, fix_by) |
| S-3.44 | TestPlans3.test_rule4_set_counts_remaining_slots, test_frozen_and_yanked_companions | rule 4 asking for a set that does not fit the remaining slots, or crosses deployments |
| S-3.45 | TestImport3.test_stage2_document | repeats of stage-2 releases gaining requires; via [] after the import |
| S-3.46 | (open until read; checks record no refused request of a higher day before an export) | - |
| S-3.47 | (open until read; baseline_probe3 accepts both) | - |

Oracle: kit3.check_plan3 checks rule 3 on each deployment's combined after-state and rule 4 by a complete search of the
sets of one deployment (branching on each violated requirement over the versions of both of its packages), so any plan
the specification allows passes and no other.

## Mutants of the reference (seats/verifier/tmp/ref/mut3.py), each caught by test_stage3
- via_parents (direct parents instead of top-level): test_chain_and_diamond, test_rootless_cycle
- rule3_off (requirements ignored in plans): 8 plan tests, the worked example among them
- no_sets (stage-2 rule 4, single upgrades only): 5 plan tests, the worked example among them
- asof_live (as_of ignored): 8 tests of reading the past and the stage-2 import
- asof_crit_now (today's criticality in the past): test_summary_weights_then, test_deployment_as_of
- no_limit10 (11 requires accepted): test_count_limit
- requires_hidden (requires left out when empty): test_record_and_default
- asof_bound_any (as_of above the highest day, or below an imported document's day): test_validation, test_highest_only_accepted, test_stage2_document
