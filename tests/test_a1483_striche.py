"""A1483: Kein Strich verschwindet, ohne dass die Visbox vorher fragt.

Wer über ein Bild skizzierte und dann ein anderes wählte, verlor seine Striche ohne Warnung.
Gefahren in Chromium gegen den echten Server, mit echten Maus-, Finger- und Tasteneingaben.
"""
from __future__ import annotations

import json
import threading
import time
import urllib.parse
from pathlib import Path

import pytest

from test_a1285_bericht_knopf import (_Ablage, _Flaeche, _mappe, _Offen,  # noqa: F401
                                      browser, server_modul)
from test_a1432_knopf_platz import GELADEN

OFFEN = "!!document.querySelector('#strichfrage[open]')"
ABLEGEN, VERWERFEN, BLEIBEN = "#frageAblegen", "#frageVerwerfen", "#frageBleiben"
#: Wie viele Punkte der Tafel gezeichnet sind; das zählt die Leinwand, nicht den Merker der Seite.
PUNKTE = """(() => { const t = document.getElementById('tafel');
  if (!t.width) return 0;
  const p = t.getContext('2d').getImageData(0, 0, t.width, t.height).data;
  let n = 0; for (let i = 3; i < p.length; i += 4) if (p[i]) n++; return n; })()"""
WAHL = "document.getElementById('unterlage').value"
STAND = "document.getElementById('stand').textContent"
RUHT = f"!/lädt|legt ab/.test({STAND})"


# ================================================================================ Handgriffe

def _bilder(mappe: Path) -> list[str]:
    return [b["bild"] for b in json.loads((mappe / "projekt.json").read_text())["bilder"]]


def _skizzen(mappe: Path) -> list[dict]:
    return json.loads((mappe / "projekt.json").read_text()).get("skizzen", [])


def _ziehe(tab, hoehe: float = 0.4, art: str = "maus") -> None:
    """Ein Strich quer über die Tafel, mit der Maus oder dem Finger."""
    tab.warte_auf(GELADEN)
    tab.werte("document.getElementById('tafel').scrollIntoView({block: 'center'})")
    x, y, b, h = tab.werte("(() => { const r = document.getElementById('tafel')"
                           ".getBoundingClientRect(); return [r.x, r.y, r.width, r.height]; })()")
    orte = [(x + b * f, y + h * hoehe) for f in (0.3, 0.4, 0.5, 0.6)]
    if art == "finger":
        for typ, ort in [("touchStart", orte[0]), *(("touchMove", o) for o in orte[1:]),
                         ("touchEnd", None)]:
            tab.rufe("Input.dispatchTouchEvent", type=typ,
                     touchPoints=[{"x": ort[0], "y": ort[1]}] if ort else [])
        return
    for typ, ort in [("mousePressed", orte[0]), *(("mouseMoved", o) for o in orte[1:]),
                     ("mouseReleased", orte[-1])]:
        tab.rufe("Input.dispatchMouseEvent", type=typ, x=ort[0], y=ort[1], button="left",
                 buttons=1, clickCount=1)


def _zeichne(tab, **wie) -> int:
    _ziehe(tab, **wie)
    n = tab.werte(PUNKTE)
    assert n > 0, "der Strich kam nicht an"
    return n


def _waehle(tab, name: str) -> None:
    tab.werte("(() => { const w = document.getElementById('unterlage');"
              f" w.value = {json.dumps(name)}; w.dispatchEvent(new Event('change')); }})()")


def _taste(tab, name: str, code: int, **mehr) -> None:
    for art in ("keyDown", "keyUp"):
        tab.rufe("Input.dispatchKeyEvent", type=art, key=name, code=name,
                 windowsVirtualKeyCode=code, **(mehr if art == "keyDown" else {}))


def _enter(tab) -> None:
    _taste(tab, "Enter", 13, text="\r")


def _klicke(tab, knopf: str) -> None:
    tab.werte(f"document.querySelector('{knopf}').scrollIntoView({{block: 'center'}})")
    tab.klicke(knopf)


def _antworte(tab, knopf: str) -> None:
    tab.warte_auf(OFFEN)
    _klicke(tab, knopf)


def _oeffne(tab, mappe, *, enter: bool = False) -> None:
    tab.werte(f"document.getElementById('ordner').value = {json.dumps(str(mappe))}")
    if enter:
        tab.werte("document.getElementById('ordner').focus()")
        _enter(tab)
    else:
        _klicke(tab, "#laden")


def _fragt_nicht(tab) -> None:
    time.sleep(0.3)
    assert not tab.werte(OFFEN)


@pytest.fixture
def offen(browser, server_modul, tmp_path):  # noqa: F811
    """Die Seite mit einer Mappe aus drei Bildern, dazu die Mappe."""
    mappe = _mappe(tmp_path)
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse) as tab:
        tab.warte_auf(GELADEN)
        yield tab, mappe


# ===================================================================== Satz 1: drei Antworten

