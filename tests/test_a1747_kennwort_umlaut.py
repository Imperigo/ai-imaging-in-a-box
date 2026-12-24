"""Ein Kennwort mit Umlaut lässt hinein, und ein falsches bekommt eine Antwort statt einer abgerissenen Leitung (A1747)."""
from __future__ import annotations

import base64
import http.client
import json
import threading
import unicodedata

import pytest

from aiimaging import start as befehl_visbox
from test_a0851_klick_zum_bild import browser, server_modul  # noqa: F401
from test_a1627_alte_seite import _Mensch
from test_a1642_schwaches_kennwort import _Start

UMLAUT = "schöne-häuser-am-see"
#: In der Schreibform mancher Mac-Dateien: Buchstabe und Punkte sind zwei Zeichen.
ZERLEGT = unicodedata.normalize("NFD", UMLAUT)
EINFACH = "ein-langer-satz-zum-merken"


def _antwort(anschluss, roh: bytes, weg="/api/fortschritt") -> int:
    leitung = http.client.HTTPConnection("127.0.0.1", anschluss, timeout=10)
    try:
        leitung.request("GET", weg, headers={"Authorization": "Basic " + base64.b64encode(roh).decode()})
        return leitung.getresponse().status
    finally:
        leitung.close()


@pytest.fixture
def heim(server_modul):  # noqa: F811
    offen = []

    def los(kennwort):
        server = server_modul.baue_server(anschluss=0, kennwort=kennwort)
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
        offen.append(server)
        return server.server_address[1]

    yield los
    for server in offen:
        server.shutdown()
        server.server_close()


@pytest.mark.parametrize("gesetzt", [UMLAUT, ZERLEGT, "🏠-haus-am-see-12", "Zürich, 日本, €uro"])
@pytest.mark.parametrize("form", ["NFC", "NFD"])
def test_mit_umlaut_kommt_man_hinein(heim, gesetzt, form):
    anschluss = heim(gesetzt)
    assert _antwort(anschluss, f"visbox:{unicodedata.normalize(form, gesetzt)}".encode()) == 200


def test_auch_ein_browser_der_nicht_utf_8_schickt_kommt_hinein(heim):
    """Verlangt ist UTF-8 (der Kopf ``charset`` der 401); manche Browser schicken trotzdem Latin-1."""
    anschluss = heim(UMLAUT)
    assert _antwort(anschluss, f"visbox:{UMLAUT}".encode("latin-1")) == 200
    assert _antwort(anschluss, "visbox:schöne-häuser-am-sey".encode("latin-1")) == 401


@pytest.mark.parametrize("gesetzt", [UMLAUT, EINFACH])
@pytest.mark.parametrize("roh", [
    "visbox:schone-hauser-am-see", "visbox:schoene-haeuser-am-see", "visbox:Schöne-häuser-am-see", "visbox:schöne",
    "visbox:schöne-häuser-am-see ", "visböx:schöne-häuser-am-see", "visböx:ein-langer-satz-zum-merken",
    "visbox:", "visbox", "ö", "visbox:ein-langer-satz-zum-merkeñ", "visbox:e\u200bin-langer-satz-zum-merken"])
def test_ein_falsches_bekommt_eine_absage_und_keine_abgerissene_leitung(heim, gesetzt, roh):
    anschluss = heim(gesetzt)
    assert _antwort(anschluss, roh.encode()) == 401
    assert _antwort(anschluss, f"visbox:{gesetzt}".encode()) == 200, "der Dienst läuft weiter"


@pytest.mark.parametrize("gesetzt, aehnlich", [
    ("ﬁligran-am-see-12", "filigran-am-see-12"), ("ein-ｂreites-wort", "ein-breites-wort"),
    ("haus²-am-schönen-see", "haus2-am-schönen-see")], ids=["Ligatur", "breites Zeichen", "hochgestellt"])
def test_was_nur_aehnlich_aussieht_gilt_nicht_als_gleich(heim, gesetzt, aehnlich):
    """Vereinheitlicht wird die Schreibweise (NFC), nicht das Aussehen (NFKC)."""
    anschluss = heim(gesetzt)
    assert _antwort(anschluss, f"visbox:{gesetzt}".encode()) == 200
    assert _antwort(anschluss, f"visbox:{aehnlich}".encode()) == 401
    assert _antwort(heim(aehnlich), f"visbox:{gesetzt}".encode()) == 401


