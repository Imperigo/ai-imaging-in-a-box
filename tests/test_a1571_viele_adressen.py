"""Viele Adressen mit je wenigen Verbindungen bremsen den Besitzer nicht (A1571).

Der Server läuft wie in ``test_a1487_leitung.py`` als eigener Prozess. Die anderen Geräte öffnen jede
Verbindung sofort neu, die der Server beendet.
"""
from __future__ import annotations

import base64
import contextlib
import http.client
import select
import socket
import threading
import time
from concurrent import futures

import pytest

from test_a0851_klick_zum_bild import server_modul  # noqa: F401
from test_a1487_leitung import _dienst, _traege, mappe, pytestmark, zertifikat  # noqa: F401

#: In dieser Zeit öffnet die Seite. Sie fragt acht Dinge, der Browser nimmt sechs Leitungen.
SEITE_S, FRAGEN, LEITUNGEN = 1.5, 8, 6


@contextlib.contextmanager
def _viele(anschluss, adressen, je, draengler=0, warte=2):
    """``adressen`` Geräte mit je ``je`` Verbindungen, dazu eines, das ``draengler`` offen hält."""
    offen, blick, ende = {}, select.poll(), threading.Event()

    def neu(adresse):
        leitung = socket.socket()
        leitung.bind((adresse, 0))
        leitung.setblocking(False)
        leitung.connect_ex(("127.0.0.1", anschluss))
        offen[leitung.fileno()] = leitung, adresse
        blick.register(leitung, select.POLLIN | select.POLLHUP | select.POLLERR)

    def lauf():
        for nummer in range(adressen):
            for _ in range(je):
                neu(f"127.0.2.{nummer + 1}")
        for _ in range(draengler):
            neu("127.0.1.1")
        while not ende.is_set():
            for nummer, _ in blick.poll(50):
                blick.unregister(nummer)
                leitung, adresse = offen.pop(nummer)
                leitung.close()
                neu(adresse)
    faden = threading.Thread(target=lauf, daemon=True)
    faden.start()
    try:
        time.sleep(warte)
        yield
    finally:
        ende.set()
        faden.join()
        for leitung, _ in offen.values():
            leitung.close()


def _frage(dienst):
    def frage(_):
        with contextlib.suppress(OSError, http.client.HTTPException):
            return dienst.frage(frist=20)[0]
    return frage


@pytest.mark.parametrize("laufzeit", [0, 0.05])
@pytest.mark.parametrize("adressen, je", [(9, 9), (31, 3), (47, 2)], ids=["10", "32", "48"])
def test_die_seite_oeffnet_neben_vielen_adressen(mappe, zertifikat, adressen, je, laufzeit):  # noqa: F811
    """Auch gleich zu Beginn, wenn noch niemand lange schweigt und sich noch niemand angemeldet hat."""
    with _dienst(mappe, zertifikat, grenze=1024) as dienst, _viele(dienst.anschluss, adressen, je, 150):
        weg = _traege(dienst.anschluss, laufzeit) if laufzeit else contextlib.nullcontext(dienst.anschluss)
        with weg as dienst.anschluss, futures.ThreadPoolExecutor(LEITUNGEN) as zugleich:
            for _ in range(3):
                beginn = time.monotonic()
                assert list(zugleich.map(_frage(dienst), range(FRAGEN))) == [200] * FRAGEN
                assert time.monotonic() - beginn < SEITE_S


@pytest.mark.parametrize("adressen, je, draengler", [(47, 2, 300), (60, 3, 0)], ids=["48", "60"])
def test_ueber_eine_traege_leitung_kommt_jede_anfrage_an(mappe, zertifikat, adressen, je, draengler):  # noqa: F811
    with _dienst(mappe, zertifikat, grenze=1024) as dienst, _viele(dienst.anschluss, adressen, je, draengler):
        with _traege(dienst.anschluss, 0.2) as dienst.anschluss, futures.ThreadPoolExecutor(3) as zugleich:
            assert list(zugleich.map(_frage(dienst), range(30))) == [200] * 30


#: Eine offene Seite mit dem alten Kennwort, eine ohne, und ein Gerät mit einer Zahl, die nicht mehr gilt.
ABGEWIESEN = {
    "altes-kennwort": ("GET", "/api/laden", None,
                       {"Authorization": "Basic " + base64.b64encode(b"visbox:das-alte").decode()}),
    "ohne-kennwort": ("GET", "/api/laden", None, {}),
    "alte-zahl": ("POST", "/api/verbinden", b'{"zahl": "000000"}', {})}


def _alte_seite(dienst, was, wie_oft):
    """Eine vergessene offene Seite fragt weiter und wird jedes Mal mit 401 abgewiesen."""
    for _ in range(wie_oft):
        leitung = http.client.HTTPSConnection("127.0.0.1", dienst.anschluss, timeout=5, context=dienst.kontext)
        with contextlib.suppress(OSError, http.client.HTTPException):    # im Andrang kommt nicht jede durch
            leitung.request(*ABGEWIESEN[was])
            assert leitung.getresponse().status == 401
        leitung.close()


