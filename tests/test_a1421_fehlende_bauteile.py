"""A1421: Kann die Visbox ein Bauteil der IFC nicht bilden, sagt sie es beim Laden.

Anlass (Gegenlesung A1383/0002, 22.12.2026): Scheitert im Umwandler jede fünfte Wand, meldete er
«ok» mit 72 von 80 Bauteilen. Er zählte die Lücke, aber niemand las die Zahl.

Gruppe A fährt den echten Weg (Fläche, Modell laden, Importeur, Naht, Prozess) mit einem
Stellvertreter für den Umwandler. Gruppe B prüft am Umwandler, was ein Körper ist. Gruppe C fährt
den echten Umwandler und braucht das ``.venv-ifc``.
"""
from __future__ import annotations

import http.client
import importlib.util
import json
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from aiimaging import arbeitsgang, modellladen, seams

WURZEL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WURZEL / "oberflaeche"))
import server as flaeche  # noqa: E402

sys.path.remove(str(WURZEL / "oberflaeche"))

IFC = ("ISO-10303-21;\nHEADER;\nFILE_SCHEMA(('IFC4'));\nENDSEC;\nDATA;\n"
       "#1=IFCPROJECT('0YvctVUKr0kugbFTf53O9L',$,'P',$,$,$,$,$,$);\nENDSEC;\n"
       "END-ISO-10303-21;\n").encode()
KEIN_DACH = "KEIN DACH IN DER DATEI: Die IFC enthält kein Dach."


def _glb() -> bytes:
    """Ein Dreieck, als vollständige glb."""
    bin_ = struct.pack("<9f", 0, 0, 0, 8, 0, 0, 0, 3, 5)
    js = json.dumps({"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}],
                     "nodes": [{"mesh": 0, "name": "IfcWall_1"}],
                     "meshes": [{"primitives": [{"attributes": {"POSITION": 0}}]}],
                     "buffers": [{"byteLength": 36}], "bufferViews": [{"buffer": 0, "byteLength": 36}],
                     "accessors": [{"bufferView": 0, "componentType": 5126, "count": 3, "type": "VEC3",
                                    "min": [0, 0, 0], "max": [8, 3, 5]}]}).encode()
    js += b" " * (-len(js) % 4)
    return (struct.pack("<4sII", b"glTF", 2, 28 + len(js) + 36) + struct.pack("<I4s", len(js), b"JSON")
            + js + struct.pack("<I4s", 36, b"BIN\0") + bin_)


# ============================================================ A · vom Laden bis zur Seite

@pytest.fixture
def umwandler(tmp_path, monkeypatch):
    """``umwandler(**bericht)``: ein Stellvertreter, der eine glb schreibt und diesen Bericht gibt."""
    ordner = tmp_path / "geheim"
    (ordner / "mappen").mkdir(parents=True)
    (ordner / "vorlage.glb").write_bytes(_glb())
    monkeypatch.setenv(modellladen.MAPPEN_ORDNER_ENV, str(ordner / "mappen"))

    def stelle(**bericht):
        voll = {"status": "ok", "up_axis": "Y", "n_elements": 72, "n_triangles": 1, "warnungen": [],
                "bbox": [[0, 0, 0], [8, 5, 3]], "geometrie_fehler": {}, "ohne_geometrie": {}} | bericht
        (ordner / "umwandler.py").write_text(
            "import json, shutil, sys\n"
            "if 'raeume' in sys.argv[1]:\n"
            "    print(json.dumps({'status': 'ok', 'raeume': [], 'n_raeume': 0})); sys.exit(0)\n"
            f"print({seams.FORTSCHRITT_ZEILE + json.dumps({'phase': 'schreiben'})!r}, file=sys.stderr)\n"
            f"shutil.copy({str(ordner / 'vorlage.glb')!r}, sys.argv[3])\n"
            f"b = {voll!r} | {{'glb_path': sys.argv[3]}}\n"
            "print(json.dumps(b)); sys.exit(0 if b['status'] == 'ok' else 1)\n", encoding="utf-8")
        programm = ordner / "python"
        programm.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{ordner / "umwandler.py"}" "$@"\n')
        programm.chmod(0o755)
        monkeypatch.setenv("AIIMAGING_IFC_PYTHON", str(programm))
        return ordner / "mappen"

    return stelle


