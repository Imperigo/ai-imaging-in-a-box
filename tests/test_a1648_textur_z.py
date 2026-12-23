"""A1648 «Backstein liegt auch bei Z waagrecht»: dieselbe Geometrie zeigt mit Y und mit Z oben dieselbe Textur.

Der Blender-Schritt legt die Texturen nach den Koordinaten der Körper. Bei einer Datei mit Z oben standen die nach dem
Drehen quer, und der Backstein lief senkrecht. Gefahren wird der Weg des Produkts, ``seams.glb_zu_multipass`` mit
echtem Blender. Ohne Blender wird nur der Quelltext geprüft.
"""
from __future__ import annotations

import ast
import json
import math
import struct

import pytest
from test_a1197_z_oben import SZENE_Y_OBEN, _schreibe, _z_oben
from test_multipass import ohne_blender

from aiimaging import abholer, materialwahl, seams
from aiimaging.bildlesen import lies_png_luminanz

T = [[1, 0, 0, 0], [0, 0, -1, 0], [0, 1, 0, 0], [0, 0, 0, 1]]      # Y oben → Z oben: (x, y, z) → (x, −z, y)
T_ZURUECK = [list(z) for z in zip(*T, strict=True)]
SICHT = {"auge": [17.0, -26.0, 9.0], "blick_auf": [5.0, -4.0, 4.0]}


# -------------------------------------------------------------------------------- Eine Datei, beide Hochachsen
def _mal(a, b):
    return [[sum(a[i][k] * b[k][j] for k in range(4)) for j in range(4)] for i in range(4)]


def _lage(ort=(0, 0, 0), *, um_y=0, um_x=0, mass=(1, 1, 1)):
    c, s = math.cos(math.radians(um_y)), math.sin(math.radians(um_y))
    e, f = math.cos(math.radians(um_x)), math.sin(math.radians(um_x))
    m = _mal([[c, 0, s, 0], [0, 1, 0, 0], [-s, 0, c, 0], [0, 0, 0, 1]],
             [[1, 0, 0, 0], [0, e, -f, 0], [0, f, e, 0], [0, 0, 0, 1]])
    m = _mal(m, [[mass[0], 0, 0, 0], [0, mass[1], 0, 0], [0, 0, mass[2], 0], [0, 0, 0, 1]])
    return [[*m[i][:3], ort[i]] if i < 3 else m[i] for i in range(4)]


def _quader(lo, hi):
    """Sechs Seiten mit eigenen Ecken und Normalen, Y oben."""
    ecken, normalen, dreiecke = [], [], []
    for achse in range(3):
        u, v = (achse + 1) % 3, (achse + 2) % 3
        for seite in (0, 1):
            n = len(ecken)
            for a, b in ((0, 0), (1, 0), (1, 1), (0, 1)):
                p = [0.0] * 3
                p[achse], p[u], p[v] = (lo, hi)[seite][achse], (lo, hi)[a][u], (lo, hi)[b][v]
                ecken.append(p)
                normalen.append([(1.0 if seite else -1.0) if k == achse else 0.0 for k in range(3)])
            folge = (0, 1, 2, 0, 2, 3) if seite else (0, 2, 1, 0, 3, 2)
            dreiecke += [n + k for k in folge]
    return ecken, normalen, dreiecke


#: Netz 0 ist die Wand, 1 der Boden, 2 ein Pfosten für mehrere Plätze, 3 einer mit Formziel und gebogenen Normalen,
#: 4 einer mit Haut.
STOFFE = ("Putz", "Belag", "Pfosten", "Pfosten mit Ziel", "Pfosten mit Haut")
NETZE = [((0, 0, 0), (10, 6, 7)), ((-12, -0.4, -12), (22, 0, 16)), *[((0, 0, 0), (0.8, 3, 1.4))] * 3]
ZIEL = (1.5, 1.0, 2.0)              # so weit schiebt das Formziel die oberen Ecken


def _k(name, netz=None, lage=None, kinder=(), licht=False, fahrt=None, haut=False, einzeln=None):
    return {"name": name, "netz": netz, "lage": lage or _lage(), "kinder": list(kinder), "licht": licht,
            "fahrt": fahrt, "haut": haut, "einzeln": einzeln}


def _einfach():
    return [_k("Boden", 1), _k("Haus", 0)]


