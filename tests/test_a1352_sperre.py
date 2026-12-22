"""A1352 «Absturz sperrt nicht»: nach einem Absturz rechnet die Mappe sofort weiter.

**Der Befund (Suche als frischer Nutzer, 22.12.2026):** Nach KILL, geschlossenem Terminal
oder voller Platte blieb ``lauf.sperre`` liegen, und die Mappe war vier Stunden zu. Die
Prozessnummer stand darin, gelesen hat sie niemand.

Die Abstürze hier sind echte: Ein zweites Programm rechnet über ``arbeitsgang.rechne`` und
wird mitten in der Bildstufe beendet.
"""

import datetime
import errno
import json
import os
import signal
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from aiimaging import arbeitsgang, modellladen, projekt
from aiimaging.kette import ART_GEOMETRIE, ART_MULTIPASS, ART_QA, ART_RENDER

SRC = Path(__file__).resolve().parents[1] / "src"


def _glb(pfad: Path) -> Path:
    js = json.dumps({"asset": {"version": "2.0"}}).encode()
    js += b" " * (-len(js) % 4)
    pfad.parent.mkdir(parents=True, exist_ok=True)
    pfad.write_bytes(struct.pack("<4sIIII", b"glTF", 2, 20 + len(js), len(js), 0x4E4F534A) + js)
    return pfad


def _tabelle(im_bild=lambda: None) -> dict:
    def datei(out_dir, name):
        p = Path(out_dir) / name
        p.write_text(name, encoding="utf-8")
        return str(p)

    def render(*, knoten, eingaben, out_dir):
        im_bild()
        return {"status": "ok", "bild_png": datei(out_dir, "bild.png")}

    return {
        ART_GEOMETRIE: lambda *, knoten, eingaben, out_dir: {
            "glb_path": datei(out_dir, "m.glb"), "up_axis": "Y", "bbox": [[0, 0, 0], [8, 5, 3]]},
        ART_MULTIPASS: lambda *, knoten, eingaben, out_dir: {
            "status": "ok", "depth_png": datei(out_dir, "t.png"),
            "beauty_png": datei(out_dir, "b.png")},
        ART_RENDER: render,
        ART_QA: lambda *, knoten, eingaben, out_dir: {
            "status": "ok", "bestanden": True, "score": 0.9, "schwelle": 0.65}}


@pytest.fixture(autouse=True)
def datenordner(tmp_path, monkeypatch):
    """Ein eigener Datenordner, auch für die gestarteten Programme."""
    for name in ("XDG_DATA_HOME", "LOCALAPPDATA", "HOME"):
        monkeypatch.setenv(name, str(tmp_path / "daten"))
    monkeypatch.setattr(arbeitsgang, "SPERRE_LEER_WARTEN_S", 0.2, raising=False)
    return tmp_path / "daten"


@pytest.fixture
def mappe(tmp_path):
    wurzel = tmp_path / "mappe"
    arbeitsgang.lege_an(wurzel, _glb(wurzel / "haus.glb"),
                        einstellungen={"prompt": "Abendlicht", "seed": 7, "up_axis": "Y"})
    return wurzel


PROGRAMM = """
import sys, time
sys.path[:0] = [{src!r}, {tests!r}]
import test_a1352_sperre as t
from aiimaging import arbeitsgang
def im_bild():
    print("rechnet", flush=True)
    time.sleep(60)
arbeitsgang.rechne(sys.argv[1], ausfuehrer=t._tabelle(im_bild))
"""


@pytest.fixture
def zweites_programm():
    """Startet ein Programm, das in der Mappe rechnet, und wartet, bis es im Bild steckt."""
    offen = []

    def starte(mappe, **umgebung):
        p = subprocess.Popen(
            [sys.executable, "-c", PROGRAMM.format(src=str(SRC), tests=str(Path(__file__).parent)),
             str(mappe)], stdout=subprocess.PIPE, text=True, env={**os.environ, **umgebung})
        offen.append(p)
        assert p.stdout.readline().strip() == "rechnet"
        return p

    yield starte
    for p in offen:
        p.kill()
        p.wait()
        p.stdout.close()


def _rechne(mappe):
    return arbeitsgang.rechne(mappe, ausfuehrer=_tabelle())


def _sperre(mappe) -> Path:
    return mappe / arbeitsgang.SPERRDATEI


def _gesperrt(mappe) -> str:
    with pytest.raises(arbeitsgang.ArbeitsgangError, match="läuft schon eine Rechnung") as f:
        _rechne(mappe)
    return str(f.value)


# ------------------------------------------------------------------ 1 · Absturz

