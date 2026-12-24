"""Die Bildkette als Knotengraph — bauen, ausführen, zwischenspeichern.

Wozu dieses Modul da ist
------------------------
``graph.py`` trägt seit Phase 2 den Kern: typisierter DAG, topologische Sortierung,
Artefakt-Cache mit Inhalts-Hashing. Benutzt hat ihn bis hierher niemand — es gab keine
echten Knoten zu verketten. Jetzt gibt es sie (IFC→glb, Multipass, Render,
Geometrie-QA), und ``werkzeuge.enqueue_render`` verdrahtet sie als **gerade Abfolge**:
fest verdrahtet, ohne Zwischenspeicher, ohne Wiedereinstieg.

Dieses Modul ist der Schritt von der Abfolge zum Graphen. Der Unterschied ist nicht
Vokabular, sondern messbar:

* Wer nur den **Prompt** ändert, darf die teure Geometriestufe nicht erneut rechnen.
* Wer die **Geometrie** ändert, muss alles dahinter neu rechnen.

Beides entsteht **allein** aus den Inhalts-Hashes: Der Hash eines Knotens enthält die
Hashes seiner Vorgänger (``graph.inhalts_hash``). Es gibt in diesem Modul keine einzige
Zeile programmierter Invalidierung — es gibt nichts zu invalidieren, weil ein geänderter
Vorgänger schlicht einen anderen Schlüssel ergibt. Wo eine Regel „bei Änderung von X
lösche Y" stünde, wäre sie der erste Ort, an dem der Cache eines Tages falsche Treffer
liefert.

Innerer und äusserer Graph
--------------------------
Von aussen ist unsere ganze Bildkette **ein** Knoten in KosmoOrbits Pipeline; innen ist
sie selbst ein Graph (``docs/EINBINDUNG_KOSMOORBIT_2026-08-14.md``, Kap. 2). Der
Unterschied zeigt sich genau hier, im Datenfluss:

* **Aussen** (KosmoOrbit, ``mergeInputs``): Kanten entstehen über **Feldnamen-Gleichheit**,
  die Ausgaben aller Vorgänger werden übereinandergelegt und weitergereicht.
* **Innen** (hier): Kanten sind **Knoten-IDs**, und jeder Knoten bekommt die Ausgaben
  seiner Vorgänger als Liste **in der Reihenfolge seiner Eingänge** — nicht verschmolzen.
  Die QA-Stufe hat zwei Eingänge (Soll aus dem Multipass, Ist aus dem Render); würden sie
  verschmolzen, wäre nicht mehr entscheidbar, welches ``depth_png`` gemeint ist.

Der Bild-Eingang — und wo er heute endet
----------------------------------------
Seit dem 19.09.2026 kann ein Bild **zurück in eine Rechnung**: ``ART_NACHRENDER`` hat
einen zweiten Eingangsslot für ``bild_png``, und ``ART_BILDQUELLE`` holt eine Bilddatei
von der Platte in den Graphen (``haenge_nachrender_an``). Damit existiert der Pfad für
«Hineinskizzieren»: rendern → die PNG öffnen und hineinzeichnen → dieselbe Datei als
Bildquelle → nachrendern.

**Drei Grenzen, und sie sind gemessen, nicht befürchtet:**

1. **Die Tiefenkarte bleibt Pflicht.** ``render.RenderAuftrag.depth_png`` hat keinen
   Vorgabewert, und ``render.pruefe_auftrag`` lehnt einen Auftrag ohne sie ab. Für das
   Hineinskizzieren ist das richtig — der Strich soll in derselben Geometrie landen. Eine
   **reine** Bildbearbeitung ohne Modell («Photoshop ersetzen») geht damit **nicht**: Sie
   bräuchte einen Auftrag, der ein Bild ohne Geometrie annimmt.
2. **Ob das Ausgangsbild beim Modell ankommt, hängt an der Pipeline.** Hat sie keinen
   eigenen Steuereingang, bekommt die Tiefenkarte den einen Bildeingang und das
   Ausgangsbild fällt weg. Am Gerät gemessen ist das für ``qwen-image-edit-2511``
   (``auf-20260818-09``) und für den **Vorgabe-Backbone** ``z-image-turbo``
   (``auf-20260919-123``, bestätigt ``auf-20260922-137``) — bei beiden kommt es **nicht**
   an. Für alle anderen ist es nicht gemessen. Die Auskunft steht seit dem 22.09.2026 am
   Registereintrag (``bildeingang_traegt``); siehe :func:`bildeingang_lage`.
3. **Der fremde Vertrag hat kein Feld dafür.** ``kosmo_szene.BEKANNTE_FELDER`` kennt kein
   Eingangsbild, und ein erfundenes Feld wird als unbekannt **abgelehnt**. Der Weg über
   KosmoOrbit existiert also nicht; aus Python heraus existiert er (Regel 4).

Zwei Schichten, und jedes Bild weiss, welche es ist
--------------------------------------------------
**Owner-Entscheid 19.09.2026, nachmittags** — und er berichtigt den Bau vom Vormittag:

* **Layer 1, der Geometrielayer.** Aus dem Modell gerechnet, gegen die Tiefenkarte
  gemessen. Er trägt ein **eigenes** Geometrie-Urteil.
* **Layer 2, der AI-Imaging-Layer.** Pixelbasiert, darauf aufgesetzt — Hineingezeichnetes,
  Lichtstimmung, Materialvarianten; der Lightroom- und Photoshop-Ersatz. Er trägt **kein
  eigenes** Geometrie-Urteil, wohl aber das **seiner Basis**.

Am Vormittag hatte die Kette gelernt, ein von Hand bearbeitetes Bild mit einem Vorbehalt
zu versehen (:data:`FELD_HANDEINGRIFF`): Die Prüfung meldet «nicht anwendbar». Das ist
richtig und war zu grob — mit dem eigenen Urteil verschwand auch das Urteil über die
Geometrie **darunter**. Bei einer Variantenstudie will genau das jemand wissen.

    *Ein Vorbehalt soll die Auskunft einschränken, nicht sie löschen.*

Getragen wird das von :data:`FELD_SCHICHT` (welche Schicht dieses Bild ist) und
:data:`FELD_BASIS` (das Urteil der Basis, ausdrücklich als fremdes). Die beiden Urteile
stehen unter **verschiedenen Namen auf verschiedenen Ebenen** und sind nie verwechselbar:
``bestanden`` ist immer das eigene, ``basis['geometrie_bestanden']`` immer das der Basis.
Wo der Block herkommt und warum er nie zwischengespeichert wird, steht bei
:func:`schichtbefund`.

Zwei Wege nebeneinander
-----------------------
``werkzeuge.enqueue_render`` bleibt unangetastet, bis diese Kette belegt ist. Zwei Wege
nebeneinander sind vorübergehend in Ordnung; ein halb umgebauter ist es nicht.

Abhängigkeiten: nur stdlib und das eigene Paket. Kein ``bpy``, kein ``ifcopenshell``,
kein ``torch`` auf Modulebene — die ganze Kette läuft mit Attrappen ohne GPU und ohne
Blender durch (siehe ``AUSFUEHRER``).
"""
from __future__ import annotations

import hashlib
import inspect
import json
import re
import shutil
import tempfile
import time
from collections.abc import Callable, Sequence
from functools import lru_cache
from pathlib import Path
from xml.parsers import expat

from aiimaging import (
    backbone, bildlesen, bildschreiben, contracts, einlass, geometrie_qa, glbbox, haustreue, kameras,
    kontext, kontext_netz, maske, projekt, realityscan,
    raumkamera, render, seams, tiefenschaetzer, torwaechter,
)
from aiimaging.graph import (
    FASSUNG_ANFANG, ArtefaktCache, Bedarf, Graph, GraphError, Knoten, inhalts_hash,
    pruefe_bedarf,
)

# --------------------------------------------------------------------------------------
# Namen
# --------------------------------------------------------------------------------------

#: Knotenarten der Standardkette. Die Art entscheidet, **welche** Funktion rechnet
#: (``AUSFUEHRER``); die Knoten-ID entscheidet nur, wie verdrahtet wird. Beide fallen in
#: der Standardkette zufällig zusammen — verlassen darf sich darauf nichts.
ART_GEOMETRIE = "geometrie"
ART_MULTIPASS = "multipass"
#: Die dritte ``rahmung`` neben Bauwerk und Szene, für Standpunkte, die die Visbox selbst wählt (A1588):
#: wie «bauwerk», und füllt das Haus danach weniger als ein Viertel des Bildes, stellt der Runner die Kamera nach.
RAHMUNG_HAUS = "haus"
ART_RENDER = "render"
ART_QA = "qa"

#: Zwei Arten **ausserhalb** der Standardkette: der Bild-Eingang.
#:
#: **Der Befund, der sie erzwingt** (`docs/PLAN_BIS_FEBRUAR_2027.md`, November, und hier
#: am 19.09.2026 nachgemessen): Der `render`-Knoten hat genau einen Eingangsslot, und der
#: muss ein Multipass sein (``BEDARF[ART_RENDER]``). Ein Bild kann im Graphen entstehen
#: und verglichen werden — **zurück in eine Rechnung kommt es nie.** Damit haben
#: «Hineinskizzieren» und «Photoshop ersetzen» keinen Pfad.
#:
#: Warum zwei **neue** Arten und nicht ein zweiter Slot am `render`-Knoten: ``Bedarf``
#: kennt keinen wahlweisen Slot. Ein zweiter deklarierter Slot machte jeden heutigen
#: `render`-Knoten zu einem Verdrahtungsfehler (``pruefe_bedarf`` → ``fehlender-eingang``,
#: Schwere ``error``) — ein neues Tor, das sperrt, was gestern lief. Die bestehende Kette
#: bleibt darum Zeile für Zeile, wie sie war.
#:
#: ``ART_BILDQUELLE`` ist der Weg, auf dem **ein Mensch** wieder hereinkommt: eine Datei
#: von der Platte, mit Inhalts-Hash. Ohne sie könnte nur Maschine an Maschine reichen —
#: und genau dazwischen sitzt der Architekt, der in das Bild hineinzeichnet.
ART_BILDQUELLE = "bildquelle"
ART_NACHRENDER = "nachrender"

#: Das Feld, mit dem ein Bild mitführt, dass ein **Mensch** daran war.
#:
#: **Owner-Entscheid 19.09.2026.** Zeichnet jemand einen Balkon ins Bild, den das Modell
#: nicht hat, misst die Geometrie-QA genau die Abweichung, die der Mensch **absichtlich**
#: erzeugt hat. Drei Antworten waren möglich, und die gewählte ist die dritte:
#:
#: * *Prüfen wie bisher* — dann fällt **jedes** hineingezeichnete Bild durch. Eine
#:   Warnung, die immer kommt, liest nach dem dritten Mal niemand mehr.
#: * *Gar nicht prüfen* — dann trägt das Bild danach **keine Auskunft**, und später sieht
#:   ihm niemand an, ob es je geprüft war.
#: * **«Nicht anwendbar»** — die Prüfung läuft, und ihr Urteil lautet weder bestanden noch
#:   durchgefallen. *Die dritte Antwort dieses Projekts, angewandt auf den Handeingriff.*
#:
#: **Und es wird VERERBT.** Ein Nachrender eines Nachrenders trägt es weiter, und eine
#: Bildquelle setzt es von sich aus: Eine Datei, die von der Platte kommt, ist per
#: Definition nicht aus dieser Rechnung. *Ein Vorbehalt, der beim Weiterrechnen verfällt,
#: ist keiner — er ist eine Fussnote mit Verfallsdatum.*
FELD_HANDEINGRIFF = "handeingriff"

#: **Die zwei Schichten** — Owner-Entscheid 19.09.2026.
#:
#: Bis hierher kannte die Kette nur *ein* Bild: aus dem Modell gerechnet, gegen die
#: Tiefenkarte gemessen. Der Handeingriff hat daneben einen zweiten Fall aufgemacht, und
#: die erste Fassung hat ihn zu grob behandelt — sie warf mit dem eigenen Urteil auch das
#: Urteil ueber die Geometrie darunter weg. *Ein Vorbehalt soll die Auskunft
#: einschraenken, nicht sie loeschen.*
#:
#: * :data:`SCHICHT_GEOMETRIE` — **Layer 1, der Geometrielayer.** Aus dem Modell
#:   gerechnet, gegen die Tiefenkarte messbar. Er traegt ein **eigenes**
#:   Geometrie-Urteil: bestanden, durchgefallen oder nicht gemessen.
#: * :data:`SCHICHT_AI_IMAGING` — **Layer 2, der AI-Imaging-Layer.** Pixelbasiert, auf
#:   Layer 1 aufgesetzt: Hineingezeichnetes, Lichtstimmung, Materialvarianten. Er traegt
#:   **kein eigenes** Geometrie-Urteil, wohl aber das **seiner Basis**.
#:
#: **Layer 1 ist der Normalfall.** Layer 2 entsteht heute aus zwei Quellen — einem
#: Handeingriff (:data:`FELD_HANDEINGRIFF`) und einer Bildquelle von der Platte — und
#: kuenftig aus einer Rechnung ohne Modell. Ein Nachrender auf einem unberuehrten Render
#: bleibt Layer 1: Er rechnet weiter gegen dieselbe Tiefenkarte, und sein Bild ist gegen
#: sie messbar.
SCHICHT_GEOMETRIE = "geometrielayer"
SCHICHT_AI_IMAGING = "ai-imaging-layer"

#: Das Feld, mit dem **jedes Bildergebnis sagt, welche Schicht es ist**. Es steht im
#: Knotenergebnis und geht damit in den Zwischenspeicher — das darf es, weil es allein
#: aus den Eingaengen dieses Knotens folgt und aus nichts sonst.
FELD_SCHICHT = "schicht"

#: Das Feld, in dem ein Layer-2-Bild **das Urteil seiner Basis** mitfuehrt — und zwar
#: ausdruecklich als *fremdes* Urteil.
#:
#: **Die Trennung ist bindend** (Owner-Vorgabe 19.09.2026): Das eigene Urteil steht in
#: ``bestanden``, das der Basis in ``basis[BASIS_BESTANDEN]``. Zwei verschiedene Namen auf
#: zwei verschiedenen Ebenen. Ein Feld, in dem einmal das eigene und einmal das fremde
#: Urteil steht, waere genau der Fehler, gegen den dieses Projekt seit Wochen
#: anschreibt — darum heisst der Schluessel im Block **nicht** ``bestanden``.
#:
#: ``None`` fuer den ganzen Block heisst: Dieses Bild ist selbst Layer 1, es hat keine
#: Basis unter sich. Ein Block mit ``geometrie_bestanden = None`` heisst etwas anderes:
#: Es gibt eine Basis, aber ueber sie ist **nichts gemessen**.
FELD_BASIS = "basis"

#: Die Schluessel des Basis-Blocks. Aufgezaehlt statt hingeschrieben, damit ein Leser
#: nicht raten muss und ein Tippfehler auffaellt.
BASIS_KNOTEN = "knoten"                    #: Wer die Basis gerechnet hat (Knoten-ID).
BASIS_BILD = "bild"                        #: Welches Bild die Basis ist (Pfad).
BASIS_BESTANDEN = "geometrie_bestanden"    #: DAS URTEIL DER BASIS — nie das eigene.
BASIS_URTEIL_VON = "urteil_von"            #: Welcher QA-Knoten es gefaellt hat.
BASIS_HERKUNFT = "herkunft"                #: WIE die Basis bestimmt wurde.
BASIS_GRUND = "grund"                      #: Klartext, auch und gerade bei ``None``.

#: Wie eine Basis bestimmt wurde. Ohne diese Angabe waere die Basis eine Behauptung ohne
#: Herkunft — und eine Behauptung ohne Herkunft ist in diesem Projekt keine Auskunft.
HERKUNFT_BILDKETTE = "ueber die Bildkette"
HERKUNFT_GEOMETRIE = "ueber dieselbe Geometrie"

#: Knoten-IDs der Standardkette.
KNOTEN_GEOMETRIE = "geometrie"
KNOTEN_MULTIPASS = "multipass"
KNOTEN_RENDER = "render"
KNOTEN_QA = "qa"

#: Die Messschalter von :func:`baue_kette` (23.09.2026): Sie gibt es, damit die
#: HomeStation eine Ursache von einer anderen trennen kann — nicht, damit jemand sie im
#: Alltag stellt. Eine Oberflaeche, die die Felder der Kette ausliest, bietet sie darum
#: nur an, wenn eine Mappe sie schon traegt.
MESSSCHALTER = ("ferne_abstand", "tiefe_invertieren")

#: Knoten-IDs des Bild-Eingangs. Sie tragen eine laufende Nummer, sobald mehr als eine
#: Runde angehängt wird (siehe :func:`haenge_nachrender_an`) — zwei Runden im selben
#: Graphen sind der Normalfall und keine Ausnahme.
KNOTEN_BILDQUELLE = "bildquelle"
KNOTEN_NACHRENDER = "nachrender"

#: Zustände eines Knotens im Lauf.
#:
#: ``abgelehnt`` ist bewusst von ``fehler`` getrennt und wird **wortgleich** aus
#: ``render.py`` und dem Torwächter übernommen: „der Auftrag verletzt eine Regel" ist
#: etwas anderes als „es wurde versucht und ging schief". Wer beides zu ``fehler``
#: verschmilzt, sucht später die Ursache im falschen Lager.
STATUS_OK = "ok"
STATUS_ABGELEHNT = "abgelehnt"
STATUS_FEHLER = "fehler"
STATUS_UEBERSPRUNGEN = "uebersprungen"
#: Der Knoten lief nicht, weil der Lauf **auf Wunsch** angehalten wurde (Entscheid 31,
#: 22.09.2026). Ein eigenes Wort und nicht ``uebersprungen``: Übersprungen heisst «ein
#: Vorgänger ist gescheitert» — ein Grund im Graphen. Abgebrochen heisst «jemand hat
#: angehalten» — ein Grund ausserhalb. Wer beides gleich schreibt, sucht nach einem
#: Abbruch den Fehler im Graphen, den es nicht gibt.
STATUS_ABGEBROCHEN = "abgebrochen"

#: Welche Parameter eines Knotens **Eingabedateien** benennen. Ihr Inhalt fliesst in den
#: Hash, ihr **Pfad** nicht (``graph.inhalts_hash``, Argument ``param_dateien``).
#:
#: Warum nur die Geometriestufe darin steht: Alles weitere Material entsteht **in** der
#: Kette. Die glb des Multipass kommt aus der Geometriestufe, und deren Hash steckt
#: bereits im Vorgänger-Hash. Die grosse Datei ein zweites Mal zu lesen kostete Zeit und
#: brächte keine einzige zusätzliche Aussage.
EINGABEDATEIEN: dict[str, tuple[str, ...]] = {
    ART_GEOMETRIE: ("ifc_path", "glb_path"),
    # DER GRUND, WARUM DER BILD-EINGANG ÜBERHAUPT FUNKTIONIEREN KANN. Ein Mensch
    # zeichnet in ein Bild und speichert es — **unter demselben Namen**. Stünde
    # ``bild_png`` nicht hier, ginge nur der Pfad in den Hash, der Hash bliebe gleich,
    # und der Zwischenspeicher lieferte das Bild von vor der Zeichnung zurück. Die
    # Zeichnung wäre verschwunden, und zwar lautlos.
    ART_BILDQUELLE: ("bild_png",),
    # DER SPLAT (Entscheid 76, 08.10.2026). Er kommt von AUSSEN in den Multipass, nicht aus
    # der Kette — sein Inhalt steckt in keinem Vorgaenger-Hash. Stuende er nicht hier,
    # waere ein neu aufgenommener Splat unter demselben Namen ein Treffer, und das Bild
    # zeigte die alte Umgebung. Ohne `kontext_ply` im Knoten zaehlt nichts davon, und der
    # Schluessel bleibt bitgleich (`graph.inhalts_hash` hasht nur gesetzte Felder).
    ART_MULTIPASS: ("kontext_ply", "umgebung_hdr", "materialien_json", "umfeld_json",),
}

#: Der **Codestand** jeder Knotenart, soweit er den Zwischenspeicher betrifft.
#:
#: **Warum es diese Tabelle gibt** (Sitzung 70, 23.09.2026, local A4): Der Schlüssel des
#: Zwischenspeichers kennt Art, Parameter, Vorgänger und Dateiinhalte — aber nicht den
#: Code, der rechnet. Nach der Führungs-Reparatur des Bearbeitungsmodells kam ein alter
#: Knoten darum weiter **ohne** Führung aus dem Speicher: Für den Schlüssel hatte sich
#: nichts geändert. *Ein Treffer, der auf altem Code beruht, ist ein falscher Treffer —
#: nur einer, den niemand sieht.*
#:
#: **Wann hochzählen:** Wenn eine Änderung am Code einer Art bei **gleichen** Parametern
#: und **gleichen** Eingängen ein **anderes** Ergebnis liefert — ein reparierter Adapter,
#: ein neuer Vorgabewert, ein anderer Aufrufweg zum Modell. **Nicht** hochzählen bei
#: Umbenennungen, Kommentaren, schnellerem Code mit gleichem Ergebnis: Jeder Schritt
#: verwirft Rechenzeit an der HomeStation.
#:
#: **Wie hochzählen:** Die Zahl der betroffenen Art um eins erhöhen, im Commit sagen,
#: warum, und die Änderung der HomeStation **ansagen** — sie rechnet aus ihrem eigenen
#: Klon, ein Nachziehen dort genügt, und ohne Ansage sieht das Neurechnen drüben wie ein
#: Fehler aus. Getroffen werden alle Einträge dieser Art und über die Vorgänger-Hashes
#: alles, was auf ihr aufbaut (richtig so: deren Eingang hat sich ja geändert). Andere
#: Arten behalten ihre Schlüssel. Der Multipass-Speicher des Abholers
#: (``abholer.multipass_schluessel``) liest dieselbe Zeile für ``multipass``.
#:
#: **Nie herunterzählen.** Eine alte Zahl träfe wieder die Einträge, die der neuere Code
#: schon verworfen hatte. ``graph.inhalts_hash`` lehnt nur Werte unter der
#: Anfangsfassung ab; einen Rückschritt auf eine frühere, höhere Zahl verhindert allein
#: diese Regel.
#:
#: **Die Anfangsfassung zählt nicht mit** (``graph.FASSUNG_ANFANG``): Bei ihr ist der
#: Schlüssel bitgleich mit dem vor Einführung dieser Tabelle. Ein bestehender
#: Zwischenspeicher bleibt gültig, bis jemand eine Art bewusst hochzählt. Eine Art, die
#: hier fehlt, gilt als Anfangsfassung — die Tabelle zählt trotzdem jede Art der Kette
#: auf, damit der Ort zum Hochzählen nicht erst gesucht werden muss.
FASSUNGEN: dict[str, int] = {
    ART_GEOMETRIE: FASSUNG_ANFANG,
    # A1403, 22.12.2026: hochgezaehlt, weil seit A1394 und A1397 ein Modell mit Z oben bei GLEICHEN
    # Parametern anders gerahmt wird (Haus statt Gelaende, richtig auch in Gruppen). Ein alter Treffer
    # im Speicher der Mappe zeigte sonst weiter das Haus zu klein oder von unten, und niemand saehe es.
    # Ansage an den Heim-PC: jede Mappe und der Speicher des Abholers rechnen den Blender-Schritt und
    # alles danach beim naechsten Mal einmal neu, auch bei Y oben.
    # A1596, 23.12.2026: noch einmal hochgezaehlt, weil die Kamera seither ueber dem Gelaende steht und
    # nicht mehr ab der Unterkante der Huellbox. Ein alter Treffer zeigte das Haus weiter von unten.
    # Ansage an den Heim-PC: jede Mappe und der Speicher des Abholers rechnen den Blender-Schritt und
    # alles danach beim naechsten Mal einmal neu.
    # A1753 und A1730, 24.12.2026: noch einmal, einmal fuer alles. Kuppeln sind ohne Fleck (A1705, A1777), und die
    # Kamera stellt sich nach dem Haus, geht naeher heran und weicht Koerpern aus (A1588, A1595, A1640, A1714). Die
    # 0.4.0 steht schon auf +2; ohne diese Zahl bliebe in ihren Mappen das alte Bild liegen.
    # Ansage an den Heim-PC: wie bei A1596, der Blender-Schritt und alles danach beim naechsten Rechnen einmal neu.
    ART_MULTIPASS: FASSUNG_ANFANG + 3,
    # A0065 (G-A0051 R4, Mangel 3), 31.10.2026: hochgezaehlt, weil seit A0051b/c und A0065 ein
    # Render- oder Nachrender-Knoten bei GLEICHEN Parametern kein Bild mehr liefert, wenn der
    # Beauty-Render nicht ankam (Engstelle in `render.rendere`, Nachrender nur fuer Skizzen). Ein
    # alter Treffer im Speicher der Mappe lieferte sonst das alte Bild aus Text und Tiefe weiter.
    # Ansage an den Heim-PC: alte Render-/Nachrender-Eintraege (und die QA dahinter) rechnen neu.
    ART_RENDER: FASSUNG_ANFANG + 1,
    # A1591, 23.12.2026: hochgezaehlt, weil die Pruefung bei GLEICHEN Eingaengen anders urteilt:
    # Der gemalte Boden vor dem Haus zaehlt nicht mehr als Haus. Ein alter Treffer zeigte sonst
    # weiter «durchgefallen» an einem richtigen Bild. Hinter der Pruefung steht kein Knoten,
    # darum rechnet nur sie neu, kein Bild und kein Blender.
    # Ansage an den Heim-PC: jede Mappe prueft ihre Bilder beim naechsten Lauf einmal neu.
    # A1592, 23.12.2026: noch einmal hochgezaehlt, weil die Pruefung seither auch Form und Lage des
    # Hauses gegen das Cycles-Bild haelt. Ein alter Treffer sagte weiter «bestanden» zu einem anderen
    # Haus. Wieder rechnet nur die Pruefung neu.
    ART_QA: FASSUNG_ANFANG + 2,
    ART_BILDQUELLE: FASSUNG_ANFANG,
    ART_NACHRENDER: FASSUNG_ANFANG + 1,
}


def fassung_von(art: str) -> int:
    """Der Codestand einer Knotenart (``FASSUNGEN``); unbekannte Arten: Anfangsfassung.

    Eine fremde Art (ein Test, eine künftige Stufe) bekommt die Anfangsfassung und damit
    denselben Schlüssel wie bisher — eine fehlende Zeile in der Tabelle darf keinen
    Zwischenspeicher verwerfen.
    """
    return FASSUNGEN.get(art, FASSUNG_ANFANG)


