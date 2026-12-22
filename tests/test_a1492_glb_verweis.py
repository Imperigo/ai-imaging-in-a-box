"""Ein Modell liest nur sich: kein Verweis holt eine Datei von diesem Rechner (A1492).

Gefragt wird auf den Wegen des Produkts: Sichtgang, «Datei laden …», Auftrag über den Server,
Auftragsordner, eigene Ablage und Umwandler. Was Blender beim Lesen auflöst, prüft der Runner; er
läuft hier mit nachgebildetem ``bpy`` und, wo Blender da ist, mit dem echten.
"""
from __future__ import annotations

import gzip
import importlib.util
import json
import os
import struct
import sys
import time
import types
import zipfile
import zlib
from pathlib import Path

import pytest

WURZEL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WURZEL / "src"))

from aiimaging import (abholer, bruecke, eigene_quelle, einlass, importeur, jobs, knotenweg,  # noqa: E402
                       modellladen, seams, werkzeuge)

NEU = "mit eingebetteten Bildern"
RUNNER = WURZEL / "src" / "aiimaging" / "runners" / "blender_import_runner.py"


def _png(farbe) -> bytes:
    def teil(art, daten):
        return struct.pack(">I", len(daten)) + art + daten + struct.pack(">I", zlib.crc32(art + daten))
    return (b"\x89PNG\r\n\x1a\n" + teil(b"IHDR", struct.pack(">IIBBBBB", 4, 4, 8, 2, 0, 0, 0))
            + teil(b"IDAT", zlib.compress((b"\0" + bytes(farbe) * 4) * 4)) + teil(b"IEND", b""))


def _gltf(bild=None, puffer=None, **mehr) -> dict:
    """Ein Dreieck. ``bild`` und ``puffer`` sind Verweise."""
    js = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0}],
          "meshes": [{"primitives": [{"attributes": {"POSITION": 0}}]}],
          "accessors": [{"bufferView": 0, "componentType": 5126, "count": 3, "type": "VEC3",
                         "min": [0, 0, 0], "max": [1, 1, 0]}],
          "bufferViews": [{"buffer": 0, "byteLength": 36}], "buffers": [{"byteLength": 36}], **mehr}
    if bild is not None:
        js["images"] = [{"uri": bild}]
    if puffer is not None:
        js["buffers"].append({"byteLength": 4, "uri": puffer})
    return js


def _glb(js: dict) -> bytes:
    kopf = json.dumps(js).encode()
    kopf += b" " * (-len(kopf) % 4)
    bin_ = struct.pack("<9f", 0, 0, 0, 1, 0, 0, 0, 1, 0)
    return (struct.pack("<4sII", b"glTF", 2, 28 + len(kopf) + len(bin_))
            + struct.pack("<I4s", len(kopf), b"JSON") + kopf
            + struct.pack("<I4s", len(bin_), b"BIN\0") + bin_)


@pytest.fixture
def platte(tmp_path):
    """``laden/`` ist der Ordner des Modells, ``privat.png`` daneben geht es nichts an."""
    laden = tmp_path / "laden"
    (laden / "sub").mkdir(parents=True)
    (tmp_path / "privat.png").write_bytes(_png((201, 17, 99)))
    (laden / "eigen.png").write_bytes(_png((1, 2, 3)))
    (laden / "sub" / "eigen.png").write_bytes(_png((4, 5, 6)))
    (laden / "verknuepft.png").symlink_to(tmp_path / "privat.png")
    (laden / "ordner").symlink_to(tmp_path)
    # «tief/../..» liegt dem Verweis nach noch im Ordner, als Text gekürzt nicht mehr.
    (laden / "a" / "b" / "c").mkdir(parents=True)
    (laden / "tief").symlink_to(laden / "a" / "b" / "c")
    return laden


