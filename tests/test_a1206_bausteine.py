"""A1206 «Bausteine nach dem Skript», umgestellt mit A1232 «Alte Proben, neuer Weg»: Die Proben prüfen
das Python-Modul ``aiimaging.bausteine``, nicht mehr die Shell-Tabelle des Skripts.

**Der Anlass** (Sichtung 19.12.2026, Entwurf L13, Abnahmepunkt 2): Nach A1178 installierte das Skript
die Rechen-Umgebung und Visbox, aber Blender, die IFC-Umgebung, die Himmelsbilder, die Texturen, die
Umfeld-Modelle und das Sprachmodell für «Lot» musste der Nutzer selbst finden. Jetzt holt Visbox auf
Wunsch (``--bausteine``) fünf davon von der offiziellen Quelle, jeden mit Fassung und Prüfsumme an einer
Stelle, und das Sprachmodell verlangt es mit einem Satz; ohne den Schalter nennt es für jeden Baustein
den Satz und den Bezugsort. Blender allein sind 380 MB; darum der Wunsch-Schalter.

**Der neue Weg** (A1229 Runde 2): ``install-linux.sh`` enthält keinen Netzbefehl mehr. Es ruft nur
``"$vpy" -I -m aiimaging.bausteine`` (mit ``--zeigen`` für die Auskunft) auf, und das Modul lädt
ausschliesslich aus seiner festen Tabelle (``BAUSTEINE``, ``DATEIEN``). Es gibt keine Nahtstelle von
aussen mehr: keine ``VISBOX_BAUSTEINE_TABELLE``, keine ``file://``-Quelle, keine Umgebungsvariable für die
Frist. Darum prüft diese Datei das Modul von innen: ``B.holen`` mit einer Stellvertreter-Tabelle (Adressen
auf einen Server auf 127.0.0.1, dazu ``http`` nur für diese Proben), und das Skript von aussen mit
Stellvertreter-Pythons, die den Aufruf mitschreiben.

**Was hier bewiesen wird** (alles ohne Netz):

* Satz 1: ein leerer Heimordner, ``B.holen``: jeder der sechs Bausteine ist geholt oder mit Satz und
  Bezugsort verlangt, und die Umgebungsdatei nennt die Orte, an denen Visbox sie findet. Dazu die
  Auskunft (``--bausteine-zeigen``) und der Aufruf des Skripts mit und ohne Schalter.
* Satz 2: eine falsche Prüfsumme bricht den einen Baustein mit Satz ab, nicht den ganzen Lauf.
* Satz 3: ``HINWEIS-LIZENZEN.txt`` nennt jeden Baustein wie die Tabelle im Modul (Name, Fassung, Lizenz,
  «geholt von Visbox» oder «vom Nutzer zu holen»); der Teil aus A1183 steht unverändert. Hinweis und
  Liesmich nennen den Aufruf über das Modul und kein Skript, das selbst lädt.
* Die Gegenprobe (Skill ``fabrik-bau`` 5b) steht als eigener Abschnitt unten; sie läuft gegen das Modul.
* A1232 Runde 2 (G-A1232 R1, E1, E2, E4, E6): Das Skript ruft das Modul als letzten Schritt mit ``exec``
  auf und reicht darum dessen Ausgang (2, 3, 130) unverändert weiter; ein Signal an das Skript trifft das
  Modul selbst (``test_gp2_ein_signal_an_das_skript_*``: Ausgang 130, «abgebrochen (Signal)», keine halbe
  Datei, kein lebender Modulprozess nach der Prozessliste). ``test_a1232r2_*`` prüft die vier Aufrufzeilen
  des Skripts, den Ausgang je Schalter mit Stellvertreter-Pythons (2, 3, 130), die ``exec``-Erlaubnis und die
  genaue Argumentliste von pip (kein zusätzlicher Index). Das Skript braucht kein ``trap``: kein Aufruf des
  Moduls ist mehr ein Kind, auf das es warten müsste.

**Was aus der Shell-Fassung wohin ging** (jeder frühere Fall ist umgestellt oder trägt hier den Satz):

* gp1c (kaputte Tabelle als Datei, Zeilenform ``B|…``, ``F|…``): die Tabelle als Datei und ihre Textform
  gibt es nicht mehr (``VISBOX_BAUSTEINE_TABELLE`` ist entfernt, A1229 R2). Die Eigenschaft «eine
  fehlerhafte Tabelle endet mit einem Satz und ohne Abruf» trägt heute ``tabelle_pruefen``; sie ist hier
  als ``test_gp1c_*`` gegen die Tabelle als Wert gefahren (falscher Zustand, unbekannter Baustein, fehlende
  Zeile, fremder Dateiname) und dort in ``tests/test_a1229_bausteine_erlaubnis.py`` für Dateinamen mit Pfad.
  Die Leerzeile als erlaubter Fall entfällt: eine Textform mit Leerzeilen gibt es nicht mehr.
* gp1a, gp1b, gp2, gp3a, gp5a, gp5b, gp6a, gp6b, Satz 1 und 2: umgestellt auf ``B.holen`` bzw. ``B.main``.
* gp3b, gp4, gp5c, gp5d, gp7 waren bisher nicht nachgezogen (die Shell-Tabelle trug sie, das Modul noch
  nicht) und sind hier gegen das Modul nachgebaut; ``anhang/20261219-A1232/sabotage.py`` zeigt für jeden
  eine passende Sabotage am Modul, bei der genau dieser Fall rot wird.
* Nicht mehr prüfbar ohne Netz: das echte ``pip`` der IFC-Umgebung (feste ``--index-url`` auf pypi.org,
  kein ``PIP_FIND_LINKS``, keine eigene Anforderungsdatei von aussen). Die Proben fahren die echte Prüfung
  der Fassung (``da``) mit einem Stellvertreter für ``venv`` und ``pip``; das echte pip lief in A1229 R2
  als bash-Nachweis in ``unshare -n`` (``anhang/20261219-A1229-r2/``) und läuft beim Heim-PC mit Netz.
"""
from __future__ import annotations

import contextlib
import dataclasses
import hashlib
import http.server
import io
import json
import os
import re
import shlex
import shutil
import signal
import socketserver
import subprocess
import sys
import tarfile
import threading
import time
import zipfile
from collections import namedtuple
from pathlib import Path

import pytest
import test_a1178_linux_paket as t1178

from aiimaging import bausteine as B

WURZEL = Path(__file__).resolve().parents[1]
LINUX = WURZEL / "packaging" / "linux"
SKRIPT = LINUX / "install-linux.sh"
HINWEIS = LINUX / "HINWEIS-LIZENZEN.txt"
LIESMICH = LINUX / "LIESMICH-LINUX.txt"
MODUL = WURZEL / "src" / "aiimaging" / "bausteine.py"
SECHS = B.ORDNUNG
KARTEN = ("Color", "Roughness", "NormalGL", "Displacement", "AmbientOcclusion")
TOP = "blender-5.2.2-linux-x64"

#: Länge und Prüfsumme des Hinweises, wie A1184 ihn eingespielt hat (Kopf d7537b53): der Teil zu den
#: nachgeladenen Paketen aus A1183 (Abschnitte 1 bis 4) bleibt Byte für Byte, A1206 hängt nur an. A1355 hat darin allein die
#: Grösse der Modellgewichte berichtigt (38 statt 10 GB).
HINWEIS_BASIS_LAENGE = 11148
HINWEIS_BASIS_SHA256 = "38c935e672194d6e1dd8b469059b2df69ec282950877ee0c7e1fa6aa74c43e21"


def test_der_vorsatz_stimmt_mit_dem_modul_ueberein():
    """Die Proben bauen ihre Stellvertreter aus der echten Tabelle; sie dürfen nicht an einer leeren hängen."""
    assert tuple(b.schluessel for b in B.BAUSTEINE) == SECHS
    assert len([d for d in B.DATEIEN if d.schluessel == "himmel"]) == 16
    assert len([d for d in B.DATEIEN if d.schluessel == "material"]) == 22
    assert [d.datei for d in B.DATEIEN if d.schluessel == "blender"] == [f"{TOP}.tar.xz"]


# ------------------------------------------------------------------------------ Stellvertreter
def _sha(daten: bytes) -> str:
    return hashlib.sha256(daten).hexdigest()


