"""A1365 · «Rhino-Leser ohne Terminal»: ``visbox --nur-bausteine`` holt den Leser für ``.3dm`` wie die übrigen
Bausteine, nach Anzeige von Quelle, Grösse und Lizenz und nach einem Ja.

Kein Netz ausser 127.0.0.1: ein kleiner Paketindex dort liefert ein nachgestelltes Wheel, installiert wird es vom
echten ``venv`` und vom echten ``pip``. Die Fragen laufen an einem echten Terminal (``pty``).
"""
from __future__ import annotations

import base64
import functools
import hashlib
import http.server
import io
import os
import pickle
import re
import select
import signal
import subprocess
import sys
import threading
import time
import zipfile
from pathlib import Path

import pytest
import test_a1206_bausteine as t

from aiimaging import bausteine as B
from aiimaging import importeur, modellladen, start

server = t.server
_platz = t._platz
SRC = Path(B.__file__).resolve().parents[1]
BEFEHL = "visbox --nur-bausteine"
ENV = "AIIMAGING_3DM_PYTHON"
DREI_DM = Path(__file__).parent / "daten" / "a1209" / "weit_m.3dm"
WHEEL = "rhino3dm-9.2.0-py3-none-any.whl"
CP311 = "600704a2afb84f71c733b6f1247fb09b074c03eee3f438b078218e16b43d839e"
AB_CP312 = "644ee2ef8f10102368432eee8a3590fe074e0a391cc54a237ad1632085a3a1d4"
pytestmark = pytest.mark.skipif(not start._bausteine_holbar(), reason="Bausteine nur unter Linux x86_64")


@pytest.fixture
def heim(tmp_path, monkeypatch) -> Path:
    for n in (ENV, *start.GEHOLTE_BAUSTEINE.values()):
        monkeypatch.delenv(n, raising=False)
    echt = Path.exists
    monkeypatch.setattr(Path, "exists", lambda p, *a, **k: ".venv-3dm" not in p.as_posix() and echt(p, *a, **k))
    return t._heim(monkeypatch, tmp_path)


def _wheel(fassung: str = "9.2.0", inhalt: str = "") -> bytes:
    """Ein gültiges Wheel mit dem Namen des Lesers und fast nichts darin."""
    info = f"rhino3dm-{fassung}.dist-info"
    dateien = {"rhino3dm/__init__.py": f"__version__ = {fassung!r}\n{inhalt}",
               f"{info}/METADATA": f"Metadata-Version: 2.1\nName: rhino3dm\nVersion: {fassung}\n",
               f"{info}/WHEEL": "Wheel-Version: 1.0\nGenerator: probe\nRoot-Is-Purelib: true\nTag: py3-none-any\n"}
    zeilen = [f"{n},sha256={base64.urlsafe_b64encode(hashlib.sha256(d.encode()).digest()).rstrip(b'=').decode()},{len(d)}"
              for n, d in dateien.items()] + [f"{info}/RECORD,,"]
    puffer = io.BytesIO()
    with zipfile.ZipFile(puffer, "w") as z:
        for n, d in {**dateien, f"{info}/RECORD": "\n".join(zeilen) + "\n"}.items():
            z.writestr(n, d)
    return puffer.getvalue()


class _Index(http.server.SimpleHTTPRequestHandler):
    """Ein Paketindex auf 127.0.0.1; ``log`` hält fest, was pip verlangt."""

    def __init__(self, *a, log, **k):
        self.log = log
        super().__init__(*a, **k)

    def log_message(self, _form, *werte):
        self.log.append(str(werte[0]))


@pytest.fixture
def index(tmp_path):
    ordner = tmp_path / "index"
    ordner.mkdir()
    log: list[str] = []
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(_Index, directory=str(ordner), log=log))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    srv.log, srv.ordner = log, ordner
    yield srv
    srv.shutdown()
    srv.server_close()


