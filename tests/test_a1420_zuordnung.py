"""A1420, Nachtrag: Die Wahl beim Namen trifft genau die Bauteile, die Liste und Bericht nennen.

Anlass (Gegenlesung A1420, B1, B2, B5): Blender kürzt lange Namen (4.2 auf 63 Byte) und zählt gleiche
durch («Putz 1.5» doppelt heisst beim zweiten «Putz 1.001»). Aus dem Namen in Blender ist der aus der
Datei darum nicht immer zu erraten; der Runner merkt ihn sich beim Laden. Dazu fünf Stellen, an
denen ein eingebauter Fehler keine Probe rot machte.
"""
from __future__ import annotations

import json
import os
import struct
import subprocess
import sys
from types import SimpleNamespace

import pytest

from aiimaging import abholer, materialwahl

import test_a1420_je_material as vorher
from test_kettenlauf_26august import _kette, _lauf
from test_knoten_material import _bestellung, _texturen
from test_n5_glas_bericht import _Material, _mesh, _runner as _blender
from test_skizze_frisch_a0094 import _attrappen, _bestellen_abholen, _szene, mappe  # noqa: F401

SCHICHTEN = "Holzständer hinterlüftet 160 mm + Dämmung Mineralwolle 200 mm + "
INNEN, AUSSEN = SCHICHTEN + "Gipsfaser innen", SCHICHTEN + "Holzschalung aussen"


# ============================================================ A · Zuordnung ohne Vermerk vom Laden

@pytest.mark.parametrize("name, gewaehlt, datei, treffer", [
    # B1: Der Nachbar mit demselben Anfang ist nicht gewählt, steht aber in der Datei.
    (INNEN.encode()[:63].decode(errors="ignore"), [INNEN], (INNEN, AUSSEN), None),
    (INNEN.encode()[:63].decode(errors="ignore"), [INNEN], (INNEN, "Beton"), INNEN),
    # B2: Blender ersetzt die Zahl am Ende, statt eine anzuhängen.
    ("Putz 1.001", ["Putz 1.5"], ("Putz 1.5", "Beton"), "Putz 1.5"),
    ("Putz 1.001", ["Putz 1.5"], ("Putz 1.5", "Putz 1.7"), None),
    ("Putz 1.001", ["Putz 1.5"], ("Putz 1.5", "Putz 1"), None),
    ("Putz 1.001", ["Beton"], ("Putz 1.5", "Beton"), None)])
def test_ohne_vermerk_wird_nichts_geraten(name, gewaehlt, datei, treffer):
    assert materialwahl.finde_material(name, gewaehlt, datei) == treffer


# ============================================================ B · der Vermerk vom Laden (Attrappe)

def _geladen(monkeypatch, b, paare, *, erweiterung=True):
    """``_glb_laden`` mit einem Lader, der die Erweiterung wie Blender aufruft."""
    lader = SimpleNamespace()
    if erweiterung is not None:
        monkeypatch.setitem(sys.modules, "io_scene_gltf2", lader)
    else:
        monkeypatch.setitem(sys.modules, "io_scene_gltf2", None)
    gerufen = []

    def gltf(filepath):
        gerufen.append(filepath)
        if erweiterung:
            for material, name in paare:
                lader.glTF2ImportUserExtension().gather_import_material_after_hook(
                    SimpleNamespace(name=name), None, material, None)

    b.bpy.ops.import_scene.gltf = gltf
    namen = b._glb_laden("haus.glb")
    assert gerufen == ["haus.glb"] and not hasattr(lader, "glTF2ImportUserExtension"), "nichts bleibt hängen"
    return namen


def _setze(monkeypatch, tmp_path, teile, paare, je):
    b = _blender(monkeypatch, teile)
    monkeypatch.setattr(b, "_material_aus_wahl", lambda art, wahl, ursprung: _Material(
        f"{art}:{wahl['id']}", **{b.MATERIAL_MARKE: art, b.URSPRUNG_MARKE: ursprung}))
    namen = _geladen(monkeypatch, b, paare)
    datei = tmp_path / "wahl.json"
    datei.write_text(json.dumps({"arten": {}, "je_material": {n: {"id": i, "karten": {}} for n, i in je.items()}}),
                     encoding="utf-8")
    return b, b._materialien_setzen(SimpleNamespace(materialien=str(datei), glb=str(tmp_path / "fehlt.glb")),
                                    dateinamen=namen)


def test_der_name_beim_laden_gilt_vor_dem_aus_blender(monkeypatch, tmp_path):
    paare = [(_Material(b), d) for b, d in (("Beton", "Beton"), ("Beton.001", "Beton"), ("Beton.002", "Beton.001"),
                                            ("Putz 1.5", "Putz 1.5"), ("Putz 1.001", "Putz 1.5"))]
    teile = [_mesh(f"Teil {k}", materialien=[m]) for k, (m, _) in enumerate(paare)]
    b, befund = _setze(monkeypatch, tmp_path, teile, paare, {"Beton": "fichte", "Putz 1.5": "klinker"})
    n = [o.material_slots[0].material for o in teile]
    assert [m.name for m in n] == ["je_material:fichte", "je_material:fichte", "Beton.002",
                                   "je_material:klinker", "je_material:klinker"]
    assert [befund["je_material"][k]["objekte"] for k in ("Beton", "Putz 1.5")] == [2, 2]
    # Die Kennung im Bild bleibt die von bisher: der Name in Blender, nicht der gewählte.
    assert [m.get(b.URSPRUNG_MARKE) for m in n] == ["Beton", "Beton.001", None, "Putz 1.5", "Putz 1.001"]


