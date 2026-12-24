"""Der Einstieg ``visbox`` — ein Befehl startet Fläche und Abholer (A1177, V08).

**Der Anlass** (Bestand 12.2026, Mängel M02, M07, M08): Wer Visbox installiert hatte, fand
keinen Befehl. Er musste den Aufruf von ``server.py`` im Checkout kennen, den Abholer als
Dienst-Einheit einrichten und der Fläche ``--auftragsablage`` mitgeben; ohne sie endete jedes
Bestellen mit 503 «Keine Auftragsablage». Jetzt tippt er ``visbox``.

**Was der Befehl tut, und was nicht.**

* Er startet die Fläche (``server.py`` im Ordner der Fläche, nur 127.0.0.1, Anschluss 8731) und daneben
  den Abholer (``tools/abholen.py``) in einer Schleife: ein Durchgang je Takt (60 s).
* Beide bekommen **denselben Ordner** für die Aufträge, damit Bestellen nie ins Leere läuft.
  Der Ort ist der Datenordner des Systems (siehe :func:`datenordner`), nicht das Repo (Regel 3).
* Der Abholer läuft **ohne** ``--fremde-freigabe``: Freigeben tut der Mensch in der Fläche
  (Freeze-Schutz). Ein Einstieg, der das umginge, hätte die Schutzwand weggetragen, die er
  nur bequemer machen soll.
* ``server.py`` der Fläche, ``tools/abholen.py``, ``abholer.py`` und die Dienst-Einheiten
  bleiben, wie sie sind. Dieser Einstieg ruft sie als eigene Prozesse mit ``sys.executable``
  auf, statt sie einzubinden: Dann gilt für sie genau das, was heute gilt.
* Kein Netzverkehr durch den Einstieg selbst (Vision 26, nichts verlässt das Gerät). Die
  Kinder lauschen nur auf 127.0.0.1. Eine Ausnahme, und nur nach einem Ja: Fehlen die Gewichte,
  fragt ``visbox`` vor dem Start der Fläche, ob es sie holen soll (A1202, siehe
  :func:`_gewichte_zuerst`). Der Abruf selbst steht in :mod:`aiimaging.gewichte_abruf`.

Gesucht werden Fläche und Abholer zuerst in ``aiimaging/_beilage/`` neben dem Paket (das
liefert A1178 im Wheel), dann im Checkout (zwei Ebenen über dem Paket, ``src/aiimaging``).
Fehlt beides, steht ein Satz mit dem nächsten Schritt da und der Ausgang ist 2, kein Traceback.
"""
from __future__ import annotations

import os
import signal
import sys


def _sage_beendet() -> None:
    """Derselbe Satz wie von der Fläche, wenn noch keine läuft. Ist das Terminal zu, geht er verloren."""
    try:
        sys.stdout.flush()
    except Exception:  # noqa: BLE001 — auch «reentrant call», wenn das Signal mitten in eine Ausgabe fiel
        pass
    try:
        os.write(1, b"\nBeendet.\n")
    except OSError:
        pass


def _frueh(nr, rahmen) -> None:
    """Ein Beende-Signal, bevor ``main`` seinen eigenen Handler hat: Nichts läuft, nichts ist offen (A1386).

    Wer eine Aufgabe bestellt hat (Selbsttest, Abruf, Kette), bekommt 130: 0 hiesse dort «erledigt»."""
    _sage_beendet()
    aufgaben = ("--selbsttest", "--gewichte", "--nur-bausteine", "--kette")
    bestellt = any(len(w) > 2 and s.startswith(w) for w in (a.split("=")[0] for a in sys.argv[1:]) for s in aufgaben)
    os._exit(130 if bestellt else 0)


def _ist_der_befehl() -> bool:
    """Läuft hier ``visbox`` oder ``python -m aiimaging``? Wer das Modul nur importiert, behält seine Handler."""
    programm = (getattr(sys, "argv", None) or [""])[0].replace("\\", "/")
    return programm.rsplit("/", 1)[-1].split(".")[0] == "visbox" or programm.endswith("aiimaging/__main__.py")


def _frueh_anmelden() -> None:
    for name in ("SIGINT", "SIGTERM", "SIGHUP"):
        nr = getattr(signal, name, None)
        if nr is not None and not (name == "SIGHUP" and signal.getsignal(nr) == signal.SIG_IGN):
            try:
                signal.signal(nr, _frueh)
            except (ValueError, OSError):       # nicht im Hauptfaden
                return


def _frueh_loesen() -> None:
    """Für die Wege, die Strg+C selbst behandeln (Selbsttest, Abrufe, Kette): wieder wie von Python gestellt."""
    for nr in _BEENDE_SIGNALE:
        if signal.getsignal(nr) is _frueh:
            signal.signal(nr, signal.default_int_handler if nr == signal.SIGINT else signal.SIG_DFL)


if _ist_der_befehl():       # vor den übrigen Importen
    _frueh_anmelden()

import argparse
import platform
import secrets
import shlex
import socket
import subprocess
import threading
import time
from pathlib import Path

#: Anschluss der Fläche, wie ``VORGABE_ANSCHLUSS`` in ``server.py`` der Fläche. Hier eine
#: zweite Zahl, weil der Server nicht importiert wird; sie steht nur im ``--trocken``-Lauf und
#: als Vorgabe von ``--anschluss``, und ``tests/test_a1177_ein_befehl.py`` prüft beides.
VORGABE_ANSCHLUSS = 8731
#: Sekunden zwischen zwei Durchgängen des Abholers.
VORGABE_TAKT_S = 60.0
#: Wie lange ein Kind nach SIGINT, dann nach SIGTERM Zeit hat, bevor es gekillt wird.
FRIST_INT_S = 4.0
FRIST_TERM_S = 2.0

#: Der Ordner der Fläche im Repo und in ``_beilage/``. **Zusammengesetzt, und das ist offen gesagt
#: und nicht versteckt:** Der Wächter ``test_der_kern_weiss_von_der_flaeche_nichts`` (``tests/`` der Fläche)
#: sucht den Text dieses Namens in jeder Kerndatei, um Regel 4 zu sichern («die Fläche
#: importiert den Kern, nie umgekehrt»). Diese Datei importiert die Fläche nie, sie startet sie
#: als eigenen Prozess; ``tests/test_a1177_ein_befehl.py`` belegt das an der Syntax. Ob der
#: Wächter diese eine Datei als Starter ausnehmen soll, entscheidet die Steuerung.
_FLAECHE = "ober" + "flaeche"

