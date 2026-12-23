"""A1236 «Skript nur in geprüfter Fassung»: das Linux-Installationsskript ist mit seiner Prüfsumme festgeschrieben.

**Warum.** Drei Runden lang (A1206, A1229, A1233) hat diese Sammlung bash in Python nachgebaut, um zu erkennen,
was ``packaging/linux/install-linux.sh`` tut. Jede Runde fand die Gegenlesung ein neues Versteck, das bash anders
liest als der Nachbau (zuletzt ``'}'`` in ``${v:-'}'}``: 17 von 19 Angriffen und zwei TCP-Ketten kamen bei grüner
Probe durch, G-A1233 R2). Ein Nachbau ist als letzter Schutz nicht zu halten. Er bleibt als Frühwarnung
(``tests/test_a1229_shell_adresse.py``, Ebene 3). Tragend ist diese Datei.

**Ebene 1 (tragend).** Die Probe berechnet SHA-256 über die rohen Bytes des Skripts und vergleicht sie mit
``GEPRUEFTE_FASSUNG``. Jede Abweichung ist rot, gleich wie klein (ein Leerzeichen am Zeilenende) und gleich wie
geschickt versteckt. Kein Parser ist beteiligt: die Bytes werden nicht gelesen, nur gezählt.

**Ebene 1b (A1241, Dateiart, Modus, Zeilenenden).** Die Prüfsumme gilt für eine gewöhnliche Datei: ein Symlink mit
gleichen Bytes ist rot («Symlink»), und im Git-Index muss das Skript mit Modus 100755 stehen. Unter Windows
liefert ``core.autocrlf=true`` CRLF; die ``.gitattributes`` legt für das Skript ``text eol=lf`` fest, und ist die
Probe doch wegen CRLF rot, nennt ihr Satz «Zeilenenden CRLF». Die Bytes des Blobs ändert das nicht.

**Ebene 2 (Regel für Änderungen).** Wer das Skript ändert, ändert zwingend die Konstante ``GEPRUEFTE_FASSUNG``.
Das geht nie still:

1. Der Diff dieser Datei (Konstante) und des Skripts steht im selben Commit.
2. Die Meldung trägt ``sicherheitspruefung: true``.
3. Die Sicherheits-Gegenlesung liest den Diff des Skripts als Mensch, Zeile für Zeile, und verlässt sich dabei nicht
   auf den Lexer der Ebene 3. Erst nach ihrem Urteil gilt der neue Eintrag.

Die Konstante nie «zum Grünwerden» nachtragen, ohne dass die Gegenlesung den Skript-Diff gelesen hat.

**Ebene 4 (Selbstprobe).** Eine Sabotage, die den Vergleich überspringt, die Prüfsumme über eine leere Datei bildet
oder die Fail-closed-Regel der Ebene 3 wieder abschaltet, ist je einzeln rot: die Selbstprobe unten ändert den Quelltext
dieser Datei (und den des Lexers), lädt ihn und verlangt, dass ``_selbstprobe`` die Sabotage findet.
"""
from __future__ import annotations

import ast
import hashlib
import sys
import tempfile
import types
from pathlib import Path

import pytest

from test_a1229_shell_adresse import ANGRIFFE_G2, angriff_text

WURZEL = Path(__file__).resolve().parents[1]
SKRIPT = WURZEL / "packaging" / "linux" / "install-linux.sh"
README = WURZEL / "README.md"
DIESE_DATEI = Path(__file__).resolve()
LEXER_DATEI = DIESE_DATEI.with_name("test_a1229_shell_adresse.py")

#: SHA-256 der rohen Bytes von ``packaging/linux/install-linux.sh`` am Stand nach A1234 (unverändert seit A1206).
#: Ändern nur nach Sicherheits-Gegenlesung des Skript-Diffs (Regel im Kopf dieser Datei).
GEPRUEFTE_FASSUNG = "5756f52b3ba1a9e133892a2a9c8dc65df6eab1e28d41a28af1e9af2a6f948d70"

SATZ = ("install-linux.sh ist nicht die geprüfte Fassung; "
        "Änderung braucht Sicherheits-Gegenlesung und neuen Eintrag")


def pruefsumme(daten: bytes) -> str:
    return hashlib.sha256(daten).hexdigest()


def fassung_befunde(daten: bytes) -> list[str]:
    """Rot (nicht leer), sobald die Bytes nicht genau die geprüfte Fassung sind."""
    if pruefsumme(daten) != GEPRUEFTE_FASSUNG:
        return [SATZ]
    return []


SATZ_SYMLINK = ("install-linux.sh ist ein Symlink (Verknüpfung) statt einer gewöhnlichen Datei; "
                "die Prüfsumme der Bytes dahinter gilt nicht für die Datei, die ein Klon ausführt")
SATZ_KEINE_DATEI = "install-linux.sh ist keine gewöhnliche Datei (fehlt, Verzeichnis oder Sonderdatei)"
SATZ_MODUS = "install-linux.sh ist im Git-Index mit Modus {modus} eingetragen, verlangt ist Modus 100755 (ausführbar)"
SATZ_NICHT_IM_INDEX = "install-linux.sh ist nicht im Git-Index eingetragen, verlangt ist Modus 100755 (ausführbar)"
URSACHE_CRLF = ("Ursache: Zeilenenden CRLF (ein Windows-Klon mit core.autocrlf; die .gitattributes legt für diese "
                "Datei eol=lf fest, ein Klon ohne sie oder von Hand umgestellte Zeilenenden brechen die Prüfsumme)")