@pytest.mark.parametrize("was", ABGEWIESEN)
@pytest.mark.parametrize("adressen, je", [(120, 1), (32, 4)])
def test_eine_alte_seite_am_selben_geraet_sperrt_den_besitzer_nicht_aus(
        mappe, zertifikat, was, adressen, je):  # noqa: F811
    """Sein richtiges Kennwort zählt, auch wenn dieselbe Adresse vorher oft falsch gefragt hat."""
    with _dienst(mappe, zertifikat, grenze=1024) as dienst:
        _alte_seite(dienst, was, 25)
        with _viele(dienst.anschluss, adressen, je, warte=3.5):
            for _ in range(20):
                _alte_seite(dienst, was, 1)
                assert dienst.frage(frist=5)[0] == 200


# ================================================================== wer weicht

@pytest.fixture
def plaetze(server_modul, monkeypatch):  # noqa: F811
    """Vier Plätze ohne Pause. ``nimm("a", "b")`` öffnet der Reihe nach und sagt, wessen Leitung wich."""
    monkeypatch.setattr(server_modul, "LEITUNGEN_HOECHSTENS", 4)
    monkeypatch.setattr(server_modul, "LEITUNG_SCHONFRIST_S", 0)
    leitungen, alle, zeilen = server_modul._Leitungen(), [], []
    monkeypatch.setattr(server_modul, "_protokoll", zeilen.append)

    def nimm(*adressen):
        vorher = [p for p in alle if p.beendet]
        for adresse in adressen:
            leitung = socket.socket()
            leitungen.nimm(leitung, adresse)
            alle.append(leitungen.platz(leitung))
        return [p.adresse for p in alle if p.beendet and p not in vorher]

    def geht(platz):
        leitungen.gib(platz.leitung)
    nimm.leitungen, nimm.alle, nimm.zeilen, nimm.geht = leitungen, alle, zeilen, geht
    yield nimm
    for platz in alle:
        platz.leitung.close()


def test_es_weicht_wer_am_meisten_verbraucht_hat_und_nicht_wer_am_meisten_offen_hat(plaetze):
    for _ in range(6):
        plaetze("draengler")
        plaetze.geht(plaetze.alle[-1])
    assert plaetze("still", "ich", "ich", "ich", "draengler") == ["draengler"]


def test_was_ein_browser_oeffnet_zaehlt_nicht(plaetze, server_modul, monkeypatch):  # noqa: F811
    """Sonst wiche der Besitzer mit sechs Leitungen vor lauter Geräten mit je einer."""
    monkeypatch.setattr(server_modul, "LEITUNGEN_HOECHSTENS", 96)
    andere = [f"192.0.2.{nummer}" for nummer in range(92)]
    assert plaetze(*andere, *["ich"] * 6) == andere[:2]


def test_nach_zehn_sekunden_ruhe_ist_das_vergessen(plaetze, server_modul, monkeypatch):  # noqa: F811
    monkeypatch.setattr(server_modul, "VERBRAUCHT_ZEIT_S", 0.05)
    for _ in range(6):
        plaetze("a")
        plaetze.geht(plaetze.alle[-1])
    time.sleep(0.06)
    assert plaetze("b", "b", "b", "a", "a") == ["b"]


def test_wer_eine_absage_bekam_zaehlt_nicht_als_draengler(plaetze):
    """Er gibt seinen Platz von selbst frei. Wer ohne Antwort geht, hat ihn nur besetzt."""
    for _ in range(20):
        for adresse in ("ich", "fremd"):
            plaetze(adresse)
            plaetze.alle[-1].beantwortet = adresse == "ich"
            plaetze.geht(plaetze.alle[-1])
    assert plaetze("ich", "ich", "ich", "fremd", "ich") == ["fremd"]


@pytest.mark.parametrize("anfrage, beantwortet", [
    (b"GET /api/laden HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n", True),
    (b"POST /api/verbinden HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Length: 2\r\n\r\n{}", True),
    (b"POST /api/kopplung/anfordern HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Length: 9\r\n\r\n{", False),
    (b"GET /api/laden HTTP/1.1\r\n", False), (b"", False)],
    ids=["absage", "absage-mit-rumpf", "halber-rumpf", "halber-kopf", "stumm"])
