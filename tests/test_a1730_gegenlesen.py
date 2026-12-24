"""Gegenlesen A1730: Eine hohe Mauer im Modell nimmt keinem Zimmer und keinem kleinen Haus das Bild."""
import pytest

from aiimaging import kameras
from test_a1596_augenhoehe import _quader
from test_a1640_freie_sicht import EIGENES, _schale
from test_a1604_kamera_steht_frei import echt
from test_a1730_im_zweifel import NACHBAR, ZIMMER, _kamera

ZIMMERHAUS = {"Haus": _schale(-6, -5, 6, 5, 3), "Kamin": _quader((2, 2, 0), (2.6, 2.6, 5))}
BUNGALOW = {"Haus": _quader((-5, -4, 0), (5, 4, 3))}
FREI = {"auge": (0, -18, 1.7), "blick_auf": (0, 0, 1.7)}


@echt
@pytest.mark.parametrize("dazu", [
    {"Mauer": _quader((20, -2.5, 0), (20.3, 2.5, 4))}, {"Mauer": _quader((20, -20, 0), (20.3, 20, 4.5))},
    {"Nachbar": NACHBAR}])
def test_echt_zimmer_mit_kamin_behaelt_sein_bild(tmp_path, dazu):
    assert _kamera(tmp_path, {**ZIMMERHAUS, **dazu}, ZIMMER) == kameras.warnung_im_koerper("Haus")


@echt
@pytest.mark.parametrize("lang, hoch", [(60, 6), (80, 5), (100, 5)])
def test_echt_ein_bungalow_bleibt_neben_einer_langen_mauer_das_haus(tmp_path, lang, hoch):
    mauer = _quader((-lang / 2, -60, 0), (lang / 2, -59.7, hoch))
    assert _kamera(tmp_path, {**BUNGALOW, "Mauer": mauer}, FREI) is None


@echt
def test_echt_eine_mauer_von_der_stirn_kommt_nicht_ohne_satz(tmp_path):
    szene = {**EIGENES, "Mauer": _quader((-.1, -140, 0), (.1, -80, 9))}
    assert _kamera(tmp_path, szene, {"auge": (0, -30, 1.7), "blick_auf": (0, -60, 1.7)})


@echt
def test_echt_steht_ein_haus_im_bild_heisst_es_nicht_nur_mauer(tmp_path):
    szene = {"Haus": _quader((-4, -4, 0), (4, 4, 5)), "Mauer": _quader((-30, 25, 0), (30, 25.3, 6)),
             "Nachbar": _quader((-15, -90, 0), (15, -60, 25))}
    assert _kamera(tmp_path, szene, {"auge": (0, -20, 1.7), "blick_auf": (0, 0, 2.5)}) == kameras.warnung_haus_unklar()