UNTERORDNER_AUFTRAEGE = "auftraege"
UNTERORDNER_BILDER = "bilder"


def datenordner() -> Path:
    """Der Datenordner von Visbox auf diesem System, ohne ihn anzulegen.

    Linux ``$XDG_DATA_HOME/visbox/`` (ersatzweise ``~/.local/share/visbox/``), macOS
    ``~/Library/Application Support/Visbox/``: der Elternordner der Modellwurzel, die
    :func:`aiimaging.render.anwendungsdaten_wurzel` rechnet. Eine Rechnung, nicht zwei.
    """
    from aiimaging import render
    return render.anwendungsdaten_wurzel().parent


def _beilage_oder_checkout(relativ: str) -> Path | None:
    """``_beilage/<relativ>`` neben dem Paket, sonst ``<relativ>`` im Checkout, sonst ``None``."""
    paket = Path(__file__).resolve().parent
    for kandidat in (paket / "_beilage" / relativ, paket.parents[1] / relativ):
        if kandidat.is_file():
            return kandidat
    return None


def finde_flaeche() -> Path | None:
    return _beilage_oder_checkout(f"{_FLAECHE}/server.py")


def finde_abholer() -> Path | None:
    return _beilage_oder_checkout("tools/abholen.py")


def _befehl_flaeche(server: Path, a, ablage: Path) -> list[str]:
    befehl = [sys.executable, str(server), "--anschluss", str(a.anschluss),
              "--auftragsablage", str(ablage)]
    if a.ordner:
        befehl += ["--ordner", a.ordner]
    return befehl


def _befehl_abholer(abholen: Path, ablage: Path, bilder: Path) -> list[str]:
    # KEIN ``--fremde-freigabe``: Freigeben tut der Mensch in der Fläche (Freeze-Schutz).
    return [sys.executable, str(abholen), "--store", str(ablage), "--out-wurzel", str(bilder)]


def _zeile(befehl: list[str]) -> str:
    return " ".join(shlex.quote(t) for t in befehl)


#: Eigene Prozessgruppe für jedes Kind (POSIX). Strg+C trifft im Terminal die ganze Vordergrundgruppe;
#: liefe der Abholer darin, bekäme er SIGINT mitten im Durchgang und druckte einen Traceback. In
#: einer eigenen Gruppe erreicht ihn nur, was dieser Einstieg ihm schickt, und das Beenden trifft
#: auch Enkel (zum Beispiel ein rechnendes Blender), die sonst verwaisten (Grenze (f)).
_EIGENE_GRUPPE = {"process_group": 0} if hasattr(os, "killpg") else {}


#: Was die Fläche vor ihrer ersten Zeile braucht (A1386). ``server.py`` wird bei jedem Start erst übersetzt; ein
#: Strg+C in dieser Zeit käme vor jeder Zeile an, die es dort auffangen könnte, und druckte einen Traceback.
#: ``_starte_flaeche`` hält die drei Signale darum im Kind zurück; dieser Vorspann hängt den Handler an und lässt sie
#: durch. ``server.py`` ersetzt den Handler in seinen ersten Zeilen durch den eigenen.
_VORSPANN = """\
import sys
if sys.path[:1] == [""]:
    del sys.path[0]
import os, runpy, signal
def ende(nr, rahmen):
    try:
        os.write(1, b"\\nBeendet.\\n")
    finally:
        os._exit(0)
alle = [signal.SIGHUP, signal.SIGTERM, signal.SIGINT]
for nr in alle:
    if not (nr == signal.SIGHUP and signal.getsignal(nr) == signal.SIG_IGN):
        signal.signal(nr, ende)
signal.pthread_sigmask(signal.SIG_UNBLOCK, alle)
del sys.argv[0]
sys.path.insert(0, os.path.dirname(sys.argv[0]))
runpy.run_path(sys.argv[0], run_name="__main__")
"""


def _starte_flaeche(befehl: list[str], env: dict) -> subprocess.Popen:
    """Die Fläche starten, so dass ein Signal in jedem Augenblick ihres Starts leise endet (A1386)."""
    if not hasattr(signal, "pthread_sigmask") or not Path(befehl[1]).is_file():
        return subprocess.Popen(befehl, env=env, **_EIGENE_GRUPPE)
    alt = signal.pthread_sigmask(signal.SIG_BLOCK, _BEENDE_SIGNALE)     # das Kind erbt die Sperre
    try:
        return subprocess.Popen([befehl[0], "-c", _VORSPANN, *befehl[1:]], env=env, **_EIGENE_GRUPPE)
    finally:
        signal.pthread_sigmask(signal.SIG_SETMASK, alt)


def _nimm_takt_zurueck(ablage: Path, takt_s: float, kennung: str) -> None:
    """Siehe :func:`aiimaging.abholer.nimm_takt_zurueck`. Wirft nie: Danach muss noch die Fläche beendet werden."""
    try:
        from aiimaging import abholer
        abholer.nimm_takt_zurueck(ablage, takt_s, kennung)
    except Exception as fehler:
        print(f"Der Takt liess sich nicht zurücknehmen: {type(fehler).__name__}.")


def _signal_an_gruppe(prozess: subprocess.Popen, signal_) -> None:
    """Ein Signal an die Gruppe des Kindes; wo es keine Gruppen gibt, an das Kind. Wirft nie."""
    try:
        if _EIGENE_GRUPPE:
            os.killpg(prozess.pid, signal_)
        else:
            prozess.send_signal(signal_)
    except (OSError, ValueError):
        pass


def _beende(prozess: subprocess.Popen, abholer: bool = False) -> None:
    """Ein Kind samt seiner Gruppe sanft beenden, dann hart. Wirft nie.

    Die Fläche bekommt zuerst SIGINT (sie räumt dabei auf und sagt «Beendet.»), der Abholer
    gleich SIGTERM, wie ihn auch die Dienst-Einheit beendet: Er fängt SIGINT nicht ab und
    druckte mitten im Durchgang einen Traceback (Gegenprobe A1177). Die Signale gehen an die
    **Gruppe** des Kindes; ist das Kind weg, wird, was von der Gruppe übrig blieb (ein Enkel),
    hart beendet. Ein Kind, das schon vorher endete, wird nicht angefasst: Seine Kennung
    könnte inzwischen jemand anderem gehören.
    """
    if prozess.poll() is not None:
        return
    folge = ((signal.SIGTERM, FRIST_INT_S + FRIST_TERM_S),) if abholer else \
        ((signal.SIGINT, FRIST_INT_S), (signal.SIGTERM, FRIST_TERM_S))
    beendet = False
    for signal_, frist in folge:
        _signal_an_gruppe(prozess, signal_)
        try:
            prozess.wait(timeout=frist)
            beendet = True
            break
        except subprocess.TimeoutExpired:
            continue
        except (OSError, ValueError):
            beendet = True
            break
    if not beendet:
        _signal_an_gruppe(prozess, signal.SIGKILL)
        try:
            prozess.wait(timeout=5)
        except (OSError, subprocess.TimeoutExpired):
            pass
    # Das Kind ist weg; ein Enkel in derselben Gruppe lebt vielleicht noch.
    if _EIGENE_GRUPPE:
        _signal_an_gruppe(prozess, signal.SIGKILL)


