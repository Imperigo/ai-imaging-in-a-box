"""A1547: Bleibt eine Öffnung in der Wand zu, sagt es die Visbox, auch wenn das Protokoll schweigt.

Anlass (Gegenlesung A1431 Runde 2 und A1473 Runde 2, 23.12.2026): Eine Öffnung, die an allen vier
Seiten über die Wand hinaussteht, liess die Wand voll stehen, ohne Satz. Gefragt wird darum das
fertige Netz: Strahlen durch jede Öffnung. Alles hier fährt den echten Umwandler im ``.venv-ifc``.
"""
from __future__ import annotations

import re
import subprocess

import pytest
from test_a1421_fehlende_bauteile import _ifc_python, mit_ifc

from aiimaging import seams

#: Vier Wände (4 x 0.3 x 3 m) bei x = 0, 6, 12, 18; das Wort auf der Befehlszeile hängt Öffnungen an.
DATEI = '''
import sys, math, ifcopenshell, ifcopenshell.guid as u
f = ifcopenshell.file(schema=sys.argv[2])
was, mm = sys.argv[3], 1000.0 if sys.argv[4] == "mm" else 1.0
P = lambda *c: f.createIfcCartesianPoint([float(x) * mm for x in c])
D = lambda *c: f.createIfcDirection([float(x) for x in c])
A = lambda *c, x=(1, 0, 0): f.createIfcAxis2Placement3D(P(*c), D(0, 0, 1), D(*x))
m = f.createIfcGeometricRepresentationContext(None, "Model", 3, 1e-5, A(0, 0, 0), None)
wer = f.createIfcPersonAndOrganization(f.createIfcPerson(None, "x"), f.createIfcOrganization(None, "x"))
eig = f.createIfcOwnerHistory(wer, f.createIfcApplication(wer[1], "1", "x", "x"), None, "ADDED", None, None, None, 0)
f.createIfcProject(u.new(), eig, "M", None, None, None, None, [m], f.createIfcUnitAssignment(
    [f.createIfcSIUnit(None, "LENGTHUNIT", "MILLI" if mm > 1 else None, "METRE")]))
q2 = lambda x=0, y=0: f.createIfcAxis2Placement2D(P(x, y), None)
def zug(profil, z=0.0, h=2.0, richtung=(0, 0, 1)):
    return f.createIfcExtrudedAreaSolid(profil, A(0, 0, z), D(*richtung), float(h) * mm)
def kiste(x0, x1, y0, y1, z0, z1):
    """Ein Quader von Ecke zu Ecke im Raum der Wand: x längs (0 bis 4), y quer (0 bis 0.3), z hoch."""
    return zug(f.createIfcRectangleProfileDef("AREA", None, q2((x0 + x1) / 2 - 2, (y0 + y1) / 2 - .15),
               float(x1 - x0) * mm, float(y1 - y0) * mm), z0, z1 - z0)
R = lambda *i, k="Body": f.createIfcShapeRepresentation(m, k, "SweptSolid", list(i))
def bau(art, x, *r, w=0.0):
    lage = A(x, 0, 0, x=(math.cos(w), math.sin(w), 0))
    return f.create_entity(art, GlobalId=u.new(), OwnerHistory=eig, Name=art,
                           ObjectPlacement=f.createIfcLocalPlacement(None, lage),
                           Representation=f.createIfcProductDefinitionShape(None, None, list(r)) if r else None)
DREH = .3 if was.startswith("schraeg") else 0.0
wand = [bau("IfcWall", 6 * i, R(kiste(0, 4, 0, .3, 0, 3)), w=DREH) for i in range(4)]
def loch(i, koerper, fuellung=None):
    o = bau("IfcOpeningElement", 6 * i, R(koerper), w=DREH)
    f.createIfcRelVoidsElement(u.new(), eig, None, None, wand[i], o)
    if fuellung:
        t = bau(fuellung[0], 6 * i, R(kiste(*fuellung[1])), w=DREH)
        f.createIfcRelFillsElement(u.new(), eig, None, None, o, t)
quer = (-.2, .5)
ganz = (0, 4, 0, .3, 0, 3)
tuer = lambda x0=0, x1=4: ("IfcDoor", (x0, x1, .1, .2, 0, 3))
kreis = lambda r: f.createIfcCircleProfileDef("AREA", None, q2(), float(r) * mm)
linie = lambda *q: f.createIfcArbitraryClosedProfileDef("AREA", None, f.createIfcPolyline([P(*c) for c in q]))

if was in ("ueberall hinaus", "schraeg hinaus"): loch(0, kiste(-.2, 4.2, *quer, -.2, 3.2))
if was == "hinaus buendig": loch(0, kiste(-.004, 4.004, 0, .3, -.004, 3.004))
if was == "nische an der oeffnung":
    loch(0, kiste(2.5, 4, *quer, .5, 2)); loch(0, kiste(2, 2.5, -.1, .15, 2, 3))
if was == "drei beruehren sich":
    loch(0, kiste(2, 2.5, -.1, .15, .5, 2)); loch(0, kiste(2.3, 4.2, -.1, .15, 1.8, 2.7)); loch(0, kiste(0, 2, 0, .3, 0, .5))
if was == "linie": loch(0, zug(linie((-.5, -.5), (.5, .5))))
if was == "flach": loch(0, zug(linie((-.5, 0), (0, 0), (.5, 0), (-.5, 0))))
if was == "hohlkreis": loch(0, zug(f.createIfcCircleHollowProfileDef("AREA", None, q2(), .5 * mm, .9 * mm)))
if was == "drehung null":
    loch(0, f.createIfcRevolvedAreaSolid(f.createIfcRectangleProfileDef("AREA", None, q2(), 1. * mm, 1. * mm),
         A(0, 0, 1), f.createIfcAxis1Placement(P(1, 0, 0), D(0, 1, 0)), 0.))
# ---- heil: nichts zu melden
if was in ("heil", "schraeg heil"):
    loch(0, kiste(1, 3, *quer, 1, 2)); loch(1, kiste(0, 1, *quer, 0, 2.2))
    loch(2, kiste(1, 2, -.1, .15, 1, 2)); loch(2, kiste(1.5, 2.5, -.1, .15, 1.5, 2.5)); loch(3, kiste(3, 4.5, 0, .3, 2, 3))
if was == "heil rund": loch(0, zug(kreis(.5), .5, 2.)); loch(1, zug(kreis(3.), 0, 3))
if was == "heil daneben": loch(0, kiste(6, 7, 0, .3, 0, 2)); loch(1, kiste(1, 2, .3, .6, 0, 2))
if was == "heil vieleck":
    loch(0, zug(linie((-1, -1), (1, -1), (1, 1), (0, 0), (-1, 1), (-1, -1)), .5, 2))
if was == "heil linienzug":
    pts = f.createIfcCartesianPointList2D([(-.5 * mm, -.5 * mm), (.5 * mm, -.5 * mm), (.5 * mm, .5 * mm), (-.5 * mm, .5 * mm)])
    seg = [f.create_entity("IfcLineIndex", (i + 1, (i + 1) % 4 + 1)) for i in range(4)]
    for i, s in enumerate((seg, None)):
        kurve = f.createIfcIndexedPolyCurve(pts, s, False)
        loch(i, zug(f.createIfcArbitraryClosedProfileDef("AREA", None, kurve), .5, 2))
if was == "kernbohrungen":
    for i in range(300):
        lage = f.createIfcAxis2Placement3D(P(.2 + .12 * (i % 30) - 2, -.35, .2 + .26 * (i // 30)), D(0, 1, 0), D(1, 0, 0))
        loch(0, f.createIfcExtrudedAreaSolid(kreis(.05), lage, D(0, 0, 1), .7 * mm))
# ---- GANZ OFFEN
if was == "tuer leer tuer":
    loch(0, kiste(0, 1.5, 0, .3, 0, 3), tuer(0, 1.5)); loch(0, kiste(1.5, 2.5, 0, .3, 0, 3))
    loch(0, kiste(2.5, 4, 0, .3, 0, 3), tuer(2.5, 4))
if was == "leibung hinter fenster":
    loch(0, kiste(*ganz), tuer()); loch(0, kiste(.1, 3.9, .15, .35, .1, 2.9))
if was == "gedachte fuellung": loch(0, kiste(*ganz), ("IfcVirtualElement", (0, 4, .1, .2, 0, 3)))
# ---- kaputt
if was == "darstellung falsch": bau("IfcWall", 30, R(kiste(0, 4, 0, .3, 0, 3)))
f.write(sys.argv[1])
'''