def _tar(top: str = TOP, *, mit_binary: bool = True, boese: bool = False) -> bytes:
    puffer = io.BytesIO()
    with tarfile.open(fileobj=puffer, mode="w:xz") as t:
        def neu(name: str, daten: bytes, mode: int) -> None:
            info = tarfile.TarInfo(name)
            info.size, info.mode = len(daten), mode
            t.addfile(info, io.BytesIO(daten))
        if mit_binary:
            neu(f"{top}/blender", b"#!/bin/sh\necho Blender stellvertreter\n", 0o755)
        neu(f"{top}/LIESMICH", b"abc", 0o644)
        if boese:
            neu("../ausbruch.txt", b"x", 0o644)
    return puffer.getvalue()


def _zip(basis: str, *, farbe: bool = True, gross: bool = False) -> bytes:
    puffer = io.BytesIO()
    with zipfile.ZipFile(puffer, "w", zipfile.ZIP_DEFLATED if gross else zipfile.ZIP_STORED) as z:
        if farbe:
            z.writestr(f"{basis}_Color.jpg", b"jpg Color")
        for karte in KARTEN[1:]:
            if gross and karte == "NormalGL":
                continue
            z.writestr(f"{basis}_{karte}.jpg", b"jpg " + karte.encode())
        if gross:
            z.writestr(f"{basis}_NormalGL.jpg", b"\0" * (B.MAX_KARTE + 1))
        z.writestr(f"{basis}.blend", b"nicht gebraucht")
    return puffer.getvalue()


def _inhalt(f: B.Datei) -> bytes:
    """Was der Stellvertreter für eine Datei der Tabelle ausliefert (Form wie die echte Quelle)."""
    if f.schluessel == "blender":
        return _tar(f.datei.removesuffix(".tar.xz"))
    if f.schluessel == "himmel":
        return b"#?RADIANCE\nFORMAT=32-bit_rle_rgbe\n" + f.datei.encode()
    if f.schluessel == "material":
        return _zip(f.datei.removesuffix(".zip"))
    raise AssertionError(f"kein Stellvertreter für {f.schluessel}/{f.datei}")


class _Server:
    """Ein Server auf 127.0.0.1: liefert Dateien, eine halbe Antwort («halb») oder gar keine («stumm»)."""

    def __init__(self):
        aussen = self
        self.dateien: dict[str, bytes] = {}
        self.halb: set[str] = set()
        self.stumm: set[str] = set()
        self.log: list[str] = []
        self.angefragt, self.frei = threading.Event(), threading.Event()
        self.wartezeit = 20.0

        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802
                aussen.log.append(self.path)
                aussen.angefragt.set()
                if self.path in aussen.halb:
                    self.send_response(200)
                    self.send_header("Content-Length", "5000000")
                    self.end_headers()
                    self.wfile.write(b"x" * 4096)
                    self.wfile.flush()
                    aussen.frei.wait(aussen.wartezeit)
                elif self.path in aussen.stumm:
                    aussen.frei.wait(aussen.wartezeit)
                elif self.path in aussen.dateien:
                    daten = aussen.dateien[self.path]
                    self.send_response(200)
                    self.send_header("Content-Length", str(len(daten)))
                    self.end_headers()
                    self.wfile.write(daten)
                else:
                    self.send_response(404)
                    self.end_headers()

            def log_message(self, *a):  # noqa: D401
                pass

        socketserver.ThreadingTCPServer.allow_reuse_address = True
        self.srv = socketserver.ThreadingTCPServer(("127.0.0.1", 0), H)
        self.srv.daemon_threads = True
        self.port = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def url(self, pfad: str) -> str:
        return f"http://127.0.0.1:{self.port}{pfad}"

    def stop(self) -> None:
        self.frei.set()
        self.srv.shutdown()
        self.srv.server_close()


@pytest.fixture
def server():
    s = _Server()
    yield s
    s.stop()


def _dateien(server: _Server, *, falsch: str | None = None, aendere=None) -> tuple[B.Datei, ...]:
    """Die echte Tabelle ``B.DATEIEN``, die Adressen auf den Stellvertreter, die Prüfsummen auf dessen Inhalt.

    ``falsch``: Dateiname, dessen Prüfsumme in der Tabelle falsch steht. ``aendere(datei) -> datei|None``
    verändert oder streicht eine Zeile der Tabelle nach dem Aufbau.
    """
    aus = []
    for f in B.DATEIEN:
        daten = _inhalt(f)
        server.dateien["/" + f.datei] = daten
        neu = B.Datei(f.schluessel, f.datei, server.url("/" + f.datei), "0" * 64 if falsch == f.datei else _sha(daten), f.name)
        neu = aendere(neu) if aendere else neu
        if neu is not None:
            aus.append(neu)
    return tuple(aus)


class _Ausfuehren:
    """Stellvertreter für ``subprocess.run`` (venv, pip, Fassungsprüfung, ollama).

    Die Fassungsprüfung (``da``, ``-c``) läuft wirklich, in einem echten Interpreter, mit einer
    nachgestellten ``importlib.metadata.version``: so fängt sie der Sabotage-Lauf, wenn das Modul die
    Fassung nicht mehr vergleicht.
    """

    def __init__(self, *, pip_rc: int = 0, installiert: str = "0.8.5"):
        self.aufrufe: list[list[str]] = []
        self.pip_rc, self.ziel_fassung, self.fassung = pip_rc, installiert, None

    def __call__(self, argv, **kw):
        self.aufrufe.append(list(argv))
        rc, aus = 0, ""
        if argv[1:4] == ["-I", "-m", "venv"]:
            py = Path(argv[4]) / "bin" / "python"
            py.parent.mkdir(parents=True, exist_ok=True)
            py.write_text("#!/bin/sh\n")
            py.chmod(0o755)
        elif "install" in argv:
            rc = self.pip_rc
            if rc == 0:
                self.fassung = self.ziel_fassung
        elif argv[1:4] == ["-I", "-m", "pip"]:
            rc = 0
        elif "-c" in argv:
            vorspann = "import importlib.metadata as _m\n"
            if self.fassung:
                vorspann += ("import sys\nfor n in 'rhino3dm ifcopenshell ifcopenshell.geom ifcopenshell.util ifcopenshell.util.placement numpy trimesh'.split(): sys.modules[n] = sys\n"   # A1365, A1406
                             f"_m.version = lambda n: {{'rhino3dm': '9.2.0'}}.get(n, {self.fassung!r})\n")
            else:
                vorspann += "def _f(n):\n    raise _m.PackageNotFoundError(n)\n_m.version = _f\n"
            r = subprocess.run([sys.executable, "-I", "-c", vorspann + argv[argv.index("-c") + 1],
                                *argv[argv.index("-c") + 2:]], capture_output=True, text=True)
            rc = r.returncode
        elif argv[1:] == ["list"]:
            aus = ""
        return subprocess.CompletedProcess(argv, rc, aus, "pip: fehler" if rc else "")


def _heim(monkeypatch, tmp: Path, name: str = "heim") -> Path:
    """Ein Heimordner für die Probe; ``datenordner()`` findet ihn wie im echten Lauf über ``HOME``."""
    heim = tmp / name
    heim.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("HOME", str(heim))
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    return heim


def _ordner() -> Path:
    """Der Ordner, in dem ``main`` die Bausteine ablegt (und Visbox sie findet)."""
    return B.datenordner() / "visbox" / "bausteine"


def _lauf(server: _Server, *, dateien=None, ausfuehren=None, frist: float = B.FRIST_S, ordner: Path | None = None) -> B.Lauf:
    return B.Lauf(ordner=ordner or _ordner(), dateien=dateien if dateien is not None else _dateien(server),
                  hosts=frozenset({"127.0.0.1"}), schemata=("http",), op=B.oeffner(http_erlaubt=True),
                  ausfuehren=ausfuehren or _Ausfuehren(), python="/usr/bin/python3", frist=frist)


def _holen(lauf: B.Lauf) -> tuple[int, str, str]:
    aus, fehler = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(aus), contextlib.redirect_stderr(fehler):
        rc = B.holen(lauf)
    return rc, aus.getvalue(), fehler.getvalue()


def _bericht(ausgabe: str) -> dict[str, tuple[str, str]]:
    """Die Berichtszeilen ``  <schluessel>  <zustand>  <rest>`` des Moduls."""
    zeilen = {}
    for z in ausgabe.splitlines():
        t = re.match(r"^\s{2}(\w+)\s+(geholt|vorhanden|verlangt|abgebrochen)\b\s*(.*)$", z)
        if t and t.group(1) in SECHS:
            zeilen[t.group(1)] = (t.group(2), t.group(3))
    return zeilen


