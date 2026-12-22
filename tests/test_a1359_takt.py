"""A1359 «Abholer kennt seinen Takt»: ``visbox --takt`` sagt dem Abholer seinen Takt, niemand errät ihn mehr.

Vorher galt als Takt die kürzere der letzten zwei Pausen. Bei 1800 s genügte darum ein Start von Hand kurz nach einem
Durchgang, und der Abholer hiess fälschlich «steht». Gefahren werden der echte Befehl, der echte Abholer
(``tools/abholen.py``) und der echte Server; nur die Zeit vergeht, indem der Puls älter gemacht wird.
"""
from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

from aiimaging import abholer, knotenweg

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_a1303_puls import _Server, _angehaltener_abholer, _auftrag, _nie_aufgerufen, _puls, _warte  # noqa: E402
from test_a1386_frueh_beenden import _Start  # noqa: E402

WURZEL = Path(__file__).resolve().parents[1]
UHR = 1_790_000_000.0
FRIST = knotenweg.PULS_FRIST_S
VARIABLE = "AIIMAGING_ABHOLER_TAKT_S"

nur_posix = pytest.mark.skipif(os.name != "posix", reason="Signale und Prozessgruppen sind POSIX")


@pytest.fixture(autouse=True)
def kein_takt_geerbt(monkeypatch):
    monkeypatch.delenv(VARIABLE, raising=False)


@pytest.fixture
def ablage(tmp_path):
    ordner = tmp_path / "ablage"
    ordner.mkdir()
    return ordner


def _lauf(ablage, monkeypatch, t: float, takt=None) -> None:
    """Ein Durchgang zur Zeit ``t``; mit ``takt`` von ``visbox`` gestartet, ohne von Hand."""
    with monkeypatch.context() as m:
        if takt is not None:
            m.setenv(VARIABLE, str(takt))
        abholer.durchgang(ablage, verarbeite=_nie_aufgerufen, _uhr=lambda: t)


def _um(ablage, t: float) -> dict:
    return knotenweg.abholer_zustand(ablage, _uhr=lambda: t)


def _altere(ablage: Path, sekunden: float) -> None:
    puls = _puls(ablage)
    for feld in [f for f in puls if f.endswith("epoch_s")]:
        puls[feld] -= sekunden
    (ablage / abholer.DATEI_PULS).write_text(json.dumps(puls), encoding="utf-8")


def _von_hand(ablage: Path, tmp_path: Path) -> None:
    env = {k: v for k, v in os.environ.items() if k != VARIABLE}
    subprocess.run([sys.executable, str(WURZEL / "tools" / "abholen.py"), "--store", str(ablage), "--out-wurzel",
                    str(tmp_path / "bilder")], env={**env, "PYTHONPATH": str(WURZEL / "src")}, check=True,
                   capture_output=True, timeout=120)


# --- Der ganze Weg: visbox --takt, Handstart, Server ------------------------------------

@nur_posix
def test_visbox_mit_takt_1800_und_ein_handstart_dazwischen(tmp_path):
    lauf = _Start(tmp_path / "visbox", befehl=["-m", "aiimaging", "--anschluss", "0", "--takt", "1800"])
    try:
        def durch():
            assert lauf.p.poll() is None, lauf.ausgabe()
            gefunden = list((tmp_path / "visbox").rglob(abholer.DATEI_PULS))
            return gefunden[0].parent if gefunden and not _puls(gefunden[0].parent)["laeuft"] else None
        ablage = _warte(durch, "der erste Durchgang von visbox")
    finally:
        lauf.signal(signal.SIGINT)
        lauf.p.wait(30)
    with _Server(ablage, tmp_path / "heim") as server:
        assert server.abholer()["takt_s"] == 1800.0
        _altere(ablage, 300)
        _von_hand(ablage, tmp_path)             # fünf Minuten später sieht jemand von Hand nach
        _altere(ablage, 1500)
        assert server.abholer()["zustand"] == "laeuft_leer", "der nächste Durchgang ist erst jetzt fällig"
        _altere(ablage, 2 * 1800 + FRIST - 1500 + 1)
        assert server.abholer()["zustand"] == "steht"


# --- Satz 1: ein Handstart ändert den eingestellten Takt nicht --------------------------

@pytest.mark.parametrize("hand", [[5], [60], [300, 310], [1795], [10, 20, 30, 40]], ids=str)
def test_ein_handstart_macht_aus_einem_puenktlichen_abholer_keinen_stehenden(ablage, monkeypatch, hand):
    for runde in range(3):
        beginn = UHR + 1800 * runde
        _lauf(ablage, monkeypatch, beginn, takt=1800)
        for h in hand:
            _lauf(ablage, monkeypatch, beginn + h)
        for t in range(int(hand[-1]), 1801, 5):
            zustand = _um(ablage, beginn + t)
            assert zustand["zustand"] == "laeuft_leer" and zustand["takt_s"] == 1800.0, (runde, t, zustand)