@pytest.mark.parametrize("weg", ["schalter", "datei"])
def test_der_echte_befehl_nimmt_es_auf_beiden_wegen(tmp_path, weg):
    datei = tmp_path / "wort"
    datei.write_text(ZERLEGT + "\n", encoding="utf-8")
    start = _Start(tmp_path, *(["--kennwort", UMLAUT] if weg == "schalter" else ["--kennwort-datei", str(datei)]))
    try:
        assert start.anmelden(UMLAUT) == 200 and start.anmelden("schone-hauser-am-see") == 401
        assert UMLAUT not in start.text and ZERLEGT not in start.text and "Traceback" not in start.text
    finally:
        start.zu()


def test_der_vergleich_nimmt_sich_fuer_richtig_und_falsch_dieselben_wege(server_modul, monkeypatch):  # noqa: F811
    """Verglichen wird immer beides und nur mit ``compare_digest``, auch bei falschem Namen."""
    echt, verglichen = server_modul.hmac.compare_digest, []

    def merke(a, b):
        verglichen.append((type(a), type(b)))
        return echt(a, b)

    monkeypatch.setattr(server_modul.hmac, "compare_digest", merke)
    for roh in (f"visbox:{UMLAUT}", "visbox:ä", "niemand:ä", f"niemand:{UMLAUT}"):
        verglichen.clear()
        kopf = "Basic " + base64.b64encode(roh.encode()).decode()
        assert server_modul.pruefe_anmeldung(kopf, UMLAUT) is (roh == f"visbox:{UMLAUT}")
        assert verglichen == [(bytes, bytes)] * 2


# ------------------------------------------------------------------------ Überlange Angaben (Runde 2)
def _roh(anschluss, roh: bytes):
    """Status, Köpfe ohne die Uhrzeit, Inhalt."""
    leitung = http.client.HTTPConnection("127.0.0.1", anschluss, timeout=10)
    try:
        leitung.request("GET", "/api/fortschritt", headers={"Authorization": "Basic " + base64.b64encode(roh).decode()})
        antwort = leitung.getresponse()
        return antwort.status, [k for k in antwort.getheaders() if k[0] != "Date"], antwort.read()
    finally:
        leitung.close()


@pytest.fixture
def vereinheitlicht(server_modul, monkeypatch):  # noqa: F811
    """Die Länge von allem, was der Dienst vereinheitlicht. Gezählt statt gestoppt: Wie viel es kostet, hängt an der
    Python-Fassung (3.13.13 braucht für 31000 Zeichen 700 ms, 3.13.18 weniger als zwei)."""
    laengen, echt = [], unicodedata.normalize

    class Zaehlt:
        def __getattr__(self, name):
            return getattr(unicodedata, name)

        def normalize(self, form, text):
            laengen.append(len(text))
            return echt(form, text)

    monkeypatch.setattr(server_modul, "unicodedata", Zaehlt())
    return laengen


@pytest.mark.parametrize("roh", ["visbox:a" + "\u0301\u0323" * 11000, "a" + "\u0301\u0323" * 11000 + ":x", "ö" * 22000,
                                 f"visbox:{UMLAUT}" + "\u0301" * 20000, "visbox:" + "x" * 45000],
                         ids=["Kennwort", "Name", "ohne Doppelpunkt", "richtiger Anfang", "nur ASCII"])
def test_eine_ueberlange_angabe_wird_nicht_erst_vereinheitlicht(heim, vereinheitlicht, roh):
    anschluss = heim(UMLAUT)
    vereinheitlicht.clear()
    assert _antwort(anschluss, roh.encode()) == 401
    assert max(vereinheitlicht) <= 256
    assert _antwort(anschluss, f"visbox:{UMLAUT}".encode()) == 200


def test_bis_zur_grenze_wird_verglichen_und_darueber_nicht(server_modul, vereinheitlicht):  # noqa: F811
    def gemessen(zeichen):
        vereinheitlicht.clear()
        kopf = "Basic " + base64.b64encode(b"visbox:" + b"x" * (zeichen - 7)).decode()
        assert not server_modul.pruefe_anmeldung(kopf, UMLAUT)
        return max(vereinheitlicht)

    assert [gemessen(256), gemessen(257) <= 50] == [249, True]


