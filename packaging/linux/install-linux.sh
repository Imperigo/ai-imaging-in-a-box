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
# Befehl «visbox» nach ~/.local/bin. Ausserhalb von Ziel, Verknüpfung und (mit den Bausteinen)
# ~/.local/share/visbox/bausteine ändert es nichts; es entfernt nichts, ausser der halben Datei,
# die es selbst gerade lädt. Netz braucht es nur für pip gegen den Standard-Paketindex und, mit
# --bausteine, für die Quellen der Bausteine (Fassung, Prüfsumme und Lizenz je Baustein stehen
# im Abschnitt 7 und im HINWEIS-LIZENZEN.txt). Die Modellgewichte liegen nicht im Paket.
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

# 7 · Bausteine (A1206): Blender, IFC-Umgebung, Himmelsbilder, Texturen, Umfeld-Modelle, Sprachmodell.
# Jeder Baustein ist geholt (Blender, IFC-Umgebung, Himmelsbilder, Texturen) (von der offiziellen Quelle, mit Fassung und Prüfsumme) oder mit einem
# Satz und seinem Bezugsort verlangt. Fassung, Prüfsumme, Lizenz und Bezugsort stehen nur hier, in
# der Tabelle unten (und, für die IFC-Umgebung, in ihrer Anforderungsliste); der Hinweis
# HINWEIS-LIZENZEN.txt führt dieselben Bausteine, und die Probe tests/test_a1206_bausteine.py
# gleicht beide ab. Blender und die IFC-Umgebung laufen als eigene Prozesse (Regel 2): sie werden
# entpackt bzw. in einer eigenen Umgebung angelegt, nie in die Umgebung von Visbox gemischt.
# Ein Baustein, der scheitert (Netz, falsche Prüfsumme, kaputtes Archiv), bricht nur sich selbst ab.
# Fürs Prüfen ohne Netz gibt es zwei Nahtstellen, VISBOX_BAUSTEINE_TABELLE (eine Tabelle derselben
# Form mit anderen Adressen) und VISBOX_IFC_ANFORDERUNGEN; im Betrieb sind sie nicht gesetzt.
#
# Die Adressen dieser Tabelle sind die einzigen Fremdadressen im Skript; die Probe
# tests/test_a1178_linux_paket.py lässt genau die Hosts zu, die --bausteine braucht (Entscheid Steuerung
# 19.12.2026), jede andere Adresse im Skript bleibt rot. Seit A1229 liest tests/test_a1229_shell_adresse.py
# das Skript wie bash (Anführung, $'…', Verkettung, Erweiterungen): abgerufen wird nur in b_hole, nur mit
# der Adresse aus dieser Tabelle; jedes andere Abruf-Argument muss zur Prüfzeit feststehen.
#
# Tabelle. B: Schlüssel | Name | Fassung | Lizenz | Zustand (geholt: das Skript holt ihn mit
# --bausteine; verlangt: der Nutzer holt ihn) | Bezugsort | Satz. F (eine Datei eines geholten
# Bausteins): Schlüssel | Datei | Adresse | SHA-256 | Name.
bausteine="$daten/visbox/bausteine"
b_ordnung=(blender ifc himmel material umfeld sprache)

