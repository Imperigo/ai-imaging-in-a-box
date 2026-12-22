"""A1384 «IFC bringt Material mit»: Name und Farbe kommen in die glb, auch wenn die IFC sie nicht
an den Körper hängt.

**Anlass (Heim-PC-Lauf A1193, 22.12.2026):** 1052 Bauteile, alle ``IfcBuildingElementProxy``, 82
Materialien in der Datei, 0 in der glb. ``tests/test_ifc_stile.py`` griff daran nicht, weil ihre
Datei jeden Körper mit einem eigenen ``IfcStyledItem`` ausstattet. Nur diesen Weg und das einzelne
Material mit Farbe legt ifcopenshell an die Dreiecke; alle anderen kommen als namenloses Grau an.

1 · Regeln ohne ifcopenshell · 2 · die Umwandlung an erzeugten Dateien (``.venv-ifc``) · 3 · die
Materialwahl in Blender (Attrappe): Ein Material ohne Farbe sperrt sie nicht (Runde 2)."""
from __future__ import annotations

import importlib.util
import json
import struct
import subprocess
from pathlib import Path

import pytest

WURZEL = Path(__file__).resolve().parents[1]
RUNNER = WURZEL / "src" / "aiimaging" / "runners" / "ifc_to_glb_runner.py"


def _runner():
    spez = importlib.util.spec_from_file_location("a1384_pruefling", RUNNER)
    modul = importlib.util.module_from_spec(spez)
    spez.loader.exec_module(modul)
    return modul


def _m(name, farbe=None, durchsicht=None):
    return {"kennung": 7, "name": name, "farbe_srgb": farbe, "durchsicht": durchsicht}


# ======================================================================================
# 1 · Die Regeln
# ======================================================================================

def test_ein_material_ohne_farbe_behaelt_den_namen_und_bekommt_keine():
    assert _runner()._ein_stil([_m("Holz")]) == _m("Holz")


def test_mehrere_materialien_tragen_alle_namen_und_keine_geratene_farbe():
    stil = _runner()._ein_stil([_m("Putz", [1, 1, 1]), _m("Backstein", [.6, .2, .1])])
    assert stil["name"] == "Putz + Backstein" and stil["farbe_srgb"] is None


def test_sind_sich_alle_einig_gilt_die_farbe():
    stil = _runner()._ein_stil([_m("Putz", [1, 1, 1]), _m("Gips", [1, 1, 1])])
    assert stil["name"] == "Putz + Gips" and stil["farbe_srgb"] == [1, 1, 1]


def test_ohne_material_kein_eintrag():
    assert _runner()._ein_stil([]) is None


@pytest.mark.parametrize("materialien", [
    [_m("Glas")], [_m("Rahmen"), _m("Glas")], [_m("Rahmen", [1, 1, 1]), _m("Glas", [1, 1, 1])]])
def test_ein_fenster_wird_nicht_wegen_eines_namens_zur_scheibe(materialien):
    """«Glas» im Namen nähme das ganze Fenster von der Wahl «fenster» aus: Eine bestehende Wahl
    wirkte nach dem Neuladen nicht mehr."""
    assert _runner()._ein_stil(materialien, oeffnung=True) is None


def test_ein_fenster_mit_einem_material_und_farbe_bekommt_es():
    glas = _m("Glas", [.7, .8, .9], .8)
    assert _runner()._ein_stil([glas], oeffnung=True) == glas


def test_neutral_ist_grau_und_nicht_weiss():
    pytest.importorskip("trimesh")
    farbe = _runner()._glb_material(_m("Holz")).baseColorFactor
    assert [int(k) for k in farbe] == [204, 204, 204, 255]


@pytest.mark.parametrize("name,objekttyp,gelaende", [
    ("Gelände", None, True), ("Terrain Nord", None, True), ("Mesh 12", "Gelaende", True),
    ("Geländefläche", None, True),
    ("Geländer Balkon", None, False), ("Haus", None, False), ("Bodenplatte", None, False),
    (None, None, False)])
def test_ein_proxy_ist_gelaende_wenn_die_datei_ihn_so_nennt(name, objekttyp, gelaende):
    merkmale = _runner().knoten_merkmale("IfcBuildingElementProxy", "NOTDEFINED", None,
                                         objekttyp=objekttyp, name=name)
    assert (merkmale.get("role") == "ground") is gelaende


