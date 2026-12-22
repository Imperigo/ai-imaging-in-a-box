"""A1284 «Lot im Browser»: der Assistent antwortet in der Knotenansicht ohne Mac-App.

Bis hierhin sagte das Gesprächsfeld im Browser: «Den Assistenten fragst du in der Visbox-App am
Mac.» Der Weg am Server (``POST /api/assistent``) bestand, gerufen hat ihn nur die App.

Geprüft wird am echten ``server.py`` mit dem eingecheckten Bau der Knotenansicht in Chromium ohne
Kopf. Anstelle von Ollama steht ein **Stellvertreter**, der dessen drei Wege spricht
(``/api/tags``, ``/api/ps``, ``/api/chat``); der Kern spricht mit ihm wie mit dem echten. Beide
hören nur auf 127.0.0.1, und jede Probe hält fest, dass die Seite niemanden sonst fragte.

Chromium wird wie in ``test_a0851_klick_zum_bild.py`` über das DevTools-Protokoll gesteuert (keine
neue Abhängigkeit, E8); ohne Chromium überspringen die Browser-Proben, die übrigen laufen.
"""
from __future__ import annotations

import json
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from aiimaging import assistent
from test_a0851_klick_zum_bild import _mappe_mit, browser, server_modul  # noqa: F401 (Vorrichtungen)

WURZEL = Path(__file__).resolve().parents[1]
MODUL = WURZEL / "kosmovis" / "apps" / "visbox-knoten" / "src" / "assistent-browser.ts"
SATZ_NUR_IN_DER_APP = "in der Visbox-App am Mac"


# ============================================================ der Stellvertreter für Ollama

class _Ollama:
    """Spricht wie Ollama, auf 127.0.0.1. ``antworte(nachrichten)`` gibt die Botschaft zurück."""

    def __init__(self, antworte=None, modelle=(assistent.VORGABE_MODELL,)):
        self.modelle = list(modelle)
        self.fragen: list[dict] = []
        ich = self

        class Weg(BaseHTTPRequestHandler):
            def _sende(self, wert):
                roh = json.dumps(wert).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(roh)))
                self.end_headers()
                self.wfile.write(roh)

            def do_GET(self):  # noqa: N802
                self._sende({"models": [{"name": m} for m in ich.modelle]
                             if self.path == "/api/tags" else []})

            def do_POST(self):  # noqa: N802
                rumpf = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if self.path != "/api/chat":
                    return self._sende({})
                ich.fragen.append(rumpf)
                self._sende({"message": antworte(rumpf["messages"])})

            def log_message(self, *_):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Weg)
        self.adresse = f"http://127.0.0.1:{self.server.server_address[1]}"

    def __enter__(self):
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *_):
        self.server.shutdown()
        self.server.server_close()


def _verschiebt_den_ersten_knoten(nachrichten):
    """Liest den Graph, schlägt dann vor, seinen ersten Knoten zu verschieben, und sagt es."""
    ergebnisse = [n["content"] for n in nachrichten if n["role"] == "tool"]
    if not ergebnisse:
        return {"content": "", "tool_calls": [
            {"function": {"name": "graph_lesen", "arguments": {}}}]}
    if len(ergebnisse) == 1:
        # Der Kern kürzt lange Ergebnisse, darum wird wie von einem Modell der Text gelesen.
        graph, knoten = (re.search(rf'"{feld}":\s*"([^"]+)"', ergebnisse[0]).group(1)
                         for feld in ("graphId", "nodeId"))
        return {"content": "Ich rücke den Knoten zur Seite.", "tool_calls": [
            {"function": {"name": "vis_nodeSchieben", "arguments": {
                "graphId": graph, "nodeId": knoten, "x": 1234, "y": 567}}}]}
    return {"content": "Der Vorschlag liegt als Karte bei dir."}


# ================================================================ die Knotenansicht im Browser

