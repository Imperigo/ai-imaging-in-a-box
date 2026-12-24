"""Eine offene Seite mit altem Kennwort hört auf zu fragen und bittet um die Anmeldung (A1627).

Gefahren gegen den echten ``server.py`` in Chromium: die Web-Seite und die Knotenansicht. Das Anmeldefenster
des Browsers bedient :class:`_Mensch`; ohne Bildschirm meldet Chromium es über das DevTools-Protokoll.
"""
from __future__ import annotations

import json
import threading
import time

import pytest

from test_a0851_klick_zum_bild import _mappe_mit, browser, server_modul  # noqa: F401
from test_a1494_ohne_rueckweg import FELD, _hat, _tippe

ALT, NEU = "altes-kennwort-der-probe", "neues-kennwort-der-probe"
LEISTE = {"": "document.getElementById('abgemeldet')", "knoten/": "document.querySelector('.visbox-abgemeldet')"}


class _Heim:
    """Der echte Server mit Kennwort. Er zählt seine Antworten."""

    def __init__(self, modul, mappe, monkeypatch):
        self.modul, self.mappe, self.antworten = modul, mappe, []
        self._baue(0)
        echt = modul.Flaeche.send_response

        def merke(handler, code, *rest):
            self.antworten.append((code, handler.path.partition("?")[0]))
            return echt(handler, code, *rest)

        monkeypatch.setattr(modul.Flaeche, "send_response", merke)
        self.adresse = f"http://127.0.0.1:{self.server.server_address[1]}/"

    def _baue(self, anschluss):
        self.server = self.modul.baue_server(ordner=str(self.mappe), anschluss=anschluss, kennwort=ALT)
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()

    def kennwort(self, neu):
        self.server.RequestHandlerClass.kennwort = neu
        self.antworten.clear()

    def aus(self):
        self.server.shutdown()
        self.server.server_close()

    def an(self):
        self._baue(int(self.adresse.rpartition(":")[2].strip("/")))
        self.antworten.clear()

    def fragen(self):
        """Ohne das Zeichen im Reiter und nachgeladene Teile der Seite: Die holt der Browser selbst."""
        return [(code, weg) for code, weg in self.antworten if weg != "/favicon.ico" and "/assets/" not in weg]

    def codes(self):
        return [code for code, _ in self.fragen()]


@pytest.fixture
def heim(server_modul, tmp_path, monkeypatch):
    h = _Heim(server_modul, _mappe_mit(tmp_path / "Haus", 1), monkeypatch)
    yield h
    h.aus()


class _Mensch:
    """Sitzt vor dem Fenster und beantwortet das Anmeldefenster, mit ``weiss`` oder mit «Abbrechen»."""

    def __init__(self, modul, tab):
        self.modul, self.weiss, self.gefragt, self.versucht = modul, ALT, 0, set()
        self.draht, self.nummer = tab.draht, 10 ** 6
        echt = tab.draht.empfange

        def empfange():
            while True:
                text = echt()
                ereignis = json.loads(text)
                if ereignis.get("method") == "Fetch.requestPaused":
                    self._sende("Fetch.continueRequest", ereignis["params"]["requestId"])
                elif ereignis.get("method") == "Fetch.authRequired":
                    self._melde_an(ereignis["params"]["requestId"])
                else:
                    return text

        tab.draht.empfange = empfange
        tab.rufe("Fetch.enable", handleAuthRequests=True)

    def _sende(self, methode, kennung, **mehr):
        self.nummer += 1
        self.draht.sende(json.dumps({"id": self.nummer, "method": methode, "params": {"requestId": kennung, **mehr}}))

    def _melde_an(self, kennung):
        self.gefragt += 1
        antwort = {"response": "CancelAuth"}
        if self.weiss and (kennung, self.weiss) not in self.versucht:       # stimmt es nicht, gibt er auf
            self.versucht.add((kennung, self.weiss))
            antwort = {"response": "ProvideCredentials", "username": self.modul.BENUTZER, "password": self.weiss}
        self._sende("Fetch.continueWithAuth", kennung, authChallengeResponse=antwort)


@pytest.fixture
def oeffne(browser, heim):
    offen = []

    def los(weg="", groesse=(1024, 640)):
        tab, kennung = browser.neuer_tab()
        offen.append((tab, kennung))
        tab.fenster(*groesse)
        mensch = _Mensch(heim.modul, tab)
        tab.gehe(heim.adresse + weg)
        tab.warte_auf("/Bild/.test((document.getElementById('stand') || {}).textContent || '')" if weg == ""
                      else f"!!{FELD}", 40)
        tab.werte("(window.dieselbeSeite = true, 1)")
        return tab, mensch

    yield los
    for tab, kennung in offen:
        browser.schliesse_tab(tab, kennung)


