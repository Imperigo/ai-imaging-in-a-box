"""A1490 «Lauf steht oben»: Rechnet ein anderes Fenster, nennt es der Kopf der Seite, mit einem Weg zur Karte des Laufs.

Befund B1 der Gegenlesung zu A1444: Am Handy erscheint der fremde Lauf weit unter dem sichtbaren Teil, und der Kopf
nannte ihn nicht. Gefahren wie A1444: zwei Fenster in Chromium gegen den echten ``server.py``.
"""
from __future__ import annotations

import json
import time

import pytest
import test_a1291_varianten as r
import test_a1444_lauf_in_jedem_fenster as z
from test_a0851_klick_zum_bild import _Flaeche, _Offen, server_modul  # noqa: F401 (Vorrichtung)

browser, werk, eigener_laufstand = r.browser, r.werk, z.eigener_laufstand
FRIST = z.FRIST
MASSE = [(390, 844), (844, 390), (768, 1024), (820, 1180), (1024, 640), (1440, 900)]
GROESSEN = pytest.mark.parametrize("groesse", MASSE, ids=[f"{b}x{h}" for b, h in MASSE])
ZEILE = """(() => { const e = document.getElementById('laufoben'); if (!e || !e.getClientRects().length) return null;
    const r = e.getBoundingClientRect();
    return {text: e.textContent, oben: r.top, unten: r.bottom, links: r.left, rechts: r.right, hoch: r.height,
            imKopf: !!e.closest('header')}; })()"""
RUHE = ("!laufUhr && !endeAusstehend && !document.getElementById('lauf').hidden && "
        "/fertig|angehalten|fehlgeschlagen/.test(document.getElementById('laufzeichen').textContent) && "
        "/Bild/.test(document.getElementById('stand').textContent)")
#: Schreibt mit, was ein Vorleseprogramm aus dem Kopf hört: jede Änderung in einem Bereich, der sich selbst meldet.
HOERT = """(() => { window.gehoert = []; new MutationObserver((l) => { for (const m of l) {
    const n = m.target.nodeType === 1 ? m.target : m.target.parentElement;
    const live = n && n.closest('[aria-live="polite"], [aria-live="assertive"], [role="status"], [role="alert"]');
    if (live && live.closest('header') && live.textContent.trim()) gehoert.push(live.textContent.trim()); } })
    .observe(document.body, {childList: true, characterData: true, subtree: true}); })()"""


def _im_blick(tab, kennung: str) -> bool:
    return tab.werte(f"(() => {{ const r = document.getElementById('{kennung}').getBoundingClientRect();"
                     " return r.height > 0 && r.top >= 0 && r.bottom <= innerHeight; })()")


# --------------------------------------------------------------------------------- Satz 1
@GROESSEN
@pytest.mark.parametrize("schema", ["light", "dark"])
def test_der_kopf_nennt_den_lauf_und_fuehrt_zur_karte(browser, server_modul, werk, tmp_path, groesse, schema):
    w = werk(halt_bei=r.MITTLERE)
    with z._zwei(browser, server_modul, r._mappe(tmp_path)) as (_adresse, a, b):
        b.fenster(*groesse)
        b.rufe("Emulation.setEmulatedMedia", features=[{"name": "prefers-color-scheme", "value": schema}])
        assert b.werte(ZEILE) is None and b.werte("scrollY") == 0
        breit = b.werte("document.documentElement.scrollWidth")
        r._starte(a)
        assert w.erreicht.wait(30)
        b.warte_auf(f"/Variante 2 von 3/.test(({ZEILE} || {{}}).text)", frist=FRIST)
        g = b.werte(ZEILE)
        nummer = b.werte("`${letzterStand.nummer} von ${letzterStand.von}`")
        assert g["imKopf"] and nummer in g["text"], (g, nummer)
        assert g["oben"] >= 0 and g["unten"] <= groesse[1] and g["links"] >= 0 and g["rechts"] <= groesse[0], g
        rand = b.werte("['top', 'bottom'].map((s) => parseFloat(getComputedStyle(document.getElementById('laufoben'), '::after')[s]))")
        assert g["hoch"] - sum(rand) >= 44, "zu klein zum Tippen"
        assert b.werte("document.documentElement.scrollWidth") == breit, "die Zeile macht die Seite breiter"
        b.klicke("#laufoben")
        time.sleep(0.2)
        assert _im_blick(b, "abbrechen") and _im_blick(b, "laufknoten")
        # Der Fokus steht auf der Karte, nicht auf dem Knopf: Ein zweites Enter bricht nichts ab.
        assert b.werte("document.activeElement.id") == "lauf"
        b.taste_tab()
        assert b.werte("document.activeElement.id") == "abbrechen"
        w.weiter.set()
        b.warte_auf(RUHE, frist=30)
        assert b.werte(ZEILE) is None


