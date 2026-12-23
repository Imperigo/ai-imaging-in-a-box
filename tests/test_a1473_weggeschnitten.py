"""A1473: Füllt eine Tür oder ein Fenster die ganze Wand, fehlt die Wand nicht.

Anlass (Bau A1431, 22.12.2026): In einer heilen Beispieldatei meldete A1421 «144 Wände fehlen». Bei
allen deckt die Öffnung die ganze Wand; der Abzug gelingt, übrig bleibt nichts, und die Tür steht da.

Gruppe A fährt den echten Weg (Fläche, Modell laden, Importeur, Naht, Prozess) mit einem
Stellvertreter für den Umwandler, Gruppe B den echten Umwandler im ``.venv-ifc``.
"""
from __future__ import annotations

import re
import subprocess

import pytest
from test_a1421_fehlende_bauteile import (KEIN_DACH, _ifc_python, _lade, _ruf, dienst, flaeche,  # noqa: F401
                                          mit_ifc, umwandler)
from test_a1431_halbe_bauteile import DATEI

from aiimaging import seams

OFFEN = "GANZ OFFEN: 2 Wände bestehen ganz aus ihrer Öffnung"


# ============================================================ A · vom Laden bis zur Seite

def test_ohne_fuellung_steht_ein_eigener_satz_da_ohne_achtung(umwandler, dienst):  # noqa: F811
    umwandler(weggeschnitten={"IfcWall": 5}, weggeschnitten_ohne_fuellung={"IfcWall": 2}, warnungen=[KEIN_DACH])
    anschluss = dienst()
    satz = _lade(anschluss)["satz"]
    assert OFFEN in satz and "ACHTUNG" not in satz and "KEIN DACH" in satz
    assert _ruf(anschluss, "GET", flaeche.WEG_KNOTEN_MAPPE)[1]["glb_stand"]["satz"] == ""


def test_mit_fuellung_steht_nichts_da(umwandler, dienst):  # noqa: F811
    umwandler(weggeschnitten={"IfcWall": 144}, weggeschnitten_ohne_fuellung={}, ohne_geometrie={"IfcWall": 144})
    satz = _lade(dienst())["satz"]
    assert "GANZ OFFEN" not in satz and "ACHTUNG" not in satz


def test_was_wirklich_fehlt_steht_davor(umwandler, dienst):  # noqa: F811
    umwandler(fehlende_bauteile={"IfcDoor": 1}, weggeschnitten_ohne_fuellung={"IfcWall": 2})
    satz = _lade(dienst())["satz"]
    assert satz.index("ACHTUNG: 1 Tür fehlt") < satz.index(OFFEN)


@pytest.mark.parametrize("zahlen,anfang", [
    ({"IfcWall": 1}, "GANZ OFFEN: 1 Wand besteht ganz aus ihrer Öffnung"),
    ({"IfcRoof": 1}, "GANZ OFFEN: 1 Dach besteht ganz aus seiner Öffnung"),
    ({"IfcWall": 1, "IfcRoof": 1}, "GANZ OFFEN: 1 Dach und 1 Wand bestehen ganz aus ihrer Öffnung"),
    ({}, ""), (None, ""), ({"IfcWall": 0}, "")])
def test_der_satz(zahlen, anfang):
    satz = seams.satz_weggeschnitten(zahlen)
    assert satz.startswith(anfang) if anfang else satz == ""
    assert "Ifc" not in satz and "ACHTUNG" not in satz


# ============================================================ B · der echte Umwandler

