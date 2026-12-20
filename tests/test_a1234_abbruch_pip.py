"""A1234 «Abbruch räumt auf, pip hört nur auf uns» (Folge aus G-A1232 R2, Rest R1 und R2).

**R1** SIGHUP (Terminal zu) am Modulprozess mitten im Abruf liess eine ``.teil``-Datei liegen; INT und
TERM räumten auf. Jetzt behandelt ``aiimaging.bausteine`` HUP, INT und TERM gleich: aufräumen, der Satz
«abgebrochen (Signal)», Ausgang 130.

**R2** pip las trotz ``--isolated`` die Site- und die globale ``pip.conf``. Jetzt baut das Modul die
Umgebung jedes pip-Aufrufs selbst und setzt ``PIP_CONFIG_FILE`` auf ``os.devnull``; das ist der
dokumentierte Weg von pip, keine Konfigurationsdatei zu lesen. Die Argumentliste von pip bleibt, wie sie war.

Die Stellvertreter (langsamer lokaler Server, Heimordner, Tabelle) kommen aus ``test_a1206_bausteine``.
"""
import contextlib
import dataclasses
import hashlib
import http.server
import json
import os
import signal
import socketserver
import subprocess
import sys
import threading
import time
import venv
import zipfile
from pathlib import Path

import pytest
import test_a1206_bausteine as T
from test_a1206_bausteine import _platz, server  # noqa: F401  (Fixtures der Stellvertreter)

from aiimaging import bausteine as B

WURZEL = Path(__file__).resolve().parents[1]
FREMD = "http://127.0.0.1:9/fremder-index"   # Adresse, die nie angefragt werden darf


def _modul_prozess(tmp_path, server, monkeypatch):
    """Startet den Modulprozess gegen den langsamen lokalen Server; wartet, bis er mitten im Abruf ist."""
    heim = T._heim(monkeypatch, tmp_path)
    dateien = T._dateien(server)
    server.halb.add(f"/{T.TOP}.tar.xz")
    konfig = tmp_path / "konfig.json"
    konfig.write_text(json.dumps({"dateien": [list(dataclasses.astuple(d)) for d in dateien]}), encoding="utf-8")
    env = {**os.environ, "HOME": str(heim)}
    env.pop("XDG_DATA_HOME", None)
    p = subprocess.Popen([sys.executable, "-c",
                          "import sys; sys.path[:0] = [sys.argv[1], sys.argv[2]]; "
                          "import test_a1206_bausteine as T; T.fahre(sys.argv[3])",
                          str(WURZEL / "src"), str(Path(__file__).parent), str(konfig)],
                         env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, cwd=tmp_path)
    assert server.angefragt.wait(60), "der Lauf hat nie angefragt"
    time.sleep(0.5)
    assert p.poll() is None, "der Modulprozess lief schon zu Ende, die Probe misst nichts"
    return p, heim, dateien


# ------------------------------------------------------------------------------ Satz 1: R1
@pytest.mark.parametrize("signal_", [signal.SIGHUP, signal.SIGINT, signal.SIGTERM], ids=["HUP", "INT", "TERM"])
def test_satz1_jedes_abbruchsignal_mitten_im_abruf_ergibt_130_den_satz_und_keine_halbe_datei(
        signal_, server, tmp_path, monkeypatch):
    p, heim, dateien = _modul_prozess(tmp_path, server, monkeypatch)
    try:
        p.send_signal(signal_)
        out, err = p.communicate(timeout=60)
    finally:
        if p.poll() is None:
            p.kill()
    assert p.returncode == 130, (p.returncode, out[-300:], err[-300:])
    assert "abgebrochen (Signal)" in err, err[-400:]
    T._kein_rest(heim)
    teile = [q for q in heim.rglob("*") if q.name.endswith(".teil")]
    assert teile == [], f"liegen gebliebene .teil-Dateien: {teile}"
    ziel = heim / ".local/share/visbox/bausteine/blender"
    assert not list(ziel.glob(f"{T.TOP}*")) and not list(ziel.glob("blender-5*/*")), "halbe Datei am Ziel"
    # ein neuer Lauf setzt fort (wie nach TERM in A1232)
    server.halb.clear()
    server.frei.set()
    rc, aus, fehler = T._holen(T._lauf(server, dateien=dateien))
    assert rc == 0 and T._nur_baustein(aus, "blender") == "geholt", (aus[-600:], fehler[-600:])


