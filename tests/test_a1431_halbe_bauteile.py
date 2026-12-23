"""A1431: Hat ein Bauteil im geladenen Modell seine Öffnungen verloren, sagt die Visbox es beim Laden.

Anlass (Gegenlesung A1421, 22.12.2026): Ein fehlendes Bauteil steht da, ein halbes nicht. Lässt sich
eine Öffnung nicht ausschneiden, liefert ifcopenshell die Wand trotzdem, einfach geschlossen.

Gruppe A fährt den echten Weg (Fläche, Modell laden, Importeur, Naht, Prozess) mit einem
Stellvertreter für den Umwandler. Gruppe B liest das Protokoll ohne ifcopenshell. Gruppe C fährt den
echten Umwandler und braucht das ``.venv-ifc``.
"""
from __future__ import annotations

import re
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
    assert satz.startswith("ACHTUNG: 8 Wände fehlen im Modell. Die IFC enthält sie,")
    assert " Dazu 3 Wände ohne ihre Öffnungen. Mindestens eine Öffnung ist dort ganz oder teilweise zu. " in satz


UNGEPRUEFT = "ACHTUNG: Öffnungen nicht geprüft."


def test_nicht_geprueft_steht_da_auf_der_flaeche_und_am_knoten(umwandler, dienst):  # noqa: F811
    umwandler(ohne_oeffnungen={}, oeffnungen_ungeprueft=True)
    anschluss = dienst()
    stand = _lade(anschluss)
    assert stand["stand"] == "geladen" and UNGEPRUEFT in stand["satz"], stand
    satz = _ruf(anschluss, "GET", flaeche.WEG_KNOTEN_MAPPE)[1]["glb_stand"]["satz"]
    assert satz.startswith(UNGEPRUEFT) and "Nächster Schritt: " in satz and "enthält sie" not in satz


@pytest.mark.parametrize("ungeprueft", [False, True])
def test_gefunden_und_nicht_alles_geprueft(ungeprueft):
    satz = seams.satz_fehlende_bauteile({}, {"IfcWall": 3}, ungeprueft)
    assert satz.startswith(OHNE) and "Mindestens eine Öffnung ist dort ganz oder teilweise zu." in satz
    assert ("nicht alle geprüft" in satz) is ungeprueft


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
    (_modell(HEIL), {1}, FORM.format(7).replace("Failed to convert", "No operation defined for"), {"IfcWall": 1}),
    (_modell(HEIL), {1}, FORM.format(77), {}),                                  # ein anderes Teil
    (_modell(HEIL), {1}, "", {}),
    (_modell(None), {1}, FORM.format(7), {}),                                   # Öffnung ohne Form
    (_modell(HEIL), set(), ABZUG.format(1) + FORM.format(7), {}),               # fehlt ganz: A1421
    (_modell([("Reference", [_volumen(7)])]), {1}, FORM.format(7), {}),
    (_modell([("Box", [_volumen(7)])]), {1}, FORM.format(7), {}),
    (_modell([("Body", [_ding("IfcBooleanResult", id=lambda: 6, FirstOperand=_volumen(7))])]), {1},
     FORM.format(7), {"IfcWall": 1}),
    # Scheitert, was von der Öffnung abgezogen wird, ist sie grösser, nicht zu.
    (_modell([("Body", [_ding("IfcBooleanResult", id=lambda: 6, Operator="DIFFERENCE", FirstOperand=_volumen(8),
                              SecondOperand=_volumen(7))])]), {1}, FORM.format(7), {}),
    (_modell(HEIL, teile=(20, 21)), {20, 21}, ABZUG.format(20) + ABZUG.format(21), {"IfcWall": 1}),
    (_modell(HEIL, teile=(20, 21)), {21}, FORM.format(7), {"IfcWall": 1}),
    (_modell(HEIL, teile=(20, 21)), set(), FORM.format(7), {}),
    # Ein Name, der so heisst wie der Fehler, ist keiner.
    (_modell(HEIL), {1}, "[Warning] [x] No material for:\n#1=IfcWall('Opening subtraction failed for 1 openings #1=')\n", {}),
], ids=["abzug", "abzug 0.9", "beides", "form", "form unbekannt", "fremd", "still", "ohne Form", "Wand fehlt", "Reference", "Box", "Boole", "Boole Abzug",
        "Teile Abzug", "Teile Form", "Teile fehlen", "Name"])