def test_als_beantwortet_gilt_nur_eine_ganze_anfrage(server_modul, monkeypatch, anfrage, beantwortet):  # noqa: F811
    monkeypatch.setattr(server_modul, "ANFRAGE_FRIST_S", 0.2)
    gegangen = []
    monkeypatch.setattr(server_modul._Leitungen, "_merke", lambda _, platz: gegangen.append(platz.beantwortet))
    dienst = server_modul.baue_server(anschluss=0, kennwort="richtig")
    threading.Thread(target=dienst.serve_forever, daemon=True).start()
    try:
        with socket.create_connection(dienst.server_address[:2], timeout=5) as leitung:
            leitung.sendall(anfrage)
            while leitung.recv(4096):
                pass
        ende = time.monotonic() + 5
        while not gegangen and time.monotonic() < ende:
            time.sleep(0.01)
    finally:
        dienst.shutdown()
        dienst.server_close()
    assert gegangen == [beantwortet]


def test_wer_weichen_musste_zaehlt_auch_mit_antwort(plaetze):
    plaetze(*["draengler"] * 10)
    for platz in plaetze.alle:
        platz.beantwortet = True
        plaetze.geht(platz)
    assert plaetze("ich", "ich", "ich", "draengler", "ich") == ["draengler"]


def test_verbrauchtes_verfaellt_laufend_und_nicht_erst_nach_ruhe(plaetze, server_modul, monkeypatch):  # noqa: F811
    """Wer selten weichen muss, sammelt nichts an: Alle zwei Sekunden eine ist kein Drängeln."""
    uhr = [1000.0]
    monkeypatch.setattr(server_modul.time, "monotonic", lambda: uhr[0])
    for _ in range(30):
        plaetze("ich")
        plaetze.geht(plaetze.alle[-1])
        uhr[0] += 2
    assert plaetze("fremd", "fremd", "fremd", "ich", "ich") == ["fremd"]


def test_wer_lange_schweigt_weicht_vor_einem_mit_mehr_neuen(plaetze):
    plaetze("still")
    plaetze.alle[0].seit -= 3.1
    assert plaetze("ich", "ich", "ich", "ich") == ["still"]


def test_ein_draengler_weicht_auch_vor_einer_langsamen_anmeldung(plaetze):
    for _ in range(20):
        plaetze("draengler")
        plaetze.geht(plaetze.alle[-1])
    plaetze("ich")
    plaetze.alle[-1].seit -= 3.1
    assert plaetze("draengler", "draengler", "draengler", "draengler") == ["draengler"]


def test_wer_sich_eben_angemeldet_hat_weicht_zuletzt(plaetze):
    plaetze("ich")
    plaetze.alle[0].fest = True
    plaetze.geht(plaetze.alle[0])
    assert plaetze("ich", "ich", "ich", "fremd", "ich") == ["fremd"]


def test_auch_ein_angemeldetes_geraet_belegt_nicht_alles(plaetze, server_modul, monkeypatch):  # noqa: F811
    monkeypatch.setattr(server_modul, "BEWAEHRT_HOECHSTENS", 2)
    plaetze("ich")
    plaetze.alle[0].fest = True
    plaetze.geht(plaetze.alle[0])
    assert plaetze("ich", "ich", "ich", "fremd", "ich") == ["ich"]


def test_erfundene_adressen_fuellen_den_speicher_nicht(plaetze):
    for nummer in range(4096):
        plaetze.leitungen._verbraucht[nummer] = 1, time.monotonic() - 2
    plaetze("a")
    plaetze.geht(plaetze.alle[-1])
    assert list(plaetze.leitungen._verbraucht) == ["a"]


# ================================================================== das Protokoll

def _viele_saetze(zeilen):
    return [z for z in zeilen if "Adressen zugleich" in z]


@pytest.mark.parametrize("adressen, saetze", [(59, 0), (60, 1), (200, 1)])
def test_ab_sechzig_adressen_nennt_das_protokoll_die_verzoegerung_einmal(plaetze, adressen, saetze):
    for _ in range(3):
        for nummer in range(adressen):
            plaetze(f"192.0.2.{nummer}")
            plaetze.geht(plaetze.alle[-1])
        plaetze.leitungen._gezaehlt = 0
        plaetze(*[f"192.0.2.{nummer}" for nummer in range(5)])
    treffer = _viele_saetze(plaetze.zeilen)
    assert len(treffer) == saetze
    assert all(f"von {adressen} Adressen" in z and "länger dauern" in z for z in treffer)


def test_nach_zehn_minuten_ruhe_kommt_der_satz_wieder(plaetze, monkeypatch):
    for vor in (0, 599, 601):
        plaetze.leitungen._viele_zuletzt -= vor
        for nummer in range(60):
            plaetze(f"192.0.2.{nummer}")
            plaetze.geht(plaetze.alle[-1])
        plaetze.leitungen._gezaehlt = 0
        plaetze(*[f"192.0.2.{nummer}" for nummer in range(5)])
        if vor == 599:
            assert len(_viele_saetze(plaetze.zeilen)) == 1
    assert len(_viele_saetze(plaetze.zeilen)) == 2