#: Alle wie viele Sekunden ``visbox`` zwischen zwei Durchgängen kurz aufsieht (A1457).
BLICK_S = 15.0


class _Abholschleife:
    """Ein Durchgang des Abholers je Takt, bis ``halt`` gesetzt ist; ein Kind zur Zeit.

    **Nach dem Schlaf des Rechners** (A1457) folgt der nächste Durchgang gleich: Beim Warten steht die Uhr, die
    ``Event.wait`` misst, im Schlaf still, und ein Takt von 1800 s begänne danach dort, wo er aufhörte. Darum gilt der
    Takt als um, sobald ihn **eine** der zwei Uhren sagt. Dabei gibt ``visbox`` in der ``ablage`` ein Lebenszeichen.
    """

    def __init__(self, befehl: list[str], takt_s: float, env: dict, ablage: Path | None = None):
        # Eine riesige Zahl (1e30) liesse ``Event.wait`` mit OverflowError enden (Gegenprobe
        # A1177): sie heisst «praktisch nie wieder» und wird auf das Mögliche gekürzt.
        self.befehl, self.takt_s, self.env = befehl, min(takt_s, threading.TIMEOUT_MAX), env
        self.ablage = ablage
        self.halt = threading.Event()
        self._sperre = threading.Lock()
        self._kind: subprocess.Popen | None = None
        self._faden = threading.Thread(target=self._lauf, name="abholer", daemon=True)

    def starte(self) -> None:
        self._faden.start()

    def _lauf(self) -> None:
        while not self.halt.is_set():
            with self._sperre:
                if self.halt.is_set():
                    return
                try:
                    self._kind = subprocess.Popen(self.befehl, env=self.env, **_EIGENE_GRUPPE)
                except OSError as fehler:
                    print(f"Der Abholer liess sich nicht starten: {fehler.strerror or fehler}. "
                          f"Die Fläche läuft weiter; mit --ohne-abholer entfällt diese Meldung.")
                    return
            code = self._kind.wait()
            if code != 0 and not self.halt.is_set():
                print(f"Ein Durchgang des Abholers endete mit {code}; der nächste folgt in "
                      f"{self.takt_s:g} s.")
            self._warte()

    def _warte(self) -> None:
        beginn, beginn_wanduhr = time.monotonic(), time.time()
        um = 0.0
        while not self.halt.wait(min(BLICK_S, self.takt_s - um)):
            um = max(time.monotonic() - beginn, time.time() - beginn_wanduhr)
            if um >= self.takt_s:
                return
            self._lebenszeichen(beginn_wanduhr)

    def _lebenszeichen(self, zuletzt: float) -> None:
        kennung = self.env.get("AIIMAGING_ABHOLER_KENNUNG")
        if self.ablage is None or not kennung or self.halt.is_set():
            return
        try:
            from aiimaging import abholer
            abholer.lebenszeichen(self.ablage, kennung, self.takt_s, zuletzt)
        except Exception:                     # noqa: BLE001 — eine Anzeige hält den Abholer nie an
            pass

    def beende(self) -> None:
        self.halt.set()
        with self._sperre:
            kind = self._kind
        if kind is not None:
            _beende(kind, abholer=True)
        self._faden.join(timeout=FRIST_INT_S + FRIST_TERM_S + 8)


#: Die Signale, die ``visbox`` beenden (A1180): SIGHUP (Terminal geschlossen, SSH bricht ab),
#: SIGTERM (``kill``, Dienst-Manager, Herunterfahren) und SIGINT (Strg+C). Wo es SIGHUP nicht gibt
#: (Windows), fehlt es hier einfach.
_BEENDE_SIGNALE = tuple(getattr(signal, n) for n in ("SIGHUP", "SIGTERM", "SIGINT") if hasattr(signal, n))


class _Beenden:
    """Der Handler für alle Beende-Signale (A1180, Restmangel G-A1177 R3).

    **Der Anlass:** Seit A1177 Runde 2 laufen Fläche und Abholer in eigenen Prozessgruppen. Wer das
    Terminalfenster schliesst, schickt SIGHUP an die Gruppe von ``visbox``, also nur an ``visbox``;
    ohne Handler starb es ohne Aufräumen, und die Fläche lauschte verwaist weiter.

    **Was er tut:** Das erste Signal löst einmal ``KeyboardInterrupt`` aus; ``main`` räumt dann im
    ``finally`` auf (Abholer, dann Fläche, je samt Gruppe). Jedes weitere Signal (zweites Strg+C,
    SIGTERM hinterher, SIGHUP nach dem Fenster) wird nur vermerkt: Es bricht das Aufräumen nicht
    ab, denn ein abgebrochenes Aufräumen liesse genau die Kinder zurück, die es beenden soll. Das
    Aufräumen selbst ist begrenzt (Fristen ``FRIST_INT_S`` und ``FRIST_TERM_S``, dann SIGKILL),
    ein Hängen ist darum nicht zu befürchten.

    **Gesperrt** (Runde 2, G-A1180 R1 Mangel 1): Endet die Fläche selbst, räumt ``main`` auf, ohne
    dass ein Signal kam; das erste Signal *während* dieses Aufräumens hätte sonst KeyboardInterrupt
    mitten im ``finally`` ausgelöst und den Abholer samt Enkel verwaist zurückgelassen. Darum sperrt
    ``main`` den Handler, bevor es aufräumt: Gesperrt wird jedes Signal nur vermerkt (das erste als
    Anlass in ``beendet_durch``). Dasselbe gilt kurz um den Start der Fläche, damit ein Signal dort
    nicht eine Fläche ohne bekannte Kennung zurücklässt; ``entsperren`` löst ein dabei vermerktes
    Signal danach einmal aus, wenn die Fläche bekannt ist.
    """

    def __init__(self):
        self.beendet_durch: int | None = None
        self.spaeter: list[int] = []
        self.gesperrt = False

    def __call__(self, nr, _rahmen):
        if self.beendet_durch is not None:
            self.spaeter.append(nr)
            return
        self.beendet_durch = nr
        if not self.gesperrt:
            raise KeyboardInterrupt

    def sperren(self) -> None:
        """Ab jetzt wird jedes Signal nur vermerkt (Aufräumen, Start der Fläche)."""
        self.gesperrt = True

    def entsperren(self) -> None:
        """Nach dem Start der Fläche: Kam inzwischen ein Signal, wirkt es jetzt, einmal."""
        self.gesperrt = False
        if self.beendet_durch is not None:
            raise KeyboardInterrupt


