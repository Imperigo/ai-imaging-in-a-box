"""Die Prozessgrenzen: Aufrufe an IfcOpenShell und Blender.

Dieses Modul ist die einzige Stelle, an der das Produkt fremde Programme startet — und
es startet sie **immer** als eigenständige Prozesse, nie als Import.

Warum das so gebaut ist
-----------------------
* **Blender** (GPL-2.0-or-later) → `blender --background --python <runner>` (Regel 2)
* **IfcOpenShell** (LGPL-3.0-or-later, Wheel enthält GPL-lizenziertes CGAL) → eigenes
  venv, eigener Prozess (LGPL-Präzisierung zu Regel 1)
* **RealityScan** (proprietär, vom Nutzer installiert, Entscheid 79/81) → das ``wine`` des Pakets
  als Prozess; die Befehlsfolge baut :mod:`aiimaging.realityscan`, gestartet wird dort in
  eigener Prozessgruppe (``realityscan._starte_gruppe``), damit eine Frist auch das Programm
  unter Wine trifft

Beides ist GPL-rechtlich eine Aggregation: Die fremden Programme bleiben unter ihrer
Lizenz, der Code hier bleibt Apache-2.0. Die Verständigung läuft ausschliesslich über
Dateien und Prozess-Rückgabewerte.

Dieses Modul importiert weder `bpy` noch `ifcopenshell` — und darf es nie.

Zeitgrenzen
-----------
Sie stehen gesammelt im Abschnitt «DIE ZEITGRENZEN» weiter unten, und dort steht zu jeder
Zahl, worauf sie ruht. Die kurze Fassung: Was den Herzschlag misst, ist maschinenfest;
was die Rechenzeit deckelt, ist eine Aussage über eine bestimmte Maschine und trägt das
im Namen. :data:`ZEITFAKTOR_ENV` ist die Stelle, an der ein langsameres Gerät das sagen
kann, ohne dass jemand eine Zahl erfindet.

Test-Naht
---------
Jede Funktion nimmt ein optionales `_starte`, mit dem der Subprozessaufruf ersetzt
werden kann. Ohne das wären die Nahtstellen nur auf Rechnern prüfbar, auf denen Blender
installiert ist; mit ihm lässt sich die Aufrufkonstruktion überall testen.
"""
from __future__ import annotations

import contextlib
import contextvars
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from aiimaging import einlass
from aiimaging import fortschritt
from aiimaging import kontext as _kontext
from aiimaging.contracts import ContractError, needs_rotation

_RUNNER_DIR = Path(__file__).resolve().parent / "runners"

IFC_RUNNER = _RUNNER_DIR / "ifc_to_glb_runner.py"
IFC_RAEUME_RUNNER = _RUNNER_DIR / "ifc_raeume_runner.py"
IFC_NEUTRAL_RUNNER = _RUNNER_DIR / "ifc_neutral_runner.py"
BLENDER_RUNNER = _RUNNER_DIR / "blender_depth_stage.py"
SPLAT_RUNNER = _RUNNER_DIR / "splat_zu_netz_runner.py"


class SeamError(RuntimeError):
    """Ein Subprozess ist fehlgeschlagen oder seine Voraussetzung fehlt."""


def _default_starte(cmd: list[str], timeout: int) -> subprocess.CompletedProcess:
    if len(cmd) > 1 and cmd[1] == str(IFC_RUNNER):      # mit Wache (A1383)
        return _starte_beaufsichtigt(cmd, timeout)
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)


#: Wie oft eine überwachte Ausführung nachsieht. Zwei Sekunden wie im Altbestand — die
#: Zahl ist eine Setzung und keine Messung, sie steht darum als Parameter.
TAKT_S = 2.0


# ======================================================================================
# DIE ZEITGRENZEN — und worauf jede einzelne ruht
# ======================================================================================
#
# Durchgesehen am 18.09.2026, weil die Zielmaschine gewechselt hat: nicht mehr die
# HomeStation (Ryzen 9 9950X, 16 Kerne, 96 GB), sondern der Laptop einer Studierenden
# (MacBook M1 Max). Eine Frist, die auf der langsamen Maschine zuschlaegt, ohne dass etwas
# kaputt ist, macht aus einem langsamen Lauf einen Fehlschlag — und schickt die Nutzerin
# an die falsche Stelle suchen.
#
# ZURUECKGENOMMEN AM 21.09.2026 (Owner-Entscheid E21): Die Zielmaschine ist wieder die
# HomeStation; das Laptop-Thema ruht. **An diesen Fristen aendert sich trotzdem nichts**,
# und zwar aus einem Grund, der staerker ist als der Anlass:
#
#     Eine Vorkehrung, die aus einer zurueckgenommenen Annahme stammt, ist nicht dadurch
#     falsch. Sie ist nur nicht mehr begruendet durch sie.
#
# Die Durchsicht hat die Fristen in maschinenfeste und maschinengebundene getrennt, und
# diese Trennung ist auf JEDER Maschine richtig. Eine grosszuegige Frist schadet auf einer
# schnellen Maschine nicht; eine knappe schadet auf jeder langsamen. Der Umrechnungsfaktor
# `AIIMAGING_ZEITFAKTOR` bleibt aus demselben Grund: Er macht diese Software von einer
# bestimmten Maschine unabhaengig, und genau das verlangt Regel 4 — unabhaengig davon,
# welche Maschine gerade die Referenz ist.
#
# WAS DIE DURCHSICHT ERGEBEN HAT, in zwei Sorten getrennt:
#
# 1) MASCHINENFEST, weil sie NICHT die Rechenzeit messen, sondern unser eigenes
#    Lebenszeichen: `HERZSCHLAG_TAKT_S`, `HERZSCHLAG_AUSFAELLE`, `TAKT_S`.
#    Der Herzschlag kommt aus einem Faden, den wir selbst starten; er schlaegt gleich
#    schnell, ob Cycles nun 30 Sekunden oder 3 Stunden rechnet. Diese Fristen duerfen auf
#    einem langsamen Geraet bleiben, wie sie sind — genau darum sind sie das richtige
#    Werkzeug fuer den Laptop.
#
#    `ANLAUF_S` STAND BIS ZUM 18.09.2026 HIER — zu Unrecht, und das war die stillste
#    Fehlstelle dieser Durchsicht. Der Anlauf deckt die Spanne VOR dem ersten Herzschlag,
#    und in dieser Spanne schlaegt unser Faden noch gar nicht: Was dort vergeht, ist
#    Blender-Kaltstart plus Python-Laden, also reine Maschinenzeit. Der Kommentar bei
#    `ANLAUF_S` begruendet die 60 s denn auch selbst mit einer Kaltstartmessung (12,63 s
#    IN DIESER UMGEBUNG). Er steht darum jetzt unter 2).
#
# 2) MASCHINENGEBUNDEN, weil sie die Rechenzeit selbst decken: die Gesamtfristen
#    (`GESAMTFRIST_IFC_S`, `ZEITDECKEL_HOMESTATION_S`) und der Anlauf (`ANLAUF_S`). Eine
#    feste Sekundenzahl ist hier eine Aussage ueber EINE Maschine und nicht ueber den
#    Lauf. Die Gesamtfristen sind GESETZT und nicht gemessen — weder `docs/` noch die
#    Kommentare dieser Datei nennen einen Lauf, an dem sie geeicht waeren;
#    `docs/PLAN_BIS_FEBRUAR_2027.md` fuehrt sie unter Januar als «neu zu setzen» auf.
#    `ANLAUF_S` ist GEMESSEN — aber auf DIESER Maschine, und damit gilt fuer ihn dasselbe
#    wie fuer eine gesetzte Zahl: Er geht durch `zeitfaktor()` (siehe
#    :func:`anlauf_frist_s`). Sonst waere er auf dem langsamen Zielgeraet die Frist, die
#    als erste zuschlaegt — und die einzige, die sich nicht strecken laesst.
#
# WIE GROSS IST DER ABSTAND ZWISCHEN DEN MASCHINEN WIRKLICH? Kleiner, als der Wechsel von
# der RTX 5090 zum MacBook vermuten laesst — und das ist die wichtigste Zahl dieser
# Durchsicht:
#
#   * Der Runner rechnet auf BEIDEN Maschinen auf der CPU (`cycles.device = "CPU"` in
#     `runners/blender_depth_stage.py`, und dort steht die Messung vom 06.09.2026 dazu:
#     OptiX war bei den real genutzten 8-128 Samples 10-35 % LANGSAMER und verschob
#     ausserdem Kantenpixel der Material-ID). Der Unterschied ist also CPU gegen CPU,
#     nicht GPU gegen CPU.
#   * Damit liegt der Abstand in der Groessenordnung von Kernzahl und Takt — ein
#     einstelliger Faktor. Er ist in diesem Repo fuer keinen M1 Max GEMESSEN; die einzige
#     ehrliche Antwort darauf ist eine Messung auf dem Geraet, nicht eine Zahl hier.
#
# DIE FOLGE FUER DIE BAUFORM: Die Gesamtfrist bekommt keine neue erfundene Zahl. Sie
# bekommt (a) einen Namen, der die Maschine nennt, auf der sie gilt, (b) die Moeglichkeit,
# ganz zu entfallen, solange die Stillstandswache laeuft, und (c) einen Faktor, mit dem
# eine langsamere Maschine ueber sich selbst Auskunft gibt.

#: Die Umgebungsvariable, mit der eine Maschine sagt, wieviel langsamer sie ist als die,
#: auf der die Gesamtfristen dieser Datei stehen.
#:
#: **Warum ueberhaupt eine Variable und keine Erkennung:** Eine Erkennung muesste die
#: Rechenleistung schaetzen, und eine geschaetzte Zahl waere hier nicht von einer
#: gemessenen zu unterscheiden. Die Variable ist eine ANGABE — sie sagt, wer sie setzt,
#: und sie steht in der Umgebung und nicht im Code.
ZEITFAKTOR_ENV = "AIIMAGING_ZEITFAKTOR"

#: Der Wert, der ohne Angabe gilt. **1.0 heisst: nichts aendert sich.** Die HomeStation
#: faehrt diesen Code; eine Voreinstellung ungleich 1.0 waere eine Verhaltensaenderung,
#: die dort ohne Ansage ankaeme.
ZEITFAKTOR_VORGABE = 1.0

#: Wie lange bei einer IFC-Umwandlung **nichts** wachsen darf, in Sekunden (A1383).
#: **GESETZT, an einer Messung ausgerichtet:** Der langsamste gemessene Lauf (Heim-PC,
#: 22.12.2026, 340 MB, 4,3 Mio. Dreiecke) dauerte **im Ganzen** 446 s. Selbst wenn er vom
#: Oeffnen bis zum Schreiben kein einziges Bauteil gemeldet haette, bliebe er unter dieser
#: Zahl. Ein langsameres Geraet streckt die Zahl ueber :data:`ZEITFAKTOR_ENV`.
STILLSTAND_IFC_S = 600

#: Wie lange das Oeffnen der Datei oder das Schreiben der glb **je** dauern darf. In diesen zwei
#: Schritten zaehlt der Umwandler keine Bauteile; Stille heisst dort nicht, dass er steht. Ganz
#: ohne Riegel hinge ein Lauf, der schon beim Oeffnen steckt, bis zur Obergrenze. **GESETZT.**
STILLER_SCHRITT_IFC_S = 3600

#: Gesamtfrist eines IFC-Laufs, der **keinen Fortschritt meldet**: der Raumleser. **GESETZT.**
#: Er liest nur und rechnet keine Geometrie; sein ganzer Lauf ist eine einzige stille Phase
#: und bekommt darum dieselbe Zahl. Bis zum 22.12.2026 galten hier 300 s fuer beide Laeufe,
#: und zwei gesunde Umwandlungen (388 s und 446 s) starben daran.
GESAMTFRIST_IFC_S = 600

#: Obergrenze einer IFC-Umwandlung, die stetig vorankommt. **GESETZT** auf vier Stunden, rund
#: das Dreissigfache des langsamsten gemessenen Laufs. Sie misst nicht, ob er haengt (das tut
#: :data:`STILLSTAND_IFC_S`), sondern faengt nur einen, der ewig kleine Schritte macht.
OBERGRENZE_IFC_S = 4 * 3600

#: So beginnt eine Fortschrittszeile des Umwandlers auf der Fehlerausgabe. **Dieselbe
#: Zeichenkette wie in ``runners/ifc_to_glb_runner.py``** (der laeuft jenseits der
#: Prozessgrenze und kann sie nicht von hier holen); ``tests/test_a1383_grosse_ifc.py`` haelt
#: beide aneinander.
FORTSCHRITT_ZEILE = "@fortschritt "

#: Wie oft die Aufsicht nachsieht.
AUFSICHT_TAKT_S = 0.2

#: Gesamtfrist der Neutralisierung (Auftrag 354). **GESETZT, nicht gemessen:** Sie liest
#: die ganze Datei, schreibt sie und liest sie zur Restprüfung ein zweites Mal — dreimal
#: die Arbeit einer Umwandlung, an einem Umgebungsmodell, das grösser sein kann als jedes
#: bisher gemessene. Ein langsameres Gerät sagt es über :data:`ZEITFAKTOR_ENV`.
GESAMTFRIST_NEUTRAL_S = 900

#: Gesamtfrist des Blender-Laufs. **GESETZT, nicht gemessen — und der Name sagt, auf
#: welcher Maschine sie gesetzt wurde.**
#:
#: `abholer.ZEITDECKEL_S` traegt dieselbe Zahl, und
#: `tests/test_durchreichung_verarbeiter.py` haelt beide aneinander: Wer eine der beiden
#: aendert, muss die andere mitaendern. Die Zahl steht hier deshalb weiter bei 900 —
#: **sie laesst sich in dieser Datei allein nicht senken oder heben.**
#:
#: Was sie noch bedeutet, seit die Herzschlagwache voreingestellt ist: **Sie ist kein
#: Haengerwaechter mehr, sondern ein Budget.** Wie frueh die Wache greift, haengt davon
#: ab, ob schon ein Herzschlag geschrieben wurde — das sind zwei verschiedene Zahlen:
#:
#: * **Nach dem ersten Schlag** gilt der Takt: **10 s** (`HERZSCHLAG_AUSFAELLE` ×
#:   `HERZSCHLAG_TAKT_S` = 5 × 2,0 s). Ein eingefrorener Lauf faellt damit neunzigmal
#:   frueher auf als nach diesen 900 s.
#: * **Vor dem ersten Schlag** gilt der Anlauf: **60 s** (`ANLAUF_S`). Ein Lauf, der NIE
#:   einen Herzschlag schreibt — Blender startet nicht, falsches Binary, Haenger im
#:   GLB-Import —, faellt darum erst nach 60 s auf, also fuenfzehnmal frueher und nicht
#:   neunzigmal. Der Anlauf ist laenger als der Takt, weil ein Blender-Kaltstart samt
#:   Python-Laden laenger dauert als ein Takt (GEMESSEN 10.09.2026: 12,63 s fuer ein
#:   blosses `--version`); ein Kaltstart riss die 10 s zuverlaessig.
#:
#: Uebrig bleibt fuer die Gesamtfrist allein der Lauf, der stetig vorankommt und trotzdem
#: zu lange dauert — und **auf einem langsamen Geraet ist genau das der Normalfall und
#: kein Defekt.**
ZEITDECKEL_HOMESTATION_S = 900

#: Gesamtfrist der Tiefen-Nachbearbeitung (EXR → PNG), falls sie auf einen zweiten
#: Blender-Prozess zurueckfaellt. **GESETZT** — dieselbe Zahl, die
#: :func:`_tiefe_nachbearbeiten` seit jeher als Vorgabe trug. Sie gilt nur, wenn der Lauf
#: selbst ohne Gesamtfrist gefahren ist; sonst erbt die Nachbearbeitung dessen Frist wie
#: bisher.
GESAMTFRIST_NACHBEARBEITUNG_S = 300


def zeitfaktor() -> float:
    """Wieviel langsamer diese Maschine ist als die, auf der die Gesamtfristen stehen.

    Aus :data:`ZEITFAKTOR_ENV`; ohne Angabe :data:`ZEITFAKTOR_VORGABE`. Ein MacBook, auf
    dem ein Lauf dreimal so lange braucht wie auf der HomeStation, setzt ``3``.

    **Unlesbares wird abgewiesen und nicht stillschweigend auf 1.0 zurueckgesetzt.** Ein
    Tippfehler in der Umgebung wuerde sonst genau das tun, wogegen die Variable gebaut
    ist: die alte Frist gelten lassen und den Lauf auf dem langsamen Geraet abschneiden —
    und niemand wuesste, warum die Angabe nicht wirkt.

    Raises:
        SeamError: keine Zahl, nicht endlich oder nicht positiv.
    """
    roh = os.environ.get(ZEITFAKTOR_ENV)
    if roh is None or roh.strip() == "":
        return ZEITFAKTOR_VORGABE
    try:
        wert = float(roh)
    except (TypeError, ValueError) as e:
        raise SeamError(
            f"{ZEITFAKTOR_ENV}={roh!r} ist keine Zahl. Gemeint ist ein Vielfaches der "
            f"Maschine, auf der die Gesamtfristen geeicht sind: '3' heisst dreimal so "
            f"lange. Unlesbares wird abgewiesen, damit eine Angabe, die nicht wirkt, "
            f"nicht wie eine wirkende aussieht."
        ) from e
    if wert != wert or wert in (float("inf"), float("-inf")) or wert <= 0:
        raise SeamError(
            f"{ZEITFAKTOR_ENV}={roh!r} muss positiv und endlich sein. Ein Faktor von 0 "
            f"oder weniger hiesse, jeder Lauf ist schon vor dem Start zu lang."
        )
    return wert


def _gesamtfrist(wert, *, was: str):
    """Eine bestellte Gesamtfrist auf diese Maschine umrechnen.

    ``None`` bleibt ``None`` — das heisst hier **keine Gesamtfrist**, nicht «null
    Sekunden» und nicht «Vorgabe». Bei einem Faktor von 1.0 kommt der Wert **unveraendert
    und im selben Typ** zurueck; die HomeStation sieht damit exakt dieselbe Zahl wie
    bisher, einschliesslich ihres Typs.

    Raises:
        SeamError: keine Zahl, nicht endlich oder nicht positiv.
    """
    if wert is None:
        return None
    if isinstance(wert, bool) or not isinstance(wert, (int, float)):
        raise SeamError(f"{was} muss eine Zahl oder None sein, war: {wert!r}")
    if wert != wert or wert in (float("inf"), float("-inf")) or wert <= 0:
        raise SeamError(
            f"{was}={wert!r} muss positiv und endlich sein. Wer keine Gesamtfrist will, "
            f"sagt None — das ist etwas anderes als null Sekunden."
        )
    faktor = zeitfaktor()
    if faktor == ZEITFAKTOR_VORGABE:
        return wert
    return float(wert) * faktor

#: **Gemessen am 20.08.2026, Blender 4.2, Cycles auf CPU, 512×512, 3000 Samples ohne
#: adaptives Sampling, stdout in eine Datei umgeleitet.**
#:
#: Blender schreibt in diesem Aufbau seine Standardausgabe in einem sehr regelmässigen
#: Takt: Über einen Lauf von 190 Sekunden wuchs die Datei **sechsmal**, und zwar bei
#: 34, 66, 98, 130, 162 und 190 Sekunden — also exakt alle **32 Sekunden**, insgesamt um
#: 937 Bytes. Zwei Läufe (194 s und 190 s) ergaben dasselbe Bild.
#:
#: Das ist der Unterschied zwischen „es gibt kein Signal" und „es gibt eines mit grober
#: Körnung". Die Ausgabe **taugt** als belegtes Fortschrittszeichen — aber eine Frist
#: unter einem Takt bräche jeden gesunden Lauf ab, und zwar zuverlässig.
#:
#: **Vorbehalt, der dazugehört:** gemessen auf der CPU, in einem Container, an einer
#: Spielzeugszene. Ob GPU-Cycles auf der HomeStation denselben Takt hält, ist offen und
#: beauftragt. Wer die Zahl übernimmt, übernimmt diesen Vorbehalt mit.
BLENDER_TAKT_S = 32.0

