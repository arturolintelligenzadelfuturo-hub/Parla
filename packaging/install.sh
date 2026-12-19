#!/bin/sh
# Install Parlà's files under DESTDIR (default: /), with the layout every package uses:
# .deb (build-deb.sh), .rpm and Arch (nfpm, packaging/nfpm.yaml), AUR (packaging/arch/PKGBUILD).
# Usage: sh packaging/install.sh <destdir>
set -eu
SRC=$(cd "$(dirname "$0")/.." && pwd)
DEST=${1:?usage: install.sh <destdir>}
cd "$SRC"

mkdir -p "$DEST/usr/lib/parla"
# Python package (sources only, no caches)
cp -r src/parla "$DEST/usr/lib/parla/"
find "$DEST/usr/lib/parla" -name '__pycache__' -type d -prune -exec rm -r {} +
# leftovers of old versions, never shipped even if still in the source folder
rm -f "$DEST/usr/lib/parla/parla/hotkey.py" "$DEST/usr/lib/parla/parla/badge.py" "$DEST/usr/lib/parla/parla/overlay.py" "$DEST"/usr/lib/parla/parla/data/titolo-p.* \
      "$DEST/usr/lib/parla/parla/data/sfondo-logo.png" "$DEST/usr/lib/parla/parla/data/sfondo-1.png"
find "$DEST/usr/lib/parla" -type d -exec chmod 0755 {} +
find "$DEST/usr/lib/parla" -type f -exec chmod 0644 {} +

install -D -m 0755 packaging/files/parla "$DEST/usr/bin/parla"
install -D -m 0644 packaging/files/parla.service "$DEST/usr/lib/systemd/user/parla.service"
install -D -m 0644 packaging/files/parla.desktop "$DEST/usr/share/applications/parla.desktop"
install -D -m 0644 packaging/files/parla-autostart.desktop "$DEST/etc/xdg/autostart/parla.desktop"
install -D -m 0644 packaging/files/parla.svg "$DEST/usr/share/icons/hicolor/scalable/apps/parla.svg"
for n in 48 64 128 256 512; do
    install -D -m 0644 "packaging/files/icons/parla-$n.png" "$DEST/usr/share/icons/hicolor/${n}x${n}/apps/parla.png"
done
install -D -m 0644 packaging/files/fonts/Montserrat-Bold.ttf "$DEST/usr/share/fonts/truetype/parla/Montserrat-Bold.ttf"
install -D -m 0644 packaging/files/fonts/Montserrat-OFL.txt "$DEST/usr/share/doc/parla/Montserrat-OFL.txt"
for f in README.md LICENSE SECURITY.md CHANGELOG.md; do
    install -D -m 0644 "$f" "$DEST/usr/share/doc/parla/$f"
done
install -D -m 0644 packaging/debian/copyright "$DEST/usr/share/doc/parla/copyright"
find "$DEST/usr" "$DEST/etc" -type d -exec chmod 0755 {} +
