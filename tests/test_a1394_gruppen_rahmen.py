"""A1394 «Haus füllt das Bild»: Modelle mit Z oben und Gruppen werden wie jedes andere gerahmt.

Der Blender-Schritt dreht die obersten Objekte einer Datei mit Z oben. Die Lage der Körper darunter rechnet Blender
erst beim nächsten Auswerten nach; bis dahin mass der Schritt die Hüllbox vor dem Drehen, und die Kamera rahmte
danach. Gefahren wird der Weg des Produkts, ``seams.glb_zu_multipass`` mit echtem Blender; ohne Blender wird nur
der Quelltext geprüft.
"""
from __future__ import annotations

import ast
import json
import math
import struct

import pytest
from test_a1197_z_oben import SZENE_Y_OBEN, _schreibe, _z_oben
from test_multipass import ohne_blender

from aiimaging import arbeitsgang, importeur, seams
from aiimaging.bildlesen import lies_png_luminanz

HAUS_3DM = "haus_mm.3dm"
STUFE = 1 / 255   # weniger als eine sichtbare Graustufe
EIGENER = {"auge": [40.0, -45.0, 6.0], "blick_auf": [6.0, -4.5, 5.0]}


# ------------------------------------------------------------------------------ Dieselbe Form, anders verschachtelt
def _mal(a, b):
    return [[sum(a[i][k] * b[k][j] for k in range(4)) for j in range(4)] for i in range(4)]


def _schieben(x, y, z):
    return [[1, 0, 0, x], [0, 1, 0, y], [0, 0, 1, z], [0, 0, 0, 1]]


def _drehen(grad):
    c, s = math.cos(math.radians(grad)), math.sin(math.radians(grad))
    return [[c, -s, 0, 0], [s, c, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]]


def _knoten(name, kinder, matrix=None):
    k = {"name": name, "children": kinder}
    return k if matrix is None else {**k, "matrix": [matrix[z][s] for s in range(4) for z in range(4)]}


def _flach(js):
    pass


def _gruppe(js):
    js["nodes"].append(_knoten("Gruppe", [0, 1]))
    js["scenes"][0]["nodes"] = [2]


def _haus_im_block(js):
    """Das Gelände liegt frei, nur das Haus steckt in einer Gruppe."""
    js["nodes"].append(_knoten("Block", [1]))
    js["scenes"][0]["nodes"] = [0, 2]


def _verschachtelt(js):
    """Drei Ebenen, verschoben und gedreht; die innerste hebt beides auf. Das Haus steht, wo es immer steht."""
    js["nodes"] += [_knoten("innen", [0, 1], _mal(_drehen(-30), _schieben(-100, -50, -3))),
                    _knoten("mitte", [2], _drehen(30)), _knoten("aussen", [3], _schieben(100, 50, 3))]
    # aussen · mitte · innen = Schieben · Drehen(30) · Drehen(-30) · Zurückschieben = nichts
    js["scenes"][0]["nodes"] = [4]


def _koerper_unter_koerper(js):
    js["nodes"][0]["children"] = [1]
    js["scenes"][0]["nodes"] = [0]


BAEUME = {"flach": _flach, "gruppe": _gruppe, "haus_im_block": _haus_im_block, "verschachtelt": _verschachtelt,
          "koerper_unter_koerper": _koerper_unter_koerper}


def _datei(pfad, achse, baum):
    _schreibe(pfad, SZENE_Y_OBEN if achse == "Y" else _z_oben(SZENE_Y_OBEN))
    roh = pfad.read_bytes()
    n = struct.unpack("<I", roh[12:16])[0]
    js, rest = json.loads(roh[20:20 + n]), roh[20 + n:]
    BAEUME[baum](js)
    text = json.dumps(js).encode()
    text += b" " * (-len(text) % 4)
    pfad.write_bytes(struct.pack("<III", 0x46546C67, 2, 20 + len(text) + len(rest))
                     + struct.pack("<I", len(text)) + b"JSON" + text + rest)
    return pfad


def _verschieden(a, b):
    """Der Anteil der Bildpunkte, die sich sichtbar unterscheiden."""
    bild_a, bild_b = (lies_png_luminanz(x["depth_png"])[0] for x in (a, b))
    return sum(abs(x - y) >= STUFE for x, y in zip(bild_a, bild_b, strict=True)) / len(bild_a)


@pytest.fixture(scope="module")
def lauf(tmp_path_factory):
    """``lauf(achse, baum, **kamera)``: ein Lauf durch Blender, je Fall nur einmal."""
    fertig = {}

    def fahre(achse, baum, **kamera):
        schluessel = (achse, baum, repr(sorted(kamera.items())))
        if schluessel not in fertig:
            ort = tmp_path_factory.mktemp("lauf")
            fertig[schluessel] = seams.glb_zu_multipass(_datei(ort / "m.glb", achse, baum), ort / "aus", up_axis=achse,
                                                        aufloesung=96, samples=1, beauty=False, **kamera)
        return fertig[schluessel]
    return fahre


def _gleich(a, b):
    return all(x == pytest.approx(y, abs=0.01) for x, y in zip(a, b, strict=True))


def _abstand(a, b):
    """Der grösste Unterschied zweier Tiefenbilder, als Anteil von Schwarz zu Weiss."""
    bild_a, bild_b = (lies_png_luminanz(x["depth_png"]) for x in (a, b))
    assert bild_a[1:] == bild_b[1:] and len(set(bild_a[0])) > 10, "beide gleich gross, und das Bild zeigt etwas"
    return max(abs(x - y) for x, y in zip(bild_a[0], bild_b[0], strict=True))