def test_andere_klassen_bleiben_bauwerk_auch_mit_gelaendewort():
    assert "role" not in _runner().knoten_merkmale("IfcWall", None, None, name="Terrain Wand")


def test_die_flaeche_sagt_was_an_farbe_fehlt():
    r = _runner()
    materialien = [_m("Holz"), _m("Putz", [1, 1, 1])]
    text = " ".join(r.warnungen_aus_bestand({"IfcWall": 3, "IfcRoof": 1}, 0, materialien, 4))
    assert "MATERIAL OHNE FARBE: 1 von 2" in text and "Bei 4 Bauteil(en)" in text
    assert "KEINE FARBEN" not in text, "Der Satz sagt, die glb habe kein Material; sie hat eines."
    assert r.warnungen_aus_bestand({"IfcWall": 3, "IfcRoof": 1}, 1, materialien[1:], 0) == []


# ======================================================================================
# 2 · Die Umwandlung
# ======================================================================================

def _ifc_python():
    from aiimaging import seams
    try:
        return str(seams.finde_ifc_python())
    except Exception:                                  # noqa: BLE001
        return None


mit_ifc = pytest.mark.skipif(_ifc_python() is None or not Path(_ifc_python()).exists(),
                             reason=".venv-ifc fehlt")

#: Schreibt eine IFC, in der jedes Bauteil ein Proxy ist. ``sys.argv``: Ziel, Schema, Fälle.
ERZEUGER = '''
import sys, ifcopenshell, ifcopenshell.guid as g
ziel, S, faelle = sys.argv[1], sys.argv[2], sys.argv[3:]
f = ifcopenshell.file(schema=S); alt = S == "IFC2X3"
P = lambda *c: f.createIfcCartesianPoint([float(x) for x in c])
D = lambda *c: f.createIfcDirection([float(x) for x in c])
A = lambda *c: f.createIfcAxis2Placement3D(P(*c), D(0, 0, 1), D(1, 0, 0))
oh = None
if alt:
    o = f.createIfcOrganization(None, "x")
    oh = f.createIfcOwnerHistory(f.createIfcPersonAndOrganization(f.createIfcPerson(None, "x"), o),
                                 f.createIfcApplication(o, "1", "x", "x"), None, "ADDED",
                                 None, None, None, 0)
m = f.createIfcGeometricRepresentationContext(None, "Model", 3, 1e-5, A(0, 0, 0), None)
f.createIfcProject(g.new(), oh, "Muster", None, None, None, None, [m],
                   f.createIfcUnitAssignment([f.createIfcSIUnit(None, "LENGTHUNIT", None, "METRE")]))
def stil(name, rgb, *was):
    was = was or [f.createIfcSurfaceStyleRendering(f.createIfcColourRgb(None, *map(float, rgb)), 0.0,
                  None, None, None, None, None, None, "FLAT")]
    s = f.createIfcSurfaceStyle(name, "BOTH", list(was))
    return f.createIfcPresentationStyleAssignment([s]) if alt else s
def mat(name, rgb=None):
    x = f.createIfcMaterial(name)
    if rgb:
        ding = f.createIfcStyledItem(None, [stil(name, rgb)], None)
        f.createIfcMaterialDefinitionRepresentation(
            None, None, [f.createIfcStyledRepresentation(m, "Style", "Material", [ding])], x)
    return x
def quader():
    return f.createIfcExtrudedAreaSolid(f.createIfcRectangleProfileDef(
        "AREA", None, f.createIfcAxis2Placement2D(P(.5, .5), None), 1., 1.), A(0, 0, 0), D(0, 0, 1), 1.)
def netz(farben=None, folge=None, deckung=None, vieleck=False):
    ecken = f.createIfcCartesianPointList3D([[0., 0., 0.], [1., 0., 0.], [0., 1., 0.], [0., 0., 1.]])
    seiten = [[1, 3, 2], [1, 2, 4], [2, 3, 4], [1, 4, 3]]
    t = (f.createIfcPolygonalFaceSet(ecken, True, [f.createIfcIndexedPolygonalFace(s) for s in seiten], None)
         if vieleck else f.createIfcTriangulatedFaceSet(ecken, None, True, seiten, None))
    if farben:
        f.createIfcIndexedColourMap(t, deckung, f.createIfcColourRgbList(farben), folge)
    return t
n = 0
def teil(name, koerper, material=None, art="IfcBuildingElementProxy"):
    global n; n += 1
    p = f.create_entity(art, GlobalId=g.new(), OwnerHistory=oh, Name=name,
        ObjectPlacement=f.createIfcLocalPlacement(None, A(n * 3, 0, 0)),
        Representation=f.createIfcProductDefinitionShape(None, None, [
            f.createIfcShapeRepresentation(m, "Body", "SolidModel", koerper)]))
    if material:
        f.createIfcRelAssociatesMaterial(g.new(), oh, None, None, [p], material)
    return p
def schichten(*ms):
    return f.createIfcMaterialLayerSet([f.createIfcMaterialLayer(x, .1, None) for x in ms], "S")
ROT, BLAU = [1., 0., 0.], [0., 0., 1.]
if "name" in faelle: teil("a", [quader()], mat("Holz"))
if "farbe" in faelle: teil("b", [quader()], mat("Sichtbeton", (.5, .5, .4)))
if "liste1" in faelle: teil("c", [quader()], f.createIfcMaterialList([mat("Kupfer", (.7, .4, .2))]))
if "liste2" in faelle: teil("d", [quader()], f.createIfcMaterialList([mat("Putz", (.9, .9, .9)), mat("Zink", (.4, .4, .5))]))
if "schichten" in faelle: teil("e", [quader()], schichten(mat("Lehm"), None, mat("Stroh")))
if "schicht" in faelle: teil("e1", [quader()], f.createIfcMaterialLayerSetUsage(
    schichten(mat("Schiefer", (.2, .2, .3))), "AXIS2", "POSITIVE", 0.))
if "tabelle" in faelle: teil("f", [netz([ROT, BLAU], [2, 1, 2, 2])], mat("Kunststoff"))
if "tabelle1" in faelle: teil("g", [netz([ROT, BLAU], [2, 2, 2, 2], .25, True)])
if "tabellevieleck" in faelle: teil("g2", [netz([ROT, BLAU], [1, 1, 2, 2], None, True)], mat("Gummi"))
if "typ" in faelle:
    t = f.create_entity("IfcBuildingElementProxyType", GlobalId=g.new(), OwnerHistory=oh, Name="T", PredefinedType="NOTDEFINED")
    f.createIfcRelDefinesByType(g.new(), oh, None, None, [teil("h", [quader()])], t)
    f.createIfcRelAssociatesMaterial(g.new(), oh, None, None, [t], mat("Ziegel"))
if "huelle" in faelle:
    e = [P(0, 0, 0), P(1, 0, 0), P(0, 1, 0), P(0, 0, 1)]
    h = f.createIfcClosedShell([f.createIfcFace([f.createIfcFaceOuterBound(f.createIfcPolyLoop(
        [e[k] for k in s]), True)]) for s in ((0, 2, 1), (0, 1, 3), (1, 2, 3), (0, 3, 2))])
    f.createIfcStyledItem(h, [stil("Blech", (.2, .3, .4))], None)
    teil("i", [f.createIfcFacetedBrep(h)], mat("Anders"))
if "textur" in faelle:
    q = quader(); f.createIfcStyledItem(q, [stil("Tapete", None, f.createIfcSurfaceStyleRefraction(1.5, None))], None)
    teil("j", [q])
if "halb" in faelle:
    q = quader(); f.createIfcStyledItem(q, [stil("Lack", (.1, .8, .1))], None)
    teil("k", [q, netz()], mat("Kern"))
if "netze" in faelle:
    teil("p", [netz([ROT, BLAU], [2, 1, 2, 2]), netz([ROT, BLAU], [1, 2, 2, 2]), quader()], mat("Lehm"))
if "huellen" in faelle:
    def brep(name, rgb, x):
        e = [P(x, 0, 0), P(x + 1, 0, 0), P(x, 1, 0), P(x, 0, 1)]
        h = f.createIfcClosedShell([f.createIfcFace([f.createIfcFaceOuterBound(f.createIfcPolyLoop(
            [e[k] for k in s]), True)]) for s in ((0, 2, 1), (0, 1, 3), (1, 2, 3), (0, 3, 2))])
        f.createIfcStyledItem(h, [stil(name, rgb)], None)
        return f.createIfcFacetedBrep(h)
    teil("q", [brep("Blech", (.2, .3, .4), 0), brep("Lack", (.9, .1, .1), 2)], mat("Stahl"))
if "scheibe" in faelle:
    WEISS = [1., 1., 1.]
    teil("Wand", [netz([WEISS], [1] * 4)]); teil("Scheibe", [netz([WEISS], [1] * 4, .3)])
if "gleichnamig" in faelle:
    for name, durch in (("dicht", 0.), ("klar", .7)):
        q = quader(); f.createIfcStyledItem(q, [stil("Weiss", None, f.createIfcSurfaceStyleRendering(
            f.createIfcColourRgb(None, 1., 1., 1.), durch, None, None, None, None, None, None, "FLAT"))], None)
        teil(name, [q])
if "viele" in faelle:
    for k in range(48): teil(f"Teil {k}", [quader()], mat(f"Stoff {k:02d}"))
if "moebel" in faelle: teil("Tisch", [quader()], mat("Eiche"), "IfcFurniture")
if "platte" in faelle:
    teil("Platte", [quader()], schichten(mat("Beton", (.5, .5, .5)), mat("Terrain", (.5, .5, .5))), "IfcSlab")
if "loch" in faelle:
    w = teil("n", [netz([ROT, BLAU], [2, 1, 2, 2])], mat("Kork"), "IfcWall")
    o = f.create_entity("IfcOpeningElement", GlobalId=g.new(), Name="O", ObjectPlacement=w.ObjectPlacement,
        Representation=f.createIfcProductDefinitionShape(None, None, [f.createIfcShapeRepresentation(m, "Body",
            "SweptSolid", [f.createIfcExtrudedAreaSolid(f.createIfcRectangleProfileDef("AREA", None,
                f.createIfcAxis2Placement2D(P(.2, .2), None), .1, .1), A(0, 0, -1), D(0, 0, 1), 3.)])]))
    f.createIfcRelVoidsElement(g.new(), None, None, None, w, o)
if "kaputt" in faelle:
    q = netz([ROT, BLAU], [1, 1, 2, 2]); teil("o", [q])
if "nichts" in faelle: teil("l", [quader()])
if "fenster" in faelle: teil("m", [quader()], f.createIfcMaterialList([mat("Rahmen"), mat("Glas")]), "IfcWindow")
if "gelaende" in faelle: teil("Gelände Bestand", [quader()], mat("Wiese"))
f.write(ziel)
if "kaputt" in faelle:                                 # Verweis auf nichts, wie nach einem Abbruch
    text = open(ziel, encoding="utf-8").read(); import re
    open(ziel, "w", encoding="utf-8").write(re.sub(r"(IFCINDEXEDCOLOURMAP\\(#\\d+,[^,]*,)#\\d+", r"\\1$", text))
'''


