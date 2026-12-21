#!/bin/bash
# install.sh   Install the start-at-boot pieces on the run machine (Linux with systemd, run as root).
# Not run in the development container (it has no systemd as PID 1). Idempotent.
# After it: edit /etc/dark-factory/df.env (DF_FAB, DF_OWNER, DF_REPO, DF_DAEMON_PATH ...); set DF_ROOM once
# the run room exists; then `systemctl start df-bandup df-vigia` and do the restart drill (RESILIENCE.md section 5).
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
install -d -m 755 /etc/dark-factory /root/df
[ -f /etc/dark-factory/df.env ] || install -m 600 "$HERE/df.env.example" /etc/dark-factory/df.env
install -m 755 "$HERE/df-boot.sh" /usr/local/sbin/df-boot.sh
install -m 755 "$HERE/df-vigia.sh" /usr/local/sbin/df-vigia.sh
install -m 644 "$HERE/systemd/df-bandup.service" "$HERE/systemd/df-vigia.service" /etc/systemd/system/
# Docker from systemd at every boot (docker.socket alone would start it only on first use).
systemctl enable docker.service containerd.service
systemctl daemon-reload
systemctl enable df-bandup.service df-vigia.service
# cron fallback (keeps any other lines of root's crontab)
( crontab -l 2>/dev/null | grep -v 'df-boot.sh\|df-vigia.sh' || true; grep -v '^#\|^$' "$HERE/cron/df-crontab" | grep -v '^SHELL=\|^PATH=' ) | crontab -
# The machine must not sleep or reboot for updates during the run.
systemctl mask sleep.target suspend.target hibernate.target hybrid-sleep.target 2>/dev/null || true
systemctl disable --now unattended-upgrades.service apt-daily-upgrade.timer 2>/dev/null || true
grep -q '^DF_OWNER=OWNER$' /etc/dark-factory/df.env && echo "WARN DF_OWNER is still the placeholder OWNER: set your Band owner handle in /etc/dark-factory/df.env"
grep -q '^DF_SKIP_DOCKER=1' /etc/dark-factory/df.env || echo "WARN DF_SKIP_DOCKER is not 1: bandup would start its own dockerd next to systemd's"
echo "installed. Check: systemctl is-enabled docker df-bandup df-vigia; crontab -l"
