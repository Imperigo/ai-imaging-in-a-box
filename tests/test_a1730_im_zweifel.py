"""A1730 «Im Zweifel kommt das Bild»: Steht ein Gebäude im Bild, wird ein gesetzter Standpunkt nicht abgewiesen.

Gefahren wird der Weg durch das echte Blender. Alle Szenen sind erfunden.
"""
from __future__ import annotations

import pytest

from aiimaging import kameras, kette, seams
from test_a1596_augenhoehe import _flaechen_glb, _quader
from test_a1604_kamera_steht_frei import EBENE, _rechne, echt
from test_a1640_freie_sicht import EIGENES, _h, _schale

NACHBAR = _quader((30, -5, 0), (50, 15, 16))
ZIMMER = {"auge": (-3, -3, 1.6), "blick_auf": (4, 4, 1.2)}


def _leer(vor, hoch=3.0):
    """Ein Haus aus Flächen ohne Möbel. Tür und Fenster stehen ``vor`` Meter vor der Wand."""
    return {"Haus": _schale(-6, -5, 6, 5, hoch), "Tuer": _quader((0, 5 - vor, 0), (1, 5 + vor, 2.1)),
            "Fenster": _quader((-4, -5 - vor, 0.9), (-2, -5 + vor, 2.2)), "Nachbar": NACHBAR, "gelaende": EBENE}


FASSADE, GARAGE = _quader((-6, 0, 0), (6, 0.4, 8)), _quader((-2, 3, 0), (2, 7, 2.4))
KLEINER = _quader((-5, 20, 0), (5, 30, 5))
NAH = {"auge": (0, -4, 1.7), "blick_auf": (0, 0, 2.5)}
WEIT = {"auge": (0, -12, 1.7), "blick_auf": (0, 0, 2.5)}


def _kamera(tmp_path, szene, stand):
    kamera = _rechne(_flaechen_glb(tmp_path / "m.glb", {"gelaende": EBENE, **szene}), tmp_path / "aus", **stand)
    assert kamera["auge"] == list(stand["auge"]) and "ausgewichen_m" not in kamera
    return kamera.get("im_koerper")


# ───────────────────────────────────────────────────────────── Satz 1: das leere Zimmer
@echt
@pytest.mark.parametrize("vor", [0.04, 0.2, 0.3])
def test_echt_aus_dem_leeren_zimmer_kommt_das_bild(tmp_path, vor):
    assert _kamera(tmp_path, _leer(vor), ZIMMER) == kameras.warnung_im_koerper("Haus")


@echt
def test_echt_ein_treppenkern_im_zimmer_ist_kein_zweites_haus(tmp_path):
    """So gross wie ein Haus, steht aber im Zimmer: Im Bild sind nur die Wand und der Kern."""
    szene = {"Haus": _schale(-6, -5, 6, 5, 3), "Kern": _quader((1, 0, 0), (5, 4, 2.9)), "Nachbar": NACHBAR}
    assert _kamera(tmp_path, szene, ZIMMER) == kameras.warnung_im_koerper("Haus")


@echt
def test_echt_eine_hohe_wand_ist_kein_zimmer(tmp_path):
    """Die Kamera steckt in einer 5 m hohen Wand des eigenen Hauses und sieht dessen Halle."""
    szene = {"Wand_1": _quader((-6, -5, 0), (6, -4.4, 5)), "Wand_2": _quader((-6, 4.4, 0), (6, 5, 5)),
             "Wand_3": _quader((5.4, -4.4, 0), (6, 4.4, 5)), "Decke": _quader((-6, -5, 5), (6, 5, 5.3)),
             "Querwand": _quader((0.5, -4.8, 0), (0.8, 4.4, 5)), "Nachbar": NACHBAR}
    assert "steht mitten in" in _kamera(tmp_path, szene, {"auge": (0.65, -4.95, 1.7), "blick_auf": (0.65, 0, 1.7)})


