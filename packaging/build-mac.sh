#!/usr/bin/env bash
# Builds dist/IdeaForge.app and a zip of it. Run this on a Mac.
set -euo pipefail
cd "$(dirname "$0")/.."
[[ "$(uname)" == Darwin ]] || { echo "This script needs a Mac. On Linux, use packaging/build.sh." >&2; exit 1; }
version=$(sed -n 's/__version__ = "\(.*\)"/\1/p' src/ideaforge/__init__.py)
mkdir -p build
QT_QPA_PLATFORM=offscreen .venv/bin/python - <<'PYTHON'
from PySide6.QtCore import QSize
from PySide6.QtGui import QGuiApplication, QIcon
app = QGuiApplication([])
assert QIcon("assets/ideaforge.svg").pixmap(QSize(1024, 1024)).save("build/icon.png")
PYTHON
.venv/bin/pyinstaller --noconfirm --clean --log-level WARN --distpath dist --workpath build/work packaging/ideaforge.spec
zip="dist/IdeaForge-$version-mac-$(uname -m).zip"
rm -f "$zip"
ditto -c -k --keepParent dist/IdeaForge.app "$zip"
ls -lh "$zip"