def test_hier_bleiben_laesst_bild_und_striche(offen):
    tab, mappe = offen
    alt, neu = _bilder(mappe)[:2]
    n = _zeichne(tab)
    _waehle(tab, neu)
    tab.warte_auf(OFFEN)
    assert [tab.werte(f"document.querySelector('{k}').textContent")
            for k in (ABLEGEN, VERWERFEN, BLEIBEN)] == [
        "In die Mappe legen und wechseln", "Verwerfen und wechseln", "Hier bleiben"]
    _antworte(tab, BLEIBEN)
    tab.warte_auf(f"!({OFFEN})")
    assert (tab.werte(WAHL), tab.werte(PUNKTE), _skizzen(mappe)) == (alt, n, [])


@pytest.mark.parametrize("taste", ["Escape", "Enter"])
def test_esc_und_enter_heissen_hier_bleiben(offen, taste):
    tab, mappe = offen
    alt, neu = _bilder(mappe)[:2]
    n = _zeichne(tab)
    _waehle(tab, neu)
    tab.warte_auf(OFFEN)
    _enter(tab) if taste == "Enter" else _taste(tab, "Escape", 27)
    tab.warte_auf(f"!({OFFEN})")
    assert (tab.werte(WAHL), tab.werte(PUNKTE), _skizzen(mappe)) == (alt, n, [])


def test_verwerfen_wechselt_und_leert(offen):
    tab, mappe = offen
    neu = _bilder(mappe)[1]
    _zeichne(tab)
    _waehle(tab, neu)
    _antworte(tab, VERWERFEN)
    tab.warte_auf(f"{WAHL} === {json.dumps(neu)} && {PUNKTE} === 0")
    assert _skizzen(mappe) == []


def test_ablegen_legt_auf_das_alte_bild_und_wechselt(offen):
    """Die Striche gehören zum Bild, auf das sie gezeichnet wurden, nicht zum neu gewählten."""
    tab, mappe = offen
    alt, neu = _bilder(mappe)[:2]
    _zeichne(tab)
    _waehle(tab, neu)
    _antworte(tab, ABLEGEN)
    tab.warte_auf(f"{WAHL} === {json.dumps(neu)} && {PUNKTE} === 0")
    assert [s["ueber"] for s in _skizzen(mappe)] == [alt]


# ====================================================================== Satz 2: jeder Weg fragt

@pytest.mark.parametrize("enter", [False, True], ids=["knopf", "enter"])
def test_eine_andere_mappe_fragt(offen, tmp_path, enter):
    tab, mappe = offen
    andere = _mappe(tmp_path / "b", "Zweite")
    n = _zeichne(tab)
    _oeffne(tab, andere, enter=enter)
    tab.warte_auf(OFFEN)

    time.sleep(0.3)
    assert tab.werte(OFFEN), "die Taste, die öffnen sollte, hat die Frage beantwortet"
    _antworte(tab, BLEIBEN)
    tab.warte_auf(f"!({OFFEN})")
    assert tab.werte(PUNKTE) == n and tab.werte("zielMappe()") == str(mappe)
    _oeffne(tab, andere, enter=enter)
    _antworte(tab, ABLEGEN)
    tab.warte_auf(f"zielMappe() === {json.dumps(str(andere))} && {RUHT}")
    assert tab.werte(PUNKTE) == 0
    assert len(_skizzen(mappe)) == 1 and _skizzen(andere) == []


def test_eine_mappe_ohne_bild_behaelt_keine_fremden_striche(offen, tmp_path):
    tab, mappe = offen
    leer = _mappe(tmp_path / "b", "Leer", bilder=0)
    _zeichne(tab)
    _oeffne(tab, leer)
    _antworte(tab, VERWERFEN)
    tab.warte_auf(f"zielMappe() === {json.dumps(str(leer))} && {RUHT}")
    assert tab.werte(PUNKTE) == 0
    _oeffne(tab, mappe)
    _fragt_nicht(tab)


def test_laesst_sich_die_andere_mappe_nicht_oeffnen_bleiben_die_striche(offen, tmp_path):
    """Auch nach «Verwerfen»: Verworfen wird erst, wenn wirklich gewechselt wird."""
    tab, mappe = offen
    n = _zeichne(tab)
    vorher = tab.werte(STAND)
    _oeffne(tab, tmp_path / "gibt es nicht")
    _antworte(tab, VERWERFEN)
    tab.warte_auf(f"!({OFFEN}) && {RUHT} && {STAND} !== {json.dumps(vorher)} && !tafel.wechselt")
    assert tab.werte(PUNKTE) == n and tab.werte("zielMappe()") == str(mappe)
    assert _zeichne(tab, hoehe=0.7) > n, "die Tafel nimmt keine Striche mehr an"