def test_die_absage_verraet_nicht_ob_der_anfang_stimmt(heim):
    anschluss = heim(UMLAUT)
    falsch = _roh(anschluss, b"visbox:ein-anderes-wort")
    assert falsch[0] == 401
    for wort in (UMLAUT, "ein-anderes-wort"):
        for fuellung in (" ", "x", "\u0301", "\0"):
            assert _roh(anschluss, f"visbox:{wort}{fuellung * 5000}".encode()) == falsch


@pytest.mark.parametrize("form", ["NFC", "NFD"])
@pytest.mark.parametrize("wort", ["ö" * 3000, "한" * 1000, "\u1f82" * 500, "x" * 249, "x" * 250, "ö" * 200],
                         ids=["Umlaut", "drei aus einem", "vier aus einem", "an der Grenze", "darüber", "zerlegt darüber"])
def test_ein_langes_eigenes_kennwort_geht_in_jeder_schreibweise(heim, wort, form):
    anschluss = heim(wort)
    assert _antwort(anschluss, f"visbox:{unicodedata.normalize(form, wort)}".encode()) == 200
    assert _antwort(anschluss, f"visbox:{wort}x".encode()) == 401


def test_ueber_den_link_kommt_das_kennwort_so_an_dass_es_hineinlaesst(server_modul, heim):  # noqa: F811
    """Was App und Koppelseite nach dem Verbinden bekommen, schicken sie als UTF-8 zurück."""
    anschluss = heim(ZERLEGT)

    def schicke(weg, wunsch, **kopf):
        leitung = http.client.HTTPConnection("127.0.0.1", anschluss, timeout=10)
        try:
            leitung.request("POST", weg, json.dumps(wunsch), {"Content-Type": "application/json", **kopf})
            return json.loads(leitung.getresponse().read())
        finally:
            leitung.close()

    wer = base64.b64encode(f"visbox:{UMLAUT}".encode()).decode()
    schluessel = schicke(server_modul.WEG_KOPPLUNG, {"schluessel": True}, Authorization=f"Basic {wer}")["schluessel"]
    zugang = schicke(server_modul.WEG_VERBINDEN, {"schluessel": schluessel})
    assert zugang["verbunden"] is True
    assert _antwort(anschluss, f"{zugang['benutzer']}:{zugang['kennwort']}".encode()) == 200


# --------------------------------------------------------------------------------------- Start
def _laeuft_nicht(tmp_path, *schalter) -> str:
    start = _Start(tmp_path, *schalter)
    try:
        assert start.lauf.poll() == 2, start.text
        return start.text
    finally:
        start.zu()


@pytest.mark.parametrize("schalter", [
    ["--kennwort", "marke-eins", "marke-zwei", "marke-drei"], ["--kenwort", "marke-eins"], ["--kennw=marke-eins"],
    ["--kennwort-erzeugen=marke-eins"], ["--kennwort", "marke-eins", "--anschluss", "marke-zwei"],
    ["--kennwort", "--marke-eins"], ["--kennwort", "marke-eins", "--marke-zwei=marke-drei"]])
def test_kein_fehlersatz_beim_start_nennt_das_kennwort(tmp_path, schalter):
    text = _laeuft_nicht(tmp_path, *schalter)
    assert "marke" not in text and "Traceback" not in text
    assert "Anführungszeichen" in text and "--kennwort-datei" in text and "--help" in text


def test_ein_falscher_wert_nennt_den_schalter(tmp_path):
    assert "Bei --anschluss stimmt die Angabe nicht." in _laeuft_nicht(tmp_path, "--anschluss", "acht")


@pytest.mark.parametrize("schalter, satz", [
    (["--kennwort", "marke-eins", "marke-zwei"], "server.py --kennwort-datei DATEI"),
    (["--kennwort=marke-eins"], "server.py --kennwort-datei DATEI"),
    (["--trocken", "--kenwort", "marke-eins"], "server.py --kennwort-datei DATEI"),
    (["marke-eins", "--kennwort", "marke-zwei"], "server.py --kennwort-datei DATEI"),
    (["--ordnr=marke-eins", "marke-zwei"], "--ordnr kennt dieser Befehl nicht."),
    (["marke-eins"], "Eine Angabe gehört zu keinem Schalter."), (["--trocken=marke-eins"], "--trocken nimmt keinen Wert"),
    (["--anschluss", "marke-eins"], "--anschluss braucht eine Zahl"),
    (["--anschluss=marke-eins"], "--anschluss braucht eine Zahl"),
    (["--varianten", "marke-eins"], "--varianten braucht eine Zahl"),
    (["--takt", "marke-eins"], "--takt braucht eine Zahl"),
    (["--n=marke-eins"], "Dieser Schalter ist nicht ausgeschrieben.")])
