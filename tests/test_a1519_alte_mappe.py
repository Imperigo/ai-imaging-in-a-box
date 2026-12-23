"""Alte Mappe wird auch geprüft: Auch ein früher geladenes Modell bringt nichts Fremdes ins Bild (A1519).

Eine «alte» Mappe ist hier eine, zu der auf diesem Gerät kein Vermerk des geprüften Ladens liegt. Gerechnet wird mit
:func:`arbeitsgang.rechne`, dem Weg des Knopfs; statt Blender und Bildmodell zählen Attrappen.
"""
from __future__ import annotations

import gzip
import json
import os
import shutil
import sys
import time
from pathlib import Path

import pytest

WURZEL = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(WURZEL / "src"), str(WURZEL / "tests"), str(WURZEL / "oberflaeche")]

import server  # noqa: E402
from test_a1492_glb_verweis import _glb, _gltf, platte  # noqa: E402, F401
from test_a1524_verweise_zuerst import OBJ, Waechter, _dae  # noqa: E402

from aiimaging import arbeitsgang, einlass, importeur, kette, projekt, render  # noqa: E402

DRAUSSEN = "../privat.png"


def _mappe(platte, monkeypatch, name, inhalt, *, alt=True) -> Path:
    """Eine Mappe mit diesem Modell. Umgewandelt hat es eine Attrappe, so wie Blender früher, ohne Prüfung."""
    modell = platte / name
    if isinstance(inhalt, dict):
        inhalt = json.dumps(inhalt)
    modell.write_bytes(inhalt if isinstance(inhalt, bytes) else inhalt.encode())
    fremd = name.endswith((".glb", ".gltf"))

    def importiere(quelle, ziel, **_):
        if not fremd:
            Path(ziel).write_bytes(_glb(_gltf()))
        return {"status": "ok", "glb_path": str(modell if fremd else ziel), "treue": None, "hinweise": [],
                "weg": importeur.WEG_DURCHGEREICHT if fremd else importeur.WEG_BLENDER,
                "format": modell.suffix, "bericht": {"up_axis": None if fremd else "Y"}}
    monkeypatch.setattr(arbeitsgang.importeur, "importiere", importiere)
    mappe = platte.parent / "mappe"
    arbeitsgang.lege_an(mappe, modell)
    if alt:
        shutil.rmtree(platte.parent / "geraet", ignore_errors=True)
    return mappe


@pytest.fixture(autouse=True)
def geraet(tmp_path, monkeypatch):
    """Die Anwendungsdaten dieses Geräts, für jede Probe eigene."""
    monkeypatch.setattr(render, "anwendungsdaten_wurzel", lambda **_: tmp_path / "geraet" / "modelle")
    return tmp_path / "geraet"


def _rechne(mappe, **mehr):
    """``(Ergebnis der Geometrie, wie oft sie gerechnet wurde, ganzer Lauf)``"""
    gerufen = []

    def geometrie(*, out_dir, **_):
        gerufen.append(1)
        glb = Path(out_dir) / "geometrie.glb"
        glb.write_bytes(_glb(_gltf()))
        return {"status": "ok", "glb_path": str(glb), "bbox": [[0, 0, 0], [1, 1, 1]], "up_axis": "Y"}

    def sonst(**_):
        return {"status": "fehler", "error": "Attrappe"}
    p = projekt.oeffne(mappe)["projekt"]
    graph = kette.baue_kette(glb_path=str(projekt.loese_pfad(p["import"]["glb"], mappe)), up_axis="Y", prompt="Haus")
    tabelle = {k.art: sonst for k in graph.knoten.values()} | {kette.ART_GEOMETRIE: geometrie}
    lauf = kette.fuehre_aus(graph, ausfuehrer=tabelle, out_dir=mappe / "aus", **mehr)
    return lauf["knoten"][kette.KNOTEN_GEOMETRIE], len(gerufen), lauf


def _stand(*orte) -> dict:
    return {str(p): (p.read_bytes(), p.stat().st_mtime_ns)
            for ort in orte for p in sorted(ort.rglob("*")) if p.is_file() and "aus" not in p.parts}


