"""Gegenlesen A1730, Runde 2: Ein Anbau greift knapp ins Zimmer, im Garten steht eine hohe Mauer."""
import pytest

from aiimaging import kameras, seams
from test_a1596_augenhoehe import _quader
from test_a1604_kamera_steht_frei import echt
from test_a1640_freie_sicht import _schale
from test_a1730_im_zweifel import _kamera


@echt
@pytest.mark.parametrize("tief", [.1, .3])
def test_echt_die_mauer_im_garten_macht_das_eigene_zimmer_nicht_zum_nachbarhaus(tmp_path, tief):
    szene = {"Haus": _schale(-6, -5, 6, 5, 3), "Anbau": _quader((-3, 5 - tief, 0), (4, 12, 3)),
             "Mauer": _quader((20, -20, 0), (20.3, 20, 4.5))}
    stand = {"auge": (0, -2, 1.7), "blick_auf": (0, 5, 1.7)}
    assert _kamera(tmp_path, szene, stand) == kameras.warnung_im_koerper("Haus")


@echt
def test_echt_eine_dicke_bodenplatte_ist_kein_zimmer(tmp_path):
    """Sie gehört zu keinem Gebäude und ragt doch in den Nachbarn, in dem die Kamera steckt. Das eigene Haus
    steht daneben und ist nicht im Bild: Abgewiesen wird wie ohne Platte."""
    szene = {"Nachbar": _schale(-6, -5, 6, 5, 3), "Platte": _quader((-9, -8, 0), (9, 8, .4)),
             "Haus": _quader((40, -6, 0), (56, 6, 9))}
    with pytest.raises(seams.SeamError, match="nicht im Bild"):
        _kamera(tmp_path, szene, {"auge": (0, -2, 1.7), "blick_auf": (0, 5, 1.)})
