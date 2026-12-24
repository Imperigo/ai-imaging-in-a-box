"""A1805 «Jedes Bauteil wird gesucht»: gemalte Häuser mit genau bekanntem Befund.

Jedes Bild ist ein Haus aus Rechtecken und Dreiecken: derselbe Aufbau einmal als Bauteilpass, einmal
als Grundrender, einmal als «KI-Bild» in anderen Farben, mit Rauschen und mit EINER Änderung.
"""
from __future__ import annotations

import math
import random
import struct
import zlib

import pytest

from aiimaging import bauteilsuche as suche

B, H = 420, 300
HIMMEL, WAND, GLAS, RAHMEN, DACH, HOLZ, BODEN = (
    (150, 170, 200), (190, 186, 178), (70, 95, 115), (60, 50, 45), (90, 60, 50), (70, 68, 66), (96, 110, 80))
#: name, art, ecken; die Reihenfolge ist die Malfolge
HAUS = {
    "Gelaende": ((0, 230), (420, 230), (420, 300), (0, 300)),
    "Wand_Sued": ((90, 110), (330, 110), (330, 230), (90, 230)),
    "Dach_Platte": ((80, 92), (340, 92), (340, 110), (80, 110)),
    "Fenster_1": ((110, 125), (160, 125), (160, 165), (110, 165)),
    "Fenster_2": ((250, 125), (310, 125), (310, 165), (250, 165)),
    "Fenster_2_Sprosse": ((278, 125), (283, 125), (283, 165), (278, 165)),
    "Vordach": ((170, 176), (300, 176), (300, 184), (170, 184)),
    "Stuetze_1": ((180, 184), (188, 184), (188, 230), (180, 230)),
    "Stuetze_2": ((282, 184), (290, 184), (290, 230), (282, 230)),
    "Kachel": ((205, 118), (207, 118), (207, 120), (205, 120)),
}
FARBE = {"Gelaende": BODEN, "Wand_Sued": WAND, "Dach_Platte": DACH, "Fenster_1": GLAS, "Fenster_2": GLAS,
         "Fenster_2_Sprosse": (225, 222, 215), "Vordach": HOLZ, "Stuetze_1": HOLZ, "Stuetze_2": HOLZ, "Kachel": RAHMEN}


def _male(formen, grund) -> list:
    bild = [grund] * (B * H)
    for ecken, farbe in formen:
        ys = [y for _, y in ecken]
        for y in range(max(0, int(min(ys))), min(H, int(max(ys)) + 1)):
            schnitt = []
            for (x0, y0), (x1, y1) in zip(ecken, [*ecken[1:], ecken[0]]):
                if (y0 <= y + 0.5) != (y1 <= y + 0.5):
                    schnitt.append(x0 + (y + 0.5 - y0) * (x1 - x0) / (y1 - y0))
            for a, b in zip(sorted(schnitt)[::2], sorted(schnitt)[1::2]):
                for x in range(max(0, round(a)), min(B, round(b))):
                    bild[y * B + x] = farbe
    return bild


def _png(ziel, bild) -> str:
    roh = b"".join(b"\0" + bytes(k for p in bild[y * B:(y + 1) * B] for k in p) for y in range(H))

    def stueck(art, d):
        return struct.pack(">I", len(d)) + art + d + struct.pack(">I", zlib.crc32(art + d))
    ziel.write_bytes(b"\x89PNG\r\n\x1a\n" + stueck(b"IHDR", struct.pack(">IIBBBBB", B, H, 8, 2, 0, 0, 0))
                     + stueck(b"IDAT", zlib.compress(roh, 1)) + stueck(b"IEND", b""))
    return str(ziel)


def _ki(formen, saat=1, himmel=(205, 190, 170)) -> list:
    """Andere Stoffe, anderes Licht, Rauschen: So weit darf sich ein KI-Bild vom Grundrender entfernen."""
    zufall = random.Random(saat)
    bild = _male([(e, tuple(round(k * w) for k, w in zip(f, (1.12, 0.98, 0.86)))) for e, f in formen], himmel)
    return [tuple(min(255, max(0, k + zufall.randint(-6, 6))) for k in p) for p in bild]


def _formen(ohne=(), **anders) -> list:
    return [(anders.get(n, e), FARBE[n]) for n, e in HAUS.items() if n not in ohne]


DACHLINIEN = [{"art": "Dachrand", "a": [0, 0, 6], "b": [13, 0, 6], "a_px": [80, 92], "b_px": [340, 92],
               "je_m": [20.0, 20.0]}]


@pytest.fixture(scope="module")
def bericht(tmp_path_factory):
    ordner = tmp_path_factory.mktemp("a1805")
    objekte = [{"name": n, "umgebung": n == "Gelaende",
                "box": [[e[0][0] / 20, 0, (230 - e[2][1]) / 20], [e[1][0] / 20, 1, (230 - e[0][1]) / 20]]}
               for n, e in HAUS.items()]
    tabelle = suche.plane_bauteile(objekte)["tabelle"]
    farben = {e["kennung"]: tuple(e["farbe_srgb_8bit"]) for e in tabelle}
    for e in tabelle:
        if e["kennung"] == "Dach_Platte":
            e["dach"] = {"form": "Flachdach", "neigung_grad": 0.0, "first_m": 6, "traufe_m": 6, "linien": DACHLINIEN}
    return {"bauteil_id_png": _png(ordner / "id.png", _male([(e, farben[n]) for n, e in HAUS.items()], (0, 0, 0))),
            "beauty_png": _png(ordner / "grund.png", _male(_formen(), HIMMEL)), "bauteil_tabelle": tabelle,
            "bauteil_grund": None, "ordner": ordner}


def _suche(bericht, formen, name="ki.png", **mehr):
    return suche.suche(_png(bericht["ordner"] / name, _ki(formen, **mehr)), bericht)


def _befund(ergebnis) -> dict:
    return {b["kennung"]: b["befund"] for b in ergebnis["bauteile"]}


def _schlecht(ergebnis) -> dict:
    return {k: b for k, b in _befund(ergebnis).items() if b in ("fehlt", "veraendert")}


