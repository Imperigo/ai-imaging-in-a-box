"""A1564: Landeskoordinaten gehen aus der anonymen Kopie, gleich an welcher Stelle das Programm sie ablegt."""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import pytest

from aiimaging import seams

E0, N0 = 2_600_012.25, 1_200_034.5


def _ifc_python():
    try:
        return seams.finde_ifc_python()
    except seams.SeamError:
        return None


pytestmark = pytest.mark.skipif(_ifc_python() is None, reason="kein .venv-ifc auf diesem Gerät")

#: Baut ein Haus in Meter oder Millimeter. ``wo`` sagt, an welcher Stelle die Landeskoordinaten stehen.
BAU = r"""
import json, sys, ifcopenshell, ifcopenshell.guid as g
aus, a = sys.argv[1], json.loads(sys.argv[2])
wo, form, k = a["wo"], a.get("form", "koerper"), 1000.0 if a.get("mm") else 1.0
L = (2600012.25 * k, 1200034.5 * k, 0.0)
f = ifcopenshell.file(schema="IFC4"); c = f.create_entity
P = lambda *x: c("IfcCartesianPoint", tuple(map(float, x))); D = lambda *x: c("IfcDirection", tuple(map(float, x)))
Z = D(0, 0, 1); null = P(0, 0, 0)
def A(ort=(0, 0, 0), x=None): return c("IfcAxis2Placement3D", P(*ort) if any(ort) else null, Z, D(*x) if x else None)
plus = lambda p, q: tuple(i + j for i, j in zip(p, q))
rahmen = A(L if wo == "rahmen" else (0, 0, 0))
ctx = c("IfcGeometricRepresentationContext", None, "Model", 3, 1e-5, rahmen)
einheit = c("IfcUnitAssignment", [c("IfcSIUnit", None, "LENGTHUNIT", "MILLI" if a.get("mm") else None, "METRE")])
prj = c("IfcProject", g.new(), None, "P", None, None, None, None, [ctx], einheit)
dreh = a.get("dreh") and (0.6, 0.8, 0.0)
def lp(eltern, stufe, ort=(0, 0, 0), x=None): return c("IfcLocalPlacement", eltern, A(plus(ort, L) if wo == stufe else ort, x))
site = c("IfcSite", g.new(), None, "S", None, None, lp(None, "grundstueck", x=dreh if wo in ("form", "netz") else None))
haus = c("IfcBuilding", g.new(), None, "H", None, None, lp(site.ObjectPlacement, "gebaeude", x=dreh if wo == "grundstueck" else None))
eg = c("IfcBuildingStorey", g.new(), None, "EG", None, None, lp(haus.ObjectPlacement, "geschoss", (0, 0, 0.5 * k)))
for o, u in ((prj, site), (site, haus), (haus, eg)): c("IfcRelAggregates", g.new(), None, None, None, o, [u])
def form3(l, b, h, d):
    # d: was in der Form selbst dazukommt
    z = [(0, 0, 0), (l, 0, 0), (l, b, 0), (0, b, 0)]; e = [plus(p, d) for p in z + [(x, y, h) for x, y, _ in z]]
    seiten = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
    if form == "netz":
        dreiecke = [t for s in seiten for t in ((s[0] + 1, s[1] + 1, s[2] + 1), (s[0] + 1, s[2] + 1, s[3] + 1))]
        return "Tessellation", c("IfcTriangulatedFaceSet", c("IfcCartesianPointList3D", e), None, True, dreiecke)
    if form in ("brep", "flaechen"):
        p = [P(*x) for x in e]
        fl = [c("IfcFace", [c("IfcFaceOuterBound", c("IfcPolyLoop", [p[i] for i in s]), True)]) for s in seiten]
        if form == "brep": return "Brep", c("IfcFacetedBrep", c("IfcClosedShell", fl))
        return "SurfaceModel", c("IfcFaceBasedSurfaceModel", [c("IfcConnectedFaceSet", fl)])
    def zug(ecken): q = [P(*x[:2]) for x in ecken]; return c("IfcPolyline", q + q[:1])
    if form == "profil": prof, ort = c("IfcArbitraryClosedProfileDef", "AREA", None, zug(e[:4])), (0, 0, 0)
    elif form == "rechteck": prof, ort = c("IfcRectangleProfileDef", "AREA", None, c("IfcAxis2Placement2D", P(*plus(d, (l / 2, b / 2, 0))[:2])), l, b), (0, 0, 0)
    else: prof, ort = c("IfcArbitraryClosedProfileDef", "AREA", None, zug(z)), d
    s = c("IfcExtrudedAreaSolid", prof, A(ort), Z, float(h))
    if form == "schnitt":
        ebene = c("IfcPlane", A(plus(d, (0, 0, h / 2))))
        rand = c("IfcPolygonalBoundedHalfSpace", ebene, False, A(d), zug([(-k, -k), (l / 2, -k), (l / 2, 2 * k), (-k, 2 * k)]))
        return "Clipping", c("IfcBooleanClippingResult", "DIFFERENCE", s, rand)
    if form == "abgebildet":
        r = c("IfcShapeRepresentation", ctx, "Body", "SweptSolid", [s])
        return "MappedRepresentation", c("IfcMappedItem", c("IfcRepresentationMap", A(), r), c("IfcCartesianTransformationOperator3D", None, None, null, None, None))
    if form == "rohr":
        return "AdvancedSweptSolid", c("IfcSweptDiskSolid", c("IfcPolyline", [P(*plus(d, (0, 0, 0))), P(*plus(d, (l, 0, 0)))]), 0.1 * k)
    if form == "gefuehrt":
        return "AdvancedSweptSolid", c("IfcFixedReferenceSweptAreaSolid", c("IfcRectangleProfileDef", "AREA", None, None, 0.2 * k, 0.2 * k), None,
                                       c("IfcPolyline", [P(*plus(d, (0, 0, 0))), P(*plus(d, (l, 0, 0)))]), None, None, Z)
    return "SweptSolid", s
def teil(klasse, name, ort, l, b, h, eltern=None, x=None, d=(0, 0, 0)):
    art, s = form3(l, b, h, d)
    r = [c("IfcShapeRepresentation", ctx, "Body", art, [s])]
    if a.get("achse"): r.append(c("IfcShapeRepresentation", ctx, "Axis", "Curve3D", [c("IfcPolyline", [P(*d), P(*plus(d, (l, 0, 0)))])]))
    return c(klasse, g.new(), None, name, None, None, lp(eltern or eg.ObjectPlacement, "bauteil", ort, x), c("IfcProductDefinitionShape", None, None, r))
d = L if wo in ("form", "netz") else (0, 0, 0)
if wo in ("form", "netz") and dreh:      # das Grundstück ist gedreht: die Zahlen in der Form drehen gegen
    d = (0.6 * L[0] + 0.8 * L[1], -0.8 * L[0] + 0.6 * L[1], 0.0)
waende = []
for i, x in enumerate(((1, 0, 0), (0, 1, 0), (0.6, 0.8, 0), (-1, 0, 0))):
    if wo in ("form", "netz"): x = None; ort = (0, 0, 0); eigen = plus(d, (6 * i * k, 2 * i * k, 0))
    else: ort = (6 * i * k, 2 * i * k, 0); eigen = (0, 0, 0)
    waende.append(teil("IfcWall", "W", ort, 5 * k, 0.3 * k, 2.5 * k, x=x, d=eigen))
o = teil("IfcOpeningElement", "O", (0, 0, 0) if wo in ("form", "netz") else (k, 0, k), 1 * k, 0.3 * k, 1 * k, eltern=waende[0].ObjectPlacement if wo != "bauteil" else None,
         d=plus(d, (k, 0, k)) if wo in ("form", "netz") else (0, 0, 0))
c("IfcRelVoidsElement", g.new(), None, None, None, waende[0], o)
inhalt = list(waende)
if a.get("gitter"):
    ax = lambda n, p, q: c("IfcGridAxis", n, c("IfcPolyline", [P(*plus(d, p)[:2]), P(*plus(d, q)[:2])]), True)
    inhalt.append(c("IfcGrid", g.new(), None, "G", None, None, lp(eg.ObjectPlacement, "bauteil"), None, [ax("1", (0, 0, 0), (9 * k, 0, 0))], [ax("A", (0, 0, 0), (0, 9 * k, 0))]))
if a.get("fern"):
    fern = {"nullpunkt": tuple(-x for x in L), "land": L}[a["fern"]]
    s = c("IfcExtrudedAreaSolid", c("IfcRectangleProfileDef", "AREA", None, None, k, k), None, Z, k)
    inhalt.append(c("IfcColumn", g.new(), None, "F", None, None, c("IfcLocalPlacement", None, A((0, 0, 0) if a["fern"] == "nullpunkt" else L)),
                    c("IfcProductDefinitionShape", None, None, [c("IfcShapeRepresentation", ctx, "Body", "SweptSolid", [s])])))
c("IfcRelContainedInSpatialStructure", g.new(), None, None, None, inhalt, eg)
if a.get("eigenschaften"):
    e = lambda n, t, v: c("IfcPropertySingleValue", n, None, c(t, v), None)
    ps = c("IfcPropertySet", g.new(), None, "Lage", None, [e("Ost", "IfcReal", 2600010.0), e("Nord", "IfcLengthMeasure", 1200030.0 * k), e("Ost alt", "IfcReal", 600010.0),
                                                      e("Flaeche", "IfcAreaMeasure", 1200034.0), e("Dicke", "IfcReal", 0.3)])
    m = c("IfcElementQuantity", g.new(), None, "Mengen", None, None, [c("IfcQuantityLength", "Ost", None, None, 2600011.0 * k), c("IfcQuantityLength", "Laenge", None, None, 5.0 * k)])
    for s in (ps, m): c("IfcRelDefinesByProperties", g.new(), None, None, None, [waende[0]], s)
f.write(aus)
"""

