# Resilience: surviving a machine restart during the run

The submitted run lasts 7 to 11 hours with nobody writing to the room. A machine restart kills Docker, the room
daemon `jamd` and every seat process. This page says how the machine brings them back by itself, what the watch
does, what the operator may and may not do, and what to decide when a seat cannot be resumed.

Files: `boot/` next to this page (start-at-boot units and scripts) and `drill` (the restart drill of section 5).
Figures come from a restart drill on a development machine: after `kill -9` of the daemon and Docker, one `bandup`
brought everything back in about 19 s (16 s of it starting Docker).

## 1. Start at boot

Three paths, from most to least preferred. Each one ends in the same two steps: `df-boot.sh` (Docker, `jamd`
started by `setup/bandup` with the seats' configuration, four seats listed) and then `df-vigia.sh` (the watch on
the run room). Both read one file, `/etc/dark-factory/df.env`, so systemd, cron and a desktop session start the
same thing.

| File | Goes to | What it is |
|---|---|---|
| `boot/df.env.example` | `/etc/dark-factory/df.env` (mode 600) | `DF_FAB`, `DF_OWNER`, `DF_ROOM`, `DF_REPO`, `DF_SEATS_HOME`, `DF_DAEMON_PATH`, `DF_DAEMON_ENV_FILE`, `DF_INCIDENT_LOG`, `DF_DAEMON_LOG`, `DF_SKIP_DOCKER`, `HOME` |
| `boot/df-boot.sh` | `/usr/local/sbin/` | Waits for Docker, refuses a `jamd` without the seats' `CLAUDE_CONFIG_DIR`, runs `bandup` up to 6 times until `STATUS ok`, logs one incident line |
| `boot/df-vigia.sh` | `/usr/local/sbin/` | `exec setup/vigia $DF_ROOM --repo $DF_REPO ...`; does nothing while `DF_ROOM` is empty, after the operator cut, or when a watch already runs |
| `boot/systemd/df-bandup.service` | `/etc/systemd/system/` | Oneshot at boot, after `docker.service` |
| `boot/systemd/df-vigia.service` | `/etc/systemd/system/` | The watch, `Restart=always` |
| `boot/cron/df-crontab` | root's crontab | `@reboot` fallback plus a 5-minute "is the watch alive" line |
| `boot/desktop/*` | user session | Docker Desktop variant: user units or an autostart entry |
| `boot/install.sh` | run once as root | Installs and enables all of the above on a systemd machine |
| `drill` | stays in `setup/` | Restart drill before the run: kills the daemon (and Docker), times the recovery by `bandup` (section 5) |

### 1.1 Linux PC or VM with systemd (preferred)

```sh
sudo boot/install.sh                       # enables docker, containerd, df-bandup, df-vigia; adds the cron lines
sudo $EDITOR /etc/dark-factory/df.env      # paths, owner; DF_SKIP_DOCKER=1
# after the room is created (CHECKLIST step 6):
sudo sed -i 's/^DF_ROOM=.*/DF_ROOM=<chat id>/' /etc/dark-factory/df.env
sudo systemctl start df-bandup df-vigia
systemctl status df-bandup df-vigia; journalctl -u df-vigia -f
```

Why the units look the way they do:

- **Docker belongs to systemd** (`systemctl enable docker containerd`), and `DF_SKIP_DOCKER=1` makes `bandup` and
  `vigia` pass `--skip-docker`. Without it, `bandup` would start a second `dockerd` by hand (through `tools/dfup`)
  while systemd's is still starting.
- **`KillMode=process` on both units.** `bandup` starts `jamd` as a child, and `jamd` starts the seats. With the
  default `control-group`, restarting the watch (`Restart=always`) or stopping the oneshot would kill the daemon
  and any seat in a turn. With `process`, only the script itself is stopped.
- **`RemainAfterExit=yes` on the oneshot**, so the daemon it started is not cleaned up when the script ends.
- **`ExecCondition` on the watch**: no run room yet (`DF_ROOM` empty) or the operator cut (`~/df/WATCH_STOPPED`
  exists) means the unit is skipped, not failed, and `Restart=always` does not loop.
- **`StartLimitIntervalSec=0`**: systemd never stops restarting the watch.
- **`df-boot.sh` retries `bandup`** (up to 6 times, 10 s apart). `bandup` now waits until the daemon answers
  (section 6, L1, fixed); the retry stays as a second guard for a daemon slow to load its seats.