@nur_posix
@pytest.mark.parametrize("nr", [signal.SIGINT, signal.SIGKILL], ids=["Strg+C", "KILL"])
def test_ein_abgebrochener_handstart_heisst_nicht_steht(ablage, tmp_path, monkeypatch, nr):
    """Der Puls bleibt mitten im Durchgang stehen; ``visbox`` sieht trotzdem zur rechten Zeit wieder nach."""
    _lauf(ablage, monkeypatch, time.time() - 60, takt=1800)
    _auftrag(ablage)
    with _angehaltener_abholer(ablage, tmp_path) as prozess:
        assert knotenweg.abholer_zustand(ablage)["zustand"] == "arbeitet"
        os.killpg(prozess.pid, nr)
        prozess.wait(20)
        _warte(lambda: _puls(ablage), "ein ganzer Puls")
    _altere(ablage, 600)
    zustand = knotenweg.abholer_zustand(ablage)
    assert zustand["zustand"] not in ("steht", "arbeitet"), zustand
    _altere(ablage, 2 * 1800 + FRIST)
    assert knotenweg.abholer_zustand(ablage)["zustand"] == "steht"


def test_ein_langer_handstart_verdeckt_die_durchgaenge_von_visbox_nicht(ablage, monkeypatch):
    """Von Hand gestartet rechnet er über eine Stunde; ``visbox`` sieht inzwischen zweimal pünktlich nach."""
    _lauf(ablage, monkeypatch, UHR, takt=1800)
    uhr = [UHR + 10]
    hand = abholer._Herzschlag(ablage, _uhr=lambda: uhr[0])
    hand._schlage()
    for t in (1800, 3600):
        _lauf(ablage, monkeypatch, UHR + t, takt=1800)
        uhr[0] = UHR + t + 15
        hand._schlage()
    uhr[0] = UHR + 4000
    hand._schlage()                                     # und hier bricht ihn jemand ab
    for t in range(4000, 5401, 100):
        assert _um(ablage, UHR + t)["zustand"] != "steht", t
    abholer.schreibe_puls(ablage, {k: 0 for k in abholer.PULS_ZAHLEN if k != "waisen"} | {"waisen": []},
                          takt=hand.takt(), _uhr=lambda: UHR + 4000)
    _lauf(ablage, monkeypatch, UHR + 4010)              # oder er endet, und gleich noch ein Start von Hand
    for t in range(4010, 5401, 100):
        assert _um(ablage, UHR + t)["zustand"] != "steht", t


# --- Satz 2: der Ausfall ----------------------------------------------------------------

@pytest.mark.parametrize("takt", [1, 30, 60, 1800, 86400])
def test_ein_ausfall_heisst_spaetestens_nach_zwei_takten_plus_frist_steht(ablage, monkeypatch, takt):
    _lauf(ablage, monkeypatch, UHR, takt=takt)
    assert _um(ablage, UHR + takt + FRIST / 2)["zustand"] == "laeuft_leer"
    zustand = _um(ablage, UHR + 2 * takt + FRIST + 1)
    assert zustand["zustand"] == "steht" and zustand["frist_s"] == 2 * takt + FRIST


@pytest.mark.parametrize("hand", [100, 1900, 3700])
@pytest.mark.parametrize("abgebrochen", [False, True])
def test_ein_handstart_nach_dem_ausfall_schiebt_steht_nicht_hinaus(ablage, monkeypatch, hand, abgebrochen):
    _lauf(ablage, monkeypatch, UHR, takt=1800)
    if abgebrochen:
        abholer._Herzschlag(ablage, _uhr=lambda: UHR + hand)._schlage()
    else:
        _lauf(ablage, monkeypatch, UHR + hand)
    faellig = max(2 * 1800 + FRIST, hand + FRIST)       # ein eben gelaufener Durchgang ist nie «steht»
    assert _um(ablage, UHR + faellig - 1)["zustand"] == "laeuft_leer"
    assert _um(ablage, UHR + faellig + 1)["zustand"] == "steht"


def test_drei_tage_lang_einmal_am_tag_verlaengert_die_frist_nicht(ablage, monkeypatch):
    """G-A1303, H2: Aus drei Tagen mit je einem Start wurde ein Takt von einem Tag, «steht» kam erst nach vier Tagen."""
    for tag in range(4):
        _lauf(ablage, monkeypatch, UHR + 86400 * tag, takt=60)
    zustand = _um(ablage, UHR + 3 * 86400 + 2 * 60 + FRIST + 1)
    assert zustand["zustand"] == "steht" and zustand["takt_s"] == 60.0


def test_mitten_im_eigenen_durchgang_gilt_die_kurze_frist(ablage, monkeypatch):
    _auftrag(ablage)
    monkeypatch.setenv(VARIABLE, "1800")

    def bricht_ab(*_a, **_k):
        raise KeyboardInterrupt
    with pytest.raises(KeyboardInterrupt):
        abholer.durchgang(ablage, verarbeite=bricht_ab, fremde_freigabe_gilt=True, _uhr=lambda: UHR)
    zustand = _um(ablage, UHR + FRIST + 1)
    assert zustand["zustand"] == "steht" and zustand["frist_s"] == FRIST


