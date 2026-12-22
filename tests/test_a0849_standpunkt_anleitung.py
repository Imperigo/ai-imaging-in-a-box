"""A0849 «Standpunkt-Anleitung vorab»: Station 4 sagt zuerst, was zu tun ist.

Befund des externen Audits (24.11.2026, Station 4, Reihenfolge und Rückmeldung): Im Abschnitt
Standpunkt der Visbox-Seite stand die Anleitung erst UNTER dem Grundriss, «Standpunkt
übernehmen» liess sich ohne Punkte drücken, und Fehler wie Bestätigung erschienen oben im Kopf
der Seite statt an der Aktion. Die Sätze sprachen mit «Sie», das Design System mit «Du».

Gefahren wird die echte Seite in Chromium ohne Fenster (``--dump-dom``), gegen einen kleinen
Probe-Dienst mit einer synthetischen Mappe (Regel 3: die Mappe heisst «__A__», kein
Plattenpfad). Der Dienst schreibt jede Anfrage an ``/api/einstellungen`` mit; daran wird
geprüft, dass der übernommene Standpunkt derselbe ist wie vorher.

Chromium muss da sein, die Probe überspringt nicht: gesucht wird wie in der Stilprobe
(``tools/stil_probe.py``), dazu im Zwischenspeicher von Playwright.
"""
from __future__ import annotations

import glob
import html
import importlib.util
import json
import os
import re
import shlex
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

WURZEL = Path(__file__).resolve().parents[1]
SEITE = WURZEL / "oberflaeche" / "seite.html"

_spec = importlib.util.spec_from_file_location("stil_probe_a0849", WURZEL / "tools" / "stil_probe.py")
stil_probe = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(stil_probe)

#: Die Hüllbox des synthetischen Bauwerks: 10 m breit, 8 m tief, 9 m hoch, Unterkante 0.
BBOX = [[-5.0, -4.0, 0.0], [5.0, 4.0, 9.0]]
#: Die Rissfläche in Bildpunkten (``<canvas id="riss" width="760" height="420">``).
RISS_B, RISS_H = 760, 420
#: Drei Klickorte in Bildpunkten der Rissfläche.
P1, P2, P3 = (200.0, 300.0), (560.0, 120.0), (300.0, 100.0)

SIE = re.compile(r"\b(Sie|Ihnen|Ihr|Ihre|Ihren|Ihrem|Ihrer|Ihres)\b")


def welt(punkt):
    """Bildpunkt → Weltkoordinate, gerechnet wie ``rissAbbildung`` (gleicher Massstab in
    beiden Richtungen, Rand 0.35, Y nach oben). Unabhängig von der Seite nachgerechnet."""
    breite, tiefe = BBOX[1][0] - BBOX[0][0], BBOX[1][1] - BBOX[0][1]
    spanne = max(breite, tiefe) * (1 + 2 * 0.35)
    massstab = min(RISS_B, RISS_H) / spanne
    mx, my = (BBOX[0][0] + BBOX[1][0]) / 2, (BBOX[0][1] + BBOX[1][1]) / 2
    return [mx + (punkt[0] - RISS_B / 2) / massstab, my - (punkt[1] - RISS_H / 2) / massstab]


def mappe() -> dict:
    return {"ordner": "__A__", "name": "Mappe A", "stand_nr": 1, "laeufe": [],
            "einstellungen": {}, "grundriss": {"bbox": BBOX}, "knotenbaum": [],
            "bedienfelder": [],
            "modell": {"pfad": "haus.glb", "einlass": {"format": "glb"}, "stand": "unveraendert"},
            "import": {"format": "glb", "weg": "direkt", "hochachse_steht_fest": True,
                       "hochachse": "Y", "treue": 1, "hinweise": []},
            "bilder": [], "skizzen": []}


