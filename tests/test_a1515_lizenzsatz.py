"""A1515 «Bildwerkzeug nennt belegte Lizenz auch hier»: der Lizenzsatz zu SDXL in der Knotenansicht.

**Der Befund (Heim-PC, 23.12.2026):** KosmoOrbit nennt zu «SDXL / Juggernaut» seit A0853 die belegte
Lizenz der Gewichte. Die Visbox nannte noch «CreativeML Open RAIL++-M», die Lizenz des Grundmodells.

Gelesen wird in der ausgelieferten Knotenansicht (``dist/``) in Chromium. SDXL ist am Knoten gesperrt
(A0061), dort steht die Absage. Den Lizenzsatz zeigt der Knoten erst ohne Sperre: Die Probe öffnet
sie in einer Abschrift des gebauten Standes, nie im Stand selbst.
"""
from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

import pytest

from aiimaging import knotenweg
from test_a0851_klick_zum_bild import _Flaeche, browser, server_modul  # noqa: F401
from test_a1361_ohne_bild import tab  # noqa: F401
from test_a1369_urteil_zum_bild import mappe  # noqa: F401

WURZEL = Path(__file__).resolve().parents[1]
LIZENZ_ANGABE = "apps/kosmo-orbit/src/modules/vis/lizenz-angabe.ts"
#: SHA-256 der Datei in KosmoOrbit am Kopf e212a5cc86dd.
ABDRUCK = "189e4e22baeabc8cf7bb9ff0d2257cdfb2c633d76a154968329a3ca51bf0bada"

#: Wortlaut aus KosmoOrbit; der Beleg steht in ``lizenz-angabe.ts`` über dem Satz.
SDXL = ("Lizenz offen: Gewichte JuggernautXL v9 CreativeML Open RAIL-M, nicht hinter bezahlten Diensten "
        "ohne eigene Lizenz; andere Juggernaut-Gewichte ungeklärt; Grundmodell SDXL CreativeML Open RAIL++-M")
HINWEISE = {
    "sdxl": SDXL,
    "z-image-turbo": "Vorgabe · Apache-2.0 · Tiefenkonditionierung am Gerät belegt",
    "flux2-klein": "Apache-2.0",
    "qwen": "Apache-2.0 · KEIN ControlNet — bearbeitet das Bild, statt der Geometrie zu folgen",
    "flux-krea": "NICHT kommerziell — nur im Forschungsprofil bestellbar, sonst weist der Auftrag ab",
    "qwen-image-2.1": "Lizenz offen — nicht für Wettbewerb oder Veröffentlichung · keine Tiefenführung",
}
HINWEIS = "(document.querySelector('[data-testid=\"render-bildwerkzeug-hinweis\"]') || {}).textContent"
WAHL = "document.querySelector('[data-testid=\"render-bildwerkzeug\"]')"
AUFKLAPPEN = "document.querySelector('[data-testid=\"vis-node-render\"] [data-testid=\"node-expand\"]')"


@pytest.fixture
def ohne_sperre(server_modul, tmp_path, monkeypatch):  # noqa: F811
    """Dieselbe Knotenansicht, als wäre jedes Bildwerkzeug am Heim-PC gemessen."""
    bau = tmp_path / "bau"
    shutil.copytree(server_modul.KNOTEN_BAU, bau)
    offen = 0
    for datei in (bau / "assets").glob("*.js"):
        text = datei.read_text(encoding="utf-8")
        offen += text.count('{status:"gesperrt"')
        datei.write_text(text.replace('{status:"gesperrt"', '{status:"belegt"'), encoding="utf-8")
    assert offen == 5, "Die Sperren stehen anders im gebauten Stand; die Probe muss mit."
    monkeypatch.setattr(server_modul, "KNOTEN_BAU", bau)


def _lies(modul, tab, mappe, werkzeug):  # noqa: F811
    """Hinweis und gewählter Eintrag am Render-Knoten mit diesem Bildwerkzeug."""
    knotenweg.schreibe_graph(mappe, [{
        "id": "visgraph_1", "kind": "visgraph", "name": "Bilder", "edges": [],
        "nodes": [{"id": "r", "typ": "render", "x": 0, "y": 0, "params": {"backbone": werkzeug}}]}])
    with _Flaeche(modul, mappe) as adresse:
        tab.gehe(adresse + "knoten/")
        try:
            tab.warte_auf(f"!!{AUFKLAPPEN}", frist=30)
            tab.werte(f"{AUFKLAPPEN}.click()")
            tab.warte_auf(f"!!{HINWEIS}")
            tab.werte(f"{WAHL}.click()")
            eintrag = f"document.querySelector('[data-testid=\"render-bildwerkzeug-popup\"] [data-value={json.dumps(werkzeug)}]')"
            tab.warte_auf(f"!!{eintrag}")
            return json.loads(tab.werte(f"""JSON.stringify({{
                hinweis: {HINWEIS}, gewaehlt: {WAHL}.dataset.value,
                name: {eintrag}.textContent.trim(), zu: {eintrag}.disabled}})"""))
        finally:
            tab.gehe("about:blank")


@pytest.mark.parametrize("werkzeug", HINWEISE)
def test_der_knoten_nennt_die_lizenz(server_modul, ohne_sperre, mappe, tab, werkzeug):  # noqa: F811
    """SDXL mit dem belegten Satz, Wort für Wort; die fünf anderen wie bisher."""
    gelesen = _lies(server_modul, tab, mappe, werkzeug)
    assert gelesen["gewaehlt"] == werkzeug and not gelesen["zu"]
    assert gelesen["hinweis"] == f"Bildwerkzeug: {HINWEISE[werkzeug]}"


def test_die_sperre_bleibt(server_modul, mappe, tab):  # noqa: F811
    """Im ausgelieferten Stand bleibt SDXL gesperrt, und am Knoten steht warum."""
    gelesen = _lies(server_modul, tab, mappe, "sdxl")
    assert gelesen["zu"] and gelesen["name"] == "SDXL / Juggernaut — gesperrt bis Messung"
    assert "ob es vom Grundbild ausgeht, ist noch nicht gemessen" in gelesen["hinweis"]
    assert "RAIL" not in gelesen["hinweis"]


def test_die_kopie_ist_die_datei_aus_kosmoorbit():
    """Byte für Byte, und so steht sie auch in der Herkunft."""
    datei = WURZEL / "kosmovis" / LIZENZ_ANGABE
    herkunft = json.loads((WURZEL / "kosmovis" / "HERKUNFT.json").read_text(encoding="utf-8"))
    assert hashlib.sha256(datei.read_bytes()).hexdigest() == ABDRUCK
    assert herkunft["woertlich"][LIZENZ_ANGABE] == ABDRUCK and LIZENZ_ANGABE not in herkunft["geaendert"]
