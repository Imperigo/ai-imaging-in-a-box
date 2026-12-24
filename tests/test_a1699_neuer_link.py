"""Es gilt der Link des letzten Aufrufs, auch wenn Tailscale einen früheren hängen liess (A1699).

Gefragt werden der echte Dienst, die echte Seite im Browser und der echte Befehl in einem Fenster. Dazu die Reste
aus den Gegenlesungen von A1668 und A1627: der verbrauchte Link bei «Neues Bild» und der Hinweis zur Sperre über
offenen Dialogen.
"""
from __future__ import annotations

import http.server
import queue
import re
import signal
import socket
import threading
import time

import pytest

from aiimaging import kopplung
from test_a0851_klick_zum_bild import _mappe_mit, browser, server_modul  # noqa: F401
from test_a1285_bericht_knopf import _chromium
from test_a1483_striche import _waehle, _zeichne
from test_a1508_handy_breite import eigener_laufstand, werk  # noqa: F401
from test_a1529_koppelbild import (_oeffne_bild, _PUNKTE, daheim, dienst,  # noqa: F401
                                   fenster, lies_bild, modul, seite)
from test_a1627_alte_seite import NEU, _da, _Heim, _Mensch, _warte as _bediene, heim, oeffne  # noqa: F401
from test_a1638_abbruch import _steht
from test_a1668_schliessen import OFFEN, SATZ, _gilt, _warte

WARNUNG = "document.getElementById('koppelwarnung')"
WARNT = f"({WARNUNG}?.getClientRects().length > 0 && {WARNUNG}.innerText)"
UEBERHOLT = "Inzwischen wurde ein neuerer Link geholt."


@pytest.fixture
def haengt(tmp_path):
    """Die nächsten Fragen an Tailscale hängen, bis ``haengt(None)`` kommt; die laufenden bleiben hängen.
    ``haengt.gefragt()`` sagt, wie oft es gefragt wurde."""
    programm, zettel = tmp_path / "bin" / "tailscale", tmp_path / "gefragt"
    roh = programm.read_text()
    assert roh.startswith("#!/bin/sh\n")

    def stelle(sekunden):
        neben = programm.with_name("neu")
        neben.write_text(roh.replace("#!/bin/sh\n", f"#!/bin/sh\necho x >> '{zettel}'\nsleep {sekunden or 0}\n"))
        neben.chmod(0o755)
        neben.replace(programm)

    stelle.gefragt = lambda: len(zettel.read_text().split()) if zettel.exists() else 0
    return stelle


def _hole_nebenher(daheim, haengt) -> tuple[threading.Thread, list]:
    antwort = []
    vorher = haengt.gefragt()
    faden = threading.Thread(target=lambda: antwort.append(
        daheim.frage(daheim.modul.WEG_KOPPLUNG, {"schluessel": True}, angemeldet=True)), daemon=True)
    faden.start()
    assert _warte(lambda: haengt.gefragt() == vorher + 1)
    return faden, antwort


def _link_im_bild(tab) -> str:
    return lies_bild([z[4:-4] for z in tab.werte(_PUNKTE)[4:-4]]).partition("#")[2]


# ================================================================== Satz 1: der letzte Aufruf gilt

def test_ein_spaeter_fertiger_aufruf_ersetzt_den_neueren_link_nicht(daheim, haengt, capfd):  # noqa: F811
    haengt(1.5)
    faden, spaet = _hole_nebenher(daheim, haengt)
    haengt(None)
    neu = daheim.hole()["schluessel"]
    faden.join(8)
    code, antwort = spaet[0]
    assert code == 409 and antwort["fehler"].startswith(UEBERHOLT) and "schluessel" not in antwort
    assert _gilt(daheim, neu) and daheim.verbinde(schluessel=neu)[0] == 200
    assert neu not in "".join(capfd.readouterr())


def test_haengen_alle_gilt_am_ende_der_letzte(daheim, haengt):  # noqa: F811
    offen = []
    for dauer in (2.4, 1.2, 2.0):
        haengt(dauer)
        offen.append(_hole_nebenher(daheim, haengt))
    for faden, _ in offen:
        faden.join(8)
    codes = [antwort[0][0] for _, antwort in offen]
    assert codes == [409, 200, 200] and _gilt(daheim, offen[2][1][0][1]["schluessel"])
    assert not _gilt(daheim, offen[1][1][0][1]["schluessel"])


