"""Ein selbst gesetztes Kennwort unter zwölf Zeichen kommt nicht ins Netz (A1642).

Gestartet wird der echte Befehl in einem eigenen Prozess, und gefragt wird, ob er wirklich hört.
"""
from __future__ import annotations

import base64
import os
import re
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

SERVER = Path(__file__).resolve().parents[1] / "oberflaeche" / "server.py"
KURZ, GRENZE, LANG = "sommer-2026", "sommer-2026!", "ein-langer-satz-zum-merken"      # 11, 12 und 26 Zeichen
GRUND = "weniger als zwölf Zeichen"


@pytest.fixture(scope="module")
def modul():
    sys.path.insert(0, str(SERVER.parents[1]))
    from oberflaeche import server
    return server


class _Start:
    """Der Befehl in einem eigenen Prozess, bis er hört oder endet."""

    def __init__(self, tmp_path, *schalter):
        self.ausgabe = tmp_path / f"ausgabe-{time.monotonic_ns()}"
        with self.ausgabe.open("wb") as ziel:
            self.lauf = subprocess.Popen([sys.executable, str(SERVER), "--anschluss", "0", *schalter],
                                         stdout=ziel, stderr=subprocess.STDOUT, cwd=tmp_path,
                                         env={**os.environ, "PYTHONUNBUFFERED": "1", "HOME": str(tmp_path)})
        ende = time.monotonic() + 30
        while time.monotonic() < ende and self.lauf.poll() is None and not self.anschluss:
            time.sleep(0.05)
        time.sleep(0.5)                                  # auch die Zeilen nach der ersten

    @property
    def text(self) -> str:
        return self.ausgabe.read_text("utf-8")

    @property
    def anschluss(self):
        fund = re.search(r"http://[^\s:/]+:(\d+)", self.text) or re.search(r"Anschluss (\d+)", self.text)
        return fund and int(fund[1])

    def anmelden(self, kennwort) -> int:
        wer = base64.b64encode(f"visbox:{kennwort}".encode()).decode()
        frage = urllib.request.Request(f"http://127.0.0.1:{self.anschluss}/api/fortschritt",
                                       headers={"Authorization": f"Basic {wer}"})
        try:
            return urllib.request.urlopen(frage, timeout=5).status
        except urllib.error.HTTPError as fehler:
            return fehler.code

    def zu(self):
        if self.lauf.poll() is None:
            self.lauf.send_signal(signal.SIGINT)
            try:
                self.lauf.wait(10)
            except subprocess.TimeoutExpired:
                self.lauf.kill()
                self.lauf.wait()


@pytest.fixture
def starte(tmp_path):
    offen = []

    def los(*schalter):
        offen.append(_Start(tmp_path, *schalter))
        return offen[-1]

    yield los
    for s in offen:
        s.zu()


@pytest.fixture(params=["schalter", "datei"])
def womit(request, tmp_path):
    """Beide Wege, ein Kennwort zu setzen. Eine Umgebungsvariable dafür gibt es nicht."""
    def schalter(kennwort):
        if request.param == "schalter":
            return ["--kennwort", kennwort]
        (tmp_path / "kennwort").write_text(kennwort + "\n", encoding="utf-8")
        return ["--kennwort-datei", str(tmp_path / "kennwort")]

    schalter.weg = "--kennwort-erzeugen" if request.param == "schalter" else "--kennwort-erneuern"
    return schalter


@pytest.mark.parametrize("netz", [["--im-heimnetz"], ["--adresse", "0.0.0.0"], ["--adresse", ""]],
                         ids=["im-heimnetz", "adresse", "leere-adresse"])
def test_im_netz_startet_er_mit_einem_kurzen_kennwort_nicht(starte, womit, netz):
    s = starte(*netz, *womit(KURZ))
    assert s.lauf.poll() == 2, s.text
    zeilen = s.text.strip().splitlines()
    assert len(zeilen) == 1 and GRUND in zeilen[0] and womit.weg in zeilen[0]
    assert KURZ not in s.text


def test_auch_der_verschluesselte_zuhoerer_nimmt_es_nicht(starte, tmp_path):
    datei = tmp_path / "dienst" / "kennwort"
    datei.parent.mkdir()
    datei.write_text(KURZ + "\n")
    s = starte("--kennwort-datei", str(datei), "--heimnetz")
    assert s.lauf.poll() == 2 and GRUND in s.text and "--kennwort-erneuern" in s.text and KURZ not in s.text
    assert [p.name for p in datei.parent.iterdir()] == ["kennwort"], "kein Zertifikat, kein Gerätebuch"


