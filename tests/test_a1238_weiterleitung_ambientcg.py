"""A1238 · «Texturen über den festen Umweg»: ambientCG darf genau einmal zum Download-Host weiterleiten.

Befund am Gerät (echter ``--bausteine``-Lauf, 19.12.2026): ``https://ambientcg.com/get?file=<Datei>`` antwortet mit
302 auf ``https://acg-download.struffelproductions.com/file/ambientCG-Web/download/<Name>_<Kennung>/<Datei>``. Die
Weiterleitung nur auf denselben Host (A1229) lehnte das ab; elf Texturen blieben aus.

Entscheid der Steuerung: **eine feste Paar-Erlaubnis** (``bausteine.UMWEGE``), keine allgemeine Erlaubnis.

* Quelle genau ``ambientcg.com`` (https, 443), Ziel genau ``acg-download.struffelproductions.com`` (https, 443).
* Der Pfad am Ziel beginnt mit ``/file/ambientCG-Web/download/`` und endet mit dem Dateinamen aus der Tabelle.
* Genau eine Weiterleitung; danach folgt keine mehr. Jeder andere Host, jedes andere Schema, jeder andere Port und
  jeder andere Pfad ist abgelehnt. Die Prüfsumme bleibt die einzige Vertrauensgrundlage und wird vor dem Ablegen geprüft.

Aufbau dieser Datei

1. **Die feste Tabelle** (reine Entscheidungsfunktion ``umweg_erlaubt``, gegen die echten Adressen, ohne Netz).
2. **Abruf gegen lokale Server** auf 127.0.0.1 (nichts verlässt den Rechner). Die Paar-Tabelle der Proben ist
   dieselbe Form wie die echte, nur mit ``http`` und lokalen Ports; ``main`` kennt nur die echte Tabelle.
3. **Sabotagen:** drei Eingriffe in den Quelltext von ``bausteine.py`` («jede Weiterleitung erlaubt», «Paar ohne
   Pfadprüfung», «Prüfsumme nach Weiterleitung übersprungen») machen je einzeln einen Fall dieser Datei rot.
"""
from __future__ import annotations

import hashlib
import http.server
import io
import sys
import threading
import types
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

import pytest

from aiimaging import bausteine as B

MODUL = Path(B.__file__)

QUELLE = "https://ambientcg.com/get?file=Concrete037_1K-JPG.zip"
ZIEL = ("https://acg-download.struffelproductions.com/file/ambientCG-Web/download/"
        "Concrete037_otfMQP8X/Concrete037_1K-JPG.zip")
DATEI = "Concrete037_1K-JPG.zip"
PFAD = "/file/ambientCG-Web/download/Concrete037_otfMQP8X/Concrete037_1K-JPG.zip"


# =========================================================================== 1 · Die feste Tabelle

def test_die_tabelle_hat_genau_ein_paar_mit_den_festen_werten():
    assert len(B.UMWEGE) == 1
    u = B.UMWEGE[0]
    assert (u.schema, u.von, u.von_port, u.nach, u.nach_port, u.pfad) == (
        "https", "ambientcg.com", 443, "acg-download.struffelproductions.com", 443,
        "/file/ambientCG-Web/download/")


def test_der_download_host_steht_in_keiner_allgemeinen_liste():
    """Keine allgemeine Erlaubnis, keine Wildcard: der Ziel-Host ist nur als Ziel dieses einen Paars bekannt."""
    for liste in (B.ABRUF_HOSTS, B.ERLAUBTE_HOSTS):
        assert "acg-download.struffelproductions.com" not in liste
        assert not [h for h in liste if "struffel" in h or h.startswith("*")]


def test_jede_texturadresse_der_tabelle_fuehrt_zum_paar_und_nennt_ihre_datei():
    texturen = [f for f in B.DATEIEN if f.schluessel == "material"]
    assert len(texturen) == 11
    for f in texturen:
        t = urllib.parse.urlsplit(f.adresse)
        assert (t.scheme, t.hostname, t.path) == ("https", B.UMWEGE[0].von, "/get")
        assert urllib.parse.parse_qs(t.query) == {"file": [f.datei]}, f.datei
        ziel = f"https://{B.UMWEGE[0].nach}{B.UMWEGE[0].pfad}{f.datei[:-4]}_x1/{f.datei}"
        assert B.umweg_erlaubt(f.adresse, ziel), f.datei


def test_das_echte_paar_wird_erlaubt():
    assert B.umweg_erlaubt(QUELLE, ZIEL) is True


def test_der_ausdrueckliche_port_443_ist_derselbe_wie_der_vorgabeport():
    assert B.umweg_erlaubt("https://ambientcg.com:443/get?file=" + DATEI, ZIEL) is True
    assert B.umweg_erlaubt(QUELLE, ZIEL.replace(".com/", ".com:443/", 1)) is True