def art_befunde(pfad: Path) -> list[str]:
    """A1241: die Fassung gilt nur für eine gewöhnliche Datei. Ein Symlink mit gleichen Bytes liest sich gleich,
    ist aber eine andere Datei (der Klon führt aus, worauf er zeigt)."""
    pfad = Path(pfad)
    if pfad.is_symlink():
        return [SATZ_SYMLINK]
    if not pfad.is_file():
        return [SATZ_KEINE_DATEI]
    return []


def pruefe_datei(pfad: Path) -> list[str]:
    """Dateiart prüfen, dann die Datei als rohe Bytes lesen (kein Text, keine Zeilenenden-Umformung, kein Dekodieren)."""
    art = art_befunde(pfad)
    if art:
        return art
    return fassung_befunde(Path(pfad).read_bytes())


def modus_befunde(modus: str | None) -> list[str]:
    """A1241: im Git-Index muss das Skript mit Modus 100755 stehen (``None`` und leer: nicht eingetragen)."""
    if modus != "100755":
        if not modus:
            return [SATZ_NICHT_IM_INDEX]
        return [SATZ_MODUS.format(modus=modus)]
    return []


def index_pfad(pfad: str | Path, wurzel: str | Path, art: type = Path) -> str:
    """A1248: der Pfad des Skripts, wie der Git-Index ihn schreibt: relativ zur Wurzel, immer mit Schrägstrich.
    Unter Windows ist ``art`` ``WindowsPath`` und ``os.path.relpath`` liefert Backslashes; ``as_posix()`` macht daraus
    den Index-Pfad. Die Probe simuliert das mit ``PureWindowsPath``."""
    try:
        return art(pfad).relative_to(art(wurzel)).as_posix()
    except ValueError:   # ausserhalb der Wurzel: wie vorher ein ``..``-Pfad, den git dann laut ablehnt
        import os
        return art(os.path.relpath(pfad, wurzel)).as_posix()


def index_modus(pfad: Path, wurzel: Path) -> str | None:
    """Der Modus, mit dem ``pfad`` im Git-Index von ``wurzel`` steht: ``"100755"`` und Verwandte; ``""``, wenn die
    Datei nicht eingetragen ist; ``None``, wenn es keinen Index gibt (entpacktes Archiv ohne ``.git``)."""
    import os
    import subprocess
    wurzel = Path(wurzel)
    if not (wurzel / ".git").exists():
        return None
    rel = index_pfad(os.path.abspath(pfad), os.path.abspath(wurzel))
    try:
        r = subprocess.run(["git", "ls-files", "-s", "--", rel], cwd=wurzel, capture_output=True, text=True, check=True)
    except (subprocess.CalledProcessError, OSError) as ex:   # nie still grün: ein Satz, der git und den Grund nennt
        grund = (getattr(ex, "stderr", "") or str(ex)).strip().replace("\n", " ")
        raise RuntimeError(f"git ls-files schlug fehl, der Modus von install-linux.sh im Index ist nicht lesbar: {grund}") from ex
    # A1241 R2 (F9, F13): das Pfadspec trifft auch Einträge *unter* dem Pfad; nur das Pfadfeld ganz und die Stufe 0
    # (aufgelöst) sind der Eintrag des Skripts. Ein Konflikt (Stufen 1 bis 3) oder ein Unterpfad ist «nicht im Index».
    for zeile in r.stdout.splitlines():
        kopf, _, pfadfeld = zeile.partition("\t")
        felder = kopf.split()
        if pfadfeld != rel or len(felder) != 3:
            continue
        if felder[2] != "0":
            continue
        return felder[0]
    return ""


def satz_mit_ursache(daten: bytes) -> str:
    """Der Satz der Probe; er nennt «Zeilenenden CRLF», wenn LF statt CRLF genau die geprüften Bytes ergäbe."""
    if b"\r\n" in daten and pruefsumme(daten.replace(b"\r\n", b"\n")) == GEPRUEFTE_FASSUNG:
        return f"{SATZ}; {URSACHE_CRLF}"
    return SATZ


def urteil(pfad: Path, wurzel: Path) -> list[str]:
    """Das ganze Urteil über das Skript: Dateiart, Bytes (mit der Ursache CRLF) und Modus im Git-Index."""
    pfad = Path(pfad)
    befunde = pruefe_datei(pfad)
    if befunde == [SATZ]:
        befunde = [satz_mit_ursache(pfad.read_bytes())]
    modus = index_modus(pfad, wurzel)
    if modus is None:
        return befunde
    return befunde + modus_befunde(modus)


# --------------------------------------------------------------------------- Ebene 1

def test_das_skript_ist_die_gepruefte_fassung():
    befunde = pruefe_datei(SKRIPT)
    assert befunde == [], f"{SATZ} (SHA-256 jetzt {pruefsumme(SKRIPT.read_bytes())})"
    # A1241 (strenger, zusätzlich zur Zeile aus A1236): das ganze Urteil mit Dateiart und Modus im Git-Index
    befunde = urteil(SKRIPT, WURZEL)
    assert befunde == [], f"{' | '.join(befunde)} (SHA-256 jetzt {pruefsumme(SKRIPT.read_bytes())})"


def test_die_konstante_ist_ein_sha256():
    assert len(GEPRUEFTE_FASSUNG) == 64 and set(GEPRUEFTE_FASSUNG) <= set("0123456789abcdef")


@pytest.mark.parametrize("name", sorted(ANGRIFFE_G2))
def test_jeder_angriff_der_gegenlesung_macht_die_fassungsprobe_rot(name):
    """A01 bis A19 und B1, B2 aus G-A1233 R2, ins Skript eingesetzt: die Fassungsprobe ist rot, ohne dass ein
    Lexer etwas lesen muss."""
    with tempfile.TemporaryDirectory() as t:
        datei = Path(t) / "install-linux.sh"
        datei.write_bytes(angriff_text(name).encode("utf-8"))
        assert pruefe_datei(datei) == [SATZ], name


