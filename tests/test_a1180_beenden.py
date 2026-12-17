"""A1180 «Fenster zu räumt auf»: ``visbox`` beendet Fläche, Abholer und Enkel bei jedem Beenden.

**Der Anlass** (G-A1177 Runde 3, Mangel 1): Seit A1177 Runde 2 laufen Fläche und Abholer in je
einer eigenen Prozessgruppe. Schliesst der Mensch das Terminalfenster, schickt das System SIGHUP an
die Gruppe von ``visbox`` und damit nur an ``visbox``; ohne Handler starb es ohne Aufräumen, die
Fläche lauschte verwaist weiter, und ein neues ``visbox`` endete mit «nicht frei» (Ausgang 2).

**Die vier Fälle** (je eine Probe, alle gegen ein *installiertes* Paket in einer frischen venv):

1. SIGHUP an die Gruppe von ``visbox`` (Terminal schliessen, SSH bricht ab);
2. SIGTERM nur an ``visbox`` (``kill``, Dienst-Manager, Herunterfahren);
3. SIGINT an die Vordergrundgruppe (Strg+C);
4. ein zweites SIGINT, während das Aufräumen läuft (Strg+C zweimal), mit einer Stellvertreter-
   Fläche, die SIGINT erst nach 2 s beantwortet: das Aufräumen läuft trotzdem bis zum Ende.

**«Kein verwaister Prozess»** heisst hier: ``visbox`` ist beendet, und für die Gruppe der Fläche und
die Gruppe des Abholers (samt Enkel, der in derselben Gruppe lebt) wirft ``os.killpg(<gruppe>, 0)``
``ProcessLookupError``. Bewusst ohne ``ps``: Die Probe soll auch in schlanken Abbildern ohne procps
laufen. Die Gruppen nennen die Stellvertreter selbst (je eine Datei in der Auftragsablage); die
Stellvertreter-Fläche der Fälle 1 bis 3 schreibt ihre Gruppe und ersetzt sich dann mit ``exec``
durch die echte Fläche, damit Antwort und Beenden die der echten Fläche sind.

**Ausgang von ``visbox`` bei SIGTERM (Satz 2): 0.** Begründung: ``visbox`` fängt SIGTERM ab und
räumt geordnet auf, genau wie bei Strg+C (das schon in A1177 mit 0 endet). 143 hiesse «vom Signal
getötet, ohne Aufräumen»; das wäre gerade der Fehler, den diese Probe ausschliesst. Ein Dienst-
Manager, der 0 sieht, liest «sauber beendet», und das stimmt dann.

Kein Netzverkehr ausser 127.0.0.1.
"""
from __future__ import annotations

import os
import shutil
import signal
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(sys.platform == "win32",
                                reason="Prozessgruppen und POSIX-Signale gibt es dort so nicht")

WURZEL = Path(__file__).resolve().parents[1]


# ---------------------------------------------------------------------------- Handwerk

@pytest.fixture(scope="module", autouse=True)
def _sigint_wird_nicht_an_die_kinder_vererbt():
    """Läuft pytest im Hintergrund einer nicht interaktiven Shell, ist SIGINT auf «ignorieren»
    gestellt, und jedes Kind erbt das; Strg+C bliebe wirkungslos (wie in A1177)."""
    alt = signal.getsignal(signal.SIGINT)
    if alt == signal.SIG_IGN:
        signal.signal(signal.SIGINT, signal.default_int_handler)
    yield
    signal.signal(signal.SIGINT, alt)


def _saubere_umgebung(daten: Path) -> dict:
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("AIIMAGING_", "VISBOX_", "PYTHONPATH", "XDG_", "VIRTUAL_ENV"))}
    env["XDG_DATA_HOME"] = str(daten)
    env["HOME"] = str(daten / "heim")
    env["PYTHONUNBUFFERED"] = "1"
    return env


