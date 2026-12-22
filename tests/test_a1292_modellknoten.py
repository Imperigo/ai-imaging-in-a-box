"""A1292: Der Modell-Knoten sagt in einem Satz, was fehlt und was als Nächstes zu tun ist.

Geprüft wird der Weg des Knotens (``POST``/``GET /knoten/modell-laden``) am echten Server
auf 127.0.0.1. Blender und die IFC-Umgebung sind Stellvertreter-Skripte oder unauffindbar.
"""
from __future__ import annotations

import http.client
import json
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from aiimaging import importeur, modellladen, seams

WURZEL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WURZEL / "oberflaeche"))
import server as flaeche  # noqa: E402

sys.path.remove(str(WURZEL / "oberflaeche"))

IFC = ("ISO-10303-21;\nHEADER;\nFILE_SCHEMA(('IFC4'));\nENDSEC;\nDATA;\n"
       "#1=IFCPROJECT('0YvctVUKr0kugbFTf53O9L',$,'P',$,$,$,$,$,$);\nENDSEC;\n"
       "END-ISO-10303-21;\n").encode()
OBJ = b"v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n"
WEGE = {"haus.obj": (OBJ, "AIIMAGING_BLENDER", "Blender"),
        "haus.ifc": (IFC, "AIIMAGING_IFC_PYTHON", "IFC-Umgebung")}
ABSTURZ = "echo 'Traceback (most recent call last):' >&2; echo \"  File $0\" >&2; exit 1"
#: Ein Blender-Stellvertreter, der seinen Bericht nach ``$2`` schreibt.
BERICHT = "while [ \"$1\" != \"--report\" ]; do shift; done; cat > \"$2\" <<'ENDE'\n%s\nENDE"


def _skript(ordner: Path, rumpf: str) -> str:
    p = ordner / "werkzeug"
    p.write_text("#!/bin/sh\n" + rumpf + "\n", encoding="utf-8")
    p.chmod(0o755)
    return str(p)


@pytest.fixture
def mappen(monkeypatch, tmp_path):
    """Kein Werkzeug auffindbar; die Mappen kommen in einen eigenen Ordner."""
    leer = tmp_path / "leer"
    leer.mkdir()
    ordner = tmp_path / "geheim xyz" / "mappen"
    ordner.mkdir(parents=True)
    monkeypatch.setenv("PATH", f"{leer}")
    monkeypatch.setenv(modellladen.MAPPEN_ORDNER_ENV, str(ordner))
    monkeypatch.delenv("AIIMAGING_BLENDER", raising=False)
    monkeypatch.delenv("AIIMAGING_IFC_PYTHON", raising=False)
    echt = Path.exists

    def exists(pfad, *a, **k):
        s = pfad.as_posix()
        if s == "/opt/blender/blender" or s.endswith(".venv-ifc/bin/python"):
            return False
        return echt(pfad, *a, **k)

    monkeypatch.setattr(Path, "exists", exists)
    return ordner


@pytest.fixture
def dienst(tmp_path):
    s = flaeche.baue_server(anschluss=0, ablage=tmp_path / "ablage")
    faden = threading.Thread(target=s.serve_forever, daemon=True)
    faden.start()
    yield s.server_address[1]
    s.shutdown()
    s.server_close()


def _ruf(anschluss, art, weg, rumpf=None, typ=None):
    c = http.client.HTTPConnection("127.0.0.1", anschluss, timeout=30)
    c.request(art, weg, rumpf, {"Content-Type": typ} if typ else {})
    antwort = c.getresponse()
    daten = json.loads(antwort.read().decode("utf-8"))
    c.close()
    return antwort.status, daten


def _im_knoten_laden(anschluss, name, inhalt) -> dict:
    """Die Datei schicken wie der Browser; zurück kommt, was der Modell-Knoten danach zeigt."""
    rumpf = (f'--grenze\r\nContent-Disposition: form-data; name="datei"; filename="{name}"\r\n'
             "Content-Type: application/octet-stream\r\n\r\n").encode() + inhalt + b"\r\n--grenze--\r\n"
    status, daten = _ruf(anschluss, "POST", "/knoten/modell-laden", rumpf,
                         "multipart/form-data; boundary=grenze")
    assert status == 202, daten
    ende = time.monotonic() + 30
    while time.monotonic() < ende:
        laden = _ruf(anschluss, "GET", "/knoten/modell-laden")[1]["laden"]
        if laden and laden["stand"] != "laeuft":
            return laden
        time.sleep(0.05)
    raise AssertionError("Das Laden wurde nicht fertig.")


def _satz_ist_klartext(satz, *geheim):
    assert "Nächster Schritt: " in satz, satz
    for verboten in ("PATH", "venv", "Traceback", "GPL", "Errno", "AIIMAGING", "Command", "\n",
                     "/opt/", "/home/", "/usr/", "geheim", str(WURZEL), *map(str, geheim)):
        assert verboten not in satz, (verboten, satz)
    # Der einzige Schrägstrich, der bleiben darf, gehört zum Befehl des Installers.
    assert "/" not in satz.replace("./install-linux.sh", ""), satz