def _wandle(tmp_path, *faelle, schema="IFC4"):
    from aiimaging.seams import ifc_zu_glb
    ifc, glb = tmp_path / "t.ifc", tmp_path / "t.glb"
    lauf = subprocess.run([_ifc_python(), "-c", ERZEUGER, str(ifc), schema, *faelle],
                          capture_output=True, text=True, timeout=120)
    assert lauf.returncode == 0, lauf.stderr[-2000:]
    bericht = ifc_zu_glb(ifc, glb)
    assert bericht["status"] == "ok", bericht.get("error")
    b = glb.read_bytes()
    return bericht, json.loads(b[20:20 + struct.unpack_from("<I", b, 12)[0]])


def _materialien(js) -> dict:
    return {m["name"]: m for m in js.get("materials") or ()}


def _farbe(material) -> list:
    return material["pbrMetallicRoughness"]["baseColorFactor"]


@mit_ifc
@pytest.mark.parametrize("schema", ["IFC4", "IFC2X3"])
def test_jedes_material_der_datei_steht_in_der_glb(tmp_path, schema):
    """Der Fall aus Projekt 1: nur Proxys, das Material nur zugewiesen. Vorher kam davon einzig
    «Sichtbeton» und «Schiefer» an (ein einzelnes Material mit Farbe)."""
    bericht, js = _wandle(tmp_path, "name", "farbe", "liste1", "liste2", "schichten", "schicht",
                          "typ", schema=schema)
    farben = {m["name"]: m["farbe_srgb"] for m in bericht["materialien"]}
    assert farben == {"Holz": None, "Sichtbeton": [.5, .5, .4], "Kupfer": [.7, .4, .2],
                      "Putz + Zink": None, "Lehm + Stroh": None, "Schiefer": [.2, .2, .3],
                      "Ziegel": None}
    assert set(_materialien(js)) == set(farben)
    assert bericht["n_bauteile_mit_stil"] == 7 and bericht["n_bauteile_ohne_stil"] == 0
    assert bericht["n_bauteile_mehrere_materialien"] == 2
    kupfer = _farbe(_materialien(js)["Kupfer"])
    assert kupfer[0] == pytest.approx(_runner().srgb_zu_linear(.7), abs=1 / 255)
    neutral = _farbe(_materialien(js)["Holz"])
    assert neutral[:3] == pytest.approx([.8] * 3, abs=1 / 255), "Weiss wäre eine erfundene Farbe."