def _kein_rest(wurzel: Path) -> None:
    rest = [p for p in wurzel.rglob("*") if p.name.endswith(".teil") or ".entpackt-" in p.name]
    assert not rest, f"halbe Dateien liegen geblieben: {rest}"


@pytest.fixture(autouse=True)
def _platz(monkeypatch):
    """Die Cloud-Platte ist kein Prüfgegenstand; gp6a stellt die echte Grenze selbst wieder her."""
    monkeypatch.setattr(B, "MIN_FREI", 0)


@pytest.fixture(scope="module")
def geholt(tmp_path_factory):
    """Ein Lauf für Satz 1: leerer Heimordner, alle vier holbaren Bausteine vom Stellvertreter."""
    tmp = tmp_path_factory.mktemp("a1232")
    mp = pytest.MonkeyPatch()
    s = _Server()
    try:
        mp.setattr(B, "MIN_FREI", 0)
        heim = _heim(mp, tmp)
        lauf = _lauf(s)
        rc, aus, fehler = _holen(lauf)
        yield {"tmp": tmp, "heim": heim, "server": s, "lauf": lauf, "rc": rc, "aus": aus, "fehler": fehler}
    finally:
        s.stop()
        mp.undo()


# ------------------------------------------------------------------------------ Satz 1
def test_satz1_jeder_der_sechs_bausteine_ist_geholt_oder_mit_satz_verlangt(geholt):
    assert geholt["rc"] == 0, (geholt["aus"][-2000:], geholt["fehler"][-2000:])
    zeilen = _bericht(geholt["aus"])
    assert set(zeilen) == set(SECHS), zeilen
    for schluessel, (zustand, rest) in zeilen.items():
        assert zustand in ("geholt", "verlangt"), (schluessel, zustand)
        if zustand == "verlangt":
            assert "https://" in rest and len(rest) > 40, f"{schluessel}: verlangt ohne Satz und Bezugsort: {rest!r}"
    assert zeilen["sprache"][0] == "verlangt"
    assert [s for s, (z, _) in zeilen.items() if z == "geholt"] == ["blender", "ifc", "himmel", "material", "rhino"]
    assert zeilen["umfeld"][0] == "verlangt" and "AIIMAGING_UMFELD_ORDNER" in zeilen["umfeld"][1]


def test_satz1_die_dateien_liegen_dort_wo_visbox_sie_findet(geholt):
    heim = geholt["heim"]
    ordner = geholt["lauf"].ordner
    assert ordner == heim / ".local" / "share" / "visbox" / "bausteine", "nicht der Ordner, den main benutzt"
    assert os.access(ordner / "blender" / TOP / "blender", os.X_OK)
    assert (ordner / "ifc-venv" / "bin" / "python").exists()
    himmel = sorted(p.name for p in (ordner / "himmel").glob("*.hdr"))
    assert len(himmel) == 16 and all(re.fullmatch(r"[a-z-]+__[a-z0-9_]+_[24]k\.hdr", n) for n in himmel), himmel
    material = {p.name for p in (ordner / "material").glob("*.jpg")}
    assert len(material) == 22 * len(KARTEN), sorted(material)
    assert "sichtbeton-sandgestrahlt__Concrete037_1K-JPG_Color.jpg" in material
    assert (ordner / "umfeld").is_dir(), "der Ordner für das, was Visbox selbst lädt, fehlt"
    env = (ordner / "umgebung.sh").read_text(encoding="utf-8")
    for name in ("AIIMAGING_BLENDER", "AIIMAGING_IFC_PYTHON", "AIIMAGING_HIMMEL_ORDNER",
                 "AIIMAGING_MATERIAL_ORDNER", "AIIMAGING_UMFELD_ORDNER"):
        zeile = [z for z in env.splitlines() if z.startswith(f"export {name}=")]
        assert len(zeile) == 1, (name, env)
        pfad = shlex.split(zeile[0].split("=", 1)[1])[0]
        assert Path(pfad).exists(), (name, pfad)
    ausgabe = geholt["aus"] + geholt["fehler"]
    assert "/home/" not in ausgabe or str(geholt["tmp"]) in ausgabe  # nur Pfade aus dem Heim der Probe


def test_satz1_ein_zweiter_lauf_holt_nichts_neu(geholt):
    server = geholt["server"]
    abrufe = len(server.log)
    server.stop()   # ist etwas zu holen, fehlt die Quelle: der zweite Lauf wäre rot
    rc, aus, fehler = _holen(geholt["lauf"])
    assert rc == 0, (aus[-1500:], fehler[-1500:])
    zeilen = _bericht(aus)
    assert [zeilen[s][0] for s in SECHS[:4]] == ["vorhanden"] * 4, zeilen
    assert len(server.log) == abrufe


# Das Skript von aussen: ein Stellvertreter-Python schreibt mit, wie das Skript das Modul aufruft.
_SCHEIN_MODUL = t1178._SCHEIN_PYTHON.replace(
    'echo "schein: unbekannter Aufruf $*" >&2; exit 9',
    'if [ "$1 $2 $3" = "-I -m aiimaging.bausteine" ]; then shift 3; echo "$*" >> "$hier/baustein.log"; exit 0; fi\n'
    'echo "schein: unbekannter Aufruf $*" >&2; exit 9')

#: Das Modul wirklich ausführen (die Auskunft braucht kein Netz), den Aufruf des Skripts mitschreiben.
_WEITERLEITUNG = f"""#!/bin/sh
hier="$(cd "$(dirname "$0")" && pwd)"
echo "$*" >> "$hier/aufruf.log"
[ "$1 $2 $3" = "-I -m aiimaging.bausteine" ] || exit 99
shift 3
exec {shlex.quote(sys.executable)} -I -c 'import sys; sys.path.insert(0, sys.argv[1]); from aiimaging import bausteine as b; sys.exit(b.main(sys.argv[2:]))' {shlex.quote(str(WURZEL / "src"))} "$@"
"""


def _skript_vorbereiten(tmp: Path, *args: str, schein_python: str = _SCHEIN_MODUL, vorab_python: str | None = None):
    """Das Skript aus dem Repo mit Schein-System, noch nicht gestartet: (Befehl, Umgebung, Ziel, Heim)."""
    paket = tmp / "paket"
    paket.mkdir(exist_ok=True)
    shutil.copy(SKRIPT, paket / "install-linux.sh")
    (paket / "visbox-0.3.76-py3-none-any.whl").write_bytes(b"")
    (paket / "anforderungen-linux.txt").write_text("", encoding="utf-8")
    schein = tmp / "schein"
    schein.mkdir(exist_ok=True)
    for name, text in (("uname", '#!/bin/sh\ncase "$1" in -m) echo x86_64;; *) echo Linux;; esac\n'),
                       ("id", "#!/bin/sh\necho 1000\n"), ("python3.11", schein_python)):
        (schein / name).write_text(text, encoding="utf-8")
        (schein / name).chmod(0o755)
    (schein / "schein.conf").write_text("ENSUREPIP=1\nPIP_RC=0\nVISBOX_RC=0\n")
    heim, ziel = tmp / "heim", tmp / "venv"
    heim.mkdir(exist_ok=True)
    if vorab_python is not None:
        (ziel / "bin").mkdir(parents=True)
        (ziel / "bin" / "python").write_text(vorab_python, encoding="utf-8")
        (ziel / "bin" / "python").chmod(0o755)
    env = {"PATH": f"{schein}:/usr/bin:/bin", "HOME": str(heim)}
    befehl = ["bash", str(paket / "install-linux.sh"), "--ziel", str(ziel), "--python", str(schein / "python3.11"), *args]
    return befehl, env, ziel, heim


def _skript(tmp: Path, *args: str, schein_python: str = _SCHEIN_MODUL, vorab_python: str | None = None):
    """Das Skript aus dem Repo mit Schein-System; ``vorab_python``: Text eines schon vorhandenen Ziel-Pythons."""
    befehl, env, ziel, heim = _skript_vorbereiten(tmp, *args, schein_python=schein_python, vorab_python=vorab_python)
    r = subprocess.run(befehl, capture_output=True, text=True, env=env, timeout=120)
    return r, ziel, heim


