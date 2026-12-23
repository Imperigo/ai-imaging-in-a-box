"""A1300 «Prüflauf kommt durch»: Die Teile der Prüfung ergeben zusammen die ganze Sammlung.

Geprüft wird zweierlei. Erstens die Aufteilung aus ``tools/proben_teil.py``: Jede Probendatei
unter ``tests/`` steht in genau einem Teil, auch eine neue, die niemand irgendwo eingetragen hat.
Zweitens die Datei ``.github/workflows/pruefung.yml``: Ihre Befehle werden hier wirklich
ausgeführt, mit Attrappen statt GitHub, damit ein leerer Teil oder ein abgebrochener Teil nicht
grün durchgeht.
"""
from __future__ import annotations

import importlib.util
import os
import re
import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path

import pytest
import yaml

WURZEL = Path(__file__).resolve().parents[1]
WERKZEUG = WURZEL / "tools" / "proben_teil.py"
ABLAUF = WURZEL / ".github" / "workflows" / "pruefung.yml"
VON = 10


def _werkzeug():
    spec = importlib.util.spec_from_file_location("proben_teil", WERKZEUG)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


def _alle_probendateien(wurzel: Path) -> set[str]:
    """Unabhängig vom Werkzeug gesammelt, nach den Vorgabemustern von pytest."""
    ordner = wurzel / "tests"
    return {
        p.relative_to(wurzel).as_posix()
        for muster in ("test_*.py", "*_test.py")
        for p in ordner.rglob(muster)
    }


def _maengel(teile: list[list[str]], alle: set[str]) -> tuple[list[str], list[str]]:
    """(fehlende, doppelte) Dateien der Aufteilung gegenüber ``alle``."""
    zahl = Counter(d for teil in teile for d in teil)
    return sorted(alle - set(zahl)), sorted(d for d, n in zahl.items() if n > 1)


def _cli(wurzel: Path, *argumente: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(wurzel / "tools" / "proben_teil.py"), *argumente],
        capture_output=True, text=True, timeout=60,
    )


def _teile_per_cli(wurzel: Path) -> list[list[str]]:
    teile = []
    for nr in range(1, VON + 1):
        lauf = _cli(wurzel, str(nr), str(VON))
        assert lauf.returncode == 0, lauf.stderr
        teile.append(lauf.stdout.splitlines())
    return teile


# --------------------------------------------------------------------------------------
# Die Aufteilung
# --------------------------------------------------------------------------------------

def test_jede_probendatei_laeuft_in_genau_einem_teil():
    teile = _teile_per_cli(WURZEL)
    assert all(teile), "ein Teil ohne Dateien"
    assert _maengel(teile, _alle_probendateien(WURZEL)) == ([], [])
    assert set().union(*teile) == _alle_probendateien(WURZEL), "ein Teil nennt Fremdes"


def test_die_pruefung_findet_eine_fehlende_und_eine_doppelte_datei():
    teile = _teile_per_cli(WURZEL)
    alle = _alle_probendateien(WURZEL)
    fehlend = teile[0].pop()
    doppelt = teile[1][0]
    teile[2].append(doppelt)
    assert _maengel(teile, alle) == ([fehlend], [doppelt])


def test_eine_neue_probendatei_kommt_ohne_pflege_in_genau_einen_teil(tmp_path):
    (tmp_path / "tools").mkdir()
    shutil.copy(WERKZEUG, tmp_path / "tools" / "proben_teil.py")
    (tmp_path / "tests" / "unter").mkdir(parents=True)
    for i in range(VON + 1):  # sonst bliebe ein Teil leer
        (tmp_path / "tests" / f"test_alt_{i}.py").write_text("", encoding="utf-8")
    (tmp_path / "tests" / "conftest.py").write_text("", encoding="utf-8")
    vorher = _teile_per_cli(tmp_path)

    neu = {"tests/test_neu.py", "tests/unter/test_tief.py", "tests/unter/hinten_test.py"}
    for name in neu:
        (tmp_path / name).write_text("", encoding="utf-8")
    nachher = _teile_per_cli(tmp_path)

    assert _maengel(nachher, _alle_probendateien(tmp_path)) == ([], [])
    assert set().union(*nachher) - set().union(*vorher) == neu
    assert "tests/conftest.py" not in set().union(*nachher)


