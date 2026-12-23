"""A1507 «Unterordner zählen mit»: Im halben Ordner des Rhino-Lesers löscht Visbox nur, was sie Datei für Datei kennt.

Befunde H1 bis H3 der Gegenlesung zu A1465: Geprüft wurde nur die oberste Ebene; was jemand tiefer hineinlegte, fiel ohne
Satz weg. Kein Netz ausser 127.0.0.1; Paketindex und Wheel sind die aus A1365.
"""
from __future__ import annotations

import dataclasses
import json
import os
import shutil
import signal
import subprocess
import sys
import time
import zipfile
from pathlib import Path

import pytest
import test_a1206_bausteine as t
import test_a1365_rhino_leser as r
import test_a1390_leser_restfaelle as v
import test_a1465_kennzeichen as k

from aiimaging import bausteine as B

server, _platz, heim, index = t.server, t._platz, r.heim, r.index
pytestmark = r.pytestmark
NEU = "3dm-venv-neu"
BIB = f"lib/python3.{sys.version_info[1]}/site-packages"


def _neu() -> Path:
    return t._ordner() / NEU


def _hart_nach(index, monkeypatch, wort: str) -> None:
    """Visbox endet hart, gleich nachdem der Schritt mit ``wort`` im Aufruf fertig ist."""
    def ausfuehren(argv, **kw):
        aus = subprocess.run(argv, **kw)
        if wort in argv:
            v._hart()
        return aus
    lauf = r._nur_rhino(index, monkeypatch, ausfuehren=ausfuehren)
    assert v._im_kind(lambda: B.holen(lauf)) == -signal.SIGKILL


@pytest.fixture()
def rest(index, heim, monkeypatch):
    """Der halbe Ordner eines Laufs, der vor pip hart endete; daneben steht der bisherige Leser."""
    v._eigener_leser()
    k._abbrechen(index, monkeypatch)
    return _neu()


# ----------------------------------------------------------------------------------- Satz 1
@pytest.mark.parametrize("wo", ["bin/notiz.txt", "include/skizze.h", "include/python3.99/a.h", "lib/plan.pdf", "lib/python3.99/x.py",
                                "share/plan.pdf", f"{BIB}/pip/notiz.txt", f"{BIB}/pip/_vendor/eigen/tief/tiefer/plan.pdf",
                                f"{BIB}/pip/__pycache__/notiz.pyc", f"{BIB}/rhino3dm/mein.py", f"{BIB}/pip-notizen.txt", f"{BIB}/LICENSE",
                                f"{BIB}/__pycache__/x.cpython-313.pyc", "bin/pip-notiz", f"{BIB}/pip/eigen.py"])
def test_eine_fremde_datei_in_beliebiger_tiefe_bleibt_und_wird_genannt(rest, wo):
    (rest / wo).parent.mkdir(parents=True, exist_ok=True)
    (rest / wo).write_text("von Hand")
    satz = B.rhino_aufraeumen(t._ordner())
    assert (rest / wo).read_text() == "von Hand" and (rest / "pyvenv.cfg").exists()
    assert f"Im Ordner «{NEU}» liegt" in satz and "nicht nachweislich von Visbox" in satz, satz
    assert f"«{wo}»" in satz or wo.startswith(satz.split("Nicht von Visbox: «")[1].split("»")[0] + "/"), satz
    # Gesagt wird es einmal, und auch später löscht es niemand.
    assert B.rhino_aufraeumen(t._ordner()) == "" and (rest / wo).exists()


@pytest.mark.parametrize("eigener", [False, True], ids=["am Platz", "daneben"])
def test_der_naechste_lauf_richtet_den_leser_trotzdem_ein(index, heim, monkeypatch, eigener):
    if eigener:
        v._eigener_leser()
    k._abbrechen(index, monkeypatch)
    (t._ordner() / (NEU if eigener else "3dm-venv") / "bin" / "notiz.txt").write_text("von Hand")
    rc, aus, fehler = t._holen(r._nur_rhino(index, monkeypatch))
    liegt = t._ordner() / (NEU if eigener else "3dm-venv-alt")
    assert rc == 0 and f"«{liegt.name}»" in aus and "«bin/notiz.txt»" in aus, aus + fehler
    assert (liegt / "bin" / "notiz.txt").read_text() == "von Hand"
    assert v._fassung(t._ordner() / "3dm-venv" / "bin" / "python") == "9.2.0"


