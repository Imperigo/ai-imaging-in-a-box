"""Viele offene Verbindungen fremder Geräte halten die Visbox nicht auf (A1487).

Der Server läuft als eigener Prozess mit einer kleinen Dateigrenze, dahinter der echte Weg aus
``baue_server`` und ``baue_heimnetz_server``. Jede Probe schaut nur, ob er dem Besitzer antwortet
und wie viel Rechenzeit er dabei braucht.
"""
from __future__ import annotations

import base64
import contextlib
import http.client
import json
import os
import select
import shutil
import socket
import ssl
import subprocess
import sys
import threading
import time
from concurrent import futures
from pathlib import Path

import pytest

WURZEL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WURZEL / "src"))

from aiimaging import heimnetz, projekt  # noqa: E402

KENNWORT = "kennwort-der-probe"
INNERT_S = 1.0
#: So viele halbe Anfragen, bei so vielen erlaubten offenen Dateien (Satz 1 des Auftrags).
ANZAHL, DATEIGRENZE = 400, 256

DIENST = """
import resource, sys, threading, time, json
grenze, ordner, kennwort, pem, schluessel, werte = sys.argv[1:7]
resource.setrlimit(resource.RLIMIT_NOFILE, (int(grenze), int(grenze)))
sys.path[:0] = sys.argv[7:]
import server
for name, wert in json.loads(werte).items():
    assert hasattr(server, name), name
    setattr(server, name, wert)
haupt = server.baue_server(anschluss=0, kennwort=kennwort or None, ordner=ordner)
alle = [haupt]
if pem:
    alle.append(server.baue_heimnetz_server(haupt, adresse="127.0.0.1", anschluss=0,
                                            zertifikat=pem, schluessel=schluessel))
for s in alle:
    threading.Thread(target=s.serve_forever, daemon=True).start()
print(*[s.server_address[1] for s in alle], flush=True)


def halte(sekunden):
    with server.Flaeche.reihe:
        print("gehalten", flush=True)
        time.sleep(sekunden)


for zeile in sys.stdin:
    if zeile.startswith("reihe"):
        threading.Thread(target=halte, args=(float(zeile.split()[1]),), daemon=True).start()
    elif zeile.startswith("wirf"):
        def wirf(self, echt=server.Flaeche._darf_herein):
            if not server.Flaeche.reihe.locked():
                return echt(self)
            server.Flaeche._darf_herein = echt
            raise RuntimeError("mitten in der Reihe")
        server.Flaeche._darf_herein = wirf
        print("ja", flush=True)
    else:
        print(len(haupt.leitungen._plaetze), flush=True)
"""


class _Dienst:
    def __init__(self, prozess, anschluesse, tls: bool, kennwort):
        self.prozess, self.anschluesse, self.kennwort = prozess, anschluesse, kennwort
        self.anschluss, self.kontext, self.leitungen = anschluesse[-1], None, []
        if tls:
            self.kontext = ssl.create_default_context()
            self.kontext.check_hostname = False
            self.kontext.verify_mode = ssl.CERT_NONE

    def koepfe(self, angemeldet=True) -> dict:
        if not (angemeldet and self.kennwort):
            return {}
        return {"Authorization": "Basic " + base64.b64encode(f"visbox:{self.kennwort}".encode()).decode()}

    def frage(self, methode="GET", weg="/api/fortschritt", rumpf=None, *, frist=INNERT_S, angemeldet=True):
        art = http.client.HTTPConnection if self.kontext is None else http.client.HTTPSConnection
        leitung = art("127.0.0.1", self.anschluss, timeout=frist,
                      **({} if self.kontext is None else {"context": self.kontext}))
        try:
            leitung.request(methode, weg, body=rumpf, headers=self.koepfe(angemeldet))
            antwort = leitung.getresponse()
            return antwort.status, antwort.read()
        finally:
            leitung.close()

    def antwortet(self, wie_oft=5, weg="/api/fortschritt") -> None:
        for _ in range(wie_oft):
            beginn = time.monotonic()
            assert self.frage(weg=weg)[0] == 200
            assert time.monotonic() - beginn < INNERT_S

    def sage(self, zeile: str) -> str:
        """``reihe 3``: die Reihe so lange besetzen. ``plaetze``: Wie viele sind vergeben?"""
        self.prozess.stdin.write(zeile + "\n")
        self.prozess.stdin.flush()
        return self.prozess.stdout.readline().strip()

    def rechenzeit(self) -> float:
        teile = Path(f"/proc/{self.prozess.pid}/stat").read_text().rsplit(")", 1)[1].split()
        return (int(teile[11]) + int(teile[12])) / os.sysconf("SC_CLK_TCK")

    def offene_dateien(self) -> int:
        return len(os.listdir(f"/proc/{self.prozess.pid}/fd"))

    def fremde(self, anfang: bytes, anzahl=ANZAHL, anschluss=None) -> list[socket.socket]:
        """So viele Leitungen, auf denen eine Anfrage nur angefangen ist."""
        leitungen = [socket.socket() for _ in range(anzahl)]
        for leitung in leitungen:                    # rasch nacheinander, keine wartet auf die andere
            leitung.setblocking(False)
            leitung.connect_ex(("127.0.0.1", anschluss or self.anschluss))
            time.sleep(0.002)
        blick, offen = select.poll(), {x.fileno(): x for x in leitungen}
        for nummer in offen:
            blick.register(nummer, select.POLLOUT)
        ende = time.monotonic() + 4.0                # abgewiesene Verbindungen versucht das System wieder
        while offen and time.monotonic() < ende:
            for nummer, _ in blick.poll(50):
                blick.unregister(nummer)
                with contextlib.suppress(OSError):
                    offen.pop(nummer).send(anfang)
        self.leitungen += leitungen
        for leitung in leitungen:
            leitung.settimeout(3)
        return leitungen


