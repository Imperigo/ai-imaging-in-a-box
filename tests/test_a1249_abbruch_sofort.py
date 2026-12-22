"""A1249 «Strg+C wirkt sofort» (Rest aus G-A1239 R2, Mängel M4 und M5).

**Satz 1 (M4)** Strg+C wirkte im Verbindungsaufbau erst nach 49 s, bei einem tröpfelnden Server nach 167 s: der
Behandler setzt nur eine Marke, und Python wiederholt einen unterbrochenen Netzaufruf mit der vollen Frist
(PEP 475). Jetzt läuft jeder Netzaufruf (Namensauflösung, Verbinden, TLS-Handschlag, Senden, Lesen) in kurzen
Versuchen von höchstens ``B.VERSUCH_S`` und prüft danach die Marke. Gemessen wird die Zeit vom Signal bis zum Ende
des Prozesses: innert 1 s, Ausgang 130, Abbruchsatz, keine ``.teil``-Datei; je Fall 20 Läufe.
**Satz 2 (M5)** Signale, die nach dem Aufräumen noch eintrafen, trafen den Standard-Handler (Ausgang -1, -2, -15).
Jetzt sind HUP, INT und TERM ab dem ersten Signal ignoriert, bis aufgeräumt ist; danach endet ein weiteres Signal
den Prozess ausdrücklich mit 130 (``B._spaet``).

Die Stellvertreter (Server, Heimordner, Tabelle) kommen aus ``test_a1206_bausteine``, Urteil und Kindprozess der
Signalproben aus ``test_a1239_abbruch_fest``.
"""
import contextlib
import dataclasses
import json
import os
import signal
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
import test_a1206_bausteine as T
import test_a1239_abbruch_fest as F
from test_a1206_bausteine import _platz, server  # noqa: F401  (Fixtures der Stellvertreter)
from test_a1239_abbruch_fest import gewoehnlicher_start  # noqa: F401  (A1368: gleich, wie die Sammlung startete)

from aiimaging import bausteine as B

WURZEL = Path(__file__).resolve().parents[1]
ABBRUCH = (signal.SIGHUP, signal.SIGINT, signal.SIGTERM)
SIGNALE = [signal.SIGHUP, signal.SIGINT, signal.SIGTERM]
NAMEN = ["HUP", "INT", "TERM"]
WDH = int(os.environ.get("VISBOX_A1249_WIEDERHOLUNGEN", "20"))   # Satz 1: je Fall mindestens 20 Läufe
GRENZE_S = 1.0                                                    # Satz 1: innert 1 s
WARTEN_S = 8.0                                                    # danach gilt der Lauf als hängend (rot)

# Der Kindprozess fährt ``B.main`` wirklich, mit einer Tabelle, deren Blender-Adresse auf den Stellvertreter der
# Phase zeigt (http oder https). Er meldet in der Markerdatei, sobald ``lade`` beginnt.
KIND = r'''
import json, sys
from pathlib import Path
src, konfig, marker = sys.argv[1:4]
sys.path.insert(0, src)
from aiimaging import bausteine as B
k = json.loads(Path(konfig).read_text(encoding="utf-8"))
dateien = tuple(B.Datei(*d) for d in k["dateien"])
B.MIN_FREI = 0
B.GEHOLT = ("blender",)
echt_lade = B.lade


def lade(*a, **kw):
    with open(marker, "a") as f:
        f.write("lade\n")
    return echt_lade(*a, **kw)


B.lade = lade
echt = B.Lauf


def lauf(ordner):
    return echt(ordner=ordner, dateien=dateien, hosts=frozenset({"127.0.0.1"}), schemata=("http", "https"),
                op=B.oeffner(http_erlaubt=True), python=sys.executable)


B.Lauf = lauf
sys.exit(B.main([]))
'''