@pytest.mark.parametrize("name", ["SIGKILL", "SIGHUP", "SIGTERM"])
def test_nach_einem_absturz_rechnet_die_mappe_sofort(mappe, zweites_programm, name):
    if not hasattr(signal, name):
        pytest.skip(f"{name} gibt es hier nicht")
    p = zweites_programm(mappe)
    p.send_signal(getattr(signal, name))
    p.wait()
    assert _sperre(mappe).exists(), "sonst misst diese Probe nichts"

    ergebnis = _rechne(mappe)

    assert ergebnis["lauf"]["status"] == "ok" and not _sperre(mappe).exists()


def test_nach_absturz_und_leeren_dateien_rechnet_die_mappe(mappe, zweites_programm):
    """Ein Stromausfall kann Dateien als Nullen zurücklassen."""
    p = zweites_programm(mappe)
    p.kill()
    p.wait()
    _sperre(mappe).write_bytes(b"\0" * 140)
    assert _rechne(mappe)["vermerkt"] == 1


def test_eine_kopie_der_abgestuerzten_mappe_ist_auch_frei(mappe, zweites_programm, tmp_path):
    import shutil
    p = zweites_programm(mappe)
    p.kill()
    p.wait()
    kopie = tmp_path / "kopie"
    shutil.copytree(mappe, kopie)
    assert _rechne(mappe)["vermerkt"] == 1
    assert _rechne(kopie)["vermerkt"] == 1


# ------------------------------------------------------------------ 2 · volle Platte

def _platte_voll(monkeypatch, name: str):
    """Schreiben in die Datei ``name`` scheitert wie auf einer vollen Platte."""
    echt, voll = os.fdopen, {"an": True}
    wege = {}
    oeffne = os.open

    def merke(pfad, *a, **k):
        kennung = oeffne(pfad, *a, **k)
        wege[kennung] = Path(pfad).name
        return kennung

    def fdopen(kennung, *a, **k):
        if voll["an"] and wege.get(kennung) == name:
            os.close(kennung)
            raise OSError(errno.ENOSPC, "No space left on device")
        return echt(kennung, *a, **k)

    monkeypatch.setattr(os, "open", merke)
    monkeypatch.setattr(os, "fdopen", fdopen)
    return voll


def test_eine_volle_platte_laesst_keine_sperre_zurueck(mappe, monkeypatch):
    voll = _platte_voll(monkeypatch, arbeitsgang.SPERRDATEI)
    with pytest.raises(OSError, match="No space"):
        _rechne(mappe)
    assert not _sperre(mappe).exists()
    voll["an"] = False
    assert _rechne(mappe)["vermerkt"] == 1


def test_eine_sperre_mit_0_byte_sperrt_weder_rechnen_noch_neue_fassung(tmp_path, monkeypatch):
    start = tmp_path / "start"
    mappe = Path(modellladen.lade(start, "Haus.glb", _glb(tmp_path / "a.glb").read_bytes())["mappe"])
    _sperre(mappe).touch()
    ergebnis = modellladen.lade(start, "Haus.glb", (tmp_path / "a.glb").read_bytes())
    assert ergebnis["stand"] == "geladen", ergebnis["satz"]
    assert projekt.modellfassung(projekt.oeffne(mappe)["projekt"]) == 2
    _sperre(mappe).touch()
    p = projekt.oeffne(mappe)["projekt"]
    p["einstellungen"] = {"prompt": "x", "up_axis": "Y"}
    projekt.speichere(p, mappe)
    assert _rechne(mappe)["vermerkt"] == 1


def test_eine_eben_angelegte_leere_sperre_bekommt_zeit_fuer_ihren_inhalt(mappe, monkeypatch):
    """Zwischen Anlegen und Schreiben ist jede Sperre leer. Das ist kein Absturz."""
    monkeypatch.setattr(arbeitsgang, "SPERRE_LEER_WARTEN_S", 5.0, raising=False)
    _sperre(mappe).touch()
    inhalt = json.dumps({"begonnen": arbeitsgang._jetzt_iso(), "pid": 1})
    threading.Timer(0.3, lambda: _sperre(mappe).write_text(inhalt)).start()
    _gesperrt(mappe)
    assert _sperre(mappe).read_text() == inhalt


# ------------------------------------------------------------------ 3 · es rechnet wirklich

def test_ein_lauf_in_einem_zweiten_programm_sperrt_weiter(mappe, zweites_programm):
    p = zweites_programm(mappe)
    satz = _gesperrt(mappe)
    assert "auf diesem Rechner" in satz and "löscht" not in satz
    assert p.poll() is None and _sperre(mappe).exists()
    p.kill()
    p.wait()
    assert _rechne(mappe)["vermerkt"] == 1


