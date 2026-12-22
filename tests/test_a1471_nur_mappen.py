"""Ein gekoppeltes Gerät liest und schreibt nur in bekannten Mappen, am Rechner bleibt alles offen (A1471).

Gefragt wird der echte Server aus ``baue_server`` auf 127.0.0.1. Ein Gerät ist, wer über eine
Weiterleitung kommt (Tailscale Serve) oder über den verschlüsselten Zuhörer im Heimnetz.
"""
from __future__ import annotations

import base64
import contextlib
import http.client
import inspect
import json
import shutil
import socket
import ssl
import stat
import subprocess
import sys
import threading
import time
import urllib.parse
from pathlib import Path

import pytest

WURZEL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WURZEL / "src"))

from aiimaging import heimnetz, kette, knotenweg, modellladen, projekt  # noqa: E402

KENNWORT = "kennwort-der-probe"
UEBER_TAILSCALE = {"X-Forwarded-For": "192.0.2.7"}
PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5E"
                       "rkJggg==")


@pytest.fixture(scope="module")
def modul():
    sys.path.insert(0, str(WURZEL / "oberflaeche"))
    try:
        import server
        return server
    finally:
        sys.path.remove(str(WURZEL / "oberflaeche"))


def _mappe(ordner: Path) -> Path:
    ordner.mkdir(parents=True)
    (ordner / "modell.glb").write_bytes(b"synthetisch")
    p = projekt.neu(ordner, ordner / "modell.glb")
    p["import"] = {"glb": "modell.glb"}
    projekt.speichere(p, ordner)
    (ordner / "bild.png").write_bytes(PNG)
    return ordner


@pytest.fixture
def platte(tmp_path, monkeypatch):
    """``mappen/Haus`` (offen) und ``mappen/Hof`` sind bekannt; ``privat/`` geht kein Gerät etwas an."""
    monkeypatch.setenv(modellladen.MAPPEN_ORDNER_ENV, str(tmp_path / "leer"))
    _mappe(tmp_path / "mappen" / "Haus")
    _mappe(tmp_path / "mappen" / "Hof")
    _mappe(tmp_path / "privat" / "Fremd")
    (tmp_path / "privat" / "bild.png").write_bytes(PNG)
    return tmp_path


class _Dienst:
    def __init__(self, modul, server, koepfe, kontext=None):
        self.modul, self.server, self.koepfe, self.kontext = modul, server, koepfe, kontext

    def frage(self, methode, weg, wunsch=None, /, *, frist=10, **mehr):
        wer = base64.b64encode(f"{self.modul.BENUTZER}:{KENNWORT}".encode()).decode()
        anschluss = self.server.server_address[1]
        leitung = (http.client.HTTPConnection("127.0.0.1", anschluss, timeout=frist)
                   if self.kontext is None else
                   http.client.HTTPSConnection("127.0.0.1", anschluss, timeout=frist, context=self.kontext))
        if methode == "GET" and mehr:
            weg += "?" + urllib.parse.urlencode(mehr)
        try:
            leitung.request(methode, weg, headers={"Authorization": f"Basic {wer}", **self.koepfe},
                            body=None if wunsch is None else json.dumps(wunsch))
            antwort = leitung.getresponse()
            return antwort.status, antwort.read()
        finally:
            leitung.close()