# ================================================================ Satz 1 und 2: die acht Fälle

@pytest.mark.parametrize("name", list(WEGE))
@pytest.mark.parametrize("fall", ["fehlt", "ins Leere", "Absturz", "Frist"])
def test_acht_faelle_im_knoten(mappen, dienst, tmp_path, monkeypatch, name, fall):
    inhalt, variable, teil = WEGE[name]
    if fall == "ins Leere":
        monkeypatch.setenv(variable, str(tmp_path / "gibt-es-nicht"))
    elif fall == "Absturz":
        monkeypatch.setenv(variable, _skript(tmp_path, ABSTURZ))
    elif fall == "Frist":
        monkeypatch.setenv(variable, _skript(tmp_path, "exec /bin/sleep 20"))
        echt = seams._default_starte
        monkeypatch.setattr(seams, "_default_starte", lambda cmd, frist: echt(cmd, 1))
    laden = _im_knoten_laden(dienst, name, inhalt)
    satz = laden["satz"]
    assert laden["stand"] == "fehler", laden
    _satz_ist_klartext(satz, tmp_path)
    erwartet = {"fehlt": (teil, "fehlt", "install"), "ins Leere": (teil, "eingestellt", "fehlt"),
                "Absturz": (teil, "gescheitert"), "Frist": ("Zeitlimit",)}[fall]
    for wort in erwartet:
        assert wort in satz, (wort, satz)
    assert list(mappen.iterdir()) == [], "Eine halbe Mappe blieb liegen."


# ================================================================ Satz 4: die Sätze raten richtig

@pytest.mark.parametrize("name", list(WEGE))
def test_falsche_einstellung_raet_nicht_zur_installation(mappen, tmp_path, monkeypatch, name):
    inhalt, variable, _ = WEGE[name]
    monkeypatch.setenv(variable, str(tmp_path / "gibt-es-nicht"))
    satz = modellladen.lade(None, name, inhalt)["satz"]
    assert "ist eingestellt, aber" in satz and "install" not in satz.lower(), satz
    assert "Visbox neu starten" in satz, satz


@pytest.mark.parametrize("name", list(WEGE))
def test_nach_der_installation_kommt_der_neustart(mappen, name):
    satz = modellladen.lade(None, name, WEGE[name][0])["satz"]
    assert satz.index("visbox --nur-bausteine") < satz.index("Visbox neu starten"), satz
    assert satz.index("Visbox neu starten") < satz.index("--selbsttest"), satz


@pytest.mark.parametrize("ausgabe", ["Read prefs: userpref.blend", "Blender 5.2.1", ""])
def test_ohne_bericht_von_blender_kein_zufaelliger_befund(mappen, tmp_path, monkeypatch, ausgabe):
    monkeypatch.setenv("AIIMAGING_BLENDER", _skript(tmp_path, f"echo '{ausgabe}'; exit 1"))
    satz = modellladen.lade(None, "haus.obj", OBJ)["satz"]
    assert "gescheitert" in satz and "Befund" not in satz, satz
    assert not ausgabe or ausgabe not in satz, satz
    _satz_ist_klartext(satz, tmp_path)


@pytest.mark.parametrize("rumpf", ["echo kein-json-xyz", "exit 3",
                                   "echo 'Exception ignored in: <function file.__del__>' >&2; exit 1"])
def test_ohne_bericht_der_ifc_umgebung_kein_zufaelliger_befund(mappen, tmp_path, monkeypatch, rumpf):
    monkeypatch.setenv("AIIMAGING_IFC_PYTHON", _skript(tmp_path, rumpf))
    satz = modellladen.lade(None, "haus.ifc", IFC)["satz"]
    assert "gescheitert" in satz and "Befund" not in satz, satz
    _satz_ist_klartext(satz, tmp_path)


@pytest.mark.parametrize("fehler,bleibt,weg", [
    ("RuntimeError: Error: Cannot open /home/nutzer drei/geheim xyz/Büro haus.obj\nZeile zwei",
     "Cannot open Büro haus.obj", "Zeile zwei"),
    ("Datei '/home/nutzer drei/wand süd.png' fehlt", "Datei wand süd.png fehlt", "drei"),
    ("Datei C:\\Users\\nutzer\\wand.png fehlt", "Datei wand.png fehlt", "Users"),
    ("leere Szene\nbitte prüfen", "leere Szene", "bitte prüfen"),
])
def test_der_grund_ueberlebt_pfad_und_zeilenumbruch(mappen, tmp_path, monkeypatch, fehler,
                                                    bleibt, weg):
    bericht = json.dumps({"status": "error", "error": fehler}, ensure_ascii=False)
    monkeypatch.setenv("PATH", f"{tmp_path / 'leer'}:/usr/bin:/bin")
    monkeypatch.setenv("AIIMAGING_BLENDER", _skript(tmp_path, BERICHT % bericht))
    satz = modellladen.lade(None, "Büro haus.obj", OBJ)["satz"]
    assert satz.startswith(f"Blender konnte Büro haus.obj nicht lesen: {bleibt}"), satz
    assert weg not in satz, satz
    _satz_ist_klartext(satz, tmp_path)