def test_auch_ein_zurueckgenommener_neuer_link_laesst_den_alten_aufruf_nicht_herein(daheim, haengt):  # noqa: F811
    haengt(1.5)
    faden, spaet = _hole_nebenher(daheim, haengt)
    haengt(None)
    neu = daheim.hole()["schluessel"]
    daheim.frage(daheim.modul.WEG_KOPPLUNG, {"stand": neu, "zurueck": True}, angemeldet=True)
    faden.join(8)
    assert spaet[0][0] == 409 and not kopplung.schluessel_gilt(daheim.klasse.schluessel_offen)


def test_wer_nicht_angemeldet_ist_ueberholt_niemanden(daheim, haengt):  # noqa: F811
    haengt(1.0)
    faden, antwort = _hole_nebenher(daheim, haengt)
    for _ in range(3):
        assert daheim.frage(daheim.modul.WEG_KOPPLUNG, {"schluessel": True})[0] == 401
    faden.join(8)
    assert antwort[0][0] == 200 and _gilt(daheim, antwort[0][1]["schluessel"])


def test_auf_zu_und_wieder_auf_zeigt_den_link_der_gilt(seite, daheim, haengt):  # noqa: F811
    haengt(2)
    seite.klicke("#koppeln")
    assert _warte(lambda: haengt.gefragt() == 1)
    time.sleep(0.2)
    seite.klicke("#koppelzu")
    haengt(None)
    seite.klicke("#koppeln")
    seite.warte_auf("!!document.querySelector('#koppelcode canvas')")
    time.sleep(3.5)                                     # der erste Aufruf ist längst fertig
    assert seite.werte(OFFEN) and seite.werte(_PUNKTE), seite.werte(SATZ)
    gezeigt = _link_im_bild(seite)
    assert _gilt(daheim, gezeigt) and daheim.verbinde(schluessel=gezeigt)[0] == 200


def test_im_fenster_nach_dem_abbruch_gilt_der_neue_aufruf(daheim, fenster, haengt):  # noqa: F811
    haengt(2.5)
    erst = fenster()
    assert _warte(lambda: haengt.gefragt() == 1, 15)
    time.sleep(0.2)
    erst.lauf.send_signal(signal.SIGINT)
    assert erst.lauf.wait(10) == 0
    haengt(None)
    zweit = fenster()
    schluessel = _steht(zweit)
    time.sleep(3.5)
    assert zweit.lauf.poll() is None and "gilt nicht mehr" not in zweit.text
    assert _gilt(daheim, schluessel) and daheim.verbinde(schluessel=schluessel)[0] == 200


def test_der_ueberholte_befehl_sagt_warum_er_keinen_link_zeigt(daheim, fenster, haengt):  # noqa: F811
    haengt(2)
    f = fenster()
    assert _warte(lambda: haengt.gefragt() == 1, 15)
    haengt(None)
    neu = daheim.hole()["schluessel"]
    text = f.bis(lambda t: UEBERHOLT in t, frist=10)
    assert f.lauf.wait(10) == 2 and "ältere" not in text and neu not in text and _gilt(daheim, neu)


# ================================================================== Satz 2: der verbrauchte Link

@pytest.mark.parametrize("wann", ["vor-dem-neuen", "nach-dem-neuen"])
def test_neues_bild_sagt_dass_sich_mit_dem_alten_ein_geraet_verbunden_hat(seite, daheim, wann):  # noqa: F811
    alt = _oeffne_bild(seite, daheim)
    seite.werte("(clearInterval(koppeln.takt), 1)")     # die Seite weiss es noch nicht
    assert daheim.verbinde(schluessel=alt)[0] == 200
    if wann == "nach-dem-neuen":                        # die Rücknahme kommt später an als der Wunsch
        seite.werte("""(() => { const echt = fetch;
            fetch = (weg, wie) => String(wie && wie.body).includes('zurueck')
                ? new Promise((los) => setTimeout(los, 1500)).then(() => echt(weg, {...wie, signal: undefined}))
                : echt(weg, wie); return 1; })()""")
    seite.klicke("#koppelneu")
    seite.warte_auf("!!document.querySelector('#koppelcode canvas')")
    seite.warte_auf(WARNT, 5)
    time.sleep(1.5)
    text = seite.werte(WARNT)
    assert "Der vorige Link war schon verbraucht: Ein Gerät hat sich damit verbunden." in text
    assert "--kennwort-erneuern" in text and "Dienst neu starten" in text and "Gerät verloren?" in text
    assert _gilt(daheim, _link_im_bild(seite)) and seite.werte(SATZ).startswith("Halt das neue Gerät")
    seite.klicke("#koppelzu")
    time.sleep(0.5)
    seite.klicke("#koppeln")
    seite.warte_auf("!!document.querySelector('#koppelcode canvas')")
    assert not seite.werte(WARNT), "beim nächsten Mal steht sie nicht mehr da"


