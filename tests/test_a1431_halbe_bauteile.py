"""A1431: Hat ein Bauteil im geladenen Modell seine Öffnungen verloren, sagt die Visbox es beim Laden.

Anlass (Gegenlesung A1421, 22.12.2026): Ein fehlendes Bauteil steht da, ein halbes nicht. Lässt sich
eine Öffnung nicht ausschneiden, liefert ifcopenshell die Wand trotzdem, einfach geschlossen.

Gruppe A fährt den echten Weg (Fläche, Modell laden, Importeur, Naht, Prozess) mit einem
Stellvertreter für den Umwandler. Gruppe B liest das Protokoll ohne ifcopenshell. Gruppe C fährt den
echten Umwandler und braucht das ``.venv-ifc``.
"""
from __future__ import annotations

import subprocess
from types import SimpleNamespace

import pytest
from test_a1421_fehlende_bauteile import (KEIN_DACH, _ding, _ifc_python, _lade, _ruf, _runner,  # noqa: F401
                                          dienst, flaeche, mit_ifc, umwandler)

from aiimaging import seams

OHNE = "ACHTUNG: 3 Wände ohne ihre Öffnungen im Modell."


# ============================================================ A · vom Laden bis zur Seite

def test_starttest_waende_ohne_oeffnungen_stehen_auf_der_flaeche_und_am_knoten(umwandler, dienst):  # noqa: F811
    mappen = umwandler(ohne_oeffnungen={"IfcWall": 3}, warnungen=[KEIN_DACH])
    anschluss = dienst()
    stand = _lade(anschluss)
    assert stand["stand"] == "geladen", stand
    assert OHNE in stand["satz"] and stand["satz"].index(OHNE) < stand["satz"].index("KEIN DACH")
    knoten = _ruf(anschluss, "GET", flaeche.WEG_KNOTEN_MAPPE)[1]
    assert knoten["glb"] is True, "Das Modell bleibt benutzbar."
    assert knoten["glb_stand"]["satz"].startswith(OHNE)
    # Auch nach einem Neustart des Dienstes.
    knoten = _ruf(dienst(), "GET", f"{flaeche.WEG_KNOTEN_MAPPE}?ordner={mappen / 'haus'}")[1]
    assert knoten["glb_stand"]["satz"].startswith(OHNE)


def test_beides_zusammen_steht_in_einem_hinweis(umwandler, dienst):  # noqa: F811
    umwandler(fehlende_bauteile={"IfcWall": 8}, ohne_oeffnungen={"IfcWall": 3})
    anschluss = dienst()
    _lade(anschluss)
    satz = _ruf(anschluss, "GET", flaeche.WEG_KNOTEN_MAPPE)[1]["glb_stand"]["satz"]
    assert satz.startswith("ACHTUNG: 8 Wände fehlen im Modell.") and "3 Wände ohne ihre Öffnungen" in satz


@pytest.mark.parametrize("bericht", [{"ohne_oeffnungen": {}}, {}], ids=["leer", "alter Umwandler"])
def test_ein_heiles_modell_sagt_nichts(umwandler, dienst, bericht):  # noqa: F811
    umwandler(**bericht)
    anschluss = dienst()
    assert "ACHTUNG" not in _lade(anschluss)["satz"]
    assert _ruf(anschluss, "GET", flaeche.WEG_KNOTEN_MAPPE)[1]["glb_stand"]["satz"] == ""


@pytest.mark.parametrize("ohne,anfang", [
    ({"IfcWall": 1}, "ACHTUNG: 1 Wand ohne ihre Öffnungen im Modell."),
    ({"IfcSlab": 1}, "ACHTUNG: 1 Decke oder Platte ohne ihre Öffnungen im Modell."),
    ({"IfcRoof": 1}, "ACHTUNG: 1 Dach ohne seine Öffnungen im Modell."),
    ({"IfcBeam": 1}, "ACHTUNG: 1 Träger ohne seine Öffnungen im Modell."),
    ({"IfcFlowTerminal": 1}, "ACHTUNG: 1 übriges Bauteil ohne seine Öffnungen im Modell."),
    ({"IfcWall": 1, "IfcWallStandardCase": 2}, OHNE),
    ({"IfcWall": 1, "IfcRoof": 1}, "ACHTUNG: 1 Dach und 1 Wand ohne ihre Öffnungen im Modell."),
    ({"IfcWall": 0}, ""), ([], ""), (None, ""), ({"IfcWall": "viele"}, "")])
def test_der_satz(ohne, anfang):
    satz = seams.satz_fehlende_bauteile({}, ohne)
    assert satz.startswith(anfang) if anfang else satz == ""
    assert "Ifc" not in satz and (not anfang or "Nächster Schritt: " in satz and "fehl" not in satz)


