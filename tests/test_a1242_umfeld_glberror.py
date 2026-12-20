"""A1242 «Umfeld meldet wie die Messung»: das Umfeld liest das Modell über denselben Leser wie
die Box und meldet unlesbare Zahlen als ``GlbError``.

**Befund (G-A1237 R2, Befund 1):** ``umfeld._glb_teile`` las das JSON mit einem eigenen
``json.loads`` ohne Stellengrenze. Eine Ganzzahl mit mehr als 4300 Stellen warf dort ein rohes
``ValueError`` von Python ("Exceeds the limit (4300 digits)…"), kein ``GlbError`` wie in der
Messung (496 Fälle in der Fuzz-Probe der Gegenlesung, alle in ``umfeld``). Kein Exporter schreibt
solche Zahlen; es geht um die klare Meldung, nicht um ein falsches Mass.

**Entscheid:** ``_glb_teile`` liest den JSON-Kopf über ``glbbox.lies_gltf_json`` (ein Leser, kein
zweites ``parse_int``); nur der Binärblock wird noch hier gelesen, denn ``glbbox`` gibt ihn nur für
Morph-Animationen heraus.

Diese Datei prüft:

(1) jede Zahlstelle des reichen Modells (glb und gltf), mit 4301 und mit 5000 Stellen: ``GlbError``;
(2) für echte Modelle dasselbe Ergebnis Feld für Feld wie mit dem Leser der Basis (hier als
    Kopie ``_glb_teile_basis`` festgehalten), und ``modellbaeume_im_glb`` zählt wie zuvor;
(3) die Sabotage «``_glb_teile`` liest wieder mit eigenem ``json.loads``» macht (1) rot.

Regel 3: alle Geometrie ist synthetisch.
"""
from __future__ import annotations

import ast
import copy
import importlib.util
import inspect
import json
import struct
import textwrap
from pathlib import Path

import pytest

from aiimaging import glbbox, umfeld

from test_a1237_morph_summe import _reiches_modell, _schreibe_roh

WURZEL = Path(__file__).resolve().parents[1]
STELLEN = (4301, 5000)
PLATZ = "@@ERSATZ@@"


def _glb_teile_basis(pfad):
    """Der Leser der Basis (b8dda15f), unverändert festgehalten: der Massstab für Satz 2."""
    daten = Path(pfad).read_bytes()
    if len(daten) < 20 or struct.unpack_from("<I", daten, 0)[0] != 0x46546C67:
        return json.loads(daten.decode("utf-8")), None
    laenge = struct.unpack_from("<I", daten, 12)[0]
    js = json.loads(daten[20:20 + laenge].decode("utf-8"))
    bin_start = 20 + laenge
    binaer = None
    if len(daten) >= bin_start + 8:
        bin_laenge = struct.unpack_from("<I", daten, bin_start)[0]
        binaer = daten[bin_start + 8:bin_start + 8 + bin_laenge]
    return js, binaer


def _blaetter(js, pfad=()):
    if isinstance(js, dict):
        for k, v in js.items():
            yield from _blaetter(v, pfad + (k,))
    elif isinstance(js, list):
        for i, v in enumerate(js):
            yield from _blaetter(v, pfad + (i,))
    elif type(js) in (int, float):
        yield pfad


def _setze(js, pfad, wert):
    z = js
    for k in pfad[:-1]:
        z = z[k]
    z[pfad[-1]] = wert


def _mit_zahl_an(tmp, form, stelle, ziffern, nr):
    js, daten = _reiches_modell(form)
    _setze(js, stelle, PLATZ)
    text = json.dumps(js).replace(json.dumps(PLATZ), "9" * ziffern)
    return _schreibe_roh(tmp, f"z{nr}_{ziffern}", text, daten, form)


def _stellen(form):
    js, _ = _reiches_modell(form)
    return list(_blaetter(js))


# ---------------------------------------------------------------------- (1) jede Zahlstelle

def test_das_reiche_modell_hat_viele_zahlstellen():
    assert len(_stellen("glb")) >= 100 and len(_stellen("gltf")) >= 100