class _Knoten:
    """Der echte Server mit dem Stellvertreter und ein Tab mit ``/knoten/``."""

    def __init__(self, browser, server_modul, ort: Path, adresse_ollama: str,  # noqa: F811
                 groesse=(1280, 800)):
        self.browser, self.groesse = browser, groesse
        self.server = server_modul.baue_server(
            ordner=str(_mappe_mit(ort, 0)), anschluss=0,
            sprachmodell=assistent.Ollama(adresse=adresse_ollama))
        self.bestellt: list[str] = []
        echt, bestellt = self.server.RequestHandlerClass.do_POST, self.bestellt

        def mitgeschrieben(anfrage):
            bestellt.append(anfrage.path.split("?")[0])
            return echt(anfrage)

        self.server.RequestHandlerClass.do_POST = mitgeschrieben
        self.ursprung = f"http://127.0.0.1:{self.server.server_address[1]}"

    def __enter__(self):
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.tab, self.kennung = self.browser.neuer_tab()
        self.tab.fenster(*self.groesse)
        self.tab.gehe(self.ursprung + "/knoten/")
        self.tab.warte_auf("!!document.querySelector('[data-testid=\"kosmo-eck-orb\"]')"
                           " && window.visboxKi && " + _GRAPH + " !== null", frist=30)
        # Steht nach einem Neuladen nicht mehr da: so hält eine Probe fest, dass keines geschah.
        self.tab.werte("window.__nicht_neu_geladen = true")
        self.tab.klicke('[data-testid="kosmo-eck-orb"]')
        self.tab.warte_auf(_da("kosmo-panel"))
        return self

    def __exit__(self, art, *_):
        try:
            if art is None:
                fremd = [u for u in self.tab.werte(
                    "performance.getEntriesByType('resource').map((e) => e.name)")
                    if not u.startswith((self.ursprung + "/", "data:", "blob:"))]
                assert fremd == [], f"die Seite fragte jemand anderen: {fremd}"
        finally:
            self.browser.schliesse_tab(self.tab, self.kennung)
            self.server.shutdown()
            self.server.server_close()

    def text(self, testid: str) -> str:
        return self.tab.werte(
            f"(document.querySelector('[data-testid=\"{testid}\"]') || {{}}).textContent || ''")

    def beitraege(self) -> list[list[str]]:
        return self.tab.werte("[...document.querySelectorAll('[data-testid=\"assistent-beitrag\"]')]"
                              ".map((b) => [b.dataset.von, b.textContent])")

    def frage(self, text: str) -> None:
        self.tab.warte_auf(_da("kosmo-input"))
        self.tab.klicke('[data-testid="kosmo-input"]')
        self.tab.rufe("Input.insertText", text=text)
        self.tab.taste_enter()

    def graph(self) -> str:
        return self.tab.werte(_GRAPH)

    def bildauftraege(self) -> list[str]:
        return [w for w in self.bestellt if w not in ("/api/assistent", "/knoten/graph")]


def _da(testid: str) -> str:
    return f"!!document.querySelector('[data-testid=\"{testid}\"]')"


#: Der Graph der Seite als Text, gelesen wie ihn jedes Werkzeug liest; ``null``, solange keiner da ist.
_GRAPH = """(() => {
  const r = window.visboxKi.rufe({kennung: 'PROBE', werkzeug: 'graph_lesen', argumente: {}});
  return r.sofort.daten.graphen.length ? r.sofort.text : null;
})()"""


# ------------------------------------------------------------------------------------ Satz 1

def test_eine_frage_wird_im_browser_beantwortet(browser, server_modul, tmp_path):  # noqa: F811
    with _Ollama(lambda _: {"content": "Der Graph beginnt beim Modell."}) as o, \
            _Knoten(browser, server_modul, tmp_path, o.adresse) as k:
        assert SATZ_NUR_IN_DER_APP not in k.text("kosmo-panel"), k.text("kosmo-panel")
        k.frage("Womit beginnt der Graph?")
        k.tab.warte_auf("document.querySelectorAll('[data-testid=\"assistent-beitrag\"]')"
                        ".length === 2")
        assert k.beitraege() == [["mensch", "Womit beginnt der Graph?"],
                                 ["assistent", "Der Graph beginnt beim Modell."]]
        assert SATZ_NUR_IN_DER_APP not in k.text("kosmo-panel")
        # DIE FALLE: Ohne Werkzeuge läse der Server die Mappe vom Start. Sie gehen immer mit, und
        # Blick und Maus sind nicht darunter.
        namen = {w["function"]["name"] for w in o.fragen[0]["tools"]}
        assert {"graph_lesen", "vis_nodeSetzen"} <= namen
        assert not {n for n in namen if n.startswith("visbox_")}


# ------------------------------------------------------------------------------------ Satz 2

class _MitKennung:
    """Der Browser, dessen Zufall jeder Kennung im Graph «1234» gibt (A1409)."""

    def __init__(self, browser):  # noqa: F811
        self.browser, self.schliesse_tab = browser, browser.schliesse_tab

    def neuer_tab(self):
        tab, kennung = self.browser.neuer_tab()
        tab.rufe("Page.enable")
        tab.rufe("Page.addScriptToEvaluateOnNewDocument",
                 source="Math.random = () => parseInt('1234', 36) / 36 ** 4;")
        return tab, kennung


def _orte(graph: str) -> list[tuple]:
    """Wo die Knoten stehen: die Felder, nicht der Text. In einer Kennung kann jede Ziffernfolge vorkommen."""
    return [(n["x"], n["y"]) for g in json.loads(graph)["graphen"] for n in g["knoten"]]


