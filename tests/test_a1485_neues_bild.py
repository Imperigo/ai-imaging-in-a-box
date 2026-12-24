"""A1485 «Das neue Bild steht da»: Ein ausgetauschtes Bild erscheint auf der offenen Seite.

**Der Befund (Bau der Kette 0.4.1, 22.12.2026):** Die Adresse eines Bildes war Ordner und Name. Der
Browser gab nach einem Austausch darum das alte Bild noch einmal her, und mit A1369 stand «Bild
geändert» über dem alten Bild.

Gefahren gegen den echten ``server.py``, die Seite und die Knotenansicht in Chromium ohne Kopf mit
dem DevTools-Teil aus A0851, ohne neue Abhängigkeit (E8). Welches Bild zu sehen ist, sagt seine
Breite: Jede Fassung hat eine eigene.
"""
from __future__ import annotations

import json
import os
import shutil
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

import pytest

from aiimaging import bericht_pdf, knotenweg, projekt
from conftest import _mini_png
from test_a0851_klick_zum_bild import _Flaeche, browser, server_modul  # noqa: F401
from test_a1353_getipptes import _strich
from test_a1361_ohne_bild import FERTIG, KARTE, _namen, tab  # noqa: F401
from test_a1369_urteil_zum_bild import JPEG, _loch, mappe  # noqa: F401

ALT, DAZWISCHEN, NEU, ANDERS = 64, 150, 300, 420
BILD = "document.querySelectorAll('#bilder > .bild')[%d].querySelector('.rahmen > img')"
STAND = "document.getElementById('stand').textContent"
NACHSEHEN = "bilderPruefen()"


def _breite(tab, nummer=1):  # noqa: F811
    return tab.werte(f"(({BILD % nummer}) || {{}}).naturalWidth || null")


def _lege(datei, breite, hoehe=200):
    datei.write_bytes(_mini_png(breite, hoehe))


class _Offen:
    """Die Seite auf dieser Mappe; ``wege`` hält jede Anfrage fest, ``davor`` darf eingreifen."""

    def __init__(self, modul, tab, mappe):  # noqa: F811
        self.flaeche, self.tab, self.wege, self.davor = _Flaeche(modul, mappe), tab, [], None
        klasse = self.flaeche.server.RequestHandlerClass
        echt = klasse.do_GET

        def do_get(anfrage):
            self.wege.append(urllib.parse.unquote(anfrage.path))
            if self.davor:
                self.davor(anfrage.path)
            return echt(anfrage)

        klasse.do_GET = do_get

    def __enter__(self):
        self.adresse = self.flaeche.__enter__()
        self.tab.gehe(self.adresse)
        self.tab.warte_auf(FERTIG)
        self.tab.werte("[...document.images].forEach((i) => { i.loading = 'eager'; })")
        self.tab.warte_auf("[...document.images].every((i) => i.complete)")
        self.wege.clear()
        return self

    def __exit__(self, *_):
        self.tab.werte("typeof tafel === 'object' && (tafel.gezeichnet = false)")   # sonst fragt der Browser vor dem Verlassen (A1483)
        self.tab.gehe("about:blank")
        self.flaeche.__exit__()

    def bilder(self):
        return [w for w in self.wege if w.startswith("/bild")]


# ------------------------------------------------------------------ Satz 1: das neue steht da

def test_das_neue_bild_steht_da_ohne_zutun(server_modul, mappe, tab):  # noqa: F811
    """Die Seite bleibt sich selbst überlassen: Sie sieht alle zehn Sekunden nach."""
    with _Offen(server_modul, tab, mappe):
        assert _breite(tab) == ALT and "GEPRÜFT" in tab.werte(KARTE % 1)
        _lege(mappe / _namen(mappe)[1], NEU)
        tab.warte_auf(f"(({BILD % 1}) || {{}}).naturalWidth === {NEU}", frist=20)
        assert "BILD GEÄNDERT" in tab.werte(KARTE % 1)
        reihe = "document.querySelector('#bilder > .reihe').children[1]"
        assert tab.werte(reihe + ".querySelector('img').naturalWidth") == NEU
        assert "BILD GEÄNDERT" in tab.werte(reihe + ".innerText")


def test_auch_waehrend_eines_laufs(server_modul, mappe, tab):  # noqa: F811
    with _Offen(server_modul, tab, mappe):
        _lege(mappe / _namen(mappe)[1], NEU)
        tab.werte("laufUhr = setInterval(() => {}, 1e6); bilderPruefen()")
        assert _breite(tab) == NEU
        tab.werte("clearInterval(laufUhr); laufUhr = null")


def test_neu_oeffnen_zeigt_das_neue_bild(server_modul, mappe, tab):  # noqa: F811
    """Der Weg von «Öffnen» und jedem Speichern: Die Seite zeichnet alles neu."""
    with _Offen(server_modul, tab, mappe):
        _lege(mappe / _namen(mappe)[1], NEU)
        tab.werte("laden()")
        tab.werte(BILD % 1 + ".scrollIntoView()")
        tab.warte_auf(f"({BILD % 1}).naturalWidth === {NEU}")


@pytest.mark.parametrize("fall", ["weg", "kaputt"])
def test_ein_bild_das_verschwindet_und_wiederkommt(server_modul, mappe, tab, fall):  # noqa: F811
    datei = mappe / _namen(mappe)[1]
    inhalt = datei.read_bytes()
    with _Offen(server_modul, tab, mappe):
        datei.unlink() if fall == "weg" else datei.write_bytes(inhalt[:50])
        tab.werte(NACHSEHEN)
        wort = "BILD FEHLT" if fall == "weg" else "BILD NICHT LESBAR"
        assert wort in tab.werte(KARTE % 1) and _breite(tab) is None
        assert "2 von 3 Bildern da" in tab.werte("document.getElementById('bilder').innerText")
        datei.write_bytes(inhalt)
        tab.werte(NACHSEHEN)
        assert _breite(tab) == ALT and "GEPRÜFT" in tab.werte(KARTE % 1)
        assert "3 von 3 Bildern da" in tab.werte("document.getElementById('bilder').innerText")


