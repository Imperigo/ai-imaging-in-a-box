#!/usr/bin/env bash
# Visbox unter Linux installieren (A1178). Ohne root, ohne sudo, wiederholbar.
#
#   ./install-linux.sh                 legt die Umgebung unter ~/.local/share/visbox/venv an
#   ./install-linux.sh --ziel <ordner> eigener Ort für die Umgebung
#   ./install-linux.sh --python <pfad> eigenes Python 3.11 oder 3.12
#   ./install-linux.sh --bausteine     holt danach Blender, die IFC-Umgebung, Himmelsbilder und
#                                      Texturen (A1206; rund 1 GB, Netz nur jetzt)
#   ./install-linux.sh --nur-bausteine holt nur die Bausteine (Visbox ist schon installiert)
#   ./install-linux.sh --bausteine-zeigen  sagt, was fehlt und wie es geholt wird; ändert nichts
#
# Was das Skript tut: prüft System und Python, legt eine eigene Python-Umgebung an,
# installiert darin die Rechen-Umgebung aus anforderungen-linux.txt (feste Fassungen,
# jede Datei mit Prüfsumme, nur fertige Wheels) und danach Visbox selbst, und legt den
# Befehl «visbox» nach ~/.local/bin. Ausserhalb von Ziel und Verknüpfung ändert es nichts; es
# entfernt nichts. Netz braucht es nur für pip gegen den Standard-Paketindex (mit --isolated: ohne
# pip.conf und ohne PIP_*-Umgebung). Die Bausteine holt mit --bausteine Visbox selbst (Abschnitt 3a;
# Fassung, Prüfsumme und Lizenz je Baustein stehen in src/aiimaging/bausteine.py und im
# HINWEIS-LIZENZEN.txt). Die Modellgewichte liegen nicht im Paket.
# Ausgang 0: fertig; 2: abgewiesen, bevor etwas angelegt wurde; 1: ein Schritt der Installation
# ist gescheitert (Satz mit nächstem Schritt, ein neuer Lauf setzt fort); 3: Visbox ist fertig,
# aber mindestens ein Baustein ist abgebrochen (Satz je Baustein, ein neuer Lauf setzt fort).
set -euo pipefail

