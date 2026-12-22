"""A1390 «Leser wird nie still ersetzt»: Restfälle beim Rhino-Leser aus der Gegenlesung von A1365.

Kein Netz ausser 127.0.0.1. Der Paketindex, das nachgestellte Wheel und das echte Terminal sind die aus A1365.
"""
from __future__ import annotations

import errno
import io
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

from aiimaging import bausteine as B
from aiimaging import importeur, start

server, _platz, heim, index, terminal = t.server, t._platz, r.heim, r.index, r.terminal
pytestmark = r.pytestmark
FREMD = "eigenes.txt"


def _eigener_leser(fassung: str | None = "9.5.0", ordner: str = "3dm-venv", python_weg: bool = False) -> Path:
    """Eine von Hand eingerichtete Umgebung, dazu eine Datei, an der man sie wiedererkennt."""
    venv = t._ordner() / ordner
    subprocess.run([sys.executable, "-I", "-m", "venv", "--without-pip", str(venv)], check=True)
    (bib,) = venv.glob("lib/python*/site-packages")
    zipfile.ZipFile(io.BytesIO(r._wheel(fassung or "9.5.0"))).extractall(bib)
    if fassung is None:
        (bib / "rhino3dm-9.5.0.dist-info").rename(bib / "ohne-angabe")
    if python_weg:
        for p in (venv / "bin").glob("python*"):
            p.unlink()
            p.symlink_to("/nirgends/python")
    (venv / FREMD).write_text("von Hand")
    return venv


def _fassung(python: Path) -> str:
    return subprocess.run([str(python), "-I", "-c", "import rhino3dm; print(rhino3dm.__version__)"],
                          capture_output=True, text=True, check=True).stdout.strip()


# ------------------------------------------------------------------------------------- Satz 1
@pytest.mark.parametrize("fassung", ["9.5.0", "8.17.0"])
def test_vor_dem_ersetzen_stehen_beide_fassungen_da_und_der_alte_ordner_bleibt(index, heim, monkeypatch, fassung):
    venv = _eigener_leser(fassung)
    bis_pip = []
    lauf = r._nur_rhino(index, monkeypatch, ausfuehren=lambda argv, **k: (
        bis_pip.append(sys.stdout.getvalue()) if "venv" in argv else None, subprocess.run(argv, **k))[1])
    rc, aus, fehler = t._holen(lauf)
    assert rc == 0 and t._bericht(aus)["rhino"][0] == "geholt", aus + fehler
    (zeile,) = [z for z in bis_pip[0].splitlines() if "ersetzt" in z]
    assert f"rhino3dm {fassung}" in zeile and "rhino3dm 9.2.0" in zeile and f"«3dm-venv-{fassung}»" in zeile, zeile
    assert (importeur.LESER_3DM_FASSUNG == "9.2.0") and ("AIIMAGING_3DM_PYTHON" in zeile) is (fassung == "9.5.0"), zeile
    alt = venv.with_name(f"3dm-venv-{fassung}")
    assert (alt / FREMD).read_text() == "von Hand" and not (venv / FREMD).exists()
    assert (_fassung(alt / "bin" / "python"), _fassung(venv / "bin" / "python")) == (fassung, "9.2.0")


def test_am_terminal_steht_es_vor_der_frage_und_ein_nein_laesst_alles_stehen(server, heim):
    venv = _eigener_leser()
    k = r.Terminal(server, heim)
    try:
        vorher = k.lies(r.FRAGE)
        assert "rhino3dm 9.5.0" in vorher and "ersetzt" in vorher and "«3dm-venv-9.5.0»" in vorher, vorher
        os.write(k.fd, b"n\n")
        assert k.ende() == 0 and "Nichts geholt" in k.text
    finally:
        if k.p.poll() is None:
            k.p.kill()
            k.p.wait()
        os.close(k.fd)
    assert (venv / FREMD).exists() and _fassung(venv / "bin" / "python") == "9.5.0"
    assert [p.name for p in t._ordner().glob("3dm-venv*")] == ["3dm-venv"]


