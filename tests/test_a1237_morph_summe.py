"""A1237 «Morph-Summe mit echten Gewichten»: Morph-Ziele zählen als gewichtete Summe.

**Befund (G-A1235 R2):** Nach glTF 2.0 liegt ein Punkt eines Meshes mit Morph-Zielen bei
``Basis + Σ_k weights[k] · Ziel[k]`` (Summe über alle Ziele; Gewichte ohne Bereichsgrenze,
auch über 1 und unter 0). Gemessen wurde je Ziel ``Basis + Ziel`` einzeln: zwei Ziele je +100
mit ``weights [1, 1]`` ergaben 102 statt 202, ein Gewicht 2.0 ebenso.

**Entscheid der Steuerung (A1237, ersetzt A1235 R2 Entscheid 2):**

1. Gewichte je Ziel: ``node.weights``, sonst ``mesh.weights``, sonst 0. Zielt eine Animation
   auf ``weights`` dieses Knotens, gilt je Ziel das Intervall aus allen Ausgabewerten der
   Sampler und dem Ruhegewicht; die Werte werden **gelesen**, nicht aus ``min``/``max`` vermutet.
2. Box je Achse: Basis-Intervall plus die Summe über alle Ziele von «Gewichtsintervall mal
   Ziel-Intervall» (Produkt zweier Intervalle: min und max der vier Eckprodukte).
3. Fehlendes ``min``/``max`` an einem Ziel, ein nicht endliches Gewicht, ein unlesbarer Sampler
   oder ein Überlauf ergeben ``GlbError``.

Diese Datei prüft:

(i)   das Produkt zweier Intervalle als reine Funktion, für sich, gegen eine Rasterrechnung;
(ii)  Satz 1: Summe, Gewicht 2, negatives Gewicht; ``node.weights`` vor ``mesh.weights``;
(iii) Satz 2: Animation auf ``weights`` (LINEAR, STEP, CUBICSPLINE mit Überschwingen,
      normierte Ganzzahlen, sparse), aus dem Binärblock einer glb und aus einer ``data:``-URI;
(iv)  Entscheid 3: jede unlesbare Stelle ergibt GlbError, auf jedem Weg und in der Kette;
(v)   Satz 3: 200 Zufallsmodelle mit echten Punkten gegen einen Gegenrechner, der die Punkte
      je Gewichtskombination an den Ecken der Gewichtsintervalle selbst rechnet (die Spline-
      Gewichte durch dichtes Abtasten, nicht über die Hülle, die ``glbbox`` nimmt).

Regel 3: alle Geometrie ist synthetisch.
"""
from __future__ import annotations

import base64
import itertools
import json
import math
import random
import struct

import pytest

from aiimaging import glbbox, kette

from test_a1231_jede_messung import (_durch_die_kette, _glb_roh, _knoten_spalten, _mal4,
                                     _nur_glberror, _punkt, _transform)


# --------------------------------------------------------------------------------------
# (i) Das Produkt zweier Intervalle, als reine Funktion
# --------------------------------------------------------------------------------------

def _raster_produkt(a, b, n=12):
    """Die Spanne von x·y über ein Raster beider Intervalle (Ecken eingeschlossen)."""
    xs = [a[0] + (a[1] - a[0]) * i / n for i in range(n + 1)]
    ys = [b[0] + (b[1] - b[0]) * i / n for i in range(n + 1)]
    werte = [x * y for x in xs for y in ys]
    return min(werte), max(werte)


@pytest.mark.parametrize("a, b, erwartet", [
    ((2.0, 3.0), (4.0, 5.0), (8.0, 15.0)),              # beide positiv
    ((-3.0, -2.0), (4.0, 5.0), (-15.0, -8.0)),          # links negativ
    ((-3.0, -2.0), (-5.0, -4.0), (8.0, 15.0)),          # beide negativ
    ((-1.0, 2.0), (-3.0, 4.0), (-6.0, 8.0)),            # beide über null
    ((-1.0, 2.0), (3.0, 4.0), (-4.0, 8.0)),             # eines über null
    ((0.0, 0.0), (-7.0, 9.0), (0.0, 0.0)),              # Gewicht 0
    ((1.0, 1.0), (0.0, 100.0), (0.0, 100.0)),           # Gewicht 1
    ((2.0, 2.0), (0.0, 100.0), (0.0, 200.0)),           # Gewicht 2
    ((-1.0, -1.0), (0.0, 100.0), (-100.0, 0.0)),        # Gewicht −1
    ((-1.0, -1.0), (-100.0, 0.0), (0.0, 100.0)),        # −1 mal negative Verschiebung
    ((-2.0, 3.0), (-100.0, 0.0), (-300.0, 200.0)),
])
def test_i_intervall_mal_feste_faelle(a, b, erwartet):
    assert glbbox._intervall_mal(a, b) == erwartet
    assert glbbox._intervall_mal(b, a) == erwartet              # vertauschbar


def test_i_intervall_mal_gegen_das_raster_und_alle_vorzeichen():
    rng = random.Random(1237_001)
    werte = (-5.0, -1.5, 0.0, 0.5, 3.0)
    faelle = [((a0, a1), (b0, b1)) for a0, a1, b0, b1 in itertools.product(werte, repeat=4)
              if a0 <= a1 and b0 <= b1]
    for _ in range(3000):
        a = sorted((rng.uniform(-50, 50), rng.uniform(-50, 50)))
        b = sorted((rng.uniform(-50, 50), rng.uniform(-50, 50)))
        faelle.append((tuple(a), tuple(b)))
    assert len(faelle) > 3200
    for a, b in faelle:
        lo, hi = glbbox._intervall_mal(a, b)
        rlo, rhi = _raster_produkt(a, b)
        assert lo <= hi
        # Das Raster liegt im Ergebnis, und die Ränder werden erreicht (Ecken sind im Raster).
        assert lo == pytest.approx(rlo, abs=1e-9) and hi == pytest.approx(rhi, abs=1e-9), (a, b)


def test_i_intervall_mal_ist_rein():
    a, b = [-1.0, 2.0], [3.0, 4.0]
    vorher = (list(a), list(b))
    eins = glbbox._intervall_mal(a, b)
    assert (a, b) == vorher
    assert glbbox._intervall_mal(a, b) == eins


# --------------------------------------------------------------------------------------
# Werkzeug: Modelle mit echten Daten (glb mit Binärblock oder gltf mit data:-URI)
# --------------------------------------------------------------------------------------

def _f32(v):
    return struct.unpack("<f", struct.pack("<f", v))[0]


class _Bau:
    """Sammelt Puffer, Ansichten und Accessors eines Modells."""

    def __init__(self):
        self.daten = bytearray()
        self.views, self.accs = [], []

    def _view(self, roh, stride=None):
        while len(self.daten) % 4:
            self.daten.append(0)
        view = {"buffer": 0, "byteOffset": len(self.daten), "byteLength": len(roh)}
        if stride:
            view["byteStride"] = stride
        self.daten += roh
        self.views.append(view)
        return len(self.views) - 1

    def vec3(self, punkte):
        punkte = [[_f32(v) for v in p] for p in punkte]
        roh = b"".join(struct.pack("<3f", *p) for p in punkte)
        self.accs.append({"bufferView": self._view(roh), "componentType": 5126, "count": len(punkte),
                          "type": "VEC3", "min": [min(p[i] for p in punkte) for i in range(3)],
                          "max": [max(p[i] for p in punkte) for i in range(3)]})
        return len(self.accs) - 1, punkte

    def skalar(self, werte, art=5126, normalized=False, stride=None, offset=0):
        """``werte`` sind bei Ganzzahlarten die rohen Ganzzahlen. Returns (Index, Werte als float)."""
        fmt = {5126: "<f", 5120: "<b", 5121: "<B", 5122: "<h", 5123: "<H"}[art]
        groesse = struct.calcsize(fmt)
        schritt = stride or groesse
        roh = bytearray(b"\xaa" * offset)
        for i, v in enumerate(werte):
            roh += struct.pack(fmt, v)
            if i < len(werte) - 1:
                roh += b"\xaa" * (schritt - groesse)
        acc = {"bufferView": self._view(bytes(roh), stride), "componentType": art,
               "count": len(werte), "type": "SCALAR"}
        if offset:
            acc["byteOffset"] = offset
        if normalized:
            acc["normalized"] = True
        self.accs.append(acc)
        return len(self.accs) - 1, [_normiert(v, art) if normalized else _f32(v) for v in werte]

    def js(self, nodes, meshes, animationen=None, form="glb"):
        js = {"asset": {"version": "2.0"}, "scene": 0,
              "scenes": [{"nodes": [i for i in range(len(nodes))
                                    if not any(i in n.get("children", ()) for n in nodes)]}],
              "nodes": nodes, "meshes": meshes, "accessors": self.accs,
              "bufferViews": self.views, "buffers": [{"byteLength": len(self.daten)}]}
        if animationen:
            js["animations"] = animationen
        if form == "gltf":
            js["buffers"][0]["uri"] = ("data:application/octet-stream;base64,"
                                       + base64.b64encode(bytes(self.daten)).decode("ascii"))
        return js