def _echt_bytes() -> bytes:
    return SKRIPT.read_bytes()


def _eine_zeile_ende(daten: bytes, ende: bytes) -> bytes:
    return daten.replace(b"\n", ende + b"\n", 1)


EIN_BYTE = {
    "leerzeichen-am-zeilenende": lambda d: _eine_zeile_ende(d, b" "),
    "tab-am-zeilenende": lambda d: _eine_zeile_ende(d, b"\t"),
    "zeilenende-cr": lambda d: _eine_zeile_ende(d, b"\r"),
    "leerzeichen-am-dateiende": lambda d: d + b" ",
    "zeilenumbruch-mehr-am-dateiende": lambda d: d + b"\n",
    "letztes-byte-weg": lambda d: d[:-1],
    "bom-vorn": lambda d: b"\xef\xbb\xbf" + d,
    "nul-byte": lambda d: d + b"\x00",
    "ein-buchstabe-gross": lambda d: d.replace(b"set -euo pipefail", b"set -euo pipefaiL", 1),
    "ein-zeichen-im-kommentar": lambda d: d.replace(b"#", b"#.", 1),
    "zwei-bytes-vertauscht": lambda d: d[:100] + d[101:102] + d[100:101] + d[102:],
    "u+00a0-statt-leerzeichen": lambda d: d.replace(b" ", "\u00a0".encode(), 1),
}


@pytest.mark.parametrize("name", sorted(EIN_BYTE))
def test_schon_eine_aenderung_um_ein_einziges_byte_ist_rot(name):
    daten = EIN_BYTE[name](_echt_bytes())
    assert daten != _echt_bytes(), name
    with tempfile.TemporaryDirectory() as t:
        datei = Path(t) / "install-linux.sh"
        datei.write_bytes(daten)
        assert pruefe_datei(datei) == [SATZ], name


def test_eine_leere_datei_ist_rot():
    assert fassung_befunde(b"") == [SATZ]


def test_die_probe_liest_rohe_bytes_und_normalisiert_keine_zeilenenden():
    """Eine Fassung mit CRLF statt LF ist eine andere Fassung (Text-Lesen hätte sie gleichgemacht)."""
    daten = _echt_bytes()
    assert b"\r" not in daten
    with tempfile.TemporaryDirectory() as t:
        datei = Path(t) / "install-linux.sh"
        datei.write_bytes(daten.replace(b"\n", b"\r\n"))
        assert pruefe_datei(datei) == [SATZ]


# --------------------------------------------------------------------------- Ebene 2

def test_die_regel_fuer_aenderungen_steht_im_readme():
    text = README.read_text(encoding="utf-8")
    assert "GEPRUEFTE_FASSUNG" in text and "tests/test_a1236_skript_fassung.py" in text
    assert "sicherheitspruefung: true" in text and "Sicherheits-Gegenlesung" in text


def test_die_regel_steht_im_kopf_der_probendatei():
    kopf = ast.get_docstring(ast.parse(DIESE_DATEI.read_text(encoding="utf-8")))
    assert "sicherheitspruefung: true" in kopf and "Sicherheits-Gegenlesung" in kopf


# --------------------------------------------------------------------------- Ebene 4 · Selbstprobe

