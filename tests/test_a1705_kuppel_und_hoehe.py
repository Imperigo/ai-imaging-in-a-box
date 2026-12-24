"""A1705: Reste aus dem Gegenlesen von A1648 und A1654, alle mit echtem Blender.

Eine Kuppel bekam an der Spitze einen dunklen Fleck: Blender dreht eigene Normalen an Dreiecken ohne Fläche falsch mit.
Das traf Dateien mit Z oben und, sobald eine Textur bestellt ist, auch fremde mit Y oben, die ihre Körper im Knoten
aufstellen. Dazu zwei Lücken der Proben: die Höhe bei Landeskoordinaten und ein schräger Körper neben stehenden.
"""
from __future__ import annotations

import json
import math
import struct

import pytest
from test_a1648_textur_z import SICHT, SZENEN, _abweichung, _bestellung, _datei, _gleich, _k, _lage
from test_a1654_textur_ifc import QUER, _fremd
from test_multipass import ohne_blender

from aiimaging import seams


def _kuppel(pfad, achse, **knoten):
    """Eine Halbkugel mit glatten Normalen; an der Spitze haben die Dreiecke keine Fläche."""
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
            folge += [a, a + 1, b, a + 1, b + 1, b]
    if achse == "Z":
        ecken, normalen = ([[p[0], -p[2], p[1]] for p in liste] for liste in (ecken, normalen))
    zahl = len(ecken)
    daten = b"".join(struct.pack("<3f", *p) for p in ecken + normalen) + struct.pack(f"<{len(folge)}H", *folge)
    js = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}],
          "nodes": [{"name": "Kuppel", "mesh": 0, **knoten}],
          "materials": [{"name": "Putz"}],
          "meshes": [{"primitives": [{"attributes": {"POSITION": 0, "NORMAL": 1}, "indices": 2,
                                     "material": 0}]}],
          "accessors": [{"bufferView": 0, "componentType": 5126, "count": zahl, "type": "VEC3",
                         "min": [min(p[k] for p in ecken) for k in range(3)],
                         "max": [max(p[k] for p in ecken) for k in range(3)]},
                        {"bufferView": 1, "componentType": 5126, "count": zahl, "type": "VEC3"},
                        {"bufferView": 2, "componentType": 5123, "count": len(folge), "type": "SCALAR"}],
          "bufferViews": [{"buffer": 0, "byteOffset": k * 12 * zahl, "byteLength": 12 * zahl} for k in (0, 1)]
          + [{"buffer": 0, "byteOffset": 24 * zahl, "byteLength": 2 * len(folge)}],
          "buffers": [{"byteLength": len(daten)}]}
    text = json.dumps(js).encode()
    text += b" " * (-len(text) % 4)
    pfad.write_bytes(struct.pack("<III", 0x46546C67, 2, 28 + len(text) + len(daten)) + struct.pack("<I", len(text))
                     + b"JSON" + text + struct.pack("<I", len(daten)) + b"BIN\0" + daten)
    return pfad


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
