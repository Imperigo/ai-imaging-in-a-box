"""A1798 «Schrift liegt auch mit Figur richtig»: Ein Skelett in der Datei ändert die Lage der Texturen nicht.

Betroffen waren Dateien, die nur in der Wurzel von Z nach Y gedreht sind: Mit einem Skelett lagen ihre Texturen quer.
Verglichen wird mit derselben Szene aus einer Datei mit Y oben. Gefahren wird mit echtem Blender.
"""
from __future__ import annotations

import pytest
from test_a1648_textur_z import SICHT, STOFFE, SZENEN, _bestellung, _datei, _gleich, _k, _lage
from test_a1654_textur_ifc import _fremd, _lies, _schreibe
from test_multipass import ohne_blender

from aiimaging import seams

#: Vor dem Haus, im Bild. Verschoben um ganze Muster von 3 m: Auf einer Haut liegt die Textur im Raum des Skeletts, auf
#: demselben Körper ohne Haut in seinem eigenen. So sind beide gleich.
ORT = (3, 0, 12)
STEHT, SCHRAEG = _lage(ORT), _lage(ORT, um_y=35)


def _mit(*dazu):
    return lambda: [*SZENEN["einfach"](), *dazu]


def _verwaist(pfad):
    """Eine Haut, die kein Körper trägt."""
    js, daten = _lies(pfad)
    js["skins"] = [{"joints": [next(i for i, k in enumerate(js["nodes"]) if k["name"] == "Leer")]}]
    return _schreibe(pfad, js, daten)


OHNE = _mit(_k("Figur", 4, STEHT))
#: Je Fall die Szene mit Skelett, dieselbe ohne, und was danach an der Datei geschieht.
FAELLE = {"ruhend": (_mit(_k("Figur", 4, haut=True), _k("Knochen", None, STEHT)), OHNE, lambda p: p),
          "am Knochen": (_mit(_k("Knochen", None, STEHT, [_k("Figur", 2)])), _mit(_k("Figur", 2, STEHT)), lambda p: p),
          "Haut ohne Körper": (_mit(_k("Leer"), _k("Figur", 2, STEHT)), _mit(_k("Figur", 2, STEHT)), _verwaist)}
#: Wie die Datei steht: Y oben, Z oben, oder Z in den Netzen und nur in der Wurzel gedreht.
LAGEN = {"Y oben": (lambda p, s: _datei(p, s, "Y"), "Y"), "Z oben": (lambda p, s: _datei(p, s, "Z"), "Z"),
         "in der Wurzel gedreht": (_fremd, "Y")}


def _rechne(ort, name, glb, achse, textur=True):
    ordner = ort / name
    ordner.mkdir()
    wahl = {"materialien_json": _bestellung(ordner, "backstein")} if textur else {}
    return seams.glb_zu_multipass(glb, ordner / "aus", up_axis=achse, aufloesung=160, samples=8, **SICHT, **wahl)


@ohne_blender
@pytest.mark.parametrize("lage", LAGEN)
@pytest.mark.parametrize("fall", FAELLE)
def test_mit_skelett_liegt_die_textur_wie_ohne(tmp_path, fall, lage):
    mit, ohne, danach = FAELLE[fall]
    baue, achse = LAGEN[lage]
    glb = danach(baue(tmp_path / "mit.glb", mit))
    assert _lies(glb)[0]["skins"]
    soll = _rechne(tmp_path, "ohne", _datei(tmp_path / "ohne.glb", ohne, "Y"), "Y")
    ist = _rechne(tmp_path, "mit", glb, achse)
    assert STOFFE[4 if ohne is OHNE else 2] in [z["name"] for z in ist["material_id_tabelle"]], "die Figur ist im Bild"
    _gleich(soll, ist)
    # Und ohne bestellte Textur steht alles am selben Ort.
    _gleich(_rechne(tmp_path, "ohne nackt", tmp_path / "ohne.glb", "Y", textur=False),
            _rechne(tmp_path, "mit nackt", glb, achse, textur=False))


@ohne_blender
@pytest.mark.parametrize("lage", ["Z oben", "in der Wurzel gedreht"])
@pytest.mark.parametrize("bewegt", [False, True], ids=["ruhend", "bewegt"])
def test_eine_gedrehte_figur_steht_in_jeder_lage_gleich(tmp_path, bewegt, lage):
    """Der Massstab ist hier dieselbe Szene mit Skelett: Bewegt steht die Figur im gerechneten Bild schon ein Stück
    weiter als am Anfang."""
    knochen = _k("Knochen", None, fahrt=(ORT, 35)) if bewegt else _k("Knochen", None, SCHRAEG)
    szene = _mit(_k("Figur", 4, haut=True), knochen)
    baue, achse = LAGEN[lage]
    ist = _rechne(tmp_path, "ist", baue(tmp_path / "ist.glb", szene), achse)
    assert STOFFE[4] in [z["name"] for z in ist["material_id_tabelle"]]
    _gleich(_rechne(tmp_path, "soll", _datei(tmp_path / "soll.glb", szene, "Y"), "Y"), ist)


@ohne_blender
def test_ein_bewegter_koerper_neben_dem_skelett_bleibt_unklar(tmp_path):
    """Nur die Bewegung des Skeletts ist erlaubt, die eines Körpers bleibt, wie sie war (A1654)."""
    szene = _mit(_k("Figur", 4, haut=True), _k("Knochen", None, STEHT), _k("Tor", 2, fahrt=((-5, 0, 12), 10)))
    assert _rechne(tmp_path, "m", _fremd(tmp_path / "m.glb", szene), "Y")["netze_gedreht"] is False
