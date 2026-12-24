"""Die Tür, an der ein Modell hereinkommt — **und ein Satz darüber, ob damit zu rechnen ist.**

**Der Anlass** (Bestandsaufnahme 19.09.2026, gemessen und nicht geschätzt): Neunzehn
Stellen im Kern nehmen eine Modelldatei entgegen. **Genau zwei** sehen hinein, bevor
gerechnet wird. Der IFC-Eingang prüft weder Existenz noch Endung noch Inhalt; eine JPG
mit dem Namen ``model.glb`` kommt mit **null Mängeln** durch; ``.skp``, ``.3dm`` und
``.dwg`` haben keinen eigenen Satz und laufen als kaputte IFC ins Leere.

Und die Bausteine für genau diese Prüfung lagen fertig da — mit **null
Produktivaufrufern**: :mod:`aiimaging.herkunft` liest Format, Einheit und Hochachse aus
dem Dateikopf, :mod:`aiimaging.glbbox` rechnet Hüllbox und Geländetrennung in
Millisekunden.

    *Der Prototyp misst besser, als er prüft.*

Dieses Modul ist die Antwort darauf. Es beantwortet **eine** Frage:

    **Ist mit dieser Datei zu rechnen — und wenn nein, warum nicht?**

**Was es ausdrücklich NICHT tut:**

* Es wandelt nichts um. Keine Konversion, kein Subprozess, kein ``.venv-ifc``, kein
  Blender, keine GPU. Ein Sichtgang, der eine halbe Stunde dauert, ist kein Sichtgang.
* Es repariert nichts. Eine Datei mit falscher Einheit wird **gemeldet**, nicht skaliert —
  ein stillschweigend behobener Fehler wandert unbemerkt durch die ganze Kette.
* Es entscheidet nicht über die Hochachse. Es sagt nur, ob sie feststeht.

**Was «brauchbar» hier heisst, und die drei Antworten sind nicht zwei:**

``True``
    Format erkannt, Kopf lesbar, nichts spricht dagegen. Das ist **keine Zusage**, dass
    der Lauf gelingt — nur, dass er sich lohnt.
``False``
    Es spricht etwas dagegen, und es steht in ``grund``. Hier wird abgeraten.
``None``
    **NICHT ENTSCHEIDBAR.** Die Datei liess sich nicht weit genug ansehen, um zu
    urteilen. *Das ist weder ein Ja noch ein Nein* — die dritte Antwort dieses Projekts,
    angewandt auf den Einlass.

Regel 4 (der Kern ist eine Bibliothek): Alles hier läuft aus reinem Python, ohne dass
eine Oberfläche, ein fremdes Environment oder eine Grafikkarte da sein muss.
"""
from __future__ import annotations

import gzip
import json
import math
import mmap
import os
import re
import shutil
import struct
import zlib
from functools import lru_cache
from pathlib import Path
from urllib.parse import quote, unquote
from xml.parsers import expat

from aiimaging import herkunft

__all__ = [
    "EIGENE_UMWANDLUNG", "EXPORTWEG_ALLGEMEIN", "EXPORTWEG_RHINO", "EXPORTWEG_SKETCHUP",
    "EinlassError", "FASSUNGSABHAENGIG", "FREMDE_FORMATE",
    "GROESSE_WARNSCHWELLE_BYTE", "KOPF_LESEFENSTER_BYTE", "OBJ_LESEFENSTER_BYTE",
    "UNSERE_FORMATE", "exportweg_fuer_endung", "sichte",
]


class EinlassError(ValueError):
    """Der Sichtgang selbst ist gescheitert — nicht die Datei.

    **Der Unterschied ist die ganze Sorgfalt dieses Moduls.** Eine unbrauchbare Datei ist
    ein *Befund* und kommt als ``brauchbar: False`` zurück; ein Sichtgang, der nicht
    stattfinden konnte, ist ein *Fehler des Werkzeugs* und fliegt. Wer beides
    zusammenwirft, kann später nicht mehr unterscheiden, ob die Datei schlecht war oder
    die Prüfung.
    """


#: Die Formate, mit denen dieses Projekt rechnen kann. Gleichlautend mit
#: ``kosmo_szene.UNSERE_FORMATE`` — hier noch einmal genannt, weil ein Einlass, der seine
#: eigene Antwort aus einem Vertragsmodul holt, von dessen Änderungen abhängt.
UNSERE_FORMATE = ("glb", "gltf", "ifc")

#: Ab welcher Dateigrösse gewarnt wird. **GESETZT, nicht gemessen** — und der Grund, dass
#: sie überhaupt hier steht, ist ein Befund: Bis zum 19.09.2026 gab es im ganzen Kern
#: **keine einzige Grössengrenze**. Was stattdessen zuschlug, war die Zeitfrist von 300 s,
#: und die meldete sich als rohe Bibliotheksausnahme statt als Satz.
#:
#: 500 MB ist die Grössenordnung, ab der ein IFC-Import auf einem Laptop Minuten statt
#: Sekunden braucht. **Gewarnt wird, nicht gesperrt:** Wer eine grosse Datei hat, hat sie,
#: und eine Sperre wäre eine Entscheidung über fremde Geduld.
GROESSE_WARNSCHWELLE_BYTE = 500 * 1024 * 1024

#: Wieviel vom Dateianfang gelesen wird, um das Format am **Inhalt** zu erkennen.
#: Die längste Kennung unten ist 24 Byte; 512 gibt Luft für Dateien, die ein
#: Byte-Reihenfolge-Zeichen oder Leerraum voranstellen.
KOPF_LESEFENSTER_BYTE = 512

#: Formate, die wir **nicht selbst lesen, aber selbst umwandeln** — seit dem 21.09.2026.
#:
#: **Warum es diese dritte Kategorie geben musste.** Bis zum 21.09.2026 kannte dieser
#: Sichtgang zwei Sorten: unsere Formate und fremde. Eine FBX fiel unter «fremd» und bekam
#: den Rat, sie doch bitte selbst in Blender nach glTF zu exportieren.
#:
#: Seit :mod:`aiimaging.importeur` existiert, ist dieser Rat falsch — **wir tun das
#: selbst**, über denselben Blender-Subprozess, der ohnehin läuft. Ein Türsteher, der
#: jemanden wegschickt, für den drinnen längst gedeckt ist, ist schlimmer als keiner: Er
#: macht die neue Fähigkeit unerreichbar und sieht dabei sorgfältig aus.
#:
#:     *Eine Fähigkeit, von der die Tür nichts weiss, gibt es für den Benutzer nicht.*
#:
#: **Kennung UND Endung müssen passen.** ``<?xml`` steht am Anfang jeder XML-Datei; nur
#: zusammen mit ``.dae`` oder ``.x3d`` ist daraus ein Modell zu schliessen. Der
#: Subprozess wählt seinen Importeur nach der Endung, und eine Datei, deren Endung er
#: nicht kennt, käme dort ohne Weg an.
#:
#: Formate ohne eigene Kennung (``.obj``, ``.ply``, ``.usda``, ``.abc``) stehen hier
#: **nicht**: Sie sind am Inhalt nicht zu erkennen und fallen darum in «nicht
#: entscheidbar» — und das lässt der Importeur durch, weil abgewiesen nur wird, was
#: sicher falsch ist.
#: Formate aus :data:`EIGENE_UMWANDLUNG`, deren Umwandlung an der **Blender-Fassung**
#: hängt. Gemessen am 21.09.2026 (`auf-20260921-126`): In Blender 5.2.1 sind Collada und
#: X3D **entfernt**, nicht umbenannt — Import wie Export. Blender 4.2 liest beide.
FASSUNGSABHAENGIG: dict[str, str] = {
    ".dae": "In Blender 5.2 ist Collada entfernt; Blender 4.2 liest es.",
    ".x3d": "In Blender 5.2 ist X3D entfernt; Blender 4.2 liest es.",
}

EIGENE_UMWANDLUNG: tuple[tuple[bytes, int, tuple[str, ...], str], ...] = (
    (b"Kaydara FBX Binary", 0, (".fbx",), "Autodesk FBX"),
    (b"PXR-USDC", 0, (".usd", ".usdc"), "USD (binär)"),
    (b"solid ", 0, (".stl",), "STL (Text)"),
    (b"<?xml", 0, (".dae", ".x3d"), "Collada bzw. X3D"),
)


def _eigene_umwandlung(anfang: bytes, endung: str) -> str | None:
    """Können **wir** diese Datei umwandeln? Der Name des Formats, oder ``None``."""
    for kennung, versatz, endungen, name in EIGENE_UMWANDLUNG:
        if anfang[versatz:versatz + len(kennung)] == kennung and endung in endungen:
            return name
    return None


#: **Der Exportweg, Satz für Satz** (A1208, Owner-Antworten 9 und 28: Rhino und SketchUp
#: kommen über Export-Formate herein, nicht über Plugins).
#:
#: Jeder Satz nennt **Programm, Menü und Format**, denn nur so ist er eine Auskunft: *«Nicht
#: unterstützt» allein ist kein nächster Schritt.* OBJ und glTF liest dieses Werkzeug
#: selbst (OBJ über Blender, glTF durchgereicht); SketchUps ``.skp`` liest es nicht, weil
#: kein freier Leser dafür bekannt ist (Frage F2 der Sichtung, Empfehlung übernommen).
#:
#: **HERKUNFT DER MENÜNAMEN: GESETZT, nicht an den Programmen gemessen.** Die Menüs
#: heissen je nach Fassung und Sprache etwas anders; was hier steht, ist der Weg der
#: aktuellen Fassungen aus deren Dokumentation. Stimmt ein Name nicht, ist der Satz
#: weiter lesbar — er sagt Programm und Format, und das findet man.
EXPORTWEG_SKETCHUP = (
    "SketchUp: Datei → Exportieren → 3D-Modell …, als Dateityp glTF (.glb) oder Wavefront "
    "OBJ (.obj) wählen und die Einheit Meter einstellen — beides öffnet hier direkt. Auch "
    "IFC geht (Datei → Exportieren → IFC) und erhält die Bauteile.")
EXPORTWEG_RHINO = (
    "Rhino: Datei → Auswahl exportieren …, als Dateityp glTF (.glb) oder Wavefront OBJ "
    "(.obj) wählen und die Einheit Meter einstellen — beides öffnet hier direkt. Die Achse "
    "steht nicht in der Datei: Rhino schreibt sie wie im Modell, also Z oben, wenn der "
    "Export keine andere Achse anbietet. Wähle vor dem Rechnen unter «Modell», was oben ist: "
    "«Z oben», sonst «Y oben».")
EXPORTWEG_ANDERE = (
    "Revit, ArchiCAD und andere BIM-Programme: Datei → Exportieren → IFC. Blender: Datei → "
    "Exportieren → glTF 2.0 (.glb).")
EXPORTWEG_ALLGEMEIN = f"{EXPORTWEG_RHINO} {EXPORTWEG_SKETCHUP} {EXPORTWEG_ANDERE}"


