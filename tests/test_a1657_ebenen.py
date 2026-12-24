"""A1657 «Ebenen lassen sich öffnen»: Tiefe und Materialflächen am Bild ansehen und sichern.

Der ganze Weg in Chromium: echter ``server.py``, eingecheckter Bau der Knotenansicht, echte Klicks auf «Grundlage
rendern» und «Variante erzeugen». Gerechnet wird nicht: Anstelle des Abholers legt die Probe Ergebnis und Bilder in
den Auftragsordner, in der Form des Vertrags (``e124-render-result.json``). Ohne Chromium überspringt sie; die Regeln
im Einzelnen prüft ``a1657-ebenen.test.tsx`` in der Knotenansicht. Alle Namen sind erfunden.
"""
from __future__ import annotations

import json
import struct
import threading
import time
import zlib
from pathlib import Path

import pytest

from aiimaging import bruecke
from test_a0851_klick_zum_bild import browser, server_modul  # noqa: F401 (Vorrichtungen)
from test_a1284_lot_browser import _da
from test_a1471_nur_mappen import UEBER_TAILSCALE, _dienst
from test_knoten_blicke import _mappe

MUSTER = json.loads((Path(__file__).resolve().parents[1] / "kosmovis/packages/kosmo-contracts/test/fixtures"
                     / "e124-render-result.json").read_text(encoding="utf-8"))
GRUNDLAGE = "gl-74896f0a1b2c3d4e"
FARBEN = {"Suedost.png": (200, 180, 160), "Suedost__schoenbild.png": (120, 140, 200),
          "Suedost__tiefe.png": (90, 90, 90), "Suedost__material-id.png": (255, 38, 38)}


def _png(farbe, breite=320, hoehe=200) -> bytes:
    def block(typ, inhalt):
        return struct.pack(">I", len(inhalt)) + typ + inhalt + struct.pack(">I", zlib.crc32(typ + inhalt))
    roh = (b"\0" + bytes(farbe) * breite) * hoehe
    return (b"\x89PNG\r\n\x1a\n" + block(b"IHDR", struct.pack(">IIBBBBB", breite, hoehe, 8, 2, 0, 0, 0))
            + block(b"IDAT", zlib.compress(roh)) + block(b"IEND", b""))


def _liefere(ordner: Path, *arten: str, wiederverwendet: bool) -> None:
    """Was der Abholer nach dem Rechnen hinterlässt: Bild, Ebenen, Ergebnis, Laufzettel."""
    ergebnis = {**MUSTER, "job_id": ordner.name, "images": ["Suedost.png"],
                "qa_je_kamera": MUSTER["qa_je_kamera"][:1],
                "ebenen": [e for e in MUSTER["ebenen"] if e["kamera"] == "Suedost" and e["art"] in arten],
                "grundlage": {"id": GRUNDLAGE, "wiederverwendet": wiederverwendet}}
    for name in ["Suedost.png", *(e["datei"] for e in ergebnis["ebenen"])]:
        (ordner / name).write_bytes(_png(FARBEN[name]))
    (ordner / bruecke.DATEI_ERGEBNIS).write_text(json.dumps(ergebnis), encoding="utf-8")
    zettel = json.loads((ordner / bruecke.DATEI_LAUFZETTEL).read_text(encoding="utf-8"))
    zettel["status"] = "done"
    (ordner / bruecke.DATEI_LAUFZETTEL).write_text(json.dumps(zettel), encoding="utf-8")


