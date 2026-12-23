"""A1386 «Früh beenden bleibt leise»: Strg+C, SIGTERM und SIGHUP während des Starts enden mit «Beendet.».

Vorher druckte die Fläche einen Traceback, wenn das Signal in ihre Importe fiel; ``test_a1177_ein_befehl`` war darum
zufällig rot. Wer Millisekunden abzählt, trifft die Stelle nur manchmal. Diese Proben halten den Start an **benannten
Stellen** an: Eine ``sitecustomize`` im ``PYTHONPATH`` legt beim Import eines Moduls eine Datei an und wartet; dann
schickt die Probe das Signal. Gefahren wird der echte Befehl mit der echten Fläche, nur auf 127.0.0.1.
"""
from __future__ import annotations

import importlib.util
import os
import signal
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="POSIX-Signale und Prozessgruppen gibt es dort so nicht")

WURZEL = Path(__file__).resolve().parents[1]
SERVER = WURZEL / "oberflaeche" / "server.py"
SIGNALE = [signal.SIGINT, signal.SIGTERM, signal.SIGHUP]
_NAME = {signal.SIGINT: "Strg+C", signal.SIGTERM: "TERM", signal.SIGHUP: "HUP"}

#: Hält den genannten Prozess beim ersten Import des genannten Moduls an, bis das Signal ihn trifft (höchstens 3 s).
_HALT = '''
import os, sys, time
wer, _, modul = os.environ.get("A1386_HALT", "").partition(":")
ich = "flaeche" if any(t.endswith("server.py") for t in sys.orig_argv) else "visbox"
def halt():
    global wer
    wer = ""
    open(os.environ["A1386_DA"], "w").close()
    ende = time.monotonic() + 3
    while time.monotonic() < ende and not os.path.exists(os.environ["A1386_DA"] + ".weiter"):
        time.sleep(0.01)
class Finder:
    @staticmethod
    def find_spec(name, path=None, target=None):
        if wer == ich and name == modul:
            halt()
        return None
sys.meta_path.insert(0, Finder)
if wer == ich and modul == "":
    halt()
if wer == ich and modul == "=lauschen":
    import socket
    echt = socket.socket.listen
    def listen(s, *a):
        if wer:
            halt()
        return echt(s, *a)
    socket.socket.listen = listen
'''

#: Die Stellen: (Prozess, Modul). Leeres Modul: der Interpreter startet erst, von der Datei ist keine Zeile gelaufen.
#: ``=lauschen``: Die Fläche öffnet gerade ihren Zuhörer; das Signal wird vermerkt und wirkt gleich danach.
STELLEN_VISBOX = [("visbox", "argparse"), ("visbox", "aiimaging.gewichte_abruf")]
STELLEN_FLAECHE = [("flaeche", "http.server"), ("flaeche", "aiimaging"), ("flaeche", "aiimaging.arbeitsgang"),
                   ("flaeche", "aiimaging.werkzeuge"), ("flaeche", "=lauschen")]


def _anschluss() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _antwortet(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=2) as a:
            return a.status == 200
    except OSError:
        return False


def _warte(bedingung, frist_s: float = 20) -> bool:
    ende = time.monotonic() + frist_s
    while time.monotonic() < ende:
        if bedingung():
            return True
        time.sleep(0.02)
    return bool(bedingung())


class _Start:
    """Ein Start in eigener Sitzung (wie ein Terminal). ``ignoriert``: geerbtes «ignorieren», wie von ``nohup``."""

    def __init__(self, ort: Path, *, direkt=False, halt=("", ""), ignoriert=(), befehl=None):
        self.port, self.da, self.log = _anschluss(), ort / "da", ort / "ausgabe.txt"
        haken = ort / "haken"
        haken.mkdir(parents=True)
        (haken / "sitecustomize.py").write_text(_HALT, encoding="utf-8")
        env = {k: v for k, v in os.environ.items()
               if not k.startswith(("AIIMAGING_", "VISBOX_", "PYTHON", "XDG_"))}
        env.update(XDG_DATA_HOME=str(ort / "daten"), HOME=str(ort), PYTHONPATH=f"{haken}{os.pathsep}{WURZEL / 'src'}",
                   A1386_HALT=":".join(halt) if halt[0] else "", A1386_DA=str(self.da), PYTHONDONTWRITEBYTECODE="1")
        if direkt:
            befehl = [str(SERVER), "--anschluss", str(self.port), "--auftragsablage", str(ort / "ablage")]
        befehl = befehl or ["-m", "aiimaging", "--anschluss", str(self.port), "--ohne-abholer"]

        def wie_am_terminal():          # die Sammlung selbst kann mit nohup oder im Hintergrund laufen
            for nr in SIGNALE:
                signal.signal(nr, signal.SIG_IGN if nr in ignoriert else signal.SIG_DFL)

        with open(self.log, "w", encoding="utf-8") as aus:
            self.p = subprocess.Popen([sys.executable, *befehl], env=env, cwd=ort, stdin=subprocess.DEVNULL,
                                      stdout=aus, stderr=subprocess.STDOUT, start_new_session=True,
                                      preexec_fn=wie_am_terminal)

    def ausgabe(self) -> str:
        return self.log.read_text(encoding="utf-8", errors="replace")

    def signal(self, nr) -> None:
        os.killpg(self.p.pid, nr)       # wie das Terminal: die Vordergrundgruppe

    def reste(self) -> list[str]:
        """Was von dieser Sitzung noch lebt, auch in eigenen Prozessgruppen."""
        zeilen = subprocess.run(["ps", "-A", "-ww", "-o", "pid=,sess=,stat=,args="], capture_output=True, text=True).stdout
        return [z for z in zeilen.splitlines()
                if len(t := z.split(None, 3)) > 2 and t[1] == str(self.p.pid) and not t[2].startswith("Z")]

    def pruefe_leises_ende(self) -> None:
        try:
            code = self.p.wait(timeout=20)
        except subprocess.TimeoutExpired:
            code = "läuft noch"
        aus = self.ausgabe()
        assert "Traceback" not in aus and "KeyboardInterrupt" not in aus, aus[-1500:]
        assert code == 0, (code, aus[-1500:])
        assert aus.count("Beendet.") == 1, aus[-1500:]
        assert _warte(lambda: not self.reste(), 3), self.reste()

    def raeume(self) -> None:
        for zeile in self.reste():
            try:
                os.kill(int(zeile.split()[0]), signal.SIGKILL)
            except OSError:
                pass
        self.p.wait(timeout=10)