def _normiert(c, art):
    return {5120: max(c / 127, -1.0), 5121: c / 255, 5122: max(c / 32767, -1.0),
            5123: c / 65535}[art]


def _glb_mit_bin(js, daten):
    roh = json.dumps(js).encode("utf-8")
    roh += b" " * (-len(roh) % 4)
    daten = bytes(daten) + b"\0" * (-len(daten) % 4)
    gesamt = 12 + 8 + len(roh) + 8 + len(daten)
    return (struct.pack("<4sII", b"glTF", 2, gesamt) + struct.pack("<II", len(roh), 0x4E4F534A) + roh
            + struct.pack("<II", len(daten), 0x004E4942) + daten)


def _schreibe(tmp, name, bau, js, form="glb"):
    if form == "gltf":
        pfad = tmp / f"{name}.gltf"
        pfad.write_text(json.dumps(js), encoding="utf-8")
    else:
        pfad = tmp / f"{name}.glb"
        pfad.write_bytes(_glb_mit_bin(js, bau.daten))
    return pfad


def _morph(tmp, name, ziele, *, mesh_w=None, node_w=None, anim=None, form="glb",
           basis=((0, 0, 0), (1, 2, 3))):
    """Ein Knoten, ein Mesh, ein Primitiv mit der Basis ``basis`` (zwei Punkte) und je Ziel
    zwei Verschiebungen ``(d0, d1)``. ``anim`` ist ``(zeiten, werte, interpolation)`` oder
    eine Liste davon; ``werte`` sind float (flach, je Schlüssel alle Ziele)."""
    bau = _Bau()
    b, _ = bau.vec3(basis)
    targets = [{"POSITION": bau.vec3(z)[0]} for z in ziele]
    mesh = {"primitives": [{"attributes": {"POSITION": b}, "targets": targets}]}
    if mesh_w is not None:
        mesh["weights"] = mesh_w
    knoten = {"name": "Haus", "mesh": 0}
    if node_w is not None:
        knoten["weights"] = node_w
    animationen = None
    if anim is not None:
        animationen = []
        for zeiten, werte, interp in (anim if isinstance(anim, list) else [anim]):
            ein, _ = bau.skalar(zeiten)
            aus, _ = bau.skalar(werte)
            animationen.append({"samplers": [{"input": ein, "output": aus, "interpolation": interp}],
                                "channels": [{"sampler": 0, "target": {"node": 0, "path": "weights"}}]})
    js = bau.js([knoten], [mesh], animationen, form)
    return _schreibe(tmp, name, bau, js, form), js, bau


def _box(pfad):
    """Die Szenenbox in Dateikoordinaten (up_axis Z heisst: die Welt ist die Datei)."""
    return glbbox.szenenbox(pfad, up_axis="Z")


ZIEL_Y_100 = ((0, 0, 0), (0, 100, 0))
ZIEL_Y_MINUS_100 = ((0, -100, 0), (0, 0, 0))


# --------------------------------------------------------------------------------------
# (ii) Satz 1 · Summe, Gewicht über 1, negatives Gewicht
# --------------------------------------------------------------------------------------

@pytest.mark.parametrize("form", ("glb", "gltf"))
def test_satz1_zwei_ziele_mit_gewicht_1_1_ergeben_202(tmp_path, form):
    pfad, _js, _ = _morph(tmp_path, "zwei", [ZIEL_Y_100, ZIEL_Y_100], mesh_w=[1.0, 1.0], form=form)
    box = _box(pfad)
    assert box[1][1] >= 202.0 and box == [[0.0, 0.0, 0.0], [1.0, 202.0, 3.0]], box
    assert glbbox.szenenbox(pfad, up_axis="Y")[1][2] >= 202.0              # Welt-Z ist Datei-Y
    assert glbbox.bauwerksbox(pfad, up_axis="Y")["bbox_szene"][1][2] >= 202.0
    assert _durch_die_kette(pfad, "Y", tmp_path)["bbox"][1][2] >= 202.0


def test_satz1_ein_ziel_mit_gewicht_2_ergibt_202(tmp_path):
    pfad, _js, _ = _morph(tmp_path, "zwei_null", [ZIEL_Y_100], mesh_w=[2.0])
    assert _box(pfad) == [[0.0, 0.0, 0.0], [1.0, 202.0, 3.0]]
    assert _durch_die_kette(pfad, "Y", tmp_path)["bbox"][1][2] >= 202.0


def test_satz1_negatives_gewicht_mit_negativer_verschiebung_waechst_nach_oben(tmp_path):
    pfad, _js, _ = _morph(tmp_path, "neg_neg", [ZIEL_Y_MINUS_100], mesh_w=[-1.0])
    assert _box(pfad) == [[0.0, 0.0, 0.0], [1.0, 102.0, 3.0]]
    pfad, _js, _ = _morph(tmp_path, "neg_pos", [ZIEL_Y_100], mesh_w=[-1.0])
    assert _box(pfad) == [[0.0, -100.0, 0.0], [1.0, 2.0, 3.0]]


def test_satz1_summe_mischt_vorzeichen_und_achsen(tmp_path):
    ziele = [((0, 0, 0), (0, 100, 0)), ((0, -40, -5), (0, 0, 0)), ((0, 0, 0), (7, 0, 0))]
    pfad, _js, _ = _morph(tmp_path, "misch", ziele, mesh_w=[1.5, -2.0, 1.0])
    # y: hi 2 + 150 + 80 = 232, lo 0; z: hi 3 + 10 = 13; x: hi 1 + 7 = 8
    assert _box(pfad) == [[0.0, 0.0, 0.0], [8.0, 232.0, 13.0]]


def test_satz1_knotengewicht_geht_vor_meshgewicht_und_ohne_beide_gilt_null(tmp_path):
    pfad, _js, _ = _morph(tmp_path, "knoten", [ZIEL_Y_100], mesh_w=[1.0], node_w=[3.0])
    assert _box(pfad)[1][1] == 302.0
    pfad, _js, _ = _morph(tmp_path, "nur_knoten", [ZIEL_Y_100], node_w=[0.5])
    assert _box(pfad)[1][1] == 52.0
    pfad, _js, _ = _morph(tmp_path, "ohne", [ZIEL_Y_100])
    assert _box(pfad) == [[0.0, 0.0, 0.0], [1.0, 2.0, 3.0]]


def test_satz1_ein_mesh_an_zwei_knoten_mit_eigenen_gewichten(tmp_path):
    bau = _Bau()
    b, _ = bau.vec3(((0, 0, 0), (1, 2, 3)))
    z, _ = bau.vec3(ZIEL_Y_100)
    mesh = {"primitives": [{"attributes": {"POSITION": b}, "targets": [{"POSITION": z}]}],
            "weights": [0.0]}
    knoten = [{"name": "A", "mesh": 0, "weights": [4.0]},
              {"name": "B", "mesh": 0, "translation": [10, 0, 0]}]
    js = bau.js(knoten, [mesh])
    pfad = _schreibe(tmp_path, "geteilt", bau, js)
    alle = {n: (lo, hi) for n, lo, hi in glbbox.knotenboxen(js, None)["knoten"]}
    assert alle["A"][1][1] == 402.0 and alle["B"][1][1] == 2.0
    assert _box(pfad)[1][1] == 402.0


# --------------------------------------------------------------------------------------
# (iii) Satz 2 · Animation auf weights
# --------------------------------------------------------------------------------------

@pytest.mark.parametrize("form", ("glb", "gltf"))
@pytest.mark.parametrize("interp", ("LINEAR", "STEP"))
def test_satz2_animation_bis_3_ergibt_die_box_bei_3(tmp_path, form, interp):
    pfad, _js, _ = _morph(tmp_path, f"anim_{interp}", [ZIEL_Y_100], mesh_w=[0.0],
                          anim=([0.0, 1.0, 2.0], [0.0, 3.0, 1.0], interp), form=form)
    pfad_3, _js, _ = _morph(tmp_path, "fest_3", [ZIEL_Y_100], mesh_w=[3.0], form=form)
    box, bei_3 = _box(pfad), _box(pfad_3)
    assert box[1][1] >= bei_3[1][1] == 302.0
    assert box == [[0.0, 0.0, 0.0], [1.0, 302.0, 3.0]]
    assert _durch_die_kette(pfad, "Y", tmp_path)["bbox"][1][2] >= 302.0


def test_satz2_ohne_animation_gilt_das_ruhegewicht(tmp_path):
    pfad, _js, _ = _morph(tmp_path, "ruhe", [ZIEL_Y_100], mesh_w=[0.25])
    assert _box(pfad)[1][1] == 27.0


