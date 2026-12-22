"""A1208 · Rhino- und SketchUp-Export hinein.

Der Satz, den diese Sammlung prüft, ist der der Architektin: **Ich exportiere aus Rhino
oder SketchUp als OBJ oder glTF, und die Datei geht hier auf wie eine IFC. Lade ich ein
Format, das hier nicht gelesen wird, sagt mir die Tür, wie ich es aus meinem Programm
exportiere.**

Zwei Hälften, zwei Sätze des Auftrags:

1. **Die vier Aufbauten gehen durch den Einlass** (Rhino-OBJ, SketchUp-OBJ, Rhino-glTF,
   SketchUp-glTF). Die Probedateien unter ``tests/daten/a1208/`` sind selbst erzeugt
   (Regel 3: keine fremden Modelle im Repo), ``_erzeuge`` unten baut sie Byte für Byte
   nach und ``test_die_probedateien_sind_selbst_erzeugt`` hält beide deckungsgleich.
2. **Eine Absage hat immer den nächsten Schritt**: Programm, Menü, Format.

**Ohne Blender, ohne GPU.** Der Blender-Lauf ist eine Attrappe; ob die beiden OBJ- und
glTF-Dateien wirklich bis zur Grundlage kommen, fährt der Heim-PC beim Einspielen
(Satz 3 des Auftrags, ``belege.nicht_gelaufen`` der Meldung).

**Was hier ausdrücklich NICHT behauptet wird:** dass die Hochachse eines Rhino- oder
SketchUp-Exports feststeht. Sie steht nicht fest (``herkunft.HERKUENFTE``: Rhinos
Exporter hat dafür einen Schalter, SketchUp ist nicht gemessen). Die richtige Antwort des
Einlasses ist darum nicht ein geratenes «Y oben», sondern **«steht nicht fest», mit dem
Satz, was einzustellen ist.** Dasselbe bei der Einheit: glTF ist nach Norm in Metern,
eine OBJ trägt keine Einheit, und beides wird so gemeldet.
"""
from __future__ import annotations

import base64
import json
import struct
from pathlib import Path

import pytest

from aiimaging import einlass, importeur

DATEN = Path(__file__).parent / "daten" / "a1208"

AUFBAUTEN = [
    # (Datei, Erzeuger, Format, Gruppennamen, Einheit steht fest)
    ("rhino_export.obj", "Rhino", "Wavefront OBJ", ["Wand_Nord", "Wand_Sued", "Dach"], False),
    ("sketchup_export.obj", "SketchUp", "Wavefront OBJ", ["Gruppe#1", "Gruppe#2", "Dach"], False),
    ("rhino_export.gltf", "Rhino", "gltf", ["Wand_Nord", "Dach"], True),
    ("sketchup_export.gltf", "SketchUp", "gltf", ["Gruppe#1", "Dach"], True),
]


# ------------------------------------------------------------------ die Attrappen

@pytest.fixture(autouse=True)
def blender_vorhanden(monkeypatch):
    """Wie in ``test_importeur``: ein Blender, der nie gestartet wird."""
    monkeypatch.setattr(importeur.seams, "finde_blender", lambda: "/nicht/benutzt/blender")


class _Lauf:
    returncode = 0
    stdout = ""
    stderr = ""


def _blender_attrappe(aufrufe: list):
    def starte(cmd, timeout):
        aufrufe.append(cmd)
        ziel = Path(cmd[cmd.index("--report") + 1])
        ziel.parent.mkdir(parents=True, exist_ok=True)
        glb = cmd[cmd.index("--glb") + 1]
        ziel.write_text(json.dumps({
            "status": "ok", "glb_path": glb, "quelle_format": "Wavefront OBJ",
            "quelle_endung": ".obj", "blender": "4.2.0", "up_axis": "Y",
            "bbox": [[0.0, 0.0, 0.0], [10.0, 8.0, 3.2]], "n_elements": 3,
            "n_triangles": 36, "warnungen": [], "error": None}), encoding="utf-8")
        return _Lauf()
    return starte


# ------------------------------------------------------------------ Erzeugung der Probedateien

