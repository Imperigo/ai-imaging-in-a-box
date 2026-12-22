"""A0851 «Ein Klick zum Bild» — die Bildzahl im Kopf springt zur jüngsten Bildkarte.

Externes Audit 24.11.2026, Station 5 (Weg zum Bild): Im Kopf der Visbox-Seite stand «1 Bilder,
0 Läufe» als blosser Text. Wer das Bild mit seinem Urteil sehen wollte, musste weit rollen,
vorbei an Modell, Warteschlange, Standpunkt und Skizze.

Seither ist die Zahl ein Link «1 Bild ansehen» bzw. «n Bilder ansehen». Ein Klick oder Enter
bringt die jüngste Bildkarte (die letzte der Liste; die Mappe hängt neue Bilder hinten an) in
den sichtbaren Bereich und setzt den Fokus darauf. Ohne Bild bleibt es Text.

Geprüft in Chromium ohne Kopf, gegen den echten ``server.py`` und eine synthetische Mappe
(Regel 3). Wortlaut der Urteile, Bildkarte und Prüfzeichen bleiben, wie sie sind; das prüfen
``test_saetze_am_bild.py``, ``test_kontrast.py`` und A0470.

KEINE NEUE ABHÄNGIGKEIT (E8): Chromium wird über sein DevTools-Protokoll gesteuert, mit der
Standardbibliothek (ein kleiner WebSocket-Teil unten). Klick und Enter gehen als echte
Eingaben durch den Browser (``Input.dispatchMouseEvent`` / ``dispatchKeyEvent``), nicht als
``element.click()`` im Skript. Gibt es auf dem Rechner kein Chromium, überspringen die
Browser-Proben mit diesem Grund; die Quelltext-Proben laufen immer.
"""
from __future__ import annotations

import base64
import contextlib
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

import pytest

from aiimaging import arbeitsgang, projekt
from test_arbeitsgang import Werkbank
from test_saetze_am_bild import _mappe

WURZEL = Path(__file__).resolve().parents[1]
FLAECHE = WURZEL / "oberflaeche"
SEITE = FLAECHE / "seite.html"

#: Die beiden Fenster der Bildbelege (kleinstes Fenster des Design Systems und ein übliches).
FENSTER = ((1024, 640), (1440, 900))


# ====================================================================== Chromium finden

def _chromium() -> str | None:
    """Ein Chromium auf diesem Rechner: ``CHROMIUM`` in der Umgebung, sonst im Suchpfad,
    sonst der Chromium, den Playwright für andere Proben abgelegt hat."""
    if os.environ.get("CHROMIUM") and Path(os.environ["CHROMIUM"]).is_file():
        return os.environ["CHROMIUM"]
    for name in ("chromium", "chromium-browser", "google-chrome", "google-chrome-stable"):
        if shutil.which(name):
            return shutil.which(name)
    ablage = Path(os.environ.get("PLAYWRIGHT_BROWSERS_PATH") or
                  Path.home() / ".cache" / "ms-playwright")
    kandidaten = sorted(ablage.glob("chromium-*/chrome-linux*/chrome"), reverse=True)
    kandidaten += sorted(ablage.glob("chromium_headless_shell-*/chrome-*/headless_shell"),
                         reverse=True)
    for k in kandidaten:
        if k.is_file() and os.access(k, os.X_OK):
            return str(k)
    return None


# ================================================= WebSocket, nur was das Protokoll braucht

