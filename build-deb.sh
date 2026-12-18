#!/bin/sh
# Build dist/parla_<version>_all.deb with dpkg-deb (no debhelper or nfpm needed).
# The file layout comes from packaging/install.sh, shared with the .rpm and Arch packages.
set -eu
cd "$(dirname "$0")"
VERSION=$(python3 -c 'import sys; sys.path.insert(0, "src"); import parla; print(parla.__version__)')
# PARLA_RELEASE=2, 3...: a rebuild of the same version gets a higher package version
# (parla_0.15.0-2_all.deb), so apt replaces the one already installed instead of skipping it.
# Local rebuilds only: release builds leave it unset (the in-app updater expects parla_X_all.deb).
REL=${PARLA_RELEASE:-1}
case "$REL" in
    [1-9]|[1-9][0-9]) ;;
    *) echo "PARLA_RELEASE must be a number from 1 to 99" >&2; exit 1 ;;
esac
DEBVER=$VERSION
[ "$REL" = 1 ] || DEBVER="$VERSION-$REL"
ROOT=build/parla_${DEBVER}_all
OUT=dist/parla_${DEBVER}_all.deb

[ -d "$ROOT" ] && rm -r -- "$ROOT"
mkdir -p "$ROOT/DEBIAN" dist
sh packaging/install.sh "$ROOT"

for f in postinst prerm postrm; do
    install -m 0755 "packaging/debian/$f" "$ROOT/DEBIAN/$f"
done
SIZE=$(du -sk --exclude=DEBIAN "$ROOT" | cut -f1)
sed -e "s/@VERSION@/$DEBVER/" -e "s/@SIZE@/$SIZE/" packaging/debian/control.in > "$ROOT/DEBIAN/control"
chmod 0755 "$ROOT/DEBIAN"
echo /etc/xdg/autostart/parla.desktop > "$ROOT/DEBIAN/conffiles"
dpkg-deb --root-owner-group --build "$ROOT" "$OUT"
echo "Built $OUT"
