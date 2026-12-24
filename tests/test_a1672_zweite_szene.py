"""A1672 «Nur was im Bild ist, zählt»: Eine zweite Szene in der glb verschiebt weder Hüllbox noch Kamera.

Blender legt beim Einlesen die Körper aller Szenen an und zeigt nur die der Standardszene. Der Läufer zählte sie alle zur
Hüllbox, die Kamera stand darum weit neben dem Haus. Gefahren wird mit echtem Blender, der Knotenansicht und beiden
Speichern.
"""
from __future__ import annotations

import pytest
from test_a1403_alte_mappe import Bank
from test_a1648_textur_z import SZENEN, _abweichung, _datei, _k, _lage
from test_a1654_textur_ifc import _lies, _schreibe
from test_multipass import ohne_blender
from test_zwischenspeicher import _auftrag, _multipass_zaehler

from aiimaging import abholer, arbeitsgang, glbbox, graph, kette, knotenweg, seams


def _variante():
    """Dasselbe Haus noch einmal, 60 m weiter, mit denselben Namen und einem eigenen Stoff."""
    return [_k("Haus", 1, _lage((60, 0, 0))), _k("Anbau", 2, _lage((75, 0, 20)))]


def _zwei_szenen(pfad, szene="einfach", achse="Y", *, zuerst=False, nummer=0, weitere=_variante):
    """Die Datei von ``_datei`` mit den Körpern ``weitere`` in einer eigenen Szene.

    ``zuerst`` legt die zweite Szene vor die andere, Knoten eingeschlossen; ``nummer=None`` nennt keine Standardszene."""
    haus = SZENEN.get(szene, szene)
    js, daten = _lies(_datei(pfad, lambda: [*weitere(), *haus()] if zuerst else [*haus(), *weitere()], achse))
    wurzeln, zahl = js["scenes"][0]["nodes"], len(weitere())
    haupt, neben = (wurzeln[zahl:], wurzeln[:zahl]) if zuerst else (wurzeln[:-zahl], wurzeln[-zahl:])
    js["scenes"] = [{"name": "Variante", "nodes": neben}, {"nodes": haupt}] if zuerst else [
        {"nodes": haupt}, {"name": "Variante", "nodes": neben}]
    js.pop("scene", None)
    if nummer is not None:
        js["scene"] = nummer
    return _schreibe(pfad, js, daten)


def _figur():
    """Eine Figur mit eigenem Skelett. Blender legt dafür eine unsichtbare Hilfskugel in den Ursprung."""
    return [_k("Figur", 4, _lage((60, 0, 9)), haut=True), _k("Knochen", None, _lage((60, 0, 9)))]


def _strahler():
    """Ein Licht der fremden Szene neben dem Haus. Ohne Schutz färbt es das Schönbild in Blender 4.2, ab 5 nicht."""
    return [_k("Strahler", lage=_lage((14, 7, 10), um_y=60, um_x=-30), licht=True)]


def _beide_mit_skelett(pfad):
    """Zwei Häute, je mit einem Gelenk: Die erste gehört zur fremden Szene, die zweite trägt das Haus im Bild."""
    js, daten = _lies(_zwei_szenen(pfad, "knochen", zuerst=True, nummer=1, weitere=_figur))
    haut = js["skins"][0]
    js["skins"] = [{**haut, "joints": [gelenk]} for gelenk in haut["joints"]]
    [knoten for knoten in js["nodes"] if "skin" in knoten][1]["skin"] = 1
    return _schreibe(pfad, js, daten)


def _in_keiner_szene(pfad):
    """Eine leere zweite Szene, und die Variante steht in keiner."""
    js, daten = _lies(_zwei_szenen(pfad))
    js["scenes"][1] = {"name": "Leer"}
    return _schreibe(pfad, js, daten)


# ------------------------------------------------------------------------------------- Satz 1, 3 und 4: das Bild
FAELLE = {"danach": {}, "danach, Z oben": {"achse": "Z"}, "davor": {"zuerst": True, "nummer": 1},
          "davor, dieselben Bauteile": {"szene": lambda: [_k("IfcSlab_Boden", 1), _k("IfcWall_Haus", 0)], "zuerst": True,
                                        "nummer": 1, "weitere": lambda: [_k("IfcWall_Haus", 2, _lage((60, 0, 0)))]},
          "keine Standardszene genannt": {"nummer": None}, "bewegt": {"szene": "bewegt"},
          "mit Knochen": {"szene": "knochen"}, "mit Licht": {"szene": "mit_licht"},
          "auch die Variante mit Formziel": {"szene": "formziel", "weitere": lambda: SZENEN["formziel"]()},
          "Figur mit Skelett daneben": {"weitere": _figur}, "Licht daneben": {"weitere": _strahler},
          "beide mit Skelett": {"szene": "knochen", "baue": _beide_mit_skelett},
          "Körper in keiner Szene": {"baue": _in_keiner_szene}}


