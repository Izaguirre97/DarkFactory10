# Standing the factory up

Everything a person does to run this factory, in order. No seat does any of it. Times are UTC.
Commands run from the factory folder (the one holding `mandates/`, `mandates_src/`, `tools/`, `setup/` and `job/`);
in a product repository made by `new-run`, the job writer sits in `setup/` instead of `job/`.
Example paths: seats' working folder `/root/run`, product repository `/root/run/product`, problem package
`/root/package` (outside the working folder). `OWNER` is your Band account handle.

## 1. Machine
A machine that does not restart on its own, with Docker, `bash`, `python3`, `git`, Node (for Claude Code), Claude Code
and Band Desktop (its CLI `band` and its daemon `jamd`, which delivers room messages to the seats). Log Claude Code in
with the subscription the seats will use, in its own config folder (for example `CLAUDE_CONFIG_DIR=~/.claude-seats`),
so the operator's own sessions never share it. The problem package needs its own environment for its checker and
browser checks (for a Python package: its `.venv` and the browser it installs).

Start Docker and the daemon with `setup/bandup` (no room argument). It starts `jamd` with a clean environment and
`CLAUDE_CONFIG_DIR` set to the seats' folder (`--seats-config`, default `~/.claude-seats`), so every seat runs on that
subscription. Machine-specific settings go in two variables: `DF_DAEMON_PATH`, the PATH the daemon and the seats get
(Node, Docker and anything the checker needs must be on it), and `DF_DAEMON_ENV_FILE`, a file of `K=V` lines for a
proxy and its certificates. `DF_OWNER` sets your Band owner handle for `bandup` and `vigia`. `DF_SEAT_ENV`, a file
of non-secret `K=V` lines (for example a companion's URL), reaches every seat: `bandup` adds it to the daemon's
environment and `seatenv` (§3) to each seat's settings. Names that look like a secret are refused or skipped.

## 2. Product repository
First the handles, because `new-run` copies the mandates as they are and the seats and the message tool read the
handles from the product's copy. The Seats: line in the shared block of `mandates_src/_shared.md` ships with the
placeholder `@OWNER/df-SEAT`, and `new-run` refuses it. Before a run, `mandates_src/sync --owner OWNER`
(`STATUS ok synced ...`) writes your handles into every mandate; pass the same handles to the job (§5): `mkjob` reads its
default handles from that line in `mandates/lead.md` and warns when the job's handles differ from it.

Then `setup/new-run /root/run/product --remote <URL>` must print `STATUS ok`. It copies `mandates/`, `mandates_src/`,
`tools/`, the operator scripts with this guide and the job writer into the repository, and installs the git hooks
(ownership per seat, closed stages read-only). It refuses mandates that are out of sync with `mandates_src/_shared.md`.
Any later change to a mandate is made in the product repository (`mandates_src/sync` works there too) and committed.

## 3. The four seats
Each seat is a Band agent whose runtime is Claude Code, loaded with its mandate and started in a working folder of its
own, where `seatenv` writes its settings. Set the problem's settings (below) in the shell first: `seatenv` copies them into every
seat. For each SEAT in lead, builder, verifier, auditor, read MODEL and EFFORT from the first lines of
`mandates/SEAT.md`, then, in this order:

    DF_DENY_READ=/root/old-runs setup/seatenv SEAT /root/run/product /root/package TRACK
    band agent create --session df-SEAT --name SEAT --handle df-SEAT \
      --transport claude-code-cli --cwd /root/run/seats/SEAT --runtime-auth subscription \
      --runtime-model MODEL --runtime-effort EFFORT --claude-permission-mode auto \
      --instructions-file /root/run/product/mandates/SEAT.md
    band agent skills none --as OWNER/df-SEAT

The `--name` is the seat's name in the room and must stay `SEAT`: the official layout check matches every seat in the
room download to `mandates/<name>.md`, ignoring case and punctuation, and a seat without its file fails the entry.
`seatenv` prints the folder it prepared (`WORKDIR /root/run/seats/SEAT`): the `--cwd` must be exactly that folder, or
the seat starts without its settings, with no tools, track or permissions. Its `.claude/settings.json` holds the
environment (repository, package, track, tool path) and the permissions: the factory tools, git, docker and python
allowed; web access, the room client, skills, questions to a person, and file tools on the package and on every folder
in `DF_DENY_READ` (earlier runs, old products, notes) denied; Claude Code's automatic memory is off. The package is read only through the job's tools.
The same file carries the seat's Claude Code hooks, all run from the repository's `tools/dfhook`: in every seat, a room
message (any send or reply of the room tools) whose first line is not the header the message tool writes, from the
right seat, with the literal handles of the kind on the second line, is refused before it reaches the room, and the
seat reads why and sends it again; in the builder, a read or listing of the verifier's or auditor's folders
(`verification/`, `audit/`, the tests of an open stage) is refused unless that material was shared or handed over, and
after ten minutes of building without a commit of its own each tool call carries a reminder. A hook that fails lets
the call through; its faults go to `tmp/dfhook-errors.log` in the seat folder.
After any change to a mandate: `band agent instructions set --as OWNER/df-SEAT --instructions-file mandates/SEAT.md`.

Problem settings. The defaults fit the package layout this factory was built for: the specification of stage N in
`challenges/TRACK/spec/stage-N.*` and the official check `PACKAGE/.venv/bin/python -m harness run`, which writes a
`report.json`. For another problem no code is edited; set, before `seatenv` (it prints each one as `ENV NAME=VALUE`):
- `DF_SPEC_PATTERNS`: where the specification of stage N lives, globs relative to `challenges/TRACK` separated by
  `:`, `{n}` for the stage (for example `spec/stage-{n}/spec.md:spec/stage-{n}/samples/*`).
- `DF_SIMULATOR_USE=off`: the one switch that stops the seats using the package's simulator as a test bench (default:
  on). Set it in the shell that runs `seatenv` for the four seats AND `mkjob`; `seatenv` prints
  `ENV DF_SIMULATOR_USE=off` and `mkjob --out` prints `SIMULATOR_USE off`. With it: `dfspec` releases no stage
  material (`DF_STAGE_MATERIAL` is ignored, with a WARN), the job names neither the material nor the simulator's
  command and tells the seats that the measure is modelled from the specification, the simulator's case command
  (`adapters/worldcase`) answers `ERROR` and is denied to the seats' shells together with the material folder, and
  the cycle tool's method says that its readings are then on the seats' own model. The official check (`dfcheck`)
  is not affected. To switch during a run: set it, run `seatenv` again for the four seats, restart the seats, and
  empty the material folder; the job already sent cannot be changed, so decide before the job is written.
