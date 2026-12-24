"""A1805: der Bauteilpass über die Prozessgrenze zu Blender, und der ganze Weg bis zum Urteil."""
from __future__ import annotations

import ast
import json
import struct
from pathlib import Path

import pytest

from aiimaging import bauteilsuche as suche
from aiimaging import bildlesen, seams

RUNNER = seams.BLENDER_RUNNER.read_text(encoding="utf-8")


def _blender_fehlt() -> bool:
    try:
        return not Path(seams.finde_blender()).exists()
    except seams.SeamError:
        return True


#: name, Material, kleinste und grösste Ecke in Metern (glTF: y nach oben, Süden ist +z)
KISTEN = (
    ("Gelaende", 0, (-20, -0.2, -20), (20, 0, 20)), ("Wand_Block", 1, (-5, 0, -4), (5, 3, 4)),
    ("Dach_Platte", 1, (-5.4, 3, -4.4), (5.4, 3.3, 4.4)), ("Fenster_Sued_1", 2, (-3.5, 1, 3.95), (-1.5, 2.2, 4.05)),
    ("Vordach", 1, (0.5, 2.3, 4), (4, 2.45, 6)), ("Stuetze_Ost", 1, (3.7, 0, 5.7), (3.9, 2.3, 5.9)),
)


def _glb(ziel: Path) -> Path:
    daten, puffer, zugriff, netze = b"", [], [], []
    for name, stoff, (x0, y0, z0), (x1, y1, z1) in KISTEN:
        e = [(x, y, z) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)]
        seiten = ((0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3))
        punkte = b"".join(struct.pack("<3f", *e[i]) for s in seiten for i in s)
        index = b"".join(struct.pack("<6H", *(4 * n + i for i in (0, 1, 2, 0, 2, 3))) for n in range(6))
        for stueck, art in ((punkte, 34962), (index, 34963)):
            puffer.append({"buffer": 0, "byteOffset": len(daten), "byteLength": len(stueck), "target": art})
            daten += stueck
        n = len(zugriff)
        zugriff += [{"bufferView": n, "componentType": 5126, "count": 24, "type": "VEC3", "min": [x0, y0, z0],
                     "max": [x1, y1, z1]}, {"bufferView": n + 1, "componentType": 5123, "count": 36, "type": "SCALAR"}]
        netze.append({"name": name, "primitives": [{"attributes": {"POSITION": n}, "indices": n + 1,
                                                    "material": stoff}]})
    stoffe = [{"name": n, "doubleSided": True, "pbrMetallicRoughness": {"baseColorFactor": f, "metallicFactor": 0}}
              for n, f in (("Wiese", [.2, .4, .1, 1]), ("Putz", [.7, .7, .65, 1]), ("Glas", [.05, .1, .15, 1]))]
    kopf = json.dumps({"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": list(range(len(netze)))}],
                       "nodes": [{"name": m["name"], "mesh": i} for i, m in enumerate(netze)], "meshes": netze,
                       "materials": stoffe, "accessors": zugriff, "bufferViews": puffer,
                       "buffers": [{"byteLength": len(daten)}]}).encode()
    kopf += b" " * (-len(kopf) % 4)
    ziel.write_bytes(b"glTF" + struct.pack("<II", 2, 28 + len(kopf) + len(daten)) + struct.pack("<I", len(kopf))
                     + b"JSON" + kopf + struct.pack("<I", len(daten)) + b"BIN\0" + daten)
    return ziel


