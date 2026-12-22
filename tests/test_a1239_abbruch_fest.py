"""A1239 «Abbruch hält auch im Sturm» (Folge aus G-A1234, Befunde B1 bis B5).

**B1** Ein zweites und drittes Signal im Aufräumen liess die ``.teil``-Datei liegen (Ausgang -2, kein Satz).
Jetzt sind HUP, INT und TERM im Aufräumen mit ``signal.pthread_sigmask`` gesperrt, bis die Datei weg ist;
danach gilt der Ausgang 130 mit dem Abbruchssatz.
**B2** Schliesst der Kern das Terminal, scheitert das Schreiben des Satzes auf stderr; der Ausgang bleibt 130
(vorher 120).
**B5** Ein geerbtes ``SIG_IGN`` für HUP (``nohup``) wird nicht überschrieben; INT und TERM brechen weiter ab.
**B3** ``pip_umgebung`` setzt zusätzlich ``NETRC`` auf ``os.devnull``: pip liest keine ``~/.netrc``.
(**B4** steht in ``test_a1234_abbruch_pip.py``: die echte pip-Probe trägt die Site-Datei des venv selbst.)
**Runde 2** (G-A1239 M1): kamen HUP, INT und TERM je einmal beim Umbenennen, blieb die ``.teil``-Datei liegen.
Die Behandler werfen jetzt nie; sie setzen eine Marke (das erste Signal gewinnt), ein Weckfaden schliesst die
lesende Verbindung und hält Kindprozesse an; geprüft wird an sicheren Stellen. Dazu M2 (Maske von vorher), B6
(keine Sperre nach dem Lauf), M3 (nur HUP-SIG_IGN wird geachtet) und der eigene Fund «Weckfaden empfängt
Signale».

Die Stellvertreter (Server, Heimordner, Tabelle) kommen aus ``test_a1206_bausteine``. Die Kindprozesse laufen
echt (``python -I``), mit Haken an den Stellen, an denen das Signal kommen soll.
"""
import base64
import contextlib
import dataclasses
import errno
import fcntl
import hashlib
import http.server
import json
import os
import signal
import socketserver
import subprocess
import sys
import termios
import threading
import time
import zipfile
from pathlib import Path

import pytest
import test_a1206_bausteine as T
from test_a1206_bausteine import _platz, server  # noqa: F401  (Fixtures der Stellvertreter)
from test_a1234_abbruch_pip import pip_venv  # noqa: F401  (ein venv mit pip, einmal je Modul)

from aiimaging import bausteine as B

WURZEL = Path(__file__).resolve().parents[1]
ABBRUCH = (signal.SIGHUP, signal.SIGINT, signal.SIGTERM)
SIGNALE = [signal.SIGHUP, signal.SIGINT, signal.SIGTERM]
NAMEN = ["HUP", "INT", "TERM"]
STURM_WDH = int(os.environ.get("VISBOX_STURM_WIEDERHOLUNGEN", "3"))   # die Bau-Sitzung fährt 17 (102 Läufe)

# Der Kindprozess: faehrt ``B.main`` wirklich (über ``T.fahre``), mit einer Haken-Stelle je Phase.
KIND = r'''
import os, signal, subprocess, sys, time
from pathlib import Path
src, tests, phase, marker, konfig = sys.argv[1:6]
sys.path[:0] = [src, tests]
import test_a1206_bausteine as T
from aiimaging import bausteine as B
m = Path(marker)


def schlafe(sek):
    """Ein Augenblick an der Haken-Stelle; endet früher, sobald die Abbruchmarke steht (A1239 R2): die echte
    Stelle (Umbenennen, Tabelle) dauert Mikrosekunden, der Haken hält sie nur offen, bis ein Signal kam."""
    ende = time.time() + sek
    while time.time() < ende and not getattr(B, "_MARKE", None):
        time.sleep(0.02)


def melde(t):
    with open(m, "a") as f:
        f.write(t + "\n")


echt_tp = B.tabelle_pruefen


def tp(lauf):
    echt_tp(lauf)
    B.GEHOLT = ("ifc",) if phase in ("pip", "pip_vorher") else ("blender",)
    if phase == "vor":
        melde("bereit")
        schlafe(30)


B.tabelle_pruefen = tp
echt_replace = os.replace


def replace(a, b):
    if phase == "dreifach" and str(a).endswith(".teil"):
        # A1239 R2 (G-A1239 M1): HUP, INT und TERM kommen im selben Augenblick an (erst gesperrt, dann frei)
        melde("bereit")
        signal.pthread_sigmask(signal.SIG_BLOCK, (signal.SIGHUP, signal.SIGINT, signal.SIGTERM))
        for s_ in (signal.SIGHUP, signal.SIGINT, signal.SIGTERM):
            os.kill(os.getpid(), s_)
        signal.pthread_sigmask(signal.SIG_UNBLOCK, (signal.SIGHUP, signal.SIGINT, signal.SIGTERM))
        schlafe(30)
    if phase in ("umbenennen", "aufraeumen") and str(a).endswith(".teil"):
        melde("bereit")
        schlafe(30)
    if phase == "umbenennen_kurz" and str(a).endswith(".teil"):
        melde("bereit")
        time.sleep(1.5)
    echt_replace(a, b)
    if phase == "nach_umbenennen" and str(a).endswith(".teil"):
        melde("bereit")
        schlafe(30)


os.replace = replace
echt_weg = B._weg


def weg(p):
    if phase == "aufraeumen" and str(p).endswith(".teil"):
        melde("aufraeumen")   # das Aufräumen läuft, die .teil-Datei liegt noch: hier kommen das 2. und 3. Signal
        time.sleep(2)
    echt_weg(p)


B._weg = weg


class Gemeldet(subprocess.Popen):
    """A1368: die Nummer des Kindprozesses schreibt der Lauf selbst, sobald er ihn gestartet hat. Schrieb sie die
    Shell (``echo $$ > …``), konnte der Wecker sie zwischen dem Anlegen und dem Schreiben der Datei anhalten: die
    Datei blieb leer, und die Probe fiel, obwohl der Abbruch stimmte."""

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        with open(marker + ".pid", "w") as f:
            f.write(str(self.pid))


class Schlafend(T._Ausfuehren):
    def __call__(self, argv, **kw):
        if "install" in argv and "pip" in argv:
            kw.pop("env", None)
            if phase == "pip_vorher":
                # A1239 R2: das Signal kommt, bevor pip als Kindprozess läuft (nach der letzten sicheren Stelle)
                os.kill(os.getpid(), signal.SIGTERM)
                time.sleep(0.3)   # der Wecker hat schon einmal geweckt, als noch kein Kind lief
            subprocess.Popen, echt = Gemeldet, subprocess.Popen   # ``subprocess.run`` startet damit
            try:
                return subprocess.run(["sh", "-c", f"echo bereit > {marker}; exec sleep 60"], **kw)
            finally:
                subprocess.Popen = echt
        return super().__call__(argv, **kw)


T._Ausfuehren = Schlafend
T.fahre(konfig)
'''