@pytest.fixture
def dienst(tmp_path):
    laufend = []

    def starte():
        s = flaeche.baue_server(anschluss=0, ablage=tmp_path / "ablage")
        threading.Thread(target=s.serve_forever, daemon=True).start()
        laufend.append(s)
        return s.server_address[1]

    yield starte
    for s in laufend:
        s.shutdown()
        s.server_close()


def _ruf(anschluss, art, weg, rumpf=None, typ="application/json"):
    c = http.client.HTTPConnection("127.0.0.1", anschluss, timeout=30)
    c.request(art, weg, rumpf, {"Content-Type": typ} if rumpf is not None else {})
    antwort = c.getresponse()
    daten = json.loads(antwort.read().decode("utf-8"))
    c.close()
    return antwort.status, daten


def _lade(anschluss, name="haus.ifc") -> dict:
    grenze = "xGRENZEx"
    rumpf = (f'--{grenze}\r\nContent-Disposition: form-data; name="datei"; filename="{name}"\r\n'
             "Content-Type: application/octet-stream\r\n\r\n").encode() + IFC + f"\r\n--{grenze}--\r\n".encode()
    status, daten = _ruf(anschluss, "POST", flaeche.WEG_KNOTEN_MODELL_LADEN, rumpf,
                         f"multipart/form-data; boundary={grenze}")
    assert status in (200, 202), daten
    ende = time.monotonic() + 20
    while time.monotonic() < ende:
        stand = _ruf(anschluss, "GET", flaeche.WEG_KNOTEN_MODELL_LADEN)[1]["laden"]
        if stand and stand["stand"] in ("geladen", "fehler"):
            return stand
        time.sleep(0.03)
    raise AssertionError("kam nicht")


WAND_FEHLT = "ACHTUNG: 8 Wände fehlen im Modell."


def test_starttest_fehlende_waende_stehen_auf_der_flaeche_und_am_knoten(umwandler, dienst):
    mappen = umwandler(fehlende_bauteile={"IfcWall": 8}, warnungen=[KEIN_DACH])
    anschluss = dienst()
    stand = _lade(anschluss)
    assert stand["stand"] == "geladen", stand
    assert WAND_FEHLT in stand["satz"]
    assert stand["satz"].index(WAND_FEHLT) < stand["satz"].index("KEIN DACH"), "Was fehlt, steht vorn."
    knoten = _ruf(anschluss, "GET", flaeche.WEG_KNOTEN_MAPPE)[1]
    assert knoten["glb"] is True, "Das Modell bleibt benutzbar."
    assert knoten["glb_stand"]["satz"].startswith(WAND_FEHLT) and "KEIN DACH" not in knoten["glb_stand"]["satz"]
    status, seite = _ruf(anschluss, "GET", "/api/projekt?ordner=" + str(mappen / "haus"))
    assert status == 200 and [h for h in seite["import"]["hinweise"] if h.startswith(WAND_FEHLT)]


def test_der_hinweis_steht_auch_nach_einem_neustart_noch_da(umwandler, dienst):
    mappen = umwandler(fehlende_bauteile={"IfcWall": 8})
    _lade(dienst())
    neu = dienst()
    knoten = _ruf(neu, "GET", f"{flaeche.WEG_KNOTEN_MAPPE}?ordner={mappen / 'haus'}")[1]
    assert knoten["glb_stand"]["satz"].startswith(WAND_FEHLT), knoten