ZIELE_ROT = {
    "anderer-host": ZIEL.replace("acg-download.struffelproductions.com", "download.blender.org"),
    "aehnlicher-name-evil": ZIEL.replace("struffelproductions.com", "struffelproductions.com.evil"),
    "aehnlicher-name-vorn": ZIEL.replace("acg-download", "xacg-download"),
    "unterhost": ZIEL.replace("acg-download.", "a.acg-download."),
    "punkt-am-ende": ZIEL.replace("productions.com/", "productions.com./"),
    "anderer-oberhost": ZIEL.replace("struffelproductions.com", "struffelproductions.org"),
    "benutzerteil": ZIEL.replace("https://", "https://ambientcg.com@"),
    "benutzerteil-passwort": ZIEL.replace("https://", "https://u:p@"),
    "umgekehrter-at-trick": "https://acg-download.struffelproductions.com@evil.example/file/ambientCG-Web/download/x/"
                            + DATEI,
    "http": ZIEL.replace("https://", "http://"),
    "ftp": ZIEL.replace("https://", "ftp://"),
    "anderer-port": ZIEL.replace(".com/", ".com:8443/", 1),
    "port-80": ZIEL.replace(".com/", ".com:80/", 1),
    "anderer-pfadanfang": ZIEL.replace("/file/ambientCG-Web/download/", "/other/"),
    "pfad-ohne-schlussstrich": ZIEL.replace("/file/ambientCG-Web/download/", "/file/ambientCG-Web/downloadx/"),
    "pfad-gross-klein": ZIEL.replace("/file/ambientCG-Web/", "/file/ambientcg-web/"),
    "pfad-nur-wurzel": "https://acg-download.struffelproductions.com/" + DATEI,
    "punkte-im-pfad": ZIEL.replace("Concrete037_otfMQP8X/", "../"),
    "punkte-im-pfad-mitte": ZIEL.replace("Concrete037_otfMQP8X/", "a/../b/"),
    "kodierte-punkte": ZIEL.replace("Concrete037_otfMQP8X/", "%2e%2e/"),
    "kodierter-schraegstrich": ZIEL.replace("Concrete037_otfMQP8X/", "a%2fb/"),
    "doppelter-schraegstrich": ZIEL.replace("Concrete037_otfMQP8X/", "a//"),
    "rueckwaerts-schraegstrich": ZIEL.replace("Concrete037_otfMQP8X/", "a\\b/"),
    "strichpunkt": ZIEL.replace("Concrete037_otfMQP8X/", "a;b/"),
    "andere-datei": ZIEL.replace("Concrete037_1K-JPG.zip", "Concrete002_1K-JPG.zip"),
    "datei-nur-als-endung": ZIEL + "x",
    "datei-nur-als-teilwort": ZIEL.replace("/Concrete037_1K-JPG.zip", "/xConcrete037_1K-JPG.zip"),
    "mit-abfrage": ZIEL + "?x=1",
    "mit-fragment": ZIEL + "#x",
    "leerer-pfad": "https://acg-download.struffelproductions.com",
    "nicht-ascii": ZIEL.replace("acg-download", "acg-dоwnload"),   # kyrillisches «о»
    "leerzeichen": ZIEL.replace("Concrete037_otfMQP8X/", "a b/"),
    "port-ausser-bereich": ZIEL.replace(".com/", ".com:99999999/", 1),
    "steuerzeichen": ZIEL.replace("Concrete037_otfMQP8X/", "a\x01b/"),
}


def test_jedes_abweichende_ziel_weicht_wirklich_ab():
    assert all(z != ZIEL for z in ZIELE_ROT.values())
    assert ZIELE_ROT["nicht-ascii"].isascii() is False


@pytest.mark.parametrize("name", sorted(ZIELE_ROT))
def test_jedes_abweichende_ziel_ist_abgelehnt(name):
    assert B.umweg_erlaubt(QUELLE, ZIELE_ROT[name]) is False, name


QUELLEN_ROT = {
    "anderer-quell-host": QUELLE.replace("ambientcg.com", "download.blender.org"),
    "quelle-ist-das-ziel": ZIEL,
    "aehnlicher-quell-name": QUELLE.replace("ambientcg.com", "ambientcg.com.evil"),
    "unterhost-der-quelle": QUELLE.replace("ambientcg.com", "www.ambientcg.com"),
    "vorgesetzter-name": QUELLE.replace("ambientcg.com", "xambientcg.com"),
    "http-quelle": QUELLE.replace("https://", "http://"),
    "anderer-quell-port": QUELLE.replace(".com/", ".com:8443/", 1),
    "benutzerteil-quelle": QUELLE.replace("https://", "https://u:p@"),
    "ohne-dateiname": "https://ambientcg.com/get",
    "leerer-dateiname": "https://ambientcg.com/get?file=",
    "zwei-dateinamen": QUELLE + "&file=Concrete002_1K-JPG.zip",
    "dateiname-mit-pfad": "https://ambientcg.com/get?file=../Concrete037_1K-JPG.zip",
    "anderer-parameter": "https://ambientcg.com/get?datei=Concrete037_1K-JPG.zip",
}


