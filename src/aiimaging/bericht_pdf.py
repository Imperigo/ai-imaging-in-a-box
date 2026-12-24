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
import os
import re
import struct
import sys
import tempfile
import time
import zlib
from pathlib import Path

from . import geometrie_qa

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


def _breite(roh: bytes, groesse: float) -> float:
    """Obere Schätzung der Breite in Punkt, Helvetica und Helvetica-Bold.

    Klassen statt Tabelle: Die echten Breiten sind höchstens so gross wie hier angenommen
    (Grossbuchstaben bis 0,78 Geviert, «M» und «W» bis 0,95, Kleinbuchstaben ohne «m» und «w»
    bis 0,61, Ziffern 0,56, schmale Zeichen 0,33, Leerzeichen 0,28).
    """
    summe = 0.0
    for b in roh:
        z = chr(b)
        if z == " ":
            summe += 0.28
        elif z in "MWmw@%":
            summe += 0.95
        elif z in "il.,:;'!|()[]jtf/-":
            summe += 0.40
        elif "0" <= z <= "9":
            summe += 0.56
        elif "a" <= z <= "z":
            summe += 0.61
        elif "A" <= z <= "Z" or b >= 0xC0:
            summe += 0.78
        else:
            summe += 1.0
    return summe * groesse


def _umbrechen(text, groesse: float, breite: float = _SATZBREITE) -> list[bytes]:
    """Ein Absatz in Zeilen, die in ``breite`` passen. Ein Wort, das allein zu lang ist, wird
    hart geteilt, statt über den Rand zu laufen."""
    zeilen: list[bytes] = []
    aktuell = b""
    for wort in _kodiere(text).split(b" "):
        if not wort:
            continue
        while _breite(wort, groesse) > breite:
            teil = wort
            while len(teil) > 1 and _breite(teil, groesse) > breite:
                teil = teil[:-1]
            if aktuell:
                zeilen.append(aktuell)
                aktuell = b""
            zeilen.append(teil)
            wort = wort[len(teil):]
        probe = aktuell + b" " + wort if aktuell else wort
        if _breite(probe, groesse) <= breite:
            aktuell = probe
        else:
            zeilen.append(aktuell)
            aktuell = wort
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


def bild_mangel(pfad) -> str | None:
    """Warum diese Datei kein heiles Bild ist, oder ``None`` (A1374).

    Erkannt wird am Inhalt, nicht an der Endung. PNG: Kopf, Bilddaten, Schlussblock und die
    Prüfsumme jedes tragenden Blocks; das fängt leere, abgeschnittene und beschädigte Dateien.
    JPEG und WebP: Anfang und Ende. Entpackt wird nicht, damit eine Mappe mit vielen Bildern
    schnell aufgeht. Aus demselben Grund gilt ein Ergebnis, solange sich die Datei nicht ändert.
    """
    try:
        s = os.stat(pfad)
        stand = (s.st_size, s.st_mtime_ns, s.st_ctime_ns, s.st_ino)
        alt = _GEPRUEFT.get(str(pfad))
        if alt is not None and alt[0] == stand:
            return alt[1]
        mangel = _inhalt_mangel(Path(pfad).read_bytes())
    except OSError:
        return "die Datei lässt sich nicht lesen"
    # EINE EBEN GESCHRIEBENE Datei wird nicht gemerkt: Sie kann sich im selben Takt der Uhr
    # noch einmal ändern, und Grösse und Zeit sähen gleich aus.
    if abs(time.time_ns() - max(s.st_mtime_ns, s.st_ctime_ns)) > 2_000_000_000:
        if len(_GEPRUEFT) >= 5000:
            _GEPRUEFT.clear()
        _GEPRUEFT[str(pfad)] = (stand, mangel)
    return mangel


def _inhalt_mangel(daten: bytes, *, entpacken: bool = False) -> str | None:
    from aiimaging import bildlesen  # noqa: PLC0415

    kaputt = "die Datei ist abgeschnitten oder beschädigt"
    if not daten:
        return "die Datei ist leer"
    if daten[:2] == b"\xff\xd8":                       # JPEG: nach den Bilddaten das Ende
        return None if daten.rfind(b"\xff\xd9") > daten.rfind(b"\xff\xda") > 0 else kaputt
    if daten[:4] == b"RIFF" and daten[8:12] == b"WEBP":
        return None if len(daten) >= 8 + int.from_bytes(daten[4:8], "little") else kaputt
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