# --- Der eingestellte Takt gilt nicht ewig ----------------------------------------------

def test_nach_dem_ende_von_visbox_verfaellt_der_eingestellte_takt(ablage, monkeypatch):
    """Danach sieht ein anderer nach, etwa ein Zeitgeber alle 30 s: Es zählt wieder die gemessene Pause."""
    _lauf(ablage, monkeypatch, UHR, takt=1800)
    ende = UHR + 2 * 1800 + FRIST
    for t in (ende - 60, ende - 30):
        _lauf(ablage, monkeypatch, t)
        assert _um(ablage, t)["takt_s"] == 1800.0
    for t in (ende + 1, ende + 31, ende + 61):
        _lauf(ablage, monkeypatch, t)
    zustand = _um(ablage, ende + 61)
    assert zustand["takt_s"] == 30.0 and zustand["frist_s"] == FRIST


def test_eine_weit_zurueckgestellte_uhr_haelt_den_takt_nicht_fest(ablage, monkeypatch):
    _lauf(ablage, monkeypatch, UHR, takt=1800)
    _lauf(ablage, monkeypatch, UHR - 30 * 86400)
    assert "takt_eingestellt_s" not in _puls(ablage)


@pytest.mark.parametrize("takt", ["691200", "1e30"])
def test_ein_takt_ueber_einer_woche_erbt_nicht_den_vorigen(ablage, monkeypatch, takt):
    _lauf(ablage, monkeypatch, UHR, takt=1800)
    _lauf(ablage, monkeypatch, UHR + 60, takt=takt)
    zustand = _um(ablage, UHR + 60 + 691200)
    assert zustand["takt_s"] == knotenweg.PULS_TAKT_MAX_S and zustand["zustand"] == "laeuft_leer"


def test_ein_neuer_takt_ersetzt_den_alten_sofort(ablage, monkeypatch):
    _lauf(ablage, monkeypatch, UHR, takt=1800)
    _lauf(ablage, monkeypatch, UHR + 10, takt=60)
    assert _um(ablage, UHR + 10)["takt_s"] == 60.0


# --- Satz 3: ohne Taktangabe wie bisher -------------------------------------------------

@pytest.mark.parametrize("takt, frist", [(None, FRIST), (10.0, FRIST), (60.0, 240.0), (1800.0, 7200.0)])
@pytest.mark.parametrize("laeuft", [False, True])
def test_ein_puls_der_aelteren_fassung_wird_gelesen_wie_bisher(ablage, takt, frist, laeuft):
    (ablage / abholer.DATEI_PULS).write_text(json.dumps({
        "schema": abholer.SCHEMA_PULS, "zuletzt": "2026-12-22T09:00:00Z", "zuletzt_epoch_s": UHR, "laeuft": laeuft,
        "gesehen": 0, "verarbeitet": 0, "liegengelassen": 0, "fehler": 0, "waisen": 0, "rechnend": 0,
        "takt_s": takt, "abstand_s": takt}), encoding="utf-8")
    frist = FRIST if laeuft else frist
    zustand = _um(ablage, UHR + frist)
    assert zustand["zustand"] == "laeuft_leer" and zustand["takt_s"] == takt and zustand["frist_s"] == frist
    assert _um(ablage, UHR + frist + 1)["zustand"] == "steht"


def test_ohne_angabe_steht_kein_eingestellter_takt_im_puls(ablage, monkeypatch):
    for t in (UHR, UHR + 60, UHR + 120):
        _lauf(ablage, monkeypatch, t)
    assert not [f for f in _puls(ablage) if "eingestellt" in f] and _puls(ablage)["takt_s"] == 60.0


@pytest.mark.parametrize("wert", ["", "0", "-5", "nan", "inf", "bald", "True"])
def test_eine_unbrauchbare_angabe_zaehlt_nicht(ablage, monkeypatch, wert):
    for t in (UHR, UHR + 60, UHR + 120):
        _lauf(ablage, monkeypatch, t, takt=wert)
    assert _um(ablage, UHR + 120)["takt_s"] == 60.0 and _um(ablage, UHR + 120)["frist_s"] == 240.0
    assert not [f for f in _puls(ablage) if "eingestellt" in f]


@pytest.mark.parametrize("wert", [0, -1, True, "1800", [1800], 1e30, float("nan"), None])
@pytest.mark.parametrize("feld", ["takt_eingestellt_s", "takt_eingestellt_epoch_s"])
def test_ein_unsinniges_feld_im_puls_stoert_weder_leser_noch_schreiber(ablage, monkeypatch, feld, wert):
    _lauf(ablage, monkeypatch, UHR, takt=1800)
    puls = _puls(ablage)
    puls[feld] = wert
    (ablage / abholer.DATEI_PULS).write_text(json.dumps(puls), encoding="utf-8")
    assert _um(ablage, UHR + 10 * 86400)["zustand"] == "steht"
    _lauf(ablage, monkeypatch, UHR + 60)
    assert _um(ablage, UHR + 60)["zustand"] == "laeuft_leer"
