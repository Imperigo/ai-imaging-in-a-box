"""A1432: Der Knopf «Bericht herunterladen» bleibt an seinem Platz, wenn das Bild darüber kommt.

Das Bild der Unterlage steht über dem Knopf. Bis dahin brauchte es erst Platz, wenn es geladen
war; dann rutschte der Knopf weg, und ein Klick gleich nach dem Öffnen traf nichts (A1422).
"""
from __future__ import annotations

import io
import json
import os
import struct
import threading
import time
import tracemalloc
import urllib.parse
import urllib.request
import zlib
from pathlib import Path

import pytest

import test_a1285_bericht_knopf as a1285
from conftest import _mini_png
from test_a1285_bericht_knopf import (KNOPF, _Ablage, _Flaeche, _mappe, _Offen,  # noqa: F401
                                      browser, server_modul)

#: Wo der Knopf in der Seite steht, unabhängig vom Rollen.
OBEN = f"document.querySelector('{KNOPF}').getBoundingClientRect().top + scrollY"
#: Das Bild ist da, und die Seite hat sein ``load`` schon verarbeitet: Erst dann nimmt die Tafel Striche an.
GELADEN = ("document.getElementById('unterlagenbild').naturalWidth > 0"
           " && !document.getElementById('tafel').style.pointerEvents")
FELD = "document.querySelector('.zeichenflaeche').getBoundingClientRect()"
SATZ = "document.getElementById('unterlagensatz')"
TAFEL = "document.elementFromPoint(r.left + r.width / 2, r.top + 40).id"


@pytest.fixture
def bilder(server_modul, monkeypatch):  # noqa: F811
    """Kein Bild kommt, bis die Probe es freigibt; ``frei.schon`` nennt Ausnahmen."""
    frei, echt = threading.Event(), server_modul.Flaeche.do_GET
    frei.schon = set()

    def warte(anfrage):
        name = urllib.parse.parse_qs(urllib.parse.urlparse(anfrage.path).query).get("name", [""])[0]
        if anfrage.path.startswith("/bild") and name not in frei.schon:
            assert frei.wait(30), "die Probe hat die Bilder nicht freigegeben"
        echt(anfrage)

    monkeypatch.setattr(server_modul.Flaeche, "do_GET", warte)
    yield frei
    frei.set()


def _gleiche_groesse(mappe: Path, breite: int, hoehe: int) -> None:
    for datei in mappe.rglob("*.png"):
        datei.write_bytes(_mini_png(breite, hoehe))


def _ruhig(tab) -> float:
    """Die Lage des Knopfs, sobald sie sich über zwei Bilder des Browsers nicht mehr ändert."""
    alt = None
    for _ in range(100):
        neu = tab.werte(OBEN)
        if neu == alt:
            return neu
        alt = neu
        time.sleep(0.05)
    raise AssertionError("der Knopf kommt nicht zur Ruhe")


# ============================================================ Satz 1: der Platz ist reserviert

@pytest.mark.parametrize("fenster", [(1024, 640), (390, 780)], ids=["breit", "schmal"])
@pytest.mark.parametrize("bild", [(480, 270), (300, 500), (997, 331)],
                         ids=["quer", "hoch", "krumm"])
def test_der_knopf_bleibt_wenn_das_bild_kommt(
        browser, server_modul, bilder, tmp_path, bild, fenster):  # noqa: F811
    mappe = _mappe(tmp_path)
    _gleiche_groesse(mappe, *bild)
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse, *fenster) as tab:
        vorher = _ruhig(tab)
        assert not tab.werte(GELADEN)
        bilder.set()
        tab.warte_auf(GELADEN)
        assert abs(_ruhig(tab) - vorher) <= 1
        # Und das Bild steht unverzerrt und ganz im Feld.
        r = tab.werte(f"(() => {{ const r = {FELD}; return [r.width - 2, r.height - 2]; }})()")
        assert r[1] == pytest.approx(r[0] * bild[1] / bild[0], abs=1)