#: Endungen von Ausgabefeldern, die auf eine Datei zeigen. Gebraucht beim Cache-Treffer:
#: siehe ``_fehlende_ausgabedateien``.
_DATEIFELD_ENDUNGEN = ("_png", "_exr", "_glb", "_path")

#: Was jede Knotenart von ihren Vorgängern **braucht** und was sie **zusagt**
#: (``graph.Bedarf``). Zwei Dinge hängen daran, und beide sind aus einem gemessenen
#: Fehler entstanden:
#:
#: * ``pruefe_kette`` prüft einen Graphen damit, **ohne ihn auszuführen** — das
#:   Gegenstück zu KosmoOrbits ``pipelineReadiness`` für den inneren Graphen.
#: * ``fuehre_aus`` verwirft damit einen Cache-Eintrag, dessen Pflichtfeld leer ist oder
#:   dessen zugesagte Datei fehlt. Genau das fehlte, als in Sitzung 07 ein
#:   Multipass-Eintrag mit ``depth_png=None`` als Treffer gültig blieb und die Stufe nie
#:   wieder gerechnet wurde.
#:
#: Die Tabelle steht hier und nicht in ``graph.py``: Welche Felder es gibt, weiss die
#: Bildkette, nicht der Ablaufkern — dieselbe Grenze wie bei ``AUSFUEHRER``.
#:
#: **Was sich nicht ausdrücken lässt.** Die QA liest das Soll bevorzugt aus der EXR und
#: fällt auf das PNG zurück (``bildlesen.tiefen_aus_report``); gebraucht wird also
#: *eines von beiden*. Eine flache Pflichtliste kann kein Entweder-oder — dieselbe Grenze
#: wie bei ``required`` im äusseren Vertrag (siehe ``mcp_schemas``, Modul-Docstring).
#: Deklariert ist darum ``depth_png``: Es ist das Feld, ohne das der Multipass-Knoten
#: ohnehin nicht als gelungen gilt, und es ist das, was die Renderstufe konditioniert.
BEDARF: dict[str, Bedarf] = {
    ART_GEOMETRIE: Bedarf(
        liefert=("glb_path", "up_axis"),
        dateien=("glb_path",),
    ),
    ART_MULTIPASS: Bedarf(
        braucht=(("glb_path",),),
        liefert=("depth_png",),
        # Wahlweise und darum nicht in ``liefert``: Der Beauty-Pass lässt sich
        # abschalten, und die EXR fehlt, wenn der Runner nur das PNG geschrieben hat.
        # Genannt sind sie trotzdem — steht ein Pfad drin, muss die Datei auch daliegen.
        dateien=("depth_png", "depth_exr", "beauty_png", "material_id_png"),
    ),
    ART_RENDER: Bedarf(
        braucht=(("depth_png",),),
        liefert=("bild_png",),
        dateien=("bild_png",),
    ),
    ART_QA: Bedarf(
        # Slot 0 ist das Soll (Multipass), Slot 1 das Ist (Render) — die Reihenfolge ist
        # Bedeutung, und genau darum ist ``braucht`` je Slot aufgeschrieben.
        braucht=(("depth_png",), ("bild_png",)),
        # `status`, nicht `bestanden` (08.10.2026): `bestanden` darf None sein — «nicht
        # beurteilbar», die dritte Antwort (ohne Maskenweg; unter 20 % Gebaeudeanteil,
        # Owner-Entscheid 08.10.2026). Als Pflichtfeld galt es dann als LEER, und der
        # Zwischenspeicher verwarf jedes solche Urteil und rechnete es neu. `status` steht
        # in jedem Pruefergebnis.
        liefert=("status",),
    ),
    # --- Der Bild-Eingang ------------------------------------------------------------
    ART_BILDQUELLE: Bedarf(
        # Kein ``braucht``: Dieser Knoten hat keine Vorgänger. Er ist ein Quellknoten wie
        # die Geometriestufe, nur dass seine Quelle ein Bild ist.
        liefert=("bild_png",),
        dateien=("bild_png",),
    ),
    ART_NACHRENDER: Bedarf(
        # ZWEI SLOTS, UND DIE REIHENFOLGE IST BEDEUTUNG — dieselbe Bauform wie die QA.
        # Slot 0 trägt die Geometrie (Tiefenkarte aus dem Multipass), Slot 1 das Bild,
        # auf dem weitergerechnet wird. Verschmölzen sie, wäre nicht mehr entscheidbar,
        # welches der beiden Bilder das Ausgangsbild ist und welches die Konditionierung.
        #
        # Slot 1 nimmt ``bild_png`` und damit **jeden** Knoten, der eines zusagt: einen
        # ``render``, einen ``bildquelle``, oder einen weiteren ``nachrender``. Der Weg
        # Bild → Rechnung → Bild ist damit beliebig oft hintereinander möglich.
        braucht=(("depth_png",), ("bild_png",)),
        liefert=("bild_png",),
        dateien=("bild_png",),
    ),
}

#: Was in einem Verzeichnisnamen stehen darf. Die Knotenart ist freier Text und darf den
#: Arbeitsordner nicht verlassen — dieselbe Überlegung wie beim Cache-Schlüssel in
#: ``graph.ArtefaktCache._pfad``.
_UNSICHER = re.compile(r"[^0-9A-Za-z._-]+")


class KettenError(RuntimeError):
    """Die Kette ist nicht schlüssig beschrieben oder wird falsch benutzt.

    Bewusst getrennt von ``GraphError``: Der Graph-Kern meldet Fehler an der *Struktur*
    (doppelte ID, unbekannter Eingang, Kreis), dieses Modul meldet Fehler an der
    *Bildkette* (weder IFC noch glb, kein Prompt, keine Ausführerfunktion für eine Art).

    Ein gescheiterter **Knoten** wirft nicht — er wird zum Ergebnis mit
    ``status='fehler'``. Geworfen wird nur, wo es nichts zu protokollieren gäbe, weil
    noch gar nicht gerechnet wurde. Dieselbe Linie wie ``RenderError`` in ``render.py``.
    """


# --------------------------------------------------------------------------------------
# Bau
# --------------------------------------------------------------------------------------

def _als_bbox(bbox) -> list[list[float]] | None:
    """bbox in die Form bringen, die ein ``Knoten`` tragen kann — oder ablehnen.

    ``Knoten.params`` verlangt eine verlustfreie JSON-Runde und weist Tupel darum ab.
    Eine bbox kommt aber ganz natürlich als Tupel daher. Die Umwandlung Tupel→Liste ist
    reine Schreibweise und keine Bedeutungsänderung, deshalb wird sie hier vorgenommen
    statt dem Aufrufer aufgebürdet. Alles, was **inhaltlich** keine bbox ist, fliegt.
    """
    if bbox is None:
        return None
    if isinstance(bbox, (str, bytes)) or not isinstance(bbox, Sequence) or len(bbox) != 2:
        raise KettenError(
            f"bbox erwartet [[xmin,ymin,zmin],[xmax,ymax,zmax]], war {bbox!r}."
        )
    ecken: list[list[float]] = []
    for ecke in bbox:
        if isinstance(ecke, (str, bytes)) or not isinstance(ecke, Sequence) or len(ecke) != 3:
            raise KettenError(f"bbox-Ecke erwartet drei Zahlen, war {ecke!r}.")
        werte = []
        for wert in ecke:
            if isinstance(wert, bool) or not isinstance(wert, (int, float)):
                raise KettenError(f"bbox enthält keine Zahl: {wert!r}.")
            werte.append(float(wert))
        ecken.append(werte)
    return ecken


def trenne_einstellungen(einstellungen) -> tuple[dict, list[str]]:
    """Die Einstellungen einer Mappe → ``(was baue_kette kennt, die Namen der übrigen)`` (A1641).

    Eine Mappe aus einer neueren Visbox darf mehr tragen. Gerechnet wird ohne das Unbekannte; die Mappe selbst
    bleibt, wie sie ist. **Nur für Gespeichertes:** Was ein Aufruf neu mitgibt, bleibt ein Fehler, wenn es
    niemand kennt, sonst verschwände ein Tippfehler.
    """
    bekannt = inspect.signature(baue_kette).parameters
    alle = dict(einstellungen or {})
    return ({n: w for n, w in alle.items() if n in bekannt}, [n for n in alle if n not in bekannt])


def satz_nicht_verstanden(namen, *, am_bild: bool = False) -> str:
    """Der Satz zu den Namen aus :func:`trenne_einstellungen`, leer ohne solche.

    ``am_bild`` spricht vom Lauf, der war; sonst von der Mappe, die offen ist.
    """
    if not namen:
        return ""
    liste = ", ".join(f"«{n}»" for n in namen)
    if am_bild:
        return f"Mit nicht verstandener Einstellung gerechnet: {liste}."
    return f"Diese Visbox versteht nicht: {liste}. Gerechnet wird ohne, in der Mappe bleibt es stehen."


def baue_kette(
    *,
    ifc_path: str | Path | None = None,
    glb_path: str | Path | None = None,
    up_axis=None,
    bbox=None,
    prompt: str | None = None,
    negativ_prompt: str = "",
    backbone: str = render.VORGABE_BACKBONE,
    seed: int = 0,
    schritte: int = 20,
    controlnet_staerke: float = 0.8,
    denoise: float = 0.6,
    nutze_beauty: bool = True,
    aufloesung: int = 512,
    samples: int = 16,
    beauty: bool = True,
    material_id: bool = True,
    qa: bool = True,
    qa_schwelle: float = geometrie_qa.SCHWELLE_GEOMETRIE,
    gelaende_erwartet: bool = True,
    hintergrund: float | None = None,
    schaetzer: str = tiefenschaetzer.VORGABE_TIEFENSCHAETZER,
    hintergrund_strategie: str = tiefenschaetzer.HG_WIE_SOLL,
    hintergrund_anteil: float | None = None,
    # ── DIE ELF, DIE DER ABHOLER BESTELLEN KONNTE UND DIESER WEG NICHT ───────────────
    #
    # Gemessen am 21.09.2026, nicht vermutet: `seams.glb_zu_multipass` nimmt 21 Angaben
    # an. Der Abholer bestellt 17 davon, dieser Weg bestellte **8**. Elf Dinge waren
    # ueber den Graphen nicht erreichbar — darunter der Sonnenstand, die Blickrichtung,
    # die Rahmung und die Augenhoehe, also genau das, was eine Architektin einstellen
    # will.
    #
    # Das ist derselbe Fehler, den der Abholer am 26.08.2026 an sich selbst gefunden hat
    # («drei Kameraparameter, die der Runner seit jeher kennt und die auf diesem Weg NIE
    # ankamen»), eine Ebene hoeher:
    #
    #     *Eine Faehigkeit, die der Runner hat und die ueber einen der Wege nicht
    #     bestellbar ist, gibt es fuer jeden, der diesen Weg benutzt, nicht.*
    #
    # `None` heisst hier ueberall NICHT ANGEFASST: Dann gelten die Vorgaben des Runners,
    # und jede bisher ueber diesen Weg gemessene Aufnahme bleibt reproduzierbar. Dieser
    # Zusatz ist rein additiv — er aendert kein Verhalten, er macht eines erreichbar.
    kamera=None,
    kamera_modus: str | None = None,
    kamera_huellbox=None,
    rahmung: str = "bauwerk",
    sonne=None,
    gelaende_z: float | None = None,
    hoehe: float | None = None,
    deckungsgrad: float | None = None,
    augenhoehe: float | None = None,
    bias_grad: float | None = None,
    stillstand_frist_s: float | None = None,
    multipass_timeout: float | None = None,
    # DER STANDPUNKT VON HAND — die letzten drei der gemessenen Luecke.
    #
    # Wer eine Aussenkamera an eine bestimmte Stelle setzen will — die naheliegendste
    # Bedienhandlung ueberhaupt —, konnte das ueber diesen Weg nicht.
    #
    # Ein erster Anlauf schrieb hier, sie seien wenigstens MITTELBAR erreichbar gewesen:
    # ueber `innenraum`, das sie ausrechnen laesst. Das stimmte nicht — `innenraum` war
    # bis zum 22.09.2026 hier selbst keine Angabe (siehe unten). Erreichbar war also
    # weder der Standpunkt noch das, was ihn ausrechnet.
    auge=None,
    blick_auf=None,
    brennweite: float | None = None,
    # ── DIE INNENANSICHT, DIE NUR VON HAND ZU BESTELLEN WAR (Befund 22.09.2026) ──────
    #
    # `_fuehre_multipass` wertet `innenraum` aus und laesst `raumkamera.waehle` daraus
    # Auge, Blickziel und die gemessene 24-mm-Brennweite rechnen — aber `baue_kette`
    # nahm die Angabe nie entgegen. Die Innenansicht war damit nur erreichbar, wenn
    # jemand den Multipass-Knoten von Hand zusammensetzte.
    #
    # Ueber das Produkt gab es sie gar nicht: Die Oberfläche gewinnt ihre Bedienfelder
    # aus der Signatur dieser Funktion; was hier nicht steht, kann dort niemand
    # bestellen, und wer es trotzdem schickt, bekommt eine Abweisung.
    #
    # BESTELLBAR WAR NOCH NICHT LIEFERBAR (Durchsicht 22.09.2026, nachgefahren). Raeume
    # gibt es nur in der IFC — aus einer glb laesst sich kein Raumbegriff gewinnen. Der
    # Weg ueber die Projektmappe (`arbeitsgang.rechne`) baut aber IMMER aus der
    # umgewandelten glb, und bis dahin warf er die IFC dabei weg. Die Oberflaeche bot das
    # Feld an, und jeder Lauf damit endete im Fehlerknoten «Innenansicht verlangt, aber
    # kein Standpunkt».
    #
    #     *Eine Naht, die nur der direkte Aufrufer erreicht, gibt es fuer den Weg nicht,
    #     den das Produkt wirklich geht.*
    #
    # SEITHER FUEHRT DIE MAPPE DIE RAEUME MIT: `arbeitsgang.lege_an` liest sie beim
    # Anlegen einer IFC einmal (`_raeume_lesen`, derselbe Weg wie hier), und
    # `arbeitsgang.rechne` setzt sie bei einer Innenbestellung mit `mit_raeumen` an den
    # Geometrie-Knoten. Warum dort und nicht als Angabe hier, steht an `mit_raeumen`.
    # Bewacht in tests/test_innenansicht_mappe.py (Produktweg) und
    # tests/test_innenansicht_bestellweg.py (Bibliotheksweg, glb ohne Raeume).
    #
    # Dieselbe Fehlerart wie am 21.09.2026 bei den elf Kameraangaben, eine Ebene tiefer.
    #
    # Erwartet wird, was `_fuehre_multipass` liest: ``{"raum": ..., "art": ...}``.
    # Geprueft wird der Inhalt hier NICHT — welche Raeume es gibt, weiss erst der
    # Geometrie-Knoten, und ein Urteil ueber einen Raumnamen waere an dieser Stelle
    # geraten. `None` heisst wie ueberall in dieser Gruppe NICHT ANGEFASST.
    #
    # ZWEI QUELLEN FUER DASSELBE WERDEN ABGEWIESEN, nicht stillschweigend geordnet: Wer
    # `innenraum` UND `auge` angibt, bekommt einen Satz statt einer Auswahl. Die
    # Abweisung steht am Knoten (`_fuehre_multipass`) und faellt beim Lauf, nicht hier —
    # dort koennen beide Angaben auch dann nebeneinander stehen, wenn der Knoten gar
    # nicht aus dieser Funktion stammt. Eine Vorrangregel waere genau die Sorte
    # Entscheidung, an die sich spaeter niemand erinnert — und die falsche Kamera sieht
    # man dem Bild nicht an.
    innenraum: dict | None = None,
    # ── ZWEI MESSSCHALTER (23.09.2026), VORGABE AUS ─────────────────────────────────
    #
    # Anlass: Auf der HomeStation folgte ein Endbild der Tiefe nicht (auf-137 V3), und die
    # wahrscheinlichste Ursache liegt in der Aufbereitung der Tiefenkarte, nicht in der
    # Verdrahtung. Beide Schalter machen die Vermutung MESSBAR; sie entscheiden sie nicht.
    # `None` heisst wie oben NICHT ANGEFASST: Dann steht nichts im Knoten, der Hash bleibt
    # der alte, und jeder gemessene Lauf bleibt ein Zwischenspeicher-Treffer.
    ferne_abstand: float | None = None,
    tiefe_invertieren: bool | None = None,
    # ── DIE UMGEBUNG ALS SPLAT (Owner-Entscheid 76, 08.10.2026) ──────────────────────
    #
    # `None` heisst wie oben NICHT ANGEFASST: Dann steht nichts im Knoten, der Hash ist
    # der alte, und jeder gerechnete Lauf bleibt ein Treffer.
    kontext_ply: str | Path | None = None,
    kontext_matrix=None,
    # DIE STIMMUNG (Entscheide 107/110/113, 20.10.2026): Himmelsbild, Staerke, Drehung, Gipsmodell.
    # `None` heisst wie oben NICHT ANGEFASST — der Knoten bleibt bitgleich.
    umgebung_hdr=None,
    umgebung_staerke=None,
    umgebung_drehung=None,
    umgebung_weiss=None,
    # Belichtung und Toenung je Stimmung (auf-20261020-292) — wie im Abholer.
    umgebung_belichtung=None,
    umgebung_toenung=None,
    # Licht mit Schatten je Stimmung (auf-20261020-293) — JSON, wie im Abholer.
    umgebung_licht=None,
    # DER KNOTEN «KAMERA» (20.10.2026): fester Abstand, und der Shift einer senkrecht
    # gestellten Kamera von Hand (Entscheid 109) — wie im Abholer.
    abstand_fest_m=None,
    shift_y=None,
    # DER KNOTEN «MATERIAL» (20.10.2026): die Materialwahl als JSON (abholer.materialwahl_ablegen).
    materialien_json=None,
    # DER KNOTEN «UMFELD» (24.10.2026): Plan und Dateien als JSON (abholer.umfeld_vorbereiten).
    umfeld_json=None,
) -> Graph:
    """Die Standardkette als Graph: ``geometrie → multipass → render → qa``.

    Args:
        ifc_path: IFC-Eingang. Genau eines von ``ifc_path`` und ``glb_path``.
        glb_path: glb-Eingang, wenn die Konversion schon anderswo lief.
        up_axis: Up-Achse der glb. **Pflicht bei glb-Eingang**, verboten bei IFC-Eingang
            (dort bestimmt sie der Runner). Der Phase-0-Befund in Person: KosmoDraw
            liefert Z-up, KosmoVis Y-up, und ein Default wäre eine stille Verdrehung.
        bbox: ``[[xmin,ymin,zmin],[xmax,ymax,zmax]]`` in Metern. Bei IFC-Eingang liefert
            sie die Konversion selbst; bei glb-Eingang ist sie die einzige Grundlage des
            Torwächters — ohne sie wird abgelehnt (siehe ``_fuehre_geometrie``).
        prompt: Was zu sehen sein soll. Pflicht.
        negativ_prompt, backbone, seed, schritte, controlnet_staerke, denoise:
            siehe ``render.RenderAuftrag``.
        nutze_beauty: Den Beauty-Pass als Anker verwenden (``image_edit``) statt aus dem
            Nichts zu beginnen (``txt2img``). Steht als Parameter im Knoten, damit die
            Betriebsart im Hash landet — sonst gälte ein txt2img-Ergebnis als Treffer für
            einen image_edit-Auftrag. **Seit A0051b (Owner-Entscheid 31.10.2026 «Immer vom
            Render») ist ``False`` gesperrt** (:class:`KettenError`, :func:`masstreue_satz_ohne_beauty`).
        aufloesung, samples, beauty, material_id: siehe ``seams.glb_zu_multipass``.
        qa: ``False`` lässt den QA-Knoten weg. Für Läufe, die nur ein Bild wollen.
        qa_schwelle, hintergrund: siehe ``geometrie_qa.geometrie_gate``.
        schaetzer, hintergrund_strategie, hintergrund_anteil: siehe
            ``tiefenschaetzer.qa_gegen_soll``. Der Schätzername gehört in die Parameter
            und damit in den Hash: Ein Urteil, das mit einem anderen Schätzer entstanden
            ist, ist ein anderes Urteil.
        hoehe: Die **Bildhöhe in Bildpunkten** (``--hoehe`` des Runners), nicht die
            Gebäudehöhe. ``aufloesung`` ist die Breite; ohne ``hoehe`` wird quadratisch
            gerendert. Das Seitenverhältnis geht in den Bildwinkel und damit in den
            Kameraabstand ein. (Klargestellt am 22.09.2026: Der eigene Auftrag
            ``auf-127`` hatte die Angabe als Gebäudehöhe erklärt — hier stand bis dahin
            nichts, woran das aufgefallen wäre.)
        kamera: Richtungskürzel aus ``kameras`` (``"s"``, ``"sSE"``, …); der Standpunkt
            wird im Runner aus der Hüllbox gerechnet. **Nicht zusammen mit** ``auge``,
            ``blick_auf`` oder ``innenraum`` — der Lauf wird dann abgewiesen, statt dass
            eine der beiden Quellen still wegfällt (Befund 22.09.2026).
        deckungsgrad: Wieviel der Bildbreite das Bauwerk füllen soll. **Wirkt nur mit**
            ``kamera``: Nur dort rechnet der Runner die Kamera aus ihm. Ohne ``kamera``
            wird der Lauf abgewiesen — sonst käme dieselbe Tiefenkarte heraus wie ohne
            die Angabe (Befund 22.09.2026, ``auf-20260922-137``).
        augenhoehe, bias_grad, kamera_modus: Augenhöhe in Metern; Winkel der
            Diagonalen in Grad (regelt das Verhältnis der beiden sichtbaren Fassaden);
            ``"shift"`` oder ``"gekippt"``. Alle drei sind Eingaben der Kamerarechnung
            ``kameras.kamerasatz``. **Wirken nur mit** ``kamera``, aus demselben Grund
            wie ``deckungsgrad``; ohne ``kamera`` wird der Lauf abgewiesen (Befund
            23.09.2026). Der Runner meldet im Bericht, mit welchen Werten er gerechnet
            hat.
        auge, blick_auf, brennweite: Der Standpunkt von Hand, in Metern im Weltsystem.
        innenraum: Eine Innenaufnahme bestellen: ``{"raum": <Name>, "art": "frontal"``
            ``| "ueber_eck"}``. Der Standpunkt wird beim Lauf aus den Räumen des
            Geometrie-Knotens gerechnet (``raumkamera.waehle``), samt der dort gemessenen
            24-mm-Brennweite. **Vorbedingung: Räume** — beim Einstieg über
            ``ifc_path`` liest die Kette sie selbst; beim Einstieg über ``glb_path``
            müssen sie mit :func:`mit_raeumen` an den Graphen gesetzt werden (so tut es
            die Projektmappe, siehe ``arbeitsgang.rechne``). Fehlen sie, endet der Lauf
            im Fehlerknoten «Innenansicht verlangt, aber kein Standpunkt», statt aussen
            zu rendern. ``None`` heisst **nicht angefasst** — es entsteht dann wie
            bisher eine Aussenaufnahme, und keine schon gemessene bleibt zurück.
            Zusammen mit ``auge``/``blick_auf``/``brennweite`` wird der Lauf abgewiesen:
            *zwei Quellen für denselben Standpunkt werden nicht geordnet.*
        ferne_abstand: **Messschalter, nur für Messungen, Vorgabe AUS** (``None`` oder
            ``0``). Die Geometrie der Tiefenkarte liegt dann auf ``[ferne_abstand, 1]``
            statt auf ``[0, 1]``; der Hintergrund bleibt 0, und die entfernteste Kante
            trennt sich von ihm (siehe ``bildschreiben.normalisiere_tiefe``). Erlaubt
            ist ein Wert von einem 8-Bit-Schritt bis 0,5; anderes wird beim Bau
            abgewiesen. Wirkt am Multipass-Knoten: das PNG wird aus der EXR neu
            normiert (``seams.tiefe_neu_normieren``), und die Normierung trägt den
            Abstand, damit jede Rückrechnung dieselben Meter ergibt.
        tiefe_invertieren: **Messschalter, nur für Messungen.** ``None`` (Vorgabe) heisst:
            Das Register entscheidet, ob die Tiefenkarte vor dem Bildmodell umgedreht
            wird (``backbone``-Eintrag ``tiefen_polaritaet``, gemessen). ``True``/``False``
            überschreiben das Register. Das Renderergebnis sagt in
            ``parameter['tiefe_invertiert_ueberschrieben']``, ob und womit überschrieben
            wurde (``None`` = nicht). Kein Bedienelement für den Alltag: Wer es gegen
            das Register setzt, kehrt für das Modell nah und fern um.
        kontext_ply: Ein **Splat** (3DGS-PLY) als Umgebung (Owner-Entscheid 76): sichtbar
            in Beauty und Tiefe, nicht in Hüllbox, Rahmung und Bauwerksmaske. Sein
            **Inhalt** geht in den Hash (``EINGABEDATEIEN``), sein Pfad nicht. Siehe
            ``seams.glb_zu_multipass``.
        kontext_matrix: 16 Zahlen, zeilenweise 4×4, Lage des Splats in der **glTF-Welt**
            (Meter, Y oben). Nur mit ``kontext_ply``; geprüft beim Bau.

    Returns:
        Ein ``Graph`` mit drei bzw. vier Knoten. Er wird **nicht** ausgeführt — Bau und
        Lauf sind getrennt, damit ein Graph auch nur angeschaut, serialisiert oder von
        Hand verändert werden kann.

    Raises:
        KettenError: Eingang fehlt, ist doppelt oder ist unvollständig beschrieben.

    **Warum die QA zwei Eingänge hat.** Die Aufgabenstellung nennt die Kette als gerade
    Folge, die Sache selbst ist aber verzweigt: Die QA vergleicht die Soll-Tiefe aus dem
    Multipass mit der Ist-Tiefe aus dem erzeugten Bild. Sie hängt also an **beiden**
    Stufen, nicht nur an der letzten. Genau darum ist die Kette ein Graph und keine
    Liste — und darum ist ``eingaenge`` eine Reihenfolge und keine Menge: Slot 0 ist
    Soll, Slot 1 ist Ist.
    """
    if not nutze_beauty:
        # MASSTREUE (A0051b, Owner-Entscheid 31.10.2026 «Immer vom Render»): vor allem anderen,
        # damit weder Konversion noch Blender fuer einen Lauf ohne Grundbild anlaufen.
        raise KettenError(masstreue_satz_ohne_beauty())
    if not beauty:
        # A0051c (Nebentuer zu Mangel 2): ohne Beauty-Pass liefert Blender kein Grundbild
        # (`--ohne-beauty`), und der Render-Knoten haette nur Text und Tiefe.
        raise KettenError(masstreue_satz_ohne_beauty(feld="beauty"))
    if bool(ifc_path) == bool(glb_path):
        raise KettenError(
            "Genau einer der beiden Eingänge wird gebraucht: ifc_path (dann konvertiert "
            "die Kette selbst) oder glb_path (dann ist die Konversion schon gelaufen). "
            f"Bekommen: ifc_path={ifc_path!r}, glb_path={glb_path!r}."
        )
    if not isinstance(prompt, str) or not prompt.strip():
        raise KettenError(
            f"prompt fehlt oder ist leer ({prompt!r}). Die Kubatur kommt aus der "
            f"Tiefenkarte, aber Material, Licht und Stimmung kommen aus dem Prompt — "
            f"ohne ihn ist nicht beschrieben, was entstehen soll."
        )

    # DIE MESSSCHALTER BEIM BAU PRUEFEN, nicht erst nach dem Blender-Lauf. Ein Abstand, der
    # beim Normieren abgewiesen wuerde, kostete sonst einen ganzen Render.
    try:
        abstand = bildschreiben.pruefe_ferne_abstand(ferne_abstand)
    except bildschreiben.SchreibError as fehler:
        raise KettenError(str(fehler)) from fehler
    if tiefe_invertieren is not None and not isinstance(tiefe_invertieren, bool):
        raise KettenError(
            f"tiefe_invertieren muss None (Register entscheidet), True oder False sein, "
            f"war {tiefe_invertieren!r}. Eine andere Angabe wuerde als wahr oder falsch "
            f"GEDEUTET — und welche Karte das Modell sah, waere geraten.")

    # DER KONTEXT BEIM BAU GEPRUEFT — eine Lage, die drueben abgewiesen wuerde, kostete
    # sonst einen Blender-Start.
    matrix = None
    if kontext_matrix is not None:
        if not kontext_ply:
            raise KettenError("kontext_matrix ohne kontext_ply: eine Lage fuer einen Splat, "
                              "den es nicht gibt.")
        try:
            matrix = list(kontext.pruefe_matrix(kontext_matrix))
        except kontext.KontextError as fehler:
            raise KettenError(f"kontext_matrix: {fehler}") from fehler

    geometrie_params: dict = {"bbox": _als_bbox(bbox)}
    if ifc_path:
        if up_axis is not None:
            raise KettenError(
                "up_axis zusammen mit ifc_path ist widersprüchlich: Bei IFC-Eingang "
                "bestimmt der Konversionsrunner die Achse und meldet sie im Report. Ein "
                "hier gesetzter Wert wäre entweder überflüssig oder eine Behauptung, die "
                "der Runner gleich widerlegt."
            )
        geometrie_params["ifc_path"] = str(ifc_path)
    else:
        # Wirft ContractError, wenn die Achse fehlt oder nicht deutbar ist — die Prüfung
        # gehört an den Bau, nicht in den Lauf: Ein Graph, der schon beim Aufschreiben
        # falsch ist, soll nicht erst nach der Konversion auffallen.
        try:
            geometrie_params["up_axis"] = contracts.normalize_up_axis(up_axis)
        except contracts.ContractError as fehler:
            raise KettenError(f"glb-Eingang ohne brauchbare up_axis: {fehler}") from fehler
        geometrie_params["glb_path"] = str(glb_path)

    knoten = [
        Knoten(id=KNOTEN_GEOMETRIE, art=ART_GEOMETRIE, params=geometrie_params),
        Knoten(
            id=KNOTEN_MULTIPASS,
            art=ART_MULTIPASS,
            params={
                "aufloesung": int(aufloesung),
                "samples": int(samples),
                "beauty": bool(beauty),
                "material_id": bool(material_id),
                # SIE STEHEN IM KNOTEN UND DAMIT IM HASH — das ist der Punkt. Ein Bild
                # mit Abendsonne darf nicht als Treffer fuer eine Bestellung mit
                # Mittagssonne gelten. Genau so ein Treffer waere der teuerste Ausgang:
                # Der Lauf gelingt, das Bild liegt da, und niemand sieht ihm an, dass er
                # etwas anderes bestellt hatte.
                **{name: wert for name, wert in {
                    "kamera": kamera,
                    "kamera_modus": kamera_modus,
                    "kamera_huellbox": kamera_huellbox,
                    # SEIT DEM 30.09.2026 IM KNOTEN (Owner-Entscheid, Sitzung 73 §13/§15):
                    # Eine Richtungskamera rahmt nach dem BAUWERK. Es steht im Hash, damit
                    # ein nach der Szene gerahmtes Bild aus dem Zwischenspeicher nicht als
                    # Treffer fuer die neue Rahmung gilt.
                    # Immer im Knoten (auch ohne Kamera), damit die Oberflaeche das Feld
                    # seinem Knoten zuordnet; wirken tut es nur mit Richtungskamera.
                    "rahmung": rahmung,
                    "sonne": sonne,
                    "gelaende_z": gelaende_z,
                    "hoehe": hoehe,
                    "deckungsgrad": deckungsgrad,
                    "augenhoehe": augenhoehe,
                    "bias_grad": bias_grad,
                    "stillstand_frist_s": stillstand_frist_s,
                    "multipass_timeout": multipass_timeout,
                    "auge": auge,
                    "blick_auf": blick_auf,
                    "brennweite": brennweite,
                    "innenraum": innenraum,
                    # Geprueft und auf «aus» gebracht: 0 kommt hier als None an und
                    # laesst den Hash stehen — 0 heisst «wie heute».
                    "ferne_abstand": abstand,
                    "kontext_ply": str(kontext_ply) if kontext_ply else None,
                    "kontext_matrix": matrix,
                    "umgebung_hdr": str(umgebung_hdr) if umgebung_hdr is not None else None,
                    "umgebung_staerke": umgebung_staerke,
                    "umgebung_drehung": umgebung_drehung,
                    "umgebung_weiss": umgebung_weiss,
                    "umgebung_belichtung": umgebung_belichtung,
                    "umgebung_toenung": (list(umgebung_toenung) if umgebung_toenung is not None
                                         else None),
                    "umgebung_licht": umgebung_licht,
                    "abstand_fest_m": abstand_fest_m,
                    "shift_y": shift_y,
                    "materialien_json": (str(materialien_json) if materialien_json is not None
                                         else None),
                    "umfeld_json": str(umfeld_json) if umfeld_json is not None else None,
                }.items() if wert is not None},
            },
            eingaenge=(KNOTEN_GEOMETRIE,),
        ),
        Knoten(
            id=KNOTEN_RENDER,
            art=ART_RENDER,
            params={
                "prompt": prompt,
                "negativ_prompt": negativ_prompt,
                "backbone": backbone,
                "seed": int(seed),
                "schritte": int(schritte),
                "controlnet_staerke": float(controlnet_staerke),
                "denoise": float(denoise),
                "nutze_beauty": bool(nutze_beauty),
                # A0051c (Mangel 2), «Immer vom Render»: Am Eintrag mit eigenem Start geht der
                # Beauty-Render als Start ins Modell (Vorgabe 0,5 wie das erste Bild, Entscheid
                # 138). Im Hash, damit kein alter Lauf nur aus Text und Tiefe ein Treffer bleibt.
                **({"bildeingang_staerke": knotenweg_bildeingang(backbone)}
                   if knotenweg_bildeingang(backbone) is not None else {}),
                # NUR WENN GESETZT — sonst bliebe kein alter Render ein Treffer.
                **({} if tiefe_invertieren is None
                   else {"tiefe_invertieren": tiefe_invertieren}),
            },
            eingaenge=(KNOTEN_MULTIPASS,),
        ),
    ]
    if qa:
        knoten.append(Knoten(
            id=KNOTEN_QA,
            art=ART_QA,
            params={
                "schwelle": float(qa_schwelle),
                "hintergrund": None if hintergrund is None else float(hintergrund),
                "schaetzer": schaetzer,
                "hintergrund_strategie": hintergrund_strategie,
                # OB IN DIESER SZENE UEBERHAUPT GELAENDE STEHT — eine Erklaerung des
                # Aufrufers, keine Annahme des Moduls. Ein reines Gebaeude-IFC bringt gar
                # kein Gelaende mit; die Gelaenderegel meldet dann «nicht erkannt», die
                # Maske faellt aus, und mit ihr das zweite Tor. Der Abholer hat dafuer
                # `--kein-gelaende`; bis zum 26.08.2026 hatte die Kette nichts.
                "gelaende_erwartet": bool(gelaende_erwartet),
                "hintergrund_anteil": (None if hintergrund_anteil is None
                                       else float(hintergrund_anteil)),
            },
            # Reihenfolge ist Bedeutung: Slot 0 = Soll (Multipass), Slot 1 = Ist (Render).
            eingaenge=(KNOTEN_MULTIPASS, KNOTEN_RENDER),
        ))
    return Graph(knoten)


