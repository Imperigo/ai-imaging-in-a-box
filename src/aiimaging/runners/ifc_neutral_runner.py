#!/usr/bin/env python3
"""RUNNER — eine IFC neutralisieren: Texte schwärzen, Namen tilgen, Georeferenz entfernen.

Läuft im `.venv-ifc`, nie im Produkt-Environment — dieselbe Grenze wie
``ifc_to_glb_runner.py`` (ifcopenshell ist LGPL, das Wheel bindet GPL-CGAL statisch ein).
**Dieses Modul darf aus `aiimaging` heraus niemals importiert werden**
(`tests/test_prozessgrenze.py`). Die Teile ohne ifcopenshell (Wortlisten, Namensregeln,
die Prüfung auf neutrale Werte) stehen oben und sind ohne Bibliothek prüfbar; ifcopenshell
wird erst in :func:`neutralisieren` geladen.

Wozu (Auftrag 354, 24.10.2026)
------------------------------
Der Owner will für den Vorführlauf ein echtes Wettbewerbsmodell statt des synthetischen
Demohauses. Ein solches Modell trägt Namen: im Dateikopf, in Personen und Firmen, in
Projekt-, Parzellen- und Bauteilnamen, in Eigenschaften, Klassifikationen und — sichtbar
im Bild — in Beschriftungen. Regel 3 verbietet jeden dieser Namen im Repo; für das Bild
verlangt der Owner, dass sie geschwärzt sind.

Was bleibt, ist, was das Bild trägt: die Geometrie (unverschoben), die IFC-Klasse, der
``PredefinedType``, Öffnungen, Materialien und Stile mit ihren Farben. Materialnamen bleiben
nur, soweit sie aus allgemeinen Stoffwörtern bestehen («Beton», «Glas»); Bauteilnamen
behalten nur Rollenwörter («dach», «gelaende»), weil die Gelände- und Materialregeln des
Kerns am Namen lesen.

**Was diese Neutralisierung nicht leistet — und das ist die schlechte Nachricht:** Sie
tilgt Texte, nicht die Form. Ein echtes Grundstück lässt sich an seiner Gestalt
wiedererkennen; liegen die Koordinaten in Landeskoordinaten, verrät die Geometrie die Lage
selbst (der Bericht warnt dann, ohne Werte zu nennen).

Der Bericht nennt **nur Zahlen und Klassen**, nie einen ursprünglichen Text — er könnte
einen Namen enthalten.

Aufruf:
    .venv-ifc/bin/python ifc_neutral_runner.py <ein.ifc> <aus.ifc> [--report r.json]
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import re
import sys
from pathlib import Path

# ======================================================================================
# Die Wortlisten — ohne ifcopenshell, prüfbar überall
# ======================================================================================

#: Stoffwörter, die ein Materialname behalten darf. Sie stammen aus der Materialbibliothek
#: (``aiimaging.materialwahl.BIBLIOTHEK``/``FAMILIE``/``STOFF_WUNSCH``) und den üblichen
#: deutschen und englischen Stoffnamen. Hier steht eine Kopie und kein Import — die
#: Prozessgrenze; ``tests/test_ifc_neutral.py`` prüft, dass die Familien der Bibliothek
#: darin vorkommen. Klein geschrieben, Umlaute als ae/oe/ue/ss.
MATERIALWOERTER = (
    "sichtbeton", "stahlbeton", "ortbeton", "beton", "zement", "estrich", "unterlagsboden",
    "glas", "verglasung", "isolierglas",
    "holz", "fichte", "tanne", "laerche", "eiche", "buche", "dreischichtplatte",
    "holzlattung", "lattung", "schalung", "brett",
    "stahl", "metall", "aluminium", "kupfer", "zink", "blech", "chromstahl",
    "backstein", "klinker", "ziegel", "mauerwerk", "kalksandstein",
    "naturstein", "sandstein", "kalkstein", "granit", "stein", "kies", "schotter",
    "putz", "verputz", "glattputz", "rauputz", "gips", "lehm", "stampflehm",
    "daemmung", "waermedaemmung",
    "erde", "gras", "rasen", "asphalt", "pflaster", "wasser", "kunststoff",
    "concrete", "glass", "wood", "timber", "spruce", "steel", "metal", "aluminum",
    "copper", "zinc", "brick", "masonry", "stone", "sandstone", "plaster", "render",
    "earth", "grass", "gravel", "insulation",
    "weiss", "grau", "schwarz", "rot", "gruen", "blau", "braun", "gelb",
    "white", "grey", "gray", "black", "red", "green", "blue", "brown",
    "hell", "dunkel", "glatt", "rau", "sandgestrahlt", "schalungsglatt",
)

#: Rollenwörter, die ein Bauteilname behalten darf, weil der Kern am Namen liest:
#: ``materialwahl.NAME_ZU_ART``/``NAME_OEFFNUNG``/``NAME_TUER`` und die Wortregel für
#: Gelände (``maske.GELAENDE_WOERTER``, ``ifc_to_glb_runner.GELAENDE_OBJEKTWOERTER``).
#: Sie werden als **Teil eines Worts** gefunden («Aussenwand» → «wand») und als blosses
#: Rollenwort ausgegeben — ein Name, der das Wort enthält, gelangt so nie in die Kopie.
#: ``site`` fehlt mit Absicht: Es ist Teil von «Composite» und machte eine Wand zu Gelände.
ROLLENWOERTER = (
    "fenster", "window", "verglasung", "glazing", "dachfenster",
    "dach", "roof", "fassade", "facade", "wand", "wall",
    "bodenplatte", "geschossdecke", "decke", "floor", "slab", "boden",
    "oeffnung", "opening", "tuer", "door",
    "treppe", "stair", "stuetze", "column", "balkon", "balcony", "gelaender", "railing",
    "baum", "tree", "strasse", "street", "weg", "platz", "mauer", "sockel",
)

#: Geländewörter — sie zählen nur als **ganzes Wort**: «Gelaender» (ein Handlauf) enthält
#: «gelaende» und wäre sonst Gelände. Dieselbe Regel wie ``maske.GELAENDE_WOERTER`` (dort
#: zusätzlich ``site``, siehe oben).
GELAENDE_GANZWORT = ("gelaende", "gelaendeflaeche", "terrain", "toposolid")

#: Wörter, an denen ein Bauteil als **Beschriftung** erkannt und entfernt wird (Schild,
#: Logo, Schriftzug). Ganze Wörter; dazu :data:`BESCHRIFTUNG_TEIL` als Wortteil.
BESCHRIFTUNG_GANZWORT = (
    "text", "texte", "schrift", "label", "labels", "logo", "logos", "signet", "signage",
    "sign", "schild", "lettering", "legende", "planstempel", "stempel", "plannr",
)
BESCHRIFTUNG_TEIL = ("beschriftung", "schriftzug", "plannummer", "planbeschrift")

#: IFC-Klassen, die immer entfernt werden: sichtbarer Text und seine Stile, Verweise auf
#: Dokumente, Klassifikationen, Bibliotheken, Adressen. Fehlt eine im Schema, wird sie
#: übergangen.
ENTFERNEN_KLASSEN = (
    "IfcAnnotation", "IfcSign",
    "IfcTextLiteral", "IfcTextLiteralWithExtent", "IfcAnnotationTextOccurrence",
    "IfcTextStyle", "IfcTextStyleForDefinedFont", "IfcTextStyleTextModel",
    "IfcTextStyleFontModel", "IfcTextStyleWithBoxCharacteristics",
    "IfcDraughtingPreDefinedTextFont", "IfcExternallyDefinedTextFont",
    "IfcRelAssociatesClassification", "IfcClassificationReference", "IfcClassification",
    "IfcClassificationNotation", "IfcClassificationNotationFacet", "IfcClassificationItem",
    "IfcClassificationItemRelationship",
    "IfcRelAssociatesDocument", "IfcDocumentReference", "IfcDocumentInformation",
    "IfcDocumentInformationRelationship", "IfcDocumentElectronicFormat",
    "IfcRelAssociatesLibrary", "IfcLibraryReference", "IfcLibraryInformation",
    "IfcExternalReferenceRelationship", "IfcExternallyDefinedSurfaceStyle",
    "IfcExternallyDefinedHatchStyle",
    "IfcPostalAddress", "IfcTelecomAddress", "IfcActorRole",
)

#: Wertarten einer Eigenschaft, die Text tragen — eine solche Eigenschaft wird entfernt.
TEXTWERTE = ("IfcLabel", "IfcText", "IfcIdentifier", "IfcDescriptiveMeasure", "IfcDate",
             "IfcDateTime", "IfcTime", "IfcDuration", "IfcURIReference")

#: Eigenschaftssätze, die die Lage tragen (IFC2X3 kennt kein IfcMapConversion und schreibt
#: sie als Zahlen in einen Satz) — als ganzer Satz entfernt, auch mit Zahlenwerten.
GEOREF_SATZWOERTER = ("mapconversion", "projectedcrs", "georef", "georeferenz",
                      "coordinatereferencesystem")

#: Die neutralen Festwerte.
NEUTRAL_PROGRAMM = "Visbox"
NEUTRAL_DATEINAME = "modell.ifc"
NEUTRAL_ZEIT = "2000-01-01T00:00:00"
NEUTRAL_ZEITSTEMPEL = 946684800
NEUTRAL_KONSTANTEN = frozenset({
    "", NEUTRAL_PROGRAMM, NEUTRAL_DATEINAME, NEUTRAL_ZEIT, "Projekt", "Grundstück", "Lokal",
    "0", "benutzerdefiniert", "2;1", "ViewDefinition [CoordinationView]",
})

#: Namen mit Zähler: «Gebäude 1», «Material 3», «gelaende IfcSlab 2».
_ZAEHLNAME = re.compile(
    r"^(?:(?P<rollen>[a-z]+(?: [a-z]+){0,2}) )?"
    r"(?:Gebäude|Geschoss|Raum|Material|Ebene|Wert|Eigenschaften|Einheit|Ifc[A-Za-z0-9]+)"
    r" \d+$")

#: Standardsätze von buildingSMART — ihr Name und die Namen ihrer Eigenschaften bleiben.
#:
#: **Eng mit Absicht.** ``Pset_`` allein genügt nicht: Autorenprogramme und Büros legen
#: eigene Sätze als ``Pset_<Firmenname>`` an (die Probe trägt darum ``Pset_MusterAG``).
#: Erkannt werden nur die beiden Formen der Norm, die in jedem Export vorkommen — die
#: ``…Common``-Sätze und die Mengensätze. Alle anderen heissen danach «Eigenschaften N».
_NORMSATZ = re.compile(
    r"^Pset_[A-Z][A-Za-z]*Common$|^Qto_[A-Z][A-Za-z]*(?:BaseQuantities|Quantities)$"
    r"|^BaseQuantities$")
_NORMEIGENSCHAFT = re.compile(r"^[A-Z][A-Za-z0-9]{0,47}$")
_SICHT = re.compile(r"^ViewDefinition \[[A-Za-z0-9_.,; -]{1,80}\]$")

#: Das Vokabular der Darstellungen — Wörter der Norm, keine Namen. Was nicht darin steht,
#: wird geleert (die Attribute sind optional).
DARSTELLUNG_VOKABULAR = frozenset({
    "model", "plan", "design", "sketch", "outline", "notdefined",
    "body", "axis", "box", "footprint", "annotation", "profile", "surface", "clearance",
    "cog", "lighting", "reference", "facetation", "body-fallback", "plan-annotation",
    "sweptsolid", "advancedsweptsolid", "brep", "advancedbrep", "surfacemodel",
    "tessellation", "mappedrepresentation", "clipping", "csg", "boundingbox", "curve",
    "curve2d", "curve3d", "geometricset", "geometriccurveset", "point", "pointcloud",
    "sectionedspine", "annotation2d", "fillarea", "segment", "lightsource", "solidmodel",
    "surface2d", "surface3d", "text",
})
DARSTELLUNG_ATTRIBUTE = ("ContextType", "ContextIdentifier", "RepresentationIdentifier",
                         "RepresentationType", "TargetView")

#: Einheitennamen der Norm (IfcConversionBasedUnit) — keine Namen von Menschen.
EINHEITEN_VOKABULAR = frozenset({
    "degree", "grad", "foot", "inch", "yard", "mile", "square foot", "square inch",
    "square yard", "acre", "square mile", "cubic foot", "cubic inch", "cubic yard",
    "litre", "liter", "gallon", "pound", "ounce", "ton", "kip", "minute", "hour", "day",
    "fluid ounce uk", "fluid ounce us", "pint uk", "pint us", "gallon uk", "gallon us",
    "us survey foot", "gon", "radian", "kilonewton", "btu",
})

_UMLAUTE = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss", "é": "e", "è": "e",
                          "à": "a"})


def normalwort(text) -> str:
    """Klein, Umlaute ausgeschrieben."""
    return str(text or "").lower().translate(_UMLAUTE)


def woerter(text) -> list[str]:
    """Ein Text in Wörter zerlegt — an allem, was kein Buchstabe ist."""
    return [w for w in re.split(r"[^a-z]+", normalwort(text)) if w]


def behaltene_woerter(*texte, liste=ROLLENWOERTER + MATERIALWOERTER,
                      ganzwort=GELAENDE_GANZWORT, hoechstens: int = 3) -> list[str]:
    """Die Wörter aus ``liste``/``ganzwort``, die in den Texten vorkommen — **nur diese**.

    Ausgegeben wird das Listenwort, nie das Wort aus dem Text: «Musterwand» ergibt «wand».
    So kann kein Name über diese Funktion in die Kopie gelangen. Längere Listenwörter
    zuerst («dachfenster» vor «dach»).
    """
    nach_laenge = sorted(liste, key=len, reverse=True)
    raus: list[str] = []
    for text in texte:
        for wort in woerter(text):
            treffer = wort if wort in ganzwort else next(
                (w for w in nach_laenge if w in wort), None)
            if treffer and treffer not in raus:
                raus.append(treffer)
    return raus[:hoechstens]


def ist_beschriftung(*texte) -> bool:
    """Nennt ein Bauteil sich Schild, Logo, Schriftzug? (Name oder ObjectType.)"""
    for text in texte:
        ws = woerter(text)
        if any(w in BESCHRIFTUNG_GANZWORT for w in ws):
            return True
        if any(t in w for w in ws for t in BESCHRIFTUNG_TEIL):
            return True
        if "plan" in ws and ("nr" in ws or "nummer" in ws):
            return True
    return False


def bauteilname(klasse: str, n: int, *texte) -> str:
    """«gelaende IfcSlab 3» — Rollenwörter **vorn**: Der glb-Knotenname kürzt den Namen
    nach 24 Zeichen (``ifc_to_glb_runner.NAME_HOECHSTENS``), und das Rollenwort ist das,
    was die Gelände- und Materialregeln lesen; der Zähler darf abgeschnitten werden."""
    rollen = behaltene_woerter(*texte)
    return " ".join(rollen + [f"{klasse} {n}"])


def materialname(name, n: int) -> str:
    """Nur Stoffwörter bleiben («Sichtbeton Muster» → «Sichtbeton»), sonst «Material N».

    «Material N» gilt in ``materialwahl.ist_benanntes_material`` als **unbenannt** — ein
    getilgter Name soll keine Wahl auslösen, die nur ein echter Stoffname auslösen darf.
    """
    behalten = behaltene_woerter(name, liste=MATERIALWOERTER, ganzwort=(), hoechstens=3)
    if behalten:
        return " ".join(w.capitalize() for w in behalten)
    return f"Material {n}"


def _nur_listenwoerter(wert: str) -> bool:
    teile = wert.split(" ")
    erlaubt = set(MATERIALWOERTER) | set(ROLLENWOERTER) | set(GELAENDE_GANZWORT)
    return bool(teile) and len(teile) <= 3 and all(normalwort(t) in erlaubt for t in teile)


def ist_neutral(klasse: str, attribut: str, wert, *, normsatz: bool = False) -> bool:
    """Ist dieser Textwert neutral — einer, den die Neutralisierung selbst schreibt oder der
    nur aus Wörtern der Norm und der Listen besteht?

    Die Restprüfung fragt das für **jeden** Text der fertigen Datei. Was hier nicht
    durchgeht, ist ein Resttext — gemeldet mit Klasse und Attribut, nie mit dem Wert.
    """
    if wert is None:
        return True
    wert = str(wert)
    if wert in NEUTRAL_KONSTANTEN:
        return True
    if (m := _ZAEHLNAME.match(wert)):
        rollen = (m.group("rollen") or "").split()
        return all(r in ROLLENWOERTER or r in MATERIALWOERTER or r in GELAENDE_GANZWORT
                   for r in rollen)
    if _nur_listenwoerter(wert):
        return True
    if attribut in DARSTELLUNG_ATTRIBUTE and wert.lower() in DARSTELLUNG_VOKABULAR:
        return True
    if klasse in ("IfcConversionBasedUnit", "IfcContextDependentUnit",
                  "IfcConversionBasedUnitWithOffset") and wert.lower() in EINHEITEN_VOKABULAR:
        return True
    if klasse in ("IfcPropertySet", "IfcElementQuantity") and attribut == "Name" \
            and _NORMSATZ.match(wert):
        return True
    if normsatz and attribut == "Name" and _NORMEIGENSCHAFT.match(wert):
        return True
    if attribut == "description" and _SICHT.match(wert):
        return True
    return False


def ist_normsatzname(name) -> bool:
    return bool(_NORMSATZ.match(str(name or "")))


def ist_georef_satz(name) -> bool:
    n = normalwort(name).replace("_", "").replace(" ", "")
    return any(w in n for w in GEOREF_SATZWOERTER)


def resttexte_zusammenfassen(funde) -> dict:
    """``[(klasse, attribut), …]`` → ``{"anzahl": n, "stellen": [{klasse, attribut, anzahl}]}``.

    Die Werte selbst kommen hier gar nicht erst an.
    """
    zaehler: dict[tuple[str, str], int] = {}
    for klasse, attribut in funde:
        zaehler[(klasse, attribut)] = zaehler.get((klasse, attribut), 0) + 1
    return {"anzahl": sum(zaehler.values()),
            "stellen": [{"klasse": k, "attribut": a, "anzahl": n}
                        for (k, a), n in sorted(zaehler.items())]}


#: Ab wieviel Metern vom Ursprung eine Koordinate als «Landeskoordinate» gilt: Dann
#: verrät die Geometrie die Lage selbst, auch ohne Georeferenz.
GROSSE_KOORDINATE_M = 10_000.0

#: Auf welches Raster der Versatz beim Verschieben gerundet wird (Meter). Gerundet, damit der
#: Versatz keine Messgrösse ist, die sich zurückrechnen liesse, und das Modell auf runden
#: Zahlen bleibt; 100 m genügen für die Genauigkeit (das Modell liegt danach innerhalb
#: weniger hundert Meter um den Ursprung) und verraten weniger als ein Meter-Versatz.
URSPRUNG_RASTER_M = 100.0


def groessenordnung_km(abstand_m: float) -> str | None:
    """Die Grössenordnung eines Abstands vom Ursprung als Klasse — nie die Zahl selbst.

    ``None`` unter :data:`GROSSE_KOORDINATE_M`; sonst «10–100», «100–1000», «1000–10000»
    oder «ab 10000» (km). Schweizer Landeskoordinaten (LV95, rund 2 600 000 / 1 200 000 m)
    fallen in «1000–10000».
    """
    km = float(abstand_m) / 1000.0
    if abstand_m <= GROSSE_KOORDINATE_M:
        return None
    for unten, oben in ((10, 100), (100, 1000), (1000, 10000)):
        if km < oben:
            return f"{unten}–{oben}"
    return "ab 10000"


def gerundeter_versatz(mitte: float, raster: float = URSPRUNG_RASTER_M) -> float:
    """Die Mitte auf das Raster gerundet (Meter) — der Versatz, der abgezogen wird."""
    return round(float(mitte) / raster) * raster


#: DIE VERSATZDATEI (Vorbereitung Umgebungsbauten, 25.10.2026): Zwei Dateien desselben Orts (Situationsmodell und
#: Umgebungsbauten) bekämen je ihren eigenen Median — verschieden gerundet, und die Bauten lägen daneben. Die erste
#: schreibt ihren Versatz in eine LOKALE Datei, die zweite liest ihn und schiebt um genau denselben. Der Wert steht
#: nur dort — nie im Bericht, im Ergebnis oder in einer Nachricht (Regel 3: er IST die Lage).
VERSATZ_SCHEMA = "aiimaging.ifc-versatz/v1"


def versatz_lesen(pfad) -> dict:
    """``{verschoben, versatz_m}`` aus einer Versatzdatei — oder ``ValueError`` mit einem Satz ohne Wert."""
    try:
        roh = json.loads(Path(pfad).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise ValueError(f"Versatzdatei nicht lesbar ({type(e).__name__}).") from None
    v = roh.get("versatz_m") if isinstance(roh, dict) else None
    if not isinstance(roh, dict) or roh.get("schema") != VERSATZ_SCHEMA or not isinstance(v, list) \
            or len(v) != 3 or not all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in v):
        raise ValueError("Versatzdatei hat nicht das Schema " + VERSATZ_SCHEMA + ".")
    return {"verschoben": bool(roh.get("verschoben")), "versatz_m": [float(x) for x in v]}


def versatz_schreiben(pfad, verschoben: bool, versatz_m) -> None:
    Path(pfad).write_text(json.dumps({"schema": VERSATZ_SCHEMA, "verschoben": bool(verschoben),
                                      "versatz_m": [float(x) for x in versatz_m],
                                      "hinweis": "LOKAL. Nie ins Repo, nie in eine Nachricht — der Wert ist die Lage."},
                                     indent=1) + "\n", encoding="utf-8")


def lage_vergleich(landeskoordinaten: bool, vorgabe: dict) -> str | None:
    """Passt diese Datei zum Versatz der ersten? ``None`` (ja) oder der Satz, warum nicht — ohne Wert.

    Die erste wurde verschoben (sie lag in Landeskoordinaten) — dann muss auch diese dort liegen. Die erste blieb
    lokal — dann darf diese nicht in Landeskoordinaten liegen. Sonst lägen die beiden Modelle Kilometer auseinander.
    """
    if vorgabe["verschoben"] and not landeskoordinaten:
        return ("Die erste Datei lag in Landeskoordinaten und wurde verschoben, diese liegt lokal — dieselbe "
                "Verschiebung legte sie Kilometer daneben. Nicht neutralisiert; die Lage beider prüfen.")
    if not vorgabe["verschoben"] and landeskoordinaten:
        return ("Die erste Datei blieb lokal (nicht verschoben), diese liegt in Landeskoordinaten — die beiden "
                "liegen nicht im selben System. Nicht neutralisiert; die Lage beider prüfen.")
    return None


# ======================================================================================
# Ab hier mit ifcopenshell — nur in diesem Prozess
# ======================================================================================

def _klassen(modell, name):
    try:
        return list(modell.by_type(name))
    except Exception:                                 # noqa: BLE001 — nicht im Schema
        return []


def _zaehlung(modell) -> dict[str, int]:
    z: dict[str, int] = {}
    for e in modell:
        z[e.is_a()] = z.get(e.is_a(), 0) + 1
    return z


def _ist_bauteil(e) -> bool:
    return (e.is_a("IfcElement") and not e.is_a("IfcFeatureElement")
            and not e.is_a("IfcVirtualElement") and bool(getattr(e, "Representation", None)))


def _n_bauteile(modell) -> int:
    return sum(1 for e in _klassen(modell, "IfcElement") if _ist_bauteil(e))


class _Schema:
    """Je Klasse: welche Attribute Text tragen können, und ob sie optional sind."""

    def __init__(self, modell):
        import ifcopenshell.ifcopenshell_wrapper as wrapper  # noqa: PLC0415
        self._schema = wrapper.schema_by_name(modell.schema)
        self._cache: dict[str, list] = {}

    def textattribute(self, klasse: str) -> list[tuple[int, str, bool, str]]:
        """``[(index, name, optional, art)]`` mit art ``text``/``liste``/``auswahl``."""
        if klasse in self._cache:
            return self._cache[klasse]
        raus = []
        for i, a in enumerate(self._schema.declaration_by_name(klasse).all_attributes()):
            typ = str(a.type_of_attribute())
            if a.name() == "GlobalId" or "IfcGloballyUniqueId" in typ \
                    or typ.startswith("<enumeration"):
                continue
            if typ.startswith(("<list", "<set", "<array", "<bag")):
                if "<select" in typ:
                    raus.append((i, a.name(), a.optional(), "auswahl"))
                elif "<string>" in typ and "<enumeration" not in typ:
                    raus.append((i, a.name(), a.optional(), "liste"))
            elif typ.startswith("<select"):
                raus.append((i, a.name(), a.optional(), "auswahl"))
            elif "<string>" in typ:
                raus.append((i, a.name(), a.optional(), "text"))
        self._cache[klasse] = raus
        return raus

    def optional(self, klasse: str, attribut: str) -> bool:
        for a in self._schema.declaration_by_name(klasse).all_attributes():
            if a.name() == attribut:
                return a.optional()
        return True


def _texte_im_wert(wert):
    """Alle Texte in einem Attributwert — auch in eingebetteten Typwerten (IfcLabel)."""
    if isinstance(wert, str):
        yield wert
    elif isinstance(wert, (tuple, list)):
        for w in wert:
            yield from _texte_im_wert(w)
    elif wert is not None and hasattr(wert, "is_a") and hasattr(wert, "id") and wert.id() == 0:
        inner = getattr(wert, "wrappedValue", None)
        if isinstance(inner, str):
            yield inner


def _normsatz_eigenschaft(modell, e) -> bool:
    """Steht diese Eigenschaft (nur) in Standardsätzen?"""
    saetze = [i for i in modell.get_inverse(e)
              if i.is_a("IfcPropertySet") or i.is_a("IfcElementQuantity")]
    return bool(saetze) and all(ist_normsatzname(s.Name) for s in saetze)


def restpruefung(modell) -> list[tuple[str, str]]:
    """Jeder Text der Datei, der nicht neutral ist — als ``(klasse, attribut)``."""
    schema = _Schema(modell)
    funde: list[tuple[str, str]] = []
    kopf = modell.header
    for attribut, werte in (
            ("name", [kopf.file_name.name]), ("time_stamp", [kopf.file_name.time_stamp]),
            ("author", list(kopf.file_name.author)),
            ("organization", list(kopf.file_name.organization)),
            ("preprocessor_version", [kopf.file_name.preprocessor_version]),
            ("originating_system", [kopf.file_name.originating_system]),
            ("authorization", [kopf.file_name.authorization]),
            ("description", list(kopf.file_description.description)),
            ("implementation_level", [kopf.file_description.implementation_level])):
        for w in werte:
            if not ist_neutral("HEADER", attribut, w):
                funde.append(("HEADER", attribut))
    for e in modell:
        klasse = e.is_a()
        attribute = schema.textattribute(klasse)
        if not attribute:
            continue
        normsatz = None
        for i, name, _opt, _art in attribute:
            for text in _texte_im_wert(e[i]):
                if ist_neutral(klasse, name, text):
                    continue
                if name == "Name" and (e.is_a("IfcProperty") or e.is_a("IfcPhysicalQuantity")):
                    if normsatz is None:
                        normsatz = _normsatz_eigenschaft(modell, e)
                    if ist_neutral(klasse, name, text, normsatz=normsatz):
                        continue
                funde.append((klasse, name))
    return funde


def _zeilen(wert):
    """Alle Zeilen, die ein Attributwert nennt, auch in verschachtelten Listen."""
    if isinstance(wert, (tuple, list)):
        for w in wert:
            yield from _zeilen(w)
    elif hasattr(wert, "is_a") and wert.id():
        yield wert


#: So viele Farben, Ebenen und Benennungen hat ein Körper höchstens; wen mehr Zeilen nennen, der ist geteilt.
ZUSAETZE_HOECHSTENS = 16


class _Entferner:
    """Entfernt Entitäten und merkt sich, wer auf sie zeigte.

    Nur diese «Betroffenen» können danach leer oder ungültig sein — :meth:`aufraeumen`
    prüft darum sie und nicht jede Entität der Datei. Ein Geländemodell hat Hunderttausende
    Punkte, und keiner davon zeigte je auf eine Beschriftung.
    """

    def __init__(self, modell, schema):
        self.modell = modell
        self.schema = schema
        self.betroffen: set[int] = set()

    def entfernen(self, e) -> None:
        try:
            for i in self.modell.get_inverse(e):
                self.betroffen.add(i.id())
            self.modell.remove(e)
        except Exception:                             # noqa: BLE001 — schon weg
            pass

    def produkt(self, produkt) -> None:
        """Ein Produkt samt Darstellung und Beziehungen entfernen (über die API)."""
        try:
            for i in self.modell.get_inverse(produkt):
                self.betroffen.add(i.id())
        except Exception:                             # noqa: BLE001
            pass
        # Lage und Form VOR der API lösen: Deren Aufräumen nimmt Zeilen mit, die sich das Teil mit
        # der Wand teilt. Die Wand stünde in der Kopie verdreht (A1509) oder verlöre ihre Form (A1526).
        # Das gilt auch für seine Öffnungen und Anschlüsse, die die API mit ihm entfernt.
        for teil in (*self._geht_mit(produkt), produkt):
            for attribut in ("ObjectPlacement", "Representation"):
                wurzel = getattr(teil, attribut, None)
                if wurzel is not None:
                    setattr(teil, attribut, None)
                    self._unbenutztes(wurzel)
        try:
            import ifcopenshell.api.root  # noqa: PLC0415
            ifcopenshell.api.root.remove_product(self.modell, product=produkt)
            return
        except Exception:                             # noqa: BLE001 — älteres ifcopenshell
            pass
        try:
            import ifcopenshell.api  # noqa: PLC0415
            ifcopenshell.api.run("root.remove_product", self.modell, product=produkt)
        except Exception:                             # noqa: BLE001
            self.entfernen(produkt)

    def _unbenutztes(self, e) -> None:
        """Eine Zeile und was nur sie brauchte entfernen; was noch jemand nennt, bleibt."""
        offen = [e.id()]
        while offen:
            # Über die Nummer: Nennen zwei Zeilen dieselbe, ist sie beim zweiten Mal schon weg, und
            # der Griff auf ein entferntes Objekt lässt ifcopenshell abstürzen.
            try:
                e = self.modell.by_id(offen.pop())
            except RuntimeError:
                continue
            if e.is_a("IfcRepresentationContext"):
                continue
            # Eine Richtung nennen oft Zehntausende: Zählen geht schnell, die Liste ansehen nicht.
            wie_oft = self.modell.get_total_inverses(e)
            if wie_oft > ZUSAETZE_HOECHSTENS:
                continue
            zusaetze = [v for v in self.modell.get_inverse(e) if self._nur_zusatz(v, e)] if wie_oft else []
            if wie_oft > len(zusaetze):
                continue
            offen += {t.id() for t in _zeilen(tuple(e))}
            self.modell.remove(e)
            for v in zusaetze:
                if v.is_a("IfcPresentationLayerAssignment"):
                    self.betroffen.add(v.id())
                else:
                    offen.append(v.id())

    def _nur_zusatz(self, v, e) -> bool:
        """Braucht ``v`` die Zeile ``e`` nur, um sie zu färben, einzuordnen oder zu benennen?"""
        if v.is_a("IfcPresentationLayerAssignment"):
            return True
        for klasse, attribut in (("IfcStyledItem", "Item"), ("IfcShapeAspect", "PartOfProductDefinitionShape"),
                                 ("IfcIndexedColourMap", "MappedTo"), ("IfcIndexedTextureMap", "MappedTo")):
            if v.is_a(klasse):
                return getattr(v, attribut, None) == e and not self.modell.get_total_inverses(v)
        return False

    @staticmethod
    def _geht_mit(produkt) -> list:
        """Die Öffnungen und Anschlüsse, die ``remove_product`` mit dem Teil entfernt."""
        return ([v.RelatedOpeningElement for v in getattr(produkt, "HasOpenings", None) or ()]
                + [t for v in getattr(produkt, "IsNestedBy", None) or () for t in v.RelatedObjects
                   if t.is_a("IfcDistributionPort")]
                + [v.RelatingPort for v in getattr(produkt, "HasPorts", None) or ()])

    def _leer(self, e) -> bool:
        """Ist eine Entität durch das Entfernen sinnlos geworden?"""
        if e.is_a("IfcRelationship"):
            for i in range(len(e)):
                name = e.attribute_name(i)
                if not name.startswith(("Related", "Relating")) or name.endswith("Priorities"):
                    continue
                wert = e[i]
                if wert is None and not self.schema.optional(e.is_a(), name):
                    return True
                if isinstance(wert, tuple) and not wert:
                    return True
            return False
        for klasse, attribut in (("IfcPropertySet", "HasProperties"),
                                 ("IfcComplexProperty", "HasProperties"),
                                 ("IfcElementQuantity", "Quantities"),
                                 ("IfcStyledItem", "Styles"),
                                 ("IfcPresentationStyleAssignment", "Styles"),
                                 ("IfcRepresentation", "Items"),
                                 ("IfcProductRepresentation", "Representations"),
                                 ("IfcPresentationLayerAssignment", "AssignedItems")):
            if e.is_a(klasse):
                return not getattr(e, attribut, None)
        return False

    def aufraeumen(self) -> None:
        while self.betroffen:
            ids, self.betroffen = self.betroffen, set()
            for nr in ids:
                try:
                    e = self.modell.by_id(nr)
                except Exception:                     # noqa: BLE001 — inzwischen entfernt
                    continue
                if self._leer(e):
                    if e.is_a("IfcPropertySetDefinition"):
                        for rel in [r for r in self.modell.get_inverse(e)
                                    if r.is_a("IfcRelDefinesByProperties")]:
                            self.entfernen(rel)
                    self.entfernen(e)
                    continue
                # Leere optionale Listen → $ (eine leere Liste ist in STEP ungültig).
                for i in range(len(e)):
                    wert = e[i]
                    if isinstance(wert, tuple) and not wert and self.schema.optional(
                            e.is_a(), e.attribute_name(i)):
                        e[i] = None
        for p in _klassen(self.modell, "IfcPropertyEnumeration"):
            if not self.modell.get_inverse(p):
                self.entfernen(p)


def _ist_textwert(wert) -> bool:
    for w in (wert if isinstance(wert, (tuple, list)) else (wert,)):
        if w is not None and hasattr(w, "is_a") and w.is_a() in TEXTWERTE:
            return True
    return False


def _eigenschaft_traegt_text(p) -> bool:
    if p.is_a("IfcPropertyReferenceValue"):
        return True
    for attribut in ("NominalValue", "EnumerationValues", "ListValues", "UpperBoundValue",
                     "LowerBoundValue", "SetPointValue", "DefiningValues", "DefinedValues"):
        if _ist_textwert(getattr(p, attribut, None)):
            return True
    return False


def _laengen_skala(modell) -> float:
    try:
        import ifcopenshell.util.unit  # noqa: PLC0415
        return float(ifcopenshell.util.unit.calculate_unit_scale(modell))
    except Exception:                                 # noqa: BLE001
        return 1.0


#: Wo in einer IFC Punkte stehen: einzeln, und seit IFC4 in Listen für Netze und Kurven.
PUNKT_KLASSEN = ("IfcCartesianPoint", "IfcCartesianPointList")


def _koordinaten(punkt) -> list:
    """Alle Zahlen eines Punkts oder einer Punktliste."""
    if punkt.is_a("IfcCartesianPoint"):
        return list(punkt.Coordinates or ())
    return [k for p in punkt.CoordList or () for k in p]


def _weiteste_punktkoordinate(modell, skala: float) -> float:
    """Die grösste Koordinate eines Punkts der Datei, in Metern (lokal, nicht Welt)."""
    return max((abs(float(k)) for klasse in PUNKT_KLASSEN for p in _klassen(modell, klasse) for k in _koordinaten(p)),
               default=0.0) * skala


def _verwaistes_entfernen(modell, grenze: float) -> None:
    """Punkte weit draussen, auf die nichts zeigt: Sie wandern mit keiner Platzierung und verrieten den Ort."""
    for klasse in PUNKT_KLASSEN:
        for p in _klassen(modell, klasse):
            if any(abs(k) > grenze for k in _koordinaten(p)) and not modell.get_inverse(p):
                modell.remove(p)


def _platzierungsorte(modell):
    """Die Weltlage des Einfügepunkts jedes Produkts mit Form, in Modelleinheiten."""
    import ifcopenshell.util.placement  # noqa: PLC0415
    punkte = []
    for produkt in _klassen(modell, "IfcProduct"):
        ort = getattr(produkt, "ObjectPlacement", None)
        if not getattr(produkt, "Representation", None) or ort is None \
                or not ort.is_a("IfcLocalPlacement"):
            continue
        try:
            m = ifcopenshell.util.placement.get_local_placement(ort)
        except Exception:                             # noqa: BLE001
            continue
        punkte.append((float(m[0][3]), float(m[1][3]), float(m[2][3])))
    return punkte


#: Umgebung, nicht Haus. Wo sie steht, bestimmt den Versatz nur, wenn sonst nichts da ist: Ein Gelände in
#: Landeskoordinaten neben einem Haus am Ursprung soll nicht das Haus wegschieben.
UMGEBUNG = {"IfcGeographicElement", "IfcSite", "IfcGrid", "IfcAnnotation"}


def _mitte_des_hauses(mitten: list[tuple[str, object]]):
    """Der Median je Achse aus (Klasse, Punkt), ohne die Umgebung, solange noch etwas anderes da ist."""
    punkte = [q for klasse, q in mitten if klasse not in UMGEBUNG] or [q for _, q in mitten]
    return tuple(sorted(float(q[a]) for q in punkte)[len(punkte) // 2] for a in range(3)) if punkte else None


def _geometriemitte(modell, skala: float):
    """Wo die meisten Formen in Weltlage stehen (Modelleinheiten): der Median ihrer Mitten. Teuer, darum nur
    der Rückfall, wenn die grossen Zahlen in den Formen selbst stecken und nicht in den Platzierungen.

    Der Median, nicht die Mitte von allem: Ein Gelände in Landeskoordinaten neben einem Haus am Ursprung zöge sie
    ins Leere dazwischen (A1566)."""
    import multiprocessing  # noqa: PLC0415

    import ifcopenshell.geom  # noqa: PLC0415
    einst = ifcopenshell.geom.settings()
    einst.set("use-world-coords", True)
    mitten = []
    it = ifcopenshell.geom.iterator(einst, modell, max(1, multiprocessing.cpu_count()))
    if not it.initialize():
        return None
    while True:
        form = it.get()                               # festhalten: ohne Namen gibt ifcopenshell den Speicher frei
        ecken = form.geometry.verts
        if ecken:
            mitten.append((form.type, [(min(ecken[a::3]) + max(ecken[a::3])) / 2.0 / skala for a in range(3)]))
        if not it.next():
            break
    return _mitte_des_hauses(mitten)                  # ifcopenshell liefert Meter, oben zurück in Modelleinheiten


def _punktmitte(modell):
    """Wie :func:`_geometriemitte`, aber ohne die Formen zu rechnen: der Median aus dem äussersten Punkt jedes Teils."""
    import numpy as np  # noqa: PLC0415
    from ifcopenshell.util.placement import get_local_placement  # noqa: PLC0415
    punkte = []
    for p in _klassen(modell, "IfcProduct"):
        eigene = [k for e in _koerper_von(p) for z in modell.traverse(e) if any(map(z.is_a, PUNKT_KLASSEN))
                  for k in ([z.Coordinates] if z.is_a("IfcCartesianPoint") else z.CoordList)]
        if eigene and p.ObjectPlacement is not None and _wandert_mit(p):
            weit = max(eigene, key=lambda k: max(map(abs, k)))
            punkte.append((p.is_a(), (get_local_placement(p.ObjectPlacement) @ np.array([*weit, 0.0, 0.0][:3] + [1.0]))[:3]))
    return _mitte_des_hauses(punkte)


def _traegt_form(produkt) -> bool:
    """Steht an seiner Platzierung etwas, das man sieht? Ein Raster hat Achsen auch ohne Darstellung."""
    return produkt.Representation is not None or produkt.is_a("IfcGrid")


def _aufteilen(koord, eltern, drehung, grenze: float):
    """Ein Rahmen bei ``koord``, dessen Umgebung um ``eltern`` wanderte: sein neuer Ort, und um wie viel sein Inhalt wandert."""
    import numpy as np  # noqa: PLC0415
    neu = koord - eltern
    if abs(neu).max() <= grenze:
        return neu, np.zeros(3)
    ziel = koord if abs(koord).max() <= grenze else np.where(abs(neu) > grenze, 0.0, neu)
    return ziel, drehung.T @ (ziel - neu)


class NichtMitverschoben(Exception):
    """Diese Form kann das Werkzeug nicht verschieben. Der Text ist ihre Klasse."""


class _Formen:
    """Verschiebt Formen in ihren eigenen Koordinaten, wenn die Landeskoordinaten darin stehen (A1564).

    Punkte und Achsen sind oft geteilt: Sie entstehen neu. Die Form selbst behält ihre Zeile, damit Farben und Verweise
    halten. Brauchen zwei Teile dieselbe Form verschieden verschoben, gibt es keine Kopie."""

    def __init__(self, modell, grenze: float):
        self.modell, self.grenze = modell, grenze
        self.neu: dict[tuple, object] = {}
        self.gewandert: dict[int, tuple] = {}         # Zeile der Form: um wie viel
        self.alte: list = []

    # ---- Bausteine, die neu entstehen
    def punkt(self, p, s):
        if len(p.Coordinates) < 3 and abs(s[2]) > self.grenze * 1e-9:
            raise NichtMitverschoben(p.is_a())        # flach, müsste aber in der Höhe wandern
        k = ("p", p.id(), *s)
        if k not in self.neu:
            self.neu[k] = self.modell.create_entity("IfcCartesianPoint", [float(a - b) for a, b in zip(p.Coordinates, s)])  # noqa: B905
            self.alte.append(p.id())
        return self.neu[k]

    def achse(self, a, s):
        k = ("a", a.id(), *s)
        if k not in self.neu:
            self.neu[k] = self.modell.create_entity(a.is_a(), self.punkt(a.Location, s), *list(a)[1:])
            self.alte.append(a.id())
        return self.neu[k]

    def rahmen(self, form, s, attribut="Position"):
        """Den Rahmen von ``form`` setzen. Zurück kommt, um wie viel der Inhalt darin noch wandert."""
        import numpy as np  # noqa: PLC0415
        from ifcopenshell.util.placement import get_axis2placement  # noqa: PLC0415
        a = getattr(form, attribut)
        if a is None:                                 # steht am Ursprung: derselbe Rahmen, ausgeschrieben
            flach = form.is_a("IfcProfileDef")
            null = self.modell.create_entity("IfcCartesianPoint", [0.0] * (2 if flach else 3))
            a = self.modell.create_entity("IfcAxis2Placement2D" if flach else "IfcAxis2Placement3D", null)
        ort = np.array([*a.Location.Coordinates, 0.0][:3], dtype=float)
        ziel, innen = _aufteilen(ort, s, get_axis2placement(a)[:3, :3], self.grenze)
        setattr(form, attribut, self.achse(a, ort - ziel))
        return innen

    # ---- Formen, die ihre Zeile behalten
    def __call__(self, e, s) -> None:
        import numpy as np  # noqa: PLC0415
        if e is None:
            return
        s = np.asarray(s, dtype=float)
        schon = self.gewandert.get(e.id())
        if schon is not None:
            if max(abs(a - b) for a, b in zip(schon, s, strict=True)) > self.grenze * 1e-9:
                raise NichtMitverschoben(e.is_a())    # zweimal gebraucht, verschieden verschoben
            return
        self.gewandert[e.id()] = tuple(s)
        for klasse, wie in self.WEGE:
            if e.is_a(klasse):
                wie(self, e, s)
                return
        raise NichtMitverschoben(e.is_a())

    def alle(self, liste, s):
        for e in liste or ():
            self(e, s)

    def _punkte(self, e, s, attribut):
        setattr(e, attribut, [self.punkt(p, s) for p in getattr(e, attribut)])

    def _liste(self, e, s):
        if e.is_a("IfcCartesianPointList2D") and abs(s[2]) > self.grenze * 1e-9:
            raise NichtMitverschoben(e.is_a())
        e.CoordList = [[float(a - b) for a, b in zip(p, s)] for p in e.CoordList]  # noqa: B905

    def _koerper(self, e, s):
        innen = self.rahmen(e, s)
        if innen.any():
            self(e.SweptArea, innen)
            if e.is_a("IfcExtrudedAreaSolidTapered") or e.is_a("IfcRevolvedAreaSolidTapered"):
                self(e.EndSweptArea, innen)
            if e.is_a("IfcRevolvedAreaSolid"):
                e.Axis = self.achse(e.Axis, innen)

    def _flaeche_gezogen(self, e, s):
        innen = self.rahmen(e, s)
        if innen.any():
            self(e.SweptCurve, innen)
            if e.is_a("IfcSurfaceOfRevolution"):
                e.AxisPosition = self.achse(e.AxisPosition, innen)

    def _nur_rahmen(self, e, s):
        if self.rahmen(e, s).any():
            raise NichtMitverschoben(e.is_a())

    def _achse_direkt(self, e, s):
        e.Position = self.achse(e.Position, s)

    def _halbraum(self, e, s):
        self(e.BaseSurface, s)
        if e.is_a("IfcPolygonalBoundedHalfSpace"):
            innen = self.rahmen(e, s)
            if innen.any():
                self(e.PolygonalBoundary, innen)
        elif e.is_a("IfcBoxedHalfSpace"):
            self(e.Enclosure, s)

    def _profil(self, e, s):
        if e.is_a("IfcParameterizedProfileDef"):
            self._nur_rahmen(e, s)
        elif e.is_a("IfcArbitraryClosedProfileDef"):
            self(e.OuterCurve, s)
            self.alle(getattr(e, "InnerCurves", ()), s)
        elif e.is_a("IfcArbitraryOpenProfileDef"):
            self(e.Curve, s)
        elif e.is_a("IfcCompositeProfileDef"):
            self.alle(e.Profiles, s)
        else:
            raise NichtMitverschoben(e.is_a())

    def _beschnitten(self, e, s):
        self(e.BasisCurve, s)
        for ende in ("Trim1", "Trim2"):
            setattr(e, ende, [self.punkt(t, s) if t.is_a("IfcCartesianPoint") else t for t in getattr(e, ende)])

    def _einsetzen(self, e, s):
        """Eine Vorlage: Meist wandert nur, wo sie steht. Stehen die grossen Zahlen in ihr, wandert sie selbst."""
        import numpy as np  # noqa: PLC0415
        ziel, vorlage = e.MappingTarget, e.MappingSource
        ort = np.array([*ziel.LocalOrigin.Coordinates, 0.0][:3], dtype=float)
        neu = ort - s
        innen = np.zeros(3)
        if abs(neu).max() > self.grenze:
            from ifcopenshell.util.placement import get_axis2placement  # noqa: PLC0415
            gerade = all(getattr(ziel, a, None) is None for a in ("Axis1", "Axis2", "Axis3")) and (ziel.Scale or 1.0) == 1.0
            if not gerade or not np.allclose(get_axis2placement(vorlage.MappingOrigin), np.eye(4)):
                raise NichtMitverschoben(e.is_a())
            neu, innen = _aufteilen(ort, s, np.eye(3), self.grenze)
        werte = list(ziel)
        werte[next(i for i in range(len(werte)) if ziel.attribute_name(i) == "LocalOrigin")] = self.punkt(ziel.LocalOrigin, ort - neu)
        e.MappingTarget = self.modell.create_entity(ziel.is_a(), *werte)
        self.alte.append(ziel.id())
        if innen.any():
            self.alle(vorlage.MappedRepresentation.Items, innen)

    def _teil(name):  # noqa: N805
        return lambda self, e, s: self(getattr(e, name), s)

    def _teile(name):  # noqa: N805
        return lambda self, e, s: self.alle(getattr(e, name), s)

    def _punktliste(name):  # noqa: N805
        return lambda self, e, s: self._punkte(e, s, name)

    def _kante(self, e, s):
        if e.is_a("IfcOrientedEdge"):
            self(e.EdgeElement, s)
            return
        self(e.EdgeStart, s)
        self(e.EdgeEnd, s)
        if e.is_a("IfcEdgeCurve"):
            self(e.EdgeGeometry, s)

    def _face(self, e, s):
        self.alle(e.Bounds, s)
        if e.is_a("IfcFaceSurface"):
            self(e.FaceSurface, s)

    def _brep(self, e, s):
        self(e.Outer, s)
        self.alle(getattr(e, "Voids", ()), s)

    def _boole(self, e, s):
        self(e.FirstOperand, s)
        self(e.SecondOperand, s)

    def _ein_punkt(name):  # noqa: N805
        return lambda self, e, s: setattr(e, name, self.punkt(getattr(e, name), s))

    def _menge(self, e, s):
        e.Elements = [self.punkt(x, s) if x.is_a("IfcCartesianPoint") else x for x in e.Elements]
        self.alle([x for x in e.Elements if not x.is_a("IfcCartesianPoint")], s)

    def _punktnetz(self, e, s):
        e.ControlPointsList = [[self.punkt(p, s) for p in reihe] for reihe in e.ControlPointsList]

    #: Was wandern kann. Eine Klasse, die hier fehlt, nennt der Satz. IfcSweptDiskSolid fehlt mit Absicht: ifcopenshell
    #: rechnet ein Rohr so weit draussen auf die falsche Seite, und dann lässt sich die Kopie nicht prüfen.
    WEGE = (
        ("IfcExtrudedAreaSolid", _koerper), ("IfcRevolvedAreaSolid", _koerper), ("IfcCsgPrimitive3D", _nur_rahmen),
        ("IfcCsgSolid", _teil("TreeRootExpression")), ("IfcBooleanResult", _boole), ("IfcHalfSpaceSolid", _halbraum),
        ("IfcManifoldSolidBrep", _brep), ("IfcConnectedFaceSet", _teile("CfsFaces")),
        ("IfcFace", _face), ("IfcFaceBound", _teil("Bound")), ("IfcPolyLoop", _punktliste("Polygon")),
        ("IfcEdgeLoop", _teile("EdgeList")), ("IfcVertexLoop", _teil("LoopVertex")), ("IfcEdge", _kante),
        ("IfcVertexPoint", _ein_punkt("VertexGeometry")), ("IfcShellBasedSurfaceModel", _teile("SbsmBoundary")),
        ("IfcFaceBasedSurfaceModel", _teile("FbsmFaces")), ("IfcTessellatedFaceSet", _teil("Coordinates")),
        ("IfcCartesianPointList", _liste), ("IfcPolyline", _punktliste("Points")), ("IfcIndexedPolyCurve", _teil("Points")),
        ("IfcTrimmedCurve", _beschnitten), ("IfcCompositeCurve", _teile("Segments")), ("IfcCompositeCurveSegment", _teil("ParentCurve")),
        ("IfcLine", _ein_punkt("Pnt")), ("IfcConic", _achse_direkt), ("IfcBSplineCurve", _punktliste("ControlPointsList")),
        ("IfcBSplineSurface", _punktnetz),
        ("IfcElementarySurface", _achse_direkt), ("IfcSweptSurface", _flaeche_gezogen), ("IfcCurveBoundedPlane", _teil("BasisSurface")),
        ("IfcRectangularTrimmedSurface", _teil("BasisSurface")), ("IfcGeometricSet", _menge), ("IfcBoundingBox", _ein_punkt("Corner")),
        ("IfcMappedItem", _einsetzen), ("IfcProfileDef", _profil), ("IfcGridAxis", _teil("AxisCurve")),
        ("IfcStyledItem", lambda self, e, s: None),
    )
    del _teil, _teile, _punktliste, _ein_punkt


def _koerper_von(produkt) -> list:
    """Alles, was an der Platzierung dieses Teils gezeichnet wird: Darstellungen, ihre Teilansichten, Achsen eines Rasters."""
    form, teile = produkt.Representation, []
    if form is not None:
        darstellungen = list(form.Representations)
        for ansicht in getattr(form, "HasShapeAspects", None) or ():
            darstellungen += ansicht.ShapeRepresentations
        teile += [e for d in darstellungen for e in d.Items]
    if produkt.is_a("IfcGrid"):
        teile += [*produkt.UAxes, *produkt.VAxes, *(produkt.WAxes or ())]
    return teile


def _platzierungen_verschieben(modell, versatz, grenze: float) -> tuple[int, dict[int, str], int]:
    """Alles um ``versatz`` (Modelleinheiten) verschieben, gleich auf welcher Stufe die grossen Zahlen stehen (A1564).

    Von oben nach unten. Jede Platzierung wandert so, dass alles mit einer Form genau um den Versatz wandert. Steht
    eine ohne Form danach weit draussen (das Grundstück bei null, das Gebäude in Landeskoordinaten), bleibt sie bei
    null, und den Unterschied tragen die darunter. Stehen die grossen Zahlen in der Form, trägt ihn die Form. Drehungen
    bleiben überall. Rückgabe: wie viele Platzierungen und Formen sich änderten, und welche Teile (Nummer) eine Form haben, die nicht
    wandern kann (deren Klasse), und wie viele Berührungsflächen zwischen zwei Teilen wegfielen.
    """
    import numpy as np  # noqa: PLC0415
    from ifcopenshell.util.placement import get_axis2placement  # noqa: PLC0415
    mit_form: dict[int, list] = {}
    for p in _klassen(modell, "IfcProduct"):
        if p.ObjectPlacement is not None and _traegt_form(p):
            mit_form.setdefault(p.ObjectPlacement.id(), []).append(p)
    formen, geht_nicht = _Formen(modell, grenze), {}
    zu_formen: list[tuple] = []

    def form_gross(ort) -> bool:
        return any(abs(k) > grenze for p in mit_form[ort.id()] for e in _koerper_von(p) for z in modell.traverse(e)
                   if any(map(z.is_a, PUNKT_KLASSEN)) for k in _koordinaten(z))

    darunter: dict[int, list] = {}
    offen = []
    for ort in _klassen(modell, "IfcLocalPlacement"):
        if ort.RelativePlacement is None:
            continue
        if ort.PlacementRelTo is None:
            offen.append((ort, np.array(versatz, dtype=float)))
        else:
            darunter.setdefault(ort.PlacementRelTo.id(), []).append(ort)
    anzahl = 0
    while offen:
        ort, eltern = offen.pop()                     # eltern: um wie viel der Rahmen darüber schon wanderte
        alt = ort.RelativePlacement
        koord = np.array(([*map(float, alt.Location.Coordinates), 0.0, 0.0])[:3])
        neu, eigen = koord - eltern, np.zeros(3)
        if abs(neu).max() > grenze and (ort.id() not in mit_form or form_gross(ort)):
            neu, eigen = _aufteilen(koord, eltern, get_axis2placement(alt)[:3, :3], grenze)
        if ort.id() in mit_form:
            zu_formen += [(p, eigen) for p in mit_form[ort.id()]]
        offen += [(kind, eigen) for kind in darunter.get(ort.id(), ())]
        if (neu == koord).all():
            continue
        # Eine Lage in 2D bleibt eine in 2D: Ihre Richtung hat zwei Zahlen und passt nur dort (A1526).
        flach = alt.is_a("IfcAxis2Placement2D") and not neu[2]
        punkt = modell.create_entity("IfcCartesianPoint", [float(k) for k in neu[:2 if flach else 3]])
        if flach:
            lage = modell.create_entity("IfcAxis2Placement2D", punkt, alt.RefDirection)
        else:                                         # 2D mit Höhe: die Richtung fehlt, der Vergleich weist es ab
            lage = modell.create_entity("IfcAxis2Placement3D", punkt, getattr(alt, "Axis", None),
                                        alt.RefDirection if alt.is_a("IfcAxis2Placement3D") else None)
        ort.RelativePlacement = lage
        formen.alte.append(alt.id())
        anzahl += 1

    beruehrungen = 0
    for p, s in zu_formen:
        if not s.any():
            continue
        try:
            for e in _koerper_von(p):
                formen(e, s)
        except NichtMitverschoben as fehler:
            geht_nicht[p.id()] = str(fehler)
        # Wo sich zwei Teile berühren, steht manchmal eine eigene Form in den Koordinaten dieses Teils.
        for bezug in modell.get_inverse(p):
            if getattr(bezug, "ConnectionGeometry", None) is not None:
                verbindung, bezug.ConnectionGeometry = bezug.ConnectionGeometry.id(), None
                formen.alte.append(verbindung)
                beruehrungen += 1
        anzahl += 1
    if formen.gewandert:                              # teilt ein Teil, das nicht wandern soll, eine gewanderte Form?
        for p, s in zu_formen:
            if s.any():
                continue
            for e in _koerper_von(p):
                if any(z.id() in formen.gewandert for z in modell.traverse(e)):
                    geht_nicht[p.id()] = e.is_a()
    _aufraeumen(modell, formen.alte)
    return anzahl, geht_nicht, beruehrungen


def _aufraeumen(modell, nummern) -> None:
    """Zeilen entfernen, auf die nichts mehr zeigt, samt allem, was nur sie brauchten.

    Alle auf einmal und jede Zeile je Durchgang nur einmal: Eine Richtung teilen sich oft Zehntausende Achsen, und nach
    ihren Benutzern zu fragen kostet jedes Mal alle."""
    offen = set(nummern)
    while offen:
        naechste: set[int] = set()
        for nr in offen:
            try:
                e = modell.by_id(nr)
            except RuntimeError:                      # schon entfernt
                continue
            if not modell.get_total_inverses(e):
                naechste |= {z.id() for z in modell.traverse(e, max_levels=1)[1:] if z.id()}
                modell.remove(e)
        offen = naechste


def _rahmen_auf_null(modell, grenze: float) -> bool:
    """Steht die Lage im Darstellungsrahmen, geht sie dort weg: Leser wenden ihn verschieden an, die Teile stehen ohne ihn richtig."""
    geaendert = False
    for rahmen in _klassen(modell, "IfcGeometricRepresentationContext"):
        alt = None if rahmen.is_a("IfcGeometricRepresentationSubContext") else rahmen.WorldCoordinateSystem
        if alt is None or not any(abs(k) > grenze for k in alt.Location.Coordinates):
            continue
        null = modell.create_entity("IfcCartesianPoint", [0.0] * len(alt.Location.Coordinates))
        rahmen.WorldCoordinateSystem = modell.create_entity(alt.is_a(), null, *list(alt)[1:])
        _aufraeumen(modell, [alt.id()])
        geaendert = True
    return geaendert


def ursprung_verschieben(modell, skala: float, vorgabe: dict | None = None) -> dict:
    """Das ganze Modell an einen lokalen Ursprung schieben, wenn es in Landeskoordinaten liegt.

    **Wo verschoben wird:** an den Platzierungen, von oben nach unten (:func:`_platzierungen_verschieben`), und nur wo
    die grossen Zahlen in den Formen stehen, an den Formen (:class:`_Formen`). Meist genügt die oberste Platzierung:
    Ihr Ort steht in Weltlage, und alles darunter wandert mit. Der Darstellungsrahmen steht danach auf null,
    ``IfcMapConversion`` bleibt auf 0. Jede verschobene Platzierung bekommt einen **neuen** Punkt: Ein Punkt kann von
    Formen mitbenutzt sein, die sonst mitwanderten.

    **Wie viel:** der Median der Einfügepunkte aller Produkte mit Form, auf
    :data:`URSPRUNG_RASTER_M` gerundet; stecken die grossen Zahlen in den Formen selbst,
    der Median ihrer Mitten. Die Höhe nur, wenn auch sie über :data:`GROSSE_KOORDINATE_M`
    liegt — 400 m über Meer bleiben 400 m.

    Rückgabe ohne den Versatz: ``verschoben``, ``groessenordnung_km``, ``weg``,
    ``n_platzierungen``, ``nicht_verschiebbar`` (Produkte ohne lokale Platzierung),
    ``rest_landeskoordinaten`` (die Datei trägt danach noch grosse Zahlen: dann gibt es keine Kopie).

    **Mit ``vorgabe``** (aus :func:`versatz_lesen`): kein eigener Median — verschoben wird um genau den Versatz der
    ersten Datei (``versatz_aus_datei``). Passt die Lage nicht (:func:`lage_vergleich`), steht der Satz unter
    ``widerspruch`` und es wird nichts verschoben. Der benutzte Versatz steht nur unter dem Schlüssel
    ``_versatz_m``, den :func:`neutralisieren` vor dem Bericht entfernt.
    """
    grenze = GROSSE_KOORDINATE_M / skala
    _verwaistes_entfernen(modell, grenze)
    orte = _platzierungsorte(modell)
    weit_platz = max((max(abs(x), abs(y), abs(z)) for x, y, z in orte), default=0.0)
    ganz_m = max(weit_platz * skala, _weiteste_punktkoordinate(modell, skala))
    rahmen_auf_null = _rahmen_auf_null(modell, grenze)
    abstand_m = max(weit_platz * skala, _weiteste_punktkoordinate(modell, skala)) if rahmen_auf_null else ganz_m
    bericht = {"verschoben": False, "groessenordnung_km": groessenordnung_km(ganz_m),
               "weg": None, "n_platzierungen": 0, "nicht_verschiebbar": 0, "rahmen_auf_null": rahmen_auf_null, "beruehrungen_weg": 0,
               "rest_landeskoordinaten": False, "_versatz_m": [0.0, 0.0, 0.0], "_geht_nicht": {}}
    if vorgabe is not None:
        bericht["versatz_aus_datei"] = True
        widerspruch = lage_vergleich(abstand_m > GROSSE_KOORDINATE_M, vorgabe)
        if widerspruch:
            bericht["widerspruch"] = widerspruch
            return bericht
    if abstand_m <= GROSSE_KOORDINATE_M:
        return bericht
    bericht["rest_landeskoordinaten"] = True          # bis unten das Gegenteil feststeht
    if vorgabe is not None:
        mitte = None
        bericht["weg"] = "versatzdatei"
    elif weit_platz > grenze and any(abs(sorted(p[a] for p in orte)[len(orte) // 2]) > grenze for a in range(3)):
        # DER MEDIAN, nicht die Mitte der Hüllbox: Ein einzelnes verirrtes Objekt am
        # Weltnullpunkt (eine Achse, ein Rest aus dem Export) zöge die Mitte auf halbem Weg
        # zwischen null und den Landeskoordinaten — und das Modell bliebe weit draussen.
        mitte = tuple(sorted(p[a] for p in orte)[len(orte) // 2] for a in range(3))
        bericht["weg"] = "platzierung"
    else:
        # Stehen sie in einem Profil, dreht dessen Rahmen sie noch: Dann muss die Form gerechnet werden.
        im_profil = any(abs(k) > grenze for q in _klassen(modell, "IfcProfileDef") for z in modell.traverse(q)
                        if any(map(z.is_a, PUNKT_KLASSEN)) for k in _koordinaten(z))
        mitte = (im_profil and _geometriemitte(modell, skala)) or _punktmitte(modell)
        bericht["weg"] = "geometrie"
        if mitte is None:
            bericht["weg"] = None
            return bericht
    if vorgabe is not None:
        versatz = [float(v) / skala for v in vorgabe["versatz_m"]]
    else:
        versatz = [gerundeter_versatz(m * skala) / skala if abs(m) > grenze else 0.0
                   for m in mitte]
    bericht["_versatz_m"] = [v * skala for v in versatz]
    bericht["n_platzierungen"], bericht["_geht_nicht"], bericht["beruehrungen_weg"] = _platzierungen_verschieben(modell, versatz, grenze)
    _verwaistes_entfernen(modell, grenze)
    bericht["nicht_verschiebbar"] = sum(
        1 for p in _klassen(modell, "IfcProduct")
        if getattr(p, "Representation", None)
        and not (getattr(p, "ObjectPlacement", None) is not None
                 and p.ObjectPlacement.is_a("IfcLocalPlacement")))
    bericht["verschoben"] = any(versatz) and bericht["n_platzierungen"] > 0
    nachher = max((max(abs(x), abs(y), abs(z)) for x, y, z in _platzierungsorte(modell)),
                  default=0.0) * skala
    bericht["rest_landeskoordinaten"] = bool(bericht["_geht_nicht"]) or (
        max(nachher, _weiteste_punktkoordinate(modell, skala)) > GROSSE_KOORDINATE_M)
    return bericht


#: Was Lage und Form eines Bauteils bestimmt. Stile fehlen hier: Farbe ist keine Form.
FORM_KLASSEN = ("IfcObjectPlacement", "IfcRepresentationItem", "IfcProfileDef", "IfcRepresentation",
                "IfcProductRepresentation", "IfcRepresentationMap", "IfcRepresentationContext",
                "IfcUnitAssignment", "IfcNamedUnit", "IfcMeasureWithUnit", "IfcVirtualGridIntersection",
                "IfcGridAxis")


def _nr(e):
    return None if e is None else e.id()


def _achsen(lage) -> tuple:
    """Die Zeilen von RefDirection und Axis; eine Lage in 2D hat nur die erste."""
    return _nr(lage.RefDirection), _nr(getattr(lage, "Axis", None))


def _wert(wert):
    """Ein Attributwert zum Vergleichen. Eine Zeile darin zählt als Nummer: Ihr Inhalt wird an ihr selbst verglichen."""
    if isinstance(wert, tuple):
        return tuple(_wert(w) for w in wert)
    return ("#", wert.id()) if hasattr(wert, "is_a") and wert.id() else str(wert)


def _wandert_mit(produkt) -> bool:
    """Hängt seine Lage an einer obersten Platzierung, wie sie :func:`ursprung_verschieben` verschiebt?"""
    ort, gesehen = produkt.ObjectPlacement, set()
    while getattr(ort, "PlacementRelTo", None) is not None:
        if ort.id() in gesehen:                       # im Kreis: keine oberste, also wandert nichts
            return False
        gesehen.add(ort.id())
        ort = ort.PlacementRelTo
    return ort is not None and ort.is_a("IfcLocalPlacement")


def _schnitte(modell) -> set[tuple]:
    return {(_nr(v.RelatingBuildingElement), _nr(v.RelatedOpeningElement))
            for v in _klassen(modell, "IfcRelVoidsElement")}


def _ohne_text(zeile: str) -> str:
    """Die Zeile, jeder Text darin wie leer: Ihn zu tilgen ändert keine Form."""
    return re.sub(r"'(?:[^']|'')*'", "$", zeile)


class Original:
    """Was der Vergleich am Ende vom Original wissen muss, festgehalten VOR der ersten Änderung (A1526)."""

    def __init__(self, modell, pfad: str):
        self.pfad = pfad
        self.zeilen = set(modell.wrapped_data.to_string().splitlines())
        self.teile = {p.id(): (p.is_a(), _nr(p.ObjectPlacement), _nr(p.Representation))
                      for p in _klassen(modell, "IfcProduct")}
        self.schnitte = _schnitte(modell)
        #: Jede Platzierung: Punkt, die Zeilen beider Richtungen und worauf sie steht.
        self.orte = {o.id(): ([*o.RelativePlacement.Location.Coordinates, 0.0][:3], _achsen(o.RelativePlacement), _nr(o.PlacementRelTo))
                     for o in _klassen(modell, "IfcLocalPlacement") if o.RelativePlacement is not None}
        self._modell = None
        self._ohne_text = None

    def gleich_bis_auf_text(self, zeile: str) -> bool:
        if self._ohne_text is None:
            self._ohne_text = {_ohne_text(z) for z in self.zeilen if "'" in z}
        return _ohne_text(zeile) in self._ohne_text

    def by_id(self, nr: int):
        """Die Zeile selbst. Selten gebraucht, darum wird die Datei erst hier noch einmal gelesen."""
        return self.modell().by_id(nr)

    def modell(self):
        if self._modell is None:
            import ifcopenshell  # noqa: PLC0415
            self._modell = ifcopenshell.open(self.pfad)
        return self._modell


def _teilansichten(produkt) -> list:
    form = produkt.Representation
    extra = [d for a in getattr(form, "HasShapeAspects", None) or () for d in a.ShapeRepresentations] if form is not None else []
    return extra + ([*produkt.UAxes, *produkt.VAxes, *(produkt.WAxes or ())] if produkt.is_a("IfcGrid") else [])


def _rahmen_nur_auf_null(original: Original, kopie, grenze: float) -> set[int]:
    """Die neuen Zeilen von Darstellungsrahmen, die weit draussen standen und jetzt auf null stehen, sonst gleich."""
    gut: set[int] = set()
    for rahmen in _klassen(kopie, "IfcGeometricRepresentationContext"):
        if rahmen.is_a("IfcGeometricRepresentationSubContext") or rahmen.WorldCoordinateSystem is None:
            continue
        neu = rahmen.WorldCoordinateSystem
        if f"{neu}" in original.zeilen or any(neu.Location.Coordinates):
            continue
        try:
            davor = original.by_id(rahmen.id())
        except RuntimeError:
            continue
        alt = davor.WorldCoordinateSystem
        gleich = [_wert(a) for i, a in enumerate(davor) if i != 4 and davor.attribute_type(i) != "STRING"] == [
            _wert(a) for i, a in enumerate(rahmen) if i != 4 and rahmen.attribute_type(i) != "STRING"]
        if gleich and alt.is_a() == neu.is_a() and _achsen(alt) == _achsen(neu) and any(abs(k) > grenze for k in alt.Location.Coordinates):
            gut |= {rahmen.id(), neu.id(), neu.Location.id()}
    return gut


def _punkte_ohne_koerper(teil):
    """Hüllboxen und lose Punkte: ifcopenshell zeichnet sie nicht, ihre Lage steht aber in ihren Punkten. Sonst None."""
    import numpy as np  # noqa: PLC0415
    punkte = []
    for e in getattr(teil, "Items", None) or ():
        if e.is_a("IfcBoundingBox"):
            ecke = np.array(e.Corner.Coordinates, dtype=float)
            punkte += [ecke, ecke + (e.XDim, e.YDim, e.ZDim)]
        elif e.is_a("IfcGeometricSet") and all(x.is_a("IfcCartesianPoint") for x in e.Elements):
            punkte += [np.array([*x.Coordinates, 0.0][:3], dtype=float) for x in e.Elements]
        else:
            return None
    return np.array(punkte) if punkte else None


def _netz(teil, matrix, einheit: float):
    """Ecken im Raum (Modelleinheiten) und Dreiecke einer Darstellung oder Kurve. None: lässt sich nicht rechnen."""
    import ifcopenshell.geom  # noqa: PLC0415
    import numpy as np  # noqa: PLC0415
    einst = ifcopenshell.geom.settings()
    einst.set("dimensionality", ifcopenshell.ifcopenshell_wrapper.CURVES_SURFACES_AND_SOLIDS)
    try:
        form = ifcopenshell.geom.create_shape(einst, teil)
    except Exception:                                 # noqa: BLE001
        return None
    form = getattr(form, "geometry", form)
    ecken = np.array(form.verts, dtype=float).reshape(-1, 3) / einheit
    if not len(ecken):
        ecken = _punkte_ohne_koerper(teil)
        if ecken is None:
            return None
        return ecken @ matrix[:3, :3].T + matrix[:3, 3], np.empty((0, 3), dtype=int), np.empty((0, 2), dtype=int)
    return ecken @ matrix[:3, :3].T + matrix[:3, 3], np.array(form.faces, dtype=int).reshape(-1, 3), np.array(form.edges, dtype=int).reshape(-1, 2)


def _steht_im_raum_gleich(original: Original, produkt, versatz) -> bool:
    """Punkt für Punkt: Steht jede Darstellung dieses Teils genau um ``versatz`` neben dem Original? Toleranz 0,1 mm."""
    import numpy as np  # noqa: PLC0415
    from ifcopenshell.util.placement import get_local_placement  # noqa: PLC0415
    alt = original.by_id(produkt.id())
    if alt.is_a() != produkt.is_a() or not _wandert_mit(produkt) or not _wandert_mit(alt):
        return False
    if (alt.Representation is None) != (produkt.Representation is None):
        return False
    listen = [[*(p.Representation.Representations if p.Representation is not None else ()), *_teilansichten(p)] for p in (alt, produkt)]
    if _nr(alt.Representation) != _nr(produkt.Representation) or [e.id() for e in listen[0]] != [e.id() for e in listen[1]] or not listen[0]:
        return False
    einheit = _laengen_skala(original.modell())
    m_alt, m_neu = get_local_placement(alt.ObjectPlacement), get_local_placement(produkt.ObjectPlacement)
    if abs(m_alt[:3, :3] - m_neu[:3, :3]).max() > 1e-9:
        return False
    # Der Versatz geht zuerst weg: So rechnen beide Seiten mit kleinen Zahlen.
    m_alt = m_alt.copy()
    m_alt[:3, 3] -= versatz
    paare = []
    for a, b in zip(*listen, strict=True):
        if a.is_a() != b.is_a():
            return False
        if a.is_a("IfcGridAxis"):
            if (a.SameSense, a.is_a()) != (b.SameSense, b.is_a()):
                return False
            a, b = a.AxisCurve, b.AxisCurve
        elif [x.is_a() for x in a.Items if x.is_a() not in ENTFERNEN_KLASSEN] != [x.is_a() for x in b.Items]:
            return False
        paare.append((_netz(a, m_alt, einheit), _netz(b, m_neu, einheit)))
    grenze = 1e-4 / einheit
    return all(x is not None and y is not None and _netz_gleich(x, y, grenze) for x, y in paare)


def _netz_gleich(a, b, toleranz: float) -> bool:
    """Dieselben Ecken in derselben Folge, dieselben Dreiecke und Kanten. Zerlegt ifcopenshell eine Fläche bei grossen Zahlen
    anders, entscheiden Fläche, Volumen und Schwerpunkt, und jede Ecke der einen Seite muss auf der anderen liegen."""
    import numpy as np  # noqa: PLC0415
    (pa, fa, ka), (pb, fb, kb) = a, b
    if not len(pa) or not len(pb):
        return False
    if pa.shape == pb.shape and abs(pa - pb).max() <= toleranz and np.array_equal(fa, fb) and np.array_equal(ka, kb):
        return True
    if not len(fa) or not len(fb):
        return False
    mitte = pb.mean(0)

    def masse(p, f):
        x, y, z = (p[f[:, i]] - mitte for i in range(3))
        kreuz = np.cross(y - x, z - x)
        flaeche = np.linalg.norm(kreuz, axis=1) / 2
        schwer = ((x + y + z) / 3 * flaeche[:, None]).sum(0) / max(flaeche.sum(), 1e-30)
        return flaeche.sum(), np.einsum("ij,ij->i", x, np.cross(y, z)).sum() / 6, schwer
    (f1, v1, s1), (f2, v2, s2) = masse(pa, fa), masse(pb, fb)
    gross = np.ptp(pb, axis=0).max()
    if abs(f1 - f2) > toleranz * gross * 10 or abs(v1 - v2) > toleranz * gross * gross * 10 or abs(s1 - s2).max() > toleranz * 10:
        return False
    wenig, viel = sorted((np.unique(pa.round(9), axis=0), np.unique(pb.round(9), axis=0)), key=len)
    return all(np.linalg.norm(viel - p, axis=1).min() <= toleranz * 10 for p in wenig)


def _anders_gewandert(original: Original, kopie, orte: dict, versatz, grenze: float) -> set[int]:
    """Welche Teile nicht genau um ``versatz`` wanderten, wenn auch Platzierungen unter der obersten sich änderten (A1564).

    Gerechnet wird der Ort im Raum, im Original und in der Kopie. Die Richtungen sind hier schon verglichen und
    dieselben. Nur ein Teil ohne Form, das weit vom Haus weg stand, darf anders stehen: Dort steht nichts.
    """
    import numpy as np  # noqa: PLC0415
    from ifcopenshell.util.placement import get_axis2placement  # noqa: PLC0415
    raum: dict[int, tuple] = {}                       # Platzierung: Drehung, Ort im Original, Ort in der Kopie

    def im_raum(nr):
        kette = []
        while nr is not None and nr not in raum:
            if nr in kette or nr not in orte or nr not in original.orte:
                return None                           # im Kreis oder an einem Raster: keine Weltlage
            kette.append(nr)
            nr = orte[nr][2]
        drehung, alt, neu = raum[nr] if nr is not None else (np.eye(3), np.zeros(3), np.zeros(3))
        for k in reversed(kette):
            alt = alt + drehung @ np.array(original.orte[k][0], dtype=float)
            neu = neu + drehung @ np.array(orte[k][0], dtype=float)
            drehung = drehung @ get_axis2placement(kopie.by_id(k).RelativePlacement)[:3, :3]
            raum[k] = drehung, alt, neu
        return drehung, alt, neu

    falsch = set()
    for p in _klassen(kopie, "IfcProduct"):
        if p.ObjectPlacement is None:
            continue
        lage = im_raum(p.ObjectPlacement.id())
        if lage is None:
            if _traegt_form(p):
                falsch.add(p.id())
            continue
        soll = lage[1] - versatz
        if abs(lage[2] - soll).max() > grenze * 1e-9 and (_traegt_form(p) or abs(soll).max() <= grenze):
            falsch.add(p.id())
    return falsch


def abweichende_bauteile(original: Original, kopie, zeilen, versatz=(0.0, 0.0, 0.0), grenze=GROSSE_KOORDINATE_M) -> dict[str, int]:
    """Was in der Kopie anders steht oder anders geformt ist als im Original: ``{Klasse: Anzahl}`` (A1526).

    ``kopie`` ist die geschriebene Datei, ``zeilen`` ihr Text. Verglichen wird Zeile für Zeile: Die
    Kopie behält die Nummern des Originals, und gleiche Zeilen ergeben dieselbe Lage und dieselbe
    Form. Das ist strenger als ein Vergleich der fertigen Eckpunkte und kostet einen Bruchteil davon.

    Erlaubt sind drei Unterschiede: der gemeinsame ``versatz`` (Modelleinheiten) an den Platzierungen, getilgter Text, und eine Beschriftung, die aus einer Darstellung verschwand.
    ``{"": 1}`` heisst: Einheit oder Achsen weichen ab, und kein einzelnes Bauteil ist schuld.
    """
    anders: set[int] = set()
    rahmen = {z.id() for k in _klassen(kopie, "IfcRepresentationContext") for z in kopie.traverse(k)}
    verschoben: set[int] = _rahmen_nur_auf_null(original, kopie, grenze)      # und dazu die neuen Zeilen der verschobenen Platzierungen
    orte: dict[int, tuple] = {}
    nur_oben = True                                   # wanderten genau die obersten, und genau um den Versatz?
    for ort in _klassen(kopie, "IfcLocalPlacement"):
        lage = ort.RelativePlacement
        if lage is None:
            continue
        orte[ort.id()] = punkt, richtungen, eltern = [*lage.Location.Coordinates, 0.0][:3], _achsen(lage), _nr(ort.PlacementRelTo)
        soll = original.orte.get(ort.id())
        if soll is None or soll[1:] != (richtungen, eltern):
            anders.add(ort.id())
            continue
        if eltern is not None and soll[0] == punkt:
            continue                                  # unberührt: Zeile für Zeile, wie alles andere
        verschoben |= {ort.id(), lage.id(), lage.Location.id()}
        nur_oben &= eltern is None and not any(abs(a - v - b) > 1e-9 * max(1.0, abs(a))
                                               for a, v, b in zip(soll[0], versatz, punkt, strict=True))

    def gleiche_zeile(e) -> bool:
        try:
            o = original.by_id(e.id())
        except Exception:                             # noqa: BLE001 — eine Zeile, die es nicht gab
            return False
        if o.is_a() != e.is_a():
            return False
        for i, (a, b) in enumerate(zip(o, e, strict=True)):
            if _wert(a) == _wert(b) or o.attribute_type(i) == "STRING":      # Text, keine Aufzählung
                continue
            if e.is_a("IfcRepresentation") and o.attribute_name(i) == "Items" and [_nr(x) for x in b or ()] == [
                    _nr(x) for x in a if x.is_a() not in ENTFERNEN_KLASSEN]:
                continue
            return False
        return True

    formt: dict[str, bool] = {}                       # je Klasse: bestimmt sie Lage oder Form?
    for zeile in zeilen:
        if zeile in original.zeilen or not zeile.startswith("#"):
            continue
        nummer, _, rest = zeile[1:].partition("=")
        klasse = rest.partition("(")[0]
        if formt.get(klasse) is False:
            continue
        if formt.get(klasse) and original.gleich_bis_auf_text(zeile):
            continue
        e = kopie.by_id(int(nummer))
        if klasse not in formt:
            formt[klasse] = not e.is_a("IfcStyledItem") and any(e.is_a(k) for k in FORM_KLASSEN)
        if formt[klasse] and e.id() not in verschoben and not gleiche_zeile(e):
            anders.add(e.id())

    teile = {p.id(): p for p in _klassen(kopie, "IfcProduct")}
    betroffen = {i for i, p in teile.items()
                 if original.teile.get(i) != (p.is_a(), _nr(p.ObjectPlacement), _nr(p.Representation))}
    if not nur_oben:
        betroffen |= _anders_gewandert(original, kopie, orte, versatz, grenze)
    if any(versatz):                                  # blieb es stehen, während alles andere wanderte?
        betroffen |= {i for i, p in teile.items() if p.Representation is not None and not _wandert_mit(p)}
    # Eine Öffnung, die ihre Wand nicht mehr ausschneidet, ändert deren Form.
    betroffen |= {wand for wand, oeffnung in original.schnitte - _schnitte(kopie)
                  if wand in teile and oeffnung in teile}
    geschnitten = {wand for wand, oeffnung in original.schnitte - _schnitte(kopie)}
    erklaert: set[int] = set()
    for i, p in teile.items() if anders else ((i, teile[i]) for i in sorted(betroffen)):
        zeilen_p = {z.id() for wurzel in (p.ObjectPlacement, p.Representation, *_teilansichten(p)) if wurzel is not None
                    for z in kopie.traverse(wurzel)} & anders if anders else set()
        if not zeilen_p and i not in betroffen:
            continue
        # Wanderte die Form selbst, sind ihre Zeilen andere. Dann zählt, ob jeder Punkt im Raum am richtigen Ort steht.
        if any(versatz) and i not in geschnitten and not zeilen_p & rahmen and _steht_im_raum_gleich(original, p, versatz):
            betroffen.discard(i)
            erklaert |= zeilen_p
        else:
            betroffen.add(i)
    zahl: dict[str, int] = {}
    for i in betroffen:
        zahl[teile[i].is_a()] = zahl.get(teile[i].is_a(), 0) + 1
    return dict(sorted(zahl.items())) or ({"": 1} if anders - erklaert else {})


def satz_abweichung(zahl: dict[str, int]) -> str:
    """Warum es keine Kopie gibt: Klassen und Zahlen, nie ein Name."""
    if "" in zahl:
        wer = "Einheiten oder Achsen der Kopie weichen vom Original ab"
    else:
        n = sum(zahl.values())
        wer = (("1 Teil steht oder ist" if n == 1 else f"{n} Teile stehen oder sind")
               + " in der Kopie anders als im Original (" + ", ".join(f"{k} ×{v}" for k, v in zahl.items()) + ")")
    return wer + ". Darum wurde keine Kopie geschrieben."


def satz_landeskoordinaten(modell, skala: float, geht_nicht: dict[int, str] | None = None) -> str:
    """Warum es keine Kopie gibt, wenn nach dem Verschieben noch grosse Zahlen dastehen: wen es trifft, was hilft.

    Trägt ein Teil wirklich Landeskoordinaten, nennt der Satz nur solche Teile: Die übrigen stehen bloss des
    Verschiebens wegen weit weg. Sonst sagt er nur, was sicher ist, nämlich dass die Teile weit weg liegen."""
    import ifcopenshell.util.placement  # noqa: PLC0415
    from ort_pruefen import im_landesnetz  # noqa: PLC0415 (im selben Ordner)
    grenze = GROSSE_KOORDINATE_M / skala
    land: dict[str, int] = {}
    fern: dict[str, int] = {}
    weiteste = {}                                     # je Zählung: der grösste Abstand
    nah = 0
    kette: dict[str, int] = {}                        # steht richtig, nur eine Platzierung darüber trägt grosse Zahlen
    rahmen = {z.id() for k in _klassen(modell, "IfcRepresentationContext") for z in modell.traverse(k)}
    for p in _klassen(modell, "IfcProduct"):
        if p.Representation is None:
            continue
        ort = p.ObjectPlacement

        def weit(wurzel):
            return [] if wurzel is None else [
                q for z in modell.traverse(wurzel) if any(map(z.is_a, PUNKT_KLASSEN)) and z.id() not in rahmen
                for q in ([z.Coordinates] if z.is_a("IfcCartesianPoint") else z.CoordList) if any(abs(k) > grenze for k in q)]
        eigene, darueber = weit(p.Representation), weit(ort)
        if ort is not None and _wandert_mit(p):       # bei einem Kreis gibt es keine Weltlage
            welt = [zeile[3] for zeile in ifcopenshell.util.placement.get_local_placement(ort)[:3]]
            if any(abs(k) > grenze for k in welt):
                eigene.append(welt)
        else:
            eigene, darueber = eigene + darueber, []
        if eigene or darueber:
            zahl = kette if not eigene else land if any(
                im_landesnetz(q[0] * skala, q[1] * skala) for q in eigene + darueber) else fern
            zahl[p.is_a()] = zahl.get(p.is_a(), 0) + 1
            weiteste[id(zahl)] = max(weiteste.get(id(zahl), 0.0), *(abs(k) * skala for q in eigene or darueber for k in q))
        nah += not eigene
    land = land or ({} if fern else kette)
    zahl = land or fern
    # Nur wenn der Rest beim Haus steht, ist es ein Abstand. Genannt wird die Grössenordnung, nie die Zahl.
    weg_km = nah and groessenordnung_km(weiteste.get(id(zahl), 0.0))
    davor = f"Abstand zum Haus: {weg_km.replace(chr(0x2013), ' bis ')} km. " if weg_km else ""
    arten = collections.Counter((geht_nicht or {}).values())
    if arten:
        davor += "Nicht mitverschieben liess sich: " + ", ".join(f"{k} ×{v}" for k, v in sorted(arten.items())) + ". "
    n = sum(zahl.values())
    klassen = ", ".join(f"{k} ×{v}" for k, v in sorted(zahl.items()))
    if land:
        wer = (("1 Teil trägt" if n == 1 else f"{n} Teile tragen") + f" Landeskoordinaten in der eigenen Form oder Lage ({klassen})")
        rat = "Im CAD diese Teile weglassen oder ohne Landeskoordinaten ausgeben."
    elif fern:
        return (davor + ("1 Teil liegt" if n == 1 else f"{n} Teile liegen") + f" mehr als 10 km weit weg vom Haus ({klassen}). Vielleicht sind es "
                "Landeskoordinaten, und die verrieten den Ort. Darum wurde keine Kopie geschrieben. "
                "Im CAD diese Teile zum Haus rücken oder weglassen.")
    else:
        wer, rat = "Die Datei trägt Landeskoordinaten ausserhalb der Bauteile", "Im CAD ohne Landeskoordinaten ausgeben."
    return f"{davor}{wer}, das verriete den Ort. Darum wurde keine Kopie geschrieben. {rat}"


def satz_ort(zahl: dict[str, int]) -> str:
    """Warum es keine Kopie gibt, wenn ihr fertiger Text den Ort noch nennt: Klassen und Anzahlen, nie die Zahl."""
    n = sum(zahl.values())
    return (("1 Angabe" if n == 1 else f"{n} Angaben") + " in der Kopie ("
            + ", ".join(f"{k} ×{v}" for k, v in zahl.items()) + (") verriete den Ort." if n == 1 else ") verrieten den Ort.")
            + " Darum wurde keine Kopie geschrieben. Im CAD ohne Landeskoordinaten und ohne Lagebezug ausgeben.")


def neutralisieren(ein: str, aus: str, *, ursprung: bool = True, versatz_lesen_aus=None,
                   versatz_schreiben_nach=None) -> dict:
    import ifcopenshell            # noqa: PLC0415 — bewusst lokal: nur in diesem Prozess
    import ifcopenshell.guid       # noqa: PLC0415
    from ort_pruefen import ort_des_originals, verdaechtig, zusammenzaehlen  # noqa: PLC0415 (im selben Ordner)

    # Die Versatzdatei VOR dem Öffnen lesen: eine unlesbare bricht ab, bevor gearbeitet wird.
    vorgabe = versatz_lesen(versatz_lesen_aus) if versatz_lesen_aus else None
    modell = ifcopenshell.open(ein)
    original = Original(modell, ein)
    skala = _laengen_skala(modell)
    ort, ortsangaben = {}, {}
    if ursprung:                                     # ohne Ursprung bleibt die Lage ausdrücklich stehen
        text = modell.wrapped_data.to_string()
        ort = ort_des_originals(text, skala)
        ortsangaben = verdaechtig(text, skala, ort)
        del text
    schema = _Schema(modell)
    vorher = _zaehlung(modell)
    n_bauteile_vorher = _n_bauteile(modell)
    warnungen: list[str] = []
    n_umbenannt = 0
    weg = _Entferner(modell, schema)

    # ── 1 · Beschriftung: Anmerkungen und Bauteile, die sich Schild/Logo/Text nennen.
    beschriftung: list[str] = []
    zaehler_b: dict[str, int] = {}
    # Erst suchen, dann entfernen: Mit einem Schild geht auch seine Öffnung, die in der Liste noch käme.
    for e in [e for e in _klassen(modell, "IfcElement") + _klassen(modell, "IfcProxy")
              if not e.is_a("IfcFeatureElement")
              and ist_beschriftung(getattr(e, "Name", None), getattr(e, "ObjectType", None))]:
        zaehler_b[e.is_a()] = zaehler_b.get(e.is_a(), 0) + 1
        beschriftung.append(f"{e.is_a()} {zaehler_b[e.is_a()]}")
        weg.produkt(e)
    for klasse in ("IfcAnnotation", "IfcSign"):
        for e in _klassen(modell, klasse):
            weg.produkt(e)

    # Der Platzhalter für Beschläge aus KosmoOrbit (A1509). Hier und nicht erst im Bild: Danach
    # nennt die Kopie KosmoOrbit nicht mehr, und niemand erkennt ihn wieder.
    from ifc_to_glb_runner import beschlag_platzhalter  # noqa: PLC0415 — liegt im selben Ordner
    platzhalter = beschlag_platzhalter(modell)
    n_platzhalter = len(platzhalter)
    for e in platzhalter:
        weg.produkt(e)

    # ── 2 · Georeferenz. Die Geometrie bleibt, wo sie ist.
    georef = False
    for site in _klassen(modell, "IfcSite"):
        for attribut in ("RefLatitude", "RefLongitude", "RefElevation", "LandTitleNumber"):
            if getattr(site, attribut, None) is not None:
                setattr(site, attribut, None)
                georef = True
    for e in _klassen(modell, "IfcCoordinateOperation"):
        for attribut in ("Eastings", "Northings", "OrthogonalHeight"):
            if getattr(e, attribut, None) not in (None, 0, 0.0):
                setattr(e, attribut, 0.0)
                georef = True
    for crs in _klassen(modell, "IfcCoordinateReferenceSystem"):
        georef = True
        if crs.Name is not None or not schema.optional(crs.is_a(), "Name"):
            crs.Name = "Lokal"
        for attribut in ("Description", "GeodeticDatum", "VerticalDatum", "MapProjection",
                         "MapZone"):
            if getattr(crs, attribut, None) is not None:
                setattr(crs, attribut, None)
    for satz in _klassen(modell, "IfcPropertySet"):
        if ist_georef_satz(satz.Name):
            georef = True
            for p in list(satz.HasProperties or ()):
                weg.entfernen(p)
            for rel in [r for r in modell.get_inverse(satz)
                        if r.is_a("IfcRelDefinesByProperties")]:
                weg.entfernen(rel)
            weg.entfernen(satz)

    # ── 3 · Text, Verweise, Adressen: als Klasse entfernt.
    for klasse in ENTFERNEN_KLASSEN:
        for e in _klassen(modell, klasse):
            weg.entfernen(e)

    # ── 4 · Eigenschaften mit Text.
    for p in _klassen(modell, "IfcProperty"):
        if _eigenschaft_traegt_text(p) or p.id() in ortsangaben:       # oder nennt den Ort als Zahl (A1566)
            weg.entfernen(p)
    for m in _klassen(modell, "IfcPhysicalSimpleQuantity"):
        if m.id() in ortsangaben:
            weg.entfernen(m)
    weg.aufraeumen()

    # ── 5 · Namen. Jede Zuweisung zählt als Umbenennung.
    def setze(e, attribut, wert):
        nonlocal n_umbenannt
        if getattr(e, attribut, None) != wert:
            setattr(e, attribut, wert)
            n_umbenannt += 1

    zaehler: dict[str, int] = {}

    def naechste(schluessel: str) -> int:
        zaehler[schluessel] = zaehler.get(schluessel, 0) + 1
        return zaehler[schluessel]

    for e in _klassen(modell, "IfcProject"):
        setze(e, "Name", "Projekt")
    for e in _klassen(modell, "IfcSite"):
        setze(e, "Name", "Grundstück")
    for e in _klassen(modell, "IfcBuilding"):
        setze(e, "Name", f"Gebäude {naechste('Gebäude')}")
    for e in sorted(_klassen(modell, "IfcBuildingStorey"),
                    key=lambda s: (s.Elevation if s.Elevation is not None else 0.0, s.id())):
        setze(e, "Name", f"Geschoss {naechste('Geschoss') - 1}")
    for e in _klassen(modell, "IfcSpace"):
        setze(e, "Name", f"Raum {naechste('Raum')}")
    for e in _klassen(modell, "IfcObjectDefinition"):
        if e.is_a("IfcProject") or e.is_a("IfcSite") or e.is_a("IfcBuilding") \
                or e.is_a("IfcBuildingStorey") or e.is_a("IfcSpace"):
            continue
        texte = (getattr(e, "Name", None), getattr(e, "ObjectType", None))
        if e.is_a("IfcElement") or e.is_a("IfcTypeProduct"):
            neu = bauteilname(e.is_a(), naechste(e.is_a()), *texte)
        else:
            neu = f"{e.is_a()} {naechste(e.is_a())}"
        setze(e, "Name", neu)
        if hasattr(e, "ObjectType"):
            rollen = behaltene_woerter(*texte)
            vordef = str(getattr(e, "PredefinedType", "") or "").upper()
            if rollen:
                setze(e, "ObjectType", " ".join(rollen))
            elif vordef == "USERDEFINED":
                setze(e, "ObjectType", "benutzerdefiniert")
            else:
                setze(e, "ObjectType", None)
    for e in _klassen(modell, "IfcPropertySetDefinition"):
        if hasattr(e, "Name") and not ist_normsatzname(e.Name):
            setze(e, "Name", f"Eigenschaften {naechste('Eigenschaften')}")
    for p in _klassen(modell, "IfcProperty") + _klassen(modell, "IfcPhysicalQuantity"):
        if not (_normsatz_eigenschaft(modell, p) and _NORMEIGENSCHAFT.match(p.Name or "")):
            setze(p, "Name", f"Wert {naechste('Wert')}")
    for klasse, attribut in (("IfcMaterial", "Name"), ("IfcMaterialLayerSet", "LayerSetName"),
                             ("IfcMaterialLayer", "Name"), ("IfcMaterialProfileSet", "Name"),
                             ("IfcMaterialProfile", "Name"),
                             ("IfcMaterialConstituentSet", "Name"),
                             ("IfcMaterialConstituent", "Name"),
                             ("IfcPresentationStyle", "Name")):
        for e in _klassen(modell, klasse):
            alt = getattr(e, attribut, None)
            if alt is None and schema.optional(e.is_a(), attribut):
                continue
            setze(e, attribut, materialname(alt, naechste("Material")))
    for e in _klassen(modell, "IfcPresentationLayerAssignment"):
        setze(e, "Name", f"Ebene {naechste('Ebene')}")
    for e in _klassen(modell, "IfcPerson"):
        setze(e, "FamilyName", NEUTRAL_PROGRAMM)
        setze(e, "GivenName", None)
    for e in _klassen(modell, "IfcOrganization"):
        setze(e, "Name", NEUTRAL_PROGRAMM)
    for e in _klassen(modell, "IfcApplication"):
        setze(e, "ApplicationFullName", NEUTRAL_PROGRAMM)
        setze(e, "ApplicationIdentifier", NEUTRAL_PROGRAMM)
        setze(e, "Version", "0")
    for e in _klassen(modell, "IfcOwnerHistory"):
        setze(e, "CreationDate", NEUTRAL_ZEITSTEMPEL)
        setze(e, "LastModifiedDate", None)
    # Nur die umgerechneten Einheiten: Bei IfcSIUnit ist «Name» eine Aufzählung (METRE).
    for e in (_klassen(modell, "IfcConversionBasedUnit")
              + _klassen(modell, "IfcContextDependentUnit")):
        name = getattr(e, "Name", None)
        if isinstance(name, str) and not ist_neutral(e.is_a(), "Name", name):
            setze(e, "Name", f"Einheit {naechste('Einheit')}")

    # ── 6 · Alles übrige: jeder Text, der nicht neutral ist — optional geleert, Pflicht
    #       mit einem Zählnamen bzw. leer. Hier fällt auch, was keine Regel oben kennt.
    for e in list(modell):
        klasse = e.is_a()
        for i, name, optional, art in schema.textattribute(klasse):
            wert = e[i]
            texte = list(_texte_im_wert(wert))
            if not texte:
                continue
            if all(ist_neutral(klasse, name, t) for t in texte):
                continue
            if name == "Name" and (e.is_a("IfcProperty") or e.is_a("IfcPhysicalQuantity")) \
                    and all(ist_neutral(klasse, name, t, normsatz=_normsatz_eigenschaft(
                        modell, e)) for t in texte):
                continue
            if optional:
                e[i] = None
            elif art == "text":
                e[i] = f"{klasse} {naechste(klasse)}" if name == "Name" else ""
            elif art == "liste":
                e[i] = ("",)
            else:
                # Pflicht-Auswahl mit Text (selten): ein leeres Label an seiner Stelle.
                e[i] = modell.create_entity("IfcLabel", "")
            n_umbenannt += 1

    # ── 7 · GlobalIds neu: Die Kopie lässt sich nicht über die Kennung zuordnen.
    n_guid = 0
    for e in _klassen(modell, "IfcRoot"):
        e.GlobalId = ifcopenshell.guid.new()
        n_guid += 1

    # ── 8 · Der Dateikopf.
    kopf = modell.header
    kopf.file_name.name = NEUTRAL_DATEINAME
    kopf.file_name.time_stamp = NEUTRAL_ZEIT
    kopf.file_name.author = ("",)
    kopf.file_name.organization = ("",)
    kopf.file_name.preprocessor_version = NEUTRAL_PROGRAMM
    kopf.file_name.originating_system = NEUTRAL_PROGRAMM
    kopf.file_name.authorization = ""
    sichten = [d for d in kopf.file_description.description if _SICHT.match(str(d))]
    kopf.file_description.description = tuple(sichten) or ("ViewDefinition [CoordinationView]",)

    # ── 9 · Lage in der Geometrie selbst: Landeskoordinaten verraten den Ort UND brechen
    #       die Kette (float32 in glb und Blender, Auto-Kameras, Geländeerkennung). Mit
    #       `ursprung` wird das ganze Modell an einen lokalen Ursprung geschoben.
    if ursprung:
        lage = ursprung_verschieben(modell, skala, vorgabe)
        benutzt = lage.pop("_versatz_m", [0.0, 0.0, 0.0])
        geht_nicht = lage.pop("_geht_nicht", {})
        if lage.get("widerspruch"):
            # NICHT SCHREIBEN: eine Kopie, die neben dem Situationsmodell läge, ist schlimmer als keine.
            return {"status": "lage_widerspruch", "error": lage["widerspruch"], "ursprung": lage}
        if lage["rest_landeskoordinaten"]:
            return {"status": "landeskoordinaten", "error": satz_landeskoordinaten(modell, skala, geht_nicht)}
    else:
        benutzt = [0.0, 0.0, 0.0]
        weit = max(_weiteste_punktkoordinate(modell, skala),
                   max((max(abs(c) for c in p) for p in _platzierungsorte(modell)),
                       default=0.0) * skala)
        lage = {"verschoben": False, "groessenordnung_km": groessenordnung_km(weit),
                "weg": None, "n_platzierungen": 0, "nicht_verschiebbar": 0,
                "rest_landeskoordinaten": weit > GROSSE_KOORDINATE_M}
    lage["verlangt"] = bool(ursprung)
    landeskoordinaten = lage["groessenordnung_km"] is not None
    if lage["rest_landeskoordinaten"]:                # nur mit --ohne-ursprung
        warnungen.append(
            f"Koordinaten liegen über {int(GROSSE_KOORDINATE_M / 1000)} km vom Ursprung "
            "entfernt — wohl Landeskoordinaten — und das Modell wurde NICHT verschoben "
            "(ohne --ursprung). Die Kopie ist NICHT anonym: Die Lage folgt aus der Geometrie "
            "selbst, und Bild und Kameras rechnen dann weit draussen.")
    if lage["verschoben"]:
        warnungen.append(
            f"Modell aus Landeskoordinaten (Grössenordnung {lage['groessenordnung_km']} km) "
            "an einen lokalen Ursprung verschoben, auf 100 m gerundet; die Höhe nur, wenn "
            "auch sie über 10 km lag.")
    if lage.get("rahmen_auf_null"):
        warnungen.append("Der Darstellungsrahmen trug Landeskoordinaten. Er steht in der Kopie auf null.")
    if lage.get("beruehrungen_weg"):
        warnungen.append(f"Berührungsflächen zwischen Teilen fehlen in der Kopie ({lage['beruehrungen_weg']}): Sie standen in "
                         "Landeskoordinaten. Die Teile selbst sind vollständig.")
    if lage["nicht_verschiebbar"]:
        warnungen.append(f"{lage['nicht_verschiebbar']} Produkt(e) mit Form ohne lokale "
                         "Platzierung — nicht verschoben.")
    if beschriftung:
        warnungen.append(f"{len(beschriftung)} Bauteil(e) als Beschriftung entfernt "
                         "(Name oder Objekttyp nannte Schild, Logo, Text o. ä.).")

    if n_platzhalter:
        warnungen.append(("1 Beschlag steht" if n_platzhalter == 1 else f"{n_platzhalter} Beschläge stehen")
                         + " in der Datei nur als Angabe, ohne eigene Form. "
                         + ("Er ist" if n_platzhalter == 1 else "Sie sind") + " in der Kopie weggelassen.")

    # ── 10 · Steht jedes Teil noch, wo es stand? An der GESCHRIEBENEN Datei, und das Ziel
    #        entsteht erst danach: Eine Kopie mit verdrehten Wänden gibt es nicht (A1526).
    vorlaeufig = Path(aus).with_name(f".{Path(aus).stem}.ungeprueft-{os.getpid()}.ifc")
    try:
        modell.write(str(vorlaeufig))
        geschrieben = ifcopenshell.open(str(vorlaeufig))
        text = vorlaeufig.read_text(encoding="latin-1")
        abweichung = abweichende_bauteile(original, geschrieben, text.splitlines(), [v / skala for v in benutzt],
                                          GROSSE_KOORDINATE_M / skala)
        if abweichung:
            return {"status": "abweichung", "error": satz_abweichung(abweichung), "abweichung": abweichung}
        # Nennt der fertige Text den Ort noch irgendwo, gleich ob verschoben wurde (A1566)? Mit --ohne-ursprung
        # ist die Kopie ausdrücklich nicht anonym, und der Bericht sagt es.
        verrat = zusammenzaehlen(verdaechtig(text, skala, ort)) if ursprung else {}
        if verrat:
            return {"status": "ort", "error": satz_ort(verrat)}
        # ── 11 · Die Restprüfung, ebenso an der geschriebenen Datei. Das Ziel ersetzen ist der
        #        letzte Schritt: Bricht vorher etwas ab, steht dort keine ungeprüfte Kopie.
        rest = resttexte_zusammenfassen(restpruefung(geschrieben))
        nachher = _zaehlung(geschrieben)
        n_bauteile_nachher = _n_bauteile(geschrieben)
        if ursprung and versatz_schreiben_nach:
            versatz_schreiben(versatz_schreiben_nach, lage["verschoben"], benutzt)
            lage["versatz_geschrieben"] = True
        os.replace(vorlaeufig, aus)
    finally:
        vorlaeufig.unlink(missing_ok=True)

    entfernt = {k: n - nachher.get(k, 0) for k, n in sorted(vorher.items())
                if n - nachher.get(k, 0) > 0}
    return {
        "status": "ok",
        "schema": modell.schema,
        "n_entfernt": entfernt,
        "n_entfernt_summe": sum(entfernt.values()),
        "n_umbenannt": n_umbenannt,
        "n_globalid_neu": n_guid,
        "georeferenz_entfernt": georef,
        # Lag die Geometrie selbst in Landeskoordinaten? Und ist sie verschoben? Nie der
        # Versatz selbst — er IST die Lage.
        "landeskoordinaten": landeskoordinaten,
        "ursprung": lage,
        "beschriftung_entfernt": beschriftung,
        "resttexte": rest,
        "n_bauteile": {"vorher": n_bauteile_vorher, "nachher": n_bauteile_nachher},
        "n_entitaeten": {"vorher": sum(vorher.values()), "nachher": sum(nachher.values())},
        "warnungen": warnungen,
        "hinweis": ("Der Bericht nennt nur Zahlen und Klassen, nie einen ursprünglichen "
                    "Text. Die Form eines echten Orts bleibt erkennbar."),
        "error": None,
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="IFC neutralisieren. Läuft im .venv-ifc.")
    ap.add_argument("ein")
    ap.add_argument("aus")
    ap.add_argument("--report", default=None)
    ap.add_argument("--ursprung", action=argparse.BooleanOptionalAction, default=True)
    ap.add_argument("--versatz-lesen", default=None)
    ap.add_argument("--versatz-schreiben", default=None)
    a = ap.parse_args(argv)
    try:
        rep = neutralisieren(a.ein, a.aus, ursprung=a.ursprung, versatz_lesen_aus=a.versatz_lesen,
                             versatz_schreiben_nach=a.versatz_schreiben)
    except ValueError as e:                           # die Versatzdatei: ein eigener Satz, ohne Wert
        rep = {"status": "error", "error": str(e)}
    except Exception as e:                            # noqa: BLE001 — Fehler als Report
        # NUR DIE ART DES FEHLERS: Eine Meldung von ifcopenshell kann einen Wert aus der
        # Datei zitieren, und ein Wert kann ein Name sein.
        rep = {"status": "error", "error": f"{type(e).__name__} beim Neutralisieren"}
    text = json.dumps(rep, indent=2, ensure_ascii=False)
    if a.report:
        with open(a.report, "w", encoding="utf-8") as fh:
            fh.write(text)
    print(text)
    return 0 if rep["status"] == "ok" else (4 if rep["status"] == "lage_widerspruch" else 1)


if __name__ == "__main__":
    sys.exit(main())
