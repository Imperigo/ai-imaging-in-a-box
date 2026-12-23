"""A1517 «Langer Name bremst nicht» — ein sehr langer Bildname hält den PDF-Bericht nicht auf.

Der Zeilenumbruch mass ein zu langes Wort für jedes abgeschnittene Zeichen von vorn. Ein Name mit
6000 Zeichen kostete 47 Sekunden, und so lange wartete jeder andere Bericht. Hier wird die Zeit am
fertigen Bericht gemessen und die Ausgabe gegen den alten Umbruch gehalten, Byte für Byte.

Synthetische Mappen (Regel 3), keine neue Abhängigkeit (E8).
"""
from __future__ import annotations

import json
import os
import random
import re
import subprocess
import sys
import threading
import time
import zlib
from pathlib import Path

import pytest

from aiimaging import bericht_pdf, projekt
from test_a1285_bericht_knopf import _Flaeche, _frage, _mappe, _weg, server_modul  # noqa: F401

GEKUERZT = b"\\205 \\(gek\\374rzt, vollst\\344ndig in der Mappe\\)"


# ================================================================================ Handgriffe

def _alte_breite(roh: bytes, groesse: float) -> float:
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


def _alter_umbruch(text, groesse: float, breite: float = bericht_pdf._SATZBREITE) -> list[bytes]:
    """Der Umbruch vor A1517, wörtlich: das Mass für «sieht gleich aus wie vorher»."""
    zeilen: list[bytes] = []
    aktuell = b""
    for wort in bericht_pdf._kodiere(text).split(b" "):
        if not wort:
            continue
        while _alte_breite(wort, groesse) > breite:
            teil = wort
            while len(teil) > 1 and _alte_breite(teil, groesse) > breite:
                teil = teil[:-1]
            if aktuell:
                zeilen.append(aktuell)
                aktuell = b""
            zeilen.append(teil)
            wort = wort[len(teil):]
        probe = aktuell + b" " + wort if aktuell else wort
        if _alte_breite(probe, groesse) <= breite:
            aktuell = probe
        else:
            zeilen.append(aktuell)
            aktuell = wort
    if aktuell or not zeilen:
        zeilen.append(aktuell)
    return zeilen


def _mit_namen(ort: Path, *, name=None, titel=None, bilder: int = 3) -> Path:
    """Das letzte Bild der Mappe trägt den Namen oder den Titel."""
    mappe = _mappe(ort, bilder=bilder)
    datei = mappe / projekt.PROJEKTDATEI
    p = json.loads(datei.read_text("utf-8"))
    if name is not None:
        p["bilder"][-1]["bild"] = name
    if titel is not None:
        p["bilder"][-1]["titel"] = titel
    datei.write_text(json.dumps(p), "utf-8")
    return mappe


def _texte(pdf: bytes) -> list[list[bytes]]:
    """Je Seite die gesetzten Zeilen, wie sie im Inhaltsstrom stehen."""
    seiten = []
    for m in re.finditer(rb"/Length (\d+) >>\nstream\n", pdf):
        strom = pdf[m.end():m.end() + int(m[1])]
        if b"/Subtype /Image" in pdf[pdf.rfind(b" obj\n", 0, m.start()):m.start()]:
            continue
        seiten.append(re.findall(rb"Td \((.*)\) Tj ET", zlib.decompress(strom)))
    return seiten


# ========================================================================= Satz 1: in Sekunden da

