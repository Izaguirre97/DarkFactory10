# Run checklist (before, during, delivery)

Everything a person does. The operator does it, never a seat. `STANDUP.md` explains each command; this is the order.
**Write every time in UTC** (`date -u +%Y-%m-%dT%H:%M:%SZ`): git, the room, the job and the incident log all use it.

Example paths: seats' working folder `/root/run`, product repository `/root/run/product`, problem package
`/root/package` (outside the working folder), old runs and notes `/root/old-runs`. `OWNER` is your Band owner handle.
Keep the output of every check marked **(save)** in `/root/run/evidence/`: it goes into FACTORY.md.

## Before the kickoff (no task yet)
1. Run machine: one that does not restart on its own, with Docker, Band, Node, Claude Code, `bash`, `python3` and
   `git`. If the delivered run uses another machine than the rehearsals, repeat this whole list there with a toy run.
2. `setup/bandup` with `DF_OWNER` set: Docker and the room daemon up, on the seats' own subscription folder.
3. Handles first (STANDUP §2): `mandates_src/sync --owner OWNER` (the shipped placeholder `@OWNER` is refused by
   `new-run`). Then `setup/new-run /root/run/product --remote <URL of the delivery repository>`: `STATUS ok`.
4. For each seat, in this order (STANDUP §3): `DF_DENY_READ=/root/old-runs setup/seatenv SEAT ...`, then
   `band agent create ... --cwd /root/run/seats/SEAT ...` with the model and effort of the mandate's first lines, then
   `band agent skills none --as OWNER/df-SEAT`. The `--cwd` must be the folder `seatenv` printed.
   Every shell command of a seat runs under `tools/memcap` (one process over `DF_MEM_CAP_GB`, 6 GB by default, is
   killed alone; set it before `seatenv` for a machine with less memory). The verifier's audit wait comes from
   `DF_AUDIT_WAIT_MIN` / `DF_AUDIT_WAIT_MAX` (30 / 90 min).
5. Band permissions at the minimum per seat: `band agent access show --as OWNER/df-SEAT` and, for every grant other
   than reading and writing its own room, `band agent access set ... --grant GRANT=off --chats own`. A seat cannot add
   agents, post as the owner, stop or restart others, change instructions, create routines or read other chats.
   **(save)** the four `show` outputs.
6. Room: created in the Band web app with exactly the four seats and no other agent.
7. `setup/seatcheck /root/run/product --since <UTC of a test message in a throwaway room>`: `STATUS ok 4 seats match`.
   **(save)**
8. `tools/memgate ~/.claude-seats /root/run/seats/* /root/run/product`: `STATUS ok` (it also looks in every folder
   above those, where Claude Code loads a CLAUDE.md from, and in `/etc/claude-code`). The run you submit starts with
   saved memory empty: a global CLAUDE.md, a rule file or a skill a seat loads counts as part of its mandate, and
   memory from rehearsals is human input the room does not show. `seatenv` turns the seats' automatic memory off, so it
   stays empty during the run. **(save)**
9. If the package has an offline layout check (`harness check REPO --track TRACK` with the default checker), run it on
   a test repository with any stage-1: it complains only about `room.json`. Then put the full-session download of a
   rehearsal room in which two seats answered each other as `room.json` in that test repository and run it again: 0
   problems. That proves the room shows each seat under the name of its mandate file (the Band agent's name is `lead`,
   `builder`, `verifier`, `auditor`, matched ignoring case and punctuation) and that the room's `@handle` exchange is
   read in both directions. Without such a check, skip this step.
10. Restart drill (once, toy room; `setup/RESILIENCE.md` §1 and §5): install `setup/boot/` (`sudo setup/boot/install.sh`,
    then `/etc/dark-factory/df.env`), reboot and check it all comes back, or run `tools/dflock -- setup/drill --yes`;
    **(save)** either result. Then the live seat test: with a seat in a turn, kill the daemon and the seats, run `setup/bandup ROOM
    --dry-run`, read it, then run it without `--dry-run`. Write down whether the message is delivered again and whether
    the seat keeps its conversation. Check by hand that `band inbox --as OWNER/df-SEAT --room ROOM --json-lines` prints
    one JSON line per unsettled message and none on an empty queue, and that reading it settles nothing.