class _Draht:
    """Ein WebSocket-Teilnehmer (RFC 6455) für genau eine Verbindung zu Chromium."""

    def __init__(self, url: str):
        rest = url.split("://", 1)[1]
        ort, weg = rest.split("/", 1)
        host, anschluss = ort.rsplit(":", 1)
        self.s = socket.create_connection((host, int(anschluss)), timeout=30)
        schluessel = base64.b64encode(os.urandom(16)).decode()
        self.s.sendall((f"GET /{weg} HTTP/1.1\r\nHost: {ort}\r\nUpgrade: websocket\r\n"
                        f"Connection: Upgrade\r\nSec-WebSocket-Key: {schluessel}\r\n"
                        f"Sec-WebSocket-Version: 13\r\n\r\n").encode())
        kopf = b""
        while b"\r\n\r\n" not in kopf:
            stueck = self.s.recv(1)
            if not stueck:
                raise ConnectionError("Chromium hat die Verbindung geschlossen")
            kopf += stueck
        assert b" 101 " in kopf.split(b"\r\n", 1)[0], kopf

    def _genau(self, n: int) -> bytes:
        teile = bytearray()
        while len(teile) < n:
            stueck = self.s.recv(n - len(teile))
            if not stueck:
                raise ConnectionError("Chromium hat die Verbindung geschlossen")
            teile += stueck
        return bytes(teile)

    def sende(self, text: str) -> None:
        daten = text.encode()
        kopf = bytearray([0x81])
        n = len(daten)
        if n < 126:
            kopf.append(0x80 | n)
        elif n < 1 << 16:
            kopf.append(0x80 | 126)
            kopf += n.to_bytes(2, "big")
        else:
            kopf.append(0x80 | 127)
            kopf += n.to_bytes(8, "big")
        maske = os.urandom(4)
        self.s.sendall(bytes(kopf) + maske + bytes(b ^ maske[i % 4] for i, b in enumerate(daten)))

    def empfange(self) -> str:
        nachricht = bytearray()
        while True:
            b1, b2 = self._genau(2)
            n = b2 & 0x7F
            if n == 126:
                n = int.from_bytes(self._genau(2), "big")
            elif n == 127:
                n = int.from_bytes(self._genau(8), "big")
            maske = self._genau(4) if b2 & 0x80 else None
            daten = self._genau(n)
            if maske:
                daten = bytes(b ^ maske[i % 4] for i, b in enumerate(daten))
            art = b1 & 0x0F
            if art == 0x8:
                raise ConnectionError("Chromium hat die Verbindung geschlossen")
            if art in (0x9, 0xA):  # Ping/Pong: ohne Bedeutung hier
                continue
            nachricht += daten
            if b1 & 0x80:
                return nachricht.decode()

    def schliesse(self) -> None:
        try:
            self.s.close()
        except OSError:
            pass


class _Tab:
    """Eine Seite in Chromium, gesteuert über das DevTools-Protokoll."""

    def __init__(self, draht: _Draht):
        self.draht = draht
        self.nummer = 0

    def rufe(self, methode: str, **params):
        self.nummer += 1
        nummer = self.nummer
        self.draht.sende(json.dumps({"id": nummer, "method": methode, "params": params}))
        while True:
            antwort = json.loads(self.draht.empfange())
            if antwort.get("id") == nummer:
                if "error" in antwort:
                    raise RuntimeError(f"{methode}: {antwort['error']}")
                return antwort.get("result", {})

    def werte(self, ausdruck: str):
        r = self.rufe("Runtime.evaluate", expression=ausdruck, returnByValue=True,
                      awaitPromise=True)
        if "exceptionDetails" in r:
            raise RuntimeError(f"{ausdruck[:80]}: {r['exceptionDetails']}")
        return r["result"].get("value")

    def warte_auf(self, ausdruck: str, frist: float = 15.0):
        ende = time.monotonic() + frist
        while time.monotonic() < ende:
            if self.werte(ausdruck):
                return
            time.sleep(0.05)
        kopf = self.werte("(document.getElementById('stand') || {}).textContent")
        raise AssertionError(f"nicht eingetreten: {ausdruck}\nKopf der Seite: {kopf!r}")

    def fenster(self, breite: int, hoehe: int) -> None:
        self.rufe("Emulation.setDeviceMetricsOverride", width=breite, height=hoehe,
                  deviceScaleFactor=1, mobile=False)
        # Ohne das zeigt ein kopfloses Fenster keinen Fokus (es hält sich für unscharf).
        self.rufe("Emulation.setFocusEmulationEnabled", enabled=True)

    def gehe(self, adresse: str) -> None:
        self.rufe("Page.navigate", url=adresse)

    def klicke(self, selektor: str) -> None:
        """Ein echter Mausklick in die Mitte des Elements."""
        r = self.werte(f"""(() => {{ const r = document.querySelector({json.dumps(selektor)})
            .getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; }})()""")
        x, y = r
        for art in ("mouseMoved", "mousePressed", "mouseReleased"):
            self.rufe("Input.dispatchMouseEvent", type=art, x=x, y=y, button="left",
                      clickCount=0 if art == "mouseMoved" else 1)

    def taste_enter(self) -> None:
        for art in ("keyDown", "keyUp"):
            self.rufe("Input.dispatchKeyEvent", type=art, key="Enter", code="Enter",
                      windowsVirtualKeyCode=13, nativeVirtualKeyCode=13,
                      **({"text": "\r"} if art == "keyDown" else {}))

    def taste_tab(self) -> None:
        for art in ("keyDown", "keyUp"):
            self.rufe("Input.dispatchKeyEvent", type=art, key="Tab", code="Tab",
                      windowsVirtualKeyCode=9, nativeVirtualKeyCode=9)

    def bild(self, ziel: Path) -> None:
        daten = self.rufe("Page.captureScreenshot", format="png")["data"]
        ziel.write_bytes(base64.b64decode(daten))


