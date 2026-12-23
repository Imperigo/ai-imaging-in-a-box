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
import time

import pytest

from test_a1285_bericht_knopf import _Ablage, _mappe, browser, server_modul  # noqa: F401
from test_a1432_knopf_platz import GELADEN
from test_a1483_striche import (ABLEGEN, BLEIBEN, OFFEN, PUNKTE, RUHT, VERWERFEN, WAHL, _bilder, _oeffne,  # noqa: F401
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


# ------------------------------------------------------------------ Runde 2: «Hier bleiben» gilt

@pytest.mark.parametrize("ms", [0, 30, 60, 100])
@pytest.mark.parametrize("wie", ["knopf", "esc"])
@pytest.mark.parametrize("wohin", ["mappe", "bild"])
def test_hier_bleiben_gilt_auch_wenn_das_ablegen_noch_laeuft(offen, tmp_path, server_modul, monkeypatch,  # noqa: F811
                                                             wohin, wie, ms):
    """Gleich nach «Hier bleiben» wird ein weiteres Bild gewählt. Dann erst ist das Ablegen fertig."""
    tab, mappe = offen
    alt, zweites, drittes = _bilder(mappe)
    weiter, echt = threading.Event(), server_modul.Flaeche._skizze

    def langsam(*a):
        assert weiter.wait(20)
        return echt(*a)
    monkeypatch.setattr(server_modul.Flaeche, "_skizze", langsam)
    _zeichne(tab)
    tab.werte("(addEventListener('close', (e) => { if (!e.isTrusted) return; e.stopImmediatePropagation(); const z = e.target;"
              f" setTimeout(() => z.dispatchEvent(new Event('close')), {ms}); }}, true), 1)")
    if wohin == "bild":
        _waehle(tab, zweites)
    else:
        _oeffne(tab, _mappe(tmp_path / "b", "Zweite"))
    tab.warte_auf(OFFEN)
    tab.werte(f"(document.querySelector('{ABLEGEN}').click(), 1)")
    bleiben = (f"document.querySelector('{BLEIBEN}').click()" if wie == "knopf"
               else "document.getElementById('strichfrage').requestClose()")
    # Beides in einem Zug, sonst käme die zweite Wahl erst nach dem späten `close`.
    tab.werte(f"({bleiben}, setTimeout(() => {{ const w = document.getElementById('unterlage'); w.value = {json.dumps(drittes)};"
              " w.dispatchEvent(new Event('change', {bubbles: true})); }, 5), 1)")
    tab.warte_auf(OFFEN)
    time.sleep(0.2)
    weiter.set()
    tab.warte_auf(RUHT)
    time.sleep(0.3)
    assert (tab.werte(OFFEN), tab.werte(WAHL), tab.werte("zielMappe()")) == (True, alt, str(mappe))
    assert [s["ueber"] for s in _skizzen(mappe)] == [alt]


# ------------------------------------------------------------------ Runde 2: alle Wege weg von der Seite

WEGE = {"knotenansicht": "document.getElementById('knoten').click()", "startseite": "location.href = '/?neu=1'",
        "neuladen": "Page.reload", "zurueck": "Page.navigateToHistoryEntry"}
#: Die alte Seite schreibt mit, was auf ihrer Tafel liegt. Gelesen wird es auf der nächsten.
MITSCHRIFT = ("(() => { const auf = () => { localStorage.zuege = tafel.zuege.liste.length;"
              " localStorage.laeuft = tafel.stift !== null; };"
              " window.alteSeite = true; auf(); setInterval(auf, 20); addEventListener('pagehide', auf); return 1; })()")


def _sende(tab, methode: str, **angaben) -> None:
    """Ohne auf die Antwort zu warten: Während die Seite geht, kommt keine."""
    tab.nummer += 1
    tab.draht.sende(json.dumps({"id": tab.nummer, "method": methode, "params": angaben}))


def _gehe_weg(tab, weg: str) -> None:
    if weg == "neuladen":
        _sende(tab, "Page.reload")
    elif weg == "zurueck":
        verlauf = tab.rufe("Page.getNavigationHistory")
        _sende(tab, WEGE[weg], entryId=verlauf["entries"][verlauf["currentIndex"] - 1]["id"])
    else:
        tab.werte(f"(setTimeout(() => {{ {WEGE[weg]}; }}, 5), 1)")
    time.sleep(0.3)


def _antworte_dem(tab, weg: str, gehen: bool) -> None:
    """Beim Weg zur Knotenansicht fragt die Seite, sonst der Browser."""
    if weg == "knotenansicht":
        tab.werte(f"(document.querySelector('{VERWERFEN if gehen else BLEIBEN}').click(), 1)")
    else:
        tab.rufe("Page.handleJavaScriptDialog", accept=gehen)


@pytest.fixture
def unterwegs(offen, server_modul, monkeypatch):  # noqa: F811
    """Die Seite mit einem Vorgänger im Verlauf. Jede nächste Seite kommt erst nach anderthalb Sekunden."""
    tab, _ = offen
    adresse = tab.werte("location.origin")
    for weg in ("/knoten/", "/"):
        tab.gehe(adresse + weg)
        tab.warte_auf("document.readyState === 'complete'")
    tab.warte_auf(GELADEN)
    tab.rufe("Page.enable")
    echt = server_modul.Flaeche.do_GET

    def warte(anfrage):
        if anfrage.path.split("?")[0] in ("/", "/knoten/"):
            time.sleep(1.5)
        try:
            echt(anfrage)
        except OSError:                          # der Browser wartet nicht mehr
            pass
    monkeypatch.setattr(server_modul.Flaeche, "do_GET", warte)
    return tab


@pytest.mark.parametrize("ms", [0, 30, 100])
@pytest.mark.parametrize("striche", [True, False], ids=["mit-strichen", "leer"])
@pytest.mark.parametrize("weg", WEGE)
def test_wer_geht_verliert_keinen_strich_ohne_frage(unterwegs, weg, striche, ms):
    """Die nächste Seite lässt auf sich warten, und auf der alten wird weitergezeichnet."""
    tab = unterwegs
    if striche:
        _zeichne(tab)
    tab.werte("(addEventListener('close', (e) => { if (!e.isTrusted) return; e.stopImmediatePropagation(); const z = e.target;"
              f" setTimeout(() => z.dispatchEvent(new Event('close')), {ms}); }}, true), 1)")
    tab.werte(MITSCHRIFT)
    tab.werte("document.getElementById('tafel').scrollIntoView({block: 'center'})")
    strich, vorher = _strich(tab), tab.werte("tafel.zuege.liste.length")
    _gehe_weg(tab, weg)
    if striche:
        _antworte_dem(tab, weg, True)
    for art, (x, y) in strich:
        _sende(tab, "Input.dispatchMouseEvent", type=art, x=x, y=y, button="left", buttons=1, clickCount=1)
    tab.warte_auf("!window.alteSeite && document.readyState === 'complete'", 10)
    assert tab.werte("[+localStorage.zuege, localStorage.laeuft]") == [vorher, "false"]


@pytest.mark.parametrize("weg", WEGE)
def test_der_aufgesetzte_stift_zeichnet_beim_gehen_nicht_weiter(unterwegs, weg):
    """Aufgesetzt, noch nicht gezogen: Die Tafel ist leer, und es fragt niemand."""
    tab = unterwegs
    tab.werte("document.getElementById('tafel').scrollIntoView({block: 'center'})")
    tab.werte(MITSCHRIFT)
    strich = _strich(tab)
    _am_stueck(tab, strich[:1])
    _gehe_weg(tab, weg)
    for art, (x, y) in strich[1:]:
        _sende(tab, "Input.dispatchMouseEvent", type=art, x=x, y=y, button="left", buttons=1, clickCount=1)
    tab.warte_auf("!window.alteSeite && document.readyState === 'complete'", 10)
    assert tab.werte("[+localStorage.zuege, localStorage.laeuft]") == [0, "false"]


@pytest.mark.parametrize("weg", WEGE)
def test_wer_bleibt_zeichnet_weiter(unterwegs, weg):
    tab = unterwegs
    n = _zeichne(tab)
    _gehe_weg(tab, weg)
    _antworte_dem(tab, weg, False)
    tab.warte_auf("!tafel.verlaesst", 5)
    assert tab.werte(PUNKTE) == n and _zeichne(tab, hoehe=0.7) > n


@pytest.mark.parametrize("zeichnet", [True, False])
def test_kommt_die_knotenansicht_nicht_ist_die_tafel_wieder_frei(unterwegs, server_modul, monkeypatch, zeichnet):  # noqa: F811
    """Der Server lässt warten. Wer weiterzeichnet, bleibt und behält den Strich; sonst kommt die Ansicht noch."""
    tab, weiter = unterwegs, threading.Event()
    echt = server_modul.Flaeche.do_GET
    monkeypatch.setattr(server_modul.Flaeche, "do_GET",
                        lambda a: (a.path.startswith("/knoten/") and weiter.wait(30), echt(a)))
    _zeichne(tab)
    tab.werte("(window.alteSeite = true, verlassenFrist = 700, 1)")
    tab.werte("document.getElementById('tafel').scrollIntoView({block: 'center'})")
    strich = _strich(tab)
    _gehe_weg(tab, "knotenansicht")
    _antworte_dem(tab, "knotenansicht", True)
    time.sleep(1.5)
    if zeichnet:
        for art, (x, y) in strich:
            _sende(tab, "Input.dispatchMouseEvent", type=art, x=x, y=y, button="left", buttons=1, clickCount=1)
        time.sleep(0.5)
    weiter.set()
    time.sleep(3)
    if not zeichnet:
        assert tab.werte("location.pathname") == "/knoten/"
        return
    assert tab.werte("[!!window.alteSeite, tafel.verlaesst, tafel.geht]") == [True, False, False]
    assert "Knotenansicht" in tab.werte("document.getElementById('stand').textContent")
    assert tab.werte(PUNKTE) > 900                # der alte Strich und der neue


@pytest.mark.parametrize("angehalten", [False, True], ids=["haengt", "im-browser-angehalten"])
def test_ein_strich_bricht_das_ablegen_nicht_ab(offen, server_modul, monkeypatch, angehalten):  # noqa: F811
    """Die Knotenansicht kommt nicht. Man legt doch in die Mappe und zeichnet dabei weiter."""
    tab, mappe = offen
    hole, lege, weiter = server_modul.Flaeche.do_GET, server_modul.Flaeche._skizze, threading.Event()
    monkeypatch.setattr(server_modul.Flaeche, "do_GET", lambda a: (a.path.startswith("/knoten/") and weiter.wait(30), hole(a)))

    def langsam(*a):
        antwort = lege(*a)
        time.sleep(1.5)
        return antwort
    monkeypatch.setattr(server_modul.Flaeche, "_skizze", langsam)
    _zeichne(tab)
    tab.werte("(verlassenFrist = 500, document.getElementById('tafel').scrollIntoView({block: 'center'}), 1)")
    strich = _strich(tab)
    # Der Ablauf steckt in der Seite: Solange sie geht, antwortet sie von aussen nicht.
    tab.werte(f"""(() => {{ const um = (ms, f) => setTimeout(f, ms), klick = (s) => document.querySelector(s).click();
        window.saetze = []; setInterval(() => saetze.push(document.getElementById('stand').textContent), 50);
        um(5, () => klick('#knoten')); um(400, () => klick('{VERWERFEN}'));
        if ({json.dumps(angehalten)}) um(700, () => window.stop());
        um(1600, () => klick('#skizzeAblegen')); return 1; }})()""")
    time.sleep(2)
    for art, (x, y) in strich:
        _sende(tab, "Input.dispatchMouseEvent", type=art, x=x, y=y, button="left", buttons=1, clickCount=1)
    time.sleep(2.5)
    weiter.set()
    saetze = tab.werte("[...new Set(saetze)]")
    assert any("Knotenansicht" in s for s in saetze) and not [s for s in saetze if "nicht ablegen" in s], saetze
    assert len(_skizzen(mappe)) == 1 and tab.werte(PUNKTE) > 0      # der neue Strich steht noch da


def test_faellt_das_bild_weg_endet_der_strich(offen):
    """Der Stift ist aufgesetzt und noch nicht gezogen, da nimmt das Neuladen das Bild aus der Mappe."""
    tab, mappe = offen
    tab.werte("document.getElementById('tafel').scrollIntoView({block: 'center'})")
    strich, alt = _strich(tab), tab.werte(WAHL)
    _am_stueck(tab, strich[:1])
    datei = mappe / "projekt.json"
    stand = json.loads(datei.read_text(encoding="utf-8"))
    stand["bilder"] = stand["bilder"][1:]
    datei.write_text(json.dumps(stand), encoding="utf-8")
    tab.werte("laden()")
    tab.warte_auf(f"{WAHL} !== {json.dumps(alt)} && {RUHT}")
    _am_stueck(tab, strich[1:])
    assert tab.werte(PUNKTE) == 0