HINAUS = {
    "relativ": "../privat.png", "tiefer": "sub/../../privat.png", "absolut": "{fremd}",
    "prozent": "..%2Fprivat.png", "prozent-punkte": "%2e%2e/privat.png", "prozent-doppelt": "%252e%252e/privat.png",
    "prozent-dreifach": "%25252e%25252e%25252fprivat.png", "rueckstrich": "..\\privat.png",
    "rueckstrich-prozent": "..%5Cprivat.png", "file": "file://{fremd}", "FILE": "FILE://{fremd}",
    "http": "http://192.0.2.1/privat.png", "laufwerk": "C:\\privat.png", "freigabe": "\\\\192.0.2.1\\b.png",
    "verknuepfte-datei": "verknuepft.png", "verknuepfter-ordner": "ordner/privat.png",
    "nicht-da": "../gibt-es-nicht.png", "nullzeichen": "a\0b.png", "leerraum": " ../privat.png",
    "daten-ohne-base64": "data:/../../privat.png", "daten-absolut": "data:{fremd}",
    "netz-mit-punkten": "http://../../../privat.png", "verknuepfung-und-zurueck": "tief/../../privat.png",
    "hinaus-und-zurueck": "ordner/../eigen.png",
}
hinaus = pytest.mark.parametrize("verweis", HINAUS.values(), ids=HINAUS)


# ── 1. glb und glTF ───────────────────────────────────────────────────────────────────

@hinaus
@pytest.mark.parametrize("endung", [".glb", ".gltf"])
@pytest.mark.parametrize("stelle", ["bild", "puffer"])
def test_ein_verweis_hinaus_wird_abgelehnt(platte, verweis, endung, stelle):
    verweis = verweis.format(fremd=platte.parent / "privat.png")
    js = _gltf(**{stelle: verweis})
    datei = platte / f"haus{endung}"
    datei.write_bytes(_glb(js) if endung == ".glb" else json.dumps(js).encode())
    befund = einlass.sichte(datei)
    if verweis != HINAUS["http"]:               # die reine Netzadresse weist erst der Umwandler ab
        assert befund["brauchbar"] is False
        assert "ausserhalb ihres Ordners" in befund["grund"] and NEU in befund["naechster_schritt"]
    else:
        assert befund["brauchbar"] is True
    assert "privat" not in str(befund["grund"]) + str(befund["naechster_schritt"])
    bericht = importeur.importiere(datei, platte / "aus.glb")
    assert bericht["status"] == "abgelehnt" and bericht["glb_path"] is None


def test_zu_tief_verschachtelt_heisst_nein(platte):
    """Was hier niemand lesen kann, liest Blender vielleicht."""
    tief = b'{"asset":{"version":"2.0"},"extras":' + b"[" * 200_000 + b"]" * 200_000 + b"}"
    tief += b" " * (-len(tief) % 4)
    roh = struct.pack("<4sII", b"glTF", 2, 20 + len(tief)) + struct.pack("<I4s", len(tief), b"JSON") + tief
    assert "lässt sich nicht prüfen" in einlass.satz_fremde_verweise(roh)
    (platte / "haus.glb").write_bytes(roh)
    assert einlass.sichte(platte / "haus.glb")["brauchbar"] is False
    assert not modellladen.lade(platte, "haus.gltf", tief).get("geladen")


def test_auch_ein_verweis_in_einer_erweiterung_zaehlt(platte):
    datei = platte / "haus.glb"
    datei.write_bytes(_glb(_gltf(extensions={"X_medien": {"teile": [{"uri": "../privat.png"}]}})))
    assert einlass.sichte(datei)["brauchbar"] is False


def test_eine_gltf_unter_dem_namen_glb_wird_ebenso_gelesen(platte):
    datei = platte / "haus.glb"
    datei.write_bytes(b" " * 5000 + json.dumps(_gltf("../privat.png")).encode())
    assert einlass.sichte(datei)["brauchbar"] is False


@pytest.mark.parametrize("verweis", [None, "data:image/png;base64,iVBORw0KGgo=", "eigen.png", "sub/eigen.png",
                                     "./eigen.png", "sub/../eigen.png", "sub%2Feigen.png", "fehlt.png",
                                     "Fassade Süd.png", "a..b.png"])
@pytest.mark.parametrize("endung", [".glb", ".gltf"])
def test_eingebettet_und_daneben_geht_wie_bisher(platte, verweis, endung):
    js = _gltf(verweis, extras={"uri": "../nur eine Notiz"})
    datei = platte / f"haus{endung}"
    datei.write_bytes(_glb(js) if endung == ".glb" else json.dumps(js).encode())
    assert einlass.sichte(datei)["brauchbar"] is True


