"""Bild daneben kommt mit (A1562): Nennt eine USD oder ein Collada einen Pfad von einem anderen Rechner und
liegt das Bild neben der Datei, gilt dieses, wie beim OBJ. Der fremde Pfad wird nie angefasst.

Ob draussen etwas geöffnet wird, meldet der Kern des Betriebssystems (``Waechter`` aus A1524).
"""
from __future__ import annotations

import gzip
import json
import os
import time
from pathlib import Path

import pytest

from test_a1492_glb_verweis import USDA, _png, mit_blender, platte  # noqa: F401
from test_a1524_verweise_zuerst import Waechter, _baue, _dae, _hat, _lade, fremd  # noqa: F401

from aiimaging import einlass

WAND = _png((11, 22, 33))
#: So steht der Pfad in Dateien von einem anderen Rechner; der letzte zeigt in einen Ordner, der nicht mitkam.
PFADE = {"laufwerk": "C:\\Projekt\\tex\\{}", "absolut": "/anderswo/tex/{}", "hinauf": "../../tex/{}",
         "adresse": "file:///C:/Projekt/tex/{}", "freigabe": "\\\\buero\\projekt\\{}", "unterordner": "texturen/{}"}


def _braucht(art: str) -> None:
    if art.startswith("dae") and not _hat("wm.collada_import"):
        pytest.skip("dieses Blender liest das Format nicht")


def _bildsaetze(ergebnis) -> list[str]:
    """Die Sätze zu Bildern; zu Collada steht immer noch einer zur Blender-Fassung da."""
    return [h for h in ergebnis[3]["hinweise"] if "Bild" in h]


def _glb(ergebnis) -> bytes:
    assert ergebnis[0] == "ok", ergebnis
    return Path(ergebnis[3]["glb_path"]).read_bytes()


# ================================================================ Satz 1: das Bild daneben kommt mit

@mit_blender
@pytest.mark.parametrize("pfad", PFADE)
@pytest.mark.parametrize("art", ["usd-bild", "dae-bild"])
def test_das_bild_daneben_kommt_mit(platte, art, pfad):                                    # noqa: F811
    _braucht(art)
    (platte / "Wand.png").write_bytes(WAND)
    vorher = _baue(art, platte, PFADE[pfad].format("Wand.png")).read_bytes()
    datei = next(platte.glob("haus.*"))
    ergebnis = _lade(datei, platte.parent / "aus" / "modell.glb")
    assert WAND in _glb(ergebnis) and not _bildsaetze(ergebnis), ergebnis[2]
    assert datei.read_bytes() == vorher, "das Modell bleibt, wie es war"


@mit_blender
@pytest.mark.parametrize("art, pfad, name", [
    ("usd-bild", "C:\\Projekt\\tex\\{}", "Wand Süd & Nord.png"), ("usd-bild", "file:///C:/tex/Wand%20S%C3%BCd.png", "Wand Süd.png"),
    ("dae-bild", "C:\\Projekt\\Wand Süd &amp; Nord.png", "Wand Süd & Nord.png"),
    ("dae-bild", "file:///C:/tex/Wand%20S%C3%BCd.png", "Wand Süd.png"), ("dae-bild", "/x/a%2520b.png", "a%20b.png")])
def test_auch_mit_leerzeichen_und_umlaut(platte, art, pfad, name):                         # noqa: F811
    _braucht(art)
    (platte / name).write_bytes(WAND)
    ergebnis = _lade(_baue(art, platte, pfad.format(name)), platte.parent / "aus" / "modell.glb")
    assert WAND in _glb(ergebnis) and not _bildsaetze(ergebnis), ergebnis[2]


@mit_blender
@pytest.mark.parametrize("wo", [".", "sub"])
def test_aus_einem_teil_im_unterordner(platte, wo):                                        # noqa: F811
    """Eine USD nennt ihre Oberflächen oft in einem Teil. Es gilt das Bild neben ihm oder neben dem Modell."""
    (platte / wo / "Wand.png").write_bytes(WAND)
    (platte / "haus.usda").write_text('#usda 1.0\n( defaultPrim = "W"\n subLayers = [@sub/teil.usda@] )\n')
    (platte / "sub" / "teil.usda").write_text(USDA.format("C:\\Projekt\\Wand.png"))
    ergebnis = _lade(platte / "haus.usda", platte.parent / "aus" / "modell.glb")
    assert WAND in _glb(ergebnis) and not _bildsaetze(ergebnis), ergebnis[2]