#: Was die Seite in der Probe tut. Es klickt wie eine Maus auf die Rissfläche
#: (``pointerdown`` an der Stelle) und schreibt je Lage, was zu sehen ist, als JSON in
#: ``<pre id="a0849-probe">``, das ``--dump-dom`` mitliefert.
PROBE = r"""
(async function () {
  const warte = (ms) => new Promise((r) => setTimeout(r, ms));
  const q = new URLSearchParams(location.search);
  const szenario = q.get("szenario") || "ablauf";
  const aus = { szenario, lagen: [], fehler: null };
  const el = (id) => document.getElementById(id);
  function schreibe() {
    const p = document.createElement("pre"); p.id = "a0849-probe"; p.hidden = true;
    p.textContent = JSON.stringify(aus); document.body.appendChild(p);
  }
  try {
    for (let i = 0; i < 100 && el("rissblock").hidden; i++) await warte(50);
    await warte(200);
    const sek = el("standpunkt"), riss = el("riss"), knopf = el("rissuebernehmen");
    aus.block_sichtbar = !el("rissblock").hidden;
    function klick(p) {
      const r = riss.getBoundingClientRect();
      riss.dispatchEvent(new PointerEvent("pointerdown", {
        clientX: r.left + p[0] * r.width / riss.width, clientY: r.top + p[1] * r.height / riss.height,
        bubbles: true, cancelable: true, pointerId: 1, pointerType: "mouse", isPrimary: true }));
    }
    function texte() {
      const t = [];
      const w = document.createTreeWalker(sek, NodeFilter.SHOW_TEXT);
      for (let n = w.nextNode(); n; n = w.nextNode()) {
        const s = n.textContent.trim();
        if (s && n.parentElement && !n.parentElement.closest("[hidden]")) t.push(s);
      }
      for (const e of sek.querySelectorAll("[aria-label],[title],[placeholder]"))
        for (const a of ["aria-label", "title", "placeholder"]) if (e.getAttribute(a)) t.push(e.getAttribute(a));
      return t;
    }
    function box(e) { if (!e) return null; const r = e.getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; }
    function lage(name) {
      const a = el("rissanleitung"), st = el("rissstatus");
      aus.lagen.push({ name, gesperrt: knopf.disabled,
        anleitung: a ? a.textContent.trim() : null,
        anleitung_vor_flaeche: !!a && !!(a.compareDocumentPosition(riss) & Node.DOCUMENT_POSITION_FOLLOWING),
        anleitung_sichtbar: !!a && !a.closest("[hidden]") && a.getBoundingClientRect().height > 0,
        satz: el("risssatz").textContent.trim(),
        status: st ? st.textContent.trim() : null,
        status_live: st ? st.getAttribute("aria-live") : null,
        status_im_abschnitt: !!st && sek.contains(st),
        texte: texte(), stand: el("stand").textContent.trim(),
        knopf_box: box(knopf), anleitung_box: box(a), riss_box: box(riss), status_box: box(st),
        fenster: [innerWidth, innerHeight] });
    }
    if (szenario === "ablauf") {
      lage("vor");
      knopf.click(); await warte(400); lage("vor-gedrueckt");
      klick(P1); lage("standort");
      knopf.click(); await warte(400); lage("standort-gedrueckt");
      klick(P2); lage("beide");
      knopf.click(); await warte(1500); lage("uebernommen");
    } else if (szenario === "zurueck") {
      klick(P1); klick(P2); lage("beide");
      el("risszurueck").click(); lage("zurueck");
      klick(P1); klick(P2); klick(P3); lage("dritter");
      klick(P2); lage("wieder-beide");
      el("augenhoeheRiss").value = "2.5";
      knopf.click(); await warte(1500); lage("uebernommen");
    } else if (szenario === "fehler") {
      klick(P1); klick(P2);
      knopf.click(); await warte(1500); lage("fehler");
    } else if (szenario === "bild") {
      const schritt = Number(q.get("schritt") || 0);
      if (schritt >= 1) klick(P1);
      if (schritt >= 2) klick(P2);
      if (schritt >= 3) { knopf.click(); await warte(1500); }
      // DER ABSCHNITT ALLEIN OBEN IM FENSTER: Die übrigen Abschnitte und der Kopf werden für
      // das Bild ausgeblendet (Scrollen malt ein Bildschirmfoto ohne Fenster nicht sicher).
      for (const s of document.querySelectorAll("body > header, main > section"))
        if (s !== sek) s.style.display = "none";
      scrollTo(0, 0);
      await warte(300);
      lage("bild-" + schritt);
    }
  } catch (e) { aus.fehler = String(e && e.stack || e); }
  schreibe();
})();
""".replace("P1", json.dumps(list(P1))).replace("P2", json.dumps(list(P2))).replace(
    "P3", json.dumps(list(P3)))