def test_satz2_das_ruhegewicht_zaehlt_neben_der_animation(tmp_path):
    pfad, _js, _ = _morph(tmp_path, "ruhe_anim", [ZIEL_Y_100], mesh_w=[2.0],
                          anim=([0.0, 1.0], [0.0, 1.0], "LINEAR"))
    assert _box(pfad)[1][1] == 202.0
    pfad, _js, _ = _morph(tmp_path, "ruhe_neg", [ZIEL_Y_100], node_w=[-1.0],
                          anim=([0.0, 1.0], [0.5, 1.0], "LINEAR"))
    assert _box(pfad)[0][1] == -100.0 and _box(pfad)[1][1] == 102.0


def test_satz2_zwei_ziele_animiert_je_ziel_eigenes_intervall(tmp_path):
    # Schlüssel 0: (0, 2), Schlüssel 1: (3, -1) → Ziel 0 in [0, 3], Ziel 1 in [-1, 2]
    pfad, _js, _ = _morph(tmp_path, "zwei_anim", [ZIEL_Y_100, ((0, 0, 0), (0, 0, 10))],
                          mesh_w=[0.0, 0.0], anim=([0.0, 1.0], [0.0, 2.0, 3.0, -1.0], "LINEAR"))
    assert _box(pfad) == [[0.0, 0.0, -10.0], [1.0, 302.0, 23.0]]


def test_satz2_zwei_animationen_auf_denselben_knoten_zaehlen_beide(tmp_path):
    pfad, _js, _ = _morph(tmp_path, "zwei_kanaele", [ZIEL_Y_100], mesh_w=[0.0],
                          anim=[([0.0, 1.0], [0.0, 1.0], "LINEAR"), ([0.0], [4.0], "STEP")])
    assert _box(pfad)[1][1] == 402.0


def test_satz2_eine_animation_eines_anderen_knotens_zaehlt_hier_nicht(tmp_path):
    bau = _Bau()
    b, _ = bau.vec3(((0, 0, 0), (1, 2, 3)))
    z, _ = bau.vec3(ZIEL_Y_100)
    ein, _ = bau.skalar([0.0, 1.0])
    aus, _ = bau.skalar([0.0, 5.0])
    mesh = {"primitives": [{"attributes": {"POSITION": b}, "targets": [{"POSITION": z}]}],
            "weights": [1.0]}
    knoten = [{"name": "A", "mesh": 0}, {"name": "B", "mesh": 0, "translation": [50, 0, 0]}]
    anim = [{"samplers": [{"input": ein, "output": aus}],
             "channels": [{"sampler": 0, "target": {"node": 1, "path": "weights"}},
                          {"sampler": 0, "target": {"node": 0, "path": "translation"}}]}]
    js = bau.js(knoten, [mesh], anim)
    alle = {n: hi for n, _lo, hi in glbbox.knotenboxen(js, bytes(bau.daten))["knoten"]}
    assert alle["A"][1] == 102.0 and alle["B"][1] == 502.0


def _hermite(v0, b0, v1, a1, dt, s):
    return ((2 * s ** 3 - 3 * s ** 2 + 1) * v0 + dt * (s ** 3 - 2 * s ** 2 + s) * b0
            + (-2 * s ** 3 + 3 * s ** 2) * v1 + dt * (s ** 3 - s ** 2) * a1)


def test_satz2_cubicspline_schwingt_ueber_die_schluesselwerte_und_ist_gedeckt(tmp_path):
    # Zwei Schlüssel, Werte 0 und 1, Tangenten −6: die Kurve fällt erst unter 0 und kommt
    # von oben, über 1, in den zweiten Schlüssel.
    zeiten = [0.0, 2.0]
    werte = [0.0, 0.0, -6.0,       # Schlüssel 0: Eingangstangente, Wert, Ausgangstangente
             -6.0, 1.0, 0.0]       # Schlüssel 1
    pfad, _js, _ = _morph(tmp_path, "kubisch", [ZIEL_Y_100], mesh_w=[0.0],
                          anim=(zeiten, werte, "CUBICSPLINE"))
    kurve = [_hermite(0.0, -6.0, 1.0, -6.0, 2.0, i / 400) for i in range(401)]
    assert max(kurve) > 1.5 and min(kurve) < -0.5            # die Probe schwingt wirklich über
    box = _box(pfad)
    assert box[1][1] >= 2.0 + 100.0 * max(kurve) and box[0][1] <= 100.0 * min(kurve)
    assert all(math.isfinite(v) for e in box for v in e)


@pytest.mark.parametrize("art, roh, wert", [
    (5121, [0, 255], 1.0), (5123, [0, 65535], 1.0),
    (5120, [-127, 127], 1.0), (5122, [-32767, 32767], 1.0), (5120, [-128, 0], 0.0),
])
def test_satz2_normierte_ganzzahlen_als_ausgabe(tmp_path, art, roh, wert):
    bau = _Bau()
    b, _ = bau.vec3(((0, 0, 0), (1, 2, 3)))
    z, _ = bau.vec3(ZIEL_Y_100)
    ein, _ = bau.skalar([0.0, 1.0])
    aus, gelesen = bau.skalar(roh, art=art, normalized=True)
    mesh = {"primitives": [{"attributes": {"POSITION": b}, "targets": [{"POSITION": z}]}]}
    anim = [{"samplers": [{"input": ein, "output": aus}],
             "channels": [{"sampler": 0, "target": {"node": 0, "path": "weights"}}]}]
    js = bau.js([{"name": "H", "mesh": 0}], [mesh], anim)
    pfad = _schreibe(tmp_path, f"norm{art}", bau, js)
    box = _box(pfad)
    assert box[1][1] == pytest.approx(2.0 + 100.0 * max(max(gelesen), 0.0))
    assert box[0][1] == pytest.approx(100.0 * min(min(gelesen), 0.0))
    assert max(gelesen) == wert


def test_satz2_schrittweite_und_versatz_werden_beachtet(tmp_path):
    bau = _Bau()
    b, _ = bau.vec3(((0, 0, 0), (1, 2, 3)))
    z, _ = bau.vec3(ZIEL_Y_100)
    ein, _ = bau.skalar([0.0, 1.0, 2.0])
    aus, _ = bau.skalar([0.5, 2.5, 1.0], stride=12, offset=8)       # Lücken voll 0xaa
    mesh = {"primitives": [{"attributes": {"POSITION": b}, "targets": [{"POSITION": z}]}]}
    anim = [{"samplers": [{"input": ein, "output": aus}],
             "channels": [{"sampler": 0, "target": {"node": 0, "path": "weights"}}]}]
    js = bau.js([{"name": "H", "mesh": 0}], [mesh], anim)
    pfad = _schreibe(tmp_path, "stride", bau, js)
    assert _box(pfad)[1][1] == 252.0


def test_satz2_sparse_ausgabe_wird_gelesen(tmp_path):
    bau = _Bau()
    b, _ = bau.vec3(((0, 0, 0), (1, 2, 3)))
    z, _ = bau.vec3(ZIEL_Y_100)
    ein, _ = bau.skalar([0.0, 1.0, 2.0])
    aus, _ = bau.skalar([0.0, 1.0, 0.0])
    idx = bau._view(struct.pack("<H", 2))
    wert = bau._view(struct.pack("<f", 3.5))
    bau.accs[aus]["sparse"] = {"count": 1, "indices": {"bufferView": idx, "componentType": 5123},
                               "values": {"bufferView": wert}}
    mesh = {"primitives": [{"attributes": {"POSITION": b}, "targets": [{"POSITION": z}]}]}
    anim = [{"samplers": [{"input": ein, "output": aus}],
             "channels": [{"sampler": 0, "target": {"node": 0, "path": "weights"}}]}]
    js = bau.js([{"name": "H", "mesh": 0}], [mesh], anim)
    pfad = _schreibe(tmp_path, "sparse", bau, js)
    assert _box(pfad)[1][1] == 352.0
    # sparse ohne bufferView: Nullen, dann die Ersetzungen
    del bau.accs[aus]["bufferView"]
    pfad = _schreibe(tmp_path, "sparse_null", bau, bau.js([{"name": "H", "mesh": 0}], [mesh], anim))
    assert _box(pfad)[1][1] == 352.0


def test_satz2_der_binaerblock_wird_nur_bei_einer_gewichtsanimation_gelesen(tmp_path):
    pfad, _js, _ = _morph(tmp_path, "ohne_anim", [ZIEL_Y_100], mesh_w=[1.0])
    js, binaer = glbbox.lies_gltf_json(pfad, mit_bin=True)
    assert binaer is None and js["meshes"][0]["weights"] == [1.0]
    pfad, _js, bau = _morph(tmp_path, "mit_anim", [ZIEL_Y_100], anim=([0.0], [1.0], "STEP"))
    js, binaer = glbbox.lies_gltf_json(pfad, mit_bin=True)
    assert bytes(binaer[:len(bau.daten)]) == bytes(bau.daten)
    assert glbbox.lies_gltf_json(pfad) == js                  # ohne mit_bin wie bisher nur das JSON


