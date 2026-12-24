"""A1660 «Grosse Ansicht frei»: In der grossen Ansicht ist jeder Knopf treffbar, und die Bilder stehen gleich hoch.

Bricht die Kopfzeile um (bis rund 1100 px Breite), schob sich das Bild unter «Exportieren». Nebeneinander standen zwei Bilder
versetzt in zwei Zeilen. Gibt das Bild Platz her, ragt es in der Mac-App (WebKit) ohne feste Rasterzeile bis 8 px in
Kopf und Fusszeile.

Gegangen wird der Weg des Architekten am echten ``server.py``: Grundlage rendern, freigeben, Variante erzeugen,
freigeben, Bild anklicken. Nur der Heim-PC ist nachgestellt: Sein Ergebnis kommt aus dem echten Abholer mit
Attrappen und liegt danach im Auftrag. Chromium zeigt den Fehler von WebKit nicht; die letzte Probe sichert
darum die Regel, die ihn dort behebt.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import pytest

from aiimaging import bruecke
from conftest import _mini_png
from test_a0851_klick_zum_bild import _mappe, browser, server_modul  # noqa: F401 (Vorrichtungen)
from test_a1284_lot_browser import _GRAPH
from test_a1288_herkunft import _Dienst, _Tab, _warte
from test_ebenen_e124 import _lauf

WURZEL = Path(__file__).resolve().parents[1]
FENSTER = ((1024, 640), (1100, 640), (1440, 900))
MODI = ("einzeln", "nebeneinander")
#: Nebeneinander ist jedes Bild selbst ein Knopf (er wählt den Lauf).
REIHENBILD = "vis-gross-reihe-bild"
#: Der längste Lizenzsatz, den ein Ergebnis heute trägt; er steht im Kopf und macht ihn breiter.
LANG = {"engine_used": "qwen-image-2.1", "engine_license": "Qwen Research License Agreement",
        "engine_license_open": True}


def _knopf(testid: str) -> str:
    return f"document.querySelector('[data-testid=\"{testid}\"]')"


def _zettel(auftrag: Path) -> dict:
    return json.loads((auftrag / bruecke.DATEI_LAUFZETTEL).read_text(encoding="utf-8"))


def _heim_pc(auftrag: Path, vorlage: dict, wiederverwendet: bool, lizenz: dict) -> None:
    """Legt dem freigegebenen Auftrag das fertige Bild dazu, wie es der Abholer am Heim-PC tut."""
    (auftrag / "Eingang.png").write_bytes(_mini_png(640, 400))
    ergebnis = {**vorlage, **lizenz, "job_id": auftrag.name, "images": ["Eingang.png"],
                "grundlage": {"id": "gl-0123456789abcdef", "wiederverwendet": wiederverwendet}}
    (auftrag / bruecke.DATEI_ERGEBNIS).write_text(json.dumps(ergebnis), encoding="utf-8")
    (auftrag / bruecke.DATEI_LAUFZETTEL).write_text(json.dumps({**_zettel(auftrag), "status": "done"}),
                                                    encoding="utf-8")


@pytest.fixture(scope="module", params=["kurz", "lang"])
def ansicht(request, browser, server_modul, tmp_path_factory):  # noqa: F811
    """Die offene grosse Ansicht mit zwei Läufen; ``lang`` mit langem Lizenzsatz im Kopf."""
    sys.path.insert(0, str(WURZEL / "tools"))
    try:
        from make_test_glb import baue_glb, situationsszene
    finally:
        sys.path.remove(str(WURZEL / "tools"))
    tmp_path = tmp_path_factory.mktemp("a1660")
    _, vorlage = _lauf(tmp_path / "vorlage", None)
    haus = tmp_path / "quelle" / "haus.glb"
    haus.parent.mkdir()
    haus.write_bytes(baue_glb(situationsszene()))
    lizenz = LANG if request.param == "lang" else {}
    with _Dienst(server_modul, nur_tuer=False, ordner=str(_mappe(tmp_path, haus))) as d, \
            _Tab(browser) as tab:
        tab.gehe(d.ursprung + "/knoten/")
        tab.warte_auf(f"window.visboxKi && {_GRAPH} !== null", frist=30)
        ablage, fertig = Path(d.server.RequestHandlerClass.ablage), set()
        for knopf in ("render-grundlage", "render-ausfuehren"):
            for k in (knopf, "render-freigeben"):
                tab.warte_auf(f"({_knopf(k)} || {{}}).disabled === false", frist=30)
                tab.werte(_knopf(k) + ".click()")
            (neu,) = [p for p in ablage.glob("vis-*") if p.name not in fertig]
            _warte(lambda: _zettel(neu)["status"] == bruecke.STATUS_QUEUED, "die Freigabe")
            _heim_pc(neu, vorlage, bool(fertig), lizenz)
            fertig.add(neu.name)
            tab.warte_auf(f"document.querySelectorAll('[data-testid=\"render-bild\"]').length && "
                          f"({_knopf('render-ausfuehren')} || {{}}).disabled === false", frist=30)
        tab.warte_auf(f"!!{_knopf('render-verlauf-umschalten')}")
        tab.werte(f"(b => b.getAttribute('aria-expanded') === 'false' && b.click())"
                  f"({_knopf('render-verlauf-umschalten')})")
        tab.warte_auf(f"!!{_knopf('render-verlauf-bild')}")
        tab.werte(_knopf("render-verlauf-bild") + ".click()")
        tab.warte_auf(f"!!{_knopf('render-verlauf-gross-nebeneinander')}")
        assert ("Qwen" in tab.werte(_knopf("render-verlauf-gross") + ".textContent")) == bool(lizenz)
        yield tab


#: Alles, was die Proben brauchen, in einem Zug: Kanten sind [links, oben, rechts, unten].
_MASSE = """(() => {
  const K = (e) => { const r = e.getBoundingClientRect(); return [r.left, r.top, r.right, r.bottom]; };
  const box = document.querySelector('[data-testid="render-verlauf-gross"]');
  const eins = (s) => K(box.querySelector(s));
  return {
    box: K(box), kopf: eins('.vis-verlauf-gross-kopf'), fuss: eins('.vis-ablage-zeile--fuss'),
    knoepfe: [...box.querySelectorAll('button, .vis-gross-schalter')].map((b) => {
      const [l, o, r, u] = K(b);
      const treffer = [[.5, .5], [.5, .06], [.5, .94], [.06, .5], [.94, .5]].map(([x, y]) => {
        const t = document.elementFromPoint(l + (r - l) * x, o + (u - o) * y); return !!t && b.contains(t); });
      return {name: b.dataset.testid || b.className, kanten: [l, o, r, u], treffer: treffer.every(Boolean)}; }),
    bilder: [...box.querySelectorAll('.vis-verlauf-gross-inhalt img')].map((i) => ({bild: K(i),
      feld: K(i.closest('.vis-gross-reihe-bild, .vis-verlauf-gross-bild')), geladen: i.naturalWidth > 0,
      einpassen: getComputedStyle(i).objectFit})),
    marken: [...box.querySelectorAll('.vis-gross-deckung')].map(K),
    schrift: [...box.querySelectorAll('.vis-gross-reihe-zelle figcaption')].map((f) => {   // der Text, nicht sein Kasten
      const r = document.createRange(); r.selectNodeContents(f); return K(r); }),
    rollt: [box, ...box.querySelectorAll('.vis-verlauf-gross-kopf, .vis-verlauf-gross-inhalt, .vis-gross-reihe')]
      .filter((e) => e.scrollHeight > e.clientHeight + 1).map((e) => e.className),
  };
})()"""


def _stelle(tab, breite: int, hoehe: int, modus: str, thema: str = "orbit") -> dict:
    tab.fenster(breite, hoehe)
    tab.werte(f"document.documentElement.dataset.theme = '{thema}'")
    tab.werte(_knopf(f"render-verlauf-gross-{modus}") + ".click()")
    tab.warte_auf(_knopf("render-verlauf-gross") + f".dataset.modus === '{modus}'")
    vorher = None
    for _ in range(40):         # bis nichts mehr gleitet
        time.sleep(0.1)
        masse = tab.werte(_MASSE)
        if masse == vorher:
            break
        vorher = masse
    assert len(masse["bilder"]) == (1 if modus == "einzeln" else 2)
    assert all(b["geladen"] for b in masse["bilder"])
    return masse


def _jede_lage(tab, themen=("orbit",)):
    for breite, hoehe in FENSTER:
        for modus in MODI:
            for thema in themen:
                yield f"{breite}x{hoehe} {modus} {thema}", hoehe, _stelle(tab, breite, hoehe, modus, thema)


def test_jeder_knopf_ist_ganz_sichtbar_und_treffbar(ansicht):
    """An der Basis lag «Exportieren» bei 1024x640 auf dem Bild: noch treffbar, aber nicht mehr auf seiner Zeile."""
    maengel = []
    for wo, _, m in _jede_lage(ansicht, ("paper", "orbit")):
        assert {"render-verlauf-schliessen", "render-verlauf-gross-exportieren"} <= {k["name"] for k in m["knoepfe"]}
        for k in m["knoepfe"]:
            (l, o, r, u), (bl, bo, br, bu) = k["kanten"], m["box"]
            if not (l >= bl and o >= bo and r <= br and u <= bu):
                maengel.append(f"{wo}: {k['name']} ragt aus der Ansicht")
            elif not k["treffer"]:
                maengel.append(f"{wo}: {k['name']} ist verdeckt")
            for b in m["bilder"] if k["name"] != REIHENBILD else []:
                fl, fo, fr, fu = b["feld"]
                if min(r, fr) - max(l, fl) > 1 and min(u, fu) - max(o, fo) > 1:
                    maengel.append(f"{wo}: {k['name']} liegt auf dem Bild")
    assert not maengel, "\n".join(maengel)


def test_das_bild_gibt_hoechstens_die_zusaetzlichen_kopfzeilen_her_und_nichts_rollt(ansicht):
    """Ohne Umbruch bleibt die Höhe, die die Ansicht immer hatte (Fenster weniger 188 px)."""
    for wo, hoehe, m in _jede_lage(ansicht):
        # Ein Knopf und sein Abstand; nebeneinander ist auch jedes Bild ein Knopf, das zählt hier nicht.
        zeile = 12 + max(k["kanten"][3] - k["kanten"][1] for k in m["knoepfe"] if k["name"] != REIHENBILD)
        umbruch = round((m["kopf"][3] - m["kopf"][1]) / zeile) - 1
        assert m["fuss"][1] - m["kopf"][3] >= hoehe - 188 - umbruch * zeile - 1, wo
        assert m["rollt"] == [], wo
        if len(m["bilder"]) == 1:
            assert abs(m["bilder"][0]["feld"][3] - m["fuss"][1]) <= 1, wo      # das Bild nimmt den ganzen Platz
        else:
            _reihe_ist_ausgeschoepft(m, wo)


def _reihe_ist_ausgeschoepft(m: dict, wo: str) -> None:
    """Unter den Bildern steht nur ihre Unterschrift; die Marke liegt auf dem Bild und kostet keine Höhe."""
    rand = m["bilder"][0]["feld"][1] - m["kopf"][3]
    schrift = max(k[3] - k[1] for k in m["schrift"])
    for b in m["bilder"]:
        frei = m["fuss"][1] - b["feld"][3] - schrift - rand
        assert 0 <= frei <= 10, f"{wo}: {frei} px verschenkt"
    (marke,), feld = m["marken"], m["bilder"][0]["feld"]
    assert marke[0] >= feld[0] - 1 and marke[1] >= feld[1] - 8 and marke[1] <= feld[1] + 16, (wo, marke, feld)
    assert marke[2] <= feld[2] and marke[3] - marke[1] < 30, (wo, marke, feld)


def test_nebeneinander_stehen_die_bilder_auf_gleicher_hoehe_und_sind_gleich_gross(ansicht):
    for breite, hoehe in FENSTER:
        for lange_unterschrift in (False, True):
            _stelle(ansicht, breite, hoehe, "nebeneinander")
            if lange_unterschrift:
                ansicht.werte("document.querySelector('.vis-gross-reihe-zelle figcaption')"
                              ".append(' · ein langer Zusatz, der umbricht'.repeat(6))")
            m = _stelle(ansicht, breite, hoehe, "nebeneinander")
            links, rechts = (b["feld"] for b in m["bilder"])
            wo = f"{breite}x{hoehe}, lange Unterschrift {lange_unterschrift}: {links} {rechts}"
            assert links[2] <= rechts[0], wo
            assert abs(links[1] - rechts[1]) <= 1 and abs(links[3] - rechts[3]) <= 1, wo
            assert abs((links[2] - links[0]) - (rechts[2] - rechts[0])) <= 1, wo
            assert links[3] - links[1] > 240, wo
            assert m["rollt"] == [], wo
            _reihe_ist_ausgeschoepft(m, wo)
        _stelle(ansicht, breite, hoehe, "einzeln")      # die Reihe entsteht danach neu, ohne den Zusatz


def test_das_bild_liegt_auf_einen_bildpunkt_in_seinem_feld(ansicht):
    for wo, _, m in _jede_lage(ansicht):
        for b in m["bilder"]:
            assert max(abs(x - y) for x, y in zip(b["bild"], b["feld"])) <= 1, (wo, b)
            assert b["bild"][1] >= m["kopf"][3] - 1 and b["bild"][3] <= m["fuss"][1] + 1, (wo, b)
            assert b["einpassen"] == "contain", wo
        if len(m["bilder"]) == 1:
            # WebKit rechnet die Höhe des Bilds nur in einer festen Rasterzeile neu (gemessen in WebKitGTK).
            feld = ansicht.werte("""(() => { const e = document.querySelector('.vis-gross .vis-verlauf-gross-bild'),
                s = getComputedStyle(e); return [s.display, s.gridTemplateRows, s.gridTemplateColumns, s.overflow,
                e.clientHeight, e.clientWidth]; })()""")
            assert feld[0] == "grid" and feld[3] == "visible", (wo, feld)
            assert abs(float(feld[1].removesuffix("px")) - feld[4]) <= 1, (wo, feld)
            assert abs(float(feld[2].removesuffix("px")) - feld[5]) <= 1, (wo, feld)