def _ist_kaputt(pfad: Path) -> bool:
    """Ob ein Bild, das der Bericht nicht setzen konnte, wirklich kaputt ist. Ein heiles, das er
    bloss nicht setzen kann (Palette, JPEG), behält sein Urteil."""
    try:
        return _inhalt_mangel(pfad.read_bytes(), entpacken=True) is not None
    except OSError:
        return True


def _bild_fehlt(wurzel: Path, name) -> str | None:
    """Warum es zu diesem Eintrag keine Bilddatei in der Mappe gibt, oder ``None``."""
    if not isinstance(name, str) or not name.strip():
        return "der Eintrag nennt keine Bilddatei"
    weg = Path(name)
    try:
        if (weg.is_absolute() or ".." in weg.parts
                or not (wurzel / weg).resolve().is_relative_to(wurzel.resolve())):
            return "die Bilddatei liegt nicht in der Mappe"
        return None if (wurzel / weg).is_file() else "die Datei fehlt in der Mappe"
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
        haus = geometrie_qa.zwei_angaben(eintrag)[geometrie_qa.FELD_GEOMETRIE]
        return haus["wort"] if haus and not haus["frueher"] else "nicht gemessen"
    # `is` und nicht `==`: eine 1 ist kein Urteil (projekt.vermerke_bild, Befund 21.09.2026).
    return "unklar (der Eintrag trägt kein gültiges Urteil)"


#: Die Wörter der Seite (``urteilswort`` in ``seite.html``): dasselbe Bild, dasselbe Urteil (A1593).
BESTANDEN = "Grobprüfung bestanden"
DURCHGEFALLEN = "durchgefallen"
NICHT_BEURTEILBAR = "nicht beurteilbar"
SATZ_GROB = "Die Prüfung ist grob. Vergleiche das Bild selbst mit deinem Modell."


def _urteilswort(eintrag: dict) -> str:
    """Das Urteil, wie es im Bericht steht. :func:`_urteil` behält seine Wörter, denn die
    Vorführkette zählt mit ihnen."""
    haus = geometrie_qa.zwei_angaben(eintrag)[geometrie_qa.FELD_GEOMETRIE]
    if haus and not haus["frueher"]:
        return haus["wort"]
    wort = _urteil(eintrag)
    if wort == "nicht gemessen":
        # Gemessen, aber ohne Urteil: dasselbe Zeichen, an dem die Seite es erkennt.
        herkunft = eintrag.get("herkunft")
        messung = herkunft.get("messung") if isinstance(herkunft, dict) else None
        if isinstance(messung, dict) and messung.get("gesamtwert_anwendbar") is False:
            return NICHT_BEURTEILBAR
    return {"bestanden": BESTANDEN, "nicht bestanden": DURCHGEFALLEN}.get(wort, wort)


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


def seitenzahl(projekt: dict) -> int:
    """Wie viele Seiten der Bericht hat: Deckblatt plus eine Seite je Bild."""
    return SEITEN_VOR_DEN_BILDERN + len(_bilder(projekt))


def _bilder(projekt: dict) -> list:
    bilder = projekt.get("bilder") if isinstance(projekt, dict) else None
    return list(bilder) if isinstance(bilder, list) else []


