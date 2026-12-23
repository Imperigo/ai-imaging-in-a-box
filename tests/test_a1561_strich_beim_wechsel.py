"""A1561 «Kein Strich beim Wechsel»: Zwischen der Antwort auf die Frage und dem Wechsel kommt kein Strich dazu.

**Der Befund (Heim-PC, 23.12.2026):** Nach «Verwerfen und wechseln» nahm die Tafel noch einen Strich an.
Die Frage war zu, gesperrt wurde die Tafel aber erst mit dem Ereignis ``close``, und das schickt der
Browser später, gemessen 9 bis 25 ms. Der Strich ging ohne Frage verloren; beim Wechsel des Bildes
begann er auf dem alten und lief auf dem neuen weiter.

Gefahren in Chromium gegen den echten Server. Die Mauseingaben gehen ohne Pause hinaus, wie an einem
schnellen Rechner: Wer auf jede Antwort wartet, trifft die Lücke nur zufällig.
"""
from __future__ import annotations

import json
import threading

import pytest

from test_a1285_bericht_knopf import _Ablage, _mappe, browser, server_modul  # noqa: F401
from test_a1483_striche import (ABLEGEN, OFFEN, PUNKTE, RUHT, VERWERFEN, WAHL, _bilder, _oeffne,  # noqa: F401
                                _skizzen, _waehle, _zeichne, offen)

ORT = "(() => { const r = document.querySelector('%s').getBoundingClientRect(); return [r.x, r.y, r.width, r.height]; })()"


def _strich(tab, hoehe: float = 0.7) -> list:
    x, y, b, h = tab.werte(ORT % "#tafel")
    orte = [(x + b * f, y + h * hoehe) for f in (0.3, 0.4, 0.5, 0.6)]
    return [("mousePressed", orte[0]), *(("mouseMoved", o) for o in orte[1:]), ("mouseReleased", orte[-1])]


def _klick(tab, knopf: str) -> list:
    x, y, b, h = tab.werte(ORT % knopf)
    return [(art, (x + b / 2, y + h / 2)) for art in ("mouseMoved", "mousePressed", "mouseReleased")]


def _am_stueck(tab, eingaben: list) -> None:
    """Alle Eingaben hinaus, dann erst die Antworten lesen."""
    offene = set()
    for art, (x, y) in eingaben:
        tab.nummer += 1
        offene.add(tab.nummer)
        tab.draht.sende(json.dumps({
            "id": tab.nummer, "method": "Input.dispatchMouseEvent",
            "params": {"type": art, "x": x, "y": y, "button": "left", "buttons": 1,
                       "clickCount": 0 if art == "mouseMoved" else 1}}))
    while offene:
        offene.discard(json.loads(tab.draht.empfange()).get("id"))
    tab.werte("new Promise((f) => setTimeout(f, 100))")


def _halte_auf(server, monkeypatch) -> threading.Event:
    """Die andere Mappe kommt erst, wenn die Probe es sagt."""
    weiter, echt = threading.Event(), server.Flaeche.do_GET

    def warte(anfrage):
        if anfrage.path.startswith("/api/projekt") and "nachsehen" not in anfrage.path:
            assert weiter.wait(40)
        echt(anfrage)
    monkeypatch.setattr(server.Flaeche, "do_GET", warte)
    return weiter


def _da(tab, mappe) -> None:
    tab.warte_auf(f"zielMappe() === {json.dumps(str(mappe))} && {RUHT}", frist=40)


@pytest.mark.parametrize("bremse", [1, 6])
@pytest.mark.parametrize("skalierung", [1, 1.25, 2])
@pytest.mark.parametrize("wohin", ["mappe", "bild"])
def test_ein_strich_gleich_nach_der_antwort(offen, tmp_path, server_modul, monkeypatch,  # noqa: F811
                                            wohin, skalierung, bremse):
    tab, mappe = offen
    tab.rufe("Emulation.setDeviceMetricsOverride", width=1280, height=900, deviceScaleFactor=skalierung, mobile=False)
    tab.rufe("Emulation.setCPUThrottlingRate", rate=bremse)
    andere = _mappe(tmp_path / "b", "Zweite")
    n = _zeichne(tab)
    if wohin == "mappe":
        weiter = _halte_auf(server_modul, monkeypatch)
        _oeffne(tab, andere)
    else:
        neu = _bilder(mappe)[1]
        _waehle(tab, neu)
    tab.warte_auf(OFFEN)
    tab.werte("document.getElementById('tafel').scrollIntoView({block: 'center'})")
    tab.werte("(window.angenommen = 0, document.getElementById('tafel').addEventListener('pointermove', "
              "() => { if (tafel.stift !== null) window.angenommen++; }), 1)")
    _am_stueck(tab, _klick(tab, VERWERFEN) + _strich(tab))
    if wohin == "mappe":
        assert tab.werte(PUNKTE) == n           # nur der alte Strich, bis die andere Mappe da ist
        weiter.set()
        _da(tab, andere)
        assert tab.werte(PUNKTE) == 0
    else:
        # Bis das neue Bild da ist, nimmt die Tafel nichts an. Was sie annimmt, steht danach ganz darauf.
        assert tab.werte(WAHL) == neu
        assert tab.werte(PUNKTE) == (n if tab.werte("window.angenommen") else 0)


@pytest.mark.parametrize("knopf", [VERWERFEN, ABLEGEN])
@pytest.mark.parametrize("wohin", ["mappe", "bild"])
def test_der_wechsel_wartet_nicht_auf_den_browser(offen, tmp_path, server_modul, monkeypatch, wohin, knopf):  # noqa: F811
    """Meldet der Browser das Schliessen der Frage sehr spät, ist trotzdem gleich gewechselt oder gesperrt."""
    tab, mappe = offen
    andere = _mappe(tmp_path / "b", "Zweite")
    _zeichne(tab)
    tab.werte("(addEventListener('close', (e) => e.stopImmediatePropagation(), true), 1)")
    if wohin == "mappe":
        weiter = _halte_auf(server_modul, monkeypatch)
        _oeffne(tab, andere)
    else:
        _waehle(tab, _bilder(mappe)[1])
    tab.warte_auf(OFFEN)
    tab.werte(f"document.querySelector('{knopf}').click()")
    tab.warte_auf(f"!({OFFEN})")
    if wohin == "mappe":
        assert tab.werte("tafel.wechselt") is True
        weiter.set()
        _da(tab, andere)
    assert tab.werte(PUNKTE) == 0 and tab.werte(WAHL) == _bilder(andere if wohin == "mappe" else mappe)[
        0 if wohin == "mappe" else 1]
    assert len(_skizzen(mappe)) == (knopf == ABLEGEN) and not _skizzen(andere)


def test_ein_laufender_strich_geht_nicht_auf_dem_neuen_bild_weiter(offen):
    """Der Stift liegt noch auf der Tafel, während mit der anderen Hand das Bild gewechselt wird."""
    tab, mappe = offen
    tab.werte("document.getElementById('tafel').scrollIntoView({block: 'center'})")
    strich = _strich(tab)
    _am_stueck(tab, strich[:2])
    assert tab.werte(PUNKTE) > 0
    _waehle(tab, _bilder(mappe)[1])
    tab.warte_auf(OFFEN)
    tab.werte(f"document.querySelector('{VERWERFEN}').click()")
    tab.warte_auf(f"!({OFFEN}) && {WAHL} === {json.dumps(_bilder(mappe)[1])}")
    _am_stueck(tab, strich[2:])
    assert tab.werte(PUNKTE) == 0
    assert _zeichne(tab) > 0                    # abgehoben und neu angesetzt, geht es wieder