# --- die Leser für sich: Gleitkommazahl und base64 -------------------------------------

def test_iii_float32_leser_gegen_struct():
    rng = random.Random(1237_002)
    proben = [0.0, -0.0, 1.0, -1.0, 3.0, 1e-45, -1e-45, 1.17549435e-38, 3.4028234e38, -3.4028234e38,
              0.1, 2.5e-40]
    proben += [rng.uniform(-1e6, 1e6) for _ in range(2000)]
    proben += [rng.choice((-1, 1)) * 10.0 ** rng.uniform(-44, 38) for _ in range(2000)]
    for v in proben:
        roh = struct.pack("<f", v)
        erwartet = struct.unpack("<f", roh)[0]
        gelesen = glbbox._komponente(roh, 0, 5126, False, "Probe")
        assert gelesen == erwartet and math.copysign(1, gelesen) == math.copysign(1, erwartet), v
    for roh in (struct.pack("<f", math.inf), struct.pack("<f", -math.inf), b"\x00\x00\xc0\x7f",
                b"\x01\x00\x80\x7f"):
        with pytest.raises(glbbox.GlbError):
            glbbox._komponente(roh, 0, 5126, False, "Probe")


def test_iii_base64_leser_gegen_die_bibliothek():
    rng = random.Random(1237_003)
    for laenge in list(range(0, 13)) + [rng.randint(13, 400) for _ in range(60)]:
        daten = bytes(rng.randrange(256) for _ in range(laenge))
        text = base64.b64encode(daten).decode("ascii")
        for _ in range(12):
            a = rng.randint(0, laenge)
            e = rng.randint(a, laenge)
            assert list(glbbox._b64_spanne(text, a, e, laenge, "Probe")) == list(daten[a:e])
    for kaputt in ("QUJD!", "QUJ", "Q===", "QU=D", "QUJDRA==QUJD", "QUJDRA=="[:-1]):
        with pytest.raises(glbbox.GlbError):
            glbbox._b64_spanne(kaputt, 0, 1, 1, "Probe")
    with pytest.raises(glbbox.GlbError):                      # Puffer länger als die Daten
        glbbox._b64_spanne(base64.b64encode(b"abc").decode(), 0, 3, 4, "Probe")


# --------------------------------------------------------------------------------------
# (iv) Entscheid 3 · was nicht lesbar ist, ergibt GlbError
# --------------------------------------------------------------------------------------

def _anim_modell(tmp, name, aendere, *, form="glb", interp="LINEAR"):
    """Ein Morph-Modell mit Animation; ``aendere(js, bau)`` macht es kaputt."""
    bau = _Bau()
    b, _ = bau.vec3(((0, 0, 0), (1, 2, 3)))
    z, _ = bau.vec3(ZIEL_Y_100)
    ein, _ = bau.skalar([0.0, 1.0])
    aus, _ = bau.skalar([0.0, 1.0, 2.0, 3.0, 4.0, 5.0] if interp == "CUBICSPLINE" else [0.0, 3.0])
    mesh = {"primitives": [{"attributes": {"POSITION": b}, "targets": [{"POSITION": z}]}],
            "weights": [0.0]}
    anim = [{"samplers": [{"input": ein, "output": aus, "interpolation": interp}],
             "channels": [{"sampler": 0, "target": {"node": 0, "path": "weights"}}]}]
    js = bau.js([{"name": "Haus", "mesh": 0}], [mesh], anim, form)
    aendere(js, bau)
    if form == "gltf":
        pfad = tmp / f"{name}.gltf"
        pfad.write_text(json.dumps(js), encoding="utf-8")
        return pfad
    if form == "ohne_bin":
        return _schreibe_nur_json(tmp, name, js)
    return _schreibe(tmp, name, bau, js)


def _schreibe_nur_json(tmp, name, js):
    pfad = tmp / f"{name}.glb"
    pfad.write_bytes(_glb_roh(json.dumps(js).encode("utf-8")))
    return pfad


def _setze(pfad_im_js, wert):
    def aendere(js, _bau):
        ziel = js
        for k in pfad_im_js[:-1]:
            ziel = ziel[k]
        ziel[pfad_im_js[-1]] = wert
    return aendere


def _loesche(pfad_im_js):
    def aendere(js, _bau):
        ziel = js
        for k in pfad_im_js[:-1]:
            ziel = ziel[k]
        del ziel[pfad_im_js[-1]]
    return aendere


def _ausgabe_float(wert_roh):
    """Ersetzt den zweiten Ausgabewert im Puffer durch vier rohe Bytes."""
    def aendere(js, bau):
        acc = js["accessors"][js["animations"][0]["samplers"][0]["output"]]
        start = js["bufferViews"][acc["bufferView"]]["byteOffset"] + 4
        bau.daten[start:start + 4] = wert_roh
    return aendere


def _keine(js, _bau):
    return None


GEWICHT_KAPUTT = {
    "mesh_weights_nan": _setze(["meshes", 0, "weights"], [math.nan]),
    "mesh_weights_inf": _setze(["meshes", 0, "weights"], [math.inf]),
    "node_weights_minus_inf": _setze(["nodes", 0, "weights"], [-math.inf]),
    "weights_text": _setze(["meshes", 0, "weights"], ["1"]),
    "weights_bool": _setze(["meshes", 0, "weights"], [True]),
    "weights_null": _setze(["meshes", 0, "weights"], [None]),
    "weights_kein_array": _setze(["meshes", 0, "weights"], 1.0),
    "weights_zu_kurz": _setze(["meshes", 0, "weights"], []),
    "weights_zu_lang": _setze(["meshes", 0, "weights"], [1.0, 1.0]),
    "node_weights_zu_lang": _setze(["nodes", 0, "weights"], [1.0, 2.0]),
    "weights_riesig_ueberlauf": _setze(["meshes", 0, "weights"], [1e307 * 10]),
    "weights_1e300_mal_ziel": _setze(["nodes", 0, "weights"], [1.7e308]),
}

SAMPLER_KAPUTT = {
    "ausgabe_nan": _ausgabe_float(b"\x00\x00\xc0\x7f"),
    "ausgabe_inf": _ausgabe_float(struct.pack("<f", math.inf)),
    "ausgabe_riesig_ueberlauf_mit_ziel": None,                   # unten
    "ausgabe_accessor_fehlt": _setze(["animations", 0, "samplers", 0, "output"], 99),
    "eingabe_accessor_fehlt": _setze(["animations", 0, "samplers", 0, "input"], 99),
    "sampler_fehlt": _setze(["animations", 0, "channels", 0, "sampler"], 5),
    "sampler_bool": _setze(["animations", 0, "channels", 0, "sampler"], True),
    "knoten_ins_leere": _setze(["animations", 0, "channels", 0, "target", "node"], 7),
    "interpolation_unbekannt": _setze(["animations", 0, "samplers", 0, "interpolation"], "QUADRATIC"),
    "ausgabe_zahl_passt_nicht": _setze(["accessors", 3, "count"], 1),
    "ausgabe_typ_vec2": _setze(["accessors", 3, "type"], "VEC2"),
    "ausgabe_typ_liste": _setze(["accessors", 3, "type"], ["SCALAR"]),
    "ausgabe_ganzzahl_nicht_normiert": _setze(["accessors", 3, "componentType"], 5121),
    "ausgabe_art_unbekannt": _setze(["accessors", 3, "componentType"], 5130),
    "eingabe_ganzzahl": _setze(["accessors", 2, "componentType"], 5123),
    "count_null": _setze(["accessors", 3, "count"], 0),
    "count_text": _setze(["accessors", 3, "count"], "2"),
    "count_riesig": _setze(["accessors", 3, "count"], 10 ** 12),
    "view_ins_leere": _setze(["accessors", 3, "bufferView"], 42),
    "view_zu_kurz": _setze(["bufferViews", 3, "byteLength"], 4),
    "view_ueber_den_puffer": _setze(["bufferViews", 3, "byteOffset"], 10 ** 6),
    "byteoffset_negativ": _setze(["accessors", 3, "byteOffset"], -4),
    "byteoffset_float": _setze(["accessors", 3, "byteOffset"], 0.0),
    "stride_zu_klein": _setze(["bufferViews", 3, "byteStride"], 2),
    "puffer_laenge_falsch": _setze(["buffers", 0, "byteLength"], 10 ** 6),
    "puffer_extern": _setze(["buffers", 0, "uri"], "daten.bin"),
    "puffer_uri_zahl": _setze(["buffers", 0, "uri"], 5),
    "puffer_zweiter_ohne_uri": _setze(["bufferViews", 3, "buffer"], 1),
    "zeiten_fallend": None,                                      # unten
    "animations_kein_array": _setze(["animations"], {"a": 1}),
    "channels_kein_array": _setze(["animations", 0, "channels"], "x"),
    "channel_kein_objekt": _setze(["animations", 0, "channels", 0], 3),
    "target_kein_objekt": _setze(["animations", 0, "channels", 0, "target"], []),
    "sparse_index_zu_gross": None,                               # unten
    "sparse_kaputt": _setze(["accessors", 3, "sparse"], {"count": 1}),
}


