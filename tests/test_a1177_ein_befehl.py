"""A1177 «Ein Befehl startet»: ``visbox`` startet Fläche und Abholer mit Vorgaben (V08).

**Der Anlass** (Bestand 12.2026, Mängel M02, M07, M08): Wer Visbox installiert hatte, fand
keinen Befehl. Er musste ``python3 oberflaeche/server.py`` im Checkout kennen, den Abholer als
Dienst-Einheit einrichten und der Fläche ``--auftragsablage`` mitgeben, sonst endete jedes
Bestellen mit 503 «Keine Auftragsablage». Jetzt tippt er ``visbox``.

**Was hier bewiesen wird, und womit.** Alles läuft gegen ein *installiertes* Paket
(``pip install --no-deps`` in eine frische venv unter ``tmp_path``), nicht gegen den Checkout:
Ein Einstieg, der nur im Checkout läuft, hätte die Probe bestanden und den Menschen
enttäuscht. Nur die zwei Proben, die die Fläche im Checkout suchen, laufen mit dem Quellbaum.

Kein Netzverkehr durch den Einstieg selbst (Vision 26): Die Proben fragen nur 127.0.0.1.
"""
from __future__ import annotations

import os
import re
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import time
import tomllib
import urllib.request
from pathlib import Path

import pytest

