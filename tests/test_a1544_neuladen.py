"""«Neuladen gibt nichts frei» (A1544): Was ein Fenster am Rechner von selbst fragt, öffnet keine Mappe.

Nachbarn zählen für ein Gerät nur neben einer Mappe, die am Rechner selbst geöffnet wurde (A1530). Startete ein
Gerät einen Lauf in ``A``, lud ein offenes Fenster am Rechner danach von selbst nach. Der Server hielt das für ein
Öffnen und gab die Mappen neben ``A`` frei. Gefahren mit Chromium gegen den echten ``server.py``.
"""
from __future__ import annotations

import base64
import json
import time

import pytest
import test_a1291_varianten as r
from test_a0851_klick_zum_bild import _Offen, server_modul  # noqa: F401 (Vorrichtung)
from test_a1444_lauf_in_jedem_fenster import eigener_laufstand  # noqa: F401 (Vorrichtung)
from test_a1471_nur_mappen import KENNWORT, UEBER_TAILSCALE, _Dienst, _dienst

from aiimaging import modellladen

browser, werk = r.browser, r.werk
BILDER = "document.querySelectorAll('#bilder .bild').length"


class _Fenster:
    """Der Browser am Rechner: Jede Seite meldet sich mit dem Kennwort an, denn ein Gerät verlangt eines."""

    def __init__(self, browser, wort: str):
        self.browser, self.schliesse_tab = browser, browser.schliesse_tab
        self.kopf = {"Authorization": "Basic " + base64.b64encode(wort.encode()).decode()}

    def neuer_tab(self):
        tab, kennung = self.browser.neuer_tab()
        tab.rufe("Network.enable")
        tab.rufe("Network.setExtraHTTPHeaders", headers=self.kopf)
        return tab, kennung


@pytest.fixture
def lage(browser, server_modul, werk, tmp_path, monkeypatch):  # noqa: F811
    """``(fenster, geraet, A, B, Haus)``: ``A`` und ``B`` liegen nebeneinander, ``Haus`` ist die Mappe vom Start."""
    monkeypatch.setenv(modellladen.MAPPEN_ORDNER_ENV, str(tmp_path / "leer"))
    werk()
    a, b = (r._mappe(tmp_path / "anderswo", name) for name in ("A", "B"))
    haus = r._mappe(tmp_path / "mappen", "Haus")
    with _dienst(server_modul, haus, UEBER_TAILSCALE) as geraet:
        adresse = f"http://127.0.0.1:{geraet.server.server_address[1]}/"
        fenster = _Fenster(browser, f"{server_modul.BENUTZER}:{KENNWORT}")
        yield lambda: _Offen(fenster, adresse), geraet, a, b, haus


def _oeffne(dienst, mappe) -> int:
    return dienst.frage("GET", "/api/projekt", ordner=str(mappe))[0]


def _offen(geraet, mappe) -> bool:
    liste = json.loads(geraet.frage("GET", "/knoten/mappen")[1])["mappen"]
    offen = geraet.frage("GET", "/knoten/mappe", ordner=str(mappe))[0] == 200
    assert offen == (mappe.name in [m["mappe"] for m in liste])
    return offen


def _zuletzt(geraet) -> str:
    """Die Mappe, die ohne Angabe kommt, in der Mac-App und in der Knotenansicht."""
    return json.loads(geraet.frage("GET", "/api/projekt")[1])["ordner"]


def _laufe(geraet, tab, mappe) -> None:
    vorher = tab.werte(BILDER)
    assert geraet.frage("POST", "/api/rechne", {"ordner": str(mappe)})[0] == 200
    tab.warte_auf(f"{BILDER} > {vorher}", 30)      # das Fenster lädt von selbst nach
    tab.warte_auf("!laufUhr && !/lädt/.test(document.getElementById('stand').textContent)", 10)


@pytest.mark.parametrize("gewaehlt", [True, False], ids=["dort-gewaehlt", "dem-geraet-gefolgt"])
def test_nach_dem_lauf_eines_geraets_bleibt_der_nachbar_zu(lage, gewaehlt):
    fenster, geraet, a, b, haus = lage
    rechner = _Dienst(geraet.modul, geraet.server, {})
    if not gewaehlt:
        _oeffne(rechner, a), _oeffne(rechner, haus), _oeffne(geraet, a)
    with fenster() as tab:
        if gewaehlt:
            r._oeffne(tab, a)
            assert _offen(geraet, b)
        assert tab.werte("offenerOrdner") == str(a)
        assert _oeffne(geraet, haus) == 200 and not _offen(geraet, b)
        _laufe(geraet, tab, a)
        assert not _offen(geraet, b)
        assert _zuletzt(geraet) == str(haus)       # und kein Fenster stellt die offene Mappe um
        # Was am Rechner selbst geöffnet wird, zählt wie bisher.
        _oeffne(rechner, haus)
        r._oeffne(tab, a)
        assert _offen(geraet, b) and _zuletzt(geraet) == str(a)


def test_was_ein_fenster_von_selbst_fragt_gibt_nichts_frei(lage):
    """Die Uhren der Seite, das Zurückkommen in den Vordergrund und das Neuladen im Browser."""
    fenster, geraet, a, b, haus = lage
    with fenster() as tab:
        r._oeffne(tab, a)
        assert _oeffne(geraet, haus) == 200 and not _offen(geraet, b)
        tab.werte("""(() => { window.wege = []; const echt = window.fetch;
            window.fetch = (weg, ...o) => { wege.push(String(weg)); return echt(weg, ...o); }; })()""")
        tab.werte("(async () => { letzteFrage = -9999; await nachsehen(); await ladenNachsehen(); await laufNachsehen();"
                  " await fortschrittHolen(); await laden(); window.dispatchEvent(new Event('focus'));"
                  " window.dispatchEvent(new Event('online')); window.dispatchEvent(new Event('pageshow'));"
                  " document.dispatchEvent(new Event('visibilitychange')); })()")
        time.sleep(1)
        wege = tab.werte("wege")
        assert {w.split("?")[0] for w in wege} >= {"/api/projekt", "/api/warteschlange", "/api/fortschritt",
                                                   "/knoten/modell-laden"}, wege
        assert not _offen(geraet, b) and _zuletzt(geraet) == str(haus)
        tab.werte("window.alt = true; location.reload()")
        tab.warte_auf(f"!window.alt && offenerOrdner === {json.dumps(str(haus))}", 10)
        assert not _offen(geraet, b)


def test_der_eigene_lauf_laesst_offen_was_offen_war(lage):
    fenster, geraet, a, b, haus = lage
    with fenster() as tab:
        r._oeffne(tab, a)
        _laufe(_Dienst(geraet.modul, geraet.server, {}), tab, a)
        assert _offen(geraet, b) and _zuletzt(geraet) == str(a)


def test_nachsehen_nennt_dieselbe_mappe_und_merkt_sie_nicht(lage):
    _, geraet, a, b, haus = lage
    rechner = _Dienst(geraet.modul, geraet.server, {})
    code, gesehen = rechner.frage("GET", "/api/projekt", ordner=str(a), nachsehen="1")
    assert code == 200 and json.loads(gesehen)["ordner"] == str(a)
    assert _zuletzt(geraet) == str(haus) and not _offen(geraet, a) and not _offen(geraet, b)
    assert rechner.frage("GET", "/api/projekt", ordner=str(a / "nicht-da"), nachsehen="1")[0] == 404
    assert geraet.frage("GET", "/api/projekt", ordner=str(a), nachsehen="1")[0] == 404
