"""A1640 im Rahmen von A1595: Die Suche nach freier Sicht kennt dasselbe Haus wie der Bildausschnitt.

Was am Haus hängt, ist nicht alles Haus: Hofmauer und Schuppen an der Mauer können es verstellen. Und wer ausweicht,
schneidet das Haus nicht an und steht am Hang weiter 1,7 m über dem Boden.
"""
from __future__ import annotations

import pytest
from PIL import Image
from test_a1588_haus_fuellt_das_bild import _eintrag, server  # noqa: F401
from test_a1595_am_hang import BLOCK, _gelaende, _hoehe, _q
from test_a1596_augenhoehe import _flaechen_glb
from test_multipass import ohne_blender

from aiimaging import bericht_pdf, glbbox, haustreue, kameras, seams


def _hof(a=13, b=20, h=2, tor=0):
    """Eine Hofmauer südlich vom Haus, an dessen Nordecken angebaut."""
    sued = _q(-a, -b, 0, a, -b + .3, h) if not tor else _q(-a, -b, 0, -tor, -b + .3, h) + _q(tor, -b, 0, a, -b + .3, h)
    return [*sued, *_q(-a, -b + .3, 0, -a + .3, 5, h), *_q(a - .3, -b + .3, 0, a, 5, h),
            *_q(-a, 4.7, 0, -6, 5, h), *_q(6, 4.7, 0, a, 5, h)]


def _bild(tmp_path, netze, z, richtung, haus="Haus"):
    """``(Kamera, Anteil des Hauses, Pixel des Hauses am Bildrand)``, gezählt im Kennfarbenbild."""
    glb = _flaechen_glb(tmp_path / "m.glb", {**netze, "gelaende": _gelaende(z)})
    b = seams.glb_zu_multipass(glb, tmp_path / "aus", up_axis="Y", aufloesung=128, samples=1, beauty=False,
                               material_id=True, kamera=richtung, haus_gross=True,
                               kamera_huellbox=glbbox.rahmungsbox(glb, up_axis="Y")["box"])
    farben = {tuple(e["farbe_srgb_8bit"]) for e in b["material_id_tabelle"] if e["name"] == haus}
    bild = Image.open(b["material_id_png"]).convert("RGB")
    (breite, hoehe), px = bild.size, bild.load()
    voll = [(x, y) for x in range(breite) for y in range(hoehe) if px[x, y] in farben]
    return b["kamera"], len(voll) / (breite * hoehe), sum(x in (0, breite - 1) or y in (0, hoehe - 1) for x, y in voll)


GARAGE = _q(40, -3, -10, 46, 3, 3)
# Name: Netze, Steigung in Prozent, wohin es fällt, Richtung, was davor steht.
LAGEN = {
    "Schuppen im Hof": ({"Haus": BLOCK, "Mauer": _hof(), "Schuppen": _q(-1.6, -16, 0, -.6, -15, 3)}, 0, "tal", "s"),
    # Hier läge die nächste freie Stelle näher am Haus und schnitte es an.
    "Schmaler Schuppen im Hof": ({"Haus": BLOCK, "Mauer": _hof(), "Schuppen": _q(-1.53, -15.9, 0, -.53, -14.9, 3)},
                                 0, "tal", "s"),
    "Schuppen an der Hofmauer": (
        {"Haus": BLOCK, "Mauer": _hof(), "Schuppen": _q(-1.6, -16, 0, -.6, -15, 3) + _q(-13, -16, 2.6, -1.6, -15.8, 3)},
        0, "tal", "s"),
    "Nachbarhaus am Hang": ({"Haus": BLOCK, "Garage": GARAGE, "Nachbar": _q(-9, -16, -4, -1.3, -13, 11)}, 20, "berg", "s"),
    "Schuppen am Hang": ({"Haus": BLOCK, "Garage": GARAGE, "Schuppen": _q(-1.5, -16, 2, -.7, -15.2, 6.5)}, 20, "berg", "s"),
}


@ohne_blender
@pytest.mark.parametrize("name", LAGEN)
def test_wer_ausweicht_zeigt_das_ganze_haus_auf_augenhoehe(tmp_path, name):
    netze, prozent, wohin, richtung = LAGEN[name]
    z = _hoehe(prozent, wohin)
    k, anteil, am_rand = _bild(tmp_path, netze, z, richtung)
    assert k["ausgewichen_m"] > 1.0
    davor = "Nachbar" if "Nachbar" in name else "Schuppen"
    assert f"«{davor}»" in k["im_koerper"] and k["im_koerper"] in k["warnungen"]
    assert am_rand == 0 and anteil >= .25
    assert 1.6 <= k["auge"][2] - z(*k["auge"][:2]) <= 1.8
    # Die Zahl im Bericht gilt für den neuen Standpunkt, und die Hilfsangaben der Suche stehen nicht darin.
    assert k["haus_im_bild"]["anteil"] == pytest.approx(anteil, abs=.04) and "rahmen" not in k


@ohne_blender
def test_auch_die_hofmauer_kann_das_haus_verstellen(tmp_path):
    """Sie hängt am Haus. Bisher galt sie darum als Teil davon, und die Kamera blieb hinter ihr stehen."""
    netze = {"Haus": BLOCK, "Mauer": _hof(tor=3), "Schuppen": _q(9, -15.2, 0, 12, -14, 7)}
    k, anteil, am_rand = _bild(tmp_path, netze, _hoehe(0, "tal"), "sSE")
    assert "«Mauer»" in k["im_koerper"] and k["ausgewichen_m"] > 1.0
    assert am_rand == 0 and anteil >= .4


# ───────────────────────────────────────────────────────────── die Rechnung dazu

@pytest.mark.parametrize("vorher, anteil, fehlt, genuegt, satz", [
    ("", .4, False, True, ""),
    ("Weg.", .4, True, True, "Weg. " + kameras.SATZ_MAUER_FEHLT),
    ("Weg. " + kameras._satz_zu_klein(12) + " " + kameras.SATZ_MAUER_FEHLT, .4, False, True, "Weg."),
    ("Weg. " + kameras._satz_zu_klein(12), .175, None, False, "Weg. " + kameras._satz_zu_klein(17)),
    (kameras.SATZ_MAUER_FEHLT, .3, None, True, kameras.SATZ_MAUER_FEHLT),
])
def test_zahl_und_satz_gelten_fuer_den_neuen_standpunkt(vorher, anteil, fehlt, genuegt, satz):
    befund = {"anteil": .12, "genuegt": False, "satz": vorher, "richtung": "s"}
    assert kameras.haus_befund_nachher(befund, anteil, fehlt) == {
        "anteil": anteil, "genuegt": genuegt, "satz": satz, "richtung": "s"}


# ───────────────────────────────────────────────────────────── A1588 und A1592 am selben Bild

def test_der_kurze_grund_wiederholt_die_stufe_nicht(server):  # noqa: F811
    grund = f"{haustreue.KOPF[haustreue.UNSICHER]} {haustreue.GRUND_FORM_UNKLAR}"
    eintrag = _eintrag(grund, anwendbar=False)
    eintrag["herkunft"]["messung"]["stufe"] = haustreue.UNSICHER
    assert bericht_pdf.kurzer_grund(eintrag) == haustreue.GRUND_FORM_UNKLAR
    b = server._bild_fuer_die_flaeche(eintrag)
    assert b["stufe"] == haustreue.UNSICHER and b["kurz"] == haustreue.GRUND_FORM_UNKLAR and b["satz"] == grund
