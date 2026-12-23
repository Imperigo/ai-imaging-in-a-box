"""A1457 «Puls kennt seine Visbox»: «steht» heisst der Abholer nur, wenn er wirklich steht.

Drei Fälle aus der Gegenlesung von A1359: Von zwei ``visbox`` an derselben Ablage endet eines (H1), der Rechner schläft
länger als zwei Takte (H2), ``visbox`` endet genau, während ein Start von Hand fertig wird (H3). H1 fährt den echten
Befehl zweimal; der Schlaf ist nachgestellt: Die Wanduhr springt, die Wartezeit läuft weiter.
"""
from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from aiimaging import abholer, knotenweg, start

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_a1303_puls import _nie_aufgerufen, _puls, _warte  # noqa: E402
from test_a1386_frueh_beenden import _Start, _anschluss  # noqa: E402

FRIST = knotenweg.PULS_FRIST_S
TAKT, KENNUNG = "AIIMAGING_ABHOLER_TAKT_S", "AIIMAGING_ABHOLER_KENNUNG"
nur_posix = pytest.mark.skipif(os.name != "posix", reason="Signale und Prozessgruppen sind POSIX")


@pytest.fixture(autouse=True)
def nichts_geerbt(monkeypatch):
    monkeypatch.delenv(TAKT, raising=False)
    monkeypatch.delenv(KENNUNG, raising=False)


@pytest.fixture
def ablage(tmp_path):
    ordner = tmp_path / "ablage"
    ordner.mkdir()
    return ordner


def _lauf(ablage, monkeypatch, t: float, takt=None, wer=None) -> None:
    """Ein Durchgang zur Zeit ``t``, gestartet von ``visbox`` ``wer`` oder ohne Angaben von Hand."""
    with monkeypatch.context() as m:
        if takt is not None:
            m.setenv(TAKT, str(takt))
        if wer is not None:
            m.setenv(KENNUNG, wer)
        abholer.durchgang(ablage, verarbeite=_nie_aufgerufen, _uhr=lambda: t)


def _um(ablage, t: float) -> dict:
    return knotenweg.abholer_zustand(ablage, _uhr=lambda: t)


def _altere(ablage: Path, sekunden: float) -> None:
    """Als wäre alles im Puls um so viel älter, auch in den Einträgen je ``visbox``."""
    def aelter(x):
        return {k: aelter(v) if isinstance(v, dict) else v - sekunden if k.endswith("epoch_s") else v
                for k, v in x.items()}
    (ablage / abholer.DATEI_PULS).write_text(json.dumps(aelter(_puls(ablage))), encoding="utf-8")


def _eintraege(ablage) -> dict:
    return _puls(ablage).get("visbox", {})


# --- Satz 1 (H1): zwei visbox an derselben Ablage ---------------------------------------

@nur_posix
@pytest.mark.parametrize("takt_b", ["1800", "3600"])
def test_endet_das_eine_visbox_laeuft_das_andere_weiter(tmp_path, takt_b):
    ort = tmp_path / "eins"
    eins = _Start(ort, befehl=["-m", "aiimaging", "--anschluss", str(_anschluss()), "--takt", "1800"])
    zwei = None
    try:
        def ruhend(nach=0.0):
            def suche():
                gefunden = list(ort.rglob(abholer.DATEI_PULS))
                if not gefunden:
                    return None
                puls = _puls(gefunden[0].parent)
                return gefunden[0].parent if not puls["laeuft"] and puls["zuletzt_epoch_s"] > nach else None
            return suche
        ablage = _warte(ruhend(), "der erste Durchgang des ersten visbox")
        zuerst = _puls(ablage)["zuletzt_epoch_s"]
        # Dieselbe Ablage: ein zweiter Ort für die Ausgabe, derselbe Datenordner.
        (tmp_path / "zwei").mkdir()
        (tmp_path / "zwei" / "daten").symlink_to(ort / "daten")
        zwei = _Start(tmp_path / "zwei", befehl=["-m", "aiimaging", "--anschluss", str(_anschluss()),
                                                 "--takt", takt_b])
        _warte(ruhend(zuerst), "der erste Durchgang des zweiten visbox")
        zwei.signal(signal.SIGINT)
        zwei.p.wait(30)
        assert eins.p.poll() is None, eins.ausgabe()
        _altere(ablage, FRIST + 30)
        zustand = knotenweg.abholer_zustand(ablage)
        assert zustand["zustand"] == "laeuft_leer" and zustand["takt_s"] == 1800.0, zustand
        eins.signal(signal.SIGINT)
        eins.p.wait(30)
        assert knotenweg.abholer_zustand(ablage)["zustand"] == "steht", "jetzt ist keines mehr da"
        assert not [f for f in _puls(ablage) if "eingestellt" in f or f == "visbox"], _puls(ablage)
    finally:
        eins.raeume()
        if zwei is not None:
            zwei.raeume()