def exportweg_fuer_endung(endung: str) -> str:
    """Der Satz, der sagt, wie man diese Datei aus dem Ausgangsprogramm herausbekommt.

    Für ``.skp`` der SketchUp-Weg, für alles Übrige die Liste der Programme. **Nie leer**:
    Eine Absage ohne Ausweg ist eine halbe Auskunft.
    """
    if str(endung).lower() == ".skp":
        return EXPORTWEG_SKETCHUP
    return ("Falls es ein Gebäudemodell ist: aus dem Programm, in dem es entstand, "
            "exportieren. " + EXPORTWEG_ALLGEMEIN)


#: Wieviel von einer OBJ gelesen wird, um sie zu deuten. Eine OBJ hat keinen Kopf; was sie
#: ist, zeigt der Inhalt. 8 MB sind bei Gebäudemodellen meist alles, und bei grösseren
#: Dateien genügt der Anfang für das Urteil «Eckpunkte und Flächen sind da». **GESETZT, nicht
#: gemessen.** Die Hüllbox wird dann nicht angegeben: eine halbe Hüllbox wäre eine falsche.
OBJ_LESEFENSTER_BYTE = 8 * 1024 * 1024

#: Programmname → Teilzeichenketten, an denen er in der Kommentarzeile oder im
#: ``generator`` eines Exports erkannt wird (kleingeschrieben verglichen).
_ERZEUGER = (("Rhino", ("rhino", "mcneel")), ("SketchUp", ("sketchup", "trimble")))

#: Was an der Hochachse zu tun ist, je Programm — als Satz, nicht als Vermutung.
#: Die Achse **steht in beiden Formaten nicht fest** (OBJ kennt keine; bei glTF hängt sie
#: bei Rhino an einem Schalter des Exporters, bei SketchUp ist sie nicht gemessen).
_ACHSE_HINWEIS = {
    "Rhino": ("Rhino arbeitet im Modell mit Z oben; ob der Export auf Y oben umrechnet, "
              "hängt an einer Einstellung des Exporters und steht nicht in der Datei. "),
    "SketchUp": ("SketchUp arbeitet im Modell mit Z oben; ob der Export auf Y oben "
                 "umrechnet, steht nicht in der Datei. "),
}


def _erzeuger(text: str) -> str | None:
    klein = (text or "").lower()
    for name, kennungen in _ERZEUGER:
        if any(k in klein for k in kennungen):
            return name
    return None


def _achsen_hinweis(erzeuger: str | None) -> str:
    return (_ACHSE_HINWEIS.get(erzeuger, "") +
            "Welche Achse oben ist, steht in dieser Datei nicht fest — sie muss beim "
            "Rendern angegeben werden, sonst liegt das Gebäude auf der Seite.")


def _lies_obj(pfad: Path, anfang: bytes) -> dict:
    """Eine OBJ deuten: Eckpunkte, Flächen, Gruppennamen, Hüllbox in den Zahlen der Datei.

    Reines Python, kein Blender. **Es wird nichts umgerechnet und nichts zurechtgerückt:**
    die Hüllbox steht in den Einheiten, die in der Datei stehen (``huellbox_roh``), weil
    eine OBJ nicht sagt, welche das sind.
    """
    try:
        with pfad.open("rb") as datei:
            roh = datei.read(OBJ_LESEFENSTER_BYTE + 1)
    except OSError as fehler:
        raise EinlassError(
            f"{pfad.name} lässt sich nicht lesen: {fehler}. Das ist kein Urteil über die "
            f"Datei, sondern über den Zugriff darauf.") from fehler
    abgeschnitten = len(roh) > OBJ_LESEFENSTER_BYTE
    # `utf-8-sig`: ein Byte-Reihenfolge-Zeichen am Anfang (Windows-Programme schreiben es
    # gern) wäre sonst Teil der ersten Zeile, und die Kommentarzeile mit dem Programmnamen
    # würde nicht als Kommentar erkannt (Gegenprobe A1208, Fall «BOM und CRLF»).
    text = roh[:OBJ_LESEFENSTER_BYTE].decode("utf-8-sig", errors="replace")

    erzeuger = None
    gruppen: list[str] = []
    n_v = n_f = 0
    lo = [float("inf")] * 3
    hi = [float("-inf")] * 3
    for zeile in text.splitlines():
        z = zeile.strip()
        if not z:
            continue
        if z.startswith("#"):
            if erzeuger is None and n_v == 0:
                erzeuger = _erzeuger(z)
            continue
        teile = z.split()
        marke = teile[0]
        if marke == "v" and len(teile) >= 4:
            try:
                xyz = [float(t) for t in teile[1:4]]
            except ValueError:
                continue
            # «nan» und «inf» lesen sich als Zahlen, sind aber keine Koordinaten: sie
            # würden die Hüllbox und den Satz zur Einheit mit «inf Einheiten» verderben
            # (Gegenprobe A1208, Fall «nan und inf»).
            if not all(math.isfinite(c) for c in xyz):
                continue
            n_v += 1
            for i in range(3):
                lo[i] = min(lo[i], xyz[i])
                hi[i] = max(hi[i], xyz[i])
        elif marke == "f" and len(teile) >= 4:
            n_f += 1
        elif marke in ("o", "g") and len(teile) >= 2:
            name = " ".join(teile[1:])
            if name not in gruppen and len(gruppen) < 200:
                gruppen.append(name)
    voll = n_v > 0 and not abgeschnitten
    return {
        "format": "Wavefront OBJ", "erzeuger": erzeuger, "gruppen": gruppen,
        "n_eckpunkte": n_v, "n_flaechen": n_f,
        "huellbox_roh": [list(lo), list(hi)] if voll else None,
        "teilweise_gelesen": abgeschnitten,
        "laengeneinheit": None, "up_axis": None,
    }


def _obj_hinweise(kopf: dict) -> list[str]:
    erzeuger = kopf["erzeuger"]
    hinweise = [
        "Eine OBJ trägt weder Einheit noch Hochachse. Hier gelten die Zahlen als Meter; "
        "stehen Millimeter oder Zoll darin, wird nichts umgerechnet — beim Export die "
        "Einheit Meter wählen."]
    box = kopf["huellbox_roh"]
    if box is not None:
        kante = max(h - l for l, h in zip(*box))
        # Dieselben Schranken wie der Torwächter, damit nicht zwei Stellen zwei Meinungen
        # über «plausibel» haben.
        from aiimaging import torwaechter as tw
        if kante > tw.MAX_GEBAEUDE_M:
            hinweise.append(
                f"Die grösste Kante misst {kante:.6g} Einheiten — als Meter ein Bauwerk "
                f"von über einem Kilometer. Vermutlich stehen Millimeter in der Datei "
                f"(Rhino-Dokumente stehen oft in Millimetern): beim Export Meter wählen.")
        elif kante < tw.MIN_GEBAEUDE_M:
            hinweise.append(
                f"Die grösste Kante misst {kante:.6g} Einheiten — als Meter kleiner als "
                f"ein Meter. Vermutlich stehen Zahlen in einer grösseren Einheit in der "
                f"Datei: beim Export Meter wählen.")
    elif kopf["teilweise_gelesen"]:
        hinweise.append("Die Datei ist gross; gesehen wurde nur ihr Anfang, darum gibt es "
                        "hier keine Hüllbox.")
    hinweise.append(_achsen_hinweis(erzeuger))
    return hinweise


#: Formate, die dieses Projekt **nicht** verarbeitet — aber beim Namen nennen kann.
#:
#: **Warum das mehr ist als Höflichkeit:** Eine ``.skp`` lief bis zum 19.09.2026 als
#: kaputte IFC ins Leere und endete in einem ``KeyError`` aus einer fremden Bibliothek.
#: Wer «SketchUp kann ich nicht» liest, weiss in einer Sekunde, woran er ist; wer einen
#: Stacktrace liest, hört auf.
#:
#: **HERKUNFT DER KENNUNGEN: GESETZT aus veröffentlichten Formatbeschreibungen, NICHT an
#: echten Dateien dieses Projekts gemessen.** Das ist eine schwächere Grundlage als der
#: Rest dieses Moduls, und sie steht hier ausdrücklich dabei.
#:
#: Die Bauart begrenzt den Schaden einer falschen Kennung: Getroffen wird nur bei
#: **exakter** Übereinstimmung am gemeldeten Versatz, und das Urteil lautet dann
#: ``brauchbar: False`` mit dem Satz «sieht aus wie …». Eine falsche Kennung führt also zu
#: einer Ablehnung, die es ohnehin gegeben hätte — nur mit einem falschen Namen darin. Sie
#: kann **kein** brauchbares Modell abweisen, denn unsere drei Formate werden vorher
#: erkannt.
FREMDE_FORMATE: tuple[tuple[bytes, int, str, str], ...] = (
    (b"3D Geometry File Format", 0, "Rhino (.3dm)",
     "Rhino kann glTF ausgeben: Datei → Exportieren als → glTF."),
    (b"AC10", 0, "AutoCAD-Zeichnung (.dwg)",
     "Eine DWG ist eine Zeichnung, kein Gebäudemodell — sie trägt keine Bauteile, nur "
     "Linien. Aus Revit oder ArchiCAD gibt es einen IFC-Export."),
    (b"Kaydara FBX Binary", 0, "FBX",
     "Dieses Werkzeug wandelt FBX selbst um — dafür muss die Datei aber auf .fbx enden. "
     "Datei umbenennen, dann geht sie von allein durch."),
    (b"BLENDER", 0, "Blender-Datei (.blend)",
     "In Blender selbst: Datei → Exportieren → glTF 2.0 (.glb)."),
    (b"SketchUp Model", 0, "SketchUp (.skp)",
     EXPORTWEG_SKETCHUP),
    (b"PXR-USDC", 0, "USD (binär)",
     "Dieses Werkzeug wandelt USD selbst um — dafür muss die Datei auf .usd oder .usdc "
     "enden. Datei umbenennen, dann geht sie von allein durch."),
    (b"solid ", 0, "STL (Text)",
     "Mit der Endung .stl wandelt dieses Werkzeug die Datei selbst um. Es bleibt aber "
     "dabei: Eine STL trägt nur Dreiecke — keine Räume, keine Bauteile, keine "
     "Materialien. Für eine Architektur-Visualisierung ist IFC oder glTF der bessere Weg."),
    (b"<?xml", 0, "XML — vermutlich Collada (.dae) oder ein XML-Format",
     "Heisst die Datei .dae oder .x3d, wandelt dieses Werkzeug sie selbst um. Ohne diese "
     "Endung ist nicht zu erkennen, ob überhaupt Geometrie darin steht — jede XML-Datei "
     "fängt gleich an."),
    (b"\xff\xd8\xff", 0, "JPEG-Bild",
     "Das ist ein Bild und kein Modell. Stimmt der Dateiname?"),
    (b"\x89PNG", 0, "PNG-Bild",
     "Das ist ein Bild und kein Modell. Stimmt der Dateiname?"),
    (b"%PDF", 0, "PDF",
     "Ein PDF trägt keine Geometrie, mit der sich rechnen lässt."),
    (b"PK\x03\x04", 0, "ZIP-Archiv (oder ein Format, das darauf aufbaut)",
     "Falls das Modell darin liegt: erst auspacken."),
)


