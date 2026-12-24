"""A1640 «Nichts verstellt das Haus»: Ein Körper dicht vor der Kamera verdeckt nicht das halbe Bild.

Zuerst die Rechnung in ``kameras``, dann derselbe Weg durch das echte Blender. Alle Szenen sind erfunden.
"""
from __future__ import annotations

import math

import pytest

from aiimaging import kameras, seams
from test_a1596_augenhoehe import HAUS, _flaechen_glb, _hang, _platte, _quader
from test_a1604_kamera_steht_frei import EBENE, _rechne, echt

BOX = [list(HAUS[0]), list(HAUS[1])]
EIGENES = {"Wand": _quader(*HAUS), "gelaende": EBENE}


# ───────────────────────────────────────────────────────────── was ein Gebäude ist

def _h(x0, y0, z0, x1, y1, z1):
    return (x0, y0, z0), (x1, y1, z1)


def test_was_sich_beruehrt_ist_ein_gebaeude():
    a, b, c, d, e = kameras.gebaeude([_h(0, 0, 0, 4, 4, 3), _h(20, 0, 0, 24, 4, 3), _h(4.05, 0, 0, 8, 4, 3),
                                      _h(0, 0, 3, 8, 4, 6), _h(0, 0, 8, 4, 4, 9)])
    assert a == c == d and len({a, b, e}) == 3
    assert kameras.gebaeude([]) == []


def test_viele_teile_sind_schnell_geordnet():
    huellen = [_h(x, y, 0, x + 1, y + 1, 3) for x in range(0, 200, 2) for y in range(0, 200, 2)]
    assert len(set(kameras.gebaeude(huellen))) == len(huellen) == 10_000


RUNDUM = [_h(-40, -40, 0, 40, 40, 2)]


@pytest.mark.parametrize("name, huellen, ohne, haupt, moeglich", [
    ("Haus und Schuppen", [_h(0, 0, 0, 12, 10, 8), _h(20, 0, 0, 24, 3, 3)], None, 0, {0}),
    ("zwei Häuser", [_h(0, 0, 0, 12, 10, 8), _h(20, 0, 0, 32, 10, 12)], None, 1, {0, 1}),
    ("die Kamera steckt im grösseren", [_h(0, 0, 0, 12, 10, 8), _h(20, 0, 0, 32, 10, 12)], 1, 0, {0}),
    ("die Kamera steckt im einzigen", [_h(0, 0, 0, 12, 10, 8)], 0, 0, {0}),
    ("eine Mauer rund ums Haus", [_h(0, 0, 0, 12, 10, 8)] + RUNDUM, None, 0, {0, 1}),
    ("nichts da", [], None, None, set()),
])
def test_welches_haus_das_eigene_ist(name, huellen, ohne, haupt, moeglich):
    flaechen = [640.0 if h in RUNDUM else 2 * (a * b + (a + b) * c) for h in huellen
                for a, b, c in [[o - u for u, o in zip(*h)]]]
    assert kameras.eigenes_haus(huellen, list(range(len(huellen))), flaechen, ohne=ohne) == (haupt, moeglich)


@pytest.mark.parametrize("name, huellen, soll", [
    ("Himmelskugel", [_h(-200, -200, -200, 200, 200, 200), _h(-6, -5, 0, 6, 5, 8)], True),
    ("Zimmer mit Möbel", [_h(-6, -5, 0, 6, 5, 3), _h(1, 1, 0, 3, 3, 1)], False),
    ("Haus mit Kern", [_h(-6, -5, 0, 6, 5, 8), _h(-2, -2, 0, 2, 2, 8)], False),
    ("allein", [_h(-6, -5, 0, 6, 5, 8)], False),
])
def test_eine_himmelskugel_ist_kein_haus(name, huellen, soll):
    assert kameras.ist_himmel(huellen, 0) is soll


# ───────────────────────────────────────────────────────────── wohin die Kamera ausweicht

