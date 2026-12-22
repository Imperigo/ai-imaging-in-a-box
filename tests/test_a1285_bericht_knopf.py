"""A1285 «Bericht herunterladen» — ein Knopf im Abschnitt «Bilder» lädt den Prüfbericht als PDF.

Der Bericht selbst (Inhalt, Seiten, Marken) gehört A1210 und wird dort geprüft; hier geht es
um den Weg von der Seite bis zur Datei: der Knopf, ``GET /api/bericht`` und der Dateiname. Die
Datei muss byte-gleich mit ``bericht_pdf.baue`` sein, und die Mappe bleibt, wie sie war.

Dazu zwei Zusätze aus der Prüfung von A1288 (Sätze 9 und 10): Keine fremde Seite setzt die
Visbox in einen Rahmen, und ein iPad auf dem direkten Weg liest wieder den Satz zum Koppeln.

Gefahren in Chromium ohne Kopf gegen den echten ``server.py`` auf 127.0.0.1, mit synthetischen
Mappen (Regel 3) und dem DevTools-Teil aus A0851, ohne neue Abhängigkeit (E8). Ohne Chromium
überspringen nur die Browser-Proben; die Proben am Weg selbst laufen immer.
"""
from __future__ import annotations

import base64
import hashlib
import http.client
import json
import re
import threading
import time
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from aiimaging import bericht_pdf, geraetebuch, projekt
from test_a0851_klick_zum_bild import (_Flaeche, _mappe_mit, _Offen, browser,  # noqa: F401
                                       server_modul)

KENNWORT = "nur-fuer-diese-probe"
KNOPF = "#berichtladen"
SATZ = "document.getElementById('berichtsatz').textContent"
GESPERRT = f"document.querySelector('{KNOPF}').disabled"
FOKUS = f"document.activeElement === document.querySelector('{KNOPF}')"


# ================================================================================ Handgriffe

def _mappe(ort: Path, name: str = "Atelier", bilder: int = 3) -> Path:
    """Eine synthetische Mappe, deren Ordner so heisst, wie die Probe es braucht."""
    ort.mkdir(parents=True, exist_ok=True)
    return _mappe_mit(ort, bilder).rename(ort / name)


def _soll(mappe: Path) -> bytes:
    return bericht_pdf.baue(projekt.oeffne(mappe)["projekt"], mappe)


def _abdruck(mappe: Path) -> dict:
    return {str(p.relative_to(mappe)): hashlib.sha256(p.read_bytes()).hexdigest()
            if p.is_file() else "ordner" for p in sorted(mappe.rglob("*"))}


def _frage(adresse: str, weg: str, methode: str = "GET", **koepfe):
    """Status, alle Kopfzeilen als Paare, Rumpf."""
    leitung = http.client.HTTPConnection(urllib.parse.urlparse(adresse).netloc, timeout=20)
    try:
        leitung.request(methode, weg, headers=koepfe)
        antwort = leitung.getresponse()
        return antwort.status, antwort.getheaders(), antwort.read()
    finally:
        leitung.close()


def _weg(mappe) -> str:
    return "/api/bericht?ordner=" + urllib.parse.quote(str(mappe), safe="")


def _dateiname(koepfe) -> str:
    """Der Name aus der einen Kopfzeile, wie ihn ein Browser liest (RFC 6266)."""
    zeilen = [w for k, w in koepfe if k.lower() == "content-disposition"]
    assert len(zeilen) == 1, koepfe
    treffer = re.fullmatch(r"attachment; filename=\"([ -!#-\[\]-~]+)\"; filename\*=UTF-8''"
                           r"([A-Za-z0-9._~%-]+)", zeilen[0])
    assert treffer, zeilen[0]
    return urllib.parse.unquote(treffer[2], errors="strict")


class _Ablage:
    """Wohin Chromium in dieser Probe herunterlädt."""

    def __init__(self, tab, ort: Path):
        self.ort = ort
        ort.mkdir()
        tab.rufe("Browser.setDownloadBehavior", behavior="allow", downloadPath=str(ort))

    def namen(self) -> list[str]:
        return sorted(p.name for p in self.ort.iterdir())

    def warte(self, anzahl: int = 1, frist: float = 15.0) -> list[Path]:
        ende = time.monotonic() + frist
        while time.monotonic() < ende:
            da = sorted(self.ort.iterdir())
            # Chromium schreibt zuerst unter einem Zwischennamen.
            if len(da) >= anzahl and all(p.suffix == ".pdf" and p.stat().st_size for p in da):
                return da
            time.sleep(0.05)
        raise AssertionError(f"keine Datei geladen: {self.namen()}")