def _fremdes_format(anfang: bytes) -> tuple[str, str] | None:
    """Sieht der Dateianfang nach einem Format aus, das wir kennen, aber nicht können?

    ``None`` heisst **nicht** «unbekanntes Format» — es heisst «keine der bekannten
    fremden Kennungen passt». Eine unbekannte Datei bleibt unbekannt, und das ist ein
    eigener Befund.
    """
    for kennung, versatz, name, rat in FREMDE_FORMATE:
        if anfang[versatz:versatz + len(kennung)] == kennung:
            return name, rat
    return None


def _rhino_fassung(anfang: bytes) -> int | None:
    """Die Fassung einer echten ``.3dm`` (4, 50, 70, 80 …), sonst ``None`` (A1209).

    openNURBS schreibt 24 Zeichen Kennung, dann die Fassung rechtsbündig auf acht Zeichen, dann
    den Inhalt. Ein blosser Kopf ohne Inhalt ist keine Rhino-Datei.
    """
    if len(anfang) <= 64 or not anfang.startswith(b"3D Geometry File Format "):
        return None
    ziffern = anfang[24:32].lstrip(b" ")
    return int(ziffern) if ziffern.isdigit() and int(ziffern) > 0 else None


def _befund_rhino(pfad: Path, fassung: int, groesse, hinweise: list[str]) -> dict:
    """Der Befund zu einer echten ``.3dm``: Visbox öffnet sie selbst, wenn die Endung stimmt."""
    rhino = fassung // 10 if fassung >= 50 else fassung
    name = f"Rhino {rhino} (.3dm)"
    if pfad.suffix.lower() != ".3dm":
        return _befund(
            brauchbar=False, format=name, groesse_byte=groesse, endung_passt=False,
            grund=f"Das ist eine Datei aus {name}, sie heisst aber anders.",
            naechster_schritt="Die Datei umbenennen, damit sie auf .3dm endet; dann öffnet sie hier "
                              "direkt. Oder in Rhino als glTF (.glb) ausgeben.",
            hinweise=hinweise)
    return _befund(
        brauchbar=True, format=name, groesse_byte=groesse, endung_passt=True,
        grund=f"Das ist eine Datei aus {name}. Damit lässt sich rechnen; Einheit, Ebenen und Blöcke "
              "liest der Import.",
        naechster_schritt=None, hochachse="Z", hochachse_steht_fest=True, hinweise=hinweise)


def _lies_anfang(pfad: Path) -> bytes:
    """Der Dateianfang — oder ein :class:`EinlassError`, wenn nicht einmal das geht."""
    try:
        with pfad.open("rb") as datei:
            return datei.read(KOPF_LESEFENSTER_BYTE)
    except OSError as fehler:
        raise EinlassError(
            f"{pfad.name} lässt sich nicht lesen: {fehler}. Das ist kein Urteil über die "
            f"Datei, sondern über den Zugriff darauf — Rechte, Laufwerk, Netzpfad."
        ) from fehler


# ── Ist die Datei ganz angekommen? (A1342) ───────────────────────────────────────────
#
# Der Kopf einer Datei sieht auch dann gut aus, wenn die zweite Hälfte fehlt: Aus einer beim
# Kopieren abgebrochenen IFC wurden 3 statt 8 Bauteile, mit dem Satz «Damit lässt sich
# rechnen» (Suche vom 22.12.2026). Geprüft wird nur, was das Format selbst über sein Ende sagt,
# und abgewiesen nur, was danach sicher fehlt: Eine ganze Datei wegzuschicken wäre schlimmer.
#
#   IFC    die Schlusszeile END-ISO-10303-21 (ISO 10303-21)
#   glb    die Gesamtlänge im Kopf
#   glTF   ``byteLength`` jeder Nebendatei; der Text selbst ist abgeschnitten kein JSON mehr
#   FBX    jeder oberste Knoten nennt sein Ende (binäre Fassung)
#   OBJ    trägt weder Länge noch Ende: das steht als Hinweis da (:data:`OBJ_OHNE_ENDE`)

#: Wie weit vor dem letzten Zeichen die Schlusszeile gesucht wird, in zwei Schritten. Danach
#: dürfen nach der Norm noch Kommentare und Signaturen stehen. GESETZT; an rund 60 echten
#: Exporten stand sie immer in den letzten 20 Byte.
IFC_ENDE_FENSTER_BYTE = (64 * 1024, 4 * 1024 * 1024)

#: Bis zu dieser Grösse wird der Text einer .gltf auf Nebendateien angesehen. GESETZT.
GLTF_TEXT_HOECHSTENS_BYTE = 32 * 1024 * 1024

OBJ_OHNE_ENDE = (
    "Eine OBJ trägt weder Länge noch Schlusszeile: Ob sie vollständig übertragen ist, lässt "
    "sich hier nicht feststellen. Fehlen im Bild Teile, die Dateigrösse mit dem Original "
    "vergleichen.")

UNVOLLSTAENDIG_SCHRITT = (
    "Die Datei ist vermutlich unvollständig übertragen oder beim Export abgebrochen: noch "
    "einmal kopieren oder herunterladen, sonst noch einmal ausgeben lassen.")


def _ist_abgeschnitten(pfad: Path, art: str) -> str | None:
    """Was der Datei am Ende fehlt, als Satz; ``None``, wenn nichts **sicher** fehlt."""
    try:
        with pfad.open("rb") as datei:
            groesse = datei.seek(0, 2)
            if art == "IFC":
                return _ifc_ohne_schlusszeile(datei, groesse, pfad.name)
            if art == "FBX":
                return _fbx_zu_kurz(datei, groesse, pfad.name)
            datei.seek(0)
            kopf = datei.read(12)
            if kopf[:4] == b"glTF":
                # Nur Fassung 2: die alte Fassung 1 bekommt beim Kopf ihren eigenen Satz.
                fassung, soll = struct.unpack("<II", kopf[4:]) if len(kopf) == 12 else (0, 0)
                if fassung == 2 and soll > groesse:
                    return (f"{pfad.name} fängt an wie eine glb, ist aber zu kurz: Im Kopf "
                            f"stehen {soll} Byte, da sind {groesse}.")
                return None
            if groesse > GLTF_TEXT_HOECHSTENS_BYTE:
                return None
            datei.seek(0)
            text = datei.read()
    except OSError as fehler:
        raise EinlassError(
            f"{pfad.name} lässt sich nicht lesen: {fehler}. Das ist kein Urteil über die "
            f"Datei, sondern über den Zugriff darauf.") from fehler
    return _gltf_nebendatei_zu_kurz(text, pfad)


def _ifc_ohne_schlusszeile(datei, groesse: int, name: str) -> str | None:
    # Leerraum und Nullen am Schluss zählen nicht: Manche Kopierprogramme reservieren den
    # Platz zuerst und füllen ihn dann; bricht das ab, steht dort eine lange Reihe Nullen.
    leer, block = b" \t\r\n\v\f\0\x1a", 1024 * 1024
    nullen, ende = bytes(block), groesse
    while ende > 0:
        anfang = max(0, ende - block)
        datei.seek(anfang)
        stueck = datei.read(ende - anfang)
        if stueck != nullen and stueck.strip(leer):
            break
        ende = anfang
    for fenster in IFC_ENDE_FENSTER_BYTE:
        datei.seek(max(0, ende - fenster))
        if b"END-ISO-10303-21" in datei.read(min(ende, fenster)).upper():
            return None
    return f"{name} fängt an wie eine IFC, aber die Schlusszeile «END-ISO-10303-21;» fehlt."


def _fbx_zu_kurz(datei, groesse: int, name: str) -> str | None:
    """Von Knoten zu Knoten springen; gelesen werden nur deren Köpfe (meist rund zehn)."""
    datei.seek(0)
    kopf = datei.read(27)
    fassung = struct.unpack("<I", kopf[23:27])[0] if len(kopf) == 27 else 0
    if kopf[21:23] != b"\x1a\0" or not 6000 <= fassung < 9000:
        return None                       # kein Aufbau, den wir kennen: kein Urteil
    form = "<Q" if fassung >= 7500 else "<I"
    breite = struct.calcsize(form)
    kopflaenge, stelle = 3 * breite + 1, 27
    for _ in range(10_000):
        if stelle == groesse:
            return None                   # an einer Knotengrenze zu Ende: nicht entscheidbar
        datei.seek(stelle)
        stueck = datei.read(kopflaenge)
        ende = struct.unpack(form, stueck[:breite])[0] if len(stueck) == kopflaenge else groesse + 1
        if ende > groesse:
            return (f"{name} fängt an wie eine FBX, hört aber mitten in einem Abschnitt auf "
                    f"(da sind {groesse} Byte).")
        if ende <= stelle:
            return None                   # der leere Knoten am Schluss, oder kein Aufbau
        stelle = ende
    return None


def _gltf_nebendatei_zu_kurz(text: bytes, pfad: Path) -> str | None:
    try:
        puffer = json.loads(text.decode("utf-8")).get("buffers")
    except (ValueError, AttributeError, RecursionError):
        return None                       # das Urteil darüber fällt beim Lesen des Kopfs
    for eintrag in puffer if isinstance(puffer, list) else ():
        if not isinstance(eintrag, dict):
            continue
        uri, soll = eintrag.get("uri"), eintrag.get("byteLength")
        if not isinstance(uri, str) or type(soll) is not int or ":" in uri:
            continue
        nebendatei = pfad.parent / unquote(uri)
        try:
            ist = nebendatei.stat().st_size if nebendatei.is_file() else None
        except (OSError, ValueError):
            continue
        if ist is not None and ist < soll:
            return (f"Zu {pfad.name} gehört {nebendatei.name}, und die ist zu kurz: "
                    f"angegeben sind {soll} Byte, da sind {ist}.")
    return None


# ======================================================================================
# EIN MODELL LIEST NUR SICH (A1492)
# ======================================================================================
#
# Ein Modell darf Dateien aus seinem eigenen Ordner nennen und sonst keine. Sonst zieht eine
# fremde Datei Bilder von diesem Rechner ins Ergebnis: Blender liest jeden Verweis, den es
# findet. DIE REGEL STEHT NUR HIER; Einlass, Umwandler, Annahme und Abholer rufen sie. Was
# Blender erst beim Lesen auflöst (Bilder in FBX, DAE, OBJ, USD), prüft der Runner nach
# demselben Mass (``runners/blender_import_runner._liegt_draussen``).

#: Was zu tun ist, wenn ein Modell auf Dateien ausserhalb verweist.
NEU_MIT_BILDERN = ("Im Ausgangsprogramm alles in eine einzige Datei ausgeben, mit eingebetteten "
                   "Bildern, am besten als glTF 2.0 binär (.glb).")

#: ``http:``, ``file:``, ``C:`` …
_SCHEMA = re.compile(r"\s*[A-Za-z][A-Za-z0-9+.\-]*:")
#: Eine Netzadresse ohne «..». Niemand holt sie; der Sichtgang lässt sie stehen, der Umwandler nicht.
_NETZ = re.compile(r"https?://(?!.*\.\.)", re.DOTALL)


