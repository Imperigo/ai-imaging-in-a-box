"""A1240 · «Laden kennt seine Grenze»: zu grosse Antworten brechen beim Laden früh ab.

Befunde aus G-A1238 (B1 bis B3):

* **B2 (Obergrenze).** ``lade`` schrieb jede Antwort ganz in die ``.teil``-Datei und prüfte erst danach die
  Prüfsumme. Ein Server mit 64 MB Anhang füllte die Platte. Jetzt trägt jede Zeile der Tabelle ``DATEIEN`` die
  erwartete Grösse in Bytes (``Datei.groesse``, gemessen an den geprüften Dateien, nie aus ``Content-Length``);
  ``lade`` bricht ab, sobald mehr Bytes kommen, löscht die ``.teil``-Datei und nennt Soll und Stand. Die Prüfsumme
  bleibt die tragende Prüfung.
* **B1 (Schrittzahl).** ``_endadresse_pruefen`` kannte nur die Endadresse: ein freizügiger Öffner, der Ursprung →
  fremder Host → Ziel folgte, kam mit dem Ziel eines erlaubten Paars durch. Jetzt zählt ``lade`` die Schritte des
  Öffners mit; ein Umweg ist nur der **eine** Schritt Ursprung → Ziel.
* **B3** steht in ``tests/test_a1238_weiterleitung_ambientcg.py`` (Probe ``ABWEICHUNGEN``).

Aufbau: 1 · Obergrenze (Satz 1) · 2 · Grösse stimmt genau (Satz 2) · 3 · Schrittzahl (Satz 3) ·
4 · Sabotagen (Satz 5), je einzeln rot.
"""
from __future__ import annotations

import hashlib
import http.server
import io
import sys
import tarfile
import threading
import types
import urllib.request
import zipfile
from pathlib import Path

import pytest

from aiimaging import bausteine as B

MODUL = Path(B.__file__)
MIB = 1 << 20