hier="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
daten="${XDG_DATA_HOME:-$HOME/.local/share}"
case "$daten" in /*) ;; *) daten="$HOME/.local/share" ;; esac
ziel="$daten/visbox/venv"
python=""
modus="normal"     # normal | bausteine | nur | zeigen

abweisen() { echo "Visbox-Installation: $1" >&2; exit 2; }
scheitern() { echo "Visbox-Installation: $1" >&2; exit 1; }
schreibbar() {  # der nächste vorhandene Ordner auf dem Weg zu $1 muss beschreibbar sein
  local d="$1"
  while [ ! -e "$d" ]; do d="$(dirname "$d")"; done
  [ -d "$d" ] && [ -w "$d" ]
}

while [ $# -gt 0 ]; do
  case "$1" in
    --ziel) [ $# -ge 2 ] || abweisen "--ziel braucht einen Ordner."; ziel="$2"; shift 2 ;;
    --python) [ $# -ge 2 ] || abweisen "--python braucht einen Pfad."; python="$2"; shift 2 ;;
    --bausteine) [ "$modus" = "normal" ] && modus="bausteine"; shift ;;
    --nur-bausteine) modus="nur"; shift ;;
    --bausteine-zeigen) modus="zeigen"; shift ;;
    -h|--hilfe|--help) sed -n '2,25p' "$0"; exit 0 ;;
    *) abweisen "unbekannter Schalter «$1». Erlaubt sind --ziel, --python, --bausteine, --nur-bausteine, --bausteine-zeigen und --hilfe." ;;
  esac
done

# 1 · System
[ "$(uname -s)" = "Linux" ] || abweisen "dieses Paket ist für Linux. Für andere Systeme gibt es eigene Pakete."
[ "$(uname -m)" = "x86_64" ] || abweisen "dieses Paket ist für x86_64 (64-Bit-Intel/AMD), gefunden wurde $(uname -m)."
[ "$(id -u)" != "0" ] || abweisen "bitte nicht als root ausführen. Visbox installiert sich ins eigene Benutzerkonto; das Skript als normaler Benutzer starten."

# 3a · Nur die Bausteine (A1206, A1229 Runde 2). Das Skript lädt selbst nichts: es enthält keinen
# Netzbefehl. Blender, die IFC-Umgebung, die Himmelsbilder und die Texturen holt Visbox selbst
# (src/aiimaging/bausteine.py), ausschliesslich aus seiner festen Tabelle (Adresse und SHA-256 je
# Datei), nur über https von festen Hosts, ohne Umgebungs-Proxy und ohne Weiterleitung auf einen
# anderen Host. Aufgerufen wird es mit -I (ohne PYTHON*-Umgebung, ohne Benutzer-site und ohne den
# aktuellen Ordner im Suchpfad). Die Probe tests/test_a1178_linux_paket.py prüft das Skript mit einer
# Erlaubnisliste: jeder Befehl, jeder Aufruf eines Interpreters, jede Zuweisung und jede Umleitung
# muss in ihrer festen Liste stehen, sonst ist sie rot.
case "$ziel" in /*) ;; *) ziel="$PWD/$ziel" ;; esac
if [ "$modus" = "zeigen" ] || [ "$modus" = "nur" ]; then
  [ -x "$ziel/bin/python" ] || abweisen "unter $ziel ist Visbox nicht installiert; die Bausteine holt Visbox selbst. Nächster Schritt: zuerst «./install-linux.sh --bausteine» (oder ohne Schalter) starten, oder mit --ziel die Umgebung angeben."
  # Der Aufruf ist hier der letzte Schritt: exec ersetzt das Skript durch das Modul. Der Ausgang des
  # Moduls (0, 2, 3 oder 130) ist dann der Ausgang des Skripts, und ein Signal an das Skript trifft
  # das Modul selbst (kein verwaister Prozess, keine halbe Datei).
  if [ "$modus" = "zeigen" ]; then
    exec "$ziel/bin/python" -I -m aiimaging.bausteine --zeigen
  fi
  exec "$ziel/bin/python" -I -m aiimaging.bausteine
fi

# 2 · Python 3.11 oder 3.12
fassung_von() { "$1" -c 'import sys; print("%d.%d" % sys.version_info[:2])' 2>/dev/null || true; }
if [ -z "$python" ]; then
  for kandidat in python3.12 python3.11 python3; do
    if command -v "$kandidat" >/dev/null 2>&1; then
      case "$(fassung_von "$kandidat")" in 3.11|3.12) python="$(command -v "$kandidat")"; break ;; esac
    fi
  done
fi
[ -n "$python" ] || abweisen "kein Python 3.11 oder 3.12 gefunden. Nächster Schritt: Kennt die Paketverwaltung python3.12, dieses und python3.12-venv installieren und das Skript erneut starten. Kennt sie es nicht (z. B. Ubuntu 26.04): uv installieren (Anleitung auf docs.astral.sh/uv), dann «uv python install 3.12». «uv python find 3.12» nennt den Pfad; damit ./install-linux.sh --python <pfad> starten."
f="$(fassung_von "$python")"
case "$f" in 3.11|3.12) ;; *) abweisen "Python $f gefunden, gebraucht wird 3.11 oder 3.12. Nächster Schritt: Python 3.12 installieren oder mit --python <pfad> angeben." ;; esac

whl=""
for w in "$hier"/visbox-*-py3-none-any.whl; do [ -f "$w" ] && { whl="$w"; break; }; done
[ -n "$whl" ] || abweisen "das Visbox-Wheel fehlt neben dem Skript (visbox-<fassung>-py3-none-any.whl). Nächster Schritt: das Archiv vollständig neu entpacken."
[ -f "$hier/anforderungen-linux.txt" ] || abweisen "anforderungen-linux.txt fehlt neben dem Skript. Nächster Schritt: das Archiv vollständig neu entpacken."

# 3 · Ziel und Rechte, bevor etwas angelegt wird
case "$ziel" in
  *[\"\'\\]*|*$'\n'*) abweisen "der Zielordner enthält Anführungszeichen, einen Rückstrich oder einen Zeilenumbruch. pip kann solche Pfade nicht in den Befehl visbox schreiben. Nächster Schritt: mit --ziel einen Ordner ohne diese Zeichen wählen (Leerzeichen und Umlaute gehen)." ;;
esac
[ -x "$ziel/bin/python" ] || schreibbar "$ziel" || abweisen "in den Zielordner $ziel kann nicht geschrieben werden. Nächster Schritt: mit --ziel einen Ordner im eigenen Benutzerkonto wählen."
schreibbar "$HOME/.local/bin" || abweisen "in $HOME/.local/bin kann nicht geschrieben werden; dort entsteht der Befehl visbox. Nächster Schritt: die Rechte des eigenen Heimordners prüfen."
if [ -e "$ziel/bin/python" ] && [ ! -f "$ziel/pyvenv.cfg" ]; then
  abweisen "in $ziel liegt ein Python, aber keine Python-Umgebung (pyvenv.cfg fehlt); das Skript fasst diesen Ordner nicht an. Nächster Schritt: mit --ziel einen leeren oder neuen Ordner wählen."
fi
befehl="$HOME/.local/bin/visbox"
eigener_befehl() { [ -L "$befehl" ] && [ "$(readlink "$befehl")" = "$ziel/bin/visbox" ]; }
if { [ -e "$befehl" ] || [ -L "$befehl" ]; } && ! eigener_befehl; then
  abweisen "unter $befehl liegt schon ein anderer Befehl visbox; das Skript ersetzt ihn nicht still. Nächster Schritt: ihn umbenennen oder entfernen (oder mit --ziel die Umgebung angeben, auf die er zeigt) und das Skript erneut starten."
fi

# 4 · Umgebung
# Eine vorhandene Umgebung gehört zu genau einer Python-Fassung (A1181). venv mit einem anderen
# Python über sie gelegt ergäbe eine gemischte Umgebung (zwei Ordner unter lib/), die jeder weitere
# Lauf mit falschem Rat abwiese. Darum zuerst die Fassung der vorhandenen Umgebung lesen
# (pyvenv.cfg, sonst der eine Ordner lib/pythonX.Y) und bei einer anderen Fassung als der des
# gewählten Pythons abweisen, bevor etwas geändert wird.
fassung_der_umgebung() {
  local zeile v
  if [ -f "$ziel/pyvenv.cfg" ]; then
    while IFS= read -r zeile || [ -n "$zeile" ]; do
      case "$zeile" in
        version*=*|version_info*=*)
          v="${zeile#*=}"; v="${v//[[:space:]]/}"
          case "$v" in [0-9]*.[0-9]*) echo "${v%%.*}.$(echo "${v#*.}" | cut -d. -f1)"; return ;; esac ;;
      esac
    done < "$ziel/pyvenv.cfg"
  fi
  local ordner=() d
  for d in "$ziel"/lib/python[0-9]*.[0-9]*; do [ -d "$d" ] && ordner+=("${d##*/python}"); done
  [ "${#ordner[@]}" -eq 1 ] && echo "${ordner[0]}"
  return 0
}
if [ -e "$ziel/pyvenv.cfg" ] || [ -d "$ziel/lib" ]; then
  libs=""
  for d in "$ziel"/lib/python[0-9]*.[0-9]*; do [ -d "$d" ] && libs="$libs ${d##*/python}"; done
  case "$libs" in
    " "*" "*) abweisen "die vorhandene Umgebung $ziel ist schon gemischt (Python-Ordner für${libs} unter lib/), vermutlich aus einem früheren Lauf mit einem anderen Python; sie lässt sich nicht verlässlich ergänzen, und das Skript entfernt nichts. Nächster Schritt: mit --ziel einen neuen Ordner wählen (den alten Ordner danach von Hand prüfen)." ;;
  esac
  vf="$(fassung_der_umgebung)"
  if [ -n "$vf" ] && [ "$vf" != "$f" ]; then
    abweisen "die vorhandene Umgebung $ziel gehört zu Python $vf, gewählt ist Python $f ($python). Das Skript legt keine Umgebung einer anderen Fassung darüber und ändert nichts. Nächster Schritt: mit --python <pfad zu python$vf> das passende Python angeben, oder mit --ziel einen neuen Ordner wählen."
  fi