def _klicke(tab) -> None:
    tab.werte(f"document.querySelector('{KNOPF}').scrollIntoView({{block: 'center'}})")
    tab.klicke(KNOPF)


def _kein_pfad(text: str, mappe: Path) -> None:
    assert str(mappe) not in text and str(mappe.parent) not in text, text
    assert not re.search(r"(?:[A-Za-z]:\\|(?:^|[\s«\"'])~?/\w)", text), text


@pytest.fixture
def gehalten(server_modul, monkeypatch):  # noqa: F811
    """Der Bau des Berichts wartet, bis die Probe ihn freigibt; ``rufe`` zählt die Bauten."""
    class Halt:
        begonnen, frei, rufe = threading.Event(), threading.Event(), []

    halt, echt = Halt(), bericht_pdf.baue

    def baue(*angaben):
        halt.rufe.append(angaben)
        halt.begonnen.set()
        assert halt.frei.wait(20), "die Probe hat den Bau nicht freigegeben"
        return echt(*angaben)

    monkeypatch.setattr(bericht_pdf, "baue", baue)
    yield halt
    halt.frei.set()


# ================================================================= Satz 1: Klick lädt den Bericht

def test_ein_klick_laedt_den_bericht_der_offenen_mappe(browser, server_modul, tmp_path):  # noqa: F811
    mappe = _mappe(tmp_path)
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse) as tab:
        ablage = _Ablage(tab, tmp_path / "geladen")
        assert tab.werte(f"document.querySelector('{KNOPF}').textContent") == "Bericht herunterladen"
        assert tab.werte(f"document.querySelector('{KNOPF}').closest('section')"
                         ".querySelector('h2').textContent") == "Bilder"
        _klicke(tab)
        datei, = ablage.warte()
        assert datei.name == "Pruefbericht Atelier.pdf"
        roh = datei.read_bytes()
        assert roh.startswith(b"%PDF-")
        assert roh == _soll(mappe)
        assert roh.count(b"/Subtype /Image") == 3
        tab.warte_auf(SATZ + ".includes('Pruefbericht Atelier.pdf')", frist=5)


# ================================================== Satz 2: die offene Mappe, und ihr Name

def test_steht_oben_eine_andere_mappe_kommt_der_bericht_der_offenen(
        browser, server_modul, tmp_path):  # noqa: F811
    offen, andere = _mappe(tmp_path / "a", "Offen"), _mappe(tmp_path / "b", "Getippt", bilder=1)
    assert _soll(offen) != _soll(andere)
    with _Flaeche(server_modul, offen) as adresse, _Offen(browser, adresse) as tab:
        ablage = _Ablage(tab, tmp_path / "geladen")
        tab.werte(f"""(() => {{ const f = document.getElementById('ordner');
            f.value = {json.dumps(str(andere))};
            f.dispatchEvent(new Event('input', {{bubbles: true}})); }})()""")
        _klicke(tab)
        datei, = ablage.warte()
        assert datei.name == "Pruefbericht Offen.pdf"
        assert datei.read_bytes() == _soll(offen)


def test_umlaut_leerzeichen_und_anfuehrungszeichen_im_browser(
        browser, server_modul, tmp_path):  # noqa: F811
    mappe = _mappe(tmp_path, 'Haus "Süd" am Hang', bilder=1)
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse) as tab:
        ablage = _Ablage(tab, tmp_path / "geladen")
        _klicke(tab)
        datei, = ablage.warte()
        assert datei.name == "Pruefbericht Haus _Süd_ am Hang.pdf"
        assert datei.read_bytes() == _soll(mappe)