#: So lange darf der Browser nach der Bitte zu enden noch brauchen (gewöhnlich 0,1 s); dann wird er beendet.
BITTE_S = 3.0

#: So lange dürfen die Prozesse des Browsers nach seinem Ende noch leben (A1398).
RAEUMFRIST_S = 10.0

#: Endet der Prüflauf, ohne aufzuräumen, schliesst sich die Leitung und der Wächter beendet die Gruppe des Browsers.
WAECHTER = 'read _; kill -9 "-$1"'


class _Chromium:
    def __init__(self, programm: str):
        self.profil = tempfile.TemporaryDirectory(prefix="a0851-chromium-")
        self.protokoll = tempfile.TemporaryFile()
        # OHNE SANDBOX wie Playwright in seiner Vorgabe (`chromiumSandbox: false`): Neuere
        # Linux-Systeme verbieten unprivilegierte Namensräume, dann endet Chromium sofort.
        # Die Seite ist unsere eigene, auf 127.0.0.1, ohne fremden Inhalt.
        self.prozess = subprocess.Popen(
            [programm, "--headless=new", "--no-sandbox", "--remote-debugging-port=0",
             f"--user-data-dir={self.profil.name}", "--no-first-run",
             "--no-default-browser-check", "--disable-gpu", "--disable-extensions",
             "--disable-background-networking", "--hide-scrollbars", "about:blank"],
            stdout=subprocess.DEVNULL, stderr=self.protokoll, start_new_session=True)
        self.waechter, self.alle_weg = None, False
        try:
            # Eigene Gruppe, damit sie sich beenden lässt, ohne den Prüflauf zu treffen. Ein Abbruch des
            # Prüflaufs trifft sie damit auch nicht mehr; das übernimmt der Wächter (A1398).
            self.waechter = subprocess.Popen(
                ["/bin/sh", "-c", WAECHTER, "sh", str(self.prozess.pid)], stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            self.anschluss = self._warte_auf_anschluss()
        except BaseException:
            self.beende()
            raise

    def _warte_auf_anschluss(self) -> int:
        datei = Path(self.profil.name) / "DevToolsActivePort"
        ende = time.monotonic() + 30
        while time.monotonic() < ende and not (datei.is_file() and datei.read_text().strip()):
            if self.prozess.poll() is not None:
                self.protokoll.seek(0)
                rest = self.protokoll.read().decode(errors="replace")[-1500:]
                raise RuntimeError(f"Chromium ist beim Start beendet:\n{rest}")
            time.sleep(0.05)
        return int(datei.read_text().splitlines()[0])

    def neuer_tab(self) -> tuple[_Tab, str]:
        anfrage = urllib.request.Request(
            f"http://127.0.0.1:{self.anschluss}/json/new?about:blank", method="PUT")
        with urllib.request.urlopen(anfrage, timeout=30) as a:
            ziel = json.loads(a.read())
        return _Tab(_Draht(ziel["webSocketDebuggerUrl"])), ziel["id"]

    def schliesse_tab(self, tab: _Tab, kennung: str) -> None:
        tab.draht.schliesse()
        try:
            urllib.request.urlopen(
                f"http://127.0.0.1:{self.anschluss}/json/close/{kennung}", timeout=10).read()
        except OSError:
            pass

    def _eigene(self) -> list[int]:
        """Die lebenden Prozesse dieses Browsers: seine Gruppe, und was mit seinem Profil gestartet ist.

        Das Profil hat einen Zufallsnamen; ein anderer Browser trägt ihn nie. Es findet auch einen Helfer,
        der die Gruppe verlassen hat."""
        aus = []
        for pid, gruppe, stand, befehl in _prozesse():
            if not stand.startswith("Z") and pid != os.getpid() and (
                    gruppe == self.prozess.pid or f"--user-data-dir={self.profil.name}" in befehl):
                aus.append(pid)
        return aus

    def beende(self) -> None:
        """Beenden, warten, bis kein eigener Prozess mehr lebt, dann erst das Profil löschen (A1398)."""
        if not self.alle_weg:              # nur einmal: Danach kann die Nummer der Gruppe neu vergeben sein
            self._beende_prozesse()
            self.alle_weg = True
        self.profil.cleanup()

    def _beende_prozesse(self) -> None:
        self.prozess.terminate()
        try:
            self.prozess.wait(timeout=BITTE_S)
        except subprocess.TimeoutExpired:
            self.prozess.kill()
        ende = time.monotonic() + RAEUMFRIST_S
        while uebrig := self._eigene():
            if time.monotonic() > ende:
                raise RuntimeError(f"Vom Browser lebt noch etwas ({len(uebrig)} Prozesse); sein Profil bleibt liegen.")
            for pid in uebrig:
                with contextlib.suppress(ProcessLookupError):
                    os.kill(pid, signal.SIGKILL)
            time.sleep(0.02)
        self.prozess.wait(timeout=RAEUMFRIST_S)
        if self.waechter is not None:
            self.waechter.kill()
            self.waechter.wait()
            self.waechter.stdin.close()
        self.protokoll.close()


def _prozesse(proc: Path = Path("/proc")) -> list[tuple[int, int, str, str]]:
    """Nummer, Gruppe, Stand und Befehl jedes Prozesses; unter Linux aus ``/proc``, sonst von ``ps``."""
    aus = []
    if not (proc / "self" / "stat").exists():
        zeilen = subprocess.run(["ps", "-axwwo", "pid=,pgid=,stat=,command="], capture_output=True, text=True,
                                errors="replace", check=True).stdout.splitlines()
        for pid, gruppe, stand, *befehl in (z.split(None, 3) for z in zeilen):
            aus.append((int(pid), int(gruppe), stand, " ".join(befehl)))
        return aus
    for ort in proc.iterdir():
        if ort.name.isdigit():
            with contextlib.suppress(OSError):     # eben verschwunden
                stand, _, gruppe = (ort / "stat").read_text(errors="replace").rpartition(")")[2].split()[:3]
                befehl = (ort / "cmdline").read_bytes().decode(errors="replace").replace("\0", " ")
                aus.append((int(ort.name), int(gruppe), stand, befehl))
    return aus


# ============================================================================ Vorrichtungen

@pytest.fixture(scope="module")
def server_modul():
    sys.path.insert(0, str(FLAECHE))
    try:
        import server as modul
        return modul
    finally:
        sys.path.remove(str(FLAECHE))


@pytest.fixture(scope="module")
def browser():
    programm = _chromium()
    if programm is None:
        pytest.skip("Kein Chromium auf diesem Rechner (CHROMIUM setzen); die Quelltext-Proben "
                    "dieser Datei laufen trotzdem.")
    b = _Chromium(programm)
    try:
        yield b
    finally:
        b.beende()


def _glb(ort: Path) -> Path:
    import struct
    js = json.dumps({"asset": {"version": "2.0", "generator": "Testfixture"}}).encode()
    js += b" " * (-len(js) % 4)
    block = struct.pack("<II", len(js), 0x4E4F534A) + js
    pfad = ort / "quelle" / "haus.glb"
    pfad.parent.mkdir(parents=True, exist_ok=True)
    pfad.write_bytes(struct.pack("<4sII", b"glTF", 2, 12 + len(block)) + block)
    return pfad


def _mappe_mit(ort: Path, bilder: int) -> Path:
    """Eine synthetische Mappe mit ``bilder`` Bildern (0, 1 oder mehr, in einem Lauf)."""
    wurzel = _mappe(ort, _glb(ort))
    if bilder:
        arbeitsgang.rechne(wurzel, ausfuehrer=Werkbank().tabelle(), cache=None,
                           varianten=bilder if bilder > 1 else None)
        # Die Werkbank legt Attrappen ab, die kein Browser lädt; dann meldet die Unterlage
        # der Skizze im Kopf «liess sich nicht laden». Ein echtes, graues PNG an ihrer Stelle.
        from conftest import _mini_png
        for datei in wurzel.rglob("*.png"):
            datei.write_bytes(_mini_png(480, 270))
        # Der Tausch macht jedes Bild zu einem anderen als dem beurteilten (A1369). Hier soll es
        # eine Mappe ohne Prüfsummen sein, wie sie vor A1369 entstand.
        p = projekt.oeffne(wurzel)["projekt"]
        for b in p["bilder"]:
            b.pop("bild_abdruck", None)
        projekt.speichere(p, wurzel)
    return wurzel


class _Flaeche:
    """Der echte Server auf einem freien Anschluss, in einem Faden."""

    def __init__(self, server_modul, ordner: Path):
        self.server = server_modul.baue_server(ordner=str(ordner), anschluss=0)
        self.faden = threading.Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self):
        self.faden.start()
        return f"http://127.0.0.1:{self.server.server_address[1]}/"

    def __exit__(self, *_):
        self.server.shutdown()
        self.server.server_close()