# ───────────────────────────────────────────────────────────── Satz 2: der schmale Bau
@pytest.mark.parametrize("huelle, soll", [
    (_h(0, 0, 0, 12, 0.4, 8), True), (_h(0, 0, 0, 0.4, 5, 4), True), (_h(0, 0, 0, 12, 2.9, 6), True),
    (_h(0, 0, 0, 60, 0.3, 3.9), False), (_h(0, 0, 0, 4.9, 0.4, 9), False)])
def test_was_hoch_und_lang_ist_kann_ein_haus_sein(huelle, soll):
    assert kameras.kann_haus_sein(huelle) is soll


SCHMAL = {
    "Fassade vor Garage": ({"Fassade": FASSADE, "Garage": GARAGE}, None),
    "schmales Haus vor Garage": ({"Haus": _quader((-1.4, 0, 0), (1.4, 12, 7)),
                                  "Garage": _quader((-1.2, 14, 0), (1.2, 19, 2.4))}, None),
    "Fassade vor Nachbarhaus": ({"Fassade": FASSADE, "Nachbar": KLEINER}, "Fassade"),
    "Bau von 2,9 m vor Nachbarhaus": ({"Bau": _quader((-6, 0, 0), (6, 2.9, 6)), "Nachbar": KLEINER}, "Bau"),
}


@echt
@pytest.mark.parametrize("name", SCHMAL)
def test_echt_der_schmale_bau_hat_aus_der_naehe_ein_bild(tmp_path, name):
    szene, davor = SCHMAL[name]
    satz = _kamera(tmp_path, szene, NAH)
    if davor is None:
        assert satz is None
    else:
        assert satz.startswith(f"«{davor}» steht 4,0 m vor der Kamera") and "Ist es dein Haus, stimmt das Bild" in satz


@echt
@pytest.mark.parametrize("name", SCHMAL)
def test_echt_aus_12_m_fehlt_nicht_das_groesste_gebaeude(tmp_path, name):
    szene, davor = SCHMAL[name]
    satz = _kamera(tmp_path, szene, WEIT)
    assert satz == (None if davor is None else kameras.warnung_nur_schmaler_bau(davor))
    assert satz is None or "grösste" not in satz


@echt
def test_echt_eine_hohe_mauer_neben_dem_haus_nimmt_ihm_nicht_den_platz(tmp_path):
    """Die Mauer wiegt mehr als das Haus und steht nicht im Bild. Das Haus steht frei, also braucht es keinen Satz."""
    szene = {**EIGENES, "Mauer": _quader((-60, 40, 0), (60, 40.3, 9))}
    assert _kamera(tmp_path, szene, {"auge": (-30, 0, 1.7), "blick_auf": (0, 0, 4), "brennweite": 60}) is None


# ───────────────────────────────────────────────────────────── Runde 2: eine hohe Mauer im Modell
MAUERN = {"5 mal 4 m": _quader((20, -2.5, 0), (20.3, 2.5, 4)), "40 mal 4,5 m": _quader((20, -20, 0), (20.3, 20, 4.5)),
          "keine, ein Nachbarhaus": NACHBAR}
RAGT = {"Kamin": _quader((2, 2, 0), (2.6, 2.6, 5)), "Treppenkern": _quader((1, 0, 0), (5, 4, 6)),
        "Balkonplatte": _quader((-2, 3, 2.2), (4, 6.5, 2.4))}


@echt
@pytest.mark.parametrize("mauer", MAUERN)
@pytest.mark.parametrize("teil", RAGT)
def test_echt_das_zimmer_behaelt_sein_bild(tmp_path, teil, mauer):
    """Ein Teil des Hauses steht im Zimmer und ragt weit darüber hinaus. Die Mauer steht nicht im Bild."""
    szene = {"Haus": _schale(-6, -5, 6, 5, 3), teil: RAGT[teil], "Weit weg": MAUERN[mauer]}
    assert _kamera(tmp_path, szene, ZIMMER) == kameras.warnung_im_koerper("Haus")


BUNGALOW = {"Haus": _quader((-5, -4, 0), (5, 4, 3))}