@pytest.mark.parametrize("name", sorted(QUELLEN_ROT))
def test_jede_abweichende_quelle_ist_abgelehnt(name):
    assert B.umweg_erlaubt(QUELLEN_ROT[name], ZIEL) is False, name


def test_ohne_tabelle_ist_keine_weiterleitung_erlaubt():
    assert B.umweg_erlaubt(QUELLE, ZIEL, ()) is False


def test_nicht_lesbare_adressen_sind_abgelehnt_und_werfen_nicht():
    for schlecht in ("", "http://[::1", "https://ambientcg.com:abc/get?file=x", "\x00", "https://exa mple/"):
        assert B.umweg_erlaubt(schlecht, ZIEL) is False
        assert B.umweg_erlaubt(QUELLE, schlecht) is False


# =========================================================================== 2 · Abruf gegen lokale Server

class _Server:
    """Ein kleiner Server auf 127.0.0.1: liefert Dateien, leitet weiter, schreibt jede Anfrage mit."""

    def __init__(self, adresse: str = "127.0.0.1"):
        self.adresse = adresse
        self.dateien: dict[str, bytes] = {}
        self.weiter: dict[str, str] = {}
        self.codes: dict[str, int] = {}        # Zustand der Weiterleitung je Pfad (Vorgabe 302)
        self.roh: dict[str, bytes] = {}        # Rohantwort, danach wird die Verbindung geschlossen
        self.stumm: set[str] = set()           # keine Antwort, bis ``stop``
        self.frei = threading.Event()
        self.log: list[str] = []
        aussen = self

        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802
                aussen.log.append(self.path)
                if self.path in aussen.roh:
                    self.wfile.write(aussen.roh[self.path])
                    self.wfile.flush()
                    self.close_connection = True
                elif self.path in aussen.stumm:
                    aussen.frei.wait(20)
                elif self.path in aussen.weiter:
                    self.send_response(aussen.codes.get(self.path, 302))
                    self.send_header("Location", aussen.weiter[self.path])
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                elif self.path in aussen.dateien:
                    daten = aussen.dateien[self.path]
                    self.send_response(200)
                    self.send_header("Content-Length", str(len(daten)))
                    self.end_headers()
                    self.wfile.write(daten)
                else:
                    self.send_response(404)
                    self.send_header("Content-Length", "0")
                    self.end_headers()

            def log_message(self, *a):
                pass

        self.srv = http.server.ThreadingHTTPServer((adresse, 0), H)
        self.srv.daemon_threads = True
        self.port = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()

    def url(self, pfad: str, host: str | None = None) -> str:
        return f"http://{host or self.adresse}:{self.port}{pfad}"

    def stop(self) -> None:
        self.frei.set()
        self.srv.shutdown()
        self.srv.server_close()


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


class _Aufbau:
    """Zwei lokale Server als «ambientcg.com» (127.0.0.1) und «acg-download» (localhost), dazu das Paar der Proben."""

    INHALT = b"die-textur-nach-dem-umweg"

    def __init__(self, B_=B):
        self.B = B_
        self.ursprung = _Server()
        self.ziel = _Server()
        self.fremd = _Server()
        self.zweit = _Server("127.0.0.2")   # ein zweiter Quell-Host (127.0.0.2 ist ebenfalls Loopback)
        self.umweg = B_.Umweg(schema="http", von="127.0.0.1", von_port=self.ursprung.port, nach="localhost",
                              nach_port=self.ziel.port, pfad="/file/ambientCG-Web/download/")
        self.start_pfad = f"/get?file={DATEI}"
        self.ziel_pfad = PFAD
        self.ziel.dateien[self.ziel_pfad] = self.INHALT
        self.ursprung.weiter[self.start_pfad] = self.ziel.url(self.ziel_pfad, host="localhost")

    def lade(self, tmp_path: Path, *, quelle: _Server | None = None, soll: str | None = None, umwege=None,
             hosts=frozenset({"127.0.0.1", "127.0.0.2"})):
        quelle = quelle or self.ursprung
        umwege = (self.umweg,) if umwege is None else umwege
        zieldatei = tmp_path / "_zips" / DATEI
        self.B.lade(quelle.url(self.start_pfad), zieldatei, soll or _sha(self.INHALT), hosts=hosts,
                    schemata=("http",), op=self.B.oeffner(http_erlaubt=True, umwege=umwege), umwege=umwege)
        return zieldatei

    def stop(self):
        for s in (self.ursprung, self.ziel, self.fremd, self.zweit):
            s.stop()


@pytest.fixture
def aufbau():
    a = _Aufbau()
    yield a
    a.stop()


def _nichts_liegt(tmp_path: Path) -> bool:
    return not [p for p in tmp_path.rglob("*") if p.is_file()]


def test_satz1_ambientcg_zum_download_host_mit_richtigem_pfad_wird_geladen(aufbau, tmp_path):
    ziel = aufbau.lade(tmp_path)
    assert ziel.read_bytes() == aufbau.INHALT
    assert not list(tmp_path.rglob("*.teil"))
    assert aufbau.ursprung.log == [aufbau.start_pfad] and aufbau.ziel.log == [aufbau.ziel_pfad]


