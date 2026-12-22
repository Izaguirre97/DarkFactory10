# FACTORY

Four Claude Code seats in one Band room, one human message, every stage built, judged and closed inside the room by
tools that read git. In this run the factory built stages 1, 2 and 3 in 12 hours of room time; it closed stages 1
and 2 with a PASS, judged stage 3 three times without a PASS, and then stalled after a machine restart. This document
says how it works, what it caught, what it cost, and what failed.

## Seats

| Seat | Harness / model / effort | Owns | Never does |
|---|---|---|---|
| lead | Claude Code / claude-opus-5-5 / medium | the flow: stage order, the STAGE handoff, readings of open points, the watch loop (wake, stall, no-convergence), closing, `STATUS.md` | product code, checks, verdicts |
| builder | Claude Code / claude-opus-5-5 / high | `stage-N/` outside `tests/`, the plan, integrating the Auditor's patches (one per READY) | judges its own work; reads the Verifier's or the Auditor's unshared files |
| verifier | Claude Code / claude-opus-5-5 / high | statement list, requirement register, sealed battery, late cases (through the case tool), the only PASS or BLOCK | edits product code |
| auditor | Claude Code / claude-opus-5-5 / high | independent oracle and baseline, diagnosis of quality shortfalls, the quality lane (stages 3–4) and the interface lane (stage 2) as patches in its own copy, every AUDIT | blocks; decides whether its own patch wins (a tool does) |

Source: the first lines of `mandates/*.md`. Product code comes from two seats: the Auditor writes improvements as
patches under `audit/`, the Builder applies them with its own commit. Each seat runs in its own folder and its own Band
session.

## How a stage moves

1. **Open.** The Lead's specification tool (`tools/dfspec`) prints stage N only when `STATUS.md` and the closing
   gate's receipt show stage N−1 closed: there is no lookahead. It also prints the stage clock: stage 1 gets the
   minimum, stage 2 room for its interface lane, the rest is shared between stages 3 and 4, with a floor of 300 min
   held for stage 4 in this run.
2. **STAGE.** One message with the full specification text, the repository, folders, the readings in force and the
   tool commands: a complete handoff.
3. **Define.** The Verifier writes its statement list, the Auditor its evaluation note, the Lead a reading for each
   open point, the Builder its plan. Gate 1 lets building start, or the define box expires and open points become
   recorded assumptions.
4. **Two lanes at once.** Correctness: the Builder builds while the Verifier seals its battery by minute 45. Quality
   (stages 3–4): the Auditor names the shortfalls, writes patches in its copy, and the improvement tool decides
   whether one wins. Interface (stage 2): the Auditor's walk lane with a blind user walk (`tools/dfwalk`).
5. **READY.** The readiness tool (`tools/ready`) must pass first: check, limits, interface checks from stage 2 on.
   It writes the READY text, including the one improvement it carries. The message tool starts the Auditor's quick
   reading for the AUDIT automatically.
6. **VERDICT** on a checkout that cannot be written. The Verifier reuses the readiness receipt for that exact tree
   and adds its own load and conformity runs. A late failing case counts only through the case tool, judged on
   generated worlds, one per READY. A BLOCK lists every finding at once, each with a command that reproduces it.
7. **Close.** PASS → the anchor. After it, an improvement must beat the anchor. Gate 5 closes at the better of anchor
   and candidate. At 4 counted BLOCKs before the first PASS, or past the stage's end, the Lead closes degraded at the
   best revision within the stated limits.

Messages are of six kinds (`STAGE`, `READY`, `VERDICT`, `AUDIT`, `NOTE`, `REPORT`); all but `NOTE` follow a commit by
the sender, so the room and git tell the same story. Hooks refuse commits outside a seat's own paths, into a closed
stage, or by the Builder while its READY awaits a verdict.

## What this run measured

