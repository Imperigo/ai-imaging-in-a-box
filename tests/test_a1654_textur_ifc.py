"""A1654 «Backstein liegt auch bei IFC waagrecht»: ein Haus aus IFC zeigt jede Textur wie dasselbe Haus mit Y oben.

Der IFC-Umwandler dreht nur die Lage der Bauteile nach Y oben, ihre eigenen Koordinaten behalten Z oben. Die Texturen
folgen diesen, darum lief Backstein senkrecht. Verglichen wird mit derselben Geometrie, bei der die Ecken gedreht sind.
Gefahren wird der Weg des Produkts: echte Umwandlung, dann ``seams.glb_zu_multipass`` mit echtem Blender.
"""
from __future__ import annotations

import ast
import json
import struct
from pathlib import Path

import pytest
from test_a1403_alte_mappe import Bank, _anlegen
from test_a1648_textur_z import (
    SICHT, STOFFE, SZENEN, T, T_ZURUECK, _abweichung, _bestellung, _datei, _gleich, _k, _karten, _lage, _mal,
)
from test_multipass import ohne_blender
from test_zwischenspeicher import _auftrag, _multipass_zaehler

from aiimaging import abholer, arbeitsgang, graph, kette, materialwahl, seams
from tools.make_test_ifc import erzeuge_ifc


def _ohne_ifc():
    try:
        return not Path(seams.finde_ifc_python()).exists()
    except seams.SeamError:
        return True


ohne_ifc = pytest.mark.skipif(_ohne_ifc(), reason=".venv-ifc fehlt")
#: Spalten einer Lage in der glb: das Netz hat Z oben, der Knoten stellt es auf Y oben.
QUER = [T_ZURUECK[r][s] for s in range(4) for r in range(4)]
#: Haus auf Platte, Hochbau, Landeskoordinaten in Millimetern, das Schema von ArchiCAD.
HAEUSER = {"haus": {"mit_stilen": True, "mit_gelaende": True, "dach_fenster": True},
           "hochbau": {"hochbau": True, "mit_gelaende": True},
           "landeskoordinaten": {"mit_stilen": True, "landeskoordinaten": True, "vorsatz": "MILLI"},
           "ifc2x3": {"mit_stilen": True, "schema": "IFC2X3", "mit_gelaende": True}}


# -------------------------------------------------------------------------------- Dateien
def _lies(pfad):
    roh = pfad.read_bytes()
    laenge = struct.unpack_from("<I", roh, 12)[0]
    return json.loads(roh[20:20 + laenge]), bytearray(roh[28 + laenge:])


def _schreibe(pfad, js, daten):
    text = json.dumps(js).encode()
    text += b" " * (-len(text) % 4)
    pfad.write_bytes(struct.pack("<III", 0x46546C67, 2, 28 + len(text) + len(daten)) + struct.pack("<I", len(text))
                     + b"JSON" + text + struct.pack("<I", len(daten)) + b"BIN\0" + bytes(daten))
    return pfad


def _aufrecht(quelle, ziel):
    """Dieselbe glb mit Y oben in den Ecken selbst: (x, y, z) → (x, z, −y), die Knoten ohne Drehung."""
    js, daten = _lies(quelle)
    felder = {p["attributes"][f] for m in js["meshes"] for p in m["primitives"]
              for f in ("POSITION", "NORMAL") if f in p["attributes"]}
    for nr in felder:
        a = js["accessors"][nr]
        sicht = js["bufferViews"][a["bufferView"]]
        ab = sicht.get("byteOffset", 0) + a.get("byteOffset", 0)
        punkte = []
        for k in range(a["count"]):
            ort = ab + k * sicht.get("byteStride", 12)
            x, y, z = struct.unpack_from("<3f", daten, ort)
            punkte.append((x, z, -y))
            struct.pack_into("<3f", daten, ort, x, z, -y)
        a.update(min=[min(p[i] for p in punkte) for i in range(3)], max=[max(p[i] for p in punkte) for i in range(3)])
    for knoten in js["nodes"]:
        if "mesh" in knoten:
            assert knoten.pop("matrix") == pytest.approx(QUER, abs=1e-9), "so schreibt der Umwandler jedes Bauteil"
    return _schreibe(ziel, js, daten)