LESE = """
import json, sys, ifcopenshell, ifcopenshell.geom as g
m = ifcopenshell.open(sys.argv[1]); s = g.settings(); s.set("use-world-coords", True); t = {}
for e in m.by_type("IfcProduct"):
    if e.Representation:
        form = g.create_shape(s, e)
        t[e.id()] = [e.is_a(), [round(x, 4) for x in form.geometry.verts]]
print(json.dumps(t))
"""


def _python(quelle: str, *argumente) -> str:
    r = subprocess.run([str(_ifc_python()), "-c", quelle, *map(str, argumente)], capture_output=True, text=True, check=False)
    assert r.returncode == 0, r.stderr[-2000:]
    return r.stdout


def _haus(tmp_path, **was) -> tuple[Path, Path]:
    ein, aus = tmp_path / "ein.ifc", tmp_path / "aus.ifc"
    _python(BAU, ein, json.dumps(was))
    return ein, aus


def _steht_gleich(ein, aus) -> None:
    """Jeder Eckpunkt jedes Teils ist um denselben Betrag gewandert, keiner fehlt, und keine grosse Zahl blieb."""
    a, b = json.loads(_python(LESE, ein)), json.loads(_python(LESE, aus))
    assert a.keys() == b.keys() and len(a) >= 5
    schritte = []
    for i, (klasse, punkte) in a.items():
        assert b[i][0] == klasse and len(punkte) == len(b[i][1]) > 0
        schritte += [tuple(p - q for p, q in zip(punkte[j:j + 3], b[i][1][j:j + 3], strict=True)) for j in range(0, len(punkte), 3)]
    for achse in range(3):
        werte = [s[achse] for s in schritte]
        assert max(werte) - min(werte) < 0.002, (achse, min(werte), max(werte))