def _kiste(x0, y0, z0, x1, y1, z1):
    v = [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
         (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]
    f = [(1, 4, 3, 2), (5, 6, 7, 8), (1, 2, 6, 5), (2, 3, 7, 6), (3, 4, 8, 7), (4, 1, 5, 8)]
    return v, f


def _erzeuge_obj(kopf, gruppen, y_oben):
    zeilen, versatz = [kopf, ""], 0
    for name, box in gruppen:
        v, f = _kiste(*box)
        if y_oben:
            v = [(x, z, -y) for x, y, z in v]
        zeilen.append(f"o {name}")
        zeilen += [f"v {x:.4f} {y:.4f} {z:.4f}" for x, y, z in v]
        zeilen += ["f " + " ".join(str(i + versatz) for i in q) for q in f]
        zeilen.append("")
        versatz += 8
    return "\n".join(zeilen)


def _erzeuge_gltf(generator, namen):
    v, f = _kiste(0, 0, 0, 10, 8, 3)
    v = [(x, z, -y) for x, y, z in v]
    tris = []
    for q in f:
        tris += [(q[0] - 1, q[1] - 1, q[2] - 1), (q[0] - 1, q[2] - 1, q[3] - 1)]
    pos = b"".join(struct.pack("<3f", *p) for p in v)
    idx = b"".join(struct.pack("<3H", *t) for t in tris)
    xs, ys, zs = [p[0] for p in v], [p[1] for p in v], [p[2] for p in v]
    d = {"asset": {"version": "2.0", "generator": generator},
         "scene": 0, "scenes": [{"nodes": list(range(len(namen)))}],
         "nodes": [{"name": n, "mesh": 0} for n in namen],
         "meshes": [{"name": "Kiste", "primitives": [{"attributes": {"POSITION": 0}, "indices": 1}]}],
         "accessors": [{"bufferView": 0, "componentType": 5126, "count": 8, "type": "VEC3",
                        "min": [min(xs), min(ys), min(zs)], "max": [max(xs), max(ys), max(zs)]},
                       {"bufferView": 1, "componentType": 5123, "count": len(tris) * 3,
                        "type": "SCALAR"}],
         "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": len(pos)},
                         {"buffer": 0, "byteOffset": len(pos), "byteLength": len(idx)}],
         "buffers": [{"byteLength": len(pos + idx), "uri": "data:application/octet-stream;base64,"
                      + base64.b64encode(pos + idx).decode()}]}
    return json.dumps(d, indent=1, sort_keys=True) + "\n"


def _erzeuge(name):
    if name == "rhino_export.obj":
        return _erzeuge_obj("# Rhino", [("Wand_Nord", (0, 0, 0, 10, .3, 3)),
                                        ("Wand_Sued", (0, 7.7, 0, 10, 8, 3)),
                                        ("Dach", (0, 0, 3, 10, 8, 3.2))], False)
    if name == "sketchup_export.obj":
        return _erzeuge_obj("# Exported from SketchUp", [("Gruppe#1", (0, 0, 0, 10, .3, 3)),
                                                          ("Gruppe#2", (0, 7.7, 0, 10, 8, 3)),
                                                          ("Dach", (0, 0, 3, 10, 8, 3.2))], True)
    if name == "rhino_export.gltf":
        return _erzeuge_gltf("Rhino glTF Exporter", ["Wand_Nord", "Dach"])
    return _erzeuge_gltf("SketchUp glTF Exporter", ["Gruppe#1", "Dach"])


def test_die_probedateien_sind_selbst_erzeugt() -> None:
    """Regel 3: Was im Repo liegt, ist aus dieser Datei erzeugbar — kein fremdes Modell."""
    for datei, *_ in AUFBAUTEN:
        assert (DATEN / datei).read_text(encoding="utf-8") == _erzeuge(datei), datei


# ------------------------------------------------------------------ Satz 1 · die vier Aufbauten

@pytest.mark.parametrize("datei,erzeuger,format_,gruppen,einheit_fest", AUFBAUTEN)
def test_der_einlass_nimmt_den_export_an_und_nennt_einheit_und_achse_ehrlich(
        datei, erzeuger, format_, gruppen, einheit_fest) -> None:
    befund = einlass.sichte(DATEN / datei)

    assert befund["brauchbar"] is True, befund["grund"]
    assert befund["format"] == format_
    assert befund["endung_passt"] in (True, None)

    # Einheit: glTF ist nach Norm Meter; eine OBJ trägt keine, und das steht da.
    assert befund["einheit_steht_fest"] is einheit_fest
    if einheit_fest:
        assert befund["einheit"] == "Meter"
    else:
        assert befund["einheit"] is None
        assert any("Einheit" in h and "Meter" in h for h in befund["hinweise"]), befund["hinweise"]

    # Hochachse: steht bei Rhino und SketchUp NICHT fest. Geraten wird nicht — gesagt wird,
    # was einzustellen ist, mit dem Namen des Programms.
    assert befund["hochachse_steht_fest"] is False
    assert befund["hochachse"] is None
    achse = [h for h in befund["hinweise"] if "Achse" in h and erzeuger in h]
    assert achse, f"kein Satz zur Achse mit dem Namen {erzeuger}: {befund['hinweise']}"


@pytest.mark.parametrize("datei,erzeuger,format_,gruppen,einheit_fest",
                         [a for a in AUFBAUTEN if a[0].endswith(".obj")])
