"""A1596 «Augenhöhe über dem Boden»: Die Kamera steht nie unter dem Gelände.

Zwei Schichten. Die Rechnung (``kameras``) und das Stellen im Runner laufen überall, der Runner mit
einem nachgebauten ``bpy``. Dieselben Szenen gehen am Ende durch das echte Blender, wo es eines gibt.
Alle Szenen sind erfunden und entstehen hier.
"""
from __future__ import annotations

import importlib.util
import re
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import pytest

from aiimaging import glbbox, kameras, komposition, seams

WURZEL = Path(__file__).resolve().parents[1]
RUNNER = WURZEL / "src" / "aiimaging" / "runners" / "blender_depth_stage.py"
HAUS = ((-6.0, -5.0, 0.0), (6.0, 5.0, 8.0))
AUGE = kameras.AUGENHOEHE_M


# ───────────────────────────────────────────────────────────── erfundene Szenen, Welt mit Z oben

def _quader(lo, hi) -> list:
    (x, y, z), (a, b, c) = lo, hi
    e = [(x, y, z), (a, y, z), (a, b, z), (x, b, z), (x, y, c), (a, y, c), (a, b, c), (x, b, c)]
    return [[e[i] for i in f] for f in
            ((3, 2, 1, 0), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7))]


def _platte(x0, y0, x1, y1, z) -> list:
    return [[(x0, y0, z), (x1, y0, z), (x1, y1, z), (x0, y1, z)]]


def _ring(innen, aussen, z) -> list:
    """Gelände auf ``z`` mit einem Loch ums Haus."""
    i, a = innen, aussen
    return (_platte(-a, -a, a, -i, z) + _platte(-a, i, a, a, z)
            + _platte(-a, -i, -i, i, z) + _platte(i, -i, a, i, z))


def _ringkoerper(innen, aussen, unten, oben) -> list:
    i, a = innen, aussen
    return (_quader((-a, -a, unten), (a, -i, oben)) + _quader((-a, i, unten), (a, a, oben))
            + _quader((-a, -i, unten), (-i, i, oben)) + _quader((i, -i, unten), (a, i, oben)))


def _breiter_fuss() -> list:
    """Ein Geländekörper, dessen Unterseite auf -10 weiter hinausreicht als die Oberseite."""
    o, u = 12, 16
    e = [(-u, -u, -10), (u, -u, -10), (u, u, -10), (-u, u, -10),
         (-o, -o, 0), (o, -o, 0), (o, o, 0), (-o, o, 0)]
    return [[e[i] for i in f] for f in
            ((3, 2, 1, 0), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7))]


def _hang(y0, z0, y1, z1) -> list:
    return [[(-60, y0, z0), (60, y0, z0), (60, y1, z1), (-60, y1, z1)]]


def _boden(flaechen, x, y, haus=HAUS):
    return kameras.boden_fuer_standpunkt(kameras.gelaende_dreiecke(flaechen), x, y, haus)


# ───────────────────────────────────────────────────────────── welcher Boden zählt

@pytest.mark.parametrize("name, flaechen, ort, z, hier", [
    ("eben", _platte(-60, -60, 60, 60, 0), (0, -30), 0.0, True),
    ("Körper bis -10 unter dem Standpunkt", _ringkoerper(7, 60, -10, 0), (0, -30), 0.0, True),
    ("Loch am Standpunkt, Gelände beim Haus", _ring(7, 15, 0), (0, -30), 0.0, False),
    ("Körper bis -10 beim Haus", _ringkoerper(7, 15, -10, 0), (0, -30), 0.0, False),
    ("Unterseite breiter als die Oberseite", _breiter_fuss(), (0, -60), 0.0, False),
    ("tiefer Rest auf der Sichtlinie", _ring(7, 12, 0) + _platte(-1, -34, 1, -32, -9), (0, -60), 0.0, False),
    ("tiefer Rest neben der Sichtlinie", _ring(7, 12, 0) + _platte(8, -34, 10, -32, -9), (0, -60), 0.0, False),
    ("Hang fällt zur Kamera", _hang(-20, -5, 20, 5), (0, -25), -5.0, False),
    ("Hang steigt zur Kamera", _hang(-20, 5, 20, -5), (0, -25), 5.0, False),
    ("tiefer liegendes flaches Gelände vor einem Sockel",
     _platte(-90, -90, 90, 90, -4) + _quader((-15, -12, -4), (15, 14, 0)), (0, -200), -4.0, False),
    ("Platte über dem Kopf", _platte(-60, -60, 60, 60, 0) + _quader((-20, -60, 3), (20, -10, 3.3)),
     (0, -20), 0.0, True),
    ("nur neben der Sichtlinie", _platte(20, -20, 40, 20, 1.5), (0, -30), 1.5, False),
])
def test_welcher_boden_zaehlt(name, flaechen, ort, z, hier):
    b = _boden(flaechen, *ort)
    assert b["z"] == pytest.approx(z, abs=0.02), name
    assert (b["bezug"] == "terrain_an_kamera") is hier
    assert (b["abstand_m"] == 0) is hier


TIEF = ((-6.0, -5.0, -7.0), (6.0, 5.0, 4.0))     # Pavillon mit Tiefgarage: mehr unter als über dem Boden
ZWEI_LAGEN = _ring(7, 60, 0) + _platte(-60, -60, 60, 60, -5)


