"""Das **Projekt** — die Mappe, in der die Arbeit einer Person zusammenbleibt.

Warum es diese Schicht gibt, und warum sie die Fundation ist
------------------------------------------------------------
Dieses Repo kann viel: ein Modell hereinholen, Kameras rechnen, rendern, nachmessen.
Was es bis zum 21.09.2026 **nicht** kann, ist das Selbstverständlichste:

    *Ein Modell öffnen, etwas damit machen, das Fenster schliessen — und morgen dort
    weitermachen.*

Jede Fähigkeit lebt heute in ihrem eigenen Aufruf, und was dabei herauskommt, liegt in
Verzeichnissen, deren Zusammenhang nur im Kopf desjenigen besteht, der sie angelegt hat.
*Was nicht in einer Datei steht, ist weg* — dieselbe Regel, die für Sitzungsprotokolle
gilt, gilt für die Arbeit einer Architektin.

Alles, was noch kommen soll, setzt genau hier auf:

============================  ======================================================
Der Knotenbaum in der Oberfläche   braucht etwas, das er anzeigt und speichert.
Ein Gespräch mit «Kosmo»           braucht etwas, worauf es sich bezieht.
Variantenstudien                   brauchen eine **benannte Basis** und deren Urteil.
Ein Ein-Klick-Download             braucht einen Ort, an dem die Arbeit landet.
============================  ======================================================

Fünf Entscheide, und jeder hat einen Preis
------------------------------------------
**1 · Das Projekt verweist auf das Modell, es schluckt es nicht.**
Eine 500-MB-IFC in den Projektordner zu kopieren hiesse, eine **zweite Wahrheit** auf der
Platte zu haben: Wer danach die eine ändert, hat zwei Gebäude. Der Preis ist, dass ein
verschobenes Modell das Projekt unterbricht — darum sagt :func:`oeffne` ausdrücklich, ob
das Modell noch da ist und ob es sich verändert hat.

**2 · Nichts wird beim Öffnen repariert.**
Ein Projekt, dessen Modell sich geändert hat, bleibt offen und **meldet es**. Es rechnet
nicht still neu. *Ein stillschweigend behobener Zustand wandert unbemerkt weiter und taucht
später als unerklärliche Zahl wieder auf.*

**3 · Jedes Bild trägt sein Urteil, und ``None`` heisst NICHT GEMESSEN.**
Ein Bild ohne Prüfung wird **mit** dem Vermerk abgelegt, dass keine stattfand — nicht ohne
Feld. Ein fehlendes Feld liest sich später wie «war wohl in Ordnung».

**4 · Die Projektdatei ist lesbarer Text.**
Sie ist JSON, eingerückt, mit ausgeschriebenen Feldnamen. Jemand muss hineinsehen können,
ohne dieses Programm zu starten — auch in zehn Jahren, auch ohne Python.

**5 · Regel 3 wird beim Schreiben durchgesetzt, nicht erwähnt.**
Benutzernamen in Pfaden werden ersetzt, bevor die Datei entsteht. Die Zahl der Ersetzungen
steht in der Datei: *Eine Säuberung, die nicht sagt, dass sie stattfand, ist von keiner
Säuberung zu unterscheiden.*

Was dieses Modul ausdrücklich NICHT tut
---------------------------------------
Es rendert nichts, misst nichts und ruft kein fremdes Programm. Es **hält fest**, was
andere Module getan haben. Ein Projektmodul, das selbst rechnet, wird zu der Stelle, durch
die alles hindurch muss — und dann ist die Bibliothek keine Bibliothek mehr, sondern ein
Programm mit einem Einstiegspunkt (Regel 4).

Regel 4: Alles hier ist aus reinem Python aufrufbar. Keine Oberfläche, kein ``bpy``,
keine GPU, kein Netz.
"""
from __future__ import annotations

import errno
import filecmp
import hashlib
import json
import logging
import math
import os
import re
import stat
import sys
import tempfile
import time
import unicodedata
from contextlib import contextmanager
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

from aiimaging import einlass
# REGEL 3 STEHT AN GENAU EINER STELLE, und das ist `auftrag.ohne_kennungen`. Sie hier
# nachzubauen hiesse, dieselbe Regel zweimal zu haben — und eine Regel, die an zwei
# Stellen steht, ist an einer davon bereits veraltet. Der Import geht nur in diese
# Richtung und holt eine reine Textfunktion; das Auftragswesen weiss von Projekten nichts.
from aiimaging.auftrag import NUTZER_ERSATZ, ohne_kennungen

__all__ = [
    "GLB_FEHLT", "GLB_GEAENDERT", "GLB_KEIN_ABDRUCK", "GLB_UNVERAENDERT",
    "MODELL_FEHLT", "MODELL_NICHT_PRUEFBAR", "MODELL_UNVERAENDERT", "MODELL_VERAENDERT", "BESCHAEDIGT", "SATZ_BESCHAEDIGT", "FELD_ANFANG", "pfad_brauchbar",
    "PROJEKTDATEI", "ProjektError", "ProjektKollision", "SCHEMA",
    "VOLLE_PRUEFUNG_BIS_BYTE", "TITEL_HOECHSTENS",
    "benenne", "fingerabdruck", "glb_abdruck", "glb_stand", "glb_abdruck_nachtragen", "markiere_skizze", "modellfassung", "neu", "neue_fassung",
    "oeffne", "speichere",
    "vermerke_bild", "vermerke_skizze",
]


class ProjektError(ValueError):
    """Das Projekt selbst ist nicht brauchbar — nicht das Modell darin.

    Derselbe Unterschied wie am Einlass: Eine unbrauchbare **Modelldatei** ist ein Befund
    und steht im Projekt. Eine unlesbare **Projektdatei**, ein Ordner ohne Projekt, ein
    Schema aus der Zukunft — das sind Fehler des Werkzeugs, und sie fliegen.
    """


#: Kennung des Dateiformats. Steht in jeder Projektdatei und wird beim Öffnen geprüft.
SCHEMA = "visbox.projekt/v1"

#: Wie die Projektdatei im Projektordner heisst.
PROJEKTDATEI = "projekt.json"

#: Bis zu dieser Grösse wird die **ganze** Datei gelesen, um sie wiederzuerkennen.
#:
#: **GESETZT, nicht gemessen**, und der Grund steht hier, weil er sonst niemandem auffällt:
#: Eine 500-MB-IFC ganz zu lesen kostet bei jedem Öffnen Sekunden. Darüber wird darum nur
#: Anfang und Ende gelesen — das ist **schwächer** und wird auch so gemeldet
#: (:data:`MODELL_NICHT_PRUEFBAR` gibt es dafür nicht; der Fingerabdruck sagt selbst,
#: welche Art er ist).
VOLLE_PRUEFUNG_BIS_BYTE = 64 * 1024 * 1024

#: Wieviel bei grossen Dateien von Anfang und Ende gelesen wird.
FENSTER_BYTE = 64 * 1024

#: Das Modell liegt da und sieht aus wie beim letzten Mal.
MODELL_UNVERAENDERT = "unveraendert"
#: Das Modell liegt da, ist aber ein anderes geworden.
MODELL_VERAENDERT = "veraendert"
#: An dem Pfad liegt nichts mehr.
MODELL_FEHLT = "fehlt"
#: Es liess sich nicht feststellen — **weder ja noch nein.**
MODELL_NICHT_PRUEFBAR = "nicht_pruefbar"


#: Die glb der Mappe (``import.glb``) ist dieselbe wie beim letzten Speichern.
GLB_UNVERAENDERT = "unveraendert"
#: Die glb der Mappe wurde nach dem letzten Speichern ersetzt (von Hand, ohne «Andere Datei …»).
GLB_GEAENDERT = "geaendert"
#: Die Mappe hat keinen Abdruck der glb (alte Mappe) — weder ja noch nein, kein Hinweis.
GLB_KEIN_ABDRUCK = "kein_abdruck"
#: Die Mappe nennt eine glb, aber an dem Pfad liegt nichts.
GLB_FEHLT = "fehlt"


#: Unter diesem Namen trägt ein Bild mit Urteil den Fingerabdruck der **ganzen** Datei, zu der
#: das Urteil gehört (A1369). Ältere Mappen führen ihn nicht; dann gilt das Urteil wie bisher.
BILD_ABDRUCK = "bild_abdruck"

#: Steht an einem Eintrag **ohne** Prüfsumme, der schon eine führte (A1453): Ein Lauf dazwischen
#: scheiterte oder wurde angehalten. Ein altes Urteil ohne Prüfsumme gilt auch dann nicht wieder.
BILD_ABDRUCK_FRUEHER = "bild_abdruck_frueher"


def glb_abdruck(pfad) -> dict:
    """Der Abdruck der glb **in** der Mappe: Grösse, Änderungszeit und Summe.

    Grösse und Zeit sind der billige Vergleich beim Laden; die Summe (:func:`fingerabdruck`)
    wird nur gerechnet, wenn einer von beiden abweicht. Das ist der Unterschied zum
    Abdruck des **Quellmodells** (``modell.abdruck``): Der sagt, ob die Quelldatei noch
    dieselbe ist, nicht ob jemand die glb in der Mappe ausgetauscht hat.

    Returns:
        ``{groesse_byte, geaendert_ns, art, summe, vermerkt}`` — oder ein Wörterbuch ohne
        ``summe``, wenn nichts zu lesen war.
    """
    pfad = Path(pfad)
    ab = fingerabdruck(pfad)
    try:
        zeit = pfad.stat().st_mtime_ns
    except OSError:
        zeit = None
    return {"groesse_byte": ab["groesse_byte"], "geaendert_ns": zeit, "art": ab["art"],
            "summe": ab["summe"], "vermerkt": _jetzt()}


def _glb_der_mappe(p: dict, wurzel) -> Path | None:
    einfuhr = p.get("import") or {}
    if not einfuhr.get("glb"):
        return None
    pfad = loese_pfad(einfuhr["glb"], wurzel)
    return Path(pfad) if pfad is not None else None


def glb_abdruck_nachtragen(p: dict, wurzel) -> bool:
    """Trägt den Abdruck nach, wenn die Mappe noch keinen hat — ``True``, wenn etwas stand.

    Alte Mappen bleiben gültig und bekommen ihren Abdruck beim nächsten Speichern
    (:func:`speichere`). Ein vorhandener Abdruck wird **nie** überschrieben: Sonst würde
    jedes Speichern eine von Hand ersetzte glb stillschweigend für gültig erklären.
    """
    einfuhr = p.get("import")
    if not isinstance(einfuhr, dict) or einfuhr.get("glb_abdruck"):
        return False
    glb = _glb_der_mappe(p, wurzel)
    if glb is None or not glb.is_file():
        return False
    ab = glb_abdruck(glb)
    if ab["summe"] is None:
        return False
    einfuhr["glb_abdruck"] = ab
    return True


def bild_abdruck(pfad) -> dict | None:
    """Der Fingerabdruck einer beurteilten Bilddatei, ganz gelesen, oder ``None`` (A1369)."""
    try:
        ab = fingerabdruck(pfad, voll_bis_byte=sys.maxsize)
    except (OSError, RuntimeError, ValueError):
        return None
    return ab if ab["summe"] else None


def bild_summe(eintrag) -> str | None:
    """Die Prüfsumme der Datei, zu der das Urteil dieses Eintrags gehört, oder ``None``."""
    ab = eintrag.get(BILD_ABDRUCK) if isinstance(eintrag, dict) else None
    summe = ab.get("summe") if isinstance(ab, dict) else None
    return summe if isinstance(summe, str) and summe else None


def fuehrt_bildsumme(eintrag) -> bool:
    """Ob dieses Bild je mit Prüfsumme beurteilt wurde, auch wenn es gerade kein Urteil hat (A1453)."""
    return bild_summe(eintrag) is not None or (
        isinstance(eintrag, dict) and eintrag.get(BILD_ABDRUCK_FRUEHER) is True)


def _zeitpunkt(ns) -> str:
    return datetime.fromtimestamp(ns / 1e9, tz=timezone.utc).strftime("%d.%m.%Y %H:%M")


def glb_stand(p: dict, wurzel) -> dict:
    """Ist die glb der Mappe noch die vom letzten Speichern? — mit altem und neuem Abdruck.

    Returns:
        ``{stand, satz, alt, neu}``. ``stand`` ist :data:`GLB_UNVERAENDERT`,
        :data:`GLB_GEAENDERT`, :data:`GLB_KEIN_ABDRUCK` oder :data:`GLB_FEHLT`. ``satz`` ist
        der Hinweis am Modell-Knoten: bei ``geaendert``, und wenn die glb im Ordner einer
        anderen Person lag und nicht mehr zu finden ist (A1388). Bei ``geaendert`` sind
        ``alt`` und ``neu`` die beiden Abdrücke, sonst ``None``.

    Es wird nichts geschrieben und nichts verworfen — wie :func:`oeffne` urteilt das nicht,
    es beschreibt. Gerechnet wird die Summe nur, wenn Grösse oder Zeit abweichen.
    """
    leer = {"stand": GLB_KEIN_ABDRUCK, "satz": "", "alt": None, "neu": None}
    einfuhr = p.get("import") or {}
    alt = einfuhr.get("glb_abdruck")
    glb = _glb_der_mappe(p, wurzel)
    if glb is None:
        return leer
    if NUTZER_ERSATZ in str(einfuhr["glb"]) and not glb.is_file():
        leer["satz"] = (
            f"Die Datei «{glb.name}» im Ordner eines anderen Benutzers ist nicht zu finden: Bitte "
            "das Modell neu wählen («Datei laden …»). Alles andere in der Mappe bleibt gültig.")
    if not isinstance(alt, dict) or not alt.get("summe"):
        return leer
    try:
        st = glb.stat()
    except OSError:
        return {**leer, "stand": GLB_FEHLT}
    if st.st_size == alt.get("groesse_byte") and st.st_mtime_ns == alt.get("geaendert_ns"):
        return {**leer, "stand": GLB_UNVERAENDERT}
    neu = glb_abdruck(glb)
    if neu["summe"] is None:
        return leer
    if neu["summe"] == alt["summe"]:
        return {**leer, "stand": GLB_UNVERAENDERT}
    seit = _zeitpunkt(neu["geaendert_ns"]) if neu["geaendert_ns"] else "dem letzten Speichern"
    return {"stand": GLB_GEAENDERT,
            "satz": (f"Modell geändert seit {seit} (UTC): Die Mappe rechnet noch mit dem alten "
                     "Stand. «Andere Datei …» übernimmt das neue Modell."),
            "alt": alt, "neu": neu}


class ProjektKollision(ProjektError):
    """Zwei Stände derselben Mappe — und keiner von beiden wird stillschweigend verworfen.

    Geworfen, wenn auf der Platte ein **neuerer** Stand liegt als der, aus dem heraus
    gespeichert werden soll. Das ist kein Defekt, sondern der Normalfall, sobald ein iPad
    und die HomeStation dieselbe Mappe führen.

    **Warum das eine eigene Fehlerart ist und keine Meldung im Text:** Der Aufrufer muss
    diesen Fall anders behandeln als eine kaputte Datei — er kann die Mappe neu öffnen,
    seine Änderung darauf wiederholen und erneut speichern. Eine Fehlerart lässt sich
    abfangen; ein Satz in einer Meldung lässt sich nur lesen.

        *Wer die Arbeit des anderen überschreibt, tut es nie absichtlich — er erfährt nur
        nie, dass es einen anderen gab.*
    """