@pytest.mark.parametrize("zufall", [False, True], ids=["", "Kennung mit 1234"])
@pytest.mark.parametrize("knopf", ["anwenden", "ablehnen"])
def test_ein_vorschlag_liegt_als_karte_und_aendert_erst_nach_anwenden(
        browser, server_modul, tmp_path, knopf, zufall):  # noqa: F811
    browser = _MitKennung(browser) if zufall else browser
    with _Ollama(_verschiebt_den_ersten_knoten) as o, \
            _Knoten(browser, server_modul, tmp_path, o.adresse) as k:
        vorher = k.graph()
        assert not zufall or re.search(r'"nodeId":"[^"]*1234', vorher), "die Kennung ist nicht nachgestellt"
        assert (1234, 567) not in _orte(vorher)
        k.frage("Schieb den ersten Knoten zur Seite.")
        k.tab.warte_auf(_da("assistent-ki-karte"))
        k.tab.warte_auf("document.querySelectorAll('[data-testid=\"assistent-beitrag\"]')"
                        ".length === 2")
        assert k.graph() == vorher, "der Graph änderte sich vor «Anwenden»"
        assert re.search(r"VORSCHLAG A-\d+ liegt als Karte", json.dumps(
            o.fragen[-1]["messages"], ensure_ascii=False)), "das Modell hörte nichts von der Karte"
        k.tab.klicke(f'[data-testid="assistent-ki-{knopf}"]')
        k.tab.warte_auf("!" + _da("assistent-ki-karte"))
        if knopf == "anwenden":
            assert _orte(k.graph()) == [(1234, 567), *_orte(vorher)[1:]]
        else:
            assert k.graph() == vorher
        assert k.bildauftraege() == []


def test_im_kleinsten_fenster_steht_die_karte_samt_knoepfen_im_bild(
        browser, server_modul, tmp_path):  # noqa: F811
    """1024x640 ist das kleinste voll bedienbare Fenster: Der Verlauf ist dort niedriger als Frage,
    Antwort und Karte zusammen, «Anwenden» lag darum unter dem Eingabefeld."""
    with _Ollama(_verschiebt_den_ersten_knoten) as o, \
            _Knoten(browser, server_modul, tmp_path, o.adresse, (1024, 640)) as k:
        k.frage("Schieb den ersten Knoten zur Seite.")
        k.tab.warte_auf("document.querySelectorAll('[data-testid=\"assistent-beitrag\"]')"
                        ".length === 2")
        for knopf in ("anwenden", "ablehnen"):
            k.tab.warte_auf(f"""(() => {{
              const e = document.querySelector('[data-testid="assistent-ki-{knopf}"]');
              const r = e.getBoundingClientRect();
              return [2, r.height - 2].every((y) =>
                e.contains(document.elementFromPoint(r.x + r.width / 2, r.y + y)));
            }})()""", frist=3)


# ------------------------------------------------------------------------------------ Satz 3

def test_laeuft_ollama_nicht_steht_der_naechste_schritt_im_feld(
        browser, server_modul, tmp_path):  # noqa: F811
    with _Ollama() as o:
        adresse = o.adresse  # danach hört dort niemand mehr
    with _Knoten(browser, server_modul, tmp_path, adresse) as k:
        k.tab.warte_auf("/Ollama/.test((document.querySelector('[data-testid=\"assistent-sperre\"]')"
                        " || {}).textContent)")
        satz = k.text("assistent-sperre")
        assert "Starte Ollama am Heim-PC" in satz, satz
        assert SATZ_NUR_IN_DER_APP not in satz
        assert not k.tab.werte(_da("kosmo-input"))


def test_fehlt_das_modell_steht_sein_name_und_das_feld_kommt_ohne_neuladen(
        browser, server_modul, tmp_path):  # noqa: F811
    with _Ollama(modelle=()) as o, _Knoten(browser, server_modul, tmp_path, o.adresse) as k:
        k.tab.warte_auf("/ollama pull/.test((document.querySelector("
                        "'[data-testid=\"assistent-sperre\"]') || {}).textContent)")
        assert f"ollama pull {assistent.VORGABE_MODELL}" in k.text("assistent-sperre")
        assert not k.tab.werte(_da("kosmo-input"))
        o.modelle.append(assistent.VORGABE_MODELL)
        beginn = time.monotonic()
        k.tab.warte_auf(_da("kosmo-input"), frist=15)
        assert time.monotonic() - beginn < 15
        assert k.tab.werte("window.__nicht_neu_geladen === true"), "die Seite lud neu"


def test_der_satz_zu_aus_nennt_den_naechsten_schritt():
    """Ohne Browser: der Satz kommt aus dem Kern, also auch in die Mac-App und die Startzeile."""
    class Aus:
        modell = assistent.VORGABE_MODELL

        def vorhandene(self):
            raise assistent.NichtErreichbar("aus")
    lage = assistent.stand(sprachmodell=Aus())
    assert lage["stand"] == assistent.STAND_AUS
    assert "Starte Ollama am Heim-PC" in lage["satz"] and "ollama.com" in lage["satz"]


# ------------------------------------------------------------------------------------ Satz 5

@pytest.mark.parametrize("name", ["NACHRICHT_HOECHSTENS", "VERLAUF_HOECHSTENS",
                                  "VERLAUF_TEXT_HOECHSTENS"])
def test_die_grenzen_der_seite_sind_die_des_kerns(name):
    treffer = re.findall(rf"^export const {name} = ([\d_]+);", MODUL.read_text(encoding="utf-8"),
                         re.M)
    assert [int(t.replace("_", "")) for t in treffer] == [getattr(assistent, name)]
