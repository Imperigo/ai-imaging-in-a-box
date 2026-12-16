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
import urllib.request
from pathlib import Path

import pytest

WURZEL = Path(__file__).resolve().parents[1]
FASSUNG = tomllib.loads((WURZEL / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
WERKZEUG = WURZEL / "tools" / "linux_paket.py"
LINUX = WURZEL / "packaging" / "linux"
NAME = f"visbox-{FASSUNG}-linux-x86_64"
INHALT = {f"visbox-{FASSUNG}-py3-none-any.whl", "install-linux.sh", "anforderungen-linux.txt",
          "LIESMICH-LINUX.txt"}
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


def test_skript_und_anforderungen_nennen_keinen_fremden_rechner():
    for datei in ("install-linux.sh", "anforderungen-linux.txt"):
        text = (LINUX / datei).read_text(encoding="utf-8")
        assert re.findall(r"https?://\S+", text) == [], datei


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


@pytest.mark.parametrize("art", ["system", "maschine", "python", "root"])
def test_das_skript_weist_ab_mit_satz_und_ausgang_zwei(tmp_path, art):
    kw = {"system": {"uname_s": "Darwin"}, "maschine": {"uname_m": "aarch64"},
          "python": {"py": "3.10"}, "root": {"uid": "0"}}[art]
    r = _skript(tmp_path, **kw)
    assert r.returncode == 2, (r.stdout, r.stderr)
    assert r.stderr.strip(), "Abweisung ohne Satz"
    assert not (tmp_path / "venv").exists(), "abgewiesen, aber trotzdem etwas angelegt"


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
