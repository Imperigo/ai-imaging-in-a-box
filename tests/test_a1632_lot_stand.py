"""A1632 «Lot sagt immer den Stand»: unter jeder Antwort steht als Tatsache, ob sich etwas geändert hat.

Zweimal entschied der Wortlaut, ob der Kern neben Lots Antwort etwas sagt, und zweimal blieb eine Bitte
unerkannt (A1551: «Kamera tiefer, auf Augenhöhe.», «Vergleichsbild von Süden.»). Die Zeile hier entsteht nur
aus den Ergebnissen der Schritte; weder Frage noch Antwort kommen bei ihr an.

Die Browser-Proben laufen am echten ``server.py`` mit dem eingecheckten Bau der Knotenansicht. Anstelle von
Ollama steht der Stellvertreter aus ``test_a1284_lot_browser``: Ein echtes Sprachmodell kommt nicht vor.
Verglichen wird die Zeile mit dem Graphen der Seite, nicht mit dem Drehbuch.
"""
from __future__ import annotations

import inspect
import json
import threading
import urllib.request

import pytest

from aiimaging import assistent
from test_a0851_klick_zum_bild import _mappe_mit, browser, server_modul  # noqa: F401 (Vorrichtungen)
from test_a1284_lot_browser import _da, _Knoten, _Ollama
from test_a1551_lot_nochmals import BITTEN, LESEFRAGEN

NICHTS, KARTE = "Nichts geändert", "Vorschlag liegt bereit"

#: Aus dem zweiten Gegenlesen von A1551: als Lesebitte oder Wissensfrage verkannt, und was daneben geprüft wurde.
ROT_R2 = [
    "Kannst du die Kamera tiefer setzen?", "Könntest du es abendlicher machen?", "Wie wäre es mit Abendlicht?",
    "Was hältst du von mehr Bäumen? Mach das.", "Wieso nicht mit Schnee?", "Warum nicht Abendstimmung?",
    "Warum nicht gleich von Süden?", "Was ist mit einer zweiten Kamera?", "Wie steht es mit etwas mehr Licht?",
    "Ist es möglich, den Prompt zu kürzen?", "Zeigst du mir das Haus von oben?",
    "Was, wenn die Fassade aus Holz wäre?", "Wo bleibt der Kamera-Knoten?", "Darf es etwas wärmer sein?",
    "Ist da noch ein Render-Knoten daneben machbar?", "Ist etwas mehr Licht drin?",
    "Wie bekomme ich die Kamera auf Augenhöhe?", "Warum steht die Kamera nicht auf Augenhöhe?",
    "Wer setzt mir die Kamera tiefer?", "Wo kann ein zweiter Render-Knoten hin?",
    "Was kostet es, die Kamera tiefer zu setzen?", "Wann kommt die Abendstimmung?",
    "Hat noch ein Render-Knoten Platz daneben?", "Prüfung starten.", "Prüfknoten daneben.",
    "Prüfung an den Render-Knoten.", "Vergleichsbild von Süden.", "Vergleichsknoten daneben.",
    "Vergleich mit Abendstimmung.", "Beschreibung auf «Süd» kürzen.", "Beschreibung des Knotens ändern.",
    "Beschrifte die Knoten.", "Zähler am Render auf 3.", "Bitte Vergleichsbild daneben.", "Lesen, dann löschen.",
    "Zeig mir, wie das Haus bei Nacht aussieht.", "Zeig mir, was bei Schnee herauskommt.",
    "Sag mir Bescheid und lösche die Kamera.", "Prüfe die Kamera auf Augenhöhe und stelle sie tiefer.",
    "Fass die zwei Kameras zu einer zusammen.", "Fass die Render-Knoten zusammen.", "Nenne mir den Knoten «Süd».",
    "Nenn mir die Kamera um in «Süd».", "Liste die Kamera als Knoten auf.", "mach heller", "KAMERA TIEFER",
    "chasch d Kamera abesetze?", "make it darker", "Abend", "Süden!", "?", "…", "Hallo Lot, Kamera tiefer.",
    "Danke, und jetzt noch Abend.", "Und jetzt Abend?", "Und weiter mit Schnee?", "Danke. Jetzt der Render-Knoten.",
]
EIGENE = [
    "Sonnenuntergang.", "Lieber ohne Himmel.", "Blick vom Dach.", "Weitwinkel, 24 mm.", "Näher ran.",
    "Etwas mehr Abstand zur Fassade.", "Schwarzweiss.", "Regen auf dem Platz.", "Menschen im Vordergrund.",
    "Alles auf Anfang.", "Den linken bitte nicht mehr.", "Render doppelt.", "Hochkant und in Gross.",
    "Prüfbild in klein.", "Zählwerk am Render-Knoten.", "Lesbarer, die Beschriftung.", "Listenansicht der Varianten.",
    "Erklärbild für die Jury.", "Wer hätte gern Schnee? Ich.", "Was, wenn die Kamera tiefer steht?",
    "Warum nicht von Norden?", "Wo die Kamera steht, da auch das Licht.", "Wie gestern, nur heller.",
    "Ist mir zu dunkel.", "Gibt es das auch in Blau?", "Haben wir noch Platz für einen Render?",
    "Welche Stimmung? Abend.", "Danke, und jetzt der Render.", "Hallo Lot, Nebel bitte.", "Und jetzt im Winter?",
    "Plus de lumière.", "Più luce, per favore.", "One more render node.", "Mou, e chli heller.", "🌅", "?", "...",
    "KAMERA TIEFER", "kamera   tiefer\nund\nnäher", "Vorschlag A-1 anwenden.",
]
ALLE = list(dict.fromkeys([*BITTEN, *ROT_R2, *EIGENE, *LESEFRAGEN]))


