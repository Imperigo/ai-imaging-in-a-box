"""A1494 «Laden fragt, ohne Rückweg»: Die Frage beim Laden bleibt, der Knopf zurück ist weg. Solange die
Ansicht in eine andere Mappe wechselt, bittet sie, nichts einzutippen, denn der Wechsel sichert die
letzte Sekunde noch nicht (A1511). Startet der Server während eines Ladens neu, steht es da.

Gefahren gegen den echten ``server.py``, die Seite und die Knotenansicht in Chromium.
"""
from __future__ import annotations

import json
import time

import pytest

from test_a0851_klick_zum_bild import _Offen, server_modul  # noqa: F401
from test_a1339_gleicher_name import FENSTER, _knotenansicht, _lade, _ruf, _waehle_datei, browser, haeuser  # noqa: F401
from test_a1423_wohin import DATEI, _abzug, _laden, _mappen, _oeffne, lage  # noqa: F401

#: ``window.brich`` lässt Anfragen ausfallen, ``window.bremse`` verzögert ihre Antwort um 2,5 Sekunden.
NETZ = """(() => { const alt = window.fetch; window.brich = window.brich || (() => false); window.bremse = () => false;
  window.fetch = async (weg, o) => { const w = String(weg && weg.url || weg), wie = (o && o.method) || 'GET';
    if (window.brich(w, wie)) throw new TypeError('Netz weg');
    const antwort = await alt(weg, o);
    if (window.bremse(w, wie)) { window.gebremst = true; await new Promise((r) => setTimeout(r, 2500)); }
    return antwort; }; return 1; })()"""
ZEILE = "((document.querySelector('[data-testid=modell-mappe]') || {}).textContent || '')"
FELD = "document.querySelector('[data-testid=prompt-text]')"


def _tippe(tab, wort: str) -> None:
    tab.werte(f"""(() => {{ const feld = {FELD}; feld.focus();
      Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set.call(feld, '{wort}');
      feld.dispatchEvent(new Event('input', {{bubbles: true}})); feld.blur(); return 1; }})()""")


def _hat(mappe, wort: str) -> bool:
    graph = mappe / "knotengraph.json"
    return graph.exists() and wort in graph.read_text(encoding="utf-8")


@pytest.mark.parametrize("groesse", FENSTER, ids=["1024x640", "1440x900"])
def test_waehrend_des_wechsels_bittet_die_ansicht_nichts_einzutippen(browser, lage, haeuser, tmp_path, groesse):
    adresse, umbau, ort = lage
    datei = tmp_path / "neu" / DATEI
    datei.parent.mkdir()
    datei.write_bytes(haeuser[1])
    karte = "[...document.querySelectorAll('.k-meldung-text')].find((t) => /nichts eintippen/.test(t.textContent))"
    with _knotenansicht(browser, adresse, groesse) as tab:
        tab.warte_auf(f"{ZEILE} !== '' && !!{FELD}", 30)
        time.sleep(2)
        _tippe(tab, "Merksatz")
        time.sleep(2)                    # länger als die Sekunde bis zum Sichern
        tab.werte(NETZ)
        _waehle_datei(tab, datei)
        tab.warte_auf("!!document.querySelector('[data-testid=modell-antwort-neue_mappe]')", 30)
        assert not tab.werte("!!" + karte), "bei der Frage wechselt noch nichts"
        tab.werte("(window.bremse = (weg, wie) => wie === 'GET' && weg.includes('/modell.glb'), 1)")
        tab.klicke("[data-testid=modell-antwort-neue_mappe]")
        tab.warte_auf("window.gebremst && !!" + karte, 30)
        time.sleep(0.6)                  # die Karte ist eingeblendet
        assert tab.werte(f"""(() => {{ const t = {karte}, r = t.getBoundingClientRect();
            return r.top >= 0 && r.left >= 0 && r.bottom <= innerHeight && r.right <= innerWidth
              && parseFloat(getComputedStyle(t).fontSize) >= 12 && t.scrollWidth <= t.clientWidth + 1
              && t.contains(document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2)); }})()""")
        tab.warte_auf(f"{ZEILE}.includes('«haus»')", 30)
        tab.warte_auf("!" + karte, 10)
        tab.warte_auf(f"!!{FELD} && {FELD}.value !== 'Merksatz'", 10)
        assert _hat(umbau, "Merksatz") and not _hat(ort / "haus", "Merksatz")
        # Wer danach tut, was der Satz sagt, arbeitet wieder in der bisherigen Mappe.
        satz = tab.werte("document.querySelector('[data-testid=meldung-info]').innerText")
        assert "«Öffnen» klicken, danach die Knotenansicht neu laden" in satz
        _oeffne(adresse, umbau)
        tab.gehe(tab.werte("location.href"))
        tab.warte_auf(f"{ZEILE}.includes('«Umbau»') && !!{FELD} && {FELD}.value === 'Merksatz'", 30)
        time.sleep(2)
        _tippe(tab, "Zweitsatz")
        time.sleep(3)
    assert _hat(umbau, "Zweitsatz") and not _hat(ort / "haus", "Zweitsatz")


