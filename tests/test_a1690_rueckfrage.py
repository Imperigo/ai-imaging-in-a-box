"""A1690 «Rückfrage geht nicht verloren»: Die Rückfragen zu Mappe und Achse am Modell-Knoten bleiben, bis sie
beantwortet sind, und gehen mit der Tastatur.

Der Fund (Gegenlesung A1619, B1 bis B6): Eingabe- und Leertaste wirkten in den Dialogen nicht, die Wahl der Achse
verwarf eine offene Rückfrage, eine gespeicherte Achse wurde nicht gezeigt, nach einer gescheiterten Antwort war
die Frage weg, ein geschlossener Dialog ging wieder auf, und die Knöpfe waren 20,9 px hoch.

Gefahren in der ausgelieferten Knotenansicht gegen den echten ``server.py``, mit echten Tasten und Klicks. Nur was
der Heim-PC nicht von selbst tut (langsam speichern, kurz nicht erreichbar sein), stellt ein umhülltes ``fetch`` nach.
"""
from __future__ import annotations

import json

import pytest

from aiimaging import projekt
from test_a0851_klick_zum_bild import server_modul  # noqa: F401
from test_a1197_z_oben import SZENE_Y_OBEN, _schreibe, _z_oben
from test_a1285_bericht_knopf import _chromium
from test_a1339_gleicher_name import FENSTER, _Flaeche, _knotenansicht, _lade, _waehle_datei

FRAGE = "[data-testid=modell-frage]"
OBEN = "[data-testid=modell-oben]"
NAME = "haus.glb"
# 1024x768 ist das iPad quer (Satz 6).
GROESSEN = (*FENSTER, (1024, 768))


@pytest.fixture(scope="module")
def browser():
    with _chromium("--use-angle=swiftshader", "--enable-unsafe-swiftshader") as b:
        yield b


@pytest.fixture
def dateien(tmp_path):
    """Das Haus, ein anderes unter demselben Namen und eine, die niemand lesen kann."""
    neu = tmp_path / "neu"
    neu.mkdir()
    anders = tuple((n, (x0, y0, z0), (x1, y1 + 3.0, z1)) for n, (x0, y0, z0), (x1, y1, z1) in SZENE_Y_OBEN)
    erste = _schreibe(tmp_path / NAME, _z_oben(SZENE_Y_OBEN)).read_bytes()
    zweite = _schreibe(neu / NAME, _z_oben(anders))
    kaputt = tmp_path / "kaputt.glb"
    kaputt.write_bytes(b"das ist kein Modell")
    return {"erste": erste, "zweite": zweite, "kaputt": kaputt}


@pytest.fixture
def lage(server_modul, tmp_path, dateien):
    """Ein geladenes Haus, bei dem der Knoten nach der Hochachse fragt, wie nach dem Ersetzen (A1481): Die neue
    Datei nennt Z, beim bisherigen Modell war Y gewählt."""
    ort = tmp_path / "mappen"
    ort.mkdir()
    with _Flaeche(server_modul, ort / "Start") as adresse:
        assert _lade(adresse, dateien["erste"], NAME)["stand"] == "geladen"
        mappe = ort / "haus"
        p = projekt.oeffne(mappe)["projekt"]
        p["import"].update(hochachse="Z", hochachse_steht_fest=True, hochachse_vorher="Y")
        projekt.speichere(p, mappe)
        yield adresse, mappe


def _da(tab, selektor) -> bool:
    return tab.werte(f"!!document.querySelector({json.dumps(selektor)})")


def _warte(tab, selektor, weg=False, frist=30) -> None:
    tab.warte_auf(f"{'!' if weg else '!!'}document.querySelector({json.dumps(selektor)})", frist)


def _fassung(mappe) -> int:
    return projekt.modellfassung(projekt.oeffne(mappe)["projekt"])


def _achse_am_knoten(tab, achse) -> None:
    """Z nennt die Datei selbst, dazu gibt es nichts mehr zu sagen; Y weicht ab und steht am Knoten."""
    ist = "(document.querySelector('[data-testid=modell-oben-oeffnen]') || {}).textContent || ''"
    tab.warte_auf(f"({ist}) === ''" if achse == "Z" else f"({ist}).includes('Angegeben: Y oben')", 5)


def _fokus(tab, selektor) -> None:
    assert tab.werte(f"(() => {{ const e = document.querySelector({json.dumps(selektor)}); e.focus(); "
                     "return document.activeElement === e; })()"), selektor


