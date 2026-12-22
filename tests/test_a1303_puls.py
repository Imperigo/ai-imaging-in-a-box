"""A1303 — Der Abholer-Puls sagt die Wahrheit, auch im ersten langen Lauf.

Drei Mängel am Stand davor, hier je zuerst rot belegt:

1. Der Puls entstand erst am Ende eines Durchgangs. Im ersten langen Lauf hiess es darum
   «nie gesehen», während der Abholer rechnete.
2. Ein Auftrag auf ``running`` hiess «arbeitet», auch wenn der Abholer längst tot war.
3. Die Frist kannte den Takt nicht, mit dem der Abholer wirklich nachsieht.

Der Abholer ist hier der echte Prozess (``tools/abholen.py``), der Server der echte Server.
Ersetzt ist Blender: durch ein Programm, das sich meldet und dann stehen bleibt.
Nachgestellt ist auch die Grafikkarte (A1489, :func:`_umgebung`): Ob auf diesem Rechner gerade
ein Render läuft, ändert das Ergebnis nicht, und die Probe entlädt hier kein Sprachmodell.
"""
from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

import pytest

from aiimaging import abholer, bruecke, knotenweg, render

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_abholer import _auftrag, _erfolg, _nie_aufgerufen  # noqa: E402

WURZEL = Path(__file__).resolve().parents[1]
UHR = 1_790_000_000.0
FRIST = knotenweg.PULS_FRIST_S
FELDER_BISHER = {"zustand", "zuletzt", "alter_s", "frist_s", "letzter_durchgang", "grund"}

nur_posix = pytest.mark.skipif(os.name != "posix", reason="Signale und Ersatz-Blender sind POSIX")


def _puls(ablage) -> dict:
    return json.loads((ablage / abholer.DATEI_PULS).read_text(encoding="utf-8"))


def _warte(bedingung, was: str, frist_s: float = 60.0):
    ende = time.monotonic() + frist_s
    while time.monotonic() < ende:
        if (wert := bedingung()):
            return wert
        time.sleep(0.05)
    raise AssertionError(f"nicht eingetreten: {was}")


@pytest.fixture
def ablage(tmp_path):
    ordner = tmp_path / "ablage"
    ordner.mkdir()
    return ordner


def _karte(ordner: Path, frei_mib: int) -> Path:
    """Ein Ordner mit einem ``nvidia-smi``, das eine Karte mit ``frei_mib`` freiem Speicher meldet."""
    ordner.mkdir(exist_ok=True)
    programm = ordner / "nvidia-smi"
    programm.write_text(f'''#!/bin/sh
case "$*" in
    *memory.free*) echo {frei_mib} ;;
    *memory.total*) echo 100000 ;;
    *memory.used*) echo "0, {100_000 - frei_mib}" ;;
    *utilization.gpu*) echo 0 ;;
esac
''', encoding="utf-8")
    programm.chmod(0o755)
    return ordner


def _umgebung(tmp_path: Path, frei_mib: int = 99_000) -> dict:
    """Die Umgebung für den echten Abholer und den echten Server, mit nachgestellter Karte.

    Der Abholer gibt vor jedem Auftrag die Karte frei und entlädt dafür, was Ollama hält. An der
    Adresse hier hört niemand, damit die Probe keinem anderen Programm sein Modell nimmt."""
    karte = _karte(tmp_path / f"karte-{frei_mib}", frei_mib)
    return {**os.environ, "PYTHONPATH": str(WURZEL / "src"), "AIIMAGING_OLLAMA": "http://127.0.0.1:9",
            "PATH": os.pathsep.join([str(karte), os.environ.get("PATH", os.defpath)])}


def _ersatz_blender(tmp_path: Path) -> tuple[Path, Path]:
    gerufen = tmp_path / "blender-gerufen"
    blender = tmp_path / "ersatz-blender"
    blender.write_text(f'#!/bin/sh\n: > "{gerufen}"\nexec sleep 600\n', encoding="utf-8")
    blender.chmod(0o755)
    return blender, gerufen


