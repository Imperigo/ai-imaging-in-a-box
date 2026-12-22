"""Der Besitzer koppelt sofort, auch während ein fremdes Gerät Zahlen verbraucht (A1482).

Dafür gibt es neben der sechsstelligen Zahl einen langen Schlüssel: Ihn schliesst kein Fehlversuch,
und zu sehen bekommt ihn nur, wer angemeldet ist oder am Heim-PC den Befehl gibt. Die Zahl behält
ihre Grenzen, und Raten wird nicht leichter. Gefragt wird der echte Server aus ``baue_server``.
"""
from __future__ import annotations

import base64
import http.client
import io
import json
import socket
import sys
import threading
import time
from pathlib import Path

import pytest

WURZEL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WURZEL / "src"))

from aiimaging import kopplung  # noqa: E402
from test_a0851_klick_zum_bild import browser  # noqa: E402, F401

KENNWORT = "kennwort-der-probe"
TAG = 86400.0
#: Was A1470 in dreissig Tagen zuliess: 732 Zahlen zu je drei Versuchen.
VERSUCHE_A1470 = 2196


@pytest.fixture(scope="module")
def modul():
    sys.path.insert(0, str(WURZEL / "oberflaeche"))
    try:
        import server
        return server
    finally:
        sys.path.remove(str(WURZEL / "oberflaeche"))


class _Rechner:
    """Der echte Weg durch Tür und Reihe, mit gestellter Uhr und ohne Leitung."""

    def __init__(self, modul, monkeypatch, **angaben):
        self.uhr, self.gezeigt, self.modul = 1000.0, [], modul
        monkeypatch.setattr(kopplung.time, "monotonic", lambda: self.uhr)
        self.server = modul.baue_server(anschluss=0, kennwort=KENNWORT, **angaben)
        self.server.server_close()
        self.klasse = self.server.RequestHandlerClass
        self.klasse.zeige_zahl = staticmethod(lambda offen: self.gezeigt.append(offen.pin))

    def frage(self, weg, wunsch=None, *, angemeldet=False, methode="POST", koepfe=None, roh=None):
        rumpf = roh if roh is not None else json.dumps(wunsch if wunsch is not None else {}).encode()
        a = self.klasse.__new__(self.klasse)
        a.command, a.path, a.server, codes = methode, weg, self.server, []
        a.client_address = ("127.0.0.1", 50000)
        a.headers = {"Content-Length": str(len(rumpf)), **(koepfe or {})}
        if angemeldet:
            a.headers["Authorization"] = "Basic " + base64.b64encode(
                f"{self.modul.BENUTZER}:{KENNWORT}".encode()).decode()
        a.rfile, a.wfile = io.BytesIO(rumpf), io.BytesIO()
        a.send_response = lambda code, *_: codes.append(code)
        a.send_header = lambda *_: None
        a.end_headers = lambda: None
        getattr(a, f"do_{methode}")()
        aus = a.wfile.getvalue()
        return codes[0], (json.loads(aus) if aus[:1] == b"{" else aus.decode())

    def fordere_an(self):
        return self.frage(self.modul.WEG_KOPPLUNG_ANFORDERN)

    def verbinde(self, **womit):
        return self.frage(self.modul.WEG_VERBINDEN, womit)

    def hole_schluessel(self) -> str:
        code, antwort = self.frage(self.modul.WEG_KOPPLUNG, {"schluessel": True}, angemeldet=True)
        assert code == 200, antwort
        return antwort["schluessel"]

    def zahl_des_besitzers(self) -> str:
        return self.frage(self.modul.WEG_KOPPLUNG, angemeldet=True)[1]["zahl"]

    def ungenutzt(self, wie_viele):
        for _ in range(wie_viele):
            self.uhr += kopplung.DROSSEL_HOECHSTENS_S
            assert self.fordere_an()[1]["neu"] is True

    def stoere(self):
        """Was ein fremdes Gerät ohne Anmeldung kann: fünfmal falsch raten und neu anfordern."""
        for _ in range(5):
            assert self.verbinde(pin="keine")[0] == 403
            assert self.verbinde(schluessel="falsch")[0] == 403
        self.fordere_an()


# ================================================================== 1 · der Besitzer koppelt sofort

