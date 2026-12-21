#!/bin/bash
# Tests for the four mandates: shared block in sync, word cap, lint with 0 findings, roles instead of commands.
# The lint and the known vocabularies are optional inputs: LINT (check_mandates.py) and VOCABS (space-separated files).
S=$(cd "$(dirname "$0")" && pwd); M="$S/../mandates"; PASS=0; FAIL=0
ok(){ if eval "$2" >/dev/null 2>&1; then PASS=$((PASS+1)); else FAIL=$((FAIL+1)); echo "FAILED $1"; fi; }
no(){ if eval "$2" >/dev/null 2>&1; then FAIL=$((FAIL+1)); echo "FAILED $1 (should fail)"; else PASS=$((PASS+1)); fi; }
CAP=${CAP:-4250}; LINT=${LINT:-$S/../../factory/scripts/check_mandates.py}
ok "four seat files"                     "test \$(ls $M/*.md | wc -l) = 4"
ok "shared block in sync"                "$S/sync --check"
ok "words within the cap"                "test \$(cat $M/*.md | wc -w) -le $CAP"
no "no tool named by its command"        "grep -nE '\\bdf[a-z]{2,}\\b' $M/*.md | grep -vE '@[a-z0-9]+/df'"
no "no path of the product repository"   "grep -nE '(verification|plan|audit|stage)/|\\.md\\b' $M/*.md | grep -vE 'STATUS\\.md|RUN\\.md|DESIGN\\.md'"
no "no numbered parts in a STAGE"        "grep -n 'numbered parts' $M/lead.md"
no "no silence alarm in the Lead"        "grep -n '30 minutes' $M/lead.md"
no "a newer READY replaces none"         "grep -n 'newer READY' $M/*.md"
MODEL=$(head -1 "$S/model" 2>/dev/null)   # the one place that names the seats' model (sync --model ID changes it)
ok "one model named in mandates_src/model" "test -n \"$MODEL\" && test \$(wc -w < $S/model) = 1"
for seat in builder lead verifier auditor; do ok "$seat model line is that model" "grep -qx \"Model: $MODEL\" $M/$seat.md && test \$(grep -c '^Model:' $M/$seat.md) = 1"; done
for seat in lead builder verifier auditor; do
  ok "$seat: no person answers"          "grep -q 'no person answers' $M/$seat.md"
  ok "$seat: context summary rule"       "grep -q 'After a context summary' $M/$seat.md"
done
ok "lead: readings name the statement id" "grep -q 'statement id' $M/lead.md"
ok "lead: closes through the gate tool"  "grep -q 'gate tool for the close' $M/lead.md"
ok "lead: stop rule"                     "grep -q 'Run ends' $M/lead.md"
ok "builder: plan with the definition tool" "grep -q 'definition tool' $M/builder.md"
ok "builder: waits on the gate tool"     "grep -q 'do not end your turn' $M/builder.md && grep -q 'gate tool' $M/builder.md"
ok "builder: fourth BLOCK stops only with a revision to close at" "grep -q 'counts four or more and names a revision, do not fix' $M/builder.md"
ok "lead: with no revision that claims it, the close line of the watch tool (R-53)" "grep -q 'if none claims it, write the close line the watch tool gives' $M/lead.md"
ok "builder: NOTE past the first READY target" "grep -q 'Past the first READY target' $M/builder.md"
ok "lead: lessons at the close and in the next STAGE" "grep -q \"report tool's lessons\" $M/lead.md && grep -q 'next STAGE, lessons included' $M/lead.md"
no "tuning cases reach the Builder one way" "grep -n 'sent to the Builder' $M/auditor.md"
no "the Auditor marks statements as the list does" "grep -n 'implied or silent' $M/auditor.md"
ok "verifier: statement list first"      "grep -q 'The statement list, first at STAGE' $M/verifier.md"
ok "verifier: finding line"              "grep -q 'finding: ID | REF | family | summary' $M/verifier.md"
no "verifier M1: no counts line (C8, 11.52 b)" "grep -nE 'counts: yes or no|A BLOCK counts unless' $M/verifier.md"
ok "verifier M2: late cases through the case tool" "grep -q \"enters a BLOCK only through the job's case tool\" $M/verifier.md && grep -q 'any other finding cites its statement id' $M/verifier.md"
ok "verifier M3: objection to an improvement" "grep -q 'object to it only with a reproducible failure, as a BLOCK of that READY within the window' $M/verifier.md"
ok "verifier M4: maintainability blocks only by a tool" "grep -q \"Maintainability or look blocks only on a tool's detection\" $M/verifier.md && grep -q 'is a warn: line' $M/verifier.md"
no "builder 11.55(b): the READY hold is a tool, not a sentence" "grep -n 'no commit to the stage folder until its verdict' $M/builder.md"
ok "auditor: evaluation note first"      "grep -q 'evaluation note, committed before anything else' $M/auditor.md"
# v12 (MODELO_V12 R-20, R-23, section 11.43, 11.49, 11.51, 8.2, 8.4)
for seat in lead builder verifier auditor; do
  ok "$seat: starts with the watch tool's open list" "grep -q \"first run the watch tool's open list for your seat\" $M/$seat.md"
