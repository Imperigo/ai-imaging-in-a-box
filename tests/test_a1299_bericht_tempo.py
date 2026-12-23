"""A1299 · Der Prüfbericht ohne Wartezeit: PNG-Daten gehen unverändert ins PDF.

Was hier bewacht wird
---------------------
**Das Tempo (Satz 1).** Bis A1299 packte der Bericht jedes PNG aus, nahm die Zeilenfilter Byte
für Byte zurück und packte es neu, rund 2,3 s Rechenzeit je Bild zu 1600x1000. PDF versteht den
PNG-Datenstrom selbst (``/FlateDecode`` mit ``/Predictor 15``). Gemessen wird gegen die alte
Rechnung am selben Bild in derselben Umgebung, nie gegen eine feste Zahl Sekunden; dazu zählt
eine Probe die teuren Schritte.

**Die Bildpunkte (Satz 2).** Jede PNG-Form wird aus dem PDF zurückgelesen und mit dem verglichen,
was der alte Weg eingebettet hat (``_wie_vorher``). Das Zurücklesen nimmt den PDF-Leser aus
``test_a1210_bericht_pdf`` und löst die Zeilenfilter mit einem eigenen, kurzen Leser nach der
PNG-Spezifikation, nicht mit dem Code, der geprüft wird.

**Der Zweifel (Satz 3).** Was nicht nachweislich ganz und regelrecht ist, geht nie direkt ins PDF.
Es nimmt den alten Weg und bekommt dort denselben Satz oder dasselbe Bild wie vorher.

**Der Name (Satz 4).** Ein absoluter Pfad in der Projektdatei erscheint nur als Dateiname.
"""
from __future__ import annotations

import random
import re
import struct
import sys
import time
import zlib
from pathlib import Path

import pytest

from aiimaging import bericht_pdf, bildlesen

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_a1210_bericht_pdf import _eintrag, _objekte, _strom, textauszug  # noqa: E402

SATZ_KEIN_PNG = "Bild nicht lesbar: kein lesbares PNG (nur PNG mit 8 oder 16 Bit, ohne Palette)."

KANAELE = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}


# ---------------------------------------------------------------------------------------------
# Bausteine: PNG von Hand, Projekt, Rückweg aus dem PDF
# ---------------------------------------------------------------------------------------------

def _block(art: bytes, daten: bytes) -> bytes:
    return struct.pack(">I", len(daten)) + art + daten + struct.pack(
        ">I", zlib.crc32(art + daten) & 0xFFFFFFFF)


def _png(breite, hoehe, farbtyp, bit, strom: bytes, *, verschraenkt=0, davor=b"", stueck=None,
         nach=b"") -> bytes:
    """Ein PNG um einen fertigen Datenstrom; ``stueck`` teilt ihn auf mehrere IDAT-Blöcke."""
    stueck = stueck or max(1, len(strom))
    idat = b"".join(_block(b"IDAT", strom[i:i + stueck]) for i in range(0, len(strom), stueck))
    return (b"\x89PNG\r\n\x1a\n" + _block(b"IHDR", struct.pack(
        ">IIBBBBB", breite, hoehe, bit, farbtyp, 0, 0, verschraenkt)) + davor + idat
        + _block(b"IEND", b"") + nach)


def _gefiltert(breite, hoehe, farbtyp, bit, *, seed=1299, arten=(0, 1, 2, 3, 4)) -> bytes:
    """Zufällige Zeilen mit jeder Filterart. Jede Bytefolge ist hinter jedem Filter gültig."""
    zufall = random.Random(seed)
    laenge = (breite * KANAELE[farbtyp] * bit + 7) // 8
    return b"".join(bytes([arten[y % len(arten)]]) + zufall.randbytes(laenge)
                    for y in range(hoehe))


def _projekt(*namen) -> dict:
    return {"schema": "visbox.projekt/v1", "name": "Tempo", "modell": {"fassung": 1},
            "bilder": [_eintrag(n, True, "Probe", "z-image-turbo", i)
                       for i, n in enumerate(namen)]}