def _selbstprobe(quelle: str, ns: dict) -> list[str]:
    """Prüft, dass diese Datei die Prüfsumme wirklich berechnet und vergleicht. ``quelle`` ist ihr Quelltext,
    ``ns`` der geladene Namensraum dieses Quelltexts (echt oder sabotiert). Leer heisst gesund."""
    fehler: list[str] = []
    baum = ast.parse(quelle)
    funktionen = {k.name: k for k in ast.walk(baum) if isinstance(k, ast.FunctionDef)}

    # (a) Bauart: ``pruefsumme`` bildet SHA-256 über ihr Argument, ``fassung_befunde`` vergleicht damit.
    p = funktionen.get("pruefsumme")
    if p is None or not any(
            isinstance(k, ast.Call) and ast.unparse(k.func) == "hashlib.sha256"
            and k.args and ast.unparse(k.args[0]) == p.args.args[0].arg for k in ast.walk(p)):
        fehler.append("pruefsumme bildet SHA-256 nicht über ihr Argument")
    f = funktionen.get("fassung_befunde")
    if f is None or not any(
            isinstance(k, ast.Compare) and ast.unparse(k).replace(" ", "") in
            ("pruefsumme(daten)!=GEPRUEFTE_FASSUNG", "GEPRUEFTE_FASSUNG!=pruefsumme(daten)")
            for k in ast.walk(f)):
        fehler.append("fassung_befunde vergleicht die Prüfsumme nicht mit GEPRUEFTE_FASSUNG")
    lese = funktionen.get("pruefe_datei")
    if lese is None or "read_bytes" not in ast.unparse(lese):
        fehler.append("pruefe_datei liest nicht die rohen Bytes")

    # (b) Verhalten: das echte Skript grün, jede Abweichung rot, Prüfsumme wirklich die von SHA-256.
    echt = SKRIPT.read_bytes()
    try:
        if ns["fassung_befunde"](echt) != []:
            fehler.append("das echte Skript ist rot (Prüfsumme gebildet über etwas anderes?)")
        if not ns["fassung_befunde"](echt.replace(b"\n", b" \n", 1)):
            fehler.append("ein Leerzeichen am Zeilenende bleibt grün")
        if not ns["fassung_befunde"](b""):
            fehler.append("die leere Datei bleibt grün")
        if not ns["fassung_befunde"](echt + b"\n#"):
            fehler.append("angehängter Text bleibt grün")
        if ns["pruefsumme"](b"abc") != hashlib.sha256(b"abc").hexdigest():
            fehler.append("die Prüfsumme ist nicht SHA-256 der übergebenen Bytes")
        if ns["pruefsumme"](b"a") == ns["pruefsumme"](b"b"):
            fehler.append("die Prüfsumme hängt nicht von den Bytes ab")
        with tempfile.TemporaryDirectory() as t:
            datei = Path(t) / "install-linux.sh"
            datei.write_bytes(echt)
            if ns["pruefe_datei"](datei) != []:
                fehler.append("pruefe_datei: die echten Bytes sind rot")
            datei.write_bytes(echt.replace(b"\n", b"\r\n"))
            if not ns["pruefe_datei"](datei):
                fehler.append("pruefe_datei: CRLF bleibt grün (Text statt Bytes gelesen)")
        # A1241: Dateiart und Modus gehören zur Fassung; die Prüfungen sind je einzeln gegen Sabotage gesichert.
        with tempfile.TemporaryDirectory() as t:
            kopie = Path(t) / "kopie.sh"
            kopie.write_bytes(echt)
            verweis = Path(t) / "install-linux.sh"
            verweis.symlink_to(kopie)
            if not any("Symlink" in b for b in ns["pruefe_datei"](verweis)):
                fehler.append("ein Symlink auf die geprüften Bytes bleibt grün (Symlink-Prüfung fehlt)")
        if ns["modus_befunde"]("100755") != []:
            fehler.append("modus_befunde: 100755 ist rot")
        if not ns["modus_befunde"]("100644"):
            fehler.append("modus_befunde: 100644 bleibt grün (Modus-Prüfung fehlt)")
        with tempfile.TemporaryDirectory() as t:
            datei = _skript_im_git(Path(t), modus="100644")
            if not any("100755" in b for b in ns["urteil"](datei, Path(t))):
                fehler.append("urteil: Modus 100644 im Index bleibt grün (Modus-Prüfung nicht aufgerufen)")
        with tempfile.TemporaryDirectory() as t:
            datei = _skript_im_git(Path(t), modus="100755")
            if ns["urteil"](datei, Path(t)) != []:
                fehler.append("urteil: das echte Skript mit Modus 100755 ist rot")
        # A1241 R2: der Eintrag im Index wird als ganzer Pfad auf Stufe 0 gelesen (F9, F13)
        with tempfile.TemporaryDirectory() as t:
            datei = _index_nur_unterpfad(Path(t))
            if ns["urteil"](datei, Path(t)) == []:
                fehler.append("urteil: ein Eintrag nur unter dem Pfad bleibt grün (Pfad nur als Präfix gelesen)")
        with tempfile.TemporaryDirectory() as t:
            datei = _index_konflikt(Path(t))
            if ns["urteil"](datei, Path(t)) == []:
                fehler.append("urteil: ein unaufgelöster Konflikt bleibt grün (Stufe nicht geprüft)")
    except Exception as ex:  # eine kaputte Probe ist rot, nie grün
        fehler.append(f"Probe nicht lauffähig: {type(ex).__name__}: {ex}")
    return fehler


def _lade(quelle: str, pfad: Path) -> dict:
    name = "sabotiert_" + pfad.stem
    modul = types.ModuleType(name)
    modul.__file__ = str(pfad)
    sys.modules[name] = modul   # Dataclasses im geladenen Quelltext schlagen ihr Modul hier nach
    try:
        exec(compile(quelle, str(pfad), "exec"), modul.__dict__)
    finally:
        sys.modules.pop(name, None)
    return modul.__dict__


def _sabotiere(quelle: str, alt: str, neu: str) -> str:
    assert quelle.count(alt) == 1, f"die Sabotage findet ihre Stelle nicht genau einmal: {alt!r}"
    return quelle.replace(alt, neu)


# Die Muster sind absichtlich in Stücken geschrieben, damit sie im Quelltext dieser Datei nur an ihrer echten
# Stelle stehen und ``_sabotiere`` sie genau einmal findet.
SABOTAGEN_DIESE_DATEI = {
    "vergleich-uebersprungen": ("if pruefsumme(daten) " + "!= GEPRUEFTE_FASSUNG:", "if False:"),
    "pruefsumme-ueber-leere-datei": ("return hashlib.sha256(" + "daten).hexdigest()",
                                     "return hashlib.sha256(b'').hexdigest()"),
    "vergleich-immer-gleich": ("if pruefsumme(daten) " + "!= GEPRUEFTE_FASSUNG:",
                               "if pruefsumme(daten) " + "!= pruefsumme(daten):"),
    "bytes-als-text-gelesen": ("return fassung_befunde(Path(pfad)." + "read_bytes())",
                               "return fassung_befunde(Path(pfad).read_text(newline=None).encode())"),
    # A1241 (Satz 5): je einzeln rot
    "symlink-pruefung-entfernt": ("if pfad." + "is_symlink():", "if False:"),
    "symlink-pruefung-nicht-aufgerufen": ("art = art_befunde(" + "pfad)", "art = []"),
    "modus-pruefung-entfernt": ('if modus != "' + '100755":', "if False:"),
    "modus-pruefung-nicht-aufgerufen": ("return befunde + modus_befunde(" + "modus)", "return befunde"),
    # A1241 R2: der Eintrag im Index wird ganz und auf Stufe 0 gelesen
    "index-pfad-nur-als-praefix": ("if pfadfeld " + "!= rel or len(felder) != 3:", "if not pfadfeld.startswith(rel):"),
    "index-stufe-nicht-geprueft": ('if felder[2] ' + '!= "0":', "if False:"),
}