@pytest.mark.parametrize("name, flaechen", [
    ("Körper bis -10", _ringkoerper(7, 60, -10, 0)),
    ("Körper ohne Aussparung", _quader((-60, -60, -10), (60, 60, 0))),
    ("zwei Flächen", ZWEI_LAGEN),
    ("zwei Flächen, oben ein grosses Loch", _ring(8, 60, 0) + _platte(-60, -60, 60, 60, -5)),
    ("dazu eine Platte an einer Seite", ZWEI_LAGEN + _quader((-20, 6, 3), (20, 30, 3.3))),
    ("Geländerand beim Haus", _ringkoerper(7, 15, -10, 0)),
    ("zwei Flächen, die obere fehlt im Norden", _platte(-60, -60, 60, -7, 0) + _platte(-60, -7, -7, 60, 0)
     + _platte(7, -7, 60, 60, 0) + _platte(-60, -60, 60, 60, -5)),
])
@pytest.mark.parametrize("ort", [(0, -30), (25, -25), (-35, 10)])
def test_tiefe_untergeschosse_ziehen_den_boden_nicht_hinab(name, flaechen, ort):
    """Fund der Leserin: Die Mitte der ganzen Box läge hier selbst unter dem Boden."""
    dreiecke = kameras.gelaende_dreiecke(flaechen)
    boden = kameras.boden_fuer_standpunkt(dreiecke, *ort, TIEF)
    assert boden["z"] == pytest.approx(0.0, abs=0.02), name
    for z in (-1.0, -5.4, -8.3):
        assert kameras.steht_unter_gelaende(dreiecke, (*ort, z), boden) == pytest.approx(0.0, abs=0.02), z
    assert kameras.steht_unter_gelaende(dreiecke, (*ort, 1.7), boden) is None


DACHGARTEN = _quader((-5, -4, 7.5), (5, 4, 7.8))


@pytest.mark.parametrize("name, flaechen, haus, ort", [
    ("Dachgarten, Gelände am Standpunkt", _platte(-60, -60, 60, 60, 0) + DACHGARTEN, HAUS, (0, -30)),
    ("Dachgarten, Loch am Standpunkt", _ring(7, 15, 0) + DACHGARTEN, HAUS, (0, -30)),
    ("Dachgarten, Gelände nur daneben", _platte(8, -20, 40, 20, 0) + DACHGARTEN, HAUS, (0, -30)),
    ("Dachgarten und tiefer Rest", _ring(7, 12, 0) + _platte(-1, -34, 1, -32, -9) + DACHGARTEN, HAUS, (0, -60)),
    ("Haus auf Stützen", _platte(-60, -60, 60, 60, 0), ((-6, -5, 3), (6, 5, 10)), (0, -30)),
    ("Haus auf Stützen, Gelände nur beim Haus", _platte(-15, -15, 15, 15, 0), ((-6, -5, 3), (6, 5, 10)), (0, -30)),
    ("Terrasse vor dem Haus", _platte(-60, -60, 60, 60, 0) + _quader((-6, -9, 3), (6, -5, 3.3)), HAUS, (0, -30)),
    ("Terrasse vor dem Haus mit Tiefgarage", _platte(-60, -60, 60, 60, 0) + _quader((-6, -9, 2), (6, -5, 2.3)),
     TIEF, (0, -30)),
])
def test_dachgarten_stuetzen_und_terrasse_sind_nicht_der_boden(name, flaechen, haus, ort):
    dreiecke = kameras.gelaende_dreiecke(flaechen)
    boden = kameras.boden_fuer_standpunkt(dreiecke, *ort, haus)
    assert boden["z"] == pytest.approx(0.0, abs=0.02), name
    assert kameras.steht_unter_gelaende(dreiecke, (*ort, 1.7), boden) is None


@pytest.mark.parametrize("dicke", [0.3, 1.0, 1.5, 1.7, 3.0])
def test_auf_einer_duennen_platte_zaehlt_die_oberseite(dicke):
    for ug in (0, 7):
        haus = ((-6, -5, -dicke - ug), (6, 5, 4))
        boden = _boden(_quader((-60, -60, -dicke), (60, 60, 0)), 0, -30, haus)
        assert boden["z"] == pytest.approx(0.0, abs=0.001), ug


def test_gelaende_nur_unter_dem_haus_bleibt_der_boden():
    assert _boden(_platte(-5, -4, 5, 4, 0) + DACHGARTEN, 0, -30)["z"] == 0


def test_im_verschuetteten_haus_bleibt_das_ziel_im_haus():
    dreiecke = kameras.gelaende_dreiecke(_platte(-60, -60, 60, 60, 12))
    assert HAUS[0][2] < kameras._hausmitte(dreiecke, HAUS)[2] < HAUS[1][2]


def test_nur_ein_dachgarten_ist_kein_gelaende():
    assert _boden(DACHGARTEN, 0, -30) is None


def test_der_abstand_ist_der_zum_rand_des_benutzten_gelaendes():
    assert _boden(_ring(7, 15, 0), 0, -30)["abstand_m"] == pytest.approx(15.0, abs=0.01)
    assert _boden(_platte(20, -20, 40, 20, 1), 0, 0)["abstand_m"] == pytest.approx(20.0)


def test_ohne_gelaende_oder_nur_mit_senkrechtem_gibt_es_keinen_boden():
    assert _boden([], 0, -30) is None
    assert _boden([[(-5, -10, 0), (5, -10, 0), (5, -10, 3), (-5, -10, 3)]], 0, -30) is None


@pytest.mark.parametrize("ueber, bleibt", [
    (1.7, True), (1.32, True), (1.97, True), (2.2, True), (1.2, True),
    (2.3, False), (1.1, False), (0.9, False), (0.0, False), (-8.3, False), (7.7, False)])
