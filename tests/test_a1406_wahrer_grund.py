"""A1406 «Laden sagt den wahren Grund»: Fehlt der Umwandler, reicht der Speicher nicht oder kennt der
Leser die Fassung nicht, steht genau das da und nicht der Rat, die Datei neu auszugeben. Wurde das
Laden abgebrochen, sagt es die Mappe beim Öffnen und bietet es noch einmal an.

Gefahren gegen den echten ``server.py``, die Seite in Chromium ohne Kopf. Der Umwandler ist ein eigener
Prozess mit dem echten Runner, dem nur ifcopenshell fehlt (``test_a1383``); die mit «echt» im Namen
brauchen die IFC-Umgebung. Synthetische Dateien (Regel 3), kein Abruf im Netz.
"""
from __future__ import annotations

import errno
import json
import os
import re
import signal
import struct
import subprocess
import sys
import time
import urllib.parse
from pathlib import Path

import pytest

from aiimaging import bausteine, modellladen, projekt, seams, start
from test_a0851_klick_zum_bild import _Flaeche, _Offen, server_modul  # noqa: F401 (Vorrichtung)
from test_a1197_z_oben import SZENE_Y_OBEN, _schreibe
from test_a1339_gleicher_name import (  # noqa: F401 (Vorrichtungen)
    FENSTER, _abzug, _antworte, _frage, _lade, _ruf, _sende, _stand, browser, haeuser, lage)
from test_a1383_grosse_ifc import ENDLOS, FERTIG, IFC, OBJ, _ifc_python, _lebt, _warte, umwandler  # noqa: F401

WURZEL = Path(__file__).resolve().parents[1]
BEFEHL = "«visbox --nur-bausteine»"
#: Englisch und Programmtext, die in keinem dieser Sätze stehen dürfen.
FREMD = re.compile(r"No module|named|cannot|Unsupported|schema|KeyError|Error\b|Traceback|import|Errno|"
                   r"allocate|ifcopenshell|trimesh|numpy|AIIMAGING|/\w+/|\\|killed", re.I)
#: Der Satz zum Arbeitsspeicher, wörtlich; es gibt nur diesen einen.
SPEICHER = ("Dieses Modell ist zu gross für den Arbeitsspeicher dieses Rechners. Nächster Schritt: andere "
            "Programme schliessen oder ein kleineres Modell ausgeben, zum Beispiel geschossweise oder ohne "
            "Möblierung, und noch einmal laden.")
mit_ifc = pytest.mark.skipif(_ifc_python() is None, reason="kein .venv-ifc auf diesem Gerät")


def _klar(satz: str, *woerter: str) -> str:
    assert satz and "Nächster Schritt: " in satz and "\n" not in satz and not FREMD.search(satz), satz
    for wort in woerter:
        assert wort in satz, (wort, satz)
    return satz


@pytest.fixture
def ort(tmp_path):
    ordner = tmp_path / "mappen"
    ordner.mkdir()
    return ordner


@pytest.fixture
def adresse(server_modul, ort):  # noqa: F811
    with _Flaeche(server_modul, ort / "Start") as a:
        yield a


def _oeffne(adresse, mappe) -> tuple[int, dict]:
    return _ruf(adresse, "api/projekt?ordner=" + urllib.parse.quote(str(mappe)))


# ---------------------------------------------------------------- Satz 1: der Umwandler fehlt

@pytest.mark.parametrize("wirft", [
    "ModuleNotFoundError(\"No module named 'ifcopenshell'\")",
    "ImportError(\"cannot import name 'geom' from 'ifcopenshell'\")",
    "ImportError('libgomp.so.1: cannot open shared object file: No such file or directory')",
    "AttributeError(\"module 'ifcopenshell' has no attribute 'open'\")",
], ids=["Paket", "Teil", "Bibliothek", "leerer Ordner"])
@pytest.mark.parametrize("eigen", [True, False], ids=["eigene Einstellung", "von Visbox geholt"])
def test_starttest_ein_fehlender_teil_nennt_den_befehl(umwandler, adresse, monkeypatch, wirft, eigen):  # noqa: F811
    umwandler(f"raise {wirft}")
    monkeypatch.setattr(start, "_GESETZTE_ORTE", set() if eigen else {"AIIMAGING_IFC_PYTHON"})
    monkeypatch.setattr(start, "_bausteine_holbar", lambda: True)
    satz = _klar(_lade(adresse, IFC, "haus.ifc")["satz"], "unvollständig", BEFEHL, "--selbsttest")
    assert "im CAD" not in satz and "beschädigt" not in satz, satz
    assert ("eigene Einstellung" in satz) is eigen, satz


@pytest.mark.parametrize("name,inhalt,teil", [("haus.ifc", IFC, "die IFC-Umgebung"),
                                              ("haus.obj", OBJ, "Blender")])
@pytest.mark.parametrize("lage_", ["nie geholt", "geholt und verschwunden", "falsch eingestellt",
                                   "anderer Rechner"])