@pytest.mark.parametrize("erweiterung", [False, None])
def test_ein_lader_ohne_erweiterung_laedt_trotzdem(monkeypatch, erweiterung):
    b = _blender(monkeypatch, [])
    assert _geladen(monkeypatch, b, [(_Material("Beton"), "Beton")], erweiterung=erweiterung) == {}


# ============================================================ C · was keine Probe hielt (B5)

def test_auf_einer_skizze_kommt_kein_stoffsatz_dazu(monkeypatch, tmp_path, mappe):  # noqa: F811
    _texturen(tmp_path, monkeypatch)
    je = {"Holz": {"id": "fichte", "objekte": 1, "gelaende": 0, "sichtbar": 0.4}}
    monkeypatch.setitem(_bestellen_abholen.__globals__, "_attrappen", lambda: (
        lambda p, n: (p, vorher._mit_flaechen(n, je)))(*_attrappen()))
    szene = _szene(anweisung="a wooden canopy")
    szene["render"]["materialien"] = {"je_material": {"Holz": {"id": "fichte"}}}
    antwort, protokoll, ergebnis = _bestellen_abholen(tmp_path, mappe, szene)
    assert antwort["tat"] == abholer.TAT_VERARBEITET, antwort.get("grund")
    assert "spruce" not in protokoll["render"][0].prompt
    stand = ergebnis["angewandt"]["materialien_je_name"]
    assert stand["materialien"]["Holz"]["objekte"] == 1, "Die Textur gilt auch unter der Skizze."
    assert not any(stand["prompt_je_kamera"].values()), "Was nicht im Prompt steht, steht nicht im Ergebnis."


def test_das_ergebnis_nennt_vorgaben_und_gelaende_je_name(monkeypatch, tmp_path):
    _texturen(tmp_path, monkeypatch)
    ordner = _bestellung(tmp_path, {"je_material": {"Holz": {"id": "fichte"},
                                                    "Weg": {"id": "klinker", "massstab_m": 2}}})
    _, attrappen = _kette(tmp_path)
    je = {"Holz": {"id": "fichte", "objekte": 4, "gelaende": 3, "sichtbar": 0.1},
          "Weg": {"id": "klinker", "objekte": 0, "gelaende": 2, "sichtbar": 0.0}}
    antwort = _lauf(tmp_path, ordner, vorher._mit_flaechen(attrappen, je, nur_am_gelaende=["Weg"]))
    assert antwort["tat"] == abholer.TAT_VERARBEITET, antwort["grund"]
    m = antwort["ergebnis"]["angewandt"]["materialien_je_name"]["materialien"]
    assert [(m[n]["objekte"], m[n]["am_gelaende"]) for n in ("Holz", "Weg")] == [(4, 3), (0, 2)]
    assert "massstab_m" in m["Holz"]["vorgaben"] and "massstab_m" not in m["Weg"]["vorgaben"]


def test_der_runner_zaehlt_auch_die_bauteile_am_gelaende(monkeypatch, tmp_path):
    teile = [_mesh("IfcSite_1", materialien=[_Material("Holz")]), _mesh("IfcSite_2", materialien=[_Material("Holz")]),
             _mesh("IfcWall_3", materialien=[_Material("Holz")])]
    _, befund = _setze(monkeypatch, tmp_path, teile, [], {"Holz": "fichte"})
    assert (befund["je_material"]["Holz"]["gelaende"], befund["je_material"]["Holz"]["objekte"]) == (2, 1)
    assert befund["nur_am_gelaende"] == [] == befund["nicht_im_modell"]


# ============================================================ D · echtes Blender

