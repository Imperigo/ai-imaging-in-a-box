"""A1629 «Bäume stehen auch bei Z oben»: dieselbe Geometrie bekommt mit Y und mit Z oben dasselbe Umfeld.

Bis A1617 blieb ein Bild mit Z oben ohne Bäume und Autos. Gefahren wird der Weg des Abholers
(``abholer.umfeld_vorbereiten``) und mit echtem Blender das Bild dazu (``seams.glb_zu_multipass``). Die Z-Datei ist von
Hand umgeschrieben, nicht mit der Umrechnung des geprüften Moduls. Alles ist synthetisch, auch Baum und Auto.
"""
from __future__ import annotations

import json
import math
import struct

import pytest
from test_a1648_textur_z import T, T_ZURUECK, _abweichung, _gleich, _lage, _mal, _quader
from test_multipass import ohne_blender
from test_umfeld import _speicher_fuellen

from aiimaging import abholer, seams, umfeld

STEIGUNG = 0.12                          # das Gelände am Hang steigt um 12 cm je Meter nach Osten
HAUS = ((0.0, 0.0), (10.0, 8.0))         # Grundriss in der Welt (x, y)
WUNSCH = {"kategorien": ["baeume", "buesche", "autos", "strasse"], "dichte": "viel", "seed": 3}
SICHT = {"auge": [-14.0, -26.0, 9.0], "blick_auf": [6.0, 4.0, 2.5]}


def _platte(steigung, mal=1):
    """Eine Geländeplatte 80 × 80 m, Y oben, mit den Ecken auf der geneigten Fläche."""
    ecken, normalen, dreiecke = _quader((-35 * mal, -0.5, -44 * mal), (45 * mal, 0, 36 * mal))
    return [[x, y + steigung * x, z] for x, y, z in ecken], normalen, dreiecke


def _winkel():
    """Ein Winkelbau 24 × 30 m mit 3 m tiefen Flügeln: Seine Box deckt den Hof zu, sein Grundriss nicht."""
    a, b = _quader((0, 0, -30), (3, 9, 0)), _quader((3, 0, -3), (24, 9, 0))
    return a[0] + b[0], a[1] + b[1], a[2] + [n + len(a[0]) for n in b[2]]


def _k(name, netz=None, lage=None, kinder=()):
    return {"name": name, "netz": netz, "lage": lage or _lage(), "kinder": kinder}


#: Je Fall Knoten mit Y oben. Das Haus steht in der Welt bei x 0..10, y 0..8, also z −8..0 in der Datei.
FAELLE = {
    "eben": lambda: [_k("Gelaende", _platte(0)), _k("Haus", _quader((0, 0, -8), (10, 6, 0)))],
    "hang": lambda: [_k("Gelaende", _platte(STEIGUNG)), _k("Haus", _quader((0, -1, -8), (10, 7, 0)))],
    "verschachtelt": lambda: [
        _k("Gelaende", _platte(0)),
        _k("Gruppe", None, _lage((10, 0, 0), um_y=180), [_k("Haus", _quader((0, 0, 0), (10, 6, 8))),
                                                       _k("Anbau", _quader((0, 0, 0), (4, 3, 5)),
                                                          _lage((-16, 0, 9), um_y=30))])],
    "strasse": lambda: [_k("Gelaende", _platte(0)), _k("Haus", _quader((0, 0, -8), (10, 6, 0))),
                        _k("Strasse Sued", _quader((-35, 0, 20), (45, 0.05, 27)))],
    "winkel": lambda: [_k("Gelaende", _platte(0, 4)), *(
        _k(f"{name} {n}", netz, _lage((x, 0, z)))
        for n, (x, z) in enumerate(((0, 0), (45, 0), (-60, -50), (30, -70)))
        for name, netz in (("Bau", _winkel()), ("Nebenbau", _quader((18, 0, -20), (24, 5, -14)))))],
    "situation": lambda: [_k("Gelaende", _platte(0)), *(
        _k(f"Bau {n}", _quader((0, 0, 0), (9, 5 + n, 7)), _lage((x, 0, z), um_y=w))
        for n, (x, z, w) in enumerate(((0, -8, 0), (22, -30, 15), (-25, -34, 40), (20, 10, 0), (-28, 12, -20))))],
}