STAND = dict(auge=(0.0, -24.0, 1.7), blick_auf=(0.0, 0.0, 1.7), shift_mm=4.0, bbox=BOX, brennweite_mm=28.0,
             seitenverhaeltnis=1.6)


def test_die_naechste_stelle_kommt_zuerst_und_zeigt_das_ganze_haus():
    stellen = list(kameras.ausweichstellen(**STAND))
    wege = [math.dist(s["auge"][:2], STAND["auge"][:2]) for s in stellen]
    assert len(stellen) > 40 and max(wege) > 8 and wege == pytest.approx(sorted(wege), abs=0.001)
    vorher = kameras.flaechenanteil(STAND["auge"], STAND["blick_auf"], BOX, shift_mm=4.0, brennweite_mm=28.0,
                                    seitenverhaeltnis=1.6)
    for s in stellen:
        lage = dict(shift_mm=s["shift_mm"], brennweite_mm=28.0, seitenverhaeltnis=1.6)
        assert s["auge"][2] == s["blick_auf"][2] == 1.7
        assert kameras.ecken_im_bild(s["auge"], s["blick_auf"], BOX, **lage)["passt"]
        assert kameras.flaechenanteil(s["auge"], s["blick_auf"], BOX, **lage) >= 0.9 * vorher
        assert math.dist(s["auge"][:2], s["blick_auf"][:2]) == pytest.approx(s["abstand_m"])


def test_die_augenhoehe_folgt_dem_boden_und_ein_fester_abstand_bleibt():
    stellen = list(kameras.ausweichstellen(**STAND, boden=lambda x, y: 0.1 * x, abstand_fest=True))
    assert stellen and {round(s["abstand_m"], 6) for s in stellen} == {24.0}
    for s in stellen:
        assert s["auge"][2] == pytest.approx(1.7 + 0.1 * s["auge"][0])


def test_was_ganz_im_bild_war_wird_nicht_angeschnitten():
    """Bei einem Objektiv, das das Haus knapp ganz zeigt, fällt jede nähere Stelle weg."""
    def passt(mm):
        return kameras.ecken_im_bild(STAND["auge"], STAND["blick_auf"], BOX, shift_mm=4.0, brennweite_mm=mm,
                                     seitenverhaeltnis=1.6)["passt"]
    eng = 0.95 * max(mm for mm in (n / 4 for n in range(80, 240)) if passt(mm))
    stellen = list(kameras.ausweichstellen(**{**STAND, "brennweite_mm": eng}))
    assert stellen and min(s["abstand_m"] for s in stellen) >= 24.0
    assert all(kameras.ecken_im_bild(s["auge"], s["blick_auf"], BOX, shift_mm=s["shift_mm"], brennweite_mm=eng,
                                     seitenverhaeltnis=1.6)["passt"] for s in stellen)


# ───────────────────────────────────────────────────────────── durch das echte Blender

def _schuppen(kamera, weit, halb=1.5, tief=0.5, hoch=3.0):
    """Ein Körper auf der Blicklinie, ``weit`` Meter vor dem Auge."""
    a, z = kamera["auge"], kamera["blick_auf"]
    w = math.dist(a[:2], z[:2])
    x, y = (a[i] + (z[i] - a[i]) / w * weit for i in range(2))
    return _quader((x - halb, y - tief, 0), (x + halb, y + tief, hoch))


@pytest.fixture
def vorgabe(tmp_path):
    def rechne(szene, richtung="s", **k):
        return _rechne(_flaechen_glb(tmp_path / "v.glb", szene), tmp_path / "aus", kamera=richtung,
                       kamera_huellbox=BOX, **k)
    return rechne


