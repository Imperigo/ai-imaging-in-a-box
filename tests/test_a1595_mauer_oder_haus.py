"""Was eine freie Mauer ist und was zum Haus gehört (A1595, Runde 2).

Grundsatz: Im Zweifel bleibt ein Teil beim Haus. Die Fälle M1 bis M5 stammen aus der Gegenlesung zu Runde 1.
"""
from __future__ import annotations

import pytest
from PIL import Image
from test_a1588_haus_fuellt_das_bild import GELAENDE, RICHTUNGEN, _q, _rechne, _zellen, server  # noqa: F401
from test_a1595_aussenwaende import GARAGE, MAST, _haus
from test_multipass import ohne_blender

from aiimaging import kameras

OFFEN = _haus(hoehe=3, dach=False)
WC = [_q("Haus_I1", -7, -4, 0, -5, -3.8, 3), _q("Haus_I2", -5.9, -4.7, 0, -5.7, -3.8, 3),
      _q("Haus_I3", -5, -4.7, 0, -4.8, -1.8, 3), _q("Haus_I4", -6.7, -2, 0, -4.8, -1.8, 3),
      _q("Haus_I5", -6.7, -3, 0, -5, -2.8, 3)]
BAD = [_q("Haus_Bad", -7, -5, 2.7, -4, -1, 3)]
KERN = [_q("Haus_Kern", -2, -2, 0, 1, 1, 3)]
TURM = [_q("Haus_Turm", -2, -2, 0, 2, 2, 8)]
WEIT = _haus(-9, -7, 9, 7, 3, dach=False)
MIT_TUER = [_q("Haus_S1", -7, -5, 0, -1, -4.7, 3), _q("Haus_S2", 1, -5, 0, 7, -4.7, 3), *OFFEN[1:]]


def _gang(breite=2.0):
    b = breite / 2
    return [_q("Haus_GS", 7, -b, 0, 19, -b + .2, 2.8), _q("Haus_GN", 7, b - .2, 0, 19, b, 2.8),
            _q("Haus_GD", 7, -b, 2.8, 19, b, 3)]


def _ring(a, hoehe, tor=0.0):
    sued = ([_q("Mauer_S", -a, -a, 0, a, -a + .3, hoehe)] if not tor else
            [_q("Mauer_S1", -a, -a, 0, -tor / 2, -a + .3, hoehe), _q("Mauer_S2", tor / 2, -a, 0, a, -a + .3, hoehe)])
    return [*sued, _q("Mauer_N", -a, a - .3, 0, a, a, hoehe), _q("Mauer_W", -a, -a, 0, -a + .3, a, hoehe),
            _q("Mauer_O", a - .3, -a, 0, a, a, hoehe)]


def _um(teile, x, y=0):
    return [(n, (a[0] + x, a[1] + y, a[2]), (b[0] + x, b[1] + y, b[2])) for n, a, b in teile]


def _hoch(teile, um):
    return [(n, (*a[:2], a[2] + um), (*b[:2], b[2] + um)) for n, a, b in teile]


TERRASSE = [_q("Stuetz_S", -20, -15, 0, 20, -14.7, 3), _q("Stuetz_W", -20, -14.7, 0, -19.7, 20, 3),
            _q("Stuetz_O", 19.7, -14.7, 0, 20, 20, 3), _q("Flaeche", -19.7, -14.7, 2.9, 19.7, 20, 3)]
KASTEN = _q("Kasten", 500, 0, 0, 501, 1, 1)
FLUEGEL = [(n.replace("Haus", "Haus_F"), a, b) for n, a, b in _haus(7, -5, 21, 5, 3, dach=False)]


def _gezaehlt(bericht):
    """``(Anteil des Hauses, Pixel davon am Bildrand)`` im Kennfarbenbild."""
    farben = {tuple(e["farbe_srgb_8bit"]) for e in bericht["material_id_tabelle"] if e["name"].startswith("Haus")}
    bild = Image.open(bericht["material_id_png"]).convert("RGB")
    b, h = bild.size
    voll = [(x, y) for x in range(b) for y in range(h) if bild.getpixel((x, y)) in farben]
    return len(voll) / (b * h), sum(x in (0, b - 1) or y in (0, h - 1) for x, y in voll)