# Die erwarteten Grössen, gemessen an den Dateien, deren SHA-256 mit der Tabelle übereinstimmt (20.12.2026).
GEMESSEN = {
    "blender-5.2.2-linux-x64.tar.xz": 383295504,
    "morgen__kloppenheim_06_puresky_2k.hdr": 4434394,
    "mittag__kloofendal_43d_clear_puresky_2k.hdr": 4624289,
    "abend__belfast_sunset_puresky_2k.hdr": 4563204,
    "blaue-stunde__qwantani_dusk_2_puresky_2k.hdr": 4612798,
    "bedeckt__overcast_soil_puresky_2k.hdr": 4568000,
    "nebel__kloofendal_misty_morning_puresky_2k.hdr": 2958072,
    "winter__snow_field_2k.hdr": 5428008,
    "weiss__white_studio_06_2k.hdr": 5567699,
    # die acht 4k-Himmel, gemessen am 22.12.2026 (A1341)
    "morgen__kloppenheim_06_puresky_4k.hdr": 17385661,
    "mittag__kloofendal_43d_clear_puresky_4k.hdr": 18429221,
    "abend__belfast_sunset_puresky_4k.hdr": 17420114,
    "blaue-stunde__qwantani_dusk_2_puresky_4k.hdr": 17976514,
    "bedeckt__overcast_soil_puresky_4k.hdr": 16949123,
    "nebel__kloofendal_misty_morning_puresky_4k.hdr": 12659983,
    "winter__snow_field_4k.hdr": 22449870,
    "weiss__white_studio_06_4k.hdr": 23933453,
    "Concrete037_1K-JPG.zip": 10341837,
    "Concrete002_1K-JPG.zip": 4165925,
    "Wood096_1K-JPG.zip": 5358165,
    "Bricks101_1K-JPG.zip": 7820813,
    "Bricks054_1K-JPG.zip": 8173230,
    "Rock004_1K-JPG.zip": 9152146,
    "Ground104_1K-JPG.zip": 9758643,
    "Plaster002_1K-JPG.zip": 7519098,
    "Plaster003_1K-JPG.zip": 7879772,
    "Planks021_1K-JPG.zip": 7052612,
    "Wood090A_1K-JPG.zip": 4606245,
    # die elf 2K-Texturen, gemessen am 22.12.2026 (A1364)
    "Concrete037_2K-JPG.zip": 36025227,
    "Concrete002_2K-JPG.zip": 11724528,
    "Wood096_2K-JPG.zip": 19620619,
    "Bricks101_2K-JPG.zip": 26589822,
    "Bricks054_2K-JPG.zip": 27745852,
    "Rock004_2K-JPG.zip": 29125502,
    "Ground104_2K-JPG.zip": 34413602,
    "Plaster002_2K-JPG.zip": 25963880,
    "Plaster003_2K-JPG.zip": 28188021,
    "Planks021_2K-JPG.zip": 24271542,
    "Wood090A_2K-JPG.zip": 16878767,
}


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _inhalt(n: int) -> bytes:
    """Ein Inhalt genau ``n`` Bytes lang, nicht periodisch mit der Blockgrösse."""
    muster = bytes(range(251))
    return (muster * (n // 251 + 1))[:n]


# =========================================================================== lokaler Server (127.0.0.1)

class _Server:
    """Liefert Dateien; ``anhang[pfad] = (kopf, n)`` liefert ``kopf`` plus ``n`` Bytes Anhang in Blöcken.

    ``mit_laenge``: ehrlicher ``Content-Length`` über alles (Kopf plus Anhang); sonst keine Längenangabe, die
    Antwort endet mit dem Schliessen der Verbindung."""

    def __init__(self, adresse: str = "127.0.0.1"):
        self.adresse = adresse
        self.dateien: dict[str, bytes] = {}
        self.anhang: dict[str, tuple[bytes, int]] = {}
        self.weiter: dict[str, str] = {}
        self.mit_laenge = True
        self.log: list[str] = []
        self.gesendet = 0
        aussen = self

        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802
                aussen.log.append(self.path)
                try:
                    if self.path in aussen.weiter:
                        self.send_response(302)
                        self.send_header("Location", aussen.weiter[self.path])
                        self.send_header("Content-Length", "0")
                        self.end_headers()
                    elif self.path in aussen.anhang:
                        kopf, n = aussen.anhang[self.path]
                        self.send_response(200)
                        if aussen.mit_laenge:
                            self.send_header("Content-Length", str(len(kopf) + n))
                        self.end_headers()
                        self.wfile.write(kopf)
                        aussen.gesendet += len(kopf)
                        rest = n
                        while rest > 0:
                            block = b"A" * min(MIB, rest)
                            self.wfile.write(block)
                            aussen.gesendet += len(block)
                            rest -= len(block)
                        self.close_connection = True
                    elif self.path in aussen.dateien:
                        daten = aussen.dateien[self.path]
                        self.send_response(200)
                        if aussen.mit_laenge:
                            self.send_header("Content-Length", str(len(daten)))
                        self.end_headers()
                        self.wfile.write(daten)
                        self.close_connection = True
                    else:
                        self.send_response(404)
                        self.send_header("Content-Length", "0")
                        self.end_headers()
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                    pass   # der Abnehmer hat früh abgebrochen: genau das soll geschehen

            def log_message(self, *a):
                pass

        self.srv = http.server.ThreadingHTTPServer((adresse, 0), H)
        self.srv.daemon_threads = True
        self.port = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()

    def url(self, pfad: str, host: str | None = None) -> str:
        return f"http://{host or self.adresse}:{self.port}{pfad}"

    def stop(self) -> None:
        self.srv.shutdown()
        self.srv.server_close()


@pytest.fixture
def server():
    s = _Server()
    yield s
    s.stop()


class _Spaeher:
    """Ersetzt ``open`` im Modul und zählt die Bytes, die in ``.teil``-Dateien geschrieben werden."""

    def __init__(self, modul=B):
        self.modul = modul
        self.bytes = 0
        self.dateien: list[str] = []

    def __call__(self, datei, modus="r", *a, **k):
        f = open(datei, modus, *a, **k)
        if "w" not in modus or not str(datei).endswith(".teil"):
            return f
        self.dateien.append(str(datei))
        return _Zaehlend(f, self)


class _Zaehlend:
    def __init__(self, f, sp):
        self._f, self._sp = f, sp

    def write(self, b):
        self._sp.bytes += len(b)
        return self._f.write(b)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self._f.close()
        return False

    def __getattr__(self, n):
        return getattr(self._f, n)


@pytest.fixture
def spaeher(monkeypatch):
    sp = _Spaeher()
    monkeypatch.setattr(B, "open", sp, raising=False)
    return sp


def _teile(ordner: Path) -> list[Path]:
    return [p for p in ordner.rglob("*.teil")]


def _datei(schluessel: str, name: str, url: str, daten: bytes, groesse: int | None = None, *, kurz: str = "x",
           sha: str | None = None) -> B.Datei:
    return B.Datei(schluessel, name, url, sha or _sha(daten), kurz, len(daten) if groesse is None else groesse)


def _lauf(tmp_path: Path, dateien: tuple, **kw) -> B.Lauf:
    return B.Lauf(ordner=tmp_path / "bausteine", dateien=dateien, hosts=frozenset({"127.0.0.1", "127.0.0.2"}),
                  schemata=("http",), op=B.oeffner(http_erlaubt=True), **kw)


# =========================================================================== 1 · Obergrenze (Satz 1)

@pytest.mark.parametrize("mit_laenge", [True, False], ids=["ehrliche-laenge", "ohne-laenge"])
def test_satz1_antwort_mit_64_mb_anhang_bricht_ab_und_laesst_nichts_liegen(
        monkeypatch, server, spaeher, tmp_path, capsys, mit_laenge):
    """Der Server liefert die echte Datei plus 64 MB. Auf der Platte liegt nie mehr als die erwartete Grösse (und nie
    mehr als die Grösse plus ein Lesepuffer), keine ``.teil``-Datei bleibt, der Satz nennt den Baustein, Ausgang 3."""
    monkeypatch.setattr(B, "GEHOLT", ("himmel",))
    echt = _inhalt(2 * MIB + 17)
    server.mit_laenge = mit_laenge
    server.anhang["/x.hdr"] = (echt, 64 * MIB)
    lauf = _lauf(tmp_path, (_datei("himmel", "x.hdr", server.url("/x.hdr"), echt, kurz="morgen"),))
    assert B.holen(lauf) == 3
    err = capsys.readouterr().err
    assert "Himmelsbilder" in err and "x.hdr" in err, err
    assert f"Soll {len(echt)} Bytes" in err, err
    assert spaeher.bytes <= len(echt) + MIB, (spaeher.bytes, len(echt))
    assert spaeher.bytes <= len(echt), "der Anhang wird nicht einmal angefangen zu schreiben"
    assert _teile(tmp_path) == [] and not (lauf.ordner / "himmel" / "x.hdr").exists()
    assert server.gesendet < len(echt) + 64 * MIB, "der Abnehmer hat den Anhang nicht ganz abgenommen"


def test_satz1_ohne_tabellengroesse_gilt_die_harte_obergrenze(monkeypatch, server, spaeher, tmp_path):
    """Ruft jemand ``lade`` ohne Grösse auf (Proben, fremde Aufrufer), gilt ``MAX_DATEI``, nie «unbegrenzt»."""
    monkeypatch.setattr(B, "MAX_DATEI", 2 * MIB)
    gross = _inhalt(5 * MIB)
    server.dateien["/g"] = gross
    with pytest.raises(B.Fehler, match="grösser als erwartet"):
        B.lade(server.url("/g"), tmp_path / "g", _sha(gross), hosts=frozenset({"127.0.0.1"}), schemata=("http",),
               op=B.oeffner(http_erlaubt=True))
    assert spaeher.bytes <= 2 * MIB and _teile(tmp_path) == [] and not (tmp_path / "g").exists()


def test_satz1_der_satz_nennt_soll_und_stand(server, tmp_path):
    echt = _inhalt(1000)
    server.dateien["/k"] = echt + b"ueberhang"
    with pytest.raises(B.Fehler) as e:
        B.lade(server.url("/k"), tmp_path / "k", _sha(echt), hosts=frozenset({"127.0.0.1"}), schemata=("http",),
               op=B.oeffner(http_erlaubt=True), groesse=1000)
    assert "Soll 1000 Bytes" in str(e.value) and "Stand" in str(e.value), str(e.value)


# =========================================================================== 2 · Die Grösse stimmt genau (Satz 2)

GROESSEN = [1, 4096, MIB - 1, MIB, MIB + 1, 3 * MIB + 5]


@pytest.mark.parametrize("n", GROESSEN)
def test_satz2_eine_antwort_genau_der_erwarteten_groesse_laedt_und_besteht_die_pruefsumme(server, tmp_path, n):
    daten = _inhalt(n)
    server.dateien["/d"] = daten
    ziel = tmp_path / "ordner" / "d"
    B.lade(server.url("/d"), ziel, _sha(daten), hosts=frozenset({"127.0.0.1"}), schemata=("http",),
           op=B.oeffner(http_erlaubt=True), groesse=n)
    assert ziel.read_bytes() == daten and _teile(tmp_path) == []


@pytest.mark.parametrize("n", GROESSEN)
def test_satz2_ein_byte_zu_viel_wird_abgelehnt_auch_wenn_die_pruefsumme_zur_antwort_passt(server, tmp_path, n):
    """Die Prüfsumme gehört hier zur zu langen Antwort: nur die Grösse kann sie ablehnen."""
    daten = _inhalt(n + 1)
    server.dateien["/d"] = daten
    with pytest.raises(B.Fehler, match="grösser als erwartet"):
        B.lade(server.url("/d"), tmp_path / "d", _sha(daten), hosts=frozenset({"127.0.0.1"}), schemata=("http",),
               op=B.oeffner(http_erlaubt=True), groesse=n)
    assert _teile(tmp_path) == [] and not (tmp_path / "d").exists()


@pytest.mark.parametrize("n", GROESSEN)
def test_satz2_ein_byte_zu_wenig_wird_abgelehnt_auch_wenn_die_pruefsumme_zur_antwort_passt(server, tmp_path, n):
    daten = _inhalt(n - 1)
    server.dateien["/d"] = daten
    with pytest.raises(B.Fehler, match="kürzer als erwartet"):
        B.lade(server.url("/d"), tmp_path / "d", _sha(daten), hosts=frozenset({"127.0.0.1"}), schemata=("http",),
               op=B.oeffner(http_erlaubt=True), groesse=n)
    assert _teile(tmp_path) == [] and not (tmp_path / "d").exists()


@pytest.mark.parametrize("schlecht", [-1, 0, 1.5, "7", True])
def test_satz2_eine_unbrauchbare_groesse_ist_ein_fehler_vor_dem_abruf(server, tmp_path, schlecht):
    server.dateien["/d"] = b"x"
    with pytest.raises(B.Fehler, match="Grösse"):
        B.lade(server.url("/d"), tmp_path / "d", _sha(b"x"), hosts=frozenset({"127.0.0.1"}), schemata=("http",),
               op=B.oeffner(http_erlaubt=True), groesse=schlecht)
    assert server.log == []


def _tar_xz(top: str) -> bytes:
    roh = io.BytesIO()
    with tarfile.open(fileobj=roh, mode="w:xz") as t:
        inhalt = b"#!/bin/sh\nexit 0\n"
        m = tarfile.TarInfo(f"{top}/blender")
        m.size, m.mode = len(inhalt), 0o755
        t.addfile(m, io.BytesIO(inhalt))
    return roh.getvalue()


def _zip(basis: str) -> bytes:
    roh = io.BytesIO()
    with zipfile.ZipFile(roh, "w") as z:
        z.writestr(f"{basis}_Color.jpg", b"farbe")
    return roh.getvalue()


def test_satz2_jeder_holer_laedt_mit_der_groesse_seiner_tabellenzeile(server, tmp_path):
    """Himmel, Texturen und Blender gehen je durch ihren echten Holer; die Grösse der Zeile reicht bis ``lade``."""
    himmel = _inhalt(300_000 + 3)
    zipp = _zip("Concrete037_1K-JPG")
    tar = _tar_xz("blender-5.2.2-linux-x64")
    server.dateien.update({"/h.hdr": himmel, "/Concrete037_1K-JPG.zip": zipp, "/blender-5.2.2-linux-x64.tar.xz": tar})
    dateien = (
        _datei("blender", "blender-5.2.2-linux-x64.tar.xz", server.url("/blender-5.2.2-linux-x64.tar.xz"), tar),
        _datei("himmel", "h.hdr", server.url("/h.hdr"), himmel, kurz="morgen"),
        _datei("material", "Concrete037_1K-JPG.zip", server.url("/Concrete037_1K-JPG.zip"), zipp, kurz="beton"),
    )
    lauf = _lauf(tmp_path, dateien)
    B.hole_himmel(lauf)
    B.hole_material(lauf)
    B.hole_blender(lauf)
    assert (lauf.ordner / "himmel" / "h.hdr").read_bytes() == himmel
    assert (lauf.ordner / "material" / "beton__Concrete037_1K-JPG_Color.jpg").read_bytes() == b"farbe"
    assert (lauf.ordner / "blender" / "blender-5.2.2-linux-x64" / "blender").is_file()
    assert _teile(tmp_path) == []


@pytest.mark.parametrize("holer,schluessel,name", [
    (B.hole_himmel, "himmel", "h.hdr"),
    (B.hole_material, "material", "Concrete037_1K-JPG.zip"),
    (B.hole_blender, "blender", "blender-5.2.2-linux-x64.tar.xz"),
])
def test_satz2_jeder_holer_reicht_die_groesse_durch_und_lehnt_den_anhang_ab(server, tmp_path, holer, schluessel, name):
    echt = _inhalt(100_000)
    server.dateien["/" + name] = echt + b"anhang"
    lauf = _lauf(tmp_path, (_datei(schluessel, name, server.url("/" + name), echt),))
    with pytest.raises(B.Fehler, match="grösser als erwartet"):
        holer(lauf)
    assert _teile(tmp_path) == []


def test_satz2_die_echte_tabelle_traegt_fuer_jede_zeile_ihre_gemessene_groesse():
    assert {f.datei: f.groesse for f in B.DATEIEN} == GEMESSEN
    assert all(isinstance(f.groesse, int) and 0 < f.groesse <= B.MAX_DATEI for f in B.DATEIEN)
    assert len(B.DATEIEN) == 39 and B.MAX_DATEI >= max(GEMESSEN.values())


def test_satz2_die_tabelle_wird_auch_auf_die_groesse_geprueft(tmp_path):
    echt = B.DATEIEN[1]
    for schlecht in (-5, 1.5, "7", True):
        kaputt = B.Datei(echt.schluessel, echt.datei, echt.adresse, echt.sha256, echt.name, schlecht)
        with pytest.raises(B.Abgewiesen, match="Tabelle"):
            B.tabelle_pruefen(B.Lauf(ordner=tmp_path, dateien=(kaputt,)))
    B.tabelle_pruefen(B.Lauf(ordner=tmp_path))   # die echte Tabelle besteht


def test_satz2_main_nimmt_die_groesse_nur_aus_der_tabelle():
    """``Lauf.lade`` kennt keine zweite Quelle für die Grösse: sie kommt als Wert der Tabellenzeile."""
    import inspect
    assert "groesse" in inspect.signature(B.Lauf.lade).parameters
    assert "groesse" in inspect.signature(B.lade).parameters
    import ast
    import textwrap
    f = ast.parse(textwrap.dedent(inspect.getsource(B.lade))).body[0]
    f.body = f.body[1:]   # ohne den Docstring, der die Regel nennt
    assert "content-length" not in ast.unparse(f).lower()
    assert not [n for n in ast.walk(f) if isinstance(n, ast.Attribute) and n.attr in ("headers", "getheader", "info")]


# =========================================================================== 3 · Schrittzahl (Satz 3)

class _Umweg:
    """Drei Server: Ursprung (127.0.0.1), ein fremder Quell-Host (127.0.0.2) und das Ziel (localhost)."""

    DATEI = "Concrete037_1K-JPG.zip"
    ZIEL_PFAD = "/file/ambientCG-Web/download/Concrete037_k1/" + DATEI
    START = f"/get?file={DATEI}"
    INHALT = b"die-textur-nach-dem-umweg"

    def __init__(self, B_=B):
        self.B = B_
        self.ursprung, self.fremd, self.ziel = _Server(), _Server("127.0.0.2"), _Server()
        self.paar = B_.Umweg(schema="http", von="127.0.0.1", von_port=self.ursprung.port, nach="localhost",
                             nach_port=self.ziel.port, pfad="/file/ambientCG-Web/download/")
        self.ziel.dateien[self.ZIEL_PFAD] = self.INHALT
        self.ziel_url = self.ziel.url(self.ZIEL_PFAD, host="localhost")

    def freizuegig(self) -> urllib.request.OpenerDirector:
        """Ein Öffner, der jeder Weiterleitung folgt (Gegenprobe zur ersten Schicht, dem Umleiter)."""
        o = urllib.request.OpenerDirector()
        for h in (urllib.request.ProxyHandler({}), urllib.request.HTTPHandler(),
                  urllib.request.HTTPDefaultErrorHandler(), urllib.request.HTTPRedirectHandler(),
                  urllib.request.HTTPErrorProcessor()):
            o.add_handler(h)
        return o

    def lade(self, tmp_path: Path, op=None):
        ziel = tmp_path / "_zips" / self.DATEI
        self.B.lade(self.ursprung.url(self.START), ziel, _sha(self.INHALT), hosts=frozenset({"127.0.0.1"}),
                    schemata=("http",), op=op or self.freizuegig(), umwege=(self.paar,), groesse=len(self.INHALT))
        return ziel

    def stop(self):
        for s in (self.ursprung, self.fremd, self.ziel):
            s.stop()


@pytest.fixture
def umweg():
    u = _Umweg()
    yield u
    u.stop()


def test_satz3_ursprung_fremder_host_ziel_wird_auch_vom_freizuegigen_oeffner_abgelehnt(umweg, tmp_path):
    umweg.ursprung.weiter[umweg.START] = umweg.fremd.url("/mitte")
    umweg.fremd.weiter["/mitte"] = umweg.ziel_url
    with pytest.raises(B.Fehler, match="mehr als ein Umweg"):
        umweg.lade(tmp_path)
    assert [p for p in tmp_path.rglob("*") if p.is_file()] == []


def test_satz3_zwei_schritte_am_selben_host_vor_dem_ziel_werden_abgelehnt(umweg, tmp_path):
    umweg.ursprung.weiter[umweg.START] = umweg.ursprung.url("/hier")
    umweg.ursprung.weiter["/hier"] = umweg.ziel_url
    with pytest.raises(B.Fehler, match="mehr als ein Umweg"):
        umweg.lade(tmp_path)
    assert [p for p in tmp_path.rglob("*") if p.is_file()] == []


def test_satz3_ein_einziger_umweg_laedt_auch_mit_dem_freizuegigen_oeffner(umweg, tmp_path):
    umweg.ursprung.weiter[umweg.START] = umweg.ziel_url
    assert umweg.lade(tmp_path).read_bytes() == umweg.INHALT


def test_satz3_eine_weiterleitung_am_selben_host_bleibt_wie_bisher_erlaubt(umweg, tmp_path):
    umweg.ursprung.weiter[umweg.START] = umweg.ursprung.url("/hier")
    umweg.ursprung.weiter["/hier"] = umweg.ursprung.url("/dort")
    umweg.ursprung.dateien["/dort"] = umweg.INHALT
    assert umweg.lade(tmp_path).read_bytes() == umweg.INHALT


def test_satz3_mit_dem_festen_oeffner_bleibt_die_kette_schon_in_der_ersten_schicht_draussen(umweg, tmp_path):
    umweg.ursprung.weiter[umweg.START] = umweg.fremd.url("/mitte")
    umweg.fremd.weiter["/mitte"] = umweg.ziel_url
    with pytest.raises(B.Fehler):
        umweg.lade(tmp_path, op=B.oeffner(http_erlaubt=True, umwege=(umweg.paar,)))
    assert umweg.fremd.log == [] and umweg.ziel.log == []


def test_satz3_die_pruefung_selbst_zaehlt_die_schritte():
    start = "https://ambientcg.com/get?file=Concrete037_1K-JPG.zip"
    ende = ("https://acg-download.struffelproductions.com/file/ambientCG-Web/download/"
            "Concrete037_x/Concrete037_1K-JPG.zip")
    args = (start, ende, B.ABRUF_HOSTS, ("https",), B.UMWEGE)
    B._endadresse_pruefen(*args, 1)
    B._endadresse_pruefen(*args)      # ohne Zählung wie bisher
    for n in (2, 3):
        with pytest.raises(B.Fehler, match="mehr als ein Umweg"):
            B._endadresse_pruefen(*args, n)


def test_satz3_der_oeffner_des_aufrufers_bleibt_unverändert(umweg, tmp_path):
    op = umweg.freizuegig()
    umweg.ursprung.weiter[umweg.START] = umweg.ziel_url
    vorher = dict(vars(op))
    umweg.lade(tmp_path, op=op)
    assert dict(vars(op)) == vorher and "open" not in vars(op)
    umweg.ursprung.weiter[umweg.START] = umweg.fremd.url("/mitte")
    umweg.fremd.weiter["/mitte"] = umweg.ziel_url
    with pytest.raises(B.Fehler):
        umweg.lade(tmp_path / "zwei", op=op)
    assert dict(vars(op)) == vorher and "open" not in vars(op), "auch nach einer Ablehnung"


# =========================================================================== 4 · Sabotagen (Satz 5)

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
    rot: list[str] = []
    s = _Server()
    echt = _inhalt(2 * MIB + 17)
    s.anhang["/anhang"] = (echt, 8 * MIB)          # ehrliche Content-Length über Kopf und Anhang
    sp = _Spaeher(M)
    M.open = sp
    try:
        try:
            M.lade(s.url("/anhang"), tmp_path / "a" / "x", _sha(echt), hosts=frozenset({"127.0.0.1"}),
                   schemata=("http",), op=M.oeffner(http_erlaubt=True), groesse=len(echt))
            rot.append("anhang-wird-abgebrochen")
        except M.Fehler:
            if sp.bytes > len(echt) or list((tmp_path / "a").rglob("*")):
                rot.append("anhang-wird-abgebrochen")
    finally:
        del M.open
        s.stop()
    u = _Umweg(M)
    try:
        u.ursprung.weiter[u.START] = u.fremd.url("/mitte")
        u.fremd.weiter["/mitte"] = u.ziel_url
        try:
            u.lade(tmp_path / "k")
            rot.append("kette-mit-fremdem-host")
        except M.Fehler:
            if [p for p in (tmp_path / "k").rglob("*") if p.is_file()]:
                rot.append("kette-mit-fremdem-host")
        u.ursprung.weiter[u.START] = u.ziel_url
        try:
            if u.lade(tmp_path / "e").read_bytes() != u.INHALT:
                rot.append("ein-umweg-laedt")
        except M.Fehler:
            rot.append("ein-umweg-laedt")
    finally:
        u.stop()
    return rot


def test_die_kernfaelle_sind_am_echten_modul_alle_gruen(tmp_path):
    assert _faelle(_lade_modul(MODUL.read_text(encoding="utf-8"), "echt_a1240"), tmp_path) == []


# Die Muster stehen in Stücken, damit sie im Quelltext dieser Datei nur an ihrer echten Stelle stehen.
SABOTAGEN = {
    # 1 · Obergrenze entfernt: der Lauf prüft nicht mehr, ob mehr kommt als erwartet
    "obergrenze-entfernt": ("if gelesen " + "> grenze:", "if False:"),
    # 2 · Grösse aus Content-Length statt aus der Tabelle
    "groesse-aus-content-length": ("if gelesen " + "> grenze:",
                                   "if gelesen > int(q.headers.get('Content-Length') or grenze):"),
    # 3 · Schrittzahl nicht geprüft
    "schrittzahl-nicht-geprueft": ("if schritte is not None " + "and schritte != 1:", "if False:"),
}
ROT_ERWARTET = {
    "obergrenze-entfernt": "anhang-wird-abgebrochen",
    "groesse-aus-content-length": "anhang-wird-abgebrochen",
    "schrittzahl-nicht-geprueft": "kette-mit-fremdem-host",
}


@pytest.mark.parametrize("name", sorted(SABOTAGEN))
def test_satz5_jede_sabotage_ist_einzeln_rot(tmp_path, name):
    alt, neu = SABOTAGEN[name]
    kaputt = _sabotiere(MODUL.read_text(encoding="utf-8"), alt, neu)
    rot = _faelle(_lade_modul(kaputt, "sabotiert_" + name.replace("-", "_")), tmp_path)
    assert rot == [ROT_ERWARTET[name]], f"Sabotage «{name}»: rot ist {rot}, erwartet nur {ROT_ERWARTET[name]}"