def test_satz1_die_behandlung_stellt_die_alten_signalbehandler_nach_dem_lauf_wieder_her(monkeypatch, tmp_path):
    T._heim(monkeypatch, tmp_path)
    vorher = {s: signal.getsignal(s) for s in (signal.SIGHUP, signal.SIGINT, signal.SIGTERM)}
    monkeypatch.setattr(B, "holen", lambda lauf: 0)
    assert B.main([]) == 0
    nachher = {s: signal.getsignal(s) for s in vorher}
    assert nachher == vorher


# ------------------------------------------------------------------------------ Satz 2: R2
class _Aufruf:
    """Stellvertreter für ``subprocess.run`` aus ``test_a1206_bausteine``, hält die Umgebung jedes Aufrufs fest."""

    def __init__(self):
        self.innen = T._Ausfuehren()
        self.umgebungen: list[tuple[list[str], dict]] = []

    def __call__(self, argv, **kw):
        self.umgebungen.append((list(argv), dict(kw.get("env") or {"<keine Umgebung>": ""})))
        return self.innen(argv, **kw)


def _pip_aufrufe(rest):
    return [(a, e) for a, e in rest if "pip" in a]


def _ifc_lauf(server, tmp_path, ausfuehren):
    py = tmp_path / "bausteine" / "ifc-venv" / "bin" / "python"   # vorhanden: auch «pip --version» läuft
    py.parent.mkdir(parents=True, exist_ok=True)
    py.write_text("#!/bin/sh\n")
    py.chmod(0o755)
    return T._lauf(server, ausfuehren=ausfuehren, ordner=tmp_path / "bausteine")


def _fremde_pip_welt(heim: Path, monkeypatch) -> None:
    """Eine Benutzer-pip.conf im Heimordner und fremde PIP_*-Einstellungen aussen: nichts davon darf ankommen."""
    conf = heim / ".config" / "pip"
    conf.mkdir(parents=True, exist_ok=True)
    (conf / "pip.conf").write_text(f"[global]\nindex-url = {FREMD}/u\nextra-index-url = {FREMD}/x\n"
                                   f"trusted-host = 127.0.0.1\n", encoding="utf-8")
    monkeypatch.setenv("PIP_CONFIG_FILE", "/nicht/unsere/pip.conf")
    monkeypatch.setenv("PIP_INDEX_URL", FREMD + "/e")
    monkeypatch.setenv("PIP_EXTRA_INDEX_URL", FREMD + "/e2")
    monkeypatch.setenv("PIP_TRUSTED_HOST", "fremd.example")


def test_satz2_jeder_pip_aufruf_traegt_pip_config_file_gleich_devnull_in_einer_selbst_gebauten_umgebung(
        server, tmp_path, monkeypatch):
    heim = T._heim(monkeypatch, tmp_path)
    _fremde_pip_welt(heim, monkeypatch)
    a = _Aufruf()
    B.hole_ifc(_ifc_lauf(server, tmp_path, a))
    pips = _pip_aufrufe(a.umgebungen)
    assert len(pips) >= 2, [x[0] for x in a.umgebungen]   # «pip --version» und «pip install»
    assert any("install" in x[0] for x in pips)
    for argv, env in pips:
        assert env.get("PIP_CONFIG_FILE") == os.devnull, (argv, env)
        fremd = {k: v for k, v in env.items() if k.startswith("PIP_") and k != "PIP_CONFIG_FILE"}
        assert fremd == {}, (argv, fremd)
        assert "PYTHONPATH" not in env and "VIRTUAL_ENV" not in env, env
        assert all(FREMD not in v and "fremd.example" not in v for v in env.values()), env


def test_satz2_die_umgebung_ist_mit_und_ohne_fremde_dateien_und_einstellungen_gleich(server, tmp_path, monkeypatch):
    heim = T._heim(monkeypatch, tmp_path, "heim-leer")
    monkeypatch.delenv("PIP_CONFIG_FILE", raising=False)
    leer = _Aufruf()
    B.hole_ifc(_ifc_lauf(server, tmp_path / "a", leer))
    heim2 = T._heim(monkeypatch, tmp_path, "heim-leer")   # dasselbe HOME, damit nur die fremde Welt abweicht
    _fremde_pip_welt(heim2, monkeypatch)
    voll = _Aufruf()
    B.hole_ifc(_ifc_lauf(server, tmp_path / "b", voll))
    assert heim == heim2
    ohne = [(a, e) for a, e in _pip_aufrufe(leer.umgebungen)]
    mit = [(a, e) for a, e in _pip_aufrufe(voll.umgebungen)]
    assert [e for _a, e in ohne] == [e for _a, e in mit]
    assert ohne and all(e["PIP_CONFIG_FILE"] == os.devnull for _a, e in mit)


