"""A1465 «Nur Eigenes mit Kennzeichen»: Beim Rhino-Leser löscht und beendet Visbox nur, was nachweislich von ihr stammt.

Befunde H1 bis H4 der Gegenlesung zu A1390 Runde 2. Eigenes erkannte Visbox an Name und Dateinummer; beides hat auch ein
Ordner, den jemand nach einem harten Abbruch von Hand am selben Ort anlegt. Angehalten wurde jedes Programm mit einem Pfad
aus dem halben Ordner im Aufruf. Kein Netz ausser 127.0.0.1; Paketindex und Wheel sind die aus A1365.
"""
from __future__ import annotations

import errno
import json
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest
import test_a1206_bausteine as t
import test_a1365_rhino_leser as r
import test_a1390_leser_restfaelle as v

from aiimaging import bausteine as B
from aiimaging import importeur

server, _platz, heim, index = t.server, t._platz, r.heim, r.index
pytestmark = r.pytestmark
FREMD = v.FREMD


def _abbrechen(index, monkeypatch, wann: str = "install") -> None:
    """Ein Lauf, der beim Anlegen (``venv``) oder vor pip (``install``) hart endet."""
    def ausfuehren(argv, **k):
        if wann in argv:
            v._hart()
        return subprocess.run(argv, **k)
    lauf = r._nur_rhino(index, monkeypatch, ausfuehren=ausfuehren)
    assert v._im_kind(lambda: B.holen(lauf)) == -signal.SIGKILL


def _venv_von_hand(ordner: Path) -> None:
    subprocess.run([sys.executable, "-I", "-m", "venv", "--without-pip", str(ordner)], check=True)
    (ordner / FREMD).write_text("von Hand")


def _sperrdatei() -> Path:
    return t._ordner() / B.RHINO_SPERRE


def _gleiche_dateinummer(ordner: Path) -> None:
    """Dateisysteme vergeben die Nummer eines gelöschten Ordners gleich wieder; hier wird es erzwungen."""
    stand = json.loads(_sperrdatei().read_text())
    stand["ino"] = ordner.stat().st_ino
    _sperrdatei().write_text(json.dumps(stand))


# ----------------------------------------------------------------------------------- Satz 1: H1
@pytest.mark.parametrize("wann", ["venv", "install"])
@pytest.mark.parametrize("eigener", [False, True], ids=["am Platz", "daneben"])
def test_was_jemand_nach_dem_abbruch_von_hand_anlegt_bleibt(index, heim, monkeypatch, wann, eigener):
    if eigener:
        v._eigener_leser()
    _abbrechen(index, monkeypatch, wann)
    halb = t._ordner() / ("3dm-venv-neu" if eigener else "3dm-venv")
    shutil.rmtree(halb)
    _venv_von_hand(halb)
    _gleiche_dateinummer(halb)
    rc, aus, fehler = t._holen(r._nur_rhino(index, monkeypatch))
    assert rc == 0, aus + fehler
    assert f"Im Ordner «{halb.name}» liegt eine Umgebung ohne Rhino-Leser, die nicht nachweislich von Visbox stammt" in aus, aus
    liegt = halb if eigener else t._ordner() / "3dm-venv-alt"
    assert (liegt / FREMD).read_text() == "von Hand" and f"«{liegt.name}»" in aus, aus
    assert v._fassung(t._ordner() / "3dm-venv" / "bin" / "python") == "9.2.0"
    # Gesagt wird es einmal.
    assert "nachweislich" not in t._holen(r._nur_rhino(index, monkeypatch))[1]


@pytest.mark.parametrize("was", ["darüber angelegt", "Datei dazu", "eigenes_paket", "pipx"])
def test_auch_im_eigenen_halben_ordner_bleibt_was_jemand_dazutat(index, heim, monkeypatch, was):
    """Das Kennzeichen steht dann noch darin. Eigenes daneben zählt trotzdem."""
    _abbrechen(index, monkeypatch)
    halb = t._ordner() / "3dm-venv"
    if was == "darüber angelegt":
        subprocess.run([sys.executable, "-I", "-m", "venv", "--without-pip", str(halb)], check=True)
        spur = halb / "pyvenv.cfg"
    elif was == "Datei dazu":
        spur = halb / FREMD
        spur.write_text("von Hand")
    else:
        spur = v._bib(halb) / was / "x.py"
        spur.parent.mkdir()
        spur.write_text("")
    vorher = spur.read_bytes()
    rc, aus, fehler = t._holen(r._nur_rhino(index, monkeypatch))
    assert rc == 0 and "nicht nachweislich von Visbox" in aus, aus + fehler
    assert (t._ordner() / "3dm-venv-alt" / spur.relative_to(halb)).read_bytes() == vorher