def test_ein_halber_meter_spiel_und_nie_unter_einem_meter(ueber, bleibt):
    assert kameras.augenhoehe_bleibt(5 + ueber, 5, AUGE) is bleibt


def test_auch_eine_bestellte_tiefe_augenhoehe_bleibt_nicht_unter_einem_meter_stehen():
    assert kameras.augenhoehe_bleibt(1.0, 0, 1.2) and not kameras.augenhoehe_bleibt(0.95, 0, 1.2)


# ───────────────────────────────────────────────────────────── unter dem Gelände

HANG = _hang(-60, 6, 60, -6)


@pytest.mark.parametrize("name, flaechen, auge, bauteil_z, soll", [
    ("im Geländekörper", _ringkoerper(7, 60, -10, 0), (0, -30, -5.6), None, 0),
    ("im Geländekörper, 1,7 m über seiner Unterseite", _ringkoerper(7, 60, -10, 0), (0, -30, -8.3), None, 0),
    ("unter der Haut", _platte(-60, -60, 60, 60, 0), (0, -30, -5), None, 0),
    ("knapp unter der Haut", _platte(-60, -60, 60, 60, 0), (0, -30, -0.2), None, 0),
    ("neben dem Gelände, tiefer", _ring(7, 15, 0), (0, -30, -5.6), None, 0),
    ("neben dem Gelände, 0,4 m tiefer", _ring(7, 15, 0), (0, -80, -0.4), None, None),
    ("neben dem Gelände, 1 m tiefer", _ring(7, 15, 0), (0, -80, -1.0), None, 0),
    ("auf dem Boden", _ringkoerper(7, 60, -10, 0), (0, -30, 1.7), None, None),
    ("hoch über dem Boden", _platte(-60, -60, 60, 60, 0), (0, -30, 9), None, None),
    ("unter einer Platte", _platte(-60, -60, 60, 60, 0) + _quader((-20, -60, 3), (20, -10, 3.3)),
     (0, -20, 1.7), None, None),
    ("3 m über dem Boden unter einer hohen Platte",
     _platte(-60, -60, 60, 60, 0) + _quader((-20, -60, 5), (20, -10, 5.3)), (0, -25, 3), None, None),
    ("3 m über dem Boden unter einem Vordach aus einer Fläche",
     _platte(-60, -60, 60, 60, 0) + _platte(-20, -60, 20, -10, 5), (0, -25, 3), None, None),
    ("im Geländekörper unter einer Rasenfläche",
     _quader((-60, -60, -10), (60, 60, 0)) + _quader((-60, -60, 0), (60, 60, 0.1)), (0, -30, -8.3), None, 0.1),
    ("im Zimmer unten, Gelände ausgeschnitten", _ringkoerper(7, 60, -10, 0), (-3, -3, -1.4), -0.3, None),
    ("im Zimmer unten, Gelände läuft durch", _platte(-60, -60, 60, 60, 0), (-3, -3, -1.4), -0.3, None),
    ("unter dem Gelände, darüber ein Dach", _platte(-60, -60, 60, 60, 0), (0, -30, -3), 8.0, 0),
    ("unter dem Hang", HANG, (0, -24, -0.6), None, 2.4),
    ("auf dem Hang", HANG, (0, -24, 4.1), None, None),
    ("ohne Boden", [], (0, -24, -9), None, None),
])
def test_wann_die_kamera_unter_dem_gelaende_steht(name, flaechen, auge, bauteil_z, soll):
    dreiecke = kameras.gelaende_dreiecke(flaechen)
    boden = kameras.boden_fuer_standpunkt(dreiecke, *auge[:2], HAUS)
    ist = kameras.steht_unter_gelaende(dreiecke, auge, boden, bauteil_z)
    assert ist is None if soll is None else ist == pytest.approx(soll, abs=0.02), name


def test_der_satz_nennt_die_zahl_fuer_das_feld_der_flaeche():
    """Das Beispiel des Entscheids: bisher 1,7 m eingetragen, 4,6 m unter dem Gelände."""
    satz = kameras.satz_unter_gelaende(auge_z=-4.3, boden_z=0.3, unterkante=-6.0)
    assert satz == ("Die Kamera stünde 4,6 m unter dem Gelände. Trage als Augenhöhe mindestens 8,0 m ein, "
                    "dann stehst du 1,7 m über dem Boden.")
    assert len(satz) <= 200, "Die Fläche zeigt 200 Zeichen"
    ohne = kameras.satz_unter_gelaende(-4.3, 0.3, None)
    assert "grössere Augenhöhe" in ohne and "mindestens" not in ohne


@pytest.mark.parametrize("boden, unterkante", [(0.3, -6.0), (4.658, 0.0), (-0.02, -0.4), (12.349, 3.111)])
def test_die_genannte_zahl_stellt_das_auge_auf_den_boden(boden, unterkante):
    satz = kameras.satz_unter_gelaende(-9, boden, unterkante)
    zahl = float(re.search(r"mindestens ([\d,]+) m", satz)[1].replace(",", "."))
    assert -0.002 <= unterkante + zahl - boden - AUGE < 0.1, "aufgerundet auf die Stelle, die da steht"


# ───────────────────────────────────────────────────────────── Bericht und Bezug