def _ruecknahme(roh: bytes, breite: int, hoehe: int, bpp: int) -> bytes:
    """Zeilenfilter nach der PNG-Spezifikation, Kapitel 9: eigener Leser der Probe."""
    n, oben, aus = breite * bpp, bytes(breite * bpp), bytearray()
    assert len(roh) == hoehe * (n + 1), "der Strom im PDF hat nicht die Länge des Bildes"
    for y in range(hoehe):
        art, zeile = roh[y * (n + 1)], bytearray(roh[y * (n + 1) + 1:(y + 1) * (n + 1)])
        assert art <= 4
        for i in range(n):
            a = zeile[i - bpp] if i >= bpp else 0
            b, c = oben[i], oben[i - bpp] if i >= bpp else 0
            paeth = min((abs(b - c), 0, a), (abs(a - c), 1, b), (abs(a + b - 2 * c), 2, c))[2]
            zeile[i] = (zeile[i] + (0, a, b, (a + b) // 2, paeth)[art]) & 0xFF
        aus += zeile
        oben = zeile
    return bytes(aus)


def _aus_dem_pdf(pdf: bytes) -> list[tuple]:
    """``(breite, hoehe, farbraum, punkte, deckkraft | None, direkt)`` je Bild, ohne Masken."""
    objekte = _objekte(pdf)

    def lesen(objekt):
        kopf = objekt[:objekt.index(b"stream")]
        breite, hoehe = (int(re.search(rb"/%s (\d+)" % n, kopf).group(1))
                         for n in (b"Width", b"Height"))
        farbraum = re.search(rb"/ColorSpace /(\w+)", kopf).group(1)
        roh, bpp = _strom(objekt), 3 if farbraum == b"DeviceRGB" else 1
        direkt = b"/DecodeParms" in kopf
        if direkt:
            for teil in (b"/Predictor 15", b"/Colors %d" % bpp, b"/BitsPerComponent 8",
                         b"/Columns %d" % breite):
                assert teil in kopf[kopf.index(b"/DecodeParms"):], (teil, kopf)
            roh = _ruecknahme(roh, breite, hoehe, bpp)
        return breite, hoehe, farbraum, roh, direkt

    masken = {int(m) for o in objekte.values() for m in re.findall(rb"/SMask (\d+) 0 R", o[:400])}
    aus = []
    for nr, objekt in objekte.items():
        if b"/Subtype /Image" not in objekt[:200] or nr in masken:
            continue
        *vorn, direkt = lesen(objekt)
        maske = re.search(rb"/SMask (\d+) 0 R", objekt[:400])
        aus.append((*vorn, lesen(objekte[int(maske.group(1))])[3] if maske else None, direkt))
    return aus


def _wie_vorher(pfad: Path) -> tuple:
    """Was der Bericht bis A1299 einbettete: entfiltert, auf 8 Bit gekürzt, Alpha abgetrennt."""
    aus, breite, hoehe, bit, _typ, kanaele, _bpp = bildlesen._png_entpacken(pfad)
    if bit == 16:
        aus = aus[0::2]
    farben = 1 if kanaele < 3 else 3
    punkte = bytearray(breite * hoehe * farben)
    for k in range(farben):
        punkte[k::farben] = aus[k::kanaele]
    alpha = bytes(aus[farben::kanaele]) if kanaele in (2, 4) else None
    return breite, hoehe, b"DeviceRGB" if farben == 3 else b"DeviceGray", bytes(punkte), alpha


# ---------------------------------------------------------------------------------------------
# Satz 1: Tempo
# ---------------------------------------------------------------------------------------------

def _wie_die_visbox_speichert(ziel: Path, breite=1600, hoehe=1000) -> None:
    """Ein Bild mit Verlauf, Kanten und Korn, gespeichert mit ``bild.save`` wie ``render.py``."""
    from PIL import Image  # noqa: PLC0415 – Pillow steht in den dev-Abhängigkeiten

    zufall = random.Random(7)
    grob = Image.frombytes("RGB", (40, 25), zufall.randbytes(3000)).resize(
        (breite, hoehe), Image.Resampling.BICUBIC)
    korn = Image.frombytes("RGB", (breite, hoehe), zufall.randbytes(breite * hoehe * 3))
    Image.blend(grob, korn, 0.03).save(ziel)


def test_dreissig_bilder_kosten_hoechstens_ein_sechstel_der_alten_rechnung(tmp_path):
    """30 Bilder zu 1600x1000. Der Auftrag nennt 5 s gegen über 30 s: das Verhältnis 1 zu 6."""
    namen = [f"b{i:02d}.png" for i in range(30)]
    _wie_die_visbox_speichert(tmp_path / namen[0])
    for name in namen[1:]:
        (tmp_path / name).write_bytes((tmp_path / namen[0]).read_bytes())
    anfang = time.process_time()
    alt = _wie_vorher(tmp_path / namen[0])
    zlib.compress(alt[3], 6)
    alt_s = (time.process_time() - anfang) * len(namen)
    anfang = time.process_time()
    pdf = bericht_pdf.baue(_projekt(*namen), tmp_path)
    neu_s = time.process_time() - anfang
    assert pdf.count(b"/Subtype /Image") == 30
    assert neu_s * 6 <= alt_s, f"30 Bilder: {neu_s:.1f} s, die alte Rechnung {alt_s:.1f} s"


def test_ein_bild_der_visbox_wird_weder_entfiltert_noch_neu_gepackt(tmp_path, monkeypatch):
    from aiimaging import bildschreiben

    _wie_die_visbox_speichert(tmp_path / "pillow.png", 320, 200)   # mehrere IDAT-Blöcke
    assert (tmp_path / "pillow.png").read_bytes().count(b"IDAT") > 1
    bildschreiben.schreibe_farb_png(tmp_path / "eigen.png", [(9, 80, 200)] * 600, 30, 20)
    gerufen, gepackt, echt = [], [], zlib.compress
    monkeypatch.setattr(bildlesen, "_entfiltern", lambda *a: gerufen.append(a) or bytearray())
    monkeypatch.setattr(bericht_pdf.zlib, "compress",
                        lambda d, *a: gepackt.append(len(d)) or echt(d, *a))
    bericht_pdf.baue(_projekt("pillow.png", "eigen.png"), tmp_path)
    assert gerufen == [], "ein Bild lief durch die Rücknahme der Zeilenfilter"
    assert len(gepackt) == 3 and max(gepackt) < 5000, f"mehr als Text gepackt: {gepackt}"


# ---------------------------------------------------------------------------------------------
# Satz 2: dieselben Bildpunkte, je Form der richtige Weg
# ---------------------------------------------------------------------------------------------

FORMEN = [(0, 8, True), (2, 8, True), (0, 16, False), (2, 16, False), (4, 8, False),
          (6, 8, False), (4, 16, False), (6, 16, False)]


@pytest.mark.parametrize("farbtyp,bit,direkt", FORMEN)
@pytest.mark.parametrize("breite,hoehe", [(1, 1), (1, 9), (13, 1), (17, 11)])
def test_bildpunkte_und_deckkraft_bleiben_gleich(tmp_path, farbtyp, bit, direkt, breite, hoehe):
    strom = zlib.compress(_gefiltert(breite, hoehe, farbtyp, bit))
    (tmp_path / "a.png").write_bytes(_png(breite, hoehe, farbtyp, bit, strom, stueck=7))
    (bild,) = _aus_dem_pdf(bericht_pdf.baue(_projekt("a.png"), tmp_path))
    assert bild[:5] == _wie_vorher(tmp_path / "a.png")
    assert bild[5] is direkt, "falscher Weg für diese Form"


@pytest.mark.parametrize("farbtyp,bit,verschraenkt", [
    (3, 8, 0), (3, 4, 0), (0, 1, 0), (0, 4, 0), (2, 8, 1), (0, 8, 1), (6, 8, 1)])
def test_palette_kleine_bittiefe_und_verschraenkt_behalten_ihren_satz(tmp_path, farbtyp, bit,
                                                                     verschraenkt):
    palette = _block(b"PLTE", bytes(range(48))) if farbtyp == 3 else b""
    (tmp_path / "a.png").write_bytes(_png(8, 8, farbtyp, bit, zlib.compress(
        _gefiltert(8, 8, farbtyp, bit)), verschraenkt=verschraenkt, davor=palette))
    _nur_der_satz(tmp_path)


def _nur_der_satz(wurzel: Path, urteil: str = "Urteil: Grobprüfung bestanden") -> None:
    pdf = bericht_pdf.baue(_projekt("a.png"), wurzel)
    seiten = textauszug(pdf)
    assert len(seiten) == 2 and SATZ_KEIN_PNG in " ".join(seiten[1].split()), seiten[1]
    assert b"/Subtype /Image" not in pdf and urteil in seiten[1]
    assert ("Urteil: Grobprüfung bestanden" in seiten[1]) is (urteil == "Urteil: Grobprüfung bestanden")


# ---------------------------------------------------------------------------------------------
# Satz 3: Zweifel geht nie direkt ins PDF
# ---------------------------------------------------------------------------------------------

B, H = 12, 9
_ROH = _gefiltert(B, H, 2, 8)
_GUT = zlib.compress(_ROH)
_VOLL = _png(B, H, 2, 8, _GUT)


def _mit_wort(wort: bytes) -> bytes:
    packer = zlib.compressobj(zdict=wort)
    return packer.compress(_ROH) + packer.flush()


KAPUTT = {
    "eine Zeile zu wenig": _png(B, H, 2, 8, zlib.compress(_ROH[:-(B * 3 + 1)])),
    "ein Byte zu wenig": _png(B, H, 2, 8, zlib.compress(_ROH[:-1])),
    "Kopf behauptet doppelte Breite": _png(2 * B, H, 2, 8, _GUT),
    "Kopf behauptet riesiges Bild": _png(0xFFFFFFFF, 0xFFFFFFFF, 2, 8, _GUT),
    "Breite null": _png(0, H, 2, 8, _GUT),
    "Höhe null": _png(B, 0, 2, 8, _GUT),
    "Strom abgeschnitten": _png(B, H, 2, 8, _GUT[:-20]),
    "Prüfsumme des Stroms fehlt": _png(B, H, 2, 8, _GUT[:-4]),
    "Prüfsumme des Stroms falsch": _png(B, H, 2, 8, _GUT[:-1] + bytes([_GUT[-1] ^ 1])),
    "Strom ist kein zlib": _png(B, H, 2, 8, b"kein Strom" * 20),
    "Strom verlangt ein Wörterbuch": _png(B, H, 2, 8, _mit_wort(b"visbox")),
    "Strom leer": _png(B, H, 2, 8, b""),
    "Filterart 5 in der letzten Zeile": _png(B, H, 2, 8, zlib.compress(
        _ROH[:-(B * 3 + 1)] + b"\x05" + bytes(B * 3))),
    "Blockprüfsumme falsch": _VOLL.replace(_GUT[-6:], _GUT[-6:-1] + bytes([_GUT[-1] ^ 1])),
    "Datei abgeschnitten": _VOLL[:-14],
    "ohne Schluss": _VOLL[:-12],
    "ohne Kopf": _VOLL[:8] + _VOLL[33:],
    "nur die Signatur": _VOLL[:8],
    "leere Datei": b"",
    "JPEG mit Endung png": b"\xff\xd8\xff\xe0" + bytes(200),
}


@pytest.mark.parametrize("fall", KAPUTT)
def test_kaputtes_bild_gibt_den_satz_und_kommt_nie_ins_pdf(tmp_path, fall):
    (tmp_path / "a.png").write_bytes(KAPUTT[fall])
    _nur_der_satz(tmp_path, "Urteil: Bild nicht lesbar")     # kein Urteil mehr seit A1374


#: Regelwidrig, vom alten Weg aber gelesen: Das Bild bleibt, der Strom geht nicht direkt.
SONDERBAR = {
    "Bytes hinter dem Strom": _png(B, H, 2, 8, _GUT + b"Anhang"),
    "eine Zeile zu viel": _png(B, H, 2, 8, zlib.compress(_ROH + bytes(B * 3 + 1))),
    "zweiter Kopf": _png(B, H, 2, 8, _GUT, davor=_block(b"IHDR", struct.pack(
        ">IIBBBBB", B, H, 8, 2, 0, 0, 0))),
}


@pytest.mark.parametrize("fall", SONDERBAR)
def test_regelwidriges_aber_lesbares_bild_nimmt_den_alten_weg(tmp_path, fall):
    (tmp_path / "a.png").write_bytes(SONDERBAR[fall])
    pdf = bericht_pdf.baue(_projekt("a.png"), tmp_path)
    (bild,) = _aus_dem_pdf(pdf)
    assert bild[:5] == _wie_vorher(tmp_path / "a.png") and bild[5] is False
    assert b"Anhang" not in pdf


def test_ein_kaputtes_bild_unter_guten_laesst_die_anderen_stehen(tmp_path):
    for name, daten in (("a.png", _VOLL), ("b.png", KAPUTT["Strom abgeschnitten"]),
                        ("c.png", _VOLL)):
        (tmp_path / name).write_bytes(daten)
    pdf = bericht_pdf.baue(_projekt("a.png", "b.png", "c.png"), tmp_path)
    # Das Deckblatt zählt es in Klammern mit; ob der Umbruch das trennt, hängt am Satz davor (A1593).
    assert ["Bild nicht lesbar" in s for s in textauszug(pdf)[1:]] == [False, True, False]
    assert [b[3] for b in _aus_dem_pdf(pdf)] == [_wie_vorher(tmp_path / "a.png")[3]] * 2


# ---------------------------------------------------------------------------------------------
# Satz 4: vom absoluten Pfad nur der Dateiname
# ---------------------------------------------------------------------------------------------

@pytest.mark.parametrize("pfad", [
    "/ablage/geheim/ansicht.png", "C:\\Ablage\\geheim\\ansicht.png", "C:/Ablage/geheim/ansicht.png",
    "\\\\rechner\\geheim\\ansicht.png", "//rechner/geheim/ansicht.png",
    "file:///ablage/geheim/ansicht.png", " /ablage/geheim/ansicht.png"])
@pytest.mark.parametrize("titel", [None, "Südseite"])
def test_absoluter_pfad_erscheint_nur_als_dateiname(tmp_path, pfad, titel):
    projekt = _projekt(pfad)
    projekt["bilder"][0]["titel"] = titel
    text = " ".join(textauszug(bericht_pdf.baue(projekt, tmp_path))[1].split())
    assert f"Bild 1 von 1 · {titel or 'ansicht.png'} Datei: ansicht.png Bild nicht" in text, text
    for teil in ("geheim", "blage", "rechner", "file:"):
        assert teil not in text, text


@pytest.mark.parametrize("pfad,rest", [
    ("//rechner/ansicht.png", "ansicht.png"), ("/ablage/geheim/", "geheim"), ("//", "unbekannt"),
    ("/", "unbekannt")])
def test_absoluter_pfad_in_sonderform_nennt_hoechstens_den_letzten_teil(tmp_path, pfad, rest):
    seite = textauszug(bericht_pdf.baue(_projekt(pfad), tmp_path))[1]
    assert seite.splitlines()[:2] == [f"Bild 1 von 1 · {rest}", f"Datei: {rest}"]


@pytest.mark.parametrize("name", ["bilder/ansicht.png", "bilder/a: b.png", "../ansicht.png"])
def test_name_in_der_mappe_bleibt_wie_er_ist(tmp_path, name):
    assert f"Datei: {name}" in textauszug(bericht_pdf.baue(_projekt(name), tmp_path))[1]
