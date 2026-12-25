"""A1804 «Vorlage wie fotografiert»: Licht, Boden, Oberflaechen und Stellvertreter des Grundrenders.

Der Weg «Haus streng, Umgebung frei» uebernimmt das Haus Punkt fuer Punkt aus dem Grundrender; Licht und Stoff
dieses Bilds SIND darum Licht und Stoff des fertigen. Hier steht die Rechnung (ohne Blender); die Bilder, die
Punktgleichheit und die Massstaebe am gerechneten Bild stehen im Beleg des Auftrags.
"""
from __future__ import annotations

import json
import math
import re
from pathlib import Path

import pytest

from aiimaging import abholer, maske, stimmung, umfeld

WURZEL = Path(__file__).resolve().parents[1]
RUNNER = (WURZEL / "src/aiimaging/runners/blender_depth_stage.py").read_text(encoding="utf-8")
#: Was das Himmelsbild «mittag» selbst enthaelt (kloofendal_43d_clear_puresky, 4k, `stimmung.sonne_aus_himmel`):
#: Sonnenscheibe senkrecht zur Sonne und Himmel ohne Scheibe auf einer waagrechten Flaeche.
E_SONNE, E_HIMMEL = 6.10, 1.256


# ============================================================ Licht

def test_die_mittagssonne_steht_im_verhaeltnis_des_himmelsbilds():
    """Satz 4: Schatten und Helligkeit passen zum selben Himmelsbild. Vorher 3,0 statt 4,86."""
    licht = stimmung.licht_der_stimmung("mittag")
    assert licht["sonnen_staerke"] == pytest.approx(E_SONNE / E_HIMMEL, rel=0.03)
    assert 0.9 <= licht["fuell_staerke"] < 1.0, "das Himmelslicht ist das des Bilds, nicht die Haelfte"


def test_mittag_ist_heller_belichtet_und_bleibt_unter_abend():
    licht = stimmung.licht_der_stimmung("mittag")
    assert -0.75 <= licht["belichtung_ev"] < stimmung.licht_der_stimmung("abend")["belichtung_ev"]


def _putz(licht, sonnenanteil):
    """Leuchtdichte einer Putzflaeche (Albedo 0,75) nach der Belichtung, vor der Tonwertkurve."""
    e = licht["sonnen_staerke"] * E_HIMMEL * sonnenanteil + licht["fuell_staerke"] * E_HIMMEL * 0.5
    return 0.75 * e / math.pi * 2.0 ** licht["belichtung_ev"]


def test_schattenseite_saeuft_nicht_ab_und_die_sonnenseite_brennt_nicht_aus():
    neu, alt = stimmung.licht_der_stimmung("mittag"), stimmung.licht_der_stimmung("mittag", vorlage="heute")
    assert _putz(neu, 0.0) >= 2.0 * _putz(alt, 0.0), "Schattenseite mindestens eine Blende heller"
    assert _putz(neu, 0.65) >= 1.8 * _putz(alt, 0.65)
    assert _putz(neu, 0.65) < 1.0, "unter Weiss, die Tonwertkurve hat Luft"


# ============================================================ der Schalter und der Schluessel der Grundlage

def _licht_json(tmp_path, preset="mittag"):
    szene = {"umgebung": {"preset": preset, "intensitaet": 1.0, "rotationGrad": 0.0},
             "umgebung_datei": {"pfad": tmp_path / "h.hdr"}}
    return abholer.umgebung_einstellungen(szene)


def test_heute_gibt_die_lichtdaten_von_vorher_wort_fuer_wort(tmp_path, monkeypatch):
    monkeypatch.setenv(stimmung.VORLAGE_ENV, "heute")
    aus = _licht_json(tmp_path)
    licht = json.loads(aus["umgebung_licht"])
    assert aus["umgebung_belichtung"] == -1.0
    assert (licht["sonnen_staerke"], licht["fuell_staerke"], licht["look"]) == (3.0, 0.45, "Medium High Contrast")
    assert licht["herkunft_licht"] == ("gesetzt, nicht gemessen (auf-20261020-293); die HomeStation misst in "
                                       "auf-20261020-294")
    assert stimmung.vorlage_aus_licht(licht) == "heute"


def test_die_neue_vorlage_ist_eine_andere_grundlage(tmp_path, monkeypatch):
    """Ein altes, dunkles Bild darf nie aus dem Zwischenspeicher kommen, bei KEINER Stimmung."""
    for preset in stimmung.PRESETS:
        monkeypatch.delenv(stimmung.VORLAGE_ENV, raising=False)
        neu = _licht_json(tmp_path, preset)["umgebung_licht"]
        monkeypatch.setenv(stimmung.VORLAGE_ENV, "heute")
        assert neu != _licht_json(tmp_path, preset)["umgebung_licht"], preset
        assert stimmung.vorlage_aus_licht(json.loads(neu)) == "leer"


def test_unbekannte_vorlage_wird_gesagt(monkeypatch):
    monkeypatch.setenv(stimmung.VORLAGE_ENV, "huebsch")
    with pytest.raises(ValueError, match="huebsch"):
        stimmung.licht_der_stimmung("mittag")


def test_ohne_lichtdaten_bleibt_der_runner_wie_vorher():
    assert stimmung.vorlage_aus_licht(None) == "heute"
    assert stimmung.vorlage_aus_licht({"sonne": True}) == "heute"


# ============================================================ Boden

@pytest.mark.parametrize("name,zone", [
    ("Gelaende_Wiese", "wiese"), ("Gelaende_Platte", "wiese"), ("", "wiese"), ("Terrain_Kies", "kies"),
    ("Gelaende_Schotter", "kies"), ("Gelaende_Belag", "belag"), ("Umgebung_Asphalt", "belag")])
def test_ruhige_bodenzonen(name, zone):
    assert stimmung.bodenzone(name) == zone


def test_die_bodenfarben_sind_ruhig_und_die_wiese_ist_gruen():
    for zone, z in stimmung.BODENZONEN.items():
        assert all(0.03 <= c <= 0.45 for c in z["farbe"]), zone
        assert z["schwankung"] <= 0.25, "keine Musterung, die das KI-Bild als Ding liest"
        assert z["koernung_m"] > 0
    r, g, b = stimmung.BODENZONEN["wiese"]["farbe"]
    assert g > r > b


