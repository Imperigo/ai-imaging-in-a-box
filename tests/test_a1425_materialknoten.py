"""A1425: Der Knoten «Oberfläche» sagt vor dem Rechnen, was für ein Material gilt. Sagt er dasselbe
wie der Bildrechner?

Der Knoten liest die Datei im Browser (``kosmovis/packages/kosmo-kernel/src/derive/modell-materialien.ts``),
der Runner in Blender. Zwei Stellen, eine Regel: Beide werden gegen dieselbe Fall-Liste gehalten,
``a1425-materialien.json``. Hier steht die Seite des Runners, in
``kosmovis/apps/visbox-knoten/test/a1425-materialknoten.test.tsx`` die des Knotens. Ein neues Wort in
``materialwahl`` ohne Fall in der Liste fällt hier auf.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from aiimaging import abholer, kosmo_szene, maske, materialwahl

from test_a1420_je_material import _glb, _mit_flaechen, _setze
from test_grundlage_varianten import _mit_schoenbild
from test_kettenlauf_26august import _kette, _lauf
from test_material_der_variante_337 import PROMPT_337, _in_ablage, dateien  # noqa: F401
from test_n5_glas_bericht import _Material, _mesh

KOPIE = Path(__file__).resolve().parents[1] / "kosmovis"
KERN = KOPIE / "packages" / "kosmo-kernel" / "src" / "derive" / "modell-materialien.ts"
LISTE = KOPIE / "apps" / "visbox-knoten" / "test" / "fixtures" / "a1425-materialien.json"
ARTEN = {a: "klinker" for a in materialwahl.ARTEN}


@pytest.fixture(scope="module")
def faelle():
    return json.loads(LISTE.read_text(encoding="utf-8"))


def liste_des_runners(monkeypatch, tmp_path, gltf) -> list[dict]:
    """Was der Runner mit einer Textur für alle fünf Arten täte, je Material gezählt."""
    knoten, stoffe = gltf["nodes"], gltf["materials"]
    objekte = [_mesh(k.get("name", ""), **(k.get("extras") or {})) for k in knoten]
    for i, k in enumerate(knoten):
        for c in k.get("children", ()):
            objekte[c].parent = objekte[i]
    netze, davor = [], []
    for o, k in zip(objekte, knoten):
        if "mesh" not in k:
            continue
        nummern = [p["material"] for p in gltf["meshes"][k["mesh"]]["primitives"]]
        for n in nummern:
            m = _Material(stoffe[n].get("name", ""), **(stoffe[n].get("extras") or {}))
            durchlass = (stoffe[n].get("extensions") or {}).get("KHR_materials_transmission", {})
            m.node_tree = SimpleNamespace(nodes=[SimpleNamespace(type="BSDF_PRINCIPLED", inputs={
                "Transmission Weight": SimpleNamespace(default_value=durchlass.get("transmissionFactor", 0))})])
            o.material_slots.append(SimpleNamespace(material=m))
        netze.append(o)
        davor.append([s.material.name for s in o.material_slots])
    b, _ = _setze(monkeypatch, tmp_path, netze, {}, **ARTEN)
    aus = {}
    for o, namen in zip(netze, davor):
        gelaende = b._bauteil_art(o, materialwahl, maske, set()) == "gelaende"
        for name in dict.fromkeys(n for n in namen if n):
            nachher = o.material_slots[namen.index(name)].material.name
            z = aus.setdefault(name, {"name": name, "bauteile": 0, "gelaende": 0, "jeArt": {}, "fest": 0})
            z["bauteile"] += 1
            if gelaende:
                z["gelaende"] += 1
            elif nachher == name:
                z["fest"] += 1
            else:
                art = nachher.split(":")[0]
                z["jeArt"][art] = z["jeArt"].get(art, 0) + 1
    for z in aus.values():
        z["farbe"] = any(not (m.get("extras") or {}).get("ohne_farbe") for m in stoffe if m.get("name") == z["name"])
    return sorted(aus.values(), key=lambda z: (-z["bauteile"], z["name"]))


def test_die_fall_liste_ist_was_der_runner_tut(monkeypatch, tmp_path, faelle):
    assert faelle["liste"] == liste_des_runners(monkeypatch, tmp_path, faelle["gltf"])


def test_die_zahlen_sind_die_der_auskunft_am_rechner(tmp_path, faelle):
    assert [{"name": z["name"], "bauteile": z["bauteile"]} for z in faelle["liste"]] == \
        materialwahl.materialien_im_modell(_glb(tmp_path / "m.glb", faelle["gltf"]))


def test_art_und_herkunft_je_fall(faelle):
    for f in faelle["arten"]:
        assert list(materialwahl.art_und_herkunft(
            f["name"], kind=f.get("kind"), predefined=f.get("predefined"), opening_type=f.get("openingType"),
            ist_gelaende=f.get("gelaende", False), namen=f.get("namen", ()))) == [f["art"], f["herkunft"]], f


def test_die_namen_je_fall(monkeypatch, faelle):
    from test_n5_glas_bericht import _runner
    glas = _runner(monkeypatch, [])._ist_glas
    for name, (gelaende, scheibe, benannt) in faelle["namen"].items():
        assert maske.ist_gelaende(name) is gelaende, name
        assert glas(SimpleNamespace(name=name, node_tree=None)) is scheibe, name
        assert materialwahl.ist_benanntes_material(name) is benannt, name


def test_kein_wort_der_regeln_ohne_fall(monkeypatch, faelle):
    """Wächst eine Regel am Rechner, muss der Knoten mitwachsen."""
    from test_n5_glas_bericht import _runner
    arten = faelle["arten"]
    assert set(materialwahl.KIND_ZU_ART) <= {f.get("kind") for f in arten}
    assert set(materialwahl.IFC_ZU_ART) <= {f["name"].split("_")[0] for f in arten}
    assert set(materialwahl.DACH_TYPEN) <= {f.get("predefined") for f in arten}
    texte = " ".join(f["name"].lower() for f in arten)
    for wort in [w for _, ws in materialwahl.NAME_ZU_ART for w in ws] + [*materialwahl.NAME_OEFFNUNG, *materialwahl.NAME_TUER]:
        assert wort in texte, wort
    namen = [n.lower() for n in faelle["namen"]]
    for wort in [*maske.GELAENDE_WOERTER, *_runner(monkeypatch, []).GLAS_WOERTER]:
        assert any(wort in n for n in namen), wort
    for muster in maske.GELAENDE_MUSTER:
        assert any(n.startswith(muster.rstrip("*")) for n in namen), muster


def test_bestellt_wird_was_der_knoten_schreibt(tmp_path, monkeypatch, faelle):
    """Die Bestellung aus der Probe des Knotens geht durch die Prüfung am Rechner."""
    from test_knoten_material import _texturen
    _texturen(tmp_path, monkeypatch)
    block = kosmo_szene.materialien_aus_szene(faelle["bestellung"])
    assert not block.get("maengel"), block
    assert set(block["materialien"]["je_material"]) == set(faelle["bestellung"]["je_material"])


def test_der_knoten_kennt_dieselbe_grenze_fuer_namen():
    grenze = re.search(r"MATERIALNAME_HOECHSTENS = (\d+)", KERN.read_text(encoding="utf-8"))
    assert int(grenze[1]) == materialwahl.NAME_HOECHSTENS


def test_die_gebaute_ansicht_traegt_das_fenster():
    """``dist/`` ist eingecheckt: Quelle ohne Bau hiesse, der Nutzer sieht nichts davon."""
    dist = KOPIE / "apps" / "visbox-knoten" / "dist"
    assert any("Materialien des Modells" in p.read_text(encoding="utf-8") for p in dist.rglob("*.js"))


# ============================================================ die Variante mit anderem Fassadenstoff

def test_der_runner_zaehlt_je_art_was_beim_namen_gewaehlt_ist(monkeypatch, tmp_path):
    def teile():
        aus = [_mesh("IfcWall_1", materialien=[_Material("Holz"), _Material("Putz")]),
                _mesh("IfcWall_2", materialien=[_Material("Putz")]), _mesh("IfcWall_3", materialien=[_Material("Holz")]),
                _mesh("IfcRoof_4", materialien=[_Material("Holz")]), _mesh("IfcSite_5", materialien=[_Material("Holz")])]
        aus[0].data.polygons = [SimpleNamespace(material_index=k, area=1.0) for k in (0, 1)]
        return aus
    _, befund = _setze(monkeypatch, tmp_path, teile(), {"Holz": "fichte"}, fassade="backstein")
    assert befund["beim_namen_je_art"] == {"dach": 1, "fassade": 2}, "Gelände behält ohnehin alles."
    assert "beim_namen_je_art" not in _setze(monkeypatch, tmp_path, teile(), {}, fassade="backstein")[1]


@pytest.mark.parametrize("je_art, satz", [
    ({"fassade": 3, "dach": 9}, " 3 Wände mit einem beim Namen gewählten Material behalten es."),
    ({"fassade": 1}, " 1 Wand mit einem beim Namen gewählten Material behält es."),
    ({"dach": 2}, ""),
    (None, " Wände mit einem beim Namen gewählten Material behalten es."),       # ein Bericht ohne die Zahl
    (False, "")])                                                               # ohne Wahl beim Namen
def test_die_variante_sagt_welche_waende_ihren_stoff_behalten(tmp_path, monkeypatch, dateien, je_art, satz):  # noqa: F811
    protokoll, attrappen = _kette(tmp_path)
    if je_art is not False:
        attrappen = _mit_flaechen(attrappen, {"Putz": {"id": "fichte", "objekte": 9, "gelaende": 0, "sichtbar": 0.2}},
                                  **({"beim_namen_je_art": je_art} if je_art else {}))
    attrappen = _mit_schoenbild(attrappen)
    wahl = {"fassade": {"id": "holzlattung-fichte"}}
    if je_art is not False:
        wahl["je_material"] = {"Putz": {"id": "fichte"}}
    erste = _lauf(tmp_path, _in_ablage(tmp_path, "vis-1-aaaaaa", prompt=PROMPT_337, vis={"skip": True},
                                       materialien=wahl), attrappen)
    assert erste["tat"] == abholer.TAT_VERARBEITET, erste["grund"]
    antwort = _lauf(tmp_path, _in_ablage(
        tmp_path, "vis-2-bbbbbb", prompt=f"{PROMPT_337}, Fassade aus Backstein", mit_modell=False, materialien=wahl,
        vis={"grundlage": erste["ergebnis"]["grundlage"]["id"], "seed": 7}), attrappen)
    assert antwort["tat"] == abholer.TAT_VERARBEITET, antwort["grund"]
    ganz = antwort["ergebnis"]["angewandt"]["variante"]["satz"]
    assert "Gerechnet wird die Fassade mit «Backstein»" in ganz
    assert ganz.endswith(f"(laenger als eine Variante).{satz} (Befund 337)"), ganz
    assert ganz in antwort["ergebnis"]["qa"]["verdict"]["hinweise"], "ein Satz, nicht zwei"