def _formen(verweis: str) -> set[str]:
    """Was ein Leser aus ``verweis`` machen kann: wie er dasteht, prozentkodiert (auch mehrfach), ohne
    Leerraum am Rand und mit umgekehrten Schrägstrichen.

    Raises:
        ValueError: Nach fünfmal ist noch etwas kodiert. So schreibt kein Programm.
    """
    formen, neu = set(), verweis
    while neu not in formen:
        if len(formen) > 5:
            raise ValueError("mehrfach kodiert")
        formen.add(neu)
        neu = unquote(neu)
    formen |= {f.strip() for f in formen}
    return formen | {f.replace("\\", "/") for f in formen}


def _als_text_draussen(ziel, wurzeln) -> bool:
    kurz = Path(os.path.normpath(ziel))
    return not any(kurz.is_relative_to(os.path.normpath(w)) for w in wurzeln)


def liegt_draussen(verweis: str, ordner, *, von=None) -> bool:
    """Führt ``verweis`` aus ``ordner`` hinaus? Geprüft wird das wirkliche Ziel.

    Jede Schreibweise aus :func:`_formen` zählt. Und jedes ``x/..`` zählt zweimal, dem Verweis ``x``
    gefolgt und nur als Text gekürzt. Eine Adresse mit Schema führt immer hinaus.
    ``von`` ist der Ordner der Datei, die den Verweis nennt, wenn es nicht ``ordner`` ist.

    ZUERST DER TEXT, DANN DIE PLATTE (A1524): Was schon als Text hinausführt, wird nicht angefasst.
    Sonst meldete sich Windows bei einer Netzfreigabe an, nur um sie abzulehnen.
    """
    wurzel, von = Path(ordner).resolve(), Path(von or ordner).absolute()
    try:
        formen = _formen(verweis)
        if any(_SCHEMA.match(form) or _als_text_draussen(von / form, (wurzel, Path(ordner).absolute()))
               for form in formen):
            return True
        return any(not Path(z).resolve().is_relative_to(wurzel)
                   for form in formen for z in (von / form, os.path.normpath(von / form)))
    except (OSError, ValueError, RuntimeError):             # Verweis im Kreis, Nullzeichen
        return True


def _gltf_verweise(quelle) -> list[str]:
    """Alle ``uri`` einer glTF, die nicht eingebettet sind, auch aus Erweiterungen. Unlesbar: keine.

    Raises:
        RecursionError: Zu tief verschachtelt, um es hier zu lesen. Ein anderer Leser könnte es.
    """
    try:
        if isinstance(quelle, bytes):
            roh = quelle[20:20 + int.from_bytes(quelle[12:16], "little")] \
                if quelle[:4] == b"glTF" else quelle
        else:
            with Path(quelle).open("rb") as datei:
                kopf = datei.read(20)
                roh = datei.read(int.from_bytes(kopf[12:16], "little")) \
                    if kopf[:4] == b"glTF" else kopf + datei.read()
        stapel = [json.loads(roh.decode("utf-8"))]
    except (OSError, ValueError):
        return []
    gefunden = []
    while stapel:
        teil = stapel.pop()
        if isinstance(teil, list):
            stapel.extend(teil)
        elif isinstance(teil, dict):
            for name, wert in teil.items():
                if name == "uri" and isinstance(wert, str):
                    # Nur so ist es für Blender eingebettet; alles andere öffnet es als Pfad.
                    if not (wert.startswith("data:") and ";base64," in wert):
                        gefunden.append(wert)
                elif name != "extras":                      # freie Notizen, die niemand öffnet
                    stapel.append(wert)
    return gefunden


def _xml_verweise(pfad: Path, endung: str) -> list[str]:
    """Die Dateien, aus denen Collada und X3D (``endung``) Geometrie nachladen, nicht die Bilder."""
    return _lies_xml(pfad, endung)[0]


def _lies_xml(pfad: Path, endung: str) -> tuple[list[str], list]:
    stand = os.stat(pfad)
    return _lies_xml_einmal(str(pfad), endung, stand.st_ino, stand.st_size, stand.st_mtime_ns, stand.st_ctime_ns)


@lru_cache(maxsize=128)
def _lies_xml_einmal(pfad: str, endung: str, *_stand) -> tuple[list[str], list]:
    """``(Verweise, Bilder)`` in einem Gang und einmal je Stand der Datei: 500 MB sind sonst drei Mal zu lesen."""
    gefunden: list[str] = []
    bilder: list[tuple[str | None, list[tuple[int, int]]]] = []
    stuecke: list[list] = []                                # [Text, von, bis], getrennt durch jede Marke
    neu = True
    notiz = bild = nennt = 0                                # wie tief in <extra>, <image>, dem Verweis eines Bildes
    leser = expat.ParserCreate()

    def anfang(name, merkmale):
        nonlocal notiz, bild, nennt
        art = name.rpartition(":")[2]
        notiz += name == "extra"
        bild += art == "image"
        if nennt or bild and art in ("init_from", "ref"):
            nennt += 1
            schluss()
            leser.CharacterDataHandler = zeichen            # sonst keiner: die Zahlen des Netzes sind das Meiste
        for merkmal, wert in merkmale.items():
            if merkmal in ("url", "target", "source") and endung == ".dae":
                # Das Ziel eines Kanals ist ein Name («Bau:Tor/translate.X»), und in den Notizen
                # stehen Links des Herstellers. Beides öffnet Blender nie (gemessen, 4.1 und 4.2).
                if not (notiz or art == "channel" and merkmal == "target"):
                    gefunden.append(wert.partition("#")[0])
            elif merkmal == "url" and art in ("Inline", "ExternProtoDeclare"):
                gefunden.extend(w.partition("#")[0] for w in re.findall(r'[^"\s,]+', wert))

    def schluss():
        nonlocal neu
        if nennt and stuecke and not neu:
            stuecke[-1][2] = leser.CurrentByteIndex
        neu = True

    def zeichen(daten):
        nonlocal neu
        if neu:
            stuecke.append([[], leser.CurrentByteIndex, 0])
            neu = False
        stuecke[-1][0].append(daten)

    def ende(name):
        nonlocal notiz, bild, nennt
        notiz -= name == "extra"
        bild -= name.rpartition(":")[2] == "image"
        if nennt:
            schluss()
            nennt -= 1
            if not nennt:
                # Mehrere Stücke in einem Verweis setzt jeder Leser anders zusammen: ``None``.
                echte = [(w, v, b) for w, v, b in (("".join(t).strip(), v, b) for t, v, b in stuecke) if w]
                if echte:
                    bilder.append((echte[0][0] if len(echte) == 1 else None, [(v, b) for _, v, b in echte]))
                stuecke.clear()
                leser.CharacterDataHandler = None

    leser.StartElementHandler, leser.EndElementHandler = anfang, ende
    leser.StartCdataSectionHandler = leser.EndCdataSectionHandler = schluss
    with _ausgepackt(Path(pfad)) as datei:
        leser.ParseFile(datei)
    return [w.strip() for w in gefunden if w.strip()], bilder


def _xml_draussen(pfad: Path, ordner) -> set[str]:
    """Was ein Collada oder X3D von ausserhalb holt, auch über Dateien im eigenen Ordner.

    Raises:
        ValueError: Ein Collada nennt ein Teil, das hier niemand findet (Blender bricht dort ab oder
            findet es doch), oder es sind über hundert Teile.
    """
    draussen, gelesen, offen = set(), set(), [Path(pfad)]
    while offen:
        teil = Path(os.path.normpath(offen.pop().absolute()))
        if teil in gelesen:                     # der Weg zählt: Von woanders führt «..» woanders hin
            continue
        gelesen.add(teil)
        if len(gelesen) > 100:
            raise ValueError("zu viele Teile")
        for verweis in _xml_verweise(teil, Path(pfad).suffix.lower()):
            if liegt_draussen(verweis, ordner, von=teil.parent):
                draussen.add(verweis)
            else:
                nah = _im_ordner(verweis, teil.parent)
                if not nah and Path(pfad).suffix.lower() == ".dae" or _fehlt_und_klettert(verweis, teil.parent):
                    raise ValueError("ein Teil fehlt")
                offen += nah
    return draussen


def satz_fremde_verweise(quelle, *, name: str | None = None, ordner=None,
                         streng: bool = True) -> str | None:
    """Ein Satz, wenn das Modell Dateien ausserhalb seines Ordners nennt, sonst ``None``.

    Args:
        quelle: Der Pfad der Datei oder, bei einer glTF, ihre Bytes.
        name: Wie die Datei im Satz heisst.
        ordner: Wo das Modell liegen wird, wenn nicht dort, wo es jetzt liegt.
        streng: Auch ein Collada oder X3D ablehnen, das sich nicht lesen lässt. Der Einlass urteilt
            hier milder (er sagt nur, was er erkennt), der Umwandler nicht.
    """
    unlesbar = "{} ist beschädigt oder unvollständig, und worauf sie verweist, lässt sich nicht prüfen."
    if isinstance(quelle, bytes):
        name = name or "Die Modelldatei"
        try:
            verweise = _gltf_verweise(quelle)
        except RecursionError:
            return unlesbar.format(name)
    else:
        quelle = Path(quelle)
        name, ordner = name or f"Die Datei {quelle.name}", ordner or quelle.parent
        try:
            if quelle.suffix.lower() in (".dae", ".x3d"):
                verweise = _xml_draussen(quelle, ordner)
            else:
                with quelle.open("rb") as datei:
                    kopf = datei.read(4)
                verweise = _gltf_verweise(quelle) if (
                    kopf == b"glTF" or quelle.suffix.lower() in (".glb", ".gltf")) else []
        except RecursionError:
            return unlesbar.format(name)
        except (expat.ExpatError, LookupError, ValueError, EOFError, zlib.error,
                gzip.BadGzipFile):                              # auch eine unbekannte Kodierung
            return unlesbar.format(name) if streng else None
        except OSError:
            return None                                     # das meldet, wer sie öffnen muss
    # Was `_xml_draussen` meldet, ist schon gemessen, am Ort der Datei, die es nennt.
    draussen = verweise if isinstance(verweise, set) else {
        v for v in verweise if liegt_draussen(v, ordner) and (streng or not _NETZ.match(unquote(v)))}
    if not draussen:
        return None
    zahl = "eine Datei" if len(draussen) == 1 else f"{len(draussen)} Dateien"
    return (f"{name} verweist auf {zahl} ausserhalb ihres Ordners. Visbox liest nur, was in der "
            f"Datei selbst oder neben ihr liegt.")


_MTLLIB = re.compile(rb"mtllib((?:\\[ \t\r]{0,64}\n|[^\n]){0,8192})")
_LEER = bytes(b for b in range(33) if b != 10)


def _am_zeilenanfang(roh, stelle: int) -> bool:
    """Steht vor ``stelle`` in ihrer Zeile nichts als Leerraum?"""
    while stelle > 0:
        davor = roh[max(0, stelle - 65536):stelle]
        rest = davor.rstrip(_LEER)
        if rest:
            return rest.endswith(b"\n")
        stelle -= len(davor)
    return True