fi
venv_rat="Nächster Schritt: das venv-Modul installieren (Paket python3.12-venv bzw. python3.11-venv) und das Skript erneut starten; es ergänzt die Umgebung."
if [ -x "$ziel/bin/python" ] && "$ziel/bin/python" -m pip --version >/dev/null 2>&1; then
  echo "Umgebung vorhanden: $ziel (wird ergänzt, nichts wird entfernt)"
elif [ -x "$ziel/bin/python" ]; then
  # Halb angelegt (z. B. venv ohne ensurepip abgebrochen): pip fehlt. venv über dem Ordner
  # ergänzt pip, ohne etwas zu entfernen.
  echo "Umgebung unvollständig (pip fehlt): $ziel wird ergänzt"
  "$python" -m venv "$ziel" || scheitern "die Umgebung $ziel liess sich nicht ergänzen. $venv_rat"
else
  echo "Lege die Umgebung an: $ziel"
  mkdir -p "$(dirname "$ziel")" || scheitern "der Ordner für $ziel liess sich nicht anlegen. Nächster Schritt: die Rechte prüfen oder mit --ziel einen anderen Ordner wählen."
  "$python" -m venv "$ziel" || scheitern "die Umgebung liess sich nicht anlegen. $venv_rat"
fi
vpy="$ziel/bin/python"
"$vpy" -m pip --version >/dev/null 2>&1 || scheitern "in der Umgebung $ziel fehlt pip. $venv_rat"