@pytest.fixture(autouse=True)
def gewoehnlicher_start():
    """Jede Probe misst den Start aus einem gewöhnlichen Terminal, gleich wie die Sammlung gestartet wurde (A1368).

    Eine Shell ohne Auftragssteuerung startet mit ``&`` jeden Befehl mit ignoriertem SIGINT, ``nohup`` mit
    ignoriertem SIGHUP; Sammlung und Kindprozesse erben das. Das Produkt stellt ein geerbtes SIG_IGN nach dem Lauf
    richtig wieder her und achtet ``nohup``; die Proben fielen darum je nach Start der Sammlung. Wer ein geerbtes
    SIG_IGN prüft, setzt es in der Probe selbst.

    Danach gelten wieder die Behandler von vorher (A1386): Nach einem Abbruch lässt ``B.main`` absichtlich ``_spaet``
    stehen, weil der Prozess gleich endet. In der Sammlung erbten es die Kinder von ``multiprocessing`` in späteren
    Dateien, kein SIGTERM beendete sie mehr, und ``Pool.terminate`` wartete je nach Zeitpunkt ewig."""
    gewoehnlich = {signal.SIGHUP: signal.SIG_DFL, signal.SIGINT: signal.default_int_handler,
                   signal.SIGTERM: signal.SIG_DFL}
    alt = {s: signal.getsignal(s) for s in gewoehnlich}
    for s, h in gewoehnlich.items():
        if alt[s] == signal.SIG_IGN:
            signal.signal(s, h)
    yield
    for s, h in alt.items():
        signal.signal(s, h)


def _vorbereiten(tmp_path, server, phase):
    heim = tmp_path / "heim"
    heim.mkdir(exist_ok=True)
    dateien = T._dateien(server)
    if phase == "abruf":
        server.halb.add(f"/{T.TOP}.tar.xz")
    konfig = tmp_path / "konfig.json"
    konfig.write_text(json.dumps({"dateien": [list(dataclasses.astuple(d)) for d in dateien]}), encoding="utf-8")
    kind = tmp_path / "kind.py"
    kind.write_text(KIND, encoding="utf-8")
    marker = tmp_path / "marker"
    if phase in ("pip", "pip_vorher"):   # A1368: hier läuft ein Kindprozess, seine Nummer muss am Ende dastehen
        Path(f"{marker}.pid_erwartet").touch()
    argv = [sys.executable, "-I", str(kind), str(WURZEL / "src"), str(Path(__file__).parent), phase, str(marker),
            str(konfig)]
    env = {"PATH": "/usr/bin:/bin", "HOME": str(heim), "LANG": "C.UTF-8"}
    return argv, env, heim, marker


def _zeilen(marker: Path) -> int:
    return len(marker.read_text().splitlines()) if marker.exists() else 0


def _warte_zeilen(marker: Path, n: int, p, frist: float = 30) -> None:
    ende = time.time() + frist
    while time.time() < ende:
        if _zeilen(marker) >= n:
            return
        assert p.poll() is None, ("der Kindprozess endete vor der Marke", p.poll(), p.stderr.read() if p.stderr else "")
        time.sleep(0.02)
    raise AssertionError(f"die Marke {n} kam nicht ({marker})")


def _bereit(server, marker, phase, p) -> None:
    if phase == "abruf":
        assert server.angefragt.wait(30), "der Lauf hat nie angefragt"
        time.sleep(0.3)
    else:
        _warte_zeilen(marker, 1, p)


def _reste(tmp_path: Path) -> list[str]:
    return [str(q.relative_to(tmp_path)) for q in tmp_path.rglob("*")
            if q.name.endswith(".teil") or ".entpackt-" in q.name]


def _waise(marker: Path) -> str:
    pidf = Path(str(marker) + ".pid")
    if not pidf.exists():
        return "die Nummer des Kindprozesses fehlt" if Path(f"{marker}.pid_erwartet").exists() else ""
    pid = int(pidf.read_text())
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return ""
    with contextlib.suppress(ProcessLookupError):
        os.kill(pid, 9)
    return f"Kindprozess {pid} lebte noch"


def _beende(p):
    try:
        return p.communicate(timeout=60)
    except subprocess.TimeoutExpired:
        p.kill()
        return p.communicate()


def _urteil(p, err, tmp_path, marker, *, rc=130):
    assert p.returncode == rc, (p.returncode, err[-500:])
    if rc == 130:
        assert "abgebrochen (Signal)" in err, err[-500:]
        # A1239 R2: ein Abbruch ist kein Fehler eines Bausteins (kein irreführender Satz «Baustein … abgebrochen: …»)
        assert "Visbox-Bausteine: Baustein " not in err, err[-500:]
    assert _reste(tmp_path) == [], f"liegen gebliebene Reste: {_reste(tmp_path)}"
    assert _waise(marker) == "", "verwaister Kindprozess"