def test_waehrend_des_wechsels_kommt_kein_strich_dazu(offen, tmp_path, server_modul,  # noqa: F811
                                                      monkeypatch):
    tab, _ = offen
    andere = _mappe(tmp_path / "b", "Zweite")
    n = _zeichne(tab)
    weiter, echt = threading.Event(), server_modul.Flaeche.do_GET

    def warte(anfrage):
        if anfrage.path.startswith("/api/projekt"):
            assert weiter.wait(20)
        echt(anfrage)

    monkeypatch.setattr(server_modul.Flaeche, "do_GET", warte)
    _oeffne(tab, andere)
    _antworte(tab, VERWERFEN)
    tab.warte_auf(f"!({OFFEN})")
    _ziehe(tab, hoehe=0.7)
    assert tab.werte(PUNKTE) == n
    weiter.set()
    tab.warte_auf(f"zielMappe() === {json.dumps(str(andere))} && {RUHT}")
    _zeichne(tab)


def test_ein_neuer_lauf_leert_nichts(offen):
    """Am Ende eines Laufs lädt die Seite die Mappe neu, ohne dass jemand etwas wählt."""
    tab, mappe = offen
    alt = _bilder(mappe)[0]
    n = _zeichne(tab)
    tab.werte("laden()")
    tab.warte_auf(RUHT)
    _fragt_nicht(tab)
    assert (tab.werte(WAHL), tab.werte(PUNKTE)) == (alt, n)


@pytest.mark.parametrize("rest", ["andere", "keines"])
def test_faellt_das_bild_beim_neuladen_weg_bleiben_die_striche(offen, rest):
    """Neues Modell oder neuer Lauf an einem anderen Gerät: Das Bild steht nicht mehr in der Mappe."""
    tab, mappe = offen
    alt = _bilder(mappe)[0]
    n = _zeichne(tab)
    datei = mappe / "projekt.json"
    stand = json.loads(datei.read_text())
    stand["bilder"] = stand["bilder"][1:] if rest == "andere" else []
    datei.write_text(json.dumps(stand))
    tab.werte("laden()")
    tab.warte_auf(RUHT)
    assert (tab.werte(WAHL), tab.werte(PUNKTE)) == (alt, n)
    assert tab.werte("!document.getElementById('skizzenblock').hidden")
    if rest == "andere":
        _waehle(tab, stand["bilder"][0]["bild"])
        _antworte(tab, VERWERFEN)
        tab.warte_auf(f"{PUNKTE} === 0")
        tab.werte("laden()")
        tab.warte_auf(RUHT)
        assert alt not in tab.werte(
            "Array.from(document.getElementById('unterlage').options, (o) => o.value)")


def test_ein_enter_oder_ein_gehaltenes_enter_auf_dem_link_beantwortet_nichts(offen):
    tab, _ = offen
    n = _zeichne(tab)
    tab.werte("document.getElementById('knoten').focus()")
    for mehr in ({}, {"autoRepeat": True}, {"autoRepeat": True}):
        tab.rufe("Input.dispatchKeyEvent", type="keyDown", key="Enter", code="Enter",
                 windowsVirtualKeyCode=13, text="\r", **mehr)
        time.sleep(0.2)
        assert tab.werte(OFFEN)
    tab.rufe("Input.dispatchKeyEvent", type="keyUp", key="Enter", code="Enter",
             windowsVirtualKeyCode=13)
    assert tab.werte(OFFEN)
    _enter(tab)
    tab.warte_auf(f"!({OFFEN})")
    assert tab.werte("location.pathname") == "/" and tab.werte(PUNKTE) == n


def test_ein_gehaltenes_enter_schliesst_den_grund_nicht_gleich_wieder(offen, monkeypatch,
                                                                       server_modul):  # noqa: F811
    """«In die Mappe legen» mit gehaltenem Enter: Scheitert es, steht der Fokus auf «Hier bleiben»."""
    tab, mappe = offen
    monkeypatch.setattr(server_modul.Flaeche, "_skizze", lambda s, w: s._fehler("Der Datenträger ist voll."))
    n = _zeichne(tab)
    _waehle(tab, _bilder(mappe)[1])
    tab.warte_auf(OFFEN)
    tab.werte(f"document.querySelector('{ABLEGEN}').focus()")
    for mehr in ({}, {"autoRepeat": True}, {"autoRepeat": True}):
        tab.rufe("Input.dispatchKeyEvent", type="keyDown", key="Enter", code="Enter",
                 windowsVirtualKeyCode=13, text="\r", **mehr)
        tab.warte_auf("!document.getElementById('strichfragegrund').hidden")
        time.sleep(0.2)
        assert tab.werte(OFFEN) and tab.werte(PUNKTE) == n
    tab.rufe("Input.dispatchKeyEvent", type="keyUp", key="Enter", code="Enter", windowsVirtualKeyCode=13)
    _enter(tab)
    tab.warte_auf(f"!({OFFEN})")
    assert tab.werte(PUNKTE) == n


