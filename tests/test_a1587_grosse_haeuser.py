"""«Grosse Häuser rechnen» (A1587): Auch ein IFC mit mehreren Tausend Bauteilen bekommt sein Grundbild.

Befund vom Heim-PC (23.12.2026): Zwei von drei Modellen scheiterten im ersten Grundbild. Jedes
Bauteil aus einer IFC trägt seine eigene Kennfarbe, und der Farbkreis hat nur 1301 davon.

Geprüft wird der Weg des Produkts: die Palette und ``_material_id_zuweisen`` aus dem Runner,
nicht eine Kopie. Der Lauf durch das echte Blender läuft nur, wo es eines gibt.
"""
from __future__ import annotations

import importlib.util
import json
import struct
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import pytest

from aiimaging import (abholer, bildlesen, bildschreiben, fenster_bauteile, formkandidaten, maske,
                       material_id, seams, varianten)

RUNNER = (Path(__file__).resolve().parents[1] / "src" / "aiimaging" / "runners"
          / "blender_depth_stage.py")

#: So viele Farben gibt der Farbkreis her; am Kandidaten eda0a1a6 war danach Schluss.
FARBKREIS = 1301


@pytest.fixture
def runner(monkeypatch):
    monkeypatch.setitem(sys.modules, "bpy", mock.MagicMock())
    spez = importlib.util.spec_from_file_location("blender_pruefling_a1587", RUNNER)
    modul = importlib.util.module_from_spec(spez)
    spez.loader.exec_module(modul)
    return modul


def _namen(n: int) -> list[str]:
    """``n`` Bauteile, eines davon Gelände und jedes zehnte aus Glas."""
    return ["IfcSite_Gelaende_0"] + [
        f"IfcWindow_Glas-{i:05d}_x" if i % 10 == 0 else f"IfcBeam_Teil-{i:05d}_x"
        for i in range(1, n)]


def _tabelle(runner, monkeypatch, n: int, kontext=None) -> list[dict]:
    """Die Tabelle aus dem echten ``_material_id_zuweisen``; Blender ist nachgestellt."""
    objekte = []
    for name in _namen(n):
        obj = mock.Mock(type="MESH", material_slots=[])
        obj.name, obj.data.name = name, f"netz-{name}"
        objekte.append(obj)
    monkeypatch.setattr(runner, "bpy", SimpleNamespace(
        data=SimpleNamespace(objects=objekte, materials=[])))
    monkeypatch.setattr(runner, "_ist_kontext", lambda o: False)
    monkeypatch.setattr(runner, "_kontext_materialzahl", lambda o: 0)
    monkeypatch.setattr(runner, "_emissions_material", lambda name, farbe: name)
    return runner._material_id_zuweisen(kontext)[0]


def _farben(tabelle) -> list[tuple]:
    return [tuple(e["farbe_srgb_8bit"]) for e in tabelle]


# ── Satz 1, 2 und 4: jede Kennung eine Farbe, die ersten wie bisher, schnell ──────────

@pytest.mark.parametrize("n", [1301, 1302, 5000, 20000])
def test_jedes_bauteil_bekommt_eine_eigene_kennfarbe(runner, monkeypatch, n):
    tabelle = _tabelle(runner, monkeypatch, n)
    farben = _farben(tabelle)
    assert [e["name"] for e in tabelle] == sorted(_namen(n))
    assert len(farben) == n == len(set(farben))
    assert (0, 0, 0) not in farben and (255, 255, 255) not in farben
    for e in tabelle:
        assert [round(k * 255.0) for k in e["farbe_srgb"]] == e["farbe_srgb_8bit"]


def test_die_ersten_farben_sind_genau_die_bisherigen(runner, monkeypatch):
    """Die alte Vergabe, hier ausgeschrieben: der Farbkreis, Vergebenes übersprungen."""
    bisher, belegt, folge = [], set(), 0
    while len(bisher) < FARBKREIS:
        farbe = runner._id_farbe_srgb(folge)
        folge += 1
        acht = tuple(int(round(k * 255.0)) for k in farbe)
        if acht not in belegt:
            belegt.add(acht)
            bisher.append(([round(k, 6) for k in farbe], list(acht)))
    for n in (3, 1052, FARBKREIS, 5000):
        tabelle = _tabelle(runner, monkeypatch, n)
        assert [(e["farbe_srgb"], e["farbe_srgb_8bit"]) for e in tabelle[:FARBKREIS]] == bisher[:n]


