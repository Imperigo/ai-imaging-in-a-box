"""Hauptkörper und Augenhöhe zusammen (A1588 und A1595 auf A1596 und A1609).

Die Suche nach dem Haus im Bild stellt die Kamera neu. Auch dann steht das Auge am Hang 1,7 m über dem Boden, der
unter ihm liegt, und das Haus wird nicht angeschnitten.
"""
from __future__ import annotations

import random

import pytest
from PIL import Image
from test_a1596_augenhoehe import HAUS, _flaechen_glb, _platte, _quader
from test_a1596_augenhoehe import runner as runner  # noqa: PLC0414
from test_multipass import ohne_blender

from aiimaging import glbbox, kameras, seams

WEIT = 150


def _q(x0, y0, z0, x1, y1, z1):
    return _quader((x0, y0, z0), (x1, y1, z1))


def _hoehe(prozent, wohin):
    n = prozent / 100
    return {"tal": lambda x, y: n * y, "berg": lambda x, y: -n * y, "quer": lambda x, y: -n * x}[wohin]


def _gelaende(z):
    return [[(x, y, z(x, y)) for x, y in ((-WEIT, -WEIT), (WEIT, -WEIT), (WEIT, WEIT), (-WEIT, WEIT))]]


def _neben(was, z):
    return {"nichts": {}, "garage": {"Garage": _q(25, -3, z(28, 0) - 1, 31, 3, z(28, 0) + 3)},
            "mast": {"Mast": _q(120, 0, z(120, 0) - 1, 121, 1, z(120, 0) + 4)}}[was]


BLOCK = _q(-6, -5, 0, 6, 5, 8)
WAENDE = [f for b in ((-7, -5, 0, 7, -4.7, 6), (-7, 4.7, 0, 7, 5, 6), (-7, -4.7, 0, -6.7, 4.7, 6),
                      (6.7, -4.7, 0, 7, 4.7, 6), (-7, -5, 6, 7, 5, 6.3)) for f in _q(*b)]


def _bild(tmp_path, haus, z, daneben, richtung, **dazu):
    """``(Kamera, Anteil des Hauses, Pixel des Hauses am Bildrand)``, gezählt im Kennfarbenbild."""
    glb = _flaechen_glb(tmp_path / "m.glb", {"Haus": haus, **_neben(daneben, z), "gelaende": _gelaende(z)})
    b = seams.glb_zu_multipass(glb, tmp_path / "aus", up_axis="Y", aufloesung=128, samples=1, beauty=False,
                               material_id=True, kamera=richtung, haus_gross=True,
                               kamera_huellbox=glbbox.rahmungsbox(glb, up_axis="Y")["box"], **dazu)
    farben = {tuple(e["farbe_srgb_8bit"]) for e in b["material_id_tabelle"] if e["name"].startswith("Haus")}
    bild = Image.open(b["material_id_png"]).convert("RGB")
    (breite, hoehe), px = bild.size, bild.load()
    voll = [(x, y) for x in range(breite) for y in range(hoehe) if px[x, y] in farben]
    return b["kamera"], len(voll) / (breite * hoehe), sum(x in (0, breite - 1) or y in (0, hoehe - 1) for x, y in voll)


LAGEN = [(h, d, p, w, r) for p in (5, 8, 10, 15, 20, 40) for h, d, w, r in (
    ("block", "garage", "tal", "s"), ("waende", "mast", "tal", "sSE"), ("waende", "garage", "berg", "n"),
    ("block", "mast", "quer", "s"))]


@ohne_blender
@pytest.mark.parametrize("haus,daneben,prozent,wohin,richtung", LAGEN)
def test_nachgestellt_am_hang_steht_das_auge_ueber_dem_boden(tmp_path, haus, daneben, prozent, wohin, richtung):
    z = _hoehe(prozent, wohin)
    k, anteil, am_rand = _bild(tmp_path, {"block": BLOCK, "waende": WAENDE}[haus], z, daneben, richtung)
    assert k["haus_im_bild"]["nachgestellt"]
    assert 1.6 <= k["auge"][2] - z(*k["auge"][:2]) <= 1.8
    assert am_rand == 0
    assert anteil >= 0.2
    assert k["gelaende_bezug"] == "terrain_an_kamera"
    assert k["gelaende_z"] == pytest.approx(z(*k["auge"][:2]), abs=0.06)


@ohne_blender
@pytest.mark.parametrize("prozent", [20, 40])
def test_ein_langer_riegel_am_quer_geneigten_hang(tmp_path, prozent):
    """Von der Seite liegt der Boden am Standpunkt fast so hoch wie das Haus. Eben ist es dort trotzdem nicht."""
    z = _hoehe(prozent, "tal")
    k, *_ = _bild(tmp_path, _q(-15, -8, 0, 15, 8, 3.5), z, "nichts", "s")
    assert 1.6 <= k["auge"][2] - z(*k["auge"][:2]) <= 1.8