def _druecke(tab, taste) -> None:
    wie = {"Enter": ("Enter", "Enter", 13, "\r"), "Leertaste": (" ", "Space", 32, " "),
           "Escape": ("Escape", "Escape", 27, None)}
    key, code, nummer, zeichen = wie[taste]
    for art in ("keyDown", "keyUp"):
        tab.rufe("Input.dispatchKeyEvent", type=art, key=key, code=code, windowsVirtualKeyCode=nummer,
                 nativeVirtualKeyCode=nummer, **({"text": zeichen} if zeichen and art == "keyDown" else {}))


def _rueckfrage(tab, dateien) -> None:
    """Die andere Datei gleichen Namens wählen: Der Heim-PC fragt, der Dialog geht auf."""
    _warte(tab, "[data-testid=modell-mappe]")
    _waehle_datei(tab, dateien["zweite"])
    _warte(tab, FRAGE)


def _ruhig(tab, selektor) -> None:
    """Das Fenster wächst aus seinem Knopf; geklickt und gemessen wird erst, wenn es steht."""
    tab.werte(f"""new Promise((fertig) => {{ let vorher = ''; const sieh = () => {{
        const e = document.querySelector({json.dumps(selektor)});
        const jetzt = e ? JSON.stringify(e.getBoundingClientRect()) : '';
        if (jetzt && jetzt === vorher) return fertig(true);
        vorher = jetzt; setTimeout(sieh, 150); }}; sieh(); }})""")


def _zu(tab, dialog) -> None:
    """Auf das Kreuz klicken. Unter Last ging ein Klick vereinzelt verloren, während die Ansicht noch lud:
    Noch einmal geklickt wird nur, wenn beim Knopf nachweislich kein Klick ankam."""
    knopf = f"{dialog} [aria-label=Schliessen]"
    for letzter in (False, True):
        _ruhig(tab, knopf)
        tab.werte(f"""(() => {{ window.__klick = false; document.querySelector({json.dumps(knopf)})
            .addEventListener('click', () => {{ window.__klick = true; }}, {{capture: true, once: true}}); return true; }})()""")
        tab.klicke(knopf)
        try:
            return _warte(tab, dialog, weg=True, frist=10)
        except AssertionError:
            if letzter or tab.werte("window.__klick"):
                raise


def _fetch_huelle(tab) -> None:
    """``window.__bremse``: die Antwort auf das Speichern zurückhalten. ``window.__weg``: Die Antwort auf die
    Rückfrage kommt als 503, wie von einem Vermittler, dessen Gegenseite gerade nicht antwortet."""
    tab.werte("""(() => { const echt = window.fetch.bind(window); window.__frei = [];
      window.fetch = async (ziel, wie) => {
        const weg = String(ziel);
        if (window.__weg && weg.includes('modell-laden?kennung'))
          return new Response(JSON.stringify({fehler: window.__weg}), {status: 503});
        const antwort = await echt(ziel, wie);
        if (window.__bremse && weg.includes('api/einstellungen')) await new Promise((r) => window.__frei.push(r));
        return antwort; }; })()""")


# ---------------------------------------------------------------------------- Satz 1

@pytest.mark.parametrize("taste", ["Enter", "Leertaste"])
def test_taste_loest_die_antwort_im_fokus_aus(browser, lage, dateien, taste):
    adresse, mappe = lage
    with _knotenansicht(browser, adresse, FENSTER[0]) as tab:
        _rueckfrage(tab, dateien)
        _ruhig(tab, f"{FRAGE} button")
        _fokus(tab, "[data-testid=modell-antwort-neue_fassung]")
        _druecke(tab, taste)
        _warte(tab, FRAGE, weg=True)
        _warte(tab, "[data-testid=modell-mappe]")
        assert _fassung(mappe) == 2


@pytest.mark.parametrize("taste", ["Enter", "Leertaste"])
def test_taste_loest_die_wahl_der_achse_und_schliessen_aus(browser, lage, taste):
    adresse, mappe = lage
    with _knotenansicht(browser, adresse, FENSTER[0]) as tab:
        _warte(tab, OBEN)
        _fokus(tab, f"{OBEN} [aria-label=Schliessen]")
        _druecke(tab, taste)
        _warte(tab, OBEN, weg=True)
        tab.klicke("[data-testid=modell-oben-oeffnen]")
        _warte(tab, OBEN)
        _fokus(tab, "[data-testid=modell-oben-Z]")
        _druecke(tab, taste)
        _warte(tab, OBEN, weg=True)
        assert projekt.oeffne(mappe)["projekt"]["einstellungen"]["up_axis"] == "Z"