def _jetzt() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def fingerabdruck(pfad, *, voll_bis_byte: int = VOLLE_PRUEFUNG_BIS_BYTE,
                  fenster_byte: int = FENSTER_BYTE, melde=None) -> dict:
    """Etwas, woran sich diese Datei wiedererkennen lässt — **mit seinem Vorbehalt**.

    Args:
        pfad: Die Datei.
        voll_bis_byte: Bis zu welcher Grösse die **ganze** Datei gelesen wird. Der
            Vorgabewert ist :data:`VOLLE_PRUEFUNG_BIS_BYTE`.

            **Dass dieser Wert überhaupt übergeben werden kann, ist ein Befund vom
            21.09.2026.** Die Probe, die belegen sollte, dass die Grösse in den Abdruck
            eingeht, prüfte das gar nicht: Sie benutzte zwei *kleine* Dateien, und dort
            wird ohnehin alles gelesen — die Summen unterschieden sich schon am Inhalt.
            Die Mutationsprobe ging durch, ohne dass eine einzige Zeile fiel.

                *Ein Wächter, der nur den Weg bewacht, den man beim Schreiben im Kopf
                hatte, bewacht den anderen nicht.*

            Den Schwellenwert übergeben zu können, ist der billigste Weg, den zweiten Weg
            mit zwei Handvoll Bytes zu prüfen, statt mit 64 MB.
        fenster_byte: Wieviel auf dem zweiten Weg von Anfang und Ende gelesen wird.
            Vorgabe :data:`FENSTER_BYTE`.

            **Auch das ist ein Befund, und zwar der zweite am selben Tag.** Die berichtigte
            Probe setzte nur ``voll_bis_byte`` herunter — und fiel wieder nicht. Grund:
            Das Fenster von 64 KiB ist **grösser als die ganze Testdatei**, also wurde
            zweimal alles gelesen, und die Summen unterschieden sich erneut schon am
            Inhalt.

                *Beim ersten Anlauf prüfte der Wächter den falschen Weg. Beim zweiten
                prüfte er den richtigen — unter Bedingungen, unter denen er sich wie der
                falsche verhält.*

        melde: Wird beim Lesen der ganzen Datei nach jedem Block mit der Zahl der gelesenen
            Bytes gerufen, für ein Lebenszeichen.

    Returns:
        ``{art, groesse_byte, summe}``. ``art`` ist ``"voll"`` (die ganze Datei gelesen)
        oder ``"anfang_und_ende"``. ``summe`` ist ``None``, wenn sich nichts lesen liess.

    **Warum die Art mitkommt und nicht nur die Summe.** Bei einer grossen Datei werden nur
    die ersten und letzten 64 KiB gelesen. Das erkennt eine ersetzte oder neu exportierte
    Datei zuverlässig und eine Änderung **in der Mitte einer grossen Datei möglicherweise
    nicht**. Eine Prüfsumme ohne Angabe, worüber sie läuft, behauptet mehr, als sie weiss.

    *Diese Funktion urteilt nicht. Sie beschreibt, und sie sagt, wie genau.*
    """
    pfad = Path(pfad)
    try:
        groesse = pfad.stat().st_size
    except OSError:
        return {"art": None, "groesse_byte": None, "summe": None}

    hasch = hashlib.sha256()
    try:
        with pfad.open("rb") as datei:
            if groesse <= voll_bis_byte:
                art = "voll"
                for block in iter(lambda: datei.read(1024 * 1024), b""):
                    hasch.update(block)
                    if melde:
                        melde(datei.tell())
            else:
                art = "anfang_und_ende"
                hasch.update(datei.read(fenster_byte))
                datei.seek(max(0, groesse - fenster_byte))
                hasch.update(datei.read(fenster_byte))
    except OSError:
        return {"art": None, "groesse_byte": groesse, "summe": None}

    # DIE GROESSE GEHT IN DIE SUMME EIN. Sonst haetten zwei Dateien mit gleichem Anfang
    # und Ende, aber verschiedener Laenge, denselben Abdruck — und genau so sieht eine
    # abgeschnittene Uebertragung aus.
    hasch.update(str(groesse).encode("ascii"))
    return {"art": art, "groesse_byte": groesse, "summe": hasch.hexdigest()}


def _modellstand(gespeichert: dict, jetzt: dict, angabe=None) -> tuple[str, str]:
    """Vergleicht zwei Fingerabdrücke und sagt, was daraus folgt — als Satz.

    ``angabe`` ist der Modellpfad, wie er in der Mappe steht. Trägt er den Platzhalter
    ``<nutzer>``, hilft Warten nicht: Der Weg ist weg, und der Satz sagt, was zu tun ist (A1302).
    """
    if jetzt["groesse_byte"] is None and NUTZER_ERSATZ in str(angabe or ""):
        return (MODELL_FEHLT,
                "Das Modell im Ordner eines anderen Benutzers, dessen Name nicht in der Mappe "
                "steht, liegt nicht mehr dort oder wurde geändert, oder es lässt sich so nicht "
                "finden: Bitte das Modell neu wählen (am Modell-Knoten «Andere Datei …»), am "
                "sichersten als Kopie in einem eigenen Ordner; alles andere in der Mappe "
                "bleibt gültig.")
    if jetzt["groesse_byte"] is None:
        return (MODELL_FEHLT,
                "An diesem Pfad liegt keine Datei mehr. Das Projekt bleibt offen — was "
                "darin steht, ist weiterhin gültig; es lässt sich nur nichts Neues daraus "
                "rechnen, bis das Modell wieder da ist.")
    if jetzt["summe"] is None or gespeichert.get("summe") is None:
        return (MODELL_NICHT_PRUEFBAR,
                "Ob das Modell noch dasselbe ist, liess sich nicht feststellen — die "
                "Datei ist da, aber nicht lesbar. Das ist weder ein Ja noch ein Nein.")
    if jetzt["summe"] == gespeichert["summe"]:
        return (MODELL_UNVERAENDERT, "Das Modell ist dasselbe wie beim letzten Öffnen.")

    # WARUM HIER DIE ART DAZUGEHOERT: Bei «anfang_und_ende» ist ein Unterschied ein
    # sicherer Befund, eine Gleichheit aber nur ein starker Hinweis. Die Meldung sagt das,
    # statt eine Sicherheit zu behaupten, die die Methode nicht hergibt.
    return (MODELL_VERAENDERT,
            # KEIN MARKDOWN IM SATZ (Rundgang 23.09.2026): Die Fläche zeigt ihn als Text,
            # und dort standen die Sternchen wörtlich da.
            "Das Modell hat sich seit dem letzten Öffnen geändert. Es wird nichts neu "
            "gerechnet und nichts verworfen. Was bisher gemessen wurde, gehört zum alten "
            "Stand — und gilt dafür weiter. Wer den neuen Stand beurteilt haben will, "
            "rechnet neu; wer den alten vergleichen will, hat ihn noch.")


#: So heisst beim Ersetzen, was am Ort der neuen glb lag, bis gespeichert ist. Dahinter stehen die
#: Nummer seiner Fassung und das Zeichen der Laufsperre, unter der ersetzt wird:
#: ``.modell-vorig-f2-0a1b2c3d.glb`` (:func:`arbeitsgang.ersetze_modell`, A1445).
VORIGE_GLB = ".modell-vorig"


#: Was von Hand in der Projektdatei stand und niemand lesen kann, steht nach dem Speichern hier (A1553).
BESCHAEDIGT = "beschaedigt"
SATZ_BESCHAEDIGT = ("Was die Projektdatei zum Modell festhält, fehlt oder ist beschädigt. Ob es noch dasselbe ist, "
                    "ist nicht geprüft. Nächster Schritt: am Modell-Knoten «Andere Datei …» wählen und das Modell "
                    "neu laden. Bilder und Skizzen bleiben.")


def pfad_brauchbar(wert) -> bool:
    """Ob sich mit ``wert`` eine Datei suchen lässt: ein Text ohne Nullzeichen, den das Dateisystem schreiben kann."""
    if not isinstance(wert, str) or "\x00" in wert:
        return False
    try:
        os.fsencode(wert)
    except ValueError:                        # ein halbes Schriftzeichen
        return False
    return True


#: So beginnt der Satz zu einem beschädigten Feld (A1630). Er steht bei den Hinweisen zum Modell und wird nie
#: mitgespeichert: Er wird beim Öffnen aus :data:`BESCHAEDIGT` neu gebildet.
FELD_ANFANG = "In der Projektdatei ist das Feld «"
#: Feld → (Block, in dem es steht, erwartete Form, was deswegen fehlt).
_FELDER = {
    "einstellungen": (None, dict, "Es gelten die Vorgaben."),
    "bilder": (None, list, "Die betroffenen Bilder und ihre Urteile fehlen hier; die Dateien bleiben im Ordner."),
    "skizzen": (None, list, "Die betroffenen Skizzen fehlen hier; die Dateien bleiben im Ordner."),
    "modell_fassungen": (None, list, "Angaben zu früheren Fassungen des Modells fehlen."),
    "import.hinweise": ("import", list, "Die Hinweise vom Laden des Modells fehlen."),
    "modell.einlass": ("modell", dict, "Die Angaben zur Prüfung beim Laden fehlen."),
}
#: Die Form jedes Eintrags in diesen Listen.
_EINTRAEGE = {"bilder": dict, "skizzen": dict, "modell_fassungen": dict, "import.hinweise": str}


def _felder_ohne_beschaedigtes(projekt: dict, weg: dict) -> None:
    """Die übrigen Felder (A1630): Was nicht die Form hat, kommt weg, heile Einträge bleiben."""
    for name, (in_block, form, _) in _FELDER.items():
        block = projekt.get(in_block) if in_block else projekt
        feld = name.rpartition(".")[2]
        wert = block.get(feld) if isinstance(block, dict) else None
        if wert is None:
            continue
        if not isinstance(wert, form):
            weg[name] = block.pop(feld)
        elif name in _EINTRAEGE:
            weg.update({f"{name}[{i}]": e for i, e in enumerate(wert) if not isinstance(e, _EINTRAEGE[name])})
            block[feld] = [e for e in wert if isinstance(e, _EINTRAEGE[name])]
    for i, fassung in enumerate(projekt.get("modell_fassungen") or []):
        if fassung.get("pfad") is not None and not pfad_brauchbar(fassung["pfad"]):
            weg[f"modell_fassungen[{i}].pfad"] = fassung.pop("pfad")


#: Je beschädigtem Feld, was nach dem Weglegen dastand, oder :data:`FELD_HEIL`.
FELDSTAND = "beschaedigt_stand"
FELD_HEIL = "heil"


def _feldname(schluessel) -> str:
    """``bilder[2] (2)`` → ``bilder``."""
    return str(schluessel).partition("[")[0].partition(" ")[0]


def _feldzeichen(projekt: dict, name: str) -> str:
    in_block = _FELDER[name][0]
    block = projekt.get(in_block) if in_block else projekt
    wert = block.get(name.rpartition(".")[2]) if isinstance(block, dict) else None
    # Leer ist wie fehlend: Ein Feld, das jemand nur angelegt hat, ist nicht neu gewählt. Bei den Hinweisen
    # zum Modell ist die leere Liste dagegen das Ergebnis eines neuen Ladens.
    if wert is None or (not wert and name != "import.hinweise"):
        return ""
    return hashlib.sha256(json.dumps(wert, sort_keys=True, default=str).encode("ascii")).hexdigest()[:16]


def _nenne_beschaedigtes(projekt: dict) -> None:
    """Je beschädigtem Feld ein Satz bei den Hinweisen zum Modell."""
    weggelegt = projekt.get(BESCHAEDIGT)
    if not isinstance(weggelegt, dict):
        return
    betroffen = {_feldname(k) for k in weggelegt}
    stand = projekt.get(FELDSTAND)
    stand = dict(stand) if isinstance(stand, dict) else {}
    namen = []
    for n in _FELDER:
        if n not in betroffen:
            continue
        # EIN SATZ, DER GEHEN KANN (A1630): Er gilt, solange am Feld nichts Neues steht. Was dastand, als er
        # zuerst gesagt wurde, ist gemerkt; steht dort etwas anderes, ist das Feld neu gewählt oder geladen.
        jetzt = _feldzeichen(projekt, n)
        if stand.setdefault(n, jetzt) == jetzt:
            namen.append(n)
        else:
            stand[n] = FELD_HEIL
    if stand:
        projekt[FELDSTAND] = stand
    if namen:
        einfuhr = projekt.get("import") or {}                  # null zählt wie fehlend
        projekt["import"] = einfuhr
        einfuhr["hinweise"] = [*(einfuhr.get("hinweise") or []),
                               *(f"{FELD_ANFANG}{n}» beschädigt. {_FELDER[n][2]}" for n in namen)]


def _ohne_feldsaetze(projekt: dict) -> dict:
    einfuhr = projekt.get("import")
    if not isinstance(einfuhr, dict) or not isinstance(einfuhr.get("hinweise"), list):
        return projekt
    bleibt = [h for h in einfuhr["hinweise"] if not (isinstance(h, str) and h.startswith((FELD_ANFANG, KOPIE_ANFANG)))]
    weg = projekt.get(BESCHAEDIGT)
    if not bleibt and einfuhr["hinweise"] and isinstance(weg, dict) and any(_feldname(k) == "import.hinweise" for k in weg):
        # WAR DIE LISTE SELBST VERBOGEN, fehlt sie nach dem Weglegen. Eine leere gäbe sich als neu geladen aus.
        return {**projekt, "import": {n: w for n, w in einfuhr.items() if n != "hinweise"}}
    return {**projekt, "import": {**einfuhr, "hinweise": bleibt}}


def _kopienamen(ziel: Path):
    for nummer in range(1, 1000):
        yield ziel.with_name(f"{ziel.name}.vorher" + (f"-{nummer}" if nummer > 1 else ""))


def _projektdatei_fuehrt_hinaus(ziel: Path) -> bool:
    """Ob die Projektdatei eine Verknüpfung auf etwas ausserhalb der Mappe ist."""
    try:
        return ziel.is_symlink() and not ziel.resolve().is_relative_to(ziel.parent.resolve())
    except (OSError, RuntimeError):
        return True


def _lege_kopie_an(kopie: Path, roh: bytes, rechte: int) -> None:
    """Erst unter vorläufigem Namen: Den Namen der Kopie bekommt nur, was ganz ist (A1712)."""
    fd, temp = tempfile.mkstemp(dir=str(kopie.parent), prefix=f".{kopie.name}-", suffix=".teil")
    try:
        with os.fdopen(fd, "wb") as datei:
            datei.write(roh)
            datei.flush()
            os.fsync(datei.fileno())
        os.chmod(temp, rechte)
        try:
            os.link(temp, kopie)                              # überschreibt nie, was schon da ist
        except FileExistsError:
            raise
        except OSError:                                       # Dateisystem ohne harte Verknüpfungen
            os.replace(temp, kopie)
    finally:
        Path(temp).unlink(missing_ok=True)


def _sichere_vor_dem_schreiben(ziel: Path) -> None:
    """Trägt die Datei auf der Platte Beschädigtes, liegt vor dem Überschreiben eine Kopie daneben (A1630).

    Die Kopie ist ganz oder gar nicht da und nie weiter lesbar als für das eigene Konto (A1712). Eine
    Verknüpfung zählt nie als Kopie.
    """
    if _projektdatei_fuehrt_hinaus(ziel):
        return                                               # nichts von aussen mitnehmen; dort bleibt es, wie es ist
    try:
        roh = ziel.read_bytes()
        alt = json.loads(roh)
        beschaedigt = _ohne_beschaedigtes(alt)
    except (OSError, ValueError, AttributeError):
        return                                               # keine Mappe: dann gibt es nichts zu retten
    if not beschaedigt:
        return
    try:
        rechte = stat.S_IMODE(ziel.stat().st_mode) & 0o600
        for kopie in _kopienamen(ziel):
            if os.path.lexists(kopie):
                if not kopie.is_symlink() and kopie.is_file() and kopie.read_bytes() == roh:
                    if stat.S_IMODE(kopie.stat().st_mode) & ~rechte:
                        os.chmod(kopie, rechte)
                    return
                continue
            try:
                _lege_kopie_an(kopie, roh, rechte)
                return
            except FileExistsError:
                continue
    except OSError as fehler:
        raise ProjektError("Die Kopie der beschädigten Projektdatei liess sich nicht schreiben (Platz oder "
                           "Rechte). Gespeichert wurde nichts, die Projektdatei ist unverändert.") from fehler
    raise ProjektError("Vor dem Speichern liess sich keine Kopie der beschädigten Projektdatei anlegen.")


#: So beginnen die Sätze zu dem, was beim Kopieren ausgelassen wird. Nie mitgespeichert.
KOPIE_ANFANG = "Zur Kopie der Projektdatei: "


def _nenne_ausgelassenes(projekt: dict, ziel: Path) -> None:
    if not projekt.get(BESCHAEDIGT):
        return
    saetze = []
    if _projektdatei_fuehrt_hinaus(ziel):
        saetze.append(f"{KOPIE_ANFANG}{ziel.name} ist eine Verknüpfung aus der Mappe hinaus. Beim Speichern "
                      "entsteht keine Kopie; die Datei am anderen Ort bleibt, wie sie ist.")
    for kopie in _kopienamen(ziel):
        if not os.path.lexists(kopie):
            break
        if kopie.is_symlink():
            saetze.append(f"{KOPIE_ANFANG}{kopie.name} ist eine Verknüpfung. Sie wird ausgelassen und zählt "
                          "nicht als Kopie.")
    if saetze:
        einfuhr = projekt.get("import") or {}
        projekt["import"] = einfuhr
        einfuhr["hinweise"] = [*(einfuhr.get("hinweise") or []), *saetze]


def _ohne_beschaedigtes(projekt: dict) -> bool:
    """Was in ``modell`` und ``import`` nicht die Form hat, gilt als fehlend (A1553).

    Nur im Speicher: Die Datei bleibt beim Öffnen, wie sie ist. Weggelegtes steht unter :data:`BESCHAEDIGT`,
    damit ein späteres Speichern nichts davon löscht.
    """
    weg = {}

    def lege_weg(block, name, schluessel):
        weg[name] = block.pop(schluessel)

    for name, feld in (("modell", "pfad"), ("import", "glb")):
        block = projekt.get(name)
        if block is not None and not isinstance(block, dict):
            lege_weg(projekt, name, name)
            projekt[name] = {}
        elif block and block.get(feld) is not None and not pfad_brauchbar(block[feld]):
            lege_weg(block, f"{name}.{feld}", feld)
    modell = projekt.get("modell") or {}
    abdruck = modell.get("abdruck")
    if abdruck is not None and not isinstance(abdruck, dict):
        lege_weg(modell, "modell.abdruck", "abdruck")
    _felder_ohne_beschaedigtes(projekt, weg)
    if weg:
        frueher = projekt.get(BESCHAEDIGT)
        if frueher is not None and not isinstance(frueher, dict):
            frueher = {"vorher": frueher}
        alles = dict(frueher or {})
        for name, wert in weg.items():
            stelle, nummer = name, 1
            while stelle in alles and alles[stelle] != wert:  # der erste Schaden bleibt stehen
                nummer += 1
                stelle = f"{name} ({nummer})"
            alles[stelle] = wert
        projekt[BESCHAEDIGT] = alles
        stand = projekt.get(FELDSTAND)
        if isinstance(stand, dict):                           # neu beschädigt: Der Satz gilt wieder
            for name in weg:
                stand.pop(_feldname(name), None)
    return bool(weg)