def _glb(pfad, teile):
    """Je ``(Name des Teils, Name des Materials)`` ein Würfel im Raster, jeder mit eigenem Material."""
    ecken = [(x, y, z) for x in (0, 1) for y in (0, 1) for z in (0, 1)]
    seiten = (0, 1, 3, 0, 3, 2, 4, 6, 7, 4, 7, 5, 0, 4, 5, 0, 5, 1, 2, 3, 7, 2, 7, 6, 0, 2, 6, 0, 6, 4, 1, 5, 7, 1, 7, 3)
    roh = b"".join(struct.pack("<3f", *e) for e in ecken) + struct.pack("<36H", *seiten)
    js = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": list(range(len(teile)))}],
          "materials": [{"name": m, "pbrMetallicRoughness": {"baseColorFactor": [.5, .5, .5, 1]}} for _, m in teile],
          "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "indices": 1, "material": k}]}
                     for k in range(len(teile))],
          "nodes": [{"name": n, "mesh": k, "translation": [(k % 4) * 1.4, 0, (k // 4) * 1.4]}
                    for k, (n, _) in enumerate(teile)],
          "buffers": [{"byteLength": len(roh)}],
          "bufferViews": [{"buffer": 0, "byteLength": 96}, {"buffer": 0, "byteOffset": 96, "byteLength": 72}],
          "accessors": [{"bufferView": 0, "componentType": 5126, "count": 8, "type": "VEC3",
                         "min": [0, 0, 0], "max": [1, 1, 1]},
                        {"bufferView": 1, "componentType": 5123, "count": 36, "type": "SCALAR"}]}
    text = json.dumps(js).encode()
    text += b" " * (-len(text) % 4)
    pfad.write_bytes(struct.pack("<4sII", b"glTF", 2, 28 + len(text) + len(roh)) + struct.pack("<I4s", len(text), b"JSON")
                     + text + struct.pack("<I4s", len(roh), b"BIN\0") + roh)
    return pfad


GLEICH = "Sehr langer Name " * 16                       # 272 Byte: auch Blender 5 kürzt ihn
FAELLE = {
    "lang": ([INNEN, AUSSEN, INNEN], INNEN), "sehr lang": ([GLEICH + "a", GLEICH + "b"], GLEICH + "a"),
    "Zahl am Ende": (["Putz 1.5", "Putz 1.7", "Putz 1.5"], "Putz 1.5"),
    "doppelt und .001": (["Beton", "Beton", "Beton.001"], "Beton"),
    ".001 gewählt": (["Beton", "Beton", "Beton.001"], "Beton.001"),
    ".001 zuerst": (["Beton.001", "Beton", "Beton"], "Beton")}


@pytest.mark.skipif(not vorher.BPY, reason="AIIMAGING_PROBE_BPY nennt kein Python mit bpy")
@pytest.mark.parametrize("fall", FAELLE)
def test_liste_bericht_und_bild_nennen_dieselben_bauteile(tmp_path, fall):
    from PIL import Image
    import numpy as np
    materialien, gewaehlt = FAELLE[fall]
    # Das letzte Teil heisst nicht wie ein Bauteil einer IFC: Seine Kennung ist sein Material.
    teile = [(f"IfcBuildingElementProxy_Teil_{k}", m) for k, m in enumerate(materialien)]
    teile[-1] = ("Koerper", materialien[-1])
    glb = _glb(tmp_path / "m.glb", teile)
    karten = {}
    for k, farbe in (("Color", (200, 30, 30)), ("Roughness", (128,) * 3), ("Displacement", (128,) * 3)):
        karten[k] = str(tmp_path / f"{k}.png")
        Image.new("RGB", (8, 8), farbe).save(karten[k])
    wahl = tmp_path / "wahl.json"
    wahl.write_text(json.dumps({"arten": {}, "je_material": {gewaehlt: {"id": "fichte", "karten": karten}}}),
                    encoding="utf-8")

    def rechne(name, *mehr):
        lauf = subprocess.run([vorher.BPY, str(vorher.RUNNER), "--", "--glb", str(glb), "--out", str(tmp_path / name),
                               "--aufloesung", "128", "--samples", "4", *mehr], capture_output=True, text=True,
                              timeout=600, env={**os.environ, "PYTHONUTF8": "1"})
        assert lauf.returncode == 0, lauf.stderr[-2000:] + lauf.stdout[-2000:]
        return json.loads(next((tmp_path / name).glob("*.json")).read_text(encoding="utf-8"))

    ohne, mit = rechne("ohne"), rechne("mit", "--materialien", str(wahl))
    lies = lambda f: np.asarray(Image.open(mit[f]).convert("RGB")).astype(int)  # noqa: E731
    bild, kennung = lies("beauty_png"), lies("material_id_png")
    assert mit["material_id_tabelle"] == ohne["material_id_tabelle"], "Die Kennungen bleiben die von bisher."
    maske = {e["name"]: (kennung == e["farbe_srgb_8bit"]).all(axis=2) for e in mit["material_id_tabelle"]}
    rest = [n for n in maske if not n.startswith("IfcBuildingElementProxy")]
    assert len(rest) == 1 and len(maske) == len(teile), maske.keys()
    maske["Koerper"] = maske[rest[0]]
    rot = {n for n, _ in teile if (f := bild[maske[n]].mean(axis=0))[0] > f[2] + 40}
    assert rot == {n for n, m in teile if m == gewaehlt}
    stand = mit["materialien"]["je_material"][gewaehlt]
    liste = {m["name"]: m["bauteile"] for m in materialwahl.materialien_im_modell(glb)}
    assert stand["objekte"] == liste[gewaehlt] == len(rot)
    assert stand["sichtbar"] == pytest.approx(sum(maske[n].mean() for n in rot), abs=1e-5)
    ohne_kennung = rechne("knapp", "--materialien", str(wahl), "--ohne-material-id")["materialien"]
    assert ohne_kennung["je_material"][gewaehlt]["sichtbar"] is None
    assert not [k for k in (*ohne_kennung, *mit["materialien"]) if k.startswith("_")], "nur für den Lauf selbst"