def test_satz2_die_argumentliste_von_pip_bleibt_wie_sie_ist(server, tmp_path, monkeypatch):
    T._heim(monkeypatch, tmp_path)
    a = _Aufruf()
    B.hole_ifc(_ifc_lauf(server, tmp_path, a))
    inst = [x for x, _e in _pip_aufrufe(a.umgebungen) if "install" in x][0]
    assert inst[1:] == ["-I", "-m", "pip", "install", "--isolated", "--no-input", "--disable-pip-version-check",
                        "--require-hashes", "--only-binary=:all:", "--index-url", B.PIP_INDEX, "-r", inst[-1]]
    assert inst[-1].endswith("anforderungen-ifc.txt")


class _Index:
    """Ein lokaler Paketindex (PEP 503) mit einem winzigen Rad «visboxprobe»; ``log`` hält jede Anfrage fest."""

    def __init__(self, rad: Path):
        aussen = self
        self.log: list[str] = []
        daten = rad.read_bytes()
        sha = hashlib.sha256(daten).hexdigest()

        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802
                aussen.log.append(self.path)
                if self.path.rstrip("/") == "/simple/visboxprobe":
                    k = (f'<html><body><a href="/dateien/{rad.name}#sha256={sha}">{rad.name}</a></body></html>'
                         ).encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html")
                elif self.path.startswith("/dateien/"):
                    k = daten
                    self.send_response(200)
                else:
                    k = b""
                    self.send_response(404)
                self.send_header("Content-Length", str(len(k)))
                self.end_headers()
                self.wfile.write(k)

            def log_message(self, *a):  # noqa: D401
                pass

        socketserver.ThreadingTCPServer.allow_reuse_address = True
        self.srv = socketserver.ThreadingTCPServer(("127.0.0.1", 0), H)
        self.srv.daemon_threads = True
        self.port = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def url(self, pfad: str = "") -> str:
        return f"http://127.0.0.1:{self.port}{pfad}"

    def stop(self):
        self.srv.shutdown()
        self.srv.server_close()


def _rad(ordner: Path) -> Path:
    rad = ordner / "visboxprobe-1.0-py3-none-any.whl"
    with zipfile.ZipFile(rad, "w") as z:
        z.writestr("visboxprobe/__init__.py", "")
        z.writestr("visboxprobe-1.0.dist-info/METADATA", "Metadata-Version: 2.1\nName: visboxprobe\nVersion: 1.0\n")
        z.writestr("visboxprobe-1.0.dist-info/WHEEL", "Wheel-Version: 1.0\nGenerator: probe\nRoot-Is-Purelib: true\n"
                   "Tag: py3-none-any\n")
        z.writestr("visboxprobe-1.0.dist-info/RECORD", "")
    return rad


def _modul_umgebung() -> dict:
    """Die Umgebung, die das Modul für pip baut (am alten Stand: die saubere Umgebung ohne Zusatz)."""
    return getattr(B, "pip_umgebung", B._sauber_env)()


@pytest.fixture(scope="module")
def pip_venv(tmp_path_factory):
    """Ein echtes venv mit pip (A1239 B4): ``sys.prefix`` dieses Interpreters ist der Ort der Site-``pip.conf``."""
    ordner = tmp_path_factory.mktemp("venv") / "v"
    venv.create(ordner, with_pip=True)
    return ordner / "bin" / "python"


def _pip_trocken(env: dict, index: str, python=None) -> subprocess.CompletedProcess:
    """Ein echter pip-Lauf mit ``--dry-run`` gegen den lokalen Index, in der übergebenen Umgebung.

    Ohne ``--isolated``: so liest pip die Dateien, die das Modul abstellen muss (Benutzer-pip.conf)."""
    return subprocess.run([str(python or sys.executable), "-I", "-m", "pip", "install", "--dry-run", "--no-deps", "--no-input",
                           "--disable-pip-version-check", "--index-url", index, "visboxprobe"],
                          capture_output=True, text=True, env=env, timeout=180)