def _fremd(pfad, szene, *wurzeln, achse="Z", daneben=()):
    """Eine glb eines anderen Programms: die Szene unter einer Kette von Knoten, von oben nach unten ``wurzeln``."""
    js, daten = _lies(_datei(pfad, SZENEN.get(szene, szene), achse))
    for lage in reversed(wurzeln or (T_ZURUECK,)):
        js["nodes"].append({"name": f"Wurzel {len(js['nodes'])}", "children": js["scenes"][0]["nodes"],
                            "matrix": [lage[r][s] for s in range(4) for r in range(4)]})
        js["scenes"][0]["nodes"] = [len(js["nodes"]) - 1]
    for knoten in daneben:
        knoten = dict(knoten)
        if "darunter" in knoten:
            js["nodes"].append(knoten.pop("darunter"))
            knoten["children"] = [len(js["nodes"]) - 1]
        js["nodes"].append(knoten)
        js["scenes"][0]["nodes"].append(len(js["nodes"]) - 1)
    return _schreibe(pfad, js, daten)


def _mit_gelaende():
    return [_k("Gelaende", 1), _k("Haus", 0)]


def _sicht(bbox):
    """Ein Standpunkt vor der Ecke des Modells, auch weit weg vom Nullpunkt."""
    lo, hi = bbox
    mitte = [(a + b) / 2 for a, b in zip(lo, hi, strict=True)]
    weit = max(b - a for a, b in zip(lo, hi, strict=True))
    return {"auge": [mitte[0] + 0.7 * weit, mitte[1] - 1.1 * weit, mitte[2] + 0.4 * weit], "blick_auf": mitte}


@pytest.fixture(scope="module")
def lauf(tmp_path_factory):
    """``lauf(glb, textur)``: ein Lauf durch Blender, je Fall nur einmal."""
    fertig = {}

    def fahre(glb, textur=None, achse="Y", sicht=None):
        if (glb, textur, achse) not in fertig:
            ort = tmp_path_factory.mktemp("lauf")
            wahl = {}
            if textur:
                datei = _bestellung(ort, textur)
                bestellt = json.loads(datei.read_text(encoding="utf-8"))
                eine = bestellt["je_material"][STOFFE[0]]
                bestellt["je_material"] = {m["name"]: eine for m in _lies(glb)[0].get("materials") or ()}
                bestellt["arten"] = dict.fromkeys(materialwahl.ARTEN, eine)
                datei.write_text(json.dumps(bestellt), encoding="utf-8")
                wahl = {"materialien_json": datei}
            fertig[glb, textur, achse] = seams.glb_zu_multipass(
                glb, ort / "aus", up_axis=achse, aufloesung=160, samples=8, **(sicht or SICHT), **wahl)
        return fertig[glb, textur, achse]
    return fahre


@pytest.fixture(scope="module")
def haeuser(tmp_path_factory):
    """Je Haus die glb aus der echten Umwandlung, dieselbe mit gedrehten Ecken und ein Standpunkt."""
    fertig = {}

    def baue(name):
        if name not in fertig:
            ort = tmp_path_factory.mktemp("ifc")
            bericht = seams.ifc_zu_glb(erzeuge_ifc(ort / "m.ifc", **HAEUSER[name]), ort / "ifc.glb")
            assert bericht["up_axis"] == "Y"
            fertig[name] = (ort / "ifc.glb", _aufrecht(ort / "ifc.glb", ort / "aufrecht.glb"), _sicht(bericht["bbox"]))
        return fertig[name]
    return baue


# ------------------------------------------------------------------------------------- Satz 1: das Haus aus IFC
@ohne_ifc
@ohne_blender
@pytest.mark.parametrize("textur", materialwahl.BIBLIOTHEK)
def test_jede_textur_liegt_beim_haus_aus_ifc_wie_mit_y(lauf, haeuser, textur):
    ifc, aufrecht, sicht = haeuser("haus")
    a = lauf(ifc, textur, sicht=sicht)
    assert _abweichung(lauf(ifc, sicht=sicht), a, "beauty_png") > 0.02, "die Textur ist im Bild"
    _gleich(lauf(aufrecht, textur, sicht=sicht), a)