def test_satz1_die_pruefsumme_wird_nach_der_weiterleitung_geprueft(aufbau, tmp_path):
    aufbau.ziel.dateien[aufbau.ziel_pfad] = b"etwas-anderes"
    with pytest.raises(B.Fehler, match="Prüfsumme"):
        aufbau.lade(tmp_path)
    assert _nichts_liegt(tmp_path)
    assert aufbau.ziel.log == [aufbau.ziel_pfad], "das Ziel wurde erreicht, die Datei aber verworfen"


def test_ohne_paar_in_der_tabelle_bleibt_dieselbe_weiterleitung_abgelehnt(aufbau, tmp_path):
    with pytest.raises(B.Fehler, match="Weiterleitung"):
        aufbau.lade(tmp_path, umwege=())
    assert aufbau.ziel.log == [] and _nichts_liegt(tmp_path)


def test_die_echte_tabelle_erlaubt_diese_lokalen_server_nicht(aufbau, tmp_path):
    """Der Standard ist die feste Tabelle: 127.0.0.1 und localhost sind kein Paar, also abgelehnt."""
    with pytest.raises(B.Fehler, match="Weiterleitung"):
        B.lade(aufbau.ursprung.url(aufbau.start_pfad), tmp_path / DATEI, _sha(aufbau.INHALT),
               hosts=frozenset({"127.0.0.1"}), schemata=("http",), op=B.oeffner(http_erlaubt=True))
    assert aufbau.ziel.log == [] and _nichts_liegt(tmp_path)


def _ziel_url(a: _Aufbau, pfad: str | None = None, host: str = "localhost", port: int | None = None,
              schema: str = "http") -> str:
    return f"{schema}://{host}:{port or a.ziel.port}{pfad or a.ziel_pfad}"


# Jede Zeile: Name -> was der Ursprung als «Location» schickt (a ist der Aufbau). Keiner dieser Fälle darf laden.
ABWEICHUNGEN = {
    "anderer-ziel-host": lambda a: _ziel_url(a, host="127.0.0.1"),
    "aehnlicher-name-evil": lambda a: _ziel_url(a, host="localhost.evil"),
    "aehnlicher-name-vorn": lambda a: _ziel_url(a, host="xlocalhost"),
    "punkt-am-ende": lambda a: _ziel_url(a, host="localhost."),
    "http-statt-https": lambda a: _ziel_url(a, schema="https"),
    "anderer-port": lambda a: f"http://localhost:{a.fremd.port}{a.ziel_pfad}",
    "anderer-pfadanfang": lambda a: _ziel_url(a, pfad="/anders/Concrete037_x/" + DATEI),
    "pfad-mit-punkten": lambda a: _ziel_url(a, pfad="/file/ambientCG-Web/download/../x/" + DATEI),
    "pfad-kodierte-punkte": lambda a: _ziel_url(a, pfad="/file/ambientCG-Web/download/%2e%2e/" + DATEI),
    "andere-datei-am-ende": lambda a: _ziel_url(a, pfad="/file/ambientCG-Web/download/x/Concrete002_1K-JPG.zip"),
    "benutzerteil": lambda a: f"http://u:p@localhost:{a.ziel.port}{a.ziel_pfad}",
    "abfrage-am-ziel": lambda a: _ziel_url(a) + "?x=1",
}


@pytest.mark.parametrize("name", sorted(ABWEICHUNGEN))
def test_satz2_jede_abweichung_ist_abgelehnt_ausgang_3_keine_teil_datei(aufbau, tmp_path, name):
    aufbau.ursprung.weiter[aufbau.start_pfad] = ABWEICHUNGEN[name](aufbau)
    aufbau.ziel.dateien["/file/ambientCG-Web/download/x/Concrete002_1K-JPG.zip"] = aufbau.INHALT
    aufbau.fremd.dateien[aufbau.ziel_pfad] = aufbau.INHALT
    with pytest.raises(B.Fehler):
        aufbau.lade(tmp_path)
    assert _nichts_liegt(tmp_path), name
    assert aufbau.fremd.log == [], "der fremde Server wurde erreicht"
    # A1240 (G-A1238 B3): die Bedingung für «abfrage-am-ziel» ist weg, der Fall prüft «Ziel nicht erreicht» wie alle
    assert aufbau.ziel.log == [], "der Ziel-Server wurde trotz Ablehnung erreicht: " + name


def test_satz2_eine_zweite_weiterleitung_ist_abgelehnt(aufbau, tmp_path):
    zweite = "/file/ambientCG-Web/download/Concrete037_zwei/" + DATEI
    aufbau.ziel.weiter[aufbau.ziel_pfad] = _ziel_url(aufbau, pfad=zweite)
    aufbau.ziel.dateien[zweite] = aufbau.INHALT
    with pytest.raises(B.Fehler, match="Weiterleitung"):
        aufbau.lade(tmp_path)
    assert aufbau.ziel.log == [aufbau.ziel_pfad], "die zweite Adresse wurde angefragt"
    assert _nichts_liegt(tmp_path)