def test_auch_beim_schliessen_steht_der_weg_zum_trennen_da(seite, daheim):  # noqa: F811
    schluessel = _oeffne_bild(seite, daheim)
    seite.werte("(clearInterval(koppeln.takt), 1)")
    assert daheim.verbinde(schluessel=schluessel)[0] == 200
    seite.klicke("#koppelzu")
    seite.warte_auf(f"{OFFEN} && {WARNT}", 5)
    assert "--kennwort-erneuern" in seite.werte(WARNT) and "verbunden" in seite.werte(SATZ)
    assert seite.werte("document.getElementById('koppelbild').innerText.match(/schon verbraucht/g).length") == 1


def test_ohne_verbundenes_geraet_warnt_nichts(seite, daheim):  # noqa: F811
    _oeffne_bild(seite, daheim)
    for _ in range(3):
        vorher = daheim.klasse.schluessel_offen
        seite.klicke("#koppelneu")
        assert _warte(lambda: daheim.klasse.schluessel_offen is not vorher)
        seite.warte_auf("!!document.querySelector('#koppelcode canvas')")
    time.sleep(1)
    assert not seite.werte(WARNT)


def test_der_dienst_weiss_es_noch_nach_mehreren_neuen_links(daheim):  # noqa: F811
    def stand(wert):
        return daheim.frage(daheim.modul.WEG_KOPPLUNG, {"stand": wert, "zurueck": True}, angemeldet=True)[1]["stand"]

    alt, ersetzt = daheim.hole()["schluessel"], None
    assert daheim.verbinde(schluessel=alt)[0] == 200
    for _ in range(20):
        ersetzt = daheim.hole()["schluessel"]
    neu = daheim.hole()["schluessel"]
    falsch = ("a" if alt[0] != "a" else "b") + alt[1:]
    assert (stand(alt), stand(ersetzt), stand(falsch)) == ("verbraucht", "abgelaufen", "abgelaufen")
    assert daheim.verbinde(schluessel=alt)[0] == 403, "gemerkt heisst nicht gültig"
    assert _gilt(daheim, neu)
    for _ in range(12):
        assert daheim.verbinde(schluessel=daheim.hole()["schluessel"])[0] == 200
    assert len(daheim.klasse.schluessel_verbraucht) <= 8


# ================================================================== Satz 3: die Probenlücken aus A1668

def test_eine_abgebrochene_navigation_laesst_das_bild_stehen(seite, daheim):  # noqa: F811
    """204 heisst: Der Browser bleibt auf der Seite. Wer nur «beforeunload» hört, nähme den Link trotzdem weg."""
    class Leer(http.server.BaseHTTPRequestHandler):
        gefragt = threading.Event()

        def do_GET(self):                               # noqa: N802
            self.send_response(204)
            self.end_headers()
            self.gefragt.set()

        def log_message(self, *_):
            pass

    leer = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Leer)
    threading.Thread(target=leer.serve_forever, daemon=True).start()
    try:
        schluessel = _oeffne_bild(seite, daheim)
        seite.werte(f"(location.href = 'http://127.0.0.1:{leer.server_address[1]}/', 1)")
        assert Leer.gefragt.wait(5)
        time.sleep(1)
        assert seite.werte(_PUNKTE) and _gilt(daheim, schluessel)
    finally:
        leer.shutdown()
        leer.server_close()


def test_die_restzeit_ist_die_des_vorigen_links(seite, daheim):  # noqa: F811
    _oeffne_bild(seite, daheim)
    seite.werte("(koppeln.ende = performance.now() + 65000, 1)")
    seite.werte("(fetch = () => Promise.reject(new TypeError('Probe')), 1)")
    seite.klicke("#koppelneu")
    seite.warte_auf(f"/Der vorige Link gilt noch höchstens \\d:\\d\\d/.test({SATZ})", 8)
    minuten, sekunden = re.search(r"noch höchstens (\d):(\d\d)", seite.werte(SATZ)).groups()
    assert 40 <= 60 * int(minuten) + int(sekunden) <= 65


