"""«An Visbox senden» aus Archicad: das Skript gegen den echten ``server.py``.

Archicad selbst ist hier eine Attrappe seiner JSON-Schnittstelle: Sie nimmt dieselbe Hülle an und
schreibt eine synthetische Datei (Regel 3). Dass das echte Archicad so antwortet, belegt sie nicht.
"""
from __future__ import annotations

import importlib.util
import json
import os
import stat
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from aiimaging import projekt
from test_a0851_klick_zum_bild import _Flaeche, server_modul  # noqa: F401
from test_modell_laden import IfcAttrappe, _ifc_bytes

SKRIPT = Path(__file__).parents[1] / "integrations" / "archicad" / "an_visbox_senden.py"


@pytest.fixture(scope="module")
def senden():
    spec = importlib.util.spec_from_file_location("an_visbox_senden", SKRIPT)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


class _Archicad:
    def __init__(self, ifc: bytes):
        self.projekt = {"isUntitled": False, "projectName": "Haus am See"}
        self.inhalt, self.befehle, self.ablehnen = ifc, [], None
        aussen = self

        class Antwort(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_POST(self):
                d = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                assert d["command"] == "API.ExecuteAddOnCommand"
                assert d["parameters"]["addOnCommandId"]["commandNamespace"] == "TapirCommand"
                name = d["parameters"]["addOnCommandId"]["commandName"]
                mit = d["parameters"]["addOnCommandParameters"]
                aussen.befehle.append((name, mit))
                inhalt = aussen.projekt if name == "GetProjectInfo" else {"success": True}
                if name == "IFCFileOperation":
                    if aussen.ablehnen:
                        inhalt = {"success": False, "error": {"message": aussen.ablehnen}}
                    elif aussen.inhalt is not None:
                        Path(mit["ifcFilePath"]).write_bytes(aussen.inhalt)
                rumpf = json.dumps({"succeeded": True,
                                    "result": {"addOnCommandResponse": inhalt}}).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(rumpf)))
                self.end_headers()
                self.wfile.write(rumpf)

        self.server = HTTPServer(("127.0.0.1", 0), Antwort)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()


@pytest.fixture
def archicad(tmp_path):
    a = _Archicad(_ifc_bytes(tmp_path))
    yield a
    a.server.shutdown()
    a.server.server_close()


@pytest.fixture
def lage(server_modul, tmp_path, monkeypatch):  # noqa: F811
    """Eine laufende Visbox. Nur Umwandlung und Raumleser der IFC sind Attrappen (kein .venv-ifc)."""
    IfcAttrappe(monkeypatch)
    ort = tmp_path / "mappen"
    ort.mkdir()
    with _Flaeche(server_modul, ort / "Start") as adresse:
        yield adresse.rstrip("/"), ort


def _nie(_offen):
    raise AssertionError("hier gibt es nichts zu fragen")


def _fassung(mappe) -> int:
    return projekt.modellfassung(projekt.oeffne(mappe)["projekt"])


def test_das_projekt_kommt_als_mappe_an_und_die_ifc_bleibt_nicht_liegen(senden, archicad, lage):
    adresse, ort = lage
    laden = senden.uebertrage(archicad.port, senden.Visbox(adresse), _nie)
    assert laden["stand"] == "geladen" and laden["mappe"] == "Haus-am-See"
    assert _fassung(ort / "Haus-am-See") == 1
    name, mit = archicad.befehle[-1]
    assert name == "IFCFileOperation" and mit["method"] == "save"
    assert Path(mit["ifcFilePath"]).name == "Haus am See.ifc"
    assert not Path(mit["ifcFilePath"]).parent.exists()


@pytest.mark.parametrize("antwort, mappen, fassung", [
    ("neue_fassung", {"Haus-am-See"}, 2), ("neue_mappe", {"Haus-am-See", "Haus-am-See-2"}, 1),
    ("nichts", {"Haus-am-See"}, 1)])