@echt
@pytest.mark.parametrize("richtung", ["s", "nNW"])
@pytest.mark.parametrize("halb", [1.5, 3.0])
def test_echt_die_vorgabe_weicht_dem_schuppen_aus(vorgabe, richtung, halb):
    frei = vorgabe(EIGENES, richtung)
    assert "im_koerper" not in frei and "ausgewichen_m" not in frei
    kamera = vorgabe({**EIGENES, "Schuppen": _schuppen(frei, 2.5, halb)}, richtung)
    weg = math.dist(kamera["auge"][:2], frei["auge"][:2])
    assert 1.0 < weg < 11.0 and kamera["ausgewichen_m"] == pytest.approx(weg, abs=0.01)
    assert "«Schuppen»" in kamera["im_koerper"] and "neben der Vorgabe" in kamera["im_koerper"]
    assert kamera["im_koerper"] in kamera["warnungen"]
    assert kamera["auge"][2] == pytest.approx(1.7, abs=0.01) and kamera["brennweite_mm"] == frei["brennweite_mm"]
    # Der Bericht nennt die Richtung, aus der das Bild kommt.
    vorher, nachher = (math.degrees(math.atan2(*(k["auge"][i] - k["blick_auf"][i] for i in range(2)))) - k["azimut_grad"]
                       for k in (frei, kamera))
    assert nachher == pytest.approx(vorher, abs=0.05)


@echt
def test_echt_haus_und_schuppen_in_einem_netz(vorgabe):
    frei = vorgabe(EIGENES)
    kamera = vorgabe({"Alles": EIGENES["Wand"] + _schuppen(frei, 2.5), "gelaende": EBENE})
    assert kamera["ausgewichen_m"] > 1.0


@echt
@pytest.mark.parametrize("seite", [1, -1])
def test_echt_die_kamera_weicht_nicht_hinter_einen_fernen_koerper_aus(vorgabe, seite):
    """Acht Meter weiter steht auf einer Seite eine Halle: Die Kamera geht auf die andere."""
    frei = vorgabe(EIGENES)
    x, y = frei["auge"][0], frei["auge"][1] + 8.0
    halle = _quader(*zip(*(sorted(p) for p in ((x + seite * 2.8, x + seite * 12.0), (y, y + 1.0), (0.0, 7.0)))))
    kamera = vorgabe({**EIGENES, "Schuppen": _schuppen(frei, 2.5), "Halle": halle})
    assert kamera["ausgewichen_m"] > 1.0 and (kamera["auge"][0] - x) * seite < 0


@echt
def test_echt_eine_platte_am_boden_macht_den_schuppen_nicht_zum_haus(vorgabe):
    frei = vorgabe(EIGENES)
    platte = _quader((-20, -45, -0.2), (20, 10, 0.05))
    kamera = vorgabe({**EIGENES, "Platte": platte, "Schuppen": _schuppen(frei, 2.5)})
    assert kamera["ausgewichen_m"] > 1.0 and "«Schuppen»" in kamera["im_koerper"]


@echt
def test_echt_am_hang_bleibt_die_augenhoehe(vorgabe):
    hang = _hang(-60, -6, 60, 6)
    frei = vorgabe({**EIGENES, "gelaende": hang})
    a = frei["auge"]
    teil = _quader((a[0] - 1.5, a[1] + 2, -9), (a[0] + 1.5, a[1] + 3, a[2] + 1.5))
    kamera = vorgabe({**EIGENES, "gelaende": hang, "Schuppen": teil})
    assert kamera["ausgewichen_m"] > 1.0
    assert 1.6 <= kamera["auge"][2] - kamera["gelaende_am_standpunkt_z"] <= 1.8


@echt
@pytest.mark.parametrize("name", ["ein Pfosten", "fern"])
def test_echt_wer_wenig_verdeckt_oder_fern_steht_aendert_nichts(vorgabe, name):
    frei = vorgabe(EIGENES)
    teil = _schuppen(frei, 2.5, 0.1, 0.1) if name == "ein Pfosten" else _schuppen(frei, 8.0, 2.0)
    kamera = vorgabe({**EIGENES, "Schuppen": teil})
    assert kamera["auge"] == frei["auge"] and "im_koerper" not in kamera


