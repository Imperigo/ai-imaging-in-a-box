"""A1195 «Gescheitert heisst gescheitert»: ein gescheiterter Lauf heisst «fehlgeschlagen».

Befund M40 der Bestandsaufnahme (W29): Ein Lauf, dessen Ergebnis ``error`` trägt, bekam das
grüne «fertig», und der Kopf der Seite blieb auf «rechnet …» — dauerhaft, wenn der Lauf
schon vorbei war, bevor die Seite das erste Mal nachsah.

Gefahren wird die echte Seite in Chromium ohne Fenster (``--dump-dom``), gegen einen
Stellvertreter-Dienst auf 127.0.0.1 mit einer synthetischen Mappe (Regel 3). Die Seite
klickt selbst auf «Rechnen» und wird danach abgelesen. ``schnell`` heisst: der Lauf ist beim
ersten Nachsehen schon vorbei; ``langsam``: die Seite sieht ihn erst laufen.

Chromium muss da sein, die Probe überspringt nicht (gesucht wie in ``tools/stil_probe.py``).
"""
from __future__ import annotations

import html
import importlib.util
import json
import os
import re
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from conftest import _mini_png

WURZEL = Path(__file__).resolve().parents[1]
SEITE = WURZEL / "oberflaeche" / "seite.html"

_spec = importlib.util.spec_from_file_location("stil_probe_a1195", WURZEL / "tools" / "stil_probe.py")
stil_probe = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(stil_probe)

GRUND = "render: Der Stellvertreter hatte keine Karte."


def _ergebnis(**anders) -> dict:
    return {"status": "ok", "vermerkt": 1, "modell_stand": "unveraendert", "error": None,
            "abgebrochen": False, "bilder": [], "variantengruppe": None,
            "varianten_nicht_begonnen": None, **anders}


#: Wie der Lauf endet: die Antwort von ``/api/fortschritt``, nachdem er vorbei ist.
ENDEN = {
    "gescheitert": {"ergebnis": _ergebnis(status="fehler", vermerkt=0, error=GRUND)},
    "ausnahme": {"fehler": GRUND},
    "erfolg": {"ergebnis": _ergebnis()},
    "angehalten": {"ergebnis": _ergebnis(status="abgebrochen", abgebrochen=True)},
    "angehalten_mit_grund": {"ergebnis": _ergebnis(status="abgebrochen", abgebrochen=True,
                                                   error=GRUND)},
    "gescheitert_nach_abbruchwunsch": {
        "ergebnis": _ergebnis(status="fehler", vermerkt=0, error=GRUND),
        "abbruch_verlangt": True},
    "gescheitert_ohne_satz": {"ergebnis": _ergebnis(status="fehler", vermerkt=0, error="")},
    "gescheitert_langer_grund": {"ergebnis": _ergebnis(status="fehler", vermerkt=0,
                                                       error="render: " + "x" * 4000)},
}

PROBE = r"""
(async function () {
  const warte = (ms) => new Promise((r) => setTimeout(r, ms));
  const el = (id) => document.getElementById(id);
  const weg = new URLSearchParams(location.search).get("weg");
  const aus = { fehler: null };
  try {
    for (let i = 0; i < 100 && !/Lauf|Läufe/.test(el("stand").textContent); i++) await warte(50);
    await warte(200);
    if (weg === "skizze") {
      [...el("schlange").querySelectorAll("button")]
        .find((b) => b.textContent === "Rechnen lassen").click();
    } else {
      el("rechnen").click();
    }
    await warte(3500);
    aus.stand = el("stand").textContent.trim();
    aus.lauf_sichtbar = !el("lauf").hidden;
    aus.lauf = [...el("lauf").querySelectorAll("*")]
      .filter((e) => !e.children.length && !e.closest("[hidden]"))
      .map((e) => e.textContent.trim()).filter(Boolean).join(" | ");
    aus.zeichen = el("laufzeichen").textContent.trim();
    aus.klassen = [...el("laufzeichen").classList];
    aus.gruen = el("lauf").querySelectorAll(".bestanden").length;
    aus.abbruchsatz = el("abbruchsatz").textContent.trim();
    aus.breite = [document.documentElement.scrollWidth, window.innerWidth];
    aus.link = (document.querySelector("#stand a") || {}).textContent || null;
  } catch (e) { aus.fehler = String(e && e.stack || e); }
  const p = document.createElement("pre"); p.id = "a1195-probe"; p.hidden = true;
  p.textContent = JSON.stringify(aus); document.body.appendChild(p);
})();
"""


def _mappe() -> dict:
    return {"ordner": "__A__", "name": "Mappe A", "stand_nr": 1, "laeufe": [{}],
            "einstellungen": {}, "grundriss": None, "knotenbaum": [], "bedienfelder": [],
            "modell": {"pfad": "haus.glb", "einlass": {"format": "glb"}, "stand": "unveraendert"},
            "import": {"format": "glb", "weg": "direkt", "hochachse_steht_fest": True,
                       "hochachse": "Y", "treue": 1, "hinweise": []},
            "bilder": [{"bild": "bild.png"}],
            "skizzen": [{"skizze": "skizze.png", "stand": "offen"}]}