@pytest.mark.parametrize("art", ["pruefsumme", "pip", "venv", "startet-nicht", "abbruch"])
def test_scheitert_der_neue_steht_der_alte_wieder_da(index, heim, monkeypatch, art):
    venv = _eigener_leser()

    def ausfuehren(argv, **k):
        if art == "pip" and "install" in argv:
            raise subprocess.TimeoutExpired("pip", 1)
        if art == "venv" and "venv" in argv:
            (Path(argv[4]) / "bin").mkdir(parents=True)
            return subprocess.CompletedProcess(argv, 1, "", "kein ensurepip")
        if art == "abbruch" and "install" in argv:
            raise KeyboardInterrupt
        return subprocess.run(argv, **k)
    lauf = r._nur_rhino(index, monkeypatch, ausfuehren=ausfuehren, **{
        "pruefsumme": {"summe": "0" * 64}, "startet-nicht": {"wheel": r._wheel(inhalt="raise ImportError('x')")}}.get(art, {}))
    if art == "abbruch":
        with pytest.raises(KeyboardInterrupt):
            t._holen(lauf)
    else:
        rc, aus, _ = t._holen(lauf)
        assert rc == 3 and "bisherige Rhino-Leser steht unverändert an seinem Platz" in aus, aus
    assert (venv / FREMD).exists() and _fassung(venv / "bin" / "python") == "9.5.0"
    assert [p.name for p in t._ordner().glob("3dm-venv*")] == ["3dm-venv"]


def test_ein_frueher_weggelegter_ordner_wird_nicht_ueberschrieben(index, heim, monkeypatch):
    frueher = _eigener_leser(ordner="3dm-venv-9.5.0")
    (frueher / FREMD).write_text("von früher")
    _eigener_leser()
    rc, aus, fehler = t._holen(r._nur_rhino(index, monkeypatch))
    assert rc == 0 and "«3dm-venv-9.5.0-2»" in aus, aus + fehler
    assert (frueher / FREMD).read_text() == "von früher"
    assert (frueher.with_name("3dm-venv-9.5.0-2") / FREMD).read_text() == "von Hand"


@pytest.mark.parametrize("fassung,python_weg,name", [(None, False, "3dm-venv-alt"), ("9.5.0", True, "3dm-venv-9.5.0")],
                         ids=["ohne-fassung", "python-weg"])
def test_auch_ein_leser_der_nicht_antwortet_bleibt_liegen(index, heim, monkeypatch, fassung, python_weg, name):
    _eigener_leser(fassung, python_weg=python_weg)
    rc, aus, fehler = t._holen(r._nur_rhino(index, monkeypatch))
    assert rc == 0 and f"«{name}»" in aus, aus + fehler
    assert (t._ordner() / name / FREMD).exists()


def test_eine_fassung_mit_fremden_zeichen_kommt_nicht_in_den_satz(index, heim, monkeypatch):
    venv = _eigener_leser()
    (info,) = venv.glob("lib/python*/site-packages/rhino3dm-*.dist-info")
    info.rename(info.with_name("rhino3dm-9.5\n\u202eJa.dist-info"))
    rc, aus, _ = t._holen(r._nur_rhino(index, monkeypatch))
    assert rc == 0 and "«3dm-venv-alt»" in aus and "\u202e" not in aus and "unbekannter Fassung" in aus, aus


def test_ohne_leser_am_platz_gibt_es_keinen_satz_und_keinen_zweiten_ordner(index, heim, monkeypatch):
    for leer in (False, True):
        if leer:
            shutil.rmtree(t._ordner() / "3dm-venv")
            (t._ordner() / "3dm-venv").mkdir()
        rc, aus, _ = t._holen(r._nur_rhino(index, monkeypatch))
        assert rc == 0 and t._bericht(aus)["rhino"][0] == "geholt" and "bisherige" not in aus, aus
        assert _lage() == ["3dm-venv"] and _fassung(t._ordner() / "3dm-venv" / "bin" / "python") == "9.2.0"