def finde_chrome() -> str:
    gefunden = stil_probe.finde_chrome()
    if gefunden:
        return gefunden
    wurzeln = [os.environ.get("PLAYWRIGHT_BROWSERS_PATH"), str(Path.home() / ".cache" / "ms-playwright")]
    for w in filter(None, wurzeln):
        for muster in ("chromium-*/chrome-linux*/chrome",
                       "chromium_headless_shell-*/chrome-*/chrome-headless-shell"):
            treffer = sorted(glob.glob(os.path.join(w, muster)))
            if treffer:
                return treffer[-1]
    pytest.fail("Kein Chromium/Chrome: diese Probe ist Pflicht und überspringt nicht.")


class _Dienst:
    """Die Seite mit eingespielter Probe, eine synthetische Mappe, mitgeschriebene Anfragen."""

    def __init__(self, seite: str, fehler: str | None = None):
        rumpf = seite.replace("</body>", f"<script>{PROBE}</script></body>", 1).encode("utf-8")
        self.anfragen: list[dict] = []
        dienst = self

        class Diener(BaseHTTPRequestHandler):
            def log_message(self, *_a):
                pass

            def _sende(self, code, art, daten):
                self.send_response(code)
                self.send_header("Content-Type", art)
                self.send_header("Content-Length", str(len(daten)))
                self.end_headers()
                self.wfile.write(daten)

            def _json(self, d, code=200):
                self._sende(code, "application/json", json.dumps(d).encode("utf-8"))

            def do_GET(self):
                weg = self.path.split("?")[0]
                if weg in ("/", "/index.html"):
                    self._sende(200, "text/html; charset=utf-8", rumpf)
                elif weg == "/api/projekt":
                    self._json(mappe())
                elif weg == "/api/fortschritt":
                    self._json({"laeuft": False, "fertige": []})
                elif weg.startswith("/api/"):
                    self._json({"ordner": "__A__", "skizzen": [], "bilder": []})
                else:
                    self._sende(404, "text/plain", b"")

            def do_POST(self):
                laenge = int(self.headers.get("Content-Length") or 0)
                koerper = json.loads(self.rfile.read(laenge) or b"{}")
                weg = self.path.split("?")[0]
                dienst.anfragen.append({"weg": weg, "koerper": koerper})
                if weg == "/api/einstellungen" and fehler:
                    self._json({"fehler": fehler})
                else:
                    self._json({"ok": True})

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Diener)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/"

    def __enter__(self):
        return self

    def __exit__(self, *_a):
        self.server.shutdown()
        self.server.server_close()


def _absturz(ausgang: int, fehlerausgabe: str) -> str:
    """Ein Absturz von Chromium als eigener Satz, mit seinem Grund (A1414). Vorher stand da «Die Messung kam
    nicht zurück» oder nur der Name des fehlenden Bilds, und der Grund war abgeschnitten."""
    grund = [z for z in fehlerausgabe.splitlines() if ":FATAL:" in z] or [fehlerausgabe[-600:]]
    was = (f"abgestürzt (Signal {-ausgang})" if ausgang < 0 else f"mit Ausgang {ausgang} beendet")
    return f"Chromium ist {was}, über die Seite sagt das nichts. Grund: {grund[0]}"


def _chrome_lauf(url: str, breite: int, hoehe: int, *, bild: Path | None = None) -> str:
    befehl = [finde_chrome(), "--headless", "--no-sandbox", "--disable-gpu", "--hide-scrollbars",
              f"--window-size={breite},{hoehe}", "--virtual-time-budget=8000"]
    befehl += [f"--screenshot={bild}"] if bild else ["--dump-dom"]
    lauf = subprocess.run(befehl + [url], capture_output=True, text=True, timeout=180)
    assert lauf.returncode == 0, _absturz(lauf.returncode, lauf.stderr)
    if bild:
        return ""
    return lauf.stdout + "\n" + lauf.stderr[-600:]