@pytest.mark.parametrize("fassung", ["9.2.0", "9.5.0"])
@pytest.mark.parametrize("womit", ["pip", "ausgepackt"])
def test_ein_von_hand_hineininstallierter_leser_bleibt(rest, tmp_path, womit, fassung):
    """Auch in derselben Fassung: Visbox kam nie bis zum Leser."""
    wheel = tmp_path / f"rhino3dm-{fassung}-py3-none-any.whl"
    wheel.write_bytes(r._wheel(fassung))
    if womit == "pip":
        subprocess.run([str(rest / "bin" / "python"), "-I", "-m", "pip", "install", "-q", "--no-index", str(wheel)], check=True)
    else:
        zipfile.ZipFile(wheel).extractall(v._bib(rest))
    satz = B.rhino_aufraeumen(t._ordner())
    assert "liegt ein Rhino-Leser, der nicht nachweislich von Visbox stammt" in satz, satz
    assert v._fassung(rest / "bin" / "python") == fassung


@pytest.mark.parametrize("wort,wo", [("venv", f"{BIB}/pip/_vendor/notiz.txt"), ("install", "bin/notiz.txt")])
def test_was_waehrend_des_laufs_in_einen_unterordner_kommt_bleibt(index, heim, monkeypatch, wort, wo):
    """Auch vor dem ersten Vermerk: Dann schützt nicht die Zeit, nur der Name."""
    v._eigener_leser()

    def ausfuehren(argv, **kw):
        aus = subprocess.run(argv, **kw)
        if wort in argv:
            (_neu() / wo).write_text("von Hand")
        return aus
    rc, aus, _ = t._holen(r._nur_rhino(index, monkeypatch, ausfuehren=ausfuehren, summe="0" * 64))
    assert rc == 3 and f"«{wo}»" in aus and (_neu() / wo).read_text() == "von Hand", aus


@pytest.mark.parametrize("wo", ["bin/activate", "pyvenv.cfg", f"{BIB}/pip/__init__.py"])
def test_auch_eine_nachtraeglich_geaenderte_eigene_datei_bleibt(rest, wo):
    with open(rest / wo, "a", encoding="utf-8") as f:
        f.write("# von Hand\n")
    assert f"«{wo}»" in B.rhino_aufraeumen(t._ordner()) and "von Hand" in (rest / wo).read_text()


@pytest.mark.parametrize("wo", ["entwurf", "bin/entwurf", f"{BIB}/pip/_vendor/entwurf"])
def test_auch_ein_leerer_fremder_ordner_bleibt(rest, wo):
    (rest / wo).mkdir()
    assert f"«{wo}»" in B.rhino_aufraeumen(t._ordner()) and (rest / wo).is_dir()


@pytest.mark.parametrize("name", ["zeile\num.txt", "x" * 200, "\udcff.txt"])
def test_ein_unlesbarer_name_kommt_nicht_in_den_satz(rest, name):
    (rest / "bin" / name).write_text("von Hand")
    satz = B.rhino_aufraeumen(t._ordner())
    assert "nicht nachweislich" in satz and satz.isprintable() and len(satz) < 400 and (rest / "bin" / name).exists(), satz


# ----------------------------------------------------------------------------------- Satz 2
@pytest.mark.parametrize("wort", ["venv", "install"])
def test_ein_eigener_rest_faellt_nach_jedem_schritt_weg(index, heim, monkeypatch, wort):
    """Bei «install» liegt der Leser vollständig darin, nur der Vermerk dazu fehlt noch."""
    v._eigener_leser()
    _hart_nach(index, monkeypatch, wort)
    assert (v._bib(_neu()) / "rhino3dm-9.2.0.dist-info" / "RECORD").exists() is (wort == "install")
    assert B.rhino_aufraeumen(t._ordner()) == "" and v._lage() == ["3dm-venv"]


def test_der_fertige_leser_hat_die_ueblichen_rechte(index, heim, monkeypatch):
    """Visbox installiert ihn mit eigenen Rechten, um ihn nach einem harten Abbruch zu erkennen."""
    assert t._holen(r._nur_rhino(index, monkeypatch))[0] == 0
    venv = t._ordner() / "3dm-venv"
    ordner = [p for o in v._bib(venv).glob("rhino3dm*") for p in (o, *o.rglob("*")) if p.is_dir()]
    assert len(ordner) >= 3 and {p.stat().st_mode for p in ordner} == {(venv / "lib").stat().st_mode}