@pytest.mark.parametrize("name, erwartet", [
    ("Atelier", "Atelier"),
    ('Haus "Süd" am Hang', "Haus _Süd_ am Hang"),
    ("Zeile\r\nX-Boese: ja", "Zeile__X-Boese_ ja"),
    ("a;b=c'd%0d%0a\\e", "a;b=c'd%0d%0a_e"),
    ("Gebäude 棟", "Gebäude 棟"),
    ("fdp.\u202egnp", "fdp._gnp"),              # Schreibrichtung umgedreht: täuscht eine Endung vor
    ("ü" * 120, "ü" * 100),                     # sonst sprengt «Pruefbericht ….pdf» 255 Bytes
], ids=["schlicht", "anfuehrung", "zeilenumbruch", "kodiert", "schriftzeichen", "umgedreht", "lang"])
def test_der_dateiname_ist_gueltig_und_es_kommt_keine_kopfzeile_dazu(
        server_modul, tmp_path, name, erwartet):  # noqa: F811
    schlicht = _mappe(tmp_path / "schlicht", bilder=1)
    mappe = _mappe(tmp_path / "eigen", name, bilder=1)
    with _Flaeche(server_modul, schlicht) as adresse:
        _, vergleich, _ = _frage(adresse, _weg(schlicht))
        status, koepfe, rumpf = _frage(adresse, _weg(mappe))
    assert status == 200 and rumpf == _soll(mappe)
    assert dict(koepfe)["Content-Type"] == "application/pdf"
    assert dict(koepfe)["Cache-Control"] == "no-store"
    assert [k for k, _ in koepfe] == [k for k, _ in vergleich], "eine Kopfzeile kam dazu"
    datei = _dateiname(koepfe)
    assert datei == f"Pruefbericht {erwartet}.pdf"
    assert len(datei.encode("utf-8")) <= 255


# ================================================================ Satz 3: gesperrt, und warum

def test_ohne_mappe_ist_der_knopf_gesperrt_und_sagt_warum(browser, server_modul):  # noqa: F811
    server = server_modul.baue_server(anschluss=0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    tab, kennung = browser.neuer_tab()
    try:
        tab.fenster(1024, 640)
        tab.gehe(f"http://127.0.0.1:{server.server_address[1]}/")
        tab.warte_auf("document.readyState === 'complete' && !!document.getElementById('leerstart')"
                      " && document.getElementById('stand').textContent === ''")
        assert tab.werte(GESPERRT)
        assert "Mappe" in tab.werte(SATZ)
        _beschrieben(tab)
    finally:
        browser.schliesse_tab(tab, kennung)
        server.shutdown()
        server.server_close()


def test_ohne_bilder_ist_der_knopf_gesperrt_und_sagt_warum(
        browser, server_modul, tmp_path):  # noqa: F811
    with _Flaeche(server_modul, _mappe(tmp_path, bilder=0)) as adresse, \
            _Offen(browser, adresse) as tab:
        assert tab.werte(GESPERRT)
        assert "Bild" in tab.werte(SATZ)
        _beschrieben(tab)


def _beschrieben(tab) -> None:
    """Der Grund steht sichtbar neben dem Knopf und gehört für den Screenreader zu ihm."""
    assert tab.werte(f"document.querySelector('{KNOPF}').getAttribute('aria-describedby')") \
        == "berichtsatz"
    lage = tab.werte(f"""(() => {{ const k = document.querySelector('{KNOPF}').getBoundingClientRect(),
        s = document.getElementById('berichtsatz').getBoundingClientRect();
        return {{breit: s.width, neben: s.left >= k.right, mitte: k.top + k.height / 2,
                 oben: s.top, unten: s.bottom}}; }})()""")
    assert lage["breit"] > 20 and lage["neben"], lage
    assert lage["oben"] <= lage["mitte"] <= lage["unten"], lage


def test_frei_erreicht_ihn_tab_und_enter_loest_aus(browser, server_modul, tmp_path):  # noqa: F811
    mappe = _mappe(tmp_path)
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse) as tab:
        ablage = _Ablage(tab, tmp_path / "geladen")
        assert not tab.werte(GESPERRT)
        for _ in range(80):
            if tab.werte(FOKUS):
                break
            tab.taste_tab()
        assert tab.werte(FOKUS), "der Knopf ist mit Tab nicht erreichbar"
        tab.taste_enter()
        datei, = ablage.warte()
        assert datei.read_bytes() == _soll(mappe)
        assert tab.werte(FOKUS), "nach dem Laden steht der Fokus noch auf dem Knopf"