def _verschachtelt():
    """Gruppen, gedreht und verschoben, dazu Körper unter Körpern."""
    fenster = _k("Fenster", 2, _lage((2, 1.5, 6.5), um_y=20))
    return [_k("Boden", 1), _k("Grundstück", None, _lage((1, 0, -1), um_y=-15), [
        _k("Haus", 0, _lage((0, 0, 0), um_y=10), [_k("Rahmen", None, _lage((1, .5, .5), um_x=8), [fenster]),
                                                _k("Anbau", 2, _lage((10, 0, 2), mass=(4, 1, 2)))])])]


def _mehrfach():
    """Ein Netz an fünf Plätzen, je anders gelegt."""
    return [_k("Boden", 1), *(_k(f"Stütze {n}", 2, lage) for n, lage in enumerate((
        _lage((0, 0, 4)), _lage((3, 0, 4), um_y=30), _lage((6, 0, 4), mass=(1, 2, 1)),
        _lage((9, 1, 4), um_x=25), _lage((3, 3.2, 4), um_y=70, um_x=-20))))]


def _gespiegelt():
    """Gespiegelt in jeder Achse und ungleich skaliert, auch unter einer gespiegelten Gruppe."""
    return [_k("Boden", 1), _k("Haus", 0, _lage((9, 0, 0), mass=(-0.8, 1, 0.6))),
            _k("Unten", 2, _lage((-3, 3, 5), mass=(2, -1, 1))), _k("Tief", 2, _lage((0, 0, 8), mass=(1.5, 1.2, -1))),
            _k("Gruppe", None, _lage((13, 0, 0), um_y=25, mass=(-1, 1, 1)),
               [_k("Innen", 2, _lage((0, 0, 3), um_y=-40, mass=(1, 1.7, -2)))])]


def _mit_licht():
    """Ein Strahler steckt in der Datei, einmal frei und einmal unter dem Haus."""
    return [_k("Boden", 1), _k("Haus", 0, kinder=[_k("Strahler B", lage=_lage((-3, 5, 11), um_x=-40, um_y=-35),
                                                     licht=True)]),
            _k("Strahler A", lage=_lage((14, 7, 10), um_y=60, um_x=-30), licht=True)]


def _bewegt():
    """Eine gespeicherte Bewegung setzt die Lage beim Auswerten neu, bei einem freien Körper und in einer Gruppe."""
    return [_k("Boden", 1), _k("Haus", 0, fahrt=((-1, 0, 1), 15)),
            _k("Gruppe", None, _lage((1, 0, 0), um_y=10), [_k("Tor", 2, fahrt=((5, 0, 14), 35))])]


def _flachgedrueckt():
    """Ein Massstab von 0 löscht eine Richtung, die Lage bleibt. Das Teil steht am Rand und bestimmt die Box."""
    return [_k("Boden", 1), _k("Haus", 0), _k("Frei", 2, einzeln=((23, 0, 4), 30, (1.5, 2, 0))),
            _k("Gruppe", None, _lage((0, 0, 0), um_y=-20),
               [_k("Innen", 2, einzeln=((-17, 0, 6), 35, (0, 3, 2)))])]


def _knochen():
    """Ein Skelett mit Haut, ein Knochen trägt dazu einen Körper."""
    return [_k("Boden", 1), _k("Haut", 4, haut=True),
            _k("Knochen", None, _lage((3, 0, 5), um_y=25, um_x=10), [_k("Am Knochen", 2, _lage((4, 0, 1), um_y=20))])]


def _formziel():
    return [_k("Boden", 1), _k("Pfosten", 3, _lage((2, 0, 4), um_y=20)), _k("Zweiter", 3, _lage((6, 0, 4)))]


SZENEN = {"einfach": _einfach, "verschachtelt": _verschachtelt, "mehrfach": _mehrfach, "gespiegelt": _gespiegelt,
          "mit_licht": _mit_licht, "bewegt": _bewegt, "formziel": _formziel,
          "flachgedrueckt": _flachgedrueckt, "knochen": _knochen}