# Name: Teile, mindestens so viel vom Haus im Bild, darf es angeschnitten sein, weil es ganz keine 20 % füllt (A1714).
LAGEN = {
    "M1_wc_garage": ([*OFFEN, *WC, GARAGE], .2, True), "M1_bad_garage": ([*OFFEN, *BAD, GARAGE], .2, True),
    "M1_wc_mast": ([*OFFEN, *WC, MAST], .2, True), "tuer_wc_garage": ([*MIT_TUER, *WC, GARAGE], .2, True),
    "kern_garage": ([*OFFEN, *KERN, GARAGE], .2, True), "turm_garage": ([*WEIT, *TURM, GARAGE], .2, True),
    "M2_gang_garage": ([*_haus(hoehe=3), *_gang(), _q("Garage", 35, -3, 0, 41, 3, 3)], .2, True),
    "M2_gang_voll": ([*_haus(hoehe=3), _q("Haus_Gang", 7, -1, 0, 19, 1, 3)], .08, True),
    "M3_niedrig": ([_q("Haus", -6, -4, 0, 6, 4, 2.4), KASTEN], .2, True),
    "M3_schmal": ([_q("Haus", -10, -1, 0, 10, 1, 3), KASTEN], .2, True),
    "M4_terrasse": ([*TERRASSE, *_hoch(_haus(), 3)], .33, False),
    "hof_mit_tor": ([*_haus(-5, -5, 5, 5, 3), *_ring(15, 3, 3)], .2, True),
    "bad_frei_garage": ([*OFFEN, _q("Haus_Bad", -3, -2, 0, 2, 2, 3), GARAGE], .2, True),
    "klein_im_hof": ([*_haus(-3, -3, 3, 3, 3), *_ring(10, 3)], .33, False),
    "nachbar_im_hof": ([*_haus(), *_um([(n.replace("Haus", "Neben"), a, b) for n, a, b in _haus(-4, -4, 4, 4, 3)], 30), *_um(_ring(9, 2.6), 30)], .33, False),
    "zwei_geschosse": ([*_haus(-20, -15, 20, 20, 3), *_hoch(_haus(), 3.3)], .08, True),
}


@ohne_blender
@pytest.mark.parametrize("richtung", RICHTUNGEN)
@pytest.mark.parametrize("gelaende", [False, True])
@pytest.mark.parametrize("was", LAGEN)
def test_das_haus_steht_ganz_im_bild_und_die_zahl_stimmt(tmp_path, was, gelaende, richtung):
    teile, mindestens, lang = LAGEN[was]
    if was == "M4_terrasse" and gelaende:
        mindestens = .2     # Die Augenhöhe zählt ab dem Gelände (A1609): Man steht unten vor der Stützmauer.
    bericht = _rechne(tmp_path, [*teile, *([GELAENDE] if gelaende else [])], richtung, haus_gross=True)
    anteil, am_rand = _gezaehlt(bericht)
    befund = bericht["kamera"]["haus_im_bild"]
    assert anteil >= mindestens, befund
    assert befund["anteil"] == pytest.approx(anteil, abs=.03)
    assert not am_rand or lang and kameras.SATZ_ANGESCHNITTEN in befund["satz"]
    assert befund["genuegt"] or "füllt nur" in befund["satz"]
    if was == "M3_niedrig":
        assert befund["satz"].startswith(kameras.SATZ_KEIN_KLARES_HAUS)


@ohne_blender
@pytest.mark.parametrize("richtung", RICHTUNGEN)
def test_ein_gang_am_haus_wird_nur_mit_satz_angeschnitten(tmp_path, richtung):
    """Haus und Gang zusammen füllen von Süden und Norden ganz keine 20 % (A1714)."""
    bericht = _rechne(tmp_path, [*_haus(), *_gang()], richtung, haus_gross=True)
    anteil, am_rand = _gezaehlt(bericht)
    assert am_rand and .2 <= anteil <= .25
    assert bericht["kamera"]["haus_im_bild"]["satz"] == f"{kameras.SATZ_ANGESCHNITTEN} Von Westen stünde es ganz im Bild."


@ohne_blender
def test_ein_anbau_ohne_dach_steht_im_bild_und_zaehlt_nicht_mit(tmp_path):
    bericht = _rechne(tmp_path, [*_haus(), *FLUEGEL], "s", haus_gross=True)
    anteil, am_rand = _gezaehlt(bericht)
    befund = bericht["kamera"]["haus_im_bild"]
    assert .2 <= befund["anteil"] <= anteil + .01
    assert not am_rand or kameras.SATZ_ANGESCHNITTEN in befund["satz"]