@pytest.mark.skipif(_blender_fehlt(), reason="Blender nicht vorhanden")
def test_der_bauteilpass_trennt_gleiche_stoffe_und_der_grundrender_besteht(tmp_path):
    bericht = seams.glb_zu_multipass(_glb(tmp_path / "haus.glb"), tmp_path / "lauf", up_axis="Y", aufloesung=480,
                                     hoehe=300, samples=8, auge=(9.0, -15.0, 1.7), blick_auf=(0.3, -3.0, 1.7),
                                     brennweite=35.0, _starte=suche.starte_mit_bauteilen())
    assert bericht["bauteil_grund"] is None
    tabelle = {e["kennung"]: e for e in bericht["bauteil_tabelle"]}
    assert {k: e["art"] for k, e in tabelle.items()} == {
        "Gelaende": "Umgebung", "Wand_Block": "Volumen", "Dach_Platte": "Dachkante", "Fenster_Sued_1": "Öffnung",
        "Vordach": "Vordach", "Stuetze_Ost": "Stütze"}
    assert tabelle["Dach_Platte"]["dach"]["form"] == "Flachdach" and "Süd" in tabelle["Fenster_Sued_1"]["lage"]
    farben, breite, hoehe = bildlesen.lies_png_farben(bericht["bauteil_id_png"])
    assert (breite, hoehe) == (480, 300)
    # Wand, Dach, Vordach und Stütze tragen denselben Putz und sind doch einzeln da; nichts ist gemischt.
    assert set(farben) - {(0, 0, 0)} == {tuple(e["farbe_srgb_8bit"]) for e in tabelle.values()}
    e = suche.suche(bericht["beauty_png"], bericht)
    assert e["gemessen"] and e["bestanden"] is True, [b for b in e["bauteile"] if b["befund"] != "gefunden"]
    gefunden = {b["kennung"] for b in e["bauteile"] if b["befund"] == "gefunden"}
    assert {"Fenster_Sued_1", "Dach_Platte"} <= gefunden


def _funktion(baum, name):
    return next(f for f in ast.walk(baum) if isinstance(f, ast.FunctionDef) and f.name == name)


def test_der_bauteilpass_ist_genau_ein_renderaufruf_und_laeuft_nur_auf_bestellung():
    baum = ast.parse(RUNNER)
    pass_ = _funktion(baum, "_bauteilpass_schreiben")
    aufrufe = [k for k in ast.walk(pass_) if isinstance(k, ast.Call) and ast.unparse(k.func) == "bpy.ops.render.render"]
    assert len(aufrufe) == 1
    assert RUNNER.count("_bauteilpass_schreiben(") == 2, "eine Bestimmung, ein Aufruf"
    # Das Linienbild (A1802) lässt EXR als Bildformat stehen; der Pass setzt seines selbst.
    assert "bildart.file_format, bildart.color_mode, bildart.color_depth = ('PNG', 'RGB', '8')" in ast.unparse(pass_)
    weichen = [k for k in ast.walk(baum) if isinstance(k, ast.If)
               and "_bauteilpass_schreiben(" in "".join(ast.unparse(z) for z in k.body)]
    assert [ast.unparse(k.test) for k in weichen] == ["a.bauteile and (not a.ohne_material_id)"]


def test_die_bestellung_geht_nur_an_den_tiefenrunner():
    gesehen = []
    starten = suche.starte_mit_bauteilen(lambda cmd, frist: gesehen.append(cmd))
    starten(["blender", str(seams.BLENDER_RUNNER)], 5)
    starten(["blender", "anderer.py"], 5)
    assert gesehen == [["blender", str(seams.BLENDER_RUNNER), "--bauteile"], ["blender", "anderer.py"]]


@pytest.mark.skipif(_blender_fehlt(), reason="Blender nicht vorhanden")
def test_ohne_bestellung_gibt_es_keinen_bauteilpass_und_kein_urteil(tmp_path):
    bericht = seams.glb_zu_multipass(_glb(tmp_path / "haus.glb"), tmp_path / "lauf", up_axis="Y", aufloesung=160,
                                     hoehe=100, samples=1, auge=(9.0, -15.0, 1.7), blick_auf=(0.3, -3.0, 1.7),
                                     brennweite=35.0)
    assert bericht["bauteil_id_png"] is None and not (tmp_path / "lauf" / "bauteil_id.png").exists()
    e = suche.suche(bericht["beauty_png"], bericht)
    assert e["gemessen"] is False and e["bestanden"] is None and "bestellt" in e["grund"]


def test_ein_gescheiterter_bauteilpass_bricht_den_lauf_nicht_ab():
    pass_ = _funktion(ast.parse(RUNNER), "_bauteilpass_schreiben")
    versuch = next(k for k in pass_.body if isinstance(k, ast.Try))
    assert [ast.unparse(h.type) for h in versuch.handlers] == ["Exception"]
    assert "'bauteil_grund': f" in ast.unparse(versuch.handlers[0])