class _Ansicht:
    """Der Server mit eigener Ablage und ein Tab mit der Knotenansicht."""

    def __init__(self, browser, server_modul, ort: Path, groesse=(1440, 900), thema="paper", schrift="normal"):  # noqa: F811
        self.browser, self.ablage = browser, ort / "ablage"
        self.ablage.mkdir()
        self.groesse, self.thema, self.schrift, self.bekannt = groesse, thema, schrift, set()
        self.server = server_modul.baue_server(ordner=str(_mappe(ort)), anschluss=0, ablage=str(self.ablage))

    def __enter__(self):
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.tab, self.kennung = self.browser.neuer_tab()
        self.tab.fenster(*self.groesse)
        self.tab.rufe("Page.enable")
        self.tab.rufe("Page.addScriptToEvaluateOnNewDocument", source=f"""localStorage.setItem('kosmo.thema', '{self.thema}');
            localStorage.setItem('kosmo.anzeige', '{{"schrift":"{self.schrift}","bewegung":"geraet"}}');""")
        self.oeffne()
        return self

    def __exit__(self, *_):
        self.browser.schliesse_tab(self.tab, self.kennung)
        self.server.shutdown()
        self.server.server_close()

    def oeffne(self):
        self.tab.gehe(f"http://127.0.0.1:{self.server.server_address[1]}/knoten/")
        self.tab.warte_auf(_da("render-grundlage"), frist=30)

    def bestelle(self, testid: str, *arten: str, wiederverwendet: bool) -> Path:
        self.tab.warte_auf(f"{_da(testid)} && !document.querySelector('[data-testid=\"{testid}\"]').disabled")
        self.klicke(testid)
        ende = time.monotonic() + 20
        while not (neu := {p for p in self.ablage.iterdir() if (p / bruecke.DATEI_LAUFZETTEL).is_file()} - self.bekannt):
            assert time.monotonic() < ende, "kein Auftrag kam an"
            time.sleep(0.05)
        self.bekannt |= neu
        ordner, = neu
        _liefere(ordner, *arten, wiederverwendet=wiederverwendet)
        return ordner

    def klicke(self, testid: str) -> None:
        """Klicken, sobald der Knopf ruht und zuoberst liegt: Ein Dialog blendet ein, ein Bild schiebt nach."""
        self.tab.warte_auf(f"""(() => {{ const e = document.querySelector('[data-testid="{testid}"]'); if (!e) return false;
            const r = e.getBoundingClientRect(), ort = [r.x, r.y, r.width].join(' '), ruht = window.__ort === ort;
            window.__ort = ort;
            return ruht && e.contains(document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2)); }})()""")
        self.tab.klicke(f'[data-testid="{testid}"]')

    def text(self, testid: str) -> str:
        """Was dort zu lesen ist, ohne die verborgenen Sätze der Kurzhilfen."""
        return self.tab.werte(f"""(() => {{ const k = document.querySelector('[data-testid="{testid}"]')?.cloneNode(true);
            k?.querySelectorAll('.k-nur-sr, [role="tooltip"]').forEach((t) => t.remove()); return k?.textContent ?? ''; }})()""")

    def warte_text(self, testid: str, text: str) -> None:
        ende = time.monotonic() + 20
        while (da := self.text(testid)) != text:
            assert time.monotonic() < ende, f"{testid}: {da!r} statt {text!r}"
            time.sleep(0.05)