@ohne_ifc
@ohne_blender
@pytest.mark.parametrize("haus", [h for h in HAEUSER if h != "haus"])
def test_auch_hochbau_landeskoordinaten_und_ifc2x3(lauf, haeuser, haus):
    """Weit weg vom Nullpunkt rundet Blender die Lage eines gedrehten Knotens um Zentimeter, mit und ohne Textur gleich.
    Der Standpunkt vor dem Vergleichshaus rückt darum um dasselbe Stück."""
    ifc, aufrecht, sicht = haeuser(haus)
    a = lauf(ifc, "backstein", sicht=sicht)
    assert _abweichung(lauf(ifc, sicht=sicht), a, "beauty_png") > 0.02, "die Textur ist im Bild"
    stueck = [p - q for p, q in zip(a["bbox"][0], lauf(aufrecht, sicht=sicht)["bbox"][0], strict=True)]
    assert max(map(abs, stueck)) < (0.3 if haus == "landeskoordinaten" else 1e-4)
    y = lauf(aufrecht, "backstein", sicht={k: [p - q for p, q in zip(v, stueck, strict=True)] for k, v in sicht.items()})
    _gleich({**y, "bbox": [[p + q for p, q in zip(ecke, stueck, strict=True)] for ecke in y["bbox"]]}, a)


# ------------------------------------------------------------------------------------- Satz 2: nichts verschiebt sich
@ohne_ifc
@ohne_blender
@pytest.mark.parametrize("haus", HAEUSER)
@pytest.mark.parametrize("knoten", [False, True])
def test_mit_textur_bleiben_tiefe_kennfarben_und_box(lauf, haeuser, tmp_path, haus, knoten):
    """Auch, wenn ein fremdes Programm die Drehung in einen Knoten über allen Bauteilen legt."""
    ifc, _, sicht = haeuser(haus)
    if knoten:
        js, daten = _lies(ifc)
        for k in js["nodes"]:
            k.pop("matrix", None)
        js["nodes"].append({"name": "Wurzel", "matrix": QUER, "children": js["scenes"][0]["nodes"]})
        js["scenes"][0]["nodes"] = [len(js["nodes"]) - 1]
        ifc = _schreibe(tmp_path / "knoten.glb", js, daten)
    ohne, mit = lauf(ifc, sicht=sicht), lauf(ifc, "backstein", sicht=sicht)
    for feld in ("depth_png", "material_id_png"):
        assert _abweichung(ohne, mit, feld) <= 0.002, feld
    for p, q in zip(ohne["bbox"], mit["bbox"], strict=True):
        assert p == pytest.approx(q, abs=1e-3)
    assert ohne["kamera"] == mit["kamera"]
    assert _abweichung(ohne, mit, "beauty_png") > 0.02, "die Textur ist im Bild"


# ------------------------------------------------------------------------------------- Fremde glb gleicher Bauart
@ohne_blender
@pytest.mark.parametrize("szene", [s for s in SZENEN if s not in ("bewegt", "knochen")])
def test_eine_fremde_glb_mit_aufstellendem_knoten_liegt_richtig(lauf, tmp_path, szene):
    y = lauf(_datei(tmp_path / "y.glb", SZENEN[szene], "Y"), "backstein")
    # Ein Knoten ohne Körper daneben, zum Beispiel eine Kamera, ändert daran nichts.
    fremd = lauf(_fremd(tmp_path / "fremd.glb", szene, daneben=[{"name": "Leer"}]), "backstein")
    assert fremd["netze_gedreht"] is True
    _gleich(y, fremd)


AUFRECHT = {"name": "Aufrecht", "mesh": 2, "translation": [5, 0, 9]}
GEMISCHT = {"name": "Hin", "matrix": QUER, "darunter": {
    "name": "Zurück", "mesh": 2, "matrix": [T[r][s] for s in range(4) for r in range(4)]}}
UNKLAR = {
    "ein Knoten steht aufrecht": ("einfach", {"daneben": [AUFRECHT]}),
    "ein Hundertstel Grad daneben": ("einfach", {"wurzeln": [_mal(_lage(um_x=0.01), T_ZURUECK)]}),
    "eine Ebene tiefer": ("einfach", {"wurzeln": [_lage(), T_ZURUECK]}),
    "weiter unten zurückgenommen": ("einfach", {"wurzeln": [T_ZURUECK, T], "achse": "Y"}),
    "nur ein Körper zurückgenommen": ("einfach", {"daneben": [GEMISCHT]}),
    "kein Körper steht": ("einfach", {"wurzeln": [T_ZURUECK, _lage(um_x=20)]}),
    "Bewegung": ("bewegt", {}),
    "Skelett": ("knochen", {}),
}


