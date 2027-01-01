#!/usr/bin/env bash
# Tries the built Mac app for real: Keychain, set-up check, window and clean exit.
set -euo pipefail
export IDEAFORGE_HOME="$RUNNER_TEMP/ideaforge"
app=dist/IdeaForge.app/Contents/MacOS/ideaforge
codesign --verify --deep --strict dist/IdeaForge.app && echo "signature: valid"
PYTHONPATH=src .venv/bin/python -c '
from ideaforge.core.secrets import SecretStore
assert SecretStore().set("test", "value"), "not stored in the Keychain"
assert SecretStore().get("test") == "value"
SecretStore().delete("test"); assert SecretStore().get("test") is None
print("Keychain: works")'
"$app" --check
"$app" --check-browser
"$app" & pid=$!
sleep 12
kill -0 "$pid" && echo "window: running"
# A second launch must hand over to the first window and close by itself.
"$app" & second=$!
for _ in $(seq 30); do kill -0 "$second" 2>/dev/null || break; sleep 1; done
if kill -0 "$second" 2>/dev/null; then echo "second launch: STILL RUNNING"; kill "$second" "$pid"; exit 1; fi
wait "$second"; echo "second launch: closed by itself"
kill -0 "$pid" && echo "first window: still running"
kill "$pid"; wait "$pid"; echo "exit: $?"
cat "$IDEAFORGE_HOME"/*.log 2>/dev/null || true
