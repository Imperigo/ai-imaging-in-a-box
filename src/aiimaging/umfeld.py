"""Umfeld — freie 3D-Modelle (Bäume, Büsche, Autos), Wiese und Strasse um das Haus.

**Anlass:** Owner-Wunsch vom 24.10.2026: *«Ein neuer Knoten, mit dem Claude und Visbox selbst gute,
hochwertige, freie 3D-Assets aus verlässlichen Online-Datenbanken holen und die Szene des
Grundmodells direkt und sauber mit Autos, Strassen, Bäumen, Büschen und grünen Landschaften
auffrischen.»* Entscheid 97a sagt, wozu: möglichst viel modelliert und der KI als Grundlage
geliefert — die KI ergänzt.

Was hier steht — alles ohne Blender und ohne Netz prüfbar (Regel 2, Regel 4):

* :data:`ASSETS` und :data:`QUELLEN` — der kuratierte Katalog. Jede Quelle und jedes Asset trägt
  Lizenz und Adresse. **Nur CC0** (:func:`pruefe_lizenz`): Was nicht CC0 ist, weist der Code ab,
  bevor ein Byte geladen wird.
* :func:`freigeschaltet` — der Schalter :data:`SCHALTER_ENV`. **Owner-Entscheid 147 (24.10.2026):** CC0
  gilt auch für 3D-Modelle, unter denselben Bedingungen wie Texturen (am Heim-PC geladen, nie
  ausgeliefert, jede Quelle im NOTICE) — Modelle nur aus Poly Haven, Kenney und Quaternius, kein
  CC-BY, kein Sketchfab. Das Laden ist darum **an** (Vorgabe); ``AIIMAGING_UMFELD_MODELLE=0`` schaltet es
  aus. Texturen dürfen nach Entscheid 107 zudem von ambientCG kommen.
* :func:`hole_asset` — Laden mit Prüfsumme in den Zwischenspeicher am Heim-PC
  (:data:`ORDNER_ENV`, nie ins Repo, Regel 3). Was dort liegt, geht ohne Netz; was fehlt, ergibt
  einen Satz, nie einen Absturz.
* :func:`plane` — der **Platzierungsplan**: rein rechnend, mit Startwert wiederholbar. Nie im
  Haus und nie näher als :data:`ABSTAND_HAUS_M`; nie im **Sichtkegel** einer Kamera auf das Haus
  (das Haus bleibt ganz sichtbar — hier wird die Deckung am Haus gemessen); Bäume und Büsche auf
  dem Gelände in seiner Höhe, Autos auf der Strasse, die Strasse als Streifen auf der Seite der
  ersten Kamera (oder auf einer Strasse, die das Modell schon hat).
* :func:`plane_fuer_glb` — dasselbe aus einer glb: Gelände, Bauwerk und Kameras aus den Lesern,
  die es schon gibt (``glbbox``, ``kosmo_szene.gelaende_in_glb``, ``kameras.kamerasatz``).

**Umfeld, nicht Bauwerk:** Was hier gestellt wird, zählt in der Bauwerksmaske, in der Deckung, im
Umriss und im Kontrast als Umfeld. Der Blender-Runner gibt den Materialien darum Namen, die die
eine Regel dafür erkennt (:func:`aiimaging.maske.ist_umfeld`: Klassenanfang
``IfcGeographicElement``/``IfcCivilElement``) — :func:`material_name` steht hier, damit der
Runner sie nicht selbst erfindet.
"""
from __future__ import annotations

import bisect
import hashlib
import json
import math
import os
import random
import re
import struct
import time
import zipfile
from pathlib import Path

__all__ = [
    "SCHALTER_ENV", "ORDNER_ENV", "KATEGORIEN", "KATEGORIE_LABEL", "DICHTEN", "DICHTE_VORGABE",
    "LIZENZ_CC0", "QUELLEN", "ASSETS", "PAKETE", "ABSTAND_HAUS_M", "SICHT_RAND_M",
    "UmfeldFehler", "LizenzFehler", "GesperrtFehler", "NetzFehler",
    "freigeschaltet", "ordner", "pruefe_lizenz", "asset", "assets_der_kategorie",
    "vorgaben_der_kategorie", "lies_wunsch", "hole_asset", "im_speicher", "hole_plan",
    "plane", "plane_fuer_glb", "lies_glb_umfeld", "material_name", "klasse_der_kategorie",
    "glb_bezuege", "fehlende_bezuege", "grundriss_cluster", "kamera_rahmen", "im_rahmen",
    "SATZ_GESPERRT", "satz_gesperrt", "katalog_fuer_anzeige", "PLAN_SCHEMA", "DATEI_SCHEMA",
]

#: Der Schalter. Seit Entscheid 147 (24.10.2026) ist das Laden an; ``"0"`` (oder ``aus``/``false``)
#: schaltet es am Heim-PC aus — dann geht nur, was schon im Zwischenspeicher liegt.
SCHALTER_ENV = "AIIMAGING_UMFELD_MODELLE"
#: Der Zwischenspeicher der geladenen Modelle und Texturen — nur am Heim-PC, nie im Repo.
ORDNER_ENV = "AIIMAGING_UMFELD_ORDNER"

KATEGORIEN = ("baeume", "buesche", "wiese", "strasse", "autos")
KATEGORIE_LABEL = {"baeume": "Bäume", "buesche": "Büsche", "wiese": "Wiese",
                   "strasse": "Strasse", "autos": "Autos"}
DICHTEN = ("wenig", "mittel", "viel")
DICHTE_VORGABE = "mittel"
#: Höchstzahl je Kategorie, die eine Bestellung ausdrücklich nennen darf (``anzahl``).
ANZAHL_HOECHSTENS = 30

LIZENZ_CC0 = "CC0-1.0"

#: Die Quellen. Jede ist CC0 als Ganzes — und jedes Asset trägt die Lizenz trotzdem selbst, weil
#: die Prüfung je Asset geschieht (:func:`pruefe_lizenz`).
QUELLEN = {
    "polyhaven": {"name": "Poly Haven", "adresse": "https://polyhaven.com",
                  "api": "https://api.polyhaven.com", "lizenz": LIZENZ_CC0,
                  "lizenz_adresse": "https://polyhaven.com/license"},
    "kenney": {"name": "Kenney", "adresse": "https://kenney.nl", "lizenz": LIZENZ_CC0,
               "lizenz_adresse": "https://creativecommons.org/publicdomain/zero/1.0/"},
    "ambientcg": {"name": "ambientCG", "adresse": "https://ambientcg.com", "lizenz": LIZENZ_CC0,
                  "lizenz_adresse": "https://docs.ambientcg.com/license/"},
    # Entscheid 147: zugelassen, noch kein Asset im Katalog (Downloads nicht stabil adressierbar).
    "quaternius": {"name": "Quaternius", "adresse": "https://quaternius.com", "lizenz": LIZENZ_CC0,
                   "lizenz_adresse": "https://quaternius.com"},
}

#: Entscheid 147 (24.10.2026): woher ein 3D-MODELL kommen darf — genau diese drei, kein CC-BY, kein
#: Sketchfab. Texturen (Wiese, Asphalt) nach Entscheid 107 aus Poly Haven oder ambientCG.
QUELLEN_MODELLE = ("polyhaven", "kenney", "quaternius")
QUELLEN_TEXTUREN = ("polyhaven", "ambientcg")

#: Gepackte Downloads (Zip) mit fester Adresse und Prüfsumme — geprüft am 24.10.2026 aus dem
#: Container. Ändert die Quelle die Datei, stimmt die Prüfsumme nicht mehr, und das Laden weist
#: ab (mit Satz), statt eine ungeprüfte Datei zu nehmen.
PAKETE = {
    "kenney-car-kit": {
        "quelle": "kenney",
        "url": "https://kenney.nl/media/pages/assets/car-kit/1a312ec241-1775131960/kenney_car-kit.zip",
        "sha256": "fac7dacac5c7874348cf19729af3ef205f3d366493edaf0a827d93f4fdf3d0c4",
        "bytes": 4814237, "lizenz_datei": "License.txt",
        "seite": "https://kenney.nl/assets/car-kit"},
    "ambientcg-grass004": {
        "quelle": "ambientcg",
        "url": "https://ambientcg.com/get?file=Grass004_1K-JPG.zip",
        "sha256": "4b63495f459db8481f4d5144e4e9069345c81cf898cc71f2216f5dd3bb344469",
        "bytes": 11003149, "lizenz_datei": None,
        "seite": "https://ambientcg.com/view?id=Grass004"},
}

#: Der Katalog — kuratiert, nicht gesucht. ``vorgabe``: nimmt der Plan, wenn nichts anderes
#: gewählt ist (die schweren Bäume nicht — 215 MB für einen Baum lohnen eine Vorschau nicht).
#: ``bytes``: Grösse des Downloads (1k), gemessen am 24.10.2026. Die langen Achsen der Autos
#: liegen in Blender längs y (Kenney und Poly Haven gleich, gemessen).
#:
#: ``masse``: ``hoehe_m`` (Vegetation, von–bis) oder ``laenge_m`` (Autos); ``radius_m`` ist der
#: Platz, den ein Stück am Boden braucht (Krone, halbe Wagenlänge).
#:
#: ``ein_stueck``: Die Datei ist EIN Stück aus mehreren Wurzeln (Kenney: Karosserie und vier Räder
#: nebeneinander an der Wurzel). Ohne den Vermerk liest der Runner jede Wurzel als eigene Variante
#: (so legt Poly Haven Varianten ab) — und stellte ein Rad, auf 4,8 m vergrössert, als Auto
#: (Ergebnis auf-20261024-358: «schwarzer, runder Körper ohne Farbe»).
ASSETS = (
    {"id": "tree_small_02", "kategorie": "baeume", "quelle": "polyhaven", "art": "modell",
     "label": "Laubbaum", "lizenz": LIZENZ_CC0, "seite": "https://polyhaven.com/a/tree_small_02",
     "bytes": 100974143, "hoehe_m": (6.5, 9.0), "radius_m": 2.6, "vorgabe": True},
    {"id": "island_tree_02", "kategorie": "baeume", "quelle": "polyhaven", "art": "modell",
     "label": "Laubbaum, licht", "lizenz": LIZENZ_CC0,
     "seite": "https://polyhaven.com/a/island_tree_02",
     "bytes": 46172406, "hoehe_m": (5.5, 8.0), "radius_m": 2.4, "vorgabe": True},
    {"id": "jacaranda_tree", "kategorie": "baeume", "quelle": "polyhaven", "art": "modell",
     "label": "Grosser Laubbaum", "lizenz": LIZENZ_CC0,
     "seite": "https://polyhaven.com/a/jacaranda_tree",
     "bytes": 214609299, "hoehe_m": (9.0, 12.0), "radius_m": 4.0, "vorgabe": False},
    {"id": "searsia_lucida", "kategorie": "buesche", "quelle": "polyhaven", "art": "modell",
     "label": "Busch", "lizenz": LIZENZ_CC0, "seite": "https://polyhaven.com/a/searsia_lucida",
     "bytes": 19816833, "hoehe_m": (1.2, 2.0), "radius_m": 0.9, "vorgabe": True},
    {"id": "shrub_02", "kategorie": "buesche", "quelle": "polyhaven", "art": "modell",
     "label": "Strauch", "lizenz": LIZENZ_CC0, "seite": "https://polyhaven.com/a/shrub_02",
     "bytes": 1966425, "hoehe_m": (0.8, 1.4), "radius_m": 0.7, "vorgabe": True},
    {"id": "kenney-sedan", "kategorie": "autos", "quelle": "kenney", "art": "modell",
     "label": "Limousine", "lizenz": LIZENZ_CC0, "seite": PAKETE["kenney-car-kit"]["seite"],
     "paket": "kenney-car-kit", "datei": "Models/GLB format/sedan.glb", "ein_stueck": True,
     "bytes": PAKETE["kenney-car-kit"]["bytes"], "laenge_m": (4.5, 4.8), "radius_m": 2.4,
     "vorgabe": True},
    {"id": "kenney-suv", "kategorie": "autos", "quelle": "kenney", "art": "modell",
     "label": "Geländewagen", "lizenz": LIZENZ_CC0, "seite": PAKETE["kenney-car-kit"]["seite"],
     "paket": "kenney-car-kit", "datei": "Models/GLB format/suv.glb", "ein_stueck": True,
     "bytes": PAKETE["kenney-car-kit"]["bytes"], "laenge_m": (4.6, 4.9), "radius_m": 2.5,
     "vorgabe": True},
    {"id": "kenney-van", "kategorie": "autos", "quelle": "kenney", "art": "modell",
     "label": "Lieferwagen", "lizenz": LIZENZ_CC0, "seite": PAKETE["kenney-car-kit"]["seite"],
     "paket": "kenney-car-kit", "datei": "Models/GLB format/van.glb", "ein_stueck": True,
     "bytes": PAKETE["kenney-car-kit"]["bytes"], "laenge_m": (5.0, 5.3), "radius_m": 2.7,
     "vorgabe": False},
    {"id": "covered_car", "kategorie": "autos", "quelle": "polyhaven", "art": "modell",
     "label": "Abgedecktes Auto", "lizenz": LIZENZ_CC0,
     "seite": "https://polyhaven.com/a/covered_car",
     "bytes": 2349276, "laenge_m": (4.3, 4.5), "radius_m": 2.3, "vorgabe": False},
    {"id": "Grass004", "kategorie": "wiese", "quelle": "ambientcg", "art": "textur",
     "label": "Rasen", "lizenz": LIZENZ_CC0, "seite": PAKETE["ambientcg-grass004"]["seite"],
     "paket": "ambientcg-grass004", "bytes": PAKETE["ambientcg-grass004"]["bytes"],
     "massstab_m": 2.0, "vorgabe": True},
    {"id": "asphalt_02", "kategorie": "strasse", "quelle": "polyhaven", "art": "textur",
     "label": "Asphalt", "lizenz": LIZENZ_CC0, "seite": "https://polyhaven.com/a/asphalt_02",
     "bytes": 2870804, "massstab_m": 3.0, "vorgabe": True},
)

#: Abstand jedes gestellten Stücks zum Haus (Rand der Krone bzw. des Wagens), in Metern.
ABSTAND_HAUS_M = 2.0
#: Zusätzlicher Rand um jeden Sichtkegel — ein Stück, das den Kegel streift, verdeckt eine Kante.
SICHT_RAND_M = 1.0
#: Abstand der Strasse zum Haus (zusätzlich zu :data:`ABSTAND_HAUS_M`): ein Trottoir.
TROTTOIR_M = 1.0
STRASSE_BREITE_M = 6.0
STRASSE_BREITE_MIN_M = 3.0
#: Abstand zweier Autos längs der Strasse (Mitte zu Mitte), mindestens.
AUTO_ABSTAND_M = 6.5
#: Wie dicht je Stufe: Fläche je Stück in m² (Bäume, Büsche) bzw. Autos je Strasse.
DICHTE_FLAECHE_M2 = {"baeume": {"wenig": 320.0, "mittel": 160.0, "viel": 80.0},
                     "buesche": {"wenig": 120.0, "mittel": 60.0, "viel": 30.0}}
DICHTE_AUTOS = {"wenig": 1, "mittel": 2, "viel": 4}
HOECHSTENS = {"baeume": 25, "buesche": 40, "autos": 12}
#: Wie weit um das Haus herum ausgestattet wird (zusätzlich zur Hausbox): so viel, wie die Kameras um das Haus
#: sehen — nicht ein ganzes Grundstück. Anlass (Hauptstrang, 24.10.2026): Das erste echte Situationsmodell am Heim-PC
#: misst rund 577 × 500 m; Bäume über die ganze Fläche stünden fast alle ausserhalb des Bildes. Der Umkreis wächst mit
#: dem Haus (halbe grösste Seite), liegt aber zwischen :data:`UMKREIS_MIN_M` und :data:`UMKREIS_MAX_M`.
UMKREIS_MIN_M = 20.0
UMKREIS_MAX_M = 60.0
#: Versuche je gewünschtem Stück, bevor der Plan aufgibt und es sagt.
VERSUCHE_JE_STUECK = 80
#: Versuche je Auto am einzelnen Haus (Nachprobe 0.3.67): Seit ein Auto vor dem Haus im Bild gemessen wird, bleibt
#: rundum wenig Platz; mit 80 Versuchen fand sich bei vier Kameras je nach Startwert keines, mit 240 bei 10 m
#: Grundstücksrand immer eines. Bäume behalten 80.
VERSUCHE_AUTO_JE_STUECK = 240
#: Wörter, an denen eine schon modellierte Strasse erkannt wird (auf Wortgrenzen).
STRASSEN_WOERTER = ("strasse", "straße", "strassen", "street", "road", "fahrbahn")
#: Mehr Dreiecke liest der Plan für die Geländehöhe nicht — darüber gilt die Box (mit Satz).
DREIECKE_HOECHSTENS = 400_000

PLAN_SCHEMA = "aiimaging.umfeld-plan/v1"
DATEI_SCHEMA = "aiimaging.umfeld/v1"
HERKUNFT_DATEI = "herkunft.json"
#: Wer wir sind, wenn wir laden — Poly Haven bittet um eine eigene Kennung.
USER_AGENT = "aiimaging-visbox-umfeld/1 (+https://github.com/andrinbau/ai-imaging-in-a-box)"

SATZ_GESPERRT = (
    "Umfeld bestellt, aber das Laden ist am Heim-PC ausgeschaltet ({schalter}). Gerechnet wird mit dem, "
    "was schon im Zwischenspeicher liegt — fehlt es, ohne Bäume, Büsche und Autos.")


class UmfeldFehler(RuntimeError):
    """Etwas am Umfeld ging nicht — immer mit einem Satz, den ein Mensch versteht."""


class LizenzFehler(UmfeldFehler):
    """Ein Asset oder eine Quelle ist nicht CC0 — abgewiesen, bevor geladen wird."""


class GesperrtFehler(UmfeldFehler):
    """Der Schalter ist aus."""


class NetzFehler(UmfeldFehler):
    """Laden ging nicht (kein Netz, falsche Prüfsumme, unerwartete Antwort)."""


# ============================================================ Schalter, Ordner, Lizenz

def freigeschaltet(umgebung=None) -> bool:
    """Ist das Laden am Heim-PC eingeschaltet? Ja, ausser ``AIIMAGING_UMFELD_MODELLE`` ist 0/aus/false
    (Entscheid 147: Vorgabe an)."""
    wert = str((umgebung if umgebung is not None else os.environ).get(SCHALTER_ENV, "")).strip().lower()
    return wert not in ("0", "aus", "false", "nein", "off")


def satz_gesperrt() -> str:
    return SATZ_GESPERRT.format(schalter=f"{SCHALTER_ENV}=0")


def ordner(umgebung=None) -> Path | None:
    wert = (umgebung if umgebung is not None else os.environ).get(ORDNER_ENV)
    return Path(wert) if wert else None


def asset(kennung: str) -> dict:
    for eintrag in ASSETS:
        if eintrag["id"] == kennung:
            return eintrag
    raise UmfeldFehler(f"Kein Asset {kennung!r} im Katalog des Umfelds.")


def assets_der_kategorie(kategorie: str) -> list[dict]:
    return [e for e in ASSETS if e["kategorie"] == kategorie]


def vorgaben_der_kategorie(kategorie: str) -> list[dict]:
    return [e for e in ASSETS if e["kategorie"] == kategorie and e.get("vorgabe")]


def pruefe_lizenz(eintrag: dict) -> None:
    """Weist ab, was nicht CC0 ist — das Asset selbst **und** seine Quelle.

    Die Prüfung steht vor jedem Laden (:func:`hole_asset`) und vor jedem Plan
    (:func:`plane`). Ein Eintrag ohne Lizenz gilt als nicht CC0: Was niemand geprüft hat, ist
    nicht frei.
    """
    lizenz = str(eintrag.get("lizenz") or "")
    quelle = QUELLEN.get(str(eintrag.get("quelle") or ""))
    if lizenz != LIZENZ_CC0:
        raise LizenzFehler(
            f"Asset {eintrag.get('id')!r} trägt die Lizenz {lizenz or 'keine'!r}, nicht "
            f"{LIZENZ_CC0} — abgewiesen. Ins Umfeld kommt nur, was gemeinfrei ist (Regel 1).")
    if quelle is None or quelle.get("lizenz") != LIZENZ_CC0:
        raise LizenzFehler(
            f"Die Quelle {eintrag.get('quelle')!r} von {eintrag.get('id')!r} ist keine "
            f"geprüfte CC0-Quelle — abgewiesen.")
    erlaubt = QUELLEN_MODELLE if eintrag.get("art") == "modell" else QUELLEN_TEXTUREN
    if eintrag.get("quelle") not in erlaubt:
        raise LizenzFehler(
            f"{eintrag.get('id')!r} ({eintrag.get('art')}) kommt von {eintrag.get('quelle')!r} — zugelassen sind "
            f"für Modelle nur {', '.join(QUELLEN_MODELLE)} (Entscheid 147), für Texturen "
            f"{', '.join(QUELLEN_TEXTUREN)} (Entscheid 107). Abgewiesen.")
    if eintrag.get("paket") and eintrag["paket"] not in PAKETE:
        raise LizenzFehler(f"Das Paket {eintrag['paket']!r} hat keine feste Adresse und "
                           f"Prüfsumme — abgewiesen.")


def katalog_fuer_anzeige() -> list[dict]:
    """Der Katalog ohne Heim-PC-Felder — das, was der Knoten zeigt (Lizenz und Quelle je Stück)."""
    return [{"id": e["id"], "kategorie": e["kategorie"], "label": e["label"],
             "quelle": QUELLEN[e["quelle"]]["name"], "lizenz": e["lizenz"], "seite": e["seite"],
             "mb": round(e["bytes"] / 1e6, 1), "vorgabe": bool(e.get("vorgabe"))}
            for e in ASSETS]


def klasse_der_kategorie(kategorie: str) -> str:
    """Der Klassenanfang, an dem :func:`aiimaging.maske.ist_umfeld` das Stück erkennt."""
    return "IfcGeographicElement" if kategorie in ("baeume", "buesche") else "IfcCivilElement"


def material_name(kategorie: str, asset_id: str, nummer: int) -> str:
    """Der Materialname eines gestellten Stücks — von der Maske als Umfeld erkannt.

    ``IfcGeographicElement_Umfeld_baeume_tree_small_02_0`` — der Klassenanfang trägt die
    Erkennung (:data:`aiimaging.maske.UMFELD_KLASSEN`), kein neues Wort in einer Wortliste.
    """
    sauber = re.sub(r"[^A-Za-z0-9_-]+", "-", str(asset_id))
    return f"{klasse_der_kategorie(kategorie)}_Umfeld_{kategorie}_{sauber}_{int(nummer)}"


#: «Hochwertig» (A1804): ``vis.umfeld.standort`` und wie viele gescannte Bäume es höchstens sind.
STANDORT_MODELL = "modell"
HOCHWERTIG_HOECHSTENS = 5


# ============================================================ der Wunsch aus der Bestellung

def lies_wunsch(roh) -> tuple[dict | None, list[str]]:
    """``vis.umfeld`` → ``({kategorien, dichte, seed, anzahl?}, maengel)``.

    ``None`` ohne Bestellung. Unbekannte Kategorien, Dichten oder Felder sind ein Mangel (sie
    halten den Lauf auf wie jedes unbekannte Feld); eine leere Kategorienliste bestellt nichts
    und ist darum auch ein Mangel — «nichts gewählt» heisst: Feld weglassen.
    """
    if roh is None:
        return None, []
    maengel: list[str] = []
    if not isinstance(roh, dict):
        return None, [f"'vis.umfeld' ist {roh!r} und kein Block {{kategorien, dichte?, seed?, "
                      f"anzahl?}}."]
    fremd = sorted(set(roh) - {"kategorien", "dichte", "seed", "anzahl", "standort"})
    if fremd:
        maengel.append(f"Unbekannte Felder in 'vis.umfeld': {', '.join(fremd)}.")
    kat = roh.get("kategorien")
    if not isinstance(kat, list) or not kat or not all(isinstance(k, str) for k in kat):
        maengel.append("'vis.umfeld.kategorien' braucht eine Liste aus "
                       f"{', '.join(KATEGORIEN)} — leer bestellt sie nichts; dann das Feld "
                       f"weglassen.")
        kat = []
    unbekannt = [k for k in kat if k not in KATEGORIEN]
    if unbekannt:
        maengel.append(f"Unbekannte Kategorien in 'vis.umfeld.kategorien': "
                       f"{', '.join(unbekannt)} (bekannt: {', '.join(KATEGORIEN)}).")
    dichte = roh.get("dichte", DICHTE_VORGABE)
    if dichte not in DICHTEN:
        maengel.append(f"'vis.umfeld.dichte' ist {dichte!r}; bekannt sind {', '.join(DICHTEN)}.")
    seed = roh.get("seed", 0)
    if isinstance(seed, bool) or not isinstance(seed, int) or not 0 <= seed <= 2147483647:
        maengel.append(f"'vis.umfeld.seed' ist {seed!r} und keine ganze Zahl 0..2147483647.")
    anzahl = roh.get("anzahl")
    if anzahl is not None:
        if not isinstance(anzahl, dict) or any(
                k not in ("baeume", "buesche", "autos") or isinstance(v, bool)
                or not isinstance(v, int) or not 0 <= v <= ANZAHL_HOECHSTENS
                for k, v in anzahl.items()):
            maengel.append(f"'vis.umfeld.anzahl' ist {anzahl!r}; erlaubt sind baeume, buesche, "
                           f"autos mit ganzen Zahlen 0..{ANZAHL_HOECHSTENS}.")
    # «HOCHWERTIG» (A1804): CC0-Bäume nur dort, wo der Architekt einen Baum gesetzt hat.
    standort = roh.get("standort")
    if standort is not None and standort != STANDORT_MODELL:
        maengel.append(f"'vis.umfeld.standort' ist {standort!r}; bekannt ist nur '{STANDORT_MODELL}'.")
    elif standort is not None and (set(kat) != {"baeume"} or anzahl is not None):
        maengel.append("'vis.umfeld.standort: modell' stellt nur Bäume, und ihre Zahl kommt aus dem Modell: "
                       "'kategorien' ist dann genau ['baeume'], 'anzahl' fehlt.")
    if maengel:
        return None, maengel
    wunsch = {"kategorien": [k for k in KATEGORIEN if k in kat], "dichte": dichte, "seed": seed}
    if standort is not None:
        wunsch["standort"] = standort
    if anzahl:
        wunsch["anzahl"] = {k: int(anzahl[k]) for k in ("baeume", "buesche", "autos")
                            if k in anzahl}
    return wunsch, []


# ============================================================ Laden und Zwischenspeicher

def _standard_oeffner(url: str) -> bytes:                       # pragma: no cover — Netz
    import urllib.request
    anfrage = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(anfrage, timeout=120) as antwort:
        return antwort.read()


def _sicherer_teilpfad(teil: str) -> Path:
    """Ein relativer Pfad aus einer fremden Antwort — ohne ``..`` und ohne Wurzel."""
    p = Path(str(teil).replace("\\", "/"))
    if p.is_absolute() or any(t in ("..", "") for t in p.parts) or not p.parts:
        raise NetzFehler(f"Unerwarteter Dateiname in der Antwort der Quelle: {teil!r}.")
    return p


def _schreibe(ziel: Path, daten: bytes) -> None:
    ziel.parent.mkdir(parents=True, exist_ok=True)
    tmp = ziel.with_name(ziel.name + ".tmp")
    tmp.write_bytes(daten)
    tmp.replace(ziel)


def _asset_ordner(wurzel: Path, eintrag: dict) -> Path:
    return Path(wurzel) / eintrag["quelle"] / eintrag["id"]


def glb_bezuege(daten: bytes) -> list[str]:
    """Die Dateien, auf die eine glb/glTF verweist (``images[].uri``, ``buffers[].uri``) — ohne
    ``data:``-Adressen. Leer, wenn die Datei nicht lesbar ist (dann gibt es nichts zu prüfen).

    **Anlass (Ergebnis auf-20261024-358):** Das Kenney-Auto kam schwarz an. Kenney legt die Farbe
    nicht in die glb, sondern daneben (``Textures/colormap.png``); fehlt sie, rechnet Blender ohne
    Farbe — still. Darum wird jeder Verweis vor dem Stellen geprüft, und was fehlt, ist ein Satz.
    """
    from urllib.parse import unquote
    try:
        if len(daten) >= 20 and struct.unpack_from("<I", daten, 0)[0] == 0x46546C67:
            laenge = struct.unpack_from("<I", daten, 12)[0]
            js = json.loads(daten[20:20 + laenge].decode("utf-8"))
        else:
            js = json.loads(daten.decode("utf-8"))
    except (ValueError, UnicodeDecodeError, struct.error):
        return []
    if not isinstance(js, dict):
        return []
    aus = []
    for feld in ("images", "buffers"):
        for eintrag in js.get(feld) or ():
            uri = eintrag.get("uri") if isinstance(eintrag, dict) else None
            if isinstance(uri, str) and uri and not uri.startswith("data:"):
                aus.append(unquote(uri))
    return list(dict.fromkeys(aus))


