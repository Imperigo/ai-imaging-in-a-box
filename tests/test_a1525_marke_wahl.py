"""A1525 «Marke steht schon bei der Wahl»: «Lizenz offen» an der Auswahl «Bildwerkzeug».

**Der Befund (Bau A1515, 23.12.2026):** KosmoOrbit trägt die Marke seit A0501 schon an der Auswahl,
die Visbox nur am fertigen Bild. Heute fällt das nicht auf, weil SDXL gesperrt ist (A0061).

Gelesen wird in der ausgelieferten Knotenansicht (``dist/``) in Chromium. Ein gesperrtes Werkzeug ist
nicht wählbar und bleibt darum wie bisher; die Marke steht, sobald es wählbar ist. Für den offenen Fall
hebt die Probe die Sperren in einer Abschrift des gebauten Standes auf, nie im Stand selbst.
"""
from __future__ import annotations

import json
import shutil

import pytest

from aiimaging import knotenweg
from test_a0851_klick_zum_bild import _Flaeche, browser, server_modul  # noqa: F401
from test_a1361_ohne_bild import mappe, tab  # noqa: F401

#: Die Auswahl, wie KosmoOrbit sie ohne Sperren zeigt (A0501), Wort für Wort.
OFFEN = {
    "": "Z-Image Turbo — Vorgabe",
    "z-image-turbo": "Z-Image Turbo",
    "sdxl": "⚠ SDXL / Juggernaut: Lizenz offen",
    "flux2-klein": "FLUX.2 [klein]",
    "qwen": "Qwen-Image-Edit",
    "flux-krea": "⚠ FLUX.1-Krea-dev: Lizenz offen",
    "qwen-image-2.1": "⚠ Qwen-Image 2.1: Lizenz offen",
}
#: Der ausgelieferte Stand, wie er vor A1525 war: an der Fläche ändert sich nichts.
AUSGELIEFERT = {
    "": "Z-Image Turbo — Vorgabe",
    "z-image-turbo": "Z-Image Turbo",
    "sdxl": "SDXL / Juggernaut — gesperrt bis Messung",
    "flux2-klein": "FLUX.2 [klein] — gesperrt bis Messung",
    "qwen": "Qwen-Image-Edit — gesperrt bis Messung",
    "flux-krea": "FLUX.1-Krea-dev — gesperrt bis Messung",
    "qwen-image-2.1": "Qwen-Image 2.1 — gesperrt bis Messung",
}
WAHL = "document.querySelector('[data-testid=\"render-bildwerkzeug\"]')"
AUFKLAPPEN = "document.querySelector('[data-testid=\"vis-node-render\"] [data-testid=\"node-expand\"]')"
EINTRAEGE = "document.querySelectorAll('[data-testid=\"render-bildwerkzeug-popup\"] [data-value]')"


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


def _auswahl(modul, tab, mappe, werkzeug="sdxl"):  # noqa: F811
    """Der zugeklappte Wähler und alle Einträge: Wert -> (Text, gesperrt)."""
    knotenweg.schreibe_graph(mappe, [{
        "id": "visgraph_1", "kind": "visgraph", "name": "Bilder", "edges": [],
        "nodes": [{"id": "r", "typ": "render", "x": 0, "y": 0, "params": {"backbone": werkzeug}}]}])
    with _Flaeche(modul, mappe) as adresse:
        tab.gehe(adresse + "knoten/")
        try:
            tab.warte_auf(f"!!{AUFKLAPPEN}", frist=30)
            tab.werte(f"{AUFKLAPPEN}.click()")
            tab.warte_auf(f"!!{WAHL}")
            zu = tab.werte(f"{WAHL}.textContent").strip()
            tab.werte(f"{WAHL}.click()")
            tab.warte_auf(f"{EINTRAEGE}.length === 7")
            eintraege = json.loads(tab.werte(
                f"JSON.stringify([...{EINTRAEGE}].map(e => [e.dataset.value, e.textContent.trim(), !!e.disabled]))"))
            return zu, {wert: (text, gesperrt) for wert, text, gesperrt in eintraege}
        finally:
            tab.gehe("about:blank")


def test_ohne_sperre_steht_die_marke_an_der_auswahl(server_modul, ohne_sperre, mappe, tab):  # noqa: F811
    """Satz 1: wie in KosmoOrbit, am Eintrag und am zugeklappten Wähler."""
    zu, eintraege = _auswahl(server_modul, tab, mappe)
    assert {wert: text for wert, (text, _) in eintraege.items()} == OFFEN
    assert not any(gesperrt for _, gesperrt in eintraege.values())
    assert zu.startswith(OFFEN["sdxl"])


def test_heute_aendert_sich_an_der_flaeche_nichts(server_modul, mappe, tab):  # noqa: F811
    """Satz 3: jeder Eintrag des ausgelieferten Standes Wort für Wort wie bisher."""
    _, eintraege = _auswahl(server_modul, tab, mappe, "z-image-turbo")
    assert {wert: text for wert, (text, _) in eintraege.items()} == AUSGELIEFERT


def test_ist_sdxl_waehlbar_steht_die_marke(server_modul, mappe, tab):  # noqa: F811
    """Satz 2: der Wächter am ausgelieferten Stand. Fällt die Sperre, muss die Marke stehen."""
    _, eintraege = _auswahl(server_modul, tab, mappe)
    text, gesperrt = eintraege["sdxl"]
    assert gesperrt or text == OFFEN["sdxl"], f"SDXL ist wählbar, ohne Marke: {text!r}"