@GROESSEN
@pytest.mark.parametrize("bilder", [1, 3])
def test_wer_die_seite_waehrend_des_laufs_oeffnet_sieht_ihn_oben(browser, server_modul, werk, tmp_path, groesse, bilder):
    w = werk(halt_bei=r.ERSTE if bilder == 1 else r.MITTLERE)
    with _Flaeche(server_modul, r._mappe(tmp_path)) as adresse, _Offen(browser, adresse) as a:
        r._starte(a, bilder)
        assert w.erreicht.wait(30)
        with _Offen(browser, adresse, *groesse) as b:
            b.warte_auf(f"!!{ZEILE}", frist=FRIST)
            time.sleep(0.5)
            g = b.werte(ZEILE)
            assert g["oben"] >= 0 and g["unten"] <= groesse[1] and b.werte("scrollY") == 0, g
            w.weiter.set()
            b.warte_auf(RUHE, frist=30)


def test_ein_abbruch_steht_auch_oben(browser, server_modul, werk, tmp_path):
    w = werk(halt_bei=r.ERSTE)
    with z._zwei(browser, server_modul, r._mappe(tmp_path)) as (_adresse, a, b):
        r._starte(a, 1)
        assert w.erreicht.wait(30)
        b.warte_auf(f"!!{ZEILE}", frist=FRIST)
        b.klicke("#laufoben")
        b.klicke("#abbrechen")
        b.warte_auf(f"/[Aa]bbruch/.test(({ZEILE} || {{}}).text)", frist=FRIST)
        w.weiter.set()
        b.warte_auf(RUHE, frist=30)
        assert b.werte(ZEILE) is None


# --------------------------------------------------------------------------------- Satz 2
@GROESSEN
def test_nichts_springt_und_getipptes_bleibt(browser, server_modul, werk, tmp_path, groesse):
    w = werk(halt_bei=r.ERSTE)
    with z._zwei(browser, server_modul, r._mappe(tmp_path)) as (adresse, a, b):
        b.fenster(*groesse)
        z._tippe_prompt(b)
        b.werte("document.activeElement.scrollIntoView({block: 'center'})")
        vorher, waehrend, nachher = z._lauf_im_anderen(a, b, w, adresse, lambda: (b.werte(z._ANSICHT), b.werte(ZEILE)))
    assert vorher[1] is None and waehrend[1] and nachher[1] is None
    assert vorher[0]["prompt"].endswith("Morgennebel") and vorher[0]["fokus"] == "prompt"
    lagen = [g[0].pop("oben") for g in (vorher, waehrend, nachher)]
    assert max(lagen) - min(lagen) <= 1 and vorher[0] == waehrend[0] == nachher[0], (lagen, vorher, waehrend, nachher)


