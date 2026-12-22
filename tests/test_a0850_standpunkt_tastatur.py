"""A0850 «Standpunkt per Tastatur»: Station 4 geht auch ohne Zeiger.

Befund des externen Audits (24.11.2026, Station 4, Tastaturweg): Standort und Blickziel liessen
sich nur mit einem Klick in den Grundriss setzen. Wer ohne Maus arbeitet, kam nicht weiter.

Seither stehen neben dem Grundriss zwei beschriftete Gruppen «Standort» und «Blickziel» mit je
einem Zahlenfeld für x (Ost) und y (Nord) in Metern, Dezimalkomma in der Anzeige. Pfeil hoch und
runter schieben den Wert um 0,1 m (mit Umschalt um 1 m). Die Felder ändern denselben Zustand wie
der Klick: der Punkt wandert im Grundriss mit, und «Standpunkt übernehmen» schickt dieselben
Werte. Ein Klick schreibt seine Werte in die Felder.

Gefahren wird die echte Seite in Chromium ohne Fenster, gesteuert über das DevTools-Protokoll
(Werkzeug aus A0851, ohne neue Abhängigkeit, E8): Tasten und Mausklicks gehen als echte
Eingaben durch den Browser, nicht als Ereignisse aus dem Skript. Der Probe-Dienst mit der
synthetischen Mappe «__A__» stammt aus A0849 (Regel 3: kein echter Name, kein Plattenpfad) und
schreibt jede Anfrage an ``/api/einstellungen`` mit.

Chromium muss da sein, die Probe überspringt nicht (wie A0849).
"""
from __future__ import annotations

import time
from pathlib import Path

import pytest

from test_a0849_standpunkt_anleitung import BBOX, RISS_B, RISS_H, SEITE, _Dienst, finde_chrome, welt
from test_a0851_klick_zum_bild import _Chromium

#: Zwei Klickorte in Bildpunkten der Rissfläche (Standort, Blickziel), wie in A0849.
P1, P2 = (200.0, 300.0), (560.0, 120.0)
#: Toleranz zwischen Tastatur und Klick (Auftrag: 0,01 m).
TOLERANZ = 0.01
GRUEN, GELB = (78, 163, 115), (200, 165, 63)
FELDER = ("standortX", "standortY", "zielX", "zielY")


def hin(x: float, y: float) -> tuple[float, float]:
    """Weltkoordinate → Bildpunkt der Rissfläche, Umkehrung von :func:`welt`."""
    breite, tiefe = BBOX[1][0] - BBOX[0][0], BBOX[1][1] - BBOX[0][1]
    massstab = min(RISS_B, RISS_H) / (max(breite, tiefe) * (1 + 2 * 0.35))
    mx, my = (BBOX[0][0] + BBOX[1][0]) / 2, (BBOX[0][1] + BBOX[1][1]) / 2
    return RISS_B / 2 + (x - mx) * massstab, RISS_H / 2 - (y - my) * massstab


def komma(wert: float) -> str:
    """Wie ein Mensch die Zahl eintippt: zwei Stellen, Dezimalkomma."""
    text = f"{wert:.2f}"
    return "0,00" if text in ("-0.00", "0.00") else text.replace(".", ",")


# ================================================================= Tasten und Klicks

_TASTEN = {"Tab": ("Tab", 9, ""), "Enter": ("Enter", 13, "\r"), "ArrowUp": ("ArrowUp", 38, ""),
           "ArrowDown": ("ArrowDown", 40, ""), "Backspace": ("Backspace", 8, "")}


def taste(tab, name: str, *, umschalt: bool = False) -> None:
    code, nummer, text = _TASTEN[name]
    gemeinsam = dict(key=name, code=code, windowsVirtualKeyCode=nummer,
                     nativeVirtualKeyCode=nummer, modifiers=8 if umschalt else 0)
    tab.rufe("Input.dispatchKeyEvent", type="keyDown" if text else "rawKeyDown",
             **gemeinsam, **({"text": text} if text else {}))
    tab.rufe("Input.dispatchKeyEvent", type="keyUp", **gemeinsam)


