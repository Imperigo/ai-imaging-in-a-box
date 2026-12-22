"""Eine halbe Anfrage hält nichts auf, und Koppelzahlen haben eine Obergrenze (A1470).

Bleibt der Rumpf einer Anfrage aus, wartet nur sie. Fortschritt, Mappe und «Abbrechen» antworten
weiter, am Hauptserver und am verschlüsselten Zuhörer im Heimnetz. Gefragt wird der echte Server
aus ``baue_server`` auf 127.0.0.1; jede Probe schaut nur, ob er weiter antwortet.
"""
from __future__ import annotations

import base64
import contextlib
import http.client
import io
import json
import shutil
import socket
import ssl
import sys
import threading
import time
from pathlib import Path

import pytest

WURZEL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WURZEL / "src"))

from aiimaging import heimnetz, kopplung, projekt  # noqa: E402

KENNWORT = "kennwort-der-probe"
#: So schnell muss der Server antworten, solange eine andere Anfrage hängt (Satz 1 des Auftrags).
INNERT_S = 1.0


@pytest.fixture(scope="module")
def modul():
    sys.path.insert(0, str(WURZEL / "oberflaeche"))
    try:
        import server
        return server
    finally:
        sys.path.remove(str(WURZEL / "oberflaeche"))


@pytest.fixture(scope="module")
def zertifikat(tmp_path_factory):
    if shutil.which("openssl") is None:
        pytest.skip("openssl fehlt hier")
    return heimnetz.zertifikat(tmp_path_factory.mktemp("dienst"), "Visbox")[:2]


class _Dienst:
    """Hauptserver oder Zuhörer im Heimnetz, dazu die Anfragen des Besitzers."""

    def __init__(self, server, modul, ordner, tls: bool):
        self.ordner = ordner
        self.anschluss, self.modul, self.kontext = server.server_address[1], modul, None
        if tls:
            self.kontext = ssl.create_default_context()
            self.kontext.check_hostname = False
            self.kontext.verify_mode = ssl.CERT_NONE

    def angemeldet(self) -> dict:
        wer = f"{self.modul.BENUTZER}:{KENNWORT}".encode()
        return {"Authorization": "Basic " + base64.b64encode(wer).decode()}

    def frage(self, methode, weg, rumpf=None, *, frist=INNERT_S, angemeldet=True):
        art = http.client.HTTPConnection if self.kontext is None else http.client.HTTPSConnection
        mehr = {} if self.kontext is None else {"context": self.kontext}
        leitung = art("127.0.0.1", self.anschluss, timeout=frist, **mehr)
        try:
            leitung.request(methode, weg, body=rumpf, headers=self.angemeldet() if angemeldet else {})
            antwort = leitung.getresponse()
            return antwort.status, json.loads(antwort.read() or b"{}")
        finally:
            leitung.close()

    @contextlib.contextmanager
    def angefangen(self, weg, laenge, *, anfang=b"", angemeldet=True, typ="application/json"):
        """Eine Anfrage, deren Rumpf (noch) nicht vollständig da ist."""
        koepfe = {"Host": "127.0.0.1", "Content-Type": typ, "Content-Length": str(laenge),
                  **(self.angemeldet() if angemeldet else {})}
        kopf = f"POST {weg} HTTP/1.1\r\n" + "".join(f"{k}: {v}\r\n" for k, v in koepfe.items())
        with socket.create_connection(("127.0.0.1", self.anschluss), timeout=10) as roh:
            leitung = roh if self.kontext is None else self.kontext.wrap_socket(roh)
            try:
                leitung.sendall(kopf.encode() + b"\r\n" + anfang)
                yield leitung
            finally:
                leitung.close()

    def besitzer_arbeitet(self):
        """Fortschritt, Mappe und «Abbrechen», jedes innert einer Sekunde."""
        lauf = self.modul.LAUFSTAND
        lauf.beginne(self.ordner)
        try:
            code, stand = self.frage("GET", self.modul.WEG_FORTSCHRITT)
            assert code == 200 and stand["laeuft"] is True
            assert self.frage("POST", self.modul.WEG_ABBRECHEN, b"{}")[0] == 200
            assert lauf.abbruch_verlangt()
        finally:
            lauf.beende()
        code, mappe = self.frage("GET", self.modul.WEG_PROJEKT)
        assert code == 200, mappe