def _datei(pfad, szene, achse):
    """Mit Z sind Ecken, Normalen und jede Lage umgeschrieben, wie es ein Programm mit Z oben täte."""
    z = achse == "Z"
    daten, accessors, views, meshes, nodes, bilder = b"", [], [], [], [], {"channels": [], "samplers": []}

    def lege(werte, form, art, **mehr):
        nonlocal daten
        roh = struct.pack(f"<{len(werte)}{form}", *werte)
        views.append({"buffer": 0, "byteOffset": len(daten), "byteLength": len(roh)})
        accessors.append({"bufferView": len(views) - 1, "componentType": {"f": 5126, "H": 5123, "B": 5121}[form],
                          "count": len(werte) // {"MAT4": 16, "VEC4": 4, "VEC3": 3, "SCALAR": 1}[art],
                          "type": art, **mehr})
        daten += roh + b"\0" * (-len(roh) % 4)
        return len(accessors) - 1

    def um(p):
        return [p[0], -p[2], p[1]] if z else list(p)

    def grenzen(punkte):
        return {w: [float(f(p[i] for p in punkte)) for i in range(3)] for w, f in (("min", min), ("max", max))}

    for lo, hi in NETZE:
        ecken, normalen, dreiecke = _quader(lo, hi)
        if len(meshes) == 3:
            normalen = [[n[i] + (.4, .6, .2)[i] for i in range(3)] for n in normalen]
            normalen = [[a / math.hypot(*n) for a in n] for n in normalen]
        ziel = [um(ZIEL if p[1] > lo[1] else (0, 0, 0)) for p in ecken]
        ecken, normalen = [um(p) for p in ecken], [um(p) for p in normalen]
        meshes.append({"name": f"Netz {len(meshes)}", "primitives": [{"material": len(meshes), "attributes": {
            "POSITION": lege([c for p in ecken for c in p], "f", "VEC3", **grenzen(ecken)),
            "NORMAL": lege([c for p in normalen for c in p], "f", "VEC3")},
            "indices": lege(dreiecke, "H", "SCALAR")}]})
    meshes[3]["primitives"][0]["targets"] = [{"POSITION": lege([c for p in ziel for c in p], "f", "VEC3",
                                                               **grenzen(ziel))}]
    meshes[3]["weights"] = [0.7]
    meshes[4]["primitives"][0]["attributes"].update(JOINTS_0=lege([0] * 96, "B", "VEC4"),
                                                    WEIGHTS_0=lege([1.0, 0.0, 0.0, 0.0] * 24, "f", "VEC4"))

    def knoten(k):
        m = k["lage"]
        if z:                          # ein Strahler leuchtet entlang seiner eigenen Achse, sie wird nicht umbenannt
            m = _mal(T, m) if k["licht"] else _mal(_mal(T, m), T_ZURUECK)
        neu = {"name": k["name"], "matrix": [m[r][s] for s in range(4) for r in range(4)]}
        if k["netz"] is not None:
            neu["mesh"] = k["netz"]
        if k["haut"]:
            neu["skin"] = 0
        if k["licht"]:
            neu["extensions"] = {"KHR_lights_punctual": {"light": 0}}
        nodes.append(neu)
        nr = len(nodes) - 1
        if k["einzeln"]:               # Lage, Drehung und Massstab einzeln, wie es die meisten Programme schreiben
            del neu["matrix"]
            ort, grad, (mx, my, mz) = k["einzeln"]
            halb = math.radians(grad) / 2
            neu.update(translation=um(ort), rotation=[*um((0, math.sin(halb), 0)), math.cos(halb)],
                       scale=[mx, mz, my] if z else [mx, my, mz])
        if k["fahrt"]:                 # sie gilt statt der Lage und führt danach weit weg
            del neu["matrix"]
            ort, grad = k["fahrt"]
            wege, drehungen = [], []
            for weiter, mehr in (((0, 0, 0), 0), ((3, 2, -4), 50)):
                halb = math.radians(grad + mehr) / 2
                wege += um([a + b for a, b in zip(ort, weiter, strict=True)])
                drehungen += [*um((0, math.sin(halb), 0)), math.cos(halb)]
            wohin = {"translation": (wege, "VEC3"), "rotation": (drehungen, "VEC4")}
            zeit = lege([0.0, 1.0], "f", "SCALAR", min=[0.0], max=[1.0])
            bilder["channels"] += [{"sampler": len(bilder["samplers"]) + i, "target": {"node": nr, "path": weg}}
                                   for i, weg in enumerate(wohin)]
            bilder["samplers"] += [{"input": zeit, "output": lege(w, "f", art)}
                                   for w, art in wohin.values()]
        if k["kinder"]:
            neu["children"] = [knoten(c) for c in k["kinder"]]
        return nr

    bindung = lege([1.0, 0, 0, 0, 0, 1.0, 0, 0, 0, 0, 1.0, 0, 0, 0, 0, 1.0], "f", "MAT4")
    wurzeln = [knoten(k) for k in szene()]
    js = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": wurzeln}], "nodes": nodes, "meshes": meshes,
          "materials": [{"name": n} for n in STOFFE], "accessors": accessors, "bufferViews": views,
          "buffers": [{"byteLength": len(daten)}]}
    if bilder["channels"]:
        js["animations"] = [bilder]
    gelenk = [i for i, n in enumerate(nodes) if n["name"] == "Knochen"]
    if gelenk:
        js["skins"] = [{"joints": gelenk, "inverseBindMatrices": bindung}]
    if any("extensions" in n for n in nodes):
        js["extensionsUsed"] = ["KHR_lights_punctual"]
        js["extensions"] = {"KHR_lights_punctual": {"lights": [{
            "type": "spot", "color": [1, .4, .2], "intensity": 90000,
            "spot": {"innerConeAngle": .2, "outerConeAngle": .35}}]}}
    text = json.dumps(js).encode()
    text += b" " * (-len(text) % 4)
    pfad.write_bytes(struct.pack("<III", 0x46546C67, 2, 28 + len(text) + len(daten))
                     + struct.pack("<I", len(text)) + b"JSON" + text
                     + struct.pack("<I", len(daten)) + b"BIN\0" + daten)
    return pfad