def tippe(tab, text: str) -> None:
    for zeichen in text:
        tab.rufe("Input.dispatchKeyEvent", type="keyDown", key=zeichen, text=zeichen,
                 unmodifiedText=zeichen)
        tab.rufe("Input.dispatchKeyEvent", type="keyUp", key=zeichen)


def fokus(tab) -> str:
    return tab.werte("document.activeElement ? (document.activeElement.id || "
                     "document.activeElement.tagName) : ''")


def tab_bis(tab, kennung: str, hoechstens: int = 120) -> int:
    """Tab drücken, bis ``kennung`` den Fokus hat. Gibt die Zahl der Schritte zurück."""
    for schritt in range(hoechstens):
        if fokus(tab) == kennung:
            return schritt
        taste(tab, "Tab")
    raise AssertionError(f"Tab erreicht #{kennung} nicht in {hoechstens} Schritten")


def ins_bild(tab, selektor: str) -> None:
    """Wie ein Mensch vor dem Klick: das Ziel ins Fenster rollen (ein Mausklick ausserhalb des
    Fensters erreicht nichts)."""
    tab.werte(f"document.querySelector({selektor!r}).scrollIntoView({{block: 'center'}})")


def klicke(tab, selektor: str) -> None:
    ins_bild(tab, selektor)
    tab.klicke(selektor)


def klicke_riss(tab, punkt) -> None:
    """Ein echter Mausklick auf den Bildpunkt ``punkt`` der Rissfläche."""
    ins_bild(tab, "#riss")
    x, y = tab.werte(f"""(() => {{ const c = document.getElementById('riss');
        const r = c.getBoundingClientRect();
        return [r.left + {punkt[0]} * r.width / c.width, r.top + {punkt[1]} * r.height / c.height]; }})()""")
    for art in ("mouseMoved", "mousePressed", "mouseReleased"):
        tab.rufe("Input.dispatchMouseEvent", type=art, x=x, y=y, button="left",
                 clickCount=0 if art == "mouseMoved" else 1)


def pixel(tab, x: float, y: float) -> tuple[int, int, int]:
    return tuple(tab.werte(f"""Array.from(document.getElementById('riss').getContext('2d')
        .getImageData({round(x)}, {round(y)}, 1, 1).data.slice(0, 3))"""))


def nahe_farbe(ist, soll, eps=12) -> bool:
    return all(abs(a - b) <= eps for a, b in zip(ist, soll))


def werte(tab) -> dict:
    return tab.werte("""(() => { const o = {}; for (const k of %s) { const e =
        document.getElementById(k); o[k] = e ? e.value : null; } return o; })()""" % list(FELDER))


# ============================================================================ Vorrichtungen

@pytest.fixture(scope="module")
def browser():
    b = _Chromium(finde_chrome())
    try:
        yield b
    finally:
        b.beende()


class _Seite:
    """Die Visbox-Seite mit der synthetischen Mappe in einem eigenen Tab."""

    def __init__(self, browser, breite: int = 1440, hoehe: int = 900, text: str | None = None):
        self.browser, self.groesse = browser, (breite, hoehe)
        self.text = SEITE.read_text(encoding="utf-8") if text is None else text

    def __enter__(self):
        self.dienst = _Dienst(self.text).__enter__()
        self.tab, self.kennung = self.browser.neuer_tab()
        self.tab.fenster(*self.groesse)
        # «keiner»: das eingespielte Skript aus A0849 klickt dann nicht selbst.
        self.tab.gehe(self.dienst.url + "?szenario=keiner")
        self.tab.warte_auf("!!document.getElementById('a0849-probe') && "
                           "!document.getElementById('rissblock').hidden")
        return self

    def __exit__(self, *_a):
        self.browser.schliesse_tab(self.tab, self.kennung)
        self.dienst.__exit__()

    def einstellungen(self, anzahl: int = 1, frist: float = 10.0) -> list[dict]:
        ende = time.monotonic() + frist
        while time.monotonic() < ende:
            treffer = [a["koerper"] for a in self.dienst.anfragen if a["weg"] == "/api/einstellungen"]
            if len(treffer) >= anzahl:
                return treffer
            time.sleep(0.05)
        raise AssertionError(f"Keine Anfrage an /api/einstellungen (erwartet {anzahl})")