def test_der_bezug_steht_im_satz_und_die_kompositionspruefung_kennt_ihn():
    satz = kameras.kamerasatz(HAUS, kuerzel=["s"], gelaende_z=2.0, gelaende_bezug="gelaende_in_der_naehe")
    assert satz["gelaende_bezug"] == "gelaende_in_der_naehe" and satz["kameras"][0]["auge"][2] == 3.7
    assert kameras.kamerasatz(HAUS, kuerzel=["s"], gelaende_z=2.0)["gelaende_bezug"] == "gesetzt"
    assert kameras.kamerasatz(HAUS, kuerzel=["s"])["gelaende_bezug"] == "huellbox_unterkante"
    hoehe = komposition.kamerahoehe(1.7, bezugspunkt="gelaende_in_der_naehe")
    assert not any("von Hand" in w or "schiefgegangen" in w for w in hoehe["warnungen"])


@pytest.mark.parametrize("abstand", [15.0, 333.8])
def test_die_auskunft_nennt_hoehe_und_abstand_des_benutzten_gelaendes(abstand):
    befund = kameras.augenhoehe_befund({
        "auge": [0, -30, 2.2], "gelaende_z": 0.5, "gelaende_bezug": "gelaende_in_der_naehe",
        "gelaende_am_standpunkt_z": None, "gelaende_nahe_z": 0.5, "gelaende_nahe_abstand_m": abstand})
    assert befund["augenhoch"] and befund["bezug"] == "gelaende_in_der_naehe"
    assert f"{abstand:.1f} m vom Standpunkt" in befund["grund"] and "z = 0.50" in befund["grund"]


def test_der_satz_im_bericht():
    b = {"z": -0.02, "abstand_m": 41.7, "bezug": "gelaende_in_der_naehe"}
    assert kameras.satz_augenhoehe_ab(1.3, b) == (
        "Das Auge steht 1.32 m über dem Gelände bei z = -0.02 m, gemessen 41,7 m vom Standpunkt entfernt.")
    b = {"z": 0.0, "abstand_m": 0.0, "bezug": "terrain_an_kamera"}
    assert kameras.satz_augenhoehe_ab(-1.4, b).startswith("Das Auge steht 1.40 m unter dem Gelände")


# ───────────────────────────────────────────────────────────── der Runner, ohne Blender

class _Welt:
    def __matmul__(self, co):
        return co


def _mesh(name, flaechen, rolle=None):
    eigen = {"role": rolle} if rolle else {}
    ecken = [e for f in flaechen for e in f]
    n, polygone = 0, []
    for f in flaechen:
        polygone.append(SimpleNamespace(vertices=range(n, n + len(f))))
        n += len(f)
    return SimpleNamespace(name=name, type="MESH", matrix_world=_Welt(), get=eigen.get,
                           data=SimpleNamespace(vertices=[SimpleNamespace(co=e) for e in ecken],
                                                polygons=polygone))


@pytest.fixture
def runner(monkeypatch):
    bpy = mock.MagicMock()
    monkeypatch.setitem(sys.modules, "bpy", bpy)
    monkeypatch.setitem(sys.modules, "mathutils", mock.MagicMock())
    spez = importlib.util.spec_from_file_location("blender_pruefling_1596", RUNNER)
    modul = importlib.util.module_from_spec(spez)
    spez.loader.exec_module(modul)
    monkeypatch.setattr(modul, "_unterkante_der_flaeche", lambda a: 0.0)
    modul.bauteil_ueber_echt = modul._bauteil_ueber
    monkeypatch.setattr(modul, "_bauteil_ueber", lambda auge, gelaende: None)
    modul.bpy.data.objects = []
    return modul


def _stelle(runner, flaechen, huelle, *, richtung="s", augenhoehe=AUGE, **dazu):
    runner.bpy.data.objects = [_mesh("Wand", _quader(*HAUS)), _mesh("gelaende neu", flaechen)]
    boden = runner._boden_der_szene((), HAUS)
    fest = dict(kuerzel=[richtung], augenhoehe_m=augenhoehe, **dazu)
    alt = kameras.kamerasatz(huelle, **fest)
    neu = runner._satz_ueber_dem_boden(kameras, alt, huelle, boden, augenhoehe, fest)
    return alt, neu


@pytest.mark.parametrize("richtung", ["s", "sSE", "nNW", "e"])
def test_die_vorgabe_kamera_steht_ueber_dem_gelaende(runner, richtung):
    alt, neu = _stelle(runner, _ringkoerper(7, 15, -10, 0), [[-15, -15, -10], [15, 15, 8]],
                       richtung=richtung)
    assert alt["kameras"][0]["auge"][2] == pytest.approx(-8.3), "so stand sie bisher"
    assert neu["kameras"][0]["auge"][2] == pytest.approx(1.7)
    assert neu["gelaende_bezug"] == "gelaende_in_der_naehe"
    assert not any(w.startswith("GELAENDESTAND") for w in neu["warnungen"])


def test_wo_das_auge_schon_passt_bleibt_der_satz_derselbe(runner):
    """Das Demohaus: Gelände auf -0,02, Unterkante der Bodenplatte auf -0,40."""
    alt, neu = _stelle(runner, _ring(7, 15, -0.02), [[-15, -15, -0.4], [15, 15, 8]])
    assert neu is alt


def test_am_hang_wandert_der_standpunkt_mit_bis_die_hoehe_stimmt(runner):
    _alt, neu = _stelle(runner, _hang(-80, 20, 80, -20), [list(HAUS[0]), list(HAUS[1])])
    x, y, z = neu["kameras"][0]["auge"]
    assert z - (-y * 0.25) == pytest.approx(AUGE, abs=0.02)