#: **Und auf der GPU gibt es gar keinen Takt.** Gemessen von der HomeStation am
#: 19.08.2026 (`auf-20260820-18`), Blender 5.2.0 LTS, OptiX auf einer RTX 5090,
#: 220 000 Samples, zwei Läufe **auf die Zehntelsekunde identisch**:
#:
#: Die Ausgabedatei wächst **dreimal** — bei 1,0 s, bei 2,0 s und bei 177,0 s.
#: Dazwischen **175 Sekunden absolute Stille**, und in den 739 Bytes steht keine einzige
#: Fortschrittszeile; die einzige Render-Zeile ist die Schlussmeldung ``Saved:``.
#:
#: Das ist kein langsamer Takt, sondern **keiner**: Anfang und Ende, nichts dazwischen.
#: Der Takt von 32 s ist damit ein Artefakt der CPU-Messung und **nicht übertragbar**.
BLENDER_GPU_STILLE_S = 175.0

#: Der Dateiname des Herzschlags, den unser Runner schreibt. **Dieselbe Zeichenkette wie
#: `blender_depth_stage.HERZSCHLAG_DATEI`** — ein Dateiname, den zwei Seiten einer
#: Prozessgrenze unabhängig raten, ist eine tote Kante mit Ansage.
HERZSCHLAG_DATEI = "herzschlag.txt"

#: Vorgabetakt des Herzschlags im Runner, in Sekunden — und seit dem 20.08.2026
#: **eingeschaltet**, nicht mehr nur möglich.
#:
#: Gemessen auf beiden Maschinen, jeweils zweimal und jeweils deckungsgleich:
#:
#: * **CPU** (Blender 4.2, hier): 22 Schläge über 42 s, längste Lücke 2,1 s.
#: * **GPU** (`auf-20260820-19`, Blender 5.2.0 LTS, OptiX auf einer RTX 5090, 220 000
#:   Samples): **88 Schläge über 176,6 s, längste Lücke 2,10 s**, Nummern lückenlos von
#:   1 bis 88, kein einziger Sprung. Beide Läufe identisch.
#:
#: **Der Kontrast ist der Beleg:** Dieselbe Szene, dieselbe Dauer, derselbe Rechner wie in
#: `auf-20260820-18` — dort schwieg Blenders Standardausgabe **175 Sekunden am Stück**.
#: Der Unterschied liegt also nicht am Renderer und nicht am Gerät, sondern daran, *wer*
#: schreibt: Cycles schweigt, ein eigener Faden nicht. Auch unter OptiX gibt Cycles die
#: GIL frei.
HERZSCHLAG_TAKT_S = 2.0

#: Wieviel Zeit ein Lauf bekommt, **bis das erste Zeichen kommt** — der Anlauf.
#:
#: GEMESSEN AM 10.09.2026 in dieser Umgebung, viermal hintereinander dieselbe
#: `blender --background --version`:
#:
#:     Start 1  12,63 s      Start 2  0,66 s      Start 3  0,26 s      Start 4  0,15 s
#:
#: Der erste Start kostet das Fünfzigfache der folgenden: Das Binary liegt dann noch
#: nicht im Seitencache. Die Frist der Standardausgabe steht bei 10 s — ein kalter Start
#: riss sie damit **zuverlässig**, nicht gelegentlich. Vier Beweisläufe sind in einer
#: Nacht daran gescheitert, und jeder war kerngesund.
#:
#: 60 s sind das Fünffache des gemessenen kalten Starts. Nach dem ersten Zeichen gilt
#: wieder die kurze Frist; der Gesamt-Timeout begrenzt den Anlauf ohnehin.
#:
#: **Diese Zahl ist MASCHINENGEBUNDEN, nicht maschinenfest** (richtiggestellt am
#: 18.09.2026): Sie misst einen Kaltstart, und ein Kaltstart dauert auf einem langsameren
#: Gerät länger. Benutzt wird sie darum nirgends roh, sondern nur über
#: :func:`anlauf_frist_s` — das ist die Stelle, die :func:`zeitfaktor` anwendet.
ANLAUF_S = 60.0

#: Wie viele ausgefallene Schläge nötig sind, bevor die Wache anschlägt.
#:
#: Fünf statt zwei, weil ein Faden ins Hintertreffen geraten kann, ohne dass etwas kaputt
#: ist — eine ausgelastete Maschine, ein Dateisystem, das kurz hängt. Bei einem Takt von
#: 2 s macht das eine Frist von 10 s: immer noch **neunzigmal** früher als der
#: Gesamt-Timeout von 900 s.
#:
#: Gegen die Messung gehalten ist der Abstand komfortabel: Die grösste je beobachtete
#: Lücke war **2,10 s** — die Frist liegt fast beim Fünffachen davon.
HERZSCHLAG_AUSFAELLE = 5

#: Die kleinste Frist, die wir für einen Blender-Lauf zulassen — **es gibt keine.**
#:
#: Solange die Standardausgabe zwischen Start und Ende schweigt, bricht **jede** Frist,
#: die kürzer ist als der ganze Lauf, einen gesunden Lauf ab. Und wie lange ein Lauf
#: dauert, weiss man vorher nicht — das ist ja der Grund, warum es eine Wache gibt.
#: Es gibt darum keinen zulässigen Wert, und :func:`glb_zu_multipass` weist jeden ab.
#:
#: Die Zahl steht trotzdem hier, weil sie eine **Messung** ist und weil der Weg dorthin
#: lehrreich war: Sie war die Antwort auf die CPU-Messung und wäre auf der Maschine, die
#: wirklich rechnet, ein Werkzeug zur Zerstörung jedes Laufs über 98 Sekunden gewesen.
BLENDER_FRIST_MIN_S = 3 * BLENDER_TAKT_S


def anlauf_frist_s() -> float:
    """Der Anlauf, auf DIESE Maschine umgerechnet: :data:`ANLAUF_S` mal :func:`zeitfaktor`.

    **Warum der Anlauf gestreckt wird und der Herzschlagtakt nicht:** Der Takt misst einen
    Faden, den wir selbst starten — er schlägt auf jedem Gerät gleich schnell. Der Anlauf
    misst die Spanne davor, und die besteht aus Blender-Kaltstart und Python-Laden, also
    aus Rechenzeit. Auf einem langsameren Gerät wäre er sonst die Frist, die als erste
    zuschlägt, und zugleich die einzige, die sich nicht strecken lässt: Wer
    :data:`ZEITFAKTOR_ENV` setzt, dehnt heute jede Gesamtfrist — und stünde trotzdem vor
    einem Lauf, der beim kalten Start abgebrochen wird.

    Bei Faktor 1.0 kommt :data:`ANLAUF_S` **unverändert** zurück; die HomeStation sieht
    damit genau dieselbe Zahl wie bisher.

    Raises:
        SeamError: :data:`ZEITFAKTOR_ENV` ist unlesbar — dieselbe Abweisung wie bei jeder
            Gesamtfrist, aus demselben Grund: Eine Angabe, die nicht wirkt, darf nicht wie
            eine wirkende aussehen.
    """
    return _gesamtfrist(ANLAUF_S, was="ANLAUF_S")