@pytest.fixture
def starte(tmp_path):
    laeufe = []

    def neu(**kw) -> _Start:
        laeufe.append(_Start(tmp_path / str(len(laeufe)), **kw))
        return laeufe[-1]

    yield neu
    for lauf in laeufe:
        lauf.raeume()


def _server():
    spec = importlib.util.spec_from_file_location("a1386_server", SERVER)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


def _signal_an_der_stelle(lauf: _Start, nr) -> None:
    assert _warte(lauf.da.exists), "der Start kam nicht an die Stelle: " + lauf.ausgabe()[-1500:]
    lauf.signal(nr)
    # Der Start steht, bis das Signal gewirkt hat. ``visbox`` gibt es erst nach 0,25 s an die Fläche weiter: So lange
    # wartet ``Popen.wait`` nach einem KeyboardInterrupt.
    _warte(lambda: lauf.p.poll() is not None, 1.5)
    Path(str(lauf.da) + ".weiter").touch()


# ------------------------------------------------------------------ Satz 1

@pytest.mark.parametrize("nr", SIGNALE, ids=_NAME.get)
@pytest.mark.parametrize("stelle", [*STELLEN_VISBOX, ("flaeche", ""), *STELLEN_FLAECHE], ids=":".join)
def test_ein_signal_waehrend_des_starts_von_visbox_endet_leise(starte, stelle, nr):
    lauf = starte(halt=stelle)
    _signal_an_der_stelle(lauf, nr)
    lauf.pruefe_leises_ende()


@pytest.mark.parametrize("nr", SIGNALE, ids=_NAME.get)
@pytest.mark.parametrize("stelle", STELLEN_FLAECHE, ids=":".join)
def test_ein_signal_waehrend_des_starts_der_flaeche_allein_endet_leise(starte, stelle, nr):
    """``python3 oberflaeche/server.py``, wie es die Dienst-Einheit und LIESMICH rufen."""
    lauf = starte(direkt=True, halt=stelle)
    _signal_an_der_stelle(lauf, nr)
    lauf.pruefe_leises_ende()


@pytest.mark.parametrize("nr", SIGNALE, ids=_NAME.get)
@pytest.mark.parametrize("direkt", [False, True], ids=["visbox", "Fläche allein"])
def test_ein_signal_an_die_laufende_flaeche_endet_mit_demselben_satz(starte, direkt, nr):
    lauf = starte(direkt=direkt)
    assert _warte(lambda: _antwortet(lauf.port)), lauf.ausgabe()
    lauf.signal(nr)
    lauf.pruefe_leises_ende()