@mit_ifc
def test_die_farbtabelle_am_netz_kommt_an_die_richtigen_dreiecke(tmp_path):
    bericht, js = _wandle(tmp_path, "tabelle", "tabelle1")
    stoffe = _materialien(js)
    assert set(stoffe) == {"Kunststoff #FF0000", "Kunststoff #0000FF", "Farbe #0000FF, Deckung 25 %"}
    assert _farbe(stoffe["Kunststoff #FF0000"])[:3] == [1, 0, 0]
    assert stoffe["Farbe #0000FF, Deckung 25 %"]["extensions"]["KHR_materials_transmission"] == {
        "transmissionFactor": .75}
    # Rot ist nur das zweite Dreieck, die Seite y=0 (die glb führt die Ecken in Metern der IFC).
    rot = js["materials"].index(stoffe["Kunststoff #FF0000"])
    prim = [p for n in js["meshes"] for p in n["primitives"] if p.get("material") == rot]
    assert [js["accessors"][p["indices"]]["count"] for p in prim] == [3]
    ecken = js["accessors"][prim[0]["attributes"]["POSITION"]]
    assert [b - a for a, b in zip(ecken["min"], ecken["max"])] == [1, 0, 1]


@mit_ifc
def test_eine_unsichere_farbtabelle_faerbt_nichts(tmp_path):
    """Vielecke und ausgeschnittene Netze zerlegt ifcopenshell selbst: Welche Farbe zu welchem
    Dreieck gehört, ist offen."""
    bericht, js = _wandle(tmp_path, "tabellevieleck", "loch")
    assert {m["name"]: m["farbe_srgb"] for m in bericht["materialien"]} == {
        "Gummi": None, "Kork": None}


