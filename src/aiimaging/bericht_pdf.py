"""Der Prüfbericht als PDF — je Bild Urteil, Begründung, Herkunft und Marke (A1210).

Was der Bericht ist
-------------------
Je Projekt eine PDF-Datei ``pruefbericht.pdf`` in der Mappe. Seite 1 fasst zusammen (Projekt,
Zahl der Bilder, wie viele bestanden), danach steht **je Bild eine Seite**: das Bild, das
Urteil, die Begründung, die Herkunft (Bildmodell, Modellfassung, Seed) und die Marke
(Owner-Antworten 10 und 30, Antwort 5 für die Marke «Lizenz offen»). Die Seitenzahl ist darum
immer :data:`SEITEN_VOR_DEN_BILDERN` plus die Zahl der Bilder (:func:`seitenzahl`).

**Keine Messwerte.** Score, Schwelle und alles unter ``herkunft.messung`` bleiben in der Mappe
und kommen nicht in den Bericht (Owner-Antwort 30: keine Messwert-Seite). Das Urteil steht als
Wort, nie als Zahl.

Warum ohne Bibliothek
---------------------
Die Lizenzprüfung steht in ``docs/LIZENZPRUEFUNG_BERICHT_2026-12.md``. Kurz: reportlab bringt
eine GPL-2.0-Schrift und Schriften ohne Lizenzdatei im Wheel mit (Regel 1: nein); pdfme ist MIT,
braucht für jedes PNG aber stillschweigend Pillow, bricht an Zeichen wie «–» ab und legt ein
fremdes Paket ``tests`` in die Umgebung; fpdf2 ist LGPL-3.0 und dürfte nur hinter einer
Prozessgrenze laufen; HTML über einen Browser hängt an einem Programm, das die Visbox nicht
mitbringt, und ist nicht byte-gleich wiederholbar. Was der Bericht braucht, ist klein: Text
in einer der vierzehn Standardschriften des PDF-Formats (Helvetica, **nicht eingebettet**, also
keine Schriftdatei und keine Schriftlizenz) und Bilder als zlib-Strom. Beides kann die
Standardbibliothek, und das PNG liest :mod:`aiimaging.bildlesen` schon heute ohne Abhängigkeit.
Dieselbe Entscheidung wie dort: **keine neue Abhängigkeit**.

Grenzen, ausdrücklich
---------------------
* **Zeichensatz WinAnsi** (cp1252): Umlaute, ß, «», –, · und é gehen; ein Zeichen ausserhalb
  (etwa ein chinesisches Schriftzeichen) wird als «?» gesetzt, nicht weggelassen und nicht
  zum Absturz.
* **Zeilenbreite geschätzt, nach oben**: Die Breiten der Helvetica stehen hier nicht als
  Tabelle, sondern als obere Schätzung je Zeichenklasse (:func:`_breite`). Eine Zeile bricht
  darum eher zu früh als über den Rand.
* **Bilder: PNG** mit 8 oder 16 Bit, Grau, Grau mit Alpha, RGB oder RGBA (16 Bit wird auf 8 Bit
  gekürzt). RGB und Grau mit 8 Bit, die Form, in der die Visbox speichert, gehen mit ihrem
  geprüften Datenstrom unverändert ins PDF (:func:`_png_direkt`, A1299); alle anderen werden
  entpackt und neu gepackt, rund zwei Sekunden je Bild zu 1600x1000. Was ``bildlesen`` ablehnt
  (Palette, verschränkt, kaputt) oder was fehlt, steht auf der Seite als Satz «Bild nicht
  lesbar: …» — ohne Plattenpfad (Regel 3), und der Bericht entsteht trotzdem.
* **Byte-gleich wiederholbar**: kein Zeitstempel, die Dokumentkennung ist die Prüfsumme des
  Inhalts.
"""
from __future__ import annotations

import hashlib
import math
import os
import re
import stat
import struct
import sys
import tempfile
import time
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from aiimaging import haustreue

__all__ = ["BERICHTSDATEI", "SEITEN_VOR_DEN_BILDERN", "BerichtError", "baue", "erzeuge",
           "main", "seitenzahl"]

#: Wie die Datei in der Mappe heisst.
BERICHTSDATEI = "pruefbericht.pdf"

#: Seiten vor der ersten Bildseite: das Deckblatt. Danach genau eine Seite je Bild.
SEITEN_VOR_DEN_BILDERN = 1

# A4 in Punkt (1/72 Zoll) und die Ränder.
_BREITE, _HOEHE = 595, 842
_RAND = 56
_SATZBREITE = _BREITE - 2 * _RAND
_BILDHOEHE_MAX = 400
_ZEILE = 14          # Zeilenabstand der Grundschrift 10 pt
_UNTEN = 60          # tiefste Grundlinie

#: Marken, wie sie auf der Bildseite stehen. Quelle ist die Lizenzauskunft am Bild
#: (``herkunft.lizenz``, die Form von ``backbone.pruefe_lizenz``).
MARKE_LIZENZ_OFFEN = "Lizenz offen"
MARKE_FORSCHUNG = "nur Forschung"
MARKE_KEINE = "keine"
MARKE_UNBEKANNT = "unbekannt"


class BerichtError(ValueError):
    """Der Bericht lässt sich nicht schreiben — und der Satz sagt, warum."""


# ---------------------------------------------------------------------------------------------
# Text: Kodierung, Breite, Umbruch
# ---------------------------------------------------------------------------------------------

def _kodiere(text) -> bytes:
    """Ein Text als WinAnsi-Bytes; Steuerzeichen werden Leerzeichen, Fremdes wird «?»."""
    sauber = "".join(" " if (ord(z) < 32 or 0x7F <= ord(z) < 0xA0) else z for z in str(text))
    return sauber.encode("cp1252", errors="replace")


def _geviert(b: int) -> float:
    """Obere Schätzung der Breite eines Zeichens in Geviert, Helvetica und Helvetica-Bold.

    Klassen statt Tabelle: Die echten Breiten sind höchstens so gross wie hier angenommen
    (Grossbuchstaben bis 0,78 Geviert, «M» und «W» bis 0,95, Kleinbuchstaben ohne «m» und «w»
    bis 0,61, Ziffern 0,56, schmale Zeichen 0,33, Leerzeichen 0,28).
    """
    z = chr(b)
    if z == " ":
        return 0.28
    if z in "MWmw@%":
        return 0.95
    if z in "il.,:;'!|()[]jtf/-":
        return 0.40
    if "0" <= z <= "9":
        return 0.56
    if "a" <= z <= "z":
        return 0.61
    if "A" <= z <= "Z" or b >= 0xC0:
        return 0.78
    return 1.0


_GEVIERT = tuple(_geviert(b) for b in range(256))


def _summe(roh: bytes, summe: float = 0.0) -> float:
    """``summe`` um die Breiten von ``roh`` weitergezählt, in Geviert.

    Zeichen für Zeichen und nicht mit ``sum``: Das rundet ab Python 3.12 anders, und eine Zeile
    an der Grenze bräche je nach Fassung woanders um.
    """
    for b in roh:
        summe += _GEVIERT[b]
    return summe


def _breite(roh: bytes, groesse: float) -> float:
    """Obere Schätzung der Breite in Punkt, siehe :func:`_geviert`."""
    return _summe(roh) * groesse


def _passt_bis(wort: bytes, ab: int, groesse: float, breite: float) -> int:
    """Bis wohin ``wort[ab:]`` in eine Zeile passt, mindestens ein Zeichen."""
    summe = 0.0
    for i in range(ab, len(wort)):
        summe += _GEVIERT[wort[i]]
        if summe * groesse > breite:
            return max(i, ab + 1)
    return len(wort)


def _umbrechen(text, groesse: float, breite: float = _SATZBREITE) -> list[bytes]:
    """Ein Absatz in Zeilen, die in ``breite`` passen. Ein Wort, das allein zu lang ist, wird
    hart geteilt, statt über den Rand zu laufen.

    Jedes Zeichen wird höchstens dreimal gemessen (A1517): Früher wurde ein langes Wort für jedes
    abgeschnittene Zeichen von vorn gemessen, und ein Bildname mit 6000 Zeichen hielt alle
    Berichte 47 Sekunden auf.
    """
    zeilen: list[bytes] = []
    aktuell, summe = b"", 0.0                 # die offene Zeile und ihre Breite in Geviert
    for wort in _kodiere(text).split(b" "):
        if not wort:
            continue
        ab, bis = 0, _passt_bis(wort, 0, groesse, breite)
        while bis < len(wort):
            if aktuell:
                zeilen.append(aktuell)
                aktuell = b""
            zeilen.append(wort[ab:bis])
            ab, bis = bis, _passt_bis(wort, bis, groesse, breite)
        rest = wort[ab:]
        if aktuell:
            weiter = _summe(rest, summe + _GEVIERT[0x20])
            if weiter * groesse <= breite:
                aktuell, summe = aktuell + b" " + rest, weiter
                continue
            zeilen.append(aktuell)
        aktuell, summe = rest, _summe(rest)
    if aktuell or not zeilen:
        zeilen.append(aktuell)
    return zeilen