@pytest.mark.parametrize("vorher", [0, 14])
def test_unter_stoerung_koppelt_der_besitzer_sofort(modul, monkeypatch, vorher):
    r = _Rechner(modul, monkeypatch)
    r.ungenutzt(vorher)
    r.fordere_an()
    r.stoere()
    schluessel = r.hole_schluessel()
    for _ in range(4):
        r.stoere()
        r.uhr += 30
    code, antwort = r.verbinde(schluessel=schluessel)
    assert code == 200 and antwort["verbunden"] is True and antwort["kennwort"] == KENNWORT


def test_auch_am_echten_server_waehrend_der_andere_weiter_fragt(modul):
    server = modul.baue_server(anschluss=0, kennwort=KENNWORT)
    server.RequestHandlerClass.zeige_zahl = staticmethod(lambda offen: None)
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
    fertig = threading.Event()

    def frage(weg, wunsch, koepfe=None):
        leitung = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=5)
        try:
            leitung.request("POST", weg, json.dumps(wunsch), koepfe or {})
            antwort = leitung.getresponse()
            return antwort.status, json.loads(antwort.read())
        finally:
            leitung.close()

    def fremd():
        while not fertig.is_set():
            frage(modul.WEG_KOPPLUNG_ANFORDERN, {})
            frage(modul.WEG_VERBINDEN, {"pin": "keine"})

    wer = "Basic " + base64.b64encode(f"{modul.BENUTZER}:{KENNWORT}".encode()).decode()
    faden = threading.Thread(target=fremd, daemon=True)
    faden.start()
    try:
        for _ in range(5):
            code, antwort = frage(modul.WEG_KOPPLUNG, {"schluessel": True}, {"Authorization": wer})
            assert code == 200
            assert frage(modul.WEG_VERBINDEN, {"schluessel": antwort["schluessel"]})[1]["verbunden"] is True
    finally:
        fertig.set()
        faden.join(5)
        server.shutdown()
        server.server_close()


def test_der_schluessel_ist_lang_und_jedes_mal_neu(modul, monkeypatch):
    r = _Rechner(modul, monkeypatch)
    alle = {r.hole_schluessel() for _ in range(20)}
    assert len(alle) == 20
    for schluessel in alle:
        assert len(base64.urlsafe_b64decode(schluessel + "=" * (-len(schluessel) % 4))) >= 16


def test_er_gilt_einmal_und_nur_der_letzte(modul, monkeypatch):
    r = _Rechner(modul, monkeypatch)
    alt, neu = r.hole_schluessel(), r.hole_schluessel()
    assert r.verbinde(schluessel=alt)[0] == 403
    assert r.verbinde(schluessel=neu)[0] == 200
    assert r.verbinde(schluessel=neu)[0] == 403


def test_er_gilt_kurz(modul, monkeypatch):
    r = _Rechner(modul, monkeypatch)
    schluessel = r.hole_schluessel()
    r.uhr += kopplung.FRIST_SCHLUESSEL_S - 1
    assert r.frage(modul.WEG_KOPPELN, methode="GET")[0] == 200
    r.uhr += 1
    assert kopplung.FRIST_SCHLUESSEL_S <= 600
    assert r.frage(modul.WEG_KOPPELN, methode="GET")[0] == 401
    assert r.verbinde(schluessel=schluessel)[0] == 403


@pytest.mark.parametrize("falsch", ["", None, 7, True, [], {}, "ä" * 43, "0" * 43])
def test_ein_falscher_schluessel_verbindet_nicht_und_kostet_keinen_versuch(modul, monkeypatch, falsch):
    r = _Rechner(modul, monkeypatch)
    schluessel, zahl = r.hole_schluessel(), r.zahl_des_besitzers()
    for _ in range(kopplung.VERSUCHE + 1):
        code, antwort = r.verbinde(schluessel=falsch)
        assert code == 403 and antwort["verbunden"] is False and "kennwort" not in antwort
    assert r.verbinde(pin=zahl)[0] == 200
    assert r.verbinde(schluessel=schluessel)[0] == 200


def test_schluessel_und_zahl_stehen_sich_nicht_im_weg(modul, monkeypatch):
    """Wer den Schlüssel holt, nimmt niemandem die Zahl weg, die gerade am Bildschirm steht."""
    r = _Rechner(modul, monkeypatch)
    r.fordere_an()
    schluessel = r.hole_schluessel()
    assert r.verbinde(schluessel=schluessel)[0] == 200
    assert r.verbinde(pin=r.gezeigt[-1])[0] == 200