@mit_blender
def test_kacheln_daneben_kommen_mit(platte):                                               # noqa: F811
    (platte / "k.1001.png").write_bytes(WAND)
    ergebnis = _lade(_baue("usd-bild", platte, "D:\\tex\\k.<UDIM>.png"), platte.parent / "aus" / "modell.glb")
    assert ergebnis[0] == "ok" and not _bildsaetze(ergebnis), ergebnis[2]
    (platte / "k.1002.png").symlink_to(platte.parent / "privat.png")       # eine Kachel führt hinaus: keine
    ergebnis = _lade(platte / "haus.usda", platte.parent / "aus" / "modell.glb")
    assert any("Ein Bild kommt nicht mit" in h for h in ergebnis[2]), ergebnis[2]


# ==================================================== Satz 2: der fremde Pfad bleibt zu, Verknüpfungen auch

@mit_blender
@pytest.mark.parametrize("art", ["usd-bild", "usd-in-ebene", "dae-bild"])
def test_es_gilt_das_daneben_und_nicht_das_fremde(platte, fremd, art):                     # noqa: F811
    _braucht(art)
    (platte / "da.png").write_bytes(WAND)
    datei = _baue(art, platte, str(fremd / "da.png"))
    with Waechter(fremd) as w:
        ergebnis = _lade(datei, platte.parent / "aus" / "modell.glb")
        assert not w.geoeffnet()
    glb = _glb(ergebnis)
    assert WAND in glb and (fremd / "da.png").read_bytes() not in glb and not _bildsaetze(ergebnis), ergebnis[2]


@mit_blender
@pytest.mark.parametrize("ziel", ["draussen", "drinnen"])
@pytest.mark.parametrize("art", ["usd-bild", "dae-bild"])
def test_eine_verknuepfung_daneben_gilt_nicht_als_bild(platte, fremd, art, ziel):          # noqa: F811
    _braucht(art)
    (platte / "Wand.png").symlink_to(fremd / "da.png" if ziel == "draussen" else platte / "eigen.png")
    datei = _baue(art, platte, "C:\\Projekt\\Wand.png")
    with Waechter(fremd) as w:
        ergebnis = _lade(datei, platte.parent / "aus" / "modell.glb")
        assert not w.geoeffnet()
    glb = _glb(ergebnis)
    assert (fremd / "da.png").read_bytes() not in glb and (platte / "eigen.png").read_bytes() not in glb
    assert any("Ein Bild kommt nicht mit, es liegt ausserhalb" in h for h in ergebnis[2]), ergebnis[2]


@mit_blender
def test_ein_fremder_teil_der_szene_bleibt_abgelehnt(platte):                              # noqa: F811
    """Nur Bilder gelten von daneben. Ein anderer Teil gleichen Namens wäre womöglich ein anderes Haus."""
    (platte / "teil.usda").write_text(USDA.format(""))
    ergebnis = _lade(_baue("usd-verweis", platte, "C:/Projekt/teil.usda"), platte.parent / "aus" / "modell.glb")
    assert ergebnis[0] == "abgelehnt" and "ausserhalb" in ergebnis[1], ergebnis[:2]


@pytest.mark.parametrize("verweis", ["C:\\x\\Wand.png", "\\\\rechner\\Wand.png", "/rechner/Wand.png", "file://rechner/Wand.png",
                                     "/rechner/C:Wand.png"])
def test_vom_fremden_pfad_wird_nur_der_name_gefragt(platte, monkeypatch, tmp_path, verweis):   # noqa: F811
    (platte / "haus.dae").write_text(_dae(verweis))
    (platte / "Wand.png").symlink_to("/rechner/geheim.png")
    gefragt, echt, lecht = [], os.stat, os.lstat
    monkeypatch.setattr(os, "stat", lambda p, *a, **k: gefragt.append(str(p)) or echt(p, *a, **k))
    monkeypatch.setattr(os, "lstat", lambda p, *a, **k: gefragt.append(str(p)) or lecht(p, *a, **k))
    (tmp_path / "buehne").mkdir()
    bereit = einlass.bereite_vor(platte / "haus.dae", tmp_path / "buehne")
    assert (bereit["weg"], bereit["fehlen"]) == (1, 0)
    assert not [p for p in gefragt if "rechner" in p or "geheim" in p or "C:" in p], gefragt


# =================================================================== Satz 3: was fehlt, mit seinem Namen

