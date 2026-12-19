#!/bin/sh
# Fedora and Arch refresh the font, icon and menu caches with their own triggers/hooks.
# The floating indicators of older versions (0.14 "overlay", early 0.15 "badge") are gone: close
# any still on screen. On an rpm update ($1 >= 2) also stop the previous version's service; the
# window starts the new one the next time it is opened. (Arch updates run postupgrade.sh.)
if command -v pkill >/dev/null 2>&1; then
    pkill -TERM -f -- "-m parla (overlay|badge)" >/dev/null 2>&1 || true
    case "${1:-}" in
        [2-9]|[1-9][0-9]) pkill -TERM -f -- "-m parla daemon" >/dev/null 2>&1 || true ;;
    esac
fi
cat <<'MSG'

  Parlà Reload installato / installé.
  Apri "Parlà Reload" dal menu / Ouvre « Parlà Reload » depuis le menu.
  Al primo avvio scarica il motore vocale (serve internet, qualche minuto).
  Au premier démarrage, le moteur vocal est téléchargé (internet, quelques minutes).
  Controllo / vérification : parla doctor

MSG
exit 0
