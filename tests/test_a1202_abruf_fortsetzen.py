"""A1202 «Abruf setzt fort»: ein abgebrochener Abruf lädt nur den Rest, der erste Start fragt.

Kein Netz ausser 127.0.0.1. Der Stellvertreter kann Teilanfragen (``Range``) wie die echte Quelle und
schreibt jeden Range-Kopf mit; was «nur der Rest» heisst, ist darum gemessen. Der erste Start läuft als
eigener Prozess an einem echten Terminal (``pty``), so wie ihn ein Mensch sieht.
"""
from __future__ import annotations

import dataclasses
import hashlib
import http.server
import json
import os
import re
import select
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

import pytest

from aiimaging import gewichte_abruf as ga
from aiimaging import start

WURZEL = Path(__file__).resolve().parents[1]
TIEFE = "depth-anything-v2-small"
BILD = "z-image-turbo"
INHALT = bytes(range(256)) * 12_000          # rund 3 MB
MB = 1 << 20


# ------------------------------------------------------------------ der Stellvertreter

class Quelle:
    """Wie die echte Quelle: gibt ganze Dateien oder ab ``Range`` den Rest. ``antwort`` ändert das je Probe."""

    def __init__(self):
        self.anfragen, self.inhalte, self.antwort, self.gesendet = [], {}, None, 0
        quelle = self

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                self.bereich = self.headers.get("Range")
                quelle.anfragen.append((self.path, self.bereich))
                self.daten = quelle.inhalte.get(self.path)
                if self.daten is None:
                    self.send_error(404)
                elif not (quelle.antwort and quelle.antwort(self)):
                    self.gib()

            def ab(self):
                return int(re.fullmatch(r"bytes=(\d+)-", self.bereich).group(1)) if self.bereich else 0

            def gib(self, bis=None):
                """Die Antwort nach der Regel; ``bis`` bricht nach so vielen Bytes der Datei ab."""
                ab, ganz = self.ab(), len(self.daten)
                if ab >= ganz:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{ganz}")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return True
                self.send_response(206 if self.bereich else 200)
                if self.bereich:
                    self.send_header("Content-Range", f"bytes {ab}-{ganz - 1}/{ganz}")
                self.send_header("Content-Length", str(ganz - ab))
                self.end_headers()
                rest = self.daten[ab:ganz if bis is None else bis]
                self.close_connection = True
                try:
                    self.wfile.write(rest)
                    self.wfile.flush()
                    quelle.gesendet += len(rest)
                except OSError:                # der Abruf legte auf, weil er das nicht brauchen kann
                    pass
                return True

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.server.daemon_threads = True
        self.basis = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, args=(0.02,), daemon=True).start()

    def zu(self):
        self.server.shutdown()
        self.server.server_close()