@pytest.mark.parametrize("a, b", [(1800, 1800), (60, 1800), (1800, 60)])
@pytest.mark.parametrize("geht", ["a", "b"])
def test_es_bleibt_der_takt_des_andern(ablage, monkeypatch, a, b, geht):
    jetzt, takte = time.time(), {"a": a, "b": b}
    _lauf(ablage, monkeypatch, jetzt - 20, takt=a, wer="a")
    _lauf(ablage, monkeypatch, jetzt - 10, takt=b, wer="b")
    abholer.nimm_takt_zurueck(ablage, takte[geht], geht)
    bleibt = "b" if geht == "a" else "a"
    schlag = jetzt - (10 if bleibt == "b" else 20)
    ende = schlag + 2 * takte[bleibt] + FRIST
    assert _um(ablage, ende - 1)["zustand"] == "laeuft_leer"
    assert _um(ablage, ende + 1)["zustand"] == "steht", "auch das verbliebene kann ausfallen"
    assert list(_eintraege(ablage)) == [bleibt]


def test_ein_unbekanntes_visbox_nimmt_nichts_zurueck(ablage, monkeypatch):
    _lauf(ablage, monkeypatch, time.time(), takt=1800, wer="a")
    davor = (ablage / abholer.DATEI_PULS).read_bytes()
    abholer.nimm_takt_zurueck(ablage, 1800.0, "b")
    assert (ablage / abholer.DATEI_PULS).read_bytes() == davor


def test_das_laengere_bestimmt_die_frist(ablage, monkeypatch):
    jetzt = time.time()
    _lauf(ablage, monkeypatch, jetzt - 40, takt=1800, wer="lang")
    _lauf(ablage, monkeypatch, jetzt - 10, takt=60, wer="kurz")
    assert _um(ablage, jetzt + 1000)["zustand"] == "laeuft_leer"
    assert set(_eintraege(ablage)) == {"lang", "kurz"}


# --- Ein hart beendetes visbox verdeckt nichts und reisst nichts mit --------------------

def test_ein_totes_visbox_mit_langem_takt_haelt_die_frist_nicht_lang(ablage, monkeypatch):
    jetzt = time.time()
    _lauf(ablage, monkeypatch, jetzt - 200, takt=86400, wer="tot")
    _lauf(ablage, monkeypatch, jetzt, takt=60, wer="neu")
    assert list(_eintraege(ablage)) == ["neu"]
    assert _um(ablage, jetzt + 2 * 60 + FRIST + 1)["zustand"] == "steht"


