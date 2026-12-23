"""Gemeinsame Testvoraussetzung: das Paket liegt unter ``src/``, nicht im Wurzelverzeichnis.

Es gibt (noch) keine Installation des Pakets, darum legt diese Datei ``src/`` an den
Anfang von ``sys.path``. Damit laufen die Tests ohne ``pip install -e .``, ohne Netz,
ohne GPU und ohne Blender — genau das verlangt Regel 4: Der Kern ist eine Bibliothek,
die aus reinem Python heraus prüfbar ist.

Zweitens steht hier die **Sonde** :func:`nachgeladene_module`, mit der mehrere Testdateien
prüfen, dass ein Import keinen schweren Stack nachzieht. Warum sie einen eigenen Prozess
startet, steht in ihrem Docstring.
"""
from __future__ import annotations

import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

import pytest

#: Wurzelverzeichnis des Repos (eine Ebene über ``tests/``).
REPO = Path(__file__).resolve().parents[1]

#: Der Produktcode. Alles darunter ausser ``runners/`` läuft im Produkt-Environment.
SRC = REPO / "src"

#: Der Kern selbst — Ziel des Quelltext-Scans in ``test_prozessgrenze.py``.
PAKET = SRC / "aiimaging"

#: Die Skripte jenseits der Prozessgrenze. Sie werden von FREMDEN Interpretern
#: ausgeführt (eigenes venv bzw. Blender) und im Test nie importiert.
RUNNER_DIR = PAKET / "runners"

if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))


# --------------------------------------------------------------------------------------
# Was dieser Rechner hat, und was ausgelassen wurde (A1607)
# --------------------------------------------------------------------------------------

def blender_fehlt() -> bool:
    """Gefragt wird das Produkt, samt seinen Einstellungen. Wer selbst sucht, lässt still aus."""
    from aiimaging import seams
    try:
        return not Path(seams.finde_blender()).exists()
    except seams.SeamError:
        return True


def ifc_fehlt() -> bool:
    """Wie :func:`blender_fehlt`, für das Python mit IfcOpenShell."""
    from aiimaging import seams
    try:
        return not Path(seams.finde_ifc_python()).exists()
    except seams.SeamError:
        return True


def gleiche_kamera(ohne: dict, mit: dict) -> None:
    """Die Umgebung verschiebt die Kamera nicht (A1607).

    Nur drei Angaben zur Sichtweite dürfen sich ändern. Sie werden mit der Umgebung gemessen, damit
    nichts Fernes abgeschnitten wird (Ergebnis auf-20261024-354).
    """
    def rest(kamera):
        return {**kamera, "sichtweite": {k: w for k, w in kamera["sichtweite"].items()
                                         if k not in ("weiteste_m", "naechste_m", "grund")}}

    assert rest(mit) == rest(ohne)
    a, b = ohne["sichtweite"], mit["sichtweite"]
    assert a["weiteste_m"] <= b["weiteste_m"] <= b["clip_end_m"]
    assert 0 <= b["naechste_m"] <= a["naechste_m"]
    for weite in (a, b):
        assert f"liegt {weite['weiteste_m']:.0f} m vom Standpunkt" in weite["grund"], weite


#: ``(Probe, Datei der Auslassung, Grund)`` je ausgelassener Probe dieses Laufs.
_AUSGELASSEN: list[tuple[str, str, str]] = []
_NICHT_ERLAUBT: list[tuple[str, str, str]] = []


def _merke_auslassung(bericht) -> None:
    if bericht.skipped and not hasattr(bericht, "wasxfail"):
        ort, _, grund = bericht.longrepr
        _AUSGELASSEN.append((bericht.nodeid, Path(ort).name, grund.removeprefix("Skipped: ")))


def pytest_runtest_logreport(report):
    _merke_auslassung(report)


def pytest_collectreport(report):
    _merke_auslassung(report)


def pytest_sessionfinish(session):
    """Eine Auslassung, die nicht in ``auslassungen.py`` steht, macht den Lauf rot."""
    import auslassungen
    da = {"blender_fehlt": blender_fehlt(), "ifc_fehlt": ifc_fehlt()}
    for probe, datei, grund in _AUSGELASSEN:
        if (warum := auslassungen.mangel(datei, grund, **da)) is not None:
            _NICHT_ERLAUBT.append((probe, grund, warum))
    if _NICHT_ERLAUBT and session.exitstatus in (pytest.ExitCode.OK, pytest.ExitCode.NO_TESTS_COLLECTED):
        session.exitstatus = pytest.ExitCode.TESTS_FAILED