def test_satz2_auch_eine_weiterleitung_zurueck_zum_ursprung_ist_nach_dem_umweg_abgelehnt(aufbau, tmp_path):
    aufbau.ziel.weiter[aufbau.ziel_pfad] = aufbau.ursprung.url(aufbau.start_pfad + "&x=1")
    with pytest.raises(B.Fehler, match="Weiterleitung"):
        aufbau.lade(tmp_path)
    assert aufbau.ursprung.log == [aufbau.start_pfad], "der Ursprung wurde ein zweites Mal angefragt"
    assert _nichts_liegt(tmp_path)


def test_satz2_ein_umweg_nach_einer_ersten_weiterleitung_am_ursprung_ist_abgelehnt(aufbau, tmp_path):
    erste = f"/get2?file={DATEI}"
    aufbau.ursprung.weiter[aufbau.start_pfad] = aufbau.ursprung.url(erste)
    aufbau.ursprung.weiter[erste] = aufbau.ziel.url(aufbau.ziel_pfad, host="localhost")
    with pytest.raises(B.Fehler, match="Weiterleitung"):
        aufbau.lade(tmp_path)
    assert aufbau.ziel.log == [] and _nichts_liegt(tmp_path)


def test_satz2_eine_weiterleitung_von_einem_anderen_quell_host_ist_abgelehnt(aufbau, tmp_path):
    aufbau.zweit.weiter[aufbau.start_pfad] = aufbau.ziel.url(aufbau.ziel_pfad, host="localhost")
    with pytest.raises(B.Fehler, match="Weiterleitung"):
        aufbau.lade(tmp_path, quelle=aufbau.zweit)
    assert aufbau.zweit.log == [aufbau.start_pfad] and aufbau.ziel.log == [] and _nichts_liegt(tmp_path)


def test_satz2_ein_anderer_quell_port_ist_abgelehnt(aufbau, tmp_path):
    """Dasselbe Paar, aber der Ursprung lauscht auf einem anderen Port als in der Tabelle."""
    anderes = aufbau.B.Umweg(schema="http", von="127.0.0.1", von_port=aufbau.fremd.port, nach="localhost",
                             nach_port=aufbau.ziel.port, pfad="/file/ambientCG-Web/download/")
    with pytest.raises(B.Fehler, match="Weiterleitung"):
        aufbau.lade(tmp_path, umwege=(anderes,))
    assert aufbau.ziel.log == [] and _nichts_liegt(tmp_path)


def test_satz2_eine_falsche_pruefsumme_am_ziel_ist_abgelehnt(aufbau, tmp_path):
    with pytest.raises(B.Fehler, match="Prüfsumme"):
        aufbau.lade(tmp_path, soll=_sha(b"nicht-der-inhalt"))
    assert _nichts_liegt(tmp_path)


def test_eine_weiterleitung_am_selben_host_bleibt_wie_bisher_erlaubt(aufbau, tmp_path):
    """Nichts Bestehendes bricht: dieselbe Adresse mit anderem Pfad, derselbe Host, derselbe Port, ohne Umweg."""
    aufbau.ursprung.weiter[aufbau.start_pfad] = aufbau.ursprung.url("/hier")
    aufbau.ursprung.dateien["/hier"] = aufbau.INHALT
    assert aufbau.lade(tmp_path).read_bytes() == aufbau.INHALT
    assert aufbau.ziel.log == []


def test_ohne_weiterleitung_wird_wie_bisher_geladen(aufbau, tmp_path):
    aufbau.ursprung.weiter.clear()
    aufbau.ursprung.dateien[aufbau.start_pfad] = aufbau.INHALT
    assert aufbau.lade(tmp_path).read_bytes() == aufbau.INHALT


def test_die_zweite_schicht_in_lade_lehnt_auch_ab_wenn_der_oeffner_alles_durchliesse(aufbau, tmp_path):
    """Ein Öffner, der jede Weiterleitung folgt (Gegenprobe zur ersten Schicht): ``lade`` prüft die Endadresse noch
    einmal gegen dieselbe Tabelle und legt nichts ab. Der Server am Ziel wird dabei erreicht; das verhindert nur die
    erste Schicht (siehe ``test_satz2_jede_abweichung…``)."""
    aufbau.ursprung.weiter[aufbau.start_pfad] = _ziel_url(aufbau, pfad="/anders/x/" + DATEI)
    aufbau.ziel.dateien["/anders/x/" + DATEI] = aufbau.INHALT
    offen = urllib.request.OpenerDirector()
    for h in (urllib.request.ProxyHandler({}), urllib.request.HTTPHandler(), urllib.request.HTTPDefaultErrorHandler(),
              urllib.request.HTTPRedirectHandler(), urllib.request.HTTPErrorProcessor()):
        offen.add_handler(h)
    with pytest.raises(B.Fehler):
        B.lade(aufbau.ursprung.url(aufbau.start_pfad), tmp_path / DATEI, _sha(aufbau.INHALT),
               hosts=frozenset({"127.0.0.1"}), schemata=("http",), op=offen, umwege=(aufbau.umweg,))
    assert _nichts_liegt(tmp_path)