def test_verborgene_ordner_zaehlen_so_wenig_wie_bei_pytest(tmp_path):
    (tmp_path / "tests" / ".alt").mkdir(parents=True)
    (tmp_path / "tests" / ".alt" / "test_versteckt.py").write_text("", encoding="utf-8")
    (tmp_path / "tests" / "test_da.py").write_text("", encoding="utf-8")
    assert _werkzeug().probendateien(tmp_path) == ["tests/test_da.py"]


def test_ein_unlesbarer_ordner_bricht_ab_statt_dateien_zu_verlieren(tmp_path, monkeypatch):
    (tmp_path / "tests" / "zu").mkdir(parents=True)
    (tmp_path / "tests" / "test_da.py").write_text("", encoding="utf-8")
    echt = os.scandir

    def gesperrt(pfad="."):
        if Path(pfad).name == "zu":
            raise PermissionError(13, "gesperrt", str(pfad))
        return echt(pfad)

    monkeypatch.setattr(os, "scandir", gesperrt)
    with pytest.raises(PermissionError):
        _werkzeug().probendateien(tmp_path)


def test_die_langen_dateien_liegen_nach_gewicht_getrennt():
    werkzeug = _werkzeug()
    vorhanden = _alle_probendateien(WURZEL)
    lang = sorted(
        (d for d in werkzeug.GEWICHTE if d in vorhanden),
        key=lambda d: (-werkzeug.GEWICHTE[d], d),
    )[:VON]
    assert len(lang) == VON
    teile = werkzeug.teile(VON, WURZEL)
    assert [sum(d in teil for d in lang) for teil in teile] == [1] * VON


def test_im_teil_bleibt_die_reihenfolge_der_ganzen_sammlung():
    for teil in _teile_per_cli(WURZEL):
        assert teil == sorted(teil, key=lambda d: Path(d).parts)


@pytest.mark.parametrize("argumente", [("0", "4"), ("5", "4"), ("1", "0"), ("a", "4"), ("1",)])
def test_falscher_aufruf_bricht_ab_und_druckt_keine_datei(argumente):
    assert WERKZEUG.is_file()
    lauf = _cli(WURZEL, *argumente)
    assert lauf.returncode != 0
    assert lauf.stdout == ""


def test_ohne_probendateien_bricht_das_werkzeug_ab(tmp_path):
    (tmp_path / "tools").mkdir()
    (tmp_path / "tests").mkdir()
    shutil.copy(WERKZEUG, tmp_path / "tools" / "proben_teil.py")
    lauf = _cli(tmp_path, "1", "4")
    assert lauf.returncode != 0
    assert lauf.stdout == ""


# --------------------------------------------------------------------------------------
# Die Prüfstrecke
# --------------------------------------------------------------------------------------

def _jobs() -> dict:
    return yaml.safe_load(ABLAUF.read_text(encoding="utf-8"))["jobs"]


def _schritt(job: dict, name: str) -> dict:
    return next(s for s in job["steps"] if s.get("name") == name)


def test_der_probenlauf_ist_in_vier_teile_geteilt_und_keiner_bricht_die_anderen_ab():
    job = _jobs()["proben"]
    assert job["strategy"]["fail-fast"] is False
    assert job["strategy"]["matrix"] == {"teil": [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14]}
    assert "max-parallel" not in job["strategy"]
    assert job["timeout-minutes"] == 15
    assert "if" not in job and "continue-on-error" not in job
    schritt = _schritt(job, "Die Proben")
    assert schritt["env"] == {"AIIMAGING_STILPROBE_PFLICHT": "1"}
    assert "if" not in schritt and "continue-on-error" not in schritt
    assert "python tools/proben_teil.py ${{ matrix.teil }} ${{ strategy.job-total }}" in schritt["run"]
    assert not re.search(r"--deselect|--ignore| -k | -m ['\"]|-x\b", schritt["run"].split("pytest", 1)[1])