def test_ein_vollstaendiges_modell_sagt_nichts(umwandler, dienst):
    """Auch wenn der Umwandler Teile ohne Körper gezählt hat: Dort fehlt nichts."""
    umwandler(fehlende_bauteile={}, geometrie_fehler={"IfcWall": 3}, ohne_geometrie={"IfcSite": 1})
    anschluss = dienst()
    stand = _lade(anschluss)
    knoten = _ruf(anschluss, "GET", flaeche.WEG_KNOTEN_MAPPE)[1]
    assert "ACHTUNG" not in stand["satz"] and knoten["glb_stand"]["satz"] == ""


def test_das_berichtigte_modell_nimmt_den_hinweis_weg(umwandler, dienst):
    umwandler(fehlende_bauteile={"IfcWall": 8})
    anschluss = dienst()
    _lade(anschluss)
    mappen = umwandler(fehlende_bauteile={})
    (mappen / "haus.ifc").write_bytes(IFC + b"\n")
    arbeitsgang.ersetze_modell(mappen / "haus", mappen / "haus.ifc")
    assert _ruf(anschluss, "GET", flaeche.WEG_KNOTEN_MAPPE)[1]["glb_stand"]["satz"] == ""


@pytest.mark.parametrize("fehlend,anfang", [
    ({"IfcWall": 1}, "ACHTUNG: 1 Wand fehlt im Modell."),
    ({"IfcWall": 2, "IfcWallStandardCase": 6}, "ACHTUNG: 8 Wände fehlen im Modell."),
    ({"IfcWindow": 1, "IfcSlab": 12}, "ACHTUNG: 12 Decken oder Platten und 1 Fenster fehlen im Modell."),
    ({"IfcDoor": 2, "IfcRoof": 1, "IfcWall": 3}, "ACHTUNG: 3 Wände, 2 Türen und 1 Dach fehlen im Modell."),
    ({"IfcBuildingElementProxy": 1, "IfcFlowTerminal": 2}, "ACHTUNG: 3 übrige Bauteile fehlen im Modell."),
    ({"IfcFlowTerminal": 1}, "ACHTUNG: 1 übriges Bauteil fehlt im Modell."),
    ({"IfcWall": 9, "IfcSlab": 8, "IfcDoor": 7, "IfcWindow": 6, "IfcBeam": 5},
     "ACHTUNG: 9 Wände, 8 Decken oder Platten, 7 Türen und 11 weitere Bauteile fehlen im Modell."),
    ({"IfcWall": 0}, ""), ({}, ""), (None, ""), ([], ""), ({"IfcWall": "viele"}, "")])
def test_der_satz(fehlend, anfang):
    satz = seams.satz_fehlende_bauteile(fehlend)
    assert satz.startswith(anfang) if anfang else satz == ""
    assert "Ifc" not in satz and (not anfang or "Nächster Schritt: " in satz)


def test_geht_der_speicher_aus_entsteht_kein_modell(umwandler, dienst):
    mappen = umwandler(status="error", error="MemoryError: ")
    stand = _lade(dienst())
    assert stand["stand"] == "fehler" and "zu gross für den Arbeitsspeicher" in stand["satz"]
    assert not (mappen / "haus").exists()


# ============================================================ B · was ein Körper ist

def _runner():
    spec = importlib.util.spec_from_file_location("runner_a1421", seams.IFC_RUNNER)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


def _ding(*arten, **felder):
    return SimpleNamespace(is_a=lambda n: n in arten, **felder)


VOLUMEN, LINIE = _ding("IfcSolidModel"), _ding("IfcCurve")
NETZ = _ding("IfcTessellatedItem")


def _produkt(*darstellungen):
    return SimpleNamespace(Representation=SimpleNamespace(Representations=[
        SimpleNamespace(RepresentationIdentifier=k, Items=i) for k, i in darstellungen]))


def _karte(*items):
    return _ding("IfcMappedItem", MappingSource=SimpleNamespace(
        MappedRepresentation=SimpleNamespace(Items=items)))