def _antwort(leitung) -> str:
    stuecke = []
    while stueck := leitung.recv(65536):
        stuecke.append(stueck)
    return b"".join(stuecke).decode()


@contextlib.contextmanager
def _dienst(mappe, zertifikat=None, *, kennwort=KENNWORT, grenze=DATEIGRENZE, **werte):
    pem, schluessel, dienst = *(zertifikat or ("", "")), None
    prozess = subprocess.Popen(
        [sys.executable, "-c", DIENST, str(grenze), str(mappe), kennwort or "", str(pem), str(schluessel),
         json.dumps(werte), str(WURZEL / "oberflaeche"), str(WURZEL / "src")],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    try:
        anschluesse = [int(z) for z in prozess.stdout.readline().split()]
        assert anschluesse, "der Dienst ist nicht gestartet"
        dienst = _Dienst(prozess, anschluesse, bool(zertifikat), kennwort)
        yield dienst
    finally:
        for leitung in dienst.leitungen if dienst else ():
            leitung.close()
        prozess.kill()
        prozess.wait()
        prozess.stdin.close()
        prozess.stdout.close()


@pytest.fixture(scope="module")
def zertifikat(tmp_path_factory):
    if shutil.which("openssl") is None:
        pytest.skip("openssl fehlt hier")
    return heimnetz.zertifikat(tmp_path_factory.mktemp("dienst"), "Visbox")[:2]


@pytest.fixture
def mappe(tmp_path):
    ordner = tmp_path / "Haus"
    ordner.mkdir()
    (ordner / "haus.glb").write_bytes(b"synthetisch")
    projekt.speichere(projekt.neu(ordner, ordner / "haus.glb"), ordner)
    return ordner


pytestmark = pytest.mark.skipif(not Path("/proc/self/fd").is_dir(), reason="zählt über /proc")

HALBER_KOPF = b"GET /api/hallo HTTP/1.1\r\nHost: 127.0.0.1\r\n"
HALBER_RUMPF = (b"POST /api/kopplung/anfordern HTTP/1.1\r\nHost: 127.0.0.1\r\n"
                b"Content-Length: 20\r\n\r\n{")


# ================================================================== 1 · viele halbe Anfragen

@pytest.mark.parametrize("anfang", [b"", b"G", HALBER_KOPF, HALBER_RUMPF],
                         ids=["stumm", "ein-zeichen", "halber-kopf", "halber-rumpf"])
@pytest.mark.parametrize("art", ["haupt", "heimnetz"])
def test_der_besitzer_bekommt_antwort_und_kein_kern_laeuft_voll(request, mappe, art, anfang):
    zert = request.getfixturevalue("zertifikat") if art == "heimnetz" else None
    with _dienst(mappe, zert) as dienst:
        dienst.antwortet(1)
        dienst.fremde(anfang)
        dienst.antwortet()
        vorher, beginn = dienst.rechenzeit(), time.monotonic()
        time.sleep(1.5)
        anteil = (dienst.rechenzeit() - vorher) / (time.monotonic() - beginn)
        assert anteil < 0.3, f"{anteil:.0%} eines Kerns, obwohl niemand etwas fragt"
        dienst.antwortet()


def test_auch_wer_an_beiden_tueren_steht_haelt_den_besitzer_nicht_auf(mappe, zertifikat):
    """Die Zahl gilt für beide Server zusammen: Sie teilen sich dieselbe Dateigrenze."""
    with _dienst(mappe, zertifikat) as dienst:
        for anschluss in dienst.anschluesse:         # stumm: Klartext endet im Heimnetz ohnehin sofort
            dienst.fremde(b"", anschluss=anschluss)
        dienst.antwortet()
        assert dienst.offene_dateien() < 96 + 40, "für Mappen und Bilder bleibt Platz"


def test_ein_fehler_mitten_in_der_reihe_gibt_sie_frei(mappe):
    with _dienst(mappe) as dienst:
        assert dienst.sage("wirf") == "ja"
        with contextlib.suppress(OSError, http.client.HTTPException):
            dienst.frage()
        dienst.antwortet()                          # auch dieser Weg braucht die Reihe



@pytest.mark.parametrize("art", ["haupt", "heimnetz"])
def test_auch_ganze_anfragen_halten_nichts_solange_die_reihe_besetzt_ist(request, mappe, art):
    """Die Tür prüft in der Reihe. Wer davor wartet und Platz machen musste, gibt auch seine Datei her."""
    zert = request.getfixturevalue("zertifikat") if art == "heimnetz" else None
    with _dienst(mappe, zert) as dienst:
        dienst.antwortet(1)
        assert dienst.sage("reihe 8") == "gehalten"
        for _ in range(ANZAHL):                      # jede schickt sofort, nicht erst, wenn alle stehen
            with contextlib.suppress(OSError):
                leitung = socket.create_connection(("127.0.0.1", dienst.anschluesse[0]), timeout=0.5)
                dienst.leitungen.append(leitung)
                leitung.sendall(b"GET /api/projekt HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n")
            if dienst.offene_dateien() >= DATEIGRENZE - 2:
                break
        dienst.antwortet(weg="/knoten/mappe")        # dieser Weg braucht die Reihe nicht
        assert dienst.offene_dateien() < 96 + 60


def test_sind_alle_dateien_offen_laeuft_kein_kern_voll(mappe):
    with _dienst(mappe, grenze=60) as dienst:
        dienst.fremde(HALBER_KOPF, 120)
        vorher = dienst.rechenzeit()
        time.sleep(1.5)
        assert dienst.rechenzeit() - vorher < 0.5


@pytest.mark.parametrize("art", ["haupt", "heimnetz"])
def test_wer_geht_gibt_seinen_platz_zurueck(request, mappe, art):
    zert = request.getfixturevalue("zertifikat") if art == "heimnetz" else None
    with _dienst(mappe, zert) as dienst:
        for _ in range(12):
            dienst.frage()
            dienst.frage(angemeldet=False)
        time.sleep(0.3)
        assert dienst.sage("plaetze") == "0"


def test_ohne_kennwort_am_eigenen_rechner_ebenso(mappe):
    with _dienst(mappe, kennwort=None) as dienst:
        dienst.fremde(HALBER_RUMPF)
        dienst.antwortet()


# ================================================================== 2 · wer tröpfelt

def test_wer_alle_paar_augenblicke_ein_zeichen_schickt_haelt_nichts(mappe):
    with _dienst(mappe) as dienst:
        fremde, ende = dienst.fremde(HALBER_KOPF), threading.Event()

        def troepfle():
            while not ende.wait(0.2):
                for leitung in fremde:
                    with contextlib.suppress(OSError):
                        leitung.sendall(b"X")
        faden = threading.Thread(target=troepfle)
        faden.start()
        try:
            for _ in range(4):
                dienst.antwortet()
                time.sleep(0.3)
        finally:
            ende.set()
            faden.join()


@pytest.mark.parametrize("anfang, angemeldet", [(HALBER_KOPF, False), (HALBER_RUMPF[:-5], False),
                                                (b"POST /api/abbrechen HTTP/1.1\r\nHost: 127.0.0.1\r\n", True)],
                         ids=["kopf", "rumpf", "angemeldet"])
def test_eine_anfrage_hat_eine_gesamtzeit(mappe, anfang, angemeldet):
    """Fortschritt allein genügt nicht: Auch ohne jede Pause endet sie."""
    with _dienst(mappe, ANFRAGE_GESAMT_S=1.0) as dienst:
        if angemeldet:
            anfang += (f"Authorization: {dienst.koepfe()['Authorization']}\r\n"
                       "Content-Length: 9000\r\n\r\n").encode()
        leitung = dienst.fremde(anfang, 1)[0]
        beginn = time.monotonic()
        with contextlib.suppress(OSError):
            while time.monotonic() - beginn < 6:
                leitung.sendall(b"x")
                leitung.settimeout(0.1)
                with contextlib.suppress(TimeoutError):
                    if leitung.recv(65536) == b"":
                        break
        assert 0.7 < time.monotonic() - beginn < 4
        leitung.close()


def test_die_gesamtzeit_gilt_auch_wenn_nichts_mehr_kommt(mappe):
    with _dienst(mappe, ANFRAGE_GESAMT_S=1.0) as dienst:
        leitung, beginn = dienst.fremde(HALBER_KOPF, 1)[0], time.monotonic()
        with contextlib.suppress(ConnectionError):
            while leitung.recv(65536):
                pass
        assert time.monotonic() - beginn < 3


def test_wer_im_heimnetz_nie_gruesst_wird_beendet(mappe, zertifikat):
    with _dienst(mappe, zertifikat, HEIMNETZ_FRIST_S=0.5) as dienst:
        with contextlib.suppress(ConnectionError):
            assert dienst.fremde(b"", 1)[0].recv(1) == b""


def test_die_gesamtzeit_waechst_mit_der_groesse(mappe):
    """Ein Rumpf von 400 000 Zeichen hat bei 100 000 je Sekunde vier Sekunden mehr."""
    with _dienst(mappe, ANFRAGE_GESAMT_S=0.5, LANGSAMSTES_LADEN=100_000) as dienst:
        rumpf = b"{" + b" " * 400_000 + b"}"
        kopf = (f"POST /api/abbrechen HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Length: {len(rumpf)}\r\n"
                f"Authorization: {dienst.koepfe()['Authorization']}\r\n\r\n")
        leitung = dienst.fremde(kopf.encode(), 1)[0]
        for i in range(0, len(rumpf), 50_001):
            leitung.sendall(rumpf[i:i + 50_001])
            time.sleep(0.2)
        assert "Es läuft gerade kein Lauf" in _antwort(leitung)
        leitung.close()


@pytest.fixture
def server(monkeypatch):
    monkeypatch.syspath_prepend(str(WURZEL / "oberflaeche"))
    import server
    return server


def test_auch_eine_langsame_leitung_hat_zeit(server):
    # 1 MB je Sekunde ist ein schlechtes WLAN, 30 kB je Sekunde ein schlechtes Mobilnetz.
    for menge, je_sekunde in ((760e6, 1e6), (3e6, 30e3)):
        assert server.ANFRAGE_GESAMT_S + menge / server.LANGSAMSTES_LADEN > 1.5 * menge / je_sekunde


def test_eine_beendete_anfrage_haelt_ihren_rumpf_nicht_fest(mappe):
    """Sonst bliebe ein grosses Modell im Speicher, bis Python irgendwann aufräumt."""
    with _dienst(mappe) as dienst:
        def belegt() -> float:
            zeile = Path(f"/proc/{dienst.prozess.pid}/status").read_text().split("VmRSS:")[1]
            return int(zeile.split()[0]) / 1024
        dienst.antwortet()
        vorher = belegt()
        for _ in range(8):
            dienst.frage("POST", "/api/abbrechen", b" " * 30_000_000, frist=20)
        time.sleep(0.3)
        assert belegt() - vorher < 75


# ================================================================== 3 · wer angemeldet ist, behält seinen Platz

def test_ein_angemeldetes_hochladen_ueberlebt_den_andrang(mappe):
    """Es begann vor allen anderen und pausiert: Trotzdem trifft es nie eine angemeldete Anfrage."""
    with _dienst(mappe) as dienst:
        rumpf = b"{" + b" " * 2000 + b"}"
        kopf = (f"POST /api/abbrechen HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Length: {len(rumpf)}\r\n"
                f"Authorization: {dienst.koepfe()['Authorization']}\r\n\r\n")
        meine = dienst.fremde(kopf.encode() + rumpf[:1000], 1)[0]
        time.sleep(0.2)
        dienst.fremde(HALBER_KOPF)
        dienst.antwortet()
        meine.sendall(rumpf[1000:])
        assert "Es läuft gerade kein Lauf" in _antwort(meine)


def test_die_aelteste_ohne_anmeldung_macht_platz(mappe):
    with _dienst(mappe, LEITUNGEN_HOECHSTENS=4) as dienst:
        erste, *andere = [dienst.fremde(HALBER_KOPF, 1)[0] for _ in range(5)]
        with contextlib.suppress(ConnectionError):
            assert erste.recv(1) == b""
        for leitung in andere:
            leitung.settimeout(0.1)
            with pytest.raises(TimeoutError):
                leitung.recv(1)


@contextlib.contextmanager
def _draengler(anschluss, anzahl=110, adresse="127.0.0.2"):
    """Ein anderes Gerät: Jede Verbindung, die der Server beendet, öffnet es gleich wieder."""
    offen, blick, ende = {}, select.poll(), threading.Event()

    def neu():
        leitung = socket.socket()
        leitung.bind((adresse, 0))
        leitung.setblocking(False)
        leitung.connect_ex(("127.0.0.1", anschluss))
        offen[leitung.fileno()] = leitung
        blick.register(leitung, select.POLLIN | select.POLLHUP | select.POLLERR)

    def lauf():
        for _ in range(anzahl):
            neu()
        while not ende.is_set():
            for nummer, _ in blick.poll(50):
                blick.unregister(nummer)
                offen.pop(nummer).close()
                neu()
    faden = threading.Thread(target=lauf, daemon=True)
    faden.start()
    try:
        time.sleep(1.5)
        yield
    finally:
        ende.set()
        faden.join()
        for leitung in offen.values():
            leitung.close()


@contextlib.contextmanager
def _traege(anschluss, laufzeit):
    """Eine Leitung zum Server, auf der alles in jeder Richtung eine halbe ``laufzeit`` unterwegs ist."""
    tuer = socket.create_server(("127.0.0.1", 0), backlog=50)

    def pumpe(von, nach):
        with contextlib.suppress(OSError):
            while stueck := von.recv(65536):
                time.sleep(laufzeit / 2)
                nach.sendall(stueck)
        for leitung in (von, nach):
            with contextlib.suppress(OSError):
                leitung.shutdown(socket.SHUT_RDWR)

    def nimm():
        with contextlib.suppress(OSError):
            while True:
                vorn = tuer.accept()[0]
                hinten = socket.create_connection(("127.0.0.1", anschluss))
                for paar in ((vorn, hinten), (hinten, vorn)):
                    threading.Thread(target=pumpe, args=paar, daemon=True).start()
    threading.Thread(target=nimm, daemon=True).start()
    try:
        yield tuer.getsockname()[1]
    finally:
        tuer.close()


@pytest.mark.parametrize("laufzeit", [0.1, 0.2])
def test_ueber_eine_traege_leitung_kommt_der_besitzer_neben_einem_draengler_herein(mappe, zertifikat, laufzeit):
    """Seine Anmeldung ist länger unterwegs, als der andere zum Neuöffnen braucht."""
    def frage(_):
        with contextlib.suppress(OSError, http.client.HTTPException):
            return dienst.frage(frist=10)[0]
    with _dienst(mappe, zertifikat, grenze=1024) as dienst, _draengler(dienst.anschluss):
        with _traege(dienst.anschluss, laufzeit) as dienst.anschluss, futures.ThreadPoolExecutor(3) as zugleich:
            antworten = list(zugleich.map(frage, range(30)))
    assert antworten == [200] * 30


def test_es_weicht_die_aelteste_des_geraets_mit_den_meisten(server, monkeypatch):
    monkeypatch.setattr(server, "_protokoll", lambda _: None)
    monkeypatch.setattr(server, "LEITUNGEN_HOECHSTENS", 4)
    monkeypatch.setattr(server, "LEITUNG_SCHONFRIST_S", 0)
    leitungen, meine, *andere = server._Leitungen(), *(socket.socket() for _ in range(7))
    leitungen.nimm(meine, "192.0.2.1")
    for leitung in andere:
        leitungen.nimm(leitung, "192.0.2.2")
    beendet = [leitungen.platz(x).beendet for x in (meine, *andere)]
    for leitung in (meine, *andere):
        leitung.close()
    assert beendet == [False, True, True, True, False, False, False]


def test_neue_haben_kurz_zeit_und_das_protokoll_bleibt_kurz(server, monkeypatch):
    zeilen: list = []
    monkeypatch.setattr(server, "_protokoll", zeilen.append)
    monkeypatch.setattr(server, "LEITUNGEN_HOECHSTENS", 2)
    leitungen, paare, beginn = server._Leitungen(), [socket.socket() for _ in range(6)], time.monotonic()
    for leitung in paare:
        leitungen.nimm(leitung)
        leitung.close()
    assert time.monotonic() - beginn >= 0.18
    assert len(zeilen) == 1


GRUESST = {"Authorization": "Basic " + base64.b64encode(f"visbox:{KENNWORT}".encode()).decode()}
WEITER = {"X-Forwarded-For": "100.64.0.7"}


@pytest.mark.parametrize("kennwort, koepfe, fest, am_rechner", [
    (KENNWORT, GRUESST, True, False), (KENNWORT, {**GRUESST, **WEITER}, True, False),
    (KENNWORT, {"Authorization": "Basic dmlzYm94OmZhbHNjaA=="}, False, False),
    (KENNWORT, {}, False, False), (KENNWORT, WEITER, False, False),
    (None, {}, True, True), (None, {"Content-Length": "5"}, False, True), (None, WEITER, False, False)])
def test_wer_seinen_platz_behaelt(server, kennwort, koepfe, fest, am_rechner):
    """Es zählt die Anmeldung. Ohne Kennwort zählt der eigene Rechner, eine Weiterleitung ist keiner."""
    anfrage = server.Flaeche.__new__(type("F", (server.Flaeche,), {"kennwort": kennwort}))
    anfrage.headers, anfrage._platz = koepfe, server._Platz(None)
    anfrage._sichere_platz()
    assert (anfrage._platz.fest, anfrage._platz.am_rechner) == (fest, am_rechner)


def test_ohne_kennwort_behaelt_wer_vorankommt_seinen_platz(mappe):
    rumpf = b"{" + b" " * 8 + b"}"
    kopf = b"POST /api/abbrechen HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Length: 10\r\n\r\n"
    with _dienst(mappe, kennwort=None, LEITUNGEN_HOECHSTENS=4) as dienst:
        meine = dienst.fremde(kopf + rumpf[:2], 1)[0]
        for stueck in (rumpf[2:4], rumpf[4:6], rumpf[6:8]):
            dienst.fremde(HALBER_KOPF, 3)
            meine.sendall(stueck)
            time.sleep(0.05)
        assert dienst.sage("reihe 1.5") == "gehalten"
        meine.sendall(rumpf[8:])                     # jetzt ist sie ganz da und wartet nur auf uns
        time.sleep(0.1)
        dienst.fremde(HALBER_KOPF, 8)
        assert "Es läuft gerade kein Lauf" in _antwort(meine)


def test_ein_falsches_kennwort_sichert_keinen_platz(mappe):
    with _dienst(mappe) as dienst:
        falsch = base64.b64encode(b"visbox:falsch").decode()
        dienst.fremde(HALBER_RUMPF.replace(
            b"Content-Length", f"Authorization: Basic {falsch}\r\nContent-Length".encode()))
        dienst.antwortet()
        assert dienst.offene_dateien() < DATEIGRENZE - 50


# ================================================================== 4 · gewöhnlicher Betrieb

@pytest.mark.parametrize("art", ["haupt", "heimnetz"])
def test_sechs_fenster_laden_und_fragen_zugleich(request, mappe, art):
    """Sechs Fenster, je sechs Leitungen und eine auf Vorrat, wie Browser sie öffnen."""
    zert = request.getfixturevalue("zertifikat") if art == "heimnetz" else None
    with _dienst(mappe, zert, grenze=1024) as dienst:
        vorrat = dienst.fremde(b"", 6)
        codes: list = []

        def fenster():
            for weg in ("/", "/api/projekt", "/api/fortschritt", "/knoten/graph", "/api/hallo") * 2:
                try:
                    codes.append(dienst.frage(weg=weg, frist=20)[0])
                except OSError as fehler:
                    codes.append(f"{weg}: {fehler!r}")
        faeden = [threading.Thread(target=fenster) for _ in range(36)]
        for f in faeden:
            f.start()
        for f in faeden:
            f.join(60)
        assert codes == [200] * 360, [c for c in codes if c != 200][:5]
        for leitung in vorrat:                       # die auf Vorrat gelten noch
            leitung.settimeout(0.05)
            with pytest.raises(TimeoutError):
                leitung.recv(1)


def test_ohne_andrang_bleibt_eine_langsame_leitung_offen(mappe):
    with _dienst(mappe) as dienst:
        leitung = dienst.fremde(HALBER_KOPF, 1)[0]
        dienst.antwortet()
        time.sleep(0.5)
        leitung.sendall(b"\r\n")
        assert b" 200 " in leitung.recv(65536).split(b"\r\n")[0]
        leitung.close()