def test_ein_klick_vor_dem_bild_laedt_den_bericht(
        browser, server_modul, bilder, tmp_path):  # noqa: F811
    """Der Ablauf aus A1422: hinrollen, dann kommt das Bild, dann erst der Klick an dieser Stelle."""
    with _Flaeche(server_modul, _mappe(tmp_path)) as adresse, _Offen(browser, adresse) as tab:
        ablage = _Ablage(tab, tmp_path / "geladen")
        tab.werte(f"document.querySelector('{KNOPF}').scrollIntoView({{block: 'center'}})")
        x, y = tab.werte(f"(() => {{ const r = document.querySelector('{KNOPF}')"
                         ".getBoundingClientRect();"
                         " return [r.left + r.width / 2, r.top + r.height / 2]; })()")
        bilder.set()
        tab.warte_auf(GELADEN)
        _ruhig(tab)
        for art in ("mousePressed", "mouseReleased"):
            tab.rufe("Input.dispatchMouseEvent", type=art, x=x, y=y, button="left", clickCount=1)
        assert ablage.warte()[0].name == "Pruefbericht Atelier.pdf"


def test_eine_andere_unterlage_hat_sofort_ihren_platz(
        browser, server_modul, bilder, tmp_path):  # noqa: F811
    mappe = _mappe(tmp_path)
    namen = [b["bild"] for b in json.loads((mappe / "projekt.json").read_text())["bilder"]]
    (mappe / namen[1]).write_bytes(_mini_png(300, 400))
    bilder.schon.add(namen[0])
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse) as tab:
        tab.warte_auf(GELADEN)
        tab.werte("(() => { const w = document.getElementById('unterlage');"
                  f" w.value = {json.dumps(namen[1])}; w.dispatchEvent(new Event('change')); }})()")
        vorher = _ruhig(tab)
        bilder.set()
        tab.warte_auf("document.getElementById('unterlagenbild').naturalHeight === 400")
        tab.warte_auf(GELADEN)
        assert abs(_ruhig(tab) - vorher) <= 1


def test_der_satz_zum_fehlenden_bild_gilt_nicht_dem_naechsten(
        browser, server_modul, bilder, tmp_path):  # noqa: F811
    mappe = _mappe(tmp_path)
    namen = [b["bild"] for b in json.loads((mappe / "projekt.json").read_text())["bilder"]]
    bilder.schon.add(namen[0])
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse) as tab:
        tab.warte_auf(GELADEN)
        tab.werte("document.getElementById('unterlagenbild').dispatchEvent(new Event('error'))")
        assert not tab.werte(f"{SATZ}.hidden")
        tab.werte("(() => { const w = document.getElementById('unterlage');"
                  f" w.value = {json.dumps(namen[1])}; w.dispatchEvent(new Event('change')); }})()")
        assert tab.werte(f"{SATZ}.hidden")
        bilder.set()
        tab.warte_auf("getComputedStyle(document.getElementById('tafel')).pointerEvents === 'auto'")
        assert "nicht laden" not in tab.werte("document.getElementById('stand').textContent")


def test_vor_dem_bild_nimmt_die_tafel_keinen_strich_an(
        browser, server_modul, bilder, tmp_path):  # noqa: F811
    """Sonst ginge der Strich verloren: Mit dem Bild bekommt die Tafel dessen Grösse und ist leer."""
    lage = (f"(() => {{ document.querySelector('.zeichenflaeche').scrollIntoView();"
            f" const r = {FELD}; return {TAFEL}; }})()")
    with _Flaeche(server_modul, _mappe(tmp_path)) as adresse, _Offen(browser, adresse) as tab:
        assert tab.werte(lage) != "tafel"
        bilder.set()
        tab.warte_auf(GELADEN)
        assert tab.werte(lage) == "tafel"


# ================================================== Satz 2: fehlt das Bild, bleibt der Knopf auch