def test_stirbt_das_eine_mitten_im_durchgang_heisst_das_andere_nicht_steht(ablage, monkeypatch):
    jetzt = time.time()
    _lauf(ablage, monkeypatch, jetzt - 300, takt=1800, wer="lebt")
    with monkeypatch.context() as m:
        m.setenv(TAKT, "3600")
        m.setenv(KENNUNG, "stirbt")
        abholer._Herzschlag(ablage, _uhr=lambda: jetzt - 100)._schlage()
    abholer.lebenszeichen(ablage, "lebt", 1800.0, jetzt - 300)
    assert _um(ablage, jetzt + 60)["zustand"] == "laeuft_leer"
    assert _um(ablage, jetzt - 300 + 2 * 1800 + FRIST + 1)["zustand"] == "steht"


def test_ein_lebenszeichen_ist_kein_schlag(ablage, monkeypatch):
    jetzt = time.time()
    _lauf(ablage, monkeypatch, jetzt - 60, takt=1800, wer="a")
    davor = _puls(ablage)
    abholer.lebenszeichen(ablage, "a", 1800.0, jetzt - 60)
    danach = _puls(ablage)
    assert danach["visbox"]["a"].pop("lebt_epoch_s") >= jetzt - 1
    del davor["visbox"]["a"]["lebt_epoch_s"]
    assert danach == davor


def test_ein_verdraengtes_visbox_traegt_sich_wieder_ein(ablage, monkeypatch):
    """Eine ältere Fassung an derselben Ablage schreibt den Puls neu und nimmt am Ende alles zurück."""
    jetzt = time.time()
    _lauf(ablage, monkeypatch, jetzt - 300, takt=1800, wer="a")
    _lauf(ablage, monkeypatch, jetzt - 200, takt=1800)
    assert not _eintraege(ablage)
    abholer.nimm_takt_zurueck(ablage, 1800.0)
    assert _um(ablage, jetzt)["zustand"] == "steht"
    abholer.lebenszeichen(ablage, "a", 1800.0, jetzt - 300)
    assert _um(ablage, jetzt)["zustand"] == "laeuft_leer"
    assert _um(ablage, jetzt - 300 + 2 * 1800 + FRIST + 1)["zustand"] == "steht"


# --- Satz 2 (H2): nach dem Schlaf -------------------------------------------------------

class _Uhr:
    """``time`` für ``start``: Die Wanduhr springt um ``schlaf``, die andere nicht, wie im Schlaf unter Linux."""

    def __init__(self):
        self.schlaf = 0.0

    def time(self):
        return time.time() + self.schlaf

    def __getattr__(self, name):
        return getattr(time, name)


def _schleife(ablage, takt, env, zaehler: Path):
    befehl = [sys.executable, "-c", f"open({str(zaehler)!r}, 'a').write('x')"]
    schleife = start._Abholschleife(befehl, takt, {**os.environ, **env})
    schleife.ablage = ablage
    return schleife


def test_nach_dem_schlaf_folgt_der_naechste_durchgang_gleich(ablage, tmp_path, monkeypatch):
    uhr, zaehler = _Uhr(), tmp_path / "durchgaenge"
    monkeypatch.setattr(start, "time", uhr, raising=False)
    monkeypatch.setattr(start, "BLICK_S", 0.2, raising=False)
    zaehler.touch()
    schleife = _schleife(ablage, 1800.0, {}, zaehler)
    schleife.starte()
    try:
        _warte(lambda: zaehler.read_text() == "x", "der erste Durchgang")
        time.sleep(1)
        assert zaehler.read_text() == "x", "ohne Schlaf bleibt es beim Takt"
        uhr.schlaf = 3 * 1800.0
        _warte(lambda: zaehler.read_text() == "xx", "der Durchgang nach dem Aufwachen")
        time.sleep(1)
        assert zaehler.read_text() == "xx", "danach gilt wieder der Takt"
    finally:
        schleife.beende()


def test_der_blick_ist_kurz_genug_fuer_60_sekunden():
    assert 0 < start.BLICK_S <= 30
    assert abholer.LEBT_FRIST_S >= 3 * start.BLICK_S
    assert abholer.LEBT_FRIST_S + start.BLICK_S < FRIST, "ein Toter fällt heraus, bevor der andere «steht» heisst"