def _fahre(tmp_path, server, phase, *, hup_ignoriert=False):
    argv, env, heim, marker = _vorbereiten(tmp_path, server, phase)
    if hup_ignoriert:   # wie nohup: das Elternprogramm lässt HUP ignorieren, der Kindprozess erbt es
        argv = ["/bin/sh", "-c", 'trap "" HUP; exec "$@"', "sh", *argv]
    p = subprocess.Popen(argv, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, cwd=tmp_path)
    _bereit(server, marker, phase, p)
    return p, marker, heim


# ------------------------------------------------------------------------------ Satz 1: B1
@pytest.mark.parametrize("sig", SIGNALE, ids=NAMEN)
def test_satz1_zweites_und_drittes_signal_im_aufraeumen_lassen_keine_teil_datei_und_geben_130(sig, server, tmp_path):
    p, marker, _ = _fahre(tmp_path, server, "aufraeumen")   # .teil liegt zwischen Prüfsumme und Umbenennen
    try:
        p.send_signal(sig)                      # 1. Signal: der Abbruch beginnt
        _warte_zeilen(marker, 2, p, 10)         # das Aufräumen läuft, die .teil-Datei liegt noch
        time.sleep(0.2)
        p.send_signal(sig)                      # 2. Signal, genau im Aufräumen
        time.sleep(0.2)
        p.send_signal(sig)                      # 3. Signal, genau im Aufräumen
        _out, err = _beende(p)
    finally:
        if p.poll() is None:
            p.kill()
    _urteil(p, err, tmp_path, marker)


@pytest.mark.parametrize("wdh", range(STURM_WDH))
@pytest.mark.parametrize("phase", ["umbenennen", "pip"])
@pytest.mark.parametrize("sig", SIGNALE, ids=NAMEN)
def test_satz1_der_sturm_von_200_signalen_ohne_pause_laesst_nichts_liegen(sig, phase, wdh, server, tmp_path):
    p, marker, _ = _fahre(tmp_path, server, phase)
    try:
        for _ in range(200):
            try:
                p.send_signal(sig)
            except ProcessLookupError:
                break
        _out, err = _beende(p)
    finally:
        if p.poll() is None:
            p.kill()
    _urteil(p, err, tmp_path, marker)


# ------------------------------------------------------------------------------ Satz 2: B2
def _pty_fall(tmp_path, server, phase):
    argv, env, heim, marker = _vorbereiten(tmp_path, server, phase)
    master, slave = os.openpty()
    p = subprocess.Popen(argv, env=env, stdin=slave, stdout=slave, stderr=slave, cwd=tmp_path, start_new_session=True,
                         preexec_fn=lambda: fcntl.ioctl(0, termios.TIOCSCTTY, 0))   # das Terminal ist das des Kerns
    os.close(slave)
    try:
        _bereit(server, marker, phase, type("P", (), {"poll": p.poll, "stderr": None})())
        time.sleep(0.3)
        os.close(master)                         # Terminal zu: der Kern schickt dem Sitzungsführer SIGHUP
        master = None
        rc = p.wait(timeout=60)
    finally:
        if master is not None:
            os.close(master)
        if p.poll() is None:
            p.kill()
            p.wait()
    return rc, marker


@pytest.mark.parametrize("phase", ["abruf", "umbenennen", "pip"])
def test_satz2_schliesst_der_kern_das_terminal_bleibt_keine_teil_datei_und_der_ausgang_ist_130(phase, server, tmp_path):
    rc, marker = _pty_fall(tmp_path, server, phase)
    assert rc == 130, f"Ausgang {rc} statt 130 (120 hiesse: das Schreiben auf das geschlossene Terminal hat ihn verdorben)"
    assert _reste(tmp_path) == [], _reste(tmp_path)
    assert _waise(marker) == ""


class _KaputtesTerminal:
    """stderr eines geschlossenen Terminals: jedes Schreiben und jedes Leeren scheitert mit EIO."""

    def write(self, _s):
        raise OSError(errno.EIO, "Input/output error")

    def flush(self):
        raise OSError(errno.EIO, "Input/output error")


def test_satz2_scheitert_das_schreiben_des_satzes_bleibt_der_ausgang_130(monkeypatch, tmp_path):
    T._heim(monkeypatch, tmp_path)

    def holen(_lauf):
        raise KeyboardInterrupt
    monkeypatch.setattr(B, "holen", holen)
    monkeypatch.setattr(sys, "stderr", _KaputtesTerminal())
    assert B.main([]) == 130
    # die kaputten Ströme sind ersetzt: das Ende des Interpreters leert sie nicht noch einmal (sonst 120)
    assert not isinstance(sys.stderr, _KaputtesTerminal)
    sys.stderr.flush()


# ------------------------------------------------------------------------------ Satz 3: B5 und «bleibt»
def test_satz3_mit_geerbtem_ignoriertem_hup_laedt_der_lauf_nach_einem_hup_zu_ende(server, tmp_path):
    p, marker, heim = _fahre(tmp_path, server, "umbenennen_kurz", hup_ignoriert=True)
    try:
        p.send_signal(signal.SIGHUP)
        out, err = _beende(p)
    finally:
        if p.poll() is None:
            p.kill()
    assert p.returncode == 0, (p.returncode, out[-400:], err[-400:])
    assert "abgebrochen" not in err
    assert T._nur_baustein(out, "blender") == "geholt", out[-600:]
    assert _reste(tmp_path) == []


