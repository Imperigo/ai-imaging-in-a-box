"""Koppeln mit einem Bild: der Link vom Heim-PC als QR-Code, bis er gebraucht oder abgelaufen ist (A1529).

Gefragt wird der echte Server, der echte Befehl in einem echten Fenster aus Zeichen und die echte Seite im
Browser. Was auf dem Bild steht, liest ein eigener Leser weiter unten: Er teilt keine Zeile mit dem
Kodierer und rechnet auch die Prüfbytes nach. Liegt ``zxing-cpp`` bereit, liest auch diese fremde Software;
eine Abhängigkeit ist sie nicht.
"""
from __future__ import annotations

import base64
import codecs
import contextlib
import fcntl
import http.client
import io
import json
import os
import pty
import re
import select
import shutil
import socket
import ssl
import struct
import subprocess
import sys
import termios
import threading
import time
from concurrent import futures
from pathlib import Path

import pytest

WURZEL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WURZEL / "src"))

from aiimaging import heimnetz, kopplung  # noqa: E402
from test_a0851_klick_zum_bild import browser  # noqa: E402, F401

KENNWORT = "kennwort-der-probe"
NAME = "heim-pc.beispiel.ts.net:8443"
ABDRUCK = "0f" * 32
MAC = WURZEL / "ipad/VisboxMac/Sources/VisboxMac/Start"
KERN = WURZEL / "ipad/Visbox.swiftpm/Kern"


# ================================================================== der zweite Leser

_LOG, _EXP = {}, []
_x = 1
for _i in range(255):
    _EXP.append(_x)
    _LOG[_x] = _i
    _x = (_x * 2) ^ (0x11D if _x > 127 else 0)

#: Aus der Tabelle der Norm (Stufe L): Blöcke als (wie viele, Bytes gesamt, davon Daten).
_TABELLE = {1: [(1, 26, 19)], 2: [(1, 44, 34)], 3: [(1, 70, 55)], 4: [(1, 100, 80)], 5: [(1, 134, 108)],
            6: [(2, 86, 68)], 7: [(2, 98, 78)], 8: [(2, 121, 97)], 9: [(2, 146, 116)],
            10: [(2, 86, 68), (2, 87, 69)], 11: [(4, 101, 81)], 12: [(2, 116, 92), (2, 117, 93)],
            13: [(4, 133, 107)], 14: [(3, 145, 115), (1, 146, 116)], 15: [(5, 109, 87), (1, 110, 88)]}
_MITTEN = {1: [], 2: [6, 18], 3: [6, 22], 4: [6, 26], 5: [6, 30], 6: [6, 34], 7: [6, 22, 38], 8: [6, 24, 42],
           9: [6, 26, 46], 10: [6, 28, 50], 11: [6, 30, 54], 12: [6, 32, 58], 13: [6, 34, 62],
           14: [6, 26, 46, 66], 15: [6, 26, 48, 70]}