def _da(weg):
    return f"(() => {{ const e = {LEISTE[weg]}; return !!e && e.getClientRects().length > 0; }})()"


def _warte(tab, sekunden):
    """Warten und dabei das Anmeldefenster im Blick behalten."""
    ende = time.monotonic() + sekunden
    while time.monotonic() < ende:
        tab.werte("1")
        time.sleep(0.05)


def _fragen(tab, weg):
    """Die Web-Seite fragt von selbst; die Knotenansicht sichert, was sich ändert."""
    if weg:
        for wort in ("Eins", "Zwei", "Drei"):
            _tippe(tab, wort)
            _warte(tab, 1.6)


@pytest.mark.parametrize("weg", ["", "knoten/"], ids=["seite", "knoten"])
def test_nach_zwei_absagen_ist_ruhe_und_der_grund_steht_da(heim, oeffne, weg):
    tab, mensch = oeffne(weg)
    assert not tab.werte(_da(weg))
    heim.kennwort(NEU)
    mensch.weiss = None
    _fragen(tab, weg)
    tab.warte_auf(_da(weg), 12)
    text = tab.werte(f"{LEISTE[weg]}.innerText")
    assert "nimmt das Kennwort dieses Fensters nicht mehr an" in text and "Neu anmelden" in text
    _warte(tab, 1)                                       # was schon unterwegs war
    bisher, gefragt = len(heim.antworten), mensch.gefragt
    codes = heim.codes()[heim.codes().index(401):]       # davor ging noch eine mit dem alten Kennwort durch
    assert set(codes) == {401} and len(codes) <= 4, heim.antworten
    if weg:
        _tippe(tab, "Vier")
    _warte(tab, 7)
    assert len(heim.antworten) == bisher and mensch.gefragt == gefragt, heim.antworten[bisher:]


def test_die_web_seite_laesst_alles_stehen_und_macht_am_selben_ort_weiter(heim, oeffne):
    tab, mensch = oeffne("")
    tab.werte("""(() => { const f = document.getElementById('risshoehe') || document.querySelector('main input');
        window.feld = f; f.value = '1.75'; f.dispatchEvent(new Event('input', {bubbles: true}));
        scrollTo(0, 300); return 1; })()""")
    stelle = tab.werte("scrollY")
    assert stelle > 0
    heim.kennwort(NEU)
    mensch.weiss = None
    tab.warte_auf(_da(""), 12)
    assert tab.werte("[window.feld.isConnected, window.feld.value, scrollY]") == [True, "1.75", stelle]
    mensch.weiss = NEU
    heim.antworten.clear()
    tab.klicke("#neuanmelden")
    tab.warte_auf(f"!{_da('')}", 10)
    assert tab.werte("[window.dieselbeSeite, window.feld.isConnected, window.feld.value, scrollY]") == [
        True, True, "1.75", stelle]
    _warte(tab, 5)
    danach = [a for a in heim.antworten if a[0] == 200]
    assert len(danach) >= 3 and heim.codes()[-1] == 200, "sie fragt wieder"
    assert not tab.werte("document.getElementById('stand').textContent.includes('nicht abfragen')")
    assert tab.werte("document.getElementById('ladesatz').textContent") == ""


def test_die_knotenansicht_sichert_nach_dem_anmelden_was_inzwischen_dazukam(heim, oeffne):
    tab, mensch = oeffne("knoten/")
    _tippe(tab, "Vorher")
    _warte(tab, 2.5)
    assert _hat(heim.mappe, "Vorher")
    heim.kennwort(NEU)
    mensch.weiss = None
    _fragen(tab, "knoten/")
    tab.warte_auf(_da("knoten/"), 12)
    _tippe(tab, "Ungesichert bleibt da")
    _warte(tab, 2)
    assert not _hat(heim.mappe, "Ungesichert")
    mensch.weiss = NEU
    tab.klicke(".visbox-abgemeldet button")
    tab.warte_auf(f"!{_da('knoten/')}", 10)
    _warte(tab, 2)
    assert _hat(heim.mappe, "Ungesichert bleibt da"), "ohne eine weitere Änderung"
    assert tab.werte(f"[window.dieselbeSeite, {FELD}.value]") == [True, "Ungesichert bleibt da"]