def test_der_obj_sichtgang_liest_gruppen_und_masse_ohne_blender(
        datei, erzeuger, format_, gruppen, einheit_fest) -> None:
    kopf = einlass.sichte(DATEN / datei)["kopf"]

    assert kopf["erzeuger"] == erzeuger
    assert kopf["gruppen"] == gruppen
    assert kopf["n_eckpunkte"] == 8 * len(gruppen)
    assert kopf["n_flaechen"] == 6 * len(gruppen)
    huell = kopf["huellbox_roh"]
    spannen = sorted(round(h - l, 3) for l, h in zip(*huell))
    assert spannen == [3.2, 8.0, 10.0], "Zahlen der Datei, unverändert, nichts zurechtgerückt"


@pytest.mark.parametrize("datei,erzeuger,format_,gruppen,einheit_fest", AUFBAUTEN)
def test_der_importeur_nimmt_alle_vier_an(
        datei, erzeuger, format_, gruppen, einheit_fest, tmp_path) -> None:
    aufrufe: list = []
    bericht = importeur.importiere(DATEN / datei, tmp_path / "raus.glb",
                                   _starte=_blender_attrappe(aufrufe))

    assert bericht["status"] == "ok", bericht
    assert bericht["hochachse_steht_fest"] is False
    if datei.endswith(".obj"):
        assert bericht["weg"] == importeur.WEG_BLENDER
        assert len(aufrufe) == 1, "die OBJ geht genau einmal durch Blender"
    else:
        assert bericht["weg"] == importeur.WEG_DURCHGEREICHT
        assert aufrufe == [], "glTF wird durchgereicht, nicht umgewandelt"


def test_eine_obj_mit_millimetern_faellt_mit_einem_satz_auf(tmp_path) -> None:
    """Die häufigste Falle eines Rhino-Exports: das Dokument stand in Millimetern."""
    pfad = tmp_path / "haus_mm.obj"
    pfad.write_text(_erzeuge("rhino_export.obj").replace("10.0000", "10000.0000"),
                    encoding="utf-8")
    befund = einlass.sichte(pfad)

    assert befund["brauchbar"] is True, "gewarnt, nicht gesperrt"
    assert any("Millimeter" in h for h in befund["hinweise"]), befund["hinweise"]


@pytest.mark.parametrize("inhalt,erwartet", [
    ("# Rhino\no Leer\n", False),                          # kein einziger Eckpunkt
    ("# Rhino\no Punkte\nv 0 0 0\nv 1 0 0\n", False),      # Eckpunkte, aber keine Flächen
])
def test_eine_obj_ohne_flaechen_ist_ein_befund_mit_naechstem_schritt(
        tmp_path, inhalt, erwartet) -> None:
    pfad = tmp_path / "leer.obj"
    pfad.write_text(inhalt, encoding="utf-8")
    befund = einlass.sichte(pfad)

    assert befund["brauchbar"] is erwartet
    assert "Fläche" in befund["grund"] or "Eckpunkt" in befund["grund"]
    assert "→" in befund["naechster_schritt"]


def test_eine_umbenannte_jpg_mit_endung_obj_bleibt_ein_bild(tmp_path) -> None:
    pfad = tmp_path / "haus.obj"
    pfad.write_bytes(b"\xff\xd8\xff\xe0\x00\x10JFIF" + b"\x00" * 100)
    befund = einlass.sichte(pfad)

    assert befund["brauchbar"] is False
    assert "JPEG" in befund["format"]


# ------------------------------------------------------------------ Satz 2 · der Exportweg

def _skp_utf16() -> bytes:
    """Der Anfang einer echten ``.skp`` ist UTF-16: Byte-Reihenfolge-Zeichen, dann der Text."""
    return "\ufeffSketchUp Model".encode("utf-16-le") + b"\x00" * 64


FALL_SKP = [
    ("ascii_kennung", lambda p: p.write_bytes(b"SketchUp Model\x00" + b"\x00" * 64)),
    ("utf16_kennung", lambda p: p.write_bytes(_skp_utf16())),
    ("nur_die_endung", lambda p: p.write_bytes(b"\x01\x02\x03 unbekannte Bytes " * 8)),
]


def _hat_exportweg(satz: str, programm: str) -> None:
    assert programm in satz, satz
    assert "→" in satz, f"kein Menüweg: {satz}"
    assert ".glb" in satz or ".obj" in satz, f"kein Format: {satz}"


@pytest.mark.parametrize("name,bauen", FALL_SKP)
def test_eine_skp_bekommt_den_exportweg_am_einlass_und_am_importeur(
        tmp_path, name, bauen) -> None:
    pfad = tmp_path / "entwurf.skp"
    bauen(pfad)

    befund = einlass.sichte(pfad)
    assert befund["brauchbar"] is False
    assert "SketchUp" in befund["format"]
    _hat_exportweg(befund["naechster_schritt"], "SketchUp")

    bericht = importeur.importiere(pfad, tmp_path / "raus.glb",
                                   _starte=lambda cmd, timeout: _Lauf())
    assert bericht["status"] == "abgelehnt"
    _hat_exportweg(bericht["naechster_schritt"], "SketchUp")


