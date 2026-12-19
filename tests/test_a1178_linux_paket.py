"""A1178 «Linux-Paket zum Herunterladen»: eine Datei, ein Skript, danach ``visbox``.

**Der Anlass** (Bestand 12.2026, W01, Mängel M01 bis M03, Vorschlag V07): Wer Visbox unter
Linux benutzen wollte, musste das Repo klonen und die Rechen-Umgebung selbst zusammensuchen.
Jetzt baut ``tools/linux_paket.py`` eine Datei ``dist/visbox-<fassung>-linux-x86_64.tar.gz``
mit dem Wheel (Fläche und Abholer unter ``aiimaging/_beilage/``), dem Installationsskript,
der Anforderungsliste mit Prüfsummen und einer Anleitung.

**Was hier bewiesen wird:** Satz 1 (Inhalt, Grösse, keine Gewichte, keine Benutzerpfade,
gleiche Prüfsumme in zwei Läufen) und Satz 2 (das Wheel trägt die Fläche: in einer frischen
venv ausserhalb des Checkouts antwortet ``visbox`` auf ``GET /`` und unter ``/knoten``), dazu
die Teile von Satz 4, die ohne Netz prüfbar sind (``==`` und ``--hash`` je Zeile, kein fremder
Rechner) und die Abweisungen des Skripts (fremdes System, zu altes Python, root).
Alles ohne Netz: das Wheel wird ohne Build-Isolation gebaut und mit ``--no-index`` installiert.
"""
from __future__ import annotations

import hashlib
import os
import re
import socket
import stat
import subprocess
import sys
import tarfile
import time
import tomllib
import urllib.parse
import urllib.request
from pathlib import Path

import pytest
from test_a1229_shell_adresse import ERLAUBTE_EXEC
from test_a1229_shell_adresse import ERLAUBTE_HOSTS as ERLAUBTE_HOSTS_A1229
from test_a1229_shell_adresse import Erlaubnis, erlaubnis_befunde, fremde_woerter, genannte_hosts, skript_befunde