- Seats' model: one setting, the file `mandates_src/model` (shipped: the model of the mandates' `Model:` lines).
  `mandates_src/sync --model ID` writes it and the `Model:` line of the four mandates; do it before `new-run` (in a
  product repository: there, then commit). `band agent create --runtime-model` takes MODEL from the mandate, and
  `seatcheck` compares what each seat really ran with it.
- `DF_STAGE_MATERIAL`: a stage's material besides its specification, when the package gives one (for example a simulator
  per stage: `test/world_{n}.py`, plus a file every stage uses without `{n}`), same form as `DF_SPEC_PATTERNS`. When
  stage N opens, `dfspec N` copies the material of stages 1..N, read-only, into one flat folder, `DF_MATERIAL_DIR`
  (default `material/` next to the product repository), which every seat may read and none may write; `mkjob` names
  the files and the folder in the job. Test files (`test_*`, `*_test.*`, `conftest.*`) are never released: the
  supplied checks stay behind the check tool.
- `DF_CHECK_CMD`: the problem's checker, run from the package folder, with `{stage}` `{repo}` `{out}` `{track}`
  `{mode}` `{package}` replaced (for example `python3 checker/run.py {stage} {repo}`). With it, a checker that writes
  no `report.json` is read from the last `claimed stage: N` (or `none`) line it prints, and only when it exits 0
  (`DF_CHECK_CLAIM=report` turns that off; `printed` turns it on for the harness too). The seats only read the claimed
  stage line `dfcheck` prints. `dfpreflight` checks that this command can start; the `.venv` is needed only by the default.
- `DF_SERVE_PROBE`: when a started product is ready: an HTTP path (default `/health`), `cmd:COMMAND`, `exit` for a
  batch or command-line product (its exit code is the answer), or `none` for a product that is not an HTTP service.
- Anything else the seats need that is not a secret: `DF_SEAT_ENV` (§1).

Package layout. Whatever the problem, the package folder must have this shape; `dfspec`, `mkjob`, `dfpreflight`
and `cleancheck` read it, and nothing else of it is required:

    PACKAGE/                          outside the seats' working folder (cleancheck refuses it inside)
      challenges/
        TRACK/                        one folder per track; TRACK is a plain name ([A-Za-z_0-9.-])
          spec/stage-1.md             the specification of stage 1 (default DF_SPEC_PATTERNS: spec/stage-{n}.*)
          spec/stage-2.md             ... one or more files per stage, numbered 1..K without gaps
      .venv/bin/python                only for the default checker (python -m harness); not needed with DF_CHECK_CMD

The number of stages is the number of stage numbers with at least one specification file (`mkjob` refuses a
`stages` that differs; `dfspec` uses it when STATUS.md has no `Stages: K` line). Samples or fixtures a stage gives
go next to its specification and into `DF_SPEC_PATTERNS` (for example `spec/stage-{n}.md:spec/stage-{n}/*`), so
`dfspec N --copy DEST` hands them over with the text. A problem that comes as one document: split it into one file
per stage in this layout before the run; the seats never see the package except through these tools.