@pytest.mark.parametrize("endung", [".xyz", ".dwg2", ".step", ".3ds", ""])
def test_eine_unbekannte_endung_bekommt_je_programm_einen_exportweg(
        tmp_path, endung) -> None:
    pfad = tmp_path / f"entwurf{endung}"
    pfad.write_bytes(b"irgendwas\x00" * 8)

    befund = einlass.sichte(pfad)
    bericht = importeur.importiere(pfad, tmp_path / "raus.glb",
                                   _starte=lambda cmd, timeout: _Lauf())

    for satz in (befund["naechster_schritt"], bericht["naechster_schritt"]):
        for programm in ("Rhino", "SketchUp", "IFC"):
            assert programm in satz, (programm, satz)
        assert "→" in satz
        assert ".glb" in satz and ".obj" in satz


@pytest.mark.parametrize("pfad_bauen", [
    lambda d: (d / "a.skp").write_bytes(_skp_utf16()),
    lambda d: (d / "b.xyz").write_bytes(b"irgendwas\x00" * 8),
    lambda d: (d / "c.3ds").write_bytes(b"\x4d\x4d" * 40),
    lambda d: (d / "d.obj").write_text("# Rhino\no Leer\n", encoding="utf-8"),
])
def test_keine_absage_steht_ohne_naechsten_schritt_da(tmp_path, pfad_bauen) -> None:
    """Die Wendung «nicht unterstützt» allein ist keine Auskunft — sie darf nirgends fehlen
    und nirgends allein stehen."""
    pfad_bauen(tmp_path)
    for pfad in tmp_path.iterdir():
        befund = einlass.sichte(pfad)
        bericht = importeur.importiere(pfad, tmp_path / "raus.glb",
                                       _starte=lambda cmd, timeout: _Lauf())
        for text in (befund["grund"], befund["naechster_schritt"],
                     bericht.get("grund") or "", bericht.get("naechster_schritt") or ""):
            assert "nicht unterstützt" not in text.lower(), text
        assert len(befund["naechster_schritt"]) > 40
        if bericht["status"] == "abgelehnt":
            assert len(bericht["naechster_schritt"]) > 40


# ------------------------------------------------------------------ Satz 4 · was bleibt

def test_ein_3dm_bleibt_beim_alten_rat_denn_es_gehoert_zu_a1209(tmp_path) -> None:
    """Kein neuer Leser, keine Umdeutung der 3DM — das ist A1209."""
    pfad = tmp_path / "haus.3dm"
    pfad.write_bytes(b"3D Geometry File Format 3.0" + b"\x00" * 64)
    befund = einlass.sichte(pfad)

    assert befund["brauchbar"] is False
    assert "Rhino" in befund["format"]
    assert "glTF" in befund["naechster_schritt"]


def test_skp_hat_weiter_keinen_weg_in_der_tabelle() -> None:
    """F2 der Sichtung: kein Leser für ``.skp``; der Weg ist der Export."""
    assert importeur.weg_fuer_endung(".skp") is None


# ------------------------------------------------------------------ Funde der Gegenprobe

def test_nan_und_inf_sind_keine_koordinaten(tmp_path) -> None:
    """Gegenprobe A1208: «v nan inf -inf» machte die Hüllbox zu «inf Einheiten»."""
    pfad = tmp_path / "kaputt.obj"
    pfad.write_text("# Rhino\no A\nv nan inf -inf\nv 0 0 0\nv 1 1 1\nf 1 2 3\n", encoding="utf-8")
    kopf = einlass.sichte(pfad)["kopf"]

    assert kopf["n_eckpunkte"] == 2
    assert kopf["huellbox_roh"] == [[0.0, 0.0, 0.0], [1.0, 1.0, 1.0]]


def test_ein_bom_am_anfang_versteckt_den_programmnamen_nicht(tmp_path) -> None:
    """Gegenprobe A1208: mit BOM war die erste Zeile kein Kommentar mehr."""
    pfad = tmp_path / "bom.obj"
    pfad.write_bytes(b"\xef\xbb\xbf# Rhino\r\no A\r\nv 0 0 0\r\nv 1 0 0\r\nv 1 1 0\r\nf 1 2 3\r\n")
    kopf = einlass.sichte(pfad)["kopf"]

    assert kopf["erzeuger"] == "Rhino"
    assert kopf["n_eckpunkte"] == 3