def test_kein_blauer_streifen_unter_dem_horizont():
    """Die drei Tafelhaeuser: blauer Himmel, gruene Wiese; dazwischen stand ein Streifen wie ein See."""
    himmel, wiese = [0.308, 0.434, 0.614], [0.221, 0.275, 0.133]
    boden = stimmung.boden_bis_horizont(himmel, [0.12, 0.18, 0.305], albedo=[0.125, 0.152, 0.07])
    alt = dict(boden, boden=wiese, dunst=himmel)
    neu = stimmung.boden_ohne_streifen(alt)
    r, g, b = neu["dunst"]
    assert g > b and g > r, "der Horizont ist Wiese, kein Wasser"
    assert neu["boden"] == wiese and neu["dunst_grad"] < stimmung.BODEN_DUNST_GRAD == 6.0
    assert alt["dunst"] == himmel and stimmung.boden_ohne_streifen(None) is None


def test_farbkraft_haelt_die_leuchtdichte_und_bleibt_eine_farbe():
    holz = (0.55, 0.36, 0.20)
    kraeftig = stimmung.farbe_mit_kraft(holz, 1.45)
    assert stimmung.leuchtdichte(kraeftig) == pytest.approx(stimmung.leuchtdichte(holz))
    assert kraeftig[2] < holz[2] and kraeftig[0] > holz[0]
    assert all(0.0 <= c <= 1.0 for c in stimmung.farbe_mit_kraft((0.9, 0.1, 0.0), 1.45))
    assert stimmung.farbe_mit_kraft((0.3, 0.3, 0.3), 1.45) == pytest.approx((0.3, 0.3, 0.3))


# ============================================================ Oberflaechen in Metern

@pytest.mark.parametrize("name,art", [
    ("Fassade_Holz", "holz"), ("Terrasse_Holzdeck", "holz"), ("Holz_Laerche", "holz"),
    ("Ziegel_Rot", "ziegel"), ("Putz_Hell", "putz"), ("Fassade_Sichtbeton", "sichtbeton"), ("Sockel_Beton", "beton"),
    ("Beton_verputzt", "putz"), ("Backstein_Putz_Weiss", "putz"), ("Betonplatte_grau", "sichtbeton"),
    ("Weg_Kies", "kies"), ("Kies_Weg", "kies"), ("Naturstein_Sockel", "stein"), ("Klinker_Rot", "backstein"),
    ("Dach_Blech", "blech"), ("Metall_Dunkel", None), ("Fensterrahmen_Metall", None), ("Glas_Klar", None),
    ("Fenster_Holz_Glas", None), ("Material.001", None), ("", None)])
def test_die_oberflaeche_folgt_dem_namen_des_materials(name, art):
    treffer = stimmung.stoff_fuer(name)
    assert (treffer or {}).get("art") == art


def test_die_masse_sind_die_vom_bau():
    o = stimmung.STOFFE
    assert 0.08 <= o["holz"]["hoehe_m"] <= 0.20, "Brettbreite"
    assert 0.20 <= o["ziegel"]["breite_m"] <= 0.33 and 0.30 <= o["ziegel"]["hoehe_m"] <= 0.42, "Dachziegel"
    assert o["backstein"]["breite_m"] == pytest.approx(0.26, abs=0.02)
    assert o["backstein"]["hoehe_m"] == pytest.approx(0.075, abs=0.01), "Stein 65 mm und Fuge 10 mm"
    assert o["sichtbeton"]["breite_m"] >= 2.0 and o["sichtbeton"]["hoehe_m"] >= 1.0, "Schalungstafel"
    assert not o["beton"].get("fuge_m") and not o["putz"].get("fuge_m"), "Tafeln nur am Sichtbeton"
    for art, e in o.items():
        assert e["relief_m"] <= 0.01, f"{art}: Relief im Licht, nie eine Verschiebung"
        assert e.get("fuge_m", 0) <= 0.02, art


@pytest.mark.parametrize("abstand_m", [8.0, 20.0, 45.0])
def test_der_fugenabstand_in_drei_abstaenden(abstand_m):
    """Satz 3: im Bild halb so gross, wo die Kamera doppelt so weit steht: Meter, nicht Bildpunkte."""
    px = stimmung.fugen_im_bild_px(0.14, abstand_m, brennweite_mm=35.0, breite_px=1024)
    assert px == pytest.approx(0.14 / abstand_m * 35.0 / 36.0 * 1024)


def test_die_hauptachse_folgt_dem_gedrehten_haus():
    def wand(grad, m2):
        w = math.radians(grad)
        return (math.cos(w), math.sin(w), 0.0), m2
    flaechen = [wand(20, 30), wand(110, 20), wand(200, 30), wand(290, 20), ((0, 0, 1), 500)]
    assert stimmung.hauptachse_grad(flaechen) == pytest.approx(20.0, abs=0.01)
    assert stimmung.hauptachse_grad([((0, 0, 1), 5)]) == 0.0


# ============================================================ Stellvertreter

@pytest.mark.parametrize("namen,masse,dreiecke,art", [
    (["Baum_Laub_1"], (3, 3, 4), 80, "laubbaum"), (["K1", "Baum_Stamm"], (.3, .3, 2), 32, "laubbaum"),
    (["Tanne_1", "Baum"], (3, 3, 9), 64, "nadelbaum"), (["Hecke_Nord"], (8, .6, 1.6), 12, "hecke"),
    (["Strauch_2"], (1, 1, 1), 80, "strauch"), (["Person_1"], (.5, .5, 1.8), 200, "mensch"),
    (["Auto_1"], (4.5, 1.8, 1.5), 300, "auto"), (["IfcFurniture_12"], (1, 1, .8), 48, "moebel"),
    (["Gartenstuhl"], (.6, .6, .9), 60, None), (["Garten_Stuhl"], (.6, .6, .9), 60, "moebel"),
    # Bauteile und Gelaende nie; ein fein modelliertes Stueck ist kein Stellvertreter.
    (["Auto_Unterstand"], (5, 3, 2.6), 12, None), (["Stuetze_1"], (.2, .2, 3), 12, None),
    (["Gelaende_Baum"], (40, 40, 1), 12, None), (["Gartenmauer"], (9, .3, 1), 12, None),
    (["Baum_gescannt"], (6, 6, 8), 90000, None), (["Auto_Halle"], (30, 20, 6), 12, None),
    (["Auto_1"], (12, 9, 4), 12, None)])