def _lade(tmp_path, was, schema="IFC4", einheit="m", ersetze=None, stoere=""):
    datei = tmp_path / "bau.ifc"
    subprocess.run([_ifc_python(), "-c", DATEI, str(datei), schema, was, einheit], check=True, capture_output=True)
    if ersetze:
        text, n = re.subn(*ersetze, datei.read_text(encoding="utf-8"), count=1)
        assert n == 1
        datei.write_text(text, encoding="utf-8")
    if not stoere:
        return seams.ifc_zu_glb(datei, tmp_path / "a.glb")
    start = ("import sys, os; sys.path.insert(0, os.path.dirname(sys.argv[1]))\n"
             "import ifc_to_glb_runner as r\n" + stoere + "\nsys.exit(r.main(sys.argv[2:]))")
    return seams.ifc_zu_glb(datei, tmp_path / "a.glb", _starte=lambda cmd, frist: subprocess.run(
        [_ifc_python(), "-c", start, *cmd[1:]], capture_output=True, text=True, timeout=frist))


ZU = ["ueberall hinaus", "schraeg hinaus", "hinaus buendig", "nische an der oeffnung", "drei beruehren sich",
      "linie", "flach", "hohlkreis", "drehung null"]


@mit_ifc
@pytest.mark.parametrize("schema", ["IFC4", "IFC2X3"])
@pytest.mark.parametrize("was", ZU)
def test_eine_wand_die_zu_blieb_steht_da(tmp_path, schema, was):
    b = _lade(tmp_path, was, schema)
    assert b["ohne_oeffnungen"] == {"IfcWall": 1} and b["oeffnungen_ungeprueft"] is False
    assert "1 Wand ohne ihre Öffnungen" in b["warnungen"][0]