def test_die_auskunft_nennt_den_anderen_leser(index, heim, monkeypatch, capsys):
    venv = _eigener_leser()
    assert B.zeigen(r._nur_rhino(index, monkeypatch)) == 0
    (zeile,) = [z for z in capsys.readouterr().out.splitlines() if z.strip().startswith("rhino ")]
    assert "9.5.0" in zeile and "9.2.0" in zeile and "fehlt noch" not in zeile, zeile
    assert (venv / FREMD).exists() and index.log == []


# ------------------------------------------------------------------------------------- Runde 2: nichts Eigenes geht verloren
def _lage() -> list[str]:
    return sorted(p.name for p in t._ordner().glob("3dm-venv*"))


def _bib(venv: Path) -> Path:
    (bib,) = venv.glob("lib/python*/site-packages")
    return bib


def _im_kind(tun) -> int:
    """``tun`` in einem eigenen Prozess, der hart enden darf; zurück kommt sein Ausgang."""
    pid = os.fork()
    if pid == 0:
        try:
            os.dup2(os.open(os.devnull, os.O_WRONLY), 1)
            tun()
        finally:
            os._exit(0)
    return os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1])


def _hart():
    os.kill(os.getpid(), signal.SIGKILL)


def test_liegen_zwei_fassungsangaben_im_ordner_zaehlt_die_fremde(index, heim, monkeypatch):
    venv = _eigener_leser()
    (_bib(venv) / "rhino3dm-9.2.0.dist-info").mkdir()
    rc, aus, fehler = t._holen(r._nur_rhino(index, monkeypatch))
    assert rc == 0 and "rhino3dm 9.5.0" in aus and "«3dm-venv-9.5.0»" in aus, aus + fehler
    assert (t._ordner() / "3dm-venv-9.5.0" / FREMD).read_text() == "von Hand"


@pytest.mark.parametrize("art,name,wort", [("ohne-rhino", "3dm-venv-alt", "ohne Rhino-Leser"),
                                           ("defekt", "3dm-venv-9.2.0", "startet nicht")])
def test_auch_eine_umgebung_ohne_brauchbaren_leser_bleibt_liegen(index, heim, monkeypatch, art, name, wort):
    venv = _eigener_leser("9.2.0", python_weg=art == "defekt")
    if art == "ohne-rhino":
        for p in _bib(venv).glob("rhino3dm*"):
            shutil.rmtree(p)
    rc, aus, fehler = t._holen(r._nur_rhino(index, monkeypatch))
    assert rc == 0 and wort in aus and f"«{name}»" in aus, aus + fehler
    assert (t._ordner() / name / FREMD).read_text() == "von Hand" and _lage() == ["3dm-venv", name]


def test_waehrend_der_neue_entsteht_steht_der_alte_am_platz_und_startet(index, heim, monkeypatch):
    venv, gesehen = _eigener_leser(), []

    def ausfuehren(argv, **k):
        if "venv" in argv or "install" in argv:
            gesehen.append(_fassung(venv / "bin" / "python"))
        return subprocess.run(argv, **k)
    assert t._holen(r._nur_rhino(index, monkeypatch, ausfuehren=ausfuehren))[0] == 0
    assert gesehen == ["9.5.0", "9.5.0"]


def test_ein_zweiter_lauf_wartet_nicht_und_ruehrt_nichts_an(index, heim, monkeypatch):
    venv, zweiter = _eigener_leser(), []

    def ausfuehren(argv, **k):
        if "install" in argv:
            zweiter.append(t._holen(r._nur_rhino(index, monkeypatch)))
            raise subprocess.TimeoutExpired("pip", 1)
        return subprocess.run(argv, **k)
    rc, _, _ = t._holen(r._nur_rhino(index, monkeypatch, ausfuehren=ausfuehren))
    ((rc2, _, fehler2),) = zweiter
    assert rc == rc2 == 3 and "ein anderer Lauf von Visbox" in fehler2 and "warten" in fehler2, fehler2
    assert (venv / FREMD).exists() and _fassung(venv / "bin" / "python") == "9.5.0" and _lage() == ["3dm-venv"]
    assert t._holen(r._nur_rhino(index, monkeypatch))[0] == 0, "die Sperre endet mit dem Lauf"