@pytest.mark.parametrize("wie", ["Verweis auf Ordner", "Verweis auf Datei", "Ordner"])
@pytest.mark.parametrize("wo", ["rhino3dm-sammlung", "rhino3dm/sammlung"])
def test_fremdes_behaelt_seine_rechte(index, heim, monkeypatch, tmp_path, wo, wie):
    """Gegenlesung Runde 1, M1: Beim Setzen der üblichen Rechte öffnete Visbox auch, was jemand daneben oder hinein legte.
    Hinter einem Verweis bleibt auch, was zufällig dieselben Rechte trägt wie die Ordner von Visbox."""
    privat = tmp_path / "privat"

    def rechte():
        return {p.name: oct(p.stat().st_mode & 0o777) for p in (privat, *privat.rglob("*"))}

    def ausfuehren(argv, **kw):
        nonlocal privat
        aus = subprocess.run(argv, **kw)
        if "install" in argv:
            ort_ = next(t._ordner().glob("3dm-venv*")) / BIB / wo
            if wie == "Ordner":
                privat = ort_
            (privat / "tief").mkdir(parents=True)
            (privat / "plan.pdf").write_text("x")
            for name, modus in (("plan.pdf", 0o600), ("tief", 0o700 if wie == "Ordner" else 0o754), (".", 0o700)):
                (privat / name).chmod(modus)
            vorher.update(rechte())
            if wie != "Ordner":
                ort_.symlink_to(privat / "plan.pdf" if "Datei" in wie else privat)
        return aus
    vorher = {}
    assert t._holen(r._nur_rhino(index, monkeypatch, ausfuehren=ausfuehren))[0] == 0
    if wie == "Ordner":
        privat = t._ordner() / "3dm-venv" / BIB / wo
    assert len(vorher) == 3 and rechte() == vorher


def test_auch_mit_fertigem_leser_faellt_der_eigene_rest_weg(index, heim, monkeypatch):
    """Hart beendet, während der neue Leser zur Probe startet."""
    v._eigener_leser()
    echt = B.leser_da
    monkeypatch.setattr(B, "leser_da", lambda p, *a: v._hart() if NEU in str(p) else echt(p, *a))
    lauf = r._nur_rhino(index, monkeypatch)
    assert v._im_kind(lambda: B.holen(lauf)) == -signal.SIGKILL
    assert (v._bib(_neu()) / "rhino3dm-9.2.0.dist-info" / "RECORD").exists()
    assert B.rhino_aufraeumen(t._ordner()) == "" and v._lage() == ["3dm-venv"]


def test_auch_nach_dem_nachfuehren_der_pfade_faellt_der_eigene_rest_weg(index, heim, monkeypatch):
    """Dabei schreibt Visbox «bin/activate» neu; das ist keine fremde Änderung."""
    v._eigener_leser()
    echt = B._pfade_nachfuehren

    def pfade(*a):
        echt(*a)
        v._hart()
    monkeypatch.setattr(B, "_pfade_nachfuehren", pfade)
    lauf = r._nur_rhino(index, monkeypatch)
    assert v._im_kind(lambda: B.holen(lauf)) == -signal.SIGKILL
    assert B.rhino_aufraeumen(t._ordner()) == "" and v._lage() == ["3dm-venv"]


def test_uebersetztes_python_und_zwischenstaende_von_pip_sind_eigenes(rest):
    bib = v._bib(rest)
    subprocess.run([str(rest / "bin" / "python"), "-O", "-c", "import pip._internal.cli.main"], check=True)
    info, (pip,) = bib / "rhino3dm-9.2.0.dist-info", bib.glob("pip-*.dist-info")
    (bib / "rhino3dm").mkdir()
    info.mkdir()
    for p in (bib / "rhino3dm" / "__init__.py", bib / "rhino3dm" / "_rhino3dm.abi3.so", info / "METADATA",
              info / "INSTALLERab12_xyz.tmp", info / "RECORDab12_xyz.tmp", pip / "RECORDab12_xyz.tmp",
              bib / "pip" / "__pycache__" / f"__init__.cpython-3{sys.version_info[1]}.pyc.140212345678"):
        p.write_text("halb")
    assert B.rhino_aufraeumen(t._ordner()) == "" and v._lage() == ["3dm-venv"]