def _nur_rhino(index, monkeypatch, *, wheel: bytes | None = None, summe: str | None = None, **lauf) -> B.Lauf:
    """Ein Lauf, der nur den Leser holt, mit echtem ``venv`` und ``pip`` vom Paketindex auf 127.0.0.1."""
    wheel = _wheel() if wheel is None else wheel
    seite = index.ordner / "simple" / "rhino3dm"
    seite.mkdir(parents=True, exist_ok=True)
    (seite / "index.html").write_text(f'<!DOCTYPE html><a href="{WHEEL}">{WHEEL}</a>')
    (seite / WHEEL).write_bytes(wheel)
    monkeypatch.setattr(B, "PIP_INDEX", f"http://127.0.0.1:{index.server_address[1]}/simple")
    monkeypatch.setattr(B, "GEHOLT", ("rhino",))
    return B.Lauf(ordner=t._ordner(), dateien=(), rhino_anforderungen=f"rhino3dm==9.2.0 --hash=sha256:{summe or t._sha(wheel)}\n",
                  **lauf)


# ------------------------------------------------------------------------------------- Satz 1: holen
def test_die_tabelle_nennt_den_leser_mit_lizenz_quelle_und_beiden_pruefsummen():
    b = {x.schluessel: x for x in B.BAUSTEINE}["rhino"]
    assert (b.zustand, b.lizenz, b.bezug) == ("geholt", "MIT", "https://pypi.org/project/rhino3dm/9.2.0/")
    assert b.fassung == f"rhino3dm {importeur.LESER_3DM_FASSUNG}", "der Kern prüft dieselbe Fassung"
    assert re.findall(r"^(\S+)", B.RHINO_ANFORDERUNGEN, re.M)[0] == f"rhino3dm=={importeur.LESER_3DM_FASSUNG}"
    assert set(re.findall(r"--hash=sha256:(\w+)", B.RHINO_ANFORDERUNGEN)) == {CP311, AB_CP312}
    assert "://" not in B.RHINO_ANFORDERUNGEN and B.RHINO_GROESSE == 3_885_728


def test_der_uebliche_befehl_richtet_den_leser_ein_und_visbox_findet_ihn(index, heim, monkeypatch):
    rc, aus, fehler = t._holen(_nur_rhino(index, monkeypatch))
    assert rc == 0 and t._bericht(aus)["rhino"][0] == "geholt", aus + fehler
    python = importeur.finde_3dm_python()
    assert python == str(t._ordner() / "3dm-venv" / "bin" / "python")
    r = subprocess.run([python, "-I", "-c", "import rhino3dm; print(rhino3dm.__version__)"], capture_output=True, text=True)
    assert r.stdout.strip() == "9.2.0", r.stderr
    anfragen = len(index.log)
    rc, aus, _ = t._holen(_nur_rhino(index, monkeypatch))
    assert rc == 0 and t._bericht(aus)["rhino"][0] == "vorhanden" and len(index.log) == anfragen


def test_eine_falsche_pruefsumme_wird_abgewiesen(index, heim, monkeypatch):
    rc, aus, fehler = t._holen(_nur_rhino(index, monkeypatch, summe="0" * 64))
    assert rc == 3 and t._bericht(aus)["rhino"][0] == "abgebrochen"
    assert "Rhino-Leser abgebrochen: die Prüfsumme stimmt nicht" in fehler and "Nächster Schritt" in fehler
    assert "sha256" not in fehler and "Traceback" not in fehler, fehler
    assert any(WHEEL in z for z in index.log), "das Wheel wurde geladen, dann abgewiesen"
    assert not list((t._ordner() / "3dm-venv").rglob("rhino3dm*"))


def test_pip_bekommt_nur_feste_argumente_und_die_saubere_umgebung(server, heim, monkeypatch):
    monkeypatch.setenv("PIP_INDEX_URL", "http://127.0.0.1:9/simple")
    gesehen = []
    innen = t._Ausfuehren()

    def ausfuehren(argv, **kw):
        if "install" in argv:
            gesehen.append((list(argv), kw["env"], Path(argv[-1]).read_text(encoding="utf-8")))
        return innen(argv, **kw)
    assert t._holen(t._lauf(server, ausfuehren=ausfuehren))[0] == 0
    (_, (argv, env, text)) = gesehen
    assert argv[0] == str(t._ordner() / "3dm-venv" / "bin" / "python")
    assert argv[1:-1] == t.PIP_ARGUMENTE and text == B.RHINO_ANFORDERUNGEN
    assert env == B.pip_umgebung()


