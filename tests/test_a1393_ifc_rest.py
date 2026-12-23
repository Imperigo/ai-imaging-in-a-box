"""A1518 «Halber Bau bleibt nicht liegen»: Ein hart beendetes Einrichten der IFC-Umgebung lässt keinen Rest liegen.

A1406 baut sie in einem Ordner «.entpackt-…» neben ihrem Platz, A1393 räumte solche Ordner nur unter ``blender/``.
Wurde ein Lauf dort hart beendet (Strom weg, KILL), blieben rund 270 MB für immer liegen.

Gefahren wird der echte ``holen`` in eigenen Prozessen; nur ``venv`` und ``pip`` sind Stellvertreter.
"""
from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from aiimaging import bausteine as B

KIND = """
import subprocess, sys, time
from pathlib import Path
from aiimaging import bausteine as B

ordner, halt = Path(sys.argv[1]), sys.argv[2]

def halten(stelle):
    if stelle == halt:
        print("BEREIT", flush=True)
        time.sleep(60) if len(sys.argv) < 4 else sys.stdin.readline()

SCHREIBT = '''
import sys, time
from pathlib import Path
ziel = Path(sys.argv[1])
for i in range(3000):
    ziel.mkdir(parents=True, exist_ok=True)
    (ziel / str(i % 50)).write_text("x")
    time.sleep(0.01)
'''

def ausfuehren(befehl, *a, **k):
    rc = 0
    if "venv" in befehl:
        ort = Path(befehl[-1])
        (ort / "bin").mkdir(parents=True)
        (ort / "bin" / "python").write_text("#!/bin/sh\\n")
        (ort / "bin" / "python").chmod(0o755)
        (ort / "pyvenv.cfg").write_text("home = x\\n")
        if halt == "venv":       # wie die Einrichtung von pip: ein eigener Prozess, der weiterschreibt
            subprocess.Popen([sys.executable, "-c", SCHREIBT, str(ort / "lib" / "tief")], stdin=k["stdin"] if "stdin" in k else None)
            while not (ort / "lib" / "tief" / "9").exists():
                time.sleep(0.01)
        halten("venv")
    elif "--version" in befehl:
        halten("pruefen")
    elif "install" in befehl:
        (Path(befehl[0]).parents[1] / "lib").mkdir(exist_ok=True)
        halten("pip")
        if halt == "scheitern":
            return subprocess.CompletedProcess(befehl, 1, "", "kein Netz")
        (Path(befehl[0]).parents[1] / "lib" / "fertig").touch()
    elif "-c" in befehl:
        rc = int(not (Path(befehl[0]).parents[1] / "lib" / "fertig").exists())
    return subprocess.CompletedProcess(befehl, rc, "", "")

if halt == "anlegen":
    echt = B.tempfile.mkdtemp
    def mkdtemp(*a, **k):
        d = echt(*a, **k)
        if k.get("prefix") == ".entpackt-":
            halten("anlegen")
        return d
    B.tempfile.mkdtemp = mkdtemp
if halt == "eingesetzt":
    echt_um = B.os.rename
    def rename(von, nach):
        echt_um(von, nach)
        if Path(nach) == ordner / "ifc-venv":
            halten("eingesetzt")
    B.os.rename = rename

B.GEHOLT = ("ifc",)
sys.exit(B.holen(B.Lauf(ordner=ordner, dateien=(), ausfuehren=ausfuehren)))
"""


def _lauf(ordner: Path, halt: str, *mehr: str) -> list[str]:
    quelle = Path(B.__file__).resolve().parents[1]      # der Kindprozess kennt den Suchweg der Proben nicht
    return [sys.executable, "-c", f"import sys; sys.path.insert(0, {str(quelle)!r})\n{KIND}", str(ordner), halt, *mehr]


def _bis_bereit(p: subprocess.Popen) -> None:
    assert any("BEREIT" in z for z in p.stdout), "der Lauf kam nie an die Stelle"