b_tabelle() {
  if [ -n "${VISBOX_BAUSTEINE_TABELLE:-}" ]; then cat -- "$VISBOX_BAUSTEINE_TABELLE"; return; fi
  cat <<'TABELLE'
B|blender|Blender|5.2.2|GPL-3.0-or-later (Binär-Release), nur als eigener Prozess|geholt|https://www.blender.org/download/|Blender 5.2.2 (rund 380 MB) von download.blender.org laden und entpacken.
B|ifc|IFC-Umgebung|IfcOpenShell 0.8.5|LGPL-3.0-or-later (das Wheel bindet CGAL, GPL-3.0-or-later, ein), nur im eigenen Environment|geholt|https://pypi.org/project/ifcopenshell/0.8.5/|IfcOpenShell 0.8.5 mit trimesh in einer eigenen Umgebung anlegen (fertige Wheels vom Paketindex, jedes mit Prüfsumme).
B|himmel|Himmelsbilder|8 Vorgabe-Himmel in 2k (Poly Haven, Stand 19.12.2026)|CC0-1.0|geholt|https://polyhaven.com/hdris|Acht Himmelsbilder (2k) von Poly Haven laden.
B|material|Texturen|11 Materialien in 1K-JPG (ambientCG, Stand 19.12.2026)|CC0-1.0|geholt|https://ambientcg.com|Elf Materialien (1K-JPG) von ambientCG laden und die Karten ablegen.
B|umfeld|Umfeld-Modelle|Poly Haven (Bäume, Büsche, Asphalt), Kenney Car Kit 3.1, ambientCG Grass004|CC0-1.0|verlangt|https://polyhaven.com/models|Bäume, Büsche, Autos, Gras und Asphalt lädt Visbox beim ersten Umfeld-Knoten selbst, mit Prüfsumme, in den Ordner AIIMAGING_UMFELD_ORDNER; das Skript holt sie nicht, weil die feste Adresse des Kenney-Pakets seit dem 19.12.2026 kein Zip mehr liefert und Poly Haven nur MD5 nennt.
B|sprache|Sprachmodell|qwen3:14b über Ollama|Apache-2.0 (qwen3:14b), MIT (Ollama)|verlangt|https://ollama.com/download|Das Sprachmodell für «Lot» (rund 9 GB) holt das Skript nicht: Ollama von ollama.com installieren (eigenes Programm, eigener Dienst) und danach «ollama pull qwen3:14b» ausführen.
F|blender|blender-5.2.2-linux-x64.tar.xz|https://download.blender.org/release/Blender5.2/blender-5.2.2-linux-x64.tar.xz|84098912789dc450e95697c4184fb8a90acbe5111c2ba4aede3fecb57806a168|blender-5.2.2
F|himmel|morgen__kloppenheim_06_puresky_2k.hdr|https://dl.polyhaven.org/file/ph-assets/HDRIs/hdr/2k/kloppenheim_06_puresky_2k.hdr|99451201586489ef3288c97bfac2a2ac232a5491c51a1faf0ec8ea39f3ccd533|morgen
F|himmel|mittag__kloofendal_43d_clear_puresky_2k.hdr|https://dl.polyhaven.org/file/ph-assets/HDRIs/hdr/2k/kloofendal_43d_clear_puresky_2k.hdr|462a3cc63bfcd9fe0299137a0f33f4ade84e237f4cb6115fe46f5ab400693fe6|mittag
F|himmel|abend__belfast_sunset_puresky_2k.hdr|https://dl.polyhaven.org/file/ph-assets/HDRIs/hdr/2k/belfast_sunset_puresky_2k.hdr|273003109ca1cfb798ce6b96e09ac8440f763d0ef0c376bbe77492613540b4a3|abend
F|himmel|blaue-stunde__qwantani_dusk_2_puresky_2k.hdr|https://dl.polyhaven.org/file/ph-assets/HDRIs/hdr/2k/qwantani_dusk_2_puresky_2k.hdr|440d1b5d29c79bea0985a13777642df6829e80399602a9d5f39bc20203ae6d1b|blaue-stunde
F|himmel|bedeckt__overcast_soil_puresky_2k.hdr|https://dl.polyhaven.org/file/ph-assets/HDRIs/hdr/2k/overcast_soil_puresky_2k.hdr|5414e1ac0c35e451d28595b2a2cba05e2ca301fdeb755b0a469408443093dafc|bedeckt
F|himmel|nebel__kloofendal_misty_morning_puresky_2k.hdr|https://dl.polyhaven.org/file/ph-assets/HDRIs/hdr/2k/kloofendal_misty_morning_puresky_2k.hdr|a59683cd08861fb18d69ee8f3938f50ec81c6feda5381e8b8576f340d5a25bb1|nebel
F|himmel|winter__snow_field_2k.hdr|https://dl.polyhaven.org/file/ph-assets/HDRIs/hdr/2k/snow_field_2k.hdr|b805424b9703b826cf86b9b35a3935ee1fcd824af0b15b50654df028fe68780d|winter
F|himmel|weiss__white_studio_06_2k.hdr|https://dl.polyhaven.org/file/ph-assets/HDRIs/hdr/2k/white_studio_06_2k.hdr|bc09cfa14109c988379eda025c99d2fe83552511d8a4dd7a78289ecc0f2a6f30|weiss
F|material|Concrete037_1K-JPG.zip|https://ambientcg.com/get?file=Concrete037_1K-JPG.zip|fc852504651b764b586636e1239a03d061fab0796c6dc33639f6bfd6caecc7f7|sichtbeton-sandgestrahlt
F|material|Concrete002_1K-JPG.zip|https://ambientcg.com/get?file=Concrete002_1K-JPG.zip|625d804cc77136532e4211dd92ac62fc43459bbf2abb5749014d351ecb24b905|sichtbeton-schalungsglatt
F|material|Wood096_1K-JPG.zip|https://ambientcg.com/get?file=Wood096_1K-JPG.zip|3aa0d5cddd866f5993c03a1a9bb036c1f7e82695cdf40f765cbea9faf91684ef|fichte
F|material|Bricks101_1K-JPG.zip|https://ambientcg.com/get?file=Bricks101_1K-JPG.zip|0de30f3f5e78086a6b475c38b138ae116945eb61144b51aea1e892deb9233199|backstein
F|material|Bricks054_1K-JPG.zip|https://ambientcg.com/get?file=Bricks054_1K-JPG.zip|0477cfdf106190768b599ef92f408f585cf8be98c756f331916a29cd1fc29558|klinker
F|material|Rock004_1K-JPG.zip|https://ambientcg.com/get?file=Rock004_1K-JPG.zip|92b65e63d69eddab1be06de52b9f20e1d907f1b04033f1fa94264a499fd8be7d|sandstein
F|material|Ground104_1K-JPG.zip|https://ambientcg.com/get?file=Ground104_1K-JPG.zip|bf8d7c4522963da37d6e8defaa1d0a84dbbe3667c857d56cd70ffb844f640486|stampflehm
F|material|Plaster002_1K-JPG.zip|https://ambientcg.com/get?file=Plaster002_1K-JPG.zip|99d88bd74b8b764eb376f5bb52b5c4a432ff13b989e72882be517c9b2fa13a03|verputz-weiss-glatt
F|material|Plaster003_1K-JPG.zip|https://ambientcg.com/get?file=Plaster003_1K-JPG.zip|3a47249643273c82c53d8d31c9caef43aec940a4c926cf0c74858a8e96631bf1|verputz-weiss-rau
F|material|Planks021_1K-JPG.zip|https://ambientcg.com/get?file=Planks021_1K-JPG.zip|9a593ffe4194132bd8c881558b47107f2c3c739018bbdad12fca5d877c90746a|holzlattung-fichte
F|material|Wood090A_1K-JPG.zip|https://ambientcg.com/get?file=Wood090A_1K-JPG.zip|bb01c66af32d6b189aea56d6c4e533555038032c335f784241adca656138e245|dreischichtplatte
TABELLE
}