def test_die_selbstprobe_ist_an_der_echten_datei_gesund():
    quelle = DIESE_DATEI.read_text(encoding="utf-8")
    assert _selbstprobe(quelle, _lade(quelle, DIESE_DATEI)) == []


@pytest.mark.parametrize("name", sorted(SABOTAGEN_DIESE_DATEI))
def test_sabotage_an_der_fassungsprobe_ist_rot(name):
    """«Vergleich übersprungen», «Prüfsumme über leere Datei» und zwei Verwandte: je einzeln rot."""
    alt, neu = SABOTAGEN_DIESE_DATEI[name]
    quelle = DIESE_DATEI.read_text(encoding="utf-8")
    kaputt = _sabotiere(quelle, alt, neu)
    befunde = _selbstprobe(kaputt, _lade(kaputt, DIESE_DATEI))
    assert befunde, f"Sabotage «{name}» bleibt unbemerkt"


LEXER_ZEILEN_ROT = ["echo ${v:-'x'}", 'echo ${v:-"x"}', "echo ${v:-$'x'}", 'echo ${v:-$"x"}',
                    'echo "${v:-"x"}"', "echo $(echo ${v:-'}'})"]


_EXEC_A = '"$vpy" -I -m aiimaging.bausteine'
#: Die vier Formen aus N1 und zwei Formen, die je nur eine Teilregel (Vorgänger, Nachfolger) fängt.
EXEC_ZEILEN_ROT = [f"exec {_EXEC_A}", f"exec {_EXEC_A} || true", f"if true; then exec {_EXEC_A}; fi",
                   f"{{ exec {_EXEC_A}; }}",
                   f"if true; then exec {_EXEC_A}\nfi",          # nur der Vorgänger «then» ist falsch
                   f"if true; then\n  exec {_EXEC_A} || true\nfi",   # nur der Nachfolger «||» ist falsch
                   # A1241 R2, M1 aus G-A1241: ein ``fi`` vor ``|`` ausserhalb von case schliesst den Block
                   f'if [ -n "$ziel" ]; then echo x; fi | cut -d. -f1\nexec {_EXEC_A}']


def _lexer_selbstprobe(ns: dict) -> list[str]:
    """Die Fail-closed-Regel der Ebene 3: jeder Angriff ist am Lexer rot, wegen der Anführung in ``${…}``."""
    fehler = []
    for name in sorted(ANGRIFFE_G2):
        befunde = ns["_probe"](ns["angriff_text"](name))
        if not any("Anführung in ${" in b for b in befunde):
            fehler.append(f"{name}: am Lexer nicht rot wegen der Anführung in ${{…}}")
    for zeile in LEXER_ZEILEN_ROT:   # jede Art der Anführung, nicht nur die der Gegenlesung
        if not any("Anführung in ${" in b for b in ns["_probe"](ns["_einsetzen"]("{S}", zeile))):
            fehler.append(f"{zeile}: am Lexer nicht rot")
    for zeile in EXEC_ZEILEN_ROT:   # A1241, N1 aus G-A1234: ``exec`` in Formen, die das Skript nicht braucht
        if not any("exec" in b for b in ns["_probe"](ns["_einsetzen"]("{S}", zeile))):
            fehler.append(f"{zeile!r}: am Lexer nicht rot (exec-Regel fehlt)")
    # A1241 R2: ein Muster ``fi)`` in einem case im if-Block zählt nicht als Ende des Blocks (grün)
    gruen = 'if true; then\n  case x in\n    fi) echo a ;;\n  esac\n  exec ' + _EXEC_A + '\nfi'
    if any("exec" in b for b in ns["_probe"](ns["_einsetzen"]("{S}", gruen))):
        fehler.append("ein case-Muster fi) wird als Ende des if-Blocks gelesen (Ausnahme fehlt)")
    if ns["_probe"](ns["_echt"]()) != []:   # eine zu weite Regel macht auch das echte Skript rot
        fehler.append("das echte Skript ist am Lexer rot (Regel zu weit)")
    return fehler


SABOTAGEN_LEXER = {
    "anfuehrung-in-erweiterung-wieder-uebersprungen":
        ('raise Unlesbar("Anführung ' + 'in ${…}")', "pass"),
    "regel-nur-fuer-runde-klammern":
        ('if auf == "{" and c ' + 'in "\'\\"":', 'if auf == "(" and c ' + 'in "\'\\"":'),
    "regel-nur-fuer-einfache-anfuehrung":
        ('if auf == "{" and c ' + 'in "\'\\"":', 'if auf == "{" and c ' + '== "\'":'),
    # A1241 (Satz 5): die exec-Regel entfernt, und je eine ihrer drei Teilregeln entfernt
    "exec-regel-entfernt": ("ort = _exec_ort_" + "befund(lesung, kopf)", 'ort = ""'),
    "exec-regel-ohne-einrueckungstiefe": ("if tiefe < " + "1:", "if False:"),
    "exec-regel-ohne-vorgaenger": ("if not (vor is None or " + "_ist_zeilenumbruch(vor)):", "if False:"),
    # A1241 R2 (Mangel 2): die Ausnahme für case-Muster nur in case; «wieder überall» und «gar nicht» sind je rot
    "exec-regel-ausnahme-wieder-ueberall": (
        'elif t.roh == "fi":\n' + '                tiefe -= 1',
        'elif t.roh == "fi" and not (k + 1 < len(toks) and isinstance(toks[k + 1], Op) and toks[k + 1].op in (")", "|")):\n'
        '                tiefe -= 1'),
    "exec-regel-ausnahme-entfernt": ('case_stapel.append("muster")\n' + '                k += 3', "k += 3"),
    "exec-regel-ohne-nachfolger": ("if not (nach is None or " + "_ist_zeilenumbruch(nach)):", "if False:"),
}