def test_satz1_ohne_schalter_nennt_visbox_je_baustein_satz_und_bezugsort(tmp_path):
    """Die Auskunft über das Skript und das Modul: ohne Netz, ohne etwas anzulegen, sechs Zeilen mit Satz."""
    r, ziel, heim = _skript(tmp_path, "--bausteine-zeigen", vorab_python=_WEITERLEITUNG)
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert (ziel / "bin" / "aufruf.log").read_text().splitlines() == ["-I -m aiimaging.bausteine --zeigen"]
    zeilen = _bericht(r.stdout)
    assert set(zeilen) == set(SECHS), r.stdout
    for schluessel, (zustand, rest) in zeilen.items():
        if schluessel == "sprache" and zustand == "vorhanden":
            continue   # ein Rechner, auf dem qwen3:14b schon da ist, sagt «vorhanden»
        assert zustand == "verlangt", (schluessel, zustand)
        assert "https://" in rest and len(rest) > 40, (schluessel, rest)
    assert "--bausteine" in r.stdout, "der Satz nennt nicht, wie Visbox die Bausteine holt"
    assert not (heim / ".local" / "share").exists(), "Auskunft darf nichts anlegen"


def test_satz1_der_schein_python_schreibt_den_aufruf_des_moduls_mit():
    """Gegenprobe für die zwei Probe-Pythons: sie ersetzen den echten Aufruf nur, wenn der Wortlaut stimmt."""
    assert _SCHEIN_MODUL != t1178._SCHEIN_PYTHON and 'aiimaging.bausteine' in _SCHEIN_MODUL


@pytest.mark.parametrize("args, erwartet", [((), ["--zeigen"]), (("--bausteine",), [""])], ids=["ohne-schalter", "bausteine"])
def test_satz1_das_skript_ruft_nur_das_modul_auf_und_ohne_schalter_nur_die_auskunft(tmp_path, args, erwartet):
    """Die Reihe 1178 fährt das Skript ohne Netz bis zum Ende; das bleibt so (kein Abruf ohne Wunsch)."""
    r, ziel, heim = _skript(tmp_path, *args)
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert "Fertig: Visbox" in r.stdout
    assert (ziel / "bin" / "baustein.log").read_text().splitlines() == erwartet
    assert not (heim / ".local" / "share").exists(), "das Skript legt selbst keinen Baustein an"


def test_satz1_nur_bausteine_ruft_ohne_zeigen_nur_das_modul_auf(tmp_path):
    r, ziel, _ = _skript(tmp_path, "--nur-bausteine", vorab_python=_SCHEIN_MODUL)
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert (ziel / "bin" / "baustein.log").read_text().splitlines() == [""]
    assert "Installiere" not in r.stdout, "--nur-bausteine installiert nichts"


#: Die einzigen Zeilen des Skripts, die das Modul aufrufen (A1232 R2). Wo der Aufruf der letzte Schritt ist,
#: steht ``exec``: das Skript wird dann selbst zum Modulprozess, reicht dessen Ausgang unverändert weiter und
#: lässt bei einem Signal keinen verwaisten Prozess zurück (G-A1232 R1, E1, E2 und E6). Nur die Auskunft im
#: Normallauf hat ``|| echo``: sie ist eine Zugabe und darf den Ausgang der Installation nicht ändern.
MODUL_ZEILEN = (
    'exec "$ziel/bin/python" -I -m aiimaging.bausteine --zeigen',
    'exec "$ziel/bin/python" -I -m aiimaging.bausteine',
    'exec "$vpy" -I -m aiimaging.bausteine',
    '"$vpy" -I -m aiimaging.bausteine --zeigen || echo "Hinweis: die Auskunft über die Bausteine liess sich nicht zeigen; '
    '«./install-linux.sh --bausteine-zeigen» sagt es später."',
)


def test_a1232r2_das_skript_ruft_das_modul_nur_in_diesen_vier_zeilen_auf():
    """Jede Zeile mit dem Aufruf des Moduls steht in der Liste; keine ``|| true``, keine Unterschale, kein
    Aufruf als Kind ohne ``exec`` (dann ginge ein Signal an das Skript am Modul vorbei, E6)."""
    zeilen = [z.strip() for z in SKRIPT.read_text(encoding="utf-8").splitlines()
              if "-m aiimaging.bausteine" in z and not z.lstrip().startswith("#")]
    assert sorted(zeilen) == sorted(MODUL_ZEILEN), zeilen


@pytest.mark.parametrize("zeile", [
    pytest.param('exec 3<>/dev/tcp/fremd.example/80', id="exec-dev-tcp"),
    pytest.param('exec "$vpy" -I -m aiimaging.bausteine --anders', id="exec-anderer-schalter"),
    pytest.param('exec "$vpy" -m aiimaging.bausteine', id="exec-ohne-I"),
    pytest.param('exec "$python" -m venv "$ziel"', id="exec-anderer-befehl"),
    pytest.param('exec bash', id="exec-bash"),
    pytest.param('exec "$vpy" -I -m aiimaging.bausteine </dev/null', id="exec-mit-umleitung"),
    pytest.param('fassung_von() { exec "$vpy" -I -m aiimaging.bausteine; }', id="exec-in-funktion"),
    pytest.param('MODUL=x exec "$vpy" -I -m aiimaging.bausteine', id="exec-mit-zuweisung"),
    pytest.param('( exec "$vpy" -I -m aiimaging.bausteine )', id="exec-in-unterschale"),
    pytest.param('trap \'kill $$\' TERM', id="trap-mit-text"),
])
def test_a1232r2_die_erlaubnis_fuer_exec_gilt_nur_fuer_die_drei_ankerzeilen(zeile):
    """Die Erlaubnisliste (``ERLAUBNIS``) und die Sperrliste (``UMWEGE``) lassen ``exec`` nur in den drei
    Zeilen zu, in denen das Skript zum Modulprozess wird; jede andere Form bleibt rot."""
    import test_a1229_shell_adresse as t1229
    text = SKRIPT.read_text(encoding="utf-8")
    assert t1229._probe(text) == [], "das echte Skript muss grün sein"
    assert t1229._probe(text + "\n" + zeile + "\n"), f"«{zeile}» bleibt grün"


def _schein_mit_ausgang(rc: int) -> str:
    """Schein-Python, dessen Modulaufruf mit ``rc`` endet (und mitschreibt, dass er gerufen wurde)."""
    return t1178._SCHEIN_PYTHON.replace(
        'echo "schein: unbekannter Aufruf $*" >&2; exit 9',
        'if [ "$1 $2 $3" = "-I -m aiimaging.bausteine" ]; then shift 3; echo "$*" >> "$hier/baustein.log"; '
        f'exit {rc}; fi\n'
        'echo "schein: unbekannter Aufruf $*" >&2; exit 9')


@pytest.mark.parametrize("rc", [2, 3, 130])
@pytest.mark.parametrize("schalter", ["--bausteine", "--nur-bausteine", "--bausteine-zeigen"])
def test_a1232r2_das_skript_reicht_den_ausgang_des_moduls_unveraendert_weiter(tmp_path, schalter, rc):
    """E1 und E2 der Gegenlesung: ein Skript, das den Ausgang des Moduls verschluckt (``|| true``) oder
    ändert, lässt Visbox «fertig» melden, obwohl ein Baustein fehlt. Das Modul endet mit 2 (abgewiesen),
    3 (ein Baustein abgebrochen) oder 130 (Signal); das Skript endet genau so."""
    if schalter == "--bausteine":
        r, ziel, _ = _skript(tmp_path, schalter, schein_python=_schein_mit_ausgang(rc))
    else:
        vorab = f'#!/bin/sh\necho "$*" >> "$(dirname "$0")/baustein.log"\nexit {rc}\n'
        r, ziel, _ = _skript(tmp_path, schalter, vorab_python=vorab)
    assert r.returncode == rc, (schalter, rc, r.returncode, r.stdout[-400:], r.stderr[-400:])
    erwartet = {"--bausteine": "", "--nur-bausteine": "-I -m aiimaging.bausteine",
                "--bausteine-zeigen": "-I -m aiimaging.bausteine --zeigen"}[schalter]
    log = (ziel / "bin" / "baustein.log").read_text().splitlines()
    assert log == [erwartet], f"das Modul wurde nicht wie erwartet gerufen: {log}"