b_ifc_anforderungen() {
  if [ -n "${VISBOX_IFC_ANFORDERUNGEN:-}" ]; then cat -- "$VISBOX_IFC_ANFORDERUNGEN"; return; fi
  cat <<'IFCANFORDERUNGEN'
ifcopenshell==0.8.5 \
    --hash=sha256:612e955ab0975bbc4134fe26c4c36d71a12525fd5c4b391573e6df3cd81713ec \
    --hash=sha256:dd154b121815e25bc4890f030bf2bdd8d99b059448e0d1205ac81388a3d321f4
shapely==2.2.0 \
    --hash=sha256:5d61088e2ef71dafad0dd4fae8a521cc1f20da4a89d3096bab5b3260b39b3052 \
    --hash=sha256:650a5f4d8a8e3c96982079d8c99b6ddbe6602bbd1e34c75c2b95dbc0d28ac997
numpy==2.4.6 \
    --hash=sha256:89cd468399cfd2504718f0ba50e410dca55a170b61a02ad92bb18c8a65186e93 \
    --hash=sha256:90f9849678c75fe7afa2d348ac842c168b0a4d3d61919687216dfc547976d853
isodate==0.7.2 \
    --hash=sha256:28009937d8031054830160fce6d409ed342816b543597cece116d966c6d99e15
python-dateutil==4.0.0 \
    --hash=sha256:a5e246f79eb80475e691bf93862cead98decd8a498cf53ba0516fcdc0f50dc1c
tzdata==2026.6 \
    --hash=sha256:0a10eec6e13ef16b627fabed9a5f2ba61a62b1c67f327305f4e7e412a70b4aec
six==1.17.0 \
    --hash=sha256:4721f391ed90541fddacab5acf947aa0d3dc7d27b2e1e8eda2be8970586c3274
lark==1.3.1 \
    --hash=sha256:c629b661023a014c37da873b4ff58a817398d12635d3bbb2c5a03be7fe5d1e12
typing-extensions==4.16.0 \
    --hash=sha256:481caa481374e813c1b176ada14e97f1f67a4539ce9cfeb3f350d78d6370c2e8
trimesh==5.2.5 \
    --hash=sha256:4e0bc8cfa393a2367d3a08a442f9f41e2de36537cb9f258ce7d7cba2d523f503
IFCANFORDERUNGEN
}