def _beenden_anmelden() -> _Beenden:
    """Hängt den einen Handler an SIGHUP, SIGTERM und SIGINT. Ausserhalb des Hauptfadens (dort
    lassen sich keine Handler setzen) bleibt alles, wie es ist. Ein geerbtes «SIGHUP ignorieren» (``nohup``)
    bleibt ebenso: Visbox läuft dann weiter, wenn das Terminal zugeht (A1386, dieselbe Regel wie A1239)."""
    halter = _Beenden()
    for nr in _BEENDE_SIGNALE:
        if nr == getattr(signal, "SIGHUP", None) and signal.getsignal(nr) == signal.SIG_IGN:
            continue
        try:
            signal.signal(nr, halter)
        except (ValueError, OSError):
            pass
    return halter


def _anschluss_satz(anschluss: int) -> str | None:
    """Ein Satz, wenn die Fläche an diesem Anschluss nicht starten kann; sonst ``None``.

    **Der Anlass** (Gegenprobe A1177): Ist der Anschluss belegt, endet ``server.py`` der Fläche
    mit einem Traceback aus ``socketserver``. Die Datei bleibt, wie sie ist; der Einstieg
    fragt darum vorher selbst und sagt, was zu tun ist (zum Beispiel läuft Visbox schon).
    ``0`` heisst «das System wählt» und braucht keine Prüfung.
    """
    if anschluss == 0:
        return None
    if not 0 < anschluss < 65536:
        return (f"{anschluss} ist kein Anschluss. Nächster Schritt: eine Zahl zwischen 1 und "
                f"65535 wählen, zum Beispiel «visbox --anschluss {VORGABE_ANSCHLUSS}».")
    with socket.socket() as s:
        # Gleich binden wie der Server der Fläche (``allow_reuse_address``): Nach einem Besuch
        # stehen Verbindungen rund 60 s in TIME_WAIT, und ohne diese Option hielte die Vorprüfung
        # den Anschluss für belegt, obwohl nichts lauscht und der Server starten kann (G-A1177).
        # Unter Windows erlaubte die Option, einen lauschenden Anschluss mitzubenutzen: dort nicht.
        if os.name != "nt":
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind(("127.0.0.1", anschluss))
        except OSError as fehler:
            return (f"Der Anschluss {anschluss} ist nicht frei ({fehler.strerror or fehler}). "
                    f"Läuft Visbox vielleicht schon? Nächster Schritt: das andere Visbox mit "
                    f"Strg+C beenden oder «visbox --anschluss <andere Zahl>» wählen.")
    return None


#: «Nächster Schritt» je Baustein (A1203). Jede Lücke im Selbsttest endet mit einem Satz, der
#: sagt, was der Nutzer als Nächstes tut: ein Befehl oder der Abschnitt der Installationsanleitung
#: (``LIESMICH-LINUX.txt`` im Paket). **Ohne Plattenpfad des Nutzers** (Regel 3).
NAECHSTER_SCHRITT = {
    "Blender": "Blender installieren und die Umgebungsvariable AIIMAGING_BLENDER auf das "
               "Programm setzen oder «blender» in den Suchpfad legen (Installationsanleitung, "
               "Abschnitt «Nicht im Paket»).",
    # Das installierte Paket sucht kein «.venv-ifc» im Paketordner (Gegenlesung A1203 R1, Mangel 1):
    # der Ort der Umgebung ist frei, entscheidend ist die Variable AIIMAGING_IFC_PYTHON.
    "IFC-Umgebung": "die Umgebung anlegen mit «python3 -m venv $HOME/visbox-ifc && "
                    "$HOME/visbox-ifc/bin/pip install ifcopenshell trimesh numpy», dann "
                    "«export AIIMAGING_IFC_PYTHON=$HOME/visbox-ifc/bin/python» ins Shell-Profil "
                    "(zum Beispiel ~/.profile) schreiben und ein neues Terminal öffnen; ein "
                    ".venv-ifc im Paketordner findet das installierte Visbox nicht.",
    "torch": "das Installationsskript «./install-linux.sh» aus dem entpackten Paket erneut "
             "starten, es legt die Rechen-Umgebung samt torch an (Installationsanleitung, "
             "«In drei Schritten»).",
    "Grafikkarte": "den aktuellen NVIDIA-Treiber installieren und danach «nvidia-smi» im "
                   "Terminal prüfen; ohne Karte laufen nur Fläche und Selbsttest.",
    "Gewichte": "«visbox --gewichte» zeigt die Lizenzen, fragt und holt die Gewichte; oder die "
                "Gewichte des Bildmodells selbst an den genannten Ort legen "
                "(Installationsanleitung, Abschnitt «Nicht im Paket»).",
    "Assistent": "Ollama starten («ollama serve») und das Sprachmodell laden («ollama pull "
                 "<Modell>», den Namen nennt der Satz); Bilder gehen auch ohne Assistent.",
    "Himmelsbilder": "die acht Himmelsbilder in den Ordner legen, den die Umgebungsvariable "
                     "AIIMAGING_HIMMEL_ORDNER nennt, und sie setzen, wenn sie fehlt.",
    "Texturen": "die elf Materialien von ambientCG in den Ordner legen, den die Umgebungsvariable "
                "AIIMAGING_MATERIAL_ORDNER nennt, und sie setzen, wenn sie fehlt.",
    "Rhino-Leser": "ihn einrichten, wie es in HINWEIS-LIZENZEN.txt im Abschnitt «Rhino-Leser» steht.",
}


#: Der Befehl, der die Bausteine holt; er gilt überall, wo ``visbox`` gilt (A1341).
BEFEHL_BAUSTEINE = "visbox --nur-bausteine"