@pytest.mark.parametrize("taste", ["Enter", "Leertaste"])
def test_taste_schliesst_die_grosse_ansicht(browser, lage, taste):
    adresse, _ = lage
    gross = "[role=dialog] [aria-label=Schliessen]"
    with _knotenansicht(browser, adresse, FENSTER[0]) as tab:
        _warte(tab, OBEN)
        _zu(tab, OBEN)
        _warte(tab, "[data-testid=modell-3d]")
        tab.werte("document.querySelector('[data-testid=modell-3d]')"
                  ".dispatchEvent(new MouseEvent('dblclick', {bubbles: true}))")
        _warte(tab, gross)
        _fokus(tab, gross)
        _druecke(tab, taste)
        _warte(tab, gross, weg=True)


# ---------------------------------------------------------------------------- Satz 2

@pytest.mark.parametrize("achse", ["Z", "Y"])
def test_die_wahl_der_achse_laesst_die_offene_rueckfrage_stehen(browser, lage, dateien, achse):
    adresse, mappe = lage
    with _knotenansicht(browser, adresse, FENSTER[0]) as tab:
        _warte(tab, OBEN)
        _zu(tab, OBEN)
        _rueckfrage(tab, dateien)
        _zu(tab, FRAGE)
        tab.klicke("[data-testid=modell-oben-oeffnen]")
        _warte(tab, OBEN)
        tab.klicke(f"[data-testid=modell-oben-{achse}]")
        _warte(tab, OBEN, weg=True)
        assert projekt.oeffne(mappe)["projekt"]["einstellungen"]["up_axis"] == achse
        _warte(tab, "[data-testid=modell-frage-oeffnen]", frist=5)
        _achse_am_knoten(tab, achse)
        assert not _da(tab, FRAGE), "der geschlossene Dialog ging wieder auf"
        tab.klicke("[data-testid=modell-frage-oeffnen]")
        _warte(tab, FRAGE)
        tab.klicke("[data-testid=modell-antwort-neue_fassung]")
        _warte(tab, "[data-testid=modell-mappe]")
        assert _fassung(mappe) == 2


# ---------------------------------------------------------------------------- Satz 3

@pytest.mark.parametrize("achse", ["Z", "Y"], ids=["behalten", "wechseln"])
@pytest.mark.parametrize("wann", ["nach_dem_fehler", "waehrend_die_datei_laedt"])
def test_eine_gespeicherte_achse_steht_auch_nach_einer_unlesbaren_datei(browser, lage, dateien, wann, achse):
    adresse, mappe = lage
    with _knotenansicht(browser, adresse, FENSTER[0]) as tab:
        _warte(tab, OBEN)
        _fetch_huelle(tab)
        tab.werte("window.__bremse = true")
        tab.klicke(f"[data-testid=modell-oben-{achse}]")
        tab.warte_auf("window.__frei.length === 1", 30)
        _zu(tab, OBEN)
        if wann == "waehrend_die_datei_laedt":
            # Die Datei bleibt «läuft», bis das Speichern durch ist.
            tab.werte("""(() => { const vor = window.fetch; window.fetch = async (ziel, wie) => {
              const a = await vor(ziel, wie);
              if (String(ziel).includes('modell-laden') && wie && wie.method === 'POST')
                await new Promise((r) => { window.__datei = r; });
              return a; }; })()""")
        _waehle_datei(tab, dateien["kaputt"])
        if wann == "waehrend_die_datei_laedt":
            tab.warte_auf("!!window.__datei", 30)
        else:
            _warte(tab, "[data-testid=modell-noch]")
        tab.werte("window.__frei.shift()()")
        if wann == "waehrend_die_datei_laedt":
            # Bis die Ansicht die Mappe neu gelesen hat; dann darf die Datei fertig werden.
            tab.warte_auf("performance.getEntriesByType('resource').some((e) => e.name.includes('modell.glb?'))", 30)
            tab.werte("new Promise((r) => setTimeout(r, 1000))")
            assert _da(tab, "[data-testid=modell-laden][data-stand=laeuft]"), "die laufende Datei ist verschwunden"
            tab.werte("window.__datei()")
        # Beim Wechsel liest die Ansicht die Mappe neu; beim Behalten bleibt das Modell liegen, samt Fehlersatz.
        if achse == "Z" or wann == "waehrend_die_datei_laedt":
            _warte(tab, "[data-testid=modell-noch]")
        _achse_am_knoten(tab, achse)
        assert projekt.oeffne(mappe)["projekt"]["einstellungen"]["up_axis"] == achse