@pytest.mark.parametrize("produkt,hat", [
    (_produkt(("Body", [VOLUMEN])), True), (_produkt(("Body", [LINIE, NETZ])), True),
    (_produkt((None, [VOLUMEN])), True), (_produkt(("Axis", [LINIE]), ("Body", [VOLUMEN])), True),
    (_produkt(("Body", [_karte(_karte(VOLUMEN))])), True),
    (_produkt(("Body", [_ding("IfcGeometricSet", Elements=[_ding("IfcSurface")])])), True),
    (_produkt(("Axis", [LINIE])), False), (_produkt(("Body", [LINIE])), False),
    (_produkt(("Body", [])), False), (_produkt(("Body", None)), False), (_produkt(), False),
    (_produkt(("Body", [_karte(LINIE)])), False), (_produkt(("Box", [_ding("IfcBoundingBox")])), False),
    (_produkt(("Clearance", [VOLUMEN])), False),
    (_produkt(("Body", [_ding("IfcGeometricSet", Elements=[LINIE])])), False)])
def test_nur_ein_koerper_kann_fehlen(produkt, hat):
    assert _runner()._hat_koerper(produkt) is hat


def test_eine_karte_die_auf_sich_selbst_zeigt_haelt_nichts_an():
    karte = _karte()
    karte.MappingSource.MappedRepresentation.Items = [karte]
    assert _runner()._hat_koerper(_produkt(("Body", [karte]))) is False


# ============================================================ C · der echte Umwandler

def _ifc_python():
    try:
        return seams.finde_ifc_python()
    except seams.SeamError:
        return None


mit_ifc = pytest.mark.skipif(_ifc_python() is None, reason="kein .venv-ifc auf diesem Gerät")

#: Jede Art, wie ein Bauteil keinen Körper hat, und jede, wie einer nicht zu bilden ist.
DATEI = '''
import sys, ifcopenshell, ifcopenshell.guid as u
f = ifcopenshell.file(schema=sys.argv[2])
P = lambda *c: f.createIfcCartesianPoint([float(x) for x in c])
D = lambda *c: f.createIfcDirection([float(x) for x in c])
A = lambda *c: f.createIfcAxis2Placement3D(P(*c), D(0, 0, 1), D(1, 0, 0))
m = f.createIfcGeometricRepresentationContext(None, "Model", 3, 1e-5, A(0, 0, 0), None)
wer = f.createIfcPersonAndOrganization(f.createIfcPerson(None, "x"), f.createIfcOrganization(None, "x"))
eig = f.createIfcOwnerHistory(wer, f.createIfcApplication(wer[1], "1", "x", "x"), None, "ADDED", None, None, None, 0)
f.createIfcProject(u.new(), eig, "M", None, None, None, None, [m],
                   f.createIfcUnitAssignment([f.createIfcSIUnit(None, "LENGTHUNIT", None, "METRE")]))
def quader(hoch=3.):
    return f.createIfcExtrudedAreaSolid(f.createIfcRectangleProfileDef(
        "AREA", None, f.createIfcAxis2Placement2D(P(0, 0), None), 1., 1.), A(0, 0, 0), D(0, 0, 1), hoch)
def bau(art, *r):
    f.create_entity(art, GlobalId=u.new(), OwnerHistory=eig, Name=art,
                    ObjectPlacement=f.createIfcLocalPlacement(None, A(0, 0, 0)),
                    Representation=f.createIfcProductDefinitionShape(None, None, list(r)) if r else None)
R = lambda k, t, *i: f.createIfcShapeRepresentation(m, k, t, list(i))
linie = f.createIfcPolyline([P(0, 0), P(4, 0)])
bau("IfcWall", R("Body", "SweptSolid", quader()))
bau("IfcWall", R("Axis", "Curve2D", linie))
bau("IfcSite", R("FootPrint", "GeometricCurveSet", f.createIfcGeometricCurveSet([linie])))
bau("IfcSpace", R("Body", "SweptSolid", quader(0.)))
bau("IfcOpeningElement", R("Body", "SweptSolid", quader(0.)))
bau("IfcBuildingStorey"); bau("IfcElementAssembly"); bau("IfcCurtainWall")
if len(sys.argv) > 3:
    bau("IfcWall", R("Body", "SweptSolid", quader(0.))); bau("IfcDoor", R("Body", "SweptSolid", quader(0.)))
f.write(sys.argv[1])
'''