def pytest_terminal_summary(terminalreporter):
    """Jede ausgelassene Probe mit ihrem Grund, die unerlaubten zuletzt."""
    if not _AUSGELASSEN:
        return
    terminalreporter.section(f"{len(_AUSGELASSEN)} Proben ausgelassen")
    je_grund: dict[str, list[str]] = {}
    for probe, _, grund in _AUSGELASSEN:
        je_grund.setdefault(grund, []).append(probe)
    for grund, proben in sorted(je_grund.items()):
        terminalreporter.line(f"{len(proben)} x {grund}")
        for probe in proben:
            terminalreporter.line(f"    {probe}")
    for probe, grund, warum in _NICHT_ERLAUBT:
        # «ERROR» am Anfang: An diesem Wort findet der Prüflauf auf GitHub, was er anzeigt.
        terminalreporter.line(f"ERROR {probe} - ausgelassen, {warum}: {grund}", red=True)


# --------------------------------------------------------------------------------------
# Die Sonde: Was zieht ein Import nach?
# --------------------------------------------------------------------------------------

#: Kennzeichnung der Antwortzeile des Sondenprogramms. Ohne sie liesse sich „nichts
#: nachgeladen" (leere Zeile) nicht von „Ausgabe verloren gegangen" unterscheiden — und
#: eine Sonde, die im Zweifel schweigt, meldet fälschlich Erfolg.
_MARKE = "NACHGELADEN:"


def nachgeladene_module(modul: str, kandidaten: Sequence[str]) -> list[str]:
    """Welche aus ``kandidaten`` nach ``import <modul>`` in einem FRISCHEN Interpreter liegen.

    Args:
        modul: Vollständiger Modulname, etwa ``"aiimaging.render"``.
        kandidaten: Top-level-Modulnamen, deren Anwesenheit interessiert.

    Returns:
        Die Treffer in der Reihenfolge von ``kandidaten``; leere Liste heisst: keiner davon
        wurde geladen.

    Raises:
        AssertionError: Der Import scheiterte im frischen Prozess, oder die Sonde lieferte
            keine deutbare Antwort.

    Warum ein eigener Prozess und nicht ``sys.modules`` im laufenden Test
    ---------------------------------------------------------------------
    Die Zusicherung lautet: *Dieser Import zieht den GPU-Stack nicht nach.* Gegen
    ``sys.modules`` des Testprozesses geprüft, misst man aber nicht den Import, sondern
    den bisherigen Verlauf des Testlaufs — in einem Environment, in dem ``torch``
    installiert ist und irgendein früherer Test es geladen hat, ist die Prüfung rot,
    ohne dass am geprüften Modul etwas falsch wäre. Umgekehrt ist sie dort, wo der Stack
    gar nicht installiert ist, aus demselben Grund immer grün.

    Beides ist dieselbe Krankheit: **Ein Test, der nur in einer Umgebung gilt, misst die
    Umgebung und nicht den Code.** Und er ist genau dort blind, wo die Zusicherung etwas
    kostet — auf der HomeStation, wo der Stack liegt.

    Der frische Interpreter macht die Vorgeschichte gegenstandslos: Was danach in seinem
    ``sys.modules`` steht, hat dieser eine Import hineingebracht. Damit gilt dasselbe
    Testergebnis im Entwicklungscontainer wie auf der Maschine mit GPU-Stack.

    Die Umgebung des Kindprozesses ist bewusst kahl: ``sys.executable`` ist derselbe
    Interpreter (und damit dasselbe venv wie im Test), ``PYTHONPATH`` zeigt auf ``src/``,
    damit ``aiimaging`` auch ohne Installation gefunden wird, und sonst wird nichts
    durchgereicht.
    """
    kandidaten = tuple(kandidaten)
    programm = (
        "import sys\n"
        f"import {modul}\n"
        f"treffer = [m for m in {kandidaten!r} if m in sys.modules]\n"
        f"print({_MARKE!r} + ','.join(treffer))\n"
    )
    ergebnis = subprocess.run(
        [sys.executable, "-c", programm],
        capture_output=True, text=True, timeout=120,
        env={"PATH": "/usr/bin:/bin", "PYTHONPATH": str(SRC), "PYTHONDONTWRITEBYTECODE": "1"},
    )
    assert ergebnis.returncode == 0, (
        f"'import {modul}' scheiterte im frischen Interpreter:\n{ergebnis.stderr}"
    )
    zeilen = [z for z in ergebnis.stdout.splitlines() if z.startswith(_MARKE)]
    assert len(zeilen) == 1, (
        f"Die Sonde lieferte keine deutbare Antwort für {modul!r}.\n"
        f"stdout: {ergebnis.stdout!r}\nstderr: {ergebnis.stderr!r}"
    )
    return [m for m in zeilen[0][len(_MARKE):].split(",") if m]