def _angabe_fehlt(projekt: dict) -> bool:
    """Fehlt, woran sich das Modell der Mappe wiedererkennen lässt, oder wurde etwas davon weggelegt?"""
    modell = projekt.get("modell") or {}
    if not modell.get("pfad") or not (modell.get("abdruck") or {}).get("summe"):
        return True
    # NACH DEM SPEICHERN ist der Import leer: Das soll weiter zu sehen sein, bis neu geladen ist.
    weggelegt = projekt.get(BESCHAEDIGT)
    return (isinstance(weggelegt, dict) and any(str(k).partition(" ")[0] in ("import", "import.glb") for k in weggelegt)
            and not (projekt.get("import") or {}).get("glb"))


def _ersetzen_brach_ab(projekt: dict, wurzel: Path) -> bool:
    """Liegt am Ort der glb eine neue, die nie gespeichert wurde? (A1445)

    Dann wartet die alte daneben, mit der Nummer der Fassung, die noch in der Mappe steht. Ein
    Rest allein genügt nicht: Ist die glb der Mappe dieselbe, fehlt ihr nichts. Und ein Ersetzen,
    das gerade läuft, ist nicht abgebrochen: Es hält noch die Laufsperre, deren Zeichen im Namen steht.
    """
    glb = (projekt.get("import") or {}).get("glb")
    try:
        reste = list(wurzel.glob(f"{VORIGE_GLB}-f{modellfassung(projekt)}*.glb")) if glb else []
        reste = [r for r in reste if re.fullmatch(r"-f\d+(-[0-9a-f]+)?\.glb", r.name[len(VORIGE_GLB):])]
        if not reste:
            return False
        glb, ziel = loese_pfad(glb, wurzel), wurzel / "modell.glb"
        if glb.name != ziel.name or glb.parent.resolve() != ziel.parent.resolve():
            return False
        filecmp.clear_cache()
        if ziel.is_file() and any(filecmp.cmp(rest, ziel, shallow=False) for rest in reste):
            return False
        from aiimaging.arbeitsgang import ersetzen_laeuft                 # noqa: PLC0415
        # ZULETZT NOCH EINMAL NACHSEHEN: Wer inzwischen fertig wurde, hat zuerst den Rest geräumt
        # und dann die Sperre.
        return not any(ersetzen_laeuft(wurzel, rest) for rest in reste) and any(
            rest.is_file() for rest in reste)
    except OSError:
        return False


def pfad_fuer_die_mappe(pfad, wurzel) -> str:
    """Ein Pfad, wie er **in** der Projektdatei steht — relativ zur Mappe, wo es geht.

    **Der Anlass ist ein Produktfehler, gefunden am 21.09.2026 von Beweis 31.**

    Die Mappe wird beim Speichern von Benutzernamen befreit (Regel 3, dieses Repo ist
    öffentlich). Aus dem Heimatverzeichnis eines Menschen wurde dabei
    ``/home/<nutzer>/…`` — ein Pfad, der **auf nichts mehr zeigt**. (Ein echtes Beispiel
    steht hier nicht: Der Wächter zu Regel 3 hat genau diese Zeile beim ersten Lauf
    gemeldet, und er hatte recht.) Beim
    nächsten Öffnen meldete jedes Projekt ``modell fehlt``, und ``rechne`` verweigerte die
    Arbeit mit «keine umgewandelte Geometrie».

    **Aufgefallen ist es nie**, weil jede Probe unter ``tmp_path`` läuft — und der liegt
    unter ``/tmp`` und trägt keinen Benutzernamen.

        *Zum dritten Mal in diesem Projekt sass der Fehler genau zwischen der Attrappe und
        der echten Datei.*

    **Die Lösung ist keine Ausnahme von Regel 3, sondern der bessere Pfad.** Relativ zur
    Mappe enthält er keinen Benutzernamen — und die Mappe wird nebenbei **umziehbar**:
    Wer sie auf einen Stick kopiert, nimmt das Modell mit, und die Angabe stimmt weiter.

    **Der zweite Befund, 23.09.2026, von der HomeStation (``auf-20260922-139``).** Die
    Annahme «relativ enthält keinen Namen» galt nur, solange Mappe und Modell im selben
    Baum liegen. Liegt die Mappe **ausserhalb** des Heimatordners (Datenlaufwerk,
    ``/tmp``) und das Modell **darin**, führt der relative Weg nach oben und wieder
    hinunter durch ``/home/<name>/`` — die Säuberung machte daraus ``<nutzer>``, und
    ``arbeitsgang.rechne`` brach ab mit «An diesem Pfad liegt keine Datei mehr». Die
    Gegenprobe drüben: dieselbe Mappe im Heimatordner rechnete durch. Die Proben sahen
    es wieder nicht, aus demselben Grund wie oben: ``tmp_path`` hat keinen Heimatordner
    im Weg.

    **Darum gibt es seither drei Formen, und die Wahl folgt dem Ort, nicht dem Zufall:**

    1. **Relativ zur Mappe** — der Vorzug, weil die Mappe damit umziehbar bleibt. Immer,
       wenn das Ziel **in** der Mappe liegt (Bilder, glb, Skizzen: die Fläche kennt sie
       nur so), und immer, wenn Mappe und Ziel **auf derselben Seite** des
       Heimatordners liegen (beide darin oder das Ziel ausserhalb). Dann steigt der Weg
       nie durch den Ordner mit dem Namen.
    2. **Heimrelativ, ``~/…``** — genau dann, wenn das Ziel im Heimatordner liegt und
       die Mappe nicht. Das ist der Fall, in dem der relative Weg den Namen tragen
       müsste. ``~`` nennt keinen Namen (Regel 3 bleibt erfüllt, ohne dass gesäubert
       werden muss), und :func:`loese_pfad` setzt beim Lesen das Heimatverzeichnis
       **dieses** Rechners ein. Der Preis: Umziehen mit der Mappe tut das Modell dann
       nicht mit — aber es lag auch vorher nicht neben ihr.
    3. **Absolut** — nur, wo keine der beiden trägt (ein anderes Laufwerk unter
       Windows, das Modell nicht im Heimatordner). Führt er durch den Ordner eines
       Benutzers, greift die Säuberung wie bisher, und das Projekt meldet beim Öffnen
       ehrlich, dass es das Modell nicht findet. Ein **geteilter** Ordner unter ``/home``
       oder ``/Users`` bleibt seit A1302 stehen, siehe :func:`_saeubere_modellpfad`.

    Ohne feststellbares Heimatverzeichnis (``Path.home`` scheitert) gilt die bisherige
    Regel — relativ, sonst absolut.
    """
    pfad, wurzel = Path(pfad), Path(wurzel)
    heimrelativ = _heimrelativ(pfad, wurzel)
    if heimrelativ is not None:
        return heimrelativ
    try:
        return str(_relativ(pfad, wurzel))
    except ValueError:
        # KEIN GEMEINSAMER STAMM — etwa ein anderes Laufwerk. Dann absolut, und die
        # Saeuberung macht daraus einen Pfad, der nicht mehr traegt. Das ist unschoen und
        # ehrlich: Beim Oeffnen steht «Modell fehlt», und das stimmt dann auch.
        return str(pfad)


#: Womit ein **heimrelativer** Pfad in der Mappe beginnt. Siehe :func:`pfad_fuer_die_mappe`.
HEIM_ANFANG = "~/"


def _heimrelativ(pfad: Path, wurzel: Path) -> str | None:
    """``"~/…"``, wenn der relative Weg durch den Heimatordner führen würde — sonst ``None``.

    ``None`` heisst hier **nicht zuständig** (die anderen beiden Formen tragen), nicht
    «geht nicht». Siehe :func:`pfad_fuer_die_mappe`, Befund vom 23.09.2026.
    """
    try:
        heim = Path.home().resolve()
    except (RuntimeError, KeyError, OSError):
        # KEIN HEIMATVERZEICHNIS FESTSTELLBAR — dann kann es auch nicht im Weg liegen,
        # und der bisherige Weg gilt.
        return None
    ziel, mappe = pfad.resolve(), wurzel.resolve()
    if not ziel.is_relative_to(heim):
        return None           # das Ziel liegt nicht im Heimatordner
    if ziel.is_relative_to(mappe):
        return None           # in der Mappe: immer relativ (die Fläche kennt nur das)
    if mappe.is_relative_to(heim):
        return None           # beide im Heimatordner: relativ, umziehbar, ohne Namen
    rest = ziel.relative_to(heim).as_posix()
    return "~" if rest == "." else HEIM_ANFANG + rest


def _relativ(pfad: Path, wurzel: Path) -> Path:
    """``pfad`` relativ zu ``wurzel`` — auch nach oben (``..``).

    ``Path.relative_to`` kann nur nach unten. Eine Modelldatei liegt aber fast immer
    **neben** der Mappe und nicht darin, und genau dieser Fall ist der häufige.
    """
    import os
    return Path(os.path.relpath(pfad.resolve(), wurzel.resolve()))


def loese_pfad(gespeichert, wurzel):
    """Aus der Angabe in der Mappe wieder einen Pfad auf dieser Platte machen.

    Führt der Weg durch den Ordner einer anderen Person, steht dort ``<nutzer>``. Dann sucht
    :func:`_suche_verborgen` die Datei; findet sie keine, zeigt der Pfad auf nichts, und die Mappe sagt, dass das Modell neu zu wählen ist (A1358).
    """
    if NUTZER_ERSATZ in str(gespeichert or ""):
        gefunden = _suche_verborgen(str(gespeichert), Path(wurzel))
        if gefunden is not None:
            return gefunden
    return _roher_pfad(gespeichert, wurzel)


def ziel_in_der_mappe(ordner: Path, name: str) -> Path | None:
    """Wohin der Name führt, Verknüpfungen aufgelöst, oder ``None``: hinaus aus der Mappe.

    **Der eine Prüfweg für alles, was die Mappe beim Namen nennt** (A1528, A1541): Liste, Paket,
    Öffnen, Bericht und Skizze.

    **Ausserhalb wird nicht nachgesehen, auch nicht, ob es dort etwas gibt.** ``Path.resolve``
    täte das: Es folgt jedem Weg und fragt erst danach, wo er endet.

    Raises:
        OSError, ValueError: Das Dateisystem nimmt den Namen nicht an, oder dort liegt nichts.
    """
    wurzel, genannt = ordner.resolve(), Path(os.path.abspath(ordner))
    hier, offen, verweise = wurzel, list(reversed(Path(name).parts)), 0
    while offen:
        teil = offen.pop()
        if teil == "..":
            hier = hier.parent
            continue
        hier = hier / teil                       # ein ganzer Pfad beginnt von selbst von vorn
        if hier == genannt:
            hier = wurzel
        if wurzel not in hier.parents:
            continue
        try:
            verweis = _ist_verweis(hier.lstat())
        except FileNotFoundError:                # ist der ganze Name zu lang, sagt es das System hier
            if ".." not in offen:
                hier.joinpath(*reversed(offen)).lstat()
            raise
        if verweis:
            verweise += 1
            if verweise > 40:
                raise OSError(errno.ELOOP, "Verknüpfungen im Kreis")
            offen += reversed(Path(_verweisziel(hier)).parts)
            hier = hier.parent
    if wurzel not in hier.parents:
        return None
    # HIER IST JEDE VERKNUEPFUNG SCHON VERFOLGT. Kennt das System eine Art, die Python nicht als
    # solche meldet, faellt sie an dieser Stelle auf, bevor etwas gelesen wird.
    echt = hier.resolve()
    return echt if wurzel in echt.parents else None


def _ist_verweis(st) -> bool:
    """Verknüpfung oder Windows-Abzweigung (Junction). Die zweite ist für Python keine Verknüpfung,
    führt aber ebenso hinaus. Eine Datei, die OneDrive erst noch holt, ist keines von beiden."""
    return stat.S_ISLNK(st.st_mode) or getattr(st, "st_reparse_tag", 0) == 0xA0000003


def _verweisziel(pfad) -> str:
    """Wohin eine Verknüpfung zeigt, ohne den Vorsatz, den Windows davorsetzt."""
    ziel = os.readlink(pfad)
    if ziel.startswith("\\\\?\\UNC\\"):                              # ein Netzlaufwerk
        return "\\\\" + ziel[8:]
    return ziel.removeprefix("\\\\?\\")


def datei_in_der_mappe(ordner, name) -> Path | None:
    """Die Datei **in** der Mappe unter diesem Namen, sonst ``None``. Ausserhalb wird nicht nachgesehen.

    **Wer sie liest, öffnet genau diesen Pfad.** :func:`loese_pfad` macht aus demselben Namen einen
    anderen: «~/…» führt dort ins Heim, und für ``<nutzer>`` sucht es draussen (Gegenlesung A1541).
    """
    try:
        ziel = ziel_in_der_mappe(Path(ordner), str(name))
        return ziel if ziel is not None and stat.S_ISREG(ziel.lstat().st_mode) else None
    except (OSError, RuntimeError, ValueError):
        return None


class SchreibtHinaus(ProjektError):
    """In der Mappe liegt eine Verknüpfung hinaus, wo die Visbox schreiben würde (A1586)."""


def _satz_hinaus(name: str) -> str:
    return (f"«{name}» in dieser Mappe ist eine Verknüpfung, die aus der Mappe hinauszeigt. "
            f"Geschrieben wird nur in die Mappe selbst, darum geht es hier nicht weiter. Entferne "
            f"diese Verknüpfung, dann versuche es noch einmal.")


def _satz_unlesbar(name: str) -> str:
    return (f"Der Ordner «{name}» in dieser Mappe lässt sich nicht lesen, darum wird dort nichts "
            f"geschrieben. Prüfe seine Rechte oder benenne ihn um, dann versuche es noch einmal.")


def _fuehrt_hinaus(wurzel: Path, name: str) -> bool:
    """Gefragt wird nach einem Namen **darunter**: So gilt auch die Mappe selbst als drin."""
    try:
        return ziel_in_der_mappe(wurzel, f"{name}/{PROJEKTDATEI}") is None
    except (FileNotFoundError, NotADirectoryError, PermissionError):
        return False                                        # nachgesehen wird nur in der Mappe
    except (OSError, RuntimeError, ValueError):             # im Kreis: im Zweifel hinaus
        return True


def pruefe_schreibwege(wurzel, *namen: str, tief: bool = True, streng: bool = False) -> None:
    """Zeigt einer dieser Ordner oder etwas darin aus der Mappe hinaus? Dann wird nicht geschrieben.

    **Der eine Prüfweg vor dem Schreiben** (A1586). Gesucht wird bis in die Tiefe: Die Ordner eines
    Laufs heissen nach dem Inhalt, eine fremde Mappe kann sie also mitbringen, und Blender schriebe
    durch eine Verknüpfung darin in die Datei dahinter. Verknüpfungen in der Mappe bleiben erlaubt.
    ``tief=False`` sieht nur die genannten Ordner selbst an.

    Ein alter Ordner, der sich nicht lesen lässt, hält den Lauf nicht an: Vor dem Schreiben in ihn
    wird er noch einmal geprüft, und dann ``streng``.

    Raises:
        SchreibtHinaus: mit einem Satz, der den Ordner und den nächsten Schritt nennt.
        ProjektError: ``streng``, und ein Ordner lässt sich nicht lesen.
    """
    wurzel = Path(wurzel)
    offen, gesehen = [str(n) for n in namen], set()
    while offen:
        name = offen.pop()
        try:
            st = (wurzel / name).lstat()
        except (FileNotFoundError, NotADirectoryError):
            continue
        except PermissionError as fehler:
            if streng:
                raise ProjektError(_satz_unlesbar(name)) from fehler
            continue
        if _ist_verweis(st):
            if _fuehrt_hinaus(wurzel, name):
                raise SchreibtHinaus(_satz_hinaus(name))
        elif not stat.S_ISDIR(st.st_mode):
            continue
        if not tief:
            continue
        try:
            echt = (wurzel / name).resolve()                # zeigt hier sicher nicht hinaus
            if echt in gesehen:
                continue
            gesehen.add(echt)
            with os.scandir(echt) as eintraege:
                offen += [f"{name}/{e.name}" for e in eintraege
                          if e.is_symlink() or e.is_dir(follow_symlinks=False)
                          or (os.name == "nt" and _ist_verweis(e.stat(follow_symlinks=False)))]
        except (FileNotFoundError, NotADirectoryError):     # eine Datei, oder eben weggeräumt
            continue
        except PermissionError as fehler:
            if streng:
                raise ProjektError(_satz_unlesbar(name)) from fehler