class _Offen:
    """Ein Tab mit der Seite, nachdem sie die Mappe geladen hat."""

    def __init__(self, browser, adresse: str, breite: int = 1024, hoehe: int = 640):
        self.browser, self.adresse, self.groesse = browser, adresse, (breite, hoehe)

    def __enter__(self) -> _Tab:
        self.tab, self.kennung = self.browser.neuer_tab()
        self.tab.fenster(*self.groesse)
        self.tab.gehe(self.adresse)
        # Die Seite lädt die Mappe des Servers beim Start; danach steht die Zahl im Kopf.
        self.tab.warte_auf("""(() => { const s = document.getElementById('stand');
            return !!s && /Bild/.test(s.textContent)
                   && document.querySelectorAll('#bilder .bild').length >= 0
                   && !/lädt/.test(s.textContent); })()""")
        return self.tab

    def __exit__(self, *_):
        self.browser.schliesse_tab(self.tab, self.kennung)


#: Liegt die jüngste Karte im Fenster, und hat sie den Fokus?
_LAGE = """(() => {
  const karten = document.querySelectorAll('#bilder .bild');
  const ziel = karten[karten.length - 1];
  const r = ziel.getBoundingClientRect();
  return {fokus: document.activeElement === ziel,
          oben: Math.round(r.top), hoehe: window.innerHeight,
          rollweg: Math.round(window.scrollY + r.top),
          sichtbar: r.top >= 0 && r.top < window.innerHeight};
})()"""