def _keine_ortszahl(aus, grenze: float = 10_000.0) -> None:
    text = re.sub(r"IFCAREAMEASURE\([^)]*\)", "", aus.read_text(encoding="ascii").partition("DATA;")[2])
    zahlen = [float(z) for z in re.findall(r"(?<![#\w.$'])-?\d+\.\d*(?:E[+-]?\d+)?", text)]
    assert zahlen and max(map(abs, zahlen)) <= grenze


@pytest.mark.parametrize("dreh", [False, True])
@pytest.mark.parametrize("mm", [False, True])
@pytest.mark.parametrize("wo", ["grundstueck", "gebaeude", "geschoss", "bauteil"])
def test_landeskoordinaten_in_jeder_platzierung(tmp_path, wo, mm, dreh):
    ein, aus = _haus(tmp_path, wo=wo, mm=mm, dreh=dreh)
    bericht = seams.ifc_neutralisieren(ein, aus)
    assert bericht["ursprung"]["verschoben"] is True and bericht["ursprung"]["rest_landeskoordinaten"] is False
    _steht_gleich(ein, aus)
    _keine_ortszahl(aus, 10_000_000.0 if mm else 10_000.0)


def _mit_eingriff(eingriff: str):
    """Der echte Runner, kurz vor dem Schreiben greift ``eingriff`` in das Modell ``m`` ein."""
    def starte(cmd, frist):
        quelle = ("import sys; sys.path.insert(0, sys.argv.pop(1)); import ifcopenshell, ifc_neutral_runner as r\n"
                  "echt = ifcopenshell.file.write\n"
                  f"def write(m, *a, **k):\n    {eingriff}\n    return echt(m, *a, **k)\n"
                  "ifcopenshell.file.write = write\nsys.exit(r.main(sys.argv[1:]))\n")
        return subprocess.run([str(cmd[0]), "-c", quelle, str(Path(cmd[1]).parent), *map(str, cmd[2:])], capture_output=True,
                              text=True, timeout=frist, check=False)
    return starte


