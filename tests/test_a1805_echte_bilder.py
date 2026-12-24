"""A1805: die vier Bilder, an denen die Prüfung sich messen lassen muss.

Alle zeigen synthetische Häuser. Die Bilder sind ausserhalb des Hauses einfarbig gefüllt und auf
6 Bit je Farbe gerundet, damit sie klein bleiben; die Bildgrösse ist die des Laufs.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from aiimaging import bauteilsuche as suche

PROBEN = Path(__file__).with_name("test_a1805_proben")


def _bericht(haus: str) -> dict:
    b = json.loads((PROBEN / f"{haus}.json").read_text(encoding="utf-8"))
    return dict(b, bauteil_id_png=str(PROBEN / f"{haus}_bauteile.png"), depth_png=str(PROBEN / f"{haus}_tiefe.png"),
                beauty_png=str(PROBEN / f"{haus}_grund.png"))


@pytest.fixture(scope="module")
def urteil():
    fertig: dict = {}

    def hole(bild, haus):
        if bild not in fertig:
            fertig[bild] = suche.suche(PROBEN / f"{bild}.png", _bericht(haus))
        e = fertig[bild]
        return e, {b["kennung"]: b for b in e["bauteile"]}
    return hole


def test_das_volle_bild_vom_24_10_besteht(urteil):
    e, teile = urteil("voll-20261024", "flachdach")
    assert e["bestanden"] is True and e["erfunden"] == []
    for name in ("Dach", "Dach_Attika", "OG_Fenster_Sued", "EG_Fensterband_Sued"):
        assert teile[name]["befund"] == "gefunden", teile[name]


def test_die_vorschau_vom_24_10_faellt_durch_und_nennt_das_fenster(urteil):
    e, teile = urteil("vorschau-20261024", "flachdach")
    assert e["bestanden"] is False
    assert teile["OG_Fenster_Sued"]["befund"] == "fehlt"
    assert ("Fensterteilung", "EG_Fensterband_Sued") in {(f["art"], f["an"]) for f in e["erfunden"]}


def test_das_bild_ohne_vordach_faellt_durch_und_nennt_vordach_und_stuetzen(urteil):
    e, teile = urteil("ohne-vordach-20261030", "satteldach")
    assert e["bestanden"] is False
    for name in ("Eingang_Vordach", "Eingang_Stuetze_West", "Eingang_Stuetze_Ost"):
        assert teile[name]["befund"] == "fehlt", teile[name]
    assert teile["Dach_Satteldach"]["befund"] == "gefunden"


def test_das_schraegdach_auf_dem_flachdach_faellt_durch_und_nennt_das_dach(urteil):
    """LoRA-Versuch 24.12.2026, Fall B: Tiefe 0.954, Kantendeckung 0.382, Fenster 0.951, und doch falsch."""
    e, teile = urteil("schraegdach-20261224", "flachdach")
    dach = teile["Dach"]
    assert e["bestanden"] is False and dach["befund"] == "veraendert"
    assert "Flachdach im Modell" in dach["grund"] and "statt 0°" in dach["grund"]
    neigung = next(z["darueber"]["ist_grad"] for d in e["dach"] for z in d["linien"] if "darueber" in z)
    assert 4.0 < neigung < 12.0


def test_ein_heiles_flachdach_vor_wolken_besteht(urteil):
    """Gegenrichtung: dieselbe Messreihe, das Dach blieb, nur die Wolken dahinter sind neu gemalt.

    Nur die Dachzone stammt aus dem KI-Bild, darunter steht der Grundrender.
    """
    e, teile = urteil("heiles-flachdach-wolken-20261224", "flachdach")
    assert teile["Dach"]["befund"] == "gefunden" and e["bestanden"] is True


def test_das_braune_walmdach_faellt_durch(urteil):
    """Dieselbe Messreihe, Startwert 7; auch hier nur die Dachzone."""
    e, teile = urteil("walmdach-braun-20261224", "flachdach")
    assert e["bestanden"] is False
    assert teile["Dach"]["befund"] == "veraendert" and "darüber eine Kante mit" in teile["Dach"]["grund"]