class _Stellvertreter:
    """Ein Server, der eine Phase des Verbindungsaufbaus festhält.

    * ``nimmt_nicht_an``: die Warteschlange ist voll (``listen(0)`` und eine Füllverbindung); jedes weitere Verbinden
      bleibt im Aufbau stehen.
    * ``schweigt``: nimmt an und sendet nie etwas (keine Kopfzeilen, kein TLS-Handschlag).
    * ``tropft``: nimmt an und sendet die Kopfzeile Byte für Byte, alle 0,3 s eines.
    """

    def __init__(self, art: str):
        self.art = art
        self.angenommen = threading.Event()
        self._halten: list = []
        self._ende = threading.Event()
        self.s = socket.socket()
        self.s.bind(("127.0.0.1", 0))
        self.port = self.s.getsockname()[1]
        if art == "nimmt_nicht_an":
            self.s.listen(0)
            fuell = socket.create_connection(("127.0.0.1", self.port), timeout=2)
            self._halten.append(fuell)
        else:
            self.s.listen(8)
            threading.Thread(target=self._annehmen, daemon=True).start()

    def _annehmen(self):
        while not self._ende.is_set():
            try:
                c, _ = self.s.accept()
            except OSError:
                return
            self._halten.append(c)
            self.angenommen.set()
            if self.art == "tropft":
                threading.Thread(target=self._tropfen, args=(c,), daemon=True).start()

    def _tropfen(self, c):
        kopf = b"HTTP/1.0 200 OK\r\nX-Tropf: " + b"a" * 400
        for i in range(len(kopf)):
            if self._ende.wait(0.3):
                return
            try:
                c.sendall(kopf[i:i + 1])
            except OSError:
                return

    def schliessen(self):
        self._ende.set()
        for c in self._halten:
            with contextlib.suppress(OSError):
                c.close()
        with contextlib.suppress(OSError):   # close() allein weckt accept() nicht: der Faden nähme späteren Proben Verbindungen weg
            self.s.shutdown(socket.SHUT_RDWR)
        with contextlib.suppress(OSError):
            self.s.close()


def _phase_fahren(tmp_path, server, art: str, schema: str, sig):
    """Ein Lauf: der Kindprozess hängt in der Phase ``art``; 0,5 s danach kommt ``sig``. Gibt Dauer vom Signal bis
    zum Ende, Ausgang, stderr und die Reste zurück."""
    sv = _Stellvertreter(art)
    try:
        heim = tmp_path / "heim"
        heim.mkdir(exist_ok=True)
        dateien = [dataclasses.replace(d, adresse=f"{schema}://127.0.0.1:{sv.port}/{d.datei}")
                   for d in T._dateien(server) if d.schluessel == "blender"]   # GEHOLT ist im Kind nur Blender
        konfig = tmp_path / "konfig.json"
        konfig.write_text(json.dumps({"dateien": [list(dataclasses.astuple(d)) for d in dateien]}), encoding="utf-8")
        kind = tmp_path / "kind.py"
        kind.write_text(KIND, encoding="utf-8")
        marker = tmp_path / "marker"
        env = {"PATH": "/usr/bin:/bin", "HOME": str(heim), "LANG": "C.UTF-8"}
        p = subprocess.Popen([sys.executable, "-I", str(kind), str(WURZEL / "src"), str(konfig), str(marker)],
                             env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, cwd=tmp_path)
        try:
            F._warte_zeilen(marker, 1, p)
            if art != "nimmt_nicht_an":
                assert sv.angenommen.wait(10), "der Lauf hat nie verbunden"
            time.sleep(0.5)
            assert p.poll() is None, ("der Lauf endete vor dem Signal", p.returncode, p.stderr.read())
            t = time.monotonic()
            p.send_signal(sig)
            try:
                _out, err = p.communicate(timeout=WARTEN_S)
            except subprocess.TimeoutExpired:
                p.kill()
                _out, err = p.communicate()
            dauer = time.monotonic() - t
        finally:
            if p.poll() is None:
                p.kill()
                p.wait()
        return dauer, p.returncode, err, F._reste(tmp_path)
    finally:
        sv.schliessen()


# ------------------------------------------------------------------------------ Satz 1: M4
@pytest.mark.parametrize("wdh", range(WDH))
@pytest.mark.parametrize("art,schema", [("nimmt_nicht_an", "http"), ("schweigt", "http"), ("tropft", "http"),
                                        ("schweigt", "https")],
                         ids=["verbinden", "kopfzeilen", "tropfend", "tls-handschlag"])