@echt
def test_echt_ohne_freie_stelle_wird_gerechnet_und_gesagt_was_davor_steht(vorgabe):
    """Vor jeder Stelle, an die die Kamera ausweichen könnte, steht im Bogen eine Mauer."""
    frei = vorgabe(EIGENES)
    (ax, ay, _), (zx, zy, _) = frei["auge"], frei["blick_auf"]
    mauer = []
    for teil in kameras.AUSWEICHEN_ABSTAND:
        r = math.dist((ax, ay), (zx, zy)) * teil - 2.0
        for n in range(-36, 37):
            w = math.atan2(ay - zy, ax - zx) + math.radians(n)
            x, y = zx + r * math.cos(w), zy + r * math.sin(w)
            mauer += _quader((x - 0.3, y - 0.05, 0), (x + 0.3, y + 0.05, 2.3))
    kamera = vorgabe({**EIGENES, "Mauer": mauer})
    assert kamera["auge"] == frei["auge"]
    assert "«Mauer» steht 1,9 m vor der Kamera und verdeckt" in kamera["im_koerper"]
    assert "Setze den Standpunkt von Hand" in kamera["im_koerper"]


@echt
def test_echt_ein_gesetzter_standpunkt_bleibt_und_warnt(tmp_path):
    glb = _flaechen_glb(tmp_path / "m.glb", {**EIGENES, "Schuppen": _quader((-3, -27, 0), (0.5, -26, 3))})
    kamera = _rechne(glb, tmp_path / "aus", auge=(0, -30, 1.7), blick_auf=(0, 0, 4))
    assert kamera["auge"] == [0, -30, 1.7]
    assert "«Schuppen» steht 3,0 m vor der Kamera und verdeckt" in kamera["im_koerper"]
    assert "% des Hauses. Setze den Standpunkt daneben" in kamera["im_koerper"]


NACHBARN = {**EIGENES, "Nachbar": _quader((-8, -38, -0.3), (8, -22, 9)),
            "Zweiter": _quader((-30, -38, -0.3), (-7.98, -22, 9))}
OHNE_HAUS = {
    "zwei Nachbarhäuser greifen ineinander": (NACHBARN, {"blick_auf": (-10, -30, 1.7)}),
    "nur der Schuppen im Bild": ({**EIGENES, "Schuppen": _quader((-4, -28, 0), (4, -27, 3.9))}, {}),
    "nur Himmel und Gelände im Bild": ({**EIGENES, "Himmel": [list(reversed(f)) for f in _quader(
        (-150, -150, -5), (150, 150, 150))]}, {"blick_auf": (0, -60, 0)}),
    "nur Gelände im Bild": (EIGENES, {"blick_auf": (0, -60, 0)}),
}


@echt
@pytest.mark.parametrize("name", OHNE_HAUS)
def test_echt_ohne_das_haus_gibt_es_kein_bild(tmp_path, name):
    szene, blick = OHNE_HAUS[name]
    with pytest.raises(seams.SeamError) as f:
        _rechne(_flaechen_glb(tmp_path / "m.glb", szene), tmp_path / "aus",
                **{"auge": (0, -30, 1.7), "blick_auf": (0, 0, 4), **blick})
    satz = kameras.satz_zum_standpunkt(f.value)
    assert satz == kameras.satz_ohne_haus("Schuppen" if "Schuppen" in name else None)


@echt
def test_echt_ist_das_eigene_haus_unklar_wird_gerechnet_und_gewarnt(tmp_path):
    """Zwei gleich grosse Häuser, im Bild steht nur eines."""
    glb = _flaechen_glb(tmp_path / "m.glb", {**EIGENES, "Zweites": _quader((30, -5, 0), (42.2, 5, 8))})
    kamera = _rechne(glb, tmp_path / "aus", auge=(0, -30, 1.7), blick_auf=(0, 0, 4))
    assert kamera["im_koerper"] == kameras.warnung_haus_unklar()