| Stage | Opened | READY | BLOCK | Time from READY to verdict | Closed | Room time |
|---|---|---|---|---|---|---|
| 1 | 21:21Z | 2 | 1 | 36 min, 23 min | 23:55Z, PASS on 438e7b6 | 2 h 34 min |
| 2 | 23:55Z | 2 | 0 | 15 min | 02:15Z, PASS on 03c738f at the first READY | 2 h 20 min |
| 3 | 02:16Z | 3 | 3 | 29 min, 39 min, 2 min (receipt reused) | not closed | 7 h 15 min until the room went still |
| 4 | not opened | | | | | |

All times are UTC, from git. Quality against the starting policy, as the Auditor measured it on its own cases (score
0–100, higher is better): stage 1 mean 48.75, stage 2 mean 51.59, no case at 0 (`STATUS.md`). The Builder's own
probes cut the starting policy's exposure loss by between a fifth and two thirds per case. Interface (stage 2): the
dashboard passed the interface checks; the blind walk judged it 2 of 10, so it is the weakest part of the product.

**Beyond the shipped checks.** Before reading the Builder's code, the Verifier wrote a requirement register for each
stage (70, 53 and 63 statements, `verification/register-N.md`), each line naming the case that tests it and the
plausible wrong implementation it catches. Its sealed batteries held 52, 78 and 134 tests for stages 1–3
(`verification/battery-N.txt`), against 8, 12 and 6 public checks per suite; every closed stage is replayed by the
ratchet at each later READY, so stage 3 is still judged against everything stages 1 and 2 promised.

The public checks of the track, run over a fresh clone in isolated mode, claim every folder: `stage-1/` claims stage 1,
`stage-2/` stage 2 and `stage-3/` stage 3, with every public check of the claimed stages passing. Stage 3 passes the
public checks although our own Verifier blocked it three times: the Verifier's battery is stricter than the public
checks, on purpose.

## A bad result, caught end to end

Stage 1, READY at 22:42Z on revision 4eaef75. The Builder's readiness run passed: its battery 104 of 104 in two
modes, 22 of 22 generated worlds.

- **Found.** The Verifier's register has a statement that every answer the service sent stays true after a kill.
  Identifiers may hold `:`, so its encoder (`tools/dfencode`) sends `dep:001` in the path as `dep%3A001`. The live
  path decoded it; the journal kept the encoded path; the replay at start-up did not decode it.
- **Reproduced.** `python3 verification/stage-1/encoded_restart.py URL NAME`: reset with deployment `dep:001`, a
  release, a scan through the encoded path (200), then kill and start the container. Expected: `/health` 200 and the
  same answers as before the kill. Actual: the container exits, `KeyError: 'dep%3A001'` in the replay. The limit tool
  found the same on its own: "the product did not come back after a kill and start with the run's state on disk".
- **Same cause, second finding.** The service's own export was refused by its own import (422) once an id was
  encoded. And a third, from the Auditor: a key whose first answer was a 422 ran a different body on its repeat,
  where the reading in force says 409.
- **Verdict.** BLOCK at 23:18Z with three findings, each with its statement, command, expected and actual
  (`verification/verdict-1-4eaef75.md`). The Auditor aligned its oracle with the BLOCK a minute later.
- **Fixed.** 23:19Z, the Builder: "decoded canonical path in journal and keys (F1, F2); keyed 422 stored (A1-1)";
  23:25Z: answers with sorted keys, so a replay after a restart is byte-identical. READY at 23:31Z.
- **Closed.** The Verifier reran the three failing cases and its full battery: PASS at 23:54Z
  (`verification/verdict-1-438e7b6.md`), stage 1 closed at 23:55Z.

A defect that no happy-path test sees (a service that never comes back after a restart, for some identifiers) went
from READY to found, reproduced, fixed and passed in 72 minutes, with no person involved.

Stage 3 shows the other side. Three READYs, three BLOCKs, each on one rule of the planner's set search: sets of more
than 8 upgrades (F1–F3), a cap on tried sets (F4), and the same cap when allowed releases differ (F5). Each BLOCK
came with a failing test (`stage-3/tests/test_late3.py`), each fix made the earlier cases pass, and the next BLOCK
found a wider case. The Lead sent its no-convergence design-review NOTE after the third.

## What failed in this run, and why