@pytest.mark.parametrize("art", ["alte_fassung", "ohne_leser", "laedt_nicht", "python_weg"])
def test_eine_unbrauchbare_umgebung_wird_neu_angelegt(index, heim, monkeypatch, art):
    """Auch, was von Hand nach der alten Anleitung entstand; sonst führte der Satz beim Laden im Kreis."""
    alt = {"alte_fassung": _wheel("8.17.0"), "laedt_nicht": _wheel(inhalt="raise ImportError('kaputt')")}.get(art, _wheel())
    venv = t._ordner() / "3dm-venv"
    subprocess.run([sys.executable, "-I", "-m", "venv", "--without-pip", str(venv)], check=True)
    (bib,) = venv.glob("lib/python*/site-packages")
    if art != "ohne_leser":
        zipfile.ZipFile(io.BytesIO(alt)).extractall(bib)
    if art == "python_weg":
        for p in (venv / "bin").glob("python*"):
            p.unlink()
            p.symlink_to("/nirgends/python")
    rc, aus, fehler = t._holen(_nur_rhino(index, monkeypatch))
    assert rc == 0 and t._bericht(aus)["rhino"][0] == "geholt", aus + fehler


def test_eine_verknuepfung_wird_nie_geleert(index, heim, monkeypatch, tmp_path):
    fremd = tmp_path / "eigene-umgebung"
    fremd.mkdir()
    (fremd / "wichtig.txt").write_text("bleibt")
    t._ordner().mkdir(parents=True)
    (t._ordner() / "3dm-venv").symlink_to(fremd)
    rc, _, fehler = t._holen(_nur_rhino(index, monkeypatch))
    assert rc == 3 and "Verknüpfung" in fehler and (fremd / "wichtig.txt").read_text() == "bleibt", fehler
    assert "Netz und freien Platz" not in fehler


def test_laesst_sich_die_umgebung_nicht_anlegen_nennt_der_satz_auch_die_rechte(index, heim, monkeypatch):
    t._ordner().mkdir(parents=True)
    (t._ordner() / "3dm-venv").write_text("eine Datei")
    rc, _, fehler = t._holen(_nur_rhino(index, monkeypatch))
    assert rc == 3 and "gehört einem anderen Konto" in fehler and "Traceback" not in fehler, fehler


def test_ohne_netz_gibt_es_einen_satz(index, heim, monkeypatch):
    lauf = _nur_rhino(index, monkeypatch)
    monkeypatch.setattr(B, "PIP_INDEX", "http://127.0.0.1:9/simple")
    lauf = B.dataclasses.replace(lauf, ausfuehren=lambda argv, **k: subprocess.run(
        [*argv, "--retries", "0"] if "install" in argv else argv, **k))
    rc, _, fehler = t._holen(lauf)
    assert rc == 3 and "Netz" in fehler and "Traceback" not in fehler, fehler


@pytest.mark.parametrize("fehlschlag", [subprocess.TimeoutExpired("pip", 1), OSError(8, "Exec format error")])
def test_haengt_oder_startet_pip_nicht_gibt_es_einen_satz(index, heim, monkeypatch, fehlschlag):
    def ausfuehren(argv, **k):
        if "install" in argv:
            raise fehlschlag
        return subprocess.run(argv, **k)
    rc, aus, fehler = t._holen(_nur_rhino(index, monkeypatch, ausfuehren=ausfuehren))
    assert rc == 3 and t._bericht(aus)["rhino"][0] == "abgebrochen" and "Nächster Schritt" in fehler


# ------------------------------------------------------------------------------------- Satz 1: Anzeige und Zustimmung
def test_die_anzeige_nennt_je_baustein_groesse_lizenz_und_quelle_vor_dem_ersten_abruf(server, heim, monkeypatch):
    gesehen = []
    echt = B.lade
    monkeypatch.setattr(B, "lade", lambda *a, **k: (gesehen.append(sys.stdout.getvalue()), echt(*a, **k)))
    assert t._holen(t._lauf(server))[0] == 0
    for b in B.BAUSTEINE:
        if b.zustand == "geholt":
            (z,) = [z for z in gesehen[0].splitlines() if z.startswith(f"  {b.name}: ")]
            assert re.search(r": \d+ MB,", z) and b.fassung in z and b.lizenz in z and b.bezug in z, z
    assert "Rhino-Leser: 4 MB, rhino3dm 9.2.0, Lizenz MIT, Quelle https://pypi.org/project/rhino3dm/9.2.0/" in gesehen[0]