def starter_mit_wache(wache=None, *, frist_s: float | None = None,
                      takt_s: float = TAKT_S, _schlaf=None, _popen=None, _uhr=None):
    """Einen Starter bauen, der während des Laufs auf **Stillstand** achtet.

    Der Rückgabewert hat dieselbe Gestalt wie :func:`_default_starte` — ``(cmd, timeout)``
    hinein, ``CompletedProcess`` heraus — und lässt sich darum überall dort einsetzen, wo
    dieses Modul ein ``_starte`` entgegennimmt. **Das ist der ganze Grund, warum es diese
    Naht gibt:** Die Überwachung ist ein *anderer Starter*, keine Änderung am Vertrag.

    Warum das nötig ist: :func:`subprocess.run` blockiert bis zum Ende. Wer während des
    Laufs etwas bemerken will, muss den Prozess selbst starten und nachsehen. Der
    Gesamt-Timeout bleibt daneben bestehen — er fängt den Fall, den keine Wache fängt:
    einen Lauf, der stetig vorankommt und trotzdem zu lange dauert.

    Args:
        wache: eine :class:`aiimaging.fortschritt.Wache` **mit eigener Quelle** (aus
            ``wache_fuer_datei`` oder ``wache_fuer_verzeichnis``). Eine Wache auf ein
            blosses Statuswort taugt hier nicht: Ein Subprozess sagt uns von sich aus
            nichts, und ein erfundenes Statuswort wäre der Selbstbetrug, gegen den
            ``fortschritt.py`` gebaut ist.
        frist_s: Statt einer eigenen Wache — dann wacht der Starter über **seine eigene
            Standardausgabe**. Das löst ein Henne-Ei-Problem: Die Ausgabedatei entsteht
            erst beim Start, eine von aussen gebaute Wache könnte ihren Pfad also gar
            nicht kennen. Je Aufruf entsteht eine frische Wache — eine wiederverwendete
            trüge die Stillstandsuhr des vorigen Laufs mit.
        takt_s: Abstand zwischen zwei Blicken.

    Genau eines von ``wache`` und ``frist_s`` ist anzugeben. Beides zugleich wäre eine
    stille Vorrangfrage, und keines von beidem hiesse „überwachen ohne zu sagen woran".

    Der Prozess wird **nur bei einem belegten Stillstand** beendet. Eine blosse Warnung
    beendet nichts — dieselbe Regel wie in :mod:`aiimaging.fortschritt`: Was nicht belegt
    ist, darf nicht verurteilen. Hier kommt das nicht vor, weil beide Quellen belegt
    sind; die Bedingung steht trotzdem im Code und nicht nur im Docstring.

    **Ausgaben laufen über temporäre Dateien**, nicht über Pipes. Wer bei ``PIPE`` pollt
    statt zu lesen, blockiert den Kindprozess, sobald der Puffer voll ist — und Blender
    ist gesprächig. Der Lauf bliebe dann stehen, und zwar durch die Wache, die den
    Stillstand verhindern soll.
    """
    if (wache is None) == (frist_s is None):
        raise SeamError(
            "starter_mit_wache braucht GENAU EINES von 'wache' und 'frist_s'. Beides "
            "zugleich wäre eine stille Vorrangfrage; keines von beidem hiesse "
            "überwachen, ohne zu sagen woran."
        )
    schlaf = _schlaf or time.sleep
    oeffne = _popen or subprocess.Popen
    uhr = _uhr or time.monotonic

    def starte(cmd: list[str], timeout: int) -> subprocess.CompletedProcess:
        with tempfile.TemporaryDirectory(prefix="aiimaging-lauf-") as tmp:
            aus = Path(tmp) / "stdout.txt"
            fehler = Path(tmp) / "stderr.txt"
            diese = wache if wache is not None else fortschritt.wache_fuer_datei(
                aus, frist_s=frist_s, anlauf_s=anlauf_frist_s(),
                name="Standardausgabe des Laufs", _uhr=_uhr)
            prozess = oeffne(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            faeden = [_giesse(prozess.stdout, aus), _giesse(prozess.stderr, fehler)]
            try:
                beginn = float(uhr())
                try:
                    while True:
                        code = prozess.poll()
                        if code is not None:
                            break
                        befund = diese.blick()
                        if befund["schwere"] == fortschritt.SCHWERE_FEHLER:
                            prozess.kill()
                            prozess.wait()
                            raise SeamError(
                                f"Lauf abgebrochen wegen Stillstand: {befund['detail']} "
                                + (
                                    f"Der Gesamt-Timeout ({timeout} s) wäre erst in "
                                    f"{max(0.0, timeout - (float(uhr()) - beginn)):.0f} s "
                                    f"gegriffen."
                                    if timeout is not None else
                                    "Eine Gesamtfrist gibt es bei diesem Lauf nicht — die "
                                    "Stillstandswache ist hier der einzige Riegel, und sie "
                                    "hat gegriffen."
                                )
                            )
                        # `timeout is None` heisst KEINE GESAMTFRIST — nicht «null» und
                        # nicht «Vorgabe». Dann urteilt allein die Stillstandswache, und
                        # das ist auf einer langsamen Maschine die richtige Aufteilung:
                        # Die Wache misst, OB sich etwas bewegt; die Gesamtfrist misst,
                        # WIE LANGE es dauert, und das ist eine Aussage ueber die
                        # Maschine. Wer hier ohne Frist laeuft, laeuft nicht unbewacht —
                        # er laeuft ohne Budget.
                        if timeout is not None and float(uhr()) - beginn > timeout:
                            prozess.kill()
                            prozess.wait()
                            raise subprocess.TimeoutExpired(cmd, timeout)
                        schlaf(takt_s)
                except BaseException:
                    if prozess.poll() is None:
                        prozess.kill()
                        prozess.wait()
                    raise
            finally:
                for faden in faeden:
                    if faden is not None:
                        faden.join(timeout=30)
            return subprocess.CompletedProcess(
                cmd, prozess.returncode,
                aus.read_text(encoding="utf-8", errors="replace")
                if aus.exists() else "",
                fehler.read_text(encoding="utf-8", errors="replace")
                if fehler.exists() else "",
            )

    return starte


def _giesse(quelle, ziel: Path):
    """Einen Ausgabestrom **laufend** in eine Datei giessen, in einem eigenen Faden.

    Zwei Fliegen mit einer Klappe, und beide sind gemessen:

    **Erstens** läuft der Puffer nie voll. Wer bei ``PIPE`` nur pollt statt zu lesen,
    blockiert den Kindprozess, sobald der Puffer voll ist — der Lauf bliebe stehen, und
    zwar durch genau die Wache, die den Stillstand verhindern soll. Ein Faden, der
    ununterbrochen liest, kann das nicht passieren.

    **Zweitens** wächst die Datei genau dann, wenn der Prozess schreibt. Sie ist damit
    dasselbe belegte Fortschrittszeichen wie eine echte Umleitung — ohne deren Preis.

    Und der Preis wäre hoch. Am 19.08.2026 hat die HomeStation gemessen: Das
    Snap-Paket von **Blender 5.2.0 LTS** — das einzige dort mit OptiX und CUDA —
    **beendet sich bei einer Umleitung nach `>` in eine Datei nach 1,3 Sekunden mit
    Rückgabewert 0, ohne Ausgabe und ohne Bild.** Gegengeprüft an vier Ablageorten,
    jedes Mal null Byte, jedes Mal kein Bild. Über eine Pipe rendert dasselbe Blender
    einwandfrei.

    Ein Erfolgsmeldung ohne Ergebnis ist die teuerste Sorte Fehler, die dieses Projekt
    kennt. Diese Funktion ist die Antwort darauf.

    Returns:
        Den laufenden Faden, oder ``None``, wenn es nichts zu giessen gibt (der Fall bei
        Test-Attrappen ohne echte Ströme).
    """
    if quelle is None:
        return None

    # `read1` gibt zurück, was DA ist, statt auf die volle Blockgrösse zu warten. Damit
    # wächst die Datei so prompt wie bei byteweisem Lesen, ohne dessen Preis — zwei
    # Millionen Systemaufrufe für zwei Megabyte. Attrappen ohne `read1` fallen auf `read`
    # zurück.
    lies = getattr(quelle, "read1", None) or quelle.read

    def giessen():
        try:
            with open(ziel, "wb") as datei:
                while True:
                    block = lies(65536)
                    if not block:
                        break
                    datei.write(block)
                    datei.flush()
        except (OSError, ValueError):
            return
        finally:
            try:
                quelle.close()
            except Exception:      # noqa: BLE001 — beim Aufräumen zählt nur, dass es endet
                pass

    faden = threading.Thread(target=giessen, daemon=True)
    faden.start()
    return faden


def finde_ifc_python() -> str:
    """Pfad zum Python des `.venv-ifc`.

    Reihenfolge: Umgebungsvariable, dann das venv im Projektwurzelverzeichnis. Bewusst
    **kein** Rückfall auf `sys.executable` — das wäre genau der Fehlgriff, den die
    Prozessgrenze verhindern soll: ifcopenshell (und damit GPL-CGAL) liefe dann im
    Produkt-Environment.
    """
    if (env := os.environ.get("AIIMAGING_IFC_PYTHON")):
        return env
    kandidat = Path(__file__).resolve().parents[2] / ".venv-ifc" / "bin" / "python"
    if kandidat.exists():
        return str(kandidat)
    raise SeamError(
        ".venv-ifc nicht gefunden. Anlegen mit:\n"
        "    python3 -m venv .venv-ifc && .venv-ifc/bin/pip install ifcopenshell trimesh numpy\n"
        "Oder AIIMAGING_IFC_PYTHON setzen. Ein Rückfall auf das Produkt-Python findet "
        "bewusst nicht statt — er würde GPL-Code in diesen Prozess holen."
    )


def finde_blender() -> str:
    """Pfad zum Blender-Binary (Umgebungsvariable, dann PATH, dann /opt/blender)."""
    if (env := os.environ.get("AIIMAGING_BLENDER")):
        return env
    if (gefunden := shutil.which("blender")):
        return gefunden
    if (opt := Path("/opt/blender/blender")).exists():
        return str(opt)
    raise SeamError(
        "Blender nicht gefunden. AIIMAGING_BLENDER setzen oder blender in den PATH legen."
    )


# ======================================================================================
# DIE SPLAT-BRÜCKE — Splat → Netz (Owner-Entscheid 79, 13.10.2026)
# ======================================================================================
#
# **Anlass:** Der Splat ging bis hierher als harte Kugeln ins Bild, und das Bildmodell malte
# daraus «Konfetti» (`auf-20261008-271` bis `-274`). gsplat rendert ihn richtig, Open3D
# verschmilzt die Tiefen zu einem farbigen Netz, Blender lädt das Netz wie ein Objekt
# (`aiimaging.kontext_netz`, `runners/splat_zu_netz_runner.py`). Beides läuft im
# `.venv-splat`, als Subprozess — dieselbe Grenze wie bei IfcOpenShell, hier wegen des
# Gewichts (torch, CUDA) und nicht wegen der Lizenz (alle drei permissiv, siehe NOTICE).

#: Die Umgebungsvariable für das Python des `.venv-splat`.
SPLAT_PYTHON_ENV = "AIIMAGING_SPLAT_PYTHON"

#: Die Umgebungsvariable für den Ablageort der Netze (Speicher nach Inhalt).
SPLAT_SPEICHER_ENV = "AIIMAGING_SPLAT_NETZ_SPEICHER"

#: Die Umgebungsvariable für die COLMAP-Aufnahme des Splats (``sparse/0``), für die HomeStation
#: und den Dienst. Seit 13.10.2026 (nach ``auf-20261013-275``): Die Blickwinkel kommen aus der
#: Aufnahme, wenn es sie gibt (:func:`finde_aufnahme`).
SPLAT_AUFNAHME_ENV = "AIIMAGING_SPLAT_AUFNAHME"

#: Die Umgebungsvariable für den Ordner der **Masken** einer Aufnahme, wenn sie nicht nach der
#: Konvention neben ihr liegen (:func:`aiimaging.kontext_netz.masken_kandidaten`). Seit
#: 13.10.2026 (nach ``auf-20261013-276``). Sie gilt nur zusammen mit einer Aufnahme — Masken
#: ohne die Posen ihres Laufs sind wertlos.
SPLAT_MASKEN_ENV = "AIIMAGING_SPLAT_MASKEN"

#: Gesamtfrist eines Brückenlaufs in Sekunden. GESETZT, nicht gemessen (13.10.2026): Rendern
#: von 48 Blickwinkeln mit gsplat dauert auf einer Desktop-GPU Sekunden, die TSDF eines
#: Strassenraums mit 5-cm-Voxeln auf der CPU eher Minuten. 30 Minuten lassen Luft für einen
#: grossen Splat und begrenzen einen hängenden Lauf. Wie alle Gesamtfristen über
#: :data:`ZEITFAKTOR_ENV` auf langsamere Geräte umgerechnet. Messauftrag am Heim-PC.
GESAMTFRIST_SPLAT_S = 1800


def finde_splat_python() -> str:
    """Pfad zum Python des `.venv-splat` — dasselbe Muster wie :func:`finde_ifc_python`.

    Reihenfolge: :data:`SPLAT_PYTHON_ENV`, dann `.venv-splat` im Projektwurzelverzeichnis.
    **Kein Rückfall auf `sys.executable`**: torch, gsplat und open3d gehören nicht ins
    Produkt-venv (Regel 4), und ein Rückfall hiesse, dass sie dort gesucht würden.

    Anders als beim IFC-Python wird die Variable **auf Vorhandensein geprüft**: Fehlt die
    Brücke, zeichnet der Aufrufer die Umgebung als Notlösung — und dafür muss ein Tippfehler
    in der Variable genauso laut «nicht eingerichtet» heissen wie ein fehlendes venv, statt
    erst im Subprozess als unverständlicher Startfehler aufzutauchen.

    Raises:
        SeamError: nicht eingerichtet — mit dem Weg, wie es eingerichtet wird.
    """
    if (env := os.environ.get(SPLAT_PYTHON_ENV)):
        if Path(env).exists():
            return env
        raise SeamError(f"{SPLAT_PYTHON_ENV} zeigt auf eine Datei, die es nicht gibt "
                        f"({Path(env).name!r}). Die Splat-Bruecke ist damit nicht "
                        f"eingerichtet; siehe betrieb/SPLAT_BRUECKE.md.")
    kandidat = Path(__file__).resolve().parents[2] / ".venv-splat" / "bin" / "python"
    if kandidat.exists():
        return str(kandidat)
    raise SeamError(
        ".venv-splat nicht gefunden — die Splat-Bruecke ist nicht eingerichtet. Anlegen mit "
        "betrieb/splat-umgebung.sh (Anleitung: betrieb/SPLAT_BRUECKE.md), oder "
        f"{SPLAT_PYTHON_ENV} setzen. Ein Rueckfall auf das Produkt-Python findet bewusst "
        "nicht statt: torch, gsplat und open3d gehoeren nicht ins Produkt.")


def _splat_speicher(speicher) -> Path:
    if speicher is not None:
        return Path(speicher)
    if (env := os.environ.get(SPLAT_SPEICHER_ENV)):
        return Path(env)
    wurzel = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    return Path(wurzel) / "aiimaging" / "splat-netz"


def splat_schluessel(sha256_splat: str, parameter: dict,
                     sha256_aufnahme: str | None = None,
                     sha256_masken: str | None = None) -> str:
    """Der Speicherschlüssel eines Netzes: sha256 des Splats **plus** aller Parameter **plus**
    der Aufnahme, wenn eine die Blickwinkel stellt.

    Der Inhalt, nicht der Pfad (derselbe Grund wie ``kette.EINGABEDATEIEN``): Ein neu
    aufgenommener Splat unter altem Namen ist kein Treffer, und derselbe Splat an einem
    anderen Ort ist einer. Ebenso die Aufnahme (13.10.2026): Andere Kameras ergeben ein
    anderes Netz (:func:`aiimaging.kontext_netz.aufnahme_fingerabdruck`). Und die Masken
    (13.10.2026, nach ``auf-20261013-276``): Sie blenden Bildpunkte aus, andere Masken
    ergeben ein anderes Netz (:func:`aiimaging.kontext_netz.masken_fingerabdruck`). Ohne
    Masken bleibt der Schlüssel, wie er ohne dieses Feld war.
    """
    import hashlib

    inhalt = {"splat": sha256_splat, "parameter": parameter}
    if sha256_aufnahme is not None:
        inhalt["aufnahme"] = sha256_aufnahme
    if sha256_masken is not None:
        inhalt["masken"] = sha256_masken
    text = json.dumps(inhalt, sort_keys=True, ensure_ascii=True)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


#: Wie der Vermerk sagt, woher die Aufnahme kam — ohne Pfad (Regel 3).
AUFNAHME_PARAMETER, AUFNAHME_UMGEBUNG = "parameter", "umgebung"
AUFNAHME_NEBEN_SPLAT, AUFNAHME_KEINE = "neben dem splat", "keine"


def finde_aufnahme(ply, aufnahme=None) -> tuple[Path | None, str, str | None]:
    """Die COLMAP-Aufnahme zu einem Splat — nach einer **Konvention**, nicht aus dem Vertrag.

    **Anlass** (13.10.2026, ``auf-20261013-275``): Die Blickwinkel sollen aus den Kameras der
    Aufnahme kommen. ``RenderScene.context`` hat dafür kein Feld, und ein Vertragsfeld ist
    eine eigene Frage. Bis dahin gilt, in dieser Reihenfolge:

    1. ``aufnahme=`` ausdrücklich — dann **muss** es eine Aufnahme sein (sonst Fehler: Wer sie
       nennt, will sie, und ein stiller Ring wäre eine Überraschung);
    2. :data:`SPLAT_AUFNAHME_ENV` — für die HomeStation und den Dienst; zeigt sie ins Leere,
       wird weitergesucht und der Grund vermerkt;
    3. neben dem Splat (:func:`aiimaging.kontext_netz.aufnahme_kandidaten`): ``sparse/0``
       daneben, eine Ebene höher, oder ``<stamm>.colmap/``.

    Ob die Aufnahme **zum Splat passt**, prüft erst der Runner (Gleichheitsprüfung); eine
    Umgebungsvariable, die für alle Splats gilt, kann zu einem fremden zeigen.

    Returns:
        ``(ordner | None, art, grund | None)`` — ``art`` ist einer der Werte
        ``"parameter"``, ``"umgebung"``, ``"neben dem splat"``, ``"keine"``.

    Raises:
        SeamError: ``aufnahme=`` zeigt auf keinen COLMAP-Ordner.
    """
    from aiimaging import kontext_netz as _kn

    if aufnahme is not None:
        if not _kn.ist_aufnahme_ordner(aufnahme):
            raise SeamError(f"aufnahme={Path(aufnahme).name!r} ist kein COLMAP-Ordner "
                            "(images und cameras als .bin oder .txt fehlen).")
        return Path(aufnahme), AUFNAHME_PARAMETER, None
    grund = None
    if (env := os.environ.get(SPLAT_AUFNAHME_ENV)):
        if _kn.ist_aufnahme_ordner(env):
            return Path(env), AUFNAHME_UMGEBUNG, None
        grund = (f"{SPLAT_AUFNAHME_ENV} zeigt auf keinen COLMAP-Ordner "
                 f"({Path(env).name!r}); neben dem Splat gesucht.")
    for kandidat in _kn.aufnahme_kandidaten(ply):
        if _kn.ist_aufnahme_ordner(kandidat):
            return kandidat, AUFNAHME_NEBEN_SPLAT, grund
    return None, AUFNAHME_KEINE, grund


def splat_zu_netz(ply, ziel=None, *, matrix=None, aufloesung: int | None = None,
                  blickwinkel: int | None = None, voxel_m: float | None = None,
                  renderer: str = "gsplat", speicher=None, aufnahme=None,
                  masken=None, tiefenfilter=None,
                  timeout: float = GESAMTFRIST_SPLAT_S, _starte=None) -> dict:
    """Splat (3DGS-PLY) → farbiges Netz (PLY), über den Subprozess im `.venv-splat`.

    **Zwischengespeichert nach sha256 des Splats plus Parametern** (:func:`splat_schluessel`):
    Der Abholer rechnet den Multipass je Kamera; das Netz desselben Splats entsteht einmal.

    Args:
        ply: der Splat.
        ziel: Wohin das Netz zusätzlich kopiert wird; ``None`` heisst, es bleibt im Speicher
            und ``netz_ply`` zeigt dorthin.
        matrix: die Verortung (16 Zahlen zeilenweise, glTF-Welt) oder ``None``. **Das Netz
            entsteht trotzdem ohne Matrix**, im System des Splats — gebraucht wird sie nur
            für «oben» und den Massstab (:func:`aiimaging.kontext_netz.oben_und_massstab`):
            Augenhöhe und Voxel sind Meter der Welt.
        aufloesung, blickwinkel, voxel_m: ``None`` heisst die gesetzte Vorgabe aus
            :mod:`aiimaging.kontext_netz`.
        renderer: ``"gsplat"`` (echt) oder ``"cpu-probe"`` (nur Proben, siehe Runner).
        speicher: Ablageort; sonst :data:`SPLAT_SPEICHER_ENV`, sonst
            ``~/.cache/aiimaging/splat-netz``.
        aufnahme: der COLMAP-Ordner der Aufnahme; ``None`` heisst: nach der Konvention
            suchen (:func:`finde_aufnahme`). Gefunden, geht er an den Runner, und sein
            Inhalt steht im Speicherschlüssel.
        masken: der Ordner der Masken zur Aufnahme; ``None`` heisst :data:`SPLAT_MASKEN_ENV`,
            sonst neben der Aufnahme suchen (:func:`aiimaging.kontext_netz.finde_masken`).
            Nur mit Aufnahme; ihr Inhalt steht im Speicherschlüssel.
        tiefenfilter: die eingeschalteten Tiefenfilter; ``None`` heisst alle
            (:data:`aiimaging.kontext_netz.TIEFENFILTER`), ``"keine"`` nur für Vergleiche.

    Returns:
        Der Bericht des Runners, ergänzt um ``netz_ply`` (Pfad, nur für den Multipass —
        geht nie nach aussen), ``netz.sha256``, ``splat.sha256``,
        ``aufnahme.quelle``/``aufnahme.sha256`` (ohne Pfad) und
        ``zwischenspeicher = {treffer, schluessel}``.

    Raises:
        SeamError: nicht eingerichtet, Datei fehlt, Lauf gescheitert oder ohne Netz.
    """
    from aiimaging import kontext_netz as _kn

    starte = _starte or _default_starte
    frist = _gesamtfrist(timeout, was="timeout")
    if frist is None:
        raise SeamError("timeout=None gibt es fuer die Splat-Bruecke nicht: Der Runner "
                        "schreibt seinen Bericht erst am Ende, und ohne Gesamtfrist waere "
                        "ein haengender Lauf durch nichts begrenzt.")
    # ZUERST DIE EINRICHTUNG, DANN DIE DATEI — dieselbe Reihenfolge wie bei `ifc_zu_glb`.
    splat_python = finde_splat_python()
    try:
        fingerabdruck = _kontext.fingerabdruck(ply)
        m = None if matrix is None else _kontext.pruefe_matrix(matrix)
        oben, massstab = _kn.oben_und_massstab(m)
        parameter = _kn.netz_parameter(
            aufloesung=_kn.AUFLOESUNG_PX if aufloesung is None else aufloesung,
            je_kreis=_kn.BLICKWINKEL_JE_KREIS if blickwinkel is None else blickwinkel,
            voxel_m=_kn.VOXEL_M if voxel_m is None else voxel_m,
            oben=oben, massstab=massstab, renderer=renderer, tiefenfilter=tiefenfilter)
        aufnahme_ordner, aufnahme_art, aufnahme_grund = finde_aufnahme(ply, aufnahme)
        aufnahme_sha = (None if aufnahme_ordner is None
                        else _kn.aufnahme_fingerabdruck(aufnahme_ordner)["sha256"])
    except (_kontext.KontextError, _kn.KontextNetzError) as fehler:
        raise SeamError(f"Splat-Bruecke: {fehler}") from fehler
    masken_fund, masken_vermerk = _finde_masken(aufnahme_ordner, masken)
    masken_sha = _kn.masken_fingerabdruck(masken_fund)

    schluessel = splat_schluessel(fingerabdruck["sha256"], parameter, aufnahme_sha,
                                  masken_sha)
    ordner = _splat_speicher(speicher) / schluessel
    netz = ordner / "netz.ply"
    bericht_datei = ordner / "bericht.json"

    bericht = _splat_aus_speicher(netz, bericht_datei)
    if bericht is not None:
        bericht["zwischenspeicher"] = {"treffer": True, "schluessel": schluessel}
    else:
        ordner.mkdir(parents=True, exist_ok=True)
        # IN EINEN NEBENORDNER RECHNEN UND ERST AM ENDE UMBENENNEN: Ein abgebrochener Lauf
        # hinterliesse sonst ein halbes Netz unter dem richtigen Namen — und das waere beim
        # naechsten Mal ein Treffer.
        # EIN GESCHEITERTER LAUF HINTERLAESST KEINEN LEEREN SCHLUESSEL-ORDNER (auf-20261013-277
        # Fehler 5) — ein leerer Ordner saehe in der Ablage aus wie ein angefangenes Netz.
        try:
            with tempfile.TemporaryDirectory(dir=ordner, prefix="lauf-") as roh:
                roh_netz, roh_bericht = Path(roh) / "netz.ply", Path(roh) / "bericht.json"
                cmd = [splat_python, str(SPLAT_RUNNER), str(ply), str(roh_netz),
                       "--report", str(roh_bericht),
                       "--aufloesung", str(parameter["aufloesung"]),
                       "--blickwinkel", str(parameter["blickwinkel_je_kreis"]),
                       "--voxel-m", repr(parameter["voxel_m"]),
                       # `=` und kein Leerzeichen (auf-20261013-275): Am echten Splat beginnt
                       # die Hochachse mit Minus, und argparse hielt den Wert fuer einen Schalter.
                       "--oben=" + ",".join(repr(k) for k in parameter["oben"]),
                       "--massstab", repr(parameter["massstab"]),
                       "--renderer", renderer,
                       "--tiefenfilter=" + (",".join(parameter["tiefenfilter"]) or "keine")]
                if aufnahme_ordner is not None:
                    # Mit `=` wie bei `--oben` (auf-20261013-275): Ein Pfad darf mit Minus beginnen.
                    cmd.append("--aufnahme=" + str(aufnahme_ordner))
                    # DIE MASKEN AUSDRUECKLICH (13.10.2026): Die Naht hat sie gesucht und ihren
                    # Inhalt in den Schluessel genommen; der Runner sucht nicht noch einmal, sonst
                    # koennten Schluessel und Netz auf verschiedenen Masken beruhen.
                    cmd.append("--masken=" + (str(masken_fund["ordner"]) if masken_fund["gefunden"]
                                              else "keine"))
                ergebnis = starte(cmd, frist)
                if ergebnis.returncode != 0:
                    raise SeamError(f"Splat→Netz fehlgeschlagen (Code {ergebnis.returncode}):\n"
                                    f"{_fehlertext(ergebnis, bericht=roh_bericht)}")
                try:
                    bericht = json.loads(roh_bericht.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError):
                    try:
                        bericht = json.loads(ergebnis.stdout)
                    except (json.JSONDecodeError, TypeError) as fehler:
                        raise SeamError(f"Splat-Runner lieferte keinen lesbaren Bericht: "
                                        f"{fehler}") from fehler
                if not isinstance(bericht, dict) or bericht.get("status") != "ok":
                    grund = bericht.get("error") if isinstance(bericht, dict) else repr(bericht)
                    raise SeamError(f"Splat-Runner meldet keinen Erfolg: {grund}")
                # NACHSEHEN STATT GLAUBEN: Ein Erfolg ohne Netz ist ein Fehlschlag.
                try:
                    kennzahlen = _kn.netz_kennzahlen(roh_netz)
                except _kn.KontextNetzError as fehler:
                    raise SeamError(f"Splat-Runner meldete Erfolg, aber: {fehler}") from fehler
                bericht.setdefault("netz", {})
                bericht["netz"].update({"datei": netz.name, "sha256": kennzahlen["sha256"],
                                        "bytes": kennzahlen["bytes"]})
                bericht.setdefault("splat", {})
                bericht["splat"].update({"datei": fingerabdruck["datei"],
                                         "sha256": fingerabdruck["sha256"],
                                         "bytes": fingerabdruck["bytes"]})
                bericht["parameter"] = parameter
                bericht.setdefault("blickwinkel_quelle", "ring")
                vermerk = bericht.get("aufnahme")
                bericht["aufnahme"] = vermerk if isinstance(vermerk, dict) else {}
                bericht["aufnahme"].update({"quelle": aufnahme_art, "sha256": aufnahme_sha,
                                            "suche_grund": aufnahme_grund})
                vermerk_m = bericht.get("masken")
                bericht["masken"] = vermerk_m if isinstance(vermerk_m, dict) else {}
                bericht["masken"].update(dict(masken_vermerk, sha256=masken_sha))
                os.replace(roh_netz, netz)
                bericht_datei.write_text(json.dumps(bericht, ensure_ascii=False, indent=1),
                                         encoding="utf-8")
        except BaseException:
            try:
                ordner.rmdir()                       # nur, wenn leer
            except OSError:
                pass
            raise
        bericht["zwischenspeicher"] = {"treffer": False, "schluessel": schluessel}

    ausgabe = netz
    if ziel is not None:
        ausgabe = Path(ziel)
        ausgabe.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(netz, ausgabe)
    bericht["netz_ply"] = str(ausgabe)
    return bericht


def _finde_masken(aufnahme_ordner, masken) -> tuple[dict, dict]:
    """Die Masken zur Aufnahme — und ein Vermerk ohne Pfad (Regel 3).

    Reihenfolge wie bei der Aufnahme: ``masken=`` ausdrücklich, dann
    :data:`SPLAT_MASKEN_ENV`, dann neben der Aufnahme. **Ohne Aufnahme keine Masken**: Sie
    gehören zu den Bildern eines Laufs, und nur dessen Posen sagen, wo ein Bildpunkt liegt
    (Auskunft der HomeStation, 13.10.2026: Masken eines anderen Laufs derselben Szene passen
    nur dem Namen nach). Eine unlesbare Aufnahme heisst hier «keine Masken» — ob sie taugt,
    urteilt der Runner.
    """
    from aiimaging import kontext_netz as _kn

    leer = {"gefunden": False, "art": None, "ordner": None, "dateien": {}, "json": None,
            "bilder": 0}
    if aufnahme_ordner is None:
        return leer, {"gefunden": False, "quelle": "keine aufnahme", "anzahl": 0}
    ordner, quelle = None, "neben der aufnahme"
    if masken is not None:
        ordner, quelle = Path(masken), "parameter"
    elif (env := os.environ.get(SPLAT_MASKEN_ENV)):
        ordner, quelle = Path(env), "umgebung"
    try:
        namen = [b["name"] for b in _kn.lies_aufnahme(aufnahme_ordner)["bilder"].values()]
    except _kn.KontextNetzError:
        return leer, {"gefunden": False, "quelle": quelle, "anzahl": 0,
                      "grund": "Aufnahme nicht lesbar"}
    fund = _kn.finde_masken(aufnahme_ordner, namen, ordner)
    if masken is not None and not fund["gefunden"]:
        raise SeamError(f"masken={Path(masken).name!r}: keine Maske zu einem Bild der "
                        "Aufnahme (Bildname, Bildname + .png oder Stamm + .png).")
    return fund, {"gefunden": fund["gefunden"], "quelle": quelle,
                  "lage": fund["art"], "anzahl": len(fund["dateien"]),
                  "bilder": fund["bilder"], "maske_json": fund["json"] is not None}


def _splat_aus_speicher(netz: Path, bericht_datei: Path) -> dict | None:
    """Ein abgelegtes Netz — oder ``None``, wenn der Eintrag nicht hält, was er zusagt.

    Geprüft wird, dass der Bericht lesbar ist und ``ok`` sagt, und dass das Netz da ist und
    **dieselbe Prüfsumme** trägt wie im Bericht. Ein aufgeräumter Ordner oder ein halb
    überschriebenes Netz ist kein Treffer, sondern wird neu gerechnet.
    """
    from aiimaging import kontext_netz as _kn

    if not (netz.is_file() and bericht_datei.is_file()):
        return None
    try:
        bericht = json.loads(bericht_datei.read_text(encoding="utf-8"))
        if not isinstance(bericht, dict) or bericht.get("status") != "ok":
            return None
        if _kn.netz_kennzahlen(netz)["sha256"] != (bericht.get("netz") or {}).get("sha256"):
            return None
    except (OSError, json.JSONDecodeError, _kn.KontextNetzError):
        return None
    return bericht


def _pfade_gekuerzt(text: str) -> str:
    """Absolute Pfade in einem Satz auf ihren Dateinamen kürzen — Regel 3.

    Der Grund eines gescheiterten Brückenlaufs geht in den Befund, und ein Satz aus einem
    fremden Prozess (Traceback, Fehlermeldung) trägt gern den ganzen Pfad mit Benutzerkonto.
    """
    import re

    return re.sub(r"(?:/[^\s'\"/:]+)+/([^\s'\"/:]+)", r"\1", str(text))


def _realityscan_versuch(kontext_ply, aufnahme, realityscan_lauf) -> dict:
    """Der erste Weg von :func:`kontext_vorbereiten`: RealityScan (Owner-Entscheid 81).

    Nur, wenn eingeschaltet **und** eingerichtet **und** eine Aufnahme zum Splat gefunden
    **und** ihre Fotos da sind; sonst ein Grund ohne Pfad und eine Ursache
    (``realityscan.URSACHE_*``), und der offene Weg läuft.

    Returns:
        ``{bericht | None, art, grund, ursache}``.
    """
    from aiimaging import realityscan as _rs

    e = _rs.einrichtung()                     # «aus» ist einer ihrer Gründe
    if not e["bereit"]:
        return {"bericht": None, "art": None, "grund": e["grund"], "ursache": e["ursache"]}
    try:
        ordner, art, _such_grund = finde_aufnahme(kontext_ply, aufnahme)
    except SeamError as fehler:
        return {"bericht": None, "art": None, "ursache": _rs.URSACHE_AUFNAHME,
                "grund": _pfade_gekuerzt(str(fehler))[:400]}
    if ordner is None:
        return {"bericht": None, "art": art, "ursache": _rs.URSACHE_AUFNAHME,
                "grund": "Keine COLMAP-Aufnahme zum Splat gefunden (Parameter, "
                         f"{SPLAT_AUFNAHME_ENV} oder neben dem Splat)."}
    fund = _rs.finde_bilder(ordner)
    if not fund["gefunden"]:
        return {"bericht": None, "art": art, "ursache": _rs.URSACHE_BILDER,
                "grund": fund["grund"]}
    lauf = realityscan_lauf or _rs.realityscan_zu_netz
    try:
        bericht = lauf(ordner, bilder=fund["ordner"], splat=kontext_ply)
    except _rs.RealityScanError as fehler:
        return {"bericht": None, "art": art, "ursache": fehler.ursache,
                "grund": _rs.ohne_pfade(fehler.grund)[:400]}
    except Exception as fehler:               # noqa: BLE001 — Rückfall statt Abbruch, gesagt
        return {"bericht": None, "art": art, "ursache": _rs.URSACHE_LAUF,
                "grund": _rs.ohne_pfade(f"{type(fehler).__name__}: {fehler}")[:400]}
    return {"bericht": bericht, "art": art, "grund": None, "ursache": None}


def kontext_vorbereiten(kontext_ply, *, matrix=None, aufnahme=None,
                        _splat_zu_netz=None, _realityscan=None) -> dict:
    """Was als Umgebung in den Multipass geht: das **Netz** — oder, als Notlösung, die Kugeln.

    Gemeinsam für Abholer und Kette (``kette._fuehre_multipass``), damit beide Wege dieselbe
    Entscheidung treffen.

    * Ist ``kontext_ply`` schon ein Netz (PLY mit Flächen, oder ein OBJ mit Flächen — seit
      Fassung 3 der RealityScan-Brücke), geht es unverändert durch.
    * **Sonst zuerst RealityScan** (Owner-Entscheid 81, 13.10.2026): wenn eingeschaltet und
      eingerichtet (:func:`aiimaging.realityscan.einrichtung`), eine Aufnahme gefunden
      (:func:`finde_aufnahme`) und ihre Fotos da sind (:func:`aiimaging.realityscan.finde_bilder`)
      — und nur, wenn das Netz bei der Aufnahme und beim Splat liegt (Lageprüfung). Dann steht
      :data:`aiimaging.realityscan.SATZ_REALITYSCAN` als ``hinweis`` da: Die Umgebung stammt
      aus einem Programm, das nicht im Produkt ist.
    * Sonst der **offene Weg**: :func:`splat_zu_netz` (zwischengespeichert) — mit der Aufnahme
      aus ``aufnahme=`` oder nach der Konvention von :func:`finde_aufnahme`.
    * **Fehlt die Brücke oder scheitert sie, bleibt es beim Kugel-Weg** (Owner-Auftrag
      13.10.2026) — und das wird gesagt: ``hinweis`` ist ein Satz für
      ``verdict.hinweise``. Ein stiller Rückfall sähe aus wie das neue Bild.

    Returns:
        ``{ply, weg: "realityscan"|"netz"|"kugeln", netz: Kennzahlen|None, grund: str|None,
        hinweis: str|None, realityscan_grund: str|None, realityscan_ursache: str|None}`` —
        ``ply`` ist der Pfad für den Multipass (nie nach aussen); ``realityscan_grund`` sagt
        ohne Pfad, warum RealityScan nicht benutzt wurde.
    """
    from aiimaging import kontext_netz as _kn
    from aiimaging import realityscan as _rs

    try:
        if _kn.art_der_datei(kontext_ply) == "netz":
            kennzahlen = _kn.netz_kennzahlen(kontext_ply)
            return {"ply": str(kontext_ply), "weg": "netz", "grund": None, "hinweis": None,
                    "realityscan_grund": "Netz geliefert — nichts zu rechnen.",
                    "realityscan_ursache": _rs.URSACHE_GELIEFERT,
                    "netz": {"ecken": kennzahlen["ecken"], "dreiecke": kennzahlen["dreiecke"],
                             "sha256": kennzahlen["sha256"], "quelle": "geliefert"}}
    except (_kn.KontextNetzError, OSError):
        pass                                  # kein lesbares Netz — dann wie ein Splat

    # ERST REALITYSCAN, DANN DER OFFENE WEG, DANN DIE KUGELN (Entscheid 81, 13.10.2026).
    # Der offene Weg deckt am echten Splat ~10 % der Umgebung (auf-20261013-276/-277);
    # RealityScan rechnet aus den Fotos. Es ist nie Voraussetzung (Auflage 3): Jeder
    # Grund, es nicht zu nehmen, fuehrt hierunter weiter.
    rs = _realityscan_versuch(kontext_ply, aufnahme, _realityscan)
    if rs["bericht"] is not None:
        b = rs["bericht"]
        n = b.get("netz") or {}
        lage = b.get("lage") or {}
        # `ply` HEISST SO SEIT ENTSCHEID 76 — es ist der Pfad der Datei fuer den Multipass, seit
        # Fassung 3 der Bruecke (14.10.2026) auch ein texturiertes OBJ (MTL und Bilder liegen
        # daneben). `netz_datei` ist der neue Name im Bericht der Bruecke, `netz_ply` der alte.
        return {"ply": b.get("netz_datei") or b["netz_ply"], "weg": _rs.WEG, "grund": None,
                "hinweis": _rs.SATZ_REALITYSCAN, "realityscan_grund": None,
                "realityscan_ursache": None,
                "netz": {"ecken": n.get("ecken"), "dreiecke": n.get("dreiecke"),
                         "sha256": n.get("sha256"), "quelle": _rs.WEG,
                         # Textur (OBJ) oder Eckfarben (PLY) — und, bei Eckfarben, warum.
                         "art": n.get("art") or b.get("art") or _rs.ART_ECKFARBEN,
                         "format": n.get("format"),
                         "texturen": [{k: t.get(k) for k in ("datei", "breite", "hoehe", "bytes")}
                                      for t in (n.get("texturen") or ())],
                         "dateien": n.get("dateien"), "sha256_alle": n.get("sha256_alle"),
                         "hinweise": list(b.get("hinweise") or ()),
                         "programm_fassung": (b.get("programm") or {}).get("fassung"),
                         "vereinfacht": n.get("vereinfacht"),
                         # Farben und Deckel (Fassung 2 der Bruecke) — bis 14.10. nur im
                         # Speicher-Bericht, im Urteil fehlte es (M2 aus 278).
                         "bereinigung": b.get("bereinigung"),
                         "rechenzeit_s": (b.get("zeiten_s") or {}).get("lauf_s"),
                         "aufnahme": rs["art"],
                         "bilder": (b.get("bilder") or {}).get("anzahl"),
                         "lage": {k: lage.get(k) for k in ("nah_colmap", "nah_splat",
                                                           "massstab", "mitte_rel")},
                         "zwischenspeicher_treffer": (b.get("zwischenspeicher")
                                                      or {}).get("treffer")}}
    rs_vermerk = {"realityscan_grund": rs["grund"], "realityscan_ursache": rs["ursache"]}

    brueckenlauf = _splat_zu_netz or splat_zu_netz
    try:
        bericht = brueckenlauf(kontext_ply, matrix=matrix, aufnahme=aufnahme)
    except SeamError as fehler:
        nicht_eingerichtet = "nicht eingerichtet" in str(fehler)
        return {"ply": str(kontext_ply), "weg": "kugeln", "netz": None,
                "grund": _pfade_gekuerzt(str(fehler))[:400],
                "hinweis": (_kn.SATZ_KUGELN_NICHT_EINGERICHTET if nicht_eingerichtet
                            else _kn.SATZ_KUGELN_GESCHEITERT), **rs_vermerk}
    except Exception as fehler:               # noqa: BLE001 — Rückfall statt Abbruch, gesagt
        return {"ply": str(kontext_ply), "weg": "kugeln", "netz": None,
                "grund": _pfade_gekuerzt(f"{type(fehler).__name__}: {fehler}")[:400],
                "hinweis": _kn.SATZ_KUGELN_GESCHEITERT, **rs_vermerk}
    n = bericht.get("netz") or {}
    bw = bericht.get("blickwinkel") or {}
    parameter = bericht.get("parameter") or {}
    auf = bericht.get("aufnahme") or {}
    # Warum der Ring, obwohl eine Aufnahme da war — ein Satz ohne Pfad (Regel 3).
    auf_grund = auf.get("grund") or auf.get("suche_grund")
    return {"ply": bericht["netz_ply"], "weg": "netz", "grund": None, "hinweis": None,
            **rs_vermerk,
            "netz": {"ecken": n.get("ecken"), "dreiecke": n.get("dreiecke"),
                     "sha256": n.get("sha256"), "quelle": "splat-bruecke",
                     "renderer": bericht.get("renderer"), "geraet": bericht.get("geraet"),
                     "blickwinkel": bw.get("gesamt"), "voxel_m": parameter.get("voxel_m"),
                     "aufloesung": parameter.get("aufloesung"),
                     "rechenzeit_s": (bericht.get("zeiten_s") or {}).get("gesamt_s"),
                     "blickwinkel_quelle": bericht.get("blickwinkel_quelle"),
                     "aufnahme": auf.get("quelle", AUFNAHME_KEINE),
                     "aufnahme_grund": (None if not auf_grund
                                        else _pfade_gekuerzt(str(auf_grund))[:400]),
                     "deckung": (bericht.get("deckung") or {}).get("anteil"),
                     "masken": (bericht.get("masken") or {}).get("anzahl", 0),
                     "tiefe_verworfen": ((bericht.get("tiefenfilter") or {})
                                         .get("verworfen_anteil")),
                     "zwischenspeicher_treffer": (bericht.get("zwischenspeicher")
                                                  or {}).get("treffer")}}


class IfcAbbruch(SeamError):
    """Der IFC-Lauf wurde beendet, bevor er fertig war. Sein Text ist **der Satz für den
    Menschen**: was los ist, was zu tun ist, ohne Plattenpfad und ohne fremden Rohtext."""


class IfcStillstand(IfcAbbruch):
    """Es wuchs zu lange nichts mehr, oder die Obergrenze ist erreicht."""


#: Der Melder des laufenden Aufrufs, gesetzt von :func:`aufsicht`.
_MELDER = contextvars.ContextVar("aiimaging_melder", default=None)


@contextlib.contextmanager
def aufsicht(melder):
    """Eine IFC-Umwandlung innerhalb dieses Blocks meldet ihren Fortschritt an ``melder``.

    Über den Aufrufkontext und nicht als Argument: Zwischen der Fläche und dem Subprozess
    liegen Schichten (Arbeitsgang, Importeur), die damit nichts zu tun haben. Er gilt nur für
    den Faden, der ihn setzt.

    ``melder`` bekommt ``{"phase", "fertig", "gesamt"}``, sobald sich etwas bewegt. Wirft er,
    hält das den Lauf nicht an.
    """
    marke = _MELDER.set(melder)
    try:
        yield
    finally:
        _MELDER.reset(marke)


def _lies_fortschritt(zeile: str) -> dict | None:
    """``{"phase", "fertig", "gesamt"}`` aus einer Fortschrittszeile, sonst ``None``."""
    if not zeile.startswith(FORTSCHRITT_ZEILE):
        return None
    try:
        d = json.loads(zeile[len(FORTSCHRITT_ZEILE):])
        fertig, gesamt = d.get("fertig"), d.get("gesamt")
        if not all(w is None or (type(w) is int and w >= 0) for w in (fertig, gesamt)):
            return None
        return {"phase": str(d["phase"]), "fertig": fertig, "gesamt": gesamt}
    except (ValueError, KeyError, AttributeError, TypeError):
        return None


def _satz_stillstand(stille_s: float, stand: dict | None) -> str:
    """Der Satz, wenn nichts mehr wächst — mit dem letzten Stand, ohne Pfad."""
    minuten = max(1, round(stille_s / 60))
    seit = "einer Minute" if minuten == 1 else f"{minuten} Minuten"
    if stand and stand.get("gesamt") and stand["phase"] == "bauteile":
        zuletzt = f" (zuletzt {stand['fertig']} von {stand['gesamt']} Bauteilen)"
    else:
        zuletzt = {"oeffnen": " (beim Öffnen der Datei)",
                   "schreiben": " (beim Schreiben des Modells)"}.get(
                       (stand or {}).get("phase"), "")
    return (f"Die Umwandlung der IFC steht seit {seit} still{zuletzt} und wurde abgebrochen. "
            f"Nächster Schritt: noch einmal laden; bleibt sie wieder stehen, die Datei im CAD "
            f"neu ausgeben, zum Beispiel geschossweise oder ohne Möblierung.")


SATZ_OBERGRENZE_IFC = (
    "Die Umwandlung der IFC hat das Zeitlimit überschritten und wurde abgebrochen. Nächster "
    "Schritt: ein kleineres Modell ausgeben, zum Beispiel geschossweise oder ohne Möblierung, "
    "und noch einmal laden.")


def _starte_beaufsichtigt(cmd: list[str], timeout, *, _uhr=time.monotonic) -> subprocess.CompletedProcess:
    """Den Umwandler unter Aufsicht laufen lassen: Er endet von selbst, bei Stillstand oder an
    der Frist, und **danach läuft er nie weiter**, auch bei keiner Ausnahme.

    Als Fortschritt zählt allein eine Zeile :data:`FORTSCHRITT_ZEILE`, deren Inhalt sich
    ändert. Andere Ausgaben zählen nicht: Eine Bibliothek, die im Kreis warnt, steht auch.

    Der Umwandler behält die Leitung zu uns als Standardeingabe. Endet dieser Prozess
    hart, reisst sie, und er beendet sich selbst (``ifc_to_glb_runner``).

    Raises:
        subprocess.TimeoutExpired: Die Frist ``timeout`` ist um.
        IfcStillstand: Es wuchs zu lange nichts.
    """
    melder = _MELDER.get()
    stille_s = _gesamtfrist(STILLSTAND_IFC_S, was="STILLSTAND_IFC_S")
    schritt_s = _gesamtfrist(STILLER_SCHRITT_IFC_S, was="STILLER_SCHRITT_IFC_S")
    prozess = subprocess.Popen([*cmd, "--fortschritt"], stdin=subprocess.PIPE,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    aus: list[bytes] = []
    fehler: list[str] = []
    letzter: list[dict] = []          # höchstens ein Eintrag, vom Lesefaden ersetzt

    def lies_aus():
        for block in iter(lambda: prozess.stdout.read1(65536), b""):
            aus.append(block)

    def lies_fehler():
        for roh in prozess.stderr:
            zeile = roh.decode("utf-8", errors="replace")
            stand = _lies_fortschritt(zeile)
            if stand is None:
                fehler.append(zeile)
            else:
                letzter[:] = [stand]

    faeden = [threading.Thread(target=f, daemon=True) for f in (lies_aus, lies_fehler)]
    gesehen = None

    def melde_weiter(stand: dict) -> None:
        if melder is not None:
            try:
                melder(dict(stand))
            except Exception:              # noqa: BLE001 — ein Melder hält nichts an
                pass

    try:
        for faden in faeden:
            faden.start()
        beginn = seit = _uhr()
        while True:
            try:
                prozess.wait(timeout=AUFSICHT_TAKT_S)
                break
            except subprocess.TimeoutExpired:
                pass
            jetzt = _uhr()
            stand = letzter[0] if letzter else None
            if stand != gesehen:
                gesehen, seit = stand, jetzt
                melde_weiter(stand)
            still = schritt_s if stand and stand["phase"] in ("oeffnen", "schreiben") else stille_s
            if jetzt - seit > still:
                raise IfcStillstand(_satz_stillstand(jetzt - seit, stand))
            if timeout is not None and jetzt - beginn > timeout:
                raise subprocess.TimeoutExpired(cmd, timeout)
    finally:
        if prozess.poll() is None:
            prozess.kill()
            prozess.wait()
        prozess.stdin.close()
        # MIT FRIST: Ein Enkel, der die Ausgabe geerbt hat, darf uns nicht festhalten.
        for faden in faeden:
            if faden.ident is not None:
                faden.join(timeout=5)
    if letzter and letzter[0] != gesehen:        # was zwischen zwei Blicken noch kam (A1406)
        melde_weiter(letzter[0])
    return subprocess.CompletedProcess(
        cmd, prozess.returncode, b"".join(aus).decode("utf-8", errors="replace"),
        "".join(fehler))


def _vom_kern_beendet() -> int | None:
    """Wie viele Prozesse der Kern seit dem Start mangels Speicher beendet hat (``oom_kill``).

    Wen er so beendet, der sagt nichts mehr (A1406). Stieg die Zahl während des Laufs, war es der
    Speicher und nicht jemand, der den Umwandler von Hand beendet hat. ``None``, wo der Kern nicht zählt."""
    try:
        for zeile in Path("/proc/vmstat").read_text(encoding="ascii").splitlines():
            if zeile.startswith("oom_kill "):
                return int(zeile.split()[1])
    except (OSError, ValueError, IndexError):
        pass
    return None


def _ifc_lauf(starte, cmd: list[str], frist, *, satz: str = SATZ_OBERGRENZE_IFC):
    """Einen IFC-Lauf starten; die abgelaufene Frist wird zum Satz statt zur rohen Ausnahme.

    ``TimeoutExpired`` trägt den ganzen Befehl mit allen Plattenpfaden im Text, und wer
    diese Naht ruft (Abholer, Kette, Werkzeuge), fängt :class:`SeamError`.
    """
    try:
        return starte(cmd, frist)
    except subprocess.TimeoutExpired as fehler:
        raise IfcStillstand(satz) from fehler


def _ifc_frist(timeout):
    """Die Obergrenze eines IFC-Laufs — umgerechnet, und ``None`` ausdrücklich abgewiesen.

    Ob die Umwandlung noch vorankommt, urteilt seit A1383 die Aufsicht
    (:data:`STILLSTAND_IFC_S`). Die Obergrenze bleibt trotzdem Pflicht: Der Raumleser meldet
    keinen Fortschritt, und ein Umwandler, der ewig kleine Schritte macht, wäre sonst durch
    nichts begrenzt.

    Wer auf einem langsamen Gerät mehr Zeit braucht, sagt es über
    :data:`ZEITFAKTOR_ENV` oder übergibt eine grössere Zahl — nicht ``None``.
    """
    if timeout is None:
        raise SeamError(
            f"timeout=None gibt es für die IFC-Läufe nicht: Der Raumleser meldet keinen "
            f"Fortschritt, und eine Umwandlung in ewig kleinen Schritten wäre durch NICHTS "
            f"begrenzt.\n"
            f"Auf einer langsamen Maschine ist der Weg ein anderer: {ZEITFAKTOR_ENV} "
            f"setzen (Vielfaches der Maschine, auf der die Fristen stehen) oder eine "
            f"grössere Zahl übergeben."
        )
    return _gesamtfrist(timeout, was="timeout")


def ifc_zu_glb(ifc_path, glb_path, *, timeout: float = OBERGRENZE_IFC_S,
               _starte=None) -> dict:
    """IFC → glb (Y-up) über den Subprozess im `.venv-ifc`.

    **IFC4 *und* IFC2X3.** Hier stand bis zum 18.08.2026 „IFC4". Das war eine Behauptung
    über eine Datei, die niemand gesehen hatte: An 40 echten Dateien (`auf-20260818-08`)
    waren 30 IFC4 und **10 IFC2X3 — und alle zehn davon kamen aus ArchiCAD**. Wer nur
    gegen IFC4 prüft, prüft nicht gegen das, was das verbreitetste Autorenprogramm
    tatsächlich liefert.

    Beide Schemata sind hier durch den echten Konverter gemessen, in Metern und in
    Millimetern, jeweils mit demselben Ergebnis (8,0 × 5,0 × 3,25 m).

    **Wie lange er darf (A1383):** solange er vorankommt. Der Umwandler meldet laufend, wie
    viele Bauteile fertig sind; beendet wird er, wenn :data:`STILLSTAND_IFC_S` lang nichts
    mehr wächst, oder an ``timeout``. Die Datei öffnen und die glb schreiben sind Schritte
    ohne Bauteile und haben je :data:`STILLER_SCHRITT_IFC_S`. Den Stand gibt :func:`aufsicht`.

    Returns:
        Report des Runners mit `glb_path`, `up_axis`, `bbox`, `n_elements`, `n_triangles`.

    Raises:
        SeamError: venv fehlt, Subprozess scheitert oder liefert keinen lesbaren Report.
        IfcAbbruch: Er stand still oder war an der Obergrenze.
    """
    starte = _starte or _default_starte
    frist = _ifc_frist(timeout)

    # ZUERST DIE INSTALLATION, DANN DIE DATEI — und die Reihenfolge ist ein Entscheid.
    #
    # Fehlt das `.venv-ifc`, kann dieses Werkzeug ueberhaupt nichts mit einer IFC tun.
    # Wer dann zu hoeren bekaeme «deine Datei gibt es nicht», suchte den Fehler bei sich,
    # waehrend er bei der Einrichtung liegt. *Eine Frage nach dem Gegenstand setzt
    # voraus, dass das Werkzeug ihn ueberhaupt anfassen koennte.*
    ifc_python = finde_ifc_python()

    # DER SICHTGANG VOR DEM SUBPROZESS — verdrahtet am 19.09.2026.
    #
    # Bis dahin pruefte diese Naht **gar nichts**: nicht die Existenz, nicht die Endung,
    # nicht den Inhalt. Eine `.skp` lief als kaputte IFC in den Subprozess und kam als
    # Fehler einer fremden Bibliothek zurueck. Der Sichtgang kostet einen Dateikopf
    # (512 Byte) und spart im Fehlerfall einen ganzen Prozessstart.
    #
    # **ABGEWIESEN WIRD NUR, WAS SICHER FALSCH IST** (`brauchbar is False`). Ein
    # «nicht erkannt» geht durch zu ifcopenshell, und das ist Absicht: Dies ist ein Tor,
    # das nachtraeglich in einen laufenden Weg eingezogen wird, und ein Tor, das etwas
    # sperrt, was gestern lief, ist ein Rueckschritt. ifcopenshell kennt mehr IFC-Formen
    # als unsere Kennung — wer sie abwiese, ersetzte einen unverstaendlichen Fehlschlag
    # durch einen unnoetigen.
    #
    # Der Sichtgang selbst darf hier nicht scheitern lassen: Kommt er nicht durch (Rechte,
    # Netzlaufwerk), gilt weiter der alte Weg. Ein Waechter, der den Betrieb anhaelt, weil
    # er selbst nicht laufen kann, ist schlimmer als keiner.
    try:
        befund = einlass.sichte(ifc_path)
    except einlass.EinlassError:
        befund = None
    if befund is not None and befund["brauchbar"] is False:
        raise SeamError(f"{befund['grund']} {befund['naechster_schritt']}")

    cmd = [ifc_python, str(IFC_RUNNER), str(ifc_path), str(glb_path)]

    vorher = _vom_kern_beendet()
    ergebnis = _ifc_lauf(starte, cmd, frist)
    if ergebnis.returncode != 0:
        if ergebnis.returncode == -signal.SIGKILL and _vom_kern_beendet() != vorher:
            raise SeamError(f"IFC→glb fehlgeschlagen (Code {ergebnis.returncode}):\nMemoryError: Das "
                            f"System hat den Umwandler beendet, der Arbeitsspeicher war aus.")
        # HIER STAND `(stderr or stdout)`, UND DAS HAT DIE DIAGNOSE VERWORFEN.
        #
        # Gemessen am 19.09.2026 an einer umbenannten JPG mit der Endung `.ifc`:
        #
        #     stdout   {"status":"error","error":"Error: Unable to parse IFC SPF header"}
        #     stderr   Exception ignored in: <function file.__del__ …>
        #              KeyError: 404872384
        #
        # `stderr` ist bei ifcopenshell 0.8.5 **nie leer** — die Bibliothek hinterlässt
        # beim Herunterfahren eine Destruktor-Meldung, die mit der Ursache nichts zu tun
        # hat. Also gewann immer das Rauschen, und `stdout` wurde nie gelesen. Wer eine
        # beschädigte IFC, eine umbenannte Datei oder eine `.skp` hineinlegte, bekam
        # **immer denselben KeyError aus einer fremden Bibliothek** statt des einen
        # Satzes, der sagt, was los ist.
        #
        # Die Zielgruppe sind Architektinnen und Studierende. Ein Stacktrace aus einem
        # Destruktor ist für sie keine Antwort, sondern das Ende des Versuchs.
        #
        # **Und die Reparatur lag seit dem 22.08.2026 zwanzig Zeilen tiefer.**
        # :func:`_fehlertext` ist genau für diesen Fall gebaut, ihr Docstring beschreibt
        # ihn wörtlich, und `ifc_raeume` benutzt sie. Beim Nachziehen ist `ifc_zu_glb`
        # übersehen worden — und weil der Fehlerweg nur im Fehlerfall läuft, fiel es
        # dreissig Tage lang niemandem auf. *Eine Reparatur, die nur an einer von zwei
        # gleichen Stellen sitzt, ist eine halbe.*
        raise SeamError(
            f"IFC→glb fehlgeschlagen (Code {ergebnis.returncode}):\n"
            f"{_fehlertext(ergebnis)}"
        )
    try:
        bericht = json.loads(ergebnis.stdout)
    except json.JSONDecodeError as e:
        raise SeamError(f"Runner lieferte kein JSON: {e}\n{ergebnis.stdout[:400]}") from e
    satz = (satz_fehlende_bauteile(bericht.get("fehlende_bauteile"), bericht.get("ohne_oeffnungen"),
                                   bericht.get("oeffnungen_ungeprueft") is True)
            if isinstance(bericht, dict) else "")
    offen = satz_weggeschnitten(bericht.get("weggeschnitten_ohne_fuellung")) if isinstance(bericht, dict) else ""
    if satz or offen:                     # zuvorderst: Es wiegt schwerer als eine fehlende Farbe
        bericht["warnungen"] = [*filter(None, (satz, offen)), *(bericht.get("warnungen") or ())]
    satz = satz_beschlag_platzhalter(bericht.get("n_beschlag_platzhalter")) if isinstance(bericht, dict) else ""
    if satz:                              # zuletzt: Es fehlt nichts, was eine Form hätte
        bericht["warnungen"] = [*(bericht.get("warnungen") or ()), satz]
    return bericht


def satz_beschlag_platzhalter(zahl) -> str:
    """Wie viele Beschläge nur als Angabe in der Datei stehen (A1509), ``""`` wenn keiner."""
    if type(zahl) is not int or zahl < 1:
        return ""
    wer, folge = ("1 Beschlag steht", "Er ist") if zahl == 1 else (f"{zahl} Beschläge stehen", "Sie sind")
    return f"{wer} in der IFC nur als Angabe, ohne eigene Form. {folge} darum nicht im Bild."


#: So beginnt der Satz zu fehlenden Bauteilen. Daran erkennt ihn die Fläche in der Mappe wieder.
FEHLT_ANFANG = "ACHTUNG: "
FEHLT_ENDE = "im Modell."

#: IFC-Typen, wie sie im Büro heissen: Einzahl, Mehrzahl. Was hier fehlt, ist «übrig».
BAUTEIL_NAMEN = {
    "IfcWall": ("Wand", "Wände"), "IfcWallStandardCase": ("Wand", "Wände"),
    "IfcCurtainWall": ("Vorhangfassade", "Vorhangfassaden"),
    "IfcSlab": ("Decke oder Platte", "Decken oder Platten"), "IfcRoof": ("Dach", "Dächer"),
    "IfcWindow": ("Fenster", "Fenster"), "IfcDoor": ("Tür", "Türen"),
    "IfcColumn": ("Stütze", "Stützen"), "IfcBeam": ("Träger", "Träger"),
    "IfcMember": ("Stab oder Profil", "Stäbe oder Profile"), "IfcPlate": ("Blech oder Tafel", "Bleche oder Tafeln"),
    "IfcStair": ("Treppe", "Treppen"), "IfcStairFlight": ("Treppenlauf", "Treppenläufe"),
    "IfcRamp": ("Rampe", "Rampen"), "IfcRampFlight": ("Rampenlauf", "Rampenläufe"),
    "IfcRailing": ("Geländer", "Geländer"), "IfcCovering": ("Bekleidung", "Bekleidungen"),
    "IfcFooting": ("Fundament", "Fundamente"), "IfcPile": ("Pfahl", "Pfähle"),
    "IfcFurniture": ("Möbel", "Möbel"), "IfcFurnishingElement": ("Möbel", "Möbel"),
    "IfcSite": ("Gelände", "Gelände"), "IfcGeographicElement": ("Gelände", "Gelände"),
}


#: Was in der Einzahl «ihre» Öffnungen hat; alles andere hat «seine».
WEIBLICH = frozenset({"Wand", "Vorhangfassade", "Decke oder Platte", "Tür", "Stütze", "Treppe", "Rampe",
                      "Bekleidung"})


def _bauteile_gezaehlt(je_typ) -> tuple[str, int, str]:
    """``("8 Wände und 1 Tür", 9, "ihre")`` aus einer Zählung je IFC-Typ, ``("", 0, "")`` ohne Zahl.

    Genannt werden die drei häufigsten Arten.
    """
    uebrig = ("übriges Bauteil", "übrige Bauteile")
    je_name: dict[tuple[str, str], int] = {}
    for typ, zahl in je_typ.items() if isinstance(je_typ, dict) else ():
        if type(zahl) is int and zahl > 0:
            name = BAUTEIL_NAMEN.get(typ, uebrig)
            je_name[name] = je_name.get(name, 0) + zahl
    if not je_name:
        return "", 0, ""
    # Bei gleicher Zahl nach dem Namen; das Übrige immer zuletzt.
    arten = sorted(je_name.items(), key=lambda e: (e[0] == uebrig, -e[1], e[0]))
    if len(arten) > 4:
        arten = [*arten[:3], (("weiteres Bauteil", "weitere Bauteile"), sum(z for _, z in arten[3:]))]
    teile = [f"{zahl} {name[zahl > 1]}" for name, zahl in arten]
    summe = sum(je_name.values())
    return (" und ".join(filter(None, [", ".join(teile[:-1]), teile[-1]])), summe,
            "ihre" if summe > 1 or arten[0][0][0] in WEIBLICH else "seine")


def satz_fehlende_bauteile(fehlend, ohne_oeffnungen=None, ungeprueft: bool = False) -> str:
    """Was dem Modell fehlt, für den Menschen (A1421): «ACHTUNG: 8 Wände fehlen im Modell. …».

    ``fehlend`` zählt je IFC-Typ die Bauteile, die in der Datei einen Körper haben und in der glb
    nicht, ``ohne_oeffnungen`` die, die dastehen, aber mit einer geschlossenen Öffnung (A1431).
    ``ungeprueft`` heisst: Die Suche nach solchen Öffnungen ging nicht oder nicht ganz.
    ``""``, wenn nichts fehlt. Alles steht in **einem** Satzblock, mit :data:`FEHLT_ANFANG` und
    :data:`FEHLT_ENDE`: Die Fläche liest aus der Mappe nur einen Hinweis.
    """
    ganz, n_ganz, _ = _bauteile_gezaehlt(fehlend)
    halb, _, ihre = _bauteile_gezaehlt(ohne_oeffnungen)
    if not ganz and not halb:
        return (f"{FEHLT_ANFANG}Öffnungen nicht geprüft. Vielleicht steht eine Wand ohne ihre Öffnung "
                f"{FEHLT_ENDE} Alles andere ist da und lässt sich rechnen. Nächster Schritt: im Modell "
                f"nachsehen, ob jede Tür und jedes Fenster offen ist." if ungeprueft else "")
    form = "Die IFC enthält sie, ihre Form liess sich aber nicht bilden. "
    zu = "Mindestens eine Öffnung ist dort ganz oder teilweise zu. "
    if ganz:
        text = f"{ganz} {'fehlt' if n_ganz == 1 else 'fehlen'} {FEHLT_ENDE} {form}"
        if halb:
            text += f"Dazu {halb} ohne {ihre} Öffnungen. {zu}"
    else:
        text = f"{halb} ohne {ihre} Öffnungen {FEHLT_ENDE} {form}{zu}"
    if ungeprueft:
        text += "Die übrigen Öffnungen sind nicht alle geprüft. "
    return (f"{FEHLT_ANFANG}{text}Alles andere ist da und lässt sich rechnen. "
            f"Nächster Schritt: diese Bauteile im CAD prüfen und die IFC neu ausgeben.")


def satz_weggeschnitten(zahlen) -> str:
    """Bauteile, die ganz aus ihren Öffnungen bestehen, und nicht jede hat Tür oder Fenster (A1473).

    Kein «ACHTUNG»: Die Datei ist so gezeichnet, und gebildet ist sie richtig. ``""``, wenn es
    keine gibt.
    """
    liste, summe, ihre = _bauteile_gezaehlt(zahlen)
    if not liste:
        return ""
    return (f"GANZ OFFEN: {liste} {'besteht' if summe == 1 else 'bestehen'} ganz aus {ihre}r Öffnung, und nicht "
            f"überall darin steht eine Tür oder ein Fenster. Im Bild ist die Stelle offen. Ist das nicht gewollt: im "
            f"Autorenprogramm Fenster und Türen mit ausgeben.")


def _fehlertext(ergebnis, bericht=None) -> str:
    """Die aussagekräftigste Fehlermeldung aus einem gescheiterten Lauf.

    Warum nicht einfach ``stderr``: Der Raum-Runner schreibt seine Diagnose als **Report
    auf stdout** und meldet den Fehlschlag über den Rückgabewert. Auf stderr landet
    derweil, was die fremde Bibliothek dort hinterlässt — bei ifcopenshell 0.8.5 zum
    Beispiel ein ``KeyError`` aus einem Destruktor beim Herunterfahren des Interpreters,
    der mit der Ursache nichts zu tun hat.

    Gemessen am 22.08.2026 an einer Datei, die keine IFC ist: Auf stdout stand
    ``"Unable to parse IFC SPF header"``, auf stderr die Destruktor-Meldung. Wer nur
    stderr zeigt, zeigt dem Aufrufer ausgerechnet das Rauschen und verschweigt die
    Diagnose.

    Darum: erst der ``error``-Eintrag des Reports, dann stderr, dann die rohe Ausgabe.
    Beides zusammen, wenn es beides gibt — was die fremde Bibliothek sagt, kann bei einem
    Absturz die einzige Spur sein.

    Args:
        bericht: Pfad eines Reports, den der Runner als **Datei** hinterlässt statt auf
            stdout. Blender macht das: ``blender_depth_stage`` schreibt
            ``blender-report.json`` mit dem Feld ``error`` **auch im Fehlerfall** und
            meldet den Fehlschlag über den Rückgabewert. Wird die Datei hier nicht
            gelesen, zeigt der Aufrufer die letzten 1500 Zeichen Blender-Rauschen und
            verschweigt den einen Satz, der die Ursache nennt — dieselbe Lage wie bei
            ifcopenshell, nur eine Ebene höher (nachgetragen 19.09.2026).

            ``None`` heisst: Es gibt keinen Dateireport. Das ist keine Aussage darüber,
            ob der Lauf einen hätte schreiben sollen.
    """
    teile: list[str] = []
    try:
        report = json.loads(ergebnis.stdout)
        if isinstance(report, dict) and report.get("error"):
            teile.append(str(report["error"]))
    except (json.JSONDecodeError, TypeError):
        pass
    if bericht is not None:
        # Ein Report, der nicht da ist oder nicht lesbar, ist kein Fehler DIESER
        # Funktion: Sie baut eine Fehlermeldung, und dabei darf sie selbst nicht
        # scheitern. Was sie nicht lesen kann, laesst sie weg — die uebrigen Quellen
        # bleiben.
        try:
            datei = json.loads(Path(bericht).read_text(encoding="utf-8"))
            if isinstance(datei, dict) and datei.get("error"):
                teile.append(str(datei["error"]))
        except (OSError, json.JSONDecodeError, TypeError, ValueError):
            pass
    if (ergebnis.stderr or "").strip():
        teile.append(ergebnis.stderr.strip())
    if not teile and (ergebnis.stdout or "").strip():
        teile.append(ergebnis.stdout.strip())
    text = "\n".join(teile)
    if len(text) > 800:
        # Die eigentliche Ursache steht bei langen Meldungen am Schluss (A1406): numpy nennt nach
        # einer Seite Ratschläge zuletzt, dass sich eine Bibliothek nicht in den Speicher legen liess.
        text = f"{text[:800]}\n…\n{text[-300:]}"
    return text or "(keine Ausgabe)"


#: Hier hinterlässt der Blender-Runner den Satz einer Ausnahme (``FEHLER_DATEI`` dort).
BLENDER_FEHLER_DATEI = "blender-fehler.json"


def _satz_der_ausnahme(out_dir) -> str | None:
    """Der Satz einer Ausnahme, die der Blender-Runner selbst gemeldet hat — sonst ``None`` (A1587).

    Er steht dann allein da. Daneben auf stderr liegt der Traceback derselben Ausnahme, mit
    Pfaden und Bauteilnamen, und dazu Blenders Warnungen: Das eine gehört in keinen Satz, das
    andere verdeckt ihn. ``error_stelle`` nennt Datei und Zeile für den, der sucht.
    """
    try:
        f = json.loads((Path(out_dir) / BLENDER_FEHLER_DATEI).read_text(encoding="utf-8"))
        return f"{f['error']}\n({f['error_typ']} in {f['error_stelle']})"
    except (OSError, ValueError, KeyError, TypeError):
        return None


def ifc_raeume(ifc_path, *, timeout: float = GESAMTFRIST_IFC_S, _starte=None) -> dict:
    """Räume (``IfcSpace``) aus einer IFC — über den Subprozess im `.venv-ifc`.

    Gebaut wie :func:`ifc_zu_glb` und aus demselben Grund: `ifcopenshell` bringt statisch
    gelinktes GPL-CGAL mit und darf nach Regel 1 nur jenseits einer Prozessgrenze laufen.
    Diese Funktion ist die diesseitige Hälfte davon — sie startet ein Programm und liest
    JSON, sie importiert nichts.

    Sie ist die **Voraussetzung** für Innenaufnahmen, nicht deren Umsetzung: `kameras.py`
    rechnet ausschliesslich Standpunkte um eine Hüllbox herum, und ``WANDABSTAND_M`` (damals 10 m,
    seit 24.09.2026 3 m) macht eine Innenaufnahme rechnerisch unmöglich. Bevor sich daran etwas ändern lässt,
    muss bekannt sein, wo die Räume sind. Hier steht nur das.

    **IFC4 *und* IFC2X3**, in Metern *und* in Millimetern — alle vier Kombinationen sind
    durch den echten Runner gemessen und ergeben dieselben Räume (siehe
    ``tests/test_raeume.py``, Gruppe C). Die Messung an 40 echten Dateien
    (`auf-20260818-08`) sagt, warum das nötig ist: 25 von 40 standen in Millimetern, und
    alle zehn ArchiCAD-Dateien waren IFC2X3.

    Args:
        ifc_path: Die zu lesende IFC-Datei.
        timeout: Frist des Subprozesses in Sekunden. ``None`` gibt es hier **nicht** —
            siehe :func:`_ifc_frist`. Auf einer langsameren Maschine ist
            :data:`ZEITFAKTOR_ENV` der Weg, nicht das Abschalten.
        _starte: Testnaht — ersetzt den Subprozessaufruf, damit die Aufrufkonstruktion
            auch ohne `.venv-ifc` prüfbar bleibt.

    Returns:
        Report des Runners: ``status``, ``schema``, ``einheit``, ``n_raeume``,
        ``n_mit_grundriss``, ``n_ohne_grundriss``, ``n_mit_hoehe``, ``n_ohne_hoehe``,
        ``raeume``, ``masse_plausibel``, ``masse_befund``, ``warnungen``.

        Je Raum: ``global_id``, ``name``, ``lang_name``, ``geschoss_global_id``,
        ``geschoss_name``, ``grundriss_m`` (Polygon in der Waagerechten, in Metern),
        ``grundriss_quelle``, ``umlaufsinn``, ``flaeche_m2``, ``z_unten_m``, ``hoehe_m``,
        ``hoehe_bezug``, ``hoehe_begruendung``, ``befund``, ``hoehe_befund``,
        ``hinweise``.

        **Zwei Urteile, nicht eines.** ``grundriss_m is None`` genau dann, wenn ``befund``
        gesetzt ist; ``hoehe_m is None`` genau dann, wenn ``hoehe_befund`` gesetzt ist.
        Der Fall, der das erzwungen hat, ist die schiefe Extrusion: Der Fussbodenumriss
        steht dann einwandfrei in der Datei, aber der Körper darüber schert weg. Ein
        einziges Urteil hätte entweder eine gültige Messung weggeworfen oder eine
        erfundene Höhe geliefert.

        **Der Bezugspunkt der Höhe ist Teil der Antwort, nicht ihr Beiwerk:**
        ``hoehe_m`` ist die Länge des modellierten Raumkörpers **nach oben ab**
        ``z_unten_m``, und ``z_unten_m`` liegt in IFC-Weltkoordinaten — nicht über Meer,
        nicht über Gelände. Dieses Projekt hat an genau dieser Verwechslung schon zweimal
        verloren (siehe Modulkopf von ``kameras.py``: eine Kamerahöhe „absolut" gemeint
        landete bei einem Bauwerk auf 400 m über Meer vierhundert Meter unter dem
        Erdgeschoss).

        **Kein Raum wird stillschweigend weggelassen.** ``len(raeume) == n_raeume`` ist die
        Zahl der ``IfcSpace`` in der Datei; ein Raum ohne lesbaren Grundriss steht mit
        ``grundriss_m = None`` und einem ``befund`` da. Sonst sähe der Aufrufer drei Räume
        und hielte sie für alle.

        **Null Räume sind kein Fehler**, sondern ein Befund: Die meisten IFC-Dateien tragen
        gar keine ``IfcSpace``. Der Report sagt dann ``status: "ok"``, ``n_raeume: 0`` und
        nennt es in ``warnungen``.

    Raises:
        SeamError: venv fehlt, Subprozess scheitert oder liefert keinen lesbaren Report.
    """
    starte = _starte or _default_starte
    frist = _ifc_frist(timeout)
    cmd = [finde_ifc_python(), str(IFC_RAEUME_RUNNER), str(ifc_path)]

    ergebnis = _ifc_lauf(starte, cmd, frist, satz=(
        "Das Lesen der Räume hat das Zeitlimit überschritten und wurde abgebrochen."))
    if ergebnis.returncode != 0:
        raise SeamError(
            f"IFC-Räume fehlgeschlagen (Code {ergebnis.returncode}):\n"
            f"{_fehlertext(ergebnis)}"
        )
    try:
        return json.loads(ergebnis.stdout)
    except json.JSONDecodeError as e:
        raise SeamError(f"Runner lieferte kein JSON: {e}\n{ergebnis.stdout[:400]}") from e


class LageWiderspruch(SeamError):
    """Zwei Dateien desselben Orts liegen nicht im selben System (eine lokal, eine in Landeskoordinaten) — die
    zweite wird mit dem Versatz der ersten nicht neutralisiert (Vorbereitung Umgebungsbauten, 25.10.2026)."""


def _versatzdatei_pruefen(pfad, *, muss_geben: bool) -> Path:
    """Die Versatzdatei liegt AUSSERHALB des Repos (Regel 3: ihr Wert ist die Lage) — sonst ``SeamError``."""
    p = Path(pfad).expanduser().resolve()
    repo = Path(__file__).resolve().parents[2]
    if p == repo or repo in p.parents:
        raise SeamError("Die Versatzdatei darf nicht im Repo liegen — ihr Wert verrät den Ort (Regel 3). "
                        "Einen Ordner ausserhalb wählen, z. B. neben der echten IFC.")
    if muss_geben and not p.is_file():
        raise SeamError("Die Versatzdatei gibt es nicht (Pfad bewusst nicht wiederholt).")
    if not muss_geben and not p.parent.is_dir():
        raise SeamError("Der Ordner der Versatzdatei fehlt.")
    return p


def ifc_neutralisieren(ifc_path, ziel_path, *, ueberschreiben: bool = False,
                       ursprung: bool = True, versatz_lesen=None, versatz_schreiben=None,
                       timeout: float = GESAMTFRIST_NEUTRAL_S, _starte=None) -> dict:
    """Eine **Kopie** der IFC ohne Namen, Texte und Georeferenz — über den Subprozess im
    `.venv-ifc` (``runners/ifc_neutral_runner.py``, Auftrag 354).

    Was neutralisiert wird, steht im Runner; kurz: Dateikopf, Personen, Firmen, Adressen,
    Programme, alle Namen und Beschreibungen (Bauteile behalten Rollenwörter, Materialien
    Stoffwörter), Eigenschaften mit Text, Klassifikationen und Dokumente, jede
    ``IfcAnnotation`` mit ihrem Text (das «Schwärzen»), Bauteile, die sich Schild oder Logo
    nennen, die Georeferenz; die GlobalIds werden neu vergeben. Die Geometrie bleibt, wo sie
    ist, samt Klasse, ``PredefinedType``, Öffnungen, Materialien und Farben.

    **Ursprung (``ursprung``, Vorgabe an):** Liegt das Modell in Landeskoordinaten (LV95,
    rund 2 600 000 / 1 200 000 m — bei Schweizer Wettbewerbsmodellen häufig), wird es als
    Ganzes an einen lokalen Ursprung geschoben (Versatz auf 100 m gerundet, an den obersten
    Platzierungen, Höhe nur über 10 km). Sonst verriete die Geometrie den Ort, und die Kette
    bräche: Genauigkeit in glb und Blender, Auto-Kameras, Geländeerkennung. Der Bericht sagt
    ``ursprung.verschoben`` und die Grössenordnung in km — nie den Versatz.

    **Zwei Dateien, ein Versatz (``versatz_schreiben``/``versatz_lesen``, 25.10.2026):** Die erste Datei (das
    Situationsmodell) schreibt ihren Versatz in eine lokale Datei ausserhalb des Repos; die zweite (die
    Umgebungsbauten) liest ihn und wird um genau denselben verschoben — sonst bekäme sie ihren eigenen, anders
    gerundeten Median und läge daneben. Liegt eine lokal und die andere in Landeskoordinaten, wird nichts
    geschrieben: :class:`LageWiderspruch`. Der Bericht sagt ``ursprung.versatz_aus_datei`` — nie den Wert.

    **Die Eingabe wird nie verändert.** Ziel und Eingabe dürfen nicht dieselbe Datei sein,
    und ein vorhandenes Ziel wird nur mit ``ueberschreiben=True`` ersetzt.

    **Fehlermeldungen nennen keinen Pfad.** Der Pfad einer echten Datei kann den Namen des
    Projekts oder des Büros tragen (Regel 3); wer die Meldung weitergibt, gäbe ihn mit.

    Returns:
        Der Bericht des Runners — nur Zahlen und Klassen: ``n_entfernt`` je Klasse,
        ``n_umbenannt``, ``georeferenz_entfernt``, ``beschriftung_entfernt`` (Klasse und
        Zähler), ``resttexte`` (Anzahl, Stellen als Klasse/Attribut), ``n_bauteile``
        vorher/nachher, ``warnungen``.

    Raises:
        SeamError: venv fehlt, Eingabe fehlt, Ziel ungültig, oder der Lauf scheitert.
    """
    starte = _starte or _default_starte
    frist = _ifc_frist(timeout)
    ifc_python = finde_ifc_python()
    ein, aus = Path(ifc_path), Path(ziel_path)
    if not ein.is_file():
        raise SeamError("Die Eingabe-IFC gibt es nicht (Pfad bewusst nicht wiederholt).")
    if ein.suffix.lower() != ".ifc" or aus.suffix.lower() != ".ifc":
        raise SeamError("Eingabe und Ziel müssen auf .ifc enden.")
    if ein.resolve() == aus.resolve():
        raise SeamError("Ziel und Eingabe sind dieselbe Datei — die Eingabe bleibt "
                        "unberührt; bitte ein anderes Ziel angeben.")
    if aus.exists() and not ueberschreiben:
        raise SeamError("Das Ziel gibt es schon. Ersetzen nur ausdrücklich "
                        "(ueberschreiben=True bzw. --ueberschreiben).")
    if not aus.parent.is_dir():
        raise SeamError("Der Ordner des Ziels fehlt.")

    if (versatz_lesen or versatz_schreiben) and not ursprung:
        raise SeamError("Die Versatzdatei gilt nur mit Ursprung (ohne --ohne-ursprung).")
    if versatz_lesen and versatz_schreiben:
        raise SeamError("Eine Versatzdatei wird gelesen ODER geschrieben, nicht beides.")
    cmd = [ifc_python, str(IFC_NEUTRAL_RUNNER), str(ein), str(aus),
           "--ursprung" if ursprung else "--no-ursprung"]
    if versatz_lesen:
        cmd += ["--versatz-lesen", str(_versatzdatei_pruefen(versatz_lesen, muss_geben=True))]
    if versatz_schreiben:
        cmd += ["--versatz-schreiben", str(_versatzdatei_pruefen(versatz_schreiben, muss_geben=False))]
    ergebnis = starte(cmd, frist)
    # Nur der Report des Runners, nicht stderr: Eine Ausnahme fremder Bibliotheken kann
    # einen Pfad oder einen Wert aus der Datei zitieren.
    try:
        bericht = json.loads(ergebnis.stdout)
    except (json.JSONDecodeError, TypeError):
        bericht = None
    if isinstance(bericht, dict) and bericht.get("status") == "lage_widerspruch":
        raise LageWiderspruch(str(bericht.get("error") or "Die Lage der beiden Dateien passt nicht."))
    if ergebnis.returncode != 0 or not isinstance(bericht, dict):
        grund = (bericht or {}).get("error") if isinstance(bericht, dict) else None
        raise SeamError(f"Neutralisieren fehlgeschlagen (Code {ergebnis.returncode}): "
                        f"{grund or 'kein lesbarer Bericht'}")
    return bericht


def _standpunkt_pruefen(kamera, auge, blick_auf) -> None:
    """Genau eine Quelle fuer den Standpunkt — oder ein Satz, warum nicht.

    **Befund 23.09.2026** (nachgelesen): Stand ``kamera`` neben ``auge``, fiel das Kuerzel
    hier STILL weg — ``--auge`` wurde weitergereicht, ``--kamera`` nicht. Die Kette weist
    die Kombination seit dem 22.09.2026 ab (``kette._fuehre_multipass``), diese Naht nicht;
    wer sie direkt rief, bekam das Bild von Hand und nie die bestellte Richtung. Eine
    Vorrangregel ist genau die Sorte Entscheidung, an die sich spaeter niemand erinnert —
    und die falsche Kamera sieht man dem Bild nicht an.

    Raises:
        SeamError: ``auge`` ohne ``blick_auf`` oder umgekehrt; ``kamera`` zusammen mit
            ``auge``/``blick_auf``.
    """
    if (auge is None) != (blick_auf is None):
        raise SeamError(
            "auge und blick_auf gehören zusammen: "
            f"auge={auge!r}, blick_auf={blick_auf!r}. Ein Standort ohne Blickziel "
            "beschreibt keine Kamera."
        )
    if kamera is not None and auge is not None:
        raise SeamError(
            f"Standpunkt zweimal bestellt: `kamera` {kamera!r} rechnet ihn aus der "
            f"Huellbox, und auge, blick_auf gibt ihn vor. Welcher gilt, entscheidet "
            f"diese Naht nicht."
        )


def _multipass_argumente(glb_path, out_dir, *, drehen: bool, aufloesung: int, samples: int,
                         beauty: bool, material_id: bool, kamera=None,
                         auge=None, blick_auf=None, brennweite=None,
                         kamera_modus=None, shift_y=None,
                         gelaende_z=None, hoehe=None,
                         herzschlag_takt_s=None, kamera_huellbox=None,
                         sonne=None, deckungsgrad=None, augenhoehe=None,
                         bias_grad=None, kontext_ply=None,
                         kontext_matrix=None, kamera_ausschnitt: bool = False, haus_gross: bool = False,
                         umgebung_hdr=None, umgebung_staerke=None,
                         umgebung_drehung=None, umgebung_weiss=None,
                         umgebung_belichtung=None, umgebung_toenung=None,
                         umgebung_licht=None,
                         abstand_fest_m=None, materialien_json=None,
                         umfeld_json=None) -> list[str]:
    """Die Argumente hinter dem `--`-Trenner — eine Stelle für Lauf und Trockenlauf.

    Wären sie zweimal geschrieben, könnten `glb_zu_multipass` und
    `baue_kommando_multipass` auseinanderlaufen — und dann prüfte der Test ein Kommando,
    das so nie gestartet wird.

    Zur Kamera gibt es zwei Wege, und ohne Angabe bleibt es beim Rückfall des Runners:

    * ``kamera`` — ein Richtungskürzel aus :mod:`aiimaging.kameras`. Der Standort wird
      dann **im Runner** aus der dort gemessenen Hüllbox abgeleitet. Das ist der sichere
      Weg, weil er keine Annahme über Bezugssysteme macht: Ob die Hüllbox aus dem IFC nach
      Export, Import und einer möglichen Z-up-Drehung noch dieselbe ist, gehört gemessen
      und nicht angenommen.
    * ``auge`` und ``blick_auf`` — fertige Koordinaten. Wer sie schickt, hat selbst
      gerechnet und trägt die Verantwortung für das Bezugssystem.

    Raises:
        SeamError: ``auge`` ohne ``blick_auf`` (oder umgekehrt). Ein Standort ohne
            Blickziel beschreibt keine Kamera, und der Runner würde erst nach dem
            Blender-Start abbrechen — Minuten später, für nichts. Oder ``kamera``
            zusammen mit ``auge``/``blick_auf`` — siehe :func:`_standpunkt_pruefen`.
    """
    argumente = [
        "--glb", str(glb_path), "--out", str(out_dir),
        "--aufloesung", str(aufloesung), "--samples", str(samples),
    ]
    _standpunkt_pruefen(kamera, auge, blick_auf)
    # ZAHLENWERTE IMMER IN DER GLEICHHEITSZEICHEN-FORM.
    #
    # AM GERAET GEFUNDEN (19.08.2026, erster echter Auftrag der fremden Bruecke): Der
    # Auftrag trug drei Kameras. Zwei liefen, die dritte — Kuerzel "Innenraum", `auge`
    # [-6.854, 1.6, 6.854] — brach ab mit
    #
    #     blender: error: argument --auge: expected one argument
    #
    # `argparse` haelt jedes Wort mit fuehrendem Minus fuer eine Option. `--auge` stand
    # damit ohne Wert da, und `-6.854,1.6,6.854` galt als unbekanntes Flag. Die
    # Gleichheitszeichen-Form `--auge=-6.854,...` ist der dokumentierte Weg daran vorbei:
    # Was hinter dem `=` steht, wird nie mehr als Option gelesen.
    #
    # Warum es so lange gutging: Jede bis dahin gemessene Kamera stand vor dem Bauwerk,
    # also im positiven Bereich. Eine Innenraumkamera steht im Gebaeude — und dort ist
    # mindestens eine Koordinate fast immer negativ. Der Fehler war nicht selten, er war
    # unerreichbar, solange niemand nach innen schaute.
    #
    # Betroffen ist JEDER Zahlenwert, nicht nur `--auge`: Ein Gelaende unter dem Nullpunkt
    # (`--gelaende-z`) und eine Huellbox mit negativer Ecke tragen dasselbe Minus.
    # `elif` ist seit dem 23.09.2026 keine Vorrangregel mehr: Beide zugleich weist
    # `_standpunkt_pruefen` oben ab.
    if auge is not None:
        argumente += [f"--auge={_punkt(auge, 'auge')}",
                      f"--blick-auf={_punkt(blick_auf, 'blick_auf')}"]
    elif kamera is not None:
        argumente += ["--kamera", str(kamera)]
    if brennweite is not None:
        argumente += [f"--brennweite={float(brennweite)}"]
    # Der Kameramodus geht in die Rechnung des Runners, `shift_y` stellt das Objektiv.
    # Beide `None` heisst „nicht angefasst" — der Runner behält dann seinen gekippten
    # Weg, und jede bisher gemessene Aufnahme bleibt reproduzierbar.
    if kamera_modus is not None:
        argumente += [f"--kamera-modus={str(kamera_modus)}"]
    if shift_y is not None:
        argumente += [f"--shift-y={float(shift_y)}"]
    if gelaende_z is not None:
        argumente += [f"--gelaende-z={float(gelaende_z)}"]
    # DIE DREI KAMERAPARAMETER, DIE DER RUNNER SEIT JEHER KENNT UND DIE HIER NIE ANKAMEN.
    #
    # Nachgezaehlt am 26.08.2026 (23 Schalter des Runners gegen den Text dieser Datei):
    # `--deckungsgrad`, `--augenhoehe` und `--bias` wurden von hier NIE gesetzt. Auf dem
    # Produktivweg galten also immer die Vorgaben des Runners, und niemand konnte etwas
    # anderes bestellen, ohne den Runner selbst aufzurufen.
    #
    # Das ist mehr als eine Unbequemlichkeit: `auf-20260825-41` will Bildpaare bei
    # DECKUNGSGRAD 0,55 gegen 0,70 vergleichen — und diese Messung war ueber diesen Weg
    # gar nicht durchfuehrbar. Und die Augenhoehe ist genau die Groesse, ueber die Frage 7
    # des Uebergabeblatts mit KosmoOrbit verhandelt wird (1,30 / 1,60 / 1,70 m, und ab wo
    # gemessen). Ueber einen Wert zu verhandeln, den man nicht einstellen kann, ist
    # muessig.
    #
    # `None` heisst wie ueberall hier NICHT ANGEFASST, nicht „null": Ein mitgeschickter
    # Vorgabewert waere im Bericht von einer Bestellung nicht mehr zu unterscheiden.
    if deckungsgrad is not None:
        argumente += [f"--deckungsgrad={float(deckungsgrad)}"]
    if augenhoehe is not None:
        argumente += [f"--augenhoehe={float(augenhoehe)}"]
    if bias_grad is not None:
        argumente += [f"--bias={float(bias_grad)}"]
    # DER FESTE ABSTAND (Knoten «Kamera», 20.10.2026) — nur mit Richtung und nur, wenn
    # bestellt; sonst rechnet der Runner den Abstand aus Bildwinkel und Deckungsgrad.
    if abstand_fest_m is not None:
        argumente += [f"--abstand-fest={float(abstand_fest_m)}"]
    if hoehe is not None:
        argumente += ["--hoehe", str(int(hoehe))]
    if herzschlag_takt_s is not None:
        argumente += ["--herzschlag-s", str(float(herzschlag_takt_s))]
    if kamera_huellbox is not None:
        lo, hi = kamera_huellbox
        argumente += ["--kamera-huellbox="
                      + ",".join(str(float(v)) for v in (*lo, *hi))]
    # LANGE, FLACHE BAUWERKE AUCH OHNE GELAENDE (auf-20261008-271): Dort gibt es keine
    # Bauwerksbox, weil das Bauwerk die Szene IST — der Ausschnitt hing aber an ihr.
    if kamera_ausschnitt:
        argumente += ["--kamera-ausschnitt"]
    if haus_gross:
        argumente += ["--haus-gross"]
    # Der Sonnenstand der Bestellung. Nur, was WIRKLICH bestellt wurde, wird
    # weitergereicht: Ein mitgeschickter Vorgabewert waere im Bericht des Runners von
    # einer Bestellung nicht mehr zu unterscheiden, und genau diesen Unterschied traegt
    # dort das Feld `bestellt`.
    for schalter, wert in (("--sonne-hoehe", (sonne or {}).get("elevation")),
                           ("--sonne-azimut", (sonne or {}).get("azimuth"))):
        if wert is not None:
            argumente += [f"{schalter}={float(wert)}"]
    if (sonne or {}).get("konvention"):
        argumente += [f"--sonne-konvention={sonne['konvention']}"]
    # Licht der Sonne (B161, 24.09.2026) — ebenso nur, was bestellt ist.
    for schalter, schluessel in (("--sonne-staerke", "staerke"), ("--sonne-kelvin", "kelvin"),
                                 ("--sonne-winkel", "winkelGrad")):
        wert = (sonne or {}).get(schluessel)
        if wert is not None:
            argumente += [f"{schalter}={float(wert)}"]
    if drehen:
        argumente.append("--rotiere-z-up")
    if not beauty:
        argumente.append("--ohne-beauty")
    if not material_id:
        argumente.append("--ohne-material-id")
    # DER KONTEXT (Entscheid 76) STEHT HINTEN — und nur, wenn bestellt. Ohne Splat ist die
    # Liste damit Wort fuer Wort die bisherige (bewacht in tests/test_kontext_splat.py).
    # Die Matrix in der Gleichheitszeichen-Form, aus demselben Grund wie `--auge`: Ihre
    # Zahlen tragen oft ein Minus.
    # DIE STIMMUNG (Entscheide 107/110/113, 20.10.2026) — nur, wenn bestellt; ohne sie
    # bleibt die Liste Wort fuer Wort die bisherige. Der Pfad zeigt auf das Himmelsbild am
    # Heim-PC (`stimmung.himmel_datei`) und lebt nur zur Laufzeit.
    if umgebung_hdr is not None:
        argumente += ["--umgebung-hdr", str(umgebung_hdr)]
        if umgebung_staerke is not None:
            argumente += [f"--umgebung-staerke={float(umgebung_staerke)}"]
        if umgebung_drehung is not None:
            argumente += [f"--umgebung-drehung={float(umgebung_drehung)}"]
        # BELICHTUNG UND TOENUNG JE STIMMUNG (auf-20261020-292, B1/B2): Daten aus
        # `aiimaging.stimmung`, nur mit Himmelsbild. Gleichheitszeichen-Form: Die
        # Belichtung ist oft negativ.
        if umgebung_belichtung is not None:
            argumente += [f"--umgebung-belichtung={float(umgebung_belichtung)}"]
        if umgebung_toenung is not None:
            argumente += ["--umgebung-toenung="
                          + ",".join(f"{float(k):.6f}" for k in umgebung_toenung)]
        # LICHT MIT SCHATTEN JE STIMMUNG (auf-20261020-293): die Daten als JSON, ein
        # Argument — Gleichheitszeichen-Form wie oben. Ohne sie die Stimmung von vor 293.
        if umgebung_licht is not None:
            argumente += ["--umgebung-licht=" + (umgebung_licht if isinstance(umgebung_licht, str)
                                                 else json.dumps(umgebung_licht, sort_keys=True,
                                                                 ensure_ascii=False))]
    if umgebung_weiss:
        argumente.append("--umgebung-weiss")
    # DIE MATERIALIEN JE ART (Entscheide 107/111/113) — die Wahl als JSON im Auftragsordner.
    if materialien_json is not None:
        argumente += ["--materialien", str(materialien_json)]
    # DAS UMFELD (Knoten «Umfeld», 24.10.2026) — Plan und Dateien als JSON im Auftragsordner.
    if umfeld_json is not None:
        argumente += ["--umfeld", str(umfeld_json)]
    if kontext_ply is not None:
        argumente += ["--kontext-ply", str(kontext_ply)]
        if kontext_matrix is not None:
            try:
                m = _kontext.pruefe_matrix(kontext_matrix)
            except _kontext.KontextError as fehler:
                raise SeamError(f"kontext_matrix: {fehler}") from fehler
            argumente += ["--kontext-matrix=" + ",".join(repr(w) for w in m)]
    elif kontext_matrix is not None:
        raise SeamError(
            "kontext_matrix ohne kontext_ply: eine Lage fuer einen Splat, den es nicht "
            "gibt. Das ist entweder ein vergessener Pfad oder ein Rest — geraten wird nicht.")
    return argumente


def _punkt(wert, name: str) -> str:
    """``(1, 2, 3)`` → ``"1.0,2.0,3.0"`` — die Form, die der Runner liest.

    Raises:
        SeamError: nicht drei endliche Zahlen. Hier abzufangen statt im Runner spart
            einen Blender-Start: Der Fehler ist an drei Zahlen erkennbar, und der Lauf
            dahinter kostet Minuten.
    """
    try:
        werte = [float(w) for w in wert]
    except (TypeError, ValueError) as e:
        raise SeamError(f"{name} muss drei Zahlen sein, war: {wert!r}") from e
    if len(werte) != 3 or any(w != w or w in (float("inf"), float("-inf")) for w in werte):
        raise SeamError(f"{name} muss drei endliche Zahlen sein, war: {wert!r}")
    return ",".join(repr(w) for w in werte)


def glb_zu_multipass(glb_path, out_dir, *, up_axis, aufloesung: int = 512,
                     samples: int = 16, beauty: bool = True, material_id: bool = True,
                     kamera=None, auge=None, blick_auf=None, brennweite=None,
                     kamera_modus=None, shift_y=None,
                     gelaende_z=None, hoehe=None,
                     timeout: float | None = ZEITDECKEL_HOMESTATION_S,
                     stillstand_frist_s: float | None = None,
                     herzschlag_takt_s: float | None = HERZSCHLAG_TAKT_S,
                     kamera_huellbox=None, sonne=None,
                     deckungsgrad=None, augenhoehe=None, bias_grad=None,
                     kontext_ply=None, kontext_matrix=None, kamera_ausschnitt: bool = False, haus_gross: bool = False,
                     umgebung_hdr=None, umgebung_staerke=None,
                         umgebung_drehung=None, umgebung_weiss=None,
                         umgebung_belichtung=None, umgebung_toenung=None,
                         umgebung_licht=None,
                         abstand_fest_m=None, materialien_json=None,
                         umfeld_json=None,
                     _starte=None) -> dict:
    """glb → Cycles-Multipass über `blender --background`.

    Vier Ausgaben, in zwei Renderdurchgängen: Beauty und Tiefe (EXR in Metern plus
    normalisiertes 16-Bit-PNG, nah = hell) entstehen gemeinsam, die Material-ID braucht
    einen eigenen Durchgang — ihr Emissions-Override würde sonst das Beauty-Bild in eine
    flache Farbfläche verwandeln.

    `up_axis` ist **Pflicht**, kein Vorgabewert. Der Grund ist der Phase-0-Befund: Zwei
    Erzeuger im Ökosystem liefern beide ein Feld `glb_path`, aber mit unterschiedlicher
    Orientierung (KosmoDraw Z-up, KosmoVis Y-up). Ein Default wäre eine stille
    Verdrehung von Tiefenkarte, Kamera und späterer Geometrie-QA.

    Args:
        beauty: `False` unterdrückt nur das Schreiben des Beauty-PNG. Gerendert wird der
            Durchgang trotzdem — die Tiefe ist ein Pass desselben Renders und hinge sonst
            in der Luft. Spart Plattenplatz, keine Rechenzeit.
        material_id: `False` lässt den zweiten Durchgang ganz aus und spart damit
            tatsächlich Rechenzeit.
        sonne: Der Sonnenblock der Bestellung, ``{elevation, azimuth}`` und wahlweise
            ``konvention``. ``None`` heisst **nicht bestellt**; dann setzt der Runner die
            Vorgabe aus :mod:`aiimaging.sonne` und sagt es in seinem Bericht. Bis zum
            26.08.2026 lief dieses Feld ins Leere — ein Auftrag mit Abendstand wurde
            gerendert, als wäre er nicht gestellt worden.
        kamera_huellbox: ``(lo, hi)`` — die Hüllbox, auf die sich die **Kamera** bezieht.
            Ohne Angabe alle Meshes. Nötig, sobald die Szene **Gelände** trägt: Eine
            Geländeplatte bläht die Hüllbox auf, die Kamera zieht sich zurück, und der
            Geometrieanteil des Bildes *sinkt* (am 20.08.2026 gemessen: 6,9 % statt 21,9 %).
            Der Bericht beschreibt weiterhin, was dasteht — die Kamera rahmt, was gezeigt
            werden soll. Zwei verschiedene Fragen, zwei verschiedene Hüllboxen.
        kontext_ply: Ein **Splat** (3DGS-PLY) als Umgebung (Owner-Entscheid 76,
            08.10.2026). Sichtbar in Beauty und Tiefe, **nicht** in Hüllbox, Rahmung und
            Bauwerksmaske; im Material-ID-Pass mit eigener Kennung ``quelle: "kontext"``.
            Der Bericht trägt dann den Block ``kontext`` (Datei nur mit Namen und sha256,
            kein Pfad). ``None`` heisst nicht bestellt — Kommando und Ausgaben bleiben die
            bisherigen. Siehe :mod:`aiimaging.kontext`.
        kontext_matrix: 16 Zahlen, **zeilenweise** 4×4, die Lage des Splats in der
            **glTF-Welt** (Meter, Y oben — dieselbe wie die glb). ``None``: die Einheit.
            Nur zusammen mit ``kontext_ply``.
        herzschlag_takt_s: Die **Herzschlagwache**, seit dem 20.08.2026 **eingeschaltet**
            (``None`` schaltet sie ab). Der Runner
            schreibt dann alle so viele Sekunden ein Lebenszeichen nach
            ``<out>/herzschlag.txt``, und dieser Aufruf bricht ab, wenn
            :data:`HERZSCHLAG_AUSFAELLE` Schläge nacheinander ausbleiben.
            **Das ist die Antwort auf die Messung vom 20.08.2026:** Blenders eigene
            Ausgabe schweigt auf der GPU zwischen Start und Ende, taugt also nicht; ein
            Faden, den wir selbst starten, läuft weiter, weil Cycles die GIL freigibt
            (gemessen: 61 Schläge in 118 s, während ``render_stats`` und
            ``bpy.app.timers`` **null** Mal feuerten).
            **Was er belegt und was nicht:** Ein ausbleibender Herzschlag heisst
            zuverlässig, dass der Prozess tot oder eingefroren ist. Ein *laufender*
            belegt **keinen Fortschritt** — ein festgefahrener Cycles-Kern schlägt
            weiter. Die Wache schlägt nur auf Stille an, und nur darauf.
            *Warum jetzt voreingestellt:* Am 20.08. auf der GPU nachgemessen
            (`auf-20260820-19`) — 88 Schläge, längste Lücke 2,10 s, keine verlorenen
            Nummern. Vorher war es eine Vermutung von der CPU, und Vermutungen bleiben in
            diesem Projekt ausgeschaltet. Der Preis ist ein Faden und rund zehn Bytes je
            zwei Sekunden; der Gewinn ist, dass ein hängender Lauf nach 10 statt nach 900
            Sekunden auffällt — **sobald der erste Schlag geschrieben ist.**
            *Davor gilt eine andere Zahl:* Solange noch kein Schlag da ist, wacht die
            Wache mit dem Anlauf aus :func:`anlauf_frist_s` (:data:`ANLAUF_S`, 60 s), denn
            ein Blender-Kaltstart samt Python-Laden dauert länger als ein Takt (gemessen
            10.09.2026: 12,63 s). Ein Lauf, der **nie** einen Schlag schreibt — Blender
            startet nicht, falsches Binary, Hänger im GLB-Import —, fällt darum nach
            60 s auf und nicht nach 10.
        timeout: Die **Gesamtfrist** in Sekunden, oder ``None`` für keine.
            Voreingestellt ist :data:`ZEITDECKEL_HOMESTATION_S`, und der Name sagt, worauf
            die Zahl ruht: Sie ist auf der schnellen Maschine gesetzt (nicht gemessen) und
            gilt streng genommen nur dort.
            **Was sie seit der Herzschlagwache noch leistet:** Sie ist kein Hängerwächter
            mehr — ein Lauf, der schon geschlagen hat und dann einfriert, fällt nach
            **10 s** auf (neunzigmal früher als diese 900 s); ein Lauf, der **nie** einen
            Herzschlag schreibt, nach **60 s** (fünfzehnmal früher). Die 60 s sind der
            Anlauf (:data:`ANLAUF_S` über :func:`anlauf_frist_s`), der den kalten
            Blender-Start deckt. Sie ist ein *Budget*, und auf einem langsamen Gerät ist
            ein Lauf, der das Budget sprengt, der Normalfall und kein Defekt.
            ``None`` ist darum erlaubt, **solange eine Stillstandswache läuft** — also bei
            voreingestelltem ``herzschlag_takt_s`` oder bei einem eigenen ``_starte``.
            Ohne Wache wird ``None`` abgewiesen: Ein Lauf, den weder eine Frist noch eine
            Wache begrenzt, ist unbegrenzt, und Ungeprüftes wird hier nicht durchgelassen.
            Wer die Zahl behalten, aber auf eine langsamere Maschine übertragen will, setzt
            :data:`ZEITFAKTOR_ENV` — sie wirkt auf jede Gesamtfrist dieses Moduls.
        stillstand_frist_s: **Wird immer abgewiesen** — der Parameter bleibt nur
            bestehen, damit ein Aufrufer eine Begründung bekommt statt eines
            ``TypeError``. Blenders Standardausgabe schweigt auf der GPU zwischen Start
            und Ende (gemessen: 175 s am Stück, `auf-20260820-18`), und damit gibt es
            keine Frist, die einen Hänger fängt, ohne gesunde Läufe abzubrechen.
            *Diese Zeile stand am Vormittag desselben Tages noch anders.* Sie erlaubte
            96 Sekunden, hergeleitet aus einer CPU-Messung — auf der Maschine, die
            wirklich rechnet, wäre das ein Werkzeug zur Zerstörung jedes Laufs über
            98 Sekunden gewesen.

    Returns:
        Report des Runners mit `beauty_png`, `material_id_png`, `depth_exr`, `depth_png`,
        `n_materialien` und `depth_normalisierung` (min/max in Metern, für die Rückrechnung
        des PNG in echte Tiefen).

        `depth_png` und `depth_normalisierung` kommen **nicht** aus Blender, sondern
        werden hier nachgerechnet — siehe :func:`_tiefe_nachbearbeiten`. Scheitert das,
        steht der Grund in `depth_png_fehler` und der Lauf gilt trotzdem als gelungen:
        Die EXR mit den echten Metern ist das massgebliche Artefakt.

    Raises:
        ContractError: `up_axis` fehlt oder ist nicht deutbar.
        SeamError: Blender fehlt oder der Lauf scheitert — oder der Standpunkt ist
            zweimal bestellt (``kamera`` neben ``auge``/``blick_auf``), siehe
            :func:`_standpunkt_pruefen`. Dann wird weder aufgeraeumt noch gestartet.
    """
    # Die Abweisung steht VOR jeder Starterwahl. Sonst verschluckt der Herzschlag-Zweig
    # sie, seit er voreingestellt ist — und ein Aufrufer, der stillstand_frist_s setzt,
    # bekäme stillschweigend etwas anderes als bestellt.
    if stillstand_frist_s is not None:
        raise SeamError(
            f"stillstand_frist_s={stillstand_frist_s} s — für Blenders STANDARDAUSGABE "
            f"gibt es keinen zulässigen Wert, und das ist gemessen und nicht "
            f"vorsichtshalber.\n"
            f"Auf der GPU (auf-20260820-18: Blender 5.2.0 LTS, OptiX, RTX 5090, zwei "
            f"Läufe auf die Zehntelsekunde identisch) wächst sie genau dreimal: bei "
            f"1,0 s, bei 2,0 s und bei {BLENDER_GPU_STILLE_S + 2:.0f} s. Dazwischen "
            f"{BLENDER_GPU_STILLE_S:.0f} Sekunden Stille, ohne eine einzige "
            f"Fortschrittszeile. Das ist kein langsamer Takt, sondern keiner.\n"
            f"Damit bricht JEDE Frist, die kürzer ist als der ganze Lauf, einen gesunden "
            f"Lauf ab — und wie lange ein Lauf dauert, weiss man vorher nicht; das ist "
            f"der Grund, warum es eine Wache gibt.\n"
            f"**Was du stattdessen willst, gibt es schon:** 'herzschlag_takt_s' ist "
            f"voreingestellt und schreibt ein eigenes Lebenszeichen, statt auf Cycles zu "
            f"warten. Auf derselben Karte gemessen (auf-20260820-19): 88 Schläge über "
            f"176 s, längste Lücke 2,10 s."
        )

    # KEINE FRIST UND KEINE WACHE — das eine ist erlaubt, beides zusammen nicht.
    #
    # `timeout=None` heisst: Die Stillstandswache urteilt, nicht die Uhr. Das ist auf einem
    # langsamen Geraet die richtige Aufteilung. Ohne Wache bliebe aber gar nichts uebrig,
    # und ein unbegrenzter Prozess ist kein «grosszuegiger» Lauf, sondern ein ungeprueftes
    # Durchlassen.
    if timeout is None and _starte is None and herzschlag_takt_s is None:
        raise SeamError(
            "timeout=None UND herzschlag_takt_s=None — dann begrenzt diesen Lauf gar "
            "nichts mehr: keine Frist auf der Uhr und keine Wache auf dem Fortschritt. "
            "Genau eines von beidem muss stehen.\n"
            "Gemeint ist vermutlich: «lauf so lange, wie du brauchst, solange du lebst». "
            "Das ist der voreingestellte Herzschlag (herzschlag_takt_s bei "
            f"{HERZSCHLAG_TAKT_S} s) zusammen mit timeout=None."
        )
    # ZWEI STANDPUNKTE WERDEN VOR DEM AUFRAEUMEN ABGEWIESEN (23.09.2026). Die Pruefung
    # steht auch in `_multipass_argumente` — dort erst NACH dem Loeschen der Ausgaben
    # des Vorlaufs. Eine Bestellung, die nie haette laufen koennen, soll keine Dateien
    # kosten.
    _standpunkt_pruefen(kamera=kamera, auge=auge, blick_auf=blick_auf)
    # DER SPLAT MUSS DA SEIN, BEVOR BLENDER STARTET — eine fehlende Datei soll nicht erst
    # nach dem Kaltstart auffallen, und nie als Bild ohne Umgebung.
    if kontext_ply is not None and not Path(kontext_ply).is_file():
        raise SeamError(
            f"kontext_ply: Die Splat-Datei {Path(kontext_ply).name!r} gibt es nicht. "
            f"Ohne sie wird nicht gerechnet — ein Bild ohne die bestellte Umgebung sähe "
            f"aus wie eines mit.")
    if materialien_json is not None and not Path(materialien_json).is_file():
        raise SeamError(
            f"materialien_json: Die Materialwahl {Path(materialien_json).name!r} gibt es "
            f"nicht. Ohne sie wird nicht gerechnet — das Bild trüge sonst die Materialien des "
            f"Modells statt der gewählten.")
    if umfeld_json is not None and not Path(umfeld_json).is_file():
        raise SeamError(
            f"umfeld_json: Der Plan des Umfelds {Path(umfeld_json).name!r} fehlt. Ohne ihn "
            f"wird nicht gerechnet — das Bild trüge sonst kein Umfeld, und es fiele nicht auf.")
    if umgebung_hdr is not None and not Path(umgebung_hdr).is_file():
        raise SeamError(
            f"umgebung_hdr: Das Himmelsbild {Path(umgebung_hdr).name!r} gibt es nicht. Ohne "
            f"es wird nicht gerechnet — ein Bild ohne die bestellte Stimmung saehe aus wie "
            f"eines mit.")
    frist = _gesamtfrist(timeout, was="timeout")

    if _starte is not None:
        starte = _starte
    elif herzschlag_takt_s is not None:
        starte = starter_mit_wache(
            fortschritt.wache_fuer_datei(
                Path(out_dir) / HERZSCHLAG_DATEI,
                frist_s=HERZSCHLAG_AUSFAELLE * herzschlag_takt_s,
                # DER ANLAUF HAT HIER GEFEHLT, und das war die Zeitgrenze, die auf einem
                # langsamen Geraet als erste zuschlaegt — grundlos.
                #
                # Vor dem ersten Herzschlag gibt es die Datei nicht; die Marke ist `None`,
                # die Wache zaehlt keinen Schritt, und ohne `anlauf_s` gilt vom ersten
                # Blick an die kurze Frist von 10 s (`HERZSCHLAG_AUSFAELLE` ×
                # `herzschlag_takt_s`). Dazwischen liegt aber der ganze
                # Blender-Start: GEMESSEN am 10.09.2026 in dieser Umgebung sind das beim
                # ersten Start 12,63 s fuer ein blosses `--version` (danach 0,66 / 0,26 /
                # 0,15 s) — und der Runner laedt danach noch sein Python. Ein kalter Start
                # riss die 10 s also ZUVERLAESSIG, nicht gelegentlich.
                #
                # Derselbe Befund hatte am 10.09.2026 schon die Standardausgabe-Wache
                # getroffen und dort `ANLAUF_S` bekommen (siehe `starter_mit_wache`). Die
                # Herzschlagwache ist beim Nachziehen uebersehen worden — auf der
                # HomeStation faellt das kaum auf, weil Blender dort im Seitencache liegt.
                # Auf einem Laptop, der die Software zum ersten Mal startet, faellt es
                # jedes Mal auf.
                #
                # DER ANLAUF GEHT DURCH `zeitfaktor()`, die kurze Frist nicht: Der
                # Kaltstart ist Rechenzeit und wird auf einem langsameren Geraet laenger;
                # der Herzschlagtakt kommt aus unserem eigenen Faden und bleibt gleich.
                anlauf_s=anlauf_frist_s(),
                name="Herzschlag des Blender-Laufs"),
            takt_s=min(TAKT_S, herzschlag_takt_s))
    else:
        starte = _default_starte
    drehen = needs_rotation(up_axis)          # wirft ContractError, wenn up_axis fehlt

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    # Ausgaben eines frueheren Laufs VOR dem Start entfernen — nicht nur den Report.
    #
    # Vorgeschichte: In Sitzung 03 wurde der Report geloescht, weil ein abgestuerzter Lauf
    # sich sonst am liegengebliebenen Report gesundmeldete. In Sitzung 05 stellte sich
    # heraus, dass dasselbe eine Datei weiter noch galt: Der Runner erklaerte den Lauf fuer
    # gelungen, sobald eine `tiefe_*.exr` im Verzeichnis lag — auch die des Vorlaufs. Weil
    # `out_dir` ueblicherweise wiederverwendet wird, verwies ein gescheiterter Lauf dann auf
    # das Bild von gestern.
    #
    # Die Lehre, die dieses Projekt mehrfach gelernt hat: Die Existenz einer Datei ist kein
    # Beleg fuer ihren Inhalt. Darum wird hier abgeraeumt statt geprueft.
    bericht = out_dir / "blender-report.json"
    bericht.unlink(missing_ok=True)
    (out_dir / BLENDER_FEHLER_DATEI).unlink(missing_ok=True)
    # DER HERZSCHLAG DES VORLAUFS MUSS MIT WEG, und das ist mehr als Ordnung.
    #
    # `out_dir` wird ueblicherweise wiederverwendet. Blieb die alte `herzschlag.txt`
    # liegen, sah die Wache beim allerersten Blick eine gueltige Marke — und zaehlte damit
    # einen Schritt, den es in diesem Lauf nie gab. Der Anlauf ein paar Zeilen weiter oben
    # waere dann sofort verbraucht, und es galte vom Start weg die kurze Frist von 10 s,
    # die der kalte Blender-Start zuverlaessig reisst. Die Datei des Vorlaufs haette den
    # neuen Lauf umgebracht.
    #
    # Dieselbe Lehre wie beim Report und bei den Bildern zwei Zeilen tiefer: Die Existenz
    # einer Datei ist kein Beleg fuer ihren Inhalt — und hier nicht einmal fuer ihren Lauf.
    (out_dir / HERZSCHLAG_DATEI).unlink(missing_ok=True)
    for muster in ("tiefe_*.exr", "tiefe_norm.png", "material_id.png", "beauty_*.png",
                   "material_id_ohne_kontext.png"):
        for alt_datei in out_dir.glob(muster):
            alt_datei.unlink(missing_ok=True)

    cmd = [
        finde_blender(), "--background", "--factory-startup",
        "--python", str(BLENDER_RUNNER), "--",
        *_multipass_argumente(glb_path, out_dir, drehen=drehen, aufloesung=aufloesung,
                              samples=samples, beauty=beauty, material_id=material_id,
                              kamera=kamera, auge=auge, blick_auf=blick_auf,
                              brennweite=brennweite, kamera_modus=kamera_modus,
                              shift_y=shift_y, gelaende_z=gelaende_z,
                              hoehe=hoehe, herzschlag_takt_s=herzschlag_takt_s,
                              kamera_huellbox=kamera_huellbox, sonne=sonne,
                              deckungsgrad=deckungsgrad, augenhoehe=augenhoehe,
                              bias_grad=bias_grad, kontext_ply=kontext_ply,
                              kontext_matrix=kontext_matrix,
                              kamera_ausschnitt=kamera_ausschnitt, haus_gross=haus_gross,
                              umgebung_hdr=umgebung_hdr, umgebung_staerke=umgebung_staerke,
                              umgebung_drehung=umgebung_drehung,
                              umgebung_weiss=umgebung_weiss,
                              umgebung_belichtung=umgebung_belichtung,
                              umgebung_toenung=umgebung_toenung,
                              umgebung_licht=umgebung_licht,
                              abstand_fest_m=abstand_fest_m,
                              materialien_json=materialien_json,
                              umfeld_json=umfeld_json),
    ]

    ergebnis = starte(cmd, frist)

    # Zwei unabhaengige Bedingungen, beide notwendig: Der Prozess muss sauber geendet
    # haben UND einen Report hinterlassen haben. Nur die Datei zu pruefen genuegt nicht
    # (siehe oben), nur den Rueckgabewert auch nicht — Blender kann 0 melden und am
    # Compositor gescheitert sein.
    if ergebnis.returncode != 0:
        # DER REPORT WIRD MITGELESEN, und das war er bis zum 19.09.2026 nicht.
        # `blender_depth_stage` schreibt `blender-report.json` mit dem Feld `error`
        # **auch wenn es scheitert**, und meldet den Fehlschlag danach ueber den
        # Rueckgabewert 1. Hier stand nur `(stderr or stdout)`, also die letzten 1500
        # Zeichen Blender-Rauschen — und der eine Satz, der die Ursache nennt, lag
        # ungelesen daneben. Dieselbe Lage wie bei ifcopenshell, eine Ebene hoeher.
        raise SeamError(
            f"Blender endete mit Code {ergebnis.returncode}:\n"
            f"{_satz_der_ausnahme(out_dir) or _fehlertext(ergebnis, bericht)}"
        )
    if not bericht.exists():
        # HIER ausdruecklich OHNE `bericht`: Die Datei fehlt ja gerade, das ist der
        # Befund. Sie trotzdem zu uebergeben waere harmlos, aber es stuende da, als
        # erwarte jemand etwas von ihr.
        raise SeamError(
            f"Blender schrieb keinen Report (Code {ergebnis.returncode}):\n"
            f"{_fehlertext(ergebnis)}"
        )
    report = json.loads(bericht.read_text(encoding="utf-8"))
    if not isinstance(report, dict):
        raise SeamError(
            f"blender-report.json enthält kein Objekt, sondern "
            f"{type(report).__name__}. Eine abgeschnittene oder fremde Datei — der Lauf "
            f"ist damit nicht deutbar."
        )
    # DIE NACHBEARBEITUNG BEKOMMT NICHT DEN HERZSCHLAG-STARTER, und das ist eine
    # Fehlerbehebung und keine Vereinfachung.
    #
    # Hier stand `_starte=starte`. Ist der Herzschlag an — die Voreinstellung —, war
    # `starte` der ueberwachte Starter MIT DER WACHE DIESES LAUFS. Faellt die
    # EXR-Normalisierung auf einen zweiten Blender-Prozess zurueck, lief dieser zweite
    # Prozess damit unter einer Wache auf `herzschlag.txt`, die niemand mehr schreibt:
    # Blender ist zu diesem Zeitpunkt beendet, die Datei ruehrt sich nicht mehr, und die
    # Stillstandsuhr der WIEDERVERWENDETEN Wache laeuft seit dem letzten Schlag. Der
    # zweite Prozess waere also fast sofort als «Stillstand» abgeraeumt worden — und weil
    # `_tiefe_nachbearbeiten` jeden Fehlschlag als Feld meldet, stuende danach nur ein
    # irrefuehrendes `depth_png_fehler` im Report, ohne Tiefen-PNG.
    #
    # `_starte` (die Naht des Aufrufers) wird weitergereicht wie bisher; nur der intern
    # gebaute Wachstarter bleibt, wo er hingehoert: beim Renderlauf.
    return _tiefe_nachbearbeiten(
        report, out_dir,
        # Ohne Gesamtfrist fuer den Lauf hat die Nachbearbeitung trotzdem eine: Hinter ihr
        # steht keine Wache, genau wie bei den IFC-Laeufen.
        timeout=frist if frist is not None
        else _gesamtfrist(GESAMTFRIST_NACHBEARBEITUNG_S, was="timeout"),
        _starte=_starte)


def tiefe_neu_normieren(report: dict, out_dir, *, ferne_abstand: float | None = None,
                        timeout: float | None = None, _starte=None) -> dict:
    """Das Tiefen-PNG eines fertigen Multipass **aus seiner EXR neu rechnen** — mit dem
    Messschalter ``ferne_abstand`` (23.09.2026). **Nur fuer Messungen.**

    Dieselbe Nachbearbeitung, die :func:`glb_zu_multipass` am Ende ohnehin faehrt
    (:func:`_tiefe_nachbearbeiten`), ein zweites Mal und mit Abstand. Die EXR ist das
    massgebliche Artefakt; das PNG ist ihre Ableitung und darf darum neu abgeleitet werden.
    ``tiefe_norm.png``, ``depth_png``, ``depth_normalisierung`` und ``depth_png_fehler``
    werden dabei **ersetzt**, nicht ergaenzt — ein Report, der auf ein altes PNG zeigt,
    waere schlimmer als einer ohne.

    **Warum nicht als Angabe von** :func:`glb_zu_multipass`. Dessen Parameter werden an
    der Naht des Abholers gezaehlt (``abholer.MULTIPASS_DURCHGEREICHT`` /
    ``MULTIPASS_STEHENGEBLIEBEN``, bewacht in tests/test_durchreichung_verarbeiter.py) und
    gegen das Trockenkommando gehalten (tests/test_seams.py). Ein Messschalter, der den
    Blender-Lauf gar nicht beruehrt, gehoert nicht in diese Zaehlung. Der Preis: Das PNG
    wird mit Schalter zweimal geschrieben — Arithmetik auf einem Zahlenfeld, kein zweiter
    Render.

    Args:
        ferne_abstand: siehe :func:`aiimaging.bildschreiben.normalisiere_tiefe`. ``None``
            oder ``0`` rechnet das PNG wie :func:`glb_zu_multipass` es schon tat.
        timeout: Frist fuer einen EXR-Leserueckfall ueber Blender, umgerechnet mit dem
            Zeitfaktor wie jede Gesamtfrist dieses Moduls. ``None`` heisst hier die
            Vorgabe der Nachbearbeitung — wie in :func:`glb_zu_multipass` ohne
            Gesamtfrist.

    Returns:
        Der ergaenzte ``report`` (dasselbe Objekt). Scheitert die Normierung — auch an
        einem unbrauchbaren Abstand —, steht der Grund in ``depth_png_fehler`` und
        ``depth_png`` ist ``None``; die Normierung wirft nichts, wie in
        :func:`_tiefe_nachbearbeiten`. **Geworfen wird vorher** ein
        :class:`aiimaging.seams.SeamError`, wenn ``timeout`` selbst unbrauchbar ist
        (:func:`_gesamtfrist`) — im Kettenweg prueft :func:`glb_zu_multipass` denselben
        Wert schon davor.
    """
    return _tiefe_nachbearbeiten(
        report, Path(out_dir),
        timeout=_gesamtfrist(GESAMTFRIST_NACHBEARBEITUNG_S if timeout is None
                             else timeout, was="timeout"),
        _starte=_starte, ferne_abstand=ferne_abstand)


def _tiefe_nachbearbeiten(report: dict, out_dir: Path, **kw) -> dict:
    """:func:`_tiefe_nachbearbeiten_innen` — und danach die Datei nachtragen.

    **Befund ``auf-20261008-272``:** ``depth_normalisierung`` stand nur im zurückgegebenen
    Bericht, in ``blender-report.json`` blieb ``null`` (Blender schreibt die Datei, bevor
    hier normiert wird). Wer die Ablage auswertet, musste die Normierung nachrechnen. Seither
    werden die drei Felder in die Datei nachgetragen; scheitert das, bleibt der Lauf gültig.
    """
    report = _tiefe_nachbearbeiten_innen(report, out_dir, **kw)
    datei = Path(out_dir) / "blender-report.json"
    if datei.is_file():
        try:
            inhalt = json.loads(datei.read_text(encoding="utf-8"))
            if isinstance(inhalt, dict):
                for feld in ("depth_png", "depth_normalisierung", "depth_png_fehler"):
                    inhalt[feld] = report.get(feld)
                datei.write_text(json.dumps(inhalt, ensure_ascii=False, indent=2),
                                 encoding="utf-8")
        except (OSError, ValueError, TypeError):
            pass
    return report


def _tiefe_nachbearbeiten_innen(report: dict, out_dir: Path,
                          *, timeout: float = GESAMTFRIST_NACHBEARBEITUNG_S,
                          _starte=None, ferne_abstand: float | None = None) -> dict:
    """Aus der EXR das normalisierte PNG rechnen — auf dieser Seite der Prozessgrenze.

    Bis zum 18.08.2026 tat das der Runner selbst. Der Schritt ist hierher gewandert,
    weil Blender 5.2 die Multilayer-EXR, die es dort schreiben **muss**, selbst nicht
    wieder einlesen kann (`bpy.data.images.load` liefert 0×0 mit 0 Kanälen). Die volle
    Begründung samt Messwerten steht in :mod:`aiimaging.bildschreiben`.

    Warum das die bessere Naht ist, unabhängig vom Fehler: Eine Normalisierung ist
    Arithmetik auf einem Zahlenfeld. Sie hier zu rechnen heisst, sie **ohne Blender,
    ohne GPU und ohne Prozessgrenze** testen zu können — Regel 4 in ihrer schärfsten
    Lesart. Und es gibt nur noch **einen** Weg zum PNG statt eines je Blender-Fassung;
    zwei Wege wären eine stille Abweichung, die niemand bemerkt.

    Der Schritt ist bewusst **nicht** tödlich: Scheitert er, bleibt der Blender-Lauf
    gültig. Die EXR ist das massgebliche Artefakt — sie trägt echte Meter, das PNG ist
    ihre verlustbehaftete Ableitung für das Bildmodell. Was schiefging, steht in
    `depth_png_fehler`, nicht in einem Traceback.
    """
    from aiimaging import bildschreiben               # spät, damit `seams` leicht bleibt

    # Überschreiben, nicht ergänzen. Diese Naht ist ab jetzt der einzige Erzeuger von
    # `depth_png`; ein Wert, der schon im Report stand, stammt aus einem Runner, der
    # nicht mehr normalisiert — also aus einem früheren Lauf oder einer fremden Fassung.
    # Ihn stehen zu lassen hiesse, auf eine Datei zu zeigen, die niemand geschrieben hat.
    # Das ist dieselbe Lehre wie beim Abräumen der Altdateien weiter oben: Ein Feld im
    # Report ist kein Beleg für eine Datei auf der Platte.
    report["depth_png"] = None
    report["depth_normalisierung"] = None
    report["depth_png_fehler"] = None

    exr = report.get("depth_exr")
    if not exr:
        report["depth_png_fehler"] = "Report nennt keine `depth_exr` — nichts zu normalisieren."
        return report
    if not Path(exr).exists():
        report["depth_png_fehler"] = f"`depth_exr` zeigt auf {exr}, dort liegt nichts."
        return report

    ziel = Path(out_dir) / "tiefe_norm.png"
    try:
        # `timeout` und `_starte` weiterreichen: Der stdlib-Leser kann nicht jede
        # EXR-Spielart, und sein Rückfall ist ein zweiter Blender-Prozess. Ohne diese
        # beiden Argumente liefe er ohne Naht und mit einem Zeitlimit, das der Aufrufer
        # nie gesetzt hat.
        #
        # `ferne_abstand` nur, wenn gesetzt (Messschalter, 23.09.2026): Ohne ihn bleibt
        # dieser Aufruf Wort fuer Wort der von vorher — auch fuer eine Attrappe, die
        # mitschreibt, was sie bekommt.
        weiter = {} if ferne_abstand is None else {"ferne_abstand": ferne_abstand}
        # DIE UMGEBUNG STRECKT DIE SKALA NICHT (auf-20261008-271) — nur mit Splat.
        if report.get("kontext"):
            from aiimaging import maske as _maske
            umgebung = _maske.umgebung_je_bildpunkt(report)
            if umgebung is not None:
                weiter["umgebung"] = umgebung
                # Nur auf dem Netz-Weg gesetzt (13.10.2026): Ohne Netz bleibt der Aufruf
                # Wort fuer Wort der bisherige — auch fuer eine mitschreibende Attrappe.
                if not _kontext.wird_geglaettet(report):
                    weiter["glaetten"] = False
        normalisierung = bildschreiben.tiefe_exr_zu_png(
            exr, ziel, timeout=timeout, _starte=_starte, **weiter)
    except Exception as e:                              # Befund als Feld, nicht als Absturz
        report["depth_png_fehler"] = f"{type(e).__name__}: {e}"
        return report

    # Nachsehen statt behaupten — dieselbe Prüfung, die `render.rendere` am Ende macht.
    # Ein Schreiber, der einen Pfad zurückgibt, ohne etwas zu hinterlassen, ist ein
    # Fehlschlag und kein Erfolg mit fehlender Datei.
    if not ziel.is_file() or ziel.stat().st_size == 0:
        report["depth_png_fehler"] = (
            f"Die Normalisierung meldete Erfolg, aber {ziel.name} fehlt oder ist leer."
        )
        return report

    report["depth_normalisierung"] = normalisierung
    report["depth_png"] = str(ziel)
    return report


def baue_kommando_multipass(glb_path, out_dir, *, up_axis, aufloesung: int = 512,
                            samples: int = 16, beauty: bool = True,
                            material_id: bool = True, kamera=None, auge=None,
                            blick_auf=None, brennweite=None,
                            kamera_modus=None, shift_y=None,
                            gelaende_z=None, hoehe=None,
                            herzschlag_takt_s: float | None = HERZSCHLAG_TAKT_S,
                            kamera_huellbox=None,
                            sonne=None, deckungsgrad=None, augenhoehe=None,
                            bias_grad=None, kontext_ply=None,
                            kontext_matrix=None, kamera_ausschnitt: bool = False, haus_gross: bool = False,
                         umgebung_hdr=None, umgebung_staerke=None,
                         umgebung_drehung=None, umgebung_weiss=None,
                         umgebung_belichtung=None, umgebung_toenung=None,
                         umgebung_licht=None,
                         abstand_fest_m=None, materialien_json=None,
                         umfeld_json=None) -> list[str]:
    """Nur das Blender-Kommando bauen, ohne es auszuführen.

    Für Tests und zur Fehlersuche: zeigt, ob die Prozessgrenze richtig konstruiert ist —
    insbesondere, ob `--rotiere-z-up` bei Z-up-Quellen gesetzt wird.
    """
    return [
        "blender", "--background", "--factory-startup",
        "--python", str(BLENDER_RUNNER), "--",
        *_multipass_argumente(glb_path, out_dir, drehen=needs_rotation(up_axis),
                              aufloesung=aufloesung, samples=samples,
                              beauty=beauty, material_id=material_id,
                              kamera=kamera, auge=auge, blick_auf=blick_auf,
                              brennweite=brennweite, kamera_modus=kamera_modus,
                              shift_y=shift_y, gelaende_z=gelaende_z,
                              hoehe=hoehe,
                              herzschlag_takt_s=herzschlag_takt_s, sonne=sonne,
                              # `kamera_huellbox` fehlte hier bis zum 26.08.2026 —
                              # der Trockenlauf zeigte ein Kommando, das der echte Lauf
                              # so nie startete. Genau das Auseinanderlaufen, gegen das
                              # `_multipass_argumente` als GEMEINSAME Stelle gebaut ist:
                              # Der Helfer war geteilt, die Aufrufe waren es nicht.
                              kamera_huellbox=kamera_huellbox,
                              deckungsgrad=deckungsgrad, augenhoehe=augenhoehe,
                              bias_grad=bias_grad, kontext_ply=kontext_ply,
                              kontext_matrix=kontext_matrix,
                              kamera_ausschnitt=kamera_ausschnitt, haus_gross=haus_gross,
                              umgebung_hdr=umgebung_hdr, umgebung_staerke=umgebung_staerke,
                              umgebung_drehung=umgebung_drehung,
                              umgebung_weiss=umgebung_weiss,
                              umgebung_belichtung=umgebung_belichtung,
                              umgebung_toenung=umgebung_toenung,
                              umgebung_licht=umgebung_licht,
                              abstand_fest_m=abstand_fest_m,
                              materialien_json=materialien_json,
                              umfeld_json=umfeld_json),
    ]


# ── Alte Namen ───────────────────────────────────────────────────────────────────────
# Der Lauf liefert seit dem Multipass nicht mehr nur eine Tiefenkarte, sondern vier
# Ausgaben; `…_tiefenkarte` benennt also nur noch einen Teil dessen, was passiert. Die
# alten Namen bleiben als Alias stehen, weil sie in `docs/`, in bestehenden Tests und in
# der MCP-Anbindung vorkommen: Ein blosses Umbenennen wäre ein stiller Bruch für jeden
# Aufrufer ausserhalb dieses Repos — und die Prozessgrenze ist genau die Stelle, an der
# dieses Projekt keine stillen Brüche will. Neuer Code nimmt die `…_multipass`-Namen.
glb_zu_tiefenkarte = glb_zu_multipass
baue_kommando_tiefenkarte = baue_kommando_multipass


__all__ = [
    "ContractError", "SeamError",
    "baue_kommando_multipass", "baue_kommando_tiefenkarte",
    "finde_blender", "finde_ifc_python",
    "glb_zu_multipass", "glb_zu_tiefenkarte", "ifc_raeume", "ifc_zu_glb",
    "tiefe_neu_normieren",
]