declare -A B_NAME B_FASSUNG B_LIZENZ B_ZUSTAND B_BEZUG B_SATZ B_DATEIEN b_status b_text
b_grund=""; b_kind=""; b_aufraeumen=()

b_name_ok() { local LC_ALL=C; [[ "$1" =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]] && [[ "$1" != *..* ]]; }

b_lade() {
  local zeile n=0 art
  local -a f
  while IFS= read -r zeile || [ -n "$zeile" ]; do
    n=$((n+1))
    case "$zeile" in ""|\#*) continue ;; esac
    IFS='|' read -ra f <<< "$zeile"
    art="${f[0]}"
    case "$art" in
      B)
        [ "${#f[@]}" -eq 8 ] && [ -n "${f[7]}" ] || scheitern "die Tabelle der Bausteine ist fehlerhaft (Zeile $n: eine B-Zeile braucht sieben Felder). Nächster Schritt: das Archiv vollständig neu entpacken."
        case " ${b_ordnung[*]} " in *" ${f[1]} "*) ;; *) scheitern "die Tabelle der Bausteine ist fehlerhaft (Zeile $n: unbekannter Baustein «${f[1]}»). Nächster Schritt: das Archiv vollständig neu entpacken." ;; esac
        case "${f[5]}" in geholt|verlangt) ;; *) scheitern "die Tabelle der Bausteine ist fehlerhaft (Zeile $n: Zustand «${f[5]}»). Nächster Schritt: das Archiv vollständig neu entpacken." ;; esac
        B_NAME[${f[1]}]="${f[2]}"; B_FASSUNG[${f[1]}]="${f[3]}"; B_LIZENZ[${f[1]}]="${f[4]}"
        B_ZUSTAND[${f[1]}]="${f[5]}"; B_BEZUG[${f[1]}]="${f[6]}"; B_SATZ[${f[1]}]="${f[7]}" ;;
      F)
        [ "${#f[@]}" -eq 6 ] && [ -n "${f[5]}" ] || scheitern "die Tabelle der Bausteine ist fehlerhaft (Zeile $n: eine F-Zeile braucht fünf Felder). Nächster Schritt: das Archiv vollständig neu entpacken."
        B_DATEIEN[${f[1]}]+="${f[2]}|${f[3]}|${f[4]}|${f[5]}"$'\n' ;;
      *) scheitern "die Tabelle der Bausteine ist fehlerhaft (Zeile $n: Zeilenart «$art»). Nächster Schritt: das Archiv vollständig neu entpacken." ;;
    esac
  done < <(b_tabelle)
  local k
  for k in "${b_ordnung[@]}"; do
    [ -n "${B_NAME[$k]:-}" ] || scheitern "die Tabelle der Bausteine ist unvollständig (kein Eintrag für $k). Nächster Schritt: das Archiv vollständig neu entpacken."
  done
}

# Wo ein geholter Baustein liegt (für die Auskunft und die Umgebungsdatei).
b_datei_zeilen() { local z; while IFS= read -r z; do [ -n "$z" ] && printf '%s\n' "$z"; done <<< "${B_DATEIEN[$1]:-}"; }
b_blender_pfad() {
  local datei
  datei="$(b_datei_zeilen blender | head -n1 | cut -d'|' -f1)"
  [ -n "$datei" ] && b_name_ok "$datei" && printf '%s\n' "$bausteine/blender/${datei%.tar.xz}/blender"
}
b_ifc_python() { printf '%s\n' "$bausteine/ifc-venv/bin/python"; }
b_ort() {
  case "$1" in
    blender) b_blender_pfad ;;
    ifc) b_ifc_python ;;
    himmel) printf '%s\n' "$bausteine/himmel" ;;
    material) printf '%s\n' "$bausteine/material" ;;
    umfeld) printf '%s\n' "$bausteine/umfeld" ;;
  esac
}
# Ist der Baustein da? (nur das Dasein; die Prüfsummen prüft das Holen)
b_da() {
  local datei adresse summe name basis
  case "$1" in
    blender) local p; p="$(b_blender_pfad)" || return 1; [ -x "$p" ] ;;
    ifc)
      local v="${B_FASSUNG[ifc]##* }"
      [ -x "$(b_ifc_python)" ] && "$(b_ifc_python)" -c 'import sys, importlib.metadata as m; sys.exit(0 if m.version("ifcopenshell") == sys.argv[1] else 1)' "$v" >/dev/null 2>&1 ;;
    himmel)
      local n=0
      while IFS='|' read -r datei adresse summe name; do
        n=$((n+1)); b_name_ok "$datei" && [ -f "$bausteine/himmel/$datei" ] || return 1
      done < <(b_datei_zeilen himmel)
      [ "$n" -gt 0 ] ;;
    material)
      local n=0
      while IFS='|' read -r datei adresse summe name; do
        n=$((n+1)); basis="${datei%.zip}"
        b_name_ok "$datei" && b_name_ok "$name" && [ -f "$bausteine/material/${name}__${basis}_Color.jpg" ] || return 1
      done < <(b_datei_zeilen material)
      [ "$n" -gt 0 ] ;;
    umfeld) return 1 ;;   # das Skript holt ihn nicht; Visbox lädt ihn selbst (verlangt)
    sprache) command -v ollama >/dev/null 2>&1 && ollama list 2>/dev/null | grep -q '^qwen3:14b' ;;
  esac
}

