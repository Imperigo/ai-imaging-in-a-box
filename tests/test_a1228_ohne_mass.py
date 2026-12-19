"""A1228 «Haus ohne Mass fällt auf»: ein Haus ohne Grenzwerte ergibt nie still eine falsche Höhe.

**Befund (G-A1197 R2):** Die Probe «Mesh ohne min/max» aus A1197 kappt ``min``/``max`` an
**allen** Accessoren. Sie fängt darum nur das Abschalten der Prüfung, nicht die
Abschwächung «Box aus dem Rest»: Trägt nur das **Haus** keine Grenzen und die
Geländeplatte schon, bildete die abgeschwächte Prüfung die Box aus der Platte allein, und
die Szene wäre still 0,5 m hoch statt 15,5 m. Der Torwächter nähme sie an.

Diese Probe kappt nur das Haus. Erlaubt sind genau zwei Ausgänge: die richtige Höhe
(15,5 m) oder eine klare Meldung (``GlbError`` mit «min/max», in der Kette «abgelehnt»,
``bbox`` ``None``). Jede andere Höhe, ob 0,5 m oder sonst eine, macht die Probe rot.

Regel 3: alle Geometrie ist synthetisch, aus ``tools/make_test_glb.py``.
"""
from __future__ import annotations

import json
import struct

import pytest

from aiimaging import glbbox, kette

from test_a1197_z_oben import (GEBAUTE_HOEHE_M, SZENE_Y_OBEN, _durch_die_kette,
                               _erzeuger, _hoehe, _z_oben)

#: Die Höhe, die eine Box «aus dem Rest» (nur die Geländeplatte) still ergäbe.
HOEHE_NUR_GELAENDE_M = 0.5


def _haus_ohne_grenzen(glb: bytes) -> bytes:
    """Dieselbe glb, aber nur das Mesh des Knotens «Haus» verliert ``min``/``max``."""
    laenge_json, art = struct.unpack_from("<II", glb, 12)
    assert art == 0x4E4F534A
    js = json.loads(glb[20:20 + laenge_json].decode("utf-8"))
    knoten = [n for n in js["nodes"] if n.get("name") == "Haus"]
    assert len(knoten) == 1, "die Szene braucht genau ein Haus"
    gekappt = 0
    for prim in js["meshes"][knoten[0]["mesh"]]["primitives"]:
        acc = js["accessors"][prim["attributes"]["POSITION"]]
        acc.pop("min"), acc.pop("max")
        gekappt += 1
    assert gekappt >= 1
    # Die Geländeplatte trägt ihre Grenzen weiter: genau das macht den Fall tückisch.
    platte = [n for n in js["nodes"] if n.get("name") == "Gelaendeplatte"][0]
    for prim in js["meshes"][platte["mesh"]]["primitives"]:
        acc = js["accessors"][prim["attributes"]["POSITION"]]
        assert "min" in acc and "max" in acc
    neu = json.dumps(js).encode("utf-8")
    neu += b" " * (-len(neu) % 4)
    rest = glb[20 + laenge_json:]
    return (struct.pack("<4sII", b"glTF", 2, 12 + 8 + len(neu) + len(rest))
            + struct.pack("<II", len(neu), 0x4E4F534A) + neu + rest)


def _glb(tmp_path, name, z_oben):
    szene = _z_oben(SZENE_Y_OBEN) if z_oben else SZENE_Y_OBEN
    pfad = tmp_path / name
    pfad.write_bytes(_haus_ohne_grenzen(_erzeuger().baue_glb(szene)))
    return pfad


def _hoehe_oder_meldung(aufruf):
    """Das Urteil über den Aufruf: ``("hoehe", m)`` oder ``("meldung", text)``."""
    try:
        box = aufruf()
    except glbbox.GlbError as e:
        return "meldung", str(e)
    assert box is not None, "keine Box und keine Meldung: ein stilles Nichts"
    return "hoehe", _hoehe(box)


@pytest.mark.parametrize("achse", ["Y", "Z"])
def test_szenenbox_haus_ohne_grenzen_keine_stille_ersatzhoehe(tmp_path, achse):
    pfad = _glb(tmp_path, "haus_ohne_mass.glb", z_oben=(achse == "Z"))

    art, wert = _hoehe_oder_meldung(lambda: glbbox.szenenbox(pfad, up_axis=achse))

    if art == "hoehe":
        assert wert == pytest.approx(GEBAUTE_HOEHE_M, abs=0.01), (
            f"stille Ersatzhöhe {wert} m statt {GEBAUTE_HOEHE_M} m")
    else:
        assert "min/max" in wert
        assert "Haus" in wert, "die Meldung nennt den Knoten, dem das Mass fehlt"


def test_die_meldung_ist_eine_meldung_und_keine_box_aus_dem_rest(tmp_path):
    """Der Sollweg heute: ``GlbError``. Die Höhe 0,5 m darf unter keinen Umständen kommen."""
    pfad = _glb(tmp_path, "haus_ohne_mass.glb", z_oben=True)
    with pytest.raises(glbbox.GlbError, match="min/max") as fehler:
        glbbox.szenenbox(pfad, up_axis="Z")
    assert "KEINE Box aus dem Rest" in str(fehler.value)
    assert str(HOEHE_NUR_GELAENDE_M) not in str(fehler.value)


def test_bauwerksbox_haus_ohne_grenzen_keine_stille_ersatzhoehe(tmp_path):
    """Der zweite Weg mit derselben Prüfung (Kamera): auch dort keine Teilbox."""
    pfad = _glb(tmp_path, "haus_ohne_mass_y.glb", z_oben=False)
    try:
        aus = glbbox.bauwerksbox(pfad, up_axis="Y")
    except glbbox.GlbError as e:
        assert "min/max" in str(e)
        return
    assert aus["bbox_szene"] is not None
    assert _hoehe(aus["bbox_szene"]) == pytest.approx(GEBAUTE_HOEHE_M, abs=0.01)


@pytest.mark.parametrize("achse", ["Y", "Z"])
def test_kette_haus_ohne_grenzen_wird_abgelehnt_oder_richtig_gemessen(tmp_path, achse):
    pfad = _glb(tmp_path, "haus_ohne_mass.glb", z_oben=(achse == "Z"))

    aus = _durch_die_kette(pfad, achse, tmp_path)

    if aus["status"] == kette.STATUS_OK:
        assert aus["bbox"] is not None
        assert _hoehe(aus["bbox"]) == pytest.approx(GEBAUTE_HOEHE_M, abs=0.01), (
            f"die Kette nahm eine Szene mit stiller Ersatzhöhe {_hoehe(aus['bbox'])} m an")
    else:
        assert aus["status"] == kette.STATUS_ABGELEHNT
        assert aus["bbox"] is None