# ================================================================== 2 · wer ihn zu sehen bekommt

@pytest.mark.parametrize("koepfe", [{}, {"X-Forwarded-For": "192.0.2.7"}, {"Tailscale-User-Login": "wer"}])
def test_die_adresse_des_eigenen_rechners_genuegt_nicht(modul, monkeypatch, koepfe):
    """Über Tailscale kommt jede Anfrage von 127.0.0.1. Es zählt die Anmeldung."""
    r = _Rechner(modul, monkeypatch)
    code, antwort = r.frage(modul.WEG_KOPPLUNG, {"schluessel": True}, koepfe=koepfe)
    assert code == 401 and "schluessel" not in antwort
    code, antwort = r.frage(modul.WEG_KOPPLUNG_ANFORDERN, {"schluessel": True}, koepfe=koepfe)
    assert code == 200 and "schluessel" not in antwort
    assert r.klasse.schluessel_offen is None


def test_der_schluessel_steht_in_keinem_protokoll_und_keiner_meldung(modul, monkeypatch, capfd):
    r = _Rechner(modul, monkeypatch)
    schluessel = r.hole_schluessel()
    antworten = [r.verbinde(schluessel=schluessel + "x"), r.fordere_an(), r.verbinde(pin=schluessel),
                 r.frage(modul.WEG_KOPPELN, methode="GET")]
    erfolg = r.verbinde(schluessel=schluessel)
    assert erfolg[0] == 200
    antworten += [erfolg, r.verbinde(schluessel=schluessel)]
    assert schluessel not in repr(antworten)
    assert schluessel not in repr(r.klasse.schluessel_offen)
    aus = capfd.readouterr()
    assert schluessel not in aus.out + aus.err


def test_der_link_traegt_ihn_dort_wo_ihn_kein_server_sieht(modul, monkeypatch):
    """Was hinter «#» steht, schickt der Browser nicht mit. Die Seite liest es und räumt es weg."""
    r = _Rechner(modul, monkeypatch)
    antwort = r.frage(modul.WEG_KOPPLUNG, {"schluessel": True}, angemeldet=True)[1]
    assert antwort["pfad"] == f"/koppeln#{antwort['schluessel']}"
    assert antwort["gilt_noch_s"] == int(kopplung.FRIST_SCHLUESSEL_S)
    code, seite = r.frage(modul.WEG_KOPPELN, methode="GET")
    assert code == 200 and "location.hash" in seite and "replaceState" in seite


def test_ohne_die_bitte_bleibt_die_antwort_wie_sie_war(modul, monkeypatch):
    r = _Rechner(modul, monkeypatch)
    assert set(r.frage(modul.WEG_KOPPLUNG, angemeldet=True)[1]) == {"zahl", "gilt_noch_s", "satz"}
    assert r.klasse.schluessel_offen is None


def test_im_browser_koppelt_der_link_auch_nach_einem_abgelaufenen(modul, browser, dienst):
    """Die Seite selbst, gefahren: Der zweite Link kommt in dasselbe Fenster wie der erste."""
    server, _ = dienst
    klasse = server.RequestHandlerClass
    klasse.kopplung_offen = kopplung.eroeffne()
    klasse.schluessel_offen = kopplung.eroeffne_schluessel()
    adresse = f"http://127.0.0.1:{server.server_address[1]}/koppeln"
    satz = "document.getElementById('satz')"
    tab, kennung = browser.neuer_tab()
    try:
        tab.fenster(800, 700)
        tab.gehe(adresse)
        tab.warte_auf("!!document.getElementById('zahl') && !document.getElementById('zahl').hidden")
        for schluessel, klasse_danach in (("abgelaufen", "schlecht"), (klasse.schluessel_offen.wert, "gut")):
            tab.gehe(f"{adresse}#{schluessel}")
            time.sleep(0.5)                                      # die Seite lädt sich neu
            tab.warte_auf(f"!!{satz} && {satz}.textContent === '' && document.getElementById('zahl').hidden")
            assert tab.werte("location.href") == adresse, "der Schlüssel bleibt nicht in der Adresszeile"
            tab.klicke("#los")
            tab.warte_auf(f"{satz}.className === '{klasse_danach}'")
        assert tab.werte("document.getElementById('kennwort').textContent") == KENNWORT
    finally:
        browser.schliesse_tab(tab, kennung)