def _obj_materialdateien(pfad: Path) -> list[str] | None:
    """Was eine OBJ als Materialdatei nennt (``mtllib``), in jeder Lesart. ``None``: kein echter Name."""
    namen = {pfad.stem + ".mtl": None}                      # die sucht Blender von selbst
    if not pfad.stat().st_size:                             # leer lässt sich nicht einblenden
        return list(namen)
    with pfad.open("rb") as datei, mmap.mmap(datei.fileno(), 0, access=mmap.ACCESS_READ) as roh:
        stelle = roh.find(b"mtllib")                        # ``find``: 500 MB in Bruchteilen einer Sekunde
        while stelle >= 0:
            # Nur am Anfang einer Zeile, wie Blender: «# mtllib …» ist eine Bemerkung.
            if not _am_zeilenanfang(roh, stelle):
                ende = roh.find(b"\n", stelle)              # in dieser Zeile kommt keiner mehr
                stelle = roh.find(b"mtllib", ende) if ende >= 0 else -1
                continue
            treffer = _MTLLIB.match(roh, stelle)
            stelle = roh.find(b"mtllib", treffer.end())
            if len(treffer[1]) >= 8192 or len(namen) > 10_000:       # so lang ist keine echte, so viele auch nicht
                return None
            zeile = re.sub(rb"\\[ \t\r]{0,64}\n", b" ", treffer[1]).decode(
                "utf-8", "surrogateescape").strip()
            namen |= dict.fromkeys([zeile.strip('"'), *(teil.strip('"') for teil in zeile.split())])
    return [n for n in namen if n]


def obj_material_draussen(pfad) -> bool:
    """Nennt eine OBJ eine Materialdatei (``mtllib``) ausserhalb ihres Ordners?"""
    namen = _obj_materialdateien(Path(pfad))
    return namen is None or any(liegt_draussen(n, Path(pfad).parent) for n in namen)


# WAS HINAUSFÜHRT, SIEHT BLENDER GAR NICHT (A1524). OBJ und Collada nennen ihre Bilder als Text.
# Führt einer hinaus, bekommt Blender eine Kopie ohne ihn, in einem eigenen Ordner mit denselben
# Nebendateien. Ein Modell ohne solche Verweise liest es wie bisher an seinem Ort.

# Leerraum ist für Blender jedes Zeichen bis 0x20, auch ein Steuerzeichen.
_BILDZEILE = re.compile(rb"[\x00-\x20]*(?:map_\w+|bump|norm|disp|decal|refl)[\x00-\x20]+(.*)",
                        re.IGNORECASE | re.DOTALL)
_BILDWAHL = re.compile(r"-[A-Za-z]\w*(?:[\x00-\x20]+(?:[-+.\d][-+.\de]*|on|off|sphere|cube_\w+|[rgbmlz]))*[\x00-\x20]+",
                       re.IGNORECASE)
_BILDWAHLEN = re.compile(f"(?:{_BILDWAHL.pattern})*", re.IGNORECASE)
_WORT = re.compile(r"[^\x00-\x20]+")
#: Eine Zeile samt denen, die ein «\\» am Ende anhängt.
_WEITER = re.compile(rb"\\[\x00-\x09\x0b-\x20]*\n")
_GRUPPE = re.compile(rb"((?:\\[\x00-\x09\x0b-\x20]*\n|[^\n])*)(?:\n|\Z)")
_RAND = "".join(map(chr, range(33)))
#: So viele verschiedene Lesarten prüft ein Modell; danach bleiben die Farben weg, statt dass es Minuten dauert.
LESARTEN_HOECHSTENS = 60_000


class _ZuViel(Exception):
    """Mehr Lesarten als :data:`LESARTEN_HOECHSTENS`."""


def satz_bilder(weg: int, fehlen: int) -> list[str]:
    """Was von den Bildern nicht mitkommt. Ob es ein Bild ausserhalb gibt, sagt der Satz nie."""
    saetze = []
    if weg:
        saetze.append(
            f"ACHTUNG: {'Ein Bild kommt' if weg == 1 else f'{weg} Bilder kommen'} nicht mit, "
            f"{'es liegt' if weg == 1 else 'sie liegen'} ausserhalb des Ordners der Datei. Mit "
            f"eingebetteten Bildern neu ausgeben, am besten als .glb.")
    if fehlen:
        saetze.append(
            f"ACHTUNG: {'Ein Bild fehlt' if fehlen == 1 else f'{fehlen} Bilder fehlen'} neben der "
            f"Datei. {'Es' if fehlen == 1 else 'Sie'} mitgeben oder mit eingebetteten Bildern neu "
            f"ausgeben, am besten als .glb.")
    return saetze


def satz_fehlende_namen(namen) -> list[str]:
    """Welche Bilder fehlen (A1562), nur mit ihrem Namen, nie mit einem Pfad. Ein eigener Satz hinter
    :func:`satz_bilder`. Von einem Bild ausserhalb steht hier nichts."""
    klar, text = _namen(namen)
    return [f"{'Fehlendes Bild' if len(klar) == 1 else 'Fehlende Bilder'}: {text}."] if klar else []


def _namen(namen) -> tuple[list[str], str]:
    """Namen für einen Satz: lesbar, gekürzt, höchstens drei. ``(alle, «a», «b» und 2 weitere)``."""
    klar = [re.sub(r"\s+", " ", "".join(z if z.isprintable() else " " for z in _letzter_teil(n))).strip()
            for n in namen]
    klar = sorted({k if len(k) <= 60 else k[:59] + "…" for k in klar if k})
    teile = [f"«{k}»" for k in klar[:3]] + ([f"{len(klar) - 3} weitere"] if len(klar) > 3 else [])
    return klar, " und ".join([", ".join(teile[:-1]), teile[-1]] if len(teile) > 1 else teile)


def satz_gleiche_bilder(namen) -> list[str]:
    """Mehrere Verweise aus verschiedenen fremden Ordnern bekamen dasselbe Bild daneben (A1562)."""
    klar, text = _namen(namen)
    return [f"ACHTUNG: {text} {'steht' if len(klar) == 1 else 'stehen'} in der Datei mit verschiedenen Ordnern, "
            f"daneben liegt je nur ein Bild dieses Namens. Es gilt für alle diese Oberflächen; bitte "
            f"prüfen."] if klar else []


def satz_zuviel(zuviel) -> list[str]:
    """Die Suche nach Bildern neben der Datei hörte an ihrer Obergrenze auf (A1562)."""
    return ["ACHTUNG: Die Datei nennt zu viele verschiedene Bilder. Visbox hat nicht für alle neben der Datei "
            "gesucht."] if zuviel else []


def _im_ordner(verweis: str, von: Path) -> list[Path]:
    """Die Dateien, die ein Leser unter ``verweis`` finden kann. Nur für Verweise, die drinnen bleiben."""
    try:
        return [z for w in sorted(_formen(verweis)) for z in
                dict.fromkeys((von / w, Path(os.path.normpath(von / w)))) if z.is_file()]
    except (OSError, ValueError):
        return []


def _daneben(datei: Path, ordner: Path, buehne: Path) -> Path | None:
    """Wo ``datei`` in der Kopie des Ordners steht. ``None``: nur über einen Verweis erreichbar."""
    kurz = Path(os.path.normpath(datei.absolute()))
    ordner = Path(os.path.normpath(ordner.absolute()))
    return buehne / kurz.relative_to(ordner) if kurz.is_relative_to(ordner) else None


def _lege_daneben(datei: Path, ordner: Path, buehne: Path) -> None:
    ziel = _daneben(datei, ordner, buehne)
    if ziel is None or ziel.exists():
        return
    ziel.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.link(datei.resolve(), ziel)                      # dieselbe Datei, ohne sie zu kopieren
    except OSError:
        shutil.copyfile(datei, ziel)


def _klettert(verweis: str) -> bool:
    """Führt ``verweis`` über seinen Ausgangsort hinauf? Fehlt die Datei dort, wo er steht, probiert Blender
    denselben Text ab seinem Arbeitsordner, und von dort führt «..» irgendwohin."""
    return any(Path(os.path.normpath(v)).parts[:1] == ("..",) for v in (verweis, verweis.replace("\\", "/")))


def _letzter_teil(verweis: str) -> str:
    return re.split(r"[/\\]", verweis)[-1].strip(_RAND + '"')


#: Woran der Inhalt ein Bild verrät: alles, was Blender als Bild liest. TGA hat keine feste Kennung.
_BILD_ANFANG = (b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff", b"BM", b"II*\0", b"MM\0*", b"II+\0", b"MM\0+", b"\x76\x2f\x31\x01",
                b"#?RADIANCE", b"#?RGBE", b"DDS ", b"8BPS", b"SDPX", b"XPDS", b"\x80\x2a\x5f\xd7", b"\xd7\x5f\x2a\x80",
                b"\x01\xda", b"GIF8", b"\0\0\0\x0cjP  ", b"\xff\x4f\xff\x51")


def _ist_bild(datei: Path) -> bool:
    """Ist ``datei`` dem Inhalt nach ein Bild (A1562)? Der Name allein kann einen Teil der Szene tarnen."""
    try:
        with datei.open("rb") as offen:
            a = offen.read(32)
    except OSError:
        return False
    return (a.startswith(_BILD_ANFANG) or a[:4] == b"RIFF" and a[8:12] == b"WEBP" or a[4:12] in (b"ftypavif", b"ftypavis")
            or len(a) > 18 and a[1] in (0, 1) and a[2] in (1, 2, 3, 9, 10, 11) and a[16] in (8, 15, 16, 24, 32)
            and any(a[12:14]) and any(a[14:16]))


#: Für so viele verschiedene Bilder sucht Visbox in einem Collada eines daneben (A1562).
BILDER_HOECHSTENS = 20_000


def _herkunft(verweis: str, von: Path) -> str:
    """Der Ordner, den ``verweis`` nennt, damit zwei gleiche Namen von verschiedenen Orten auffallen."""
    klar = re.sub(r"^file:/*", "", unquote(verweis).strip().replace("\\", "/"), flags=re.IGNORECASE).rpartition("/")[0]
    fest = klar.startswith("/") or _SCHEMA.match(klar)
    return os.path.normpath(klar if fest else os.path.join(von, klar)).lstrip("/").casefold()


def _bild_daneben(verweis: str, von: Path, ordner: Path) -> Path | None:
    """Das gleichnamige Bild neben der Datei, die ``verweis`` nennt, oder neben dem Modell (A1562).

    Vom Verweis zählt nur der letzte Teil, sein Pfad wird nicht angefasst. Eine Verknüpfung gilt nicht, und
    das wird geprüft, bevor ihr jemand folgt.
    """
    try:
        namen = dict.fromkeys(_letzter_teil(v) for v in (verweis, *sorted(_formen(verweis))))
        for kandidat in (ort / name for ort in dict.fromkeys((von, ordner)) for name in namen
                         if name not in ("", ".", "..") and not _SCHEMA.match(name)):
            if not kandidat.is_symlink() and kandidat.is_file() and not liegt_draussen(
                    kandidat.name, ordner, von=kandidat.parent) and _ist_bild(kandidat):
                return kandidat
    except (OSError, ValueError):
        pass
    return None


