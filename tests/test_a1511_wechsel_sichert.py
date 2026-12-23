"""A1511 «Wechsel sichert zuerst»: Was getippt wird, während ein Modell lädt, steht danach in der Mappe,
in der es getippt wurde, auch wenn diese anderswo liegt oder eine zweite gleich heisst. Kommt die neue
Mappe nicht an, ändert sich nichts.

Gefahren gegen den echten ``server.py`` und die Knotenansicht in Chromium.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import time
import urllib.parse

import pytest

from test_a0851_klick_zum_bild import server_modul  # noqa: F401
from test_a1339_gleicher_name import (_Flaeche, _knotenansicht, _lade, _ruf, _waehle_datei,  # noqa: F401
                                      browser, haeuser)
from test_a1423_wohin import DATEI, _laden, _oeffne, lage  # noqa: F401
from test_a1494_ohne_rueckweg import FELD, NETZ, ZEILE, _hat

GROESSE = (1440, 900)


def _schreibe(tab, wort: str) -> None:
    """Tippen und im Feld bleiben: Der Text ist noch nirgends übernommen."""
    tab.werte(f"""(() => {{ const feld = {FELD}; feld.focus();
      Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set.call(feld, '{wort}');
      feld.dispatchEvent(new Event('input', {{bubbles: true}})); return 1; }})()""")


def _tippe(tab, wort: str) -> None:
    _schreibe(tab, wort)
    tab.werte(f"({FELD}.blur(), 1)")


def _datei(tmp_path, inhalt: bytes):
    datei = tmp_path / "neu" / DATEI
    datei.parent.mkdir(exist_ok=True)
    datei.write_bytes(inhalt)
    return datei


def _bereit(tab) -> None:
    tab.warte_auf(f"{ZEILE} !== '' && !!{FELD}", 30)
    time.sleep(2)


def _neue_mappe_waehlen(tab, datei) -> None:
    _waehle_datei(tab, datei)
    tab.warte_auf("!!document.querySelector('[data-testid=modell-antwort-neue_mappe]')", 30)
    tab.klicke("[data-testid=modell-antwort-neue_mappe]")


def _tippen_waehrend_des_wechsels(browser, adresse, datei, alt, neu) -> None:
    with _knotenansicht(browser, adresse, GROESSE) as tab:
        _bereit(tab)
        tab.werte(NETZ)
        tab.werte("(window.bremse = (weg, wie) => wie === 'GET' && weg.includes('/modell.glb'), 1)")
        _tippe(tab, "Davor")                     # weniger als die Sekunde bis zum Sichern
        _neue_mappe_waehlen(tab, datei)
        tab.warte_auf("window.gebremst", 30)     # die neue Mappe wird geholt, die alte steht noch
        _schreibe(tab, "Davor Waehrend")         # und bleibt im Feld
        tab.warte_auf(f"{ZEILE}.includes('«haus»')", 30)
        tab.warte_auf(f"!!{FELD} && !{FELD}.value.includes('Waehrend')", 10)
        assert _hat(alt, "Davor Waehrend") and not _hat(neu, "Waehrend")
        _tippe(tab, "Nachher")
        time.sleep(3)
    assert _hat(neu, "Nachher") and not _hat(alt, "Nachher") and _hat(alt, "Davor Waehrend")


# ---------------------------------------------------------------------------- Satz 1 und 2


def test_getipptes_bleibt_in_der_mappe_in_der_es_getippt_wurde(browser, lage, haeuser, tmp_path):
    adresse, umbau, ort = lage
    _tippen_waehrend_des_wechsels(browser, adresse, _datei(tmp_path, haeuser[1]), umbau, ort / "haus")


def test_auch_wenn_die_mappe_in_einem_anderen_ordner_liegt(browser, lage, haeuser, tmp_path):
    adresse, umbau, ort = lage
    anderswo = tmp_path / "anderswo" / "Umbau"
    anderswo.parent.mkdir()
    shutil.move(str(umbau), str(anderswo))
    _oeffne(adresse, anderswo)
    _tippen_waehrend_des_wechsels(browser, adresse, _datei(tmp_path, haeuser[1]), anderswo, ort / "haus")


def test_auch_wenn_zwei_mappen_gleich_heissen(browser, lage, haeuser, tmp_path):
    adresse, umbau, ort = lage
    zweite = tmp_path / "anderswo" / "Umbau"
    zweite.parent.mkdir()
    shutil.copytree(umbau, zweite)
    _oeffne(adresse, zweite)
    _tippen_waehrend_des_wechsels(browser, adresse, _datei(tmp_path, haeuser[1]), zweite, ort / "haus")
    assert not _hat(umbau, "Davor")


def test_der_server_sichert_am_platz_und_raet_nach_dem_neustart_nicht(server_modul, lage, tmp_path):
    adresse, umbau, ort = lage
    zweite = tmp_path / "anderswo" / "Umbau"
    zweite.parent.mkdir()
    shutil.copytree(umbau, zweite)
    _oeffne(adresse, zweite)
    sicht = _ruf(adresse, "knoten/graph")[1]
    assert sicht["mappe"] == "Umbau" and sicht["platz"] and str(tmp_path) not in json.dumps(sicht)
    _oeffne(adresse, umbau)                      # ein anderes Gerät öffnet die gleichnamige
    rumpf = json.dumps({"graphen": [{"id": "visgraph_1", "kind": "visgraph", "name": "Amort",
                                     "nodes": [], "edges": []}]}).encode()
    koepfe = {"Content-Type": "application/json"}
    code, d = _ruf(adresse, f"knoten/graph?mappe=Umbau&platz={sicht['platz']}", rumpf, koepfe)
    assert code == 200, d
    stand = d["stand"]
    assert _hat(zweite, "Amort") and not _hat(umbau, "Amort")
    # Nach einem Neustart: Die Mappe unter den bekannten findet er wieder, sonst sichert er nichts.
    server_modul.Flaeche.plaetze.clear()
    code, d = _ruf(adresse, f"knoten/graph?mappe=Umbau&platz={sicht['platz']}", rumpf, koepfe)
    assert code == 409 and "neu gestartet" in d["fehler"], d
    assert not _hat(umbau, "Amort")
    _oeffne(adresse, zweite)
    code, d = _ruf(adresse, f"knoten/graph?mappe=Umbau&platz={sicht['platz']}&stand={stand}", rumpf, koepfe)
    assert code == 200, d


def _graph(name: str) -> bytes:
    return json.dumps({"graphen": [{"id": "visgraph_1", "kind": "visgraph", "name": name,
                                    "nodes": [], "edges": []}]}).encode()


_JSON = {"Content-Type": "application/json"}


def _inhalt(ordner) -> list[str]:
    return sorted(d.name for d in ordner.iterdir())


@pytest.mark.parametrize("ueber_verweis", [False, True], ids=["ordner", "verweis"])
def test_in_einen_ordner_ohne_mappe_wird_nie_geschrieben(server_modul, lage, tmp_path, ueber_verweis):
    adresse, umbau, ort = lage
    fremd = tmp_path / "Dokumente"
    fremd.mkdir()
    (fremd / "brief.txt").write_text("Guten Tag", encoding="utf-8")
    genannt = fremd
    if ueber_verweis:
        genannt = tmp_path / "verweis"
        genannt.symlink_to(fremd, target_is_directory=True)
    sicht = _ruf(adresse, "knoten/graph?ordner=" + urllib.parse.quote(str(genannt)))[1]
    assert "platz" not in sicht, sicht
    # Auch ein selbst gerechnetes Kennzeichen führt nicht hinein.
    platz = hashlib.sha256(str(fremd.resolve()).encode()).hexdigest()[:16]
    code, d = _ruf(adresse, f"knoten/graph?mappe=Dokumente&platz={platz}", _graph("Fremd"), _JSON)
    assert code in (404, 409), d
    assert _inhalt(fremd) == ["brief.txt"]


def test_wird_aus_der_mappe_ein_verweis_wird_nicht_hindurch_geschrieben(server_modul, lage, tmp_path):
    adresse, umbau, ort = lage
    platz = _ruf(adresse, "knoten/graph")[1]["platz"]
    anderswo = tmp_path / "Dokumente"
    umbau.rename(anderswo)
    umbau.symlink_to(anderswo, target_is_directory=True)
    vorher = _inhalt(anderswo)
    code, d = _ruf(adresse, f"knoten/graph?mappe=Umbau&platz={platz}", _graph("Fremd"), _JSON)
    assert code == 404, d
    assert _inhalt(anderswo) == vorher


@pytest.mark.parametrize("schon_gesichert", [False, True], ids=["noch-nie", "schon-gesichert"])
def test_eine_umbenannte_mappe_sagt_den_wahren_grund(server_modul, lage, schon_gesichert):
    adresse, umbau, ort = lage
    sicht = _ruf(adresse, "knoten/graph")[1]
    weg = f"knoten/graph?mappe=Umbau&platz={sicht['platz']}"
    if schon_gesichert:
        code, d = _ruf(adresse, weg, _graph("Eins"), _JSON)
        assert code == 200, d
        weg += f"&stand={d['stand']}"
    umbau.rename(ort / "Anbau")
    code, d = _ruf(adresse, weg, _graph("Zwei"), _JSON)
    assert code == 404, (code, d)
    assert "Eine Mappe «Umbau» gibt es auf diesem Heim-PC nicht." in d["fehler"]
    assert "neu laden" not in d["fehler"].lower() and not umbau.exists()


def test_faellt_beim_laden_einer_neuen_fassung_das_netz_aus_ist_das_modell_noch_das_alte(browser, lage, haeuser,
                                                                                         tmp_path):
    adresse, umbau, ort = lage
    datei = tmp_path / "neu" / "Umbau.glb"
    datei.parent.mkdir()
    datei.write_bytes(haeuser[1])
    with _knotenansicht(browser, adresse, GROESSE) as tab:
        _bereit(tab)
        tab.werte(NETZ)
        tab.werte("(window.brich = (w) => w.includes('/modell.glb'), 1)")
        _waehle_datei(tab, datei)
        tab.warte_auf("!!document.querySelector('[data-testid=modell-antwort-vorhandene]') || "
                      "!!document.querySelector('[data-testid=modell-antwort-neue_fassung]')", 30)
        tab.klicke("[data-testid=modell-antwort-vorhandene]" if tab.werte(
            "!!document.querySelector('[data-testid=modell-antwort-vorhandene]')")
            else "[data-testid=modell-antwort-neue_fassung]")
        satz = "[...document.querySelectorAll('.k-meldung-text')].map((t) => t.textContent).join(' ')"
        tab.warte_auf(f"{satz}.includes('noch das alte Modell')", 30)
        assert "Für die neue" not in tab.werte(satz)


# ---------------------------------------------------------------------------- Satz 3


def test_ohne_mappe_kommt_der_prompt_in_die_neue_mit(browser, server_modul, haeuser, tmp_path):
    ort = tmp_path / "mappen"
    ort.mkdir()
    with _Flaeche(server_modul, ort / "Start") as adresse:
        with _knotenansicht(browser, adresse, GROESSE) as tab:
            tab.warte_auf(f"!!{FELD}", 30)
            _tippe(tab, "Ersterprompt")
            _waehle_datei(tab, _datei(tmp_path, haeuser[0]))
            tab.warte_auf(f"{ZEILE}.includes('«haus»')", 30)
            time.sleep(3)
            assert tab.werte(f"{FELD}.value") == "Ersterprompt"
    assert _hat(ort / "haus", "Ersterprompt")


def test_laesst_sich_nicht_sichern_wird_nicht_gewechselt(browser, lage, haeuser, tmp_path):
    adresse, umbau, ort = lage
    with _knotenansicht(browser, adresse, GROESSE) as tab:
        _bereit(tab)
        tab.werte(NETZ)
        tab.werte("(window.brich = (w, wie) => wie === 'POST' && w.includes('/graph'), 1)")
        _tippe(tab, "Merksatz")
        _neue_mappe_waehlen(tab, _datei(tmp_path, haeuser[1]))
        satz = "[...document.querySelectorAll('.k-meldung-text')].map((t) => t.textContent).join(' ')"
        tab.warte_auf(f"{satz}.includes('Hier bleibt «Umbau» offen')", 30)
        assert "nicht gesichert. Der Heim-PC antwortet nicht." in tab.werte(satz)
        assert tab.werte(f"{FELD}.value") == "Merksatz"
    assert not _hat(ort / "haus", "Merksatz")


# ---------------------------------------------------------------------------- Satz 4 und H2, H5


def _bleibt_umbau(tab, umbau, ort, grund: str) -> None:
    satz = "[...document.querySelectorAll('.k-meldung-text')].map((t) => t.textContent).join(' ')"
    tab.warte_auf(f"{satz}.includes('Hier bleibt «Umbau» offen')", 30)
    assert grund in tab.werte(satz)
    noch = "((document.querySelector('[data-testid=modell-noch]') || {}).textContent || '')"
    assert "«Umbau»" in tab.werte(noch), "Name und Modell gehören weiter zu Umbau"
    assert tab.werte(f"{FELD}.value") == "Merksatz"
    _tippe(tab, "Danach")
    time.sleep(3)
    assert _hat(umbau, "Danach") and not _hat(ort / "haus", "Danach")
    # Neu geladen bleibt es dieselbe Mappe mit ihrem Graph, obwohl am Heim-PC schon die neue offen ist.
    tab.gehe(tab.werte("location.href"))
    tab.warte_auf(f"!!{FELD} && {FELD}.value === 'Danach'", 30)
    tab.warte_auf(f"{ZEILE}.includes('«Umbau»')", 30)


@pytest.mark.parametrize("weg", ["/mappe", "/modell.glb", "/graph"])
def test_faellt_der_heim_pc_mitten_im_wechsel_aus_aendert_sich_nichts(browser, lage, haeuser, tmp_path, weg):
    adresse, umbau, ort = lage
    with _knotenansicht(browser, adresse, GROESSE) as tab:
        _bereit(tab)
        _tippe(tab, "Merksatz")
        time.sleep(2)
        tab.werte(NETZ)
        tab.werte(f"(window.brich = (w, wie) => wie === 'GET' && w.includes('{weg}') && !w.includes('modell-laden'), 1)")
        _neue_mappe_waehlen(tab, _datei(tmp_path, haeuser[1]))
        _bleibt_umbau(tab, umbau, ort, "Der Heim-PC antwortet nicht.")


def test_antwortet_er_nicht_mehr_steht_nach_hoechstens_25_sekunden_ein_satz(browser, lage, haeuser, tmp_path):
    adresse, umbau, ort = lage
    with _knotenansicht(browser, adresse, GROESSE) as tab:
        _bereit(tab)
        _tippe(tab, "Merksatz")
        time.sleep(2)
        tab.werte("""(() => { const alt = window.fetch; window.fetch = (w, o) => String(w).includes('/modell.glb')
            ? new Promise((_, wirf) => { window.haengt = Date.now();
                o && o.signal && o.signal.addEventListener('abort', () => wirf(o.signal.reason)); })
            : alt(w, o); return 1; })()""")
        _neue_mappe_waehlen(tab, _datei(tmp_path, haeuser[1]))
        tab.warte_auf("!!window.haengt", 30)
        tab.warte_auf("[...document.querySelectorAll('.k-meldung-text')].some((t) => t.textContent.includes('Hier bleibt'))", 30)
        assert tab.werte("Date.now() - window.haengt") < 29000
        _bleibt_umbau(tab, umbau, ort, "Der Heim-PC antwortet nicht.")


def test_ein_kaputter_graph_der_neuen_mappe_nimmt_den_bisherigen_nicht_mit(browser, lage, haeuser):
    adresse, umbau, ort = lage
    # «haus» gibt es schon, mit einem Knoten, der keiner ist (H2).
    frage = _lade(adresse, haeuser[1], DATEI)["frage_mappe"]
    _ruf(adresse, f"knoten/modell-laden?kennung={frage}&antwort=neue_mappe", b"")
    while _laden(adresse)["stand"] == "laeuft":
        time.sleep(0.1)
    (ort / "haus" / "knotengraph.json").write_text(json.dumps(
        {"graphen": [{"id": "visgraph_kaputt", "kind": "visgraph", "name": "K", "nodes": [None], "edges": []}]}),
        encoding="utf-8")
    _oeffne(adresse, umbau)
    with _knotenansicht(browser, adresse, GROESSE) as tab:
        _bereit(tab)
        _tippe(tab, "Merksatz")
        time.sleep(2)
        _waehle_datei(tab, _datei(ort.parent, haeuser[1]))
        tab.warte_auf("!!document.querySelector('[data-testid=modell-antwort-vorhandene]')", 30)
        tab.klicke("[data-testid=modell-antwort-vorhandene]")
        _bleibt_umbau(tab, umbau, ort, "Graph der neuen Mappe lässt sich nicht lesen")