def test_der_umwandler_fehlt_ganz(adresse, tmp_path, monkeypatch, name, inhalt, teil, lage_):
    variable = {"haus.ifc": "AIIMAGING_IFC_PYTHON", "haus.obj": "AIIMAGING_BLENDER"}[name]
    monkeypatch.delenv(variable, raising=False)
    monkeypatch.setattr(start, "_GESETZTE_ORTE", set())
    monkeypatch.setattr(start, "_bausteine_holbar", lambda: lage_ != "anderer Rechner")
    if lage_ in ("nie geholt", "anderer Rechner"):
        def fehlt():
            raise seams.SeamError("nicht da")
        monkeypatch.setattr(seams, {"haus.ifc": "finde_ifc_python", "haus.obj": "finde_blender"}[name], fehlt)
    else:
        monkeypatch.setenv(variable, str(tmp_path / "weg"))
        if lage_ == "geholt und verschwunden":
            start._GESETZTE_ORTE.add(variable)
    satz = _klar(_lade(adresse, inhalt, name)["satz"], BEFEHL, "fehlt", teil.split()[-1])
    assert lage_ != "geholt und verschwunden" or "eingestellt" not in satz, satz
    if lage_ == "falsch eingestellt":
        assert "eingestellt" in satz, satz
    if lage_ == "anderer Rechner":
        assert "von Hand" in satz, satz


@pytest.mark.parametrize("weg", [None, "ifcopenshell", "trimesh", "numpy"])
def test_ein_halb_geloeschter_umwandler_gilt_nicht_als_da(tmp_path, weg):
    """Sonst schickte der Satz vergeblich zu «visbox --nur-bausteine»: Das Paketverzeichnis nennt die
    Fassung auch dann, wenn der Ordner des Pakets fehlt."""
    pakete = tmp_path / "ifc-venv" / "pakete"
    for paket in ("ifcopenshell/geom", "ifcopenshell/util/placement", "numpy", "trimesh"):
        if paket.split("/")[0] != weg:
            for ordner in (pakete / paket, *(pakete / paket).relative_to(pakete).parents):
                ordner = pakete / ordner
                ordner.mkdir(parents=True, exist_ok=True)
                if ordner != pakete:
                    (ordner / "__init__.py").touch()
    angaben = pakete / "ifcopenshell-0.8.5.dist-info"
    angaben.mkdir(parents=True)
    (angaben / "METADATA").write_text("Metadata-Version: 2.1\nName: ifcopenshell\nVersion: 0.8.5\n")
    python = tmp_path / "ifc-venv" / "bin" / "python"
    python.parent.mkdir()
    python.write_text(f'#!/bin/sh\nshift 2\ncode="$1"; shift\nexec "{sys.executable}" -I -S -c '
                      f'"import sys; sys.path.insert(0, \'{pakete}\'); $code" "$@"\n')
    python.chmod(0o755)
    assert bausteine.da(bausteine.Lauf(ordner=tmp_path), "ifc") is (weg is None)


class _Pip:
    """``venv`` und ``pip`` als Stellvertreter; geladen gilt, wo ``fertig`` liegt."""

    def __init__(self, scheitert=""):
        self.scheitert = scheitert

    def __call__(self, argv, **_k):
        rc = 0
        if "venv" in argv:
            python = Path(argv[-1] if argv[-1] != "--clear" else argv[-2]) / "bin" / "python"
            python.parent.mkdir(parents=True, exist_ok=True)
            python.write_text("#!/bin/sh\n")
            python.chmod(0o755)
        elif "install" in argv:
            rc = int(self.scheitert == "pip")
            if not self.scheitert:
                (Path(argv[0]).parents[1] / "fertig").touch()
        elif "-c" in argv:
            rc = int(not (Path(argv[0]).parents[1] / "fertig").exists())
        return subprocess.CompletedProcess(argv, rc, "", "x" if rc else "")


@pytest.mark.parametrize("scheitert", ["", "pip", "laden"])
def test_die_unbrauchbare_umgebung_bleibt_liegen_bis_die_neue_steht(tmp_path, scheitert, capsys):
    alt = tmp_path / "ifc-venv"
    (alt / "bin").mkdir(parents=True)
    (alt / "bin" / "python").write_text("#!/bin/sh\n")
    (alt / "bin" / "python").chmod(0o755)
    (alt / "eigenes.txt").write_text("bleibt")
    (tmp_path / "ifc-venv-alt").mkdir()                      # von einem früheren Mal
    lauf = bausteine.Lauf(ordner=tmp_path, ausfuehren=_Pip(scheitert))
    if scheitert:
        with pytest.raises(bausteine.Fehler):
            bausteine.hole_ifc(lauf)
        assert (alt / "eigenes.txt").read_text() == "bleibt"
        assert sorted(p.name for p in tmp_path.iterdir()) == ["ifc-venv", "ifc-venv-alt"]
        return
    bausteine.hole_ifc(lauf)
    assert bausteine.da(lauf, "ifc") and not (alt / "eigenes.txt").exists()
    assert (tmp_path / "ifc-venv-alt-2" / "eigenes.txt").read_text() == "bleibt"
    assert "«ifc-venv-alt-2»" in capsys.readouterr().out
    assert len(list(tmp_path.iterdir())) == 3


def test_scheitert_das_einsetzen_steht_die_bisherige_umgebung_wieder_da(tmp_path, monkeypatch):
    alt = tmp_path / "ifc-venv"
    (alt / "bin").mkdir(parents=True)
    (alt / "eigenes.txt").write_text("bleibt")
    echt = os.rename

    def rename(von, nach):
        if Path(nach) == alt and Path(von).name == "ifc-venv":
            raise PermissionError(13, "gesperrt")
        echt(von, nach)
    monkeypatch.setattr(bausteine.os, "rename", rename)
    with pytest.raises(OSError):
        bausteine.hole_ifc(bausteine.Lauf(ordner=tmp_path, ausfuehren=_Pip("")))
    assert (alt / "eigenes.txt").read_text() == "bleibt"
    assert [p.name for p in tmp_path.iterdir()] == ["ifc-venv"]


# ---------------------------------------------------------------- Satz 2: der Arbeitsspeicher

