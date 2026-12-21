#!/bin/bash
# df-boot.sh [--env FILE]   Bring Docker, the room daemon and the four seats back after a machine start.
# Called by df-bandup.service (systemd), by the @reboot cron line and by the desktop autostart entry.
# Safe to run twice (one at a time: flock). Never writes to the room or the repository.
# Exit 0 when bandup says STATUS ok; 1 when it never did; 2 when a daemon runs with the wrong seat config.
ENV=/etc/dark-factory/df.env
[ "${1:-}" = "--env" ] && ENV=$2
if [ -z "${DF_OWNER:-}" ] && [ -r "$ENV" ]; then set -a; . "$ENV"; set +a; fi
: "${DF_FAB:?DF_FAB not set (see df.env)}" "${DF_OWNER:?DF_OWNER not set}"
LOG=${DF_INCIDENT_LOG:-$HOME/df/incidents.log}; mkdir -p "$(dirname "$LOG")"
inc() { echo "$(date -u +%FT%TZ) | $1 | $2 | $3" >> "$LOG"; echo "$1 | $2 | $3"; }
exec 9>"${TMPDIR:-/tmp}/df-boot.lock"; flock -w 600 9 || { echo "another df-boot is running"; exit 1; }
export PATH="$PATH:/usr/local/bin:/usr/bin:/bin"
SKIP=(); [ "${DF_SKIP_DOCKER:-0}" = 1 ] && SKIP=(--skip-docker)

# 1. Docker. With systemd or Docker Desktop it starts by itself: only wait for it (bandup would otherwise
#    start a second dockerd by hand). Without them (DF_SKIP_DOCKER=0) bandup starts it through tools/dfup.
if [ "${DF_SKIP_DOCKER:-0}" = 1 ]; then
  for i in $(seq 1 60); do docker info >/dev/null 2>&1 && break; sleep 2; done
  docker info >/dev/null 2>&1 || inc "machine start: docker not answering after 120 s" "docker info" "continuing; bandup will report it"
fi

# 2. A daemon started by someone else (the Band Desktop app with "Run in background") runs the seats on the
#    operator's own Claude login. Detect it; do not kill it here (the operator decides).
J=$(pgrep -x jamd | head -1)
if [ -n "$J" ] && ! tr '\0' '\n' < /proc/$J/environ 2>/dev/null | grep -qx "CLAUDE_CONFIG_DIR=${DF_SEATS_HOME:-$HOME/.claude-seats}"; then
  inc "machine start: jamd $J runs without the seats' CLAUDE_CONFIG_DIR" "none (operator: quit Band Desktop, kill jamd, rerun df-boot)" "not fixed"
  exit 2
fi

# 3. bandup, retried. bandup itself now waits until the daemon answers (`band preflight --json` says it runs);
#    the retry stays as a second guard for a daemon that is slow to load its seats.
for i in 1 2 3 4 5 6; do
  out=$("$DF_FAB/setup/bandup" "${SKIP[@]}" 2>&1); rc=$?
  head=$(echo "$out" | head -1)
  [ $rc = 0 ] && { inc "machine start" "df-boot: bandup ${SKIP[*]} (try $i)" "$head"; exit 0; }
  sleep 10
done
inc "machine start" "df-boot: bandup ${SKIP[*]} (6 tries)" "$head"
echo "$out"
exit 1