1. **A machine restart.** At 03:22Z the cloud host restarted the run machine; several of our machines were restarted
   between 02:34Z and 03:45Z. Files survive a restart; processes do not. The vigía brought Docker and the room daemon
   back, the seats resumed in their own sessions, and the room was working again in about 2 minutes.
2. **A room that went still.** After the third BLOCK, from 09:31Z no seat took a turn. The Builder and the Verifier
   had messages waiting. The daemon's log shows why: after the restart it refuses to deliver again a message it cannot
   prove was not already delivered ("Band cannot verify that this request was not submitted. It stays pending").
   A factory that only moves when a message arrives sleeps when messages stay pending.
3. **The relaunch did not help.** The factory's own relaunch of the Lead at the stage's end, and an operator restart
   of the Lead's process at 10:40Z, both started the seat, but a restarted seat takes no turn without a message, so
   it did nothing. Stage 3's end passed at 09:51Z without a close, and stage 4 never opened.

What we would change: a wake-up for the Lead that comes from the factory's own clock, not from a message; and a
check after any restart that each seat with work pending has actually taken a turn.

## Why it is generic

The mandates name roles, message kinds and tools, never the problem: no endpoint, field, error code or test id of the
track (`mandates_src/test_mandates.sh` lints them against the track vocabularies, and `harness check` does too). Everything problem-specific arrives at run time: the
specification in the job and the STAGE messages, one stage at a time; the check command, the quality instrument and
the run's clock as job parameters (`setup/mkjob`, `setup/params.example.json`). To point the factory at another
problem a team changes those parameters: where the specification lives, the check command and its image, and the
quality instrument if the problem has one.

## Catching and recovering from bad work

- **Detection.** Two blind readings of the specification, reconciled; a requirement register written before reading
  the code; check families with generators (limits, error precedence, replayed answers, mutated artefacts, encoded
  identifiers, peak load, interruptions); an independent oracle; a ratchet that replays every closed stage.
- **A tool decides, not a seat:** whether a late case counts, whether a revision is ready, whether an improvement
  wins, which revision closes, whether a measurement counts (a receipt without `done` is "not measured").
- **Recovery without people.** A silent seat gets a generated wake NOTE; the watch restarts a seat with an
  unsettled message and no live process; on start or relaunch every seat lists its open work from git. After a
  machine restart: `tools/dfup` and `setup/bandup`. This run showed the gap in the last item (above).

## Decisions, why, and what they cost

| Decision | Why | Cost |
|---|---|---|
| Every rule a tool can enforce leaves the mandates | in our rehearsals, sentences in a mandate did not change behaviour; tools did | about 30 commands plus git and seat hooks (`tools/`), each with its own tests |
| Sealed battery at minute 45; late cases only through the case tool | in a rehearsal, four BLOCKs chased cases written after each READY, and none changed validity or quality on generated worlds | risk accepted: a hidden check shaped like a trap |
| Quality lane from minute 0, owned by the Auditor, one patch per READY | in a rehearsal a structural improvement stayed in a copy because no seat could deliver it before a PASS | at most one BLOCK per stage may come from an improvement |
| Machine lock with classes, receipt reuse, one case per READY | four CPUs shared by four seats; urgent work waited behind long measurements | modelled mean verdict time from 52 to 15 min; this run: 2 to 39 min |
| The Lead owns the flow and loops on the watch | the Lead was idle more than 90 % of earlier rehearsals | a lead that waits on messages sleeps when they stay pending (this run) |
| Interface judged by a blind user walk, not by its builder | builders rate their own page leniently | the walk tool calls the seats' model itself, from the Auditor's seat |
| A BLOCK on interface or maintainability only with a tool's detection | in a rehearsal, 2 of 3 interface BLOCKs rested on a rubric | judgement goes as `warn:` lines |

## Operator tooling and incidents

The operator never wrote to the room or to the repository during the run.

