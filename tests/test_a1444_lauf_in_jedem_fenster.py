"""A1444 «Lauf in jedem Fenster»: Ein offenes Fenster zeigt den Lauf, den ein anderes gestartet hat.

Befund der Gegenlesung zu A1362 (22.12.2026): Startete ein anderes Fenster einen Lauf, zeigte ein schon
offenes ihn erst nach dem Neuladen. Jetzt fragt ein ruhendes Fenster nach, und was dort getippt, aufgeklappt
und zu sehen ist, bleibt stehen, wenn der Lauf erscheint und wenn er endet.

Gefahren wie A1291: Chromium ohne Kopf, zwei Fenster gegen den echten ``server.py`` und die echte Kette, nur
die Rechenschritte sind Attrappen.
"""
from __future__ import annotations

import contextlib
import json
import time

import pytest
import test_a1291_varianten as r
import test_flaeche_fuer_die_app as app
from test_a0850_standpunkt_tastatur import tippe, werte
from test_a0851_klick_zum_bild import _Flaeche, _Offen, server_modul  # noqa: F401 (Vorrichtung)
from test_a1197_z_oben import SZENE_Y_OBEN
from test_a1198_hochachse_vorschlag import _mappe as _mappe_mit_grundriss


browser, werk = r.browser, r.werk
#: So lange darf es dauern, bis das andere Fenster den Lauf zeigt.
FRIST = 5.0
SICHTBAR = """(() => { const l = document.getElementById('lauf'), k = document.getElementById('abbrechen');
    return l.getClientRects().length > 0 && k.getClientRects().length > 0 && !k.disabled
           && /^render .*von/.test(document.getElementById('laufknoten').textContent)
           && /Seit .* s an diesem Schritt/.test(document.getElementById('laufsatz').textContent); })()"""


@pytest.fixture(autouse=True)
def eigener_laufstand(server_modul, monkeypatch):  # noqa: F811
    """Sonst zeigt ein frisches Fenster den Lauf der Probe davor. Am Schluss wird sein Ende abgewartet, sonst
    schriebe er noch in den Stand der nächsten Probe."""
    stand = server_modul.Laufstand()
    monkeypatch.setattr(server_modul, "LAUFSTAND", stand)
    yield
    ende = time.monotonic() + 30
    while stand.sicht()["laeuft"]:
        assert time.monotonic() < ende, "der Lauf der Probe endete nie"
        time.sleep(0.05)


@contextlib.contextmanager
def _zwei(browser, server_modul, mappe, offen_in_b=None):
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse) as a, _Offen(browser, adresse) as b:
        if offen_in_b:
            r._oeffne(b, offen_in_b)
        yield adresse, a, b


def _mitschrift(tab) -> None:
    """Merkt sich, wann das Fenster nach dem Lauf fragt."""
    tab.werte("""(() => { window.gefragt = []; const echt = window.fetch;
        window.fetch = (...a) => { if (String(a[0]).includes('/api/fortschritt')) gefragt.push(performance.now());
                                   return echt(...a); }; })()""")


def _verdeckt(tab, ja: bool) -> None:
    """Das Fenster kommt in den Hintergrund oder wieder nach vorn, wie der Browser es meldet."""
    tab.werte("Object.defineProperty(document, 'hidden', {configurable: true, get: () => %s});"
              "document.dispatchEvent(new Event('visibilitychange'))" % json.dumps(ja))


def _tippe_prompt(tab, wert: str = "Morgennebel") -> None:
    tab.werte("""(() => { const e = document.querySelector('[data-name="prompt"]');
        e.closest('.felder').hidden = false; e.focus(); e.select(); })()""")
    tippe(tab, wert)



