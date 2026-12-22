"""A1397 «Rahmen um das Haus»: Auch bei Z oben rahmt die Kamera das Haus und nicht das Gelände.

Gefahren wird der Weg der Kette ohne eigenen Standpunkt: Geometrie, dann Multipass mit echtem Blender. Gezählt wird
im Kennfarbenbild, wie viel des Bildes das Haus füllt. Ohne Blender bleiben die Proben zur Box.
"""
from __future__ import annotations

import json
import struct

import pytest
from test_a1197_z_oben import _erzeuger, _z_oben
from test_multipass import ohne_blender

from aiimaging import abholer, glbbox, kette
from aiimaging.bildlesen import lies_png_farben

HAUS = ("Haus", (0.0, 0.0, 0.0), (12.0, 15.0, 9.0))
MIT_GELAENDE = (("Gelaende", (-14.0, -0.5, -12.0), (26.0, 0.0, 18.0)), HAUS)
#: Der Name verrät das Gelände nicht, nur die Form: gross, flach, zuunterst.
OHNE_NAMEN = (("Koerper 7", (-60.0, -0.5, -60.0), (70.0, 0.0, 70.0)), HAUS)
NUR_HAUS = (("Anbau", (12.0, 0.0, 0.0), (16.0, 4.0, 9.0)), HAUS)
NUR_GELAENDE = (("Gelaende A", (-14.0, -0.5, -12.0), (26.0, 0.0, 18.0)),
                ("Gelaende B", (26.0, -0.5, -12.0), (40.0, 0.0, 18.0)))
#: Lang und flach: Hier zeigt die Kamera einen Ausschnitt, wenn sie weiss, dass die Szene das Bauwerk ist.
HALLE = (("Halle", (0.0, 0.0, 0.0), (90.0, 5.0, 14.0)), ("Vordach", (90.0, 0.0, 0.0), (93.0, 4.0, 14.0)))


def _schreibe(pfad, szene, achse="Y", gruppe=False):
    """Zwei Körper, der erste aus «Boden», der zweite aus «Wand»; auf Wunsch zusammen in einer Gruppe."""
    roh = _erzeuger().baue_glb(szene if achse == "Y" else _z_oben(szene), materialien=["Boden", "Wand"])
    if gruppe:
        n = struct.unpack("<I", roh[12:16])[0]
        js, rest = json.loads(roh[20:20 + n]), roh[20 + n:]
        js["nodes"].append({"name": "Gruppe", "children": [0, 1]})
        js["scenes"][0]["nodes"] = [2]
        text = json.dumps(js).encode()
        text += b" " * (-len(text) % 4)
        roh = (struct.pack("<III", 0x46546C67, 2, 20 + len(text) + len(rest)) + struct.pack("<I", len(text)) + b"JSON"
               + text + rest)
    pfad.write_bytes(roh)
    return pfad


def _durch_die_kette(glb, achse, richtung, ort):
    """Die zwei Stufen, die das Bild bestimmen, mit den Knoten, die die Kette selbst baut."""
    graph = kette.baue_kette(glb_path=str(glb), up_axis=achse, kamera=richtung, prompt="ein Haus", aufloesung=160,
                             samples=1)
    knoten = {k.art: k for k in graph.knoten.values()}
    geometrie = kette._fuehre_geometrie(knoten=knoten[kette.ART_GEOMETRIE], eingaben=[], out_dir=ort)
    bericht = kette._fuehre_multipass(knoten=knoten[kette.ART_MULTIPASS], eingaben=[geometrie], out_dir=ort)
    assert bericht["status"] == "ok", bericht.get("error")
    return bericht


def _anteil_haus(bericht):
    """Wie viel des Bildes das Haus füllt, in Prozent."""
    wand = {tuple(e["farbe_srgb_8bit"]) for e in bericht["material_id_tabelle"] if e["name"].startswith("Wand")}
    punkte = lies_png_farben(bericht["material_id_png"])[0]
    assert wand, bericht["material_id_tabelle"]
    return 100 * sum(tuple(p) in wand for p in punkte) / len(punkte)