def test_eine_zurueckgestellte_uhr_verlaengert_den_takt_nicht(ablage, tmp_path, monkeypatch):
    uhr, zaehler = _Uhr(), tmp_path / "durchgaenge"
    monkeypatch.setattr(start, "time", uhr, raising=False)
    monkeypatch.setattr(start, "BLICK_S", 0.2, raising=False)
    zaehler.touch()
    schleife = _schleife(ablage, 1.5, {}, zaehler)
    schleife.starte()
    try:
        _warte(lambda: zaehler.read_text() == "x", "der erste Durchgang")
        uhr.schlaf = -86400.0
        _warte(lambda: len(zaehler.read_text()) >= 2, "der zweite Durchgang trotz zurückgestellter Uhr", 15)
    finally:
        schleife.beende()


def test_wartend_gibt_visbox_lebenszeichen(ablage, tmp_path, monkeypatch):
    monkeypatch.setattr(start, "BLICK_S", 0.2)
    _lauf(ablage, monkeypatch, time.time() - 80, takt=1800, wer="a")
    vorher = _eintraege(ablage)["a"]["lebt_epoch_s"]
    schleife = _schleife(ablage, 1800.0, {KENNUNG: "a"}, tmp_path / "durchgaenge")
    schleife.starte()
    try:
        _warte(lambda: _eintraege(ablage)["a"]["lebt_epoch_s"] > vorher + 60, "ein Lebenszeichen")
    finally:
        schleife.beende()
    assert _puls(ablage)["zuletzt_epoch_s"] < time.time() - 60


@pytest.mark.parametrize("inhalt", [None, b"", b"kaputt", b"[1]", b"{}", b"\xff\xfe"])
def test_ein_lebenszeichen_wirft_nie_und_legt_nichts_an(ablage, inhalt):
    if inhalt is not None:
        (ablage / abholer.DATEI_PULS).write_bytes(inhalt)
    abholer.lebenszeichen(ablage, "a", 1800.0, time.time())
    abholer.lebenszeichen(ablage / "gibt-es-nicht", "a", 1800.0, time.time())
    assert sorted(p.name for p in ablage.iterdir()) == ([abholer.DATEI_PULS] if inhalt is not None else [])
    assert inhalt is None or (ablage / abholer.DATEI_PULS).read_bytes() == inhalt


# --- Satz 3 (H3): Ende genau während eines Starts von Hand ------------------------------

@nur_posix
@pytest.mark.parametrize("stelle", ["schlag", "ende"])
def test_endet_visbox_waehrend_ein_handstart_schreibt_bleibt_kein_alter_takt(ablage, monkeypatch, stelle):
    """Zwischen Lesen und Schreiben des Handstarts nimmt ``visbox`` seinen Takt zurück."""
    _lauf(ablage, monkeypatch, time.time() - 10, takt=1800, wer="a")
    hand = abholer._Herzschlag(ablage)
    echt, nimmt = abholer._schreibe_pulsdatei, []

    def dazwischen(store, inhalt, **kw):
        if not nimmt:
            extra = ("a",) if hasattr(abholer, "UMGEBUNG_KENNUNG") else ()
            nimmt.append(threading.Thread(target=abholer.nimm_takt_zurueck, args=(store, 1800.0, *extra)))
            nimmt[0].start()
            nimmt[0].join(0.5)          # ohne Sperre ist es hier schon fertig
        return echt(store, inhalt, **kw)

    monkeypatch.setattr(abholer, "_schreibe_pulsdatei", dazwischen)
    if stelle == "schlag":
        hand._schlage()
    else:
        with monkeypatch.context() as m:
            m.setattr(abholer._Herzschlag, "_schlage", lambda self: None)
            abholer.durchgang(ablage, verarbeite=_nie_aufgerufen)
    nimmt[0].join(10)
    assert not [f for f in _puls(ablage) if "eingestellt" in f or f == "visbox"], _puls(ablage)