def _pdf_text(roh: bytes) -> bytes:
    """Bytes als PDF-Zeichenkette, nur mit ASCII im Inhaltsstrom (alles über 126 oktal)."""
    aus = bytearray(b"(")
    for b in roh:
        if b in (0x28, 0x29, 0x5C):
            aus += b"\\" + bytes([b])
        elif 32 <= b <= 126:
            aus.append(b)
        else:
            aus += b"\\%03o" % b
    return bytes(aus + b")")


class _Seite:
    """Ein Inhaltsstrom, von oben nach unten gefüllt."""

    def __init__(self):
        self.ops: list[bytes] = []
        self.y = _HOEHE - _RAND
        self.bild: str | None = None   # Name der Bildressource, wenn es eine gibt
        self.ohne: str | None = None   # "fehlt" oder "unlesbar", wenn es kein Bild gibt
        self.rest: list[bytes] = []    # Zeilen der Hinweise, die auf Folgeseiten gehören

    def platz(self) -> float:
        return self.y - _UNTEN

    def zeile(self, roh: bytes, *, fett=False, groesse=10.0, abstand=_ZEILE):
        self.y -= abstand
        schrift = b"/F2" if fett else b"/F1"
        self.ops.append(b"BT %s %.1f Tf %d %.1f Td %s Tj ET" % (
            schrift, groesse, _RAND, self.y, _pdf_text(roh)))

    def absatz(self, text, *, fett=False, groesse=10.0, abstand=_ZEILE, hoechstens=None):
        zeilen = _umbrechen(text, groesse)
        if hoechstens is not None and len(zeilen) > hoechstens:
            zeilen = zeilen[:hoechstens]
            letzte = zeilen[-1]
            zusatz = _kodiere(" … (gekürzt, vollständig in der Mappe)")
            while letzte and _breite(letzte + zusatz, groesse) > _SATZBREITE:
                letzte = letzte[:-1]
            zeilen[-1] = letzte + zusatz
        for roh in zeilen:
            self.zeile(roh, fett=fett, groesse=groesse, abstand=abstand)

    def luecke(self, punkte: float):
        self.y -= punkte

    def setze_bild(self, name: str, breite_px: int, hoehe_px: int):
        massstab = min(_SATZBREITE / breite_px, _BILDHOEHE_MAX / hoehe_px)
        b, h = breite_px * massstab, hoehe_px * massstab
        self.y -= h + 6
        self.ops.append(b"q %.2f 0 0 %.2f %.2f %.2f cm /%s Do Q" % (
            b, h, _RAND + (_SATZBREITE - b) / 2, self.y, name.encode("ascii")))
        self.bild = name

    def strom(self) -> bytes:
        return b"\n".join(self.ops) + b"\n"


# ---------------------------------------------------------------------------------------------
# Bilder
# ---------------------------------------------------------------------------------------------

def _png_direkt(pfad: Path) -> dict | None:
    """Der Datenstrom eines PNG, wie er in der Datei steht, oder ``None``: dann der alte Weg.

    PDF liest PNG-Zeilen samt Filterbyte selbst (``/Predictor 15``). Direkt geht nur, was dort
    dieselben Bildpunkte ergibt wie entpackt: Grau oder RGB, 8 Bit, unverschränkt. Alpha braucht
    in PDF eine eigene Maske, 16 Bit wird für den Bericht gekürzt; beides steht so nicht in der
    Datei.

    Der PDF-Leser meldet einen kaputten Strom nicht, er zeigt ein halbes Bild. Darum wird der
    Strom hier ganz entpackt und verlangt: Prüfsumme jedes Blocks und des Stroms, genau die Länge
    aus dem Kopf, nichts dahinter, nur die Filterarten 0 bis 4. Jeder Zweifel ergibt ``None``;
    den Satz dazu findet der alte Weg.
    """
    from aiimaging import bildlesen  # noqa: PLC0415

    kopf, idat = None, bytearray()
    try:
        daten = pfad.read_bytes()
        if daten[:8] != bildlesen.PNG_SIGNATUR:
            return None
        for typ, inhalt in bildlesen._png_bloecke(daten, pfad):
            if typ == b"IHDR":
                if kopf is not None or len(inhalt) != 13:
                    return None
                kopf = struct.unpack(">IIBBBBB", inhalt)
            elif typ == b"IDAT":
                idat += inhalt
        if kopf is None or kopf[2:] not in ((8, 0, 0, 0, 0), (8, 2, 0, 0, 0)):
            return None
        breite, hoehe, _bit, farbtyp = kopf[:4]
        kanaele = 3 if farbtyp == 2 else 1
        zeile = 1 + breite * kanaele
        erwartet = hoehe * zeile
        # Mehr als rund das 1032-Fache gibt zlib nicht her: ein Kopf, der mehr behauptet, lügt.
        if breite == 0 or hoehe == 0 or erwartet > 1100 * len(idat):
            return None
        entpacker = zlib.decompressobj()
        roh = entpacker.decompress(idat, erwartet + 1)
        if len(roh) != erwartet or not entpacker.eof or entpacker.unused_data:
            return None
    except (bildlesen.BildError, OSError, zlib.error):
        return None
    if max(roh[::zeile]) > 4:
        return None
    return {"breite": breite, "hoehe": hoehe, "kanaele": kanaele, "daten": bytes(idat),
            "alpha": None, "direkt": True}


#: Schon geprüfte Bilddateien: Pfad → (Grösse, Zeiten, Nummer) und das Ergebnis.
_GEPRUEFT: dict[str, tuple] = {}


def bild_befund(eintrag, pfad) -> str | None:
    """Was dem Urteil dieses Eintrags an seiner Datei im Weg steht (A1369).

    ``"unlesbar"``: kein heiles Bild. ``"geaendert"``: heil, aber nicht die Datei, zu der das
    Urteil gehört. ``None``: nichts, auch wenn die Mappe keine Prüfsumme führt.
    """
    from aiimaging import projekt as mappe  # noqa: PLC0415

    soll = mappe.bild_summe(eintrag)
    mangel, summe = _bild_stand(pfad, soll)
    if mangel is not None:
        return "unlesbar"
    return "geaendert" if soll is not None and summe != soll else None


def bilder_vorauslesen(bilder, wurzel) -> None:
    """Liest die Bilder einer Mappe zu viert nebeneinander, damit das erste Öffnen trotz
    Prüfsumme nicht länger dauert (A1369). Das Ergebnis merkt sich :func:`_bild_stand`."""
    from aiimaging import projekt as mappe  # noqa: PLC0415

    wege = [((Path(wurzel) / b["bild"]).resolve(), mappe.bild_summe(b)) for b in bilder or []
            if isinstance(b, dict) and _bild_fehlt(Path(wurzel), b.get("bild")) is None]
    if len(wege) > 1:
        with ThreadPoolExecutor(max_workers=4) as gruppe:
            list(gruppe.map(lambda w: _bild_stand(*w), wege))


def bild_mangel(pfad) -> str | None:
    """Warum diese Datei kein heiles Bild ist, oder ``None`` (A1374).

    Erkannt wird am Inhalt, nicht an der Endung. PNG: Kopf, Bilddaten, Schlussblock und die
    Prüfsumme jedes tragenden Blocks; das fängt leere, abgeschnittene und beschädigte Dateien.
    JPEG und WebP: Aufbau, Ende und Löcher aus Nullen (A1369). Entpackt wird nur im Zweifel,
    damit eine Mappe mit vielen Bildern schnell aufgeht. Aus demselben Grund gilt ein Ergebnis,
    solange sich die Datei nicht ändert.
    """
    return _bild_stand(pfad)[0]