# --------------------------------------------------------------------------------- Satz 1
def test_das_offene_fenster_zeigt_den_lauf_des_anderen(browser, server_modul, werk, tmp_path):
    w = werk(halt_bei=r.MITTLERE)
    with _zwei(browser, server_modul, r._mappe(tmp_path)) as (adresse, a, b):
        assert b.werte("document.getElementById('lauf').hidden")
        r._starte(a)
        assert w.erreicht.wait(30)
        b.warte_auf(SICHTBAR, frist=FRIST)
        assert "Variante 2 von 3" in b.werte("document.getElementById('laufknoten').textContent")
        w.weiter.set()
        ga, gb = r._bis_zum_ende(a, adresse), r._bis_zum_ende(b, adresse)
    assert gb == ga and gb["satz"] == "3 Bilder eingetragen" and gb["karten"] == 3, (ga, gb)


def test_ein_lauf_vom_ipad_erscheint_auch(browser, server_modul, werk, tmp_path):
    """Kein Fenster hat ihn gestartet: Er kam über die Schnittstelle."""
    w, mappe = werk(halt_bei=r.ERSTE), r._mappe(tmp_path)
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse) as b:
        r.urllib.request.urlopen(r.urllib.request.Request(
            adresse + "api/rechne", json.dumps({"ordner": str(mappe)}).encode(),
            {"Content-Type": "application/json"}), timeout=20).read()
        assert w.erreicht.wait(30)
        b.warte_auf(SICHTBAR, frist=FRIST)
        w.weiter.set()
        assert r._bis_zum_ende(b, adresse)["satz"] == "1 Bild eingetragen"


@pytest.mark.parametrize("gescheitert", [False, True], ids=["gelungen", "gescheitert"])
def test_auch_ein_lauf_zwischen_zwei_nachfragen_fehlt_nicht(browser, server_modul, werk, tmp_path, gescheitert):
    werk([r.ERSTE] if gescheitert else [])
    with _zwei(browser, server_modul, r._mappe(tmp_path)) as (adresse, a, b):
        _verdeckt(b, True)
        r._starte(a, 1)
        ga = r._bis_zum_ende(a, adresse)
        _verdeckt(b, False)
        b.warte_auf("!document.getElementById('lauf').hidden", frist=FRIST)
        gb = r._bis_zum_ende(b, adresse)
    assert gb == ga and gb["stand"].startswith("Lauf fehlgeschlagen.") is gescheitert, (ga, gb)


def test_ueber_eine_verknuepfung_offen_ist_es_dieselbe_mappe(browser, server_modul, werk, tmp_path):
    w, mappe = werk(halt_bei=r.ERSTE), r._mappe(tmp_path)
    (tmp_path / "kurz").symlink_to(mappe, target_is_directory=True)
    with _zwei(browser, server_modul, mappe, tmp_path / "kurz") as (_adresse, a, b):
        r._starte(a, 1)
        assert w.erreicht.wait(30)
        b.warte_auf(SICHTBAR, frist=FRIST)


def test_ein_fenster_mit_einer_anderen_mappe_bleibt_ruhig(browser, server_modul, werk, tmp_path):
    """Und öffnet es später diese Mappe, erscheint der Lauf dort."""
    w, haus_a, haus_b = werk(halt_bei=r.ERSTE), r._mappe(tmp_path / "1"), r._mappe(tmp_path / "2", "Haus B")
    with _zwei(browser, server_modul, haus_a, haus_b) as (adresse, a, b):
        r._starte(a, 1)
        assert w.erreicht.wait(30)
        time.sleep(FRIST)
        g = b.werte("[document.getElementById('lauf').hidden, !laufUhr, offeneKennung, offenerOrdner, letzterStand]")
        assert g[:2] == [True, True], g
        r._oeffne(b, haus_a)
        b.warte_auf(SICHTBAR, frist=FRIST)
        w.weiter.set()
        r._bis_zum_ende(b, adresse)