@mit_ifc
def test_auch_in_millimetern(tmp_path):
    assert _lade(tmp_path, "ueberall hinaus", einheit="mm")["ohne_oeffnungen"] == {"IfcWall": 1}


@mit_ifc
@pytest.mark.parametrize("einheit", ["m", "mm"])
@pytest.mark.parametrize("was", ["heil", "schraeg heil", "heil rund", "heil daneben", "heil vieleck", "heil linienzug"])
def test_wo_das_loch_da_ist_steht_nichts(tmp_path, was, einheit):
    b = _lade(tmp_path, was, "IFC4" if was == "heil linienzug" else "IFC2X3", einheit)
    assert b["ohne_oeffnungen"] == {} and b["oeffnungen_ungeprueft"] is False


@mit_ifc
@pytest.mark.parametrize("was,offen", [("tuer leer tuer", True), ("leibung hinter fenster", False),
                                       ("gedachte fuellung", True)])
def test_ganz_offen_fragt_jede_leere_oeffnung_einzeln(tmp_path, was, offen):
    b = _lade(tmp_path, was)
    assert b["weggeschnitten"] == {"IfcWall": 1}
    assert b["weggeschnitten_ohne_fuellung"] == ({"IfcWall": 1} if offen else {})


@mit_ifc
@pytest.mark.parametrize("muster,ersatz", [
    (r"(IFCWALL\('[^']*',#\d+,'IfcWall',\$,\$,#\d+,)#\d+", r"\g<1>#2"),
    (r"(#\d+=IFCPRODUCTDEFINITIONSHAPE\(\$,\$,\()#\d+", r"\g<1>#2"),
], ids=["statt der Darstellung eine Richtung", "in der Darstellung eine Richtung"])
def test_eine_darstellung_falscher_art_kostet_kein_modell(tmp_path, muster, ersatz):
    """Bis hierher brach das Laden mit ``AttributeError`` ab (seit A1421)."""
    datei = tmp_path / "x.ifc"
    subprocess.run([_ifc_python(), "-c", DATEI, str(datei), "IFC4", "darstellung falsch", "m"], check=True,
                   capture_output=True)
    richtung = re.search(r"^(#\d+)=IFCDIRECTION", datei.read_text(encoding="utf-8"), re.M).group(1)
    b = _lade(tmp_path, "darstellung falsch", ersetze=(muster, ersatz.replace("#2", richtung)))
    assert b["status"] == "ok" and b["n_elements"] == 4
    assert b["fehlende_bauteile"] == {"IfcWall": 1}
    assert any(w.startswith("Nicht lesbar: 1 Bauteil(e).") and "Ifc" not in w for w in b["warnungen"])