def test_was_ein_stellvertreter_ist(namen, masse, dreiecke, art):
    assert umfeld.stellvertreter_art(namen, masse, dreiecke) == art


# ------------------------------------------------ nie nach dem Namen allein (Runde 3)

def _teil(name, lo, hi, *stoffe, dreiecke=12):
    return {"name": name, "namen": [name], "stoffe": list(stoffe), "lo": lo, "hi": hi, "dreiecke": dreiecke}


WAND = _teil("Wand_Sued", [-5, -4, 0], [5, 4, 7], "Putz_Hell")


def _weg(*teile, **kw):
    alle = [WAND, *teile]
    return [t["name"] for t, u in zip(alle, umfeld.waehle_stellvertreter(alle, **kw)) if u["weg"]]


#: Die Namensliste des Gegenlesens (anhang/20261224-G-A1804/messwerte.md): Jedes davon verschwand, FREI stehend.
@pytest.mark.parametrize("name,stoffe,masse", [
    ("Pergola am Baum", (), (4, 3, 2.6)), ("Baum-Stütze", (), (.3, .3, 4)), ("Baum_Stuetze_01", (), (.3, .3, 4)),
    ("Tree Column", (), (.3, .3, 4)), ("Steel tree column", (), (.3, .3, 4)), ("Mauer am Baum", (), (6, .3, 2)),
    ("Terrasse Baum", (), (5, 4, .2)), ("IfcWall/Aussenwand Baum", (), (6, .3, 3)), ("IfcMember Baum", (), (.2, .2, 3)),
    ("EFH Baum", ("Putz",), (10, 10, 7)), ("Gruendach", ("Vegetation",), (12, 10, .2)),
    ("Platte 7", ("Dach_Kies", "Dachbegruenung_Vegetation"), (12, 10, .3)),
    ("Koerper 7", ("Metall", "Dachbegruenung_Vegetation"), (12, 10, 4)),
    ("Koerper 8", ("Vegetation",), (12, 10, .2)), ("Rankgeruest Pflanze", (), (3, .2, 3)),
    ("Fassade Baum", ("Holz",), (8, .3, 5)), ("Mauer bei Hecke", (), (6, .3, 2)),
    ("Hecke Sichtschutzwand", (), (6, .3, 2)), ("Haus Busch", (), (8, 8, 6)), ("Auto Pfosten", (), (.2, .2, 1)),
    ("Auto Dachträger", (), (4, .2, .2)), ("Auto Rampe", (), (6, 3, 1)), ("Fenster", ("Car Paint",), (1, .1, 1)),
    ("Brüstung", ("Auto grau",), (4, .2, 1)), ("Einbauschrank", ("Tisch Eiche",), (2, .6, 2)),
    ("Geländer", ("Stuhl",), (3, .1, 1)), ("Personen Schleuse", (), (2, 2, 2.2)),
    ("Figur Relief Fassade", (), (2, .2, 2)), ("Baum_3", ("Putz_Hell",), (3, 3, 6)), ("Baum_4", ("Stahl_Traeger",), (3, 3, 6))])
def test_kein_bauteil_verschwindet_wegen_seines_namens(name, stoffe, masse):
    teil = _teil(name, [20, 20, 0], [20 + masse[0], 20 + masse[1], masse[2]], *stoffe)
    assert _weg(teil) == []


#: Freistehende Bauten aus dem Gegenlesen der Runde 3: Kein Verbotswort traf sie (messwerte.md, Abschnitt Runde 3).
BAUTEN = ("Wohnhaus Baum", "Einfamilienhaus Baum", "Nachbarhaus beim Baum", "Gartenhaus am Baum", "Baumhaus am Baum",
          "Doppelhaus Familie Busch", "Pavillon am Baum", "Schuppen bei Hecke", "Scheune Tree", "Geräteschopf Hecke",
          "Kiosk am Baum", "Volumen Baum", "Neubau Busch", "Projekt Baum", "Anbau Baum", "Brunnen am Baum", "Turm Baum",
          "Shed Tree", "Aussenkueche Tisch", "Auto-Box Rückseite", "Auto Schiebetor", "Wood_Tree_Bark_Cladding",
          "Aufbau Mensch-Mass", "Qwertz Baum")


@pytest.mark.parametrize("name", BAUTEN)
@pytest.mark.parametrize("stoffe", [(), ("Weiss",)])
def test_ein_einziges_unbekanntes_wort_und_das_teil_bleibt(name, stoffe):
    klein = _teil(name, [20, 20, 0], [21.8, 21.6, 1.7], *stoffe)
    assert _weg(klein) == []
    liste = umfeld.liste_der_stellvertreter([WAND, klein], umfeld.waehle_stellvertreter([WAND, klein]))
    assert [t["name"] for t in liste["stehen_geblieben"]] == [name] and liste["stehen_geblieben"][0]["grund"]


@pytest.mark.parametrize("name", ["Baum", "Tree_01", "Baum_Nord_gross", "Hecke", "Baum.001", "Baum 12 links",
                                  "Tanne_Baum_3", "Baum_A", "IfcGeographicElement_Baum_4"])
@pytest.mark.parametrize("stoffe", [(), ("Weiss",), ("Baum_Laub_Dunkelgrün",)])
def test_bekannte_woerter_gehen_weiter_weg(name, stoffe):
    assert _weg(_teil(name, [20, 20, 0], [23, 23, 6], *stoffe)) == [name]


def test_der_name_des_netzes_zaehlt_mit_ausser_er_sagt_nichts():
    def geht(objekt, netz, *stoffe):
        return _weg(dict(_teil(objekt, [20, 20, 0], [23, 23, 6], *stoffe), namen=[objekt, netz])) == [objekt]
    assert geht("Baum_1", "Cylinder.001") and geht("Baum_1", "Cube.004") and geht("Kegel 1", "Mesh.003", "Baum_Laub")
    assert not geht("Baum_1", "Wohnhaus") and not geht("Cube", "Mesh.003", "Baum_Laub"), "ein Wuerfel ohne Pflanzennamen"
    assert not geht("Baum_1", "Mesh", "Lattenrost")