def mit_raeumen(graph: Graph, raeume: dict | None) -> Graph:
    """Räume, die schon gelesen sind, an den Geometrie-Knoten eines glb-Einstiegs setzen.

    **Der Befund (22.09.2026, nachgefahren):** Die Projektmappe baut immer aus der
    umgewandelten glb, und beim glb-Einstieg setzte ``_fuehre_geometrie`` ``raeume``
    fest auf ``None``. Eine über die Oberfläche bestellte Innenansicht endete darum in
    jedem Lauf im Fehlerknoten. Die Räume liest ``arbeitsgang.lege_an`` jetzt beim
    Anlegen einmal aus der IFC; hier kommen sie in den Graphen.

    **Warum eine eigene Funktion und keine Angabe von** :func:`baue_kette`. Die
    Oberfläche gewinnt ihre Bedienfelder aus der Signatur von ``baue_kette``. Eine
    Angabe ``raeume`` stünde dort als Feld, das jemand von Hand ausfüllen könnte — für
    etwas, das die Mappe selbst weiss. Das ist dieselbe Doppelquelle, gegen die die
    Fläche ``ifc_path``, ``glb_path`` und ``bbox`` ausdrücklich nicht anbietet. Dasselbe
    Muster wie :func:`haenge_nachrender_an`: Der Graph wird gebaut und danach ergänzt.

    **Sie stehen in den Parametern und damit im Hash.** Ändern sich die Räume, rechnet
    die Geometrie neu, und mit ihr alles dahinter — sonst wäre die Aufnahme aus dem alten
    Grundriss ein Zwischenspeicher-Treffer für den neuen.

    Args:
        graph: Ein Graph aus :func:`baue_kette` mit glb-Einstieg.
        raeume: Die Ausgabe von ``_raeume_lesen`` (``{"status", "raeume": [...], ...}``)
            — oder ``None``: **nicht gelesen**. Dann bleibt der Graph unverändert, und
            eine Innenbestellung scheitert laut mit dem Grund aus ``raumkamera.waehle``.
            ``{"raeume": []}`` ist etwas anderes: gelesen, keine gefunden.

    Raises:
        KettenError: Der Graph hat keinen Geometrie-Knoten, steigt über ``ifc_path`` ein
            (dort liest die Kette die Räume selbst — zwei Quellen würden nicht geordnet),
            oder ``raeume`` hat nicht die Form, die ``raumkamera.waehle`` liest.
    """
    if raeume is None:
        return graph
    geometrie = graph.knoten.get(KNOTEN_GEOMETRIE)
    if geometrie is None:
        raise KettenError(f"Der Graph hat keinen Knoten {KNOTEN_GEOMETRIE!r} — wohin "
                          f"die Räume gehören, ist dann nicht bestimmt.")
    if geometrie.params.get("ifc_path"):
        raise KettenError(
            "Räume an einen IFC-Einstieg zu setzen hiesse, zwei Quellen für dieselben "
            "Räume zu haben: Beim Einstieg über ifc_path liest die Kette sie selbst. "
            "Welche gälte, entscheidet dieses Modul nicht.")
    if not isinstance(raeume, dict) or not isinstance(raeume.get("raeume"), list):
        raise KettenError(
            f"raeume hat nicht die Form der Raumliste ({{'status': …, 'raeume': [...]}}), "
            f"sondern {type(raeume).__name__}. Erwartet wird die Ausgabe des Raumlesers.")
    # EINMAL DURCH JSON, wie in der Mappe. `raumkamera.standpunkte` liefert Tupel, und ein
    # Knoten lehnt Parameter ab, die die JSON-Runde nicht verlustfrei ueberstehen. Nach
    # der Runde ergibt dieselbe Raumliste denselben Hash — gleich, ob sie frisch aus
    # `_raeume_lesen` kommt oder aus der gespeicherten Mappe.
    try:
        raeume = json.loads(json.dumps(raeume, allow_nan=False))
    except (TypeError, ValueError) as fehler:
        raise KettenError(f"Die Raumliste ist nicht als JSON darstellbar: {fehler}") \
            from fehler
    neu = Knoten(id=geometrie.id, art=geometrie.art,
                 params={**geometrie.params, "raeume": raeume},
                 eingaenge=geometrie.eingaenge)
    return Graph([neu if k.id == KNOTEN_GEOMETRIE else k for k in graph.knoten.values()])


def haenge_nachrender_an(
    graph: Graph,
    *,
    prompt: str,
    eingangsbild: str | Path | None = None,
    bildquelle_knoten: str | None = None,
    multipass_knoten: str = KNOTEN_MULTIPASS,
    negativ_prompt: str = "",
    backbone: str | None = None,
    seed: int | None = None,
    schritte: int | None = None,
    controlnet_staerke: float | None = None,
    denoise: float = 0.6,
    id_vorsatz: str | None = None,
    tiefe_invertieren: bool | None = None,
    bildeingang_staerke: float | None = None,
    skizze: bool = False,
) -> Graph:
    """Einen Bild-Eingang an einen bestehenden Graphen hängen: **Bild rein, Bild raus.**

    ``skizze`` (A0065, 31.10.2026): ``True`` nur für eine Skizze (``arbeitsgang._skizzengraph``).
    Der Nachrender rechnet sonst auf einem Bild, das nicht der Beauty-Render derselben Kamera ist
    (Bildquelle, früheres KI-Bild) — seit dem Owner-Entscheid «Immer vom Render» weist
    :func:`nachrender_ausfuehrer` ihn dann vor jedem Modellaufruf ab. Die Skizze bleibt
    ausgenommen (Owner-Punkt offen); auch sie liefert nur, wenn sie im Modell ankommt.

    ``bildeingang_staerke`` (25.10.2026): das Ausgangsbild über den eigenen Start des Eintrags
    (``backbone.Backbone.bildeingang_weg``) — für eine Skizze auf einem Modell, dessen Pipeline
    das Ausgangsbild sonst verliert (:func:`skizzen_bildeingang`). ``None`` (Vorgabe): Graph und
    Hash wie bisher.

    Das ist die zweite Hälfte des Entwurfsablaufs, und bis zum 19.09.2026 gab es sie
    nicht: Ein Bild konnte im Graphen entstehen und geprüft werden, aber nie wieder in
    eine Rechnung zurück.

    Args:
        graph: Ein bestehender Graph, üblicherweise aus :func:`baue_kette`. Er wird
            **nicht verändert** — zurück kommt ein neuer Graph mit denselben Knoten und
            den angehängten dazu. ``Knoten`` ist ``frozen``, und ein Graph, der sich unter
            dem Aufrufer ändert, hätte einen anderen Hash, als der Aufrufer glaubt.
        prompt: Was am Bild geändert werden soll. **Pflicht und bewusst ohne Vorgabe:**
            Der Prompt des ersten Renders beschreibt, was entstehen sollte; dieser hier
            beschreibt, was sich ändern soll. Denselben Text zweimal zu nehmen wäre eine
            Vorgabe, die fast immer falsch ist.
        eingangsbild: Eine Bilddatei von der Platte — **der Weg, auf dem ein Mensch
            hereinkommt.** Gesetzt, entsteht ein ``bildquelle``-Knoten davor. ``None``
            heisst: Das Ausgangsbild kommt aus dem Graphen selbst.
        bildquelle_knoten: Die ID des Knotens, dessen ``bild_png`` als Ausgangsbild
            dient. ``None`` und ohne ``eingangsbild`` heisst :data:`KNOTEN_RENDER`.
            Genau eines von beiden — ``eingangsbild`` und ``bildquelle_knoten`` zugleich
            wäre zwei Ausgangsbilder für einen Eingang.
        multipass_knoten: Woher die Tiefenkarte kommt. Sie bleibt Pflicht: Der Strich
            soll in **derselben** Geometrie landen wie das Bild, in das er gezeichnet
            wurde.
        backbone, seed, schritte, controlnet_staerke: ``None`` übernimmt den Wert des
            Renderknotens dieses Graphen, sofern es einen gibt — sonst die Vorgaben von
            :func:`baue_kette`. Ein zweiter Lauf mit stillschweigend anderen Einstellungen
            wäre ein Vergleich zwischen zwei Sachen.
        denoise: Wieviel vom Ausgangsbild überschrieben wird, 0..1. Klein heisst: Die
            Zeichnung bleibt stehen und wird nur angeglichen. Gross heisst: Das Modell
            rechnet fast neu. **Der Vorgabewert 0.6 ist GESETZT und nicht gemessen** — er
            ist derselbe wie in :class:`aiimaging.render.RenderAuftrag`, damit nicht zwei
            Orte zwei Zahlen führen.
        id_vorsatz: Vorsatz für die neuen Knoten-IDs, z.B. ``"runde2"``. ``None`` wählt
            selbst einen freien Namen. Zwei Runden im selben Graphen sind der Normalfall.
        tiefe_invertieren: Der Messschalter aus :func:`baue_kette`. ``None`` erbt ihn vom
            Renderknoten dieses Graphen, sofern der ihn traegt. **Ausdruecklich**, weil der
            Skizzenweg (``arbeitsgang._skizzengraph``) den Renderknoten vorher aus dem
            Graphen nimmt — ohne dieses Argument ging der Schalter dort still verloren
            (Durchsicht Runde 10, 23.09.2026).

    Returns:
        Ein neuer ``Graph``. Er wird **nicht** ausgeführt.

    Raises:
        KettenError: Der Graph ist keiner, ein genannter Knoten fehlt, ``prompt`` ist
            leer, oder es sind zwei Ausgangsbilder genannt.

    **Was diese Funktion nicht von sich aus anhängt: eine QA-Stufe** — und was passiert,
    wenn man sie anhängt, ist seit dem 19.09.2026 entschieden.

    Die Geometrie-QA vergleicht das Bild mit der Tiefenkarte des Modells. Zeichnet jemand
    einen Balkon hinein, der im Modell nicht steht, misst sie genau die Abweichung, die
    der Mensch **absichtlich** erzeugt hat.

    **Owner-Entscheid: Das Urteil lautet dann «nicht anwendbar».** Nicht durchgefallen
    (sonst fiele jedes bearbeitete Bild durch, und eine Warnung, die immer kommt, wird
    nicht gelesen) und nicht übersprungen (sonst trüge das Bild keine Auskunft mehr).
    ``bestanden`` ist ``None``, ``status`` bleibt ``ok``, und der Grund steht im Klartext
    daneben.

    Getragen wird das von :data:`FELD_HANDEINGRIFF`, und es **wird vererbt**: Eine
    Bildquelle setzt es, ein Nachrender reicht es weiter. *Ein Vorbehalt, der beim
    Weiterrechnen verfällt, ist keiner.*

    **Und seit dem Nachmittag desselben Tages verschwindet damit nicht mehr alles.** Das
    Bild ist dann Layer 2 (:data:`SCHICHT_AI_IMAGING`) und führt das Urteil **seiner
    Basis** mit — welches Layer-1-Bild darunter liegt, von welchem Knoten es stammt und
    wie es dort ausgegangen ist (:data:`FELD_BASIS`, gefüllt von :func:`schichtbefund`).
    Acht Varianten auf derselben geprüften Geometrie sind damit als solche erkennbar.

    Wer die Stufe anhängen will, tut es mit ``eingaenge=(multipass, nachrender)``.
    """
    if not isinstance(graph, Graph):
        raise KettenError(
            f"haenge_nachrender_an erwartet einen Graph, bekam {type(graph).__name__}."
        )
    if not isinstance(prompt, str) or not prompt.strip():
        raise KettenError(
            f"prompt fehlt oder ist leer ({prompt!r}). Ein Nachrender ohne Anweisung "
            f"wäre ein zweiter Lauf, der dasselbe noch einmal versucht."
        )
    if eingangsbild is not None and bildquelle_knoten is not None:
        raise KettenError(
            "eingangsbild und bildquelle_knoten zugleich: Das wären zwei Ausgangsbilder "
            "für einen Eingang. Genau eines von beiden."
        )
    if multipass_knoten not in graph.knoten:
        raise KettenError(
            f"Den Knoten {multipass_knoten!r} gibt es in diesem Graphen nicht. "
            f"Vorhanden: {sorted(graph.knoten)}. Ohne Tiefenkarte gibt es keine "
            f"Konditionierung — und ohne sie erfände das Modell die Kubatur."
        )

    quelle = bildquelle_knoten
    if eingangsbild is None and quelle is None:
        quelle = KNOTEN_RENDER
    if quelle is not None and quelle not in graph.knoten:
        raise KettenError(
            f"Den Knoten {quelle!r} gibt es in diesem Graphen nicht. "
            f"Vorhanden: {sorted(graph.knoten)}."
        )

    # Die Einstellungen des vorhandenen Renderknotens übernehmen, soweit nichts anderes
    # gesagt ist. Zwei Läufe mit stillschweigend verschiedenem Backbone oder Seed sähen
    # aus wie ein Vergleich und wären keiner.
    # ACHTUNG beim Weiterbauen: Der Parameter `backbone` verdeckt in dieser Funktion das
    # gleichnamige Modul. Wer hier einen Registry-Zugriff braucht, holt ihn über
    # `render.backbone` oder benennt die lokale Variable um — ein `backbone.hole(...)`
    # an dieser Stelle riefe einen String auf.
    vorlage: dict = {}
    for kid in sorted(graph.knoten):
        if graph.knoten[kid].art in (ART_RENDER, ART_NACHRENDER):
            vorlage = graph.knoten[kid].params
            break

    def _wahl(wert, name, vorgabe):
        if wert is not None:
            return wert
        return vorlage.get(name, vorgabe)

    if tiefe_invertieren is not None and not isinstance(tiefe_invertieren, bool):
        raise KettenError(
            f"tiefe_invertieren muss None (erben), True oder False sein, war "
            f"{tiefe_invertieren!r}.")
    erbe = (tiefe_invertieren if tiefe_invertieren is not None
            else vorlage.get("tiefe_invertieren"))

    vorsatz = id_vorsatz or _freier_vorsatz(graph)
    quelle_id = f"{vorsatz}-{KNOTEN_BILDQUELLE}"
    nach_id = f"{vorsatz}-{KNOTEN_NACHRENDER}"
    for kid in (quelle_id, nach_id):
        if kid in graph.knoten:
            raise KettenError(
                f"Die Knoten-ID {kid!r} ist schon vergeben. Ein anderer 'id_vorsatz' "
                f"löst das; ein stilles Überschreiben wäre ein anderer Graph, als der "
                f"Aufrufer aufgeschrieben hat."
            )

    neue: list[Knoten] = []
    if eingangsbild is not None:
        neue.append(Knoten(id=quelle_id, art=ART_BILDQUELLE,
                           params={"bild_png": str(eingangsbild)}))
        quelle = quelle_id

    neue.append(Knoten(
        id=nach_id,
        art=ART_NACHRENDER,
        params={
            "prompt": prompt,
            "negativ_prompt": negativ_prompt,
            "backbone": _wahl(backbone, "backbone", render.VORGABE_BACKBONE),
            "seed": int(_wahl(seed, "seed", 0)),
            "schritte": int(_wahl(schritte, "schritte", 20)),
            "controlnet_staerke": float(_wahl(controlnet_staerke,
                                              "controlnet_staerke", 0.8)),
            "denoise": float(denoise),
            # DER MESSSCHALTER WIRD GEERBT, wie Backbone und Startwert (23.09.2026): Ein
            # Nachrender auf einer Messung mit umgelegter Polaritaet, der sie still
            # zuruecklegte, saehe aus wie ein Vergleich und waere keiner. Nur wenn die
            # Vorlage ihn traegt — sonst bleibt der Knoten der von vorher.
            **({} if erbe is None else {"tiefe_invertieren": erbe}),
            # DIE SKIZZE UEBER DEN EIGENEN START (25.10.2026) — nur wenn bestellt; sonst bleibt
            # der Knoten (und sein Hash) der von vorher.
            **({} if bildeingang_staerke is None
               else {"bildeingang_staerke": float(bildeingang_staerke)}),
            # A0065: nur die Skizze traegt die Angabe; ohne sie weist der Nachrender ab.
            **({"skizze": True} if skizze is True else {}),
        },
        # Reihenfolge ist Bedeutung: Slot 0 = Geometrie (Tiefenkarte), Slot 1 = Bild.
        eingaenge=(multipass_knoten, quelle),
    ))
    return Graph(list(graph.knoten.values()) + neue)


def _freier_vorsatz(graph: Graph) -> str:
    """Ein Namensvorsatz, den dieser Graph noch nicht trägt: ``runde2``, ``runde3``, …

    Von Hand vergebene IDs kollidieren irgendwann, und eine Kollision meldet ``Graph``
    zwar — aber erst, wenn der Aufrufer schon alles aufgeschrieben hat. Billiger ist ein
    Name, der von vornherein frei ist.
    """
    n = 2
    while any(kid.startswith(f"runde{n}-") for kid in graph.knoten):
        n += 1
    return f"runde{n}"


# --------------------------------------------------------------------------------------
# Die Ausführer — eine Funktion je Knotenart
# --------------------------------------------------------------------------------------
#
# Vertrag jeder Ausführerfunktion:
#
#     fn(*, knoten: Knoten, eingaben: list[dict], out_dir: Path) -> dict
#
# `eingaben` sind die Ausgaben der Vorgänger **in der Reihenfolge der Eingänge**.
# `out_dir` ist ein Arbeitsverzeichnis, das allein diesem Knoten und diesem Hash gehört
# (siehe `_arbeitsverzeichnis`); es existiert bereits, wenn die Funktion gerufen wird.
#
# Zurück kommt ein dict. Trägt es ein Feld `status`, entscheidet dieses über Erfolg;
# fehlt es, gilt der Knoten als gelungen. Der Vorgabewert ist Absicht: Die Runner-Reports
# aus `seams.py` tragen teils keinen Status, und eine Attrappe im Test soll nicht drei
# Pflichtfelder ausfüllen müssen, um „hat geklappt" zu sagen.