def test_die_laenge_einer_fremden_nebendatei_wird_nicht_verraten(platte):
    """Der Sichtgang mass schon bisher Nebendateien; bei fremden darf er das nicht."""
    js = _gltf()
    js["buffers"].append({"byteLength": 10 ** 6, "uri": "../privat.png"})
    datei = platte / "haus.gltf"
    datei.write_text(json.dumps(js))
    grund = einlass.sichte(datei)["grund"]
    assert "zu kurz" not in grund and str((platte.parent / "privat.png").stat().st_size) not in grund


def test_der_satz_nennt_die_zahl(platte):
    datei = platte / "haus.glb"
    datei.write_bytes(_glb(_gltf("../a.png", puffer="../b.bin")))
    assert "verweist auf 2 Dateien ausserhalb" in einlass.sichte(datei)["grund"]


# ── 2. die Wege herein ────────────────────────────────────────────────────────────────

FREMDE = _glb(_gltf("../privat.png"))
EIGENE = _glb(_gltf())


def _szene() -> dict:
    return {"schema": "kosmovis.render-scene/v1", "geometry": {"format": "glb"},
            "cameras": "auto", "render": {"resolution": [64, 64]}, "vis": {"skip": True}}


def test_datei_laden_lehnt_ab_und_legt_keine_mappe_an(tmp_path):
    start = tmp_path / "mappen" / "Start"
    start.mkdir(parents=True)
    ergebnis = modellladen.lade(start, "Haus.glb", FREMDE)
    assert ergebnis["stand"] == "fehler" and NEU in ergebnis["satz"]
    assert [p.name for p in start.parent.iterdir()] == ["Start"]


@pytest.mark.parametrize("als_datei", [False, True], ids=["bytes", "datei"])
def test_ein_auftrag_ueber_den_server_wird_abgelehnt(tmp_path, als_datei):
    """``knotenweg.lege_an`` ist die Annahme hinter ``POST /bruecke/jobs``: Knotenansicht und KosmoOrbit."""
    ablage = tmp_path / "ablage"
    ablage.mkdir()

    def bestelle(inhalt):
        if als_datei:
            (tmp_path / "herein.teil").write_bytes(inhalt)
            inhalt = tmp_path / "herein.teil"
        return knotenweg.lege_an(ablage, _szene(), inhalt, "model.glb")

    with pytest.raises(knotenweg.KnotenwegError, match=NEU):
        bestelle(FREMDE)
    assert not list(ablage.glob("vis-*"))
    assert bestelle(EIGENE)["job_id"]


def test_eine_variante_auf_einem_alten_modell_wird_abgelehnt(tmp_path, monkeypatch):
    """Ohne neue Modelldatei: das Modell liegt schon da, vielleicht von vor A1492."""
    alt = tmp_path / "alt" / "model.glb"
    alt.parent.mkdir()
    monkeypatch.setattr(knotenweg, "modell_der_grundlage", lambda *_: alt)
    szene = {**_szene(), "vis": {"grundlage": "gl-" + "0" * 16}}
    alt.write_bytes(FREMDE)
    with pytest.raises(knotenweg.KnotenwegError, match=NEU):
        knotenweg.lege_an(tmp_path / "ablage", szene, None)
    alt.write_bytes(EIGENE)
    assert knotenweg.lege_an(tmp_path / "ablage", szene, None)["job_id"]


def test_eine_auftragsdatei_im_ordner_wird_nicht_gerechnet(tmp_path):
    zettel = knotenweg.lege_an(tmp_path, _szene(), EIGENE, "model.glb")
    ordner = tmp_path / zettel["job_id"]
    assert not any("ausserhalb" in m for m in bruecke.lies_auftrag(ordner)["maengel"])
    (ordner / bruecke.DATEI_MODELL).write_bytes(FREMDE)
    assert any(NEU in m for m in bruecke.lies_auftrag(ordner)["maengel"])


def test_die_eigene_ablage_nimmt_es_nicht(tmp_path, monkeypatch):
    monkeypatch.setenv(werkzeuge.UMGEBUNG_JOBS, str(tmp_path / "jobs"))
    modell = tmp_path / "modell.glb"
    modell.write_bytes(EIGENE)
    werkzeuge.enqueue_render({"glb_path": str(modell), "up_axis": "Y", "bbox": [[0, 0, 0], [20, 15, 10]],
                              "approval_token": jobs.TOKEN_PRAEFIX + "TEST"})
    ordner = next(p for p in (tmp_path / "jobs").iterdir() if p.is_dir())
    assert not any("ausserhalb" in m for m in eigene_quelle.lies_auftrag(ordner)["maengel"])
    modell.write_bytes(FREMDE)
    assert any(NEU in m for m in eigene_quelle.lies_auftrag(ordner)["maengel"])