def test_ein_alter_lauf_einer_anderen_mappe_ist_beim_oeffnen_keine_neuigkeit(browser, server_modul, werk, tmp_path):
    werk([r.ERSTE])
    haus_a, haus_b = r._mappe(tmp_path / "1"), r._mappe(tmp_path / "2", "Haus B")
    with _zwei(browser, server_modul, haus_a, haus_b) as (adresse, a, b):
        r._starte(a, 1)
        r._bis_zum_ende(a, adresse)
        time.sleep(FRIST)
        r._oeffne(b, haus_a)
        time.sleep(FRIST)
        assert "fehlgeschlagen" not in b.werte("document.getElementById('stand').textContent")


# --------------------------------------------------------------------------------- Satz 2
@pytest.mark.parametrize("varianten, satz", [
    (1, "Angehalten — 1 Bild eingetragen"),
    (3, "Angehalten — 2 Bilder eingetragen, 1 Variante nicht begonnen")], ids=["Einzelbild", "Reihe"])
def test_bricht_das_andere_ab_endet_der_lauf_in_beiden(browser, server_modul, werk, tmp_path, varianten, satz):
    w = werk(halt_bei=r.ERSTE if varianten == 1 else r.MITTLERE)
    with _zwei(browser, server_modul, r._mappe(tmp_path)) as (adresse, a, b):
        r._starte(a, varianten)
        assert w.erreicht.wait(30)
        b.warte_auf(SICHTBAR, frist=FRIST)
        b.werte("document.getElementById('abbrechen').scrollIntoView({block: 'center'})")
        b.klicke("#abbrechen")
        for tab in (a, b):
            tab.warte_auf("document.getElementById('abbrechen').textContent === 'Abbruch verlangt …' && "
                          "/rechnet zu Ende/.test(document.getElementById('abbruchsatz').textContent)", frist=FRIST)
        w.weiter.set()
        ga, gb = r._bis_zum_ende(a, adresse), r._bis_zum_ende(b, adresse)
    assert ga == gb and ga["satz"].startswith(satz) and ga["zeichen"] == "angehalten", (ga, gb)


def test_eine_skizze_die_das_andere_fenster_rechnet_erscheint(browser, server_modul, tmp_path, monkeypatch):
    mappe = r._mappe(tmp_path)
    halt, da = r.threading.Event(), r.threading.Event()

    class _Modell(app._Modell):
        def __call__(self, parameter):
            da.set()
            assert halt.wait(60)
            return super().__call__(parameter)

    app._haenge_ein(monkeypatch, app._Werkbank(), _Modell())
    app._skizze_schicken(server_modul, mappe, bemerkung="Vordach")
    try:
        with _zwei(browser, server_modul, mappe) as (adresse, a, b):
            a.werte("[...document.querySelectorAll('#schlange button')].find((k) => /echnen/.test(k.textContent)).click()")
            assert da.wait(30)
            b.warte_auf("/aus Skizze/.test(document.getElementById('laufknoten').textContent) && "
                        "!document.getElementById('abbrechen').hidden", frist=FRIST)
            halt.set()
            assert r._bis_zum_ende(b, adresse)["satz"] == r._bis_zum_ende(a, adresse)["satz"]
    finally:
        halt.set()


# --------------------------------------------------------------------------------- Satz 3
_ANSICHT = """(() => { const f = document.activeElement, p = document.querySelector('[data-name="prompt"]');
    return {prompt: p.value, cursor: f === p ? p.selectionStart : null, fokus: f.dataset.name || f.id,
            offen: [...document.querySelectorAll('#baum .felder')].map((e) => e.hidden),
            entwurf: document.getElementById('entwurf').checked,
            varianten: document.getElementById('varianten').value,
            oben: Math.round(f.getBoundingClientRect().top), gross: visualViewport.scale}; })()"""


def _lauf_im_anderen(a, b, w, adresse, messen):
    """Misst in B vorher, während der Lauf zu sehen ist, und nach seinem Ende."""
    vorher = messen()
    r._starte(a, 1)
    assert w.erreicht.wait(30)
    b.warte_auf("!document.getElementById('lauf').hidden", frist=FRIST)
    time.sleep(0.3)
    waehrend = messen()
    w.weiter.set()
    b.warte_auf("!laufUhr && !endeAusstehend && /Bild/.test(document.getElementById('stand').textContent)"
                " && /fertig/.test(document.getElementById('laufzeichen').textContent)", frist=30)
    time.sleep(1.0)
    return vorher, waehrend, messen()