@pytest.mark.parametrize("sig", [signal.SIGINT, signal.SIGTERM], ids=["INT", "TERM"])
def test_satz3_auch_bei_ignoriertem_hup_brechen_int_und_term_weiter_ab(sig, server, tmp_path):
    p, marker, _ = _fahre(tmp_path, server, "umbenennen", hup_ignoriert=True)
    try:
        p.send_signal(sig)
        _out, err = _beende(p)
    finally:
        if p.poll() is None:
            p.kill()
    _urteil(p, err, tmp_path, marker)


@pytest.mark.parametrize("phase", ["vor", "abruf", "umbenennen", "nach_umbenennen", "pip"])
@pytest.mark.parametrize("sig", SIGNALE, ids=NAMEN)
def test_satz3_ohne_nohup_bricht_ein_einzelnes_signal_zu_jedem_zeitpunkt_mit_130_ab(sig, phase, server, tmp_path):
    p, marker, _ = _fahre(tmp_path, server, phase)
    try:
        p.send_signal(sig)
        _out, err = _beende(p)
    finally:
        if p.poll() is None:
            p.kill()
    _urteil(p, err, tmp_path, marker)


def test_satz3_ein_geerbtes_ignoriertes_hup_bleibt_ignoriert_und_die_anderen_werden_belegt(monkeypatch, tmp_path):
    T._heim(monkeypatch, tmp_path)
    gesehen = {}

    def holen(_lauf):
        gesehen.update({s: signal.getsignal(s) for s in ABBRUCH})
        return 0
    monkeypatch.setattr(B, "holen", holen)
    alt = {s: signal.getsignal(s) for s in ABBRUCH}
    signal.signal(signal.SIGHUP, signal.SIG_IGN)
    try:
        assert B.main([]) == 0
        assert signal.getsignal(signal.SIGHUP) == signal.SIG_IGN, "nach dem Lauf wie vorher"
    finally:
        for s, h in alt.items():
            signal.signal(s, h)
    assert gesehen[signal.SIGHUP] == signal.SIG_IGN, "das geerbte SIG_IGN darf nicht überschrieben werden"
    assert callable(gesehen[signal.SIGINT]) and callable(gesehen[signal.SIGTERM])
    assert gesehen[signal.SIGINT] is gesehen[signal.SIGTERM] and gesehen[signal.SIGINT] not in (
        signal.SIG_DFL, signal.SIG_IGN, signal.default_int_handler)


# ------------------------------------------------------------------------------ Sperre (Sabotage «Sperre entfernt»)
def _gesperrt() -> set:
    return set(signal.pthread_sigmask(signal.SIG_BLOCK, []))


def _spaehe_unlink(monkeypatch) -> list:
    """Hält bei jedem Löschen einer ``.teil``-Datei fest, welche Signale in diesem Augenblick gesperrt sind."""
    gesehen = []
    echt = Path.unlink

    def unlink(self, *a, **kw):
        if self.name.endswith(".teil"):
            gesehen.append(_gesperrt())
        return echt(self, *a, **kw)
    monkeypatch.setattr(Path, "unlink", unlink)
    return gesehen


def test_satz5_das_aufraeumen_der_teil_dateien_laeuft_mit_gesperrten_abbruchsignalen(monkeypatch, tmp_path):
    teile = [tmp_path / "umgebung.sh.teil", tmp_path / "himmel" / f"{B.DATEIEN[1].datei}.teil"]
    fremd = tmp_path / "himmel" / "plan.teil"   # A1393: gehört zu keinem Baustein und bleibt
    for t in (*teile, fremd):
        t.parent.mkdir(exist_ok=True)
        t.write_bytes(b"x")
    gesehen = _spaehe_unlink(monkeypatch)
    vorher = _gesperrt()
    B._halbe_weg(tmp_path)
    assert [t.exists() for t in teile] == [False, False]
    assert fremd.exists()
    assert len(gesehen) == 2 and all(set(ABBRUCH) <= g for g in gesehen), gesehen
    assert _gesperrt() == vorher, "die Sperre wird nach dem Aufräumen wieder aufgehoben"


def test_satz5_auch_die_teil_datei_eines_scheiternden_abrufs_wird_unter_sperre_entfernt(monkeypatch, server, tmp_path):
    T._heim(monkeypatch, tmp_path)
    gesehen = _spaehe_unlink(monkeypatch)
    dateien = T._dateien(server, falsch=f"{T.TOP}.tar.xz")
    (f,) = [d for d in dateien if d.schluessel == "blender"]
    with pytest.raises(B.Fehler):
        B.lade(f.adresse, tmp_path / "ziel" / "x.tar.xz", f.sha256, hosts=frozenset({"127.0.0.1"}),
               schemata=("http",), op=B.oeffner(http_erlaubt=True))
    assert gesehen and all(set(ABBRUCH) <= g for g in gesehen), gesehen
    assert _reste(tmp_path) == []


# ------------------------------------------------------------------------------ Satz 4: B3
def test_satz4_die_pip_umgebung_setzt_netrc_auf_devnull_und_sonst_nichts_dazu():
    e = B.pip_umgebung()
    assert e["NETRC"] == os.devnull and e["PIP_CONFIG_FILE"] == os.devnull
    assert set(e) == {"PATH", "HOME", "LANG", "PIP_CONFIG_FILE", "NETRC"}, e


def test_satz4_netrc_aus_der_aussenwelt_kommt_nicht_in_die_pip_umgebung(monkeypatch):
    monkeypatch.setenv("NETRC", "/fremd/netrc")
    assert B.pip_umgebung()["NETRC"] == os.devnull