WURZEL = Path(__file__).resolve().parents[1]
FASSUNG = tomllib.loads((WURZEL / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
WERKZEUG = WURZEL / "tools" / "linux_paket.py"
LINUX = WURZEL / "packaging" / "linux"
NAME = f"visbox-{FASSUNG}-linux-x86_64"
#: Seit A1184 liegt auch der geprüfte Lizenzhinweis aus A1183 im Archiv (fünf Dateien; der Name
#: der Probe «genau die vier Dateien» bleibt, damit ihre Geschichte lesbar bleibt).
INHALT = {f"visbox-{FASSUNG}-py3-none-any.whl", "install-linux.sh", "anforderungen-linux.txt",
          "LIESMICH-LINUX.txt", "HINWEIS-LIZENZEN.txt"}
GEWICHTE = (".safetensors", ".bin", ".ckpt", ".pt", ".gguf")


def _werkzeug():
    """Das Bauwerkzeug als Modul: die Probe prüft mit derselben Regel, die das Werkzeug anwendet."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("linux_paket", WERKZEUG)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


def _baue(ausgabe: Path) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(WERKZEUG), "--ausgabe", str(ausgabe)],
                          capture_output=True, text=True, cwd=WURZEL, timeout=600)


@pytest.fixture(scope="module")
def paket(tmp_path_factory) -> Path:
    """Einmal gebaut für die ganze Datei (das Bauen dauert einige Sekunden)."""
    aus = tmp_path_factory.mktemp("dist")
    r = _baue(aus)
    assert r.returncode == 0, "linux_paket.py scheiterte:\n" + r.stdout[-1500:] + r.stderr[-1500:]
    return aus


def _mitglieder(archiv: Path) -> list[tarfile.TarInfo]:
    with tarfile.open(archiv, "r:gz") as t:
        return t.getmembers()


def _logische_zeilen(text: str) -> list[str]:
    """Zeilen mit Fortsetzung (``\\`` am Ende) zusammengezogen, ohne Kommentare und Leerzeilen."""
    zeilen, aktuell = [], ""
    for roh in text.splitlines():
        z = roh.strip()
        if not aktuell and (not z or z.startswith("#")):
            continue
        aktuell += " " + z.rstrip("\\").strip()
        if not z.endswith("\\"):
            zeilen.append(aktuell.strip())
            aktuell = ""
    if aktuell:
        zeilen.append(aktuell.strip())
    return zeilen


# ---------------------------------------------------------------------------- Satz 1

def test_das_werkzeug_baut_genau_die_vier_dateien(paket):
    archiv = paket / f"{NAME}.tar.gz"
    assert archiv.is_file(), f"{archiv.name} fehlt in dist/"
    dateien = {Path(m.name).name for m in _mitglieder(archiv) if m.isfile()}
    assert dateien == INHALT
    # alles in einem Ordner, damit Entpacken nichts verstreut
    assert {Path(m.name).parts[0] for m in _mitglieder(archiv)} == {NAME}


# ---------------------------------------------------------------------------- A1184

def test_a1184_das_archiv_traegt_den_lizenzhinweis_unveraendert(paket):
    """A1184 Satz 1: wer das Archiv herunterlädt, findet darin den geprüften Lizenzhinweis.

    Byte-gleich mit ``packaging/linux/HINWEIS-LIZENZEN.txt``, Rechte 644, im Ordner des Pakets.
    """
    with tarfile.open(paket / f"{NAME}.tar.gz", "r:gz") as t:
        treffer = [m for m in t.getmembers() if Path(m.name).name == "HINWEIS-LIZENZEN.txt"]
        assert len(treffer) == 1, "HINWEIS-LIZENZEN.txt fehlt im Archiv (oder liegt doppelt darin)"
        m = treffer[0]
        assert m.name == f"{NAME}/HINWEIS-LIZENZEN.txt"
        assert m.isfile() and m.mode == 0o644
        assert t.extractfile(m).read() == (LINUX / "HINWEIS-LIZENZEN.txt").read_bytes()


def test_a1184_das_werkzeug_fuehrt_den_hinweis_als_beigabe():
    """A1184 Satz 1, an der Regel selbst: die Beigaben (und damit die Pfadprüfung) nennen den Hinweis."""
    assert "HINWEIS-LIZENZEN.txt" in _werkzeug().BEIGABEN


def test_a1184_fehlt_der_hinweis_endet_das_werkzeug_mit_satz_und_ohne_archiv(tmp_path, capsys):
    """Gegenprobe F1/F7: fehlt eine Beigabe oder ist sie nicht lesbar, Ausgang 1 mit Satz, kein Archiv."""
    modul = _werkzeug()
    linux = tmp_path / "linux"
    linux.mkdir()
    for b in modul.BEIGABEN:
        if b != "HINWEIS-LIZENZEN.txt":
            (linux / b).write_bytes((LINUX / b).read_bytes())
    modul.LINUX = linux
    aus = tmp_path / "aus"
    rc = modul.main(["--ausgabe", str(aus)])
    fehler = capsys.readouterr().err
    assert rc == 1, fehler
    assert "HINWEIS-LIZENZEN.txt" in fehler and "Traceback" not in fehler
    assert not aus.exists(), "trotz fehlender Beigabe wurde etwas geschrieben"


def _notice_block(wort: str) -> str:
    """Der Block des ``NOTICE`` (Trenner: 80 Bindestriche), der ``wort`` nennt; genau einer."""
    bloecke = re.split(r"^-{80}$", (WURZEL / "NOTICE").read_text(encoding="utf-8"), flags=re.M)
    treffer = [b for b in bloecke if wort in b]
    assert len(treffer) == 1, f"NOTICE: {len(treffer)} Blöcke nennen {wort!r}, erwartet genau einer"
    return treffer[0]


def _hinweis_punkt(wort: str) -> str:
    """Der Spiegelstrich-Punkt im Abschnitt 4 des Hinweises, der ``wort`` nennt; genau einer."""
    text = (LINUX / "HINWEIS-LIZENZEN.txt").read_text(encoding="utf-8")
    abschnitt = text[text.index("4 · Hinweise"):]
    treffer = [p for p in abschnitt.split("\n- ") if wort in p]
    assert len(treffer) == 1, f"Hinweis Abschnitt 4: {len(treffer)} Punkte nennen {wort!r}"
    return treffer[0]


def test_a1184_hinweis_und_notice_fuehren_autocommand_als_mitgeliefert():
    """A1184 Satz 2, erster Teil (Owner-Entscheid O-20261217-02)."""
    for name, teil in (("Hinweis", _hinweis_punkt("autocommand")), ("NOTICE", _notice_block("autocommand"))):
        assert "autocommand 2.2.2" in teil and "LGPL-3.0" in teil, f"{name}: autocommand 2.2.2 (LGPL-3.0) fehlt"
        assert re.search(r"^\s*AUFLOESUNG: Mitgeliefert\b", teil, re.M), \
            f"{name}: autocommand ohne «AUFLOESUNG: Mitgeliefert»"
        assert "Ausnahme 101" in teil, f"{name}: kein Verweis auf Ausnahme 101"
        assert "Owner-Frage" not in teil, f"{name}: autocommand steht noch als Owner-Frage"


def test_a1184_hinweis_und_notice_fuehren_cuda_toolkit_bei_nvidia():
    """A1184 Satz 2, zweiter Teil (Owner-Entscheid O-20261217-03)."""
    text = (LINUX / "HINWEIS-LIZENZEN.txt").read_text(encoding="utf-8")
    nvidia = text[text.index("b) NVIDIA"):text.index("3 · Quellform")]
    assert "nicht ausgeliefert, vom Paketindex" in nvidia
    assert re.search(r"^\s+cuda-toolkit\s+13\.0\.3\.0\s", nvidia, re.M), "Hinweis: cuda-toolkit nicht bei NVIDIA"
    block = _notice_block("cuda-toolkit")
    assert "NVIDIA" in block and "nicht ausgeliefert, vom Paketindex" in block, \
        "NOTICE: cuda-toolkit nicht unter den NVIDIA-Paketen «nicht ausgeliefert, vom Paketindex»"


def test_a1184_lizenzbericht_hat_keine_owner_frage_mehr():
    """A1184 Satz 3: die zwei Owner-Fragen sind mit dem Entscheid vom 17.12.2026 «zulässig mit Auflage»."""
    bericht = (WURZEL / "docs" / "LIZENZPRUEFUNG_LINUX_2026-12.md").read_text(encoding="utf-8")
    # auch mit Doppelgängern des Bindestrichs (U+2011 u. a.) und in anderer Schreibung (Gegenprobe F3b)
    assert [z for z in bericht.splitlines() if re.search(r"owner\W{0,3}frage", z, re.I)] == []
    zeilen = {z.split("|")[2].strip(): z for z in bericht.splitlines() if re.match(r"^\| \d+ \|", z)}
    for name in ("setuptools", "cuda-toolkit"):
        z = zeilen[name]
        assert "| zulässig mit Auflage |" in z, f"{name}: Urteil nicht «zulässig mit Auflage»"
        assert "17.12.2026" in z, f"{name}: Entscheid vom 17.12.2026 nicht genannt"


def test_a1184_regel_1_nennt_isc_psf_und_cnri():
    """A1184 Satz 4 (O-20261217-04): der erste Satz von Regel 1 nennt die drei Lizenzen als zulässig."""
    text = (WURZEL / "CLAUDE.md").read_text(encoding="utf-8")
    regel1 = text[text.index("### 1 · Permissive Lizenzen"):text.index("### 2 · ")]
    satz = next(z for z in regel1.splitlines() if z.startswith("Alles, was in das ausgelieferte Produkt"))
    for name in ("ISC", "PSF-2.0", "CNRI-Python"):
        assert name in satz, f"Regel 1 nennt {name} nicht"


def test_sha256sums_stimmt_fuer_die_datei(paket):
    archiv = paket / f"{NAME}.tar.gz"
    summen = (paket / "SHA256SUMS").read_text(encoding="utf-8").split()
    assert summen == [hashlib.sha256(archiv.read_bytes()).hexdigest(), archiv.name]


def test_die_datei_ist_klein_und_ohne_gewichte(paket):
    archiv = paket / f"{NAME}.tar.gz"
    assert archiv.stat().st_size < 50 * 1024 * 1024
    namen = [m.name for m in _mitglieder(archiv)]
    with tarfile.open(archiv, "r:gz") as t:
        whl = t.extractfile(f"{NAME}/visbox-{FASSUNG}-py3-none-any.whl").read()
    import io
    import zipfile
    namen += zipfile.ZipFile(io.BytesIO(whl)).namelist()
    assert not [n for n in namen if n.lower().endswith(GEWICHTE)]


def test_kein_benutzerpfad_im_paket(paket):
    """Jede Datei im Archiv und im Wheel wird nach Benutzerpfaden durchsucht (Regel 3)."""
    import io
    import zipfile
    benutzerpfade = _werkzeug().benutzerpfade
    funde = []
    with tarfile.open(paket / f"{NAME}.tar.gz", "r:gz") as t:
        for m in t.getmembers():
            if not m.isfile():
                continue
            daten = t.extractfile(m).read()
            if m.name.endswith(".whl"):
                z = zipfile.ZipFile(io.BytesIO(daten))
                for n in z.namelist():
                    if benutzerpfade(z.read(n)):
                        funde.append(f"{m.name}!{n}")
            elif benutzerpfade(daten):
                funde.append(m.name)
    assert funde == []


#: Beispielnamen zur Laufzeit zusammengesetzt: als Text im Repo wären sie selbst ein Fund für
#: ``test_regel3_kennungen`` (Regel 3 gilt auch für Proben).
_HEIM, _MAC = "/ho" + "me/", "/Us" + "ers/"


@pytest.mark.parametrize("text, erwartet", [
    (f"siehe {_HEIM}alice/projekt/a.py".encode(), True),
    (("C:\\" + "Users\\bob\\x").encode(), True),
    (f"{_MAC}carol/Library".encode(), True),
    (b"Beispiel /home/vorname-nachname/projekt/datei.py", False),
    (b"C:/Users/nutzer/AppData/Local", False),
    (b"/mnt/data/ai-models", False),
])
def test_die_pfadregel_trifft_echte_namen_und_laesst_platzhalter(text, erwartet):
    assert bool(_werkzeug().benutzerpfade(text)) is erwartet


def test_das_eigene_heim_schlaegt_immer_an():
    heim = os.path.expanduser("~").encode()
    assert _werkzeug().benutzerpfade(b"x " + heim + b"/y")


def test_zwei_laeufe_ergeben_dasselbe_wheel(paket, tmp_path):
    r = _baue(tmp_path)
    assert r.returncode == 0, r.stderr[-1500:]
    whl = f"visbox-{FASSUNG}-py3-none-any.whl"
    zwischen = []
    for ordner in (paket, tmp_path):
        with tarfile.open(ordner / f"{NAME}.tar.gz", "r:gz") as t:
            zwischen.append(hashlib.sha256(t.extractfile(f"{NAME}/{whl}").read()).hexdigest())
    assert zwischen[0] == zwischen[1]
    assert (paket / "SHA256SUMS").read_text() == (tmp_path / "SHA256SUMS").read_text()


# Runde 2, G-A1178 Mangel 1: Bau als root. Das Heim des Bauenden zählt nur als Pfadteil
# (darunter ein weiterer Name), nicht das blosse Wort im Quelltext; «root» ist kein Personenname.

@pytest.mark.parametrize("text, erwartet", [
    (b'if ordner.startswith(("/home/", "/Users/", "/root")):', False),
    (b"Vorgabe fuer root: kein Heim", False),
    (b"/root/.cache/visbox/x.py", True),
    (b"liegt unter /root/projekt", True),
    (b"/rootfs/etc", False),
])
def test_als_root_trifft_nur_das_heim_als_pfadteil(monkeypatch, text, erwartet):
    monkeypatch.setenv("HOME", "/root")
    monkeypatch.setenv("USER", "root")
    assert bool(_werkzeug().benutzerpfade(text)) is erwartet, text


def test_das_werkzeug_baut_auch_als_root(tmp_path):
    """Wie in einem Container oder CI-Läufer als root: HOME=/root, USER=root."""
    env = dict(os.environ, HOME="/root", USER="root", LOGNAME="root")
    r = subprocess.run([sys.executable, str(WERKZEUG), "--ausgabe", str(tmp_path)],
                       capture_output=True, text=True, cwd=WURZEL, env=env, timeout=600)
    assert r.returncode == 0, r.stderr[-1500:]
    assert (tmp_path / f"{NAME}.tar.gz").is_file()


# Runde 2, G-A1178 Mangel 2: gleicher Stand in zwei Ablagen mit verschiedener umask
# (002 wie viele Desktop-Systeme, 022 wie CI) ergibt dasselbe Wheel.

def _ablage(ziel: Path, umask: int) -> Path:
    """Kopie der Dateien, die das Paket bestimmen, mit den Rechten, die ein Klon unter ``umask`` hätte."""
    for teil in _werkzeug().INHALT_PFADE:
        quelle = WURZEL / teil
        if quelle.is_dir():
            import shutil
            shutil.copytree(quelle, ziel / teil, ignore=shutil.ignore_patterns("__pycache__", "*.pyc",
                                                                                 "*.egg-info"))
        elif quelle.exists():
            (ziel / teil).parent.mkdir(parents=True, exist_ok=True)
            (ziel / teil).write_bytes(quelle.read_bytes())
            (ziel / teil).chmod(quelle.stat().st_mode & 0o777)
    for pfad in [ziel, *ziel.rglob("*")]:
        if pfad.is_symlink():
            continue
        ausfuehrbar = pfad.is_dir() or pfad.stat().st_mode & stat.S_IXUSR
        pfad.chmod((0o777 if ausfuehrbar else 0o666) & ~umask)
    return ziel


def _wheel_summe_aus(ablage: Path, ausgabe: Path, umask: int) -> str:
    env = dict(os.environ, SOURCE_DATE_EPOCH="1765843200")
    r = subprocess.run([sys.executable, str(ablage / "tools" / "linux_paket.py"), "--ausgabe", str(ausgabe)],
                       capture_output=True, text=True, cwd=ablage, env=env, timeout=600,
                       preexec_fn=lambda: os.umask(umask))
    assert r.returncode == 0, r.stderr[-1500:]
    with tarfile.open(ausgabe / f"{NAME}.tar.gz", "r:gz") as t:
        return hashlib.sha256(t.extractfile(f"{NAME}/visbox-{FASSUNG}-py3-none-any.whl").read()).hexdigest()


def test_umask_002_und_022_ergeben_dasselbe_wheel(tmp_path):
    summen = {}
    for umask in (0o002, 0o022):
        ablage = _ablage(tmp_path / f"klon-{umask:03o}", umask)
        summen[umask] = _wheel_summe_aus(ablage, tmp_path / f"dist-{umask:03o}", umask)
    assert summen[0o002] == summen[0o022], summen


def test_im_wheel_sind_die_rechte_fest(paket):
    import io
    import zipfile
    with tarfile.open(paket / f"{NAME}.tar.gz", "r:gz") as t:
        whl = zipfile.ZipFile(io.BytesIO(t.extractfile(f"{NAME}/visbox-{FASSUNG}-py3-none-any.whl").read()))
    # RECORD schreibt setuptools selbst immer mit 664, unabhängig von umask und Checkout
    rechte = {(i.external_attr >> 16) & 0o777 for i in whl.infolist() if not i.filename.endswith(".dist-info/RECORD")}
    assert rechte <= {0o644, 0o755}, sorted(oct(r) for r in rechte)


def test_eine_fremde_setuptools_fassung_wird_mit_satz_abgewiesen(tmp_path, monkeypatch):
    """Die setuptools-Fassung geht in die Bytes ein; das Werkzeug baut nur mit der festgelegten."""
    modul = _werkzeug()
    monkeypatch.setattr(modul, "_setuptools_fassung", lambda: "0.0.1")
    with pytest.raises(modul.PaketFehler, match=r"setuptools 0\.0\.1.*" + re.escape(modul.SETUPTOOLS)):
        modul.pruefe_bauumgebung()


def test_das_skript_im_archiv_ist_ausfuehrbar(paket):
    m = [m for m in _mitglieder(paket / f"{NAME}.tar.gz") if m.name.endswith("install-linux.sh")][0]
    assert m.mode & stat.S_IXUSR


# ---------------------------------------------------------------------------- Satz 2

def _freier_anschluss() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def venv_aus_wheel(paket, tmp_path_factory) -> tuple[Path, dict]:
    """Frische venv ausserhalb des Checkouts, nur das Wheel aus dem Archiv, ohne Netz."""
    wo = tmp_path_factory.mktemp("installiert")
    with tarfile.open(paket / f"{NAME}.tar.gz", "r:gz") as t:
        t.extractall(wo, filter="data")
    venv = wo / "venv"
    subprocess.run([sys.executable, "-m", "venv", str(venv)], check=True)
    r = subprocess.run([str(venv / "bin" / "python"), "-m", "pip", "install", "--no-deps", "--no-index",
                        "--quiet", "--disable-pip-version-check",
                        str(wo / NAME / f"visbox-{FASSUNG}-py3-none-any.whl")],
                       capture_output=True, text=True, cwd=wo)
    assert r.returncode == 0, r.stderr[-1500:]
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("AIIMAGING_", "VISBOX_", "PYTHONPATH", "XDG_", "VIRTUAL_ENV"))}
    env.update(XDG_DATA_HOME=str(wo / "daten"), HOME=str(wo / "heim"), PYTHONUNBUFFERED="1")
    return venv, env


def test_visbox_im_wheel_findet_den_abholer_in_der_beilage(venv_aus_wheel, tmp_path):
    venv, env = venv_aus_wheel
    r = subprocess.run([str(venv / "bin" / "visbox"), "--trocken"], capture_output=True, text=True,
                       env=env, cwd=tmp_path, timeout=60)
    assert r.returncode == 0, r.stderr
    flaeche = [z for z in r.stdout.splitlines() if z.startswith("Fläche:")][0]
    abholer = [z for z in r.stdout.splitlines() if z.startswith("Abholer:")][0]
    assert "_beilage/oberflaeche/server.py" in flaeche
    assert "_beilage/tools/abholen.py" in abholer
    assert str(WURZEL) not in r.stdout, "die Probe hat den Checkout statt des Wheels getroffen"


def test_visbox_im_wheel_startet_die_flaeche_mit_knotenansicht(venv_aus_wheel, tmp_path):
    venv, env = venv_aus_wheel
    port = _freier_anschluss()
    p = subprocess.Popen([str(venv / "bin" / "visbox"), "--anschluss", str(port), "--ohne-abholer"],
                         env=env, cwd=tmp_path, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         start_new_session=True)
    try:
        status = {}
        frist = time.time() + 60
        while time.time() < frist and len(status) < 2:
            for weg in ("/", "/knoten"):
                if weg in status:
                    continue
                try:
                    with urllib.request.urlopen(f"http://127.0.0.1:{port}{weg}", timeout=3) as a:
                        status[weg] = (a.status, a.read(2048))
                except OSError:
                    time.sleep(0.3)
        assert status.get("/", (None,))[0] == 200, status
        code, kopf = status.get("/knoten", (None, b""))
        assert code == 200, status
        assert b"<" in kopf, "die Knotenansicht lieferte kein HTML"
    finally:
        os.killpg(p.pid, 15)
        p.wait(timeout=30)


# ---------------------------------------------------------------------------- Satz 4 (ohne Netz)

def test_jede_anforderung_traegt_fassung_und_pruefsumme():
    zeilen = _logische_zeilen((LINUX / "anforderungen-linux.txt").read_text(encoding="utf-8"))
    assert len(zeilen) > 10
    fehlend = [z.split()[0] for z in zeilen
               if not re.match(r"^[A-Za-z0-9_.-]+==[^ ]+ ", z) or "--hash=sha256:" not in z]
    assert fehlend == []


#: Nachtrag A1206 (Entscheid Steuerung 19.12.2026): ``install-linux.sh --bausteine`` ruft genau diese Hosts
#: ab (Vision Antwort 26: Abruf), jeden Abruf mit Prüfsumme. Die Liste ist fest; jede andere Adresse im
#: Skript bleibt rot, in ``anforderungen-linux.txt`` sind es weiter alle (nur der Standard-Paketindex).
ERLAUBTE_HOSTS_SKRIPT = frozenset({
    "download.blender.org", "www.blender.org",   # Blender
    "pypi.org",                                  # IFC-Umgebung (Bezugsort; pip holt vom Paketindex)
    "polyhaven.com", "dl.polyhaven.org",         # Himmelsbilder (CC0)
    "ambientcg.com",                             # Texturen (CC0)
    "ollama.com",                                # Sprachmodell (nur genannt, nie abgerufen)
})


def _adressen(text: str) -> list[str]:
    """Jede Adresse ``http(s)://…`` im Text, ohne Rücksicht auf die Schreibweise des Schemas."""
    return re.findall(r"(?i)https?://\S+", text)


def _host(url: str) -> str:
    """Der Rechner, an den die Adresse geht, gelesen wie ein Abrufer es tut (``urlsplit``), nie per Regex.

    Leer, wenn die Adresse nicht eindeutig lesbar ist: Benutzerteil (``@``), Rückwärtsstrich im Rechnerteil,
    ungültiger Port oder ``urlsplit`` meldet einen Fehler. Leer ist nie erlaubt, die Adresse bleibt rot.
    """
    rest = re.sub(r"(?i)^https?://", "", url, count=1)
    ziel = re.split(r"[/?#\s\"'|]", rest, maxsplit=1)[0]
    if "@" in ziel or "\\" in ziel:
        return ""
    try:
        teile = urllib.parse.urlsplit("https://" + ziel)
        teile.port  # ein ungültiger Port löst hier ValueError aus
        return teile.hostname or ""
    except ValueError:
        return ""


def _fremde_adressen(text: str, erlaubt=frozenset()) -> list[str]:
    """Jede Adresse im Text, deren Host nicht erlaubt ist, auf zwei Wegen gelesen; rot, wenn einer rot ist.

    1. Rohtext (A1206): jede ``http(s)://…`` bis zum Leerraum, Host mit ``_host``.
    2. Nach Shell-Regeln (A1229, ``test_a1229_shell_adresse``): bash setzt ``"https://a"@b/x`` zu einem
       Wort mit dem Host b zusammen; die Rohtext-Lesung schnitt am Anführungszeichen ab (G-A1206 R2).
       Geliefert wird dann der Rohtext des Shell-Worts.
    """
    roh = [u for u in _adressen(text) if _host(u) not in erlaubt]
    return roh + [w for w in fremde_woerter(text, erlaubt) if w not in roh]


#: A1229 Runde 2 (Entscheid Steuerung 19.12.2026 15:25 UTC, nach G-A1229 R1): Erlaubnisliste statt Sperrliste.
#: Das Skript enthält keinen Netzbefehl; die Bausteine holt ``aiimaging.bausteine``. Grün ist das Skript nur,
#: wenn jeder Befehl, jeder Interpreter-Aufruf (genau, mit allen Argumenten), jede Zuweisung (die Variablen,
#: die einen Interpreter oder seine Argumente tragen, nur an ihren Ankerzeilen), jede Schleifenvariable und
#: jede Umleitung in diesen Listen steht. Alles andere ist rot, auch was die Probe nicht kennt.
ERLAUBTE_BEFEHLE = frozenset({
    "[", "echo", "exit", "return", "shift", "break", "true", "set", "local", "read", "command", "cd", "pwd",
    "uname", "id", "dirname", "readlink", "cut", "mkdir", "ln", "sed",
})
ERLAUBTE_FUNKTIONEN = frozenset({
    "abweisen", "scheitern", "schreibbar", "fassung_von", "eigener_befehl", "fassung_der_umgebung"})
_PIP_ANF = ("-m", "pip", "install", "--isolated", "--disable-pip-version-check", "--require-hashes",
            "--only-binary=:all:", "-r", '"$hier/anforderungen-linux.txt"')
_PIP_WHL = ("-m", "pip", "install", "--isolated", "--disable-pip-version-check", "--no-deps", '"$whl"')
_BAUSTEINE = ("-I", "-m", "aiimaging.bausteine")
ERLAUBTE_AUFRUFE = {
    '"$1"': frozenset({("-c", '\'import sys; print("%d.%d" % sys.version_info[:2])\'')}),
    '"$python"': frozenset({("-m", "venv", '"$ziel"')}),
    '"$vpy"': frozenset({("-m", "pip", "--version"), _PIP_ANF, _PIP_WHL, _BAUSTEINE, _BAUSTEINE + ("--zeigen",)}),
    '"$ziel/bin/python"': frozenset({("-m", "pip", "--version"), _BAUSTEINE, _BAUSTEINE + ("--zeigen",)}),
    '"$ziel/bin/visbox"': frozenset({("--version",)}),
    "fassung_von": frozenset({('"$kandidat"',), ('"$python"',)}),
    "exec": ERLAUBTE_EXEC,   # A1232 R2: nur die drei Ankerzeilen, in denen das Skript zum Modulprozess wird
}
ERLAUBNIS = Erlaubnis(
    befehle=ERLAUBTE_BEFEHLE,
    funktionen=ERLAUBTE_FUNKTIONEN,
    aufrufe=ERLAUBTE_AUFRUFE,
    nur_in={'"$1"': "fassung_von"},
    argumente={
        "command": frozenset({("-v", '"$kandidat"')}),
        "sed": frozenset({("-n", "'2,25p'", '"$0"')}),
        "set": frozenset({("-euo", "pipefail")}),
        "ln": frozenset({("-s", '"$ziel/bin/visbox"', '"$befehl"')}),
    },
    namen=frozenset({"python", "vpy", "ziel", "hier", "whl", "w", "kandidat", "befehl", "daten", "modus", "f",
                     "vf", "libs", "d", "ordner", "zeile", "v", "fassung", "venv_rat"}),
    anker={
        "python": frozenset({'python=""', 'python="$2"', 'python="$(command -v "$kandidat")"'}),
        "vpy": frozenset({'vpy="$ziel/bin/python"'}),
        "ziel": frozenset({'ziel="$daten/visbox/venv"', 'ziel="$2"', 'ziel="$PWD/$ziel"'}),
        "hier": frozenset({'hier="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"'}),
        "whl": frozenset({'whl=""', 'whl="$w"'}),
        "w": frozenset({'for w in "$hier"/visbox-*-py3-none-any.whl'}),
        "kandidat": frozenset({"for kandidat in python3.12 python3.11 python3"}),
        "befehl": frozenset({'befehl="$HOME/.local/bin/visbox"'}),
        "daten": frozenset({'daten="${XDG_DATA_HOME:-$HOME/.local/share}"', 'daten="$HOME/.local/share"'}),
    },
    umleitungen=frozenset({(">", "/dev/null"), (">&", "1"), (">&", "2"), ("<", '"$ziel/pyvenv.cfg"')}),
)


def test_skript_und_anforderungen_nennen_keinen_fremden_rechner():
    text = (LINUX / "install-linux.sh").read_text(encoding="utf-8")
    assert _fremde_adressen(text, ERLAUBTE_HOSTS_SKRIPT) == [], "install-linux.sh"
    # A1229: das ganze Skript nach Shell-Regeln (Sperrliste aus Runde 1, als zweite Lesung behalten)
    assert skript_befunde(text, ERLAUBTE_HOSTS_SKRIPT, kette=False) == [], "install-linux.sh (Shell-Lesung)"
    # A1229 Runde 2: Erlaubnisliste; und das Skript nennt keine Adresse mehr (die Bausteine holt Visbox)
    assert erlaubnis_befunde(text, ERLAUBNIS) == [], "install-linux.sh (Erlaubnisliste)"
    assert _adressen(text) == [] and genannte_hosts(text, ERLAUBTE_HOSTS_SKRIPT) == set(), "Adresse im Skript"
    assert _adressen((LINUX / "anforderungen-linux.txt").read_text(encoding="utf-8")) == []


@pytest.mark.parametrize("zeile", [
    "https://fremd.example/datei.tar.xz", "http://download.blender.org.fremd.example/x",
    "https://download.blender.org@fremd.example/x", "https://127.0.0.1/x", "https://pypi.org.evil/x",
    # Nachtrag 2 (G-A1206 Mangel 1): Täuschungen mit Benutzerteil, Port, Schreibweise, IDN
    "https://download.blender.org:x@fremd.example/a", "https://download.blender.org:443@fremd.example/a",
    "https://download.blender.org:x@fremd.example", "https://ambientcg.com:pw@fremd.example/a",
    "https://user:pw@download.blender.org/a", "https://download.blender.org\\@fremd.example/a",
    "https://download.blender.org:abc/a", "https://download.blender.org:99999/a",
    "HTTPS://fremd.example/x", "Https://FREMD.EXAMPLE/x", "http://Download.Blender.Org.Fremd.Example/x",
    "https://d\u043ewnload.blender.org/x", "https://download.blender.org\uff0efremd.example/x",
    "https://xn--dwnload-d9a.blender.org/x",
    # A1229 (G-A1206 R2 Mangel 1): bash setzt die Teile zu einer Adresse mit Host fremd.example zusammen
    '"https://download.blender.org"@fremd.example/x', "'https://download.blender.org'@fremd.example/x",
    '"https://download.blender.org":x@fremd.example/x', 'https://download.blender.org""@fremd.example/x',
    '"https://download.blender.org"\\@fremd.example/x', "$'https://download.blender.org'@fremd.example/x",
    "\"https://download.blender.org\"'@fremd.example/x'", '"https://download.blender.org"$X/a'])
def test_jede_andere_adresse_im_skript_bleibt_rot(zeile):
    """Die feste Liste lässt keine fremde Adresse durch, auch keine, die wie eine erlaubte beginnt."""
    assert _fremde_adressen("curl " + zeile, ERLAUBTE_HOSTS_SKRIPT) == ["" + zeile]


@pytest.mark.parametrize("zeile", [
    "https://download.blender.org/a", "HTTPS://DOWNLOAD.BLENDER.ORG/a", "https://download.blender.org:443/a",
    "https://Ambientcg.com", 'echo "https://ambientcg.com"', "x='https://dl.polyhaven.org/a?b=c@d'",
    "https://pypi.org/p#a@b", "curl https://ollama.com | sh"])
def test_erlaubte_adressen_bleiben_gruen(zeile):
    """Die Härtung der Host-Lesung trifft keine echte Adresse der Liste (Schreibweise, Port, Anführungszeichen)."""
    assert _fremde_adressen(zeile, ERLAUBTE_HOSTS_SKRIPT) == []


def test_die_erlaubten_hosts_werden_vom_skript_genau_gebraucht():
    """Keine tote Erlaubnis: jeder Host der Liste steht in der festen Tabelle der Bausteine, und sie nennt
    keinen anderen. Seit A1229 Runde 2 steht die Tabelle in ``src/aiimaging/bausteine.py``, nicht mehr im
    Skript; das Skript nennt keinen Host (``test_skript_und_anforderungen_nennen_keinen_fremden_rechner``)."""
    from aiimaging import bausteine
    adressen = [f.adresse for f in bausteine.DATEIEN] + [b.bezug for b in bausteine.BAUSTEINE]
    genannt = {urllib.parse.urlsplit(u).hostname for u in adressen}
    assert genannt == ERLAUBTE_HOSTS_SKRIPT, (sorted(genannt ^ ERLAUBTE_HOSTS_SKRIPT))
    assert bausteine.ERLAUBTE_HOSTS == ERLAUBTE_HOSTS_SKRIPT
    assert {urllib.parse.urlsplit(f.adresse).hostname for f in bausteine.DATEIEN} == bausteine.ABRUF_HOSTS


def test_die_host_listen_sind_gleich():
    """A1229 führt die Liste doppelt (keine Datei braucht die andere zum Sammeln); beide bleiben gleich."""
    assert ERLAUBTE_HOSTS_A1229 == ERLAUBTE_HOSTS_SKRIPT


def test_die_kernfassungen_sind_die_gepruefen():
    """Satz 5, der prüfbare Kern: die Pakete aus der Lizenzprüfung stehen in ihrer Fassung."""
    text = (LINUX / "anforderungen-linux.txt").read_text(encoding="utf-8").lower()
    for paar in ("torch==2.13.0", "diffusers==0.39.0", "transformers==5.15.0", "safetensors==0.8.0",
                 "huggingface-hub==1.28.0", "numpy==2.4.6", "pillow==12.3.0", "hf-xet==1.6.0"):
        assert re.search(rf"^{re.escape(paar)} ", text, re.M), paar


# ---------------------------------------------------------------------------- Abweisungen des Skripts

def _schein_befehl(ordner: Path, name: str, ausgabe: str) -> None:
    datei = ordner / name
    datei.write_text(f"#!/bin/sh\necho '{ausgabe}'\n", encoding="utf-8")
    datei.chmod(0o755)


def _skript(tmp_path, *, uname_s="Linux", uname_m="x86_64", py="3.11", uid="1000", ziel=None,
            ordner=None, heim=None):
    schein = tmp_path / "schein"
    schein.mkdir()
    (schein / "uname").write_text(
        f'#!/bin/sh\ncase "$1" in -s) echo {uname_s};; -m) echo {uname_m};; *) echo {uname_s};; esac\n')
    (schein / "uname").chmod(0o755)
    _schein_befehl(schein, "id", uid)
    (schein / "python3").write_text(f"#!/bin/sh\necho {py}\n")
    (schein / "python3").chmod(0o755)
    env = {"PATH": f"{schein}:/usr/bin:/bin", "HOME": str(heim or tmp_path / "heim")}
    skript = (ordner or LINUX) / "install-linux.sh"
    return subprocess.run(["bash", str(skript), "--ziel", str(ziel or tmp_path / "venv"),
                           "--python", str(schein / "python3")],
                          capture_output=True, text=True, env=env, timeout=60)


#: Je Abweisung: Schalter für ``_skript``, der Satz, der kommen muss, und die Prüfzeile im Skript,
#: an der er hängt (für die Sabotage unten). Runde 2 (G-A1178 Mangel 3): das Wheel liegt neben
#: dem Skript, damit kein Fall über die spätere Abweisung «Wheel fehlt» grün wird.
ABWEISUNGEN = {
    "system": ({"uname_s": "Darwin"}, "dieses Paket ist für Linux", '[ "$(uname -s)" = "Linux" ]'),
    "maschine": ({"uname_m": "aarch64"}, "gefunden wurde aarch64", '[ "$(uname -m)" = "x86_64" ]'),
    "python": ({"py": "3.10"}, "Python 3.10 gefunden, gebraucht wird 3.11 oder 3.12", 'case "$f" in 3.11|3.12)'),
    "root": ({"uid": "0"}, "bitte nicht als root ausführen", '[ "$(id -u)" != "0" ]'),
}


@pytest.mark.parametrize("art", sorted(ABWEISUNGEN))
def test_das_skript_weist_ab_mit_satz_und_ausgang_zwei(tmp_path, art):
    kw, satz, _ = ABWEISUNGEN[art]
    r = _skript(tmp_path, ordner=_entpackt(tmp_path), **kw)
    assert r.returncode == 2, (r.stdout, r.stderr)
    assert r.stderr.strip(), "Abweisung ohne Satz"
    assert satz in r.stderr, (art, r.stderr)
    assert "Wheel fehlt" not in r.stderr
    assert not (tmp_path / "venv").exists(), "abgewiesen, aber trotzdem etwas angelegt"


@pytest.mark.parametrize("art", sorted(ABWEISUNGEN))
def test_ohne_ihre_pruefzeile_faellt_die_abweisung_durch(tmp_path, art):
    """Sabotage je Prüfzeile: ohne die Zeile kommt der Satz nicht, die Probe oben hat also Zähne."""
    kw, satz, zeile = ABWEISUNGEN[art]
    ordner = _entpackt(tmp_path)
    skript = ordner / "install-linux.sh"
    text = skript.read_text(encoding="utf-8")
    treffer = [z for z in text.splitlines() if zeile in z]
    assert len(treffer) == 1, f"Prüfzeile für {art} nicht eindeutig: {treffer}"
    if zeile.startswith("case"):  # die Python-Prüfung: jede Fassung gelten lassen
        text = text.replace(zeile, 'case "3.11" in 3.11|3.12)')
    else:
        text = text.replace(treffer[0], ": # entfernt")
    skript.write_text(text, encoding="utf-8")
    r = _skript(tmp_path, ordner=ordner, **kw)
    assert satz not in r.stderr, "die Abweisung kommt auch ohne ihre Prüfzeile"


def test_das_skript_ist_gueltiges_bash_ohne_sudo():
    text = (LINUX / "install-linux.sh").read_text(encoding="utf-8")
    assert subprocess.run(["bash", "-n", str(LINUX / "install-linux.sh")]).returncode == 0
    befehle = "\n".join(z for z in text.splitlines() if not z.lstrip().startswith("#"))
    assert not re.search(r"\bsudo\b", befehle), "das Skript ruft sudo auf"
    assert "--require-hashes" in text and "--only-binary=:all:" in text and "--no-deps" in text


# ---------------------------------------------------------------------------- Satz 3 (Selbsttest)

def test_der_selbsttest_aus_dem_wheel_nennt_fehlende_gewichte_und_den_modellordner(venv_aus_wheel, tmp_path):
    """Nach der Installation liegen keine Gewichte vor; der Selbsttest sagt es und wo sie hingehören."""
    venv, env = venv_aus_wheel
    env = dict(env, XDG_DATA_HOME=str(tmp_path / "leer"))
    r = subprocess.run([str(venv / "bin" / "visbox"), "--selbsttest"], capture_output=True, text=True,
                       env=env, cwd=tmp_path, timeout=120)
    assert r.returncode == 0, r.stdout + r.stderr
    gewichte = [z for z in r.stdout.splitlines() if z.strip().startswith("Gewichte:")]
    assert len(gewichte) == 1, r.stdout
    assert gewichte[0].strip().startswith("Gewichte: fehlen."), gewichte[0]
    assert "nicht im Paket" in gewichte[0]
    assert [z for z in r.stdout.splitlines() if z.strip().startswith("Modellordner:")], r.stdout


def test_der_selbsttest_sieht_vorhandene_gewichte(tmp_path, monkeypatch, capsys):
    """Gegenstück: liegt im Ordner des Vorgabe-Bildmodells eine Gewichtsdatei, heisst es «da»."""
    sys.path.insert(0, str(WURZEL / "src"))
    from aiimaging import render, start
    ordner = tmp_path / "modelle" / render.VORGABE_BACKBONE / "transformer"
    ordner.mkdir(parents=True)
    (ordner / "teil.safetensors").write_bytes(b"0")
    monkeypatch.setenv("AIIMAGING_MODELLE", str(tmp_path / "modelle"))
    start._selbsttest()
    zeilen = [z for z in capsys.readouterr().out.splitlines() if z.strip().startswith("Gewichte:")]
    assert len(zeilen) == 1 and zeilen[0].strip().startswith("Gewichte: da."), zeilen


# ---------------------------------------------------------------------------- Gegenprobe (Funde)

def _entpackt(tmp_path, mit_wheel=True) -> Path:
    """Ein Ordner wie nach dem Entpacken; das Wheel ist eine leere Attrappe (wird nie installiert)."""
    ordner = tmp_path / "entpackt"
    ordner.mkdir()
    for datei in ("install-linux.sh", "anforderungen-linux.txt"):
        (ordner / datei).write_bytes((LINUX / datei).read_bytes())
    if mit_wheel:
        (ordner / f"visbox-{FASSUNG}-py3-none-any.whl").write_bytes(b"")
    return ordner


def test_ein_ziel_mit_anfuehrungszeichen_wird_mit_satz_abgewiesen(tmp_path):
    """pip schreibt den Pfad in das Startskript von ``visbox``; ein ``"`` darin zerbricht es."""
    r = _skript(tmp_path, ziel=tmp_path / 'Häuser "neu"' / "venv", ordner=_entpackt(tmp_path))
    assert r.returncode == 2, (r.stdout, r.stderr)
    assert "Anführungszeichen" in r.stderr
    assert not (tmp_path / 'Häuser "neu"').exists()


def test_fehlt_das_wheel_sagt_das_skript_es(tmp_path):
    r = _skript(tmp_path, ordner=_entpackt(tmp_path, mit_wheel=False))
    assert r.returncode == 2, (r.stdout, r.stderr)
    assert "Wheel fehlt" in r.stderr
    assert not (tmp_path / "venv").exists()


def test_ein_heim_ohne_schreibrecht_wird_vor_der_installation_gemeldet(tmp_path):
    heim = tmp_path / "heim"
    heim.mkdir()
    heim.chmod(0o555)
    try:
        if os.access(heim, os.W_OK):
            pytest.skip("läuft mit Rechten, die jedes Verzeichnis beschreiben (root)")
        r = _skript(tmp_path, heim=heim, ordner=_entpackt(tmp_path))
    finally:
        heim.chmod(0o755)
    assert r.returncode == 2, (r.stdout, r.stderr)
    assert ".local/bin" in r.stderr
    assert not (tmp_path / "venv").exists(), "erst geprüft, dann angelegt"


# ---------------------------------------------------------------------------- Runde 2, Mangel 4 (Skript)
# Ein Schein-Python spielt venv, pip und visbox nach: so laufen die Wege des Skripts ohne Netz
# und ohne echte Installation bis zum Ende.

_SCHEIN_PYTHON = r"""#!/bin/bash
# Schein-Python für die Probe A1178 (venv, pip und visbox nachgestellt, nichts aus dem Netz).
hier="$(cd "$(dirname "$0")" && pwd)"
case "$1" in
  -c) echo 3.11; exit 0 ;;
  -m)
    case "$2" in
      venv)
        for a in "$@"; do d="$a"; done
        mkdir -p "$d/bin" && cp "$0" "$d/bin/python" && echo "home = schein" > "$d/pyvenv.cfg"
        cp "$hier/schein.conf" "$d/bin/schein.conf"
        . "$hier/schein.conf"
        if [ "$ENSUREPIP" = 1 ]; then touch "$d/bin/pip-da"; exit 0; fi
        echo "ensurepip is not available" >&2; exit 1 ;;
      pip)
        [ -e "$hier/pip-da" ] || { echo "No module named pip" >&2; exit 1; }
        . "$hier/schein.conf"
        case "$3" in
          --version) echo "pip 24.0"; exit 0 ;;
          install)
            echo "$*" >> "$hier/pip.log"
            [ "$PIP_RC" = 0 ] || { echo "ERROR: Could not find a version (schein)" >&2; exit "$PIP_RC"; }
            printf '#!/bin/sh\necho "Visbox 0.3.76"\nexit %s\n' "$VISBOX_RC" > "$hier/visbox"
            chmod 755 "$hier/visbox"; exit 0 ;;
        esac ;;
    esac ;;
esac
echo "schein: unbekannter Aufruf $*" >&2; exit 9
"""


def _lauf(tmp_path, *, ensurepip=1, pip_rc=0, visbox_rc=0, ordner=None, heim=None, ziel=None):
    """Das Skript bis zum Ende, mit Schein-Python; gibt (Ergebnis, Ziel, Heim) zurück."""
    schein = tmp_path / "schein"
    schein.mkdir(exist_ok=True)
    for name, text in (("uname", '#!/bin/sh\ncase "$1" in -m) echo x86_64;; *) echo Linux;; esac\n'),
                       ("id", "#!/bin/sh\necho 1000\n"), ("python3.11", _SCHEIN_PYTHON)):
        (schein / name).write_text(text, encoding="utf-8")
        (schein / name).chmod(0o755)
    (schein / "schein.conf").write_text(f"ENSUREPIP={ensurepip}\nPIP_RC={pip_rc}\nVISBOX_RC={visbox_rc}\n")
    heim = heim or tmp_path / "heim"
    heim.mkdir(exist_ok=True)
    ziel = ziel or tmp_path / "venv"
    ordner = ordner or (tmp_path / "entpackt" if (tmp_path / "entpackt").exists() else _entpackt(tmp_path))
    env = {"PATH": f"{schein}:/usr/bin:/bin", "HOME": str(heim)}
    r = subprocess.run(["bash", str(ordner / "install-linux.sh"), "--ziel", str(ziel),
                        "--python", str(schein / "python3.11")],
                       capture_output=True, text=True, env=env, timeout=60)
    return r, ziel, heim


def test_der_schein_lauf_endet_gruen(tmp_path):
    """Gegenstück zu den Fehlerfällen: alles gelingt, Ausgang 0, Befehl verknüpft."""
    r, ziel, heim = _lauf(tmp_path)
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert "Fertig: Visbox 0.3.76" in r.stdout
    assert os.readlink(heim / ".local" / "bin" / "visbox") == str(ziel / "bin" / "visbox")


def test_scheitert_visbox_version_endet_das_skript_nicht_mit_null(tmp_path):
    """Mangel 4a: «Fertig» nur, wenn ``visbox --version`` gelingt."""
    r, _, _ = _lauf(tmp_path, visbox_rc=1)
    assert r.returncode != 0, (r.stdout, r.stderr)
    assert "Fertig" not in r.stdout
    assert "visbox --version" in r.stderr and "Nächster Schritt" in r.stderr, r.stderr


def test_eine_halb_angelegte_umgebung_wird_ergaenzt(tmp_path):
    """Mangel 4b: erst scheitert venv (kein ensurepip), der zweite Lauf ergänzt pip und wird fertig."""
    r1, ziel, _ = _lauf(tmp_path, ensurepip=0)
    assert r1.returncode != 0 and "Nächster Schritt" in r1.stderr, (r1.stdout, r1.stderr)
    assert (ziel / "bin" / "python").exists() and not (ziel / "bin" / "pip-da").exists()
    r2, _, _ = _lauf(tmp_path, ensurepip=1)
    assert r2.returncode == 0, (r2.stdout, r2.stderr)
    assert "unvollständig" in r2.stdout, r2.stdout
    assert (ziel / "bin" / "pip-da").exists()


def test_ein_ziel_mit_python_aber_ohne_venv_wird_abgewiesen(tmp_path):
    ziel = tmp_path / "fremd"
    (ziel / "bin").mkdir(parents=True)
    (ziel / "bin" / "python").write_text("#!/bin/sh\nexit 0\n")
    (ziel / "bin" / "python").chmod(0o755)
    r, _, heim = _lauf(tmp_path, ziel=ziel)
    assert r.returncode == 2, (r.stdout, r.stderr)
    assert "keine Python-Umgebung" in r.stderr
    assert not (ziel / "pyvenv.cfg").exists()


@pytest.mark.parametrize("art", ["datei", "fremde-verknuepfung"])
def test_ein_fremder_befehl_visbox_wird_nicht_ersetzt(tmp_path, art):
    """Mangel 4c: liegt schon ein anderes ``~/.local/bin/visbox``, Satz und Ausgang 2, nichts angelegt."""
    heim = tmp_path / "heim"
    (heim / ".local" / "bin").mkdir(parents=True)
    befehl = heim / ".local" / "bin" / "visbox"
    if art == "datei":
        befehl.write_text("#!/bin/sh\necho fremd\n")
    else:
        befehl.symlink_to(tmp_path / "anderswo" / "visbox")
    vorher = os.readlink(befehl) if befehl.is_symlink() else befehl.read_text()
    r, ziel, _ = _lauf(tmp_path, heim=heim)
    assert r.returncode == 2, (r.stdout, r.stderr)
    assert "schon ein anderer Befehl visbox" in r.stderr and "Nächster Schritt" in r.stderr, r.stderr
    nachher = os.readlink(befehl) if befehl.is_symlink() else befehl.read_text()
    assert nachher == vorher
    assert not ziel.exists(), "erst geprüft, dann angelegt"


def test_der_zweite_lauf_laesst_die_eigene_verknuepfung_stehen(tmp_path):
    r1, ziel, heim = _lauf(tmp_path)
    assert r1.returncode == 0, r1.stderr
    befehl = heim / ".local" / "bin" / "visbox"
    vorher = os.lstat(befehl)
    time.sleep(0.05)
    r2, _, _ = _lauf(tmp_path)
    assert r2.returncode == 0, (r2.stdout, r2.stderr)
    nachher = os.lstat(befehl)
    assert (nachher.st_ino, nachher.st_mtime_ns) == (vorher.st_ino, vorher.st_mtime_ns)


@pytest.mark.parametrize("schritt", ["rechenumgebung", "wheel"])
def test_ein_pip_fehler_endet_mit_satz_und_naechstem_schritt(tmp_path, schritt):
    """Mangel 4d: kein Netz, falsche Prüfsumme: Satz mit nächstem Schritt statt nur Ausgang 1."""
    if schritt == "wheel":
        # erst die Rechen-Umgebung gelingen lassen, dann scheitert nur die Installation des Wheels
        ordner = _entpackt(tmp_path)
        text = (ordner / "install-linux.sh").read_text(encoding="utf-8")
        (ordner / "install-linux.sh").write_text(
            text.replace('-r "$hier/anforderungen-linux.txt"', '-r "$hier/anforderungen-linux.txt" --schein-gut'),
            encoding="utf-8")
        _SCHEIN = _SCHEIN_PYTHON.replace(
            'echo "$*" >> "$hier/pip.log"',
            'echo "$*" >> "$hier/pip.log"; case "$*" in *--schein-gut*) exit 0;; esac')
        r, _, _ = _lauf_mit(tmp_path, _SCHEIN, pip_rc=1, ordner=ordner)
        erwartet = "Visbox selbst liess sich nicht installieren"
    else:
        r, _, _ = _lauf(tmp_path, pip_rc=1)
        erwartet = "Rechen-Umgebung liess sich nicht installieren"
    assert r.returncode == 1, (r.stdout, r.stderr)
    assert erwartet in r.stderr and "Nächster Schritt" in r.stderr, r.stderr
    assert "Fertig" not in r.stdout


def _lauf_mit(tmp_path, schein_python, **kw):
    global _SCHEIN_PYTHON
    alt, _SCHEIN_PYTHON = _SCHEIN_PYTHON, schein_python
    try:
        return _lauf(tmp_path, **kw)
    finally:
        _SCHEIN_PYTHON = alt


# ============================================================== A1181 (Restmängel G-A1178 R2)
# Mangel 1: die Bauprobe hing an genau setuptools 78.1.1 im aufrufenden Python und war darum in der
# Repo-Prüfung (setuptools 79.0.1) und in jeder anderen Umgebung rot. Jetzt: der gewöhnliche Bau
# nimmt die vorhandene Fassung und nennt sie; nur ``--freigabe`` verlangt 78.1.1 (sonst Ausgang 2).
# Mangel 2: das Skript legte venv eines anderen Pythons über eine halb angelegte Umgebung.

def _setuptools_hier() -> str:
    return subprocess.run([sys.executable, "-c", "import setuptools; print(setuptools.__version__)"],
                          capture_output=True, text=True, check=True).stdout.strip()


def test_der_gewoehnliche_bau_nennt_die_setuptools_fassung(tmp_path):
    """Satz 1: gebaut wird mit der vorhandenen Fassung (welche es auch ist), und die Ausgabe nennt sie."""
    r = _baue(tmp_path)
    assert r.returncode == 0, r.stdout[-1500:] + r.stderr[-1500:]
    assert f"Bau mit setuptools {_setuptools_hier()}" in r.stdout, r.stdout
    assert (tmp_path / f"{NAME}.tar.gz").is_file()


@pytest.mark.parametrize("fassung", ["79.0.1", "82.0.1", ""], ids=["79.0.1", "82.0.1", "fehlt"])
def test_der_freigabe_bau_verlangt_genau_die_festgelegte_fassung(tmp_path, monkeypatch, capsys, fassung):
    """Satz 2: mit ``--freigabe`` und einer anderen (nachgebildeten) Fassung Ausgang 2, ein Satz mit
    der gefundenen und der verlangten Fassung, und kein Archiv."""
    modul = _werkzeug()
    monkeypatch.setattr(modul, "_setuptools_fassung", lambda: fassung)
    code = modul.main(["--freigabe", "--ausgabe", str(tmp_path / "aus")])
    fehler = capsys.readouterr().err
    assert code == 2, fehler
    assert f"setuptools {fassung or '(fehlt)'}" in fehler and modul.SETUPTOOLS in fehler, fehler
    assert "Nächster Schritt" in fehler, fehler
    assert not (tmp_path / "aus").exists() or not any((tmp_path / "aus").iterdir())


def test_der_freigabe_bau_baut_mit_der_festgelegten_fassung(tmp_path, monkeypatch, capsys):
    """Satz 2, Gegenstück: mit 78.1.1 (nachgebildet) baut ``--freigabe`` und nennt die Festlegung."""
    modul = _werkzeug()
    monkeypatch.setattr(modul, "_setuptools_fassung", lambda: modul.SETUPTOOLS)
    code = modul.main(["--freigabe", "--ausgabe", str(tmp_path)])
    aus = capsys.readouterr()
    assert code == 0, aus.err[-1500:]
    assert f"Bau mit setuptools {modul.SETUPTOOLS} (festgelegt für die Freigabe)" in aus.out, aus.out
    assert (tmp_path / f"{NAME}.tar.gz").is_file()


def test_ohne_freigabe_baut_auch_eine_andere_fassung(tmp_path, monkeypatch, capsys):
    """Satz 1 ohne Prozess: eine andere Fassung (nachgebildet) hält den gewöhnlichen Bau nicht auf."""
    modul = _werkzeug()
    monkeypatch.setattr(modul, "_setuptools_fassung", lambda: "79.0.1")
    code = modul.main(["--ausgabe", str(tmp_path)])
    aus = capsys.readouterr()
    assert code == 0, aus.err[-1500:]
    assert "Bau mit setuptools 79.0.1" in aus.out and "--freigabe" in aus.out, aus.out


def _schein_mit_lib() -> str:
    """Wie das Schein-Python oben, legt bei ``venv`` aber wie das echte Python lib/python3.11 an."""
    return _SCHEIN_PYTHON.replace('mkdir -p "$d/bin" &&', 'mkdir -p "$d/bin" "$d/lib/python3.11" &&')


def _halbe_umgebung(ziel: Path, cfg: str, lib: str | None) -> None:
    """Eine halb angelegte Umgebung wie nach ``python3.X -m venv --without-pip``: Python ohne pip."""
    (ziel / "bin").mkdir(parents=True)
    (ziel / "bin" / "python").write_text("#!/bin/sh\nexit 1\n")
    (ziel / "bin" / "python").chmod(0o755)
    (ziel / "pyvenv.cfg").write_text(cfg)
    if lib:
        (ziel / "lib" / f"python{lib}" / "site-packages").mkdir(parents=True)


def _summe(datei: Path) -> str:
    return hashlib.sha256(datei.read_bytes()).hexdigest()


@pytest.mark.parametrize("cfg, lib", [
    ("home = /opt/py\ninclude-system-site-packages = false\nversion = 3.12.13\n", "3.12"),
    ("home = /opt/py\nversion_info = 3.12.13.final.0\n", "3.12"),
    ("home = /opt/py\n", "3.12"),
], ids=["version", "version_info", "nur-lib"])
def test_eine_umgebung_anderer_fassung_wird_vor_jeder_aenderung_abgewiesen(tmp_path, cfg, lib):
    """Satz 3: die halbe Umgebung gehört zu 3.12, das Skript hat 3.11 gewählt. Ausgang 2 mit Satz
    (beide Fassungen, nächster Schritt), unter lib/ genau ein Ordner, pyvenv.cfg unverändert, und
    ein zweiter Lauf endet gleich."""
    ziel = tmp_path / "venv"
    _halbe_umgebung(ziel, cfg, lib)
    vorher = _summe(ziel / "pyvenv.cfg")
    ergebnisse = [_lauf_mit(tmp_path, _schein_mit_lib(), ziel=ziel)[0] for _ in range(2)]
    for r in ergebnisse:
        assert r.returncode == 2, (r.stdout, r.stderr)
        assert "Python 3.12" in r.stderr and "Python 3.11" in r.stderr, r.stderr
        assert "Nächster Schritt" in r.stderr and "--python" in r.stderr and "--ziel" in r.stderr, r.stderr
        assert sorted(p.name for p in (ziel / "lib").iterdir()) == ["python3.12"]
        assert _summe(ziel / "pyvenv.cfg") == vorher
    assert ergebnisse[0].stderr == ergebnisse[1].stderr
    assert not (tmp_path / "heim" / ".local" / "bin" / "visbox").exists()


def test_eine_halbe_umgebung_gleicher_fassung_wird_weiter_ergaenzt(tmp_path):
    """Satz 5: gleiche Fassung (3.11 in pyvenv.cfg und lib/) wird ergänzt, Ausgang 0, zweiter Lauf 0."""
    ziel = tmp_path / "venv"
    _halbe_umgebung(ziel, "home = /opt/py\nversion = 3.11.15\n", "3.11")
    r1, _, heim = _lauf_mit(tmp_path, _schein_mit_lib(), ziel=ziel)
    assert r1.returncode == 0, (r1.stdout, r1.stderr)
    assert "unvollständig" in r1.stdout, r1.stdout
    befehl = heim / ".local" / "bin" / "visbox"
    vorher = os.lstat(befehl)
    r2, _, _ = _lauf_mit(tmp_path, _schein_mit_lib(), ziel=ziel)
    assert r2.returncode == 0, (r2.stdout, r2.stderr)
    assert (os.lstat(befehl).st_ino, os.lstat(befehl).st_mtime_ns) == (vorher.st_ino, vorher.st_mtime_ns)
    assert sorted(p.name for p in (ziel / "lib").iterdir()) == ["python3.11"]


def test_eine_schon_gemischte_umgebung_wird_abgewiesen_auch_bei_passender_fassung(tmp_path):
    """Gegenprobe A1181: eine Umgebung, die das alte Skript schon gemischt hat (lib/python3.11 und
    lib/python3.12), wird nicht weiter ergänzt, auch wenn pyvenv.cfg zur gewählten Fassung passt."""
    ziel = tmp_path / "venv"
    _halbe_umgebung(ziel, "home = /opt/py\nversion = 3.11.15\n", "3.11")
    (ziel / "lib" / "python3.12" / "site-packages").mkdir(parents=True)
    vorher = _summe(ziel / "pyvenv.cfg")
    r, _, _ = _lauf_mit(tmp_path, _schein_mit_lib(), ziel=ziel)
    assert r.returncode == 2, (r.stdout, r.stderr)
    assert "gemischt" in r.stderr and "3.11" in r.stderr and "3.12" in r.stderr, r.stderr
    assert "Nächster Schritt" in r.stderr and "--ziel" in r.stderr, r.stderr
    assert _summe(ziel / "pyvenv.cfg") == vorher
    assert sorted(p.name for p in (ziel / "lib").iterdir()) == ["python3.11", "python3.12"]