def test_satz1_strg_c_im_verbindungsaufbau_wirkt_innert_einer_sekunde(art, schema, wdh, server, tmp_path):
    sig = SIGNALE[wdh % 3]
    dauer, rc, err, reste = _phase_fahren(tmp_path, server, art, schema, sig)
    assert rc == 130, (f"Ausgang {rc} statt 130 nach {dauer:.1f} s ({signal.Signals(sig).name})", err[-500:])
    assert dauer < GRENZE_S, f"{art}: das Signal wirkte erst nach {dauer:.2f} s (Ziel unter {GRENZE_S} s)"
    assert "abgebrochen (Signal)" in err, err[-500:]
    assert "Visbox-Bausteine: Baustein " not in err, err[-500:]
    assert reste == [], f"liegen gebliebene Reste: {reste}"


def test_satz1_die_frist_eines_netzaufrufs_bleibt_gleich_und_endet_als_fehler(server, tmp_path, monkeypatch):
    """Die kurzen Versuche ändern die Frist nicht: ein schweigender Server ist nach der Frist ein Fehler des
    Bausteins (wie bisher), kein Abbruch und kein früheres Ende."""
    sv = _Stellvertreter("schweigt")
    monkeypatch.setattr(B, "_MARKE", [])
    try:
        t = time.monotonic()
        with pytest.raises(B.Fehler, match="antwortet nicht innerhalb von 2 s"):
            B.lade(f"http://127.0.0.1:{sv.port}/x.tar.xz", tmp_path / "x.tar.xz", "0" * 64,
                   hosts=frozenset({"127.0.0.1"}), schemata=("http",), op=B.oeffner(http_erlaubt=True), frist=2.0)
        dauer = time.monotonic() - t
    finally:
        sv.schliessen()
    assert 1.9 <= dauer < 3.0, f"Frist 2 s, gewartet {dauer:.2f} s"
    assert F._reste(tmp_path) == []


def test_satz1_jeder_versuch_dauert_hoechstens_eine_halbe_sekunde():
    """Entscheid der Steuerung: höchstens 0,5 s je Versuch."""
    assert 0 < B.VERSUCH_S <= 0.5


def test_satz1_ein_ganzer_abruf_laeuft_ueber_die_kurzen_versuche_und_liefert_die_datei(server, tmp_path, monkeypatch):
    """Die Netzschleife ändert am Ergebnis nichts: die Datei kommt vollständig und mit Prüfsumme an."""
    T._heim(monkeypatch, tmp_path)
    (f,) = [d for d in T._dateien(server) if d.schluessel == "blender"]
    ziel = tmp_path / "ziel" / f.datei
    B.lade(f.adresse, ziel, f.sha256, hosts=frozenset({"127.0.0.1"}), schemata=("http",),
           op=B.oeffner(http_erlaubt=True))
    assert ziel.is_file()
    assert F._reste(tmp_path) == []


# ------------------------------------------------------------------------------ Satz 2: M5
@pytest.mark.parametrize("wdh", range(2))
@pytest.mark.parametrize("sig", SIGNALE, ids=NAMEN)
def test_satz2_der_gestreckte_sturm_endet_mit_130(sig, wdh, server, tmp_path):
    """G-A1239 R2 ``sturm_dauer.py``: 200 Signale im Abstand von 10 ms während des Abrufs. Die späten treffen den
    Prozess nach dem Aufräumen; vorher Ausgang -1, -2, -15 (6 von 6)."""
    p, marker, _ = F._fahre(tmp_path, server, "abruf")
    try:
        for _ in range(200):
            try:
                p.send_signal(sig)
            except ProcessLookupError:
                break
            time.sleep(0.01)
        _out, err = F._beende(p)
    finally:
        if p.poll() is None:
            p.kill()
    F._urteil(p, err, tmp_path, marker)