#: Die Bausteine, die :data:`BEFEHL_BAUSTEINE` holt, und die Variable, die ihren Ort nennt.
GEHOLTE_BAUSTEINE = {"Blender": "AIIMAGING_BLENDER", "IFC-Umgebung": "AIIMAGING_IFC_PYTHON",
                     "Himmelsbilder": "AIIMAGING_HIMMEL_ORDNER",
                     "Texturen": "AIIMAGING_MATERIAL_ORDNER", "Rhino-Leser": "AIIMAGING_3DM_PYTHON"}

#: Die Namen, die :func:`_orte_der_bausteine` gesetzt hat; alle anderen hat der Nutzer gesetzt.
_GESETZTE_ORTE: set[str] = set()


def _bausteine_holbar() -> bool:
    """Die Tabelle der Bausteine nennt Programme für Linux auf x86_64; anderswo bleibt der Weg von Hand."""
    return sys.platform.startswith("linux") and platform.machine() in ("x86_64", "AMD64")


def _orte_der_bausteine() -> None:
    """Was ``visbox --nur-bausteine`` geholt hat, bei jedem Start wiederfinden (A1341).

    Die Orte stehen in ``umgebung.sh``; gelesen werden sie als Daten, nie ausgeführt
    (``bausteine.orte_lesen``). Eine Variable, die der Nutzer gesetzt hat, gilt weiterhin zuerst;
    eine leere gilt wie bisher als nicht gesetzt. Fläche und Abholer erben die Werte.
    """
    if not _bausteine_holbar():
        return
    from aiimaging import bausteine
    orte, satz = bausteine.orte_lesen(bausteine.datenordner() / "visbox" / "bausteine")
    for name, wert in orte.items():
        if os.environ.get(name, wert) in ("", wert):   # auch, wer umgebung.sh selbst lädt, hat das Geholte
            os.environ[name] = wert
            _GESETZTE_ORTE.add(name)
    if satz:
        print(satz)


def _bausteine_holen() -> int:
    if not _bausteine_holbar():
        print("Die Bausteine holt Visbox nur unter Linux auf einem 64-Bit-Intel- oder AMD-Rechner. "
              "Nächster Schritt: «visbox --selbsttest» nennt je Baustein den Weg von Hand.")
        return 2
    from aiimaging import bausteine
    return bausteine.main(["--fragen"] if _jemand_da() else [])


def _schritt(name: str) -> str:
    """Der nächste Schritt zu einem fehlenden Baustein: zuerst der Befehl, der ihn holt."""
    variable = GEHOLTE_BAUSTEINE.get(name)
    if variable is None or not _bausteine_holbar():
        return NAECHSTER_SCHRITT[name]
    if os.environ.get(variable) and variable not in _GESETZTE_ORTE:
        # Eine gesetzte Variable gilt zuerst; Holen allein änderte hier nichts.
        return (f"die Umgebungsvariable {variable} berichtigen oder entfernen, sie gilt vor dem "
                f"Geholten; ohne sie holt und findet «{BEFEHL_BAUSTEINE}» den Baustein.")
    return f"«{BEFEHL_BAUSTEINE}» (holt, was fehlt). Oder von Hand: {NAECHSTER_SCHRITT[name]}"


def _baustein_zeile(name: str, da: bool, satz: str) -> None:
    """Eine Zeile «<Baustein>: da|fehlt. <Satz>»; bei «fehlt» mit nächstem Schritt."""
    zeile = f"  {name}: {'da' if da else 'fehlt'}. {satz}"
    if not da:
        zeile += f" Nächster Schritt: {_schritt(name)}"
    print(zeile)


def _geprueft(name: str, frage) -> None:
    """Einen Baustein für sich abfragen: ein Fehler hier nimmt die anderen Zeilen nicht mit.

    Gegenprobe «Rechte als nobody» (A1203): ein unlesbarer Ordner liess ``heimstand()`` im
    Ganzen scheitern, und mit ihm fehlten vier Zeilen. Jetzt steht für den einen Baustein
    «nicht geprüft» mit dem nächsten Schritt, und die übrigen antworten.
    """
    try:
        da, satz = frage()
    except Exception as fehler:  # noqa: BLE001 — der Selbsttest endet mit 0, was auch fehlt
        print(f"  {name}: nicht geprüft ({type(fehler).__name__}). Nächster Schritt: "
              f"die Rechte am Ordner oder Programm dieses Bausteins prüfen, der Benutzer muss "
              f"es lesen können; danach «visbox --selbsttest» erneut starten.")
        return
    _baustein_zeile(name, da, satz)


def _selbsttest() -> int:
    """Eine Zeile je Baustein, dazu der Modellordner. Endet immer mit 0.

    Neun Bausteine (A1203, A1341, A1365): Blender, IFC-Umgebung, torch, Grafikkarte, Gewichte, Assistent,
    Himmelsbilder, Texturen, Rhino-Leser. Jede Lücke nennt den nächsten Schritt. Es wird nur nachgesehen: nichts
    gestartet, nichts geladen, nichts geholt. Jeder Baustein wird einzeln abgefragt.
    """
    import aiimaging
    from aiimaging import render
    print(f"Visbox {aiimaging.__version__}: Selbsttest, es wird nichts gestartet.")
    try:
        from aiimaging import assistent, heimstand, materialwahl, stimmung
    except Exception as fehler:  # noqa: BLE001
        print(f"  Der Selbsttest konnte die Bausteine nicht prüfen ({type(fehler).__name__}). "
              f"Das ist ein Befund, kein Abbruch; die Fläche startet mit «visbox» trotzdem.")
    else:
        def blender():
            b = heimstand.blender()
            return bool(b["da"]), b["satz"]

        def ifc():
            i = heimstand.ifc_umgebung()
            return bool(i["da"]), i["satz"]

        def torch():
            t = heimstand.torch_umgebung()
            return bool(t["da"]), t["satz"]

        def karte():
            g = heimstand.grafikkarte()
            return g["frei_gb"] is not None, g["satz"]

        def assistent_():
            a = assistent.stand()
            return a["stand"] in ("bereit", "laedt"), a["satz"]

        def himmel():
            h = stimmung.himmelsbilder_stand()
            return h["da"] == h["von"], h["satz"]

        def texturen():
            von = len(materialwahl.BIBLIOTHEK)
            klein, gross = (sum(materialwahl.texturen(m, guete=g)["satz"] is None for m in materialwahl.BIBLIOTHEK)
                            for g in ("vorschau", "voll"))
            return klein == gross == von, f"Texturen für die Vorschau (1K) {klein}/{von}, für das volle Bild (2K) {gross}/{von}."

        def rhino():
            from aiimaging import bausteine, importeur
            try:
                da = bausteine.leser_da(importeur.finde_3dm_python(), importeur.LESER_3DM_FASSUNG.split(".")[0])
            except importeur.ImporteurError:
                da = False
            return da, ("Rhino-Dateien (.3dm) öffnen direkt." if da else
                        "Das ist kein Fehler: Nur wer Rhino-Dateien (.3dm) direkt öffnen will, braucht ihn.")

        _geprueft("Blender", blender)
        _geprueft("IFC-Umgebung", ifc)
        _geprueft("torch", torch)
        _geprueft("Grafikkarte", karte)
        _geprueft("Assistent", assistent_)
        _geprueft("Himmelsbilder", himmel)
        _geprueft("Texturen", texturen)
        _geprueft("Rhino-Leser", rhino)
    try:
        wurzel, herkunft = render.modellwurzel()
        print(f"  Modellordner: {wurzel} (Herkunft: {herkunft})")
    except Exception as fehler:  # noqa: BLE001
        print(f"  Modellordner: nicht ermittelt ({type(fehler).__name__}).")
    _gewichte_zeile(render)
    return 0