@pytest.mark.parametrize("koepfe, ipad", [({}, False), ({"X-Geraet": "ipad", "X-Geraet-Weg": "mac"}, True)])
def test_ins_geraetebuch_kommt_nur_ein_ipad(modul, monkeypatch, koepfe, ipad):
    r = _Rechner(modul, monkeypatch)
    r.zahl_des_besitzers()                 # eine Zahl vom Mac gälte sonst als eine fürs iPad
    code, _ = r.frage(modul.WEG_VERBINDEN, {"schluessel": r.hole_schluessel()}, koepfe=koepfe)
    assert code == 200
    assert r.frage(modul.WEG_GERAETE, angemeldet=True, methode="GET")[1]["ipad"]["gekoppelt"] is ipad


class _Bildschirm(io.StringIO):
    def isatty(self):
        return True


@pytest.fixture
def dienst(modul, tmp_path):
    datei = tmp_path / "kennwort"
    datei.write_text(KENNWORT + "\n")
    server = modul.baue_server(anschluss=0, kennwort=KENNWORT)
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
    yield server, datei
    server.shutdown()
    server.server_close()


def _befehl(modul, monkeypatch, datei, anschluss, schirm):
    monkeypatch.setattr(sys, "stdout", schirm)
    code = modul.main(["--koppel-link", "--kennwort-datei", str(datei), "--anschluss", str(anschluss)])
    return code, schirm.getvalue()


def test_am_heim_pc_zeigt_ihn_ein_befehl(modul, monkeypatch, dienst):
    server, datei = dienst
    code, text = _befehl(modul, monkeypatch, datei, server.server_address[1], _Bildschirm())
    schluessel = server.RequestHandlerClass.schluessel_offen.wert
    assert code == 0 and f"/koppeln#{schluessel}" in text and KENNWORT not in text


def test_in_eine_datei_schreibt_ihn_der_befehl_nicht(modul, monkeypatch, dienst):
    server, datei = dienst
    code, text = _befehl(modul, monkeypatch, datei, server.server_address[1], io.StringIO())
    assert code == 2 and "Bildschirm" in text and server.RequestHandlerClass.schluessel_offen is None


def test_der_befehl_sagt_woran_es_liegt(modul, monkeypatch, dienst, tmp_path):
    server, datei = dienst
    fehlt = tmp_path / "fehlt"
    code, text = _befehl(modul, monkeypatch, fehlt, server.server_address[1], _Bildschirm())
    assert code == 2 and "fehlt" in text and not fehlt.exists()
    datei.write_text("ein-anderes\n")
    code, text = _befehl(modul, monkeypatch, datei, server.server_address[1], _Bildschirm())
    assert code == 2 and "Kennwort" in text and "ein-anderes" not in text
    with socket.socket() as frei:
        frei.bind(("127.0.0.1", 0))
        code, text = _befehl(modul, monkeypatch, datei, frei.getsockname()[1], _Bildschirm())
    assert code == 2 and "antwortet nicht" in text


# ================================================================== 3 · Raten und Zähler

def _zeiten(hoechstens: int) -> list[float]:
    """Wann ein fremdes Gerät frühestens die n-te Zahl bekommt, von null an gerechnet."""
    zeiten = [0.0]
    for n in range(1, hoechstens):
        zeiten.append(zeiten[-1] + kopplung.drossel_nach(n))
    return zeiten