@pytest.mark.parametrize("wann", ["venv", "install"])
def test_der_eigene_rest_mit_kennzeichen_faellt_weiter_weg(index, heim, monkeypatch, wann):
    _abbrechen(index, monkeypatch, wann)
    rc, aus, fehler = t._holen(r._nur_rhino(index, monkeypatch))
    assert rc == 0 and "nachweislich" not in aus and "bisherige" not in aus, aus + fehler
    assert v._lage() == ["3dm-venv"] and not (t._ordner() / "3dm-venv" / B.RHINO_MARKE).exists()


def test_ein_echter_halber_ordner_mit_pip_gilt_als_eigener(index, heim, monkeypatch):
    """Alles, was venv und pip selbst anlegen, ist kein Fund; geprüft an einer echten Umgebung mit begonnenem Leser."""
    v._eigener_leser()
    rc, aus, _ = t._holen(r._nur_rhino(index, monkeypatch, wheel=r._wheel(inhalt="raise ImportError('x')")))
    assert rc == 3 and "startet nach der Installation nicht" in aus and "nachweislich" not in aus, aus
    assert v._lage() == ["3dm-venv"]


def test_bricht_das_wegraeumen_ab_raeumt_der_naechste_lauf_zu_ende(index, heim, monkeypatch):
    """Das Kennzeichen fällt zuletzt weg, sonst gälte der halb geleerte Ordner als fremd."""
    v._eigener_leser()
    _abbrechen(index, monkeypatch)
    echt, n = shutil.rmtree, []

    def rmtree(*a, **k):
        if n:
            v._hart()
        n.append(1)
        echt(*a, **k)
    with monkeypatch.context() as m:
        m.setattr(B.shutil, "rmtree", rmtree)
        assert v._im_kind(lambda: B.rhino_aufraeumen(t._ordner())) == -signal.SIGKILL
    assert v._lage() == ["3dm-venv", "3dm-venv-neu"]
    assert B.rhino_aufraeumen(t._ordner()) == "" and v._lage() == ["3dm-venv"]


def test_auch_wer_waehrend_des_laufs_etwas_ablegt_behaelt_es(index, heim, monkeypatch):
    v._eigener_leser()
    neu = t._ordner() / "3dm-venv-neu"

    def ausfuehren(argv, **k):
        if "install" in argv:
            (neu / FREMD).write_text("von Hand")
        return subprocess.run(argv, **k)
    rc, aus, _ = t._holen(r._nur_rhino(index, monkeypatch, ausfuehren=ausfuehren, summe="0" * 64))
    assert rc == 3 and "Im Ordner «3dm-venv-neu»" in aus and (neu / FREMD).read_text() == "von Hand", aus


# ----------------------------------------------------------------------------------- Satz 2: H2
@pytest.mark.parametrize("fall", ["im selben Lauf", "beim nächsten Start"])
def test_ein_fremdes_programm_auf_einer_datei_im_ordner_laeuft_weiter(index, heim, monkeypatch, fall):
    v._eigener_leser()
    neu, fremde = t._ordner() / "3dm-venv-neu", []

    def oeffnen():
        fremde.append(subprocess.Popen(["tail", "-f", str(neu / "pyvenv.cfg")], stdout=subprocess.DEVNULL))
        # Und wer das Python des halben Ordners selbst gestartet hat, behält es auch.
        fremde.append(subprocess.Popen([str(neu / "bin" / "python"), "-c", "import time; time.sleep(60)"]))
        time.sleep(0.3)
    try:
        if fall == "im selben Lauf":
            def ausfuehren(argv, **k):
                if "install" in argv:
                    oeffnen()
                return subprocess.run(argv, **k)
            assert t._holen(r._nur_rhino(index, monkeypatch, ausfuehren=ausfuehren, summe="0" * 64))[0] == 3
        else:
            _abbrechen(index, monkeypatch)
            oeffnen()
            B.rhino_aufraeumen(t._ordner())
        assert [p.poll() for p in fremde] == [None, None], "ein fremdes Programm wurde beendet"
        assert v._lage() == ["3dm-venv"]
    finally:
        for p in fremde:
            p.kill()
            p.wait()