def _datei(pfad, knoten, achse="Y"):
    """Mit Z sind Ecken, Normalen und jede Lage umgeschrieben, wie es ein Programm mit Z oben täte."""
    z = achse == "Z"
    daten, accessors, views, meshes, nodes = b"", [], [], [], []

    def um(p):
        return [p[0], -p[2], p[1]] if z else list(p)

    def lege(werte, form, art, **mehr):
        nonlocal daten
        roh = struct.pack(f"<{len(werte)}{form}", *werte)
        views.append({"buffer": 0, "byteOffset": len(daten), "byteLength": len(roh)})
        accessors.append({"bufferView": len(views) - 1, "componentType": {"f": 5126, "H": 5123}[form],
                          "count": len(werte) // {"VEC3": 3, "SCALAR": 1}[art], "type": art, **mehr})
        daten += roh + b"\0" * (-len(roh) % 4)
        return len(accessors) - 1

    def baue(k):
        m = _mal(_mal(T, k["lage"]), T_ZURUECK) if z else k["lage"]
        neu = {"name": k["name"], "matrix": [m[r][s] for s in range(4) for r in range(4)]}
        if k["netz"]:
            ecken, normalen, dreiecke = k["netz"]
            ecken, normalen = [um(p) for p in ecken], [um(p) for p in normalen]
            meshes.append({"primitives": [{"material": len(meshes), "attributes": {
                "POSITION": lege([c for p in ecken for c in p], "f", "VEC3",
                                 min=[float(min(p[i] for p in ecken)) for i in range(3)],
                                 max=[float(max(p[i] for p in ecken)) for i in range(3)]),
                "NORMAL": lege([c for p in normalen for c in p], "f", "VEC3")},
                "indices": lege(dreiecke, "H", "SCALAR")}]})
            neu["mesh"] = len(meshes) - 1
        nodes.append(neu)
        nr = len(nodes) - 1
        if k["kinder"]:
            neu["children"] = [baue(c) for c in k["kinder"]]
        return nr

    wurzeln = [baue(k) for k in knoten]
    text = json.dumps({"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": wurzeln}], "nodes": nodes,
                       "meshes": meshes, "materials": [{"name": f"Stoff {n}"} for n in range(len(meshes))],
                       "accessors": accessors, "bufferViews": views, "buffers": [{"byteLength": len(daten)}]}).encode()
    text += b" " * (-len(text) % 4)
    pfad.write_bytes(struct.pack("<III", 0x46546C67, 2, 28 + len(text) + len(daten)) + struct.pack("<I", len(text))
                     + b"JSON" + text + struct.pack("<I", len(daten)) + b"BIN\0" + daten)
    return pfad


@pytest.fixture(scope="module")
def umgebung(tmp_path_factory):
    """Der Zwischenspeicher mit einem gebauten Baum und Auto statt der geladenen; ins Netz geht nichts."""
    ort = tmp_path_factory.mktemp("speicher")
    modelle = [e["id"] for e in umfeld.ASSETS if e["art"] == "modell"]
    _speicher_fuellen(ort, modelle)
    for kennung in modelle:
        teil = (_quader((-0.5, 0, -1), (0.5, 1, 1)) if umfeld.asset(kennung)["kategorie"] == "autos"
                else _quader((-0.6, 0, -0.4), (0.6, 3, 0.4)))
        _datei(next(ort.glob(f"*/{kennung}")) / "a.glb", [_k("Stück", teil)])
    return {umfeld.ORDNER_ENV: str(ort)}


def _netz_zu(url):
    raise AssertionError(f"Die Probe lädt nichts: {url}")


@pytest.fixture
def vorbereitet(tmp_path, umgebung):
    """``vorbereitet(fall, achse, …)``: die Datei, das Ergebnis des Abholers und sein Plan."""
    def fahre(fall, achse, wunsch=WUNSCH, **mehr):
        ort = tmp_path / f"{fall}-{achse}"
        ort.mkdir()
        glb = _datei(ort / "m.glb", FAELLE[fall](), achse)
        aus = abholer.umfeld_vorbereiten(ort, {"umfeld": wunsch}, glb, hochachse=achse, oeffner=_netz_zu,
                                         umgebung=umgebung, **mehr)
        assert aus["datei"] is not None, aus["bericht"]["saetze"]
        return glb, aus, json.loads(aus["datei"].read_text(encoding="utf-8"))
    return fahre