FREMD = {
    "glb": ("haus.glb", lambda: _glb(_gltf(DRAUSSEN))),
    "gltf-bild": ("haus.gltf", lambda: _gltf(DRAUSSEN, "data:application/octet-stream;base64," + "A" * 48)),
    "gltf-puffer": ("haus.gltf", lambda: _gltf(None, "../privat.bin")),
    "obj-material": ("haus.obj", lambda: OBJ.format("../fremd.mtl")),
    "obj-bild": ("haus.obj", lambda: OBJ.format("haus.mtl")),
    "dae-bild": ("haus.dae", lambda: _dae(DRAUSSEN)),
    "dae-gepackt": ("haus.dae", lambda: gzip.compress(_dae(DRAUSSEN).encode())),
    "dae-teil": ("haus.dae", lambda: _dae().replace('url="#g"', 'url="../fremd.dae#g"')),
}


@pytest.fixture
def fremd(platte, monkeypatch, request):
    (platte / "haus.mtl").write_text(f"newmtl M\nmap_Kd {DRAUSSEN}\n")
    name, inhalt = FREMD[request.param]
    return _mappe(platte, monkeypatch, name, inhalt())


@pytest.mark.parametrize("fremd", FREMD, indirect=True)
def test_ein_altes_modell_mit_fremdem_wird_nicht_gerechnet(fremd, platte):
    vorher = _stand(platte, fremd)
    knoten, gerechnet, lauf = _rechne(fremd)
    assert (knoten["status"], gerechnet, lauf["status"]) == (kette.STATUS_ABGELEHNT, 0, kette.STATUS_FEHLER)
    assert "ausserhalb" in knoten["error"] and "«Andere Datei …»" in knoten["error"]
    assert "privat" not in knoten["error"] and str(platte.parent) not in knoten["error"]
    assert _stand(platte, fremd) == vorher
    # Was danach käme, nennt denselben Grund, und niemand sieht zwei Sätze.
    assert {e["status"] for k, e in lauf["knoten"].items() if k != kette.KNOTEN_GEOMETRIE} == {
        kette.STATUS_UEBERSPRUNGEN}


@pytest.mark.parametrize("fremd", ["glb", "obj-bild"], indirect=True)
def test_auch_aus_dem_zwischenspeicher_kommt_es_nicht(fremd, monkeypatch):
    cache = kette.ArtefaktCache(fremd / "speicher")
    with monkeypatch.context() as frueher:                  # so lief es vor der Prüfung
        frueher.setattr(kette, "_fremdes_im_modell", lambda _: (None, None))
        assert _rechne(fremd, cache=cache)[0]["status"] == "ok"
        assert _rechne(fremd, cache=cache)[0]["aus_cache"]
    knoten, gerechnet, _ = _rechne(fremd, cache=cache)
    assert (knoten["status"], knoten["aus_cache"], gerechnet) == (kette.STATUS_ABGELEHNT, False, 0)


@pytest.mark.parametrize("fremd", ["obj-bild", "dae-bild", "obj-material"], indirect=True)
def test_nach_dem_neuladen_wird_gerechnet(fremd, platte):
    modell = platte / projekt.oeffne(fremd)["projekt"]["modell"]["pfad"].rpartition("/")[2]
    assert arbeitsgang.ersetze_modell(fremd, modell)["ersetzt"]
    knoten, gerechnet, lauf = _rechne(fremd)
    assert (knoten["status"], gerechnet, lauf["modell_hinweis"]) == ("ok", 1, None)


@pytest.mark.parametrize("name, inhalt", [
    ("haus.glb", lambda: _glb(_gltf("eigen.png"))), ("haus.obj", lambda: OBJ.format("eigen.mtl")),
    ("haus.dae", lambda: _dae("eigen.png")), ("haus.ifc", lambda: "ISO-10303-21;"), ("haus.stl", lambda: "solid")])