@ohne_blender
def test_fehlt_eine_mauer_im_bild_sagt_es_der_satz(tmp_path):
    bericht = _rechne(tmp_path, [*_haus(), _q("Mauer", 7, -5, 0, 25, -4.7, 3)], "s", haus_gross=True)
    assert kameras.SATZ_MAUER_FEHLT in bericht["kamera"]["haus_im_bild"]["satz"]


HOF_AM_HAUS = [_q("Hof_W", -7, -20, 0, -6.7, -5, 3), _q("Hof_S", -7, -20, 0, 7, -19.7, 3),
               _q("Hof_O", 6.7, -20, 0, 7, -5, 3)]
MAUER_AN = _q("Mauer_an", 7, -5, 0, 25, -4.7, 3)
ZEILE = [t for i in range(4) for t in _haus(-24 + 12 * i, -5, -12 + 12 * i, 5)]


@ohne_blender
@pytest.mark.parametrize("gelaende", [False, True])
@pytest.mark.parametrize("was,richtung,mindestens", [
    # Eine freie Mauer vor der Kamera füllt das Bild und ist kein Haus.
    ("hof_hinter_wand", "s", .2), ("hof_hinter_wand", "sSE", .2),
    # Die niedrigere Mauer am Haus macht mit der Hofmauer einen Ring: ganz im Bild bliebe vom Haus fast nichts.
    ("mauer_im_hof", "s", .06), ("zeile_im_hof", "s", .19), ("zeile_im_hof", "nNW", .19), ("garten_und_quermauer", "s", .25)])
def test_eine_niedrige_mauer_verdraengt_das_haus_nicht(tmp_path, was, richtung, mindestens, gelaende):
    teile = {"hof_hinter_wand": [*_haus(), *HOF_AM_HAUS, _q("Wand", -40, -22, 0, 40, -21.6, 5)],
             "mauer_im_hof": [*_haus(), MAUER_AN, *_ring(15, 3)], "zeile_im_hof": [*ZEILE, *_ring(15, 3)],
             "garten_und_quermauer": [*_haus(), *HOF_AM_HAUS, _q("Quer_S", -25, -20, 0, 25, -19.7, 3),
                                      _q("Quer_O", 24.7, -20, 0, 25, 15, 3)]}[was]
    bericht = _rechne(tmp_path, [*teile, *([GELAENDE] if gelaende else [])], richtung, haus_gross=True)
    anteil, _ = _gezaehlt(bericht)
    befund = bericht["kamera"]["haus_im_bild"]
    assert anteil >= mindestens and befund["anteil"] == pytest.approx(anteil, abs=.03), befund


def test_angeschnitten_nur_wenn_es_ganz_keine_zwanzig_prozent_fuellt():
    """Ganz 21 %: Es bleibt ganz, auch wenn die Kamera davor angeschnitten 30 % zeigte (A1714)."""
    box = [[-7, -5, 0], [25, 5, 3]]
    kamera = kameras.kamerasatz(box, kuerzel=("s",), seitenverhaeltnis=1.0, ausschnitt=True)["kameras"][0]
    assert kamera["ausschnitt"]

    def stelle(ganz):
        def messen(auge, blick_auf, shift_mm):
            return ganz if kameras.ecken_im_bild(auge, blick_auf, box, shift_mm=shift_mm, seitenverhaeltnis=1.0,
                                                 bildrand=1.0)["passt"] else .30
        return kameras.haus_ins_bild(kamera, box, messen)
    assert stelle(.21)["kamera"]["vollstaendig"] and stelle(.21)["haus_im_bild"]["satz"] == ""
    assert stelle(.19)["kamera"]["ausschnitt"]
    assert kameras.SATZ_ANGESCHNITTEN in stelle(.19)["haus_im_bild"]["satz"]


@ohne_blender
@pytest.mark.parametrize("richtung", ["s", "nNW"])
def test_ein_treppenturm_am_haus_ohne_dach_schneidet_es_nicht_an(tmp_path, richtung):
    teile = [*WEIT, _q("Haus_Turm", -9, -7, 0, -5, -3, 8), GARAGE]
    anteil, rand = _gezaehlt(_rechne(tmp_path, teile, richtung, haus_gross=True))
    assert anteil >= .2 and not rand


