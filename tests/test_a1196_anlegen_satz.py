"""A1196: Fehlt Blender oder die IFC-Umgebung, antwortet «Anlegen» mit einem Satz.

Vorher brach ``POST /api/anlegen`` die Verbindung ab (``SeamError`` blieb ungefangen).
Geprüft wird der echte Server auf 127.0.0.1; Blender und die IFC-Umgebung werden
unauffindbar gemacht bzw. durch Stellvertreter-Skripte ersetzt.
"""
from __future__ import annotations

import http.client
import json
import os
import sys
import threading
from pathlib import Path

import pytest

WURZEL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WURZEL / "oberflaeche"))
import server as flaeche  # noqa: E402

sys.path.remove(str(WURZEL / "oberflaeche"))

IFC = ("ISO-10303-21;\nHEADER;\nFILE_SCHEMA(('IFC4'));\nENDSEC;\nDATA;\n"
       "#1=IFCPROJECT('0YvctVUKr0kugbFTf53O9L',$,'P',$,$,$,$,$,$);\nENDSEC;\n"
       "END-ISO-10303-21;\n")
OBJ = "v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n"


@pytest.fixture
def ohne_werkzeug(monkeypatch, tmp_path):
    """Weder Blender noch IFC-Umgebung sind auffindbar, auch nicht an festen Orten."""
    leer = tmp_path / "leer"
    leer.mkdir()
    monkeypatch.setenv("PATH", str(leer))
    monkeypatch.delenv("AIIMAGING_BLENDER", raising=False)
    monkeypatch.delenv("AIIMAGING_IFC_PYTHON", raising=False)
    echt = Path.exists

    def exists(pfad, *a, **k):
        s = pfad.as_posix()
        if s == "/opt/blender/blender" or s.endswith(".venv-ifc/bin/python"):
            return False
        return echt(pfad, *a, **k)

    monkeypatch.setattr(Path, "exists", exists)


@pytest.fixture
def dienst(tmp_path):
    s = flaeche.baue_server(anschluss=0, ablage=tmp_path / "ablage")
    faden = threading.Thread(target=s.serve_forever, daemon=True)
    faden.start()
    yield s.server_address[1]
    s.shutdown()
    s.server_close()


def _anlegen(anschluss, tmp_path, name, inhalt):
    modell = tmp_path / name
    modell.write_text(inhalt, encoding="utf-8")
    c = http.client.HTTPConnection("127.0.0.1", anschluss, timeout=60)
    c.request("POST", "/api/anlegen",
              json.dumps({"ordner": str(tmp_path / "mappe"), "modell": str(modell)}),
              {"Content-Type": "application/json"})
    antwort = c.getresponse()
    daten = json.loads(antwort.read().decode("utf-8"))
    c.close()
    return antwort.status, daten


def _seite_lebt(anschluss):
    c = http.client.HTTPConnection("127.0.0.1", anschluss, timeout=30)
    c.request("GET", "/")
    status = c.getresponse().status
    c.close()
    return status == 200


def _satz_ist_sauber(satz, tmp_path):
    assert "Nächster Schritt" in satz, satz
    assert "visbox --selbsttest" in satz, satz
    for verboten in ("Traceback", "503", str(tmp_path), str(WURZEL), "/opt/", "/home/", "\n"):
        assert verboten not in satz, satz


def _stellvertreter(tmp_path, name, rumpf):
    p = tmp_path / name
    p.write_text("#!/bin/sh\n" + rumpf + "\n", encoding="utf-8")
    p.chmod(0o755)
    return str(p)


def test_ohne_blender_ein_satz_statt_abbruch(ohne_werkzeug, dienst, tmp_path):
    status, daten = _anlegen(dienst, tmp_path, "haus.obj", OBJ)
    assert status == 400, daten
    assert "Blender" in daten["fehler"]
    _satz_ist_sauber(daten["fehler"], tmp_path)
    assert _seite_lebt(dienst)


def test_ohne_ifc_umgebung_ein_satz(ohne_werkzeug, dienst, tmp_path, monkeypatch):
    monkeypatch.setenv("AIIMAGING_BLENDER", _stellvertreter(tmp_path, "blender", "exit 0"))
    status, daten = _anlegen(dienst, tmp_path, "haus.ifc", IFC)
    assert status == 400, daten
    assert "IFC" in daten["fehler"]
    _satz_ist_sauber(daten["fehler"], tmp_path)
    assert _seite_lebt(dienst)