@GROESSEN
@pytest.mark.parametrize("bilder", [1, 3])
def test_ganz_oben_rueckt_nichts_und_die_zeile_ist_zu_sehen(browser, server_modul, werk, tmp_path, groesse, bilder):
    """Weder Feld noch Knöpfe rücken, und die Zeile liegt frei: Was unter ihrer Mitte getroffen wird, ist sie selbst."""
    w = werk(halt_bei=r.ERSTE if bilder == 1 else r.MITTLERE)
    # Unter 900 wird die Seite nach einem Lauf breiter als das Fenster (älterer Befund), darum dort nur der Kopf.
    felder = ["ordner", "laden", "rechnen", "varianten", "knoten", "stand"] + (["baum"] if groesse[0] >= 900 else [])
    lage = "[scrollY, ...%s.map((i) => Math.round(document.getElementById(i).getBoundingClientRect().top))]" % json.dumps(felder)
    with z._zwei(browser, server_modul, r._mappe(tmp_path)) as (_adresse, a, b):
        b.fenster(*groesse)
        gemessen = [b.werte(lage)]
        r._starte(a, bilder)
        assert w.erreicht.wait(30)
        b.warte_auf(f"!!{ZEILE}", frist=FRIST)
        time.sleep(1.5)
        g = b.werte(ZEILE)
        assert g["oben"] >= 0 and g["unten"] <= groesse[1] and g["rechts"] <= groesse[0], g
        treffer = "document.elementFromPoint(%f, %f).id" % ((g["links"] + g["rechts"]) / 2, (g["oben"] + g["unten"]) / 2)
        assert b.werte(treffer) == "laufoben"
        karte = "[...document.querySelectorAll('main section')].find((e) => e.getClientRects().length).getBoundingClientRect().top"
        assert g["unten"] <= b.werte(karte), "sie deckt etwas zu"
        gemessen.append(b.werte(lage))
        w.weiter.set()
        b.warte_auf(RUHE, frist=30)
        time.sleep(0.5)
        gemessen.append(b.werte(lage))
    assert gemessen[0] == gemessen[1] == gemessen[2], gemessen


@pytest.mark.parametrize("breite", [320, 390, 667, 820, 1024])
def test_auch_bei_grosser_schrift_rueckt_der_kopf_nicht(browser, server_modul, werk, tmp_path, breite):
    w = werk(halt_bei=r.MITTLERE)
    with z._zwei(browser, server_modul, r._mappe(tmp_path)) as (_adresse, a, b):
        b.fenster(breite, 844)
        b.werte("document.head.insertAdjacentHTML('beforeend', '<style>body, header * { font-size: 24px !important }</style>')")
        kopf = "[scrollY, document.querySelector('header').getBoundingClientRect().height]"
        vorher = b.werte(kopf)
        r._starte(a)
        assert w.erreicht.wait(30)
        b.warte_auf(f"!!{ZEILE}", frist=FRIST)
        time.sleep(1)
        assert b.werte(kopf) == vorher
        w.weiter.set()
        b.warte_auf(RUHE, frist=30)


def test_steht_der_fokus_auf_der_zeile_geht_er_am_ende_zur_karte(browser, server_modul, werk, tmp_path):
    w = werk(halt_bei=r.ERSTE)
    with z._zwei(browser, server_modul, r._mappe(tmp_path)) as (_adresse, a, b):
        r._starte(a, 1)
        assert w.erreicht.wait(30)
        b.warte_auf(f"!!{ZEILE}", frist=FRIST)
        b.werte("document.getElementById('laufoben').focus()")
        time.sleep(1.5)
        assert b.werte("document.activeElement.id") == "laufoben"
        rollt = b.werte("scrollY")
        w.weiter.set()
        b.warte_auf(RUHE, frist=30)
        time.sleep(0.5)
        assert b.werte("document.activeElement.id") == "lauf" and abs(b.werte("scrollY") - rollt) <= 60