#: Baut auf der Datei aus A1431 auf: dieselben vier Wände (4 x 0.3 x 3), eigene Öffnungen.
MEHR = DATEI.replace("f.write(sys.argv[1])", '''
def loch2(wand, x, k, *fuellung):
    o = bau("IfcOpeningElement", x, R(k)); f.createIfcRelVoidsElement(u.new(), eig, None, None, wand, o)
    for z in fuellung: f.createIfcRelFillsElement(u.new(), eig, None, None, o, z)
tuer = lambda x: bau("IfcDoor", x, R(quader(4, .1, 3)))
ganz = lambda: quader(4, .3, 3)
if was == "tuer": loch2(w[0], 0, ganz(), tuer(0)); loch2(w[1], 6, quader(4.2, 1, 3.5), tuer(6))
if was == "leer": loch2(w[0], 0, ganz())
if was == "tuer ohne koerper": loch2(w[0], 0, ganz(), bau("IfcDoor", 0))
if was == "zwei loecher":
    loch2(w[0], -1, quader(2, 1, 3), tuer(0)); loch2(w[0], 1, quader(2, 1, 3))
if was == "zwei loecher, zwei tueren":
    loch2(w[0], -1, quader(2, 1, 3), tuer(-1)); loch2(w[0], 1, quader(2, 1, 3), tuer(1))
if was == "nische in der tuer": loch2(w[0], 0, ganz(), tuer(0)); loch2(w[0], 0, quader(1, 1, 1))
if was == "tuer nicht zu bilden": loch2(w[0], 0, ganz(), bau("IfcDoor", 0, R(quader(4, .1, 0))))
if was == "halb daneben": loch2(w[0], 0, ganz(), tuer(0)); loch(w[1], 6, R(schlecht))
if was == "alles zusammen": loch2(w[0], 0, ganz()); loch(w[1], 6, R(schlecht)); bau("IfcWall", 50, R(schlecht))
if was in ("zwei schichten", "schicht bleibt"):
    g = bau("IfcWall", 40)
    t = [bau("IfcBuildingElementPart", 40, R(quader(6 if was == "schicht bleibt" and i else 4, .1, 3))) for i in (0, 1)]
    f.createIfcRelAggregates(u.new(), eig, None, None, g, t); loch2(g, 40, ganz())
if was == "rund":
    loch2(w[0], 0, f.createIfcExtrudedAreaSolid(f.createIfcCircleProfileDef("AREA", None,
        f.createIfcAxis2Placement2D(P(0, 0), None), 3.), A(0, 0, 0), f.createIfcDirection([0., 0., 1.]), 3.), tuer(0))
if was == "eine schicht":
    g = bau("IfcWall", 40); t = bau("IfcBuildingElementPart", 40, R(ganz()))
    f.createIfcRelAggregates(u.new(), eig, None, None, g, [t]); loch2(g, 40, ganz(), tuer(40))
if was == "schicht tief":
    g, m2 = bau("IfcWall", 40), bau("IfcElementAssembly", 40); t = bau("IfcBuildingElementPart", 40, R(ganz()))
    f.createIfcRelAggregates(u.new(), eig, None, None, g, [m2]); f.createIfcRelAggregates(u.new(), eig, None, None, m2, [t])
    loch2(g, 40, ganz(), tuer(40))
if was == "kaputte tuer": loch2(w[0], 0, ganz(), tuer(0))
if was == "kaputte karte": loch2(w[0], 0, ganz(), tuer(0)); loch(w[0], 0, R(karte(gut)))
if was == "links": loch2(w[0], -1, quader(4, 1, 3), tuer(0))
if was == "rechts": loch2(w[0], 1, quader(4, 1, 3), tuer(0))
if was == "beides": loch2(w[0], 0, ganz())
if was in ("kaputt", "beides"): loch2(bau("IfcWall", 50, R(quader(4, .3, 0))), 50, ganz(), tuer(50))
if was in ("klein", "gescheitert"): loch2(w[0], 0, quader(1, 1, 2), tuer(0))
f.write(sys.argv[1])''')

LEER = ("class L:\n    class geometry: verts = faces = material_ids = materials = ()\n"
        "def cs(e, p):\n    ohne = e.get('disable-opening-subtractions')\n"
        "    return L() if p.is_a('IfcWall') and p.HasOpenings and not ohne else echt(e, p)\ng.create_shape = cs\n")
#: Das Protokoll nennt den Abzug an genau dieser Wand gescheitert.
NENNT = ("def lg():\n    return log() + '[Error] [2026-12-22 19:31:46] Opening subtraction failed for 1 openings\\n'"
         " + ''.join(f'#{n}=IfcWall()\\n' for n in nummern)\n"
         "nummern = []\n_cs = g.create_shape\n"
         "def cs2(e, p):\n    if p.is_a('IfcWall') and p.HasOpenings: nummern[:] = [p.id()]\n    return _cs(e, p)\n"
         "g.create_shape = cs2\nifcopenshell.get_log = lg\n")


def _lauf(tmp_path, schema, was, stoere="", *ersetze):
    datei = tmp_path / "bau.ifc"
    subprocess.run([_ifc_python(), "-c", MEHR, str(datei), schema, was], check=True, capture_output=True)
    if ersetze:
        text, n = re.subn(*ersetze, datei.read_text(encoding="utf-8"), count=1)
        assert n == 1
        datei.write_text(text, encoding="utf-8")
    start = ("import sys, os; sys.path.insert(0, os.path.dirname(sys.argv[1]))\n"
             "import ifc_to_glb_runner as r, ifcopenshell, ifcopenshell.geom as g\n"
             "echt, log = g.create_shape, ifcopenshell.get_log\n" + stoere + "\nsys.exit(r.main(sys.argv[2:]))")
    return seams.ifc_zu_glb(datei, tmp_path / "a.glb", _starte=lambda cmd, frist: subprocess.run(
        [_ifc_python(), "-c", start, *cmd[1:]], capture_output=True, text=True, timeout=frist))