b_bericht() { printf '  %-10s %-12s %s\n' "$1" "$2" "$3"; }

# Auskunft ohne Netz und ohne etwas anzulegen: je Baustein vorhanden oder verlangt, mit Satz und Bezugsort.
b_zeigen() {
  local k
  b_lade
  echo "Bausteine nach der Installation (Fassung, Lizenz und Prüfsumme: HINWEIS-LIZENZEN.txt, Abschnitt 5):"
  for k in "${b_ordnung[@]}"; do
    if b_da "$k"; then
      b_bericht "$k" vorhanden "${B_NAME[$k]} ${B_FASSUNG[$k]}"
    elif [ "${B_ZUSTAND[$k]}" = geholt ]; then
      b_bericht "$k" verlangt "${B_NAME[$k]} fehlt noch. Mit «./install-linux.sh --nur-bausteine» holt das Skript es von ${B_BEZUG[$k]} (${B_FASSUNG[$k]}, ${B_LIZENZ[$k]})."
    else
      b_bericht "$k" verlangt "${B_SATZ[$k]} Bezugsort: ${B_BEZUG[$k]} (${B_FASSUNG[$k]}, ${B_LIZENZ[$k]})"
    fi
  done
  echo "Alle auf einmal holen (ausser Umfeld-Modellen und Sprachmodell): ./install-linux.sh --bausteine   (rund 1 GB, Netz nur jetzt)"
}

b_abbruch() {
  [ -n "$b_kind" ] && kill "$b_kind" 2>/dev/null
  local d
  for d in "${b_aufraeumen[@]:-}"; do [ -n "$d" ] && rm -rf -- "$d"; done
  echo "Visbox-Installation: abgebrochen (Signal). Halbe Dateien dieses Laufs sind entfernt; ein neuer Lauf mit --nur-bausteine setzt fort." >&2
  exit 130
}

# Eine Datei laden und gegen die Prüfsumme prüfen: erst unter «<ziel>.teil», dann unter dem Namen.
# Bei jedem Fehler bleibt weder die halbe noch die falsche Datei liegen; der Satz steht in b_grund.
b_hole() {
  local url="$1" ziel="$2" soll="$3" rc=0 err
  b_grund=""
  mkdir -p -- "$(dirname -- "$ziel")" || { b_grund="der Ordner für $(basename -- "$ziel") liess sich nicht anlegen"; return 1; }
  err="$(mktemp)"; b_aufraeumen+=("$err" "$ziel.teil")
  "$python" - "$url" "$ziel.teil" "$ziel" "$soll" 2>"$err" <<'PY' &
import hashlib, os, sys, urllib.error, urllib.parse, urllib.request
url, teil, ziel, soll = sys.argv[1:5]
frist = float(os.environ.get("VISBOX_ABRUF_FRIST", "60"))
def weg():
    try:
        os.unlink(teil)
    except OSError:
        pass
if urllib.parse.urlparse(url).scheme not in ("https", "http", "file"):
    print("die Adresse hat ein unbekanntes Schema", file=sys.stderr); sys.exit(3)
h = hashlib.sha256()
try:
    anfrage = urllib.request.Request(url, headers={"User-Agent": "visbox-installer/1"})
    with urllib.request.urlopen(anfrage, timeout=frist) as q, open(teil, "wb") as o:
        while True:
            block = q.read(1 << 20)
            if not block:
                break
            h.update(block)
            o.write(block)
except urllib.error.HTTPError as e:
    weg(); print(f"die Quelle antwortet mit Zustand {e.code}", file=sys.stderr); sys.exit(3)
except TimeoutError:
    weg(); print(f"die Quelle antwortet nicht innerhalb von {frist:.0f} s", file=sys.stderr); sys.exit(3)
except Exception as e:
    weg(); print(f"der Abruf scheiterte ({type(e).__name__})", file=sys.stderr); sys.exit(3)
if h.hexdigest() != soll:
    weg()
    print(f"die Prüfsumme stimmt nicht (erwartet {soll[:12]}…, erhalten {h.hexdigest()[:12]}…)", file=sys.stderr)
    sys.exit(4)
os.replace(teil, ziel)
PY
  b_kind=$!
  wait "$b_kind" || rc=$?
  b_kind=""
  if [ "$rc" -ne 0 ]; then
    b_grund="$(head -c 300 "$err" | tr '\n' ' ')"
    [ -n "$b_grund" ] || b_grund="der Abruf endete mit Zustand $rc"
    rm -f -- "$ziel.teil" "$err"
    return 1
  fi
  rm -f -- "$err"
  return 0
}