def test_ein_sauberes_altes_modell_rechnet_ohne_ein_wort(platte, monkeypatch, name, inhalt):
    (platte / "eigen.mtl").write_text("newmtl M\nmap_Kd eigen.png\n")
    mappe = _mappe(platte, monkeypatch, name, inhalt())
    knoten, gerechnet, lauf = _rechne(mappe)
    assert (knoten["status"], gerechnet, lauf["modell_hinweis"]) == ("ok", 1, None)
    assert kette.NICHT_GEPRUEFT not in (server.sicht(mappe)["import"].get("hinweise") or [])


@pytest.mark.parametrize("name, weg", [("haus.fbx", False), ("haus.usdc", False), ("haus.usda", False),
                                       ("haus.x3d", False), ("haus.obj", True), ("haus.dae", True)])
def test_was_hier_niemand_pruefen_kann_steht_einmal_in_der_mappe(platte, monkeypatch, name, weg):
    mappe = _mappe(platte, monkeypatch, name, OBJ.format(DRAUSSEN))
    if weg:
        (platte / name).unlink()
    vorher = _stand(mappe)
    knoten, gerechnet, lauf = _rechne(mappe)
    assert (knoten["status"], gerechnet, lauf["modell_hinweis"]) == ("ok", 1, kette.NICHT_GEPRUEFT)
    assert server.sicht(mappe)["import"]["hinweise"].count(kette.NICHT_GEPRUEFT) == 1
    assert _stand(mappe) == vorher
    (platte / name).write_text(OBJ.format(DRAUSSEN))
    arbeitsgang.ersetze_modell(mappe, platte / name)
    assert _rechne(mappe)[2]["modell_hinweis"] is None
    assert kette.NICHT_GEPRUEFT not in server.sicht(mappe)["import"]["hinweise"]


@pytest.mark.parametrize("name", ["haus.fbx", "haus.obj"])
def test_der_vermerk_gilt_genau_fuer_diese_glb_und_ihre_quelle(platte, monkeypatch, name):
    mappe = _mappe(platte, monkeypatch, name, OBJ.format("eigen.mtl"), alt=False)
    glb, zettel = mappe / "modell.glb", mappe / projekt.PROJEKTDATEI
    assert kette._ungepruefte_quelle(glb) == (None, False)
    vorher = glb.read_bytes()
    glb.write_bytes(vorher + b"\n")
    assert kette._ungepruefte_quelle(glb) != (None, False)
    glb.write_bytes(vorher)
    assert kette._ungepruefte_quelle(glb) == (None, False)
    p = json.loads(zettel.read_text("utf-8"))
    p["modell"]["abdruck"]["summe"] = "0" * 64               # die Mappe nennt eine andere Quelle
    zettel.write_text(json.dumps(p), "utf-8")
    assert kette._ungepruefte_quelle(glb) == (None, True)