def _zeiten_fallend(js, bau):
    acc = js["accessors"][js["animations"][0]["samplers"][0]["input"]]
    start = js["bufferViews"][acc["bufferView"]]["byteOffset"]
    bau.daten[start:start + 8] = struct.pack("<2f", 1.0, 0.5)


def _sparse_index_zu_gross(js, bau):
    idx = bau._view(struct.pack("<H", 9))
    wert = bau._view(struct.pack("<f", 3.5))
    js["accessors"][3]["sparse"] = {"count": 1, "indices": {"bufferView": idx, "componentType": 5123},
                                    "values": {"bufferView": wert}}
    js["buffers"][0]["byteLength"] = len(bau.daten)


def _riesig_mal_ziel(js, bau):
    """Ausgabe 3,4e38 (float32-Grenze) mal ein Ziel bis 1e300 laeuft ueber."""
    _ausgabe_float(struct.pack("<f", 3.4e38))(js, bau)
    js["accessors"][1]["max"] = [0.0, 1e300, 0.0]


SAMPLER_KAPUTT["ausgabe_riesig_ueberlauf_mit_ziel"] = _riesig_mal_ziel
SAMPLER_KAPUTT["zeiten_fallend"] = _zeiten_fallend
SAMPLER_KAPUTT["sparse_index_zu_gross"] = _sparse_index_zu_gross


@pytest.mark.parametrize("fall", sorted(GEWICHT_KAPUTT))
def test_iv_ein_kaputtes_gewicht_ergibt_glberror(tmp_path, fall):
    def aendere(js, bau):
        js["animations"] = []
        GEWICHT_KAPUTT[fall](js, bau)
    _nur_glberror(_anim_modell(tmp_path, fall, aendere), tmp_path)


@pytest.mark.parametrize("fall", sorted(SAMPLER_KAPUTT))
def test_iv_ein_unlesbarer_sampler_ergibt_glberror(tmp_path, fall):
    _nur_glberror(_anim_modell(tmp_path, fall, SAMPLER_KAPUTT[fall]), tmp_path)


@pytest.mark.parametrize("fall", ("ausgabe_nan", "puffer_extern", "view_zu_kurz", "zeiten_fallend"))
def test_iv_dasselbe_in_einer_gltf_mit_data_uri(tmp_path, fall):
    def aendere(js, bau):
        SAMPLER_KAPUTT[fall](js, bau)
        if "uri" in js["buffers"][0] and js["buffers"][0]["uri"].startswith("data:"):
            js["buffers"][0]["uri"] = ("data:application/octet-stream;base64,"
                                       + base64.b64encode(bytes(bau.daten)).decode("ascii"))
    _nur_glberror(_anim_modell(tmp_path, fall, aendere, form="gltf"), tmp_path)


@pytest.mark.parametrize("uri", ("data:application/octet-stream;base64,QUJD!",
                                 "data:text/plain,abc", "data:application/octet-stream;base64,QQ"))
def test_iv_kaputte_data_uri_ergibt_glberror(tmp_path, uri):
    _nur_glberror(_anim_modell(tmp_path, "uri", _setze(["buffers", 0, "uri"], uri), form="gltf"),
                  tmp_path)


def test_iv_glb_ohne_binaerblock_mit_gewichtsanimation_ergibt_glberror(tmp_path):
    _nur_glberror(_anim_modell(tmp_path, "ohne_bin", _keine, form="ohne_bin"), tmp_path)


@pytest.mark.parametrize("fall", ("tangente_ueberlauf", "dauer_ueberlauf", "zahl_passt_nicht"))
def test_iv_cubicspline_ueberlauf_und_form(tmp_path, fall):
    def aendere(js, bau):
        acc_aus = js["accessors"][3]
        acc_ein = js["accessors"][2]
        if fall == "tangente_ueberlauf":                      # Tangente 3e38 mal Dauer 1e30
            start = js["bufferViews"][acc_aus["bufferView"]]["byteOffset"] + 8
            bau.daten[start:start + 4] = struct.pack("<f", 3e38)
            s2 = js["bufferViews"][acc_ein["bufferView"]]["byteOffset"] + 4
            bau.daten[s2:s2 + 4] = struct.pack("<f", 1e30)
        elif fall == "dauer_ueberlauf":
            s2 = js["bufferViews"][acc_ein["bufferView"]]["byteOffset"]
            bau.daten[s2:s2 + 8] = struct.pack("<2f", -3e38, 3e38)
            start = js["bufferViews"][acc_aus["bufferView"]]["byteOffset"] + 8
            bau.daten[start:start + 4] = struct.pack("<f", 3e38)
        else:
            acc_aus["count"] = 4
        if fall != "zahl_passt_nicht":
            # float32 mal float32 laeuft in double nie ueber; erst das Ziel bis 1e300 tut es.
            js["accessors"][1]["max"] = [0.0, 1e300, 0.0]
    _nur_glberror(_anim_modell(tmp_path, fall, aendere, interp="CUBICSPLINE"), tmp_path)


def _meldung(pfad):
    with pytest.raises(glbbox.GlbError) as fehler:
        glbbox.szenenbox(pfad, up_axis="Z")
    return str(fehler.value)


def test_iv_ein_externer_puffer_wird_nie_als_nullen_gelesen(tmp_path):
    """Ein Schlüssel (die Zeitprüfung greift nicht): der Grund ist der Puffer, nicht die Zeiten."""
    bau = _Bau()
    b, _ = bau.vec3(((0, 0, 0), (1, 2, 3)))
    z, _ = bau.vec3(ZIEL_Y_100)
    ein, _ = bau.skalar([0.0])
    aus, _ = bau.skalar([3.0])
    mesh = {"primitives": [{"attributes": {"POSITION": b}, "targets": [{"POSITION": z}]}]}
    anim = [{"samplers": [{"input": ein, "output": aus, "interpolation": "STEP"}],
             "channels": [{"sampler": 0, "target": {"node": 0, "path": "weights"}}]}]
    js = bau.js([{"name": "H", "mesh": 0}], [mesh], anim)
    pfad = _schreibe(tmp_path, "gut", bau, js)
    assert _box(pfad)[1][1] == 302.0                               # Gegenprobe: lesbar
    js["buffers"][0]["uri"] = "anderswo.bin"
    (tmp_path / "anderswo.bin").write_bytes(bytes(bau.daten))
    pfad = tmp_path / "extern.gltf"
    pfad.write_text(json.dumps(js), encoding="utf-8")
    assert "nicht in dieser Datei" in _meldung(pfad)
    _nur_glberror(pfad, tmp_path)


def test_iv_der_ueberlauf_der_summe_nennt_die_morph_ziele(tmp_path):
    """Gewicht 1e300 mal Ziel 1e10: die Meldung sagt, dass die Summe der Morph-Ziele ueberlaeuft
    (nicht erst die Ecke im Weltraum)."""
    pfad, _js, _ = _morph(tmp_path, "ueber", [ZIEL_Y_100], mesh_w=[1.7e308])
    assert "Morph-Ziele" in _meldung(pfad) and "nicht endlich" in _meldung(pfad)
    pfad, _js, _ = _morph(tmp_path, "nan", [ZIEL_Y_100, ZIEL_Y_MINUS_100], mesh_w=[1.7e308, -1.7e308])
    assert "Morph-Ziele" in _meldung(pfad)


def test_iv_ziel_ohne_min_max_bleibt_glberror_auch_bei_gewicht_null(tmp_path):
    def aendere(js, _bau):
        js["animations"] = []
        del js["accessors"][1]["min"]
    _nur_glberror(_anim_modell(tmp_path, "ziel_ohne", aendere), tmp_path)


def test_iv_gegenprobe_das_unversehrte_modell_ist_messbar(tmp_path):
    """Damit die Fälle oben nicht aus einem anderen Grund rot sind."""
    for form, interp in (("glb", "LINEAR"), ("gltf", "LINEAR"), ("glb", "CUBICSPLINE")):
        pfad = _anim_modell(tmp_path, f"gut_{form}_{interp}", _keine, form=form, interp=interp)
        box = _box(pfad)
        assert box is not None and box[1][1] >= 302.0
        assert _durch_die_kette(pfad, "Y", tmp_path)["status"] != kette.STATUS_ABGELEHNT


# --------------------------------------------------------------------------------------
# (v) Satz 3 · 200 Zufallsmodelle gegen einen Gegenrechner mit echten Punkten
# --------------------------------------------------------------------------------------

ANZAHL_ZUFALL = 200
SAMEN_ZUFALL = 2026121937


