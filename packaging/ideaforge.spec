# PyInstaller recipe. Run packaging/build.sh (Linux) or packaging/build-mac.sh instead of using this directly.
import re
import sys
from pathlib import Path

mac = sys.platform == "darwin"
root = Path(SPECPATH).parent
a = Analysis(
    [str(root / "app.py")],
    pathex=[str(root / "src")],
    datas=[(str(root / "assets"), "assets")],
    hiddenimports=["keyring.backends.macOS" if mac else "keyring.backends.SecretService", "sqlalchemy.dialects.sqlite"],
    excludes=["tkinter", "pytest", "PySide6.QtQuick3D", "PySide6.QtSql",
              "PySide6.QtTest", "PySide6.QtDesigner", "numpy", "IPython"],
)
unwanted = () if mac else ("libQt6QuickControls", "libQt6QuickDialogs", "libQt6QuickTemplates", "qpdf", "libQt6VirtualKeyboard", "qtvirtualkeyboard")
a.binaries = [b for b in a.binaries if not any(word in b[0] for word in unwanted)]
# The browser engine needs its English texts. Its other languages and developer tools are 50 MB.
a.datas = [d for d in a.datas if mac or "en-US.pak" in d[0]
           or not any(word in d[0] for word in ("translations", "devtools", "/qml/"))]
exe = EXE(PYZ(a.pure), a.scripts, [], exclude_binaries=True, name="ideaforge", console=not mac)
files = COLLECT(exe, a.binaries, a.datas, name="ideaforge")
if mac:
    version = re.search(r'__version__ = "(.*)"', (root / "src/ideaforge/__init__.py").read_text())[1]
    BUNDLE(files, name="IdeaForge.app", icon=str(root / "build/icon.png"), version=version,
           bundle_identifier="io.github.luckace82.ideaforge", info_plist={"NSHighResolutionCapable": True})