@contextmanager
def _offener_mappenordner(wurzel: Path, name: str):
    """Den Ordner ``name`` der Mappe Schritt für Schritt öffnen und festhalten; er entsteht, wenn er fehlt.

    Tauscht ihn danach jemand gegen eine Verknüpfung, trifft es uns nicht: Geschrieben wird in den
    Ordner, der offen ist. Unter Windows geht das nicht, dort bleibt es beim Prüfen unmittelbar davor.

    Yields:
        ``(griff, pfad)``; ``griff`` ist unter Windows ``None``.
    """
    from aiimaging import bruecke                                          # noqa: PLC0415

    # GEPRUEFT WIRD MIT DER MAPPE, WIE SIE GENANNT IST: Ist sie über eine Verknüpfung geöffnet, darf ein
    # ganzer Weg darin auch so heissen. Geöffnet wird die aufgelöste.
    wurzel, oben = Path(wurzel), Path(wurzel).resolve()
    if _fuehrt_hinaus(wurzel, name):
        raise SchreibtHinaus(_satz_hinaus(name))
    davor, fehlt = Path(name), ()                    # was es schon gibt, aufgelöst; der Rest entsteht
    while True:
        try:
            echt = ziel_in_der_mappe(wurzel, davor.as_posix())
            if echt is None and _fuehrt_hinaus(wurzel, davor.as_posix()):  # eben getauscht
                raise SchreibtHinaus(_satz_hinaus(name))
            echt = (echt or oben).joinpath(*fehlt)
            break
        except FileNotFoundError:
            davor, fehlt = davor.parent, (davor.name, *fehlt)
    if not bruecke._IM_ORDNER:                                             # Windows
        echt.mkdir(parents=True, exist_ok=True)
        yield None, echt
        return
    griff = os.open(oben, os.O_RDONLY | os.O_DIRECTORY)
    try:
        for teil in echt.relative_to(oben).parts:
            try:
                os.mkdir(teil, dir_fd=griff)
            except FileExistsError:
                pass
            try:
                tiefer = os.open(teil, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=griff)
            except OSError as fehler:
                if fehler.errno in (errno.ELOOP, errno.ENOTDIR):           # eben getauscht
                    raise SchreibtHinaus(_satz_hinaus(name)) from fehler
                raise
            os.close(griff)
            griff = tiefer
        yield griff, echt
    finally:
        os.close(griff)


@contextmanager
def ersetze_in_der_mappe(wurzel, ordner: str, name: str):
    """Eine Datei der Mappe als Ganzes ersetzen: ``with ersetze_in_der_mappe(…) as datei`` (Bytes).

    Liegt am Ziel eine Verknüpfung, nimmt die neue Datei ihren Platz ein; worauf sie zeigte, bleibt heil.
    """
    from aiimaging import bruecke                                          # noqa: PLC0415

    with (_offener_mappenordner(wurzel, ordner) as (griff, pfad),
          bruecke.ersetze_im(griff, pfad, name) as datei):
        yield datei


def loesche_in_der_mappe(wurzel, ordner: str, name: str) -> bool:
    """Eine Datei der Mappe löschen, nie durch eine Verknüpfung. ``True``, wenn es sie gab.

    Ist ``name`` selbst eine Verknüpfung, geht sie, nicht ihr Ziel.
    """
    with _offener_mappenordner(wurzel, ordner) as (griff, pfad):
        try:
            os.unlink(name if griff is not None else pfad / name, dir_fd=griff)
        except FileNotFoundError:
            return False
    return True


def oeffne_zum_anhaengen(wurzel, name: str):
    """Eine Textdatei der Mappe zum Lesen und Anhängen öffnen (wie ``"a+"``), nie eine ausserhalb.

    Raises:
        SchreibtHinaus: Dort steht eine Verknüpfung, die hinauszeigt.
    """
    wurzel = Path(wurzel)
    try:
        ziel = ziel_in_der_mappe(wurzel, name)
        if ziel is None:
            raise SchreibtHinaus(_satz_hinaus(name))
        ort = ziel.relative_to(wurzel.resolve())
    except FileNotFoundError:                               # die erste Zeile legt sie an
        ort = Path(name)
    with _offener_mappenordner(wurzel, ort.parent.as_posix()) as (griff, pfad):
        datei = os.open(ort.name if griff is not None else pfad / ort.name,
                        os.O_RDWR | os.O_CREAT | os.O_APPEND | getattr(os, "O_NOFOLLOW", 0)
                        | getattr(os, "O_BINARY", 0), 0o666, dir_fd=griff)
    return open(datei, "a+", encoding="utf-8", errors="replace")


def lege_arbeitsordner(wurzel, ordner) -> None:
    """Den Ordner eines Rechenschritts anlegen und nachsehen, dass nichts darin hinauszeigt."""
    name = Path(ordner).relative_to(wurzel).as_posix()
    with _offener_mappenordner(wurzel, name):
        pruefe_schreibwege(wurzel, name, streng=True)


#: Unter diesem Namen merkt sich die Mappe, **welche Datei** hinter einem ``<nutzer>`` lag:
#: ``{Weg: Fingerabdruck}``, immer über die **ganze** Datei. Der Fingerabdruck nennt niemanden.
VERBORGENE_WEGE = "verborgene_wege"


#: Dauert das Lesen länger, meldet die Visbox alle so viele Sekunden, wie weit sie ist.
LEBENSZEICHEN_S = 2.0


@lru_cache(maxsize=256)
def _ganzer_abdruck(pfad: str, groesse: int, *_stand) -> str:
    """Die Prüfsumme über die **ganze** Datei, gelesen einmal je Stand der Datei.

    Der übliche Abdruck liest von grossen Dateien nur Anfang und Ende. Das genügt, um eine
    Änderung an einem bekannten Ort zu bemerken, aber nicht, um eine Datei **wiederzuerkennen**:
    Zwei Varianten desselben Gebäudes unterscheiden sich oft nur in der Mitte.

    Raises:
        OSError: Nicht lesbar. Als Ausnahme, damit der Fehlschlag nicht gemerkt wird.
    """
    zuletzt = time.monotonic()

    def melde(gelesen: int) -> None:
        nonlocal zuletzt
        if time.monotonic() - zuletzt >= LEBENSZEICHEN_S:
            zuletzt = time.monotonic()
            # OHNE DEN ORT: Er fuehrt durch den Ordner einer anderen Person.
            logging.getLogger(__name__).warning(
                "Modell wird wiedererkannt: %d von %d MB gelesen", gelesen >> 20, groesse >> 20)

    abdruck = fingerabdruck(pfad, voll_bis_byte=groesse, melde=melde)
    if abdruck["art"] != "voll" or not abdruck["summe"]:
        raise OSError("nicht lesbar oder während des Lesens verändert")
    return abdruck["summe"]


def _erkenne(datei: Path, groesse=None) -> dict | None:
    """Der ganze Abdruck der Datei, oder ``None``. Mit ``groesse`` nur, wenn sie so gross ist."""
    try:
        datei = datei.resolve()             # derselbe Ort auf zwei Wegen wird einmal gelesen
        st = datei.stat()
        if not stat.S_ISREG(st.st_mode) or groesse not in (None, st.st_size):
            return None
        # DIE AENDERUNGSZEIT DES EINTRAGS GEHOERT DAZU: Ein Abgleich stellt die andere zurueck.
        summe = _ganzer_abdruck(str(datei), st.st_size, st.st_mtime_ns, st.st_ctime_ns, st.st_ino)
    except (OSError, RuntimeError):
        return None                         # dort liegt nichts, oder es geht uns nichts an
    return {"art": "voll", "groesse_byte": st.st_size, "summe": summe}


def _verborgene_stelle(teile: list[str]) -> int | None:
    """Wo im Weg der **eine** Ordner steht, nach dem gesucht werden darf, sonst ``None``.

    Nach ``home`` und ``Users`` wird nicht gesucht: Dort galt das Modell schon bisher als
    fehlend, und A1302 hält das fest.
    """
    stellen = [i for i, t in enumerate(teile) if t == NUTZER_ERSATZ]
    if len(stellen) != 1 or teile[0] != "..":
        return None
    stelle, = stellen
    davor, rest = [t for t in teile[:stelle] if t != "."], teile[stelle + 1:]
    return stelle if davor[-1] not in ("home", "Users") and rest and ".." not in rest else None


def _suche_verborgen(text: str, wurzel: Path) -> Path | None:
    """Die eine Datei hinter ``<nutzer>``, wiedererkannt am Fingerabdruck, sonst ``None``.

    Gesucht wird nur in den Ordnern neben der verborgenen Stelle, unter genau demselben
    restlichen Weg. Liegen dort zwei gleiche Dateien, gilt die erste: Ganz gelesen und gleich
    heisst, es ist dasselbe Modell. Etwas anderes als dieses Modell gibt es hier nie zurück.
    """
    teile = _teile(text)
    stelle = _verborgene_stelle(teile)
    if stelle is None:
        return None
    try:
        gesucht = json.loads((wurzel / PROJEKTDATEI).read_text(encoding="utf-8"))[VERBORGENE_WEGE][text]
        if not gesucht["summe"]:
            return None
        oben = wurzel.resolve().joinpath(*teile[:stelle])
        for name in sorted(os.listdir(oben)):
            datei = Path(oben, name, *teile[stelle + 1:])
            if _erkenne(datei, gesucht["groesse_byte"]) == gesucht:
                return datei.resolve()
    except (OSError, RuntimeError, ValueError, KeyError, TypeError, AttributeError):
        pass                                # nichts gemerkt oder von Hand verändert
    return None


def _roher_pfad(gespeichert, wurzel):
    """Die Angabe an der Mappe, am Heim oder an der Wurzel verankert, ohne zu suchen.

    Ein relativer Pfad wird an der Mappe verankert, ein absoluter bleibt, wie er ist.
    Leer bleibt leer — ``""`` ist keine Datei und wird auch nicht zu einer.

    **Ein heimrelativer (``~/…``, seit dem 23.09.2026) wird am Heimatverzeichnis dieses
    Rechners verankert** — siehe :func:`pfad_fuer_die_mappe`. Nur genau diese Form:
    ``~`` allein oder ``~/`` am Anfang. Ein Name wie ``~entwurf.png`` ist ein Dateiname
    in der Mappe und kein Verweis auf das Heim eines Benutzers «entwurf.png» — darum
    hier nicht ``expanduser``, das ihn so läse. Ist kein Heimatverzeichnis feststellbar,
    bleibt der Pfad, wie er steht, und zeigt auf nichts: Beim Öffnen steht dann
    «Modell fehlt», und das stimmt.
    """
    if not gespeichert:
        return Path("")
    text = str(gespeichert)
    if text == "~" or text.startswith(HEIM_ANFANG) or text.startswith("~\\"):
        try:
            heim = Path.home()
        except (RuntimeError, KeyError, OSError):
            return Path(text)
        return heim / text[2:] if len(text) > 1 else heim
    p = Path(gespeichert)
    return p if p.is_absolute() else (Path(wurzel) / p)


def neu(wurzel, modell, *, name: str | None = None, einstellungen: dict | None = None) -> dict:
    """Ein Projekt anlegen — **und dabei einmal auf das Modell sehen.**

    Args:
        wurzel: Der Projektordner. Er wird angelegt, wenn es ihn nicht gibt.
        modell: Die Modelldatei. Sie wird **nicht kopiert**, nur vermerkt.
        name: Anzeigename. Ohne Angabe der Dateiname des Modells.
        einstellungen: Frei belegbar (Backbone, Auflösung, Prompt …). Dieses Modul deutet
            nichts davon — es hält es fest.

    Returns:
        Das Projekt als ``dict``. Es ist **noch nicht geschrieben**; dafür gibt es
        :func:`speichere`.

    Raises:
        ProjektError: Der Ordner lässt sich nicht anlegen, oder dort liegt schon ein
            Projekt. **Ein unbrauchbares Modell wirft nicht** — es steht als Befund im
            Projekt, und zwar mit dem Satz, der am Einlass dafür geschrieben wurde.

    **Warum ein schlechtes Modell hier kein Fehler ist.** Wer ein Projekt anlegt, hat eine
    Absicht; ihm die Mappe zu verweigern, weil die Datei nicht taugt, nimmt ihm auch die
    Stelle, an der die Begründung stünde. *Eine Absage ohne Ausweg ist eine halbe
    Auskunft* — hier steht der Ausweg im Projekt selbst.
    """
    wurzel = Path(wurzel)
    modell = Path(modell)
    ziel = wurzel / PROJEKTDATEI
    if ziel.exists():
        raise ProjektError(
            f"In {wurzel} liegt schon ein Projekt. Es zu überschreiben wäre ein "
            f"Datenverlust ohne Rückfrage — zum Weiterarbeiten `oeffne` benutzen.")
    try:
        wurzel.mkdir(parents=True, exist_ok=True)
    except OSError as fehler:
        raise ProjektError(f"Der Projektordner liess sich nicht anlegen: {fehler}") from fehler

    return {
        "schema": SCHEMA,
        "name": name or modell.stem,
        "angelegt": _jetzt(),
        "zuletzt_gespeichert": None,
        # DIE NUMMER DES STANDES — und sie steht hier, weil zwei Geraete dieselbe Mappe
        # oeffnen koennen.
        #
        # Ein iPad und die HomeStation lesen beide dieselbe Datei, arbeiten beide daran
        # und schreiben beide zurueck. Ohne diese Zahl gewinnt schlicht der Letzte, und
        # der andere verliert seine Arbeit, OHNE dass es irgendwo auffiele — dieselbe
        # Bauform wie die zwei gleichzeitigen Laeufe, die am 21.09.2026 einer den anderen
        # ueberschrieben haben, nur eine Ebene hoeher.
        #
        # Die Zahl zaehlt bei jedem Schreiben um eins hoch. Wer speichert, muss von dem
        # Stand kommen, der auf der Platte liegt; sonst wird abgelehnt statt
        # ueberschrieben. Siehe `speichere` und `ProjektKollision`.
        "stand_nr": 1,
        "modell": _modellblock(modell, wurzel),
        "einstellungen": dict(einstellungen or {}),
        "bilder": [],
        # DIE EINGABE DES ENTWURFSMODUS (E23). Sie steht hier von Anfang an leer da und
        # entsteht nicht erst beim ersten Eintrag: Ein Feld, das mal fehlt und mal nicht,
        # zwingt jeden Leser zu einer Fallunterscheidung, die nichts bedeutet.
        "skizzen": [],
        "regel3_ersetzt": 0,
    }


def _modellblock(modell: Path, wurzel: Path) -> dict:
    """Der Eintrag ``modell`` der Mappe — für :func:`neu` und :func:`neue_fassung` derselbe.

    Hier wird **einmal auf das Modell gesehen** (Sichtgang am Einlass); ein Modell, das
    nicht taugt, steht als Befund darin und wirft nicht.
    """
    modell, wurzel = Path(modell), Path(wurzel)
    try:
        befund = einlass.sichte(modell)
    except einlass.EinlassError as fehler:
        # DER SICHTGANG DARF HIER NICHT SCHEITERN LASSEN. Dass er nicht stattfinden
        # konnte, ist eine Auskunft ueber die Umstaende und kein Urteil ueber die Datei.
        befund = {"brauchbar": None, "grund": f"Der Sichtgang war nicht möglich: {fehler}",
                  "format": None, "hochachse": None, "hochachse_steht_fest": None,
                  "hinweise": [], "naechster_schritt": None}
    return {
        # RELATIV ZUR MAPPE, wo es geht, HEIMRELATIV («~/…»), wo der relative Weg
        # durch den Heimatordner fuehren wuerde (Befund 23.09.2026) — siehe
        # `pfad_fuer_die_mappe`. Ein absoluter Pfad ueberlebt die Saeuberung nach
        # Regel 3 nicht, und ein relativer durch /home/<name>/ auch nicht.
        "pfad": pfad_fuer_die_mappe(modell, wurzel),
        "abdruck": fingerabdruck(modell),
        # DER BEFUND VOM EINLASS WANDERT MIT, und das ist mehr als Bequemlichkeit:
        # Er sagt, was ueber Format und Hochachse feststand, ALS das Projekt entstand.
        # Spaeter ist das nicht mehr zu rekonstruieren.
        "einlass": {
            "brauchbar": befund["brauchbar"],
            "grund": befund["grund"],
            "format": befund.get("format"),
            "hochachse": befund.get("hochachse"),
            "hochachse_steht_fest": befund.get("hochachse_steht_fest"),
            "hinweise": list(befund.get("hinweise") or ()),
            "naechster_schritt": befund.get("naechster_schritt"),
        },
    }


def modellfassung(projekt: dict) -> int:
    """Die wievielte Fassung des Modells in dieser Mappe steht — 1, solange nie ersetzt."""
    nummer = (projekt.get("modell") or {}).get("fassung")
    return nummer if isinstance(nummer, int) and nummer >= 1 else 1