def test_was_visbox_selbst_startete_haelt_der_naechste_start_an(heim):
    """Nur Visbox endet hart; die Einrichtung von pip lebt weiter, bis der nächste Start sie anhält."""
    v._eigener_leser()
    kind = subprocess.Popen(
        [sys.executable, "-c", "import sys; sys.path.insert(0, sys.argv[1])\nfrom aiimaging import bausteine as B\necht = B.Lauf\n"
         "B.Lauf = lambda ordner: echt(ordner=ordner, dateien=())\nB.GEHOLT = ('rhino',)\n"
         "B.PIP_INDEX = 'http://127.0.0.1:9/simple'\nsys.exit(B.main([]))", str(r.SRC)],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)

    def lebt() -> list[str]:
        aus = []
        for n in filter(str.isdigit, os.listdir("/proc")):
            try:
                if os.getpgid(int(n)) == kind.pid and b"ensurepip" in Path(f"/proc/{n}/cmdline").read_bytes():
                    aus.append(n)
            except OSError:
                continue
        return aus
    try:
        frist = time.monotonic() + 60
        while not lebt():
            assert kind.poll() is None and time.monotonic() < frist
            time.sleep(0.01)
        kind.kill()
        kind.wait(60)
        for n in lebt():
            os.kill(int(n), signal.SIGSTOP)      # sonst wäre sie vielleicht von selbst fertig
        assert lebt(), "die Einrichtung endete mit Visbox; die Probe prüft nichts"
        B.rhino_aufraeumen(t._ordner())
        assert lebt() == [] and v._lage() == ["3dm-venv"]
    finally:
        try:
            os.killpg(kind.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


@pytest.mark.parametrize("wann", ["venv", "install"])
def test_auch_was_beim_harten_abbruch_gerade_laeuft_endet_beim_naechsten_start(index, heim, tmp_path, monkeypatch, wann):
    """An der Stelle von venv und pip steht ein Prozess, der sonst weiterliefe."""
    v._eigener_leser()
    zettel = tmp_path / "pid"

    def ausfuehren(argv, **k):
        if wann in argv:
            p = subprocess.Popen(["sleep", "60"], start_new_session=True, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL, stdin=k.get("stdin"))
            zettel.write_text(str(p.pid))
            v._hart()
        return subprocess.run(argv, **k)
    lauf = r._nur_rhino(index, monkeypatch, ausfuehren=ausfuehren)
    assert v._im_kind(lambda: B.holen(lauf)) == -signal.SIGKILL
    pid = int(zettel.read_text())

    def lebt() -> bool:
        try:      # «Z»: beendet, nur noch nicht abgeholt
            return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0] != "Z"
        except OSError:
            return False
    assert lebt()
    try:
        B.rhino_aufraeumen(t._ordner())
        assert not lebt(), "der Prozess der Einrichtung läuft weiter"
        assert v._lage() == ["3dm-venv"]
    finally:
        if lebt():
            os.kill(pid, signal.SIGKILL)


# ----------------------------------------------------------------------------------- Satz 3: H3
def _bricht_im_tausch_ab(index, monkeypatch, in_einem: bool) -> None:
    lauf, echt, umbenennen = r._nur_rhino(index, monkeypatch), B._vertauschen, os.rename

    def vertauschen(a, b):
        if in_einem:
            assert echt(a, b)
            v._hart()
        return False

    def rename(a, b):
        umbenennen(a, b)
        v._hart()
    with monkeypatch.context() as m:
        m.setattr(B, "_vertauschen", vertauschen)
        m.setattr(B.os, "rename", rename)
        assert v._im_kind(lambda: B.holen(lauf)) == -signal.SIGKILL