def _raeume_lesen(ifc_path, *, _starte=None) -> dict | None:
    """Räume und ihre Kamerastandpunkte — oder eine benannte Lücke.

    **Warum das an dieser Stelle steht.** Räume gibt es nur in der IFC. Sobald daraus eine
    glb geworden ist, sind Wände und Böden Dreiecke ohne Raumbegriff — der einzige Moment,
    in dem die Frage beantwortbar ist, ist **vor** der Umwandlung.

    **Warum ein Fehlschlag hier die Kette nicht anhält.** Innenaufnahmen sind eine
    Zugabe; der Aussenweg funktioniert ohne sie. Eine Kette, die an einer unlesbaren
    Raumliste stürbe, lieferte kein einziges Bild, statt eines ohne Innenansichten. Der
    Befund verschwindet trotzdem nicht — sonst sähe eine Datei ohne Räume aus wie eine,
    die nie gefragt wurde.
    """
    # `_starte` NUR, WENN ES GESETZT IST. `arbeitsgang.lege_an` reicht seine Testnaht
    # durch (wer den Subprozess ersetzt, will keinen echten gestartet sehen); ohne sie
    # bleibt der Aufruf genau der bisherige.
    zusatz = {"_starte": _starte} if _starte is not None else {}
    try:
        bericht = seams.ifc_raeume(str(ifc_path), **zusatz)
    except Exception as fehler:      # noqa: BLE001 — siehe Docstring
        return {"status": "fehler", "raeume": [],
                "grund": f"Räume nicht lesbar: {type(fehler).__name__}: {fehler}"}
    if bericht.get("status") != "ok":
        return {"status": bericht.get("status"), "raeume": [],
                "grund": bericht.get("error") or "Der Raumleser meldete keinen Erfolg."}

    mit_standpunkten = []
    for raum in bericht.get("raeume") or []:
        try:
            punkte = raumkamera.standpunkte(raum)
        except raumkamera.RaumkameraError as fehler:
            punkte = {"raum": raum.get("name"), "standpunkte": [], "n_brauchbar": 0,
                      "befund": f"Kein Standpunkt berechenbar: {fehler}"}
        mit_standpunkten.append({"raum": raum, "kamera": punkte})
    return {"status": "ok", "raeume": mit_standpunkten,
            "n_mit_standpunkt": sum(1 for r in mit_standpunkten
                                    if r["kamera"]["n_brauchbar"] > 0),
            "grund": ""}


def _erste_bbox(*kandidaten):
    """Die erste bbox, die wirklich eine ist — ``None`` zaehlt nicht als Angabe.

    Gebraucht, weil ``dict.get(schluessel, ersatz)`` den Ersatz **nur bei fehlendem
    Schluessel** liefert. Ein gesetztes ``None`` gewinnt dort gegen den Ersatz, und genau
    daran ist am 21.09.2026 der ganze Kettenweg gescheitert.
    """
    for kandidat in kandidaten:
        if kandidat is not None:
            return kandidat
    return None


def _bbox_aus_glb(glb_path, up_axis: str):
    """Die Szenenbox aus der glb selbst — oder ``None``, wenn sie nicht lesbar ist.

    Das ``None`` ist hier die dritte Antwort und keine Ausrede: Wer die Datei nicht lesen
    kann, weiss nicht, ob der Massstab stimmt, und der Torwaechter lehnt danach mit
    seiner eigenen Begruendung ab. Was diese Funktion **nicht** tun darf, ist raten — eine
    erfundene Ausdehnung wuerde die Massstabspruefung stillschweigend bestehen lassen.
    """
    try:
        # A1197: ``szenenbox`` kennt Y und Z. Die Bauwerksbox (Kamera) verweigert Z
        # weiter; sie hing hier mit dran und machte aus jeder gueltigen Z-glb ein None.
        return glbbox.szenenbox(glb_path, up_axis=up_axis)
    except (glbbox.GlbError, OSError, KeyError):
        return None


#: Was zu tun ist, wenn eine ältere Mappe ein solches Modell trägt. Die Mappe bleibt, wie sie ist.
NEU_LADEN = ("Das Modell in dieser Mappe wurde nicht mit dieser Visbox geladen. Nächster Schritt: am Modell-Knoten "
             "«Andere Datei …» wählen und es neu laden. Bilder und Skizzen bleiben.")
#: Was hier niemand ohne Blender prüfen kann; bei den anderen Formaten mit Verweisen fehlt die Quelle.
NICHT_GEPRUEFT = ("Dieses Modell kam mit einer älteren Visbox oder auf einem anderen Gerät in die Mappe. Ob es dabei "
                  "Bilder oder Teile von ausserhalb seines Ordners mitnahm, lässt sich nicht prüfen. Gerechnet wird "
                  "trotzdem. Wer sicher gehen will, wählt am Modell-Knoten «Andere Datei …» und lädt es neu.")
#: Die Formate, die Blender liest und die auf andere Dateien verweisen; die ersten zwei prüft ``einlass``.
_MIT_VERWEISEN = (".obj", ".dae", ".fbx", ".x3d", ".usd", ".usda", ".usdc", ".usdz")


#: Derselbe Satz wie beim Laden; dort sagt ihn der Runner, der dieses Modul nicht kennt.
OHNE_FARBEN = ("Die Farben kommen nicht mit. Die Materialdatei (.mtl) liegt ausserhalb des "
               "Ordners der Datei oder nennt zu viele Bilder. OBJ und MTL in denselben Ordner legen oder als .glb ausgeben.")


def _satz_zu_fremdem(datei: str) -> str | None:
    """Dieselbe Prüfung wie beim Laden. ``None``: nichts Fremdes.

    Ohne Gedächtnis: Das Urteil hängt auch an der Materialdatei und den Bildern daneben.

    Raises:
        ValueError: Es sind zu viele Bilder, um sie zu prüfen.
    """
    satz = einlass.satz_fremde_verweise(datei)
    if satz:
        return satz
    if datei.lower().endswith(".obj") and einlass.obj_material_draussen(datei):
        return OHNE_FARBEN
    with tempfile.TemporaryDirectory() as buehne:
        bereit = einlass.bereite_vor(datei, buehne)
    if bereit["ohne_material"]:
        raise ValueError("zu viele Bilder")
    return einlass.satz_bilder(bereit["weg"], 0)[0].removeprefix("ACHTUNG: ") if bereit["weg"] else None


@lru_cache(maxsize=64)
def _abdruck_einmal(datei: str, *_stand) -> dict:
    return projekt.fingerabdruck(datei)


def _abdruck(datei: Path) -> dict:
    stand = datei.stat()
    return _abdruck_einmal(str(datei), stand.st_mtime_ns, stand.st_ctime_ns, stand.st_size, stand.st_ino)


def _vermerk(glb: Path, abdruck: dict) -> Path | None:
    """Wo auf diesem Gerät steht, dass genau diese ``glb`` geprüft entstand, aus der Quelle mit ``abdruck``.

    Nicht in der Mappe: Eine fremde brächte den Vermerk sonst einfach mit. Der Name ist die Summe über
    die **ganze** glb und den Abdruck der Quelle beim Laden, wie ihn die Mappe nennt. Wie die Quelle
    heute aussieht, zählt nicht: Gerechnet wird mit der glb, und die ist geprüft.
    """
    if not abdruck.get("summe"):
        return None
    stand = glb.stat()
    ganz = projekt._ganzer_abdruck(str(glb), stand.st_size, stand.st_mtime_ns, stand.st_ctime_ns, stand.st_ino)
    summe = hashlib.sha256(json.dumps([abdruck.get("groesse_byte"), abdruck["summe"], ganz]).encode("ascii"))
    return render.anwendungsdaten_wurzel().parent / "geprueft-geladen" / summe.hexdigest()


def merke_geprueft(quelle, glb) -> None:
    """Nach dem Laden (A1524): Die Prüfung stand davor. Geht das Merken nicht, sagt es die Mappe."""
    try:
        quelle = Path(quelle)
        ort = _vermerk(Path(glb), _abdruck(quelle)) if quelle.suffix.lower() in _MIT_VERWEISEN else None
        if ort:
            ort.parent.mkdir(parents=True, exist_ok=True)
            ort.touch()
    except OSError:
        pass


def _entstanden(eintrag: dict, glb: Path) -> int:
    """Wann die glb entstand; beim Kopieren einer Mappe bleibt die Zeit im Eintrag die frühere."""
    vermerkt = (eintrag.get("glb_abdruck") or {}).get("geaendert_ns")
    return min(glb.stat().st_mtime_ns, vermerkt if isinstance(vermerkt, int) else glb.stat().st_mtime_ns)


def _ungepruefte_quelle(glb: Path) -> tuple[Path | None, bool]:
    """``(Quelle, offen)`` zur umgewandelten ``glb`` einer Mappe, die niemand beim Laden geprüft hat.

    In der glb steckt schon, was Blender damals holte; ansehen kann man es ihr nicht mehr. ``offen``:
    Auch an der Quelle lässt es sich hier nicht feststellen, etwa weil sie fehlt, sich nicht lesen
    lässt oder seit dem Laden eine andere ist, sie selbst, ihre Materialdatei oder ein Teil. Eine andere
    sagt nichts über die glb.
    """
    try:
        mappe = json.loads((glb.parent / projekt.PROJEKTDATEI).read_text(encoding="utf-8"))
        eintrag = mappe["import"]
        if Path(str(eintrag["glb"])).name != glb.name:
            return None, False
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None, False                                   # keine Mappe: dann gilt nur die glb selbst
    # OHNE LESBARE ANGABE ZUR QUELLE weiss niemand, ob sie auf anderes verwies: nie als geprüft (A1553).
    block = mappe.get("modell")
    modell = block.get("pfad") if isinstance(block, dict) else None
    if not modell or not projekt.pfad_brauchbar(modell):
        return None, True
    endung = Path(modell).suffix.lower()
    if endung not in _MIT_VERWEISEN:
        return None, False
    damals = block.get("abdruck")
    try:
        vermerk = _vermerk(glb, damals)
        if vermerk and vermerk.is_file():
            return None, False
        quelle = Path(projekt.loese_pfad(modell, glb.parent))
        if endung in (".obj", ".dae") and vermerk and _abdruck(quelle)["summe"] == damals["summe"]:
            # Neuer als die glb: Sie entstand noch aus dem früheren Stand, und den sieht niemand mehr.
            daneben, bilder = einlass.nebendateien(quelle), None
            if daneben is not None:
                bilder = einlass.bilddateien(quelle, daneben)     # auch ein ausgetauschtes Bild zählt (A1553)
            if bilder is not None and all(d.stat().st_mtime_ns <= _entstanden(eintrag, glb) for d in daneben + bilder
                                           if d.name != quelle.name):
                return quelle, False
    except (OSError, ValueError, TypeError, AttributeError, expat.ExpatError):
        pass
    return None, True


def satz_nicht_geprueft(glb) -> str | None:
    """:data:`NICHT_GEPRUEFT`, wenn das für das Modell dieser Mappe gilt, sonst ``None`` (A1519)."""
    return NICHT_GEPRUEFT if glb and _ungepruefte_quelle(Path(str(glb)))[1] else None


def _fremdes_im_modell(knoten: Knoten) -> tuple[str | None, str | None]:
    """``(Satz, Hinweis)``: Auch ein Modell, das vor A1492 in die Mappe kam, liest nur sich (A1519)."""
    glb = knoten.params.get("glb_path") if knoten.art == ART_GEOMETRIE else None
    if not glb:
        return None, None
    quelle, offen = _ungepruefte_quelle(Path(str(glb)))
    for datei in (Path(str(glb)), quelle):
        try:
            satz = _satz_zu_fremdem(str(datei)) if datei and datei.is_file() else None
        except (OSError, ValueError, expat.ExpatError):
            offen = offen or datei == quelle                 # die glb meldet, wer sie öffnen muss
            continue
        if satz:
            return f"{satz} {NEU_LADEN}", None
    return None, NICHT_GEPRUEFT if offen else None


def _fuehre_geometrie(*, knoten: Knoten, eingaben: list[dict], out_dir: Path) -> dict:
    """IFC → glb (Subprozess im ``.venv-ifc``) oder glb durchreichen — dann Torwächter.

    Der Torwächter läuft in **beiden** Fällen und nicht als eigener Knoten. Begründung:
    Er ist reine Rechnung auf der bbox, kostet nichts und beantwortet dieselbe Frage wie
    die Stufe selbst — „ist diese Geometrie brauchbar?". Ein eigener Knoten brächte einen
    zweiten Cache-Eintrag für null Rechenzeit.

    Lehnt der Torwächter ab, ist der Knoten ``abgelehnt`` und alles dahinter wird
    übersprungen. Das ist der Zweck der Stufe: Ein um Faktor 1000 fehlskaliertes Modell
    soll auffallen, **bevor** Blender und GPU laufen.
    """
    p = knoten.params
    if p.get("ifc_path"):
        bericht = seams.ifc_zu_glb(p["ifc_path"], str(out_dir / "modell.glb"))
        if bericht.get("status") != "ok":
            return {
                "status": STATUS_FEHLER,
                "error": f"IFC→glb meldete {bericht.get('status')!r}: {bericht.get('error')}",
                "bericht": bericht,
            }
        raeume = _raeume_lesen(p["ifc_path"])
        ausgaben = {
            "glb_path": bericht.get("glb_path"),
            # Räume gibt es NUR auf dem IFC-Weg. Aus einer glb lassen sie sich nicht
            # gewinnen: Dort sind Wände und Böden Dreiecke, kein Raumbegriff. Wer über
            # `glb_path` einsteigt, bekommt darum `raeume: None` — nicht gemessen, nicht
            # „keine Räume".
            "raeume": raeume,
            "up_axis": bericht.get("up_axis", "Y"),
            # `bericht.get("bbox", p.get("bbox"))` STAND HIER, UND DAS IST DIE FALLE:
            # Traegt der Report den Schluessel `bbox` mit dem Wert None, gibt `.get` die
            # None zurueck und nicht den Ersatz. Der zweite Parameter greift nur bei
            # FEHLENDEM Schluessel, nie bei einem gesetzten None — derselbe Griff, der am
            # 21.09.2026 schon `homeworker._darf_starten` zu Fall gebracht hat.
            "bbox": _erste_bbox(bericht.get("bbox"), p.get("bbox")),
            "n_elements": bericht.get("n_elements"),
            "n_triangles": bericht.get("n_triangles"),
        }
    else:
        ausgaben = {
            "glb_path": p["glb_path"],
            # AUS DER GLB SELBST GIBT ES KEINE RAEUME — nur, was `mit_raeumen` aus der
            # Mappe an den Knoten gesetzt hat. Fehlt der Eintrag, bleibt es `None`: nicht
            # gelesen, wie bisher (Befund 22.09.2026, siehe `mit_raeumen`).
            "raeume": p.get("raeume"),
            "up_axis": p["up_axis"],
            # HIER STAND NUR `p.get("bbox")`, UND DAS HAT DEN GANZEN WEG GESPERRT.
            #
            # Am 21.09.2026 von der HomeStation auf ZWEI unabhaengigen Wegen gemeldet
            # (`auf-20260921-127` am Graphenweg, `auf-20260921-136` am Produktweg): Der
            # Lauf bricht am ERSTEN Knoten mit «Konversion meldet status='ok', traegt
            # aber keine brauchbare bbox (None)». Der Torwaechter hatte recht — er bekam
            # wirklich keine. Nur lag das nicht am Modell, sondern daran, dass beim
            # glb-Eingang niemand die Ausdehnung mitgibt: Der Produktweg wandelt die IFC
            # beim Import und uebergibt der Kette danach nur noch den glb-Pfad.
            #
            # **Eine Angabe, die das Programm aus der Datei selbst ausrechnen kann, darf
            # es nicht vom Aufrufer verlangen.** Die Ausdehnung einer glb steht in der
            # glb; sie zu fordern hiess, denjenigen scheitern zu lassen, der die Datei
            # vorlegt, aber ihre Masse nicht kennt.
            #
            # Gemessen wird hier die SZENENbox und nicht die Bauwerksbox, weil der
            # Torwaechter den Massstab der Konversion prueft — und dafuer zaehlt, was in
            # der Datei steht, nicht was davon Bauwerk ist. Der Weg ueber die
            # Bauwerksbox ist der fuer die Kamera; die beiden duerfen nicht verwechselt
            # werden.
            #
            # Eine ausdrueckliche `bbox` des Aufrufers gewinnt weiterhin: Wer sie kennt,
            # hat sie meist aus einer Quelle, die mehr weiss als die Datei.
            "bbox": _erste_bbox(p.get("bbox"), _bbox_aus_glb(p["glb_path"], p["up_axis"])),
            "n_elements": None,
            "n_triangles": None,
        }

    urteil = torwaechter.torwaechter({"status": "ok", "bbox": ausgaben["bbox"]})
    ausgaben["torwaechter"] = urteil
    ausgaben["empfiehlt_neuzentrierung"] = bool(urteil.get("empfiehlt_neuzentrierung"))
    if urteil["entscheidung"] != torwaechter.ENTSCHEIDUNG_ANNEHMEN:
        ausgaben["status"] = STATUS_ABGELEHNT
        ausgaben["error"] = f"Torwächter: {urteil['begruendung']}"
        return ausgaben
    ausgaben["status"] = STATUS_OK
    ausgaben["error"] = None
    return ausgaben


def standpunkt_widerspruch(p: dict) -> str | None:
    """Ist der Standpunkt in diesen Angaben **zweimal oder ohne Weg** bestellt? Der Satz,
    oder ``None``.

    ``p`` sind die Angaben, wie sie am Multipass-Knoten stehen (oder wie
    :func:`baue_kette` sie nimmt); ``None`` heisst wie dort **nicht angefasst** und zählt
    nicht als Angabe.

    **Öffentlich seit dem 01.10.2026** (Plan v0.1.7, Strom D): Der Assistent
    (:mod:`aiimaging.assistent`) prüft einen Vorschlag gegen **dieselben** Regeln, bevor er
    ihn zeigt — sonst schlüge er einen Standpunkt vor, den der Lauf danach abweist. Die
    Regeln standen bis dahin nur im Rumpf von ``_fuehre_multipass``; dort werden sie
    weiter gefragt (über diese Funktion), damit es sie **einmal** gibt.

        *Eine Regel an zwei Stellen ist eine Regel, die an einer davon veraltet.*
    """
    # Innenansicht: NUR auf ausdrückliche Bestellung. Ein Auftrag, der nicht danach
    # gefragt hat, soll keine Innenaufnahme bekommen — und ein Auftrag, der danach
    # gefragt hat und sie nicht bekommen kann, soll scheitern statt aussen zu rendern.
    # VON HAND GESETZT — oder aus dem Innenraum gerechnet. **Beides zugleich gibt es
    # nicht**, und die Pruefung steht HIER und nicht in `baue_kette`.
    #
    # Der erste Anlauf legte sie dorthin — und sie waere damals toter Code gewesen:
    # `innenraum` war gar kein Parameter von `baue_kette`, es wurde von aussen an den
    # Knoten gesetzt. Der Fall konnte dort nie eintreten, und die Abfrage haette nie
    # ausgeloest.
    #
    #     *Ein Waechter an einer Stelle, an der der Fall nicht vorkommt, ist kein
    #     Waechter. Er ist eine Beruhigung.*
    #
    # SEIT DEM 22.09.2026 nimmt `baue_kette` die Angabe entgegen — genau das war der
    # Befund dieses Tages. Die Pruefung bleibt trotzdem HIER, und zwar aus dem zweiten
    # Grund, der immer galt: Ein Multipass-Knoten muss nicht aus `baue_kette` stammen.
    # Wer ihn von Hand baut, serialisiert, einliest oder verschickt, kommt an einer
    # Pruefung im Bau vorbei — an dieser hier kommt niemand vorbei.
    #
    # An dieser Stelle koennen beide Angaben wirklich nebeneinander am Knoten stehen, und
    # genau hier wird abgewiesen statt geordnet: Eine Vorrangregel waere eine Entscheidung,
    # an die sich spaeter niemand erinnert — und die falsche Kamera sieht man dem Bild
    # nicht an.
    von_hand = [n for n in ("auge", "blick_auf", "brennweite") if p.get(n) is not None]
    if von_hand and p.get("innenraum"):
        return (f"Standpunkt zweimal bestellt: `innenraum` rechnet ihn aus, und "
                f"{', '.join(von_hand)} gibt ihn vor. Welcher gilt, entscheidet "
                f"dieses Modul nicht.")

    # DIESELBE REGEL FUER DAS RICHTUNGSKUERZEL (Befund 22.09.2026, Anlass
    # auf-20260922-137). `kamera` laesst den Standpunkt aus der Huellbox rechnen, `auge`
    # und `blick_auf` geben ihn vor, `innenraum` rechnet ihn aus den Raeumen. Stand
    # `kamera` neben einem davon, fiel es unterwegs still weg: `seams` reicht dann nur
    # `--auge` weiter, und auch der Runner selbst liesse das Auge vorgehen. Das ist genau
    # die Vorrangregel, die oben fuer `innenraum` + `auge` abgelehnt ist — und die
    # falsche Kamera sieht man dem Bild nicht an.
    vorgegeben = [n for n in ("auge", "blick_auf") if p.get(n) is not None]
    if p.get("innenraum"):
        vorgegeben.append("innenraum")
    if p.get("kamera") is not None and vorgegeben:
        return (f"Standpunkt zweimal bestellt: `kamera` {p['kamera']!r} rechnet "
                f"ihn aus der Huellbox, und {', '.join(vorgegeben)} gibt ihn "
                f"vor. Welcher gilt, entscheidet dieses Modul nicht.")

    # RAHMUNG OHNE DEN WEG, AUF DEM SIE WIRKT (Befund 22.09.2026). Der Runner liest
    # `deckungsgrad` nur, wenn er die Kamera aus dem Richtungskuerzel rechnet. Ohne
    # `kamera` — Standpunkt vorgegeben, aus dem Innenraum, oder gar keiner — ist die
    # Angabe wirkungslos: Zwei Bestellungen mit verschiedenem Deckungsgrad ergaben
    # dieselbe Tiefenkarte. Eine Bestellung, die angenommen und nicht ausgefuehrt wird,
    # ist schlimmer als eine abgelehnte.
    if p.get("deckungsgrad") is not None and p.get("kamera") is None:
        return (f"Rahmung bestellt, aber kein Kameraweg, auf dem sie wirkt: "
                f"`deckungsgrad` {p['deckungsgrad']!r} wirkt nur zusammen mit "
                f"`kamera` (Richtungskuerzel, Standpunkt aus der Huellbox "
                f"gerechnet). Ohne `kamera` wuerde er still uebergangen.")

    # DIESELBE LUECKE BEI DREI WEITEREN ANGABEN (Befund 23.09.2026, im Runner
    # nachgelesen): `augenhoehe`, `bias_grad` und `kamera_modus` gehen nur in
    # `kameras.kamerasatz`, und das rechnet der Runner nur auf dem Weg `abgeleitet` —
    # also nur mit `kamera`. Angenommen wurden sie hier trotzdem auf jedem Weg, und eine
    # Augenhoehe von 1,30 m ergab bei vorgegebenem Standpunkt dieselbe Kamera wie ohne
    # sie (am Runner mit Attrappe nachgefahren, tests/test_runde7_kamera.py). Die Regel
    # ist die des Deckungsgrads: abweisen statt still uebergehen.
    ohne_weg = [n for n in ("augenhoehe", "bias_grad", "kamera_modus")
                if p.get(n) is not None]
    if ohne_weg and p.get("kamera") is None:
        return ("Kameraangaben bestellt, aber kein Kameraweg, auf dem sie "
                "wirken: "
                + ", ".join(f"`{n}` {p[n]!r}" for n in ohne_weg)
                + " wirken nur zusammen mit `kamera` (Richtungskuerzel, "
                  "Standpunkt aus der Huellbox gerechnet). Ohne `kamera` "
                  "wuerden sie still uebergangen.")

    return None