def test_satz2_echter_pip_lauf_mit_dry_run_liest_die_konfigurationsdatei_nicht(pip_venv, tmp_path, monkeypatch):
    heim = T._heim(monkeypatch, tmp_path)
    gut = _Index(_rad(tmp_path))
    fremd = _Index(_rad(tmp_path))      # der «fremde» Index aus der Benutzerdatei: darf nie angefragt werden
    fremd_site = _Index(_rad(tmp_path))  # der «fremde» Index aus der Site-Datei des venv (A1239 B4)
    site = Path(subprocess.run([str(pip_venv), "-I", "-c", "import sys; print(sys.prefix)"], capture_output=True,
                               text=True, check=True).stdout.strip()) / "pip.conf"
    assert not site.exists(), f"{site} besteht schon, nicht überschreiben"
    try:
        conf = heim / ".config" / "pip"
        conf.mkdir(parents=True)
        benutzer = conf / "pip.conf"
        benutzer_text = f"[global]\nextra-index-url = {fremd.url('/simple')}\ntrusted-host = 127.0.0.1\n"
        site_text = f"[global]\nextra-index-url = {fremd_site.url('/simple')}\ntrusted-host = 127.0.0.1\n"
        # Kontrolle je Ort (die Site-Datei übertrumpft die Benutzerdatei beim selben Schlüssel, darum einzeln):
        # ohne die Einstellung des Moduls liest pip jede der beiden Dateien und fragt den fremden Index an
        kontrolle = {k: v for k, v in _modul_umgebung().items() if k != "PIP_CONFIG_FILE"}
        benutzer.write_text(benutzer_text, encoding="utf-8")
        r0 = _pip_trocken(kontrolle, gut.url("/simple"), pip_venv)
        assert fremd.log, ("die Kontrolle misst nichts: pip hat die Benutzerdatei nicht gelesen", r0.stderr[-400:])
        benutzer.unlink()
        site.write_text(site_text, encoding="utf-8")
        r1 = _pip_trocken(kontrolle, gut.url("/simple"), pip_venv)
        assert fremd_site.log, ("die Kontrolle misst nichts: pip hat die Site-Datei des venv nicht gelesen",
                                r1.stderr[-400:])
        benutzer.write_text(benutzer_text, encoding="utf-8")   # jetzt liegen beide Dateien
        fremd.log.clear()
        fremd_site.log.clear()
        # die Umgebung des Moduls
        r = _pip_trocken(_modul_umgebung(), gut.url("/simple"), pip_venv)
        assert r.returncode == 0, (r.stdout[-300:], r.stderr[-600:])
        assert "visboxprobe" in (r.stdout + r.stderr)
        assert any("/simple/visboxprobe" in x for x in gut.log), gut.log
        assert fremd.log == [], f"pip hat die Konfigurationsdatei gelesen und den fremden Index angefragt: {fremd.log}"
        assert fremd_site.log == [], f"pip hat die Site-Datei des venv gelesen: {fremd_site.log}"
    finally:
        site.unlink(missing_ok=True)
        gut.stop()
        fremd.stop()
        fremd_site.stop()


def test_satz2_die_umgebung_des_moduls_entsteht_im_modul_und_nicht_aus_der_aussenwelt(monkeypatch, tmp_path):
    T._heim(monkeypatch, tmp_path)
    monkeypatch.setenv("PIP_CONFIG_FILE", "/nicht/unsere/pip.conf")
    monkeypatch.setenv("PIP_NO_INDEX", "1")
    monkeypatch.setenv("PYTHONPATH", "/fremd")
    e = B.pip_umgebung()
    assert e["PIP_CONFIG_FILE"] == os.devnull
    assert not [k for k in e if k.startswith("PIP_") and k != "PIP_CONFIG_FILE"]
    assert "PYTHONPATH" not in e
    e["PIP_CONFIG_FILE"] = "veraendert"
    assert B.pip_umgebung()["PIP_CONFIG_FILE"] == os.devnull, "jede Umgebung ist ein frisches Wörterbuch"
    with contextlib.suppress(KeyError):
        assert os.environ["PIP_CONFIG_FILE"] == "/nicht/unsere/pip.conf"   # die Aussenwelt bleibt unberührt