# ------------------------------------------------------------------ Satz 2: Bild und Urteil

#: Schreibt bei jeder Änderung und bei jedem gezeichneten Bild mit, was an der zweiten Karte steht.
MITSCHRIFT = """(() => { window.__gesehen = new Set();
  const schau = () => { for (const [karte, art] of [
        [document.querySelectorAll('#bilder > .bild')[1], 'karte'],
        [document.querySelector('#bilder > .reihe').children[1], 'reihe']]) {
      const i = karte.querySelector('.rahmen > img');
      window.__gesehen.add([art, i ? (i.complete ? i.naturalWidth : 'laedt') : 'keines',
                            /BILD GEÄNDERT/.test(karte.innerText) ? 'geaendert'
                            : /GEPRÜFT/.test(karte.innerText) ? 'geprueft' : 'ohne'].join(' ')); } };
  new MutationObserver(schau).observe(document.getElementById('bilder'),
                                      {childList: true, subtree: true, attributes: true});
  const immer = () => { schau(); requestAnimationFrame(immer); }; immer(); })()"""


def _passt_immer(tab):  # noqa: F811
    gesehen = tab.werte("[...window.__gesehen]")
    for zeile in gesehen:
        _art, breite, wort = zeile.split()
        erlaubt = {str(ALT): {"geprueft"}, str(NEU): {"geaendert"}, str(ANDERS): {"geaendert"}, str(DAZWISCHEN): {"geaendert"},
                   "keines": {"ohne"}}.get(breite)            # «laedt» und 0: es ist kein Bild zu sehen
        assert erlaubt is None or wort in erlaubt, gesehen
    return gesehen


def test_zweimal_schnell_getauscht(server_modul, mappe, tab):  # noqa: F811
    """Fremd und gleich wieder zurück, an jeder Stelle des Ablaufs: Nie steht ein Urteil neben
    einem Bild, dem es nicht gehört, und am Ende steht der letzte Stand da."""
    datei = mappe / _namen(mappe)[1]
    echt = datei.read_bytes()
    with _Offen(server_modul, tab, mappe) as seite:
        tab.werte(MITSCHRIFT)
        for stelle in ("/api/warteschlange", "?bilder=1", "/bild"):
            _lege(datei, NEU)
            faellig = [True]

            def davor(weg, stelle=stelle, faellig=faellig):
                if stelle in weg and faellig:
                    faellig.clear()
                    datei.write_bytes(echt)
            seite.davor = davor
            tab.werte(NACHSEHEN)
            assert not faellig, f"{stelle} wurde nicht gefragt"
            assert _breite(tab) == ALT and "GEPRÜFT" in tab.werte(KARTE % 1), stelle
            _passt_immer(tab)
        # Und während das neue Bild geholt wird, kommt das nächste.
        for breite in (NEU, ANDERS, NEU):
            _lege(datei, DAZWISCHEN)
            faellig = [True]

            def davor2(weg, faellig=faellig, breite=breite):
                if "/bild" in weg and faellig:
                    faellig.clear()
                    _lege(datei, breite)
            seite.davor = davor2
            tab.werte(NACHSEHEN)
            assert not faellig
            assert _breite(tab) == breite and "BILD GEÄNDERT" in tab.werte(KARTE % 1)
        assert not any(str(DAZWISCHEN) in zeile for zeile in _passt_immer(tab))


def test_dauernd_getauscht_bleibt_bild_und_urteil_zusammen(server_modul, mappe, tab):  # noqa: F811
    datei = mappe / _namen(mappe)[1]
    echt = datei.read_bytes()
    with _Offen(server_modul, tab, mappe) as seite:
        tab.werte(MITSCHRIFT)
        nummer = [0]

        def davor(_weg):
            nummer[0] += 1
            datei.write_bytes(echt) if nummer[0] % 2 else _lege(datei, NEU)
        seite.davor = davor
        for _ in range(6):
            tab.werte(NACHSEHEN)
            tab.werte("laden()")
        _passt_immer(tab)
        seite.davor = None
        _lege(datei, ANDERS)
        tab.werte(NACHSEHEN)
        assert _breite(tab) == ANDERS
        assert f"karte {ANDERS} geaendert" in _passt_immer(tab)


def test_getauscht_waehrend_der_server_urteilt(server_modul, mappe, monkeypatch):  # noqa: F811
    """Die Antwort selbst: Urteil und Stand kommen aus derselben Datei."""
    name, echt = _namen(mappe)[1], server_modul._bild_fuer_die_flaeche
    datei = mappe / name
    alt, mal = datei.read_bytes(), [0]
    p = projekt.oeffne(mappe)["projekt"]

    def dazwischen(eintrag, *a, **k):
        antwort = echt(eintrag, *a, **k)
        if eintrag["bild"] == name and mal[0] < wie_oft:
            mal[0] += 1
            _lege(datei, NEU) if mal[0] % 2 else datei.write_bytes(alt)
        return antwort
    monkeypatch.setattr(server_modul, "_bild_fuer_die_flaeche", dazwischen)
    wie_oft = 1
    d = server_modul._bilder_mit_stand(p, mappe)
    assert d["bilder"][1]["geaendert"] is True
    assert d["bildstaende"][name] == server_modul._stand_der_bytes(datei.read_bytes())
    datei.write_bytes(alt)
    mal[0], wie_oft = 0, 1000
    d = server_modul._bilder_mit_stand(p, mappe)
    assert d["bildstaende"][name] == server_modul.STAND_WECHSELT