def _fuehre_multipass(*, knoten: Knoten, eingaben: list[dict], out_dir: Path) -> dict:
    """glb → Beauty, Tiefe (EXR + PNG), Material-ID über ``blender --background``.

    Die teuerste Stufe der Kette und darum der eigentliche Grund für den
    Zwischenspeicher: Sie darf bei einer blossen Prompt-Änderung nicht wieder anlaufen.
    """
    if not eingaben:
        return {"status": STATUS_FEHLER, "error": "Multipass ohne Vorgänger — keine glb."}
    geometrie = eingaben[0]
    glb_path = geometrie.get("glb_path")
    if not glb_path:
        return {"status": STATUS_FEHLER,
                "error": f"Vorgänger lieferte kein 'glb_path': {sorted(geometrie)}"}

    p = knoten.params
    # DIE STANDPUNKTREGELN STEHEN SEIT DEM 01.10.2026 IN `standpunkt_widerspruch` — dort
    # mit ihren Begruendungen. Gefragt werden sie weiter HIER, vor dem Blender-Lauf: Ein
    # Multipass-Knoten muss nicht aus `baue_kette` stammen, und an dieser Stelle kommt
    # niemand vorbei. Der Assistent fragt dieselbe Funktion, bevor er vorschlaegt.
    widerspruch = standpunkt_widerspruch(p)
    if widerspruch is not None:
        return {"status": STATUS_FEHLER, "error": widerspruch}

    # DER MESSSCHALTER `ferne_abstand` (23.09.2026) — geprueft VOR dem Blender-Lauf. Ein
    # Knoten muss nicht aus `baue_kette` stammen (siehe oben); ein unbrauchbarer Wert soll
    # nicht erst nach einem ganzen Render auffallen, und nie still wegfallen.
    try:
        abstand = bildschreiben.pruefe_ferne_abstand(p.get("ferne_abstand"))
    except bildschreiben.SchreibError as fehler:
        return {"status": STATUS_FEHLER, "error": str(fehler)}

    auge = p.get("auge")
    blick_auf = p.get("blick_auf")
    brennweite = p.get("brennweite")
    if p.get("innenraum"):
        wunsch = p["innenraum"]
        wahl = raumkamera.waehle(geometrie.get("raeume"),
                                 raum=wunsch.get("raum"),
                                 art=wunsch.get("art", raumkamera.ART_FRONTAL))
        if not wahl["gefunden"]:
            # WAS DER RAUMLESER SELBST GEMELDET HAT, KOMMT MIT. Ist er gescheitert, steht
            # sein Grund in der Raumliste — ohne ihn sagte der Satz nur «keine Räume»,
            # und ein unlesbares Modell sähe aus wie eines ohne Räume.
            leser = (geometrie.get("raeume") or {}).get("grund")
            return {"status": STATUS_FEHLER,
                    "error": ("Innenansicht verlangt, aber kein Standpunkt: "
                              + wahl["grund"]
                              + (f" Der Raumleser meldete: {leser}" if leser else "")),
                    "innenraum": wahl}
        auge = list(wahl["standpunkt"]["auge"])
        blick_auf = list(wahl["standpunkt"]["blick_auf"])
        # **Die Brennweite gehört zum Standpunkt, nicht zur Szene.** `raumkamera` rechnet
        # das Sichtfeld mit ``BRENNWEITE_INNEN_MM`` (24 mm) und prüft es gegen die belegte
        # 16-mm-Grenze; wer nur Auge und Blickziel hinüberreicht, bekommt drüben den
        # Rückfall des Runners — **50 mm**.
        #
        # Gemessen am 09.09.2026 (`docs/INNENANSICHT_2026-09-09.md`), Raum-Nord frontal,
        # 800 × 496: Bei 50 mm trägt die ganze Tiefenkarte **einen einzigen Wert** —
        # Spanne 0,000 m, eine Stufe, 100 % des Bildes auf einer Ebene. Bei 24 mm sind es
        # 1,191 m über 73 Stufen. *Eine Tiefenkarte aus einem Wert kann keine Rangordnung
        # tragen; die Geometrie-QA misst dort nichts mehr.*
        #
        # Dieselbe Naht-Sache wie Brennweite und Geländestand am 23.08. und wie
        # `gelaende_erwartet` am 24.08.: im Modul längst gerechnet, auf dem Weg nicht
        # durchgereicht. Zum vierten Mal — und darum steht sie hier mit ihrer Messung.
        brennweite = (wahl["standpunkt"].get("sichtfeld") or {}).get("brennweite_mm")

    # WAS NICHT IM KNOTEN STEHT, WIRD NICHT UEBERGEBEN — und damit gilt drueben die
    # Vorgabe des Runners. Ein `None` durchzureichen waere etwas anderes: Es setzte den
    # Wert ausdruecklich auf nichts und ueberschriebe damit die Vorgabe.
    #
    # `multipass_timeout` heisst hier so und drueben `timeout`. Der Name ist bewusst
    # verschieden: In `baue_kette` gibt es schon andere Fristen, und ein zweites `timeout`
    # waere die Sorte Feldname, bei der man spaeter raten muss, welche Frist gemeint war.
    # `auge`, `blick_auf` und `brennweite` stehen NICHT in dieser Liste: Sie gehen weiter
    # unten als eigene Argumente mit, und zweimal uebergeben waere ein TypeError.
    weiter = {name: p[name] for name in
              ("kamera", "kamera_modus", "kamera_huellbox", "sonne", "gelaende_z",
               "hoehe", "deckungsgrad", "augenhoehe", "bias_grad", "stillstand_frist_s",
               "kontext_ply", "kontext_matrix",
               "umgebung_hdr", "umgebung_staerke", "umgebung_drehung", "umgebung_weiss",
               "umgebung_belichtung", "umgebung_toenung", "umgebung_licht",
               "abstand_fest_m", "shift_y", "materialien_json", "umfeld_json")
              if name in p}
    if "multipass_timeout" in p:
        weiter["timeout"] = p["multipass_timeout"]
    # DIE SPLAT-BRUECKE (Owner-Entscheid 79, 13.10.2026): Ein Splat geht als NETZ in den
    # Multipass, wenn die Bruecke eingerichtet ist; sonst als Kugeln, und das steht im
    # Bericht. Dieselbe Entscheidung wie im Abholer (`seams.kontext_vorbereiten`). Kein
    # eigener Knoten: Das Netz haengt allein am Inhalt des Splats und an gesetzten Zahlen,
    # und die Naht speichert es danach (sha256 + Parameter) — ein Knoten braechte nur einen
    # zweiten Speicher fuer dasselbe Netz.
    kontext_weg = None
    # EINE PUNKTWOLKE OHNE SPLAT-FELDER (Geraeteprobe R59) bricht den Knoten
    # nicht ab: weggelassen, gerechnet wie ohne Umgebung, der Satz steht im Bericht.
    fehlend = (kontext_netz.fehlende_splat_felder(weiter["kontext_ply"])
               if weiter.get("kontext_ply") and Path(str(weiter["kontext_ply"])).is_file()
               else None)
    if fehlend:
        datei = Path(str(weiter.pop("kontext_ply"))).name
        weiter.pop("kontext_matrix", None)
        kontext_weg = {"weg": "weggelassen", "netz": None, "grund": None,
                       "hinweis": kontext_netz.satz_punktwolke_weggelassen(datei, fehlend),
                       "realityscan_grund": None, "realityscan_ursache": None}
    if weiter.get("kontext_ply"):
        vorbereitet = seams.kontext_vorbereiten(weiter["kontext_ply"],
                                                matrix=weiter.get("kontext_matrix"))
        weiter["kontext_ply"] = vorbereitet["ply"]
        # `realityscan_*` seit Entscheid 81 (13.10.2026): Am Weg haengt, ob der Eintrag
        # spaeter noch ein Treffer ist (`realityscan.treffer_maengel`).
        kontext_weg = {k: vorbereitet.get(k) for k in ("weg", "netz", "grund", "hinweis",
                                                       "realityscan_grund",
                                                       "realityscan_ursache")}
    # DIE RAHMUNG NACH DEM BAUWERK (30.09.2026) — nur mit Richtungskamera, ohne eigene Box und
    # ohne Standpunkt von Hand. Beweislauf auf-20260930-188: Form 6/8 gegen 0/8.
    rahmung_vermerk = None
    # «haus» rahmt gleich und lässt den Runner danach nachmessen und näher heran stellen (A1588).
    if (p.get("rahmung") in ("bauwerk", RAHMUNG_HAUS) and "kamera" in weiter
            and "kamera_huellbox" not in weiter and auge is None):
        urteil = glbbox.rahmungsbox(glb_path, up_axis=geometrie.get("up_axis") or "Y")
        if urteil["box"] is not None:
            weiter["kamera_huellbox"] = urteil["box"]
        elif urteil.get("szene_ist_bauwerk"):
            # Wie im Abholer: Sonst zeigt die Vorschau eine andere Kamera als das Bild (A1604).
            weiter["kamera_ausschnitt"] = True
        rahmung_vermerk = {"nach": urteil["nach"], "grund": urteil["grund"]}
        if p["rahmung"] == RAHMUNG_HAUS:
            weiter["haus_gross"] = True

    bericht = seams.glb_zu_multipass(
        glb_path, out_dir,
        up_axis=geometrie.get("up_axis"),
        aufloesung=p["aufloesung"], samples=p["samples"],
        beauty=p["beauty"], material_id=p["material_id"],
        auge=auge, blick_auf=blick_auf, brennweite=brennweite,
        **weiter,
    )
    bericht.setdefault("status", STATUS_OK)
    if rahmung_vermerk is not None:
        bericht["rahmung"] = rahmung_vermerk
    if kontext_weg is not None:
        bericht["kontext_weg"] = kontext_weg

    # DAS PNG MIT ABSTAND NEU AUS DER EXR. `glb_zu_multipass` hat es schon ohne Abstand
    # geschrieben; hier wird es ersetzt, samt Normierung. Warum nicht als Angabe an
    # `glb_zu_multipass`, steht an `seams.tiefe_neu_normieren`. Scheitert es, ist
    # `depth_png` danach None und die Pruefung darunter meldet den Grund an DIESEM
    # Knoten — ein PNG ohne den bestellten Abstand wird nicht still weitergereicht.
    if abstand is not None:
        seams.tiefe_neu_normieren(bericht, out_dir, ferne_abstand=abstand,
                                  timeout=p.get("multipass_timeout"))

    # Die Naht ist bewusst nachsichtig: Scheitert die Normalisierung, bleibt der
    # Blender-Lauf gültig, weil die EXR mit den echten Metern das massgebliche Artefakt
    # ist (siehe `seams._tiefe_nachbearbeiten`). **Für diesen Knoten gilt das nicht.**
    #
    # Der Unterschied ist nicht Geschmack, sondern der Zwischenspeicher. Ein Knoten mit
    # `status="ok"` wird gespeichert; Gescheitertes nicht. Ohne diese Prüfung liefe
    # folgendes — und es ist gemessen, nicht befürchtet:
    #
    #   1. Der Multipass läuft, das PNG scheitert, der Knoten gilt als `ok`.
    #   2. Der Eintrag landet im Cache. `_fehlende_ausgabedateien` fängt ihn nicht ab:
    #      Es prüft nur Felder mit einem nicht-leeren Text als Wert, und `depth_png`
    #      ist `None`.
    #   3. Wird die Ursache behoben, ändert sich am Cache-Schlüssel nichts — er hängt an
    #      Parametern und Vorgänger-Hashes, nicht an der Umgebung. Der Treffer bleibt,
    #      der Ausführer wird nie wieder gerufen, und die Kette scheitert für immer eine
    #      Stufe später mit einer Meldung, die auf den falschen Knoten zeigt.
    #
    # Drei Läufe, ein einziger Blender-Start, und der dritte hätte gelingen müssen. Ein
    # vergifteter Cache-Eintrag ist teurer als ein neu gerechneter Render.
    #
    # Der Knoten braucht das PNG: Sein Nachfolger konditioniert das Bildmodell damit.
    # Was der Nachfolger braucht, darf hier nicht als gelungen gelten.
    #
    # **Warum die Regel stehenbleibt, obwohl der Kern den Fall inzwischen selbst fängt.**
    # Schritt 2 stimmt so nicht mehr: ``BEDARF`` nennt ``depth_png`` als Pflichtfeld, und
    # ein Eintrag mit leerem Pflichtfeld ist kein Treffer (``_cache_maengel``). Der Cache
    # bliebe also auch ohne diese Zeilen brauchbar — er würde nur bei jedem Lauf neu
    # rechnen, statt den Fehlschlag gar nicht erst zu speichern. Was die Regel zusätzlich
    # leistet, ist die **Meldung am richtigen Knoten**: Ohne sie meldet erst die
    # Renderstufe ein fehlendes Feld, und die Ursache liegt eine Stufe davor. Sitzung 07
    # hat genau daran gelernt, dass ein Bericht lauter sein muss als eine
    # Bibliotheksfunktion — `auf-01` bis `auf-05` haben die Blender-5.2-Sperre nur
    # deshalb gefunden, weil der Multipass `fehler` zurückmeldete und nicht `ok` mit
    # einem fehlenden Dateinamen in einer Liste.
    if not bericht.get("depth_png"):
        grund = bericht.get("depth_png_fehler") or bericht.get("error") or "kein Grund genannt"
        return {**bericht, "status": STATUS_FEHLER,
                "error": (f"Multipass lieferte keine normalisierte Tiefenkarte: {grund} "
                          f"(Die EXR kann trotzdem in Ordnung sein — sie steht in "
                          f"`depth_exr`. Ohne das PNG gibt es aber keine Konditionierung "
                          f"für die Renderstufe.)")}
    return bericht


def masstreue_satz_ohne_beauty(feld: str = "nutze_beauty") -> str:
    """Der Satz, mit dem ``nutze_beauty=False`` (A0051b) oder ``beauty=False`` (A0051c) abgewiesen wird."""
    from aiimaging import kosmo_szene as _ks  # noqa: PLC0415 — oertlich, kein Ring beim Laden
    return (f"{_ks.SATZ_MASSTREUE}: {feld}=False rechnet ohne Beauty-Render als Start, nur aus "
            f"Text und Tiefe. Jedes KI-Bild startet vom Beauty-Render derselben Kamera "
            f"(Owner-Entscheid 31.10.2026); Geometrie-Pässe allein reichen nicht.")


def masstreue_satz_ohne_beauty_bild() -> str:
    """Der Satz, wenn der Multipass kein Beauty-Bild geliefert hat (A0051c)."""
    from aiimaging import kosmo_szene as _ks  # noqa: PLC0415
    return (f"{_ks.SATZ_MASSTREUE}: Der Multipass lieferte kein Beauty-Bild ('beauty_png') — ohne "
            f"Grundbild als Start entstuende ein Bild nur aus Text und Tiefe. Jedes KI-Bild startet "
            f"vom Beauty-Render derselben Kamera (Owner-Entscheid 31.10.2026).")


def knotenweg_bildeingang(backbone_name) -> float | None:
    """Die Stärke, mit der der Beauty-Render im Knotenweg als Start ins Modell geht — oder ``None``.

    **A0051c (Mangel 2 der Gegenlese R3), «Immer vom Render»:** Bis hierher gab der Render-Knoten
    das Beauty-Bild nur als ``beauty_png`` mit (Modus ``image_edit``). Am Vorgabemodell
    z-image-turbo kommt es so nachweislich nicht an (``bildeingang_traegt=False``, auf-20260919-123),
    der Lauf rechnete nur aus Text und Tiefe. An jedem Eintrag mit eigenem Start
    (``Backbone.bildeingang_weg``) geht es seither über diesen Weg ins Modell, mit der Vorgabe des
    ersten Bilds (:data:`aiimaging.kosmo_szene.BILDEINGANG_VORGABE`, 0,5, Entscheid 138, gemessen
    337). Ein Eintrag ohne diesen Weg (oder mit offener Lizenz/Forschungslizenz) bekommt ``None``
    — dort weist der Render-Knoten ab (:func:`render_ausfuehrer`).
    """
    from aiimaging import kosmo_szene as _ks  # noqa: PLC0415
    if _ks._modell_ohne_bildeingang(backbone_name) is not None:
        return None
    if not backbone.bildeingang_weg_fuer(str(backbone_name)):
        return None
    return _ks.BILDEINGANG_VORGABE


def render_ausfuehrer(*, modell=None, _lader=None,
                      schrittzaehler=None) -> Callable[..., dict]:
    """Baut die Render-Stufe — mit optional injiziertem Bildmodell.

    Warum eine Fabrik und nicht einfach eine Funktion: Ein Modell ist ein Objekt und kann
    nicht in ``Knoten.params`` stehen, denn die müssen JSON-fähig sein (sie gehen in den
    Hash). Die Naht ``modell=`` aus ``render.rendere`` muss also von aussen an den
    Ausführer gebunden werden, bevor der Lauf beginnt. Wer nichts injiziert, bekommt die
    Vorgabe: ``render.rendere`` lädt selbst — und braucht dann Gewichte und GPU.

    ``render.rendere`` beantwortet auch das Scheitern mit einem Ergebnis
    (``status='abgelehnt'``/``'fehler'``) statt mit einer Ausnahme. Das passt hier
    unverändert durch, weil dieses Modul dieselben Statuswörter benutzt.

    ``schrittzaehler`` wird durchgereicht. Es ist **der einzige belegte Fortschritt, den
    dieses Projekt hat**: Er zählt Diffusionsschritte, die wirklich gerechnet wurden —
    nicht das Weiterleben eines Prozesses. Bis zum 21.09.2026 war die Naht in
    ``render.rendere`` vorhanden und **von der Kette aus nicht erreichbar**; damit gab es
    sie für jeden, der über den Graphen rechnet, nicht.

        *Eine Naht, die nur der direkte Aufrufer erreicht, gibt es für den Weg nicht, den
        das Produkt wirklich geht.*
    """
    def fuehre_render(*, knoten: Knoten, eingaben: list[dict], out_dir: Path) -> dict:
        if not eingaben:
            return {"status": STATUS_FEHLER,
                    "error": "Render ohne Vorgänger — keine Tiefenkarte."}
        multipass = eingaben[0]
        depth_png = multipass.get("depth_png")
        if not depth_png:
            return {"status": STATUS_FEHLER,
                    "error": (
                        f"Vorgänger lieferte kein 'depth_png'. Grund des Vorgängers: "
                        f"{multipass.get('depth_png_fehler') or multipass.get('error') or 'nicht genannt'}. "
                        f"Vorhandene Felder: {sorted(multipass)}")}

        p = knoten.params
        if not p.get("nutze_beauty", True):
            # Auch ein von Hand gebauter Graph rechnet nicht ohne Grundbild (A0051b). Die Schicht
            # bleibt am Ergebnis, wie an jedem gescheiterten Render.
            return {"status": STATUS_ABGELEHNT, "error": masstreue_satz_ohne_beauty(),
                    FELD_SCHICHT: SCHICHT_GEOMETRIE}
        # A0051c (Mangel 2): auch mit nutze_beauty kein Lauf ohne Beauty-Bild, und keiner an einem
        # Eintrag, an dem der Beauty-Render nicht als Start ankommt — beides vor jedem Modellaufruf.
        if not multipass.get("beauty_png"):
            return {"status": STATUS_ABGELEHNT, "error": masstreue_satz_ohne_beauty_bild(),
                    FELD_SCHICHT: SCHICHT_GEOMETRIE}
        from aiimaging import kosmo_szene as _ks  # noqa: PLC0415
        grund = _ks._modell_ohne_bildeingang(p["backbone"])
        if grund is None and not backbone.bildeingang_weg_fuer(str(p["backbone"])):
            grund = "kein Weg vorbereitet, auf dem das Grundbild als Start ankommt"
        if grund is not None:
            # Die Lizenzauskunft bleibt an der Ablehnung (Regel 1): Wer ein Non-Commercial-Gewicht
            # bestellt, liest das weiter im Lauf, auch wenn die Masstreue zuerst abweist.
            satz = _ks.masstreue_satz_modell(p["backbone"], grund)
            try:
                lizenz = backbone.pruefe_lizenz(str(p["backbone"]))
            except backbone.BackboneError:
                lizenz = None
            return {"status": STATUS_ABGELEHNT, "error": satz, "maengel": [satz],
                    "lizenz": lizenz, FELD_SCHICHT: SCHICHT_GEOMETRIE}
        # Ein von Hand gebauter Graph ohne Staerke bekommt die Vorgabe des Knotenwegs.
        staerke = p.get("bildeingang_staerke")
        if staerke is None:
            staerke = knotenweg_bildeingang(p["backbone"])
        auftrag = render.RenderAuftrag(
            depth_png=depth_png,
            prompt=p["prompt"],
            negativ_prompt=p["negativ_prompt"],
            backbone=p["backbone"],
            seed=p["seed"],
            schritte=p["schritte"],
            controlnet_staerke=p["controlnet_staerke"],
            denoise=p["denoise"],
            beauty_png=multipass.get("beauty_png"),
            ausgabe_png=str(out_dir / "bild.png"),
            # Der Start vom Beauty-Render (A0051c): eigener Start des Eintrags, nicht `image_edit`.
            bildeingang_staerke=staerke,
        )
        # LAYER 1, UND ZWAR IMMER. Dieses Bild ist aus dem Modell gerechnet und gegen
        # dessen Tiefenkarte messbar — es ist der Geometrielayer in Person. Das Feld wird
        # auch an ein gescheitertes Ergebnis gehaengt: Welche Schicht gemeint war, bleibt
        # auch dann die Auskunft, wenn die Rechnung nicht durchkam.
        # DER SCHRITTZAEHLER NUR, WENN ES IHN GIBT. Ihn immer als `None` zu uebergeben
        # waere gleichwertig — aber `render.rendere` unterscheidet «kein Zaehler» von
        # «Zaehler, den die Pipeline nicht annimmt», und diese Unterscheidung soll durch
        # unseren Aufruf nicht verschwinden.
        weiter = {"schrittzaehler": schrittzaehler} if schrittzaehler is not None else {}
        # DER MESSSCHALTER `tiefe_invertieren` (23.09.2026), und nur, wenn er im Knoten
        # steht — sonst ruft dieser Knoten `rendere` Wort fuer Wort wie vorher.
        if "tiefe_invertieren" in p:
            weiter["tiefe_invertieren"] = p["tiefe_invertieren"]
        return dict(render.rendere(auftrag, modell=modell, _lader=_lader, **weiter),
                    **{FELD_SCHICHT: SCHICHT_GEOMETRIE})

    return fuehre_render


def _fuehre_bildquelle(*, knoten: Knoten, eingaben: list[dict], out_dir: Path) -> dict:
    """Ein Bild von der Platte in den Graphen holen — **die Stelle, an der ein Mensch
    wieder hereinkommt.**

    Zwischen dem erzeugten Bild und dem nächsten Render sitzt niemand, den der Graph
    kennt: Der Architekt öffnet die PNG, zeichnet einen Balkon hinein, speichert. Der
    Graph kann diesen Schritt nicht rechnen — aber er kann sein Ergebnis **lesen**, und
    zwar so, dass eine zweite Zeichnung auch eine zweite Rechnung auslöst
    (``EINGABEDATEIEN``).

    **Die Datei wird kopiert, nicht verwiesen**, und das ist keine Umständlichkeit. Der
    Zwischenspeicher legt Pfade ab, keine Bilder (``graph.ArtefaktCache``). Bliebe hier
    der Originalpfad stehen, zeigte ein alter Cache-Eintrag nach der nächsten Zeichnung
    auf **neuen** Inhalt: Der Schlüssel spräche von der ersten Fassung, die Datei
    enthielte die zweite. Genau der Fehler, den ``_arbeitsverzeichnis`` für alle anderen
    Stufen schon verhindert — die Kopie liegt im hashbenannten Ordner und ändert sich
    nicht mehr.

    Geprüft wird mit ``bildlesen.pruefe_png``: Signatur und Blockprüfsummen, ohne das
    Bild zu entpacken. Das kostet fast nichts und fängt die umbenannte JPG ebenso wie die
    halb geschriebene Datei — hier, wo der Dateiname steht, und nicht drei Stufen später
    in der Bildbibliothek, wo die Meldung die Datei gar nicht mehr nennt.
    """
    quelle = knoten.params.get("bild_png")
    if not quelle:
        return {"status": STATUS_FEHLER,
                "error": ("Der Bildquellen-Knoten hat keinen Parameter 'bild_png'. Ohne "
                          "Dateinamen gibt es nichts zu lesen.")}

    befund = bildlesen.pruefe_png(quelle)
    if not befund["lesbar"]:
        return {"status": STATUS_FEHLER, "error": befund["grund"],
                "groesse_byte": befund["groesse_byte"]}

    ziel = out_dir / "eingang.png"
    try:
        shutil.copyfile(quelle, ziel)
    except OSError as fehler:
        return {"status": STATUS_FEHLER,
                "error": (f"Das Bild liess sich nicht in den Arbeitsordner kopieren: "
                          f"{type(fehler).__name__}: {fehler}")}

    return {
        "status": STATUS_OK,
        "bild_png": str(ziel),
        # ABSICHTLICH NICHT ``herkunft_path``: Felder auf ``_path`` werden beim
        # Cache-Treffer auf Existenz geprüft (``_fehlende_ausgabedateien``). Ein gültiger
        # Eintrag verfiele dann, sobald jemand seine Zeichnung aufräumt — obwohl die
        # Kopie im Arbeitsordner unverändert daliegt. Die Herkunft ist eine Notiz für
        # Menschen, keine Zusage über eine Datei.
        "herkunft": str(quelle),
        "groesse_byte": befund["groesse_byte"],
        # HIER ENTSTEHT DER VORBEHALT. Eine Datei von der Platte ist nicht aus dieser
        # Rechnung — was zwischen dem letzten Lauf und jetzt damit geschehen ist, weiss
        # niemand hier. Ob jemand wirklich gezeichnet hat, ist damit NICHT gesagt; gesagt
        # ist nur, dass es niemand ausschliessen kann. Für ein Urteil über die
        # Geometrietreue ist das dasselbe.
        FELD_HANDEINGRIFF: True,
        # UND DAMIT IST DIESES BILD STUFE ZWEI. Eine Datei von der Platte ist nicht gegen
        # die Tiefenkarte dieses Laufs gerechnet worden — sie ist pixelbasiert entstanden,
        # irgendwo zwischen dem letzten Lauf und jetzt. Der AI-Imaging-Layer faengt hier
        # an, und er faengt genau hier an und keine Stufe frueher.
        FELD_SCHICHT: SCHICHT_AI_IMAGING,
        "error": None,
    }