@pytest.mark.parametrize("in_einem,weg", [(False, "holen"), (False, "laden"), (True, "holen")],
                         ids=["zwei Schritte, holen", "zwei Schritte, laden", "ein Schritt, holen"])
@pytest.mark.parametrize("startet", [True, False])
def test_an_den_platz_kommt_nach_dem_abbruch_nur_ein_leser_der_startet(index, heim, monkeypatch, in_einem, weg, startet):
    v._eigener_leser()
    _bricht_im_tausch_ab(index, monkeypatch, in_einem)
    venv, neu = t._ordner() / "3dm-venv", t._ordner() / ("3dm-venv" if in_einem else "3dm-venv-neu")
    if not startet:      # der Strom fiel aus, der Inhalt kam nie auf die Platte
        for p in v._bib(neu).glob("rhino3dm/*.py"):
            p.write_bytes(b"\0" * 20)
    if weg == "laden":
        assert v._fassung(importeur.finde_3dm_python()) == ("9.2.0" if startet else "9.5.0")
        satz = ""
    else:
        satz = B.rhino_aufraeumen(t._ordner())
        assert ("vollendet" in satz) is startet and ("startet nicht" in satz) is not startet, satz
    assert v._fassung(venv / "bin" / "python") == ("9.2.0" if startet else "9.5.0")
    assert (venv / FREMD).exists() is not startet
    assert v._lage() == (["3dm-venv", "3dm-venv-9.5.0"] if startet else ["3dm-venv"])
    # Und der nächste Lauf richtet den neuen ein.
    assert t._holen(r._nur_rhino(index, monkeypatch))[0] == 0
    assert v._fassung(venv / "bin" / "python") == "9.2.0" and v._lage() == ["3dm-venv", "3dm-venv-9.5.0"]


@pytest.mark.parametrize("wann", ["umbenannt", "weggelegt"])
def test_auch_nach_beiden_schritten_gilt_der_alte_wenn_der_neue_nicht_startet(index, heim, monkeypatch, wann):
    """Beide Ordner tragen schon ihren neuen Namen, nur der Vermerk fehlt noch."""
    v._eigener_leser()
    venv, lauf, umbenennen = t._ordner() / "3dm-venv", r._nur_rhino(index, monkeypatch), os.rename
    pip = venv / "bin" / "pip"
    pip.write_text(f"#!{venv}/bin/python\n")

    def rename(a, b):
        umbenennen(a, b)
        if Path(b) == venv and wann == "umbenannt":
            v._hart()
    with monkeypatch.context() as m:
        m.setattr(B, "_vertauschen", lambda a, b: False)
        m.setattr(B.os, "rename", rename)
        echt = B._merken
        m.setattr(B, "_merken", lambda fd, **s: echt(fd, **s) if s else v._hart())
        assert v._im_kind(lambda: B.holen(lauf)) == -signal.SIGKILL
    assert v._lage() == ["3dm-venv", "3dm-venv-9.5.0"]
    for p in v._bib(venv).glob("rhino3dm/*.py"):
        p.write_bytes(b"\0" * 20)
    satz = B.rhino_aufraeumen(t._ordner())
    assert "startet nicht" in satz and "nachweislich" not in satz, satz
    assert v._fassung(venv / "bin" / "python") == "9.5.0" and (venv / FREMD).exists() and v._lage() == ["3dm-venv"]
    assert pip.read_text() == f"#!{venv}/bin/python\n"