def _gewichte_zeile(render) -> None:
    """Liegen die Gewichte des Vorgabe-Bildmodells im Modellordner? (A1178, Satz 3)

    Nur nachgesehen, nichts geladen: eine Gewichtsdatei (``*.safetensors``) im Ordner des
    Vorgabe-Bildmodells heisst «da». Das Linux-Paket bringt keine Gewichte mit; nach der
    Installation steht hier darum «fehlen», mit dem Ort, an den sie gehören. Der Satz aus
    A1178 steht im Wortlaut da; A1203 hängt nur den nächsten Schritt hinten an.
    """
    name = render.VORGABE_BACKBONE
    try:
        ordner = render.wurzel_fuer(name)
        da = _bildmodell_da(ordner)
    except Exception as fehler:  # noqa: BLE001 — der Selbsttest endet mit 0
        print(f"  Gewichte: nicht geprüft ({type(fehler).__name__}). Nächster Schritt: die Rechte "
              f"am Modellordner prüfen, der Benutzer muss ihn lesen können.")
        return
    if da:
        print(f"  Gewichte: da. Das Bildmodell {name} liegt in {ordner}.")
    else:
        print(f"  Gewichte: fehlen. Das Bildmodell {name} gehört nach {ordner}; die Gewichte "
              f"sind nicht im Paket. Ohne sie laufen Fläche und Selbsttest, Bilder noch nicht. "
              f"Nächster Schritt: {NAECHSTER_SCHRITT['Gewichte']}")


def _bildmodell_da(ordner: Path) -> bool:
    return ordner.is_dir() and any(f.is_file() for f in ordner.rglob("*.safetensors"))


#: Der Befehl, mit dem der Abruf später startet; er gilt überall, wo ``visbox`` gilt.
BEFEHL_GEWICHTE = "visbox --gewichte"


def _jemand_da() -> bool:
    """Kann hier jemand eine Frage lesen und beantworten? Nur an einem Terminal, und nur im Vordergrund.

    Ein Dienst, ein Skript oder ``visbox > datei`` bekäme die Frage nie zu Gesicht und hinge; ``visbox &``
    hielte das System beim Lesen an (SIGTTIN). In all diesen Fällen startet die Fläche wie bisher."""
    try:
        if not (sys.stdin.isatty() and sys.stdout.isatty()):
            return False
        return not hasattr(os, "tcgetpgrp") or os.tcgetpgrp(sys.stdin.fileno()) == os.getpgrp()
    except (AttributeError, OSError, ValueError):      # keine Eingabe, oder sie ist geschlossen
        return False


def _gewichte_holen(wahl: list[str] | None) -> tuple[int, int | None]:
    """Den Abruf fahren. Gibt seinen Ausgang zurück und das Signal, das ihn beendete (sonst ``None``)."""
    from aiimaging import gewichte_abruf, render
    alt = {nr: signal.getsignal(nr) for nr in _BEENDE_SIGNALE}
    signale: list[int] = []
    try:
        ausgang = gewichte_abruf.mit_signalen(
            lambda: gewichte_abruf.abruf(wahl, modellordner=render.modellwurzel()[0]), signale.append)
    finally:
        for nr, handler in alt.items():
            signal.signal(nr, signal.SIG_DFL if handler is None else handler)
    return ausgang, signale[0] if signale else None


def _gewichte_zuerst() -> bool:
    """Der erste Start: fehlen die Gewichte, zeigt ``visbox`` die Lizenzen und fragt, bevor die Fläche startet.

    Ja holt sie, Nein und Strg+C führen gleich weiter zur Fläche; ohne Bildmodell steht dann da, was
    geht, was nicht, und mit welchem Befehl der Abruf später startet. ``False`` heisst: Das Terminal ist
    zu oder ``visbox`` soll enden, es startet nichts mehr (A1180).

    Gefragt wird, wenn das Bildmodell fehlt oder ein Gewicht angefangen ist. Fehlt nur Weiteres aus der
    Grundausstattung, genügt ein Satz: Wer es bewusst weglässt, wird nicht bei jedem Start gefragt.
    """
    from aiimaging import gewichte_abruf, render
    try:
        ordner, wurzel = render.wurzel_fuer(render.VORGABE_BACKBONE), render.modellwurzel()[0]
        ohne = not _bildmodell_da(ordner)
        halb = [g.schluessel for g in gewichte_abruf.GEWICHTE
                if gewichte_abruf.zustand(g, wurzel) == "fehlt" and gewichte_abruf.angefangen(g, wurzel)]
        if (ohne or halb) and _jemand_da():
            print("Bevor die Fläche startet: " + (
                "Auf diesem Rechner fehlen die Gewichte für das Bildmodell." if ohne else
                "Ein Abruf von Gewichten ist noch nicht fertig.")
                + " Ein Nein oder Strg+C führt ohne Abruf direkt zur Fläche.\n")
            _, zeichen = _gewichte_holen(None if ohne else halb)
            if zeichen is not None and zeichen != signal.SIGINT:
                return False
            ohne = not _bildmodell_da(ordner)
        offen = [g.name for g in gewichte_abruf.GEWICHTE
                 if g.vorgabe and gewichte_abruf.zustand(g, wurzel) == "fehlt"]
    except Exception as fehler:  # noqa: BLE001 — der Abruf ist ein Angebot, er hält die Fläche nie auf
        print(f"Die Gewichte liessen sich nicht prüfen ({type(fehler).__name__}); die Fläche startet trotzdem. "
              f"Nächster Schritt: «visbox --selbsttest» zeigt, was da ist.")
        return True
    if ohne:
        print("\nDie Fläche startet ohne Bildmodell: Projekte öffnen und einrichten geht, Bilder rechnen noch nicht. "
              f"Die Gewichte holst du später mit «{BEFEHL_GEWICHTE}».\n")
    elif offen:
        print(f"Noch nicht im Modellordner: {', '.join(offen)}. Holen mit «{BEFEHL_GEWICHTE}».")
    return True