A problem with no official checker. `DF_CHECK_CMD` must still name a command, because the builder's READY needs a
check receipt that claims the stage (gate 2). Write a small check that answers only what is mechanical, run from the
package folder, that prints `claimed stage: N` (or `claimed stage: none`) as its last such line and exits 0 when it
completed. For example `DF_CHECK_CMD='sh smoke.sh {stage} {repo}'` with `PACKAGE/smoke.sh`:

    s=$1; r=$2; k=1
    while [ "$k" -le "$s" ]; do [ -d "$r/stage-$k" ] || { echo "claimed stage: none"; exit 0; }; k=$((k+1)); done
    docker build -q "$r/stage-$s" >/dev/null 2>&1 || { echo "claimed stage: none"; exit 0; }
    echo "claimed stage: $s"

(for a product that is not a container, replace the build with the stage's own start or test command from its
RUN.md). Keep it free of the specification's content: it is a smoke check, not an answer key. Set
`quality.simulator` to `"none"` in the job unless the problem ships a measuring tool, and `DF_SERVE_PROBE` to
`exit` or `none` for a product that is not an HTTP service.

What still holds without an official checker: every gate reads git and the local receipts of the tools, so the order of a stage (open, define,
build, judge, close), ownership of paths, the holdout of the verifier's tests from the builder, the limit of BLOCKs
and the record of every verdict are enforced exactly as before. What changes is who decides that a stage meets its
specification: the verifier's statement list and its own tests in `stage-N/tests/` (unseen by the builder until
the stage closes) stand in for the official suite, with the auditor's independent checks as input; and once a stage
closes, the ratchet replays the HTTP traffic of those tests on every later stage (for a product served over HTTP;
otherwise nothing is sealed), so closed behaviour cannot silently regress. The claim
in the check receipt then only says "it builds and starts", and the delivered result is as good as the verifier's
tests: say so in FACTORY.md.

A track whose checker needs a model key (a model proxy, a provider key): the key never goes into the room, the
job, a mandate, `DF_SEAT_ENV` or a seat's settings. Put it in a file outside the run's folders, readable by you only
(`install -m 600 /dev/null /root/keys/check.env`, then add `MODEL_KEY=...` with an editor), and set
`DF_CHECK_ENV_FILE=/root/keys/check.env` before `seatenv`. The seats get only that path; `seatenv` refuses a file
that is not mode 600 or sits inside the run, and denies the seats' file tools on it; `dfcheck` alone reads it, passes
its variables to the checker process only, and masks their values in what it prints. The seats run as your user, so
this keeps the key out of their context and their records, not out of a determined seat's reach: use a key that is
limited to this run and revoke it after delivery.

Band permissions at the minimum, per seat: `band agent access show --as OWNER/df-SEAT`, and for every grant other
than reading and writing its own room, `band agent access set --as OWNER/df-SEAT --grant GRANT=off --chats own`.

## 4. Room and checks
1. Create a room in the Band web app with exactly the four seats (rooms cannot be created from the CLI). Its id is
   the last part of the room's URL; `band room list` shows it too.
2. Send a test message to the four in a throwaway room, then `setup/seatcheck /root/run/product --since <UTC>`:
   `STATUS ok 4 seats match` (each seat loaded its mandate and runs its declared model).
3. Put the problem package in `/root/package`, then `setup/cleancheck /root/run /root/run/product /root/package`:
   `STATUS ok machine clean`.
4. In each seat folder, with its environment (`source /root/run/seats/SEAT/seat.env`), `dfpreflight SEAT`: every
   line `OK`.
5. `tools/memgate ~/.claude-seats /root/run/seats/* /root/run/product`: `STATUS ok` (no memory, CLAUDE.md, skills,
   agents or commands that the mandates do not show).

## 5. The job
Copy `job/params.example.json`, fill it in (track, stages, handles, the product's form, the quality instrument if
the problem defines a measure, `"none"` if it ships none), then `job/mkjob params.json --out JOB.md`. The example's
handles are the placeholder `@OWNER/df-SEAT`: write yours, or remove `handles` and `mkjob` takes the four from the
`Seats:` line of the mandates next to it (it warns while a placeholder is left). `mkjob` refuses a stage count different
from the package's; for a rehearsal on fewer stages add `--no-validate` and check the text by hand.

The job's check, specification and serving tools follow the problem settings of §3; `mkjob` counts the stages with
the same `DF_SPEC_PATTERNS`, so set it in the shell that runs `mkjob` too.

## 6. The run
1. Start recording the room on screen; start `setup/vigia ROOM --repo /root/run/product` in its own terminal.
2. At the start of a usage window, send JOB.md to the room as the only human message
   (`band room send ROOM --mention` each seat, or paste it). From then on nobody writes to the room or the repository.
3. After a machine restart: with `setup/boot/` installed, systemd (or cron) brings back Docker, the daemon and the
   watch; otherwise `setup/bandup ROOM`, then start the watch again. `setup/RESILIENCE.md` covers start at boot, the
   operator on call, the restart drill (`setup/drill`) and what to decide when a seat cannot be resumed.

## 7. Delivery
Stop the watch and copy `incidents.log` into the repository; export the room as `room.json` (Download full session)
and run `setup/scanroom room.json`; `setup/seatcheck` again since the job's time; record usage; write `FACTORY.md`
from `setup/FACTORY_TEMPLATE.md`. `setup/CHECKLIST.md` is the operator's full list, step by step.