class Buehne:
    def __init__(self, tmp_path):
        self.quelle, self.ordner, self.aus = Quelle(), tmp_path / "modelle", []
        self.netz = ga.Netz(basis=self.quelle.basis, schema="http")
        self.gewichte = tuple(self.klein(g) for g in ga.GEWICHTE)

    def klein(self, g, inhalt=INHALT):
        dateien = []
        for n, pfad in enumerate(("model_index.json", "transformer/teil-1.safetensors",
                                  "vae/teil-2.safetensors") if len(g.dateien) > 5 else ("model.safetensors",)):
            daten = b'{"n": %d}' % n if pfad.endswith(".json") else inhalt + f"{g.schluessel}{n}".encode()
            self.quelle.inhalte[f"/{g.quelle}/resolve/{g.revision}/{pfad}"] = daten
            dateien.append(ga.Datei(pfad, hashlib.sha256(daten).hexdigest(), len(daten)))
        return dataclasses.replace(g, dateien=tuple(dateien))

    def eintrag(self, schluessel):
        return next(g for g in self.gewichte if g.schluessel == schluessel)

    def lauf(self, wahl=TIEFE, antworten=("ja",), **kw):
        rest, self.aus, self.quelle.anfragen = list(antworten), [], []

        def frage(text):
            self.aus.append(text)
            return rest.pop(0) if rest else ""
        return ga.abruf([wahl] if isinstance(wahl, str) else wahl,
                        **{"modellordner": self.ordner, "netz": self.netz, "gewichte": self.gewichte,
                           "frage": frage, "sag": self.aus.append, **kw})

    @property
    def text(self):
        return "\n".join(self.aus)

    @property
    def bereiche(self):
        return [b for _, b in self.quelle.anfragen]

    def halb(self, datei="model.safetensors", bis=None):
        """Ab jetzt bricht die Quelle bei ``datei`` nach ``bis`` Bytes ab (Vorgabe: Hälfte)."""
        def antwort(h):
            if h.path.endswith(datei):
                return h.gib(len(h.daten) // 2 if bis is None else bis)
            return False
        self.quelle.antwort = antwort

    def dateien(self):
        return sorted(str(p.relative_to(self.ordner)) for p in self.ordner.rglob("*") if not p.is_dir())

    def richtig(self, schluessel):
        g = self.eintrag(schluessel)
        return all(hashlib.sha256((self.ordner / schluessel / d.pfad).read_bytes()).hexdigest() == d.sha256
                   for d in g.dateien)


@pytest.fixture
def buehne(tmp_path, monkeypatch):
    monkeypatch.setattr(ga, "STUECK", 64 * 1024, raising=False)    # kleine Dateien statt 64 MB
    b = Buehne(tmp_path)
    yield b
    b.quelle.zu()


# ------------------------------------------------------------------ Satz 1: nur der Rest

def test_satz1_die_zweite_anfrage_verlangt_nur_den_rest(buehne):
    ganz = buehne.eintrag(TIEFE).groesse
    buehne.halb()
    assert buehne.lauf() == 3
    assert buehne.bereiche == [None]
    buehne.quelle.antwort, buehne.quelle.gesendet = None, 0
    assert buehne.lauf() == 0
    assert buehne.bereiche == [f"bytes={ganz // 2}-"]
    assert buehne.quelle.gesendet == ganz - ganz // 2
    assert buehne.dateien() == [f"{TIEFE}/model.safetensors"] and buehne.richtig(TIEFE)


def test_satz1_mit_der_echten_stueckgroesse(tmp_path):
    """Ohne verkleinerte Vorgabe: 150 MB, Abbruch bei 100 MB, der Rest sind 50 MB."""
    b = Buehne(tmp_path)
    try:
        g = b.klein(b.eintrag(TIEFE), bytes(150 * MB))
        b.gewichte = (g,)
        b.halb(bis=100 * MB)
        assert b.lauf() == 3
        b.quelle.antwort = None
        assert b.lauf() == 0
        assert b.bereiche == [f"bytes={100 * MB}-"] and b.richtig(TIEFE)
    finally:
        b.quelle.zu()


def test_satz1_fertige_dateien_eines_gewichts_werden_nicht_noch_einmal_geholt(buehne):
    buehne.halb("teil-2.safetensors")
    assert buehne.lauf(BILD) == 3
    assert not (buehne.ordner / BILD).exists()
    buehne.quelle.antwort = None
    assert buehne.lauf(BILD) == 0
    assert [p.rsplit("/", 1)[1] for p, _ in buehne.quelle.anfragen] == ["teil-2.safetensors"]
    assert buehne.bereiche[0].startswith("bytes=") and buehne.richtig(BILD)


def test_mehrere_abbrueche_hintereinander(buehne):
    ganz = buehne.eintrag(TIEFE).groesse
    for n in range(1, 5):
        buehne.halb(bis=ganz * n // 5)
        assert buehne.lauf() == 3
    buehne.quelle.antwort = None
    assert buehne.lauf() == 0 and buehne.bereiche == [f"bytes={ganz * 4 // 5}-"] and buehne.richtig(TIEFE)


def test_der_nutzer_liest_vorher_was_schon_da_ist_und_wo_es_weitergeht(buehne):
    buehne.halb()
    buehne.lauf()
    assert "setzt dort fort" in buehne.text and ga.WERKSTATT in buehne.text
    buehne.quelle.antwort = None
    buehne.lauf(antworten=["nein"])
    assert buehne.quelle.anfragen == []                    # auch das Fortsetzen braucht ein Ja
    assert re.search(r"Depth Anything V2 Small ist angefangen: 1 von 3 MB", buehne.text), buehne.text
    buehne.lauf()
    prozent = [int(x) for x in re.findall(r"(\d+) % \(", buehne.text)]
    assert prozent == sorted(prozent) and prozent[-1] == 100, buehne.text
    assert "lädt nur den Rest" in buehne.text


def test_ein_nein_laesst_das_angefangene_liegen(buehne):
    buehne.halb()
    buehne.lauf()
    vorher = buehne.dateien()
    assert vorher and buehne.lauf(antworten=["nein"]) == 0 and buehne.dateien() == vorher


def test_ein_anderes_gewicht_holen_laesst_das_angefangene_liegen(buehne):
    buehne.halb()
    buehne.lauf()
    buehne.quelle.antwort = None
    assert buehne.lauf("siglip2-base") == 0
    assert buehne.lauf() == 0 and buehne.bereiche[0] is not None


# ------------------------------------------------------------------ die Quelle spielt nicht mit

def test_kann_die_quelle_keine_teilanfragen_beginnt_die_datei_neu_mit_satz(buehne):
    buehne.halb()
    buehne.lauf()

    def ohne_range(h):
        h.bereich = None
        return h.gib()
    buehne.quelle.antwort = ohne_range
    assert buehne.lauf() == 0 and buehne.richtig(TIEFE)
    assert [b is None for b in buehne.bereiche] == [False, True] and "beginnt von vorne" in buehne.text


def test_geaenderte_datei_gleicher_groesse_wird_nie_zusammengesetzt(buehne):
    """Halb alt, halb neu: Die Prüfsumme sieht es. Die Datei beginnt einmal neu und wird dann abgelehnt."""
    buehne.halb()
    buehne.lauf()
    buehne.quelle.antwort = None
    for p in buehne.quelle.inhalte:
        if "Depth" in p:
            buehne.quelle.inhalte[p] = b"N" * len(buehne.quelle.inhalte[p])
    assert buehne.lauf() == 3
    assert [b is None for b in buehne.bereiche] == [False, True]
    assert buehne.dateien() == [] and "Prüfsumme stimmt nicht" in buehne.text
    assert "hat die Quelle die Datei geändert" in " ".join(buehne.text.split())


@pytest.mark.parametrize("neu", [INHALT[:1000], INHALT * 2], ids=["kleiner", "grösser"])
def test_geaenderte_datei_anderer_groesse(buehne, neu):
    buehne.halb()
    buehne.lauf()
    buehne.quelle.antwort = None
    for p in buehne.quelle.inhalte:
        if "Depth" in p:
            buehne.quelle.inhalte[p] = neu
    assert buehne.lauf() == 3
    assert buehne.bereiche[0] is not None and buehne.bereiche[1:] == [None]
    assert not (buehne.ordner / TIEFE).exists() and "Nächster Schritt" in buehne.text


@pytest.mark.parametrize("kopf", [None, "bytes 0-99/100", "bytes x-y/z", "bytes 5-9/*", "Unsinn"])
def test_falscher_bereich_in_der_antwort_wird_nicht_angehaengt(buehne, kopf):
    buehne.halb()
    buehne.lauf()

    def falsch(h):
        if not h.bereich:
            return False
        h.send_response(206)
        if kopf:
            h.send_header("Content-Range", kopf)
        h.send_header("Content-Length", "5")
        h.end_headers()
        h.wfile.write(b"12345")
        h.close_connection = True
        return True
    buehne.quelle.antwort = falsch
    assert buehne.lauf() == 0 and buehne.richtig(TIEFE)
    assert buehne.bereiche[1:] == [None]


def test_eine_neue_visbox_mit_anderer_pruefsumme_benutzt_das_alte_stueck_nicht(buehne):
    buehne.halb()
    buehne.lauf()
    buehne.quelle.antwort = None
    buehne.gewichte = tuple(buehne.klein(g, INHALT[::-1]) if g.schluessel == TIEFE else g for g in buehne.gewichte)
    assert buehne.lauf() == 0 and buehne.bereiche == [None] and buehne.richtig(TIEFE)


# ------------------------------------------------------------------ Stromausfall und beschädigte Reste

def _teil(buehne):
    return next(buehne.ordner.rglob("*.teil"))


def test_stromausfall_was_nicht_gesichert_war_zaehlt_nicht(buehne):
    """Nach einem Stromausfall kann das Ende der Datei aus Nullen bestehen. Der Stand sagt, bis wo sie gilt."""
    buehne.halb()
    buehne.lauf()
    teil = _teil(buehne)
    stand = teil.stat().st_size
    with open(teil, "ab") as o:
        o.write(bytes(700_000))
    buehne.quelle.antwort = None
    assert buehne.lauf() == 0
    assert buehne.bereiche == [f"bytes={stand}-"] and buehne.richtig(TIEFE)


@pytest.mark.parametrize("schaden", ["loch", "kuerzer", "stand weg", "stand leer", "stand unsinn", "stand riesig",
                                     "teil weg", "teil ist ordner", "teil ist verweis"])
def test_beschaedigter_rest_endet_immer_mit_der_richtigen_datei(buehne, tmp_path, schaden):
    buehne.halb()
    buehne.lauf()
    teil = _teil(buehne)
    stand = teil.with_name(teil.name.removesuffix(".teil") + ".stand")
    assert stand.is_file()
    fremd = tmp_path / "fremd.bin"
    fremd.write_bytes(teil.read_bytes())       # so echt, dass nur die Verweisprobe ihn schützt
    if schaden == "loch":
        with open(teil, "r+b") as o:
            o.seek(5000)
            o.write(bytes(4096))
    elif schaden == "kuerzer":
        os.truncate(teil, 1000)
    elif schaden == "stand weg":
        stand.unlink()
    elif schaden == "stand leer":
        stand.write_text("")
    elif schaden == "stand unsinn":
        stand.write_bytes(b"\xff\xfe\x00 -5")
    elif schaden == "stand riesig":
        stand.write_text(stand.read_text().split()[0] + " " + "9" * 5000)
    elif schaden == "teil weg":
        teil.unlink()
    elif schaden == "teil ist ordner":
        teil.unlink()
        teil.mkdir()
    else:
        teil.unlink()
        teil.symlink_to(fremd)
    buehne.quelle.antwort = None
    assert buehne.lauf() == 0, buehne.text
    assert buehne.richtig(TIEFE) and buehne.dateien() == [f"{TIEFE}/model.safetensors"]
    assert fremd.stat().st_size == buehne.eintrag(TIEFE).groesse // 2
    if schaden == "kuerzer":       # sieht man an der Länge, ohne Umweg über eine falsche Anfrage
        assert buehne.bereiche == [None] and "von vorne" not in buehne.text
    if schaden == "loch":          # fällt erst an der Prüfsumme auf: genau ein neuer Anfang
        assert [b is None for b in buehne.bereiche] == [False, True]


def test_eine_fertige_aber_seither_veraenderte_datei_wird_beim_fortsetzen_bemerkt(buehne):
    buehne.halb("teil-2.safetensors")
    buehne.lauf(BILD)
    fertig = next(buehne.ordner.rglob("teil-1.safetensors"))
    with open(fertig, "r+b") as o:
        o.write(b"anders")
    buehne.quelle.antwort = None
    assert buehne.lauf(BILD) == 0 and buehne.richtig(BILD)


def test_ganz_geladen_aber_nicht_umbenannt_braucht_keine_anfrage(buehne):
    buehne.halb()
    buehne.lauf()
    teil, d = _teil(buehne), buehne.eintrag(TIEFE).dateien[0]
    teil.write_bytes(next(v for k, v in buehne.quelle.inhalte.items() if "Depth" in k))
    teil.with_name("model.safetensors.stand").write_text(f"{d.sha256} {d.groesse}\n")
    buehne.quelle.antwort = None
    assert buehne.lauf() == 0 and buehne.quelle.anfragen == [] and buehne.richtig(TIEFE)


def test_das_angefangene_zaehlt_nicht_noch_einmal_beim_platz(buehne):
    g = buehne.eintrag(TIEFE)
    buehne.halb()
    buehne.lauf()
    buehne.quelle.antwort = None
    rest = g.groesse - g.groesse // 2
    assert buehne.lauf(frei=lambda _: rest + ga.RESERVE - 1) == 2 and buehne.quelle.anfragen == []
    assert buehne.lauf(frei=lambda _: rest + ga.RESERVE) == 0


def test_ein_kleiner_rest_bleibt_nicht_liegen(buehne):
    """Unter einem Stück lohnt das Aufheben nicht; der Modellordner bleibt sauber, und der Satz sagt es."""
    buehne.halb(bis=1000)
    assert buehne.lauf() == 3
    assert buehne.dateien() == [] and "setzt dort fort" not in buehne.text


def test_von_hand_hingelegtes_gewicht_raeumt_den_rest_weg(buehne):
    buehne.halb()
    buehne.lauf()
    ziel = buehne.ordner / TIEFE
    ziel.mkdir()
    (ziel / "model.safetensors").write_bytes(next(v for k, v in buehne.quelle.inhalte.items() if "Depth" in k))
    buehne.quelle.antwort = None
    assert buehne.lauf("siglip2-base") == 0
    assert not (buehne.ordner / ga.WERKSTATT).exists()


def test_buero_mit_proxy_bekommt_einen_ehrlichen_satz(buehne, monkeypatch):
    """Hinweis H4 aus G-A1201: Der Abruf benutzt keinen Proxy; dann muss der Satz es sagen."""
    monkeypatch.setenv("https_proxy", "http://name:geheim@127.0.0.1:9")
    buehne.quelle.antwort = lambda h: h.connection.close() or True
    assert buehne.lauf() == 3
    assert "Proxy" in buehne.text and "geheim" not in buehne.text


# ------------------------------------------------------------------ Abbruch als Prozess

KIND = """
import json, signal, sys
from aiimaging import gewichte_abruf as ga, start
a = json.loads(sys.argv[1])
if len(sys.argv) > 2:      # am Terminal der Probe: es gehört diesem Prozess, Strg+C kommt hier an
    import fcntl, termios
    fcntl.ioctl(0, termios.TIOCSCTTY, 0)
    signal.signal(signal.SIGINT, signal.default_int_handler)
ga.NETZ = ga.Netz(basis=a["basis"], schema="http")
ga.abruf.__kwdefaults__["netz"] = ga.NETZ
ga.STUECK = a["stueck"]
import dataclasses
ga.GEWICHTE = tuple(dataclasses.replace(g, dateien=tuple(ga.Datei(*d) for d in a["dateien"][g.schluessel]))
                    for g in ga.GEWICHTE)
sys.exit(start.main(a["argv"]))
"""


def _plan(buehne, *argv):
    return json.dumps({"basis": buehne.quelle.basis, "stueck": 64 * 1024, "argv": list(argv),
                       "dateien": {g.schluessel: [[d.pfad, d.sha256, d.groesse] for d in g.dateien]
                                   for g in buehne.gewichte}})


def _umgebung(tmp_path, buehne):
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("AIIMAGING_", "VISBOX_", "XDG_")) and "proxy" not in k.lower()}
    return {**env, "PYTHONPATH": str(WURZEL / "src"), "XDG_DATA_HOME": str(tmp_path / "daten"),
            "HOME": str(tmp_path), "AIIMAGING_MODELLE": str(buehne.ordner), "PYTHONUNBUFFERED": "1"}