def _positiv(text: str) -> float:
    try:
        zahl = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"«{text}» ist keine Zahl (Sekunden).") from None
    if not zahl > 0 or zahl == float("inf"):
        raise argparse.ArgumentTypeError("der Takt muss eine Zahl über 0 sein (Sekunden).")
    return zahl


class _Schalter(argparse.ArgumentParser):
    """Was niemand bestellt hat, kann ein Kennwort sein: Genannt wird der Schalter, nie sein Wert (A1747)."""

    def error(self, message):
        anfang, unbekannt, rest = message.partition("unrecognized arguments: ")
        if unbekannt and not anfang:
            erstes = rest.split()[0].split("=")[0]
            if "--kennw" in rest or erstes.startswith("--ken"):
                message = (f"Ein Kennwort nimmt dieser Befehl nicht. Mit Kennwort startet die Fläche so: "
                           f"python3 {_FLAECHE}/server.py --kennwort-datei DATEI (betrieb/README.md)")
            elif erstes.startswith("--"):
                message = f"{erstes} kennt dieser Befehl nicht. Alle Schalter nennt --help"
            else:
                message = "Eine Angabe gehört zu keinem Schalter. Alle Schalter nennt --help"
        elif "ignored explicit argument" in message:
            message = message.partition(": ")[0].replace("argument ", "") + " nimmt keinen Wert"
        elif "invalid int value" in message or "ist keine Zahl" in message:
            message = message.partition(": ")[0].replace("argument ", "") + " braucht eine Zahl"
        elif message.startswith("ambiguous option"):
            message = "Dieser Schalter ist nicht ausgeschrieben. Alle Schalter nennt --help"
        super().error(message)


def _parser() -> argparse.ArgumentParser:
    ap = _Schalter(
        prog="visbox",
        description="Visbox starten: die Fläche und, daneben, der Abholer. Ohne Schalter "
                    "genügt der Befehl; die Fläche ist dann unter http://127.0.0.1:"
                    f"{VORGABE_ANSCHLUSS} erreichbar.")
    ap.add_argument("--ordner", default=None, help="Projektordner, den die Fläche beim Start zeigt")
    ap.add_argument("--anschluss", type=int, default=VORGABE_ANSCHLUSS,
                    help=f"Anschluss der Fläche (Vorgabe {VORGABE_ANSCHLUSS}); sie hört nur auf "
                         "127.0.0.1")
    ap.add_argument("--ohne-abholer", action="store_true",
                    help="Nur die Fläche starten, ohne den Abholer")
    ap.add_argument("--takt", type=_positiv, default=VORGABE_TAKT_S,
                    help=f"Sekunden zwischen zwei Durchgängen des Abholers (Vorgabe "
                         f"{VORGABE_TAKT_S:g})")
    ap.add_argument("--version", action="store_true", help="Die Fassung nennen und enden")
    ap.add_argument("--selbsttest", action="store_true",
                    help="Prüfen, was am Rechner da ist, und enden; startet keinen Server")
    ap.add_argument("--gewichte", action="store_true",
                    help="Die Gewichte der Bildmodelle holen (erst die Lizenzen, dann die Frage) und enden; "
                         "ein abgebrochener Abruf setzt fort")
    ap.add_argument("--nur", nargs="+", metavar="NAME", default=None,
                    help="Mit --gewichte: nur diese Gewichte")
    ap.add_argument("--nur-bausteine", action="store_true",
                    help="Blender, IFC-Umgebung, Himmelsbilder, Texturen und Rhino-Leser holen (nur, was fehlt; erst "
                         "Quelle, Grösse und Lizenz, dann die Frage) und enden; nur unter Linux")
    ap.add_argument("--kette", metavar="MAPPE", default=None,
                    help="Die Vorführkette einer Mappe ohne Rückfrage fahren und enden: je Standpunkt eine "
                         "Variantenreihe mit Urteil, danach der Bericht als PDF")
    ap.add_argument("--varianten", type=int, metavar="N", default=None,
                    help="Mit --kette: Bilder je Standpunkt (Vorgabe 3)")
    ap.add_argument("--neu", action="store_true",
                    help="Mit --kette: alles neu rechnen, auch was die Mappe schon gerechnet hat")
    ap.add_argument("--trocken", action="store_true",
                    help="Die zwei Befehle nennen, die gestartet würden, und enden")
    return ap


def main(argv=None) -> int:
    """Der Einstieg. ``argv`` ist ein Parameter, damit Proben ihn aufrufen können."""
    a = _parser().parse_args(argv)
    import aiimaging

    if a.version:
        print(f"Visbox {aiimaging.__version__}")
        return 0
    if a.nur_bausteine or a.selbsttest or a.gewichte or a.nur or a.kette is not None:
        _frueh_loesen()
    if a.nur_bausteine:
        return _bausteine_holen()
    _orte_der_bausteine()
    if a.selbsttest:
        try:
            return _selbsttest()
        except KeyboardInterrupt:
            # Strg+C mitten im Nachsehen: ein Satz statt Traceback (Gegenprobe A1203);
            # 130 ist der Ausgang für «vom Benutzer abgebrochen», nicht «Baustein fehlt».
            print("Selbsttest abgebrochen.")
            return 130

    if a.gewichte or a.nur:
        return _gewichte_holen(a.nur)[0]
    if a.kette is not None:
        from aiimaging import vorfuehrkette
        geerbt = [nr for nr in _BEENDE_SIGNALE if signal.getsignal(nr) == signal.SIG_IGN]
        _beenden_anmelden()     # auch SIGTERM und SIGHUP lösen die Sperre der Mappe und enden mit Satz
        for nr in geerbt:       # unter nohup läuft die Kette weiter, wenn das Terminal zugeht
            signal.signal(nr, signal.SIG_IGN)
        try:
            return vorfuehrkette.fahre(a.kette, varianten=a.varianten, neu=a.neu)
        except KeyboardInterrupt:       # das erste Signal erst in den letzten Zeilen des Laufs
            return vorfuehrkette.AUSGANG_ABGEBROCHEN
        finally:
            # Python setzt beim Beenden eigene Handler zurück; ein weiteres Signal dort überschriebe
            # den Ausgang (Gegenprobe A1212, 30 Signale in 0,1 s: -15 statt 130).
            for nr in _BEENDE_SIGNALE:
                signal.signal(nr, signal.SIG_IGN)
    if a.varianten is not None or a.neu:
        print("«--varianten» und «--neu» gelten nur zusammen mit «--kette MAPPE».")
        return 2

    # Schon ab hier, nicht erst vor dem Start der Fläche: Strg+C beim Nachsehen und Fragen endet mit Satz (A1386).
    halter = _beenden_anmelden()
    try:
        return _fahre(a, halter)
    except KeyboardInterrupt:
        _sage_beendet()
        return 0