def _lesarten(text: str) -> dict[str, bool]:
    """Alles, was ein Leser im Rest einer Bildzeile für den Namen halten kann. ``True``: So liest Blender.

    Wo der Name nach den Angaben beginnt, liest jedes Programm anders. Findet Blender nichts, versucht
    es den Namen ohne Anführungszeichen und zuletzt nur seinen letzten Teil.
    """
    worte = list(_WORT.finditer(text))
    ganz = [text[w.start():] for w in worte]
    lesarten = dict.fromkeys([v for g in ganz for v in (g.strip('"'), g, g.replace('"', ""))], True)
    for g in [w[0].strip('"') for w in worte] + [_letzter_teil(g) for g in ganz if "/" in g or "\\" in g]:
        lesarten.setdefault(g, False)
    lesarten.pop("", None)
    return lesarten


def _mtl_ohne_fremdes(mtl: Path, ordner: Path, urteile: dict) -> tuple[bytes, set, set, list[Path]]:
    """Der Text einer Materialdatei mit nur den Bildern, die im Ordner liegen, dazu: welche von ausserhalb
    kämen, welche fehlen, und welche sie braucht. ``urteile`` merkt sich jede Lesart: ``None`` oder die Dateien."""
    def urteil(lesart: str):
        if (lesart, mtl.parent) not in urteile:
            if len(urteile) >= LESARTEN_HOECHSTENS:
                raise _ZuViel
            urteile[lesart, mtl.parent] = None if liegt_draussen(lesart, ordner, von=mtl.parent) else (
                _im_ordner(lesart, mtl.parent))
        return urteile[lesart, mtl.parent]

    def liegen(text: str) -> list[Path] | None:
        """Die Bilder zu dieser Angabe. ``[]``: Es fehlt, ``None``: Es läge ausserhalb."""
        if len(_WORT.findall(text)) > 64:
            return None
        befunde = [(w, so, urteil(w)) for w, so in _lesarten(text).items()]
        # Mit Leerzeichen statt Unterstrichen fragt Blender nur nach, ob es die Datei gibt.
        if any(b is None or not b and "_" in w and urteil(w.replace("_", " ")) is None for w, _, b in befunde):
            return None
        return [] if any(so and not b and _klettert(w) for w, so, b in befunde) else [z for *_, b in befunde for z in b]

    weg, fehlt, braucht = set(), set(), []

    def eine(zeile: bytes) -> bytes | None:
        """Die Zeile, wie Blender sie bekommt; ``None``: gar nicht."""
        treffer = _BILDZEILE.match(zeile)
        text = treffer[1].decode("utf-8", "surrogateescape").strip(_RAND) if treffer else ""
        if not text:
            return zeile
        da = liegen(text)
        if not da:
            # Ein Pfad von einem anderen Rechner, und das Bild liegt daneben: Dann gilt es, wie bei FBX.
            angaben = _BILDWAHLEN.match(text + " ")[0]
            name = _letzter_teil(text[len(angaben):])
            neu = liegen(angaben + name) if name and urteil(name) else None
            if not neu:
                (weg if da is None else fehlt).add(text[len(angaben):].strip('"') or text)
                return None
            da, zeile = neu, zeile[:treffer.start(1)] + (angaben + name).encode("utf-8", "surrogateescape")
        braucht.extend(da)
        return zeile

    zeilen, vorher = [], mtl.read_bytes()
    for gruppe in _GRUPPE.finditer(vorher):
        teile = _WEITER.split(gruppe[1])
        # Ein «\» am Zeilenende verbindet zwei Zeilen, für Blender in der MTL aber nicht. Beides gilt.
        verbunden = eine(b" ".join(teile))
        if len(teile) == 1 or verbunden == b" ".join(teile) and all(eine(teil) == teil for teil in teile):
            zeilen += [gruppe[1]] if verbunden == b" ".join(teile) else [verbunden]
        elif verbunden is not None and _BILDZEILE.match(verbunden):
            zeilen.append(verbunden)
        else:
            # Eine schlechte Bildzeile nimmt ihre Fortsetzung mit, aber kein neues Material.
            zeilen += [eine(teil) for davor, teil in zip([b"", *teile], teile)
                       if verbunden is not None or teil.split(None, 1)[:1] == [b"newmtl"]
                       or not _BILDZEILE.match(teil) and not _BILDZEILE.match(davor)]
    return b"\n".join(z for z in zeilen if z is not None), weg, fehlt, braucht


def _bereite_obj(pfad: Path, buehne: Path) -> dict:
    ordner, namen = pfad.parent, _obj_materialdateien(pfad)
    texte, weg, fehlt, braucht, urteile = {}, set(), set(), [], {}
    ohne = namen is None or any(liegt_draussen(n, ordner) for n in namen)
    try:
        for mtl in dict.fromkeys(z for n in ([] if ohne else namen) for z in _im_ordner(n, ordner)):
            texte[mtl], w, f, b = _mtl_ohne_fremdes(mtl, ordner, urteile)
            weg, fehlt, braucht = weg | w, fehlt | f, braucht + b
    except _ZuViel:
        ohne = True
    if ohne:
        # Die Farben bleiben weg (A1492), und Blender erfährt den Namen gar nicht erst.
        kopie = buehne / pfad.name
        shutil.copyfile(pfad, kopie)
        with kopie.open("r+b") as datei, mmap.mmap(datei.fileno(), 0) as roh:
            for treffer in re.finditer(rb"mtllib", roh):
                roh[treffer.start():treffer.end()] = b"#tllib"
        return {"datei": kopie, "ohne_material": True}
    ergebnis = {"datei": pfad, "weg": len(weg), "fehlen": len(fehlt)}
    if all(text == mtl.read_bytes() for mtl, text in texte.items()):
        return ergebnis
    for datei in dict.fromkeys([pfad, *braucht]):
        _lege_daneben(datei, ordner, buehne)
    for mtl, text in texte.items():
        ziel = _daneben(mtl, ordner, buehne)
        if ziel is not None:
            ziel.unlink(missing_ok=True)                    # nie durch die Verknüpfung schreiben
            ziel.parent.mkdir(parents=True, exist_ok=True)
            ziel.write_bytes(text)
    return {**ergebnis, "datei": buehne / pfad.name}


def _fehlt_und_klettert(verweis: str, von: Path) -> bool:
    """Für Collada und X3D: Fehlt die Datei unter dem Namen, den Blender daraus macht (``%20`` → Leerzeichen)?"""
    klar = unquote(verweis)
    return _klettert(klar) and not any((von / v).is_file() for v in (os.path.normpath(klar), klar.replace("\\", "/")))


def _collada_bilder(pfad: Path) -> list[tuple[str | None, list[tuple[int, int]]]]:
    """Die Bilder eines Collada: ``(Verweis, [(von, bis), …])`` in Byte der (ausgepackten) Datei."""
    return _lies_xml(pfad, ".dae")[1]


def _ausgepackt(pfad: Path):
    with pfad.open("rb") as datei:
        gepackt = datei.read(2) == b"\x1f\x8b"
    return gzip.open(pfad, "rb") if gepackt else pfad.open("rb")


def _als_verweis(bild: Path, teil: Path) -> bytes:
    """``bild``, wie das Collada ``teil`` es nennt: prozentkodiert, also reines ASCII, in der Kodierung der Datei."""
    with _ausgepackt(teil) as datei:
        anfang = datei.read(2)
    kodierung = {b"\xff\xfe": "utf-16-le", b"<\0": "utf-16-le", b"\xfe\xff": "utf-16-be",
                 b"\0<": "utf-16-be"}.get(anfang, "ascii")
    return quote(os.fsencode(Path(os.path.relpath(bild, teil.parent)).as_posix())).encode(kodierung)


def _bereite_collada(pfad: Path, buehne: Path) -> dict:
    ordner, teile, offen, braucht = pfad.parent, {}, [pfad], []
    weg, fehlt, ersetzt, gesucht, zuviel = set(), set(), {}, {}, False
    while offen:                                            # endlich: `_xml_draussen` hat gezählt
        teil = Path(os.path.normpath(offen.pop().absolute()))
        if teil in teile:
            continue
        teile[teil] = []
        for nummer, (verweis, stellen) in enumerate(_collada_bilder(teil)):
            draussen = verweis is None or liegt_draussen(verweis, ordner, von=teil.parent)
            if (not draussen and (da := _im_ordner(verweis, teil.parent))
                    and not _fehlt_und_klettert(verweis, teil.parent)):
                braucht += da
                continue
            # Ein Pfad von einem anderen Rechner, und das Bild liegt daneben: Dann gilt es, wie bei OBJ (A1562).
            neu, nah, frage = b"", None, (verweis, teil.parent)
            if verweis and (frage in gesucht or len(gesucht) < BILDER_HOECHSTENS):
                if frage not in gesucht:
                    gesucht[frage] = _bild_daneben(verweis, teil.parent, ordner)
                nah = gesucht[frage]
            elif verweis:
                zuviel = True
            if nah:
                braucht.append(nah)
                neu = _als_verweis(nah, teil)
                ersetzt.setdefault(nah, set()).add(_herkunft(verweis, teil.parent))
            elif draussen:
                weg.add(verweis or (teil, nummer))
            else:
                fehlt.add(verweis)                          # bliebe er stehen, suchte Blender im Arbeitsordner
            teile[teil] += [(*stelle, neu) for stelle in stellen]
        for verweis in _xml_verweise(teil, ".dae"):
            offen += _im_ordner(verweis, teil.parent)
    ergebnis = {"datei": pfad, "weg": len(weg), "fehlen": len(fehlt), "namen": [unquote(v) for v in fehlt],
                "gleich": [bild.name for bild, woher in ersetzt.items() if len(woher) > 1], "zuviel": zuviel}
    if not weg and not fehlt and not ersetzt:
        return ergebnis
    for datei in dict.fromkeys(braucht):
        _lege_daneben(datei, ordner, buehne)
    for teil, stellen in teile.items():
        ziel = _daneben(teil, ordner, buehne)
        if ziel is None:
            continue
        ziel.parent.mkdir(parents=True, exist_ok=True)
        with _ausgepackt(teil) as herkommen, ziel.open("wb") as kopie:
            stand = 0
            for von, bis, neu in stellen:
                _schreibe_bis(herkommen, kopie, von - stand)
                kopie.write(neu)
                herkommen.seek(bis)
                stand = bis
            shutil.copyfileobj(herkommen, kopie)
    return {**ergebnis, "datei": buehne / pfad.name}


def _schreibe_bis(quelle, ziel, zahl: int) -> None:
    while zahl > 0 and (stueck := quelle.read(min(zahl, 1 << 20))):
        ziel.write(stueck)
        zahl -= len(stueck)


def bereite_vor(pfad, buehne) -> dict:
    """Was Blender statt ``pfad`` liest, damit es keine Datei ausserhalb öffnet (A1524).

    Nur für OBJ und Collada; was USD, FBX und X3D nennen, prüft der Runner, bevor er liest.
    ``buehne`` ist ein leerer Ordner. Vorher muss :func:`satz_fremde_verweise` ``None`` gesagt haben.

    Returns:
        ``{datei, weg, fehlen, ohne_material}``, beim Collada dazu ``namen`` der fehlenden Bilder,
        ``gleich`` (ein Bild daneben für mehrere Orte) und ``zuviel`` (Suche an der Obergrenze).
    """
    pfad, buehne = Path(pfad), Path(buehne)
    bereite = {".obj": _bereite_obj, ".dae": _bereite_collada}.get(pfad.suffix.lower())
    return {"weg": 0, "fehlen": 0, "ohne_material": False, "datei": pfad,
            **(bereite(pfad, buehne) if bereite else {})}