SPAET = r'''
import os, signal, sys, time
src, tests, konfig, sig = sys.argv[1:5]
sys.path[:0] = [src, tests]
import test_a1206_bausteine as T
from aiimaging import bausteine as B
echt_lade = B.lade


def lade(*a, **kw):
    os.kill(os.getpid(), signal.SIGTERM)   # der Lauf bricht ab
    time.sleep(0.1)
    return echt_lade(*a, **kw)


B.lade = lade
try:
    T.fahre(konfig)
except SystemExit as e:
    rc = e.code
print("MAIN", rc, flush=True)
os.kill(os.getpid(), int(sig))             # ein spätes Signal, nach dem Ende von main
time.sleep(2)
print("UEBERLEBT", flush=True)
sys.exit(0)
'''


@pytest.mark.parametrize("sig", SIGNALE, ids=NAMEN)
def test_satz2_ein_signal_nach_dem_ende_eines_abgebrochenen_laufs_endet_ausdruecklich_mit_130(sig, server, tmp_path):
    """Nach dem Aufräumen eines abgebrochenen Laufs endet ein weiteres Signal den Prozess mit 130, nie über den
    Standard-Handler (der hiesse -1, -2 oder -15, oder ein KeyboardInterrupt)."""
    heim = tmp_path / "heim"
    heim.mkdir()
    konfig = tmp_path / "konfig.json"
    konfig.write_text(json.dumps({"dateien": [list(dataclasses.astuple(d)) for d in T._dateien(server)]}),
                      encoding="utf-8")
    kind = tmp_path / "spaet.py"
    kind.write_text(SPAET, encoding="utf-8")
    env = {"PATH": "/usr/bin:/bin", "HOME": str(heim), "LANG": "C.UTF-8"}
    p = subprocess.run([sys.executable, "-I", str(kind), str(WURZEL / "src"), str(Path(__file__).parent),
                        str(konfig), str(int(sig))], env=env, capture_output=True, text=True, cwd=tmp_path, timeout=60)
    assert "MAIN 130" in p.stdout, (p.stdout[-300:], p.stderr[-500:])
    assert "UEBERLEBT" not in p.stdout, "das späte Signal blieb ohne Wirkung"
    assert p.returncode == 130, (p.returncode, p.stderr[-500:])
    assert "Traceback" not in p.stderr, p.stderr[-800:]


def test_a1368_das_spaete_signal_haengt_nicht_am_start_der_sammlung():
    """A1368: im Hintergrund gestartet (``… &``) erbte der Kindprozess ein ignoriertes SIGINT; das Produkt stellte es
    nach dem Lauf richtig wieder her, und das späte INT blieb ohne Wirkung. So fiel [INT] in vollen Sammlungen."""
    F.sammlung_im_hintergrund(__file__, [
        f"test_satz2_ein_signal_nach_dem_ende_eines_abgebrochenen_laufs_endet_ausdruecklich_mit_130[{n}]"
        for n in NAMEN])


def _behandler(monkeypatch, tmp_path, tun):
    """``B.main`` in diesem Prozess; ``tun()`` läuft an Stelle von ``holen``. Die Behandler des Prozesses werden
    nach der Probe zurückgesetzt."""
    T._heim(monkeypatch, tmp_path)
    monkeypatch.setattr(B, "holen", lambda _lauf: tun())


@pytest.fixture
def behandler_zurueck():
    alt = {s: signal.getsignal(s) for s in ABBRUCH}
    yield alt
    for s, h in alt.items():
        signal.signal(s, h)


def test_satz2_ab_dem_ersten_signal_sind_hup_int_und_term_ignoriert(monkeypatch, tmp_path, behandler_zurueck):
    gesehen = {}

    def tun():
        os.kill(os.getpid(), signal.SIGTERM)
        time.sleep(0.05)
        gesehen.update({s: signal.getsignal(s) for s in ABBRUCH})
        B._halbe_weg(tmp_path)   # «bis zum Ende des Aufräumens»
        gesehen.update({("nach", s): signal.getsignal(s) for s in ABBRUCH})
        return 0
    _behandler(monkeypatch, tmp_path, tun)
    assert B.main([]) == 130
    for s in ABBRUCH:
        assert gesehen[s] == signal.SIG_IGN, f"{signal.Signals(s).name} nach dem ersten Signal: {gesehen[s]}"
        assert gesehen[("nach", s)] == signal.SIG_IGN, f"{signal.Signals(s).name} im Aufräumen: {gesehen[('nach', s)]}"