def test_auch_die_mitte_einer_grossen_glb_zaehlt(platte, monkeypatch):
    mappe = _mappe(platte, monkeypatch, "haus.fbx", "x", alt=False)
    glb = mappe / "modell.glb"
    with glb.open("r+b") as datei:
        datei.truncate(projekt.VOLLE_PRUEFUNG_BIS_BYTE + 2_000_000)
    kette.merke_geprueft(platte / "haus.fbx", glb)
    assert kette.satz_nicht_geprueft(glb) is None
    with glb.open("r+b") as datei:
        datei.seek(projekt.VOLLE_PRUEFUNG_BIS_BYTE // 2)
        datei.write(b"anders")
    assert kette.satz_nicht_geprueft(glb) == kette.NICHT_GEPRUEFT


@pytest.mark.parametrize("name", ["haus.fbx", "haus.obj", "haus.dae"])
@pytest.mark.parametrize("tat", ["neu ausgegeben", "leer", "weg", "ein Ordner"])
def test_was_nach_dem_geprueften_laden_mit_der_quelle_geschieht_haelt_nichts_auf(platte, monkeypatch, name, tat):
    """Gerechnet wird mit der glb, und die ist geprüft. Fremdes in der neuen Ausgabe zählt beim nächsten Laden."""
    mappe = _mappe(platte, monkeypatch, name, _dae() if name.endswith("dae") else OBJ.format("eigen.mtl"), alt=False)
    _aendere(platte / name, tat)
    knoten, gerechnet, lauf = _rechne(mappe)
    assert (knoten["status"], gerechnet, lauf["modell_hinweis"]) == ("ok", 1, None)
    assert kette.NICHT_GEPRUEFT not in (server.sicht(mappe)["import"].get("hinweise") or [])


@pytest.mark.parametrize("name", ["haus.fbx", "haus.obj", "haus.dae"])
def test_nach_dem_geprueften_laden_oeffnet_das_rechnen_nichts_neben_der_glb(platte, monkeypatch, name):
    """Darum gilt der Vermerk der glb: Von der Quelle und ihren Nachbarn liest das Rechnen nichts mehr."""
    (platte / "haus.mtl").write_text("newmtl M\nmap_Kd eigen.png\n")
    mappe = _mappe(platte, monkeypatch, name, _dae("eigen.png") if name.endswith("dae") else OBJ.format("haus.mtl"), alt=False)
    with Waechter(platte, platte.parent) as waechter:
        echt = kette.fuehre_aus

        def ab_hier(*args, **mehr):                          # das Öffnen der Mappe bildet nur die Prüfsumme der Quelle
            waechter.geoeffnet()
            return echt(*args, **mehr)
        monkeypatch.setattr(kette, "fuehre_aus", ab_hier)
        knoten, gerechnet, lauf = _rechne(mappe)
        assert (knoten["status"], gerechnet, lauf["modell_hinweis"]) == ("ok", 1, None)
        assert not waechter.geoeffnet()


def _aendere(quelle: Path, tat: str) -> None:
    quelle.unlink()
    if tat == "neu ausgegeben":
        quelle.write_text(_dae(DRAUSSEN) if quelle.suffix == ".dae" else OBJ.format("../fremd.mtl"))
    elif tat == "leer":
        quelle.write_bytes(b"")
    elif tat == "ein Ordner":
        quelle.mkdir()


@pytest.mark.parametrize("name", ["haus.obj", "haus.dae"])
@pytest.mark.parametrize("tat", ["neu ausgegeben", "leer", "weg", "ein Ordner", "sauber ersetzt"])
def test_eine_andere_quelle_sagt_nichts_ueber_eine_alte_glb(platte, monkeypatch, name, tat):
    sauber, fremd = (_dae(), _dae(DRAUSSEN)) if name.endswith("dae") else (OBJ.format("x.mtl"), OBJ.format("../x.mtl"))
    mappe = _mappe(platte, monkeypatch, name, fremd if tat == "sauber ersetzt" else sauber)
    if tat == "sauber ersetzt":
        (platte / name).write_text(sauber)
    else:
        _aendere(platte / name, tat)
    knoten, gerechnet, lauf = _rechne(mappe)
    assert (knoten["status"], gerechnet, lauf["modell_hinweis"]) == ("ok", 1, kette.NICHT_GEPRUEFT)
    assert server.sicht(mappe)["import"]["hinweise"].count(kette.NICHT_GEPRUEFT) == 1


def test_eine_quelle_die_sich_nicht_ansehen_laesst_wird_genannt(platte, monkeypatch):
    mappe = _mappe(platte, monkeypatch, "haus.obj", OBJ.format("eigen.mtl"))

    def gesperrt(datei):
        if str(datei).endswith(".obj"):
            raise PermissionError(13, "gesperrt")
    monkeypatch.setattr(einlass, "satz_fremde_verweise", gesperrt)
    knoten, gerechnet, lauf = _rechne(mappe)
    assert (knoten["status"], gerechnet, lauf["modell_hinweis"]) == ("ok", 1, kette.NICHT_GEPRUEFT)


def test_die_berichtigte_materialdatei_zaehlt_sofort(platte, monkeypatch):
    """Das Urteil hängt an der Datei daneben, die OBJ selbst bleibt gleich."""
    material = platte / "haus.mtl"
    material.write_text(f"newmtl M\nmap_Kd {DRAUSSEN}\n")
    mappe = _mappe(platte, monkeypatch, "haus.obj", OBJ.format("haus.mtl"))
    assert _rechne(mappe)[0]["status"] == kette.STATUS_ABGELEHNT
    sauber = "newmtl M\nKd 1 1 1\n"
    for tat in (lambda: material.write_text(sauber), material.unlink):
        tat()
        knoten, _, lauf = _rechne(mappe)                     # in der glb kann das fremde Bild noch stecken
        assert (knoten["status"], lauf["modell_hinweis"]) == ("ok", kette.NICHT_GEPRUEFT)
        assert server.sicht(mappe)["import"]["hinweise"].count(kette.NICHT_GEPRUEFT) == 1


def test_ein_bild_das_zum_verweis_wird_zaehlt_sofort(platte, monkeypatch):
    """Das Modell und seine Materialdatei sind gleich geblieben, das Bild daneben nicht."""
    (platte / "haus.mtl").write_text("newmtl M\nmap_Kd eigen.png\n")
    mappe = _mappe(platte, monkeypatch, "haus.obj", OBJ.format("haus.mtl"))
    assert _rechne(mappe)[0]["status"] == "ok"
    (platte / "eigen.png").unlink()
    (platte / "eigen.png").symlink_to(platte.parent / "privat.png")
    assert _rechne(mappe)[0]["status"] == kette.STATUS_ABGELEHNT


def test_auch_ein_berichtigter_teil_eines_collada_wird_genannt(platte, monkeypatch):
    teil = platte / "teil.dae"
    teil.write_text(_dae())
    mappe = _mappe(platte, monkeypatch, "haus.dae", _dae().replace('geometry url="#g"', 'geometry url="teil.dae#g"'))
    assert _rechne(mappe)[2]["modell_hinweis"] is None
    os.utime(teil, ns=(time.time_ns() + 10**9,) * 2)
    assert _rechne(mappe)[2]["modell_hinweis"] == kette.NICHT_GEPRUEFT


def test_eine_kopierte_mappe_vergisst_nicht_wann_die_glb_entstand(platte, monkeypatch):
    """Beim Kopieren bekommt die glb die Zeit von heute; die Berichtigung lag dazwischen."""
    material = platte / "haus.mtl"
    material.write_text("newmtl M\nKd 1 1 1\n")
    mappe = _mappe(platte, monkeypatch, "haus.obj", OBJ.format("haus.mtl"))
    for datei, spaeter in ((material, 1), (mappe / "modell.glb", 2)):
        os.utime(datei, ns=(time.time_ns() + spaeter * 10**9,) * 2)
    assert _rechne(mappe)[2]["modell_hinweis"] == kette.NICHT_GEPRUEFT


def test_zu_viele_bilder_werden_genannt(platte, monkeypatch):
    monkeypatch.setattr(einlass, "LESARTEN_HOECHSTENS", 50)
    (platte / "haus.mtl").write_text(f"newmtl M\nmap_Kd {DRAUSSEN}\n" + "".join(f"map_Kd b{n}.png\n" for n in range(99)))
    knoten, _, lauf = _rechne(_mappe(platte, monkeypatch, "haus.obj", OBJ.format("haus.mtl")))
    assert (knoten["status"], lauf["modell_hinweis"]) == ("ok", kette.NICHT_GEPRUEFT)


@pytest.mark.parametrize("name", ["haus.fbx", "haus.obj", "haus.dae"])
@pytest.mark.parametrize("abdruck", [{}, {"summe": "0" * 64}, None, {"summe": 7}])
def test_ein_beschaedigter_abdruck_kommt_nicht_still_durch(platte, monkeypatch, name, abdruck):
    mappe = _mappe(platte, monkeypatch, name, _dae(DRAUSSEN) if name.endswith("dae") else OBJ.format("../fremd.mtl"))
    zettel = mappe / projekt.PROJEKTDATEI
    p = json.loads(zettel.read_text("utf-8"))
    p["modell"]["abdruck"] = abdruck
    zettel.write_text(json.dumps(p), "utf-8")
    assert _rechne(mappe)[2]["modell_hinweis"] == kette.NICHT_GEPRUEFT


def test_die_glb_wird_auch_geprueft_wenn_es_eine_quelle_gibt(platte, monkeypatch):
    (platte / "eigen.mtl").write_text("newmtl M\n")
    mappe = _mappe(platte, monkeypatch, "haus.obj", OBJ.format("eigen.mtl"))
    (mappe / "modell.glb").write_bytes(_glb(_gltf(DRAUSSEN)))
    knoten, gerechnet, _ = _rechne(mappe)
    assert (knoten["status"], gerechnet) == (kette.STATUS_ABGELEHNT, 0) and "ausserhalb" in knoten["error"]


def test_eine_fremde_mappe_bringt_den_vermerk_nicht_mit(platte, monkeypatch, geraet):
    """Die ganze Mappe wandert auf ein anderes Gerät, mit allem, was in ihr steht."""
    mappe = _mappe(platte, monkeypatch, "haus.fbx", "x", alt=False)
    assert _rechne(mappe)[2]["modell_hinweis"] is None
    assert not any("geprueft" in p.read_text("utf-8", "replace") for p in mappe.rglob("*") if p.is_file())
    monkeypatch.setattr(render, "anwendungsdaten_wurzel", lambda **_: geraet.parent / "anderes" / "modelle")
    assert _rechne(mappe)[2]["modell_hinweis"] == kette.NICHT_GEPRUEFT


def test_laesst_sich_nichts_merken_wird_trotzdem_geladen(platte, monkeypatch, geraet):
    geraet.write_text("keine Ablage")
    mappe = _mappe(platte, monkeypatch, "haus.fbx", "x", alt=False)
    assert _rechne(mappe)[2]["modell_hinweis"] == kette.NICHT_GEPRUEFT


def test_ohne_mappe_gilt_die_glb_selbst(platte):
    (platte / "haus.glb").write_bytes(_glb(_gltf(DRAUSSEN)))
    graph = kette.baue_kette(glb_path=str(platte / "haus.glb"), up_axis="Y", prompt="Haus")
    lauf = kette.fuehre_aus(graph, out_dir=platte / "aus")
    assert lauf["knoten"][kette.KNOTEN_GEOMETRIE]["status"] == kette.STATUS_ABGELEHNT


def test_es_bleibt_eine_pruefung(platte, monkeypatch):
    """``kette`` ruft die Prüfung aus dem Laden auf und liest selbst kein Format."""
    mappe = _mappe(platte, monkeypatch, "haus.dae", _dae())
    gerufen = []
    monkeypatch.setattr(einlass, "satz_fremde_verweise", lambda *a, **k: gerufen.append(a) or "Satz des Einlasses.")
    assert _rechne(mappe)[0]["error"].startswith("Satz des Einlasses.") and gerufen


def test_die_farben_heissen_beim_laden_und_beim_rechnen_gleich():
    runner = (WURZEL / "src/aiimaging/runners/blender_import_runner.py").read_text(encoding="utf-8")
    assert kette.OHNE_FARBEN in runner.replace('"\n            "', "")


@pytest.mark.parametrize("endung", [".obj", ".dae"])
def test_ein_grosses_sauberes_modell_haelt_kaum_auf(tmp_path, endung):
    """50 MB in höchstens einem Zehntel der 2 Sekunden, die 500 MB haben; Zugabe für eine beschäftigte Maschine."""
    zahlen = b"".join(b"v %.4f %.4f %.4f\n" % (i * .013, i * .021, i * .033) for i in range(100_000))
    kopf, fuss = (b"mtllib haus.mtl\n", b"") if endung == ".obj" else (
        b"<COLLADA><library_geometries><float_array>", b"</float_array></library_geometries></COLLADA>")
    datei = tmp_path / f"haus{endung}"
    datei.write_bytes(kopf + zahlen * (50_000_000 // len(zahlen)) + fuss)
    zeiten = []
    for _ in range(3):
        einlass._lies_xml_einmal.cache_clear()
        beginn = time.perf_counter()
        assert kette._satz_zu_fremdem(str(datei)) is None
        zeiten.append(time.perf_counter() - beginn)
    assert min(zeiten) < 0.4