def test_geaendertes_modell_wird_gefragt(senden, archicad, lage, antwort, mappen, fassung):
    adresse, ort = lage
    visbox = senden.Visbox(adresse)
    senden.uebertrage(archicad.port, visbox, _nie)
    archicad.inhalt += b"/* Fenster versetzt */\n"
    gefragt = []
    laden = senden.uebertrage(archicad.port, visbox, lambda o: gefragt.append(o) or antwort)
    assert [o["mappe"] for o in gefragt] == ["Haus-am-See"] and gefragt[0]["fassung"] == 2
    assert (laden is None) == (antwort == "nichts")
    assert {m.name for m in ort.iterdir() if m.name.startswith("Haus")} == mappen
    assert _fassung(ort / "Haus-am-See") == fassung


@pytest.mark.parametrize("inhalt", [None, b"", b"kein IFC"])
def test_ohne_lesbare_ifc_wird_nichts_gesendet(senden, archicad, lage, inhalt):
    adresse, ort = lage
    archicad.inhalt = inhalt
    with pytest.raises(senden.SendeFehler, match="Gesendet ist nichts"):
        senden.uebertrage(archicad.port, senden.Visbox(adresse), _nie)
    assert not (ort / "Haus-am-See").exists()


def test_der_grund_von_archicad_steht_im_satz(senden, archicad, lage):
    archicad.ablehnen = "Kein Übersetzer"
    with pytest.raises(senden.SendeFehler, match="Kein Übersetzer"):
        senden.uebertrage(archicad.port, senden.Visbox(lage[0]), _nie)


def test_ohne_visbox_exportiert_archicad_nicht(senden, archicad):
    with pytest.raises(senden.SendeFehler, match="nicht erreichbar"):
        senden.uebertrage(archicad.port, senden.Visbox("http://127.0.0.1:9"), _nie)
    assert archicad.befehle == []


def test_name_der_ifc(senden):
    name = senden.dateiname
    assert name({"projectName": "Bürohaus.pln"}) == "Bürohaus.ifc"
    assert name({"projectName": 'a/b"c\r\nd'}) == "a_b_c__d.ifc"
    for ohne in ({"isUntitled": True, "projectName": "x"}, {"projectName": " "}, {}):
        with pytest.raises(senden.SendeFehler):
            name(ohne)


def test_kennwort_geht_nie_offen_zu_einem_anderen_rechner(senden):
    for gut in ("https://rechner.example:8443/", "http://127.0.0.1:8731", "http://localhost:8731"):
        assert senden.pruefe_adresse(gut) == gut.rstrip("/")
    for schlecht in ("http://192.0.2.7:8731", "http://127.0.0.1.example.com", "rechner:8443",
                     "https://wer:was@rechner", "https://rechner/knoten", "https://rechner:x", ""):
        with pytest.raises(senden.SendeFehler):
            senden.pruefe_adresse(schlecht)


def test_anmeldung_wird_verlangt_und_gilt(server_modul, senden, tmp_path):  # noqa: F811
    server = server_modul.baue_server(ordner=str(tmp_path / "Start"), anschluss=0, kennwort="geheim")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    adresse = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        for kennwort in (None, "falsch"):
            with pytest.raises(senden.NichtAngemeldet):
                senden.Visbox(adresse, kennwort=kennwort).pruefe()
        senden.Visbox(adresse, kennwort="geheim").pruefe()
    finally:
        server.shutdown()
        server.server_close()


def test_zahl_wird_gegen_kennwort_getauscht_und_nur_fuer_mich_lesbar_gemerkt(
        server_modul, senden, tmp_path):  # noqa: F811
    from aiimaging import kopplung
    server = server_modul.baue_server(ordner=str(tmp_path / "Start"), anschluss=0, kennwort="geheim")
    offen = kopplung.eroeffne()
    server.RequestHandlerClass.kopplung_offen = offen
    threading.Thread(target=server.serve_forever, daemon=True).start()
    visbox = senden.Visbox(f"http://127.0.0.1:{server.server_address[1]}")
    try:
        gemerkt = visbox.verbinde(f" {offen.pin} ")
    finally:
        server.shutdown()
        server.server_close()
    assert gemerkt["kennwort"] == "geheim" and gemerkt["benutzer"] == "visbox"
    datei = tmp_path / "neu" / "archicad.json"
    senden.merke_einstellungen(gemerkt, datei)
    assert senden.lies_einstellungen(datei) == gemerkt
    if os.name == "posix":
        assert stat.S_IMODE(datei.stat().st_mode) == 0o600