def test_liess_sich_der_graph_nie_lesen_steht_das_beim_wechsel_da(browser, lage, haeuser):
    """Die Ansicht geht auf, während eine Datei geladen wird, und der Graph lässt sich nicht lesen."""
    adresse, umbau, ort = lage
    with _knotenansicht(browser, adresse, (1440, 900)) as tab:
        tab.warte_auf(f"{ZEILE} !== ''", 30)
        tab.rufe("Page.enable")
        tab.rufe("Page.addScriptToEvaluateOnNewDocument", source="""window.brich = (weg) => weg.includes('/graph');
          window.laden = {kennung: 'x', stand: 'laeuft', datei: 'haus.glb', satz: 'wird umgewandelt'};""" + NETZ + """;
          (() => { const alt = window.fetch; window.fetch = (weg, o) => String(weg) === './modell-laden' && !(o && o.method)
            ? Promise.resolve(new Response(JSON.stringify({laden: window.laden}))) : alt(weg, o); })()""")
        tab.gehe(adresse + "knoten/")
        tab.warte_auf("!!document.querySelector('[data-testid=graph-nochmals-laden]')", 30)
        _lade(adresse, haeuser[1], DATEI)
        kennung = _ruf(adresse, "knoten/modell-laden")[1]["rueckfrage"]["kennung"]
        _ruf(adresse, f"knoten/modell-laden?kennung={kennung}&antwort=neue_mappe", b"")
        while _laden(adresse)["stand"] == "laeuft":
            time.sleep(0.1)
        fertig = {**_laden(adresse), "kennung": "x"}
        tab.werte(f"(window.brich = () => false, window.laden = {json.dumps(fertig)}, 1)")
        tab.warte_auf("/Graph der bisherigen Mappe liess sich hier nicht lesen. Er ist unverändert/.test((document.querySelector('[data-testid=meldung-info]') || {}).innerText)", 30)
        tab.warte_auf(f"{ZEILE}.includes('«haus»') && !!{FELD}", 30)
        # Der alte Fehlersatz liegt beim Wechsel oft verdeckt; ist der Stapel weg, muss auch er weg sein.
        tab.warte_auf("!document.querySelector('[data-testid=meldung-stapel-hinweis]')", 15)
        time.sleep(1.5)
        assert not tab.werte("!!document.querySelector('[data-testid=graph-nochmals-laden]')")
    assert _mappen(ort) == ["Umbau", "haus"]


@pytest.mark.parametrize("weg", ["zurueck=falsch", "zurueck={kennung}"])
def test_es_fuehrt_kein_weg_mehr_ueber_zurueck(lage, haeuser, weg):
    adresse, _, ort = lage
    _lade(adresse, haeuser[1], DATEI)
    kennung = _ruf(adresse, "knoten/modell-laden")[1]["rueckfrage"]["kennung"]
    assert _ruf(adresse, f"knoten/modell-laden?kennung={kennung}&antwort=neue_mappe", b"")[0] in (200, 202)
    while _laden(adresse)["stand"] == "laeuft":
        time.sleep(0.1)
    stand = _abzug(ort)
    assert _ruf(adresse, "knoten/modell-laden?" + weg.format(kennung=_laden(adresse)["kennung"]), b"")[0] >= 400
    assert _ruf(adresse, "api/projekt")[1]["ordner"].endswith("haus") and _abzug(ort) == stand