def test_die_lexer_selbstprobe_ist_an_der_echten_datei_gesund():
    quelle = LEXER_DATEI.read_text(encoding="utf-8")
    assert _lexer_selbstprobe(_lade(quelle, LEXER_DATEI)) == []


@pytest.mark.parametrize("name", sorted(SABOTAGEN_LEXER))
def test_sabotage_an_der_fail_closed_regel_ist_rot(name):
    """«' in ${ wieder übersprungen» (und zwei engere Fassungen der Regel): je einzeln rot."""
    alt, neu = SABOTAGEN_LEXER[name]
    quelle = LEXER_DATEI.read_text(encoding="utf-8")
    kaputt = _sabotiere(quelle, alt, neu)
    befunde = _lexer_selbstprobe(_lade(kaputt, LEXER_DATEI))
    assert befunde, f"Sabotage «{name}» bleibt unbemerkt"


# --------------------------------------------------------------------------- A1241 · Dateiart, Modus, Zeilenenden

def _skript_im_git(t: Path, *, modus: str = "100755", eigene_bytes: bytes | None = None) -> Path:
    """Ein kleines Git-Verzeichnis mit dem echten Skript (oder anderen Bytes) im Index unter dem Modus ``modus``."""
    import subprocess
    ziel = t / "packaging" / "linux" / "install-linux.sh"
    ziel.parent.mkdir(parents=True)
    ziel.write_bytes(_echt_bytes() if eigene_bytes is None else eigene_bytes)
    ziel.chmod(0o755)
    git = ["git", "-c", "core.fileMode=true"]
    subprocess.run(git + ["init", "-q"], cwd=t, check=True)
    subprocess.run(git + ["add", "packaging/linux/install-linux.sh"], cwd=t, check=True)
    if modus == "100644":
        subprocess.run(git + ["update-index", "--chmod=-x", "packaging/linux/install-linux.sh"], cwd=t, check=True)
    return ziel


def _git(t: Path, *args: str, eingabe: str | None = None) -> str:
    import subprocess
    return subprocess.run(["git", *args], cwd=t, check=True, capture_output=True, text=True, input=eingabe).stdout


def _index_nur_unterpfad(t: Path) -> Path:
    """A1241 R2, F9 aus G-A1241: im Index steht nur ``<skript>/boese`` mit 100755, das Skript selbst nicht."""
    datei = _skript_im_git(t)
    rel = "packaging/linux/install-linux.sh"
    import subprocess
    blob = subprocess.run(["git", "hash-object", "-w", "--stdin"], cwd=t, input=b"x\n", capture_output=True,
                          check=True).stdout.decode().strip()
    _git(t, "rm", "-q", "--cached", rel)
    _git(t, "update-index", "--add", "--cacheinfo", f"100755,{blob},{rel}/boese")
    return datei


def _index_konflikt(t: Path) -> Path:
    """A1241 R2, F13 aus G-A1241: unaufgelöster Konflikt, Stufe 1 = 100755, Stufen 2 und 3 = 100644."""
    datei = _skript_im_git(t)
    rel = "packaging/linux/install-linux.sh"
    blob = _git(t, "ls-files", "-s").split()[1]
    _git(t, "rm", "-q", "--cached", rel)
    _git(t, "update-index", "--index-info",
         eingabe=f"100755 {blob} 1\t{rel}\n100644 {blob} 2\t{rel}\n100644 {blob} 3\t{rel}\n")
    return datei


def test_ein_symlink_mit_gleichen_bytes_ist_rot_und_nennt_symlink():
    """Satz 1 (Angriff 9 aus G-A1236): an Stelle des Skripts liegt eine Verknüpfung auf eine Datei mit gleichen
    Bytes. Die Bytes sind die geprüften, die Dateiart ist es nicht."""
    with tempfile.TemporaryDirectory() as t:
        kopie = Path(t) / "kopie.sh"
        kopie.write_bytes(_echt_bytes())
        link = Path(t) / "install-linux.sh"
        link.symlink_to(kopie)
        assert link.read_bytes() == _echt_bytes()
        befunde = pruefe_datei(link)
        assert befunde and any("Symlink" in b for b in befunde), befunde


def test_eine_gewoehnliche_datei_ist_kein_symlink_befund():
    with tempfile.TemporaryDirectory() as t:
        datei = Path(t) / "install-linux.sh"
        datei.write_bytes(_echt_bytes())
        assert pruefe_datei(datei) == []


def test_eine_fehlende_datei_ist_rot_und_wirft_nicht():
    with tempfile.TemporaryDirectory() as t:
        befunde = pruefe_datei(Path(t) / "install-linux.sh")
        assert befunde and any("keine gewöhnliche Datei" in b for b in befunde), befunde


def test_ein_verzeichnis_an_stelle_des_skripts_ist_rot():
    with tempfile.TemporaryDirectory() as t:
        befunde = pruefe_datei(Path(t))
        assert befunde and any("keine gewöhnliche Datei" in b for b in befunde), befunde


def test_der_modus_im_index_muss_100755_sein():
    assert modus_befunde("100755") == []
    for falsch in ("100644", "120000", "100664", "160000", "", None):
        assert modus_befunde(falsch), falsch
        assert any("100755" in b for b in modus_befunde(falsch)), falsch


def test_index_modus_liest_den_eintrag_des_git_index():
    with tempfile.TemporaryDirectory() as t:
        datei = _skript_im_git(Path(t), modus="100755")
        assert index_modus(datei, Path(t)) == "100755"
    with tempfile.TemporaryDirectory() as t:
        datei = _skript_im_git(Path(t), modus="100644")
        assert index_modus(datei, Path(t)) == "100644"