_STAND = "document.getElementById('stand').textContent"
_LINKS = "document.querySelectorAll('#stand a').length"
_LINKTEXT = "(document.querySelector('#stand a') || {}).textContent"


# ---------------------------------------------------------------------------- Satz 1

def test_der_kopf_traegt_einen_link_zum_einen_bild(browser, server_modul, tmp_path):
    wurzel = _mappe_mit(tmp_path, 1)
    with _Flaeche(server_modul, wurzel) as adresse, _Offen(browser, adresse) as tab:
        assert tab.werte(_LINKS) == 1, tab.werte(_STAND)
        assert tab.werte(_LINKTEXT).strip() == "1 Bild ansehen"
        assert "1 Bilder" not in tab.werte(_STAND)


def test_ein_klick_bringt_die_juengste_karte_ins_bild_und_fokussiert_sie(
        browser, server_modul, tmp_path):
    wurzel = _mappe_mit(tmp_path, 1)
    with _Flaeche(server_modul, wurzel) as adresse, _Offen(browser, adresse) as tab:
        vorher = tab.werte(_LAGE)
        assert not vorher["sichtbar"], f"die Karte liegt schon im Fenster: {vorher}"
        assert tab.werte(_LINKS) == 1, tab.werte(_STAND)
        tab.klicke("#stand a")
        tab.warte_auf(_LAGE + ".fokus", frist=3)
        lage = tab.werte(_LAGE)
        assert lage["sichtbar"] and lage["fokus"], lage