def fehlende_bezuege(pfad) -> list[str]:
    """Was eine glb/glTF neben sich braucht und nicht findet (relativ zu ihrem Ordner)."""
    pfad = Path(pfad)
    try:
        daten = pfad.read_bytes()
    except OSError:
        return []
    fehlend = []
    for uri in glb_bezuege(daten):
        try:
            rel = _sicherer_teilpfad(uri)
        except NetzFehler:
            fehlend.append(uri)
            continue
        if not (pfad.parent / rel).is_file():
            fehlend.append(uri)
    return fehlend


def im_speicher(kennung: str, *, wurzel=None) -> dict | None:
    """Liegt das Asset vollständig im Zwischenspeicher? Dann seine Herkunft, sonst ``None``."""
    wurzel = Path(wurzel) if wurzel is not None else ordner()
    if wurzel is None:
        return None
    eintrag = asset(kennung)
    herkunft_pfad = _asset_ordner(wurzel, eintrag) / HERKUNFT_DATEI
    try:
        herkunft = json.loads(herkunft_pfad.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    basis = herkunft_pfad.parent
    haupt = herkunft.get("haupt")
    # Ein Modell ist da, wenn seine Datei da ist; was sie neben sich braucht, prüfen ihre Verweise
    # (Ergebnis 358) — fehlt dort etwas, wird nachgeholt oder gesagt, statt das Modell zu verlieren.
    noetig = [haupt] if haupt else list(herkunft.get("dateien") or ())
    if not noetig or not all((basis / d).is_file() for d in noetig):
        return None
    fehlend = fehlende_bezuege(basis / haupt) if haupt else []
    return dict(herkunft, ordner=str(basis), bezuege_fehlend=fehlend)


def _polyhaven_modell(eintrag, oeffner) -> dict:
    api = json.loads(oeffner(f"{QUELLEN['polyhaven']['api']}/files/{eintrag['id']}"))
    try:
        haupt = api["gltf"]["1k"]["gltf"]
    except (KeyError, TypeError) as e:
        raise NetzFehler(f"Poly Haven nennt für {eintrag['id']!r} kein glTF in 1k.") from e
    dateien = {f"{eintrag['id']}_1k.gltf": (haupt["url"], haupt.get("md5"))}
    for teil, info in (haupt.get("include") or {}).items():
        dateien[str(_sicherer_teilpfad(teil))] = (info["url"], info.get("md5"))
    return {"dateien": dateien, "haupt": f"{eintrag['id']}_1k.gltf"}


#: Die Karten einer Poly-Haven-Textur, in den Namen der Materialwahl (``materialwahl.KARTEN``).
POLYHAVEN_KARTEN = {"Diffuse": "Color", "Rough": "Roughness", "nor_gl": "NormalGL",
                    "Displacement": "Displacement"}


def _polyhaven_textur(eintrag, oeffner) -> dict:
    api = json.loads(oeffner(f"{QUELLEN['polyhaven']['api']}/files/{eintrag['id']}"))
    dateien, karten = {}, {}
    for fremd, karte in POLYHAVEN_KARTEN.items():
        try:
            info = api[fremd]["1k"]["jpg"]
        except (KeyError, TypeError):
            continue
        name = f"{eintrag['id']}_1k_{karte}.jpg"
        dateien[name] = (info["url"], info.get("md5"))
        karten[karte] = name
    if "Color" not in karten:
        raise NetzFehler(f"Poly Haven nennt für {eintrag['id']!r} keine Farbkarte in 1k.")
    return {"dateien": dateien, "karten": karten}


def _hole_paket(name: str, wurzel: Path, oeffner) -> tuple[Path, int]:
    """Das Zip eines Pakets — aus dem Speicher oder geladen und gegen sha256 geprüft."""
    paket = PAKETE[name]
    ziel = wurzel / "_pakete" / f"{name}.zip"
    if ziel.is_file() and hashlib.sha256(ziel.read_bytes()).hexdigest() == paket["sha256"]:
        return ziel, 0
    daten = oeffner(paket["url"])
    pruef = hashlib.sha256(daten).hexdigest()
    if pruef != paket["sha256"]:
        raise NetzFehler(
            f"Das Paket {name!r} kam mit einer anderen Prüfsumme an ({pruef[:12]}… statt "
            f"{paket['sha256'][:12]}…). Die Quelle hat die Datei geändert — sie wird nicht "
            f"genommen, bis jemand sie neu prüft und die Prüfsumme nachträgt.")
    _schreibe(ziel, daten)
    return ziel, len(daten)


def _aus_paket(eintrag, wurzel: Path, oeffner) -> dict:
    zip_pfad, geladen = _hole_paket(eintrag["paket"], wurzel, oeffner)
    basis = _asset_ordner(wurzel, eintrag)
    paket = PAKETE[eintrag["paket"]]
    with zipfile.ZipFile(zip_pfad) as z:
        namen = z.namelist()
        bezuege_fehlend: list[str] = []
        if eintrag["art"] == "modell":
            # Die glb und die Texturen neben ihr (Kenney: «Textures/colormap.png») — dazu jede
            # Datei, auf die die glb selbst verweist (Ergebnis 358), wo immer sie im Paket liegt.
            ordner_im_zip = eintrag["datei"].rsplit("/", 1)[0] + "/"
            wahl = [eintrag["datei"]] + [n for n in namen if n.startswith(ordner_im_zip + "Textures/")
                                          and not n.endswith("/")]
            if eintrag["datei"] in namen:
                for uri in glb_bezuege(z.read(eintrag["datei"])):
                    voll = ordner_im_zip + uri
                    if voll in namen:
                        if voll not in wahl:
                            wahl.append(voll)
                    else:
                        bezuege_fehlend.append(uri)
        else:
            wahl = [n for n in namen if re.search(r"_(Color|Roughness|NormalGL|Displacement)\.jpg$", n)]
        if paket.get("lizenz_datei") and paket["lizenz_datei"] in namen:
            wahl.append(paket["lizenz_datei"])
        if not wahl or (eintrag["art"] == "modell" and eintrag["datei"] not in namen):
            raise NetzFehler(f"Im Paket {eintrag['paket']!r} fehlt, was {eintrag['id']!r} braucht.")
        dateien = []
        for n in wahl:
            rel = _sicherer_teilpfad(n[len(ordner_im_zip):] if eintrag["art"] == "modell"
                                     and n.startswith(ordner_im_zip) else Path(n).name)
            _schreibe(basis / rel, z.read(n))
            dateien.append(str(rel))
    antwort = {"dateien": dateien, "geladen_bytes": geladen, "bezuege_fehlend": bezuege_fehlend}
    if eintrag["art"] == "modell":
        antwort["haupt"] = eintrag["datei"].rsplit("/", 1)[1]
    else:
        antwort["karten"] = {m.group(1): d for d in dateien
                             for m in [re.search(r"_(Color|Roughness|NormalGL|Displacement)\.jpg$", d)]
                             if m}
    return antwort


def hole_asset(kennung: str, *, wurzel=None, oeffner=None, umgebung=None,
               zeit=time.time) -> dict:
    """Ein Asset in den Zwischenspeicher holen — oder es dort finden.

    Returns:
        ``{id, kategorie, quelle, lizenz, seite, ordner, haupt?, karten?, dateien,
        geladen_bytes, aus_speicher}``. ``geladen_bytes`` ist 0, wenn alles schon dalag —
        dann ging kein Byte über das Netz (ohne Netz funktioniert es so).

    Raises:
        LizenzFehler: nicht CC0 (vor jedem Laden).
        GesperrtFehler: der Schalter ist aus und das Asset liegt nicht schon im Speicher.
        NetzFehler: Laden ging nicht — mit Satz.
        UmfeldFehler: kein Zwischenspeicher eingestellt.
    """
    eintrag = asset(kennung)
    pruefe_lizenz(eintrag)
    wurzel = Path(wurzel) if wurzel is not None else ordner(umgebung)
    if wurzel is None:
        raise UmfeldFehler(f"Der Zwischenspeicher des Umfelds ist nicht eingestellt "
                           f"({ORDNER_ENV}). Ohne ihn wird nichts geladen.")
    vorhanden = im_speicher(kennung, wurzel=wurzel)
    # Hat der Speicher die glb, aber nicht, worauf sie verweist (Ergebnis 358), und liegt das
    # geprüfte Paket da, wird aus ihm nachgeholt — ohne Netz, darum auch bei Schalter aus.
    nachholen = bool(vorhanden is not None and vorhanden.get("bezuege_fehlend") and (
        _paket_im_speicher(eintrag["paket"], wurzel) if eintrag.get("paket")
        else freigeschaltet(umgebung)))
    if vorhanden is not None and not nachholen:
        return dict(vorhanden, geladen_bytes=0, aus_speicher=True)
    if not nachholen and not freigeschaltet(umgebung):
        raise GesperrtFehler(satz_gesperrt())
    oeffner = oeffner or _standard_oeffner
    basis = _asset_ordner(wurzel, eintrag)
    try:
        if eintrag.get("paket"):
            teil = _aus_paket(eintrag, wurzel, oeffner)
            geladen = teil["geladen_bytes"]
        else:
            teil = (_polyhaven_modell if eintrag["art"] == "modell" else _polyhaven_textur)(
                eintrag, oeffner)
            geladen = 0
            for rel, (url, md5) in teil["dateien"].items():
                daten = oeffner(url)
                if md5 and hashlib.md5(daten).hexdigest() != md5:      # noqa: S324 — Prüfsumme der Quelle
                    raise NetzFehler(f"{eintrag['id']}: {rel} kam mit falscher Prüfsumme an.")
                _schreibe(basis / rel, daten)
                geladen += len(daten)
            teil["dateien"] = list(teil["dateien"])
    except UmfeldFehler:
        raise
    except Exception as e:                                       # noqa: BLE001 — Netz, Zip, JSON
        raise NetzFehler(f"{eintrag['id']} von {QUELLEN[eintrag['quelle']]['name']} nicht "
                         f"geladen: {type(e).__name__}: {e}") from e
    herkunft = {"id": eintrag["id"], "kategorie": eintrag["kategorie"],
                "quelle": eintrag["quelle"], "quelle_name": QUELLEN[eintrag["quelle"]]["name"],
                "lizenz": eintrag["lizenz"], "seite": eintrag["seite"],
                "art": eintrag["art"], "dateien": teil["dateien"],
                "haupt": teil.get("haupt"), "karten": teil.get("karten"),
                "paket": eintrag.get("paket"),
                "sha256_paket": PAKETE[eintrag["paket"]]["sha256"] if eintrag.get("paket") else None,
                "geladen_am": int(zeit())}
    _schreibe(basis / HERKUNFT_DATEI,
              json.dumps(herkunft, ensure_ascii=False, indent=1).encode("utf-8"))
    fehlend = fehlende_bezuege(basis / teil["haupt"]) if teil.get("haupt") else []
    return dict(herkunft, ordner=str(basis), geladen_bytes=geladen, aus_speicher=False,
                bezuege_fehlend=fehlend)


def _paket_im_speicher(name: str, wurzel: Path) -> bool:
    ziel = Path(wurzel) / "_pakete" / f"{name}.zip"
    try:
        return ziel.is_file() and hashlib.sha256(ziel.read_bytes()).hexdigest() == PAKETE[name]["sha256"]
    except OSError:
        return False


def hole_plan(plan: dict, *, wurzel=None, oeffner=None, umgebung=None) -> dict:
    """Alles holen, was ein Plan braucht — jedes Asset einmal; Fehler je Asset als Satz.

    Returns:
        ``{assets: {id: hole_asset(...)}, fehlend: {id: satz}, geladen_bytes, saetze}``.
        Ein Asset, das fehlt, fällt aus dem Bild — die übrigen bleiben. Nie ein Absturz.
    """
    benoetigt = list(dict.fromkeys(
        [p["asset"] for p in plan.get("platzierungen") or ()]
        + [b["asset"] for b in (plan.get("strasse"), plan.get("wiese"))
           if b and b.get("asset")]))
    geholt, fehlend, geladen = {}, {}, 0
    for kennung in benoetigt:
        try:
            ergebnis = hole_asset(kennung, wurzel=wurzel, oeffner=oeffner, umgebung=umgebung)
        except UmfeldFehler as e:
            fehlend[kennung] = str(e)
            continue
        geholt[kennung] = ergebnis
        geladen += int(ergebnis.get("geladen_bytes") or 0)
    saetze = []
    if geladen:
        quellen = sorted({QUELLEN[asset(k)["quelle"]]["name"] for k, g in geholt.items()
                          if g.get("geladen_bytes")})
        saetze.append(f"Geladen: {round(geladen / 1e6, 1)} MB von {', '.join(quellen)} — "
                      f"alles CC0 (gemeinfrei), im Zwischenspeicher am Heim-PC.")
    if geholt and not geladen:
        saetze.append("Alle Modelle lagen schon im Zwischenspeicher — nichts geladen.")
    for kennung, satz in fehlend.items():
        saetze.append(f"Ohne {asset(kennung)['label']} ({kennung}): {satz}")
    for kennung, g in geholt.items():
        if g.get("bezuege_fehlend"):
            saetze.append(
                f"{asset(kennung)['label']} ({kennung}): {', '.join(g['bezuege_fehlend'])} fehlt neben "
                f"dem Modell — es kommt ohne seine Farbe ins Bild.")
    return {"assets": geholt, "fehlend": fehlend, "geladen_bytes": geladen, "saetze": saetze}


# ============================================================ Geometrie (rein rechnend)

def _abstand_box(x: float, y: float, box) -> float:
    (x0, y0), (x1, y1) = box
    dx = max(x0 - x, 0.0, x - x1)
    dy = max(y0 - y, 0.0, y - y1)
    return math.hypot(dx, dy)


def _konvexe_huelle(punkte):
    pts = sorted(set((round(p[0], 9), round(p[1], 9)) for p in punkte))
    if len(pts) <= 2:
        return pts

    def kreuz(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    unten, oben = [], []
    for p in pts:
        while len(unten) >= 2 and kreuz(unten[-2], unten[-1], p) <= 0:
            unten.pop()
        unten.append(p)
    for p in reversed(pts):
        while len(oben) >= 2 and kreuz(oben[-2], oben[-1], p) <= 0:
            oben.pop()
        oben.append(p)
    return unten[:-1] + oben[:-1]


def _in_polygon(x, y, poly) -> bool:
    innen = False
    n = len(poly)
    for i in range(n):
        (x0, y0), (x1, y1) = poly[i], poly[(i + 1) % n]
        if (y0 > y) != (y1 > y) and x < (x1 - x0) * (y - y0) / ((y1 - y0) or 1e-12) + x0:
            innen = not innen
    return innen


def _abstand_strecke(x, y, a, b) -> float:
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    laenge2 = dx * dx + dy * dy
    t = 0.0 if laenge2 == 0 else max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / laenge2))
    return math.hypot(x - (ax + t * dx), y - (ay + t * dy))


def _abstand_polygon(x, y, poly) -> float:
    """0 im Polygon, sonst der Abstand zum Rand."""
    if len(poly) >= 3 and _in_polygon(x, y, poly):
        return 0.0
    return min(_abstand_strecke(x, y, poly[i], poly[(i + 1) % len(poly)])
               for i in range(len(poly)))


#: DIE EIGENEN BÄUME DES MODELLS (Mac-Befund 25.10.2026, Mappe am Hang): Neben den CC0-Bäumen standen die alten
#: Kegelbäume des Modells (Umfeld nach Namen seit C190) und störten. Bestellt das Umfeld Bäume, blendet Blender die
#: des Modells aus, sobald mindestens ein CC0-Baum steht — Vorgabe an, als Empfehlung (der Owner kann widersprechen,
#: dann hier ``False``). Der Bericht sagt ``umfeld.gestellt.modellbaeume_ausgeblendet`` und ein Satz.
MODELLBAEUME_AUSBLENDEN = True

#: EIN AUTO VOR DEM HAUS (Mac-Befund 25.10.2026, Mappe am Hang, vier Kameras rundum: 0 Autos, «der freie Platz
#: liegt im Blick der Kamera auf das Haus», und auch Parkieren ging nicht — rundum liegt jeder Platz im Blick einer
#: Kamera). Ein Auto im Blick einer Kamera ist erlaubt, wenn es höchstens den Sockel deckt: es steht in der
#: hausnahen Hälfte des Blicks (nicht gross vor der Kamera), und der Strahl über sein Dach trifft die Fassade nicht
#: höher als so viel über dem Boden. Bäume und Büsche halten den Blick weiter ganz frei.
AUTO_SOCKEL_M = 2.2
#: Die hausnahe Hälfte: das Auto steht mindestens so weit (Anteil des Abstands Auge–Haus) vom Auge entfernt.
AUTO_SOCKEL_NAEHE = 0.5
#: IM BILD GEMESSEN (Nachprobe 0.3.67 am Demohaus, Kamera sSE: zwei Autos «vor dem Haus» deckten das Erdgeschoss des
#: Anbaus und den Fuss der Giebelseite — mehr als den Sockel; die Prüfung kannte nur die Höhe des Autos, nicht, wie
#: viel Fassade es im Bild deckt). Ein Auto vor dem Haus darf von jedem Bauteil, vor dem es im Bild steht, höchstens
#: diesen Anteil der Bildfläche decken — und vom ganzen Haus ebenso —, und sein Dach liegt im Bild unter der
#: 2,2-m-Linie dieses Bauteils. Sonst steht es nicht dort (es wird neben dem Haus parkiert oder fällt mit Satz weg).
#: GESETZT 6 % (vorgeschlagen waren «etwa 3 %»): Mit 3 % stand bei vier Kameras rundum wieder kein Auto (der Befund
#: vom Mac); mit 6 % steht eines, und vor einem niedrigen Anbau (6 × 6 × 3 m) steht keines — dort deckte ein Auto
#: rund 20–40 % seiner Bildfläche. Gemessen wird mit den Ecken des Autos, wie es gestellt würde (Drehung, Länge).
AUTO_BILDANTEIL_HOECHSTENS = 0.06



def _projiziere(rahmen: dict, punkt):
    """Bildkoordinaten (x, y; Tangens) eines Punkts in der Kamera ``rahmen`` — ``None`` hinter der Kamera."""
    a = rahmen["auge"]
    d = (punkt[0] - a[0], punkt[1] - a[1], punkt[2] - a[2])
    tiefe = sum(d[i] * rahmen["vorw"][i] for i in range(3))
    if tiefe <= 0.05:
        return None
    return (sum(d[i] * rahmen["rechts"][i] for i in range(3)) / tiefe,
            sum(d[i] * rahmen["oben"][i] for i in range(3)) / tiefe)


def _bildrechteck(rahmen, punkte):
    pp = [_projiziere(rahmen, q) for q in punkte]
    if any(q is None for q in pp):
        return None
    return (min(q[0] for q in pp), min(q[1] for q in pp), max(q[0] for q in pp), max(q[1] for q in pp))


def _ueberlappung(a, b) -> float:
    return max(0.0, min(a[2], b[2]) - max(a[0], b[0])) * max(0.0, min(a[3], b[3]) - max(a[1], b[1]))


def auto_deckt_im_bild(rahmen: dict, auto_ecken, haus_boxen3) -> dict:
    """Wie viel deckt ein Auto (``auto_ecken``, acht Punkte) im Bild der Kamera ``rahmen`` vom Haus?

    ``haus_boxen3``: die Bauteile ``((x0,y0,z0),(x1,y1,z1))``. Gemessen wird mit den Bildrechtecken der Boxen (ihre
    acht Ecken projiziert) und des Autos: je Bauteil der Anteil seiner Bildfläche, den das Auto deckt, und ob das
    Dach des Autos im Bild über der 2,2-m-Linie des Bauteils liegt (die tiefste Projektion seiner vier Ecken in
    2,2 m über seiner Unterkante — streng). Returns ``{ok, anteil_haus, anteil_bauteil_max, ueber_sockel}``.
    """
    a = _bildrechteck(rahmen, auto_ecken)
    if a is None:
        return {"ok": False, "anteil_haus": None, "anteil_bauteil_max": None, "ueber_sockel": True}
    gedeckt = flaeche = 0.0
    bauteil_max = 0.0
    ueber = False
    for lo, hi in haus_boxen3:
        ecken = [(x, y, z) for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])]
        h = _bildrechteck(rahmen, ecken)
        if h is None:
            continue
        f = max((h[2] - h[0]) * (h[3] - h[1]), 1e-12)
        ue = _ueberlappung(a, h)
        flaeche += f
        gedeckt += ue
        if ue <= 0.0:
            continue
        bauteil_max = max(bauteil_max, ue / f)
        zs = min(lo[2] + AUTO_SOCKEL_M, hi[2])
        linie = [_projiziere(rahmen, (x, y, zs)) for x in (lo[0], hi[0]) for y in (lo[1], hi[1])]
        linie = [q[1] for q in linie if q is not None]
        if linie and a[3] > min(linie) + 1e-9:
            ueber = True
    anteil = gedeckt / flaeche if flaeche > 0 else 0.0
    ok = (not ueber) and anteil <= AUTO_BILDANTEIL_HOECHSTENS and bauteil_max <= AUTO_BILDANTEIL_HOECHSTENS
    return {"ok": ok, "anteil_haus": round(anteil, 4), "anteil_bauteil_max": round(bauteil_max, 4),
            "ueber_sockel": ueber}


def _auto_nur_sockel(auge, x, y, r, haupt_box, boden_z) -> bool:
    """Deckt ein Auto bei ``(x, y)`` (Radius ``r``) vom ``auge`` aus höchstens den Sockel des Hauses?"""
    d_haus = _abstand_box(auge[0], auge[1], haupt_box)
    d_auto = math.hypot(x - auge[0], y - auge[1]) - r
    if d_haus <= 0 or d_auto < AUTO_SOCKEL_NAEHE * d_haus:
        return False
    augen_h = float(auge[2]) - float(boden_z)
    # Der Strahl vom Auge über das Dach des Autos, verlängert bis zur Fassade (Höhe über dem Boden).
    deckt = augen_h + (AUTO_HOEHE_M - augen_h) * d_haus / max(d_auto, 1e-6)
    return deckt <= AUTO_SOCKEL_M


def sichtkegel(auge, haupt_box) -> list[tuple[float, float]]:
    """Der Kegel einer Kamera auf das Haus im Grundriss: Hülle aus Auge und Hausecken."""
    (x0, y0), (x1, y1) = haupt_box
    return _konvexe_huelle([(auge[0], auge[1]), (x0, y0), (x1, y0), (x1, y1), (x0, y1)])


class Gelaende:
    """Das Gelände im Grundriss: wo es ist und wie hoch — aus Dreiecken oder aus Boxen.

    ``dreiecke``: ``[((x,y,z),(x,y,z),(x,y,z)), …]`` in Weltkoordinaten (Z oben). Ohne Dreiecke
    gilt die Oberkante der Boxen (eine flache Platte ist damit richtig, ein Hang nicht — dann
    stellt Blender die Stücke mit einem Strahl nach unten auf die Fläche).
    """

    def __init__(self, boxen, dreiecke=None):
        self.boxen = [((float(lo[0]), float(lo[1]), float(lo[2])),
                       (float(hi[0]), float(hi[1]), float(hi[2]))) for lo, hi in boxen]
        self.dreiecke = list(dreiecke or ())
        self.aus_dreiecken = bool(self.dreiecke)
        self._raster = None
        if self.dreiecke:
            self._raster_bauen()

    @property
    def leer(self) -> bool:
        return not self.boxen

    def ausdehnung(self):
        lo = [min(b[0][i] for b in self.boxen) for i in range(3)]
        hi = [max(b[1][i] for b in self.boxen) for i in range(3)]
        return lo, hi

    def _raster_bauen(self):
        lo, hi = self.ausdehnung()
        n = max(1, int(math.sqrt(len(self.dreiecke))))
        self._zelle = max((hi[0] - lo[0]) / n, (hi[1] - lo[1]) / n, 0.5)
        self._ursprung = (lo[0], lo[1])
        raster: dict = {}
        for idx, (a, b, c) in enumerate(self.dreiecke):
            xs, ys = (a[0], b[0], c[0]), (a[1], b[1], c[1])
            i0, i1 = self._zellnr(min(xs), 0), self._zellnr(max(xs), 0)
            j0, j1 = self._zellnr(min(ys), 1), self._zellnr(max(ys), 1)
            for i in range(i0, i1 + 1):
                for j in range(j0, j1 + 1):
                    raster.setdefault((i, j), []).append(idx)
        self._raster = raster

    def _zellnr(self, wert, achse):
        return int(math.floor((wert - self._ursprung[achse]) / self._zelle))

    def hoehe(self, x: float, y: float):
        """Die Geländehöhe bei (x, y) — ``None`` neben dem Gelände."""
        if self._raster is not None:
            beste = None
            for idx in self._raster.get((self._zellnr(x, 0), self._zellnr(y, 1)), ()):
                a, b, c = self.dreiecke[idx]
                d = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1])
                if abs(d) < 1e-12:
                    continue
                l1 = ((b[1] - c[1]) * (x - c[0]) + (c[0] - b[0]) * (y - c[1])) / d
                l2 = ((c[1] - a[1]) * (x - c[0]) + (a[0] - c[0]) * (y - c[1])) / d
                l3 = 1.0 - l1 - l2
                if min(l1, l2, l3) >= -1e-9:
                    z = l1 * a[2] + l2 * b[2] + l3 * c[2]
                    beste = z if beste is None else max(beste, z)
            return beste
        oben = [b[1][2] for b in self.boxen
                if b[0][0] <= x <= b[1][0] and b[0][1] <= y <= b[1][1]]
        return max(oben) if oben else None


#: DER ERWEITERTE BODEN (Mac 0.3.67, Mappe «Demohaus Test»: 0 Bäume, 0 Büsche, 0 Autos — das Gelände des Modells
#: reichte kaum über das Haus hinaus). Am EINZELNEN Haus (nie am Situationsmodell): Reicht das Gelände auf einer Seite
#: weniger als so weit über das Haus hinaus, legt Visbox einen Wiesenring um das Gelände — flach, auf der Höhe des
#: Geländerands (ohne Stufe, wie der Boden bis zum Horizont dahinter), bis :data:`BODEN_ERWEITERT_M` um das Haus.
BODEN_ERWEITERN_AB_M = 10.0
BODEN_ERWEITERT_M = 20.0


class GelaendeErweitert:
    """Das Gelände des Modells und ein flacher Ring darum (:data:`BODEN_ERWEITERT_M`).

    Im Gelände gilt seine Höhe; im Ring die Höhe des nächsten Punkts am Rand des Geländes (dieselbe Höhe, an der
    Blender den Ring baut) — so entsteht keine Stufe. ``ist_erweitert`` sagt, ob ein Punkt im Ring liegt.
    """

    def __init__(self, innen: "Gelaende", aussen_lo, aussen_hi):
        self.innen = innen
        lo, hi = innen.ausdehnung()
        self.innen_lo, self.innen_hi = lo, hi
        self.aussen_lo = (min(float(aussen_lo[0]), lo[0]), min(float(aussen_lo[1]), lo[1]))
        self.aussen_hi = (max(float(aussen_hi[0]), hi[0]), max(float(aussen_hi[1]), hi[1]))
        self.aus_dreiecken = innen.aus_dreiecken
        self.boxen = innen.boxen

    @property
    def leer(self) -> bool:
        return False

    def ausdehnung(self):
        return ([self.aussen_lo[0], self.aussen_lo[1], self.innen_lo[2]],
                [self.aussen_hi[0], self.aussen_hi[1], self.innen_hi[2]])

    def randpunkt(self, x: float, y: float):
        """Der nächste Punkt im Gelände (eine Spur innerhalb seiner Box) — dort misst der Ring seine Höhe."""
        e = 0.05
        return (min(max(x, self.innen_lo[0] + e), self.innen_hi[0] - e),
                min(max(y, self.innen_lo[1] + e), self.innen_hi[1] - e))

    def ist_erweitert(self, x: float, y: float) -> bool:
        if not (self.aussen_lo[0] <= x <= self.aussen_hi[0] and self.aussen_lo[1] <= y <= self.aussen_hi[1]):
            return False
        return self.innen.hoehe(x, y) is None

    def hoehe(self, x: float, y: float):
        z = self.innen.hoehe(x, y)
        if z is not None:
            return z
        if not (self.aussen_lo[0] <= x <= self.aussen_hi[0] and self.aussen_lo[1] <= y <= self.aussen_hi[1]):
            return None
        z = self.innen.hoehe(*self.randpunkt(x, y))
        return self.innen_hi[2] if z is None else z