def test_ein_skript_mit_modus_100644_im_index_ist_rot():
    """Satz 2: gleiche Bytes, aber nicht ausführbar eingetragen: die Probe ist rot und nennt den Modus."""
    with tempfile.TemporaryDirectory() as t:
        datei = _skript_im_git(Path(t), modus="100644")
        befunde = urteil(datei, Path(t))
        assert befunde and any("100755" in b and "100644" in b for b in befunde), befunde
    with tempfile.TemporaryDirectory() as t:
        datei = _skript_im_git(Path(t), modus="100755")
        assert urteil(datei, Path(t)) == []


def test_ein_skript_das_nicht_im_index_steht_ist_rot():
    import subprocess
    with tempfile.TemporaryDirectory() as t:
        datei = _skript_im_git(Path(t))
        subprocess.run(["git", "rm", "-q", "--cached", "packaging/linux/install-linux.sh"], cwd=t, check=True)
        befunde = urteil(datei, Path(t))
        assert befunde and any("nicht im Git-Index" in b for b in befunde), befunde


def test_ein_eintrag_unter_dem_pfad_ist_nicht_das_skript_im_index():
    """A1241 R2, Mangel 1 (F9): ein Eintrag *unter* dem Pfad trifft das Pfadspec, ist aber nicht das Skript."""
    with tempfile.TemporaryDirectory() as t:
        datei = _index_nur_unterpfad(Path(t))
        assert index_modus(datei, Path(t)) == ""
        befunde = urteil(datei, Path(t))
        assert befunde and any("nicht im Git-Index" in b for b in befunde), befunde


def test_ein_unaufgeloester_konflikt_ist_nicht_das_skript_im_index():
    """A1241 R2, Mangel 1 (F13): nur Stufe 0 ist ein Eintrag; Stufen 1 bis 3 sind ein Konflikt, also rot."""
    with tempfile.TemporaryDirectory() as t:
        datei = _index_konflikt(Path(t))
        assert index_modus(datei, Path(t)) == ""
        befunde = urteil(datei, Path(t))
        assert befunde and any("nicht im Git-Index" in b for b in befunde), befunde


def test_ein_geschwisterpfad_mit_gleichem_praefix_zaehlt_nicht():
    """Der Pfad wird ganz verglichen: ``install-linux.sh2`` neben dem Skript ist ein anderer Pfad."""
    import subprocess
    with tempfile.TemporaryDirectory() as t:
        datei = _skript_im_git(Path(t))
        rel = "packaging/linux/install-linux.sh"
        blob = _git(Path(t), "ls-files", "-s").split()[1]
        _git(Path(t), "rm", "-q", "--cached", rel)
        _git(Path(t), "update-index", "--add", "--cacheinfo", f"100755,{blob},{rel}2")
        assert index_modus(datei, Path(t)) == ""


def test_ohne_git_verzeichnis_gibt_es_keinen_modus_befund():
    """Ein Quellbaum ohne ``.git`` (entpacktes Archiv) kennt keinen Index; dort prüft nur die Fassung."""
    with tempfile.TemporaryDirectory() as t:
        datei = Path(t) / "packaging" / "linux" / "install-linux.sh"
        datei.parent.mkdir(parents=True)
        datei.write_bytes(_echt_bytes())
        assert index_modus(datei, Path(t)) is None
        assert urteil(datei, Path(t)) == []


def test_das_echte_skript_hat_im_index_modus_100755_und_ist_gruen():
    """Der unveränderte Stand: gewöhnliche Datei, Modus 100755, geprüfte Bytes."""
    assert urteil(SKRIPT, WURZEL) == []
    assert pruefsumme(SKRIPT.read_bytes()) == GEPRUEFTE_FASSUNG == "5756f52b3ba1a9e133892a2a9c8dc65df6eab1e28d41a28af1e9af2a6f948d70"


def test_crlf_ist_rot_und_der_satz_nennt_zeilenenden_crlf():
    """Satz 3, zweiter Teil: von Hand auf CRLF umgestellt bleibt rot; der Satz sagt die Ursache."""
    with tempfile.TemporaryDirectory() as t:
        datei = Path(t) / "install-linux.sh"
        datei.write_bytes(_echt_bytes().replace(b"\n", b"\r\n"))
        befunde = pruefe_datei(datei)
        assert befunde == [SATZ]   # die alte Probe urteilt unverändert
        voll = urteil(datei, Path(t))
        assert voll and all(SATZ in b for b in voll) and any("Zeilenenden CRLF" in b for b in voll), voll


def test_crlf_ist_nur_die_ursache_wenn_lf_die_geprueften_bytes_ergibt():
    """Ist ausser den Zeilenenden noch etwas anderes verändert, nennt der Satz CRLF nicht als Ursache."""
    with tempfile.TemporaryDirectory() as t:
        datei = Path(t) / "install-linux.sh"
        datei.write_bytes(_echt_bytes().replace(b"\n", b"\r\n") + b"# fremd\r\n")
        voll = urteil(datei, Path(t))
        assert voll and not any("Zeilenenden CRLF" in b for b in voll), voll
    with tempfile.TemporaryDirectory() as t:
        datei = Path(t) / "install-linux.sh"
        datei.write_bytes(_echt_bytes() + b" ")
        voll = urteil(datei, Path(t))
        assert voll and not any("Zeilenenden CRLF" in b for b in voll), voll