b_zu_wenig_platz() {  # Platz in KB prüfen am nächsten vorhandenen Ordner
  local d="$bausteine" frei
  while [ ! -e "$d" ]; do d="$(dirname "$d")"; done
  frei="$(df -Pk "$d" 2>/dev/null | awk 'NR==2 {print $4}')"
  [ -n "$frei" ] && [ "$frei" -lt 2097152 ]
}

b_blender() {
  local datei adresse summe name top roh
  IFS='|' read -r datei adresse summe name <<< "$(b_datei_zeilen blender | head -n1)"
  b_name_ok "$datei" || { b_grund="der Dateiname in der Tabelle ist nicht erlaubt"; return 1; }
  top="${datei%.tar.xz}"
  [ "$top" != "$datei" ] || { b_grund="die Datei in der Tabelle ist kein tar.xz"; return 1; }
  b_hole "$adresse" "$bausteine/blender/_geladen/$datei" "$summe" || return 1
  roh="$bausteine/blender/.entpackt-$$"; b_aufraeumen+=("$roh")
  rm -rf -- "$roh"; mkdir -p -- "$roh"
  tar -xJf "$bausteine/blender/_geladen/$datei" -C "$roh" --no-same-owner 2>/dev/null \
    || { b_grund="das Archiv $datei liess sich nicht entpacken"; rm -rf -- "$roh"; return 1; }
  [ -f "$roh/$top/blender" ] || { b_grund="im Archiv $datei fehlt $top/blender"; rm -rf -- "$roh"; return 1; }
  chmod u+x "$roh/$top/blender"
  rm -rf -- "$bausteine/blender/$top"
  mv -- "$roh/$top" "$bausteine/blender/$top" && rmdir -- "$roh" 2>/dev/null
  [ -x "$bausteine/blender/$top/blender" ]
}

b_ifc() {
  local venv="$bausteine/ifc-venv" anf v="${B_FASSUNG[ifc]##* }" err
  err="$(mktemp)"; anf="$(mktemp)"; b_aufraeumen+=("$err" "$anf")
  b_ifc_anforderungen > "$anf"
  [ -s "$anf" ] || { b_grund="die Anforderungsliste der IFC-Umgebung ist leer"; return 1; }
  if [ ! -x "$venv/bin/python" ] || ! "$venv/bin/python" -m pip --version >/dev/null 2>&1; then
    mkdir -p -- "$bausteine"
    "$python" -m venv "$venv" >"$err" 2>&1 \
      || { b_grund="die Umgebung $(basename "$venv") liess sich nicht anlegen (Paket python3-venv fehlt?): $(tail -n 2 "$err" | tr '\n' ' ')"; return 1; }
  fi
  "$venv/bin/python" -m pip install --disable-pip-version-check --require-hashes --only-binary=:all: -r "$anf" >"$err" 2>&1 \
    || { b_grund="pip hat die IFC-Umgebung nicht installiert (Prüfsumme, Netz oder zu wenig Platz): $(tail -n 3 "$err" | tr '\n' ' ')"; return 1; }
  "$venv/bin/python" -c 'import sys, importlib.metadata as m; sys.exit(0 if m.version("ifcopenshell") == sys.argv[1] else 1)' "$v" >/dev/null 2>&1 \
    || { b_grund="in der IFC-Umgebung fehlt IfcOpenShell $v nach der Installation"; return 1; }
  rm -f -- "$err" "$anf"
}