# 5 · Rechen-Umgebung (feste Fassungen mit Prüfsumme), dann Visbox selbst
echo "Installiere die Rechen-Umgebung (beim ersten Mal mehrere GB, das dauert)."
"$vpy" -m pip install --isolated --disable-pip-version-check --require-hashes --only-binary=:all: \
  -r "$hier/anforderungen-linux.txt" \
  || scheitern "die Rechen-Umgebung liess sich nicht installieren (Meldung von pip oben). Häufige Gründe: kein Netz zum Paketindex, zu wenig Platz (rund 8 GB frei nötig) oder eine beschädigte Datei (Prüfsumme). Nächster Schritt: Netz und freien Platz prüfen und das Skript erneut starten; schon Geladenes bleibt."
echo "Installiere Visbox."
"$vpy" -m pip install --isolated --disable-pip-version-check --no-deps "$whl" \
  || scheitern "Visbox selbst liess sich nicht installieren (Meldung von pip oben). Nächster Schritt: das Archiv vollständig neu entpacken und das Skript erneut starten."

# 6 · Befehl
mkdir -p "$HOME/.local/bin" || scheitern "$HOME/.local/bin liess sich nicht anlegen. Nächster Schritt: die Rechte des eigenen Heimordners prüfen."
if ! eigener_befehl; then
  ln -s "$ziel/bin/visbox" "$befehl" || scheitern "der Befehl visbox liess sich nicht nach $HOME/.local/bin legen. Nächster Schritt: die Rechte von $HOME/.local/bin prüfen."
fi
fassung="$("$ziel/bin/visbox" --version)" || scheitern "visbox --version endet mit einem Fehler; Visbox ist installiert, startet aber nicht. Nächster Schritt: «$ziel/bin/visbox --selbsttest» aufrufen und die Meldung lesen, dann das Skript erneut starten."
echo "Fertig: $fassung"
case ":$PATH:" in
  *":$HOME/.local/bin:"*) echo "Starten mit: visbox   (Prüfen mit: visbox --selbsttest)" ;;
  *) echo "Hinweis: ~/.local/bin liegt nicht im PATH. Entweder $HOME/.local/bin/visbox aufrufen oder die Zeile"
     echo '  export PATH="$HOME/.local/bin:$PATH"'
     echo "in ~/.bashrc eintragen und ein neues Terminal öffnen." ;;
esac

# 7 · Bausteine: Visbox holt sie selbst (siehe 3a); das Skript ruft nur diesen einen Befehl auf.
# Mit --bausteine ist der Aufruf der letzte Schritt: exec, aus demselben Grund wie in 3a.
if [ "$modus" = "bausteine" ]; then
  exec "$vpy" -I -m aiimaging.bausteine
else
  "$vpy" -I -m aiimaging.bausteine --zeigen || echo "Hinweis: die Auskunft über die Bausteine liess sich nicht zeigen; «./install-linux.sh --bausteine-zeigen» sagt es später."
fi