@ohne_blender
@pytest.mark.parametrize("fall", UNKLAR)
def test_ein_unklarer_fall_bleibt_wie_bisher(lauf, tmp_path, fall):
    szene, wie = UNKLAR[fall]
    fremd = lauf(_fremd(tmp_path / "f.glb", szene, *wie.get("wurzeln", ()), achse=wie.get("achse", "Z"),
                        daneben=wie.get("daneben", ())), "backstein")
    assert fremd["netze_gedreht"] is (fall == "Skelett")   # seit A1798: Das Bisherige lag dort quer
    y = lauf(_datei(tmp_path / "y.glb", SZENEN[szene], "Y"), "backstein")
    if fall in ("weiter unten zurückgenommen", "Skelett"):  # im ersten lagen die Texturen schon immer richtig
        _gleich(y, fremd)


@ohne_blender
def test_ohne_bestellte_textur_dreht_sich_kein_netz(lauf, tmp_path):
    """Auch nicht, wenn das Haus weiss werden soll."""
    glb = _fremd(tmp_path / "f.glb", "einfach")
    assert lauf(glb)["netze_gedreht"] is False
    weiss = seams.glb_zu_multipass(glb, tmp_path / "aus", up_axis="Y", aufloesung=48, samples=1, umgebung_weiss=True,
                                   materialien_json=_bestellung(tmp_path, "backstein"), **SICHT)
    assert weiss["netze_gedreht"] is False


@ohne_blender
def test_die_wiese_liegt_mit_und_ohne_materialwahl_gleich(tmp_path):
    """Die Wiese aus dem Umfeld ist auch eine Textur. Ohne Wahl am Haus lag sie bei IFC quer."""
    karten = _karten(tmp_path, "backstein")
    plan = tmp_path / "umfeld.json"
    plan.write_text(json.dumps({"plan": {"wiese": {"asset": "Wiese", "massstab_m": 6.0}},
                                "assets": {"Wiese": {"karten": karten}}}), encoding="utf-8")
    bilder = []
    for name, glb in (("y", _datei(tmp_path / "y.glb", _mit_gelaende, "Y")),
                      ("quer", _fremd(tmp_path / "f.glb", _mit_gelaende))):
        bilder.append(seams.glb_zu_multipass(glb, tmp_path / name, up_axis="Y", aufloesung=160, samples=8,
                                             umfeld_json=plan, **SICHT))
        assert bilder[-1]["umfeld"]["wiese"] == 1
    assert [b["netze_gedreht"] for b in bilder] == [False, True]
    ohne = seams.glb_zu_multipass(glb, tmp_path / "ohne", up_axis="Y", aufloesung=160, samples=8, **SICHT)
    assert _abweichung(ohne, bilder[1], "beauty_png") > 0.05, "die Wiese ist im Bild"
    _gleich(*bilder)


@ohne_blender
def test_mit_z_dreht_sich_die_lage_genau_einmal(lauf, tmp_path):
    """Wer bei einer solchen Datei trotzdem «Z» wählt, bekommt sie einmal gedreht, mit und ohne Textur gleich."""
    glb = _fremd(tmp_path / "f.glb", "verschachtelt")
    ohne, mit = lauf(glb, achse="Z"), lauf(glb, "backstein", achse="Z")
    assert mit["netze_gedreht"] is False
    assert mit["bbox"] == ohne["bbox"] and mit["bbox"] != lauf(glb)["bbox"]
    assert _abweichung(ohne, mit, "depth_png") == 0


# ------------------------------------------------------------------------------------- Der Speicher des Abholers
def _alter_schluessel(einstellungen, *, blender):
    """Der Schlüssel, wie ihn der Abholer bis A1648 bildete."""
    params = {k: v for k, v in einstellungen.items() if k not in abholer.MULTIPASS_NICHT_IM_SCHLUESSEL}
    return graph.inhalts_hash(
        graph.Knoten(id="multipass", art="multipass", params={**params, "_blender": blender}), [],
        param_dateien=("glb_path", "kontext_ply", "umgebung_hdr", "materialien_json", "umfeld_json"),
        fassung=kette.fassung_von(kette.ART_MULTIPASS))