- The environment of `jamd` (and so of the seats) is not the unit's: `bandup` builds it from `DF_DAEMON_PATH`,
  `DF_DAEMON_ENV_FILE` (proxy, certificates) and `DF_SEATS_HOME`. Put Node, Docker, git, python3 and the
  checker's needs on `DF_DAEMON_PATH`. systemd and cron have no operator shell: nothing is inherited.

Machine settings for the run (in `install.sh` where possible): no sleep or suspend, no unattended upgrades or
reboots, BIOS "restore power after AC loss = on" on a PC. On a VM: start the VM when the host starts
(`virsh autostart`, or the hypervisor's equivalent), and no preemptible or spot instance.

### 1.2 cron fallback

`boot/cron/df-crontab` works alone on a machine without systemd and next to the units without harm:
`df-boot.sh` holds a lock and changes nothing when all is up, and `vigia` refuses a second watch on the same
incident log. `@reboot` waits 90 s (systemd goes first), runs `df-boot.sh`, then the watch under `nohup`; a line
every 5 minutes starts the watch again if it died. Output goes to `~/df/boot.out` and `~/df/vigia.out`.

### 1.3 Development container

No systemd as PID 1 and no cron daemon: nothing starts at boot. After every restart (about four a day) run
`setup/bandup` and start the watch by hand, as `CHECKLIST.md` says. The submitted run never runs here.

### 1.4 Desktop PC with Docker Desktop

- Docker Desktop owns Docker: `DF_SKIP_DOCKER=1`. Turn on "Start Docker Desktop when you sign in". On Linux it is a
  user unit: `systemctl --user enable docker-desktop`.
- Install `boot/desktop/df-boot.user.service` and `df-vigia.user.service` in `~/.config/systemd/user/`,
  `df.env.example` as `~/.config/dark-factory/df.env`, the two scripts in `~/.local/bin/`, then
  `systemctl --user enable df-boot df-vigia` and `sudo loginctl enable-linger $USER`.
- If Docker Desktop will not start without a graphical login, turn on **automatic login** for the run user and use
  `boot/desktop/df-autostart.desktop` (a terminal that runs `df-boot.sh` and then the watch) instead.
- **Band Desktop app**: turn **off** Settings > General > "Run in background" and do not leave the app open on the
  run machine. Otherwise the app starts its own `jamd` at login, without the seats' `CLAUDE_CONFIG_DIR`, and the
  seats would run on the operator's Claude login. `df-boot.sh` detects that case, logs it and exits 2.
- Screen recording of the room (STANDUP §6) does not survive a restart either: put the recorder in autostart, or
  rely on the room export (open question for the kickoff).

## 2. What the watch does

`setup/vigia ROOM --repo REPO` (via `df-vigia.sh`) runs `bandup ROOM --backoff` every 60 s:

1. Docker answers, or it is started (only without `--skip-docker`); a stale `/var/run/docker.pid` is removed.
2. `jamd` runs, or it is started with the seats' configuration and a clean environment.
3. An orphan `.git/index.lock` (no git process, older than 60 s) in the product repository is removed.
4. For each seat: unsettled messages in the run room (`band inbox --as OWNER/df-SEAT --room ROOM --json-lines`) and
   whether the seat's process **for that room** is alive: the `pid=` of the seat's `default-ROOM` row in
   `band sessions --as OWNER/df-SEAT` must be a running process (only when the sessions cannot be read does any
   process with `--name SEAT` count). A seat with an unsettled message and **no** live process, still so 10 s
   later, gets `band restart --as OWNER/df-SEAT --host-session default-ROOM`, with a growing wait between restarts
   of the same seat (2, 4, 8, then 10 minutes at most). That also covers a usage window that ran out.
5. A seat with an unsettled message, a live process and no commit **of its own** for 20 minutes (author
   `SEAT@factory.local`; the repository's last commit while the seat has none) is written down once per
   20 minutes, never restarted (that would cut a turn; `--restart-stale` is off). Commits of the other seats do
   not hide a silent one.
6. It prints only changes, and writes every action to the incident log. It never writes to the room or the repo.

What it does **not** do (section 6): it cannot make Band deliver again a message that was already handed to a seat
when the machine died (L2), and it cannot tell a crash leftover from a turn that ended without settling (L4).

## 3. Operator on call during the run

From the job message on, the operator touches the machine, never the room.

**Allowed** (each one logged by hand in the incident-log format): power and network of the machine; starting,
stopping or restarting the watch and `df-boot.sh`; `systemctl` on docker, df-bandup, df-vigia; freeing disk
(`docker system prune` of images not in use by the run); reading anything (`band list`, `band inbox`,
`band sessions --as`, `journalctl`, `git log`, the daemon log).

**Forbidden**: writing to the room; `band send`, `band reply`, `band ack` or `band room send`; prompting a seat
outside the room; `band runtime new-conversation`, `interrupt` or `compact`; committing to the product repository;
changing mandates or seat settings.

**Rhythm**: a look at least every 90 minutes, and within 10 minutes of any known power or network event:

```sh
systemctl is-active docker df-bandup df-vigia      # all "active"
tail -n 20 ~/df/incidents.log                      # what the watch did
band list | grep df-                               # four seats, Connected
git -C /root/run/product log --oneline -5          # the run is moving
```

**After a machine restart**: with the units installed, nothing to do. Within 10 minutes check that
`df-bandup` is active (exited 0), the watch is running and the incident log has `machine start | df-boot ... |
STATUS ok`. If not: `sudo /usr/local/sbin/df-boot.sh; sudo systemctl restart df-vigia`, and log it.
Then watch for section 4.

**Cut at T−6 h** (CHECKLIST step 22): `touch ~/df/WATCH_STOPPED; systemctl stop df-vigia`, log the cut,
deliver from git.

## 4. When a seat cannot be resumed

A seat **cannot be resumed** when any of these holds for a seat of the run room:

- three `band restart` of the watch for the same seat with the message still unsettled afterwards, or the watch
  waiting at the 10-minute cap;
- the daemon log says `re-deliver failed ... It stays pending` for a run-room message to that seat, and in the next
  30 minutes the room shows no message from that seat and the repository no commit;
- Band shows "Couldn't reopen the last conversation" for the seat after a restart;
- the run room shows no new message and the repository no commit for 45 minutes after the machine came back, with
  the four seats listed and the watch running.

Then, without touching the room:

1. Write one incident line: `manual: seat SEAT cannot be resumed (<which condition>)`, with the evidence (message
   id, daemon log line).
2. If the cause is a usage window that ran out, wait for it: the watch keeps retrying. This is not "cannot be
   resumed" until the window has renewed and the conditions still hold.
3. Otherwise compute R = (T − 6 h) − now.
   - **R ≥ 8 h and quota left for a full run**: start a new run in a **new room and a new repository** (STANDUP
     §2 to §6, fresh JOB.md). Keep the first room and repository untouched as evidence; FACTORY.md states both.
   - **Otherwise**: deliver the partial run. Stop the watch, log the cut, deliver what is in git (CHECKLIST 23 to
     37), and say in FACTORY.md where and why the run stopped.
4. Never "help" the run: no message to the room, no `ack` of the stuck message, no new conversation for the seat.

Open for the kickoff: whether a `band restart` by the watch after a crash counts as an
intervention.

## 5. Restart drill and the live seat test

Before the run, on the run machine, once (CHECKLIST step 10), in a **toy room**:

1. With the units installed, `systemctl reboot` with no run: after boot, without logging in, check
   `systemctl status df-bandup` (exited 0), `docker info`, `band list` (four seats Connected), and the
   `machine start` line in the incident log. Time it.
   Without the units, or as a quick check: `setup/drill` (prints what it would kill), then
   `tools/dflock -- setup/drill --yes [--skip-docker] [--room ROOM]`. It refuses while a seat is busy or a container
   runs, kills `jamd` (and `dockerd` unless `--skip-docker`), runs `bandup` until `STATUS ok`, prints the recovery
   time and logs a `restart drill` line. It never writes to the room and never restarts a seat.
2. **Live seat test** (the part the drill cannot do, since it refuses a seat in a turn):
   1. Toy room with the four seats; send the toy job; wait until the Builder is in a turn (a `claude --print ...
      --name builder` process using CPU; the room shows its activity). Note the UTC time and the id of the message
      that started the turn (`band inbox --as OWNER/df-builder --room ROOM --json-lines`: one line, its
      `message_id`).
   2. Power-cut model: `sudo systemctl reboot` (or `kill -9` of `jamd`, `dockerd` and every seat process).
   3. Do nothing. Let systemd and the watch bring everything back. Note the times of: `jamd starting`,
      `re-delivering un-acked queue`, `re-deliver failed` or the seat's first new activity, any `band restart` of
      the watch.
   4. Record: (a) is the message delivered again (new turn on the same `message_id`) or does the log say
      `re-deliver failed ... stays pending`; (b) the seat process after restart: `--resume <uuid>` with the same uuid
      as before (`band sessions --as OWNER/df-builder`), and does its next turn refer to work from before the cut
      (it keeps its conversation); (c) does it repeat work already committed (duplicate commits, a second READY);
      (d) does `band inbox` still list the message, and does it settle by itself; (e) does the watch restart the
      seat, and does that change (a); (f) time from power-on to the first new room message.
   5. If (a) is "stays pending" and nothing moves for 30 minutes: that is section 4, and it is the expected case
      today. Write it down; it decides whether the submitted run needs a protocol-level wake (another seat
      re-sending after a silence) before the submitted run.
   6. Check by hand that `band inbox --as OWNER/df-SEAT --room ROOM --json-lines` prints one JSON line per unsettled
      message, nothing for an empty queue, and that reading it twice settles nothing (confirmed on existing
      queues).

## 6. Known limits

Status: L1 and L3 are fixed in `bandup` (tested in `tools/tests/test_setup.sh`); L2, L4, L5 and L6 are open.

- **L1. The first `bandup` after starting `jamd` could report a failure. Fixed.** `band preflight` exits 0 even
  when the daemon is down (its JSON says `"daemon": {"kind": "down"}`), so `bandup` used to read the seat list
  before the socket answered (`STATUS fail seat list not readable`, then `STATUS ok` seconds later). Now `bandup`
  counts the daemon as up only when `band preflight --json` says `daemon.kind` is `running`, or, without JSON, when
  `band list` exits 0; it waits up to 30 s for that after starting the daemon. `df-boot.sh` still retries.
- **L2. A message already handed to a seat is not delivered again.** On every daemon start (10 starts, 6 messages,
  12–13 Dec) `jamd` logged `re-delivering un-acked queue` and then
  `re-deliver failed err=runtime: Band cannot verify that this request was not submitted. It stays pending.`
  Those messages stay in `band inbox` for days. A `band restart` is not known to change that. **Open**: section 4
  is the answer until the live seat test (section 5.2) says otherwise.
- **L3. Idle seat processes counted as alive. Fixed.** On start, `jamd` spawns `claude --print ... --resume <uuid>
  --name SEAT` for sessions with un-acked messages, in **any** room, and they sit idle. `bandup` used to match seat
  processes by `--name` only, so an idle process for another room hid a dead seat in the run room. Now the live
  process is the `pid=` of the seat's `default-ROOM` row in `band sessions --as OWNER/df-SEAT`; `pid=-`, no row or a
  pid that is not running means no live process. Only when the sessions cannot be read does `--name` decide.
- **L4. Unsettled without a crash.** `jamd` logs `runtime turn ended with its inbound message still queued;
  operator attention required` when a seat's turn ends without settling its message. Such messages look exactly
  like a crash leftover to the watch: it restarts the seat, with the growing wait, to no effect. **Open**: read
  the daemon log before deciding section 4.
- **L5. Seat instructions are read from disk at every runtime start.** After each daemon start `jamd` logged
  `agent starting without its instructions: the instructions file could not be read ... path=.../mandates/builder.md
  ... starting on the fallback instruction; the agent page and the room say why` for runtimes whose run folder had
  been moved. During the run, never move, rename or delete the product repository or its `mandates/`: a restart
  would bring the seat back without its mandate. **Open** (an operator rule, not a fix).
- **L6. `STATUS ok` does not mean the seats are connected.** `bandup` checks that the four handles are listed; right
  after the start they were listed as `Stopped running=false` and became `Connected` a few seconds later. **Open**:
  check that `band list` shows `Connected` (section 3).

## 7. Incident log

One file per run (`DF_INCIDENT_LOG`, default `~/df/incidents.log`), copied into the repository at delivery and
cited in FACTORY.md. One line per action, four fields separated by ` | `:

```
UTC time (ISO 8601, Z) | cause | command | result
```

- Written by `bandup`, `vigia`, `df-boot.sh` and `drill`. The operator adds by hand every action he takes, in the same
  format, with the cause starting `manual:`.
- `command` is the exact command, or `none (observed only)` / `none (operator decision)`.
- `result` is `rc=N`, `removed`, `noted`, the first status line, or the decision taken.
- Never edited or reordered; a correction is a new line.

```
2026-12-13T08:41:35Z | stale docker pid file, no docker daemon | rm /var/run/docker.pid | removed
2026-12-13T08:41:39Z | room daemon not running | jamd | rc=0
2026-12-13T08:42:03Z | watch started | vigia 0c5c08e2-... | interval 60 s
2026-12-13T11:22:42Z | seat builder: unsettled message, live process, no commit for 20 min | none (observed only) | noted
2026-12-16T03:12:40Z | machine start | df-boot: bandup --skip-docker (try 2) | STATUS ok
2026-12-16T04:05:00Z | manual: seat builder cannot be resumed (re-deliver failed msg=2ae6a939, 30 min no activity) | none (operator decision) | partial run: R=3 h < 8 h
```