@pytest.mark.parametrize("form", ["glb", "gltf"])
@pytest.mark.parametrize("ziffern", STELLEN)
def test_zahl_mit_zu_vielen_stellen_ist_an_jeder_stelle_ein_glberror(tmp_path, form, ziffern):
    stellen = _stellen(form)
    for nr, stelle in enumerate(stellen):
        pfad = _mit_zahl_an(tmp_path, form, stelle, ziffern, nr)
        with pytest.raises(glbbox.GlbError):
            umfeld.lies_glb_umfeld(pfad, up_axis="Y")
        pfad.unlink()


def test_die_meldung_nennt_die_stellengrenze_und_nicht_pythons_text(tmp_path):
    pfad = _mit_zahl_an(tmp_path, "glb", _stellen("glb")[0], 5000, 0)
    with pytest.raises(glbbox.GlbError) as e:
        umfeld.lies_glb_umfeld(pfad)
    assert "Exceeds the limit" not in str(e.value)


@pytest.mark.parametrize("form", ["glb", "gltf"])
def test_kaputtes_json_ist_ein_glberror_im_umfeld(tmp_path, form):
    pfad = _schreibe_roh(tmp_path, "kaputt", '{"asset": {"version": "2.0"', b"", form)
    with pytest.raises(glbbox.GlbError):
        umfeld.lies_glb_umfeld(pfad)


# ---------------------------------------------------------------------- (2) echte Modelle bleiben

def _make_glb():
    spez = importlib.util.spec_from_file_location("make_test_glb_a1242", WURZEL / "tools" / "make_test_glb.py")
    m = importlib.util.module_from_spec(spez)
    spez.loader.exec_module(m)
    return m


def _modelle(tmp):
    """(name, pfad) echter Modelle: Szenen mit Gelände, Haus, Strasse und Bäumen als glb und als gltf,
    dazu das reiche Modell in beiden Formen."""
    koerper = [("Gelaende", (-30.0, -0.2, -30.0), (30.0, 0.0, 30.0)),
               ("Haus", (0.0, 0.0, -8.0), (10.0, 6.0, 0.0)),
               ("Anbau", (10.0, 0.0, -8.0), (14.0, 4.0, -2.0)),
               ("Strasse Sued", (-30.0, 0.0, 22.0), (30.0, 0.05, 28.0)),
               ("Baum 1", (-12.0, 0.0, -9.0), (-10.0, 6.0, -7.0)),
               ("Baum 2", (-16.0, 0.0, -9.0), (-14.0, 5.0, -7.0))]
    ergebnis = []
    glb = tmp / "szene.glb"
    glb.write_bytes(_make_glb().baue_glb(koerper))
    ergebnis.append(("szene glb", glb))
    daten = glb.read_bytes()
    laenge = struct.unpack_from("<I", daten, 12)[0]
    js = json.loads(daten[20:20 + laenge].decode("utf-8"))
    bin_start = 20 + laenge
    bin_laenge = struct.unpack_from("<I", daten, bin_start)[0]
    binaer = daten[bin_start + 8:bin_start + 8 + bin_laenge]
    import base64
    js["buffers"] = [{"byteLength": len(binaer), "uri": "data:application/octet-stream;base64,"
                      + base64.b64encode(binaer).decode("ascii")}]
    gltf = tmp / "szene.gltf"
    gltf.write_text(json.dumps(js), encoding="utf-8")
    ergebnis.append(("szene gltf", gltf))
    for form in ("glb", "gltf"):
        js2, d2 = _reiches_modell(form)
        ergebnis.append((f"reich {form}", _schreibe_roh(tmp, "reich", json.dumps(js2), d2, form)))
    return ergebnis


def _gelaende(g):
    return (g.boxen, g.dreiecke, g.aus_dreiecken)


def _gleich(a, b, wo=""):
    if isinstance(a, umfeld.Gelaende):
        assert isinstance(b, umfeld.Gelaende), wo
        assert _gelaende(a) == _gelaende(b), wo
    elif isinstance(a, dict):
        assert a.keys() == b.keys(), wo
        for k in a:
            _gleich(a[k], b[k], f"{wo}/{k}")
    elif isinstance(a, (list, tuple)):
        assert len(a) == len(b), wo
        for i, (x, y) in enumerate(zip(a, b)):
            _gleich(x, y, f"{wo}/{i}")
    else:
        assert a == b, wo