@contextlib.contextmanager
def _dienst(modul, ordner, koepfe, zertifikat=None):
    haupt = modul.baue_server(anschluss=0, kennwort=KENNWORT, ordner=ordner)
    laufend, kontext = [haupt], None
    if zertifikat:
        laufend.append(modul.baue_heimnetz_server(haupt, adresse="127.0.0.1", anschluss=0,
                                                  zertifikat=zertifikat[0], schluessel=zertifikat[1]))
        kontext = ssl.create_default_context()
        kontext.check_hostname, kontext.verify_mode = False, ssl.CERT_NONE
    for s in laufend:
        threading.Thread(target=s.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
    try:
        yield _Dienst(modul, laufend[-1], koepfe, kontext)
    finally:
        for s in laufend:
            s.shutdown()
            s.server_close()


@pytest.fixture(params=["tailscale", "heimnetz"])
def geraet(request, modul, platte, tmp_path_factory):
    zertifikat = None
    if request.param == "heimnetz":
        if shutil.which("openssl") is None:
            pytest.skip("openssl fehlt hier")
        zertifikat = heimnetz.zertifikat(tmp_path_factory.mktemp("dienst"), "Visbox")[:2]
    koepfe = UEBER_TAILSCALE if request.param == "tailscale" else {}
    with _dienst(modul, platte / "mappen" / "Haus", koepfe, zertifikat) as d:
        yield d


@pytest.fixture
def rechner(modul, platte):
    with _dienst(modul, platte / "mappen" / "Haus", {}) as d:
        yield d


#: Jeder Weg, der einen Ordner aus der Anfrage nimmt.
LESEWEGE = ("/api/projekt", "/api/warteschlange", "/api/bericht", "/bild", "/knoten/mappe",
            "/knoten/standpunkte", "/knoten/graph", "/knoten/skizze", "/knoten/modell.glb")
SCHREIBWEGE = {
    "/api/anlegen": {"modell": "haus.glb"},
    "/api/einstellungen": {"einstellungen": {"prompt": "Abendlicht"}},
    "/api/skizze": {"png_base64": base64.b64encode(PNG).decode()},
    "/api/benennen": {"bild": "bild.png", "titel": "Neu"},
    "/api/rechne": {},
    "/api/rechne-skizze": {"skizze": "bild.png"},
    "/api/assistent": {"nachricht": "Hallo"},
    "/api/assistent/anwenden": {"vorschlag": {"einstellungen": {"prompt": "Abendlicht"}}},
}


def _stand(ordner: Path) -> dict:
    return {str(p.relative_to(ordner)): p.read_bytes() for p in sorted(ordner.rglob("*")) if p.is_file()}


def _nein(antwort) -> str:
    code, roh = antwort
    assert code == 404, (code, roh[:200])
    return json.loads(roh)["fehler"]


# ================================================================== 1 · nur bekannte Mappen

def test_die_liste_der_wege_ist_vollstaendig(modul):
    """Kommt ein Weg dazu, gehört er in die Liste oben, wenn er einen Ordner aus der Anfrage nimmt."""
    ohne = {modul.WEG_VERBINDEN, modul.WEG_ABBRECHEN, modul.WEG_KOPPLUNG, modul.WEG_KOPPLUNG_ANFORDERN}
    assert set(modul.WEGTAFEL) == set(SCHREIBWEGE) | ohne


@pytest.mark.parametrize("weg", LESEWEGE)
def test_lesen_ausserhalb_ist_abgelehnt_und_verraet_nichts(geraet, platte, weg):
    """Ob dort eine Mappe, ein Ordner mit Bild oder nichts liegt: dieselbe Antwort, ohne den Pfad."""
    saetze = {_nein(geraet.frage("GET", weg, ordner=str(platte / wo), name="bild.png"))
              for wo in ("privat/Fremd", "privat", "gibt/es/nicht", "privat/bild.png")}
    assert len(saetze) == 1
    assert "privat" not in saetze.pop()


@pytest.mark.parametrize("weg", SCHREIBWEGE)
def test_schreiben_ausserhalb_ist_abgelehnt_und_aendert_nichts(geraet, platte, weg):
    vorher = _stand(platte)
    saetze = {_nein(geraet.frage("POST", weg, {**SCHREIBWEGE[weg], "ordner": str(platte / wo)}))
              for wo in ("privat/Fremd", "privat", "gibt/es/nicht")}
    assert len(saetze) == 1 and "privat" not in saetze.pop()
    assert _stand(platte) == vorher
    assert not (platte / "gibt").exists()


@pytest.mark.parametrize("ordner", [["x"], {"a": 1}, 7, "a\0b", "x" * 5000, "~", ".", "/"])
def test_was_kein_ordner_ist_wird_gleich_abgelehnt(geraet, ordner):
    _nein(geraet.frage("POST", "/api/benennen", {"ordner": ordner, "bild": "bild.png", "titel": "x"}))


def test_in_bekannten_mappen_arbeitet_das_geraet_weiter(geraet, platte):
    for name in ("Haus", "Hof"):
        ordner = str(platte / "mappen" / name)
        assert geraet.frage("GET", "/api/projekt", ordner=ordner)[0] == 200
        assert geraet.frage("GET", "/bild", ordner=ordner, name="bild.png") == (200, PNG)
        assert geraet.frage("GET", "/knoten/modell.glb", ordner=ordner) == (200, b"synthetisch")
        code, roh = geraet.frage("POST", "/api/skizze", {**SCHREIBWEGE["/api/skizze"], "ordner": ordner})
        assert code == 200 and (platte / "mappen" / name / json.loads(roh)["skizze"]).read_bytes() == PNG
    assert geraet.frage("GET", "/api/projekt")[0] == 200            # ohne Angabe die offene


def test_ein_geraet_nennt_kein_modell_ausserhalb_der_mappe(geraet, platte):
    """``modell`` ist auch ein Pfad: Sonst käme eine fremde Datei über das Anlegen herein."""
    haus = str(platte / "mappen" / "Haus")
    for modell in (platte / "privat" / "Fremd" / "modell.glb", platte / "gibt-es-nicht.glb"):
        _nein(geraet.frage("POST", "/api/anlegen", {"ordner": haus, "modell": str(modell)}))


@pytest.mark.parametrize("feld", sorted({f for felder in kette.EINGABEDATEIEN.values() for f in felder}))
@pytest.mark.parametrize("weg", ["/api/einstellungen", "/api/rechne"])
def test_ein_geraet_setzt_keinen_pfad_in_die_einstellungen(geraet, platte, weg, feld):
    """Ob die Datei da ist, verriet sonst der Laufstand; gelesen wurde sie auch."""
    haus = platte / "mappen" / "Haus"
    vorher = _stand(haus)
    # Auch keine Datei in der Mappe: Zwei der Felder sind JSON und nennen selbst wieder Dateien.
    for wo in (str(platte / "privat" / "bild.png"), str(platte / "gibt-es-nicht"), "../../privat/bild.png", 7,
               str(haus / "bild.png"), ""):
        _nein(geraet.frage("POST", weg, {"ordner": str(haus), "einstellungen": {feld: wo}}))
    assert _stand(haus) == vorher


def test_kein_pfadfeld_der_kette_fehlt_in_der_liste(modul):
    """Heisst ein Feld nach einer Datei, gehört es in die Liste der Kette und damit in die Sperre."""
    felder = set(inspect.signature(kette.baue_kette).parameters)
    namen = {f for f in felder if f.endswith(("_path", "_ply", "_hdr", "_json", "_png", "_datei", "_pfad"))}
    assert namen and namen <= set(modul.PFAD_EINSTELLUNGEN)


def _auftrag(dienst, szene):
    grenze = "grenze"
    rumpf = "".join(f'--{grenze}\r\nContent-Disposition: form-data; name="{n}"; filename="{d}"\r\n\r\n{i}\r\n'
                    for n, d, i in (("scene", "s.json", json.dumps(szene)), ("model", "haus.glb", "glTF")))
    wer = base64.b64encode(f"{dienst.modul.BENUTZER}:{KENNWORT}".encode()).decode()
    art = http.client.HTTPConnection if dienst.kontext is None else http.client.HTTPSConnection
    mehr = {} if dienst.kontext is None else {"context": dienst.kontext}
    leitung = art("127.0.0.1", dienst.server.server_address[1], timeout=10, **mehr)
    try:
        leitung.request("POST", "/bruecke/jobs", (rumpf + f"--{grenze}--\r\n").encode(), {
            "Authorization": f"Basic {wer}", "Content-Type": f"multipart/form-data; boundary={grenze}",
            **dienst.koepfe})
        antwort = leitung.getresponse()
        return antwort.status, antwort.read()
    finally:
        leitung.close()


@pytest.mark.parametrize("feld", ["ply", "verortung"])
def test_ein_auftrag_nennt_keine_umgebung_von_draussen(geraet, platte, feld):
    haus = platte / "mappen" / "Haus"
    vorher = _stand(platte)
    for wo in (platte / "privat" / "bild.png", platte / "gibt-es-nicht.ply"):
        _nein(_auftrag(geraet, {"context": {"kind": "splat", "ply": str(haus / "s.ply"), feld: str(wo)}}))
    assert _stand(platte) == vorher
    code, roh = _auftrag(geraet, {"context": {"kind": "splat", "ply": str(haus / "s.ply")}})
    assert "bekannten Mappe" not in roh.decode()
    geraet.server.RequestHandlerClass.ablage = platte / "ablage"        # --auftragsablage, wie im Dienst
    (platte / "ablage").mkdir()
    code, roh = _auftrag(geraet, {"context": {"kind": "splat", "ply": str(platte / "ablage" / "s.ply")}})
    assert "bekannten Mappe" not in roh.decode()


@pytest.mark.parametrize("name", [
    "../../privat/Neu", "/tmp/Neu", "a/b", "..", " .. ", ".", "a\\b", "..\\Neu", "C:Neu", "a\nb", "a\0b",
    "x" * 101, ["../../privat/Neu"]])
def test_der_name_einer_kamera_ist_kein_pfad(geraet, platte, name):
    """Der Abholer macht daraus den Ordner der Bilder. Mit «../» schrieb er neben die Mappen."""
    vorher = _stand(platte)
    kamera = {"name": name, "position": [9, 9, 2], "target": [0, 0, 1], "fov": 50}
    code, roh = _auftrag(geraet, {"cameras": [{**kamera, "name": "Süd"}, kamera]})
    assert code == 400 and "Kamera" in json.loads(roh)["fehler"] and "privat" not in roh.decode()
    assert _stand(platte) == vorher


@pytest.mark.parametrize("name", ["Süd-West 2 (Abend)", "Süd: Hof", "v1.2", "", None])
def test_ein_gewoehnlicher_kameraname_geht_durch(geraet, name):
    code, roh = _auftrag(geraet, {"cameras": [{"name": name}]})
    assert "Name einer Kamera" not in roh.decode() and "Der Name der" not in roh.decode()


@pytest.mark.parametrize("name", ["A: Eingang", "Hof\u00a0Ost", "Hof \U0001F468\u200d\U0001F469\u200d\U0001F467",
                                  "Zu\u0308rich", "x" * 100])
def test_auch_diese_namen_gehen_durch(geraet, name):
    """Laufwerk nur ohne Leerzeichen, geschütztes Leerzeichen, zusammengesetztes Emoji (B1)."""
    code, roh = _auftrag(geraet, {"cameras": [{"name": name}]})
    assert "Name der" not in roh.decode() and "Name einer Kamera" not in roh.decode()


@pytest.mark.parametrize("name, grund", [
    ("a/b", "Schrägstrich"), ("a\\b", "Schrägstrich"), ("a\nb", "Steuerzeichen"), ("..", "Punkten"),
    ("C:Neu", "Laufwerk"), ("x" * 101, "zu lang"), pytest.param("\U0001F468" * 60, "zu lang", id="viele Emojis"), ("a\ud800b", "Steuerzeichen")])
def test_der_satz_nennt_den_wirklichen_grund_und_die_kamera(geraet, name, grund):
    code, roh = _auftrag(geraet, {"cameras": [{"name": "Süd"}, {"name": name}]})
    satz = json.loads(roh)["fehler"]
    assert code == 400 and grund in satz and "der 2. Kamera" in satz, satz


def test_mehrere_ordner_zugleich_helfen_nicht(geraet, platte):
    haus, fremd = str(platte / "mappen" / "Haus"), str(platte / "privat" / "Fremd")
    for paar in ((haus, fremd), (fremd, haus)):
        frage = urllib.parse.urlencode([("ordner", o) for o in paar] + [("name", "bild.png")])
        _nein(geraet.frage("GET", f"/bild?{frage}"))


def test_auch_der_graph_nimmt_keinen_fremden_ordner(geraet, platte):
    vorher = _stand(platte)
    frage = urllib.parse.urlencode({"ordner": str(platte / "privat" / "Fremd")})
    _nein(geraet.frage("POST", f"/knoten/graph?{frage}", {"graphen": []}))
    assert _stand(platte) == vorher


def test_die_mappen_im_ordner_fuer_neue_mappen_sind_bekannt(geraet, platte):
    """Dorthin legt «Datei laden …», was ein Gerät ohne offene Mappe lädt."""
    neu = _mappe(platte / "leer" / "Neu")
    assert geraet.frage("GET", "/api/projekt", ordner=str(neu))[0] == 200


# ================================================================== 2 · Verweise und «..»

def test_punkte_und_verweise_fuehren_nicht_hinaus(geraet, platte):
    haus, fremd = platte / "mappen" / "Haus", platte / "privat" / "Fremd"
    (haus / "tuer").symlink_to(fremd, target_is_directory=True)
    (haus / "verweis.png").symlink_to(platte / "privat" / "bild.png")
    for ordner in (haus / ".." / ".." / "privat" / "Fremd", haus / "tuer", haus / "tuer" / "..", haus / ".."):
        _nein(geraet.frage("GET", "/bild", ordner=str(ordner), name="bild.png"))
    for name in ("verweis.png", "tuer/bild.png", "../Hof/bild.png", str(fremd / "bild.png")):
        _nein(geraet.frage("GET", "/bild", ordner=str(haus), name=name))


def test_ein_umweg_zur_bekannten_mappe_macht_ihre_nachbarn_nicht_bekannt(geraet, platte):
    """Die offene Mappe macht ihre Nachbarn bekannt. Es zählt, wo sie liegt, nicht der genannte Umweg."""
    fremd = platte / "privat" / "Fremd"
    (platte / "privat" / "umweg").symlink_to(platte / "mappen" / "Hof", target_is_directory=True)
    code, roh = geraet.frage("GET", "/api/projekt", ordner=str(platte / "privat" / "umweg"))
    assert code == 200 and json.loads(roh)["ordner"] == str(platte / "mappen" / "Hof")
    _nein(geraet.frage("GET", "/api/projekt", ordner=str(fremd)))


def test_auch_beim_schreiben_zaehlt_wo_die_mappe_liegt(geraet, platte, monkeypatch):
    """Der Weg bekommt den Ort der Mappe, nicht den genannten Umweg."""
    umweg, hof, bekommen = platte / "umweg", platte / "mappen" / "Hof", []
    umweg.symlink_to(hof, target_is_directory=True)

    def merke(anfrage, wunsch):
        bekommen.append(wunsch["ordner"])
        anfrage._sende({})

    monkeypatch.setattr(geraet.modul.Flaeche, "_benennen", merke)
    assert geraet.frage("POST", "/api/benennen", {"ordner": str(umweg)})[0] == 200
    assert bekommen == [str(hof)]


def test_ein_modell_das_die_mappe_selbst_draussen_nennt_geht_wie_bisher(geraet, platte):
    """Eine glb wird beim Anlegen am Rechner nicht kopiert. Das ist der Normalfall, keine Lücke."""
    haus = platte / "mappen" / "Haus"
    (platte / "modelle").mkdir()
    (platte / "modelle" / "aussen.glb").write_bytes(b"von aussen")
    p = projekt.oeffne(haus)["projekt"]
    p["import"] = {"glb": str(platte / "modelle" / "aussen.glb")}
    projekt.speichere(p, haus)
    assert geraet.frage("GET", "/knoten/modell.glb", ordner=str(haus)) == (200, b"von aussen")


@pytest.mark.parametrize("weg, mehr", [("/knoten/modell.glb", {}),
                                       ("/knoten/mappe-datei", {"weg": "modell.glb"})])
def test_ein_modell_das_ausserhalb_liegt_geht_nicht_hinaus(geraet, platte, weg, mehr):
    haus = platte / "mappen" / "Haus"
    (haus / "modell.glb").rename(platte / "privat" / "geheim.glb")
    (haus / "modell.glb").symlink_to(platte / "privat" / "geheim.glb")
    assert "ausserhalb" in _nein(geraet.frage("GET", weg, None, mappe="Haus", **mehr))


def test_am_rechner_gelten_verweise_wie_bisher(rechner, platte):
    haus, hof = platte / "mappen" / "Haus", platte / "mappen" / "Hof"
    (haus / "modell.glb").rename(platte / "privat" / "aussen.glb")
    (haus / "modell.glb").symlink_to(platte / "privat" / "aussen.glb")
    assert rechner.frage("GET", "/knoten/modell.glb", mappe="Haus") == (200, b"synthetisch")
    (hof / projekt.PROJEKTDATEI).rename(platte / "privat" / "p.json")
    (hof / projekt.PROJEKTDATEI).symlink_to(platte / "privat" / "p.json")
    assert rechner.frage("GET", "/knoten/graph", mappe="Hof")[0] == 200


@pytest.mark.parametrize("datei", [projekt.PROJEKTDATEI, knotenweg.GRAPH_DATEI])
def test_eine_mappe_deren_datei_hinausfuehrt_ist_keine(geraet, platte, datei):
    hof = platte / "mappen" / "Hof"
    fremd = platte / "privat" / "Fremd" / datei
    if not fremd.exists():
        fremd.write_text("{}", encoding="utf-8")
    (hof / datei).unlink(missing_ok=True)
    (hof / datei).symlink_to(fremd)
    _nein(geraet.frage("GET", "/knoten/graph", ordner=str(hof)))
    _nein(geraet.frage("GET", "/knoten/graph", mappe="Hof"))


# ================================================================== 3 · am Rechner selbst

def test_am_rechner_oeffnet_die_flaeche_jede_mappe(rechner, platte):
    fremd = platte / "privat" / "Fremd"
    for ordner in (fremd, platte / "mappen" / ".." / "privat" / "Fremd"):
        assert rechner.frage("GET", "/bild", ordner=str(ordner), name="bild.png") == (200, PNG)
        code, roh = rechner.frage("GET", "/api/projekt", ordner=str(ordner))
        assert code == 200 and json.loads(roh)["ordner"] == str(ordner)
    code, roh = rechner.frage("POST", "/api/benennen", {"ordner": str(fremd), "bild": "nie.png", "titel": "x"})
    assert code == 400 and "nie.png" in roh.decode()                # die Bibliothek hat die Mappe geöffnet


def test_was_am_rechner_offen_ist_sieht_danach_auch_das_geraet(rechner, platte):
    fremd = platte / "privat" / "Fremd"
    geraet = _Dienst(rechner.modul, rechner.server, UEBER_TAILSCALE)
    _nein(geraet.frage("GET", "/api/projekt", ordner=str(fremd)))
    assert rechner.frage("GET", "/api/projekt", ordner=str(fremd))[0] == 200
    haus = str(platte / "mappen" / "Haus")
    for ordner in (str(fremd), haus, str(fremd)):       # auch nachdem eine andere offen war
        assert geraet.frage("GET", "/api/projekt", ordner=ordner)[0] == 200


def test_nur_der_rechner_macht_eine_mappe_auf_dauer_bekannt(rechner, platte):
    """Ein Nachbar der offenen Mappe ist bekannt, solange sie offen ist, nicht weil ein Gerät ihn öffnete."""
    fremd, nachbar = platte / "privat" / "Fremd", _mappe(platte / "privat" / "Nachbar")
    geraet = _Dienst(rechner.modul, rechner.server, UEBER_TAILSCALE)
    assert rechner.frage("GET", "/api/projekt", ordner=str(fremd))[0] == 200
    for ordner in (nachbar, platte / "mappen" / "Haus"):
        assert geraet.frage("GET", "/api/projekt", ordner=str(ordner))[0] == 200
    _nein(geraet.frage("GET", "/api/projekt", ordner=str(nachbar)))


@pytest.mark.parametrize("gegenueber, eigene, koepfe, am_rechner", [
    ("127.0.0.1", "127.0.0.1", {}, True),
    ("192.0.2.10", "192.0.2.10", {}, True),                         # die eigene Adresse, am Rechner eingetippt
    ("192.0.2.11", "192.0.2.10", {}, False),                        # --im-heimnetz, ein anderes Gerät
    ("127.0.0.2", "127.0.0.1", {}, True),
    ("127.0.0.1", "127.0.0.1", {"Tailscale-User-Login": "wer"}, False),
])
def test_wer_am_rechner_sitzt_entscheidet_die_leitung(modul, gegenueber, eigene, koepfe, am_rechner):
    klasse = modul.Flaeche
    a = klasse.__new__(klasse)
    a.headers, a.client_address, a.server = koepfe, (gegenueber, 5), None
    a.connection = type("Leitung", (), {"getsockname": lambda _: (eigene, 8731)})()
    assert a._am_rechner() is am_rechner


# ================================================================== 4 · das verlorene Gerät

def _erneuere(datei, *mehr):
    return subprocess.run([sys.executable, str(WURZEL / "oberflaeche" / "server.py"), "--kennwort-datei",
                           str(datei), "--kennwort-erneuern", *mehr], capture_output=True, text=True, timeout=60)


def test_der_befehl_erneuert_das_kennwort_und_das_alte_gilt_nicht_mehr(modul, tmp_path):
    datei = tmp_path / "kennwort"
    alt, _ = modul.kennwort_aus(datei)
    (tmp_path / "geraete.json").write_text("{}", encoding="utf-8")
    r = _erneuere(datei)
    assert r.returncode == 0, r.stdout + r.stderr
    neu, eben = modul.kennwort_aus(datei)
    assert neu != alt and eben is False
    assert stat.S_IMODE(datei.stat().st_mode) == 0o600
    assert neu not in r.stdout + r.stderr and alt not in r.stdout + r.stderr
    assert "neu starten" in r.stdout and str(tmp_path) not in r.stdout
    assert sorted(p.name for p in tmp_path.iterdir()) == ["geraete.json", "kennwort"]
    kopf = "Basic " + base64.b64encode(f"{modul.BENUTZER}:{alt}".encode()).decode()
    assert modul.pruefe_anmeldung(kopf, neu) is False


def test_ohne_vorhandene_kennwortdatei_erneuert_er_nichts(tmp_path):
    r = _erneuere(tmp_path / "vertippt")
    assert r.returncode == 2 and "gibt es nicht" in r.stdout
    assert list(tmp_path.iterdir()) == []


def test_ohne_kennwortdatei_sagt_er_was_fehlt():
    r = subprocess.run([sys.executable, str(WURZEL / "oberflaeche" / "server.py"), "--kennwort-erneuern"],
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 2 and "--kennwort-datei" in r.stdout


def test_ein_verweis_als_kennwortdatei_bleibt_einer(modul, tmp_path):
    echt = tmp_path / "echt"
    alt, _ = modul.kennwort_aus(echt)
    (tmp_path / "kennwort").symlink_to(echt)
    assert _erneuere(tmp_path / "kennwort").returncode == 0
    assert (tmp_path / "kennwort").is_symlink() and echt.read_text().strip() != alt


def test_die_anleitung_nennt_drei_schritte():
    text = (WURZEL / "betrieb" / "README.md").read_text(encoding="utf-8")
    abschnitt = text.split("## Gerät verloren?", 1)[1].split("\n## ", 1)[0]
    schritte = [z for z in abschnitt.splitlines() if z[:3] in ("1. ", "2. ", "3. ", "4. ")]
    assert [z[0] for z in schritte] == ["1", "2", "3"]
    assert "--kennwort-erneuern" in abschnitt and "restart visbox-flaeche" in abschnitt
    assert "iPad vergessen" in abschnitt


# ================================================================== 5 · eine Antwort, die niemand abnimmt

@pytest.mark.parametrize("weg, rumpf", [
    ("GET /knoten/graph", b""),
    ("POST /api/einstellungen", json.dumps({"einstellungen": {"prompt": "x" * 600_000}}).encode())])
def test_nimmt_ein_geraet_die_antwort_nicht_ab_wartet_nur_es(rechner, platte, weg, rumpf):
    text = "x" * (knotenweg.GRAPH_HOECHSTENS - 4096)
    graph = [{"id": "g1", "kind": "visgraph", "nodes": [], "edges": [], "notiz": text}]
    code, roh = rechner.frage("POST", "/knoten/graph", {"graphen": graph})
    assert code == 200, roh[:200]
    wer = base64.b64encode(f"{rechner.modul.BENUTZER}:{KENNWORT}".encode()).decode()
    with contextlib.ExitStack() as offen:
        for _ in range(3):
            s = offen.enter_context(socket.socket())
            s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 2048)
            # Pakete wie im WLAN. Auf 127.0.0.1 verdeckte der grosse Puffer des Systems den Fehler.
            s.setsockopt(socket.IPPROTO_TCP, socket.TCP_MAXSEG, 1448)
            s.connect(("127.0.0.1", rechner.server.server_address[1]))
            s.sendall(f"{weg} HTTP/1.1\r\nHost: 127.0.0.1\r\nX-Forwarded-For: 192.0.2.7\r\n"
                      f"Content-Length: {len(rumpf)}\r\nAuthorization: Basic {wer}\r\n\r\n".encode() + rumpf)
        time.sleep(0.8)
        beginn = time.monotonic()
        assert rechner.frage("GET", "/api/fortschritt", frist=5)[0] == 200
        assert time.monotonic() - beginn < 1.0
    code, roh = rechner.frage("GET", "/knoten/graph")                # und wer liest, bekommt sie ganz
    assert code == 200 and json.loads(roh)["graphen"][0]["notiz"] == text