def test_browser_grundlage_variante_neuladen_exportieren(browser, server_modul, tmp_path):  # noqa: F811
    with _Ansicht(browser, server_modul, tmp_path) as a:
        # 1 · «Grundlage rendern» bringt beide Ebenen mit: je ein Eintrag.
        erster = a.bestelle("render-grundlage", "schoenbild", "tiefe", "material-id", wiederverwendet=False)
        a.warte_text("render-ebenen", "Tiefe · Materialflächen")

        # 2 · Die Variante bringt nur das Grundbild: Die Ebenen derselben Grundlage bleiben, als älter bezeichnet.
        a.bestelle("render-ausfuehren", "schoenbild", wiederverwendet=True)
        a.warte_text("render-ebenen", "Älter: Tiefe · Materialflächen")
        time.sleep(2)                                   # das Sichern des Graphen läuft verzögert
        a.oeffne()
        a.warte_text("render-ebenen", "Älter: Tiefe · Materialflächen")

        # 3 · Ansehen und sichern: die Datei des früheren Auftrags, Byte für Byte.
        a.klicke("render-ebene-tiefe")
        a.tab.warte_auf("document.querySelector('[data-testid=\"render-ebene-bild\"]')?.naturalWidth === 320")
        assert "6 bis 27.7 m" in a.text("render-ebene-satz") and "Älter als das Bild" in a.text("render-ebene-satz")
        a.tab.werte("""window.__gesichert = null; HTMLAnchorElement.prototype.click = function () {
            const name = this.download; fetch(this.href).then((r) => r.arrayBuffer())
              .then((b) => { window.__gesichert = [name, [...new Uint8Array(b)]]; }); }""")
        a.klicke("render-ebene-exportieren")
        a.tab.warte_auf("window.__gesichert")
        name, inhalt = a.tab.werte("window.__gesichert")
        assert bytes(inhalt) == (erster / "Suedost__tiefe.png").read_bytes()
        assert name.endswith("-Tiefe-Suedost__tiefe.png") and "/" not in name
        # Kein Plattenpfad auf der Seite, auch nicht in einer Kurzhilfe.
        assert str(tmp_path) not in a.tab.werte("document.documentElement.outerHTML")


@pytest.mark.parametrize("thema", ["paper", "orbit"], ids=["hell", "dunkel"])
@pytest.mark.parametrize("groesse", [(1024, 640), (1440, 900)], ids=["klein", "gross"])
def test_browser_die_grosse_ansicht_passt_ohne_scrollen(browser, server_modul, tmp_path, groesse, thema):  # noqa: F811
    with _Ansicht(browser, server_modul, tmp_path, groesse, thema) as a:
        assert a.tab.werte("document.documentElement.dataset.theme") == thema
        a.bestelle("render-grundlage", "schoenbild", "tiefe", wiederverwendet=False)
        a.warte_text("render-ebenen", "Tiefe · Fehlt: Materialflächen")
        zeile, bild = a.tab.werte("""['render-ebenen', 'render-hauptbild'].map((t) => {
            const e = document.querySelector(`[data-testid="${t}"]`), r = e.getBoundingClientRect();
            return [r.top, r.bottom, e.scrollWidth - e.clientWidth, e.scrollHeight - e.clientHeight]; })""")
        assert zeile[0] >= bild[1] - 0.5, "die Zeile liegt auf dem Bild"
        assert zeile[2] <= 0 and zeile[3] <= 0, f"die Zeile ist abgeschnitten: {zeile}"
        a.klicke("render-ebene-tiefe")
        a.tab.warte_auf("document.querySelector('[data-testid=\"render-ebene-bild\"]')?.naturalWidth === 320")
        mass = a.tab.werte("""(() => { const k = document.querySelector('.k-dialog-koerper');
            const r = document.querySelector('[data-testid="render-ebene-exportieren"]').getBoundingClientRect();
            return [k.scrollHeight - k.clientHeight, k.scrollWidth - k.clientWidth, r.bottom - innerHeight]; })()""")
        assert mass[0] <= 0 and mass[1] <= 0 and mass[2] <= 0, mass


def _im_knoten(a: _Ansicht, *testids: str) -> None:
    """Jede Zeile liegt ganz im Körper des Knotens, unter dem Bild, und ist nicht gekürzt."""
    rand, bild, *zeilen = a.tab.werte("""(() => { const b = document.querySelector('[data-testid="render-hauptbild"]');
        return [b.closest('.vis-node-koerper'), b, ...%s.map((t) => document.querySelector(`[data-testid="${t}"]`))]
          .map((e) => { const r = e.getBoundingClientRect();
            return [r.top, r.bottom, e.scrollWidth - e.clientWidth, e.scrollHeight - e.clientHeight]; }); })()""" % json.dumps(testids))
    assert rand[3] <= 0, f"der Körper schneidet {rand[3]} px ab"
    assert bild[1] - bild[0] >= 20, f"vom Bild bleibt zu wenig: {bild}"
    for testid, z in zip(testids, zeilen):
        assert bild[1] - 0.5 <= z[0] and z[1] <= rand[1] + 0.5, f"{testid} {z} liegt nicht zwischen Bild {bild} und Rand {rand}"
    assert zeilen[0][2] <= 0, f"die Zeile ist gekürzt: {zeilen[0]}"