# ============================================================ B · was das Protokoll sagt

KOPF = "[Error] [2026-12-22 19:31:46] "


def _modell(*oeffnungen, teile=()):
    """Eine Wand (#1) mit diesen Öffnungen, je Öffnung ihre Darstellungen; ``teile`` zerlegen die Wand."""
    wand = _ding("IfcWall", id=lambda: 1, Decomposes=())
    wand.is_a = lambda n=None: "IfcWall" if n is None else n == "IfcWall"
    rels = [SimpleNamespace(RelatingBuildingElement=wand, RelatedOpeningElement=SimpleNamespace(
        Representation=o and SimpleNamespace(Representations=[
            SimpleNamespace(RepresentationIdentifier=k, Items=i) for k, i in o]))) for o in oeffnungen]
    wand.HasOpenings = rels
    dinge = {1: wand}
    zerlegt = [SimpleNamespace(RelatingObject=wand, RelatedObjects=[])]
    for nr in teile:
        teil = _ding("IfcBuildingElementPart", id=lambda nr=nr: nr, Decomposes=zerlegt, IsDecomposedBy=())
        zerlegt[0].RelatedObjects.append(teil)
        dinge[nr] = teil
    wand.IsDecomposedBy = zerlegt if teile else ()
    return SimpleNamespace(by_type=lambda t: rels if t == "IfcRelVoidsElement" else [], by_id=dinge.__getitem__)


def _volumen(nr, *arten, **felder):
    return _ding("IfcSolidModel", *arten, id=lambda: nr, **felder)


ABZUG = KOPF + "Opening subtraction failed for 2 openings\n#{}=IfcWall('x',$,'Wand')\n"
FORM = KOPF + "Unexpected topology\nFailed to convert:\n#{}=IfcExtrudedAreaSolid(#3,#4,#5,1.)\n"
HEIL = [("Body", [_volumen(7)])]


@pytest.mark.parametrize("modell,gebaut,protokoll,ergebnis", [
    (_modell(HEIL), {1}, ABZUG.format(1), {"IfcWall": 1}),
    (_modell(HEIL), {1}, ABZUG.format(1).replace("[Error]", "[error] [GEO192]"), {"IfcWall": 1}),
    (_modell(HEIL, HEIL), {1}, ABZUG.format(1) + FORM.format(7), {"IfcWall": 1}),   # einmal gezählt
    (_modell(HEIL), {1}, FORM.format(7), {"IfcWall": 1}),
    (_modell(HEIL), {1}, FORM.format(77), {}),                                  # ein anderes Teil
    (_modell(HEIL), {1}, "", {}),
    (_modell(None), {1}, FORM.format(7), {}),                                   # Öffnung ohne Form
    (_modell(HEIL), set(), ABZUG.format(1) + FORM.format(7), {}),               # fehlt ganz: A1421
    (_modell([("Reference", [_volumen(7)])]), {1}, FORM.format(7), {}),
    (_modell([("Box", [_volumen(7)])]), {1}, FORM.format(7), {}),
    (_modell([("Body", [_ding("IfcBooleanResult", id=lambda: 6, FirstOperand=_volumen(7))])]), {1},
     FORM.format(7), {"IfcWall": 1}),
    (_modell(HEIL, teile=(20, 21)), {20, 21}, ABZUG.format(20) + ABZUG.format(21), {"IfcWall": 1}),
    (_modell(HEIL, teile=(20, 21)), {21}, FORM.format(7), {"IfcWall": 1}),
    (_modell(HEIL, teile=(20, 21)), set(), FORM.format(7), {}),
    # Ein Name, der so heisst wie der Fehler, ist keiner.
    (_modell(HEIL), {1}, "[Warning] [x] No material for:\n#1=IfcWall('Opening subtraction failed for 1 openings #1=')\n", {}),
], ids=["abzug", "abzug 0.9", "beides", "form", "fremd", "still", "ohne Form", "Wand fehlt", "Reference", "Box", "Boole",
        "Teile Abzug", "Teile Form", "Teile fehlen", "Name"])
def test_das_protokoll(modell, gebaut, protokoll, ergebnis):
    assert _runner().ohne_oeffnungen(modell, gebaut, protokoll) == ergebnis


# ============================================================ C · der echte Umwandler