@pytest.mark.parametrize("weg", ["", "knoten/"], ids=["seite", "knoten"])
def test_ein_falsches_kennwort_oder_abbrechen_laesst_den_hinweis_stehen(heim, oeffne, weg):
    tab, mensch = oeffne(weg)
    heim.kennwort(NEU)
    mensch.weiss = None
    _fragen(tab, weg)
    tab.warte_auf(_da(weg), 12)
    for versuch in (None, "vertippt"):
        mensch.weiss, vorher = versuch, mensch.gefragt
        tab.klicke("#neuanmelden" if weg == "" else ".visbox-abgemeldet button")
        _warte(tab, 1.5)
        assert mensch.gefragt - vorher == (2 if versuch else 1), "nur die Anmeldung selbst fragt"
        assert tab.werte(_da(weg)) and not tab.werte(f"{LEISTE[weg]}.querySelector('button').disabled")
    mensch.weiss = NEU
    tab.klicke("#neuanmelden" if weg == "" else ".visbox-abgemeldet button")
    tab.warte_auf(f"!{_da(weg)}", 10)


def test_ein_neustart_des_dienstes_ist_keine_absage(heim, oeffne):
    tab, mensch = oeffne("")
    heim.aus()
    _warte(tab, 6)
    assert not tab.werte(_da(""))
    heim.an()
    _warte(tab, 5)
    assert heim.codes().count(200) >= 2 and not tab.werte(_da("")) and mensch.gefragt <= 1


@pytest.mark.parametrize("weg", ["", "knoten/"], ids=["seite", "knoten"])
def test_nur_absagen_hintereinander_zaehlen(heim, oeffne, weg):
    """Eine einzelne Absage sperrt nichts, auch die dritte nicht, wenn dazwischen etwas gelang."""
    tab, mensch = oeffne(weg)
    # Die Seite soll nicht dazwischenfragen: Hier zählt jede Antwort.
    tab.werte("""(() => { for (let i = 1; i < 9999; i++) clearInterval(i);
        window.frage = async () => (await fetch('/api/fortschritt')).status; return 1; })()""")
    _warte(tab, 1)
    for _ in range(3):
        heim.kennwort(NEU)
        mensch.weiss = None
        assert tab.werte("window.frage()") == 401
        heim.kennwort(ALT)
        mensch.weiss = ALT
        assert tab.werte("window.frage()") == 200
    assert not tab.werte(_da(weg))


@pytest.mark.parametrize("weg", ["", "knoten/"], ids=["seite", "knoten"])
def test_ein_fehler_der_weiterleitung_ist_keine_absage(heim, oeffne, monkeypatch, weg):
    """Startet der Dienst neu, antwortet Tailscale Serve für ihn mit 502."""
    tab, mensch = oeffne(weg)
    echt = heim.modul.Flaeche.send_response
    monkeypatch.setattr(heim.modul.Flaeche, "send_response", lambda h, code, *r: echt(h, 502, *r))
    heim.antworten.clear()
    _fragen(tab, weg)
    _warte(tab, 6)
    assert heim.codes().count(502) >= 2 and not tab.werte(_da(weg))
    monkeypatch.setattr(heim.modul.Flaeche, "send_response", echt)
    heim.antworten.clear()
    if weg:
        _tippe(tab, "Danach")
    _warte(tab, 5)
    assert heim.codes() and 401 not in heim.codes(), "sie fragt weiter"


def test_ist_der_heim_pc_beim_anmelden_weg_steht_das_da(heim, oeffne):
    tab, mensch = oeffne("")
    heim.kennwort(NEU)
    mensch.weiss = None
    tab.warte_auf(_da(""), 12)
    heim.aus()
    tab.klicke("#neuanmelden")
    tab.warte_auf("document.getElementById('abgemeldetsatz').textContent.includes('antwortet nicht')", 10)
    heim.an()
    heim.kennwort(NEU)
    mensch.weiss = NEU
    tab.klicke("#neuanmelden")
    tab.warte_auf(f"!{_da('')}", 10)


def test_beide_ansichten_sagen_denselben_satz(server_modul):
    from pathlib import Path
    import re
    wurzel = Path(server_modul.__file__).resolve().parents[1]
    seite = (wurzel / "oberflaeche/seite.html").read_text(encoding="utf-8")
    knoten = (wurzel / "kosmovis/apps/visbox-knoten/src/anmeldung.ts").read_text(encoding="utf-8")
    satz = re.search(r"SATZ_ABGEMELDET =\s*'([^']+)'", knoten)[1]
    teile = re.search(r'SATZ_ABGEMELDET = "([^"]+)" \+\s*"([^"]+)"', seite)
    assert teile[1] + teile[2] == satz