@pytest.mark.parametrize("gescheitert", [False, True], ids=["gelungen", "gescheitert"])
def test_der_ausgang_steht_an_der_karte(browser, server_modul, werk, tmp_path, gescheitert):
    w = werk([r.ERSTE] if gescheitert else [], halt_bei=r.ERSTE)
    with z._zwei(browser, server_modul, r._mappe(tmp_path)) as (adresse, a, b):
        r._starte(a, 1)
        assert w.erreicht.wait(30)
        b.warte_auf(f"!!{ZEILE}", frist=FRIST)
        w.weiter.set()
        g = r._bis_zum_ende(b, adresse)
        assert b.werte(ZEILE) is None
    assert g["zeichen"] == ("fehlgeschlagen" if gescheitert else "fertig") and g["satz"], g


# --------------------------------------------------------------------------------- Satz 3
def test_der_eigene_lauf_steht_nur_einmal_im_kopf(browser, server_modul, werk, tmp_path):
    w, haus_a, haus_b = werk(halt_bei=r.ERSTE), r._mappe(tmp_path / "1"), r._mappe(tmp_path / "2", "Haus B")
    with _Flaeche(server_modul, haus_a) as adresse, _Offen(browser, adresse) as a:
        r._oeffne(a, haus_a)
        r._starte(a, 1)
        assert w.erreicht.wait(30)
        a.warte_auf("!document.getElementById('lauf').hidden && !!laufUhr", frist=FRIST)
        time.sleep(1.5)
        assert a.werte(ZEILE) is None and a.werte("document.getElementById('stand').textContent") == "rechnet …"
        # In einer anderen Mappe steht er nicht oben; zurück in seiner nennt ihn sonst niemand mehr.
        r._oeffne(a, haus_b)
        time.sleep(1.5)
        assert a.werte(ZEILE) is None
        r._oeffne(a, haus_a)
        a.warte_auf(f"!!{ZEILE}", frist=FRIST)
        w.weiter.set()
        a.warte_auf(RUHE, frist=30)


def test_oeffnet_jemand_eine_andere_mappe_verschwindet_die_zeile_sofort(browser, server_modul, werk, tmp_path):
    w, haus_a, haus_b = werk(halt_bei=r.ERSTE), r._mappe(tmp_path / "1"), r._mappe(tmp_path / "2", "Haus B")
    with z._zwei(browser, server_modul, haus_a, haus_a) as (_adresse, a, b):
        r._starte(a, 1)
        assert w.erreicht.wait(30)
        b.warte_auf(f"!!{ZEILE}", frist=FRIST)
        b.werte("clearInterval(laufUhr)")      # sonst räumte erst das nächste Nachsehen auf
        r._oeffne(b, haus_b)
        assert b.werte(ZEILE) is None


@pytest.mark.parametrize("wo", ["anderes Fenster", "dieses Fenster"])
def test_ein_vorleseprogramm_hoert_beginn_und_ende_je_einmal(browser, server_modul, werk, tmp_path, wo):
    w = werk(halt_bei=r.MITTLERE)
    with z._zwei(browser, server_modul, r._mappe(tmp_path)) as (_adresse, a, b):
        tab = a if wo == "dieses Fenster" else b
        tab.werte(HOERT)
        r._starte(a)
        assert w.erreicht.wait(30)
        tab.warte_auf("/Variante 2 von 3/.test(document.getElementById('laufknoten').textContent)", frist=FRIST)
        time.sleep(2.5)
        assert tab.werte("gehoert") == ["Ein Lauf rechnet."]
        w.weiter.set()
        tab.warte_auf(RUHE, frist=30)
        time.sleep(0.5)
        assert tab.werte("gehoert") == ["Ein Lauf rechnet.", "Lauf beendet. 3 Bilder eingetragen"]
        assert tab.werte("document.getElementById('laufansage').getBoundingClientRect().height") <= 1