def test_mehrere_signale_kurz_nacheinander_waehrend_der_importe(starte):
    lauf = starte(halt=("flaeche", "aiimaging.arbeitsgang"))
    assert _warte(lauf.da.exists), lauf.ausgabe()
    for nr in (signal.SIGINT, signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        lauf.signal(nr)
    lauf.pruefe_leises_ende()


# ------------------------------------------------------------------ Satz 3

@pytest.mark.parametrize("direkt", [False, True], ids=["visbox", "Fläche allein"])
def test_mit_nohup_ueberlebt_visbox_das_schliessen_des_terminals(starte, direkt):
    lauf = starte(direkt=direkt, ignoriert=(signal.SIGHUP,))
    assert _warte(lambda: _antwortet(lauf.port)), lauf.ausgabe()
    lauf.signal(signal.SIGHUP)
    time.sleep(1)
    assert lauf.p.poll() is None and _antwortet(lauf.port), lauf.ausgabe()
    lauf.signal(signal.SIGTERM)
    lauf.pruefe_leises_ende()


# ------------------------------------------------------------------ was sich nicht ändern darf

def test_wer_start_nur_importiert_behaelt_seine_handler():
    code = ("import signal; v = [signal.getsignal(n) for n in (1, 2, 15)]; import aiimaging.start; "
            "assert v == [signal.getsignal(n) for n in (1, 2, 15)]")
    env = {**os.environ, "PYTHONPATH": str(WURZEL / "src")}
    r = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr


def test_der_selbsttest_behaelt_seinen_eigenen_satz_und_ausgang(starte):
    lauf = starte(halt=("visbox", "aiimaging.heimstand"), befehl=["-m", "aiimaging", "--selbsttest"])
    if not _warte(lauf.da.exists, 10):
        pytest.fail("der Selbsttest lädt sein Modul nicht mehr unter diesem Namen: " + lauf.ausgabe()[-500:])
    lauf.signal(signal.SIGINT)
    assert lauf.p.wait(timeout=20) == 130, lauf.ausgabe()
    assert "Selbsttest abgebrochen." in lauf.ausgabe() and "Beendet." not in lauf.ausgabe()


def test_ein_signal_zwischen_import_und_lauschen_wird_vermerkt_und_wirkt_erst_dann():
    """Ohne Prozess: Im Abschnitt «start» bricht nichts ab, was gerade geöffnet wird."""
    server = _server()
    ende = server._Ende()
    ende.stufe = "start"
    ende(signal.SIGTERM, None)
    with pytest.raises(KeyboardInterrupt):
        ende.bereit()
    ende(signal.SIGINT, None)           # das zweite stört das Aufräumen nicht
    ohne = server._Ende()
    ohne.bereit()
    with pytest.raises(KeyboardInterrupt):
        ohne(signal.SIGHUP, None)


def test_ein_zweites_signal_im_start_wartet_und_beendet_nur_einen_haengenden_start(monkeypatch):
    server = _server()
    gegangen, uhr = [], [100.0]
    monkeypatch.setattr(server.os, "_exit", gegangen.append)
    monkeypatch.setattr(server.time, "monotonic", lambda: uhr[0])
    ende = server._Ende()
    ende.stufe, ende.gesagt = "start", True
    ende(signal.SIGTERM, None)
    ende(signal.SIGTERM, None)
    assert gegangen == []               # sonst bliebe eine Ankündigung im Heimnetz zurück
    uhr[0] += 3.5
    ende(signal.SIGTERM, None)
    assert gegangen == [0]


def test_geht_das_terminal_beim_oeffnen_zu_wird_die_ankuendigung_beendet(monkeypatch, tmp_path):
    """``print`` wirft dann OSError; vorher lief ``avahi-publish-service`` ohne Fläche weiter."""
    server = _server()
    beendet = []

    class Teil:
        server_address = ("127.0.0.1", 1)

        def __init__(self, name):
            self.name = name

        def beende(self):
            beendet.append(self.name)

        server_close = beende

        def shutdown(self):
            raise AssertionError("wartete ewig: Dieser Zuhörer hat nie bedient")

    class ZuesTerminal:
        def write(self, _text):
            raise OSError(5, "Input/output error")

        def flush(self):
            pass

    monkeypatch.setattr(server, "baue_server", lambda **_k: Teil("Fläche"))
    monkeypatch.setattr(server, "starte_heimnetz", lambda *_a, **_k: (Teil("Zuhörer"), Teil("Ankündigung"), []))
    monkeypatch.setattr(sys, "stdout", ZuesTerminal())
    argv = ["--heimnetz", "--kennwort-datei", str(tmp_path / "kennwort")]
    ende = server._Ende()
    ende.stufe, ende.nr = "start", signal.SIGHUP
    assert server.main(argv, ende=ende) == 0
    assert {"Fläche", "Zuhörer", "Ankündigung"} <= set(beendet)
    monkeypatch.setattr(sys, "stdout", ZuesTerminal())
    with pytest.raises(OSError):        # ohne Signal bleibt ein Fehler ein Fehler
        server.main(argv, ende=server._Ende())


@pytest.mark.parametrize("schalter", [["--selbsttest"], ["--kette", "Mappe"], ["--gewichte"], ["--nur-bausteine"]],
                         ids=lambda s: s[0])
def test_eine_bestellte_aufgabe_endet_bei_fruehem_strg_c_nicht_mit_null(starte, schalter):
    lauf = starte(halt=("visbox", "argparse"), befehl=["-m", "aiimaging", *schalter])
    _signal_an_der_stelle(lauf, signal.SIGINT)
    assert lauf.p.wait(timeout=20) == 130 and "Traceback" not in lauf.ausgabe(), lauf.ausgabe()


@pytest.mark.parametrize("programm, ja", [
    ("/x/bin/visbox", True), ("C:\\x\\visbox.exe", True), ("/x/aiimaging/__main__.py", True),
    ("/x/bin/pytest", False), ("-c", False), ("", False), ("/x/oberflaeche/server.py", False)])
def test_nur_der_befehl_setzt_den_fruehen_handler(monkeypatch, programm, ja):
    from aiimaging import start
    monkeypatch.setattr(sys, "argv", [programm])
    assert start._ist_der_befehl() is ja