def nachrender_ausfuehrer(*, modell=None, _lader=None) -> Callable[..., dict]:
    """Baut die Nachrender-Stufe: **rechnen auf einem Bild, das schon da ist.**

    Der Unterschied zu ``render_ausfuehrer`` ist genau ein Slot. Dort kommt das
    Ausgangsbild aus dem Multipass (der Beauty-Pass aus Blender, und nur er); hier kommt
    es aus Slot 1 und darf von überall stammen — aus einem früheren Render, aus einem
    weiteren Nachrender, oder aus einer Datei, in die ein Mensch hineingezeichnet hat.

    Die Tiefenkarte bleibt Pflicht, und das ist eine Entscheidung und kein Rest:
    ``render.RenderAuftrag`` verlangt sie (``depth_png`` ohne Vorgabewert), weil ohne
    Konditionierung das Modell die Kubatur erfindet — der Fall, gegen den dieses Projekt
    antritt. Für das Hineinskizzieren ist das **richtig**: Der Strich soll in derselben
    Geometrie landen, in der das Bild entstanden ist. Für eine reine Bildbearbeitung ohne
    Geometrie ist es eine **Grenze**, und sie ist oben im Modulkopf benannt.

    **Seit A0065 (Owner-Entscheid 31.10.2026 «Immer vom Render») nur noch für Skizzen.** Das
    Ausgangsbild aus Slot 1 ist nicht der Beauty-Render derselben Kamera; ein Knoten ohne
    ``skizze: True`` (:func:`haenge_nachrender_an`) wird vor jedem Modellaufruf abgewiesen, für
    jedes Modell. Die Skizze bleibt ausgenommen (Owner-Punkt offen) und geht durch dieselbe
    Engstelle wie jeder Lauf (:func:`aiimaging.render.engstelle_vom_render`): kommt sie im
    Modell nicht an, gibt es kein Bild — das «rechnet trotzdem, mit Hinweis» aus Sitzung 66
    ist damit aufgehoben. ``bildeingang_lage`` wird weiter mitgemeldet.
    """
    def fuehre_nachrender(*, knoten: Knoten, eingaben: list[dict], out_dir: Path) -> dict:
        if len(eingaben) < 2:
            return {"status": STATUS_FEHLER,
                    "error": ("Der Nachrender braucht zwei Eingänge: Slot 0 Multipass "
                              "(Tiefenkarte als Konditionierung), Slot 1 ein Bild "
                              "('bild_png') als Ausgangsbild. Ohne Slot 1 wäre er ein "
                              "gewöhnlicher Render — und der heisst 'render'.")}
        multipass, bildeingang = eingaben[0], eingaben[1]

        depth_png = multipass.get("depth_png")
        if not depth_png:
            return {"status": STATUS_FEHLER,
                    "error": (f"Slot 0 lieferte kein 'depth_png'. Grund des Vorgängers: "
                              f"{multipass.get('depth_png_fehler') or multipass.get('error') or 'nicht genannt'}. "
                              f"Vorhandene Felder: {sorted(multipass)}")}

        ausgangsbild = bildeingang.get("bild_png")
        if not ausgangsbild:
            return {"status": STATUS_FEHLER,
                    "error": (f"Slot 1 lieferte kein 'bild_png' — es gibt also kein "
                              f"Ausgangsbild, auf dem weitergerechnet werden könnte. "
                              f"Grund des Vorgängers: "
                              f"{bildeingang.get('error') or 'nicht genannt'}. "
                              f"Vorhandene Felder: {sorted(bildeingang)}")}

        p = knoten.params
        try:
            forschung = backbone.hole(str(p["backbone"])).nur_forschung
        except backbone.BackboneError:
            forschung = None
        if forschung:
            # A0062b: Der Nachrender rechnet auf einem beliebigen Bild (Skizze, Bildquelle, ein
            # frueheres KI-Bild) — nicht auf dem Beauty-Render derselben Kamera. Ein
            # Forschungsmodell rechnet nur von diesem; hier also nie, vor jedem Modellaufruf.
            return {"status": STATUS_ABGELEHNT,
                    "error": (f"{render.SATZ_FORSCHUNG_NUR_VOM_RENDER}: {p['backbone']!r} ist "
                              f"ein Forschungsmodell und rechnet nur vom Beauty-Render derselben "
                              f"Kamera, nicht auf einem fremden oder KI-Bild (Nachrender)."),
                    FELD_SCHICHT: SCHICHT_AI_IMAGING}
        if p.get("skizze") is not True:
            # A0065 (G-A0051 R4, Mangel 1): Bildquelle oder frueheres KI-Bild ist nicht der
            # Beauty-Render derselben Kamera — kein Modellaufruf, fuer jedes Modell.
            from aiimaging import kosmo_szene as _ks  # noqa: PLC0415 — oertlich, kein Ring
            return {"status": STATUS_ABGELEHNT,
                    "error": (f"{_ks.SATZ_MASSTREUE}: Der Nachrender rechnet auf einem Bild aus "
                              f"Slot 1 (Bildquelle oder früheres KI-Bild), nicht auf dem "
                              f"Beauty-Render derselben Kamera. Jedes KI-Bild startet vom "
                              f"Beauty-Render (Owner-Entscheid 31.10.2026 «Immer vom Render»); "
                              f"ausgenommen ist nur die Skizze. Ein neues Bild bitte über den "
                              f"Render-Knoten bestellen."),
                    FELD_SCHICHT: SCHICHT_AI_IMAGING}
        auftrag = render.RenderAuftrag(
            depth_png=depth_png,
            prompt=p["prompt"],
            negativ_prompt=p["negativ_prompt"],
            backbone=p["backbone"],
            seed=p["seed"],
            schritte=p["schritte"],
            controlnet_staerke=p["controlnet_staerke"],
            # DIESE ZWEI ZEILEN SIND DER GANZE BILD-EINGANG. `denoise` bestimmt, wieviel
            # vom Ausgangsbild überlebt; `beauty_png` IST das Ausgangsbild. Ohne die
            # zweite Zeile wäre dieser Knoten ein zweiter Text-zu-Bild-Lauf, der nur so
            # aussieht, als hätte er das Bild gesehen.
            denoise=p["denoise"],
            beauty_png=ausgangsbild,
            ausgabe_png=str(out_dir / "bild.png"),
            # Die Skizze ueber den eigenen Start (25.10.2026) — nur wenn der Knoten sie traegt.
            bildeingang_staerke=p.get("bildeingang_staerke"),
        )
        # Derselbe Messschalter wie am Render — geerbt von `haenge_nachrender_an`.
        weiter = ({"tiefe_invertieren": p["tiefe_invertieren"]}
                  if "tiefe_invertieren" in p else {})
        ergebnis = render.rendere(auftrag, modell=modell, _lader=_lader, **weiter)
        lage = bildeingang_lage(p["backbone"])
        # DER VORBEHALT WIRD VERERBT, und zwar aus dem Bildeingang. Ein Nachrender auf
        # einem unberührten Render trägt ihn nicht; einer auf einer Bildquelle oder auf
        # einem weiteren Nachrender trägt ihn. So wandert er genau so weit, wie der
        # Handeingriff reicht — und nicht weiter.
        handeingriff = bool(bildeingang.get(FELD_HANDEINGRIFF))
        # WELCHE SCHICHT DIESE RUNDE IST — und sie folgt aus dem Eingang, nicht aus einer
        # Ansage. Ein Nachrender auf einem unberuehrten Render rechnet weiter gegen
        # dieselbe Tiefenkarte: Sein Bild ist gegen sie messbar, also Layer 1. Ein
        # Nachrender auf einer Bildquelle oder auf einer weiteren Layer-2-Runde rechnet
        # auf Pixeln, die niemand mehr gegen das Modell halten kann: Layer 2.
        #
        # Die Schicht wird aus dem Eingang GELESEN und nicht vom Aufrufer ERKLAERT. Eine
        # erklaerte Schicht waere eine Behauptung, die kein Lauf widerlegen kann.
        schicht = SCHICHT_AI_IMAGING if handeingriff else SCHICHT_GEOMETRIE
        # WEITER RECHNEN, MIT HINWEIS (Owner-Entscheid 22.09.2026). Auf einem Backbone,
        # dessen Bildeingang gemessen NICHT traegt, kommt die Skizze beim Modell nicht an.
        # Gerechnet wird trotzdem — aber der Satz steht zuvorderst in `hinweise`, und die
        # reisen bis an das Bild in der Mappe (`arbeitsgang.MESSFELDER`). Ohne ihn saehe
        # ein reiner Text-zu-Bild-Lauf aus wie eine Bearbeitung der Skizze.
        #
        # Nur bei `traegt is False`: Ungemessen (None) ist nicht «kommt nicht an».
        if p.get("bildeingang_staerke") is not None and ausgangsbild:
            # UEBER DEN EIGENEN START (25.10.2026): Die Pipeline verliert das Ausgangsbild nicht
            # mehr — es ist der Start des Fahrplans. Ob die Striche zu Bauteilen werden, ist fuer
            # Skizzen ungemessen; das steht zuvorderst, statt «nicht angekommen».
            hinweise = tuple(ergebnis.get("hinweise") or ())
            ergebnis = dict(ergebnis, hinweise=(HINWEIS_SKIZZE_EIGENER_START.format(
                backbone=p["backbone"], staerke=p["bildeingang_staerke"]),) + hinweise)
            lage = dict(lage, weg="eigener_start", staerke=p["bildeingang_staerke"])
        elif lage.get("traegt") is False and ausgangsbild:
            hinweise = tuple(ergebnis.get("hinweise") or ())
            ergebnis = dict(ergebnis, hinweise=(HINWEIS_SKIZZE_NICHT_ANGEKOMMEN.format(
                backbone=p["backbone"], beleg=lage.get("beleg") or "—"),) + hinweise)
        return dict(ergebnis, ausgangsbild=ausgangsbild, bildeingang_lage=lage,
                    **{FELD_HANDEINGRIFF: handeingriff, FELD_SCHICHT: schicht})

    return fuehre_nachrender


#: Der Satz, mit dem ein Nachrender sagt, dass die Skizze beim Modell nicht ankam.
#: Fester Anfang, damit eine Anzeige ihn erkennen kann, ohne den Rest zu deuten.
HINWEIS_SKIZZE_NICHT_ANGEKOMMEN = (
    "SKIZZE NICHT ANGEKOMMEN: {backbone} nimmt gemessen kein Ausgangsbild an ({beleg}). "
    "Das Bild ist aus Tiefenkarte und Text gerechnet — was hineingezeichnet war, steckt "
    "nicht darin.")


#: Der Satz, wenn die Skizze über den eigenen Start ins Modell ging (25.10.2026). Fester Anfang
#: wie bei :data:`HINWEIS_SKIZZE_NICHT_ANGEKOMMEN`.
HINWEIS_SKIZZE_EIGENER_START = (
    "SKIZZE ALS STARTBILD: {backbone} rechnet von der Skizze aus (eigener Start, Stärke "
    "{staerke:g}) und hält die Tiefe des Bildes darunter. Die Striche bleiben Linien — Bauteile "
    "macht daraus auf diesem Modell keine Stärke (gemessen, auf-20261025-371); dafür "
    "Qwen-Image 2.1 wählen (Entscheid 154).")


def skizzen_bildeingang(backbone_name) -> float | None:
    """Die Stärke, mit der eine Skizze auf diesem Backbone über den eigenen Start geht — ``None``:
    wie bisher. Aus dem Registereintrag (``backbone.Backbone.skizze_staerke``), nicht von hier."""
    try:
        eintrag = backbone.hole(str(backbone_name))
    except backbone.BackboneError:
        return None
    staerke = getattr(eintrag, "skizze_staerke", None)
    return float(staerke) if staerke is not None else None


def bildeingang_lage(backbone_name: str) -> dict:
    """Kommt das Ausgangsbild auf diesem Backbone **beim Modell an**?

    Die Frage sieht überflüssig aus und ist sie nicht. ``render._pipeline_adapter``
    übergibt die Tiefenkarte als ``control_image`` und das Ausgangsbild als ``image`` —
    aber **nur, wenn die Pipeline beide Eingänge hat.** Kennt sie kein ``control_image``,
    bekommt die Tiefenkarte den einen vorhandenen Bildeingang, und das Ausgangsbild fällt
    weg (``render.py``, Zweig ``if "control_image" in verworfen``). Der Lauf gelingt,
    das Bild ist da, und vom Hineingezeichneten ist nichts übrig.

    Returns:
        ``{backbone, konditionierung, traegt, grund, beleg}``.

        ``traegt`` ist ``True``, ``False`` oder ``None`` — so, wie es der Registereintrag
        in ``backbone.Backbone.bildeingang_traegt`` führt. **``None`` heisst NICHT
        GEMESSEN** — weder bestanden noch durchgefallen. Ein Urteil steht nur mit der
        Auftragskennung der Messung in ``beleg``; ohne sie nimmt ``backbone._eintrag``
        den Eintrag gar nicht an.

    **Die Auskunft steht am Eintrag, nicht hier** (Befund 22.09.2026). Bis dahin fragte
    diese Funktion den Namen ``qwen-image-edit-2511`` ab und kannte sonst nichts — und
    meldete darum für den VORGABE-Backbone ``z-image-turbo`` «NICHT GEMESSEN», obwohl
    ``auf-20260919-123`` (sieben Läufe, eine sha256) und ``auf-20260922-137`` V5
    (``modus_abweichung`` True) es gemessen hatten. Gemessen ist heute: auf beiden fällt
    das Ausgangsbild weg — auf qwen, weil die Tiefenkarte den einen Bildeingang bekommt,
    auf z-image, weil die Pipeline gar keinen hat.
    """
    try:
        eintrag = backbone.hole(backbone_name)
    except backbone.BackboneError as fehler:
        return {"backbone": backbone_name, "konditionierung": None, "traegt": None,
                "grund": str(fehler),
                "beleg": "kein Registry-Eintrag — über diesen Namen ist nichts bekannt"}

    # `is not None` und nicht Wahrheitswert: False ist ein gemessenes Urteil und darf
    # nicht in den Zweig «nicht gemessen» fallen.
    if eintrag.bildeingang_traegt is not None:
        return {
            "backbone": eintrag.name, "konditionierung": eintrag.konditionierung,
            "traegt": eintrag.bildeingang_traegt,
            "grund": eintrag.bildeingang_grund or "gemessen; ein Grund ist nicht eingetragen",
            "beleg": eintrag.bildeingang_beleg,
        }

    if eintrag.konditionierung == backbone.KOND_INTEGRIERTES_EDIT:
        return {
            "backbone": eintrag.name, "konditionierung": eintrag.konditionierung,
            "traegt": None,
            "grund": ("Nicht gemessen. Diese Konditionierungsart hat typischerweise einen "
                      "einzigen Bildeingang; hat diese Pipeline keinen eigenen "
                      "Steuereingang, überschreibt die Tiefenkarte das Ausgangsbild — so "
                      "wie bei qwen-image-edit-2511 gemessen."),
            "beleg": "NICHT GEMESSEN — braucht einen Lauf an echten Gewichten",
        }

    return {
        "backbone": eintrag.name, "konditionierung": eintrag.konditionierung,
        "traegt": None,
        "grund": ("Nicht gemessen. Eine ControlNet-Pipeline hat einen eigenen "
                  "Steuereingang für die Tiefenkarte; ob sie daneben ein Ausgangsbild "
                  "annimmt, hängt daran, ob es die img2img-Fassung ist. Der Adapter "
                  "meldet es nach dem Lauf in den Hinweisen."),
        "beleg": "NICHT GEMESSEN — braucht einen Lauf an echten Gewichten",
    }


#: Der Satz an einem Bild, das nur mit der Trennhilfe besteht. Seit A1592 schreibt ihn die Prüfung nicht
#: mehr, in alten Mappen steht er noch.
SATZ_NUR_MIT_TRENNHILFE = (
    "Die Prüfung kann bei diesem Bild nicht entscheiden, ob das Haus stimmt. "
    "Ein möglicher Grund ist gemalter Boden vor dem Haus.")


def _messboden_vermerk(urteil: dict, strategie: str) -> dict | None:
    """Warum die Trennhilfe an diesem Urteil nicht gebraucht wird, oder ``None``: zweite Messung."""
    if urteil["status"] != STATUS_OK:
        grund = "Es wurde nichts gemessen."
    elif strategie == tiefenschaetzer.HG_KEINE:
        # Das ganze Bild ist hier die Silhouette, und nur darum gilt `geom_iou_obergrenze`.
        grund = "Die Prüfung ist so eingestellt, dass sie Haus und Hintergrund nicht trennt."
    elif urteil["bestanden"] is True:
        grund = "Das Bild besteht ohne Trennhilfe."
    elif urteil["bestanden"] is None:
        grund = "Auch mit Trennhilfe gäbe es hier kein Urteil."
    else:
        return None
    return {"angewandt": False, "grund": grund}


def qa_ausfuehrer(*, modell=None, _lader=None) -> Callable[..., dict]:
    """Baut die QA-Stufe — Soll aus dem Multipass, Ist aus dem erzeugten Bild.

    Der Bogen schliesst sich hier: ``bildlesen.tiefen_aus_report`` liefert das Soll in
    Metern, ``tiefenschaetzer.qa_gegen_soll`` schätzt das Ist aus dem Bild, markiert
    dessen Hintergrund und lässt ``geometrie_qa.geometrie_gate`` urteilen. Die Naht
    ``modell=`` wird wie beim Render von aussen gebunden (siehe ``render_ausfuehrer``);
    ohne Injektion lädt der Schätzer selbst und braucht Gewichte.

    **Ein nicht bestandenes Gate ist kein gescheiterter Knoten.** Der Knoten hat gerechnet
    und ein Urteil geliefert; dass das Urteil „durchgefallen" lautet, ist sein Ergebnis
    und nicht sein Fehlschlag. Würde daraus ``status='fehler'``, verschwände das Urteil
    hinter einem Skip — und ausgerechnet der interessanteste Fall des Projekts, die
    erkannte Halluzination, wäre nicht mehr als Messwert lesbar. ``qa_gegen_soll`` hält es
    genauso: ``status`` beschreibt die Messung, ``bestanden`` das Urteil.

    ``breite`` und ``hoehe`` aus dem Soll werden mitgegeben, damit eine Ist-Karte anderer
    Grösse **auffällt**. Ohne diesen Abgleich verglichen sich zwei Karten punktweise, die
    verschiedene Bildausschnitte zeigen — und das Ergebnis sähe wie eine Messung aus.
    """
    def fuehre_qa(*, knoten: Knoten, eingaben: list[dict], out_dir: Path) -> dict:
        if len(eingaben) < 2:
            return {"status": STATUS_FEHLER,
                    "error": ("QA braucht zwei Eingänge: Slot 0 Multipass (Soll), "
                              "Slot 1 Render (Ist).")}
        multipass, render_ergebnis = eingaben[0], eingaben[1]
        bild_png = render_ergebnis.get("bild_png")
        if not bild_png:
            return {"status": STATUS_FEHLER,
                    "error": f"Vorgänger lieferte kein 'bild_png': {sorted(render_ergebnis)}"}

        # ── Hat ein Mensch das Bild angefasst? ───────────────────────────────────────
        #
        # OWNER-ENTSCHEID 19.09.2026, und er ist die dritte Antwort, angewandt auf den
        # Handeingriff. Zeichnet jemand einen Balkon hinein, den das Modell nicht hat,
        # misst diese Stufe genau die Abweichung, die der Mensch ABSICHTLICH erzeugt hat.
        # Sie fiele durch — zu Recht und zugleich sinnlos.
        #
        # Gewählt wurde weder «wie bisher prüfen» (dann fällt jedes bearbeitete Bild
        # durch, und eine Warnung, die immer kommt, wird nicht gelesen) noch «gar nicht
        # prüfen» (dann trägt das Bild keine Auskunft, und später sieht ihm niemand an, ob
        # es je geprüft war), sondern: **Die Prüfung läuft nicht, und das Urteil lautet
        # NICHT ANWENDBAR.**
        #
        # `bestanden` ist `None` — weder bestanden noch durchgefallen, wie überall in
        # diesem Projekt. `status` ist AUSDRÜCKLICH NICHT `fehler`: Es ist nichts
        # schiefgegangen, und ein Fehlerstatus liesse den Knoten übersprungen aussehen.
        #
        # Und die Messung wird gar nicht erst gefahren: Eine Zahl, die niemand deuten
        # darf, ist keine Auskunft, sondern eine Einladung, sie doch zu deuten.
        if render_ergebnis.get(FELD_HANDEINGRIFF):
            return {
                "status": STATUS_OK,
                "bestanden": None,
                "nicht_anwendbar": True,
                "grund": (
                    "NICHT ANWENDBAR: An diesem Bild wurde von Hand gearbeitet. Die "
                    "Geometrie-Prüfung vergleicht ein Bild mit der Tiefenkarte des "
                    "Modells — was jemand hineingezeichnet hat, steht dort nicht, und "
                    "die Abweichung wäre genau das, was er wollte. Das Urteil ist darum "
                    "weder bestanden noch durchgefallen: Die Frage «folgt dieses Bild dem "
                    "Modell?» ist für dieses Bild nicht mehr die richtige. Das Urteil "
                    "über die Geometrie DARUNTER steht davon unberührt im Feld 'basis' — "
                    "es ist das Urteil der Basis und ausdrücklich nicht das dieses Bildes."
                ),
                "bild_png": bild_png,
                "handeingriff": True,
                # WELCHE SCHICHT GEPRÜFT WURDE. Bewusst nicht ``schicht``: Dieser Knoten
                # ist kein Bild, und ein gleichnamiges Feld auf Bild und Urteil wäre die
                # erste Stelle, an der jemand das eine für das andere hält.
                "beurteilte_schicht": SCHICHT_AI_IMAGING,
                # DAS URTEIL DER BASIS, DURCHGEREICHT — nie selbst gefällt. Was hier
                # ankommt, hat das beurteilte Bild mitgebracht; gefüllt wird es im Lauf
                # (siehe ``schichtbefund``), weil nur dort beide Zweige des Graphen
                # sichtbar sind. ``None`` heisst: Über eine Basis ist hier nichts bekannt.
                FELD_BASIS: render_ergebnis.get(FELD_BASIS),
                "error": None,
            }

        p = knoten.params
        # Lizenz zuerst, vor dem Lesen der EXR: Regel 1 ist die bindendste und billigste
        # Prüfung, und ein Lauf mit einem Non-Commercial-Schätzer soll an der Lizenz
        # scheitern und nicht zufällig erst an einer fehlenden Datei. Dieselbe Reihenfolge
        # wie in ``render.pruefe_auftrag``.
        eintrag = tiefenschaetzer.fordere_zulaessigen(p["schaetzer"])

        soll, breite, hoehe = bildlesen.tiefen_aus_report(multipass)
        # DIE MASKE AUS DEMSELBEN MULTIPASS — bis zum 26.08.2026 reichte dieser Knoten
        # keine herein, und damit blieben `rho_maske`, Kante und Paarurteil in jedem
        # Kettenlauf ungemessen. Das sind die Masse, die die ABWESENHEIT eines Bauwerks
        # fangen; der Score ueber das ganze Bild fangt sie nicht (ein leeres Grundstueck
        # erreichte dort 0.9530 und bestand das Tor, `auf-20260821-26`).
        #
        # Ein Fehlschlag beim Maskenbau haelt den Knoten NICHT auf — `maske_aus_bericht`
        # gibt dann eine benannte Luecke zurueck, und `qa_gegen_soll` meldet den fehlenden
        # Maskenweg von sich aus. Ein Lauf ohne Bild waere teurer als eine ungemessene
        # Zusatzfrage.
        maskenbefund = maske.maske_aus_bericht(
            multipass, gelaende_erwartet=p.get("gelaende_erwartet", True))
        # DER GRUND MUSS MIT — sonst ist «kein Maskenweg» eine Meldung ohne Antwort.
        # Genau das hat die HomeStation am 26.08.2026 beanstandet: Der Grund stand im
        # Maskenbefund je Kamera, also in einer Datei, die man aufschlagen muss, waehrend
        # oben auf dem Schirm ein Score steht. Die Maske selbst bleibt draussen: Sie ist
        # eine lange Folge von Wahrheitswerten und gehoert nicht in ein Knotenergebnis.
        ohne_maske = {k: v for k, v in maskenbefund.items() if k != "maske"}
        geschaetzt = {}

        def einmal(parameter):
            """Das Tiefenmodell, je Bild hoechstens einmal gefragt: Alle Messungen lesen dieselbe Karte."""
            bild = str(parameter["bild_png"])
            if bild not in geschaetzt:
                rechne = modell if modell is not None else (
                    _lader or tiefenschaetzer.lade_modell)(eintrag.name, None)
                geschaetzt[bild] = rechne(parameter)
            return geschaetzt[bild]

        def messe(**hilfe):
            return tiefenschaetzer.qa_gegen_soll(
                bild_png, soll,
                schaetzer=p["schaetzer"], modell=einmal,
                schwelle=p["schwelle"], hintergrund=p.get("hintergrund"),
                hintergrund_strategie=p["hintergrund_strategie"],
                hintergrund_anteil=p.get("hintergrund_anteil"),
                breite=breite, hoehe=hoehe,
                maske=maskenbefund.get("maske"), **hilfe,
            )

        urteil = messe()
        # BODEN IST NICHT HAUS (A1591). «Die naechsten Punkte» nehmen einen gemalten Boden vor
        # dem Haus als Bauwerk; selbst die eigene Vorgabe fiel so durch. Faellt ein Bild durch,
        # wird darum ein zweites Mal gemessen, mit derselben Trennhilfe wie im Abholer
        # (Owner-Entscheid 78).
        #
        # BESTEHT ES NUR MIT IHR, IST DAS KEIN «BESTANDEN». Die Trennhilfe streicht alles unter
        # dem Horizont ausserhalb des Umrisses, und dort sieht die Messung nichts mehr: Auch ein
        # nach unten verlaengertes Haus und manches leere Grundstueck bestehen mit ihr. Ein
        # falsches «bestanden» ist schlimmer als kein Urteil. Darum entscheidet seit A1592 dann der
        # Verlauf unter dem Haus, und immer Form und Lage gegen das Cycles-Bild (`haustreue`).
        besteht_mit = None
        messboden = _messboden_vermerk(urteil, p["hintergrund_strategie"])
        if messboden is None:
            # Oertlich eingebunden, weil der Abholer dieses Modul am Kopf einbindet.
            from aiimaging import abholer  # noqa: PLC0415
            _, trennhilfe, befund = abholer._mit_messboden(
                soll, breite, hoehe, multipass, maskenbefund)
            messboden = dict(befund or {
                "angewandt": False,
                "grund": "Ohne gemessene Bauwerksmaske wird kein Boden abgezogen."})
            if trennhilfe is None:
                messboden.setdefault("grund", "Unter dem Horizont ist kein Hintergrund.")
            else:
                mit = messe(trennhilfe=trennhilfe)
                messboden["mit_trennhilfe"] = {
                    k: mit[k] for k in ("score", "spearman", "geom_iou", "n_gemeinsam",
                                        "n_soll", "n_ist", "n_trennhilfe")}
                besteht_mit = mit["bestanden"]
        messboden["score_ohne_trennhilfe"] = urteil["score"]
        urteil = haustreue.urteile(
            urteil, ohne=urteil["bestanden"], mit=besteht_mit, bild_png=bild_png,
            bericht=multipass, soll=soll, maske=maskenbefund.get("maske"), breite=breite,
            hoehe=hoehe, schaetze=lambda png: tiefenschaetzer.naehe(
                png, schaetzer=eintrag.name, modell=einmal, breite=breite, hoehe=hoehe))
        # `bestanden` aus `urteil` ist und bleibt das EIGENE Urteil dieses Bildes.
        # Daneben steht die Basis — bei einem Layer-1-Bild üblicherweise `None`, denn es
        # IST die Basis und hat keine unter sich.
        return dict(urteil, maskenbefund=ohne_maske, messboden=messboden,
                    beurteilte_schicht=SCHICHT_GEOMETRIE,
                    **{FELD_BASIS: render_ergebnis.get(FELD_BASIS)})

    return fuehre_qa


#: Knotenart → Ausführerfunktion. **Die Test-Naht dieses Moduls.**
#:
#: Dieselbe Bauform wie ``_starte`` in ``seams.py`` und ``modell`` in ``render.py``: Die
#: Ablaufsteuerung kennt keine einzige Fremdabhängigkeit, sie ruft nur, was in dieser
#: Tabelle steht. Mit Attrappen läuft die ganze Kette ohne Blender, ohne ``.venv-ifc``,
#: ohne GPU und ohne ein einziges Gewicht durch — und genau das macht den Nachweis über
#: den Zwischenspeicher überhaupt erst führbar: Man kann die Aufrufe zählen.
AUSFUEHRER: dict[str, Callable[..., dict]] = {
    ART_GEOMETRIE: _fuehre_geometrie,
    ART_MULTIPASS: _fuehre_multipass,
    ART_RENDER: render_ausfuehrer(),
    ART_QA: qa_ausfuehrer(),
    ART_BILDQUELLE: _fuehre_bildquelle,
    ART_NACHRENDER: nachrender_ausfuehrer(),
}


# --------------------------------------------------------------------------------------
# Lauf
# --------------------------------------------------------------------------------------

def standard_out_dir() -> Path:
    """Wo Knotenausgaben landen, solange nichts anderes gesagt ist.

    Unter ``/tmp``, aus demselben Grund wie ``werkzeuge.job_verzeichnis``: Die Pfad-
    Sandbox des Ökosystems verlangt ``$HOME`` oder ``/tmp``, und ``/tmp`` ist die
    zurückhaltendere Wahl.
    """
    return Path(tempfile.gettempdir()) / "aiimaging-kette"