def test_nach_einem_neustart_des_dienstes_hoert_niemand_den_letzten_schritt_als_ausgang(browser, server_modul, werk, tmp_path):
    """Der neue Dienst kennt den Lauf nicht: kein Ausgang, keine Karte."""
    w = werk(halt_bei=r.ERSTE)
    with z._zwei(browser, server_modul, r._mappe(tmp_path)) as (_adresse, a, b):
        b.werte(HOERT)
        r._starte(a, 1)
        assert w.erreicht.wait(30)
        b.warte_auf(f"!!{ZEILE}", frist=FRIST)
        b.werte("""(() => { const echt = window.fetch; window.fetch = (u, o) => String(u).includes('/api/fortschritt')
            ? Promise.resolve(new Response(JSON.stringify({laeuft: false, lauf: null, mappe: null, fehler: null, ergebnis: null})))
            : echt(u, o); })()""")
        b.warte_auf(f"!{ZEILE} && document.getElementById('lauf').hidden", frist=FRIST)
        time.sleep(1.5)
        assert b.werte("gehoert") == ["Ein Lauf rechnet.", "Lauf beendet."]
        w.weiter.set()
        a.warte_auf(RUHE, frist=30)


def test_auch_der_zweite_eigene_lauf_steht_nicht_doppelt(browser, server_modul, werk, tmp_path):
    w = werk(halt_bei=r.MITTLERE)
    with _Flaeche(server_modul, r._mappe(tmp_path)) as adresse, _Offen(browser, adresse) as a:
        r._starte(a, 1)
        a.warte_auf(RUHE, frist=30)
        assert not w.erreicht.is_set()
        r._starte(a, 2)
        assert w.erreicht.wait(30)
        a.warte_auf("/Variante 2/.test(document.getElementById('laufknoten').textContent)", frist=FRIST)
        time.sleep(1.2)
        assert a.werte(ZEILE) is None and a.werte("document.getElementById('stand').textContent") == "rechnet …"
        w.weiter.set()
        a.warte_auf(RUHE, frist=30)


def test_folgt_auf_den_eigenen_lauf_ein_fremder_nennt_ihn_die_zeile(browser, server_modul, werk, tmp_path):
    """Das Fenster schlief dazwischen: Es sah weder das Ende des eigenen noch den Beginn des fremden."""
    w = werk(halt_bei=r.ERSTE)
    with _Flaeche(server_modul, r._mappe(tmp_path)) as adresse, _Offen(browser, adresse) as a:
        r._starte(a, 1)
        assert w.erreicht.wait(30)
        a.warte_auf("!document.getElementById('lauf').hidden && !!laufUhr", frist=FRIST)
        time.sleep(1.2)
        assert a.werte(ZEILE) is None
        a.werte("""(() => { const echt = window.fetch; window.fetch = async (u, o) => { const x = await echt(u, o);
            if (!String(u).includes('/api/fortschritt')) return x;
            return new Response(JSON.stringify({...await x.json(), lauf: 'ein-anderer'})); }; })()""")
        a.warte_auf(f"!!{ZEILE}", frist=FRIST)
        w.weiter.set()
        a.warte_auf(RUHE, frist=30)


def test_faellt_der_dienst_aus_behauptet_der_kopf_keinen_lauf(browser, server_modul, werk, tmp_path):
    w = werk(halt_bei=r.ERSTE)
    with z._zwei(browser, server_modul, r._mappe(tmp_path)) as (_adresse, a, b):
        r._starte(a, 1)
        assert w.erreicht.wait(30)
        b.warte_auf(f"!!{ZEILE}", frist=FRIST)
        b.werte("window.echt = window.fetch; window.fetch = () => Promise.reject(new Error('weg'))")
        b.warte_auf(f"!{ZEILE}", frist=FRIST)
        b.werte("window.fetch = window.echt")
        b.warte_auf(f"!!{ZEILE}", frist=FRIST)
        w.weiter.set()
        b.warte_auf(RUHE, frist=30)