class _Dienst:
    """Die Seite mit eingespielter Probe und ein Lauf, der wie bestellt endet."""

    def __init__(self, ende: dict, tempo: str):
        seite = SEITE.read_text(encoding="utf-8")
        rumpf = seite.replace("</body>", f"<script>{PROBE}</script></body>", 1).encode("utf-8")
        dienst = self
        self.gestartet = False
        self.nachgesehen = 0

        class Diener(BaseHTTPRequestHandler):
            def log_message(self, *_a):
                pass

            def _sende(self, code, art, daten):
                self.send_response(code)
                self.send_header("Content-Type", art)
                self.send_header("Content-Length", str(len(daten)))
                self.end_headers()
                self.wfile.write(daten)

            def _json(self, d):
                self._sende(200, "application/json", json.dumps(d).encode("utf-8"))

            def do_GET(self):
                weg = self.path.split("?")[0]
                if weg == "/":
                    self._sende(200, "text/html; charset=utf-8", rumpf)
                elif weg == "/bild":
                    self._sende(200, "image/png", _mini_png(480, 270))
                elif weg == "/api/projekt":
                    self._json(_mappe())
                elif weg == "/api/fortschritt":
                    self._json(dienst.fortschritt(ende, tempo))
                elif weg.startswith("/api/"):
                    self._json({"ordner": "__A__", "skizzen": _mappe()["skizzen"], "bilder": []})
                else:
                    self._sende(404, "text/plain", b"")

            def do_POST(self):
                self.rfile.read(int(self.headers.get("Content-Length") or 0))
                if self.path.startswith("/api/rechne"):
                    dienst.gestartet = True
                self._json({"gestartet": True})

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Diener)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/"

    def fortschritt(self, ende: dict, tempo: str) -> dict:
        grund = {"laeuft": False, "fertige": [], "ergebnis": None, "fehler": None}
        if not self.gestartet:
            return grund
        self.nachgesehen += 1
        if tempo == "langsam" and self.nachgesehen == 1:
            return {**grund, "laeuft": True, "knotenart": "render", "nummer": 1, "von": 1,
                    "art_des_zeichens": "unbelegt"}
        return {**grund, **ende}

    def __enter__(self):
        return self

    def __exit__(self, *_a):
        self.server.shutdown()
        self.server.server_close()


def _chrome() -> str:
    gefunden = stil_probe.finde_chrome(os.environ.get("CHROMIUM"))
    if not gefunden:
        pytest.fail("Kein Chromium/Chrome: diese Probe ist Pflicht und überspringt nicht.")
    return gefunden


def _fahre(ende: str, tempo: str, weg: str = "modell") -> dict:
    with _Dienst(ENDEN[ende], tempo) as d:
        lauf = subprocess.run(
            [_chrome(), "--headless", "--no-sandbox", "--disable-gpu", "--window-size=1440,900",
             "--virtual-time-budget=12000", "--dump-dom", f"{d.url}?weg={weg}"],
            capture_output=True, text=True, timeout=180)
        gestartet = d.gestartet
    treffer = re.search(r'<pre id="a1195-probe" hidden="">(.*?)</pre>', lauf.stdout, re.S)
    assert treffer, "Die Messung kam nicht zurück: " + lauf.stderr[-600:]
    messung = json.loads(html.unescape(treffer.group(1)))
    assert not messung["fehler"], messung["fehler"]
    assert gestartet and messung["lauf_sichtbar"], messung
    return messung


TEMPI = ("schnell", "langsam")


# ------------------------------------------------------------------- Satz 1: die Anzeige am Lauf

@pytest.mark.parametrize("tempo", TEMPI)
@pytest.mark.parametrize("ende", ["gescheitert", "ausnahme", "gescheitert_nach_abbruchwunsch"])
def test_ein_gescheiterter_lauf_heisst_fehlgeschlagen_mit_grund(ende, tempo):
    m = _fahre(ende, tempo)
    assert m["zeichen"] == "fehlgeschlagen", m
    assert "durchgefallen" in m["klassen"] and m["gruen"] == 0, m
    assert GRUND in m["lauf"], m
    assert not re.search(r"\bfertig\b", m["lauf"], re.I), m


def test_status_fehler_ohne_satz_wird_nicht_gruen():
    m = _fahre("gescheitert_ohne_satz", "schnell")
    assert m["zeichen"] == "fehlgeschlagen" and m["gruen"] == 0, m
    assert "fehlgeschlagen" in m["stand"], m


def test_ein_langer_grund_schiebt_die_seite_nicht_in_die_breite():
    m = _fahre("gescheitert_langer_grund", "schnell")
    assert m["breite"][0] <= m["breite"][1], m["breite"]


# ------------------------------------------------------------------------------- Satz 2: der Kopf

@pytest.mark.parametrize("weg", ["modell", "skizze"])
@pytest.mark.parametrize("tempo", TEMPI)
@pytest.mark.parametrize("ende", ["gescheitert", "ausnahme"])
def test_der_kopf_sagt_nach_dem_gescheiterten_lauf_fehlgeschlagen(ende, tempo, weg):
    m = _fahre(ende, tempo, weg)
    assert "rechnet" not in m["stand"], m
    assert "fehlgeschlagen" in m["stand"], m
    # A0851 bleibt: die Zahl im Kopf führt weiter zum Bild.
    assert m["link"] == "1 Bild ansehen", m


# --------------------------------------------------------------------------------- Satz 3: bleibt

@pytest.mark.parametrize("tempo", TEMPI)
def test_ein_erfolgreicher_lauf_bleibt_fertig_und_gruen(tempo):
    m = _fahre("erfolg", tempo)
    assert m["zeichen"] == "fertig" and "bestanden" in m["klassen"], m
    assert "rechnet" not in m["stand"] and "fehlgeschlagen" not in m["stand"], m


@pytest.mark.parametrize("tempo", TEMPI)
@pytest.mark.parametrize("ende", ["angehalten", "angehalten_mit_grund"])
def test_ein_angehaltener_lauf_bleibt_angehalten(ende, tempo):
    m = _fahre(ende, tempo)
    assert m["zeichen"] == "angehalten" and "nicht-gemessen" in m["klassen"], m
    assert "rechnet" not in m["stand"] and "fehlgeschlagen" not in m["stand"], m