def test_der_abholer_oeffnet_es_auch_dann_nicht(tmp_path):
    """Die letzte Stelle vor Blender, falls die Datei nach der Prüfung getauscht wurde."""
    modell = tmp_path / "auftrag" / "model.glb"
    modell.parent.mkdir()
    modell.write_bytes(FREMDE)
    gerufen = []
    verarbeite = abholer.verarbeiter(out_wurzel=tmp_path / "aus", _multipass=lambda *a, **k: gerufen.append(a))
    with pytest.raises(abholer.AbholerError, match=NEU):
        verarbeite({"modell": modell, "job_id": "vis-1-aaaaaa", "verzeichnis": modell.parent,
                    "szene": {"kameras": "auto", "aufloesung": 64, "hoehe": 64, "samples": 1, "prompt": "x"}})
    assert not gerufen


# ── 3. Collada, X3D, OBJ: was vor Blender zu sehen ist ────────────────────────────────

DAE = ('<?xml version="1.0"?><COLLADA><node id="n"><instance_geometry url="{}"/></node>'
       '<channel target="n/transform.X"/></COLLADA>')


@pytest.mark.parametrize("weg,frei", [("../fern.dae#g", False), ("{fremd}#g", False), ("&#46;./fern.dae#g", False),
                                      ("file://{fremd}#g", False), ("#g", True), ("nah.dae#g", True),
                                      (" ../fern.dae#g", False), ("&#10;{fremd}#g", False),
                                      ("mitte.dae#g", False), ("%252e%252e/fern.dae#g", False), ("mitte.xml#g", False),
                                      ("tief/unten.dae#g", False), (" mitte.dae#g", False), ("sub/tiefer.dae#g", False), ("kreis.dae#g", True)])
def test_collada_holt_keine_geometrie_von_draussen(platte, weg, frei):
    (platte / "mitte.dae").write_text(DAE.format("mitte2.dae#g"))       # im Ordner, und dann hinaus
    (platte / "nah.dae").write_text(DAE.format("#g"))
    (platte / "mitte2.dae").write_text(DAE.format("../fern.dae#g"))
    (platte / "mitte.xml").write_text(DAE.format("../fern.dae#g"))
    # Als Text gekürzt führt «tief/../../fern.dae» hinaus, dem Verweis «tief» gefolgt nicht.
    (platte / "tief" / "unten.dae").write_text(DAE.format("../../fern.dae#g"))
    (platte / "sub" / "tiefer.dae").write_text(DAE.format("../../fern.dae#g"))
    (platte / "kreis.dae").write_text(DAE.format("sub/zurueck.dae#g"))
    (platte / "sub" / "zurueck.dae").write_text(DAE.format("../kreis.dae#g"))
    datei = platte / "haus.dae"
    datei.write_text(DAE.format(weg.format(fremd=platte.parent / "fern.dae")))
    assert (einlass.satz_fremde_verweise(datei) is None) is frei
    assert (einlass.sichte(datei)["brauchbar"] is not False) is frei


def test_was_in_collada_kein_verweis_auf_eine_datei_ist(platte):
    text = DAE.format("#g").replace('target="n/', 'source="#s" target="Bau:Tor/')
    link = '<extra><technique><hilfe url="https://beispiel.invalid/hilfe"/></technique></extra>'
    (platte / "haus.dae").write_text(text.replace("</COLLADA>", link + "</COLLADA>"))
    assert einlass.satz_fremde_verweise(platte / "haus.dae") is None
    # Dieselbe Adresse ausserhalb der Notiz, und ein Pfad in der Notiz: beides nein.
    (platte / "haus.dae").write_text(text.replace("</COLLADA>", link + '<a url="https://beispiel.invalid/b"/></COLLADA>'))
    assert einlass.satz_fremde_verweise(platte / "haus.dae")


def test_ein_collada_teil_das_niemand_findet(platte):
    """Blender liest «%FC» als altes ü und findet die Datei. Was hier fehlt, gilt darum nicht als harmlos."""
    (platte / "haus.dae").write_text(DAE.format("Fl%FCgel.dae#g"))
    assert "lässt sich nicht prüfen" in einlass.satz_fremde_verweise(platte / "haus.dae")


