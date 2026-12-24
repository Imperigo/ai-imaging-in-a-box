"""«Rohbau bleibt im Bild» (A1714), Runde 2.

M1 Beim Umbau aus einzelnen Bauteilen zählte nur das neue als Haus. Fremd ist ein Gebäude erst, wenn alle seine
   Bauteile «Bestand» heissen und ein anderes dasteht; Vorplatz, Garage und Gartenmauer verbinden zwei nicht.
M2 Der Deckel einer Tiefgarage zählte zum Haus.
H1 Ein viel kleineres ganzes Haus ersetzte das angeschnittene.
H2 Hinter einer hohen Hecke sagt der Satz den Anschnitt.
"""
from __future__ import annotations

import pytest
from test_a1595_am_hang import _hoehe, _q
from test_a1714_rohbau import HAUS, _bild, _ring
from test_multipass import ohne_blender

from aiimaging import kameras

EBEN = _hoehe(0, "tal")
WAENDE = {"Wand_S": _q(-7, -5, -1, 7, -4.7, 6), "Wand_N": _q(-7, 4.7, -1, 7, 5, 6),
          "Wand_W": _q(-7, -4.7, -1, -6.7, 4.7, 6), "Wand_O": _q(6.7, -4.7, -1, 7, 4.7, 6),
          "Dach": _q(-7, -5, 6, 7, 5, 6.3)}


@ohne_blender
@pytest.mark.parametrize("richtung", ["s", "nNW"])
@pytest.mark.parametrize("neu", [("Wand_S",), ("Dach",), ("Wand_O",), ()])
def test_ein_umbau_aus_einzelnen_bauteilen_bleibt_ein_haus(tmp_path, neu, richtung):
    stoffe = {n: ["Neu" if n in neu else "Bestand"] for n in WAENDE}
    k, _, _ = _bild(tmp_path, WAENDE, richtung, EBEN, stoffe)
    assert k["vollstaendig"] and k["haus_im_bild"]["genuegt"] and not k["haus_im_bild"]["satz"], k["haus_im_bild"]


NACHBAR = _q(20, -12, -.6, 44, 12, 9)
# Was zwei Häuser berührt und keines ist.
DAZWISCHEN = {"Vorplatz": _q(-30, -12, -.2, 40, -4.9, .05), "Platz unter beiden": _q(-8, -13, -.2, 45, 13, .05),
              "Garage": _q(-30, -12, -3, 40, 12, -.1), "Garage, Deckel zu sehen": _q(-30, -12, -3, 40, 12, .3),
              "Gartenmauer": _q(-7.3, 4.9, -.5, 40, 5.2, 1), "hohe Mauer": _q(-7.3, 4.9, -.5, 40, 5.2, 2.6)}


@ohne_blender
@pytest.mark.parametrize("richtung", ["s", "nNW"])
@pytest.mark.parametrize("was", DAZWISCHEN)
def test_ein_vorplatz_macht_den_nachbarn_nicht_zum_haus(tmp_path, was, richtung):
    netze = {"Haus": HAUS, "Koerper": NACHBAR, "Teil": DAZWISCHEN[was]}
    k, anteil, rand = _bild(tmp_path, netze, richtung, EBEN, {"Haus": ["Haus_Putz"], "Koerper": ["Bestand"]})
    assert anteil >= .25 and rand == 0 and "angeschnitten" not in k["haus_im_bild"]["satz"], (anteil, k["haus_im_bild"])


@ohne_blender
@pytest.mark.parametrize("neu", [{}, {"Mauer": _q(-20, -14, -.5, -8, -13.7, 1.2)},
                                 {"Mauer": _q(-20, -14, -.5, -8, -13.7, 3)}, {"Platz": _q(-20, -14, -.2, 20, -8, .05)}])
def test_neben_einer_neuen_gartenmauer_ist_der_bestand_das_haus(tmp_path, neu):
    """Ein Haus aus lauter «Bestand» ist erst fremd, wenn ein anderes Haus dasteht."""
    k, _, _ = _bild(tmp_path, {**WAENDE, **neu}, "s", EBEN, {n: ["Bestand"] for n in WAENDE})
    ohne, _, _ = _bild(tmp_path, WAENDE, "s", EBEN)
    assert k["auge"] == pytest.approx(ohne["auge"], abs=.01) and k["haus_im_bild"]["genuegt"], k["haus_im_bild"]