def test_ein_traceback_im_bericht_wird_kein_grund(mappen, tmp_path, monkeypatch):
    fehler = ("RuntimeError: Error: Python: Traceback (most recent call last):\n"
              "  File \"/opt/blender/x.py\", line 3, in execute\n    wert = a[0]\nIndexError: x")
    monkeypatch.setenv("PATH", f"{tmp_path / 'leer'}:/usr/bin:/bin")
    monkeypatch.setenv("AIIMAGING_BLENDER", _skript(tmp_path, BERICHT % json.dumps(
        {"status": "error", "error": fehler})))
    satz = modellladen.lade(None, "haus.obj", OBJ)["satz"]
    assert satz.startswith("Blender konnte haus.obj nicht lesen. Nächster Schritt: "), satz
    _satz_ist_klartext(satz, tmp_path)


def test_ein_programm_das_nicht_startet_heisst_nicht_voller_speicher(mappen, tmp_path, monkeypatch):
    kaputt = tmp_path / "werkzeug"
    kaputt.write_bytes(b"\x7fELF kaputt")
    kaputt.chmod(0o755)
    monkeypatch.setenv("AIIMAGING_BLENDER", str(kaputt))
    satz = modellladen.lade(None, "haus.obj", OBJ)["satz"]
    assert "Blender" in satz and "Platz" not in satz, satz
    _satz_ist_klartext(satz, tmp_path)


# ================================================================ Angriffsliste

def test_umlaut_und_leerzeichen_und_zweites_laden_gelingt(mappen, dienst, tmp_path, monkeypatch):
    name = "Bürohaus Süd.ifc"
    assert _im_knoten_laden(dienst, name, IFC)["stand"] == "fehler"
    assert list(mappen.iterdir()) == []
    rumpf = "echo '{\"glb_path\": \"x\", \"up_axis\": \"Y\"}'"
    monkeypatch.setenv("AIIMAGING_IFC_PYTHON", _skript(tmp_path, rumpf))
    laden = _im_knoten_laden(dienst, name, IFC)
    assert laden["stand"] == "geladen" and laden["mappe"] == "Buerohaus-Sued", laden


@pytest.mark.parametrize("fehler", [
    seams.SeamError("x"), subprocess.TimeoutExpired(["/opt/geheim/blender"], 300),
    PermissionError(13, "Permission denied", "/opt/geheim"),
    UnicodeDecodeError("utf-8", b"\xff", 0, 1, "invalid start byte")])
def test_fehlschlag_in_bestehender_mappe_loescht_dort_nichts(mappen, tmp_path, monkeypatch, fehler):
    monkeypatch.setenv("AIIMAGING_IFC_PYTHON", _skript(
        tmp_path, "echo '{\"glb_path\": \"x\", \"up_axis\": \"Y\"}'"))
    mappe = Path(modellladen.lade(None, "haus.ifc", IFC)["mappe"])
    (mappe / "bilder").mkdir(exist_ok=True)
    (mappe / "bilder" / "eigen.png").write_bytes(b"bild")
    vorher = {p.relative_to(mappe): p.read_bytes() for p in mappe.rglob("*") if p.is_file()}

    def wirft(*a, **k):
        raise fehler

    monkeypatch.setattr(seams, "ifc_zu_glb", wirft)
    ergebnis = modellladen.lade(None, "haus.ifc", IFC + b"\n")
    assert ergebnis["stand"] == "fehler", ergebnis
    _satz_ist_klartext(ergebnis["satz"], tmp_path)
    assert {p.relative_to(mappe): p.read_bytes() for p in mappe.rglob("*") if p.is_file()} == vorher


def test_mappen_ordner_nicht_anlegbar_nennt_keinen_pfad(mappen, tmp_path, monkeypatch):
    datei = tmp_path / "geheim-datei"
    datei.write_text("x")
    monkeypatch.setenv(modellladen.MAPPEN_ORDNER_ENV, str(datei / "mappen"))
    ergebnis = modellladen.lade(None, "haus.obj", OBJ)
    assert ergebnis["stand"] == "fehler", ergebnis
    _satz_ist_klartext(ergebnis["satz"], tmp_path)


def test_keine_zweite_textsammlung():
    """Die Sätze kommen aus :func:`importeur.satz_zum_fehlschlag`, nicht aus ``modellladen``."""
    quelle = (WURZEL / "src" / "aiimaging" / "modellladen.py").read_text(encoding="utf-8")
    assert "importeur.satz_zum_fehlschlag(" in quelle
    assert "Nächster Schritt" not in quelle and "selbsttest" not in quelle
    assert importeur.satz_zum_fehlschlag("haus.glb", OSError(28, "No space left on device"))