@pytest.mark.parametrize("reihe", [("tief/t.dae", "a/b/c/t.dae"), ("a/b/c/t.dae", "tief/t.dae")])
def test_dasselbe_collada_teil_auf_zwei_wegen(platte, reihe):
    """Über den Verweis «tief» führt «../../» als Text hinaus, über «a/b/c» nicht."""
    (platte / "a" / "b" / "c" / "t.dae").write_text(DAE.format("../../fern.dae#g"))
    (platte / "a" / "fern.dae").write_text(DAE.format("#g"))
    (platte / "haus.dae").write_text(DAE.format(reihe[0] + "#g").replace(
        "</node>", f'<instance_geometry url="{reihe[1]}#g"/></node>'))
    assert "ausserhalb" in einlass.satz_fremde_verweise(platte / "haus.dae")
    (platte / "haus.dae").write_text(DAE.format("a/b/c/t.dae#g"))
    assert einlass.satz_fremde_verweise(platte / "haus.dae") is None


def test_collada_teile_ohne_ende(platte):
    (platte / "im").symlink_to(platte)
    (platte / "haus.dae").write_text(DAE.format("im/haus.dae#g"))
    assert einlass.satz_fremde_verweise(platte / "haus.dae")


def test_eine_lange_kette_von_prozentzeichen_haelt_nichts_auf(platte):
    beginn = time.monotonic()
    assert einlass.liegt_draussen("%" + "25" * 100_000, platte)
    assert time.monotonic() - beginn < 1


def test_collada_auch_ueber_einen_kanal(platte):
    (platte / "haus.dae").write_text(DAE.format("#g").replace('target="n/', 'source="../fern.dae#a" target="n/'))
    assert einlass.satz_fremde_verweise(platte / "haus.dae")


def test_x3d_auch_gepackt_und_als_vorlage(platte):
    text = b'<X3D><Scene><ExternProtoDeclare name="p" url="%s"/></Scene></X3D>'
    for url, frei in ((b"nah.x3d", True), (b"../fern.x3d", False)):
        for packe in (bytes, gzip.compress):
            (platte / "haus.x3d").write_bytes(packe(text % url))
            assert (einlass.satz_fremde_verweise(platte / "haus.x3d") is None) is frei


@pytest.mark.parametrize("url,frei", [("../fern.x3d", False), ("'nah.x3d' '../fern.x3d'", False), ("nah.x3d", True)])
def test_x3d_holt_keine_geometrie_von_draussen(platte, url, frei):
    datei = platte / "haus.x3d"
    datei.write_text(f'<?xml version="1.0"?><X3D><Scene><Inline url="{url}"/></Scene></X3D>'.replace("'", "&quot;"))
    assert (einlass.satz_fremde_verweise(datei) is None) is frei


def _starte(bericht, befehle):
    def starte(cmd, _frist):
        befehle.append(cmd)
        Path(cmd[cmd.index("--report") + 1]).write_text(json.dumps(bericht), encoding="utf-8")
        return types.SimpleNamespace(returncode=0, stdout="", stderr="")
    return starte


@pytest.fixture
def blender_da(monkeypatch):
    monkeypatch.setattr(seams, "finde_blender", lambda: "blender")


def test_ein_unlesbares_collada_geht_nicht_zu_blender(platte, blender_da):
    (platte / "haus.dae").write_text('<?xml version="1.0" encoding="gibtesnicht"?><COLLADA/>')
    befehle = []
    bericht = importeur.importiere(platte / "haus.dae", platte / "aus.glb", _starte=_starte({}, befehle))
    assert bericht["status"] == "abgelehnt" and not befehle


OBJ = "mtllib {}\nv 0 0 0\nv 1 0 0\nv 0 1 0\nusemtl a\nf 1 2 3\n"


@pytest.mark.parametrize("zeile,draussen", [
    ("haus.mtl", False), ("sub/haus.mtl", False), ("Haus am Hang.mtl", False), ("../fern.mtl", True),
    ("{fremd}", True), ("nah.mtl ../fern.mtl", True), ("\\\n../fern.mtl", True), ('"../fern.mtl"', True),
    ("ordner/fern.mtl", True), ("haus.mtl\n# mtllib ../fern.mtl", False), ("haus.mtl\n \t mtllib ../fern.mtl", True),
    ("a b/../../fern.mtl", True), ("x" * 9000, True)])
