"""A1760 «Figuren verschieben nichts»: Eine Figur mit Skelett verschiebt weder Hüllbox noch Augenhöhe.

Blender legt für jedes Skelett eine unsichtbare Hilfskugel mit 1 m Radius in den Ursprung. Sie zählte zur Hüllbox, das
Auge stand auf 0,7 statt 1,3 m. Gefahren wird mit echtem Blender und beiden Speichern.
"""
from __future__ import annotations

import pytest
from test_a1403_alte_mappe import Bank
from test_a1648_textur_z import SZENEN, _abweichung, _datei, _k, _lage
from test_a1654_textur_ifc import _lies, _schreibe
from test_a1672_zweite_szene import _mappe, _strahler, _zwei_szenen
from test_multipass import ohne_blender
from test_zwischenspeicher import _auftrag, _multipass_zaehler

from aiimaging import abholer, arbeitsgang, glbbox, graph, kette, seams

ORT = _lage((3, 0, -20))                                     # vor dem Haus, von Süden im Bild
SCHRAEG = _lage((3, 0, -20), um_y=35, um_x=12)


def _mit(*dazu):
    return lambda: [*SZENEN["einfach"](), *dazu]


def _figur(lage):
    """Ein Körper mit Haut; das Gelenk bringt ihn an seinen Ort, wie es der Knoten ohne Haut täte."""
    return _mit(_k("Figur", 4, lage, haut=True), _k("Knochen", None, lage))


OHNE = _mit(_k("Figur", 4, ORT))
#: Je Fall die Szene mit Skelett und dieselbe ohne.
FAELLE = {"Figur": (_figur(ORT), OHNE), "Figur gedreht": (_figur(SCHRAEG), _mit(_k("Figur", 4, SCHRAEG))),
          "Skelett ohne Haut": (_mit(_k("Figur", 4, ORT), _k("Knochen", None, ORT)), OHNE)}


def _rechne(ort, name, szene, achse):
    glb = _datei(ort / f"{name}.glb", szene, achse)
    return glb, seams.glb_zu_multipass(glb, ort / name, up_axis=achse, kamera="s", aufloesung=160, samples=4)


# ------------------------------------------------------------------------------------- Satz 1 bis 3: das Bild
@ohne_blender
@pytest.mark.parametrize("achse", ["Y", "Z"])
@pytest.mark.parametrize("fall", FAELLE)
def test_mit_skelett_steht_alles_wie_ohne(tmp_path, fall, achse):
    mit, ohne = FAELLE[fall]
    glb, a = _rechne(tmp_path, "mit", mit, achse)
    _glb, b = _rechne(tmp_path, "ohne", ohne, achse)
    assert a["kamera"]["auge"][2] == pytest.approx(1.3, abs=0.001)
    for eck, soll, vorschau in zip(a["bbox"], b["bbox"], glbbox.szenenbox(glb, up_axis=achse), strict=True):
        assert eck == pytest.approx(soll, abs=1e-4)
        assert eck == pytest.approx(vorschau, abs=1e-4)
    assert a["material_id_tabelle"] == b["material_id_tabelle"]
    for bild in ("beauty_png", "material_id_png", "depth_png"):
        assert _abweichung(a, b, bild) <= 0.002, bild


@ohne_blender
def test_die_figur_ist_im_bild(tmp_path):
    """Damit der Vergleich oben etwas sagt: Ohne die Figur ist das Bild ein anderes."""
    _glb, mit = _rechne(tmp_path, "mit", _figur(ORT), "Y")
    _glb, leer = _rechne(tmp_path, "leer", SZENEN["einfach"], "Y")
    assert "Pfosten mit Haut" in [z["name"] for z in mit["material_id_tabelle"]]
    assert _abweichung(mit, leer, "material_id_png") > 0.002


# ------------------------------------------------------------------------------------- Satz 4: das alte Bild
def _beides(pfad):
    """Zwei Szenen und ein Skelett in der gerechneten."""
    return _zwei_szenen(pfad, _figur(ORT))


def _verwaist(pfad):
    """Eine Haut, die kein Körper trägt, und ausserhalb der gerechneten Szene kein Körper."""
    js, daten = _lies(_zwei_szenen(pfad, weitere=lambda: [_k("Leer")]))
    js["skins"] = [{"joints": [0]}]
    glb = _schreibe(pfad, js, daten)
    assert not glbbox.ausserhalb_der_standardszene(glb)
    return glb


SPEICHER = {"Haut ohne Körper": (_verwaist, True),
            "mit Skelett": (lambda p: _datei(p, _figur(ORT), "Y"), True), "zwei Szenen und Skelett": (_beides, True),
            "ohne Skelett": (lambda p: _datei(p, OHNE, "Y"), False), "zwei Szenen ohne Skelett": (_zwei_szenen, False),
            "nur ein Licht daneben": (lambda p: _zwei_szenen(p, weitere=_strahler), False)}


def _frueher(monkeypatch):
    monkeypatch.setattr(kette, "traegt_skelett", lambda _glb: False)


@pytest.mark.parametrize("fall", SPEICHER)
def test_der_abholer_rechnet_nur_mit_skelett_einmal_neu(tmp_path, monkeypatch, fall):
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
def test_die_mappe_rechnet_nur_mit_skelett_einmal_neu(tmp_path, monkeypatch, fall):
    baue, neu = SPEICHER[fall]
    mappe = _mappe(tmp_path, baue(tmp_path / "m.glb"))

    def rechne():
        bank = Bank(30)
        arbeitsgang.rechne(mappe, ausfuehrer=bank.tabelle())
        return "multipass" in bank.aufrufe

    with monkeypatch.context() as alt:
        _frueher(alt)
        assert [rechne(), rechne()] == [True, False]
    assert [rechne(), rechne()] == [neu, False]


@pytest.mark.parametrize("inhalt", [b"", b"glTF", b"kein glb"])
def test_eine_unlesbare_datei_traegt_kein_skelett(tmp_path, inhalt):
    kaputt = tmp_path / "kaputt.glb"
    kaputt.write_bytes(inhalt)
    assert [kette.traegt_skelett(p) for p in (kaputt, tmp_path / "fehlt.glb", "")] == [False] * 3


def test_eine_leere_liste_ist_kein_skelett(tmp_path):
    glb = _datei(tmp_path / "m.glb", _figur(ORT), "Y")
    assert kette.traegt_skelett(glb)
    js, daten = _lies(glb)
    js["skins"] = []
    assert not kette.traegt_skelett(_schreibe(glb, js, daten))