def _bild_stand(pfad, soll: str | None = None) -> tuple[str | None, str | None]:
    """``(mangel, summe)``. Ist die Datei die beurteilte (``soll``), war sie als Bild lesbar;
    ein JPEG oder WebP wird dann nicht noch einmal angezweifelt."""
    try:
        s = os.stat(pfad)
        stand = (s.st_size, s.st_mtime_ns, s.st_ctime_ns, s.st_ino)
        alt = _GEPRUEFT.get(str(pfad))
        if alt is not None and alt[0] == stand:
            return alt[1:]
        daten = Path(pfad).read_bytes()
    except OSError:
        return "die Datei lässt sich nicht lesen", None
    # Gerechnet wie in `projekt.fingerabdruck`, aber ohne die Datei ein zweites Mal zu lesen.
    summe = hashlib.sha256(daten)
    summe.update(str(len(daten)).encode("ascii"))
    summe = summe.hexdigest()
    fremd = daten[:2] == b"\xff\xd8" or daten[:4] == b"RIFF"
    mangel = None if fremd and summe == soll else _inhalt_mangel(daten)
    # EINE EBEN GESCHRIEBENE Datei wird nicht gemerkt: Sie kann sich im selben Takt der Uhr
    # noch einmal ändern, und Grösse und Zeit sähen gleich aus.
    if abs(time.time_ns() - max(s.st_mtime_ns, s.st_ctime_ns)) > 2_000_000_000:
        if len(_GEPRUEFT) >= 5000:
            _GEPRUEFT.clear()
        _GEPRUEFT[str(pfad)] = (stand, mangel, summe)
    return mangel, summe


def _inhalt_mangel(daten: bytes, *, entpacken: bool = False) -> str | None:
    from aiimaging import bildlesen  # noqa: PLC0415

    kaputt = "die Datei ist abgeschnitten oder beschädigt"
    if not daten:
        return "die Datei ist leer"
    if daten[:2] == b"\xff\xd8":
        return None if _jpeg_ganz(daten) else kaputt
    if daten[:4] == b"RIFF" and daten[8:12] == b"WEBP":
        ende = 8 + int.from_bytes(daten[4:8], "little")
        return None if len(daten) >= ende and not _webp_loch(daten, 12, ende) else kaputt
    if daten[:8] != bildlesen.PNG_SIGNATUR:
        return kaputt if bildlesen.PNG_SIGNATUR.startswith(daten[:8]) else "die Datei ist kein Bild"
    sicht, p, gesehen, idat = memoryview(daten), 8, set(), bytearray()
    while p + 12 <= len(daten):
        laenge, typ = int.from_bytes(sicht[p:p + 4], "big"), bytes(sicht[p + 4:p + 8])
        ende = p + 12 + laenge
        if ende > len(daten) or (not gesehen and typ != b"IHDR"):
            return kaputt
        # Klein geschriebene Blöcke sind Beiwerk; ein Browser zeigt das Bild auch ohne sie.
        if typ[:1].isupper() and zlib.crc32(sicht[p + 4:ende - 4]) != int.from_bytes(
                sicht[ende - 4:ende], "big"):
            return kaputt
        gesehen.add(typ)
        if typ == b"IDAT" and entpacken:
            idat += sicht[p + 8:ende - 4]
        if typ == b"IEND":
            if b"IDAT" not in gesehen:
                return kaputt
            if entpacken:
                return None if _strom_ganz(daten, idat) else kaputt
            return None
        p = ende
    return kaputt


#: Eine Marke im Datenstrom eines JPEG: ``FF`` und etwas anderes als Füllung oder Neustart.
_JPEG_MARKE = re.compile(rb"\xff[^\x00\xff\xd0-\xd7]")
#: So viele Nullen am Stück machen misstrauisch.
_LOCH = bytes(512)
#: Darüber wird ein JPEG nicht mehr nachgerechnet (rund eine Sekunde je MB).
_JPEG_NACHRECHNEN_BIS = 16 * 1024 * 1024


