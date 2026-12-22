# DarkFactory10

A software factory with no people on the floor. Four Claude Code seats in one Band room built a service from a
specification released one stage at a time, after a single message from a person (the job). Nobody wrote code,
answered questions or approved anything during the run.

This repository is that run, unchanged. Every commit in it was made by a seat, except two kinds that are marked as
such: the two `setup` commits made before the job (the factory's install and the run's clock, which the job also
states), and the delivery commits that add this README, `FACTORY.md`, `room.json` and `usage.json` and give the
mandates the seats' names in the room.

| | |
|---|---|
| Team | RoboTalde |
| Track | exposure |
| Stages built | 1, 2 and 3 (`stage-1/`, `stage-2/`, `stage-3/`) |
| Closed inside the room | stage 1 (PASS after one BLOCK) and stage 2 (PASS at the first READY); stage 3 was judged three times, BLOCK each time, and not closed |
| Public checks (isolated mode, fresh clone) | every folder claims its own stage; all public checks of stages 1–3 pass |
| Run | job 2026-12-21 21:21Z; last seat commit 2026-12-22 09:31Z; run clock ended 14:51Z |
| Room | the Band room, full export in `room.json` |
| Spend | claude-opus-5-5 only: 1.62 M output, 422 M cache read, 5.07 M cache write tokens; about 142 USD at API list price (`usage.json`) |

`FACTORY.md` is the main document: how the factory works, what it caught, what it cost, and what went wrong in this
run and why.

## Reading the repository

| Path | What it is |
|---|---|
| `stage-1/`, `stage-2/`, `stage-3/` | The product, one complete service per stage, each with its `RUN.md`, `Dockerfile` and `tests/` |
| `mandates/` | What each seat was told, one file per seat named as the seat in the room; the first lines give `Harness:`, `Model:` and `Effort:` |
| `STATUS.md` | The Lead's log: stage openings and closes, readings of open questions, quality and interface readings, lessons |
| `plan/` | The Builder's plan per stage and its own probes |
| `verification/` | The Verifier's requirement registers, sealed batteries, limit runs and every verdict (`verdict-N-REV.md`) |
| `audit/` | The Auditor's independent oracle, quality readings and the patches it proposed |
| `tools/` | The commands the seats ran (gates, specification, readiness, lock, watch, …); `tools/README.md` describes each |
| `setup/` | The operator's scripts and guides that stood the run up (`STANDUP.md`, `CHECKLIST.md`, `RESILIENCE.md`) |
| `mandates_src/` | The shared block of the mandates and the script that keeps them in sync |
| `room.json` | The room, downloaded whole from Band at the end of the run, untouched |
| `usage.json` | Tokens per model for this run's seat sessions |

The git history is the run. Every step a seat took is a commit by that seat (`git log --format='%an %s'`), and the
commit kinds (`STAGE`, `SEAL`, `READY`, `VERDICT`, `AUDIT`, `NOTE`) mirror the messages in the room: 181 seat
commits (builder 73, verifier 53, auditor 31, lead 24). Nothing was rewritten.

## Running a stage

Each `stage-N/RUN.md` is the authority for its stage. From a fresh clone:

```bash
docker build -t exposure stage-1 && docker run --rm -e PORT=8080 -p 8080:8080 exposure
```

The service answers `GET /health` with 200 once its state is loaded, keeps its state in `DATA_DIR` (default `/data`)
and survives a kill. `POLICY=baseline` makes the planner follow the specification's starting policy. Use `stage-2` or
`stage-3` for the later stages: each folder is a complete service on its own.

## Standing the factory up again

The factory is not tied to this problem: the mandates name roles and tools, never the product. To run it on another
problem a team changes the job parameters and the problem settings only.

1. Machine, Band daemon and the four seats: `setup/STANDUP.md` §1–§4 and `setup/CHECKLIST.md` steps 1–11
   (`setup/bandup`, `setup/new-run`, `setup/seatenv` per seat, `setup/seatcheck`, `tools/memgate`).
2. Problem settings and the job: `setup/STANDUP.md` §5 and `setup/mkjob` with a parameters file
   (`setup/params.example.json`).
3. A dry run by the real path on the run machine before the job (`setup/CHECKLIST.md`).
4. Send the job once, then hands off. `setup/vigia` keeps Docker and the room daemon up and restarts a seat that
   stops. After a machine restart: `tools/dfup` and `setup/bandup` (`setup/RESILIENCE.md`).

| Seat | Room name | Harness / model / effort |
|---|---|---|
| lead | df10-lead | Claude Code / claude-opus-5-5 / medium |
| builder | df10-builder | Claude Code / claude-opus-5-5 / high |
| verifier | df10-verifier | Claude Code / claude-opus-5-5 / high |
| auditor | df10-auditor | Claude Code / claude-opus-5-5 / high |

## More

- `FACTORY.md`: design, a bad result caught end to end, cost, and the failures of this run.
- Video and presentation: linked from the submission.