@mit_ifc
@pytest.mark.parametrize("schema", ["IFC4", "IFC2X3"])
@pytest.mark.parametrize("was,weg,offen,fehlt", [
    ("tuer", {"IfcWall": 2}, {}, {}),
    ("zwei loecher", {"IfcWall": 1}, {"IfcWall": 1}, {}),     # nur in einem steht eine Tür
    ("zwei loecher, zwei tueren", {"IfcWall": 1}, {}, {}),
    ("nische in der tuer", {"IfcWall": 1}, {}, {}),
    ("rund", {"IfcWall": 1}, {}, {}),
    ("tuer nicht zu bilden", {"IfcWall": 1}, {}, {"IfcDoor": 1}),
    ("zwei schichten", {"IfcBuildingElementPart": 2}, {"IfcWall": 1}, {}),    # eine Wand, nicht zwei Teile
    ("schicht bleibt", {"IfcBuildingElementPart": 1}, {}, {}),
    ("eine schicht", {"IfcBuildingElementPart": 1}, {}, {}),
    ("schicht tief", {"IfcBuildingElementPart": 1}, {}, {}),
    ("leer", {"IfcWall": 1}, {"IfcWall": 1}, {}),
    ("tuer ohne koerper", {"IfcWall": 1}, {"IfcWall": 1}, {}),
    ("klein", {}, {}, {}),
    ("beides", {"IfcWall": 1}, {"IfcWall": 1}, {"IfcWall": 1}),
    ("kaputt", {}, {}, {"IfcWall": 1})])
def test_der_echte_umwandler(tmp_path, schema, was, weg, offen, fehlt):
    b = _lauf(tmp_path, schema, was)
    assert (b["weggeschnitten"], b["weggeschnitten_ohne_fuellung"], b["fehlende_bauteile"]) == (weg, offen, fehlt)
    assert b["ohne_oeffnungen"] == {} and b["ohne_geometrie"] == weg, "Leer bleibt leer gezählt."
    saetze = " ".join(b["warnungen"])
    assert ("GANZ OFFEN" in saetze, "ACHTUNG" in saetze) == (bool(offen), bool(fehlt))
    assert not fehlt or b["warnungen"][0].startswith("ACHTUNG"), "Was fehlt, steht vorn."


@mit_ifc
@pytest.mark.parametrize("was,fehlt", [("halb daneben", {}), ("alles zusammen", {"IfcWall": 1})])
def test_eine_halbe_wand_wird_neben_einer_weggeschnittenen_gemeldet(tmp_path, was, fehlt):
    """Das Protokoll leert sich beim Lesen: Wer es zweimal liest, findet beim zweiten Mal nichts."""
    b = _lauf(tmp_path, "IFC4", was)
    assert (b["weggeschnitten"], b["ohne_oeffnungen"], b["fehlende_bauteile"]) == ({"IfcWall": 1}, {"IfcWall": 1}, fehlt)
    assert "1 Wand ohne ihre Öffnungen" in b["warnungen"][0]


@mit_ifc
@pytest.mark.parametrize("wann", ["beim ersten Bilden", "beim Entscheid"])
def test_speichermangel_nur_im_protokoll_lehnt_das_modell_ab(tmp_path, wann):
    """Die Wand entsteht, nur das Protokoll nennt den Mangel, und eine andere ist weggeschnitten."""
    spaeter = wann == "beim Entscheid"
    with pytest.raises(seams.SeamError, match="MemoryError"):
        _lauf(tmp_path, "IFC4", "tuer", "zeilen = []\ndef cs(e, p):\n"
              f"    if p.is_a('IfcWall') and bool(e.get('disable-opening-subtractions')) == {spaeter}:\n"
              "        zeilen.append('[Error] std::bad_alloc\\n')\n    return echt(e, p)\n"
              "def lg():\n    t = log() + ''.join(zeilen); zeilen.clear(); return t\n"
              "g.create_shape = cs\nifcopenshell.get_log = lg\n")