def _zufallsmodell(rng, tmp, nummer):
    """Ein Modell mit echten Punkten. Returns ``(pfad, wahrheit, info)``; ``wahrheit`` sind
    die Daten des Gegenrechners (Python-Werte, auf float32 gerundet wie in der Datei)."""
    bau = _Bau()
    form = "glb" if nummer % 2 == 0 else "gltf"
    meshes, mesh_daten = [], []
    info = {"gewicht_ueber_1": False, "gewicht_negativ": False, "animiert": set(), "ziele_max": 0,
            "form": form, "knotengewicht": False, "normiert": False}
    for _m in range(rng.randint(1, 2)):
        anzahl_ziele = rng.choice((0, 1, 2, 2, 3, 3))
        prims, daten = [], []
        for _p in range(rng.randint(1, 2)):
            n_punkte = rng.randint(3, 6)
            basis = [[rng.uniform(-10, 10) for _ in range(3)] for _ in range(n_punkte)]
            b, basis = bau.vec3(basis)
            ziele = []
            for _z in range(anzahl_ziele):
                d = [[rng.uniform(-20, 20) if rng.random() < 0.8 else 0.0 for _ in range(3)]
                     for _ in range(n_punkte)]
                zi, d = bau.vec3(d)
                ziele.append((zi, d))
            prim = {"attributes": {"POSITION": b}}
            if anzahl_ziele:
                prim["targets"] = [{"POSITION": zi} for zi, _ in ziele]
            prims.append(prim)
            daten.append((basis, [d for _, d in ziele]))
        mesh = {"primitives": prims}
        if anzahl_ziele and rng.random() < 0.6:
            mesh["weights"] = [round(rng.uniform(-2, 3), 3) for _ in range(anzahl_ziele)]
        meshes.append(mesh)
        mesh_daten.append((anzahl_ziele, daten))
        info["ziele_max"] = max(info["ziele_max"], anzahl_ziele)

    n_knoten = rng.randint(1, 4)
    knoten, eltern = [], []
    for k in range(n_knoten):
        n = {"name": f"Z{nummer}_{k}", **_transform(rng)}
        if rng.random() < 0.8 or k == n_knoten - 1:
            n["mesh"] = rng.randrange(len(meshes))
            t = mesh_daten[n["mesh"]][0]
            if t and rng.random() < 0.3:
                n["weights"] = [round(rng.uniform(-2, 3), 3) for _ in range(t)]
                info["knotengewicht"] = True
        knoten.append(n)
        eltern.append(rng.randrange(k) if k and rng.random() < 0.6 else None)
    for k, e in enumerate(eltern):
        if e is not None:
            knoten[e].setdefault("children", []).append(k)

    animationen, anim_werte = [], {}               # Knoten → [je Ziel eine Liste erreichter Werte]
    for k, n in enumerate(knoten):
        t = mesh_daten[n["mesh"]][0] if "mesh" in n else 0
        if not t or rng.random() >= 0.45:
            continue
        for _a in range(rng.choice((1, 1, 2))):
            interp = rng.choice(("LINEAR", "STEP", "CUBICSPLINE"))
            schluessel = rng.randint(1, 5)
            zeiten = sorted(rng.sample(range(1, 400), schluessel))
            zeiten = [z / 40 for z in zeiten]
            ein, zeiten = bau.skalar(zeiten)
            erreicht = [[] for _ in range(t)]
            if interp == "CUBICSPLINE":
                roh = []
                for _s in range(schluessel):
                    roh += [rng.uniform(-5, 5) for _ in range(t)]          # Eingangstangenten
                    roh += [rng.uniform(-3, 4) for _ in range(t)]          # Werte
                    roh += [rng.uniform(-5, 5) for _ in range(t)]          # Ausgangstangenten
                aus, werte = bau.skalar(roh)
                for j in range(t):
                    v = [werte[s * 3 * t + t + j] for s in range(schluessel)]
                    a = [werte[s * 3 * t + j] for s in range(schluessel)]
                    b = [werte[s * 3 * t + 2 * t + j] for s in range(schluessel)]
                    erreicht[j] += v
                    for s in range(schluessel - 1):
                        dt = zeiten[s + 1] - zeiten[s]
                        erreicht[j] += [_hermite(v[s], b[s], v[s + 1], a[s + 1], dt, i / 64)
                                        for i in range(65)]
            else:
                art = rng.choice((5126, 5126, 5126, 5121, 5123, 5120, 5122))
                if art == 5126:
                    aus, werte = bau.skalar([rng.uniform(-3, 4) for _ in range(schluessel * t)])
                else:
                    grenze = {5121: (0, 255), 5123: (0, 65535), 5120: (-128, 127),
                              5122: (-32768, 32767)}[art]
                    aus, werte = bau.skalar([rng.randint(*grenze) for _ in range(schluessel * t)],
                                            art=art, normalized=True)
                    info["normiert"] = True
                for j in range(t):
                    erreicht[j] += [werte[s * t + j] for s in range(schluessel)]
            animationen.append({"samplers": [{"input": ein, "output": aus, "interpolation": interp}],
                                "channels": [{"sampler": 0, "target": {"node": k, "path": "weights"}}]})
            anim_werte.setdefault(k, [[] for _ in range(t)])
            for j in range(t):
                anim_werte[k][j] += erreicht[j]
            info["animiert"].add(interp)

    js = bau.js(knoten, meshes, animationen, form)
    js["scenes"] = [{"nodes": [k for k, e in enumerate(eltern) if e is None]}]
    pfad = _schreibe(tmp, f"zufall_{nummer}", bau, js, form)

    # Gegenrechner: je Knoten die Weltmatrix, die Gewichtsintervalle, die Punkte an den Ecken.
    punkte = []
    for k, n in enumerate(knoten):
        if "mesh" not in n:
            continue
        kette_k, e = [k], eltern[k]
        while e is not None:
            kette_k.append(e)
            e = eltern[e]
        welt = [1.0, 0, 0, 0, 0, 1.0, 0, 0, 0, 0, 1.0, 0, 0, 0, 0, 1.0]
        for j in reversed(kette_k):
            welt = _mal4(welt, _knoten_spalten(knoten[j]))
        t, daten = mesh_daten[n["mesh"]]
        ruhe = n.get("weights") or meshes[n["mesh"]].get("weights") or [0.0] * t
        bereiche = []
        for j in range(t):
            erreicht = [ruhe[j]] + (anim_werte[k][j] if k in anim_werte else [])
            bereiche.append((min(erreicht), max(erreicht)))
            info["gewicht_ueber_1"] |= max(erreicht) > 1.0
            info["gewicht_negativ"] |= min(erreicht) < 0.0
        for gewichte in itertools.product(*bereiche):
            for basis, ziele in daten:
                for v, p in enumerate(basis):
                    q = [p[i] + sum(w * d[v][i] for w, d in zip(gewichte, ziele)) for i in range(3)]
                    punkte.append(_punkt(welt, q))
    return pfad, punkte, info


def _zufallsmodelle(tmp):
    rng = random.Random(SAMEN_ZUFALL)
    for nummer in range(ANZAHL_ZUFALL):
        yield (nummer, *_zufallsmodell(rng, tmp, nummer))


def _ausserhalb(box, punkte):
    """Punkte, die nicht in der Box liegen (Toleranz für die Rundung der Rechnung)."""
    lo, hi = box
    raus = []
    for p in punkte:
        for i in range(3):
            tol = 1e-6 + 1e-9 * abs(p[i])
            if p[i] < lo[i] - tol or p[i] > hi[i] + tol:
                raus.append((i, p[i], lo[i], hi[i]))
                break
    return raus


def test_satz3_die_box_enthaelt_jede_punktwolke_des_gegenrechners(tmp_path):
    zu_klein, faelle = [], 0
    for nummer, pfad, punkte, _info in _zufallsmodelle(tmp_path):
        box = _box(pfad)
        assert box is not None, nummer
        raus = _ausserhalb(box, punkte)
        faelle += len(punkte)
        if raus:
            zu_klein.append((nummer, len(raus), raus[0]))
    assert faelle > 10_000, faelle
    assert not zu_klein, (f"zu klein gemessen: {len(zu_klein)} von {ANZAHL_ZUFALL} Modellen, "
                          f"zuerst {zu_klein[:3]}")


def test_satz3_der_erzeuger_deckt_was_er_verspricht(tmp_path):
    zaehler = {"ueber_1": 0, "negativ": 0, "LINEAR": 0, "STEP": 0, "CUBICSPLINE": 0, "glb": 0,
               "gltf": 0, "mehrere_ziele": 0, "knotengewicht": 0, "normiert": 0}
    for _n, _pfad, _punkte, info in _zufallsmodelle(tmp_path):
        zaehler["ueber_1"] += info["gewicht_ueber_1"]
        zaehler["negativ"] += info["gewicht_negativ"]
        for art in info["animiert"]:
            zaehler[art] += 1
        zaehler[info["form"]] += 1
        zaehler["mehrere_ziele"] += info["ziele_max"] >= 2
        zaehler["knotengewicht"] += info["knotengewicht"]
        zaehler["normiert"] += info["normiert"]
    assert zaehler["glb"] == zaehler["gltf"] == ANZAHL_ZUFALL // 2
    assert min(zaehler.values()) >= 20, zaehler