def test_ein_treues_bild_besteht_und_jedes_bauteil_ist_gefunden(bericht):
    e = _suche(bericht, _formen())
    assert e["bestanden"] is True and e["erfunden"] == [] and _schlecht(e) == {}
    assert {k for k, b in _befund(e).items() if b == "gefunden"} == set(HAUS) - {"Gelaende", "Kachel"}


def test_jedes_urteil_sagt_dass_der_eigenschatten_nicht_geprueft_ist(bericht):
    """G-A1805 R4: Auch neben «bestanden» muss der Vorbehalt stehen."""
    for formen, stand in ((_formen(), True), (_formen(ohne=("Stuetze_1",)), False)):
        e = _suche(bericht, formen)
        assert e["bestanden"] is stand and "Eigenschatten sind nicht geprüft" in e["vorbehalt"]
    assert suche.suche("egal.png", {})["vorbehalt"] is None        # nicht gemessen ist schon gesagt


def test_zu_kleines_ist_nicht_messbar_und_nie_gefunden(bericht):
    for formen in (_formen(), _formen(ohne=("Kachel",))):
        b = next(b for b in _suche(bericht, formen)["bauteile"] if b["kennung"] == "Kachel")
        assert b["befund"] == "nicht_messbar" and b["grund"]


@pytest.mark.parametrize("weg", ["Fenster_1", "Fenster_2_Sprosse", "Vordach", "Stuetze_1", "Stuetze_2"])
def test_was_fehlt_wird_mit_namen_genannt(bericht, weg):
    e = _suche(bericht, _formen(ohne=(weg,)))
    assert _befund(e)[weg] == "fehlt" and e["bestanden"] is False
    assert set(_schlecht(e)) == {weg}


def test_vordach_und_stuetzen_weg(bericht):
    weg = {"Vordach", "Stuetze_1", "Stuetze_2"}
    assert _schlecht(_suche(bericht, _formen(ohne=weg))) == dict.fromkeys(weg, "fehlt")


def test_eine_versetzte_stuetze_ist_veraendert_und_nicht_weg(bericht):
    e = _suche(bericht, _formen(Stuetze_1=[(x + 6, y) for x, y in HAUS["Stuetze_1"]]))
    b = next(b for b in e["bauteile"] if b["kennung"] == "Stuetze_1")
    assert b["befund"] == "veraendert" and "weiter rechts" in b["grund"], b


def test_ein_breiteres_fenster_ist_veraendert(bericht):
    e = _suche(bericht, _formen(Fenster_1=((110, 125), (190, 125), (190, 165), (110, 165))))
    assert _schlecht(e) == {"Fenster_1": "veraendert"}


@pytest.mark.parametrize("neu, art, an", [
    ([(((185, 125), (230, 125), (230, 165), (185, 165)), GLAS)], "Öffnung", "Wand_Sued"),
    ([(((110, 180), (150, 180), (150, 230), (110, 230)), (250, 220, 150))], "Öffnung", "Wand_Sued"),
    ([(((133, 125), (138, 125), (138, 165), (133, 165)), (225, 222, 215))], "Fensterteilung", "Fenster_1"),
])
def test_erfundenes_wird_mit_ort_genannt(bericht, neu, art, an):
    e = _suche(bericht, _formen() + neu)
    assert e["bestanden"] is False
    assert [(f["art"], f["an"]) for f in e["erfunden"]] == [(art, an)], e["erfunden"]
    x0, y0, x1, y1 = e["erfunden"][0]["kasten"]
    soll = neu[0][0]
    assert soll[0][0] - 3 <= x0 and x1 <= soll[1][0] + 3 and soll[0][1] - 3 <= y0 and y1 <= soll[2][1] + 3
    assert an in e["erfunden"][0]["ort"]


def test_eine_erfundene_stuetze_vor_einem_fenster_wird_genannt(bericht):
    """Die Stütze ist so dunkel wie das Glas: Ihre Kante ist nur über und unter dem Fenster klar."""
    e = _suche(bericht, _formen() + [(((130, 112), (137, 112), (137, 200), (130, 200)), (66, 88, 108))])
    assert ("Stütze", "Wand_Sued") in {(f["art"], f["an"]) for f in e["erfunden"]}, e["erfunden"]


@pytest.mark.parametrize("anbau", [((332, 170), (372, 176), (372, 230), (332, 230)),
                                   ((50, 168), (88, 160), (88, 230), (50, 230))])
def test_ein_anbau_neben_der_wand_wird_genannt(bericht, anbau):
    e = _suche(bericht, _formen() + [(anbau, (215, 205, 190))])
    assert e["bestanden"] is False
    assert [(f["art"], f["an"]) for f in e["erfunden"]] == [("Volumen", "Wand_Sued")], e["erfunden"]