WURZEL = Path(__file__).resolve().parents[1]
FASSUNG = tomllib.loads((WURZEL / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]


# ---------------------------------------------------------------------------- Handwerk

@pytest.fixture(scope="module", autouse=True)
def _sigint_wird_nicht_an_die_kinder_vererbt():
    """Läuft pytest im Hintergrund einer nicht interaktiven Shell (``cmd &``, ``nohup``), ist SIGINT
    dort auf «ignorieren» gestellt, und jedes Kind erbt das: Strg+C bliebe wirkungslos, und die
    Proben zum Beenden wären rot, ohne dass ``visbox`` etwas falsch macht. Ein Python-Handler wird
    beim Start eines Kindes von selbst auf «Vorgabe» zurückgesetzt, ein «ignorieren» nicht."""
    alt = signal.getsignal(signal.SIGINT)
    if alt == signal.SIG_IGN:
        signal.signal(signal.SIGINT, signal.default_int_handler)
    yield
    signal.signal(signal.SIGINT, alt)


def _saubere_umgebung(daten: Path) -> dict:
    """Eine Umgebung ohne Einstellungen des Entwicklers: nichts darf eine Probe lenken."""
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


def _anschluss_frei(port: int) -> bool:
    with socket.socket() as s:
        try:
            s.bind(("127.0.0.1", port))
        except OSError:
            return False
        return True


def _ohne_pythonpath() -> dict:
    """A1380: mit ``PYTHONPATH=src`` fand die venv ``aiimaging`` im Quellbaum statt in sich, und die Beilage landete
    unter ``src/aiimaging/_beilage/``."""
    return {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}


def _baue_venv(ziel: Path, mit_beilage: bool) -> Path:
    """Frische venv, Visbox mit ``pip install --no-deps`` darin. Gibt den Python-Pfad zurück.

    ``mit_beilage`` legt ``aiimaging/_beilage/`` an, so wie es A1178 im Wheel liefern wird:
    ein Abbild von ``oberflaeche/`` und ``tools/``. Ohne sie ist das Paket «ohne Fläche».
    """
    subprocess.run([sys.executable, "-m", "venv", str(ziel)], check=True)
    python = ziel / ("Scripts" if sys.platform == "win32" else "bin") / "python"
    # Quelle in einen eigenen Ordner kopieren: Das Bauen legt ``build/`` und ``*.egg-info``
    # an, und die gehören nicht in den Checkout.
    q = ziel.parent / (ziel.name + "-quelle")
    q.mkdir()
    # ``_beilage``: ein im Quellbaum liegen gebliebener Ordner (vor A1380) gehört nicht in die venv.
    shutil.copytree(WURZEL / "src", q / "src",
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "_beilage"))
    for datei in ("pyproject.toml", "README.md"):
        shutil.copy2(WURZEL / datei, q / datei)
    r = subprocess.run([str(python), "-m", "pip", "install", "--no-deps", "--quiet",
                        "--disable-pip-version-check", str(q)],
                       capture_output=True, text=True, env=_ohne_pythonpath())
    assert r.returncode == 0, "pip install --no-deps scheiterte:\n" + r.stderr[-1500:]
    if mit_beilage:
        paket = _paketordner(python)
        assert paket.is_relative_to(ziel.resolve()), f"aiimaging kommt nicht aus der venv: {paket}"
        for name in ("oberflaeche", "tools"):
            shutil.copytree(WURZEL / name, paket / "_beilage" / name,
                            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    return python


def _befehl_pfad(python: Path) -> Path:
    return python.parent / ("visbox.exe" if sys.platform == "win32" else "visbox")


@pytest.fixture(scope="module")
def venv_nackt(tmp_path_factory) -> Path:
    """Das installierte Paket ohne Fläche daneben und ohne ``_beilage/``."""
    return _baue_venv(tmp_path_factory.mktemp("nackt") / "v", mit_beilage=False)


@pytest.fixture(scope="module")
def venv_voll(tmp_path_factory) -> Path:
    """Das installierte Paket mit ``_beilage/``, wie A1178 es im Wheel liefert."""
    return _baue_venv(tmp_path_factory.mktemp("voll") / "v", mit_beilage=True)


def _lauf(argv, daten: Path, **kw) -> subprocess.CompletedProcess:
    return subprocess.run([str(a) for a in argv], env=_saubere_umgebung(daten),
                          capture_output=True, text=True, timeout=120, **kw)


# ----------------------------------------------------------------------- Satz 1: Befehl

def test_der_befehl_visbox_und_python_m_aiimaging_nennen_dieselbe_fassung(venv_nackt, tmp_path):
    """``visbox --version`` und ``python -m aiimaging --version`` drucken «Visbox <Fassung>»."""
    soll = f"Visbox {FASSUNG}"
    befehl = _befehl_pfad(venv_nackt)
    assert befehl.exists(), "pip install legte keinen Befehl «visbox» an ([project.scripts])"
    a = _lauf([befehl, "--version"], tmp_path)
    b = _lauf([venv_nackt, "-m", "aiimaging", "--version"], tmp_path)
    assert (a.returncode, a.stdout.strip()) == (0, soll), a.stdout + a.stderr
    assert (b.returncode, b.stdout.strip()) == (0, soll), b.stdout + b.stderr


def test_die_fassung_stimmt_in_paket_und_pyproject():
    sys.path.insert(0, str(WURZEL / "src"))
    try:
        import aiimaging
        assert aiimaging.__version__ == FASSUNG
    finally:
        sys.path.remove(str(WURZEL / "src"))


def test_version_startet_nichts_und_legt_nichts_an(venv_nackt, tmp_path):
    daten = tmp_path / "daten"
    a = _lauf([_befehl_pfad(venv_nackt), "--version"], daten)
    assert a.returncode == 0
    assert not (daten / "visbox").exists(), "--version legte Ordner an"


# ---------------------------------------------------------------------- Satz 2: --trocken

def _trocken(argv, daten: Path) -> subprocess.CompletedProcess:
    """``visbox --trocken`` im Quellbaum (dort liegt die Fläche), über ``python -m``."""
    env = _saubere_umgebung(daten)
    env["PYTHONPATH"] = str(WURZEL / "src")
    return subprocess.run([sys.executable, "-m", "aiimaging", "--trocken", *argv],
                          env=env, capture_output=True, text=True, timeout=60)


def _zeilen_mit(text: str, *teile: str) -> list[str]:
    return [z for z in text.splitlines() if all(t in z for t in teile)]


def test_trocken_nennt_zwei_befehle_mit_derselben_ablage(tmp_path):
    r = _trocken([], tmp_path)
    assert r.returncode == 0, r.stdout + r.stderr
    x = tmp_path / "visbox" / "auftraege"
    y = tmp_path / "visbox" / "bilder"
    flaeche = _zeilen_mit(r.stdout, "server.py")
    abholer = _zeilen_mit(r.stdout, "abholen.py")
    assert len(flaeche) == 1 and len(abholer) == 1, r.stdout
    f = shlex.split(flaeche[0].split(":", 1)[1])
    a = shlex.split(abholer[0].split(":", 1)[1])
    assert f[f.index("--auftragsablage") + 1] == str(x)
    assert a[a.index("--store") + 1] == str(x)
    assert a[a.index("--out-wurzel") + 1] == str(y)
    assert f[f.index("--anschluss") + 1] == "8731", "Vorgabe-Anschluss ist 8731 wie heute"
    assert "--fremde-freigabe" not in abholer[0], "freigeben tut der Mensch in der Fläche"
    assert "--adresse" not in flaeche[0], "die Fläche bleibt auf 127.0.0.1 (Vorgabe des Servers)"


def test_trocken_startet_nichts_und_legt_keine_ordner_an(tmp_path):
    r = _trocken([], tmp_path)
    assert r.returncode == 0
    assert not (tmp_path / "visbox").exists()


def test_ohne_abholer_faellt_die_abholer_zeile_weg(tmp_path):
    r = _trocken(["--ohne-abholer"], tmp_path)
    assert r.returncode == 0, r.stdout + r.stderr
    assert _zeilen_mit(r.stdout, "server.py") and not _zeilen_mit(r.stdout, "abholen.py"), r.stdout


def test_ordner_und_anschluss_werden_durchgereicht(tmp_path):
    projekt = tmp_path / "projekt"
    r = _trocken(["--ordner", str(projekt), "--anschluss", "8123"], tmp_path)
    f = shlex.split(_zeilen_mit(r.stdout, "server.py")[0].split(":", 1)[1])
    assert f[f.index("--ordner") + 1] == str(projekt)
    assert f[f.index("--anschluss") + 1] == "8123"


def test_ein_falscher_takt_wird_mit_satz_abgewiesen(tmp_path):
    for schlecht in ("0", "-3", "abc", "nan", "inf", "-inf", ""):
        r = _trocken(["--takt", schlecht], tmp_path)
        assert r.returncode == 2, (schlecht, r.stdout, r.stderr)
        assert "Traceback" not in r.stdout + r.stderr


def test_ein_riesiger_takt_bricht_die_schleife_nicht(monkeypatch):
    """Zeitgrenze: ``--takt 1e30`` darf den Faden nicht mit OverflowError beenden.

    Der Stellvertreter ist ein Kind, das sofort endet; die Schleife wartet dann «praktisch
    ewig» und muss auf Aufforderung trotzdem sofort enden.
    """
    import threading

    from aiimaging import start
    fehler = []
    monkeypatch.setattr(threading, "excepthook", lambda a: fehler.append(a.exc_value))
    schleife = start._Abholschleife([sys.executable, "-c", "pass"], 1e30, dict(os.environ))
    schleife.starte()
    t0 = time.monotonic()
    while time.monotonic() - t0 < 10 and schleife._kind is None:
        time.sleep(0.05)
    time.sleep(0.5)                  # das Kind endet, der Faden geht ins Warten
    assert schleife._faden.is_alive(), f"der Faden endete: {fehler}"
    schleife.beende()
    assert not schleife._faden.is_alive() and not fehler, fehler


def test_takt_steht_im_trocken_lauf(tmp_path):
    r = _trocken(["--takt", "7"], tmp_path)
    assert r.returncode == 0 and re.search(r"alle 7(\.0)? ?s", r.stdout), r.stdout


def test_trocken_mit_umlaut_leerzeichen_und_anfuehrungszeichen_im_datenpfad(tmp_path):
    """Zeichen-Doppelgänger: der Datenpfad trägt ä, Leerzeichen und ein Anführungszeichen."""
    daten = tmp_path / "ä ö 'x' ü"
    r = _trocken([], daten)
    assert r.returncode == 0, r.stdout + r.stderr
    f = shlex.split(_zeilen_mit(r.stdout, "server.py")[0].split(":", 1)[1])
    a = shlex.split(_zeilen_mit(r.stdout, "abholen.py")[0].split(":", 1)[1])
    assert f[f.index("--auftragsablage") + 1] == str(daten / "visbox" / "auftraege")
    assert a[a.index("--store") + 1] == str(daten / "visbox" / "auftraege")


def test_ein_relatives_xdg_data_home_wird_nicht_benutzt(tmp_path):
    """Form-Loch: ``XDG_DATA_HOME=relativ`` gilt nach der Spezifikation nicht (wie bei der Modellwurzel)."""
    env = _saubere_umgebung(tmp_path)
    env["XDG_DATA_HOME"] = "zzrelativ/dort"
    env["PYTHONPATH"] = str(WURZEL / "src")
    r = subprocess.run([sys.executable, "-m", "aiimaging", "--trocken"], env=env, cwd=tmp_path,
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "zzrelativ" not in r.stdout
    assert str(tmp_path / "heim" / ".local" / "share" / "visbox" / "auftraege") in r.stdout


def test_ein_datenordner_der_eine_datei_ist_endet_mit_satz(tmp_path):
    """Form-Loch: ``<daten>/visbox`` ist eine Datei. Zwei, ein Satz, kein Traceback."""
    (tmp_path / "visbox").write_text("keine Ordner", encoding="utf-8")
    env = _saubere_umgebung(tmp_path)
    env["PYTHONPATH"] = str(WURZEL / "src")
    r = subprocess.run([sys.executable, "-m", "aiimaging", "--anschluss", str(_freier_anschluss())],
                       env=env, capture_output=True, text=True, timeout=60)
    assert r.returncode == 2, r.stdout + r.stderr
    assert "Datenordner" in r.stdout and "Traceback" not in r.stdout + r.stderr


@pytest.mark.skipif(not hasattr(os, "geteuid") or os.geteuid() != 0,
                    reason="der Wechsel auf «nobody» braucht root; sonst gilt der eigene Benutzer")
def test_als_nobody_ohne_schreibrecht_endet_visbox_mit_satz(tmp_path):
    """Rechte: ein Datenordner, den der Benutzer nicht beschreiben darf (Lese- und Suchrecht)."""
    daten = tmp_path / "daten"
    daten.mkdir()
    os.chmod(tmp_path, 0o755)
    os.chmod(daten, 0o755)          # root besitzt ihn: «nobody» darf nur lesen
    env = {"PATH": os.environ["PATH"], "XDG_DATA_HOME": str(daten), "HOME": str(daten),
           "PYTHONPATH": str(WURZEL / "src")}

    def _als_nobody():
        os.setgid(65534)
        os.setuid(65534)

    r = subprocess.run([sys.executable, "-m", "aiimaging", "--anschluss", str(_freier_anschluss())],
                       env=env, preexec_fn=_als_nobody, capture_output=True, text=True, timeout=60)
    assert r.returncode == 2, r.stdout + r.stderr
    assert "Schreibrechte" in r.stdout and "Traceback" not in r.stdout + r.stderr
    assert not (daten / "visbox").exists()


@pytest.mark.parametrize("zahl", ["-1", "65536", "99999"])
def test_ein_ungueltiger_anschluss_endet_mit_satz(tmp_path, zahl):
    """Kaputte Eingabe: eine Zahl, die kein Anschluss ist. Zwei, ein Satz, kein Traceback."""
    env = _saubere_umgebung(tmp_path)
    env["PYTHONPATH"] = str(WURZEL / "src")
    r = subprocess.run([sys.executable, "-m", "aiimaging", "--anschluss", zahl], env=env,
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 2, r.stdout + r.stderr
    assert "kein Anschluss" in r.stdout and "Traceback" not in r.stdout + r.stderr
    assert not (tmp_path / "visbox").exists()


def test_eine_zweite_instanz_auf_demselben_anschluss_stoert_die_erste_nicht(venv_voll, tmp_path):
    """Last: zwei ``visbox`` auf einem Anschluss. Die zweite endet, die erste antwortet weiter."""
    port = _freier_anschluss()
    erste = subprocess.Popen([str(_befehl_pfad(venv_voll)), "--anschluss", str(port), "--ohne-abholer"],
                             env=_saubere_umgebung(tmp_path / "a"), stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True)
    try:
        t0 = time.monotonic()
        while time.monotonic() - t0 < 20:
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=2).close()
                break
            except OSError:
                time.sleep(0.2)
        zweite = _lauf([_befehl_pfad(venv_voll), "--anschluss", port, "--ohne-abholer"], tmp_path / "b")
        assert zweite.returncode == 2 and "Traceback" not in zweite.stdout + zweite.stderr, \
            zweite.stdout + zweite.stderr
        assert "Anschluss" in zweite.stdout and "Strg+C" in zweite.stdout, zweite.stdout
        assert not (tmp_path / "b" / "visbox").exists(), "legte Ordner an, obwohl nichts startet"
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5) as a:
            assert a.status == 200
    finally:
        if hasattr(os, "getsid"):
            _raeume_auf(erste.pid)
        else:
            erste.kill()


# ------------------------------------------------------------- Satz 3: echter Start, Ende

def _sitzung_pids(sitzung: int) -> list[int]:
    """Alle Prozesse der Sitzung ``sitzung`` (``start_new_session=True`` der Probe: die Kennung ist
    die Prozesskennung von ``visbox``). Die Kinder von ``visbox`` laufen in eigenen Prozessgruppen
    (Runde 2, Mangel 3), bleiben aber in dieser Sitzung; eine Prüfung nur der Gruppe von ``visbox``
    sähe sie nicht mehr. Zombies zählen nicht (sie leben nicht, sie sind nur nicht abgeholt)."""
    ausgabe = subprocess.run(["ps", "-A", "-o", "pid=,stat="], capture_output=True, text=True).stdout
    treffer = []
    for zeile in ausgabe.splitlines():
        teile = zeile.split()
        if len(teile) < 2 or teile[1].startswith("Z"):
            continue
        try:
            if os.getsid(int(teile[0])) == sitzung:
                treffer.append(int(teile[0]))
        except (ProcessLookupError, PermissionError, ValueError):
            continue
    return treffer


def _kinder_leben(sitzung: int) -> bool:
    return bool(_sitzung_pids(sitzung))


def _raeume_auf(sitzung: int) -> None:
    """Nur für das Aufräumen einer fehlgeschlagenen Probe: alles der Sitzung hart beenden."""
    for pid in _sitzung_pids(sitzung):
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass


@pytest.mark.skipif(sys.platform == "win32", reason="Prozessgruppen und SIGINT gibt es dort so nicht")
def test_echter_start_antwortet_und_strg_c_beendet_alles(venv_voll, tmp_path):
    port = _freier_anschluss()
    daten = tmp_path / "daten"
    t0 = time.monotonic()
    p = subprocess.Popen([str(_befehl_pfad(venv_voll)), "--anschluss", str(port), "--takt", "5"],
                         env=_saubere_umgebung(daten), stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, text=True, start_new_session=True)
    gruppe = p.pid          # eigene Sitzung: die Gruppe sind genau visbox und seine Kinder
    try:
        status, seite, dauer = None, "", None
        while time.monotonic() - t0 < 20:
            if p.poll() is not None:
                break
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=2) as a:
                    status, seite = a.status, a.read().decode("utf-8", "replace")
                    dauer = time.monotonic() - t0
                    break
            except OSError:
                time.sleep(0.2)
        assert status == 200, f"GET / lieferte {status} nach {time.monotonic() - t0:.1f} s"
        assert "Visbox" in seite
        print(f"MESSUNG: Start bis GET / = 200: {dauer:.2f} s")
        assert (daten / "visbox" / "auftraege").is_dir(), "Ablage der Aufträge nicht angelegt"
        assert (daten / "visbox" / "bilder").is_dir(), "Ablage der Bilder nicht angelegt"
        assert _kinder_leben(gruppe)
    finally:
        if p.poll() is None:
            p.send_signal(signal.SIGINT)
    t1 = time.monotonic()
    while time.monotonic() - t1 < 10 and (p.poll() is None or _kinder_leben(gruppe)):
        time.sleep(0.2)
    leben = _kinder_leben(gruppe)
    if p.poll() is None:
        _raeume_auf(gruppe)
    if leben:
        _raeume_auf(gruppe)
    ausgabe = p.stdout.read() if p.stdout else ""
    assert p.poll() is not None, "visbox endete nicht nach SIGINT\n" + ausgabe[-800:]
    assert not leben, "Fläche oder Abholer leben nach SIGINT weiter\n" + ausgabe[-800:]
    assert "Traceback" not in ausgabe, ausgabe[-1500:]


