#!/bin/sh
# Build dist/parla_<version>_all.deb with dpkg-deb (no debhelper or nfpm needed).
# The file layout comes from packaging/install.sh, shared with the .rpm and Arch packages.
set -eu
cd "$(dirname "$0")"
VERSION=$(python3 -c 'import sys; sys.path.insert(0, "src"); import parla; print(parla.__version__)')
ROOT=build/parla_${VERSION}_all
OUT=dist/parla_${VERSION}_all.deb

[ -d "$ROOT" ] && rm -r -- "$ROOT"
mkdir -p "$ROOT/DEBIAN" dist
sh packaging/install.sh "$ROOT"

for f in postinst prerm postrm; do
    install -m 0755 "packaging/debian/$f" "$ROOT/DEBIAN/$f"
done
SIZE=$(du -sk --exclude=DEBIAN "$ROOT" | cut -f1)
sed -e "s/@VERSION@/$VERSION/" -e "s/@SIZE@/$SIZE/" packaging/debian/control.in > "$ROOT/DEBIAN/control"
chmod 0755 "$ROOT/DEBIAN"
echo /etc/xdg/autostart/parla.desktop > "$ROOT/DEBIAN/conffiles"
dpkg-deb --root-owner-group --build "$ROOT" "$OUT"
echo "Built $OUT"
