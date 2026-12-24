"""A1508 «Handy rollt nicht quer»: Die Seite ist am Handy nie breiter als das Fenster, und nichts geht dabei verloren.

Eine Rasterspalte wird nicht schmaler als ihr breitester Inhalt. Eine Knopfzeile, ein Eingabefeld und ein langer
Dateiname zogen die ganze Seite auf über 900 Punkte. Dazu drei Stellen aus den Gegenlesungen von A1444 und A1490.
Gefahren in Chromium gegen den echten ``server.py``.
"""
from __future__ import annotations

import json
import time
import urllib.request

import pytest
import test_a1291_varianten as r
import test_a1444_lauf_in_jedem_fenster as z
from aiimaging import arbeitsgang, projekt
from conftest import _mini_png
from test_a0851_klick_zum_bild import _Flaeche, _Offen, server_modul  # noqa: F401 (Vorrichtung)
from test_a1197_z_oben import SZENE_Y_OBEN
from test_a1198_hochachse_vorschlag import _schreibe
from test_a1490_lauf_oben import RUHE, ZEILE

browser, werk, eigener_laufstand = r.browser, r.werk, z.eigener_laufstand
FRIST = z.FRIST
LANG = "Wohnhaus_Kirchweg_Variante_B_Strassenansicht_Abend_mit_Baeumen_und_Vordach_Stand_Dezember.glb"
#: Jeder Rechner hat eine andere Schrift, und manche läuft breiter (DejaVu Sans auf GitHub: Seite 1056 bei Fenster 960).
#: Der Abstand der Buchstaben macht jede Schrift breit, auch wo DejaVu Sans fehlt.
BREITE_SCHRIFT = "body, input, button, select { font-family: 'DejaVu Sans', Verdana, sans-serif; letter-spacing: .06em }"
OFFEN = "document.querySelectorAll('.felder').forEach((e) => { e.hidden = false; })"
#: Wie breit die Seite ist, und welche Stücke über den rechten Rand ragen (ohne solche in einer rollenden Fläche).
BREIT = """(() => { const w = document.documentElement.clientWidth;
  const rollt = (e) => { for (let p = e.parentElement; p && p !== document.body; p = p.parentElement)
    if (/auto|scroll/.test(getComputedStyle(p).overflowX) && p.getBoundingClientRect().right <= w + .5) return true;
    return false; };
  return {fenster: innerWidth, seite: document.documentElement.scrollWidth,
    drueber: [...document.querySelectorAll('body *')].filter((e) => { const b = e.getBoundingClientRect();
      return e.getClientRects().length && (b.right > w + .5 || b.left < -.5) && !rollt(e); })
      .map((e) => `${e.tagName} ${e.id} ${e.className}`).slice(0, 12)}; })()"""
#: Was rechts aus seiner Karte ragt, auch wenn das Fenster breit genug ist.
AUS_DER_KARTE = """[...document.querySelectorAll('main section *')].filter((e) => e.getClientRects().length
  && e.getBoundingClientRect().right > e.closest('section').getBoundingClientRect().right + .5)
  .map((e) => `${e.tagName} ${e.id} ${e.className}`).slice(0, 12)"""
#: Jedes Bedienstück: seine Höhe, ob sein Text ganz Platz hat, und ob ein Finger in seiner Mitte es trifft.
BEDIENT = """(() => [...document.querySelectorAll('button, input, select, a, summary')].filter((e) => e.getClientRects().length)
  .map((e, i) => { e.scrollIntoView({block: 'center'}); const k = e.getClientRects()[0], b = e.getBoundingClientRect();
    const t = document.elementFromPoint(k.left + k.width / 2, k.top + k.height / 2);
    return {name: `${i} ${e.tagName} ${e.id || e.dataset.name || e.textContent.trim().slice(0, 30)}`, hoch: b.height, breit: b.width,
      links: b.left, rechts: b.right, knapp: e.tagName === 'BUTTON' && e.scrollWidth > e.clientWidth + 1,
      frei: !!t && (t === e || e.contains(t) || t.contains(e) && t.tagName === 'LABEL')}; }))()"""
#: Sätze, deren Text breiter ist als ihr Kasten und dort abgeschnitten wird.
ABGESCHNITTEN = """[...document.querySelectorAll('main *, header *')].filter((e) => e.getClientRects().length
  && !/^(INPUT|SELECT|OPTION|CANVAS|IMG|TEXTAREA)$/.test(e.tagName) && !e.closest('svg') && e.innerText
  && getComputedStyle(e).overflowX !== 'visible' && e.scrollWidth > e.clientWidth + 1)
  .map((e) => `${e.tagName} ${e.id} ${e.className}`)"""