def _reste(ordner: Path) -> list[str]:
    return sorted(p.name for p in ordner.glob(".entpackt-*"))


def _hol(ordner: Path, halt: str = "") -> subprocess.CompletedProcess:
    return subprocess.run(_lauf(ordner, halt), capture_output=True, text=True, timeout=60)


# ------------------------------------------------------------------------------------- Satz 1
@pytest.mark.parametrize("stelle", ["anlegen", "venv", "pruefen", "pip", "eingesetzt"])
def test_nach_einem_harten_ende_raeumt_der_naechste_lauf_den_halben_bau_weg(tmp_path, stelle):
    ordner = tmp_path / "bausteine"
    with subprocess.Popen(_lauf(ordner, stelle), stdout=subprocess.PIPE, text=True) as p:
        _bis_bereit(p)
        p.kill()
        p.stdout.close()
    assert len(_reste(ordner)) == 1, "es blieb gar nichts liegen, die Probe prüft nichts"
    r = _hol(ordner)
    assert r.returncode == 0, r.stdout + r.stderr
    time.sleep(0.3)                          # schriebe noch jemand hinein, stünde der Ordner jetzt wieder da
    assert _reste(ordner) == [] and "vielleicht der Rest" not in r.stdout
    assert (ordner / "ifc-venv" / "lib" / "fertig").exists()
    assert not list(ordner.glob("ifc-venv-alt*"))