b_himmel() {
  local datei adresse summe name
  while IFS='|' read -r datei adresse summe name; do
    b_name_ok "$datei" || { b_grund="der Dateiname «$datei» in der Tabelle ist nicht erlaubt"; return 1; }
    [ -f "$bausteine/himmel/$datei" ] && continue
    echo "  lade $datei"
    b_hole "$adresse" "$bausteine/himmel/$datei" "$summe" || { b_grund="$datei: $b_grund"; return 1; }
  done < <(b_datei_zeilen himmel)
}

b_material() {
  local datei adresse summe name basis err
  err="$(mktemp)"; b_aufraeumen+=("$err")
  while IFS='|' read -r datei adresse summe name; do
    b_name_ok "$datei" && b_name_ok "$name" || { b_grund="der Name «$datei» oder «$name» in der Tabelle ist nicht erlaubt"; return 1; }
    basis="${datei%.zip}"
    [ -f "$bausteine/material/${name}__${basis}_Color.jpg" ] && continue
    echo "  lade $datei"
    b_hole "$adresse" "$bausteine/material/_zips/$datei" "$summe" || { b_grund="$datei: $b_grund"; return 1; }
    "$python" - "$bausteine/material/_zips/$datei" "$bausteine/material" "$name" "$basis" >"$err" 2>&1 <<'PY' || { b_grund="$datei: $(head -c 300 "$err" | tr '\n' ' ')"; return 1; }
import os, sys, zipfile
zipp, ziel, name, basis = sys.argv[1:5]
karten = ("Color", "Roughness", "NormalGL", "Displacement", "AmbientOcclusion")
try:
    z = zipfile.ZipFile(zipp)
except zipfile.BadZipFile:
    print("das Zip ist beschädigt"); sys.exit(3)
namen = set(z.namelist())
if f"{basis}_Color.jpg" not in namen:
    print(f"die Farbkarte {basis}_Color.jpg fehlt im Zip"); sys.exit(4)
for karte in karten:
    m = f"{basis}_{karte}.jpg"
    if m not in namen:
        continue
    if z.getinfo(m).file_size > 200 * 1024 * 1024:
        print(f"{m} ist grösser als 200 MB"); sys.exit(5)
    aus = os.path.join(ziel, f"{name}__{m}")
    with open(aus + ".teil", "wb") as o:
        o.write(z.read(m))
    os.replace(aus + ".teil", aus)
PY
  done < <(b_datei_zeilen material)
  rm -f -- "$err"
}

b_umgebungsdatei() {  # die Orte, an denen Visbox die Bausteine findet (AIIMAGING_* aus den Quellen)
  local k ziel="$bausteine/umgebung.sh" var
  { echo "# Von install-linux.sh geschrieben (A1206): die Orte der Bausteine für Visbox."
    echo "# Laden mit:  . \"$ziel\"   (oder die Zeile in ~/.bashrc eintragen), danach visbox starten."
    for k in blender ifc himmel material; do
      b_da "$k" || continue
      case "$k" in
        blender) var=AIIMAGING_BLENDER ;; ifc) var=AIIMAGING_IFC_PYTHON ;; himmel) var=AIIMAGING_HIMMEL_ORDNER ;;
        material) var=AIIMAGING_MATERIAL_ORDNER ;;
      esac
      printf 'export %s=%q\n' "$var" "$(b_ort "$k")"
    done
    # Der Ordner für das, was Visbox selbst lädt (Umfeld-Modelle); das Skript legt ihn an, füllt ihn nicht.
    printf 'export AIIMAGING_UMFELD_ORDNER=%q\n' "$bausteine/umfeld"; } > "$ziel.teil" && mv -- "$ziel.teil" "$ziel"
}

