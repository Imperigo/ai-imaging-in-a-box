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


# --- Runde 2 (G-A1228 rot): drei weitere Formen desselben Fehlers --------------------------
#
# Die Probe oben kappt das Haus an allen Primitiven bei einer Szene mit genau zwei
# Knoten. Drei Abschwächungen der Prüfung überlebten sie und ergaben still falsche Höhen:
#   F2  Schwelle «melden nur, wenn mindestens so viele Knoten fehlen wie gelesen wurden»
#       (Szene mit mehr gelesenen als fehlenden Knoten): still 0,50 m.
#   F4  ein Primitiv des Hauses ohne min/max wird übersprungen (Teilbox eines Meshes):
#       still 3,50 m.
#   F5  fehlt nur ``max`` (oder nur ``min``), gilt der andere Wert für beide: still 0,50 m.
# Geprüft wird jeweils das Ergebnis für das Modell (Fehler mit «min/max» oder richtige
# Höhe), nie der Codeweg.

#: Eine dritte Szenenzeile: Strasse, damit mehr Knoten gelesen werden als fehlen.
STRASSE = ("Strasse", (-14.0, -0.5, 18.0), (26.0, 0.0, 22.0))


def _json_der_glb(glb: bytes):
    laenge_json, art = struct.unpack_from("<II", glb, 12)
    assert art == 0x4E4F534A
    return json.loads(glb[20:20 + laenge_json].decode("utf-8")), glb[20 + laenge_json:]


def _glb_aus_json(js, rest: bytes) -> bytes:
    neu = json.dumps(js).encode("utf-8")
    neu += b" " * (-len(neu) % 4)
    return (struct.pack("<4sII", b"glTF", 2, 12 + 8 + len(neu) + len(rest))
            + struct.pack("<II", len(neu), 0x4E4F534A) + neu + rest)


def _haus_primitive(js):
    haus = [n for n in js["nodes"] if n.get("name") == "Haus"]
    assert len(haus) == 1, "die Szene braucht genau ein Haus"
    return js["meshes"][haus[0]["mesh"]]["primitives"]


def _glb_f2(tmp_path, z_oben):
    """F2: drei Knoten (Platte, Strasse, Haus), nur das Haus ohne min/max."""
    szene = SZENE_Y_OBEN + (STRASSE,)
    szene = _z_oben(szene) if z_oben else szene
    js, rest = _json_der_glb(_erzeuger().baue_glb(szene))
    for prim in _haus_primitive(js):
        acc = js["accessors"][prim["attributes"]["POSITION"]]
        acc.pop("min"), acc.pop("max")
    for name in ("Gelaendeplatte", "Strasse"):
        k = [n for n in js["nodes"] if n.get("name") == name][0]
        for prim in js["meshes"][k["mesh"]]["primitives"]:
            assert "min" in js["accessors"][prim["attributes"]["POSITION"]]
    pfad = tmp_path / "f2.glb"
    pfad.write_bytes(_glb_aus_json(js, rest))
    return pfad


def _glb_f4(tmp_path, z_oben):
    """F4: Haus mit zwei Primitiven, Sockel (bis 3 m) mit min/max, das obere ohne."""
    szene = _z_oben(SZENE_Y_OBEN) if z_oben else SZENE_Y_OBEN
    js, rest = _json_der_glb(_erzeuger().baue_glb(szene))
    prims = _haus_primitive(js)
    zweites = json.loads(json.dumps(prims[0]))
    ohne = dict(js["accessors"][zweites["attributes"]["POSITION"]])
    ohne.pop("min"), ohne.pop("max")
    js["accessors"].append(ohne)
    zweites["attributes"]["POSITION"] = len(js["accessors"]) - 1
    sockel = js["accessors"][prims[0]["attributes"]["POSITION"]]
    hoch = 2 if z_oben else 1  # Hochachse der Datei: Z oder Y
    sockel["max"] = [3.0 if i == hoch else v for i, v in enumerate(sockel["max"])]
    prims.append(zweites)
    pfad = tmp_path / "f4.glb"
    pfad.write_bytes(_glb_aus_json(js, rest))
    return pfad


def _glb_f5(tmp_path, z_oben, fehlt):
    """F5: das Haus trägt nur ``min`` oder nur ``max`` (``fehlt`` nennt das fehlende)."""
    szene = _z_oben(SZENE_Y_OBEN) if z_oben else SZENE_Y_OBEN
    js, rest = _json_der_glb(_erzeuger().baue_glb(szene))
    for prim in _haus_primitive(js):
        js["accessors"][prim["attributes"]["POSITION"]].pop(fehlt)
    pfad = tmp_path / f"f5_{fehlt}.glb"
    pfad.write_bytes(_glb_aus_json(js, rest))
    return pfad


def _urteil_aller_wege(pfad, achse, tmp_path):
    """Szenenbox, Bauwerksbox (nur Y) und Kette: je Fehler mit «min/max» oder richtige Höhe."""
    art, wert = _hoehe_oder_meldung(lambda: glbbox.szenenbox(pfad, up_axis=achse))
    if art == "hoehe":
        assert wert == pytest.approx(GEBAUTE_HOEHE_M, abs=0.01), (
            f"szenenbox: stille Ersatzhöhe {wert} m statt {GEBAUTE_HOEHE_M} m")
    else:
        assert "min/max" in wert
    if achse == "Y":
        try:
            aus = glbbox.bauwerksbox(pfad, up_axis="Y")
        except glbbox.GlbError as e:
            assert "min/max" in str(e)
        else:
            assert aus["bbox_szene"] is not None
            assert _hoehe(aus["bbox_szene"]) == pytest.approx(GEBAUTE_HOEHE_M, abs=0.01), (
                "bauwerksbox: stille Ersatzhöhe")
    kette_aus = _durch_die_kette(pfad, achse, tmp_path)
    if kette_aus["status"] == kette.STATUS_OK:
        assert kette_aus["bbox"] is not None
        assert _hoehe(kette_aus["bbox"]) == pytest.approx(GEBAUTE_HOEHE_M, abs=0.01), (
            f"kette: stille Ersatzhöhe {_hoehe(kette_aus['bbox'])} m")
    else:
        assert kette_aus["status"] == kette.STATUS_ABGELEHNT
        assert kette_aus["bbox"] is None


@pytest.mark.parametrize("achse", ["Y", "Z"])
def test_f2_mehr_gelesene_als_fehlende_knoten_keine_stille_ersatzhoehe(tmp_path, achse):
    """Drei Knoten, nur das Haus ohne Mass: zwei gelesen, einer fehlt, es darf nichts durchgehen."""
    _urteil_aller_wege(_glb_f2(tmp_path, achse == "Z"), achse, tmp_path)


@pytest.mark.parametrize("achse", ["Y", "Z"])
def test_f4_ein_primitiv_ohne_mass_ergibt_keine_teilbox(tmp_path, achse):
    """Ein Primitiv des Hauses ohne min/max darf nicht übersprungen werden (Teilbox 3,5 m)."""
    _urteil_aller_wege(_glb_f4(tmp_path, achse == "Z"), achse, tmp_path)


@pytest.mark.parametrize("fehlt", ["min", "max"])
@pytest.mark.parametrize("achse", ["Y", "Z"])
def test_f5_nur_min_oder_nur_max_fehlt_ergibt_keine_stille_ersatzhoehe(tmp_path, achse, fehlt):
    """Fehlt nur eine Seite, gilt die andere nicht für beide (Nullhöhe, 0,5 m)."""
    _urteil_aller_wege(_glb_f5(tmp_path, achse == "Z", fehlt), achse, tmp_path)