@pytest.mark.parametrize("fenster", [(1024, 640), (860, 640), (390, 780), (360, 780)],
                         ids=["breit", "Tablet", "schmal", "schmaler"])
def test_kommt_das_bild_nicht_steht_ein_satz_da_und_der_knopf_bleibt(
        browser, server_modul, bilder, tmp_path, fenster):  # noqa: F811
    mappe = _mappe(tmp_path)
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse, *fenster) as tab:
        vorher = _ruhig(tab)
        assert tab.werte(f"{SATZ}.hidden")
        inhalt = {p: p.read_bytes() for p in mappe.rglob("*.png")}
        for p in inhalt:
            p.unlink()
        bilder.set()
        tab.warte_auf(f"!{SATZ}.hidden")
        assert abs(_ruhig(tab) - vorher) <= 1
        assert tab.werte("getComputedStyle(document.getElementById('unterlagenbild')).visibility") \
            == "hidden"
        assert "liess sich nicht laden" in tab.werte(f"{SATZ}.textContent")
        assert tab.werte(f"""(() => {{ const f = {FELD}, s = {SATZ}.getBoundingClientRect();
            return s.height > 0 && s.top >= f.top && s.bottom <= f.bottom; }})()""")
        # Auch im Kopf steht es, ohne dort eine Zeile umzubrechen, und der Weg zum Bild bleibt.
        kopf = tab.werte("document.getElementById('stand').textContent")
        assert "3 Bilder ansehen" in kopf and "Die Unterlage liess sich nicht laden" in kopf
        # Auf ein fehlendes Bild wird nicht gezeichnet.
        assert tab.werte("getComputedStyle(document.getElementById('tafel')).pointerEvents") == "none"
        # Liegt es wieder da, geht der Satz weg, und der Knopf bleibt wieder.
        for p, roh in inhalt.items():
            p.write_bytes(roh)
        tab.werte("laden()")
        tab.warte_auf(GELADEN)
        assert tab.werte(f"{SATZ}.hidden")
        assert tab.werte("getComputedStyle(document.getElementById('unterlagenbild')).visibility") \
            == "visible"
        assert "nicht laden" not in tab.werte("document.getElementById('stand').textContent")
        assert abs(_ruhig(tab) - vorher) <= 1
        assert tab.werte("getComputedStyle(document.getElementById('tafel')).pointerEvents") == "auto"


WARTET = "Das Bild wird noch geladen …"
FEHLT = "Dieses Bild liess sich nicht laden. Beim nächsten Laden der Mappe wird es neu versucht."


def test_haengt_das_bild_steht_der_grund_da_und_der_knopf_bleibt(
        browser, server_modul, bilder, tmp_path):  # noqa: F811
    with _Flaeche(server_modul, _mappe(tmp_path)) as adresse, _Offen(browser, adresse) as tab:
        vorher = _ruhig(tab)
        tab.warte_auf(f"!{SATZ}.hidden")
        assert tab.werte(f"{SATZ}.textContent") == WARTET
        assert abs(_ruhig(tab) - vorher) <= 1
        bilder.set()
        tab.warte_auf(GELADEN)
        assert tab.werte(f"{SATZ}.hidden")
        time.sleep(2.5)                              # die Uhr ist abgestellt, der Satz kommt nicht wieder
        assert tab.werte(f"{SATZ}.hidden") and abs(_ruhig(tab) - vorher) <= 1


@pytest.mark.parametrize("da", [True, False], ids=["geladen", "fehlt"])
def test_kommt_die_antwort_rasch_bleibt_der_wartesatz_weg(
        browser, server_modul, bilder, tmp_path, da):  # noqa: F811
    mappe = _mappe(tmp_path)
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse) as tab:
        for datei in mappe.rglob("*.png") if not da else ():
            datei.unlink()
        bilder.set()
        tab.warte_auf(GELADEN if da else f"!{SATZ}.hidden")
        time.sleep(2.5)
        assert tab.werte(f"{SATZ}.textContent") == ("" if da else FEHLT)