# =========================================================== Satz 4: gescheitert, mit einem Satz

def test_ist_die_mappe_weg_steht_ein_satz_da_und_keine_datei(
        browser, server_modul, tmp_path):  # noqa: F811
    mappe = _mappe(tmp_path)
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse) as tab:
        ablage = _Ablage(tab, tmp_path / "geladen")
        weg = mappe.rename(tmp_path / "woanders")
        _klicke(tab)
        tab.warte_auf(SATZ + ".startsWith('Kein Bericht')", frist=5)
        satz = tab.werte(SATZ)
        _kein_pfad(satz, mappe)
        time.sleep(0.5)
        assert ablage.namen() == []
        # Ist die Mappe wieder da, geht es ohne Neuladen der Seite.
        weg.rename(mappe)
        _klicke(tab)
        assert ablage.warte()[0].read_bytes() == _soll(mappe)


def test_antwortet_der_dienst_nicht_steht_ein_satz_da(browser, server_modul, tmp_path):  # noqa: F811
    mappe = _mappe(tmp_path)
    flaeche = _Flaeche(server_modul, mappe)
    with flaeche as adresse, _Offen(browser, adresse) as tab:
        ablage = _Ablage(tab, tmp_path / "geladen")
        tab.werte("window.fetch = () => Promise.reject(new TypeError('Failed to fetch'))")
        _klicke(tab)
        tab.warte_auf(SATZ + ".startsWith('Kein Bericht')", frist=5)
        assert "Failed" not in tab.werte(SATZ)
        assert ablage.namen() == []


@pytest.mark.parametrize("fall, status", [
    ("weg", 404), ("kein Projekt", 404), ("kaputt", 404), ("fremdes Schema", 404),
    ("Ordner statt Datei", 404), ("Bau scheitert", 500)])
def test_keine_antwort_nennt_einen_plattenpfad(
        server_modul, tmp_path, monkeypatch, fall, status):  # noqa: F811
    start, mappe = _mappe(tmp_path / "start", bilder=1), _mappe(tmp_path / "m", bilder=1)
    datei = mappe / projekt.PROJEKTDATEI
    if fall == "weg":
        mappe.rename(tmp_path / "woanders")
    elif fall == "kein Projekt":
        datei.unlink()
    elif fall == "kaputt":
        datei.write_text("{", encoding="utf-8")
    elif fall == "fremdes Schema":
        datei.write_text(json.dumps({"schema": str(mappe)}), encoding="utf-8")
    elif fall == "Ordner statt Datei":
        datei.unlink()
        datei.mkdir()
    else:
        def baue(*_):
            raise PermissionError(13, "Permission denied", str(mappe / "bild.png"))
        monkeypatch.setattr(bericht_pdf, "baue", baue)
    with _Flaeche(server_modul, start) as adresse:
        antwort, koepfe, rumpf = _frage(adresse, _weg(mappe))
    assert antwort == status, rumpf
    satz = json.loads(rumpf)["fehler"]
    assert satz.endswith("."), satz
    _kein_pfad(satz, mappe)
    assert "Content-Disposition" not in dict(koepfe)


def test_ein_unlesbares_bild_verhindert_den_bericht_nicht(
        browser, server_modul, tmp_path):  # noqa: F811
    mappe = _mappe(tmp_path)
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse) as tab:
        erstes = projekt.oeffne(mappe)["projekt"]["bilder"][0]["bild"]
        (mappe / erstes).write_bytes(b"kein Bild")
        ablage = _Ablage(tab, tmp_path / "geladen")
        _klicke(tab)
        roh = ablage.warte()[0].read_bytes()
    assert roh == _soll(mappe)
    assert roh.count(b"/Subtype /Image") == 2


# ============================================ Satz 5: nichts geschrieben, Anmeldung, nebenher

def test_der_download_aendert_die_mappe_nicht(browser, server_modul, tmp_path):  # noqa: F811
    mappe = _mappe(tmp_path)
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse) as tab:
        ablage = _Ablage(tab, tmp_path / "geladen")
        vorher = _abdruck(mappe)
        assert len(vorher) > 3
        _klicke(tab)
        ablage.warte()
        assert _abdruck(mappe) == vorher


