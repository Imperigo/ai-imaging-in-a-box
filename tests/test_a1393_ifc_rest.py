"""A1518 «Halber Bau bleibt nicht liegen»: Ein hart beendetes Einrichten der IFC-Umgebung lässt keinen Rest liegen.

A1406 baut sie in einem Ordner «.entpackt-…» neben ihrem Platz, A1393 räumte solche Ordner nur unter ``blender/``.
Wurde ein Lauf dort hart beendet (Strom weg, KILL), blieben rund 270 MB für immer liegen.

Gefahren wird der echte ``holen`` in eigenen Prozessen; nur ``venv`` und ``pip`` sind Stellvertreter.
"""
from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

from aiimaging import bausteine as B
from aiimaging import gewichte_abruf as regel

KIND = """
import os, subprocess, sys, time
from pathlib import Path
from aiimaging import bausteine as B

ordner, halt = Path(sys.argv[1]), sys.argv[2]

def halten(stelle):
    if stelle == halt:
        print("BEREIT", flush=True)
        time.sleep(60) if len(sys.argv) < 4 else sys.stdin.readline()

SCHREIBT = '''
import signal, sys, tempfile, time
from pathlib import Path
ziel = Path(sys.argv[1])
if sys.argv[3] == "taub":
    signal.signal(signal.SIGINT, signal.SIG_IGN)
zwischen = Path(tempfile.mkdtemp(prefix="pip-unpack-", dir=sys.argv[2]))
try:
    for i in range(3000):
        ziel.mkdir(parents=True, exist_ok=True)
        (ziel / str(i % 50)).write_text("x")
        time.sleep(0.01)
except KeyboardInterrupt:
    time.sleep(0.3)          # auch das Wegräumen dauert; ein zweites INT bräche es ab
    zwischen.rmdir()
'''

def schreibt_weiter(stelle, ort, k):
    # wie die Einrichtung von pip und pip selbst: ein eigener Prozess, der das harte Ende überlebt
    if halt == stelle and len(sys.argv) < 4:
        tief = ort / "lib" / "python3.12" / "site-packages" / "numpy"
        kind = subprocess.Popen([sys.executable, "-c", SCHREIBT, str(tief), B.tempfile.gettempdir(),
                                 os.environ.get("PIP_ART", "")], stdin=k.get("stdin"), env=k["env"])
        while not (tief / "9").exists():
            assert kind.poll() is None
            time.sleep(0.01)

def ausfuehren(befehl, *a, **k):
    rc = 0
    offen = [n for n in os.listdir("/proc/self/fd") if os.path.exists("/proc/self/fd/" + n)
             and os.path.realpath("/proc/self/fd/" + n) == str(ordner)]
    assert not any(os.get_inheritable(int(n)) for n in offen), "ein Kind hielte die Sperre fest"
    if "venv" in befehl:
        ort = Path(befehl[befehl.index("venv") + 1])
        (ort / "bin").mkdir(parents=True)
        (ort / "bin" / "python").write_text("#!/bin/sh\\n")
        (ort / "bin" / "python").chmod(0o755)
        name = befehl[befehl.index("--prompt") + 1] if "--prompt" in befehl else None
        (ort / "pyvenv.cfg").write_text("home = x\\n" + (f"prompt = {name!r}\\n" if name else ""))
        schreibt_weiter("venv", ort, k)
        halten("venv")
    elif "--version" in befehl:
        halten("pruefen")
    elif "install" in befehl:
        (Path(befehl[0]).parents[1] / "lib").mkdir(exist_ok=True)
        schreibt_weiter("pip", Path(befehl[0]).parents[1], k)
        halten("pip")
        if halt == "scheitern":
            return subprocess.CompletedProcess(befehl, 1, "", "kein Netz")
        (Path(befehl[0]).parents[1] / "fertig").touch()
    elif "-c" in befehl:
        rc = int(not (Path(befehl[0]).parents[1] / "fertig").exists())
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
def test_nach_einem_harten_ende_raeumt_der_naechste_lauf_den_halben_bau_weg(tmp_path, monkeypatch, stelle):
    """Samt den Zwischendateien von pip: Die lägen sonst im Ordner des Systems, bis 63 MB je Mal."""
    ordner, system = tmp_path / "bausteine", tmp_path / "system"
    system.mkdir()
    monkeypatch.setenv("TMPDIR", str(system))
    with subprocess.Popen(_lauf(ordner, stelle), stdout=subprocess.PIPE, text=True) as p:
        _bis_bereit(p)
        p.kill()
        p.stdout.close()
    if stelle in ("venv", "pip"):
        assert list(system.glob("pip-unpack-*")), "pip schreibt nichts, die Probe prüft nichts"
    assert len(_reste(ordner)) == 1, "es blieb gar nichts liegen, die Probe prüft nichts"
    r = _hol(ordner)
    assert r.returncode == 0, r.stdout + r.stderr
    time.sleep(0.3)                          # schriebe noch jemand hinein, stünde der Ordner jetzt wieder da
    assert _reste(ordner) == [] and "vielleicht der Rest" not in r.stdout
    assert not [p.name for p in system.iterdir() if not p.name.startswith("visbox-ifc-")]
    assert (ordner / "ifc-venv" / "fertig").exists()
    assert not list(ordner.glob("ifc-venv-alt*"))


def test_auf_ein_pip_das_nicht_hoert_wartet_niemand_ewig(tmp_path, monkeypatch):
    ordner = tmp_path / "bausteine"
    monkeypatch.setenv("PIP_ART", "taub")
    with subprocess.Popen(_lauf(ordner, "pip"), stdout=subprocess.PIPE, text=True) as p:
        _bis_bereit(p)
        p.kill()
        p.stdout.close()
    r = _hol(ordner)
    assert r.returncode == 0, r.stdout + r.stderr
    time.sleep(0.3)
    assert _reste(ordner) == [] and (ordner / "ifc-venv" / "fertig").exists()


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
    assert _reste(ordner) == [] and (ordner / "ifc-venv" / "fertig").exists()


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
    satz = B.ifc_aufraeumen(tmp_path)
    assert f"«{rest.name}»" in satz and "auf diesem Laufwerk nicht feststellen" in satz and str(tmp_path) in satz
    assert "von Visbox stammt das nicht" not in satz and rest.is_dir()
    with B._ifc_sperre(tmp_path) as frei:
        assert frei is False


# ------------------------------------------------------------------------------------- Satz 3
def _rest(ordner: Path, name: str = "abcd_123", marke: str | None = "0a" * 16) -> Path:
    """Ein halber Bau, wie ihn ein beendeter Lauf liegen lässt."""
    roh = ordner / f".entpackt-{name}"
    (roh / "ifc-venv" / "bin").mkdir(parents=True)
    (roh / "ifc-venv" / "pyvenv.cfg").write_text(f"home = x\nprompt = {str(roh / 'ifc-venv')!r}\n")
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


#: Eine eigene Datei an jeder Stelle, die Visbox kennt (Gegenlesung Runde 1: nur die oberste Ebene war geprüft).
TIEFER = ["ifc-venv/bin/mein-skript", "ifc-venv/include/plan.pdf", "ifc-venv/include/python3.12/plan.pdf",
          "ifc-venv/share/plan.pdf", "ifc-venv/lib/plan.pdf", "ifc-venv/lib64/plan.pdf",
          "ifc-venv/lib/python3.12/plan.pdf", "ifc-venv/lib/python3.12/site-packages/plan.pdf",
          "ifc-venv/lib/python3.12/site-packages/eigenes_paket/x.py", "tmp/plan.pdf"]


@pytest.mark.parametrize("art", ["Datei daneben", "Datei darin", "fremdes Kennzeichen", "Kennzeichen als Verweis",
                                 "Umgebung als Verweis", "leeres Kennzeichen", "Umgebung neu angelegt",
                                 "Umgebung mit eigenem Namen",
                                 *TIEFER])
def test_liegt_etwas_fremdes_darin_bleibt_der_ordner_und_wird_genannt(tmp_path, art):
    ordner, eigene = tmp_path / "bausteine", tmp_path / "eigene"
    (eigene / "bin").mkdir(parents=True)
    (eigene / "marke").write_text("0a" * 16)
    roh = _rest(ordner, marke="von Hand" if art == "fremdes Kennzeichen" else "" if art == "leeres Kennzeichen" else None if art == "Kennzeichen als Verweis" else "0a" * 16)
    if art == "Datei daneben":
        (roh / "plan.pdf").write_text("bleibt")
    elif art == "Datei darin":
        (roh / "ifc-venv" / "plan.pdf").write_text("bleibt")
    elif art == "Kennzeichen als Verweis":
        (roh / B.RHINO_MARKE).symlink_to(eigene / "marke")
    elif art in TIEFER:
        (roh / art).parent.mkdir(parents=True, exist_ok=True)
        (roh / art).write_text("bleibt")
    elif art == "Umgebung neu angelegt":
        (roh / "ifc-venv" / "pyvenv.cfg").write_text("home = /usr/bin\n")
    elif art == "Umgebung mit eigenem Namen":
        (roh / "ifc-venv" / "pyvenv.cfg").write_text("home = /usr/bin\nprompt = 'ifc-venv'\n")
    elif art == "Umgebung als Verweis":
        (roh / "ifc-venv").rename(tmp_path / "weg")
        (roh / "ifc-venv").symlink_to(eigene, target_is_directory=True)
        assert B._ifc_eigen(roh) is None       # und kein Prozess wird seinetwegen angehalten

    def alles():
        return sorted(str(p) for o in (ordner, eigene) for p in o.rglob("*"))
    vorher = alles()
    satz = B.ifc_aufraeumen(ordner)
    assert f"«{roh.name}»" in satz and "gelöscht wird dort nichts" in satz and str(ordner) in satz
    assert alles() == vorher


def test_alles_was_venv_und_pip_anlegen_gilt_als_eigen(tmp_path):
    """Die Namen aus echten Umgebungen (Python 3.11 bis 3.13) und jedes Paket der Anforderungsliste."""
    roh = _rest(tmp_path)
    haus = roh / "ifc-venv"
    bib = haus / "lib" / "python3.11" / "site-packages"
    namen = ("__pycache__ _distutils_hack dateutil distutils-precedence.pth numpy.libs pip pip-24.0.dist-info pkg_resources "
             "setuptools setuptools-79.0.1.dist-info shapely.libs six.py typing_extensions.py").split()
    for zeile in B.IFC_ANFORDERUNGEN.splitlines():
        if "==" in zeile:
            paket, fassung = zeile.split()[0].replace("-", "_").split("==")
            namen += [f"{paket}-{fassung}.dist-info"] + [paket] * (paket not in ("python_dateutil", "six", "typing_extensions"))
    assert len(namen) > 25
    for n in namen:
        (bib / n).mkdir(parents=True)
    for n in ("Activate.ps1 activate activate.csh activate.fish f2py numpy-config pip pip3 pip3.11 python python3 python3.11 "
              "trimesh \U0001d70bthon").split():
        (haus / "bin" / n).touch()
    (haus / "include" / "python3.11").mkdir(parents=True)
    (haus / "lib64").symlink_to("lib")
    (haus / ".gitignore").touch()
    assert B.ifc_aufraeumen(tmp_path) == "" and not roh.exists()


def test_raeumt_pip_gerade_selbst_auf_kommt_der_rest_trotzdem_weg(tmp_path, monkeypatch):
    """pip überlebt das harte Ende: Was eben noch da war, ist beim Nachsehen schon weg."""
    roh, echt = _rest(tmp_path), os.listdir

    def listdir(o="."):
        if Path(o) == roh / "ifc-venv" / "bin":
            raise FileNotFoundError(2, "weg")
        return echt(o)
    monkeypatch.setattr(B.os, "listdir", listdir)
    eigen = B._ifc_eigen(roh)
    monkeypatch.undo()
    assert eigen == "0a" * 16 and B.ifc_aufraeumen(tmp_path) == "" and not roh.exists()


def test_was_jemand_waehrend_des_laufs_ablegt_bleibt(tmp_path):
    ordner = tmp_path / "bausteine"
    with subprocess.Popen(_lauf(ordner, "pip", "auf Zeichen"), stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as p:
        _bis_bereit(p)
        roh = ordner / _reste(ordner)[0]
        (roh / "plan.pdf").write_text("bleibt")
        p.communicate("weiter\n", timeout=60)
    assert p.returncode == 0 and (ordner / "ifc-venv" / "fertig").exists()
    assert (roh / "plan.pdf").read_text() == "bleibt" and f"«{roh.name}»" in B.ifc_aufraeumen(ordner)


@pytest.mark.parametrize("art", ["verknüpft", "eingehängt"])
def test_liegt_der_ordner_der_bausteine_auf_einer_anderen_platte_wird_geraeumt(tmp_path, monkeypatch, art):
    ordner = tmp_path / "platte" / "bausteine"
    roh = _rest(ordner)
    if art == "verknüpft":
        (tmp_path / "bausteine").symlink_to(ordner, target_is_directory=True)
        ordner = tmp_path / "bausteine"
    else:
        monkeypatch.setattr(regel, "_eingehaengt", lambda p: p == ordner)
    assert B.ifc_aufraeumen(ordner) == "" and not roh.exists()


def test_bricht_das_wegraeumen_ab_raeumt_der_naechste_lauf_zu_ende(tmp_path, monkeypatch):
    """Das Kennzeichen fällt zuletzt, und nur, wenn sonst nichts mehr da ist."""
    roh = _rest(tmp_path)

    class Hart(BaseException):
        pass

    def hart(_p):
        raise Hart
    with monkeypatch.context() as m:
        m.setattr(regel, "_entferne", hart)
        with pytest.raises(Hart):
            B.ifc_aufraeumen(tmp_path)
        m.setattr(regel, "_entferne", lambda _p: None)        # etwas liess sich nicht entfernen
        assert f"«{roh.name}»" in B.ifc_aufraeumen(tmp_path)
    assert (roh / B.RHINO_MARKE).exists()
    assert B.ifc_aufraeumen(tmp_path) == "" and not roh.exists()


def test_was_darin_eingehaengt_ist_bleibt(tmp_path, monkeypatch):
    roh = _rest(tmp_path)
    platte = roh / "ifc-venv" / "lib" / "python3.12" / "site-packages" / "numpy"
    platte.mkdir(parents=True)
    (platte / "foto.jpg").write_text("bleibt")
    monkeypatch.setattr(regel, "_eingehaengt", lambda p: p == platte)
    assert f"«{roh.name}»" in B.ifc_aufraeumen(tmp_path)
    assert (platte / "foto.jpg").read_text() == "bleibt" and (roh / B.RHINO_MARKE).exists()


@pytest.mark.parametrize("marke", [None, "", "0a" * 16])
def test_endet_ein_lauf_vor_der_umgebung_kommt_der_ordner_weg(tmp_path, marke):
    roh = tmp_path / ".entpackt-abcd_123"
    roh.mkdir()
    if marke is not None:
        (roh / B.RHINO_MARKE).write_text(marke)
    assert B.ifc_aufraeumen(tmp_path) == "" and not roh.exists()


def test_beim_aufraeumen_unterbricht_kein_signal(tmp_path, monkeypatch):
    _rest(tmp_path)
    gesehen = []
    monkeypatch.setattr(B, "_ifc_rest_weg", lambda _p: gesehen.append(signal.pthread_sigmask(signal.SIG_BLOCK, [])) or True)
    B.ifc_aufraeumen(tmp_path)
    assert len(gesehen) == 1 and {signal.SIGTERM, signal.SIGINT, signal.SIGHUP} <= gesehen[0]


def test_ist_ein_anderer_lauf_eben_fertig_wird_nicht_noch_einmal_eingerichtet(tmp_path, monkeypatch):
    def nichts(befehl, **_k):
        raise AssertionError(befehl)
    monkeypatch.setattr(B, "da", lambda _l, k: k == "ifc")
    B.hole_ifc(B.Lauf(ordner=tmp_path / "bausteine", dateien=(), ausfuehren=nichts))
    assert _reste(tmp_path / "bausteine") == []


def test_das_kennzeichen_steht_auf_der_platte_bevor_etwas_entsteht(tmp_path, monkeypatch):
    """Nach einem Stromausfall stand es leer da, und der Rest blieb für immer liegen."""
    gesichert = []
    monkeypatch.setattr(B.os, "fsync", lambda fd: gesichert.append(os.stat(fd).st_size))
    B._kennzeichnen(tmp_path, "0a" * 16)
    assert gesichert == [32]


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
    assert (alt / "ifc-venv" / "pyvenv.cfg").exists() and (ordner / "ifc-venv" / "fertig").exists()


def test_scheitert_das_einrichten_bleibt_ebenfalls_nichts_liegen(tmp_path):
    ordner = tmp_path / "bausteine"
    r = _hol(ordner, "scheitern")
    assert r.returncode == 3 and "kein Netz" in r.stderr
    assert _reste(ordner) == [] and not (ordner / "ifc-venv").exists()


def test_laesst_sich_die_fertige_umgebung_nicht_einsetzen_bleibt_kein_rest(tmp_path):
    """Der eigene Lauf räumt weg, was er selbst gebaut hat, auch wenn eine Fassung von pip etwas Neues mitbringt."""
    roh = _rest(tmp_path)
    (roh / "ifc-venv" / "lib" / "neues-von-pip").mkdir(parents=True)
    assert B._ifc_rest_weg(roh) is False and roh.is_dir()
    assert B._ifc_rest_weg(roh, eben=True) is True and not roh.exists()