def lies_bild(zeilen: list[str]) -> str:
    """Was auf dem QR-Code steht. Wirft, wenn ein Muster oder ein Prüfbyte nicht stimmt."""
    n = len(zeilen)
    fassung = (n - 17) // 4
    assert n == 17 + 4 * fassung and all(len(z) == n for z in zeilen)
    dunkel = [[c == "1" for c in z] for z in zeilen]
    sucher = ["1111111", "1000001", "1011101", "1011101", "1011101", "1000001", "1111111"]
    for y0, x0 in ((0, 0), (0, n - 7), (n - 7, 0)):
        assert [zeilen[y0 + i][x0:x0 + 7] for i in range(7)] == sucher
    fest = set()
    for y in range(n):
        for x in range(n):
            if (x < 9 and y < 9) or (x >= n - 8 and y < 9) or (x < 9 and y >= n - 8) or 6 in (x, y):
                fest.add((x, y))
            if fassung >= 7 and ((y < 6 and n - 11 <= x < n - 8) or (x < 6 and n - 11 <= y < n - 8)):
                fest.add((x, y))
    for mx in _MITTEN[fassung]:
        for my in _MITTEN[fassung]:
            if (mx, my) not in ((6, 6), (6, n - 7), (n - 7, 6)):
                assert zeilen[my][mx - 1:mx + 2] == "010"
                fest |= {(mx + a, my + b) for a in range(-2, 3) for b in range(-2, 3)}
    links = [(0, 8), (1, 8), (2, 8), (3, 8), (4, 8), (5, 8), (7, 8), (8, 8), (8, 7)] + \
            [(8, y) for y in (5, 4, 3, 2, 1, 0)]
    rechts = [(8, n - 1 - i) for i in range(7)] + [(n - 8 + i, 8) for i in range(8)]
    angaben = {int("".join("01"[dunkel[y][x]] for x, y in orte), 2) for orte in (links, rechts)}
    assert len(angaben) == 1, "die zwei Formatangaben widersprechen sich"
    ganz = angaben.pop() ^ 0b101010000010010
    rest = ganz
    for stelle in range(14, 9, -1):                  # teilt durch x^10+x^8+x^5+x^4+x^2+x+1 ohne Rest
        rest ^= 0b10100110111 << (stelle - 10) if rest >> stelle & 1 else 0
    assert rest == 0, "die Formatangabe trägt falsche Prüfbits"
    form = ganz >> 10
    assert form >> 3 == 1, "nicht Stufe L"
    regel = {0: lambda i, j: (i + j) % 2, 1: lambda i, j: i % 2, 2: lambda i, j: j % 3,
             3: lambda i, j: (i + j) % 3, 4: lambda i, j: (i // 2 + j // 3) % 2,
             5: lambda i, j: (i * j) % 2 + (i * j) % 3, 6: lambda i, j: ((i * j) % 2 + (i * j) % 3) % 2,
             7: lambda i, j: ((i + j) % 2 + (i * j) % 3) % 2}[form & 7]
    bits, hoch, x = [], True, n - 1
    while x > 0:
        if x == 6:
            x -= 1
        for y in (range(n - 1, -1, -1) if hoch else range(n)):
            bits += [dunkel[y][s] ^ (regel(y, s) == 0) for s in (x, x - 1) if (s, y) not in fest]
        hoch, x = not hoch, x - 2
    folge = [int("".join("01"[b] for b in bits[i:i + 8]), 2) for i in range(0, len(bits) - 7, 8)]
    laengen = [(g, d) for wie_viele, g, d in _TABELLE[fassung] for _ in range(wie_viele)]
    assert len(folge) == sum(g for g, _ in laengen)
    bloecke, quelle = [[] for _ in laengen], iter(folge)
    for i in range(max(d for _, d in laengen)):
        for b, (_, d) in zip(bloecke, laengen):
            if i < d:
                b.append(next(quelle))
    for _ in range(laengen[0][0] - laengen[0][1]):
        for b in bloecke:
            b.append(next(quelle))
    for b, (g, d) in zip(bloecke, laengen):
        for k in range(g - d):                       # jede Nullstelle muss null ergeben
            summe = 0
            for byte in b:
                summe = (_EXP[(_LOG[summe] + k) % 255] if summe else 0) ^ byte
            assert summe == 0, "ein Prüfbyte stimmt nicht"
    daten = "".join(format(byte, "08b") for b, (_, d) in zip(bloecke, laengen) for byte in b[:d])
    assert daten[:4] == "0100"
    breite = 8 if fassung < 10 else 16
    laenge = int(daten[4:4 + breite], 2)
    schluss = daten[4 + breite + 8 * laenge:]
    assert schluss == "0000" + ("1110110000010001" * len(daten))[:len(schluss) - 4], "die Füllbytes stimmen nicht"
    return bytes(int(daten[4 + breite + 8 * i:][:8], 2) for i in range(laenge)).decode()


def _link(schluessel="aB3-_" * 8 + "xyz", zusatz=""):
    return f"https://{NAME}/koppeln#{schluessel}{zusatz}"


@pytest.mark.parametrize("laenge", [1, 17, 18, 60, 107, 134, 155, 200, 230, 272, 322, 368, 426, 459, 520])
def test_das_bild_sagt_genau_den_text(laenge):
    text = (_link() * 6)[:laenge]
    assert lies_bild(kopplung.koppelbild(text)) == text


def test_ein_zu_langer_link_wird_gesagt_statt_gekuerzt():
    with pytest.raises(kopplung.KopplungError, match="zu lang"):
        kopplung.koppelbild("x" * 521)


@pytest.mark.parametrize("zusatz", ["", f"&zertifikat={ABDRUCK}"])
def test_auch_fremde_lesesoftware_liest_genau_den_link(zusatz):
    zxing = pytest.importorskip("zxingcpp", reason="zxing-cpp liegt nicht bereit; der eigene Leser las schon")
    from PIL import Image
    text = _link(zusatz=zusatz)
    bild = kopplung.koppelbild(text)
    n = len(bild) + 8
    flaeche = Image.new("L", (n, n), 255)
    for y, zeile in enumerate(bild):
        for x, c in enumerate(zeile):
            flaeche.putpixel((x + 4, y + 4), 0 if c == "1" else 255)
    assert [f.text for f in zxing.read_barcodes(flaeche.resize((n * 6, n * 6), 0))] == [text]


# ================================================================== der Dienst

@pytest.fixture(scope="module")
def modul():
    sys.path.insert(0, str(WURZEL / "oberflaeche"))
    try:
        import server
        return server
    finally:
        sys.path.remove(str(WURZEL / "oberflaeche"))


class _Dienst:
    def __init__(self, modul, datei):
        self.modul, self.datei = modul, datei
        self.server = modul.baue_server(anschluss=0, kennwort=KENNWORT)
        self.klasse, self.anschluss = self.server.RequestHandlerClass, self.server.server_address[1]
        self.wer = "Basic " + base64.b64encode(f"{modul.BENUTZER}:{KENNWORT}".encode()).decode()
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()

    def frage(self, weg, wunsch=None, *, angemeldet=False, methode="POST"):
        leitung = http.client.HTTPConnection("127.0.0.1", self.anschluss, timeout=10)
        try:
            leitung.request(methode, weg, None if methode == "GET" else json.dumps(wunsch or {}),
                            {"Authorization": self.wer} if angemeldet else {})
            antwort = leitung.getresponse()
            roh = antwort.read()
            return antwort.status, (json.loads(roh) if roh[:1] == b"{" else roh.decode())
        finally:
            leitung.close()

    def hole(self):
        code, antwort = self.frage(self.modul.WEG_KOPPLUNG, {"schluessel": True}, angemeldet=True)
        assert code == 200, antwort
        return antwort

    def verbinde(self, **womit):
        return self.frage(self.modul.WEG_VERBINDEN, womit)


@pytest.fixture
def dienst(modul, tmp_path):
    datei = tmp_path / "kennwort"
    datei.write_text(KENNWORT + "\n")
    d = _Dienst(modul, datei)
    yield d
    d.server.shutdown()
    d.server.server_close()


def _tailscale(monkeypatch, ort: Path, stand) -> None:
    """Ein ``tailscale`` im Suchpfad, das genau diese Auskunft gibt."""
    ort.mkdir(exist_ok=True)
    (ort / "auskunft.json").write_text(stand if isinstance(stand, str) else json.dumps(stand))
    programm = ort / "tailscale"
    programm.write_text(f'#!/bin/sh\n[ "$*" = "serve status --json" ] && cat "{ort}/auskunft.json"\n')
    programm.chmod(0o755)
    monkeypatch.setenv("PATH", f"{ort}{os.pathsep}{os.environ['PATH']}")


def _leitet_weiter(anschluss, *, ort=NAME, ziel="http://127.0.0.1:{}", https=True, wurzel="/"):
    return {"TCP": {ort.rpartition(":")[2]: {"HTTPS" if https else "HTTP": True}},
            "Web": {"anderer.beispiel.ts.net:443": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:1"}}},
                    ort: {"Handlers": {wurzel: {"Proxy": ziel.format(anschluss)}}}}}


@pytest.fixture
def daheim(dienst, monkeypatch, tmp_path):
    """Der Dienst hinter Tailscale Serve."""
    _tailscale(monkeypatch, tmp_path / "bin", _leitet_weiter(dienst.anschluss))
    return dienst


def test_die_antwort_traegt_den_ganzen_link_und_sein_bild(daheim):
    antwort = daheim.hole()
    assert antwort["link"] == f"https://{NAME}/koppeln#{antwort['schluessel']}"
    assert lies_bild(antwort["bild"]) == antwort["link"] and antwort["ohne_bild"] is None


@pytest.mark.parametrize("aenderung", [
    {"ziel": "http://127.0.0.1:1"}, {"ziel": "http://192.0.2.9:{}"}, {"https": False}, {"wurzel": "/anders"},
    {"ort": "böse name:8443"}, {"ziel": ""}])
def test_nur_eine_weiterleitung_zu_diesem_dienst_zaehlt(dienst, monkeypatch, tmp_path, aenderung):
    _tailscale(monkeypatch, tmp_path / "bin", _leitet_weiter(dienst.anschluss, **aenderung))
    antwort = dienst.hole()
    assert antwort["link"] is None and antwort["bild"] is None
    assert "Tailscale Serve" in antwort["ohne_bild"] and "--heimnetz" in antwort["ohne_bild"]


@pytest.mark.parametrize("auskunft", ["", "{}", "null", "[]", '{"Web": {"x": null}}', "kein json"])
def test_eine_unlesbare_auskunft_haelt_das_koppeln_nicht_auf(dienst, monkeypatch, tmp_path, auskunft):
    _tailscale(monkeypatch, tmp_path / "bin", auskunft)
    antwort = dienst.hole()
    assert antwort["link"] is None and dienst.verbinde(schluessel=antwort["schluessel"])[0] == 200


def test_im_heimnetz_steht_der_fingerabdruck_im_link(dienst, monkeypatch, tmp_path):
    dienst.klasse.zugang_im_heimnetz = {"adresse": "https://192.0.2.7:8732", "zertifikat_sha256": ABDRUCK}
    _tailscale(monkeypatch, tmp_path / "bin", "{}")
    antwort = dienst.hole()
    assert antwort["link"] == f"https://192.0.2.7:8732/koppeln#{antwort['schluessel']}&zertifikat={ABDRUCK}"
    assert lies_bild(antwort["bild"]) == antwort["link"]
    _tailscale(monkeypatch, tmp_path / "bin", _leitet_weiter(dienst.anschluss))
    assert dienst.hole()["link"].startswith(f"https://{NAME}/"), "über Tailscale geht vor"


def test_der_zuhoerer_im_heimnetz_hinterlegt_seine_adresse(modul, dienst, tmp_path):
    from aiimaging import heimnetz
    try:
        pem, schluessel, _ = heimnetz.zertifikat(tmp_path / "dienst", "Probe")
    except heimnetz.HeimnetzError as fehler:
        pytest.skip(str(fehler))
    zweiter = modul.baue_heimnetz_server(dienst.server, adresse="127.0.0.1", anschluss=0,
                                         zertifikat=pem, schluessel=schluessel)
    try:
        assert dienst.klasse.zugang_im_heimnetz == zweiter.heimnetz_zugang
        assert dienst.klasse.zugang_im_heimnetz["zertifikat_sha256"] == heimnetz.fingerabdruck(pem)
    finally:
        zweiter.server_close()


def test_der_heim_pc_nennt_adresse_und_zeichen_zum_vergleichen(daheim, monkeypatch, tmp_path):
    """Dieselben zwei Angaben stehen am Mac vor dem Klick. Über Tailscale bürgt der Name, dort gibt es kein
    eigenes Zertifikat und darum kein Zeichen."""
    antwort = daheim.hole()
    assert (antwort["rechner"], antwort["zeichen"]) == (NAME, None)
    _tailscale(monkeypatch, tmp_path / "bin", "{}")
    daheim.klasse.zugang_im_heimnetz = {"adresse": "https://192.0.2.7:8732", "zertifikat_sha256": ABDRUCK}
    antwort = daheim.hole()
    assert (antwort["rechner"], antwort["zeichen"]) == ("192.0.2.7:8732", heimnetz.zeichen(ABDRUCK))


def test_nach_dem_stand_fragt_nur_wer_angemeldet_ist(daheim):
    def stand(wert, **wie):
        return daheim.frage(daheim.modul.WEG_KOPPLUNG, {"stand": wert}, **wie)

    alt = daheim.hole()["schluessel"]
    assert stand(alt)[0] == 401
    assert stand(alt, angemeldet=True) == (200, {"stand": "offen"})
    neu = daheim.hole()["schluessel"]
    assert stand(alt, angemeldet=True)[1] == {"stand": "abgelaufen"}, "ein neuer ersetzt ihn"
    for unsinn in (None, 7, "", "ä", neu + "x"):
        assert stand(unsinn, angemeldet=True)[1] == {"stand": "abgelaufen"}
    assert daheim.verbinde(schluessel=neu)[0] == 200, "Fragen kostet nichts"
    assert stand(neu, angemeldet=True)[1] == {"stand": "verbraucht"}
    assert daheim.klasse.kopplung_offen is None, "die Frage öffnet keine Zahl"


# ================================================================== am Heim-PC, im Fenster

class _Fenster:
    """Der Befehl in einem echten Pseudo-Terminal."""

    def __init__(self, dienst, zeilen=60, spalten=100):
        self.meister, sklave = pty.openpty()
        self.groesse(zeilen, spalten)
        self.lauf = subprocess.Popen(
            [sys.executable, str(WURZEL / "oberflaeche/server.py"), "--koppel-link", "--kennwort-datei",
             str(dienst.datei), "--anschluss", str(dienst.anschluss)],
            stdin=sklave, stdout=sklave, stderr=sklave, env={**os.environ, "PYTHONIOENCODING": "utf-8"})
        os.close(sklave)
        self.text = ""
        # Fortlaufend: Ein Stück kann mitten in einem Zeichen enden.
        self.leser = codecs.getincrementaldecoder("utf-8")("ignore")

    def groesse(self, zeilen, spalten):
        fcntl.ioctl(self.meister, termios.TIOCSWINSZ, struct.pack("HHHH", zeilen, spalten, 0, 0))

    def bis(self, bedingung, frist=30.0):
        ende = time.monotonic() + frist
        while time.monotonic() < ende and not bedingung(self.text):
            if select.select([self.meister], [], [], 0.2)[0]:
                try:
                    self.text += self.leser.decode(os.read(self.meister, 65536))
                except OSError:                      # das andere Ende ist zu
                    break
        assert bedingung(self.text), self.text[-600:]
        return self.text

    def zu(self):
        if self.lauf.poll() is None:
            self.lauf.kill()
        self.lauf.wait(10)
        os.close(self.meister)


@pytest.fixture
def fenster(daheim):
    offen = []

    def oeffne(**wie):
        offen.append(_Fenster(daheim, **wie))
        return offen[-1]

    yield oeffne
    for f in offen:
        f.zu()


def _abgelesen(text: str) -> list[str]:
    """Die Punkte aus den Zeichen des letzten Bildes, ohne den Rand."""
    letztes = text.rpartition("\x1b[2J")[2]
    zeilen = re.findall(r"\x1b\[38;5;16;48;5;231m([ ▀▄█]+)\x1b\[0m", letztes)
    punkte = []
    for zeile in zeilen:
        punkte += ["".join("1" if c in "▀█" else "0" for c in zeile), "".join("1" if c in "▄█" else "0" for c in zeile)]
    assert punkte and all(set(z) == {"0"} for z in punkte[:4] + punkte[-4:]), "der helle Rand fehlt"
    assert all(z[:4] == z[-4:] == "0000" for z in punkte)
    kern = [z[4:-4] for z in punkte[4:]]
    return kern[:len(kern[0])]


_LINK = re.compile(r"https://\S+/koppeln#[\w-]{43}")


def _nachher(text: str) -> str:
    """Was auf dem ersten Blatt steht: Das zweite nimmt das Fenster mit seinem Inhalt weg."""
    return re.sub(r"\x1b\[\?1049h.*?\x1b\[\?1049l", "", text, flags=re.S)


def test_das_fenster_zeigt_den_link_als_bild_bis_er_gebraucht_ist(daheim, fenster, capfd):
    f = fenster()
    f.bis(lambda t: "Strg+C" in t)
    link = _LINK.search(f.text)[0]
    assert lies_bild(_abgelesen(f.text)) == link
    assert f"Heim-PC: {NAME}" in f.text
    schluessel = link.partition("#")[2]
    assert schluessel == daheim.klasse.schluessel_offen.wert and KENNWORT not in f.text
    assert f.lauf.poll() is None, "das Bild steht, solange der Link gilt"
    assert daheim.verbinde(schluessel=schluessel)[1]["kennwort"] == KENNWORT
    text = f.bis(lambda t: "Verbunden." in t, frist=10)
    assert f.lauf.wait(10) == 0
    assert schluessel not in _nachher(text) and "█" not in _nachher(text)
    aus = capfd.readouterr()
    assert schluessel not in aus.out + aus.err, "im Fenster des Dienstes steht er nie"


@pytest.mark.parametrize("wie", ["abgelaufen", "ersetzt"])
def test_das_bild_geht_auch_wenn_der_link_nicht_mehr_gilt(daheim, fenster, wie):
    f = fenster()
    f.bis(lambda t: "Strg+C" in t)
    if wie == "abgelaufen":
        daheim.klasse.schluessel_offen.faellig = time.monotonic()
    else:
        daheim.hole()
    text = f.bis(lambda t: "gilt nicht mehr" in t, frist=10)
    assert "█" not in _nachher(text) and not _LINK.search(_nachher(text))


def test_ohne_antwort_des_dienstes_nimmt_die_frist_das_bild_weg(modul, monkeypatch):
    """Auch wer den Dienst nicht mehr erreicht, sieht das Bild nicht länger, als der Link gilt."""
    uhr = [0.0]
    monkeypatch.setattr(modul.time, "monotonic", lambda: uhr[0])
    monkeypatch.setattr(modul.time, "sleep", lambda s: uhr.__setitem__(0, uhr[0] + s))
    monkeypatch.setattr(modul.os, "get_terminal_size", lambda *_: os.terminal_size((100, 60)))

    def schweigt():
        raise modul.FlaechenError("weg")

    schirm = io.StringIO()
    schirm.fileno = lambda: 1
    antwort = {"link": _link(), "bild": kopplung.koppelbild(_link()), "rechner": NAME,
               "zeichen": None, "gilt_noch_s": 300}
    assert "abgelaufen" in modul._zeige_koppelbild(antwort, schweigt, schirm)
    assert uhr[0] == 300 and schirm.getvalue().endswith("\x1b[?1049l")


def test_ein_zu_kleines_fenster_nennt_sein_mass_und_zeichnet_dann(fenster):
    f = fenster(zeilen=24, spalten=80)
    f.bis(lambda t: "Strg+C" in t)
    assert "█" not in f.text
    breite, hoehe = map(int, re.search(r"auf (\d+) mal (\d+) Zeichen", f.text).groups())
    f.groesse(hoehe, breite)
    f.bis(lambda t: "█" in t and t.endswith("Strg+C."), frist=10)
    assert lies_bild(_abgelesen(f.text)) == _LINK.search(f.text)[0]
    gezeigt = f.text.rpartition("\x1b[2J")[2].split("\r\n")
    ohne_farbe = [re.sub(r"\x1b\[[\d;]*[A-Za-z]", "", z) for z in gezeigt]
    assert sum(-(-max(1, len(z)) // breite) for z in ohne_farbe) <= hoehe, "nichts rollt oben hinaus"


def test_ohne_adresse_bleibt_der_weg_von_hand(dienst, monkeypatch, tmp_path, fenster):
    _tailscale(monkeypatch, tmp_path / "bin", "{}")
    f = fenster()
    text = f.bis(lambda t: "/koppeln#" in t)
    assert f.lauf.wait(10) == 0 and "Tailscale Serve" in text and "█" not in text


# ================================================================== in der angemeldeten Ansicht

@pytest.fixture
def seite(browser, daheim):
    tab, kennung = browser.neuer_tab()
    tab.fenster(900, 900)
    tab.rufe("Network.enable")
    tab.rufe("Network.setExtraHTTPHeaders", headers={"Authorization": daheim.wer})
    tab.gehe(f"http://127.0.0.1:{daheim.anschluss}/")
    tab.warte_auf("!!document.getElementById('koppeln')")
    yield tab
    browser.schliesse_tab(tab, kennung)


_PUNKTE = """(() => {
  const bild = document.querySelector('#koppelcode canvas');
  if (!bild) return null;
  const n = bild.width / 8, farben = bild.getContext('2d').getImageData(0, 0, bild.width, bild.width).data;
  return Array.from({length: n}, (_, y) => Array.from({length: n}, (_, x) =>
    farben[4 * ((8 * y + 4) * bild.width + 8 * x + 4)] < 128 ? '1' : '0').join(''));
})()"""


def _oeffne_bild(tab, daheim) -> str:
    tab.klicke("#koppeln")
    tab.warte_auf("!!document.querySelector('#koppelcode canvas')")
    punkte = tab.werte(_PUNKTE)
    assert all(set(z) == {"0"} for z in punkte[:4] + punkte[-4:])
    link = lies_bild([z[4:-4] for z in punkte[4:-4]])
    assert link == f"https://{NAME}/koppeln#{daheim.klasse.schluessel_offen.wert}"
    return link.partition("#")[2]


def _weg(tab, schluessel) -> bool:
    return (tab.werte(_PUNKTE) is None and tab.werte("document.getElementById('koppelcode').hidden")
            and schluessel not in tab.werte("document.documentElement.outerHTML")
            and tab.werte("koppeln") is None)


@pytest.mark.parametrize("wie, satz", [("gebraucht", "Verbunden"), ("abgelaufen", "gilt nicht mehr")])
def test_die_ansicht_zeigt_das_bild_bis_der_link_nicht_mehr_gilt(seite, daheim, wie, satz):
    schluessel = _oeffne_bild(seite, daheim)
    assert schluessel not in seite.werte("location.href")
    if wie == "gebraucht":
        assert daheim.verbinde(schluessel=schluessel)[0] == 200
    else:
        daheim.klasse.schluessel_offen.faellig = time.monotonic()
    seite.warte_auf(f"document.getElementById('koppelsatz').textContent.includes('{satz}')", frist=6)
    assert _weg(seite, schluessel)
    seite.klicke("#koppelneu")
    seite.warte_auf("!!document.querySelector('#koppelcode canvas')")
    assert daheim.klasse.schluessel_offen.wert != schluessel


def test_die_eigene_uhr_nimmt_das_bild_weg_wenn_der_dienst_schweigt(seite, daheim):
    schluessel = _oeffne_bild(seite, daheim)
    seite.werte("(() => { globalThis.fetch = () => new Promise(() => {}); koppeln.ende = performance.now(); })()")
    seite.warte_auf("document.getElementById('koppelsatz').textContent.includes('abgelaufen')", frist=6)
    assert _weg(seite, schluessel)


def test_die_ansicht_nennt_den_heim_pc_wie_der_mac(seite, daheim, monkeypatch, tmp_path):
    _oeffne_bild(seite, daheim)
    ort = "document.getElementById('koppelort').textContent"
    assert seite.werte(ort) == f"Heim-PC: {NAME}"
    _tailscale(monkeypatch, tmp_path / "bin", "{}")
    daheim.klasse.zugang_im_heimnetz = {"adresse": "https://192.0.2.7:8732", "zertifikat_sha256": ABDRUCK}
    seite.werte("document.getElementById('koppelneu').click()")
    seite.warte_auf(f"{ort}.includes('192.0.2.7')")
    assert seite.werte(ort) == f"Heim-PC: 192.0.2.7:8732, Zeichen {heimnetz.zeichen(ABDRUCK)}"
    seite.werte("document.getElementById('koppelzu').click()")
    seite.warte_auf(f"{ort} === ''")


def test_schliessen_nimmt_das_bild_weg(seite, daheim):
    schluessel = _oeffne_bild(seite, daheim)
    seite.klicke("#koppelzu")
    seite.warte_auf("!document.getElementById('koppelbild').open && koppeln === null")
    assert _weg(seite, schluessel)


def test_ohne_adresse_sagt_die_ansicht_was_fehlt(seite, daheim, monkeypatch, tmp_path):
    _tailscale(monkeypatch, tmp_path / "bin", "{}")
    seite.klicke("#koppeln")
    seite.warte_auf("document.getElementById('koppelsatz').textContent.includes('Tailscale Serve')")
    assert seite.werte(_PUNKTE) is None


def test_die_koppelseite_versteht_auch_den_link_aus_dem_heimnetz(browser, daheim):
    antwort = daheim.hole()
    tab, kennung = browser.neuer_tab()
    try:
        tab.fenster(800, 700)
        tab.gehe(f"http://127.0.0.1:{daheim.anschluss}{antwort['pfad']}&zertifikat={ABDRUCK}")
        tab.warte_auf("!!document.getElementById('zahl') && document.getElementById('zahl').hidden")
        assert "#" not in tab.werte("location.href")
        tab.klicke("#los")
        tab.warte_auf("document.getElementById('satz').className === 'gut'")
    finally:
        browser.schliesse_tab(tab, kennung)


# ================================================================== ist nichts offen (B3)

@pytest.mark.parametrize("womit", ["zahl", "schluessel"])
def test_ist_nichts_mehr_offen_weist_schon_die_tuer_ab(daheim, monkeypatch, capfd, womit):
    if womit == "zahl":
        wert = daheim.frage(daheim.modul.WEG_KOPPLUNG, angemeldet=True)[1]["zahl"]
        assert daheim.verbinde(pin=wert)[0] == 200
    else:
        assert daheim.verbinde(schluessel=daheim.hole()["schluessel"])[0] == 200
    monkeypatch.setattr(daheim.klasse, "_verbinden", lambda *_: pytest.fail("die Anfrage kam durch die Tür"))
    capfd.readouterr()
    for _ in range(40):
        code, antwort = daheim.verbinde(pin="123456")
        assert code == 403 and antwort["verbunden"] is False and "neue" in antwort["satz"].lower()
        assert daheim.verbinde(schluessel="x" * 43)[0] == 403
    aus = capfd.readouterr()
    zeilen = [z for z in (aus.out + aus.err).splitlines() if z.strip()]
    assert len(zeilen) == 1 and "Verbinden abgelehnt" in zeilen[0]


def test_nach_einer_minute_kommt_wieder_eine_zeile(daheim, capfd):
    daheim.verbinde(schluessel=daheim.hole()["schluessel"])
    for vergangen, zeilen in ((0, 1), (59, 0), (61, 1), (0, 0)):
        if daheim.klasse.nichts_offen_gemeldet_um is not None:
            daheim.klasse.nichts_offen_gemeldet_um = time.monotonic() - vergangen if vergangen else \
                daheim.klasse.nichts_offen_gemeldet_um
        capfd.readouterr()
        daheim.verbinde(pin="123456")
        assert capfd.readouterr().out.count("abgelehnt") == zeilen, vergangen


def test_war_nie_etwas_offen_bleibt_es_bei_der_anmeldung(dienst, capfd):
    assert dienst.verbinde(pin="123456")[0] == 401
    assert "abgelehnt" not in capfd.readouterr().out


@pytest.fixture
def heimnetz_tuer(modul, daheim, tmp_path):
    """Der verschlüsselte Zuhörer im Heimnetz, und wie man ihn fragt."""
    if shutil.which("openssl") is None:
        pytest.skip("openssl fehlt")
    pem, schluessel, _ = heimnetz.zertifikat(tmp_path / "zert", "Visbox")
    tuer = modul.baue_heimnetz_server(daheim.server, adresse="127.0.0.1", anschluss=0,
                                      zertifikat=pem, schluessel=schluessel)
    threading.Thread(target=tuer.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
    kontext = ssl.create_default_context(cafile=pem)
    kontext.check_hostname = False

    def oeffne():
        roh = socket.create_connection(tuer.server_address[:2], timeout=10)
        roh.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        return kontext.wrap_socket(roh)
    yield oeffne
    tuer.shutdown()
    tuer.server_close()


def _kopf(modul, laenge) -> bytes:
    return f"POST {modul.WEG_VERBINDEN} HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Length: {laenge}\r\n\r\n".encode()


@pytest.mark.parametrize("vorher, code", [("link", b"403"), ("zahl", b"403"), ("nie", b"401")])
def test_die_absage_kommt_an_auch_wenn_kopf_und_rumpf_getrennt_kommen(
        modul, daheim, heimnetz_tuer, vorher, code):
    """Schlösse der Server mit ungelesenem Rumpf, verwürfe das Betriebssystem die Antwort. Apples
    Netzschicht sendet beides wahrscheinlich getrennt."""
    if vorher == "link":
        assert daheim.verbinde(schluessel=daheim.hole()["schluessel"])[0] == 200
    if vorher == "zahl":
        daheim.klasse.kopplung_offen = kopplung.eroeffne()
        kopplung.schliesse(daheim.klasse.kopplung_offen)
    rumpf, gut = json.dumps({"schluessel": "x" * 43}).encode(), 0
    for _ in range(150):
        with heimnetz_tuer() as leitung, contextlib.suppress(OSError):
            leitung.sendall(_kopf(modul, len(rumpf)))
            time.sleep(0.004)
            leitung.sendall(rumpf)
            antwort = b""
            while stueck := leitung.recv(65536):
                antwort += stueck
            gut += antwort.split(b" ")[1] == code and antwort.endswith(b"}")
    assert gut == 150


@pytest.mark.parametrize("wie", ["zu-gross", "nie-fertig"])
def test_ein_rumpf_ohne_ende_haelt_nach_der_absage_niemanden_auf(modul, daheim, heimnetz_tuer, wie):
    assert daheim.verbinde(schluessel=daheim.hole()["schluessel"])[0] == 200
    with heimnetz_tuer() as leitung:
        beginn, gesendet = time.monotonic(), 0
        leitung.sendall(_kopf(modul, 10 ** 10))
        with contextlib.suppress(OSError):
            while time.monotonic() - beginn < 8:
                if wie == "zu-gross":
                    gesendet += leitung.send(b"x" * 65536)
                    continue
                leitung.sendall(b"x")
                time.sleep(0.1)
                frage = time.monotonic()
                assert daheim.frage("/api/fortschritt", methode="GET", angemeldet=True)[0] == 200
                assert time.monotonic() - frage < 1
        assert time.monotonic() - beginn < 4, "der Server schliesst von sich aus"
        assert gesendet < 20 * 2 ** 20


def test_eine_absage_zaehlt_nicht_als_draengeln(modul, daheim, monkeypatch):
    """Sonst sperrte ein altes Gerät den Besitzer an derselben Adresse aus (A1571)."""
    assert daheim.verbinde(schluessel=daheim.hole()["schluessel"])[0] == 200
    ende = time.monotonic() + 5
    while daheim.server.leitungen._plaetze and time.monotonic() < ende:
        time.sleep(0.01)                             # sonst zählt noch eine Verbindung von oben mit
    assert not daheim.server.leitungen._plaetze
    gegangen = []
    monkeypatch.setattr(modul._Leitungen, "_merke", lambda _, platz: gegangen.append(platz.beantwortet))
    assert daheim.verbinde(schluessel="x" * 43)[0] == 403
    ende = time.monotonic() + 5
    while not gegangen and time.monotonic() < ende:
        time.sleep(0.01)
    assert gegangen == [True]


def test_ein_haengendes_tailscale_haelt_keine_andere_anfrage_auf(daheim, monkeypatch, tmp_path):
    programm = tmp_path / "bin" / "tailscale"
    programm.write_text(f"#!/bin/sh\ntouch {tmp_path}/laeuft\nexec sleep 2\n")
    with futures.ThreadPoolExecutor(1) as nebenher:
        link = nebenher.submit(daheim.hole)
        while not (tmp_path / "laeuft").exists():
            time.sleep(0.01)
        beginn = time.monotonic()
        assert daheim.frage("/api/fortschritt", methode="GET", angemeldet=True)[0] == 200
        assert time.monotonic() - beginn < 1
        assert not link.done() and link.result()["link"] is None


def test_nach_dem_abweisen_oeffnet_ein_neuer_link_wieder(daheim):
    daheim.verbinde(schluessel=daheim.hole()["schluessel"])
    assert daheim.verbinde(pin="123456")[0] == 403
    assert daheim.verbinde(schluessel=daheim.hole()["schluessel"])[1]["verbunden"] is True


# ================================================================== die Mac-App und das Handbuch
#
# DEN KERN PRÜFT ``HeimkopplungTests.swift`` (``swift test``, auch unter Linux). Hier steht, was beide
# Seiten gleich wissen müssen und was die App selbst nicht tun darf; ein Mac führt sie aus, nicht diese Probe.

def _swift(ort: Path) -> str:
    return re.sub(r"(?m)^\s*//.*$", "", ort.read_text(encoding="utf-8"))


def test_der_mac_erwartet_genau_den_link_den_der_heim_pc_baut(modul, daheim):
    kern = _swift(KERN / "Heimkopplung.swift")
    antwort = daheim.hole()
    assert f'teile.path == "{modul.WEG_KOPPELN}"' in kern
    assert f"schluessel.count == {len(antwort['schluessel'])}" in kern
    erlaubt = set(re.search(r'let erlaubt = Set\("([^"]+)"\)', kern)[1])
    assert set(antwort["schluessel"]) <= erlaubt and len(erlaubt) == 64
    assert 'let name = "zertifikat="' in kern


def test_der_mac_nimmt_text_und_bild_und_zeigt_den_schluessel_nie():
    blatt = _swift(MAC / "Koppeln.swift")
    assert "NSImage(pasteboard:" in blatt and "forType: .string" in blatt and "CIDetectorTypeQRCode" in blatt
    assert "richteEin(zugang: zugang)" in blatt.partition("func koppeln(mit link")[2].partition("private var")[0]
    for datei in ("Koppeln.swift", "Heimsucher.swift", "Heimvertrauen.swift"):
        text = _swift(MAC / datei)
        assert not re.search(r"\b[lL]ink\??\.schluessel", text), datei
        assert not re.search(r"\b(print|NSLog|os_log|Logger)\(", text), datei
    assert "UserDefaults" not in blatt


def test_der_mac_schickt_den_schluessel_nur_ueber_die_eigene_gepruefte_leitung():
    """Die Leitung der Suche nimmt im WLAN jedes Zertifikat an. Mit ihr ginge der Schlüssel an jeden."""
    sucher = _swift(MAC / "Heimsucher.swift")
    weg = sucher.partition("func verbinde(_ link: Koppellink)")[2].partition("private enum")[0]
    assert "Linklotse(link)" in weg and "delegate: linklotse" in weg and "ueber: eigene" in weg
    lotse = _swift(MAC / "Heimvertrauen.swift").partition("final class Linklotse")[2].partition("final class")[0]
    assert re.search(r"case \.passtNicht: return \(\.cancelAuthenticationChallenge", lotse)
    assert "URLSessionTaskDelegate" in lotse, "sonst ruft niemand die Umleitung ab"
    assert re.search(r"willPerformHTTPRedirection.*?completionHandler\(nil\)", lotse, re.S)
    assert "completionHandler(request)" not in lotse


def test_der_mac_nennt_vor_dem_klick_adresse_und_zeichen():
    """Mit denselben Worten wie die angemeldete Seite."""
    blatt = _swift(MAC / "Koppeln.swift")
    assert "link.kennung" in blatt
    kern = _swift(KERN / "Heimkopplung.swift")
    assert '"Heim-PC: \\(ziel)"' in kern and '", Zeichen \\(Fingerabdruck.zeichen($0))"' in kern


def test_das_handbuch_nennt_den_weg_und_die_stoerung():
    text = (WURZEL / "betrieb/README.md").read_text(encoding="utf-8")
    assert "je 30 Sekunden" not in text
    abschnitt = text.partition("### Koppeln mit einem Bild")[2].partition("\n### ")[0]
    for wort in ("--koppel-link", "Gerät koppeln", "Link oder Bild einfügen", "Wenn es klemmt", "tailscale serve status"):
        assert wort in abschnitt, wort