@pytest.mark.parametrize("womit", ["materialien_dateien", "umfeld", "Z oben", None])
def test_ein_altes_bild_mit_textur_kommt_nicht_mehr_aus_dem_speicher(tmp_path, monkeypatch, womit):
    """Einmal neu, dann wieder aus dem Speicher; der alte Eintrag bleibt liegen. Ohne Textur gilt er weiter."""
    glb = tmp_path / "m.glb"
    glb.write_bytes(b"glTF-Attrappe mit Inhalt")
    beilage = tmp_path / "beilage.json"
    beilage.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(abholer, "_blender_fassung", lambda *_a, **_k: "Blender 4.2.1 LTS")
    monkeypatch.setattr(abholer, "materialwahl_ablegen", lambda *_a, **_k: beilage)
    monkeypatch.setattr(abholer, "umfeld_vorbereiten", lambda *_a, **_k: {"datei": beilage, "bericht": {}})
    laeufe, speicher = [], tmp_path / "speicher"

    def rechne():
        auftrag = _auftrag(tmp_path, glb)
        if womit == "Z oben":
            auftrag["hochachse"] = "Z"
        elif womit:
            auftrag["szene"][womit] = {"irgend": "etwas"}
        verarbeite = abholer.verarbeiter(out_wurzel=tmp_path / "aus", auto_richtungen=("s",),
                                         zwischenspeicher=graph.ArtefaktCache(speicher),
                                         _multipass=_multipass_zaehler(laeufe, tmp_path))
        with pytest.raises(abholer.AbholerError):              # nach Blender fehlt hier das KI-Programm
            verarbeite(auftrag)
        return len(laeufe)

    with monkeypatch.context() as frueher:
        frueher.setattr(abholer, "multipass_schluessel", _alter_schluessel)
        assert [rechne(), rechne()] == [1, 1]
    alt = {p.name: p.read_bytes() for p in speicher.iterdir()}
    assert alt and [rechne(), rechne()] == ([2, 2] if womit else [1, 1])
    gegeben = {k for k in ("materialien_json", "umfeld_json") if laeufe[-1].get(k)}
    assert gegeben == {"materialien_dateien": {"materialien_json"}, "umfeld": {"umfeld_json"}}.get(womit, set())
    assert (laeufe[-1]["up_axis"] == "Z") is (womit == "Z oben")
    assert {n: (speicher / n).read_bytes() for n in alt} == alt, "der alte Eintrag bleibt liegen"


def test_rechnen_in_der_mappe_gibt_blender_weder_textur_noch_umfeld(tmp_path, monkeypatch):
    """Darum braucht der Speicher der Mappe keinen neuen Schlüssel. Wird diese Probe rot, weil «Rechnen» Texturen
    mitgibt, dann gehört ``kette.FASSUNGEN`` für «multipass» hochgezählt: Alte Einträge zeigten sie quer."""
    mappe, gegeben = _anlegen(tmp_path), []

    def blender(_glb, aus, **kw):
        gegeben.append(kw)
        return Bank().multipass(knoten=None, eingaben=[{"glb_path": _glb}], out_dir=aus)
    monkeypatch.setattr(seams, "glb_zu_multipass", blender)
    ergebnis = arbeitsgang.rechne(mappe, ausfuehrer={**Bank().tabelle(), kette.ART_MULTIPASS: kette._fuehre_multipass})
    assert ergebnis["lauf"]["status"] == "ok"
    assert len(gegeben) == 1 and "aufloesung" in gegeben[0]
    assert not [k for k in ("materialien_json", "umfeld_json") if gegeben[0].get(k)]


# ------------------------------------------------------------------------------------- Ohne Blender
def test_die_lage_dreht_sich_nur_bei_z_oben():
    """Der Wächter für Rechner ohne Blender: Beide Fälle gehen durch eine Schleife, die Lage dreht nur der erste."""
    baum = ast.parse(seams.BLENDER_RUNNER.read_text(encoding="utf-8"))
    zweige = [k for k in ast.walk(baum) if isinstance(k, ast.If) and "netze_quer" in ast.unparse(k.test)]
    assert len(zweige) == 1 and "rotiere_z_up" in ast.unparse(zweige[0].test)
    text = ast.unparse(zweige[0])
    assert text.count("netz.transform(") == 1 and text.count("dreh @ obj.matrix_world") == 1
    lage = next(k for k in ast.walk(zweige[0]) if isinstance(k, ast.If) and ast.unparse(k.test) == "z_oben")
    assert "dreh @ obj.matrix_world" in ast.unparse(lage)