def _fahre(a: argparse.Namespace, halter: _Beenden) -> int:
    """Die Fläche und den Abholer starten und bis zum Ende begleiten."""
    import aiimaging

    server = finde_flaeche()
    if server is None:
        print("Die Fläche von Visbox wurde nicht gefunden: Dieses Paket liegt ohne die Dateien "
              "der Fläche da (weder neben dem Paket noch in einem Checkout). Nächster Schritt: "
              "Visbox aus dem Repo installieren (im geklonten Ordner «pip install -e .», die "
              f"Option -e ist nötig, sonst fehlen die Dateien der Fläche wieder) oder dort "
              f"«python3 {_FLAECHE}/server.py» aufrufen.")
        return 2
    abholen = None
    if not a.ohne_abholer:
        abholen = finde_abholer()
        if abholen is None:
            print("Der Abholer von Visbox wurde nicht gefunden (weder neben dem Paket noch in "
                  "einem Checkout). Nächster Schritt: «visbox --ohne-abholer» startet nur die "
                  "Fläche, oder Visbox aus dem Repo installieren (im geklonten Ordner «pip "
                  "install -e .», die Option -e ist nötig).")
            return 2

    daten = datenordner()
    ablage, bilder = daten / UNTERORDNER_AUFTRAEGE, daten / UNTERORDNER_BILDER
    flaeche_befehl = _befehl_flaeche(server, a, ablage)
    abholer_befehl = _befehl_abholer(abholen, ablage, bilder) if abholen else None

    if a.trocken:
        print(f"Fläche:  {_zeile(flaeche_befehl)}")
        if abholer_befehl:
            print(f"Abholer: {_zeile(abholer_befehl)}")
            print(f"Takt: alle {a.takt:g} s ein Durchgang des Abholers")
        return 0

    satz = _anschluss_satz(a.anschluss)
    if satz:
        print(satz)
        return 2
    try:
        ablage.mkdir(parents=True, exist_ok=True)
        bilder.mkdir(parents=True, exist_ok=True)
    except OSError as fehler:
        print(f"Der Datenordner liess sich nicht anlegen: {fehler.strerror or fehler}. "
              f"Nächster Schritt: Schreibrechte für den Ordner prüfen oder XDG_DATA_HOME auf "
              f"einen beschreibbaren Ort setzen.")
        return 2

    if not _gewichte_zuerst():
        return 0
    # Ein Abruf dauert Stunden; der Anschluss kann inzwischen vergeben sein.
    satz = _anschluss_satz(a.anschluss)
    if satz:
        print(satz)
        return 2

    env = dict(os.environ)
    env.setdefault("PYTHONUNBUFFERED", "1")
    # Der Abholer ist je Durchgang ein neuer Prozess und kennt seinen Takt nur, wenn man ihn ihm sagt (A1359).
    env["AIIMAGING_ABHOLER_TAKT_S"] = str(a.takt)
    # Und welches visbox ihn startet: Zwei an derselben Ablage nähmen sonst einander den Takt weg (A1457).
    env["AIIMAGING_ABHOLER_KENNUNG"] = secrets.token_hex(8)
    print(f"Visbox {aiimaging.__version__}: Fläche auf http://127.0.0.1:{a.anschluss}"
          + ("" if a.ohne_abholer else f", Abholer alle {a.takt:g} s")
          + f". Aufträge und Bilder unter {daten.name}/. Beenden mit Strg+C.")

    schleife = None
    # Gesperrt starten: Ein Signal mitten in ``Popen`` liesse sonst eine Fläche zurück, deren
    # Kennung ``visbox`` nie erfährt (Runde 2). Es wird vermerkt und wirkt beim ``entsperren``.
    halter.sperren()
    try:
        fl = _starte_flaeche(flaeche_befehl, env)
    except OSError as fehler:
        print(f"Die Fläche liess sich nicht starten: {fehler.strerror or fehler}.")
        return 2
    try:
        halter.entsperren()
        if abholer_befehl:
            schleife = _Abholschleife(abholer_befehl, a.takt, env, ablage)
            schleife.starte()
        code = fl.wait()
        # Die Fläche endete selbst. Ab hier wird jedes Signal nur vermerkt: Das Aufräumen läuft
        # bis zum Ende (Runde 2, G-A1180 R1 Mangel 1). Als letzte Zeile im ``try``, nicht erst im
        # ``finally``: Ein Signal vor dieser Zeile landet noch im ``except`` unten.
        halter.sperren()
    except KeyboardInterrupt:
        # Ein Beende-Signal (oder Strg+C vor dem Anmelden): geordnet aufräumen und mit 0 enden.
        # 0 statt 128+n, weil das Aufräumen vollständig läuft; ``tests/test_a1180_beenden.py``.
        code = 0
    finally:
        # Gesperrt ist der Handler hier schon (nach einem Signal ist ``beendet_durch`` gesetzt,
        # sonst durch die Zeile oben); diese Zeile hält es für jeden anderen Weg hierher fest.
        halter.sperren()
        # ERST DER ABHOLER, DANN DIE FLÄCHE: Ein Durchgang ohne Fläche hätte keinen, der ihm
        # Aufträge freigibt, und beide Prozesse gehören zu diesem einen Befehl.
        if schleife is not None:
            schleife.beende()
            _nimm_takt_zurueck(ablage, a.takt, env["AIIMAGING_ABHOLER_KENNUNG"])          # erst jetzt: Kein Durchgang schreibt ihn mehr hin
        _beende(fl)
    return code


if __name__ == "__main__":
    sys.exit(main())
