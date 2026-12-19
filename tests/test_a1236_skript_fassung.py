"""A1236 «Skript nur in geprüfter Fassung»: das Linux-Installationsskript ist mit seiner Prüfsumme festgeschrieben.

**Warum.** Drei Runden lang (A1206, A1229, A1233) hat diese Sammlung bash in Python nachgebaut, um zu erkennen,
was ``packaging/linux/install-linux.sh`` tut. Jede Runde fand die Gegenlesung ein neues Versteck, das bash anders
liest als der Nachbau (zuletzt ``'}'`` in ``${v:-'}'}``: 17 von 19 Angriffen und zwei TCP-Ketten kamen bei grüner
Probe durch, G-A1233 R2). Ein Nachbau ist als letzter Schutz nicht zu halten. Er bleibt als Frühwarnung
(``tests/test_a1229_shell_adresse.py``, Ebene 3). Tragend ist diese Datei.

**Ebene 1 (tragend).** Die Probe berechnet SHA-256 über die rohen Bytes des Skripts und vergleicht sie mit
``GEPRUEFTE_FASSUNG``. Jede Abweichung ist rot, gleich wie klein (ein Leerzeichen am Zeilenende) und gleich wie
geschickt versteckt. Kein Parser ist beteiligt: die Bytes werden nicht gelesen, nur gezählt.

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
GEPRUEFTE_FASSUNG = "01ec51f2fdb57ce62e0526cb960c86e50fc2cb296da0840cd01bea65e9df3303"

SATZ = ("install-linux.sh ist nicht die geprüfte Fassung; "
        "Änderung braucht Sicherheits-Gegenlesung und neuen Eintrag")


def pruefsumme(daten: bytes) -> str:
    return hashlib.sha256(daten).hexdigest()


def fassung_befunde(daten: bytes) -> list[str]:
    """Rot (nicht leer), sobald die Bytes nicht genau die geprüfte Fassung sind."""
    if pruefsumme(daten) != GEPRUEFTE_FASSUNG:
        return [SATZ]
    return []


def pruefe_datei(pfad: Path) -> list[str]:
    """Die Datei als rohe Bytes lesen (kein Text, keine Zeilenenden-Umformung, kein Dekodieren)."""
    return fassung_befunde(Path(pfad).read_bytes())


# --------------------------------------------------------------------------- Ebene 1

def test_das_skript_ist_die_gepruefte_fassung():
    befunde = pruefe_datei(SKRIPT)
    assert befunde == [], f"{SATZ} (SHA-256 jetzt {pruefsumme(SKRIPT.read_bytes())})"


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
