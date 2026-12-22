"""A1380 «Proben stören sich nicht»: keine Probe legt eine Kopie der Fläche in den Quellbaum.

**Ursache.** ``test_a1177_ein_befehl`` fragte seine frische venv, wo ``aiimaging`` liegt, und kopierte Fläche und
Werkzeuge daneben nach ``_beilage/``. Mit ``PYTHONPATH=src`` (so fährt der Heim-PC) antwortete sie mit dem Quellbaum:
Die Kopie lag dann unter ``src/aiimaging/_beilage/`` und blieb. Danach scheiterten der zweite Lauf und
``test_a1180_beenden`` am vorhandenen Ordner, und jede Probe, die den Quellbaum durchsucht, fand alles doppelt.

Gefahren wird an einer Kopie des Repos in ``tmp_path``: Auch rot berührt diese Datei den Quellbaum nicht.
"""
import importlib.util
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import test_readme

WURZEL = Path(__file__).resolve().parents[1]
OHNE = shutil.ignore_patterns("__pycache__", "*.pyc", "_beilage", "*.egg-info")

#: Die Proben, die den Quellbaum durchsuchen, und je ein echter Verstoss, den sie finden müssen.
SUCHPROBEN = {
    "test_a1338_einstellungen.py::test_es_gibt_nur_einen_weg_der_einstellungen_einer_bestehenden_mappe_schreibt":
        'def f(p, neu):\n    p["einstellungen"] = neu\n',
    "test_oberflaeche.py::test_der_kern_weiss_von_der_flaeche_nichts":
        "import oberflaeche\n",
    "test_runde11_einlass.py::test_keine_weitere_handkopie_der_feldnamen_im_paket":
        'FELDER = ("ifc_path", "glb_path")\n',
}


@pytest.fixture
def repo(tmp_path) -> Path:
    """Eine Kopie des Repos, ohne ``_beilage/``."""
    ziel = tmp_path / "repo"
    ziel.mkdir()
    for name in ("src", "oberflaeche", "tools", "tests"):
        shutil.copytree(WURZEL / name, ziel / name, ignore=OHNE, symlinks=True)
    for datei in ("pyproject.toml", "README.md"):
        shutil.copy2(WURZEL / datei, ziel / datei)
    return ziel


def _beilage_liegen_lassen(repo: Path) -> None:
    """Der Zustand, den die Probe vor A1380 am Heim-PC hinterliess."""
    for name in ("oberflaeche", "tools"):
        shutil.copytree(repo / name, repo / "src" / "aiimaging" / "_beilage" / name, ignore=OHNE)


def _fahre(repo: Path, probe: str) -> subprocess.CompletedProcess:
    env = {**os.environ, "PYTHONPATH": str(repo / "src"), "PYTHONDONTWRITEBYTECODE": "1"}
    return subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", f"tests/{probe}"],
                          cwd=repo, env=env, capture_output=True, text=True, timeout=120)


# ------------------------------------------------------------------ Satz 1: die Kopie liegt nie im Quellbaum

def _a1177(repo: Path):
    """``test_a1177_ein_befehl`` aus der Kopie geladen: sein Repo ist damit die Kopie."""
    spez = importlib.util.spec_from_file_location("a1177_der_kopie", repo / "tests" / "test_a1177_ein_befehl.py")
    modul = importlib.util.module_from_spec(spez)
    spez.loader.exec_module(modul)
    assert modul.WURZEL == repo.resolve()
    return modul


