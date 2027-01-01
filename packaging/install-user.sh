#!/usr/bin/env bash
# Installs the built app for the current user, without sudo. Use --remove to uninstall.
# Your ideas in ~/.local/share/ideaforge are never touched.
set -euo pipefail
cd "$(dirname "$0")/.."
app="$HOME/.local/opt/ideaforge"
bin="$HOME/.local/bin/ideaforge"
entry="$HOME/.local/share/applications/ideaforge.desktop"
icon="$HOME/.local/share/icons/hicolor/scalable/apps/ideaforge.svg"
if [[ "${1:-}" == "--remove" ]]; then
    rm -rf "$app"
    rm -f "$bin" "$entry" "$icon"
    echo "IdeaForge was removed. Your ideas are still in ~/.local/share/ideaforge"
    exit 0
fi
[[ -x dist/ideaforge/ideaforge ]] || { echo "Run packaging/build.sh first." >&2; exit 1; }
mkdir -p "$(dirname "$app")" "$(dirname "$bin")" "$(dirname "$entry")" "$(dirname "$icon")"
rm -rf "$app"
cp -r dist/ideaforge "$app"
ln -sfn "$app/ideaforge" "$bin"
sed "s|^Exec=.*|Exec=\"$app/ideaforge\"|" packaging/ideaforge.desktop > "$entry"
cp assets/ideaforge.svg "$icon"
echo "Installed. Open IdeaForge from your applications menu, or run: $bin"