@pytest.mark.parametrize("antwort", [BLEIBEN, VERWERFEN, ABLEGEN])
def test_der_weg_zu_einem_neuen_modell_fragt(offen, antwort):
    """Ein neues Modell lädt man in der Knotenansicht; der Link dorthin verlässt die Seite."""
    tab, mappe = offen
    n = _zeichne(tab)
    _klicke(tab, "#knoten")
    _antworte(tab, antwort)
    if antwort == BLEIBEN:
        tab.warte_auf(f"!({OFFEN})")
        time.sleep(0.3)
        assert tab.werte("location.pathname") == "/" and tab.werte(PUNKTE) == n
        return
    ende = time.monotonic() + 15
    while time.monotonic() < ende:         # während die Seite geht, antwortet sie einen Augenblick nicht
        try:
            if tab.werte("location.pathname") == "/knoten/":
                break
        except RuntimeError:
            pass
        time.sleep(0.05)
    assert tab.werte("location.pathname") == "/knoten/"
    assert "ordner=" in tab.werte("location.search"), "der Link hat die offene Mappe verloren"
    assert len(_skizzen(mappe)) == (antwort == ABLEGEN)


# ================================================================= Satz 3: gescheitertes Ablegen

@pytest.mark.parametrize("grund", ["abgewiesen", "keine Verbindung"])
def test_gescheitertes_ablegen_haelt_die_striche_und_sagt_es(offen, monkeypatch, server_modul,  # noqa: F811
                                                            grund):
    tab, mappe = offen
    alt, neu = _bilder(mappe)[:2]
    n = _zeichne(tab)
    echt = server_modul.Flaeche._skizze
    monkeypatch.setattr(server_modul.Flaeche, "_skizze",
                        lambda s, w: s._fehler("Der Datenträger ist voll.")
                        if grund == "abgewiesen" else s.connection.close())
    _waehle(tab, neu)
    _antworte(tab, ABLEGEN)
    tab.warte_auf("!document.getElementById('strichfragegrund').hidden")
    satz = tab.werte("document.getElementById('strichfragegrund').innerText")
    assert satz.startswith("Nicht abgelegt, deine Striche stehen noch da. ")
    assert ("Datenträger" if grund == "abgewiesen" else "liess sich nicht ablegen") in satz
    assert tab.werte(OFFEN) and (tab.werte(WAHL), tab.werte(PUNKTE)) == (alt, n)
    assert tab.werte(f"document.activeElement === document.querySelector('{BLEIBEN}')")
    # Der zweite Versuch gelingt, und der alte Grund steht bei der nächsten Frage nicht mehr da.
    monkeypatch.setattr(server_modul.Flaeche, "_skizze", echt)
    _antworte(tab, ABLEGEN)
    tab.warte_auf(f"!({OFFEN}) && {WAHL} === {json.dumps(neu)}")
    assert [s["ueber"] for s in _skizzen(mappe)] == [alt]
    tab.warte_auf(GELADEN)
    _zeichne(tab)
    _waehle(tab, alt)
    tab.warte_auf(OFFEN)
    assert tab.werte("document.getElementById('strichfragegrund').hidden")


def test_waehrend_des_ablegens_gezeichnetes_bleibt(offen, monkeypatch, server_modul):  # noqa: F811
    """Dieselbe Tafel leert auch das Ablegen selbst: Was danach dazukam, liegt nirgends und bleibt.
    Der abgelegte Strich geht (A1353), sonst läge er beim nächsten Ablegen zweimal in der Mappe."""
    tab, mappe = offen
    n = _zeichne(tab)
    weiter, da, echt = threading.Event(), threading.Event(), server_modul.Flaeche._skizze

    def warte(anfrage, wunsch):
        da.set()
        assert weiter.wait(20)
        echt(anfrage, wunsch)

    monkeypatch.setattr(server_modul.Flaeche, "_skizze", warte)
    _klicke(tab, "#skizzeAblegen")
    assert da.wait(10)
    mehr = _zeichne(tab, hoehe=0.7)
    assert mehr > n
    weiter.set()
    tab.warte_auf(RUHT)
    assert len(_skizzen(mappe)) == 1 and tab.werte(PUNKTE) == mehr - n


def test_hier_bleiben_geht_auch_waehrend_des_ablegens(offen, monkeypatch, server_modul):  # noqa: F811
    tab, mappe = offen
    alt, neu = _bilder(mappe)[:2]
    _zeichne(tab)
    weiter, echt = threading.Event(), server_modul.Flaeche._skizze

    def warte(anfrage, wunsch):
        assert weiter.wait(20)
        echt(anfrage, wunsch)

    monkeypatch.setattr(server_modul.Flaeche, "_skizze", warte)
    _waehle(tab, neu)
    _antworte(tab, ABLEGEN)
    assert tab.werte(f"document.querySelector('{VERWERFEN}').disabled")
    _antworte(tab, BLEIBEN)
    tab.warte_auf(f"!({OFFEN})")
    weiter.set()
    tab.warte_auf(f"{PUNKTE} === 0 && {RUHT}")
    assert tab.werte(WAHL) == alt and len(_skizzen(mappe)) == 1


# ================================================= Runde 2: überholte Antworten, laufender Strich