def test_eine_farbtabelle_braucht_die_folge_der_datei():
    from types import SimpleNamespace as N
    karte = N(ColourIndex=[1, 2], Colours=N(ColourList=[(1., 0., 0.), (0., 0., 1.)]), Opacity=None,
              id=lambda: 9)
    netz = N(HasColours=[karte], is_a=lambda k: k == "IfcTriangulatedFaceSet")
    r = _runner()
    assert r._farbtabelle(netz, 2, "Kork")[1] == [0, 1]
    assert r._farbtabelle(netz, 3, "Kork") is None
    assert r._farbtabelle(netz, 2, "Kork", ausgeschnitten=True) is None
    karte.ColourIndex = [1, 3]
    assert r._farbtabelle(netz, 2, "Kork") is None, "Die Nummer zeigt auf keine Farbe."


@mit_ifc
def test_eine_kaputte_angabe_kostet_nicht_das_modell(tmp_path):
    bericht, js = _wandle(tmp_path, "kaputt", "farbe")
    assert bericht["n_elements"] == 2 and set(_materialien(js)) == {"Sichtbeton"}
    assert bericht["n_bauteile_material_unlesbar"] == 1
    assert any("MATERIAL NICHT LESBAR: Bei 1" in w for w in bericht["warnungen"])


