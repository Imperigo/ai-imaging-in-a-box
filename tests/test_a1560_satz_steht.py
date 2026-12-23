"""A1560 — Nach dem Laden in eine neue Mappe steht da, wo die bisherigen Bilder sind, gleich wie schnell.

Zwei Funde. Auf einem schnellen Rechner stand der Satz vom Öffnen («Modell «haus» aus der Mappe geladen.»,
vier Sekunden) noch über dem neuen. Und kam das Modell der ersten Mappe langsamer als das Laden, legte sie
sich danach über die neue: Der Knoten zeigte wieder «Umbau», der Satz war dort weg.

Gefahren gegen den echten ``server.py`` und die gebaute Knotenansicht; nachgestellt ist nur das Tempo.
"""
from __future__ import annotations

import time

import pytest

from test_a1423_wohin import (DATEI, GEBLIEBEN, _knotenansicht, _waehle_datei, browser,  # noqa: F401
                              haeuser, lage, server_modul)

#: Ein Rechner, auf dem alles schneller ist als die vier Sekunden: Sie dauern hier eine Minute.
SCHNELL = """(() => { const alt = window.setTimeout;
  window.setTimeout = (f, ms, ...r) => alt(f, ms === 4000 ? 60000 : ms, ...r); })();"""

#: Was die Seite vor dem ersten Laden bei WEG holt, kommt erst an, wenn `kommt()` gerufen ist.
LANGSAM = """(() => { const alt = window.fetch; let geladen = false; window.haelt = 0;
  const frei = new Promise((f) => { window.kommt = f; });
  window.fetch = async (weg, o) => { const w = String(weg).split('?')[0], halte = w === 'WEG' && !geladen;
    if (w === './modell-laden' && o && o.method === 'POST') { geladen = true; if (o.body) window.ziel = o.body.get('mappe'); }
    if (halte) window.haelt += 1;
    const antwort = await alt(weg, o); if (halte) await frei; return antwort; }; })();"""

KARTEN = """[...document.querySelectorAll('.k-meldung-karte .k-meldung-text')].map((k) => k.textContent)"""
KNOTEN = """['modell-mappe', 'modell-satz'].map((n) => document.querySelector('[data-testid=' + n + ']'))
  .map((e) => e ? e.title || e.textContent : null)"""


def _lade_in_eine_neue_mappe(tab, tmp_path, haeuser, adresse, vorspann, eroeffnet) -> None:
    """`eroeffnet`: die Lage der Seite, in der die Datei gewählt wird."""
    datei = tmp_path / "neu" / DATEI
    datei.parent.mkdir()
    datei.write_bytes(haeuser[1])
    tab.rufe("Page.enable")
    tab.rufe("Page.addScriptToEvaluateOnNewDocument", source=vorspann)
    tab.gehe(adresse + "knoten/?")          # eine andere Adresse: die Seite lädt mit dem Vorspann neu
    tab.warte_auf(eroeffnet, 30)
    _waehle_datei(tab, datei)
    tab.warte_auf("!!document.querySelector('[data-testid=modell-frage]')", 30)
    tab.klicke("[data-testid=modell-antwort-neue_mappe]")
    tab.warte_auf(f"({KNOTEN})[1]?.includes('Umbau')", 30)


def _pruefe(tab) -> None:
    mappe, satz = tab.werte(KNOTEN)
    assert "«haus»" in (mappe or "") and GEBLIEBEN in (satz or ""), (mappe, satz)
    karten = tab.werte(KARTEN)
    assert len(karten) == 1 and GEBLIEBEN in karten[0], karten


def test_der_satz_vom_oeffnen_steht_nicht_mehr_darueber(browser, lage, haeuser, tmp_path):  # noqa: F811
    adresse, _, _ = lage
    with _knotenansicht(browser, adresse, (1024, 640)) as tab:
        _lade_in_eine_neue_mappe(tab, tmp_path, haeuser, adresse, SCHNELL,
                                 f"({KARTEN}).join().includes('aus der Mappe geladen')")
        _pruefe(tab)


@pytest.mark.parametrize("weg", ["./mappe", "./modell.glb"])
def test_die_erste_mappe_kommt_zu_spaet(browser, lage, haeuser, tmp_path, weg):  # noqa: F811
    adresse, _, _ = lage
    with _knotenansicht(browser, adresse, (1024, 640)) as tab:
        _lade_in_eine_neue_mappe(tab, tmp_path, haeuser, adresse, LANGSAM.replace("WEG", weg),
                                 "window.haelt > 0")
        _pruefe(tab)
        tab.werte("window.kommt()")
        time.sleep(1.5)
        _pruefe(tab)
        # Auch das nächste Laden meint die neue Mappe, nicht die, die zu spät kam.
        tab.werte("window.ziel = null")
        _waehle_datei(tab, tmp_path / "neu" / DATEI)
        tab.warte_auf("window.ziel !== null")
        assert tab.werte("window.ziel") == "haus"