def test_eine_materialdatei_von_draussen_faellt_weg(platte, blender_da, zeile, draussen):
    datei = platte / "haus.obj"
    datei.write_text(OBJ.format(zeile.format(fremd=platte.parent / "fern.mtl")))
    befehle = []
    bericht = importeur.importiere(datei, platte / "aus.glb",
                                   _starte=_starte({"status": "ok", "warnungen": []}, befehle))
    assert bericht["status"] == "ok" and ("--ohne-material" in befehle[0]) is draussen


def test_auch_die_mtl_die_blender_von_selbst_sucht(platte):
    (platte / "haus.mtl").symlink_to(platte.parent / "fern.mtl")
    (platte / "haus.obj").write_text(OBJ.format("andere.mtl"))
    assert einlass.obj_material_draussen(platte / "haus.obj")


def test_ein_name_mit_leerzeichen_kann_auch_ein_verweis_sein(platte):
    (platte / "Haus am Hang.mtl").symlink_to(platte.parent / "fern.mtl")
    (platte / "haus.obj").write_text(OBJ.format("Haus am Hang.mtl"))
    assert einlass.obj_material_draussen(platte / "haus.obj")


def test_eine_mtl_mit_umlaut_in_alter_kodierung(platte):
    name = "Fl\xfcgel.mtl".encode("latin-1")
    (platte / "haus.obj").write_bytes(OBJ.encode().replace(b"{}", name))
    assert not einlass.obj_material_draussen(platte / "haus.obj")
    Path(os.fsdecode(bytes(platte) + b"/" + name)).symlink_to(platte.parent / "fern.mtl")
    assert einlass.obj_material_draussen(platte / "haus.obj")


def test_eine_obj_mit_alten_zeilenenden_haelt_nichts_auf(platte):
    (platte / "haus.obj").write_bytes(b"mtllib haus.mtl\r" + b"v 0.1 0.2 0.3\r" * 200_000 + b"\\" * 50_000)
    beginn = time.monotonic()
    assert einlass.obj_material_draussen(platte / "haus.obj")
    assert time.monotonic() - beginn < 2


def test_eine_usd_mit_fremden_teilen_wird_mit_satz_abgelehnt(platte, blender_da):
    (platte / "haus.usda").write_text("#usda 1.0\n")
    bericht = importeur.importiere(platte / "haus.usda", platte / "aus.glb", _starte=_starte(
        {"status": "abgelehnt", "glb_path": None, "error": "holt Teile von ausserhalb"}, []))
    assert bericht["status"] == "abgelehnt" and bericht["grund"] == "holt Teile von ausserhalb"
    assert NEU in bericht["naechster_schritt"]


# ── 4. der Filter im Runner ───────────────────────────────────────────────────────────

class _Bilder(list):
    def __init__(self, *bilder):
        super().__init__(types.SimpleNamespace(**{"packed_file": None, "source": "FILE", "tiles": (), **b})
                         for b in bilder)


@pytest.fixture
def runner(monkeypatch):
    bpy = types.ModuleType("bpy")
    bpy.path = types.SimpleNamespace(abspath=str)
    bpy.data = types.SimpleNamespace(images=_Bilder())
    monkeypatch.setitem(sys.modules, "bpy", bpy)
    spez = importlib.util.spec_from_file_location("runner_a1492", RUNNER)
    modul = importlib.util.module_from_spec(spez)
    spez.loader.exec_module(modul)
    return modul


def test_bilder_von_draussen_fallen_weg_und_werden_gezaehlt(runner, platte):
    kachel = types.SimpleNamespace
    (platte / "k.1002.png").symlink_to(platte.parent / "privat.png")
    bleibt = [{"filepath": str(platte / "eigen.png")}, {"filepath": ""},
              {"filepath": str(platte.parent / "privat.png"), "packed_file": object()},     # steckte in der Datei
              {"filepath": str(platte / "n.<UDIM>.png"), "source": "TILED", "tiles": [kachel(number=1001)]}]
    faellt = [{"filepath": str(platte.parent / "privat.png")}, {"filepath": str(platte / "verknuepft.png")},
              {"filepath": str(platte / "ordner" / "privat.png")}, {"filepath": f"{platte}/../privat.png"},
              {"filepath": str(platte.parent / "gibt-es-nicht.png")},
              {"filepath": str(platte / "k.<UDIM>.png"), "source": "TILED",
               "tiles": [kachel(number=1001), kachel(number=1002)]}]
    runner.bpy.data.images = _Bilder(*bleibt, *faellt)
    assert runner._bilder_von_draussen(platte) == len(faellt)
    assert [b.filepath for b in runner.bpy.data.images] == [b["filepath"] for b in bleibt]


