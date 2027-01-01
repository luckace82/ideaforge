#!/usr/bin/env bash
# Builds dist/ideaforge/ (the app) and dist/ideaforge_VERSION_amd64.deb
set -euo pipefail
cd "$(dirname "$0")/.."
version=$(sed -n 's/__version__ = "\(.*\)"/\1/p' src/ideaforge/__init__.py)
.venv/bin/pyinstaller --noconfirm --clean --log-level WARN --distpath dist --workpath build packaging/ideaforge.spec

pkg=build/deb
rm -rf "$pkg"
mkdir -p "$pkg"/{DEBIAN,opt,etc/apparmor.d,usr/bin,usr/share/applications,usr/share/icons/hicolor/scalable/apps}
cp -r dist/ideaforge "$pkg/opt/ideaforge"
ln -s /opt/ideaforge/ideaforge "$pkg/usr/bin/ideaforge"
install -m644 packaging/ideaforge.desktop "$pkg/usr/share/applications/"
install -m644 assets/ideaforge.svg "$pkg/usr/share/icons/hicolor/scalable/apps/"
install -m644 packaging/apparmor-ideaforge "$pkg/etc/apparmor.d/ideaforge"
chmod -R u=rwX,go=rX "$pkg"
cat > "$pkg/DEBIAN/control" <<CONTROL
Package: ideaforge
Version: $version
Architecture: amd64
Maintainer: IdeaForge <ideaforge@localhost>
Installed-Size: $(du -sk "$pkg/opt" | cut -f1)
Depends: libc6 (>= 2.39), libegl1, libgl1, libfontconfig1, libdbus-1-3, libxkbcommon-x11-0, libxcb-icccm4, libxcb-keysyms1, libxcb-shape0, libxcb-xkb1, libxcb-cursor0, libasound2t64, libgbm1, libnss3, libxcomposite1, libxdamage1, libxkbfile1, libxrandr2, libxtst6
Recommends: gnome-keyring
Section: utils
Priority: optional
Description: Discover, research and organize ideas
 A local desktop app that finds problems worth solving, checks whether a
 solution already exists and keeps your best ideas.
CONTROL
echo /etc/apparmor.d/ideaforge > "$pkg/DEBIAN/conffiles"
cat > "$pkg/DEBIAN/postinst" <<'SCRIPT'
#!/bin/sh
# Lets the built-in browser isolate websites fully. See /etc/apparmor.d/ideaforge
set -e
if [ "$1" = configure ] && aa-enabled --quiet 2>/dev/null; then
    apparmor_parser -r -T -W /etc/apparmor.d/ideaforge || true
fi
SCRIPT
cat > "$pkg/DEBIAN/prerm" <<'SCRIPT'
#!/bin/sh
set -e
if [ "$1" = remove ] && aa-enabled --quiet 2>/dev/null; then
    apparmor_parser -R /etc/apparmor.d/ideaforge 2>/dev/null || true
fi
SCRIPT
chmod 755 "$pkg/DEBIAN/postinst" "$pkg/DEBIAN/prerm"
dpkg-deb --root-owner-group -Zxz -z3 --build "$pkg" "dist/ideaforge_${version}_amd64.deb" >/dev/null
ls -lh dist/*.deb