def test_das_protokoll(modell, gebaut, protokoll, ergebnis):
    assert _runner().ohne_oeffnungen(modell, gebaut, protokoll) == (ergebnis, True)


@pytest.mark.parametrize("fall", ["Darstellung", "Bauteil fehlt", "Oeffnung fehlt", "unbekannte Nummer", "alles"])
def test_ein_kaputter_verweis_kostet_nur_die_eine_oeffnung(fall):
    """Eine zweite, lesbare Öffnung wird trotzdem gefunden."""
    modell, protokoll = _modell(HEIL, HEIL), FORM.format(7)
    erste = modell.by_type("IfcRelVoidsElement")[0]
    if fall == "Darstellung":
        erste.RelatedOpeningElement.Representation = SimpleNamespace()
    elif fall == "Bauteil fehlt":
        erste.RelatingBuildingElement = None
    elif fall == "Oeffnung fehlt":
        erste.RelatedOpeningElement = None
    elif fall == "unbekannte Nummer":
        protokoll += ABZUG.format(99)
    else:
        modell.by_type = None
    ergebnis = _runner().ohne_oeffnungen(modell, {1, 99}, protokoll)
    if fall == "alles":
        assert ergebnis == ({}, False)
    else:
        # Eine Beziehung ohne Bauteil oder ohne Öffnung betrifft keine Wand; da gibt es nichts zu prüfen.
        assert ergebnis == ({"IfcWall": 1}, fall.endswith("fehlt"))


def test_formen_und_bauteile_im_kreis_enden():
    a, b = _volumen(6), _ding("IfcBooleanResult", id=lambda: 7)
    b.Operator, b.FirstOperand, b.SecondOperand = "UNION", b, a
    modell = _modell([("Body", [b])], teile=(20,))
    wand, teil = modell.by_id(1), modell.by_id(20)
    teil.IsDecomposedBy = [SimpleNamespace(RelatedObjects=[wand])]
    wand.Decomposes = [SimpleNamespace(RelatingObject=teil)]
    assert _runner().ohne_oeffnungen(modell, {20}, FORM.format(6)) == ({"IfcWall": 1}, True)
    assert _runner().ohne_oeffnungen(modell, {99}, FORM.format(6)) == ({}, True)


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
if was == "karte heil": loch(w[0], 0, R(karte(gut))); loch(w[1], 6, R(gut))
if was == "wand karte": bau("IfcWall", 30, R(karte(quader(4, .3, 3))))
if was == "karte": loch(w[0], 0, R(karte(schlecht)))
if was == "eine von zwei": loch(w[0], 0, R(schlecht)); loch(w[0], 0, R(gut))
if was == "abzug": loch(w[0], 0, R(offen())); loch(w[1], 6, R(gut))
if was == "teile":
    ganz = bau("IfcWall", 40); t = [bau("IfcBuildingElementPart", 40, R(quader(4, .1, 3))) for _ in "ab"]
    f.createIfcRelAggregates(u.new(), eig, None, None, ganz, t); loch(ganz, 40, R(schlecht))
B = lambda op, a, b: f.createIfcBooleanResult(op, a, b)
def teile(ganz):
    t = [bau("IfcBuildingElementPart", 40, R(quader(4, .1, 3))) for _ in "ab"]
    f.createIfcRelAggregates(u.new(), eig, None, None, ganz, t); return t
if was.startswith("zwei stufen"):
    ganz, mitte = bau("IfcWall", 40), bau("IfcElementAssembly", 40)
    f.createIfcRelAggregates(u.new(), eig, None, None, ganz, [mitte]); teile(mitte)
    loch(ganz, 40, R(offen() if "abzug" in was else gut if "heil" in was else schlecht))
if was.startswith("eigene"):
    ganz = bau("IfcWall", 40); t = teile(ganz)
    loch(ganz, 40, R(offen() if "abzug" in was else schlecht))
    loch(t[0], 41.2, R(quader(.4, 1, 0 if was == "eigene auch kaputt" else 1)))