def test_der_weg_verschiebt_die_zuletzt_geoeffnete_mappe_nicht(
        server_modul, tmp_path):  # noqa: F811
    offen, andere = _mappe(tmp_path / "a", "Offen", 1), _mappe(tmp_path / "b", "Andere", 1)
    with _Flaeche(server_modul, offen) as adresse:
        assert _frage(adresse, _weg(andere))[0] == 200
        _, _, rumpf = _frage(adresse, "/api/projekt")
        assert json.loads(rumpf)["ordner"] == str(offen)
        # Ohne Angabe gilt wie bei der Warteschlange die Mappe vom Start.
        assert _frage(adresse, "/api/bericht")[2] == _soll(offen)


def test_ohne_anmeldung_401_und_mit_anmeldung_der_bericht(server_modul, tmp_path):  # noqa: F811
    mappe = _mappe(tmp_path, bilder=1)
    server = server_modul.baue_server(ordner=str(mappe), anschluss=0, kennwort=KENNWORT)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    adresse = f"http://127.0.0.1:{server.server_address[1]}/"
    ausweis = "Basic " + base64.b64encode(f"visbox:{KENNWORT}".encode()).decode()
    try:
        status, koepfe, rumpf = _frage(adresse, _weg(mappe))
        assert status == 401
        assert b"%PDF" not in rumpf and "Content-Disposition" not in dict(koepfe)
        _kein_pfad(rumpf.decode("utf-8"), mappe)
        status, _, rumpf = _frage(adresse, _weg(mappe), Authorization=ausweis)
        assert status == 200 and rumpf == _soll(mappe)
    finally:
        server.shutdown()
        server.server_close()


def test_ohne_kennwort_gilt_die_host_regel_auch_hier(server_modul, tmp_path):  # noqa: F811
    """A1288: Unter einem umgebogenen Namen liest eine fremde Seite auch keinen Bericht."""
    mappe = _mappe(tmp_path, bilder=1)
    with _Flaeche(server_modul, mappe) as adresse:
        status, _, rumpf = _frage(adresse, _weg(mappe), Host="fremd.beispiel")
    assert status == 403 and b"%PDF" not in rumpf


def test_waehrend_ein_bericht_entsteht_antwortet_der_fortschritt(
        server_modul, tmp_path, gehalten):  # noqa: F811
    mappe = _mappe(tmp_path, bilder=1)
    antwort = {}
    with _Flaeche(server_modul, mappe) as adresse:
        faden = threading.Thread(target=lambda: antwort.update(bericht=_frage(adresse, _weg(mappe))))
        faden.start()
        assert gehalten.begonnen.wait(10)
        for weg in ("/api/fortschritt", "/api/projekt"):
            assert _frage(adresse, weg)[0] == 200
        assert faden.is_alive(), "der Bericht war schon fertig, die Probe misst nichts"
        gehalten.frei.set()
        faden.join(20)
    assert antwort["bericht"][0] == 200 and antwort["bericht"][2] == _soll(mappe)


def test_ein_zweiter_klick_waehrend_des_baus_bestellt_keinen_zweiten(
        browser, server_modul, tmp_path, gehalten):  # noqa: F811
    mappe = _mappe(tmp_path, bilder=1)
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse) as tab:
        ablage = _Ablage(tab, tmp_path / "geladen")
        _klicke(tab)
        assert gehalten.begonnen.wait(10)
        assert "entsteht" in tab.werte(SATZ), "der Stand steht neben dem Knopf"
        _klicke(tab)
        gehalten.frei.set()
        ablage.warte()
        # Erst jetzt zählen: Eine gleiche zweite Anfrage hält Chromium zurück, bis die erste da ist.
        time.sleep(1)
        assert len(gehalten.rufe) == 1
        assert ablage.namen() == ["Pruefbericht Atelier.pdf"]