def _lauf(tmp_path, *angaben, stoere=""):
    datei = tmp_path / "bau.ifc"
    subprocess.run([_ifc_python(), "-c", DATEI, str(datei), *angaben], check=True, capture_output=True)
    start = ("import sys, os; sys.path.insert(0, os.path.dirname(sys.argv[1]))\n"
             "import ifc_to_glb_runner as r, ifcopenshell, ifcopenshell.geom as g\n"
             "echt, log = g.create_shape, ifcopenshell.get_log\n" + stoere +
             "\nsys.exit(r.main(sys.argv[2:]))")
    return lambda cmd, frist: subprocess.run([_ifc_python(), "-c", start, *cmd[1:]], capture_output=True,
                                             text=True, timeout=frist), datei


@mit_ifc
@pytest.mark.parametrize("schema", ["IFC4", "IFC2X3"])
def test_ohne_koerper_kein_hinweis_mit_koerper_schon(tmp_path, schema):
    starte, datei = _lauf(tmp_path, schema)
    b = seams.ifc_zu_glb(datei, tmp_path / "a.glb", _starte=starte)
    assert b["n_elements"] == 1 and b["fehlende_bauteile"] == {}
    assert not [w for w in b["warnungen"] if w.startswith("ACHTUNG")]
    starte, datei = _lauf(tmp_path, schema, "kaputt")
    b = seams.ifc_zu_glb(datei, tmp_path / "b.glb", _starte=starte)
    assert b["fehlende_bauteile"] == {"IfcDoor": 1, "IfcWall": 1} and b["status"] == "ok"
    assert b["warnungen"][0].startswith("ACHTUNG: 1 Tür und 1 Wand fehlen im Modell.")


@mit_ifc
def test_ein_leer_gelieferter_koerper_fehlt_auch(tmp_path):
    starte, datei = _lauf(tmp_path, "IFC4", stoere=(
        "class L:\n    class geometry: verts = faces = material_ids = materials = ()\n"
        "g.create_shape = lambda e, p: L() if p.is_a('IfcWall') else echt(e, p)"))
    with pytest.raises(seams.SeamError, match="keine Geometrie im IFC"):
        seams.ifc_zu_glb(datei, tmp_path / "a.glb", _starte=starte)
    starte, datei = _lauf(tmp_path, "IFC4", "kaputt", stoere=(
        "class L:\n    class geometry: verts = faces = material_ids = materials = ()\n"
        "def cs(e, p):\n    try: return echt(e, p)\n    except RuntimeError: return L()\ng.create_shape = cs"))
    b = seams.ifc_zu_glb(datei, tmp_path / "b.glb", _starte=starte)
    assert b["ohne_geometrie"]["IfcWall"] == 2, "Die Zählung im Bericht bleibt, wie sie war."
    assert b["fehlende_bauteile"] == {"IfcDoor": 1, "IfcWall": 1}


@mit_ifc
@pytest.mark.parametrize("stoere", [
    "def cs(e, p): raise MemoryError()\ng.create_shape = cs",
    "def cs(e, p): raise RuntimeError('std::bad_alloc')\ng.create_shape = cs",
    # Verschluckt: Das Bauteil kommt, aber ohne seine Öffnungen. Nur das Protokoll sagt es.
    "ifcopenshell.get_log = lambda: log() + '[Error] [2026-12-22 16:14:57] std::bad_alloc\\n'"],
    ids=["MemoryError", "bad_alloc", "verschluckt"])
def test_geht_beim_bilden_der_speicher_aus_scheitert_das_laden(tmp_path, stoere):
    starte, datei = _lauf(tmp_path, "IFC4", stoere=stoere)
    with pytest.raises(seams.SeamError, match="MemoryError"):
        seams.ifc_zu_glb(datei, tmp_path / "a.glb", _starte=starte)
    assert not (tmp_path / "a.glb").exists()