# -------------------------------------------------------------------------------- Texturen, Lauf, Vergleich
def _karten(ordner, kennung):
    """Mauerwerk mit einem hellen Stein: Zeilen, Spalten und Richtung sind im Bild zu unterscheiden."""
    from PIL import Image, ImageDraw
    karten = {}
    for karte in materialwahl.KARTEN_PFLICHT:
        bild = Image.new("RGB", (256, 128 if kennung == "sichtbeton-schalungsglatt" else 256), (235, 235, 225))
        stift = ImageDraw.Draw(bild)
        for zeile in range(bild.height // 32):
            for x in range(-32 * (zeile % 2), 256, 64):
                stift.rectangle([x + 3, zeile * 32 + 3, x + 60, zeile * 32 + 28],
                                fill=(250, 210, 40) if (zeile, x) == (1, 32) else (120, 35 + zeile * 6, 25))
        karten[karte] = str(ordner / f"{kennung}_{karte}.png")
        bild.save(karten[karte])
    return karten


def _bestellung(ordner, kennung, **mehr):
    wahl = {"id": kennung, "massstab_m": 3.0, "relief": 0.4, "karten": _karten(ordner, kennung),
            "fugen": materialwahl.BIBLIOTHEK[kennung].get("fugen"), **mehr}
    if wahl["fugen"]:                      # breitere Latten, damit sie im kleinen Bild zu zählen sind
        wahl["fugen"] = {"latte_m": 0.7, "fuge_m": 0.3, "dunkel": 0.25}
    datei = ordner / "materialien.json"
    datei.write_text(json.dumps({"schema": abholer.MATERIALWAHL_SCHEMA, "arten": {},
                                 "je_material": dict.fromkeys(STOFFE, wahl)}), encoding="utf-8")
    return datei


@pytest.fixture(scope="module")
def lauf(tmp_path_factory):
    """``lauf(szene, achse, textur)``: ein Lauf durch Blender, je Fall nur einmal."""
    fertig = {}

    def fahre(szene, achse, textur=None, **mehr):
        schluessel = (szene, achse, textur, repr(sorted(mehr.items())))
        if schluessel not in fertig:
            ort = tmp_path_factory.mktemp("lauf")
            wahl = {"materialien_json": _bestellung(ort, textur, **mehr)} if textur else {}
            fertig[schluessel] = seams.glb_zu_multipass(_datei(ort / "m.glb", SZENEN[szene], achse), ort / "aus",
                                                        up_axis=achse, aufloesung=160, samples=8, **SICHT, **wahl)
        return fertig[schluessel]
    return fahre


def _abweichung(a, b, feld):
    """Der Anteil der Punkte, die um mehr als vier Stufen von 255 abweichen."""
    x, y = (lies_png_luminanz(b_[feld]) for b_ in (a, b))
    assert x[1:] == y[1:] and len(set(x[0])) > 2, "beide gleich gross, und das Bild zeigt etwas"
    return sum(abs(p - q) > 4 / 255 for p, q in zip(x[0], y[0], strict=True)) / len(x[0])


def _gleich(y, z):
    for feld in ("beauty_png", "depth_png", "material_id_png"):
        assert _abweichung(y, z, feld) <= 0.002, feld
    for p, q in zip(y["bbox"], z["bbox"], strict=True):
        assert p == pytest.approx(q, abs=1e-4)


# ------------------------------------------------------------------------------------- Satz 1
@ohne_blender
@pytest.mark.parametrize("textur", materialwahl.BIBLIOTHEK)
def test_jede_textur_liegt_mit_z_wie_mit_y(lauf, textur):
    y, z = lauf("einfach", "Y", textur), lauf("einfach", "Z", textur)
    assert _abweichung(lauf("einfach", "Y"), y, "beauty_png") > 0.2, "die Textur ist im Bild"
    _gleich(y, z)


@ohne_blender
def test_die_gewaehlte_drehung_der_textur_gilt_gleich(lauf):
    _gleich(*(lauf("einfach", achse, "backstein", drehungGrad=30, massstab_m=2.0) for achse in "YZ"))


# ------------------------------------------------------------------------------------- Satz 2
@ohne_blender
@pytest.mark.parametrize("textur", ["backstein", "holzlattung-fichte"])
@pytest.mark.parametrize("szene", [s for s in SZENEN if s != "einfach"])
def test_auch_verschachtelt_mehrfach_gespiegelt_und_bewegt(lauf, szene, textur):
    y, z = lauf(szene, "Y", textur), lauf(szene, "Z", textur)
    assert _abweichung(lauf(szene, "Y"), y, "beauty_png") > 0.05, "die Textur ist im Bild"
    _gleich(y, z)


# ------------------------------------------------------------------------------------- Satz 3
@ohne_blender
@pytest.mark.parametrize("szene", SZENEN)
def test_ohne_textur_steht_jedes_teil_wo_es_steht(lauf, szene):
    """Auch die Strahler aus der Datei leuchten, wohin sie zeigen."""
    _gleich(lauf(szene, "Y"), lauf(szene, "Z"))


@ohne_blender
@pytest.mark.parametrize("achse", ["Y", "Z"])
def test_die_kamera_ohne_standpunkt_rahmt_das_gedrehte_modell(tmp_path, achse):
    """Die Box jedes gedrehten Netzes wird nachgerechnet, bevor die Kamera danach rahmt, auch ohne Gruppen."""
    glb = _schreibe(tmp_path / "m.glb", SZENE_Y_OBEN if achse == "Y" else _z_oben(SZENE_Y_OBEN))
    b = seams.glb_zu_multipass(glb, tmp_path / "aus", up_axis=achse, aufloesung=48, samples=1, beauty=False)
    for ist, soll in zip(b["bbox"], [[-14, -18, -0.5], [26, 12, 15]], strict=True):
        assert ist == pytest.approx(soll, abs=1e-6)


# ------------------------------------------------------------------------------------- Ohne Blender
def test_das_netz_dreht_sich_mit_und_danach_wird_nachgerechnet():
    """Der Wächter für Rechner ohne Blender: erst die Bewegung lösen, dann Netze, dann Lagen, zuletzt nachrechnen."""
    baum = ast.parse(seams.BLENDER_RUNNER.read_text(encoding="utf-8"))
    zweig = next(ast.unparse(k) for k in ast.walk(baum)
                 if isinstance(k, ast.If) and "rotiere_z_up" in ast.unparse(k.test))
    folge = ["animation_data_clear()", "netz.transform(dreh, shape_keys=True)", "dreh @ obj.matrix_world",
             "dreh @ obj.matrix_parent_inverse", "drehung @ ausgleich, masse.xzy", "obj.scale = (drehung, masse)"]
    orte = [zweig.index(stueck) for stueck in folge]
    assert orte == sorted(orte) and orte[-1] < zweig.rindex("bpy.context.view_layer.update()")