def test_ein_langer_lauf_wird_auch_nach_der_frist_nicht_uebernommen(
        mappe, zweites_programm, monkeypatch):
    zweites_programm(mappe)
    monkeypatch.setattr(arbeitsgang, "SPERRFRIST_S", -1)
    _gesperrt(mappe)


def test_ein_lauf_im_selben_programm_sperrt_auch(mappe):
    gesehen = []
    arbeitsgang.rechne(mappe, ausfuehrer=_tabelle(lambda: gesehen.append(_gesperrt(mappe))))
    assert len(gesehen) == 1 and not _sperre(mappe).exists()


def test_eine_wiederverwendete_prozessnummer_zaehlt_nicht(mappe, zweites_programm):
    """In der Sperre steht die Nummer eines Programms, das lebt und nichts damit zu tun hat."""
    p = zweites_programm(mappe)
    p.kill()
    p.wait()
    satz = json.loads(_sperre(mappe).read_text())
    satz["pid"] = os.getpid()
    _sperre(mappe).write_text(json.dumps(satz))
    assert _rechne(mappe)["vermerkt"] == 1


def test_der_weg_fuer_windows(mappe, monkeypatch):
    """Nachgestellt: ``msvcrt.locking`` sperrt ein Byte ab dem Lesezeiger, ``fcntl`` fehlt."""
    fcntl = pytest.importorskip("fcntl")
    import types

    def locking(griff, art, anzahl):
        assert os.lseek(griff, 0, os.SEEK_CUR) > 4096, "sonst wäre der Inhalt gesperrt"
        try:
            fcntl.flock(griff, fcntl.LOCK_EX | (fcntl.LOCK_NB if art == 2 else 0))
        except BlockingIOError as fehler:
            raise PermissionError(errno.EACCES, "gesperrt") from fehler

    monkeypatch.setitem(sys.modules, "msvcrt", types.SimpleNamespace(
        locking=locking, LK_LOCK=1, LK_NBLCK=2))
    monkeypatch.setitem(sys.modules, "fcntl", None)
    gesehen = []
    arbeitsgang.rechne(mappe, ausfuehrer=_tabelle(lambda: gesehen.append(_gesperrt(mappe))))
    assert "auf diesem Rechner" in gesehen[0]
    arbeitsgang._lege_sperre_an(_sperre(mappe))
    os.close(arbeitsgang._GEHALTEN.pop(str(_sperre(mappe)))[0])       # wie ein Absturz
    assert _rechne(mappe)["vermerkt"] == 1


def test_viele_zugleich_nach_einem_absturz_nur_einer_rechnet(mappe, zweites_programm):
    p = zweites_programm(mappe)
    p.kill()
    p.wait()
    zugleich, hoechstens, ergebnis = [], [], []
    los = threading.Barrier(12)

    def im_bild():
        zugleich.append(1)
        hoechstens.append(len(zugleich))
        time.sleep(0.3)
        zugleich.pop()

    def einer():
        los.wait()
        try:
            arbeitsgang.rechne(mappe, ausfuehrer=_tabelle(im_bild), cache=None)
            ergebnis.append("gerechnet")
        except arbeitsgang.ArbeitsgangError:
            ergebnis.append("abgewiesen")

    faeden = [threading.Thread(target=einer) for _ in range(12)]
    [f.start() for f in faeden]
    [f.join() for f in faeden]
    assert max(hoechstens) == 1 and "gerechnet" in ergebnis and len(ergebnis) == 12
    assert not _sperre(mappe).exists()


def test_uebernommen_wird_nacheinander(mappe, zweites_programm):
    """Solange ein anderer eine Sperre beurteilt, wartet der Nächste."""
    fcntl = pytest.importorskip("fcntl")
    p = zweites_programm(mappe)
    p.kill()
    p.wait()
    fertig = threading.Event()
    faden = threading.Thread(target=lambda: (_rechne(mappe), fertig.set()))
    with open(arbeitsgang._marken_ordner() / "uebernahme", "w") as anderer:
        fcntl.flock(anderer, fcntl.LOCK_EX)
        faden.start()
        assert not fertig.wait(1.0), "ohne zu warten übernommen"
        assert _sperre(mappe).exists()
    assert fertig.wait(10)
    faden.join()


def test_wer_inzwischen_begonnen_hat_wird_nicht_weggeraeumt(mappe, zweites_programm, monkeypatch):
    """Zwischen Urteil und Wegräumen liegt plötzlich eine andere Sperre da."""
    p = zweites_programm(mappe)
    p.kill()
    p.wait()
    neu = json.dumps({"begonnen": arbeitsgang._jetzt_iso(), "pid": 3})
    echt = arbeitsgang._sperrlage

    def urteil(inhalt):
        lage = echt(inhalt)
        if inhalt != neu:
            _sperre(mappe).write_text(neu)
        return lage

    monkeypatch.setattr(arbeitsgang, "_sperrlage", urteil)
    _gesperrt(mappe)
    assert _sperre(mappe).read_text() == neu