def test_wechselt_die_mappe_waehrend_des_baus_gehoert_der_satz_zur_neuen(
        browser, server_modul, tmp_path, gehalten):  # noqa: F811
    """Der bestellte Bericht kommt trotzdem, unter seinem Namen; die neue Mappe ist bedienbar."""
    erste, zweite = _mappe(tmp_path / "a", "Erste", 1), _mappe(tmp_path / "b", "Zweite", 2)
    with _Flaeche(server_modul, erste) as adresse, _Offen(browser, adresse) as tab:
        ablage = _Ablage(tab, tmp_path / "geladen")
        _klicke(tab)
        assert gehalten.begonnen.wait(10)
        tab.werte(f"laden({json.dumps(str(zweite))})")
        tab.warte_auf("offeneMappe === " + json.dumps(str(zweite)))
        assert tab.werte(SATZ) == ""
        gehalten.frei.set()
        assert ablage.warte()[0].read_bytes() == _soll(erste)
        assert tab.werte(SATZ) == "", "der Satz der ersten Mappe steht bei der zweiten"
        _klicke(tab)
        assert [p.name for p in ablage.warte(2)] == ["Pruefbericht Erste.pdf",
                                                     "Pruefbericht Zweite.pdf"]


# =========================================================== Satz 9: kein Rahmen um die Visbox

IPAD = {"X-Geraet": "ipad"}


def _rahmenschutz(koepfe) -> tuple:
    return tuple([w for k, w in koepfe if k.lower() == name]
                 for name in ("x-frame-options", "content-security-policy"))


@pytest.mark.parametrize("methode, weg, koepfe, status", [
    ("GET", "/", {}, 200),
    ("GET", "/api/projekt", {}, 200),
    ("GET", "/api/hallo", {}, 200),
    ("GET", "/api/bericht", {}, 200),
    ("GET", "/bild?name={bild}", {}, 200),
    ("GET", "/knoten", {}, 301),
    ("GET", "/knoten/", {}, 200),
    ("GET", "/koppeln", {}, 404),
    ("GET", "/gibt-es-nicht", {}, 404),
    ("GET", "/", {"Host": "fremd.beispiel"}, 403),
    ("GET", "/", IPAD, 410),
    ("POST", "/api/abbrechen", {"Origin": "http://fremd.beispiel"}, 403),
    ("PUT", "/", {}, 501),
], ids=lambda w: str(w) if isinstance(w, (str, int)) else "")
def test_jede_antwort_verbietet_den_fremden_rahmen(
        server_modul, tmp_path, methode, weg, koepfe, status):  # noqa: F811
    mappe = _mappe(tmp_path, bilder=1)
    bild = projekt.oeffne(mappe)["projekt"]["bilder"][0]["bild"]
    weg = weg.format(bild=urllib.parse.quote(bild, safe=""))
    with _Flaeche(server_modul, mappe) as adresse:
        ist, zeilen, _ = _frage(adresse, weg, methode, **koepfe)
    assert ist == status
    assert _rahmenschutz(zeilen) == (["SAMEORIGIN"], ["frame-ancestors 'self'"])


def test_auch_das_anmeldefenster_steht_in_keinem_fremden_rahmen(server_modul):  # noqa: F811
    server = server_modul.baue_server(anschluss=0, kennwort=KENNWORT)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        status, zeilen, _ = _frage(f"http://127.0.0.1:{server.server_address[1]}/", "/")
    finally:
        server.shutdown()
        server.server_close()
    assert status == 401
    assert _rahmenschutz(zeilen) == (["SAMEORIGIN"], ["frame-ancestors 'self'"])


def _rahmen(tab) -> list[str]:
    """Die Adressen der geladenen Rahmen, wie Chromium sie nennt."""
    baum = tab.rufe("Page.getFrameTree")["frameTree"]
    return [k["frame"]["url"] for k in baum.get("childFrames", [])]


def _gesperrte_rahmen(browser, tab) -> list[tuple]:  # noqa: F811
    """Einen gesperrten Rahmen führt Chromium als eigenes Ziel, unter der verlangten Adresse.
    Darum hier aus dem Rahmen selbst: was wirklich darin steht."""
    with urllib.request.urlopen(f"http://127.0.0.1:{browser.anschluss}/json/list", timeout=10) as a:
        ziele = [z for z in json.loads(a.read()) if z["type"] == "iframe"]
    funde = []
    for ziel in ziele:
        innen = type(tab)(type(tab.draht)(ziel["webSocketDebuggerUrl"]))
        try:
            funde.append((ziel["url"], innen.werte("location.href"),
                          innen.werte("document.querySelectorAll('button, canvas').length")))
        finally:
            innen.draht.schliesse()
    return sorted(funde)