def fahre(szenario: str, *, seite: str | None = None, fehler: str | None = None,
          breite: int = 1440, hoehe: int = 900, schritt: int = 0) -> tuple[dict, list[dict]]:
    """Die Seite in Chromium, ein Szenario lang. Gibt die Messung und die Anfragen zurück."""
    text = SEITE.read_text(encoding="utf-8") if seite is None else seite
    with _Dienst(text, fehler) as d:
        aus = _chrome_lauf(f"{d.url}?szenario={szenario}&schritt={schritt}", breite, hoehe)
        anfragen = list(d.anfragen)
    treffer = re.search(r'<pre id="a0849-probe" hidden="">(.*?)</pre>', aus, re.S)
    assert treffer, "Die Messung kam nicht zurück: " + aus[-600:]
    messung = json.loads(html.unescape(treffer.group(1)))
    assert not messung.get("fehler"), messung["fehler"]
    assert messung.get("block_sichtbar"), "Der Grundriss erschien nicht"
    return messung, anfragen


def _lagen(messung: dict) -> dict:
    return {x["name"]: x for x in messung["lagen"]}


def _einstellungen(anfragen: list[dict]) -> list[dict]:
    return [a["koerper"] for a in anfragen if a["weg"] == "/api/einstellungen"]


@pytest.fixture(scope="module")
def ablauf():
    return fahre("ablauf")


@pytest.fixture(scope="module")
def zurueck():
    return fahre("zurueck")


# ---------------------------------------------------------------------------- Satz 1

def test_die_anleitung_steht_vor_der_flaeche(ablauf):
    """Satz 1: Der Anleitungssatz steht im DOM vor der Rissfläche und ist zu sehen."""
    vor = _lagen(ablauf[0])["vor"]
    assert vor["anleitung"], "Kein Anleitungssatz (#rissanleitung) im Abschnitt"
    assert vor["anleitung_vor_flaeche"], "Die Anleitung steht nicht vor dem Grundriss"
    assert vor["anleitung_sichtbar"]
    assert "stehst" in vor["anleitung"], vor["anleitung"]


def test_uebernehmen_erst_mit_beiden_punkten(ablauf):
    """Satz 1: gesperrt vor dem ersten Punkt und nach dem Standort allein, bedienbar mit
    beiden Punkten. Gedrückt im gesperrten Zustand geht keine Anfrage hinaus."""
    messung, anfragen = ablauf
    lagen = _lagen(messung)
    assert lagen["vor"]["gesperrt"] is True
    assert lagen["vor-gedrueckt"]["gesperrt"] is True
    assert lagen["standort"]["gesperrt"] is True
    assert lagen["standort-gedrueckt"]["gesperrt"] is True
    assert lagen["beide"]["gesperrt"] is False
    assert len(_einstellungen(anfragen)) == 1


def test_zuruecksetzen_und_dritter_klick_sperren_wieder(zurueck):
    """Satz 1 in den Wegen zurück: Nach «Zurücksetzen» und nach einem dritten Klick (neuer
    Standort, noch ohne Blickziel) ist «Standpunkt übernehmen» wieder gesperrt."""
    lagen = _lagen(zurueck[0])
    assert lagen["beide"]["gesperrt"] is False
    assert lagen["zurueck"]["gesperrt"] is True
    assert lagen["dritter"]["gesperrt"] is True
    assert lagen["wieder-beide"]["gesperrt"] is False


def test_der_satz_wechselt_nach_dem_ersten_punkt(ablauf):
    """Satz 1: Nach dem ersten Klick heisst es «Jetzt das Blickziel wählen»."""
    lagen = _lagen(ablauf[0])
    assert lagen["standort"]["anleitung"] != lagen["vor"]["anleitung"]
    assert "Jetzt das Blickziel wählen" in lagen["standort"]["anleitung"]
    assert lagen["beide"]["anleitung"] not in (lagen["vor"]["anleitung"], lagen["standort"]["anleitung"])


def test_kein_sie_in_den_saetzen_des_abschnitts(ablauf, zurueck):
    """Satz 1: Anrede Du (Design System), in jeder gemessenen Lage."""
    for messung, _ in (ablauf, zurueck):
        for lage in messung["lagen"]:
            funde = [t for t in lage["texte"] if SIE.search(t)]
            assert not funde, f"«Sie» in der Lage {lage['name']}: {funde}"