def test_kommt_ein_haengendes_bild_doch_nicht_steht_der_andere_satz_da(
        browser, server_modul, bilder, tmp_path):  # noqa: F811
    mappe = _mappe(tmp_path)
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse) as tab:
        tab.warte_auf(f"!{SATZ}.hidden")
        for datei in mappe.rglob("*.png"):
            datei.unlink()
        bilder.set()
        tab.warte_auf(f"{SATZ}.textContent === {json.dumps(FEHLT)}")


# ======================================================= ohne Masse bleibt alles, wie es war

@pytest.fixture
def ohne_masse(server_modul, monkeypatch):  # noqa: F811
    monkeypatch.setattr(server_modul, "bildmasse", lambda pfad: None)


def test_ohne_masse_kommt_das_bild_wie_bisher(
        browser, server_modul, bilder, ohne_masse, tmp_path):  # noqa: F811
    """Nichts wird geraten: Platz gibt es, sobald das Bild seine Masse selbst mitbringt."""
    with _Flaeche(server_modul, _mappe(tmp_path)) as adresse, _Offen(browser, adresse) as tab:
        time.sleep(2.5)
        assert tab.werte(f"{FELD}.height") == 2                    # nur der Rand
        assert tab.werte(f"{SATZ}.hidden"), "Ohne Platz schöbe der Wartesatz den Knopf weg."
        bilder.set()
        tab.warte_auf(GELADEN)
        _ruhig(tab)
        b, h = tab.werte(f"(() => {{ const r = {FELD}; return [r.width - 2, r.height - 2]; }})()")
        assert h == pytest.approx(b * 270 / 480, abs=1)


def test_ohne_masse_und_ohne_bild_steht_der_satz_trotzdem_lesbar_da(
        browser, server_modul, bilder, ohne_masse, tmp_path):  # noqa: F811
    mappe = _mappe(tmp_path)
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse) as tab:
        for datei in mappe.rglob("*.png"):
            datei.unlink()
        bilder.set()
        tab.warte_auf(f"!{SATZ}.hidden")
        assert tab.werte(f"""(() => {{ const f = {FELD}, s = {SATZ}.getBoundingClientRect();
            return s.height > 10 && s.top >= f.top && s.bottom <= f.bottom; }})()""")


def test_eine_kaputte_und_eine_fehlende_datei_stoeren_das_oeffnen_nicht(
        browser, server_modul, tmp_path):  # noqa: F811
    mappe = _mappe(tmp_path)
    namen = [b["bild"] for b in json.loads((mappe / "projekt.json").read_text())["bilder"]]
    (mappe / namen[0]).write_bytes(_mini_png(480, 270)[:20])
    (mappe / namen[1]).unlink()
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse) as tab:
        tab.warte_auf(GELADEN)
        assert tab.werte("[...document.getElementById('unterlage').options].map(o => o.value)") \
            == [namen[2]]
        assert tab.werte("document.querySelectorAll('#bilder .bild').length") == 3


# =============================================================== woher die Seite die Masse hat

def _jpeg(breite: int, hoehe: int, drehung: int | None = None, ordnung: str = ">") -> bytes:
    """Kopf, auf Wunsch EXIF mit Drehung, ein Beiblock mit falscher Fährte, dann die Masse."""
    exif = b""
    if drehung:
        tiff = ((b"MM\x00*" if ordnung == ">" else b"II*\x00") + struct.pack(ordnung + "IH", 8, 1)
                + struct.pack(ordnung + "HHIHH", 0x0112, 3, 1, drehung, 0) + bytes(4))
        exif = b"\xff\xe1" + struct.pack(">H", 8 + len(tiff)) + b"Exif\0\0" + tiff
    faehrte = b"\xff\xc0\x00\x11\x08\x00\x01\x00\x01"
    return (b"\xff\xd8" + exif + b"\xff\xe2" + struct.pack(">H", 2 + len(faehrte)) + faehrte
            + b"\xff\xff\xc2\x00\x11\x08" + struct.pack(">HH", hoehe, breite) + bytes(12)
            + b"\xff\xda\x00\x02" + b"\xff\xd9")


