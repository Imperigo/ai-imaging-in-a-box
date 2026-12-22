"""A1420: Ein Material des Modells bekommt seine Textur beim Namen, auch wenn alle Bauteile
dieselbe Art haben.

Anlass (Zählung am Gerät, 22.12.2026): Zwei von drei eigenen Projekten bestehen fast nur aus
Proxys. Je Art gab es dort eine Textur fürs ganze Haus. ``render.materialien.je_material`` steht
neben den fünf Arten; der Knoten dazu ist A1425.

Gruppe A: die Bestellung bis zur Datei für Blender und zurück ins Ergebnis. Gruppe B: der Runner mit
einer Attrappe für ``bpy``. Gruppe C: Namen, Flächen, Sätze. Gruppe D: echtes Blender.
"""
from __future__ import annotations

import json
import os
import struct
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from aiimaging import abholer, kosmo_szene, materialwahl, prompts, seams

import test_a1384_ifc_material as ifc
from test_kettenlauf_26august import _kette, _lauf
from test_knoten_material import _bestellung, _texturen
from test_n5_glas_bericht import _Material, _mesh, _runner as _blender

BETON, HOLZ = {"id": "sichtbeton-schalungsglatt"}, {"id": "fichte", "massstab_m": 2}
RUNNER = Path(seams.__file__).parent / "runners" / "blender_depth_stage.py"


# ============================================================ A · Bestellung, Datei, Ergebnis

def _gelesen(materialien):
    return kosmo_szene.materialien_aus_szene(materialien)


def test_starttest_ein_material_beim_namen_kommt_bis_zu_blender_und_ins_ergebnis(tmp_path, monkeypatch):
    _texturen(tmp_path, monkeypatch)
    ordner = _bestellung(tmp_path, {"uebrige": {"id": "backstein"},
                                    "je_material": {"Beton C30": BETON, "Lärche": HOLZ}})
    protokoll, attrappen = _kette(tmp_path)
    antwort = _lauf(tmp_path, ordner, attrappen)
    assert antwort["tat"] == abholer.TAT_VERARBEITET, antwort["grund"]
    wahl = json.loads(Path(protokoll["multipass"][0]["materialien_json"]).read_text(encoding="utf-8"))
    assert set(wahl["arten"]) == {"uebrige"} and set(wahl["je_material"]) == {"Beton C30", "Lärche"}
    assert wahl["je_material"]["Lärche"]["massstab_m"] == 2.0
    assert Path(wahl["je_material"]["Lärche"]["karten"]["Color"]).name.startswith("fichte__")
    angewandt = antwort["ergebnis"]["angewandt"]
    assert set(angewandt["materialien"]) == {"uebrige"}, "Die Form von bisher bleibt."
    assert angewandt["materialien_je_name"]["materialien"]["Beton C30"]["label"] == "Sichtbeton, schalungsglatt"
    assert str(tmp_path) not in json.dumps(antwort["ergebnis"]), "kein Pfad"


def test_eine_alte_bestellung_ergibt_dieselbe_datei_und_dasselbe_ergebnis(tmp_path, monkeypatch):
    """Die Datei steht mit ihrem Inhalt im Schlüssel des Zwischenspeichers."""
    _texturen(tmp_path, monkeypatch)
    block = _gelesen({"dach": {"id": "klinker"}})
    assert set(block["materialien"]) == set(block["dateien"]) == set(block["vorgaben"]) == {"dach"}
    szene = {"materialien": block["materialien"], "materialien_dateien": block["dateien"]}
    datei = json.loads(abholer.materialwahl_ablegen(tmp_path, szene).read_text(encoding="utf-8"))
    assert set(datei) == {"schema", "arten"}
    assert "materialien_je_name" not in abholer.angewandt_der_szene(szene)


@pytest.mark.parametrize("je, wort", [
    ({}, "mindestens einem Eintrag"), ([], "mindestens einem Eintrag"), ({"  ": HOLZ}, "Materialname"),
    ({"x" * 1001: HOLZ}, "Materialname"), ({"Holz": None}, "keine MaterialWahl"),
    ({"Holz": {"id": "gibt-es-nicht"}}, "nicht in der Bibliothek"),
    ({"Holz": {"id": "fichte", "massstab_m": 99}}, "je_material['Holz'].massstab_m"),
    ({"Holz": {"id": "fichte", "farbe": 1}}, "Unbekannte Felder")])