def test_nach_dem_ablauf_fragt_die_seite_nicht_weiter(seite, daheim):  # noqa: F811
    _oeffne_bild(seite, daheim)
    seite.werte("""(() => { koppeln.ende = performance.now() + 2500; window.zurueck = 0; const echt = fetch;
        fetch = (weg, wie) => { if (String(wie && wie.body).includes('zurueck')) {
            window.zurueck += 1; return Promise.reject(new TypeError('Probe')); } return echt(weg, wie); };
        return 1; })()""")
    seite.klicke("#koppelzu")
    seite.warte_auf(f"{SATZ} === 'Der Link ist abgelaufen.'", 8)
    gefragt = seite.werte("window.zurueck")
    time.sleep(2.5)
    assert gefragt >= 2 and seite.werte("window.zurueck") == gefragt


class _Leitung:
    """Eine Weiterleitung zum Dienst, die jede Richtung um ``zoegern`` Sekunden verzögert."""

    def __init__(self, ziel):
        self.ziel, self.zoegern = ziel, 0.0
        self.horcher = socket.create_server(("127.0.0.1", 0))
        self.anschluss = self.horcher.getsockname()[1]
        threading.Thread(target=self._nimm_an, daemon=True).start()

    def _nimm_an(self):
        while True:
            try:
                aussen, _ = self.horcher.accept()
            except OSError:
                return
            threading.Thread(target=self._verbinde, args=(aussen,), daemon=True).start()

    def _verbinde(self, aussen):
        time.sleep(self.zoegern)
        innen = socket.create_connection(("127.0.0.1", self.ziel))
        threading.Thread(target=self._pumpe, args=(aussen, innen), daemon=True).start()
        self._pumpe(innen, aussen)

    def _pumpe(self, von, nach):
        stuecke = queue.Queue()

        def gib_weiter():
            while True:
                faellig, stueck = stuecke.get()
                time.sleep(max(0.0, faellig - time.monotonic()))
                try:
                    if not stueck:
                        nach.shutdown(socket.SHUT_WR)
                        return
                    nach.sendall(stueck)
                except OSError:
                    return

        threading.Thread(target=gib_weiter, daemon=True).start()
        while True:
            try:
                stueck = von.recv(65536)
            except OSError:
                stueck = b""
            stuecke.put((time.monotonic() + self.zoegern, stueck))
            if not stueck:
                return


def test_die_bitte_ueberlebt_den_geschlossenen_browser_auf_langsamer_leitung(daheim):  # noqa: F811
    leitung = _Leitung(daheim.anschluss)
    eigener = _chromium()
    if eigener is None:
        pytest.skip("kein Chromium")
    try:
        with eigener as fremd:
            tab, _ = fremd.neuer_tab()
            tab.fenster(900, 900)
            ort = f"127.0.0.1:{leitung.anschluss}/"
            tab.gehe(f"http://{daheim.modul.BENUTZER}:{daheim.klasse.kennwort}@{ort}")
            tab.warte_auf("!!document.getElementById('koppeln')")
            tab.gehe(f"http://{ort}?")
            tab.warte_auf("location.href.endsWith('?') && !!document.getElementById('koppeln')")
            schluessel = _oeffne_bild(tab, daheim)
            time.sleep(0.3)
            leitung.zoegern = 1.5
            time.sleep(0.2)
            assert _gilt(daheim, schluessel)
            try:
                tab.rufe("Browser.close")
            except Exception:                           # noqa: BLE001 — der Browser ist dann schon weg
                pass
            assert _warte(lambda: not _gilt(daheim, schluessel), 12), "der Link gilt weiter"
    finally:
        leitung.horcher.close()


# ================================================================== die Reste aus A1627

@pytest.fixture
def zwei_bilder(server_modul, tmp_path, monkeypatch):  # noqa: F811
    h = _Heim(server_modul, _mappe_mit(tmp_path / "Haus", 2), monkeypatch)
    yield h
    h.aus()


def _oeffne_in(browser, h, groesse):  # noqa: F811
    tab, kennung = browser.neuer_tab()
    tab.fenster(*groesse)
    mensch = _Mensch(h.modul, tab)
    tab.gehe(h.adresse)
    tab.warte_auf("/Bild/.test((document.getElementById('stand') || {}).textContent || '')", 40)
    return tab, kennung, mensch