def test_satz3_die_zufallsmodelle_sind_stabil(tmp_path):
    laeufe = []
    for name in ("a", "b"):
        (tmp_path / name).mkdir()
        laeufe.append([p.read_bytes() for _n, p, _pk, _i in _zufallsmodelle(tmp_path / name)])
    assert laeufe[0] == laeufe[1] and len(set(laeufe[0])) == ANZAHL_ZUFALL


# --------------------------------------------------------------------------------------
# (vi) Runde 2 · M1 aus G-A1237 R1: Zahlen mit sehr vielen Stellen
# --------------------------------------------------------------------------------------
# M1: ``_bytes`` warf bei ``byteOffset``/``byteLength`` mit 4300 Stellen ValueError («Exceeds the
#     limit (4300 digits) for integer string conversion») statt GlbError, auch durch die Kette.
#     Die Ursache sitzt beim Lesen: Python wandelt eine Ganzzahl mit mehr als 4300 Stellen nicht in
#     Text, und jede Meldung, die so eine Zahl nennt, wirft ValueError.
# Entscheid der Steuerung (A1237 Runde 2): ``json.loads`` bekommt ein ``parse_int``, das Ganzzahlen
#     mit mehr als 20 Stellen als GlbError ablehnt; ausserdem gilt fuer jeden Index, Offset und
#     jede Laenge (``_ganz``) eine Obergrenze, bevor damit gelesen oder gerechnet wird.
# Eine Ganzzahl mit tausenden Stellen laesst sich nicht mit ``json.dumps`` schreiben (dieselbe
# Grenze); die Proben setzen einen Platzhalter und tauschen ihn im JSON-Text gegen die Ziffern.

PLATZHALTER = "@@ZAHL@@"


def _roh_mit_ziffern(js, stellen):
    """Das JSON als Text, der Platzhalter ersetzt durch eine Ganzzahl mit ``stellen`` Neunern."""
    return json.dumps(js).replace(f'"{PLATZHALTER}"', "9" * stellen)


def _schreibe_roh(tmp, name, text, daten, form):
    if form == "gltf":
        pfad = tmp / f"{name}.gltf"
        pfad.write_text(text, encoding="utf-8")
        return pfad
    roh = text.encode("utf-8")
    roh += b" " * (-len(roh) % 4)
    daten = bytes(daten) + b"\0" * (-len(daten) % 4)
    pfad = tmp / f"{name}.glb"
    pfad.write_bytes(struct.pack("<4sII", b"glTF", 2, 12 + 8 + len(roh) + 8 + len(daten))
                     + struct.pack("<II", len(roh), 0x4E4F534A) + roh
                     + struct.pack("<II", len(daten), 0x004E4942) + daten)
    return pfad


def _reiches_modell(form="glb"):
    """Ein gueltiges Modell, das jede Art Zahl traegt, die ein glTF traegt: Matrix, Verschiebung,
    Drehung, Skalierung, Gewichte, min/max, Accessor- und Ansichtsfelder, Schrittweite, sparse,
    Animation, Instanzen und ``extras``. Returns ``(js, daten)``."""
    bau = _Bau()
    b, _ = bau.vec3(((0, 0, 0), (1, 2, 3)))
    z, _ = bau.vec3(ZIEL_Y_100)
    inst, _ = bau.vec3(((5, 0, 0), (9, 0, 0)))
    ein, _ = bau.skalar([0.0, 1.0, 2.0])
    aus, _ = bau.skalar([0.5, 2.5, 1.0], stride=12, offset=8)
    idx = bau._view(struct.pack("<H", 2))
    wert = bau._view(struct.pack("<f", 3.5))
    bau.accs[aus]["sparse"] = {"count": 1, "indices": {"bufferView": idx, "componentType": 5123},
                               "values": {"bufferView": wert}}
    meshes = [{"primitives": [{"attributes": {"POSITION": b}, "targets": [{"POSITION": z}]}],
               "weights": [0.0]},
              {"primitives": [{"attributes": {"POSITION": b}}]}]
    knoten = [
        {"name": "Wurzel", "translation": [1.0, 2.0, 3.0], "rotation": [0.0, 0.0, 0.0, 1.0],
         "scale": [1.0, 1.0, 1.0], "children": [1, 2], "extras": {"ganz": 7, "kommazahl": 1.5}},
        {"name": "Haus", "mesh": 0, "weights": [0.5],
         "matrix": [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]},
        {"name": "Steine", "mesh": 1,
         "extensions": {glbbox.EXT_INSTANZEN: {"attributes": {"TRANSLATION": inst}}}},
    ]
    anim = [{"samplers": [{"input": ein, "output": aus, "interpolation": "LINEAR"}],
             "channels": [{"sampler": 0, "target": {"node": 1, "path": "weights"}}]}]
    js = bau.js(knoten, meshes, anim, form)
    js["asset"]["extras"] = {"jahr": 2026}
    return js, bytes(bau.daten)


def _zahlenblaetter(js, pfad=()):
    """Jeder Weg zu einer Zahl (int oder float, nie bool) im JSON: das sind die Stellen, an
    denen ein glTF Zahlen traegt."""
    if isinstance(js, dict):
        for k, v in js.items():
            yield from _zahlenblaetter(v, pfad + (k,))
    elif isinstance(js, list):
        for i, v in enumerate(js):
            yield from _zahlenblaetter(v, pfad + (i,))
    elif type(js) in (int, float):
        yield pfad


def _setze_pfad(js, pfad, wert):
    ziel = js
    for k in pfad[:-1]:
        ziel = ziel[k]
    ziel[pfad[-1]] = wert


def test_vi_das_reiche_modell_ist_messbar_und_traegt_jede_art_zahl(tmp_path):
    """Gegenprobe: ohne Ziffernflut misst das Modell, und die Blaetter sind vielfaeltig genug."""
    for form in ("glb", "gltf"):
        js, daten = _reiches_modell(form)
        pfad = _schreibe_roh(tmp_path, f"reich_{form}", json.dumps(js), daten, form)
        assert _box(pfad)[1][1] > 350.0                    # 2 (Basis) + 3,5 mal 100 + Verschiebung 2
        assert _durch_die_kette(pfad, "Y", tmp_path)["status"] != kette.STATUS_ABGELEHNT
    blaetter = list(_zahlenblaetter(js))
    namen = {str(p[-1]) if not isinstance(p[-1], int) else str(p[-2]) for p in blaetter}
    for erwartet in ("matrix", "translation", "rotation", "scale", "weights", "min", "max",
                     "count", "byteOffset", "byteLength", "byteStride", "componentType",
                     "buffer", "bufferView", "sampler", "input", "output", "node", "mesh",
                     "children", "indices", "values", "sparse", "scene", "nodes", "POSITION",
                     "TRANSLATION", "ganz", "kommazahl", "jahr"):
        assert erwartet in namen or any(erwartet in map(str, p) for p in blaetter), erwartet
    assert len(blaetter) > 100


@pytest.mark.parametrize("form", ("glb", "gltf"))
def test_vi_eine_ganzzahl_mit_21_stellen_ergibt_an_jeder_stelle_glberror(tmp_path, form):
    """Satz: an jeder Stelle, an der das glTF Zahlen traegt, ergibt eine 21-stellige Ganzzahl
    GlbError (auf jedem Weg und in der Kette). Die Gegenprobe zu 20 Stellen steht unten."""
    js0, daten = _reiches_modell(form)
    blaetter = list(_zahlenblaetter(js0))
    assert len(blaetter) > 100
    for nr, pfad_im_js in enumerate(blaetter):
        js, _ = _reiches_modell(form)
        _setze_pfad(js, pfad_im_js, PLATZHALTER)
        pfad = _schreibe_roh(tmp_path, f"zahl{nr}", _roh_mit_ziffern(js, 21), daten, form)
        try:
            _nur_glberror(pfad, tmp_path)
        except BaseException as e:                       # welche Stelle, nicht nur dass
            raise AssertionError(f"Stelle {pfad_im_js}: {type(e).__name__}: {str(e)[:200]}") from e


STELLEN_M1 = {
    "view_byteOffset_und_byteLength": (("bufferViews", 4, "byteOffset"), ("bufferViews", 4, "byteLength")),
    "view_byteStride": (("bufferViews", 4, "byteStride"),),
    "accessor_count": (("accessors", 4, "count"),),
    "accessor_byteOffset": (("accessors", 4, "byteOffset"),),
    "sparse_count": (("accessors", 4, "sparse", "count"),),
    "sparse_indices_byteOffset": (("accessors", 4, "sparse", "indices", "byteOffset"),),
    "sparse_values_byteOffset": (("accessors", 4, "sparse", "values", "byteOffset"),),
    "puffer_byteLength": (("buffers", 0, "byteLength"),),
    "bufferView_index": (("accessors", 4, "bufferView"),),
    "accessor_index": (("animations", 0, "samplers", 0, "output"),),
    "knoten_index": (("animations", 0, "channels", 0, "target", "node"),),
}


