"""A1705: Reste aus dem Gegenlesen von A1648 und A1654, alle mit echtem Blender.

Eine Kuppel bekam an der Spitze einen dunklen Fleck: Blender verliert eigene Normalen neben Dreiecken ohne Fläche, je
nach Lage und Fassung. Das traf Dateien mit Z oben, fremde mit Y oben, sobald eine Textur bestellt ist, und liegende
Kuppeln schon ohne Drehung. Solche Dreiecke liest der Läufer nicht mehr ein (A1777, mit 4.2 und 5.1 zu fahren).
Dazu zwei Lücken der Proben: die Höhe bei Landeskoordinaten und ein schräger Körper neben stehenden.
"""
from __future__ import annotations

import json
import math
import struct
import subprocess
from pathlib import Path

import pytest
from test_a1648_textur_z import SICHT, SZENEN, _abweichung, _bestellung, _datei, _gleich, _k, _lage, _quader
from test_a1654_textur_ifc import QUER, _fremd
from test_multipass import ohne_blender

from aiimaging import seams


#: Wohin die Spitze zeigt, in den Achsen der Datei mit Y oben, und von wo man sie sieht.
SPITZEN = {"stehend": (lambda p: p, [2, -9, 11]), "hängend": (lambda p: [p[0], -p[1], -p[2]], [2, -9, -11]),
           "Apsis nach Süden": (lambda p: [p[0], -p[2], p[1]], [2, -13, 5]),
           "Apsis nach Norden": (lambda p: [p[0], p[2], -p[1]], [2, 13, 5]),
           "Tonne nach Osten": (lambda p: [p[1], -p[0], p[2]], [13, -2, 5]),
           "Tonne nach Westen": (lambda p: [-p[1], p[0], p[2]], [-13, -2, 5])}


def _netz(pfad, achse, ecken, normalen, folge, *, felder=None, **knoten):
    """Eine glb mit einem Körper und eigenen Normalen, ohne Reihenfolge, wenn ``folge`` leer ist."""
    if achse == "Z":
        ecken, normalen = ([[p[0], -p[2], p[1]] for p in liste] for liste in (ecken, normalen))
    zahl = len(ecken)
    daten = b"".join(struct.pack("<3f", *p) for p in [*ecken, *normalen]) + struct.pack(f"<{len(folge)}H", *folge)
    js = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}],
          "nodes": [{"name": "Kuppel", "mesh": 0, **knoten}],
          "materials": [{"name": "Putz", "doubleSided": True}],
          "meshes": [{"primitives": [{"attributes": {"POSITION": 0, "NORMAL": 1}, "material": 0}]}],
          "accessors": [{"bufferView": 0, "componentType": 5126, "count": zahl, "type": "VEC3",
                         "min": [min(p[k] for p in ecken) for k in range(3)],
                         "max": [max(p[k] for p in ecken) for k in range(3)]},
                        {"bufferView": 1, "componentType": 5126, "count": zahl, "type": "VEC3"}],
          "bufferViews": [{"buffer": 0, "byteOffset": k * 12 * zahl, "byteLength": 12 * zahl} for k in (0, 1)],
          "buffers": [{"byteLength": len(daten)}]}
    if folge:
        js["meshes"][0]["primitives"][0]["indices"] = 2
        js["accessors"].append({"bufferView": 2, "componentType": 5123, "count": len(folge), "type": "SCALAR"})
        js["bufferViews"].append({"buffer": 0, "byteOffset": 24 * zahl, "byteLength": 2 * len(folge)})
    js["meshes"][0]["primitives"][0].update(felder or {})
    text = json.dumps(js).encode()
    text += b" " * (-len(text) % 4)
    pfad.write_bytes(struct.pack("<III", 0x46546C67, 2, 28 + len(text) + len(daten)) + struct.pack("<I", len(text))
                     + b"JSON" + text + struct.pack("<I", len(daten)) + b"BIN\0" + daten)
    return pfad