@mit_ifc
def test_entsteht_auch_ohne_abzug_kein_koerper_fehlt_die_wand(tmp_path):
    """Auch wenn sich ihre Ausdehnung ausrechnen liesse: Gerechnet ist nicht gebildet."""
    b = _lauf(tmp_path, "IFC4", "leer", "def cs(e, p):\n    if e.get('disable-opening-subtractions'): "
              "raise RuntimeError('Failed to process shape')\n    return echt(e, p)\ng.create_shape = cs\n")
    assert (b["weggeschnitten"], b["fehlende_bauteile"]) == ({}, {"IfcWall": 1})


@mit_ifc
def test_die_ausdehnung_ist_gelesen_solange_die_form_da_ist(tmp_path):
    """Gibt man die Form zu früh frei, sind die ersten Zahlen Unsinn, und das fällt nur manchmal auf."""
    ziel = tmp_path / "kaesten.txt"
    _lauf(tmp_path, "IFC4", "rund", "_d = r._deckt\ndef d(k, w):\n"
          f"    print(*(round(float(x), 2) + 0. for q in (*k, w) for y in q for x in y), file=open({str(ziel)!r}, 'a'))\n"
          "    return _d(k, w)\nr._deckt = d\nr._klotz = lambda *a: None\n")
    assert set(ziel.read_text().split("\n")) == {"-3.0 -3.0 0.0 3.0 3.0 3.0 -2.0 -0.15 0.0 2.0 0.15 3.0", ""}


@mit_ifc
def test_jede_oeffnung_einmal_und_die_schleife_meldet_sich(tmp_path):
    """Zwei Schichten teilen eine Öffnung. Nach 600 s ohne neue Meldung gälte das Laden als stehen geblieben."""
    ziel = tmp_path / "ruf.txt"
    _lauf(tmp_path, "IFC4", "zwei schichten", f"aus = open({str(ziel)!r}, 'w')\n"
          "def cs(e, p):\n    print('form', p.is_a(), file=aus); return echt(e, p)\ng.create_shape = cs\n"
          "_i = r.ifc_to_glb\nr.ifc_to_glb = lambda a, b, m=None: _i(a, b, lambda *x: print(*x, file=aus))\n"
          "r._klotz = lambda *a: None\n")
    zeilen = ziel.read_text().split("\n")
    assert zeilen.count("form IfcOpeningElement") == 1
    # Vier Wände, das Ganze der Schichten und zwei Schichten, davon zwei leer.
    assert [z for z in zeilen if z.startswith("bauteile")][-3:] == ["bauteile 6 6", "bauteile 7 8", "bauteile 8 8"]


KLOETZE = """
import sys, os, math, random; sys.path.insert(0, os.path.dirname(sys.argv[1]))
import ifc_to_glb_runner as r, ifcopenshell, ifcopenshell.geom as g, numpy as np
z = random.Random(1473)
def richtung(): return [z.uniform(-1, 1), z.uniform(-1, 1), z.uniform(.2, 1)]
for mass in (1., .001, .3048):
    f = ifcopenshell.file(schema="IFC4"); k = 1 / mass
    P = lambda *c: f.createIfcCartesianPoint([float(x) * k for x in c])
    D = lambda *c: f.createIfcDirection([float(x) for x in c])
    A = lambda *c: f.createIfcAxis2Placement3D(P(*c), D(*richtung()), D(1, z.uniform(-1, 1), 0))
    m = f.createIfcGeometricRepresentationContext(None, "Model", 3, 1e-5, f.createIfcAxis2Placement3D(P(0, 0, 0)), None)
    fuss = f.createIfcSIUnit(None, "LENGTHUNIT", "MILLI" if mass == .001 else None, "METRE")
    if mass == .3048:
        fuss = f.createIfcConversionBasedUnit(f.createIfcDimensionalExponents(1, 0, 0, 0, 0, 0, 0), "LENGTHUNIT", "FOOT",
                                              f.createIfcMeasureWithUnit(f.createIfcLengthMeasure(.3048), fuss))
    f.createIfcProject(ifcopenshell.guid.new(), None, "M", None, None, None, None, [m], f.createIfcUnitAssignment([fuss]))
    e = g.settings(); e.set("use-world-coords", True)
    for i in range(40):
        lage = z.choice([None, f.createIfcAxis2Placement2D(P(z.uniform(-1, 1), z.uniform(-1, 1)), D(z.uniform(.1, 1), z.uniform(-1, 1)))])
        if i % 2: profil = f.createIfcRectangleProfileDef("AREA", None, lage, z.uniform(.1, 5) * k, z.uniform(.1, 5) * k)
        else:
            ecken = [P(math.cos(w) * z.uniform(1, 3), math.sin(w) * z.uniform(1, 3)) for w in np.linspace(0, 6.28, z.randint(4, 8))[:-1]]
            profil = f.createIfcArbitraryClosedProfileDef("AREA", None, f.createIfcPolyline([*ecken, ecken[0]]))
        zug = f.createIfcExtrudedAreaSolid(profil, z.choice([None, A(1, 2, 3)]), D(*z.choice([(0, 0, 1), (0, 0, -1), richtung(), (0, 0, 2)])), z.uniform(.1, 4) * k)
        ort = f.createIfcLocalPlacement(f.createIfcLocalPlacement(None, A(z.uniform(-9, 9), 4, 1)), A(z.uniform(-9, 9), 0, 0))
        o = f.createIfcOpeningElement(ifcopenshell.guid.new(), None, "o", None, None, ort, f.createIfcProductDefinitionShape(None, None, [f.createIfcShapeRepresentation(m, "Body", "SweptSolid", [zug])]))
        form = g.create_shape(e, o); v = np.array(form.geometry.verts).reshape(-1, 3)
        a = r._klotz(o, mass)
        assert a and np.allclose(a, (v.min(0), v.max(0)), atol=1e-4), (mass, i, a, v.min(0), v.max(0))
        for d, feld in [(zug, "Depth")] + [(profil, "XDim"), (profil, "YDim")] * (i % 2):
            alt = getattr(d, feld)
            setattr(d, feld, 0.); assert r._klotz(o, mass) is None, feld
            setattr(d, feld, alt)
        o.Representation.Representations = [*o.Representation.Representations] * 2
        assert r._klotz(o, mass) is None
print("120 gleich")
"""