def test_getipptes_aufgeklapptes_und_die_lage_bleiben(browser, server_modul, werk, tmp_path):
    w = werk(halt_bei=r.ERSTE)
    with _zwei(browser, server_modul, r._mappe(tmp_path)) as (adresse, a, b):
        b.werte("""(() => { document.querySelectorAll('#baum .felder').forEach((e, i) => { e.hidden = i % 2 === 1; });
            document.getElementById('entwurf').checked = true; document.getElementById('varianten').value = '2'; })()""")
        _tippe_prompt(b)
        b.rufe("Emulation.setPageScaleFactor", pageScaleFactor=1.5)
        vorher, waehrend, nachher = _lauf_im_anderen(a, b, w, adresse, lambda: b.werte(_ANSICHT))
        assert vorher["prompt"] == "Morgennebel" and vorher["cursor"] == 11 and vorher["gross"] == 1.5, vorher
        assert waehrend == vorher and nachher == vorher, (vorher, waehrend, nachher)
        # Und weitertippen geht: Der Fokus sitzt noch im Feld.
        tippe(b, " im Tal")
        assert b.werte("document.querySelector('[data-name=\"prompt\"]').value") == "Morgennebel im Tal"


@pytest.mark.parametrize("ganz_oben", [False, True], ids=["am Feld", "alles zu sehen"])
def test_ein_halber_standpunkt_bleibt_und_springt_nicht(browser, server_modul, werk, tmp_path, ganz_oben):
    """Ist auch der Kopf der Seite zu sehen, schiebt der Lauf das Feld nach unten: Gehalten wird das Feld."""
    w = werk(halt_bei=r.ERSTE)
    with _zwei(browser, server_modul, _mappe_mit_grundriss(tmp_path, SZENE_Y_OBEN, up_axis="Y", seed=r.ERSTE)) as (adresse, a, b):
        for kennung, wert in {"standortX": "-3,5", "standortY": "-9", "zielX": "5"}.items():
            b.werte(f"document.getElementById('{kennung}').focus()")
            tippe(b, wert)
        if ganz_oben:
            b.fenster(1440, 1000)
            b.werte("scrollTo(0, 0)")
            assert b.werte("(() => { const r = document.activeElement.getBoundingClientRect(); return scrollY === 0 && "
                           "r.top > 0 && r.bottom < innerHeight; })()"), "das Feld ist nicht zu sehen"
        lage = "Math.round(document.getElementById('zielX').getBoundingClientRect().top)"
        gemessen = _lauf_im_anderen(a, b, w, adresse, lambda: (b.werte(lage), werte(b), b.werte(
            "document.activeElement.id"), b.werte("document.getElementById('riss').toDataURL()")))
    lagen = [g[0] for g in gemessen]
    assert max(lagen) - min(lagen) <= 1, lagen
    assert gemessen[0][1]["standortX"] == "-3,5" and gemessen[0][1:] == gemessen[1][1:] == gemessen[2][1:]