def test_hole_material_laedt_ueber_den_umweg_und_legt_die_karten_ab(aufbau, tmp_path):
    """Durch den echten Baustein: Zip am Ziel, elf Tabellenzeilen verkleinert auf eine, Karten abgelegt."""
    puffer = io.BytesIO()
    with zipfile.ZipFile(puffer, "w") as z:
        z.writestr("Concrete037_1K-JPG_Color.jpg", b"farbe")
        z.writestr("Concrete037_1K-JPG_Roughness.jpg", b"rauheit")
    zipbytes = puffer.getvalue()
    aufbau.ziel.dateien[aufbau.ziel_pfad] = zipbytes
    datei = B.Datei("material", DATEI, aufbau.ursprung.url(aufbau.start_pfad), _sha(zipbytes), "sichtbeton")
    lauf = B.Lauf(ordner=tmp_path / "bausteine", dateien=(datei,), hosts=frozenset({"127.0.0.1"}),
                  schemata=("http",), op=B.oeffner(http_erlaubt=True, umwege=(aufbau.umweg,)),
                  umwege=(aufbau.umweg,))
    B.hole_material(lauf)
    assert (lauf.ordner / "material" / "sichtbeton__Concrete037_1K-JPG_Color.jpg").read_bytes() == b"farbe"
    assert not list(tmp_path.rglob("*.teil"))


def test_main_kennt_nur_die_echte_tabelle():
    """``main`` baut den Lauf nur mit dem Ordner: der Umweg kommt aus ``UMWEGE``, nicht von aussen."""
    import ast
    baum = ast.parse(MODUL.read_text(encoding="utf-8"))
    main = next(n for n in baum.body if isinstance(n, ast.FunctionDef) and n.name == "main")
    laeufe = [n for n in ast.walk(main) if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "Lauf"]
    assert len(laeufe) == 1 and [k.arg for k in laeufe[0].keywords] == ["ordner"]
    assert B.Lauf(ordner=Path("/x")).umwege is B.UMWEGE
    assert B.oeffner().handlers is not None and B.lade.__kwdefaults__["umwege"] is B.UMWEGE


# =========================================================================== 3 · Sabotagen

def _lade_modul(quelle: str, name: str):
    modul = types.ModuleType(name)
    modul.__file__ = str(MODUL)
    sys.modules[name] = modul   # Dataclasses im geladenen Quelltext schlagen ihr Modul hier nach
    try:
        exec(compile(quelle, str(MODUL), "exec"), modul.__dict__)
    finally:
        sys.modules.pop(name, None)
    return modul


def _sabotiere(quelle: str, alt: str, neu: str) -> str:
    assert quelle.count(alt) == 1, f"die Sabotage findet ihre Stelle nicht genau einmal: {alt!r}"
    return quelle.replace(alt, neu)


def _faelle(M, tmp_path: Path) -> list[str]:
    """Fährt die Kernfälle gegen das Modul ``M``; Rückgabe: die Namen der Fälle, die nicht wie erwartet ausgehen."""
    a = _Aufbau(M)
    rot: list[str] = []
    try:
        def versuche(name, erwartet_fehler, *, soll=None, vor=None, nach=None):
            ordner = tmp_path / name
            ordner.mkdir()
            a.ursprung.weiter[a.start_pfad] = a.ziel.url(a.ziel_pfad, host="localhost")
            a.ziel.dateien[a.ziel_pfad] = a.INHALT
            a.ziel.weiter.clear()
            a.ziel.log.clear()
            a.fremd.log.clear()
            if vor:
                vor()
            try:
                a.lade(ordner, soll=soll)
                fehler = None
            except M.Fehler as e:
                fehler = str(e)
            gut = (fehler is not None) == erwartet_fehler
            if erwartet_fehler and not _nichts_liegt(ordner):
                gut = False
            if nach and not nach():
                gut = False
            if not gut:
                rot.append(name)

        versuche("laedt-und-prueft", False)
        versuche("falsche-pruefsumme-am-ziel", True, soll=_sha(b"nicht-der-inhalt"))
        versuche("fremder-host-kein-kontakt", True,
                 vor=lambda: a.ursprung.weiter.__setitem__(a.start_pfad, _ziel_url(a, host="127.0.0.1")),
                 nach=lambda: a.ziel.log == [])
        versuche("anderer-pfadanfang", True,
                 vor=lambda: (a.ziel.dateien.__setitem__("/anders/x/" + DATEI, a.INHALT),
                              a.ursprung.weiter.__setitem__(a.start_pfad, _ziel_url(a, pfad="/anders/x/" + DATEI))))
        versuche("zweite-weiterleitung", True,
                 vor=lambda: (a.ziel.weiter.__setitem__(a.ziel_pfad, _ziel_url(a, pfad="/file/ambientCG-Web/download/z/" + DATEI)),
                              a.ziel.dateien.__setitem__("/file/ambientCG-Web/download/z/" + DATEI, a.INHALT)),
                 nach=lambda: a.ziel.log == [a.ziel_pfad])
    finally:
        a.stop()
    return rot