# ------------------------------------------------------------------------------ Satz 2
def test_satz2_eine_falsche_pruefsumme_bricht_nur_diesen_baustein_ab(server, tmp_path, monkeypatch):
    _heim(monkeypatch, tmp_path)
    himmel = [d for d in B.DATEIEN if d.schluessel == "himmel"][3].datei
    rc, aus, fehler = _holen(_lauf(server, dateien=_dateien(server, falsch=himmel)))
    assert rc == 3, (aus[-1500:], fehler[-1500:])
    zeilen = _bericht(aus)
    assert zeilen["himmel"][0] == "abgebrochen"
    assert [zeilen[s][0] for s in ("blender", "ifc", "material")] == ["geholt"] * 3, zeilen
    assert "Prüfsumme" in fehler and himmel in fehler and "Nächster Schritt" in fehler, fehler
    ordner = _ordner() / "himmel"
    assert not (ordner / himmel).exists(), "die falsche Datei darf nicht liegen bleiben"
    assert not list(ordner.glob("*.teil")), "keine halbe Datei zurücklassen"


def test_satz2_ein_fehler_der_ifc_umgebung_bricht_nur_sie_ab(server, tmp_path, monkeypatch):
    """pip lehnt die Umgebung ab (zum Beispiel wegen einer falschen Prüfsumme in der Liste)."""
    _heim(monkeypatch, tmp_path)
    pip_fehler = _Ausfuehren(pip_rc=1)
    rc, aus, fehler = _holen(_lauf(server, ausfuehren=pip_fehler))
    assert rc == 3, (aus[-1500:], fehler[-1500:])
    zeilen = _bericht(aus)
    assert zeilen["ifc"][0] == "abgebrochen"
    assert [zeilen[s][0] for s in ("blender", "himmel", "material")] == ["geholt"] * 3, zeilen
    assert "IFC-Umgebung" in fehler and "Nächster Schritt" in fehler, fehler
    pip = [a for a in pip_fehler.aufrufe if "install" in a]
    assert len(pip) == 2 and "--require-hashes" in pip[0] and "--isolated" in pip[0], pip


#: Die Argumente, mit denen das Modul pip für die IFC-Umgebung aufruft (Erlaubnisliste, A1232 R2, E4). Ein
#: zusätzliches Argument, etwa ``--extra-index-url`` eines fremden Index, ``--find-links`` oder ``--trusted-host``,
#: macht die Probe rot; auch jede andere Reihenfolge oder ein anderer Wert.
PIP_ARGUMENTE = ["-I", "-m", "pip", "install", "--isolated", "--no-input", "--disable-pip-version-check",
                 "--require-hashes", "--only-binary=:all:", "--index-url", "https://pypi.org/simple", "-r"]


def test_a1232r2_pip_bekommt_genau_diese_argumente_und_keinen_fremden_index(server, tmp_path, monkeypatch):
    _heim(monkeypatch, tmp_path)
    aus = _Ausfuehren()
    rc, _, fehler = _holen(_lauf(server, ausfuehren=aus))
    assert rc == 0, fehler[-800:]
    pip = [a for a in aus.aufrufe if "pip" in a and "--version" not in a]
    assert len(pip) == 2, pip
    argv = pip[0]
    assert argv[1:1 + len(PIP_ARGUMENTE)] == PIP_ARGUMENTE, f"pip-Argumente weichen von der Erlaubnisliste ab: {argv}"
    assert len(argv) == 1 + len(PIP_ARGUMENTE) + 1, f"zusätzliche Argumente: {argv[1 + len(PIP_ARGUMENTE) + 1:]}"
    assert Path(argv[-1]).name == "anforderungen-ifc.txt", argv[-1]
    assert B.PIP_INDEX == "https://pypi.org/simple"
    for a in aus.aufrufe:   # auch die anderen Aufrufe von pip (Fassung prüfen) tragen keine Adresse
        assert not any("://" in x for x in a if x != "https://pypi.org/simple"), a


def test_satz2_jeder_geholte_baustein_hat_fassung_und_pruefsumme_an_einer_stelle():
    bausteine = {b.schluessel: b for b in B.BAUSTEINE}
    assert set(bausteine) == set(SECHS)
    for b in bausteine.values():
        assert b.name and b.fassung and b.lizenz and b.zustand in ("geholt", "verlangt") and b.satz and b.bezug.startswith("https://"), b
    for f in B.DATEIEN:
        assert bausteine[f.schluessel].zustand == "geholt", (f.schluessel, "Datei für einen verlangten Baustein")
        assert f.adresse.startswith("https://"), (f.datei, f.adresse)
        assert re.fullmatch(r"[0-9a-f]{64}", f.sha256), (f.datei, f.sha256)
    for schluessel in ("blender", "himmel", "material"):
        assert [d for d in B.DATEIEN if d.schluessel == schluessel], f"{schluessel}: keine Datei in der Tabelle"
    zeilen = [z for z in B.IFC_ANFORDERUNGEN.splitlines() if re.match(r"^[A-Za-z]", z)]
    assert any(z.startswith("ifcopenshell==" + bausteine["ifc"].fassung.split()[-1]) for z in zeilen), zeilen
    assert B.IFC_ANFORDERUNGEN.count("--hash=sha256:") >= len(zeilen)
    assert "--require-hashes" in MODUL.read_text(encoding="utf-8")
    skript = SKRIPT.read_text(encoding="utf-8")
    assert not re.search(r"https?://", "\n".join(z for z in skript.splitlines() if not z.lstrip().startswith("#"))), \
        "das Skript trägt keine Adresse mehr: Fassung und Prüfsumme stehen nur im Modul"


# ------------------------------------------------------------------------------ Satz 3
def test_satz3_der_hinweis_nennt_jeden_baustein_wie_die_tabelle():
    text = HINWEIS.read_text(encoding="utf-8")
    assert "5 · Bausteine nach dem Skript" in text
    teil = text.split("5 · Bausteine nach dem Skript", 1)[1]
    eintraege: list[str] = []   # ein Eintrag beginnt mit «- »; umbrochene Zeilen setzen mit zwei Leerzeichen fort
    offen = False
    for z in teil.splitlines():
        if z.startswith("- "):
            eintraege.append(z)
            offen = True
        elif z.startswith("  ") and offen:
            eintraege[-1] += " " + z.strip()
        else:
            offen = False
    for b in B.BAUSTEINE:
        zeilen = [z for z in eintraege if b.name in z]
        assert len(zeilen) == 1, (b.schluessel, b.name, zeilen)
        z = zeilen[0]
        assert b.fassung in z and b.lizenz in z, (b.schluessel, z)
        erwartet = "geholt von Visbox" if b.zustand == "geholt" else "vom Nutzer zu holen"
        assert erwartet in z, (b.schluessel, erwartet, z)
        assert b.bezug in teil, (b.schluessel, b.bezug)
    assert len(eintraege) == len(SECHS), eintraege


def test_satz4_der_teil_aus_a1183_steht_unveraendert():
    daten = HINWEIS.read_bytes()
    assert len(daten) > HINWEIS_BASIS_LAENGE
    assert hashlib.sha256(daten[:HINWEIS_BASIS_LAENGE]).hexdigest() == HINWEIS_BASIS_SHA256


def test_das_liesmich_nennt_den_schalter_und_nicht_mehr_nur_nicht_im_paket():
    text = LIESMICH.read_text(encoding="utf-8")
    assert "--bausteine" in text and "HINWEIS-LIZENZEN.txt" in text


ALTE_SAETZE = ("Abschnitt 7 des Skripts", "Abschnitt 7", "holt das Skript", "holt auf Wunsch das Skript",
               "geholt vom Skript", "das Skript selbst", "das Skript holt", "das Skript legt", "legt das Skript",
               "Skript die Karten", "führt das Skript", "Das Skript holt")


@pytest.mark.parametrize("datei", [HINWEIS, LIESMICH], ids=["HINWEIS-LIZENZEN", "LIESMICH-LINUX"])
def test_anleitungen_beschreiben_den_aufruf_ueber_das_modul_und_kein_ladendes_skript(datei):
    text = " ".join(datei.read_text(encoding="utf-8").split())
    for satz in ALTE_SAETZE:
        assert satz not in text, f"{datei.name}: «{satz}» beschreibt den alten Weg (das Skript lädt selbst)"
    assert "python -I -m aiimaging.bausteine" in text, f"{datei.name} nennt den Aufruf über das Modul nicht"
    assert "keinen Netzbefehl" in text, f"{datei.name} sagt nicht, dass das Skript nichts selbst lädt"