@pytest.mark.parametrize("ohne_anker", [False, True], ids=["Chromium", "ohne Hilfe des Browsers"])
def test_das_bild_das_ich_ansehe_bleibt_an_seiner_stelle(browser, server_modul, werk, tmp_path, monkeypatch, ohne_anker):
    """Safari hält die Lage nicht von selbst; ``overflow-anchor: none`` stellt das nach. Der zweite Lauf ist
    eine Reihe: Sie erscheint über den Bildern."""
    w, mappe = werk(halt_bei=r.MITTLERE), r._mappe(tmp_path)
    with _zwei(browser, server_modul, mappe) as (adresse, a, b):
        r._starte(a, 1)
        r._bis_zum_ende(a, adresse)
        b.warte_auf("document.querySelectorAll('#bilder [data-bild]').length === 1", frist=10)
        if ohne_anker:
            b.werte("document.head.append(Object.assign(document.createElement('style'), "
                    "{textContent: '* { overflow-anchor: none !important; }'}))")
        b.werte("document.querySelector('#bilder [data-bild] .rahmen').scrollIntoView({block: 'center'})")
        b.warte_auf("[...document.querySelectorAll('#bilder [data-bild] img')].every((e) => e.complete && e.naturalWidth)")
        b.werte("document.querySelector('#bilder [data-bild] .rahmen').scrollIntoView({block: 'center'})")
        lage = "Math.round(document.querySelector('#bilder [data-bild] .rahmen').getBoundingClientRect().top)"
        vorher = b.werte(lage)
        assert 0 <= vorher < 300, "das Bild ist nicht zu sehen"
        # SCHON VOR DEM LADEN DER BILDER steht alles an seinem Platz, nicht erst danach.
        b.werte("window.gleich = null; laden(undefined, [], true).then(() => { gleich = %s; })" % lage)
        b.warte_auf("gleich !== null")
        assert abs(b.werte("gleich") - vorher) <= 1, (vorher, b.werte("gleich"))
        # Die neuen Bilder sind hoch: Ihr Platz ist erst bekannt, wenn sie da sind.
        echt = r._mini_png
        monkeypatch.setattr(r, "_mini_png", lambda *_: echt(300, 900))
        r._starte(a, 3)
        assert w.erreicht.wait(30)
        b.warte_auf("!!laufUhr", frist=FRIST)
        time.sleep(0.3)
        waehrend = b.werte(lage)
        w.weiter.set()
        b.warte_auf("!laufUhr && document.querySelectorAll('#bilder .reihe').length === 1", frist=30)
        time.sleep(1.5)
        assert abs(waehrend - vorher) <= 1 and abs(b.werte(lage) - vorher) <= 1, (vorher, waehrend, b.werte(lage))


_VORHER_NACHHER = """(() => { const alt = zeigeBilder; zeigeBilder = (d) => {
    d.bilder[0].basis = {bild: d.bilder[0].bild, geometrie_bestanden: true}; alt(d); }; })()"""


def test_ein_wischregler_bleibt_wo_er_steht(browser, server_modul, werk, tmp_path):
    """Die Unterlage ist der Karte untergeschoben, gezeichnet wird sie von der echten Seite."""
    w = werk(halt_bei=r.MITTLERE)
    with _zwei(browser, server_modul, r._mappe(tmp_path)) as (adresse, a, b):
        r._starte(a, 1)
        r._bis_zum_ende(a, adresse)
        b.warte_auf("document.querySelectorAll('#bilder [data-bild]').length === 1", frist=10)
        b.werte(_VORHER_NACHHER)
        b.werte("laden()")
        b.warte_auf("document.querySelectorAll('.umschalter button').length === 2")
        b.werte("""(() => { document.querySelectorAll('.umschalter button')[1].click();
            const e = document.querySelector('.wischregler'); e.value = 20; e.dispatchEvent(new Event('input')); })()""")
        r._starte(a, 3)
        assert w.erreicht.wait(30)
        w.weiter.set()
        b.warte_auf("document.querySelectorAll('#bilder .reihe').length === 1 && !laufUhr", frist=30)
        assert b.werte("document.querySelector('.wischregler')?.value") == "20"
        assert b.werte("document.querySelector('.schnitt').style.left") == "calc(20% - 1px)"


def test_wer_selbst_rollt_wird_nicht_zurueckgeholt(browser, server_modul, werk, tmp_path):
    w = werk(halt_bei=r.ERSTE)
    with _zwei(browser, server_modul, r._mappe(tmp_path)) as (_adresse, a, b):
        r._starte(a, 1)
        assert w.erreicht.wait(30)
        b.warte_auf("!!laufUhr", frist=FRIST)
        b.werte("scrollTo({top: 200, behavior: 'instant'})")
        assert b.werte("scrollY") == 200
        b.werte("document.getElementById('lauf').append(Object.assign(new Image(), {src: "
                "'data:image/gif;base64,R0lGODlhAQABAAAAACH5BAEKAAEALAAAAAABAAEAAAICTAEAOw=='}))")
        time.sleep(0.5)
        assert b.werte("scrollY") == 200 and b.werte("document.documentElement.style.overflowAnchor") == ""