# ------------------------------------------------------------------------------------- Satz 1: dasselbe Umfeld
@pytest.mark.parametrize("aufgaben", [(), ({"kuerzel": "eigen", **SICHT, "brennweite_mm": 35.0},)],
                         ids=["Auto-Kameras", "eigener Standpunkt"])
@pytest.mark.parametrize("fall", FAELLE)
def test_der_plan_ist_mit_z_derselbe_wie_mit_y(vorbereitet, fall, aufgaben):
    (_, y, plan_y), (_, z, plan_z) = (vorbereitet(fall, achse, aufgaben=aufgaben) for achse in "YZ")
    assert plan_y["plan"]["zaehlung"]["baeume"] > 0 and plan_y["plan"]["hoehe_aus"] == "dreiecke"
    assert _gerundet(plan_z) == _gerundet(plan_y)
    assert _gerundet(z["bericht"]) == _gerundet(y["bericht"])


def _gerundet(wert):
    """Auf einen Zehntelmillimeter: Die Ecken stehen in einfacher Genauigkeit in der Datei."""
    if isinstance(wert, float):
        return round(wert, 4) + 0.0
    if isinstance(wert, dict):
        return {k: _gerundet(v) for k, v in wert.items()}
    return [_gerundet(v) for v in wert] if isinstance(wert, list | tuple) else wert


@ohne_blender
@pytest.mark.parametrize("fall", FAELLE)
def test_das_bild_mit_umfeld_ist_mit_z_dasselbe(vorbereitet, tmp_path, fall):
    bilder = {}
    for achse in "YZ":
        glb, aus, _ = vorbereitet(fall, achse, aufgaben=[SICHT])
        bilder[achse] = seams.glb_zu_multipass(glb, tmp_path / achse, up_axis=achse, aufloesung=160, samples=8,
                                               umfeld_json=aus["datei"], **SICHT)
        gestellt = bilder[achse]["umfeld"]["gestellt"]
        assert gestellt["baeume"] > 0 and not bilder[achse]["umfeld"]["fehlend"]
    ohne = seams.glb_zu_multipass(glb, tmp_path / "ohne", up_axis="Z", aufloesung=160, samples=8, **SICHT)
    assert _abweichung(ohne, bilder["Z"], "beauty_png") > 0.02, "das Umfeld ist im Bild"
    assert bilder["Y"]["umfeld"] == bilder["Z"]["umfeld"]
    _gleich(bilder["Y"], bilder["Z"])


# ------------------------------------------------------------------------------------- Satz 2: auf dem Boden, nie im Haus
@pytest.mark.parametrize("fall", ["eben", "hang"])
def test_jedes_stueck_steht_auf_dem_boden_und_neben_dem_haus(vorbereitet, fall):
    """Die Höhe kommt hier aus der Formel des Hangs, nicht aus dem geprüften Modul."""
    _, _, satz = vorbereitet(fall, "Z")
    stuecke = satz["plan"]["platzierungen"]
    assert {"baeume", "autos"} <= {p["kategorie"] for p in stuecke}
    steigung = STEIGUNG if fall == "hang" else 0.0
    for p in stuecke:
        if -35 <= p["x"] <= 45 and -36 <= p["y"] <= 44:
            assert p["z"] == pytest.approx(steigung * p["x"], abs=0.05), p
        neben = math.hypot(max(HAUS[0][0] - p["x"], 0, p["x"] - HAUS[1][0]),
                           max(HAUS[0][1] - p["y"], 0, p["y"] - HAUS[1][1]))
        assert neben >= umfeld.ABSTAND_HAUS_M, p


# ------------------------------------------------------------------------------------- Satz 3: ohne Angabe
def test_ohne_angabe_gilt_y_und_eine_fremde_achse_wird_nicht_geraten(tmp_path):
    glb = _datei(tmp_path / "m.glb", FAELLE["hang"]())
    ohne, y = (umfeld.plane_fuer_glb(glb, wunsch=WUNSCH, **mehr) for mehr in ({}, {"up_axis": "Y"}))
    assert ohne == y and ohne["platzierungen"]
    aus = abholer.umfeld_vorbereiten(tmp_path, {"umfeld": WUNSCH}, glb, hochachse="X")
    assert aus["datei"] is None and any("nicht geplant" in s for s in aus["bericht"]["saetze"])