def _krone(mitte_x, unten, oben, halb, saat):
    """Ein unregelmässiger Umriss aus Laub, hell und dunkel gefleckt."""
    zufall = random.Random(saat)
    links, rechts, hoch = [], [], max(1, unten - oben)
    for y in range(oben, unten, 4):
        w = halb * math.sin(math.pi * min(0.95, 0.12 + (y - oben) / hoch * 0.85)) ** 0.5
        links.append((mitte_x - w + zufall.randint(-4, 4), y))
        rechts.append((mitte_x + w + zufall.randint(-4, 4), y))
    aus = [((*links, *reversed(rechts)), (70, 105, 55))]
    for _ in range(40):
        x, y = zufall.randint(mitte_x - halb // 2, mitte_x + halb // 2), zufall.randint(oben + 8, unten - 12)
        f = zufall.randint(-25, 40)
        aus.append((((x, y), (x + 7, y + 2), (x + 5, y + 8), (x - 2, y + 6)), (70 + f, 105 + f, 55 + f // 2)))
    return aus


@pytest.mark.parametrize("was, saat", [(w, n) for w in ("baum rechts", "baum links", "hecke", "baumreihe dahinter")
                                       for n in range(4)] + [("baumreihe dahinter", n) for n in (8, 9, 12, 22)])
def test_erfundene_baeume_und_hecken_sind_kein_bauteil(bericht, was, saat):
    """Das Modell hat keine Bäume mehr, die KI malt sie frei neben das Haus (O-20261224-09)."""
    if was == "hecke":
        zufall = random.Random(saat)
        oben = [(x, 196 + zufall.randint(-4, 4)) for x in range(333, 416, 5)]
        gruen = [((*oben, (415, 234), (333, 234)), (60, 95, 50))]
        formen = _formen() + gruen + _krone(374, 232, 192, 36, saat)
    elif was == "baumreihe dahinter":
        formen = [f for x in (60, 130, 210, 290, 365) for f in _krone(x, 200, 60 + (x * 7 + saat * 11) % 25, 48, saat + x)]
        formen += _formen()
    else:
        x = 376 if was == "baum rechts" else 46
        stamm = ((x - 4, 170), (x + 4, 170), (x + 5, 236), (x - 5, 236))
        formen = _formen() + [(stamm, (80, 62, 45))] + _krone(x, 182, 70, 42, saat)
    e = _suche(bericht, formen)
    assert e["erfunden"] == [] and _schlecht(e) == {}, (e["erfunden"], _schlecht(e))


@pytest.mark.parametrize("x", [362, 372, 384])
def test_ein_kastenbaum_mit_gerader_unterkante_ist_kein_anbau(bericht, x):
    """Zwischen Stamm und Wand geht der Garten weiter; nur die Krone reicht gerade bis zum Haus."""
    krone, stamm = ((334, 108), (406, 108), (406, 160), (334, 160)), ((x - 4, 160), (x + 4, 160), (x + 4, 232), (x - 4, 232))
    e = _suche(bericht, _formen() + [(stamm, (80, 62, 45)), (krone, (70, 105, 55))])
    assert e["erfunden"] == [] and _schlecht(e) == {}, (e["erfunden"], _schlecht(e))


@pytest.mark.parametrize("breite", [200, 1600, 3200])
def test_gesucht_wird_im_ganzen_himmel_und_neben_dem_haus_ueber_den_freien_rand(breite):
    """Freigegeben sind bis 47 Bildpunkte, bei «Haus halten» der ganze Himmel."""
    hoehe = 300
    ids = [0] * (breite * hoehe)
    for y in range(280, 290):
        ids[y * breite + breite // 2] = 1
    x0, y0, x1, y1 = suche._kasten(ids, {1}, breite, hoehe)
    seite = max(48, round(0.03 * breite))
    assert y0 == 0 and y1 == 300 and x0 <= max(0, breite // 2 - seite) and x1 >= min(breite, breite // 2 + seite)
    assert suche._kasten(ids, {1}, breite, hoehe, 0) == (breite // 2, 280, breite // 2 + 1, 290)


@pytest.mark.parametrize("dach", [((80, 12), (340, 12), (340, 93), (80, 93)), ((210, 14), (340, 14), (340, 93), (210, 93))])
def test_ein_hoch_aufgesetztes_geschoss_faellt_durch(bericht, dach):
    """Höher als die Suche am Dachrand reicht: ein ganzes oder halbes Geschoss mehr."""
    grund_r = suche.LINIE_SUCHE
    try:
        suche.LINIE_SUCHE = 0.2                            # im kleinen Probebild sonst schon in der ersten Suche
        e = _suche(bericht, [(dach, (215, 205, 190))] + _formen())
    finally:
        suche.LINIE_SUCHE = grund_r
    b = next(b for b in e["bauteile"] if b["kennung"] == "Dach_Platte")
    assert b["befund"] == "veraendert" and "darüber" in b["grund"] and e["bestanden"] is False


def test_baum_und_pfosten_neben_dem_haus_sind_kein_anbau(bericht):
    baum = [(((345, 215), (362, 150), (379, 215)), (90, 150, 80)), (((358, 215), (366, 215), (366, 235), (358, 235)),
                                                                (80, 60, 40))]
    pfosten = [(((60, 170), (66, 170), (66, 235), (60, 235)), (70, 68, 66))]
    e = _suche(bericht, _formen() + baum + pfosten)
    assert e["bestanden"] is True and e["erfunden"] == [], e["erfunden"]


@pytest.mark.parametrize("was", ["schatten", "schlagschatten", "spiegelung", "textur", "fuge"])
def test_schatten_spiegelung_und_textur_sind_nicht_erfunden(bericht, was):
    formen = _formen()
    dunkel = tuple(round(k * 0.6) for k in WAND)
    heller = tuple(min(255, round(k * 1.5)) for k in GLAS)
    formen += {
        "schatten": [(((90, 110), (330, 110), (330, 122), (90, 118)), dunkel)],
        "schlagschatten": [(((195, 110), (215, 110), (215, 176), (195, 176)), dunkel)],
        "spiegelung": [(((110, 125), (160, 125), (160, 140), (110, 146)), heller)],
        "textur": [(((92, y), (108, y), (108, y + 1), (92, y + 1)), (170, 160, 150)) for y in range(112, 230, 4)]
        + [(((192, y), (246, y), (246, y + 1), (192, y + 1)), (170, 160, 150)) for y in range(112, 174, 4)],
        "fuge": [(((215, 110), (216, 110), (216, 176), (215, 176)), (150, 146, 140))],
    }[was]
    if was in ("schatten", "schlagschatten"):              # der Schatten liegt über der Wand, unter den Fenstern
        formen = formen[:2] + formen[-1:] + formen[2:-1]
    e = _suche(bericht, formen)
    assert e["erfunden"] == [], e["erfunden"]


def _schalung(brett: int, dunkel: float, von: int, ausser=()) -> list:
    """Senkrechte Fugen über die ganze Südwand, zwei Punkte breit; ``ausser`` bleibt frei."""
    fuge = tuple(round(k * (1 - dunkel)) for k in WAND)
    return [(((x, 110), (x + 2, 110), (x + 2, 230), (x, 230)), fuge) for x in range(90 + von, 328, brett)]


def _mit_schalung(brett, dunkel, von, ohne=()) -> list:
    """Wand, dann Fugen, dann alles, was vor der Wand steht."""
    formen = _formen(ohne=ohne)
    n = 1 + formen.index((HAUS["Wand_Sued"], WAND))
    return formen[:n] + _schalung(brett, dunkel, von) + formen[n:]


SCHALUNGEN = [(8, 0.12, 0), (8, 0.25, 3), (11, 0.12, 5), (11, 0.18, 9), (14, 0.25, 6), (22, 0.18, 20), (22, 0.25, 7)]


@pytest.mark.parametrize("brett, dunkel, von", SCHALUNGEN)
def test_ein_mit_schalung_zugemaltes_fenster_ist_nie_gefunden(bericht, brett, dunkel, von):
    """Irgendeine Fuge trifft immer auf den alten Rand; sie ist kein Fenster."""
    for weg in ("Fenster_1", "Fenster_2"):
        ohne = {weg, "Fenster_2_Sprosse"} if weg == "Fenster_2" else {weg}
        e = _suche(bericht, _mit_schalung(brett, dunkel, von, ohne))
        assert _befund(e)[weg] in ("fehlt", "nicht_messbar", "veraendert"), weg


@pytest.mark.parametrize("brett, dunkel, von", SCHALUNGEN)
def test_schalung_an_einem_treuen_bild_ist_kein_befund(bericht, brett, dunkel, von):
    e = _suche(bericht, _mit_schalung(brett, dunkel, von))
    assert e["erfunden"] == [] and _schlecht(e) == {} and _befund(e)["Fenster_1"] == "gefunden"


def test_in_reinem_rauschen_wird_nichts_gefunden(bericht):
    z = random.Random(4)
    bild = [(z.randrange(256), z.randrange(256), z.randrange(256)) for _ in range(B * H)]
    e = suche.suche(_png(bericht["ordner"] / "rausch.png", bild), bericht)
    assert "gefunden" not in _befund(e).values() and e["bestanden"] is False


@pytest.mark.parametrize("x0, x1, hoch, farbe", [
    (180, 232, 40, (110, 75, 60)), (110, 162, 24, (70, 72, 75)), (80, 145, 40, (150, 140, 130)),
    (275, 340, 30, (110, 75, 60)), (240, 262, 30, (90, 60, 50))])
def test_ein_schmaler_aufbau_auf_dem_dach_wird_genannt(bericht, x0, x1, hoch, farbe):
    e = _suche(bericht, [*_formen(), (((x0, 92 - hoch), (x1, 92 - hoch), (x1, 92), (x0, 92)), farbe)])
    assert e["bestanden"] is False
    assert [(f["art"], f["an"]) for f in e["erfunden"]] == [("Volumen", "Dach_Platte")]
    k = e["erfunden"][0]["kasten"]
    assert abs(k[0] - x0) <= 4 and abs(k[2] - x1) <= 4


def test_eine_baumreihe_mit_geraden_seiten_ist_kein_aufbau(bericht):
    """Oben gezackt: eine Hecke hinter dem Dach. Ein Aufbau hat eine Oberkante."""
    zacken = [(x, 46 + (0 if (x // 9) % 2 else 14)) for x in range(130, 221, 9)]
    e = _suche(bericht, [(((130, 92), *zacken, (220, 92)), (84, 110, 60)), *_formen()])
    assert e["erfunden"] == [] and _schlecht(e) == {}


@pytest.mark.parametrize("x0", [70, 60])
def test_ein_aufbau_an_der_dachecke_vor_einem_baum_wird_genannt(bericht, tmp_path, x0):
    """Der Rand des Baums im Grundrender verdeckt die eine Kante des Aufbaus; die andere genügt."""
    baum = (((x0, 40), (84, 40), (84, 92), (78, 230), (40, 230)), (70, 120, 60))
    mit = dict(bericht, beauty_png=_png(tmp_path / "grund.png", _male([baum, *_formen()], HIMMEL)))
    aufbau = (((80, 60), (145, 60), (145, 92), (80, 92)), (110, 75, 60))
    ki = _png(tmp_path / "ki.png", _ki([baum, *_formen(), aufbau]))
    assert [f["art"] for f in suche.suche(ki, mit)["erfunden"]] == ["Volumen"]
    treu = _png(tmp_path / "treu.png", _ki([baum, *_formen()]))
    assert suche.suche(treu, mit)["erfunden"] == []


def test_ein_kleiner_fleck_ohne_vier_seiten_ist_kein_fenster(bericht):
    dreieck = (((180, 150), (194, 126), (208, 150)), (110, 108, 104))
    winkel = [(((180, 126), (184, 126), (184, 150), (180, 150)), (110, 108, 104)),
              (((180, 146), (208, 146), (208, 150), (180, 150)), (110, 108, 104))]
    for flecken in ([dreieck], winkel):
        e = _suche(bericht, [*_formen(), *flecken])
        assert e["erfunden"] == [] and _schlecht(e) == {}


def test_ohne_bauteilpass_und_bei_falscher_groesse_wird_nichts_behauptet(bericht, tmp_path):
    ohne = suche.suche(bericht["beauty_png"], {"bauteil_id_png": None, "bauteil_grund": "abgebrochen"})
    assert (ohne["gemessen"], ohne["bestanden"], ohne["grund"]) == (False, None, "abgebrochen")
    kaputt = tmp_path / "k.png"
    kaputt.write_bytes(b"kein Bild")
    assert suche.suche(kaputt, bericht)["gemessen"] is False
    # Eine Zeile weniger, sonst dasselbe Haus: Alles stünde am falschen Ort.
    roh = zlib.compress(b"".join(b"\0" + bytes(HIMMEL) * B for _ in range(H - 1)))
    klein = tmp_path / "klein.png"
    klein.write_bytes(b"\x89PNG\r\n\x1a\n" + b"".join(
        struct.pack(">I", len(d)) + art + d + struct.pack(">I", zlib.crc32(art + d))
        for art, d in ((b"IHDR", struct.pack(">IIBBBBB", B, H - 1, 8, 2, 0, 0, 0)), (b"IDAT", roh), (b"IEND", b""))))
    e = suche.suche(klein, bericht)
    assert e["gemessen"] is False and e["bestanden"] is None and "nicht dieselbe Grösse" in e["grund"]


def test_ein_vordach_fast_in_der_farbe_der_wand_ist_nicht_messbar(bericht):
    """Seine Kante ist da, aber schwach: weder «gefunden» noch «fehlt»."""
    fast = tuple(k - 9 for k in WAND)
    formen = [(e, fast if e == HAUS["Vordach"] else f) for e, f in _formen(ohne=("Stuetze_1", "Stuetze_2"))]
    b = next(b for b in _suche(bericht, formen)["bauteile"] if b["kennung"] == "Vordach")
    assert b["befund"] == "nicht_messbar" and "hebt sich im KI-Bild kaum" in b["grund"]


def test_eine_kurze_stuetze_hinter_der_das_fenster_liegt_wird_verbunden(bericht):
    """Über und unter dem Fenster steht je nur ein Stück Kante; erst zusammen sind sie lang genug."""
    e = _suche(bericht, _formen() + [(((130, 111), (137, 111), (137, 180), (130, 180)), GLAS)])
    assert [(f["art"], f["an"]) for f in e["erfunden"]] == [("Stütze", "Wand_Sued")], e["erfunden"]


# ------------------------------------------------------------------ Dachform

@pytest.mark.parametrize("grad_links, grad_rechts", [(30, 0), (0, 30), (30, 30)])
def test_ein_flachdach_mit_geneigter_oberkante_faellt_durch(bericht, grad_links, grad_rechts):
    """Der LoRA-Versuch vom 24.12.: Aus dem Flachdach wurde ein Schrägdach."""
    oben = ((80, 92 - grad_links), (210, 92 - 40), (340, 92 - grad_rechts)) if grad_links == grad_rechts else (
        (80, 92 - grad_links), (340, 92 - grad_rechts))
    e = _suche(bericht, _formen(Dach_Platte=(*oben, (340, 110), (80, 110))))
    b = next(b for b in e["bauteile"] if b["kennung"] == "Dach_Platte")
    assert e["bestanden"] is False and b["befund"] == "veraendert"
    assert "Flachdach" in b["grund"] and "°" in b["grund"]
    assert e["dach"][0]["form"] == "Flachdach"


def test_ein_schraegdach_auf_dem_flachdach_faellt_durch_auch_wenn_die_alte_kante_bleibt(bericht):
    e = _suche(bericht, _formen() + [(((80, 91), (210, 55), (340, 91)), (150, 80, 60))])
    b = next(b for b in e["bauteile"] if b["kennung"] == "Dach_Platte")
    assert b["befund"] == "veraendert" and "darüber" in b["grund"], b


def test_ein_dach_ohne_seine_kante_ist_nie_gefunden(bericht):
    e = _suche(bericht, _formen(ohne=("Dach_Platte",)))
    assert _befund(e)["Dach_Platte"] in ("fehlt", "veraendert")


def test_die_neigung_im_bild_wird_gemessen(bericht):
    e = _suche(bericht, _formen(Dach_Platte=((80, 92), (340, 57), (340, 110), (80, 110))))
    linie = e["dach"][0]["linien"][0]
    # 35 Bildpunkte auf 13 m bei 20 Bildpunkten je Meter: 7.7 Grad
    assert abs(linie["ist_grad"] - 7.7) < 1.0 and linie["soll_grad"] == 0.0


@pytest.mark.parametrize("hell", [(150, 80, 60), (178, 164, 156)])
def test_ein_kurzer_grat_an_der_ecke_verraet_das_walmdach(bericht, hell):
    """Der Grat ist nur ein Drittel des Dachrands lang, der First darüber verschwimmt im Himmel."""
    e = _suche(bericht, _formen() + [(((84, 91), (170, 62), (170, 91)), hell)])
    b = next(b for b in e["bauteile"] if b["kennung"] == "Dach_Platte")
    assert b["befund"] == "veraendert" and "darüber eine Kante mit" in b["grund"], b


def test_wolken_ueber_dem_dach_sind_kein_dach(bericht):
    zufall = random.Random(3)
    wolken = [(((x, y), (x + 9, y - 4), (x + 16, y + 3), (x + 6, y + 8)), (215, 200, 185))
              for x, y in ((zufall.randint(70, 330), zufall.randint(40, 80)) for _ in range(30))]
    e = _suche(bericht, wolken + _formen())
    assert _befund(e)["Dach_Platte"] == "gefunden"


# ------------------------------------------------------------------ Nicht messbar statt falsch beschuldigt

def _seite(messbar, da, schwach=0, laenge=None):
    return {"laenge": laenge or messbar, "messbar": messbar, "da": da, "schwach": schwach}


@pytest.mark.parametrize("ki, urteil", [
    ({100: 220, 101: 220, 85: 220, 86: 220, 115: 220, 116: 220}, True),       # beidseits weitere Fugen: ein Muster
    ({100: 220, 101: 220, 115: 220, 116: 220}, None),                          # nur rechts: ein neuer Rahmen daneben
    ({100: 220, 101: 220}, False),                                             # nichts Neues in der Nähe
    ({**dict.fromkeys(range(100), 200), 85: 80, 86: 80, 115: 220, 116: 220}, False)])    # trennt zwei Flächen
def test_fuge_nur_mit_muster_auf_beiden_seiten(ki, urteil):
    breite, hoehe, versatz, weit = 200, 40, 3, 12
    grund = ([200.0 if x < 100 else 60.0 for x in range(breite)] * hoehe, [0.0] * breite * hoehe)
    bild = ([float(ki.get(x, 60)) for x in range(breite)] * hoehe, [0.0] * breite * hoehe)
    orte = [y * breite + 99 for y in range(12, 28)]
    spitze = max(suche._profil(bild, orte, 1, weit)[weit - versatz:weit + versatz + 1])
    assert suche._nur_fuge(bild, grund, orte, 1, breite, hoehe, versatz, 16, spitze, 0) is urteil


@pytest.mark.parametrize("art, seiten, befund", [
    # Helles Vordach vor heller Wand: Die Kante ist da, aber schwach.
    ("Vordach", {"oben": _seite(116, 50, 66), "links": _seite(20, 20)}, "nicht_messbar"),
    ("Vordach", {"oben": _seite(116, 10), "links": _seite(20, 5)}, "fehlt"),
    ("Vordach", {"oben": _seite(116, 60), "links": _seite(20, 5)}, "veraendert"),
    # Eine einzelne kurze Kante trägt kein «verändert», der Fuss einer Stütze schon.
    ("Volumen", {"oben": _seite(193, 193), "links": _seite(16, 0)}, "gefunden"),
    ("Stütze", {"links": _seite(80, 60), "rechts": _seite(80, 60), "unten": _seite(8, 0)}, "veraendert"),
    # Nur eine Seite des Fensters ist zu messen: Dort kann auch etwas anderes stehen.
    ("Öffnung", {"rechts": _seite(90, 85)}, "nicht_messbar"),
    ("Öffnung", {"rechts": _seite(90, 85), "oben": _seite(40, 40)}, "gefunden"),
])
def test_urteil_aus_den_seiten(art, seiten, befund):
    assert suche._urteil(art, seiten, 20.0)[0] == befund


@pytest.mark.parametrize("grund", [suche.KI_SCHWACH, suche.KI_EINE_SEITE, "verdeckt", "zu klein"])
def test_was_nur_im_ki_bild_unklar_ist_laesst_das_bild_offen(bericht, monkeypatch, grund):
    echt = suche._urteil
    monkeypatch.setattr(suche, "_urteil", lambda art, *a: (
        ("nicht_messbar", grund) if art in ("Öffnung", "Vordach", "Fensterteilung") else echt(art, *a)))
    e = _suche(bericht, _formen())
    klar = grund in ("verdeckt", "zu klein")
    assert e["ungeklaert"] == ([] if klar else ["Fenster_1", "Fenster_2", "Vordach"])
    assert e["bestanden"] is (True if klar else None) and e["gemessen"] is True
    # Ein Mangel daneben geht vor: durchgefallen, nicht offen.
    e = _suche(bericht, _formen(ohne=("Stuetze_1",)))
    assert e["bestanden"] is False and e["grund"] is None


@pytest.fixture(scope="module")
def pultdach(bericht, tmp_path_factory):
    """Dasselbe Haus mit Pultdach: Die Traufe liegt rechts, der First links, die Neigung steht im Bild."""
    ordner = tmp_path_factory.mktemp("a1805_pult")
    farben = {e["kennung"]: tuple(e["farbe_srgb_8bit"]) for e in bericht["bauteil_tabelle"]}
    haus = dict(HAUS, Dach_Platte=((80, 40), (340, 92), (340, 110), (80, 110)))
    tabelle = [dict(e) for e in bericht["bauteil_tabelle"]]
    next(e for e in tabelle if e["kennung"] == "Dach_Platte")["dach"] = {
        "form": "Pultdach", "neigung_grad": 11.3, "first_m": 8.6, "traufe_m": 6, "linien": [
            {"art": "Ortgang", "a": [0, 0, 8.6], "b": [13, 0, 6], "a_px": [80, 40], "b_px": [340, 92],
             "je_m": [20.0, 20.0]}]}
    return {"bauteil_id_png": _png(ordner / "id.png", _male([(e, farben[n]) for n, e in haus.items()], (0, 0, 0))),
            "beauty_png": _png(ordner / "grund.png", _male([(e, FARBE[n]) for n, e in haus.items()], HIMMEL)),
            "bauteil_tabelle": tabelle, "bauteil_grund": None, "ordner": ordner}


@pytest.mark.parametrize("links, rechts, befund, sagt", [
    (40, 92, "gefunden", ""),
    (92, 92, "veraendert", "Pultdach"),                    # wurde flach
    (66, 92, "veraendert", "Pultdach"),                    # nur halb so steil
    (92, 40, "veraendert", "Pultdach"),                    # fällt zur anderen Seite
])
def test_ein_pultdach_wird_im_bild_gemessen(pultdach, links, rechts, befund, sagt):
    dach = ((80, links), (340, rechts), (340, 110), (80, 110))
    e = _suche(pultdach, _formen(Dach_Platte=dach))
    b = next(b for b in e["bauteile"] if b["kennung"] == "Dach_Platte")
    assert b["befund"] == befund and sagt in b["grund"], b
    assert e["bestanden"] is (befund == "gefunden")
    assert e["dach"][0]["form"] == "Pultdach"


def _satteldach(steil=2.0):
    return [[(0, 0, 3), (8, 0, 3), (8, 5, 3 + steil), (0, 5, 3 + steil)],
            [(0, 5, 3 + steil), (8, 5, 3 + steil), (8, 10, 3), (0, 10, 3)]]


@pytest.mark.parametrize("flaechen, form, neigung", [
    ([[(0, 0, 3), (8, 0, 3), (8, 6, 3), (0, 6, 3)]], "Flachdach", 0.0),
    ([[(0, 0, 3), (8, 0, 3), (8, 6, 3.1), (0, 6, 3.1)]], "Flachdach", 1.0),
    ([[(0, 0, 3), (8, 0, 3), (8, 6, 5), (0, 6, 5)]], "Pultdach", 18.4),
    (_satteldach(), "Satteldach", 21.8),
    ([[(0, 0, 3), (8, 0, 3), (4, 4, 5)], [(8, 0, 3), (8, 8, 3), (4, 4, 5)], [(8, 8, 3), (0, 8, 3), (4, 4, 5)],
      [(0, 8, 3), (0, 0, 3), (4, 4, 5)]], "andere Dachform", 26.6),
])
def test_dachform_aus_der_geometrie(flaechen, form, neigung):
    d = suche.dachform(flaechen)
    assert d["form"] == form and d["neigung_grad"] == neigung


def test_first_traufe_und_ortgang():
    d = suche.dachform(_satteldach())
    arten = [z["art"] for z in d["linien"]]
    assert (arten.count("First"), arten.count("Traufe"), arten.count("Ortgang")) == (1, 2, 4)
    assert (d["first_m"], d["traufe_m"]) == (5, 3)
    assert suche.dachform([[(0, 0, 0), (0, 0, 3), (4, 0, 3), (4, 0, 0)]]) is None      # nur Wand


def test_zwei_dachplatten_am_selben_first_sind_ein_satteldach():
    links, rechts = _satteldach()
    tabelle = [{"index": 1, "box": [[0, 0, 3], [8, 5, 5]]}, {"index": 2, "box": [[0, 5, 3], [8, 10, 5]]},
               {"index": 3, "box": [[20, 0, 3], [24, 4, 3]]}]
    suche.daecher_vermessen(tabelle, {1: [links], 2: [rechts], 3: [[(20, 0, 3), (24, 0, 3), (24, 4, 3), (20, 4, 3)]]})
    assert [t["dach"]["form"] for t in tabelle] == ["Satteldach", "Satteldach", "Flachdach"]
    assert len(tabelle[0]["dach"]["linien"]) == 4


def test_ein_dach_aus_vielen_ziegeln_hat_dieselbe_form():
    ziegel = [[(x, y, 3 + y * 0.4), (x + 1, y, 3 + y * 0.4), (x + 1, y + 1, 3.4 + y * 0.4), (x, y + 1, 3.4 + y * 0.4)]
              for x in range(8) for y in range(5)]
    d = suche.dachform(ziegel)
    assert d["form"] == "Pultdach" and len(d["linien"]) == 4


# ------------------------------------------------------------------ Bauteile aus den Objekten

def _o(name, box=((0, 0, 0), (4, 0.3, 3)), **mehr):
    return {"name": name, "box": [list(e) for e in box], **mehr}


@pytest.mark.parametrize("objekt, art", [
    (_o("Fenster_Sued_1_Glas"), "Öffnung"), (_o("Fenster_Sued_1_Sprosse_2"), "Fensterteilung"),
    (_o("Eingang_Stuetze_West"), "Stütze"), (_o("Stuetzmauer"), "Volumen"), (_o("Vordach_Platte"), "Vordach"),
    (_o("Dach_Attika"), "Dachkante"), (_o("Wand_Ost"), "Volumen"), (_o("EG_Fensterrahmen_Sued"), "Öffnung"),
    (_o("n12", kind="opening"), "Öffnung"), (_o("n13", kind="column"), "Stütze"),
    (_o("IfcWindow_ab12", ifc="IfcWindow_ab12"), "Öffnung"), (_o("Wand", umgebung=True), "Umgebung"),
    (_o("Mesh_7", box=((0, 0, 0), (0.2, 0.2, 2.6))), "Stütze"), (_o("Mesh_8", eltern=["Vordach"]), "Vordach"),
])
def test_art_eines_objekts(objekt, art):
    assert suche.art_des_objekts(objekt) == art


def test_jedes_bauteil_hat_kennung_art_lage_und_eigene_farbe():
    namen = ["Fenster_1_Rahmen", "Fenster_1_Glas", "Fenster_2_Glas", "Stuetze_1", "Stuetze_2", *(
        f"Backstein.{i:03d}" for i in range(300))]
    plan = suche.plane_bauteile([_o(n) for n in namen])
    kennungen = {e["kennung"]: e for e in plan["tabelle"]}
    assert set(kennungen) == {"Fenster_1", "Fenster_2", "Stuetze_1", "Stuetze_2", "Backstein"}
    assert kennungen["Fenster_1"]["objekte"] == 2 and kennungen["Backstein"]["objekte"] == 300
    assert plan["zuweisung"]["Fenster_1_Rahmen"] == plan["zuweisung"]["Fenster_1_Glas"]
    assert all(e["art"] and e["lage"] for e in plan["tabelle"])
    farben = {suche.farbe(n) for n in range(1, 5001)}
    assert len(farben) == 5000 and (0, 0, 0) not in farben


@pytest.fixture(scope="module")
def gross(tmp_path_factory):
    """Dasselbe Haus in der Bildgrösse des Produkts (1008 Punkte breit), wo Bretter und Rahmen fein sind."""
    ordner, f = tmp_path_factory.mktemp("a1805gross"), 2.4
    alt = (globals()["B"], globals()["H"])
    globals().update(B=1008, H=720)
    masse = {**HAUS, "Fenster_3": _rechteck(100, 180, 106, 222)}    # schmal, wie ein Fenster an der Seitenwand
    haus = {n: [(round(x * f), round(y * f)) for x, y in e] for n, e in masse.items()}
    objekte = [{"name": n, "umgebung": n == "Gelaende",
                "box": [[e[0][0] / 20, 0, (230 - e[2][1]) / 20], [e[1][0] / 20, 1, (230 - e[0][1]) / 20]]}
               for n, e in masse.items()]
    tabelle = suche.plane_bauteile(objekte)["tabelle"]
    farben = {e["kennung"]: tuple(e["farbe_srgb_8bit"]) for e in tabelle}
    ber = {"bauteil_id_png": _png(ordner / "id.png", _male([(e, farben[n]) for n, e in haus.items()], (0, 0, 0))),
           "beauty_png": _png(ordner / "grund.png", _male([(e, FARBE.get(n, GLAS)) for n, e in haus.items()], HIMMEL)),
           "bauteil_tabelle": tabelle, "bauteil_grund": None, "ordner": ordner}
    yield ber, haus
    globals().update(B=alt[0], H=alt[1])


def _rechteck(x0, y0, x1, y1):
    return ((x0, y0), (x1, y0), (x1, y1), (x0, y1))


@pytest.mark.parametrize("brett, dunkel, von", [(8, 0.25, 0), (12, 0.25, 0), (14, 0.18, 9), (15, 0.25, 9)])
def test_feine_schalung_in_produktgroesse(gross, brett, dunkel, von):
    ber, haus = gross
    fugen = [(_rechteck(x, 264, x + 2, 552), tuple(round(k * (1 - dunkel)) for k in WAND))
             for x in range(216 + von, 788, brett)]
    for weg in ((), ("Fenster_1", "Fenster_3")):
        formen = [(e, FARBE.get(n, GLAS)) for n, e in haus.items() if n not in weg]
        e = _suche(ber, [*formen[:2], *fugen, *formen[2:]], saat=brett)
        assert e["erfunden"] == []
        if weg:
            assert "gefunden" not in {_befund(e)[w] for w in weg}
        else:
            assert _schlecht(e) == {} and _befund(e)["Fenster_1"] == _befund(e)["Fenster_3"] == "gefunden"


@pytest.mark.parametrize("x, y, b, h", [(430, 310, 26, 24), (520, 330, 40, 26)])
def test_ein_kleines_neues_fenster_wird_genannt(gross, x, y, b, h):
    ber, haus = gross
    formen = [(e, FARBE.get(n, GLAS)) for n, e in haus.items()]
    e = _suche(ber, [*formen, (_rechteck(x - 2, y - 2, x + b + 2, y + h + 2), (225, 222, 215)),
                     (_rechteck(x, y, x + b, y + h), GLAS)])
    assert e["bestanden"] is False and [(f["art"], f["an"]) for f in e["erfunden"]] == [("Öffnung", "Wand_Sued")]


@pytest.mark.parametrize("was", ["zwei Striche", "leerer Rahmen", "Schmutzfahne"])
def test_striche_und_plattenfugen_sind_kein_kleines_fenster(gross, was):
    ber, haus = gross
    formen, dunkel = [(e, FARBE.get(n, GLAS)) for n, e in haus.items()], (110, 108, 104)
    teile = [_rechteck(430, 310, 434, 332), _rechteck(462, 310, 466, 332)]
    if was == "leerer Rahmen":
        teile += [_rechteck(430, 310, 466, 314), _rechteck(430, 328, 466, 332)]
    teile = [(t, dunkel) for t in teile]
    if was == "Schmutzfahne":                              # seitlich scharf, oben und unten läuft sie aus
        teile = [(_rechteck(430, y, 466, y + 1), tuple(round(k * (1 - 0.45 * min(1, (17 - abs(y - 321)) / 13)))
                                                       for k in WAND)) for y in range(305, 338)]
    e = _suche(ber, [*formen, *teile])
    assert e["erfunden"] == [] and _schlecht(e) == {}


@pytest.mark.parametrize("bemalt, genannt", [(0.0, False), (0.05, False), (0.25, True), (1.0, True)])
def test_unveraendertes_glas_heisst_nie_uebermalt(monkeypatch, bemalt, genannt):
    """Vergleichstafel, Haus am Hang, Weg E: Das Glas war gleich wie im Grundrender, nur die Wand daneben dunkler."""
    from aiimaging import fenster_bauteile
    b, h, glas, wand = 40, 20, (93, 121, 134), (20, 20, 20)
    nummern = [7 if 10 <= i % b < 30 else 1 for i in range(b * h)]
    grund = [glas if k == 7 else (60, 60, 60) for k in nummern]
    ki = [((150, 120, 80) if i % b < 10 + 20 * bemalt else (97, 118, 140)) if k == 7 else wand
          for i, k in enumerate(nummern)]
    ort = {"x0": 10, "y0": 0, "x1": 29, "y1": h - 1}
    monkeypatch.setattr(fenster_bauteile, "pruefe_indizes", lambda *a: {"bauteile": [
        {"urteil": fenster_bauteile.UEBERMALT, "art": "warm uebermalt", "lage": "Bildmitte", "ort": ort}]})
    aus = fenster_bauteile.uebermalte_oeffnungen(ki, grund, [(9, 9, 9)] * (b * h), nummern, oeffnungen={7},
                                                 umgebung=set(), glas={(9, 9, 9)}, breite=b)
    assert (7 in aus) is genannt


@pytest.mark.parametrize("bild, bleibt", [("treu", True), ("dunkler", True), ("zugemalt", False)])
def test_ein_fenster_mit_rahmen_in_wandfarbe_besteht_nur_mit_glas(gross, bild, bleibt):
    """Sein Umriss ist nicht zu messen, sein Glas ist im Grundrender aber klar zu sehen (G-A1805 R3)."""
    ber, haus = gross
    (x0, y0), _, (x1, y1), _ = haus["Fenster_1"]
    glas = _rechteck(x0 + 26, y0 + 26, x1 - 26, y1 - 26)
    ohne = [(e, FARBE.get(n, GLAS)) for n, e in haus.items() if n != "Fenster_1"]
    ber = dict(ber, beauty_png=_png(ber["ordner"] / "rahmen.png", _male([*ohne, (glas, GLAS)], HIMMEL)))
    drauf = {"treu": [(glas, GLAS)], "dunkler": [(glas, (40, 50, 60))], "zugemalt": []}[bild]
    e = _suche(ber, [*ohne, *drauf])
    assert _befund(e)["Fenster_1"] == "nicht_messbar" and _schlecht(e) == {} and e["erfunden"] == []
    assert e["bestanden"] is (True if bleibt else None) and e["ungeklaert"] == ([] if bleibt else ["Fenster_1"])
    assert e["grund"] == (None if bleibt else "offen, bitte ansehen: Fenster_1")


@pytest.mark.parametrize("ecke", ["unten", "oben", "links", "rechts"])
def test_eine_hausecke_nah_am_bildrand_liest_nie_daneben(monkeypatch, ecke):
    """Erhöhte Kamera übers Eck (G-A1805 R3): Die Enden des Stücks liegen weit innen, seine Mitte am Bildrand."""
    b, h, nah = 200, 120, 14
    bild = ([90.0] * (b * h), [0.0] * (b * h))
    rand = [nah + abs(k - 20) for k in range(41)]          # Abstand zum Bildrand, am kleinsten in der Mitte
    orte = [{"unten": (h - 1 - t) * b + 80 + k, "oben": t * b + 80 + k, "links": (40 + k) * b + t,
             "rechts": (40 + k) * b + b - 1 - t}[ecke] for k, t in enumerate(rand)]
    weiten, echt = [], suche._profil
    monkeypatch.setattr(suche, "_profil", lambda *a: weiten.append(a[3]) or echt(*a))
    richtung = {"unten": b, "oben": -b, "links": -1, "rechts": 1}[ecke]
    assert suche._nur_fuge(bild, bild, orte, richtung, b, h, 3, 25, 0.2, 0) is False
    assert weiten and max(weiten) + 2 <= nah               # so weit greift das Profil höchstens
