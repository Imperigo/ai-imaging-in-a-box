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
if was == "teile":
    g = bau("IfcWall", 40); t = bau("IfcBuildingElementPart", 40, R(ganz()))
    f.createIfcRelAggregates(u.new(), eig, None, None, g, [t]); loch2(g, 40, ganz(), tuer(40))
if was == "teile tief":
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
    ("zwei loecher", {"IfcWall": 1}, {}, {}),
    ("teile", {"IfcBuildingElementPart": 1}, {}, {}),
    ("teile tief", {"IfcBuildingElementPart": 1}, {}, {}),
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
