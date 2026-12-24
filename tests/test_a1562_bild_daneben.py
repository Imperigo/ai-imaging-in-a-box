"""Bild daneben kommt mit (A1562): Nennt eine USD oder ein Collada einen Pfad von einem anderen Rechner und
liegt das Bild neben der Datei, gilt dieses, wie beim OBJ. Der fremde Pfad wird nie angefasst.

Ob draussen etwas geöffnet wird, meldet der Kern des Betriebssystems (``Waechter`` aus A1524).
"""
from __future__ import annotations

import gzip
import json
import os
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