| Script | When | What it does |
|---|---|---|
| `setup/cleancheck` | before the job | only this repository in the seats' folder; the problem package outside it |
| `setup/seatcheck` | before the job, at delivery | each seat loaded its mandate and runs the declared model |
| `tools/memgate` | before the job | no CLAUDE.md, rule or skill a seat would load; memory empty |
| `setup/vigia` | the whole run | every 60 s: Docker and the room daemon up; restart a seat with an unsettled message and no live process; log a still room |
| `setup/bandup` | after a machine restart | the same, once |
| `setup/scanroom` | before publishing | no machine secret or credential in the room export |

Incidents:

| UTC | Cause | Action | Effect |
|---|---|---|---|
| 03:22 | the cloud host restarted the machine | vigía: `dfup`, `bandup` | room working again in about 2 min |
| 09:31 | messages pending after the restart were not delivered again | none in the room | the room went still |
| 10:40 | the stage's end had passed with no close | the Lead's process restarted (no message, no room write) | the seat started but took no turn |

We ran the same factory on other machines at the same time, each in its own room and repository, as insurance
against losing a machine (in a rehearsal a machine had been reclaimed while idle). Two of those runs reached stage 3;
we deliver this one because its product scored higher on our own quality measure. Nothing was moved between runs.

## Cost and time

**This run** (`usage.json`, from `harness usage` on the run machine): one model, claude-opus-5-5, 8 sessions (the
four seats and their relaunches) from 21:21Z to 09:35Z.

| Tokens | Count | At API list price |
|---|---|---|
| output | 1.62 M | 32.5 USD |
| cache read | 422.4 M | 84.5 USD |
| cache write | 5.07 M | 25.3 USD |
| input (uncached) | 4.4 k | 0.02 USD |
| **total** | | **about 142 USD** |

The seats ran on a Claude subscription, so the dollars are what the same tokens would cost at the API's list price
(input 4, output 20, cache read 0.20 and cache write 5 USD per million tokens). Cache reads are 99 % of the tokens:
each seat rereads its long context every turn, which is what a four-seat room with full handoffs costs. Room time:
21:21Z to 09:31Z, 12 h 10 min; the run clock ended at 14:51Z.

**Rehearsals before the event:**

| Rehearsal | Scope | Wall time | Result |
|---|---|---|---|
| G1 (no Band) | stages 1–4 | about 16 h 25 min | stages 1–3 closed, stage 4 stopped; 179.78 USD |
| mt3 | stages 1–3 | about 9 h | 1 PASS, 2 degraded closes; 7 READY, 6 BLOCK |
| mt4 | stage 3 only | about 5 h 37 min | degraded close after the 4th BLOCK |
| mt5 | stage 3 | 2 h 18 min, stopped | 0 READY: a tool guard blocked every READY; led to the dry run on the real machine |

Each failure above became a tool or a rule, written in our model of the factory first, with its hazard, the
assumption it rests on, an indicator and a test against it.

## What we tried and dropped

| Tried | Failure | Replaced by |
|---|---|---|
| Serial shape: build, judge, fix, improve after PASS | no stage reached its improvement phase | two lanes from minute 0 |
| A battery that grows inside the verdict loop | 4 READY, 4 BLOCK, degraded close; the revisions measured the same | sealed battery plus the case tool |
| A quality ratchet on one sample of a load-dependent plan | the same code scored above and below the bar | deterministic plans, then a paired rule |
| Time caps inside the planner to meet the latency limit | quality fell below the starting policy and still missed the limit | no recomputation of unchanged state; limits measured before READY |
| Degraded close by fewest findings | picked the revision that broke the limit | the close tool excludes revisions over a limit |
| Orders from tool to tool through environment variables | no READY possible in stage 3 | visible arguments |
| A dry run on another machine | the product image could not build on the run machine | a dry run by the real path on the run machine |

## Reused

Product: Python 3.12 standard library only (`python:3.12-slim` image), no third-party packages, no network at run
time. Factory: Claude Code, Band, Docker, Python 3, Chromium; the factory's tools are our own.

## Run it again

Follow `setup/CHECKLIST.md`; `setup/STANDUP.md` explains every command and the problem settings, and
`setup/RESILIENCE.md` the restart drill.