def test_echte_modelle_geben_feld_fuer_feld_dasselbe_wie_die_basis(tmp_path, monkeypatch):
    modelle = _modelle(tmp_path)
    neu = {}
    for name, pfad in modelle:
        try:
            neu[name] = ("ok", umfeld.lies_glb_umfeld(pfad))
        except ValueError as e:
            neu[name] = ("fehler", type(e).__name__)
    monkeypatch.setattr(umfeld, "_glb_teile", _glb_teile_basis)
    for name, pfad in modelle:
        try:
            alt = ("ok", umfeld.lies_glb_umfeld(pfad))
        except ValueError as e:
            alt = ("fehler", type(e).__name__)
        assert neu[name][0] == alt[0], name
        if alt[0] == "ok":
            _gleich(alt[1], neu[name][1], name)
    # Die glb-Szene ist ein echter Erfolg mit Gelände aus Dreiecken; eine .gltf trägt an der Basis wie
    # heute keinen Binärblock in dieses Ergebnis (Höhe aus der Box), und das bleibt gleich.
    assert neu["szene glb"][0] == "ok" and neu["szene glb"][1]["hoehe_aus"] == "dreiecke"
    assert neu["szene gltf"][0] == "ok" and neu["szene gltf"][1]["hoehe_aus"] == "box"


def test_der_binaerblock_kommt_wie_zuvor(tmp_path):
    for name, pfad in _modelle(tmp_path):
        assert umfeld._glb_teile(pfad)[1] == _glb_teile_basis(pfad)[1], name
        assert umfeld._glb_teile(pfad)[0] == _glb_teile_basis(pfad)[0], name


def test_modellbaeume_im_glb_zaehlt_wie_zuvor(tmp_path):
    zahlen = {name: umfeld.modellbaeume_im_glb(pfad) for name, pfad in _modelle(tmp_path)}
    assert zahlen["szene glb"] == zahlen["szene gltf"] >= 1
    assert zahlen["reich glb"] == zahlen["reich gltf"] == 0


# ---------------------------------------------------------------------- (3) die Sabotage

def _quelle_glb_teile():
    return textwrap.dedent(inspect.getsource(umfeld._glb_teile))


def test_glb_teile_liest_ueber_den_gemeinsamen_leser_und_nie_mit_eigenem_json():
    baum = ast.parse(_quelle_glb_teile())
    namen = {f"{ast.unparse(n.value)}.{n.attr}" for n in ast.walk(baum) if isinstance(n, ast.Attribute)}
    assert "glbbox.lies_gltf_json" in namen
    assert not any(n.startswith("json.") for n in namen), namen
    assert not any(isinstance(n, ast.Name) and n.id in ("json", "parse_int") for n in ast.walk(baum))


def test_die_sabotage_eigenes_json_loads_ist_rot(tmp_path, monkeypatch):
    """Die Sabotage: ``_glb_teile`` liest wieder mit eigenem ``json.loads`` (so wie an der Basis).
    Dann ist die Zahl mit 4301 Stellen ein ValueError ohne GlbError, und Satz (1) ist rot; zugleich
    schlägt die Quellprobe an."""
    monkeypatch.setattr(umfeld, "_glb_teile", _glb_teile_basis)
    pfad = _mit_zahl_an(tmp_path, "glb", _stellen("glb")[0], 4301, 0)
    with pytest.raises(ValueError) as e:
        umfeld.lies_glb_umfeld(pfad)
    assert not isinstance(e.value, glbbox.GlbError)
    sabotiert = ast.parse(textwrap.dedent(inspect.getsource(_glb_teile_basis)))
    namen = {f"{ast.unparse(n.value)}.{n.attr}" for n in ast.walk(sabotiert) if isinstance(n, ast.Attribute)}
    assert "glbbox.lies_gltf_json" not in namen and "json.loads" in namen