class _IndexMitAnmeldung:
    """Ein lokaler Paketindex mit einem winzigen Rad; hält fest, ob eine Anfrage Anmeldedaten trug."""

    def __init__(self, tmp: Path):
        self.rad = tmp / "visboxprobe-1.0-py3-none-any.whl"
        with zipfile.ZipFile(self.rad, "w") as z:
            z.writestr("visboxprobe/__init__.py", "")
            z.writestr("visboxprobe-1.0.dist-info/METADATA", "Metadata-Version: 2.1\nName: visboxprobe\nVersion: 1.0\n")
            z.writestr("visboxprobe-1.0.dist-info/WHEEL", "Wheel-Version: 1.0\nGenerator: p\nRoot-Is-Purelib: true\n"
                       "Tag: py3-none-any\n")
            z.writestr("visboxprobe-1.0.dist-info/RECORD", "")
        daten = self.rad.read_bytes()
        sha = hashlib.sha256(daten).hexdigest()
        aussen = self
        self.anmeldungen: list[str] = []
        self.anfragen: list[str] = []

        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802
                aussen.anfragen.append(self.path)
                a = self.headers.get("Authorization")
                if a:
                    aussen.anmeldungen.append(base64.b64decode(a.split()[1]).decode())
                if self.path.rstrip("/") == "/simple/visboxprobe":
                    k = f'<a href="/d/{aussen.rad.name}#sha256={sha}">{aussen.rad.name}</a>'.encode()
                elif self.path.startswith("/d/"):
                    k = daten
                else:
                    self.send_response(404)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.send_header("Content-Length", str(len(k)))
                self.end_headers()
                self.wfile.write(k)

            def log_message(self, *a):  # noqa: D401
                pass

        socketserver.ThreadingTCPServer.allow_reuse_address = True
        self.srv = socketserver.ThreadingTCPServer(("127.0.0.1", 0), H)
        self.srv.daemon_threads = True
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def url(self) -> str:
        return f"http://127.0.0.1:{self.srv.server_address[1]}/simple"

    def stop(self):
        self.srv.shutdown()
        self.srv.server_close()


def _pip(py, env, index):
    return subprocess.run([str(py), "-I", "-m", "pip", "install", "--dry-run", "--no-deps", "--isolated", "--no-input",
                           "--disable-pip-version-check", "--index-url", index, "visboxprobe"],
                          capture_output=True, text=True, env=env, timeout=180)


def test_satz4_der_echte_pip_im_venv_liest_die_netrc_im_heim_des_laufs_nicht(pip_venv, monkeypatch, tmp_path):
    heim = T._heim(monkeypatch, tmp_path)
    (heim / ".netrc").write_text("machine 127.0.0.1 login fremd password geheim\n", encoding="utf-8")
    (heim / ".netrc").chmod(0o600)
    index = _IndexMitAnmeldung(tmp_path)
    try:
        # Kontrolle: ohne NETRC der Umgebung des Moduls liest pip die Datei und sendet die Anmeldedaten
        kontrolle = {k: v for k, v in B.pip_umgebung().items() if k != "NETRC"}
        r0 = _pip(pip_venv, kontrolle, index.url())
        assert r0.returncode == 0, r0.stderr[-500:]
        assert index.anmeldungen, "die Kontrolle misst nichts: pip hat die .netrc nicht gelesen"
        index.anmeldungen.clear()
        index.anfragen.clear()
        r = _pip(pip_venv, B.pip_umgebung(), index.url())
        assert r.returncode == 0, (r.stdout[-300:], r.stderr[-600:])
        assert any("/simple/visboxprobe" in x for x in index.anfragen), index.anfragen
        assert index.anmeldungen == [], f"pip hat die .netrc gelesen und Anmeldedaten gesendet: {index.anmeldungen}"
    finally:
        index.stop()


# ------------------------------------------------------------------------------ Runde 2: G-A1239 M1 bis M3, B6
# Befund G-A1239 M1: kamen HUP, INT und TERM je einmal beim Umbenennen, blieb die .teil-Datei liegen und der Satz
# fehlte (8 von 8). Python hatte die Signale schon empfangen; die Sperre im Kern hielt die übrigen Behandler nicht
# auf, und jeder warf im Aufräumen erneut. Entscheid der Steuerung (Runde 2): die Behandler werfen nie, sie setzen
# nur eine Marke (die erste gewinnt); geprüft wird sie an sicheren Stellen; Umbenennen und Aufräumen laufen in
# try/finally; erst danach Satz und Ausgang 130.
R2_WDH = int(os.environ.get("VISBOX_R2_WIEDERHOLUNGEN", "20"))
GEMISCHT = [signal.SIGHUP, signal.SIGINT, signal.SIGTERM] * 67   # 201 Signale, drei Arten im Wechsel


def _sende(p, signale) -> None:
    for s in signale:
        try:
            p.send_signal(s)
        except ProcessLookupError:
            break


@pytest.mark.parametrize("wdh", range(R2_WDH))
def test_r2_je_ein_hup_int_und_term_beim_umbenennen_lassen_nichts_liegen(wdh, server, tmp_path):
    p, marker, _ = _fahre(tmp_path, server, "umbenennen")
    try:
        _sende(p, SIGNALE)
        _out, err = _beende(p)
    finally:
        if p.poll() is None:
            p.kill()
    _urteil(p, err, tmp_path, marker)


@pytest.mark.parametrize("wdh", range(R2_WDH))
def test_r2_der_gemischte_sturm_beim_umbenennen_laesst_nichts_liegen(wdh, server, tmp_path):
    p, marker, _ = _fahre(tmp_path, server, "umbenennen")
    try:
        _sende(p, GEMISCHT)
        _out, err = _beende(p)
    finally:
        if p.poll() is None:
            p.kill()
    _urteil(p, err, tmp_path, marker)


@pytest.mark.parametrize("wdh", range(R2_WDH))
def test_r2_drei_signale_im_selben_augenblick_beim_umbenennen_lassen_nichts_liegen(wdh, server, tmp_path):
    p, marker, _ = _fahre(tmp_path, server, "dreifach")
    try:
        _out, err = _beende(p)
    finally:
        if p.poll() is None:
            p.kill()
    _urteil(p, err, tmp_path, marker)