@ohne_blender
@pytest.mark.parametrize("haus", [BLOCK, WAENDE], ids=["block", "waende"])
def test_eine_von_hand_gesetzte_gelaendehoehe_geht_vor(tmp_path, haus):
    k, *_ = _bild(tmp_path, haus, _hoehe(20, "tal"), "garage", "s", gelaende_z=1.0)
    assert k["haus_im_bild"]["nachgestellt"]
    assert k["auge"][2] == pytest.approx(2.7)
    assert k["gelaende_bezug"] == "gesetzt"


@ohne_blender
def test_in_der_ebene_steht_das_haus_mit_mast_wie_ohne(tmp_path):
    """Der Boden liegt 0,3 m unter dem Haus. Der Spielraum aus A1596 lässt die Kamera des Hauses allein stehen."""
    bilder = []
    for was in ("nichts", "mast"):
        (tmp_path / was).mkdir()
        bilder.append(_bild(tmp_path / was, BLOCK, lambda x, y: -0.3, was, "s")[0]["auge"])
    assert bilder[1] == pytest.approx(bilder[0], abs=0.02)


@pytest.mark.parametrize("neigung", [-0.4, -0.1, 0.0, 0.1, 0.4])
def test_die_suche_steht_ueber_und_unter_dem_haus_auf_dem_boden(neigung):
    haus, box = [[-6, -5, 0], [6, 5, 8]], [[-6, -5, 0], [121, 5, 8]]
    aus = kameras.haus_ins_bild(
        kameras.kamerasatz(box, kuerzel=["s"])["kameras"][0], box,
        lambda auge, *_: 0.4 if (auge[0] ** 2 + auge[1] ** 2) ** .5 < 40 else 0.05,
        gruppen=[{"box": haus, "luecke_m": 114.0, "weggelassen": 1, "aehnliche": 0}],
        boden=lambda x, y: neigung * y)
    k = aus["kamera"]
    assert aus["haus_im_bild"]["nachgestellt"]
    assert k["auge"][2] - neigung * k["auge"][1] == pytest.approx(kameras.AUGENHOEHE_M, abs=0.03)
    # Der Shift hebt die Bildmitte ans Haus, auch wenn das Auge weit darunter steht.
    abstand = (k["auge"][0] ** 2 + k["auge"][1] ** 2) ** .5
    assert k["auge"][2] + k["shift_mm"] / k["brennweite_mm"] * abstand >= kameras.AUGENHOEHE_M - 0.01


def test_findet_die_suche_keinen_stand_bleibt_die_kamera():
    """Geht mit dem Boden keine Stellung auf, wird keine genommen statt geraten."""
    haus = [[-6, -5, 0], [6, 5, 8]]
    vorher = kameras.kamerasatz(haus, kuerzel=["s"])["kameras"][0]
    aus = kameras.haus_ins_bild(vorher, haus, lambda auge, *_: 0.05 if auge == vorher["auge"] else 0.4,
                                boden=lambda x, y, n=iter(range(1, 10 ** 6)): float(next(n)))
    assert aus["kamera"] is vorher


GELAENDE = {
    "hang": [[(-60, -60, -12), (60, -60, -12), (60, 60, 12), (-60, 60, 12)]],
    "zwei_lagen": [*_platte(-60, -60, 60, 60, 0), *_platte(-30, -40, 30, -12, 3)],
    "ausgespart": [*_platte(-60, -60, 60, -20, -1), *_platte(-60, 20, 60, 60, 2)],
    "raster": [[(x, y, .1 * x), (x + 5, y, .1 * x + .5), (x + 5, y + 5, .1 * x + .5), (x, y + 5, .1 * x)]
               for x in range(-50, 50, 5) for y in range(-50, 50, 5)],
}


@pytest.mark.parametrize("was", GELAENDE)
def test_nachgestellt_zaehlt_derselbe_boden_wie_in_der_vorschau(runner, was):
    """Auf den Millimeter, wie ``kameras.satz_ueber_dem_boden`` ihn nimmt (A1604)."""
    dreiecke = kameras.gelaende_dreiecke(GELAENDE[was])
    boden, wuerfel = {"dreiecke": dreiecke}, random.Random(1595)
    orte = [(wuerfel.uniform(-70, 70), wuerfel.uniform(-70, 70)) for _ in range(60)] + [(0.0, -20.0), (-5.0, 5.0)]
    for x, y in orte:
        ist = runner._boden_am_stand(kameras, boden, x, y, HAUS, kameras.AUGENHOEHE_M)
        soll = kameras.boden_fuer_standpunkt(dreiecke, x, y, HAUS, augenhoehe_m=kameras.AUGENHOEHE_M)
        assert ist == (soll and {**soll, "z": round(soll["z"], 3)})