def test_ohne_pruefung_keine_usd(runner, platte, monkeypatch):
    monkeypatch.setitem(sys.modules, "pxr", None)
    assert "kann nicht prüfen" in runner._usd_von_draussen(platte / "haus.usda")


@pytest.mark.parametrize("verweis", [v for v in HINAUS.values() if not set(v) & set(" :%\\\\")])
def test_runner_und_einlass_messen_gleich(runner, platte, verweis):
    """Das Mass steht zweimal da, weil der Runner das Produkt nicht importieren darf."""
    verweis = verweis.format(fremd=platte.parent / "privat.png")
    assert runner._liegt_draussen(platte / verweis, platte) and einlass.liegt_draussen(verweis, platte)
    assert not runner._liegt_draussen(platte / "sub/eigen.png", platte)


# ── 5. mit dem echten Blender ─────────────────────────────────────────────────────────

USDA = '''#usda 1.0
( defaultPrim = "W" )
def Xform "W" {{
 def Mesh "M" ( prepend apiSchemas = ["MaterialBindingAPI"] ) {{
  int[] faceVertexCounts = [3]
  int[] faceVertexIndices = [0, 1, 2]
  point3f[] points = [(0, 0, 0), (1, 0, 0), (0, 1, 0)]
  texCoord2f[] primvars:st = [(0, 0), (1, 0), (0, 1)] ( interpolation = "vertex" )
  rel material:binding = </W/Mat>
 }}
 def Material "Mat" {{
  token outputs:surface.connect = </W/Mat/S.outputs:surface>
  def Shader "S" {{
   uniform token info:id = "UsdPreviewSurface"
   color3f inputs:diffuseColor.connect = </W/Mat/T.outputs:rgb>
   token outputs:surface
  }}
  def Shader "T" {{
   uniform token info:id = "UsdUVTexture"
   asset inputs:file = @{}@
   float3 outputs:rgb
  }}
 }}
}}
'''


def _blender_fehlt() -> bool:
    try:
        return not seams.finde_blender()
    except seams.SeamError:
        return True


mit_blender = pytest.mark.skipif(_blender_fehlt(), reason="Blender fehlt hier")


@mit_blender
@pytest.mark.parametrize("bild,kommt", [("eigen.png", True), ("../privat.png", False), ("verknuepft.png", False)])
@pytest.mark.parametrize("endung", [".obj", ".usda"])
def test_mit_echtem_blender_kommt_nur_das_eigene_bild_mit(platte, endung, bild, kommt):
    datei = platte / f"haus{endung}"
    if endung == ".obj":
        datei.write_text("mtllib haus.mtl\nv 0 0 0\nv 1 0 0\nv 0 1 0\nvt 0 0\nvt 1 0\nvt 0 1\nusemtl a\n"
                         "f 1/1 2/2 3/3\n")
        (platte / "haus.mtl").write_text(f"newmtl a\nKd 1 1 1\nmap_Kd {bild}\n")
    else:
        datei.write_text(USDA.format(bild))
    bericht = importeur.importiere(datei, platte / "aus" / "modell.glb")
    assert bericht["status"] == "ok", bericht
    roh = Path(bericht["glb_path"]).read_bytes()
    assert (platte.parent / "privat.png").read_bytes() not in roh
    assert ((platte / "eigen.png").read_bytes() in roh) is kommt
    assert any("Ein Bild kommt nicht mit" in h for h in bericht["hinweise"]) is not kommt


@mit_blender
def test_mit_echtem_blender_holt_eine_usd_keine_fremde_ebene(platte):
    (platte.parent / "fern.usda").write_text(USDA.format("privat.png"))
    (platte / "haus.usda").write_text("#usda 1.0\n( subLayers = [@../fern.usda@] )\n")
    bericht = importeur.importiere(platte / "haus.usda", platte / "aus" / "modell.glb")
    assert bericht["status"] == "abgelehnt" and "einer Datei ausserhalb" in bericht["grund"]
    assert not (platte / "aus" / "modell.glb").exists()