def _arbeitsverzeichnis(out_dir: Path, art: str, schluessel: str) -> Path:
    """Ein Verzeichnis je Knoten **und Hash**: ``<out_dir>/<art>-<hash[:16]>``.

    Das ist keine Kosmetik, sondern die Bedingung dafür, dass der Cache nicht lügt. Der
    Cache speichert Pfade, nicht Bilder (``graph.ArtefaktCache``). Schrieben zwei Läufe
    derselben Stufe in denselben Ordner, zeigte ein alter Eintrag nach dem zweiten Lauf
    auf **neuen** Inhalt — der Schlüssel spräche von Lauf A, die Datei enthielte Lauf B.
    Ein Cache, der falsche Treffer liefert, ist schlimmer als keiner: Der Fehler taucht
    erst im fertigen Bild auf.

    16 Hexzeichen sind 64 Bit; für ein paar tausend Einträge ist das reichlich, und der
    Ordnername bleibt lesbar. Der Cache-Schlüssel selbst bleibt der volle Hash.
    """
    return out_dir / f"{_UNSICHER.sub('_', art)}-{schluessel[:16]}"


def traegt_skelett(pfad) -> bool:
    """Ob die glb ein Skelett enthält (A1760). Ihr Bild war vorher ein anderes; danach fragen nur die Schlüssel der
    Speicher, hier und in :func:`aiimaging.abholer.multipass_schluessel`."""
    try:
        return bool(glbbox.lies_gltf_json(pfad).get("skins"))
    except Exception:                                        # noqa: BLE001
        return False                                         # unlesbar: das sagt der Weg, der die Datei braucht


def _knoten_hash(knoten: Knoten, vorgaenger_hashes: list[str]) -> str:
    """Der Inhalts-Hash eines Knotens — Schlüssel des Zwischenspeichers.

    Er entsteht aus Art, Parametern, den Hashes der Vorgänger und dem **Inhalt** der
    Eingabedateien (``EINGABEDATEIEN``). Nicht aus Pfaden, nicht aus Zeitstempeln: Eine
    umbenannte, inhaltlich gleiche IFC soll denselben Hash ergeben, eine neu geschriebene
    und inhaltlich andere unter gleichem Namen einen anderen.

    Diese Funktion war bis Sitzung 07 eine eigene Hashvorbereitung: Sie baute einen
    Zweitknoten, in dem die Pfadparameter durch eine Marke ersetzt waren, weil
    ``graph.inhalts_hash`` die Parameter vollständig einrechnete und der Schlüssel sonst
    am Dateinamen hinge — ein verschobener Projektordner verwürfe den ganzen
    Zwischenspeicher. Die Ausnahmeliste steht jetzt im Kern (``param_dateien``), wo sie
    hingehört; hier bleibt nur noch, **welche** Parameter Pfade sind. Das weiss die
    Bildkette, nicht der Ablaufkern.

    Die Hashes sind dieselben wie vorher — die Marke und die Reihenfolge der gehashten
    Dateien haben sich nicht geändert. Ein bestehender Zwischenspeicher bleibt gültig.

    Dazu kommt der **Codestand der Art** (``FASSUNGEN``) — aber erst, wenn er über der
    Anfangsfassung liegt. Bis jemand eine Art hochzählt, bleiben alle Schlüssel
    bitgleich.
    """
    fassung = fassung_von(knoten.art)
    # A1672: Trug die Datei eine zweite Szene, stand die Kamera daneben. Nur diese Dateien rechnen einmal neu.
    if knoten.art == ART_GEOMETRIE and glbbox.ausserhalb_der_standardszene(knoten.params.get("glb_path") or ""):
        fassung += 1
    # A1760: Mit einem Skelett in der Datei stand das Auge zu tief. Auch diese rechnen einmal neu, ``2`` statt ``1``,
    # damit eine Datei mit beidem einen eigenen Schlüssel hat.
    if knoten.art == ART_GEOMETRIE and traegt_skelett(knoten.params.get("glb_path") or ""):
        fassung += 2
    return inhalts_hash(knoten, vorgaenger_hashes,
                        param_dateien=EINGABEDATEIEN.get(knoten.art, ()),
                        fassung=fassung)


def _fehlende_ausgabedateien(ausgaben: dict) -> list[str]:
    """Welche Dateien, die ein Cache-Eintrag verspricht, es nicht mehr gibt.

    Ein Treffer im Zwischenspeicher ist nur so viel wert wie die Dateien, auf die er
    zeigt. Sie liegen ausserhalb des Caches (bewusst — sonst gäbe es zwei Orte der
    Wahrheit), also kann sie jemand gelöscht haben: ein aufgeräumtes ``/tmp``, ein
    ``rm -rf`` auf dem Ausgabeordner. Dann ist der Eintrag kein Treffer, sondern eine
    Zusage ins Leere; die Stufe rechnet neu.

    Umgekehrt gilt weiter, was dieses Projekt mehrfach bezahlt hat: Die Existenz einer
    Datei ist kein Beleg für ihren Inhalt. Deshalb ist die Existenzprüfung hier auch nur
    eine **Verwerfungs**-Bedingung — der Beleg für den Inhalt kommt aus dem Hash und aus
    dem Arbeitsverzeichnis, das an ihm hängt.

    Diese Funktion errät Dateifelder an der Endung und ist seit Sitzung 07 nur noch das
    erste von zwei Netzen; das zweite zählt sie auf (``BEDARF``). Sie bleibt, weil sie
    auch fängt, was keine Art deklariert hat — siehe ``_cache_maengel``.
    """
    fehlt = []
    for feld, wert in sorted(ausgaben.items()):
        if not isinstance(wert, str) or not wert:
            continue
        if not feld.endswith(_DATEIFELD_ENDUNGEN):
            continue
        if not Path(wert).exists():
            fehlt.append(feld)
    return fehlt


def _hinweis_zum_standpunkt(art: str, fertig: dict) -> dict:
    """``{hinweis, zu_klein, naeher}`` nach dem Grundbild, also bevor das Bildmodell rechnet (A1588); sonst leer."""
    if art != ART_MULTIPASS:
        return {}
    kamera = (fertig.get("ausgaben") or {}).get("kamera")
    haus = (kamera.get("haus_im_bild") if isinstance(kamera, dict) else None) or {}
    if not haus.get("satz"):
        return {}
    aus = {"hinweis": haus["satz"], "zu_klein": haus.get("genuegt") is False}
    naeher = kameras.naeher_heran(kamera.get("auge"), kamera.get("blick_auf"), haus.get("anteil"))
    return {**aus, "naeher": naeher} if aus["zu_klein"] and naeher else aus


def _cache_maengel(art: str, ausgaben: dict, bedarf: dict[str, Bedarf]) -> list[str]:
    """Warum ein gefundener Eintrag **kein** Treffer ist. Leer heisst: brauchbar.

    Zwei Netze übereinander, und das ist Absicht:

    * ``_fehlende_ausgabedateien`` errät Dateifelder an der Endung. Es fängt auch, was
      keine Art deklariert hat — dafür fängt es nur, was als nicht-leerer Text dasteht.
    * ``BEDARF`` zählt die Felder auf. Es fängt genau das, wo das erste Netz reisst: ein
      **leeres** Pflichtfeld. In Sitzung 07 war das ``depth_png = None`` — der Eintrag
      galt als Treffer, die teure Stufe wurde nie wieder gerechnet, und die Kette
      scheiterte für immer eine Stufe später mit einer Meldung, die auf den falschen
      Knoten zeigte.

    Ein Netz allein wäre kürzer; das zweite kostet drei Zeilen und hat den bisher
    teuersten Fehler dieses Projekts gefangen.
    """
    fehlende = _fehlende_ausgabedateien(ausgaben)
    maengel = [f"Datei zum Feld {feld!r} fehlt." for feld in fehlende]
    eigen = bedarf.get(art)
    if eigen is not None:
        # Doppelmeldungen werden in Kauf genommen: Bei einer fehlenden Datei sagen beide
        # Netze dasselbe. Das ist der Preis dafür, dass keines vom anderen abhängt.
        maengel.extend(eigen.maengel(ausgaben))
    # DIE KUGEL-NOTLOESUNG IST KEIN TREFFER (13.10.2026, Entscheid 79). Ihr Schluessel ist
    # derselbe, den ein Netz-Lauf haette, sobald die Splat-Bruecke eingerichtet ist (im
    # Knoten steht der Splat, nicht der Weg) — und ein alter Eintrag lieferte dann weiter das
    # Konfetti. Darum wird sie nie als Treffer gehalten: Solange die Bruecke fehlt, rechnet
    # ein Splat-Lauf jedes Mal neu; das kostet Blender-Zeit und ist gewollt.
    if art == ART_MULTIPASS:
        block = ausgaben.get("kontext")
        if isinstance(block, dict) and block.get("quelle") == kontext_netz.QUELLE_SPLAT:
            maengel.append("Umgebung als Kugeln (Notloesung) gezeichnet — kein Treffer, "
                           "damit die Splat-Bruecke greift, sobald sie eingerichtet ist.")
        # DER WEG DER UMGEBUNG IST NICHT IM SCHLUESSEL (Entscheid 81, 13.10.2026): Der Knoten
        # kennt den Splat, nicht ob sein Netz aus RealityScan oder vom offenen Weg kam. Ein
        # Netz des offenen Wegs bliebe nach dem Einschalten von RealityScan sonst ein Treffer
        # — und umgekehrt eines aus RealityScan nach dem Ausschalten. Ein Eintrag ohne
        # `kontext_weg`, aber mit Netz (von vor dieser Regel), zaehlt wie einer ohne Versuch.
        if isinstance(block, dict) and block.get("quelle") == kontext_netz.QUELLE_NETZ:
            weg = ausgaben.get("kontext_weg")
            grund = realityscan.treffer_maengel(weg if isinstance(weg, dict) else {})
            if grund:
                maengel.append(grund)
    return maengel


def _knoteneintrag(
    art: str, status: str, *, aus_cache: bool, dauer_s: float,
    dauer_s_original: float | None = None, hash: str | None = None,
    arbeits_dir: str | None = None, ausgaben: dict | None = None,
    error: str | None = None, grund: str | None = None,
    cache_fehler: str | None = None,
) -> dict:
    """Ein Knotenergebnis in immer derselben Gestalt.

    Alle Felder immer, auch wenn sie leer sind — wer einen Lauf auswertet, soll nicht bei
    jedem Zugriff ``.get`` mit Vorgabewert schreiben müssen, und ein fehlendes Feld soll
    nicht wie ein anderer Fall aussehen als ein leeres.

    Zu den zwei Dauern: ``dauer_s`` ist die Zeit, die **dieser Lauf** an diesem Knoten
    verbracht hat (bei einem Cache-Treffer nahe null). ``dauer_s_original`` ist die Zeit,
    die die gespeicherte Rechnung gekostet hat. Erst die zweite Zahl macht sichtbar, was
    der Zwischenspeicher wert ist; die erste allein sagte nur, dass es schnell ging.
    """
    return {
        "art": art,
        "status": status,
        "aus_cache": aus_cache,
        "dauer_s": round(float(dauer_s), 4),
        "dauer_s_original": (None if dauer_s_original is None
                             else round(float(dauer_s_original), 4)),
        "hash": hash,
        "arbeits_dir": arbeits_dir,
        "ausgaben": ausgaben if ausgaben is not None else {},
        "error": error,
        "grund": grund,
        "cache_fehler": cache_fehler,
    }


def pruefe_kette(graph: Graph, *, bedarf: dict[str, Bedarf] | None = None) -> list[dict]:
    """Einen Ketten-Graphen prüfen, **ohne ihn auszuführen**.

    Das Gegenstück zu KosmoOrbits ``pipelineReadiness`` für den inneren Graphen (siehe
    ``BEDARF``). Gemeldet wird, was sich vor dem Rechnen sagen lässt: ein Knoten, dem ein
    Eingang fehlt, und eine Kante, die das erwartete Feld nicht trägt.

    Args:
        graph: der zu prüfende Graph, üblicherweise aus ``baue_kette``.
        bedarf: Knotenart → ``Bedarf``. ``None`` nimmt ``BEDARF``.

    Returns:
        Liste von Befunden ``{knoten, art, befund, schwere, detail}``. **Leer heisst
        verdrahtet.** Die Gestalt ist dieselbe wie bei
        ``mcp_schemas.pruefe_verdrahtbarkeit``, damit beide Ebenen gleich gelesen werden.

    Der Nutzen liegt in der Reihenfolge, nicht im Befund: Ein von Hand geschriebener oder
    aus JSON gelesener Graph soll seine Verdrahtungsfehler melden, bevor Blender startet
    — nicht nach der teuersten Stufe.
    """
    return pruefe_bedarf(graph, BEDARF if bedarf is None else bedarf)


# --------------------------------------------------------------------------------------
# Die zweite Schicht: welches Bild steht worauf — und welches Urteil gehoert wem
# --------------------------------------------------------------------------------------
#
# OWNER-ENTSCHEID 19.09.2026. Ein Layer-2-Bild traegt kein eigenes Geometrie-Urteil, wohl
# aber das seiner Basis. Das ist mehr, als ein einzelner Knoten wissen kann, und darum
# steht es hier und nicht in einer Ausfuehrerfunktion:
#
# * Ein Knoten sieht seine Vorgaenger. Das Urteil ueber sein Ausgangsbild faellt aber ein
#   QA-Knoten im NEBENZWEIG — der haengt am selben Render, nicht an ihm. Ein Knoten kann
#   es also gar nicht wissen, und was er nicht wissen kann, soll er nicht behaupten.
# * Ein Urteil aus dem Zwischenspeicher waere ein Urteil aus einem ANDEREN LAUF. Der Hash
#   eines Nachrenders enthaelt die Parameter der QA nicht; ein mitgespeichertes Basisurteil
#   ueberdauerte damit eine geaenderte Schwelle, ohne dass es jemandem auffiele. Deshalb
#   wird der Basis-Block NIE mitgespeichert, sondern nach jedem Lauf frisch gelesen.
#
# Gelesen wird aus dem Graphen und aus den Ergebnissen desselben Laufs — nie aus einer
# Angabe des Aufrufers. Eine erklaerte Basis waere eine Behauptung, die kein Lauf
# widerlegen kann.


def _ist_bildart(art: str) -> bool:
    """Bringt diese Knotenart ein Bild hervor? Nur solche Knoten haben eine Schicht."""
    return art in (ART_RENDER, ART_BILDQUELLE, ART_NACHRENDER)


def _ausgaben_von(knoten_ergebnisse: dict, kid: str) -> dict:
    """Die Ausgaben eines Knotens aus einem Laufergebnis — leer, wenn es sie nicht gibt."""
    eintrag = knoten_ergebnisse.get(kid) or {}
    return eintrag.get("ausgaben") or {}


def schicht_von(art: str, ausgaben: dict) -> str:
    """Welche Schicht ein Bildergebnis ist: :data:`SCHICHT_GEOMETRIE` oder
    :data:`SCHICHT_AI_IMAGING`.

    Zuerst wird gelesen, was der Knoten selbst gesagt hat (:data:`FELD_SCHICHT`). Der
    Rueckfall darunter ist kein Schoenheitsfehler, sondern der Grund, warum diese Funktion
    ueberhaupt eine ist: **Eintraege im Zwischenspeicher, die vor dem 19.09.2026 entstanden
    sind, tragen das Feld nicht.** Ohne Rueckfall sagte ein Cache-Treffer «keine Schicht»,
    und ein bearbeitetes Bild saehe nach einem Neustart aus wie ein gerechnetes.

    Der Rueckfall liest denselben Sachverhalt aus dem, was es damals schon gab: die
    Bildquelle ist immer Stufe zwei, und sonst entscheidet der Handeingriff.
    """
    wert = ausgaben.get(FELD_SCHICHT)
    if wert in (SCHICHT_GEOMETRIE, SCHICHT_AI_IMAGING):
        return wert
    if art == ART_BILDQUELLE:
        return SCHICHT_AI_IMAGING
    return SCHICHT_AI_IMAGING if ausgaben.get(FELD_HANDEINGRIFF) else SCHICHT_GEOMETRIE


def _schicht_im_graphen(graph: Graph, knoten_ergebnisse: dict, kid: str,
                        memo: dict[str, str], pfad: frozenset = frozenset()) -> str:
    """Die Schicht eines Bildknotens — aus seinem Ergebnis, sonst **aus dem Graphen**.

    Warum es beide Wege braucht: Nach einem Lauf steht die Schicht im Knotenergebnis, und
    das ist die verlaesslichste Quelle — sie kommt von der Stufe selbst. Vorher (und bei
    einem Eintrag aus der Zeit vor dem 19.09.2026) steht sie dort nicht, und dann ist sie
    trotzdem bestimmt: Eine Bildquelle ist **immer** Stufe zwei, und ein Nachrender ist,
    was sein Bildeingang ist. Ein Graph kann seine Schichten also nennen, bevor er
    gerechnet hat — derselbe Unterschied zwischen Bau und Lauf wie ueberall hier.

    ``pfad`` schuetzt gegen einen von Hand gebauten Graphen mit Kreis; ``memo`` spart die
    Wiederholung, wenn acht Varianten auf derselben Kette stehen.
    """
    if kid in memo:
        return memo[kid]
    knoten = graph.knoten[kid]
    ausgaben = _ausgaben_von(knoten_ergebnisse, kid)
    if (ausgaben.get(FELD_SCHICHT) in (SCHICHT_GEOMETRIE, SCHICHT_AI_IMAGING)
            or FELD_HANDEINGRIFF in ausgaben):
        wert = schicht_von(knoten.art, ausgaben)
    elif knoten.art == ART_BILDQUELLE:
        wert = SCHICHT_AI_IMAGING
    elif (knoten.art == ART_NACHRENDER and len(knoten.eingaenge) >= 2
          and knoten.eingaenge[1] in graph.knoten
          and _ist_bildart(graph.knoten[knoten.eingaenge[1]].art)
          and knoten.eingaenge[1] not in pfad):
        wert = _schicht_im_graphen(graph, knoten_ergebnisse, knoten.eingaenge[1],
                                   memo, pfad | {kid})
    else:
        wert = schicht_von(knoten.art, ausgaben)
    memo[kid] = wert
    return wert


def _basisblock(*, knoten=None, bild=None, bestanden=None, urteil_von=None,
                herkunft: str = "", grund: str = "") -> dict:
    """Ein Basis-Block in immer derselben Gestalt — alle Felder immer, auch die leeren.

    Dieselbe Linie wie ``_knoteneintrag``: Ein fehlendes Feld soll nicht wie ein anderer
    Fall aussehen als ein leeres. Und der Schluessel fuer das Urteil heisst
    :data:`BASIS_BESTANDEN` und nicht ``bestanden`` — wer den Block versehentlich flach
    zieht, soll kein zweites ``bestanden`` bekommen, das neben dem eigenen steht.
    """
    return {
        BASIS_KNOTEN: knoten,
        BASIS_BILD: bild,
        BASIS_BESTANDEN: bestanden,
        BASIS_URTEIL_VON: urteil_von,
        BASIS_HERKUNFT: herkunft,
        BASIS_GRUND: grund,
    }


def _basis_ueber_bildkette(graph: Graph, knoten_ergebnisse: dict, kid: str,
                           memo: dict[str, str]) -> str | None:
    """Rueckwaerts durch die Bildeingaenge, bis ein Layer-1-Bild kommt. ``None``: keines.

    **Warum die ERSTE Basis gilt und nicht die jeweils vorige** — Layer 2 auf Layer 2 auf
    Layer 2: Die vorige Runde ist selbst Layer 2 und hat darum gar kein eigenes
    Geometrie-Urteil. Wer sie als Basis naehme, reichte ein Urteil weiter, das sie selbst
    nur geerbt hat: Hoerensagen zweiter Ordnung, und mit jeder Runde eine Quelle weiter
    weg. Gemessen wurde genau einmal — an dem letzten Bild, das noch aus dem Modell kam.
    Das ist die Basis, und sie bleibt es, solange weitergerechnet wird.

    Slot 1 ist der Bildeingang des Nachrenders (Slot 0 ist die Tiefenkarte). Die
    Besuchtmenge schuetzt gegen einen von Hand gebauten Graphen mit Kreis: ``fuehre_aus``
    haette so einen zwar schon zurueckgewiesen, aber diese Funktion laeuft auch allein.
    """
    aktuell = kid
    gesehen = {kid}
    while True:
        knoten = graph.knoten.get(aktuell)
        if knoten is None or knoten.art != ART_NACHRENDER or len(knoten.eingaenge) < 2:
            return None
        vor = knoten.eingaenge[1]
        if vor in gesehen or vor not in graph.knoten:
            return None
        gesehen.add(vor)
        art = graph.knoten[vor].art
        if not _ist_bildart(art):
            return None
        if _schicht_im_graphen(graph, knoten_ergebnisse, vor, memo) == SCHICHT_GEOMETRIE:
            return vor
        aktuell = vor


def _geometriequelle(graph: Graph, kid: str) -> str | None:
    """Der Knoten an Slot 0 eines Bildknotens — die Stufe, aus der seine Tiefenkarte kommt."""
    knoten = graph.knoten.get(kid)
    if knoten is None or not knoten.eingaenge:
        return None
    return knoten.eingaenge[0]


def _basis_ueber_geometrie(graph: Graph, knoten_ergebnisse: dict, kid: str,
                           memo: dict[str, str]) -> tuple[str | None, str]:
    """Das Layer-1-Bild, das auf **derselben Geometrie** steht. ``(knoten|None, grund)``.

    Der zweite Weg, und der haeufigere: Wer ein Bild oeffnet, hineinzeichnet und speichert,
    bringt es als ``bildquelle`` zurueck — **von der Platte**, ohne Kante zum Render, aus
    dem es entstanden ist. Die Bildkette reisst an dieser Stelle, und zwar unvermeidlich:
    Was ein Mensch zwischen zwei Laeufen tut, steht in keinem Graphen.

    Was **nicht** reisst, ist die Geometrie. Der Nachrender haengt an Slot 0 an derselben
    Multipass-Stufe wie der Render, dessen Bild geprueft wurde. Ueber die gilt die Aussage,
    um die es geht: *die Geometrie unter diesem Bild ist geprueft.*

    **Und genau so weit geht sie auch.** Dass die Zeichnung aus jenem Render stammt, ist
    hier NICHT bewiesen — beweisbar ist, dass beide auf derselben Tiefenkarte stehen.
    Darum traegt der Block seine :data:`BASIS_HERKUNFT` mit: Wer ihn liest, sieht, worauf
    die Zuordnung beruht, und kann sie bestreiten.

    Mehrdeutig heisst ``None``: Stehen zwei Layer-1-Bilder auf derselben Geometrie, waere
    jede Wahl geraten. Ein geratenes Urteil ist schlimmer als keines.
    """
    quelle = _geometriequelle(graph, kid)
    if quelle is None:
        return None, ("Dieses Bild haengt an keiner Geometriestufe — es gibt nichts, "
                      "worueber sich eine gemeinsame Basis bestimmen liesse.")
    kandidaten = [
        k for k in sorted(graph.knoten)
        if k != kid and _ist_bildart(graph.knoten[k].art)
        and _geometriequelle(graph, k) == quelle
        and _schicht_im_graphen(graph, knoten_ergebnisse, k, memo) == SCHICHT_GEOMETRIE
    ]
    if not kandidaten:
        return None, (f"Auf der Geometrie {quelle!r} steht in diesem Graphen kein "
                      f"Layer-1-Bild — es gibt keine geprueft Basis, auf die sich dieses "
                      f"Bild berufen koennte.")
    if len(kandidaten) > 1:
        return None, (f"Auf der Geometrie {quelle!r} stehen mehrere Layer-1-Bilder "
                      f"({', '.join(kandidaten)}). Welches die Basis ist, waere geraten — "
                      f"und ein geratenes Urteil ist schlimmer als keines.")
    return kandidaten[0], ""


def _urteil_ueber(graph: Graph, knoten_ergebnisse: dict,
                  basis_id: str) -> tuple[object, str | None, str]:
    """Das Geometrie-Urteil ueber ein Layer-1-Bild. ``(bestanden, qa_knoten, grund)``.

    Gesucht wird der QA-Knoten, dessen **Ist-Eingang** (Slot 1) genau dieses Bild ist.
    ``bestanden`` kommt unveraendert aus dessen Ausgaben: ``True``, ``False`` oder
    ``None`` — und ``None`` heisst hier wie ueberall NICHT GEMESSEN, nicht
    durchgefallen.

    **Ein durchgefallenes Basisurteil wird ausdruecklich weitergereicht.** Es ist die
    unangenehmste Auskunft dieses Blocks und die wichtigste: Wer acht Varianten auf einer
    Geometrie rechnet, die die Pruefung nicht bestanden hat, soll das an jeder der acht
    sehen.
    """
    qas = [k for k in sorted(graph.knoten)
           if graph.knoten[k].art == ART_QA
           and len(graph.knoten[k].eingaenge) >= 2
           and graph.knoten[k].eingaenge[1] == basis_id]
    if not qas:
        return None, None, ("Zu diesem Bild gibt es in diesem Graphen keine "
                            "Geometrie-Pruefung. Das Urteil der Basis ist damit NICHT "
                            "GEMESSEN — weder bestanden noch durchgefallen.")

    urteile = []
    for k in qas:
        eintrag = knoten_ergebnisse.get(k) or {}
        if eintrag.get("status", STATUS_OK) != STATUS_OK:
            continue
        ausgaben = eintrag.get("ausgaben") or {}
        if "bestanden" not in ausgaben:
            continue
        urteile.append((k, ausgaben["bestanden"]))
    if not urteile:
        return None, None, (f"Die Pruefung {', '.join(qas)} hat in diesem Lauf kein "
                            f"Urteil geliefert (nicht gelaufen, uebersprungen oder "
                            f"gescheitert). NICHT GEMESSEN.")
    werte = {w for _, w in urteile}
    if len(werte) > 1:
        return None, None, (f"Mehrere Pruefungen urteilen ueber dasselbe Bild und "
                            f"widersprechen sich ({', '.join(k for k, _ in urteile)}). "
                            f"Ein Urteil auszuwaehlen hiesse, das andere zu verschweigen.")
    qa_id, bestanden = urteile[0]
    if bestanden is None:
        return None, qa_id, (f"Die Pruefung {qa_id!r} lief, hat aber kein Urteil "
                             f"gefaellt. NICHT GEMESSEN.")
    return bestanden, qa_id, ""