#: Wie weit der Ring unter das Gelände greift (Ergebnis 367: am Rand sah man Spalten) — und wie tief er unter dessen
#: Oberkante liegt, damit die Platte die Kante deckt (keine Stufe nach oben, kein Flimmern).
RING_UEBERLAPPUNG_M = 0.3
RING_TIEFER_M = 0.005


def affin_anpassen(punkte, werte):
    """Kleinste Quadrate für ``wert = a·x + b·y + c`` über ``punkte`` [(x, y)] — ``(a, b, c)`` oder ``None`` bei zu
    wenig oder auf einer Linie liegenden Punkten. Damit setzt der Runner eine UV-Karte der Geländeoberseite auf den
    Wiesenring fort (Ergebnis 370: Farbkante) — rein rechnend, ohne Bibliothek."""
    if len(punkte) < 3 or len(punkte) != len(werte):
        return None
    sxx = sxy = syy = sx = sy = 0.0
    sxw = syw = sw = 0.0
    n = float(len(punkte))
    for (x, y), w in zip(punkte, werte):
        sxx += x * x; sxy += x * y; syy += y * y; sx += x; sy += y
        sxw += x * w; syw += y * w; sw += w
    m = [[sxx, sxy, sx], [sxy, syy, sy], [sx, sy, n]]
    r = [sxw, syw, sw]

    def det(a):
        return (a[0][0] * (a[1][1] * a[2][2] - a[1][2] * a[2][1]) - a[0][1] * (a[1][0] * a[2][2] - a[1][2] * a[2][0])
                + a[0][2] * (a[1][0] * a[2][1] - a[1][1] * a[2][0]))
    d = det(m)
    if abs(d) < 1e-9 * max(1.0, abs(sxx * syy * n)):
        return None
    loesung = []
    for k in range(3):
        mk = [row[:] for row in m]
        for i in range(3):
            mk[i][k] = r[i]
        loesung.append(det(mk) / d)
    return tuple(loesung)


def ring_streifen(innen, aussen, *, raster: float = 2.0, ueberlappung: float = RING_UEBERLAPPUNG_M):
    """Die Vierecke des Wiesenrings im Grundriss — vier Streifen, genau an den Rand des Geländes gelegt.

    Ergebnis 367: Ein Raster über die ganze Fläche, das die Zellen im Gelände wegliess, traf den Rand nicht (die
    Zellgrenzen lagen bis 2 m daneben) — es blieben Spalten. Jetzt: Süd- und Nordstreifen über die volle Breite,
    West- und Oststreifen dazwischen; jeder greift ``ueberlappung`` unter das Gelände. ``innen``/``aussen``
    ``((x0, y0), (x1, y1))``. Returns ``[((x0, y0), (x1, y1)), …]`` — Zellen höchstens ``raster`` gross.
    """
    (ix0, iy0), (ix1, iy1) = innen
    (ax0, ay0), (ax1, ay1) = aussen
    u = ueberlappung
    streifen = [((ax0, ay0), (ax1, min(iy0 + u, ay1))),                       # Süd
                ((ax0, max(iy1 - u, ay0)), (ax1, ay1)),                       # Nord
                ((ax0, iy0 + u), (min(ix0 + u, ax1), iy1 - u)),               # West
                ((max(ix1 - u, ax0), iy0 + u), (ax1, iy1 - u))]               # Ost
    zellen = []
    for (x0, y0), (x1, y1) in streifen:
        if x1 - x0 <= 1e-6 or y1 - y0 <= 1e-6:
            continue
        nx = max(1, int(math.ceil((x1 - x0) / raster)))
        ny = max(1, int(math.ceil((y1 - y0) / raster)))
        for i in range(nx):
            for j in range(ny):
                zellen.append(((x0 + (x1 - x0) * i / nx, y0 + (y1 - y0) * j / ny),
                               (x0 + (x1 - x0) * (i + 1) / nx, y0 + (y1 - y0) * (j + 1) / ny)))
    return zellen


def _box2(box):
    lo, hi = box
    return ((float(lo[0]), float(lo[1])), (float(hi[0]), float(hi[1])))