def test_falsche_wahlen_sind_maengel(tmp_path, monkeypatch, je, wort):
    _texturen(tmp_path, monkeypatch)
    block = _gelesen({"je_material": je})
    assert block["materialien"] is None and wort in " ".join(block["maengel"])


def test_eine_fehlende_textur_endet_mit_satz(tmp_path, monkeypatch):
    _texturen(tmp_path, monkeypatch, ids=("klinker",))
    assert "'fichte'" in _gelesen({"je_material": {"Holz": HOLZ}})["fehlt"][0]


def test_eine_andere_wahl_beim_namen_ist_eine_andere_grundlage(tmp_path, monkeypatch):
    _texturen(tmp_path, monkeypatch)
    a, b = (_gelesen({"je_material": {"Holz": {"id": k}}})["materialien"] for k in ("fichte", "klinker"))
    assert abholer.grundlage_weicht_ab({"materialien": a}, {"materialien": b}) == ["materialien"]
    assert abholer.grundlage_weicht_ab({"materialien": a}, {"materialien": dict(a)}) == []


def _mit_flaechen(attrappen, je, **mehr):
    """Der Multipass der Attrappe, dazu der Bericht, den Blender zu den Namen schreibt."""
    echt = attrappen["_multipass"]

    def multipass(*a, **k):
        b = echt(*a, **k)
        b["materialien"] = {"arten": {}, "je_material": je, "nicht_im_modell": [],
                            "nur_am_gelaende": [], **mehr}
        return b
    return dict(attrappen, _multipass=multipass)


def test_der_prompt_nennt_die_drei_groessten_flaechen(tmp_path, monkeypatch):
    _texturen(tmp_path, monkeypatch)
    ids = {"Geheimer Name A": "fichte", "B": "klinker", "C": "sandstein", "D": "stampflehm"}
    ordner = _bestellung(tmp_path, {"je_material": {n: {"id": i} for n, i in ids.items()}})
    protokoll, attrappen = _kette(tmp_path)
    je = {n: {"id": i, "objekte": 1, "gelaende": 0, "sichtbar": s}
          for (n, i), s in zip(ids.items(), (0.2, 0.01, 0.3, 0.1))}
    antwort = _lauf(tmp_path, ordner, _mit_flaechen(attrappen, je, nicht_im_modell=["E"]))
    assert antwort["tat"] == abholer.TAT_VERARBEITET, antwort["grund"]
    prompt = protokoll["render"][0].prompt
    assert prompt.endswith("surfaces of sandstone, surfaces of spruce wood, surfaces of rammed earth")
    assert "clinker" not in prompt and "Geheimer" not in prompt
    stand = antwort["ergebnis"]["angewandt"]["materialien_je_name"]
    assert stand["nicht_im_modell"] == ["E"]
    assert set(stand["materialien"]["C"]["sichtbar"].values()) == {0.3}
    assert all(len(s) == 3 for s in stand["prompt_je_kamera"].values())


# ============================================================ B · der Runner

def _setze(monkeypatch, tmp_path, objekte, je, **arten):
    datei = tmp_path / "wahl.json"
    datei.write_text(json.dumps({"arten": {a: {"id": i, "karten": {}} for a, i in arten.items()},
                                 "je_material": {n: {"id": i, "karten": {}} for n, i in je.items()}}),
                     encoding="utf-8")
    b = _blender(monkeypatch, objekte)
    monkeypatch.setattr(b, "_material_aus_wahl", lambda art, wahl, ursprung: _Material(
        f"{art}:{wahl['id']}", **{b.MATERIAL_MARKE: art, b.URSPRUNG_MARKE: ursprung}))
    return b, b._materialien_setzen(SimpleNamespace(materialien=str(datei), glb=str(tmp_path / "fehlt.glb")))


def _namen(objekte):
    return [[s.material.name for s in o.material_slots] for o in objekte]


OHNE = {"ohne_farbe": True, "zugewiesen": True}