def test_ebene_waende_bleiben_stehen_gleich_wie_das_teil_heisst():
    def kasten(b, t, h):
        e = [(x, y, z) for x in (0, b) for y in (0, t) for z in (0, h)]
        return e, [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    def kegel(r, h, n=12):
        return ([(r * math.cos(2 * math.pi * i / n), r * math.sin(2 * math.pi * i / n), 0) for i in range(n)]
                + [(0, 0, h)], [(i, (i + 1) % n, n) for i in range(n)])
    assert umfeld.ebene_wand(*kasten(10, 10, 7)) and umfeld.ebene_wand(*kasten(8, .3, 2.5))
    assert not umfeld.ebene_wand(*kasten(8, .6, 1.6)) and not umfeld.ebene_wand(*kasten(1.9, 1.9, 6))
    assert not umfeld.ebene_wand(*kegel(3, 8))
    e, f = kasten(10, 10, 7)
    w = math.radians(33)                                  # gedreht, weit weg vom Ursprung, in Dreiecke zerlegt
    e = [(500 + x * math.cos(w) - y * math.sin(w), 900 + x * math.sin(w) + y * math.cos(w), z) for x, y, z in e]
    assert umfeld.ebene_wand(e, [d for a, b, c, g in f for d in ((a, b, c), (a, c, g))])
    # Eine Fassade aus schmalen Tafeln, jede 1,5 m breit, ist zusammen eine Wand.
    e = [(1.5 * i, 0, z) for i in range(5) for z in (0, 3)]
    assert umfeld.ebene_wand(e, [(2 * i, 2 * i + 2, 2 * i + 3, 2 * i + 1) for i in range(4)])
    haus = _teil("Baum", [20, 20, 0], [23, 23, 6])
    assert _weg(haus) == ["Baum"] and _weg(dict(haus, wand=True)) == []


def test_die_alten_netze_halten_auch_bei_lauter_bekannten_woertern():
    def grund(*a, **k):
        t = [WAND, _teil(*a, **k)]
        return umfeld.waehle_stellvertreter(t)[1]["grund"]
    assert "keine Pflanze" in grund("Baum_5", [20, 20, 0], [32, 30, .2]), "eine Platte"
    assert "Weiss" in grund("Baum_6", [20, 20, 0], [23, 23, 6], "Baum_Laub", "Weiss"), "gemischte Materialien"
    assert "nennt ein Bauteil" in grund("Baum-Stütze", [20, 20, 0], [20.3, 20.3, 4]), "der Satz nennt den Grund"


def test_ein_feines_modell_bleibt_auch_mit_bekanntem_namen():
    assert _weg(_teil("Baum_3", [20, 20, 0], [23, 23, 6], dreiecke=90000)) == []


def test_was_ein_bauteil_beruehrt_oder_traegt_bleibt_stehen_auch_als_baum():
    dach = _teil("Teil 9", [5, -9, 2.6], [12, -4, 2.8], "Metall_Dunkel")
    assert _weg(dach, _teil("Baum_1", [11, -8.2, 0], [11.2, -8, 2.6])) == [], "traegt das Vordach"
    assert _weg(dach, _teil("Baum_1", [11, -8.2, 0], [11.2, -8, 2.3])) == [], "endet knapp darunter"
    assert _weg(_teil("Baum_2", [5, 0, 0], [8, 3, 6])) == [], "steht an der Wand"
    # Drei Pfosten «Baum» unter einem Dach «Baum», das am Haus haengt: nichts davon ist ein Baum.
    assert _weg(_teil("Baum_8", [5, -9, 2.6], [8, -3.9, 4.6]), _teil("Baum_7", [7.5, -8.8, 0], [7.7, -8.6, 2.6])) == []


def test_das_echte_netz_entscheidet_wo_sich_nur_die_boxen_beruehren():
    nah_am_haus = _teil("Baum_2", [4.9, 0, 0], [8, 3, 6])
    assert _weg(nah_am_haus) == [] and _weg(nah_am_haus, nah=lambda i, j: False) == ["Baum_2"]


def test_der_abstand_zum_haus_kommt_vom_echten_netz_wo_die_boxen_nah_sind():
    """Die Box einer runden Krone reicht weiter als die Krone: Sonst waere jeder Gartenbaum «offen» (A1817)."""
    teile = [WAND, _teil("Baum_1", [5.4, 0, 0], [8, 3, 6])]
    assert umfeld.waehle_stellvertreter(teile)[1]["abstand_haus_m"] == 0.4
    genau = umfeld.waehle_stellvertreter(teile, nah=lambda i, j: False, abstand=lambda i, j, bis: 1.3)
    assert genau[1]["weg"] and genau[1]["abstand_haus_m"] == 1.3


def test_kegel_mit_stamm_ist_ein_ganzes_und_geht_oder_bleibt_ganz():
    stamm = _teil("Stamm_1", [-12.2, 5.8, 0], [-11.8, 6.2, 3], "Holz_Braun")
    krone = _teil("Tanne_Krone_1", [-14, 4, 2], [-10, 8, 8], "Baum_Laub")
    assert _weg(stamm, krone) == ["Stamm_1", "Tanne_Krone_1"]
    assert _weg(stamm) == [], "ein Stamm allein kann eine Stuetze sein"
    # Beruehrt der Stamm ein Bauteil, bleibt auch die Krone: nie ein halber Baum.
    assert _weg(_teil("Bank", [-13, 5, 0], [-11, 6, .9], "Beton"), stamm, krone) == []
    teile = [WAND, stamm, krone]
    urteil = umfeld.waehle_stellvertreter(teile)
    aus = umfeld.stellvertreter_in_worten([dict(t, art=u["art"]) for t, u in zip(teile, urteil) if u["weg"]],
                                          KAMERA, HAUS)
    assert aus["anzahl"] == {"nadelbaum": 1}


def test_auf_dem_vorplatz_steht_man_frei_auf_dem_balkon_nicht():
    vorplatz = _teil("Vorplatz", [6, -20, 0], [20, 0, .15], "Kies")
    balkon = _teil("Teil 4", [5, -4, 3], [9, 0, 3.2], "Beton")
    auto = _teil("Auto_1", [9, -12, .15], [13.5, -10, 1.6])
    assert _weg(vorplatz, auto) == ["Auto_1"]
    assert _weg(balkon, _teil("Baum_9", [7, -3, 3.2], [8, -2, 5])) == []
    # Ein Auto mit Raedern als eigene Teile ohne das Wort: ganz stehen lassen statt halbiert.
    assert _weg(vorplatz, auto, _teil("Rad_1", [9.5, -12, .1], [10.1, -11.8, .7])) == []


def test_jedes_weggelassene_teil_steht_mit_grund_und_abstand_da_und_der_zweifel_auch():
    teile = [WAND, _teil("Baum_1", [5.6, 0, 0], [8, 3, 6]), _teil("Pergola am Baum", [20, 20, 0], [24, 23, 2.6])]
    liste = umfeld.liste_der_stellvertreter(teile, umfeld.waehle_stellvertreter(teile))
    (weg,), (bleibt,) = liste["teile"], liste["stehen_geblieben"]
    assert weg["name"] == "Baum_1" and weg["abstand_haus_m"] == 0.6 and weg["naechstes_bauteil"] == "Wand_Sued"
    assert weg["art"] == "laubbaum" and "freistehend" in weg["grund"]
    assert bleibt["name"] == "Pergola am Baum" and "pergola" in bleibt["grund"].lower()
    assert "Pergola am Baum" in liste["satz"] and "stehen geblieben" in liste["satz"]


KAMERA = {"auge": [0.0, -30.0, 1.7], "blick_auf": [0.0, 0.0, 3.0], "brennweite_mm": 24.0}
HAUS = [[-5.0, -4.0, 0.0], [5.0, 4.0, 7.0]]


def _baum(x, y, h=6.0, r=1.5, art="laubbaum"):
    return [{"art": art, "namen": ["Baum_Stamm"], "lo": [x - .15, y - .15, 0], "hi": [x + .15, y + .15, h * .4]},
            {"art": art, "namen": ["Baum_Laub"], "lo": [x - r, y - r, h * .35], "hi": [x + r, y + r, h]}]


def test_zwei_laubbaeume_links_vom_haus():
    aus = umfeld.stellvertreter_in_worten(_baum(-9, 2) + _baum(-11, -1), KAMERA, HAUS, seitenverhaeltnis=1.6)
    assert aus["anzahl"] == {"laubbaum": 2}, "Stamm und Krone sind EIN Baum"
    assert aus["worte"] == ["zwei Laubbäume links vom Haus, etwa 6 m hoch"]
    assert aus["prompt_en"] == "two deciduous trees to the left of the house, about 6 m tall, about 5 m away from it"
    assert [round(s["hoehe_m"], 1) for s in aus["stuecke"]] == [6.0, 6.0]
    assert aus["satz"].startswith("Weggelassen: 2 Laubbäume")


def test_jede_seite_hat_ihr_wort_und_ausserhalb_des_bilds_wird_nichts_bestellt():
    f = umfeld.stellvertreter_in_worten
    assert "right of the house" in f(_baum(9, 0), KAMERA, HAUS)["prompt_en"]
    assert "behind the house" in f(_baum(0, 12, h=12), KAMERA, HAUS)["prompt_en"]
    assert "in front of the house" in f(_baum(0, -12, h=3), KAMERA, HAUS)["prompt_en"]
    weg = f(_baum(-90, 0), KAMERA, HAUS)
    assert weg["prompt_en"] == "" and weg["worte"] == [] and weg["anzahl"] == {"laubbaum": 1}
    assert "ausserhalb des Bilds" in weg["satz"]


def test_die_worte_nennen_nie_ein_bauteil_und_nur_pflanzen():
    from aiimaging import prompts
    stuecke = _baum(-9, 2) + [{"art": "auto", "namen": ["Auto"], "lo": [7, -6, 0], "hi": [11, -4, 1.5]},
                              {"art": "mensch", "namen": ["Person"], "lo": [2, -7, 0], "hi": [2.5, -6.5, 1.8]}]
    aus = umfeld.stellvertreter_in_worten(stuecke, KAMERA, HAUS)
    worte = set(re.findall(r"[a-z]+", aus["prompt_en"]))
    assert not worte & (set(prompts.BAUTEILWOERTER) - {"house"})
    assert not worte & {"car", "person", "people"}, "Menschen und Autos nennt der Satz, nicht der Bildauftrag"
    assert aus["prompt_en"].count(" m tall") == 1, "genau der Baum, sonst nichts"
    assert "1 Auto" in aus["satz"] and "1 Mensch" in aus["satz"]


def test_ein_ersetzter_baum_braucht_keine_worte_der_andere_schon():
    aus = umfeld.stellvertreter_in_worten(_baum(-9, 2) + _baum(9, 0), KAMERA, HAUS, ersetzt=[(-9.0, 2.0)])
    assert aus["anzahl"] == {"laubbaum": 1} and "right of the house" in aus["prompt_en"]
    assert "left" not in aus["prompt_en"]


def test_ohne_stellvertreter_gibt_es_nichts():
    assert umfeld.stellvertreter_in_worten([], KAMERA, HAUS) is None


# ============================================================ der Weg in den Bildauftrag (abholer)

def test_ohne_weggelassene_baeume_bleibt_der_bildauftrag_zeichengleich():
    for bericht in ({}, {"weggelassen": None}, {"weggelassen": {"prompt_en": "", "satz": "x"}}, None):
        assert abholer._mit_weggelassenen("a house, midday", bericht) == "a house, midday"


def test_die_worte_haengen_am_bildauftrag_und_nie_doppelt():
    b = {"weggelassen": {"prompt_en": "two deciduous trees to the left of the house"}}
    neu = abholer._mit_weggelassenen("a house", b)
    assert neu == "a house, two deciduous trees to the left of the house"
    assert abholer._mit_weggelassenen(neu, b) == neu


# ============================================================ «hochwertig»

def test_hochwertig_ist_eine_bestellung_mit_standort_modell():
    wunsch, maengel = umfeld.lies_wunsch({"kategorien": ["baeume"], "standort": "modell"})
    assert not maengel and wunsch["standort"] == "modell"
    alt, _ = umfeld.lies_wunsch({"kategorien": ["baeume"]})
    assert "standort" not in alt, "ohne das Feld bleibt der Wunsch Wort fuer Wort"
    assert umfeld.lies_wunsch({"kategorien": ["baeume"], "standort": "mond"})[1]
    assert umfeld.lies_wunsch({"kategorien": ["baeume", "autos"], "standort": "modell"})[1]


def _plan(baeume, **kw):
    boden = umfeld.Gelaende([([-40, -40, -0.3], [40, 40, 0.0])], None)
    return umfeld.plane_baeume_am_modell(baeume, gelaende=boden, haupt_box=HAUS,
                                         bauwerk_boxen=[HAUS], kameras=[KAMERA], **kw)


def test_hoechstens_fuenf_und_nur_am_ort_des_architekten():
    orte = [(-9 - 2.2 * i, 6 + 2.5 * i) for i in range(7)]
    plan = _plan([{"x": x, "y": y, "hoehe_m": 7.0, "art": "laubbaum"} for x, y in orte])
    gestellt = [(p["x"], p["y"]) for p in plan["platzierungen"]]
    assert 1 <= len(gestellt) <= 5 == umfeld.HOCHWERTIG_HOECHSTENS
    assert set(gestellt) <= set(orte)
    assert all(umfeld.asset(p["asset"])["lizenz"] == "CC0-1.0" for p in plan["platzierungen"])
    assert plan["modellbaeume_ausblenden"] is False, "das entscheidet waehle_stellvertreter, nie der Name allein"


def test_nie_vor_dem_haus_und_nie_ohne_grund_verworfen():
    plan = _plan([{"x": 0.0, "y": -14.0, "hoehe_m": 6.0, "art": "laubbaum"},
                  {"x": -6.0, "y": -10.0, "hoehe_m": 6.0, "art": "laubbaum"}])
    assert plan["platzierungen"] == []
    assert any("vor dem Haus" in s for s in plan["saetze"])


def test_ohne_baum_im_modell_steht_keiner():
    plan = _plan([])
    assert plan["platzierungen"] == [] and any("keinen Baum" in s for s in plan["saetze"])


def test_dachplatte_und_balkon_halten_den_baum_auch_fern(tmp_path):
    """Mangel 3 des Gegenlesens: Teile unter 1,5 m Hoehe zaehlten nicht, Kronen standen im Dachueberstand."""
    import random
    zufall, gestellt = random.Random(4), 0
    teile = {"Gelaende": ([-40, -40, -.3], [40, 40, 0]), "Wand": ([-5, -4, 0], [5, 4, 3]),
             "Flachdach": ([-7, -6, 3], [7, 6, 3.3]), "Balkon": ([5, -2, 2.6], [9.5, 2, 2.8]),
             "Vorplatz": ([-20, -12, 0], [20, -8, .1])}
    boxen = [teile[n] for n in ("Wand", "Flachdach", "Balkon")]
    for i in range(60):
        x, y = zufall.uniform(-16, 16), zufall.uniform(-14, 14)
        w = zufall.uniform(0, 2 * math.pi)
        kam = {"auge": [30 * math.cos(w), 30 * math.sin(w), 1.6], "blick_auf": [0, 0, 2], "brennweite_mm": 24.0}
        datei = _glb(tmp_path / f"{i}.glb", {**teile, "Baum_1": ([x - .5, y - .5, 0], [x + .5, y + .5, 6])})
        wunsch, _ = umfeld.lies_wunsch({"kategorien": ["baeume"], "standort": "modell"})
        for p in umfeld.plane_fuer_glb(datei, wunsch=wunsch, kameras=[kam])["platzierungen"]:
            gestellt += 1
            assert all(umfeld._abstand_box(p["x"], p["y"], umfeld._box2(b)) >= p["radius_m"] for b in boxen)
            r = umfeld.kamera_rahmen(kam)
            assert not any(umfeld._deckt_haus(r, p["x"], p["y"], 0.0, p["radius_m"], p["hoehe_m"], b) for b in boxen)
    assert gestellt >= 5


# ============================================================ der Runner

def test_der_runner_laesst_nach_der_kamera_weg_und_vor_dem_ersten_bild():
    """Kamera, Rahmung und Huellbox stehen, BEVOR etwas ausgeblendet wird: dieselbe Kamera mit und ohne."""
    haupt = RUNNER[RUNNER.index("def main() -> int:"):]
    lage = haupt.index("_stellvertreter_weglassen(")
    assert haupt.index("_kamera_setzen(") < lage and haupt.index("_bbox_aller_meshes()") < lage
    assert haupt.index("_umfeld_laden(a,") < lage < haupt.index("_innenlicht_setzen(")
    assert haupt.index("_materialien_setzen(") < haupt.index("_stoffe_setzen(") < haupt.index(
        "_material_id_zuweisen(")


def test_der_bericht_traegt_was_weggelassen_wurde():
    """Ohne diese Zeile bleiben die Worte in Blender liegen (so gefunden am ersten gerechneten Bild)."""
    assert 'report["weggelassen"] = weggelassen' in RUNNER


def test_weggelassen_heisst_ausgeblendet_nie_geloescht_oder_verschoben():
    koerper = RUNNER[RUNNER.index("def _stellvertreter_weglassen("):]
    koerper = koerper[:koerper.index("\ndef ", 10)]
    assert "hide_render = True" in koerper
    for verboten in (".remove(", ".location =", ".location +=", "vertices", "matrix_world ="):
        assert verboten not in koerper
    ober = RUNNER[RUNNER.index("def _stoffe_setzen("):]
    ober = ober[:ober.index("\ndef ", 10)]
    assert "Displacement" not in ober and "modifiers" not in ober


def test_notice_nennt_jede_quelle_und_nichts_wird_mitgeliefert():
    notice = (WURZEL / "NOTICE").read_text(encoding="utf-8")
    for e in umfeld.ASSETS:
        if e["kategorie"] == "baeume":
            assert e["id"] in notice, e["id"]
    assert "kloofendal_43d_clear_puresky" in notice
    assert not [p for p in WURZEL.glob("src/**/*") if p.suffix in (".hdr", ".exr", ".gltf", ".blend")]


def test_die_vegetationsregel_bleibt_die_der_maske():
    assert maske.ist_modellbaum(["Baum_Laub"]) and not maske.ist_modellbaum(["Gartenmauer"])


def _glb(ziel, stuecke):
    """Eine kleine glb aus Quadern ``{Name: (lo, hi)}`` in Metern, Z oben (geschrieben als Y oben)."""
    import struct
    knoten, netze, zugriffe, sichten, roh = [], [], [], [], b""
    for name, (lo, hi) in stuecke.items():
        # Kronen als vierseitige Pyramide: Ein Quader hat ebene Waende und bleibt seit Runde 4 stehen.
        spitz = "Laub" in name
        ecken = [(x, z, -y) for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])]
        if spitz:
            m = ((lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2)
            ecken = [(m[0], y, -m[1]) if y == hi[2] else (x, y, z) for x, y, z in ecken]
        blatt = [ecken[i] for i in (0, 1, 2, 1, 3, 2, 4, 5, 6, 5, 7, 6, 1, 5, 3, 5, 7, 3,
                                       0, 1, 4, 1, 5, 4, 2, 3, 6, 3, 7, 6, 0, 2, 4, 2, 6, 4)]
        teil = b"".join(struct.pack("<3f", *p) for p in blatt)
        sichten.append({"buffer": 0, "byteOffset": len(roh), "byteLength": len(teil)})
        zugriffe.append({"bufferView": len(sichten) - 1, "componentType": 5126, "count": len(blatt), "type": "VEC3",
                         "min": [min(p[i] for p in blatt) for i in range(3)],
                         "max": [max(p[i] for p in blatt) for i in range(3)]})
        netze.append({"name": name, "primitives": [{"attributes": {"POSITION": len(zugriffe) - 1},
                                                    "material": len(netze)}]})
        knoten.append({"name": name, "mesh": len(netze) - 1})
        roh += teil
    kopf = json.dumps({"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": list(range(len(knoten)))}],
                       "materials": [{"name": n, "doubleSided": True, "pbrMetallicRoughness": {
                           "baseColorFactor": [0.5, 0.4, 0.3, 1.0]}} for n in stuecke],
                       "nodes": knoten, "meshes": netze, "accessors": zugriffe, "bufferViews": sichten,
                       "buffers": [{"byteLength": len(roh)}]}).encode()
    kopf += b" " * (-len(kopf) % 4)
    ziel.write_bytes(struct.pack("<III", 0x46546C67, 2, 28 + len(kopf) + len(roh)) + struct.pack(
        "<II", len(kopf), 0x4E4F534A) + kopf + struct.pack("<II", len(roh), 0x004E4942) + roh)
    return ziel