def test_eine_obj_ueber_dem_lesefenster_hat_keine_halbe_huellbox(tmp_path, monkeypatch) -> None:
    """Eine Hüllbox aus dem Anfang wäre eine falsche — also gar keine, und der Satz sagt es."""
    monkeypatch.setattr(einlass, "OBJ_LESEFENSTER_BYTE", 200)
    pfad = tmp_path / "gross.obj"
    pfad.write_text("# Rhino\no A\n" + "".join(f"v {i} 0 0\n" for i in range(100))
                    + "f 1 2 3\n", encoding="utf-8")
    befund = einlass.sichte(pfad)

    assert befund["brauchbar"] is None, "Flächen können hinter dem Fenster liegen"
    assert befund["kopf"]["teilweise_gelesen"] is True
    assert befund["kopf"]["huellbox_roh"] is None
    assert any("nur ihr Anfang" in h for h in befund["hinweise"])


def test_ohne_leserechte_ist_es_ein_fehler_des_werkzeugs_und_kein_befund(tmp_path) -> None:
    """Wie bei IFC und glTF: der Zugriff scheitert, nicht die Datei. (Als root ohne Wirkung;
    das Urteil «als nobody» steht in der Gegenprobe-Datei der Meldung.)"""
    import os
    pfad = tmp_path / "zu.obj"
    pfad.write_text("# Rhino\no A\nv 0 0 0\n", encoding="utf-8")
    pfad.chmod(0)
    try:
        if os.access(pfad, os.R_OK):
            pytest.skip("läuft mit Rechten, die Modus 0 überstimmen")
        with pytest.raises(einlass.EinlassError):
            einlass.sichte(pfad)
    finally:
        pfad.chmod(0o644)


def test_ohne_sichtgang_gilt_der_exportweg_nach_der_endung(tmp_path, monkeypatch) -> None:
    """Kommt der Sichtgang nicht durch (Rechte, Netzlaufwerk), gilt weiter die Endung —
    und auch dann steht der Weg da, nicht «keinen Weg»."""
    monkeypatch.setattr(importeur, "_sichte", lambda quelle: None)
    for name, programm in (("a.skp", "SketchUp"), ("b.xyz", "Rhino")):
        pfad = tmp_path / name
        pfad.write_bytes(b"irgendwas\x00" * 8)
        bericht = importeur.importiere(pfad, tmp_path / "raus.glb",
                                       _starte=lambda cmd, timeout: _Lauf())
        assert bericht["status"] == "abgelehnt"
        _hat_exportweg(bericht["naechster_schritt"], programm)


# ================================================================== Runde 2 · die Achse der OBJ
#
# Gegenlesen G-A1208 (Kopf 37662d27f5af): Eine Rhino-OBJ mit Z oben kam in Blender auf der
# Seite an (Höhe 8,0 statt 3,2), und der Arbeitsgang erklärte die Achse trotzdem für
# feststehend. Die Probe der Runde 1 verdeckte es, weil ihre Blender-Attrappe für jede OBJ
# eine fertige, richtige Hüllbox zurückgab.
#
# Diese Probe lässt darum **die echte Probedatei** und **den echten Läufer** laufen. Nur
# ``bpy`` ist nachgebildet, und zwar so, wie Blender die OBJ liest: Die Achsen des
# Operators (``forward_axis``, ``up_axis``) drehen die Eckpunkte der Datei nach Blender
# (Z oben). Was am Ende als «Höhe» ankommt, wird an der Achse gemessen, die der Lauf der
# Geometrie als «oben» angibt — nicht an einer fertigen Zahl.

import importlib.util
import sys
import types

from aiimaging import arbeitsgang, kette, projekt

LAeUFER = Path(importeur.__file__).parent / "runners" / "blender_import_runner.py"
GEBAEUDEHOEHE_M = 3.2

#: Die Achse, in der die Probedatei gebaut ist (siehe ``_erzeuge_obj``: Rhino Z oben,
#: SketchUp Y oben). Sie steht in der Datei nicht; die Probe weiss sie, weil sie die Datei
#: selbst erzeugt hat.
OBJ_ACHSE = {"rhino_export.obj": "Z", "sketchup_export.obj": "Y"}


def _vorzeichen_achse(name: str) -> tuple[int, int, int]:
    wert = [0, 0, 0]
    wert["XYZ".index(name[-1])] = -1 if name.startswith("NEGATIVE_") else 1
    return tuple(wert)