# ------------------------------------------------------------------ 4 · ein anderer Rechner

def test_die_sperre_eines_anderen_rechners_haelt_bis_zur_frist(
        mappe, zweites_programm, tmp_path):
    """Der andere Rechner hat einen eigenen Datenordner; auch sein Absturz ist nicht sichtbar."""
    fremd = str(tmp_path / "anderer-rechner")
    p = zweites_programm(mappe, XDG_DATA_HOME=fremd, HOME=fremd, LOCALAPPDATA=fremd)
    for _ in range(2):
        satz = _gesperrt(mappe)
        assert "anderer Rechner" in satz and "4 Stunden" in satz
        p.kill()
        p.wait()
    frueher = (datetime.datetime.now(datetime.timezone.utc)
               - datetime.timedelta(seconds=arbeitsgang.SPERRFRIST_S + 60))
    inhalt = json.loads(_sperre(mappe).read_text())
    inhalt["begonnen"] = frueher.isoformat()
    _sperre(mappe).write_text(json.dumps(inhalt))
    os.utime(_sperre(mappe), (frueher.timestamp(),) * 2)
    assert _rechne(mappe)["vermerkt"] == 1


def test_derselbe_heimatordner_auf_zwei_rechnern_ist_nicht_derselbe_rechner(
        mappe, zweites_programm, monkeypatch):
    zweites_programm(mappe)
    monkeypatch.setattr("platform.node", lambda: "ein-anderer")
    assert "anderer Rechner" in _gesperrt(mappe)


def test_eine_sperre_der_vorigen_fassung_haelt_bis_zur_frist(mappe):
    _sperre(mappe).write_text(json.dumps({"begonnen": arbeitsgang._jetzt_iso(), "pid": 1}))
    assert "ältere Fassung" in _gesperrt(mappe)


def test_die_kennung_verraet_keinen_namen(mappe, datenordner, monkeypatch):
    monkeypatch.setattr("platform.node", lambda: "buero-laptop")
    inhalt = {}
    arbeitsgang.rechne(mappe, ausfuehrer=_tabelle(
        lambda: inhalt.update(json.loads(_sperre(mappe).read_text()))))
    assert set(inhalt) == {"begonnen", "pid", "rechner", "marke"}
    import hashlib
    for verfahren in ("md5", "sha1", "sha256"):
        assert hashlib.new(verfahren, b"buero-laptop").hexdigest()[:16] not in json.dumps(inhalt)
    assert str(datenordner) not in json.dumps(inhalt)


# ------------------------------------------------------------------ aufräumen

def test_ohne_datenordner_gilt_die_frist_und_gerechnet_wird_trotzdem(mappe, datenordner):
    datenordner.write_text("eine Datei, wo der Ordner sein sollte")
    gesehen = []
    arbeitsgang.rechne(mappe, ausfuehrer=_tabelle(lambda: gesehen.append(_gesperrt(mappe))))
    assert "4 Stunden" in gesehen[0] and not _sperre(mappe).exists()


def test_nach_den_laeufen_bleibt_keine_marke_liegen(mappe, zweites_programm, datenordner):
    p = zweites_programm(mappe)
    p.kill()
    p.wait()
    _rechne(mappe)
    with pytest.raises(ValueError):
        arbeitsgang.rechne(mappe, ausfuehrer=_tabelle(), entwurf="ja")
    namen = [d.name for d in datenordner.rglob("laufmarken/*")]
    assert sorted(n.split("-")[0] for n in namen) == ["rechner", "uebernahme"], namen


def test_nur_die_eigene_sperre_wird_weggeraeumt(mappe):
    """Hat ein anderer Rechner nach der Frist übernommen, bleibt seine Sperre stehen."""
    fremd = json.dumps({"begonnen": arbeitsgang._jetzt_iso(), "pid": 2})
    arbeitsgang.rechne(mappe, ausfuehrer=_tabelle(lambda: _sperre(mappe).write_text(fremd)))
    assert _sperre(mappe).read_text() == fremd


def test_ein_verweis_ins_leere_haengt_nicht(mappe):
    try:
        _sperre(mappe).symlink_to(mappe / "gibt-es-nicht")
    except (OSError, NotImplementedError):
        pytest.skip("Verweise sind hier nicht erlaubt")
    _gesperrt(mappe)
