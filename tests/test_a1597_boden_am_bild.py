"""A1597, zweiter Teil: Am Bild auf der Seite und im PDF steht, ab welcher Höhe die Augenhöhe zählt.

Die Zahl kommt aus dem Bericht von Blender und steht seit diesem Auftrag am Bild in der Mappe
(``herkunft.augenhoehe_ab``). Ein Bild ohne sie zeigt nichts. Blender und Bildmodell sind
nachgestellt; dass Blender die Zahl liefert, prüft ``test_a1596_augenhoehe.py``.
"""
from __future__ import annotations

import copy
import hashlib

import pytest

from aiimaging import arbeitsgang, bericht_pdf, projekt
from test_a0851_klick_zum_bild import _Flaeche, _Offen, server_modul  # noqa: F401
from test_a1210_bericht_pdf import textauszug
from test_a1291_varianten import browser  # noqa: F401
from test_a1343_kopie import EINSTELLUNGEN, Werkbank, _glb

AB = {"z": -6.0, "abstand_m": 0.0, "bezug": "terrain_an_kamera", "satz": "egal"}
KAMERA = {"auge": [0.0, -30.0, -4.3], "augenhoehe_ab": AB}
SATZ = "Das Auge steht 1,70 m über dem Boden, gezählt ab dem Gelände am Standpunkt, Höhe -6,00 m."


class _Bank(Werkbank):
    def __init__(self, kamera):
        super().__init__()
        self.kamera = kamera

    def multipass(self, **kw):
        return {**super().multipass(**kw), **({"kamera": copy.deepcopy(self.kamera)} if self.kamera else {})}


def _gerechnet(ort, kamera):
    arbeitsgang.lege_an(ort, _glb(ort / "haus.glb"), einstellungen=EINSTELLUNGEN)
    arbeitsgang.rechne(ort, ausfuehrer=_Bank(kamera).tabelle())
    return ort, projekt.oeffne(ort)["projekt"]


def test_das_feld_steht_am_bild_und_aendert_weder_bild_noch_urteil(tmp_path):
    ort_mit, mit = _gerechnet(tmp_path / "mit", KAMERA)
    ort_ohne, ohne = _gerechnet(tmp_path / "ohne", None)
    a, b = mit["bilder"][0], ohne["bilder"][0]
    assert a["herkunft"].pop("augenhoehe_ab") == {
        "z": -6.0, "abstand_m": 0.0, "bezug": "terrain_an_kamera", "ueber_m": 1.7}
    assert "augenhoehe_ab" not in b["herkunft"]
    zeiten = ("erzeugt", "zuletzt_vermerkt")
    assert {k: v for k, v in a.items() if k not in zeiten} == {k: v for k, v in b.items() if k not in zeiten}
    assert a["geometrie_bestanden"] is True
    summen = [hashlib.sha256((o / e["bild"]).read_bytes()).hexdigest() for o, e in ((ort_mit, a), (ort_ohne, b))]
    assert summen[0] == summen[1]


@pytest.mark.parametrize("kamera", [
    {"auge": [0, 0, 1.7]}, {"auge": [0, 0, 1.7], "augenhoehe_ab": None}, {"auge": None, "augenhoehe_ab": AB},
    {"auge": [0, 0, 1.7], "augenhoehe_ab": {"z": None, "abstand_m": 1, "bezug": "x"}}, "kaputt"])
def test_ohne_brauchbare_angabe_steht_kein_feld_am_bild(tmp_path, kamera):
    assert "augenhoehe_ab" not in _gerechnet(tmp_path / "m", kamera)[1]["bilder"][0]["herkunft"]


def test_der_satz_nennt_boden_hoehe_und_abstand():
    def satz(**mehr):
        return bericht_pdf.satz_augenhoehe({"augenhoehe_ab": {
            "z": -6.0, "abstand_m": 0.0, "bezug": "terrain_an_kamera", "ueber_m": 1.7, **mehr}})
    assert satz() == SATZ
    assert "ab dem Gelände 12,3 m neben dem Standpunkt, Höhe 2,00 m" in satz(
        z=2.0, abstand_m=12.34, bezug="gelaende_in_der_naehe")
    assert "0,40 m unter dem Boden" in satz(ueber_m=-0.4)
    assert "Höhe 0,00 m" in satz(z=-0.001)
    for falsch in ({"z": "viel"}, {"ueber_m": float("nan")}, {"abstand_m": None}):
        assert satz(**falsch) is None
    for herkunft in (None, {}, {"augenhoehe_ab": None}, {"augenhoehe_ab": 3}, "alt"):
        assert bericht_pdf.satz_augenhoehe(herkunft) is None


@pytest.mark.parametrize("kamera", [KAMERA, None], ids=["neu", "älter"])
def test_seite_und_pdf_zeigen_denselben_satz_oder_nichts(browser, server_modul, tmp_path, kamera):
    ort, p = _gerechnet(tmp_path / "Haus A", kamera)
    seite = " ".join(textauszug(bericht_pdf.baue(p, ort))[1].split())
    assert (f"Kamera: {SATZ}" in seite) == bool(kamera) and ("Kamera:" in seite) == bool(kamera)
    with _Flaeche(server_modul, ort) as adresse, _Offen(browser, adresse) as tab:
        assert tab.werte("[...document.querySelectorAll('#bilder .augenhoehe')].map((e) => e.innerText)") == (
            [SATZ] if kamera else [])


def test_auch_mit_langer_begruendung_passt_die_seite(tmp_path):
    ort, p = _gerechnet(tmp_path / "Haus A", {**KAMERA, "augenhoehe_ab": {
        **AB, "abstand_m": 12.3, "bezug": "gelaende_in_der_naehe"}})
    p["bilder"][0]["herkunft"]["grund"] = "Ein langer Grund mit vielen Worten. " * 200
    seite = " ".join(textauszug(bericht_pdf.baue(p, ort))[1].split())
    assert "12,3 m neben dem Standpunkt, Höhe -6,00 m." in seite and "Marke:" in seite
    platz = {}
    for wer in ("mit", "ohne"):
        platz[wer] = bericht_pdf._bildseite(p, 0, p["bilder"][0], ort, {}).platz()
        p["bilder"][0]["herkunft"].pop("augenhoehe_ab", None)
    assert platz["mit"] >= platz["ohne"] >= 0, "die Begründung gibt der Kamera ihren Platz"