def test_die_kernfaelle_sind_am_echten_modul_alle_gruen(tmp_path):
    quelle = MODUL.read_text(encoding="utf-8")
    assert _faelle(_lade_modul(quelle, "echt_a1238"), tmp_path) == []


# Die Muster stehen in Stücken, damit sie im Quelltext dieser Datei nur an ihrer echten Stelle stehen.
SABOTAGEN = {
    # 1 · jede Weiterleitung erlaubt: die erste Schicht (der Umleiter) fragt nichts mehr
    "jede-weiterleitung-erlaubt": ("if nach_umweg or not (" + "gleich or (erste and umweg_erlaubt(",
                                   "if False and not (gleich or (erste and umweg_erlaubt("),
    # 2 · Paar ohne Pfadprüfung: Host und Port reichen, der Pfad wird nicht mehr gelesen
    "paar-ohne-pfadpruefung": ("        if not " + "_pfad_ok(z.path, u.pfad, datei):\n            continue\n",
                               "        if False:\n            continue\n"),
    # 3 · Prüfsumme nach Weiterleitung übersprungen
    "pruefsumme-nach-weiterleitung-uebersprungen": (
        "if h.hexdigest() " + "!= soll:",
        "if h.hexdigest() != soll and urllib.parse.urlsplit(q.geturl()).hostname "
        "== urllib.parse.urlsplit(url).hostname:"),
}
ROT_ERWARTET = {
    "jede-weiterleitung-erlaubt": "fremder-host-kein-kontakt",
    "paar-ohne-pfadpruefung": "anderer-pfadanfang",
    "pruefsumme-nach-weiterleitung-uebersprungen": "falsche-pruefsumme-am-ziel",
}


@pytest.mark.parametrize("name", sorted(SABOTAGEN))
def test_satz3_jede_sabotage_ist_einzeln_rot(tmp_path, name):
    alt, neu = SABOTAGEN[name]
    kaputt = _sabotiere(MODUL.read_text(encoding="utf-8"), alt, neu)
    rot = _faelle(_lade_modul(kaputt, "sabotiert_" + name.replace("-", "_")), tmp_path)
    assert ROT_ERWARTET[name] in rot, f"Sabotage «{name}» bleibt unbemerkt (rot: {rot})"


# =========================================================================== 4 · Gegenprobe (A1238, sieben Kategorien)
# Die Fälle stehen mit Eingabe, erwartetem und gemessenem Urteil in ``anhang/20261220-A1238/gegenprobe.md``.

def _roh(code: int, kopf: str, koerper: bytes = b"") -> bytes:
    return (f"HTTP/1.1 {code} X\r\n{kopf}Content-Length: {len(koerper)}\r\nConnection: close\r\n\r\n").encode("latin-1") \
        + koerper


KAPUTTE_LOCATION = {
    "leer": "",
    "klammer-offen": "http://[::1",
    "port-zu-gross": "http://localhost:99999999/file/ambientCG-Web/download/x/" + DATEI,
    "port-text": "http://localhost:abc/file/ambientCG-Web/download/x/" + DATEI,
    "nur-schema": "http://",
    "nur-schraegstrich": "/",
    "punkte": "..",
    "sehr-lang-gueltiger-aufbau": "/file/ambientCG-Web/download/" + "a/" * 20000 + DATEI,
}


@pytest.mark.parametrize("name", sorted(KAPUTTE_LOCATION))
def test_gegenprobe_kaputte_eingaben_in_der_location_enden_in_einem_fehler_ohne_datei(aufbau, tmp_path, name):
    aufbau.ursprung.roh[aufbau.start_pfad] = _roh(302, f"Location: {KAPUTTE_LOCATION[name]}\r\n")
    with pytest.raises(B.Fehler):
        aufbau.lade(tmp_path)
    assert _nichts_liegt(tmp_path) and aufbau.ziel.log == [] and aufbau.fremd.log == []


def test_gegenprobe_eine_weiterleitung_ohne_location_ist_ein_fehler_ohne_datei(aufbau, tmp_path):
    aufbau.ursprung.roh[aufbau.start_pfad] = _roh(302, "")
    with pytest.raises(B.Fehler):
        aufbau.lade(tmp_path)
    assert _nichts_liegt(tmp_path) and aufbau.ziel.log == []


def test_gegenprobe_location_mit_zeilenumbruch_im_wert_wird_nicht_zu_zwei_koepfen(aufbau, tmp_path):
    """Ein eingeschleuster zweiter Kopf («Location: …\\r\\nLocation: fremd») gilt als der erste; der fremde bleibt aus."""
    aufbau.ursprung.roh[aufbau.start_pfad] = _roh(
        302, f"Location: {aufbau.fremd.url(aufbau.ziel_pfad, host='localhost')}\r\n"
             f"Location: {aufbau.ziel.url(aufbau.ziel_pfad, host='localhost')}\r\n")
    with pytest.raises(B.Fehler):
        aufbau.lade(tmp_path)
    assert aufbau.fremd.log == [] and _nichts_liegt(tmp_path)