KIND = """
import pathlib, pickle, sys
sys.path[:0] = [sys.argv[2], sys.argv[3]]
import test_a1206_bausteine as T
from aiimaging import bausteine as B, start
B.MIN_FREI = 0
dateien, echt = pickle.loads(pathlib.Path(sys.argv[1]).read_bytes()), B.Lauf
B.Lauf = lambda ordner: echt(ordner=ordner, dateien=dateien, hosts=frozenset({"127.0.0.1"}), schemata=("http",),
                             op=B.oeffner(http_erlaubt=True), ausfuehren=T._Ausfuehren(), python="/usr/bin/python3")
sys.exit(start.main(["--nur-bausteine"]))
"""


class Terminal:
    """``visbox --nur-bausteine`` an einem echten Terminal."""

    def __init__(self, server, heim: Path):
        plan = heim / "plan"
        plan.write_bytes(pickle.dumps(t._dateien(server)))
        self.fd, dort = os.openpty()
        self.text = ""
        import fcntl
        import termios
        self.p = subprocess.Popen(
            [sys.executable, "-c", KIND, str(plan), str(SRC), str(Path(__file__).parent)], stdin=dort, stdout=dort,
            stderr=dort, start_new_session=True, env={"PATH": "/usr/bin:/bin", "HOME": str(heim), "LANG": "C.UTF-8"},
            preexec_fn=lambda: (signal.signal(signal.SIGHUP, signal.SIG_DFL),   # unter nohup wäre es abgestellt
                                fcntl.ioctl(0, termios.TIOCSCTTY, 0)))
        os.close(dort)

    def lies(self, bis: str | None = None, frist: float = 60.0) -> str:
        ende = time.monotonic() + frist
        while time.monotonic() < ende and not (bis and bis in self.text):
            if select.select([self.fd], [], [], 0.1)[0]:
                try:
                    self.text += os.read(self.fd, 65536).decode("utf-8", "replace")
                except OSError:
                    break
        assert bis is None or bis in self.text, self.text
        return self.text

    def ende(self) -> int:
        self.lies()
        return self.p.wait(timeout=30)


@pytest.fixture
def terminal(server, heim):
    k = Terminal(server, heim)
    yield k
    if k.p.poll() is None:
        k.p.kill()
        k.p.wait()
    os.close(k.fd)


FRAGE = "Jetzt holen? (j/N) "


@pytest.mark.parametrize("antwort", ["j\n", "Ja\n", "J \n"])
def test_nach_einem_ja_wird_geholt(terminal, server, heim, antwort):
    vorher = terminal.lies(FRAGE)
    assert "Rhino-Leser: 4 MB" in vorher and "Lizenz MIT" in vorher and "rund " in vorher and server.log == []
    os.write(terminal.fd, antwort.encode())
    assert terminal.ende() == 0 and t._bericht(terminal.text.replace("\r", ""))["rhino"][0] == "geholt", terminal.text
    assert (t._ordner() / "3dm-venv" / "bin" / "python").exists()


@pytest.mark.parametrize("antwort", [b"\n", b"n\n", b"nein\n", b"jein\n", b"\xff\xfe\n", "ј\n".encode(), b"\x04"],
                         ids=["leer", "n", "nein", "jein", "kein-utf8", "kyrillisches-j", "strg-d"])
def test_ohne_ja_wird_nichts_geholt(terminal, server, heim, antwort):
    terminal.lies(FRAGE)
    os.write(terminal.fd, antwort)
    assert terminal.ende() == 0, terminal.text
    assert "Nichts geholt" in terminal.text and BEFEHL in terminal.text and "Traceback" not in terminal.text
    assert server.log == [] and not (t._ordner() / "3dm-venv").exists() and not (t._ordner() / "umgebung.sh").exists()