@pytest.mark.parametrize("phase", ["abruf", "aufraeumen", "nach_umbenennen", "pip"])
def test_r2_der_gemischte_sturm_zu_den_uebrigen_zeitpunkten_laesst_nichts_liegen(phase, server, tmp_path):
    p, marker, _ = _fahre(tmp_path, server, phase)
    try:
        _sende(p, GEMISCHT)
        _out, err = _beende(p)
    finally:
        if p.poll() is None:
            p.kill()
    _urteil(p, err, tmp_path, marker)


def test_r2_ein_signal_kurz_vor_dem_start_von_pip_haelt_pip_trotzdem_an(server, tmp_path):
    """Das Signal kommt nach der letzten sicheren Stelle, bevor pip läuft: der Wecker hält den Kindprozess an,
    der Lauf endet bald mit 130 (sonst liefe pip zu Ende, hier 60 s)."""
    argv, env, _heim, marker = _vorbereiten(tmp_path, server, "pip_vorher")
    start = time.time()
    p = subprocess.Popen(argv, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, cwd=tmp_path)
    try:
        _out, err = _beende(p)
    finally:
        if p.poll() is None:
            p.kill()
    dauer = time.time() - start
    _urteil(p, err, tmp_path, marker)
    assert dauer < 20, f"der Lauf wartete {dauer:.0f} s auf pip, statt es anzuhalten"


def sammlung_im_hintergrund(datei: str, faelle: list[str]) -> None:
    """Fährt ``faelle`` in einer eigenen Sammlung, gestartet wie mit ``nohup … &``: HUP und INT sind ignoriert."""
    def ignorieren():
        for s in (signal.SIGHUP, signal.SIGINT):
            signal.signal(s, signal.SIG_IGN)
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
                        *(f"{datei}::{f}" for f in faelle)], cwd=WURZEL, capture_output=True, text=True, timeout=300,
                       preexec_fn=ignorieren)
    assert r.returncode == 0 and f"{len(faelle)} passed" in r.stdout, r.stdout[-3000:] + r.stderr[-500:]


def test_a1368_die_signalproben_haengen_nicht_am_start_der_sammlung():
    """A1368: je ein Fall im Kindprozess, am Terminal und im Prozess der Sammlung, im Hintergrund gestartet."""
    sammlung_im_hintergrund(__file__, [
        "test_satz3_ohne_nohup_bricht_ein_einzelnes_signal_zu_jedem_zeitpunkt_mit_130_ab[HUP-pip]",
        "test_satz3_ohne_nohup_bricht_ein_einzelnes_signal_zu_jedem_zeitpunkt_mit_130_ab[INT-pip]",
        "test_satz2_schliesst_der_kern_das_terminal_bleibt_keine_teil_datei_und_der_ausgang_ist_130[pip]",
        "test_r2_die_erste_marke_gewinnt"])


def _behandler_im_lauf(monkeypatch, tmp_path, tun):
    """``B.main`` in diesem Prozess; ``tun(behandler)`` läuft an Stelle von ``holen`` mit den eingesetzten Behandlern."""
    T._heim(monkeypatch, tmp_path)
    gesehen = {}

    def holen(_lauf):
        gesehen.update({s: signal.getsignal(s) for s in ABBRUCH})
        return tun(gesehen)
    monkeypatch.setattr(B, "holen", holen)
    return gesehen


def test_r2_die_signalbehandler_werfen_nie_und_der_lauf_endet_trotzdem_mit_130(monkeypatch, tmp_path, capsys):
    geworfen = []

    def tun(h):
        for s in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP, signal.SIGTERM):
            try:
                h[s](s, None)
            except BaseException as e:  # noqa: BLE001 - genau das wird gemessen
                geworfen.append((s, type(e).__name__))
        return 0
    _behandler_im_lauf(monkeypatch, tmp_path, tun)
    assert B.main([]) == 130
    assert geworfen == [], f"ein Signalbehandler hat geworfen: {geworfen}"
    assert "abgebrochen (Signal)" in capsys.readouterr().err


def test_r2_die_erste_marke_gewinnt(monkeypatch, tmp_path):
    marken = []

    def tun(h):
        h[signal.SIGTERM](signal.SIGTERM, None)
        h[signal.SIGINT](signal.SIGINT, None)
        h[signal.SIGHUP](signal.SIGHUP, None)
        marken.extend(B._MARKE)
        return 0
    _behandler_im_lauf(monkeypatch, tmp_path, tun)
    assert B.main([]) == 130
    assert marken == [signal.SIGTERM], marken
    assert B._MARKE == [], "die Marke gilt nur für einen Lauf"


def test_r2_ein_echtes_signal_im_lauf_laesst_keine_sperre_zurueck(monkeypatch, tmp_path):
    """G-A1239 B6: nach ``main`` waren HUP, INT und TERM im Prozess gesperrt (Maske [1, 2, 15])."""
    vorher = _gesperrt()

    def tun(_h):
        os.kill(os.getpid(), signal.SIGTERM)
        time.sleep(0.05)
        return 0
    _behandler_im_lauf(monkeypatch, tmp_path, tun)
    try:
        assert B.main([]) == 130
        nachher = _gesperrt()
    finally:
        signal.pthread_sigmask(signal.SIG_SETMASK, vorher)
    assert nachher == vorher, f"nach dem Lauf gesperrt: {sorted(int(x) for x in nachher - vorher)}"


def test_r2_eine_vorher_bestehende_sperre_bleibt_nach_dem_aufraeumen_bestehen(tmp_path):
    """G-A1239 M2: das Aufräumen stellt die Maske von vorher wieder her, es hebt keine fremde Sperre auf."""
    (tmp_path / "umgebung.sh.teil").write_bytes(b"x")
    (tmp_path / "plan.teil").write_bytes(b"x")   # A1393: fremd, bleibt
    vorher = signal.pthread_sigmask(signal.SIG_SETMASK, [signal.SIGHUP, signal.SIGUSR1])   # genau diese Maske
    try:
        B._halbe_weg(tmp_path)
        danach = _gesperrt()
    finally:
        signal.pthread_sigmask(signal.SIG_SETMASK, vorher)
    assert not (tmp_path / "umgebung.sh.teil").exists() and (tmp_path / "plan.teil").exists()
    assert danach == {signal.SIGHUP, signal.SIGUSR1}, f"die Maske nach dem Aufräumen ist nicht die von vorher: {danach}"