def test_kein_sie_in_den_saetzen_im_quelltext():
    """Satz 1, auch für Zweige, die die Probe nicht anklickt: die Zeichenketten der
    Standpunkt-Funktionen und das Markup des Abschnitts."""
    text = SEITE.read_text(encoding="utf-8")
    anfang = text.index('<section id="standpunkt"')
    teile = [text[anfang:text.index("</section>", anfang)]]
    for name in ("function zeigeRisssatz", "function zeigeGrundriss", "async function rissUebernehmen"):
        a = text.index(name)
        teile.append(text[a:text.index("\n}\n", a)])
    saetze = [s for t in teile for s in re.findall(r'"([^"\n]*)"|`([^`]*)`|>([^<>]+)<', t)]
    funde = [x for s in saetze for x in s if x and SIE.search(x)]
    assert not funde, funde


def test_bestaetigung_an_der_aktion(ablauf):
    """Ziel: Die Bestätigung erscheint an der Aktion, in einem Satz mit ``aria-live``."""
    lage = _lagen(ablauf[0])["uebernommen"]
    assert lage["status_im_abschnitt"], "Kein Statussatz (#rissstatus) im Abschnitt"
    assert lage["status_live"] in ("polite", "assertive")
    assert "übernommen" in lage["status"], lage["status"]


def test_fehler_an_der_aktion():
    """Ziel: Ein Fehler der Bibliothek steht an der Aktion, mit Grund und nächstem Schritt."""
    satz = "Die Kette baut mit diesen Werten nicht."
    messung, anfragen = fahre("fehler", fehler=satz)
    lage = _lagen(messung)["fehler"]
    assert len(_einstellungen(anfragen)) == 1
    assert lage["status_im_abschnitt"] and lage["status_live"] in ("polite", "assertive")
    assert satz in lage["status"], lage["status"]
    assert "übernommen." not in lage["status"].replace("Nicht übernommen", "")
    assert len(lage["status"]) > len(satz) + 10, "Kein nächster Schritt neben dem Grund"


# ---------------------------------------------------------------------------- Satz 2

def _nahe(a, b, eps=1e-6):
    return len(a) == len(b) and all(abs(x - y) < eps for x, y in zip(a, b))


def test_zwei_klicks_setzen_standort_und_blickziel_wie_heute(ablauf):
    """Satz 2: Der übernommene Standpunkt hat dieselben Werte wie vorher: ``auge`` aus dem
    ersten Klick auf Augenhöhe 1.6 über der Unterkante, ``blick_auf`` aus dem zweiten auf
    halber Bauwerkshöhe; an die offene Mappe."""
    (koerper,) = _einstellungen(ablauf[1])
    assert koerper["ordner"] == "__A__"
    e = koerper["einstellungen"]
    assert set(e) == {"auge", "blick_auf"}
    assert _nahe(e["auge"], welt(P1) + [0.0 + 1.6]), e
    assert _nahe(e["blick_auf"], welt(P2) + [4.5]), e


def test_zuruecksetzen_dritter_klick_und_augenhoehe_wie_heute(zurueck):
    """Satz 2: «Zurücksetzen» leert beide Punkte, ein dritter Klick beginnt von vorn, und
    die Augenhöhe geht in die Höhe des Standpunkts."""
    _, anfragen = zurueck
    (koerper,) = _einstellungen(anfragen)
    e = koerper["einstellungen"]
    assert _nahe(e["auge"], welt(P3) + [2.5]), e
    assert _nahe(e["blick_auf"], welt(P2) + [4.5]), e


def test_zuruecksetzen_zeigt_wieder_den_ersten_schritt(ablauf, zurueck):
    assert _lagen(zurueck[0])["zurueck"]["anleitung"] == _lagen(ablauf[0])["vor"]["anleitung"]
    assert _lagen(zurueck[0])["dritter"]["anleitung"] == _lagen(ablauf[0])["standort"]["anleitung"]


# ---------------------------------------------------------------------------- Satz 3