def test_wer_waehrend_des_ladens_eine_andere_mappe_oeffnet_behaelt_sie(browser, server_modul, werk, tmp_path):
    """Das Neuladen nach dem Lauf kommt später an als das Öffnen."""
    w, haus_a, haus_b = werk(halt_bei=r.ERSTE), r._mappe(tmp_path / "1"), r._mappe(tmp_path / "2", "Haus B")
    with _zwei(browser, server_modul, haus_a) as (_adresse, a, b):
        r._oeffne(b, haus_a)
        r._starte(a, 1)
        assert w.erreicht.wait(30)
        b.warte_auf(SICHTBAR, frist=FRIST)
        b.werte("""(() => { const echt = window.fetch; window.haengt = false; window.fetch = async (...x) => {
            const r = await echt(...x);
            if (String(x[0]).includes('/api/projekt') && !window.haengt) {
              window.haengt = true; await new Promise((f) => { window.weiter = f; }); }
            return r; }; })()""")
        w.weiter.set()
        b.warte_auf("window.haengt && !!window.weiter", frist=20)
        r._oeffne(b, haus_b)
        b.werte("window.weiter()")
        time.sleep(0.5)
        assert b.werte("offeneMappe") == str(haus_b)
        assert "Haus B" in b.werte("document.getElementById('modell').textContent")


# --------------------------------------------------------------------------------- Satz 4
def test_ein_ruhendes_fenster_fragt_hoechstens_alle_drei_sekunden(browser, server_modul, werk, tmp_path):
    werk()
    with _Flaeche(server_modul, r._mappe(tmp_path)) as adresse, _Offen(browser, adresse) as tab:
        _mitschrift(tab)
        for _ in range(12):                       # auch, wer staendig hin und her wechselt
            _verdeckt(tab, True)
            _verdeckt(tab, False)
            tab.werte("window.dispatchEvent(new Event('focus'))")
            time.sleep(1.0)
        zeiten = tab.werte("gefragt")
    abstaende = [y - x for x, y in zip(zeiten, zeiten[1:])]
    # Die Uhr der Seite misst auf 0,1 ms genau: Aus 3000 werden auch einmal 2999,9.
    assert len(zeiten) >= 3 and min(abstaende) >= 2999 and max(abstaende) < FRIST * 1000, abstaende


def test_im_hintergrund_fragt_es_nicht_und_vorn_sofort(browser, server_modul, werk, tmp_path):
    w = werk(halt_bei=r.ERSTE)
    with _zwei(browser, server_modul, r._mappe(tmp_path)) as (adresse, a, b):
        _mitschrift(b)
        _verdeckt(b, True)
        r._starte(a, 1)
        assert w.erreicht.wait(30)
        time.sleep(FRIST)
        assert b.werte("gefragt.length") == 0 and r._api(adresse)["laeuft"] is True
        _verdeckt(b, False)
        b.warte_auf(SICHTBAR, frist=1.5)
        w.weiter.set()
        assert r._bis_zum_ende(a, adresse)["satz"] == "1 Bild eingetragen"