#: Gewöhnliche Wörter (bis 16 Buchstaben), die mitten entzwei gehen und auf zwei Zeilen stehen.
ZERBROCHEN = r"""(() => { const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT), aus = []; let n;
  while ((n = w.nextNode())) { if (n.parentElement.closest('script, style, option, svg') || !n.parentElement.getClientRects().length) continue;
    for (const m of n.data.matchAll(/[A-Za-zÄÖÜäöüß]{2,16}(?![A-Za-z0-9_./-])/g)) { if (/[\w./-]/.test(n.data[m.index - 1] || '')) continue;
      const b = document.createRange(); b.setStart(n, m.index); b.setEnd(n, m.index + m[0].length);
      if (new Set([...b.getClientRects()].map((x) => Math.round(x.top))).size > 1) aus.push(m[0]); } }
  return aus; })()"""


def _passt(tab, wann: str) -> None:
    g = tab.werte(BREIT)
    assert g["seite"] <= g["fenster"] and not g["drueber"], (wann, g)
    assert tab.werte(AUS_DER_KARTE) == [], wann


def _lange_mappe(ort):
    arbeitsgang.lege_an(ort / "Haus A", _schreibe(ort / LANG, SZENE_Y_OBEN), einstellungen={
        "prompt": "Abendlicht", "seed": r.ERSTE, "up_axis": "Y"})
    return ort / "Haus A"


def _volle_mappe(ort, bilder: int = 4):
    """Vier grosse Bilder aus einer Reihe, dazu eine Skizze in der Warteschlange."""
    mappe = _lange_mappe(ort)
    arbeitsgang.rechne(mappe, ausfuehrer=r.Werkbank().tabelle(), cache=None, varianten=bilder)
    for datei in mappe.rglob("*.png"):
        datei.write_bytes(_mini_png(1600, 900))
    projekt.benenne(mappe, titel=LANG, bild=projekt.oeffne(mappe)["projekt"]["bilder"][0]["bild"])
    return mappe


def _zeichne(tab) -> None:
    tab.werte("document.getElementById('tafel').scrollIntoView({block: 'center'})")
    tab.warte_auf("document.getElementById('unterlagenbild').naturalWidth > 0", frist=FRIST)
    tab.werte("""(() => { const t = document.getElementById('tafel'), b = t.getBoundingClientRect();
      t.setPointerCapture = () => {};
      const e = (n, x, y) => t.dispatchEvent(new PointerEvent(n, {bubbles: true, pointerId: 1, pointerType: 'mouse',
        isPrimary: true, buttons: 1, clientX: b.left + x, clientY: b.top + y}));
      e('pointerdown', 20, 20); e('pointermove', 60, 60); e('pointermove', 90, 60); e('pointerup', 90, 60); })()""")
    tab.klicke("#skizzeAblegen")
    tab.warte_auf("document.querySelectorAll('.schlange .eintrag').length > 0", frist=8)


# -------------------------------------------------------------------------- Sätze 1 und 3
@pytest.mark.parametrize("breite, schrift", [(320, ""), (360, ""), (390, ""), (320, BREITE_SCHRIFT)],
                         ids=lambda w: str(w) if isinstance(w, int) else "breite-schrift" if w else "eigene-schrift")
def test_vor_waehrend_und_nach_dem_lauf_passt_die_seite(browser, server_modul, werk, tmp_path, breite, schrift):
    w = werk(halt_bei=21)
    with _Flaeche(server_modul, _lange_mappe(tmp_path)) as adresse, _Offen(browser, adresse, breite, 844) as a:
        a.werte(f"document.head.insertAdjacentHTML('beforeend', {json.dumps('<style>' + schrift + '</style>')})")
        assert LANG in a.werte("document.getElementById('modell').innerText")
        _passt(a, "vor dem Lauf")
        a.werte(OFFEN)
        _passt(a, "mit offenen Knoten")
        r._starte(a, 1)
        assert r._bis_zum_ende(a, adresse)["karten"] == 1
        _passt(a, "mit einem Bild")
        a.werte("""(() => { const s = document.querySelector('[data-name="seed"]'); s.value = '20';
            s.dispatchEvent(new Event('input', {bubbles: true})); s.dispatchEvent(new Event('change', {bubbles: true})); })()""")
        r._starte(a, 3)
        assert w.erreicht.wait(30)
        a.warte_auf("/Variante 2/.test(document.getElementById('laufknoten').textContent)", frist=FRIST)
        _passt(a, "während des Laufs")
        w.weiter.set()
        assert r._bis_zum_ende(a, adresse)["karten"] == 4
        _passt(a, "nach dem Lauf")


