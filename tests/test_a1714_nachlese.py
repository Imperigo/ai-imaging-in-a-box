"""«Rohbau bleibt im Bild» (A1714), Runde 2.

M1 Beim Umbau aus einzelnen Bauteilen zählte nur das neue als Haus. Fremd ist ein Gebäude erst, wenn alle seine
   Bauteile «Bestand» heissen und ein anderes dasteht; Vorplatz, Garage und Gartenmauer verbinden zwei nicht.
M2 Der Deckel einer Tiefgarage zählte zum Haus.
H1 Ein viel kleineres ganzes Haus ersetzte das angeschnittene.
H2 Hinter einer hohen Hecke sagt der Satz den Anschnitt.

Dazu «Kamera findet das eigene Haus» (A1799): Haus und Vorplatz als ein Netz, Umbau mit kleinen neuen Teilen, Haus im
steilen Hang und die Baulücke.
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
    # Sind beide Häuser alt, sagt der neue Platz, welches das eigene ist.
    assert kameras.fremde_teile(*zip(*teile), [True] * 4 + [False], zellen) == {1, 2, 3}
    # Eine Bodenplatte genau unter zwei Häusern macht sie nicht zu einem, eine Decke darüber schon.
    nah = [kasten(0, 14, 6.), kasten(16, 30, 6.)]
    zellen = {z: 0. for t, _ in nah for z in t}
    assert kameras.fremde_teile(*zip(*nah, kasten(0, 30, .1)), [False, True, False], zellen) == {1}
    ueber = {z: 0. for z in kasten(0, 30, 6.)[0]}               # unter der Decke steht das Haus auch dazwischen
    assert kameras.fremde_teile(*zip(*nah, kasten(0, 30, 6.)), [False, True, False], ueber) == set()


ANGEHAENGT = {"Vorplatz": _q(-7, -10, -.5, 7, -5, .1), "Garage": _q(-11, -3, -.5, -7, 3, 2.4)}


@ohne_blender
@pytest.mark.parametrize("richtung", ["s", "nNW"])
@pytest.mark.parametrize("was", ["Vorplatz", "Garage", "Vorplatz des Nachbarn"])
def test_ein_niedriges_stueck_im_selben_netz_macht_den_nachbarn_nicht_zum_haus(tmp_path, was, richtung):
    """Haus und Vorplatz sind oft ein Netz. Das Haus darin bleibt ein Haus, beim Entwurf wie beim Nachbarn."""
    netze = {"Haus": HAUS + ANGEHAENGT.get(was, []),
             "Koerper": NACHBAR + (_q(20, -18, -.5, 44, -12, .1) if was not in ANGEHAENGT else [])}
    k, anteil, _ = _bild(tmp_path, netze, richtung, EBEN, {"Haus": ["Haus_Putz"], "Koerper": ["Bestand"]})
    assert anteil >= .2 and k["haus_im_bild"]["genuegt"], (anteil, k["haus_im_bild"])


@ohne_blender
@pytest.mark.parametrize("richtung", ["s", "nNW"])
def test_eine_zurueckgesetzte_aufstockung_ist_ein_umbau(tmp_path, richtung):
    """Der Altbau hat keine Bodenplatte: Sein Dach ist trotzdem ein Dach und nicht der Boden der Aufstockung."""
    netze = {**WAENDE, "Aufbau": _q(-5, -3, 6.3, 5, 3, 9)}
    k, _, _ = _bild(tmp_path, netze, richtung, EBEN, {n: ["Bestand"] for n in WAENDE})
    ohne, _, _ = _bild(tmp_path, netze, richtung, EBEN)
    assert k["auge"] == pytest.approx(ohne["auge"], abs=.01) and k["haus_im_bild"]["genuegt"], k["haus_im_bild"]


@ohne_blender
@pytest.mark.parametrize("dazu", [{"Koerper": NACHBAR}, {"Garage": _q(14, -3, -.5, 20, 3, 3)}])
def test_ein_neues_fenster_macht_den_altbau_zum_umbau(tmp_path, dazu):
    netze = {**WAENDE, "Fenster": _q(-2, -5.05, .9, 0, -4.95, 2.2)}
    k, _, _ = _bild(tmp_path, {**netze, **dazu}, "s", EBEN, {n: ["Bestand"] for n in [*WAENDE, "Koerper"]})
    allein, _, _ = _bild(tmp_path, netze, "s", EBEN)
    assert k["auge"] == pytest.approx(allein["auge"], abs=.2), k["haus_im_bild"]


@ohne_blender
@pytest.mark.parametrize("richtung", ["s", "nNW"])
@pytest.mark.parametrize("neu", [_q(-13, -3, -.5, -7, 3, 2.4), _q(-3, -7, -.5, 3, -5, 1)], ids=["Garage", "Treppe"])
def test_ein_niedriges_neues_teil_am_altbau_macht_ihn_zum_umbau(tmp_path, neu, richtung):
    """Unter 2,5 m ist die neue Garage kein Haus. Sie sagt trotzdem, welcher der zwei Altbauten der eigene ist."""
    alt = {n: ["Bestand"] for n in [*WAENDE, "Koerper"]}
    k, _, _ = _bild(tmp_path, {**WAENDE, "Neu": neu, "Koerper": NACHBAR}, richtung, EBEN, alt)
    allein, _, _ = _bild(tmp_path, {**WAENDE, "Neu": neu}, richtung, EBEN, alt)
    assert k["auge"] == pytest.approx(allein["auge"], abs=2) and k["haus_im_bild"]["genuegt"], k["haus_im_bild"]


@ohne_blender
def test_der_satz_zum_anbau_verspricht_nicht_was_man_nicht_sieht(tmp_path):
    """Der Anbau steht hinter dem Altbau, im Bild von Süden ist er nicht zu sehen."""
    k, anteil, _ = _bild(tmp_path, {**WAENDE, "Anbau": _q(-4, 5, -.5, 4, 10, 3)}, "s", EBEN,
                         {**{n: ["Bestand"] for n in WAENDE}, "Anbau": ["Haus_Neu"]})
    satz = k["haus_im_bild"]["satz"]
    assert anteil == 0 and kameras.SATZ_ANGEBAUT in satz and "zeigt" not in satz, (anteil, satz)


@ohne_blender
@pytest.mark.parametrize("stoff,netz", [("Hecke", _ring(-16, -14, 16, 14, -.5, 3, .8)), ("Laub", _q(5, -9, -.5, 12, -3, 8))])
def test_laub_am_haus_bleibt_umfeld(tmp_path, stoff, netz):
    """Der Entscheid je Gebäude gilt für «Bestand». Eine Hecke ist nie das Haus, auch wenn sie es berührt."""
    _, anteil, _ = _bild(tmp_path, {"Haus": HAUS, "Koerper": netz}, "s", EBEN, {"Haus": ["Haus_Putz"], "Koerper": [stoff]})
    assert anteil >= .25, anteil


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


@ohne_blender
@pytest.mark.parametrize("prozent,sichtbar,richtung", [(37.5, .5, "e"), (37.5, 1., "e"), (25, .8, "e"), (37.5, .8, "nNW")])
def test_ein_haus_tief_im_hang_steht_nicht_ohne_satz_am_rand(tmp_path, prozent, sichtbar, richtung):
    """Bergseits ragt es kaum aus dem Hang, seine Traufe ist aber dieselbe: Es ist kein Tiefgaragendeckel."""
    z = _hoehe(prozent, "tal")
    k, _, rand = _bild(tmp_path, {"Haus": _q(-6, -8, -8, 6, 8, z(0, 8) + sichtbar)}, richtung, z)
    assert rand == 0 or "angeschnitten" in k["haus_im_bild"]["satz"], (rand, k["haus_im_bild"])


REIHE = {"Links": _q(-31, -5, -.5, -7, 5, 9), "Rechts": _q(7, -5, -.5, 31, 5, 9)}


@ohne_blender
@pytest.mark.parametrize("richtung", ["s", "nNW"])
@pytest.mark.parametrize("nachbarn", [("Links", "Rechts"), ("Rechts",)])
def test_in_der_bauluecke_zeigt_das_bild_beide_ganz_und_ein_satz_sagt_es(tmp_path, nachbarn, richtung):
    """Angebaut an ein Haus aus «Bestand» (A1799): Beide gelten als ein Haus, nichts wird still angeschnitten."""
    netze = {"Haus": HAUS, **{f"Haus_{n}": REIHE[n] for n in nachbarn}}
    k, anteil, rand = _bild(tmp_path, netze, richtung, EBEN,
                            {"Haus": ["Haus_Putz"], **{f"Haus_{n}": ["Bestand"] for n in nachbarn}})
    b = k["haus_im_bild"]
    assert rand == 0 and k["vollstaendig"] and b["richtung"] == richtung and anteil > .01, (rand, anteil, b)
    assert kameras.SATZ_ANGEBAUT in b["satz"] and "Näher heran" in b["satz"] and "angeschnitten" not in b["satz"], b


@ohne_blender
def test_steht_beides_schon_ganz_im_bild_kommt_nur_der_satz_dazu(tmp_path):
    netze = {**WAENDE, "Anbau": _q(7, -3, -.5, 12, 3, 5)}
    k, _, _ = _bild(tmp_path, netze, "s", EBEN, {n: ["Bestand"] for n in WAENDE})
    ohne, _, _ = _bild(tmp_path, netze, "s", EBEN)
    assert k["auge"] == ohne["auge"] and k["haus_im_bild"]["satz"] == kameras.SATZ_ANGEBAUT, k["haus_im_bild"]
    # Von Hand gewählt und angeschnitten: Dann steht der Satz zum Anschnitt, nicht der zum Anbau.
    schnitt = kameras._haus_befund(.3, .3, "s", nur_gemessen=True, beschnitten=True, angebaut=True)["satz"]
    assert schnitt == kameras.SATZ_ANGESCHNITTEN


def test_angebaut_ist_der_entwurf_erst_wo_neben_einem_alten_haus_ein_neues_steht():
    def kasten(x0, x1, y0=0, y1=10, unten=0., oben=6.):
        return {(x, y): (unten, oben) for x in range(x0, x1) for y in range(y0, y1)}

    def ist(*teile):
        zellen = {z: 0. for t, _ in teile for z in t}
        return kameras.ist_angebaut([t for t, _ in teile], [alt for _, alt in teile], zellen)

    alt, ring = (kasten(0, 14), True), [(kasten(0, 14, 0, 1), True), (kasten(0, 14, 9, 10), True),
                                        (kasten(0, 1), True), (kasten(13, 14), True)]
    assert ist(alt, (kasten(14, 24), False))
    assert ist(*ring, (kasten(0, 14, 0, 10, 6., 6.3), False), (kasten(14, 24), False))         # Umbau mit Anbau
    # In der Ecke eines Hauses im Winkel: Dessen Hülle umfasst auch den Entwurf.
    assert ist(alt, (kasten(0, 4, 10, 20), True), (kasten(4, 14, 10, 20), False))
    assert not ist(alt, (kasten(18, 28), False))                               # frei daneben, nicht angebaut
    assert not ist(alt, (kasten(2, 12, 2, 8, 6., 9.), False))                  # Aufstockung
    assert not ist(*ring, (kasten(0, 14, 0, 10, 6., 6.3), False))              # nur das Dach ist neu
    assert not ist(*ring[1:], (kasten(0, 14, 0, 1), False), (kasten(0, 14, 0, 10, 6., 6.3), False))
    # Aufstockung über einer offenen Halle ohne Bodenplatte: Dort steht das Haus auf dem Dach, und das ist das alte.
    halle = [*ring[1:], (kasten(0, 14, 0, 10, 6., 6.3), True), (kasten(4, 14, 0, 9, 6.3, 9.), False)]
    zellen = kameras.haus_und_mauern([t for t, _ in halle], boden=lambda x, y: 0.)["zellen"]
    assert zellen[8, 4] == 6. and not kameras.ist_angebaut([t for t, _ in halle], [alt for _, alt in halle], zellen)
    assert not ist(alt, (kasten(14, 30, 0, 1, 0., 3.), False))                 # eine Mauer ist kein Haus
    assert not ist(alt, (kasten(14, 24, 0, 10, 0., 1.), False))                # eine Terrasse auch nicht


def test_ein_platz_in_der_ecke_des_nachbarn_macht_ihn_nicht_zum_eigenen_haus():
    """Ein neues Fenster sitzt im Altbau. Ein neuer Vorplatz im Winkel des Nachbarhauses sitzt nicht darin."""
    def teil(x0, x1, y0, y1, oben):
        return {(x, y): (0., oben) for x in range(x0, x1) for y in range(y0, y1)}
    winkel = {**teil(20, 40, 0, 8, 6.), **teil(32, 40, 8, 24, 6.)}
    teile = [teil(0, 14, 0, 10, 6.), winkel, teil(22, 28, 14, 20, .1)]
    boxen = [([0, 0, 0], [14, 10, 6]), ([20, 0, 0], [40, 24, 6]), ([22, 14, 0], [28, 20, .1])]
    zellen = {z: 0. for t in teile[:2] for z in t}
    assert kameras.fremde_teile(teile, boxen, [False, True, False], zellen) == {1}


def test_ein_viel_kleineres_ganzes_haus_ersetzt_das_angeschnittene_nicht():
    box = [[-33, -5, 0], [33, 5, 3.45]]
    kamera = kameras.kamerasatz(box, kuerzel=("s",), seitenverhaeltnis=1.0, ausschnitt=True)["kameras"][0]
    aus = kameras.haus_ins_bild(kamera, box, lambda auge, *_: .19 if auge == kamera["auge"] else .04)
    assert aus["haus_im_bild"]["anteil"] == .19 and "angeschnitten" in aus["haus_im_bild"]["satz"]