@pytest.mark.parametrize("art", ["strg-c", "term", "zu"])
def test_ein_abbruch_bei_der_frage_holt_nichts(terminal, server, heim, art):
    terminal.lies(FRAGE)
    if art == "strg-c":
        os.write(terminal.fd, b"\x03")
    else:
        terminal.p.send_signal(signal.SIGTERM if art == "term" else signal.SIGHUP)
    assert terminal.p.wait(timeout=5) == 130
    assert server.log == [] and not (t._ordner() / "3dm-venv").exists()


def test_ist_alles_da_wird_nicht_gefragt(server, heim, monkeypatch, capsys):
    lauf = t._lauf(server)
    t._holen(lauf)
    monkeypatch.setattr(start, "_jemand_da", lambda: True)
    monkeypatch.setattr(B, "_frage", lambda *_: pytest.fail("nichts zu fragen"))
    assert B.holen(lauf, fragen=True) == 0


# ------------------------------------------------------------------------------------- Satz 2
def _satz(tmp_path) -> str:
    with pytest.raises(importeur.ImporteurError) as f:
        importeur.importiere(DREI_DM, tmp_path / "aus" / "m.glb")
    return str(f.value)


def test_fehlt_der_leser_nennt_der_satz_genau_diesen_befehl(heim, tmp_path, monkeypatch):
    satz = _satz(tmp_path)
    assert f"Nächster Schritt: im Terminal «{BEFEHL}» " in satz and satz.count("«visbox") == 1, satz
    assert satz.index(BEFEHL) < 90, "der Knoten zeigt vier Zeilen (rund 120 Zeichen), dort muss der Befehl stehen"
    assert start.BEFEHL_BAUSTEINE == BEFEHL and "--nur-bausteine" in start._parser().format_help()
    assert "Lizenz" in satz and "noch einmal laden" in satz
    monkeypatch.setenv(modellladen.MAPPEN_ORDNER_ENV, str(tmp_path / "mappen"))
    ergebnis = modellladen.lade(None, "haus.3dm", DREI_DM.read_bytes())
    assert BEFEHL in ergebnis["satz"] and ergebnis["stand"] == "fehler"


def test_nach_dem_holen_geht_es_ohne_neustart(index, heim, tmp_path, monkeypatch):
    assert BEFEHL in _satz(tmp_path)
    assert t._holen(_nur_rhino(index, monkeypatch))[0] == 0
    bericht = importeur.importiere(DREI_DM, tmp_path / "aus" / "m.glb")
    assert bericht["status"] == "abgelehnt", "der nachgestellte Leser wird gestartet und kann diese Datei nicht lesen"


def test_gilt_eine_eigene_einstellung_schickt_der_satz_nicht_im_kreis(heim, tmp_path, monkeypatch):
    """Die Einstellung geht vor; Holen allein änderte nichts. Der Selbsttest nennt sie beim Namen."""
    monkeypatch.setenv(ENV, sys.executable)
    if start.subprocess.run([sys.executable, "-I", "-c", "import rhino3dm"], capture_output=True).returncode == 0:
        pytest.skip("Dieses Python hat rhino3dm.")
    satz = _satz(tmp_path)
    assert "eigene Einstellung" in satz and "«visbox --selbsttest»" in satz, satz
    assert f"{ENV} berichtigen oder entfernen" in start._schritt("Rhino-Leser")


def test_anderswo_als_unter_linux_bleibt_der_weg_von_hand(heim, tmp_path, monkeypatch):
    monkeypatch.setattr(start.platform, "machine", lambda: "arm64")
    satz = _satz(tmp_path)
    assert BEFEHL not in satz and "HINWEIS-LIZENZEN.txt" in satz, satz