def test_gegenprobe_abbruch_nach_dem_umweg_mit_halber_antwort_laesst_nichts_liegen(aufbau, tmp_path):
    halb = b"HTTP/1.1 200 X\r\nContent-Length: 5000000\r\nConnection: close\r\n\r\n" + b"x" * 4096
    aufbau.ziel.roh[aufbau.ziel_pfad] = halb
    with pytest.raises(B.Fehler):
        aufbau.lade(tmp_path)
    assert _nichts_liegt(tmp_path) and not list(tmp_path.rglob("*.teil"))
    assert aufbau.ziel.log == [aufbau.ziel_pfad]


def test_gegenprobe_stummes_ziel_endet_nach_der_frist_ohne_datei(aufbau, tmp_path):
    aufbau.ziel.stumm.add(aufbau.ziel_pfad)
    zieldatei = tmp_path / "_zips" / DATEI
    with pytest.raises(B.Fehler, match="antwortet nicht"):
        B.lade(aufbau.ursprung.url(aufbau.start_pfad), zieldatei, _sha(aufbau.INHALT),
               hosts=frozenset({"127.0.0.1"}), schemata=("http",), frist=0.5, umwege=(aufbau.umweg,),
               op=B.oeffner(http_erlaubt=True, umwege=(aufbau.umweg,)))
    assert _nichts_liegt(tmp_path)


DOPPELGAENGER = {
    "kyrillisches-o": ("acg-dоwnload.struffelproductions.com", False),
    "volle-breite": ("ａcg-download.struffelproductions.com", False),
    "geschuetzter-bindestrich": ("acg\u2011download.struffelproductions.com", False),
    "punycode": ("xn--acg-download-x.struffelproductions.com", False),
    "ideografischer-punkt": ("acg-download.struffelproductions\u3002com", False),
    "prozent-im-host": ("acg%2ddownload.struffelproductions.com", False),
    "grosse-buchstaben": ("ACG-DOWNLOAD.STRUFFELPRODUCTIONS.COM", True),   # derselbe Host, DNS kennt keine Gross-/Kleinschreibung
}


@pytest.mark.parametrize("name", sorted(DOPPELGAENGER))
def test_gegenprobe_zeichen_doppelgaenger_im_ziel_host(name):
    host, erwartet = DOPPELGAENGER[name]
    ziel = ZIEL.replace("acg-download.struffelproductions.com", host)
    assert B.umweg_erlaubt(QUELLE, ziel) is erwartet


def test_gegenprobe_volle_breite_ziffern_im_port():
    assert B.umweg_erlaubt(QUELLE, ZIEL.replace(".com/", ".com:\uff14\uff14\uff13/", 1)) is False


@pytest.mark.parametrize("code", [301, 302, 303, 307, 308])
def test_gegenprobe_jeder_weiterleitungszustand_folgt_derselben_regel(aufbau, tmp_path, code):
    aufbau.ursprung.codes[aufbau.start_pfad] = code
    assert aufbau.lade(tmp_path).read_bytes() == aufbau.INHALT
    aufbau.ursprung.weiter[aufbau.start_pfad] = _ziel_url(aufbau, host="127.0.0.1")
    with pytest.raises(B.Fehler):
        aufbau.lade(tmp_path / "zwei")
    assert aufbau.ziel.log == [aufbau.ziel_pfad], "der abgelehnte Fall erreichte das Ziel ein zweites Mal"


def test_gegenprobe_zustand_300_mit_location_wird_nicht_gefolgt(aufbau, tmp_path):
    aufbau.ursprung.codes[aufbau.start_pfad] = 300
    with pytest.raises(B.Fehler):
        aufbau.lade(tmp_path)
    assert aufbau.ziel.log == [] and _nichts_liegt(tmp_path)


def test_gegenprobe_last_eine_grosse_datei_geht_durch_den_umweg_und_wird_geprueft(aufbau, tmp_path):
    gross = (b"0123456789abcdef" * 65536) * 12   # 12 MiB
    aufbau.ziel.dateien[aufbau.ziel_pfad] = gross
    assert aufbau.lade(tmp_path, soll=_sha(gross)).read_bytes() == gross
    assert not list(tmp_path.rglob("*.teil"))


def test_gegenprobe_last_zehn_abgelehnte_umwege_hintereinander_lassen_nichts_zurueck(aufbau, tmp_path):
    aufbau.ursprung.weiter[aufbau.start_pfad] = _ziel_url(aufbau, host="127.0.0.1")
    for i in range(10):
        with pytest.raises(B.Fehler):
            aufbau.lade(tmp_path / str(i))
    assert aufbau.ziel.log == [] and _nichts_liegt(tmp_path)