@mit_blender
@pytest.mark.parametrize("art", ["usd-bild", "dae-bild"])
def test_was_fehlt_wird_genannt_und_ausserhalb_heisst_ausserhalb(platte, art):             # noqa: F811
    _braucht(art)
    ergebnis = _lade(_baue(art, platte, "texturen/Wand.png"), platte.parent / "aus" / "modell.glb")
    saetze = " ".join(ergebnis[3]["hinweise"])
    assert "Ein Bild fehlt neben der Datei." in saetze and "Fehlendes Bild: «Wand.png»." in saetze
    assert "ausserhalb" not in saetze and "texturen" not in json.dumps(ergebnis[3], default=str)
    ergebnis = _lade(_baue(art, platte, "C:\\Projekt\\Wand.png"), platte.parent / "aus" / "modell.glb")
    saetze = " ".join(ergebnis[3]["hinweise"])
    assert "Ein Bild kommt nicht mit, es liegt ausserhalb" in saetze and "ehlend" not in saetze


@pytest.mark.parametrize("namen, satz", [
    ([], []), (["C:\\x\\a.png"], ["Fehlendes Bild: «a.png»."]), (["x/b", "a", "y/b"], ["Fehlende Bilder: «a» und «b»."]),
    (list("fedcba"), ["Fehlende Bilder: «a», «b», «c» und 3 weitere."]), (["a\n\x1b[2Jb", ""], ["Fehlendes Bild: «a [2Jb»."]),
    (["x" * 500], ["Fehlendes Bild: «" + "x" * 59 + "…»."])])
def test_der_satz_nennt_namen_und_nie_einen_pfad(namen, satz):
    assert einlass.satz_fehlende_namen(namen) == satz


# ============================================================== ohne Blender: was es vom Collada bekommt

@pytest.mark.parametrize("kodierung", ["utf-8", "iso-8859-1", "utf-16", "utf-8.gz"])
def test_im_collada_steht_danach_der_name_daneben(platte, tmp_path, kodierung):            # noqa: F811
    art, _, gepackt = kodierung.partition(".")
    (platte / "Wand Süd.png").write_bytes(WAND)
    text = _dae("C:\\P\\Wand Süd.png", "eigen.png", "<![CDATA[D:/x/Wand Süd.png]]>", "../fehlt.png").replace(
        '"1.0"?', f'"1.0" encoding="{art}"?')
    roh = text.encode(art)
    (platte / "haus.dae").write_bytes(gzip.compress(roh) if gepackt else roh)
    buehne = tmp_path / "buehne"
    buehne.mkdir()
    bereit = einlass.bereite_vor(platte / "haus.dae", buehne)
    assert (bereit["weg"], bereit["fehlen"]) == (1, 0)
    assert bereit["datei"].read_bytes().decode(art) == text.replace("C:\\P\\Wand Süd.png", "Wand%20S%C3%BCd.png").replace(
        "D:/x/Wand Süd.png", "Wand%20S%C3%BCd.png").replace("../fehlt.png", "")
    assert (buehne / "Wand Süd.png").read_bytes() == WAND and (buehne / "eigen.png").exists()


@pytest.mark.parametrize("wo", [".", "sub"])
def test_auch_im_teil_eines_collada(platte, tmp_path, wo):                                 # noqa: F811
    (platte / wo / "Wand.png").write_bytes(WAND)
    (platte / "sub" / "teil.dae").write_text(_dae("C:/x/Wand.png"))
    (platte / "haus.dae").write_text(_dae("eigen.png").replace('geometry url="#g"', 'geometry url="sub/teil.dae#g"'))
    buehne = tmp_path / "buehne"
    buehne.mkdir()
    bereit = einlass.bereite_vor(platte / "haus.dae", buehne)
    assert (bereit["weg"], bereit["fehlen"]) == (0, 0)
    name = "Wand.png" if wo == "sub" else "../Wand.png"
    assert (buehne / "sub" / "teil.dae").read_text() == _dae(name)
    assert (buehne / wo / "Wand.png").read_bytes() == WAND


def test_ein_verweis_aus_mehreren_stuecken_bleibt_draussen(platte, tmp_path):              # noqa: F811
    """Den setzt jeder Leser anders zusammen, also gilt auch kein Bild daneben."""
    (platte / "haus.dae").write_text(_dae("<ref>C:/x/eigen.png</ref><ref>C:/y/eigen.png</ref>"))
    (tmp_path / "buehne").mkdir()
    bereit = einlass.bereite_vor(platte / "haus.dae", tmp_path / "buehne")
    assert bereit["weg"] == 1 and "eigen.png" not in bereit["datei"].read_text()


