#!/usr/bin/env bash
# Installs the built .deb and tries it: set-up check, window, second launch, clean exit and removal.
set -euo pipefail
export IDEAFORGE_HOME="${RUNNER_TEMP:?}/ideaforge" QT_QPA_PLATFORM=xcb
sudo apt-get install -qy ./dist/ideaforge_*_amd64.deb >/dev/null && echo "installed"
ideaforge --check
ideaforge --check-browser | tee "$RUNNER_TEMP/browser.txt"
grep -q "process isolation and system call filter" "$RUNNER_TEMP/browser.txt"
ideaforge & pid=$!
sleep 8
kill -0 "$pid" && echo "window: running"
timeout 20 ideaforge && echo "second launch: closed by itself"
kill "$pid"; wait "$pid"; echo "exit: $?"
cat "$IDEAFORGE_HOME"/*.log 2>/dev/null || true
sudo apt-get remove -qy ideaforge >/dev/null; [[ ! -e /usr/bin/ideaforge && ! -e /opt/ideaforge/ideaforge ]] && echo "removed"