# ------------------------------------------------------------------------------------- Satz 1
@ohne_blender
@pytest.mark.parametrize("baum", BAEUME)
def test_z_oben_wird_gerahmt_wie_y_oben(lauf, baum):
    y, z = lauf("Y", "flach"), lauf("Z", baum)
    assert _gleich(y["bbox"][0], [-14, -18, -0.5]) and _gleich(y["bbox"][1], [26, 12, 15]), y["bbox"]
    for feld in ("bbox", "bbox_bauwerk"):
        assert all(_gleich(a, b) for a, b in zip(y[feld], z[feld], strict=True)), (feld, y[feld], z[feld])
    for feld in ("auge", "blick_auf"):
        assert _gleich(y["kamera"][feld], z["kamera"][feld]), (feld, y["kamera"][feld], z["kamera"][feld])
    assert _abstand(y, z) < STUFE


@ohne_blender
@pytest.mark.parametrize("baum", BAEUME)
def test_die_kamera_ohne_standpunkt_steht_wie_bei_y_oben(lauf, baum):
    """Die Richtung, die der Arbeitsgang ohne Standpunkt bestellt, gerahmt nach der Box, die Blender misst (so ohne
    Bauwerksbox der Kette). Vor A1394 stand die Kamera hier bis 16 m unter dem Gelände."""
    y, z = (lauf(achse, wie, kamera=arbeitsgang.STANDPUNKT_VORGABE) for achse, wie in (("Y", "flach"), ("Z", baum)))
    assert y["kamera"]["weg"] == z["kamera"]["weg"] == "abgeleitet"
    assert _gleich(y["kamera"]["auge"], z["kamera"]["auge"]), (y["kamera"]["auge"], z["kamera"]["auge"])
    assert y["kamera"]["auge"][2] > 0, "über dem Gelände"
    # Bei dieser flachen Sicht fällt ein Randpunkt je nach Rundung auf die Platte oder daneben.
    assert _verschieden(y, z) <= 0.005


@ohne_blender
def test_flach_bei_z_oben_bleibt_die_box_auf_den_mikrometer(lauf):
    """Ohne Gruppen wird nichts nachgerechnet: Das Auswerten rundete die Lage um 2 bis 3 Mikrometer."""
    for ist, soll in zip(lauf("Z", "flach")["bbox"], [[-14, -18, -0.5], [26, 12, 15]], strict=True):
        assert ist == pytest.approx(soll, abs=1e-6)


# ------------------------------------------------------------------------------------- Satz 2
@ohne_blender
@pytest.mark.parametrize("baum", ["gruppe", "verschachtelt"])
def test_y_oben_in_gruppen_bleibt_wie_flach(lauf, baum):
    y, g = lauf("Y", "flach"), lauf("Y", baum)
    assert all(_gleich(a, b) for a, b in zip(y["bbox"], g["bbox"], strict=True)) and _abstand(y, g) < STUFE


@ohne_blender
@pytest.mark.parametrize("baum", ["flach", "gruppe", "verschachtelt"])
def test_der_eigene_standpunkt_bleibt_und_zeigt_dasselbe(lauf, baum):
    y, z = lauf("Y", "flach", **EIGENER), lauf("Z", baum, **EIGENER)
    assert _gleich(z["kamera"]["auge"], EIGENER["auge"]) and _abstand(y, z) < STUFE


# ------------------------------------------------------------------------------------- Der Weg aus Rhino
@ohne_blender
def test_ein_haus_aus_dem_rhino_leser_misst_blender_wie_der_leser(tmp_path):
    from test_a1209_3dm import DATEN
    try:
        bericht = importeur.importiere(DATEN / HAUS_3DM, tmp_path / "m.glb")
    except importeur.ImporteurError as e:
        pytest.skip(f"Rhino-Leser nicht vorhanden: {str(e)[:60]}")
    b = seams.glb_zu_multipass(tmp_path / "m.glb", tmp_path / "aus", up_axis=bericht["bericht"]["up_axis"], aufloesung=64,
                               samples=1, beauty=False)
    # Der Leser nennt seine Box mit Z oben, wie Blender.
    assert all(_gleich(p, q) for p, q in zip(bericht["bericht"]["bbox"], b["bbox"], strict=True)), b["bbox"]
    assert bericht["bericht"]["gezaehlt"]["bloecke"] == 4, "die Datei enthält Blöcke"


# ------------------------------------------------------------------------------------- Ohne Blender
def test_nach_dem_drehen_rechnet_blender_die_lage_nach_bevor_gemessen_wird():
    """Der Wächter für Rechner ohne Blender: Drehen, nachrechnen, dann erst messen."""
    baum = ast.parse(seams.BLENDER_RUNNER.read_text(encoding="utf-8"))
    drehen = [k for k in ast.walk(baum) if isinstance(k, ast.If) and "rotiere_z_up" in ast.unparse(k.test)
              and "dreh @ obj.matrix_world" in ast.unparse(k)]
    assert len(drehen) == 1
    schleife = next(i for i, k in enumerate(drehen[0].body) if isinstance(k, ast.For))
    danach = [ast.unparse(k) for k in drehen[0].body[schleife + 1:]]
    assert any("bpy.context.view_layer.update()" in d for d in danach), danach