# ============================================ Runde 2: Als Bild gilt nur, was nach Name und Inhalt eines ist

CLIP = '#usda 1.0\ndef Xform "W"\n{{\n def Volume "V"\n {{\n  def OpenVDBAsset "F"\n  {{\n   asset filePath.timeSamples = {{\n' \
       '    0: @{}@,\n   }}\n  }}\n }}\n}}\n'


def _mit_clip(verweis: str) -> str:
    """Ein Haus mit einer Wolke, deren Datei erst der Clip nennt."""
    text = USDA.format("").replace('def Xform "W" {', 'def Xform "W" ( clips = { dictionary default = {\n asset[] assetPaths = [@'
                                   + verweis + '@]\n asset manifestAssetPath = @' + verweis + '@\n string primPath = "/W"\n'
                                   ' double2[] active = [(0, 0)]\n double2[] times = [(0, 0), (1, 1)] } } ) {', 1).rstrip()
    return (text[:text.rindex("}")] + ' def Volume "V" { rel field:density = </W/V/F>\n'
            '  def OpenVDBAsset "F" { asset filePath\n   token fieldName = "density"\n  }\n }\n}\n')


@mit_blender
@pytest.mark.parametrize("verweis, liegt", [
    ("C:/x/clip%2Eusda", "clip.usda"), ("x/clip.usda ", "clip.usda"), ("./clip%2Eusda", "clip.usda"),
    ("clip.usda", "clip.usda"), ("C:/x/clip%252Eusda", "clip%2Eusda"), ("C:/x/CLIP%2EUSDA", "CLIP.USDA"),
    ("C:/x/clip%2Eusda.", "clip.usda."), ("C:/x/clip.png", "clip.png")])
def test_ein_getarnter_clip_oeffnet_nichts(platte, fremd, verweis, liegt):                 # noqa: F811
    (fremd / "da.vdb").write_bytes(b"x")
    (platte / "haus.usda").write_text(_mit_clip(verweis))
    (platte / liegt).write_text(CLIP.format(fremd / "da.vdb"))
    with Waechter(fremd) as w:
        ergebnis = _lade(platte / "haus.usda", platte.parent / "aus" / "modell.glb")
        assert not w.geoeffnet(), ergebnis
    assert ergebnis[0] == "abgelehnt" or ergebnis[2], ergebnis


@mit_blender
@pytest.mark.parametrize("art", ["usd-bild", "dae-bild"])
def test_was_kein_bild_ist_gilt_nicht_als_bild(platte, art):                               # noqa: F811
    _braucht(art)
    (platte / "Wand.png").write_text(USDA.format(""))
    ergebnis = _lade(_baue(art, platte, "C:\\Projekt\\Wand.png"), platte.parent / "aus" / "modell.glb")
    assert ergebnis[0] == "ok" and any("Ein Bild kommt nicht mit" in h for h in ergebnis[2]), ergebnis[2]


#: Die ersten Byte, wie Blender 5.3.1 sie schreibt, und TGA, das keine Kennung hat.
ANFAENGE = {"png": b"\x89PNG\r\n\x1a\n", "jpg": b"\xff\xd8\xff\xe0", "bmp": b"BM", "tif": b"II*\0", "exr": b"\x76\x2f\x31\x01",
            "hdr": b"#?RADIANCE", "webp": b"RIFF\0\0\0\0WEBP", "dds": b"DDS ", "psd": b"8BPS", "jp2": b"\0\0\0\x0cjP  ",
            "tga": bytes([0, 0, 2, *[0] * 9, 4, 0, 4, 0, 24, 0])}


def _runner():
    """Der Umwandler ohne Blender: Hier zählt nur, was er in Dateien liest."""
    import importlib.util
    import sys
    import types
    vorher = sys.modules.get("bpy")
    sys.modules["bpy"] = vorher or types.ModuleType("bpy")
    try:
        spez = importlib.util.spec_from_file_location(
            "import_runner_a1562", Path(einlass.__file__).parent / "runners" / "blender_import_runner.py")
        modul = importlib.util.module_from_spec(spez)
        spez.loader.exec_module(modul)
    finally:
        if vorher is None:
            del sys.modules["bpy"]
    return modul


@pytest.mark.parametrize("name, gilt", [
    ("Wand%20Holz.png", True), ("usda.png", True), ("clip.usda", False), ("clip%252Eusda", False), ("clip%25252Eusda", False),
    ("clip%2Eusdz[wand.png]", False), ("clip%2Eusda:SDF_FORMAT_ARGS:a=b.png", False), ("form%2Eabc", False)])