@echt
def test_echt_ein_fernes_haus_faellt_nicht_durch_das_raster(tmp_path):
    glb = _flaechen_glb(tmp_path / "m.glb", {"Wand": _quader((-1, -1, 0), (1, 1, 3)), "gelaende": _platte(-600, -600, 600, 600, 0)})
    kamera = _rechne(glb, tmp_path / "aus", auge=(3, -500, 1.7), blick_auf=(0, 0, 1.7))
    assert "im_koerper" not in kamera


# ───────────────────────────────────────────────────────────── Runde 2: im Zweifel gibt es ein Bild

def _schale(x0, y0, x1, y1, h):
    """Ein Haus aus Flächen ohne Wandstärke, die Seiten nach innen gedreht wie im Zimmer."""
    return [list(reversed(f)) for f in _quader((x0, y0, 0), (x1, y1, h))]


KLEIN = {"Wand": _quader((-4, -4, 0), (4, 4, 4.5)), "Dach": _quader((-4.4, -4.4, 4.5), (4.4, 4.4, 4.75)),
         "Tuer": _quader((0.4, -4.06, 0), (1.5, -3.99, 2.1)), "gelaende": EBENE}
MOEBEL = {"Tisch": _quader((1, 1, 0.01), (3, 2, 0.8)), "Schrank": _quader((-5.5, 3, 0.01), (-4, 4.5, 2.2))}
EINGANG = {"auge": (-1.5, -8.4, 1.7), "blick_auf": (0, 0, 2)}
ZIMMER = {"auge": (-3, -3, 1.6), "blick_auf": (4, 4, 1.2)}
IM_HAUS = {"Haus": _schale(-6, -5, 6, 5, 3), **MOEBEL, "gelaende": EBENE}
MIT_BILD = {
    "Eingang, grosses Haus dahinter": ({**KLEIN, "Nachbar": _quader((-10, 14, 0), (10, 28, 15))}, EINGANG),
    "Haus aus 4 m, grosses Haus dahinter": ({**EIGENES, "Block": _quader((-10, 15, 0), (10, 30, 15))},
                                            {"auge": (0, -9, 1.7), "blick_auf": (0, 0, 3)}),
    "Zimmer, Schopf im Garten": ({**IM_HAUS, "Schopf": _quader((15, -5, 0), (18, -2, 2.4))}, ZIMMER),
    "Zimmer, gleich grosses Nachbarhaus": ({**IM_HAUS, "Nachbar": _quader((30, -5, 0), (42, 5, 3))}, ZIMMER),
    "Zimmer, viel grösseres Nachbarhaus": ({**IM_HAUS, "Nachbar": _quader((30, -5, 0), (50, 15, 16))}, ZIMMER),
    "in der eigenen Wand, Nachbarhaus": (
        {"Wand_1": _quader((-6, -5, 0), (6, -4.4, 3)), "Wand_2": _quader((-6, 4.4, 0), (6, 5, 3)),
         "Wand_3": _quader((5.4, -4.4, 0), (6, 4.4, 3)), "Decke": _quader((-6, -5, 3), (6, 5, 3.3)),
         "Querwand": _quader((0.5, -4.8, 0), (0.8, 4.4, 3)), "Nachbar": _quader((30, -5, 0), (50, 15, 16)),
         "gelaende": EBENE}, {"auge": (0.65, -4.95, 1.7), "blick_auf": (0.65, 0, 1.7)}),
    "kleines Haus weit weg, grosses hinter der Kamera": (
        {"Wand": _quader((-2.5, -2, 0), (2.5, 2, 3)), "Block": _quader((-30, -640, 0), (30, -610, 25)),
         "gelaende": _platte(-700, -700, 700, 700, 0)}, {"auge": (3, -500, 1.7), "blick_auf": (0, 0, 1.7)}),
}