# ------------------------------------------------------------------------------------- Satz 1
@pytest.fixture(scope="module")
def bezug(tmp_path_factory):
    """Dasselbe Haus mit Y oben, je Richtung einmal gerechnet."""
    fertig = {}

    def fuer(richtung):
        if richtung not in fertig:
            ort = tmp_path_factory.mktemp("bezug")
            fertig[richtung] = _durch_die_kette(_schreibe(ort / "m.glb", MIT_GELAENDE), "Y", richtung, ort / "aus")
        return fertig[richtung]
    return fuer


@ohne_blender
@pytest.mark.parametrize("gruppe", [False, True], ids=["flach", "gruppe"])
@pytest.mark.parametrize("richtung", ["s", "n", "e", "w"])
def test_das_haus_fuellt_bei_z_oben_gleich_viel_bild(bezug, tmp_path, richtung, gruppe):
    y = bezug(richtung)
    z = _durch_die_kette(_schreibe(tmp_path / "m.glb", MIT_GELAENDE, "Z", gruppe), "Z", richtung, tmp_path / "aus")
    assert y["rahmung"]["nach"] == z["rahmung"]["nach"] == "bauwerk", z["rahmung"]
    assert _anteil_haus(y) > 15, "bei Y oben steht das Haus gross im Bild"
    assert abs(_anteil_haus(y) - _anteil_haus(z)) <= 1, (_anteil_haus(y), _anteil_haus(z))
    assert z["kamera"]["auge"] == pytest.approx(y["kamera"]["auge"], abs=0.01)


@pytest.mark.parametrize("gruppe", [False, True], ids=["flach", "gruppe"])
@pytest.mark.parametrize("szene", [MIT_GELAENDE, OHNE_NAMEN], ids=["name", "form"])
def test_die_box_ist_bei_z_oben_dieselbe(tmp_path, szene, gruppe):
    y = glbbox.rahmungsbox(_schreibe(tmp_path / "y.glb", szene), up_axis="Y")
    z = glbbox.rahmungsbox(_schreibe(tmp_path / "z.glb", szene, "Z", gruppe), up_axis="z")
    assert y["box"] is not None and z["box"] is not None, (y, z)
    assert [w for p in z["box"] for w in p] == pytest.approx([w for p in y["box"] for w in p], abs=1e-6)
    assert (z["nach"], z["grund"]) == (y["nach"], y["grund"])
    wie = glbbox.grundrissbox(tmp_path / "z.glb", up_axis="Z")["entschieden_durch"]
    assert wie == ("name" if szene is MIT_GELAENDE else "form"), "beide Wege zum Gelände sind geprüft"


# ------------------------------------------------------------------------------------- Satz 2
def test_ohne_gelaende_bleibt_es_bei_z_oben_beim_bisherigen_ausschnitt(tmp_path):
    """Der Abholer zeigt lange, flache Bauten bei Y oben als Ausschnitt. Bei Z oben tat er es nie; das bleibt so."""
    y, z = _schreibe(tmp_path / "y.glb", HALLE), _schreibe(tmp_path / "z.glb", HALLE, "Z")
    for glb, achse in ((y, "Y"), (z, "Z")):
        aus = glbbox.rahmungsbox(glb, up_axis=achse)
        assert aus["box"] is None and aus["nach"] == "szene"
    assert abholer._ausschnitt_ohne_box(None, y, "Y", "s") is True
    assert abholer._ausschnitt_ohne_box(None, z, "Z", "s") is False


# ------------------------------------------------------------------------------------- Satz 3
@pytest.mark.parametrize("szene", [NUR_HAUS, NUR_GELAENDE], ids=["kein Gelände", "nur Gelände"])
def test_was_sich_nicht_trennen_laesst_rahmt_die_szene_mit_demselben_hinweis(tmp_path, szene):
    y = glbbox.rahmungsbox(_schreibe(tmp_path / "y.glb", szene), up_axis="Y")
    z = glbbox.rahmungsbox(_schreibe(tmp_path / "z.glb", szene, "Z"), up_axis="Z")
    assert z["box"] is None and z["nach"] == "szene"
    assert z["grund"] == y["grund"] and "nicht lesbar" not in z["grund"]


@pytest.mark.parametrize("achse", ["X", "", "Z_UP", "quer"])
def test_eine_unbekannte_achse_wird_nicht_geraten(tmp_path, achse):
    aus = glbbox.rahmungsbox(_schreibe(tmp_path / "m.glb", MIT_GELAENDE), up_axis=achse)
    assert aus["box"] is None and aus["nach"] == "szene" and str(tmp_path) not in aus["grund"]