def test_eine_rundung_macht_aus_keinem_bauteil_ein_anderes(runner, monkeypatch):
    """Jede neue Farbe liegt von jeder anderen in einem Kanal mindestens 4 Stufen weg."""
    farben = _farben(_tabelle(runner, monkeypatch, 5000))
    alle = set(farben)
    nachbarn = [(r, g, b) for r in range(-3, 4) for g in range(-3, 4) for b in range(-3, 4)
                if (r, g, b) != (0, 0, 0)]
    for f in farben[FARBKREIS::7]:
        assert not any((f[0] + r, f[1] + g, f[2] + b) in alle for r, g, b in nachbarn)


def test_die_zweite_farbfolge_gibt_jede_farbe_einmal_und_endet_laut():
    n = material_id.WEITERE_KENNFARBEN
    assert len({tuple(round(k * 255) for k in material_id.weitere_kennfarbe(i))
                for i in range(n)}) == n >= 100_000
    with pytest.raises(material_id.MaterialIdError):
        material_id.weitere_kennfarbe(n)


def test_zwanzigtausend_kennungen_sind_unter_zwei_sekunden_geplant(runner):
    objekte = [{"name": f"IfcBeam_{i:05d}", "mesh": f"m{i}", "slots": [], "ifc": True}
               for i in range(20000)]
    anfang = time.perf_counter()
    material_id.plane_material_ids(objekte, runner._id_farbe_srgb, material_id.weitere_kennfarbe)
    assert time.perf_counter() - anfang < 2.0


@pytest.mark.parametrize("n", [3, 1290, 1301, 1302, 5000])
def test_der_splat_teilt_seine_farbe_mit_keinem_bauteil(runner, monkeypatch, n):
    splat = mock.Mock()
    splat.name = "Bestand-Splat"
    farben = _farben(_tabelle(runner, monkeypatch, n, (splat, mock.MagicMock())))
    assert len(farben) == n + 1 == len(set(farben))


# ── Satz 3: jeder Rückleser findet jedes von 5000 Bauteilen wieder ────────────────────

@pytest.fixture
def pass_5000(runner, monkeypatch, tmp_path):
    """Ein ID-Pass als Datei: je Bauteil ein Bildpunkt, danach 40 Punkte Hintergrund."""
    tabelle = _tabelle(runner, monkeypatch, 5000)
    farben = _farben(tabelle) + [(0, 0, 0)] * 40
    png = tmp_path / "material_id.png"
    bildschreiben.schreibe_farb_png(png, farben, 90, 56)
    gelesen, b, h = bildlesen.lies_png_farben(png)
    assert (b, h) == (90, 56) and [tuple(f) for f in gelesen] == farben
    return tabelle, gelesen, png


def test_die_bauwerksmaske_findet_jedes_bauteil(pass_5000):
    tabelle, gelesen, _png = pass_5000
    befund = maske.bauwerksmaske(gelesen, tabelle)
    assert befund["n_unbekannt"] == 0 and befund["n_hintergrund"] == 40
    assert befund["n_gelaende"] == 1 and befund["n_bauwerk"] == 4999
    assert befund["maske"] == [e["name"] != "IfcSite_Gelaende_0" for e in tabelle] + [False] * 40
    assert not any("dieselbe Kennfarbe" in w for w in befund["warnungen"])


def test_die_kontextmaske_kennt_jede_farbe(pass_5000):
    tabelle, _gelesen, png = pass_5000
    befund = maske.kontextmaske_aus_lauf(png, {"material_id_tabelle": tabelle})
    assert befund.get("n_unbekannt", 0) == 0


def test_die_fensterpruefung_trifft_genau_das_glas(pass_5000):
    tabelle, gelesen, _png = pass_5000
    glas = varianten.glasfarben(tabelle)
    getroffen = [e["name"] for e, f in zip(tabelle, gelesen) if tuple(f) in glas]
    assert getroffen == [e["name"] for e in tabelle if "Glas" in e["name"]]
    assert len(getroffen) == 499
    ausser = varianten.nicht_fassade_farben(tabelle)
    assert [e["name"] for e, f in zip(tabelle, gelesen) if tuple(f) in ausser] == [
        "IfcSite_Gelaende_0"]


def test_die_formpruefung_zaehlt_jede_flaeche(pass_5000):
    _tabelle_, gelesen, _png = pass_5000
    assert len(set(formkandidaten.flaechen_aus_farben(gelesen))) == 5001


def test_der_haeufigste_stoff_ist_ein_bauteil_und_nie_zwei(pass_5000):
    """Der Ring ums Glas (``fenster_bauteile``) wählt nach genauer Farbe."""
    _tabelle_, gelesen, _png = pass_5000
    zeile = [gelesen[4000]] * 3 + [gelesen[4001]] * 2
    ring = fenster_bauteile._haeufigster_stoff(zeile, {0: 0b11111}, {}, {0: 0b11111}, 5)
    assert sorted(ring) == [0, 1, 2]