def _haengt(buehne, datei):
    """Die Quelle gibt die Hälfte von ``datei`` und schweigt dann. ``los`` ist gesetzt, wenn sie so weit ist."""
    los, weiter = threading.Event(), threading.Event()

    def antwort(h):
        if not h.path.endswith(datei) or h.bereich:
            return False
        h.send_response(200)
        h.send_header("Content-Length", str(len(h.daten)))
        h.end_headers()
        h.wfile.write(h.daten[: len(h.daten) // 2])
        h.wfile.flush()
        los.set()
        weiter.wait(30)
        h.close_connection = True
        return True
    buehne.quelle.antwort = antwort
    return los, weiter


def _warte(bedingung, frist=20.0):
    ende = time.monotonic() + frist
    while time.monotonic() < ende:
        if bedingung():
            return True
        time.sleep(0.02)
    return False


def _ein_block_da(buehne, datei):
    """Gelesen wird in Blöcken von 1 MB: Einer davon liegt gesichert im angefangenen Stück."""
    return _warte(lambda: any(int(s.read_text().split()[1]) >= MB for s in buehne.ordner.rglob(datei + ".stand")))


def _selbsttest(env, buehne):
    r = subprocess.run([sys.executable, "-c", KIND, _plan(buehne, "--selbsttest")], env=env, text=True,
                       capture_output=True, stdin=subprocess.DEVNULL, timeout=120)
    assert r.returncode == 0, r.stdout + r.stderr
    return next(z.strip() for z in r.stdout.splitlines() if z.strip().startswith("Gewichte:"))


class Terminal:
    """``visbox`` an einem echten Terminal: Ausgabe mitlesen, tippen, Strg+C drücken."""

    def __init__(self, env, plan):
        self.text = ""
        self.fd, dort = os.openpty()
        self.p = subprocess.Popen([sys.executable, "-c", KIND, plan, "terminal"], env=env, stdin=dort, stdout=dort,
                                  stderr=dort, start_new_session=True)
        os.close(dort)
        self.pid = self.p.pid

    def bis(self, muster, frist=40.0):
        ab, ende = getattr(self, "_ab", 0), time.monotonic() + frist
        while time.monotonic() < ende:
            if t := re.search(muster, self.text[ab:]):
                self._ab = ab + t.end()
                return True
            if select.select([self.fd], [], [], 0.1)[0]:
                try:
                    neu = os.read(self.fd, 65536)
                except OSError:
                    neu = b""
                if not neu:
                    break
                self.text += neu.decode("utf-8", "replace")
        t = re.search(muster, self.text[ab:])
        return bool(t)

    def tippe(self, text):
        os.write(self.fd, text.encode())

    def ende(self, frist=30.0):
        ende = time.monotonic() + frist
        while self.p.poll() is None and time.monotonic() < ende:
            if select.select([self.fd], [], [], 0.05)[0]:
                try:
                    self.text += os.read(self.fd, 65536).decode("utf-8", "replace")
                except OSError:
                    time.sleep(0.02)
        return self.p.poll()

    def zu(self):
        if self.p.poll() is None:
            self.p.terminate()
            if self.ende(20) is None:
                self.p.kill()
                self.p.wait()
        os.close(self.fd)


def _anschluss():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _antwortet(port):
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(
                f"http://127.0.0.1:{port}/", timeout=3) as a:
            return a.status == 200
    except OSError:
        return False


@pytest.fixture
def terminal(buehne, tmp_path):
    offen = []

    def oeffne(*argv):
        port = _anschluss()
        t = Terminal(_umgebung(tmp_path, buehne), _plan(buehne, "--ohne-abholer", "--anschluss", str(port), *argv))
        t.port = port
        offen.append(t)
        return t
    yield oeffne
    for t in offen:
        t.zu()


nur_posix = pytest.mark.skipif(sys.platform == "win32", reason="kein pty")


def test_satz2_waehrend_und_nach_dem_abbruch_sagt_der_selbsttest_fehlen(buehne, tmp_path):
    env = _umgebung(tmp_path, buehne)
    los, weiter = _haengt(buehne, "teil-2.safetensors")    # teil-1 ist da schon fertig geprüft
    p = subprocess.Popen([sys.executable, "-c", KIND, _plan(buehne, "--gewichte", "--nur", BILD)], env=env,
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        p.stdin.write("ja\n")
        p.stdin.flush()
        assert los.wait(30)
        assert _ein_block_da(buehne, "teil-2.safetensors")
        assert _selbsttest(env, buehne).startswith("Gewichte: fehlen.")      # während des Ladens
        p.send_signal(signal.SIGTERM)
        aus = p.communicate(timeout=20)[0]
    finally:
        weiter.set()
        p.kill()
    assert p.returncode == 130 and "Traceback" not in aus
    assert list(buehne.ordner.rglob("*.teil"))
    zeile = _selbsttest(env, buehne)
    assert zeile.startswith("Gewichte: fehlen.") and "visbox --gewichte" in zeile
    buehne.quelle.antwort = None
    assert buehne.lauf(BILD) == 0
    assert buehne.bereiche[0].startswith("bytes=") and len(buehne.bereiche) == 1
    assert _selbsttest(env, buehne).startswith("Gewichte: da.")


def test_harter_abbruch_setzt_beim_letzten_gesicherten_stueck_fort(buehne, tmp_path):
    """SIGKILL: niemand räumt auf und niemand schreibt noch einen Stand; trotzdem geht es weiter."""
    los, weiter = _haengt(buehne, "teil-1.safetensors")
    p = subprocess.Popen([sys.executable, "-c", KIND, _plan(buehne, "--gewichte", "--nur", BILD)],
                         env=_umgebung(tmp_path, buehne), stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, text=True)
    haelfte = buehne.eintrag(BILD).dateien[1].groesse // 2
    try:
        p.stdin.write("ja\n")
        p.stdin.flush()
        assert los.wait(30)
        assert _ein_block_da(buehne, "teil-1.safetensors")
        p.kill()
        p.wait(20)
    finally:
        weiter.set()
        p.kill()
    buehne.quelle.antwort = None
    assert buehne.lauf(BILD) == 0 and buehne.richtig(BILD)
    ab = next(int(b[6:-1]) for q, b in buehne.quelle.anfragen if q.endswith("teil-1.safetensors"))
    assert MB <= ab <= haelfte


# ------------------------------------------------------------------ Satz 3: der erste Start

@nur_posix
def test_satz3_nein_startet_die_flaeche_und_nennt_den_befehl(buehne, terminal):
    t = terminal()
    assert t.bis(r"«nein» für keines: "), t.text
    vor_der_frage = " ".join(t.text.split())
    assert " ".join(buehne.eintrag(BILD).hinweis.split()) in vor_der_frage      # der Lizenzhinweis
    assert not _antwortet(t.port), "die Fläche lief schon vor der Frage"
    t.tippe("nein\n")
    assert t.bis(r"«ja» oder «nein»: "), t.text                                 # Qwen fragt für sich
    t.tippe("nein\n")
    assert t.bis(r"Fläche auf http://127"), t.text
    assert _warte(lambda: _antwortet(t.port)), t.text
    schluss = t.text[t.text.rindex("«ja» oder «nein»: "):]
    assert "visbox --gewichte" in schluss and "ohne" in schluss
    assert buehne.quelle.anfragen == []
    t.tippe("\x03")
    assert t.ende() == 0 and "Traceback" not in t.text


@nur_posix
def test_satz3_ja_holt_und_startet_dann_die_flaeche(buehne, terminal):
    t = terminal()
    assert t.bis("«nein» für keines: ")
    t.tippe("1\n")
    assert t.bis("«ja» oder «nein»: ")
    t.tippe("nein\n")
    assert t.bis("Fläche auf http://127"), t.text
    assert buehne.richtig(BILD) and _warte(lambda: _antwortet(t.port))
    t.tippe("\x03")
    assert t.ende() == 0
    # Beim nächsten Start ist das Bildmodell da: keine Frage mehr, nur ein Satz zu dem, was noch fehlt.
    n = len(buehne.quelle.anfragen)
    z = terminal()
    assert z.bis("Fläche auf http://127"), z.text
    assert "holen (" not in z.text and "visbox --gewichte" in z.text and len(buehne.quelle.anfragen) == n


@nur_posix
@pytest.mark.parametrize("wo", ["an der Frage", "beim Laden"])
def test_satz3_strg_c_bricht_nur_den_abruf_ab_und_die_flaeche_startet(buehne, terminal, wo):
    los, weiter = _haengt(buehne, "teil-2.safetensors")
    try:
        t = terminal()
        assert t.bis("«nein» für keines: ")
        if wo == "beim Laden":
            t.tippe("1\n")
            assert t.bis("«ja» oder «nein»: ")
            t.tippe("nein\n")
            assert los.wait(30)
            assert _ein_block_da(buehne, "teil-2.safetensors")
        t.tippe("\x03")
        assert t.bis("Fläche auf http://127"), t.text
        assert "abgebrochen" in t.text and "visbox --gewichte" in t.text
        assert _warte(lambda: _antwortet(t.port)), t.text
        t.tippe("\x03")
        assert t.ende() == 0 and "Traceback" not in t.text
    finally:
        weiter.set()
    if wo == "beim Laden":
        buehne.quelle.antwort, buehne.quelle.anfragen = None, []
        z = terminal()
        assert z.bis("ist angefangen"), z.text
        assert z.bis("«nein» für keines: ")
        z.tippe("1\n")
        assert z.bis("«ja» oder «nein»: ")
        z.tippe("nein\n")
        assert z.bis("Fläche auf http://127") and buehne.richtig(BILD)
        assert len(buehne.bereiche) == 1 and buehne.bereiche[0].startswith("bytes=")


@nur_posix
@pytest.mark.parametrize("zeichen", ["SIGTERM", "SIGHUP"])
def test_beenden_waehrend_der_frage_startet_keine_flaeche(buehne, terminal, zeichen):
    """Fenster zu oder ``kill``: Dann soll nichts mehr starten (A1180), auch keine Fläche ohne Fenster."""
    t = terminal()
    assert t.bis("«nein» für keines: ")
    os.kill(t.pid, getattr(signal, zeichen))
    assert t.ende() == 0
    assert "Fläche auf" not in t.text and not _antwortet(t.port) and "Traceback" not in t.text


def test_satz3_selbsttest_version_und_trocken_stellen_keine_anfrage(buehne, tmp_path):
    env = _umgebung(tmp_path, buehne)
    for schalter in ("--selbsttest", "--version", "--trocken"):
        r = subprocess.run([sys.executable, "-c", KIND, _plan(buehne, schalter)], env=env, text=True,
                           capture_output=True, input="ja\nja\nja\n", timeout=120)
        assert r.returncode == 0 and "holen (" not in r.stdout, r.stdout + r.stderr
    assert buehne.quelle.anfragen == [] and not buehne.ordner.exists()


@pytest.mark.parametrize("eingabe", ["zu", "rohr"])
def test_ohne_terminal_haengt_der_start_nicht_an_einer_frage(buehne, tmp_path, eingabe):
    """Dienst, Skript oder umgeleitete Ausgabe: Niemand kann antworten. Die Fläche startet, ein Satz sagt den Weg."""
    port = _anschluss()
    p = subprocess.Popen([sys.executable, "-c", KIND, _plan(buehne, "--ohne-abholer", "--anschluss", str(port))],
                         env=_umgebung(tmp_path, buehne), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                         stdin=subprocess.PIPE if eingabe == "rohr" else None,
                         preexec_fn=(lambda: os.close(0)) if eingabe == "zu" else None)
    try:
        assert _warte(lambda: _antwortet(port))
    finally:
        p.send_signal(signal.SIGTERM)
        aus = p.communicate(timeout=30)[0]
    assert "visbox --gewichte" in aus and "holen (" not in aus and buehne.quelle.anfragen == []


def test_im_hintergrund_eines_terminals_wird_nicht_gefragt(monkeypatch):
    """``visbox &``: Eine Frage hielte den Prozess dort an (SIGTTIN), und die Fläche käme nie."""
    class T:
        def isatty(self):
            return True

        def fileno(self):
            return 0
    monkeypatch.setattr(start.sys, "stdin", T())
    monkeypatch.setattr(start.sys, "stdout", T())
    monkeypatch.setattr(start.os, "tcgetpgrp", lambda fd: os.getpgrp() + 1, raising=False)
    assert not start._jemand_da()
    monkeypatch.setattr(start.os, "tcgetpgrp", lambda fd: os.getpgrp(), raising=False)
    assert start._jemand_da()


def test_nach_dem_abruf_gelten_die_alten_signale(buehne, monkeypatch):
    monkeypatch.setattr(ga, "abruf", lambda *a, **kw: 0)
    vorher = [signal.getsignal(n) for n in start._BEENDE_SIGNALE]
    assert start._gewichte_holen(None) == (0, None)
    assert [signal.getsignal(n) for n in start._BEENDE_SIGNALE] == vorher


def test_ein_kaputter_modellordner_haelt_den_start_nicht_auf(buehne, tmp_path):
    """Der Modellordner ist eine Datei: Satz statt Traceback, und die Fläche startet trotzdem."""
    buehne.ordner.write_text("keine Mappe")
    port = _anschluss()
    p = subprocess.Popen([sys.executable, "-c", KIND, _plan(buehne, "--ohne-abholer", "--anschluss", str(port))],
                         env=_umgebung(tmp_path, buehne), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                         stdin=subprocess.DEVNULL)
    try:
        assert _warte(lambda: _antwortet(port))
    finally:
        p.send_signal(signal.SIGTERM)
        aus = p.communicate(timeout=30)[0]
    assert "Traceback" not in aus


def test_befehl_gewichte_mit_nur_und_ohne_start_der_flaeche(buehne, tmp_path):
    r = subprocess.run([sys.executable, "-c", KIND, _plan(buehne, "--gewichte", "--nur", TIEFE)], text=True,
                       env=_umgebung(tmp_path, buehne), capture_output=True, input="ja\n", timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr
    assert buehne.richtig(TIEFE) and "Fläche auf" not in r.stdout and not (tmp_path / "daten").exists()