def _webp(art: bytes, rumpf: bytes) -> bytes:
    teil = art + struct.pack("<I", len(rumpf)) + rumpf
    return b"RIFF" + struct.pack("<I", 4 + len(teil)) + b"WEBP" + teil


@pytest.mark.parametrize("roh, soll", [
    (_mini_png(480, 270), (480, 270)),
    (_jpeg(640, 360), (640, 360)),
    (_jpeg(640, 360, 3), (640, 360)),
    (_jpeg(640, 360, 6), (360, 640)),
    (_jpeg(640, 360, 8, "<"), (360, 640)),
    (_webp(b"VP8 ", b"\0\0\0\x9d\x01\x2a" + struct.pack("<HH", 640 | 1 << 14, 360)), (640, 360)),
    (_webp(b"VP8L", b"\x2f" + struct.pack("<I", 639 | 359 << 14)), (640, 360)),
    (_webp(b"VP8X", bytes(4) + (639).to_bytes(3, "little") + (359).to_bytes(3, "little")),
     (640, 360)),
    (b"", None), (b"kein Bild", None), (_mini_png(4, 4)[:20], None),
    (_jpeg(640, 360)[:22], None), (b"\xff\xd8\xff\xe0\x00\x00" * 9, None),
    (_jpeg(0, 360), None), (b"\xff\xd8" + b"\xff" * 70000, None),
], ids=["png", "jpeg", "jpeg kopfüber", "jpeg gedreht", "jpeg gedreht, andere Ordnung", "webp",
        "webp verlustfrei", "webp erweitert", "leer", "kein Bild", "png gekürzt", "jpeg gekürzt",
        "jpeg ohne Länge", "ohne Breite", "nur Füllung"])
def test_die_masse_stehen_im_kopf_der_datei(server_modul, tmp_path, roh, soll):  # noqa: F811
    datei = tmp_path / "bild"
    datei.write_bytes(roh)
    assert server_modul.bildmasse(datei) == soll


def _tiff(drehung: int, ordnung: str = ">") -> bytes:
    return ((b"MM\x00*" if ordnung == ">" else b"II*\x00") + struct.pack(ordnung + "IH", 8, 1)
            + struct.pack(ordnung + "HHIHH", 0x0112, 3, 1, drehung, 0) + bytes(4))


def _png(drehung: int, ordnung: str = ">", breite: int = 480, hoehe: int = 270) -> bytes:
    """Ein PNG mit Drehvermerk (``eXIf``) zwischen Kopf und Bilddaten."""
    roh, tiff = _mini_png(breite, hoehe), _tiff(drehung, ordnung)
    teil = struct.pack(">I", len(tiff)) + b"eXIf" + tiff
    return roh[:33] + teil + struct.pack(">I", zlib.crc32(teil[4:])) + roh[33:]


WEBP = {
    "VP8": _webp(b"VP8 ", b"\0\0\0\x9d\x01\x2a" + struct.pack("<HH", 640, 360)),
    "VP8L": _webp(b"VP8L", b"\x2f" + struct.pack("<I", 639 | 359 << 14)),
    "VP8X": _webp(b"VP8X", bytes(4) + (639).to_bytes(3, "little") + (359).to_bytes(3, "little"))}


