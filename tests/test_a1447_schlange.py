"""A1447 «Mehr Anrufer in der Schlange»: Kommen viele Verbindungen auf einmal, wartet keine eine Sekunde.

Gezählt wird im ungünstigsten Augenblick: Der Server hört schon, nimmt aber gerade nichts an. Ist die
Schlange des Betriebssystems voll, verwirft es die nächste Verbindung, und der Browser versucht es erst
nach einer Sekunde wieder.
"""
from __future__ import annotations

import selectors
import socket
import ssl
import threading
import time
from contextlib import contextmanager

import pytest

from aiimaging import heimnetz
from test_a0851_klick_zum_bild import server_modul  # noqa: F401

ANRUFER, HOECHSTENS_S = 60, 0.5
ANFRAGE = b"GET /knoten/modell-laden HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n"
KENNWORT = "probe-kennwort-lang"


@pytest.fixture(params=["web", "heimnetz"])
def server(request, server_modul, tmp_path):
    """Gebaut und hörend, noch ohne den Faden, der annimmt."""
    haupt = server_modul.baue_server(ordner=str(tmp_path), anschluss=0, kennwort=KENNWORT)
    alle = [haupt]
    if request.param == "heimnetz":
        pem, schluessel, _ = heimnetz.zertifikat(tmp_path / "zert", "Probe")
        alle.append(server_modul.baue_heimnetz_server(haupt, adresse="127.0.0.1", anschluss=0,
                                                      zertifikat=pem, schluessel=schluessel))
    yield alle[-1]
    for einer in alle:
        einer.server_close()


@contextmanager
def _nimmt_an(server):
    faden = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    faden.start()
    try:
        yield
    finally:
        server.shutdown()
        faden.join(10)


def _rufe_an(anschluss: int) -> tuple[list[socket.socket], int]:
    """Alle zugleich; zurück kommen die Leitungen und wie viele innert der Frist standen."""
    leitungen, warten = [], selectors.DefaultSelector()
    for _ in range(ANRUFER):
        leitung = socket.socket()
        leitung.setblocking(False)
        leitung.connect_ex(("127.0.0.1", anschluss))
        warten.register(leitung, selectors.EVENT_WRITE)
        leitungen.append(leitung)
    ende, stehen = time.monotonic() + HOECHSTENS_S, 0
    while stehen < ANRUFER and (rest := ende - time.monotonic()) > 0:
        for eintrag, _ in warten.select(rest):
            warten.unregister(eintrag.fileobj)
            stehen += eintrag.fileobj.getsockopt(socket.SOL_SOCKET, socket.SO_ERROR) == 0
    warten.close()
    return leitungen, stehen


def _antwort(leitung: socket.socket, kontext) -> bytes:
    leitung.settimeout(30)
    if kontext:
        leitung = kontext.wrap_socket(leitung)
    leitung.sendall(ANFRAGE)
    with leitung.makefile("rb") as datei:
        return datei.readline()


def test_sechzig_auf_einmal_stehen_sofort_und_bekommen_antwort(server, server_modul):
    kontext = None
    if isinstance(server, server_modul.Heimnetzserver):
        kontext = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        kontext.check_hostname, kontext.verify_mode = False, ssl.CERT_NONE
    leitungen, stehen = _rufe_an(server.server_address[1])
    try:
        assert stehen == ANRUFER, f"nur {stehen} von {ANRUFER} Verbindungen standen nach {HOECHSTENS_S} s"
        with _nimmt_an(server):
            antworten = [_antwort(leitung, kontext) for leitung in leitungen]
    finally:
        for leitung in leitungen:
            leitung.close()
    assert len(antworten) == ANRUFER and all(a.startswith(b"HTTP/1.") for a in antworten), set(antworten)


def test_er_hoert_nur_auf_der_bisherigen_adresse(server):
    assert server.socket.getsockname()[0] == server.server_address[0] == "127.0.0.1"
    fremd = socket.socket()
    fremd.settimeout(2)
    try:                                       # auch eine zweite eigene Adresse bekommt nichts
        assert fremd.connect_ex(("127.0.0.2", server.server_address[1])) != 0
    finally:
        fremd.close()
