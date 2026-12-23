"""A1403 «Kein altes falsches Bild»: Bestehende Mappen rechnen nach der Korrektur des Bildausschnitts einmal neu.

Seit A1394 und A1397 rahmt die Kamera ein Modell mit Z oben anders, bei gleichen Einstellungen. Der Zwischenspeicher
der Mappe sieht das nur an ``kette.FASSUNGEN``. Eine alte Mappe entsteht hier, wie sie früher entstand: auf der
Anfangsfassung. Gefahren wird ``arbeitsgang.rechne``, der Weg von «Rechnen».
"""
from __future__ import annotations

import json
import sys

import pytest
from test_a1343_kopie import FLAECHE, Werkbank, _abdruck, _png
from test_a1397_rahmen_z_oben import MIT_GELAENDE, _anteil_haus, _schreibe
from test_multipass import ohne_blender

from aiimaging import arbeitsgang, glbbox, kette
from aiimaging.graph import FASSUNG_ANFANG

NEU_AB = ["multipass", "render", "qa"]


@pytest.fixture(scope="module")
def server():
    sys.path.insert(0, str(FLAECHE))
    try:
        import server as modul
        return modul
    finally:
        sys.path.remove(str(FLAECHE))


class Bank(Werkbank):
    """Wie dort, dazu färbt jede Bank ihr Bild anders: So ist zu sehen, welches in der Mappe steht."""

    def __init__(self, ton=30):
        super().__init__()
        self.ton = ton

    def render(self, *, knoten, eingaben, out_dir):
        aus = super().render(knoten=knoten, eingaben=eingaben, out_dir=out_dir)
        return {**aus, "bild_png": _png(out_dir / "bild.png", self.ton)}


def _anlegen(tmp_path, achse="Z"):
    mappe = tmp_path / "Haus am Hang"
    mappe.mkdir()
    glb = _schreibe(mappe / "haus.glb", MIT_GELAENDE, achse)
    arbeitsgang.lege_an(mappe, glb, einstellungen={"prompt": "Abendlicht", "seed": 7, "up_axis": achse,
                                                   "aufloesung": 160, "samples": 1})
    return mappe


@pytest.fixture(params=["Z", "Y"])
def alte_mappe(tmp_path, request):
    """Angelegt und gerechnet mit der Fassung von früher; das Bild hat den Ton 30."""
    mappe = _anlegen(tmp_path, request.param)
    with pytest.MonkeyPatch.context() as frueher:
        frueher.setitem(kette.FASSUNGEN, kette.ART_MULTIPASS, FASSUNG_ANFANG)
        bank = Bank(30)
        assert arbeitsgang.rechne(mappe, ausfuehrer=bank.tabelle())["lauf"]["status"] == "ok"
        assert bank.aufrufe == ["geometrie", *NEU_AB]
        # Die Gegenseite: Auf der alten Fassung kommt das alte Bild, ohne dass etwas rechnet.
        nochmal = Bank(99)
        arbeitsgang.rechne(mappe, ausfuehrer=nochmal.tabelle())
        assert nochmal.aufrufe == []
    return mappe


# ------------------------------------------------------------------------------------- Satz 1
def test_eine_alte_mappe_rechnet_blender_und_alles_danach_einmal_neu(alte_mappe):
    bank = Bank(200)
    ergebnis = arbeitsgang.rechne(alte_mappe, ausfuehrer=bank.tabelle())
    assert bank.aufrufe == NEU_AB, "Blender und alles danach neu, nur die Geometrie aus dem Speicher"
    bild = alte_mappe / ergebnis["bilder"][-1]
    assert bild.read_bytes() == _png_bytes(alte_mappe.parent, 200), "das neue Bild, nicht das alte"
    danach = Bank(99)
    arbeitsgang.rechne(alte_mappe, ausfuehrer=danach.tabelle())
    assert danach.aufrufe == [], "nur einmal neu"