@pytest.mark.parametrize("wirft", [
    "MemoryError()", "ImportError('x.so: failed to map segment from shared object')",
    "OSError(12, 'Cannot allocate memory')",
    # So lang, wie numpy es meldet: eine Seite Ratschläge, dann erst die Ursache.
    "ImportError('Importing the numpy C-extensions failed. ' + 'Read this. ' * 90 + "
    "'Original error was: x.so: failed to map segment from shared object')",
], ids=["mitten drin", "beim Start", "Kern", "nach einer Seite Ratschläge"])
def test_der_umwandler_meldet_zu_wenig_speicher(umwandler, adresse, wirft):  # noqa: F811
    umwandler(f"raise {wirft}")
    assert _lade(adresse, IFC, "haus.ifc")["satz"] == SPEICHER


def test_programmtext_steht_nicht_im_satz(umwandler, adresse):  # noqa: F811
    umwandler("raise RuntimeError('something odd in create_shape')")
    satz = _klar(_lade(adresse, IFC, "haus.ifc")["satz"], "gescheitert")
    assert "odd" not in satz and "Befund" not in satz, satz


def test_die_rechenbibliothek_meldet_zu_wenig_speicher(umwandler, adresse):  # noqa: F811
    umwandler("sys.stderr.write('OpenBLAS error: Memory allocation still failed after 10 retries\\n'); "
              "sys.stderr.flush(); os._exit(1)")
    assert _lade(adresse, IFC, "haus.ifc")["satz"] == SPEICHER


def test_der_umwandler_startet_mangels_speicher_nicht(umwandler, adresse, monkeypatch):  # noqa: F811
    umwandler("pass")

    def voll(*_a, **_k):
        raise OSError(errno.ENOMEM, "Cannot allocate memory")
    monkeypatch.setattr(seams.subprocess, "Popen", voll)
    assert _lade(adresse, IFC, "haus.ifc")["satz"] == SPEICHER


@pytest.mark.parametrize("zaehler,speicher", [((3, 4), True), ((3, 3), False), ((None, None), False)],
                         ids=["vom Kern", "von Hand", "Kern zählt nicht"])
def test_wer_ohne_ein_wort_endet(umwandler, adresse, monkeypatch, zaehler, speicher):  # noqa: F811
    """SIGKILL: Nur wenn der Kern dabei einen Prozess mangels Speicher beendet hat, ist es belegt."""
    umwandler("os.kill(os.getpid(), 9)")
    staende = iter(zaehler)
    monkeypatch.setattr(seams, "_vom_kern_beendet", lambda: next(staende))
    satz = _klar(_lade(adresse, IFC, "haus.ifc")["satz"], "Arbeitsspeicher", "andere Programme schliessen")
    assert (satz == SPEICHER) is speicher, satz
    assert speicher or "kann" in satz, "ohne Beleg wird es nicht behauptet"


CGROUP = Path("/sys/fs/cgroup/memory")


@pytest.mark.skipif(not (CGROUP / "memory.limit_in_bytes").exists() or not os.access(CGROUP, os.W_OK)
                    or "oom_kill " not in Path("/proc/vmstat").read_text(), reason="keine Speichergrenze des Kerns zu setzen")
def test_echt_mit_begrenztem_speicher_beendet_der_kern_den_umwandler(umwandler, adresse):  # noqa: F811
    gruppe = CGROUP / f"probe-a1406-{os.getpid()}"
    gruppe.mkdir()
    try:
        (gruppe / "memory.limit_in_bytes").write_text(str(60 << 20))
        umwandler(f"open('{gruppe}/cgroup.procs', 'w').write(str(os.getpid()))\n"
                  "voll = []\nwhile True:\n    voll.append(bytearray(b'x') * (4 << 20))")
        assert _lade(adresse, IFC, "haus.ifc")["satz"] == SPEICHER
    finally:
        _warte(lambda: not (gruppe / "cgroup.procs").read_text().strip())
        gruppe.rmdir()


# ---------------------------------------------------------------- Satz 8: die Fassung

@pytest.mark.parametrize("fassung", ["IFC2X2_FINAL", "IFC4X3_RC4", ""])
def test_eine_fremde_fassung_heisst_nicht_beschaedigt(umwandler, adresse, fassung):  # noqa: F811
    """Der Leser hinterlässt dabei dieselbe nackte Schlüsselzahl wie bei einem kaputten Kopf."""
    umwandler("sys.stderr.write('KeyError: 404872384\\n')\n"
              f"raise type('SchemaError', (Exception,), {{}})('Unsupported schema: {fassung}')")
    satz = _lade(adresse, IFC, "haus.ifc")["satz"]
    assert "beschädigt" not in satz and "Unsupported" not in satz, satz
    for wort in ("liest Visbox nicht", "Nächster Schritt: ", "IFC4", fassung):
        assert wort in satz, satz


@mit_ifc
@pytest.mark.parametrize("fassung", ["IFC2X2_FINAL", "IFC2X_FINAL", "IFC4X3_RC4"])
def test_echt_der_leser_meldet_die_fassung(adresse, fassung):
    kopf = b"HEADER;\nFILE_DESCRIPTION((''),'2;1');\nFILE_NAME('','',(''),(''),'','','');\n"
    ifc = IFC.replace(b"HEADER;\n", kopf).replace(b"IFC4", fassung.encode())
    satz = _lade(adresse, ifc, "haus.ifc")["satz"]
    assert "beschädigt" not in satz and fassung in satz and "liest Visbox nicht" in satz, satz


# ---------------------------------------------------------------- Satz 3 und 4: abgebrochen

def _angefangen(ort, inhalt=IFC, name="haus.ifc", mappe="haus") -> Path:
    ablage = ort / mappe / "quelle" / "f1"
    ablage.mkdir(parents=True)
    (ablage / name).write_bytes(inhalt)
    return ort / mappe


