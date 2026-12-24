"""A1675 «Lots Stand stimmt nach Mappenwechsel»: War die Knotenansicht beim Schritt zu, steht «Nichts geändert».

Gefragt wird der echte ``server.py``, die Sätze kommen aus dem Quelltext der Mac-App. Den Wechsel zwischen zwei Mappen
am Heim-PC prüft ``LotStandTests.testZweiMappenAmHeimPC``; hier steht nur, dass die ``Kizentrale`` ihn auch meldet, denn
sie lässt sich ausserhalb des Mac nicht übersetzen.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from test_a0851_klick_zum_bild import server_modul  # noqa: F401 (Vorrichtung)
from test_a1632_lot_stand import COOP, KARTE, _liegt, _schritt
from test_a1647_leerstelle import frage  # noqa: F401 (Vorrichtung)

WURZEL = Path(__file__).resolve().parents[1] / "ipad"
UNKLAR, NICHTS = "Stand unklar, bitte im Graphen nachsehen", "Nichts geändert"


def _satz_der_app(name: str) -> str:
    """Ein Satz aus ``Kibruecke``, zusammengesetzt wie in Swift."""
    kern = WURZEL / "Visbox.swiftpm/Kern"
    ausdruck = re.search(rf'static let {name} = ((?:"[^"\n]*"\s*\+?\s*)+)', (kern / "Kibedienung.swift").read_text("utf-8"))[1]
    marke = re.search(r'public static let name = "([^"]+)"', (kern / "Marke.swift").read_text("utf-8"))[1]
    return "".join(re.findall(r'"([^"\n]*)"', ausdruck)).replace(r"\(Marke.name)", marke)


ZU, UNLESBAR = _satz_der_app("nichtOffen"), _satz_der_app("unlesbar")


@pytest.mark.parametrize("davor, danach, zeile", [
    ([], [], NICHTS),
    ([], [_liegt(1)], KARTE),
    ([_schritt(f"{COOP}: Knoten gesetzt")], [], "Angewendet: Knoten gesetzt"),
    ([_schritt("etwas Neues")], [], UNKLAR),
], ids=["allein", "danach eine Karte", "davor angewendet", "davor etwas Unklares"])
def test_ist_die_knotenansicht_zu_ist_nichts_geaendert(frage, davor, danach, zeile):  # noqa: F811
    assert "nicht offen" in ZU and "nichts wurde ausgeführt" in ZU
    assert frage(*davor, _schritt(ZU), *danach)["stand"]["satz"] == zeile


@pytest.mark.parametrize("ergebnis", [
    # Der Aufruf kam an, und niemand weiss, was er tat.
    UNLESBAR,
    ZU.split(" — ")[0] + ".",
    ZU.replace("nichts wurde ausgeführt", "vielleicht wurde etwas ausgeführt"),
    f"Gesetzt. {ZU}",
], ids=["unlesbar", "ohne Folge", "Folge unbekannt", "nicht am Anfang"])
def test_ist_der_ausgang_unbekannt_bleibt_der_stand_unklar(frage, ergebnis):  # noqa: F811
    assert frage(_schritt(ergebnis))["stand"]["satz"] == UNKLAR


def test_die_mac_app_meldet_was_die_seite_abweist():
    quelle = (WURZEL / "VisboxMac/Sources/VisboxMac/Claude/Kizentrale.swift").read_text("utf-8")
    zurueck = quelle[quelle.index("func gibKartenZurueck()"):quelle.index("func sendeAnClaude")]
    assert re.search(r"let unpassend = ablage\.nimmWiedergabe\(antwort\)\n\s+stand\.passtNicht\(unpassend\)\n", zurueck)