@pytest.mark.parametrize("breite, schrift", [
    *((b, "") for b in (320, 360, 390, 430, 667, 820, 899, 900, 959, 960, 1024)),
    *((b, BREITE_SCHRIFT) for b in (320, 360, 900, 959, 960, 1024, 1100, 1440))],
    ids=lambda w: str(w) if isinstance(w, int) else "breite-schrift" if w else "eigene-schrift")
def test_mit_vier_grossen_bildern_und_einer_skizze_passt_die_seite(browser, server_modul, werk, tmp_path, breite, schrift):
    werk()
    mappe = _volle_mappe(tmp_path)
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse, breite, 844) as a:
        a.werte(f"document.head.insertAdjacentHTML('beforeend', {json.dumps('<style>' + schrift + '</style>')})")
        _zeichne(a)
        # Auch die Skizze trägt einen langen Namen, und ein Bild zeigt Vorher und Nachher.
        projekt.benenne(mappe, titel=LANG, skizze=projekt.oeffne(mappe)["projekt"]["skizzen"][0]["skizze"])
        a.werte(z._VORHER_NACHHER)
        a.werte("laden()")
        a.warte_auf("document.querySelectorAll('.umschalter button').length === 2 && "
                    f"document.getElementById('schlange').innerText.includes({json.dumps(LANG)})", frist=FRIST)
        for knopf in (0, 1):
            a.werte(f"document.querySelectorAll('.umschalter button')[{knopf}].click()")
            _passt(a, f"Vorher und Nachher {knopf}")
        a.werte(OFFEN)
        a.werte("[...document.querySelectorAll('#bilder .bild button, .schlange button')].filter((k) => /enennen$/.test(k.textContent)).forEach((k) => k.click())")
        assert a.werte("document.querySelectorAll('.benennen input').length") == 5
        assert a.werte("document.querySelectorAll('#bilder .bild').length") == 4
        _passt(a, "voll")
        a.werte("document.getElementById('stand').textContent = 'Der Lauf liess sich nicht starten: ' + 'x'.repeat(90)")
        _passt(a, "mit einem Fehlersatz ohne Trennstelle")


# --------------------------------------------------------------------------------- Satz 2
@pytest.mark.parametrize("breite", [360, 390])
def test_nichts_ist_abgeschnitten_verdeckt_oder_kleiner(browser, server_modul, werk, tmp_path, breite):
    werk()
    with _Flaeche(server_modul, _volle_mappe(tmp_path)) as adresse, _Offen(browser, adresse, 1440, 844) as a:
        _zeichne(a)
        a.werte(OFFEN)
        gross = {k["name"]: k for k in a.werte(BEDIENT)}
        a.fenster(breite, 844)
        time.sleep(0.3)
        schmal = a.werte(BEDIENT)
        assert len(schmal) == len(gross) > 40
        for k in schmal:
            assert k["hoch"] >= min(44, gross[k["name"]]["hoch"] - 0.5), ("kleiner als bisher", k)
            assert k["frei"] and not k["knapp"], ("verdeckt oder abgeschnitten", k)
            assert k["links"] >= 0 and k["rechts"] <= breite, ("ausserhalb", k)
            assert k["breit"] >= min(44, gross[k["name"]]["breit"] - 0.5), ("zu schmal", k)
        assert a.werte(ABGESCHNITTEN) == []
        assert a.werte(ZERBROCHEN) == []


def test_das_m_steht_bei_der_augenhoehe(browser, server_modul, werk, tmp_path):
    werk()
    with _Flaeche(server_modul, _volle_mappe(tmp_path)) as adresse, _Offen(browser, adresse, 390, 844) as a:
        feld, einheit = a.werte("""(() => { const e = document.getElementById('augenhoeheRiss');
            const b = e.getBoundingClientRect(), m = e.nextElementSibling.getBoundingClientRect();
            return [[b.top, b.bottom, b.right], [(m.top + m.bottom) / 2, m.left]]; })()""")
        assert feld[0] < einheit[0] < feld[1] and einheit[1] >= feld[2], (feld, einheit)