@ohne_blender
@pytest.mark.parametrize("richtung", ["s", "nNW"])
def test_gemeldet_wird_das_haus_und_nicht_die_mauer_daran(tmp_path, richtung):
    bericht = _rechne(tmp_path, [*_haus(), *HOF_AM_HAUS, *_ring(15, 3), GARAGE], richtung, haus_gross=True)
    anteil, _ = _gezaehlt(bericht)
    befund = bericht["kamera"]["haus_im_bild"]
    assert befund["anteil"] == pytest.approx(anteil, abs=.03) and (befund["genuegt"] or befund["satz"]), befund


@ohne_blender
@pytest.mark.parametrize("richtung,dazu", [("s", []), ("s", [MAST]), ("nNW", [MAST])], ids=["allein", "mast", "mast_nord"])
def test_mauern_am_haus_machen_es_nicht_zum_langen_riegel(tmp_path, richtung, dazu):
    """Ein langer Riegel darf angeschnitten sein (Entscheid 75), ein Haus mit Garten davor nicht."""
    bericht = _rechne(tmp_path, [*_haus(), *HOF_AM_HAUS, GELAENDE, *dazu], richtung, haus_gross=True)
    anteil, rand = _gezaehlt(bericht)
    assert anteil >= .2 and not rand, bericht["kamera"]["haus_im_bild"]


@ohne_blender
def test_fuellt_eine_weggelassene_mauer_das_bild_wird_neu_gerechnet(tmp_path):
    """Die Mauer läuft mitten vor dem Haus auf die Kamera zu: Von Süden wäre fast so viel Mauer im Bild wie Haus."""
    bericht = _rechne(tmp_path, [*_haus(), _q("Mauer", 0, -45, 0, .3, -5, 3)], "s", haus_gross=True)
    befund = bericht["kamera"]["haus_im_bild"]
    assert befund["richtung"] != "s" and _gezaehlt(bericht)[0] >= .28
    assert befund["anteil"] == pytest.approx(_gezaehlt(bericht)[0], abs=.03)


# ------------------------------------------------------------------------------------------------- Ohne Blender

def _alles(teile, **dazu):
    return kameras.haus_und_mauern([_zellen(a, b) for _, a, b in teile], **dazu)


def _soll(teile):
    return {z for _, a, b in teile for z in _zellen(a, b)}


GRUND = {"mit Gelände": lambda x, y: 0.0, "ohne Gelände": None}


@pytest.mark.parametrize("boden", GRUND.values(), ids=GRUND)
@pytest.mark.parametrize("haus", [[*OFFEN, *WC], [*OFFEN, *BAD], [*OFFEN, *KERN], [*OFFEN, *TURM], [*MIT_TUER, *WC],
                                  [*_haus(hoehe=3), *_gang()], [*_haus(), *_gang(1.4)], [*_haus(), *_gang(2.6)]],
                         ids=["wc", "bad", "kern", "turm", "tuer", "gang", "gang_schmal", "gang_breit"])
def test_im_zweifel_bleibt_es_beim_haus(haus, boden):
    alles = _alles([*haus, GARAGE], boden=boden)
    assert alles["klar"] and _soll(haus) <= set(alles["zellen"]) | set(alles["zweifel"])
    assert not alles["mauern"]


def test_sicher_ist_nur_die_niedrigere_freie_mauer():
    haus = _soll(_haus())
    for mauern in (_ring(15, 3), _ring(15, 3, 3), [_q("Mauer", 7, -5, 0, 25, -4.7, 3)]):
        alles = _alles([*_haus(), *mauern])
        assert set(alles["zellen"]) == haus and alles["mauern"] and not alles["zweifel"]
    gleich_hoch = _alles([*_haus(hoehe=3), _q("Mauer", 7, -5, 0, 25, -4.7, 3)])
    assert gleich_hoch["zweifel"] and not gleich_hoch["mauern"]
    fluegel = _alles([*_haus(), *FLUEGEL])
    assert _soll(FLUEGEL) <= set(fluegel["zellen"]) | set(fluegel["zweifel"]) and not fluegel["mauern"]
    kurz = _alles([*_haus(), _q("Mauer", 7, -5, 0, 13, -4.7, 3)])
    assert not kurz["mauern"] and not kurz["zweifel"], "kürzer als eine Mauer"
    hoch = _alles([*_haus(), _q("Wand", 7, -5, 0, 25, -4.7, 4.6)])
    assert not hoch["mauern"] and not hoch["zweifel"], "höher als eine Mauer"