@pytest.mark.parametrize("nach", [0.02, 0.3, 0.8, 1.3, 1.8, 2.3, 2.8])
def test_ein_abbruch_mitten_im_anlegen_hinterlaesst_nur_eigenes(index, heim, monkeypatch, nach):
    v._eigener_leser()

    def ausfuehren(argv, **kw):
        if "venv" not in argv:
            return subprocess.run(argv, **kw)
        p = subprocess.Popen(argv, env=kw["env"], stdin=kw["stdin"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            p.wait(nach)
        except subprocess.TimeoutExpired:
            p.kill()
        v._hart()
    lauf = r._nur_rhino(index, monkeypatch, ausfuehren=ausfuehren)
    assert v._im_kind(lambda: B.holen(lauf)) == -signal.SIGKILL
    assert _neu().exists()
    assert B.rhino_aufraeumen(t._ordner()) == "" and v._lage() == ["3dm-venv"]


# ----------------------------------------------------------------------------------- Satz 3
@pytest.mark.parametrize("wo", ["bin/projekt", "lib64", "lib", f"{BIB}/pip/_vendor/projekt"])
def test_einem_verweis_folgt_das_raeumen_nie(rest, tmp_path, wo):
    ziel = tmp_path / "projekt"
    ziel.mkdir()
    (ziel / "plan.pdf").write_text("von Hand")
    if (rest / wo).is_symlink():
        (rest / wo).unlink()
    elif (rest / wo).exists():
        shutil.rmtree(rest / wo)
    (rest / wo).symlink_to(ziel)
    assert f"«{wo}»" in B.rhino_aufraeumen(t._ordner())
    assert (ziel / "plan.pdf").read_text() == "von Hand" and (rest / wo).is_symlink()


def test_eigene_verweise_fallen_weg_ihr_ziel_bleibt(rest):
    ziel = (rest / "bin" / "python").resolve()
    assert (rest / "bin" / "python").is_symlink() and B.rhino_aufraeumen(t._ordner()) == ""
    assert not rest.exists() and ziel.exists()


# ----------------------------------------------------------------------------------- Satz 4
def test_viele_tausend_eigene_dateien_halten_nicht_auf(rest):
    ablage = v._bib(rest) / "pip" / "__pycache__"
    for i in range(20_000):
        (ablage / f"__init__.cpython-313.pyc.{i}").write_bytes(b"")
    stand = json.loads(k._sperrdatei().read_text())
    vorher = time.monotonic()
    assert B._fremdes_im_bau(rest, stand["marke"], stand["zeit"], False) is None
    assert time.monotonic() - vorher < 2
    assert B.rhino_aufraeumen(t._ordner()) == "" and not rest.exists()


# ----------------------------------------------------------------------------------- Vermerk aus einem früheren Lauf
@pytest.mark.parametrize("wie", ["Vermerk blieb stehen", "hart beendet"])
def test_ein_leser_der_startet_bleibt_auch_wenn_visbox_inzwischen_eine_andere_fassung_verlangt(index, heim, monkeypatch, wie):
    v._eigener_leser()
    if wie == "hart beendet":
        k._bricht_im_tausch_ab(index, monkeypatch, True)
    else:
        echt = B._merken

        def merken(fd, **stand):
            if not stand:
                raise OSError(5, "x")
            echt(fd, **stand)
        with monkeypatch.context() as m:
            m.setattr(B, "_merken", merken)
            assert t._holen(r._nur_rhino(index, monkeypatch))[0] == 0
    venv = t._ordner() / "3dm-venv"
    nummer = venv.stat().st_ino
    monkeypatch.setattr(B, "BAUSTEINE", tuple(dataclasses.replace(b, fassung="rhino3dm 9.9.0") if b.schluessel == "rhino" else b
                                              for b in B.BAUSTEINE))
    satz = B.rhino_aufraeumen(t._ordner())
    assert "startet nicht" not in satz, satz
    assert venv.stat().st_ino == nummer and v._fassung(venv / "bin" / "python") == "9.2.0"
    assert v._lage() == ["3dm-venv", "3dm-venv-9.5.0"] and B.rhino_aufraeumen(t._ordner()) == ""


# ----------------------------------------------------------------------------------- H2
@pytest.mark.parametrize("weg", ["Befehl", "Laden"])
def test_strg_c_wirkt_auch_waehrend_der_neue_leser_geprueft_wird(index, heim, monkeypatch, weg):
    v._eigener_leser()
    k._bricht_im_tausch_ab(index, monkeypatch, False)      # beim Laden räumt Visbox nur auf, wenn der Platz leer ist
    venv, lage = _neu(), v._lage()
    (v._bib(venv) / "rhino3dm" / "__init__.py").write_text("import pathlib, time\npathlib.Path(__file__).with_name('da').touch()\n"
                                                           "time.sleep(50)\n")
    vorher = k._sperrdatei().read_bytes()
    ruf = ("echt = B.Lauf\nB.Lauf = lambda ordner: echt(ordner=ordner, dateien=())\nB.GEHOLT = ('rhino',)\nsys.exit(B.main([]))" if weg == "Befehl" else
           "from aiimaging import importeur\nimporteur.finde_3dm_python()")
    kind = subprocess.Popen([sys.executable, "-c", "import sys; sys.path.insert(0, sys.argv[1])\n"
                             f"from aiimaging import bausteine as B\n{ruf}", str(r.SRC)],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    try:
        frist = time.monotonic() + 30
        while not (v._bib(venv) / "rhino3dm" / "da").exists():
            assert kind.poll() is None and time.monotonic() < frist
            time.sleep(0.02)
        beginn = time.monotonic()
        os.killpg(kind.pid, signal.SIGINT)      # wie das Terminal: an die ganze Gruppe
        kind.wait(30)
        assert time.monotonic() - beginn < 5, "Strg+C wartete auf den Leser"
        assert kind.returncode == (130 if weg == "Befehl" else -signal.SIGINT)
    finally:
        kind.kill()
        kind.wait()
    # Ein abgebrochenes Prüfen sagt nichts über den Leser: Der Stand bleibt, der nächste Lauf entscheidet.
    assert k._sperrdatei().read_bytes() == vorher and v._lage() == lage == ["3dm-venv-9.5.0", NEU]


def test_strg_c_trifft_den_leser_nicht_mit(index, heim, monkeypatch):
    """Im laufenden Dienst prüft ein Nebenfaden. Träfe Strg+C auch den Leser, hiesse es dort «startet nicht»."""
    v._eigener_leser()
    k._bricht_im_tausch_ab(index, monkeypatch, False)
    (v._bib(_neu()) / "rhino3dm" / "__init__.py").write_text(
        "import pathlib, time\npathlib.Path(__file__).with_name('da').touch()\ntime.sleep(2)\n__version__ = '9.2.0'\n")
    kind = subprocess.Popen([sys.executable, "-c", "import signal, sys, threading; sys.path.insert(0, sys.argv[1])\n"
                             "from aiimaging import importeur\nsignal.signal(signal.SIGINT, lambda *_: None)\n"
                             "f = threading.Thread(target=importeur.finde_3dm_python); f.start(); f.join()", str(r.SRC)],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    try:
        frist = time.monotonic() + 30
        while not (v._bib(_neu()) / "rhino3dm" / "da").exists():
            assert kind.poll() is None and time.monotonic() < frist
            time.sleep(0.02)
        os.killpg(kind.pid, signal.SIGINT)
        kind.wait(30)
    finally:
        kind.kill()
        kind.wait()
    assert v._fassung(t._ordner() / "3dm-venv" / "bin" / "python") == "9.2.0" and v._lage() == ["3dm-venv", "3dm-venv-9.5.0"]


# ----------------------------------------------------------------------------------- H3
def test_ein_programm_mit_gleich_langer_eingabe_laeuft_weiter(rest, tmp_path):
    marke = json.loads(k._sperrdatei().read_text())["marke"]
    eingabe = tmp_path / "eingabe"
    eingabe.write_text("0" * len(marke))
    with open(eingabe, "rb") as f:
        fremd = subprocess.Popen(["sleep", "60"], stdin=f)
    try:
        B.rhino_aufraeumen(t._ordner())
        assert fremd.poll() is None and not rest.exists()
    finally:
        fremd.kill()
        fremd.wait()