# ------------------------------------------------------------------ Der Knopf der Skizze
@pytest.mark.parametrize("lage", ["center", "end"])
@pytest.mark.parametrize("groesse", [(1440, 900), (1024, 640), (390, 844)], ids=lambda g: f"{g[0]}x{g[1]}")
def test_in_die_mappe_legen_wandert_nicht(browser, server_modul, werk, tmp_path, groesse, lage):
    w = werk()
    oben = "document.getElementById('skizzeAblegen').getBoundingClientRect().top"
    with z._zwei(browser, server_modul, r._mappe(tmp_path)) as (adresse, a, b):
        b.fenster(*groesse)
        r._starte(a, 1)
        r._bis_zum_ende(a, adresse)
        b.warte_auf("document.querySelectorAll('#bilder .bild').length > 0", frist=10)
        b.warte_auf(RUHE, frist=30)
        time.sleep(0.5)
        b.werte(f"document.getElementById('skizzeAblegen').scrollIntoView({{block: '{lage}'}})")
        reihe, karte = [b.werte(oben)], b.werte("document.getElementById('lauf').offsetHeight")
        w.halt_bei = r.MITTLERE
        r._starte(a, 3)
        assert w.erreicht.wait(30)
        b.warte_auf("/Variante 2/.test(document.getElementById('laufknoten').textContent)", frist=FRIST)
        for _ in range(8):
            reihe.append(b.werte(oben))
            time.sleep(0.1)
        assert b.werte("document.getElementById('lauf').offsetHeight") > karte + 20, "die Karte wuchs nicht"
        w.weiter.set()
        b.warte_auf(RUHE, frist=30)
        for _ in range(12):
            reihe.append(b.werte(oben))
            time.sleep(0.1)
        assert max(reihe) - min(reihe) <= 2, reihe


@pytest.mark.parametrize("nach, hilft", [(0, True), (6, True), (0, False)], ids=["gleich", "spaeter", "wie-safari"])
def test_auch_eine_neue_zeile_mitten_im_lauf_schiebt_ihn_nicht(browser, server_modul, werk, tmp_path, nach, hilft):
    """Mit jedem erledigten Schritt kann die Karte wachsen; Chromium hält die Stelle dabei nicht immer von selbst, Safari nie."""
    w = werk(halt_bei=r.ERSTE)
    oben = "document.getElementById('skizzeAblegen').getBoundingClientRect().top"
    with z._zwei(browser, server_modul, _volle_mappe(tmp_path)) as (_adresse, a, b):
        if not hilft:
            b.werte("document.head.insertAdjacentHTML('beforeend', '<style>* { overflow-anchor: none !important }</style>')")
        b.werte("document.getElementById('skizzeAblegen').scrollIntoView({block: 'center'})")
        r._starte(a, 1)
        assert w.erreicht.wait(30)
        b.warte_auf("!!laufUhr && !document.getElementById('lauf').hidden", frist=FRIST)
        time.sleep(nach)
        vorher, hoch = b.werte(oben), b.werte("document.getElementById('lauf').offsetHeight")
        b.werte("""(() => { const e = fetch; window.fetch = async (u, o) => { const x = await e(u, o);
            if (!String(u).includes('/api/fortschritt')) return x; const f = await x.json();
            return new Response(JSON.stringify({...f, fertige: Array.from({length: 60}, () => (f.fertige || [])[0] || 'geometrie')})); }; })()""")
        b.warte_auf(f"document.getElementById('lauf').offsetHeight > {hoch} + 15", frist=FRIST)
        time.sleep(0.3)
        assert abs(b.werte(oben) - vorher) <= 2
        w.weiter.set()
        b.warte_auf(RUHE, frist=30)


# ------------------------------------------------------- Der eigene Lauf nur einmal (A1490)
ANGEHALTEN = """(() => { window.echt = fetch; window.zu = true; window.fetch = async (u, o) => {
    while (window.zu && String(u).includes('/api/fortschritt')) await new Promise((j) => setTimeout(j, 20));
    return echt(u, o); }; })()"""