def test_an_einer_echten_datei_misst_das_haus_ohne_seine_baeume(tmp_path):
    """So gefunden an den drei Haeusern der Tafel: Die Bauwerksbox schloss die Baeume ein, und keiner stand."""
    datei = _glb(tmp_path / "h.glb", {
        "Gelaende": ([-40, -40, -0.3], [40, 40, 0]), "Wand": ([-5, -4, 0], [5, 4, 7]),
        "Vorplatz": ([-20, -8, 0], [20, -4, 0.1]),
        "Baum_Stamm_1": ([-12.2, 5.8, 0], [-11.8, 6.2, 3]), "Baum_Laub_1": ([-14, 4, 2], [-10, 8, 8])})
    wunsch, _ = umfeld.lies_wunsch({"kategorien": ["baeume"], "standort": "modell"})
    plan = umfeld.plane_fuer_glb(datei, wunsch=wunsch, kameras=[KAMERA])
    assert [(p["x"], p["y"]) for p in plan["platzierungen"]] == [(-12.0, 6.0)]
    # Ein Kasten mit ebenen Waenden bleibt stehen, auch als «Baum»: Dort steht kein gestellter.
    kasten = _glb(tmp_path / "k.glb", {
        "Gelaende": ([-40, -40, -0.3], [40, 40, 0]), "Wand": ([-5, -4, 0], [5, 4, 7]),
        "Baum_1": ([-14, 4, 0], [-10, 8, 8])})
    assert umfeld.plane_fuer_glb(kasten, wunsch=wunsch, kameras=[KAMERA])["platzierungen"] == []
    # Auch ohne mitgesandte Kamera nie ein Baum an einem erfundenen Ort.
    ohne = umfeld.plane_fuer_glb(datei, wunsch=wunsch)
    assert {(p["x"], p["y"]) for p in ohne["platzierungen"]} <= {(-12.0, 6.0)}