@pytest.mark.parametrize("schrift", ["klein", "normal", "gross"])
@pytest.mark.parametrize("groesse", [(1024, 640), (1440, 900)], ids=["klein", "gross"])
def test_browser_bei_jeder_schrift_steht_die_zeile_im_knoten(browser, server_modul, tmp_path, groesse, schrift):  # noqa: F811
    with _Ansicht(browser, server_modul, tmp_path, groesse, schrift=schrift) as a:
        assert a.tab.werte("document.documentElement.dataset.schrift ?? 'normal'") == schrift
        # Nach dem ersten Lauf ist der Knoten noch ohne «Verlauf», also am knappsten.
        a.bestelle("render-grundlage", "schoenbild", "tiefe", "material-id", wiederverwendet=False)
        a.warte_text("render-ebenen", "Tiefe · Materialflächen")
        _im_knoten(a, "render-ebenen")
        a.bestelle("render-ausfuehren", "schoenbild", wiederverwendet=True)
        a.warte_text("render-ebenen", "Älter: Tiefe · Materialflächen")
        _im_knoten(a, "render-ebenen", "render-verlauf")
        # Die ältere Ebene hat den längsten Satz.
        for art in ("tiefe", "material-id"):
            a.klicke(f"render-ebene-{art}")
            a.tab.warte_auf("document.querySelector('[data-testid=\"render-ebene-bild\"]')?.naturalWidth === 320")
            mass = a.tab.werte("""(() => { const k = document.querySelector('.k-dialog-koerper');
                return [k.scrollHeight - k.clientHeight, k.scrollWidth - k.clientWidth]; })()""")
            assert max(mass) <= 0, f"die grosse Ansicht scrollt: {mass}"
            a.tab.werte("document.querySelector('[data-testid=\"render-ebene-exportieren\"]').dispatchEvent("
                        "new KeyboardEvent('keydown', {key: 'Escape', bubbles: true}))")
            a.tab.warte_auf("!document.querySelector('[data-testid=\"render-ebene-gross\"]')")


@pytest.mark.parametrize("name", ["Suedost.png", "Suedost__tiefe.png", "Suedost__material-id.png"])
def test_ein_gekoppeltes_geraet_bekommt_eine_ebene_wie_das_bild(server_modul, tmp_path, name, monkeypatch):  # noqa: F811
    """Mit dem Kennwort ja, ohne nein, und nie über einen Pfad: dieselbe Tür für Bild und Ebene."""
    ablage, kennung = tmp_path / "ablage", "vis-1790000000-abc123"
    (ablage / kennung).mkdir(parents=True)
    (ablage / kennung / bruecke.DATEI_LAUFZETTEL).write_text("{}", encoding="utf-8")
    _liefere(ablage / kennung, "tiefe", "material-id", wiederverwendet=False)
    with _dienst(server_modul, _mappe(tmp_path), UEBER_TAILSCALE) as geraet:
        monkeypatch.setattr(geraet.server.RequestHandlerClass, "ablage", str(ablage))
        weg = f"/bruecke/jobs/{kennung}/artifacts/"
        assert geraet.frage("GET", weg + name) == (200, _png(FARBEN[name]))
        assert geraet.frage("GET", weg + "..%2F" + name)[0] == 404
        geraet.koepfe = {**geraet.koepfe, "Authorization": "Basic ZmFsc2NoOmZhbHNjaA=="}
        assert geraet.frage("GET", weg + name)[0] == 401