@pytest.fixture
def bremse(server_modul, monkeypatch):  # noqa: F811
    """``bremse(mappe)`` hält die nächste Antwort zu dieser Mappe zurück, bis ``frei`` gesetzt ist.

    Gelesen wird die Mappe sofort, geliefert später: wie bei einem langsamen Laufwerk."""
    echt, halt = server_modul.Flaeche.do_GET, []

    def get(anfrage):
        teile = urllib.parse.urlparse(anfrage.path)
        ordner = urllib.parse.parse_qs(teile.query).get("ordner", [""])[0]
        treffer = next((h for h in halt if teile.path == "/api/projekt" and h["ordner"] == ordner), None)
        if treffer is None:
            return echt(anfrage)
        halt.remove(treffer)
        schreibe, stuecke = anfrage.wfile.write, []
        anfrage.wfile.write = lambda b: stuecke.append(bytes(b)) or len(b)
        try:
            echt(anfrage)
        finally:
            anfrage.wfile.write = schreibe
        treffer["da"].set()
        assert treffer["frei"].wait(30)
        if treffer["bricht_ab"]:
            anfrage.close_connection = True
            return None
        for b in stuecke:
            schreibe(b)

    monkeypatch.setattr(server_modul.Flaeche, "do_GET", get)
    alle = []

    def an(mappe, bricht_ab=False):
        halt.append({"ordner": str(mappe), "da": threading.Event(), "frei": threading.Event(),
                     "bricht_ab": bricht_ab})
        alle.append(halt[-1])
        return halt[-1]

    yield an
    for h in alle:
        h["frei"].set()


@pytest.mark.parametrize("bricht_ab", [False, True], ids=["antwortet", "bricht ab"])
def test_eine_verspaetete_antwort_der_alten_mappe_gilt_nicht(offen, tmp_path, bremse, bricht_ab):
    """Ein Lauf endet, die Seite lädt seine Mappe neu; der Architekt ist inzwischen in einer anderen."""
    tab, mappe = offen
    andere = _mappe(tmp_path / "b", "Zweite")
    alt = bremse(mappe, bricht_ab)
    tab.werte("void laden()")
    assert alt["da"].wait(10)
    _oeffne(tab, andere)
    tab.warte_auf(f"zielMappe() === {json.dumps(str(andere))} && {RUHT} && !tafel.wechselt")
    n, stand = _zeichne(tab), tab.werte(STAND)
    alt["frei"].set()
    time.sleep(1)
    assert (tab.werte("zielMappe()"), tab.werte(PUNKTE), tab.werte(STAND)) == (str(andere), n, stand)


def test_zwei_mappen_kurz_nacheinander_die_letzte_gilt(offen, tmp_path, bremse):
    tab, mappe = offen
    b, c = _mappe(tmp_path / "b", "Zweite"), _mappe(tmp_path / "c", "Dritte")
    hb, hc = bremse(b), bremse(c)
    _oeffne(tab, b)
    assert hb["da"].wait(10)
    _oeffne(tab, c)
    assert hc["da"].wait(10)
    hb["frei"].set()
    time.sleep(0.7)
    assert tab.werte("zielMappe()") == str(mappe) and tab.werte("tafel.wechselt")
    _ziehe(tab)
    assert tab.werte(PUNKTE) == 0, "dieser Strich ginge mit der dritten Mappe verloren"
    hc["frei"].set()
    tab.warte_auf(f"zielMappe() === {json.dumps(str(c))} && {RUHT} && !tafel.wechselt")
    _zeichne(tab)


def test_zurueck_zur_offenen_mappe_haelt_die_andere_auf(offen, tmp_path, bremse):
    """B dauert; der Architekt überlegt es sich anders und öffnet wieder die offene Mappe."""
    tab, mappe = offen
    b = _mappe(tmp_path / "b", "Zweite")
    hb = bremse(b)
    _oeffne(tab, b)
    assert hb["da"].wait(10)
    _oeffne(tab, mappe)
    tab.warte_auf(f"{RUHT} && !tafel.wechselt")
    n = _zeichne(tab)
    hb["frei"].set()
    time.sleep(1)
    assert (tab.werte("zielMappe()"), tab.werte(PUNKTE)) == (str(mappe), n)


def test_ein_neuladen_unterwegs_verhindert_das_oeffnen_nicht(offen, tmp_path, bremse):
    """Während B noch lädt, endet ein Lauf und lädt A neu: B geht trotzdem auf."""
    tab, _ = offen
    b = _mappe(tmp_path / "b", "Zweite")
    hb = bremse(b)
    _oeffne(tab, b)
    assert hb["da"].wait(10)
    tab.werte("laden()")
    hb["frei"].set()
    tab.warte_auf(f"zielMappe() === {json.dumps(str(b))} && {RUHT} && !tafel.wechselt")


def test_eine_aeltere_liste_derselben_mappe_ersetzt_keine_neuere(offen, bremse):
    tab, mappe = offen
    alt = bremse(mappe)
    tab.werte("void laden()")
    assert alt["da"].wait(10)
    datei = mappe / "projekt.json"
    stand = json.loads(datei.read_text())
    stand["bilder"] = stand["bilder"][:2]
    datei.write_text(json.dumps(stand))
    tab.werte("laden()")
    anzahl = "document.getElementById('unterlage').options.length"
    assert tab.werte(anzahl) == 2
    alt["frei"].set()
    time.sleep(1)
    assert tab.werte(anzahl) == 2