#: Der Umwandler steckt in der Bibliothek und meldet nichts, wie beim Öffnen einer grossen IFC: Kein
#: Python-Faden kommt dran, nur der Kern kann ihn noch beenden.
STECKT = ("import ctypes\n(hier / 'steckt').touch()\nctypes.PyDLL(None).sleep(60)"
          if sys.platform == "linux" else "(hier / 'steckt').touch()\n" + ENDLOS)


@pytest.mark.parametrize("zeichen", [signal.SIGKILL, signal.SIGTERM], ids=lambda z: z.name)
def test_wird_die_visbox_beendet_endet_der_umwandler_und_die_mappe_sagt_es(
        umwandler, server_modul, tmp_path, zeichen):  # noqa: F811
    """Der ganze Weg: der echte Dienst lädt, wird hart beendet, ein neuer öffnet die Mappe."""
    ordner = umwandler(STECKT)
    dienst = subprocess.Popen([sys.executable, "-c", (
        "import sys; sys.path[:0] = sys.argv[1:3]; import server as f\n"
        "s = f.baue_server(anschluss=0, ablage=sys.argv[3]); print(s.server_address[1], flush=True)\n"
        "s.serve_forever()"), str(WURZEL / "oberflaeche"), str(WURZEL / "src"), str(tmp_path / "ablage")],
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    try:
        weg = f"http://127.0.0.1:{int(dienst.stdout.readline())}/"
        assert _sende(weg, IFC, "haus.ifc")[0] == 202
        _warte(lambda: (ordner / "steckt").exists())
        assert _lebt(ordner)
        mappe = ordner / "mappen" / "haus"
        assert "angefangen" not in _oeffne(weg, mappe)[1], "das Laden läuft noch"
        dienst.send_signal(zeichen)
        dienst.wait(timeout=10)
        _warte(lambda: not _lebt(ordner), 5)
    finally:
        dienst.kill()
        dienst.wait()
        dienst.stdout.close()
    vorher = _abzug(mappe)
    assert list(vorher) == ["quelle/f1/haus.ifc"]
    with _Flaeche(server_modul, ordner / "mappen" / "Start") as adresse:
        code, d = _oeffne(adresse, mappe)
        assert code == 404 and d["angefangen"]["ganz"] is True
        _klar(d["fehler"], "«haus»", "«haus.ifc»", "nicht fertig", "noch einmal laden")
        assert _abzug(mappe) == vorher
        # Noch einmal, und es scheitert: Die Datei bleibt, und das Angebot auch.
        umwandler("raise MemoryError()")
        weiter = "knoten/modell-laden?weiter=" + urllib.parse.quote(str(mappe))
        assert _ruf(adresse, weiter, b"")[0] == 202
        assert _stand(adresse)["laden"]["satz"] == SPEICHER
        assert _abzug(mappe) == vorher and "angefangen" in _oeffne(adresse, mappe)[1]
        umwandler("pass")
        assert _ruf(adresse, weiter, b"")[0] == 202
        assert _stand(adresse)["laden"] | {"seit_s": 0} == _stand(adresse)["laden"] | {
            "seit_s": 0, "stand": "geladen", "mappe": "haus"}
        assert _oeffne(adresse, mappe)[0] == 200
        assert _ruf(adresse, weiter, b"")[0] == 409, "da ist nichts mehr offen"
        assert sorted(p.name for p in (ordner / "mappen").iterdir()) == ["haus"]


@pytest.mark.parametrize("fenster", FENSTER, ids=lambda f: f"{f[0]}x{f[1]}")
def test_die_seite_bietet_es_noch_einmal_an(browser, umwandler, server_modul, ort, tmp_path, fenster):  # noqa: F811
    from test_a1198_hochachse_vorschlag import _mappe
    andere = _mappe(tmp_path, SZENE_Y_OBEN, up_axis="Y")
    mappe = _angefangen(ort)
    umwandler("raise MemoryError()")
    kasten = "document.getElementById('angefangen')"
    with _Flaeche(server_modul, andere) as adresse, _Offen(browser, adresse, *fenster) as tab:
        assert tab.werte(f"{kasten}.hidden")
        tab.werte(f"document.getElementById('ordner').value = {json.dumps(str(mappe))}")
        tab.klicke("#laden")
        tab.warte_auf(f"!{kasten}.hidden")
        text = tab.werte("document.body.innerText")
        assert text.count("nicht fertig, wahrscheinlich") == 1 and "Gelöscht ist nichts" in text
        assert tab.werte(f"{kasten}.getBoundingClientRect().bottom") <= fenster[1]
        tab.klicke("#angefangen button")
        tab.warte_auf(f"/Arbeitsspeicher/.test({kasten}.innerText)", 20)
        tab.werte("ladenNachsehen()")
        assert tab.werte("document.body.innerText").count("zu gross für den Arbeitsspeicher") == 1
        umwandler("_schreibe = pathlib.Path(glb).write_bytes")
        tab.klicke("#angefangen button")
        tab.warte_auf(f"{kasten}.hidden", 20)
        tab.warte_auf("/haus$/.test(zielMappe())")


def test_eine_halb_geschriebene_datei_wird_nicht_als_ganze_geladen(umwandler, adresse, ort, monkeypatch):  # noqa: F811
    """Bricht schon das Ablegen ab, hiesse der Rest sonst «beschädigt»."""
    umwandler("pass")
    mappe = _angefangen(ort, IFC[:40], "haus.ifc.teil")
    code, d = _oeffne(adresse, mappe)
    assert code == 404 and d["angefangen"]["ganz"] is False
    _klar(d["fehler"], "«haus.ifc»", "nur ein Teil")
    code, d = _ruf(adresse, "knoten/modell-laden?weiter=" + urllib.parse.quote(str(mappe)), b"")
    assert code == 409 and "in der Knotenansicht" in d["fehler"]
    assert _lade(adresse, IFC, "haus.ifc")["mappe"] == "haus"
    assert (mappe / "quelle" / "f1" / "haus.ifc").read_bytes() == IFC
    assert len(list((mappe / "quelle" / "f1").iterdir())) == 1


def test_die_quelldatei_heisst_erst_ganz_geschrieben_so(umwandler, tmp_path, monkeypatch):  # noqa: F811
    umwandler("pass")
    namen = []
    echt = Path.write_bytes
    monkeypatch.setattr(Path, "write_bytes", lambda p, d: (namen.append(p.name), echt(p, d))[1])
    assert modellladen.lade(None, "haus.ifc", IFC)["stand"] == "geladen"
    assert "haus.ifc" not in namen and "haus.ifc.teil" in namen


def test_dieselbe_datei_noch_einmal_macht_dieselbe_mappe_fertig(umwandler, adresse, ort):  # noqa: F811
    umwandler("pass")
    _angefangen(ort, IFC + b"\n")                             # ein anderer Inhalt: bleibt unberührt
    _angefangen(ort, mappe="haus-2")
    erste = _abzug(ort / "haus")
    assert _lade(adresse, IFC, "haus.ifc")["mappe"] == "haus-2"
    assert _abzug(ort / "haus") == erste and not (ort / "haus-3").exists()


@pytest.mark.parametrize("mehr", ["notiz.txt", "bilder/a.png", "quelle/f2/haus.ifc", "quelle/f1/plan.pdf",
                                  "quelle/plan.pdf", "modell.glb/x"])
def test_mit_eigenen_dateien_ist_es_keine_angefangene_mappe(umwandler, adresse, ort, mehr):  # noqa: F811
    umwandler("pass")
    mappe = _angefangen(ort)
    (mappe / mehr).parent.mkdir(parents=True, exist_ok=True)
    (mappe / mehr).write_bytes(b"eigen")
    vorher = _abzug(mappe)
    code, d = _oeffne(adresse, mappe)
    assert code == 404 and "angefangen" not in d and "kein Projekt" in d["fehler"]
    assert _ruf(adresse, "knoten/modell-laden?weiter=" + urllib.parse.quote(str(mappe)), b"")[0] == 409
    assert _lade(adresse, IFC, "haus.ifc")["mappe"] == "haus-2" and _abzug(mappe) == vorher


@pytest.mark.parametrize("rest", ["modell.glb", "modell.glb.teil", "modell_import.json", "tmpab_1cd2e.tmp"])
def test_was_das_laden_selbst_anlegt_zaehlt_dazu(ort, rest):
    mappe = _angefangen(ort)
    (mappe / rest).write_bytes(b"x")
    assert modellladen.angefangen(mappe)["datei"] == "haus.ifc"


def _weiter(mappe) -> str:
    return "knoten/modell-laden?weiter=" + urllib.parse.quote(str(mappe))


#: Was während der Umwandlung jemand anderes in die Mappe legt, auch unter Namen, die der Umwandler benutzt.
FREMDES = {"Offerte.pdf": b"mein", "Fotos/a.jpg": b"mein", "quelle/f1/plan.pdf": b"mein",
           "modell.glb": struct.pack("<4sII", b"glTF", 2, 16) + b"mein",
           "modell_import.json": b'{"mein": 1}', "tmpab_1cd2e.tmp": b"mein"}
LEGT_HIN = ("for n, b in FREMDES.items():\n    z = pathlib.Path(glb).parent / n\n"
            "    z.parent.mkdir(parents=True, exist_ok=True); z.write_bytes(b)\n")


LIEGT = " Die Mappe «haus» bleibt liegen: Darin ist «{}», und ob das von Visbox stammt, ist nicht sicher."


@pytest.mark.parametrize("name", FREMDES)
@pytest.mark.parametrize("zweiter", [True, False], ids=["noch einmal laden", "erstes Laden"])
def test_scheitert_ein_versuch_bleibt_was_andere_hingelegt_haben(umwandler, adresse, ort, zweiter, name):  # noqa: F811
    umwandler(LEGT_HIN.replace("FREMDES", repr({name: FREMDES[name]})) + "raise MemoryError()")
    mappe = _angefangen(ort) if zweiter else ort / "haus"
    if zweiter:
        assert _ruf(adresse, _weiter(mappe), b"")[0] == 202
        satz = _stand(adresse)["laden"]["satz"]
    else:
        satz = _lade(adresse, IFC, "haus.ifc")["satz"]
    assert satz == SPEICHER + ("" if zweiter else LIEGT.format(Path(name).name))
    assert (mappe / name).read_bytes() == FREMDES[name]
    if zweiter:
        assert (mappe / "quelle" / "f1" / "haus.ifc").read_bytes() == IFC


@pytest.mark.parametrize("zweiter", [True, False], ids=["noch einmal laden", "erstes Laden"])
def test_liegt_die_projektdatei_eines_anderen_da_wird_nichts_entfernt(umwandler, ort, zweiter):  # noqa: F811
    umwandler("(pathlib.Path(glb).parent / 'projekt.json').write_text('fremd'); " + GANZE_GLB + "raise MemoryError()")
    mappe = _angefangen(ort) if zweiter else ort / "haus"
    assert modellladen.lade(ort / "Start", "haus.ifc", IFC)["satz"].startswith(SPEICHER)
    assert sorted(_abzug(mappe)) == ["modell.glb", "projekt.json", "quelle/f1/haus.ifc"]
    assert (mappe / "projekt.json").read_text() == "fremd"


def test_eine_fremde_glb_bleibt_auch_wenn_das_schreiben_noch_scheitert(umwandler, ort):  # noqa: F811
    """Der Umwandler meldet «schreiben», baut die glb im Speicher und kommt nicht mehr dazu."""
    fremd = {"modell.glb": FREMDES["modell.glb"]}
    umwandler(LEGT_HIN.replace("FREMDES", repr(fremd)) + "time.sleep(1.5); melde('schreiben'); raise MemoryError()")
    assert modellladen.lade(ort / "Start", "haus.ifc", IFC)["satz"] == SPEICHER + LIEGT.format("modell.glb")
    assert (ort / "haus" / "modell.glb").read_bytes() == fremd["modell.glb"]


def _phasen(tmp_path, monkeypatch, lauf, frist):
    """Die echte Aufsicht über einem kleinen Prozess; gibt die weitergegebenen Phasen und die Ausnahme zurück."""
    monkeypatch.setattr(seams, "AUFSICHT_TAKT_S", 1.0)
    programm = tmp_path / "lauf.py"
    programm.write_text("import sys, time\ndef sag(p):\n    print(" + repr(seams.FORTSCHRITT_ZEILE)
                        + " + '{\"phase\": \"' + p + '\"}', file=sys.stderr, flush=True)\n" + lauf)
    phasen, fehler = [], None
    with seams.aufsicht(lambda stand: phasen.append(stand["phase"])):
        try:
            seams._starte_beaufsichtigt([sys.executable, str(programm)], frist)
        except subprocess.TimeoutExpired as e:
            fehler = e
    return phasen, fehler


def test_die_letzte_phase_geht_nicht_verloren_wenn_der_umwandler_gleich_endet(tmp_path, monkeypatch):
    assert _phasen(tmp_path, monkeypatch, "sag('oeffnen'); sag('schreiben')", 30) == (["schreiben"], None)
    assert _phasen(tmp_path, monkeypatch, "sag('schreiben'); time.sleep(1.5)", 30) == (["schreiben"], None), "einmal"


def test_nach_einem_abbruch_kommt_keine_phase_mehr(tmp_path, monkeypatch):
    # Der erste Blick (nach 1 s) sieht «oeffnen», der zweite (nach 2 s) bricht ab; «schreiben» kommt beim Beenden.
    echt = subprocess.Popen.kill

    def kill(prozess):
        (tmp_path / "ende").touch()
        time.sleep(0.5)
        echt(prozess)
    monkeypatch.setattr(subprocess.Popen, "kill", kill)
    phasen, fehler = _phasen(tmp_path, monkeypatch, "import pathlib\nsag('oeffnen')\n"
                             f"while not pathlib.Path({str(tmp_path / 'ende')!r}).exists(): time.sleep(0.02)\n"
                             "sag('schreiben'); time.sleep(60)", 1.5)
    assert fehler is not None and phasen == ["oeffnen"]
    assert (tmp_path / "ende").exists()


def test_ohne_die_meldung_bleibt_eine_ganze_glb_liegen_und_der_satz_sagt_es(umwandler, ort):  # noqa: F811
    """Niemand weiss, von wem sie ist. Die Quelldatei bleibt dabei, das Laden lässt sich nachholen."""
    umwandler(GANZE_GLB.replace("melde('schreiben'); ", "") + "raise MemoryError()")
    assert modellladen.lade(ort / "Start", "haus.ifc", IFC)["satz"] == SPEICHER + LIEGT.format("modell.glb")
    assert sorted(_abzug(ort / "haus")) == ["modell.glb", "quelle/f1/haus.ifc"]
    assert modellladen.angefangen(ort / "haus")["datei"] == "haus.ifc"
    umwandler("pass")
    assert modellladen.lade(ort / "Start", "haus.ifc", IFC)["mappe"] == ort / "haus"


GANZE_GLB = ("melde('schreiben'); pathlib.Path(glb).write_bytes(b'glTF' + bytes([2, 0, 0, 0, 16, 0, 0, 0]) "
             "+ b'ganz')\n")


@pytest.mark.parametrize("wie", ["mitten im Schreiben", "ganz geschrieben", "abgelehnt", "Fehler im Bericht",
                                 "nach dem Schreiben"])
@pytest.mark.parametrize("zweiter", [True, False], ids=["noch einmal laden", "erstes Laden"])
def test_scheitert_ein_versuch_geht_was_er_selbst_schrieb(umwandler, ort, monkeypatch, zweiter, wie):  # noqa: F811
    """Sonst läge eine Mappe da, die aussieht wie eine Arbeit, oder eine halbe glb füllte die Platte."""
    umwandler({"mitten im Schreiben": "pathlib.Path(glb).write_bytes(b'glTF' + bytes([2, 0, 0, 0, 99, 0, 0, 0]) "
               "+ b'x'); raise MemoryError()", "ganz geschrieben": GANZE_GLB + "raise MemoryError()"}.get(
                   wie, GANZE_GLB + f"return {FERTIG!r} | {{'glb_path': glb}}"))
    if wie == "nach dem Schreiben":
        def voll(*a, **k):
            raise OSError(28, "No space left on device")
        monkeypatch.setattr(projekt, "speichere", voll)
    elif wie in ("abgelehnt", "Fehler im Bericht"):
        echt = modellladen.arbeitsgang.lege_an

        def lege_an(*a, **k):
            r = echt(*a, **k)
            b = r["import_bericht"]
            neu = {"status": "abgelehnt", "grund": "Taugt nicht."} if wie == "abgelehnt" else {
                "bericht": {"status": "error", "error": "Taugt nicht."}}
            return {**r, "import_bericht": {**b, **neu}}
        monkeypatch.setattr(modellladen.arbeitsgang, "lege_an", lege_an)
    mappe = _angefangen(ort) if zweiter else ort / "haus"
    assert modellladen.lade(ort / "Start", "haus.ifc", IFC)["stand"] == "fehler"
    assert (list(_abzug(mappe)) == ["quelle/f1/haus.ifc"]) if zweiter else not mappe.exists()


def test_zwei_visbox_auf_demselben_ordner(umwandler, ort):  # noqa: F811
    """Die zweite hält das laufende Laden der ersten nicht für abgebrochen. Es entstehen zwei heile Mappen."""
    ordner = umwandler("import time\nif not (hier / 'erste').exists():\n    (hier / 'erste').touch()\n"
                       "    while not (hier / 'los').exists(): time.sleep(0.05)\nelse: raise MemoryError()")
    erste = subprocess.Popen([sys.executable, "-c", (
        "import sys; sys.path.insert(0, sys.argv[1]); from aiimaging import modellladen as m\n"
        "print(m.lade(sys.argv[2], 'haus.ifc', bytes.fromhex(sys.argv[3]))['stand'])"),
        str(WURZEL / "src"), str(ort / "Start"), IFC.hex()], stdout=subprocess.PIPE, text=True)
    try:
        _warte(lambda: (ordner / "erste").exists())
        assert modellladen.angefangen(ort / "haus") is None
        satz = modellladen.lade(ort / "Start", "haus.ifc", IFC, wieder_in=ort / "haus")["satz"]
        assert satz.startswith("Diese Mappe lädt gerade eine andere Visbox")
        vorher = _abzug(ort / "haus")
        assert modellladen.lade(ort / "Start", "haus.ifc", IFC)["satz"] == SPEICHER
        assert _abzug(ort / "haus") == vorher and [p.name for p in ort.iterdir() if p.name != "Start"] == ["haus"]
        umwandler("pass")
        assert modellladen.lade(ort / "Start", "haus.ifc", IFC)["mappe"].name == "haus-2"
        (ordner / "los").touch()
        assert erste.communicate(timeout=60)[0].strip() == "geladen"
    finally:
        erste.kill()
        erste.wait()
    for name in ("haus", "haus-2"):
        assert projekt.oeffne(ort / name)["projekt"] and (ort / name / "modell.glb").is_file()


def test_zwei_neue_im_selben_augenblick_bekommen_zwei_mappen(umwandler, ort, monkeypatch):  # noqa: F811
    """Beide fanden den Namen frei; die andere war schneller."""
    umwandler("pass")
    echt = modellladen.ziel_fuer

    def ziel_fuer(eltern, name, **k):
        ziel = echt(eltern, name, **k)
        monkeypatch.setattr(modellladen, "ziel_fuer", echt)
        (ziel[0] / "quelle" / "f1").mkdir(parents=True)
        return ziel
    monkeypatch.setattr(modellladen, "ziel_fuer", ziel_fuer)
    assert modellladen.lade(ort / "Start", "haus.ifc", IFC)["mappe"].name == "haus-2"
    assert _abzug(ort / "haus") == {}


def test_ein_verweis_ins_leere_haelt_das_laden_nicht_auf(umwandler, ort):  # noqa: F811
    umwandler("pass")
    (ort / "haus").symlink_to(ort / "weg")
    assert modellladen.lade(ort / "Start", "haus.ifc", IFC)["stand"] == "fehler"
    assert (ort / "haus").is_symlink() and not (ort / "weg").exists()


def test_waehrend_eines_ladens_beginnt_kein_zweites(umwandler, adresse, ort):  # noqa: F811
    ordner = umwandler("import time\n(hier / 'da').touch()\nwhile not (hier / 'los').exists(): time.sleep(0.05)")
    offen = _angefangen(ort, name="turm.ifc", mappe="turm")
    assert _sende(adresse, IFC, "haus.ifc")[0] == 202
    try:
        _warte(lambda: (ordner / "da").exists())
        code, d = _ruf(adresse, _weiter(offen), b"")
        assert code == 409 and "gerade eine andere Datei geladen" in d["fehler"]
        assert _ruf(adresse, _weiter(ort / "haus"), b"")[0] == 409
    finally:
        (ordner / "los").touch()
    _warte(lambda: _stand(adresse)["laden"]["stand"] != "laeuft")
    assert _stand(adresse)["laden"]["mappe"] == "haus" and list(_abzug(offen)) == ["quelle/f1/turm.ifc"]


def test_ein_teil_mit_fremdem_anfang_bleibt_unberuehrt(umwandler, ort):  # noqa: F811
    umwandler("pass")
    mappe = _angefangen(ort, b"ISO-10303-21;\nein anderes Haus", "haus.ifc.teil")
    vorher = _abzug(mappe)
    assert modellladen.lade(ort / "Start", "haus.ifc", IFC)["mappe"].name == "haus-2"
    assert _abzug(mappe) == vorher


@pytest.mark.parametrize("byte", [250, 251, 255])
def test_lange_dateinamen_laden_wie_bisher(umwandler, ort, monkeypatch, byte):  # noqa: F811
    umwandler("pass")
    name = "ä" * 110 + "x" * (byte - 224) + ".ifc"
    assert len(name.encode()) == byte
    r = modellladen.lade(ort / "Start", name, IFC)
    assert r["stand"] == "geladen", r["satz"]
    assert [p.name for p in (r["mappe"] / "quelle" / "f1").iterdir()] == [name]
    # Bricht schon das Ablegen ab, macht dieselbe Datei dieselbe Mappe fertig.
    ablage = r["mappe"] / "quelle" / "f1"
    (r["mappe"] / projekt.PROJEKTDATEI).unlink()
    (ablage / name).rename(ablage / modellladen._teilname(name))
    assert modellladen.lade(ort / "Start", name, IFC)["mappe"] == r["mappe"]
    assert [p.name for p in ablage.iterdir()] == [name]


@pytest.mark.parametrize("name", [".DS_Store", ".directory"])
@pytest.mark.parametrize("wo", ["", "quelle", "quelle/f1"])
def test_was_der_dateimanager_hinlegt_zaehlt_nicht_und_bleibt(umwandler, ort, name, wo):  # noqa: F811
    umwandler("raise MemoryError()")
    mappe = _angefangen(ort)
    (mappe / wo / name).write_bytes(b"x")
    vorher = _abzug(mappe)
    assert modellladen.angefangen(mappe)["datei"] == "haus.ifc"
    assert modellladen.lade(ort / "Start", "haus.ifc", IFC)["satz"] == SPEICHER and _abzug(mappe) == vorher
    umwandler("pass")
    assert modellladen.lade(ort / "Start", "haus.ifc", IFC)["mappe"] == mappe
    assert (mappe / wo / name).read_bytes() == b"x"


def test_eine_fertige_und_eine_leere_mappe_sind_nicht_angefangen(umwandler, ort):  # noqa: F811
    umwandler("pass")
    mappe = modellladen.lade(ort / "Start", "haus.ifc", IFC)["mappe"]
    assert (mappe / projekt.PROJEKTDATEI).is_file() and modellladen.angefangen(mappe) is None
    (ort / "leer").mkdir()
    assert modellladen.angefangen(ort / "leer") is None and modellladen.angefangen(ort / "nie") is None
    assert not modellladen._IM_GANG


# ---------------------------------------------------------------- Satz 6 und 7: die Rückfrage

@pytest.mark.parametrize("antwort", ["nichts", "neue_fassung", "neue_mappe"])
def test_anderswo_beantwortet_verschwinden_die_knoepfe(browser, lage, haeuser, antwort):  # noqa: F811
    adresse, _, _ = lage
    with _Offen(browser, adresse) as tab:
        _lade(adresse, haeuser[1])
        tab.warte_auf("document.querySelectorAll('#modellfrage button').length === 3", 8)
        _antworte(adresse, antwort)                           # ein anderes Gerät
        tab.warte_auf("document.getElementById('modellfrage').hidden", 8)
        assert tab.werte("document.querySelectorAll('#modellfrage button').length") == 0
        # Und die nächste Frage kommt wieder.
        _lade(adresse, _schreibe(lage[2] / "x.glb", SZENE_Y_OBEN[1:]).read_bytes())
        tab.warte_auf("document.querySelectorAll('#modellfrage button').length === 3", 8)


def test_waehrend_der_eigenen_antwort_bleibt_der_kasten(browser, lage, haeuser, server_modul, monkeypatch):  # noqa: F811
    """Der Server kennt die Frage ab dem Klick nicht mehr; der Kasten zeigt, wie weit das Laden ist."""
    adresse, _, _ = lage
    _lade(adresse, haeuser[1])
    echt = server_modul.modellladen.lade

    def dauert(*a, **k):
        time.sleep(3)
        return echt(*a, **k)
    monkeypatch.setattr(server_modul.modellladen, "lade", dauert)
    with _Offen(browser, adresse) as tab:
        tab.warte_auf("document.querySelectorAll('#modellfrage button').length === 3", 8)
        tab.klicke('#modellfrage button[data-antwort="neue_mappe"]')
        tab.warte_auf("/wird geladen/.test(document.getElementById('modellfrage').innerText)", 5)
        for _ in range(4):
            tab.werte("ladenNachsehen()")
            time.sleep(0.3)
            assert not tab.werte("document.getElementById('modellfrage').hidden")
        tab.warte_auf("document.getElementById('modellfrage').hidden", 15)


@pytest.mark.parametrize("fenster", FENSTER, ids=lambda f: f"{f[0]}x{f[1]}")
def test_volle_platte_bei_der_antwort_steht_einmal_da(browser, lage, haeuser, monkeypatch, fenster):  # noqa: F811
    adresse, _, _ = lage

    def voll(*_a, **_k):
        raise OSError(errno.ENOSPC, "No space left on device")
    zahl = "document.body.innerText.split('kein Speicherplatz mehr frei').length - 1"
    with _Offen(browser, adresse, *fenster) as tab:
        _lade(adresse, haeuser[1])
        tab.warte_auf("document.querySelectorAll('#modellfrage button').length === 3", 8)
        monkeypatch.setattr(modellladen.arbeitsgang, "ersetze_modell", voll)
        tab.klicke('#modellfrage button[data-antwort="neue_fassung"]')
        tab.warte_auf(f"{zahl} > 0", 15)
        for _ in range(3):
            tab.werte("ladenNachsehen()")
            time.sleep(0.8)
            assert tab.werte(zahl) == 1
        # Kommt das Fenster wieder nach vorn, geht der Kasten weg; der Grund bleibt lesbar.
        tab.werte("window.dispatchEvent(new Event('focus'))")
        tab.warte_auf("document.getElementById('modellfrage').hidden", 8)
        tab.werte("ladenNachsehen()")
        time.sleep(0.5)
        assert tab.werte(zahl) == 1