@pytest.mark.parametrize("aussetzer", [True, False])
def test_startet_der_server_waehrend_des_ladens_neu_steht_es_da(browser, lage, aussetzer):
    adresse, _, _ = lage
    with _Offen(browser, adresse, 1024, 640) as tab:
        satz = "document.getElementById('ladesatz').textContent"
        tab.werte("""(() => { const alt = window.fetch; window.laden = {kennung: 'x', stand: 'laeuft', datei: 'g.ifc',
            satz: '120 von 900 Bauteilen fertig'};
          window.fetch = (weg, o) => String(weg).endsWith('/knoten/modell-laden')
            ? Promise.resolve(new Response(JSON.stringify({laden: window.laden}))) : alt(weg, o); return 1; })()""")
        tab.warte_auf(f"{satz}.includes('120 von 900')", 15)
        tab.werte(NETZ)
        if aussetzer:
            tab.werte("(window.brich = (weg) => weg.includes('modell-laden'), 1)")
            tab.warte_auf(f"{satz}.includes('nicht abfragen')", 15)
        tab.werte("(window.laden = null, window.brich = () => false, 1)")
        tab.warte_auf(f"{satz}.includes('Das Laden ist abgebrochen')", 15)
        time.sleep(3)
        assert "neu gestartet" in tab.werte(satz), "beim nächsten Nachsehen ist der Satz weg"


#: Der Server antwortet zum Laden, was in ``window.laden`` steht.
_LADEN = """(() => { const alt = window.fetch; window.laden = {kennung: 'x', stand: 'laeuft', datei: 'g.ifc',
    satz: '120 von 900 Bauteilen fertig'};
  window.fetch = (weg, o) => String(weg).includes('/knoten/modell-laden')
    ? Promise.resolve(new Response(JSON.stringify({laden: window.laden}))) : alt(weg, o); return 1; })()"""


@pytest.mark.parametrize("groesse", FENSTER, ids=["1024x640", "1440x900"])
def test_startet_er_nach_der_eigenen_antwort_neu_steht_es_bei_der_frage(browser, lage, haeuser, groesse):
    adresse, _, _ = lage
    with _Offen(browser, adresse, *groesse) as tab:
        _lade(adresse, haeuser[1], DATEI)
        tab.werte("window.dispatchEvent(new Event('focus'))")
        tab.warte_auf("!document.getElementById('modellfrage').hidden", 15)
        tab.werte(_LADEN)
        tab.klicke("#modellfrage button[data-antwort=neue_mappe]")
        frage = "document.getElementById('modellfrage').innerText"
        tab.warte_auf(frage + ".includes('120 von 900')", 15)
        tab.werte("(window.laden = null, 1)")
        tab.warte_auf(frage + ".includes('Das Laden ist abgebrochen')", 15)
        assert "andere Datei geladen" not in tab.werte(frage)


def test_war_die_seite_verdeckt_behauptet_sie_nicht_das_laden_sei_abgebrochen(browser, lage):
    """Es kann fertig geworden sein, bevor der Server neu startete."""
    adresse, _, _ = lage
    with _Offen(browser, adresse, 1024, 640) as tab:
        satz = "document.getElementById('ladesatz').textContent"
        tab.werte(_LADEN)
        tab.werte("(window.zu = false, Object.defineProperty(document, 'hidden', {get: () => window.zu}), 1)")
        tab.warte_auf(f"{satz}.includes('120 von 900')", 15)
        verdecke = "(window.zu = %s, document.dispatchEvent(new Event('visibilitychange')), 1)"
        tab.werte(verdecke % "true")
        tab.werte("(window.laden = null, 1)")
        tab.werte(verdecke % "false")
        tab.warte_auf(f"{satz}.includes('neu gestartet')", 15)
        assert "abgebrochen" not in tab.werte(satz) and "sieh nach, ob das Modell da ist" in tab.werte(satz)