@pytest.mark.parametrize("kante", [-26, -29, -32, -38])
def test_an_einer_stufe_gilt_die_hoehere(runner, kante):
    """Oben auf 0, unten beim Haus auf -2: Die Kamera endet nie unter der oberen Stufe."""
    stufe = _platte(-60, kante, 60, 60, -2) + _platte(-60, -120, 60, kante, 0)
    _alt, neu = _stelle(runner, stufe, [[-6, -5, 0], [6, 5, 8]])
    x, y, z = neu["kameras"][0]["auge"]
    assert z - (0 if y < kante else -2) >= 1.6
    dreiecke = kameras.gelaende_dreiecke(stufe)
    assert kameras.steht_unter_gelaende(dreiecke, (x, y, z), None) is None


# ───────────────────────────────────────────────────────────── A1609 «Augenhöhe am Hang»

#: Niedrig, wie im Beispiel der Leserin, eine lange Halle und ein Hochhaus.
HAEUSER = {"Haus": HAUS, "flach": ((-6, -5, 0), (6, 5, 4)), "Halle": ((-33, -6, 0), (33, 6, 3.5)),
           "Hochhaus": ((-6, -5, 0), (6, 5, 25))}


@pytest.mark.parametrize("prozent", [5, 8, 10, 15, 20, 40])
@pytest.mark.parametrize("richtung", ["s", "sSE", "n"])
@pytest.mark.parametrize("haus", list(HAEUSER))
@pytest.mark.parametrize("bild", [1.5, 1.0])
def test_am_hang_steht_die_kamera_auf_der_bestellten_hoehe(runner, haus, richtung, prozent, bild):
    """Talwärts (s) und bergwärts (n): 1,6 bis 1,8 m über dem Boden, das Haus bleibt ganz im Bild."""
    huelle, n = [list(p) for p in HAEUSER[haus]], prozent / 100
    runner.bpy.data.objects = [_mesh("Wand", _quader(*huelle)), _mesh("gelaende", [
        [(-300, -300, -300 * n), (300, -300, -300 * n), (300, 300, 300 * n), (-300, 300, 300 * n)]])]
    boden = runner._boden_der_szene((), huelle)
    fest = dict(kuerzel=[richtung], seitenverhaeltnis=bild, ausschnitt=True)
    alt = kameras.kamerasatz(huelle, **fest)
    neu = runner._satz_ueber_dem_boden(kameras, alt, huelle, boden, AUGE, fest)
    k = neu["kameras"][0]
    assert 1.6 <= k["auge"][2] - n * k["auge"][1] <= 1.8
    assert k["vollstaendig"] or k["ausschnitt"]
    assert richtung == "n" or abs(k["shift_mm"]) <= kameras.MAX_SHIFT_MM
    # Bei 40 % braucht es mehr Abstand, damit das ganze Haus im Bild bleibt.
    assert abs(k["auge"][1]) <= (2.0 if prozent == 40 else 1.5) * abs(alt["kameras"][0]["auge"][1])


@pytest.mark.parametrize("prozent", [5, 8, 10, 15])
def test_am_sanften_hang_rueckt_die_kamera_nicht_vom_haus_weg(runner, prozent):
    n = prozent / 100
    alt, neu = _stelle(runner, _hang(-150, -150 * n, 150, 150 * n), [list(HAUS[0]), list(HAUS[1])],
                       seitenverhaeltnis=1.5)
    assert abs(neu["kameras"][0]["auge"][1]) <= 1.1 * abs(alt["kameras"][0]["auge"][1])


def test_am_ende_eines_steilen_hangs_bleibt_das_haus_gross(runner):
    """Ohne Ziel am Haus kommt die Suche hier erst hinter dem Rand des Geländes an, auf über 80 m."""
    alt, neu = _stelle(runner, _hang(-60, -15, 60, 15), [list(HAUS[0]), list(HAUS[1])])
    assert abs(neu["kameras"][0]["auge"][1]) <= 1.5 * abs(alt["kameras"][0]["auge"][1])


@pytest.mark.parametrize("bild, auge", [(1.0, 1.7), (16 / 9, 4.7)])
def test_unter_einem_vordach_steht_die_vorgabe_kamera_ueber_dem_unteren_boden(runner, bild, auge):
    """Haus mit Untergeschoss: Die bisherige Kamera stünde 2,3 m unter dem Boden, das Bild wäre schwarz.
    Verdeckt das Vordach von weiter hinten das Haus, steht sie darauf."""
    alt, neu = _stelle(runner, _quader((-60, -60, -10), (60, 60, 0)) + _platte(-20, -60, 20, -10, 3),
                       [[-6, -5, -4], [6, 5, 8]], seitenverhaeltnis=bild)
    assert alt["kameras"][0]["auge"][2] == pytest.approx(-2.3)
    assert neu["kameras"][0]["auge"][2] == pytest.approx(auge)


@pytest.mark.parametrize("kante", [-26, -29, -32])
def test_an_einer_stufe_steht_die_kamera_auf_der_bestellten_hoehe(runner, kante):
    """Vor A1609 stand sie auf der Höhe der oberen Stufe über dem unteren Boden, 3,7 m hoch."""
    stufe = _platte(-60, kante, 60, 60, -2) + _platte(-60, -120, 60, kante, 0)
    _alt, neu = _stelle(runner, stufe, [[-6, -5, 0], [6, 5, 8]], seitenverhaeltnis=1.5)
    x, y, z = neu["kameras"][0]["auge"]
    assert 1.6 <= z - (0 if y < kante else -2) <= 1.8