def test_der_aufgeloeste_name_zaehlt_auch_wenn_der_inhalt_ein_bild_ist(tmp_path, name, gilt):
    (tmp_path / name).write_bytes(ANFAENGE["png"])
    assert bool(_runner()._Suche(tmp_path).bild_daneben(f"C:/x/{name}", tmp_path)) == gilt


def test_an_der_obergrenze_hoert_die_suche_auf(tmp_path):
    for name in ("a.png", "b.png"):
        (tmp_path / name).write_bytes(ANFAENGE["png"])
    suche = _runner()._Suche(tmp_path)
    suche.rest = 150                                        # reicht für ein Bild
    assert suche.bild_daneben("C:/x/a.png", tmp_path) and not suche.zuviel
    assert suche.bild_daneben("C:/x/b.png", tmp_path) is None and suche.zuviel
    assert suche.kacheln(tmp_path / "<UDIM>.png") is None


def test_ein_ordner_wird_nur_einmal_gelesen(tmp_path, monkeypatch):
    (tmp_path / "a.1001.png").write_bytes(ANFAENGE["png"])
    modul, gelesen = _runner(), []
    echt = modul.os.listdir
    monkeypatch.setattr(modul.os, "listdir", lambda ort: gelesen.append(ort) or echt(ort))
    suche = modul._Suche(tmp_path)
    assert [bool(suche.kacheln(tmp_path / f"{n}.<UDIM>.png")) for n in "abc"] == [True, False, False]
    assert gelesen == [tmp_path]


@mit_blender
@pytest.mark.parametrize("verweis, satz", [
    ("C:/x/" + "a" * 300 + ".png", "ausserhalb"), ("C:/x/" + "ä" * 200 + ".png", "ausserhalb"),
    ("x/" + "a" * 300 + ".png", "fehlt"), ("a" * 300 + "/w.png", "fehlt"), ("a" * 300 + "/w.<UDIM>.png", "fehlt")],
    ids=["draussen", "umlaut", "drinnen", "ordner", "kachel"])
@pytest.mark.parametrize("art", ["usd-bild", "dae-bild"])
def test_ein_sehr_langer_name_haelt_nichts_auf(platte, art, verweis, satz):                 # noqa: F811
    """Kein Dateisystem fasst so einen Namen. Das Modell kommt trotzdem, mit dem bekannten Hinweis."""
    _braucht(art)
    if art == "dae-bild" and "<" in verweis:
        pytest.skip("«<» steht in keinem Collada")
    ergebnis = _lade(_baue(art, platte, verweis), platte.parent / "aus" / "modell.glb")
    assert ergebnis[0] == "ok" and any("Ein Bild" in h and satz in h for h in ergebnis[2]), ergebnis


def test_ein_endloser_name_kostet_keine_zeit(tmp_path):
    vorher = time.monotonic()
    assert _runner()._Suche(tmp_path).bild_daneben("C:/x/%" + "25" * 200_000 + "2Eusda", tmp_path) is None
    assert time.monotonic() - vorher < 5


@pytest.mark.parametrize("wer", ["einlass", "runner"])
def test_bilder_erkennt_er_am_inhalt(tmp_path, wer):
    ist_bild = (einlass if wer == "einlass" else _runner())._ist_bild
    for endung, anfang in ANFAENGE.items():
        (tmp_path / f"a.{endung}").write_bytes(anfang + bytes(40))
        assert ist_bild(tmp_path / f"a.{endung}"), endung
    for nr, roh in enumerate([b"", b"root:x:0:0:root:/root:/bin/sh\n", b"#usda 1.0\n" + b" " * 40, b"PXR-USDC" + bytes(40),
                              b"PK\3\4" + bytes(40), b"Ogawa" + bytes(40), b"<?xml version='1.0'?><materialx/>", bytes(64)]):
        (tmp_path / f"{nr}.png").write_bytes(roh)
        assert not ist_bild(tmp_path / f"{nr}.png"), roh[:12]


# =========================================================== Runde 2: Viele Verweise halten ihn nicht auf

def _usd_mit(platte, verweise) -> Path:                                                    # noqa: F811
    text = USDA.format("").rstrip()
    (platte / "haus.usda").write_text(text[:text.rindex("}")] + " custom asset[] v = ["
                                      + ", ".join(f"@{v}@" for v in verweise) + "]\n}\n")
    return platte / "haus.usda"