def _halte_skizze(server_modul, monkeypatch):  # noqa: F811
    da, weiter, echt = threading.Event(), threading.Event(), server_modul.Flaeche._skizze

    def warte(anfrage, wunsch):
        da.set()
        assert weiter.wait(20)
        echt(anfrage, wunsch)

    monkeypatch.setattr(server_modul.Flaeche, "_skizze", warte)
    return da, weiter


def _maus(tab):
    """``(Taste, Ort)``: die Maus auf der Tafel, Orte als Anteile der Breite und Höhe."""
    tab.warte_auf(GELADEN)
    tab.werte("document.getElementById('tafel').scrollIntoView({block: 'center'})")
    x, y, b, h = tab.werte("(() => { const r = document.getElementById('tafel')"
                           ".getBoundingClientRect(); return [r.x, r.y, r.width, r.height]; })()")

    def tu(art, fx, fy):
        tab.rufe("Input.dispatchMouseEvent", type=art, x=x + b * fx, y=y + h * fy, button="left",
                 buttons=1, clickCount=1)
    return tu


def test_ein_strich_der_beim_ablegen_weiterlaeuft_bleibt(offen, monkeypatch, server_modul):  # noqa: F811
    """Die eine Hand zeichnet noch, die andere tippt auf «In die Mappe legen»."""
    tab, mappe = offen
    da, weiter = _halte_skizze(server_modul, monkeypatch)
    maus = _maus(tab)
    maus("mousePressed", 0.3, 0.3)
    maus("mouseMoved", 0.5, 0.3)
    erst = tab.werte(PUNKTE)
    tab.werte("void skizzeAblegen()")
    assert da.wait(10)
    maus("mouseMoved", 0.5, 0.6)
    maus("mouseReleased", 0.5, 0.6)
    mehr = tab.werte(PUNKTE)
    assert mehr > erst > 0
    weiter.set()
    tab.warte_auf(f"!/lädt|legt ab/.test({STAND})")
    assert tab.werte(PUNKTE) == mehr and len(_skizzen(mappe)) == 1
    tab.werte("skizzeAblegen()")
    assert tab.werte(PUNKTE) == 0 and len(_skizzen(mappe)) == 2, "der ganze Strich liegt jetzt auch da"


@pytest.mark.parametrize("bewegt", [True, False])
def test_vom_laufenden_strich_bleibt_alles_vom_fertigen_nichts(offen, monkeypatch, server_modul, bewegt):  # noqa: F811
    """Der fertige Strich ist abgelegt und geht (A1353), der laufende bleibt ganz, auch wenn er gerade ruht."""
    tab, mappe = offen
    da, weiter = _halte_skizze(server_modul, monkeypatch)
    maus = _maus(tab)
    maus("mousePressed", 0.2, 0.8), maus("mouseMoved", 0.8, 0.8), maus("mouseReleased", 0.8, 0.8)
    fertig = tab.werte(PUNKTE)
    maus("mousePressed", 0.3, 0.3), maus("mouseMoved", 0.5, 0.3)
    tab.werte("void skizzeAblegen()")
    assert da.wait(10)
    if bewegt:
        maus("mouseMoved", 0.5, 0.6)
    ganz = tab.werte(PUNKTE) - fertig
    weiter.set()
    tab.warte_auf(f"!/lädt|legt ab/.test({STAND})")
    assert tab.werte(PUNKTE) == ganz > 0 and len(_skizzen(mappe)) == 1
    maus("mouseMoved", 0.7, 0.6), maus("mouseReleased", 0.7, 0.6)
    assert tab.werte(PUNKTE) > ganz
    tab.werte("skizzeAblegen()")
    assert tab.werte(PUNKTE) == 0 and len(_skizzen(mappe)) == 2


def test_laeuft_der_strich_waehrend_der_frage_weiter_wird_nicht_gewechselt(offen, monkeypatch,
                                                                        server_modul):  # noqa: F811
    tab, mappe = offen
    alt, neu = _bilder(mappe)[:2]
    da, weiter = _halte_skizze(server_modul, monkeypatch)
    maus = _maus(tab)
    maus("mousePressed", 0.3, 0.3)
    maus("mouseMoved", 0.5, 0.3)
    _waehle(tab, neu)
    tab.warte_auf(OFFEN)
    tab.werte(f"document.querySelector('{ABLEGEN}').click()")
    assert da.wait(10)
    # Der Finger bleibt an der Tafel, auch wenn die Frage davor liegt.
    tab.werte("""(() => { const t = document.getElementById('tafel'), r = t.getBoundingClientRect();
      t.dispatchEvent(new PointerEvent('pointermove', {pointerId: tafel.stift, pointerType: 'pen',
        pressure: 0.5, clientX: r.x + r.width * 0.5, clientY: r.y + r.height * 0.7})); })()""")
    mehr = tab.werte(PUNKTE)
    weiter.set()
    tab.warte_auf("!document.getElementById('strichfragegrund').hidden")
    assert tab.werte(OFFEN) and (tab.werte(WAHL), tab.werte(PUNKTE)) == (alt, mehr)
    assert "dazugekommen" in tab.werte("document.getElementById('strichfragegrund').textContent")
    maus("mouseReleased", 0.5, 0.3)
    _antworte(tab, ABLEGEN)
    tab.warte_auf(f"{WAHL} === {json.dumps(neu)} && {PUNKTE} === 0")
    assert [s["ueber"] for s in _skizzen(mappe)] == [alt, alt]