@mit_ifc
def test_die_gerechnete_ausdehnung_ist_die_der_bibliothek():
    """120 zufällige gedrehte Klötze in Metern, Millimetern und Fuss, auch schräg gezogen."""
    lauf = subprocess.run([_ifc_python(), "-c", KLOETZE, str(seams.__file__).replace("seams.py", "runners/x")],
                          capture_output=True, text=True, timeout=120)
    assert lauf.stdout.strip() == "120 gleich", lauf.stderr[-1500:]


@mit_ifc
@pytest.mark.parametrize("was,stoere", [
    ("klein", LEER), ("links", LEER), ("rechts", LEER),  # leer, obwohl das Loch die Wand nicht deckt
    ("zwei loecher", LEER + NENNT)], ids=["Loch zu klein", "Loch nur links", "Loch nur rechts", "Abzug gescheitert"])
def test_leer_aus_einem_anderen_grund_fehlt_weiter(tmp_path, was, stoere):
    b = _lauf(tmp_path, "IFC4", was, stoere)
    assert b["fehlende_bauteile"] == {"IfcWall": 1}
    assert [w for w in b["warnungen"] if w.startswith("ACHTUNG: 1 Wand fehlt im Modell.")]


@mit_ifc
def test_geht_beim_zweiten_bilden_der_speicher_aus_scheitert_das_laden(tmp_path):
    with pytest.raises(seams.SeamError, match="MemoryError"):
        _lauf(tmp_path, "IFC4", "tuer", "def cs(e, p):\n    if e.get('disable-opening-subtractions'): "
              "raise RuntimeError('std::bad_alloc')\n    return echt(e, p)\ng.create_shape = cs\n")


@mit_ifc
@pytest.mark.parametrize("was,muster,ersatz,offen", [
    ("kaputte tuer", r"(IFCRELFILLSELEMENT\([^;]*,#\d+,)#\d+(\);)", r"\1$\2", {"IfcWall": 1}),
    ("kaputte karte", r"IFCMAPPEDITEM\(#\d+", "IFCMAPPEDITEM($", {}),
], ids=["Verweis auf die Tür", "Karte einer zweiten Öffnung"])
def test_ein_kaputter_verweis_kostet_kein_modell(tmp_path, was, muster, ersatz, offen):
    b = _lauf(tmp_path, "IFC4", was, "", muster, ersatz)
    assert (b["status"], b["weggeschnitten"], b["weggeschnitten_ohne_fuellung"]) == ("ok", {"IfcWall": 1}, offen)


@mit_ifc
def test_geht_die_entscheidung_selbst_schief_gilt_die_wand_als_fehlend(tmp_path):
    b = _lauf(tmp_path, "IFC4", "tuer", "r._ist_gefuellt = lambda *a: 1 / 0\n")
    assert (b["status"], b["weggeschnitten"], b["fehlende_bauteile"]) == ("ok", {}, {"IfcWall": 2})