@pytest.mark.parametrize("boden", GRUND.values(), ids=GRUND)
def test_hinter_einer_niedrigeren_mauer_liegt_ab_200_zellen_ein_hof(boden):
    haus = _soll(_haus())
    for mauern in ([*_ring(15, 3), MAUER_AN], [_q("Hof_W", -7, -28, 0, -6.7, -5, 3), _q("Hof_S", -7, -28, 0, 7, -27.7, 3),
                                              _q("Hof_O", 6.7, -28, 0, 7, -5, 3)]):
        alles = _alles([*_haus(), *mauern], boden=boden)
        assert set(alles["zellen"]) == haus and alles["mauern"] and not alles["zweifel"]
    # Aussenwände ohne Dach an einem Treppenturm: Die Fläche darin ist noch ein Raum.
    raum = [*WEIT, _q("Haus_Turm", -9, -7, 0, -5, -3, 8)]
    alles = _alles([*raum, GARAGE], boden=boden)
    assert _soll(raum) <= set(alles["zellen"]) | set(alles["zweifel"]) and not alles["mauern"]
    # Gleich hoch wie das Haus bleibt auch die Mauer um eine grosse Fläche unsicher.
    alles = _alles([*_haus(hoehe=3), *_haus(7, -10, 37, 10, 3, dach=False)], boden=boden)
    assert not alles["mauern"]


def test_unsicher_ist_nur_das_stueck_um_die_flaeche():
    quer = [_q("Quer_S", -25, -20, 0, 25, -19.7, 3), _q("Quer_O", 24.7, -20, 0, 25, 15, 3)]
    alles = _alles([*_haus(), *HOF_AM_HAUS, *quer])
    assert set(alles["zweifel"]) == _soll(HOF_AM_HAUS) - _soll(_haus())
    assert _soll(quer[1:]) <= set(alles["mauern"])


def test_ein_ring_ist_nur_sicher_eine_hofmauer_wenn_darin_ein_haus_steht():
    klein, bad = _haus(-3, -3, 3, 3, 3), [_q("Haus_Bad", -3, -2, 0, 2, 2, 3)]
    assert _alles([*klein, *_ring(10, 3)])["hof"], "weiter weg, als ein Raum breit ist"
    assert _alles([*_haus(-4, -4, 4, 4, 3), *_ring(9, 2.6)])["hof"], "gross und mit Dach"
    assert _alles([*klein, *_ring(8, 2.6)])["hof"], "so gross ist kein Bad"
    assert _alles([*_haus(-4, -4, 4, 4, 6, dach=False), *_ring(9, 3)])["hof"], "gross und höher"
    assert _alles([*_haus(-5, -5, 5, 5, 3, dach=False), *_ring(12, 3)])["hof"], "weit weg, auch ohne Dach"
    assert not _alles([*_haus(-5, -5, 5, 5, 8), *_ring(12, 4.6)])["hof"], "so hoch ist keine Hofmauer"
    for haus in ([*OFFEN, *bad], [*bad, *_ring(6, 3)], [*_haus(-5, -5, 5, 5, 3, dach=False), *_ring(9, 3)]):
        alles = _alles(haus)
        assert _soll(haus) <= set(alles["zellen"]) and not alles["hof"], "das können die Aussenwände sein"


def test_dicker_als_eine_mauer_oder_gedeckt_ist_keine():
    teile = [*_haus(), _q("Anbau", 7, -1, 0, 25, 1, 3)]
    assert _alles(teile)["mauern"], "aus den Zellen allein ist es nicht zu sehen"
    assert _alles(teile, stelle=lambda z, fuss: (0.3, False))["mauern"]
    assert not _alles(teile, stelle=lambda z, fuss: (1.0, False))["mauern"]
    assert not _alles(teile, stelle=lambda z, fuss: (0.3, True))["mauern"]
    assert not _alles(teile, mauern_zaehlen=True)["mauern"]


def test_eine_terrasse_ist_kein_geschoss():
    oben = _hoch(_haus(), 3)
    alles = _alles([*TERRASSE, *oben], boden=lambda x, y: 0.0)
    assert set(alles["zellen"]) == _soll(oben)
    geschoss = [*_haus(-20, -15, 20, 20, 3), *_hoch(_haus(), 3.3)]
    assert set(_alles(geschoss, boden=lambda x, y: 0.0)["zellen"]) == _soll(geschoss)
    deck = [_q("Deck", -20, -15, 2.8, 20, 20, 3), *_hoch(_haus(), 3),
            *[_q(f"St{i}{j}", -19 + 9 * i, -14 + 8 * j, 0, -18.6 + 9 * i, -13.6 + 8 * j, 2.8) for i in range(5) for j in range(5)]]
    assert _soll(deck[:1]) <= set(_alles(deck, boden=lambda x, y: 0.0)["zellen"]), "ein Parkdeck"