@ohne_blender
@pytest.mark.parametrize("fall", FAELLE)
def test_hier_steht_die_kamera_wie_ohne_die_zweite_szene(tmp_path, fall):
    wie = FAELLE[fall]
    achse = wie.get("achse", "Y")
    szene = wie.get("szene", "einfach")
    dateien = (_datei(tmp_path / "eine.glb", SZENEN.get(szene, szene), achse),
               wie["baue"](tmp_path / "zwei.glb") if "baue" in wie else _zwei_szenen(tmp_path / "zwei.glb", **wie))
    eine, zwei = (seams.glb_zu_multipass(glb, tmp_path / glb.stem, up_axis=achse, kamera="s", aufloesung=99, samples=4)
                  for glb in dateien)
    assert zwei["bbox"] == eine["bbox"]
    assert zwei["kamera"] == eine["kamera"]
    assert zwei["material_id_tabelle"] == eine["material_id_tabelle"]
    for bild in ("beauty_png", "material_id_png", "depth_png"):
        assert _abweichung(eine, zwei, bild) == 0, bild


def test_box_und_standpunkte_vor_dem_rechnen_sind_dieselben(tmp_path):
    for achse in "YZ":
        eine = _datei(tmp_path / f"eine{achse}.glb", SZENEN["einfach"], achse)
        for wie in ({}, {"zuerst": True, "nummer": 1}, {"nummer": None}):
            zwei = _zwei_szenen(tmp_path / f"zwei{achse}.glb", achse=achse, **wie)
            assert glbbox.szenenbox(zwei, up_axis=achse) == glbbox.szenenbox(eine, up_axis=achse)
            assert knotenweg.heim_standpunkte(zwei, achse) == knotenweg.heim_standpunkte(eine, achse)


# ------------------------------------------------------------------------------------- Satz 2: der Modell-Knoten
def _mappe(ort, glb):
    ordner = ort / "Haus"
    ordner.mkdir()
    ziel = ordner / "haus.glb"
    ziel.write_bytes(glb.read_bytes())
    arbeitsgang.lege_an(ordner, ziel, einstellungen={"prompt": "Abendlicht", "seed": 7, "up_axis": "Y",
                                                     "aufloesung": 160, "samples": 1})
    return ordner


def _noch_eine(glb):
    js, daten = _lies(glb)
    js["nodes"].append({"name": "Studie", "mesh": 0})
    js["scenes"].append({"nodes": [len(js["nodes"]) - 1]})
    return _schreibe(glb, js, daten)


def test_der_modell_knoten_sagt_dass_die_zweite_szene_nicht_dabei_ist(tmp_path):
    antwort = knotenweg.mappe_fuer_knoten(_mappe(tmp_path, _zwei_szenen(tmp_path / "m.glb")))
    assert antwort["glb_stand"]["satz"] == (
        "Die Datei enthält noch eine weitere Szene. Sie ist nicht dabei: Gezeigt und gerechnet wird nur die "
        "Standardszene.")
    assert antwort["grund"] == "" and antwort["huellbox_m"]


def test_bei_mehreren_nennt_er_die_zahl_und_ein_anderer_satz_bleibt_stehen(tmp_path):
    mappe = _mappe(tmp_path, _noch_eine(_zwei_szenen(tmp_path / "m.glb")))
    satz = "Die Datei enthält noch 2 weitere Szenen. Sie sind nicht dabei: Gezeigt und gerechnet wird nur die " \
           "Standardszene."
    assert knotenweg.mappe_fuer_knoten(mappe)["glb_stand"]["satz"] == satz
    _zwei_szenen(mappe / "haus.glb")                             # von Hand ersetzt, seit die Mappe gespeichert ist
    ersetzt = knotenweg.mappe_fuer_knoten(mappe)["glb_stand"]["satz"]
    assert ersetzt.startswith("Modell geändert seit") and ersetzt.endswith("nur die Standardszene.")


@pytest.mark.parametrize("fall", ["eine Szene", "leere zweite", "dieselben Körper", "nur ein Licht"])
def test_ohne_eigene_koerper_daneben_steht_kein_satz(tmp_path, fall):
    glb = _datei(tmp_path / "m.glb", SZENEN["einfach"], "Y")
    js, daten = _lies(glb)
    if fall == "leere zweite":
        js["scenes"].append({"name": "Leer"})
    elif fall == "dieselben Körper":
        js["scenes"].append({"nodes": list(js["scenes"][0]["nodes"])})
    elif fall == "nur ein Licht":
        js["nodes"].append({"name": "Sonne"})
        js["scenes"].append({"nodes": [len(js["nodes"]) - 1]})
    _schreibe(glb, js, daten)
    assert glbbox.weitere_szenen(glb) == 0
    assert knotenweg.mappe_fuer_knoten(_mappe(tmp_path, glb))["glb_stand"]["satz"] == ""