def test_zwei_materialien_an_lauter_proxys_bekommen_zwei_texturen(monkeypatch, tmp_path):
    proxys = [_mesh(f"IfcBuildingElementProxy_T_{k}", materialien=[_Material(f"Stoff {k:02d}", **OHNE)])
              for k in range(48)]
    _, befund = _setze(monkeypatch, tmp_path, proxys, {"Stoff 03": "fichte", "Stoff 07": "klinker"})
    n = _namen(proxys)
    assert n[3] == ["je_material:fichte"] and n[7] == ["je_material:klinker"]
    assert all(n[k] == [f"Stoff {k:02d}"] for k in range(48) if k not in (3, 7))
    assert [befund["je_material"][s]["objekte"] for s in ("Stoff 03", "Stoff 07")] == [1, 1]


def test_der_name_geht_vor_die_art_und_die_art_vor_die_farbe(monkeypatch, tmp_path):
    teile = [_mesh("IfcWall_1", materialien=[_Material("Holz"), _Material("Putz")]),
             _mesh("IfcWall_2", materialien=[_Material("Putz")]),
             _mesh("Teil", materialien=[_Material("Holz"), _Material("Putz")]), _mesh("IfcWall_3"),
             _mesh("IfcWindow_4", materialien=[_Material("Glas klar"), _Material("Holz")])]
    for t in teile:                       # Attrappe: je Slot eine gleich grosse Fläche
        t.data.polygons = [SimpleNamespace(material_index=k, area=1.0) for k in range(len(t.material_slots))]
    b, befund = _setze(monkeypatch, tmp_path, teile, {"Holz": "fichte", "Glas klar": "sandstein"},
                       fassade="klinker")
    assert _namen(teile)[:3] == [["je_material:fichte", "fassade:klinker"], ["fassade:klinker"],
                                 ["je_material:fichte", "Putz"]], "Eine Art ohne Wahl bleibt."
    assert _namen(teile)[4] == ["je_material:sandstein", "je_material:fichte"]
    assert teile[0].material_slots[0].material[b.URSPRUNG_MARKE] == "Holz", "Die Kennung bleibt."
    assert befund["_anteile"]["IfcWall_1"] == {"Holz": 0.5} and befund["_anteile"]["Teil"] == {"Holz": 0.5}
    assert befund["je_material"]["Holz"]["objekte"] == 3 and befund["arten"]["fassade"]["objekte"] == 3


def test_was_fehlt_und_was_nur_am_gelaende_ist_steht_im_bericht(monkeypatch, tmp_path):
    teile = [_mesh("IfcSite_G", materialien=[_Material("Wiese")]), _mesh("IfcWall_1", materialien=[_Material("Holz")])]
    _, befund = _setze(monkeypatch, tmp_path, teile, {"Wiese": "stampflehm", "Weg": "fichte", "Holz": "fichte"})
    assert _namen(teile)[0] == ["Wiese"], "Gelände bekommt nie eine gewählte Textur."
    assert befund["nur_am_gelaende"] == ["Wiese"] and befund["nicht_im_modell"] == ["Weg"]


def test_ohne_wahl_beim_namen_bleibt_der_bericht_der_bisherige(monkeypatch, tmp_path):
    wand = _mesh("IfcWall_1", materialien=[_Material("Putz")])
    _, befund = _setze(monkeypatch, tmp_path, [wand], {}, fassade="klinker")
    assert not {"je_material", "nicht_im_modell", "nur_am_gelaende", "_anteile"} & set(befund)


@pytest.mark.parametrize("name, scheibe", [
    ("Glas", True), ("Isolierglas 2-fach", True), ("Verglasung", True), ("Glass", True),
    ("Glaswolle", False), ("Glaswolldämmung", False), ("Glas-Faser", False), ("Fiberglass", False),
    ("Schaumglasplatte", False), ("Foamglas T4+", False), ("glass wool", False), ("Zellglas", False),
    ("Glaswolle + Glas", True), ("Beton", False)])
def test_glaswolle_ist_keine_scheibe(monkeypatch, name, scheibe):
    assert _blender(monkeypatch, [])._ist_glas(SimpleNamespace(name=name, node_tree=None)) is scheibe


# ============================================================ C · Namen, Flächen, Sätze

LANG = "Aussenwand Holzständer hinterlüftet + Dämmung Mineralwolle + Gipsfaser " * 2