def neue_fassung(projekt: dict, wurzel, modell) -> dict:
    """Ein neues Modell **in dieselbe Mappe** vermerken — Owner-Entscheid 90b (14.10.2026).

    Rechnet nichts, wandelt nichts um (das tut :func:`aiimaging.arbeitsgang.ersetze_modell`)
    und schreibt nichts — wie :func:`neu` hält es nur fest. Danach zeigt ``modell`` auf die
    neue Datei, mit eigenem Fingerabdruck und Einlass, und ``modell.fassung`` ist um eins
    höher. Die vorige Fassung kommt nach ``modell_fassungen``, mit dem Zeitpunkt des
    Wechsels und der Zahl der Bilder und Skizzen, die es bis dahin gab.

    **Bilder, Skizzen und Läufe bleiben, wie sie sind** — kein Eintrag wird gelöscht oder
    umgeschrieben. Welche Bilder zum alten Stand gehören, steht in ``modell_fassungen``
    (``bilder_bis_dahin``: die ersten so viele der Liste). *Wer beim Wechsel die alten
    Bilder wegräumt, nimmt den Vergleich, für den man zwei Stände überhaupt hat.*

    Returns:
        Den neuen Eintrag ``modell``.
    """
    alt = dict(projekt.get("modell") or {})
    nummer = modellfassung(projekt)
    verlauf = list(projekt.get("modell_fassungen") or [])
    verlauf.append({
        "fassung": nummer,
        "pfad": alt.get("pfad"),
        "abdruck": alt.get("abdruck"),
        "format": (alt.get("einlass") or {}).get("format"),
        "ersetzt": _jetzt(),
        "bilder_bis_dahin": len(projekt.get("bilder") or []),
        "skizzen_bis_dahin": len(projekt.get("skizzen") or []),
    })
    neu_block = _modellblock(Path(modell), Path(wurzel))
    neu_block["fassung"] = nummer + 1
    projekt["modell"] = neu_block
    projekt["modell_fassungen"] = verlauf
    return neu_block