def test_das_skript_ist_gueltiges_bash_und_ohne_sudo():
    assert subprocess.run(["bash", "-n", str(SKRIPT)], capture_output=True).returncode == 0
    text = SKRIPT.read_text(encoding="utf-8")
    assert not re.search(r"(^|[\s;&|(])sudo\s", text), "das Skript braucht kein sudo"
    assert "curl | sh" not in text and "| sh" not in text and "| bash" not in text


def test_keine_fremden_programme_im_produkt_und_keine_regel_3_verletzung():
    """Regel 2 und 3: kein ``import bpy``, kein Benutzerpfad; Blender nur als entpacktes Binary."""
    skript = SKRIPT.read_text(encoding="utf-8")
    modul = MODUL.read_text(encoding="utf-8")
    assert "import bpy" not in skript and "import bpy" not in modul
    for text in (skript, modul, HINWEIS.read_text(encoding="utf-8"), LIESMICH.read_text(encoding="utf-8")):
        assert not re.search(r"/(home|Users)/[A-Za-z]", text), "Benutzerpfad"


# ============================================================================ Gegenprobe (5b)
# Angriffsliste in den sieben Kategorien aus A0970; Eingabe, erwartetes und gemessenes Urteil je Fall
# stehen in ``anhang/20261219-A1206/gegenprobe.md`` und für die Umstellung in
# ``anhang/20261219-A1232/gegenprobe.md`` der Zentrale. Jeder Fall hier ist ein Test.
def _nur_baustein(aus: str, schluessel: str) -> str:
    return _bericht(aus)[schluessel][0]


def _ersetze(schluessel: str, vorn: str, **felder):
    """``aendere`` für ``_dateien``: die erste Datei des Bausteins, deren Name mit ``vorn`` beginnt, ändern."""
    erledigt = []

    def f(d: B.Datei):
        if d.schluessel == schluessel and d.datei.startswith(vorn) and not erledigt:
            erledigt.append(d)
            return B.Datei(d.schluessel, felder.get("datei", d.datei), felder.get("adresse", d.adresse),
                           felder.get("sha256", d.sha256), felder.get("name", d.name))
        return d
    return f


# 1 · Kaputte Eingaben
def test_gp1a_eine_quelle_die_es_nicht_mehr_gibt_bricht_nur_diesen_baustein_ab(server, tmp_path, monkeypatch):
    _heim(monkeypatch, tmp_path)
    dateien = _dateien(server, aendere=_ersetze("himmel", "winter", adresse=server.url("/gibt-es-nicht.hdr")))
    rc, aus, fehler = _holen(_lauf(server, dateien=dateien))
    assert rc == 3 and _nur_baustein(aus, "himmel") == "abgebrochen", (aus[-800:], fehler[-800:])
    assert "winter__snow_field_2k.hdr" in fehler and "404" in fehler and "Traceback" not in fehler
    assert _nur_baustein(aus, "material") == "geholt"
    _kein_rest(tmp_path)


def test_gp1b_eine_fehlerseite_statt_des_zips_wird_nicht_als_textur_genommen(server, tmp_path, monkeypatch):
    """Die Quelle liefert HTML und die Tabelle trägt (wie nach einem Quellwechsel) deren Prüfsumme."""
    _heim(monkeypatch, tmp_path)
    html = b"<!DOCTYPE html><title>Fehler</title>"
    dateien = _dateien(server, aendere=_ersetze("material", "Wood096", sha256=_sha(html)))
    server.dateien["/Wood096_1K-JPG.zip"] = html
    rc, aus, fehler = _holen(_lauf(server, dateien=dateien))
    assert rc == 3 and _nur_baustein(aus, "material") == "abgebrochen", (aus[-800:], fehler[-800:])
    assert "Zip" in fehler and "Wood096" in fehler
    assert not list((_ordner() / "material").glob("fichte__*")), "Karten aus einem Nicht-Zip"


def _tabelle_kaputt(art: str):
    """Die feste Tabelle als Wert, an einer Stelle verdorben; ``(bausteine, dateien)``."""
    bausteine, dateien = list(B.BAUSTEINE), list(B.DATEIEN)
    if art == "zustand":
        b = bausteine[0]
        bausteine[0] = B.Baustein(b.schluessel, b.name, b.fassung, b.lizenz, "nur", b.bezug, b.satz)
    elif art == "ohne-satz":
        b = bausteine[1]
        bausteine[1] = B.Baustein(b.schluessel, b.name, b.fassung, b.lizenz, b.zustand, b.bezug, "")
    elif art == "fehlende-zeile":
        del bausteine[3]
    elif art == "umgestellt":
        bausteine[0], bausteine[1] = bausteine[1], bausteine[0]
    elif art == "fremder-baustein":
        dateien.append(B.Datei("umfeld", "x.hdr", "https://dl.polyhaven.org/x", "0" * 64, "x"))
    elif art == "unbekannter-schluessel":
        dateien.append(B.Datei("was", "x.hdr", "https://dl.polyhaven.org/x", "0" * 64, "x"))
    return tuple(bausteine), tuple(dateien)


@pytest.mark.parametrize("art", ["zustand", "ohne-satz", "fehlende-zeile", "umgestellt", "fremder-baustein",
                                 "unbekannter-schluessel"])
def test_gp1c_eine_fehlerhafte_tabelle_endet_mit_satz_und_ohne_abruf(server, tmp_path, monkeypatch, art):
    """Ersatz für die Zeilenfälle der Shell-Tabelle (siehe Kopf der Datei): ``tabelle_pruefen`` weist ab."""
    _heim(monkeypatch, tmp_path)
    lauf = _lauf(server)
    lauf.bausteine, lauf.dateien = _tabelle_kaputt(art)
    with pytest.raises(B.Abgewiesen, match="Tabelle der Bausteine ist"):
        _holen(lauf)
    assert server.log == [], "vor der Prüfung der Tabelle wurde abgerufen"
    assert not _ordner().exists(), "es wurde etwas angelegt"


def test_gp1c_die_echte_tabelle_besteht_ihre_eigene_pruefung(server, tmp_path, monkeypatch):
    _heim(monkeypatch, tmp_path)
    B.tabelle_pruefen(_lauf(server))
    B.tabelle_pruefen(B.Lauf(ordner=tmp_path / "x"))


# 2 · Abbruch und Signale
def fahre(konfig: str) -> None:
    """Nur für den Kindprozess der Signalprobe: ``B.main`` wirklich fahren, mit der Stellvertreter-Tabelle."""
    k = json.loads(Path(konfig).read_text(encoding="utf-8"))
    dateien = tuple(B.Datei(*d) for d in k["dateien"])
    echt = B.Lauf
    B.MIN_FREI = 0

    def lauf(ordner):
        return echt(ordner=ordner, dateien=dateien, hosts=frozenset({"127.0.0.1"}), schemata=("http",),
                    op=B.oeffner(http_erlaubt=True), ausfuehren=_Ausfuehren(), python="/usr/bin/python3")
    B.Lauf = lauf
    sys.exit(B.main([]))


def test_gp2_ein_signal_mitten_im_abruf_laesst_keine_halbe_datei_und_ein_neuer_lauf_setzt_fort(server, tmp_path, monkeypatch):
    heim = _heim(monkeypatch, tmp_path)
    dateien = _dateien(server)
    server.halb.add(f"/{TOP}.tar.xz")
    konfig = tmp_path / "konfig.json"
    konfig.write_text(json.dumps({"dateien": [list(dataclasses.astuple(d)) for d in dateien]}), encoding="utf-8")
    env = {**os.environ, "HOME": str(heim)}
    env.pop("XDG_DATA_HOME", None)
    p = subprocess.Popen([sys.executable, "-c",
                          "import sys; sys.path[:0] = [sys.argv[1], sys.argv[2]]; "
                          "import test_a1206_bausteine as T; T.fahre(sys.argv[3])",
                          str(WURZEL / "src"), str(Path(__file__).parent), str(konfig)],
                         env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, cwd=tmp_path)
    try:
        assert server.angefragt.wait(60), "der Lauf hat nie angefragt"
        time.sleep(0.5)
        p.send_signal(signal.SIGTERM)
        out, err = p.communicate(timeout=60)
    finally:
        if p.poll() is None:
            p.kill()
    assert p.returncode == 130, (p.returncode, out, err)
    assert "abgebrochen (Signal)" in err
    _kein_rest(heim)
    assert not list((heim / ".local/share/visbox/bausteine/blender").glob("blender-5*/*")), "halber Baustein"
    server.halb.clear()
    server.frei.set()
    rc, aus, fehler = _holen(_lauf(server, dateien=dateien))
    assert rc == 0 and _nur_baustein(aus, "blender") == "geholt", (aus[-800:], fehler[-800:])