@pytest.mark.parametrize("name, gewaehlt, datei, treffer", [
    ("Beton", ["Beton"], (), "Beton"), ("Beton.001", ["Beton"], ("Beton",), "Beton"),
    ("Beton.001", ["Beton"], ("Beton", "Beton.001"), None), ("Beton.001", ["Beton.001"], (), "Beton.001"),
    ("Beton 2", ["Beton"], (), None), ("beton", ["Beton"], (), None), ("", ["Beton"], (), None),
    (None, ["Beton"], (), None),
    (LANG.encode()[:63].decode(errors="ignore"), [LANG], (LANG,), LANG),
    (LANG.encode()[:59].decode(errors="ignore") + ".001", [LANG], (LANG,), LANG),
    (LANG.encode()[:63].decode(errors="ignore"), [LANG, LANG + "x"], (), None)])
def test_der_name_aus_blender_findet_den_aus_der_datei(name, gewaehlt, datei, treffer):
    assert materialwahl.finde_material(name, gewaehlt, datei) == treffer


def _glb(pfad, js):
    roh = json.dumps(js).encode()
    roh += b" " * (-len(roh) % 4)
    pfad.write_bytes(struct.pack("<4sII", b"glTF", 2, 20 + len(roh)) + struct.pack("<I4s", len(roh), b"JSON") + roh)
    return pfad


def test_die_liste_der_materialien_mit_der_zahl_der_bauteile(tmp_path):
    netz = lambda *m: {"primitives": [{"material": k} if k is not None else {} for k in m]}  # noqa: E731
    glb = _glb(tmp_path / "m.glb", {
        "materials": [{"name": "Holz"}, {"name": "Putz"}, {}, {"name": "Unbenutzt"}, {"name": "Holz"}],
        "meshes": [netz(0, 0, 1), netz(1), netz(2, None), netz(4, 0)],
        "nodes": [{"mesh": 0}, {"mesh": 1}, {"mesh": 1}, {"mesh": 2}, {"mesh": 3}, {"name": "leer"}]})
    assert materialwahl.materialien_im_modell(glb) == [
        {"name": "Putz", "bauteile": 3}, {"name": "Holz", "bauteile": 2}]
    assert materialwahl.materialien_im_modell(_glb(tmp_path / "leer.glb", {})) == []
    (tmp_path / "x.glb").write_bytes(b"kein glb")
    with pytest.raises(ValueError):
        materialwahl.materialien_im_modell(tmp_path / "x.glb")


@pytest.mark.parametrize("belegt, zahl", [(0, 3), (2, 3), (3, 2), (5, 0)])
def test_der_prompt_wird_nie_laenger_als_mit_fuenf_arten(belegt, zahl):
    je = {str(k): {"id": i, "sichtbar": 0.1} for k, i in enumerate(materialwahl.BIBLIOTHEK)}
    saetze = materialwahl.saetze_je_material(je, "a house", belegt=belegt)
    assert len(saetze) == zahl and not any(prompts.bauteilwaechter(s["satz"])["gefunden"] for s in saetze)


def test_ein_vorgezogener_stoff_zaehlt_mit(tmp_path, monkeypatch):
    """Steht der Stoff einer Art vorne, fehlt sein Satz hinten. Der Prompt bleibt trotzdem bei fünf."""
    _texturen(tmp_path, monkeypatch)
    arten = dict(zip(materialwahl.ARTEN, ("backstein", "klinker", "sandstein", "stampflehm")))
    ordner = _bestellung(tmp_path, {**{a: {"id": i} for a, i in arten.items()},
                                    "je_material": {"A": {"id": "fichte"}, "B": BETON}}, material_vorne=True)
    protokoll, attrappen = _kette(tmp_path)
    je = {n: {"id": i, "objekte": 1, "gelaende": 0, "sichtbar": 0.2} for n, i in
          (("A", "fichte"), ("B", BETON["id"]))}
    antwort = _lauf(tmp_path, ordner, _mit_flaechen(attrappen, je))
    assert antwort["tat"] == abholer.TAT_VERARBEITET, antwort["grund"]
    assert protokoll["render"][0].prompt.count("surfaces of spruce wood") == 1
    assert "concrete" not in protokoll["render"][0].prompt