@pytest.mark.parametrize("womit_gefuellt", [" " * 8, "\t\t\t"])
def test_leerzeichen_am_rand_machen_es_nicht_laenger(starte, womit_gefuellt):
    s = starte("--im-heimnetz", "--kennwort", womit_gefuellt + "sommer" + womit_gefuellt)
    assert s.lauf.poll() == 2 and GRUND in s.text


def test_auf_dem_eigenen_rechner_startet_er_und_warnt(starte, womit):
    s = starte(*womit(KURZ))
    assert s.lauf.poll() is None and s.anmelden(KURZ) == 200 and s.anmelden("falsch") == 401
    warnung = [z for z in s.text.splitlines() if GRUND in z]
    assert len(warnung) == 1 and "ACHTUNG" in warnung[0] and womit.weg in warnung[0]
    assert "Tailscale Serve" in warnung[0] and KURZ not in s.text


@pytest.mark.parametrize("netz", [[], ["--im-heimnetz"]], ids=["eigener-rechner", "netz"])
@pytest.mark.parametrize("kennwort", [GRENZE, LANG])
def test_ab_zwoelf_zeichen_geht_es_wie_bisher(starte, womit, kennwort, netz):
    s = starte(*netz, *womit(kennwort))
    assert s.lauf.poll() is None, s.text
    assert s.anmelden(kennwort) == 200 and GRUND not in s.text and kennwort not in s.text


@pytest.mark.parametrize("netz", [[], ["--im-heimnetz"]], ids=["eigener-rechner", "netz"])
def test_ein_erzeugtes_kennwort_steht_wie_bisher_im_fenster(starte, netz):
    s = starte("--kennwort-erzeugen", *netz)
    kennwort = re.search(r"Kennwort (\S{32})\s", s.text)[1]
    assert s.anmelden(kennwort) == 200 and GRUND not in s.text


def test_eine_neue_kennwortdatei_geht_auch_im_netz(starte, tmp_path):
    s = starte("--im-heimnetz", "--kennwort-datei", str(tmp_path / "neu"))
    kennwort = (tmp_path / "neu").read_text().strip()
    assert s.anmelden(kennwort) == 200 and kennwort not in s.text and GRUND not in s.text


def test_der_genannte_weg_fuehrt_wirklich_zu_einem_sicheren_kennwort(starte, tmp_path):
    datei = tmp_path / "kennwort"
    datei.write_text(KURZ + "\n")
    befehl = ["--im-heimnetz", "--kennwort-datei", str(datei)]
    assert starte(*befehl).lauf.poll() == 2
    erneuert = starte(*befehl, "--kennwort-erneuern")
    assert erneuert.lauf.wait(10) == 0
    s = starte(*befehl)
    assert s.anmelden(datei.read_text().strip()) == 200 and s.anmelden(KURZ) == 401


@pytest.mark.parametrize("adresse, eigener", [
    ("127.0.0.1", True), ("127.0.0.2", True), ("localhost", True), ("::1", True), ("0.0.0.0", False), ("", False),
    ("::", False), ("192.168.1.20", False), ("127.0.0.1.beispiel.ch", False), ("heim-pc", False), ("100.64.0.1", False)])
def test_was_nur_dieser_rechner_ist(modul, adresse, eigener):
    assert modul.nur_dieser_rechner(adresse) is eigener


def test_wer_den_dienst_selbst_baut_kommt_nicht_daran_vorbei(modul, tmp_path):
    for in_datei, weg in ((False, "--kennwort-erzeugen"), (True, "--kennwort-erneuern")):
        with pytest.raises(modul.FlaechenError, match=weg):
            modul.baue_server(adresse="0.0.0.0", anschluss=0, kennwort=KURZ, kennwort_in_datei=in_datei)
    haupt = modul.baue_server(anschluss=0, kennwort=KURZ)
    try:
        with pytest.raises(modul.FlaechenError, match=GRUND):
            modul.baue_heimnetz_server(haupt, adresse="192.0.2.7", anschluss=0, zertifikat="x", schluessel="x")
    finally:
        haupt.server_close()