#: Erst dann steht der Satz im Koppelfenster, und die Knöpfe rücken nicht mehr.
_STEHT = "!document.getElementById('koppelneu').hidden"


#: Trifft ein Klick in die Mitte des Elements auch wirklich das Element, und liegt es ganz im Fenster?
def _bedienbar(tab, selektor) -> bool:
    return tab.werte(f"""(() => {{ const e = document.querySelector('{selektor}'), r = e.getBoundingClientRect();
        const t = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2);
        return e.contains(t) && r.x >= 0 && r.y >= 0 && r.right <= innerWidth && r.bottom <= innerHeight; }})()""")


@pytest.mark.parametrize("groesse", [(1024, 640), (390, 740)], ids=["breit", "telefon"])
@pytest.mark.parametrize("zuerst", ["dialog", "sperre"])
@pytest.mark.parametrize("dialog", ["koppelbild", "strichfrage"])
def test_der_hinweis_ist_auch_ueber_einem_offenen_dialog_bedienbar(browser, zwei_bilder, dialog, zuerst,  # noqa: F811
                                                                   groesse):
    h = zwei_bilder
    tab, kennung, mensch = _oeffne_in(browser, h, groesse)
    try:
        if dialog == "strichfrage":
            _zeichne(tab)

        def oeffne_dialog():
            if dialog == "koppelbild":
                tab.werte("scrollTo(0, 0)")
                tab.klicke("#koppeln")
                tab.warte_auf(_STEHT)
            else:
                andere = tab.werte("[...document.getElementById('unterlage').options].map(o => o.value)"
                                   ".find(w => w !== document.getElementById('unterlage').value)")
                _waehle(tab, andere)
            tab.warte_auf(f"document.getElementById('{dialog}').open")

        def sperre():
            h.kennwort(NEU)
            mensch.weiss = None
            tab.warte_auf(_da(""), 15)

        for schritt in ((oeffne_dialog, sperre) if zuerst == "dialog" else (sperre, oeffne_dialog)):
            schritt()
        _bediene(tab, 0.3)
        assert _bedienbar(tab, "#neuanmelden")
        assert _bedienbar(tab, "#koppelzu" if dialog == "koppelbild" else "#frageBleiben"), "er verdeckt nichts"
        assert tab.werte(f"""(() => {{ const h = document.getElementById('abgemeldet').getBoundingClientRect();
            const d = document.getElementById('{dialog}').getBoundingClientRect();
            return h.top >= d.top && h.bottom <= d.bottom && h.left >= d.left && h.right <= d.right; }})()""")
        mensch.weiss = NEU
        tab.klicke("#neuanmelden")
        tab.warte_auf(f"!{_da('')}", 10)
        assert tab.werte(f"document.getElementById('{dialog}').open"), "der Dialog bleibt, wo er war"
        # Verborgen steht er nicht im Dialog, sonst zählt sein Knopf dort mit (Probe aus A1483).
        assert tab.werte("document.getElementById('abgemeldet').parentElement === document.body")
        tab.klicke("#koppelzu" if dialog == "koppelbild" else "#frageBleiben")
        _bediene(tab, 2)
        assert not tab.werte("document.querySelector('dialog[open]')")
        # Und das nächste Mal steht der Hinweis wieder unten auf der Seite.
        h.kennwort("noch-ein-anderes-kennwort")
        mensch.weiss = None
        tab.warte_auf(_da(""), 15)
        assert _bedienbar(tab, "#neuanmelden")
        assert tab.werte("document.getElementById('abgemeldet').parentElement === document.body")
    finally:
        browser.schliesse_tab(tab, kennung)


def test_schliesst_man_den_dialog_bleibt_der_hinweis(browser, zwei_bilder):  # noqa: F811
    tab, kennung, mensch = _oeffne_in(browser, zwei_bilder, (1024, 640))
    try:
        zwei_bilder.kennwort(NEU)
        mensch.weiss = None
        tab.warte_auf(_da(""), 15)
        tab.klicke("#koppeln")
        tab.warte_auf(f"{OFFEN} && {_STEHT}")
        tab.klicke("#koppelzu")
        _bediene(tab, 0.5)
        assert not tab.werte(OFFEN) and tab.werte(_da("")) and _bedienbar(tab, "#neuanmelden")
    finally:
        browser.schliesse_tab(tab, kennung)