@pytest.fixture(scope="module")
def klick(browser):
    """Der Weg mit der Maus: zwei Klicks, dann «Standpunkt übernehmen» angeklickt."""
    with _Seite(browser) as s:
        klicke_riss(s.tab, P1)
        klicke_riss(s.tab, P2)
        felder = werte(s.tab)
        klicke(s.tab, "#rissuebernehmen")
        (koerper,) = s.einstellungen()
        return {"koerper": koerper, "felder": felder}


@pytest.fixture(scope="module")
def tastatur(browser, klick):
    """Der Weg ohne Zeiger: Tab in die Felder, die Werte des Klicks tippen, Tab zu «Standpunkt
    übernehmen», Enter. Je Schritt wird festgehalten, was zu sehen ist."""
    e = klick["koerper"]["einstellungen"]
    eingaben = {"standortX": komma(e["auge"][0]), "standortY": komma(e["auge"][1]),
                "zielX": komma(e["blick_auf"][0]), "zielY": komma(e["blick_auf"][1])}
    aus = {"eingaben": eingaben, "fokus_nach_tippen": {}, "schritte_bis_uebernehmen": None}
    with _Seite(browser) as s:
        tab_bis(s.tab, "standortX")
        for kennung in FELDER:
            if kennung != "standortX":
                taste(s.tab, "Tab")
                assert fokus(s.tab) == kennung, (kennung, fokus(s.tab))
            tippe(s.tab, eingaben[kennung])
            aus["fokus_nach_tippen"][kennung] = fokus(s.tab)
            if kennung == "standortY":
                aus["anleitung_nach_standort"] = s.tab.werte(
                    "document.getElementById('rissanleitung').textContent")
                aus["pixel_standort"] = pixel(s.tab, *hin(e["auge"][0], e["auge"][1]))
        aus["pixel_ziel"] = pixel(s.tab, *hin(e["blick_auf"][0], e["blick_auf"][1]))
        aus["gesperrt"] = s.tab.werte("document.getElementById('rissuebernehmen').disabled")
        aus["schritte_bis_uebernehmen"] = tab_bis(s.tab, "rissuebernehmen")
        taste(s.tab, "Enter")
        (koerper,) = s.einstellungen()
        s.tab.warte_auf("/übernommen/.test(document.getElementById('rissstatus').textContent)")
        aus["fokus_nach_enter"] = fokus(s.tab)
        aus["status"] = s.tab.werte("document.getElementById('rissstatus').textContent")
        aus["koerper"] = koerper
    return aus


def _nahe(a, b, eps):
    return len(a) == len(b) and all(abs(x - y) <= eps for x, y in zip(a, b))


# ---------------------------------------------------------------------------- Satz 1

def test_nur_tastatur_setzt_und_uebernimmt_dieselben_werte_wie_der_klick(klick, tastatur):
    """Satz 1: nur mit Tastatur gesetzt und übernommen; die Anfrage trägt dieselben Werte wie
    der Klick auf dieselben Punkte, auf 0,01 m."""
    k, t = klick["koerper"], tastatur["koerper"]
    assert t["ordner"] == k["ordner"] == "__A__"
    assert set(t["einstellungen"]) == {"auge", "blick_auf"}
    for schluessel in ("auge", "blick_auf"):
        assert _nahe(t["einstellungen"][schluessel], k["einstellungen"][schluessel], TOLERANZ), (
            schluessel, t["einstellungen"], k["einstellungen"])