def _kuppel(pfad, achse, *, spitze="stehend", leere=True, einzeln=False, **knoten):
    """Eine Halbkugel mit glatten Normalen; an der Spitze haben die Dreiecke keine Fläche, mit ``leere=False`` fehlen
    sie. ``einzeln`` schreibt jedes Dreieck mit eigenen Punkten, ohne Reihenfolge."""
    ecken, normalen, folge, n = [], [], [], 12
    for i in range(n + 1):
        for j in range(2 * n + 1):
            hoch, rund = math.pi / 2 * i / n, math.pi * j / n
            normalen.append([math.sin(hoch) * math.cos(rund), math.cos(hoch), math.sin(hoch) * math.sin(rund)])
            ecken.append([4 * w for w in normalen[-1]])
    for i in range(n):
        for j in range(2 * n):
            a = i * (2 * n + 1) + j
            b = a + 2 * n + 1
            folge += [a, a + 1, b] if i or leere else []
            folge += [a + 1, b + 1, b]
    ecken, normalen = ([SPITZEN[spitze][0](p) for p in liste] for liste in (ecken, normalen))
    if einzeln:
        ecken, normalen, folge = [ecken[k] for k in folge], [normalen[k] for k in folge], []
    return _netz(pfad, achse, ecken, normalen, folge, **knoten)


def _wuerfel(groesse=1.0):
    """Zwei Quader mit harten Kanten, der zweite eine Sprosse von 1 mm auf 10 m; ``groesse`` 1000 heisst Millimeter."""
    ecken, normalen, folge = [], [], []
    for lo, hi in (((-3, 0, -2), (3, 4, 2)), ((4, 0, 3), (4.001, 10, 3.001))):
        e, n, d = _quader(lo, hi)
        folge += [len(ecken) + k for k in d]
        ecken += [[w * groesse for w in p] for p in e]
        normalen += [list(p) for p in n]
    return ecken, normalen, folge


@ohne_blender
def test_die_kuppel_hat_mit_z_keinen_dunklen_fleck_an_der_spitze(tmp_path):
    bilder = [seams.glb_zu_multipass(_kuppel(tmp_path / f"{a}.glb", a), tmp_path / a, up_axis=a, aufloesung=240,
                                     samples=16, material_id=False, auge=[2, -9, 11], blick_auf=[0, 0, 2.5])
              for a in "YZ"]
    assert _abweichung(*bilder, "beauty_png") == 0


@ohne_blender
def test_auch_mit_y_oben_und_textur_hat_die_kuppel_keinen_fleck(tmp_path):
    """Die Ecken haben Z oben, der Knoten stellt sie auf: So dreht A1654 das Netz mit, wenn eine Textur bestellt ist."""
    dateien = (_kuppel(tmp_path / "y.glb", "Y"), _kuppel(tmp_path / "knoten.glb", "Z", matrix=QUER))
    bilder = [seams.glb_zu_multipass(
        glb, tmp_path / glb.stem, up_axis="Y", aufloesung=240, samples=16, material_id=False, auge=[2, -9, 11],
        blick_auf=[0, 0, 2.5], materialien_json=_bestellung(tmp_path, "verputz-weiss-glatt")) for glb in dateien]
    assert [b["netze_gedreht"] for b in bilder] == [False, True]
    assert _abweichung(*bilder, "beauty_png") == 0


@ohne_blender
def test_ein_schraeger_koerper_neben_stehenden_aendert_nichts(tmp_path):
    """Ein Dach steht weder mit seiner Z- noch mit seiner Y-Achse senkrecht. Es zählt nicht als aufrechter Körper."""
    def szene():
        return [*SZENEN["einfach"](), _k("Dach", 2, _lage((5, 0, 9), um_x=60))]
    wahl = {"materialien_json": _bestellung(tmp_path, "backstein"), "aufloesung": 160, "samples": 8, **SICHT}
    y, fremd = (seams.glb_zu_multipass(glb, tmp_path / glb.stem, up_axis="Y", **wahl)
                for glb in (_datei(tmp_path / "y.glb", szene, "Y"), _fremd(tmp_path / "fremd.glb", szene)))
    assert fremd["netze_gedreht"] is True
    _gleich(y, fremd)