@pytest.mark.parametrize("liegt_schon", [False, True], ids=["sauber", "Ordner liegt noch"])
def test_die_beilage_liegt_in_der_venv_auch_mit_pythonpath_auf_den_quellbaum(repo, tmp_path, monkeypatch, liegt_schon):
    """Der Weg des Heim-PC: ``PYTHONPATH=src``. Was in ``tmp_path`` liegt, ist auch nach einem Abbruch nicht im
    Quellbaum, und zwei Läufe zugleich haben je ihren eigenen Ordner."""
    if liegt_schon:
        _beilage_liegen_lassen(repo)
    monkeypatch.setenv("PYTHONPATH", str(repo / "src"))
    vorher = sorted((repo / "src").rglob("*"))
    m = _a1177(repo)
    (tmp_path / "venv").mkdir()
    python = m._baue_venv(tmp_path / "venv" / "v", mit_beilage=True)
    assert sorted((repo / "src").rglob("*")) == vorher, "die Probe hat den Quellbaum verändert"
    paket = m._paketordner(python)
    assert paket.is_relative_to((tmp_path / "venv").resolve()), f"aiimaging kommt nicht aus der venv: {paket}"
    assert (paket / "_beilage" / "oberflaeche" / "server.py").is_file()
    assert (paket / "_beilage" / "tools" / "abholen.py").is_file()


def test_die_probe_mit_der_beilage_laeuft_mit_pythonpath_auf_den_quellbaum_durch(repo):
    """Der ganze Weg: eine Probe aus ``test_a1177_ein_befehl``, die in der Beilage der venv eine Datei versteckt."""
    vorher = sorted((repo / "src").rglob("*"))
    r = _fahre(repo, "test_a1177_ein_befehl.py::test_fehlt_nur_der_abholer_hilft_der_satz_mit_ohne_abholer")
    assert r.returncode == 0 and "1 passed" in r.stdout, r.stdout[-1500:]
    assert sorted((repo / "src").rglob("*")) == vorher, "die Probe hat den Quellbaum verändert"


# ------------------------------------------------------------------ Satz 2: die Suchproben

@pytest.mark.parametrize("liegt", [False, True], ids=["ohne Ordner", "mit Ordner"])
@pytest.mark.parametrize("probe", SUCHPROBEN, ids=lambda p: p.split(".py")[0])
def test_die_suchprobe_uebersieht_nur_den_ordner_und_findet_den_echten_verstoss(repo, probe, liegt):
    if liegt:
        _beilage_liegen_lassen(repo)
    gut = _fahre(repo, probe)
    assert gut.returncode == 0 and "1 passed" in gut.stdout, gut.stdout[-1500:]
    (repo / "src" / "aiimaging" / "a1380_verstoss.py").write_text(SUCHPROBEN[probe], encoding="utf-8")
    schlecht = _fahre(repo, probe)
    assert schlecht.returncode == 1 and "1 failed" in schlecht.stdout, schlecht.stdout[-1500:]


def test_die_testzahl_zaehlt_faelle_ueber_den_ordner_nicht_mit(tmp_path, monkeypatch):
    """Drei Proben haben je Quelldatei einen Fall; mit dem Ordner zählte die Sammlung 246 Fälle zu viel."""
    paket = tmp_path / "src" / "aiimaging"
    (paket / "_beilage" / "tools").mkdir(parents=True)
    for datei in ("a.py", "b.py", "_beilage/tools/c.py"):
        (paket / datei).write_text("", encoding="utf-8")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_x.py").write_text(
        "import pathlib, pytest\n"
        "D = sorted(pathlib.Path('src').rglob('*.py'))\n"
        "@pytest.mark.parametrize('d', D)\n"
        "def test_je_datei(d): pass\n"
        "def test_ohne(): pass\n", encoding="utf-8")
    monkeypatch.setattr(test_readme, "WURZEL", tmp_path)
    assert test_readme._gesammelte_testzahl() == 3


def test_der_ordner_ist_nie_eingecheckt():
    """Die Suchproben übersehen ``_beilage/``: Darum darf dort nie Quelltext des Repos liegen."""
    r = subprocess.run(["git", "-C", str(WURZEL), "ls-files", "src/aiimaging/_beilage"], capture_output=True, text=True)
    if r.returncode != 0:
        pytest.skip("kein Git-Checkout")
    assert r.stdout == "", r.stdout