def test_auch_der_befehl_visbox_nennt_den_schalter_und_nie_den_wert(capsys, schalter, satz):
    with pytest.raises(SystemExit) as ende:
        befehl_visbox.main(schalter)
    text = "".join(capsys.readouterr())
    assert ende.value.code == 2 and satz in text and "marke" not in text


def test_der_start_mit_kennwort_empfiehlt_die_datei(tmp_path):
    datei = tmp_path / "wort"
    datei.write_text(EINFACH, encoding="utf-8")
    texte = []
    for schalter in (["--kennwort", EINFACH], ["--kennwort-datei", str(datei)], ["--kennwort-erzeugen"]):
        start = _Start(tmp_path, *schalter)
        start.zu()
        texte.append(start.text)
    assert "Sicherer ist es in einer Datei: --kennwort-datei." in texte[0]
    assert "Tipp:" not in texte[1] and "Tipp:" not in texte[2]


@pytest.mark.parametrize("kodierung", ["latin-1", "cp1252", "utf-16", "utf-16-le", "utf-16-be", "mac-roman"])
def test_eine_datei_in_anderer_kodierung_bekommt_einen_satz(tmp_path, kodierung):
    datei = tmp_path / "wort"
    datei.write_bytes(UMLAUT.encode(kodierung))
    text = _laeuft_nicht(tmp_path, "--kennwort-datei", str(datei))
    assert "'wort' ist nicht als UTF-8 gespeichert." in text and "lösche sie" in text
    assert "Traceback" not in text and "am-see" not in text and str(tmp_path) not in text


def test_auch_reines_ascii_in_utf_16_bekommt_den_satz(tmp_path):
    datei = tmp_path / "wort"
    datei.write_bytes(EINFACH.encode("utf-16-le"))
    assert "nicht als UTF-8 gespeichert" in _laeuft_nicht(tmp_path, "--kennwort-datei", str(datei))


def test_die_marke_am_anfang_der_datei_gehoert_nicht_zum_kennwort(server_modul, tmp_path):  # noqa: F811
    datei = tmp_path / "wort"
    datei.write_bytes(UMLAUT.encode("utf-8-sig") + b"\r\n")
    start = _Start(tmp_path, "--kennwort-datei", str(datei))
    try:
        assert start.anmelden(UMLAUT) == 200
        assert server_modul._frage_kopplung(datei, start.anschluss, {"schluessel": True})[0] == 200, "auch der Befehl zum Koppeln"
    finally:
        start.zu()


@pytest.mark.parametrize("form", ["NFC", "NFD"])
@pytest.mark.parametrize("zahl, geht", [(11, False), (12, True)])
@pytest.mark.parametrize("weg", ["schalter", "datei"])
def test_gezaehlt_werden_zeichen_und_nicht_bytes(tmp_path, form, zahl, geht, weg):
    wort = unicodedata.normalize(form, "ö" * zahl)
    datei = tmp_path / "wort"
    datei.write_text(wort, encoding="utf-8")
    schalter = ["--kennwort", wort] if weg == "schalter" else ["--kennwort-datei", str(datei)]
    if not geht:
        assert "weniger als zwölf Zeichen" in _laeuft_nicht(tmp_path, "--im-heimnetz", *schalter)
        return
    start = _Start(tmp_path, "--im-heimnetz", *schalter)
    try:
        assert start.lauf.poll() is None and start.anmelden("ö" * zahl) == 200
    finally:
        start.zu()


# ----------------------------------------------------------------------------------- Web-Seite
def test_im_browser_kommt_man_mit_dem_anmeldefenster_hinein(browser, heim, server_modul):  # noqa: F811
    anschluss = heim(UMLAUT)
    tab, kennung = browser.neuer_tab()
    try:
        mensch = _Mensch(server_modul, tab)
        mensch.weiss = UMLAUT
        tab.rufe("Page.navigate", url=f"http://127.0.0.1:{anschluss}/")
        tab.warte_auf("document.getElementById('koppeln') !== null", 20)
        assert mensch.gefragt == 1
        assert json.loads(tab.werte("fetch('/api/fortschritt').then(a => JSON.stringify(a.status))")) == 200
    finally:
        browser.schliesse_tab(tab, kennung)
