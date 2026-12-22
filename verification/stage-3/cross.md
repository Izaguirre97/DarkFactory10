# Cross pass of stage 3: each area of the earlier stages against each element new in this stage.
# New elements: requires, via, requirement_sets, as_of, deployment_as_of, stage2_import
# One line per earlier area; every new element goes on it once, under meets or under apart:
#   cross AREA | meets: NEW = TEST; NEW = TEST | apart: NEW = REASON; NEW = REASON
# meets: the area's rule reaches the new element: its requests pass through the rule, or the rule reads, orders,
#   filters, stores, repeats, refuses, shows, hands over or restores what the element adds. TEST is the name of a
#   test of yours in stage-3/tests that runs that earlier rule ON the new element (TODO until it exists).
#   An earlier test passing on the earlier cases is not that test.
# apart: the new element cannot reach the rule; REASON says why (three words or more, no comma). Two things one
#   request can carry together meet.
# A meeting you leave without a test is not apart: write it 'NEW = open REASON' (three words or more, no comma).
#   It is an open risk the verdict tells. A PASS takes none unless DF_CROSS_OPEN_MAX allows a share, never all of an area's.
# One line per file of stage-2 that stage-3 holds changed (tests apart):
#   change FILE | hunks K | touches: AREA, AREA | case: TEST
#   Read the file's whole difference (git diff --no-index stage-2/FILE stage-3/FILE): every changed line of
#   an earlier stage's code is an earlier rule that may no longer hold. touches: the earlier areas whose answers
#   those lines can change (none when they cannot change any). case: a test of yours in stage-3/tests that
#   runs an earlier rule through the changed lines. K is the tool's count: when it changes, read the file again.
cross scope | meets: requires = test_scope_runs_only_by_scans; via = test_scope_runs_only_by_scans; requirement_sets = test_scope_runs_only_by_scans; as_of = test_scope_runs_only_by_scans; deployment_as_of = test_scope_runs_only_by_scans; stage2_import = test_stage2_document | apart:
cross delivery | meets: | apart: requires = the image build carries no request; via = the image build carries no request; requirement_sets = the image build carries no request; as_of = the image build carries no request; deployment_as_of = the image build carries no request; stage2_import = the image build carries no request
cross limits | meets: requires = test_hard_search_requires_full_volume; via = test_hard_search_requires_full_volume; requirement_sets = test_hard_search_requires_full_volume; as_of = test_hard_search_requires_full_volume; deployment_as_of = test_hard_search_requires_full_volume; stage2_import = test_limits_stage2_import_full_volume | apart:
cross restart | meets: requires = test_restart_new_elements; via = test_restart_new_elements; requirement_sets = test_restart_new_elements; as_of = test_restart_new_elements; deployment_as_of = test_restart_new_elements; stage2_import = test_restart_after_stage2_import | apart:
cross days | meets: requires = test_days_new_elements; via = test_scan_with_failing_requirements; requirement_sets = test_stale_refused_never_in_past; as_of = test_highest_only_accepted; deployment_as_of = test_deployment_as_of; stage2_import = test_stage2_document | apart:
cross versions | meets: requires = test_range_in_ecosystem; via = test_version_text_same_version; requirement_sets = test_versions_in_requirements; as_of = test_version_via_then; deployment_as_of = test_versions_in_requirements; stage2_import = test_stage2_document | apart:
cross runtime contract | meets: requires = test_fields_and_types; as_of = test_validation; deployment_as_of = test_deployment_as_of; stage2_import = test_import_refusals | apart: via = via is computed and never sent; requirement_sets = the plan body is unchanged by requirements
cross access | meets: requires = test_access_new_elements; via = test_access_new_elements; requirement_sets = test_access_new_elements; as_of = test_access_new_elements; deployment_as_of = test_params_apply; stage2_import = test_stage2_document | apart:
cross releases | meets: requires = test_record_and_default; via = test_chain_and_diamond; requirement_sets = test_worked_example; as_of = test_version_via_then; stage2_import = test_stage2_document | apart: deployment_as_of = the deployment record names no release
cross advisories | meets: via = test_self_top_level; requirement_sets = test_worked_example; as_of = test_published_exploited_overdue_boundaries; stage2_import = test_stage2_document | apart: requires = an advisory names no requirement; deployment_as_of = the deployment record shows no advisory
cross deployments and scans | meets: requires = test_scan_with_failing_requirements; via = test_via_change_keeps_exposure; requirement_sets = test_scope_runs_only_by_scans; as_of = test_same_day_last_scan; deployment_as_of = test_deployment_as_of; stage2_import = test_stage2_document | apart:
cross exposures | meets: requires = test_failing_requirement_still_edge; via = test_chain_and_diamond; requirement_sets = test_worked_example; as_of = test_closed_and_reopened; stage2_import = test_stage2_document | apart: deployment_as_of = the deployment record shows no exposure
cross plans | meets: requires = test_requirement_of_upgraded; requirement_sets = test_worked_example; as_of = test_stale_refused_never_in_past; deployment_as_of = test_stale_refused_never_in_past; stage2_import = test_stage2_import_then_requirements | apart: via = plans never read the via field
cross risk and summary | meets: as_of = test_summary_weights_then; stage2_import = test_stage2_document | apart: requires = weights never read a requirement; via = weights never read the via field; requirement_sets = a plan changes no weight of today; deployment_as_of = the deployment record carries no weight
cross repeats | meets: requires = test_repeat_and_already_released; requirement_sets = test_repeats_plans_with_requirements; stage2_import = test_stage2_document | apart: via = no keyed request answers exposures; as_of = reads with as_of are never keyed; deployment_as_of = reads with as_of are never keyed
cross state transfer | meets: requires = test_transfer_new_elements; via = test_own_export_keeps_history; requirement_sets = test_transfer_new_elements; as_of = test_own_export_keeps_history; deployment_as_of = test_transfer_new_elements; stage2_import = test_import_refusals | apart:
cross concurrency | meets: requires = test_concurrent_new_elements; via = test_concurrent_new_elements; requirement_sets = test_concurrent_new_elements; as_of = test_concurrent_new_elements; deployment_as_of = test_limits_stage2_import_full_volume; stage2_import = test_limits_stage2_import_full_volume | apart:
cross ecosystems | meets: requires = test_cross_ecosystem; via = test_cross_ecosystem; requirement_sets = test_shared_slot_sets_wren; as_of = test_params_apply; deployment_as_of = test_versions_in_requirements; stage2_import = test_stage2_document | apart:
cross yanks | meets: requires = test_yank_freeze_keep_requires_and_past; via = test_yank_freeze_keep_requires_and_past; requirement_sets = test_frozen_and_yanked_companions; as_of = test_yank_freeze_keep_requires_and_past; deployment_as_of = test_yank_freeze_keep_requires_and_past; stage2_import = test_stage2_document | apart:
cross freezes | meets: requirement_sets = test_frozen_and_yanked_companions; as_of = test_yank_freeze_keep_requires_and_past; deployment_as_of = test_yank_freeze_keep_requires_and_past; stage2_import = test_stage2_import_then_requirements | apart: requires = a freeze names no release; via = a freeze changes no requirement
cross stage-1 upgrade | meets: requires = test_stage1_import_then_new_elements; via = test_stage1_document_still_imports; requirement_sets = test_stage1_import_then_new_elements; as_of = test_stage1_import_then_new_elements; deployment_as_of = test_stage1_import_then_new_elements | apart: stage2_import = each import replaces the whole state
cross interface | meets: via = test_dashboard_new_elements; requires = test_dashboard_new_elements; stage2_import = test_dashboard_new_elements | apart: requirement_sets = the page asks for no plan; as_of = the page sends no as_of parameter; deployment_as_of = the page reads no deployment record
change RUN.md | hunks 5 | touches: none | case: none
change app/core.py | hunks 19 | touches: releases, deployments and scans, exposures, days, restart, risk and summary | case: test_restart_new_elements
change app/dashboard.html | hunks 22 | touches: interface | case: test_dashboard_new_elements
change app/planner.py | hunks 30 | touches: plans, days, limits | case: test_rule3_one_upgrade_per_package_with_sets
change app/server.py | hunks 27 | touches: access, days, restart, state transfer, stage-1 upgrade, exposures, risk and summary, limits | case: test_transfer_new_elements
change states.json | hunks 1 | touches: none | case: none