# ============================================================ am echten Blender

from test_a1596_augenhoehe import _mit_blender  # noqa: E402

echt = pytest.mark.skipif(not _mit_blender(), reason="kein Blender in dieser Umgebung")
HOF = {"Gelaende": ([-40, -40, -0.3], [40, 40, 0]), "Wand_Holz": ([-5, -4, 0], [5, 4, 7]),
       "Baum_Stamm_1": ([-12.2, 5.8, 0], [-11.8, 6.2, 3]), "Baum_Laub_1": ([-14, 4, 2], [-10, 8, 8]),
       # Drei Bauteile mit falschen Namen, wie beim Gegenlesen: Sie muessen im Bild stehen bleiben.
       "Pergola am Baum": ([5, -7, 2.6], [9, -3, 2.8]), "Baum-Stütze": ([8.6, -6.9, 0], [8.8, -6.7, 2.6]),
       "Auto Pfosten": ([5.4, -6.9, 0], [5.6, -6.7, 2.6]), "Baum_7": ([7, -6.9, 0], [7.2, -6.7, 2.6]),
       # Zwei freistehende Bauten (Runde 4): der eine traegt ein fremdes Wort, der andere nur seine Waende.
       "Wohnhaus Baum": ([-4.5, 14, 0], [-.5, 20, 16]), "Baum_9": ([.5, 14, 0], [4.5, 20, 16])}