@contextlib.contextmanager
def _angehaltener_abholer(ablage: Path, tmp_path: Path):
    """Der echte Abholer, festgehalten in der Rechenstufe seines ersten Auftrags."""
    blender, gerufen = _ersatz_blender(tmp_path)
    ausgabe = tmp_path / "abholer.log"
    with ausgabe.open("wb") as f:
        prozess = subprocess.Popen(
            [sys.executable, str(WURZEL / "tools" / "abholen.py"), "--store", str(ablage),
             "--out-wurzel", str(tmp_path / "bilder"), "--fremde-freigabe"],
            env={**_umgebung(tmp_path), "AIIMAGING_BLENDER": str(blender)},
            stdout=f, stderr=subprocess.STDOUT, start_new_session=True)
    try:
        def angehalten():
            assert prozess.poll() is None, ausgabe.read_text(encoding="utf-8")[-2000:]
            return gerufen.exists()
        _warte(angehalten, "der Abholer erreicht die Rechenstufe")
        yield prozess
    finally:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(prozess.pid, signal.SIGKILL)
        prozess.wait(20)


class _Server:
    def __init__(self, ablage: Path, heim: Path):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        heim.mkdir(exist_ok=True)
        self.prozess = subprocess.Popen(
            [sys.executable, str(WURZEL / "oberflaeche" / "server.py"), "--anschluss",
             str(self.port), "--auftragsablage", str(ablage)],
            env={**_umgebung(heim), "HOME": str(heim)},
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def abholer(self) -> dict:
        oeffner = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        for _ in range(300):
            assert self.prozess.poll() is None, "der Server ist beendet"
            try:
                with oeffner.open(f"http://127.0.0.1:{self.port}/bruecke/health", timeout=30) as a:
                    return json.loads(a.read())["abholer"]
            except OSError:
                time.sleep(0.1)
        raise AssertionError("der Server antwortet nicht")

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.prozess.terminate()
        self.prozess.wait(20)


def _altere(ablage: Path, sekunden: float) -> None:
    """Lässt die Zeit vergehen, ohne sie abzuwarten: Der letzte Puls wird älter."""
    puls = _puls(ablage)
    puls["zuletzt_epoch_s"] -= sekunden
    (ablage / abholer.DATEI_PULS).write_text(json.dumps(puls), encoding="utf-8")


# --- Satz 1 und 2: der echte Abholer --------------------------------------------------

@nur_posix
def test_im_ersten_langen_lauf_heisst_es_arbeitet(ablage, tmp_path):
    _auftrag(ablage)
    with _angehaltener_abholer(ablage, tmp_path):
        zustand = knotenweg.abholer_zustand(ablage)
        assert zustand["zustand"] == "arbeitet"
        assert zustand["alter_s"] < zustand["frist_s"]
        assert "letzter_durchgang" not in zustand, "es gab noch keinen beendeten Durchgang"


@nur_posix
@pytest.mark.parametrize("nr", [signal.SIGKILL, signal.SIGTERM, signal.SIGINT])
def test_ein_mitten_im_auftrag_beendeter_abholer_steht(ablage, tmp_path, nr):
    auftrag = _auftrag(ablage)
    with _angehaltener_abholer(ablage, tmp_path) as prozess:
        os.kill(prozess.pid, nr)
        prozess.wait(30)
        zettel = json.loads((auftrag / bruecke.DATEI_LAUFZETTEL).read_text(encoding="utf-8"))
        assert zettel["status"] == bruecke.STATUS_RUNNING, "die Lage dieser Probe"
        danach = knotenweg.abholer_zustand(ablage, _uhr=lambda: time.time() + FRIST + 1)
    assert danach["zustand"] == "steht"
    assert "mitten in einem Auftrag verstummt" in danach["grund"]
    assert danach["grund"].count(".") == 1 and danach["grund"].endswith("."), "ein Satz"


@nur_posix
@pytest.mark.parametrize("frei_mib", [500, 99_000, None], ids=["voll", "frei", "fehlt"])
def test_wie_voll_die_karte_dieses_rechners_ist_spielt_keine_rolle(ablage, tmp_path, monkeypatch, frei_mib):
    """A1489: Bei voller Karte erreichte der Abholer hier die Rechenstufe nie."""
    if frei_mib is None:
        rechner = tmp_path / "rechner"
        rechner.mkdir()
        (rechner / "sleep").symlink_to(shutil.which("sleep"))    # mehr braucht der Ersatz für Blender nicht
        monkeypatch.setenv("PATH", str(rechner))
    else:
        monkeypatch.setenv("PATH", str(_karte(tmp_path / "rechner", frei_mib)), prepend=os.pathsep)
    _auftrag(ablage)
    with _angehaltener_abholer(ablage, tmp_path):
        assert knotenweg.abholer_zustand(ablage)["zustand"] == "arbeitet"


@nur_posix
@pytest.mark.parametrize("lage", ["knapp", "voll"])
def test_bei_voller_karte_rechnet_der_abholer_nicht_und_sagt_warum(ablage, tmp_path, lage):
    """Was die nachgestellte freie Karte oben verdecken würde: Voll heisst nicht «bereit»."""
    auftrag = _auftrag(ablage)
    modell = abholer.gerechnetes_backbone(bruecke.lies_auftrag(auftrag, fremde_freigabe_gilt=True)["szene"])
    frei = render.bildeingang_bedarf(modell)["verlangt_frei_mib"] - 1 if lage == "knapp" else 500
    blender, gerufen = _ersatz_blender(tmp_path)
    subprocess.run([sys.executable, str(WURZEL / "tools" / "abholen.py"), "--store", str(ablage),
                    "--out-wurzel", str(tmp_path / "bilder"), "--fremde-freigabe"],
                   env={**_umgebung(tmp_path, frei), "AIIMAGING_BLENDER": str(blender)},
                   check=True, capture_output=True, timeout=120)
    zettel = json.loads((auftrag / bruecke.DATEI_LAUFZETTEL).read_text(encoding="utf-8"))
    assert not gerufen.exists() and str(frei) in zettel["message"]
    # Zu wenig für diesen Lauf heisst abgewiesen, fast nichts frei heisst warten.
    assert (zettel["status"], knotenweg.abholer_zustand(ablage)["zustand"]) == (
        (bruecke.STATUS_ERROR, "laeuft_leer") if lage == "knapp" else (bruecke.STATUS_QUEUED, "wartet"))


# --- Der Herzschlag -------------------------------------------------------------------

def test_der_puls_schlaegt_waehrend_eines_auftrags_weiter(ablage, monkeypatch):
    monkeypatch.setattr(abholer, "HERZSCHLAG_S", 0.02)
    gesehen = []

    def verarbeite(*a, **k):
        erster = _puls(ablage)["zuletzt_epoch_s"]
        _warte(lambda: _puls(ablage)["zuletzt_epoch_s"] > erster, "ein zweiter Schlag", 10)
        gesehen.append(knotenweg.abholer_zustand(ablage)["zustand"])
        return _erfolg()(*a, **k)

    _auftrag(ablage)
    bericht = abholer.durchgang(ablage, verarbeite=verarbeite, fremde_freigabe_gilt=True)
    assert bericht["verarbeitet"] == 1 and gesehen == ["arbeitet"]


def test_der_herzschlag_endet_mit_dem_durchgang(ablage, monkeypatch):
    monkeypatch.setattr(abholer, "HERZSCHLAG_S", 0.01)
    vorher = threading.active_count()
    abholer.durchgang(ablage, verarbeite=_nie_aufgerufen)
    assert threading.active_count() == vorher
    puls = _puls(ablage)
    time.sleep(0.1)
    assert _puls(ablage) == puls and puls["laeuft"] is False


def test_auch_ein_abgebrochener_durchgang_laesst_keinen_herzschlag_zurueck(ablage, monkeypatch):
    monkeypatch.setattr(abholer, "HERZSCHLAG_S", 0.01)

    def bricht_ab(*_a, **_k):
        raise KeyboardInterrupt

    _auftrag(ablage)
    vorher = threading.active_count()
    with pytest.raises(KeyboardInterrupt):
        abholer.durchgang(ablage, verarbeite=bricht_ab, fremde_freigabe_gilt=True)
    assert threading.active_count() == vorher
    assert _puls(ablage)["laeuft"] is True, "der Durchgang wurde nie beendet"


def test_waehrend_eines_durchgangs_bleiben_die_zahlen_des_letzten(ablage):
    _auftrag(ablage, token=None)
    abholer.durchgang(ablage, verarbeite=_nie_aufgerufen, _uhr=lambda: UHR)
    waehrend = []

    def verarbeite(*a, **k):
        waehrend.append(knotenweg.abholer_zustand(ablage, _uhr=lambda: UHR + 60))
        return _erfolg()(*a, **k)

    _auftrag(ablage, "vis-1787123099-0a0b0c")
    abholer.durchgang(ablage, verarbeite=verarbeite, fremde_freigabe_gilt=True,
                      _uhr=lambda: UHR + 60)
    assert waehrend[0]["zustand"] == "arbeitet"
    assert waehrend[0]["letzter_durchgang"] == {
        "gesehen": 1, "verarbeitet": 0, "liegengelassen": 1, "fehler": 0, "waisen": 0}


# --- Satz 3: der Takt -----------------------------------------------------------------

def _im_takt(ablage, zeiten):
    for t in zeiten:
        abholer.durchgang(ablage, verarbeite=_nie_aufgerufen, _uhr=lambda t=t: t)


def _nach(ablage, sekunden):
    return knotenweg.abholer_zustand(ablage, _uhr=lambda: sekunden)


def test_bei_takt_60_steht_ein_puenktlicher_abholer_nicht_nach_120_s(ablage):
    _im_takt(ablage, [UHR, UHR + 60, UHR + 120])
    zustand = _nach(ablage, UHR + 120 + 121)
    assert zustand["takt_s"] == 60.0 and zustand["frist_s"] == 240.0
    assert zustand["zustand"] == "laeuft_leer"
    assert _nach(ablage, UHR + 120 + 241)["zustand"] == "steht"


def test_ein_kurzer_takt_verkuerzt_die_frist_nicht(ablage):
    _im_takt(ablage, [UHR, UHR + 10, UHR + 20])
    zustand = _nach(ablage, UHR + 20)
    assert zustand["takt_s"] == 10.0 and zustand["frist_s"] == FRIST


def test_vor_dem_zweiten_durchgang_ist_der_takt_unbekannt(ablage):
    _im_takt(ablage, [UHR])
    zustand = _nach(ablage, UHR)
    assert zustand["takt_s"] is None and zustand["frist_s"] == FRIST


def test_eine_lange_pause_gilt_nicht_als_takt(ablage):
    """Eine Nacht ausgeschaltet heisst nicht, dass er nur einmal je Nacht nachsieht."""
    nacht = UHR + 60 + 8 * 3600
    _im_takt(ablage, [UHR, UHR + 60, nacht])
    assert _nach(ablage, nacht)["takt_s"] == 60.0


def test_eine_lange_pause_nach_dem_allerersten_durchgang_gilt_nicht_als_takt(ablage):
    _im_takt(ablage, [UHR, UHR + 8 * 3600])
    zustand = _nach(ablage, UHR + 8 * 3600 + FRIST + 1)
    assert zustand["takt_s"] is None and zustand["zustand"] == "steht"


def test_ein_langer_takt_wird_mit_dem_zweiten_abstand_geglaubt(ablage):
    _im_takt(ablage, [UHR, UHR + 1800, UHR + 3600])
    zustand = _nach(ablage, UHR + 3600 + 1801)
    assert zustand["takt_s"] == 1800.0 and zustand["zustand"] == "laeuft_leer"


def test_ein_langer_lauf_verlaengert_den_takt_nicht(ablage):
    """Der Takt ist die Pause zwischen zwei Durchgängen, nicht ihre Dauer."""
    _auftrag(ablage)
    uhr = [UHR]

    def zwanzig_minuten(*a, **k):
        uhr[0] += 1200
        return _erfolg()(*a, **k)

    abholer.durchgang(ablage, verarbeite=_nie_aufgerufen, _uhr=lambda: uhr[0])
    for _ in range(2):
        uhr[0] += 60
        abholer.durchgang(ablage, verarbeite=zwanzig_minuten, fremde_freigabe_gilt=True,
                          _uhr=lambda: uhr[0])
    assert uhr[0] == UHR + 1320, "der Auftrag ist gelaufen"
    assert _nach(ablage, uhr[0])["takt_s"] == 60.0


def test_mitten_im_auftrag_gilt_die_kurze_frist(ablage):
    """Im Durchgang schlägt der Puls von selbst; auf den Takt wartet dort niemand."""
    _im_takt(ablage, [UHR, UHR + 1800, UHR + 3600])
    _auftrag(ablage)

    def bricht_ab(*_a, **_k):
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        abholer.durchgang(ablage, verarbeite=bricht_ab, fremde_freigabe_gilt=True,
                          _uhr=lambda: UHR + 5400)
    zustand = _nach(ablage, UHR + 5400 + FRIST + 1)
    assert zustand["zustand"] == "steht" and zustand["frist_s"] == FRIST
    assert zustand["takt_s"] == 1800.0


# --- Nach dem Absturz -----------------------------------------------------------------

def test_ein_neu_gestarteter_abholer_rechnet_nicht_am_liegengebliebenen_auftrag(ablage):
    """``visbox`` startet nach einem Absturz neu; der alte Auftrag bleibt auf ``running``."""
    _auftrag(ablage, status=bruecke.STATUS_RUNNING)
    abholer.durchgang(ablage, verarbeite=_nie_aufgerufen, _uhr=lambda: UHR)
    zustand = _nach(ablage, UHR + 5)
    assert zustand["zustand"] == "laeuft_leer"
    assert "niemand rechnet" in zustand["grund"]


def test_ein_zweiter_abholer_nimmt_dem_ersten_den_auftrag_nicht_ab(ablage):
    """Von Hand gestartet, während der Dienst rechnet: Der Auftrag bleibt «arbeitet»."""
    staende = []

    def verarbeite(*a, **k):
        abholer.durchgang(ablage, verarbeite=_nie_aufgerufen, _uhr=lambda: UHR + 10)
        staende.append(_nach(ablage, UHR + 11)["zustand"])
        return _erfolg()(*a, **k)

    _auftrag(ablage)
    abholer.durchgang(ablage, verarbeite=verarbeite, fremde_freigabe_gilt=True,
                      _uhr=lambda: UHR)
    assert staende == ["arbeitet"]


@pytest.mark.parametrize("rechnend", [-3, float("nan"), "1", None, True])
def test_eine_unsinnige_zahl_erfindet_keinen_auftrag(ablage, rechnend):
    abholer.durchgang(ablage, verarbeite=_nie_aufgerufen, _uhr=lambda: UHR)
    (ablage / abholer.DATEI_PULS).write_text(
        json.dumps({**_puls(ablage), "rechnend": rechnend}), encoding="utf-8")
    assert _nach(ablage, UHR)["zustand"] == "laeuft_leer"
    _auftrag(ablage, status=bruecke.STATUS_RUNNING)
    assert _nach(ablage, UHR)["zustand"] == "arbeitet"


def test_ein_verstummter_durchgang_ohne_auftrag_sagt_durchgang(ablage):
    abholer.durchgang(ablage, verarbeite=_nie_aufgerufen, _uhr=lambda: UHR)
    (ablage / abholer.DATEI_PULS).write_text(
        json.dumps({**_puls(ablage), "laeuft": True}), encoding="utf-8")
    zustand = _nach(ablage, UHR + FRIST + 1)
    assert zustand["zustand"] == "steht" and "mitten in einem Durchgang" in zustand["grund"]


def test_nach_einem_absturz_bleibt_der_bekannte_takt(ablage):
    _im_takt(ablage, [UHR, UHR + 60])
    (ablage / abholer.DATEI_PULS).write_text(
        json.dumps({**_puls(ablage), "laeuft": True}), encoding="utf-8")
    _im_takt(ablage, [UHR + 80])
    assert _nach(ablage, UHR + 80)["takt_s"] == 60.0


def test_eine_zurueckgestellte_uhr_aendert_den_takt_nicht(ablage):
    _im_takt(ablage, [UHR, UHR + 60, UHR - 3600])
    assert _nach(ablage, UHR)["takt_s"] == 60.0


def test_nach_absturz_und_neustart_rechnet_niemand(ablage):
    """Der letzte Schlag des Abgestürzten ist zu alt, um für einen zweiten zu gelten."""
    _auftrag(ablage, status=bruecke.STATUS_RUNNING)
    abholer.durchgang(ablage, verarbeite=_nie_aufgerufen, _uhr=lambda: UHR)
    (ablage / abholer.DATEI_PULS).write_text(
        json.dumps({**_puls(ablage), "laeuft": True}), encoding="utf-8")
    assert _nach(ablage, UHR + 59)["zustand"] == "arbeitet"
    _im_takt(ablage, [UHR + 60])
    assert _nach(ablage, UHR + 61)["zustand"] == "laeuft_leer"


def test_steht_ohne_auftrag_behauptet_keinen_auftrag(ablage):
    abholer.durchgang(ablage, verarbeite=_nie_aufgerufen, _uhr=lambda: UHR)
    zustand = _nach(ablage, UHR + FRIST + 1)
    assert zustand["zustand"] == "steht" and "Auftrag" not in zustand["grund"]


# --- Satz 4: der echte Server ---------------------------------------------------------

@nur_posix
def test_der_echte_server_kennt_die_drei_lagen(ablage, tmp_path):
    with _Server(ablage, tmp_path / "heim") as server:
        assert server.abholer()["zustand"] == "nie_gesehen"
        auftrag = _auftrag(ablage)
        with _angehaltener_abholer(ablage, tmp_path) as prozess:
            assert server.abholer()["zustand"] == "arbeitet"
            prozess.kill()
            prozess.wait(20)
            _altere(ablage, FRIST + 1)
            abgestuerzt = server.abholer()
            assert abgestuerzt["zustand"] == "steht"
            assert "mitten in einem Auftrag verstummt" in abgestuerzt["grund"]
            assert str(tmp_path) not in json.dumps(abgestuerzt)
        zettel = auftrag / bruecke.DATEI_LAUFZETTEL
        zettel.write_text(json.dumps({**json.loads(zettel.read_text(encoding="utf-8")),
                                      "status": bruecke.STATUS_CANCELLED}), encoding="utf-8")
        subprocess.run([sys.executable, str(WURZEL / "tools" / "abholen.py"), "--store",
                        str(ablage), "--out-wurzel", str(tmp_path / "bilder")],
                       env=_umgebung(tmp_path),
                       check=True, capture_output=True, timeout=120)
        leer = server.abholer()
        assert leer["zustand"] == "laeuft_leer"
        assert set(leer) == FELDER_BISHER | {"takt_s"}


# --- Satz 5 und 6: was bleibt ---------------------------------------------------------

def test_die_fuenf_zustandswoerter_bleiben():
    assert knotenweg.ABHOLER_ZUSTAENDE == ("nie_gesehen", "arbeitet", "wartet",
                                           "laeuft_leer", "steht")


@pytest.mark.parametrize("fehler", [OSError(28, "No space left on device"),
                                    PermissionError(13, "Permission denied")])
def test_ein_puls_der_sich_nicht_schreiben_laesst_wirft_nichts_um(ablage, monkeypatch, fehler):
    monkeypatch.setattr(abholer, "HERZSCHLAG_S", 0.01)
    echt = Path.write_text

    def voll(self, *a, **k):
        if abholer.DATEI_PULS in self.name:
            raise type(fehler)(fehler.errno, fehler.strerror, str(self))
        return echt(self, *a, **k)

    monkeypatch.setattr(Path, "write_text", voll)
    _auftrag(ablage)
    bericht = abholer.durchgang(ablage, verarbeite=_erfolg(), fremde_freigabe_gilt=True)
    assert bericht["verarbeitet"] == 1
    assert bericht["puls"].startswith("nicht geschrieben")
    assert str(ablage) not in bericht["puls"]


def test_scheitert_das_ersetzen_bleibt_kein_rest_liegen(ablage, monkeypatch):
    def geht_nicht(self, ziel):
        raise PermissionError(13, "Permission denied", str(self), None, str(ziel))

    monkeypatch.setattr(Path, "replace", geht_nicht)
    bericht = abholer.durchgang(ablage, verarbeite=_nie_aufgerufen)
    assert bericht["puls"] == "nicht geschrieben: PermissionError: Permission denied"
    assert list(ablage.iterdir()) == []


def test_eine_unlesbar_gewordene_ablage_wirft_den_puls_nicht_um(ablage, monkeypatch):
    bericht = abholer.durchgang(ablage, verarbeite=_nie_aufgerufen)

    def gesperrt(self, **_k):
        raise PermissionError(13, "Permission denied", str(self))

    monkeypatch.setattr(Path, "is_dir", gesperrt)
    assert abholer.schreibe_puls(ablage, bericht) == "nicht geschrieben: Ablageort fehlt"


def test_zwei_abholer_schreiben_nicht_in_dieselbe_zwischendatei(ablage, monkeypatch):
    namen = set()
    echt = Path.replace
    monkeypatch.setattr(Path, "replace",
                        lambda self, ziel: (namen.add(self.name), echt(self, ziel))[1])
    abholer.durchgang(ablage, verarbeite=_nie_aufgerufen)
    assert namen == {f"{abholer.DATEI_PULS}.{os.getpid()}.schreibt"}


def test_verschwindet_die_ablage_unterwegs_entsteht_sie_nicht_neu(tmp_path):
    fehlt = tmp_path / "gibt-es-nicht"
    bericht = abholer.durchgang(fehlt, verarbeite=_nie_aufgerufen)
    assert bericht["puls"].startswith("nicht geschrieben") and not fehlt.exists()


@pytest.mark.parametrize("inhalt", [
    "", "{", "[]", "null", '"text"', "{}", '{"zuletzt_epoch_s": NaN}',
    '{"zuletzt_epoch_s": Infinity}', '{"zuletzt_epoch_s": true}', '{"zuletzt_epoch_s": 1e999}',
    '{"zuletzt_epoch_s": "gestern"}'])
def test_eine_kaputte_pulsdatei_stoert_weder_leser_noch_schreiber(ablage, inhalt):
    (ablage / abholer.DATEI_PULS).write_text(inhalt, encoding="utf-8")
    zustand = _nach(ablage, UHR)
    assert zustand["zustand"] == "nie_gesehen"
    json.dumps(zustand, allow_nan=False)
    assert abholer.durchgang(ablage, verarbeite=_nie_aufgerufen,
                             _uhr=lambda: UHR)["puls"] == "geschrieben"
    assert _nach(ablage, UHR)["zustand"] == "laeuft_leer"


@pytest.mark.parametrize("takt", [float("nan"), float("inf"), -5, "60", True, None, [60], 1e300])
def test_ein_unsinniger_takt_in_der_datei_bestimmt_keine_frist(ablage, takt):
    abholer.durchgang(ablage, verarbeite=_nie_aufgerufen, _uhr=lambda: UHR)
    (ablage / abholer.DATEI_PULS).write_text(
        json.dumps({**_puls(ablage), "takt_s": takt, "abstand_s": takt}), encoding="utf-8")
    zustand = _nach(ablage, UHR + FRIST + 1)
    assert zustand["takt_s"] is None and zustand["zustand"] == "steht"
    json.dumps(zustand, allow_nan=False)
    _im_takt(ablage, [UHR + 60])
    assert _nach(ablage, UHR + 60)["takt_s"] == 60.0


def test_die_pulsdatei_traegt_keinen_pfad_und_keinen_auftragsinhalt(ablage, monkeypatch):
    monkeypatch.setattr(abholer, "HERZSCHLAG_S", 0.01)
    auftrag = _auftrag(ablage)
    staende = []

    def verarbeite(*a, **k):
        staende.append((ablage / abholer.DATEI_PULS).read_text(encoding="utf-8"))
        return _erfolg()(*a, **k)

    abholer.durchgang(ablage, verarbeite=verarbeite, fremde_freigabe_gilt=True)
    staende.append((ablage / abholer.DATEI_PULS).read_text(encoding="utf-8"))
    assert len(staende) == 2
    for text in staende:
        assert auftrag.name not in text and "/" not in text.replace("aiimaging.abholer-puls/v1", "")
        for name, wert in json.loads(text).items():
            assert name in ("schema", "zuletzt") or wert is None or isinstance(wert, (int, float))
        assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", json.loads(text)["zuletzt"])
    assert [p.name for p in ablage.iterdir() if p.is_file()] == [abholer.DATEI_PULS]