def test_enter_bringt_die_juengste_karte_ins_bild_und_fokussiert_sie(
        browser, server_modul, tmp_path):
    """Nur mit der Tastatur: Tab bis zum Link, dann Enter."""
    wurzel = _mappe_mit(tmp_path, 1)
    with _Flaeche(server_modul, wurzel) as adresse, _Offen(browser, adresse) as tab:
        assert tab.werte(_LINKS) == 1, tab.werte(_STAND)
        for _ in range(12):
            if tab.werte("document.activeElement === document.querySelector('#stand a')"):
                break
            tab.taste_tab()
        assert tab.werte("document.activeElement === document.querySelector('#stand a')"), \
            "der Link ist mit Tab nicht erreichbar"
        tab.taste_enter()
        tab.warte_auf(_LAGE + ".fokus", frist=3)
        lage = tab.werte(_LAGE)
        assert lage["sichtbar"] and lage["fokus"], lage


def test_bei_drei_bildern_ist_es_die_letzte_karte(browser, server_modul, tmp_path):
    """Die Mehrzahl, und das Ziel ist die jüngste Karte, nicht die erste."""
    wurzel = _mappe_mit(tmp_path, 3)
    with _Flaeche(server_modul, wurzel) as adresse, _Offen(browser, adresse) as tab:
        assert (tab.werte(_LINKTEXT) or "").strip() == "3 Bilder ansehen", tab.werte(_STAND)
        tab.klicke("#stand a")
        tab.warte_auf(_LAGE + ".fokus", frist=3)
        assert tab.werte(_LAGE)["sichtbar"]
        assert tab.werte("document.querySelectorAll('#bilder .bild[tabindex]').length") == 1


# ------------------------------------------------- Runde 2, Mangel 2: Neuvermerk eines Bildes

#: Liegt die Karte Nummer ``i`` im Fenster, und hat sie den Fokus und die Kennung des Ziels?
_LAGE_NR = """((i) => {
  const karten = document.querySelectorAll('#bilder .bild');
  const ziel = karten[i];
  const r = ziel.getBoundingClientRect();
  return {fokus: document.activeElement === ziel, kennung: ziel.id,
          ziele: document.querySelectorAll('#juengstes-bild').length,
          sichtbar: r.top >= 0 && r.top < window.innerHeight};
})"""


def _neu_vermerkt(wurzel: Path, nummer: int, zeit: str, uebrige: str) -> list[str]:
    """Setzt ``zuletzt_vermerkt`` wie ``projekt.vermerke_bild`` bei einem Neuvermerk: der Eintrag
    bleibt an seiner Stelle (``AN DERSELBEN STELLE``), nur die Zeit wird neu gesetzt."""
    datei = wurzel / projekt.PROJEKTDATEI
    p = json.loads(datei.read_text(encoding="utf-8"))
    for i, b in enumerate(p["bilder"]):
        b["zuletzt_vermerkt"] = zeit if i == nummer else uebrige
    datei.write_text(json.dumps(p, ensure_ascii=False, indent=2), encoding="utf-8")
    return [b["bild"] for b in p["bilder"]]