@ohne_blender
def test_mit_z_steht_ein_haus_in_landeskoordinaten_auf_seiner_hoehe(tmp_path):
    """Eine Drehung mit gerundetem Kosinus höbe oder senkte das Haus dort um Zentimeter."""
    glb = _datei(tmp_path / "m.glb", lambda: [_k("Haus", 0, _lage((2_600_000, 0, -1_200_000)))], "Z")
    b = seams.glb_zu_multipass(glb, tmp_path / "aus", up_axis="Z", aufloesung=48, samples=1, beauty=False)
    assert [b["bbox"][0][2], b["bbox"][1][2]] == pytest.approx([0, 6], abs=1e-3)


# ------------------------------------------------------------------------------------- A1777: Dreiecke ohne Fläche
def _leer(ecken, an=0):
    """Ein Dreieck ohne Fläche an der Kante: zwei verschiedene Punkte am selben Ort und ihr Nachbar."""
    return [an, next(k for k, p in enumerate(ecken) if k != an and p == ecken[an]), an + 1]


def _bild(pfad, achse, auge, **mehr):
    return seams.glb_zu_multipass(pfad, pfad.with_suffix(""), up_axis=achse, aufloesung=160, samples=8, auge=auge,
                                  blick_auf=[0, 0, 0], **mehr)


@ohne_blender
@pytest.mark.parametrize("achse", ["Y", "Z"])
@pytest.mark.parametrize("spitze", SPITZEN)
def test_die_spitze_ist_glatt_wohin_sie_auch_zeigt(tmp_path, spitze, achse):
    """Der Massstab ist dieselbe Kuppel ohne die Dreiecke, die man nicht sieht."""
    mit, ohne = (_bild(_kuppel(tmp_path / f"{leere}.glb", achse, spitze=spitze, leere=leere), achse,
                       SPITZEN[spitze][1]) for leere in (True, False))
    assert _abweichung(mit, ohne, "beauty_png") == 0
    assert mit["bbox"] == ohne["bbox"]


@ohne_blender
def test_auch_ohne_reihenfolge_der_punkte_ist_die_spitze_glatt(tmp_path):
    bilder = [_bild(_kuppel(tmp_path / f"{leere}.glb", "Z", leere=leere, einzeln=True), "Z", SPITZEN["stehend"][1])
              for leere in (True, False)]
    assert _abweichung(*bilder, "beauty_png") == 0


#: Liest eine glb wie der Läufer und nennt Dreiecke, Punkte und die Masse des Netzes.
ZAEHLE = """
import importlib.util, json, sys
import bpy
spec = importlib.util.spec_from_file_location("laeufer", sys.argv[-2])
laeufer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(laeufer)
for o in list(bpy.data.objects):
    bpy.data.objects.remove(o)
def kaputt(*_):
    raise ValueError("unerwartet")
if sys.argv[-3] == "kaputt":
    laeufer._ohne_leere_dreiecke = kaputt
laeufer._glb_laden(sys.argv[-1])
netz = next(o.data for o in bpy.data.objects if o.type == "MESH")
print("ZAHL", json.dumps([len(netz.polygons), [[round(f(v.co[k] for v in netz.vertices), 3) for k in range(3)]
                                               for f in (min, max)]]))
"""


def _gelesen(ort, glb, haken="ganz"):
    skript = ort / "zaehle.py"
    skript.write_text(ZAEHLE, encoding="utf-8")
    lauf = subprocess.run([seams.finde_blender(), "--background", "--python", str(skript), "--", haken,
                           str(Path(seams.__file__).parent / "runners" / "blender_depth_stage.py"), str(glb)],
                          capture_output=True, text=True, timeout=300)
    zeile = [z for z in lauf.stdout.splitlines() if z.startswith("ZAHL ")]
    assert zeile, lauf.stdout[-800:] + lauf.stderr[-800:]
    return json.loads(zeile[0][5:])