def _freier_anschluss() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def venv_a1180(tmp_path_factory) -> Path:
    """Frische venv mit Visbox (``pip install --no-deps``) und ``_beilage/`` wie im Wheel (A1178).

    Eine eigene venv dieser Datei: Die Proben ersetzen dort Fläche und Abholer durch
    Stellvertreter und stellen sie danach wieder her; die venv von A1177 bleibt unberührt.
    """
    basis = tmp_path_factory.mktemp("a1180")
    ziel = basis / "v"
    subprocess.run([sys.executable, "-m", "venv", str(ziel)], check=True)
    python = ziel / "bin" / "python"
    q = basis / "quelle"
    q.mkdir()
    shutil.copytree(WURZEL / "src", q / "src", ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    for datei in ("pyproject.toml", "README.md"):
        shutil.copy2(WURZEL / datei, q / datei)
    r = subprocess.run([str(python), "-m", "pip", "install", "--no-deps", "--quiet",
                        "--disable-pip-version-check", str(q)], capture_output=True, text=True)
    assert r.returncode == 0, "pip install --no-deps scheiterte:\n" + r.stderr[-1500:]
    paket = _paket(python)
    assert paket.is_relative_to(ziel), f"aiimaging kommt nicht aus der venv: {paket}"
    for name in ("oberflaeche", "tools"):
        shutil.copytree(WURZEL / name, paket / "_beilage" / name,
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    return python


def _paket(python: Path) -> Path:
    """Der Paketordner in der venv; ohne ``PYTHONPATH`` des Aufrufers, sonst wäre es der Checkout."""
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    return Path(subprocess.run([str(python), "-c", "import aiimaging;print(aiimaging.__file__)"],
                               capture_output=True, text=True, check=True, env=env).stdout.strip()).parent


def _beilage(python: Path) -> Path:
    return _paket(python) / "_beilage"


#: Stellvertreter-Abholer: startet selbst ein Kind (Blender-Ersatz), nennt seine Gruppe und rechnet.
_ABHOLER_MIT_ENKEL = (
    "import os, pathlib, subprocess, sys, time\n"
    "d = pathlib.Path(sys.argv[sys.argv.index('--store') + 1])\n"
    "enkel = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(300)'])\n"
    "(d / 'enkel.pid').write_text(str(enkel.pid))\n"
    "(d / 'abholer.pgid').write_text(str(os.getpgid(0)))\n"
    "time.sleep(300)\n")

#: Stellvertreter-Fläche der Fälle 1 bis 3: nennt ihre Gruppe, dann wird sie die echte Fläche.
_FLAECHE_DURCHREICHEN = (
    "import os, pathlib, sys\n"
    "d = pathlib.Path(sys.argv[sys.argv.index('--auftragsablage') + 1])\n"
    "d.mkdir(parents=True, exist_ok=True)\n"
    "echt = str(pathlib.Path(__file__).with_name('server_echt.py'))\n"
    "(d / 'flaeche.pgid').write_text(str(os.getpgid(0)))\n"
    "os.execv(sys.executable, [sys.executable, echt] + sys.argv[1:])\n")

#: Stellvertreter-Fläche für Fall 4: antwortet auf GET / mit 200 und beantwortet SIGINT erst nach
#: 2 s (ein zweites SIGINT verlängert nichts). So läuft das Aufräumen lange genug, dass das zweite
#: Strg+C mitten hinein fällt.
_FLAECHE_LANGSAM = (
    "import http.server, os, pathlib, signal, sys, threading, time\n"
    "a = sys.argv\n"
    "d = pathlib.Path(a[a.index('--auftragsablage') + 1])\n"
    "d.mkdir(parents=True, exist_ok=True)\n"
    "port = int(a[a.index('--anschluss') + 1])\n"
    "class H(http.server.BaseHTTPRequestHandler):\n"
    "    def do_GET(self):\n"
    "        self.send_response(200); self.end_headers(); self.wfile.write(b'ok')\n"
    "    def log_message(self, *x):\n"
    "        pass\n"
    "class S(http.server.ThreadingHTTPServer):\n"
    "    allow_reuse_address = True\n"
    "    daemon_threads = True\n"
    "srv = S(('127.0.0.1', port), H)\n"
    "erst = []\n"
    "def spaet(*_):\n"
    "    if erst:\n"
    "        return\n"
    "    erst.append(time.monotonic())\n"
    "    (d / 'flaeche.sigint').write_text('1')\n"
    "    threading.Timer(2.0, lambda: os._exit(0)).start()\n"
    "signal.signal(signal.SIGINT, spaet)\n"
    "(d / 'flaeche.pgid').write_text(str(os.getpgid(0)))\n"
    "srv.serve_forever()\n")


class _Stellvertreter:
    """Ersetzt in ``_beilage/`` der venv Fläche und Abholer und stellt sie danach wieder her."""

    def __init__(self, python: Path, flaeche: str):
        self.beilage = _beilage(python)
        self.server = self.beilage / "oberflaeche" / "server.py"
        self.echt = self.beilage / "oberflaeche" / "server_echt.py"
        self.abholen = self.beilage / "tools" / "abholen.py"
        self.flaeche = flaeche

    def __enter__(self):
        self._server_text = self.server.read_text(encoding="utf-8")
        self._abholen_text = self.abholen.read_text(encoding="utf-8")
        self.echt.write_text(self._server_text, encoding="utf-8")
        self.server.write_text(self.flaeche, encoding="utf-8")
        self.abholen.write_text(_ABHOLER_MIT_ENKEL, encoding="utf-8")
        return self

    def __exit__(self, *_):
        self.server.write_text(self._server_text, encoding="utf-8")
        self.abholen.write_text(self._abholen_text, encoding="utf-8")
        self.echt.unlink(missing_ok=True)   # nur die eigene Hilfskopie in der Wegwerf-venv


def _gruppe_lebt(gruppe: int) -> bool:
    try:
        os.killpg(gruppe, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _warte_auf(bedingung, frist_s: float, schritt: float = 0.05) -> bool:
    t0 = time.monotonic()
    while time.monotonic() - t0 < frist_s:
        if bedingung():
            return True
        time.sleep(schritt)
    return bedingung()


def _antwortet(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=2) as a:
            return a.status == 200
    except OSError:
        return False


def _notfall_aufraeumen(gruppen) -> None:
    """Nur für eine rote Probe: was übrig blieb, hart beenden, damit die Sammlung weiterläuft."""
    for g in gruppen:
        if g:
            try:
                os.killpg(g, signal.SIGKILL)
            except OSError:
                pass


class _Lauf:
    """Ein ``visbox`` in eigener Sitzung (wie ein Terminal), mit Ausgabe in eine Datei."""

    def __init__(self, python: Path, tmp_path: Path, port: int):
        self.befehl = [str(python.parent / "visbox"), "--anschluss", str(port)]
        self.daten = tmp_path / "daten"
        self.ablage = self.daten / "visbox" / "auftraege"
        self.log = tmp_path / "ausgabe.txt"
        self.port = port
        self.p: subprocess.Popen | None = None
        self.flaeche = self.abholer = self.enkel = None

    def starte(self) -> None:
        with open(self.log, "w", encoding="utf-8") as aus:
            self.p = subprocess.Popen(self.befehl, env=_saubere_umgebung(self.daten), stdout=aus,
                                      stderr=subprocess.STDOUT, start_new_session=True)
        assert _warte_auf(lambda: _antwortet(self.port), 20), "die Fläche antwortet nicht: " + self.ausgabe()
        dateien = [self.ablage / n for n in ("flaeche.pgid", "abholer.pgid", "enkel.pid")]
        assert _warte_auf(lambda: all(d.exists() and d.read_text() for d in dateien), 20), \
            "Stellvertreter nannten ihre Gruppen nicht: " + self.ausgabe()
        self.flaeche = int((self.ablage / "flaeche.pgid").read_text())
        self.abholer = int((self.ablage / "abholer.pgid").read_text())
        self.enkel = int((self.ablage / "enkel.pid").read_text())
        assert len({self.p.pid, self.flaeche, self.abholer}) == 3, "Kinder nicht in eigenen Gruppen"
        assert os.getpgid(self.enkel) == self.abholer, "der Enkel lebt nicht in der Gruppe des Abholers"

    def verwaist(self) -> list[str]:
        """Was noch lebt: leer heisst «kein verwaister Prozess»."""
        rest = []
        if self.p.poll() is None:
            rest.append("visbox")
        if _gruppe_lebt(self.p.pid):
            rest.append("Gruppe von visbox")
        if _gruppe_lebt(self.flaeche):
            rest.append("Gruppe der Fläche")
        if _gruppe_lebt(self.abholer):
            rest.append("Gruppe des Abholers samt Enkel")
        return rest

    def warte_bis_aufgeraeumt(self, frist_s: float) -> tuple[list[str], float]:
        t0 = time.monotonic()
        _warte_auf(lambda: not self.verwaist(), frist_s)
        return self.verwaist(), time.monotonic() - t0

    def ausgabe(self) -> str:
        return self.log.read_text(encoding="utf-8", errors="replace") if self.log.exists() else ""

    def notfall(self) -> None:
        if self.p is not None and self.p.poll() is None:
            self.p.kill()
            self.p.wait(timeout=5)
        _notfall_aufraeumen([self.p.pid if self.p else None, self.flaeche, self.abholer])


def _neustart_antwortet(python: Path, tmp_path: Path, port: int) -> tuple[bool, str]:
    """Ein neues ``visbox`` auf demselben Anschluss (echte Fläche, ohne Abholer): antwortet es?"""
    p = subprocess.Popen([str(python.parent / "visbox"), "--anschluss", str(port), "--ohne-abholer"],
                         env=_saubere_umgebung(tmp_path / "neu"), stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, text=True, start_new_session=True)
    try:
        ok = _warte_auf(lambda: p.poll() is None and _antwortet(port), 20, 0.2)
    finally:
        if p.poll() is None:
            os.killpg(p.pid, signal.SIGINT)
            try:
                p.wait(timeout=15)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait(timeout=5)
        ausgabe = p.stdout.read() if p.stdout else ""
    return ok, f"Ausgang {p.returncode}: {ausgabe[-600:]}"


# ------------------------------------------------------------------ Fälle 1 bis 3

@pytest.mark.parametrize("fall", ["SIGHUP", "SIGTERM", "SIGINT"])
def test_jedes_beenden_laesst_keinen_verwaisten_prozess_und_den_anschluss_frei(venv_a1180, tmp_path, fall):
    """Sätze 1 bis 3: SIGHUP an die Gruppe von ``visbox`` (Fenster zu), SIGTERM nur an ``visbox``,
    SIGINT an die Vordergrundgruppe (Strg+C). Danach lebt nichts mehr, und ein neues ``visbox``
    auf demselben Anschluss antwortet innert 20 s."""
    port = _freier_anschluss()
    lauf = _Lauf(venv_a1180, tmp_path, port)
    with _Stellvertreter(venv_a1180, _FLAECHE_DURCHREICHEN):
        try:
            lauf.starte()
            if fall == "SIGHUP":
                os.killpg(lauf.p.pid, signal.SIGHUP)      # das Terminal schliesst: seine Gruppe
            elif fall == "SIGTERM":
                lauf.p.send_signal(signal.SIGTERM)        # nur der Befehl visbox
            else:
                os.killpg(lauf.p.pid, signal.SIGINT)      # Strg+C: die Vordergrundgruppe
            rest, dauer = lauf.warte_bis_aufgeraeumt(10)
            print(f"A1180 Messgrösse {fall}: {dauer:.2f} s bis kein verwaister Prozess")
            assert not rest, f"{fall}: nach 10 s lebt noch: {', '.join(rest)}\n" + lauf.ausgabe()[-1500:]
        finally:
            lauf.notfall()
    if fall == "SIGTERM":
        # Begründung im Kopf der Datei: geordnet aufgeräumt heisst Ausgang 0, nicht 143.
        assert lauf.p.returncode == 0, f"Ausgang {lauf.p.returncode}\n" + lauf.ausgabe()[-1500:]
    if fall == "SIGINT":
        assert "Traceback" not in lauf.ausgabe(), lauf.ausgabe()[-1500:]
    ok, text = _neustart_antwortet(venv_a1180, tmp_path, port)
    assert ok, f"{fall}: ein neues visbox auf demselben Anschluss antwortet nicht ({text})"


# ------------------------------------------------------------------ Fall 4

def test_ein_zweites_strg_c_bricht_das_aufraeumen_nicht_ab(venv_a1180, tmp_path):
    """Satz 4: Strg+C, und innert 0,5 s noch einmal, während die Fläche (Stellvertreter) erst
    nach 2 s auf SIGINT antwortet. Das Aufräumen läuft bis zum Ende: innert 15 s lebt nichts mehr,
    der Anschluss ist frei, und ``visbox`` druckt keinen Traceback (ein abgebrochenes Aufräumen
    endete mit einem KeyboardInterrupt mitten im ``finally``)."""
    port = _freier_anschluss()
    lauf = _Lauf(venv_a1180, tmp_path, port)
    with _Stellvertreter(venv_a1180, _FLAECHE_LANGSAM):
        try:
            lauf.starte()
            lauf.p.send_signal(signal.SIGINT)
            assert _warte_auf(lambda: (lauf.ablage / "flaeche.sigint").exists(), 0.45, 0.01), \
                "das Aufräumen erreichte die Fläche nicht innert 0,45 s"
            lauf.p.send_signal(signal.SIGINT)              # zweites Strg+C, mitten im Aufräumen
            rest, dauer = lauf.warte_bis_aufgeraeumt(15)
            print(f"A1180 Messgrösse zweites SIGINT: {dauer:.2f} s bis kein verwaister Prozess")
            assert not rest, f"nach 15 s lebt noch: {', '.join(rest)}\n" + lauf.ausgabe()[-1500:]
        finally:
            lauf.notfall()
    assert "Traceback" not in lauf.ausgabe(), lauf.ausgabe()[-1500:]
    ok, text = _neustart_antwortet(venv_a1180, tmp_path, port)
    assert ok, f"der Anschluss ist nach dem zweiten Strg+C nicht frei ({text})"


# ------------------------------------------------------------------ ohne Prozess

def test_jedes_signal_hat_einen_handler_und_das_aufraeumen_sperrt_weitere_signale(monkeypatch):
    """Am Quelltext vorbei, ohne Prozess: ``_beenden_anmelden`` hängt SIGHUP, SIGTERM und SIGINT
    an; der erste Aufruf löst genau einmal KeyboardInterrupt aus, jeder weitere nicht mehr."""
    from aiimaging import start
    gesetzt = {}
    monkeypatch.setattr(start.signal, "signal", lambda nr, h: gesetzt.__setitem__(nr, h))
    halter = start._beenden_anmelden()
    assert {signal.SIGHUP, signal.SIGTERM, signal.SIGINT} <= set(gesetzt)
    handler = gesetzt[signal.SIGINT]
    assert gesetzt[signal.SIGHUP] is handler and gesetzt[signal.SIGTERM] is handler
    with pytest.raises(KeyboardInterrupt):
        handler(signal.SIGHUP, None)
    handler(signal.SIGINT, None)        # das zweite Signal: still, kein Abbruch
    handler(signal.SIGTERM, None)
    assert halter.beendet_durch == signal.SIGHUP


# ------------------------------------------------------------------ Runde 2: Signal im Aufräumen

#: Stellvertreter-Fläche der Runde 2: antwortet auf GET / mit 200 und endet selbst (Absturz,
#: Ausgang 3), sobald die Probe die Datei ``flaeche.ende`` anlegt. Danach räumt ``visbox`` auf,
#: ohne dass ein Signal kam: das Fenster, das G-A1180 R1 (Mangel 1) gefunden hat.
_FLAECHE_ENDET_SELBST = (
    "import http.server, os, pathlib, sys, threading, time\n"
    "a = sys.argv\n"
    "d = pathlib.Path(a[a.index('--auftragsablage') + 1])\n"
    "d.mkdir(parents=True, exist_ok=True)\n"
    "port = int(a[a.index('--anschluss') + 1])\n"
    "class H(http.server.BaseHTTPRequestHandler):\n"
    "    def do_GET(self):\n"
    "        self.send_response(200); self.end_headers(); self.wfile.write(b'ok')\n"
    "    def log_message(self, *x):\n"
    "        pass\n"
    "class S(http.server.ThreadingHTTPServer):\n"
    "    allow_reuse_address = True\n"
    "    daemon_threads = True\n"
    "srv = S(('127.0.0.1', port), H)\n"
    "threading.Thread(target=srv.serve_forever, daemon=True).start()\n"
    "(d / 'flaeche.pgid').write_text(str(os.getpgid(0)))\n"
    "while not (d / 'flaeche.ende').exists():\n"
    "    time.sleep(0.05)\n"
    "os._exit(3)\n")

#: Stellvertreter-Abholer der Runde 2: wie oben mit Enkel, aber er überhört SIGTERM (ein rechnendes
#: Blender, das nicht sofort endet) und meldet es mit ``abholer.sigterm``. ``visbox`` braucht darum
#: rund ``FRIST_INT_S + FRIST_TERM_S`` (6 s), bis es ihn hart beendet: Zeit für ein Signal mitten
#: im Aufräumen.
_ABHOLER_ZAEH = (
    "import os, pathlib, signal, subprocess, sys, time\n"
    "d = pathlib.Path(sys.argv[sys.argv.index('--store') + 1])\n"
    "signal.signal(signal.SIGTERM, lambda *_: (d / 'abholer.sigterm').write_text('1'))\n"
    "enkel = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(300)'])\n"
    "(d / 'enkel.pid').write_text(str(enkel.pid))\n"
    "(d / 'abholer.pgid').write_text(str(os.getpgid(0)))\n"
    "while True:\n"
    "    time.sleep(1)\n")


@pytest.mark.parametrize("fall", ["SIGINT", "SIGHUP"])
def test_ein_signal_waehrend_des_aufraeumens_nach_selbst_beendeter_flaeche(venv_a1180, tmp_path, fall):
    """Runde 2 (G-A1180 R1, Mangel 1): Die Fläche endet selbst; ``visbox`` räumt auf und wartet auf
    den Abholer, der SIGTERM überhört. Genau dann kommt Strg+C (SIGINT an die Vordergrundgruppe)
    oder das Fenster schliesst (SIGHUP an die Gruppe). Das Signal wird nur vermerkt: Das Aufräumen
    läuft bis zum Ende, innert 15 s lebt nichts mehr (auch kein Enkel des Abholers), und ``visbox``
    druckt keinen Traceback. Vorher löste das erste Signal KeyboardInterrupt mitten im ``finally``
    aus, und der Abholer samt Enkel blieb verwaist."""
    port = _freier_anschluss()
    lauf = _Lauf(venv_a1180, tmp_path, port)
    with _Stellvertreter(venv_a1180, _FLAECHE_ENDET_SELBST) as sv:
        sv.abholen.write_text(_ABHOLER_ZAEH, encoding="utf-8")
        try:
            lauf.starte()
            (lauf.ablage / "flaeche.ende").write_text("1")
            assert _warte_auf(lambda: (lauf.ablage / "abholer.sigterm").exists(), 5, 0.01), \
                "das Aufräumen erreichte den Abholer nicht innert 5 s: " + lauf.ausgabe()[-1500:]
            assert lauf.p.poll() is None, "visbox endete vor dem Signal: " + lauf.ausgabe()[-1500:]
            os.killpg(lauf.p.pid, getattr(signal, fall))   # mitten im Aufräumen
            rest, dauer = lauf.warte_bis_aufgeraeumt(15)
            print(f"A1180 R2 Messgrösse {fall} im Aufräumen: {dauer:.2f} s bis kein verwaister Prozess")
            assert not rest, f"{fall} im Aufräumen: nach 15 s lebt noch: {', '.join(rest)}\n" \
                + lauf.ausgabe()[-1500:]
        finally:
            lauf.notfall()
    assert "Traceback" not in lauf.ausgabe(), lauf.ausgabe()[-1500:]
    ok, text = _neustart_antwortet(venv_a1180, tmp_path, port)
    assert ok, f"{fall} im Aufräumen: der Anschluss ist danach nicht frei ({text})"


def test_ein_signal_waehrend_des_starts_der_flaeche_laesst_sie_nicht_verwaist(monkeypatch, tmp_path):
    """Runde 2, das Fenster aus «offen» von G-A1180 R1: kommt das erste Signal, während
    ``subprocess.Popen`` die Fläche startet, durfte es dort nicht abbrechen; sonst lief die Fläche
    weiter, ohne dass ``visbox`` ihre Kennung kannte. Nachgestellt im Prozess der Probe: ein
    Stellvertreter für ``Popen`` startet das Kind und schickt dann sich selbst SIGINT, bevor er
    zurückkehrt. Danach lebt die Gruppe der Fläche nicht mehr."""
    from aiimaging import start
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "daten"))
    monkeypatch.setattr(start, "_befehl_flaeche",
                        lambda *_: [sys.executable, "-c", "import time; time.sleep(300)"])
    echt = start.subprocess.Popen
    kinder = []

    def popen_mit_signal(*a, **k):
        p = echt(*a, **k)
        kinder.append(p)
        os.kill(os.getpid(), signal.SIGINT)
        time.sleep(0.2)        # das Signal kommt hier an, noch im «Start»
        return p

    monkeypatch.setattr(start.subprocess, "Popen", popen_mit_signal)
    alt = {nr: signal.getsignal(nr) for nr in start._BEENDE_SIGNALE}
    try:
        try:
            code = start.main(["--anschluss", "0", "--ohne-abholer"])
        except KeyboardInterrupt:
            code = "KeyboardInterrupt"
        assert kinder, "die Fläche wurde nicht gestartet"
        lebt = _warte_auf(lambda: not _gruppe_lebt(kinder[0].pid), 10) is False
        assert not lebt, f"die Fläche lebt nach dem Signal im Start weiter (main: {code})"
        assert code == 0, f"main endete mit {code!r}, nicht geordnet mit 0"
    finally:
        for nr, h in alt.items():
            signal.signal(nr, h)
        for p in kinder:
            _notfall_aufraeumen([p.pid])
            p.wait(timeout=5)


def test_gesperrt_wird_jedes_signal_nur_vermerkt_und_wirkt_beim_entsperren(monkeypatch):
    """Runde 2, ohne Prozess: Im Zustand «gesperrt» (Aufräumen, Start der Fläche) löst kein Signal
    KeyboardInterrupt aus; das erste wird als Anlass vermerkt. ``entsperren`` löst es dann einmal
    aus. Nach ``sperren`` für das Aufräumen bleibt jedes weitere Signal still."""
    from aiimaging import start
    gesetzt = {}
    monkeypatch.setattr(start.signal, "signal", lambda nr, h: gesetzt.__setitem__(nr, h))
    halter = start._beenden_anmelden()
    halter.sperren()
    halter(signal.SIGHUP, None)
    halter(signal.SIGINT, None)
    assert halter.beendet_durch == signal.SIGHUP
    with pytest.raises(KeyboardInterrupt):
        halter.entsperren()
    halter.sperren()
    halter(signal.SIGTERM, None)
    assert halter.spaeter == [signal.SIGINT, signal.SIGTERM]
    frisch = start._Beenden()
    frisch.sperren()
    frisch.entsperren()          # ohne Signal: nichts geschieht
    with pytest.raises(KeyboardInterrupt):
        frisch(signal.SIGINT, None)