def test_die_punkte_wandern_beim_tippen_mit(tastatur):
    """Ziel: Wer tippt, sieht die Punkte im Grundriss: Standort grün, Blickziel gelb, an der
    getippten Stelle; der Satz vor der Fläche geht zum zweiten Schritt."""
    assert nahe_farbe(tastatur["pixel_standort"], GRUEN), tastatur["pixel_standort"]
    assert nahe_farbe(tastatur["pixel_ziel"], GELB), tastatur["pixel_ziel"]
    assert "Blickziel" in tastatur["anleitung_nach_standort"], tastatur["anleitung_nach_standort"]
    assert tastatur["gesperrt"] is False


def test_der_fokus_bleibt_am_ausloesenden_element(tastatur):
    """Grenzen: Tippen lässt den Fokus im Feld, Enter auf «Standpunkt übernehmen» lässt ihn am
    Knopf; die Bestätigung steht an der Aktion."""
    for kennung, ist in tastatur["fokus_nach_tippen"].items():
        assert ist == kennung, (kennung, ist)
    assert tastatur["fokus_nach_enter"] == "rissuebernehmen"
    assert "übernommen" in tastatur["status"], tastatur["status"]


def test_ein_klick_schreibt_seine_werte_in_die_felder(klick):
    """Satz 2 (Zeigerwahl wie heute, und sichtbar in den Feldern): Meter mit Dezimalkomma."""
    e = klick["koerper"]["einstellungen"]
    soll = {"standortX": komma(e["auge"][0]), "standortY": komma(e["auge"][1]),
            "zielX": komma(e["blick_auf"][0]), "zielY": komma(e["blick_auf"][1])}
    assert klick["felder"] == soll, klick["felder"]


def test_pfeiltasten_schieben_den_punkt(browser):
    """Satz 1, Pfeiltasten: Pfeil hoch in einem leeren Feld setzt den Punkt in die Mitte des
    Bauwerks und schiebt ihn um 0,1 m, mit Umschalt um 1 m; Pfeil runter zurück. Der Punkt im
    Grundriss wandert mit, der Fokus bleibt im Feld."""
    mx = (BBOX[0][0] + BBOX[1][0]) / 2
    my = (BBOX[0][1] + BBOX[1][1]) / 2
    with _Seite(browser) as s:
        tab_bis(s.tab, "zielX")
        taste(s.tab, "ArrowUp")
        assert werte(s.tab)["zielX"] == komma(mx + 0.1), werte(s.tab)
        assert werte(s.tab)["zielY"] == komma(my), werte(s.tab)
        taste(s.tab, "ArrowUp", umschalt=True)
        taste(s.tab, "ArrowUp", umschalt=True)
        taste(s.tab, "ArrowDown")
        assert werte(s.tab)["zielX"] == komma(mx + 2.0), werte(s.tab)
        assert nahe_farbe(pixel(s.tab, *hin(mx + 2.0, my)), GELB)
        assert fokus(s.tab) == "zielX"
        taste(s.tab, "Tab")
        taste(s.tab, "ArrowDown", umschalt=True)
        assert werte(s.tab)["zielY"] == komma(my - 1.0), werte(s.tab)
        assert nahe_farbe(pixel(s.tab, *hin(mx + 2.0, my - 1.0)), GELB)
        assert fokus(s.tab) == "zielY"