@pytest.mark.parametrize("roh, soll", [
    (_png(3), (480, 270)), (_png(6), (270, 480)), (_png(8, "<"), (270, 480)),
    (_png(6)[:33 + 8 + 12] + bytes(200), (480, 270)),       # der Vermerk ist kaputt: ungedreht
    (_jpeg(640, 360, 6).replace(b"MM\x00*", b"XX\x00*"), (640, 360)),
    (b"\xff\xd8\xff\xe1\x00\x04Ex" + _jpeg(640, 360)[2:], (640, 360)),
    (b"\xff\xd8\xff\xe1\x00\x10Exif\0\0MM\x00*\x00\x00\x99\x99" + _jpeg(640, 360)[2:], (640, 360)),
], ids=["kopfüber", "gedreht", "gedreht, andere Ordnung", "Vermerk kaputt", "jpeg, Vermerk kaputt",
        "jpeg, Vermerk zu kurz", "jpeg, Vermerk abgeschnitten"])
def test_der_drehvermerk_zaehlt_und_ein_kaputter_kostet_nichts(server_modul, tmp_path, roh, soll):  # noqa: F811
    (tmp_path / "b.png").write_bytes(roh)
    assert server_modul.bildmasse(tmp_path / "b.png") == soll


def test_ein_gedrehtes_png_bewegt_den_knopf_nicht(
        browser, server_modul, bilder, tmp_path):  # noqa: F811
    mappe = _mappe(tmp_path)
    for datei in mappe.rglob("*.png"):
        datei.write_bytes(_png(6))
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse) as tab:
        vorher = _ruhig(tab)
        bilder.set()
        tab.warte_auf(GELADEN)
        assert tab.werte("document.getElementById('unterlagenbild').naturalHeight") == 480
        assert abs(_ruhig(tab) - vorher) <= 1


# ================================================= kein beschädigtes Bild hält die Mappe auf

def _beschaedigt():
    """Je Format: an jeder Stelle des Kopfs abgeschnitten, und jedes Byte auf drei Arten verfälscht."""
    for art, roh in {"png": _png(6), "jpeg": _jpeg(640, 360, 6), "jpeg II": _jpeg(640, 360, 6, "<"),
                     **WEBP}.items():
        kopf = min(len(roh), 90)
        for n in range(kopf):
            yield f"{art} gekürzt auf {n}", roh[:n]
            for wert in {0, 0xFF, roh[n] ^ 0x80} - {roh[n]}:
                yield f"{art} Byte {n} = {wert}", roh[:n] + bytes([wert]) + roh[n + 1:]
    for laenge in range(16):                                 # H1: ein EXIF, kürzer als sein Name
        yield f"EXIF-Länge {laenge}", b"\xff\xd8\xff\xe1" + struct.pack(">H", laenge) + b"Exif\0\0" + bytes(40)


def _oeffne(adresse, mappe) -> dict:
    with urllib.request.urlopen(adresse + "api/projekt?" + a1285._weg(mappe).split("?")[1],
                                timeout=20) as antwort:
        assert antwort.status == 200
        return json.load(antwort)


def test_kein_beschaedigtes_bild_hindert_die_mappe_am_oeffnen(server_modul, tmp_path):  # noqa: F811
    """Jede Beschädigung geht über ``/api/projekt``; die Antwort bleibt sonst, wie sie war."""
    mappe = _mappe(tmp_path)
    p = json.loads((mappe / "projekt.json").read_text())
    faelle = list(_beschaedigt())
    assert len(faelle) > 1000
    namen = []
    for nr, (_, roh) in enumerate(faelle):
        namen.append(str(Path(p["bilder"][0]["bild"]).with_name(f"kaputt{nr}.png")))
        (mappe / namen[-1]).write_bytes(roh)
    p["bilder"] += [{**p["bilder"][0], "bild": n} for n in namen]
    (mappe / "projekt.json").write_text(json.dumps(p))
    with _Flaeche(server_modul, mappe) as adresse:
        d = _oeffne(adresse, mappe)
    assert len(d["bilder"]) == 3 + len(faelle)
    assert all(len(m) == 2 and min(m) > 0 for m in d["bildmasse"].values())
    assert d["bildmasse"][p["bilder"][1]["bild"]] == [480, 270], "Das heile Bild behält seinen Platz."