if was == "csg": loch(w[0], 0, R(f.createIfcCsgSolid(B("DIFFERENCE", schlecht, quader(.2, 1, 1)))))
if was == "union": loch(w[0], 0, R(B("UNION", quader(.2, 1, 2), schlecht)))
if was == "schnitt": loch(w[0], 0, R(B("INTERSECTION", gut, schlecht)))
if was == "csg heil": loch(w[0], 0, R(f.createIfcCsgSolid(B("UNION", quader(.2, 1, 2), gut))))
f.write(sys.argv[1])
'''


@mit_ifc
@pytest.mark.parametrize("schema", ["IFC4", "IFC2X3"])
@pytest.mark.parametrize("was,zahl", [("heil", 0), ("form", 3), ("karte", 1), ("eine von zwei", 1), ("abzug", 1),
                                      ("teile", 1), ("zwei stufen", 1), ("zwei stufen abzug", 1),
                                      ("zwei stufen heil", 0), ("eigene abzug", 1), ("eigene form", 1),
                                      ("eigene auch kaputt", 1), ("csg", 1), ("union", 1), ("schnitt", 0),
                                      ("csg heil", 0)])
def test_der_echte_umwandler_zaehlt_nur_was_zu_ist(tmp_path, schema, was, zahl):
    datei = tmp_path / "bau.ifc"
    subprocess.run([_ifc_python(), "-c", DATEI, str(datei), schema, was], check=True, capture_output=True)
    b = seams.ifc_zu_glb(datei, tmp_path / "a.glb")
    assert b["ohne_oeffnungen"] == ({"IfcWall": zahl} if zahl else {}) and b["fehlende_bauteile"] == {}
    laut = [h for h in b["warnungen"] if h.startswith("ACHTUNG")]
    assert (len(laut), "ohne ihre Öffnungen" in "".join(laut)) == ((1, True) if zahl else (0, False))


@mit_ifc
@pytest.mark.parametrize("was,muster,ersatz,ohne,fehlt", [
    ("karte heil", r"IFCMAPPEDITEM\(#\d+", "IFCMAPPEDITEM($", {"IfcWall": 1}, 0),
    ("form", r"(IFCRELVOIDSELEMENT\([^;]*,)#\d+(,#\d+\);)", r"\1$\2", {"IfcWall": 2}, 0),
    ("form", r"(IFCRELVOIDSELEMENT\([^;]*,#\d+,)#\d+(\);)", r"\1$\2", {"IfcWall": 2}, 1),
], ids=["Karte ohne Quelle", "Beziehung ohne Bauteil", "Beziehung ohne Öffnung"])
def test_ein_kaputter_verweis_kostet_kein_modell(tmp_path, was, muster, ersatz, ohne, fehlt):
    """Bis Runde 1 endete das Laden hier mit einem Fehler, obwohl das Modell zu bilden ist. Fehlt die Öffnung
    selbst, bildet ifcopenshell die eine Wand nicht; dann steht das da."""
    datei = tmp_path / "bau.ifc"
    subprocess.run([_ifc_python(), "-c", DATEI, str(datei), "IFC4", was], check=True, capture_output=True)
    text, n = re.subn(muster, ersatz, datei.read_text(encoding="utf-8"), count=1)
    assert n == 1
    datei.write_text(text, encoding="utf-8")
    b = seams.ifc_zu_glb(datei, tmp_path / "a.glb")
    assert (b["status"], b["n_elements"], b["ohne_oeffnungen"]) == ("ok", 4 - fehlt, ohne)
    assert sum(b["fehlende_bauteile"].values()) == fehlt and b["oeffnungen_ungeprueft"] is False


@mit_ifc
def test_eine_wand_mit_kaputter_karte_fehlt_und_das_modell_laedt(tmp_path):
    datei = tmp_path / "bau.ifc"
    subprocess.run([_ifc_python(), "-c", DATEI, str(datei), "IFC4", "wand karte"], check=True, capture_output=True)
    datei.write_text(re.sub(r"IFCMAPPEDITEM\(#\d+", "IFCMAPPEDITEM($", datei.read_text(encoding="utf-8")),
                     encoding="utf-8")
    b = seams.ifc_zu_glb(datei, tmp_path / "a.glb")
    assert (b["n_elements"], b["fehlende_bauteile"]) == (4, {"IfcWall": 1})