def test_der_server_gibt_zum_stand_nur_dieses_bild(server_modul, mappe):  # noqa: F811
    name = _namen(mappe)[1]
    datei = mappe / name
    with _Flaeche(server_modul, mappe) as adresse:
        def hole(weg, **mehr):
            frage = urllib.parse.urlencode({"ordner": str(mappe), "name": name, **mehr})
            try:
                with urllib.request.urlopen(adresse + weg + "?" + frage) as a:
                    return a.status, a.read(), a.headers["Cache-Control"]
            except urllib.error.HTTPError as e:
                return e.code, e.read(), e.headers["Cache-Control"]

        def neuer(stand):
            frage = urllib.parse.urlencode({"ordner": str(mappe), "name": name, "stand": stand})
            with urllib.request.urlopen(adresse + "knoten/skizze?" + frage) as a:
                return a.read(), a.headers["X-Bild-Neuer"]
        stand = json.loads(hole("api/projekt")[1])["bildstaende"][name]
        code, inhalt, speicher = hole("bild", stand=stand)
        assert code == 200 and inhalt == datei.read_bytes() and "immutable" in speicher
        # Ohne Stand wie bisher, für die App und das iPad.
        assert hole("bild") == (200, datei.read_bytes(), "no-store")
        assert neuer(stand) == (datei.read_bytes(), None)
        _lege(datei, NEU)
        assert neuer(stand) == (datei.read_bytes(), "1")      # am Knoten auch das neuere, und er weiss es
        code, inhalt, speicher = hole("bild", stand=stand)
        assert code == 409 and "ausgetauscht" in json.loads(inhalt)["fehler"]
        assert "immutable" not in (speicher or "")
        assert hole("bild") == (200, datei.read_bytes(), "no-store")