def _himmel(ziel):
    """Ein eigenes Himmelsbild (Radiance, 64 x 32): blauer Himmel, eine Sonne. Kein fremdes Bild noetig."""
    zeilen = b"".join(bytes((250, 245, 230, 140)) if (x, y) == (40, 9) else bytes((90, 120, 170, 128 if y < 16 else 126))
                      for y in range(32) for x in range(64))
    ziel.write_bytes(b"#?RADIANCE\nFORMAT=32-bit_rle_rgbe\n\n-Y 32 +X 64\n" + zeilen)
    return ziel


@pytest.fixture(scope="module")
def laeufe(tmp_path_factory):
    from concurrent.futures import ThreadPoolExecutor

    from aiimaging import seams
    ordner = tmp_path_factory.mktemp("a1804")
    modell, himmel = _glb(ordner / "hof.glb", HOF), _himmel(ordner / "himmel.hdr")

    def lauf(name):
        licht = stimmung.licht_der_stimmung("weiss" if name == "weiss" else "mittag",
                                            vorlage="heute" if name == "heute" else "leer")
        licht.update(himmel_sichtbar=True, boden_bis_horizont=True)
        return seams.glb_zu_multipass(
            str(modell), str(ordner / name), up_axis="Y", aufloesung=160, hoehe=100, samples=1,
            auge=KAMERA["auge"], blick_auf=KAMERA["blick_auf"], brennweite=KAMERA["brennweite_mm"],
            umgebung_hdr=str(himmel), umgebung_licht=licht, umgebung_weiss=True if name == "weiss" else None)

    with ThreadPoolExecutor(3) as pool:
        return dict(zip(("heute", "leer", "weiss"), pool.map(lauf, ("heute", "leer", "weiss"))))