def _sicht_mit_vermerkzeit(monkeypatch, server_modul) -> None:
    """Die Sicht des Servers trägt ``zuletzt_vermerkt`` je Bild. **Heute tut sie das nicht**
    (``_bild_fuer_die_flaeche`` in ``oberflaeche/server.py`` reicht nur ``erzeugt`` durch, und das
    bleibt beim Neuvermerk gleich); ein Feld mehr dort liegt ausserhalb des Dateikreises von
    A0851. Diese Probe stellt die Sicht mit dem Feld nach und prüft, dass die Seite es liest."""
    echt = server_modul._bild_fuer_die_flaeche

    def mit(eintrag, ordner=None, *, bilder_der_mappe=None):
        aus = echt(eintrag, ordner, bilder_der_mappe=bilder_der_mappe)
        aus["zuletzt_vermerkt"] = eintrag.get("zuletzt_vermerkt")
        return aus

    monkeypatch.setattr(server_modul, "_bild_fuer_die_flaeche", mit)


def test_bei_einem_neuvermerk_zielt_der_klick_auf_das_juengste_bild(
        browser, server_modul, tmp_path, monkeypatch):
    """Zwei Bilder; das ERSTE wird neu vermerkt (gleicher Dateiname, neue Messung) und bleibt
    dabei an seiner Stelle. Das jüngste Bild ist dann die erste Karte, nicht die letzte."""
    wurzel = _mappe_mit(tmp_path, 2)
    _neu_vermerkt(wurzel, 0, "2026-12-01T10:05:00Z", "2026-12-01T10:00:00Z")
    _sicht_mit_vermerkzeit(monkeypatch, server_modul)
    with _Flaeche(server_modul, wurzel) as adresse, _Offen(browser, adresse) as tab:
        assert (tab.werte(_LINKTEXT) or "").strip() == "2 Bilder ansehen", tab.werte(_STAND)
        tab.klicke("#stand a")
        tab.warte_auf(f"{_LAGE_NR}(0).fokus", frist=3)
        erste, zweite = tab.werte(f"{_LAGE_NR}(0)"), tab.werte(f"{_LAGE_NR}(1)")
        assert erste["fokus"] and erste["sichtbar"] and erste["kennung"] == "juengstes-bild", erste
        assert not zweite["fokus"] and zweite["kennung"] == "", zweite
        assert erste["ziele"] == 1, "das Ziel gibt es genau einmal"


def test_am_echten_server_zielt_der_klick_beim_neuvermerk_auf_das_juengste_bild(
        browser, server_modul, tmp_path):
    """Nachtrag Runde 2, Mangel 2 am ECHTEN Server (kein ``monkeypatch``): ``_bild_fuer_die_flaeche``
    reicht ``zuletzt_vermerkt`` an die Fläche durch, und die Seite zielt auf das neu vermerkte
    erste Bild statt starr auf die letzte Karte."""
    wurzel = _mappe_mit(tmp_path, 2)
    _neu_vermerkt(wurzel, 0, "2026-12-01T10:05:00Z", "2026-12-01T10:00:00Z")
    eintrag = {"bild": "x.png", "zuletzt_vermerkt": "2026-12-01T10:05:00Z"}
    assert server_modul._bild_fuer_die_flaeche(eintrag)["zuletzt_vermerkt"] == \
        "2026-12-01T10:05:00Z"
    assert server_modul._bild_fuer_die_flaeche({"bild": "y.png"})["zuletzt_vermerkt"] is None
    with _Flaeche(server_modul, wurzel) as adresse, _Offen(browser, adresse) as tab:
        tab.klicke("#stand a")
        tab.warte_auf(f"{_LAGE_NR}(0).fokus", frist=3)
        erste, zweite = tab.werte(f"{_LAGE_NR}(0)"), tab.werte(f"{_LAGE_NR}(1)")
        assert erste["fokus"] and erste["kennung"] == "juengstes-bild", erste
        assert not zweite["fokus"] and zweite["kennung"] == "", zweite


def test_ohne_vermerkzeit_in_der_sicht_bleibt_es_die_letzte_karte(
        browser, server_modul, tmp_path):
    """Eine Sicht ohne ``zuletzt_vermerkt`` (so liefert sie der Server heute, und so lieferte sie
    jede ältere): die Mappe hängt neue Bilder hinten an, also die letzte Karte."""
    wurzel = _mappe_mit(tmp_path, 2)
    with _Flaeche(server_modul, wurzel) as adresse, _Offen(browser, adresse) as tab:
        tab.klicke("#stand a")
        tab.warte_auf(f"{_LAGE_NR}(1).fokus", frist=3)
        assert tab.werte(f"{_LAGE_NR}(1)")["kennung"] == "juengstes-bild"
        assert tab.werte(f"{_LAGE_NR}(0)")["kennung"] == ""