11. Presentation material ready before the run: `setup/PRESENTATION_TEMPLATE.md` and `setup/VIDEO_SCRIPT.md` filled with
    the factory's design; only the run's figures stay to add.

## When the task is published
12. Put the package in `/root/package` (outside the working folder), in the layout of STANDUP §3
    (`challenges/TRACK/` with one or more specification files per stage, numbered 1..K); check that its checker runs
    (`.venv/bin/python -m harness --help` for the default) and where each stage's specification lives.
    Read the problem's own instructions again for anything that differs from the rehearsals: a stage file other than
    the specification, a companion service or model, an extra file in the delivery. Another layout or checker: set the
    problem settings of STANDUP §3 (`DF_SPEC_PATTERNS`, `DF_STAGE_MATERIAL` for a stage file the guide says to open
    when its stage starts, `DF_CHECK_CMD`, `DF_SERVE_PROBE`, `DF_SEAT_ENV`) and run `seatenv` again for the four seats
    (set the same values in the shell that runs `mkjob`). No official checker: write the smoke check of STANDUP §3 ("A problem with no
    official checker"), point `DF_CHECK_CMD` at it and set `quality.simulator` to `"none"`; the verifier's own tests
    then decide each stage, and FACTORY.md says so. Does the checker need a key? It goes in `DF_CHECK_ENV_FILE` (mode 600),
    never in the room, the job or a seat's settings.
13. `setup/cleancheck /root/run /root/run/product /root/package`: `STATUS ok machine clean`. If it lists something,
    remove it and run again: no rehearsal products, package or temporary files within the seats' reach.
    `--clean` removes the old `df*` temporaries (an hour old or more, never locks) and the package's `__pycache__`
    itself; with other jobs on the machine, leave newer ones to their owners.
14. Quality instrument and `params.json`. Look in the package (the track folder, its tests and the guide) for a
    simulator or tool that computes the measure. A command goes in `quality.simulator`. If it is a library, it needs a
    wrapper that takes the service URL and a case and prints, as its last line, the JSON `dfquality` reads (`value`,
    `valid`, `bound`); who may write that wrapper is a kickoff question (a person writing track-specific code before
    the run can read as steering), and until it is answered nobody writes it. Only with no instrument, `"none"`. See how the official scoring treats a case
    below the baseline: if it floors it at 0 instead of subtracting, set `"clamp": true`. Then fill `params.json`
    (template `job/params.example.json`); `run_ends` is at the latest the delivery deadline minus 6 hours, and close to the
    run's expected length: a far end leaves every stage clock idle. `run_hours` instead gives that length counted from the
    job's creation (write the job just before the room opens). `stage_weights`, one positive number per stage (for
    example the stages' share of the score), shares the time left by weight instead of equally.
    `job/mkjob params.json --out JOB.md` checks the track and stage count against the package and refuses unknown
    parameter names and a past `run_ends`.
    Reconcile the instrument before the job: with the package's reference product, or two trivial policies, measure 3
    cases with the official scorer and with `dfquality` (same `--clamp`); each case's score must agree within 0.5
    points. If the package states the baseline (a scorer mode or a reference command), check the product's base mode
    against it: `dfquality ... --base-ref 'CMD {case}'` prints `BASEREF n of n` and no `FAILED ... differs from
    reference`. Keep both outputs in the repository and cite them in FACTORY.md; if they disagree, do not send the job.
15. `dfpreflight SEAT` in each seat folder with its `seat.env`: every line `OK`, free space included (20 GB minimum).
16. Usage window: the four seats share one subscription. Note the time the window opens and what `/usage` shows
    **(save)**; send the job at the start of a window and spend nothing else on that subscription during the run.
17. Start recording the room on screen before sending the job, until the REPORT.
18. Start the watch in its own terminal: `setup/vigia ROOM --repo /root/run/product`. Only one per incident log.
19. Send JOB.md to the room as the only human message and write down the UTC time. From here, hands off: no person
    writes to the room or commits. The job names the specification files of every stage; the Lead opens each one only
    when its stage starts and pastes its full text into the STAGE handoff. Never send the job again (a second dispatch
    is a rerun), nor "continue", an answer or a hint (steering).

## During
20. Only watch. The watch restarts Docker and the daemon if they fall, and a seat with an unsettled message and no
    live process, with a growing wait. After a machine restart: with `setup/boot/` installed nothing to do but check
    (RESILIENCE.md §3); otherwise `setup/bandup ROOM`, then start the watch again. A seat that cannot be resumed: §4.
21. Incident log (`~/df/incidents.log` or `DF_INCIDENT_LOG`): one line per action with UTC time, cause, command and
    result. Anything you do by hand (restarting the watch, freeing disk) you add in the same format. Forbidden: writing
    to the room, `band send` or `band reply` as a seat, or prompting a seat outside the room. If `band restart` does not
    resume a seat, do not improvise: decide between delivering the partial run and a new run in a new room and repo.
22. Operator cut at T−6 h (T = delivery deadline, UTC). If no REPORT has come by then, stop the watch, log the cut and
    deliver what is in git (steps 23 to 37). The job's Run ends time tells the Lead the same.

## Delivery
23. Stop the watch and copy the incident log into the repository as `incidents.log`.
24. Room: in the Band console, ⋮ → Download → **Download full session** (never the filtered one, never a file built
    from the API), saved unchanged as `room.json` at the root. Check the message count matches the room.
25. `setup/scanroom room.json`: `STATUS ok`. If it finds something, redact it, rotate the credential and
    declare it in FACTORY.md.
26. `setup/seatcheck /root/run/product --since <UTC of the job>`. **(save)**
27. Record usage as `usage.json`, tokens per model (with the default checker: `harness usage /root/run --home
    ~/.claude-seats --out /root/run/product/usage.json`). `--home` keeps your own sessions out: by default it reads every
    `~/.claude*` folder, and any session of yours that named the run folder would count. Read the `counted` lines and
    leave out with `--exclude <session id>` every session that was not a seat's in this run (a rehearsal in the same
    folder: use a fresh run folder for the submitted run). Every model in it must be a `Model:` line of a mandate.
    The user walk tool's judge sessions (`claude -p` started by `dfwalk`, working folder `<git dir>/df/walk`) are part of
    the factory: keep them, and name them in FACTORY.md.