@pytest.mark.parametrize("breite,hoehe", [(1024, 640), (1440, 900)])
def test_anleitung_knopf_und_flaeche_im_fenster(breite, hoehe):
    """Satz 3 (Prüfpunkt Lage): Mit dem Abschnitt oben im Fenster stehen Anleitung, Knopf und
    der Anfang des Grundrisses im kleinsten Fenster 1024 x 640 sichtbar."""
    for schritt in (0, 1, 2, 3):
        messung, _ = fahre("bild", breite=breite, hoehe=hoehe, schritt=schritt)
        lage = messung["lagen"][0]
        fb, fh = lage["fenster"]
        teile = ("anleitung_box", "knopf_box") + (("status_box",) if schritt == 3 else ())
        for teil in teile:
            x, y, w, h = lage[teil]
            assert w > 0 and h > 0 and y >= 0 and y + h <= fh, (teil, lage[teil], schritt)
            assert x >= 0 and x + w <= fb, (teil, lage[teil], schritt)
        assert lage["anleitung_box"][1] < lage["riss_box"][1] < fh


def test_bildbelege(tmp_path):
    """Satz 3: Bildbelege des Abschnitts in 1024 x 640 und 1440 x 900, vor, während und nach
    der Wahl; dazu nach «Standpunkt übernehmen» mit Bestätigung und mit einem Fehler der
    Bibliothek. Abgelegt unter ``tmp_path`` (mit ``--basetemp`` an einen festen Ort)."""
    text = SEITE.read_text(encoding="utf-8")
    namen = {(0, None): "0-vor", (1, None): "1-waehrend", (2, None): "2-nach",
             (3, None): "3-uebernommen",
             (3, "Die Kette baut mit diesen Werten nicht."): "4-fehler"}
    for breite, hoehe in ((1024, 640), (1440, 900)):
        for (schritt, fehler), wort in namen.items():
            bild = tmp_path / f"standpunkt-{breite}x{hoehe}-{wort}.png"
            with _Dienst(text, fehler) as d:
                _chrome_lauf(f"{d.url}?szenario=bild&schritt={schritt}", breite, hoehe, bild=bild)
            assert bild.is_file() and bild.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n", bild.name


#: Aufgezeichnet am 22.12.2026: Chromium, dem jemand seine Hilfsprozesse beendet, bricht mit Signal 6 ab. Der
#: Grund steht oben, darunter folgt der Stapel; gekürzt um dessen übrige Zeilen.
ABSTURZ = """[27148:27148:1222/135628.871497:FATAL:content/browser/gpu/gpu_data_manager_impl_private.cc:387] \
GPU process isn't usable. Goodbye.
Received signal 6
""" + "".join(f"#{i} 0x55ff1e0501a3 (chrome+0x76591a2)\n" for i in range(30)) + "[end of stack trace]\n"


@pytest.mark.parametrize("ende,satz", [
    ("kill -ABRT $$", r"Chromium ist abgestürzt \(Signal 6\), .* Grund: .*GPU process isn't usable"),
    ("exit 7", r"Chromium ist mit Ausgang 7 beendet, .* Grund: .*GPU process isn't usable")],
    ids=["Absturz", "Ausgang 7"])
@pytest.mark.parametrize("weg", ["Messung", "Bild"])
def test_ein_absturz_von_chromium_steht_als_eigener_satz_da(tmp_path, monkeypatch, ende, satz, weg):
    """A1414: Die Probe bleibt bei einem Absturz rot, und sie sagt, dass es einer war und warum."""
    (tmp_path / "ausgabe").write_text(ABSTURZ, encoding="utf-8")
    programm = tmp_path / "chrome"
    programm.write_text(f"#!/bin/sh\ncat {shlex.quote(str(tmp_path / 'ausgabe'))} >&2\n{ende}\n",
                        encoding="utf-8")
    programm.chmod(0o755)
    monkeypatch.setitem(globals(), "finde_chrome", lambda: str(programm))
    with pytest.raises(AssertionError, match=satz):
        if weg == "Messung":
            fahre("bild")
        else:
            with _Dienst(SEITE.read_text(encoding="utf-8")) as d:
                _chrome_lauf(f"{d.url}?szenario=bild&schritt=0", 1440, 900, bild=tmp_path / "bild.png")