def test_gleiche_vermerkzeit_nimmt_die_spaetere_karte(browser, server_modul, tmp_path,
                                                      monkeypatch):
    """Gleiche Zeit (eine Sekunde): die spätere Karte der Liste gewinnt, wie ohne Zeit."""
    wurzel = _mappe_mit(tmp_path, 2)
    _neu_vermerkt(wurzel, 0, "2026-12-01T10:00:00Z", "2026-12-01T10:00:00Z")
    _sicht_mit_vermerkzeit(monkeypatch, server_modul)
    with _Flaeche(server_modul, wurzel) as adresse, _Offen(browser, adresse) as tab:
        tab.klicke("#stand a")
        tab.warte_auf(f"{_LAGE_NR}(1).fokus", frist=3)
        assert tab.werte(f"{_LAGE_NR}(0)")["kennung"] == ""


# ---------------------------------------------------------------------------- Satz 2

def test_ohne_bild_steht_kein_link(browser, server_modul, tmp_path):
    wurzel = _mappe_mit(tmp_path, 0)
    with _Flaeche(server_modul, wurzel) as adresse, _Offen(browser, adresse) as tab:
        assert tab.werte(_LINKS) == 0
        assert tab.werte(_STAND).startswith("0 Bilder")


def test_die_seite_hat_einen_link_mit_einzahl_bei_eins():
    """Quelltext, läuft auch ohne Chromium: die alte Zeile ist weg, die Einzahl da."""
    text = SEITE.read_text(encoding="utf-8")
    assert '" Bilder, " + d.laeufe.length' not in text
    assert '(n === 1 ? " Bild" : " Bilder") + " ansehen"' in text
    assert 'id = "juengstes-bild"' in text


# ---------------------------------------------- Satz 3: Bildbelege (nur mit --basetemp)

@pytest.mark.skipif("--basetemp" not in " ".join(sys.argv),
                    reason="Bildbelege nur mit --basetemp (Ablage der Belege)")
def test_bildbelege(browser, server_modul, tmp_path_factory, capsys):
    """Kopf und Ziel, je Fenster. Vorher (ohne Link) wird bis zur Karte gerollt und der
    Rollweg gemessen; nachher wird der Link geklickt. Die Mappe liegt ausserhalb der Ablage."""
    ablage = tmp_path_factory.getbasetemp()
    with tempfile.TemporaryDirectory() as ort:
        wurzel = _mappe_mit(Path(ort), 1)
        with _Flaeche(server_modul, wurzel) as adresse:
            for breite, hoehe in FENSTER:
                with _Offen(browser, adresse, breite, hoehe) as tab:
                    hat_link = tab.werte(_LINKS) == 1
                    stand = "nachher" if hat_link else "vorher"
                    # Kein Plattenpfad im Beleg (Visbox-Regel 3): das Feld zeigt sonst den
                    # Ort der Probe-Mappe. Ohne Eingabe-Ereignis, die Seite merkt nichts davon.
                    tab.werte("document.getElementById('ordner').value = ''")
                    time.sleep(0.3)
                    tab.bild(ablage / f"{stand}-{breite}x{hoehe}-kopf.png")
                    if hat_link:
                        tab.klicke("#stand a")
                    else:
                        tab.werte("""(() => { const k = document.querySelectorAll(
                            '#bilder .bild'); k[k.length - 1].scrollIntoView(); })()""")
                    time.sleep(0.3)
                    lage = tab.werte(_LAGE)
                    tab.bild(ablage / f"{stand}-{breite}x{hoehe}-ziel.png")
                    with capsys.disabled():
                        print(f"\nA0851 {stand} {breite}x{hoehe}: Kopf «{tab.werte(_STAND)}», "
                              f"Rollweg zur Karte {lage['rollweg']} px, "
                              f"Fokus auf der Karte {lage['fokus']}")
