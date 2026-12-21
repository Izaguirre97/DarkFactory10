#!/bin/bash
# df-vigia.sh [--env FILE]   Start the watch (setup/vigia) for the run room in the foreground.
# Used by df-vigia.service and by the cron fallback (under nohup). A second watch on the same incident log
# exits at once with code 1 (vigia's own guard), so systemd and cron can both try without harm.
# Exit 0 without doing anything while DF_ROOM is empty (no run room yet).
ENV=/etc/dark-factory/df.env
[ "${1:-}" = "--env" ] && ENV=$2
if [ -z "${DF_OWNER:-}" ] && [ -r "$ENV" ]; then set -a; . "$ENV"; set +a; fi
[ -n "${DF_ROOM:-}" ] || { echo "DF_ROOM empty: no run room yet, watch not started"; exit 0; }
[ -f "${DF_STOP_FILE:-$HOME/df/WATCH_STOPPED}" ] && { echo "watch stopped by the operator (remove $HOME/df/WATCH_STOPPED to allow it)"; exit 0; }
export PATH="$PATH:/usr/local/bin:/usr/bin:/bin"
WLOG=${DF_INCIDENT_LOG:-$HOME/df/incidents.log}
# Quiet when a watch already holds the guard (the cron line runs this every 5 minutes).
[ -e "$WLOG.watch" ] && ! flock -n "$WLOG.watch" true && exit 0
ARGS=("$DF_ROOM" --interval "${DF_WATCH_INTERVAL:-60}" --log "${DF_INCIDENT_LOG:-$HOME/df/incidents.log}")
[ -n "${DF_REPO:-}" ] && ARGS+=(--repo "$DF_REPO")
[ "${DF_SKIP_DOCKER:-0}" = 1 ] && ARGS+=(--skip-docker)
exec "$DF_FAB/setup/vigia" "${ARGS[@]}"