@echt
@pytest.mark.parametrize("lang, hoch", [(60, 6), (80, 5), (100, 5)])
def test_echt_ein_bungalow_bleibt_neben_einer_langen_mauer_das_haus(tmp_path, lang, hoch):
    mauer = _quader((-lang / 2, -60, 0), (lang / 2, -59.7, hoch))
    assert _kamera(tmp_path, {**BUNGALOW, "Mauer": mauer}, {"auge": (0, -18, 1.7), "blick_auf": (0, 0, 1.7)}) is None


@echt
def test_echt_zeigt_das_bild_statt_des_bungalows_nur_die_mauer_steht_es_da(tmp_path):
    szene = {**BUNGALOW, "Mauer": _quader((-50, 20, 0), (50, 20.3, 5))}
    satz = _kamera(tmp_path, szene, {"auge": (0, 40, 1.7), "blick_auf": (0, 20, 2.5)})
    assert satz and "«Mauer»" in satz


@echt
def test_echt_eine_mauer_von_der_stirn_kommt_nicht_ohne_satz(tmp_path):
    szene = {**EIGENES, "Mauer": _quader((-.1, -140, 0), (.1, -80, 9))}
    satz = _kamera(tmp_path, szene, {"auge": (0, -30, 1.7), "blick_auf": (0, -60, 1.7)})
    assert satz == kameras.warnung_haus_unklar()


@echt
def test_echt_steht_ein_haus_im_bild_heisst_es_nicht_nur_mauer(tmp_path):
    szene = {"Haus": _quader((-4, -4, 0), (4, 4, 5)), "Mauer": _quader((-30, 25, 0), (30, 25.3, 6)),
             "Nachbar": _quader((-15, -90, 0), (15, -60, 25))}
    assert _kamera(tmp_path, szene, {"auge": (0, -20, 1.7), "blick_auf": (0, 0, 2.5)}) == kameras.warnung_haus_unklar()


@pytest.mark.parametrize("lang, tief, soll", [(6, 7.5, False), (7, 7, True), (10, 8, True), (4, 12, True)])
def test_auf_so_viel_grund_steht_keine_garage(lang, tief, soll):
    assert kameras.groesser_als_garage(_h(0, 0, 0, lang, tief, 3)) is soll


# ───────────────────────────────────────────────────────────── Satz 4: was abgewiesen bleibt
ABSAGE = {
    "Gartenmauer von 3,9 m": ("Mauer", _quader((-30, -27, 0), (30, -26.8, 3.9))),
    "Garage dicht davor": ("Garage", _quader((-1.4, -28, 0), (1.4, -23, 2.6))),
}


@echt
@pytest.mark.parametrize("fall", ABSAGE)
def test_echt_was_sicher_kein_haus_ist_bleibt_eine_absage(tmp_path, fall):
    name, teil = ABSAGE[fall]
    stand = {"auge": (0, -30, 1.7), "blick_auf": (0, -26, 1.3), "brennweite": 85}
    with pytest.raises(seams.SeamError) as f:
        _kamera(tmp_path, {**EIGENES, name: teil}, stand)
    assert kameras.satz_zum_standpunkt(f.value) == kameras.satz_ohne_haus(name)


@echt
def test_echt_im_nachbarhaus_aus_einem_koerper_bleibt_die_absage(tmp_path):
    """Der Kamin auf dem Dach gehört zum selben Netz und macht aus dem Körper kein Zimmer."""
    nachbar = _quader((-8, -38, 0), (8, -22, 9)) + _quader((2, -30, 9), (3, -29, 10.5))
    with pytest.raises(seams.SeamError):
        _kamera(tmp_path, {**EIGENES, "Nachbar": nachbar}, {"auge": (0, -30, 1.7), "blick_auf": (0, -10, 1.7)})


# ───────────────────────────────────────────────────────────── Satz 3: der Zwischenspeicher
def test_die_kamera_ist_einmal_weitergezaehlt():
    """Einmal für A1588, A1595, A1640 und A1714. Den Weg durch die Mappe fährt test_a1403_alte_mappe."""
    assert kette.FASSUNGEN[kette.ART_MULTIPASS] == 4