@contextlib.contextmanager
def _dienst(modul, ordner, zertifikat=None):
    haupt = modul.baue_server(anschluss=0, kennwort=KENNWORT, ordner=ordner)
    laufend = [haupt]
    if zertifikat:
        laufend.append(modul.baue_heimnetz_server(haupt, adresse="127.0.0.1", anschluss=0,
                                                  zertifikat=zertifikat[0], schluessel=zertifikat[1]))
    for s in laufend:
        threading.Thread(target=s.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
    try:
        yield _Dienst(laufend[-1], modul, ordner, tls=bool(zertifikat))
    finally:
        for s in laufend:
            s.shutdown()
            s.server_close()


@pytest.fixture
def mappe(tmp_path):
    ordner = tmp_path / "Haus"
    ordner.mkdir()
    (ordner / "haus.glb").write_bytes(b"synthetisch")
    projekt.speichere(projekt.neu(ordner, ordner / "haus.glb"), ordner)
    return ordner


@pytest.fixture(params=["haupt", "heimnetz"])
def dienst(request, modul, mappe):
    zert = request.getfixturevalue("zertifikat") if request.param == "heimnetz" else None
    with _dienst(modul, mappe, zert) as d:
        yield d


def _lies_alles(leitung) -> bytes:
    stuecke = []
    with contextlib.suppress(ConnectionResetError, ssl.SSLError):
        while stueck := leitung.recv(65536):
            stuecke.append(stueck)
    return b"".join(stuecke)


def _formular(feld: str, inhalt: bytes) -> tuple[str, bytes]:
    return ("multipart/form-data; boundary=grenze",
            f'--grenze\r\nContent-Disposition: form-data; name="{feld}"; filename="haus.txt"\r\n\r\n'.encode()
            + inhalt + b"\r\n--grenze--\r\n")


# ================================================================== 1 · nur sie wartet

@pytest.mark.parametrize("weg, angemeldet", [
    ("/api/kopplung/anfordern", False),
    ("/api/abbrechen", True),
    ("/knoten/graph", True),
    ("/bruecke/jobs/unbekannt/approve", True),
    ("/bruecke/jobs/unbekannt/cancel", True),
    ("/bruecke/jobs/unbekannt/approve/", True),     # der Weg nimmt auch den Schrägstrich am Ende
])
def test_bleibt_der_rumpf_aus_arbeitet_der_besitzer_weiter(dienst, weg, angemeldet):
    with dienst.angefangen(weg, 20, anfang=b"{", angemeldet=angemeldet):
        time.sleep(0.2)                     # sie ist angekommen und wartet
        dienst.besitzer_arbeitet()


def test_ein_auftrag_mit_schraegstrich_am_ende_haelt_den_server_nicht_an(dienst):
    """Er nahm die Reihe zweimal: Schon eine vollständige Anfrage hielt alles an, bis zum Neustart."""
    typ, rumpf = _formular("scene", b"{}")
    with dienst.angefangen("/bruecke/jobs/", len(rumpf), anfang=rumpf[:-9], typ=typ) as leitung:
        time.sleep(0.2)
        dienst.besitzer_arbeitet()
        leitung.sendall(rumpf[-9:])
        leitung.settimeout(3)
        assert "fehler" in _lies_alles(leitung).decode()
    dienst.besitzer_arbeitet()


@pytest.mark.parametrize("weg, angemeldet, zu_gross", [
    ("/api/kopplung/anfordern", False, 1025), ("/api/verbinden", False, 1025),
    ("/knoten/graph", True, 2 * 1024 * 1024 + 1)])
def test_zu_gross_heisst_sofort_nein_statt_lesen(dienst, weg, angemeldet, zu_gross):
    assert dienst.frage("POST", dienst.modul.WEG_KOPPLUNG, b"{}")[0] == 200      # öffnet `verbinden`
    with dienst.angefangen(weg, zu_gross, angemeldet=angemeldet) as leitung:
        leitung.settimeout(INNERT_S)
        assert b" 413 " in _lies_alles(leitung).split(b"\r\n")[0]


def test_zwanzig_zugleich_hindern_den_besitzer_nicht(dienst):
    with contextlib.ExitStack() as offen:
        for _ in range(20):
            offen.enter_context(dienst.angefangen("/api/kopplung/anfordern", 20, angemeldet=False))
        time.sleep(0.3)
        for _ in range(3):
            dienst.besitzer_arbeitet()
        code, antwort = dienst.frage("POST", dienst.modul.WEG_KOPPLUNG, b"{}")
        assert code == 200 and len(antwort["zahl"]) == 6


def test_kommt_der_rest_nach_gilt_die_anfrage(dienst):
    """Der Rumpf wird vor der Reihe gelesen und in ihr gebraucht, nicht verworfen."""
    rumpf = json.dumps({"graphen": [{"id": "g1", "kind": "visgraph", "nodes": [], "edges": []}]}).encode()
    with dienst.angefangen("/knoten/graph", len(rumpf), anfang=rumpf[:10]) as leitung:
        dienst.besitzer_arbeitet()
        leitung.sendall(rumpf[10:])
        assert b" 200 " in _lies_alles(leitung).split(b"\r\n")[0]
    assert [g["id"] for g in dienst.frage("GET", "/knoten/graph")[1]["graphen"]] == ["g1"]


# ================================================================== 2 · die Zeitgrenze

@pytest.fixture
def kurze_frist(modul, monkeypatch):
    monkeypatch.setattr(modul, "ANFRAGE_FRIST_S", 0.6, raising=False)
    # Denselben Satz schreibt das Protokoll nicht zweimal hintereinander, auch nicht über Proben hinweg.
    monkeypatch.setattr(modul, "_zuletzt_protokolliert", None)
    return 0.6


@pytest.mark.parametrize("weg", ["/api/abbrechen", "/api/assistent", "/bruecke/jobs", "/knoten/modell-laden"])
def test_ohne_fortschritt_endet_sie_mit_satz_im_protokoll(dienst, kurze_frist, mappe, capfd, weg):
    typ, rumpf = _formular("model", b"x" * 400)
    with dienst.angefangen(weg, len(rumpf), anfang=rumpf[:300], typ=typ) as leitung:
        leitung.settimeout(5)
        antwort = _lies_alles(leitung)
    assert b" 408 " in antwort.split(b"\r\n")[0], antwort
    assert "kam nicht vollständig an" in json.loads(antwort.split(b"\r\n\r\n", 1)[1])["fehler"]
    aus = capfd.readouterr().err
    assert "Protokoll:" in aus and "kam nicht vollständig an" in aus and weg in aus
    assert not list(mappe.rglob(".eingang-*")), "die angefangene Datei bleibt nicht liegen"


def test_auch_ein_halber_kopf_endet(dienst, kurze_frist, capfd):
    with socket.create_connection(("127.0.0.1", dienst.anschluss), timeout=5) as roh:
        leitung = roh if dienst.kontext is None else dienst.kontext.wrap_socket(roh)
        leitung.sendall(b"GET /api/hallo HTTP/1.1\r\nHost: 127.0.0.1\r\n")
        assert _lies_alles(leitung) == b""
        leitung.close()
    assert "kam nicht vollständig an" in capfd.readouterr().err


def test_eine_leitung_ohne_ein_zeichen_ist_keine_meldung_wert(dienst, kurze_frist, capfd):
    """Browser öffnen Leitungen auf Vorrat. Sie enden still."""
    with socket.create_connection(("127.0.0.1", dienst.anschluss), timeout=5) as roh:
        leitung = roh if dienst.kontext is None else dienst.kontext.wrap_socket(roh)
        assert _lies_alles(leitung) == b""
        leitung.close()
    assert "kam nicht vollständig an" not in capfd.readouterr().err


def test_beim_antworten_gilt_die_zeitgrenze_nicht(dienst, kurze_frist, monkeypatch):
    """Ein grosses Bild darf langsam hinausgehen: Dort gilt, was der Server der Leitung mitgab."""
    fristen = []

    def antworte(anfrage, _):
        fristen.append(anfrage.connection.gettimeout())
        anfrage._sende({})

    monkeypatch.setattr(dienst.modul.Flaeche, "_fortschritt", antworte)
    monkeypatch.setattr(dienst.modul.Flaeche, "_abbrechen", antworte)
    dienst.frage("GET", dienst.modul.WEG_FORTSCHRITT)
    dienst.frage("POST", dienst.modul.WEG_ABBRECHEN, b"{}")
    assert fristen == [None if dienst.kontext is None else dienst.modul.HEIMNETZ_FRIST_S] * 2


@pytest.mark.parametrize("weg, typ_und_rumpf, erwartet", [
    ("/api/abbrechen", ("application/json", b"{" + b" " * 400 + b"}"), "Es läuft gerade kein Lauf"),
    ("/bruecke/jobs", _formular("model", b"x" * 400), "Ein Auftrag braucht das Feld «scene»"),
])
def test_langsam_aber_laufend_gelingt(dienst, kurze_frist, weg, typ_und_rumpf, erwartet):
    """Im Ganzen länger als die Zeitgrenze, aber nie so lange still: Sie zählt die Stille."""
    typ, rumpf = typ_und_rumpf
    teil = len(rumpf) // 8 + 1
    with dienst.angefangen(weg, len(rumpf), typ=typ) as leitung:
        beginn = time.monotonic()
        for i in range(0, len(rumpf), teil):
            leitung.sendall(rumpf[i:i + teil])
            time.sleep(kurze_frist / 4)
        assert time.monotonic() - beginn > 1.5 * kurze_frist
        antwort = _lies_alles(leitung).decode()
    assert " 408 " not in antwort.split("\r\n")[0] and erwartet in antwort


# ================================================================== 3 · Koppelzahlen

class _Rechner:
    """Der echte Weg durch Tür und Reihe, mit gestellter Uhr und ohne Leitung."""

    def __init__(self, modul, monkeypatch, **angaben):
        self.uhr, self.gezeigt, self.modul = 1000.0, [], modul
        monkeypatch.setattr(kopplung.time, "monotonic", lambda: self.uhr)
        self.server = modul.baue_server(anschluss=0, kennwort=KENNWORT, **angaben)
        self.server.server_close()
        self.klasse = self.server.RequestHandlerClass
        self.klasse.zeige_zahl = staticmethod(lambda offen: self.gezeigt.append(offen.pin))

    def frage(self, weg, wunsch=None, *, angemeldet=False):
        rumpf = json.dumps(wunsch or {}).encode()
        a = self.klasse.__new__(self.klasse)
        a.command, a.path, a.server, codes = "POST", weg, self.server, []
        a.headers = {"Content-Length": str(len(rumpf))}
        if angemeldet:
            a.headers["Authorization"] = "Basic " + base64.b64encode(
                f"{self.modul.BENUTZER}:{KENNWORT}".encode()).decode()
        a.rfile, a.wfile = io.BytesIO(rumpf), io.BytesIO()
        a.send_response = lambda code, *_: codes.append(code)
        a.send_header = lambda *_: None
        a.end_headers = lambda: None
        a.do_POST()
        return codes[0], json.loads(a.wfile.getvalue())

    def fordere_an(self):
        return self.frage(self.modul.WEG_KOPPLUNG_ANFORDERN)

    def ungenutzt(self, wie_viele):
        """So viele Zahlen nacheinander, jede sobald es sie gibt, keine gebraucht."""
        for _ in range(wie_viele):
            self.uhr += kopplung.DROSSEL_HOECHSTENS_S
            assert self.fordere_an()[1]["neu"] is True

    def wartezeit(self) -> float:
        """Wie lange nach der letzten Zahl die nächste auf sich warten lässt."""
        return kopplung.naechste_anforderung_in(
            self.klasse.kopplung_angefordert_um, jetzt=self.klasse.kopplung_angefordert_um,
            drossel_s=kopplung.drossel_nach(self.klasse.kopplung_ungenutzt))


def test_nach_zehn_ungenutzten_waechst_die_wartezeit(modul, monkeypatch):
    r = _Rechner(modul, monkeypatch)
    for _ in range(9):                      # bis dahin bleibt es bei einer je 30 s
        assert r.fordere_an()[1]["neu"] is True
        r.uhr += 30
    assert r.fordere_an()[1]["neu"] is True
    r.uhr += kopplung.FRIST_ANGEFORDERT_S - 1
    assert r.fordere_an()[1]["neu"] is False
    assert len(r.gezeigt) == 10
    r.uhr += 1
    assert r.fordere_an()[1]["neu"] is True
    r.uhr += kopplung.FRIST_ANGEFORDERT_S
    code, antwort = r.fordere_an()          # die elfte ist abgelaufen, die zwölfte braucht länger
    assert code == 429 and antwort["warten_s"] == 300
    assert "5 Minuten" in antwort["satz"] and "neu starten" in antwort["satz"]
    assert len(r.gezeigt) == 11


def test_die_summe_der_zahlen_hat_eine_obergrenze(modul, monkeypatch):
    """Wer dreissig Tage lang jede Sekunde fragt, bekommt höchstens eine Zahl je Stunde."""
    zahlen, zeit = 0, 0.0
    while zeit < 30 * 86400:
        zahlen += 1
        zeit += kopplung.drossel_nach(zahlen)
    assert zahlen < 750
    assert zahlen * kopplung.VERSUCHE_ANGEFORDERT / 10 ** kopplung.PIN_STELLEN < 0.0025
    r = _Rechner(modul, monkeypatch)
    r.ungenutzt(40)
    assert r.wartezeit() == kopplung.DROSSEL_HOECHSTENS_S == 3600


def test_eine_gebrauchte_zahl_setzt_die_wartezeit_zurueck(modul, monkeypatch):
    r = _Rechner(modul, monkeypatch)
    r.ungenutzt(12)
    assert r.wartezeit() > kopplung.DROSSEL_ANGEFORDERT_S
    assert r.frage(modul.WEG_VERBINDEN, {"pin": "keine"})[0] == 403
    assert r.wartezeit() > kopplung.DROSSEL_ANGEFORDERT_S, "ein Fehlversuch ist kein Gebrauch"
    assert r.frage(modul.WEG_VERBINDEN, {"pin": r.gezeigt[-1]})[0] == 200
    assert r.wartezeit() == kopplung.DROSSEL_ANGEFORDERT_S


@pytest.mark.parametrize("vorher", [0, 12])
def test_die_zahl_des_besitzers_wird_nicht_verdraengt(modul, monkeypatch, vorher):
    r = _Rechner(modul, monkeypatch)
    r.ungenutzt(vorher)
    code, antwort = r.frage(modul.WEG_KOPPLUNG, angemeldet=True)
    assert code == 200, "der Besitzer wartet nie"
    zahl = antwort["zahl"]
    for _ in range(3):
        r.uhr += 30
        code, antwort = r.fordere_an()
        assert code == 429 and antwort["angezeigt"] is False and antwort["warten_s"] > 0
        assert zahl not in json.dumps(antwort)
        assert vorher == 0 or antwort["warten_s"] > kopplung.FRIST_ANGEFORDERT_S, "die längere Wartezeit zählt"
    assert len(r.gezeigt) == vorher
    assert r.frage(modul.WEG_VERBINDEN, {"pin": zahl})[1]["verbunden"] is True


def test_auch_die_zahl_vom_start_bleibt_und_danach_ist_wieder_frei(modul, monkeypatch):
    r = _Rechner(modul, monkeypatch, kopplung_offen=kopplung.eroeffne(jetzt=1000.0))
    code, antwort = r.fordere_an()
    assert code == 429 and antwort["warten_s"] == kopplung.FRIST_S
    r.uhr += kopplung.FRIST_S
    assert r.fordere_an()[1]["neu"] is True
