"""A1197 «Z oben fällt nicht durch»: eine gültige glb mit Z als Hochachse besteht die Hüllbox.

**Befund (Bestand M14, W06):** Eine gültige glb, deren Hochachse Z ist, fiel mit
«Konversion meldet status='ok', trägt aber keine brauchbare bbox (None)» durch den
Torwächter. Ursache: ``kette._bbox_aus_glb`` fing die Weigerung von
``glbbox.nach_welt`` für ``up_axis='Z'`` als ``GlbError`` ab und gab ``None`` weiter; der
Torwächter hatte mit seinem Urteil recht, nur lag es nicht am Modell.

Diese Probe führt dieselbe Geometrie zweimal durch denselben Weg
(``kette._fuehre_geometrie``): einmal als Datei mit Y oben, einmal als Datei mit Z oben.
Die Z-Datei wird **nicht** mit der Umrechnung des geprüften Moduls gebaut, sondern hier
von Hand (Achse vertauscht), sonst prüfte die Probe die Umrechnung gegen sich selbst.

Regel 3: alle Geometrie ist synthetisch: über ``tools/make_test_glb.py`` erzeugt, nur die
leere glb und die glb ohne Grenzen sind von Hand gebaut (aus derselben Quelle abgeleitet).
"""
from __future__ import annotations

import importlib.util
import struct
import sys
from pathlib import Path

import pytest

from aiimaging import glbbox, kette, torwaechter

WERKZEUG = Path(__file__).resolve().parents[1] / "tools" / "make_test_glb.py"

#: Gebaute Höhe der Szene: Haus 15 m über der Null, Geländeplatte 0,5 m darunter.
GEBAUTE_HOEHE_M = 15.5

#: Gelände 40 × 30 × 0,5 m und ein Haus 12 × 9 × 15 m darauf, in glTF-Koordinaten (Y oben).
#: Asymmetrisch mit Absicht: bei gleichen Kanten sähe eine vertauschte Achse zufällig
#: richtig aus.
SZENE_Y_OBEN = (
    ("Gelaendeplatte", (-14.0, -0.5, -12.0), (26.0, 0.0, 18.0)),
    ("Haus", (0.0, 0.0, 0.0), (12.0, 15.0, 9.0)),
)


def _z_oben(szene):
    """Dieselbe Geometrie, mit Z als Hochachse geschrieben: ``(x, y, z) → (x, −z, y)``.

    Von Hand hingeschrieben und nicht aus ``glbbox`` geholt: Y der Quelle wird zu Z der
    Datei, die Tiefe wird zu −Y.
    """
    return tuple(
        (name, (lo[0], -hi[2], lo[1]), (hi[0], -lo[2], hi[1])) for name, lo, hi in szene
    )


def _erzeuger():
    spez = importlib.util.spec_from_file_location("make_test_glb_a1197", WERKZEUG)
    modul = importlib.util.module_from_spec(spez)
    sys.modules[spez.name] = modul
    spez.loader.exec_module(modul)
    return modul


def _schreibe(pfad, szene):
    pfad.write_bytes(_erzeuger().baue_glb(szene))
    return pfad


def _geometrieknoten(graph):
    for knoten in graph.knoten.values() if hasattr(graph, "knoten") else graph:
        if getattr(knoten, "art", None) == kette.ART_GEOMETRIE:
            return knoten
    raise AssertionError("kein Geometrieknoten im Graphen")


def _durch_die_kette(pfad, up_axis, out_dir):
    graph = kette.baue_kette(glb_path=str(pfad), up_axis=up_axis, prompt="ein Haus am Hang")
    return kette._fuehre_geometrie(
        knoten=_geometrieknoten(graph), eingaben=[], out_dir=out_dir)


def _hoehe(box):
    return box[1][2] - box[0][2]


# --------------------------------------------------------------------------------------
# Satz 1 · Z oben: der Weg meldet eine Box, ihre Höhe ist die gebaute Höhe
# --------------------------------------------------------------------------------------

def test_z_oben_traegt_eine_box_mit_der_gebauten_hoehe(tmp_path):
    glb = _schreibe(tmp_path / "z_oben.glb", _z_oben(SZENE_Y_OBEN))

    aus = _durch_die_kette(glb, "Z", tmp_path)

    assert aus["status"] == kette.STATUS_OK, aus.get("error")
    assert aus["bbox"] is not None, "Z oben darf nicht als «keine brauchbare bbox» enden"
    assert aus["torwaechter"]["entscheidung"] == torwaechter.ENTSCHEIDUNG_ANNEHMEN
    assert _hoehe(aus["bbox"]) == pytest.approx(GEBAUTE_HOEHE_M, abs=0.01)
    # Die Kanten stehen auf der richtigen Achse: Welt X = Datei X, Welt Y = Datei Y.
    assert aus["bbox"][1][0] - aus["bbox"][0][0] == pytest.approx(40.0, abs=0.01)
    assert aus["bbox"][1][1] - aus["bbox"][0][1] == pytest.approx(30.0, abs=0.01)


# --------------------------------------------------------------------------------------
# Satz 2 · Dieselbe Geometrie als Y oben: gleiche Box, gleiche Höhe
# --------------------------------------------------------------------------------------