_KNOPF = "[...document.querySelectorAll('button')].find(b => b.textContent.trim() === 'Einstellungen übernehmen')"
_ABSAGE = "nimmt das Kennwort dieses Fensters nicht mehr an"


def test_nach_dem_anmelden_steht_der_ueberholte_satz_nirgends_mehr(heim, oeffne):  # noqa: F811
    tab, mensch = oeffne("")
    heim.kennwort(NEU)
    mensch.weiss = None
    tab.warte_auf(_da(""), 15)
    tab.werte("""(() => { const f = document.querySelector('[data-name=aufloesung]'); f.value = '768';
        for (const art of ['input', 'change']) f.dispatchEvent(new Event(art, {bubbles: true})); return 1; })()""")
    tab.werte(f"({_KNOPF}.click(), 1)")
    _bediene(tab, 1)
    zahl = f"(document.body.innerText.match(/{_ABSAGE}/g) || []).length"
    assert tab.werte(zahl) >= 2, "im Hinweis und dort, wo man gedrückt hat"
    mensch.weiss = NEU
    tab.klicke("#neuanmelden")
    tab.warte_auf(f"!{_da('')}", 10)
    assert tab.werte(zahl) == 0
    assert "Jetzt bist du wieder angemeldet. Versuch es noch einmal." in tab.werte("document.body.innerText")
    assert tab.werte("document.querySelector('[data-name=aufloesung]').value") == "768"
    tab.werte(f"({_KNOPF}.click(), 1)")
    tab.warte_auf("document.body.innerText.includes('Einstellungen übernommen.')", 10)


# Die sechs Eingriffe, die in A1627 grün blieben. Hier zählt jede Antwort, darum fragt die Seite nicht selbst.
def _still(tab):
    tab.werte("""(() => { for (let i = 1; i < 9999; i++) clearInterval(i);
        window.frage = async () => { try { return (await fetch('/api/fortschritt')).status; }
                                     catch (fehler) { return 'kein Netz'; } }; return 1; })()""")
    _bediene(tab, 1)


def test_nach_genau_zwei_absagen_steht_der_hinweis(heim, oeffne):  # noqa: F811
    tab, mensch = oeffne("")
    _still(tab)
    heim.kennwort(NEU)
    mensch.weiss = None
    assert tab.werte("window.frage()") == 401 and not tab.werte(_da(""))
    assert tab.werte("window.frage()") == 401 and tab.werte(_da(""))
    bisher = len(heim.antworten)
    assert tab.werte("window.frage()") == 401 and len(heim.antworten) == bisher


@pytest.mark.parametrize("art", ["403", "kein Netz"])
def test_ein_verbot_und_ein_ausfall_sind_keine_absage(heim, oeffne, monkeypatch, art):  # noqa: F811
    tab, _ = oeffne("")
    _still(tab)
    if art == "403":
        echt = heim.modul.Flaeche.send_response
        monkeypatch.setattr(heim.modul.Flaeche, "send_response", lambda h, code, *r: echt(h, 403, *r))
    else:
        heim.aus()
    for _ in range(4):
        assert str(tab.werte("window.frage()")) == art
    assert not tab.werte(_da(""))
    if art != "403":
        heim.an()                                       # damit das Abräumen etwas zum Anhalten hat


def test_die_absage_redet_nicht_in_den_kopf_der_seite(heim, oeffne):  # noqa: F811
    tab, mensch = oeffne("")
    heim.kennwort(NEU)
    mensch.weiss = None
    tab.warte_auf(_da(""), 15)
    _bediene(tab, 5)
    kopf = tab.werte("document.getElementById('stand').textContent")
    assert "abfragen" not in kopf and "Kennwort" not in kopf, kopf


def test_auch_eine_noch_offene_frage_redet_nicht_in_den_kopf(heim, oeffne, monkeypatch):  # noqa: F811
    """Die erste Frage der Seite ist noch unterwegs, da wechselt das Kennwort (A1813, auf GitHub zufällig rot)."""
    echt = heim.modul.Flaeche.do_GET
    monkeypatch.setattr(heim.modul.Flaeche, "do_GET",
                        lambda h: (h.path.startswith("/api/fortschritt") and time.sleep(1), echt(h))[1])
    tab, mensch = oeffne("")
    heim.kennwort(NEU)
    mensch.weiss = None
    tab.warte_auf(_da(""), 15)
    kopf = tab.werte("document.getElementById('stand').textContent")
    assert (401, "/api/fortschritt") in heim.antworten and "Bild" in kopf, kopf
    assert "abfragen" not in kopf and "ennwort" not in kopf, kopf