def test_ein_eben_angesetzter_strich_endet_mit_dem_wechsel(offen, tmp_path, bremse):
    """Aufgesetzt und noch nicht gezogen: Es gibt nichts zu fragen und danach nichts zu verlieren."""
    tab, _ = offen
    b = _mappe(tmp_path / "b", "Zweite")
    hb, maus = bremse(b), _maus(tab)
    maus("mousePressed", 0.3, 0.3)
    tab.werte(f"document.getElementById('ordner').value = {json.dumps(str(b))}; void oeffnen()")
    assert hb["da"].wait(10)
    maus("mouseMoved", 0.6, 0.3)
    maus("mouseReleased", 0.6, 0.3)
    assert tab.werte(PUNKTE) == 0
    hb["frei"].set()
    tab.warte_auf(f"zielMappe() === {json.dumps(str(b))} && {RUHT} && !tafel.wechselt")
    _zeichne(tab)


# ============================================================ Satz 4: Schliessen und Neuladen

def _warnt(tab) -> bool:
    """Ob die Seite den Browser vor dem Verlassen warnen lässt; das Ereignis, wie er es schickt."""
    return tab.werte("!window.dispatchEvent(new Event('beforeunload', {cancelable: true}))")


def test_der_browser_warnt_nur_solange_striche_offen_sind(offen):
    tab, _ = offen
    assert not _warnt(tab)
    _zeichne(tab)
    assert _warnt(tab)
    _klicke(tab, "#skizzeAblegen")
    tab.warte_auf(f"{PUNKTE} === 0 && {RUHT}")
    assert not _warnt(tab)


def test_neuladen_haelt_beim_echten_browser_an(offen):
    """Nicht das Ereignis, sondern der Browser selbst: Er zeigt seinen Dialog und bleibt."""
    tab, _ = offen
    n = _zeichne(tab)
    tab.rufe("Page.enable")
    tab.werte("window.__noch_da = true; setTimeout(() => location.reload(), 50); 1")
    for _ in range(100):
        try:
            tab.rufe("Page.handleJavaScriptDialog", accept=False)
            break
        except Exception:                          # noqa: BLE001  noch kein Dialog da
            time.sleep(0.05)
    else:
        raise AssertionError("der Browser hat nicht gewarnt")
    assert tab.werte("window.__noch_da") is True and tab.werte(PUNKTE) == n


# ==================================================== Satz 5: niemand fragt ohne Grund; Bedienung

@pytest.mark.parametrize("fall", ["nichts", "abgelegt", "geleert", "ausradiert"])
def test_ohne_offene_striche_fragt_niemand(offen, fall):
    tab, mappe = offen
    neu = _bilder(mappe)[1]
    if fall != "nichts":
        _zeichne(tab)
    if fall == "abgelegt":
        _klicke(tab, "#skizzeAblegen")
        tab.warte_auf(f"{PUNKTE} === 0 && {RUHT}")
    elif fall == "geleert":
        _klicke(tab, "#leeren")
    elif fall == "ausradiert":
        _klicke(tab, "#radierer")
        for hoehe in (0.39, 0.4, 0.41):
            _ziehe(tab, hoehe=hoehe)
        assert tab.werte(PUNKTE) == 0
    assert not _warnt(tab)
    _waehle(tab, neu)
    _fragt_nicht(tab)
    assert tab.werte(WAHL) == neu


def test_laesst_sich_die_tafel_nicht_lesen_wird_gefragt(offen):
    tab, mappe = offen
    _zeichne(tab)
    tab.werte("CanvasRenderingContext2D.prototype.getImageData = () => { throw new Error('kein Speicher'); }; 1")
    _waehle(tab, _bilder(mappe)[1])
    tab.warte_auf(OFFEN)


def test_dasselbe_noch_einmal_fragt_nicht(offen):
    tab, mappe = offen
    n = _zeichne(tab)
    _oeffne(tab, mappe)
    _fragt_nicht(tab)
    tab.warte_auf(RUHT)
    _waehle(tab, _bilder(mappe)[0])
    _fragt_nicht(tab)
    assert tab.werte(PUNKTE) == n