@echt
@pytest.mark.parametrize("name", MIT_BILD)
def test_echt_steht_ein_haus_im_bild_wird_nie_abgewiesen(tmp_path, name):
    szene, stand = MIT_BILD[name]
    kamera = _rechne(_flaechen_glb(tmp_path / "m.glb", szene), tmp_path / "aus", **stand)
    assert kamera["auge"] == list(stand["auge"]) and "ausgewichen_m" not in kamera


@echt
def test_echt_ist_das_verdeckende_selbst_ein_haus_sagt_der_satz_beides(tmp_path):
    szene, stand = MIT_BILD["Eingang, grosses Haus dahinter"]
    satz = _rechne(_flaechen_glb(tmp_path / "m.glb", szene), tmp_path / "aus", **stand)["im_koerper"]
    assert "des grössten Gebäudes" in satz and "dein Haus, stimmt das Bild" in satz


@echt
def test_echt_im_zimmer_steht_nur_der_satz_zum_koerper(tmp_path):
    szene, stand = MIT_BILD["Zimmer, viel grösseres Nachbarhaus"]
    assert _rechne(_flaechen_glb(tmp_path / "m.glb", szene), tmp_path / "aus", **stand)["im_koerper"] == \
        kameras.warnung_im_koerper("Haus")


@echt
def test_echt_eine_fassade_vor_der_wand_ist_dasselbe_haus(tmp_path):
    """Die Fassadenfläche steht 14 cm vor der Wand, und kein Dach verbindet beide."""
    glb = _flaechen_glb(tmp_path / "m.glb", {**EIGENES, "Fassade": _quader((-6.2, -5.17, -0.1), (6.2, -5.14, 8.3))})
    assert "im_koerper" not in _rechne(glb, tmp_path / "aus", auge=(0, -30, 1.7), blick_auf=(0, 0, 4))


@echt
@pytest.mark.parametrize("name, teil", [
    ("Schopf", _quader((-1.5, -28.5, 0), (1.5, -25.5, 9))),
    ("Hecke", _quader((-30, -28, 0), (30, -24, 2.1))),
])
def test_echt_was_sicher_kein_haus_ist_ersetzt_keines(tmp_path, name, teil):
    """Zu dünn, zu klein oder zu niedrig für ein Haus: Verdeckt es alles, bleibt die Absage."""
    blick = {"blick_auf": (0, -26, 1.0), "brennweite": 120}
    glb = _flaechen_glb(tmp_path / "m.glb", {**EIGENES, name: teil})
    with pytest.raises(seams.SeamError) as f:
        _rechne(glb, tmp_path / "aus", auge=(0, -30, 1.7), **blick)
    assert kameras.satz_zum_standpunkt(f.value) == kameras.satz_ohne_haus(name)


@echt
@pytest.mark.parametrize("name, teil", [
    ("Mauer", _quader((-30, -27, 0), (30, -26.8, 9))), ("Schuppen", _quader((-4, -28, 0), (4, -27, 4)))])
def test_echt_was_hoch_und_lang_ist_gibt_ein_bild_mit_satz(tmp_path, name, teil):
    """Seit A1730: An den Massen ist eine solche Mauer von einer Fassade nicht zu unterscheiden."""
    glb = _flaechen_glb(tmp_path / "m.glb", {**EIGENES, name: teil})
    satz = _rechne(glb, tmp_path / "aus", auge=(0, -30, 1.7), blick_auf=(0, 0, 4))["im_koerper"]
    assert satz.startswith(f"«{name}» steht") and "Ist es dein Haus, stimmt das Bild" in satz


@pytest.mark.parametrize("huelle, soll", [
    (_h(0, 0, 0, 4, 4, 2.4), True), (_h(0, 0, 0, 12, 10, 8), True), (_h(0, 0, 0, 3, 3, 2.4), False),
    (_h(0, 0, 0, 60, 0.3, 3), False), (_h(0, 0, 0, 30, 4, 2.0), False)])
def test_was_ein_haus_sein_kann(huelle, soll):
    assert kameras.kann_haus_sein(huelle) is soll