@pytest.mark.parametrize("wie", ["rechnen", "skizze"])
def test_sofort_nach_dem_ende_neu_gerechnet_steht_er_nur_einmal(browser, server_modul, werk, tmp_path, wie):
    """Das Ende des vorigen Laufs hat die Seite noch nicht gesehen, da startet sie schon den nächsten."""
    w = werk(halt_bei=r.ERSTE)
    mappe = _volle_mappe(tmp_path)
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse) as a:
        _zeichne(a)
        r._starte(a, 1)
        assert w.erreicht.wait(30)
        a.warte_auf("letzterStand && letzterStand.laeuft && eigenerLauf === letzterStand.lauf", frist=FRIST)
        a.werte(ANGEHALTEN)
        w.weiter.set()
        ende = time.time() + 20
        while r._api(adresse)["laeuft"]:
            assert time.time() < ende
            time.sleep(0.05)
        w.erreicht.clear()
        w.weiter.clear()
        if wie == "rechnen":
            w.halt_bei = r.MITTLERE
            r._starte(a, 3)
            assert w.erreicht.wait(30)
        else:
            # Die Skizze startet über ihren eigenen Weg; der Dienst antwortet hier wie beim Start eines Laufs.
            a.werte("""(() => { const vorher = window.fetch; window.fetch = async (u, o) => String(u).includes('/api/rechne-skizze')
                ? new Response(JSON.stringify({gestartet: true})) : vorher(u, o); })()""")
            w.halt_bei = r.MITTLERE
            anfrage = urllib.request.Request(adresse + "api/rechne", json.dumps(
                {"ordner": str(mappe), "varianten": 3, "trotz_aenderung": True}).encode(), {"Content-Type": "application/json"})
            assert json.loads(urllib.request.urlopen(anfrage, timeout=20).read()).get("gestartet")
            assert w.erreicht.wait(30)
            a.werte("[...document.querySelectorAll('.schlange button')].find((k) => /echnen/.test(k.textContent)).click()")
            a.warte_auf("document.getElementById('stand').textContent === 'rechnet …'", frist=FRIST)
        a.werte("window.zu = false")
        a.warte_auf("/Variante 2/.test(document.getElementById('laufknoten').textContent)", frist=FRIST)
        for _ in range(12):
            assert a.werte(ZEILE) is None and a.werte("document.getElementById('stand').textContent") == "rechnet …"
            time.sleep(0.1)
        w.weiter.set()
        a.warte_auf(RUHE, frist=30)


def test_eine_spaete_antwort_zum_vorigen_lauf_gilt_nicht_als_der_eigene(browser, server_modul, werk, tmp_path):
    werk()
    with _Flaeche(server_modul, r._mappe(tmp_path)) as adresse, _Offen(browser, adresse) as a:
        g = a.werte("""(() => { const stand = (lauf) => ({laeuft: true, lauf, ordner: offenerOrdner, nummer: 1, von: 4});
            letzterStand = stand('alt'); eigenerLauf = 'alt'; endeAusstehend = true;
            document.getElementById('stand').textContent = 'rechnet …';
            eigenerBeginnt(); const z = () => !document.getElementById('laufoben').hidden, aus = [];
            for (const l of ['alt', 'neu', 'neu', 'fremd']) { zeigeLaufOben(stand(l)); aus.push(z()); }
            return aus; })()""")
        assert g == [False, False, False, True]


# ----------------------------------------------------------- Der Fokus bei einer Lücke (A1490)
@pytest.mark.parametrize("groesse", [(390, 844), (1440, 900)], ids=lambda g: f"{g[0]}x{g[1]}")
def test_scheitert_eine_abfrage_bleibt_der_fokus(browser, server_modul, werk, tmp_path, groesse):
    w = werk(halt_bei=r.ERSTE)
    fokus = "document.activeElement.id"
    with z._zwei(browser, server_modul, r._mappe(tmp_path)) as (_adresse, a, b):
        b.fenster(*groesse)
        r._starte(a, 1)
        assert w.erreicht.wait(30)
        b.warte_auf(f"!!{ZEILE}", frist=FRIST)
        text = b.werte(ZEILE)["text"]
        b.werte("document.getElementById('laufoben').focus()")
        b.werte("""(() => { const e = fetch; window.weg = 0; window.fetch = (u, o) => !window.weg
            && String(u).includes('/api/fortschritt') ? (window.weg++, Promise.reject(new Error('weg'))) : e(u, o); })()""")
        b.warte_auf("window.weg === 1", frist=FRIST)
        time.sleep(0.2)
        assert b.werte(fokus) == "laufoben"
        assert "Rechnet" not in b.werte(ZEILE)["text"], "behauptet einen Lauf, von dem niemand weiss"
        b.warte_auf(f"({ZEILE} || {{}}).text === {json.dumps(text)}", frist=FRIST + 1)
        assert b.werte(fokus) == "laufoben"
        w.weiter.set()
        b.warte_auf(RUHE, frist=30)
        time.sleep(0.4)
        assert b.werte(fokus) == "lauf"