def _deckblatt(projekt: dict, ohne: list) -> _Seite:
    """``ohne`` sagt je Bild, was :func:`_bildseite` fand: ``"fehlt"``, ``"unlesbar"``, ``None``."""
    from aiimaging import __version__  # noqa: PLC0415

    bilder = _bilder(projekt)
    zahl = {BESTANDEN: 0, DURCHGEFALLEN: 0}
    fehlen, unlesbar = ohne.count("fehlt"), ohne.count("unlesbar")
    offen = vorschau = 0
    for eintrag, mangel in zip(bilder, ohne):
        # OHNE BILD KEIN URTEIL (A1361, A1374): Es zählt in keiner der beiden Zahlen.
        if mangel:
            continue
        wort = _urteilswort(eintrag) if isinstance(eintrag, dict) else ""
        wort = BESTANDEN if wort == geometrie_qa.STAND_BESTANDEN else wort
        if wort in zahl:
            zahl[wort] += 1
        offen += wort == geometrie_qa.WORT_OFFEN
        vorschau += wort.startswith("Vorschau")
    rest = len(bilder) - zahl[BESTANDEN] - zahl[DURCHGEFALLEN] - fehlen - unlesbar - offen - vorschau
    seite = _Seite()
    seite.zeile(_kodiere("Prüfbericht"), fett=True, groesse=20, abstand=22)
    seite.luecke(10)
    seite.absatz(f"Projekt: {_angabe(projekt.get('name'))}", fett=True, groesse=13, abstand=18)
    seite.luecke(8)
    seite.absatz(f"{len(bilder)} {'Bild' if len(bilder) == 1 else 'Bilder'}. "
                 f"Grobprüfung: {zahl[BESTANDEN]} bestanden, {zahl[DURCHGEFALLEN]} durchgefallen, "
                 f"{rest} ohne Urteil"
                 + (f", {offen} offen (bitte ansehen)" if offen else "")
                 + (f", {vorschau} Vorschau" if vorschau else "")
                 + (f", {fehlen} ohne Bilddatei (Bild fehlt)" if fehlen else "")
                 + (f", {unlesbar} mit unlesbarer Bilddatei (Bild nicht lesbar)" if unlesbar else "")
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
    seite.absatz(f"Bild {index + 1} von {gesamt} · {titel or _bildname(name)}", fett=True,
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
        elif _ist_kaputt(wurzel / name):
            seite.ohne = "unlesbar"
    seite.luecke(8)

    urteil, grund = _urteilswort(eintrag), _angabe(herkunft.get("grund"))
    if seite.ohne and urteil in (BESTANDEN, DURCHGEFALLEN, NICHT_BEURTEILBAR):
        # Ohne Bild kein Urteil (A1361). «nicht gemessen» und «Entwurf» behaupten keines.
        urteil = "Bild fehlt" if fehlt else "Bild nicht lesbar"
        grund = "Liegt die Datei wieder an ihrem Ort, steht hier das frühere Urteil."
    # ZWEI ANGABEN, NIE EINE SUMME (A1806). Ein älteres Bild behält sein Urteil, mit Datum und Verfahren von damals.
    angaben = geometrie_qa.zwei_angaben(eintrag)
    haus = None if seite.ohne else angaben[geometrie_qa.FELD_GEOMETRIE]
    neu = haus is not None and not haus["frueher"]
    if neu:
        grund = "; ".join(haus["funde"]) or haus["satz"]
    seite.zeile(_kodiere(f"{'Geometrie' if neu else 'Urteil'}: {urteil}"), fett=True, groesse=12, abstand=16)
    # Begründung bekommt, was die Seite hergibt, abzüglich der Herkunft (5 Zeilen) und Marke.
    # Dazu die Bildqualität und das Verfahren, je bis zu zwei Zeilen, und der Vorbehalt.
    frei = int((seite.platz() - (6 + 2 + (2 if haus else 0) + (2 if neu else 0)) * _ZEILE - 30) // _ZEILE)
    seite.absatz(f"Begründung: {grund}", hoechstens=max(1, frei))
    if neu and haus["vorbehalt"]:
        seite.absatz(haus["vorbehalt"], hoechstens=2)
    if haus:
        seite.absatz(f"{'Damaliges Urteil' if haus['frueher'] else 'Geprüft'}: {geometrie_qa.tag(haus['datum'])}, "
                     f"Verfahren: {haus['verfahren']}", hoechstens=2)
    seite.absatz(f"Bildqualität: {angaben[geometrie_qa.FELD_BILDQUALITAET]['wort']}", fett=True, hoechstens=2)
    seite.luecke(6)
    seite.zeile(_kodiere("Herkunft"), fett=True)
    seite.absatz(f"Modell: {_angabe(herkunft.get('backbone'))}", hoechstens=1)
    seite.absatz(f"Fassung: {_fassung(projekt, index, herkunft)}", hoechstens=1)
    seite.absatz(f"Seed: {_angabe(herkunft.get('seed'))}", hoechstens=1)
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
    seiten = []
    for index, eintrag in enumerate(_bilder(projekt)):
        seiten.append(_bildseite(projekt, index, eintrag, wurzel, bilder_res))
    seiten.insert(0, _deckblatt(projekt, [s.ohne for s in seiten]))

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
