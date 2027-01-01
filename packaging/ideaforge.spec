# PyInstaller recipe. Run packaging/build.sh instead of using this directly.
from pathlib import Path

root = Path(SPECPATH).parent
a = Analysis(
    [str(root / "app.py")],
    pathex=[str(root / "src")],
    datas=[(str(root / "assets"), "assets")],
    hiddenimports=["keyring.backends.SecretService", "sqlalchemy.dialects.sqlite"],
    excludes=["tkinter", "pytest", "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtQuick3D", "PySide6.QtSql",
              "PySide6.QtTest", "PySide6.QtDesigner", "numpy", "IPython"],
)
unwanted = ("libQt6Quick", "libQt6Qml", "libQt6Pdf", "qpdf", "libQt6VirtualKeyboard", "qtvirtualkeyboard")
a.binaries = [b for b in a.binaries if not any(word in b[0] for word in unwanted)]
a.datas = [d for d in a.datas if "translations" not in d[0]]
exe = EXE(PYZ(a.pure), a.scripts, [], exclude_binaries=True, name="ideaforge", console=True)
COLLECT(exe, a.binaries, a.datas, name="ideaforge")