@mit_ifc
@pytest.mark.parametrize("schema", ["IFC4", "IFC2X3"])
def test_der_stil_an_der_huelle_gilt_vor_dem_material(tmp_path, schema):
    bericht, _ = _wandle(tmp_path, "huelle", schema=schema)
    assert [(m["name"], m["farbe_srgb"]) for m in bericht["materialien"]] == [
        ("Blech", [.2, .3, .4])]


@mit_ifc
def test_ein_stil_ohne_farbe_ist_neutral_und_nicht_schwarz(tmp_path):
    bericht, js = _wandle(tmp_path, "textur")
    assert bericht["materialien"][0]["name"] == "Tapete"
    assert bericht["materialien"][0]["farbe_srgb"] is None
    assert _farbe(_materialien(js)["Tapete"])[0] == pytest.approx(.8, abs=1 / 255)


@mit_ifc
def test_ohne_material_bleibt_neutral_und_was_einen_stil_hat_behaelt_ihn(tmp_path):
    bericht, js = _wandle(tmp_path, "nichts", "halb")
    assert {m["name"]: m["farbe_srgb"] for m in bericht["materialien"]} == {
        "Lack": [.1, .8, .1], "Kern": None}
    assert bericht["n_bauteile_ohne_stil"] == 1
    ohne = [k for k in js["nodes"] if "_l_" in str(k.get("name"))]
    assert len(ohne) == 1
    assert all("material" not in p for p in js["meshes"][ohne[0]["mesh"]]["primitives"])


@mit_ifc
def test_ein_fenster_mit_zwei_materialien_bleibt_waehlbar(tmp_path):
    bericht, js = _wandle(tmp_path, "fenster", "name")
    assert set(_materialien(js)) == {"Holz"}
    assert any("MEHRERE MATERIALIEN" in w for w in bericht["warnungen"])


@mit_ifc
def test_ein_proxy_namens_gelaende_zaehlt_nicht_zum_bauwerk(tmp_path):
    from aiimaging import kosmo_szene
    bericht, _ = _wandle(tmp_path, "farbe", "gelaende")
    assert bericht["n_gelaende_knoten"] == 1 and bericht["n_bauwerk"] == 1
    assert bericht["bbox_bauwerk"][1][0] < bericht["bbox"][1][0]
    assert kosmo_szene.gelaende_in_glb(tmp_path / "t.glb")["n_gelaende"] == 1


@mit_ifc
def test_jeder_koerper_eines_bauteils_bekommt_sein_material(tmp_path):
    """Runde 2, M2: Nach dem ersten Körper brach die Zuordnung ab, und die Fläche gab der Datei die
    Schuld."""
    bericht, js = _wandle(tmp_path, "netze", "huellen")
    assert bericht["n_bauteile_material_unlesbar"] == 0 and bericht["n_bauteile_ohne_stil"] == 0
    assert not any("NICHT LESBAR" in w for w in bericht["warnungen"])
    dreiecke = {}
    for netz in js["meshes"]:
        for p in netz["primitives"]:
            name = js["materials"][p["material"]]["name"]
            dreiecke[name] = dreiecke.get(name, 0) + js["accessors"][p["indices"]]["count"] // 3
    assert dreiecke == {"Lehm": 12, "Lehm #FF0000": 2, "Lehm #0000FF": 6, "Blech": 4, "Lack": 4}


def _durchlass_je_bauteil(js) -> dict:
    """``{Bauteil: Durchlass}`` über das Material, das wirklich am Netz hängt."""
    aus = {}
    for k in js["nodes"]:
        if "mesh" in k:
            nummer = js["meshes"][k["mesh"]]["primitives"][0]["material"]
            erw = js["materials"][nummer].get("extensions", {}).get("KHR_materials_transmission", {})
            aus[k["name"].split("_")[1]] = erw.get("transmissionFactor")
    return aus


@mit_ifc
@pytest.mark.parametrize("fall, erwartet", [
    ("scheibe", {"Wand": None, "Scheibe": .7}), ("gleichnamig", {"dicht": None, "klar": .7})])