def test_endet_visbox_kurz_vor_dem_letzten_schlag_eines_handstarts(ablage, monkeypatch):
    _lauf(ablage, monkeypatch, time.time() - 10, takt=1800, wer="a")
    echt = abholer.schreibe_puls

    def erst_endet_visbox(store, bericht, **kw):
        abholer.nimm_takt_zurueck(store, 1800.0, *(("a",) if hasattr(abholer, "UMGEBUNG_KENNUNG") else ()))
        return echt(store, bericht, **kw)

    monkeypatch.setattr(abholer, "schreibe_puls", erst_endet_visbox)
    abholer.durchgang(ablage, verarbeite=_nie_aufgerufen)
    assert not [f for f in _puls(ablage) if "eingestellt" in f or f == "visbox"], _puls(ablage)


@nur_posix
def test_ein_angehaltener_prozess_haelt_den_abholer_nicht_auf(ablage, monkeypatch):
    halter = subprocess.Popen([sys.executable, "-c", "import fcntl, os, sys, time\n"
                               "fcntl.flock(os.open(sys.argv[1], os.O_RDONLY), fcntl.LOCK_EX)\n"
                               "print('da', flush=True)\ntime.sleep(60)", str(ablage)], stdout=subprocess.PIPE)
    try:
        assert halter.stdout.readline().strip() == b"da"
        monkeypatch.setattr(abholer, "SPERRFRIST_S", 0.2)
        beginn = time.monotonic()
        _lauf(ablage, monkeypatch, time.time(), takt=1800, wer="a")
        assert time.monotonic() - beginn < 10
        assert _puls(ablage)["laeuft"] is False and list(_eintraege(ablage)) == ["a"]
    finally:
        halter.kill()
        halter.wait()
        halter.stdout.close()


# --- Satz 4: ein Puls ohne Kennung und der echte Ausfall --------------------------------

def test_ohne_kennung_steht_im_puls_nichts_neues(ablage, monkeypatch):
    _lauf(ablage, monkeypatch, time.time(), takt=1800)
    puls = _puls(ablage)
    assert puls["takt_eingestellt_s"] == 1800.0 and not {"visbox", "takt_eingestellt_von"} & set(puls)


@pytest.mark.parametrize("laeuft", [False, True])
def test_ein_puls_ohne_kennung_gilt_neben_einem_neuen_visbox_weiter(ablage, monkeypatch, laeuft):
    jetzt = time.time()
    (ablage / abholer.DATEI_PULS).write_text(json.dumps({
        "schema": abholer.SCHEMA_PULS, "zuletzt": "x", "zuletzt_epoch_s": jetzt - 30, "laeuft": laeuft,
        "takt_s": None, "abstand_s": None, "takt_eingestellt_s": 1800.0, "takt_eingestellt_epoch_s": jetzt - 30}),
        encoding="utf-8")
    _lauf(ablage, monkeypatch, jetzt, takt=60, wer="neu")
    assert _um(ablage, jetzt + 1000)["zustand"] == "laeuft_leer"
    abholer.nimm_takt_zurueck(ablage, 60.0, "neu")
    assert _um(ablage, jetzt + 1000)["zustand"] == "laeuft_leer" and not {"", "neu"} & set(_eintraege(ablage))


def test_nach_dem_ordentlichen_ende_heisst_es_nach_120_sekunden_steht(ablage, monkeypatch):
    jetzt = time.time()
    _lauf(ablage, monkeypatch, jetzt, takt=1800, wer="a")
    abholer.nimm_takt_zurueck(ablage, 1800.0, "a")
    assert _um(ablage, jetzt + FRIST - 1)["zustand"] == "laeuft_leer"
    assert _um(ablage, jetzt + FRIST + 1)["zustand"] == "steht"