def test_in_dreissig_tagen_gibt_es_nicht_mehr_versuche_als_vorher():
    """Durchgerechnet für **jede** Folge aus Fragen und Warten, nicht nur für stures Fragen.

    ``beste[h]``: die meisten Zahlen in h Stunden ab Zähler null. Die Stunden sind zugunsten des
    Ratenden abgerundet, das wahre Ergebnis liegt also nicht darüber.
    """
    zeiten = _zeiten(800)
    ruhe = int(kopplung.RUHE_S // 3600)
    beste = []
    for h in range(30 * 24 + 1):
        stur = sum(1 for z in zeiten if z < h * 3600)
        warten = max((n + beste[h - int(zeiten[n - 1] // 3600) - ruhe] for n in range(1, h)
                      if h - int(zeiten[n - 1] // 3600) - ruhe >= 0), default=0)
        beste.append(max(stur, warten))
    assert beste[-1] * kopplung.VERSUCHE_ANGEFORDERT <= VERSUCHE_A1470


@pytest.mark.parametrize("zahlen_je_runde", [9, 10, 14, 20, 36])
def test_auch_am_server_bringt_warten_nichts(modul, monkeypatch, zahlen_je_runde):
    r = _Rechner(modul, monkeypatch)
    ende = r.uhr + 30 * TAG
    while r.uhr < ende:
        for _ in range(zahlen_je_runde):
            while r.fordere_an()[1].get("neu") is not True:
                r.uhr += 30
        r.uhr += TAG
    assert len(r.gezeigt) * kopplung.VERSUCHE_ANGEFORDERT <= VERSUCHE_A1470


def test_null_wird_der_zaehler_erst_einen_ganzen_tag_nach_der_letzten_zahl(modul, monkeypatch):
    r = _Rechner(modul, monkeypatch)
    r.ungenutzt(12)
    r.uhr += TAG - 1
    r.fordere_an()
    assert r.klasse.kopplung_ungenutzt == 13
    r.uhr += TAG
    r.fordere_an()
    assert r.klasse.kopplung_ungenutzt == 1


def test_auch_eine_zahl_des_besitzers_zaehlt_als_ausgegeben(modul, monkeypatch):
    r = _Rechner(modul, monkeypatch)
    r.ungenutzt(12)
    r.uhr += TAG - 600
    r.zahl_des_besitzers()
    r.uhr += 700
    r.fordere_an()
    assert r.klasse.kopplung_ungenutzt == 13


@pytest.mark.parametrize("womit", ["angefordert", "besitzer", "schluessel"])
def test_jedes_gelungene_koppeln_setzt_den_zaehler_zurueck(modul, monkeypatch, womit):
    r = _Rechner(modul, monkeypatch)
    r.ungenutzt(12)
    if womit == "schluessel":
        womit = {"schluessel": r.hole_schluessel()}
    else:
        womit = {"pin": r.zahl_des_besitzers() if womit == "besitzer" else r.gezeigt[-1]}
    assert r.klasse.kopplung_ungenutzt == 12
    assert r.verbinde(pin="keine")[0] == 403 and r.klasse.kopplung_ungenutzt == 12
    assert r.verbinde(**womit)[0] == 200
    assert r.klasse.kopplung_ungenutzt == 0


# ================================================================== 4 · die Form der Anfrage

@pytest.mark.parametrize("roh", [b"[]", b"[1]", b'"text"', b"7", b"null", b"true"])
def test_json_ohne_objekt_bekommt_eine_klare_antwort(modul, monkeypatch, capfd, roh):
    r = _Rechner(modul, monkeypatch)
    zahl = r.zahl_des_besitzers()
    code, antwort = r.frage(modul.WEG_VERBINDEN, roh=roh)
    assert code == 400 and "Zahl" in antwort["fehler"]
    assert r.klasse.kopplung_offen.versuche_uebrig == kopplung.VERSUCHE
    assert r.verbinde(pin=zahl)[0] == 200
    aus = capfd.readouterr()
    assert "Traceback" not in aus.out + aus.err


@pytest.mark.parametrize("weg", ["/api/verbinden", "/api/kopplung/anfordern", "/api/abbrechen"])
def test_eine_negative_laenge_wird_nicht_gelesen(modul, weg):
    """Sonst läse der Server, bis der andere auflegt."""
    server = modul.baue_server(anschluss=0, kennwort=KENNWORT)
    server.RequestHandlerClass.kopplung_offen = kopplung.eroeffne()
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
    wer = base64.b64encode(f"{modul.BENUTZER}:{KENNWORT}".encode()).decode()
    try:
        with socket.create_connection(("127.0.0.1", server.server_address[1]), timeout=3) as leitung:
            leitung.sendall(f"POST {weg} HTTP/1.1\r\nHost: 127.0.0.1\r\nAuthorization: Basic {wer}\r\n"
                            f"Content-Length: -1\r\n\r\n".encode())
            assert leitung.recv(4096).split(b"\r\n")[0].split()[1] == b"400"
    finally:
        server.shutdown()
        server.server_close()