#: Handgriffe am Original, je mit der Lage danach: ``w`` ist die erste Wand, ``neu(...)`` eine Platzierung.
VORHER = """
import sys, ifcopenshell
f = ifcopenshell.open(sys.argv[1]); c = f.create_entity
P = lambda *x: c("IfcCartesianPoint", tuple(map(float, x)))
neu = lambda eltern, *x: c("IfcLocalPlacement", eltern, c("IfcAxis2Placement3D", P(*x)))
site, haus, eg, w = (f.by_type(k)[0] for k in ("IfcSite", "IfcBuilding", "IfcBuildingStorey", "IfcWall"))
"""


def _geaendert(ein, handgriff: str) -> None:
    _python(VORHER + handgriff + "\nf.write(sys.argv[1])", ein)


@pytest.mark.parametrize("handgriff", [
    # Hin und zurück: Das Haus steht am Ursprung, die Zahlen heben sich auf.
    "site.ObjectPlacement.RelativePlacement = c('IfcAxis2Placement3D', P(-2600000, -1200000, 0))",
    # Eine Platzierung für sich, an der nichts hängt.
    "neu(None, 0, 0, 0)",
    # Ein Teil hängt am Grundstück, nicht am Geschoss.
    "w.ObjectPlacement = neu(site.ObjectPlacement, 2600040, 1200050, 3)",
    # Ein Teil ohne Bezug, mit den vollen Zahlen.
    "w.ObjectPlacement = neu(None, 2600040, 1200050, 3)",
    # Eine Gruppe ohne eigene Form zwischen Geschoss und Wand, weit draussen und zurück.
    "g = c('IfcElementAssembly', 'x' * 22, None, 'G', None, None, neu(eg.ObjectPlacement, 5000000, 0, 0)); w.ObjectPlacement = neu(g.ObjectPlacement, -4999990, 7, 0)",
    # Zwei Platzierungen teilen sich dieselbe Zeile mit dem Ort.
    "for x in f.by_type('IfcWall'): x.ObjectPlacement.RelativePlacement = haus.ObjectPlacement.RelativePlacement\n"
    "haus.ObjectPlacement.RelativePlacement = c('IfcAxis2Placement3D', P(0, 0, 0))",
])
@pytest.mark.parametrize("dreh", [False, True])
def test_auch_ungewohnt_gestaffelt_steht_die_kopie_gleich(tmp_path, handgriff, dreh):
    ein, aus = _haus(tmp_path, wo="gebaeude")
    if dreh and "neu(None, 26" not in handgriff:      # dieses Teil steht für sich und dreht nicht mit
        handgriff = handgriff + "\nsite.ObjectPlacement.RelativePlacement.RefDirection = c('IfcDirection', (0.96, 0.28, 0.))"
    _geaendert(ein, handgriff)
    seams.ifc_neutralisieren(ein, aus)
    _steht_gleich(ein, aus)
    _keine_ortszahl(aus)