def test_falsche_zahl_sagt_grund_und_naechsten_schritt(browser):
    """Design System: Fehler mit Grund und nächstem Schritt. Eine Eingabe, die keine Zahl ist,
    setzt keinen Punkt, das Feld ist als ungültig markiert, und «Standpunkt übernehmen» bleibt
    gesperrt, bis die Zahl stimmt."""
    with _Seite(browser) as s:
        tab_bis(s.tab, "standortX")
        tippe(s.tab, "abc")
        taste(s.tab, "Tab")
        tippe(s.tab, "1,5")
        taste(s.tab, "Tab")
        tippe(s.tab, "2")
        taste(s.tab, "Tab")
        tippe(s.tab, "3")
        lage = s.tab.werte("""(() => ({
            ungueltig: document.getElementById('standortX').getAttribute('aria-invalid'),
            satz: document.getElementById('risseingabesatz').textContent,
            gesperrt: document.getElementById('rissuebernehmen').disabled }))()""")
        assert lage["ungueltig"] == "true", lage
        assert "abc" in lage["satz"] and "zum Beispiel" in lage["satz"], lage
        assert lage["gesperrt"] is True, lage
        for _ in range(3):
            taste(s.tab, "Tab", umschalt=True)
        assert fokus(s.tab) == "standortX"
        for _ in range(3):
            taste(s.tab, "Backspace")
        tippe(s.tab, "-1,25")
        lage = s.tab.werte("""(() => ({
            ungueltig: document.getElementById('standortX').getAttribute('aria-invalid'),
            satz: document.getElementById('risseingabesatz').textContent.trim(),
            gesperrt: document.getElementById('rissuebernehmen').disabled }))()""")
        assert lage["ungueltig"] in (None, "false"), lage
        assert lage["satz"] == "", lage
        assert lage["gesperrt"] is False, lage
        tab_bis(s.tab, "rissuebernehmen")
        taste(s.tab, "Enter")
        (koerper,) = s.einstellungen()
        assert _nahe(koerper["einstellungen"]["auge"], [-1.25, 1.5, 1.6], 1e-9), koerper
        assert _nahe(koerper["einstellungen"]["blick_auf"], [2.0, 3.0, 4.5], 1e-9), koerper


# ---------------------------------------------------------------------------- Satz 2

def test_die_zeigerwahl_wirkt_wie_heute(klick):
    """Satz 2: Zwei echte Klicks und «Standpunkt übernehmen» schicken ``auge`` und
    ``blick_auf`` an derselben Stelle wie bisher (Klick auf ganze Bildschirmpunkte: 0,05 m)."""
    e = klick["koerper"]["einstellungen"]
    assert set(e) == {"auge", "blick_auf"}
    assert _nahe(e["auge"], welt(P1) + [1.6], 0.05), e
    assert _nahe(e["blick_auf"], welt(P2) + [4.5], 0.05), e


def test_die_tab_folge_hat_keine_falle(browser):
    """Satz 2: Tab führt in den Abschnitt, durch die Felder und wieder hinaus; Umschalt+Tab
    ebenso zurück. Pfeiltasten in einem Feld bewegen den Fokus nicht."""
    with _Seite(browser) as s:
        tab_bis(s.tab, "standortX")
        folge = []
        for _ in range(12):
            taste(s.tab, "Tab")
            folge.append(s.tab.werte("""(() => { const a = document.activeElement;
                return [a.id || a.tagName, !!a.closest('#standpunkt')]; })()"""))
        kennungen = [k for k, _ in folge]
        assert kennungen[:3] == ["standortY", "zielX", "zielY"], kennungen
        assert "risszurueck" in kennungen and "augenhoeheRiss" in kennungen, kennungen
        drinnen = [d for _, d in folge]
        assert False in drinnen, f"Tab verlässt den Abschnitt nicht: {folge}"
        erstes_draussen = drinnen.index(False)
        assert all(not d for d in drinnen[erstes_draussen:]), folge
        tab_bis(s.tab, "standortX", hoechstens=200)
        taste(s.tab, "Tab", umschalt=True)
        zurueck = s.tab.werte("!!document.activeElement.closest('#standpunkt')")
        assert zurueck is False, "Umschalt+Tab aus dem ersten Feld bleibt im Abschnitt hängen"
        tab_bis(s.tab, "standortX")
        taste(s.tab, "ArrowUp")
        taste(s.tab, "ArrowDown")
        assert fokus(s.tab) == "standortX"