def test_ein_beurteiltes_jpeg_bleibt_lesbar(server_modul, mappe):  # noqa: F811
    """Der Stand wird mit der Prüfsumme des Urteils gelesen: Sonst gälte ein beurteiltes JPEG, an dem
    die Bibliothek zweifelt, nach dem ersten Nachsehen als kaputt."""
    datei = mappe / "bild.jpg"
    datei.write_bytes(_loch(JPEG, len(JPEG) // 2, 520))
    vergangen = time.time() - 60
    os.utime(datei, (vergangen, vergangen))
    p = projekt.oeffne(mappe)["projekt"]
    projekt.vermerke_bild(p, bild="bild.jpg", schicht="ai-imaging-layer", urteil=True, score=0.9,
                          schwelle=0.6, abdruck=projekt.bild_abdruck(datei))
    projekt.speichere(p, mappe)
    time.sleep(2.1)                    # eine eben geschriebene Datei merkt sich die Bibliothek nicht
    server_modul.warteschlange(mappe)
    assert server_modul.sicht(mappe)["bilder"][-1]["zeichen"] == "bestanden"


def test_das_urteil_kommt_nach_der_datei(server_modul, mappe, tab):  # noqa: F811
    """Ein anderes Gerät legt zuerst das Bild ab und schreibt dann, was dazu gilt. Die Datei ändert sich
    dabei nicht mehr, das Wort an Karte und Reihe schon. Danach wird nicht mehr nach allem gefragt."""
    name = _namen(mappe)[1]
    p = projekt.oeffne(mappe)["projekt"]
    for b in p["bilder"]:
        b["zuletzt_vermerkt"] = "2026-01-01T00:00:00+00:00"
    projekt.speichere(p, mappe)
    with _Offen(server_modul, tab, mappe) as seite:
        _lege(mappe / name, NEU)
        tab.werte(NACHSEHEN)
        assert "BILD GEÄNDERT" in tab.werte(KARTE % 1)
        p = projekt.oeffne(mappe)["projekt"]
        projekt.vermerke_bild(p, bild=name, schicht=p["bilder"][1]["schicht"], urteil=False, score=0.31,
                              schwelle=0.6, abdruck=projekt.bild_abdruck(mappe / name))
        projekt.speichere(p, mappe)
        seite.wege.clear()
        tab.werte(NACHSEHEN)
        for ort in (KARTE % 1, "document.querySelector('#bilder > .reihe').children[1].innerText"):
            assert "GEÄNDERT" not in tab.werte(ort) and "0.31" in tab.werte(ort), ort
        assert _breite(tab) == NEU and seite.bilder() == []
        assert tab.werte("[...document.querySelectorAll('#bilder > .bild')].findIndex((k) => k.id === 'juengstes-bild')") == 1
        assert tab.werte("document.querySelectorAll('#juengstes-bild').length") == 1
        seite.wege.clear()
        tab.werte(NACHSEHEN)
        assert len(seite.wege) == 1 and "bilder=1" not in seite.wege[0], seite.wege


#: Was in jedem Rahmen der dritten Karte steht: Breite des Bildes und sein Wort.
RAHMEN = """[...document.querySelectorAll('#bilder > .bild')[2].querySelectorAll('.rahmen')].map(
  (r) => [(r.querySelector('img') || {}).naturalWidth || null, r.innerText.replace(/\\n/g, ' ')])"""


def _umschalten(tab, nummer):  # noqa: F811
    tab.werte("(() => { const k = document.querySelectorAll('#bilder > .bild')[2].querySelectorAll('.umschalter button')"
              f"[{nummer}]; if (k) k.click(); }})()")
    tab.warte_auf("[...document.querySelectorAll('#bilder > .bild')[2].querySelectorAll('img')].every((i) => i.complete)")
    time.sleep(0.1)


@pytest.mark.parametrize("nachgesehen", [True, False])
def test_kein_fremdes_bild_unter_geprueft_im_vergleich(server_modul, mappe, tab, nachgesehen):  # noqa: F811
    """Das Vorher verschwindet, dann liegt dort ein fremdes Bild. Umgeschaltet wird, bevor die Seite es weiss."""
    p = projekt.oeffne(mappe)["projekt"]
    name = p["bilder"][1]["bild"]
    p["bilder"][2].setdefault("herkunft", {})["unterlage"] = {"bild": name}
    projekt.speichere(p, mappe)
    echt = (mappe / name).read_bytes()
    with _Offen(server_modul, tab, mappe):
        tab.werte("document.querySelectorAll('#bilder > .bild')[2].scrollIntoView()")
        _umschalten(tab, 1)
        tab.werte("(() => { const r = document.querySelectorAll('#bilder > .bild')[2].querySelector('.wischregler'); "
                  "r.value = 30; r.dispatchEvent(new Event('input')); })()")
        (mappe / name).unlink()
        if nachgesehen:
            tab.werte(NACHSEHEN)
        _lege(mappe / name, NEU)
        # Unter der Adresse, die diese Seite kennt, kommt das fremde Bild nicht: nach dem Nachsehen keines,
        # davor das echte aus dem Speicher des Browsers.
        gibt = tab.werte(f"fetch(bildweg(gezeigteMappe.ordner, {json.dumps(name)})).then("
                         "async (a) => [a.status, (await a.arrayBuffer()).byteLength])")
        assert gibt[0] == 409 if nachgesehen else gibt == [200, len(echt)], gibt
        for nummer in (0, 1, 0, 1):
            _umschalten(tab, nummer)
            for breite, wort in tab.werte(RAHMEN):
                assert breite != NEU or "GEPRÜFT" not in wort or "GEÄNDERT" in wort, tab.werte(RAHMEN)
        tab.werte(NACHSEHEN)
        # Steht das echte wieder da, gibt es auch den Vergleich wieder, und der Regler steht wie davor.
        (mappe / name).unlink()
        tab.werte(NACHSEHEN)
        (mappe / name).write_bytes(echt)
        tab.werte(NACHSEHEN)
        assert tab.werte("document.querySelectorAll('#bilder > .bild')[2].querySelectorAll('.umschalter button').length") == 2
        if nachgesehen:
            _umschalten(tab, 1)
        assert "GEPRÜFT" in tab.werte(KARTE % 1)


def test_der_regler_steht_nach_einer_luecke_wie_davor(server_modul, vergleich_ueber, tab):  # noqa: F811
    name = _namen(vergleich_ueber)[1]
    echt = (vergleich_ueber / name).read_bytes()
    with _Offen(server_modul, tab, vergleich_ueber):
        _umschalten(tab, 1)
        tab.werte("(() => { const r = document.querySelectorAll('#bilder > .bild')[2].querySelector('.wischregler'); "
                  "r.value = 30; r.dispatchEvent(new Event('input')); })()")
        (vergleich_ueber / name).unlink()
        tab.werte(NACHSEHEN)
        assert tab.werte("document.querySelectorAll('#bilder > .bild')[2].querySelector('.umschalter')") is None
        (vergleich_ueber / name).write_bytes(echt)
        tab.werte(NACHSEHEN)
        assert tab.werte("document.querySelectorAll('#bilder > .bild')[2].querySelector('.wischregler').value") == "30"


@pytest.mark.parametrize("art", ["anderes", "weg"])
def test_ein_bild_das_nicht_kam_kommt_wieder(server_modul, mappe, tab, art):  # noqa: F811
    """Beim Scrollen liegt kurz etwas anderes da, beim Nachsehen wieder das alte: Der Stand ist gleich."""
    datei = mappe / _namen(mappe)[1]
    echt = datei.read_bytes()
    with _Offen(server_modul, tab, mappe) as seite:
        weg_damit, gestoert, stoert = threading.Lock(), threading.Event(), [True]

        def davor(weg):
            with weg_damit:
                if weg.startswith("/bild") and stoert[0]:
                    _lege(datei, NEU) if art == "anderes" else datei.unlink(missing_ok=True)
                    gestoert.set()
        seite.davor = davor
        tab.werte("(() => { const alt = document.querySelectorAll('#bilder > .bild')[1];"
                  "const k = bildkarte(gezeigteMappe, gezeigteMappe.bilder[1], false);"
                  "k.querySelectorAll('img').forEach((i) => { i.loading = 'eager'; i.src += '&frisch=1'; });"
                  "alt.replaceWith(k); })()")
        assert gestoert.wait(5)
        with weg_damit:                              # eine Anfrage, die noch läuft, stört danach nicht mehr
            stoert[0] = False
            (mappe / "wieder.png").write_bytes(echt)
            os.replace(mappe / "wieder.png", datei)  # am Stück: Niemand liest eine halbe Datei
        tab.warte_auf("/nicht laden/.test(document.querySelectorAll('#bilder > .bild')[1].innerText) || ohneBild.size === 0")
        tab.werte(NACHSEHEN)
        tab.warte_auf(f"(({BILD % 1}) || {{}}).naturalWidth === {ALT}")
        assert "nicht laden" not in tab.werte(KARTE % 1) and "GEPRÜFT" in tab.werte(KARTE % 1)
        seite.wege.clear()
        tab.werte(NACHSEHEN)
        assert seite.bilder() == []


def test_ein_bild_das_der_browser_nie_zeigt_fragt_nicht_endlos(server_modul, mappe, tab):  # noqa: F811
    with _Offen(server_modul, tab, mappe) as seite:
        klasse = seite.flaeche.server.RequestHandlerClass
        echt = klasse._bild
        klasse._bild = lambda anfrage, *a, **k: anfrage._fehler("Das Bild liess sich nicht lesen.", 404)
        try:
            tab.werte(f"({BILD % 1}).src += '&frisch=1'")
            tab.warte_auf("ohneBild.size === 1")
            time.sleep(1.5)
            assert len(seite.wege) < 8, seite.wege
        finally:
            klasse._bild = echt


def test_hin_und_zurueck_waehrend_der_server_urteilt(server_modul, mappe, monkeypatch):  # noqa: F811
    """Vorher und nachher liegt das fremde da, beurteilt wurde das echte: Der Stand allein merkt es nicht."""
    name, echte = _namen(mappe)[1], server_modul._bild_fuer_die_flaeche
    datei = mappe / name
    echt = datei.read_bytes()
    _lege(datei, NEU)
    fremd, mal = datei.read_bytes(), [0]

    def dazwischen(eintrag, *a, **k):
        if eintrag["bild"] != name or mal[0] >= wie_oft:
            return echte(eintrag, *a, **k)
        mal[0] += 1
        datei.write_bytes(echt)
        antwort = echte(eintrag, *a, **k)
        datei.write_bytes(fremd)
        return antwort
    monkeypatch.setattr(server_modul, "_bild_fuer_die_flaeche", dazwischen)
    p = projekt.oeffne(mappe)["projekt"]
    wie_oft = 1
    d = server_modul._bilder_mit_stand(p, mappe)
    assert d["bilder"][1]["geaendert"] is True
    assert d["bildstaende"][name] == server_modul._stand_der_bytes(fremd)
    mal[0], wie_oft = 0, 1000
    assert server_modul._bilder_mit_stand(p, mappe)["bildstaende"][name] == server_modul.STAND_WECHSELT


def test_langes_lesen_haelt_niemanden_auf(server_modul, mappe, monkeypatch):  # noqa: F811
    """Nach dem Start liest der Server jedes Bild einmal ganz. Fortschritt und Abbrechen warten nicht."""
    echt, weiter, liest = bericht_pdf._bild_stand, threading.Event(), threading.Event()

    def langsam(*a, **k):
        liest.set()
        weiter.wait(20)
        return echt(*a, **k)
    with _Flaeche(server_modul, mappe) as adresse:
        monkeypatch.setattr(bericht_pdf, "_bild_stand", langsam)
        antwort = []
        frage = adresse + "api/warteschlange?ordner=" + urllib.parse.quote(str(mappe))
        faden = threading.Thread(target=lambda: antwort.append(json.loads(urllib.request.urlopen(frage).read())))
        faden.start()
        try:
            assert liest.wait(10)
            with urllib.request.urlopen(adresse + "api/fortschritt", timeout=5) as a:
                assert a.status == 200
            assert not antwort
        finally:
            weiter.set()
            faden.join()
        assert len(antwort[0]["bildstaende"]) == 3


# ------------------------------------------------------------------ Satz 3: Vergleich, Skizze, Bericht

@pytest.fixture
def vergleich_ueber(mappe):  # noqa: F811
    """Das dritte Bild entstand über dem zweiten: Das Vorher kommt nur von der Datei."""
    p = projekt.oeffne(mappe)["projekt"]
    p["bilder"][2].setdefault("herkunft", {})["unterlage"] = {"bild": p["bilder"][1]["bild"]}
    projekt.speichere(p, mappe)
    return mappe


@pytest.fixture
def vergleich(mappe):  # noqa: F811
    """Das dritte Bild liegt auf dem zweiten."""
    p = projekt.oeffne(mappe)["projekt"]
    p["bilder"][2]["basis"] = {"bild": p["bilder"][1]["bild"], "geometrie_bestanden": True, "grund": "Ja."}
    projekt.speichere(p, mappe)
    return mappe


def test_der_vergleich_nimmt_das_neue_bild_und_bleibt_eingestellt(server_modul, vergleich, tab):  # noqa: F811
    karte = "document.querySelectorAll('#bilder > .bild')[2]"
    with _Offen(server_modul, tab, vergleich):
        tab.werte(karte + ".querySelectorAll('.umschalter button')[1].click()")
        tab.werte(f"(() => {{ const r = {karte}.querySelector('.wischregler'); r.value = 30; "
                  "r.dispatchEvent(new Event('input')); r.focus(); })()")
        _lege(vergleich / _namen(vergleich)[1], NEU)
        tab.werte(NACHSEHEN)
        assert tab.werte(karte + ".querySelector('.deck img').naturalWidth") == NEU
        assert tab.werte(karte + ".querySelector('.rahmen > img').naturalWidth") == ALT
        assert tab.werte(karte + ".querySelector('.wischregler').value") == "30"
        assert "bei 30 %" in tab.werte(karte + ".innerText")
        assert tab.werte("document.activeElement.className") == "wischregler"
        assert "dieses Bild wurde geändert" in tab.werte(karte + ".querySelector('.basis').innerText")
        # «Nebeneinander» danach ebenso, und ein neuer Austausch schaltet nicht zurück.
        tab.werte(karte + ".querySelectorAll('.umschalter button')[0].click()")
        _lege(vergleich / _namen(vergleich)[1], ANDERS)
        tab.werte(NACHSEHEN)
        assert tab.werte(f"[...{karte}.querySelectorAll('.paar img')].map((i) => i.naturalWidth)") == [ANDERS, ALT]
        assert tab.werte(karte + ".querySelector('.wischregler')") is None


def _zeichne(tab, von, bis):  # noqa: F811
    tab.werte("document.getElementById('tafel').scrollIntoView({block: 'center'})")
    _strich(tab, von, bis)


ROT = """(() => { const t = document.getElementById('tafel');
  const p = t.getContext('2d').getImageData(0, 0, t.width, t.height).data;
  let n = 0, links = t.width, rechts = 0;
  for (let i = 3; i < p.length; i += 4) if (p[i] > 128) {
    const x = ((i - 3) / 4) % t.width; n++; links = Math.min(links, x); rechts = Math.max(rechts, x); }
  return {n, links: links / t.width, rechts: rechts / t.width, breite: t.width}; })()"""


def _waehle(tab, name):  # noqa: F811
    tab.werte(f"(() => {{ const w = document.getElementById('unterlage'); w.value = {json.dumps(name)}; "
              "w.dispatchEvent(new Event('change')); })()")
    _verwerfen(tab)


def _verwerfen(tab):  # noqa: F811
    """Fragt die Seite nach den Strichen (A1483), werden sie verworfen; ohne die Frage geschieht nichts."""
    tab.werte("new Promise((f) => setTimeout(() => { const k = document.getElementById('frageVerwerfen'); "
              "if (k && k.closest('dialog').open) k.click(); setTimeout(f, 50); }, 50))")


@pytest.mark.parametrize("breite", [320, 640])
def test_striche_bleiben_und_liegen_auf_dem_neuen_bild(server_modul, mappe, tab, breite):  # noqa: F811
    """320: gleich gross, anderer Inhalt. 640: doppelt so gross; die Striche wachsen mit."""
    name = _namen(mappe)[1]
    _lege(mappe / name, 320, 200)
    with _Offen(server_modul, tab, mappe) as seite:
        _waehle(tab, name)
        tab.warte_auf("document.getElementById('tafel').width === 320")
        _zeichne(tab, .3, .6)
        vorher = tab.werte(ROT)
        assert vorher["n"]
        (mappe / name).write_bytes(_mini_png(breite, breite * 200 // 320) + b"anders")
        tab.werte(NACHSEHEN)
        tab.warte_auf(f"document.getElementById('tafel').width === {breite}")
        nachher = tab.werte(ROT)
        assert nachher["links"] == pytest.approx(vorher["links"], abs=0.02)
        assert nachher["rechts"] == pytest.approx(vorher["rechts"], abs=0.02)
        assert nachher["n"] == pytest.approx(vorher["n"] * (breite / 320) ** 2, rel=0.15)
        assert tab.werte("document.getElementById('unterlagenbild').naturalWidth") == breite
        assert any("stand=" in w for w in seite.bilder())
        tab.werte("skizzeAblegen()")
        skizze = projekt.oeffne(mappe)["projekt"]["skizzen"][-1]
        assert skizze["ueber"] == name
        assert int.from_bytes((mappe / skizze["skizze"]).read_bytes()[16:20], "big") == breite


def test_eben_getauscht_wird_nicht_still_abgelegt(server_modul, mappe, tab):  # noqa: F811
    """Die Unterlage der Skizze ist das Bild, das zu sehen ist."""
    name = _namen(mappe)[1]
    _lege(mappe / name, 320, 200)
    with _Offen(server_modul, tab, mappe):
        _waehle(tab, name)
        tab.warte_auf("document.getElementById('tafel').width === 320")
        _zeichne(tab, .3, .6)
        (mappe / name).write_bytes(_mini_png(320, 200) + b"anders")
        tab.werte("skizzeAblegen()")
        assert "eben ausgetauscht" in tab.werte(STAND)
        assert not projekt.oeffne(mappe)["projekt"].get("skizzen")
        assert tab.werte(ROT)["n"]
        tab.werte("skizzeAblegen()")
        assert len(projekt.oeffne(mappe)["projekt"]["skizzen"]) == 1


def test_fehlt_das_bild_kurz_bleiben_die_striche(server_modul, mappe, tab):  # noqa: F811
    """Beim Kopieren ist die Datei einen Augenblick weg oder halb da."""
    name = _namen(mappe)[1]
    for n in _namen(mappe)[:2]:
        _lege(mappe / n, 320, 200)
    with _Offen(server_modul, tab, mappe):
        _waehle(tab, name)
        tab.warte_auf("document.getElementById('tafel').width === 320")
        _zeichne(tab, .3, .6)
        n = tab.werte(ROT)["n"]
        (mappe / name).unlink()
        for schritt in (NACHSEHEN, "laden()"):
            tab.werte(schritt)
            assert tab.werte("document.getElementById('unterlage').value") == name, schritt
            assert tab.werte(ROT)["n"] == n, schritt
            assert tab.werte("document.getElementById('unterlagenbild').naturalWidth") == 320
        (mappe / name).write_bytes(_mini_png(320, 200) + b"anders")
        tab.werte(NACHSEHEN)
        assert tab.werte(ROT)["n"] == n
        # Eine andere Unterlage nimmt die Striche weiterhin nicht mit.
        _waehle(tab, _namen(mappe)[0])
        assert tab.werte(ROT)["n"] == 0


def test_die_skizze_bleibt_in_der_mappe_in_der_sie_entstand(server_modul, mappe, tab, tmp_path):  # noqa: F811
    """«In die Mappe legen», und gleich darauf eine andere Mappe geöffnet, solange noch nachgesehen wird."""
    name = _namen(mappe)[1]
    _lege(mappe / name, 320, 200)
    andere = tmp_path / "andere"
    shutil.copytree(mappe, andere)
    p = projekt.oeffne(andere)["projekt"]
    for i, b in enumerate(p["bilder"]):
        shutil.copy(andere / b["bild"], andere / f"nur_dort_{i}.png")
        b["bild"] = f"nur_dort_{i}.png"
    projekt.speichere(p, andere)
    with _Offen(server_modul, tab, mappe) as seite:
        _waehle(tab, name)
        tab.warte_auf("document.getElementById('tafel').width === 320")
        _zeichne(tab, .3, .6)
        weiter, da = threading.Event(), threading.Event()

        def davor(weg):
            if weg.startswith("/api/warteschlange") and not da.is_set():
                da.set()
                weiter.wait(15)
        seite.davor = davor
        tab.werte("(window.fertig = false, skizzeAblegen().then(() => { window.fertig = true; }), 1)")
        assert da.wait(5)
        tab.werte(f"(document.getElementById('ordner').value = {json.dumps(str(andere))}, "
                  "document.getElementById('laden').click(), 1)")
        _verwerfen(tab)
        tab.warte_auf("[...document.getElementById('unterlage').options].some((o) => o.value === 'nur_dort_0.png')")
        weiter.set()
        tab.warte_auf("window.fertig")
    hier, dort = [projekt.oeffne(m)["projekt"].get("skizzen") or [] for m in (mappe, andere)]
    assert [s["ueber"] for s in hier] == [name] and not dort


def test_der_aufgesetzte_stift_waechst_mit(server_modul, mappe, tab):  # noqa: F811
    """Aufgesetzt, noch nicht gezogen, und dann wird das Bild durch ein viermal so breites ersetzt."""
    name = _namen(mappe)[1]
    _lege(mappe / name, 320, 200)
    with _Offen(server_modul, tab, mappe):
        _waehle(tab, name)
        tab.warte_auf("document.getElementById('tafel').width === 320")
        tab.werte("document.getElementById('tafel').scrollIntoView({block: 'center'})")

        def maus(art, x):
            r = tab.werte("(() => { const r = document.getElementById('tafel').getBoundingClientRect(); "
                          "return [r.left, r.top, r.width, r.height]; })()")
            tab.rufe("Input.dispatchMouseEvent", type=art, x=r[0] + x * r[2], y=r[1] + r[3] / 2, button="left",
                     buttons=0 if art == "mouseReleased" else 1, clickCount=0 if art == "mouseMoved" else 1)
        maus("mousePressed", .7)
        _lege(mappe / name, 1280, 800)
        tab.werte(NACHSEHEN)
        tab.warte_auf("document.getElementById('tafel').width === 1280")
        maus("mouseMoved", .72)
        maus("mouseReleased", .72)
        rot = tab.werte(ROT)
        assert rot["n"] and rot["links"] > 0.65, rot


def test_die_gewaehlte_unterlage_bleibt_auch_ohne_strich(server_modul, mappe, tab):  # noqa: F811
    namen = _namen(mappe)
    for n in namen:
        _lege(mappe / n, 320, 200)
    wahl = "document.getElementById('unterlage').value"
    with _Offen(server_modul, tab, mappe):
        ziel = next(n for n in namen if n != tab.werte(wahl))
        _waehle(tab, ziel)
        inhalt = (mappe / ziel).read_bytes()
        (mappe / ziel).unlink()
        tab.werte(NACHSEHEN)
        assert tab.werte(wahl) == ziel
        (mappe / ziel).write_bytes(inhalt)
        tab.werte(NACHSEHEN)
        assert tab.werte(wahl) == ziel
        # Beim Öffnen gilt die Regel von bisher: Was fehlt, steht nicht zur Wahl.
        (mappe / ziel).unlink()
        tab.werte("laden()")
        assert tab.werte(wahl) != ziel


def test_vor_dem_bericht_zeigt_die_seite_den_stand_von_jetzt(server_modul, mappe, tab):  # noqa: F811
    with _Offen(server_modul, tab, mappe) as seite:
        _lege(mappe / _namen(mappe)[1], NEU)
        tab.werte("berichtLaden()")
        assert _breite(tab) == NEU
        assert seite.wege[-1].startswith("/api/bericht")


def test_die_skizze_in_der_schlange_wird_getauscht(server_modul, mappe, tab):  # noqa: F811
    _lege(mappe / "skizze_001.png", 80, 60)
    p = projekt.oeffne(mappe)["projekt"]
    projekt.vermerke_skizze(p, skizze="skizze_001.png", ueber=None, bemerkung="heller")
    projekt.speichere(p, mappe)
    with _Offen(server_modul, tab, mappe):
        feld = "document.querySelector('#schlange .anweisung')"
        tab.werte(feld + ".value = 'halb getippt'")
        _lege(mappe / "skizze_001.png", 90, 60)
        tab.werte(NACHSEHEN)
        tab.warte_auf("document.querySelector('#schlange .marke').naturalWidth === 90")
        assert tab.werte(feld + ".value") == "halb getippt"


# ------------------------------------------------------------------ Satz 4: sonst bewegt sich nichts

def test_unveraenderte_bilder_bleiben_und_nichts_springt(server_modul, mappe, tab):  # noqa: F811
    with _Offen(server_modul, tab, mappe) as seite:
        tab.werte("window.__bilder = [...document.images]; window.__karten = [...document.querySelectorAll('.bild')]")
        for _ in range(3):
            tab.werte(NACHSEHEN)
        assert seite.bilder() == [] and len(seite.wege) == 3, seite.wege
        # Ein begonnener Name an der getauschten Karte, die Seite irgendwo in der Mitte.
        karte = "document.querySelectorAll('#bilder > .bild')[1]"
        tab.werte(karte + ".querySelector('.benennen button').click()")
        tab.werte("document.activeElement.value = 'Abend'; window.scrollBy(0, 40)")
        lage = tab.werte("document.activeElement.getBoundingClientRect().top")
        (mappe / _namen(mappe)[1]).write_bytes(_mini_png(ALT, tab.werte(BILD % 0 + ".naturalHeight")) + b"neu")
        tab.werte(NACHSEHEN)
        assert "BILD GEÄNDERT" in tab.werte(KARTE % 1)
        assert len(seite.bilder()) == 1 and _namen(mappe)[1] in seite.bilder()[0], seite.bilder()
        assert tab.werte("document.activeElement.value") == "Abend"
        assert tab.werte("document.activeElement.getBoundingClientRect().top") == pytest.approx(lage, abs=2)
        geblieben = tab.werte("window.__karten.map((k) => k.isConnected)")
        assert geblieben == [True, False, True]
        # Auch wenn die Seite alles neu zeichnet, holt sie kein Bild ein zweites Mal.
        seite.wege.clear()
        tab.werte("laden()")
        tab.werte("[...document.images].forEach((i) => { i.loading = 'eager'; })")
        tab.warte_auf("[...document.images].every((i) => i.complete)")
        assert seite.bilder() == []


@pytest.mark.parametrize("browser_haelt", [True, False])
def test_ein_hoeheres_bild_weiter_oben_schiebt_nichts_weg(server_modul, mappe, tab, browser_haelt):  # noqa: F811
    with _Offen(server_modul, tab, mappe):
        if not browser_haelt:                       # wie Safari
            tab.werte("document.documentElement.style.overflowAnchor = 'none'; "
                      "CSS.supports = () => false")
        ziel = "document.querySelectorAll('#bilder > .bild')[2]"
        tab.werte(ziel + ".scrollIntoView()")
        # Erst wenn nichts mehr nachkommt (die Seite holt einzelne Teile nach).
        lage = f"JSON.stringify([window.scrollY, document.body.scrollHeight, {ziel}.getBoundingClientRect().top])"
        tab.warte_auf(f"(() => {{ const l = {lage}, r = window.__lage; "
                      "if (!r || r[0] !== l) window.__lage = [l, Date.now()]; "
                      "return !!r && r[0] === l && Date.now() - r[1] > 600; })()")
        oben = tab.werte(ziel + ".getBoundingClientRect().top")
        hoehe = "document.querySelectorAll('#bilder > .bild')[1].getBoundingClientRect().height"
        vorher = tab.werte(hoehe)
        # Die Höhe der gerechneten Bilder hängt davon ab, wie viele Proben davor schon rechneten: höchstens 64 auf 239.
        _lege(mappe / _namen(mappe)[1], 300, 1500)
        tab.werte(NACHSEHEN)
        tab.werte("new Promise((f) => requestAnimationFrame(() => requestAnimationFrame(f)))")
        assert _breite(tab) == 300
        assert tab.werte(hoehe) > vorher + 100, "das neue Bild ist höher"
        assert tab.werte(ziel + ".getBoundingClientRect().top") == pytest.approx(oben, abs=2)


def test_nachsehen_stellt_keine_mappe_um(server_modul, mappe, tab):  # noqa: F811
    """Nur Öffnen stellt die zuletzt geöffnete Mappe um (Entscheid 85 B), auch nach einem Austausch."""
    with _Offen(server_modul, tab, mappe) as seite:
        klasse = seite.flaeche.server.RequestHandlerClass
        klasse.zuletzt_geoeffnet = "eine andere"
        _lege(mappe / _namen(mappe)[1], NEU)
        tab.werte(NACHSEHEN)
        assert _breite(tab) == NEU and klasse.zuletzt_geoeffnet == "eine andere"


# ------------------------------------------------------------------ die Knotenansicht

def test_die_knotenansicht_zeigt_die_neue_skizze(server_modul, mappe, tab):  # noqa: F811
    """Der Knoten «Skizze vom iPad» fragt, wenn das Fenster wieder nach vorne kommt. Auch der
    Bildvergleich dahinter zeigt dann die neue; die andere Skizze wird nicht noch einmal geholt."""
    p = projekt.oeffne(mappe)["projekt"]
    for nummer in (1, 2):
        _lege(mappe / f"skizze_00{nummer}.png", 400 + nummer)
        projekt.vermerke_skizze(p, skizze=f"skizze_00{nummer}.png", ueber=None, bemerkung="heller")
    projekt.speichere(p, mappe)
    knotenweg.schreibe_graph(mappe, [{
        "id": "visgraph_1", "kind": "visgraph", "name": "Bilder",
        "edges": [{"id": f"e{n}", "from": f"n{n}", "fromPort": "bild", "to": "v", "toPort": f"bild{n}"}
                  for n in (1, 2)],
        "nodes": [{"id": "v", "typ": "vergleich", "x": 500, "y": 0, "params": {}}] + [{"id": f"n{n}", "typ": "skizzeIpad", "x": 0, "y": 300 * n,
                   "params": {"skizze": f"skizze_00{n}.png"}} for n in (1, 2)]}])
    # Die zwei Knoten und die zwei Bilder im Vergleich, nach Breite geordnet.
    breiten = "[...document.querySelectorAll('img')].map((i) => i.naturalWidth).sort()"
    with _Offen(server_modul, tab, mappe) as seite:
        tab.gehe(seite.adresse + "knoten/")
        tab.warte_auf(f"JSON.stringify({breiten}) === '[401,401,402,402]'", frist=30)
        time.sleep(0.5)
        seite.wege.clear()
        _lege(mappe / "skizze_001.png", NEU)
        tab.werte("window.dispatchEvent(new Event('focus'))")
        tab.warte_auf(f"JSON.stringify({breiten}) === '[{NEU},{NEU},402,402]'")
        time.sleep(0.3)
        geholt = [w for w in seite.wege if w.startswith("/knoten/skizze")]
        assert geholt and all("skizze_001" in w for w in geholt), geholt
