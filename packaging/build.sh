#!/usr/bin/env bash
# Builds dist/ideaforge/ (the app) and dist/ideaforge_VERSION_amd64.deb
set -euo pipefail
cd "$(dirname "$0")/.."
version=$(sed -n 's/__version__ = "\(.*\)"/\1/p' src/ideaforge/__init__.py)
.venv/bin/pyinstaller --noconfirm --clean --log-level WARN --distpath dist --workpath build packaging/ideaforge.spec

pkg=build/deb
rm -rf "$pkg"
mkdir -p "$pkg"/{DEBIAN,opt,usr/bin,usr/share/applications,usr/share/icons/hicolor/scalable/apps}
cp -r dist/ideaforge "$pkg/opt/ideaforge"
ln -s /opt/ideaforge/ideaforge "$pkg/usr/bin/ideaforge"
install -m644 packaging/ideaforge.desktop "$pkg/usr/share/applications/"
install -m644 assets/ideaforge.svg "$pkg/usr/share/icons/hicolor/scalable/apps/"
chmod -R u=rwX,go=rX "$pkg"
cat > "$pkg/DEBIAN/control" <<CONTROL
Package: ideaforge
Version: $version
Architecture: amd64
Maintainer: IdeaForge <ideaforge@localhost>
Installed-Size: $(du -sk "$pkg/opt" | cut -f1)
Depends: libc6 (>= 2.39), libegl1, libgl1, libfontconfig1, libdbus-1-3, libxkbcommon-x11-0, libxcb-icccm4, libxcb-keysyms1, libxcb-shape0, libxcb-xkb1, libxcb-cursor0
Recommends: gnome-keyring
Section: utils
Priority: optional
Description: Discover, research and organize ideas
 A local desktop app that finds problems worth solving, checks whether a
 solution already exists and keeps your best ideas.
CONTROL
dpkg-deb --root-owner-group -Zxz -z3 --build "$pkg" "dist/ideaforge_${version}_amd64.deb" >/dev/null
ls -lh dist/*.deb