done
ok "only the final REPORT ends the sending"  "grep -q 'after the final REPORT, nobody sends' $M/lead.md"
ok "lead: runs the watch tool in a loop"     "grep -q 'run the watch tool again and again inside your turn' $M/lead.md"
no "lead: no waiting rule of v11"            "grep -n 'never wait inside a turn' $M/lead.md"
ok "lead: acts on each generated action"     "grep -q 'do each action it prints, as written' $M/lead.md && grep -q 'review the design when rounds do not converge' $M/lead.md && grep -q 'the REPORT it generates' $M/lead.md && grep -q 'RISK lines' $M/lead.md"
ok "lead: the occupation is never a signal"  "grep -q 'how busy the machine is never calls for one' $M/lead.md"
no "no improvement phase of v11"             "grep -n 'improvement phase' $M/*.md"
no "builder: no quality cycle of its own"    "grep -n 'cycle tool' $M/builder.md"
ok "builder: brings a lane's patch in"       "grep -q \"patch of the Auditor's quality or interface lane\" $M/builder.md"
ok "auditor: owns the quality lane"          "grep -q 'The quality lane, while the improvement tool keeps it open' $M/auditor.md"
ok "auditor: owns the interface lane"        "grep -q 'The interface lane, while the user walk tool keeps it open' $M/auditor.md"
ok "verifier: the battery's limits form"     "grep -qF '| limits: NAME, … or' $M/verifier.md && grep -qF '| limits: all' $M/verifier.md"
ok "two conduct sentences, marked"           "test \$(cat $M/*.md | grep -o 'Assumption under test:' | wc -l) = 2 && grep -q 'Assumption under test: any computation' $M/builder.md && grep -q 'Assumption under test: after the seal' $M/auditor.md"
ok "builder: the guard does not depend on load" "grep -q \"guard on each request's time that does not depend on the load, and a cap per element\" $M/builder.md"
no "builder: no budget that falls with load" "grep -n 'smaller with more requests in flight' $M/builder.md"
no "verifier: the list grows by the tool"    "grep -n 'Afterwards the list only grows' $M/verifier.md"
no "no rule a tool enforces: claimed stage, audit none, NOT ACCEPTABLE" "grep -nE 'claimed stage line|writing audit: none|NOT ACCEPTABLE quality run' $M/*.md"
if [ -f "$LINT" ]; then
  ok "lint with no vocabulary"           "python3 $LINT $M/*.md"
  for v in ${VOCABS:-}; do ok "lint with $(basename $(dirname $v))" "python3 $LINT $M/*.md --vocab $v"; done
else echo "WARN lint not found at $LINT: skipped"; fi
echo "passed $PASS failed $FAIL"; [ $FAIL = 0 ]