def test_waehrend_eines_laufs_sagt_der_kopf_dass_die_frage_nicht_ankam(heim, oeffne):  # noqa: F811
    """Dort stünde sonst weiter «rechnet …», und davon weiss die Seite nichts mehr."""
    tab, mensch = oeffne("")
    _still(tab)
    heim.kennwort(NEU)
    mensch.weiss = None
    kopf = tab.werte("""(async () => { const s = document.getElementById('stand'); s.textContent = 'rechnet …';
        laufUhr = setInterval(() => {}, 1e6); await fortschrittHolen(); return s.textContent; })()""")
    assert "abfragen" in kopf and "rechnet" not in kopf, kopf


def test_nach_rechnen_sagt_der_kopf_dass_schon_die_erste_frage_nicht_ankam(heim, oeffne, werk, monkeypatch):  # noqa: F811
    """Bis zur ersten Antwort läuft noch keine Uhr. «rechnet …» bliebe sonst stehen, auch nach dem Ende des Laufs."""
    lauf, verzug = werk(halt_bei=1), threading.Event()
    echt = heim.modul.Flaeche.do_GET
    monkeypatch.setattr(heim.modul.Flaeche, "do_GET", lambda h: (
        verzug.is_set() and h.path.startswith("/api/fortschritt") and time.sleep(1), echt(h))[1])
    tab, mensch = oeffne("")
    kopf = "document.getElementById('stand').textContent"
    verzug.set()
    tab.werte("(rechnen(), 1)")
    tab.warte_auf(f"{kopf} === 'rechnet …' && endeAusstehend", 20)
    assert tab.werte("laufUhr === null"), "die erste Antwort ist schon da, die Probe misst nichts"
    heim.kennwort(NEU)
    mensch.weiss = None
    tab.warte_auf(_da(""), 15)
    _bediene(tab, 1.5)
    satz = tab.werte(kopf)
    lauf.weiter.set()
    assert "abfragen" in satz and "rechnet" not in satz, satz


def test_eine_absage_heisst_nicht_dass_das_laden_abbrach(heim, oeffne):  # noqa: F811
    """Wechselt das Kennwort, während ein Modell geladen wird, weiss die Seite nichts mehr davon, auch kein Ende."""
    tab, mensch = oeffne("")
    _still(tab)
    saetze = tab.werte("Object.values(LADEN_ABGEBROCHEN)")
    assert saetze
    heim.kennwort(NEU)
    mensch.weiss = None
    tab.werte("(async () => { ladeLief = 'gesehen'; await ladenNachsehen(); await ladenNachsehen(); return 1; })()")
    text = tab.werte("document.getElementById('ladesatz').textContent")
    assert not any(satz in text for satz in saetze), text
    assert tab.werte("ladeLief") == "gesehen"


def test_nach_dem_anmelden_fragt_die_seite_sofort_wieder(heim, oeffne):  # noqa: F811
    tab, mensch = oeffne("")
    heim.kennwort(NEU)
    mensch.weiss = None
    tab.warte_auf(_da(""), 15)
    _still(tab)
    mensch.weiss = NEU
    heim.antworten.clear()
    tab.klicke("#neuanmelden")
    tab.warte_auf(f"!{_da('')}", 10)
    _bediene(tab, 0.7)
    assert heim.antworten.count((200, "/api/fortschritt")) >= 2, heim.antworten


def test_waehrend_der_anmeldung_ist_der_knopf_gesperrt_und_ein_dienstfehler_heisst_nicht_kennwort(  # noqa: F811
        heim, oeffne, monkeypatch):
    tab, mensch = oeffne("")
    heim.kennwort(NEU)
    mensch.weiss = None
    tab.warte_auf(_da(""), 15)
    echt = heim.modul.Flaeche.send_response
    monkeypatch.setattr(heim.modul.Flaeche, "send_response", lambda h, code, *r: (time.sleep(1), echt(h, 502, *r))[1])
    tab.klicke("#neuanmelden")
    assert tab.werte("document.getElementById('neuanmelden').disabled")
    tab.warte_auf("document.getElementById('abgemeldetsatz').textContent.includes('antwortet gerade nicht richtig')", 10)
    assert not tab.werte("document.getElementById('neuanmelden').disabled")
