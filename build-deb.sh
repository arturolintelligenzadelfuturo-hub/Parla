#!/bin/sh
# Build dist/parla_<version>_all.deb with dpkg-deb (no debhelper needed).
set -eu
cd "$(dirname "$0")"
VERSION=$(python3 -c 'import sys; sys.path.insert(0, "src"); import parla; print(parla.__version__)')
ROOT=build/parla_${VERSION}_all
OUT=dist/parla_${VERSION}_all.deb

[ -d "$ROOT" ] && rm -r -- "$ROOT"
mkdir -p "$ROOT/DEBIAN" "$ROOT/usr/bin" "$ROOT/usr/lib/parla" \
    "$ROOT/usr/lib/systemd/user" "$ROOT/etc/xdg/autostart" \
    "$ROOT/usr/share/applications" "$ROOT/usr/share/icons/hicolor/scalable/apps" \
    "$ROOT/usr/share/doc/parla" "$ROOT/usr/share/fonts/truetype/parla" dist

# Python package (sources only, no caches)
cp -r src/parla "$ROOT/usr/lib/parla/"
find "$ROOT/usr/lib/parla" -name '__pycache__' -type d -prune -exec rm -r {} +
# leftovers of old versions, never shipped even if still in the source folder
rm -f "$ROOT/usr/lib/parla/parla/hotkey.py" "$ROOT"/usr/lib/parla/parla/data/titolo-p.* \
      "$ROOT/usr/lib/parla/parla/data/sfondo-logo.png" "$ROOT/usr/lib/parla/parla/data/sfondo-1.png"

install -m 0755 packaging/files/parla "$ROOT/usr/bin/parla"
install -m 0644 packaging/files/parla.service "$ROOT/usr/lib/systemd/user/"
install -m 0644 packaging/files/parla.desktop "$ROOT/usr/share/applications/"
install -m 0644 packaging/files/parla-autostart.desktop "$ROOT/etc/xdg/autostart/parla.desktop"
install -m 0644 packaging/files/parla.svg "$ROOT/usr/share/icons/hicolor/scalable/apps/"
for n in 48 64 128 256 512; do
    mkdir -p "$ROOT/usr/share/icons/hicolor/${n}x${n}/apps"
    install -m 0644 "packaging/files/icons/parla-$n.png" "$ROOT/usr/share/icons/hicolor/${n}x${n}/apps/parla.png"
done
install -m 0644 packaging/files/fonts/Montserrat-Bold.ttf "$ROOT/usr/share/fonts/truetype/parla/"
install -m 0644 packaging/files/fonts/Montserrat-OFL.txt "$ROOT/usr/share/doc/parla/"
install -m 0644 README.md "$ROOT/usr/share/doc/parla/"
install -m 0644 packaging/debian/copyright "$ROOT/usr/share/doc/parla/copyright"
install -m 0644 LICENSE "$ROOT/usr/share/doc/parla/LICENSE"
install -m 0644 SECURITY.md CHANGELOG.md "$ROOT/usr/share/doc/parla/"

for f in postinst prerm postrm; do
    install -m 0755 "packaging/debian/$f" "$ROOT/DEBIAN/$f"
done
SIZE=$(du -sk --exclude=DEBIAN "$ROOT" | cut -f1)
sed -e "s/@VERSION@/$VERSION/" -e "s/@SIZE@/$SIZE/" packaging/debian/control.in > "$ROOT/DEBIAN/control"

find "$ROOT" -type d -exec chmod 0755 {} +
find "$ROOT/usr/lib/parla" -type f -exec chmod 0644 {} +
echo /etc/xdg/autostart/parla.desktop > "$ROOT/DEBIAN/conffiles"
dpkg-deb --root-owner-group --build "$ROOT" "$OUT"
echo "Built $OUT"