def _anzahl_ziel(kategorie, dichte, flaeche, anzahl, strasse_laenge=None):
    if anzahl and kategorie in anzahl:
        return max(0, min(int(anzahl[kategorie]), ANZAHL_HOECHSTENS))
    if kategorie == "autos":
        n = DICHTE_AUTOS[dichte]
        if strasse_laenge is not None:
            n = min(n, max(0, int(strasse_laenge // AUTO_ABSTAND_M)))
        return n
    n = int(round(flaeche / DICHTE_FLAECHE_M2[kategorie][dichte]))
    return max(1 if flaeche > 0 else 0, min(n, HOECHSTENS[kategorie]))


def _auf_seite(seite, lo, hi, gel_lo, gel_hi):
    """Abstand von der Hausseite bis zum Geländerand auf dieser Seite."""
    return {"s": lo[1] - gel_lo[1], "n": gel_hi[1] - hi[1],
            "w": lo[0] - gel_lo[0], "e": gel_hi[0] - hi[0]}[seite]


SEITEN = {"s": (0.0, -1.0), "n": (0.0, 1.0), "w": (-1.0, 0.0), "e": (1.0, 0.0)}
SEITE_WORT = {"s": "Südseite", "n": "Nordseite", "w": "Westseite", "e": "Ostseite"}


def _strasse_planen(haupt, gelaende_lo, gelaende_hi, kameras, hindernisse):
    """Ein Streifen am Geländerand auf der Seite der ersten Kamera — oder ``(None, satz)``."""
    (x0, y0), (x1, y1) = haupt
    mitte = ((x0 + x1) / 2, (y0 + y1) / 2)
    richtung = (0.0, -1.0)
    if kameras:
        auge = kameras[0]["auge"]
        richtung = (auge[0] - mitte[0], auge[1] - mitte[1])
    reihenfolge = sorted(SEITEN, key=lambda s: -(SEITEN[s][0] * richtung[0]
                                                  + SEITEN[s][1] * richtung[1]))
    for seite in reihenfolge:
        frei = _auf_seite(seite, (x0, y0), (x1, y1), gelaende_lo, gelaende_hi)
        breite = min(STRASSE_BREITE_M, frei - ABSTAND_HAUS_M - TROTTOIR_M - 0.3)
        if breite < STRASSE_BREITE_MIN_M:
            continue
        rand = 0.3
        if seite == "s":
            ecken = ((gelaende_lo[0], gelaende_lo[1] + rand),
                     (gelaende_hi[0], gelaende_lo[1] + rand + breite))
        elif seite == "n":
            ecken = ((gelaende_lo[0], gelaende_hi[1] - rand - breite),
                     (gelaende_hi[0], gelaende_hi[1] - rand))
        elif seite == "w":
            ecken = ((gelaende_lo[0] + rand, gelaende_lo[1]),
                     (gelaende_lo[0] + rand + breite, gelaende_hi[1]))
        else:
            ecken = ((gelaende_hi[0] - rand - breite, gelaende_lo[1]),
                     (gelaende_hi[0] - rand, gelaende_hi[1]))
        if any(_ueberlappt(ecken, h, rand=ABSTAND_HAUS_M) for h in hindernisse):
            continue
        achse = "x" if seite in ("s", "n") else "y"
        laenge = (ecken[1][0] - ecken[0][0]) if achse == "x" else (ecken[1][1] - ecken[0][1])
        return {"box": [list(ecken[0]), list(ecken[1])], "seite": seite, "achse": achse,
                "breite_m": round(breite, 2), "laenge_m": round(laenge, 2),
                "aus_modell": None}, None
    return None, ("Keine Strasse: Zwischen Haus und Geländerand ist auf keiner Seite Platz für "
                  f"einen Streifen von mindestens {STRASSE_BREITE_MIN_M:g} m (dazu "
                  f"{ABSTAND_HAUS_M:g} m Abstand und ein Trottoir).")


def _ueberlappt(a, b, rand=0.0) -> bool:
    (ax0, ay0), (ax1, ay1) = a
    (bx0, by0), (bx1, by1) = b
    return not (ax1 + rand <= bx0 or bx1 + rand <= ax0 or ay1 + rand <= by0 or by1 + rand <= ay0)


# ------------------------------------------------------------ Bildrahmen (Sichtpyramide)
#
# ERGEBNIS auf-20261024-358: Das Auto stand am linken Bildrand angeschnitten. Der Plan kannte von
# einer Kamera nur das Auge (für den Sichtkegel auf das Haus), nicht ihren Bildrahmen. Jetzt rechnet
# er mit derselben Lochkamera wie Blender (Sensor 36 mm auf der längeren Seite, Shift senkrecht):
# Ein Auto steht entweder GANZ im Bild einer Kamera und in keiner angeschnitten — oder es fällt weg,
# mit Satz.

#: So weit innen muss ein Auto im Bild stehen (Anteil des halben Bildwinkels) — derselbe Rand wie
#: bei der Rahmung (``kameras.BILDRAND``).
BILD_RAND = 0.92
#: Breite eines Autos als Anteil seiner Länge, und seine Höhe — für die acht Ecken im Bildtest.
AUTO_BREITE_ANTEIL = 0.42
AUTO_HOEHE_M = 1.6
#: Seitenverhältnis, wenn eine Kamera keines nennt (wie ``kameras.kamerasatz``).
SEITENVERHAELTNIS_VORGABE = 16 / 9
SENSOR_MM = 36.0

# ------------------------------------------------------------ Situationsmodell (Grundriss-Cluster)
#
# ERGEBNIS auf-20261024-358, Wettbewerbsmodell: 0 Bäume, ohne Grund. Als «Haus» galt die Box ALLER
# Platten — sie deckt fast die ganze Anlage, und der Sichtkegel auf sie das übrige. Im
# Situationsmodell wird darum um die einzelnen BAUTEN geplant (Bauteile, die sich im Grundriss
# berühren, sind ein Bau) und nur dort, wo die bestellte Kamera hinsieht.

#: Bauteile gehören zu einem Bau, wenn sich ihre Grundrisse wirklich ÜBERLAPPEN (Geschosse übereinander) —
#: Berühren genügt nicht. ERGEBNIS auf-20261024-359: Mit «berühren bis 1,5 m» verschmolzen die 2-m-Platten des
#: Wettbewerbsmodells zu 3 «Bauten», der grösste rund 280 000 m² — fast die ganze Anlage, und im Bild blieb 0 m²
#: frei. Negativ heisst: so viel müssen sie sich überlappen.
CLUSTER_LUECKE_M = -0.01
#: Ein Grundriss-Cluster, der weniger hoch ist, ist ein Belag (Platz, Weg), kein Bau.
BAU_MIN_HOEHE_M = 1.0
#: Grösser als das ist kein Bau, sondern Boden (eine Platte, auf der die Anlage steht) — Ergebnis 359.
#: Bewusst EINE Grenze nach Fläche, nicht zusätzlich «flach»: Die Bauten des Wettbewerbsmodells SIND 2 m flache
#: Grundrissplatten, und ein Hauptbau mit Innenhof hat leicht 10 000 m² Box — er muss ein Bau bleiben.
BAU_MAX_FLAECHE_M2 = 20_000.0
#: Versuche je Stück im Situationsmodell — dort liegt zwischen vielen Bauten weniger frei.
VERSUCHE_SITUATION = 300
#: Abstand zu einem Belag (nichts steht auf ihm, aber dicht daneben).
ABSTAND_BELAG_M = 0.5
#: So nah (Rand zu Rand) an einem Bau im Bild stellt der Plan im Situationsmodell.
NAEHE_BAU_M = 30.0
#: DER UMKREIS UM DEN HAUPTBAU (Entscheid 150, Owner über die Zentrale, 24.10.2026, nach dem Bild 360 b1):
#: Im Situationsmodell stehen Bäume, Büsche und Autos zuerst um den Bau, den die Kamera zeigt (der
#: grösste Bau im Bild) — bis zu seinem Grundriss plus diesem Rand: ein Viertel seiner längeren Seite,
#: mindestens :data:`UMKREIS_HAUPTBAU_MIN_M`, höchstens :data:`NAEHE_BAU_M` (die 30-m-Regel bleibt).
#: Erst wenn dort kein Platz mehr ist, kommt der Rest zu den anderen Bauten im Bild.
UMKREIS_HAUPTBAU_ANTEIL = 0.25
#: ERGEBNIS auf-20261024-363: Mit 12 m (unsere Zahl, nicht die des Owners) lag der ganze Umkreis um den Bau mit
#: Innenhof (1 694 m²) auf den 2-m-Platten daneben. «Um den Bau, den die Kamera zeigt» heisst bei einem kleinen
#: Bau mindestens so viel — höchstens weiter die 30 m.
UMKREIS_HAUPTBAU_MIN_M = 25.0
#: FLACHE TEILE IM UMKREIS (Ergebnis 363): Teile, die nicht zum Hauptbau gehören und höchstens so hoch sind (die
#: 2-m-Grundriss- und Belagsplatten des Wettbewerbsmodells). ENTSCHEID 152 (Owner über die Zentrale, 25.10.2026;
#: ersetzt den Plattenschritt von 0.3.66): Die Platten sind gemischt — Beläge und Grundrisse —, und welche welche
#: ist, weiss niemand. Darum steht auf ihnen NIE etwas; sie halten ihren Abstand wie jeder Bau. Gezählt werden sie
#: nur noch für den Plan (``flache_teile_im_umkreis``, ``sperren[].flach``).
FLACH_MAX_M = 3.0
#: WAS AUF EINER PLATTE STEHT (A0301, 10.11.2026): Ein Teil «steht auf» einem grösseren, wenn mindestens dieser
#: Anteil seines Grundrisses in dessen Grundriss liegt. Haben beide dieselbe Unter- und Oberkante, gilt das erst,
#: wenn es ganz darin liegt. Ein Flügel, der aus dem Nachbarflügel herausragt, steht nicht
#: auf ihm: er durchdringt ihn, und das bindet auch in einem zu grossen Haufen (:func:`grundriss_cluster`). Was
#: steht, bindet dort nicht (wie vor A0301). UNSERE ZAHL, am echten Modell nicht geeicht.
TRAEGER_ANTEIL = 0.9
#: DER STOSS ZWEIER FLÜGEL (A0301, Runde 2): In einem zu grossen Haufen gelten zwei Teile nur dann als Flügel eines
#: Baus, wenn sie mindestens so tief ineinander stecken. Eine Mauer oder zwei Wände, die wenige Zentimeter
#: ineinander stecken, machen aus zwei Häusern keines. UNSERE ZAHL, am echten Modell nicht geeicht.
FLUEGEL_TIEFE_MIN_M = 0.5
#: DER BEWEIS EINES STOSSES (A0301, Runde 2): Eine Box ist nur der achsparallele Hüllquader ihres Teils. Steht das
#: Teil schräg, ist es ein kleineres, gedrehtes Rechteck darin, und zwei getrennte schräge Nachbarn können Boxen
#: haben, die ineinander stecken wie zwei Flügel. Solange der Aufrufer nichts Genaueres sagt
#: (:func:`grundriss_cluster`: ``grundrisse``, ``boxen_genau``), gilt ein Stoss darum nur als bewiesen, wenn sich die
#: zwei Teile bei JEDER denkbaren Schrägstellung (jedes für sich) mindestens :data:`FLUEGEL_TIEFE_MIN_M` tief
#: durchdringen. «Denkbar»: das gedrehte Rechteck füllt die Box aus und ist in beiden Richtungen mindestens so
#: dick wie hier (dünner ist eine Mauer, kein Bauteil; mit 3 m hielte auch ein H, aber ein schräger Schopf von 2 m
#: Dicke wäre nicht mehr geschützt: Gegenprobe 4). Geprüft wird die Box selbst und in :data:`DREH_STUFEN` Stufen der
#: Dicke (von der Mindestdicke bis zur Box) die zugehörige Drehung; weil zwischen zwei Stufen ein etwas knapperer
#: Fall liegen kann, muss die Durchdringung an den Stufen um :data:`BEWEIS_SICHERHEIT_M` tiefer sein. UNSERE
#: ZAHLEN, am echten Modell nicht geeicht.
#: RUNDE 3 (11.11.2026, Gegenlesen Runde 2): Die Annahme «das Teil füllt seine Box als Rechteck» hält nicht. Ein Bau,
#: der als EIN Netz kommt (U, L, T, Z, in Stadtmodellen üblich), füllt seinen Hüllquader nicht; ein Nachbar im Hof
#: oder im Winkel durchdringt dann jedes gedachte Rechteck und galt als bewiesener Stoss. Seither gilt ohne
#: Grundriss (und ohne ``boxen_genau``) KEIN Stoss mehr als bewiesen; die Vorgabe gruppiert im zu grossen Haufen wie
#: die Basis und meldet ``mehrdeutig``. Bewiesen wird nur noch am echten Grundriss, den der Aufrufer mitgibt
#: (:func:`lies_glb_umfeld` liest ihn aus den Dreiecken je Knoten, :mod:`aiimaging.grundriss`). Die drei Zahlen
#: bleiben für :func:`_drehlesarten` stehen, das Produkt fragt sie nicht mehr.
BAUTEIL_MIN_DICKE_M = 1.0
DREH_STUFEN = 12
BEWEIS_SICHERHEIT_M = 0.25
#: WORAUF EIN STÜCK STEHT (Ergebnis 364: Satz und Verteilung nannten 17 «auf flachen Platten», das Feld
#: ``auf_platte`` stand bei 26 von 27 — es zählte auch die grossen Bodenplatten). Ein Feld, ein Wortschatz:
#: ``standflaeche`` je Stück im Situationsmodell — das Gelände oder eine grosse Bodenplatte (über
#: :data:`BAU_MAX_FLAECHE_M2`, zählt wie Gelände). ``auf_platte`` bleibt für den Runner (er nimmt dann z des Plans)
#: und ist genau dann wahr, wenn ``standflaeche`` «bodenplatte» ist.
STANDFLAECHEN = ("gelaende", "bodenplatte")
#: Am einzelnen Haus dazu der erweiterte Boden (Mac 0.3.67, :data:`BODEN_ERWEITERT_M`): ``wiese_erweitert``, mit
#: ``auf_platte`` (der Runner nimmt z des Plans, die Höhe des Rings).
STANDFLAECHE_ERWEITERT = "wiese_erweitert"
#: DER ÜBERLAUF (Ergebnis 363: 27 Stücke streuten wieder über die ganze Ansicht): Was im Umkreis keinen Platz
#: findet, geht nur zu den so vielen nächsten Bauten neben dem Hauptbau — und höchstens dieser Anteil des
#: Ziels; der Rest wird nicht gestellt, damit die übrige Anlage ruhig bleibt.
UEBERLAUF_NACHBARN = 3
UEBERLAUF_ANTEIL = 1.0 / 3.0
#: So viele Teile, die den Umkreis sperren, nennt der Plan (``hauptbau.sperren``).
SPERREN_HOECHSTENS = 5
#: So nah (Rand zu Rand) am Haus parkiert der Plan ein Auto, das auf der Strasse nicht ganz ins Bild passt.
NAEHE_HAUS_PARK_M = 15.0
#: Wie weit ein Strahl über dem Horizont am Boden gezählt wird (Sichtfläche einer flachen Kamera).
SICHT_WEIT_M = 2000.0

#: Warum ein Stück nicht gestellt wurde — je Grund ein Satzteil (für 0 oder zu wenige).
GRUENDE = {
    "rand": "im Umkreis um das Haus ist kein freies Gelände mehr",
    "kein_gelaende": "dort, wo Platz wäre, liegt kein Gelände",
    "haus": "überall wäre es näher als {abstand:g} m am Haus",
    "umfeld": "dort steht schon Umfeld aus dem Modell",
    "kegel": "der freie Platz liegt im Blick der Kamera auf das Haus",
    "strasse": "dort liegt die Strasse",
    "belegt": "der Platz ist von anderen Stücken belegt",
    "angeschnitten": "jedes wäre am Bildrand angeschnitten",
    "ausser_sicht": "der freie Platz liegt ausserhalb des Bildes",
    "fern": "nahe bei den Bauten im Bild ist kein Platz frei",
    "kein_bau": "im Bild der Kamera steht kein Bau, und gestellt wird nur nahe bei Bauten",
    "abstand_autos": "die Autos stünden zu dicht hintereinander",
    "verdeckt": "der freie Platz im Bild liegt hinter dem Haus",
    "rand_situation": "dort endet das Gelände im Bild",
    "haus_situation": "überall wäre es näher als {abstand:g} m an einem Bau",
    "kante": "dort stünde es über einer Plattenkante",
}


def kamera_rahmen(kamera: dict, *, seitenverhaeltnis: float | None = None) -> dict | None:
    """Der Bildrahmen einer Kamera ``{kuerzel, auge, blick_auf, brennweite_mm?, shift_y? | shift_mm?,
    seitenverhaeltnis?}`` — oder ``None`` ohne Blickziel (dann gibt es keinen Rahmen zu prüfen).

    Dieselbe Lochkamera wie in Blender: Sensor 36 mm auf der längeren Bildseite, ``shift_y`` in
    Einheiten davon (``kameras.blender_shift_y``).
    """
    auge, blick = kamera.get("auge"), kamera.get("blick_auf")
    if auge is None or blick is None:
        return None
    try:
        a = tuple(float(v) for v in auge)
        b = tuple(float(v) for v in blick)
    except (TypeError, ValueError):
        return None
    vorw = (b[0] - a[0], b[1] - a[1], b[2] - a[2])
    n = math.sqrt(sum(v * v for v in vorw))
    if n < 1e-9:
        return None
    vorw = tuple(v / n for v in vorw)
    rechts = (vorw[1], -vorw[0], 0.0)                      # vorw × (0,0,1)
    nr = math.hypot(rechts[0], rechts[1])
    if nr < 1e-9:
        return None                                        # senkrecht: oben unbestimmt
    rechts = (rechts[0] / nr, rechts[1] / nr, 0.0)
    oben = (rechts[1] * vorw[2] - rechts[2] * vorw[1], rechts[2] * vorw[0] - rechts[0] * vorw[2],
            rechts[0] * vorw[1] - rechts[1] * vorw[0])
    f = float(kamera.get("brennweite_mm") or 35.0)
    sv = float(kamera.get("seitenverhaeltnis") or seitenverhaeltnis or SEITENVERHAELTNIS_VORGABE)
    halb = SENSOR_MM / (2.0 * f)
    th, tv = (halb, halb / sv) if sv >= 1.0 else (halb * sv, halb)
    if kamera.get("shift_mm") is not None:
        s = float(kamera["shift_mm"]) / f
    else:
        s = float(kamera.get("shift_y") or 0.0) * SENSOR_MM / f
    return {"kuerzel": kamera.get("kuerzel"), "auge": a, "vorw": vorw, "rechts": rechts,
            "oben": oben, "th": th, "tv": tv, "s": s}


def im_rahmen(rahmen: dict, punkt, *, rand: float = BILD_RAND) -> bool:
    """Liegt ``punkt`` (x, y, z) im Bild dieser Kamera, mit ``rand`` als Anteil des halben Winkels?"""
    a = rahmen["auge"]
    d = (punkt[0] - a[0], punkt[1] - a[1], punkt[2] - a[2])
    tiefe = sum(d[i] * rahmen["vorw"][i] for i in range(3))
    if tiefe <= 0.05:
        return False
    x = sum(d[i] * rahmen["rechts"][i] for i in range(3)) / tiefe
    y = sum(d[i] * rahmen["oben"][i] for i in range(3)) / tiefe
    return abs(x) <= rand * rahmen["th"] and abs(y - rahmen["s"]) <= rand * rahmen["tv"]


def _auto_ecken(x, y, z, drehung_grad, laenge):
    """Die acht Ecken eines Autos — lange Achse in Blender längs y, gedreht um ``drehung_grad``."""
    w = laenge * AUTO_BREITE_ANTEIL
    c, s = math.cos(math.radians(drehung_grad)), math.sin(math.radians(drehung_grad))
    aus = []
    for lx in (-w / 2, w / 2):
        for ly in (-laenge / 2, laenge / 2):
            px, py = x + lx * c - ly * s, y + lx * s + ly * c
            aus.extend([(px, py, z), (px, py, z + AUTO_HOEHE_M)])
    return aus


def _strecke_schneidet_box(a, b, box) -> bool:
    """Schneidet die Strecke a→b (Grundriss) die Box? (Liang–Barsky)"""
    (x0, y0), (x1, y1) = box
    t0, t1 = 0.0, 1.0
    dx, dy = b[0] - a[0], b[1] - a[1]
    for p, q in ((-dx, a[0] - x0), (dx, x1 - a[0]), (-dy, a[1] - y0), (dy, y1 - a[1])):
        if abs(p) < 1e-12:
            if q < 0:
                return False
            continue
        t = q / p
        if p < 0:
            t0 = max(t0, t)
        else:
            t1 = min(t1, t)
        if t0 > t1:
            return False
    return True


def lage_im_bild(rahmen_liste, ecken, *, verdeckt_durch=None) -> str:
    """``"ganz"`` (in mindestens einem Bild ganz und nicht hinter ``verdeckt_durch``, in keinem
    angeschnitten), ``"angeschnitten"`` (in einem Bild nur zum Teil), ``"verdeckt"`` (ganz im Bild,
    aber hinter dem Haus) oder ``"aussen"`` (in keinem Bild)."""
    ganz = verdeckt = False
    mitte = (sum(p[0] for p in ecken) / len(ecken), sum(p[1] for p in ecken) / len(ecken))
    for r in rahmen_liste:
        drin = sum(1 for p in ecken if im_rahmen(r, p))
        if 0 < drin < len(ecken):
            return "angeschnitten"
        if drin == len(ecken):
            if verdeckt_durch is not None and _strecke_schneidet_box(r["auge"], mitte, verdeckt_durch):
                verdeckt = True
            else:
                ganz = True
    return "ganz" if ganz else ("verdeckt" if verdeckt else "aussen")


def _bodenflaeche(rahmen: dict, boden_z: float) -> list[tuple[float, float]] | None:
    """Was die Kamera am Boden ``z = boden_z`` sieht: die vier Bildecken auf den Boden geworfen
    (über dem Horizont bis :data:`SICHT_WEIT_M`). ``None``, wenn die Kamera unter dem Boden steht."""
    a = rahmen["auge"]
    if a[2] <= boden_z:
        return None
    punkte = []
    for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
        d = tuple(rahmen["vorw"][i] + sx * rahmen["th"] * rahmen["rechts"][i]
                  + (rahmen["s"] + sy * rahmen["tv"]) * rahmen["oben"][i] for i in range(3))
        if d[2] < -1e-9:
            t = (boden_z - a[2]) / d[2]
            p = (a[0] + t * d[0], a[1] + t * d[1])
            if math.hypot(p[0] - a[0], p[1] - a[1]) <= SICHT_WEIT_M:
                punkte.append(p)
                continue
        n = math.hypot(d[0], d[1]) or 1e-9
        punkte.append((a[0] + d[0] / n * SICHT_WEIT_M, a[1] + d[1] / n * SICHT_WEIT_M))
    return _konvexe_huelle(punkte)


def _polygon_flaeche(poly) -> float:
    return abs(sum([poly[i - 1][0] * poly[i][1] - poly[i][0] * poly[i - 1][1]
                    for i in range(len(poly))])) / 2.0 if len(poly) >= 3 else 0.0


def _clip_rechteck(poly, lo, hi):
    """Ein konvexes Polygon auf ein Rechteck beschnitten (Sutherland–Hodgman)."""
    def schnitt(p, q, achse, wert):
        t = (wert - p[achse]) / ((q[achse] - p[achse]) or 1e-12)
        return (p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1]))
    aus = list(poly)
    for achse, wert, innen in ((0, lo[0], lambda p: p[0] >= lo[0]), (0, hi[0], lambda p: p[0] <= hi[0]),
                               (1, lo[1], lambda p: p[1] >= lo[1]), (1, hi[1], lambda p: p[1] <= hi[1])):
        ein, aus = aus, []
        for i, q in enumerate(ein):
            p = ein[i - 1]
            if innen(q):
                if not innen(p):
                    aus.append(schnitt(p, q, achse, wert))
                aus.append(q)
            elif innen(p):
                aus.append(schnitt(p, q, achse, wert))
        if not aus:
            break
    return aus


def _art_des_clusters(hoehe: float, flaeche: float, bau_min_hoehe_m: float) -> str:
    """``"bau"``, ``"belag"`` (flacher als ``bau_min_hoehe_m``) oder ``"boden"`` (unplausibel gross für
    einen Bau: über :data:`BAU_MAX_FLAECHE_M2`)."""
    if flaeche > BAU_MAX_FLAECHE_M2:
        return "boden"
    return "bau" if hoehe >= bau_min_hoehe_m else "belag"


def _schnittflaeche(a, b) -> float:
    """Fläche, die zwei Grundriss-Boxen gemeinsam haben (0, wenn keine)."""
    (ax0, ay0), (ax1, ay1) = a
    (bx0, by0), (bx1, by1) = b
    return max(0.0, min(ax1, bx1) - max(ax0, bx0)) * max(0.0, min(ay1, by1) - max(ay0, by0))


def _schnitt_konvex(a, b) -> list:
    """Der Schnitt zweier konvexer Vielecke (beide gegen den Uhrzeigersinn), wieder ein konvexes Vieleck
    (Verfahren nach Sutherland und Hodgman); leer, wenn sie sich nicht schneiden. Je Kante von ``b`` wird die Seite
    jeder Ecke einmal gerechnet; liegt alles innen, bleibt das Vieleck, liegt alles aussen, ist der Schnitt leer
    (Laufzeit bei 5000 gedrehten Teilen, A0301 Runde 3). A0327: dieselbe Rechnung in derselben Reihenfolge, nur
    ohne Hilfslisten und Aufrufe je Ecke (das Ergebnis ist Ecke für Ecke dasselbe)."""
    aus = list(a)
    if not aus or not b:
        return aus
    px, py = b[-1]
    erste = True
    for qx, qy in b:
        ex, ey = qx - px, qy - py
        ein = aus
        seiten = [ex * (y - py) - ey * (x - px) for x, y in ein]
        if min(seiten) >= 0:
            px, py, erste = qx, qy, False
            continue                                       # ganz innen: unverändert
        if max(seiten) < 0:
            return []                                      # ganz aussen
        if erste:                                          # trennt eine Kante von a? (dann leer, ohne zu schneiden)
            rx, ry = a[-1]
            for sx, sy in a:
                fx, fy = sx - rx, sy - ry
                for x, y in b:
                    if fx * (y - ry) - fy * (x - rx) >= 0:
                        break
                else:
                    return []
                rx, ry = sx, sy
            erste = False
        aus = []
        (ux, uy), su = ein[-1], seiten[-1]
        ui = su >= 0
        for (vx, vy), sv in zip(ein, seiten):
            vi = sv >= 0
            if ui != vi:
                w = su / (su - sv)
                aus.append((ux + w * (vx - ux), uy + w * (vy - uy)))
            if vi:
                aus.append((vx, vy))
            ux, uy, su, ui = vx, vy, sv, vi
        px, py = qx, qy
    return aus


def _drehlesarten(box, dicke_min: float) -> list:
    """Alle Rechtecke, deren achsparalleler Hüllquader ``box`` ist: die Box selbst und gedrehte Rechtecke, die
    in beiden Richtungen mindestens ``dicke_min`` messen. Abgetastet nach der Dicke (von ``dicke_min`` bis zur
    Box in :data:`DREH_STUFEN` Stufen), je in beiden Drehsinnen. Je Rechteck ``(mx, my, ux, uy, halbe Länge, halbe Breite)`` mit der Längsrichtung ``(ux, uy)``."""
    (x0, y0), (x1, y1) = box
    breite, tiefe = x1 - x0, y1 - y0
    mx, my = (x0 + x1) / 2, (y0 + y1) / 2
    aus = []

    def seiten(lang, kurz, winkel):
        """Das Rechteck mit Hülle ``lang`` × ``kurz``, um ``winkel`` (0 bis 45 Grad) gedreht: (Länge, Dicke)."""
        c, s = math.cos(winkel), math.sin(winkel)
        det = c * c - s * s
        return ((lang * c - kurz * s) / det, (kurz * c - lang * s) / det) if det > 1e-12 else (0.0, -1.0)
    # Die lange Seite des Rechtecks liegt längs der langen Seite der Box, um bis zu 45 Grad verdreht. Seine Dicke
    # sinkt mit dem Winkel: von ``kurz`` (0 Grad) bis null (oder beim Quadrat bis zur halben Diagonale).
    for lang, kurz, quer in ((max(breite, tiefe), min(breite, tiefe), tiefe > breite),):
        schritt = max((kurz - dicke_min) / DREH_STUFEN, 1e-3)
        dicke = dicke_min                                  # die dünnsten zuerst: dort liegt meist der Gegenbeweis
        while dicke < kurz - 1e-9:
            if lang - kurz > 1e-6 or dicke > lang / math.sqrt(2.0):
                lo, hi = 0.0, math.pi / 4
                for _ in range(60):
                    mitte = (lo + hi) / 2
                    if seiten(lang, kurz, mitte)[1] >= dicke:
                        lo = mitte
                    else:
                        hi = mitte
                laenge, winkel = seiten(lang, kurz, lo)[0], lo
            else:                                          # Quadrat: bei 45 Grad jede Aufteilung der Diagonale
                laenge, winkel = lang * math.sqrt(2.0) - dicke, math.pi / 4
            if laenge >= dicke_min and winkel > 1e-9:
                for sinn in (1.0, -1.0):
                    w = sinn * winkel + (math.pi / 2 if quer else 0.0)
                    aus.append((mx, my, math.cos(w), math.sin(w), laenge / 2, dicke / 2))
            dicke += schritt
    aus.append((mx, my, 1.0, 0.0, breite / 2, tiefe / 2))
    return aus


def _eindringtiefe(a, b) -> float:
    """Wie tief zwei gedrehte Rechteck (:func:`_drehlesarten`) ineinander stecken (Trennachsen); null oder
    negativ, wenn sie sich nicht durchdringen."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    tiefe = float("inf")
    for ux, uy in ((a[2], a[3]), (-a[3], a[2]), (b[2], b[3]), (-b[3], b[2])):
        ra = a[4] * abs(ux * a[2] + uy * a[3]) + a[5] * abs(uy * a[2] - ux * a[3])
        rb = b[4] * abs(ux * b[2] + uy * b[3]) + b[5] * abs(uy * b[2] - ux * b[3])
        tiefe = min(tiefe, ra + rb - abs(dx * ux + dy * uy))
    return tiefe


def _mindestbreite(poly) -> float:
    """Die kleinste Breite eines konvexen Vielecks (der schmalste Streifen, in den es passt)."""
    breite = float("inf")
    for k in range(len(poly)):
        (px, py), (qx, qy) = poly[k - 1], poly[k]
        ex, ey = qx - px, qy - py
        laenge = math.hypot(ex, ey)
        if laenge > 1e-9:
            weit = 0.0
            for rx, ry in poly:
                d = abs(ex * (ry - py) - ey * (rx - px))
                if d > weit:
                    weit = d
            if weit / laenge < breite:
                breite = weit / laenge
    return breite if breite < float("inf") else 0.0


def _grundriss_stuecke(roh) -> list | None:
    """Ein Grundriss, wie ihn der Aufrufer mitgibt (ein konvexes Vieleck oder eine Liste konvexer Stücke), als
    Liste von Stücken gegen den Uhrzeigersinn. Stücke ohne Fläche (Punkt, Strecke) fallen weg; bleibt keines,
    ``None`` (dann gilt die Box)."""
    roh = list(roh)
    if not roh:
        return None
    if isinstance(roh[0][0], (int, float)):                # ein einzelnes Vieleck
        roh = [roh]
    aus = []
    for teil in roh:
        q = [(float(e[0]), float(e[1])) for e in teil]
        umlauf = sum(q[k - 1][0] * q[k][1] - q[k][0] * q[k - 1][1] for k in range(len(q)))
        if abs(umlauf) < 1e-6:
            continue                                       # entartet: sagt nichts
        if umlauf < 0:
            q.reverse()
        aus.append(q)
    return aus or None

def grundriss_cluster(boxen, *, luecke_m: float = CLUSTER_LUECKE_M,
                      bau_min_hoehe_m: float = BAU_MIN_HOEHE_M, grundrisse=None,
                      boxen_genau: bool = False) -> list[dict]:
    """Bauteile zu Bauten zusammenfassen: Boxen, deren Grundrisse sich überlappen (``luecke_m``
    negativ: um mindestens so viel; positiv: berühren bis auf so viel), sind ein Bau
    (Zusammenhangskomponenten). Je Cluster die Art (:func:`_art_des_clusters`): Bau, Belag oder
    Boden.

    **Der zu grosse Haufen (A0301).** Wächst ein Cluster aus mehreren Teilen über
    :data:`BAU_MAX_FLAECHE_M2` (eine Geländeplatte unter der Anlage, eine Kette aus knapp überlappenden
    Platten), wurde er bis A0301 ganz in seine Stapel (gleicher Grundriss) zerlegt; ein Bau aus Flügeln
    (verschiedene Grundrisse) zerfiel so auf jeder Geländeplatte. Jetzt bleibt in einem solchen Haufen
    zusammen, was als **Flügel aneinander stösst**: zwei Teile, die mindestens
    :data:`FLUEGEL_TIEFE_MIN_M` tief ineinander stecken, beide mindestens ``bau_min_hoehe_m`` hoch (ihr
    Stapel), keines ein Boden (eigener Grundriss über :data:`BAU_MAX_FLAECHE_M2`), und
    (a) das kleinere steht nicht auf dem grösseren oder in ihm (:data:`TRAEGER_ANTEIL`; haben beide
    dieselbe Unter- und Oberkante, gilt das nur, wenn das kleinere ganz im grösseren liegt: ragt es
    heraus, ist es hineingeschoben),
    (b) das kleinere überragt eine grössere flache Platte (Stapel bis :data:`FLACH_MAX_M`) nicht um
    eine Bauhöhe (``bau_min_hoehe_m``),
    (c) der Stoss ist **bewiesen** (unten).
    Alles andere bindet im Haufen nicht, wie bisher: der Boden, ein Belag (Stapel unter
    ``bau_min_hoehe_m``), eine Platte gegenüber dem, was sie trägt, ein unbewiesener Stoss. Ist eine
    Flügelgruppe selbst noch zu gross, fällt sie wie bisher in Stapel. **Ausserhalb eines zu grossen
    Haufens ändert A0301 nichts.**

    **Wann ein Stoss bewiesen ist.** Eine Box ist der achsparallele Hüllquader ihres Teils. Steht ein
    Teil schräg, ist sie grösser als sein Grundriss, und die Hüllquader zweier getrennter schräger
    Nachbarn können ineinander stecken wie zwei Flügel. Drei Stufen, je nachdem, was der Aufrufer weiss:

    1. *Nichts (die Vorgabe).* Ein Teil muss seine Box nicht ausfüllen: Es kann schräg stehen oder
       selbst ein L, U, T oder Z sein (ein Netz je Gebäude), und ein Nachbar kann im leeren Teil seiner
       Box sitzen. Darum gilt ein Stoss ohne Grundriss **nie** als bewiesen (Runde 3): Im zu grossen
       Haufen bleibt getrennt wie an der Basis, was nicht denselben Stapel hat, mit Vermerk.
    2. *``boxen_genau=True``:* Das Modell ist achsparallel, jede Box ist ihr Grundriss. Dann ist jeder
       Stoss echt.
    3. *``grundrisse``:* je Box ``None`` oder ihr echter Grundriss: ein konvexes Vieleck ``[(x, y), …]``
       oder eine Liste konvexer Stücke ``[[(x, y), …], …]``, die sich nicht überlappen (so kommt ein
       U oder L als ein Netz; :func:`aiimaging.grundriss.aus_dreiecken`). Ein Stück ohne Fläche fällt
       weg; bleibt keines, zählt es wie ``None``. Zwischen zwei Teilen mit Grundriss zählt eine
       Überlappung nur, wenn sich die Grundrisse wirklich schneiden, und der Stoss wird am echten
       Schnitt gemessen (am breitesten Schnitt zweier Stücke). Ein Teil ohne Grundriss beweist nichts
       (Stufe 1), ausser mit Stufe 2.

    **Nicht entscheidbar (A0301, Runde 2).** Zwei Häuser auf einer gemeinsamen Platte und zwei Teile
    eines Hauses auf seiner Bodenplatte sind dieselben Körper; zwei Boxen, die ineinander stecken,
    können zwei Flügel sein oder zwei schräge Nachbarn. Die Funktion rät dort nicht: Sie gruppiert wie
    bisher (ohne zu grossen Haufen ein Cluster, im Haufen getrennt) und setzt den Vermerk
    ``mehrdeutig``. Der Vermerk steht, wenn Teile (ohne Boden) über Überlappungen zusammenhängen, aber
    mehr als eine Flügelgruppe bilden. Ohne Vermerk ändert eine Geländeplatte unter der Anlage nichts an
    der Gruppe. ``andere_lesart`` nennt die Gruppierung, die in der anderen Umgebung herauskäme: frei
    die Flügelgruppen, im Haufen alle zusammenhängenden Teile als ein Cluster (dort teilen sich die
    Gruppen dieselbe Liste; nicht verändern).

    **Laufzeit (A0327).** Bei 5000 dicht gedrängten, lauter gedrehten Teilen überlappen sich rund 82 000 Hüllpaare.
    Bis A0327 schnitt der Sweep jedes davon (1,2 bis 1,4 s); jetzt sammelt er nur die Paare, und der echte Schnitt
    wird erst gerechnet, wenn der Zusammenhang ein Paar braucht (rund ein Fünftel), immer in derselben Reihenfolge
    der Teile wie vorher. Die Breite eines Schnitts wird nur gegen Schwellen verglichen; liegt schon die untere
    Schranke Fläche durch Diagonale darüber, entfällt ihre genaue Rechnung. Das Ergebnis ist Teil für Teil dasselbe.

    Returns:
        ``[{box: ((x0,y0),(x1,y1)), hoehe_m, flaeche_m2, art, bau, teile: [index, …], mehrdeutig,
        andere_lesart: [[index, …], …]}, …]`` — die Bauten zuerst, je die grössten vorn.
    """
    b3 = []
    for b in boxen:
        lo, hi = b
        z0 = float(lo[2]) if len(lo) > 2 else 0.0
        z1 = float(hi[2]) if len(hi) > 2 else z0 + bau_min_hoehe_m
        b3.append(((float(lo[0]), float(lo[1]), z0), (float(hi[0]), float(hi[1]), z1)))
    n = len(b3)
    g2 = [((b[0][0], b[0][1]), (b[1][0], b[1][1])) for b in b3]
    poly: list = [None] * n                                # echte Grundrisse: konvexe Stücke, gegen den Uhrzeigersinn
    for i, p in enumerate(grundrisse or ()):
        if p is not None and i < n:
            poly[i] = _grundriss_stuecke(p)
    genau = [boxen_genau or poly[i] is not None for i in range(n)]

    stuecke_von: dict = {}

    def stuecke(i):
        """Die Stücke eines Teils, je mit Hüllquader und ob es ein achsparalleles Rechteck ist (dann rechnet
        :func:`schnitt` ohne Vieleckschnitt; Laufzeit bei 5000 Teilen)."""
        if i not in stuecke_von:
            aus = []
            for p in poly[i] or [[g2[i][0], (g2[i][1][0], g2[i][0][1]), g2[i][1], (g2[i][0][0], g2[i][1][1])]]:
                xs, ys = [q[0] for q in p], [q[1] for q in p]
                rechteck = len(p) == 4 and all(abs(p[k][0] - p[k - 1][0]) < 1e-9 or abs(p[k][1] - p[k - 1][1]) < 1e-9
                                               for k in range(4))
                aus.append((p, (min(xs), min(ys), max(xs), max(ys)), rechteck))
            stuecke_von[i] = aus
        return stuecke_von[i]
    schnitte: dict = {}
    # Die Breite eines Schnitts wird nur mit diesen Schwellen verglichen (Sweep unten, ``fluegel``, ``bewiesen``).
    # Liegt schon ihre untere Schranke Fläche / Diagonale des Hüllquaders darüber (ein konvexes Vieleck passt in
    # keinen schmaleren Streifen, als seine Fläche geteilt durch seinen Durchmesser), ist der genaue Wert für jeden
    # Vergleich gleichgültig, und die Schranke steht an seiner Stelle (A0327: spart die meisten Breitenrechnungen).
    breite_genug = max(-luecke_m, 0.0, FLUEGEL_TIEFE_MIN_M) * (1 + 1e-9) + 1e-12

    def breite_von(p, flaeche_p, x0, y0, x1, y1) -> float:
        """Die Mindestbreite des konvexen ``p`` (Fläche und Hüllquader bekannt), oder eine untere Schranke darüber,
        die grösser ist als jede Schwelle (siehe ``breite_genug``)."""
        schranke = flaeche_p / math.hypot(x1 - x0, y1 - y0) if x1 > x0 or y1 > y0 else 0.0
        return schranke if schranke > breite_genug else _mindestbreite(p)

    def schnitt(i, j):
        """Der echte Schnitt zweier Teile, von denen mindestens eines einen Grundriss mitbringt: (Fläche,
        Mindestbreite des breitesten Stückschnitts, über allen Schwellen nur als untere Schranke). Eine Box ohne
        Grundriss zählt als ihr Rechteck. Gerechnet wird immer in der Reihenfolge des Sweeps (das frühere Teil
        zuerst), wie bis A0327, als der Sweep jedes Paar schnitt: Dieselben Rundungen, dasselbe Ergebnis."""
        aus = schnitte.get((i, j))
        if aus is None:
            if rang[i] > rang[j]:
                i, j = j, i
            flaeche, breite = 0.0, 0.0
            for a, ka, ra in stuecke(i):
                for b, kb, rb in stuecke(j):
                    w, h = min(ka[2], kb[2]) - max(ka[0], kb[0]), min(ka[3], kb[3]) - max(ka[1], kb[1])
                    if w <= 0.0 or h <= 0.0:
                        continue                           # Hüllquader der Stücke getrennt: kein Schnitt
                    if ra and rb:                          # zwei achsparallele Rechtecke: der Schnitt ist eines
                        flaeche += w * h
                        breite = max(breite, min(w, h))
                        continue
                    if ra and ka[0] <= kb[0] and ka[1] <= kb[1] and kb[2] <= ka[2] and kb[3] <= ka[3]:
                        fb = _polygon_flaeche(b)           # b liegt ganz im Rechteck a (z. B. auf der Platte)
                        flaeche, breite = flaeche + fb, max(breite, breite_von(b, fb, *kb))
                        continue
                    if rb and kb[0] <= ka[0] and kb[1] <= ka[1] and ka[2] <= kb[2] and ka[3] <= kb[3]:
                        fa = _polygon_flaeche(a)
                        flaeche, breite = flaeche + fa, max(breite, breite_von(a, fa, *ka))
                        continue
                    s = _schnitt_konvex(a, b)
                    if len(s) >= 3:                        # der Schnitt liegt im Schnitt der Hüllquader (w x h)
                        fs = _polygon_flaeche(s)
                        flaeche += fs
                        schranke = fs / math.hypot(w, h)
                        breite = max(breite, schranke if schranke > breite_genug else _mindestbreite(s))
            aus = schnitte[(i, j)] = schnitte[(j, i)] = (flaeche, breite)
        return aus
    # Die Nachbarn eines Teils: alle, deren Box sich mit seiner überlappt, in der Reihenfolge des Sweeps. Ob sich bei
    # zwei Teilen mit Grundriss nur die Hüllquader überlappen (dann zählt das Paar nicht), prüft ``echt`` erst, wenn
    # der Zusammenhang danach fragt (A0327): Der Sweep fand bei 5000 dicht gedrängten, gedrehten Teilen 82 000 Paare
    # und schnitt jedes, der Zusammenhang braucht nur einen Bruchteil davon. Die Paare, die nicht zählen, überspringt
    # :func:`komponenten` an derselben Stelle, an der sie vorher fehlten; Reihenfolge und Ergebnis bleiben dieselben.
    nachbarn: list = [[] for _ in range(n)]
    reihen = sorted(range(n), key=lambda i: b3[i][0][0])
    rang = [0] * n
    for k, i in enumerate(reihen):
        rang[i] = k
    # Sweep über x, ohne Teillisten und Aufrufe je Paar (A0327: bei 5000 dicht gedrängten Teilen eine Million Paare):
    # Wie weit ein Teil reicht, sagt die Bisektion über die sortierten linken Kanten; die Überlappung der Boxen ist
    # dieselbe Rechnung wie :func:`_ueberlappt`, ausgeschrieben.
    links = [b3[i][0][0] for i in reihen]
    bx0, by0 = [g[0][0] for g in g2], [g[0][1] for g in g2]
    bx1, by1 = [g[1][0] for g in g2], [g[1][1] for g in g2]
    duenn = max(-luecke_m, 0.0)
    for k, i in enumerate(reihen):
        ax1, ay1 = bx1[i] + luecke_m, by1[i] + luecke_m
        ende = bisect.bisect_right(links, b3[i][1][0] + luecke_m, k + 1)
        for m in range(k + 1, ende):
            j = reihen[m]
            if ax1 <= bx0[j] or bx1[j] + luecke_m <= bx0[i] or ay1 <= by0[j] or by1[j] + luecke_m <= by0[i]:
                continue
            nachbarn[i].append(j)
            nachbarn[j].append(i)

    def echt(i, j) -> bool:
        """Zählt das Paar (Boxen überlappen sich)? Nicht, wenn beide genau sind, eines einen Grundriss hat und sich
        nur die Hüllquader überlappen (der Schnitt der Grundrisse höchstens ``-luecke_m`` breit)."""
        return not ((poly[i] is not None or poly[j] is not None) and genau[i] and genau[j]
                    and schnitt(i, j)[1] <= duenn)

    def komponenten(teile, kante=None) -> list:
        """Zusammenhang über die Überlappungen innerhalb ``teile``; ``kante(i, j)`` wählt, welche zählen."""
        drin, gesehen, aus = set(teile), set(), []
        for start in teile:
            if start in gesehen:
                continue
            gesehen.add(start)
            komp, rand = [], [start]
            while rand:
                i = rand.pop()
                komp.append(i)
                for j in nachbarn[i]:
                    if j in drin and j not in gesehen and echt(i, j) and (kante is None or kante(i, j)):
                        gesehen.add(j)
                        rand.append(j)
            aus.append(komp)
        return aus

    def eintrag(teile, lesart=None):
        lo = [min(b3[i][0][a] for i in teile) for a in range(3)]
        hi = [max(b3[i][1][a] for i in teile) for a in range(3)]
        hoehe = hi[2] - lo[2]
        flaeche_box = (hi[0] - lo[0]) * (hi[1] - lo[1])
        art = _art_des_clusters(hoehe, flaeche_box, bau_min_hoehe_m)
        return {"box": ((lo[0], lo[1]), (hi[0], hi[1])), "hoehe_m": round(hoehe, 2),
                "flaeche_m2": round(flaeche_box, 1), "art": art, "bau": art == "bau",
                "teile": sorted(teile), "mehrdeutig": lesart is not None,
                "andere_lesart": lesart if lesart is not None else []}

    def zu_gross(teile) -> bool:
        if len(teile) < 2:
            return False
        return round((max(g2[i][1][0] for i in teile) - min(g2[i][0][0] for i in teile))
                     * (max(g2[i][1][1] for i in teile) - min(g2[i][0][1] for i in teile)), 1) > BAU_MAX_FLAECHE_M2
    # Der Stapel eines Teils: alle Teile mit demselben Grundriss (auf 0,5 m), z. B. Geschossdecken.
    stapel_von = [tuple(round(b3[i][k][a] * 2) / 2 for k in (0, 1) for a in (0, 1)) for i in range(n)]
    stapel_z: dict = {}
    for i in range(n):
        z = stapel_z.setdefault(stapel_von[i], [b3[i][0][2], b3[i][1][2]])
        z[0], z[1] = min(z[0], b3[i][0][2]), max(z[1], b3[i][1][2])
    boden = [(g[1][0] - g[0][0]) * (g[1][1] - g[0][1]) > BAU_MAX_FLAECHE_M2 for g in g2]
    flaeche = [sum(_polygon_flaeche(s) for s in poly[i]) if poly[i]
               else (g2[i][1][0] - g2[i][0][0]) * (g2[i][1][1] - g2[i][0][1]) for i in range(n)]
    hoehe = [stapel_z[s][1] - stapel_z[s][0] for s in stapel_von]
    bauhoch = [h >= bau_min_hoehe_m for h in hoehe]
    flach = [h <= FLACH_MAX_M for h in hoehe]

    def bewiesen(i, j) -> bool:
        """Stecken die Teile wirklich mindestens ``FLUEGEL_TIEFE_MIN_M`` ineinander? Nur am echten Grundriss (oder
        mit ``boxen_genau``) zu beweisen; ein Teil ohne Grundriss muss seine Box nicht ausfüllen (Runde 3)."""
        return genau[i] and genau[j] and schnitt(i, j)[1] >= FLUEGEL_TIEFE_MIN_M

    def fluegel(i, j) -> bool:
        """Durchdringen sich ``i`` und ``j`` (sie überlappen sich) als Flügel eines Baus?"""
        if stapel_von[i] == stapel_von[j]:
            return True
        if boden[i] or boden[j] or not (bauhoch[i] and bauhoch[j]):
            return False
        eps = 0.01
        # Bei gleicher Fläche gilt das höhere als das kleinere (dann greift «überragt»), unabhängig von der Reihenfolge.
        klein, gross = (i, j) if (flaeche[i], -hoehe[i], g2[i]) <= (flaeche[j], -hoehe[j], g2[j]) else (j, i)
        if genau[i] and genau[j]:                          # echte Grundrisse: am echten Schnitt messen
            gemeinsam, breite = schnitt(i, j)
            if breite < FLUEGEL_TIEFE_MIN_M:
                return False
            ganz_drin = gemeinsam >= flaeche[klein] - eps * math.sqrt(flaeche[klein])
        else:
            (ax0, ay0), (ax1, ay1) = g2[i]
            (bx0, by0), (bx1, by1) = g2[j]
            if min(min(ax1, bx1) - max(ax0, bx0), min(ay1, by1) - max(ay0, by0)) < FLUEGEL_TIEFE_MIN_M:
                return False                               # Mauer, Wand an Wand: kein Stoss
            gemeinsam = _schnittflaeche(g2[i], g2[j])
            (kx0, ky0), (kx1, ky1) = g2[klein]
            (gx0, gy0), (gx1, gy1) = g2[gross]
            ganz_drin = kx0 >= gx0 - eps and kx1 <= gx1 + eps and ky0 >= gy0 - eps and ky1 <= gy1 + eps
        zk, zg = stapel_z[stapel_von[klein]], stapel_z[stapel_von[gross]]
        gleich_hoch = abs(zk[0] - zg[0]) <= eps and abs(zk[1] - zg[1]) <= eps
        if ganz_drin or (not gleich_hoch and gemeinsam >= TRAEGER_ANTEIL * flaeche[klein]):
            return False                                   # steht auf dem grösseren (oder liegt in ihm)
        # Überragt das kleinere eine grössere flache Platte um eine Bauhöhe, trägt sie es (Haus über dem Rand
        # eines Sockels oder einer Belagsplatte). Gleich hohe Platten und niedrigere Anbauten durchdringen sich.
        if flach[gross] and hoehe[klein] - hoehe[gross] >= bau_min_hoehe_m:
            return False
        return bewiesen(i, j)

    def ohne_boden(i, j) -> bool:
        return stapel_von[i] == stapel_von[j] or not (boden[i] or boden[j])

    def lesarten(teile) -> tuple:
        """``teile`` hängen ohne Boden zusammen. Ihre Flügelgruppen, und ob es mehr als eine gibt: dann
        entscheidet die Umgebung, nicht die Geometrie, ob sie ein Bau sind."""
        gruppen = komponenten(teile, fluegel)
        return gruppen, len(gruppen) > 1
    aus = []
    for haufen in komponenten(range(n)):
        if not zu_gross(haufen):                           # wie vor A0301: ein Cluster
            gruppen, offen = lesarten(haufen)
            aus.append(eintrag(haufen, sorted(sorted(g) for g in gruppen) if offen else None))
            continue
        for frei in komponenten(haufen, ohne_boden):       # was ohne den Boden zusammenhinge
            gruppen, offen = lesarten(frei)
            zusammen = [sorted(frei)] if offen else None   # eine Liste für alle Gruppen daraus, nicht je eine
            for gruppe in gruppen:
                if zu_gross(gruppe):                       # Kette aus Platten: wie bisher in Stapel
                    stapel: dict = {}
                    for i in gruppe:
                        stapel.setdefault(stapel_von[i], []).append(i)
                    teilgruppen = list(stapel.values())
                else:
                    teilgruppen = [gruppe]
                aus.extend(eintrag(t, zusammen) for t in teilgruppen)
    aus.sort(key=lambda c: (not c["bau"], -c["flaeche_m2"], c["box"]))
    return aus


def _hauptbau_am_ziel(bauten: list, kameras) -> tuple[dict, str]:
    """Der Hauptbau einer Vogelschau und wie er gewählt wurde (``"blickziel"``/``"groesster"``).

    Das Blickziel der ersten Kamera, die eines hat: der Bau, dessen Grundriss es enthält, sonst
    der mit dem kleinsten Abstand vom Ziel zu seinem Grundriss. ``bauten`` sind nach Fläche
    absteigend sortiert (:func:`grundriss_cluster`); ohne Blickziel gilt der erste.
    """
    ziel = next((k.get("blick_auf") for k in (kameras or ())
                 if isinstance(k, dict) and k.get("blick_auf") is not None), None)
    if ziel is None or len(ziel) < 2:
        return bauten[0], "groesster"
    zx, zy = float(ziel[0]), float(ziel[1])

    def abstand(c):
        (x0, y0), (x1, y1) = c["box"][0][:2], c["box"][1][:2]
        dx = max(x0 - zx, 0.0, zx - x1)
        dy = max(y0 - zy, 0.0, zy - y1)
        return math.hypot(dx, dy)
    return min(bauten, key=abstand), "blickziel"


def umkreis_hauptbau(box) -> float:
    """Der Rand um den Hauptbau (Entscheid 150), in m — mit der Grösse des Baus, in der 30-m-Regel."""
    (x0, y0), (x1, y1) = _box2(box)
    seite = max(x1 - x0, y1 - y0)
    return min(NAEHE_BAU_M, max(UMKREIS_HAUPTBAU_MIN_M, UMKREIS_HAUPTBAU_ANTEIL * seite))


def _abstand_boxen(a, b) -> float:
    """Rand-zu-Rand-Abstand zweier Grundriss-Boxen (0, wenn sie sich berühren oder überlappen)."""
    (ax0, ay0), (ax1, ay1) = _box2(a)
    (bx0, by0), (bx1, by1) = _box2(b)
    return math.hypot(max(bx0 - ax1, 0.0, ax0 - bx1), max(by0 - ay1, 0.0, ay0 - by1))


def _innen_mit_rand(x, y, poly, r) -> bool:
    return len(poly) >= 3 and _in_polygon(x, y, poly) and _abstand_polygon_rand(x, y, poly) >= r


def _abstand_polygon_rand(x, y, poly) -> float:
    return min(_abstand_strecke(x, y, poly[i], poly[(i + 1) % len(poly)]) for i in range(len(poly)))


def plane(*, gelaende: Gelaende, bauwerk_boxen, haupt_box, kameras=(), kategorien=(),
          dichte: str = DICHTE_VORGABE, seed: int = 0, anzahl=None, umfeld_boxen=(),
          strassen_boxen=(), assets_wahl=None, situation: bool = False,
          seitenverhaeltnis: float | None = None, bauwerk_grundrisse=None) -> dict:
    """Der Platzierungsplan — rein rechnend, mit ``seed`` Stück für Stück wiederholbar.

    Args:
        gelaende: :class:`Gelaende` (Weltkoordinaten, Z oben).
        bauwerk_boxen: Grundriss-Boxen aller Bauteile ``[((x0,y0),(x1,y1)) | (lo3, hi3), …]`` —
            nichts kommt hinein oder näher als :data:`ABSTAND_HAUS_M`.
        haupt_box: die Box des Hauses, auf die die Kameras schauen (Sichtkegel).
        kameras: ``[{kuerzel, auge: [x,y,z], blick_auf?, brennweite_mm?, shift_y?,
            seitenverhaeltnis?}, …]`` — die erste bestimmt die Strassenseite; mit ``blick_auf``
            prüft der Plan den Bildrahmen (Autos ganz im Bild oder gar nicht).
        umfeld_boxen: was schon als Umfeld im Modell steht (Bäume) — wird nicht überstellt.
        strassen_boxen: Strassen, die das Modell schon trägt — dann keine neue.
        assets_wahl: ``{kategorie: [asset_id, …]}`` — sonst die Vorgaben des Katalogs.
        situation: ein **Situationsmodell** (``kameras.ist_situationsmodell``): geplant wird um
            die einzelnen Bauten (:func:`grundriss_cluster`), nur in der Sichtfläche der Kameras,
            nahe bei den Bauten im Bild; das «Haus» des Sichtkegels ist der grösste Bau im Bild.
        bauwerk_grundrisse: je Box von ``bauwerk_boxen`` ihr echter Grundriss oder ``None``
            (:func:`lies_glb_umfeld`, :func:`grundriss_cluster` ``grundrisse``). Ohne ihn gilt im
            Situationsmodell kein Stoss zweier Teile als bewiesen (A0301, Runde 3).

    Returns:
        ``{schema, seed, dichte, kategorien, platzierungen, strasse, wiese, zaehlung, ziel,
        sichtkegel, saetze, gruende}``. Für jede Kategorie, die mit weniger als ihrem Ziel endet,
        steht ein Satz mit dem Grund in ``saetze``.
    """
    if dichte not in DICHTEN:
        raise UmfeldFehler(f"Dichte {dichte!r} unbekannt ({', '.join(DICHTEN)}).")
    kategorien = [k for k in KATEGORIEN if k in set(kategorien)]
    wahl = {}
    for kat in kategorien:
        ids = list((assets_wahl or {}).get(kat) or [e["id"] for e in vorgaben_der_kategorie(kat)])
        for kennung in ids:
            eintrag = asset(kennung)
            pruefe_lizenz(eintrag)
            if eintrag["kategorie"] != kat:
                raise UmfeldFehler(f"{kennung!r} gehört nicht zu {kat!r}.")
        wahl[kat] = ids
    plan = {"schema": PLAN_SCHEMA, "seed": int(seed), "dichte": dichte,
            "kategorien": kategorien, "platzierungen": [], "strasse": None, "wiese": None,
            "zaehlung": {}, "ziel": {}, "sichtkegel": [], "saetze": [], "gruende": {},
            "abstand_haus_m": ABSTAND_HAUS_M, "situation": bool(situation),
            # Mac-Befund 25.10.2026: stellt das Umfeld Bäume, blendet Blender die eigenen Bäume des Modells aus
            # (nur wenn wirklich CC0-Bäume stehen). Empfehlung, Owner kann widersprechen: MODELLBAEUME_AUSBLENDEN.
            "modellbaeume_ausblenden": bool(MODELLBAEUME_AUSBLENDEN and "baeume" in (kategorien or ()))}
    if not kategorien:
        plan["saetze"].append("Keine Kategorie gewählt — das Umfeld bleibt, wie es ist.")
        return plan
    if gelaende is None or gelaende.leer:
        plan["saetze"].append(
            "Das Modell hat kein Gelände — ohne Boden stellt Visbox keine Bäume, Büsche oder "
            "Autos in die Luft. Ein Gelände im Modell (Rolle «Boden» oder Name «Gelände») "
            "macht das Umfeld möglich.")
        return plan

    rng = random.Random(int(seed))
    roh_boxen = list(bauwerk_boxen)
    boxen = [_box2(b) for b in roh_boxen]
    haupt = _box2(haupt_box)
    umfeld = [_box2(b) for b in umfeld_boxen]
    gel_lo, gel_hi = gelaende.ausdehnung()
    boden_z = gel_hi[2]
    rahmen = [r for r in (kamera_rahmen(k, seitenverhaeltnis=seitenverhaeltnis) for k in kameras)
              if r is not None]
    # Je Bauteil der Abstand, den ein Stück halten muss (im Situationsmodell: Belag weniger).
    abstand_je_box: list = [ABSTAND_HAUS_M] * len(boxen)
    bauten_im_bild: list[dict] = []
    bodenplatten: list = []
    bodenplatten_z: list = []
    sicht: list = []
    # Der Hauptbau des Situationsmodells (Entscheid 150) — EINE Stelle für Plan, Stellen und Satz.
    # Ergebnis 362: Der Plan nannte den Bau am Blickziel, `nahe_punkt` stellte weiter beim grössten.
    hauptbau_c: list = [None]
    # Ergebnis 363: die flachen Teile im Umkreis (Index der Bauteile), worauf dort gestellt werden darf, die
    # nächsten Bauten für den Überlauf, und wer den Umkreis sperrt (je Cluster gezählt).
    flach_teile: set = set()
    nachbarn: list = []
    teil_cluster: dict = {}
    cluster: list = []
    sperren_zaehlung: dict = {}
    sperrer: list = [None]
    if situation:
        cluster = grundriss_cluster(roh_boxen, grundrisse=bauwerk_grundrisse)
        for ci, c in enumerate(cluster):
            for i in c["teile"]:
                teil_cluster[i] = ci
        for c in cluster:
            if c["art"] == "boden":
                # Boden: darauf darf etwas stehen (auf seiner Oberkante), kein Abstand.
                bodenplatten.append(c["box"])
                bodenplatten_z.append(max(float(roh_boxen[i][1][2]) if len(roh_boxen[i][1]) > 2
                                          else boden_z for i in c["teile"]))
                for i in c["teile"]:
                    abstand_je_box[i] = None
            elif c["art"] == "belag":
                for i in c["teile"]:
                    abstand_je_box[i] = ABSTAND_BELAG_M
        sicht = [p for p in (_bodenflaeche(r, boden_z) for r in rahmen) if p and len(p) >= 3]
        bauten = [c for c in cluster if c["bau"]]
        if sicht:
            bauten_im_bild = [c for c in bauten if any(
                _in_polygon((c["box"][0][0] + c["box"][1][0]) / 2,
                            (c["box"][0][1] + c["box"][1][1]) / 2, poly) for poly in sicht)]
        else:
            bauten_im_bild = list(bauten)
        plan["bauten"] = {"cluster": len(cluster), "bauten": len(bauten),
                          "im_bild": len(bauten_im_bild), "boden": len(bodenplatten),
                          "groesster_bau_m2": bauten[0]["flaeche_m2"] if bauten else None,
                          # A0301 Runde 3: die Gruppierung selbst (Teile je Gruppe, Index in bauwerk_boxen), wie
                          # viele Gruppen den Vermerk mehrdeutig tragen, und wie viele Teile einen Grundriss hatten.
                          "gruppen": [list(c["teile"]) for c in cluster],
                          "mehrdeutig": sum(1 for c in cluster if c["mehrdeutig"]),
                          "mit_grundriss": sum(1 for g in (bauwerk_grundrisse or ()) if g)}
        if bauten_im_bild:
            # Das «Haus» einer Vogelschau (Entscheid 150, «um den Bau, den die Kamera zeigt»): der
            # Bau, der das Blickziel der Kamera enthält oder ihm am nächsten liegt. Ergebnis 361:
            # Der grösste Bau im Bild war nicht der Bau mit Innenhof, auf den die Zelle zielte —
            # alle Bäume standen am falschen Bau. Ohne Blickziel bleibt es der grösste Bau.
            haupt_c, gewaehlt = _hauptbau_am_ziel(bauten_im_bild, kameras)
            hauptbau_c[0] = haupt_c
            haupt = haupt_c["box"]
            umkreis = umkreis_hauptbau(haupt)
            for c in cluster:
                if c is haupt_c or c["art"] == "boden" or c["hoehe_m"] > FLACH_MAX_M:
                    continue
                if _abstand_boxen(c["box"], haupt) > umkreis:
                    continue
                flach_teile.update(c["teile"])
            # Die nächsten Bauten neben dem Hauptbau — nur zu ihnen geht, was im Umkreis keinen Platz fand.
            nachbarn = sorted((c for c in bauten_im_bild if c is not haupt_c),
                              key=lambda c: (_abstand_boxen(c["box"], haupt), c["box"]))[:UEBERLAUF_NACHBARN]
            plan["hauptbau"] = {"box": [list(haupt[0]), list(haupt[1])],
                                "flaeche_m2": haupt_c["flaeche_m2"],
                                "umkreis_m": round(umkreis, 1),
                                "gewaehlt": gewaehlt,
                                "flache_teile_im_umkreis": len(flach_teile),
                                "nachbarn": [{"box": [list(c["box"][0]), list(c["box"][1])],
                                              "flaeche_m2": c["flaeche_m2"], "hoehe_m": c["hoehe_m"],
                                              "abstand_m": round(_abstand_boxen(c["box"], haupt), 1)}
                                             for c in nachbarn],
                                "verteilung": {}, "sperren": []}
        bereich = [p for poly in sicht for p in poly] or [gel_lo[:2], gel_hi[:2]]
        gel_lo = [max(gel_lo[0], min(p[0] for p in bereich)), max(gel_lo[1], min(p[1] for p in bereich)),
                  gel_lo[2]]
        gel_hi = [min(gel_hi[0], max(p[0] for p in bereich)), min(gel_hi[1], max(p[1] for p in bereich)),
                  gel_hi[2]]
    else:
        # DER ERWEITERTE BODEN (Mac 0.3.67): reicht das Gelände kaum über das Haus hinaus, ein Wiesenring darum.
        rand_min = min(haupt[0][0] - gel_lo[0], haupt[0][1] - gel_lo[1], gel_hi[0] - haupt[1][0],
                       gel_hi[1] - haupt[1][1])
        if rand_min < BODEN_ERWEITERN_AB_M and any(k in kategorien for k in ("baeume", "buesche", "autos")):
            innen_lo, innen_hi = gelaende.ausdehnung()
            gelaende = GelaendeErweitert(
                gelaende, (haupt[0][0] - BODEN_ERWEITERT_M, haupt[0][1] - BODEN_ERWEITERT_M),
                (haupt[1][0] + BODEN_ERWEITERT_M, haupt[1][1] + BODEN_ERWEITERT_M))
            gel_lo, gel_hi = gelaende.ausdehnung()
            plan["boden_erweitert"] = {
                "aussen": [list(gelaende.aussen_lo), list(gelaende.aussen_hi)],
                "innen": [[innen_lo[0], innen_lo[1]], [innen_hi[0], innen_hi[1]]],
                "rand_vorher_m": round(max(rand_min, 0.0), 1), "rand_m": BODEN_ERWEITERT_M,
                "z": round(innen_hi[2], 3)}
            plan["saetze"].append(
                f"Boden erweitert: Das Gelände des Modells reichte nur {max(rand_min, 0.0):.0f} m über das Haus "
                f"hinaus — ein flacher Wiesenring auf der Höhe seines Rands, bis {BODEN_ERWEITERT_M:g} m um das "
                f"Haus, trägt Bäume, Büsche und Autos (er zählt als Gelände, nicht als Haus).")
        # DER UMKREIS UM DAS HAUS (577-×-500-m-Situationsmodell, 24.10.2026): geplant wird nur im
        # Gelände nahe am Haus.
        umkreis = min(UMKREIS_MAX_M, max(UMKREIS_MIN_M, 0.5 * max(haupt[1][0] - haupt[0][0],
                                                                  haupt[1][1] - haupt[0][1])))
        gel_lo = [max(gel_lo[0], haupt[0][0] - umkreis), max(gel_lo[1], haupt[0][1] - umkreis),
                  gel_lo[2]]
        gel_hi = [min(gel_hi[0], haupt[1][0] + umkreis), min(gel_hi[1], haupt[1][1] + umkreis),
                  gel_hi[2]]
        plan["umkreis_m"] = round(umkreis, 1)
    if gel_lo[0] >= gel_hi[0] or gel_lo[1] >= gel_hi[1]:
        plan["saetze"].append("Das Gelände liegt nicht beim Haus — es wird nichts gestellt."
                              if not situation else
                              "Das Gelände liegt nicht im Bild der Kamera — es wird nichts gestellt.")
        return plan
    kegel = [{"kuerzel": k.get("kuerzel"), "auge": [float(v) for v in k["auge"]],
              "polygon": [list(p) for p in sichtkegel(k["auge"], haupt)]}
             for k in kameras if k.get("auge") is not None]
    plan["sichtkegel"] = [{"kuerzel": k["kuerzel"], "polygon": k["polygon"]} for k in kegel]

    sockel: list = []          # die Kameras, vor deren Haus das zuletzt geprüfte Auto nur den Sockel deckt
    rahmen_je_kamera = {r.get("kuerzel"): r for r in rahmen}
    haus_boxen3 = [(tuple(float(v) for v in b[0]), tuple(float(v) for v in b[1])) for b in roh_boxen
                   if len(b[0]) > 2 and len(b[1]) > 2]

    def _auto_im_bild_ok(kuerzel, x, y, r, form=None) -> bool:
        """Nachprobe 0.3.67: im Bild der Kamera gemessen. Ohne Rahmen oder ohne Höhen der Bauteile: nein (streng)."""
        rah = rahmen_je_kamera.get(kuerzel)
        if rah is None or not haus_boxen3:
            return False
        z = gelaende.hoehe(x, y)
        z = boden_z if z is None else z
        if form is not None:
            # Das Auto, wie es gestellt würde: Drehung und Länge (dieselben Ecken wie der Bildrahmen-Test).
            ecken = _auto_ecken(x, y, z, form[0], form[1])
        else:
            # Ohne Form die Hülle in jeder Drehung: ein Quader von 2 r Seite und Autohöhe (streng).
            ecken = [(x + dx, y + dy, z + dz) for dx in (-r, r) for dy in (-r, r) for dz in (0.0, AUTO_HOEHE_M)]
        return auto_deckt_im_bild(rah, ecken, haus_boxen3)["ok"]

    def im_kegel(x, y, r, h, auto=False, form=None):
        sockel.clear()
        for k in kegel:
            poly = [tuple(p) for p in k["polygon"]]
            if _abstand_polygon(x, y, poly) >= r + SICHT_RAND_M:
                continue
            if auto and not situation and _auto_nur_sockel(k["auge"], x, y, r, haupt, boden_z) \
                    and _auto_im_bild_ok(k.get("kuerzel"), x, y, r, form):
                # MAC-BEFUND 25.10.2026 (Mappe am Hang, vier Kameras rundum): Jeder Platz lag im Blick einer
                # Kamera, 0 Autos. Ein Auto in der hausnahen Hälfte des Blicks deckt nur den Sockel — so steht
                # ein Auto vor einem Haus. Gezählt und im Satz genannt.
                sockel.append(k.get("kuerzel"))
                continue
            if situation:
                # VON OBEN (Vogelschau): Ein Stück der Höhe h verdeckt den Bau nur, wenn der Strahl
                # zu ihm an dieser Stelle tiefer als h liegt — nahe vor dem Bau, nicht weit davor.
                augen_h = k["auge"][2] - boden_z
                weit = _abstand_box(k["auge"][0], k["auge"][1], haupt)
                d = math.hypot(x - k["auge"][0], y - k["auge"][1]) + r + SICHT_RAND_M
                if augen_h > 0 and weit > 0 and d < weit * (1.0 - (h + SICHT_RAND_M) / augen_h):
                    continue
            return True
        return False

    # DIE STRASSE (vor allem anderen: die Autos brauchen sie, und Bäume stehen nicht auf ihr).
    strasse = None
    if "strasse" in kategorien or "autos" in kategorien:
        if strassen_boxen:
            sb = max((_box2(b) for b in strassen_boxen),
                     key=lambda b: (b[1][0] - b[0][0]) * (b[1][1] - b[0][1]))
            achse = "x" if (sb[1][0] - sb[0][0]) >= (sb[1][1] - sb[0][1]) else "y"
            laenge = (sb[1][0] - sb[0][0]) if achse == "x" else (sb[1][1] - sb[0][1])
            breite = (sb[1][1] - sb[0][1]) if achse == "x" else (sb[1][0] - sb[0][0])
            strasse = {"box": [list(sb[0]), list(sb[1])], "seite": None, "achse": achse,
                       "breite_m": round(breite, 2), "laenge_m": round(laenge, 2),
                       "aus_modell": True}
            plan["saetze"].append("Die Strasse des Modells genommen — keine neue gelegt.")
        elif situation:
            if "strasse" in kategorien:
                plan["saetze"].append(
                    "Keine neue Strasse: Ein Situationsmodell hat seine eigenen Wege — Visbox legt "
                    "keinen Streifen quer durch die Anlage.")
        else:
            strasse, satz = _strasse_planen(haupt, gel_lo, gel_hi, kameras, boxen)
            if satz:
                plan["saetze"].append(satz)
        if strasse is not None and "strasse" in kategorien and not strasse["aus_modell"]:
            strasse["asset"] = wahl["strasse"][0]
        if strasse is not None and ("strasse" in kategorien or strasse["aus_modell"]):
            plan["strasse"] = strasse
        elif strasse is not None:
            # Autos ohne bestellte Strasse: sie stehen am Rand, wo eine Strasse waere — die
            # Fläche bleibt Gelände.
            plan["strasse"] = None
    if "wiese" in kategorien:
        plan["wiese"] = {"asset": wahl["wiese"][0],
                         "massstab_m": asset(wahl["wiese"][0]).get("massstab_m", 2.0)}

    belegt: list[tuple[float, float, float]] = []      # (x, y, r)
    strassen_box = _box2(strasse["box"]) if strasse is not None else None
    if situation:
        flaeche = sum(_polygon_flaeche(_clip_rechteck(poly, gel_lo, gel_hi)) for poly in sicht) \
            if sicht else (gel_hi[0] - gel_lo[0]) * (gel_hi[1] - gel_lo[1])
        # Abgezogen wird, was die Bauten im Bild INNERHALB des Bereichs belegen (nicht ihre ganze Fläche).
        belegt_bau = 0.0
        for c in bauten_im_bild:
            (bx0, by0), (bx1, by1) = c["box"]
            belegt_bau += max(0.0, min(bx1, gel_hi[0]) - max(bx0, gel_lo[0])) * \
                max(0.0, min(by1, gel_hi[1]) - max(by0, gel_lo[1]))
        flaeche = max(0.0, flaeche - belegt_bau)
        plan["sichtflaeche_m2"] = round(flaeche, 1)
    else:
        # Die freie Fläche: Gelände ohne Haus (seine Box, nicht die Summe der Bauteile — Wände
        # im Haus zählten sonst mehrfach) und ohne Strasse.
        flaeche = max(0.0, (gel_hi[0] - gel_lo[0]) * (gel_hi[1] - gel_lo[1])
                      - (haupt[1][0] - haupt[0][0]) * (haupt[1][1] - haupt[0][1])
                      - ((strasse["breite_m"] * strasse["laenge_m"]) if strasse else 0.0))

    def grund_frei(x, y, r, h, *, auf_strasse=False, auto=False, form=None):
        """``None`` (frei) oder der Grund, warum nicht (ein Schlüssel aus :data:`GRUENDE`).

        Bei «haus» steht in ``sperrer`` das Bauteil, das im Weg war. Flache Platten sperren wie jeder Bau
        (Entscheid 152).
        """
        if not (gel_lo[0] + r * 0.5 <= x <= gel_hi[0] - r * 0.5
                and gel_lo[1] + r * 0.5 <= y <= gel_hi[1] - r * 0.5):
            return "rand"
        if situation and sicht and not any(_innen_mit_rand(x, y, poly, r) for poly in sicht):
            return "ausser_sicht"
        for i, (b, a) in enumerate(zip(boxen, abstand_je_box)):
            if a is None:
                continue
            if _abstand_box(x, y, b) < a + r:
                sperrer[0] = i
                return "haus"
        if situation and not any(_abstand_box(x, y, c["box"]) <= NAEHE_BAU_M + r
                                 for c in bauten_im_bild):
            return "fern"
        if any(_abstand_box(x, y, b) < r * 0.6 for b in umfeld):
            return "umfeld"
        if im_kegel(x, y, r, h, auto, form):
            return "kegel"
        if not auf_strasse and strassen_box is not None and \
                _abstand_box(x, y, strassen_box) < r * 0.5 + 0.5:
            return "strasse"
        if any(math.hypot(x - bx, y - by) < (r + br) * 0.85 for bx, by, br in belegt):
            return "belegt"
        return None

    def hoehe_bei(x, y):
        """Gelände oder eine Bodenplatte (Situationsmodell) — die obere — und worauf das Stück steht.

        Gibt ``(z, standflaeche)`` zurück, ``standflaeche`` aus :data:`STANDFLAECHEN` (Ergebnis 364: «auf
        flachen Platten» und das Feld ``auf_platte`` zählten Verschiedenes — jetzt sagt EIN Feld, worauf).
        Flache Platten kommen nicht vor: auf ihnen steht nichts (Entscheid 152).
        """
        z = gelaende.hoehe(x, y)
        boden = [pz for b, pz in zip(bodenplatten, bodenplatten_z) if _abstand_box(x, y, b) == 0.0]
        if boden and (z is None or max(boden) > z + 0.05):
            return max(boden), "bodenplatte"
        if isinstance(gelaende, GelaendeErweitert) and gelaende.ist_erweitert(x, y):
            return z, "wiese_erweitert"
        return z, "gelaende"

    gruende: dict = {}

    def zaehle(kat, grund):
        gruende.setdefault(kat, {})
        gruende[kat][grund] = gruende[kat].get(grund, 0) + 1

    nr = 0

    def stelle(kat, kennung, x, y, z, drehung, masse, r, standflaeche="gelaende"):
        nonlocal nr
        eintrag = {"nr": nr, "kategorie": kat, "asset": kennung, "x": round(x, 3),
                   "y": round(y, 3), "z": round(z, 3), "drehung_grad": round(drehung, 1),
                   "radius_m": round(r, 2), "variante": rng.randrange(0, 8), **masse}
        if situation or standflaeche != "gelaende":
            # Worauf das Stück steht (Ergebnis 364) — Satz und Verteilung zählen aus diesem Feld; am einzelnen Haus
            # nur, wenn es nicht das Gelände des Modells ist (der erweiterte Boden, Mac 0.3.67).
            eintrag["standflaeche"] = standflaeche
        if standflaeche != "gelaende":
            # Steht auf einer Platte (Boden- oder flache Platte), nicht auf dem Gelände darunter — der
            # Runner nimmt z.
            eintrag["auf_platte"] = True
        plan["platzierungen"].append(eintrag)
        belegt.append((x, y, r))
        nr += 1

    def _steht_beim_hauptbau(x, y) -> bool:
        """Gemessen, nicht behauptet: steht der Punkt im Umkreis des Hauptbaus (Ergebnis 362)."""
        c = hauptbau_c[0]
        return bool(situation and c is not None
                    and _abstand_box(x, y, c["box"]) <= umkreis_hauptbau(c["box"]) + 1e-6)

    def sperre_zaehlen():
        """Wer den Umkreis sperrt (Ergebnis 363: 7 500 Mal «haus», und niemand wusste, wer)."""
        if sperrer[0] is not None:
            ci = teil_cluster.get(sperrer[0])
            sperren_zaehlung[ci] = sperren_zaehlung.get(ci, 0) + 1
            sperrer[0] = None

    def nahe_punkt(beim_hauptbau=False, nebenan=False):
        """Ein Punkt nahe bei einem Bau im Bild (der grosse öfter) — ohne Situationsmodell beim Haus.

        ``beim_hauptbau`` (Entscheid 150): nur im Umkreis um den Hauptbau (:func:`umkreis_hauptbau`,
        Rand zu Rand gemessen; die Ecken des Rechtecks darüber hinaus werden neu gezogen).
        ``nebenan`` (Ergebnis 363): bei einem der nächsten Bauten neben dem Hauptbau (``nachbarn``).
        """
        if situation and nebenan and nachbarn:
            c = rng.choice(nachbarn)
            naehe = NAEHE_HAUS_PARK_M
            (x0, y0), (x1, y1) = c["box"]
            return rng.uniform(x0 - naehe, x1 + naehe), rng.uniform(y0 - naehe, y1 + naehe), c
        if situation and beim_hauptbau:
            c = hauptbau_c[0] or bauten_im_bild[0]
            naehe = umkreis_hauptbau(c["box"])
            (x0, y0), (x1, y1) = c["box"]
            for _ in range(8):
                x, y = rng.uniform(x0 - naehe, x1 + naehe), rng.uniform(y0 - naehe, y1 + naehe)
                if _abstand_box(x, y, c["box"]) <= naehe:
                    break
            return x, y, c
        if situation:
            c = rng.choices(bauten_im_bild,
                            weights=[max(b["flaeche_m2"], 1.0) for b in bauten_im_bild])[0]
            naehe = NAEHE_BAU_M
        else:
            c, naehe = {"box": haupt}, NAEHE_HAUS_PARK_M
        (x0, y0), (x1, y1) = c["box"]
        return (rng.uniform(x0 - naehe, x1 + naehe), rng.uniform(y0 - naehe, y1 + naehe), c)

    def auto_pruefen(x, y, z, drehung, laenge):
        if not rahmen:
            return None
        lage = lage_im_bild(rahmen, _auto_ecken(x, y, z, drehung, laenge),
                            verdeckt_durch=None if situation else haupt)
        return None if lage == "ganz" else {"aussen": "ausser_sicht"}.get(lage, lage)

    def im_umkreis_stellen(kat, ziel_n, stellen):
        """Entscheid 150 nach Ergebnis 363 und Entscheid 152, in zwei Stufen — und gezählt, wo jedes Stück steht:

        1. im Umkreis auf freiem Boden (Gelände oder grosse Bodenplatte; die flachen Platten halten ihren
           Abstand wie jeder Bau — Entscheid 152 strich die Stufe «auch auf den flachen Platten» von 0.3.66),
        2. höchstens :data:`UEBERLAUF_ANTEIL` des Ziels bei den :data:`UEBERLAUF_NACHBARN` nächsten Bauten;
           der Rest wird mit Satz nicht gestellt, damit die übrige Anlage ruhig bleibt.
        """
        schl = f"{kat}_hauptbau"
        vorher = len(plan["platzierungen"])
        nah = stellen(ziel_n, schluessel=schl, beim_hauptbau=True)
        erlaubt = min(ziel_n - nah, int(ziel_n * UEBERLAUF_ANTEIL)) if nachbarn else 0
        neben = stellen(erlaubt, schluessel=kat, nebenan=True) if erlaubt > 0 else 0
        neu = plan["platzierungen"][vorher:]
        if "verteilung" in (plan.get("hauptbau") or {}):
            umkreis_neu = [p for p in neu if p.get("beim_hauptbau")]
            im_umkreis = len(umkreis_neu)
            # Ergebnis 364: gezählt aus dem Feld ``standflaeche`` der Stücke im Umkreis — die beiden Zahlen
            # ergeben zusammen ``im_umkreis``.
            stand = {f: sum(1 for p in umkreis_neu if p.get("standflaeche") == f) for f in STANDFLAECHEN}
            plan["hauptbau"]["verteilung"][kat] = {
                "ziel": ziel_n, "im_umkreis": im_umkreis,
                "auf_gelaende": stand["gelaende"], "auf_bodenplatten": stand["bodenplatte"],
                "nebenan": len(neu) - im_umkreis, "weggelassen": ziel_n - nah - neben}

    # DIE AUTOS — auf der Strasse (oder dem Streifen, wo sie läge), längs ihrer Achse; im
    # Situationsmodell ohne Strasse parkiert neben den Bauten im Bild. Kennt der Plan den Bildrahmen
    # und findet auf der Strasse kein Auto ganz im Bild Platz, parkiert er es neben dem Haus.
    def autos_stellen(ziel_n, parkiert, schluessel="autos", beim_hauptbau=False, nebenan=False,
                      versuche=None):
        gestellt = 0
        for _ in range(ziel_n * (versuche or (VERSUCHE_SITUATION if situation else VERSUCHE_AUTO_JE_STUECK))):
            if gestellt >= ziel_n:
                break
            kennung = rng.choice(wahl["autos"])
            e = asset(kennung)
            laenge = rng.uniform(*e["laenge_m"])
            r = laenge / 2.0
            if parkiert:
                x, y, c = nahe_punkt(beim_hauptbau, nebenan)
                (cx0, cy0), (cx1, cy1) = c["box"]
                # Längs der längeren Seite des Baus, wie man parkiert.
                drehung = (90.0 if (cx1 - cx0) >= (cy1 - cy0) else 0.0) + rng.choice((0.0, 180.0))
                grund = grund_frei(x, y, r, AUTO_HOEHE_M, auf_strasse=True, auto=True, form=(drehung, laenge))
                if beim_hauptbau:
                    sperre_zaehlen()
            else:
                (sx0, sy0), (sx1, sy1) = _box2(strasse["box"])
                spur = rng.choice((-1, 1))
                if strasse["achse"] == "x":
                    x = rng.uniform(sx0 + r, sx1 - r)
                    y = (sy0 + sy1) / 2 + spur * strasse["breite_m"] / 4
                    drehung = 90.0 if spur < 0 else 270.0
                else:
                    y = rng.uniform(sy0 + r, sy1 - r)
                    x = (sx0 + sx1) / 2 + spur * strasse["breite_m"] / 4
                    drehung = 0.0 if spur > 0 else 180.0
                grund = grund_frei(x, y, min(r, 1.2), AUTO_HOEHE_M, auf_strasse=True, auto=True,
                                   form=(drehung, laenge))
            z, platte = hoehe_bei(x, y) if grund is None else (None, "gelaende")
            if grund is None and z is None:
                grund = "kein_gelaende"
            if grund is None and any(p["kategorie"] == "autos" and math.hypot(
                    p["x"] - x, p["y"] - y) < AUTO_ABSTAND_M for p in plan["platzierungen"]):
                grund = "abstand_autos"
            if grund is None:
                grund = auto_pruefen(x, y, z, drehung, laenge)
            if grund is not None:
                zaehle(schluessel, grund)
                continue
            masse = {"laenge_m": round(laenge, 2), "parkiert": bool(parkiert)}
            if sockel:
                masse["vor_dem_haus"] = [str(k) for k in sockel]
            if situation and parkiert:
                masse["beim_hauptbau"] = _steht_beim_hauptbau(x, y)
            stelle("autos", kennung, x, y, z, drehung, masse, r, platte)
            gestellt += 1
        return gestellt

    if "autos" in kategorien:
        erweitert = isinstance(gelaende, GelaendeErweitert)
        # Mac 0.3.67: auf erweitertem Boden parkieren Autos auch ohne Strasse (auf der Wiese bzw. Zufahrt).
        parkiert = (situation or erweitert) and strasse is None
        ziel = _anzahl_ziel("autos", dichte, flaeche, anzahl,
                            strasse["laenge_m"] if strasse else None)
        if parkiert or (strasse is not None and rahmen and not situation):
            # Parkieren braucht keine Strassenlänge; die Dichte bestimmt die Zahl.
            ziel = _anzahl_ziel("autos", dichte, flaeche, anzahl)
        plan["ziel"]["autos"] = ziel
        plan.setdefault("ziel_aus", {})["autos"] = "anzahl" if anzahl and "autos" in anzahl else (
            "strasse" if strasse is not None and not (parkiert or (rahmen and not situation)) else "flaeche")
        if strasse is None and not parkiert:
            if ziel:
                plan["saetze"].append("Keine Autos: Es gibt keine Strasse, auf der sie stehen "
                                      "könnten.")
                zaehle("autos", "keine_strasse")
        elif parkiert and not situation:
            neben = autos_stellen(ziel, True, "autos")
            if neben:
                plan["saetze"].append(
                    f"{_mehrzahl(neben, 'Auto', 'Autos')} ohne Strasse auf dem erweiterten Boden neben dem Haus "
                    f"parkiert.")
        elif parkiert and not bauten_im_bild:
            zaehle("autos", "kein_bau")
        elif parkiert:
            # ERST UM DEN HAUPTBAU (Entscheid 150), der Rest nur, wenn dort kein Platz mehr ist.
            im_umkreis_stellen("autos", ziel, lambda n, **kw: autos_stellen(n, True, **kw))
        else:
            auf_strasse = autos_stellen(ziel, False)
            if auf_strasse < ziel and rahmen and not situation and ziel:
                # DER RÜCKFALL: neben dem Haus parkieren (Ergebnis 359: er lief, fand am Demohaus
                # aber keinen Platz — und sagte es nicht). Jetzt steht er im Plan und im Satz.
                neben = autos_stellen(ziel - auf_strasse, True, "autos_parkiert")
                plan["parkieren"] = {"versucht": ziel - auf_strasse, "gestellt": neben,
                                     "gruende": dict(gruende.get("autos_parkiert") or {})}
                if neben:
                    plan["saetze"].append(
                        f"{_mehrzahl(neben, 'Auto', 'Autos')} neben dem Haus parkiert — auf der "
                        f"Strasse {'wäre es' if neben == 1 else 'wären sie'} angeschnitten, "
                        f"ausserhalb des Bildes oder im Blick auf das Haus gewesen.")
                if neben < ziel - auf_strasse:
                    plan["saetze"].append(
                        f"Neben dem Haus parkieren ging für {_mehrzahl(ziel - auf_strasse - neben, 'Auto', 'Autos')} "
                        f"auch nicht — {_grund_satzteil('autos_parkiert', gruende, situation)}.")

    # DIE BÄUME, DANN DIE BÜSCHE — gestreut auf dem Gelände, in seiner Höhe.
    for kat in ("baeume", "buesche"):
        if kat not in kategorien:
            continue
        ziel = _anzahl_ziel(kat, dichte, flaeche, anzahl)
        plan["ziel"][kat] = ziel
        plan.setdefault("ziel_aus", {})[kat] = "anzahl" if anzahl and kat in anzahl else "flaeche"
        if situation and not bauten_im_bild:
            if ziel:
                zaehle(kat, "kein_bau")
            continue

        def gruen_stellen(ziel_n, schluessel, beim_hauptbau=False, nebenan=False, versuche=None):
            gestellt = 0
            for _ in range(ziel_n * (versuche or (VERSUCHE_SITUATION if situation else VERSUCHE_JE_STUECK))):
                if gestellt >= ziel_n:
                    break
                kennung = rng.choice(wahl[kat])
                e = asset(kennung)
                hoehe = rng.uniform(*e["hoehe_m"])
                r = e["radius_m"] * hoehe / e["hoehe_m"][1]
                if situation:
                    x, y, _c = nahe_punkt(beim_hauptbau, nebenan)
                else:
                    x = rng.uniform(gel_lo[0], gel_hi[0])
                    y = rng.uniform(gel_lo[1], gel_hi[1])
                grund = grund_frei(x, y, r, hoehe)
                if beim_hauptbau:
                    sperre_zaehlen()
                z, platte = hoehe_bei(x, y) if grund is None else (None, "gelaende")
                if grund is None and z is None:
                    grund = "kein_gelaende"
                if grund is not None:
                    zaehle(schluessel, grund)
                    continue
                masse = {"hoehe_m": round(hoehe, 2)}
                if situation:
                    masse["beim_hauptbau"] = _steht_beim_hauptbau(x, y)
                stelle(kat, kennung, x, y, z, rng.uniform(0.0, 360.0), masse, r, platte)
                gestellt += 1
            return gestellt

        if situation:
            # ERST UM DEN HAUPTBAU (Entscheid 150): Was die Kamera zeigt, bekommt das Grün; der
            # Rest der Anlage bleibt ruhig und bekommt nur, was beim Hauptbau keinen Platz fand.
            im_umkreis_stellen(kat, ziel, lambda n, _g=gruen_stellen, _k=kat, **kw:
                               _g(n, kw.pop("schluessel", _k), **kw))
        else:
            gruen_stellen(ziel, kat)

    zaehlung = {k: sum(1 for p in plan["platzierungen"] if p["kategorie"] == k)
                for k in ("baeume", "buesche", "autos") if k in kategorien}
    plan["zaehlung"] = zaehlung
    plan["gruende"] = gruende
    if plan.get("hauptbau") and sperren_zaehlung:
        haupt_teile = set(hauptbau_c[0]["teile"]) if hauptbau_c[0] else set()
        aus = []
        for ci, n in sorted(sperren_zaehlung.items(), key=lambda kv: (-kv[1], kv[0] if kv[0] is not None else -1)):
            c = cluster[ci] if ci is not None else None
            if c is None:
                continue
            eigener = bool(haupt_teile & set(c["teile"]))
            aus.append({"cluster": ci, "art": "hauptbau" if eigener else c["art"],
                        "flach": (not eigener and c["art"] != "boden" and c["hoehe_m"] <= FLACH_MAX_M),
                        "flaeche_m2": c["flaeche_m2"], "hoehe_m": c["hoehe_m"],
                        "abstand_m": round(_abstand_boxen(c["box"], hauptbau_c[0]["box"]), 1),
                        "versuche": n})
        plan["hauptbau"]["sperren"] = aus[:SPERREN_HOECHSTENS]
    plan["freie_flaeche_m2"] = round(flaeche, 1)
    plan["saetze"][:0] = _plan_saetze(plan, kameras)
    return plan


def _mehrzahl(n, eins, viele):
    return f"{n} {eins if n == 1 else viele}"


def _grund_satzteil(kat: str, gruende: dict, situation: bool = False) -> str:
    """Der häufigste Grund, warum Stücke dieser Kategorie nicht gestellt wurden — als Satzteil."""
    zaehlung = gruende.get(kat) or {}
    if not zaehlung:
        return "um das Haus ist das Gelände knapp"
    haupt = max(sorted(zaehlung), key=lambda g: zaehlung[g])
    if haupt == "keine_strasse":
        return "es gibt keine Strasse, auf der sie stehen könnten"
    if situation:
        haupt = {"rand": "rand_situation", "haus": "haus_situation"}.get(haupt, haupt)
    return GRUENDE.get(haupt, haupt).format(abstand=ABSTAND_HAUS_M)


def _beim_hauptbau_satz(plan) -> str | None:
    """Wie viele Stücke beim Hauptbau stehen (Entscheid 150), wie viele nebenan, wie viele nicht gestellt
    (Ergebnis 363) — ``None`` ohne Situationsmodell. Gezählt aus ``hauptbau.verteilung``, also gemessen."""
    hb = plan.get("hauptbau")
    if not plan.get("situation") or not hb:
        return None
    vt = hb.get("verteilung") or {}
    teile, nebenan, weg, im_umkreis = [], 0, 0, 0
    for kat, eins, viele in (("baeume", "Baum", "Bäumen"), ("buesche", "Busch", "Büschen"),
                             ("autos", "Auto", "Autos")):
        v = vt.get(kat)
        if not v or not v["ziel"]:
            continue
        teile.append(f"{v['im_umkreis']} von {_mehrzahl(v['ziel'], eins, viele)}")
        nebenan += v["nebenan"]
        weg += v["weggelassen"]
        im_umkreis += v["im_umkreis"]
    if not teile:
        return None
    welcher = ("den Bau am Blickziel" if hb.get("gewaehlt") == "blickziel" else "den grössten Bau im Bild")
    satz = (f"Beim Hauptbau (bis {hb['umkreis_m']:g} m um {welcher}) "
            f"stehen {', '.join(teile[:-1]) + (' und ' if len(teile) > 1 else '') + teile[-1]}")
    # Nachprobe 0.3.67: «worauf» steht in einem eigenen Satz über ALLE gestellten Stücke (``standflaeche_satz``) —
    # hier nannte der Satz 10 (nur im Umkreis), je Stück trugen 13 die Bodenplatte.
    if nebenan:
        n = len(hb.get("nachbarn") or ())
        satz += (f"; {nebenan} weitere bei {'dem nächsten Bau' if n == 1 else f'den {n} nächsten Bauten'} "
                 f"daneben, weil beim Hauptbau kein Platz mehr war")
    if weg:
        satz += f"; {weg} nicht gestellt, damit der Rest der Anlage ruhig bleibt"
        if hb.get("flache_teile_im_umkreis"):
            # Entscheid 152: auf den flachen Platten steht nichts — der Satz sagt, warum der Umkreis voll war.
            satz += (f" (auf den flachen Platten bis {FLACH_MAX_M:g} m im Umkreis steht nichts — Belag oder "
                     f"Grundriss, das Modell sagt es nicht)")
    satz += "." if (nebenan or weg) else " — der Rest der Anlage bleibt ruhig."
    if im_umkreis == 0:
        sperren = hb.get("sperren") or []
        if sperren:
            s0 = sperren[0]
            wer = ("der Hauptbau selbst" if s0["art"] == "hauptbau" else
                   f"ein {'flaches ' if s0['flach'] else ''}Teil von {s0['flaeche_m2']:.0f} m², "
                   f"{s0['hoehe_m']:g} m hoch, {s0['abstand_m']:g} m vom Hauptbau")
            satz += (f" Im Umkreis fand sich kein Platz — am häufigsten im Weg: {wer} "
                     f"({s0['versuche']} Versuche).")
        else:
            satz += " Im Umkreis fand sich kein Platz."
    return satz


def standflaeche_satz(plan) -> str | None:
    """Worauf die gestellten Stücke stehen — gezählt über ALLE Platzierungen aus dem Feld ``standflaeche``
    (Nachprobe 0.3.67: der Satz nannte 10 auf Bodenplatten, je Stück waren es 13). ``None`` ohne Situationsmodell
    oder wenn nichts auf einer Bodenplatte steht."""
    stuecke = [p for p in plan.get("platzierungen") or () if p.get("standflaeche")]
    boden = sum(1 for p in stuecke if p["standflaeche"] == "bodenplatte")
    if not plan.get("situation") or not boden:
        return None
    gel = len(stuecke) - boden
    return (f"Worauf: {boden} von {len(stuecke)} Stücken stehen auf den grossen Bodenplatten des Modells (sie zählen "
            f"wie Gelände), {gel} auf dem Gelände; auf den flachen Platten steht keines (Entscheid 152).")


def _plan_saetze(plan, kameras) -> list[str]:
    z = plan["zaehlung"]
    teile = []
    if "baeume" in z:
        teile.append(_mehrzahl(z["baeume"], "Baum", "Bäume"))
    if "buesche" in z:
        teile.append(_mehrzahl(z["buesche"], "Busch", "Büsche"))
    if "autos" in z:
        teile.append(_mehrzahl(z["autos"], "Auto", "Autos"))
    saetze = []
    if teile:
        saetze.append(("Gestellt: " + ", ".join(teile[:-1]) + (" und " if len(teile) > 1 else "")
                       + teile[-1] + "."))
    s = plan.get("strasse")
    if s and not s.get("aus_modell"):
        saetze.append(f"Eine Strasse von {s['laenge_m']:.0f} m entlang der "
                      f"{SEITE_WORT.get(s['seite'], 'Seite')}, {s['breite_m']:.1f} m breit.")
    if plan.get("wiese"):
        saetze.append("Das Gelände wird Wiese.")
    gruende = plan.get("gruende") or {}
    # JEDE KATEGORIE MIT 0 (ODER ZU WENIG) TRÄGT IHREN GRUND (Ergebnis 358: «0 Bäume», ohne Satz).
    for kat in ("baeume", "buesche", "autos"):
        if kat not in z:
            continue
        ziel = plan["ziel"].get(kat, 0)
        label = KATEGORIE_LABEL[kat]
        if ziel == 0 and z[kat] == 0:
            aus = (plan.get("ziel_aus") or {}).get(kat)
            if kat == "autos" and "keine_strasse" in (gruende.get(kat) or {}):
                pass                                        # der Satz steht schon (keine Strasse)
            elif aus == "anzahl":
                saetze.append(f"Keine {label}: 0 bestellt.")
            elif aus == "strasse":
                saetze.append(f"Keine Autos: Die Strasse ist kürzer als {AUTO_ABSTAND_M:g} m je Auto.")
            elif plan.get("situation"):
                saetze.append(f"Keine {label}: Im Bild bleibt kein freies Gelände neben den Bauten "
                              f"(frei sichtbar {plan.get('freie_flaeche_m2', 0):.0f} m²).")
            else:
                saetze.append(f"Keine {label}: Um das Haus bleibt kein freies Gelände.")
            continue
        if z[kat] >= ziel:
            continue
        if kat == "autos" and "keine_strasse" in (gruende.get(kat) or {}):
            continue                                        # der Satz steht schon
        grund = _grund_satzteil(kat, gruende, bool(plan.get("situation")))
        if z[kat] == 0:
            saetze.append(f"Keine {label}: {grund[0].upper()}{grund[1:]}.")
        else:
            saetze.append(f"Nur {z[kat]} von {ziel} {label} fanden Platz — {grund}.")
    if kameras:
        namen = ", ".join(str(k.get("kuerzel")) for k in kameras if k.get("kuerzel"))
        ziel_wort = (("auf den Bau am Blickziel" if plan["hauptbau"].get("gewaehlt") == "blickziel"
                     else "auf den grössten Bau im Bild") if plan.get("hauptbau") else "auf das Haus")
        saetze.append(f"Freigehalten: der Blick der Kamera{'s' if len(kameras) > 1 else ''} "
                      f"{namen} {ziel_wort} und {ABSTAND_HAUS_M:g} m rund um "
                      f"{'jeden Bau' if plan.get('situation') else 'das Haus'}.")
        vor = [p for p in plan.get("platzierungen") or () if p.get("vor_dem_haus")]
        if vor:
            wo = sorted({k for p in vor for k in p["vor_dem_haus"]})
            saetze.append(f"{_mehrzahl(len(vor), 'Auto steht', 'Autos stehen')} vor dem Haus im Bild der "
                          f"Kamera{'s' if len(wo) > 1 else ''} {', '.join(wo)} — "
                          f"{'es deckt' if len(vor) == 1 else 'sie decken'} im Bild höchstens den Sockel "
                          f"(unter der {AUTO_SOCKEL_M:g}-m-Linie, höchstens {AUTO_BILDANTEIL_HOECHSTENS:.0%} "
                          f"jedes Bauteils), Bäume halten den Blick ganz frei.")
    nah = _beim_hauptbau_satz(plan)
    if nah:
        saetze.append(nah)
    worauf = standflaeche_satz(plan)
    if worauf:
        saetze.append(worauf)
    if plan.get("situation") and plan.get("bauten"):
        b = plan["bauten"]
        saetze.append(f"Situationsmodell: geplant um {b['im_bild']} von {b['bauten']} Bauten — die im "
                      f"Bild —, bis {NAEHE_BAU_M:g} m daneben.")
    return saetze


# ============================================================ aus einer glb

def _glb_teile(pfad):
    """``(js, binaer)`` einer glb oder gltf. Den JSON-Kopf liest ``glbbox.lies_gltf_json``, derselbe Leser wie
    die Box (A1242): eine unlesbare Datei oder Zahl ist ein ``GlbError``, nie ein rohes ``ValueError`` von
    Python. Nur der Binärblock kommt von hier, denn ``glbbox`` gibt ihn nur für Morph-Animationen heraus."""
    from . import glbbox
    js = glbbox.lies_gltf_json(pfad)
    daten = Path(pfad).read_bytes()
    if len(daten) < 20 or struct.unpack_from("<I", daten, 0)[0] != 0x46546C67:
        return js, None
    laenge = struct.unpack_from("<I", daten, 12)[0]
    bin_start = 20 + laenge
    binaer = None
    if len(daten) >= bin_start + 8:
        bin_laenge = struct.unpack_from("<I", daten, bin_start)[0]
        binaer = daten[bin_start + 8:bin_start + 8 + bin_laenge]
    return js, binaer


_KOMPONENTEN = {5120: ("b", 1), 5121: ("B", 1), 5122: ("h", 2), 5123: ("H", 2),
                5125: ("I", 4), 5126: ("f", 4)}
_ANZAHL = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}


def _accessor(js, binaer, index):
    acc = js["accessors"][index]
    if "sparse" in acc or "bufferView" not in acc:
        raise ValueError("sparse oder ohne bufferView")
    sicht = js["bufferViews"][acc["bufferView"]]
    if sicht.get("buffer", 0) != 0 or binaer is None:
        raise ValueError("nicht im BIN-Block")
    fmt, groesse = _KOMPONENTEN[acc["componentType"]]
    n = _ANZAHL[acc["type"]]
    schritt = sicht.get("byteStride") or groesse * n
    start = sicht.get("byteOffset", 0) + acc.get("byteOffset", 0)
    werte = []
    for i in range(acc["count"]):
        werte.append(struct.unpack_from(f"<{n}{fmt}", binaer, start + i * schritt))
    return werte


def _nach_welt(up_axis):
    """Ein Punkt der Datei in Weltkoordinaten (Z oben), wie Blender ihn stellt. Mit Z oben ist die Welt die Datei
    (:func:`glbbox.grundrissbox`), mit Y oben gilt ``welt = (x, −z, y)`` (:func:`glbbox.nach_welt`)."""
    if str(up_axis).strip().upper() == "Z":
        return lambda v: (v[0], v[1], v[2])
    return lambda v: (v[0], -v[2], v[1])


def _dreiecke(js, binaer, namen, hoechstens=DREIECKE_HOECHSTENS, *, up_axis: str = "Y"):
    """Die Dreiecke der Knoten ``namen`` in Weltkoordinaten (Z oben), oder ``None``."""
    from .glbbox import _EINHEIT, _knotenmatrix, _mal
    nach_welt = _nach_welt(up_axis)
    knoten = js.get("nodes") or []
    szenen = js.get("scenes") or []
    nummer = js.get("scene", 0)
    wurzeln = (list(szenen[nummer].get("nodes") or []) if 0 <= nummer < len(szenen)
               else list(range(len(knoten))))
    stapel = [(i, _EINHEIT) for i in reversed(wurzeln)]
    gesehen, dreiecke = set(), []
    while stapel:
        index, eltern = stapel.pop()
        if not isinstance(index, int) or not 0 <= index < len(knoten) or index in gesehen:
            continue
        gesehen.add(index)
        n = knoten[index]
        welt = _mal(eltern, _knotenmatrix(n))
        if "mesh" in n and str(n.get("name") or "") in namen:
            for prim in js["meshes"][n["mesh"]].get("primitives") or ():
                if prim.get("mode", 4) != 4 or "POSITION" not in prim.get("attributes", {}):
                    continue
                if "KHR_draco_mesh_compression" in (prim.get("extensions") or {}):
                    return None
                pos = _accessor(js, binaer, prim["attributes"]["POSITION"])
                idx = ([i[0] for i in _accessor(js, binaer, prim["indices"])]
                       if "indices" in prim else list(range(len(pos))))
                welt_pos = []
                for p in pos:
                    v = [welt[i][0] * p[0] + welt[i][1] * p[1] + welt[i][2] * p[2] + welt[i][3]
                         for i in range(3)]
                    welt_pos.append(nach_welt(v))
                for k in range(0, len(idx) - 2, 3):
                    dreiecke.append((welt_pos[idx[k]], welt_pos[idx[k + 1]], welt_pos[idx[k + 2]]))
                    if len(dreiecke) > hoechstens:
                        return None
        for kind in reversed(n.get("children") or []):
            stapel.append((kind, welt))
    return dreiecke


def _dreiecke_je_knoten(js, binaer, namen, hoechstens=DREIECKE_HOECHSTENS, *, up_axis: str = "Y") -> dict:
    """Die Dreiecke je Knoten ``namen`` in Weltkoordinaten (Z oben), wie :func:`_dreiecke`, aber getrennt:
    ``{name: [Dreieck, …] | None}``. ``None``, wo ein Netz nicht lesbar ist (Draco, ausserhalb des BIN-Blocks,
    Instanzen); trägt ein Name mehrere Knoten, gilt der letzte (wie bei den Boxen in :func:`lies_glb_umfeld`).
    Über ``hoechstens`` Dreiecke insgesamt hört das Lesen auf; die übrigen Knoten bekommen ``None``."""
    from .glbbox import EXT_INSTANZEN, _EINHEIT, _knotenmatrix, _mal
    nach_welt = _nach_welt(up_axis)
    knoten = js.get("nodes") or []
    szenen = js.get("scenes") or []
    nummer = js.get("scene", 0)
    if 0 <= nummer < len(szenen):
        wurzeln = list(szenen[nummer].get("nodes") or [])
    else:
        kinder = {k for n in knoten for k in (n.get("children") or [])}
        wurzeln = [i for i in range(len(knoten)) if i not in kinder]
    stapel = [(i, _EINHEIT) for i in reversed(wurzeln)]
    gesehen, aus, gesamt = set(), {}, 0
    while stapel:
        index, eltern = stapel.pop()
        if not isinstance(index, int) or not 0 <= index < len(knoten) or index in gesehen:
            continue
        gesehen.add(index)
        n = knoten[index]
        welt = _mal(eltern, _knotenmatrix(n))
        name = str(n.get("name") or "")
        if "mesh" in n and name in namen:
            dreiecke: list | None = []
            try:
                if gesamt > hoechstens or EXT_INSTANZEN in (n.get("extensions") or {}):
                    raise ValueError("zu viele Dreiecke oder Instanzen")
                for prim in js["meshes"][n["mesh"]].get("primitives") or ():
                    if prim.get("mode", 4) != 4 or "POSITION" not in prim.get("attributes", {}):
                        continue
                    if "KHR_draco_mesh_compression" in (prim.get("extensions") or {}):
                        raise ValueError("Draco")
                    pos = _accessor(js, binaer, prim["attributes"]["POSITION"])
                    idx = ([i[0] for i in _accessor(js, binaer, prim["indices"])]
                           if "indices" in prim else list(range(len(pos))))
                    welt_pos = []
                    for q in pos:
                        v = [welt[i][0] * q[0] + welt[i][1] * q[1] + welt[i][2] * q[2] + welt[i][3] for i in range(3)]
                        welt_pos.append(nach_welt(v))
                    for k in range(0, len(idx) - 2, 3):
                        dreiecke.append((welt_pos[idx[k]], welt_pos[idx[k + 1]], welt_pos[idx[k + 2]]))
                gesamt += len(dreiecke)
                if gesamt > hoechstens:
                    raise ValueError("zu viele Dreiecke")
            except (KeyError, ValueError, IndexError, TypeError, struct.error):
                dreiecke = None
            aus[name] = dreiecke
        for kind in reversed(n.get("children") or []):
            stapel.append((kind, welt))
    return aus


def grundrisse_im_glb(js, binaer, namen, *, up_axis: str = "Y") -> dict:
    """Der echte Grundriss je Bauteil (:func:`aiimaging.grundriss.aus_dreiecken`), ``{name: Stücke | None}``.
    Nur für ``up_axis`` «Y» und «Z» (:func:`_nach_welt`); sonst für keinen Knoten (die Box gilt)."""
    from .grundriss import aus_dreiecken
    if str(up_axis).strip().upper() not in ("Y", "Z"):
        return {name: None for name in namen}
    try:
        roh = _dreiecke_je_knoten(js, binaer, set(namen), up_axis=up_axis)
    except (KeyError, ValueError, IndexError, TypeError, struct.error):
        roh = {}
    return {name: (aus_dreiecken(roh[name]) if roh.get(name) else None) for name in namen}


def _wortweise(name: str) -> list[str]:
    return [w for w in re.split(r"[\s_\-.,;:/\\()\[\]]+", str(name or "").lower()) if w]


def lies_glb_umfeld(pfad, *, up_axis: str = "Y") -> dict:
    """Was der Plan aus einer glb braucht: Gelände, Bauwerk, Hausbox, Umfeld, Strassen.

    Gelände nach denselben Regeln wie die Maske und die Box (``glbbox.bauwerksbox``:
    Namensregel und Formprüfung) und nach der Rolle der Datei (``extras.role``,
    ``kosmo_szene.gelaende_in_glb``). Umfeld nach :func:`aiimaging.maske.ist_umfeld`.
    """
    from . import glbbox, kosmo_szene
    from .maske import ist_umfeld
    js, binaer = _glb_teile(pfad)
    alle = glbbox.knotenboxen(js)["knoten"]
    box = glbbox.grundrissbox(pfad, up_axis=up_axis)             # A1629: auch mit Z oben, mit Y wie bauwerksbox
    z_oben = str(up_axis).strip().upper() == "Z"
    rolle = kosmo_szene.gelaende_in_glb(pfad) or {}
    gelaende_namen = set(box.get("gelaende_namen") or ()) | set(rolle.get("knoten") or ())
    welt = {name: (list(lo), list(hi)) if z_oben else glbbox.nach_welt(lo, hi, up_axis=up_axis)
            for name, lo, hi in alle}
    gel, bau, umfeld, strassen = [], [], [], []
    for name, _, _ in alle:
        if name in gelaende_namen:
            gel.append(name)
        elif any(w in STRASSEN_WOERTER for w in _wortweise(name)):
            strassen.append(name)
        elif ist_umfeld(name):
            umfeld.append(name)
        else:
            bau.append(name)
    dreiecke, hoehe_aus = None, "keine"
    if gel:
        try:
            dreiecke = _dreiecke(js, binaer, set(gel), up_axis=up_axis)
        except (KeyError, ValueError, IndexError, struct.error):
            dreiecke = None
        hoehe_aus = "dreiecke" if dreiecke else "box"
    gelaende = Gelaende([welt[n] for n in gel], dreiecke)
    haupt = box.get("bbox_bauwerk")
    # A0301 Runde 3: je Bauteil sein echter Grundriss aus den Dreiecken (sonst None: die Box gilt), damit die
    # Gruppierung einen Stoss beweisen kann; ein Teil, das seine Box nicht ausfüllt (U, L als ein Netz), wird
    # so nicht mehr mit dem Nachbarn in seinem Hof verwechselt.
    grundrisse = grundrisse_im_glb(js, binaer, set(bau), up_axis=up_axis) if binaer is not None else {}
    return {"gelaende": gelaende, "gelaende_namen": sorted(gel),
            "bauwerk_boxen": [welt[n] for n in bau], "haupt_box": haupt,
            "bauwerk_grundrisse": [grundrisse.get(n) for n in bau],
            "umfeld_boxen": [welt[n] for n in umfeld], "umfeld_namen": sorted(umfeld),
            "strassen_boxen": [welt[n] for n in strassen], "strassen_namen": sorted(strassen),
            "hoehe_aus": hoehe_aus}


# ============================================================ Stellvertreter weglassen, in Worten merken (A1804)
#
# Kegel, Kugeln und Platten als Baum, Hecke, Mensch oder Auto liest das KI-Bild als Kegel, Kugeln und Platten und
# hält sie fest. Der Grundrender lässt sie weg (Bild, Tiefe, Linien, Material-ID); Ort und Höhe reisen als Worte.
# Das Modell bleibt, wie es ist: Der Runner blendet nur aus.

#: So viele Dreiecke hat ein einfaches Stück höchstens (Kugel aus 32 x 16 Feldern: 960). Was feiner modelliert
#: ist, ist kein Stellvertreter und bleibt im Bild.
STELLVERTRETER_DREIECKE_HOECHSTENS = 5000
#: Art -> (Wörter auf Wortgrenzen, grösste waagrechte Länge m, grösste Höhe m). Das Mass schützt Bauteile, deren
#: Name eines der Wörter trägt («Auto_Halle»).
_STELLVERTRETER_DINGE = (
    ("mensch", ("person", "personen", "mensch", "menschen", "figur", "people", "human", "staffage"), 2.5, 2.3),
    ("auto", ("auto", "autos", "pkw", "car", "cars", "fahrzeug", "fahrzeuge", "vehicle"), 7.0, 3.2),
    ("moebel", ("moebel", "möbel", "stuhl", "stuehle", "stühle", "tisch", "sofa", "sessel", "liege", "gartenbank",
                "sitzbank", "parkbank", "sonnenschirm", "furniture", "chair", "table"), 4.0, 3.0),
    ("gras", ("grasbueschel", "grasbüschel", "grashalm", "grashalme", "halme"), 60.0, 1.5))
_STELLVERTRETER_IFC = ("ifcfurniture", "ifcfurnishingelement")
#: Steht eines davon im Namen von Objekt, Netz oder Material, ist es ein Bauteil: der Unterstand, nicht das Auto; die
#: Stütze, nicht der Baum. Wortteile, Umlaute aufgelöst. Lieber ein Kegel zu viel im Bild als ein Vordach zu wenig.
_BAUTEIL_TEILE = (
    "unterstand", "garage", "abstellplatz", "parkplatz", "carport", "aufzug", "wand", "mauer", "stuetze", "saeule",
    "pfosten", "pfeiler", "traeger", "traege", "balken", "sparren", "rampe", "treppe", "fenster", "gelaender",
    "bruestung", "balkon", "terrasse", "pergola", "laubengang", "loggia", "fassade", "sockel", "fundament", "dach",
    "platte", "decke", "markise", "geruest", "schleuse", "relief", "podest", "schrank", "geschoss", "gebaeude",
    "gaube", "kamin", "attika", "tragwerk", "konstruktion", "verkleidung", "schalung", "paneel", "lamelle", "zaun",
    "bruecke", "halle", "column", "pillar", "facade", "railing", "canopy", "stair", "window", "building", "ceiling",
    "balcony", "bridge", "stahl", "steel", "beton", "concrete")
#: Zu kurz für Wortteile («outdoor», «Hausbaum»): nur als ganzes Wort.
_BAUTEIL_GANZ = frozenset((
    "tor", "tuer", "lift", "haus", "efh", "mfh", "bau", "steg", "laube", "roof", "wall", "slab", "floor", "beam",
    "post", "door", "gate", "ramp", "fence", "house", "truss", "panel", "rahmen", "frame", "glas", "glass", "rohr"))
#: IFC-Klassen, die Pflanze, Möbel oder «irgendein Ding» sind. Jede andere Klasse ist ein Bauteil.
_IFC_KEIN_BAUTEIL = ("ifcfurniture", "ifcfurnishingelement", "ifcgeographicelement", "ifcbuildingelementproxy")
_NADELWOERTER = ("tanne", "fichte", "foehre", "föhre", "kiefer", "nadelbaum", "nadel", "conifer", "pine", "spruce")
_HECKENWOERTER = ("hecke", "hedge")
_STRAUCHWOERTER = ("strauch", "straeucher", "sträucher", "busch", "bush", "shrub")
_STAMMWOERTER = ("stamm", "trunk")
#: Stoffe eines Baums, die für sich allein kein Vegetationswort sind.
_PFLANZENSTOFFE = frozenset(("rinde", "bark", "stamm", "trunk", "laub", "blatt", "blaetter", "leaf", "leaves",
                             "nadel", "nadeln", "ast", "aeste", "krone"))
PFLANZEN = ("laubbaum", "nadelbaum", "hecke", "strauch")
#: Wörter, die über das Ding nichts Fremdes sagen: Lage, Grösse, Farbe, Zählung, Allerweltsnamen eines Exports.
#: «am», «bei», «Familie» fehlen mit Absicht: Dort steht das Teil neben dem Baum oder heisst nur so.
_FUELLWOERTER = frozenset((
    "nord", "sued", "ost", "west", "nordost", "nordwest", "suedost", "suedwest", "links", "rechts", "vorne", "hinten",
    "mitte", "north", "south", "east", "left", "right", "front", "back", "gross", "klein", "mittel", "big", "small",
    "large", "nr", "typ", "type", "variante", "kopie", "copy", "garten", "mesh", "netz", "object", "objekt", "kegel",
    "cone", "kugel", "sphere", "icosphere", "ifcfurniture", "ifcfurnishingelement", "ifcgeographicelement",
    "ifcbuildingelementproxy", "material", "farbe", "color", "colour", "standard", "default", "lack", "stoff"))
_FARBE = re.compile(r"(hell|dunkel|light|dark)?(gruen|braun|rot|blau|gelb|grau|weiss|schwarz|beige|orange|green|brown|"
                    r"red|blue|yellow|grey|gray|white|black)|hell|dunkel|light|dark")
_ZAHL = re.compile(r"\d+([.,]\d+)?(mm|cm|m)?|[a-z]|k\d+")
#: Namen, die ein Programm von selbst vergibt. Sie zählen nicht, wenn ein anderer Name des Teils die Sache nennt.
_VORGABENAMEN = frozenset(("cube", "wuerfel", "box", "plane", "circle", "cylinder", "zylinder", "node", "geometry",
                           "shape", "group", "gruppe", "mesh", "netz", "object", "objekt"))
_ART_WORTE = {"laubbaum": ("Laubbaum", "Laubbäume", "deciduous tree", "deciduous trees"),
              "nadelbaum": ("Nadelbaum", "Nadelbäume", "conifer", "conifers"),
              "hecke": ("Hecke", "Hecken", "hedge", "hedges"),
              "strauch": ("Strauch", "Sträucher", "shrub", "shrubs"),
              "mensch": ("Mensch", "Menschen", "", ""), "auto": ("Auto", "Autos", "", ""),
              "moebel": ("Möbelstück", "Möbelstücke", "", ""), "gras": ("Grasstück", "Grasstücke", "", "")}
_SEITE_WORTE = {"links": ("links vom Haus", "to the left of the house"),
                "rechts": ("rechts vom Haus", "to the right of the house"),
                "hinter": ("hinter dem Haus", "behind the house"),
                "vor": ("vor dem Haus", "in front of the house")}
_ZAHLWORT = {1: ("ein", "one"), 2: ("zwei", "two"), 3: ("drei", "three"), 4: ("vier", "four"), 5: ("fünf", "five"),
             6: ("sechs", "six")}


def _schlicht(name) -> str:
    n = str(name or "").lower()
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        n = n.replace(a, b)
    return n


def _bauteilwort(namen) -> str | None:
    """Das erste Wort, das ein Bauteil nennt, sonst ``None``."""
    for n in namen:
        for w in _wortweise(_schlicht(n)):
            if w in _BAUTEIL_GANZ or any(b in w for b in _BAUTEIL_TEILE):
                return w
            if w.startswith("ifc") and not w.startswith(_IFC_KEIN_BAUTEIL):
                return w
    return None


def _bekannte_woerter() -> frozenset:
    from .maske import UMFELD_WOERTER
    dinge = [w for _a, liste, _l, _h in _STELLVERTRETER_DINGE for w in liste]
    return _FUELLWOERTER | _PFLANZENSTOFFE | {_schlicht(w) for w in (
        *UMFELD_WOERTER, *dinge, *_NADELWOERTER, *_HECKENWOERTER, *_STRAUCHWOERTER, *_STAMMWOERTER)}


def _fremdes_wort(namen, stoffe, stamm: bool) -> str | None:
    """Das erste Wort, das weder Pflanze, Mensch, Auto, Möbel noch Zahl oder Füllwort ist (Runde 4).

    Gefragt wird umgekehrt: Einer Liste der Bauteile fehlt immer ein Wort («Wohnhaus Baum»), und Baum und Busch
    sind auch Familiennamen. Ein unbekanntes Wort heisst darum: Das Teil bleibt stehen.
    """
    bekannt = _bekannte_woerter()

    def fremd(name) -> str | None:
        return next((w for w in _wortweise(_schlicht(name)) if not (
            w in bekannt or w.rstrip("0123456789") in bekannt or _ZAHL.fullmatch(w) or _FARBE.fullmatch(w)
            or (stamm and w in ("holz", "wood")))), None)

    def vorgabe(name) -> bool:
        return all(w.rstrip("0123456789") in _VORGABENAMEN or w.isdigit() for w in _wortweise(_schlicht(name)))

    def nennt_es(name) -> bool:
        return fremd(name) is None and any(w in bekannt - _FUELLWOERTER for w in _wortweise(_schlicht(name)))
    benannt = any(nennt_es(n) for n in namen)
    return next((w for n in [*(n for n in namen if not (benannt and vorgabe(n))), *stoffe]
                 for w in [fremd(n)] if w), None)


#: Eine ebene, senkrechte Fläche über diesem Mass ist eine Wand, kein Baum und kein Auto.
WAND_AB_M = 2.0


def ebene_wand(ecken, flaechen) -> bool:
    """Ob ein Netz eine ebene, senkrechte Fläche hat, die breiter UND höher als :data:`WAND_AB_M` ist (Runde 4).

    Das zweite Netz, unabhängig vom Namen. ``ecken`` in Metern, Z oben; ``flaechen`` als Eckennummern. Flächen in
    derselben Ebene zählen zusammen: Eine Fassade um ihre Fenster herum ist eine Wand.
    """
    if not ecken:
        return False
    mx, my = (sum(e[i] for e in ecken) / len(ecken) for i in (0, 1))
    ebenen: dict[int, list] = {}
    for f in flaechen:
        p = [(ecken[i][0] - mx, ecken[i][1] - my, ecken[i][2]) for i in f]
        nx = ny = nz = 0.0
        for a, b in zip(p, p[1:] + p[:1]):
            nx += (a[1] - b[1]) * (a[2] + b[2])
            ny += (a[2] - b[2]) * (a[0] + b[0])
            nz += (a[0] - b[0]) * (a[1] + b[1])
        lang = math.sqrt(nx * nx + ny * ny + nz * nz)
        if lang < 1e-9 or abs(nz) > 0.05 * lang:           # bis 3 Grad schief gilt als senkrecht
            continue
        w = math.atan2(ny, nx) % math.pi                   # Vorder- und Rückseite derselben Ebene
        nx, ny = math.cos(w), math.sin(w)
        d, grad = nx * p[0][0] + ny * p[0][1], int(math.degrees(w))
        quer = [ny * q[0] - nx * q[1] for q in p]
        neu = [w, d, min(quer), max(quer), min(q[2] for q in p), max(q[2] for q in p)]
        for e in (e for g in (grad, grad - 1, grad + 1) for e in ebenen.get(g, ())):
            if abs(e[0] - w) < 0.02 and abs(e[1] - d) < 0.05:
                e[2:] = [min(e[2], neu[2]), max(e[3], neu[3]), min(e[4], neu[4]), max(e[5], neu[5])]
                neu = e
                break
        else:
            ebenen.setdefault(grad, []).append(neu)
        if neu[3] - neu[2] > WAND_AB_M and neu[5] - neu[4] > WAND_AB_M:
            return True
    return False


def _pflanzenstoff(name) -> bool:
    from .maske import ist_vegetation
    return ist_vegetation(name) or bool(set(_wortweise(_schlicht(name))) & _PFLANZENSTOFFE)


def _pflanzenform(art: str, masse) -> bool:
    """Ob die Kantenlängen zu dieser Pflanze passen; eine Platte ist kein Baum."""
    lang, schmal, hoch = max(masse[0], masse[1]), min(masse[0], masse[1]), masse[2]
    if art == "hecke":
        return hoch >= 0.3 and schmal <= 4.0 and hoch <= 6.0
    return hoch >= 0.3 * lang and lang <= 30.0 and hoch <= 45.0


def _urteil(namen, masse, dreiecke, stoffe) -> tuple[str | None, str | None]:
    """``(Art, Zweifel)`` aus Name, Stoff und Form. Art mit Zweifel: Es heisst so, bleibt aber stehen."""
    from .maske import ist_gelaende, ist_modellbaum
    namen, stoffe = [str(n) for n in namen if n], [str(m) for m in stoffe if m]
    alle = namen + stoffe
    if any(ist_gelaende(n) for n in alle):
        return None, None
    worte = {w for n in alle for w in _wortweise(n)}
    stamm = bool({w for n in namen for w in _wortweise(n)} & set(_STAMMWOERTER))
    art, zweifel = None, None
    if ist_modellbaum(alle) or stamm:
        art = next((a for a, liste in (("hecke", _HECKENWOERTER), ("strauch", _STRAUCHWOERTER),
                                       ("nadelbaum", _NADELWOERTER)) if worte & set(liste)), "laubbaum")
        # Ein Material allein macht nichts zum Baum, das noch anderes trägt: das Dach mit einer Schicht Grün.
        fremd = [m for m in stoffe if not _pflanzenstoff(m)]
        if fremd and (len(stoffe) > 1 or _bauteilstoff(fremd[0], stamm) or not (ist_modellbaum(namen) or stamm)):
            zweifel = f"das Material «{fremd[0]}» ist keine Pflanze"
        elif not worte & set(_STAMMWOERTER) and not _pflanzenform(art, masse):
            zweifel = "die Form ist keine Pflanze"
    else:
        dinge = {w for n in namen for w in _wortweise(n)}
        ifc = any(n.lower().startswith(_STELLVERTRETER_IFC) for n in namen)
        for a, liste, laenge, hoehe in _STELLVERTRETER_DINGE:
            if dinge & set(liste) or (ifc and a == "moebel"):
                art = a
                if max(masse[0], masse[1]) > laenge or masse[2] > hoehe:
                    zweifel = "zu gross dafür"
                elif len(set(stoffe)) > 1:
                    zweifel = "mehrere Materialien in einem Teil"
                break
    if art is None:
        return None, None
    wort = _bauteilwort(alle)
    if wort:
        zweifel = f"der Name nennt ein Bauteil («{wort}»)"
    elif fremd_wort := _fremdes_wort(namen, stoffe, stamm):
        zweifel = f"das Wort «{fremd_wort}» ist unbekannt"
    elif int(dreiecke) > STELLVERTRETER_DREIECKE_HOECHSTENS:
        zweifel = "zu fein modelliert für einen Stellvertreter"
    return art, zweifel


def _bauteilstoff(name, stamm: bool) -> bool:
    """Putz, Ziegel, Beton, Stein, Blech: nie eine Pflanze. Holz nur am Stamm."""
    from .stimmung import stoff_fuer
    stoff = stoff_fuer(name)
    return stoff is not None and not (stamm and stoff["art"] == "holz")


def stellvertreter_art(namen, masse, dreiecke, stoffe=()) -> str | None:
    """Welcher Stellvertreter ein Netz nach Name, Stoff und Form sein KANN (``laubbaum``, ``mensch`` ...).

    Das allein lässt nie etwas weg: Ob es freisteht, sagt erst :func:`waehle_stellvertreter`. ``masse``:
    Kantenlängen der Box in Metern. Gelände geht immer vor.
    """
    art, zweifel = _urteil(namen, masse, dreiecke, stoffe)
    return None if zweifel else art


#: Näher als das ist berührt: Eine Stütze endet im Modell oft knapp unter ihrem Dach.
BERUEHRT_M = 0.15
#: Bis zu diesem Abstand wird am echten Netz gemessen; was darüber liegt, steht mit höchstens diesem Wert da.
NAH_AM_HAUS_M = 2.0
#: Liegt so knapp darüber ein Bauteil, trägt das Teil es vielleicht.
TRAEGT_M = 0.5
#: Eine Platte bis zu dieser Dicke, nah am Boden, ist Weg oder Vorplatz: Darauf steht man frei.
BODENPLATTE_DICK_M, BODENPLATTE_HOCH_M = 0.6, 1.0


def _box_abstand(a, b) -> float:
    return math.sqrt(sum(max(b["lo"][i] - a["hi"][i], a["lo"][i] - b["hi"][i], 0.0) ** 2 for i in range(3)))


def _im_grundriss(a, b) -> bool:
    return all(a["lo"][i] < b["hi"][i] and b["lo"][i] < a["hi"][i] for i in (0, 1))


def _hat_stammwort(t) -> bool:
    return any(w in _STAMMWOERTER for n in [*(t.get("namen") or ()), *(t.get("stoffe") or ())] for w in _wortweise(n))


_BAUMARTEN = ("laubbaum", "nadelbaum", "strauch")


def _ein_baum(s, t) -> bool:
    """Stamm und Krone, oder zwei Kegel übereinander: Ihre Mitten liegen im Grundriss ineinander."""
    if s["art"] not in _BAUMARTEN or t["art"] not in _BAUMARTEN:
        return False
    weit = math.hypot(*((s["lo"][i] + s["hi"][i] - t["lo"][i] - t["hi"][i]) / 2 for i in (0, 1)))
    breit = max(q["hi"][i] - q["lo"][i] for q in (s, t) for i in (0, 1))
    luecke = max(s["lo"][2] - t["hi"][2], t["lo"][2] - s["hi"][2])
    return luecke <= TRAEGT_M and weit <= breit * (0.5 if _hat_stammwort(s) != _hat_stammwort(t) else 0.25)


def waehle_stellvertreter(teile, *, boden=None, nah=None, abstand=None) -> list[dict]:
    """Welche Teile sicher freistehende Stellvertreter sind; im Zweifel bleibt ein Teil stehen (Runde 3).

    ``teile`` ist ``[{name, namen (Objekt, Netz), stoffe (Materialien), lo, hi, dreiecke, wand}, ...]`` OHNE
    Gelände; ``wand`` nach :func:`ebene_wand`.
    ``boden(x, y)`` nennt die Geländehöhe, sonst gilt die Unterkante des tiefsten Teils. ``nah(i, j)`` sagt an den
    echten Netzen, ob sich zwei Teile berühren; ohne es entscheiden die Boxen, also öfter für «stehen lassen».
    ``abstand(i, j, bis)`` misst an den Netzen den Abstand zum Haus, wo die Boxen näher als :data:`NAH_AM_HAUS_M` liegen (``None``: weiter als ``bis``).

    Returns:
        Je Teil ``{art, weg, grund, bodenplatte, haus, abstand_haus_m, naechstes}``. ``art`` ist ``None`` bei allem,
        was nicht einmal so heisst. ``haus``: ob es als Bauteil zählt.
    """
    n = len(teile)
    aus = []
    for t in teile:
        art, zweifel = _urteil(t["namen"], [t["hi"][i] - t["lo"][i] for i in range(3)], t.get("dreiecke") or 0,
                               t.get("stoffe") or ())
        if art is not None and not zweifel and t.get("wand"):
            zweifel = "es hat ebene Wände"
        aus.append({"art": art, "weg": art is not None and not zweifel, "grund": zweifel, "bodenplatte": False,
                    "haus": art is None or bool(zweifel), "abstand_haus_m": None, "naechstes": None})
    tiefstes = min((t["lo"][2] for t in teile), default=0.0)
    for t, u in zip(teile, aus):
        dick, schmal = t["hi"][2] - t["lo"][2], min(t["hi"][i] - t["lo"][i] for i in (0, 1))
        if u["art"] is None and dick <= min(BODENPLATTE_DICK_M, 0.5 * schmal):
            z = boden((t["lo"][0] + t["hi"][0]) / 2, (t["lo"][1] + t["hi"][1]) / 2) if boden else None
            u["bodenplatte"] = t["hi"][2] <= (tiefstes if z is None else z) + BODENPLATTE_HOCH_M
    mit_art = [dict(t, art=u["art"]) for t, u in zip(teile, aus)]
    gruppe = list(range(n))

    def wurzel(i):
        while gruppe[i] != i:
            i = gruppe[i]
        return i
    kand = [i for i in range(n) if aus[i]["weg"]]
    for k, i in enumerate(kand):
        for j in kand[k + 1:]:
            gleich = aus[i]["art"] == aus[j]["art"] and aus[i]["art"] not in PFLANZEN \
                and _box_abstand(teile[i], teile[j]) <= BERUEHRT_M
            if gleich or _ein_baum(mit_art[i], mit_art[j]):
                gruppe[wurzel(j)] = wurzel(i)
    ganze: dict[int, list[int]] = {}
    for i in kand:
        ganze.setdefault(wurzel(i), []).append(i)

    def beruehrt(i, j) -> str | None:
        a, b = teile[i], teile[j]
        steht_darauf = aus[j]["bodenplatte"] and a["hi"][2] > b["hi"][2] and a["lo"][2] >= b["lo"][2] - BERUEHRT_M
        if not steht_darauf and _box_abstand(a, b) <= BERUEHRT_M and (nah is None or nah(i, j)):
            return "berührt"
        if _im_grundriss(a, b) and 0.0 <= b["lo"][2] - a["hi"][2] <= TRAEGT_M:
            return "trägt vielleicht"
        return None

    def behalten(g, grund, haus):
        for i in ganze.pop(g):
            aus[i].update(weg=False, grund=grund, haus=haus)

    for g in list(ganze):
        # EIN STAMM ALLEIN ohne Pflanzenwort daneben kann eine Stütze sein.
        if all(_hat_stammwort(teile[i]) and not _vegetation_ausser_stamm(teile[i]) for i in ganze[g]):
            behalten(g, "ein Stamm ohne Krone kann eine Stütze sein", True)

    def uebereinander(i, j) -> bool:
        a, b = teile[i], teile[j]
        return _im_grundriss(a, b) and (a["hi"][2] <= b["lo"][2] + BERUEHRT_M or b["hi"][2] <= a["lo"][2] + BERUEHRT_M)

    # Zuerst gegen die Bauteile. Danach gegen das eben Behaltene, dort nur, was darunter oder darüber liegt: Zwei
    # Bäume, deren Kronen sich streifen, bleiben zwei Bäume; ein Pfosten «Baum» unter einem Dach «Baum» trägt es.
    gegen, nur_stapel = [j for j in range(n) if aus[j]["haus"]], False
    while gegen:
        behaltene: list[int] = []
        for g in list(ganze):
            treffer = next(((wie, j) for i in ganze[g] for j in gegen if not nur_stapel or uebereinander(i, j)
                            for wie in [beruehrt(i, j)] if wie), None)
            if treffer:
                behaltene += ganze[g]
                behalten(g, f"es {treffer[0]} «{teile[treffer[1]]['name']}»", True)
        gegen, nur_stapel = behaltene, True
    bau = [j for j in range(n) if aus[j]["haus"] and not aus[j]["bodenplatte"]]
    for i in range(n):
        if aus[i]["art"] is None or not bau:
            continue
        paare = sorted((_box_abstand(teile[i], teile[j]), j) for j in bau if j != i)
        weit, j = paare[0] if paare else (None, None)
        if j is not None and aus[i]["weg"] and abstand is not None and weit < NAH_AM_HAUS_M:
            # Die Box ist nie weiter weg als das Netz: Wer mit der Box schon weiter liegt, muss nicht gemessen werden.
            netz, wer = NAH_AM_HAUS_M, j
            for box, k in paare:
                if box >= netz:
                    break
                d = abstand(i, k, netz)
                if d is not None and d < netz:
                    netz, wer = d, k
            weit, j = netz, wer
        if j is not None:
            aus[i].update(abstand_haus_m=round(weit, 2), naechstes=str(teile[j]["name"]))
    for u in aus:
        if u["weg"]:
            u["grund"] = f"{_ART_WORTE[u['art']][0]} nach Name, Material und Form, freistehend"
    return aus


def _vegetation_ausser_stamm(t) -> bool:
    from .maske import ist_vegetation
    for n in [*(t.get("namen") or ()), *(t.get("stoffe") or ())]:
        rest = [w for w in _wortweise(n) if w not in _STAMMWOERTER]
        if ist_vegetation(" ".join(rest)) or set(rest) & set(_NADELWOERTER):
            return True
    return False


def liste_der_stellvertreter(teile, urteile) -> dict:
    """Für den Blender-Bericht: jedes weggelassene Teil mit Name, Grund und Abstand, und jeder Zweifelsfall."""
    def eintrag(t, u):
        return {"name": str(t["name"]), "art": u["art"], "grund": u["grund"], "abstand_haus_m": u["abstand_haus_m"],
                "naechstes_bauteil": u["naechstes"]}
    paare = [(t, u) for t, u in zip(teile, urteile) if u["art"] is not None]
    bleibt = [eintrag(t, u) for t, u in paare if not u["weg"]]
    satz = ""
    if bleibt:
        namen = ", ".join(f"«{b['name']}» ({b['grund']})" for b in bleibt[:3])
        mehr = f" und {len(bleibt) - 3} weitere" if len(bleibt) > 3 else ""
        satz = f"Im Zweifel stehen geblieben: {namen}{mehr}."
    return {"teile": [eintrag(t, u) for t, u in paare if u["weg"]], "stehen_geblieben": bleibt, "satz": satz}


def _stuecke_vereinen(teile) -> list[dict]:
    """Stamm und Krone sind EIN Baum (:func:`_ein_baum`), auch wenn nur die Krone «Tanne» heisst."""
    aus: list[dict] = []
    # Die breiten Teile (Kronen) zuerst; ein Stamm fällt danach in seine Krone.
    for t in sorted(teile, key=lambda t: -(t["hi"][0] - t["lo"][0])):
        for s in aus:
            if _ein_baum(s, t):
                s["lo"] = [min(a, b) for a, b in zip(s["lo"], t["lo"])]
                s["hi"] = [max(a, b) for a, b in zip(s["hi"], t["hi"])]
                if t["art"] == "nadelbaum":
                    s["art"] = "nadelbaum"
                break
        else:
            aus.append({"art": t["art"], "namen": list(t.get("namen") or ()), "lo": [float(v) for v in t["lo"]],
                        "hi": [float(v) for v in t["hi"]]})
    for s in aus:
        del s["namen"]
    return aus


def _seite_im_bild(rahmen, lo, hi, haus) -> tuple[str | None, bool]:
    """``(links|rechts|vor|hinter, im Bild?)``, von der Kamera aus gesehen."""
    mitte = tuple((a + b) / 2 for a, b in zip(lo, hi))
    punkt = _projiziere(rahmen, mitte)
    ecken = [_projiziere(rahmen, (x, y, z)) for x in (haus[0][0], haus[1][0]) for y in (haus[0][1], haus[1][1])
             for z in (haus[0][2], haus[1][2])]
    if punkt is None or any(e is None for e in ecken):
        return None, False
    im_bild = abs(punkt[0]) <= rahmen["th"]
    if punkt[0] < min(e[0] for e in ecken):
        return "links", im_bild
    if punkt[0] > max(e[0] for e in ecken):
        return "rechts", im_bild
    a, v = rahmen["auge"], rahmen["vorw"]
    tiefe = lambda p: sum((p[i] - a[i]) * v[i] for i in range(3))  # noqa: E731
    haus_mitte = tuple((haus[0][i] + haus[1][i]) / 2 for i in range(3))
    return ("hinter" if tiefe(mitte) > tiefe(haus_mitte) else "vor"), im_bild


def stellvertreter_in_worten(teile, kamera: dict, haus_box, *, seitenverhaeltnis: float | None = None,
                             ersetzt=()) -> dict | None:
    """Was weggelassen wurde: Zahl, Seite, Höhe und Abstand zum Haus, als Zahlen und als Worte.

    ``teile`` ist ``[{art, namen, lo, hi}, ...]`` (Weltkoordinaten, Z oben), ``haus_box`` die Box des Bauwerks,
    ``ersetzt`` die Orte ``(x, y)``, an denen ein gescannter Baum steht («hochwertig»): Er braucht keine Worte.

    Returns:
        ``{anzahl, stuecke, worte, prompt_en, satz}``, ``None`` ohne Teile. ``prompt_en`` nennt nur Pflanzen, die
        im Bild der Kamera stünden, nie ein Bauteil; Menschen, Autos und Möbel nennt der ``satz``.
    """
    stuecke = [s for s in _stuecke_vereinen(teile) if not any(
        math.hypot((s["lo"][0] + s["hi"][0]) / 2 - x, (s["lo"][1] + s["hi"][1]) / 2 - y) < 0.5 for x, y in ersetzt)]
    if not stuecke:
        return None
    rahmen = kamera_rahmen(kamera or {}, seitenverhaeltnis=seitenverhaeltnis) if haus_box else None
    anzahl: dict[str, int] = {}
    gruppen: dict[tuple, list] = {}
    draussen = 0
    for s in stuecke:
        anzahl[s["art"]] = anzahl.get(s["art"], 0) + 1
        s["hoehe_m"] = round(s["hi"][2] - s["lo"][2], 2)
        s["seite"], s["im_bild"] = (_seite_im_bild(rahmen, s["lo"], s["hi"], haus_box) if rahmen else (None, False))
        if haus_box:
            s["abstand_m"] = round(_abstand_box((s["lo"][0] + s["hi"][0]) / 2, (s["lo"][1] + s["hi"][1]) / 2,
                                                _box2(haus_box)), 1)
        s["lo"], s["hi"] = ([round(v, 2) for v in s[k]] for k in ("lo", "hi"))
        if s["im_bild"]:
            gruppen.setdefault((s["art"], s["seite"]), []).append(s)
        else:
            draussen += 1
    worte, englisch = [], []
    reihe = ["links", "rechts", "vor", "hinter"]
    for (art, seite), g in sorted(gruppen.items(), key=lambda k: (list(_ART_WORTE).index(k[0][0]),
                                                                  reihe.index(k[0][1]))):
        n, i = len(g), int(len(g) > 1)
        hoch = max(1, round(sum(s["hoehe_m"] for s in g) / n))
        weit = max(1, round(sum(s["abstand_m"] for s in g) / n))
        zahl = _ZAHLWORT.get(n, (str(n), str(n)))
        eine = "eine" if (n, art) == (1, "hecke") else zahl[0]
        worte.append(f"{eine} {_ART_WORTE[art][i]} {_SEITE_WORTE[seite][0]}, etwa {hoch} m hoch")
        if art in PFLANZEN:
            englisch.append(f"{zahl[1]} {_ART_WORTE[art][2 + i]} {_SEITE_WORTE[seite][1]}, about {hoch} m tall, "
                            f"about {weit} m away from it")
    liste = ", ".join(f"{n} {_ART_WORTE[a][int(n > 1)]}" for a, n in sorted(
        anzahl.items(), key=lambda k: list(_ART_WORTE).index(k[0])))
    satz = f"Weggelassen: {liste}. Das Modell ist unverändert, einfache Formen stehen nur nicht im Grundrender."
    if worte:
        satz += f" Als Worte: {'; '.join(worte)}."
    if draussen:
        satz += f" {draussen} davon stand{'en' if draussen > 1 else ''} ausserhalb des Bilds."
    return {"anzahl": anzahl, "stuecke": stuecke, "worte": worte, "prompt_en": ", ".join(englisch), "satz": satz}


# ============================================================ «hochwertig»: gescannte Bäume am Ort des Architekten

#: Was niedriger ist, bestimmt nicht, wo «links vom Haus» beginnt (wie im Runner). Abstand halten die Bäume auch davon.
HAUS_TEIL_AB_M = 1.5


def baeume_und_haus(pfad, *, up_axis: str = "Y", gelaende_namen=(), boden=None) -> tuple[list[dict], list]:
    """``(Bäume [{x, y, hoehe_m, art}, ...], Boxen aller Teile, die stehen)`` in Weltkoordinaten (Z oben).

    Die Bauwerksbox des Laufs schliesst die Bäume des Modells ein; an ihr gemessen stünde jeder Baum im Haus. Zu den
    Boxen gehören auch Dachplatte und Balkon, nur Wege und Vorplätze nicht (:func:`waehle_stellvertreter`).
    """
    from . import glbbox
    from .maske import ist_gelaende
    js, binaer = _glb_teile(pfad)
    netze, stoffe, zugriffe = (js.get(k) or [] for k in ("meshes", "materials", "accessors"))
    je_knoten: dict[str, dict] = {}
    for k in js.get("nodes") or ():
        if isinstance(k.get("mesh"), int) and k["mesh"] < len(netze):
            netz = netze[k["mesh"]]
            e = je_knoten.setdefault(str(k.get("name")), {"namen": set(), "stoffe": set(), "dreiecke": 0})
            e["namen"].update(filter(None, [k.get("name"), netz.get("name")]))
            for p in netz.get("primitives") or ():
                if isinstance(p.get("material"), int) and p["material"] < len(stoffe):
                    e["stoffe"].add(stoffe[p["material"]].get("name"))
                z = p.get("indices", (p.get("attributes") or {}).get("POSITION"))
                if isinstance(z, int) and z < len(zugriffe):
                    e["dreiecke"] += int(zugriffe[z].get("count") or 0) // 3
    z_oben = str(up_axis).strip().upper() == "Z"
    teile = []
    for name, lo, hi in glbbox.knotenboxen(js)["knoten"]:
        e = je_knoten.get(str(name)) or {"namen": {str(name)}, "stoffe": set(), "dreiecke": 0}
        namen, mats = sorted(e["namen"]), sorted(filter(None, e["stoffe"]))
        if name in gelaende_namen or any(ist_gelaende(n) for n in namen + mats):
            continue
        lo, hi = (list(lo), list(hi)) if z_oben else map(list, glbbox.nach_welt(lo, hi, up_axis=up_axis))
        teile.append({"name": str(name), "namen": namen, "stoffe": mats, "lo": lo, "hi": hi, "dreiecke": e["dreiecke"]})
    # Dieselbe Wandprobe wie im Runner. Ein unlesbares Netz gilt als Wand: Dort steht lieber kein Baum.
    fraglich = {t["name"] for t in teile if stellvertreter_art(
        t["namen"], [t["hi"][i] - t["lo"][i] for i in range(3)], t["dreiecke"], t["stoffe"])}
    formen = _dreiecke_je_knoten(js, binaer, fraglich, up_axis=up_axis) if fraglich and binaer is not None else {}
    for t in teile:
        if t["name"] in fraglich:
            d = formen.get(t["name"])
            t["wand"] = d is None or ebene_wand([e for f in d for e in f],
                                                [(k, k + 1, k + 2) for k in range(0, 3 * len(d), 3)])
    urteile = waehle_stellvertreter(teile, boden=boden)
    haus = [(t["lo"], t["hi"]) for t, u in zip(teile, urteile) if not u["weg"] and not u["bodenplatte"]]
    baeume = [dict(t, art=u["art"]) for t, u in zip(teile, urteile) if u["weg"] and u["art"] in ("laubbaum", "nadelbaum")]
    return [{"x": round((s["lo"][0] + s["hi"][0]) / 2, 3), "y": round((s["lo"][1] + s["hi"][1]) / 2, 3),
             "hoehe_m": round(s["hi"][2] - s["lo"][2], 2), "art": s["art"]} for s in _stuecke_vereinen(baeume)], haus


def plane_baeume_am_modell(baeume, *, gelaende, haupt_box, bauwerk_boxen, kameras, seed: int = 0,
                           seitenverhaeltnis: float | None = None) -> dict:
    """«Hochwertig» (A1804): höchstens :data:`HOCHWERTIG_HOECHSTENS` CC0-Bäume, nur an den Orten des Modells.

    Nie vor Öffnung, Stütze oder Dachkante: Ein Baum, dessen Bild (Krone samt :data:`SICHT_RAND_M`) das Bild des
    Hauses in einer Kamera streift und der nicht ganz dahinter steht, wird verworfen und im Satz genannt.
    """
    plan = {"schema": PLAN_SCHEMA, "seed": int(seed), "dichte": DICHTE_VORGABE, "kategorien": ["baeume"],
            "standort": STANDORT_MODELL, "platzierungen": [], "strasse": None, "wiese": None, "zaehlung": {},
            "ziel": {"baeume": min(len(baeume), HOCHWERTIG_HOECHSTENS)}, "sichtkegel": [], "saetze": [],
            "gruende": {}, "abstand_haus_m": ABSTAND_HAUS_M, "situation": False,
            # Welche Kegel gehen, entscheidet der Runner Teil für Teil (waehle_stellvertreter), nie der Name allein.
            "modellbaeume_ausblenden": False}
    if not baeume:
        plan["saetze"].append("Das Modell hat keinen Baum: ohne Ort des Architekten stellt Visbox keinen.")
        return plan
    haupt = _box2(haupt_box)
    boxen = [_box2(b) for b in bauwerk_boxen]
    rahmen = [r for r in (kamera_rahmen(k, seitenverhaeltnis=seitenverhaeltnis) for k in kameras) if r]
    rng = random.Random(int(seed))
    wahl = [e["id"] for e in vorgaben_der_kategorie("baeume")]
    belegt: list[tuple[float, float, float]] = []
    gruende: dict[str, int] = {}
    # Die nächsten am Haus zuerst: Sie tragen das Bild.
    for b in sorted(baeume, key=lambda b: _abstand_box(b["x"], b["y"], haupt)):
        kennung = wahl[rng.randrange(len(wahl))]
        eintrag = asset(kennung)
        pruefe_lizenz(eintrag)
        lo_h, hi_h = eintrag["hoehe_m"]
        hoehe = min(max(float(b["hoehe_m"]), lo_h), hi_h)
        r = float(eintrag["radius_m"]) * hoehe / hi_h
        z = gelaende.hoehe(b["x"], b["y"]) if gelaende is not None and not gelaende.leer else None
        grund = None
        if len(plan["platzierungen"]) >= HOCHWERTIG_HOECHSTENS:
            grund = f"mehr als {HOCHWERTIG_HOECHSTENS}"
        elif z is None:
            grund = "nicht auf dem Gelände"
        elif any(_abstand_box(b["x"], b["y"], box) < r for box in boxen):
            grund = "die Krone ragte ins Haus"
        elif any(math.hypot(b["x"] - x, b["y"] - y) < 0.7 * (r + rr) for x, y, rr in belegt):
            grund = "zu nah am nächsten Baum"
        elif not rahmen or any(_deckt_haus(k, b["x"], b["y"], z, r, hoehe, box)
                               for k in rahmen for box in (haupt_box, *bauwerk_boxen)):
            grund = "er stünde vor dem Haus"
        if grund:
            gruende[grund] = gruende.get(grund, 0) + 1
            continue
        belegt.append((b["x"], b["y"], r))
        plan["platzierungen"].append({
            "kategorie": "baeume", "asset": kennung, "nr": len(plan["platzierungen"]), "x": b["x"], "y": b["y"],
            "z": round(z, 3), "radius_m": round(r, 2), "drehung_grad": round(rng.uniform(0.0, 360.0), 1),
            "hoehe_m": round(hoehe, 2), "variante": rng.randrange(8)})
    n = len(plan["platzierungen"])
    plan["zaehlung"], plan["gruende"] = {"baeume": n}, {"baeume": gruende}
    plan["saetze"].append(f"Hochwertig: {_mehrzahl(n, 'gescannter Baum', 'gescannte Bäume')} am Ort des Modells"
                          + (". Nicht gestellt: " + ", ".join(f"{z} ({g})" for g, z in sorted(gruende.items()))
                             if gruende else "") + ".")
    return plan


def _deckt_haus(rahmen, x, y, z, r, hoehe, haus) -> bool:
    """Streift das Bild dieses Baums das Bild des Hauses, ohne dass er ganz dahinter steht?"""
    a, v = rahmen["auge"], rahmen["vorw"]
    ecken = [(hx, hy, hz) for hx in (haus[0][0], haus[1][0]) for hy in (haus[0][1], haus[1][1])
             for hz in (haus[0][2], haus[1][2])]
    tiefe = lambda p: sum((p[i] - a[i]) * v[i] for i in range(3))  # noqa: E731
    if tiefe((x, y, z)) - r > max(tiefe(e) for e in ecken):
        return False
    rand = r + SICHT_RAND_M
    if max(tiefe(e) for e in ecken) <= 0.05:
        return False
    baum = [_projiziere(rahmen, (x + s * rand * rahmen["rechts"][0], y + s * rand * rahmen["rechts"][1], z + h))
            for s in (-1, 1) for h in (0.0, hoehe)]
    bild = [_projiziere(rahmen, e) for e in ecken]
    if any(p is None for p in baum + bild):
        return True
    return min(p[0] for p in baum) < max(p[0] for p in bild) and max(p[0] for p in baum) > min(p[0] for p in bild)


def modellbaeume_im_glb(pfad) -> int:
    """Wie viele Netz-Knoten der glb sind Bäume des Modells (:func:`aiimaging.maske.ist_modellbaum`, über Knoten-,
    Netz- und Materialnamen) — die Zahl, die Blender ausblendet, wenn das Umfeld Bäume stellt (Nachprobe 0.3.67)."""
    from . import glbbox
    from .maske import ist_modellbaum
    js = glbbox.lies_gltf_json(pfad)
    netze, stoffe = js.get("meshes") or [], js.get("materials") or []
    n = 0
    for k in js.get("nodes") or ():
        if not isinstance(k.get("mesh"), int) or k["mesh"] >= len(netze):
            continue
        netz = netze[k["mesh"]]
        namen = [k.get("name"), netz.get("name")] + [
            stoffe[pr["material"]].get("name") for pr in netz.get("primitives") or ()
            if isinstance(pr.get("material"), int) and pr["material"] < len(stoffe)]
        n += bool(ist_modellbaum(namen))
    return n


def plane_fuer_glb(pfad, *, wunsch: dict, kameras=None, richtungen=("s", "sSE", "nNW"),
                   up_axis: str = "Y", assets_wahl=None, brennweite_mm: float | None = None,
                   seitenverhaeltnis: float | None = None) -> dict:
    """:func:`plane` für eine glb — Gelände, Bauwerk und (ohne ``kameras``) die Auto-Kameras.

    ``kameras`` ``[{kuerzel, auge, blick_auf?, brennweite_mm?, shift_y?}]`` in Weltkoordinaten;
    ohne sie rechnet ``kameras.kamerasatz`` die Standpunkte der ``richtungen`` auf der Hausbox —
    dieselben, die der Runner später stellt (bzw. die Vogelschau eines Situationsmodells).
    Ein **Situationsmodell** (``kameras.ist_situationsmodell`` auf der Bauwerksbox) plant um die
    einzelnen Bauten im Bild (Ergebnis auf-20261024-358).
    """
    gelesen = lies_glb_umfeld(pfad, up_axis=up_axis)
    haupt = gelesen["haupt_box"]
    if haupt is None:
        plan = plane(gelaende=None, bauwerk_boxen=(), haupt_box=((0, 0), (0, 0)),
                     kategorien=wunsch.get("kategorien") or (), dichte=wunsch.get("dichte",
                     DICHTE_VORGABE), seed=wunsch.get("seed", 0))
        plan["saetze"] = ["Kein Haus in der Datei erkannt — ohne Haus gibt es kein Umfeld."]
        return plan
    from . import kameras as _kameras
    situation = bool(_kameras.ist_situationsmodell(haupt).get("ja"))
    sv = float(seitenverhaeltnis or SEITENVERHAELTNIS_VORGABE)
    f = float(brennweite_mm or _kameras.BRENNWEITE_MM)
    if kameras is None:
        if situation:
            satz = _kameras.vogelschau_aus_box(haupt, list(richtungen), brennweite_mm=f,
                                               seitenverhaeltnis=sv)["kameras"]
            kameras = [{"kuerzel": k["kuerzel"], "auge": k["auge"], "blick_auf": k["blick_auf"],
                        "brennweite_mm": f, "seitenverhaeltnis": sv} for k in satz]
        else:
            from . import gelaende as _gelaende              # A1604: dieselbe Kamera wie im Bild
            satz = _gelaende.kamerasatz_ueber_dem_boden(pfad, up_axis, haupt, kuerzel=list(richtungen),
                                                        brennweite_mm=f, seitenverhaeltnis=sv)
            kameras = [{"kuerzel": k["kuerzel"], "auge": k["auge"], "blick_auf": k.get("blick_auf"),
                        "brennweite_mm": f, "seitenverhaeltnis": sv,
                        "shift_mm": k.get("shift_mm")} for k in satz["kameras"]]
    if wunsch.get("standort") == STANDORT_MODELL:
        # A1804 «hochwertig»: die Orte kommen aus dem Modell, nicht aus einem Plan.
        flaeche = gelesen["gelaende"]
        baeume, haus = baeume_und_haus(
            pfad, up_axis=up_axis, gelaende_namen=gelesen["gelaende_namen"],
            boden=flaeche.hoehe if flaeche is not None and not flaeche.leer else None)
        hoch = [b for b in haus if b[1][2] - b[0][2] >= HAUS_TEIL_AB_M]
        haus_box = ([min(b[0][i] for b in hoch) for i in range(3)],
                    [max(b[1][i] for b in hoch) for i in range(3)]) if hoch else haupt
        plan = plane_baeume_am_modell(baeume, gelaende=gelesen["gelaende"], haupt_box=haus_box, bauwerk_boxen=haus,
                                      kameras=kameras, seed=wunsch.get("seed", 0), seitenverhaeltnis=sv)
        return dict(plan, gelaende_namen=gelesen["gelaende_namen"], hoehe_aus=gelesen["hoehe_aus"],
                    modellbaeume_im_modell=modellbaeume_im_glb(pfad))
    plan = plane(gelaende=gelesen["gelaende"], bauwerk_boxen=gelesen["bauwerk_boxen"],
                 haupt_box=haupt, kameras=kameras, kategorien=wunsch.get("kategorien") or (),
                 dichte=wunsch.get("dichte", DICHTE_VORGABE), seed=wunsch.get("seed", 0),
                 anzahl=wunsch.get("anzahl"), umfeld_boxen=gelesen["umfeld_boxen"],
                 strassen_boxen=gelesen["strassen_boxen"], assets_wahl=assets_wahl,
                 situation=situation, seitenverhaeltnis=sv,
                 bauwerk_grundrisse=gelesen.get("bauwerk_grundrisse"))
    plan["gelaende_namen"] = gelesen["gelaende_namen"]
    try:
        plan["modellbaeume_im_modell"] = modellbaeume_im_glb(pfad)
    except Exception:                                              # noqa: BLE001 — nur eine Auskunft
        plan["modellbaeume_im_modell"] = None
    plan["hoehe_aus"] = gelesen["hoehe_aus"]
    if gelesen["hoehe_aus"] == "box" and plan["platzierungen"]:
        plan["saetze"].append("Die Geländehöhe kommt aus der Box des Geländes (die Dreiecke "
                              "waren nicht lesbar) — Blender setzt jedes Stück auf die Fläche.")
    return plan


def fuer_blender(plan: dict, geholt: dict) -> dict:
    """Die Datei für den Runner: Plan und je Asset der Pfad am Heim-PC (nie ins Ergebnis)."""
    assets_aus = {}
    for kennung, g in (geholt.get("assets") or {}).items():
        basis = Path(g["ordner"])
        eintrag = asset(kennung)
        assets_aus[kennung] = {
            "kategorie": eintrag["kategorie"], "art": eintrag["art"],
            "datei": str(basis / g["haupt"]) if g.get("haupt") else None,
            "karten": {k: str(basis / v) for k, v in (g.get("karten") or {}).items()},
            "massstab_m": eintrag.get("massstab_m"),
            "ein_stueck": bool(eintrag.get("ein_stueck")),
            "materialname": material_name(eintrag["kategorie"], kennung, 0).rsplit("_", 1)[0]}
    plan_aus = dict(plan)
    plan_aus["platzierungen"] = [p for p in plan.get("platzierungen") or ()
                                 if p["asset"] in assets_aus]
    if plan_aus.get("strasse") and plan_aus["strasse"].get("asset") \
            and plan_aus["strasse"]["asset"] not in assets_aus:
        plan_aus["strasse"] = dict(plan_aus["strasse"], asset=None)
    if plan_aus.get("wiese") and plan_aus["wiese"]["asset"] not in assets_aus:
        plan_aus["wiese"] = None
    return {"schema": DATEI_SCHEMA, "plan": plan_aus, "assets": assets_aus}


def satz_modellbaeume(n: int) -> str:
    """Der Satz zu den ausgeblendeten Bäumen des Modells (Mac-Befund 25.10.2026)."""
    return (f"{_mehrzahl(n, 'Baum', 'Bäume')} des Modells ausgeblendet — neben den CC0-Bäumen des Umfelds "
            f"{'störte er' if n == 1 else 'störten sie'}; ohne gestellte Bäume bleiben sie im Bild.")


def bericht_fuer_ergebnis(wunsch: dict | None, plan: dict | None, geholt: dict | None, *,
                          freigeschaltet_jetzt: bool, gestellt: dict | None = None) -> dict:
    """``angewandt.umfeld`` — was bestellt, was gestellt, was geladen, mit Lizenz und Quelle.

    Ohne Pfade (Regel 3). ``gestellt`` ist der Befund des Runners (``umfeld`` im
    Blender-Bericht), wenn eine Kamera gerechnet hat.
    """
    aus = {"bestellt": dict(wunsch or {}), "freigeschaltet": bool(freigeschaltet_jetzt),
           "saetze": []}
    if not freigeschaltet_jetzt and not (geholt or {}).get("assets"):
        aus["saetze"].append(satz_gesperrt())
    if plan is not None:
        aus["geplant"] = dict(plan.get("zaehlung") or {})
        aus["strasse"] = bool(plan.get("strasse"))
        aus["wiese"] = bool(plan.get("wiese"))
        if plan.get("modellbaeume_im_modell") is not None:
            # Nachprobe 0.3.67: wie viele Bäume das Modell selbst trägt (Knoten-, Netz- oder Materialname).
            aus["modellbaeume_im_modell"] = plan["modellbaeume_im_modell"]
        aus["saetze"].extend(plan.get("saetze") or ())
    if geholt is not None:
        aus["assets"] = [{"id": k, "label": asset(k)["label"],
                          "quelle": QUELLEN[asset(k)["quelle"]]["name"],
                          "lizenz": asset(k)["lizenz"], "seite": asset(k)["seite"],
                          "geladen_mb": round((g.get("geladen_bytes") or 0) / 1e6, 2)}
                         for k, g in sorted((geholt.get("assets") or {}).items())]
        aus["geladen_mb"] = round((geholt.get("geladen_bytes") or 0) / 1e6, 2)
        aus["saetze"].extend(geholt.get("saetze") or ())
    if gestellt:
        aus["gestellt"] = dict(gestellt)
    return aus