def _boden_nacheinander(monkeypatch, hoehen):
    """Ein Boden, der bei jeder Frage woanders liegt: Die Suche kommt nie an."""
    lagen = iter(hoehen)
    monkeypatch.setattr(kameras, "boden_fuer_standpunkt", lambda *a, **k: {
        "z": next(lagen), "abstand_m": 0.0, "bezug": "terrain_an_kamera"})


def test_kommt_die_suche_am_haus_weniger_nah_heran_gilt_die_erste(runner, monkeypatch):
    # sechs Fragen der ersten Suche (am Ende 0,5 m daneben), 21 der zweiten (je 2 m), eine zum Anfang (3 m)
    _boden_nacheinander(monkeypatch, [-3, -5, -6, -7, -7.5, -8, *range(-10, -52, -2), -3])
    _alt, neu = _stelle(runner, _platte(-900, -900, 900, 900, -60), [list(HAUS[0]), list(HAUS[1])])
    assert neu["gelaende_z"] == -7.5


def test_liegt_die_gefundene_kamera_weiter_daneben_bleibt_die_bisherige(runner, monkeypatch):
    _boden_nacheinander(monkeypatch, [*range(-1, -136, -5), -1])
    alt, neu = _stelle(runner, _platte(-900, -900, 900, 900, -160), [list(HAUS[0]), list(HAUS[1])])
    assert neu is alt


def test_springt_der_boden_hin_und_her_bleibt_die_hoehere_kamera(runner, monkeypatch):
    lagen = iter([-2.0, 0.0] * 50)
    monkeypatch.setattr(kameras, "boden_fuer_standpunkt", lambda *a, **k: {
        "z": next(lagen), "abstand_m": 0.0, "bezug": "terrain_an_kamera"})
    _alt, neu = _stelle(runner, _platte(-60, -60, 60, 60, -2), [[-6, -5, 5], [6, 5, 8]])
    assert neu["gelaende_z"] == 0.0


def test_laege_die_neue_kamera_unter_gelaende_bleibt_die_bisherige(runner, monkeypatch):
    monkeypatch.setattr(kameras, "boden_fuer_standpunkt", lambda *a, **k: {
        "z": -9.0, "abstand_m": 0.0, "bezug": "terrain_an_kamera"})
    alt, neu = _stelle(runner, _platte(-90, -90, 90, 90, 0), [list(HAUS[0]), list(HAUS[1])])
    assert neu is alt


def test_der_strahl_nach_oben_ueberspringt_gelaende_und_kontext(runner):
    lagen = [(2.0, _mesh("Gelaende", [])), (3.0, _mesh("Splat", [])), (5.0, _mesh("Decke", []))]
    runner._ist_kontext = lambda obj: obj.name == "Splat"

    def strahl(_tiefe, von, _richtung):
        z, obj = next(((z, o) for z, o in lagen if z > von[2]), (0, None))
        return obj is not None, (0, 0, z), None, 0, obj, None

    runner.bpy.context.scene.ray_cast = strahl
    assert runner.bauteil_ueber_echt((0, 0, 0), {"Gelaende"}) == 5.0
    assert runner.bauteil_ueber_echt((0, 0, 6), {"Gelaende"}) is None


def _args(**k):
    return SimpleNamespace(**{"gelaende_z": None, "glb": "x.glb", "rotiere_z_up": False, **k})


def _kamera(auge, weg="vorgegeben"):
    return {"weg": weg, "auge": auge, "blick_auf": [0, 0, 4]}


def test_ein_gesetzter_standpunkt_unter_dem_gelaende_haelt_an(runner):
    runner.bpy.data.objects = [_mesh("boden", _ringkoerper(7, 60, -10, 0), rolle="ground")]
    boden = runner._boden_der_szene((), HAUS)
    with pytest.raises(RuntimeError, match="5,6 m unter dem Gelände. Trage als Augenhöhe mindestens 1,7 m"):
        runner._standpunkt_pruefen(_args(), _kamera([0, -30, -5.6]), boden)
    befund = runner._standpunkt_pruefen(_args(), _kamera([0, -30, 1.7]), boden)
    assert befund["augenhoehe_ab"]["z"] == 0 and befund["gelaende_am_standpunkt_z"] == 0
    assert "am Standpunkt" in befund["augenhoehe_ab"]["satz"]
    vorgabe = runner._standpunkt_pruefen(_args(), _kamera([0, -30, -5.6], "abgeleitet"), boden)
    assert "5.60 m unter dem Gelände" in vorgabe["augenhoehe_ab"]["satz"], "kein Halt, aber die wahre Höhe"


def test_die_gelaendehoehe_von_hand_geht_vor(runner):
    runner.bpy.data.objects = [_mesh("gelaende", _ringkoerper(7, 60, -10, 0))]
    boden = runner._boden_der_szene((), HAUS)
    assert runner._standpunkt_pruefen(_args(gelaende_z=-7.3), _kamera([0, -30, -5.6]), boden) == {}


def test_ohne_erkanntes_gelaende_gibt_es_keinen_boden(runner):
    runner.bpy.data.objects = [_mesh("Wand", _quader(*HAUS))]
    assert runner._boden_der_szene((), HAUS) is None
    assert runner._standpunkt_pruefen(_args(), _kamera([0, -30, -50]), None) == {}
    runner.bpy.data.objects = [_mesh("gelaende", _platte(-9, -9, 9, 9, 0))]
    assert runner._boden_der_szene((), (None, None)) is None, "nur Gelände, kein Haus"


