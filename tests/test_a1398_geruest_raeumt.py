"""A1398 «Browser räumt sauber auf»: Das Gerüst löscht sein Profil erst, wenn der Browser wirklich weg ist.

Der Befund (GitHub-Lauf an int-0378, 22.12.2026): «Directory not empty: Default». ``beende()`` wartete nur auf
den Hauptprozess, seine Helfer schrieben weiter. Gefahren wird das echte Gerüst aus A0851 mit einem kleinen
Programm an Stelle des Browsers, dessen Helfer sich so schlecht benimmt, wie es die Probe braucht.
"""
from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest
import test_a0851_klick_zum_bild as a0851

pytestmark = pytest.mark.skipif(os.name != "posix", reason="Prozessgruppen gibt es nur unter Linux und macOS")

ATTRAPPE = """#!{python}
import os, signal, sys, time
from pathlib import Path
profil = Path(next(a for a in sys.argv if a.startswith("--user-data-dir=")).split("=", 1)[1])
haupt = os.getpid()
if os.fork() == 0:
    if {taub}:
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
    if {sitzung}:
        os.setsid()
    if {fremder_name}:
        os.execve("/bin/sh", ["sh", "-c", 'echo $$ > "$M"; n=0; while [ $n -lt 20000 ]; do n=$((n+1)); mkdir -p "$P/Default"; '
                              ': > "$P/Default/$((n%50))"; sleep 0.002; done 2>/dev/null'],
                  {{"P": str(profil), "M": {merk!r}, "PATH": "/usr/bin:/bin"}})
    Path({merk!r}).write_text(str(os.getpid()))
    n, nach, ende = 0, 0, time.monotonic() + 60      # begrenzt: Ein kaputtes Gerüst füllt so nicht die Platte
    while time.monotonic() < ende and ({ewig} or os.getppid() == haupt or nach < 2000):
        n, nach = n + 1, nach + (os.getppid() != haupt)
        try:
            (profil / "Default").mkdir(parents=True, exist_ok=True)
            (profil / "Default" / str(n % 50)).write_text("x")
        except OSError:
            pass
        time.sleep(0.0005)
    os._exit(0)
while not (Path({merk!r}).exists() and Path({merk!r}).read_text().strip()):
    time.sleep(0.01)
{haupt}
(profil / "DevToolsActivePort").write_text("1\\n/x\\n")
time.sleep(60)
"""


def _lebt(pid: int) -> bool:
    r = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True)
    return bool(r.stdout.strip()) and not r.stdout.strip().startswith("Z")


@pytest.fixture
def attrappe(tmp_path):
    merk = tmp_path / "helfer"

    def baue(*, taub=True, sitzung=False, ewig=True, fremder_name=False, haupt="") -> str:
        p = tmp_path / "browser"
        p.write_text(ATTRAPPE.format(python=sys.executable, merk=str(merk), taub=taub, sitzung=sitzung, ewig=ewig,
                                     fremder_name=fremder_name, haupt=haupt))
        p.chmod(0o755)
        return str(p)
    baue.helfer = lambda: int(merk.read_text())
    yield baue
    if merk.exists() and _lebt(baue.helfer()):
        os.kill(baue.helfer(), signal.SIGKILL)


def _nichts_uebrig(b, helfer: int) -> None:
    assert not _lebt(helfer), "der Helfer lebt noch"
    assert not _lebt(b.prozess.pid)
    assert not Path(b.profil.name).exists(), "das Profil liegt noch"


@pytest.mark.parametrize("art", [{"ewig": False}, {}, {"sitzung": True}, {"fremder_name": True}],
                         ids=["schreibt noch kurz", "endet nie", "eigene Sitzung", "anderer Name"])
def test_ein_helfer_der_weiterschreibt_ist_vor_dem_loeschen_weg(attrappe, art):
    b = a0851._Chromium(attrappe(**art))
    b.beende()
    _nichts_uebrig(b, attrappe.helfer())


def test_ist_der_hauptprozess_schon_abgestuerzt_kommen_die_helfer_auch_weg(attrappe):
    b = a0851._Chromium(attrappe())
    b.prozess.kill()
    b.prozess.wait()
    b.beende()
    _nichts_uebrig(b, attrappe.helfer())


def test_ein_browser_der_die_bitte_ueberhoert_wird_beendet(attrappe, monkeypatch):
    monkeypatch.setattr(a0851, "BITTE_S", 0.3)
    b = a0851._Chromium(attrappe(haupt="signal.signal(signal.SIGTERM, signal.SIG_IGN)"))
    b.beende()
    _nichts_uebrig(b, attrappe.helfer())


def test_zweimal_beenden_schadet_nicht_und_spricht_die_gruppe_nicht_noch_einmal_an(attrappe, monkeypatch):
    b = a0851._Chromium(attrappe())
    b.beende()
    _nichts_uebrig(b, attrappe.helfer())
    assert b.waechter.poll() is not None, "auch der Wächter ist weg"
    monkeypatch.setattr(b, "_eigene", lambda: pytest.fail("die Nummer kann schon jemand anderem gehören"))
    b.beende()