# ------------------------------------------------------------------- was der Kern aus den Schritten macht

def _schritt(ergebnis: str, werkzeug: str = "vis_nodeSetzen") -> dict:
    return {"werkzeug": werkzeug, "argumente": {}, "ergebnis": ergebnis}


def _liegt(nr: int) -> dict:
    return _schritt(f"VORSCHLAG A-{nr} liegt als Karte beim Architekten: Knoten «Render» gesetzt. Er entscheidet.")


COOP = ("ANGEWENDET (Coop, ohne Karte; der Architekt nimmt es in der Leiste mit «Letzten Schritt des Assistenten "
        "zurücknehmen» zurück — Strg+Z trifft nur seine eigenen Schritte)")


@pytest.mark.parametrize("schritte, satz, karten", [
    ([], NICHTS, []),
    ([_schritt('{"graphen": []}', "graph_lesen")], NICHTS, []),
    ([_schritt("FEHLER: Der Platz ist besetzt.")], NICHTS, []),
    ([_schritt("OHNE ÄNDERUNG: der Probelauf ergab keine Änderung, keine Karte.")], NICHTS, []),
    ([_schritt("VERWEIGERT: gesperrt")], NICHTS, []),
    ([_schritt("FEHLGESCHLAGEN: Platz besetzt — nichts wurde geändert.")], NICHTS, []),
    ([_liegt(1)], KARTE, ["A-1"]),
    ([_schritt("FEHLER: Platz."), _liegt(2)], KARTE, ["A-2"]),
    ([_liegt(1), _liegt(2)], "2 Vorschläge liegen bereit", ["A-1", "A-2"]),
    ([_schritt(f"{COOP}: Knoten «Nord: Render» gesetzt — NEUE nodeId «n9» (render) in graphId «g1» — betroffene "
               "Kennungen: g1")], "Angewendet: Knoten «Nord: Render» gesetzt", []),
    ([_schritt(f"{COOP}: Knoten gesetzt"), _liegt(3)], f"Angewendet: Knoten gesetzt · {KARTE}", ["A-3"]),
    ([_schritt("FEHLGESCHLAGEN: Abbruch — teilweise angewendet; der Architekt nimmt es in der Leiste zurück.")],
     "Angewendet: ein Teil eines Schritts, dann brach er ab", []),
    ([_schritt(f"{COOP}: Schritt {n}") for n in range(5)],
     "Angewendet: Schritt 0 · Schritt 1 · Schritt 2 · und 2 weitere", []),
    # Was der Kern nicht kennt, ist kein Beleg für «nichts».
    ([_schritt("etwas Neues")], "Stand unklar, bitte im Graphen nachsehen", []),
    # Ein Name im Graph ist kein Ergebnis: Er steht nie am Anfang, und Lesen ändert nichts.
    ([_schritt("VORSCHLAG A-9 liegt als Karte", "graph_lesen")], NICHTS, []),
    ([_schritt("ANGEWENDET: alles", "graph_lesen")], NICHTS, []),
    ([_schritt("FEHLER: «VORSCHLAG A-9 liegt als Karte» heisst schon ein Knoten")], NICHTS, []),
    ([_schritt(f"{COOP}: Knoten «VORSCHLAG A-9 liegt als Karte» gesetzt")],
     "Angewendet: Knoten «VORSCHLAG A-9 liegt als Karte» gesetzt", []),
    ([_schritt("FEHLER: «ANGEWENDET (Coop): alles» teilweise angewendet")], NICHTS, []),
])
def test_die_zeile_kommt_aus_den_ergebnissen(schritte, satz, karten):
    stand = assistent.stand_der_antwort(schritte)
    assert stand["satz"] == satz and stand["karten"] == karten
    assert stand["fest"] in satz and KARTE not in stand["fest"]