def test_r2_ein_geerbtes_sig_ign_fuer_int_und_term_wird_nicht_geachtet(monkeypatch, tmp_path):
    """G-A1239 B7 (M3): der Entscheid der Steuerung achtet nur ein geerbtes SIG_IGN für HUP (nohup);
    INT und TERM brechen weiter ab, auch wenn sie geerbt ignoriert waren."""
    gesehen = _behandler_im_lauf(monkeypatch, tmp_path, lambda _h: 0)
    alt = {s: signal.getsignal(s) for s in ABBRUCH}
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    try:
        assert B.main([]) == 0
        assert signal.getsignal(signal.SIGINT) == signal.SIG_IGN, "nach dem Lauf wie vorher"
    finally:
        for s, h in alt.items():
            signal.signal(s, h)
    assert callable(gesehen[signal.SIGINT]) and callable(gesehen[signal.SIGTERM])


@pytest.mark.parametrize("wurf", [OSError, KeyboardInterrupt], ids=["Fehler", "Unterbruch"])
def test_r2_umbenennen_und_aufraeumen_entfernen_die_teil_datei_auch_bei_einer_ausnahme_im_abschnitt(
        wurf, monkeypatch, server, tmp_path):
    """Der Abschnitt «Umbenennen und Aufräumen» läuft in try/finally: was immer dort geworfen wird, die .teil-Datei
    ist danach weg."""
    T._heim(monkeypatch, tmp_path)
    dateien = T._dateien(server)
    (f,) = [d for d in dateien if d.schluessel == "blender"]

    def replace(_a, _b):
        raise wurf("mitten im Umbenennen")
    monkeypatch.setattr(os, "replace", replace)
    with pytest.raises(BaseException):
        B.lade(f.adresse, tmp_path / "ziel" / "x.tar.xz", f.sha256, hosts=frozenset({"127.0.0.1"}),
               schemata=("http",), op=B.oeffner(http_erlaubt=True))
    assert _reste(tmp_path) == [], _reste(tmp_path)


def _gesperrt_im_faden(tid: int) -> set:
    """Die gesperrten Signale eines Fadens dieses Prozesses (Zeile «SigBlk» in /proc/self/task/<tid>/status)."""
    for zeile in Path(f"/proc/self/task/{tid}/status").read_text().splitlines():
        if zeile.startswith("SigBlk:"):
            maske = int(zeile.split()[1], 16)
            return {s for s in signal.Signals if maske >> (int(s) - 1) & 1}
    raise AssertionError("keine Zeile SigBlk")


def test_r2_der_weckfaden_empfaengt_keine_abbruchsignale(monkeypatch, tmp_path):
    """Eigener Fund der Bau-Sitzung R2: der Kern stellt ein Signal an den Prozess einem beliebigen Faden zu, der es
    nicht sperrt. Traf es den Weckfaden, kehrte der Hauptfaden aus ``select`` (pip als Kindprozess) nicht zurück und
    der Behandler lief erst, als pip von selbst endete (gemessen: 1 von 12 Läufen, 60 s). Der Weckfaden sperrt
    HUP, INT und TERM; nur der Hauptfaden empfängt sie."""
    gesperrt = {}

    def tun(_h):
        for t in threading.enumerate():
            if t.name == "visbox-wecker":
                gesperrt[t.name] = _gesperrt_im_faden(t.native_id)
        return 0
    _behandler_im_lauf(monkeypatch, tmp_path, tun)
    assert B.main([]) == 0
    assert "visbox-wecker" in gesperrt, "kein Weckfaden im Lauf"
    assert set(ABBRUCH) <= gesperrt["visbox-wecker"], gesperrt


@pytest.mark.parametrize("wdh", range(R2_WDH))
def test_r2_je_ein_hup_int_und_term_waehrend_pip_halten_pip_sofort_an(wdh, server, tmp_path):
    p, marker, _ = _fahre(tmp_path, server, "pip")
    start = time.time()
    try:
        _sende(p, SIGNALE)
        _out, err = _beende(p)
    finally:
        if p.poll() is None:
            p.kill()
    dauer = time.time() - start
    _urteil(p, err, tmp_path, marker)
    assert dauer < 20, f"pip lief nach dem Signal noch {dauer:.0f} s"


def test_r2_der_wecker_haelt_nur_eigene_kindprozesse_an(tmp_path):
    """Der Wecker hält eigene Kindprozesse an, nie einen fremden Prozess (Elternprüfung vor dem Signal)."""
    kind = subprocess.Popen(["sleep", "30"])
    pidf = tmp_path / "enkel.pid"
    subprocess.run(["sh", "-c", f"sleep 30 & echo $! > {pidf}"], check=True)   # Enkel: nicht unser Kind
    fremd = int(pidf.read_text())
    try:
        B._anhalten(fremd, os.getpid())
        B._anhalten(kind.pid, os.getpid())
        assert kind.wait(timeout=10) == -signal.SIGKILL
        time.sleep(0.2)
        zustand = Path(f"/proc/{fremd}/stat").read_text().rsplit(")", 1)[1].split()[0]   # fehlt: angehalten
        assert zustand != "Z", "der fremde Prozess wurde angehalten"
    finally:
        for p_ in (fremd, kind.pid):
            with contextlib.suppress(ProcessLookupError):
                os.kill(p_, signal.SIGKILL)
        kind.wait()