def test_auch_ohne_proc_findet_das_geruest_seine_prozesse(attrappe, tmp_path):
    """macOS hat kein ``/proc``; dort antwortet ``ps``."""
    b = a0851._Chromium(attrappe())
    try:
        ueber_ps = {p[0]: p for p in a0851._prozesse(tmp_path / "gibt es nicht")}
        for pid in (b.prozess.pid, attrappe.helfer()):
            assert ueber_ps[pid][1] == b.prozess.pid and b.profil.name in ueber_ps[pid][3]
        assert ueber_ps[os.getpid()][1] == os.getpgrp()
    finally:
        b.beende()


def test_endet_der_browser_beim_start_bleibt_sein_grund_sichtbar_und_nichts_uebrig(attrappe):
    programm = attrappe(haupt="print('grund-xyz', file=sys.stderr, flush=True); os._exit(3)")
    with pytest.raises(RuntimeError, match="grund-xyz"):
        a0851._Chromium(programm)
    assert not _lebt(attrappe.helfer())


def test_ein_prozess_der_bleibt_ist_ein_fehler_und_wird_nicht_verschluckt(attrappe, monkeypatch):
    b = a0851._Chromium(attrappe())
    monkeypatch.setattr(a0851, "RAEUMFRIST_S", 0.3)
    with monkeypatch.context() as m:
        m.setattr(a0851.os, "kill", lambda *_a: None)      # als liesse er sich nicht beenden
        with pytest.raises(RuntimeError, match="lebt noch"):
            b.beende()
    assert Path(b.profil.name).exists(), "unter einem lebenden Prozess wird nichts gelöscht"
    b.beende()
    _nichts_uebrig(b, attrappe.helfer())


def test_ein_fehler_beim_loeschen_wird_nicht_verschluckt(attrappe, monkeypatch):
    b = a0851._Chromium(attrappe())
    with monkeypatch.context() as m:
        m.setattr(b.profil, "cleanup", lambda: (_ for _ in ()).throw(OSError("geht nicht")))
        with pytest.raises(OSError, match="geht nicht"):
            b.beende()
    b.profil.cleanup()


def test_ein_fremder_browser_und_der_prueflauf_bleiben_unberuehrt(attrappe, tmp_path):
    fremd = [subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)",
                               f"--user-data-dir={tmp_path}/fremd"], start_new_session=neu) for neu in (True, False)]
    zweiter = a0851._Chromium(attrappe())
    try:
        b = a0851._Chromium(zweiter.prozess.args[0])
        assert os.getpgid(b.prozess.pid) == b.prozess.pid != os.getpgrp(), "der Browser braucht eine eigene Gruppe"
        b.beende()
        assert [p.poll() for p in fremd] == [None, None] and zweiter.prozess.poll() is None
    finally:
        zweiter.beende()
        for p in fremd:
            p.kill()
            p.wait()


LAUF = """
import sys, time
sys.path[:0] = sys.argv[2:]
import test_a0851_klick_zum_bild as a0851
b = a0851._Chromium(sys.argv[1])
print(b.prozess.pid, flush=True)
time.sleep(120)
"""


@pytest.mark.parametrize("nur_er", [False, True], ids=["ganze Gruppe", "nur der Lauf"])
@pytest.mark.parametrize("sig", [signal.SIGTERM, signal.SIGKILL], ids=["TERM", "KILL"])
def test_wird_der_prueflauf_abgebrochen_bleibt_kein_browser_uebrig(attrappe, sig, nur_er):
    """Mit eigener Gruppe träfe den Browser ein Abbruch des Laufs nicht mehr; dafür gibt es den Wächter."""
    wurzel = Path(a0851.__file__).resolve().parents[1]
    p = subprocess.Popen([sys.executable, "-c", LAUF, attrappe(), str(wurzel / "src"), str(wurzel / "tests")],
                         stdout=subprocess.PIPE, text=True, start_new_session=True)
    browser = int(p.stdout.readline())
    os.kill(p.pid, sig) if nur_er else os.killpg(p.pid, sig)
    p.wait()
    p.stdout.close()
    ende = time.monotonic() + 10
    while time.monotonic() < ende and (_lebt(browser) or _lebt(attrappe.helfer())):
        time.sleep(0.05)
    assert not _lebt(browser) and not _lebt(attrappe.helfer())


def test_der_echte_browser_ist_nach_dem_beenden_ganz_weg():
    programm = a0851._chromium()
    if programm is None:
        pytest.skip("Kein Chromium auf diesem Rechner (CHROMIUM setzen)")
    b = a0851._Chromium(programm)
    tab, _ = b.neuer_tab()
    tab.gehe("data:text/html,<h1>x</h1>")
    assert len(b._eigene()) > 1, "zu einem Browser gehören mehrere Prozesse"
    b.beende()
    assert b._eigene() == [] and not Path(b.profil.name).exists()