def test_auch_eine_mappe_der_0_4_0_rechnet_einmal_neu(tmp_path):
    """Die 0.4.0 steht beim Blender-Schritt auf +2. Seither sind Kuppeln ohne Fleck (A1705, A1777)."""
    mappe = _anlegen(tmp_path)
    with pytest.MonkeyPatch.context() as frueher:
        frueher.setitem(kette.FASSUNGEN, kette.ART_MULTIPASS, FASSUNG_ANFANG + 2)
        arbeitsgang.rechne(mappe, ausfuehrer=Bank(30).tabelle())
    bank = Bank(200)
    arbeitsgang.rechne(mappe, ausfuehrer=bank.tabelle())
    assert bank.aufrufe == NEU_AB
    danach = Bank(99)
    arbeitsgang.rechne(mappe, ausfuehrer=danach.tabelle())
    assert danach.aufrufe == [], "nur einmal neu"


def _png_bytes(ort, ton):
    datei = ort / f"ton{ton}.png"
    _png(datei, ton)
    return datei.read_bytes()


@ohne_blender
def test_mit_echtem_blender_steht_das_haus_danach_gross_im_bild(tmp_path, monkeypatch):
    """Das alte Ergebnis rahmte nach der Szene, wie vor A1397; danach rechnet dieselbe Mappe mit dem Rahmen von heute."""
    mappe, berichte = _anlegen(tmp_path), []

    def tabelle():
        t = Bank().tabelle()

        def multipass(**kw):
            berichte.append(kette.AUSFUEHRER[kette.ART_MULTIPASS](**kw))
            return berichte[-1]
        return {**t, kette.ART_MULTIPASS: multipass}

    with pytest.MonkeyPatch.context() as frueher:
        frueher.setitem(kette.FASSUNGEN, kette.ART_MULTIPASS, FASSUNG_ANFANG)
        frueher.setattr(glbbox, "rahmungsbox", lambda *_a, **_k: {"box": None, "nach": "szene", "grund": "früher"})
        # Ohne Standpunkt stellte der Runner von heute (A1588) schon dieses Bild nach; «s» rechnet wie damals.
        arbeitsgang.rechne(mappe, kamera="s", ausfuehrer=tabelle())
    arbeitsgang.rechne(mappe, ausfuehrer=tabelle())
    assert len(berichte) == 2, "Blender lief ein zweites Mal"
    assert _anteil_haus(berichte[0]) < 6 and _anteil_haus(berichte[1]) > 15


# ------------------------------------------------------------------------------------- Satz 2
def test_alte_bilder_und_urteile_bleiben_unberuehrt_liegen(alte_mappe, server):
    def bilder():
        return json.loads((alte_mappe / "projekt.json").read_text(encoding="utf-8"))["bilder"]

    vorher = {n: h for n, h in _abdruck(alte_mappe).items() if n.startswith(("laeufe", "speicher"))}
    eintraege = bilder()
    assert any(n.endswith("bild.png") for n in vorher) and eintraege[0]["score"] == 0.9
    arbeitsgang.rechne(alte_mappe, ausfuehrer=Bank(200).tabelle())
    nachher = _abdruck(alte_mappe)
    assert {n for n, h in vorher.items() if nachher.get(n) != h} == set(), "gelöscht, umbenannt oder überschrieben"
    assert bilder()[:len(eintraege)] == eintraege, "Bild und Urteil von früher stehen Wort für Wort da"
    assert len(bilder()) == len(eintraege) + 1
    assert all(b["vorhanden"] is True for b in server.sicht(alte_mappe)["bilder"])


# ------------------------------------------------------------------------------------- Satz 3
def test_beim_oeffnen_rechnet_nichts(alte_mappe, server, monkeypatch):
    def verboten(**_k):
        raise AssertionError("beim Öffnen wird nicht gerechnet")
    for art in list(kette.AUSFUEHRER):
        monkeypatch.setitem(kette.AUSFUEHRER, art, verboten)
    vorher = _abdruck(alte_mappe)
    bilder = server.sicht(alte_mappe)["bilder"]
    assert bilder and bilder[0]["vorhanden"] is True, "das alte Bild ist weiter zu sehen"
    assert _abdruck(alte_mappe) == vorher