# ---------------------------------------------------------------------------- Satz 4

def test_scheitert_die_antwort_bleibt_die_frage(browser, lage, dateien):
    adresse, mappe = lage
    with _knotenansicht(browser, adresse, FENSTER[0]) as tab:
        _warte(tab, OBEN)
        _zu(tab, OBEN)
        _rueckfrage(tab, dateien)
        _fetch_huelle(tab)
        tab.werte("window.__weg = 'Der Heim-PC ist gerade nicht erreichbar.'")
        tab.klicke("[data-testid=modell-antwort-neue_fassung]")
        tab.warte_auf("(document.querySelector('[data-testid=modell-satz]') || {}).textContent"
                      "?.includes('nicht erreichbar') === true", 30)
        _warte(tab, "[data-testid=modell-frage-oeffnen]", frist=5)
        _warte(tab, "[data-testid=modell-frage-fehler]", frist=5)
        _zu(tab, FRAGE)
        tab.werte("window.__weg = null")
        tab.klicke("[data-testid=modell-frage-oeffnen]")
        _warte(tab, FRAGE)
        _ruhig(tab, f"{FRAGE} button")
        tab.klicke("[data-testid=modell-antwort-neue_fassung]")
        _warte(tab, "[data-testid=modell-mappe]")
        assert _fassung(mappe) == 2


@pytest.mark.parametrize("groesse", FENSTER, ids=lambda g: f"{g[0]}x{g[1]}")
@pytest.mark.parametrize("vorher", ["geschlossen", "achse_gewaehlt"])
def test_scheitert_die_antwort_nach_dem_wiederoeffnen_steht_der_grund_im_dialog(browser, lage, dateien, vorher, groesse):
    """Runde 2 (M1): Wer den Dialog geschlossen und über «Antworten …» wieder geöffnet hat, sieht den Grund auch dort."""
    adresse, mappe = lage
    with _knotenansicht(browser, adresse, groesse) as tab:
        _warte(tab, OBEN)
        _zu(tab, OBEN)
        _rueckfrage(tab, dateien)
        _zu(tab, FRAGE)
        if vorher == "achse_gewaehlt":
            tab.klicke("[data-testid=modell-oben-oeffnen]")
            _warte(tab, OBEN)
            _ruhig(tab, f"{OBEN} button")
            tab.klicke("[data-testid=modell-oben-Z]")
            _warte(tab, OBEN, weg=True)
        _fetch_huelle(tab)
        for grund in ("Der Heim-PC ist gerade nicht erreichbar.", "Der Heim-PC ist noch immer nicht erreichbar."):
            if not _da(tab, FRAGE):
                tab.klicke("[data-testid=modell-frage-oeffnen]")
                _warte(tab, FRAGE)
            tab.werte(f"window.__weg = {json.dumps(grund)}")
            _ruhig(tab, f"{FRAGE} button")
            tab.klicke("[data-testid=modell-antwort-neue_fassung]")
            tab.warte_auf("(document.querySelector('[data-testid=modell-frage-fehler]') || {}).textContent"
                          f" === {json.dumps(grund)}", 10)
            _zu(tab, FRAGE)
        tab.werte("window.__weg = null")
        tab.klicke("[data-testid=modell-frage-oeffnen]")
        _warte(tab, FRAGE)
        _ruhig(tab, f"{FRAGE} button")
        tab.klicke("[data-testid=modell-antwort-neue_fassung]")
        _warte(tab, "[data-testid=modell-mappe]")
        assert _fassung(mappe) == 2


def test_ist_die_frage_verbraucht_kommt_sie_nicht_wieder(browser, lage, dateien):
    """Ein anderes Fenster hat schon geantwortet: Der Heim-PC sagt, die Datei sei neu zu laden."""
    adresse, _ = lage
    with _knotenansicht(browser, adresse, FENSTER[0]) as tab:
        _warte(tab, OBEN)
        _zu(tab, OBEN)
        _rueckfrage(tab, dateien)
        tab.werte("""(async () => { const s = await (await fetch('./modell-laden')).json();
          await fetch(`./modell-laden?kennung=${s.rueckfrage.kennung}&antwort=nichts`, {method: 'POST'}); })()""")
        tab.klicke("[data-testid=modell-antwort-neue_fassung]")
        tab.warte_auf("(document.querySelector('[data-testid=modell-satz]') || {}).textContent"
                      "?.includes('Lade die Datei noch einmal') === true", 30)
        assert not _da(tab, "[data-testid=modell-frage-oeffnen]")


