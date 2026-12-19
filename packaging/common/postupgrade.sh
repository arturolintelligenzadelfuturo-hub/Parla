#!/bin/sh
# Arch (pacman post_upgrade): stop the previous version's service and close the floating
# indicators of older versions (0.14 "overlay", early 0.15 "badge"), which are gone.
# The window starts the new service the next time it is opened.
if command -v pkill >/dev/null 2>&1; then
    pkill -TERM -f -- "-m parla (daemon|overlay|badge)" >/dev/null 2>&1 || true
fi
echo "  Parlà Reload aggiornato / mis à jour: riapri Parlà Reload / rouvre Parlà Reload."
exit 0