#: Vier Wände; an den ersten hängen Öffnungen, wie sie das Wort auf der Befehlszeile verlangt.
DATEI = '''
import sys, ifcopenshell, ifcopenshell.guid as u
f = ifcopenshell.file(schema=sys.argv[2])
P = lambda *c: f.createIfcCartesianPoint([float(x) for x in c])
A = lambda *c: f.createIfcAxis2Placement3D(P(*c), f.createIfcDirection([0., 0., 1.]), f.createIfcDirection([1., 0., 0.]))
m = f.createIfcGeometricRepresentationContext(None, "Model", 3, 1e-5, A(0, 0, 0), None)
wer = f.createIfcPersonAndOrganization(f.createIfcPerson(None, "x"), f.createIfcOrganization(None, "x"))
eig = f.createIfcOwnerHistory(wer, f.createIfcApplication(wer[1], "1", "x", "x"), None, "ADDED", None, None, None, 0)
f.createIfcProject(u.new(), eig, "M", None, None, None, None, [m],
                   f.createIfcUnitAssignment([f.createIfcSIUnit(None, "LENGTHUNIT", None, "METRE")]))
def quader(a, b, h):
    return f.createIfcExtrudedAreaSolid(f.createIfcRectangleProfileDef(
        "AREA", None, f.createIfcAxis2Placement2D(P(0, 0), None), float(a), float(b)), A(0, 0, 0),
        f.createIfcDirection([0., 0., 1.]), float(h))
R = lambda *i, k="Body": f.createIfcShapeRepresentation(m, k, "SweptSolid", list(i))
def bau(art, x, *r):
    return f.create_entity(art, GlobalId=u.new(), OwnerHistory=eig, Name=art,
                           ObjectPlacement=f.createIfcLocalPlacement(None, A(x, 0, 0)),
                           Representation=f.createIfcProductDefinitionShape(None, None, list(r)) if r else None)
def loch(wand, x, *r):
    f.createIfcRelVoidsElement(u.new(), eig, None, None, wand, bau("IfcOpeningElement", x, *r))
def karte(k):
    return f.createIfcMappedItem(f.createIfcRepresentationMap(A(0, 0, 0), R(k)),
                                 f.createIfcCartesianTransformationOperator3D(None, None, P(0, 0, 0), 1., None))
def offen():
    p = [P(-.5, -1, 0), P(.5, -1, 0), P(.5, 1, 0), P(0, 0, 2)]
    return f.createIfcFacetedBrep(f.createIfcClosedShell([f.createIfcFace([f.createIfcFaceOuterBound(
        f.createIfcPolyLoop([p[j] for j in i]), True)]) for i in ((0, 1, 2), (0, 1, 3))]))
w = [bau("IfcWall", 6 * i, R(quader(4, .3, 3))) for i in range(4)]
was = sys.argv[3]
gut, schlecht = quader(1, 1, 2), quader(1, 1, 0)
if was == "heil":
    loch(w[0], 0, R(gut)); loch(w[0], 1.5, R(gut)); loch(w[1], 6, R(karte(gut)))
    loch(w[2], 90, R(gut)); loch(w[3], 18)
    loch(w[3], 18, R(quader(1, .3, 2))); loch(w[3], 18, R(gut), R(schlecht, k="Box"))
if was == "form":
    r = R(schlecht); [loch(x, 6 * i, r) for i, x in enumerate(w[:3])]
if was == "karte": loch(w[0], 0, R(karte(schlecht)))
if was == "eine von zwei": loch(w[0], 0, R(schlecht)); loch(w[0], 0, R(gut))
if was == "abzug": loch(w[0], 0, R(offen())); loch(w[1], 6, R(gut))
if was == "teile":
    ganz = bau("IfcWall", 40); t = [bau("IfcBuildingElementPart", 40, R(quader(4, .1, 3))) for _ in "ab"]
    f.createIfcRelAggregates(u.new(), eig, None, None, ganz, t); loch(ganz, 40, R(schlecht))
f.write(sys.argv[1])
'''


@mit_ifc
@pytest.mark.parametrize("schema", ["IFC4", "IFC2X3"])
@pytest.mark.parametrize("was,zahl", [("heil", 0), ("form", 3), ("karte", 1), ("eine von zwei", 1), ("abzug", 1),
                                      ("teile", 1)])
def test_der_echte_umwandler_zaehlt_nur_was_zu_ist(tmp_path, schema, was, zahl):
    datei = tmp_path / "bau.ifc"
    subprocess.run([_ifc_python(), "-c", DATEI, str(datei), schema, was], check=True, capture_output=True)
    b = seams.ifc_zu_glb(datei, tmp_path / "a.glb")
    assert b["ohne_oeffnungen"] == ({"IfcWall": zahl} if zahl else {}) and b["fehlende_bauteile"] == {}
    laut = [h for h in b["warnungen"] if h.startswith("ACHTUNG")]
    assert (len(laut), "ohne ihre Öffnungen" in "".join(laut)) == ((1, True) if zahl else (0, False))