def _flaechen(bericht):
    from aiimaging import bildlesen
    farben, breite, _hoehe = bildlesen.lies_png_farben(bericht["material_id_png"])
    namen = {tuple(e["farbe_srgb_8bit"]): e["name"] for e in bericht["material_id_tabelle"]}
    return [namen.get(tuple(f), "") for f in farben], breite


@echt
def test_echt_der_baum_ist_weg_und_steht_mit_seite_in_den_worten(laeufe):
    vorher, nachher = _flaechen(laeufe["heute"])[0], _flaechen(laeufe["leer"])[0]
    assert "Baum_Laub_1" in vorher and "Baum_Laub_1" not in nachher and "Baum_Stamm_1" not in nachher
    for bauteil in ("Pergola am Baum", "Baum-Stütze", "Auto Pfosten", "Baum_7", "Wohnhaus Baum", "Baum_9"):
        assert bauteil in vorher and nachher.count(bauteil) >= vorher.count(bauteil), bauteil
    weg = laeufe["leer"]["weggelassen"]
    assert {t["name"] for t in weg["teile"]} == {"Baum_Stamm_1", "Baum_Laub_1"}
    assert all(t["abstand_haus_m"] > 4 and t["grund"] for t in weg["teile"])
    assert {t["name"] for t in weg["stehen_geblieben"]} == {
        "Pergola am Baum", "Baum-Stütze", "Auto Pfosten", "Baum_7", "Wohnhaus Baum", "Baum_9"}
    assert "weggelassen" not in laeufe["heute"]
    assert "ein Laubbaum links vom Haus, etwa 8 m hoch" in laeufe["leer"]["weggelassen"]["worte"]


@echt
def test_echt_der_netzabstand_sieht_auch_gekreuzte_staebe(tmp_path):
    """Zwei Staebe kreuzen sich mit 8 cm Luft: Keine Ecke liegt nah, die Kanten schon."""
    import subprocess

    from aiimaging import seams
    skript = tmp_path / "s.py"
    skript.write_text("""
import sys, bpy
sys.path.insert(0, %r)
import blender_depth_stage as b
def quader(name, lo, hi):
    bpy.ops.mesh.primitive_cube_add(size=1, location=[(p + q) / 2 for p, q in zip(lo, hi)])
    o = bpy.context.object; o.name = name; o.scale = [q - p for p, q in zip(lo, hi)]
    bpy.context.view_layer.update(); return o
a = quader("a", (-3, -.05, 0), (3, .05, .1))
c = quader("c", (-.05, -3, .18), (.05, 3, .28))
d = quader("d", (5, 5, 0), (6, 6, 1))
e = quader("e", (5.4, 5.4, .4), (5.6, 5.6, .6))
f = b._netzabstand([a, c, d, e])
print("MASS", round(f(0, 1, .5), 2), f(0, 2, .5), f(2, 3, .5))
""" % str(WURZEL / "src/aiimaging/runners"), encoding="utf-8")
    aus = subprocess.run([seams.finde_blender(), "-b", "--factory-startup", "--python", str(skript)],
                         capture_output=True, text=True, timeout=120).stdout
    assert "MASS 0.08 None 0.0" in aus, aus[-1500:]


@echt
def test_echt_das_haus_steht_punkt_fuer_punkt_gleich(laeufe):
    from aiimaging import bildlesen
    a, b = _flaechen(laeufe["heute"])[0], _flaechen(laeufe["leer"])[0]
    haus = [i for i, n in enumerate(a) if n == "Wand_Holz"]
    assert len(haus) > 500 and all(b[i] == "Wand_Holz" for i in haus)
    ta, tb = (bildlesen.lies_png_graustufen(laeufe[k]["depth_png"])[0] for k in ("heute", "leer"))
    nah = [i for i in haus if abs(ta[i] - tb[i]) > 2 / 65535]
    assert not nah and laeufe["heute"]["kamera"]["auge"] == laeufe["leer"]["kamera"]["auge"]


@echt
def test_echt_die_bretter_liegen_am_haus_und_das_weissmodell_bleibt_weiss(laeufe):
    assert laeufe["leer"]["umgebung"]["stoffe"]["materialien"] == {"Wand_Holz": "holz"}
    assert "stoffe" not in laeufe["weiss"]["umgebung"] and "weggelassen" not in laeufe["weiss"]


@echt
def test_echt_der_boden_reicht_ohne_streifen_bis_zum_horizont_und_nur_in_der_neuen_vorlage(laeufe):
    grad = {k: laeufe[k]["umgebung"]["hintergrund"]["boden"]["dunst_grad"] for k in laeufe}
    assert grad == {"heute": 6.0, "leer": stimmung.VORLAGE_DUNST_GRAD, "weiss": 6.0}