def _kreuz(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _punkt(a, b) -> float:
    return sum(x * y for x, y in zip(a, b))


class _Eins:
    """``obj.matrix_world`` ohne Verschiebung."""
    def __matmul__(self, ecke):
        return ecke


class _Blender:
    """Blenders OBJ-Importeur, so weit er für die Achse zählt.

    ``wm.obj_import(filepath, forward_axis="NEGATIVE_Z", up_axis="Y")`` dreht die Datei
    so, dass ihre ``forward``/``up``-Achsen auf Blenders Y und Z fallen (Rechtssystem, wie
    ``bpy_extras.io_utils.axis_conversion``). Ohne Angabe gilt Blenders Vorgabe: Y oben.
    """

    def __init__(self) -> None:
        self.objekte: list = []
        self.importe: list[dict] = []
        self.exporte: list[dict] = []
        bpy = types.ModuleType("bpy")
        bpy.app = types.SimpleNamespace(version_string="4.2.0")
        bpy.context = types.SimpleNamespace(scene=types.SimpleNamespace(objects=self.objekte))
        bpy.ops = types.SimpleNamespace(
            wm=types.SimpleNamespace(read_factory_settings=self._leer,
                                     obj_import=self._obj_import),
            export_scene=types.SimpleNamespace(gltf=self._gltf))
        self.bpy = bpy

    def _leer(self, use_empty=True) -> None:
        self.objekte.clear()

    def _obj_import(self, filepath, forward_axis="NEGATIVE_Z", up_axis="Y") -> None:
        self.importe.append({"forward_axis": forward_axis, "up_axis": up_axis})
        vor, hoch = _vorzeichen_achse(forward_axis), _vorzeichen_achse(up_axis)
        rechts = _kreuz(vor, hoch)
        aktuell, eckpunkte, dreiecke = None, [], 0

        def abschliessen():
            if aktuell is not None:
                aktuell.data.vertices = [types.SimpleNamespace(co=e) for e in eckpunkte]
                aktuell.data.loop_triangles = [None] * dreiecke

        text = Path(filepath).read_text(encoding="utf-8")
        for zeile in text.splitlines():
            teile = zeile.split()
            if not teile or zeile.startswith("#"):
                continue
            if teile[0] in ("o", "g"):
                abschliessen()
                eckpunkte, dreiecke = [], 0
                aktuell = types.SimpleNamespace(
                    type="MESH", matrix_world=_Eins(),
                    data=types.SimpleNamespace(calc_loop_triangles=lambda: None))
                self.objekte.append(aktuell)
            elif teile[0] == "v":
                p = tuple(float(t) for t in teile[1:4])
                eckpunkte.append((_punkt(rechts, p), _punkt(vor, p), _punkt(hoch, p)))
            elif teile[0] == "f":
                dreiecke += len(teile) - 3
        abschliessen()

    def _gltf(self, filepath, export_format="GLB", export_yup=True, use_selection=False) -> None:
        ecken = [e.co for o in self.objekte for e in o.data.vertices]
        if export_yup:                                   # glTF ist Y oben: (x, y, z) → (x, z, -y)
            ecken = [(x, z, -y) for x, y, z in ecken]
        spannen = [max(e[i] for e in ecken) - min(e[i] for e in ecken) for i in range(3)]
        self.exporte.append({"export_yup": export_yup, "spannen": spannen})
        Path(filepath).write_bytes(b"glTF")


def _laeufer_in_blender(monkeypatch):
    """Den echten Läufer laden, gegen die Nachbildung, und einen ``_starte`` daraus bauen."""
    blender = _Blender()
    monkeypatch.setitem(sys.modules, "bpy", blender.bpy)
    spez = importlib.util.spec_from_file_location("laeufer_a1208_r2", LAeUFER)
    laeufer = importlib.util.module_from_spec(spez)
    spez.loader.exec_module(laeufer)

    def starte(cmd, timeout):
        argv = cmd[cmd.index("--") + 1:]
        laeufer.main(argv)
        return _Lauf()
    return blender, starte


class _Geometrie:
    """Der Geometrie-Knoten des Laufs: er hält fest, welche Achse ihm als «oben» gesagt wird."""

    def __init__(self) -> None:
        self.up_axis = None

    def tabelle(self, wurzel: Path) -> dict:
        def geometrie(*, knoten, eingaben, out_dir):
            self.up_axis = knoten.params.get("up_axis")
            glb = Path(out_dir) / "modell.glb"
            glb.write_text("glb", encoding="utf-8")
            return {"glb_path": str(glb), "up_axis": self.up_axis,
                    "bbox": [[0, 0, 0], [1, 1, 1]]}

        def multipass(*, knoten, eingaben, out_dir):
            for n in ("tiefe_norm.png", "beauty.png"):
                (Path(out_dir) / n).write_text(n, encoding="utf-8")
            return {"status": "ok", "depth_png": str(Path(out_dir) / "tiefe_norm.png"),
                    "beauty_png": str(Path(out_dir) / "beauty.png"),
                    "aufloesung": knoten.params["aufloesung"], "samples": knoten.params["samples"]}

        def render(*, knoten, eingaben, out_dir):
            bild = Path(out_dir) / "bild.png"
            bild.write_text("bild", encoding="utf-8")
            return {"status": "ok", "bild_png": str(bild), "seed": knoten.params["seed"]}

        def qa(*, knoten, eingaben, out_dir):
            return {"status": "ok", "bestanden": True, "score": 0.9,
                    "schwelle": knoten.params["schwelle"]}
        return {kette.ART_GEOMETRIE: geometrie, kette.ART_MULTIPASS: multipass,
                kette.ART_RENDER: render, kette.ART_QA: qa}


def _hoehe_entlang(spannen_der_glb: list[float], achse: str) -> float:
    return round(spannen_der_glb[{"X": 0, "Y": 1, "Z": 2}[achse]], 3)


@pytest.mark.parametrize("datei", sorted(OBJ_ACHSE))
def test_bbox_des_berichts_und_glb_haben_dieselben_achsen(datei, tmp_path, monkeypatch) -> None:
    """Der Läufer dreht nichts: die Hüllbox im Bericht steht in den Achsen der Datei, wie
    die glb daneben. Mit Blenders Vorgabe (Y oben) las er die Datei anders als die glb
    sie schreibt (G-A1208, Mangel 1)."""
    blender, starte = _laeufer_in_blender(monkeypatch)
    importeur.importiere(DATEN / datei, tmp_path / "raus.glb", _starte=starte)

    bericht = json.loads((tmp_path / "raus_import.json").read_text(encoding="utf-8"))
    lo, hi = bericht["bbox"]
    spannen = [round(h - l, 3) for l, h in zip(lo, hi)]
    assert spannen == [round(s, 3) for s in blender.exporte[0]["spannen"]], (
        f"Bericht {spannen} gegen glb {blender.exporte[0]['spannen']}")


@pytest.mark.parametrize("datei", sorted(OBJ_ACHSE))
def test_eine_obj_ohne_angegebene_achse_wird_erfragt_und_nicht_als_y_gesetzt(
        datei, tmp_path, monkeypatch) -> None:
    """Der Einlass verspricht eine Abfrage der Hochachse — sie muss es wirklich geben
    (G-A1208, Mangel 1): ohne Angabe hält der Lauf an, mit einem Satz zur OBJ."""
    _blender, starte = _laeufer_in_blender(monkeypatch)
    wurzel = tmp_path / "p"
    arbeitsgang.lege_an(wurzel, DATEN / datei, einstellungen={"prompt": "Abendlicht"},
                        _starte=starte)

    einfuhr = projekt.oeffne(wurzel)["projekt"]["import"]
    assert einfuhr["hochachse_steht_fest"] is False
    assert einfuhr["hochachse"] is None

    with pytest.raises(arbeitsgang.ArbeitsgangError) as fehler:
        arbeitsgang.rechne(wurzel, ausfuehrer=_Geometrie().tabelle(wurzel))
    text = str(fehler.value)
    assert "up_axis" in text
    assert "OBJ" in text, "die Frage nennt das Format, aus dem das Modell kam"
    assert "glTF herein" not in text, "OBJ kam nicht als glTF herein"


@pytest.mark.parametrize("datei", sorted(OBJ_ACHSE))
def test_die_gebaeudehoehe_kommt_mit_der_echten_probedatei_als_3_2_m_an(
        datei, tmp_path, monkeypatch) -> None:
    """Mit der echten Probedatei und dem echten Läufer, ohne fertige Hüllbox: Wer die
    Achse angibt, die zur Datei gehört, bekommt 3,2 m Höhe.

    Gemessen an der Achse, die der Lauf der Geometrie als «oben» sagt. Kippt die Datei auf
    die Seite, kommen hier 8,0 an.
    """
    blender, starte = _laeufer_in_blender(monkeypatch)
    achse = OBJ_ACHSE[datei]
    wurzel = tmp_path / "p"
    arbeitsgang.lege_an(wurzel, DATEN / datei,
                        einstellungen={"prompt": "Abendlicht", "up_axis": achse},
                        _starte=starte)
    geometrie = _Geometrie()
    arbeitsgang.rechne(wurzel, ausfuehrer=geometrie.tabelle(wurzel))

    assert geometrie.up_axis == achse
    assert len(blender.exporte) == 1
    assert _hoehe_entlang(blender.exporte[0]["spannen"], geometrie.up_axis) == GEBAEUDEHOEHE_M, (
        f"{datei}: die Höhe entlang {geometrie.up_axis} ist {blender.exporte[0]['spannen']}")


@pytest.mark.parametrize("datei", sorted(OBJ_ACHSE))
def test_ohne_angabe_kommt_nie_eine_falsche_hoehe_an(datei, tmp_path, monkeypatch) -> None:
    """Die Rhino-OBJ (Z oben) lief am Kopf 37662d27f5af ohne Angabe durch, mit «Y» als
    fest erklärt, und kam mit Höhe 8,0 an. Erlaubt sind nur zwei Ausgänge: der Lauf fragt
    nach der Achse, oder die Achse, mit der er läuft, gibt 3,2 m."""
    blender, starte = _laeufer_in_blender(monkeypatch)
    wurzel = tmp_path / "p"
    arbeitsgang.lege_an(wurzel, DATEN / datei, einstellungen={"prompt": "Abendlicht"},
                        _starte=starte)
    geometrie = _Geometrie()
    try:
        arbeitsgang.rechne(wurzel, ausfuehrer=geometrie.tabelle(wurzel))
    except arbeitsgang.ArbeitsgangError:
        return                                            # erfragt: der gute Ausgang
    assert _hoehe_entlang(blender.exporte[0]["spannen"], geometrie.up_axis) == GEBAEUDEHOEHE_M, (
        f"{datei}: gerechnet mit up_axis={geometrie.up_axis}, glb {blender.exporte[0]['spannen']}")


def test_die_probe_misst_wirklich_denn_die_falsche_achse_gibt_die_falsche_hoehe(
        tmp_path, monkeypatch) -> None:
    """Gegenprobe der Probe: wird der Rhino-OBJ «Y oben» gesagt, ist die Höhe nicht 3,2."""
    blender, starte = _laeufer_in_blender(monkeypatch)
    wurzel = tmp_path / "p"
    arbeitsgang.lege_an(wurzel, DATEN / "rhino_export.obj",
                        einstellungen={"prompt": "Abendlicht", "up_axis": "Y"}, _starte=starte)
    geometrie = _Geometrie()
    arbeitsgang.rechne(wurzel, ausfuehrer=geometrie.tabelle(wurzel))
    assert _hoehe_entlang(blender.exporte[0]["spannen"], "Y") != GEBAEUDEHOEHE_M


def _blender_bericht_mit(achse, endung=".fbx"):
    def importiere(modell, ziel, **_):
        return {"status": "ok", "weg": importeur.WEG_BLENDER, "glb_path": str(ziel),
                "format": "x", "treue": None, "hinweise": [], "grund": None,
                "naechster_schritt": None, "hochachse": einlass_achse["wert"],
                "hochachse_steht_fest": einlass_achse["wert"] is not None,
                "bericht": {"up_axis": achse, "quelle_endung": endung}, "error": None}
    return importiere


einlass_achse = {"wert": None}


@pytest.mark.parametrize("einlass,laeufer,erwartet", [
    ("Z", None, ("Z", True)),    # der Einlass kennt eine Achse, der Läufer dreht nichts: sie gilt
    ("Z", "Y", ("Y", True)),     # der Läufer meldet die Achse seiner eigenen glb: sie gilt
    (None, "Y", ("Y", True)),    # FBX und Co.: Blender liest die Achse aus der Datei
    (None, None, (None, False)), # keiner weiss es: nicht raten
])
def test_der_arbeitsgang_setzt_y_nicht_fest_wenn_der_einlass_eine_achse_kennt(
        einlass, laeufer, erwartet, tmp_path, monkeypatch) -> None:
    einlass_achse["wert"] = einlass
    monkeypatch.setattr(arbeitsgang.importeur, "importiere", _blender_bericht_mit(laeufer))
    wurzel = tmp_path / "p"
    arbeitsgang.lege_an(wurzel, DATEN / "rhino_export.obj", einstellungen={"prompt": "x"})

    einfuhr = projekt.oeffne(wurzel)["projekt"]["import"]
    assert (einfuhr["hochachse"], einfuhr["hochachse_steht_fest"]) == erwartet


# ================================================================== Nachtrag · Mangel 2

def test_der_rhino_exportweg_nennt_die_achse_und_was_beim_rechnen_anzugeben_ist() -> None:
    """G-A1208, Mangel 2: Der Exportweg sagte Einheit Meter, aber nichts zur Achse. Seit der
    Achsfrage im Arbeitsgang gehört dazu, was Rhino schreibt und was dann anzugeben ist."""
    satz = einlass.EXPORTWEG_RHINO
    assert "Achse" in satz, satz
    assert "Z oben" in satz, "Rhinos Modellraum ist Z oben"
    assert "Wähle vor dem Rechnen unter «Modell», was oben ist" in satz, "und was anzugeben ist"
    assert "«Z oben»" in satz and "«Y oben»" in satz, satz
    # Die Teile von vorher bleiben: Programm, Menü, Format, Einheit.
    for teil in ("Rhino", "Datei", "glTF", "OBJ", "Meter"):
        assert teil in satz, teil


def test_der_rhino_satz_steht_auch_im_allgemeinen_exportweg() -> None:
    assert einlass.EXPORTWEG_RHINO in einlass.exportweg_fuer_endung(".xyz")
