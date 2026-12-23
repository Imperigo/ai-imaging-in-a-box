"""A1374 «Leeres Bild besteht nicht»: Eine kaputte Bilddatei zählt nirgends als bestanden.

**Der Befund (Gegenlesung A1361, 22.12.2026):** War die Datei da, aber leer oder halb, zählte
der Bericht sie als bestanden, und der Server meldete dem iPad «bestanden» mit 0.91.

Gefahren gegen den echten ``server.py``, die Seite in Chromium wie in A1361.
"""

import os
import struct
import time
import zlib

import pytest

from aiimaging import bericht_pdf, projekt
from test_a0851_klick_zum_bild import _Flaeche, browser, server_modul  # noqa: F401
from test_a1361_ohne_bild import (  # noqa: F401
    BEHAUPTET, FERTIG, KARTE, REIHE, _abdruck, _bericht, _hole, _namen, _strom_nach_laenge,
    mappe, tab)


def _block(typ, inhalt):
    return (struct.pack(">I", len(inhalt)) + typ + inhalt
            + struct.pack(">I", zlib.crc32(typ + inhalt)))


def _png(farbtyp=2, bit=8, breite=64, hoehe=48, davor=b"", hinten=b"", verschraenkt=0):
    kanaele = {0: 1, 2: 3, 3: 1, 6: 4}[farbtyp]
    zeile = b"\0" + os.urandom((breite * kanaele * bit + 7) // 8)
    return (b"\x89PNG\r\n\x1a\n"
            + _block(b"IHDR", struct.pack(">IIBBBBB", breite, hoehe, bit, farbtyp, 0, 0,
                                          verschraenkt))
            + davor + _block(b"IDAT", zlib.compress(zeile * hoehe)) + _block(b"IEND", b"") + hinten)


PNG = _png()
JPEG = (b"\xff\xd8\xff\xe0\x00\x10JFIF\0\x01\x01\0\0\x01\0\x01\0\0"
        b"\xff\xda\x00\x08\x01\x01\0\0\x3f\0" + b"\x12" * 300 + b"\xff\xd9")
WEBP = b"RIFF" + struct.pack("<I", 304) + b"WEBPVP8 " + struct.pack("<I", 292) + b"\x01" * 292

KAPUTT = {
    "leer": b"",
    "halb": PNG[:len(PNG) // 2],
    "ohne Schluss": PNG[:-12],
    "nur die Signatur": PNG[:8],
    "nur vier Byte": PNG[:4],
    "ohne Bilddaten": PNG[:33] + PNG[-12:],
    "ohne Kopf": PNG[:8] + PNG[33:],
    "ein Byte gekippt": PNG[:80] + bytes([PNG[80] ^ 1]) + PNG[81:],
    "Nullen nach Absturz": bytes(len(PNG)),
    "Text": b"Das ist kein Bild.",
    "JPEG halb": JPEG[:200],
    "JPEG ohne Bilddaten": JPEG[:20] + b"\xff\xd9",
    "WebP halb": WEBP[:150],
}
HEIL = {
    "RGB": PNG, "RGBA": _png(6), "Grau 16 Bit": _png(0, 16),
    "Palette": _png(3, davor=_block(b"PLTE", bytes(768))),
    "verschränkt": _png(verschraenkt=1),
    "Text mit falscher Prüfsumme": _png(davor=_block(b"tEXt", b"a\0b")[:-1] + b"\0"),
    "Anhang hinter dem Schluss": _png(hinten=b"Anhang"),
    "JPEG": JPEG, "JPEG mit Anhang": JPEG + bytes(40), "WebP": WEBP,
}


# ------------------------------------------------------------------ Server und Bericht

@pytest.mark.parametrize("fall", KAPUTT)
def test_kaputt_ist_nirgends_bestanden(server_modul, mappe, fall):  # noqa: F811
    (mappe / _namen(mappe)[1]).write_bytes(KAPUTT[fall])
    with _Flaeche(server_modul, mappe) as adresse:
        eins, zwei, drei = _hole(adresse, mappe)
    assert zwei["zeichen"] == "nicht-gemessen" and zwei["satz"].startswith("Bild nicht lesbar")
    assert zwei["score"] is None and zwei["vorhanden"] is True and zwei["lesbar"] is False
    assert eins["zeichen"] == drei["zeichen"] == "bestanden" and "lesbar" not in eins

    deckblatt, _, seite, _ = _bericht(mappe)
    flach = " ".join(deckblatt.split())
    assert "2 bestanden, 0 durchgefallen, 0 ohne Urteil, 1 mit unlesbarer Bilddatei" in flach
    assert "Urteil: Bild nicht lesbar" in seite and not BEHAUPTET.search(seite), seite


@pytest.mark.parametrize("fall", HEIL)
def test_heil_behaelt_sein_urteil(server_modul, mappe, fall):  # noqa: F811
    (mappe / _namen(mappe)[1]).write_bytes(HEIL[fall])
    with _Flaeche(server_modul, mappe) as adresse:
        zwei = _hole(adresse, mappe)[1]
    assert zwei["zeichen"] == "bestanden" and zwei["score"] == 0.91 and "lesbar" not in zwei
    assert "Urteil: Grobprüfung bestanden" in _bericht(mappe)[2]


def test_fehlend_und_unlesbar_werden_getrennt_gezaehlt(mappe):  # noqa: F811
    namen = _namen(mappe)
    (mappe / namen[0]).unlink()
    (mappe / namen[1]).write_bytes(b"")
    flach = " ".join(_bericht(mappe)[0].split())
    assert ("1 bestanden, 0 durchgefallen, 0 ohne Urteil, 1 ohne Bilddatei (Bild fehlt), "
            "1 mit unlesbarer Bilddatei (Bild nicht lesbar).") in flach


def test_die_unterlage_traegt_kein_geerbtes_urteil(server_modul, mappe):  # noqa: F811
    unten, oben = _namen(mappe)[:2]
    basis = {"bild": unten, "geometrie_bestanden": True, "grund": "Geometrie bestanden."}
    assert server_modul._basis_ohne_datei(basis, mappe) == basis
    (mappe / unten).write_bytes(PNG[:90])
    jetzt = server_modul._basis_ohne_datei(basis, mappe)
    assert jetzt["geometrie_bestanden"] is None and jetzt["lesbar"] is False
    assert jetzt["grund"].startswith("Bild nicht lesbar")


# ------------------------------------------------------------------ zurücklegen, Tempo

def test_zurueckgelegt_gilt_das_urteil_wieder(server_modul, mappe):  # noqa: F811
    datei = mappe / _namen(mappe)[1]
    heil, vorher = datei.read_bytes(), _abdruck(mappe)
    with _Flaeche(server_modul, mappe) as adresse:
        erst, bericht = _hole(adresse, mappe), _bericht(mappe)
        datei.write_bytes(heil[:len(heil) // 2])
        assert _hole(adresse, mappe)[1]["zeichen"] == "nicht-gemessen"
        _bericht(mappe)
        datei.write_bytes(heil)
        assert _hole(adresse, mappe) == erst and _bericht(mappe) == bericht
    assert _abdruck(mappe) == vorher


@pytest.fixture
def spaeter(monkeypatch):
    """Zehn Sekunden nach dem Schreiben: Erst dann merkt sich die Visbox ein Ergebnis."""
    jetzt = time.time_ns() + 10_000_000_000
    monkeypatch.setattr(bericht_pdf.time, "time_ns", lambda: jetzt)


def test_gleich_gross_und_gleich_alt_wird_trotzdem_bemerkt(tmp_path, spaeter):
    """Ein gemerktes Ergebnis darf eine geänderte Datei nie decken, auch nicht, wenn ein
    Kopierprogramm die alte Zeit mitbringt."""
    datei = tmp_path / "a.png"
    datei.write_bytes(PNG)
    alt = time.time() - 1000
    os.utime(datei, (alt, alt))
    assert bericht_pdf.bild_mangel(datei) is None
    time.sleep(0.05)
    datei.write_bytes(KAPUTT["ein Byte gekippt"])
    os.utime(datei, (alt, alt))
    if os.name != "nt":     # Windows führt keine Änderungszeit des Eintrags
        assert bericht_pdf.bild_mangel(datei)
    datei.write_bytes(b"")
    assert bericht_pdf.bild_mangel(datei) == "die Datei ist leer"


def test_unveraendert_wird_nicht_noch_einmal_gelesen(tmp_path, spaeter, monkeypatch):
    datei = tmp_path / "a.png"
    datei.write_bytes(PNG)
    assert bericht_pdf.bild_mangel(datei) is None
    monkeypatch.setattr(bericht_pdf, "_inhalt_mangel", lambda *a, **k: pytest.fail("neu gelesen"))
    assert bericht_pdf.bild_mangel(datei) is None


def test_eine_eben_geschriebene_datei_wird_nicht_gemerkt(tmp_path):
    datei = tmp_path / "a.png"
    datei.write_bytes(PNG)
    assert bericht_pdf.bild_mangel(datei) is None
    assert str(datei) not in bericht_pdf._GEPRUEFT


# ------------------------------------------------------------------ die Seite

@pytest.mark.parametrize("fall", ["leer", "halb", "Text"])
def test_die_seite_sagt_nicht_lesbar(server_modul, mappe, tab, fall):  # noqa: F811
    (mappe / _namen(mappe)[1]).write_bytes(KAPUTT[fall])
    with _Flaeche(server_modul, mappe) as adresse:
        tab.gehe(adresse)
        tab.warte_auf(FERTIG)
        for ort in (KARTE, REIHE):
            text = tab.werte(ort % 1)
            assert "BILD NICHT LESBAR" in text.upper() and not BEHAUPTET.search(text), text
            assert "GROB GEPRÜFT" in tab.werte(ort % 0)
        abzeichen = "document.querySelectorAll('#bilder > .bild')[1].querySelector('.kopf .zeichen')"
        assert tab.werte(abzeichen + ".innerText").lower() == "bild nicht lesbar"
        assert "2 von 3 Bildern da" in tab.werte("document.body.innerText")


def test_eine_kaputte_unterlage_steht_nicht_als_bestanden_da(server_modul, mappe, tab):  # noqa: F811
    p = projekt.oeffne(mappe)["projekt"]
    (mappe / "laeufe" / "unten.png").write_bytes(b"")
    p["bilder"][1].update(geometrie_bestanden=None, score=None, schwelle=None, basis={
        "bild": "laeufe/unten.png", "geometrie_bestanden": True, "grund": "Geometrie bestanden."})
    projekt.speichere(p, mappe)
    with _Flaeche(server_modul, mappe) as adresse:
        tab.gehe(adresse)
        tab.warte_auf(FERTIG)
        text = tab.werte("document.querySelectorAll('#bilder > .bild')[1].querySelector('.basis').innerText")
        assert "dieses Bild ist nicht lesbar" in text and not BEHAUPTET.search(text), text