def _webp_loch(daten: bytes, p: int, ende: int) -> bool:
    """Ob in den Bilddaten eines verlustbehafteten WebP ein Loch aus Nullen klafft (A1369).

    Eine leere weisse Fläche ergibt auch in einer heilen Datei Nullen, gemessen höchstens ein Byte
    je 40 Bildfelder zu 16x16. Erst was darüber hinausgeht, ist ein Loch. Verlustfrei (``VP8L``)
    kommen beliebig lange Nullfolgen in heilen Zeichnungen vor, dort wird nichts behauptet.
    """
    while p + 8 <= ende:
        typ, n = daten[p:p + 4], int.from_bytes(daten[p + 4:p + 8], "little")
        bis = min(ende, p + 8 + n)
        if typ == b"VP8 ":
            breite, hoehe = (int.from_bytes(daten[p + i:p + i + 2], "little") & 0x3FFF
                             for i in (14, 16))
            felder = -(-breite // 16) * -(-hoehe // 16)
            if daten.find(bytes(64 + felder // 32), p + 8, bis) >= 0:
                return True
        if typ == b"ANMF" and _webp_loch(daten, p + 24, bis):
            return True
        p += 8 + n + (n & 1)
    return False


def _jpeg_ganz(daten: bytes) -> bool:
    """Ob ein JPEG bis zu seinem Ende da ist (A1369).

    Gegangen wird von Block zu Block bis zur Endmarke; was dahinter hängt, etwa der Film eines
    Handyfotos, gehört nicht zum Bild. Fehlt die Endmarke, oder stehen im Datenstrom auffällig
    viele Nullen, entscheidet das Nachzählen der Bildblöcke (:func:`_jpeg_strom_ganz`). Geht das
    nicht (stufenweise aufgebautes Bild), zählt nur, ob die Endmarke da ist.
    """
    p, tafeln, rahmen, neustart, gesehen = 2, {}, None, 0, set()
    while True:
        p = daten.find(b"\xff", p)
        while p >= 0 and daten[p + 1:p + 2] == b"\xff":
            p += 1
        if p < 0 or p + 4 > len(daten):
            return bool(gesehen) and p >= 0 and daten[p:p + 2] == b"\xff\xd9"
        marke = daten[p + 1]
        if marke == 0xD9:
            return bool(gesehen)
        if marke == 0 or 0xD0 <= marke <= 0xD8 or marke == 1:
            p += 2
            continue
        laenge = int.from_bytes(daten[p + 2:p + 4], "big")
        block = daten[p + 4:p + 2 + laenge]
        if len(block) != laenge - 2:
            return False
        p += 2 + laenge
        try:
            if marke == 0xC4:
                _jpeg_tafeln(block, tafeln)
            elif marke == 0xDD:
                neustart = int.from_bytes(block[:2], "big")
            elif 0xC0 <= marke <= 0xCF and marke != 0xC8 and marke != 0xCC:
                rahmen = (marke, int.from_bytes(block[1:3], "big"),
                          int.from_bytes(block[3:5], "big"),
                          {block[i]: (block[i + 1] >> 4, block[i + 1] & 15)
                           for i in range(6, 6 + 3 * block[5], 3)})
        except (IndexError, ValueError):
            return False
        if marke != 0xDA:
            continue
        gesehen |= set(block[1:1 + 2 * block[0]:2]) if block else set()
        naechste = _JPEG_MARKE.search(daten, p)
        bis = naechste.start() if naechste else len(daten)
        loch = daten.find(_LOCH, p, bis)
        zaehlbar = (rahmen is not None and rahmen[0] in (0xC0, 0xC1)
                    and bis - p <= _JPEG_NACHRECHNEN_BIS)
        # EIN LOCH IST NUR EINES, WENN DAS ZÄHLEN ES BELEGT. Stufenweise aufgebaut gibt eine weisse
        # Fläche auch in einer heilen Datei lange Nullfolgen; dort wird aus Nullen nichts geschlossen.
        if naechste is None or (loch >= 0 and zaehlbar):
            if not zaehlbar:
                return False
            ganz = _jpeg_strom_ganz(daten[p:bis], block, rahmen, tafeln, neustart,
                                    loch - p if loch >= 0 else None)
            if not ganz:
                return False
            if naechste is None:
                return gesehen >= set(rahmen[3])        # ohne Endmarke: alle Farben da?
        p = bis


def _jpeg_tafeln(block: bytes, tafeln: dict) -> None:
    """Die Codetafeln eines ``DHT``-Blocks als Nachschlageliste über 16 Bit: Codelänge, Zeichen."""
    i = 0
    while i < len(block):
        zahl = block[i + 1:i + 17]
        werte = block[i + 17:i + 17 + sum(zahl)]
        liste, n = [], 0
        for laenge, wieviele in enumerate(zahl, 1):
            for _ in range(wieviele):
                liste += [(laenge, werte[n])] * (1 << (16 - laenge))
                n += 1
        if len(liste) > 65536:
            raise ValueError("Codetafel zu gross")
        tafeln[block[i]] = liste + [None] * (65536 - len(liste))
        i += 17 + n


def _jpeg_strom_ganz(strom: bytes, kopf: bytes, rahmen, tafeln: dict, neustart: int,
                     loch: int | None) -> bool:
    """Ob der Datenstrom genau die Bildblöcke hergibt, die der Kopf verspricht.

    Gezählt wird, gerechnet nicht: Ein Loch verschiebt die Codes, und dann bleiben Daten übrig
    oder sie reichen nicht. Nullen, die erst nach dem letzten Bildblock stehen, sind Füllung.
    """
    _, hoehe, breite, farben = rahmen
    try:
        teile = [(farben[kopf[i]], tafeln[kopf[i + 1] >> 4], tafeln[16 + (kopf[i + 1] & 15)])
                 for i in range(1, 1 + 2 * kopf[0], 2)]
        h, v = (max(f[k] for f in farben.values()) for k in (0, 1))
        if len(teile) == 1:                    # allein liegt eine Farbe ohne Auffüllung
            (fh, fv), dc, ac = teile[0]
            einheiten = -(-breite * fh // (8 * h)) * -(-hoehe * fv // (8 * v))
            folge = [(dc, ac)]
        else:
            einheiten = -(-breite // (8 * h)) * -(-hoehe // (8 * v))
            folge = [(dc, ac) for (fh, fv), dc, ac in teile for _ in range(fh * fv)]
    except (KeyError, IndexError, ZeroDivisionError):
        return False
    if einheiten <= 0:
        return False
    stelle = 0
    for stueck in re.split(rb"\xff+[\xd0-\xd7]", strom):
        roh = stueck.replace(b"\xff\x00", b"\xff")
        grenze, bit, puffer = 8 * len(roh), 0, roh + b"\xff\xff\xff\xff"
        soll = min(neustart, einheiten) if neustart else einheiten
        for _ in range(soll):
            for dc, ac in folge:
                k, tafel = 0, dc
                while k < 64:
                    i = bit >> 3
                    code = tafel[((puffer[i] << 16 | puffer[i + 1] << 8 | puffer[i + 2])
                                  >> (8 - (bit & 7))) & 0xFFFF] if bit < grenze else None
                    if code is None:
                        return False
                    laenge, z = code
                    bit += laenge + (z & 15)
                    if k == 0:
                        k, tafel = 1, ac
                    elif z & 15:
                        k += (z >> 4) + 1
                    elif z == 0xF0:
                        k += 16
                    else:
                        break
                if k > 64 or bit > grenze:
                    return False
        einheiten -= soll
        if einheiten == 0:
            if loch is None:
                return True
            if grenze - bit < 16:
                return True                    # auf das Byte genau aufgegangen
            # Wo der letzte Bildblock im Strom endet, die gestopften Nullen mitgezählt.
            ende = (bit + 7) >> 3
            ende += roh[:ende].count(b"\xff")
            return loch >= stelle + ende - 1
        stelle += len(stueck) + 2
    return False


def _strom_ganz(daten: bytes, idat) -> bool:
    """Ob der gepackte Strom eines PNG aufgeht und so viele Zeilen gibt, wie der Kopf sagt."""
    breite, hoehe, bit, farbtyp, _k, _f, verschraenkt = struct.unpack(">IIBBBBB", daten[16:29])
    kanaele = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}.get(farbtyp)
    if not (breite and hoehe and kanaele):
        return False
    zeile = 1 + (breite * kanaele * bit + 7) // 8
    # Verschränkt liegen sieben Teilbilder hintereinander; ihre Länge rechnet hier niemand nach.
    erwartet = 1 if verschraenkt else hoehe * zeile
    if erwartet > 1100 * len(idat):                     # mehr gibt zlib nicht her
        return False
    entpacker = zlib.decompressobj()
    try:
        roh = entpacker.decompress(idat)
    except zlib.error:
        return False
    return entpacker.eof and len(roh) >= erwartet and (
        bool(verschraenkt) or max(roh[:erwartet:zeile]) <= 4)


def _ist_kaputt(eintrag: dict, pfad: Path) -> bool:
    """Ob ein Bild, das der Bericht nicht setzen konnte, wirklich kaputt ist. Ein heiles, das er
    bloss nicht setzen kann (Palette, JPEG), behält sein Urteil."""
    if bild_befund(eintrag, pfad) == "unlesbar":
        return True
    try:
        daten = pfad.read_bytes()
        return daten[:1] == b"\x89" and _inhalt_mangel(daten, entpacken=True) is not None
    except OSError:
        return True


def _bild_fehlt(wurzel: Path, name) -> str | None:
    """Warum es zu diesem Eintrag keine Bilddatei in der Mappe gibt, oder ``None``."""
    if not isinstance(name, str) or not name.strip():
        return "der Eintrag nennt keine Bilddatei"
    from aiimaging import projekt as mappe  # noqa: PLC0415

    weg = Path(name)
    try:
        ziel = None if weg.is_absolute() or ".." in weg.parts else mappe.ziel_in_der_mappe(wurzel, name)
        if ziel is None:
            return "die Bilddatei liegt nicht in der Mappe"
        return None if stat.S_ISREG(ziel.lstat().st_mode) else "die Datei fehlt in der Mappe"
    except (FileNotFoundError, NotADirectoryError):
        return "die Datei fehlt in der Mappe"
    except (OSError, RuntimeError, ValueError):
        return "die Datei lässt sich nicht lesen"


def _bild_lesen(wurzel: Path, name) -> tuple[dict | None, str | None]:
    """``({breite, hoehe, kanaele, daten, alpha, direkt}, None)`` oder ``(None, satz)``.

    ``daten`` sind die Bildpunkte, bei ``direkt`` der fertige Datenstrom aus dem PNG.
    Der Satz nennt nie einen Plattenpfad (Regel 3), nur den Namen in der Mappe.
    """
    from aiimaging import bildlesen  # noqa: PLC0415 – ortsgebunden wie in der übrigen Bildkette

    fehlt = _bild_fehlt(wurzel, name)
    if fehlt is not None:
        return None, fehlt
    pfad = wurzel / name
    try:
        direkt = _png_direkt(pfad)
        if direkt is not None:
            return direkt, None
        aus, breite, hoehe, bittiefe, farbtyp, kanaele, bpp = bildlesen._png_entpacken(pfad)
    except bildlesen.BildError:
        return None, "kein lesbares PNG (nur PNG mit 8 oder 16 Bit, ohne Palette)"
    except (OSError, ValueError, zlib.error):
        return None, "die Datei lässt sich nicht lesen"
    if bittiefe == 16:
        aus = aus[0::2]          # das höherwertige Byte jedes Kanals (big-endian)
    farbe_n = 1 if kanaele in (1, 2) else 3
    if kanaele in (2, 4):
        pixel = breite * hoehe
        farbe = bytearray(pixel * farbe_n)
        alpha = bytearray(pixel)
        for i in range(pixel):
            farbe[i * farbe_n:(i + 1) * farbe_n] = aus[i * kanaele:i * kanaele + farbe_n]
            alpha[i] = aus[i * kanaele + farbe_n]
    else:
        farbe, alpha = bytes(aus), None
    return {"breite": breite, "hoehe": hoehe, "kanaele": farbe_n, "daten": bytes(farbe),
            "alpha": None if alpha is None else bytes(alpha), "direkt": False}, None


# ---------------------------------------------------------------------------------------------
# Inhalt je Bild
# ---------------------------------------------------------------------------------------------

def _urteil(eintrag: dict) -> str:
    if eintrag.get("entwurf") is True:
        return "Entwurf, nicht geprüft"
    urteil = eintrag.get("geometrie_bestanden")
    if urteil is True:
        return "bestanden"
    if urteil is False:
        return "nicht bestanden"
    if urteil is None:
        return "nicht gemessen"
    # `is` und nicht `==`: eine 1 ist kein Urteil (projekt.vermerke_bild, Befund 21.09.2026).
    return "unklar (der Eintrag trägt kein gültiges Urteil)"


#: Die Wörter der Seite (``urteilswort`` in ``seite.html``): dasselbe Bild, dasselbe Urteil (A1593).
BESTANDEN = "Grobprüfung bestanden"
DURCHGEFALLEN = "durchgefallen"
NICHT_BEURTEILBAR = "nicht beurteilbar"
#: Die drei Stufen seit A1592. Ein Bild ohne Stufe wurde früher geprüft und behält sein Wort.
STUFENWORT = {haustreue.GUT: "Grobprüfung gut", haustreue.UNSICHER: "unsicher, bitte ansehen",
              haustreue.ANDERES_HAUS: "anderes Haus"}
_ZUR_STUFE = {haustreue.GUT: True, haustreue.UNSICHER: None, haustreue.ANDERES_HAUS: False}
SATZ_GROB = "Die Prüfung ist grob. Vergleiche das Bild selbst mit deinem Modell."


def _urteilswort(eintrag: dict) -> str:
    """Das Urteil, wie es im Bericht steht. :func:`_urteil` behält seine Wörter, denn die
    Vorführkette zählt mit ihnen."""
    wort = _urteil(eintrag)
    stufe = haustreue.stufe_von(eintrag)
    # Nur zum Urteil, das die Stufe gefällt hat: Ein Entwurf oder ein geändertes Urteil behält sein Wort.
    if stufe and eintrag.get("entwurf") is not True and eintrag.get("geometrie_bestanden") is _ZUR_STUFE[stufe]:
        return STUFENWORT[stufe]
    if wort == "nicht gemessen":
        # Gemessen, aber ohne Urteil: dasselbe Zeichen, an dem die Seite es erkennt.
        herkunft = eintrag.get("herkunft")
        messung = herkunft.get("messung") if isinstance(herkunft, dict) else None
        if isinstance(messung, dict) and messung.get("gesamtwert_anwendbar") is False:
            return NICHT_BEURTEILBAR
    return {"bestanden": BESTANDEN, "nicht bestanden": DURCHGEFALLEN}.get(wort, wort)


#: Woran der lange Grund erkannt wird, und der kurze Satz dafür (A1588). Die Reihenfolge zählt.
_KURZ = (
    ("angehalten, bevor", "Der Lauf wurde angehalten, bevor das Bild geprüft war."),
    ("keine Geometrie-Prüfung", "In diesem Lauf war die Geometrieprüfung nicht eingeschaltet."),
    ("kein Urteil geliefert", "Die Geometrieprüfung ist nicht gelaufen oder gescheitert."),
    ("von Hand gearbeitet", "An diesem Bild wurde von Hand gearbeitet, dafür gilt die Geometrieprüfung nicht."),
    ("widersprechen sich", "Zwei Prüfungen kommen zu verschiedenen Ergebnissen."),
    ("aber kein Urteil gefällt", "Die Geometrieprüfung ist unvollständig, die Messung am Haus selbst fehlt."),
)


def hausanteil(eintrag: dict) -> float | None:
    """Wie viel des Bildes das Haus füllt, wenn es für ein Urteil zu wenig war (0 bis 1), sonst ``None``."""
    herkunft = eintrag.get("herkunft")
    herkunft = herkunft if isinstance(herkunft, dict) else {}
    messung = herkunft.get("messung")
    if not isinstance(messung, dict) or messung.get("gesamtwert_anwendbar") is not False:
        return None
    fund = re.search(r"füllt nur (\d+(?:\.\d+)?)\s?%", str(herkunft.get("grund") or ""))
    return float(fund.group(1)) / 100.0 if fund else None


def kurzer_grund(eintrag: dict) -> str | None:
    """Warum ein Bild ohne Urteil ist, in einem kurzen Satz (A1588). ``None``, wenn es eines hat oder ein Entwurf ist.

    Der lange Satz der Prüfung bleibt daneben stehen; er nennt die Messwerte.
    """
    if eintrag.get("geometrie_bestanden") is not None or eintrag.get("entwurf") is True:
        return None
    anteil = hausanteil(eintrag)
    if anteil is not None:
        from . import geometrie_qa
        grenze = geometrie_qa.ANTEIL_GEMESSEN_NIEDRIG
        # Abgerundet: 19,6 % dürfen nicht als «20 %» neben der Grenze stehen.
        return (f"Das Haus füllt nur {math.floor(anteil * 100 + 1e-9)} % des Bildes. Ein Urteil gibt es ab "
                f"{grenze * 100:.0f} %.")
    herkunft = eintrag.get("herkunft")
    grund = " ".join(str((herkunft if isinstance(herkunft, dict) else {}).get("grund") or "").split())
    grund = grund.removeprefix(haustreue.KOPF[haustreue.UNSICHER]).strip()     # die Stufe steht schon als Wort davor
    for wort, satz in _KURZ:
        if wort in grund:
            return satz
    if not grund:
        return "In der Mappe steht kein Grund."
    if len(grund) <= 160:
        return grund
    erster = re.split(r"(?<=[.!?]) ", grund)[0]
    return erster if len(erster) <= 160 else erster[:157].rsplit(" ", 1)[0] + " …"


def _marke(herkunft: dict) -> str:
    lizenz = herkunft.get("lizenz")
    if not isinstance(lizenz, dict):
        return f"{MARKE_UNBEKANNT} (keine Lizenzauskunft am Bild)"
    if lizenz.get("lizenz_offen") is True:
        return f"{MARKE_LIZENZ_OFFEN} (nicht verkaufbar, bis die Lizenz gelöst ist)"
    if lizenz.get("forschung") is True:
        return f"{MARKE_FORSCHUNG} (nicht im Produkt)"
    if lizenz.get("darf") is True:
        return MARKE_KEINE
    return f"{MARKE_UNBEKANNT} (die Lizenzauskunft gibt das Modell nicht frei)"


def _fassung(projekt: dict, index: int, herkunft: dict) -> str:
    """Gegen welche Modellfassung das Bild entstand.

    Steht sie am Bild (``herkunft.modell_fassung``), gilt sie. Sonst aus dem Verlauf der Mappe:
    ``modell_fassungen`` zählt je ersetzter Fassung die Bilder bis dahin, und die Liste der
    Bilder wächst nur hinten (``projekt.vermerke_bild``). Ohne Verlauf ist es die Fassung der
    Mappe.
    """
    am_bild = herkunft.get("modell_fassung")
    if isinstance(am_bild, int) and not isinstance(am_bild, bool) and am_bild >= 1:
        return f"Modellfassung {am_bild}"
    verlauf = [v for v in (projekt.get("modell_fassungen") or []) if isinstance(v, dict)]
    for stand in sorted(verlauf, key=lambda v: v.get("fassung") if isinstance(
            v.get("fassung"), int) else 0):
        bis = stand.get("bilder_bis_dahin")
        if isinstance(bis, int) and isinstance(stand.get("fassung"), int) and index < bis:
            return f"Modellfassung {stand['fassung']}"
    nummer = (projekt.get("modell") or {}).get("fassung")
    return f"Modellfassung {nummer if isinstance(nummer, int) and nummer >= 1 else 1}"


def _angabe(wert) -> str:
    if wert is None or (isinstance(wert, str) and not wert.strip()):
        return "unbekannt"
    return str(wert)


#: Ein absoluter Pfad: ``/…``, ``\\\\rechner\\…``, ``C:\\…``, ``C:/…`` oder ``file:…``.
_ABSOLUT = re.compile(r"\s*(?:[/\\]|[a-z]:[/\\]|file:)", re.IGNORECASE)


def _bildname(name) -> str:
    """Der Name im Bericht: wie in der Mappe, von einem absoluten Pfad nur der Dateiname.

    Ein Plattenpfad gehört in keinen Bericht (Regel 3). Erkannt werden beide Schreibweisen auf
    jedem Rechner, denn die Mappe kann von einem anderen kommen; ``pathlib`` kennt nur die eigene.
    """
    if isinstance(name, str) and _ABSOLUT.match(name):
        return _angabe(re.split(r"[/\\]+", name.strip().rstrip("/\\"))[-1])
    return _angabe(name)


def satz_augenhoehe(herkunft) -> str | None:
    """Ab welcher Höhe die Augenhöhe eines Bildes zählt (A1597), für das PDF und die Seite. Steckt die
    Kamera in einem Teil des Modells, steht das davor (A1604).

    ``None`` bei einem Bild ohne diese Angaben: ein älteres, oder eines ohne erkanntes Gelände.
    """
    im_koerper = herkunft.get("im_koerper") if isinstance(herkunft, dict) else None
    return " ".join(s for s in (im_koerper, _satz_boden(herkunft)) if isinstance(s, str) and s) or None


def _satz_boden(herkunft) -> str | None:
    ab = herkunft.get("augenhoehe_ab") if isinstance(herkunft, dict) else None
    try:
        z, ueber, weit = (float(ab[n]) for n in ("z", "ueber_m", "abstand_m"))
        am_ort = ab["bezug"] == "terrain_an_kamera"
        if not all(map(math.isfinite, (z, ueber, weit))):
            return None
    except (KeyError, TypeError, ValueError):
        return None

    def m(wert, stellen=2):
        return f"{round(wert, stellen) + 0.0:.{stellen}f} m".replace(".", ",")
    wo = "dem Gelände am Standpunkt" if am_ort else f"dem Gelände {m(weit, 1)} neben dem Standpunkt"
    return (f"Das Auge steht {m(abs(ueber))} {'über' if ueber >= 0 else 'unter'} dem Boden, "
            f"gezählt ab {wo}, Höhe {m(z)}.")


# ---------------------------------------------------------------------------------------------
# Die Vorbehalte am Bild (A1659)
# ---------------------------------------------------------------------------------------------

SATZ_NICHT_GEMESSEN = "Hinweise der Bildstufe: nicht gemessen."

#: Der Benutzerordner darf Leerzeichen tragen; er fällt, bevor der Rest des Weges gekürzt wird.
_HEIM = re.compile(r"(?:/home/|/Users/|\\Users\\)[^/\\'\"«»\n]+(?=[/\\])", re.IGNORECASE)
#: Die Ordner eines absoluten Weges (``/…``, ``C:\\…``, ``\\\\rechner\\…``, ``file:…``). «16/9» und «km/h» sind keiner.
_WEG = re.compile(r"(?:\bfile:/*|(?<![\w.])(?:[a-z]:[/\\]|\\\\|/))(?:[^\s'\"«»/\\]*[/\\])+", re.IGNORECASE)


def _ohne_weg(text: str) -> str:
    """Von jedem absoluten Weg bleibt nur der Dateiname (Regel 3)."""
    return _WEG.sub("", _HEIM.sub("/n", text))


#: Die Sätze der Web-Seite zu einer Unterlage, deren Datei nicht mehr trägt, was beurteilt wurde.
_UNTERLAGE_FEHLT = ("Bild fehlt: Die Datei liegt nicht in der Mappe. Liegt sie wieder an ihrem "
                    "Ort, gilt wieder, was in der Mappe zu ihm steht.")
_UNTERLAGE_UNLESBAR = ("Bild nicht lesbar: Die Datei ist leer oder beschädigt. Liegt sie wieder "
                       "heil an ihrem Ort, gilt wieder, was in der Mappe zu ihm steht.")
_UNTERLAGE_GEAENDERT = ("Bild geändert, Urteil gilt nicht: Die Datei ist nicht mehr dieselbe wie "
                        "beim Urteil. Liegt die ursprüngliche wieder an ihrem Ort, gilt es wieder.")


def _unterlage(projekt: dict, eintrag: dict, wurzel: Path) -> list[str]:
    """Der Block «Darunter liegt …» der Bildkarte; ohne geerbtes Urteil, wenn die Datei nicht mehr passt."""
    basis = eintrag.get("basis")
    if not isinstance(basis, dict) or not basis:
        return []
    name, urteil, grund = basis.get("bild"), basis.get("geometrie_bestanden"), basis.get("grund")
    zustand = None
    if name:
        if _bild_fehlt(wurzel, name):
            zustand, urteil, grund = " — dieses Bild fehlt.", None, _UNTERLAGE_FEHLT
        else:
            eigener = next((b for b in _bilder(projekt) if isinstance(b, dict) and b.get("bild") == name), None)
            befund = bild_befund(eigener, wurzel / name)
            if befund == "unlesbar":
                zustand, grund = " — dieses Bild ist nicht lesbar.", _UNTERLAGE_UNLESBAR
            elif befund == "geaendert":
                zustand, grund = " — dieses Bild wurde geändert.", _UNTERLAGE_GEAENDERT
    if zustand is None:
        wort = "bestanden" if urteil is True else "durchgefallen" if urteil is False else "nicht gemessen"
        zustand = f" — dessen Geometrie ist {wort}."
    saetze = [f"Darunter liegt {_bildname(name) if name else 'ein Bild'}{zustand}"]
    if grund:
        saetze.append(str(grund))
    if basis.get("herkunft"):
        saetze.append(f"Zuordnung: {basis['herkunft']}")
    return saetze


def _fassung_des_bildes(projekt: dict, index: int, eintrag: dict) -> int:
    """Zu welcher Fassung das Bild gehört, gerechnet wie auf der Web-Seite: für die Zeile «Fassung»
    und den Satz zum alten Modell dieselbe Zahl."""
    herkunft = eintrag.get("herkunft") if isinstance(eintrag.get("herkunft"), dict) else {}
    fassung = int(_fassung(projekt, index, herkunft).split()[-1])
    if herkunft.get("modell_fassung") is None:
        # Nach dem Wechsel noch einmal gerechnet: an der alten Stelle, aber am neuen Modell (A1339).
        ersetzt = {v.get("fassung"): v.get("ersetzt") for v in (projekt.get("modell_fassungen") or [])
                   if isinstance(v, dict)}
        vermerkt = eintrag.get("zuletzt_vermerkt")
        while isinstance(vermerkt, str) and isinstance(ersetzt.get(fassung), str) and vermerkt > ersetzt[fassung]:
            fassung += 1
    return fassung


def _von_damals(projekt: dict, index: int, eintrag: dict, wurzel: Path) -> list[str]:
    """«Das Urteil galt dem Modell von damals», unter denselben Bedingungen wie auf der Web-Seite."""
    modell = projekt.get("modell") if isinstance(projekt.get("modell"), dict) else {}
    heutige = modell.get("fassung")
    name = eintrag.get("bild")
    if not isinstance(heutige, int) or _bild_fehlt(wurzel, name) or \
            bild_befund(eintrag, wurzel / name) in ("unlesbar", "geaendert"):
        return []
    fassung = _fassung_des_bildes(projekt, index, eintrag)
    verlauf = [v for v in (projekt.get("modell_fassungen") or []) if isinstance(v, dict)]
    gleich = {v.get("fassung") for v in verlauf if v.get("gleicher_inhalt_wie_die_naechste") is True}
    if fassung == heutige or all(f in gleich for f in range(fassung, heutige)):
        return []
    return [f"Gehört zu Fassung {fassung} des Modells, geladen ist Fassung {heutige}. "
            "Das Urteil galt dem Modell von damals."]


def _vorbehalte(projekt: dict, index: int, eintrag: dict, wurzel: Path) -> list[str]:
    """Jeder Satz, den die Web-Seite an diesem Bild zeigt, in ihrer Reihenfolge.

    Gegenstück zu ``_hinweise_zum_bild`` und ``_standpunkt_zeile`` im Server der Web-Seite;
    ``tests/test_a1659_bericht_vorbehalt.py`` hält beide gleich. Ohne Messung der Bildstufe steht
    das da: Die leere Liste (nichts zu melden) lässt die Seite, wie sie ist.
    """
    from aiimaging import kette  # noqa: PLC0415

    def teil(wo, name):
        return wo.get(name) if isinstance(wo, dict) else None

    herkunft = eintrag.get("herkunft") if isinstance(eintrag.get("herkunft"), dict) else {}
    roh = teil(herkunft.get("messung"), "hinweise")
    gemessen = isinstance(roh, (list, tuple))
    saetze = [str(h) for h in roh if h not in (None, "")] if gemessen else [SATZ_NICHT_GEMESSEN]
    weitere = [*_unterlage(projekt, eintrag, wurzel)]
    stand = herkunft.get("modell_stand")
    if stand not in (None, "", "unveraendert"):
        weitere.append(f"Modellstand: {stand}")
    if teil(herkunft.get("standpunkt_skizze"), "von") == "mappe":
        weitere.append(teil(herkunft.get("standpunkt_skizze"), "zeile"))
    unterlage = herkunft.get("unterlage") if herkunft.get("skizze") else None
    if isinstance(unterlage, dict):
        grund = unterlage.get("grund") if isinstance(unterlage.get("grund"), str) else None
        if unterlage.get("gestreckt") is True:
            weitere.append(grund or "Die Skizze wurde auf ihre Unterlage GESTRECKT — sie hat nicht "
                                    "dasselbe Seitenverhältnis wie das Bild.")
        elif "bild" in unterlage and unterlage.get("bild") is None:
            weitere.append(grund or "Ohne Unterlage gezeichnet — gerechnet auf neutralem Grau.")
    fremd = herkunft.get("nicht_verstanden")
    if isinstance(fremd, list) and fremd:
        weitere.append(kette.satz_nicht_verstanden(fremd, am_bild=True))
    weitere.append(teil(herkunft.get("standpunkt_vorgabe"), "zeile"))
    for satz in weitere:
        if isinstance(satz, str) and satz.strip() and satz not in saetze:
            saetze.append(satz)
    return [_ohne_weg(s) for s in saetze]


#: Was unter den Hinweisen für die Marke frei bleibt: Abstand und zwei Zeilen.
_PLATZ_MARKE = 6 + 2 * _ZEILE


def _schreibe_vorbehalte(seite: _Seite, saetze: list[str]) -> list[bytes]:
    """Die Sätze vor die Marke, so weit Platz ist. Zurück kommen die Zeilen für die Folgeseiten."""
    zeilen = [roh for satz in saetze for roh in _umbrechen(satz, 10.0)]
    if not zeilen:
        return []
    seite.luecke(6)
    passt = max(0, int((seite.platz() - _PLATZ_MARKE) // _ZEILE))
    for roh in zeilen[:passt]:
        seite.zeile(roh)
    return zeilen[passt:]


def _mit_folgeseiten(seite: _Seite, nummer: str) -> list[_Seite]:
    """Die Bildseite und, was von den Hinweisen nicht auf sie passte. Nichts wird gekürzt."""
    seiten, offen = [seite], list(seite.rest)
    while offen:
        blatt = _Seite()
        blatt.zeile(_kodiere(f"{nummer} · Hinweise (Fortsetzung)"), fett=True, groesse=14, abstand=18)
        blatt.luecke(8)
        while offen and blatt.platz() >= _ZEILE:
            blatt.zeile(offen.pop(0))
        seiten.append(blatt)
    return seiten


def seitenzahl(projekt: dict, wurzel=None) -> int:
    """Wie viele Seiten der Bericht hat: Deckblatt plus eine Seite je Bild.

    Mit ``wurzel`` zählen die Folgeseiten für lange Hinweise mit; ob es welche braucht, hängt an
    der Höhe des Bildes.
    """
    bilder = _bilder(projekt)
    if wurzel is None:
        return SEITEN_VOR_DEN_BILDERN + len(bilder)
    return SEITEN_VOR_DEN_BILDERN + sum(
        len(_mit_folgeseiten(_bildseite(projekt, i, e, Path(wurzel), {}), "")) for i, e in enumerate(bilder))


def _bilder(projekt: dict) -> list:
    bilder = projekt.get("bilder") if isinstance(projekt, dict) else None
    return list(bilder) if isinstance(bilder, list) else []


def _deckblatt(projekt: dict, ohne: list) -> _Seite:
    """``ohne`` sagt je Bild, was :func:`_bildseite` fand: ``"fehlt"``, ``"unlesbar"``,
    ``"geaendert"`` oder ``None``."""
    from aiimaging import __version__  # noqa: PLC0415

    bilder = _bilder(projekt)
    zahl = dict.fromkeys((*STUFENWORT.values(), BESTANDEN, DURCHGEFALLEN), 0)
    fehlen, unlesbar = ohne.count("fehlt"), ohne.count("unlesbar")
    geaendert = ohne.count("geaendert")
    for eintrag, mangel in zip(bilder, ohne):
        # OHNE BILD KEIN URTEIL (A1361, A1374): Es zählt in keiner der beiden Zahlen.
        if mangel:
            continue
        wort = _urteilswort(eintrag) if isinstance(eintrag, dict) else ""
        if wort in zahl:
            zahl[wort] += 1
    rest = len(bilder) - sum(zahl.values()) - fehlen - unlesbar - geaendert
    gut, unsicher, anderes = (zahl[w] for w in STUFENWORT.values())
    alt = f"{zahl[BESTANDEN]} bestanden, {zahl[DURCHGEFALLEN]} durchgefallen"
    stufen = f"{gut} gut, {unsicher} unsicher, {anderes} anderes Haus"
    if gut + unsicher + anderes == 0:
        stufen = alt
    elif zahl[BESTANDEN] + zahl[DURCHGEFALLEN]:
        stufen += f", früher geprüft: {alt}"
    seite = _Seite()
    seite.zeile(_kodiere("Prüfbericht"), fett=True, groesse=20, abstand=22)
    seite.luecke(10)
    seite.absatz(f"Projekt: {_angabe(projekt.get('name'))}", fett=True, groesse=13, abstand=18)
    seite.luecke(8)
    seite.absatz(f"{len(bilder)} {'Bild' if len(bilder) == 1 else 'Bilder'}. "
                 f"Grobprüfung: {stufen}, {rest} ohne Urteil"
                 + (f", {fehlen} ohne Bilddatei (Bild fehlt)" if fehlen else "")
                 + (f", {unlesbar} mit unlesbarer Bilddatei (Bild nicht lesbar)" if unlesbar else "")
                 + (f", {geaendert} mit geändertem Bild (Urteil gilt nicht)" if geaendert else "")
                 + ".")
    seite.absatz(SATZ_GROB)
    nummer = (projekt.get("modell") or {}).get("fassung")
    seite.absatz(f"Modellfassung der Mappe: "
                 f"{nummer if isinstance(nummer, int) and nummer >= 1 else 1}.")
    seite.luecke(8)
    seite.absatz("Je Bild folgt eine Seite mit dem Bild, dem Urteil der Geometrieprüfung, ihrer "
                 "Begründung, der Herkunft (Bildmodell, Modellfassung, Seed) und der Marke.")
    seite.luecke(8)
    seite.absatz(f"Erstellt mit Visbox {__version__}.")
    return seite


def _bildseite(projekt: dict, index: int, eintrag, wurzel: Path, bilder_res: dict) -> _Seite:
    seite = _Seite()
    gesamt = len(_bilder(projekt))
    if not isinstance(eintrag, dict):
        seite.zeile(_kodiere(f"Bild {index + 1} von {gesamt}"), fett=True, groesse=14, abstand=18)
        seite.absatz("Eintrag ohne Angaben: die Mappe führt an dieser Stelle kein Bild.")
        return seite
    herkunft = eintrag.get("herkunft") if isinstance(eintrag.get("herkunft"), dict) else {}
    name = eintrag.get("bild")
    titel = eintrag.get("titel") if isinstance(eintrag.get("titel"), str) else None
    seite.absatz(f"Bild {index + 1} von {gesamt} · {_ohne_weg(titel) if titel else _bildname(name)}", fett=True,
                 groesse=14, abstand=18, hoechstens=2)
    seite.absatz(f"Datei: {_bildname(name)}", groesse=9, abstand=12, hoechstens=2)

    fehlt = _bild_fehlt(wurzel, name)
    bild, warum = _bild_lesen(wurzel, name)
    if bild is not None:
        res = f"Im{index + 1}"
        bilder_res[res] = bild
        seite.setze_bild(res, bild["breite"], bild["hoehe"])
    else:
        seite.luecke(6)
        seite.absatz(f"Bild nicht lesbar: {warum}.", hoechstens=2)
        if fehlt:
            seite.ohne = "fehlt"
        elif _ist_kaputt(eintrag, wurzel / name):
            seite.ohne = "unlesbar"
    if seite.ohne is None and bild_befund(eintrag, wurzel / name) == "geaendert":
        seite.ohne = "geaendert"
    seite.luecke(8)

    urteil, grund = _urteilswort(eintrag), _angabe(herkunft.get("grund"))
    # «≥» fehlt in WinAnsi und stünde als «?» da (A1607).
    grund = grund.replace(" ≥ Schwelle", ", Schwelle")
    if seite.ohne == "geaendert":
        urteil = "Bild geändert, Urteil gilt nicht"
        grund = ("Die Datei ist nicht mehr dieselbe wie beim Urteil. Liegt die ursprüngliche "
                 "wieder an ihrem Ort, steht hier wieder das Urteil.")
    elif seite.ohne and urteil in (BESTANDEN, DURCHGEFALLEN, NICHT_BEURTEILBAR, *STUFENWORT.values()):
        # Ohne Bild kein Urteil (A1361). «nicht gemessen» und «Entwurf» behaupten keines.
        urteil = "Bild fehlt" if fehlt else "Bild nicht lesbar"
        grund = "Liegt die Datei wieder an ihrem Ort, steht hier das frühere Urteil."
    seite.zeile(_kodiere(f"Urteil: {urteil}"), fett=True, groesse=12, abstand=16)
    for satz in _von_damals(projekt, index, eintrag, wurzel):
        seite.absatz(satz)                       # direkt unter dem Urteil, das er einschränkt
    kurz = None if seite.ohne else kurzer_grund(eintrag)
    haus = herkunft.get("haus_im_bild")
    standpunkt = haus.get("satz") if isinstance(haus, dict) else None
    kamera = satz_augenhoehe(herkunft)
    # Begründung bekommt, was die Seite hergibt, abzüglich der Herkunft (5 Zeilen, mit der Kamera 7),
    # der Marke und der zwei Sätze danach.
    frei = int((seite.platz() - (8 if kamera else 6) * _ZEILE - 30) // _ZEILE) - 2 * bool(kurz) - 3 * bool(standpunkt)
    seite.absatz(f"Begründung: {_ohne_weg(grund)}", hoechstens=max(1, frei))
    if kurz:
        seite.absatz(f"Warum: {_ohne_weg(kurz)}", hoechstens=2)
    if standpunkt:
        seite.absatz(f"Standpunkt: {_ohne_weg(standpunkt)}", hoechstens=3)
    seite.luecke(6)
    seite.zeile(_kodiere("Herkunft"), fett=True)
    seite.absatz(f"Modell: {_angabe(herkunft.get('backbone'))}", hoechstens=1)
    seite.absatz(f"Fassung: Modellfassung {_fassung_des_bildes(projekt, index, eintrag)}", hoechstens=1)
    seite.absatz(f"Seed: {_angabe(herkunft.get('seed'))}", hoechstens=1)
    if kamera:
        seite.absatz(f"Kamera: {kamera}", hoechstens=2)
    seite.rest = _schreibe_vorbehalte(seite, _vorbehalte(projekt, index, eintrag, wurzel))
    seite.luecke(6)
    seite.absatz(f"Marke: {_marke(herkunft)}", fett=True, hoechstens=2)
    return seite


# ---------------------------------------------------------------------------------------------
# Die Datei
# ---------------------------------------------------------------------------------------------

def _info_text(text: str) -> bytes:
    """Ein Text im Info-Wörterbuch als UTF-16BE mit BOM, hexadezimal (jedes Zeichen geht)."""
    return b"<FEFF" + str(text).encode("utf-16-be").hex().upper().encode("ascii") + b">"


def baue(projekt: dict, wurzel) -> bytes:
    """Das PDF als Bytes. Schreibt nichts; Bilder werden relativ zu ``wurzel`` gelesen."""
    from aiimaging import __version__  # noqa: PLC0415

    if not isinstance(projekt, dict):
        raise BerichtError(f"Ein Projekt ist ein Wörterbuch — war {type(projekt).__name__}.")
    wurzel = Path(wurzel)
    bilder_res: dict[str, dict] = {}
    seiten, ohne, folge = [], [], False
    bilder = _bilder(projekt)
    for index, eintrag in enumerate(bilder):
        seite = _bildseite(projekt, index, eintrag, wurzel, bilder_res)
        ohne.append(seite.ohne)
        blaetter = _mit_folgeseiten(seite, f"Bild {index + 1} von {len(bilder)}")
        folge = folge or len(blaetter) > 1
        seiten.extend(blaetter)
    deckblatt = _deckblatt(projekt, ohne)
    if folge:
        deckblatt.absatz("Wo die Hinweise zu einem Bild nicht auf seine Seite passen, stehen sie auf Folgeseiten.")
    seiten.insert(0, deckblatt)

    objekte: list[bytes] = []          # Objekt n steht an Stelle n-1

    def neu(inhalt: bytes = b"") -> int:
        objekte.append(inhalt)
        return len(objekte)

    def strom(kopf: bytes, daten: bytes, *, fertig: bool = False) -> bytes:
        gepackt = daten if fertig else zlib.compress(daten, 6)
        return (b"<< " + kopf + b" /Filter /FlateDecode /Length %d >>\nstream\n" % len(gepackt)
                + gepackt + b"\nendstream")

    katalog = neu()
    seitenbaum = neu()
    f1 = neu(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    f2 = neu(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold "
             b"/Encoding /WinAnsiEncoding >>")
    bild_obj: dict[str, int] = {}
    for res, bild in bilder_res.items():
        kopf = (b"/Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace /%s "
                b"/BitsPerComponent 8" % (bild["breite"], bild["hoehe"],
                                          b"DeviceRGB" if bild["kanaele"] == 3 else b"DeviceGray"))
        if bild["alpha"] is not None:
            maske = neu(strom(b"/Type /XObject /Subtype /Image /Width %d /Height %d "
                              b"/ColorSpace /DeviceGray /BitsPerComponent 8"
                              % (bild["breite"], bild["hoehe"]), bild["alpha"]))
            kopf += b" /SMask %d 0 R" % maske
        if bild["direkt"]:
            kopf += (b" /DecodeParms << /Predictor 15 /Colors %d /BitsPerComponent 8 /Columns %d >>"
                     % (bild["kanaele"], bild["breite"]))
        bild_obj[res] = neu(strom(kopf, bild["daten"], fertig=bild["direkt"]))

    kinder = []
    for seite in seiten:
        inhalt = neu(strom(b"", seite.strom()))
        xobj = (b" /XObject << /%s %d 0 R >>" % (seite.bild.encode("ascii"), bild_obj[seite.bild])
                if seite.bild else b"")
        kinder.append(neu(
            b"<< /Type /Page /Parent %d 0 R /MediaBox [0 0 %d %d] /Contents %d 0 R "
            b"/Resources << /Font << /F1 %d 0 R /F2 %d 0 R >>%s >> >>"
            % (seitenbaum, _BREITE, _HOEHE, inhalt, f1, f2, xobj)))
    objekte[katalog - 1] = b"<< /Type /Catalog /Pages %d 0 R >>" % seitenbaum
    objekte[seitenbaum - 1] = b"<< /Type /Pages /Kids [%s] /Count %d >>" % (
        b" ".join(b"%d 0 R" % k for k in kinder), len(kinder))
    info = neu(b"<< /Title %s /Producer %s >>" % (
        _info_text(f"Prüfbericht · {_angabe(projekt.get('name'))}"),
        _info_text(f"Visbox {__version__}")))

    aus = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    versaetze = []
    for nr, inhalt in enumerate(objekte, 1):
        versaetze.append(len(aus))
        aus += b"%d 0 obj\n" % nr + inhalt + b"\nendobj\n"
    kennung = hashlib.sha256(bytes(aus)).hexdigest()[:32].upper().encode("ascii")
    start = len(aus)
    aus += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objekte) + 1)
    for v in versaetze:
        aus += b"%010d 00000 n \n" % v
    aus += (b"trailer\n<< /Size %d /Root %d 0 R /Info %d 0 R /ID [<%s> <%s>] >>\n"
            b"startxref\n%d\n%%%%EOF\n" % (len(objekte) + 1, katalog, info, kennung, kennung,
                                           start))
    return bytes(aus)


def erzeuge(wurzel, ziel=None) -> Path:
    """Den Bericht einer Mappe schreiben und den Pfad zurückgeben.

    Args:
        wurzel: Der Projektordner (mit ``projekt.json``).
        ziel: Wohin; Vorgabe ``<wurzel>/pruefbericht.pdf``.

    Geschrieben wird erst in eine Nebendatei im selben Ordner und dann in einem Zug ersetzt:
    Bricht der Lauf ab, bleibt ein früherer Bericht ganz stehen.
    """
    from aiimaging import projekt as _projekt  # noqa: PLC0415

    wurzel = Path(wurzel)
    daten = baue(_projekt.oeffne(wurzel)["projekt"], wurzel)
    ziel = Path(ziel) if ziel is not None else wurzel / BERICHTSDATEI
    try:
        griff, zwischen = tempfile.mkstemp(prefix=".pruefbericht-", suffix=".pdf",
                                           dir=ziel.parent)
    except OSError as fehler:
        raise BerichtError(f"Der Bericht lässt sich nicht neben {ziel.name} anlegen: "
                           f"{fehler.strerror or fehler}.") from fehler
    try:
        with os.fdopen(griff, "wb") as datei:
            datei.write(daten)
        os.replace(zwischen, ziel)
    except BaseException:
        try:
            os.unlink(zwischen)
        except OSError:
            pass
        raise
    return ziel


def main(argv=None) -> int:
    """``python -m aiimaging.bericht_pdf <mappe> [ziel]``: schreibt den Bericht, nennt die Datei."""
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or len(argv) > 2 or argv[0] in ("-h", "--help"):
        print("Aufruf: python -m aiimaging.bericht_pdf <mappe> [ziel.pdf]")
        return 0 if argv and argv[0] in ("-h", "--help") else 2
    try:
        ziel = erzeuge(argv[0], argv[1] if len(argv) == 2 else None)
    except Exception as fehler:  # noqa: BLE001 – ein Satz statt einer Spur für den Menschen
        print(f"Kein Bericht: {fehler}", file=sys.stderr)
        return 1
    print(f"Bericht geschrieben: {ziel.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