def test_ein_handstart_nach_dem_ausfall_uebernimmt_das_tote_visbox_nicht(ablage, monkeypatch):
    jetzt = time.time()
    _lauf(ablage, monkeypatch, jetzt, takt=1800, wer="a")
    spaeter = jetzt + 2 * 1800 + FRIST + 1
    _lauf(ablage, monkeypatch, spaeter)
    assert not [f for f in _puls(ablage) if "eingestellt" in f or f == "visbox"], _puls(ablage)
    assert _um(ablage, spaeter + FRIST + 1)["zustand"] == "steht"


def test_mitten_im_durchgang_verstummt_heisst_nach_120_sekunden_steht(ablage, monkeypatch):
    jetzt = time.time()
    with monkeypatch.context() as m:
        m.setenv(TAKT, "1800")
        m.setenv(KENNUNG, "a")
        abholer._Herzschlag(ablage, _uhr=lambda: jetzt)._schlage()
    assert _um(ablage, jetzt + FRIST + 1)["zustand"] == "steht"


@pytest.mark.parametrize("wert", [None, 1, "x", [1], {"b": 1}, {"b": {}}, {"b": {"takt_s": "1", "epoch_s": True}},
                                  {"": {"takt_s": -1, "epoch_s": 1e30, "lebt_epoch_s": []}}], ids=repr)
def test_unsinn_im_puls_stoert_niemanden(ablage, monkeypatch, wert):
    jetzt = time.time()
    _lauf(ablage, monkeypatch, jetzt, takt=1800, wer="a")
    for von in (wert, "a", "b", None):
        puls = {**_puls(ablage), "visbox": wert, "takt_eingestellt_von": von}
        for tat in (lambda: abholer.lebenszeichen(ablage, "a", 1800.0, jetzt),
                    lambda: abholer.nimm_takt_zurueck(ablage, 1800.0, "a"),
                    lambda: _lauf(ablage, monkeypatch, jetzt),
                    lambda: _lauf(ablage, monkeypatch, jetzt, takt=1800, wer="a")):
            (ablage / abholer.DATEI_PULS).write_text(json.dumps(puls), encoding="utf-8")
            tat()
            assert _um(ablage, jetzt)["zustand"] == "laeuft_leer"
    assert "a" in _eintraege(ablage), "der letzte Durchgang hat sich eingetragen"


def test_die_kennung_verraet_nichts_und_ist_je_start_neu(tmp_path, monkeypatch):
    """Im Puls steht kein Rechnername, kein Benutzer und keine Prozessnummer."""
    gesehen = []

    def starte(befehl, env):
        gesehen.append(env[KENNUNG])
        raise OSError(1, "Schluss")

    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    monkeypatch.setattr(start, "_starte_flaeche", starte)
    monkeypatch.setattr(start, "_gewichte_zuerst", lambda: True)
    for _ in range(2):
        assert start.main(["--anschluss", str(_anschluss())]) == 2
    assert len(set(gesehen)) == 2 and all(len(k) == 16 and int(k, 16) >= 0 for k in gesehen)


def test_visbox_sagt_seiner_schleife_wohin_das_lebenszeichen_gehoert(tmp_path, monkeypatch):
    gesehen = []

    class Flaeche:
        def wait(self, timeout=None):
            raise KeyboardInterrupt

        def poll(self):
            return 0

    class Schleife(start._Abholschleife):
        def __init__(self, *a):
            super().__init__(*a)
            gesehen.append(self)

        def starte(self):
            pass

        def beende(self):
            pass

    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    monkeypatch.setattr(start, "_starte_flaeche", lambda befehl, env: Flaeche())
    monkeypatch.setattr(start, "_gewichte_zuerst", lambda: True)
    monkeypatch.setattr(start, "_Abholschleife", Schleife)
    assert start.main(["--anschluss", str(_anschluss()), "--takt", "1800"]) == 0
    [schleife] = gesehen
    assert schleife.ablage.is_dir() and str(schleife.ablage) in schleife.befehl and schleife.env[KENNUNG]