@mit_blender
@pytest.mark.parametrize("fall", ["dieselben Kacheln", "andere Kacheln", "drinnen", "Platzhalter", "Rauten"])
def test_viele_verweise_halten_ihn_nicht_auf(platte, fall):                                # noqa: F811
    for n in range(1000):
        (platte / f"k.{n + 1001}.png").write_bytes(WAND)
    (platte / ("a" * 120 + ".png")).write_bytes(WAND)
    verweise = {"dieselben Kacheln": [f"C:/x{i}/k.<UDIM>.png" for i in range(2000)],
                "andere Kacheln": [f"C:/x/k{'.' * (i % 3)}<U{i}>.png" for i in range(2000)],
                "drinnen": ["./k.<UDIM>.png"] * 2000,
                "Platzhalter": ["C:/x/" + "<a>a" * 40 + "!", "./" + "<a>a" * 40 + "!"],
                "Rauten": ["C:/x/<U>" + "#a" * 40 + "!"]}[fall]
    beginn = time.monotonic()
    ergebnis = _lade(_usd_mit(platte, verweise), platte.parent / "aus" / "modell.glb")
    assert ergebnis[0] == "ok", ergebnis[:2]
    assert time.monotonic() - beginn < 30                  # vorher Minuten; allein sind es wenige Sekunden


@mit_blender
def test_an_der_obergrenze_sagt_er_es(platte):                                             # noqa: F811
    (platte / "Wand.png").write_bytes(WAND)
    ergebnis = _lade(_usd_mit(platte, [f"C:/x/fehlt{i}.png" for i in range(20_001)] + ["C:/x/Wand.png"]),
                     platte.parent / "aus" / "modell.glb")
    assert ergebnis[0] == "ok" and any("zu viele verschiedene Bilder" in h for h in ergebnis[2]), ergebnis[2]
    ergebnis = _lade(_usd_mit(platte, ["C:/x/Wand.png"]), platte.parent / "aus" / "modell.glb")
    assert not any("zu viele" in h for h in ergebnis[2]), ergebnis[2]


def test_auch_beim_collada_gibt_es_eine_obergrenze(platte, tmp_path, monkeypatch):         # noqa: F811
    gesucht, echt = [], einlass._bild_daneben
    monkeypatch.setattr(einlass, "_bild_daneben", lambda *a: gesucht.append(a[0]) or echt(*a))
    monkeypatch.setattr(einlass, "BILDER_HOECHSTENS", 3)
    (platte / "haus.dae").write_text(_dae(*["C:/x/a.png"] * 5, *(f"C:/x/{i}.png" for i in range(9))))
    (tmp_path / "buehne").mkdir()
    bereit = einlass.bereite_vor(platte / "haus.dae", tmp_path / "buehne")
    assert len(gesucht) == 3 and bereit["zuviel"] and bereit["weg"] == 10
    assert einlass.satz_zuviel(True) and not einlass.satz_zuviel(False)


# ================================================= Runde 2: zwei Ordner, ein Bild daneben, und der Satz dazu

GLEICH = "in der Datei mit verschiedenen Ordnern"


@mit_blender
@pytest.mark.parametrize("zwei, sagt", [
    (("C:/P/Holz/farbe.png", "C:/P/Stein/farbe.png"), True), (("Holz/farbe.png", "Stein/farbe.png"), True),
    (("C:\\P\\Holz\\farbe.png", "file:///C:/P/Holz/farbe.png"), False), (("Holz/farbe.png", "./Holz/farbe.png"), False),
    (("C:/P/Holz/farbe.png", "c:/p/HOLZ/farbe.png"), False)])
@pytest.mark.parametrize("art", ["usd", "dae"])
def test_ein_bild_fuer_zwei_ordner_wird_genannt(platte, art, zwei, sagt):                  # noqa: F811
    _braucht(art)
    (platte / "farbe.png").write_bytes(WAND)
    if art == "usd":
        datei = _usd_mit(platte, zwei)
    else:
        (platte / "haus.dae").write_text(_dae(*zwei))
        datei = platte / "haus.dae"
    ergebnis = _lade(datei, platte.parent / "aus" / "modell.glb")
    assert ergebnis[0] == "ok"
    saetze = [h for h in ergebnis[2] if GLEICH in h]
    assert len(saetze) == sagt and all("«farbe.png»" in h and "Holz" not in h for h in saetze), ergebnis[2]