def test_gitattributes_legt_lf_fuer_das_skript_fest():
    """Satz 3, erster Teil, Vertrag: ``text eol=lf`` für genau diese Datei, gelesen von git selbst."""
    import subprocess
    r = subprocess.run(["git", "check-attr", "text", "eol", "--", "packaging/linux/install-linux.sh"],
                       cwd=WURZEL, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    zeilen = {z.split(":")[1].strip(): z.split(":")[2].strip() for z in r.stdout.splitlines()}
    assert zeilen == {"text": "set", "eol": "lf"}, r.stdout


def _klon_mit_autocrlf(t: Path, *, mit_attributen: bool) -> bytes:
    """Das Skript in einem kleinen Git-Verzeichnis einchecken und mit ``core.autocrlf=true`` frisch klonen
    (so checkt ein Windows-Git aus); gibt die ausgecheckten Bytes zurück."""
    import subprocess
    quelle = t / "quelle"
    ziel = quelle / "packaging" / "linux" / "install-linux.sh"
    ziel.parent.mkdir(parents=True)
    ziel.write_bytes(_echt_bytes())
    if mit_attributen:
        (quelle / ".gitattributes").write_bytes((WURZEL / ".gitattributes").read_bytes())
    env = {"GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1",
           "PATH": __import__("os").environ["PATH"], "HOME": str(t)}
    kennung = ["-c", "user.name=probe", "-c", "user.email=probe@example.invalid"]
    for befehl in (["init", "-q", "-b", "main"], ["add", "-A"], kennung + ["commit", "-q", "-m", "x"]):
        subprocess.run(["git", *befehl], cwd=quelle, check=True, env=env)
    klon = t / "klon"
    subprocess.run(["git", "-c", "core.autocrlf=true", "clone", "-q", str(quelle), str(klon)], check=True, env=env)
    return (klon / "packaging" / "linux" / "install-linux.sh").read_bytes()


def test_ein_klon_mit_autocrlf_true_liefert_das_skript_mit_lf():
    """Satz 3: mit der ``.gitattributes`` kommen die geprüften Bytes an; die Fassungsprobe ist grün."""
    with tempfile.TemporaryDirectory() as t:
        daten = _klon_mit_autocrlf(Path(t), mit_attributen=True)
        assert b"\r" not in daten
        assert fassung_befunde(daten) == []


def test_ohne_gitattributes_waere_derselbe_klon_rot_mit_crlf():
    """Die Gegenprobe zur vorigen: ohne die Regel kommt unter ``core.autocrlf=true`` CRLF an, die Probe wäre rot."""
    with tempfile.TemporaryDirectory() as t:
        daten = _klon_mit_autocrlf(Path(t), mit_attributen=False)
        assert b"\r\n" in daten
        assert fassung_befunde(daten) == [SATZ]


def test_das_readme_nennt_windows_klone_und_die_gitattributes():
    text = README.read_text(encoding="utf-8")
    assert ".gitattributes" in text and "Zeilenenden CRLF" in text and "Windows" in text


def test_ein_unlesbarer_git_index_ist_ein_klarer_fehler_und_nie_still_gruen():
    """Gegenprobe A1241 (Rechte): scheitert git (zum Beispiel «dubious ownership» als anderer Benutzer, ein
    beschädigter Index), ist die Probe rot mit einem Satz, der git nennt; sie fällt nie auf «grün» zurück."""
    with tempfile.TemporaryDirectory() as t:
        wurzel = Path(t)
        (wurzel / ".git").mkdir()          # sieht wie ein Git-Verzeichnis aus, ist aber keines
        datei = wurzel / "packaging" / "linux" / "install-linux.sh"
        datei.parent.mkdir(parents=True)
        datei.write_bytes(_echt_bytes())
        with pytest.raises(RuntimeError, match="git ls-files"):
            index_modus(datei, wurzel)
        with pytest.raises(RuntimeError, match="git ls-files"):
            urteil(datei, wurzel)


# --------------------------------------------------------------------------- A1248 · Index-Pfad mit Schrägstrich

def test_der_index_pfad_ist_unter_windows_derselbe_wie_unter_linux():
    """Satz 1 (A1248): Windows schreibt ``packaging\\linux\\install-linux.sh``, der Git-Index kennt nur den Schrägstrich.
    Der simulierte Windows-Pfad (``PureWindowsPath``) muss denselben Index-Pfad ergeben wie der Linux-Pfad."""
    from pathlib import PurePosixPath, PureWindowsPath
    linux = index_pfad("/w/packaging/linux/install-linux.sh", "/w", PurePosixPath)
    windows = index_pfad("C:\\w\\packaging\\linux\\install-linux.sh", "C:\\w", PureWindowsPath)
    assert linux == "packaging/linux/install-linux.sh"
    assert windows == linux
    assert "\\" not in windows


def test_unter_windows_gerechneter_relpfad_macht_den_index_modus_nicht_falsch_rot(monkeypatch):
    """Satz 1 (A1248), am Verhalten: liefert ``os.path.relpath`` wie unter Windows Backslashes, findet ``index_modus``
    das Skript im Index trotzdem (Hauptprobe nicht «nicht im Git-Index»)."""
    import os
    echt = os.path.relpath
    monkeypatch.setattr(os.path, "relpath", lambda p, s=None: echt(p, s).replace("/", "\\"))
    with tempfile.TemporaryDirectory() as t:
        datei = _skript_im_git(Path(t))
        assert index_modus(datei, Path(t)) == "100755"
        assert urteil(datei, Path(t)) == []


def test_der_index_pfad_unter_linux_bleibt_wie_vorher():
    """Satz 1 (A1248): unter Linux ändert sich das Urteil nicht; der Pfad ist wie ``os.path.relpath`` gerechnet."""
    import os
    assert index_pfad(SKRIPT, WURZEL) == os.path.relpath(os.path.abspath(SKRIPT), os.path.abspath(WURZEL)).replace(os.sep, "/")
    assert index_pfad(SKRIPT, WURZEL) == "packaging/linux/install-linux.sh"
    assert index_modus(SKRIPT, WURZEL) in ("100755", None)