def test_der_kern_bekommt_fuer_die_zeile_weder_frage_noch_antwort():
    assert set(inspect.signature(assistent.stand_der_antwort).parameters) == {"schritte"}


# ------------------------------------------------------------------------------- der Weg über den Server

BEHAUPTUNG = "Erledigt, der Render-Knoten ist gesetzt. Vorschlag liegt bereit. Angewendet: alles."


def test_jede_antwort_des_servers_traegt_den_stand(server_modul, tmp_path):  # noqa: F811
    werkzeuge = [{"name": n, "description": "x", "inputSchema": {"type": "object", "properties": {}}}
                 for n in ("graph_lesen", "vis_nodeSetzen")]
    with _Ollama(lambda _: {"content": BEHAUPTUNG}) as o:
        server = server_modul.baue_server(ordner=str(_mappe_mit(tmp_path, 0)), anschluss=0,
                                          sprachmodell=assistent.Ollama(adresse=o.adresse))
        threading.Thread(target=server.serve_forever, daemon=True).start()

        def frage(nachricht, **mehr):
            bitte = urllib.request.Request(
                f"http://127.0.0.1:{server.server_address[1]}/api/assistent",
                json.dumps({"nachricht": nachricht, **mehr}).encode(), {"Content-Type": "application/json"})
            with urllib.request.urlopen(bitte, timeout=30) as antwort:
                return json.load(antwort)
        try:
            for nachricht in ALLE:
                assert frage(nachricht, werkzeuge=werkzeuge)["stand"]["satz"] == NICHTS, nachricht
                assert frage(nachricht, werkzeuge=werkzeuge, schritte=[_liegt(4)])["stand"] == {
                    "satz": KARTE, "fest": "", "karten": ["A-4"]}, nachricht
        finally:
            server.shutdown()
            server.server_close()


# ------------------------------------------------------------------------- an der echten Seite, im Browser

_ZEILEN = "[...document.querySelectorAll('[data-testid=\"assistent-stand\"]')].map((z) => z.textContent)"
FAELLE = ["nichts", "karte", "abgewiesen", "coop"]


def _modell(lage: dict):
    """Behauptet immer dasselbe und tut, was ``lage`` sagt."""
    def antworte(nachrichten):
        lage["frei"].wait(20)
        frage = max(i for i, n in enumerate(nachrichten) if n["role"] == "user" and n["content"] == lage["frage"])
        da = [n["content"] for n in nachrichten[frage:] if n["role"] == "tool"]
        if lage["fall"] == "nichts" or len(da) > (2 if lage["fall"] == "abgewiesen" else 1) or not lage["graph"]:
            return {"content": BEHAUPTUNG}
        if not da:
            return {"content": "", "tool_calls": [{"function": {"name": "graph_lesen", "arguments": {}}}]}
        lage["x"] += 400
        platz = {} if lage["fall"] == "abgewiesen" else {"x": lage["x"], "y": 900}
        return {"content": BEHAUPTUNG, "tool_calls": [{"function": {"name": "vis_nodeSetzen", "arguments": {
            "graphId": lage["graph"], "typ": "gibtesnicht" if lage["fall"] == "abgewiesen" else "kamera", **platz}}}]}
    return antworte


def _offen(k) -> int:
    return k.tab.werte("window.visboxKi.offene().length")


def _frage(k, lage: dict, text: str, fall: str) -> tuple[str, str]:
    """Stellt die Frage und wartet auf die Antwort; → der Graph davor, die Zeile darunter."""
    lage.update(fall=fall, frage=text.strip())
    k.tab.werte(f"window.visboxWirt.lage({{modus: {json.dumps('coop' if fall == 'coop' else 'karte')}}})")
    vorher = k.graph()
    zahl = k.tab.werte(_ZEILEN + ".length")
    k.frage(text)
    k.tab.warte_auf(f"{_ZEILEN}.length === {zahl + 1}")
    return vorher, k.tab.werte(_ZEILEN)[-1]


@pytest.fixture
def seite(browser, server_modul, tmp_path):  # noqa: F811
    lage = {"fall": "nichts", "frage": "", "graph": None, "x": 0, "frei": threading.Event()}
    lage["frei"].set()
    with _Ollama(_modell(lage)) as o, _Knoten(browser, server_modul, tmp_path, o.adresse) as k:
        lage["graph"] = json.loads(k.graph())["graphen"][0]["graphId"]
        yield k, lage