def test_eine_seite_von_einem_anderen_anschluss_bekommt_einen_leeren_rahmen(
        browser, server_modul, tmp_path):  # noqa: F811
    mappe = _mappe(tmp_path, bilder=1)
    with _Flaeche(server_modul, mappe) as adresse:
        class Fremd(BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.end_headers()
                if self.path == "/":
                    self.wfile.write(
                        "<!doctype html><title>lädt</title><body onload=\"document.title='da'\">"
                        f"<iframe src='{adresse}'></iframe><iframe src='{adresse}knoten/'></iframe>"
                        "<iframe src='/eigene'></iframe>".encode())

            def log_message(self, *_):
                pass

        fremd = ThreadingHTTPServer(("127.0.0.1", 0), Fremd)
        threading.Thread(target=fremd.serve_forever, daemon=True).start()
        ursprung = f"http://127.0.0.1:{fremd.server_address[1]}"
        tab, kennung = browser.neuer_tab()
        try:
            tab.fenster(1024, 640)
            tab.gehe(ursprung + "/")
            tab.warte_auf("document.title === 'da'")
            # Der dritte Rahmen zeigt, dass die Probe einen geladenen Rahmen auch sähe.
            assert _rahmen(tab) == [ursprung + "/eigene"]
            leer = "chrome-error://chromewebdata/"
            assert _gesperrte_rahmen(browser, tab) == [(adresse, leer, 0),
                                                       (adresse + "knoten/", leer, 0)]
        finally:
            browser.schliesse_tab(tab, kennung)
            fremd.shutdown()
            fremd.server_close()


def test_die_visbox_kann_eine_eigene_seite_einbetten(browser, server_modul, tmp_path):  # noqa: F811
    mappe = _mappe(tmp_path, bilder=1)
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse) as tab:
        tab.werte("""(() => { const r = document.createElement('iframe');
            r.id = 'eigen'; r.src = '/'; document.body.append(r); })()""")
        tab.warte_auf("!!document.getElementById('eigen').contentDocument"
                      f"?.querySelector('{KNOPF}')")
        assert _rahmen(tab) == [adresse]


# ============================================================ Satz 10: das iPad auf direktem Weg

UEBER_TAILSCALE = {"Host": "rechner.beispiel-netz.ts.net", "X-Forwarded-For": "192.0.2.7"}


@pytest.mark.parametrize("methode, weg", [
    ("GET", "/api/projekt"), ("GET", "/api/heim"), ("POST", "/api/rechne"),
    ("POST", "/api/kopplung")])
@pytest.mark.parametrize("koepfe", [UEBER_TAILSCALE, {"Host": "192.0.2.10:8731"}],
                         ids=["Tailscale", "Adresse"])
def test_ein_ipad_auf_direktem_weg_liest_den_satz_zum_koppeln(
        server_modul, tmp_path, methode, weg, koepfe):  # noqa: F811
    with _Flaeche(server_modul, _mappe(tmp_path, bilder=1)) as adresse:
        status, _, rumpf = _frage(adresse, weg, methode, **IPAD, **koepfe)
    assert status == 410
    assert json.loads(rumpf) == {"fehler": geraetebuch.SATZ_DIREKT_BEENDET}


def test_die_ausnahme_fuer_das_ipad_oeffnet_nichts(server_modul, tmp_path):  # noqa: F811
    """Ueber den Mac oder ohne Gerätekopf gilt die Host-Regel weiter, und eine fremde Seite
    bekommt auch mit dem Gerätekopf ihren eigenen Satz."""
    with _Flaeche(server_modul, _mappe(tmp_path, bilder=1)) as adresse:
        for koepfe in ({}, {**IPAD, "X-Geraet-Weg": "mac"}, {"X-Geraet": "mac"}):
            status, _, rumpf = _frage(adresse, "/api/projekt", **koepfe, **UEBER_TAILSCALE)
            assert status == 403 and "Weiterleitung" in json.loads(rumpf)["fehler"], koepfe
        status, _, rumpf = _frage(adresse, "/api/rechne", "POST", **IPAD,
                                  Origin="http://fremd.beispiel")
        assert status == 403 and "anderen Webseite" in json.loads(rumpf)["fehler"]
        assert _frage(adresse, "/api/hallo", **IPAD, **UEBER_TAILSCALE)[0] == 200