def test_der_abholer_liefert_die_ganze_tabelle(pass_5000):
    tabelle, _gelesen, png = pass_5000
    bericht = {"material_id_png": str(png), "material_id_tabelle": tabelle}
    ebene, = abholer.ebenen_dieser_kamera(bericht, "sued", ["material-id"])
    assert [(e["name"], e["farbe_srgb_8bit"]) for e in ebene["bedeutung"]["tabelle"]] == [
        (e["name"], e["farbe_srgb_8bit"]) for e in tabelle]


# ── Satz 6: vom glb bis zum Grundbild ─────────────────────────────────────────────────

def _haus_glb(ziel: Path, spalten: int, zeilen: int) -> int:
    """Ein künstliches Haus: eine Fassade aus einzelnen Platten auf einer Bodenplatte."""
    ecken = [(x, y, z) for x in (0.0, 1.0) for y in (0.0, 1.0) for z in (0.0, 1.0)]
    dreiecke = [0, 1, 3, 0, 3, 2, 4, 6, 7, 4, 7, 5, 0, 4, 5, 0, 5, 1,
                2, 3, 7, 2, 7, 6, 0, 2, 6, 0, 6, 4, 1, 5, 7, 1, 7, 3]
    daten = b"".join(struct.pack("<3f", *e) for e in ecken) + struct.pack("<36H", *dreiecke)
    breite = float(spalten)
    knoten = [{"name": "IfcSite_Gelaende_0", "scale": [breite + 8, 0.2, 12.0],
               "translation": [-4.0, -0.2, -6.0]}]
    knoten += [{"name": f"IfcWall_Platte-{z:03d}-{s:03d}_x", "scale": [0.9, 0.9, 0.4],
                "translation": [float(s), float(z), 0.0]}
               for z in range(zeilen) for s in range(spalten)]
    for i, k in enumerate(knoten):
        k["mesh"] = i
    gltf = {
        "asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": list(range(len(knoten)))}],
        "nodes": knoten,
        "meshes": [{"name": f"netz-{i}", "primitives": [{"attributes": {"POSITION": 0},
                                                         "indices": 1}]}
                   for i in range(len(knoten))],
        "accessors": [{"bufferView": 0, "componentType": 5126, "count": 8, "type": "VEC3",
                       "min": [0, 0, 0], "max": [1, 1, 1]},
                      {"bufferView": 1, "componentType": 5123, "count": 36, "type": "SCALAR"}],
        "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": 96},
                        {"buffer": 0, "byteOffset": 96, "byteLength": 72}],
        "buffers": [{"byteLength": len(daten)}]}
    text = json.dumps(gltf).encode()
    text += b" " * (-len(text) % 4)
    ziel.write_bytes(struct.pack("<III", 0x46546C67, 2, 28 + len(text) + len(daten))
                     + struct.pack("<II", len(text), 0x4E4F534A) + text
                     + struct.pack("<II", len(daten), 0x004E4942) + daten)
    return len(knoten)


def _mit_blender() -> bool:
    try:
        return Path(seams.finde_blender()).is_file()
    except seams.SeamError:
        return False


@pytest.mark.skipif(not _mit_blender(), reason="kein Blender in dieser Umgebung")
def test_ein_haus_mit_1501_bauteilen_bekommt_sein_grundbild(tmp_path):
    glb = tmp_path / "haus.glb"
    n = _haus_glb(glb, 50, 30)
    assert n == 1501
    bericht = seams.glb_zu_multipass(glb, tmp_path / "aus", up_axis="Y", aufloesung=1024,
                                     samples=1, auge=(25.0, -80.0, 15.0),
                                     blick_auf=(25.0, 0.0, 15.0))
    assert Path(bericht["beauty_png"]).is_file()
    tabelle = bericht["material_id_tabelle"]
    assert len(tabelle) == n
    gelesen, _b, _h = bildlesen.lies_png_farben(bericht["material_id_png"])
    im_bild = {tuple(f) for f in gelesen} - {(0, 0, 0)}
    assert im_bild <= set(_farben(tabelle)), "Blender hat eine Kennfarbe gerundet"
    platten = {tuple(e["farbe_srgb_8bit"]) for e in tabelle if "Platte" in e["name"]}
    assert platten <= im_bild, f"{len(platten - im_bild)} Platten fehlen im Bild"
    assert maske.bauwerksmaske(gelesen, tabelle)["n_unbekannt"] == 0