def test_der_bericht_laedt_ohne_frage(offen, tmp_path):
    """Herunterladen verlässt die Seite nicht."""
    tab, _ = offen
    ablage = _Ablage(tab, tmp_path / "geladen")
    n = _zeichne(tab)
    _klicke(tab, "#berichtladen")
    ablage.warte()
    assert not tab.werte(OFFEN) and tab.werte(PUNKTE) == n


def test_mit_der_tastatur_bedienbar(offen):
    tab, mappe = offen
    neu = _bilder(mappe)[1]
    _zeichne(tab)
    _waehle(tab, neu)
    tab.warte_auf(OFFEN)
    orte = []
    for _ in range(8):
        tab.taste_tab()
        orte.append(tab.werte("document.activeElement.id"))
        if orte[-1] == VERWERFEN[1:]:
            break
    assert orte[-1] == VERWERFEN[1:], orte
    _taste(tab, " ", 32, text=" ")
    tab.warte_auf(f"!({OFFEN}) && {WAHL} === {json.dumps(neu)}")


def test_am_telefon_liegen_tafel_und_knoepfe_im_fenster(browser, server_modul, tmp_path):  # noqa: F811
    mappe = _mappe(tmp_path)
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse, 390, 780) as tab:
        tab.warte_auf(GELADEN)
        for wahl in ("#unterlage", "#radierer", "#leeren", "#skizzeAblegen", "#tafel"):
            assert tab.werte(f"document.querySelector('{wahl}').getBoundingClientRect().right"
                             " <= innerWidth"), wahl
    # Am schmalsten Telefon ist der Name des Bildes breiter als das Fenster, die Auswahl nicht.
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse, 320, 568) as tab:
        tab.warte_auf(GELADEN)
        assert tab.werte("document.querySelector('#unterlage').getBoundingClientRect().right <= innerWidth")


def test_am_telefon_mit_dem_finger_und_ohne_waagrechtes_rollen(
        browser, server_modul, tmp_path):  # noqa: F811
    mappe = _mappe(tmp_path)
    alt, neu = _bilder(mappe)[:2]
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse, 320, 568) as tab:
        tab.rufe("Emulation.setTouchEmulationEnabled", enabled=True)
        _zeichne(tab, art="finger")
        _waehle(tab, neu)
        tab.warte_auf(OFFEN)
        lage = tab.werte("""(() => { const d = document.getElementById('strichfrage');
            const r = d.getBoundingClientRect();
            return {links: r.left, rechts: innerWidth - r.right, oben: r.top,
                    unten: innerHeight - r.bottom, rollt: d.scrollWidth - d.clientWidth,
                    hoehen: Array.from(d.querySelectorAll('button'), (k) => k.offsetHeight)}; })()""")
        assert min(lage["links"], lage["rechts"], lage["oben"], lage["unten"]) >= 0, lage
        assert lage["rollt"] <= 0 and min(lage["hoehen"]) >= 44, lage
        x, y = tab.werte(f"(() => {{ const r = document.querySelector('{ABLEGEN}')"
                         ".getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2]; })()")
        for _ in range(10):            # kurz nach einem Zug schluckt Chromium den ersten Tipp, auf jedem Knopf
            for typ, punkte in (("touchStart", [{"x": x, "y": y}]), ("touchEnd", [])):
                tab.rufe("Input.dispatchTouchEvent", type=typ, touchPoints=punkte)
            time.sleep(0.4)
            if not tab.werte(OFFEN):
                break
        tab.warte_auf(f"{WAHL} === {json.dumps(neu)} && {PUNKTE} === 0")
    assert [s["ueber"] for s in _skizzen(mappe)] == [alt]


@pytest.mark.parametrize("schema", ["light", "dark"])
def test_hell_und_dunkel_ist_die_frage_lesbar(offen, schema):
    """Schrift und Knöpfe erreichen 4,5 zu 1, gleich was das Gerät eingestellt hat."""
    tab, mappe = offen
    tab.rufe("Emulation.setEmulatedMedia",
             features=[{"name": "prefers-color-scheme", "value": schema}])
    _zeichne(tab)
    _waehle(tab, _bilder(mappe)[1])
    tab.warte_auf(OFFEN)
    for wahl in ("#strichfragetext", ABLEGEN, VERWERFEN, BLEIBEN):
        schrift, grund = tab.werte(f"""(() => {{ let k = document.querySelector('{wahl}');
            const zahl = (f) => f.match(/[\\d.]+/g).map(Number), s = zahl(getComputedStyle(k).color);
            let g = zahl(getComputedStyle(k).backgroundColor);
            while (g[3] === 0) {{ k = k.parentElement; g = zahl(getComputedStyle(k).backgroundColor); }}
            return [s.slice(0, 3), g.slice(0, 3)]; }})()""")

        def hell(farbe):
            r, g, b = ((w / 255 / 12.92) if w / 255 <= 0.04045 else ((w / 255 + 0.055) / 1.055) ** 2.4
                       for w in farbe)
            return 0.2126 * r + 0.7152 * g + 0.0722 * b

        a, b = sorted((hell(schrift), hell(grund)))
        assert (b + 0.05) / (a + 0.05) >= 4.5, (wahl, schrift, grund)