def _lade_mit(monkeypatch, server, tmp_path, *, marke_beim_ende=False, marke_im_umbenennen=False):
    T._heim(monkeypatch, tmp_path)
    (f,) = [d for d in T._dateien(server) if d.schluessel == "blender"]
    ziel = tmp_path / "ziel" / "x.tar.xz"
    op = B.oeffner(http_erlaubt=True)
    if marke_beim_ende:   # die Marke steht, sobald der letzte Block gelesen ist: vor dem Umbenennen
        echt_open = op.open

        def open_(*a, **kw):
            q = echt_open(*a, **kw)
            echt_read = q.read

            def read(n=-1):
                b = echt_read(n)
                if not b:
                    B._MARKE.append(signal.SIGTERM)
                return b
            q.read = read
            return q
        op.open = open_
    if marke_im_umbenennen:   # die Marke kommt während des Umbenennens
        echt_replace = os.replace

        def replace(a, b):
            echt_replace(a, b)
            B._MARKE.append(signal.SIGTERM)
        monkeypatch.setattr(os, "replace", replace)
    try:
        with pytest.raises(B.Abgebrochen):
            B.lade(f.adresse, ziel, f.sha256, hosts=frozenset({"127.0.0.1"}), schemata=("http",), op=op)
    finally:
        B._MARKE.clear()
    return ziel


def test_r2_steht_die_marke_vor_dem_umbenennen_wird_nichts_abgelegt(monkeypatch, server, tmp_path):
    ziel = _lade_mit(monkeypatch, server, tmp_path, marke_beim_ende=True)
    assert not ziel.exists(), "trotz Abbruch vor dem Umbenennen abgelegt"
    assert _reste(tmp_path) == []


def test_r2_kommt_die_marke_im_umbenennen_endet_lade_als_abbruch(monkeypatch, server, tmp_path):
    ziel = _lade_mit(monkeypatch, server, tmp_path, marke_im_umbenennen=True)
    assert ziel.exists() and _reste(tmp_path) == []


def test_r2_nach_der_marke_wird_kein_weiterer_block_gelesen(tmp_path):
    """Sichere Stelle zwischen zwei Blöcken: auch ohne Socket (der Wecker greift dann nicht) liest ``lade`` nach der
    Marke keinen Block mehr."""
    gelesen = []

    class Antwort:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def geturl(self):
            return "http://127.0.0.1/x.tar.xz"

        def fileno(self):
            raise OSError("kein Socket")

        def read(self, _n=-1):
            gelesen.append(1)
            if len(gelesen) == 1:
                B._MARKE.append(signal.SIGINT)   # das Signal kommt mitten im Laden
            return b"x" * 10 if len(gelesen) < 50 else b""

    class Oeffner:
        def open(self, *_a, **_kw):
            return Antwort()
    try:
        with pytest.raises(B.Abgebrochen):
            B.lade("http://127.0.0.1/x.tar.xz", tmp_path / "x.tar.xz", "0" * 64, hosts=frozenset({"127.0.0.1"}),
                   schemata=("http",), op=Oeffner())
    finally:
        B._MARKE.clear()
    assert len(gelesen) == 1, f"nach der Marke weitergelesen: {len(gelesen)} Blöcke"
    assert _reste(tmp_path) == [] and not (tmp_path / "x.tar.xz").exists()


def test_r2_nach_der_marke_startet_kein_weiterer_kindprozess(monkeypatch, tmp_path):
    """Jeder Kindprozess liegt zwischen zwei sicheren Stellen: kommt die Marke während eines Kindprozesses, startet
    danach keiner mehr (nicht noch venv, pip oder die Fassungsprüfung)."""
    T._heim(monkeypatch, tmp_path)
    aufrufe = []

    def ausfuehren(argv, **_kw):
        aufrufe.append(list(argv))
        B._MARKE.append(signal.SIGTERM)   # das Signal kommt, während der erste Kindprozess läuft; er gelingt
        return subprocess.CompletedProcess(argv, 0, "", "")
    monkeypatch.setattr(B, "tabelle_pruefen", lambda _l: None)   # nur die IFC-Umgebung, ohne Netz
    monkeypatch.setattr(B, "GEHOLT", ("ifc",))
    monkeypatch.setattr(B, "MIN_FREI", 0)
    lauf = B.Lauf(ordner=tmp_path / "bausteine", ausfuehren=ausfuehren, python=sys.executable)
    try:
        with pytest.raises(B.Abgebrochen):
            B.holen(lauf)
    finally:
        B._MARKE.clear()
    assert len(aufrufe) == 1, f"nach der Marke weitere Kindprozesse: {aufrufe[1:]}"


def test_r2_wirft_das_geweckte_lesen_ist_es_ein_abbruch_und_kein_fehler_des_bausteins(tmp_path):
    """Bei https endet das vom Wecker geschlossene Lesen mit einem Fehler (TLS-Abbruch), nicht mit einem leeren
    Block: ``lade`` meldet dann den Abbruch, nicht «der Abruf scheiterte»."""
    class Antwort:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def geturl(self):
            return "http://127.0.0.1/x.tar.xz"

        def fileno(self):
            raise OSError("kein Socket")

        def read(self, _n=-1):
            if not B._MARKE:
                B._MARKE.append(signal.SIGHUP)
                return b"x" * 10
            raise ConnectionResetError("vom Wecker geschlossen")

    class Oeffner:
        def open(self, *_a, **_kw):
            return Antwort()
    echt = B._pruefe
    try:
        B._pruefe = lambda: None   # nur der Zweig «Lesen wirft» zählt hier, nicht die Stelle zwischen den Blöcken
        with pytest.raises(B.Abgebrochen):
            B.lade("http://127.0.0.1/x.tar.xz", tmp_path / "x.tar.xz", "0" * 64, hosts=frozenset({"127.0.0.1"}),
                   schemata=("http",), op=Oeffner())
    finally:
        B._pruefe = echt
        B._MARKE.clear()
    assert _reste(tmp_path) == []