def nebendateien(pfad) -> list[Path] | None:
    """Was über eine OBJ oder ein Collada mitentscheidet: ihre Materialdateien, seine Teile. ``None``: Eine
    genannte fehlt oder lässt sich nicht lesen. Nur für Verweise, die drinnen bleiben."""
    pfad = Path(pfad)
    if pfad.suffix.lower() == ".obj":
        # Eine Zeile hat mehrere Lesarten: Es genügt, dass eine davon da ist.
        namen = _obj_materialdateien(pfad)
        da = [z for n in namen or () for z in _im_ordner(n, pfad.parent)]
        if not da:
            with pfad.open("rb") as datei, mmap.mmap(datei.fileno(), 0, access=mmap.ACCESS_READ) as roh:
                return None if roh.find(b"mtllib") >= 0 else []
    else:
        da, offen = [], [pfad]
        while offen:
            teil = Path(os.path.normpath(offen.pop().absolute()))
            if teil not in da:
                da.append(teil)
                offen += [z for v in _xml_verweise(teil, ".dae") for z in _im_ordner(v, teil.parent)]
    return da if all(os.access(d, os.R_OK) for d in da) else None


def bilddateien(pfad, neben: list[Path]) -> list[Path] | None:
    """Die Bilder im Ordner, die eine OBJ oder ein Collada holt; ``neben`` kommt von :func:`nebendateien`.
    ``None``: zu viele, um sie zu nennen (A1553)."""
    pfad = Path(pfad)
    if pfad.suffix.lower() == ".obj":
        urteile: dict = {}
        try:
            return [b for mtl in dict.fromkeys(neben) for b in _mtl_ohne_fremdes(mtl, pfad.parent, urteile)[3]]
        except _ZuViel:
            return None
    return [b for teil in neben for verweis, _ in _collada_bilder(teil)
            if verweis and not liegt_draussen(verweis, pfad.parent, von=teil.parent)
            for b in _im_ordner(verweis, teil.parent)]


def gltf_bilder_fehlen(pfad) -> int:
    """Wie viele Bilder eine glTF neben sich erwartet, die dort nicht liegen."""
    return len({v for v in _gltf_verweise(pfad) if not _im_ordner(v, Path(pfad).parent)})