@pytest.mark.parametrize("name,inhalt,variable,teil", [
    ("haus.obj", OBJ, "AIIMAGING_BLENDER", "Blender"),
    ("haus.ifc", IFC, "AIIMAGING_IFC_PYTHON", "IFC"),
])
def test_eingestellter_pfad_ins_leere(ohne_werkzeug, dienst, tmp_path, monkeypatch,
                                      name, inhalt, variable, teil):
    monkeypatch.setenv(variable, str(tmp_path / "gibt-es-nicht"))
    status, daten = _anlegen(dienst, tmp_path, name, inhalt)
    assert status == 400, daten
    assert teil in daten["fehler"] and "fehlt" in daten["fehler"], daten
    _satz_ist_sauber(daten["fehler"], tmp_path)


@pytest.mark.parametrize("name,inhalt,variable,teil", [
    ("haus.obj", OBJ, "AIIMAGING_BLENDER", "Blender"),
    ("haus.ifc", IFC, "AIIMAGING_IFC_PYTHON", "IFC"),
])
def test_gescheiterter_lauf_ohne_pfad_und_traceback(ohne_werkzeug, dienst, tmp_path,
                                                    monkeypatch, name, inhalt, variable, teil):
    rumpf = "echo 'Traceback (most recent call last):' >&2; echo \"  File $0\" >&2; exit 1"
    monkeypatch.setenv(variable, _stellvertreter(tmp_path, "werkzeug", rumpf))
    status, daten = _anlegen(dienst, tmp_path, name, inhalt)
    assert status == 400, daten
    assert teil in daten["fehler"] and "gescheitert" in daten["fehler"], daten
    _satz_ist_sauber(daten["fehler"], tmp_path)
    assert _seite_lebt(dienst)


def test_die_diagnose_aus_dem_bericht_bleibt(ohne_werkzeug, dienst, tmp_path, monkeypatch):
    rumpf = "echo '{\"error\": \"Unable to parse IFC SPF header\"}'; exit 1"
    monkeypatch.setenv("AIIMAGING_IFC_PYTHON", _stellvertreter(tmp_path, "py", rumpf))
    status, daten = _anlegen(dienst, tmp_path, "haus.ifc", IFC)
    assert status == 400 and "Unable to parse IFC SPF header" in daten["fehler"], daten
    _satz_ist_sauber(daten["fehler"], tmp_path)


def test_ifc_anlegen_braucht_kein_blender(ohne_werkzeug, dienst, tmp_path, monkeypatch):
    """Der IFC-Weg ruft nur die IFC-Umgebung: ohne Blender gelingt er wie bisher."""
    rumpf = "echo '{\"glb_path\": \"x\", \"up_axis\": \"Y\"}'"
    monkeypatch.setenv("AIIMAGING_IFC_PYTHON", _stellvertreter(tmp_path, "py", rumpf))
    status, daten = _anlegen(dienst, tmp_path, "haus.ifc", IFC)
    assert status == 200 and daten["angelegt"] is True, daten
    assert daten["import"]["status"] == "ok", daten


def test_ein_sauberer_satz_aus_dem_blender_bericht_bleibt(ohne_werkzeug, dienst, tmp_path,
                                                          monkeypatch):
    rumpf = ("while [ \"$1\" != \"--report\" ]; do shift; done; "
             "echo '{\"status\": \"fehler\", \"error\": \"leere Szene\"}' > \"$2\"")
    monkeypatch.setenv("AIIMAGING_BLENDER", _stellvertreter(tmp_path, "blender", rumpf))
    status, daten = _anlegen(dienst, tmp_path, "haus.obj", OBJ)
    assert status == 400, daten
    assert daten["fehler"] == "Blender konnte haus.obj nicht lesen: leere Szene"


@pytest.mark.parametrize("feld,wert", [("modell", 5), ("ordner", 7), ("einstellungen", "x"),
                                       ("modell", "a\u0000.obj")])
def test_falscher_feldtyp_bekommt_einen_satz(dienst, tmp_path, feld, wert):
    """Gegenprobe A1196: falsch getippte Felder liessen die Verbindung fallen."""
    modell = tmp_path / "haus.obj"
    modell.write_text(OBJ, encoding="utf-8")
    wunsch = {"ordner": str(tmp_path / "mappe"), "modell": str(modell), feld: wert}
    c = http.client.HTTPConnection("127.0.0.1", dienst, timeout=30)
    c.request("POST", "/api/anlegen", json.dumps(wunsch), {"Content-Type": "application/json"})
    antwort = c.getresponse()
    daten = json.loads(antwort.read().decode("utf-8"))
    c.close()
    assert antwort.status == 400 and feld in daten["fehler"].lower(), daten
    assert not (tmp_path / "mappe").exists()
