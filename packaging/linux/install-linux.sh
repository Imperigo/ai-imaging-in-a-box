#!/usr/bin/env bash
# Visbox unter Linux installieren (A1178). Ohne root, ohne sudo, wiederholbar.
#
#   ./install-linux.sh                 legt die Umgebung unter ~/.local/share/visbox/venv an
#   ./install-linux.sh --ziel <ordner> eigener Ort für die Umgebung
#   ./install-linux.sh --python <pfad> eigenes Python 3.11 oder 3.12
#
# Was das Skript tut: prüft System und Python, legt eine eigene Python-Umgebung an,
# installiert darin die Rechen-Umgebung aus anforderungen-linux.txt (feste Fassungen,
# jede Datei mit Prüfsumme, nur fertige Wheels) und danach Visbox selbst, und legt den
# Befehl «visbox» nach ~/.local/bin. Ausserhalb von Ziel und Verknüpfung ändert es nichts.
# Netz braucht es nur für pip gegen den Standard-Paketindex. Die Modellgewichte liegen
# nicht im Paket.
set -euo pipefail

hier="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
daten="${XDG_DATA_HOME:-$HOME/.local/share}"
case "$daten" in /*) ;; *) daten="$HOME/.local/share" ;; esac
ziel="$daten/visbox/venv"
python=""

abweisen() { echo "Visbox-Installation: $1" >&2; exit 2; }

while [ $# -gt 0 ]; do
  case "$1" in
    --ziel) [ $# -ge 2 ] || abweisen "--ziel braucht einen Ordner."; ziel="$2"; shift 2 ;;
    --python) [ $# -ge 2 ] || abweisen "--python braucht einen Pfad."; python="$2"; shift 2 ;;
    -h|--hilfe|--help) sed -n '2,13p' "$0"; exit 0 ;;
    *) abweisen "unbekannter Schalter «$1». Erlaubt sind --ziel, --python und --hilfe." ;;
  esac
done

# 1 · System
[ "$(uname -s)" = "Linux" ] || abweisen "dieses Paket ist für Linux. Für andere Systeme gibt es eigene Pakete."
[ "$(uname -m)" = "x86_64" ] || abweisen "dieses Paket ist für x86_64 (64-Bit-Intel/AMD), gefunden wurde $(uname -m)."
[ "$(id -u)" != "0" ] || abweisen "bitte nicht als root ausführen. Visbox installiert sich ins eigene Benutzerkonto; das Skript als normaler Benutzer starten."

# 2 · Python 3.11 oder 3.12
fassung_von() { "$1" -c 'import sys; print("%d.%d" % sys.version_info[:2])' 2>/dev/null || true; }
if [ -z "$python" ]; then
  for kandidat in python3.12 python3.11 python3; do
    if command -v "$kandidat" >/dev/null 2>&1; then
      case "$(fassung_von "$kandidat")" in 3.11|3.12) python="$(command -v "$kandidat")"; break ;; esac
    fi
  done
fi
[ -n "$python" ] || abweisen "kein Python 3.11 oder 3.12 gefunden. Nächster Schritt: Python 3.12 über die Paketverwaltung des Systems installieren (Paket python3.12 und python3.12-venv) und das Skript erneut starten, oder mit --python <pfad> eines angeben."
f="$(fassung_von "$python")"
case "$f" in 3.11|3.12) ;; *) abweisen "Python $f gefunden, gebraucht wird 3.11 oder 3.12. Nächster Schritt: Python 3.12 installieren oder mit --python <pfad> angeben." ;; esac

whl=""
for w in "$hier"/visbox-*-py3-none-any.whl; do [ -f "$w" ] && { whl="$w"; break; }; done
[ -n "$whl" ] || abweisen "das Visbox-Wheel fehlt neben dem Skript (visbox-<fassung>-py3-none-any.whl). Nächster Schritt: das Archiv vollständig neu entpacken."
[ -f "$hier/anforderungen-linux.txt" ] || abweisen "anforderungen-linux.txt fehlt neben dem Skript. Nächster Schritt: das Archiv vollständig neu entpacken."

# 3 · Ziel und Rechte, bevor etwas angelegt wird
case "$ziel" in /*) ;; *) ziel="$PWD/$ziel" ;; esac
case "$ziel" in
  *[\"\'\\]*|*$'\n'*) abweisen "der Zielordner enthält Anführungszeichen, einen Rückstrich oder einen Zeilenumbruch. pip kann solche Pfade nicht in den Befehl visbox schreiben. Nächster Schritt: mit --ziel einen Ordner ohne diese Zeichen wählen (Leerzeichen und Umlaute gehen)." ;;
esac
schreibbar() {  # der nächste vorhandene Ordner auf dem Weg zu $1 muss beschreibbar sein
  local d="$1"
  while [ ! -e "$d" ]; do d="$(dirname "$d")"; done
  [ -d "$d" ] && [ -w "$d" ]
}
[ -x "$ziel/bin/python" ] || schreibbar "$ziel" || abweisen "in den Zielordner $ziel kann nicht geschrieben werden. Nächster Schritt: mit --ziel einen Ordner im eigenen Benutzerkonto wählen."
schreibbar "$HOME/.local/bin" || abweisen "in $HOME/.local/bin kann nicht geschrieben werden; dort entsteht der Befehl visbox. Nächster Schritt: die Rechte des eigenen Heimordners prüfen."

# 4 · Umgebung
if [ -x "$ziel/bin/python" ]; then
  echo "Umgebung vorhanden: $ziel (wird ergänzt, nichts wird entfernt)"
else
  echo "Lege die Umgebung an: $ziel"
  mkdir -p "$(dirname "$ziel")" || abweisen "der Ordner für $ziel liess sich nicht anlegen."
  "$python" -m venv "$ziel" || abweisen "die Umgebung liess sich nicht anlegen. Nächster Schritt: das venv-Modul installieren (Paket python3.12-venv bzw. python3.11-venv)."
fi
vpy="$ziel/bin/python"

# 5 · Rechen-Umgebung (feste Fassungen mit Prüfsumme), dann Visbox selbst
echo "Installiere die Rechen-Umgebung (beim ersten Mal mehrere GB, das dauert)."
"$vpy" -m pip install --disable-pip-version-check --require-hashes --only-binary=:all: \
  -r "$hier/anforderungen-linux.txt"
echo "Installiere Visbox."
"$vpy" -m pip install --disable-pip-version-check --no-deps "$whl"

# 6 · Befehl
mkdir -p "$HOME/.local/bin" || abweisen "$HOME/.local/bin liess sich nicht anlegen."
ln -sfn "$ziel/bin/visbox" "$HOME/.local/bin/visbox" || abweisen "der Befehl visbox liess sich nicht nach $HOME/.local/bin legen."
echo "Fertig: $("$ziel/bin/visbox" --version)"
case ":$PATH:" in
  *":$HOME/.local/bin:"*) echo "Starten mit: visbox   (Prüfen mit: visbox --selbsttest)" ;;
  *) echo "Hinweis: ~/.local/bin liegt nicht im PATH. Entweder $HOME/.local/bin/visbox aufrufen oder die Zeile"
     echo '  export PATH="$HOME/.local/bin:$PATH"'
     echo "in ~/.bashrc eintragen und ein neues Terminal öffnen." ;;
esac