# ------------------------------------------------------------------------------------- Satz 2
def test_was_ein_anderes_fenster_gerade_einrichtet_bleibt_und_wird_fertig(tmp_path):
    ordner = tmp_path / "bausteine"
    with subprocess.Popen(_lauf(ordner, "pip", "auf Zeichen"), stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as p:
        _bis_bereit(p)
        vorher = _reste(ordner)
        r = _hol(ordner)
        assert r.returncode == 3 and "ein anderer Lauf von Visbox richtet die IFC-Umgebung gerade ein" in r.stderr, r.stderr
        assert B.ifc_aufraeumen(ordner) == ""
        assert _reste(ordner) == vorher and len(vorher) == 1
        aus, _ = p.communicate("weiter\n", timeout=60)
    assert p.returncode == 0, aus
    assert _reste(ordner) == [] and (ordner / "ifc-venv" / "lib" / "fertig").exists()


def test_auch_wer_anderswo_abbricht_raeumt_den_laufenden_bau_nicht_weg(tmp_path, monkeypatch):
    ordner = tmp_path / "visbox" / "bausteine"
    with subprocess.Popen(_lauf(ordner, "pip"), stdout=subprocess.PIPE, text=True) as p:
        _bis_bereit(p)
        vorher = _reste(ordner)

        def abbruch(_lauf):
            raise KeyboardInterrupt
        monkeypatch.setattr(B, "datenordner", lambda: tmp_path)
        monkeypatch.setattr(B, "holen", abbruch)
        assert B.main([]) == 130
        assert _reste(ordner) == vorher and len(vorher) == 1
        p.kill()
        p.stdout.close()


def test_kann_das_laufwerk_nicht_sperren_wird_eingerichtet_aber_nichts_geraeumt(tmp_path, monkeypatch):
    """Ohne Sperre wüsste niemand, ob der Ordner noch gebraucht wird."""
    rest = _rest(tmp_path)

    def flock(*_a):
        raise OSError(9, "geht hier nicht")
    monkeypatch.setattr(B.fcntl, "flock", flock)
    assert B.ifc_aufraeumen(tmp_path) == "" and rest.is_dir()
    with B._ifc_sperre(tmp_path) as frei:
        assert frei is False


# ------------------------------------------------------------------------------------- Satz 3
def _rest(ordner: Path, name: str = "abcd_123", marke: str | None = "0a" * 16) -> Path:
    """Ein halber Bau, wie ihn ein beendeter Lauf liegen lässt."""
    roh = ordner / f".entpackt-{name}"
    (roh / "ifc-venv" / "bin").mkdir(parents=True)
    (roh / "ifc-venv" / "pyvenv.cfg").write_text("home = x\n")
    if marke is not None:
        (roh / B.RHINO_MARKE).write_text(marke)
    return roh


def test_ein_eigener_rest_kommt_weg_und_ein_verweis_darin_wird_nicht_verfolgt(tmp_path):
    eigene = tmp_path / "eigene"
    eigene.mkdir()
    (eigene / "foto.jpg").write_text("bleibt")
    ordner = tmp_path / "bausteine"
    roh = _rest(ordner)
    (roh / "ifc-venv" / "lib").symlink_to(eigene, target_is_directory=True)
    assert B.ifc_aufraeumen(ordner) == ""
    assert not os.path.lexists(roh) and (eigene / "foto.jpg").read_text() == "bleibt"


@pytest.mark.parametrize("art", ["Datei daneben", "Datei darin", "fremdes Kennzeichen", "Kennzeichen als Verweis",
                                 "Umgebung als Verweis"])
def test_liegt_etwas_fremdes_darin_bleibt_der_ordner_und_wird_genannt(tmp_path, art):
    ordner, eigene = tmp_path / "bausteine", tmp_path / "eigene"
    (eigene / "bin").mkdir(parents=True)
    (eigene / "marke").write_text("0a" * 16)
    roh = _rest(ordner, marke="von Hand" if art == "fremdes Kennzeichen" else None if art == "Kennzeichen als Verweis" else "0a" * 16)
    if art == "Datei daneben":
        (roh / "plan.pdf").write_text("bleibt")
    elif art == "Datei darin":
        (roh / "ifc-venv" / "plan.pdf").write_text("bleibt")
    elif art == "Kennzeichen als Verweis":
        (roh / B.RHINO_MARKE).symlink_to(eigene / "marke")
    elif art == "Umgebung als Verweis":
        (roh / "ifc-venv").rename(tmp_path / "weg")
        (roh / "ifc-venv").symlink_to(eigene, target_is_directory=True)

    def alles():
        return sorted(str(p) for o in (ordner, eigene) for p in o.rglob("*"))
    vorher = alles()
    assert f"«{roh.name}»" in B.ifc_aufraeumen(ordner)
    assert alles() == vorher


def test_was_nur_aehnlich_heisst_oder_ein_verweis_ist_bleibt_ohne_ein_wort(tmp_path):
    ordner = tmp_path / "bausteine"
    aehnlich = _rest(ordner, "fotos")
    ziel = _rest(tmp_path / "anderswo")
    (ordner / ".entpackt-verweis1").symlink_to(ziel, target_is_directory=True)
    (ordner / ".entpackt-datei_12").write_text("bleibt")
    assert B.ifc_aufraeumen(ordner) == ""
    assert aehnlich.is_dir() and (ziel / "ifc-venv" / "pyvenv.cfg").exists()
    assert (ordner / ".entpackt-verweis1").is_symlink() and (ordner / ".entpackt-datei_12").exists()


# ------------------------------------------------------------------------------------- Satz 4
def test_ein_alter_rest_ohne_kennzeichen_wird_einmal_je_lauf_genannt_und_bleibt(tmp_path):
    ordner = tmp_path / "bausteine"
    alt = _rest(ordner, marke=None)
    r = _hol(ordner)
    assert r.returncode == 0, r.stdout + r.stderr
    assert r.stdout.count(alt.name) == 1 and "gelöscht wird dort nichts" in r.stdout
    assert (alt / "ifc-venv" / "pyvenv.cfg").exists() and (ordner / "ifc-venv" / "lib" / "fertig").exists()


def test_scheitert_das_einrichten_bleibt_ebenfalls_nichts_liegen(tmp_path):
    ordner = tmp_path / "bausteine"
    r = _hol(ordner, "scheitern")
    assert r.returncode == 3 and "kein Netz" in r.stderr
    assert _reste(ordner) == [] and not (ordner / "ifc-venv").exists()
