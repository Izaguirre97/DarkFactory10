# Requirement register, stage 2

Written before reading the Builder's stage-2 code. One line per statement of verification/statements-2.md:
the case that tests it (stage-2/tests, or a judging input in verification/stage-2/), and the plausible wrong
implementation the case catches. The stage-1 register (register-1.md) carries forward; the carried tests
now expect `"ecosystem": "plain"` in every record that names a package (S-2.4).

| id | case | wrong implementation caught |
|---|---|---|
| S-2.1 | test_stage2.TestEcosystems.test_same_name_two_ecosystems | a package keyed by name only: the second ecosystem's release is already_released, or an advisory of crane libz opens an exposure on wren libz |
| S-2.2 | TestEcosystems.test_default_and_invalid_ecosystem | missing ecosystem not defaulted to plain; "Plain", "", null, 1, "npm" accepted on release, advisory or scan entry |
| S-2.3 | TestEcosystems.test_same_name_two_ecosystems (duplicate entry, unknown_release per ecosystem) | duplicate-package check by name only (refuses wren libz + crane libz in one scan, or accepts two crane libz) |
| S-2.4 | TestEcosystems.test_records_carry_ecosystem; carried shape tests | ecosystem dropped from one record kind (exposure, upgrade, deployment packages) or only shown when not plain |
| S-2.5 | TestEcosystems.test_packages_order | packages sorted by name only, or by name then ecosystem |
| S-2.6 | TestEcosystems.test_exposures_filter | filter ignored, filter applied after paging, invalid value accepted |
| S-2.7 | (open, reading: unchecked; no check sends an empty value) | - |
| S-2.8 | TestVersions.test_syntax_per_ecosystem, test_length_limit, test_range_bounds_in_advisory_ecosystem | a version checked with the plain grammar or a union grammar; 65-character version accepted, 64 refused |
| S-2.9 | TestVersions.test_same_version_written_differently | rules compare text: 2.0 and 2.0.0 (heron) both released |
| S-2.10 | TestVersions.test_same_version_written_differently | scan of 2.0.0 refused unknown_release after 2.0 was released |
| S-2.11 | TestVersions.test_records_keep_text | records normalise text (heron 2.0.0 shown as 2.0, crane 1.00 shown as 1.0) |
| S-2.12 | TestVersions.test_syntax_per_ecosystem (leading zero, 10 digits) | numbers with leading zeros or 10 digits accepted |
| S-2.13 | TestVersions.test_syntax_per_ecosystem (wren) | numeric pre-release with leading zero accepted, empty identifiers accepted, "_" accepted |
| S-2.14 | TestVersions.test_wren_order | semver order (numeric older than alphanumeric), build metadata compared, longer pre-release older |
| S-2.15 | TestVersions.test_syntax_per_ecosystem (heron) | six release numbers, two suffixes, "rc" without number, ".rc1" accepted |
| S-2.16 | TestVersions.test_heron_order | no zero padding (2.0 older than 2.0.0), wrong suffix order (.post before none, .dev after a) |
| S-2.17 | TestVersions.test_syntax_per_ecosystem (crane) | upstream starting with a letter, empty revision, epoch with leading zero, two hyphens accepted |
| S-2.18 | TestVersions.test_crane_order | plain string compare, "~" not older than the end, letters after ".", digit runs as strings |
| S-2.19 | TestVersions.test_wren_order / heron / crane (reversed and equal ranges are 422) | range check by text: introduced 2.0, fixed 2.0.0 accepted |
| S-2.20 | TestSlots.test_shared_slot_non_plain, test_plain_slot_each | slots counted per upgrade for heron (plan short of the shared slot), or shared for plain (more upgrades than slots) |
| S-2.21 | TestSlots.*, check_plan2 in every plan test | more slots than asked; two upgrades of one deployment and package |
| S-2.22 | TestSlots.test_shared_slot_non_plain (rule 4 with a free shared slot) | a plan stops at slots upgrades though the shared slot still has room |
| S-2.23 | TestSlots.test_shared_slot_non_plain (one release per same version) | - (only one release per same version can exist; covered with S-2.9) |
| S-2.24 | TestSlots.test_base_policy_oldest_closing; judging run in POLICY=baseline | newest version chosen; an exposure without a closing version stops the walk |
| S-2.25 | TestYanks.test_yank_answer | answer echoes the request text instead of the release as released; ecosystem not defaulted |
| S-2.26 | TestYanks.test_yank_refusals | unknown version yanked, double yank 200, wrong precedence against stale_time |
| S-2.27 | TestYanks.test_plan_skips_yanked | plan still upgrades to a yanked release; scan of a yanked release refused |
| S-2.28 | TestFreezes.test_freeze_answer_and_validation | from < day accepted, until < from accepted, from = day or until = from refused |
| S-2.29 | TestFreezes.test_freeze_access | another team's deployment 201 or 403; feed or scanner allowed; unknown 422 |
| S-2.30 | TestFreezes.test_frozen_days_no_upgrade | frozen deployment upgraded on from or until day; freeze outlives until |
| S-2.31 | TestFreezes.test_freeze_access (stale day + unknown deployment = 409 stale_time, reading S-2.31) | 404 before stale_time |
| S-2.32 | TestStage1Import.test_import_stage1_document | stage-1 document refused (422) or packages left without an ecosystem |
| S-2.33 | TestStage1Import.test_import_stage1_document (replay of 15 keyed answers) | stored answers re-rendered in the stage-2 shape (ecosystem added) or lost |
| S-2.34 | TestStage1Import.test_import_stage1_document (day, tokens, plan day kept) | highest day reset, new team token lost, plan of day 4 forgotten |
| S-2.35 | TestDashboard.test_served_without_token_no_other_host; dfui at judging | 401 without token; scripts or styles loaded from a CDN |
| S-2.36..S-2.42 | dfui / dfwalk at judging (states: before open, wrong token, open, filter, refresh); test_dashboard_static | ids missing, fleet shown with a wrong token, rows not the first 50 in order, states outside the closed set |
| S-2.43 | TestRepeats2.test_yank_freeze_repeats; dfreplay at judging | a repeated yank answers already_yanked; a repeated freeze adds a second freeze; other body not idempotency_key_reuse |
| S-2.44 | TestRepeats2.test_transfer_keeps_yanks_freezes; continuity kill at judging | yanks or freezes lost after export/import or a kill |

Families at judging (verification/stage-2/): limits (limits-2.txt, the stage-1 bounds with mixed ecosystems),
stored answers (dfreplay with yanks and freezes), own artefacts (dfmutate on a stage-2 export), identifiers
(dfencode), continuity (kill and transfer midway through a scenario with yanks and freezes), closed sets
(dfdefine seen 2 with --with the new elements), the interface (dfui, dfwalk).

## Wrong implementations run (00:50Z)
Eight mutants of the verifier's own reference server (seat scratch, not the product), each served alone,
against test_stage2, test_cross and test_plans; every mutant fails at least one test:
slots counted per upgrade (2 failures), plain upgrades sharing a slot (2), yanks ignored by plans (3),
freezes ignored by plans (4), wren with semver's numeric-older order (1), heron without zero padding (6),
crane compared as plain strings (4), wren build metadata compared (2).