def test_der_fokusring_ist_zwei_pixel(browser):
    """Design System: Fokusring 2 px an Feldern und Knöpfen des Abschnitts."""
    with _Seite(browser) as s:
        for kennung in ("standortX", "zielY", "risszurueck"):
            tab_bis(s.tab, kennung, hoechstens=200)
            stil = s.tab.werte("""(() => { const c = getComputedStyle(document.activeElement);
                return [c.outlineStyle, c.outlineWidth]; })()""")
            assert stil == ["solid", "2px"], (kennung, stil)


def test_felder_mit_beschrifteten_gruppen_und_komma():
    """Grenzen, im Quelltext: zwei Gruppen mit Legende «Standort» und «Blickziel», Felder mit
    Beschriftung und als Text (Dezimalkomma), nicht als ``type=number``."""
    text = SEITE.read_text(encoding="utf-8")
    anfang = text.index('<section id="standpunkt"')
    abschnitt = text[anfang:text.index("</section>", anfang)]
    assert "<legend>Standort</legend>" in abschnitt
    assert "<legend>Blickziel</legend>" in abschnitt
    for kennung in FELDER:
        assert f'<label for="{kennung}"' in abschnitt, kennung
        stelle = abschnitt.index(f'id="{kennung}"')
        marke = abschnitt[abschnitt.rindex("<input", 0, stelle):abschnitt.index(">", stelle)]
        assert 'type="text"' in marke and 'inputmode="decimal"' in marke, marke


# ---------------------------------------------------------------------------- Runde 2

def text(tab, kennung: str) -> str:
    return tab.werte(f"document.getElementById({kennung!r}).textContent.trim()")


def setze(tab, **eingaben) -> None:
    for kennung, wert in eingaben.items():
        tab_bis(tab, kennung, hoechstens=200)
        for _ in range(len(werte(tab)[kennung])):
            taste(tab, "Backspace")
        tippe(tab, wert)


def uebernimm(tab) -> None:
    tab_bis(tab, "rissuebernehmen", hoechstens=200)
    taste(tab, "Enter")
    tab.warte_auf("/^Standpunkt übernommen/.test(document.getElementById('rissstatus').textContent)")


VIER = {"standortX": "-3,5", "standortY": "-2,25", "zielX": "2,8", "zielY": "1,9"}


@pytest.mark.parametrize("handgriff", ["Pfeil", "Tippen", "Klick", "Zurücksetzen", "Augenhöhe"])
def test_die_bestaetigung_geht_mit_der_naechsten_aenderung(browser, handgriff):
    """Mangel 3 der Gegenlesung: «Standpunkt übernommen» stand weiter da, während die Felder schon
    etwas anderes zeigten als die Mappe."""
    with _Seite(browser) as s:
        setze(s.tab, **VIER)
        uebernimm(s.tab)
        if handgriff == "Pfeil":
            tab_bis(s.tab, "zielX", hoechstens=200)
            taste(s.tab, "ArrowUp", umschalt=True)
        elif handgriff == "Tippen":
            setze(s.tab, zielY="2")
        elif handgriff == "Klick":
            klicke_riss(s.tab, P1)
        elif handgriff == "Zurücksetzen":
            klicke(s.tab, "#risszurueck")
        else:
            tab_bis(s.tab, "augenhoeheRiss", hoechstens=200)
            taste(s.tab, "ArrowUp")
        assert text(s.tab, "rissstatus") == "", handgriff