def test_ein_grundstueck_mit_form_bei_null_bleibt_eine_absage(tmp_path):
    """Das Haus liegt richtig, das Grundstück zeigt etwas am Nullpunkt: Beides zusammen gibt keine richtige Kopie."""
    ein, aus = _haus(tmp_path, wo="gebaeude")
    _geaendert(ein, "site.Representation = f.by_type('IfcWall')[3].Representation")
    with pytest.raises(seams.SeamError, match=r"1 Teil liegt mehr als 10 km weit weg vom Haus \(IfcSite ×1\).*Darum wurde keine Kopie geschrieben") as f:
        seams.ifc_neutralisieren(ein, aus)
    assert "2600" not in str(f.value) and not aus.exists()


@pytest.mark.parametrize("eingriff", [
    "p = m.by_type('IfcWall')[1].ObjectPlacement; p.RelativePlacement = m.create_entity('IfcAxis2Placement3D', "
    "m.create_entity('IfcCartesianPoint', (6.05, 2., 0.)), *list(p.RelativePlacement)[1:])",                               # 5 cm daneben
    "p = m.by_type('IfcBuilding')[0].ObjectPlacement.RelativePlacement; p.RefDirection = m.by_type('IfcWall')[1].ObjectPlacement.RelativePlacement.RefDirection",
    "m.by_type('IfcBuilding')[0].ObjectPlacement.PlacementRelTo = None",
    "p = m.by_type('IfcBuildingStorey')[0].ObjectPlacement; p.RelativePlacement = m.create_entity('IfcAxis2Placement3D', "
    "m.create_entity('IfcCartesianPoint', (0., 0., 0.7)), *list(p.RelativePlacement)[1:])",
    "m.by_type('IfcWall')[1].ObjectPlacement = None",
])
def test_eine_falsch_verschobene_platzierung_faellt_auf(tmp_path, eingriff):
    ein, aus = _haus(tmp_path, wo="gebaeude")
    _geaendert(ein, "site.ObjectPlacement.RelativePlacement = c('IfcAxis2Placement3D', P(100, 50, 0))")
    with pytest.raises(seams.SeamError, match="Darum wurde keine Kopie geschrieben"):
        seams.ifc_neutralisieren(ein, aus, _starte=_mit_eingriff(eingriff))
    assert not aus.exists()


def test_auch_ein_teil_ohne_form_beim_haus_bleibt_wo_es_war(tmp_path):
    """Ohne Form darf nur stehen bleiben, was weit draussen stand. Eine Gruppe beim Haus gehört zum Haus."""
    ein, aus = _haus(tmp_path, wo="gebaeude")
    _geaendert(ein, "c('IfcElementAssembly', 'x' * 22, None, 'G', None, None, neu(eg.ObjectPlacement, 3, 0, 0))")
    eingriff = ("p = m.by_type('IfcElementAssembly')[0].ObjectPlacement; p.RelativePlacement = "
                "m.create_entity('IfcAxis2Placement3D', m.create_entity('IfcCartesianPoint', (4., 0., 0.)))")
    with pytest.raises(seams.SeamError, match=r"\(IfcElementAssembly ×1\).*Darum wurde keine Kopie geschrieben"):
        seams.ifc_neutralisieren(ein, aus, _starte=_mit_eingriff(eingriff))
    seams.ifc_neutralisieren(ein, aus)
    _steht_gleich(ein, aus)


def test_zwei_dateien_auf_verschiedener_stufe_liegen_aufeinander(tmp_path):
    """Die eine trägt die Zahlen im Grundstück, die andere in jedem Bauteil: mit einem Versatz passen sie zusammen."""
    paare = []
    for wo, versatz in (("grundstueck", {"versatz_schreiben": tmp_path / "v.json"}), ("bauteil", {"versatz_lesen": tmp_path / "v.json"})):
        (tmp_path / wo).mkdir()
        ein, aus = _haus(tmp_path / wo, wo=wo)
        seams.ifc_neutralisieren(ein, aus, **versatz)
        ecken = [next(t[1][:3] for t in json.loads(_python(LESE, d)).values() if t[0] == "IfcWall") for d in (ein, aus)]
        paare.append([x - y for x, y in zip(*ecken, strict=True)])
        _steht_gleich(ein, aus)
    assert paare[0] == pytest.approx(paare[1], abs=0.002) and max(paare[0]) > 1_000_000