# ----------------------------------------------------------------------------------- Satz 4: H4
@pytest.mark.parametrize("eigener", [False, True], ids=["erste Einrichtung", "Wechsel"])
def test_laesst_sich_die_sperrdatei_nicht_leeren_bleibt_der_fertige_leser(index, heim, monkeypatch, eigener):
    if eigener:
        v._eigener_leser()
    echt = B._merken

    def merken(fd, **stand):
        if not stand:
            raise OSError(errno.EIO, "x")
        echt(fd, **stand)
    python = t._ordner() / "3dm-venv" / "bin" / "python"
    with monkeypatch.context() as m:
        m.setattr(B, "_merken", merken)
        rc, aus, fehler = t._holen(r._nur_rhino(index, monkeypatch))
        assert rc == 0 and t._bericht(aus)["rhino"][0] == "geholt", aus + fehler
        assert v._fassung(python) == "9.2.0"
        B.rhino_aufraeumen(t._ordner())
        assert v._fassung(python) == "9.2.0"
    B.rhino_aufraeumen(t._ordner())
    assert v._fassung(python) == "9.2.0" and v._lage() == ["3dm-venv"] + ["3dm-venv-9.5.0"] * eigener


# ----------------------------------------------------------------------------------- Satz 5
@pytest.mark.parametrize("wo", ["3dm-venv", "3dm-venv-neu"])
def test_ein_rest_aus_einer_aelteren_fassung_wird_genannt_und_bleibt(index, heim, monkeypatch, wo):
    """Die ältere Fassung schrieb nur Name und Dateinummer auf."""
    if wo != "3dm-venv":
        v._eigener_leser()
    _abbrechen(index, monkeypatch)
    rest = t._ordner() / wo
    (rest / ".visbox-angelegt").unlink(missing_ok=True)
    nummer = rest.stat().st_ino
    _sperrdatei().write_text(json.dumps({"bau": wo, "ino": nummer}))
    satz = B.rhino_aufraeumen(t._ordner())
    assert f"«{wo}»" in satz and "nicht nachweislich" in satz and "bleibt liegen" in satz, satz
    assert rest.stat().st_ino == nummer and (rest / "pyvenv.cfg").exists()
    assert B.rhino_aufraeumen(t._ordner()) == ""


def test_auch_beim_laden_geht_der_satz_nicht_verloren(index, heim, monkeypatch, capfd):
    """Den bisherigen Leser hat inzwischen jemand entfernt; beim Laden einer Rhino-Datei räumt Visbox auf."""
    venv = v._eigener_leser()
    _abbrechen(index, monkeypatch)
    (t._ordner() / "3dm-venv-neu" / FREMD).write_text("von Hand")
    shutil.rmtree(venv)
    capfd.readouterr()
    with pytest.raises(importeur.ImporteurError):
        importeur.finde_3dm_python()
    assert "Im Ordner «3dm-venv-neu»" in capfd.readouterr().err


def test_auch_eine_pipe_statt_des_kennzeichens_haelt_nichts_auf(index, heim, monkeypatch):
    v._eigener_leser()
    _abbrechen(index, monkeypatch)
    marke = t._ordner() / "3dm-venv-neu" / B.RHINO_MARKE
    marke.unlink()
    os.mkfifo(marke)

    def zu_lang(*_):
        raise AssertionError("das Aufräumen wartet auf die Pipe")
    alt = signal.signal(signal.SIGALRM, zu_lang)
    signal.alarm(20)
    try:
        assert "nicht nachweislich" in B.rhino_aufraeumen(t._ordner())
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, alt)


def test_ein_kennzeichen_mit_einer_anderen_zahl_weist_nichts_aus(index, heim, monkeypatch):
    """Etwa ein Ordner, der aus einer Sicherung oder von einem anderen Rechner zurückkopiert wurde."""
    v._eigener_leser()
    _abbrechen(index, monkeypatch)
    rest = t._ordner() / "3dm-venv-neu"
    (rest / B.RHINO_MARKE).write_text("0" * 32)
    satz = B.rhino_aufraeumen(t._ordner())
    assert "«3dm-venv-neu»" in satz and "nicht nachweislich" in satz and (rest / "pyvenv.cfg").exists(), satz


def test_ist_die_platte_schon_beim_kennzeichen_voll_bleibt_nichts_liegen(index, heim, monkeypatch):
    v._eigener_leser()
    monkeypatch.setattr(B, "_kennzeichnen", lambda *_: (_ for _ in ()).throw(OSError(errno.ENOSPC, "voll")))
    rc, aus, _ = t._holen(r._nur_rhino(index, monkeypatch))
    assert rc == 3 and B.SATZ_VOLL in aus and v._lage() == ["3dm-venv"], aus