@ohne_blender
@pytest.mark.parametrize("groesse", [1, 1000, 0.001], ids=["Meter", "Millimeter", "Kilometer"])
def test_auch_die_schmalste_sprosse_wird_gelesen(tmp_path, groesse):
    """Eine Sprosse von 1 mm auf 10 m, in jeder Einheit; weg fällt nur das eine Dreieck, das keine Fläche hat."""
    ecken, normalen, folge = _wuerfel(groesse)
    ganz = _gelesen(tmp_path, _netz(tmp_path / "ganz.glb", "Y", ecken, normalen, folge))
    dazu = _gelesen(tmp_path, _netz(tmp_path / "dazu.glb", "Y", ecken, normalen, [*folge, *_leer(ecken)]))
    assert ganz[0] == dazu[0] == 24
    assert ganz[1] == dazu[1]


@ohne_blender
def test_ein_dreieck_das_zur_huellbox_zaehlt_bleibt(tmp_path):
    """Eine Linie als Dreieck, die über den Körper hinausreicht: Ohne sie wäre die Box kleiner."""
    ecken, normalen, folge = _wuerfel()
    weit = [*ecken, [0, 0, 0], [0, 25, 0], [0, 12, 0]], [*normalen, *[[0, 0, 1]] * 3], [*folge, 48, 49, 50]
    zahl, box = _gelesen(tmp_path, _netz(tmp_path / "weit.glb", "Y", *weit))
    assert zahl == 25 and box[1][2] == 25


@ohne_blender
@pytest.mark.parametrize("felder", [{"targets": [{"POSITION": 1}]},
                                    {"attributes": {"POSITION": 0, "NORMAL": 1, "JOINTS_0": 1, "WEIGHTS_0": 1}}],
                         ids=["Formziel", "Haut"])
def test_ein_stueck_das_sich_verformt_bleibt_wie_es_ist(tmp_path, felder):
    """Das Dreieck ohne Fläche kann dort noch aufgehen."""
    ecken, normalen, folge = _wuerfel()
    glb = _netz(tmp_path / "ziel.glb", "Y", ecken, normalen, [*folge, *_leer(ecken)], felder=felder)
    assert _gelesen(tmp_path, glb)[0] == 25


@ohne_blender
@pytest.mark.parametrize("haken, zahl", [("ganz", 24), ("kaputt", 25)])
def test_ohne_reihenfolge_faellt_nur_das_leere_weg_und_ein_fehler_kostet_kein_modell(tmp_path, haken, zahl):
    """Jedes Dreieck mit eigenen Punkten. Scheitert das Weglassen, liest Blender die Datei wie bisher."""
    ecken, normalen, folge = _wuerfel()
    folge = [*folge, *_leer(ecken)]
    glb = _netz(tmp_path / "einzeln.glb", "Y", [ecken[k] for k in folge], [normalen[k] for k in folge], [])
    assert _gelesen(tmp_path, glb, haken)[0] == zahl


@ohne_blender
@pytest.mark.parametrize("achse", ["Y", "Z"])
def test_harte_kanten_bleiben_hart(tmp_path, achse):
    """Ein Dreieck ohne Fläche an der Kante ändert die Schattierung daneben nicht."""
    ecken, normalen, folge = _wuerfel()
    bilder = [_bild(_netz(tmp_path / f"{len(dazu)}.glb", achse, ecken, normalen, [*folge, *dazu]), achse, [9, -12, 8])
              for dazu in ([], [*_leer(ecken), *_leer(ecken, 5)])]
    for bild in ("beauty_png", "depth_png"):
        assert _abweichung(*bilder, bild) == 0