@mit_ifc
def test_viele_bohrungen_sprengen_den_speicher_nicht(tmp_path):
    """300 Kernbohrungen in einem Bauteil: Strahlen mal Dreiecke in einem Zug brauchte über 2 GB."""
    b = _lade(tmp_path, "kernbohrungen",
              stoere="import resource; resource.setrlimit(resource.RLIMIT_AS, (1_500_000_000,) * 2)")
    assert b["status"] == "ok" and b["ohne_oeffnungen"] == {} and b["oeffnungen_ungeprueft"] is False


@mit_ifc
@pytest.mark.parametrize("stoere", [
    "def z(*a): raise ValueError\nr._bleibt_zu = z",
    "r._strecken = lambda d, s, w: [None] * len(s)",
    "r._oeffnungen_alt = r._oeffnungen\nr._sonde_rechteck = lambda *a: (_ for _ in ()).throw(ValueError())",
], ids=["die Prüfung bricht ab", "kein Strahl sagt etwas", "die Sonde bricht ab"])
def test_nicht_geprueft_sieht_nicht_aus_wie_gut(tmp_path, stoere):
    b = _lade(tmp_path, "heil", stoere=stoere)
    assert b["status"] == "ok" and b["ohne_oeffnungen"] == {} and b["oeffnungen_ungeprueft"] is True
    assert any("Öffnungen nicht geprüft" in w for w in b["warnungen"])


#: 200 geschlossene Kästen in einer Reihe, 40 Felder zu 5 x 5 Strahlen: gross genug zum Teilen.
NETZ = '''
import sys, os, numpy as np
sys.path.insert(0, os.path.dirname(sys.argv[1]))
import ifc_to_glb_runner as r
ecken = np.array([(x, y, z) for x in (0, .5) for y in (0, .3) for z in (0, 3)], dtype=float)
flaechen = [(0, 1, 3), (0, 3, 2), (4, 6, 7), (4, 7, 5), (0, 4, 5), (0, 5, 1),
            (2, 3, 7), (2, 7, 6), (0, 2, 6), (0, 6, 4), (1, 5, 7), (1, 7, 3)]
netz = np.concatenate([ecken[np.array(flaechen)] + (i, 0, 0) for i in range(200)])
starts = np.array([(5 * o + .05 + .08 * i, -1, .2 + .5 * j) for o in range(40) for i in range(5) for j in range(5)])
richtung = np.array((0.0, 1.0, 0.0))
mal = []
class Zaehlt(np.ndarray):
    def __matmul__(self, b):
        if self.shape == netz.shape:
            mal.append(1)
        return np.asarray(self) @ b
geteilt = r._strecken(netz.view(Zaehlt), starts, richtung)
r.GROSS_AB = 10 ** 12
am_stueck = r._strecken(netz, starts, richtung)
print(len(mal), geteilt == am_stueck, sum(bool(s) for s in geteilt))
'''


@mit_ifc
def test_viele_bohrungen_rechnen_das_netz_nur_einmal_um(tmp_path):
    """Gegenlesung R1 (M1): Je Öffnung das ganze Netz umrechnen kostete bei 2500 Bohrungen das Sechsfache."""
    lauf = subprocess.run([_ifc_python(), "-c", NETZ, str(seams.IFC_RUNNER)], capture_output=True, text=True,
                          check=True, timeout=120)
    mal, gleich, mit_treffer = lauf.stdout.split()
    assert mal == "1"
    assert gleich == "True" and int(mit_treffer) > 0