@pytest.mark.parametrize("inhalt", [b"", b"glTF-Attrappe", None])
def test_eine_unlesbare_datei_zaehlt_keine_szenen(tmp_path, inhalt):
    glb = tmp_path / "m.glb"
    if inhalt is not None:
        glb.write_bytes(inhalt)
    assert glbbox.weitere_szenen(glb) == 0


# ------------------------------------------------------------------------------------- Das alte, falsche Bild
def _frueher(monkeypatch):
    monkeypatch.setattr(glbbox, "ausserhalb_der_standardszene", lambda _glb: False)


#: Welche Dateien vor A1672 ein anderes Bild hatten: Körper in einer zweiten oder in keiner Szene, oder ein Licht.
SPEICHER = {"eine Szene": (lambda p: _datei(p, SZENEN["einfach"], "Y"), False), "zweite Szene": (_zwei_szenen, True),
            "leere zweite Szene": (lambda p: _zwei_szenen(p, weitere=lambda: [_k("Leer")]), False),
            "Körper in keiner Szene": (_in_keiner_szene, True),
            "nur ein Licht daneben": (lambda p: _zwei_szenen(p, weitere=_strahler), True)}


@pytest.mark.parametrize("fall", SPEICHER)
def test_das_alte_bild_kommt_nicht_mehr_aus_dem_speicher_des_abholers(tmp_path, monkeypatch, fall):
    baue, neu = SPEICHER[fall]
    glb = baue(tmp_path / "m.glb")
    monkeypatch.setattr(abholer, "_blender_fassung", lambda *_a, **_k: "Blender 4.2.1 LTS")
    laeufe = []

    def rechne():
        verarbeite = abholer.verarbeiter(out_wurzel=tmp_path / "aus", auto_richtungen=("s",),
                                         zwischenspeicher=graph.ArtefaktCache(tmp_path / "speicher"),
                                         _multipass=_multipass_zaehler(laeufe, tmp_path))
        with pytest.raises(abholer.AbholerError):              # nach Blender fehlt hier das KI-Programm
            verarbeite(_auftrag(tmp_path, glb))
        return len(laeufe)

    with monkeypatch.context() as alt:
        _frueher(alt)
        assert [rechne(), rechne()] == [1, 1]
    assert [rechne(), rechne()] == ([2, 2] if neu else [1, 1])


@pytest.mark.parametrize("fall", SPEICHER)
def test_das_alte_bild_kommt_nicht_mehr_aus_dem_speicher_der_mappe(tmp_path, monkeypatch, fall):
    baue, neu = SPEICHER[fall]
    glb = baue(tmp_path / "m.glb")
    mappe = _mappe(tmp_path, glb)

    def rechne():
        bank = Bank(30)
        arbeitsgang.rechne(mappe, ausfuehrer=bank.tabelle())
        return "multipass" in bank.aufrufe

    with monkeypatch.context() as alt:
        _frueher(alt)
        assert [rechne(), rechne()] == [True, False]
    assert [rechne(), rechne()] == [neu, False]


@pytest.mark.parametrize("achse", ["Y", "Z"])
def test_mit_einer_szene_bleibt_jeder_schluessel_der_bisherige(tmp_path, achse):
    """Gerechnet wie vor A1672, ohne die neue Frage nach den Szenen. Nur eine Datei mit zweien bekommt einen anderen."""
    def der_mappe(glb):
        knoten = graph.Knoten(id="geometrie", art=kette.ART_GEOMETRIE,
                              params={"bbox": None, "up_axis": achse, "glb_path": str(glb)})
        frueher = graph.inhalts_hash(knoten, [], param_dateien=kette.EINGABEDATEIEN[kette.ART_GEOMETRIE],
                                     fassung=kette.fassung_von(kette.ART_GEOMETRIE))
        return kette._knoten_hash(knoten, []) == frueher

    def des_abholers(glb):
        marke = {"_lage_der_texturen": 2} if achse == "Z" else {}          # seit A1648 und A1654
        params = {"glb_path": str(glb), "up_axis": achse, "aufloesung": 160}
        frueher = graph.inhalts_hash(
            graph.Knoten(id="multipass", art="multipass", params={**params, "_blender": "4.2.1", **marke}), [],
            param_dateien=("glb_path", "kontext_ply", "umgebung_hdr", "materialien_json", "umfeld_json"),
            fassung=kette.fassung_von(kette.ART_MULTIPASS))
        return abholer.multipass_schluessel(params, blender="4.2.1") == frueher

    eine = _datei(tmp_path / "eine.glb", SZENEN["einfach"], achse)
    zwei = _zwei_szenen(tmp_path / "zwei.glb", achse=achse)
    assert [der_mappe(eine), des_abholers(eine)] == [True, True]
    assert [der_mappe(zwei), des_abholers(zwei)] == [False, False]