def test_verbraucht_sagt_es_auch_der_satz_fuer_den_mac(browser, lage, dateien):
    satz = "Die Mappe «haus» ist inzwischen am Heim-PC offen. Lade die Datei am Mac noch einmal."
    adresse, _ = lage
    with _knotenansicht(browser, adresse, FENSTER[0]) as tab:
        _warte(tab, OBEN)
        _zu(tab, OBEN)
        _rueckfrage(tab, dateien)
        _fetch_huelle(tab)
        tab.werte(f"window.__weg = {json.dumps(satz)}")
        _ruhig(tab, f"{FRAGE} button")
        tab.klicke("[data-testid=modell-antwort-neue_fassung]")
        tab.warte_auf("(document.querySelector('[data-testid=modell-satz]') || {}).textContent"
                      "?.includes('am Mac noch einmal') === true", 30)
        assert not _da(tab, "[data-testid=modell-frage-oeffnen]")


def test_eine_angenommene_antwort_kommt_nicht_als_frage_zurueck(browser, lage, dateien):
    """Der Heim-PC hat die Antwort angenommen und ist danach nicht mehr erreichbar."""
    adresse, _ = lage
    with _knotenansicht(browser, adresse, FENSTER[0]) as tab:
        _warte(tab, OBEN)
        _zu(tab, OBEN)
        _rueckfrage(tab, dateien)
        tab.werte("""(() => { const echt = window.fetch.bind(window); window.fetch = async (ziel, wie) => {
          if (String(ziel).endsWith('modell-laden') && !(wie && wie.method === 'POST'))
            return new Response(JSON.stringify({fehler: 'weg'}), {status: 503});
          const a = await echt(ziel, wie);
          if (String(ziel).includes('modell-laden?kennung')) {
            const d = await a.json(); d.laden.stand = 'laeuft';
            return new Response(JSON.stringify(d), {status: 202}); }
          return a; }; })()""")
        _ruhig(tab, f"{FRAGE} button")
        tab.klicke("[data-testid=modell-antwort-neue_fassung]")
        tab.warte_auf("(document.querySelector('[data-testid=modell-satz]') || {}).textContent"
                      "?.includes('antwortet nicht') === true", 60)
        assert not _da(tab, "[data-testid=modell-frage-oeffnen]")


# ---------------------------------------------------------------------------- Satz 5

def _knoten_neu_aufbauen(tab) -> None:
    """Die Station Vis gibt es in der Visbox nicht zu verlassen; denselben Neuaufbau des Knotens macht
    Löschen (Kreuz am Knoten) und Zurückholen."""
    tab.werte("window.__alt = document.querySelector('[data-testid=modell-laden]'); true")
    assert tab.werte("""(() => { const k = document.querySelector('[data-testid=modell-laden]').closest('.vis-knoten')
      .querySelector('[data-testid=node-loeschen]');
      if (!k) return false; k.dispatchEvent(new PointerEvent('pointerdown', {bubbles: true})); return true; })()""")
    _warte(tab, "[data-testid=modell-laden]", weg=True, frist=10)
    for art in ("keyDown", "keyUp"):
        tab.rufe("Input.dispatchKeyEvent", type=art, key="z", code="KeyZ", windowsVirtualKeyCode=90,
                 nativeVirtualKeyCode=90, modifiers=2)
    _warte(tab, "[data-testid=modell-laden]", frist=10)
    assert tab.werte("document.querySelector('[data-testid=modell-laden]') !== window.__alt")
    tab.werte("new Promise((r) => setTimeout(r, 1000))")