def sichte(pfad) -> dict:
    """Eine Modelldatei ansehen und sagen, ob mit ihr zu rechnen ist.

    **Ohne Konversion, ohne Subprozess, ohne Blender, ohne GPU.** Gelesen werden der
    Dateianfang und — bei einem erkannten Format — der Kopf. Bei einer 500-MB-IFC ist das
    dasselbe wie bei einer 5-KB-IFC.

    Args:
        pfad: Die Datei. Sie muss nicht existieren — das ist einer der Befunde.

    Returns:
        Ein ``dict`` mit:

        ``brauchbar``
            ``True`` / ``False`` / ``None``. **``None`` heisst NICHT ENTSCHEIDBAR** und
            ist weder ein Ja noch ein Nein.
        ``grund``
            **Ein Satz für einen Menschen.** Keine Ausnahme, kein Stacktrace, kein
            Fachwort ohne Erklärung. Die Zielgruppe sind Architektinnen und Studierende.
        ``format``
            Der Name des Formats, **bestimmt am Inhalt und nicht an der Endung** — eine
            Endung ist eine Behauptung des Benennenden, der Dateianfang eine des
            Erzeugers. ``None``, wenn sich nichts erkennen liess.

            *Die Genauigkeit hängt davon ab, wie weit der Sichtgang gekommen ist:* Konnte
            der Kopf gelesen werden, steht hier die **enge** Angabe (``"glb"`` oder
            ``"gltf"``, ``"IFC"``). Brach er vorher ab, steht die **Familie**
            (``"glTF"``) — mehr war dann nicht festzustellen, und eine engere Angabe wäre
            geraten.
        ``endung_passt``
            ``True`` / ``False`` / ``None`` (keine Endung, oder Format unerkannt). Eine
            umbenannte Datei ist brauchbar, wenn ihr Inhalt stimmt — aber sie ist einen
            Hinweis wert, weil andere Werkzeuge der Endung glauben.
        ``groesse_byte``
            Die Dateigrösse, oder ``None``, wenn sie nicht zu ermitteln war.
        ``hochachse``
            Welche Achse oben ist, **wenn es feststeht** — sonst ``None``. Bei IFC folgt
            sie aus dem Format (ISO 16739), bei glTF ist sie nirgends erklärt.
        ``hochachse_steht_fest``
            ``True`` heisst: Der Lauf braucht keine Angabe. ``False`` heisst: **Ohne
            Angabe wird geraten, und eine falsche Angabe fällt nirgends auf.**
        ``kopf``
            Die volle Auskunft aus :mod:`aiimaging.herkunft`, wenn eine zu haben war.
        ``hinweise``
            Sätze, die nichts verhindern, aber jemand wissen sollte.
        ``naechster_schritt``
            Was zu tun ist. Bei ``brauchbar: False`` ist das der wichtigste Teil der
            Antwort — *eine Absage ohne Ausweg ist eine halbe Auskunft.*

    Raises:
        EinlassError: Nur, wenn der **Sichtgang** nicht stattfinden konnte — etwa weil
            die Datei nicht lesbar ist. Eine unbrauchbare Datei wirft **nicht**, sie
            kommt als Befund zurück.

    Beispiel::

        >>> from aiimaging import einlass
        >>> einlass.sichte("haus.ifc")["grund"]
        'IFC4, Längen in METRE, erzeugt mit …. Damit lässt sich rechnen.'
    """
    pfad = Path(pfad)
    hinweise: list[str] = []

    # ── Gibt es die Datei überhaupt? ─────────────────────────────────────────────────
    #
    # Zuerst, weil jede weitere Frage sie voraussetzt. Und ausdrücklich als BEFUND und
    # nicht als Ausnahme: Ein Tippfehler im Pfad ist der häufigste Fall überhaupt, und er
    # verdient einen Satz und keinen Traceback.
    if not pfad.exists():
        return _befund(
            brauchbar=False, format=None,
            grund=f"Es gibt keine Datei unter diesem Pfad: {pfad}",
            naechster_schritt="Pfad prüfen — meist ein Tippfehler oder ein Ordnerwechsel.",
            hinweise=hinweise)
    if pfad.is_dir():
        return _befund(
            brauchbar=False, format=None,
            grund=f"{pfad.name} ist ein Ordner und keine Datei.",
            naechster_schritt="Die Modelldatei darin angeben.",
            hinweise=hinweise)

    try:
        groesse = pfad.stat().st_size
    except OSError:
        # Die Grösse ist eine Auskunft, kein Tor. Fehlt sie, geht der Sichtgang weiter —
        # aber sie wird NICHT auf 0 gesetzt: Eine 0 wäre eine gemessene Null und hiesse
        # «leere Datei».
        groesse = None

    if groesse == 0:
        return _befund(
            brauchbar=False, format=None, groesse_byte=0,
            grund=f"{pfad.name} ist leer (0 Byte).",
            naechster_schritt="Beim Export ist vermutlich etwas schiefgegangen — noch "
                              "einmal ausgeben lassen.",
            hinweise=hinweise)

    if groesse is not None and groesse >= GROESSE_WARNSCHWELLE_BYTE:
        hinweise.append(
            f"Die Datei ist {groesse / 1e9:.1f} GB gross. Das geht, dauert aber: Auf "
            f"einem Laptop rechnet der Import dann in Minuten statt in Sekunden. "
            f"Gewarnt, nicht gesperrt — wer eine grosse Datei hat, hat sie.")

    # VOR ALLEM, was der Datei folgt (A1492): Schon die Länge einer Nebendatei wäre eine Auskunft.
    fremde = satz_fremde_verweise(pfad, streng=False)
    if fremde:
        return _befund(brauchbar=False, format=None, groesse_byte=groesse, grund=fremde,
                       naechster_schritt=NEU_MIT_BILDERN, hinweise=hinweise)

    anfang = _lies_anfang(pfad)

    # ── Können WIR es umwandeln? Diese Frage kommt vor der Absage ───────────────────
    #
    # Sonst weist die Tuer ab, was drinnen laengst geht. Die Reihenfolge ist der ganze
    # Unterschied: `_fremdes_format` kennt FBX als «koennen wir nicht» und haette den
    # Rat gegeben, sie doch selbst zu exportieren.
    eigene = _eigene_umwandlung(anfang, pfad.suffix.lower())
    if eigene is not None:
        fehlt = _ist_abgeschnitten(pfad, "FBX") if eigene == "Autodesk FBX" else None
        if fehlt:
            return _befund(brauchbar=False, format=eigene, groesse_byte=groesse, grund=fehlt,
                           naechster_schritt=UNVOLLSTAENDIG_SCHRITT, hinweise=hinweise)
        # DIE ZUSAGE HAENGT AN EINER FREMDEN FASSUNG, und seit dem 21.09.2026 steht das
        # dabei: Blender 5.2.1 hat Collada und X3D ENTFERNT (gemessen, `auf-20260921-126`).
        # Wer hier «wird umgewandelt» liest und dann eine Fehlermeldung bekommt, ist
        # schlechter dran als jemand, der es von vornherein weiss.
        #
        #     *Ein Versprechen, das von einer fremden Fassung abhaengt, ist ohne diesen
        #     Zusatz keine Zusage, sondern eine Wette.*
        vorbehalt = FASSUNGSABHAENGIG.get(pfad.suffix.lower())
        hinweise.append(
            f"{eigene} wird beim Import umgewandelt — das kostet einen Programmstart und "
            f"geschieht von selbst."
            + (f" ACHTUNG: {vorbehalt}" if vorbehalt else ""))
        hinweise.append(
            "Ueber Einheit und Hochachse dieser Datei ist hier noch nichts bekannt: Der "
            "Kopf laesst sich nur bei IFC und glTF lesen. Was darin steht, zeigt sich "
            "erst nach der Umwandlung — und wird dann gemeldet, nicht stillschweigend "
            "zurechtgerueckt.")
        return _befund(
            brauchbar=True, format=eigene, groesse_byte=groesse,
            grund=f"Das ist {eigene}. Damit laesst sich rechnen — dieses Werkzeug wandelt "
                  f"die Datei beim Import selbst um.",
            naechster_schritt=None,
            hinweise=hinweise)

    # ── Format am INHALT, nicht an der Endung ────────────────────────────────────────
    rhino = _rhino_fassung(anfang)
    if rhino is not None:
        return _befund_rhino(pfad, rhino, groesse, hinweise)
    fremd = _fremdes_format(anfang)
    if fremd is not None:
        name, rat = fremd
        return _befund(
            brauchbar=False, format=name, groesse_byte=groesse,
            grund=f"Das sieht aus wie {name}. Damit rechnet dieses Werkzeug nicht — "
                  f"es kann {', '.join(UNSERE_FORMATE)}.",
            naechster_schritt=rat,
            hinweise=hinweise)

    ist_ifc = b"ISO-10303-21" in anfang.upper()
    ist_gltf = anfang[:4] == b"glTF" or anfang.lstrip()[:1] == b"{"

    endung_klein = pfad.suffix.lower()

    # ── SketchUp: die Datei selbst, nicht ihr Export ────────────────────────────────
    #
    # Eine echte ``.skp`` beginnt mit einem UTF-16-Byte-Reihenfolge-Zeichen, dann steht
    # «SketchUp Model» in zwei Byte je Zeichen — die ASCII-Kennung oben trifft sie also
    # nicht (GESETZT aus der Formatbeschreibung, nicht an einer echten Datei gemessen).
    # Darum zählt hier auch die Endung: Der Inhalt entscheidet nur dort, wo er eine
    # unserer Formate zeigt; sonst ist eine ``.skp`` eine ``.skp``.
    utf16_skp = (anfang[:2] == b"\xff\xfe"
                 and "sketchup model" in anfang.decode("utf-16-le", errors="ignore").lower())
    if (utf16_skp or endung_klein == ".skp") and not (ist_ifc or ist_gltf):
        return _befund(
            brauchbar=False, format="SketchUp (.skp)", groesse_byte=groesse,
            grund="Das ist eine SketchUp-Datei (.skp). Die liest dieses Werkzeug nicht "
                  f"selbst — es kann {', '.join(UNSERE_FORMATE)}, und OBJ aus SketchUp.",
            naechster_schritt=EXPORTWEG_SKETCHUP,
            hinweise=hinweise)

    # ── OBJ: kein Kopf, also zählt der Inhalt ───────────────────────────────────────
    #
    # Eine OBJ hat keine Kennung (siehe oben, «Formate ohne eigene Kennung»). Wo die
    # Endung ``.obj`` sagt, was gemeint ist, sieht der Sichtgang in den Text: Eckpunkte
    # und Flächen da heisst brauchbar, keine Fläche heisst sicher falsch.
    if endung_klein == ".obj" and not (ist_ifc or ist_gltf):
        kopf = _lies_obj(pfad, anfang)
        hinweise.append(OBJ_OHNE_ENDE)
        if kopf["teilweise_gelesen"] and (kopf["n_eckpunkte"] == 0 or kopf["n_flaechen"] == 0):
            # NICHT ENTSCHEIDBAR, nicht «keine Fläche»: Manche Exporter schreiben erst alle
            # Eckpunkte und danach alle Flächen. Fehlt im ersten Fenster das eine, sagt das
            # nichts über den Rest (Gegenprobe A1208, Fall «über dem Lesefenster»).
            return _befund(
                brauchbar=None, format="Wavefront OBJ", groesse_byte=groesse, kopf=kopf,
                grund=f"{pfad.name} ist gross; im gesehenen Anfang stehen "
                      f"{kopf['n_eckpunkte']} Eckpunkte und {kopf['n_flaechen']} Flächen. "
                      f"Ob der Rest brauchbar ist, zeigt erst der Import.",
                naechster_schritt="Der Import kann beginnen; meldet er keine Flächen, im "
                                  "Ausgangsprogramm die Körper auswählen und noch einmal "
                                  "ausgeben.",
                hinweise=hinweise + _obj_hinweise(kopf))
        elif kopf["n_eckpunkte"] == 0 or kopf["n_flaechen"] == 0:
            fehlt = "keinen einzigen Eckpunkt" if kopf["n_eckpunkte"] == 0 else \
                    "Eckpunkte, aber keine Fläche"
            return _befund(
                brauchbar=False, format="Wavefront OBJ", groesse_byte=groesse, kopf=kopf,
                grund=f"{pfad.name} trägt {fehlt} — mit dem Inhalt lässt sich nichts "
                      f"zeichnen. Vermutlich wurden beim Export nur Kurven, Punkte oder "
                      f"Hilfsgeometrie ausgewählt.",
                naechster_schritt="Im Ausgangsprogramm die Flächen oder Körper auswählen "
                                  "und noch einmal ausgeben. " + EXPORTWEG_ALLGEMEIN,
                hinweise=hinweise)
        else:
            hinweise.extend(_obj_hinweise(kopf))
            teile = [f"Wavefront OBJ, {kopf['n_eckpunkte']} Eckpunkte, "
                     f"{kopf['n_flaechen']} Flächen"]
            if kopf["gruppen"]:
                teile.append(f"{len(kopf['gruppen'])} Gruppen")
            if kopf["erzeuger"]:
                teile.append(f"erzeugt mit {kopf['erzeuger']}")
            return _befund(
                brauchbar=True, format="Wavefront OBJ", groesse_byte=groesse, kopf=kopf,
                grund=", ".join(teile) + ". Damit lässt sich rechnen — dieses Werkzeug "
                      "wandelt die Datei beim Import selbst um.",
                naechster_schritt="Der Lauf kann beginnen, sobald die Hochachse angegeben "
                                  "ist.",
                hinweise=hinweise, endung_passt=True)

    if not (ist_ifc or ist_gltf):
        # NICHT ENTSCHEIDBAR und ausdrücklich nicht «unbrauchbar»: Wir haben nichts
        # erkannt, und das ist eine Aussage über unsere Kennungen, nicht über die Datei.
        return _befund(
            brauchbar=None, format=None, groesse_byte=groesse,
            grund=f"Was in {pfad.name} steht, lässt sich nicht erkennen — es ist weder "
                  f"eine IFC noch eine glTF, und auch keines der Formate, die dieses "
                  f"Werkzeug beim Namen nennen kann.",
            naechster_schritt=exportweg_fuer_endung(pfad.suffix),
            hinweise=hinweise)

    # ── Ist sie ganz angekommen? Vor dem Kopf, denn der sieht auch halb gut aus (A1342) ──
    fehlt = _ist_abgeschnitten(pfad, "IFC" if ist_ifc else "glTF")
    if fehlt:
        return _befund(brauchbar=False, format="IFC" if ist_ifc else "glTF",
                       groesse_byte=groesse, grund=fehlt,
                       naechster_schritt=UNVOLLSTAENDIG_SCHRITT, hinweise=hinweise)

    # ── Der Kopf, über das Modul, das es schon kann ──────────────────────────────────
    try:
        kopf = herkunft.deute(pfad)
    except herkunft.HerkunftError as fehler:
        # Das Format ist erkannt, der Kopf aber nicht lesbar. Das ist ein Urteil über die
        # Datei (sie ist beschädigt) und darum ein Befund, keine Ausnahme.
        return _befund(
            brauchbar=False, format="IFC" if ist_ifc else "glTF", groesse_byte=groesse,
            grund=f"{pfad.name} fängt an wie eine {'IFC' if ist_ifc else 'glTF'}, aber "
                  f"ihr Kopf ist nicht lesbar: {fehler}",
            naechster_schritt="Die Datei ist vermutlich unvollständig übertragen oder "
                              "beim Export abgebrochen — noch einmal ausgeben lassen.",
            hinweise=hinweise)

    hinweise.extend(kopf.get("warnungen") or ())

    endung = pfad.suffix.lower().lstrip(".")
    erwartet = {"IFC": {"ifc"}, "glTF": {"glb", "gltf"}}.get(kopf.get("format"), set())
    endung_passt = None if not endung or not erwartet else endung in erwartet
    if endung_passt is False:
        hinweise.append(
            f"Die Datei heisst .{endung}, ist aber {kopf['format']}. Das stört hier "
            f"nicht — entschieden wird am Inhalt. Andere Werkzeuge glauben aber der "
            f"Endung, und dort fällt es dann auf.")

    steht_fest = kopf.get("sicherheit") in herkunft.SICHER and bool(kopf.get("up_axis"))
    if not steht_fest:
        hinweise.append(
            "Welche Achse oben ist, steht in dieser Datei nicht fest. Sie muss beim "
            "Rendern angegeben werden — wird sie falsch angegeben, liegt das Gebäude auf "
            "der Seite, und es fällt nirgends auf: Tiefenkarte, Kamera und Prüfung sind "
            "dann gemeinsam verdreht und darum in sich stimmig.")

    einheit = kopf.get("laengeneinheit")
    teile = [str(kopf.get("schema") or kopf.get("format"))]
    if einheit:
        teile.append(f"Längen in {einheit}")
    if kopf.get("erzeuger") or kopf.get("generator"):
        teile.append(f"erzeugt mit {kopf.get('erzeuger') or kopf.get('generator')}")

    # Die Einheit: glTF ist nach Norm in Metern (die Spezifikation schreibt es vor, es ist
    # kein Fund des Sichtgangs); bei IFC steht sie in der Datei und wurde oben gelesen.
    if kopf.get("format") in ("glb", "gltf"):
        einheit, einheit_fest = "Meter", True
        wer = _erzeuger(kopf.get("generator") or "")
        if wer and not steht_fest:
            hinweise.append(_achsen_hinweis(wer))
    else:
        einheit, einheit_fest = einheit, bool(einheit)

    return _befund(
        brauchbar=True, format=kopf.get("format"), groesse_byte=groesse,
        einheit=einheit, einheit_steht_fest=einheit_fest,
        grund=", ".join(teile) + ". Damit lässt sich rechnen.",
        naechster_schritt=(
            "Der Lauf kann beginnen." if steht_fest else
            "Der Lauf kann beginnen, sobald die Hochachse angegeben ist."),
        hinweise=hinweise, endung_passt=endung_passt, kopf=kopf,
        hochachse=kopf.get("up_axis") if steht_fest else None,
        hochachse_steht_fest=steht_fest)


def _befund(*, brauchbar, format, grund, naechster_schritt, hinweise,
            groesse_byte=None, endung_passt=None, kopf=None,
            hochachse=None, hochachse_steht_fest=False,
            einheit=None, einheit_steht_fest=False) -> dict:
    """Ein Befund in **immer derselben Gestalt** — auch dort, wo wenig davon gefüllt ist.

    **Warum jedes Feld immer dasteht:** Ein Aufrufer, der ``befund["hinweise"]`` liest,
    darf nicht wissen müssen, welchen Weg die Prüfung genommen hat. Ein fehlender
    Schlüssel wäre ein ``KeyError`` mitten in einer Fehlerbehandlung — also genau dort, wo
    am wenigsten jemand damit rechnet.
    """
    return {
        "brauchbar": brauchbar,
        "grund": grund,
        "format": format,
        "endung_passt": endung_passt,
        "groesse_byte": groesse_byte,
        "hochachse": hochachse,
        "hochachse_steht_fest": bool(hochachse_steht_fest),
        # Die Längeneinheit, wenn sie feststeht (glTF: Meter nach Norm; IFC: aus der
        # Datei). ``None`` heisst NICHT «Meter», sondern «unbekannt» — eine OBJ nennt keine.
        "einheit": einheit,
        "einheit_steht_fest": bool(einheit_steht_fest),
        "kopf": kopf,
        "hinweise": list(hinweise),
        "naechster_schritt": naechster_schritt,
    }