def test_eine_wand_wird_nicht_zu_glas(tmp_path, fall, erwartet):
    """Runde 2, M3: gleiche Farbe, andere Deckung. Der Durchlass ging nach dem Namen."""
    bericht, js = _wandle(tmp_path, fall)
    assert _durchlass_je_bauteil(js) == erwartet
    assert sorted(m["durchsicht_in_der_datei"] or 0 for m in bericht["materialien"]) == [0, .7]
    if fall == "scheibe":
        assert set(_materialien(js)) == {"Farbe #FFFFFF", "Farbe #FFFFFF, Deckung 30 %"}
    else:
        assert [m["name"] for m in js["materials"]] == ["Weiss", "Weiss"]


@mit_ifc
def test_das_kennzeichen_steht_nur_wo_die_farbe_fehlt(tmp_path):
    _, js = _wandle(tmp_path, "name", "farbe", "liste1", "liste2", "textur")
    extras = {m["name"]: m.get("extras") for m in js["materials"]}
    assert extras == {"Holz": {"ohne_farbe": True, "zugewiesen": True}, "Sichtbeton": None,
                      "Kupfer": {"zugewiesen": True}, "Tapete": {"ohne_farbe": True},
                      "Putz + Zink": {"ohne_farbe": True, "zugewiesen": True}}


# ======================================================================================
# 3 · Die Wahl in Blender (Runde 2, M1)
# ======================================================================================

def _gewaehlt(monkeypatch, tmp_path, *teile, **wahl):
    """Je Bauteil der Name des Materials nach der Wahl. ``teile``: ``(Knotenname, Material, extras)``."""
    from test_n5_glas_bericht import _Material, _mesh, _runner as blender, _wahl
    objekte = [_mesh(n, materialien=[_Material(m, **e)] if m else ()) for n, m, e in teile]
    b = blender(monkeypatch, objekte)
    b._materialien_setzen(_wahl(tmp_path, **wahl))
    grau = b._ist_gelaende_objekt
    return ([(o.data.materials or [s.material for s in o.material_slots])[-1].name for o in objekte],
            [grau(o, b._maske_modul(), set()) for o in objekte])


OHNE = {"ohne_farbe": True, "zugewiesen": True}


@pytest.mark.parametrize("klasse", [
    "IfcFurniture", "IfcFurnishingElement", "IfcSystemFurnitureElement", "IfcBuildingElementPart",
    "IfcElementAssembly", "IfcChimney", "IfcShadingDevice", "IfcDiscreteAccessory", "IfcPile"])
def test_ein_material_ohne_farbe_sperrt_die_wahl_nicht(monkeypatch, tmp_path, klasse):
    namen, _ = _gewaehlt(monkeypatch, tmp_path, (f"{klasse}_Teil_1", "Eiche", OHNE), uebrige="fichte")
    assert namen == ["Materialwahl_uebrige"]


def test_echtes_grau_und_bestehende_mappen_bleiben_wie_sie_sind(monkeypatch, tmp_path):
    """Erkannt wird das Kennzeichen, nicht der Grauwert: Eine glb von vorher trägt keines, und ein
    graues Material mit Farbe aus der Datei auch nicht."""
    namen, _ = _gewaehlt(monkeypatch, tmp_path, ("IfcFurniture_Alt_1", "Eiche", {}),
                         ("Steg", "Beton grau", {}),
                         ("IfcFurniture_Neu_2", "Kupfer", {"zugewiesen": True}), uebrige="fichte")
    assert namen == ["Eiche", "Beton grau", "Kupfer"]


@pytest.mark.parametrize("name, extras", [
    ("Beton + Terrain", OHNE), ("Terrain", OHNE), ("Beton + Terrain", {"zugewiesen": True})])
def test_eine_schicht_namens_terrain_macht_die_bodenplatte_nicht_zu_gelaende(
        monkeypatch, tmp_path, name, extras):
    namen, grau = _gewaehlt(monkeypatch, tmp_path, ("IfcSlab_Platte_1", name, extras), boden="fichte")
    assert namen == ["Materialwahl_boden"] and grau == [False], "Sonst übermalt das Plattengrau die Wahl."