@pytest.mark.parametrize("zu_mit", ["Knopf", "Escape"])
def test_ein_geschlossener_dialog_bleibt_zu_und_die_frage_erreichbar(browser, lage, dateien, zu_mit):
    adresse, _ = lage

    def schliesse(tab, dialog):
        if zu_mit == "Knopf":
            _zu(tab, dialog)
        else:
            _druecke(tab, "Escape")
            _warte(tab, dialog, weg=True)

    with _knotenansicht(browser, adresse, FENSTER[0]) as tab:
        _warte(tab, OBEN)
        schliesse(tab, OBEN)
        _knoten_neu_aufbauen(tab)
        assert not _da(tab, OBEN), "«Was ist oben?» ging wieder auf"
        _rueckfrage(tab, dateien)
        schliesse(tab, FRAGE)
        _knoten_neu_aufbauen(tab)
        assert not _da(tab, FRAGE), "die Rückfrage ging wieder auf"
        assert not _da(tab, OBEN)
        tab.klicke("[data-testid=modell-frage-oeffnen]")
        _warte(tab, FRAGE)


@pytest.mark.parametrize("teile", ["gleich_viele", "eines_weniger"])
def test_eine_andere_mappe_gleichen_namens_fragt_von_selbst(browser, lage, dateien, tmp_path, teile):
    """Runde 2 (F1): Gleicher Name, gleiche Fassung, gleicher Satz, aber ein anderes Modell an einem anderen Ort."""
    adresse, mappe = lage
    datei = dateien["zweite"]
    if teile == "eines_weniger":
        (tmp_path / "weniger").mkdir()
        datei = _schreibe(tmp_path / "weniger" / NAME, _z_oben(SZENE_Y_OBEN[:-1]))
    with _knotenansicht(browser, adresse, FENSTER[0]) as tab:
        _warte(tab, OBEN)
        _zu(tab, OBEN)
        # Die neue Mappe bekommt dieselbe Frage; das Umbenennen macht ihren Namen wieder frei.
        tab.werte("""(async () => { const frage = (await (await fetch('./mappe')).json()).oben;
          if (!frage) throw new Error('ohne Frage'); const echt = window.fetch.bind(window);
          window.fetch = async (ziel, wie) => { const a = await echt(ziel, wie);
            if (!/\\/mappe(\\?|$)/.test(String(ziel)) || !a.ok) return a;
            return new Response(JSON.stringify({...(await a.json()), oben: frage}), {status: 200}); };
          window.__alt = document.querySelector('[data-testid=modell-mappe]').textContent; return true; })()""")
        mappe.rename(mappe.parent / "woanders")
        _waehle_datei(tab, datei)
        _warte(tab, OBEN)
        assert tab.werte("document.querySelector('[data-testid=modell-mappe]').textContent === window.__alt")
        assert _fassung(mappe) == 1


def test_nichts_aendern_oeffnet_die_geschlossene_frage_zur_achse_nicht(browser, lage, dateien):
    adresse, _ = lage
    with _knotenansicht(browser, adresse, FENSTER[0]) as tab:
        _warte(tab, OBEN)
        _zu(tab, OBEN)
        _rueckfrage(tab, dateien)
        _ruhig(tab, f"{FRAGE} button")
        tab.klicke("[data-testid=modell-antwort-nichts]")
        _warte(tab, "[data-testid=modell-mappe]")
        _warte(tab, "[data-testid=modell-oben-oeffnen]")
        tab.werte("new Promise((r) => setTimeout(r, 1000))")
        assert not _da(tab, OBEN), "«Was ist oben?» ging wieder auf"


# ---------------------------------------------------------------------------- Satz 6

def _knoepfe(tab) -> list:
    return json.loads(tab.werte("""JSON.stringify([...document.querySelectorAll('[role=dialog] button')]
      .map((b) => [b.textContent || b.getAttribute('aria-label'), b.offsetWidth, b.offsetHeight]))"""))


@pytest.mark.parametrize("finger", [False, True], ids=["maus", "finger"])
@pytest.mark.parametrize("groesse", GROESSEN, ids=lambda g: f"{g[0]}x{g[1]}")
def test_alle_knoepfe_der_dialoge_sind_mindestens_24_px_hoch(browser, lage, dateien, groesse, finger):
    adresse, _ = lage
    with _knotenansicht(browser, adresse, groesse) as tab:
        tab.rufe("Emulation.setTouchEmulationEnabled", enabled=finger)
        _warte(tab, OBEN)
        _ruhig(tab, f"{OBEN} button")
        gemessen = _knoepfe(tab)
        _zu(tab, OBEN)
        _rueckfrage(tab, dateien)
        gemessen += _knoepfe(tab)
        assert len(gemessen) >= 7, gemessen
        assert all(b >= 24 and h >= 24 for _, b, h in gemessen), gemessen