def _lebende(zeichen: str) -> dict[int, str]:
    """Prozessnummer und Befehlszeile aller lebenden Prozesse, die ``zeichen`` nennen (Prozessliste /proc)."""
    aus = {}
    for p in Path("/proc").iterdir():
        if not p.name.isdigit() or int(p.name) == os.getpid():
            continue
        try:
            zeile = (p / "cmdline").read_bytes().replace(b"\0", b" ").decode("utf-8", "replace")
            zustand = (p / "stat").read_text().rsplit(")", 1)[1].split()[0]
        except OSError:
            continue
        if zeichen in zeile and zustand != "Z":
            aus[int(p.name)] = zeile.strip()
    return aus


def test_gp2_ein_signal_an_das_skript_mitten_im_abruf_endet_mit_130_ohne_lebenden_modulprozess(server, tmp_path, monkeypatch):
    """G-A1232 R1, E6: die Eigenschaft gilt am Skript, nicht nur am Modul. SIGTERM an ``bash install-linux.sh``
    mitten im Abruf: Ausgang 130, «abgebrochen (Signal)», keine halbe Datei, und danach lebt kein Modulprozess
    mehr (Prozessliste). Ein Skript, das das Modul als Kind ohne ``exec`` und ohne ``trap`` ruft, endet mit
    143 und lässt das Modul verwaist weiterladen."""
    dateien = _dateien(server)
    server.halb.add(f"/{TOP}.tar.xz")
    konfig = tmp_path / "konfig.json"
    konfig.write_text(json.dumps({"dateien": [list(dataclasses.astuple(d)) for d in dateien]}), encoding="utf-8")
    vorab = ("#!/bin/sh\n"
             '[ "$1 $2 $3" = "-I -m aiimaging.bausteine" ] || exit 99\n'
             f"exec {shlex.quote(sys.executable)} -c 'import sys; sys.path[:0] = [sys.argv[1], sys.argv[2]]; "
             f"import test_a1206_bausteine as T; T.fahre(sys.argv[3])' {shlex.quote(str(WURZEL / 'src'))} "
             f"{shlex.quote(str(Path(__file__).parent))} {shlex.quote(str(konfig))}\n")
    befehl, env, ziel, heim = _skript_vorbereiten(tmp_path, "--nur-bausteine", vorab_python=vorab)
    aus, fehler = tmp_path / "aus.txt", tmp_path / "fehler.txt"   # Dateien statt Rohre: ein verwaister Prozess hielte Rohre offen
    with aus.open("w") as a, fehler.open("w") as f:
        p = subprocess.Popen(befehl, env=env, stdout=a, stderr=f, cwd=tmp_path)
        try:
            assert server.angefragt.wait(60), "der Lauf hat nie angefragt"
            time.sleep(0.5)
            assert _lebende(str(konfig)), "der Modulprozess läuft nicht, die Probe misst nichts"
            p.send_signal(signal.SIGTERM)
            rc = p.wait(timeout=60)
            time.sleep(1.0)
            uebrig = list(_lebende(str(konfig)).values())
        finally:
            for pid in _lebende(str(konfig)):   # nie etwas Lebendes zurücklassen, auch wenn die Probe rot ist
                with contextlib.suppress(OSError):
                    os.kill(pid, signal.SIGKILL)
            if p.poll() is None:
                p.kill()
    assert rc == 130, (rc, aus.read_text()[-300:], fehler.read_text()[-300:])
    assert "abgebrochen (Signal)" in fehler.read_text(), fehler.read_text()[-400:]
    assert uebrig == [], f"nach dem Signal lebt noch ein Modulprozess: {uebrig}"
    monkeypatch.setenv("HOME", str(heim))
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    _kein_rest(heim)
    assert not list((heim / ".local/share/visbox/bausteine/blender").glob("blender-5*/*")), "halber Baustein"
    server.halb.clear()
    server.frei.set()
    rc2, aus2, fehler2 = _holen(_lauf(server, dateien=dateien))
    assert rc2 == 0 and _nur_baustein(aus2, "blender") == "geholt", (aus2[-800:], fehler2[-800:])


# 3 · Zeichen-Doppelgänger
@pytest.mark.parametrize("name", ["../draussen.hdr", "ｅvil__x_2k.hdr", ".versteckt.hdr", "a/b.hdr", "a b.hdr", "x..y.hdr"],
                         ids=["Hochpfad", "Vollbreite", "Punkt-vorn", "Schraegstrich", "Leerzeichen", "Doppelpunkt"])
def test_gp3a_ein_dateiname_mit_pfad_oder_doppelgaenger_wird_abgewiesen(server, tmp_path, monkeypatch, name):
    _heim(monkeypatch, tmp_path)
    dateien = _dateien(server, aendere=_ersetze("himmel", "morgen", datei=name))
    with pytest.raises(B.Abgewiesen, match="fehlerhaft"):
        _holen(_lauf(server, dateien=dateien))
    assert server.log == [], "der Name wurde abgerufen"
    assert not list(tmp_path.rglob("draussen*")) and not (tmp_path.parent / "draussen.hdr").exists()
    assert not _ordner().exists()


def test_gp3b_ein_heim_mit_leerzeichen_und_umlaut_geht(server, tmp_path, monkeypatch):
    heim = _heim(monkeypatch, tmp_path, "Büro Heim ä")
    rc, aus, fehler = _holen(_lauf(server))
    assert rc == 0, (aus[-600:], fehler[-600:])
    ordner = heim / ".local" / "share" / "visbox" / "bausteine"
    assert os.access(ordner / "blender" / TOP / "blender", os.X_OK)
    # die Datei, mit der Visbox die Orte findet, muss in einer echten Shell mit Leerzeichen und Umlaut laufen
    namen = ("AIIMAGING_BLENDER", "AIIMAGING_IFC_PYTHON", "AIIMAGING_HIMMEL_ORDNER", "AIIMAGING_MATERIAL_ORDNER",
             "AIIMAGING_UMFELD_ORDNER")
    skript = '. "$1" || exit 7; shift; for n in "$@"; do eval "printf \'%s\\n\' \\"\\${$n}\\""; done'
    r = subprocess.run(["bash", "-c", skript, "bash", str(ordner / "umgebung.sh"), *namen], capture_output=True,
                       text=True, env={"PATH": "/usr/bin:/bin"}, timeout=30)
    assert r.returncode == 0, (r.stdout, r.stderr)
    pfade = r.stdout.splitlines()
    assert len(pfade) == len(namen), (pfade, r.stderr)
    for n, p in zip(namen, pfade):
        assert p.startswith(str(ordner)) and Path(p).exists(), (n, p)
    # und die Zeile «laden mit:» der Ausgabe nennt denselben Pfad, richtig gequotet
    zeile = [z for z in aus.splitlines() if z.startswith("Die Orte für Visbox stehen in")][0]
    assert shlex.split(zeile.split("laden mit:", 1)[1])[1] == str(ordner / "umgebung.sh")


# 4 · Zeitgrenzen
def test_gp4_eine_stumme_quelle_haelt_den_lauf_nicht_ewig_auf(server, tmp_path, monkeypatch):
    _heim(monkeypatch, tmp_path)
    server.wartezeit = 8
    dateien = _dateien(server)
    server.stumm.add(f"/{TOP}.tar.xz")
    t0 = time.monotonic()
    rc, aus, fehler = _holen(_lauf(server, dateien=dateien, frist=1.0))
    dauer = time.monotonic() - t0
    assert rc == 3 and _nur_baustein(aus, "blender") == "abgebrochen", (aus[-600:], fehler[-600:])
    assert "antwortet nicht innerhalb von 1 s" in fehler and dauer < 6, (dauer, fehler)
    assert _nur_baustein(aus, "himmel") == "geholt"
    _kein_rest(tmp_path)