def test_auch_ein_unerwarteter_fehler_beim_lesen_hindert_nichts(
        server_modul, tmp_path, monkeypatch):  # noqa: F811
    def platzt(datei):
        raise MemoryError
    monkeypatch.setattr(server_modul, "_png_masse", platzt)
    mappe = _mappe(tmp_path)
    with _Flaeche(server_modul, mappe) as adresse:
        assert _oeffne(adresse, mappe)["bildmasse"] == {}


@pytest.mark.parametrize("roh", [
    b"\xff\xd8" + b"\xff\xe0\x00\x02" * 2**22, b"\xff\xd8" + b"\xff" * 2**24,
    b"\xff\xd8\xff\xe1\x00\x07Exif\0\0" + bytes(2**24),
    _mini_png(4, 4)[:33] + (bytes(4) + b"tEXt" + bytes(4)) * 2**20],
    ids=["jpeg, leere Abschnitte", "jpeg, nur Füllung", "jpeg, Vermerk zu kurz", "png, leere Abschnitte"])
def test_eine_grosse_kaputte_datei_wird_nicht_zu_ende_gelesen(server_modul, tmp_path, roh):  # noqa: F811
    """Gezählt, nicht gestoppt: Eine Zeitgrenze wäre auf einem langsamen Gerät rot."""
    (tmp_path / "b").write_bytes(roh)
    with open(tmp_path / "b", "rb") as datei:
        lese = server_modul._png_masse if roh[:1] == b"\x89" else server_modul._jpeg_masse
        tracemalloc.start()
        try:
            lese(datei)
            assert datei.tell() < 2**20 and tracemalloc.get_traced_memory()[1] < 2**20
        finally:
            tracemalloc.stop()


@pytest.mark.parametrize("roh", [_mini_png(480, 270), _jpeg(480, 270, 3)], ids=["png", "jpeg"])
def test_gelesen_wird_nur_der_kopf(server_modul, tmp_path, roh):  # noqa: F811
    datei = tmp_path / "gross"
    datei.write_bytes(roh)
    os.truncate(datei, 64 * 2**20)
    tracemalloc.start()
    try:
        assert server_modul.bildmasse(datei) == (480, 270)
        assert tracemalloc.get_traced_memory()[1] < 2**20
    finally:
        tracemalloc.stop()


@pytest.mark.parametrize("art, drehung", [("JPEG", None), ("JPEG", 6), ("WEBP", None)])
def test_echte_dateien_einer_anderen_bibliothek(server_modul, tmp_path, art, drehung):  # noqa: F811
    Image = pytest.importorskip("PIL.Image")
    bild, puffer, mehr = Image.new("RGB", (321, 123), "grey"), io.BytesIO(), {}
    if drehung:
        mehr["exif"] = Image.Exif()
        mehr["exif"][0x0112] = drehung
    bild.save(puffer, art, **mehr)
    (tmp_path / "b").write_bytes(puffer.getvalue())
    assert server_modul.bildmasse(tmp_path / "b") == ((123, 321) if drehung else (321, 123))


def test_die_antwort_nennt_die_masse_nur_fuer_bilder_der_mappe(server_modul, tmp_path):  # noqa: F811
    mappe = _mappe(tmp_path)
    p = json.loads((mappe / "projekt.json").read_text())
    namen = [b["bild"] for b in p["bilder"]]
    (tmp_path / "draussen.png").write_bytes(_mini_png(8, 8))
    p["bilder"].append({**p["bilder"][0], "bild": "../draussen.png"})
    (mappe / "projekt.json").write_text(json.dumps(p))
    (mappe / namen[2]).unlink()
    with _Flaeche(server_modul, mappe) as adresse, \
            urllib.request.urlopen(adresse + "api/projekt?" + a1285._weg(mappe).split("?")[1],
                                   timeout=20) as antwort:
        d = json.load(antwort)
    assert d["bildmasse"] == {namen[0]: [480, 270], namen[1]: [480, 270]}
