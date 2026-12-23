"""A1651 «Boden im Nachbarhaus ist keine Sicht»: ein Block, der im Gelände steckt, gibt die Absage.

Die Szenen gehen durch das echte Blender, wo es eines gibt. Alle sind erfunden und entstehen hier.
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from aiimaging import arbeitsgang, kameras, seams
from test_a1596_augenhoehe import HAUS, _flaechen_glb, _hang, _platte, _quader
from test_a1597_boden_am_bild import EINSTELLUNGEN, _Bank, _glb
from test_a1604_kamera_steht_frei import EBENE, VOR_DEM_HAUS, _rechne, echt


def _block(tief, x0=-8, x1=8):
    return _quader((x0, -38, -tief), (x1, -22, 9))


def _absage(tmp_path, szene, teil, **blick):
    with pytest.raises(seams.SeamError) as f:
        _rechne(_flaechen_glb(tmp_path / "m.glb", szene), tmp_path / "aus", **{**VOR_DEM_HAUS, **blick})
    assert kameras.satz_zum_standpunkt(f.value) == kameras.satz_im_koerper(teil)


EIGENES = {"Wand": _quader(*HAUS), "gelaende": EBENE}


@echt
@pytest.mark.parametrize("szene", [
    pytest.param({**EIGENES, "Nachbar": _block(0.02)}, id="2 cm"),
    pytest.param({**EIGENES, "Nachbar": _block(0.3)}, id="30 cm"),
    pytest.param({**EIGENES, "Nachbar": _block(2.0)}, id="2 m"),
    pytest.param({"Wand": _quader(*HAUS), "gelaende": _hang(-60, -3, 60, 9), "Nachbar": _block(6.0)}, id="Hang"),
    pytest.param({**EIGENES, "Nachbar": _block(0.3), "Nachbar_West": _block(0.3, -30, -12)}, id="zwei Nachbarn"),
])
def test_echt_im_eingelassenen_nachbarhaus_kommt_die_absage(tmp_path, szene):
    _absage(tmp_path, szene, "Nachbar")


@echt
def test_echt_unter_wasser_zaehlt_der_grund_nicht_als_sicht(tmp_path):
    _absage(tmp_path, {**EIGENES, "Wasser": _quader((-60, -60, -3), (60, -10, 2))}, "Wasser")


@echt
def test_echt_ein_stueck_des_eigenen_hauses_genuegt(tmp_path):
    """Ein Anbau ragt in den Block hinein: Das Bild zeigt ihn, also wird gerechnet und gewarnt."""
    glb = _flaechen_glb(tmp_path / "m.glb", {**EIGENES, "Nachbar": _block(0.3), "Anbau": _quader((1, -24, 0), (2, -4, 3))})
    kamera = _rechne(glb, tmp_path / "aus", **VOR_DEM_HAUS)
    assert kamera["im_koerper"] == kameras.warnung_im_koerper("Nachbar")


FREI = {
    "im Freien": (EIGENES, {}),
    "im Freien, nur Gelände im Bild": (EIGENES, {"blick_auf": (0, -60, 0)}),
    "neben dem Block": ({**EIGENES, "Nachbar": _block(0.3)}, {"auge": (12, -30, 1.7)}),
    "im Zimmer": ({"Haus": _quader((-6, -5, 0), (6, 5, 3)) + [list(reversed(f)) for f in _quader((-5.8, -4.8, .2), (5.8, 4.8, 2.8))],
                   "gelaende": EBENE}, {"auge": (-3, -3, 1.6), "blick_auf": (4, 4, 1.5)}),
    "im Untergeschoss": ({"Haus": _quader((-6, -5, -3), (6, 5, 6)) + [list(reversed(f)) for f in _quader((-5.7, -4.7, -2.7), (5.7, 4.7, -.3))],
                          "gelaende": EBENE}, {"auge": (-3, -3, -1.1), "blick_auf": (4, 4, -1.2)}),
    "unter dem Vordach": ({**EIGENES, "Vordach": _quader((-6, -9, 2.8), (6, -5, 3))}, {"auge": (0, -7, 1.7), "blick_auf": (0, -60, 1.7)}),
}


@echt
@pytest.mark.parametrize("name", FREI)
def test_echt_wer_frei_steht_wird_nicht_abgewiesen(tmp_path, name):
    szene, blick = FREI[name]
    kamera = _rechne(_flaechen_glb(tmp_path / "m.glb", szene), tmp_path / "aus", **{**VOR_DEM_HAUS, **blick})
    assert "im_koerper" not in kamera


# ───────────────────────────────────────────────────────────── aus der Gegenlesung zu A1604 (H1)

#: In einem Würfel steht das Auge, darin hängt eine kleine Kugel an der Stelle ``ort``.
VERSCHOBEN = """
import json, sys
import bpy
sys.path.insert(0, {ordner!r})
import blender_depth_stage as stufe
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.mesh.primitive_cube_add(size=20)
wuerfel = bpy.context.object
bpy.ops.mesh.primitive_uv_sphere_add(radius=0.8, location={ort!r})
daten = bpy.data.cameras.new("k")
kamera = bpy.data.objects.new("k", daten)
bpy.context.scene.collection.objects.link(kamera)
bpy.context.scene.camera = kamera
daten.sensor_width, daten.lens = 36.0, 36.0
aus = []
for x, y in ((0.0, 0.0), {shift!r}):
    daten.shift_x, daten.shift_y = x, y
    aus.append(stufe._zeigt_anderes(wuerfel, set(), 64, 64))
print("ERGEBNIS " + json.dumps(aus))
"""


@echt
@pytest.mark.parametrize("shift, ort", [((0.5, 0.0), (4.5, 0.0, -6.0)), ((0.0, 0.5), (0.0, 4.5, -6.0))],
                         ids=["seitlich", "senkrecht"])
def test_echt_die_strahlen_folgen_dem_verschobenen_objektiv(tmp_path, shift, ort):
    """Die Kamera blickt nach unten, die Kugel liegt nur mit verschobenem Objektiv im Bild."""
    skript = tmp_path / "s.py"
    skript.write_text(VERSCHOBEN.format(ordner=str(Path(seams.__file__).parent / "runners"), ort=ort, shift=shift), encoding="utf-8")
    r = subprocess.run([seams.finde_blender(), "--background", "--factory-startup", "--python", str(skript)],
                       capture_output=True, text=True, timeout=120)
    zeile = [z for z in r.stdout.splitlines() if z.startswith("ERGEBNIS ")]
    assert zeile, r.stdout[-800:] + r.stderr[-800:]
    assert json.loads(zeile[0][9:]) == [False, True]


def test_der_warnsatz_kommt_ans_bild(tmp_path):
    satz = kameras.warnung_im_koerper("Nachbar")
    arbeitsgang.lege_an(tmp_path, _glb(tmp_path / "haus.glb"), einstellungen=EINSTELLUNGEN)
    arbeitsgang.rechne(tmp_path, ausfuehrer=_Bank({"im_koerper": satz}).tabelle())
    bild = json.loads((tmp_path / "projekt.json").read_text(encoding="utf-8"))["bilder"][0]
    assert bild["herkunft"]["im_koerper"] == satz