# --------------------------------------------------------------------------------------
# Der Fall „kein GPU-Stack" — herstellbar, statt vorgefunden
# --------------------------------------------------------------------------------------

#: Was ``lade_modell`` in ``render.py`` und ``tiefenschaetzer.py`` verzögert importiert.
GPU_STACK = ("torch", "diffusers", "transformers")


@pytest.fixture
def ohne_gpu_stack(monkeypatch):
    """Lässt ``import torch``/``diffusers``/``transformers`` scheitern — auch wo sie liegen.

    Geprüft werden soll: Ist alles andere in Ordnung (Lizenz, Naht, Gewichte), bricht
    ``lade_modell`` am fehlenden GPU-Stack **erklärend** ab und nicht mit einem
    ``ImportError`` aus der Tiefe. Das ist eine Aussage über den Code, nicht über den
    Rechner — sie muss also auch dort prüfbar sein, wo der Stack installiert ist.

    Vorher hing derselbe Test daran, dass ``torch`` zufällig nicht in ``sys.modules``
    stand: Im Container war er immer wahr, auf der HomeStation übersprang er sich selbst
    oder lief in die echte ``diffusers``-Ladeprozedur. Beides ist keine Prüfung.

    ``sys.modules[name] = None`` ist der von CPython vorgesehene Riegel: Die
    Importmaschinerie wirft dann ``ModuleNotFoundError`` (eine ``ImportError``-Unterart),
    ohne die Platte anzufassen. ``monkeypatch`` stellt den Zustand nach dem Test wieder
    her — auch das ist wichtig, denn spätere Tests im selben Prozess dürfen davon nichts
    merken.
    """
    for name in GPU_STACK:
        monkeypatch.setitem(sys.modules, name, None)


# ======================================================================================
# Ein PNG, das die Pruefung besteht
# ======================================================================================
#
# Seit dem 26.08.2026 prueft `abholer._bilder_vollstaendig` die Zwischenbilder des
# Multipass VOR dem Renderlauf — Blockgrenzen und Pruefsummen (auf-vis-20260826-16:
# «OSError: image file is truncated», und die erste Kamera war durchgelaufen).
#
# Attrappen, die nur die acht Signaturbyte schreiben, fallen daran auf. Zu Recht: Eine
# Datei aus acht Byte ist genau das, was diese Pruefung fangen SOLL — der Test hat bis
# dahin ein Zwischenprodukt vorgetaeuscht, das es so nie gibt.

def _mini_png(breite: int = 1, hoehe: int = 1) -> bytes:
    """Ein gueltiges Graustufen-PNG mit korrekten CRCs. Reine Standardbibliothek."""
    import struct
    import zlib

    def block(typ: bytes, inhalt: bytes) -> bytes:
        return (struct.pack(">I", len(inhalt)) + typ + inhalt
                + struct.pack(">I", zlib.crc32(typ + inhalt) & 0xFFFFFFFF))

    ihdr = struct.pack(">IIBBBBB", breite, hoehe, 8, 0, 0, 0, 0)
    roh = b"".join(b"\x00" + b"\x00" * breite for _ in range(hoehe))
    return (b"\x89PNG\r\n\x1a\n" + block(b"IHDR", ihdr)
            + block(b"IDAT", zlib.compress(roh)) + block(b"IEND", b""))


#: Ein vollstaendiges 1x1-PNG. Ersetzt in Attrappen die blosse Signatur.
MINI_PNG = _mini_png()


@pytest.fixture
def mini_png() -> bytes:
    return MINI_PNG