def test_wer_waehrend_des_speicherns_weiterschiebt_liest_kein_uebernommen(browser):
    with _Seite(browser) as s:
        setze(s.tab, **VIER)
        s.tab.werte("""(() => { const echt = window.fetch; window.fetch = (...a) =>
            String(a[0]).includes('/api/einstellungen')
              ? new Promise((f) => setTimeout(() => f(echt(...a)), 700)) : echt(...a); })()""")
        tab_bis(s.tab, "rissuebernehmen", hoechstens=200)
        taste(s.tab, "Enter")
        tab_bis(s.tab, "zielX", hoechstens=200)
        taste(s.tab, "ArrowUp", umschalt=True)
        (koerper,) = s.einstellungen()
        assert _nahe(koerper["einstellungen"]["blick_auf"][:2], [2.8, 1.9], 1e-9)
        s.tab.warte_auf("/noch nicht übernommen/.test(document.getElementById('rissstatus').textContent)")
        assert werte(s.tab)["zielX"] == "3,80"
        assert not text(s.tab, "rissstatus").startswith("Standpunkt übernommen")


def test_ein_klick_auf_den_standort_laesst_das_getippte_blickziel_stehen(browser):
    """Mangel 4: Zuerst das Blickziel tippen, dann den Standort klicken, wie es die Anleitung sagt."""
    with _Seite(browser) as s:
        setze(s.tab, zielX="2,8", zielY="1,9")
        klicke_riss(s.tab, P1)
        w = werte(s.tab)
        assert (w["zielX"], w["zielY"]) == ("2,8", "1,9") and w["standortX"], w
        assert s.tab.werte("document.getElementById('rissuebernehmen').disabled") is False
        # Beide stehen; ein Standort-Feld leeren und klicken setzt wieder nur den Standort.
        setze(s.tab, standortX="")
        klicke_riss(s.tab, P2)
        w = werte(s.tab)
        assert (w["zielX"], w["zielY"]) == ("2,8", "1,9") and w["standortX"], w
        klicke(s.tab, "#rissuebernehmen")
        (koerper,) = s.einstellungen()
        assert _nahe(koerper["einstellungen"]["blick_auf"][:2], [2.8, 1.9], 1e-9), koerper
        assert _nahe(koerper["einstellungen"]["auge"][:2], welt(P2), 0.05), koerper


def test_ein_halb_getipptes_blickziel_und_sein_fehler_ueberstehen_den_klick(browser):
    with _Seite(browser) as s:
        setze(s.tab, zielX="abc")
        klicke_riss(s.tab, P1)
        assert werte(s.tab)["zielX"] == "abc" and werte(s.tab)["standortX"]
        assert "abc" in text(s.tab, "risseingabesatz")


def _farbe_zu_sehen(tab, farbe) -> bool:
    return tab.werte("""(() => { const c = document.getElementById('riss');
        const d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data; let n = 0;
        for (let i = 0; i < d.length; i += 4)
          if (Math.abs(d[i] - %d) < 12 && Math.abs(d[i+1] - %d) < 12 && Math.abs(d[i+2] - %d) < 12) n++;
        return n > 60; })()""" % farbe)


@pytest.mark.parametrize("ort", [("0", "-20"), ("0", "35"), ("-60", "0"), ("70", "-30")])
def test_ein_punkt_ausserhalb_bleibt_im_grundriss_zu_sehen(browser, ort):
    """Mangel 5: Standort 0 / -20 war gesetzt, aber nirgends zu sehen."""
    with _Seite(browser) as s:
        setze(s.tab, standortX=ort[0], standortY=ort[1])
        assert _farbe_zu_sehen(s.tab, GRUEN), ort
        assert text(s.tab, "risseingabesatz") == ""
        # Der Klick trifft auch im weiteren Ausschnitt die Stelle, auf die man zeigt: die Mitte.
        klicke_riss(s.tab, (RISS_B / 2, RISS_H / 2))
        w = werte(s.tab)
        mitte = [(BBOX[0][i] + BBOX[1][i]) / 2 for i in (0, 1)]
        assert _nahe([float(w[k].replace(",", ".")) for k in ("zielX", "zielY")], mitte, 0.3), w
        assert _farbe_zu_sehen(s.tab, GELB)