def _farben(glb) -> dict:
    roh = Path(glb).read_bytes()
    js = json.loads(roh[20:20 + int.from_bytes(roh[12:16], "little")])
    return {m["name"]: m.get("pbrMetallicRoughness", {}).get("baseColorFactor") for m in js.get("materials", [])}


@mit_blender
@pytest.mark.parametrize("mtl", ["../fern.mtl", "haus.mtl"])
def test_mit_echtem_blender_bleiben_fremde_farben_weg(platte, mtl):
    """Name ja (er steht in der OBJ), Farbe und Bild nein."""
    (platte / mtl).write_text("newmtl Wand\nKd 0.2 0.4 0.6\nmap_Ks eigen.png\n")
    (platte / "haus.obj").write_text(OBJ.format(mtl).replace("usemtl a", "usemtl Wand"))
    bericht = importeur.importiere(platte / "haus.obj", platte / "aus" / "modell.glb")
    farben = _farben(bericht["glb_path"])
    assert list(farben) == ["Wand"]
    fremd = mtl.startswith("..")
    assert (farben["Wand"] is None or farben["Wand"][0] == farben["Wand"][2]) is fremd, farben
    assert any("Farben kommen nicht mit" in h for h in bericht["hinweise"]) is fremd
    assert not any("Bild kommt nicht mit" in h for h in bericht["hinweise"]), "die Warnung zur MTL genügt"


@mit_blender
@pytest.mark.parametrize("wie", ["clip", "archiv", "ARCHIV", "mtlx", "mtlx-utf-16"])
def test_mit_echtem_blender_auch_auf_umwegen_nicht(platte, wie):
    (platte.parent / "fern.usda").write_text(USDA.format("privat.png"))
    if wie == "clip":
        text = ('#usda 1.0\n( defaultPrim = "W" )\ndef Xform "W" (\n clips = { dictionary default = {\n'
                '  asset[] assetPaths = [@../fern.usda@]\n  string primPath = "/W"\n'
                '  double2[] active = [(0, 0)]\n  double2[] times = [(0, 0)]\n } }\n) {}\n')
    elif wie.lower() == "archiv":
        endung = "usdz" if wie == "archiv" else "USDZ"
        with zipfile.ZipFile(platte.parent / f"fern.{endung}", "w") as z:
            z.write(platte / "eigen.png", "bild.png")
        text = USDA.format(f"../fern.{endung}[bild.png]")
    else:
        (platte / "stoff.mtlx").write_text('<?xml version="1.0"?><materialx version="1.38" '
                                           'xmlns:xi="http://www.w3.org/2001/XInclude"><xi:include '
                                           'href="../fern.mtlx"/></materialx>',
                                           encoding="utf-16" if wie.endswith("16") else "utf-8")
        (platte.parent / "fern.mtlx").write_text('<?xml version="1.0"?><materialx version="1.38"/>')
        text = USDA.format("eigen.png").replace('def Material "Mat" {', 'def "X" ( prepend references = '
                                                 '@stoff.mtlx@</MaterialX> ) {}\n def Material "Mat" {')
    (platte / "haus.usda").write_text(text)
    try:
        bericht = importeur.importiere(platte / "haus.usda", platte / "aus" / "modell.glb")
    except importeur.ImporteurError:            # Blender vor 5 bricht bei «.USDZ» selbst ab
        assert wie == "ARCHIV" and not (platte / "aus" / "modell.glb").exists()
        return
    assert bericht["status"] == "abgelehnt" and any(
        w in bericht["grund"] for w in ("ausserhalb", "einbindet")), bericht


@mit_blender
def test_mit_echtem_blender_geht_eine_usd_im_ordner_mit_klammern(platte):
    ordner = platte / "Haus [alt]"
    ordner.mkdir()
    (ordner / "teil.usda").write_text(USDA.format(""))
    (ordner / "haus.usda").write_text("#usda 1.0\n( subLayers = [@teil.usda@] )\n")
    bericht = importeur.importiere(ordner / "haus.usda", ordner / "aus" / "modell.glb")
    assert bericht["status"] == "ok", bericht