@pytest.mark.parametrize(("zeichen", "sekunden"), [(6_000, 3), (60_000, 5)])
@pytest.mark.parametrize("wo", ["name", "titel"])
def test_der_bericht_ist_in_sekunden_da(tmp_path, zeichen, sekunden, wo):
    """In einem eigenen Prozess: Der alte Umbruch liesse sich sonst nicht abbrechen."""
    mappe = _mit_namen(tmp_path, **{wo: "Haus" * (zeichen // 4)})
    lauf = subprocess.run([sys.executable, "-m", "aiimaging.bericht_pdf", str(mappe)],
                          capture_output=True, text=True, timeout=sekunden,
                          env={**os.environ, "PYTHONPATH": str(Path(bericht_pdf.__file__).parents[1])})
    assert lauf.returncode == 0, lauf.stderr
    assert len(_texte((mappe / bericht_pdf.BERICHTSDATEI).read_bytes())) == 4


def test_der_aufwand_waechst_mit_der_laenge_und_nicht_mit_ihrem_quadrat(monkeypatch):
    """Gezählt statt gestoppt: So hängt die Probe nicht an der Maschine."""
    gemessen = 0

    class Zaehler(tuple):
        def __getitem__(self, i):
            nonlocal gemessen
            gemessen += 1
            return tuple.__getitem__(self, i)
    monkeypatch.setattr(bericht_pdf, "_GEVIERT", Zaehler(bericht_pdf._GEVIERT))
    for text in ("W" * 30_000, "ein Wort und noch eines " * 1_250, "x" * 29_000 + " y" * 500):
        gemessen = 0
        assert b"".join(bericht_pdf._umbrechen(text, 9)).replace(b" ", b"").decode() == text.replace(" ", "")
        assert gemessen <= 3 * len(text) + 100


# ============================================================ Satz 2: gekürzt, die Nummer steht da

@pytest.mark.parametrize("zeichen", [300, 6_000, 60_000])
def test_gekuerzt_mit_punkten_und_die_bildnummer_ganz(tmp_path, zeichen):
    name = "W" * zeichen + ".png"
    mappe = _mit_namen(tmp_path, name=name)
    p = json.loads((mappe / projekt.PROJEKTDATEI).read_text("utf-8"))
    p["bilder"][-1]["titel"] = None
    seiten = _texte(bericht_pdf.baue(p, mappe))
    assert len(seiten) == 4
    letzte = seiten[-1]
    assert letzte[0] == b"Bild 3 von 3 \\267"
    assert letzte[1].startswith(b"WWWW") and letzte[1].endswith(GEKUERZT)
    assert letzte[2] == b"Datei:" and letzte[3].startswith(b"WWWW") and letzte[3].endswith(GEKUERZT)
    assert any(z.startswith(b"Urteil: ") for z in letzte) and letzte[-1].startswith(b"Marke: ")
    assert [s[0].split(b" \\267")[0] for s in seiten[1:]] == [b"Bild %d von 3" % n for n in (1, 2, 3)]


# ================================================================ Satz 3: sonst genau wie vorher

def test_der_umbruch_ist_zeile_fuer_zeile_der_alte():
    zufall = random.Random(1517)
    zeichen = "aeiouMWlit.,-/ 0123ÄÖÜéß«»·–€日   "
    for i in range(160):
        text = "".join(zufall.choices(zeichen, k=zufall.choice((0, 1, 5, 60, 200, 600))))
        if i % 3 == 0:
            text = text.replace(" ", "")
        for groesse in (9, 10.0, 13, 14):
            assert bericht_pdf._umbrechen(text, groesse) == _alter_umbruch(text, groesse), ascii(text)


def test_genau_auf_der_grenze_bricht_nichts_anders():
    """Die Breite wird aus dem Text selbst genommen: Hier entscheidet die letzte Stelle."""
    zufall = random.Random(15)
    for _ in range(300):
        text = "".join(zufall.choices("abcMWil 01-Ä", k=40)).strip() or "a"
        breite = _alte_breite(bericht_pdf._kodiere(text[:zufall.randint(1, len(text))]), 10.0)
        assert bericht_pdf._umbrechen(text, 10.0, breite) == _alter_umbruch(text, 10.0, breite), text


@pytest.mark.parametrize("name", [None, "Ansicht Süd, Abend.png", "ordner/unter/haus-" + "a" * 90 + ".png",
                                  "Wettbewerb " * 12 + ".png", "y" * 400 + ".png"])
def test_der_bericht_ist_byte_gleich_mit_dem_alten(tmp_path, monkeypatch, name):
    mappe = _mit_namen(tmp_path, name=name)
    p = projekt.oeffne(mappe)["projekt"]
    p["name"] = "Wohnhaus am Hang mit einem langen Namen " * 4
    p["bilder"][0].setdefault("herkunft", {})["grund"] = "Kanten decken sich zu 94 Prozent. " * 40
    neu = bericht_pdf.baue(p, mappe)
    monkeypatch.setattr(bericht_pdf, "_umbrechen", _alter_umbruch)
    monkeypatch.setattr(bericht_pdf, "_breite", _alte_breite)
    assert neu == bericht_pdf.baue(p, mappe)


# ================================================================ Satz 4: die Seite antwortet weiter

def test_die_seite_antwortet_waehrend_des_berichts(server_modul, tmp_path):  # noqa: F811
    lang = _mit_namen(tmp_path / "a", name="Haus" * 15_000)
    kurz = _mappe(tmp_path / "b", "Kurz")
    p = json.loads((lang / projekt.PROJEKTDATEI).read_text("utf-8"))
    p["bilder"] = p["bilder"][-1:] * 40                   # der Bericht läuft lange genug
    (lang / projekt.PROJEKTDATEI).write_text(json.dumps(p), "utf-8")
    fertig: list = []
    with _Flaeche(server_modul, kurz) as adresse:
        def hole():
            fertig.append(_frage(adresse, _weg(lang))[0])
        faden = threading.Thread(target=hole)
        faden.start()
        zeiten = []
        while faden.is_alive() and len(zeiten) < 200:
            beginn = time.monotonic()
            assert _frage(adresse, "/api/warteschlange")[0] == 200
            zeiten.append(time.monotonic() - beginn)
        beginn = time.monotonic()
        assert _frage(adresse, _weg(kurz))[0] == 200      # der nächste Bericht kommt bald dran
        assert time.monotonic() - beginn < 15
        faden.join(20)
    assert fertig == [200]
    assert len(zeiten) >= 3 and max(zeiten) < 2, zeiten
