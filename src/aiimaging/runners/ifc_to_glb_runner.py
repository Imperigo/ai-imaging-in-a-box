#!/usr/bin/env python3
"""RUNNER — IFC (IFC4 oder IFC2X3) → glb. Läuft im `.venv-ifc`, nie im Produkt-Environment.

Warum dieses Skript ein eigener Prozess ist
-------------------------------------------
`ifcopenshell` steht unter LGPL-3.0-or-later. Schwerwiegender: Das ausgelieferte
PyPI-Wheel bindet **CGAL statisch** ein, und die genutzten CGAL-Pakete
(`Nef_polyhedron_3`, `Polygon_mesh_processing`) stehen unter **GPL-3.0-or-later**
(verifiziert am Binary, 2026-08-14). Ein `import ifcopenshell` im Produkt-Environment
würde das Produkt GPL machen.

Die Prozessgrenze löst das: Dieses Skript ist ein eigenständiges Programm in einem
eigenen venv. Es wird aufgerufen, nicht importiert; die Verständigung läuft über Dateien.
Es entsteht eine Aggregation, kein abgeleitetes Werk.

**Dieses Modul darf aus `aiimaging` heraus niemals importiert werden.**
`tests/test_prozessgrenze.py` erzwingt das.

Up-Achse
--------
IFC ist Z-up, glTF 2.0 ist definitionsgemäss Y-up und kennt kein Up-Achsen-Feld. Ohne
Rotation importiert Blender (strikt Y-up → Z-up) den Baukörper **liegend**. Dieser
Runner dreht darum −90° um X und meldet `up_axis: "Y"`.

Aufruf:
    .venv-ifc/bin/python ifc_to_glb_runner.py <in.ifc> <out.glb> [--report r.json]
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
import threading
import time


#: IFC-Produkttypen, die **keine gebaute Substanz** sind und darum nicht in die glb gehören.
#:
#: Am Gerät gefunden (`auf-20260822-32`, 21.08.2026), als Befund *neben* dem eigentlichen
#: Auftrag: Die aus `make_test_ifc.py --raeume` erzeugte glb trägt sieben Meshes — ein
#: `IfcSlab`, vier `IfcWall` und **zwei `IfcSpace`**. Ein `IfcSpace` ist ein Luftvolumen,
#: und als Mesh ist es ein **massiver Quader**. Eine Innenaufnahme steht mitten darin:
#: Die Tiefenkarte sähe eine graue Fläche unmittelbar vor dem Objektiv, und zwar in jedem
#: Raum, in dem je gerendert wird.
#:
#: Jeder Eintrag mit seinem eigenen Grund, denn eine Sammelbegründung lädt zum
#: Weiterwachsen ein:
#:
#: * ``IfcSpace`` — Luft. Die Zone, in der sich jemand aufhält; kein Bauteil.
#: * ``IfcOpeningElement`` — der **Ausschnitt**, nicht das Bauteil. Er wird von der Wand
#:   abgezogen; wer ihn wieder hinzufügt, füllt jedes Fenster und jede Tür mit einem
#:   Block. Bei unserer Testgeometrie kommt er nicht vor, in jeder echten IFC schon.
#: * ``IfcVirtualElement`` — laut Norm ausdrücklich eine nicht-körperliche Grenze.
#: * ``IfcAnnotation``, ``IfcGrid`` — Zeichnungshilfen. Achsen und Beschriftungen sind
#:   nichts, was ein Bildmodell abbilden soll.
#:
#: **Weggelassen wird nichts stillschweigend:** Der Report zählt, was übersprungen wurde,
#: je Typ. Eine Konversion, die Geometrie verschluckt und schweigt, ist genau der Fehler,
#: gegen den dieses Projekt antritt.
NICHT_GEBAUTE_SUBSTANZ = (
    "IfcSpace",
    "IfcOpeningElement",
    "IfcVirtualElement",
    "IfcAnnotation",
    "IfcGrid",
)


#: IFC-Typen, die **Gelände** sind und nicht Bauwerk.
#:
#: **Warum diese Liste hier steht und nicht importiert wird.** Der Runner läuft im
#: ``.venv-ifc`` und darf sich nicht darauf verlassen, das Produkt-Paket zu erreichen —
#: das ist die Prozessgrenze aus Regel 2. Eine Liste an zwei Stellen ist an einer davon
#: bereits falsch; darum prüft ``tests/test_bauwerksbox.py``, dass sie mit
#: ``aiimaging.maske.GELAENDE_MUSTER`` zusammenpasst. **Der Test ersetzt den Import, den
#: es nicht geben darf.**
GELAENDE_TYPEN = ("IfcSite",)


def ist_gelaende_typ(typname: str) -> bool:
    """Ist dieser IFC-Typ Gelände? — dieselbe Frage wie die Maskenregel, eine Ebene früher."""
    return str(typname) in GELAENDE_TYPEN


#: Klassen, die nur dann Gelände sind, wenn die Datei es sagt — mit ``PredefinedType``.
#:
#: **Anlass (Geräteprobe R56, 23.10.2026):** Die Bestellseite liefert ihre Geländefläche ab
#: R57 als ``IfcGeographicElement`` mit ``PredefinedType .TERRAIN.`` (IFC4). Dieselbe Klasse
#: trägt aber auch Bäume — die Klasse allein bleibt darum Umfeld (``maske.UMFELD_KLASSEN``);
#: Gelände ist sie erst mit ``TERRAIN``, oder (IFC2X3 kennt kein ``PredefinedType``, und
#: ``USERDEFINED`` verweist auf ``ObjectType``) mit einem Geländewort in ``ObjectType``
#: oder ``Name`` (:data:`GELAENDE_OBJEKTWOERTER`).
#:
#: **``IfcBuildingElementProxy`` (A1384, 22.12.2026):** Archicad und Blender geben ein ganzes
#: Modell als Proxy aus, auch das Gelände. Die Klasse sagt dort nichts, der Name alles.
GELAENDE_VORDEFINIERT = {"IfcGeographicElement": ("TERRAIN",), "IfcBuildingElementProxy": ()}

#: Geländewörter für ``ObjectType``/``Name`` einer Klasse aus :data:`GELAENDE_VORDEFINIERT`.
#: Eine Teilmenge von ``aiimaging.maske.GELAENDE_WOERTER`` — geprüft in
#: ``tests/test_ifc_terrain_r56.py`` statt importiert (Prozessgrenze). ``site`` fehlt mit
#: Absicht: An einem ``IfcGeographicElement`` sagt es nichts über Boden.
GELAENDE_OBJEKTWOERTER = ("terrain", "gelaende", "gelände", "gelaendeflaeche", "toposolid")

#: Umlaute werden vor dem Vergleich umgeschrieben: «Geländefläche» → ``gelaendeflaeche``. So
#: trifft die Schreibweise mit Umlauten, ohne dass die Wortliste der Maske wächst.
_UMLAUTE = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue"})


def ist_gelaende_element(typname: str, predefined=None, objekttyp=None, name=None) -> bool:
    """Ist dieses Bauteil Gelände? — der Typ (:data:`GELAENDE_TYPEN`), oder eine Klasse aus
    :data:`GELAENDE_VORDEFINIERT` mit ``TERRAIN`` bzw. einem Geländewort. Ohne ifcopenshell."""
    typ = str(typname)
    if ist_gelaende_typ(typ):
        return True
    vordef = GELAENDE_VORDEFINIERT.get(typ)
    if vordef is None:
        return False
    if str(predefined or "").strip().upper() in vordef:
        return True
    import re
    for text in (objekttyp, name):
        woerter = re.split(r"[\s_\-.,;:/\\()\[\]]+", str(text or "").strip().lower())
        if any(w in GELAENDE_OBJEKTWOERTER or w.translate(_UMLAUTE) in GELAENDE_OBJEKTWOERTER
               or w.upper() in vordef for w in woerter if w):
            return True
    return False


def ist_gebaute_substanz(typname: str) -> bool:
    """Gehört ein IFC-Typ in die glb? — dieselbe Frage ohne ``ifcopenshell``.

    Die Konversion selbst fragt mit ``produkt.is_a(...)``, weil das die Vererbung kennt.
    Diese Funktion beantwortet dieselbe Frage für einen blossen Typnamen — und ist damit
    **ohne die Bibliothek prüfbar**, also auch dort, wo es kein `.venv-ifc` gibt.
    """
    return str(typname) not in NICHT_GEBAUTE_SUBSTANZ


#: Wieviel vom IFC-Namen in den Knotennamen darf.
#:
#: **Blender kuerzt Objektnamen bei 63 Byte.** Steht der Name hinten, faellt er dort weg —
#: und mit ihm die einzige Auskunft, die den glb-Export ueberlebt. Er steht darum VOR der
#: GlobalId, und was ueberlaeuft, ist die GlobalId und nicht der Name.
NAME_HOECHSTENS = 24


def _knotenname(produkt) -> str:
    """``IfcSlab_Gelaende_2eYuY4S8…`` — Typ, **Name**, GlobalId.

    Warum der Name mit muss
    -----------------------
    **Gemessen am 26.08.2026.** Der Knotenname war bis dahin ``f"{typ}_{guid}"``, und
    damit ging der IFC-Name beim Export verloren. Auf der Blender-Seite entscheidet aber
    genau er darueber, was Gelaende ist: ``aiimaging.maske.ist_gelaende`` liest den
    **Objektnamen**, weil nach dem glb-Export kein IFC-Typ mehr dasteht.

    Die Folge war an der Testgeometrie mit Gelaende zu sehen: Die Gelaendeplatte ist ein
    ``IfcSlab`` mit dem Namen ``Gelaende`` — der Typfilter dieses Runners
    (``GELAENDE_TYPEN = ("IfcSite",)``) fasst sie nicht, weil die ``IfcSite`` selbst gar
    keine Geometrie traegt, und die Namensregel drueben konnte sie nicht fassen, weil der
    Name nicht mehr dastand. **Beide Filter waren blind, jeder aus einem anderen Grund.**

    Ergebnis: ``bbox_bauwerk`` war gleich der Szenenbox (20 x 20 m statt 8 x 5 m), und der
    Rahmungsriegel des Abholers sah einen Breitenanteil von 1.0, wo 0.4 richtig gewesen
    waere. *Er war damit auf genau dem Fall wirkungslos, fuer den er gebaut wurde.*

    Ein fehlender oder leerer Name ergibt dieselbe Form wie frueher — dann ist nichts zu
    ueberliefern.
    """
    typ = produkt.is_a()
    guid = getattr(produkt, "GlobalId", "") or ""
    roh = (getattr(produkt, "Name", None) or "").strip()
    if not roh:
        return f"{typ}_{guid}"
    # Leerzeichen zu Unterstrichen: `ist_gelaende` zerlegt ohnehin an beidem, aber ein
    # Objektname mit Leerzeichen ist in Blender unhandlich. Sonst bleibt der Name, wie er
    # ist — wer ihn beschneidet, entscheidet ueber eine Regel, die anderswo steht.
    name = "_".join(roh.split())[:NAME_HOECHSTENS]
    return f"{typ}_{name}_{guid}"


#: Woher ein Material der glb stammt. Nur diese eine Quelle kommt hinein.
QUELLE_STIL = "ifc_surface_style"


def ist_stil_aus_der_datei(instance_id) -> bool:
    """Stammt ein Material, das ifcopenshell liefert, aus der Datei — oder von ihm selbst?

    **Gemessen am 08.10.2026** an ``make_test_ifc.py --stile`` (ifcopenshell 0.8.5): Ein
    Bauteil mit ``IfcStyledItem`` bekommt ein Material, dessen ``instance_id`` auf den
    ``IfcSurfaceStyle`` der Datei zeigt (Name «Sichtbeton», Farbe aus der Datei). Ein
    Bauteil **ohne** Stil bekommt trotzdem eines — ``instance_id`` 0, als Name nur die
    Bauteilart («IfcWall», «IfcSlab»), als Farbe ein Grau, das ifcopenshell je Art
    vorgibt (``auf-20261007-259``: Wand 0,9, Decke 0,4, sonst 0,7).

    Diese Vorgaben gehören **nicht** in die glb: Sie sähen nach Modellinformation aus und
    wären keine. Darum entscheidet allein die Kennung.
    """
    try:
        return int(instance_id) > 0
    except (TypeError, ValueError):
        return False


def srgb_zu_linear(k: float) -> float:
    """Eine Farbkomponente von sRGB nach linear — glTF ``baseColorFactor`` ist linear.

    **Angenommen, nicht gemessen:** IFC legt den Farbraum von ``IfcColourRGB`` nicht fest;
    die verbreiteten Erzeuger schreiben die Werte, die man am Bildschirm sieht, also sRGB.
    Ohne Umrechnung käme jede Farbe in Blender zu hell an.
    """
    k = min(max(float(k), 0.0), 1.0)
    return k / 12.92 if k <= 0.04045 else ((k + 0.055) / 1.055) ** 2.4


def _aufrufen(wert):
    """ifcopenshell 0.8 liefert manche Angaben als Methode, ältere als Wert."""
    return wert() if callable(wert) else wert


def _stil_des_materials(modell, material) -> dict | None:
    """Name und Farbe eines Materials — **nur**, wenn es aus der Datei stammt."""
    kennung = _aufrufen(getattr(material, "instance_id", 0))
    if not ist_stil_aus_der_datei(kennung):
        return None
    name = entitaet = None
    try:
        entitaet = modell.by_id(int(kennung))
        name = getattr(entitaet, "Name", None)
    except Exception:                                 # noqa: BLE001 — Name ist Beiwerk
        pass
    if entitaet is not None and entitaet.is_a("IfcSurfaceStyle") and _farbe_des_stils(entitaet) is None:
        # Nur eine Textur, nur eine Brechzahl: ifcopenshell meldet dafür Schwarz (A1384).
        return {"kennung": int(kennung), "name": name or f"Stil-{kennung}",
                "farbe_srgb": None, "durchsicht": None}
    farbe = _aufrufen(getattr(material, "diffuse", None))
    try:
        rgb = [float(_aufrufen(getattr(farbe, k))) for k in ("r", "g", "b")]
    except Exception:                                 # noqa: BLE001
        try:
            rgb = [float(k) for k in _aufrufen(getattr(farbe, "components"))][:3]
        except Exception:                             # noqa: BLE001
            return None                               # ein Stil ohne lesbare Farbe
    durchsicht = _aufrufen(getattr(material, "transparency", None))
    try:
        durchsicht = float(durchsicht)
        durchsicht = None if durchsicht != durchsicht or durchsicht <= 0.0 else durchsicht
    except (TypeError, ValueError):
        durchsicht = None
    return {"kennung": int(kennung),
            "name": (name or _aufrufen(getattr(material, "name", "")) or f"Stil-{kennung}"),
            "farbe_srgb": [round(k, 4) for k in rgb],
            "durchsicht": durchsicht}


#: Zwei Kennzeichen am Material der glb (``extras``), gelesen von ``blender_depth_stage`` (die Probe
#: hält beide Seiten gleich). ``ohne_farbe``: Die Datei nennt keine Farbe, das Grau ist neutral,
#: und die Materialwahl darf es ersetzen. ``zugewiesen``: Der Name kommt aus der Zuweisung am
#: Bauteil; eine Schicht «Terrain» macht eine Bodenplatte nicht zu Gelände (A1384, Runde 2).
KENNZEICHEN = ("ohne_farbe", "zugewiesen")

#: Der Farbwert eines Materials, zu dem die Datei keine Farbe nennt. Ohne ``baseColorFactor``
#: gälte in glTF Weiss; 0,8 ist das Grau, mit dem Blender ein Bauteil ganz ohne Material zeigt.
NEUTRAL_LINEAR = 0.8


# --- Material, das ifcopenshell nicht an die Dreiecke legt (A1384, 22.12.2026) ---------------
#
# ifcopenshell liefert nur den Stil am Körper und die Farbe eines EINZELNEN Materials. Alles
# andere kommt als namenloses Grau an, und bis dahin blieb es weg: ein Material ohne Farbe, eine
# Liste, mehrere Schichten, eine Farbtabelle am Netz, ein Stil an der Hülle des Körpers. Zwei
# Regeln gelten: Der Name bleibt, und eine Farbe steht nur da, wenn die Datei sie nennt.

def _farbe_des_stils(stil) -> tuple | None:
    """``(rgb, durchsicht)`` eines ``IfcSurfaceStyle``; ``None``, wenn er keine Farbe nennt."""
    for e in getattr(stil, "Styles", None) or ():
        if not e.is_a("IfcSurfaceStyleShading"):
            continue
        rgb = [e.SurfaceColour.Red, e.SurfaceColour.Green, e.SurfaceColour.Blue]
        diffus = getattr(e, "DiffuseColour", None)
        if diffus is not None and diffus.is_a("IfcColourRgb"):
            rgb = [diffus.Red, diffus.Green, diffus.Blue]
        elif diffus is not None:
            rgb = [k * diffus.wrappedValue for k in rgb]
        durchsicht = getattr(e, "Transparency", None)
        return [round(float(k), 4) for k in rgb], (float(durchsicht) if durchsicht else None)
    return None


def _stile_am(ding) -> list:
    """Die ``IfcSurfaceStyle`` an einem ``IfcStyledItem``, mit oder ohne Zwischenstufe (IFC2X3)."""
    aus = []
    for s in ding.Styles or ():
        aus += s.Styles if s.is_a("IfcPresentationStyleAssignment") else [s]
    return [s for s in aus if hasattr(s, "is_a") and s.is_a("IfcSurfaceStyle")]


def _eintrag(kennung, name, farbe) -> dict:
    rgb, durchsicht = farbe or (None, None)
    return {"kennung": kennung, "name": name or f"Stil-{kennung}", "farbe_srgb": rgb,
            "durchsicht": durchsicht}


def _eintrag_des_materials(material) -> dict:
    """Name und Farbe eines ``IfcMaterial``. Trägt es einen Stil mit Farbe und Namen, gilt dessen
    Name, wie bei einem Material, das ifcopenshell selbst zuordnet."""
    for bild in getattr(material, "HasRepresentation", None) or ():
        for darstellung in bild.Representations:
            for ding in darstellung.Items:
                for stil in (_stile_am(ding) if ding.is_a("IfcStyledItem") else ()):
                    farbe = _farbe_des_stils(stil)
                    if farbe is not None:
                        return _eintrag(material.id(), stil.Name or material.Name, farbe)
    return _eintrag(material.id(), material.Name, None)


#: Wo ein Sammelbegriff seine Materialien führt.
_MATERIAL_IN = ("ForLayerSet", "ForProfileSet", "MaterialLayers", "MaterialProfiles",
                "MaterialConstituents", "Materials", "Material")


def _einzelne_materialien(auswahl) -> list:
    """Jedes ``IfcMaterial`` hinter einer Zuweisung (Liste, Schichten, Profile, Bestandteile)."""
    if auswahl.is_a("IfcMaterial"):
        return [auswahl]
    aus = []
    for feld in _MATERIAL_IN:
        inhalt = getattr(auswahl, feld, None)
        for e in inhalt if isinstance(inhalt, (tuple, list)) else (inhalt,):
            if e is not None:                          # eine Luftschicht hat kein Material
                aus += _einzelne_materialien(e)
    return aus


def _zugewiesene_materialien(produkt) -> list[dict]:
    """Die Materialien eines Bauteils, jedes einmal: die eigenen, sonst die seines Typs."""
    typen = [rel.RelatingType for feld in ("IsTypedBy", "IsDefinedBy")
             for rel in getattr(produkt, feld, None) or () if rel.is_a("IfcRelDefinesByType")]
    for ding in (produkt, *typen):
        einzelne = {m.id(): m for rel in getattr(ding, "HasAssociations", None) or ()
                    if rel.is_a("IfcRelAssociatesMaterial") and rel.RelatingMaterial is not None
                    for m in _einzelne_materialien(rel.RelatingMaterial)}
        if einzelne:
            return [_eintrag_des_materials(m) for m in einzelne.values()]
    return []


def _ein_stil(materialien: list[dict], oeffnung: bool = False) -> dict | None:
    """Ein Eintrag für ein Bauteil, dessen Flächen selbst nichts sagen.

    Bei mehreren Materialien sagt die Datei nicht, welche Fläche welches trägt. Das Bauteil trägt
    dann alle Namen und nur eine Farbe, in der sich alle einig sind. **Fenster und Türen** bleiben
    ohne Eintrag, solange die Farbe fehlt: «Rahmen + Glas» gälte als Scheibe, und die Wahl
    «fenster» liesse sie aus (``blender_depth_stage._ist_glas``).
    """
    if not materialien:
        return None
    erstes = materialien[0]
    einig = all((m["farbe_srgb"], m["durchsicht"]) == (erstes["farbe_srgb"], erstes["durchsicht"])
                for m in materialien)
    farbe = erstes["farbe_srgb"] if einig else None
    if oeffnung and (farbe is None or len(materialien) > 1):
        return None
    return {"kennung": erstes["kennung"], "farbe_srgb": farbe,
            "durchsicht": erstes["durchsicht"] if einig else None,
            "name": " + ".join(dict.fromkeys(m["name"] for m in materialien))}


def _stil_der_huelle(koerper) -> dict | None:
    """Der Stil an der Hülle eines Körpers statt am Körper; ifcopenshell übergeht ihn."""
    huellen = [getattr(koerper, "Outer", None), *(getattr(koerper, "SbsmBoundary", None) or ()),
               *(getattr(koerper, "FbsmFaces", None) or ())]
    gefunden = [stil for h in huellen if h is not None
                for ding in getattr(h, "StyledByItem", None) or () for stil in _stile_am(ding)]
    if len({s.id() for s in gefunden}) != 1:
        return None
    return _eintrag(gefunden[0].id(), gefunden[0].Name, _farbe_des_stils(gefunden[0]))


def _farbtabelle(netz, n_dreiecke: int, name: str | None, ausgeschnitten: bool = False):
    """``(einträge, nummer je Dreieck)`` aus ``IfcIndexedColourMap``, sonst ``None``.

    Nur wenn die Zahl der Dreiecke stimmt: Dann liefert ifcopenshell sie in der Folge der Datei.
    Ein ausgeschnittenes oder aus Vielecken gebildetes Netz tut das nicht, und eine Farbe auf der
    falschen Fläche wäre schlimmer als keine. Mit nur einer Farbe ist die Folge gleichgültig.
    """
    for karte in getattr(netz, "HasColours", None) or ():
        nummern = [int(k) - 1 for k in karte.ColourIndex]
        farben = karte.Colours.ColourList
        benutzt = sorted(set(nummern))
        if not benutzt or benutzt[0] < 0 or benutzt[-1] >= len(farben):
            return None
        if len(benutzt) > 1 and (ausgeschnitten or len(nummern) != n_dreiecke
                                 or not netz.is_a("IfcTriangulatedFaceSet")):
            return None
        deckung = getattr(karte, "Opacity", None)
        durchsicht = None if deckung is None or deckung >= 1.0 else 1.0 - float(deckung)
        eintraege = []
        for k in benutzt:
            hexwert = "#" + "".join(f"{round(min(max(c, 0.0), 1.0) * 255):02X}" for c in farben[k])
            # DIE DECKUNG GEHÖRT ZUM NAMEN (Runde 2, M3): Eine weisse Wand und eine weisse Scheibe
            # sind zwei Materialien.
            deckt = f", Deckung {round(deckung * 100)} %" if durchsicht else ""
            eintraege.append(_eintrag(karte.id(), f"{name or 'Farbe'} {hexwert}{deckt}",
                                      ([round(float(c), 4) for c in farben[k]], durchsicht)))
        if len(benutzt) == 1:
            return eintraege, [0] * n_dreiecke
        return eintraege, [benutzt.index(k) for k in nummern]
    return None


def _material_nachtragen(modell, produkt, zuordnung, stile: list, koerper, oeffnung: bool):
    """``(zuordnung, stile, n_materialien)``: Dreiecke ohne Stil bekommen, was die Datei an anderer
    Stelle sagt. Was schon einen Stil trägt, bleibt, wie es ist, und die Reihenfolge der Teile auch,
    denn an ihr hängen die Namen der Knoten."""
    import numpy as np  # noqa: PLC0415

    if len(zuordnung) and zuordnung.min() < 0:
        zuordnung, stile = np.where(zuordnung < 0, 0, zuordnung + 1), [None, *stile]
    offen = np.array([s is None for s in stile] or [True], dtype=bool)
    if not offen.any():
        return zuordnung, stile, 0
    materialien = _zugewiesene_materialien(produkt)
    ersatz = _ein_stil(materialien, oeffnung)
    if ersatz:
        ersatz["zugewiesen"] = True
    # EINMAL VOR DER SCHLEIFE: Danach zeigt `zuordnung` auch auf neue Einträge, die `offen` nicht
    # kennt, und beim zweiten Körper bräche der Griff ab (Runde 2, M2).
    offene_dreiecke = offen[zuordnung]
    neu = [ersatz if s is None else s for s in stile] or [ersatz]
    zuordnung = zuordnung.copy()
    for nummer in dict.fromkeys(koerper.tolist()) if len(koerper) == len(zuordnung) else ():
        stellen = np.nonzero((koerper == nummer) & offene_dreiecke)[0]
        if not len(stellen):
            continue
        ding = modell.by_id(nummer)
        tabelle = _farbtabelle(ding, len(stellen), ersatz and ersatz["name"],
                               bool(getattr(produkt, "HasOpenings", None)))
        if tabelle is None:
            huelle = _stil_der_huelle(ding)
            tabelle = huelle and ([huelle], [0] * len(stellen))
        if tabelle:
            zuordnung[stellen] = len(neu) + np.array(tabelle[1], dtype="int64")
            neu += [{**e, "zugewiesen": True} for e in tabelle[0]]
    return zuordnung, neu, len(materialien)


def _glb_material(stil: dict):
    """Das glTF-Material zu einem Stil — **deckend**, auch wenn die Datei Durchsicht nennt.

    Warum deckend: Blender liest im Tiefendurchgang nur Flächen, deren Deckkraft über der
    Alpha-Schwelle liegt. Ein Fenster mit Durchsicht 0,8 verschwände dann aus der
    Soll-Tiefe, und die Prüfung gegen die Geometrie urteilte gegen ein Haus ohne Fenster.
    Die Durchsicht der Datei kommt seit dem 22.10.2026 als **Durchlass**
    (``KHR_materials_transmission``) hinein, nicht als Alpha — :func:`glb_nachtragen`.
    """
    import trimesh                                    # noqa: PLC0415 — nur in diesem Prozess
    srgb = stil["farbe_srgb"]
    farbe = ([NEUTRAL_LINEAR] * 3 if srgb is None else [srgb_zu_linear(k) for k in srgb]) + [1.0]
    return trimesh.visual.material.PBRMaterial(
        name=stil["name"], baseColorFactor=farbe, metallicFactor=0.0,
        roughnessFactor=1.0)


#: Vordefinierte Typen, die ein Bauteil zum Dach machen — dieselben wie
#: ``aiimaging.materialwahl.DACH_TYPEN`` (die Probe in ``tests/test_ifc_merkmale.py`` hält
#: beide Listen gleich; ein Import wäre über die Prozessgrenze, siehe ``GELAENDE_TYPEN``).
DACH_TYPEN = ("ROOF", "ROOFING")

#: ``PredefinedType``-Werte, die nichts sagen und darum nicht in die glb gehen.
NICHTSSAGEND = ("NOTDEFINED", "USERDEFINED")

#: Das Bauteil, zu dem ein Teil gehört (``IfcRelAggregates``), und das Merkmal, das der Teil
#: dadurch trägt. Reihenfolge = Vorrang.
GANZES_ZU_MERKMAL = (
    ("IfcRoof", {"kind": "roof"}),
    ("IfcWindow", {"kind": "opening", "openingType": "fenster"}),
    ("IfcDoor", {"kind": "opening", "openingType": "tuer"}),
)


def knoten_merkmale(typ: str, predefined=None, ganzes: str | None = None, *,
                    objekttyp=None, name=None) -> dict:
    """Die ``extras`` eines Knotens der glb — **ohne ifcopenshell** berechnet.

    **Anlass (Mac-Demolauf 22.10.2026, ``auf-20261022-331``):** Nach dem Export steht von
    einem IFC-Bauteil nur noch der Knotenname da. Blender entscheidet daran die Art
    (``aiimaging.materialwahl.art_von``: Präfix ``IfcSlab`` → «boden»). Eine Dachplatte —
    in ArchiCAD- und Revit-Dateien eine ``IfcSlab`` unter einem ``IfcRoof`` — wurde damit
    zum Boden, ein Fensterteil unter einem ``IfcWindow`` zu «uebrige», und ein Gelände, das
    die ``IfcSite`` selbst trägt, fand ``kosmo_szene.gelaende_in_glb`` nicht, weil es nur
    ``extras.role`` liest.

    Darum trägt jeder Knoten, was die IFC über ihn weiss, in derselben Sprache, die die
    KosmoOrbit-glb schon spricht (``kind``, ``openingType``, ``role``) — gelesen von
    ``art_von`` (``kind`` vor dem Namen) und von ``gelaende_in_glb`` (``role``):

    * ``ifc_type`` — immer; ``PredefinedType`` — wenn er etwas sagt;
    * ``kind: roof`` — für ``IfcRoof``, seine Teile und Platten/Bekleidungen mit
      ``ROOF``/``ROOFING``;
    * ``kind: opening`` mit ``openingType`` ``fenster``/``tuer`` — für ``IfcWindow``,
      ``IfcDoor`` und ihre Teile (Türen bleiben damit «uebrige», Entscheid 113);
    * ``role: ground`` — für Gelände-Typen (:data:`GELAENDE_TYPEN`), und seit R56
      (23.10.2026) für ein ``IfcGeographicElement`` mit ``TERRAIN`` oder Geländewort in
      ``objekttyp``/``name`` (:func:`ist_gelaende_element`).

    Die Geometrie ändert das nicht, nur den JSON-Block der glb.
    """
    typ = str(typ)
    merkmale: dict = {"ifc_type": typ}
    vordef = str(predefined or "").strip().upper()
    if vordef and vordef not in NICHTSSAGEND:
        merkmale["PredefinedType"] = vordef
    ganzes_merkmal = next((m for name, m in GANZES_ZU_MERKMAL
                           if typ == name or ganzes == name), None)
    if ganzes_merkmal is not None:
        merkmale.update(ganzes_merkmal)
    elif typ in ("IfcSlab", "IfcCovering") and vordef in DACH_TYPEN:
        merkmale["kind"] = "roof"
    if ganzes and ganzes != typ:
        merkmale["teil_von"] = ganzes
    if ist_gelaende_element(typ, predefined, objekttyp, name):
        merkmale["role"] = "ground"
    return merkmale


def _ganzes_von(produkt) -> str | None:
    """Der Typ des Bauteils, zu dem ``produkt`` als Teil gehört — nur, wenn es eines aus
    :data:`GANZES_ZU_MERKMAL` ist (``IfcRelAggregates``, eine oder mehrere Stufen)."""
    gesucht = tuple(name for name, _ in GANZES_ZU_MERKMAL)
    gesehen = 0
    teil = produkt
    while teil is not None and gesehen < 8:          # Schutz gegen kaputte Zyklen
        gesehen += 1
        oben = None
        for rel in (getattr(teil, "Decomposes", None) or ()):
            if rel.is_a("IfcRelAggregates"):
                oben = rel.RelatingObject
                break
        if oben is None:
            return None
        treffer = next((name for name in gesucht if oben.is_a(name)), None)
        if treffer is not None:
            return treffer
        teil = oben
    return None


#: Die Erweiterung, mit der glTF Durchlass (Glas) beschreibt.
DURCHLASS_ERWEITERUNG = "KHR_materials_transmission"
#: Die höchste Rauheit eines Materials mit Durchlass (Ergebnis 332) — dieselbe Zahl wie
#: ``blender_depth_stage.GLAS_RAUHEIT_HOECHSTENS`` (die Probe hält beide gleich).
GLAS_RAUHEIT_HOECHSTENS = 0.05


def _kennzeichen(stil: dict) -> dict:
    """Die ``extras`` eines Materials (:data:`KENNZEICHEN`), leer für einen Stil mit Farbe."""
    gesetzt = (stil["farbe_srgb"] is None, bool(stil.get("zugewiesen")))
    return {k: True for k, ist in zip(KENNZEICHEN, gesetzt) if ist}


def glb_nachtragen(pfad, merkmale_je_knoten: dict, durchlass_je_material: dict,
                   stoffe: dict | None = None) -> dict:
    """``extras`` an Knoten und Durchlass an Materialien in eine fertige glb schreiben.

    Geändert wird **nur der JSON-Block** (neu auf vier Bytes aufgefüllt); der Binärblock
    mit der Geometrie wandert unverändert mit. Standardbibliothek allein — darum ohne
    ifcopenshell prüfbar.

    **Durchlass, aber deckend** (22.10.2026, Ablösung von «Durchsicht nur im Bericht»): Ein
    Material, dessen Stil in der Datei eine Durchsicht nennt, bekommt
    ``KHR_materials_transmission`` mit diesem Wert und bleibt ``alphaMode OPAQUE``. Das ist
    dieselbe Form, in der die KosmoOrbit-glb ihr Glas liefert: Die Tiefe sieht die Scheibe
    weiter als Fläche (sie ist nicht durchsichtig im Sinn von Alpha), das Bild sieht Glas.
    Ohne das kam eine Scheibe aus der IFC als hellgraue Platte an.

    ``stoffe`` ist ``{vorläufiger Name: Stil}``. Zwei Materialien der Datei dürfen gleich heissen;
    beim Schreiben unterscheidet sie ein vorläufiger Name, hier bekommt jedes seinen zurück, dazu
    seine Kennzeichen (A1384, Runde 2).

    Returns:
        ``{"knoten": n, "materialien": n}`` — wie viele tatsächlich ergänzt wurden.
    """
    import struct as _struct
    from pathlib import Path as _Path
    pfad = _Path(pfad)
    daten = pfad.read_bytes()
    if len(daten) < 20 or daten[:4] != b"glTF":
        raise ValueError("Keine glb (Kopf 'glTF' fehlt).")
    laenge, art = _struct.unpack_from("<II", daten, 12)
    if art != 0x4E4F534A:
        raise ValueError("Der erste Block der glb ist kein JSON.")
    js = json.loads(daten[20:20 + laenge])
    rest = daten[20 + laenge:]
    n_knoten = n_mat = 0
    for knoten in js.get("nodes") or ():
        zusatz = merkmale_je_knoten.get(knoten.get("name"))
        if zusatz:
            alt = knoten.get("extras") if isinstance(knoten.get("extras"), dict) else {}
            knoten["extras"] = {**alt, **zusatz}
            n_knoten += 1
    for material in js.get("materials") or ():
        wert = durchlass_je_material.get(material.get("name"))
        stil = (stoffe or {}).get(material.get("name"))
        if stil is not None:
            material["name"] = stil["name"]
            if _kennzeichen(stil):
                material["extras"] = _kennzeichen(stil)
        if wert:
            erw = material.setdefault("extensions", {})
            erw[DURCHLASS_ERWEITERUNG] = {"transmissionFactor": round(float(wert), 4)}
            material["alphaMode"] = "OPAQUE"
            # GLAS IST GLATT (Ergebnis 332): Der Stil bringt Rauheit 1,0 mit (`_glb_material`),
            # und eine Scheibe mit Durchlass sah damit aus wie mattes Milchglas.
            pbr = material.setdefault("pbrMetallicRoughness", {})
            pbr["roughnessFactor"] = min(float(pbr.get("roughnessFactor", 1.0)),
                                         GLAS_RAUHEIT_HOECHSTENS)
            n_mat += 1
    if n_mat:
        benutzt = js.setdefault("extensionsUsed", [])
        if DURCHLASS_ERWEITERUNG not in benutzt:
            benutzt.append(DURCHLASS_ERWEITERUNG)
    roh = json.dumps(js, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    roh += b" " * (-len(roh) % 4)
    gesamt = 12 + 8 + len(roh) + len(rest)
    pfad.write_bytes(daten[:4] + _struct.pack("<II", _struct.unpack_from("<I", daten, 4)[0],
                                              gesamt)
                     + _struct.pack("<II", len(roh), 0x4E4F534A) + roh + rest)
    return {"knoten": n_knoten, "materialien": n_mat}


def warnungen_aus_bestand(bestand: dict, n_stile: int, materialien=(),
                          n_mehrere: int = 0, n_unlesbar: int = 0) -> list[str]:
    """Was der Datei fehlt, in Sätzen — **ohne ifcopenshell** aus Zählungen berechnet.

    **Anlass (``auf-20261022-331``):** Die glb des Mac-Demolaufs hatte kein Dach, keine
    Fenster und kein Material, und nichts hat es gesagt: Die Umwandlung lief «ok», weil
    sie alles umwandelte, was die Datei hatte. Dass die Datei selbst unvollständig war
    (ein Export ohne Dächer, Fenster und Stile), sah man erst im Bild. Diese Sätze sagen
    es beim Laden.

    ``bestand`` zählt je IFC-Typ (``IfcWall``, ``IfcRoof``, ``IfcOpeningElement`` …) plus
    ``dachplatten`` (Platten/Bekleidungen mit ``ROOF``/``ROOFING``) und ``fuellungen``
    (``IfcRelFillsElement``).
    """
    n = lambda k: int(bestand.get(k) or 0)              # noqa: E731
    saetze = []
    hat_bau = n("IfcWall") + n("IfcWallStandardCase") + n("IfcSlab") > 0
    if hat_bau and n("IfcRoof") == 0 and n("dachplatten") == 0:
        saetze.append(
            "KEIN DACH IN DER DATEI: Die IFC enthält weder ein IfcRoof noch eine Platte mit "
            "Typ ROOF. Das Bild zeigt das Haus oben offen — Licht fällt ins oberste "
            "Geschoss. Im Autorenprogramm das Dach mit ausgeben.")
    if n("IfcOpeningElement") > 0 and n("fuellungen") == 0:
        saetze.append(
            f"FENSTER NUR ALS LÖCHER: Die IFC hat {n('IfcOpeningElement')} Wandausschnitt(e), "
            "aber kein Fenster und keine Tür füllt sie (kein IfcRelFillsElement). Im Bild "
            "sind die Öffnungen leer — schwarz oder hell, ohne Glas. Im Autorenprogramm "
            "Fenster und Türen mit ausgeben.")
    ohne_farbe = sum(1 for m in materialien if m["farbe_srgb"] is None)
    if ohne_farbe:
        saetze.append(
            f"MATERIAL OHNE FARBE: {ohne_farbe} von {len(materialien)} Materialien der IFC "
            "kommen mit Namen, aber ohne eindeutige Farbe. Diese Bauteile bleiben neutral grau. "
            "Im Autorenprogramm die Oberflächen mit ausgeben, oder das Material in der Visbox "
            "wählen.")
    if n_mehrere:
        saetze.append(
            f"MEHRERE MATERIALIEN AN EINEM BAUTEIL: Bei {n_mehrere} Bauteil(en) nennt die IFC "
            "mehrere Materialien, sagt aber nicht, welche Fläche welches trägt.")
    if n_unlesbar:
        saetze.append(
            f"MATERIAL NICHT LESBAR: Bei {n_unlesbar} Bauteil(en) ist die Angabe zum Material in "
            "der IFC unvollständig. Sie bleiben ohne Material.")
    if hat_bau and n_stile == 0 and not materialien:
        saetze.append(
            "KEINE FARBEN IN DER DATEI: Die IFC trägt keinen Oberflächenstil "
            "(IfcSurfaceStyle); die glb hat darum kein Material. Die Materialwahl am "
            "Render-Knoten wirkt trotzdem; Farben aus dem Modell kommen erst mit einem "
            "Export, der Stile schreibt.")
    return saetze


#: So beginnt eine Fortschrittszeile auf der Fehlerausgabe — dieselbe Zeichenkette wie
#: ``seams.FORTSCHRITT_ZEILE`` (A1383). Der Bericht auf stdout bleibt reines JSON.
FORTSCHRITT_ZEILE = "@fortschritt "

#: Mindestabstand zweier Zählerzeilen in Sekunden. Kurz genug für die Anzeige, lang genug,
#: dass eine Datei mit hunderttausend kleinen Bauteilen nicht am Melden verliert.
FORTSCHRITT_ABSTAND_S = 0.2


def _ausgabe_melder():
    """``(phase, fertig, gesamt) -> None`` — schreibt den Stand auf die Fehlerausgabe.

    Ist die Leitung weg, gibt es niemanden mehr, der auf die glb wartet: Dann endet der
    Prozess, statt für niemanden weiterzurechnen.
    """
    zuletzt = {"phase": None, "zeit": 0.0}

    def melde(phase: str, fertig=None, gesamt=None) -> None:
        jetzt = time.monotonic()
        if (phase == zuletzt["phase"] and fertig != gesamt
                and jetzt - zuletzt["zeit"] < FORTSCHRITT_ABSTAND_S):
            return
        zuletzt.update(phase=phase, zeit=jetzt)
        try:
            sys.stderr.write(FORTSCHRITT_ZEILE + json.dumps(
                {"phase": phase, "fertig": fertig, "gesamt": gesamt}) + "\n")
            sys.stderr.flush()
        except (OSError, ValueError):
            os._exit(1)

    return melde


def _ende_mit_dem_aufrufer() -> None:
    """Den Prozess beenden, sobald die Standardeingabe reisst: Der Aufrufer ist weg (auch hart
    beendet, auch per SIGKILL). Sonst rechnete der Umwandler verwaist weiter."""
    if sys.platform == "linux":
        # Während ifcopenshell eine grosse Datei öffnet, kommt kein Python-Faden dran. Der
        # Kern beendet den Prozess auch dann (PR_SET_PDEATHSIG = 1, SIGKILL = 9).
        try:
            import ctypes  # noqa: PLC0415
            ctypes.CDLL(None).prctl(1, 9, 0, 0, 0)
        except (OSError, AttributeError):
            pass

    def warte():
        try:
            while os.read(0, 4096):
                pass
        except OSError:
            pass
        os._exit(1)

    threading.Thread(target=warte, daemon=True).start()


#: Was in einer IFC ein Körper ist, samt Untertypen. Linien, Punkte und Texte sind keiner.
KOERPER = ("IfcSolidModel", "IfcBooleanResult", "IfcCsgPrimitive3D", "IfcTessellatedItem",
           "IfcFaceBasedSurfaceModel", "IfcShellBasedSurfaceModel", "IfcSectionedSpine", "IfcSurface")

#: Darstellungen, deren Körper nicht das Bauteil selbst ist: Hüllkasten, Freiraum, Hilfsgeometrie.
NICHT_DAS_BAUTEIL = frozenset({"Box", "Clearance", "Reference"})


def _koerper(produkt):
    """Die Körper in den Darstellungen eines Bauteils oder einer Öffnung, einer nach dem andern.

    Ein Verweis ins Leere kostet kein Modell: Fehlt einer Karte ihre Quelle, steht sie selbst für
    den Körper, der hier sein sollte und sich nicht bilden lässt.
    """
    gesehen: set[int] = set()
    halte: list = []                      # sonst gibt Python eine `id` ein zweites Mal aus

    def koerper(items):
        for item in items or ():
            if id(item) in gesehen or len(gesehen) > 10_000:     # eine Karte, die sich selbst enthält
                continue
            gesehen.add(id(item))
            halte.append(item)
            if any(item.is_a(k) for k in KOERPER):
                yield item
            elif item.is_a("IfcMappedItem"):
                quelle = getattr(item.MappingSource, "MappedRepresentation", None)
                if quelle is None:
                    yield item
                else:
                    yield from koerper(quelle.Items)
            elif item.is_a("IfcGeometricSet"):
                yield from koerper(item.Elements)

    for d in produkt.Representation.Representations or ():
        if d.RepresentationIdentifier not in NICHT_DAS_BAUTEIL:
            yield from koerper(d.Items)


def _hat_koerper(produkt) -> bool:
    """Trägt das Bauteil in der Datei einen Körper? Nur dann fehlt etwas, wenn keiner entsteht
    (A1421): Eine Wand, die nur eine Achse hat, sieht auch im CAD niemand als Wand."""
    return next(_koerper(produkt), None) is not None


#: So nennt ifcopenshell im Protokoll ein Bauteil, dessen Öffnungen es nicht abziehen konnte, und
#: eine Form, die es nicht bilden konnte (gemessen am 22.12.2026). 0.8.5 beginnt die Zeile mit
#: «[Error] [Zeit]», 0.9.0 mit «[error] [GEO192] [Zeit]».
ABZUG_GESCHEITERT = re.compile(
    r"^\[error\](?: \[[^\]\n]*\])* Opening subtraction failed for \d+ openings\s*\n#(\d+)=", re.M | re.I)
FORM_GESCHEITERT = re.compile(r"(?:Failed to convert|No operation defined for):\s*\n#(\d+)=")


def _alle(anfang, naechste):
    """``anfang`` und alles, was ``naechste`` davon aus erreicht, jedes einmal, auch bei Kreisen."""
    offen, gesehen = [anfang], set()
    while offen:
        ding = offen.pop()
        if ding is not None and ding.id() not in gesehen:
            gesehen.add(ding.id())
            yield ding
            offen += naechste(ding)


def _teile(bauteil) -> list:
    return [t for r in getattr(bauteil, "IsDecomposedBy", None) or () for t in r.RelatedObjects or ()]


def _ganzes(bauteil) -> list:
    return [r.RelatingObject for r in getattr(bauteil, "Decomposes", None) or ()]


def _oeffnungen(bauteil) -> list:
    """Die Öffnungen eines Bauteils, samt denen des Ganzen, zu dem es als Teil gehört."""
    return [r.RelatedOpeningElement for b in _alle(bauteil, _ganzes) for r in getattr(b, "HasOpenings", None) or ()]


def _steht(bauteil, gebaut: set) -> bool:
    """Ist das Bauteil in der glb, selbst oder mit einem seiner Teile?"""
    return any(b.id() in gebaut for b in _alle(bauteil, _teile))


def _ist_gefuellt(oeffnung, gebaut: set) -> bool:
    """Gehört in diese Öffnung eine Tür oder ein Fenster, sichtbar in der glb oder schon als fehlend gemeldet?"""
    dinge = [r.RelatedBuildingElement for r in getattr(oeffnung, "HasFillings", None) or ()]
    # Was der Umwandler mit Absicht nicht baut (ein gedachtes Bauteil), füllt kein Loch (A1547).
    dinge = [d for d in dinge if d is None or not any(d.is_a(t) for t in NICHT_GEBAUTE_SUBSTANZ)]
    return any(_steht(d, gebaut) or getattr(d, "Representation", None) and _hat_koerper(d) for d in dinge)


#: So weit darf das Bauteil über seine Öffnungen hinausstehen und gilt noch als weggeschnitten, in Metern.
WEGGESCHNITTEN_SPIEL = 0.01


def _deckt(kaesten: list, koerper) -> bool:
    """Reichen die Kästen zusammen in jeder Richtung mindestens so weit wie der Körper?

    Verglichen werden Ausdehnungen, keine Körper: Zwei Löcher an den Enden einer Wand «decken» auch
    das Stück dazwischen. Gefragt wird darum nur bei Bauteilen, die schon leer herauskamen.
    """
    return bool(kaesten) and all(
        min(k[0][i] for k in kaesten) <= koerper[0][i] + WEGGESCHNITTEN_SPIEL
        and max(k[1][i] for k in kaesten) >= koerper[1][i] - WEGGESCHNITTEN_SPIEL
        for i in range(3))


def _in_der_flaeche_gedeckt(loch, fuellungen: list, dicke: int) -> bool:
    """Decken die gefüllten Öffnungen diese leere in der Fläche des Bauteils? Die Dicke zählt nicht.

    ``loch`` und ``fuellungen`` sind Kästen (kleinste, grösste Ecke) im Raum des Bauteils, ``dicke``
    ist die Achse seiner Dicke. Die Fläche wird an allen Kanten in Felder geteilt; jedes Feld, das
    breiter ist als das Spiel, muss in einer Füllung liegen.
    """
    achsen = [a for a in range(3) if a != dicke]
    kanten = []
    for a in achsen:
        lo, hi = float(loch[0][a]), float(loch[1][a])
        schnitt = sorted({lo, hi, *(float(f[i][a]) for f in fuellungen for i in (0, 1) if lo < f[i][a] < hi)})
        kanten.append([(u + o) / 2 for u, o in zip(schnitt, schnitt[1:]) if o - u > WEGGESCHNITTEN_SPIEL])
    return all(any(all(f[0][a] - WEGGESCHNITTEN_SPIEL <= m <= f[1][a] + WEGGESCHNITTEN_SPIEL
                       for a, m in zip(achsen, (x, y))) for f in fuellungen)
               for x in kanten[0] for y in kanten[1])


def _weggeschnitten(produkt, kasten, ohne_abzug, gebaut: set, im_bauteil=None) -> tuple[bool, bool]:
    """Ist das Bauteil leer, weil seine Öffnungen es ganz wegnehmen (A1473)? Dann fehlt es nicht.
    Und bleibt dabei etwas offen, weil nicht jede nötige Öffnung eine Tür oder ein Fenster hat?

    ``kasten(öffnung)`` und ``ohne_abzug(bauteil)`` geben die kleinste und die grösste Ecke oder
    ``None``. Es genügt nicht, dass ohne Abzug ein Körper entsteht: Leer kommt ein Bauteil auch
    heraus, wenn mittendrin der Speicher ausging, und das Protokoll nennt es nicht immer (gemessen
    in A1421). Darum müssen die Öffnungen zusammen mindestens so weit reichen wie das Bauteil.
    """
    oeffnungen = [o for o in _oeffnungen(produkt) if getattr(o, "Representation", None)]
    koerper = ohne_abzug(produkt) if oeffnungen else None
    if koerper is None:
        return False, False
    loecher = [(o, k) for o in oeffnungen if (k := kasten(o)) is not None]
    if not _deckt([k for _, k in loecher], koerper):
        return False, False
    voll = [o for o, _ in loecher if _ist_gefuellt(o, gebaut)]
    if not voll:
        return True, True
    # Jede leere Öffnung einzeln (A1547): Schliessen die Füllungen ihre Fläche, bleibt dort nichts offen.
    return True, _offen(produkt, [o for o, _ in loecher if o not in voll], voll, im_bauteil)


def _offen(produkt, leere: list, voll: list, im_bauteil) -> bool:
    """Bleibt eine leere Öffnung in der Fläche des Bauteils ungedeckt?"""
    if not leere:
        return False
    ganz = im_bauteil(produkt, produkt) if im_bauteil else None
    fuellungen = [k for o in voll if im_bauteil and (k := im_bauteil(produkt, o)) is not None]
    if ganz is None or not fuellungen:
        return True
    dicke = int((ganz[1] - ganz[0]).argmin())
    return any((k := im_bauteil(produkt, o)) is None or not _in_der_flaeche_gedeckt(k, fuellungen, dicke)
               for o in leere)


def _lage(achsen):
    """Eine Lage der IFC als Matrix 4 x 4, die Achsen rechtwinklig wie im Kern von ifcopenshell.

    ``ifcopenshell.util.placement`` lässt eine schief angegebene x-Achse schief (gemessen, 0.8.5).
    """
    import numpy as np                                # noqa: PLC0415

    art, x = achsen.is_a(), achsen.RefDirection
    if art == "IfcAxis2Placement3D":
        z = achsen.Axis
        zx, zy, zz = z.DirectionRatios if z else (0.0, 0.0, 1.0)
        n = math.hypot(zx, zy, zz)
        zx, zy, zz = zx / n, zy / n, zz / n
        xx, xy, xz = x.DirectionRatios if x else (1.0, 0.0, 0.0)
        s = xx * zx + xy * zy + xz * zz
        xx, xy, xz = xx - s * zx, xy - s * zy, xz - s * zz
    elif art == "IfcAxis2Placement2D":
        zx, zy, zz = 0.0, 0.0, 1.0
        (xx, xy), xz = (x.DirectionRatios if x else (1.0, 0.0)), 0.0
    else:
        raise ValueError(art)
    n = math.hypot(xx, xy, xz)                        # eine x-Achse längs z gibt es nicht: Division durch 0
    xx, xy, xz = xx / n, xy / n, xz / n
    ort = achsen.Location.Coordinates
    ox, oy, oz = ort if len(ort) == 3 else (*ort, 0.0)
    return np.array(((xx, zy * xz - zz * xy, zx, ox), (xy, zz * xx - zx * xz, zy, oy),
                     (xz, zx * xy - zy * xx, zz, oz), (0.0, 0.0, 0.0, 1.0)), dtype="float64")


def _vieleck_innen(profil):
    """Ein Kreis oder ein Linienzug aus Nummern als Vieleck in seinem Raum; sonst ``None``.

    Nur für die Strahlen (A1547): Vom Kreis ein Vieleck knapp innerhalb, damit kein Strahl am Rand
    läuft. Bögen in einem Linienzug bleiben der Bibliothek.
    """
    if profil.is_a() == "IfcCircleProfileDef" and profil.Radius > 0:
        r = profil.Radius * 0.97
        return [(r * math.cos(k * math.pi / 8), r * math.sin(k * math.pi / 8)) for k in range(16)], profil.Position
    if profil.is_a() == "IfcArbitraryClosedProfileDef":
        rand = profil.OuterCurve
        if rand.is_a() == "IfcIndexedPolyCurve" and all(z.is_a() == "IfcLineIndex" for z in rand.Segments or ()):
            punkte = rand.Points.CoordList
            folge = [i for z in rand.Segments or () for i in z.wrappedValue]
            return [punkte[i - 1][:2] for i in folge] if folge else [p[:2] for p in punkte], None
    return None


def _prisma(ding, masseinheit: float, auch_rund: bool = False):
    """Ein gerade gezogenes Rechteck oder Vieleck: seine Ecken (3 × n) und der Zug (3), in Metern; sonst ``None``.

    So sehen fast alle Öffnungen aus. Die Bibliothek braucht für jede rund eine Millisekunde, weil
    sie Dreiecke bildet, die hier niemand braucht. Alles andere bleibt ihr überlassen.
    """
    import numpy as np                                # noqa: PLC0415

    formen = [(f.RepresentationIdentifier, f.Items) for f in ding.Representation.Representations]
    teile = [f for f in formen if f[0] != "Axis"]     # die Achse einer Wand hat keine Flächen
    if len(teile) != 1 or teile[0][0] != "Body" or len(teile[0][1]) != 1:
        return None
    zug = teile[0][1][0]
    if zug.is_a() != "IfcExtrudedAreaSolid" or not zug.Depth > 0:
        return None
    profil, tiefe, lage = zug.SweptArea, zug.Depth, None
    if profil.is_a() == "IfcRectangleProfileDef":
        x, y, lage = profil.XDim / 2, profil.YDim / 2, profil.Position
        if not (x > 0 and y > 0):
            return None
        flach = [(-x, -y), (x, -y), (x, y), (-x, y)]
    elif profil.is_a() == "IfcArbitraryClosedProfileDef" and (rand := profil.OuterCurve).is_a() == "IfcPolyline":
        flach = [p.Coordinates[:2] for p in rand.Points]
    elif auch_rund and (innen := _vieleck_innen(profil)) is not None:
        flach, lage = innen
    else:
        return None
    unten = np.array([(*p, 0.0, 1.0) for p in flach], dtype="float64").T
    if lage:
        unten = _lage(lage) @ unten
    richtung = zug.ExtrudedDirection.DirectionRatios
    faktor = tiefe / math.hypot(*richtung)
    ganz = _lage(zug.Position) if zug.Position else None
    ort = ding.ObjectPlacement
    for _ in range(100):                              # endet auch bei einem Kreis
        if ort is None:
            break
        if ort.is_a() != "IfcLocalPlacement":
            return None
        m = _lage(ort.RelativePlacement)
        ganz = m if ganz is None else m @ ganz
        ort = ort.PlacementRelTo
    else:
        return None
    weg = np.array((*richtung, 0.0)) * faktor
    if ganz is not None:
        unten, weg = ganz @ unten, ganz @ weg
    unten, weg = unten[:3] * masseinheit, weg[:3] * masseinheit
    if not (np.isfinite(unten).all() and np.isfinite(weg).all()):
        return None
    return unten, weg


def _klotz(ding, masseinheit: float):
    """Kleinste und grösste Ecke eines solchen Zugs, in Metern; sonst ``None``."""
    import numpy as np                                # noqa: PLC0415

    zug = _prisma(ding, masseinheit)
    if zug is None:
        return None
    ecken = np.hstack((zug[0], zug[0] + zug[1][:, None]))
    return ecken.min(axis=1), ecken.max(axis=1)


def _welt(ort):
    """Die Lage eines Bauteils in der Datei als Matrix 4 x 4; die Einheit bleibt die der Datei."""
    import numpy as np                                # noqa: PLC0415

    m = np.eye(4)
    for _ in range(100):
        if ort is None or ort.is_a() != "IfcLocalPlacement":
            break
        m = _lage(ort.RelativePlacement) @ m
        ort = ort.PlacementRelTo
    return m


#: AM KÖRPER GEPRÜFT (A1547): Durch jede Öffnung gehen Strahlen. Bleibt auf einem davon mehr als so
#: viel Material des Bauteils innerhalb der Öffnung stehen (Meter), ist sie nicht (ganz) offen.
REST_HOECHSTENS = 0.005
#: So viele Strahlen je Richtung, und so weit innerhalb des Randes der Öffnung beginnen sie (Meter).
STRAHLEN = 5
#: Ab so vielen Paaren aus Strahl und Dreieck wird geteilt (rund 25 MB je Zug).
GROSS_AB = 100_000
RAND = 0.01


def _feld(dreiecke, richtung):
    """Quer zur Richtung: die zwei Achsen und je Dreieck sein Kasten darin. Einmal je Netz."""
    import numpy as np                                # noqa: PLC0415

    u = np.cross(richtung, (0.0, 0.0, 1.0) if abs(richtung[2]) < 0.9 else (1.0, 0.0, 0.0))
    quer = np.stack((u, np.cross(richtung, u)), axis=1)
    quer /= np.linalg.norm(quer, axis=0)
    d = dreiecke @ quer
    return quer, d.min(axis=1), d.max(axis=1)


def _nahe(dreiecke, starts, feld):
    """Nur die Dreiecke, die von der Richtung der Strahlen aus gesehen in deren Feld liegen."""
    quer, lo, hi = feld
    s = starts @ quer
    (x0, y0), (x1, y1) = s.min(axis=0) - 1e-6, s.max(axis=0) + 1e-6
    return dreiecke[(hi[:, 0] >= x0) & (lo[:, 0] <= x1) & (hi[:, 1] >= y0) & (lo[:, 1] <= y1)]


def _strecken(dreiecke, starts, richtung) -> list:
    """Je Strahl die Stücke, auf denen er im Körper läuft. ``dreiecke`` ist n × 3 × 3.

    Grosse Netze (eine Decke mit hunderten Bohrungen) gehen Öffnung für Öffnung durch, je mit den
    Dreiecken in ihrem Feld: Strahlen mal Dreiecke in einem Zug sprengte den Speicher.
    ``None`` für einen Strahl, der nichts sagen kann.

    Gezählt wird die Umlaufzahl. Geht sie am Ende nicht auf (Strahl auf einer Kante, offene Haut),
    sagt der Strahl nichts: lieber still als ein Fehlalarm.
    """
    import numpy as np                                # noqa: PLC0415

    def kreuz(u, w):                                  # `np.cross` kostet hier ein Vielfaches
        return u[..., [1, 2, 0]] * w[..., [2, 0, 1]] - u[..., [2, 0, 1]] * w[..., [1, 2, 0]]

    if len(starts) > 1 and len(starts) * len(dreiecke) > GROSS_AB:
        aus, feld = [], _feld(dreiecke, richtung)
        for i in range(0, len(starts), STRAHLEN * STRAHLEN):
            teil = starts[i:i + STRAHLEN * STRAHLEN]
            nah = _nahe(dreiecke, teil, feld)
            aus += _strecken(nah, teil, richtung) if len(nah) * len(teil) <= GROSS_AB else _einzeln(nah, teil, richtung)
        return aus
    a = dreiecke[:, 0]
    e1, e2 = dreiecke[:, 1] - a, dreiecke[:, 2] - a
    p = kreuz(richtung, e2)
    det = (e1 * p).sum(axis=1)
    nutz = np.abs(det) > 1e-12
    a, e1, e2, p, det = a[nutz], e1[nutz], e2[nutz], p[nutz], det[nutz]
    ab = starts[:, None, :] - a[None, :, :]
    u = (ab * p).sum(axis=2) / det
    q = kreuz(ab, e1)
    v = (q @ richtung) / det
    t = (q * e2).sum(axis=2) / det
    trifft = (u >= -1e-9) & (v >= -1e-9) & (u + v <= 1 + 1e-9)
    aus = [[] for _ in range(len(starts))]
    strahl, dreieck = np.nonzero(trifft)
    treffer: dict[int, set] = {}
    for i, wo, seite in zip(strahl.tolist(), np.round(t[strahl, dreieck], 6).tolist(),
                            np.sign(det[dreieck]).tolist()):
        treffer.setdefault(i, set()).add((wo, seite))
    for i, stellen in treffer.items():
        stellen = sorted(stellen)
        summe, von, stuecke = 0, 0.0, []
        for wo, hinein in stellen:
            if summe == 0:
                von = wo
            summe += hinein
            if summe == 0:
                stuecke.append((von, wo))
        aus[i] = stuecke if summe == 0 else None
    return aus


def _einzeln(dreiecke, starts, richtung) -> list:
    """Ein Strahl nach dem anderen, wenn auch das Feld einer Öffnung viele Dreiecke hat."""
    return [_strecken(dreiecke, starts[i:i + 1], richtung)[0] for i in range(len(starts))]


def _raster(flach, rand: float):
    """Punkte im Vieleck ``flach`` (n × 2), mit Abstand vom Rand: ein Raster über seinem Kasten."""
    import numpy as np                                # noqa: PLC0415

    lo, hi = flach.min(axis=0), flach.max(axis=0)
    weg = np.minimum((hi - lo) / 4, np.maximum(rand, (hi - lo) * 0.02))
    # Die kleine Verschiebung hält die Strahlen von Kanten und Diagonalen fern.
    xs, ys = (np.linspace(lo[i] + weg[i], hi[i] - weg[i], STRAHLEN) + (hi[i] - lo[i]) * (7e-4, 1.3e-3)[i]
              for i in (0, 1))
    p = np.empty((STRAHLEN * STRAHLEN, 2))
    p[:, 0], p[:, 1] = np.repeat(xs, STRAHLEN), np.tile(ys, STRAHLEN)
    ecke = (np.abs(flach - lo) < 1e-6) | (np.abs(flach - hi) < 1e-6)
    if len(flach) == 4 and ecke.all() and (flach[0] != flach[2]).all() and (flach[1] != flach[3]).all():
        return p                                      # ein Rechteck gerade im Raster: alles liegt drin
    a, b = flach, np.roll(flach, -1, axis=0)
    drin, nah = np.zeros(len(p), dtype=bool), np.full(len(p), np.inf)
    for (ax, ay), (bx, by) in zip(a, b):
        kante = np.array((bx - ax, by - ay))
        if ay != by:
            drin ^= ((p[:, 1] < ay) != (p[:, 1] < by)) & (p[:, 0] < ax + (p[:, 1] - ay) * kante[0] / kante[1])
        lang = float(kante @ kante)
        s = np.clip((p - (ax, ay)) @ kante / lang, 0, 1) if lang else np.zeros(len(p))
        nah = np.minimum(nah, np.linalg.norm(p - (ax, ay) - s[:, None] * kante, axis=1))
    return p[drin & (nah >= min(rand, float(weg.min())) / 2)]


def _sonde_rechteck(ecken: list, weg: list):
    """Dasselbe für den häufigsten Fall, ein Rechteck: vier Ecken, gerechnet ohne Umweg.
    ``None`` heisst: kein Rechteck oder ohne Raum, dann der allgemeine Weg."""
    import numpy as np                                # noqa: PLC0415

    (ax, ay, az), (bx, by, bz), (cx, cy, cz), (dx, dy, dz) = ecken
    ux, uy, uz, vx, vy, vz = bx - ax, by - ay, bz - az, dx - ax, dy - ay, dz - az
    if max(abs(ax + ux + vx - cx), abs(ay + uy + vy - cy), abs(az + uz + vz - cz)) > 1e-6:
        return None
    lu, lv, lang = math.hypot(ux, uy, uz), math.hypot(vx, vy, vz), math.hypot(*weg)
    nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
    flaeche = math.hypot(nx, ny, nz)
    if (flaeche < 1e-6 or abs(ux * vx + uy * vy + uz * vz) > 1e-6 * lu * lv
            or abs(weg[0] * nx + weg[1] * ny + weg[2] * nz) / flaeche < 1e-4):
        return None

    def stellen(seite, schub):
        weg_vom_rand = min(seite / 4, max(RAND, seite * 0.02))
        schritt = (seite - 2 * weg_vom_rand) / (STRAHLEN - 1)
        return [(weg_vom_rand + i * schritt) / seite + schub for i in range(STRAHLEN)]

    us, vs = stellen(lu, 7e-4), stellen(lv, 1.3e-3)
    starts = np.array([(ax + a * ux + b * vx, ay + a * uy + b * vy, az + a * uz + b * vz)
                       for a in us for b in vs])
    return starts, np.array((weg[0] / lang, weg[1] / lang, weg[2] / lang)), [[(0.0, lang)]] * len(starts)


def _sonde_prisma(zug):
    """Strahlen durch einen geraden Zug: Starts, Richtung und je Strahl das Stück in der Öffnung.
    ``None``, wenn er keinen Raum einschliesst."""
    import numpy as np                                # noqa: PLC0415

    ecken, weg = zug[0].T, zug[1]
    if len(ecken) == 4:
        schnell = _sonde_rechteck(ecken.tolist(), weg.tolist())
        if schnell is not None:
            return schnell
    mitte = ecken.mean(axis=0)
    rel = ecken - mitte
    normal = np.cross(rel, np.roll(rel, -1, axis=0)).sum(axis=0)
    flaeche, lang = np.linalg.norm(normal) / 2, float(np.linalg.norm(weg))
    if flaeche < 1e-6 or abs(float(weg @ normal)) / (2 * flaeche) < 1e-4:
        return None
    normal /= 2 * flaeche
    e1 = rel[np.linalg.norm(rel, axis=1).argmax()]
    e1 = e1 - (e1 @ normal) * normal
    e1 /= np.linalg.norm(e1)
    # Die längste Kante gibt die Achsen: Ein Rechteck liegt dann gerade im Raster.
    kanten = np.roll(rel, -1, axis=0) - rel
    kante = kanten[np.linalg.norm(kanten, axis=1).argmax()]
    kante = kante - (kante @ normal) * normal
    if np.linalg.norm(kante) > 1e-6:
        e1 = kante / np.linalg.norm(kante)
    e2 = np.cross(normal, e1)
    punkte = _raster(np.stack((rel @ e1, rel @ e2), axis=1), RAND)
    if not len(punkte):
        return None
    starts = mitte + punkte[:, :1] * e1 + punkte[:, 1:] * e2
    return starts, weg / lang, [[(0.0, lang)]] * len(starts)


def _sonde_netz(dreiecke, richtung):
    """Dasselbe für eine Öffnung beliebiger Form, als Netz. ``None``, wenn sie keinen Raum einschliesst."""
    import numpy as np                                # noqa: PLC0415

    mitte = dreiecke.reshape(-1, 3).mean(axis=0)
    rel = dreiecke - mitte
    if abs(np.einsum("ij,ij->i", rel[:, 0], np.cross(rel[:, 1], rel[:, 2])).sum()) / 6 < 1e-6:
        return None
    e1 = np.cross(richtung, (0.0, 0.0, 1.0) if abs(richtung[2]) < 0.9 else (1.0, 0.0, 0.0))
    e1 /= np.linalg.norm(e1)
    e2 = np.cross(richtung, e1)
    flach = np.stack((rel.reshape(-1, 3) @ e1, rel.reshape(-1, 3) @ e2), axis=1)
    (x0, y0), (x1, y1) = flach.min(axis=0), flach.max(axis=0)
    punkte = _raster(np.array(((x0, y0), (x1, y0), (x1, y1), (x0, y1))), RAND)
    starts = mitte + punkte[:, :1] * e1 + punkte[:, 1:] * e2
    offen = _strecken(dreiecke, starts, richtung)
    if not any(offen):
        return False                                  # kein Strahl trifft die Öffnung: nicht zu prüfen
    return starts, richtung, offen


def _bleibt_zu(netz, sonden: list) -> bool | None:
    """Steht auf einem Strahl einer Sonde Material des Bauteils innerhalb ihrer Öffnung? ``None``:
    Die meisten Strahlen sagen nichts (offenes Netz), es ist nicht geprüft.

    Sonden mit derselben Richtung gehen in einem Zug durchs Netz: Der feste Aufwand fällt je
    Bauteil an, nicht je Öffnung.
    """
    import numpy as np                                # noqa: PLC0415

    je_richtung: dict = {}
    for starts, richtung, offen in sonden:
        schluessel = tuple(np.round(richtung, 9).tolist()) if len(sonden) > 1 else ()
        je_richtung.setdefault(schluessel, []).append((starts, richtung, offen))
    alle = stumm = 0
    for gruppe in je_richtung.values():
        starts = np.concatenate([g[0] for g in gruppe]) if len(gruppe) > 1 else gruppe[0][0]
        offen = [stuecke for g in gruppe for stuecke in g[2]]
        for im_loch, im_bauteil in zip(offen, _strecken(netz, starts, gruppe[0][1])):
            alle += 1
            if im_loch is None or im_bauteil is None:
                stumm += 1
                continue
            rest = sum(max(0.0, min(b, d) - max(a, c)) for a, b in im_loch for c, d in im_bauteil)
            if rest > REST_HOECHSTENS:
                return True
    return None if stumm * 2 > alle else False


def _oberstes(bauteil):
    """Das Ganze, zu dem das Bauteil gehört, soweit es Öffnungen trägt; sonst es selbst."""
    return ([b for b in _alle(bauteil, _ganzes) if getattr(b, "HasOpenings", None)] or [bauteil])[-1]


def _tragende(form) -> list:
    """Die Teile einer Form, ohne die ihr etwas fehlt. Bei einer Differenz ist es nur der Körper,
    von dem abgezogen wird: Scheitert der andere, wird die Öffnung grösser, nicht kleiner."""
    # Ein Schnitt zweier Körper wird am Körper geprüft (A1547): Ist das Loch da, ist nichts zu melden.
    beide = getattr(form, "Operator", None) == "UNION"
    return [getattr(form, "TreeRootExpression", None), getattr(form, "FirstOperand", None),
            getattr(form, "SecondOperand", None) if beide else None]


def ohne_oeffnungen(modell, gebaut: set, protokoll: str, am_koerper=()) -> tuple[dict[str, int], bool]:
    """Wie viele Bauteile stehen, aber mit mindestens einer geschlossenen Öffnung (A1431), je Typ,
    und ob jede Öffnung geprüft ist.

    ifcopenshell liefert eine solche Wand ohne Fehler, einfach zu. Es steht nur im Protokoll: Der
    Abzug ist gescheitert, oder die Form der Öffnung selbst. ``gebaut`` sind die Kennungen der
    Bauteile in der glb; was ganz fehlt, zählt schon ``fehlende_bauteile``. Eine Wand aus Schichten
    hat keinen eigenen Körper, ihre Öffnungen gehen durch die Teile; gezählt wird die Wand, das
    oberste Bauteil mit Öffnungen.

    ``am_koerper`` sind die Kennungen der Bauteile, in denen ein Strahl durch eine Öffnung auf
    Material traf (A1547); das Protokoll nennt nicht jeden solchen Fall.

    DIESE SUCHE KOSTET NIE EIN MODELL: Was sich nicht lesen lässt, gilt als nicht geprüft.
    """
    betroffen: dict = {}
    geprueft = True

    def vermerke(bauteil) -> None:
        oberstes = _oberstes(bauteil)
        betroffen[oberstes.id()] = oberstes.is_a()

    try:
        formen = {int(n) for n in FORM_GESCHEITERT.findall(protokoll)}
        faelle = [(modell.by_id, nr) for nr in {int(n) for n in ABZUG_GESCHEITERT.findall(protokoll)} & gebaut]
        faelle += [(modell.by_id, nr) for nr in set(am_koerper) & gebaut]
        faelle += [(None, r) for r in (modell.by_type("IfcRelVoidsElement") if formen else ())]
    except Exception:                                 # noqa: BLE001
        return {}, False
    for hole, ding in faelle:
        try:
            if hole:
                vermerke(hole(ding))
                continue
            bauteil, oeffnung = ding.RelatingBuildingElement, ding.RelatedOpeningElement
            if (bauteil is not None and getattr(oeffnung, "Representation", None)
                    and any(f.id() in formen for k in _koerper(oeffnung) for f in _alle(k, _tragende))
                    and _steht(bauteil, gebaut)):
                vermerke(bauteil)
        except Exception:                             # noqa: BLE001 — ein kaputter Verweis
            geprueft = False
    zahl: dict[str, int] = {}
    for art in betroffen.values():
        zahl[art] = zahl.get(art, 0) + 1
    return dict(sorted(zahl.items())), geprueft


#: Der Platzhalter, den KosmoOrbit für jeden zugewiesenen Beschlag in die Mitte der Öffnung setzt (A1509):
#: Kante der quadratischen Grundfläche und Höhe, in Metern.
PLATZHALTER_KANTE_M, PLATZHALTER_HOEHE_M = 0.04, 0.02


def beschlag_platzhalter(modell) -> list:
    """Die Beschläge, die nur als Angabe in der Datei stehen: der Würfel aus KosmoOrbit, sonst nichts.

    Alle Zeichen müssen zusammenkommen: Die Datei stammt aus KosmoOrbit, das Teil ist ein
    ``IfcDiscreteAccessory`` ohne Material und Farbe, und sein einziger Körper ist genau dieser Würfel.
    Im Zweifel bleibt das Teil im Bild: Aus einem anderen Programm kann dieselbe Klasse ein
    Türdrücker oder ein Stahlwinkel sein.
    """
    if not str(modell.header.file_name.originating_system or "").startswith("KosmoOrbit"):
        return []
    import ifcopenshell.util.unit  # noqa: PLC0415 — nur in diesem Prozess
    skala = ifcopenshell.util.unit.calculate_unit_scale(modell)
    halb = PLATZHALTER_KANTE_M / 2

    def ist_wuerfel(produkt) -> bool:
        try:
            return genau_dieser(produkt)
        except Exception:                             # noqa: BLE001 — ein kaputter Verweis: es bleibt
            return False

    def genau_dieser(produkt) -> bool:
        darstellungen = produkt.Representation.Representations if produkt.Representation else ()
        koerper = [k for d in darstellungen for k in d.Items]
        if len(koerper) != 1 or not koerper[0].is_a("IfcExtrudedAreaSolid") or koerper[0].StyledByItem:
            return False
        flaeche = koerper[0].SweptArea
        if flaeche.is_a() != "IfcArbitraryClosedProfileDef" or not flaeche.OuterCurve.is_a("IfcPolyline"):
            return False
        ecken = [p.Coordinates for p in flaeche.OuterCurve.Points]
        return (len(ecken) == 5 and abs(koerper[0].Depth * skala - PLATZHALTER_HOEHE_M) < 1e-6
                and {tuple(round(c * skala, 6) for c in e) for e in ecken}
                == {(-halb, -halb), (halb, -halb), (halb, halb), (-halb, halb)})

    return [b for b in modell.by_type("IfcDiscreteAccessory")
            if not any(v.is_a("IfcRelAssociatesMaterial") for v in b.HasAssociations) and ist_wuerfel(b)]


def ifc_to_glb(ifc_path: str, glb_path: str, fortschritt=None) -> dict:
    """Konvertiert IFC (IFC4 oder IFC2X3) → glb (Y-up) und liefert einen Report.

    Der Report meldet auch dann `status`, wenn etwas schiefging — der Aufrufer soll
    entscheiden, nicht raten müssen.

    ``fortschritt(phase, fertig, gesamt)`` wird laufend gerufen (A1383): ``oeffnen``,
    ``bauteile`` nach jedem Bauteil, ``schreiben``. Gezählt werden die Bauteile mit
    Geometrie, die gebaute Substanz sind, auch die, deren Geometrie nicht zu bilden war.
    """
    melde = fortschritt or (lambda *a: None)
    melde("oeffnen", None, None)
    import ifcopenshell            # noqa: PLC0415 — bewusst lokal: nur in diesem Prozess
    import ifcopenshell.geom
    import numpy as np
    import trimesh

    modell = ifcopenshell.open(ifc_path)
    einst = ifcopenshell.geom.settings()
    einst.set("use-world-coords", True)

    szene = trimesh.Scene()
    n_elemente = n_dreiecke = 0
    # Die ZWEITE Huellbox: nur gebaute Substanz, ohne Gelaende. Siehe unten.
    n_bauwerk = 0
    bau_min = bau_max = None
    uebersprungen: dict[str, int] = {}
    stile_gesehen: dict[tuple, dict] = {}
    namen_je_stoff: dict[tuple, str] = {}
    stoffe: dict[str, dict] = {}
    n_mit_stil = n_ohne_stil = n_mehrere = n_unlesbar = 0
    geprueft_am_koerper = True
    # WAS STILL WEGFIEL (22.10.2026): Bis dahin stand hier `except: continue` ohne Zahl —
    # ein Bauteil, dessen Geometrie ifcopenshell nicht bilden konnte, verschwand spurlos.
    geometrie_fehler: dict[str, int] = {}
    ohne_geometrie: dict[str, int] = {}
    # Davon die, bei denen wirklich etwas fehlt: Die Datei trägt einen Körper, die glb nicht.
    fehlende_bauteile: dict[str, int] = {}
    gebaut: set[int] = set()
    leer: list = []
    mit_loch: list = []                    # Bauteile mit Öffnungen, samt Netz: unten am Körper geprüft

    unlesbar: dict[str, int] = {}

    def fehlt(produkt, zaehler: dict[str, int]) -> None:
        try:
            koerper = _hat_koerper(produkt)
        except MemoryError:
            raise
        except Exception:                             # noqa: BLE001 — Darstellung zeigt auf Falsches
            koerper = True                            # die Datei nennt etwas, die glb hat nichts
            unlesbar[produkt.is_a()] = unlesbar.get(produkt.is_a(), 0) + 1
        for z in (zaehler, fehlende_bauteile) if koerper else (zaehler,):
            z[produkt.is_a()] = z.get(produkt.is_a(), 0) + 1

    merkmale_je_knoten: dict[str, dict] = {}
    durchlass_je_material: dict[str, float] = {}
    zu_bauen = []
    # VOR dem Zählen weg: Der Platzhalter ist weder ein Teil des Modells noch ein verlorenes (A1509).
    platzhalter = {b.id() for b in beschlag_platzhalter(modell)}
    for produkt in modell.by_type("IfcProduct"):
        if not getattr(produkt, "Representation", None):
            continue
        if produkt.id() in platzhalter:
            uebersprungen[produkt.is_a()] = uebersprungen.get(produkt.is_a(), 0) + 1
            continue
        # `is_a(name)` und nicht `is_a() in ...`: Es kennt die Vererbung, und ein
        # Untertyp von IfcSpace ist genauso wenig gebaute Substanz wie IfcSpace selbst.
        nicht_substanz = next(
            (t for t in NICHT_GEBAUTE_SUBSTANZ if produkt.is_a(t)), None)
        if nicht_substanz is not None:
            uebersprungen[produkt.is_a()] = uebersprungen.get(produkt.is_a(), 0) + 1
            continue
        zu_bauen.append(produkt)

    for nummer, produkt in enumerate(zu_bauen):
        # AM ANFANG der Runde, damit auch ein `continue` weiter unten gezählt ist.
        melde("bauteile", nummer, len(zu_bauen))
        try:
            form = ifcopenshell.geom.create_shape(einst, produkt)
        except MemoryError:
            raise                         # nie ein halbes Modell, das «ok» heisst (A1421)
        except Exception as fehler:
            if "bad_alloc" in str(fehler):
                raise MemoryError("bad_alloc") from fehler
            # Nicht-geometrische Produkte und echte Fehler landen hier — gezählt, je Typ.
            fehlt(produkt, geometrie_fehler)
            continue
        ecken = np.asarray(form.geometry.verts, dtype="float64").reshape(-1, 3)
        flaechen = np.asarray(form.geometry.faces, dtype="int64").reshape(-1, 3)
        if len(ecken) == 0 or len(flaechen) == 0:
            leer.append(produkt)              # weggeschnitten oder fehlend: unten entschieden
            continue
        # DIE STILE DER DATEI, UND NUR SIE (F6, 08.10.2026). Je Flaeche sagt
        # `material_ids`, welches Material sie traegt. Ein Bauteil mit nur einem Material
        # bleibt EIN Mesh mit denselben Ecken wie zuvor; erst ein Bauteil mit mehreren
        # wird je Material geteilt — die Geometrie bleibt dabei dieselbe, nur aufgeteilt.
        stile = [_stil_des_materials(modell, mat) for mat in form.geometry.materials]
        zuordnung = np.asarray(form.geometry.material_ids, dtype="int64").reshape(-1)
        koerper = np.asarray(getattr(form.geometry, "item_ids", ()), dtype="int64").reshape(-1)
        if len(zuordnung) != len(flaechen):
            zuordnung = np.full(len(flaechen), -1, dtype="int64")
        name = _knotenname(produkt)
        merkmale = knoten_merkmale(produkt.is_a(), getattr(produkt, "PredefinedType", None),
                                   _ganzes_von(produkt),
                                   objekttyp=getattr(produkt, "ObjectType", None),
                                   name=getattr(produkt, "Name", None))
        try:
            zuordnung, stile, n_materialien = _material_nachtragen(
                modell, produkt, zuordnung, stile, koerper, merkmale.get("kind") == "opening")
            n_mehrere += n_materialien > 1
        except Exception:                             # noqa: BLE001 — gezählt, unten gesagt
            n_unlesbar += 1                           # ein kaputter Verweis kostet kein Modell
        gruppen = sorted(set(zuordnung.tolist()))
        netz = trimesh.Trimesh(vertices=ecken, faces=flaechen, process=False)
        stilnamen: set[tuple] = set()
        for teil, gruppe in enumerate(gruppen):
            stil = stile[gruppe] if 0 <= gruppe < len(stile) else None
            stueck = (netz if len(gruppen) == 1
                      else netz.submesh([np.nonzero(zuordnung == gruppe)[0]],
                                        append=True))
            if stil is not None:
                # NACH DEM GANZEN STIL UNTERSCHIEDEN, nicht nach dem Namen (Runde 2, M3): Der
                # Durchlass der Scheibe kam sonst auch an die gleich benannte Wand.
                wert = (stil["name"], str(stil["farbe_srgb"]), stil["durchsicht"])
                vorlaeufig = namen_je_stoff.get((*wert, *_kennzeichen(stil)))
                if vorlaeufig is None:
                    vorlaeufig = stil["name"] + (f"\0{len(stoffe)}" if stil["name"] in stoffe else "")
                    namen_je_stoff[(*wert, *_kennzeichen(stil))] = vorlaeufig
                    stoffe[vorlaeufig] = stil
                stueck.visual = trimesh.visual.TextureVisuals(
                    material=_glb_material({**stil, "name": vorlaeufig}))
                stile_gesehen.setdefault(wert, {
                    "name": stil["name"], "farbe_srgb": stil["farbe_srgb"],
                    "durchsicht_in_der_datei": stil["durchsicht"], "n_bauteile": 0})
                stilnamen.add(wert)
                if stil["durchsicht"]:
                    durchlass_je_material[vorlaeufig] = stil["durchsicht"]
            knotenname = name if teil == 0 else f"{name}_{teil}"
            merkmale_je_knoten[knotenname] = merkmale
            szene.add_geometry(stueck, node_name=knotenname)
        for stilname in stilnamen:
            stile_gesehen[stilname]["n_bauteile"] += 1
        if stilnamen:
            n_mit_stil += 1
        else:
            n_ohne_stil += 1
        n_elemente += 1
        gebaut.add(produkt.id())
        try:
            if oeffnungen := _oeffnungen(produkt):
                mit_loch.append((produkt.id(), oeffnungen, ecken, flaechen))
        except Exception:                             # noqa: BLE001 — ein kaputter Verweis
            geprueft_am_koerper = False
        n_dreiecke += len(flaechen)
        # Der groesste gemessene Fehler dieser Woche: Die Kamera rahmt die Huellbox der
        # GANZEN SZENE, die Maske deckt nur das Bauwerk. Auf einer Platte mit zehnfacher
        # Grundflaeche fuellt das Bauwerk dann 1.9 % des Bildes, und das Geometrie-Tor
        # kann rechnerisch nicht bestehen (auf-13/auf-35). Ohne diese zweite Box ist der
        # Bruch nicht einmal FESTSTELLBAR, geschweige denn behebbar.
        # Gelände ist, was die Rolle traegt — seit R56 auch ein TERRAIN-Element.
        if merkmale.get("role") != "ground":
            n_bauwerk += 1
            unten = ecken.min(axis=0)
            oben = ecken.max(axis=0)
            bau_min = unten if bau_min is None else np.minimum(bau_min, unten)
            bau_max = oben if bau_max is None else np.maximum(bau_max, oben)

    if zu_bauen:
        melde("bauteile", len(zu_bauen), len(zu_bauen))
    # DAS PROTOKOLL LEERT SICH BEIM LESEN: hier geholt und behalten, was danach dazukommt, angehängt.
    protokoll = ifcopenshell.get_log()
    # LEER IST NICHT IMMER FEHLEND (A1473): Füllt eine Tür die ganze Wand, bleibt von ihr nichts übrig.
    weggeschnitten: dict[str, int] = {}
    offen: dict[int, str] = {}
    ohne_abzug = ifcopenshell.geom.settings()
    ohne_abzug.set("use-world-coords", True)
    ohne_abzug.set("disable-opening-subtractions", True)

    nur_form = ifcopenshell.geom.settings()           # ohne Dreiecke: genügt, um zu wissen, ob etwas entsteht
    nur_form.set("disable-opening-subtractions", True)
    nur_form.set("iterator-output", ifcopenshell.ifcopenshell_wrapper.NATIVE)
    masseinheit = None

    def bilde(wie, ding):
        try:
            return ifcopenshell.geom.create_shape(wie, ding)
        except MemoryError:
            raise
        except Exception as fehler:
            if "bad_alloc" in str(fehler):
                raise MemoryError("bad_alloc") from fehler
            return None

    def einheit():
        nonlocal masseinheit
        if masseinheit is None:
            from ifcopenshell.util.unit import calculate_unit_scale  # noqa: PLC0415
            masseinheit = calculate_unit_scale(modell)
        return masseinheit

    def gerechnet(ding):
        try:
            return _klotz(ding, einheit())
        except Exception:                             # noqa: BLE001 — dann bildet ihn die Bibliothek
            return None

    def ausdehnung(ding):
        form = bilde(ohne_abzug, ding)
        # `form` BLEIBT GEHALTEN, solange die Ecken gelesen werden: Mit ihr verschwindet der Speicher
        # darunter, und die ersten Zahlen sind dann Unsinn (gemessen mit ifcopenshell 0.8.5).
        if form is None or not len(form.geometry.faces):
            return None
        ecken = np.array(form.geometry.verts, dtype="float64").reshape(-1, 3)
        return ecken.min(axis=0), ecken.max(axis=0)

    def koerper_ohne_abzug(bauteil):
        k = gerechnet(bauteil)
        if k is None:
            return ausdehnung(bauteil)
        form = bilde(nur_form, bauteil)               # gerechnet ist nicht gebildet
        return k if form is not None and form.geometry.size() else None

    kaesten: dict = {}                                # jede Öffnung einmal, auch wenn viele Schichten sie teilen

    def kasten(oeffnung):
        if oeffnung.id() not in kaesten:
            k = gerechnet(oeffnung)
            kaesten[oeffnung.id()] = ausdehnung(oeffnung) if k is None else k
        return kaesten[oeffnung.id()]

    def punkte(ding):
        """Ecken eines Körpers in der Welt (n × 3): gerechnet, sonst von der Bibliothek gebildet."""
        try:
            zug = _prisma(ding, einheit())
            if zug is not None:
                return np.vstack((zug[0].T, (zug[0] + zug[1][:, None]).T))
        except Exception:                             # noqa: BLE001
            pass
        form = bilde(ohne_abzug, ding)
        if form is None or not len(form.geometry.faces):
            return None
        return np.array(form.geometry.verts, dtype="float64").reshape(-1, 3)

    def im_bauteil(bauteil, ding):
        """Kasten von ``ding`` in der Lage des Bauteils: Länge, Dicke, Höhe statt Welt."""
        try:
            p = punkte(ding)
            if p is None:
                return None
            lokal = p @ _welt(bauteil.ObjectPlacement)[:3, :3]
            return lokal.min(axis=0), lokal.max(axis=0)
        except MemoryError:
            raise
        except Exception:                             # noqa: BLE001 — dann gilt sie als ungedeckt
            return None

    # AM KÖRPER, NICHT NUR AM PROTOKOLL (A1547): Eine Öffnung, die nichts abzieht, meldet ifcopenshell
    # nicht immer. Gefragt wird das fertige Netz: Steht in der Öffnung noch Material?
    sonden: dict = {}

    def sonde(oeffnung, netz):
        """Die Strahlen einer Öffnung; ``None``, wenn die Datei einen Körper nennt, der keinen Raum füllt."""
        if oeffnung.id() in sonden:
            return sonden[oeffnung.id()]
        zug = None
        try:
            zug = _prisma(oeffnung, einheit(), auch_rund=True)
        except Exception:                             # noqa: BLE001
            pass
        if zug is not None and (s := _sonde_prisma(zug)) is not None:
            sonden[oeffnung.id()] = s
            return s
        form = bilde(ohne_abzug, oeffnung)
        if form is None or not len(form.geometry.faces):
            sonden[oeffnung.id()] = None
            return None
        v = np.array(form.geometry.verts, dtype="float64").reshape(-1, 3)
        normalen = np.cross(netz[:, 1] - netz[:, 0], netz[:, 2] - netz[:, 0])
        groesse = np.linalg.norm(normalen, axis=1)    # die Strahlen gehen quer zur grössten Fläche
        s = _sonde_netz(v[np.array(form.geometry.faces, dtype="int64").reshape(-1, 3)],
                        normalen[groesse.argmax()] / groesse.max())
        sonden[oeffnung.id()] = s
        return s

    am_koerper: set[int] = set()
    for nummer, (kennung, oeffnungen, ecken, flaechen) in enumerate(mit_loch, 1):
        try:
            netz = ecken[flaechen]
        except Exception:                             # noqa: BLE001
            geprueft_am_koerper = False
            continue
        strahlen = []
        for oeffnung in oeffnungen:
            try:
                if not getattr(oeffnung, "Representation", None) or not _hat_koerper(oeffnung):
                    continue
                s = sonde(oeffnung, netz)
                if s is False:
                    geprueft_am_koerper = False
                elif s is None:                       # ein Körper ohne Raum zieht nichts ab
                    am_koerper.add(kennung)
                else:
                    strahlen.append(s)
            except MemoryError:
                raise
            except Exception:                         # noqa: BLE001 — kostet nie ein Modell
                geprueft_am_koerper = False
        try:
            if kennung not in am_koerper and (zu := _bleibt_zu(netz, strahlen)) is not False:
                if zu:
                    am_koerper.add(kennung)
                else:
                    geprueft_am_koerper = False
        except MemoryError:
            raise
        except Exception:                             # noqa: BLE001
            geprueft_am_koerper = False
        melde("bauteile", len(zu_bauen), len(zu_bauen) + len(leer))

    gescheitert = {int(n) for n in ABZUG_GESCHEITERT.findall(protokoll)} if leer else ()
    for nummer, produkt in enumerate(leer, 1):
        weg = leere_oeffnung = False
        try:
            if produkt.id() not in gescheitert and _hat_koerper(produkt):
                weg, leere_oeffnung = _weggeschnitten(produkt, kasten, koerper_ohne_abzug, gebaut, im_bauteil)
            if leere_oeffnung:                        # eine Wand aus Schichten ist eine Wand, wie in A1431
                oberstes = _oberstes(produkt)
                if not _steht(oberstes, gebaut):
                    offen[oberstes.id()] = oberstes.is_a()
        except MemoryError:
            raise
        except Exception:                             # noqa: BLE001 — ein kaputter Verweis: lieber gemeldet
            weg = False
        if weg:
            typ = produkt.is_a()
            ohne_geometrie[typ] = ohne_geometrie.get(typ, 0) + 1
            weggeschnitten[typ] = weggeschnitten.get(typ, 0) + 1
        else:
            fehlt(produkt, ohne_geometrie)
        melde("bauteile", len(zu_bauen) + nummer, len(zu_bauen) + len(leer))
    weggeschnitten_ohne_fuellung: dict[str, int] = {}
    for typ in offen.values():
        weggeschnitten_ohne_fuellung[typ] = weggeschnitten_ohne_fuellung.get(typ, 0) + 1

    # VERSCHLUCKT: Geht mitten in einem Bauteil der Speicher aus, liefert ifcopenshell es trotzdem,
    # zum Beispiel eine Wand ohne ihre Öffnungen. Das steht nur in seinem Protokoll (gemessen am
    # 22.12.2026 mit ifcopenshell 0.8.5).
    protokoll += ifcopenshell.get_log()
    if "bad_alloc" in protokoll:
        raise MemoryError("bad_alloc")

    if n_elemente == 0:
        return {
            "status": "error",
            "error": (
                "keine Geometrie im IFC"
                + (f" — {sum(uebersprungen.values())} Produkte waren zwar da, sind aber "
                   f"keine gebaute Substanz ({', '.join(sorted(uebersprungen))}) und "
                   f"wurden übersprungen. Eine Datei, die nur Räume oder nur Achsen "
                   f"enthält, ergibt kein Bauwerk."
                   if uebersprungen else ".")
            ),
            "glb_path": None,
            "n_uebersprungen": sum(uebersprungen.values()),
            "uebersprungen": dict(sorted(uebersprungen.items())),
        }

    melde("schreiben", None, None)
    bbox_zup = szene.bounds.tolist()                  # noch in nativen IFC-Metern (Z oben)

    # Z-up → Y-up: −90° um X. glTF 2.0 ist Y-up; ohne das liegt der Bau in Blender.
    dreh = trimesh.transformations.rotation_matrix(-np.pi / 2.0, [1, 0, 0])
    szene.apply_transform(dreh)
    szene.export(glb_path)
    nachgetragen = glb_nachtragen(glb_path, merkmale_je_knoten, durchlass_je_material, stoffe)

    halb, geprueft = ohne_oeffnungen(modell, gebaut, protokoll, am_koerper)
    geprueft = geprueft and geprueft_am_koerper

    # WAS DER DATEI FEHLT — gezählt, nicht vermutet (auf-20261022-331).
    bestand = {t: len(modell.by_type(t)) for t in (
        "IfcWall", "IfcWallStandardCase", "IfcSlab", "IfcRoof", "IfcOpeningElement",
        "IfcWindow", "IfcDoor")}
    bestand["dachplatten"] = sum(
        1 for t in ("IfcSlab", "IfcCovering") for e in modell.by_type(t)
        if str(getattr(e, "PredefinedType", "") or "").upper() in DACH_TYPEN)
    bestand["fuellungen"] = len(modell.by_type("IfcRelFillsElement"))
    warnungen = warnungen_aus_bestand(bestand, len(modell.by_type("IfcSurfaceStyle")),
                                      list(stile_gesehen.values()), n_mehrere, n_unlesbar)
    if unlesbar:
        warnungen.append(f"Nicht lesbar: {sum(unlesbar.values())} Bauteil(e). Ihre Darstellung zeigt in der "
                         "Datei auf ein Objekt falscher Art; öffne die Datei im CAD und schreibe sie neu.")

    return {
        "status": "ok",
        "glb_path": glb_path,
        "up_axis": "Y",
        "bbox": bbox_zup,
        # Die Huellbox der gebauten Substanz allein — ``None``, wenn ausser Gelaende
        # nichts da war. NICHT die Szenenbox als Ersatz: Das waere genau die
        # Verwechslung, gegen die dieses Feld gebaut ist.
        "bbox_bauwerk": (None if bau_min is None
                         else [bau_min.tolist(), bau_max.tolist()]),
        "n_bauwerk": n_bauwerk,
        "bbox_bauwerk_note": (
            "Nur gebaute Substanz, ohne " + ", ".join(GELAENDE_TYPEN) + "; in nativen "
            "IFC-Metern (Z oben) wie 'bbox'. Die Kamera soll DIESE Box rahmen, gemessen "
            "wird ohnehin nur das Bauwerk."),
        "n_elements": n_elemente,
        "n_triangles": n_dreiecke,
        # Was NICHT in der glb steht, und warum. Ohne diese beiden Felder wäre der
        # Ausschluss unsichtbar — und ein unsichtbarer Ausschluss ist ein Datenverlust,
        # auch wenn er richtig ist.
        "n_uebersprungen": sum(uebersprungen.values()),
        "uebersprungen": dict(sorted(uebersprungen.items())),
        # Davon Beschläge aus KosmoOrbit, die nur als Angabe in der Datei stehen (A1509).
        "n_beschlag_platzhalter": len(platzhalter),
        "uebersprungen_grund": (
            "Kein Bauteil, sondern Luft, Ausschnitt oder Zeichnungshilfe — siehe "
            "NICHT_GEBAUTE_SUBSTANZ. Ein IfcSpace als Mesh ist ein massiver Quader; "
            "eine Innenaufnahme stünde mitten darin."
        ),
        # WAS AN MATERIAL IN DER GLB STEHT, und woher (F6, 08.10.2026). Leer heisst: Die
        # Datei traegt keine Oberflaechenstile — NICHT, dass sie verloren gingen.
        "materialien": sorted(stile_gesehen.values(), key=lambda e: e["name"]),
        "materialien_quelle": QUELLE_STIL,
        "n_bauteile_mit_stil": n_mit_stil,
        "n_bauteile_ohne_stil": n_ohne_stil,
        "n_bauteile_mehrere_materialien": n_mehrere,
        "n_bauteile_material_unlesbar": n_unlesbar,
        "materialien_note": (
            "Name und Farbe nur aus der Datei, Farbe von sRGB nach linear umgerechnet "
            "(angenommen), immer deckend. 'farbe_srgb' null heisst: Die Datei nennt keine "
            "eindeutige Farbe, das Material ist neutral grau. Bauteile ohne Stil und ohne "
            "Material bleiben ohne Material — die "
            "Grautoene, die ifcopenshell sonst je Bauteilart einsetzt, stammen nicht aus dem "
            "Modell und stehen nicht in der glb. Durchsicht aus der Datei steht seit dem "
            "22.10.2026 auch in der glb: als KHR_materials_transmission, weiter deckend."),
        "bbox_note": "bbox in nativen IFC-Metern (Z oben); die glb selbst ist Y-up",
        # Was die Umwandlung nicht bilden konnte — je Typ, statt still verworfen.
        "geometrie_fehler": dict(sorted(geometrie_fehler.items())),
        "ohne_geometrie": dict(sorted(ohne_geometrie.items())),
        "fehlende_bauteile": dict(sorted(fehlende_bauteile.items())),
        "ohne_oeffnungen": halb,
        "oeffnungen_ungeprueft": not geprueft,
        "weggeschnitten": dict(sorted(weggeschnitten.items())),
        "weggeschnitten_ohne_fuellung": dict(sorted(weggeschnitten_ohne_fuellung.items())),
        # Merkmale an den Knoten (kind, openingType, role, ifc_type, PredefinedType) und
        # Durchlass an Glas-Materialien — siehe knoten_merkmale / glb_nachtragen.
        "knoten_mit_merkmalen": nachgetragen["knoten"],
        "materialien_mit_durchlass": nachgetragen["materialien"],
        "n_dach_knoten": sum(1 for m in merkmale_je_knoten.values()
                             if m.get("kind") == "roof"),
        "n_oeffnungs_knoten": sum(1 for m in merkmale_je_knoten.values()
                                  if m.get("kind") == "opening"),
        "n_gelaende_knoten": sum(1 for m in merkmale_je_knoten.values()
                                 if m.get("role") == "ground"),
        "bestand": bestand,
        # Was der DATEI fehlt (kein Dach, Fenster nur als Löcher, keine Farben) — in
        # Sätzen; der Importeur reicht sie als Hinweise weiter.
        "warnungen": warnungen,
        "error": None,
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="IFC → glb (Y-up). Läuft im .venv-ifc.")
    ap.add_argument("ifc")
    ap.add_argument("glb")
    ap.add_argument("--report", default=None)
    ap.add_argument("--fortschritt", action="store_true",
                    help="Stand laufend auf stderr melden und mit dem Aufrufer enden")
    a = ap.parse_args(argv)
    if a.fortschritt:
        _ende_mit_dem_aufrufer()

    try:
        rep = ifc_to_glb(a.ifc, a.glb, _ausgabe_melder() if a.fortschritt else None)
    except Exception as e:                            # Fehler als Report, nicht als Traceback
        rep = {"status": "error", "error": f"{type(e).__name__}: {e}", "glb_path": None}

    text = json.dumps(rep, indent=2, ensure_ascii=False)
    if a.report:
        with open(a.report, "w", encoding="utf-8") as fh:
            fh.write(text)
    print(text)
    return 0 if rep["status"] == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