def test_gp4_die_frist_ist_eine_feste_zahl_und_kommt_nicht_von_aussen(monkeypatch):
    """Die Shell-Fassung las ``VISBOX_ABRUF_FRIST``; das Modul hat keine Nahtstelle dafür (A1229 R2)."""
    monkeypatch.setenv("VISBOX_ABRUF_FRIST", "9999")
    assert B.Lauf(ordner=Path("/x")).frist == B.FRIST_S == 60.0
    assert "VISBOX_ABRUF_FRIST" not in MODUL.read_text(encoding="utf-8")


# 5 · Form-Löcher
def test_gp5a_ein_blender_archiv_ohne_binary_ist_nicht_geholt(server, tmp_path, monkeypatch):
    _heim(monkeypatch, tmp_path)
    daten = _tar(mit_binary=False)
    dateien = _dateien(server, aendere=_ersetze("blender", "blender", sha256=_sha(daten)))
    server.dateien[f"/{TOP}.tar.xz"] = daten
    rc, aus, fehler = _holen(_lauf(server, dateien=dateien))
    assert rc == 3 and _nur_baustein(aus, "blender") == "abgebrochen", (aus[-600:], fehler[-600:])
    assert f"fehlt {TOP}/blender" in fehler
    assert not (_ordner() / "blender" / TOP).exists()
    _kein_rest(tmp_path)


def test_gp5a_ein_archiv_das_aus_dem_ordner_ausbricht_legt_nichts_ausserhalb_ab(server, tmp_path, monkeypatch):
    _heim(monkeypatch, tmp_path)
    daten = _tar(boese=True)
    dateien = _dateien(server, aendere=_ersetze("blender", "blender", sha256=_sha(daten)))
    server.dateien[f"/{TOP}.tar.xz"] = daten
    rc, aus, fehler = _holen(_lauf(server, dateien=dateien))
    assert rc == 3 and _nur_baustein(aus, "blender") == "abgebrochen", (aus[-600:], fehler[-600:])
    assert not list(tmp_path.rglob("ausbruch.txt"))


def test_gp5b_ein_zip_ohne_farbkarte_ist_keine_textur(server, tmp_path, monkeypatch):
    _heim(monkeypatch, tmp_path)
    daten = _zip("Wood096_1K-JPG", farbe=False)
    dateien = _dateien(server, aendere=_ersetze("material", "Wood096", sha256=_sha(daten)))
    server.dateien["/Wood096_1K-JPG.zip"] = daten
    rc, aus, fehler = _holen(_lauf(server, dateien=dateien))
    assert rc == 3 and _nur_baustein(aus, "material") == "abgebrochen"
    assert "Farbkarte" in fehler


def test_gp5c_ein_ifc_rad_in_der_falschen_fassung_ist_nicht_geholt(server, tmp_path, monkeypatch):
    """Die Umgebung trägt IfcOpenShell 0.8.4, die Tabelle verlangt 0.8.5: der Baustein bricht ab."""
    _heim(monkeypatch, tmp_path)
    ausfuehren = _Ausfuehren(installiert="0.8.4")
    rc, aus, fehler = _holen(_lauf(server, ausfuehren=ausfuehren))
    assert rc == 3 and _nur_baustein(aus, "ifc") == "abgebrochen", (aus[-600:], fehler[-600:])
    assert "fehlt IfcOpenShell 0.8.5" in fehler and "Traceback" not in fehler
    assert _nur_baustein(aus, "blender") == "geholt"
    assert any("install" in a for a in ausfuehren.aufrufe), "pip lief gar nicht: die Probe prüfte nichts"
    # und umgekehrt: dieselbe Probe mit der richtigen Fassung ist geholt (die Probe kann grün sein)
    rc2, aus2, _ = _holen(_lauf(server, ausfuehren=_Ausfuehren(installiert="0.8.5"), ordner=tmp_path / "zwei"))
    assert rc2 == 0 and _nur_baustein(aus2, "ifc") == "geholt"


def test_gp5d_liegt_eine_datei_dort_wo_ein_ordner_hin_soll_gibt_es_einen_satz(server, tmp_path, monkeypatch):
    _heim(monkeypatch, tmp_path)
    ordner = _ordner()
    ordner.mkdir(parents=True)
    (ordner / "himmel").write_text("ich bin eine Datei, kein Ordner\n")
    rc, aus, fehler = _holen(_lauf(server))
    assert rc == 3 and _nur_baustein(aus, "himmel") == "abgebrochen", (aus[-600:], fehler[-600:])
    assert "liess sich nicht anlegen" in fehler and "Traceback" not in fehler
    assert (ordner / "himmel").read_text().startswith("ich bin eine Datei"), "die fremde Datei blieb unberührt"
    assert _nur_baustein(aus, "material") == "geholt"


# 6 · Last
def test_gp6a_wenig_platz_wird_vor_dem_abruf_gemeldet(server, tmp_path, monkeypatch):
    _heim(monkeypatch, tmp_path)
    monkeypatch.setattr(B, "MIN_FREI", 2 * 1024 * 1024 * 1024)   # die echte Grenze, nicht die der Cloud
    Platte = namedtuple("Platte", "total used free")
    monkeypatch.setattr(B.shutil, "disk_usage", lambda p: Platte(1000 * 1024, 900 * 1024, 100 * 1024))
    with pytest.raises(B.Abgewiesen, match="weniger als 2 GB frei") as e:
        _holen(_lauf(server))
    assert "Nächster Schritt" in str(e.value)
    assert server.log == [], "vor der Platzprüfung wurde abgerufen"
    assert not _ordner().exists() or not list(_ordner().rglob("*"))


def test_gp6b_eine_riesige_karte_im_zip_wird_nicht_entpackt(server, tmp_path, monkeypatch):
    _heim(monkeypatch, tmp_path)
    daten = _zip("Wood096_1K-JPG", gross=True)
    assert len(daten) < 5 * 1024 * 1024
    dateien = _dateien(server, aendere=_ersetze("material", "Wood096", sha256=_sha(daten)))
    server.dateien["/Wood096_1K-JPG.zip"] = daten
    rc, aus, fehler = _holen(_lauf(server, dateien=dateien))
    assert rc == 3 and _nur_baustein(aus, "material") == "abgebrochen", (aus[-600:], fehler[-600:])
    assert "200 MB" in fehler
    assert not list((_ordner() / "material").glob("fichte__*"))


# 7 · Rechte als nobody
def test_gp7_als_nobody_ohne_schreibrecht_im_heim_gibt_es_den_satz_und_nichts_wird_angelegt():
    import tempfile
    if os.geteuid() != 0 or not shutil.which("setpriv"):
        pytest.skip("braucht root und setpriv, um als nobody zu laufen")
    wurzel = Path(tempfile.mkdtemp(dir="/tmp", prefix="a1232-nobody-"))
    try:
        wurzel.chmod(0o755)
        heim = wurzel / "heim"
        heim.mkdir()
        heim.chmod(0o555)
        paket = wurzel / "pkg" / "aiimaging"   # nur das Modul, lesbar für nobody (die Cloud liegt unter root)
        paket.mkdir(parents=True)
        (paket / "__init__.py").write_text("")
        shutil.copy(MODUL, paket / "bausteine.py")
        for d in (wurzel / "pkg", paket):
            d.chmod(0o755)
        for d in paket.iterdir():
            d.chmod(0o644)
        python = shutil.which("python3.12") or shutil.which("python3.11") or "/usr/bin/python3"
        r = subprocess.run(["setpriv", "--reuid=65534", "--regid=65534", "--clear-groups", python, "-I", "-c",
                            "import sys; sys.path.insert(0, sys.argv[1]); from aiimaging import bausteine as b; "
                            "sys.exit(b.main([]))", str(wurzel / "pkg")],
                           capture_output=True, text=True, timeout=60, cwd="/",
                           env={"PATH": "/usr/bin:/bin", "HOME": str(heim)})
        assert r.returncode == 2 and "kann nicht geschrieben werden" in r.stderr and "Nächster Schritt" in r.stderr, (r.stdout, r.stderr)
        assert not list(heim.iterdir()), "es wurde etwas angelegt"
    finally:
        subprocess.run(["chmod", "-R", "u+w", str(wurzel)])
        shutil.rmtree(wurzel, ignore_errors=True)