b_holen() {
  local k rc=0 fehler=0 gestartet
  b_lade
  schreibbar "$bausteine" || abweisen "in $bausteine kann nicht geschrieben werden. Nächster Schritt: die Rechte des eigenen Heimordners prüfen."
  if b_zu_wenig_platz; then abweisen "in $bausteine ist weniger als 2 GB frei; Blender und die übrigen Bausteine brauchen rund 1,5 GB. Nächster Schritt: Platz schaffen und das Skript mit --nur-bausteine erneut starten."; fi
  mkdir -p -- "$bausteine" || abweisen "$bausteine liess sich nicht anlegen. Nächster Schritt: die Rechte des eigenen Heimordners prüfen."
  trap b_abbruch INT TERM
  echo "Hole die Bausteine (das Netz wird nur jetzt gebraucht; jede Datei wird gegen ihre Prüfsumme geprüft)."
  mkdir -p -- "$bausteine/umfeld" || abweisen "$bausteine/umfeld liess sich nicht anlegen. Nächster Schritt: die Rechte des eigenen Heimordners prüfen."
  for k in blender ifc himmel material; do
    b_grund=""
    if b_da "$k"; then b_status[$k]=vorhanden; b_text[$k]="${B_NAME[$k]} ${B_FASSUNG[$k]}"; continue; fi
    echo "${B_NAME[$k]} ..."
    rc=0; b_aufraeumen=()
    case "$k" in
      blender) b_blender || rc=1 ;; ifc) b_ifc || rc=1 ;; himmel) b_himmel || rc=1 ;;
      material) b_material || rc=1 ;;
    esac
    for gestartet in "${b_aufraeumen[@]:-}"; do [ -n "$gestartet" ] && rm -rf -- "$gestartet"; done
    b_aufraeumen=()
    if [ "$rc" -eq 0 ]; then
      b_status[$k]=geholt; b_text[$k]="${B_NAME[$k]} ${B_FASSUNG[$k]}, ${B_LIZENZ[$k]}"
    else
      fehler=$((fehler+1)); b_status[$k]=abgebrochen
      b_text[$k]="${B_NAME[$k]}: ${b_grund}"
      echo "Visbox-Installation: Baustein ${B_NAME[$k]} abgebrochen: ${b_grund}. Nächster Schritt: Netz und freien Platz prüfen und «./install-linux.sh --nur-bausteine» erneut starten (Fertiges bleibt, ein neuer Lauf setzt fort). Stimmt die Prüfsumme auch dann nicht, hat die Quelle die Datei geändert: nichts davon verwenden und es melden." >&2
    fi
  done
  trap - INT TERM
  b_umgebungsdatei || echo "Visbox-Installation: die Datei $bausteine/umgebung.sh liess sich nicht schreiben. Nächster Schritt: die Rechte prüfen und das Skript erneut starten." >&2
  echo "Bausteine:"
  for k in blender ifc himmel material; do b_bericht "$k" "${b_status[$k]}" "${b_text[$k]}"; done
  for k in umfeld sprache; do
    b_bericht "$k" verlangt "${B_SATZ[$k]} Bezugsort: ${B_BEZUG[$k]} (${B_FASSUNG[$k]}, ${B_LIZENZ[$k]})"
  done
  [ -f "$bausteine/umgebung.sh" ] && echo "Die Orte für Visbox stehen in $bausteine/umgebung.sh; laden mit:  . \"$bausteine/umgebung.sh\""
  [ "$fehler" -eq 0 ] || return 3
}

if [ "$modus" = "zeigen" ]; then b_zeigen; exit 0; fi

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

if [ "$modus" = "nur" ]; then
  b_holen || exit $?
  exit 0
fi

whl=""
for w in "$hier"/visbox-*-py3-none-any.whl; do [ -f "$w" ] && { whl="$w"; break; }; done
[ -n "$whl" ] || abweisen "das Visbox-Wheel fehlt neben dem Skript (visbox-<fassung>-py3-none-any.whl). Nächster Schritt: das Archiv vollständig neu entpacken."
[ -f "$hier/anforderungen-linux.txt" ] || abweisen "anforderungen-linux.txt fehlt neben dem Skript. Nächster Schritt: das Archiv vollständig neu entpacken."

# 3 · Ziel und Rechte, bevor etwas angelegt wird
case "$ziel" in /*) ;; *) ziel="$PWD/$ziel" ;; esac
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
"$vpy" -m pip install --disable-pip-version-check --require-hashes --only-binary=:all: \
  -r "$hier/anforderungen-linux.txt" \
  || scheitern "die Rechen-Umgebung liess sich nicht installieren (Meldung von pip oben). Häufige Gründe: kein Netz zum Paketindex, zu wenig Platz (rund 8 GB frei nötig) oder eine beschädigte Datei (Prüfsumme). Nächster Schritt: Netz und freien Platz prüfen und das Skript erneut starten; schon Geladenes bleibt."
echo "Installiere Visbox."
"$vpy" -m pip install --disable-pip-version-check --no-deps "$whl" \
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

# 7 · Bausteine
if [ "$modus" = "bausteine" ]; then
  b_holen || exit $?
else
  b_zeigen
fi
