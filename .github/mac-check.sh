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
"$app" & pid=$!
sleep 12
kill -0 "$pid" && echo "window: running"
open -n dist/IdeaForge.app --env IDEAFORGE_HOME="$IDEAFORGE_HOME"; sleep 4
echo "processes after a second launch: $(pgrep -f MacOS/ideaforge | wc -l | tr -d ' ')"
kill "$pid"; wait "$pid"; echo "exit: $?"
cat "$IDEAFORGE_HOME"/*.log 2>/dev/null || true