def _stand_auf_der_platte(ziel: Path):
    """Welche Standnummer in der Datei steht, die gerade dort liegt.

    ``None`` heisst **nicht feststellbar** und nicht «null»: keine Datei, unlesbar, oder
    eine ältere, die diese Zahl noch nicht führt. In allen drei Fällen wird geschrieben —
    eine Mappe, die vor dieser Neuerung entstanden ist, darf nicht plötzlich klemmen.
    """
    try:
        vorhanden = json.loads(ziel.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(vorhanden, dict):
        return None
    nummer = vorhanden.get("stand_nr")
    return nummer if isinstance(nummer, int) else None


def speichere(projekt: dict, wurzel) -> Path:
    """Das Projekt schreiben — atomar, und von Benutzernamen befreit.

    **Atomar**, weil ein halb geschriebenes Projekt schlimmer ist als gar keines: Es sieht
    aus wie eines und lässt sich nicht öffnen. Geschrieben wird darum daneben und dann
    umbenannt — ein Umbenennen im selben Dateisystem ist unteilbar.

    **Von Benutzernamen befreit** (Regel 3), und die Zahl der Ersetzungen steht in der
    Datei: *Eine Säuberung, die nicht sagt, dass sie stattfand, ist von keiner Säuberung
    zu unterscheiden.*

    **Und es wird nachgesehen, ob jemand anderes inzwischen geschrieben hat.** Seit dem
    22.09.2026 trägt jede Mappe eine Standnummer. Liegt auf der Platte eine höhere als die
    des Projekts, aus dem heraus gespeichert werden soll, wirft diese Funktion
    :class:`ProjektKollision` — sie schreibt **nicht**.

    Der Fall ist kein Sonderfall: Sobald ein iPad und die HomeStation dieselbe Mappe
    führen, ist er der Normalfall. Ohne die Prüfung gewänne schlicht der Letzte.

    **Was diese Prüfung NICHT leistet, und das gehört dazu:** Zwischen dem Blick auf die
    Platte und dem Umbenennen liegen Mikrosekunden. Zwei Schreibvorgänge, die in dieses
    Fenster fallen, fängt sie nicht — dafür gibt es die Laufsperre in
    :mod:`aiimaging.arbeitsgang`, die den rechnenden Weg ohnehin abdeckt. Gefangen wird
    der Fall, der in der Praxis vorkommt: zwei Geräte, die Minuten auseinander schreiben.

        *Eine Sperre, die den seltenen Fall nicht kann, ist trotzdem besser als keine —
        solange sie sagt, welchen sie nicht kann.*

    **Nachgeführt 26.11.2026 (A0837, Befund V5 des externen Audits):** Das Fenster liess
    sich gezielt treffen: Zwei Schreiber, die beide nach dem Blick auf Stand 2 anhielten,
    schrieben beide Stand 3, und der Letzte gewann lautlos. Seither liegen Blick und
    Ersetzen unter einer Sperre auf dem Mappenordner (:func:`_mappen_sperre`): Der zweite
    wartet, sieht danach den neuen Stand und bekommt :class:`ProjektKollision`. Die
    Standnummer des Aufrufers zieht erst nach gelungenem Ersetzen mit. Was die Sperre
    selbst nicht leistet (Windows, Netzlaufwerke), steht bei ihr.

    Returns:
        Der Pfad der geschriebenen Datei.

    Raises:
        ProjektKollision: Auf der Platte liegt ein neuerer Stand.
    """
    if not isinstance(projekt, dict) or projekt.get("schema") != SCHEMA:
        raise ProjektError(
            f"Das ist kein Projekt dieses Formats (erwartet {SCHEMA!r}, war "
            f"{projekt.get('schema') if isinstance(projekt, dict) else type(projekt).__name__!r}).")

    wurzel = Path(wurzel)
    wurzel.mkdir(parents=True, exist_ok=True)
    ziel = wurzel / PROJEKTDATEI

    # BLICK UND ERSETZEN UNTER EINER SPERRE (A0837, Befund V5 des Audits 24.11.2026).
    # Ohne sie blickten zwei Schreiber beide auf Stand 2, schrieben beide Stand 3, und der
    # Letzte gewann lautlos — genau der Fall, gegen den die Standnummer steht.
    with _mappen_sperre(wurzel):
        return _speichere_gesperrt(projekt, wurzel, ziel)


@contextmanager
def _mappen_sperre(wurzel: Path):
    """Exklusiv über Prozesse hinweg: ``flock`` auf dem **Mappenordner** selbst.

    Nicht auf ``projekt.json``: Die Datei wird beim Speichern atomar ersetzt, eine Sperre
    auf ihr hielte am alten Inode fest und nicht am neuen. Und nicht auf einer Nebendatei
    wie ``bruecke.laufzettel_sperre``: In der Mappe liegt nur, was zur Arbeit gehört (die
    Probe «nur die Projektdatei» in ``test_projekt.py``). Eine Mappe, eine Projektdatei,
    eine Sperre.

    **Was sie NICHT leistet:** Ohne ``fcntl`` (Windows) wird nicht gesperrt — dort gilt
    weiter nur der Blick auf die Platte. Und ``flock`` über ein Netzlaufwerk hält nur,
    wenn das Dateisystem es weiterreicht; zwei Geräte über eine Freigabe sind damit nicht
    sicher geschützt, zwei Prozesse auf demselben Rechner schon.
    """
    try:
        import fcntl                       # POSIX: HomeStation und Mac
    except ImportError:                    # pragma: no cover — Windows
        yield
        return
    griff = os.open(str(wurzel), os.O_RDONLY)
    try:
        fcntl.flock(griff, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(griff, fcntl.LOCK_UN)
    finally:
        os.close(griff)


def _speichere_gesperrt(projekt: dict, wurzel: Path, ziel: Path) -> Path:
    """Der Teil von :func:`speichere`, der unter :func:`_mappen_sperre` läuft."""
    # DER BLICK AUF DIE PLATTE, BEVOR GESCHRIEBEN WIRD.
    #
    # Ohne ihn gewinnt der Letzte, und der andere verliert seine Arbeit lautlos. Mit ihm
    # verliert niemand etwas: Wer auf einem ueberholten Stand sitzt, bekommt eine
    # Ablehnung und kann neu oeffnen, seine Aenderung wiederholen und erneut speichern.
    meiner = projekt.get("stand_nr")
    meiner = meiner if isinstance(meiner, int) else 0
    drueben = _stand_auf_der_platte(ziel)
    if drueben is not None and drueben > meiner:
        raise ProjektKollision(
            f"Diese Mappe ist inzwischen weitergeschrieben worden: Auf der Platte liegt "
            f"Stand {drueben}, dieser hier kommt von Stand {meiner}. Gespeichert wird "
            f"NICHT — sonst waere die Arbeit des anderen weg, ohne dass es jemandem "
            f"auffiele. Die Mappe neu oeffnen, die Aenderung darauf wiederholen, dann "
            f"speichern."
        )

    # ALTE MAPPEN BEKOMMEN IHREN ABDRUCK BEIM NAECHSTEN SPEICHERN (A0004) — nur, wenn keiner
    # da ist; ein vorhandener bleibt, sonst gaelte eine von Hand ersetzte glb ab hier als echt.
    glb_abdruck_nachtragen(projekt, wurzel)
    _sichere_vor_dem_schreiben(ziel)
    gesaeubert, ersetzt = _saeubere_mappe(_ohne_feldsaetze(projekt), wurzel, ziel)
    gesaeubert["zuletzt_gespeichert"] = _jetzt()
    gesaeubert["regel3_ersetzt"] = ersetzt
    # HOCHGEZAEHLT WIRD AUF DEM, WAS AUF DER PLATTE LIEGT, nicht auf dem eigenen Stand.
    # Sonst schriebe ein Aufrufer, der zweimal dasselbe Projekt-Woerterbuch speichert,
    # zweimal dieselbe Nummer — und die dritte Partei haelt beide fuer denselben Stand.
    gesaeubert["stand_nr"] = max(meiner, drueben or 0) + 1

    text = json.dumps(gesaeubert, indent=2, ensure_ascii=False) + "\n"
    # EIN HALBES ZEICHEN gibt es in UTF-8 nicht, in JSON nur als «\udXXX». So stand es in der
    # Datei, und so kommt es wieder hinein (A1528): Ein Name darf das Speichern nicht aufhalten.
    text = re.sub("[\ud800-\udfff]", lambda z: f"\\u{ord(z[0]):04x}", text)
    fd, temp = tempfile.mkstemp(dir=str(wurzel), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as datei:
            datei.write(text)
            datei.flush()
            os.fsync(datei.fileno())
        os.replace(temp, ziel)
    except BaseException:
        Path(temp).unlink(missing_ok=True)
        raise
    # WAS IM ARBEITSSPEICHER LIEGT, ZIEHT MIT. Sonst traegt der Aufrufer nach dem
    # Speichern eine alte Nummer und faellt beim naechsten Speichern ueber sich selbst.
    #
    # ERST NACH DEM ERSETZEN (A0837): Stand diese Zeile vor dem Schreiben, trug der
    # Aufrufer nach einem Schreibfehler eine Nummer, die nie auf der Platte lag, und der
    # naechste Versuch zaehlte von ihr aus eine zu weit.
    projekt["stand_nr"] = gesaeubert["stand_nr"]
    return ziel


#: Ordner, die das Betriebssystem selbst für alle Benutzer anlegt (macOS, Windows).
GETEILTE_ORDNER = ("shared", "public")

#: Woran ein Heimordner zu erkennen ist, dessen Konto es auf diesem Rechner nicht gibt: eine
#: alte Platte, ein eingehängtes Windows-Laufwerk, ein gelöschtes Konto.
#: ``Library`` allein zählt nicht: So heisst im Büro auch der Ordner mit Texturen und Bauteilen.
HEIMSPUREN = (".profile", ".bashrc", ".bash_profile", ".bash_history", ".bash_logout", ".zshrc",
              ".zsh_history", ".ssh", ".config", ".cache", "Library/Preferences", "AppData",
              "NTUSER.DAT")

#: Der Ersatz-Besitzer eines Netzlaufwerks: Er heisst «hier unbekannt», nicht «niemand».
ERSATZBESITZER = (65534, 4294967294)
ERSATZNAMEN = ("nobody", "nfsnobody")


def _hat_spur(pfad: Path) -> bool:
    """Gibt es die Spur? Lässt sie sich nicht lesen, gilt sie als da (ein gesperrtes Heim)."""
    try:
        os.lstat(pfad)
    except (FileNotFoundError, NotADirectoryError):
        return False
    except OSError:
        return True
    return True


def _ist_geteilt(ordner: Path, ziel: Path) -> bool | None:
    """Gehört ``ordner`` (der nach ``home`` oder ``Users``) **keinem** Benutzer? (A1302)

    ``True``: geprüft, kein Benutzer. ``False``: der Ordner eines Benutzers. ``None``: kein
    Beleg in die eine oder andere Richtung. Der Aufrufer lässt den Namen nur bei ``True``
    stehen: *Im Zweifel fehlt das Modell, nie die Verschwiegenheit.*

    **Warum nicht einfach «alles ausser dem eigenen Heim».** Dann stünde der Name jedes
    anderen Benutzers dieses Rechners in der Mappe, sobald das Modell bei ihm liegt.
    """
    name = ordner.name.casefold()
    if name in GETEILTE_ORDNER:
        return True
    if name == NUTZER_ERSATZ:
        return False                       # eine Mappe von vorher: Der Name ist schon ersetzt
    try:
        import pwd
    except ImportError:                    # Windows: kein Kontenverzeichnis, also kein Beleg
        return None
    eigene = {os.environ.get(v, "").casefold() for v in ("USER", "LOGNAME", "USERNAME")}
    try:
        eigene.add(Path.home().name.casefold())
    except (RuntimeError, KeyError, OSError):
        pass
    if name in eigene:
        return False
    # DIREKT GEFRAGT UND NICHT NUR AUFGEZAEHLT: Ein Verzeichnisdienst zaehlt seine Konten oft
    # nicht auf, beantwortet aber die Frage nach einem einzelnen.
    for frage in {ordner.name, name}:
        try:
            pwd.getpwnam(frage)
            return False
        except (KeyError, ValueError):
            pass
    for konto in pwd.getpwall():
        heim = Path(konto.pw_dir)
        if konto.pw_name.casefold() == name or heim == ordner:
            return False
        if heim.is_relative_to(ordner) and ziel.is_relative_to(heim):
            return False                   # /home/<firma>/<name>
    try:
        zustand = ordner.stat()
        oben = ordner.parent.stat()
    except OSError:
        return None                        # nicht verbunden oder nicht lesbar
    if any(_hat_spur(ordner / spur) for spur in HEIMSPUREN):
        return False
    try:
        besitzer = pwd.getpwuid(zustand.st_uid)
        if Path(besitzer.pw_dir) == ordner:
            return False
        if zustand.st_uid in ERSATZBESITZER or besitzer.pw_name in ERSATZNAMEN:
            return None
    except KeyError:
        return None                        # Besitzer unbekannt: vielleicht ein geloeschtes Konto
    if ordner.parent in (Path("/home"), Path("/Users")):
        return True                        # hier kennt der Rechner jeden Heimordner
    # ANDERSWO (eingehaengte Platte, Netzlaufwerk) kennt er sie nicht. Dort braucht es einen
    # Beleg: das Bit fuer einen Gruppen- oder Sammelordner. Schreibrecht fuer alle oder root
    # als Besitzer genuegt NICHT, so zeigt ein Netzlaufwerk auch jeden Heimordner.
    if zustand.st_mode & stat.S_ISVTX:
        return True
    # DAS GRUPPEN-BIT ERBT SICH: Traegt es der Ordner darueber, bekommt es jeder neue
    # Heimordner von selbst. Es zaehlt nur, wenn es hier gesetzt wurde und die Gruppe schreibt.
    gesetzt = zustand.st_mode & stat.S_ISGID and not oben.st_mode & stat.S_ISGID
    return True if gesetzt and zustand.st_mode & stat.S_IWGRP else None


def _teile(text: str) -> list[str]:
    """Der Weg in seinen Teilen; unter Windows trennen beide Schrägstriche."""
    return re.split(r"[/\\]", text) if os.name == "nt" else text.split("/")


def _im_eigenen_heim(ordner: Path) -> bool:
    """Liegt ``ordner`` **unter** dem eigenen Heim (nicht das Heim selbst)?

    Ein Dienst läuft oft mit ``HOME=/``: Das ist kein Heim, sonst gehörte ihm jeder Ordner.
    """
    try:
        heim = Path.home()
        return any(h != ordner and ordner.is_relative_to(h) for h in (heim, heim.resolve())
                   if h.name not in ("", "home", "Users"))
    except (RuntimeError, KeyError, OSError):
        return False


#: Ab dieser Nummer gehören Konten Menschen (Linux ab 1000, macOS ab 501). Darunter liegen die
#: des Systems; ihre Ordner («/var/mail», «/var/www») nennen niemanden.
ERSTE_PERSON = 500


def _ist_heim_einer_person(ordner: Path) -> bool:
    """Ist ``ordner`` das Heim eines Menschen, wo immer es liegt? (A1358)

    Für alle Ordner, die **nicht** gleich nach ``home`` oder ``Users`` stehen: ein Heim auf einer
    eigenen Platte, ein Firmenordner (``/home/<firma>/<name>``). Gefragt wird nach dem Ort des
    Heims, nie nach dem Namen allein: «backup» und «mail» sind auch Konten.
    """
    if _im_eigenen_heim(ordner):
        return False
    # NUR DIE STARKEN SPUREN: «.cache» und «.config» legen Werkzeuge auch in einen Projektordner.
    firmenordner = ordner.parent.parent.name in ("home", "Users")
    if firmenordner and any(
            _hat_spur(ordner / spur) for spur in HEIMSPUREN if spur not in (".cache", ".config")):
        return True
    try:
        import pwd
    except ImportError:
        return False
    konten = pwd.getpwall()
    # WER NICHT AUFGEZAEHLT WIRD, antwortet einzeln: nach Namen und nach Besitzer.
    for frage, wert in ((pwd.getpwnam, ordner.name), (pwd.getpwuid, None)):
        try:
            konten.append(frage(ordner.stat().st_uid if wert is None else wert))
        except KeyError:
            if firmenordner and wert is None:
                return True                # Besitzer unbekannt: vielleicht ein gelöschtes Konto
        except (ValueError, OSError):
            pass
    for konto in konten:
        if konto.pw_uid < ERSTE_PERSON or konto.pw_uid in ERSATZBESITZER:
            continue
        heim = Path(konto.pw_dir)
        try:
            if heim != Path("/") and ordner in (heim, heim.resolve()):
                return True
        except (OSError, RuntimeError):
            pass
    return False


def _saeubere_modellpfad(text, wurzel: Path, schon_dort=frozenset(), verborgen=None):
    """Wie :func:`_saeubere`, aber für einen Weg: Jeder Ordner wird für sich geprüft.

    Ein **geteilter** Ordner behält seinen Namen (A1302): Ein Modell in der Büroablage unter
    ``/home/<ablage>/`` galt nach dem Speichern als fehlend, weil die Säuberung jeden Ordner an
    dieser Stelle für einen Benutzer hält. Der Ordner einer **Person** verliert ihn überall
    (A1358), auch im relativen Weg ``../../<name>/`` und im Firmenordner.

    ``schon_dort`` sind die Modellpfade, die bereits in der Datei stehen. Ist die Ablage gerade
    nicht verbunden, lässt sich nichts prüfen; dann bleibt ein **relativer** Weg stehen, denn so
    schreibt ihn nur die Visbox, nachdem sie ihn geprüft hat. Ein voller Pfad kommt von
    anderswo, und ein Ordner, der da ist, wird immer neu geprüft.

    ``verborgen`` ist eine Menge, in die jeder ersetzte Ordner mit vollem Pfad kommt.
    """
    if not isinstance(text, str):
        return _saeubere(text)
    sauber, anzahl = ohne_kennungen(text)
    try:
        wurzel = wurzel.resolve()
        weg = Path(os.path.normpath(wurzel / _roher_pfad(text, wurzel)))
        teile = _teile(text)
        if teile[0] == "~":
            ort, ab = Path.home(), 1
        elif Path(text).is_absolute():
            ort, ab = Path(Path(text).anchor), 1
        else:
            ort, ab = wurzel, 0
    except (OSError, RuntimeError, ValueError, KeyError):
        return sauber, anzahl
    geprueft_dort = text in schon_dort and not os.path.isabs(text)

    def darf_stehen(ordner: Path) -> bool:
        if ordner.name == NUTZER_ERSATZ:
            return False
        if ordner.parent.name not in ("home", "Users"):
            return not _ist_heim_einer_person(ordner)
        urteil = _ist_geteilt(ordner, weg)
        if urteil is None and _im_eigenen_heim(ordner):
            return True                    # «home» in meinem eigenen Heim: mein Ordner
        return bool(urteil or (urteil is None and geprueft_dort and not os.path.exists(ordner)))

    # SCHRITT FUER SCHRITT DURCH DEN TEXT, auch ueber «..» hinweg: Ein Umweg durch ein fremdes
    # Heim nennt dessen Namen, obwohl der Weg am Ende nicht hindurchfuehrt. Verweise sind hier
    # schon aufgeloest (`_relativ`): Zeigt einer zu einem Benutzer, steht dessen Ordner im Text.
    anzahl = 0
    for i in range(ab, len(teile)):
        teil = teile[i]
        if teil in ("", "."):
            continue
        if teil == "..":
            ort = ort.parent
            continue
        ort = ort / teil
        ist_ordner = i < len(teile) - 1 or os.path.isdir(ort)
        if ist_ordner and not darf_stehen(ort):
            # DER GANZE ORDNERNAME, nicht nur sein Anfang: `ohne_kennungen` liest in freiem
            # Text bis zum Leerzeichen und liesse von «Vor Nach» den Nachnamen stehen.
            teile[i], n = NUTZER_ERSATZ, 1
            if verborgen is not None and teil != NUTZER_ERSATZ:
                verborgen.add(ort)
        else:
            teile[i], n = ohne_kennungen(teil)   # ein Windows-Pfad ist hier ein einziger Teil
        anzahl += n
    return ("/".join(teile), anzahl) if anzahl else (text, 0)


def _selber_ort(a, b) -> bool:
    """Nennen zwei Angaben der Mappe denselben Ort? Verglichen wird der Text, ohne «./»."""
    return (isinstance(a, str) and isinstance(b, str)
            and os.path.normpath(a) == os.path.normpath(b))


def _selbe_datei(a, b) -> bool:
    """Gehören zwei Abdrücke zur selben Datei? Ohne Summe: nein, denn das ist kein Beleg."""
    felder = ("art", "groesse_byte", "summe")
    return (isinstance(a, dict) and isinstance(b, dict) and bool(a.get("summe"))
            and all(a.get(k) == b.get(k) for k in felder))


def _modellpfade(projekt: dict):
    """Die Stellen der Mappe, an denen ein Modellpfad steht: ``(Wörterbuch, Schlüssel)``.

    ``import.glb`` gehört dazu: Eine glb wird nicht umgewandelt, sondern durchgereicht, und
    dann ist es derselbe Pfad noch einmal.
    """
    fassungen = projekt.get("modell_fassungen")
    stellen = [(projekt.get("modell"), "pfad"), (projekt.get("import"), "glb")]
    stellen += [(f, "pfad") for f in (fassungen if isinstance(fassungen, list) else [])]
    return [(d, k) for d, k in stellen if isinstance(d, dict) and d.get(k)]


#: In diesen Listen der Mappe steht unter diesen Feldern der Name eines Bildes, nie der Weg zu
#: einem Modell. Die Einstellungen gehören nicht dazu: Ein ``eingangsbild`` dort hat jemand gewählt.
BILDLISTEN = ("bilder", "skizzen", "laeufe")
BILDNAMENFELDER = ("bild", "skizze", "ueber", "eingangsbild")


def _bildnamen(wert) -> set[str]:
    """Alle Bildnamen in ``wert``, in jeder Tiefe (A1528)."""
    namen: set[str] = set()
    if isinstance(wert, (list, tuple)):
        for eintrag in wert:
            namen |= _bildnamen(eintrag)
    elif isinstance(wert, dict):
        for feld, inhalt in wert.items():
            if isinstance(inhalt, str) and feld in BILDNAMENFELDER:
                namen.add(inhalt)
            elif feld == "ergebnis" and "skizze" in wert:       # ein Bildname oder mehrere
                namen |= _bildnamen([{"bild": n} for n in
                                     (inhalt if isinstance(inhalt, (list, tuple)) else [inhalt])])
            else:
                namen |= _bildnamen(inhalt)
    return namen


def _gewaehlte_wege(projekt: dict) -> list[str]:
    """Die relativen Wege zu Dateien, die jemand gewählt hat: Modell, Umgebung, Eingangsbild (A1541)."""
    from aiimaging import kette  # noqa: PLC0415  kette liest ihrerseits diese Datei

    einstellungen = projekt.get("einstellungen")
    einstellungen = einstellungen if isinstance(einstellungen, dict) else {}
    felder = [feld for gruppe in kette.EINGABEDATEIEN.values() for feld in gruppe] + ["eingangsbild"]
    wege = [d[k] for d, k in _modellpfade(projekt)] + [einstellungen.get(feld) for feld in felder]
    return [w for w in wege if isinstance(w, str) and w.startswith("..")]


#: Woran ein Text am Ende eines Wegs als Datei gilt. Alles andere mit Punkt kann ein Kontoname sein.
_DATEIENDUNGEN = frozenset(
    ".pdf .txt .md .doc .docx .xls .xlsx .csv .json .html .zip .png .jpg .jpeg .tif .tiff .gif .svg .webp .heic "
    ".hdr .exr .mp4 .mov .ply .splat .glb .gltf .obj .mtl .fbx .stl .dae .3ds .ifc .3dm .skp .dwg .dxf .rvt "
    ".pln .blend".split())


def _heime_der_konten() -> set[str]:
    """Die Heime der Menschen, die dieses Gerät kennt, nach der Liste der Konten, nicht nach der Platte."""
    try:
        import pwd
    except ImportError:
        return set()
    return {k.pw_dir for k in pwd.getpwall()
            if k.pw_uid >= ERSTE_PERSON and k.pw_uid not in ERSATZBESITZER and k.pw_dir not in ("", "/")}


def _saeubere_freien_weg(text: str, wurzel: Path) -> tuple[str, int]:
    """Den Namen einer Person aus einem Text nehmen, der mit «..» beginnt, **ohne nachzusehen**.

    Was unter ``home`` oder ``Users`` steht, gilt hier immer als Person, und der Ordner darin auch:
    Ob es ein Firmenordner mit Heimen ist (``home/<firma>/<name>``), wüsste nur die Platte. Dazu
    kommen die Heime der Konten dieses Geräts.
    """
    teile, ort, anzahl = _teile(text), wurzel.resolve(), 0
    konten, eben = _heime_der_konten(), None
    for i, teil in enumerate(teile):
        if teil in ("", "."):
            continue
        if teil == "..":
            ort = ort.parent
            continue
        ort = ort / teil
        ist_datei = i == len(teile) - 1 and Path(teil).suffix.lower() in _DATEIENDUNGEN
        person = ort.parent.name in ("home", "Users") or ort.parent == eben or str(ort) in konten
        if person and teil != NUTZER_ERSATZ and not ist_datei and not _im_eigenen_heim(ort):
            if ort.parent != eben:
                eben = ort
            teile[i], n = NUTZER_ERSATZ, 1
        else:
            teile[i], n = ohne_kennungen(teil)
        anzahl += n
    return ("/".join(teile), anzahl) if anzahl else (text, 0)


def _saeubere_mappe(projekt: dict, wurzel: Path, ziel: Path) -> tuple[dict, int]:
    """Die ganze Mappe säubern: jede Zeichenkette, die Modellpfade für sich.

    Zuerst werden alle Wege gelesen, dann wird ersetzt: Der Ordner einer Person, der in **einem**
    Weg erkannt ist, verschwindet auch aus jedem anderen Text (A1358).

    **Ein Bildname ist kein Weg** (A1528): Er gilt nur in der Mappe, also wird ihm nie
    nachgegangen, auch nicht mit «..» am Anfang. Sonst läse das Speichern die fremde Datei und
    legte ihre Prüfsumme in die Mappe. Steht er schon in der Datei, bleibt er, wie er ist.

    **Freier Text auch nicht** (A1541). Als Weg gelten nur die Modellpfade und die Einstellungen,
    die eine Datei nennen (:func:`_gewaehlte_wege`). Titel, Bemerkung oder Prompt werden
    gesäubert, ohne auf der Platte nachzusehen.
    """
    bildnamen = _bildnamen([projekt.get(k) for k in BILDLISTEN])
    try:
        alt = json.loads(ziel.read_text(encoding="utf-8"))
        schon_dort = {d[k] for d, k in _modellpfade(alt) if isinstance(d[k], str)}
        gemerkt = alt.get(VERBORGENE_WEGE)
        bild_dort = _bildnamen([alt.get(k) for k in BILDLISTEN])
    except (OSError, ValueError, AttributeError):
        schon_dort, gemerkt, bild_dort = set(), None, set()
    gemerkt = gemerkt if isinstance(gemerkt, dict) else {}
    projekt = {k: v for k, v in projekt.items() if k != VERBORGENE_WEGE}
    verborgen: set[Path] = set()
    wege: dict[str, dict | None] = {}      # Text → Abdruck der Datei dahinter, soweit bekannt
    modell = projekt["modell"] if isinstance(projekt.get("modell"), dict) else {}

    def weg(text, dort=frozenset(), bekannt=None):
        # DERSELBE TEXT WIE DER WEG DES MODELLS IST DASSELBE MODELL (A1388): Freie Wege tragen
        # keinen eigenen Abdruck. Ohne den des Modells galten sie als zweite Datei.
        if bekannt is None and text == modell.get("pfad"):
            bekannt = modell.get("abdruck")
        neu, n = _saeubere_modellpfad(text, wurzel, dort, verborgen)
        if isinstance(neu, str) and _verborgene_stelle(_teile(neu)) is not None:
            # LIEGT DIE DATEI GERADE NICHT DA, bleibt der alte Abdruck: Sie kann wiederkommen.
            # Eine Mappe von vorher hat keinen; dort hilft der des Modells, wenn er alles deckt.
            abdruck = _erkenne(loese_pfad(text, wurzel)) or gemerkt.get(text) or (
                bekannt if isinstance(bekannt, dict) and bekannt.get("art") == "voll" else None)
            # ZWEI DATEIEN, EIN TEXT (Modell bei der einen, vorige Fassung bei der anderen
            # Person): Der zweite Weg bekommt ein «./», das nichts bedeutet, aber ihn
            # unterscheidet. Sonst zeigte die Fassung auf das Modell, oder keines von beiden.
            while wege.setdefault(neu, abdruck) != abdruck:
                teile = _teile(neu)
                teile.insert(_verborgene_stelle(teile), ".")
                neu = "/".join(teile)
        return neu, n

    def modellweg(text, bekannt, ist_glb):
        # DIE GLB AUCH MIT «./»: So liess A1358 sie zurück, wenn sie beim ersten Speichern fehlte.
        # Aber nur mit Beleg: «./» steht auch für die gleichnamige Datei einer dritten Person.
        if ist_glb and _selber_ort(text, modell.get("pfad")) and _selbe_datei(
                projekt["import"].get("glb_abdruck"), modell.get("abdruck")):
            bekannt = modell.get("abdruck")
        neu, n = weg(text, schon_dort, bekannt)
        if n and isinstance(text, str) and os.path.isabs(text):
            # MAPPE UND MODELL IM SELBEN HEIM (A1388): Der volle Weg nennt die Person, der
            # relative zum selben Ort nicht. Führt auch er durch einen Namen, bleibt es ersetzt.
            try:
                kurz = pfad_fuer_die_mappe(text, wurzel)
            except (OSError, RuntimeError, ValueError):
                return neu, n                  # ein Verweis im Kreis: wie bisher ersetzt
            if not os.path.isabs(kurz) and _saeubere_modellpfad(kurz, wurzel)[1] == 0:
                return kurz, n
        return neu, n

    modelle = [modellweg(d[k], d.get("abdruck"), k == "glb") for d, k in _modellpfade(projekt)]
    gewaehlt = {t: weg(t) for t in _gewaehlte_wege(projekt) if t not in bildnamen}
    ordner = sorted(map(str, verborgen), key=len, reverse=True)
    # NUR AUS «..» BESTEHT DER WEG, wenn die Mappe selbst in diesem Ordner liegt. Er nennt
    # niemanden; ihn zu ersetzen, traf jeden anderen relativen Weg der Mappe (A1388).
    ordner += [o for o in (os.path.relpath(o, wurzel.resolve()) for o in ordner)
               if o.startswith("..") and set(_teile(o)) != {".."}]

    def text(t: str) -> tuple[str, int]:
        n, vorher, frei = 0, t, t not in bildnamen and t not in gewaehlt
        if t in bildnamen:
            if t in bild_dort:
                return t, 0
        elif t in gewaehlt:
            t, n = gewaehlt[t]
        elif t.startswith(".."):
            t, n = _saeubere_freien_weg(t, wurzel)
        for o in ordner:                   # der tiefste zuerst: die Person vor der Firma
            t, m = re.subn(re.escape(o) + r"(?![\w-])",
                           lambda _, o=o: os.path.join(os.path.dirname(o), NUTZER_ERSATZ), t)
            n += m
        # WAS SCHON ERSETZT IST, zaehlt `ohne_kennungen` ein zweites Mal; darum die Differenz.
        t, m = ohne_kennungen(t)
        if frei and t != vorher:
            # EIN FREIER TEXT IST NIE DIESELBE DATEI wie ein gewaehlter Weg: Ungeprueft bekommt er
            # das «./», das ihn unterscheidet. Sonst zeigte er auf das Modell einer anderen Person.
            while t in wege:
                teile = _teile(t)
                teile.insert(_verborgene_stelle(teile), ".")
                t = "/".join(teile)
        return t, max(n, m)

    gesaeubert, ersetzt = _je_text(projekt, text)
    for (d, k), (vorher, _), (neu, n) in zip(_modellpfade(gesaeubert), _modellpfade(projekt), modelle):
        ersetzt += n - _je_text(vorher[k], text)[1]
        d[k] = neu
    wege = {t: abdruck for t, abdruck in wege.items() if abdruck}
    if wege:
        gesaeubert[VERBORGENE_WEGE] = wege
    return gesaeubert, ersetzt


def _saeubere(wert):
    """Rekursiv durch das Projekt, ohne die Wege zu prüfen: nur :func:`ohne_kennungen`."""
    return _je_text(wert, ohne_kennungen)


def _je_text(wert, regel):
    """Rekursiv durch das Projekt — Zeichenketten, Listen, Wörterbücher, auch Schlüssel.

    ``regel`` macht aus einer Zeichenkette ``(neue Zeichenkette, Zahl der Ersetzungen)``.
    """
    if isinstance(wert, str):
        return regel(wert)
    if isinstance(wert, dict):
        neu_dict, gesamt = {}, 0
        for schluessel, inhalt in wert.items():
            s2, ns = _je_text(schluessel, regel) if isinstance(schluessel, str) else (schluessel, 0)
            i2, ni = _je_text(inhalt, regel)
            neu_dict[s2] = i2
            gesamt += ns + ni
        return neu_dict, gesamt
    if isinstance(wert, (list, tuple)):
        neu_liste, gesamt = [], 0
        for eintrag in wert:
            e2, n = _je_text(eintrag, regel)
            neu_liste.append(e2)
            gesamt += n
        return neu_liste, gesamt
    return wert, 0


def satz_kein_projekt(wurzel) -> str:
    """Der Satz für einen Ordner ohne Mappe, mit seinem Namen und **ohne Pfad** (A1354)."""
    return (f"Im Ordner «{Path(wurzel).name}» liegt kein Projekt, die Datei «{PROJEKTDATEI}» "
            f"fehlt. Wurde die Mappe umbenannt oder verschoben, öffne sie an ihrem neuen Ort.")


def satz_unlesbar(wurzel, fehler: BaseException | None = None) -> str:
    """Der Satz für eine Projektdatei, die da ist und sich nicht lesen lässt (A1354).

    Ein ``OSError`` heisst: Rechte oder Platte. Alles andere heisst: Der Inhalt ist beschädigt.
    Dass die Bilder noch da sind, steht nur im Satz, wenn es nachgesehen ist.
    """
    wurzel = Path(wurzel)
    if isinstance(fehler, OSError):
        return (f"Die Projektdatei der Mappe «{wurzel.name}» lässt sich nicht lesen. Prüfe, ob du "
                f"den Ordner öffnen darfst und ob das Laufwerk verbunden ist.")
    bilder = any(p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp") for p in wurzel.rglob("*"))
    return (f"Die Projektdatei der Mappe «{wurzel.name}» ist beschädigt. "
            + ("Deine Bilder liegen noch im Ordner der Mappe, geändert wurde nichts. " if bilder
               else "Geändert wurde nichts. ")
            + f"Hole die Datei «{PROJEKTDATEI}» aus einer Sicherung zurück, oder lege aus deinem "
              f"Modell eine neue Mappe an.")


def oeffne(wurzel) -> dict:
    """Ein Projekt öffnen — **und sagen, ob das Modell noch dasselbe ist.**

    Returns:
        ``{projekt, modell_stand, modell_grund, pfad}``.

        ``modell_stand`` ist einer von :data:`MODELL_UNVERAENDERT`,
        :data:`MODELL_VERAENDERT`, :data:`MODELL_FEHLT`, :data:`MODELL_NICHT_PRUEFBAR`.
        ``modell_grund`` ist ein Satz für einen Menschen.

    Raises:
        ProjektError: Kein Projekt an diesem Ort, unlesbare Datei, oder ein Schema, das
            dieses Programm nicht kennt.

    **Es wird nichts repariert und nichts neu gerechnet.** Ein Projekt, dessen Modell sich
    geändert hat, öffnet sich normal und meldet es. Die bisherigen Messungen bleiben
    stehen — sie gehören zum alten Stand und gelten dafür weiter.

        *Wer beim Öffnen still neu rechnet, nimmt dem Benutzer die Möglichkeit, zwei
        Stände zu vergleichen — und das ist der häufigste Grund, überhaupt zwei zu haben.*
    """
    wurzel = Path(wurzel)
    pfad = wurzel / PROJEKTDATEI
    if not pfad.exists():
        raise ProjektError(satz_kein_projekt(wurzel))
    try:
        projekt = json.loads(pfad.read_text(encoding="utf-8"))
    except (OSError, ValueError) as fehler:
        # WAS PYTHON DAZU SAGT, haengt als Ursache daran; der Server schreibt es ins Protokoll.
        raise ProjektError(satz_unlesbar(wurzel, fehler)) from fehler
    if not isinstance(projekt, dict):
        raise ProjektError(satz_unlesbar(wurzel))

    if not isinstance(projekt, dict) or projekt.get("schema") != SCHEMA:
        raise ProjektError(
            f"Unbekanntes Projektformat: {projekt.get('schema') if isinstance(projekt, dict) else '—'!r}. "
            f"Dieses Programm kennt {SCHEMA!r}. Eine Datei aus einer neueren Fassung wird "
            f"NICHT versuchsweise gelesen: Was dabei fehlt, fiele niemandem auf.")

    _ohne_beschaedigtes(projekt)
    _nenne_beschaedigtes(projekt)
    _nenne_ausgelassenes(projekt, Path(wurzel) / PROJEKTDATEI)
    modell = projekt.get("modell") or {}
    stand, grund = _modellstand(modell.get("abdruck") or {},
                                fingerabdruck(loese_pfad(modell.get("pfad"), wurzel)),
                                modell.get("pfad"))
    # BEI EINER DATEI, DIE FEHLT, ist das der nähere Satz; ohne Weg gibt es keine, die fehlen könnte.
    if _angabe_fehlt(projekt) and (stand != MODELL_FEHLT or not modell.get("pfad")):
        stand, grund = MODELL_NICHT_PRUEFBAR, SATZ_BESCHAEDIGT
    if stand != MODELL_FEHLT and _ersetzen_brach_ab(projekt, wurzel):
        stand, grund = MODELL_VERAENDERT, (
            "Das letzte Ersetzen des Modells ist abgebrochen, bevor es gespeichert war. Bitte die "
            "neue Datei noch einmal laden, oder die bisherige, um bei ihr zu bleiben. Bilder und "
            "Skizzen bleiben und gehören weiter zur bisherigen Fassung.")
    return {"projekt": projekt, "modell_stand": stand, "modell_grund": grund, "pfad": pfad}


def _zahl_oder_none(wert, name: str):
    """Eine Messzahl für die Mappe — eine endliche Zahl oder ``None``, nie etwas Drittes.

    ``True`` ist in Python eine Zahl (``True == 1``) und wäre hier ein Score von 1.0, der
    aussieht wie gemessen. Darum wird ein Wahrheitswert abgewiesen, wie beim Urteil.
    """
    if wert is None:
        return None
    if isinstance(wert, bool) or not isinstance(wert, (int, float)):
        raise ProjektError(
            f"{name} ist eine Zahl oder None (nicht gemessen) — war {wert!r} "
            f"({type(wert).__name__}).")
    if not math.isfinite(float(wert)):
        raise ProjektError(
            f"{name} ist {wert!r} — keine endliche Zahl. Ein solcher Wert ist keine "
            f"Messung; nicht gemessen heisst None.")
    return float(wert)


def vermerke_bild(projekt: dict, *, bild: str, schicht: str, urteil=None,
                  basis: dict | None = None, herkunft: dict | None = None,
                  score=None, schwelle=None, entwurf: bool = False,
                  variantengruppe: dict | None = None, abdruck: dict | None = None) -> dict:
    """Ein erzeugtes Bild ins Projekt eintragen — **samt der Frage, ob es geprüft ist.**

    Args:
        bild: Dateiname des Bildes, relativ zum Projektordner.
        schicht: ``"geometrielayer"`` oder ``"ai-imaging-layer"`` (E20).
        urteil: Das Geometrie-Urteil: ``True``, ``False`` oder ``None``.
            **``None`` heisst NICHT GEMESSEN** und nie «in Ordnung».
        basis: Bei einem Bild der zweiten Stufe das Urteil seiner Unterlage — unter einem
            **anderen** Feldnamen, nie unter ``urteil``.
        herkunft: Womit es entstand (Backbone, Prompt, Startwert, Führung …).
        score, schwelle: **Die Zahl zum Urteil** (Entscheid 16: «Farbe, Wort und Zahl»),
            aus der Prüfung, die das Urteil gefällt hat. ``None`` heisst **nicht
            gemessen** — nie 0. Seit dem 22.09.2026; ältere Einträge führen die Felder
            nicht, und ihr Fehlen heisst dasselbe. **Nur mit einem Urteil:** Eine Zahl
            neben ``urteil=None`` wird abgewiesen — sie läse sich am Bild wie eine
            Messung, die zu keinem Urteil geführt hat. Wer den Wert trotzdem aufheben
            will, legt ihn in die Herkunft.
        entwurf: ``True`` für ein Bild aus einem Entwurfslauf (Entscheid 30: schnell,
            ohne Geometrieprüfung). Ein eigenes Feld, damit eine Anzeige das blaue
            Zeichen «Entwurf — nicht geprüft» von einem gewöhnlichen «nicht gemessen»
            unterscheiden kann, ohne einen Satz zu deuten. Ein Entwurf **mit** Urteil
            wird abgewiesen: Ein Entwurf ist nicht geprüft.
        abdruck: :func:`bild_abdruck` der Datei, die beurteilt wurde, von der Prüfung, die sie las
            (A1369). ``None`` bei einem Urteil ohne Abdruck, zum Beispiel aus einer älteren Mappe.
        variantengruppe: ``{id, art, nummer, von}`` für ein Bild aus einer Variantenreihe
            (Entscheid 32), sonst ``None``.

    Returns:
        Das geänderte Projekt. Es ist **nicht geschrieben** — dafür gibt es
        :func:`speichere`.

    **Warum das Urteil ein Pflichtfeld ist und kein Zusatz.** Ein Eintrag ohne Urteilsfeld
    liest sich später wie «war wohl in Ordnung». Hier steht immer eines da, und wenn nicht
    gemessen wurde, steht das ausdrücklich.
    """
    # `is` UND NICHT `in`, und das ist hier kein Stil, sondern ein gefangener Fehler.
    #
    # In Python gilt `1 == True` und `0 == False`. Ein `urteil not in (True, False, None)`
    # laesst darum die Zahlen 1 und 0 durch — sie landeten als Urteil in der Projektdatei
    # und saehen dort aus wie eine Entscheidung. Gefunden von der eigenen Probe am
    # 21.09.2026, beim ersten Lauf.
    #
    #     *Eine Zahl, die sich als Urteil ausgibt, ist schlimmer als gar keines: Sie
    #     beantwortet die Frage, ohne sie gestellt zu haben.*
    if urteil is not True and urteil is not False and urteil is not None:
        raise ProjektError(
            f"urteil ist True, False oder None (nicht gemessen) — war {urteil!r} "
            f"({type(urteil).__name__}). Eine vierte Möglichkeit gibt es nicht, und eine "
            f"Zahl oder ein Text an dieser Stelle wäre eine Meinung, wo ein Urteil "
            f"stehen muss.")
    if schicht not in ("geometrielayer", "ai-imaging-layer"):
        raise ProjektError(
            f"schicht ist 'geometrielayer' oder 'ai-imaging-layer' — war {schicht!r}.")
    if entwurf is not True and entwurf is not False:
        raise ProjektError(f"entwurf ist True oder False — war {entwurf!r}.")
    if entwurf and urteil is not None:
        # EIN ENTWURF IST NICHT GEPRUEFT (Entscheid 30). Traegt er trotzdem ein Urteil,
        # stuende am Bild zweierlei — das blaue Zeichen und ein gruenes oder rotes.
        raise ProjektError(
            f"Ein Entwurf ist nicht geprüft — ein Urteil ({urteil!r}) dazu wäre eine "
            f"Auskunft, die der Lauf nicht hatte.")
    if variantengruppe is not None and not isinstance(variantengruppe, dict):
        raise ProjektError(
            f"variantengruppe ist ein Wörterbuch {{id, art, nummer, von}} oder None — "
            f"war {type(variantengruppe).__name__}.")
    score = _zahl_oder_none(score, "score")
    schwelle = _zahl_oder_none(schwelle, "schwelle")
    if urteil is None and (score is not None or schwelle is not None):
        # KEINE ZAHL OHNE URTEIL (Befund der Durchsicht D-KERN, 22.09.2026): Eine Pruefung,
        # die gerechnet und nicht geurteilt hat, stand mit ihrem Score am Bild — neben
        # «nicht gemessen» las sich das wie eine Messung. Hier und nicht erst in der
        # Anzeige, damit es in keiner Mappe mehr so steht.
        raise ProjektError(
            f"score/schwelle ({score!r}/{schwelle!r}) ohne Urteil: Eine Zahl neben «nicht "
            f"gemessen» liest sich wie eine Messung. Ohne Urteil stehen beide auf None; "
            f"der gemeldete Wert gehört in die Herkunft.")

    # EINE DATEI, EIN EINTRAG — und das ist eine Entscheidung, keine Aufräumarbeit.
    #
    # **Gemessen am 21.09.2026:** Dreimal «Rechnen» ohne Änderung ergab dreimal denselben
    # Bildnamen in der Liste. Mit eingeschaltetem Zwischenspeicher ist es sogar dieselbe
    # DATEI — der zweite Lauf hat sie gar nicht neu erzeugt.
    #
    #     *Eine Liste von Bildern, in der dieselbe Datei dreimal steht, ist keine Liste
    #     von Bildern — sie ist eine Liste von Klicks.*
    #
    # Die Läufe stehen weiterhin vollständig unter `laeufe`. Was hier geführt wird, ist
    # das Erzeugnis, und das gibt es einmal.
    #
    # **Der neueste Eintrag gewinnt**, denn ein Urteil kann sich ändern, ohne dass sich
    # die Datei ändert: Wer die Schwelle verschiebt, misst dasselbe Bild neu. Die alte
    # Fassung stünde sonst neben der neuen und sähe aus wie ein zweites Bild.
    vorher = None
    for i, alt_eintrag in enumerate(projekt.get("bilder") or []):
        if alt_eintrag.get("bild") == str(bild):
            vorher = i
            break

    eintrag = {
        "bild": str(bild),
        "schicht": schicht,
        # WANN ZUERST, und wann zuletzt. Beide, weil beide etwas sagen: Das erste Mal ist
        # die Herkunft, das letzte Mal die Aktualitaet des Urteils.
        "erzeugt": (projekt["bilder"][vorher]["erzeugt"]
                    if vorher is not None else _jetzt()),
        "zuletzt_vermerkt": _jetzt(),
        # DER EIGENE NAME UEBERLEBT DAS NEURECHNEN (Entscheid 19: «nach der Zeit, ein
        # eigener Name nachtraeglich moeglich»). Derselbe Grund wie bei `erzeugt`: Wer
        # ein Bild benannt hat und es erneut vermerkt bekommt, hat es nicht umbenannt.
        "titel": (projekt["bilder"][vorher].get("titel")
                  if vorher is not None else None),
        # DAS EIGENE URTEIL HEISST `geometrie_bestanden`, das geerbte steht im Block
        # `basis` unter demselben Namen — aber eine Ebene tiefer. Ein geerbtes Urteil ist
        # kein eigenes, und die beiden duerfen nie in DEMSELBEN Feld stehen (E20).
        "geometrie_bestanden": urteil,
        "geometrie_gemessen": urteil is not None,
        # DIE ZAHL ZUM URTEIL, aus derselben Pruefung (22.09.2026). `None` heisst nicht
        # gemessen; eine 0 an dieser Stelle hiesse «gemessen und ganz schlecht».
        "score": score,
        "schwelle": schwelle,
        "entwurf": entwurf,
        "variantengruppe": dict(variantengruppe) if variantengruppe else None,
        "basis": dict(basis) if basis else None,
        "herkunft": dict(herkunft or {}),
    }
    from . import haustreue  # noqa: PLC0415 - erst hier, das Modul braucht sonst niemand in dieser Datei

    # AUCH «UNSICHER» IST EIN BEFUND ZU GENAU DIESER DATEI (A1592), obwohl es kein Urteil trägt.
    if abdruck and (urteil is not None or haustreue.stufe_von(eintrag)):
        # DAS URTEIL GEHÖRT ZU DIESER DATEI (A1369). Kein Abdruck, keine Behauptung: Aus der Datei,
        # die gerade da liegt, wird er nie gebildet, sie kann inzwischen eine andere sein.
        eintrag[BILD_ABDRUCK] = dict(abdruck)
    elif vorher is not None and fuehrt_bildsumme(projekt["bilder"][vorher]):
        eintrag[BILD_ABDRUCK_FRUEHER] = True
    if vorher is not None:
        # AN DERSELBEN STELLE, nicht hinten angehaengt. Die Reihenfolge einer
        # Bilderliste ist eine Auskunft — wer sie beim Neurechnen umstellt, nimmt sie ihr.
        projekt["bilder"][vorher] = eintrag
    else:
        projekt.setdefault("bilder", []).append(eintrag)
    return projekt


#: Was mit einer Skizze geschehen ist. Drei Zustände, und der mittlere ist der, den es
#: sonst nirgends gäbe.
SKIZZE_OFFEN = "offen"          #: gezeichnet, noch nicht gerechnet
SKIZZE_GERECHNET = "gerechnet"  #: ein Bild ist daraus entstanden
SKIZZE_VERWORFEN = "verworfen"  #: bewusst liegengelassen

SKIZZEN_STAENDE = (SKIZZE_OFFEN, SKIZZE_GERECHNET, SKIZZE_VERWORFEN)


#: Wie der Name, den das iPad (oder die Seite) einer Zeichnung geben wollte, an der Bemerkung
#: steht: «<bemerkung> · gewünschter Name: <name>» (``server._bemerkung``,
#: ``Macmappensicht.bemerkung``). Der Name steht immer zuletzt.
_GEWUENSCHTER_NAME = re.compile(r"(?:^|\s*·\s*)gewünschter Name:\s*(.*)\Z", re.DOTALL)


def bemerkung_ohne_name(bemerkung) -> str:
    """Die Bemerkung einer Skizze **ohne** den angehängten «gewünschter Name: …».

    **Befund F4 (Demolauf 24.10.2026):** Das iPad legt eine Skizze mit dem Namen ab, den es
    ihr geben will («SKIZZE · VARIANTE A» → «gewünschter Name: Variante A»); ein Feld für eine
    Anweisung hat es noch nicht. Der Name ist **keine Anweisung** — als Bemerkung gelesen, ging
    er als Prompt ans Bildmodell bzw. verhinderte, dass der Prompt des Render-Knotens mitging.
    Was hier leer zurückkommt, gilt als **keine Bemerkung**.

    Returns:
        Die Bemerkung ohne den Namen, getrimmt — ``""`` bei keiner, nur Leerraum oder nur Name.
    """
    if not isinstance(bemerkung, str):
        return ""
    return _GEWUENSCHTER_NAME.sub("", bemerkung).strip()


def gewuenschter_name(bemerkung) -> str:
    """Der Name, den das iPad der Zeichnung geben wollte (aus der Bemerkung) — sonst ``""``.

    Er geht nicht verloren, nur weil er keine Anweisung ist: Er ist der Titel der Skizze, solange
    sie keinen eigenen hat (:func:`aiimaging.knotenweg.skizzen_der_mappe`).
    """
    if not isinstance(bemerkung, str):
        return ""
    treffer = _GEWUENSCHTER_NAME.search(bemerkung)
    return treffer.group(1).strip() if treffer else ""


def vermerke_skizze(projekt: dict, *, skizze: str, ueber: str | None = None,
                    stand: str = SKIZZE_OFFEN, bemerkung: str = "") -> dict:
    """Eine Skizze ins Projekt eintragen — **die Eingabe des Entwurfsmodus** (E23).

    Args:
        skizze: Dateiname der Skizze, relativ zum Projektordner.
        ueber: Das Bild, auf das gezeichnet wurde — oder ``None`` für eine Skizze auf
            leerem Grund. ``None`` heisst hier wirklich *ohne Unterlage* und nicht
            *unbekannt*: Wer auf etwas zeichnet, weiss, worauf.
        stand: Einer aus :data:`SKIZZEN_STAENDE`.
        bemerkung: Was gemeint war. Freitext, für einen Menschen.

    Returns:
        Das geänderte Projekt. **Nicht geschrieben** — dafür gibt es :func:`speichere`.

    **Warum eine Skizze überhaupt in die Mappe gehört, und nicht bloss als Datei daneben.**
    Sie ist im Entwurfsmodus die *Bestellung*: Sie sagt, was hinzukommen soll. Ein Bild
    daraus ist später nur zu verstehen, wenn danebensteht, **worauf** gezeichnet wurde —
    dieselbe Geometrie, ein anderer Gedanke.

        *Eine Zeichnung ohne ihre Unterlage ist ein Strichbild. Erst zusammen sind sie
        ein Entwurf.*

    **Und `stand` ist ein Pflichtfeld aus demselben Grund wie das Urteil am Bild.** Eine
    Skizze, die dasteht und von der niemand weiss, ob je etwas daraus wurde, sieht nach
    zwei Wochen aus wie erledigt. Der Vorgabewert ist darum ``offen`` und nicht leer —
    *gezeichnet ist nicht gerechnet.*
    """
    if stand not in SKIZZEN_STAENDE:
        raise ProjektError(
            f"stand ist einer aus {', '.join(SKIZZEN_STAENDE)} — war {stand!r}. "
            f"Ein erfundener Zustand wäre eine Auskunft, die niemand einlösen kann.")
    if not skizze or not str(skizze).strip():
        raise ProjektError(
            "skizze ist der Dateiname der Zeichnung und darf nicht leer sein.")
    if ueber is not None and not str(ueber).strip():
        raise ProjektError(
            "ueber ist entweder ein Bildname oder None (ohne Unterlage) — eine leere "
            "Zeichenkette ist beides nicht, und sie sähe in der Mappe aus wie 'None'.")

    eintrag = {
        "skizze": str(skizze),
        "ueber": str(ueber) if ueber is not None else None,
        "erzeugt": _jetzt(),
        "stand": stand,
        "bemerkung": str(bemerkung),
        # WAS DARAUS WURDE, als eigenes Feld. `None` heisst: noch nichts. Es hier
        # wegzulassen hiesse, den Zusammenhang spaeter aus Zeitstempeln zu raten.
        "ergebnis": None,
        # DER EIGENE NAME, nachtraeglich (Entscheid 19). `None` heisst: benannt nach der
        # Zeit, wie die Datei. Siehe `benenne`.
        "titel": None,
    }
    projekt.setdefault("skizzen", []).append(eintrag)
    return projekt


def _skizzeneintraege(projekt: dict, skizze: str) -> list[dict]:
    return [e for e in (projekt.get("skizzen") or [])
            if isinstance(e, dict) and e.get("skizze") == str(skizze)]


def markiere_skizze(projekt: dict, *, skizze: str, stand: str,
                    ergebnis=None) -> dict:
    """Den Stand einer Skizze nachführen — **und was daraus wurde**.

    Args:
        skizze: Der Dateiname, wie er in der Mappe steht.
        stand: Einer aus :data:`SKIZZEN_STAENDE`.
        ergebnis: Was daraus wurde — ein Bildname, eine Liste von Bildnamen, oder
            ``None`` (noch nichts). Bei ``gerechnet`` Pflicht: *Gerechnet ohne Ergebnis*
            wäre ein Zustand, den niemand einlösen kann.

    Returns:
        Das geänderte Projekt, **nicht geschrieben**.

    Raises:
        ProjektError: Die Skizze steht nicht (oder mehrfach) in der Mappe, der Stand ist
            unbekannt, oder «gerechnet» kommt ohne Ergebnis.
    """
    if stand not in SKIZZEN_STAENDE:
        raise ProjektError(
            f"stand ist einer aus {', '.join(SKIZZEN_STAENDE)} — war {stand!r}.")
    if stand == SKIZZE_GERECHNET and not ergebnis:
        raise ProjektError(
            "Eine Skizze ist erst «gerechnet», wenn ein Bild daraus entstanden ist — "
            "ohne Ergebnis bleibt sie offen.")
    treffer = _skizzeneintraege(projekt, skizze)
    if len(treffer) != 1:
        raise ProjektError(
            f"Die Skizze {skizze!r} steht {len(treffer)}-mal in der Mappe. Nachgeführt "
            f"wird nur ein Eintrag, der eindeutig ist — bei zweien wäre die Wahl geraten.")
    treffer[0]["stand"] = stand
    treffer[0]["ergebnis"] = (list(ergebnis) if isinstance(ergebnis, (list, tuple))
                              else ergebnis)
    return projekt


#: Wie lang ein eigener Name höchstens sein darf. **GESETZT, nicht gemessen:** lang
#: genug für einen Satz wie «Variante Süd mit Holzfassade, Abendlicht», kurz genug, dass
#: er unter ein Vorschaubild passt. Ein Name ist keine Bemerkung — die hat ihr Feld.
TITEL_HOECHSTENS = 120


def benenne(wurzel, *, titel: str | None, bild: str | None = None,
            skizze: str | None = None, von_stand: int | None = None) -> dict:
    """Einem Bild oder einer Skizze **nachträglich** einen eigenen Namen geben (E19).

    Die **Datei bleibt, wie sie heisst.** Der Name ist eine Anzeige und steht als
    ``titel`` am Eintrag; der Dateiname trägt weiter die Zeit, und alles, was auf die
    Datei zeigt (die Skizze auf ihr Bild, ein Lauf auf seine Ausgabe), zeigt weiter.

        *Umbenennen hiesse, jeden Verweis mitzunehmen — und der eine, den man vergisst,
        zeigt danach auf nichts.*

    Args:
        wurzel: Der Projektordner.
        titel: Der neue Name. ``None`` oder leer nimmt ihn zurück — dann gilt wieder der
            Name nach der Zeit.
        bild, skizze: **Genau eines** davon — der Dateiname, wie er in der Mappe steht.
        von_stand: Die Standnummer, von der der Aufrufer kommt (``stand_nr`` aus seinem
            letzten Öffnen). Gesetzt, wird wie bei :func:`speichere` abgelehnt, wenn auf
            der Platte ein neuerer Stand liegt — wer einen alten Stand vor Augen hatte,
            benennt womöglich ein Bild, das es drüben nicht mehr so gibt. ``None``: Die
            Mappe wird frisch geöffnet, und nur ein Schreiber im selben Augenblick
            kollidiert.

    Returns:
        ``{projekt, eintrag, pfad}`` — das Projekt ist **geschrieben**.

    Raises:
        ProjektError: Nicht genau eines von ``bild``/``skizze``, der Eintrag fehlt (oder
            steht bei einer Skizze mehrfach da), oder der Name ist unbrauchbar (zu lang,
            mit Zeilenumbruch oder Steuerzeichen — auch den Unicode-Trennern U+2028,
            U+2029 und dem Steuerzeichen U+0085, die in einer Anzeige umbrechen).
        ProjektKollision: Auf der Platte liegt ein neuerer Stand als ``von_stand``.

    **Kein Schutz gegen einen gleichzeitigen Lauf nötig, und das ist entschieden**
    (22.09.2026): Benennt jemand, während ein Lauf rechnet, holt der Lauf beim Speichern
    diesen neueren Stand nach, statt ihn zu überschreiben oder selbst zu scheitern
    (``arbeitsgang._vermerke_und_speichere``; bewacht in
    ``tests/test_durchsicht_kern_server.py``). Die Laufsperre zu nehmen hiesse, während
    eines Laufs von Stunden keinen Namen vergeben zu können.
    """
    if (bild is None) == (skizze is None):
        raise ProjektError(
            "Genau eines von bild und skizze — sonst ist nicht bestimmt, was den Namen "
            "bekommt.")
    if titel is not None and not isinstance(titel, str):
        raise ProjektError(f"titel ist Text oder None — war {type(titel).__name__}.")
    titel = (titel or "").strip() or None
    if titel is not None:
        if len(titel) > TITEL_HOECHSTENS:
            raise ProjektError(
                f"Der Name ist {len(titel)} Zeichen lang, höchstens {TITEL_HOECHSTENS} "
                f"gehen. Was länger ist, gehört in die Bemerkung.")
        # NACH DER UNICODE-KATEGORIE, nicht nach einer Liste von Nummern (Befund der
        # Durchsicht D-KERN, 22.09.2026): Die alte Pruefung nahm nur 0..31 und 127. Durch
        # kamen U+2028/U+2029 (Zeilen- und Absatztrenner, Kategorie Zl/Zp) und die
        # Steuerzeichen 128..159 samt U+0085 (Zeilenende, Cc) — alle drei brechen in
        # einer Anzeige die Zeile um.
        if any(unicodedata.category(z) in ("Cc", "Zl", "Zp") for z in titel):
            raise ProjektError(
                "Der Name enthält einen Zeilenumbruch, einen Zeilen- oder Absatztrenner "
                "oder ein Steuerzeichen. Ein Name steht auf einer Zeile unter dem Bild.")

    auf = oeffne(wurzel)
    p = auf["projekt"]
    if bild is not None:
        treffer = [e for e in (p.get("bilder") or [])
                   if isinstance(e, dict) and e.get("bild") == str(bild)]
        wofuer = f"Das Bild {bild!r}"
    else:
        treffer = _skizzeneintraege(p, skizze)
        wofuer = f"Die Skizze {skizze!r}"
    if not treffer:
        raise ProjektError(f"{wofuer} steht nicht in dieser Mappe.")
    if len(treffer) > 1:
        raise ProjektError(
            f"{wofuer} steht {len(treffer)}-mal in der Mappe. Benannt wird nur ein "
            f"Eintrag, der eindeutig ist — bei zweien wäre die Wahl geraten.")
    treffer[0]["titel"] = titel

    if von_stand is not None:
        if isinstance(von_stand, bool) or not isinstance(von_stand, int):
            raise ProjektError(f"von_stand ist eine ganze Zahl — war {von_stand!r}.")
        # DER STAND DES AUFRUFERS ZAEHLT, nicht der eben gelesene. Sonst waere die
        # Pruefung in `speichere` hier immer bestanden.
        p["stand_nr"] = von_stand
    pfad = speichere(p, wurzel)
    return {"projekt": p, "eintrag": treffer[0], "pfad": pfad}


# ============================================================ der Standpunkt eines Bildes

#: Die Angaben, die zusammen festlegen, **von wo** ein Bild gerechnet wurde — jede ein Feld
#: von :func:`aiimaging.kette.baue_kette`. Seit dem 15.10.2026 (Owner-Entscheid 96b) stehen
#: sie an jedem Bild, das :func:`aiimaging.arbeitsgang.rechne` einträgt, unter
#: ``herkunft.standpunkt`` — so wie sie gerechnet wurden, die Vorgabe «von Süden» eingeschlossen.
STANDPUNKT_FELDER_BILD = ("kamera", "kamera_modus", "rahmung", "augenhoehe", "bias_grad",
                          "deckungsgrad", "auge", "blick_auf", "brennweite", "innenraum")

#: Woher der Standpunkt eines Bildes aus einer Skizze kommt (Entscheid 96b).
STANDPUNKT_VOM_BILD = "bild"
STANDPUNKT_DER_MAPPE = "mappe"

#: Die kurzen Zeilen dazu — auf Seite, Knoten und am Ergebnis dieselben.
STANDPUNKT_ZEILE_BILD = "Standpunkt: vom Bild unter der Skizze."
STANDPUNKT_ZEILE_OHNE_BILD = "Standpunkt der Mappe, weil die Skizze auf kein Bild gezeichnet wurde."
STANDPUNKT_ZEILE_UNBEKANNT = ("Standpunkt der Mappe, weil vom Bild unter der Skizze nicht "
                              "bekannt ist, von wo es gerechnet wurde.")


def standpunkt_des_bildes(p: dict, bild) -> dict | None:
    """Von wo ein Bild der Mappe gerechnet wurde — ``{feld: wert}`` aus
    :data:`STANDPUNKT_FELDER_BILD`, oder ``None``, wenn es **nicht bekannt** ist.

    Gelesen aus ``herkunft.standpunkt`` (seit dem 15.10.2026 an jedem gerechneten Bild). Ein
    älterer Eintrag ohne das Feld ist nur dann bekannt, wenn er ``herkunft.standpunkt_vorgabe``
    trägt (Entscheid 73): Dann wurde ohne bestellten Standpunkt gerechnet, und die Vorgabe steht
    dort mit ihrer Richtung. Sonst ``None`` — **geraten wird nicht**: ein Standpunkt aus den
    heutigen Einstellungen der Mappe sähe aus wie der des Bildes und wäre es womöglich nicht.

    Steht das Bild nicht (oder mehrfach) in der Mappe, ist ebenfalls nichts bekannt.
    """
    if not bild:
        return None
    treffer = [b for b in (p.get("bilder") or [])
               if isinstance(b, dict) and b.get("bild") == str(bild)]
    if len(treffer) != 1:
        return None
    herkunft = treffer[0].get("herkunft")
    if not isinstance(herkunft, dict):
        return None
    roh = herkunft.get("standpunkt")
    if isinstance(roh, dict):
        felder = {k: roh[k] for k in STANDPUNKT_FELDER_BILD if roh.get(k) is not None}
        return felder or None
    vorgabe = herkunft.get("standpunkt_vorgabe")
    if isinstance(vorgabe, dict) and isinstance(vorgabe.get("kamera"), str) and vorgabe["kamera"]:
        return {"kamera": vorgabe["kamera"]}
    return None


def standpunkt_fuer_skizze(p: dict, ueber) -> dict:
    """Von wo das Bild aus einer Skizze entsteht — **Owner-Entscheid 96b (15.10.2026).**

    Das Bild entsteht vom Standpunkt des Bildes, **auf das gezeichnet wurde** (``ueber``, die
    Unterlage), nicht vom Standpunkt der Mappe: Die Skizze sitzt auf genau diesem Bild, und nur
    von dort liegt die Tiefenkarte unter den Strichen. Ohne Unterlage, oder wenn von ihr nicht
    bekannt ist, von wo sie gerechnet wurde (:func:`standpunkt_des_bildes`), bleibt es beim
    bisherigen Weg — dem Standpunkt der Mappe — und das wird gesagt.

    Returns:
        ``{von, bild, felder, zeile}`` — ``von`` ist :data:`STANDPUNKT_VOM_BILD` oder
        :data:`STANDPUNKT_DER_MAPPE`; ``felder`` die Angaben des Bildes oder ``None``.
    """
    felder = standpunkt_des_bildes(p, ueber) if ueber else None
    if felder is not None:
        return {"von": STANDPUNKT_VOM_BILD, "bild": str(ueber), "felder": felder,
                "zeile": STANDPUNKT_ZEILE_BILD}
    return {"von": STANDPUNKT_DER_MAPPE, "bild": str(ueber) if ueber else None,
            "felder": None,
            "zeile": STANDPUNKT_ZEILE_UNBEKANNT if ueber else STANDPUNKT_ZEILE_OHNE_BILD}