def test_y_oben_und_z_oben_geben_dieselbe_box(tmp_path):
    glb_y = _schreibe(tmp_path / "y_oben.glb", SZENE_Y_OBEN)
    glb_z = _schreibe(tmp_path / "z_oben.glb", _z_oben(SZENE_Y_OBEN))

    aus_y = _durch_die_kette(glb_y, "Y", tmp_path)
    aus_z = _durch_die_kette(glb_z, "Z", tmp_path)

    assert aus_y["status"] == kette.STATUS_OK, aus_y.get("error")
    assert aus_z["status"] == kette.STATUS_OK, aus_z.get("error")
    assert _hoehe(aus_y["bbox"]) == pytest.approx(GEBAUTE_HOEHE_M, abs=0.01)
    assert _hoehe(aus_z["bbox"]) == pytest.approx(_hoehe(aus_y["bbox"]), abs=0.01)
    for box_y, box_z in zip(aus_y["bbox"], aus_z["bbox"]):
        assert box_z == pytest.approx(box_y, abs=0.01)


def test_die_kleine_schreibweise_z_gilt_wie_das_grosse(tmp_path):
    """``contracts.normalize_up_axis`` ist tolerant; die Box darf es auch sein."""
    glb = _schreibe(tmp_path / "z_oben.glb", _z_oben(SZENE_Y_OBEN))
    box = glbbox.szenenbox(glb, up_axis=" z ")
    assert _hoehe(box) == pytest.approx(GEBAUTE_HOEHE_M, abs=0.01)


# --------------------------------------------------------------------------------------
# Satz 3 · Der Torwächter bleibt scharf
# --------------------------------------------------------------------------------------

def test_status_ok_ohne_jede_geometrie_faellt_weiter_durch():
    urteil = torwaechter.torwaechter({"status": "ok", "bbox": None})
    assert urteil["entscheidung"] != torwaechter.ENTSCHEIDUNG_ANNEHMEN
    assert "keine brauchbare bbox" in urteil["begruendung"]


def test_eine_glb_ohne_jeden_mesh_knoten_wird_mit_z_oben_abgelehnt(tmp_path):
    """Eine leere Szene hat keine Ausdehnung — auch mit Z oben wird nichts erfunden."""
    leer = tmp_path / "leer.glb"
    leer.write_bytes(_leere_glb())

    aus = _durch_die_kette(leer, "Z", tmp_path)

    assert aus["status"] == kette.STATUS_ABGELEHNT
    assert aus["bbox"] is None
    assert "bbox" in aus["error"]


def test_eine_unlesbare_glb_wird_mit_z_oben_abgelehnt(tmp_path):
    kaputt = tmp_path / "kaputt.glb"
    kaputt.write_bytes(b"das ist keine glb")

    aus = _durch_die_kette(kaputt, "Z", tmp_path)

    assert aus["status"] == kette.STATUS_ABGELEHNT
    assert aus["bbox"] is None


def test_eine_unbekannte_achse_bleibt_ein_fehler_und_wird_nicht_geraten(tmp_path):
    """Nur Y und Z sind Hochachsen; ein X oder Unsinn bekommt keine Box."""
    glb = _schreibe(tmp_path / "y_oben.glb", SZENE_Y_OBEN)
    with pytest.raises(glbbox.GlbError):
        glbbox.szenenbox(glb, up_axis="X")


def _leere_glb() -> bytes:
    """Eine gültige glb ohne einen Mesh-Knoten (nur der JSON-Block)."""
    import json

    js = json.dumps({"asset": {"version": "2.0"}, "scenes": [{"nodes": []}],
                     "scene": 0, "nodes": []}).encode("utf-8")
    js += b" " * (-len(js) % 4)
    return (struct.pack("<4sII", b"glTF", 2, 12 + 8 + len(js))
            + struct.pack("<II", len(js), 0x4E4F534A) + js)


def _ohne_grenzen(glb: bytes) -> bytes:
    """Dieselbe glb, aber die Accessoren tragen kein ``min``/``max`` mehr (von Hand gekappt)."""
    import json

    laenge_json, art = struct.unpack_from("<II", glb, 12)
    assert art == 0x4E4F534A
    js = json.loads(glb[20:20 + laenge_json].decode("utf-8"))
    for accessor in js["accessors"]:
        accessor.pop("min", None)
        accessor.pop("max", None)
    neu_json = json.dumps(js).encode("utf-8")
    neu_json += b" " * (-len(neu_json) % 4)
    rest = glb[20 + laenge_json:]
    return (struct.pack("<4sII", b"glTF", 2, 12 + 8 + len(neu_json) + len(rest))
            + struct.pack("<II", len(neu_json), 0x4E4F534A) + neu_json + rest)


def test_ein_mesh_ohne_min_max_wird_abgelehnt_und_nie_aus_dem_rest_geraten(tmp_path):
    """F16, Prüfung «Mesh ohne min/max» in ``glbbox.szenenbox``: kein Raten, keine Teilbox.

    Ohne die Prüfung bekäme eine Datei, deren Mesh keine Grenzen trägt, still eine zu
    kleine Box und bestünde den Torwächter. Beide Hochachsen, und der Weg durch die Kette
    endet als abgelehnt mit ``bbox`` ``None``.
    """
    kaputt = tmp_path / "ohne_grenzen.glb"
    kaputt.write_bytes(_ohne_grenzen(_erzeuger().baue_glb(_z_oben(SZENE_Y_OBEN))))

    for achse in ("Z", "Y"):
        with pytest.raises(glbbox.GlbError, match="min/max"):
            glbbox.szenenbox(kaputt, up_axis=achse)

    aus = _durch_die_kette(kaputt, "Z", tmp_path)
    assert aus["status"] == kette.STATUS_ABGELEHNT
    assert aus["bbox"] is None