# --------------------------------------------------------------------- Der Zeitfaktor
#
# BEFUND 18.09.2026, gegnerisch geprueft: Die Vorbereitung, die den Zeitfaktor aus der
# Umgebung nimmt, stand in `tests/test_seams.py` — also in genau der Datei, in der die
# Aenderung gebaut wurde. Ihre eigene Begruendung sagte, mit `AIIMAGING_ZEITFAKTOR=3`
# fielen DREI Proben der Gesamtsuite um, "zwei davon hier". Die dritte liegt in
# `tests/test_raeume.py` und hat nie eine bekommen:
#
#     AIIMAGING_ZEITFAKTOR=3 python3 -m pytest -q
#     FAILED tests/test_raeume.py::test_naht_reicht_die_frist_durch
#       assert [51.0] == [17]
#
# Damit trat genau der Schaden ein, gegen den die Variable gebaut ist: Die Studierende
# auf dem MacBook setzt die dokumentierte Angabe, faehrt die Suite und sieht eine rote
# Probe an einer Stelle, an der nichts kaputt ist.
#
# **Eine Schutzvorkehrung, die nur die Datei deckt, in der der Fehler gebaut wurde,
# schuetzt die Datei und nicht die Sache.** Sie steht darum hier, fuer die ganze
# Sammlung. Wer den Faktor pruefen WILL, setzt ihn in der Probe selbst mit
# `monkeypatch.setenv` — das wirkt nach dieser Vorbereitung.
@pytest.fixture(autouse=True)
def ohne_zeitfaktor_ueberall(monkeypatch):
    """Alle Proben messen den Code, nicht die Maschine, auf der sie laufen."""
    monkeypatch.delenv("AIIMAGING_ZEITFAKTOR", raising=False)


#: Die Variablen der RealityScan-Brücke (Entscheid 81, 13.10.2026). Am Heim-PC stehen sie in
#: der Umgebung des Dienstes — wer dort die Suite fährt, soll nicht stundenlang RealityScan
#: rechnen, und keine Probe soll je nach Rechner einen anderen Weg nehmen. Wer die Brücke
#: prüft, setzt sie in der Probe selbst.
REALITYSCAN_VARIABLEN = ("AIIMAGING_REALITYSCAN", "AIIMAGING_REALITYSCAN_EXE",
                         "AIIMAGING_REALITYSCAN_EXPORT_XML", "AIIMAGING_REALITYSCAN_SPEICHER")


@pytest.fixture(autouse=True)
def ohne_abholer_einheit_ueberall(monkeypatch, tmp_path_factory):
    """Keine Probe liest die installierte Einheit des Abholers (auf-20261021-301, A6).

    Am Heim-PC liegt sie unter ``~/.config/systemd/user`` und naennte dort eine andere
    Modellwurzel als im Container — dieselbe Probe naehme je nach Rechner einen anderen Weg.
    Wer die Stufe prueft, uebergibt ``einheit=`` oder setzt die Naht in der Probe selbst.
    """
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path_factory.getbasetemp() / "ohne-einheit"))


#: Die echte Freigabe der Grafikkarte (Entscheid 127) — gesichert, bevor die Vorkehrung unten
#: sie ersetzt. Proben, die sie pruefen, rufen sie hierueber, mit nachgestelltem Ollama.
from aiimaging import assistent as _assistent  # noqa: E402

GIB_KARTE_FREI_ECHT = _assistent.gib_karte_frei


@pytest.fixture(autouse=True)
def ohne_karte_freigeben_ueberall(monkeypatch):
    """Keine Probe gibt die Grafikkarte des Rechners frei, auf dem sie läuft (Entscheid 127).

    Am Heim-PC läuft Ollama; ein Lauf der Sammlung, der durch den Bildweg des Dienstes geht,
    nähme dort sonst jedem Programm sein Sprachmodell von der Karte. Ersetzt wird die eine
    Stelle, :func:`aiimaging.assistent.gib_karte_frei`; geprüft wird sie über
    :data:`GIB_KARTE_FREI_ECHT` mit nachgestelltem Ollama (``tests/test_karte_freigeben.py``).
    """
    monkeypatch.setattr(_assistent, "gib_karte_frei", lambda **_: None)


@pytest.fixture(autouse=True)
def ohne_realityscan_ueberall(monkeypatch):
    """Keine Probe benutzt ein installiertes RealityScan — nur die Attrappen der Proben."""
    for name in REALITYSCAN_VARIABLEN:
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def paarurteil_urteilt(monkeypatch):
    """Die alte Form des Paarurteils einschalten: ρ URTEILT (bis 30.09.2026 die Vorgabe).

    Seit dem Owner-Entscheid vom 30.09.2026 (``geometrie_qa.PAARURTEIL_URTEILT = False``)
    ist das Paarurteil nur noch Auskunft. Die Proben, die das Urteilen selbst prüfen,
    schalten es hiermit ausdrücklich ein — damit die Form prüfbar bleibt, bis ein Mass
    kommt, das trennt.
    """
    from aiimaging import geometrie_qa
    monkeypatch.setattr(geometrie_qa, "PAARURTEIL_URTEILT", True)