def schichtbefund(graph: Graph, knoten_ergebnisse: dict | None = None) -> dict[str, dict]:
    """Je Knoten-ID die Felder zur **zweiten Schicht** — zum Nachtragen an die Ausgaben.

    Args:
        graph: der gelaufene (oder nur gebaute) Graph.
        knoten_ergebnisse: die Auswertung je Knoten-ID aus ``fuehre_aus`` (``ergebnis
            ["knoten"]``). ``None`` heisst: nur den Graphen ansehen. Dann steht die
            Schicht schon fest, das Urteil der Basis aber noch nicht — es gibt es erst,
            wenn gerechnet wurde.

    Returns:
        ``{knoten_id: felder}``. Bildknoten bekommen :data:`FELD_SCHICHT` und
        :data:`FELD_BASIS`, QA-Knoten ``beurteilte_schicht`` und :data:`FELD_BASIS`.
        :data:`FELD_BASIS` ist ``None`` fuer ein Layer-1-Bild — **es ist die Basis und hat
        keine unter sich.**

    **Was diese Funktion nie tut: das Feld ``bestanden`` anfassen.** Sie legt daneben,
    nie darueber. Das eigene Urteil eines Knotens bleibt, was sein Ausfuehrer gesagt hat;
    das fremde steht im Block und heisst dort anders.
    """
    ergebnisse = knoten_ergebnisse or {}
    nachtrag: dict[str, dict] = {}
    basen: dict[str, dict | None] = {}
    memo: dict[str, str] = {}

    for kid in sorted(graph.knoten):
        art = graph.knoten[kid].art
        if not _ist_bildart(art):
            continue
        schicht = _schicht_im_graphen(graph, ergebnisse, kid, memo)
        if schicht == SCHICHT_GEOMETRIE:
            # LAYER 1 BEKOMMT KEINEN BASIS-BLOCK, und das ist die Aussage und kein Loch:
            # Er ist selbst die Basis. Ein Block mit lauter None saehe aus wie «Basis
            # vorhanden, nichts gemessen» — etwas ganz anderes.
            basen[kid] = None
            nachtrag[kid] = {FELD_SCHICHT: schicht, FELD_BASIS: None}
            continue

        basis_id = _basis_ueber_bildkette(graph, ergebnisse, kid, memo)
        herkunft, grund = HERKUNFT_BILDKETTE, ""
        if basis_id is None:
            basis_id, grund = _basis_ueber_geometrie(graph, ergebnisse, kid, memo)
            herkunft = HERKUNFT_GEOMETRIE if basis_id is not None else ""

        if basis_id is None:
            block = _basisblock(grund=grund)
        else:
            bestanden, qa_id, urteilsgrund = _urteil_ueber(graph, ergebnisse, basis_id)
            block = _basisblock(
                knoten=basis_id,
                bild=_ausgaben_von(ergebnisse, basis_id).get("bild_png"),
                bestanden=bestanden, urteil_von=qa_id,
                herkunft=herkunft, grund=urteilsgrund)
        basen[kid] = block
        nachtrag[kid] = {FELD_SCHICHT: schicht, FELD_BASIS: block}

    for kid in sorted(graph.knoten):
        knoten = graph.knoten[kid]
        if knoten.art != ART_QA or len(knoten.eingaenge) < 2:
            continue
        beurteilt = knoten.eingaenge[1]
        if beurteilt not in graph.knoten or not _ist_bildart(graph.knoten[beurteilt].art):
            continue
        # DIE BASIS DES URTEILS IST DIE BASIS DES BEURTEILTEN BILDES — der Pruefer erbt
        # sie, er bestimmt sie nicht. Und sein eigenes `bestanden` bleibt unberuehrt:
        # Beide Urteile stehen nebeneinander, unter verschiedenen Namen.
        nachtrag[kid] = {
            "beurteilte_schicht": _schicht_im_graphen(graph, ergebnisse, beurteilt, memo),
            FELD_BASIS: basen.get(beurteilt),
        }
    return nachtrag


def fuehre_aus(
    graph: Graph,
    *,
    cache: ArtefaktCache | None = None,
    ausfuehrer: dict[str, Callable[..., dict]] | None = None,
    out_dir: str | Path | None = None,
    bedarf: dict[str, Bedarf] | None = None,
    pruefe_verdrahtung: bool = False,
    melder: Callable[[dict], None] | None = None,
    abbrechen: Callable[[], bool] | None = None,
    mappe: str | Path | None = None,
) -> dict:
    """Einen Ketten-Graphen abarbeiten: topologisch, zwischengespeichert, skip-on-error.

    Args:
        graph: Der Graph, üblicherweise aus ``baue_kette``.
        cache: Zwischenspeicher. ``None`` heisst: kein Speichern und kein Nachsehen —
            jede Stufe rechnet. Sinnvoll für einen Lauf, dessen Ergebnis niemand
            wiederverwenden wird, und für Tests, die genau das prüfen wollen.
        ausfuehrer: Knotenart → Funktion. ``None`` nimmt ``AUSFUEHRER``. Die Tabelle
            **ersetzt** die Vorgabe, sie ergänzt sie nicht: Wer nur eine Stufe austauschen
            will, schreibt ``{**kette.AUSFUEHRER, "render": attrappe}`` und sieht dabei,
            was er sonst noch ruft. Eine stille Ergänzung hiesse, dass ein Test, der eine
            Attrappe vergisst, unbemerkt Blender startet.
        out_dir: Wurzel der Arbeitsverzeichnisse. Vorgabe ``standard_out_dir()``.
        mappe: Liegt ``out_dir`` in einer Mappe, diese: Vor jedem Schritt wird geprüft, dass sein
            Ordner nicht aus ihr hinauszeigt (A1586).
        bedarf: Knotenart → ``Bedarf``. ``None`` nimmt ``BEDARF``. Daran hängt, welche
            Felder ein Cache-Eintrag zusagen muss, um als Treffer zu gelten. Eine Art
            ohne Eintrag wird nicht geprüft — dann greift nur die Endungs-Heuristik
            (``_fehlende_ausgabedateien``), wie vor Sitzung 07.
        melder: ``(ereignis: dict) -> None``, gerufen **vor** und **nach** jedem Knoten.
            ``None`` heisst: niemand sieht zu, und es wird nichts gerufen.

            **Wozu es das gibt** (21.09.2026): Ein Lauf über den Graphen dauert Minuten
            und meldete bis dahin *gar nichts*, bis er fertig war. Von aussen sieht ein
            rechnender Lauf dann genauso aus wie ein hängender.

                *Ein Fortschritt, den niemand sieht, sieht aus wie ein Absturz.*

            Die Ereignisse tragen ``art`` (``knoten_beginnt`` / ``knoten_fertig``),
            ``knoten``, ``knotenart``, ``nummer``, ``von`` — und beim Ende zusätzlich
            ``status``, ``aus_cache`` und ``dauer_s``.

            **Ein Fehler im Melder reisst den Lauf nicht mit.** Er wird geschluckt und
            beim nächsten Ereignis wieder versucht: *Ein Rückruf, der die Rechnung
            mitreisst, ist teurer als gar keiner* — die GPU-Zeit ist schon bezahlt.
        abbrechen: ``() -> bool``, gefragt **vor jedem Knoten** — auch vor einem, der
            aus dem Zwischenspeicher käme. Sagt sie einmal ``True``, läuft **kein** Knoten
            mehr; alle übrigen stehen mit ``status='abgebrochen'`` im Ergebnis, und die
            Frage wird nicht erneut gestellt. ``None`` heisst: niemand kann anhalten.

            **Wozu es das gibt** (Entscheid 31, 22.09.2026: «Abbrechen — jetzt mitbauen,
            auch im Kern; Fertiges bleibt»). Ein Knoten, der schon rechnet, wird **nicht**
            unterbrochen: Die Frage steht zwischen den Knoten, nicht in ihnen. Was fertig
            ist, bleibt, wie es ist — im Ergebnis und im Zwischenspeicher, denn abgelegt
            wird dort gleich nach jedem Knoten.

            **Ein Fehler in der Frage hält nichts an.** Er wird geschluckt, der Lauf geht
            weiter, und der Satz steht unter ``abbruchfrage_fehler`` im Ergebnis. Dieselbe
            Abwägung wie beim Melder — und die Folge ist benannt statt still: Wer
            angehalten hat und dessen Frage scheitert, sieht hier, warum weitergerechnet
            wurde.
        pruefe_verdrahtung: ``True`` prüft den Graphen **vor dem ersten Knoten** gegen
            ``bedarf`` und bricht bei einem ``error``-Befund ab. Vorgabe ``False``, weil
            ein Graph mit unbekannten Knotenarten (Attrappen, Versuche) weiterhin laufen
            können soll; wer eine echte Kette rechnet, schaltet es ein und zahlt den
            Verdrahtungsfehler nicht mit GPU-Zeit.

    Returns:
        ``{status, reihenfolge, knoten, dauer_s, out_dir, gerechnet, cache_treffer,
        uebersprungen, gescheitert, error, abgebrochen, abbruchfrage_fehler}``.

        ``status`` ist ``"abgebrochen"`` (:data:`STATUS_ABGEBROCHEN`), sobald ein Knoten
        wegen der Abbruchfrage nicht lief — auch wenn davor einer gescheitert ist; die
        Gescheiterten stehen weiterhin unter ``gescheitert``. ``abgebrochen`` ist die
        Liste der nicht gelaufenen Knoten in Rechenreihenfolge (leer: nicht angehalten).

        ``knoten`` ist die Auswertung je Knoten-ID, jeweils mit ``status``, ``aus_cache``,
        ``dauer_s``, ``dauer_s_original``, ``hash``, ``arbeits_dir``, ``ausgaben``,
        ``error``, ``grund`` und ``cache_fehler``.

    Raises:
        KettenError: ``graph`` ist kein Graph, oder für eine vorkommende Knotenart gibt
            es keine Ausführerfunktion. Beides wird **vor** dem ersten Knoten geprüft:
            Eine halb gelaufene Kette, die in der Mitte an einer fehlenden Zuordnung
            hängenbleibt, hinterlässt Dateien, die zu nichts gehören.
        ZyklusError: der Graph hat keine Rechenreihenfolge (aus ``graph.py``).

    Der Ablauf, und warum er so ist
    -------------------------------
    1. **Reihenfolge** aus ``topologische_reihenfolge`` — bei Gleichrang immer die
       kleinste ID zuerst, damit zwei Läufe dasselbe Protokoll ergeben.
    2. **Hash** aus Parametern, Vorgänger-Hashes und Dateiinhalten. Der Hash ist der
       Cache-Schlüssel *und* der Name des Arbeitsverzeichnisses.
    3. **Nachsehen** im Cache. Treffer heisst: Die Ausführerfunktion wird **gar nicht
       gerufen**. Das ist der ganze Nutzen — nicht „schneller", sondern „nicht".
    4. **Rechnen**, wenn kein Treffer. Gelingt es, wandert das Ergebnis in den Cache.
    5. **Überspringen** aller Nachfolger eines gescheiterten Knotens
       (``graph.nachfolger_transitiv``). Mit halben Eingaben weiterzurechnen erzeugt im
       besten Fall Zeitverlust und im schlechtesten ein plausibel aussehendes Bild auf
       falscher Grundlage.

    **Gescheitertes wird nicht gespeichert.** Ein Fehlschlag sagt meist etwas über die
    Umgebung (Blender fehlt, GPU belegt, Datei weg) und nicht über die Rechnung. Ihn zu
    speichern hiesse, ein behobenes Problem beim nächsten Lauf aus dem Cache erneut zu
    melden — der Cache würde zum Gedächtnis für Pannen.
    """
    if not isinstance(graph, Graph):
        raise KettenError(
            f"fuehre_aus erwartet einen Graph, bekam {type(graph).__name__}. Ein dict "
            f"wird über Graph.from_dict gelesen."
        )
    tabelle = dict(AUSFUEHRER if ausfuehrer is None else ausfuehrer)
    tabelle_bedarf = dict(BEDARF if bedarf is None else bedarf)
    wurzel = Path(out_dir) if out_dir is not None else standard_out_dir()

    if pruefe_verdrahtung:
        # Vor der Reihenfolge: Auch ein Graph mit Kreis soll seine Verdrahtungsfehler
        # nennen, statt sie hinter dem Kreis verschwinden zu lassen.
        schwer = [b for b in pruefe_bedarf(graph, tabelle_bedarf) if b["schwere"] == "error"]
        if schwer:
            raise KettenError(
                "Der Graph ist nicht verdrahtet: "
                + "; ".join(f"{b['knoten']}: {b['detail']}" for b in schwer)
            )

    reihenfolge = graph.topologische_reihenfolge()

    ohne_ausfuehrer = sorted({graph.knoten[kid].art for kid in reihenfolge} - set(tabelle))
    if ohne_ausfuehrer:
        raise KettenError(
            f"Für die Knotenart(en) {ohne_ausfuehrer} gibt es keine Ausführerfunktion. "
            f"Bekannt: {sorted(tabelle)}. Die Zuordnung Art → Code liegt bewusst "
            f"ausserhalb von graph.py; fehlt sie, ist der Graph nicht ausführbar."
        )

    knoten_ergebnisse: dict[str, dict] = {}
    hashes: dict[str, str] = {}
    uebersprungen: dict[str, str] = {}      # Knoten-ID → Grund
    gescheitert: list[str] = []
    modell_hinweis: str | None = None
    abgebrochen: list[str] = []
    abbruchfrage_fehler: str | None = None
    beginn_gesamt = time.perf_counter()

    def _melde(ereignis: dict) -> None:
        """Den Melder rufen — und **niemals** daran scheitern. Siehe Docstring."""
        if melder is None:
            return
        try:
            melder(ereignis)
        except Exception:                          # noqa: BLE001 — Absicht, siehe oben
            pass

    for nummer, kid in enumerate(reihenfolge, start=1):
        knoten = graph.knoten[kid]

        # DIE ABBRUCHFRAGE, VOR JEDEM KNOTEN (Entscheid 31). Einmal «ja» gilt fuer den
        # Rest des Laufs: Wer angehalten hat, will nicht, dass der naechste Knoten doch
        # noch anlaeuft, weil die Frage beim zweiten Mal anders ausfaellt.
        if abbrechen is not None and not abgebrochen:
            try:
                angehalten = bool(abbrechen())
            except Exception as fehler:            # noqa: BLE001 — siehe Docstring
                angehalten = False
                if abbruchfrage_fehler is None:
                    abbruchfrage_fehler = f"{type(fehler).__name__}: {fehler}"
            if angehalten:
                abgebrochen.append(kid)
        elif abgebrochen:
            abgebrochen.append(kid)

        # EIN KNOTEN, DER NICHT BEGINNT, MELDET KEINEN BEGINN. Sein Ende meldet er doch
        # (unten, `finally`), mit `status='abgebrochen'` — sonst stuende er in einer
        # Anzeige als nie erwaehnt da, und «angehalten» saehe aus wie «vergessen».
        if not (abgebrochen and abgebrochen[-1] == kid):
            _melde({"art": "knoten_beginnt", "knoten": kid, "knotenart": knoten.art,
                    "nummer": nummer, "von": len(reihenfolge)})

        try:
            if abgebrochen and abgebrochen[-1] == kid:
                knoten_ergebnisse[kid] = _knoteneintrag(
                    knoten.art, STATUS_ABGEBROCHEN, aus_cache=False, dauer_s=0.0,
                    grund=("Der Lauf wurde angehalten, bevor dieser Knoten an der Reihe "
                           "war. Er lief nicht — weder gerechnet noch aus dem "
                           "Zwischenspeicher geholt."),
                )
                continue

            if kid in uebersprungen:
                knoten_ergebnisse[kid] = _knoteneintrag(
                    knoten.art, STATUS_UEBERSPRUNGEN, aus_cache=False, dauer_s=0.0,
                    grund=uebersprungen[kid],
                )
                continue

            vorgaenger = graph.vorgaenger(kid)
            eingaben = [knoten_ergebnisse[v]["ausgaben"] for v in vorgaenger]
            beginn = time.perf_counter()

            try:
                schluessel = _knoten_hash(knoten, [hashes[v] for v in vorgaenger])
            except GraphError as fehler:
                # Häufigster Fall: Die Eingabedatei gibt es nicht. Das ist ein Fehler dieses
                # Knotens und kein Grund, den ganzen Lauf abzubrechen — die Kette meldet ihn
                # wie jeden anderen und überspringt, was dahinter hängt.
                knoten_ergebnisse[kid] = _knoteneintrag(
                    knoten.art, STATUS_FEHLER, aus_cache=False,
                    dauer_s=time.perf_counter() - beginn,
                    error=f"Hash nicht bildbar: {fehler}",
                )
                gescheitert.append(kid)
                for nachfolger in graph.nachfolger_transitiv([kid]):
                    uebersprungen.setdefault(nachfolger, f"Vorgänger {kid!r} ist gescheitert.")
                continue

            # VOR DEM ZWISCHENSPEICHER (A1519): Sonst käme das Fremde von damals daraus.
            fremdes, hinweis = _fremdes_im_modell(knoten)
            modell_hinweis = modell_hinweis or hinweis
            if fremdes:
                knoten_ergebnisse[kid] = _knoteneintrag(
                    knoten.art, STATUS_ABGELEHNT, aus_cache=False,
                    dauer_s=time.perf_counter() - beginn, error=fremdes)
                gescheitert.append(kid)
                for nachfolger in graph.nachfolger_transitiv([kid]):
                    uebersprungen.setdefault(nachfolger, fremdes)
                continue

            hashes[kid] = schluessel
            arbeit = _arbeitsverzeichnis(wurzel, knoten.art, schluessel)

            # --- 1) Nachsehen ------------------------------------------------------------
            lese_fehler = None
            try:
                eintrag = cache.hole(schluessel) if cache is not None else None
            except GraphError as fehler:
                # Ein unlesbarer Eintrag ist ein Fund und kein Grund, den Lauf abzubrechen.
                # ``hole`` meldet ihn laut, weil dort niemand weiterrechnet; hier ist die
                # richtige Antwort dieselbe wie bei einem Fehltreffer — rechnen, und den
                # Grund ins Protokoll schreiben. Ein Stapellauf soll nicht an einer fremden
                # Datei im Cache-Ordner sterben.
                eintrag, lese_fehler = None, str(fehler)
            if eintrag is not None:
                gespeichert = eintrag.get("ausgaben") or {}
                maengel = _cache_maengel(knoten.art, gespeichert, tabelle_bedarf)
                if maengel:
                    # Treffer im Schlüssel, aber der Eintrag hält nicht, was er zusagt. Kein
                    # Treffer also — es wird gerechnet, und der Eintrag wird dabei überschrieben.
                    eintrag = None
                    lese_fehler = "Eintrag verworfen: " + " ".join(maengel)
                else:
                    knoten_ergebnisse[kid] = _knoteneintrag(
                        knoten.art, eintrag.get("status", STATUS_OK), aus_cache=True,
                        dauer_s=time.perf_counter() - beginn,
                        dauer_s_original=eintrag.get("dauer_s"),
                        hash=schluessel, arbeits_dir=str(arbeit), ausgaben=gespeichert,
                    )
                    continue

            # --- 2) Rechnen --------------------------------------------------------------
            try:
                if mappe is None:
                    arbeit.mkdir(parents=True, exist_ok=True)
                else:
                    from aiimaging import projekt                          # noqa: PLC0415
                    projekt.lege_arbeitsordner(mappe, arbeit)
                antwort = tabelle[knoten.art](knoten=knoten, eingaben=eingaben, out_dir=arbeit)
            except Exception as fehler:                  # noqa: BLE001 — bewusst breit
                # Bewusst jede Ausnahme: Was hinter einer Prozessgrenze passiert, ist nicht
                # vorhersagbar (SeamError, CUDA-OOM, kaputte EXR, ein Fehler im eigenen
                # Adapter). Ein Stapelabbruch mitten in einer Serie kostet die ganze Serie;
                # ein protokollierter Fehlschlag kostet einen Knoten. Dieselbe Abwägung wie
                # in ``render.rendere``.
                antwort = {"status": STATUS_FEHLER, "error": f"{type(fehler).__name__}: {fehler}"}

            dauer = time.perf_counter() - beginn

            if not isinstance(antwort, dict):
                antwort = {
                    "status": STATUS_FEHLER,
                    "error": (f"Ausführer für {knoten.art!r} lieferte {type(antwort).__name__}, "
                              f"erwartet ist ein dict mit den Ausgaben des Knotens."),
                }
            status = antwort.get("status", STATUS_OK)

            cache_fehler = lese_fehler
            if status == STATUS_OK and cache is not None:
                eigen = tabelle_bedarf.get(knoten.art)
                try:
                    cache.lege_ab(schluessel, {
                        "art": knoten.art, "status": status,
                        "ausgaben": antwort, "dauer_s": round(dauer, 4),
                    }, zusagen=() if eigen is None else eigen.zugesagte_dateien(antwort))
                except GraphError as fehler:
                    # Der Knoten hat gerechnet und ist gelungen — er wird nicht nachträglich
                    # für gescheitert erklärt, nur weil sein Ergebnis nicht speicherbar ist.
                    # Stillschweigend übergangen wird es aber auch nicht: Ohne diese Meldung
                    # sähe man nur, dass der Cache nie greift, und suchte an der falschen
                    # Stelle.
                    cache_fehler = str(fehler)

            knoten_ergebnisse[kid] = _knoteneintrag(
                knoten.art, status, aus_cache=False, dauer_s=dauer, dauer_s_original=dauer,
                hash=schluessel, arbeits_dir=str(arbeit), ausgaben=antwort,
                error=antwort.get("error"), cache_fehler=cache_fehler,
            )

            if status != STATUS_OK:
                gescheitert.append(kid)
                for nachfolger in graph.nachfolger_transitiv([kid]):
                    uebersprungen.setdefault(
                        nachfolger, f"Vorgänger {kid!r} endete mit status={status!r}.")

        finally:
            # NACH JEDEM KNOTEN, AUF JEDEM WEG. Der Rumpf verlaesst die Runde an
            # fuenf Stellen mit `continue`; ein Melden an jeder einzelnen haette
            # eine davon vergessen, und der Knoten, der nie fertig meldet, bleibt
            # in der Anzeige fuer immer am Rechnen.
            #
            #     *Ein Waechter an vier von fuenf Ausgaengen bewacht den fuenften
            #     nicht — und genau durch den geht der seltene Fall.*
            fertig = knoten_ergebnisse.get(kid) or {}
            _melde({"art": "knoten_fertig", "knoten": kid, "knotenart": knoten.art,
                    "nummer": nummer, "von": len(reihenfolge),
                    "status": fertig.get("status"),
                    "aus_cache": fertig.get("aus_cache"),
                    "dauer_s": fertig.get("dauer_s"),
                    **_hinweis_zum_standpunkt(knoten.art, fertig)})
    # --- 3) Die zweite Schicht nachtragen --------------------------------------------
    #
    # NACH dem Lauf und NICHT waehrend: Das Urteil ueber die Basis faellt ein QA-Knoten im
    # Nebenzweig, und ob der vor oder nach dem Nachrender an der Reihe war, entscheidet
    # die topologische Reihenfolge. Wer waehrend des Laufs nachtruege, bekaeme je nach
    # Sortierung einmal ein Urteil und einmal «nicht gemessen» — dieselbe Frage, zwei
    # Antworten. Hier ist alles gerechnet, und die Antwort haengt an nichts als am Graphen.
    #
    # NACH dem Ablegen im Zwischenspeicher und nicht davor: Der Basis-Block darf nicht
    # mitgespeichert werden (siehe ``schichtbefund``). Diese Reihenfolge ist der ganze
    # Schutz davor — ein Urteil aus einem anderen Lauf waere kein Urteil ueber diesen.
    #
    # ADDITIV, ausdruecklich: Es wird nur danebengelegt. Kein bestehendes Feld aendert
    # sich, und ``bestanden`` schon gar nicht.
    for kid, zusatz in schichtbefund(graph, knoten_ergebnisse).items():
        eintrag = knoten_ergebnisse.get(kid)
        if eintrag is None:
            continue
        eintrag["ausgaben"] = {**(eintrag["ausgaben"] or {}), **zusatz}

    treffer = sum(1 for e in knoten_ergebnisse.values() if e["aus_cache"])
    # ABGEBROCHENE ZAEHLEN NICHT ALS GERECHNET — sie liefen so wenig wie uebersprungene.
    gerechnet = sum(1 for e in knoten_ergebnisse.values()
                    if not e["aus_cache"]
                    and e["status"] not in (STATUS_UEBERSPRUNGEN, STATUS_ABGEBROCHEN))
    if abgebrochen:
        gesamtstatus = STATUS_ABGEBROCHEN
    else:
        gesamtstatus = STATUS_OK if not gescheitert else STATUS_FEHLER
    return {
        "status": gesamtstatus,
        "reihenfolge": reihenfolge,
        "knoten": knoten_ergebnisse,
        "dauer_s": round(time.perf_counter() - beginn_gesamt, 4),
        "out_dir": str(wurzel),
        "gerechnet": gerechnet,
        "cache_treffer": treffer,
        "uebersprungen": sorted(uebersprungen),
        "gescheitert": gescheitert,
        "error": None if not gescheitert else "; ".join(
            f"{kid}: {knoten_ergebnisse[kid]['error']}" for kid in gescheitert),
        "abgebrochen": list(abgebrochen),
        "abbruchfrage_fehler": abbruchfrage_fehler,
        "modell_hinweis": modell_hinweis,
    }


__all__ = [
    "HINWEIS_SKIZZE_NICHT_ANGEKOMMEN", "HINWEIS_SKIZZE_EIGENER_START", "skizzen_bildeingang",
    "ART_BILDQUELLE", "ART_GEOMETRIE", "ART_MULTIPASS", "ART_NACHRENDER", "ART_QA",
    "MESSSCHALTER",
    "standpunkt_widerspruch",
    "ART_RENDER",
    "AUSFUEHRER", "BEDARF", "EINGABEDATEIEN",
    "BASIS_BESTANDEN", "BASIS_BILD", "BASIS_GRUND", "BASIS_HERKUNFT", "BASIS_KNOTEN",
    "BASIS_URTEIL_VON", "HERKUNFT_BILDKETTE", "HERKUNFT_GEOMETRIE",
    "FELD_BASIS", "FELD_HANDEINGRIFF", "FELD_SCHICHT",
    "SCHICHT_AI_IMAGING", "SCHICHT_GEOMETRIE",
    "KNOTEN_BILDQUELLE", "KNOTEN_GEOMETRIE", "KNOTEN_MULTIPASS", "KNOTEN_NACHRENDER",
    "KNOTEN_QA", "KNOTEN_RENDER",
    "STATUS_ABGEBROCHEN", "STATUS_ABGELEHNT", "STATUS_FEHLER", "STATUS_OK",
    "STATUS_UEBERSPRUNGEN",
    "KettenError",
    "baue_kette", "bildeingang_lage", "fuehre_aus", "haenge_nachrender_an",
    "mit_raeumen", "nachrender_ausfuehrer", "pruefe_kette", "qa_ausfuehrer",
    "render_ausfuehrer", "satz_nicht_geprueft",
    "schicht_von", "schichtbefund", "standard_out_dir",
]