def test_nach_dem_lauf_ruht_das_fenster_wieder(browser, server_modul, werk, tmp_path):
    """Gewartet wird auf das, was geschieht, nicht auf eine feste Zeit (A1533): Die Seite hält ihre Uhr an und lädt danach die
    Mappe ein letztes Mal. Erst wenn das da ist, ruht sie; auf einem beschäftigten Rechner kam es später und zählte mit."""
    werk()
    with _zwei(browser, server_modul, r._mappe(tmp_path)) as (adresse, a, b):
        b.werte("window.geladen = 0; { const alt = zeigeStand; zeigeStand = (d) => { alt(d); geladen += 1; }; }")
        r._starte(a, 1)
        r._bis_zum_ende(a, adresse)
        b.warte_auf("geladen > 0 && !document.getElementById('lauf').hidden && !laufUhr", frist=30)
        b.werte("geladen = 0")
        _mitschrift(b)
        b.warte_auf("gefragt.length >= 3", frist=30)
        zeiten = b.werte("gefragt")
        abstaende = [y - x for x, y in zip(zeiten, zeiten[1:])]
        assert min(abstaende) >= 2999 and b.werte("geladen") == 0, (abstaende, b.werte("geladen"))


def test_ein_kurzer_ausfall_beendet_das_nachfragen_nicht(browser, server_modul, werk, tmp_path):
    """Und er schreibt im ruhenden Fenster nichts über das, was im Kopf steht."""
    w = werk(halt_bei=r.ERSTE)
    with _zwei(browser, server_modul, r._mappe(tmp_path)) as (_adresse, a, b):
        stand = b.werte("document.getElementById('stand').textContent")
        b.werte("window.echt = window.fetch; window.fetch = () => Promise.reject(new Error('weg'))")
        time.sleep(FRIST)
        assert b.werte("document.getElementById('stand').textContent") == stand
        b.werte("window.fetch = window.echt")
        r._starte(a, 1)
        assert w.erreicht.wait(30)
        b.warte_auf(SICHTBAR, frist=FRIST)
        # Faellt eine Antwort WAEHREND des Laufs aus, findet das Fenster ihn wieder.
        b.werte("window.fetch = () => Promise.reject(new Error('weg'))")
        b.warte_auf("!laufUhr", frist=FRIST)
        b.werte("window.fetch = window.echt")
        b.warte_auf("!!laufUhr", frist=FRIST)


def test_startet_der_dienst_neu_bleibt_kein_laufender_lauf_stehen(browser, server_modul, werk, tmp_path):
    w = werk(halt_bei=r.ERSTE)
    with _zwei(browser, server_modul, r._mappe(tmp_path)) as (_adresse, a, b):
        r._starte(a, 1)
        assert w.erreicht.wait(30)
        b.warte_auf(SICHTBAR, frist=FRIST)
        leer = json.dumps(server_modul.Laufstand().sicht())
        b.werte("""(() => { const echt = window.fetch; let n = 0; window.fetch = (...x) =>
            !String(x[0]).includes('/api/fortschritt') ? echt(...x) : n++ === 0 ? Promise.reject(new Error('weg'))
            : Promise.resolve(new Response(%s)); })()""" % json.dumps(leer))
        b.warte_auf("document.getElementById('lauf').hidden && !laufUhr", frist=FRIST + 1)


def test_wer_selbst_startet_liest_keine_alte_antwort(browser, server_modul, werk, tmp_path):
    """Eine Nachfrage von vor dem Start kommt erst danach an: Der eigene Lauf gilt nicht als beendet."""
    w = werk(halt_bei=r.ERSTE)
    with _Flaeche(server_modul, r._mappe(tmp_path)) as adresse, _Offen(browser, adresse) as tab:
        tab.werte("""(() => { const echt = window.fetch; window.fetch = async (...x) => {
            const r = await echt(...x);
            if (String(x[0]).includes('/api/fortschritt') && !window.alte) {
              window.alte = true; await new Promise((f) => { window.weiter = f; }); }
            return r; }; })()""")
        tab.warte_auf("!!window.weiter", frist=FRIST)
        r._starte(tab, 1)
        assert w.erreicht.wait(30)
        tab.warte_auf("!!laufUhr")
        tab.werte("window.weiter()")
        time.sleep(0.2)
        assert tab.werte("!!laufUhr && !document.getElementById('abbrechen').hidden")
        assert "beendet" not in tab.werte("document.getElementById('stand').textContent")