28. README.md: who ran it, track, the stage reached, and how to read the repository (where the factory, the room, the stage
    folders and the evidence are).
29. FACTORY.md from `setup/FACTORY_TEMPLATE.md`, with the REPORT and git (`dfreport`): seats and models, design choices
    and their cost, measured time and spend, each BLOCK and what it changed, one bad result caught end to end, the
    operator's tools and incidents, what was tried and failed, and the saved outputs of this list.
30. Commit as `setup`, skipping the hooks only for room.json, usage.json, incidents.log, README.md, FACTORY.md and
    `evidence/`: `git -c core.hooksPath=/dev/null commit`. Never touch `stage-N/`.
31. No `stage-N/.git`, link or submodule; the package's offline layout check, if it has one (step 9), reports nothing.
32. `grep -rIE '(sk-|ghp_|AKIA)[A-Za-z0-9]{10,}'` finds nothing; no reference material or private path in the repo.
33. Push to the delivery remote.
34. In a fresh clone: the offline layout check again (if any), then the official check on every stage (with the
    default checker `harness run --track TRACK --repo <clone> --all --mode isolated`; otherwise `DF_CHECK_CMD` per
    stage); every folder you deliver claims its stage. **(save)**
35. In a clean environment, follow each stage's RUN.md by hand from the clone, then use the stage's interface in a
    browser at phone and desktop width. This hand check of stage-1 is the last delivery check (unrelated to `dfgate 3`)
    and what lets every other folder count.
36. Read `room.json`: the reciprocal `@handle` exchange between two seats is there, and no history was rewritten.
37. Video: the room recording (step 17) with the design, the cost, a bad result caught and the stage reached, following
    `setup/VIDEO_SCRIPT.md`. Presentation from `setup/PRESENTATION_TEMPLATE.md`. Deliver the repository URL, the
    presentation and the video, then keep the receipt **(save)**.