def test_der_satz_kommt_ganz_auf_der_flaeche_an(runner):
    sys.path.insert(0, str(WURZEL / "oberflaeche"))
    try:
        import server
    finally:
        sys.path.pop(0)
    satz = kameras.satz_unter_gelaende(-4.3, 0.3, -6.0)
    runner.bpy.data.meshes = runner.bpy.data.materials = []
    assert runner._satz_der_ausnahme(RuntimeError(satz)) == satz
    gezeigt = server.klartext(f"SeamError: Blender endete mit Code 1:\n{satz}\n(RuntimeError in x.py, Zeile 1)")
    # Seit A1597 nennt die Seite statt der Zahl des Runners ihren Knopf: Sie zählt ab dem Gelände.
    assert gezeigt == (satz.split(". ")[0] + ". Setze im Abschnitt «Standpunkt» Standort und Blickziel neu.")


# ───────────────────────────────────────────────────────────── derselbe Weg mit echtem Blender

def _mit_blender() -> bool:
    try:
        return Path(seams.finde_blender()).is_file()
    except seams.SeamError:
        return False


def _glb(ziel, koerper):
    """``koerper``: ``(name, lo, hi)`` in Weltmetern mit Z oben."""
    spez = importlib.util.spec_from_file_location("make_test_glb_1596", WURZEL / "tools" / "make_test_glb.py")
    modul = importlib.util.module_from_spec(spez)
    spez.loader.exec_module(modul)
    ziel.write_bytes(modul.baue_glb([(n, (a[0], a[2], -b[1]), (b[0], b[2], -a[1])) for n, a, b in koerper]))
    return ziel


def _flaechen_glb(ziel, netze: dict):
    """``netze``: Name zu Vierecken in Weltmetern mit Z oben. Für offene Flächen wie einen Hang."""
    import json
    import struct
    daten, sichten, zugriffe, gitter = b"", [], [], []
    for flaechen in netze.values():
        ecken = [(x, z, -y) for f in flaechen for a in ((0, 1, 2), (0, 2, 3)) for x, y, z in (f[i] for i in a)]
        block = b"".join(struct.pack("<3f", *e) for e in ecken)
        sichten.append({"buffer": 0, "byteOffset": len(daten), "byteLength": len(block)})
        zugriffe.append({"bufferView": len(sichten) - 1, "componentType": 5126, "count": len(ecken), "type": "VEC3",
                         "min": [min(e[i] for e in ecken) for i in range(3)],
                         "max": [max(e[i] for e in ecken) for i in range(3)]})
        gitter.append({"primitives": [{"attributes": {"POSITION": len(zugriffe) - 1}}]})
        daten += block
    js = json.dumps({"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": list(range(len(netze)))}],
                     "nodes": [{"name": n, "mesh": i} for i, n in enumerate(netze)], "meshes": gitter,
                     "accessors": zugriffe, "bufferViews": sichten, "buffers": [{"byteLength": len(daten)}]}).encode()
    js += b" " * (-len(js) % 4)
    ziel.write_bytes(struct.pack("<4sIIII", b"glTF", 2, 28 + len(js) + len(daten), len(js), 0x4E4F534A) + js
                     + struct.pack("<II", len(daten), 0x004E4942) + daten)
    return ziel


def _szene(aussen, unten=-10, oben=0):
    i, a = 7, aussen
    return [("Wand", *HAUS), ("Nachbar", (-40, -34, oben), (-30, -26, 9)),
            ("gelaende a", (-a, -a, unten), (a, -i, oben)), ("gelaende b", (-a, i, unten), (a, a, oben)),
            ("gelaende c", (-a, -i, unten), (-i, i, oben)), ("gelaende d", (i, -i, unten), (a, i, oben))]


echt = pytest.mark.skipif(not _mit_blender(), reason="kein Blender in dieser Umgebung")


def _rechne(glb, aus, **k):
    return seams.glb_zu_multipass(glb, aus, up_axis="Y", aufloesung=128, samples=1, **k)["kamera"]


@echt
@pytest.mark.parametrize("aussen", [15, 60])
def test_echt_die_vorgabe_kamera_steht_ueber_dem_gelaende(tmp_path, aussen):
    kamera = _rechne(_glb(tmp_path / "m.glb", _szene(aussen)), tmp_path / "aus", kamera="s")
    assert kamera["auge"][2] == pytest.approx(1.7, abs=0.01)
    assert kamera["augenhoehe_ab"]["z"] == pytest.approx(0.0, abs=0.001)


@echt
def test_echt_die_genannte_zahl_eingetragen_steht_ueber_dem_boden(tmp_path):
    """Wie an der Fläche: Unterkante aus ``grundrissbox`` plus eingetragene Augenhöhe."""
    glb = _glb(tmp_path / "m.glb", _szene(60, unten=-6, oben=3))
    unterkante = glbbox.grundrissbox(glb, up_axis="Y")["bbox_bauwerk"][0][2]
    with pytest.raises(seams.SeamError) as f:
        _rechne(glb, tmp_path / "aus", auge=(0, -30, unterkante + 1.6), blick_auf=(0, 0, 4))
    zahl = float(re.search(r"mindestens ([\d,]+) m", str(f.value))[1].replace(",", "."))
    kamera = _rechne(glb, tmp_path / "aus", auge=(0, -30, unterkante + zahl), blick_auf=(0, 0, 4))
    assert kamera["auge"][2] - 3 == pytest.approx(1.7, abs=0.05)