def test_gleicher_stoff_ein_satz_und_was_nicht_zu_sehen_ist_keiner():
    je = {"A": {"id": "fichte", "sichtbar": 0.1}, "B": {"id": "fichte", "sichtbar": 0.15},
          "C": {"id": "klinker", "sichtbar": 0.2}, "D": {"id": "sandstein", "sichtbar": 0.0},
          "E": {"id": "stampflehm", "sichtbar": None}}
    assert [z["id"] for z in materialwahl.saetze_je_material(je, "")] == ["fichte", "klinker"]
    assert [z["id"] for z in materialwahl.saetze_je_material(je, "Spruce wood house")] == ["klinker"]


# ============================================================ D · echtes Blender

#: Ein Python mit dem Modul ``bpy`` (kein Produkt-Weg; dort ruft die Naht Blender selbst).
BPY = os.environ.get("AIIMAGING_PROBE_BPY")


@ifc.mit_ifc
@pytest.mark.skipif(not BPY, reason="AIIMAGING_PROBE_BPY nennt kein Python mit bpy")
def test_im_blender_bild_haben_zwei_materialien_zwei_oberflaechen(monkeypatch, tmp_path):
    from PIL import Image
    import numpy as np
    # 48 Materialien ohne Farbe an lauter Proxys, aus einer IFC durch den echten Umwandler. Im
    # Raster statt in einer Reihe, sonst ist ein Teil im Bild nur wenige Punkte gross.
    monkeypatch.setattr(ifc, "ERZEUGER", ifc.ERZEUGER.replace(
        "A(n * 3, 0, 0)", "A((n % 8) * 1.3, (n // 8) * 1.3, 0)"))
    ifc._wandle(tmp_path, "viele")
    glb = tmp_path / "t.glb"
    assert {m["bauteile"] for m in materialwahl.materialien_im_modell(glb)} == {1}
    karten = {}
    for name, farbe in (("rot", (200, 30, 30)), ("blau", (30, 30, 200))):
        karten[name] = {k: str(tmp_path / f"{name}_{k}.png") for k in ("Color", "Roughness", "Displacement")}
        for k, p in karten[name].items():
            Image.new("RGB", (8, 8), farbe if k == "Color" else (128, 128, 128)).save(p)
    wahl = tmp_path / "wahl.json"
    wahl.write_text(json.dumps({"arten": {}, "je_material": {
        "Stoff 18": {"id": "fichte", "karten": karten["rot"]},
        "Stoff 21": {"id": "klinker", "karten": karten["blau"]}, "Weg": {"id": "klinker", "karten": karten["blau"]}}}))

    def rechne(name, *mehr):
        aus = tmp_path / name
        lauf = subprocess.run([BPY, str(RUNNER), "--", "--glb", str(glb), "--out", str(aus), "--aufloesung", "256",
                               "--samples", "8", *mehr], capture_output=True, text=True, timeout=600)
        assert lauf.returncode == 0, lauf.stderr[-2000:] + lauf.stdout[-2000:]
        bericht = json.loads(next(aus.glob("*.json")).read_text(encoding="utf-8"))
        lies = lambda f: np.asarray(Image.open(bericht[f]).convert("RGB")).astype(int)  # noqa: E731
        return bericht, lies("beauty_png"), lies("material_id_png")

    b0, vorher, _ = rechne("ohne")
    b1, nachher, kennung = rechne("mit", "--materialien", str(wahl))
    je = b1["materialien"]["je_material"]
    maske = {e["name"]: (kennung == e["farbe_srgb_8bit"]).all(axis=2) for e in b1["material_id_tabelle"]}
    teil = {k: next(m for n, m in maske.items() if n.startswith(f"IfcBuildingElementProxy_Teil_{k}_"))
            for k in range(48)}
    assert min(teil[18].sum(), teil[21].sum()) > 50
    rot, blau = nachher[teil[18]].mean(axis=0), nachher[teil[21]].mean(axis=0)
    assert rot[0] > rot[2] + 40 and blau[2] > blau[0] + 40, (rot, blau)
    rest = [abs(nachher[m].mean(axis=0) - vorher[m].mean(axis=0)).max()
            for k, m in teil.items() if k not in (18, 21) and m.any()]
    assert len(rest) == 46 and max(rest) < 12, "Alles andere bleibt wie zuvor, bis auf den Widerschein."
    assert je["Stoff 18"]["sichtbar"] == pytest.approx(teil[18].mean(), abs=1e-5)
    assert b1["materialien"]["nicht_im_modell"] == ["Weg"] and "materialien" not in b0