# ------------------------------------------------------------------------------------- Satz 3
def _selbsttest(heim: Path, **mehr) -> str:
    r = subprocess.run([sys.executable, "-c", "import sys; from aiimaging import start; sys.exit(start.main(['--selbsttest']))"],
                       env={"PATH": "/nirgends", "HOME": str(heim), "PYTHONPATH": str(SRC),
                            "AIIMAGING_OLLAMA": "http://127.0.0.1:9", **mehr}, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0 and "Traceback" not in r.stdout + r.stderr, r.stdout + r.stderr
    (z,) = [z.strip() for z in r.stdout.splitlines() if z.strip().startswith("Rhino-Leser:")]
    return z


def test_der_selbsttest_zeigt_den_leser_und_nennt_sein_fehlen_keinen_fehler(index, heim, monkeypatch):
    z = _selbsttest(heim)
    assert z.startswith("Rhino-Leser: fehlt. Das ist kein Fehler") and f"Nächster Schritt: «{BEFEHL}»" in z, z
    assert t._holen(_nur_rhino(index, monkeypatch))[0] == 0
    assert _selbsttest(heim).startswith("Rhino-Leser: da.")


def test_der_selbsttest_glaubt_keiner_leeren_umgebung(heim):
    for rumpf in ("exit 1", "echo 9.2.0; exit 1", "kill -9 $$"):
        p = heim / "python"
        p.write_text(f"#!/bin/sh\n{rumpf}\n")
        p.chmod(0o755)
        z = _selbsttest(heim, **{ENV: str(p)})
        assert z.startswith("Rhino-Leser: fehlt.") and f"{ENV} berichtigen" in z and str(heim) not in z, z
    assert _selbsttest(heim, **{ENV: "/nirgends/python"}).startswith("Rhino-Leser: fehlt.")


# ------------------------------------------------------------------------------------- Satz 4
@pytest.mark.parametrize("python", ["/usr/bin/python3.11", "/usr/bin/python3.12", sys.executable],
                         ids=["3.11", "3.12", "das-der-proben"])
def test_geht_mit_python_311_und_ab_312(index, heim, monkeypatch, python):
    if not Path(python).exists() or subprocess.run([python, "-c", "import ensurepip"], capture_output=True).returncode:
        pytest.skip("dieses Python (mit venv) ist hier nicht da")
    rc, aus, fehler = t._holen(_nur_rhino(index, monkeypatch, python=python))
    assert rc == 0 and t._bericht(aus)["rhino"][0] == "geholt", aus + fehler


def test_bei_einer_anderen_fassung_sagt_ein_satz_was_noetig_ist(index, heim, monkeypatch):
    """Ein Python, auf das die Frage nach der Fassung Nein sagt (3.10, PyPy, eine Bauart ohne GIL)."""
    alt = heim / "python3.10"
    alt.write_text("#!/bin/sh\nexit 1\n")
    alt.chmod(0o755)
    rc, aus, fehler = t._holen(_nur_rhino(index, monkeypatch, python=str(alt)))
    assert rc == 3 and "Python 3.11 oder neuer" in fehler and "install-linux.sh" in fehler, fehler
    assert "Netz und freien Platz" not in fehler and index.log == [] and not (t._ordner() / "3dm-venv").exists()


@pytest.mark.parametrize("fassung,ohne_gil,name,gut", [
    ((3, 11, 0), 0, "cpython", True), ((3, 12, 1), None, "cpython", True), ((3, 14, 0), 0, "cpython", True),
    ((3, 10, 9), None, "cpython", False), ((3, 13, 0), 1, "cpython", False), ((3, 11, 0), None, "pypy", False)])
def test_die_frage_nach_der_fassung_trifft_die_beiden_wheels(fassung, ohne_gil, name, gut):
    vor = (f"import sys, sysconfig, types\nsys.version_info = {fassung}\n"
           f"sys.implementation = types.SimpleNamespace(name={name!r})\nsysconfig.get_config_var = lambda n: {ohne_gil}\n")
    r = subprocess.run([sys.executable, "-I", "-c", vor + B.RHINO_PYTHON], capture_output=True, text=True)
    assert (r.returncode == 0) is gut and not r.stderr, r.stderr


# ------------------------------------------------------------------------------------- Satz 5 und Papiere
def test_die_papiere_nennen_den_neuen_weg():
    hinweis = t.HINWEIS.read_text(encoding="utf-8")
    absatz = " ".join(hinweis[hinweis.index("6 · Rhino-Leser"):].split())
    assert f"«{BEFEHL}»" in absatz and "nicht geholt" not in absatz
    lies = " ".join(t.LIESMICH.read_text(encoding="utf-8").split())
    assert "Rhino-Leser" in lies and BEFEHL in lies
    assert "dependencies = []" in (t.WURZEL / "pyproject.toml").read_text(encoding="utf-8")