def test_satz2_nach_einem_abbruch_tritt_an_die_stelle_des_standard_handlers_das_ende_mit_130(
        monkeypatch, tmp_path, behandler_zurueck):
    signal.signal(signal.SIGINT, signal.default_int_handler)
    signal.signal(signal.SIGTERM, signal.SIG_DFL)
    signal.signal(signal.SIGHUP, signal.SIG_DFL)

    def tun():
        os.kill(os.getpid(), signal.SIGINT)
        time.sleep(0.05)
        return 0
    _behandler(monkeypatch, tmp_path, tun)
    assert B.main([]) == 130
    nachher = {signal.Signals(s).name: signal.getsignal(s) for s in ABBRUCH}
    assert all(h is B._spaet for h in nachher.values()), nachher
    assert B._MARKE == []


def test_satz2_ein_eigener_behandler_und_ein_geerbtes_sig_ign_kommen_nach_dem_abbruch_zurueck(
        monkeypatch, tmp_path, behandler_zurueck):
    def eigen(_s, _f):
        pass
    signal.signal(signal.SIGHUP, signal.SIG_IGN)   # wie nohup
    signal.signal(signal.SIGINT, eigen)

    def tun():
        os.kill(os.getpid(), signal.SIGTERM)
        time.sleep(0.05)
        return 0
    _behandler(monkeypatch, tmp_path, tun)
    assert B.main([]) == 130
    assert signal.getsignal(signal.SIGHUP) == signal.SIG_IGN
    assert signal.getsignal(signal.SIGINT) is eigen
    assert signal.getsignal(signal.SIGTERM) is B._spaet


def test_satz2_ohne_abbruch_sind_die_behandler_danach_wie_vorher(monkeypatch, tmp_path, behandler_zurueck):
    signal.signal(signal.SIGTERM, signal.SIG_DFL)
    vorher = {s: signal.getsignal(s) for s in ABBRUCH}
    _behandler(monkeypatch, tmp_path, lambda: 0)
    assert B.main([]) == 0
    assert {s: signal.getsignal(s) for s in ABBRUCH} == vorher


def test_satz2_der_weckfaden_haelt_nur_noch_kindprozesse_an():
    """Entscheid 3: der Weckfaden bleibt nur, wo er nach den kurzen Versuchen noch nötig ist (Kindprozesse wie
    pip). Das Netz weckt er nicht mehr."""
    assert not hasattr(B, "_OFFEN") and not hasattr(B, "_weckbar")
    assert hasattr(B, "_weckfaden") and hasattr(B, "_kinder")


def test_satz2_beim_ende_des_interpreters_sind_die_signale_nach_einem_abbruch_ignoriert(
        monkeypatch, tmp_path, behandler_zurueck):
    """Python setzt beim Ende jeden eigenen Behandler auf SIG_DFL zurück, nur SIG_IGN bleibt. Darum tritt beim Ende
    SIG_IGN an die Stelle von ``_spaet``; ein eigener Behandler des Aufrufers bleibt."""
    def eigen(_s, _f):
        pass
    signal.signal(signal.SIGINT, eigen)
    signal.signal(signal.SIGTERM, signal.SIG_DFL)
    signal.signal(signal.SIGHUP, signal.SIG_DFL)

    def tun():
        os.kill(os.getpid(), signal.SIGTERM)
        time.sleep(0.05)
        return 0
    _behandler(monkeypatch, tmp_path, tun)
    assert B.main([]) == 130
    assert B._ENDE_IGNORIERT, "der Schritt beim Ende des Interpreters ist nicht angemeldet"
    B._am_ende_ignorieren()
    assert signal.getsignal(signal.SIGTERM) == signal.SIG_IGN
    assert signal.getsignal(signal.SIGHUP) == signal.SIG_IGN
    assert signal.getsignal(signal.SIGINT) is eigen