@ohne_blender
@pytest.mark.parametrize("richtung", ["s", "nNW"])
def test_umbau_neben_einem_nachbarn_beide_mit_bestand(tmp_path, richtung):
    """Beim Umbau ist nur das Dach neu, der Nachbar ist ganz «Bestand»: Das Bild zeigt den Umbau."""
    k, _, _ = _bild(tmp_path, {**WAENDE, "Koerper": NACHBAR}, richtung, EBEN,
                    {n: ["Bestand"] for n in [*WAENDE, "Koerper"] if n != "Dach"})
    allein, _, _ = _bild(tmp_path, WAENDE, richtung, EBEN)
    assert k["auge"] == pytest.approx(allein["auge"], abs=.01) and not k["haus_im_bild"]["satz"], k["haus_im_bild"]


@ohne_blender
def test_ein_haus_mit_einem_alten_teil_ist_nicht_wie_der_nachbar(tmp_path):
    """Heisst nur eines seiner Materialien «Bestand», ist das Haus der Entwurf, der Nachbar bleibt fremd."""
    netze, nachbar = {"Haus": HAUS, "Koerper": NACHBAR}, {"Koerper": ["Bestand"]}
    k, _, _ = _bild(tmp_path, netze, "s", EBEN, {"Haus": ["Haus_Putz", "Bestand"], **nachbar})
    neu, _, _ = _bild(tmp_path, netze, "s", EBEN, {"Haus": ["Haus_Putz"], **nachbar})
    assert k["auge"] == neu["auge"] and k["haus_im_bild"]["genuegt"], k["haus_im_bild"]


def test_der_vorplatz_des_nachbarn_geht_mit_ihm_der_am_eigenen_haus_bleibt():
    def kasten(x0, x1, hoehe):
        return {(x, y): (0., hoehe) for x in range(x0, x1) for y in range(5)}, ([x0, 0, 0], [x1, 5, hoehe])
    teile = [kasten(0, 8, 6.), kasten(20, 30, 6.), kasten(31, 40, .1), kasten(30, 33, .1), kasten(8, 12, .1)]
    zellen = {z: 0. for t, _ in teile[:2] for z in t}
    stoff = [False, True, True, True, True]
    assert kameras.fremde_teile(*zip(*teile), stoff, zellen) == {1, 2, 3}
    assert kameras.fremde_teile(*zip(*teile), [True] * 4 + [False], zellen) == set()
    # Eine Bodenplatte genau unter zwei Häusern macht sie nicht zu einem, eine Decke darüber schon.
    nah = [kasten(0, 14, 6.), kasten(16, 30, 6.)]
    zellen = {z: 0. for t, _ in nah for z in t}
    assert kameras.fremde_teile(*zip(*nah, kasten(0, 30, .1)), [False, True, False], zellen) == {1}
    assert kameras.fremde_teile(*zip(*nah, kasten(0, 30, 6.)), [False, True, False], zellen) == set()


@ohne_blender
def test_hinter_einer_hohen_hecke_sagt_der_satz_den_anschnitt(tmp_path):
    k, _, rand = _bild(tmp_path, {"Haus": HAUS, "Hecke": _ring(-15, -13, 15, 13, -1, 3.5, .8)}, "sSE", EBEN)
    assert rand > 0 and kameras.SATZ_ANGESCHNITTEN.split(",")[0] in k["haus_im_bild"]["satz"], k["haus_im_bild"]


@ohne_blender
@pytest.mark.parametrize("richtung", ["s", "nNW"])
@pytest.mark.parametrize("deckel", [.1, .5])
def test_der_deckel_einer_tiefgarage_ist_nicht_das_haus(tmp_path, deckel, richtung):
    k, anteil, rand = _bild(tmp_path, {"Haus": HAUS, "Garage": _q(-20, -15, -3, 20, 15, deckel)}, richtung, EBEN)
    assert anteil >= .3 and rand == 0 and not k["haus_im_bild"]["satz"], (anteil, k["haus_im_bild"])


def test_ein_viel_kleineres_ganzes_haus_ersetzt_das_angeschnittene_nicht():
    box = [[-33, -5, 0], [33, 5, 3.45]]
    kamera = kameras.kamerasatz(box, kuerzel=("s",), seitenverhaeltnis=1.0, ausschnitt=True)["kameras"][0]
    aus = kameras.haus_ins_bild(kamera, box, lambda auge, *_: .19 if auge == kamera["auge"] else .04)
    assert aus["haus_im_bild"]["anteil"] == .19 and "angeschnitten" in aus["haus_im_bild"]["satz"]