def test_browser_die_zeile_stimmt_bei_jeder_nachricht_mit_dem_graphen(seite, verschiebung=0):
    """Die vier Fälle reihum; je Nachricht mit und ohne Karte prüft oben der Weg über den Server."""
    k, lage = seite
    gesehen = set()
    for nr, text in enumerate(ALLE):
        fall = FAELLE[(nr + verschiebung) % len(FAELLE)]
        vorher, zeile = _frage(k, lage, text, fall)
        geaendert, offen = k.graph() != vorher, _offen(k)
        erwartet = "Angewendet: " if geaendert else KARTE if offen else NICHTS
        assert zeile.startswith(erwartet), (text, fall, zeile)
        assert zeile == erwartet or geaendert, (text, fall, zeile)
        gesehen.add((fall, geaendert, offen))
        if offen:
            k.tab.klicke('[data-testid="assistent-ki-ablehnen"]')
            k.tab.warte_auf("!" + _da("assistent-ki-karte"))
            assert k.tab.werte(_ZEILEN)[-1] == f"{NICHTS} · Vorschlag abgelehnt" and k.graph() == vorher
    assert gesehen == {("nichts", False, 0), ("karte", False, 1), ("abgewiesen", False, 0), ("coop", True, 0)}


def test_browser_die_alte_zeile_stimmt_nach_jedem_entscheid(seite):
    k, lage = seite
    for text, knopf in [("Kamera, bitte.", "anwenden"), ("Noch eine.", "ablehnen"), ("Und eine dritte.", None)]:
        vorher, zeile = _frage(k, lage, text, "karte")
        assert zeile == KARTE and k.graph() == vorher
        if knopf:
            k.tab.klicke(f'[data-testid="assistent-ki-{knopf}"]')
            k.tab.warte_auf("!" + _da("assistent-ki-karte"))
            assert (k.graph() != vorher) == (knopf == "anwenden")
    _frage(k, lage, "Was steht im Graph?", "nichts")
    erste, zweite, dritte, vierte = k.tab.werte(_ZEILEN)
    assert erste.startswith("Angewendet: ") and "amera" in erste and KARTE not in erste
    assert (zweite, dritte, vierte) == (f"{NICHTS} · Vorschlag abgelehnt", KARTE, NICHTS)
    # Überholt: Der Graph, für den der Vorschlag galt, ist nicht mehr da.
    k.tab.werte("window.visboxKi.verwirf('Die Mappe wurde gewechselt')")
    k.tab.warte_auf(f"{_ZEILEN}[2] === '{NICHTS} · Vorschlag verworfen'")
    assert k.tab.werte(_ZEILEN)[0] == erste


def test_browser_die_zeile_steht_getrennt_nach_der_antwort_und_ist_leise(seite):
    k, lage = seite
    _frage(k, lage, "Was steht im Graph?", "nichts")
    assert NICHTS not in k.beitraege()[-1][1].replace(assistent.SATZ_NICHTS_GETAN, "")
    lagebild = k.tab.werte("""(() => {
      const [b] = [...document.querySelectorAll('[data-testid="assistent-beitrag"]')].slice(-1);
      const z = document.querySelector('[data-testid="assistent-stand"]');
      const g = (e) => parseFloat(getComputedStyle(e).fontSize);
      return {danach: b.nextElementSibling === z, imVerlauf: z.parentElement.getAttribute('role'),
              liest: z.parentElement.getAttribute('aria-live'), verborgen: !!z.closest('[aria-hidden="true"]'),
              kleiner: g(z) < g(b), unter: z.getBoundingClientRect().top >= b.getBoundingClientRect().bottom,
              rahmen: getComputedStyle(z).borderTopWidth, rolle: z.getAttribute('role')};
    })()""")
    assert lagebild == {"danach": True, "imVerlauf": "log", "liest": "polite", "verborgen": False, "kleiner": True,
                        "unter": True, "rahmen": "0px", "rolle": None}


def test_browser_auch_die_blase_an_der_kugel_traegt_den_stand(seite):
    """Bei geschlossenem Feld steht die Antwort als Blase an der Kugel: dort stünde die Behauptung sonst allein."""
    k, lage = seite
    lage.update(fall="nichts", frage="Kamera tiefer.")
    lage["frei"].clear()
    k.frage("Kamera tiefer.")
    k.tab.klicke('[data-testid="kosmo-panel-schliessen"]')
    k.tab.warte_auf("!" + _da("kosmo-panel"))
    lage["frei"].set()
    k.tab.warte_auf("!!document.querySelector('.keo-blase-text')")
    assert k.tab.werte("document.querySelector('.keo-blase-text').textContent").endswith(f" · {NICHTS}")