def test_gelaende_bleibt_gelaende(monkeypatch, tmp_path):
    """Nach dem Namen des Bauteils, und in einer glb von vorher auch nach dem Material."""
    namen, grau = _gewaehlt(monkeypatch, tmp_path, ("IfcSlab_Gelaende_1", "Wiese", OHNE),
                            ("Platte", "Terrain", {}), boden="fichte", uebrige="fichte")
    assert namen == ["Wiese", "Terrain"] and grau == [True, True]


@mit_ifc
def test_die_kennzeichen_der_glb_sind_die_die_blender_liest(monkeypatch, tmp_path):
    """Beide Seiten der Prozessgrenze an derselben Datei."""
    _, js = _wandle(tmp_path, "moebel", "platte")
    teile = [(k["name"], *((m := js["materials"][js["meshes"][k["mesh"]]["primitives"][0]["material"]])
                           ["name"], m.get("extras", {}))) for k in js["nodes"] if "mesh" in k]
    assert {t[1] for t in teile} == {"Eiche", "Beton + Terrain"}
    namen, _ = _gewaehlt(monkeypatch, tmp_path, *teile, boden="fichte", uebrige="fichte")
    assert sorted(namen) == ["Materialwahl_boden", "Materialwahl_uebrige"]


@pytest.mark.parametrize("gewaehlt", [False, True])
def test_ein_dach_mit_einer_schicht_vegetation_ist_kein_baum(monkeypatch, tmp_path, gewaehlt):
    """Das Umfeld blendet Bäume des Modells aus; ein Gründach verschwände mit. Ein Baum, der so
    heisst, und ein Baum-Material von vorher bleiben Bäume."""
    from test_n5_glas_bericht import _Material, _mesh, _runner as blender, _wahl
    dach, baum, alt = objekte = [
        _mesh("IfcRoof_Dach_1", materialien=[_Material("Beton + Vegetation", **OHNE)]),
        _mesh("IfcBuildingElementProxy_Baum_2", materialien=[_Material("Holz", **OHNE)]),
        _mesh("Kegel", materialien=[_Material("Baum_Laub")])]
    b = blender(monkeypatch, objekte)
    if gewaehlt:                    # das gewählte Material trägt den alten Namen als Ursprung weiter
        b._materialien_setzen(_wahl(tmp_path, dach="fichte"))
        assert dach.material_slots[0].material.name == "Materialwahl_dach"
    ist_baum = [b._maske_modul().ist_modellbaum(b._namen_fuer_maske(o)) for o in (dach, baum, alt)]
    assert ist_baum == [False, True, True]


@mit_ifc
def test_viele_namen_ohne_farbe_bleiben_einzeln_und_nehmen_die_wahl_an(monkeypatch, tmp_path):
    """So sind Projekt 1 und 3 gebaut (Zählung am Gerät, 22.12.2026): nur Proxys, viele Namen, keine
    Farbe. Jeder Name bleibt ein eigenes Material, auch nach der Wahl; keines sperrt sie."""
    bericht, js = _wandle(tmp_path, "viele")
    namen = [f"Stoff {k:02d}" for k in range(48)]
    assert sorted(m["name"] for m in js["materials"]) == namen
    assert all(m["extras"] == OHNE for m in js["materials"])
    assert any("MATERIAL OHNE FARBE: 48 von 48" in w for w in bericht["warnungen"])
    from test_n5_glas_bericht import _Material, _mesh, _runner as blender, _wahl
    stoffe = js["materials"]
    objekte = [_mesh(k["name"], materialien=[_Material((m := stoffe[js["meshes"][k["mesh"]][
        "primitives"][0]["material"]])["name"], **m["extras"])]) for k in js["nodes"] if "mesh" in k]
    b = blender(monkeypatch, objekte)
    befund = b._materialien_setzen(_wahl(tmp_path, uebrige="fichte"))["arten"]["uebrige"]
    assert befund["objekte"] == 48 and befund["datei_material_behalten"] == 0
    gesetzt = [o.material_slots[0].material for o in objekte]
    assert {m.name for m in gesetzt} == {"Materialwahl_uebrige"}
    assert sorted(m[b.URSPRUNG_MARKE] for m in gesetzt) == namen