@echt
@pytest.mark.parametrize("prozent", [20, 40])
def test_echt_am_hang_steht_die_kamera_auf_der_bestellten_hoehe(tmp_path, prozent):
    n = prozent / 100
    glb = _flaechen_glb(tmp_path / "m.glb", {"Wand": _quader(*HAUS), "gelaende": _hang(-150, -150 * n, 150, 150 * n)})
    kamera = _rechne(glb, tmp_path / "aus", kamera="s", kamera_huellbox=[list(HAUS[0]), list(HAUS[1])])
    assert 1.6 <= kamera["auge"][2] - kamera["gelaende_am_standpunkt_z"] <= 1.8


@echt
def test_echt_mit_tiefgarage_steht_die_kamera_ueber_dem_boden(tmp_path):
    szene = [t for t in _szene(60) if t[0] != "Wand"] + [("Wand", *TIEF)]
    glb = _glb(tmp_path / "m.glb", szene)
    assert _rechne(glb, tmp_path / "aus", kamera="s")["auge"][2] == pytest.approx(1.7, abs=0.01)
    with pytest.raises(seams.SeamError, match="mindestens 8,7 m"):
        _rechne(glb, tmp_path / "aus", auge=(0, -30, -5.4), blick_auf=(0, 0, -1.5))
    assert _rechne(glb, tmp_path / "aus", auge=(0, -30, 1.7), blick_auf=(0, 0, -1.5))["auge"][2] == 1.7


@pytest.fixture
def grundstueck(tmp_path):
    """Haus am Hang mit Zimmer im Untergeschoss, Mauern an den Ecken: Die Box reicht über alles."""
    hang = [[(x, y, -y * 0.15) for x, y in ((a, c), (b, c), (b, d), (a, d))]
            for a, b, c, d in ((-60, 60, -60, -7), (-60, 60, 7, 60), (-60, -7, -7, 7), (7, 60, -7, 7))]
    ug = [t for lo, hi in (((-6, -5, -3.3), (6, 5, -3)), ((-6, -5, -0.3), (6, 5, 0)), ((-6, -5, -3), (-5.7, 5, -0.3)),
                           ((5.7, -5, -3), (6, 5, -0.3))) for t in _quader(lo, hi)]
    ecken = _quader((-49, -27, -5), (-48, -26, 6)) + _quader((48, 26, -5), (49, 27, 1))
    return _flaechen_glb(tmp_path / "g.glb", {"Wand": _quader(*HAUS), "UG": ug, "Mauer": ecken, "Gelaende": hang,
                                              "Gelaende Wiese": [[(-59, -59, 8.7), (59, -59, 8.7), (59, -30, 4.4),
                                                                  (-59, -30, 4.4)]]})


@echt
def test_echt_weite_huellbox_am_hang(tmp_path, grundstueck):
    """Beide Funde vom echten Projekt: keine Absage über dem Hang, eine unter ihm."""
    aus = tmp_path / "aus"
    for ort in ((0, -20), (12, -20), (-20, 15)):
        boden = -ort[1] * 0.15
        with pytest.raises(seams.SeamError, match="unter dem Gelände") as f:
            _rechne(grundstueck, aus, auge=(*ort, boden - 4), blick_auf=(0, 0, 4))
        zahl = float(re.search(r"mindestens ([\d,]+) m", str(f.value))[1].replace(",", "."))
        unterkante = glbbox.grundrissbox(grundstueck, up_axis="Y")["bbox_bauwerk"][0][2]
        auge = _rechne(grundstueck, aus, auge=(*ort, unterkante + zahl), blick_auf=(0, 0, 4))["auge"]
        assert auge[2] - boden == pytest.approx(1.7, abs=0.06)
    for richtung in ("s", "sSE"):
        kamera = _rechne(grundstueck, aus, kamera=richtung)
        assert kamera["auge"][2] - kamera["augenhoehe_ab"]["z"] == pytest.approx(1.7, abs=0.5)
    assert _rechne(grundstueck, aus, auge=(-3, -3, -1.4), blick_auf=(3, 3, -1.5))["auge"][2] == -1.4


@echt
def test_echt_ein_dachgarten_ist_nicht_der_boden(tmp_path):
    glb = _glb(tmp_path / "m.glb", _szene(15) + [("gelaende dachgarten", (-5, -4, 8.0), (5, 4, 8.2))])
    assert _rechne(glb, tmp_path / "aus", kamera="s")["auge"][2] == pytest.approx(1.7, abs=0.01)


@echt
@pytest.mark.parametrize("gelaende", ["ausgeschnitten", "durchlaufend"])
def test_echt_das_zimmer_im_untergeschoss_gibt_ein_bild(tmp_path, gelaende):
    keller = [("Boden", (-6, -5, -3.3), (6, 5, -3)), ("Decke", (-6, -5, -0.3), (6, 5, 0))]
    szene = _szene(60) if gelaende == "ausgeschnitten" else [
        ("Wand", *HAUS), ("gelaende", (-60, -60, -0.02), (60, 60, 0))]
    glb = _glb(tmp_path / "k.glb", szene + keller)
    assert _rechne(glb, tmp_path / "aus", auge=(-3, -3, -1.4), blick_auf=(3, 3, -1.5))["auge"][2] == -1.4


@echt
def test_echt_zwei_flaechen_mit_tiefgarage(tmp_path):
    glb = _flaechen_glb(tmp_path / "z.glb", {"Wand": _quader(*TIEF), "Gelaende": ZWEI_LAGEN})
    assert _rechne(glb, tmp_path / "aus", kamera="s")["auge"][2] == pytest.approx(1.7, abs=0.01)
    with pytest.raises(seams.SeamError, match="mindestens 8,7 m"):
        _rechne(glb, tmp_path / "aus", auge=(0, -30, -5.4), blick_auf=(0, 0, -1.5))
