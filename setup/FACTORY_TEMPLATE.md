# FACTORY

<!-- Fill after the run from: the Lead's REPORT, `dfreport`, `harness check`, the room export, the
     operator's incident log and git. Every figure names its source. Every time is UTC (ISO-8601, Z).
     Keep it short; a reader should be able to rebuild the factory from this file, mandates/ and setup/ alone. -->

## One line
Four seats, one human message, every stage built, judged and closed inside the room. This run: stage {N} claimed, {T} wall time, {C} usage.

## Seats
| Seat | Harness / model / effort | Owns | Never does |
|---|---|---|---|
| lead | {from mandates/lead.md} | stage order, handoff, readings, closing, STATUS.md | product code, checks, verdicts |
| builder | | stage-N/ outside tests | judges its own work |
| verifier | | the only PASS/BLOCK; requirement register; product tests | edits product code |
| auditor | | independent oracle, quality vs baseline, interface score | blocks on its own |

Loaded as declared: {output of `setup/seatcheck` before the run and at delivery: mandate and model per seat}.
Room permissions per seat: {output of `band agent access show`: each seat reads and writes its own room only; it cannot add agents, post as the owner, restart other seats, change instructions or read other chats}.

## How a stage moves
The job names every stage's specification file; the Lead opens each one only when the stage before it is closed. STAGE (the full specification text pasted, with the repository, the folders, the readings and the tools: a complete handoff) → definition (the Verifier's statement list, the Lead's readings, the Builder's plan; the gate lets building start) → READY (commit = revision) → AUDIT and VERDICT on a checkout that cannot be written → PASS closes the stage at that revision, BLOCK lists every finding at once → limit of 4 BLOCKs, then close at the last revision the official checks claim.
Six message kinds, each backed by a commit; the git hooks refuse commits that break ownership or touch a closed stage. The specification of stage N+1 is unreachable until STATUS.md records stage N closed.

## Decisions and why
| Decision | Why | Cost measured |
|---|---|---|
| Judgment in mandates, mechanics in tools | rules that a tool enforces cannot be forgotten by a seat | {} |
| One gatekeeper (Verifier) with the Auditor as input | a second opinion without two seats that can block | {} |
| Families of checks with generators (load with open work, replayed answers, mutated artefacts, encoded ids) | the defects the supplied checks never ask about | {} |
| Quality in the first build, baseline kept as a startup mode | measured against the specification's own policy | {} |
| The interface is judged by a blind user walk, not by the seat that built it | a builder or a reviewer of the same band rates its own page leniently; a separate model call sees only screenshots of the served page and the questions of a person derived from the specification text, and the Builder keeps a change only when that person prefers it side by side | {walks per stage, adoption first and last, spend of the walks} |

## What this run measured
| Stage | Duration | READY | BLOCK | Verification time | Closed at | Degraded |
|---|---|---|---|---|---|---|
| 1 | | | | | | |

Source: `dfreport` at {rev}.

## Operator tooling and incidents
The operator never writes to the room or to the repository during the run, and gives no seat a prompt outside the room. What the operator ran is in setup/:
| Script | When | What it does |
|---|---|---|
| `setup/cleancheck` | before the job | the seats' working folder holds only this repository; the package is outside it; no temporaries of earlier runs |
| `setup/seatcheck` | before the job, at delivery | each seat loaded its mandate and runs the declared model |
| `setup/vigia` | the whole run | every 60 s: docker and the room daemon are up; a seat with an unsettled message and no live process is restarted, with a growing wait |
| `setup/bandup` | after a machine restart | the same rule, once |
| `setup/scanroom` | before publishing | no secret of the machine, and no NAME=value credential, in the room export |

Job sent at {UTC}. Usage window: {started at UTC; share used at the start and at the end}. Room recorded from {UTC} to {UTC}: {link}.
Operator cut-off: {UTC, six hours before the delivery deadline} — {not reached | reached: what was delivered and why}.

Incidents, from `incidents.log` (every line: UTC time | cause | command | result):
| UTC time | Cause | Command | Result | Effect on the run |
|---|---|---|---|---|
| {none: the log holds only the start and the stop of the watch} | | | | |

Room export scan: {`setup/scanroom room.json` → STATUS ok | what was found, by kind and message number, and how it was redacted}.
Protocol, declared as a metric: {messages without the header the message tool writes, read from room.json; any human message after the job, any later stage opened early and any commit outside its owner's paths must be 0}.

## A bad result, caught end to end
{One BLOCK: the statement, how the Verifier or Auditor found it, the command that reproduces it, what the Builder changed, the PASS that followed.}

## What we tried and dropped
{Rehearsal findings: what failed, the measurement, what replaced it.}

## Cost and time
{Tokens and spend per model from usage.json (`harness usage`; per seat only where a seat runs a model of its own); wall
time per stage from `dfreport`; delivery time, the first to the last seat message in room.json; rehearsals before the
event and what they cost.}
The user walk tool (`dfwalk`) calls a model of its own: one `claude -p` per walk (and one per side-by-side comparison), with
no tools, started from the Builder's session under the Builder's configuration, working folder `<git dir>/df/walk`, the
seats' model. It is a factory component, the same for any track: it sees the specification text of the open stages (to
derive the person and their questions, once per stage) and screenshots of the served page, never code, plans, tests or
the room. Its sessions are in usage.json with the Builder's; state their number and spend here.

## Reused
{Open-source libraries, models and earlier tools of our own that the factory or the product uses, and where each
came from.}

## Run it again
Follow `setup/CHECKLIST.md` (the operator's steps in order, with what each check must print); `setup/STANDUP.md`
explains each command and the problem settings. Both travel in this repository's `setup/`.
