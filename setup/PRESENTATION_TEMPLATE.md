# Presentation template (8 slides, about 5 minutes)

The guide asks the presentation and the video to explain the factory's design, what it cost, a bad result it caught
and the stage it reached. They do not replace FACTORY.md. Every figure comes from the REPORT, git, usage.json or
the incident log; write its source in the speaker notes. Fill the [brackets]; leave nothing invented.

1. **Title.** Team, track, stage reached, total time, total spend.
2. **One message in, a product out.** The job is the only human input: show its first lines and the time it was sent,
   then the REPORT's time. Four seats: Lead (order of stages, readings, closing), Builder (only seat that writes
   product code), Verifier (only seat that passes or blocks), Auditor (independent probes and the interface).
3. **How work moves.** Six kinds of message (STAGE, READY, VERDICT, AUDIT, NOTE, REPORT); every message follows a
   commit of its sender; gates in tools, not in prose. A diagram of one stage: STAGE → statement list and register →
   build → READY → verdict with the audit → close.
4. **Why it is generic.** The mandates name roles and tools, never the problem; the specification arrives in the job.
   What a team changes for another problem: [the job parameters, the checker command].
5. **A bad result caught.** One BLOCK from the run, end to end: the statement, the failing command, expected and actual,
   the Builder's fix, the PASS that followed. [stage, revision, times].
6. **What it cost.** Time per stage, tokens and spend per model (usage.json), BLOCKs per stage, the incident log in one
   line. What we chose and paid for: [two choices and their measured cost, from FACTORY.md].
7. **What we tried that failed.** Two lessons from rehearsals that changed the factory, each with its measure.
8. **Result.** Stages that claim their stage in isolated mode, the quality measure per stage against the baseline, a
   screenshot of the interface at phone and desktop width, and where to read more (FACTORY.md, room.json).