def test_ein_punkt_weit_weg_sagt_dass_er_nicht_zu_sehen_ist(browser):
    """Ein Tippfehler um den Faktor tausend soll das Haus nicht zum Fleck machen."""
    with _Seite(browser) as s:
        setze(s.tab, standortX="0", standortY="-2000")
        satz = text(s.tab, "risseingabesatz")
        assert "Standort" in satz and "2000 m" in satz and "nicht zu sehen" in satz, satz
        setze(s.tab, standortY="-3", zielX="2", zielY="1")
        assert text(s.tab, "risseingabesatz") == ""
        assert nahe_farbe(pixel(s.tab, *hin(0, -3)), GRUEN), "der Ausschnitt ist der gewohnte"


def test_uebernommene_punkte_gelten_nicht_als_offene_eingabe(browser):
    """Die Punkte bleiben nach dem Übernehmen stehen. Setzt danach ein anderes Fenster den Standpunkt,
    zeigt die Seite nicht mehr die alten."""
    with _Seite(browser) as s:
        setze(s.tab, **VIER)
        uebernimm(s.tab)
        assert werte(s.tab)["zielX"] == "2,8"
        assert s.tab.werte("riss.gespeichert !== null") is True
        s.tab.werte("""(() => { const echt = window.fetch; window.fetch = async (...a) => {
            const r = await echt(...a); if (!String(a[0]).includes('/api/projekt')) return r;
            const d = await r.json(); d.einstellungen = {...d.einstellungen, auge: [9, 9, 1.6],
              blick_auf: [0, 0, 4.5]}; return new Response(JSON.stringify(d)); }; })()""")
        s.tab.werte("laden()")
        s.tab.warte_auf("document.getElementById('standortX').value === ''")
        assert text(s.tab, "rissstatus") == ""


# ---------------------------------------------------------------------------- Satz 3

def test_bildbelege(browser, tmp_path):
    """Satz 3: Bildbelege mit sichtbarem Fokus in 1024 x 640 und 1440 x 900. Zuerst der Fokus
    auf dem ersten Bedienteil des Abschnitts (läuft auch auf dem Stand vor A0850), dann der
    Fokus auf «Standpunkt übernehmen», nachdem Standort und Blickziel nur mit der Tastatur
    gesetzt sind. Abgelegt unter ``tmp_path`` (mit ``--basetemp`` an einen festen Ort), als
    WebP verlustfrei, wenn Pillow da ist, sonst als PNG."""
    try:
        from PIL import Image
    except ImportError:  # pragma: no cover - je nach Umgebung
        Image = None

    def ablegen(tab, name: str) -> Path:
        roh = tmp_path / f"{name}.png"
        tab.bild(roh)
        assert roh.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n", name
        if Image is None:
            return roh
        ziel = tmp_path / f"{name}.webp"
        with Image.open(roh) as bild:
            bild.save(ziel, "WEBP", lossless=True, quality=100, method=6)
        roh.unlink()
        return ziel

    nur_abschnitt = """(() => { for (const s of document.querySelectorAll('body > header, main > section'))
        if (s.id !== 'standpunkt') s.style.display = 'none'; scrollTo(0, 0); return true; })()"""
    for breite, hoehe in ((1024, 640), (1440, 900)):
        with _Seite(browser, breite, hoehe) as s:
            s.tab.werte(nur_abschnitt)
            taste(s.tab, "Tab")
            for _ in range(60):
                if s.tab.werte("!!document.activeElement.closest('#standpunkt')"):
                    break
                taste(s.tab, "Tab")
            ablegen(s.tab, f"standpunkt-{breite}x{hoehe}-fokus-erstes")
            tab_bis(s.tab, "standortX")
            for kennung, wert in zip(FELDER, ("-3,5", "-2,25", "2,8", "1,9")):
                tab_bis(s.tab, kennung)
                tippe(s.tab, wert)
            tab_bis(s.tab, "rissuebernehmen")
            s.tab.werte("scrollTo(0, 0)")
            ablegen(s.tab, f"standpunkt-{breite}x{hoehe}-fokus-uebernehmen")