@pytest.mark.parametrize("stellen", (4300, 4301, 5000))
@pytest.mark.parametrize("fall", sorted(STELLEN_M1))
@pytest.mark.parametrize("form", ("glb", "gltf"))
def test_vi_m1_zahlen_mit_tausenden_stellen_ergeben_glberror_nie_valueerror(tmp_path, fall, stellen,
                                                                           form):
    """Der Fall M1 aus der Gegenlesung (4300 Stellen in byteOffset und byteLength) und seine
    Nachbarn: jede Stelle, die ein Sampler liest. Am Stand von Runde 1 ValueError."""
    js, daten = _reiches_modell(form)
    for pfad_im_js in STELLEN_M1[fall]:
        _setze_pfad(js, pfad_im_js, PLATZHALTER)
    pfad = _schreibe_roh(tmp_path, "m1", _roh_mit_ziffern(js, stellen), daten, form)
    _nur_glberror(pfad, tmp_path)


def test_vi_m1_die_nachgefahrene_meldung_der_gegenlesung(tmp_path):
    """Genau die Datei aus der Gegenlesung: Gewichts-Sampler, bufferView mit byteOffset und
    byteLength von je 4300 Ziffern (t1_grosse_zahl.py)."""
    js, daten = _reiches_modell("glb")
    js["bufferViews"][4]["byteOffset"] = PLATZHALTER
    js["bufferViews"][4]["byteLength"] = PLATZHALTER
    pfad = _schreibe_roh(tmp_path, "t1", _roh_mit_ziffern(js, 4300), daten, "glb")
    for weg, aufruf in _wege_alle(pfad):
        with pytest.raises(glbbox.GlbError):
            aufruf()
    gelesen = glbbox.knotenboxen(*glbbox.lies_gltf_json(pfad, mit_bin=True))
    assert gelesen["ohne_grenzen"] == ["Haus"] and "Haus" in gelesen["maengel"][0]
    satz = _meldung(pfad)                       # ein Satz, kein ValueError, nie die ganze Zahl
    assert "Haus" in satz and len(satz) < 400, satz


def _wege_alle(pfad):
    return (("szenenbox Y", lambda: glbbox.szenenbox(pfad, up_axis="Y")),
            ("szenenbox Z", lambda: glbbox.szenenbox(pfad, up_axis="Z")),
            ("bauwerksbox Y", lambda: glbbox.bauwerksbox(pfad, up_axis="Y")),
            ("bauwerksbox Z", lambda: glbbox.bauwerksbox(pfad, up_axis="Z")))


@pytest.mark.parametrize("form", ("glb", "gltf"))
def test_vi_20_stellen_sind_noch_lesbar_wo_keiner_sie_braucht(tmp_path, form):
    """Gegenprobe: die Grenze ist nicht zu breit. Eine Ganzzahl mit genau 20 Stellen in einem
    Feld, das niemand liest (extras), laesst das Modell messbar, mit und ohne Vorzeichen; mit
    21 Stellen ist es ein ``_Gelesen`` und wird nicht gemessen."""
    js, daten = _reiches_modell(form)
    js["nodes"][0]["extras"]["ganz"] = PLATZHALTER
    for vorzeichen in ("", "-"):
        text = _roh_mit_ziffern(js, 20).replace("9" * 20, vorzeichen + "9" * 20, 1)
        pfad = _schreibe_roh(tmp_path, f"zwanzig{vorzeichen}", text, daten, form)
        gelesen = glbbox.lies_gltf_json(pfad)
        assert type(gelesen) is dict
        assert gelesen["nodes"][0]["extras"]["ganz"] == int(vorzeichen + "9" * 20)
        assert _box(pfad) is not None
        text = _roh_mit_ziffern(js, 21).replace("9" * 21, vorzeichen + "9" * 21, 1)
        pfad = _schreibe_roh(tmp_path, f"einundzwanzig{vorzeichen}", text, daten, form)
        gelesen = glbbox.lies_gltf_json(pfad)
        assert type(gelesen).__name__ == "_Gelesen" and isinstance(gelesen, dict)
        assert gelesen["nodes"][0]["extras"]["ganz"] == (-math.inf if vorzeichen else math.inf)
        assert "Ganzzahl mit mehr als 20 Stellen" in _meldung(pfad)
        _nur_glberror(pfad, tmp_path)


def test_vi_der_satz_des_knotens_geht_dem_satz_der_datei_vor(tmp_path):
    """Die A1231-Proben verlangen fuer ein riesiges ``min``/``max`` den Satz mit «min/max» und dem
    Knotennamen. Steht zugleich eine zu grosse Zahl in einem Feld, das niemand liest, gilt dieser
    Satz; steht sie nur dort, der der Datei."""
    js, daten = _reiches_modell("glb")
    js["nodes"][0]["extras"]["ganz"] = PLATZHALTER
    js["accessors"][0]["max"][0] = PLATZHALTER                     # Basis des Hauses: min/max
    pfad = _schreibe_roh(tmp_path, "beides", _roh_mit_ziffern(js, 401), daten, "glb")
    satz = _meldung(pfad)
    assert "min/max" in satz or "max[0]" in satz or "keine endliche Zahl" in satz, satz
    assert "'Haus'" in satz and "Ganzzahl mit mehr als" not in satz, satz
    js, daten = _reiches_modell("glb")
    js["nodes"][0]["extras"]["ganz"] = PLATZHALTER
    pfad = _schreibe_roh(tmp_path, "nur_extras", _roh_mit_ziffern(js, 401), daten, "glb")
    assert "Ganzzahl mit mehr als 20 Stellen" in _meldung(pfad)


@pytest.mark.parametrize("fall", ("view_byteOffset", "accessor_byteOffset", "stride", "sparse_offset"))
def test_vi_20_stellen_an_einem_offset_ergeben_glberror(tmp_path, fall):
    """Die Obergrenze in ``_ganz``: 20 Ziffern passen durch das Lesen, nie durch die Pruefung."""
    js, daten = _reiches_modell("glb")
    stelle = {"view_byteOffset": ("bufferViews", 4, "byteOffset"),
              "accessor_byteOffset": ("accessors", 4, "byteOffset"),
              "stride": ("bufferViews", 4, "byteStride"),
              "sparse_offset": ("accessors", 4, "sparse", "indices", "byteOffset")}[fall]
    _setze_pfad(js, stelle, PLATZHALTER)
    pfad = _schreibe_roh(tmp_path, "zwanzig_offset", _roh_mit_ziffern(js, 20), daten, "glb")
    assert glbbox.lies_gltf_json(pfad)                         # gelesen wird es
    _nur_glberror(pfad, tmp_path)                              # gemessen nicht


def test_vi_ganz_hat_eine_obergrenze_und_nennt_nie_die_ganze_zahl():
    """Die Einheit: ``_ganz`` lehnt ab, was ueber der Grenze liegt, und eine Zahl jenseits der
    Umwandlungsgrenze von Python ergibt GlbError statt ValueError in der Meldung."""
    assert glbbox._ganz(5, "x") == 5
    assert glbbox._ganz(glbbox.GRENZE_BYTES, "x") == glbbox.GRENZE_BYTES
    for schlecht in (glbbox.GRENZE_BYTES + 1, 10 ** 20, -1, True, 1.0, "3", None, 10 ** 4300,
                     -10 ** 4300):
        with pytest.raises(glbbox.GlbError) as fehler:
            glbbox._ganz(schlecht, "Feld")
        assert len(str(fehler.value)) < 300
    with pytest.raises(glbbox.GlbError):
        glbbox._ganz(11, "Feld", hoechstens=10)
    assert glbbox._ganz(10, "Feld", hoechstens=10) == 10


def test_vi_ein_verweis_mit_tausenden_stellen_aus_python_ergibt_glberror():
    """Auch ein Aufrufer, der das ``js`` selbst baut (kein JSON-Text, kein parse_int), bekommt
    GlbError: die Meldung nennt eine solche Zahl nie in voller Laenge."""
    gross = 10 ** 4300
    js = {"accessors": [{}], "meshes": [{}], "nodes": [{"mesh": gross}], "scenes": [{"nodes": [gross]}]}
    with pytest.raises(glbbox.GlbError):
        glbbox._eintrag(js, "accessors", gross, "Probe")
    with pytest.raises(glbbox.GlbError):
        glbbox.knotenboxen(js)
    js = {"accessors": [{}], "meshes": [{}], "nodes": [{"mesh": gross}], "scenes": [{"nodes": [0]}]}
    gelesen = glbbox.knotenboxen(js)
    assert gelesen["knoten"] == [] and gelesen["ohne_grenzen"] == [""]
    with pytest.raises(glbbox.GlbError):
        glbbox._zahlen([gross], 1, "Feld")
    with pytest.raises(glbbox.GlbError):
        glbbox._gewichtsliste([gross], "Feld")
