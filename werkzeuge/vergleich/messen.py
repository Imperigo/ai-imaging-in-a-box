"""Die Messwerte eines fertigen Bildes: Geometrie und Bildqualität getrennt, nie verrechnet.

Die Geometrie misst das Produkt selbst, mit seinen Schwellen; hier steht keine eigene. Die
Bildqualität sind reine Zahlen über das Bild (kein Urteil), getrennt nach Haus und Umgebung.
"""
from __future__ import annotations

import inspect
from pathlib import Path

from aiimaging import abholer, bildlesen, geometrie_qa, tiefenschaetzer, varianten

try:                                                       # A1805, sobald eingespielt
    from aiimaging import bauteilsuche
except ImportError:
    bauteilsuche = None

BEFUNDE = ("gefunden", "fehlt", "veraendert", "nicht_messbar")
QUELLE_SUCHE = "Bauteilsuche"


def messe_tiefe(bild_png, grund: dict, karten: dict, tiefenmodell) -> dict:
    """Die Form des Hauses. Nur das braucht ein Modell und damit die Karte."""
    maske = karten.get("maske")
    qa = tiefenschaetzer.qa_gegen_soll(
        str(bild_png), karten["soll"], modell=tiefenmodell, breite=grund["breite"],
        hoehe=grund["hoehe"], schwelle=geometrie_qa.SCHWELLE_GEOMETRIE, maske=maske,
        **{k: karten[k] for k in ("ausblenden", "trennhilfe") if k in karten})
    if qa.get("status") != "ok":
        raise RuntimeError(f"Geometrie nicht messbar: {qa.get('error') or qa.get('status')}")
    return {"tiefe": qa, "zwei_tore": abholer._zwei_tore_dieser_kamera(qa)}


def pruefe_bild(bild_png, grund: dict, karten: dict) -> dict:
    """Alles, was sich ohne Karte messen und jederzeit am fertigen Bild wiederholen lässt."""
    bericht, maske = grund["bericht"], karten.get("maske")
    return {
        "geometrie": {
            "kanten": abholer.deckung_der_kamera(str(bild_png), bericht["beauty_png"], maske, bericht),
            "fenster": abholer.fenster_der_kamera(str(bild_png), bericht, maske),
            "bauteile": bauteile(bild_png, bericht, maske),
        },
        "bildqualitaet": bildwerte(bild_png, maske),
    }


def bauteile(bild_png, bericht: dict, maske) -> dict:
    """Je Bauteil gefunden, fehlt, verändert oder nicht messbar, dazu Erfundenes (A1805).

    Vertrag mit ``aiimaging.bauteilsuche.suche(bild_png, bericht, maske=…)``: ``{gemessen, grund,
    bauteile: [{kennung, art, befund, grund}], erfunden: [{art, ort}]}``.
    """
    if bauteilsuche is None or not hasattr(bauteilsuche, "suche"):
        return {"gemessen": False, "quelle": QUELLE_SUCHE, "bauteile": [], "erfunden": [],
                "grund": "Diese Fassung hat keine Bauteilsuche (A1805)."}
    aus = dict(bauteilsuche.suche(str(bild_png), bericht, maske=maske), quelle=QUELLE_SUCHE)
    fremd = {b.get("befund") for b in aus["bauteile"]} - set(BEFUNDE)
    if fremd:
        raise ValueError(f"Bauteilsuche meldet unbekannte Befunde: {sorted(map(str, fremd))}")
    return aus


def bildwerte(bild_png, maske=None) -> dict:
    """Schärfe, Kontrast, Farbigkeit und ausgefressene oder abgesoffene Flächen."""
    farben, breite, hoehe = bildlesen.lies_png_farben(str(bild_png))
    hell = [(2126 * r + 7152 * g + 722 * b) / 10000 for r, g, b in farben]
    if maske is not None and len(maske) != len(hell):
        maske = None
    summen = {name: [0, 0.0, 0.0, 0.0, 0.0, 0, 0] for name in ("haus", "umgebung")}
    for y in range(1, hoehe - 1):
        for i in range(y * breite + 1, (y + 1) * breite - 1):
            s = summen["haus" if maske is not None and maske[i] else "umgebung"]
            h = hell[i]
            s[0] += 1
            s[1] += h
            s[2] += h * h
            s[3] += abs(4 * h - hell[i - 1] - hell[i + 1] - hell[i - breite] - hell[i + breite])
            s[4] += max(farben[i]) - min(farben[i])
            s[5] += h >= 250
            s[6] += h <= 5
    aus = {}
    for name, (n, s1, s2, kante, bunt, zu_hell, zu_dunkel) in summen.items():
        aus[name] = None if not n else {
            "schaerfe": round(kante / n, 2), "helligkeit": round(s1 / n, 1),
            "kontrast": round(max(0.0, s2 / n - (s1 / n) ** 2) ** 0.5, 1),
            "farbigkeit": round(bunt / n, 1), "ausgefressen": round(zu_hell / n, 4),
            "abgesoffen": round(zu_dunkel / n, 4)}
    if maske is None:
        aus = {"ganz": aus["umgebung"]}
    return aus


#: Module des Produkts, die nur fertige Bilder prüfen. Sie ändern kein Bild und keine Tiefenmessung.
NUR_PRUEFUNG = ("bauteilsuche.py", "fenster_bauteile.py")


def quelltexte(teil: str) -> list[str]:
    """Die Dateien, von denen ein Messwert abhängt: ``tiefe`` oder ``pruefung``."""
    module = [inspect.getmodule(messe_tiefe), abholer, bildlesen, geometrie_qa]
    if teil == "tiefe":
        return [inspect.getsourcefile(m) for m in [*module, tiefenschaetzer]]
    ort = Path(inspect.getsourcefile(abholer)).parent
    return [*(inspect.getsourcefile(m) for m in [*module, varianten]),
            *(str(p) for n in NUR_PRUEFUNG if (p := ort / n).is_file())]