def _probenschritt_fahren(tmp_path: Path, werkzeug_ausgang: int, werkzeug_druckt: str,
                          pytest_ausgang: int = 0) -> tuple[int, list[str], str]:
    """Der Befehl «Die Proben» mit einer Attrappe als ``python``. (Ausgang, pytest-Aufrufe, Ausgabe)."""
    text = _schritt(_jobs()["proben"], "Die Proben")["run"].replace("${{ matrix.teil }}", "2").replace("${{ strategy.job-total }}", str(VON))
    attrappe = tmp_path / "bin" / "python"
    attrappe.parent.mkdir()
    attrappe.write_text(
        "#!/bin/bash\n"
        'if [ "$1" = "tools/proben_teil.py" ]; then\n'
        f"  printf '%s' '{werkzeug_druckt}'; exit {werkzeug_ausgang}\n"
        "fi\n"
        'z="$1 $2 $3 $4"; shift 4; for d in "$@"; do case "$d" in -o|junit_family=*|--junitxml=*) continue;; esac; z="$z <$d>"; done; echo "$z" >> aufrufe.txt\n'
        'echo "FAILED tests/test_x.py::test_y - rot"\n'
        f"exit {pytest_ausgang}\n",
        encoding="utf-8",
    )
    attrappe.chmod(0o755)
    umgebung = dict(os.environ, PATH=f"{attrappe.parent}{os.pathsep}{os.environ['PATH']}")
    lauf = subprocess.run(  # dieselben Schalter wie GitHub bei «shell: bash»
        ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", text],
        cwd=tmp_path, env=umgebung, capture_output=True, text=True, timeout=60,
    )
    protokoll = tmp_path / "aufrufe.txt"
    aufrufe = protokoll.read_text(encoding="utf-8").splitlines() if protokoll.exists() else []
    return lauf.returncode, aufrufe, lauf.stdout


@pytest.mark.skipif(shutil.which("bash") is None, reason="ohne bash")
def test_der_teil_faehrt_genau_seine_dateien(tmp_path):
    ausgang, aufrufe, _ = _probenschritt_fahren(tmp_path, 0, "tests/test_a.py\ntests/test_b.py\n")
    assert ausgang == 0
    assert aufrufe == ["-m pytest -q -rf <tests/test_a.py> <tests/test_b.py>"]


@pytest.mark.skipif(shutil.which("bash") is None, reason="ohne bash")
def test_dateinamen_kommen_woertlich_bei_pytest_an(tmp_path):
    """Die Shell darf aus ``test_[1].py`` nicht ``test_1.py`` machen: Die erste liefe nie."""
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_1.py").write_text("", encoding="utf-8")
    ausgang, aufrufe, _ = _probenschritt_fahren(tmp_path, 0, "tests/test_[1].py\ntests/test_a b.py\n")
    assert ausgang == 0
    assert aufrufe == ["-m pytest -q -rf <tests/test_[1].py> <tests/test_a b.py>"]


@pytest.mark.skipif(shutil.which("bash") is None, reason="ohne bash")
@pytest.mark.parametrize("ausgang_werkzeug, druckt", [(1, ""), (1, "tests/test_a.py\n"), (0, "")])
def test_ohne_dateiliste_faehrt_pytest_nicht_und_der_teil_ist_rot(tmp_path, ausgang_werkzeug, druckt):
    """Ein pytest ohne Dateinamen führe die ganze Sammlung und liefe wieder in die Zeitgrenze."""
    ausgang, aufrufe, _ = _probenschritt_fahren(tmp_path, ausgang_werkzeug, druckt)
    assert ausgang != 0
    assert aufrufe == []


@pytest.mark.skipif(shutil.which("bash") is None, reason="ohne bash")
def test_ein_roter_teil_ist_rot_und_nennt_die_probe_als_hinweis(tmp_path):
    ausgang, _, ausgabe = _probenschritt_fahren(tmp_path, 0, "tests/test_x.py\n", pytest_ausgang=1)
    assert ausgang != 0
    assert "::error::FAILED tests/test_x.py::test_y - rot" in ausgabe


@pytest.mark.skipif(shutil.which("bash") is None, reason="ohne bash")
@pytest.mark.parametrize("ergebnis, gruen", [
    ("success", True), ("failure", False), ("cancelled", False), ("skipped", False), ("", False),
])
def test_der_letzte_job_ist_nur_bei_vier_gruenen_teilen_gruen(ergebnis, gruen):
    job = next(j for j in _jobs().values() if j.get("name") == "Proben")
    assert job["needs"] in ("proben", ["proben"])
    assert job["if"] == "always()"
    assert "continue-on-error" not in job
    (schritt,) = job["steps"]
    assert "if" not in schritt and "continue-on-error" not in schritt
    assert schritt["env"] == {"ERGEBNIS": "${{ needs.proben.result }}"}
    lauf = subprocess.run(
        ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", schritt["run"]],
        env=dict(os.environ, ERGEBNIS=ergebnis), capture_output=True, text=True, timeout=60,
    )
    assert (lauf.returncode == 0) is gruen