_LANGSAMER_ABHOLER = (
    "import pathlib, sys, time\n"
    "pathlib.Path(sys.argv[sys.argv.index('--store') + 1], 'abholer.da').write_text('da')\n"
    "time.sleep(300)\n")


def _paketordner(python: Path) -> Path:
    """Der Paketordner in der venv, nie der des Quellbaums (A1380)."""
    return Path(subprocess.run([str(python), "-c", "import aiimaging;print(aiimaging.__file__)"],
                               capture_output=True, text=True, check=True,
                               env=_ohne_pythonpath()).stdout.strip()).resolve().parent


@pytest.mark.skipif(sys.platform == "win32", reason="Prozessgruppen und Signale gibt es dort so nicht")
@pytest.mark.parametrize("signal_", [signal.SIGINT, signal.SIGTERM], ids=["SIGINT", "SIGTERM"])
def test_ein_laufender_abholer_bleibt_nach_dem_signal_nicht_verwaist(venv_voll, tmp_path, signal_):
    """Der Abholer rechnet gerade (Stellvertreter, der schläft), da kommt das Signal.

    Strg+C schickt der Terminal an die ganze Gruppe; ein Dienst-Manager oder ``kill`` trifft nur
    den Befehl ``visbox``. Dann darf kein Kind übrig bleiben, auch kein rechnendes.
    """
    abholen = _paketordner(venv_voll) / "_beilage" / "tools" / "abholen.py"
    echt = abholen.read_text(encoding="utf-8")
    abholen.write_text(_LANGSAMER_ABHOLER, encoding="utf-8")   # nur die Kopie dieser venv
    port = _freier_anschluss()
    daten = tmp_path / "daten"
    p = subprocess.Popen([str(_befehl_pfad(venv_voll)), "--anschluss", str(port)],
                         env=_saubere_umgebung(daten), stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
    gruppe = p.pid
    try:
        marke = daten / "visbox" / "auftraege" / "abholer.da"
        t0 = time.monotonic()
        while time.monotonic() - t0 < 20 and not marke.exists():
            time.sleep(0.1)
        assert marke.exists(), "der Abholer wurde nicht gestartet"
        assert _kinder_leben(gruppe)
        p.send_signal(signal_)
        t1 = time.monotonic()
        while time.monotonic() - t1 < 10 and (p.poll() is None or _kinder_leben(gruppe)):
            time.sleep(0.2)
        assert p.poll() is not None, "visbox endete nicht"
        assert not _kinder_leben(gruppe), "ein Kind (Fläche oder rechnender Abholer) lebt weiter"
    finally:
        abholen.write_text(echt, encoding="utf-8")
        if _kinder_leben(gruppe):
            _raeume_auf(gruppe)


@pytest.mark.skipif(sys.platform == "win32", reason="Prozessgruppen gibt es dort so nicht")
def test_endet_die_flaeche_von_selbst_endet_auch_der_abholer(venv_voll, tmp_path):
    """Belegter Anschluss: die Fläche endet mit 2, und der Abholer bleibt nicht verwaist."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen(1)
        port = s.getsockname()[1]
        p = subprocess.Popen([str(_befehl_pfad(venv_voll)), "--anschluss", str(port)],
                             env=_saubere_umgebung(tmp_path / "d"), stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, text=True, start_new_session=True)
        try:
            ausgabe, _ = p.communicate(timeout=30)
        except subprocess.TimeoutExpired:
            _raeume_auf(p.pid)
            raise
    t1 = time.monotonic()
    while time.monotonic() - t1 < 10 and _kinder_leben(p.pid):
        time.sleep(0.2)
    leben = _kinder_leben(p.pid)
    if leben:
        _raeume_auf(p.pid)
    assert p.returncode != 0, ausgabe[-800:]
    assert not leben, "der Abholer lebt nach dem Ende der Fläche weiter"


# --------------------------------------------------------------------- Satz 4: Selbsttest

def test_selbsttest_endet_mit_null_und_nennt_jeden_baustein(venv_nackt, tmp_path):
    """Ohne GPU, Blender und Ollama: 0, eine Zeile je Baustein, der Modellordner, kein Server."""
    r = _lauf([_befehl_pfad(venv_nackt), "--selbsttest"], tmp_path)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "Traceback" not in r.stdout + r.stderr
    for baustein in ("Blender", "Grafikkarte", "Assistent", "Himmelsbilder"):
        zeilen = _zeilen_mit(r.stdout, baustein)
        assert len(zeilen) == 1, (baustein, r.stdout)
        assert re.search(r"\b(da|fehlt)\b", zeilen[0]), zeilen[0]
    assert len(_zeilen_mit(r.stdout, "Modellordner")) == 1, r.stdout
    assert _anschluss_frei(8731), "der Selbsttest lauscht an einem Anschluss"
    assert not (tmp_path / "visbox" / "auftraege").exists(), "der Selbsttest legt Ordner an"


def test_selbsttest_startet_keinen_prozess_und_bindet_keinen_anschluss(monkeypatch, capsys, tmp_path):
    """Im eigenen Prozess belegt: weder ein Kind (Fläche, Abholer) noch ein Anschluss.

    Die Probe darüber sieht nur, dass 8731 *danach* frei ist; ein Server, der mit dem Prozess
    endet, entginge ihr. Hier wird jeder Versuch gezählt.
    """
    from types import SimpleNamespace

    from aiimaging import start
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))

    def verboten(*_a, **_k):
        raise AssertionError("der Selbsttest darf nichts starten und nichts binden")

    monkeypatch.setattr(start, "subprocess", SimpleNamespace(Popen=verboten,
                                                             TimeoutExpired=subprocess.TimeoutExpired))
    monkeypatch.setattr(start, "socket", SimpleNamespace(socket=verboten))
    assert start.main(["--selbsttest"]) == 0
    assert "Blender" in capsys.readouterr().out


def test_selbsttest_mit_leerem_pfad_bleibt_ruhig(venv_nackt, tmp_path):
    """Kein Blender im Suchpfad (nur der Ordner des Python): der Baustein heisst «fehlt»."""
    env = _saubere_umgebung(tmp_path)
    env["PATH"] = str(venv_nackt.parent)
    r = subprocess.run([str(_befehl_pfad(venv_nackt)), "--selbsttest"], env=env,
                       capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stdout + r.stderr
    assert re.search(r"Blender.*\bfehlt\b", r.stdout), r.stdout


def test_selbsttest_faengt_einen_fehler_in_heimstand_ab(tmp_path):
    """Wirft ``heimstand.heimstand()``, bleibt der Ausgang 0 und es steht ein Satz da."""
    code = (
        "import sys; sys.path.insert(0, %r)\n"
        "from aiimaging import heimstand, start\n"
        "def kaputt(**kw): raise RuntimeError('absichtlich')\n"
        "heimstand.heimstand = kaputt\n"
        "sys.exit(start.main(['--selbsttest']))\n" % str(WURZEL / "src"))
    r = subprocess.run([sys.executable, "-c", code], env=_saubere_umgebung(tmp_path),
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "Traceback" not in r.stdout + r.stderr
    assert "Selbsttest" in r.stdout


# --------------------------------------------------------------- Satz 5: Fläche fehlt

def test_fehlt_die_flaeche_endet_visbox_mit_zwei_und_einem_satz(venv_nackt, tmp_path):
    port = _freier_anschluss()
    r = _lauf([_befehl_pfad(venv_nackt), "--anschluss", port], tmp_path)
    ausgabe = r.stdout + r.stderr
    assert r.returncode == 2, ausgabe
    assert "Traceback" not in ausgabe, ausgabe
    assert "Fläche" in ausgabe and ("pip install" in ausgabe or "python3 oberflaeche" in ausgabe), \
        "der Satz nennt weder die Fläche noch den nächsten Schritt: " + ausgabe
    assert not (tmp_path / "visbox" / "auftraege").exists(), "legte Ordner an, obwohl nichts startet"


def test_fehlt_nur_der_abholer_hilft_der_satz_mit_ohne_abholer(venv_voll, tmp_path):
    """Fläche da, Abholer nicht auffindbar: 2, ein Satz, und ``--ohne-abholer`` wird genannt."""
    voll = _paketordner(venv_voll)
    weg = voll / "_beilage" / "tools" / "abholen.py"
    versteckt = weg.with_name("abholen.py.versteckt")
    weg.rename(versteckt)       # nur die Kopie in der venv dieser Probe, nie ein Repo-Stück
    try:
        r = _lauf([_befehl_pfad(venv_voll), "--anschluss", _freier_anschluss()], tmp_path)
    finally:
        versteckt.rename(weg)
    ausgabe = r.stdout + r.stderr
    assert r.returncode == 2, ausgabe
    assert "Abholer" in ausgabe and "--ohne-abholer" in ausgabe and "Traceback" not in ausgabe, ausgabe


def test_der_einstieg_importiert_die_flaeche_nie():
    """Regel 4 bleibt gewahrt: ``start.py`` startet die Fläche als Prozess, es bindet sie nicht ein.

    Der Wächter ``test_oberflaeche.py`` prüft das als Text; hier steht die Absicht an der
    Syntax: kein ``import`` und kein ``from … import`` nennt ``server`` oder die Fläche.
    """
    import ast
    baum = ast.parse((WURZEL / "src" / "aiimaging" / "start.py").read_text(encoding="utf-8"))
    for knoten in ast.walk(baum):
        if isinstance(knoten, ast.Import):
            namen = [n.name for n in knoten.names]
        elif isinstance(knoten, ast.ImportFrom):
            namen = [knoten.module or ""] + [n.name for n in knoten.names]
        else:
            continue
        for name in namen:
            assert name.split(".")[0] not in ("server", "oberflaeche", "abholen"), name
            assert not name.startswith("tools"), name


# ------------------------------------------------------------ Satz 6: was gleich bleibt

def test_dependencies_bleiben_leer_und_der_befehl_steht_im_abschnitt():
    p = tomllib.loads((WURZEL / "pyproject.toml").read_text(encoding="utf-8"))
    assert p["project"]["dependencies"] == []
    assert p["project"]["scripts"] == {"visbox": "aiimaging.start:main"}


# ------------------------------------------------------------------ Satz 7: die Texte

def test_readme_nennt_die_befehle_und_behauptet_kein_pypi_paket_mehr():
    text = (WURZEL / "README.md").read_text(encoding="utf-8")
    abschnitt = re.search(r"^## Starten\n(.*?)(?=^## )", text, re.S | re.M)
    assert abschnitt, "das README hat keinen Abschnitt «Starten»"
    for befehl in ("visbox", "visbox --selbsttest", "visbox --version"):
        assert re.search(rf"^    {re.escape(befehl)}$", abschnitt.group(1), re.M), befehl
    assert "Auf PyPI: `pip install visbox`" not in text, "das Paket ist nicht auf PyPI"
    assert "pip install ." in text


def test_liesmich_der_flaeche_nennt_visbox_vor_dem_alten_aufruf():
    text = (WURZEL / "oberflaeche" / "LIESMICH.md").read_text(encoding="utf-8")
    starten = text.split("## Starten", 1)[1].split("\n## ", 1)[0]
    i, k = starten.find("visbox"), starten.find("python3 oberflaeche/server.py")
    assert 0 <= i < k, "«visbox» muss vor dem alten Aufruf stehen, und der alte bleibt für Entwickler"


# ============================================================== Runde 2 (Gegenlesen G-A1177)
# Mangel 1: Neustart nach einem Browserbesuch. Mangel 2: der Rat der Fehlsätze. Mangel 3: eigene
# Prozessgruppe der Kinder.

def _warte_auf_antwort(port: int, frist_s: float = 20.0) -> bool:
    t0 = time.monotonic()
    while time.monotonic() - t0 < frist_s:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=2) as a:
                return a.status == 200
        except OSError:
            time.sleep(0.2)
    return False


def _warte_auf_ende(p: subprocess.Popen, sitzung: int, frist_s: float = 15.0) -> None:
    t0 = time.monotonic()
    while time.monotonic() - t0 < frist_s and (p.poll() is None or _kinder_leben(sitzung)):
        time.sleep(0.2)


@pytest.mark.skipif(sys.platform == "win32", reason="Prozessgruppen und SIGINT gibt es dort so nicht")
def test_neustart_gleich_nach_anfragen_und_strg_c_startet_ohne_nicht_frei(venv_voll, tmp_path):
    """Mangel 1: Nach Anfragen stehen die Verbindungen rund 60 s in TIME_WAIT (der Server schliesst
    zuerst). Ein sofortiger Neustart muss trotzdem starten, wie ihn der Server selbst starten kann."""
    port = _freier_anschluss()
    daten = tmp_path / "daten"
    argv = [str(_befehl_pfad(venv_voll)), "--anschluss", str(port), "--ohne-abholer"]
    erste = subprocess.Popen(argv, env=_saubere_umgebung(daten), stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True)
    zweite = None
    try:
        assert _warte_auf_antwort(port), "die erste Fläche antwortet nicht"
        for _ in range(3):                      # mehrere Anfragen, wie ein Browserbesuch
            # Roher Socket, der erst nach dem Ende der Antwort schliesst: So schliesst der Server
            # zuerst, und TIME_WAIT steht bei ihm (urllib kann zuerst schliessen und es verstecken).
            with socket.create_connection(("127.0.0.1", port), timeout=5) as s:
                s.sendall(b"GET / HTTP/1.0\r\nHost: 127.0.0.1\r\n\r\n")
                antwort = b""
                while (stueck := s.recv(65536)):
                    antwort += stueck
            assert antwort.startswith(b"HTTP/1.") and b" 200 " in antwort.split(b"\r\n", 1)[0], antwort[:80]
        erste.send_signal(signal.SIGINT)
        _warte_auf_ende(erste, erste.pid)
        assert erste.poll() is not None and not _kinder_leben(erste.pid), "die erste Fläche endete nicht"
        zweite = subprocess.Popen(argv, env=_saubere_umgebung(daten), stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, text=True, start_new_session=True)
        assert _warte_auf_antwort(port), \
            "Neustart antwortet nicht; Ausgabe: " + (zweite.stdout.read() if zweite.poll() is not None else "(läuft)")
    finally:
        for p in (erste, zweite):
            if p is not None:
                if p.poll() is None:
                    p.send_signal(signal.SIGINT)
                _warte_auf_ende(p, p.pid, 10)
                _raeume_auf(p.pid)
    ausgabe = zweite.stdout.read() if zweite.stdout else ""
    assert "nicht frei" not in ausgabe, ausgabe
    assert zweite.returncode == 0, f"Ausgang {zweite.returncode}\n{ausgabe}"


def test_die_vorpruefung_bindet_wie_der_server_und_ein_wartender_anschluss_gilt_als_frei():
    """Mangel 1, ohne Prozess: Verbindung, die der Server zuerst schloss (TIME_WAIT), und gleich
    danach fragt die Vorprüfung. Ein wirklich belegter Anschluss bleibt «nicht frei»."""
    from aiimaging import start
    with socket.socket() as lauscher:
        lauscher.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        lauscher.bind(("127.0.0.1", 0))
        lauscher.listen(1)
        port = lauscher.getsockname()[1]
        kunde = socket.create_connection(("127.0.0.1", port))
        verbindung, _ = lauscher.accept()
        verbindung.close()                      # der Server schliesst zuerst: TIME_WAIT bei ihm
        kunde.close()
        assert start._anschluss_satz(port) is not None, "der Anschluss lauscht noch und gilt als frei"
    assert start._anschluss_satz(port) is None, \
        "ein Anschluss in TIME_WAIT ohne Lauscher ist frei (der Server bindet mit SO_REUSEADDR)"


def test_beide_nicht_gefunden_saetze_raten_zu_pip_install_e(venv_nackt, venv_voll, tmp_path):
    """Mangel 2: «pip install .» erzeugt genau den Zustand «ohne Fläche»; nur «pip install -e .» trägt."""
    ohne_flaeche = _lauf([_befehl_pfad(venv_nackt), "--anschluss", _freier_anschluss()], tmp_path / "a")
    paket = _paketordner(venv_voll)
    weg = paket / "_beilage" / "tools" / "abholen.py"
    versteckt = weg.with_name("abholen.py.versteckt")
    weg.rename(versteckt)
    try:
        ohne_abholer = _lauf([_befehl_pfad(venv_voll), "--anschluss", _freier_anschluss()], tmp_path / "b")
    finally:
        versteckt.rename(weg)
    for r in (ohne_flaeche, ohne_abholer):
        ausgabe = r.stdout + r.stderr
        assert r.returncode == 2 and "Traceback" not in ausgabe, ausgabe
        assert "pip install -e ." in ausgabe, "der Satz nennt «pip install -e .» nicht: " + ausgabe
        assert not re.search(r"pip install (?!-e )\.", ausgabe.replace("pip \ninstall", "pip install")), \
            "der Satz rät noch zu «pip install .»: " + ausgabe


_STELLVERTRETER_MIT_ENKEL = (
    "import os, pathlib, subprocess, sys, time\n"
    "d = pathlib.Path(sys.argv[sys.argv.index('--store') + 1])\n"
    "enkel = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(300)'])\n"
    "(d / 'abholer.pgid').write_text(str(os.getpgid(0)))\n"
    "(d / 'enkel.pid').write_text(str(enkel.pid))\n"
    "time.sleep(300)\n")


def _lebt(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    ausgabe = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True).stdout
    return bool(ausgabe.strip()) and not ausgabe.strip().startswith("Z")


@pytest.mark.skipif(sys.platform == "win32", reason="Prozessgruppen und Signale gibt es dort so nicht")
@pytest.mark.parametrize("signal_", [signal.SIGINT, signal.SIGTERM], ids=["Strg+C an die Gruppe", "SIGTERM an visbox"])
def test_die_kinder_laufen_in_eigener_gruppe_und_beenden_nimmt_auch_den_enkel_mit(venv_voll, tmp_path, signal_):
    """Mangel 3: Der Abholer startet selbst ein Kind (Blender). Das Beenden trifft die Gruppe des
    Abholers (killpg): kein Enkel bleibt übrig, und Strg+C (SIGINT an die Vordergrundgruppe, also
    an ``visbox``) erreicht den Abholer nie direkt und erzeugt dort keinen Traceback."""
    abholen = _paketordner(venv_voll) / "_beilage" / "tools" / "abholen.py"
    echt = abholen.read_text(encoding="utf-8")
    abholen.write_text(_STELLVERTRETER_MIT_ENKEL, encoding="utf-8")   # nur die Kopie dieser venv
    port = _freier_anschluss()
    daten = tmp_path / "daten"
    ablage = daten / "visbox" / "auftraege"
    log = tmp_path / "ausgabe.txt"
    p = None
    try:
        with open(log, "w", encoding="utf-8") as aus:
            p = subprocess.Popen([str(_befehl_pfad(venv_voll)), "--anschluss", str(port)],
                                 env=_saubere_umgebung(daten), stdout=aus, stderr=subprocess.STDOUT,
                                 start_new_session=True)
            t0 = time.monotonic()
            while time.monotonic() - t0 < 20 and not (ablage / "enkel.pid").exists():
                time.sleep(0.1)
            assert (ablage / "enkel.pid").exists(), "der Stellvertreter-Abholer startete nicht"
            time.sleep(0.3)
            enkel = int((ablage / "enkel.pid").read_text())
            pgid = int((ablage / "abholer.pgid").read_text())
            assert pgid != p.pid, "der Abholer läuft in der Gruppe von visbox statt in einer eigenen"
            assert _lebt(enkel)
            if signal_ == signal.SIGINT:
                os.killpg(p.pid, signal.SIGINT)     # so trifft Strg+C die Vordergrundgruppe
            else:
                p.send_signal(signal.SIGTERM)
            _warte_auf_ende(p, p.pid)
            leben = _kinder_leben(p.pid)
            enkel_lebt = _lebt(enkel)
    finally:
        abholen.write_text(echt, encoding="utf-8")
        if p is not None:
            _raeume_auf(p.pid)
            try:
                os.kill(enkel, signal.SIGKILL)
            except (OSError, UnboundLocalError):
                pass
    ausgabe = log.read_text(encoding="utf-8", errors="replace")
    assert p.poll() is not None, "visbox endete nicht"
    assert not leben, "ein Kind lebt nach dem Signal weiter\n" + ausgabe[-800:]
    assert not enkel_lebt, "der Enkel des Abholers (Blender-Ersatz) lebt weiter"
    assert "Traceback" not in ausgabe, ausgabe[-1500:]