@pytest.mark.parametrize("eigener", [True, False], ids=["mit-eigenem", "erste-einrichtung"])
def test_endet_nur_visbox_waehrend_pip_eingerichtet_wird_schreibt_nichts_weiter(heim, eigener):
    """``python -m venv`` startet ensurepip als eigenen Prozess; der überlebte bisher und schrieb in den Ordner."""
    venv = _eigener_leser() if eigener else t._ordner() / "3dm-venv"
    kind = subprocess.Popen(
        [sys.executable, "-c", "import sys; sys.path.insert(0, sys.argv[1])\nfrom aiimaging import bausteine as B\necht = B.Lauf\n"
         "B.Lauf = lambda ordner: echt(ordner=ordner, dateien=())\nB.GEHOLT = ('rhino',)\n"
         "B.PIP_INDEX = 'http://127.0.0.1:9/simple'\nsys.exit(B.main([]))", str(r.SRC)],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)

    def enkel() -> list[int]:
        aus = []
        for n in filter(str.isdigit, os.listdir("/proc")):
            try:
                zeile = Path(f"/proc/{n}/cmdline").read_bytes()
                gruppe = os.getpgid(int(n))
            except OSError:
                continue
            if gruppe == kind.pid and b"ensurepip" in zeile and zeile.startswith(os.fsencode(t._ordner())):
                aus.append(int(n))
        return aus
    try:
        frist = time.monotonic() + 60
        while not enkel():
            assert kind.poll() is None and time.monotonic() < frist
            time.sleep(0.01)
        kind.terminate()
        kind.wait(60)
        assert enkel() == [], "ein Kindprozess schreibt weiter"
    finally:
        try:
            os.killpg(kind.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    assert kind.returncode == 130 and _lage() == ["3dm-venv"] * eigener
    assert not eigener or ((venv / FREMD).exists() and _fassung(venv / "bin" / "python") == "9.5.0")


def test_laesst_sich_der_halbe_neue_nicht_loeschen_steht_der_alte_trotzdem_am_platz(index, heim, monkeypatch):
    venv = _eigener_leser()
    monkeypatch.setattr(B.shutil, "rmtree", lambda *a, **k: None)
    assert t._holen(r._nur_rhino(index, monkeypatch, summe="0" * 64))[0] == 3
    assert (venv / FREMD).exists() and _fassung(venv / "bin" / "python") == "9.5.0"
    monkeypatch.undo()
    monkeypatch.setenv("HOME", str(heim))
    assert t._holen(r._nur_rhino(index, monkeypatch))[0] == 0
    assert _lage() == ["3dm-venv", "3dm-venv-9.5.0"], "der nächste Lauf räumt den eigenen Rest weg"


@pytest.mark.parametrize("wann", ["venv", "install"])
def test_nach_hartem_ende_beim_anlegen_steht_der_alte_und_der_rest_faellt_weg(index, heim, monkeypatch, wann):
    venv = _eigener_leser()

    def ausfuehren(argv, **k):
        if wann in argv:
            _hart()
        return subprocess.run(argv, **k)
    lauf = r._nur_rhino(index, monkeypatch, ausfuehren=ausfuehren)
    assert _im_kind(lambda: B.holen(lauf)) == -signal.SIGKILL
    assert (venv / FREMD).exists() and _fassung(venv / "bin" / "python") == "9.5.0"
    assert t._holen(r._nur_rhino(index, monkeypatch, summe="0" * 64))[0] == 3
    assert (venv / FREMD).exists() and _lage() == ["3dm-venv"]


@pytest.mark.parametrize("schritt", ["vor-dem-tausch", "nach-dem-tausch", "zwischen-zwei-schritten"])
@pytest.mark.parametrize("weg", ["holen", "laden"])
def test_nach_hartem_ende_im_tausch_steht_beim_naechsten_start_ein_ganzer_leser_da(index, heim, monkeypatch, schritt, weg):
    _eigener_leser()
    lauf, echt, umbenennen = r._nur_rhino(index, monkeypatch), B._vertauschen, os.rename

    def vertauschen(a, b):
        if schritt == "vor-dem-tausch":
            _hart()
        if schritt == "nach-dem-tausch":
            assert echt(a, b)
            _hart()
        return False

    def rename(a, b):
        umbenennen(a, b)
        _hart()
    with monkeypatch.context() as m:
        m.setattr(B, "_vertauschen", vertauschen)
        m.setattr(B.os, "rename", rename)
        assert _im_kind(lambda: B.holen(lauf)) == -signal.SIGKILL
    if weg == "laden":
        python = importeur.finde_3dm_python()
        assert _fassung(python) in ("9.5.0", "9.2.0")
    rc, aus, fehler = t._holen(r._nur_rhino(index, monkeypatch))
    assert rc == 0 and _fassung(t._ordner() / "3dm-venv" / "bin" / "python") == "9.2.0", aus + fehler
    assert _lage() == ["3dm-venv", "3dm-venv-9.5.0"], aus
    assert (t._ordner() / "3dm-venv-9.5.0" / FREMD).read_text() == "von Hand"
    if weg == "holen":
        assert "«3dm-venv-9.5.0»" in aus and ("vollendet" in aus) is (schritt != "vor-dem-tausch"), aus


@pytest.mark.parametrize("zweiter_geht", [True, False])
def test_kann_das_dateisystem_nicht_vertauschen_geht_es_in_zwei_schritten(index, heim, monkeypatch, zweiter_geht):
    venv, echt = _eigener_leser(), os.rename
    monkeypatch.setattr(B, "_vertauschen", lambda a, b: False)

    def rename(a, b):
        if not zweiter_geht and Path(a).name == "3dm-venv-neu":
            raise OSError(errno.EIO, "x")
        echt(a, b)
    monkeypatch.setattr(B.os, "rename", rename)
    rc, aus, _ = t._holen(r._nur_rhino(index, monkeypatch))
    assert rc == (0 if zweiter_geht else 3), aus
    assert _lage() == (["3dm-venv", "3dm-venv-9.5.0"] if zweiter_geht else ["3dm-venv"])
    assert _fassung(venv / "bin" / "python") == ("9.2.0" if zweiter_geht else "9.5.0")
    assert (venv.with_name("3dm-venv-9.5.0" if zweiter_geht else "3dm-venv") / FREMD).exists()


def test_vertauscht_wird_in_einem_einzigen_schritt(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    for p in (a, b):
        p.mkdir()
        (p / p.name).write_text("")
    assert B._vertauschen(a, b) and (a / "b").exists() and (b / "a").exists()
    with pytest.raises(FileNotFoundError):
        B._vertauschen(a, tmp_path / "fehlt")


@pytest.mark.parametrize("wo", ["beim-tausch", "beim-aufraeumen"])
def test_ein_signal_im_tausch_oder_beim_aufraeumen_unterbricht_nichts(index, heim, monkeypatch, wo):
    """Solange getauscht oder aufgeräumt wird, sind die Abbruchsignale gesperrt."""
    venv, gesperrt = _eigener_leser(), []
    name = "_vertauschen" if wo == "beim-tausch" else "_bau_anhalten"
    echt = getattr(B, name)
    monkeypatch.setattr(B, name, lambda *a: (gesperrt.append(signal.pthread_sigmask(signal.SIG_BLOCK, ())), echt(*a))[1])
    rc, aus, _ = t._holen(r._nur_rhino(index, monkeypatch, **({} if wo == "beim-tausch" else {"summe": "0" * 64})))
    assert rc == (0 if wo == "beim-tausch" else 3) and gesperrt, aus
    assert all(set(B.ABBRUCHSIGNALE) <= m for m in gesperrt) and venv.exists()


def test_ein_fremder_ordner_mit_dem_namen_des_baus_bleibt(index, heim, monkeypatch):
    """Auch dann, wenn die Sperrdatei ihn nennt: Die Dateinummer stimmt nicht."""
    _eigener_leser()
    fremd = _eigener_leser(ordner="3dm-venv-neu")
    (t._ordner() / B.RHINO_SPERRE).write_text(f'{{"bau": "3dm-venv-neu", "ino": {fremd.stat().st_ino + 1}}}')
    assert t._holen(r._nur_rhino(index, monkeypatch, summe="0" * 64))[0] == 3
    assert t._holen(r._nur_rhino(index, monkeypatch))[0] == 0
    assert (fremd / FREMD).read_text() == "von Hand" and _lage() == ["3dm-venv", "3dm-venv-9.5.0", "3dm-venv-neu"]


@pytest.mark.parametrize("inhalt", ["", "{", "[]", '{"bau": "../3dm-venv", "ino": 1}', '{"bau": "himmel", "ino": 1}', "\x00" * 50])
def test_eine_beschaedigte_sperrdatei_aendert_nichts(index, heim, monkeypatch, inhalt):
    _eigener_leser()
    (t._ordner() / B.RHINO_SPERRE).write_text(inhalt)
    assert B.rhino_aufraeumen(t._ordner()) == "" and _lage() == ["3dm-venv"]
    assert (t._ordner() / "3dm-venv" / FREMD).exists()


def test_eine_abgebrochene_erste_einrichtung_gilt_nicht_als_fremder_leser(index, heim, monkeypatch):
    def ausfuehren(argv, **k):
        if "install" in argv:
            (_bib(t._ordner() / "3dm-venv") / "rhino3dm").mkdir()
            _hart()
        return subprocess.run(argv, **k)
    lauf = r._nur_rhino(index, monkeypatch, ausfuehren=ausfuehren)
    assert _im_kind(lambda: B.holen(lauf)) == -signal.SIGKILL
    rc, aus, _ = t._holen(r._nur_rhino(index, monkeypatch))
    assert rc == 0 and "bisherige" not in aus and _lage() == ["3dm-venv"], aus


@pytest.mark.parametrize("fassung", ["9.5.0", "8.17.0"])
def test_wer_eine_abgebrochene_einrichtung_von_hand_vollendet_behaelt_sie(index, heim, monkeypatch, fassung):
    def ausfuehren(argv, **k):
        if "install" in argv:
            _hart()
        return subprocess.run(argv, **k)
    lauf, venv = r._nur_rhino(index, monkeypatch, ausfuehren=ausfuehren), t._ordner() / "3dm-venv"
    assert _im_kind(lambda: B.holen(lauf)) == -signal.SIGKILL
    zipfile.ZipFile(io.BytesIO(r._wheel(fassung))).extractall(_bib(venv))
    (venv / FREMD).write_text("von Hand")
    rc, aus, fehler = t._holen(r._nur_rhino(index, monkeypatch))
    assert rc == 0 and (t._ordner() / f"3dm-venv-{fassung}" / FREMD).exists(), aus + fehler


def test_laesst_sich_der_alte_nicht_benennen_vollendet_es_der_naechste_lauf(index, heim, monkeypatch):
    _eigener_leser()
    lauf = r._nur_rhino(index, monkeypatch)
    with monkeypatch.context() as m:
        m.setattr(B.os, "rename", lambda *a: (_ for _ in ()).throw(OSError(errno.EBUSY, "x")))
        rc, aus, _ = t._holen(lauf)
    assert rc == 0 and "liegt im Ordner «3dm-venv-neu»" in aus and (t._ordner() / "3dm-venv-neu" / FREMD).exists(), aus
    rc, aus, _ = t._holen(r._nur_rhino(index, monkeypatch))
    assert rc == 0 and "vollendet" in aus and _lage() == ["3dm-venv", "3dm-venv-9.5.0"], aus
    assert (t._ordner() / "3dm-venv-9.5.0" / FREMD).exists()


def test_nach_dem_tausch_macht_die_sperrdatei_aus_dem_gelungenen_keinen_fehlschlag(index, heim, monkeypatch):
    _eigener_leser()
    echt = B._merken
    monkeypatch.setattr(B, "_merken", lambda fd, **s: echt(fd, **s) if s else (_ for _ in ()).throw(OSError(errno.EIO, "x")))
    rc, aus, fehler = t._holen(r._nur_rhino(index, monkeypatch))
    assert rc == 0 and "liegt im Ordner «3dm-venv-9.5.0»" in aus and "unverändert" not in aus, aus + fehler
    assert _lage() == ["3dm-venv", "3dm-venv-9.5.0"]


def test_pip_in_jedem_ordner_wirkt_auf_diesen_ordner(index, heim, monkeypatch):
    venv = t._ordner() / "3dm-venv"
    subprocess.run([sys.executable, "-I", "-m", "venv", str(venv)], check=True)
    zipfile.ZipFile(io.BytesIO(r._wheel("9.5.0"))).extractall(_bib(venv))
    assert t._holen(r._nur_rhino(index, monkeypatch))[0] == 0
    for ordner, fassung in ((venv, "9.2.0"), (venv.with_name("3dm-venv-9.5.0"), "9.5.0")):
        aus = subprocess.run([str(ordner / "bin" / "pip"), "show", "rhino3dm"], capture_output=True, text=True)
        assert f"Version: {fassung}" in aus.stdout, aus.stdout + aus.stderr
        assert "3dm-venv-neu" not in (ordner / "bin" / "activate").read_text(), ordner.name


def test_zum_weiterbenutzen_raet_der_satz_nur_bei_einem_leser_der_startet(index, heim, monkeypatch):
    _eigener_leser(python_weg=True)
    _, aus, _ = t._holen(r._nur_rhino(index, monkeypatch))
    assert "«3dm-venv-9.5.0»" in aus and r.ENV not in aus, aus


def test_ein_frueher_weggelegter_leser_steht_im_satz(index, heim, monkeypatch):
    _eigener_leser(ordner="3dm-venv-9.5.0")
    _eigener_leser("8.17.0")
    _, aus, _ = t._holen(r._nur_rhino(index, monkeypatch, summe="0" * 64))
    assert "Schon früher weggelegt: «3dm-venv-9.5.0»." in aus, aus


# ------------------------------------------------------------------------------------- Satz 2
#: Gemessen am 22.12.2026 mit dem echten Leser: belegte Blöcke der Umgebung unter Python 3.11, der grössten von dreien.
#: Die Gegenlesung von A1365 nennt 47 bis 54 MB; dort zählt das verlinkte Python des Systems mit.
GEMESSEN, GEGENLESEN = 39_460_864, 54_000_000


def test_der_platzbedarf_deckt_die_gemessene_groesse():
    bedarf = B.platzbedarf(None, {"rhino": (0, B.RHINO_GROESSE)})
    assert GEMESSEN < GEGENLESEN <= bedarf < 2 * GEMESSEN, bedarf


@pytest.mark.parametrize("frei,geht", [(50_000_000, False), (60_000_000, True)])
def test_zu_wenig_platz_sagt_visbox_vor_dem_ersten_abruf(index, heim, monkeypatch, frei, geht):
    lauf = r._nur_rhino(index, monkeypatch)
    echt = B.shutil.disk_usage
    monkeypatch.setattr(B.shutil, "disk_usage", lambda p: echt(p)._replace(free=frei))
    if geht:
        assert t._holen(lauf)[0] == 0
    else:
        with pytest.raises(B.Abgewiesen, match="Platz schaffen"):
            B.holen(lauf)
        assert index.log == [] and not (t._ordner() / "3dm-venv").exists()


# ------------------------------------------------------------------------------------- Satz 3
@pytest.mark.parametrize("ort", ["weg", "ordner", "kein-programm"])
def test_zeigt_die_einstellung_ins_leere_nennt_der_satz_den_befehl_der_sie_nennt(heim, tmp_path, monkeypatch, ort):
    ziel = tmp_path / "leser"
    if ort == "ordner":
        ziel.mkdir()
    if ort == "kein-programm":
        ziel.write_text("kein Programm")
    monkeypatch.setenv(r.ENV, str(ziel))
    satz = r._satz(tmp_path)
    assert "startet nicht" in satz and "eigene Einstellung" in satz and "«visbox --selbsttest»" in satz, satz
    assert r.BEFEHL not in satz and str(tmp_path) not in satz, "Holen allein änderte nichts"
    assert satz.index("«visbox") < 120, "der Knoten zeigt vier Zeilen"
    assert "Visbox neu starten" in satz, "die laufende Visbox kennt nur die alte Angabe"
    zeile = r._selbsttest(heim, **{r.ENV: str(ziel)})
    assert zeile.startswith("Rhino-Leser: fehlt.") and f"{r.ENV} berichtigen oder entfernen" in zeile, zeile


def test_startet_der_geholte_leser_nicht_nennt_der_satz_nur_den_befehl(heim, tmp_path):
    p = t._ordner() / "3dm-venv" / "bin" / "python"
    p.parent.mkdir(parents=True)
    p.write_text("kein Programm")
    satz = r._satz(tmp_path)
    assert "startet nicht" in satz and f"«{r.BEFEHL}»" in satz and r.ENV not in satz, satz
    assert satz.index(r.BEFEHL) < 90, satz


@pytest.mark.parametrize("eigene_einstellung", [False, True])
def test_ist_der_leser_zu_alt_nennt_der_satz_den_befehl(heim, tmp_path, monkeypatch, eigene_einstellung):
    venv = _eigener_leser("8.17.0")
    if eigene_einstellung:
        monkeypatch.setenv(r.ENV, str(venv / "bin" / "python"))
    satz = r._satz(tmp_path)
    assert "zu alt" in satz and "9.2.0" in satz, satz
    befehl = "visbox --selbsttest" if eigene_einstellung else r.BEFEHL
    assert f"«{befehl}»" in satz and satz.index(befehl) < 140, satz
    assert ("Visbox neu starten" in satz) is eigene_einstellung and r.ENV not in satz, satz


def test_wo_der_befehl_nichts_holt_steht_der_weg_von_hand(heim, tmp_path, monkeypatch):
    p = t._ordner() / "3dm-venv" / "bin" / "python"
    p.parent.mkdir(parents=True)
    p.write_text("kein Programm")
    monkeypatch.setattr(start.platform, "machine", lambda: "arm64")
    satz = r._satz(tmp_path)
    assert "startet nicht" in satz and r.BEFEHL not in satz and "HINWEIS-LIZENZEN.txt" in satz, satz


# ------------------------------------------------------------------------------------- Satz 4
def test_jeder_aufruf_von_pip_verlangt_pruefsummen_isolated_und_den_festen_index(server, heim, monkeypatch):
    """Der erste richtet die IFC-Umgebung ein, der zweite den Rhino-Leser."""
    monkeypatch.setenv("PIP_INDEX_URL", "http://127.0.0.1:9/simple")
    gesehen, innen = {}, t._Ausfuehren()

    def ausfuehren(argv, **kw):
        if "pip" in argv and "install" in argv:
            gesehen[Path(argv[0]).parents[1].name] = (list(argv), kw["env"], Path(argv[-1]).read_text(encoding="utf-8"))
        return innen(argv, **kw)
    assert t._holen(t._lauf(server, ausfuehren=ausfuehren))[0] == 0
    assert list(gesehen) == ["ifc-venv", "3dm-venv"]
    for name, (argv, env, text) in gesehen.items():
        assert {"--require-hashes", "--isolated", "--only-binary=:all:"} <= set(argv), name
        assert argv[argv.index("--index-url") + 1] == "https://pypi.org/simple" and argv.count("--index-url") == 1, name
        assert not {"--extra-index-url", "--find-links", "--trusted-host", "--no-deps"} & set(argv), name
        assert env == B.pip_umgebung() and "--hash=sha256:" in text and "://" not in text, name