def test_die_decke_eines_geschosses_ist_kein_gelaende():
    waende = [(a, b) for _, a, b in _haus(-20, -15, 20, 20, 3, dach=False)]
    assert kameras.ist_decke(((-20, -15, 3), (20, 20, 3.3)), waende)
    assert not kameras.ist_decke(((-60, -60, 3), (60, 60, 3.3)), waende), "ein Garten über dem Keller"
    assert not kameras.ist_decke(((-20, -15, -.3), (20, 20, 0)), waende), "eine Bodenplatte"


def test_ohne_klares_haus_wird_nur_gesucht_wo_nichts_zu_sehen_ist():
    kamera = kameras.kamerasatz(([-40, -22, 0], [40, 5, 9]), kuerzel=("s",), seitenverhaeltnis=1.0)["kameras"][0]

    def stelle(vorher, **dazu):
        return kameras.haus_ins_bild(kamera, [[-40, -22, 0], [40, 5, 9]],
                                     lambda auge, *_: vorher if auge == kamera["auge"] else .4, klar=False, **dazu)
    assert stelle(.02)["kamera"] is kamera and stelle(.019, nur_messen=True)["kamera"] is kamera
    aus = stelle(.019)
    assert aus["haus_im_bild"]["nachgestellt"] and aus["haus_im_bild"]["satz"].startswith(kameras.SATZ_KEIN_KLARES_HAUS)


def test_knapp_unter_der_grenze_wird_die_naechste_richtung_versucht():
    """Bisher 19 %, aus derselben Richtung höchstens 20,5 %, aus einer anderen 30 %."""
    box = [[-7, -5, 0], [7, 5, 9]]
    kamera = kameras.kamerasatz(box, kuerzel=("s",), seitenverhaeltnis=1.0)["kameras"][0]

    def messen(auge, *_):
        return .19 if auge == kamera["auge"] else .205 if abs(auge[0]) < 8 and auge[1] < 0 else .30
    befund = kameras.haus_ins_bild(kamera, box, messen)["haus_im_bild"]
    assert befund["anteil"] == .3 and befund["richtung"] != "s"


def test_was_im_haus_steht_liegt_nicht_daneben():
    stufen = kameras.hausgruppen([(a, b) for _, a, b in [*WEIT, *TURM, GARAGE]])
    assert stufen and all(s["weggelassen"] == 1 and s["box"][1][2] == 8 for s in stufen)


@ohne_blender
@pytest.mark.parametrize("richtung", ["s", "nNW"])
def test_bekannte_grenze_ein_grosser_fluegel_ohne_dach_gilt_als_hof(tmp_path, richtung):
    """20 mal 30 m, 3 m hoch, ohne Dach und Innenwand: im Bild angeschnitten, und der Satz sagt, was hilft."""
    fluegel = [(n.replace("Haus", "Fluegel"), a, b) for n, a, b in _haus(4, -10, 34, 10, 3, dach=False)]
    bericht = _rechne(tmp_path, [*_haus(-4, -4, 4, 4), *fluegel], richtung, haus_gross=True)
    anteil, rand = _gezaehlt(bericht)
    assert anteil >= .25 and not rand, "das Haus selbst steht ganz im Bild"
    satz = bericht["kamera"]["haus_im_bild"]["satz"]
    assert satz.endswith(kameras.SATZ_MAUER_FEHLT) and "von Hand" in kameras.SATZ_MAUER_FEHLT
    # Nur der Ausschnitt richtet sich nicht nach der Mauer: Sie bleibt im Modell und im Bild.
    farben = {tuple(e["farbe_srgb_8bit"]) for e in bericht["material_id_tabelle"] if e["name"].startswith("Fluegel")}
    bild = Image.open(bericht["material_id_png"]).convert("RGB")
    assert sum(n for n, f in bild.getcolors(1 << 24) if f in farben) > .01 * bild.size[0] * bild.size[1]


def test_der_satz_zur_mauer_steht_auf_der_seite_am_bild(server):  # noqa: F811
    eintrag = {"bild": "a.png", "herkunft": {"haus_im_bild": {"satz": kameras.SATZ_MAUER_FEHLT}}}
    assert server._haus_im_bild(eintrag, True, True)["standpunkt_satz"] == kameras.SATZ_MAUER_FEHLT
