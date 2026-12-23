"""BAUWERKSMASKE — welche Bildpunkte das Bauwerk tragen, und welche nur den Boden.

Warum es dieses Modul gibt (HomeStation-Messung, 21.08.2026)
------------------------------------------------------------
Die Geometrie-QA dieses Projekts war **stumpf**, und der Grund war weder die Metrik noch
die Schwelle, sondern der Bildausschnitt: Sie rechnete über das **ganze** Bild. In einer
Szene mit 59,8 % Bodenanteil verglich sie damit im Wesentlichen zwei Bodenrampen
miteinander — die Soll-Karte einer Bodenszene ist eine glatte Rampe von unten nach oben,
und ein monokularer Tiefenschätzer legt in jede strukturlose Fläche genau so eine Rampe.
Zwei Rampen korrelieren, gleichgültig was dazwischen steht.

Was das gekostet hat, steht in ``docs/MASKE_2026-08-21.md`` und ist gemessen, nicht
vermutet:

* **Weisses Rauschen** — ein Bild ohne jede Geometrie — erreichte auf jener Szene den
  Score **0.72**. Der Anker, gegen den ein echtes Bild sich abheben muss, lag damit fast
  auf der Höhe des Urteils.
* Die Reihe über wachsenden Versatz war **nicht monoton**: 4 m Versatz stand besser da
  als 2 m. Was in der Mitte ein Minimum hat, misst keinen Abstand.

Rechnet man dieselbe Rangkorrelation **nur über die Punkte, an denen das Bauwerk steht**,
kippt das Bild:

* Die Reihe wird **streng monoton** — jeder Meter Versatz kostet, keiner bringt.
* Der Abstand zum Rauschen ist eindeutig (4 m bei ρ = −0.739, Rauschen bei −0.521).
* Und, ungefragt: Die Kurven **zweier ganz verschiedener Szenen** (29 % und 59,8 %
  Bodenanteil) fallen mit höchstens **0.005** Abstand zusammen — ohne jede Normierung.

Daraus folgt der Satz, der dieses Modul begründet: **Die Szenenabhängigkeit war nie eine
Eigenschaft der Metrik. Sie war der Boden.**

Woher die Maske kommt — und warum sie nichts kostet
----------------------------------------------------
Naheliegend wäre eine zweite Blender-Aufnahme nur des Bauwerks. Sie wurde gemessen, und
sie ist **überflüssig**: Der Multipass schreibt ohnehin einen **Material-ID-Pass**
(``material_id.png``), in dem jedes Material eine eigene flache Farbe trägt, samt einer
Tabelle im Blender-Report. Bauwerk = alles ausser Hintergrund und Gelände. Die beiden
Wege liefern nicht bloss gleich viele, sondern **dieselben** Punkte::

    aus zweiter Aufnahme : 44604
    aus Material-ID-Pass : 44604
    gemeinsam            : 44604
    nur in der Aufnahme  : 0
    nur im Material-ID   : 0
    Übereinstimmung      : 100.000 %

Die Maske fällt also im selben Durchgang an, in dem die Soll-Karte entsteht.

Die Bedingung, und sie ist keine Kleinigkeit
---------------------------------------------
Das funktioniert, **weil das Gelände ein eigenes Objekt mit eigenem Materialeintrag ist**
(im Messstand hiess es ``Boden_Platte``). Zwei Dinge folgen daraus, und beide stehen im
Ergebnis dieses Moduls statt in einer Fussnote:

1. **Es braucht eine Regel, woran das Gelände zu erkennen ist.** Solange die Zuordnung
   an einem von Hand gewählten Namen hängt, ist der Weg für einen Messstand gut und für
   den Betrieb nicht fertig. Die Regel steht darum hier als benannte, ersetzbare Grösse
   (:data:`GELAENDE_MUSTER`, Parameter ``gelaende_muster``) und wandert mit ins Ergebnis
   — wer später eine Zahl wiederfindet, sieht ihr an, unter welcher Regel sie entstand.
2. **Greift die Regel nicht, ist das ein Befund.** Dann steckt womöglich der ganze Boden
   als „Bauwerk" in der Maske, und genau die Stumpfheit, gegen die dieses Modul gebaut
   ist, käme durch die Hintertür zurück. Dieser Fall liefert darum ``maske=None`` — die
   Dreiteilung dieses Projekts, *bestanden / durchgefallen / nicht gemessen*: **``None``
   heisst hier nicht gemessen und niemals in Ordnung.** Wer eine geländefreie Szene
   rendert, sagt das mit ``gelaende_erwartet=False`` — als Erklärung des Aufrufers, nicht
   als stille Annahme des Moduls.

Was hier ausdrücklich **nicht** entschieden wird
-------------------------------------------------
Ob Gelände und Bauwerk sich einen **Material**-Eintrag teilen, ist aus dem Bild nicht
erkennbar — dann trügen sie dieselbe Kennfarbe, und keine Regel der Welt könnte sie noch
trennen. Diese Bedingung gehört ins Modell und wird beim Export sichergestellt, nicht
hier. Das Feld ``quelle`` im Ergebnis sagt wenigstens, **worüber** die Regel gelaufen ist:
über echte Materialnamen (``material``) oder über Objektnamen (``objekt``, der Rückfall
des Runners für materiallose Meshes).

Ebenfalls nicht hier: die Anwendung der Maske auf die Geometrie-QA. Dieses Modul liefert
die Punktmenge, es urteilt nicht — dieselbe Trennung wie zwischen ``bildlesen`` und
``geometrie_qa``. Die Gegenseite ist ``geometrie_qa.rho_ueber_maske``; sie nimmt genau
eine indexgleiche Folge von Wahrheitswerten entgegen und weist ``None`` ausdrücklich
zurück, statt es als „alle Punkte" zu deuten. Die beiden Module kennen einander nicht —
was sie verbindet, ist die Liste, und dass beide dasselbe unter ``None`` verstehen.

Reine Standardbibliothek. Kein ``bpy``, kein Oberflächen-Import (Regeln 2 und 4).
"""
from __future__ import annotations

import json
import re
from collections.abc import Sequence
from fnmatch import fnmatchcase
from pathlib import Path

from aiimaging.bildlesen import lies_png_farben

#: Die Farbe, die im Material-ID-Pass **nichts** bedeutet: kein Objekt, kein Material.
#:
#: Das ist keine Vereinbarung, sondern eine Ableitung aus dem Runner. Für den
#: Material-ID-Durchgang setzt er die Welt auf ``(0, 0, 0)`` mit Stärke 0 — ein Strahl,
#: der nichts trifft, bringt exakt Schwarz zurück. Die Kennfarben können Schwarz
#: dagegen gar nicht treffen: Die ersten rund 1300 entstehen aus ``hsv_to_rgb(h, 0.85, 1.00)``
#: und haben keinen Kanal unter 38; danach gilt die zweite Farbfolge aus ``material_id``, dort
#: liegt jeder Kanal zwischen 48 und 244. Deshalb ist der Vergleich hier exakt und braucht
#: keine Schwelle.
HINTERGRUND_FARBE: tuple[int, int, int] = (0, 0, 0)

#: **Die Geländeregel.** Namensmuster, die einen Material- oder Objektnamen als *Gelände*
#: ausweisen — verglichen wird nach Kleinschreibung mit ``fnmatch``, ``*`` und ``?`` sind
#: also Platzhalter.
#:
#: Jeder Eintrag hier ist eine **Setzung**, und jede hat eine andere Herkunft. Das gehört
#: dazugesagt, weil die Regel der schwächste Punkt des ganzen Verfahrens ist:
#:
#: * ``"boden_platte"`` — **gemessen**, im einzigen Fall, an dem der Weg belegt ist
#:   (``docs/MASKE_2026-08-21.md``: 112 197 Bodenpunkte gegen 44 604 Bauwerkspunkte,
#:   100.000 % Übereinstimmung mit der zweiten Aufnahme). Ein Name aus einem Messstand,
#:   mehr nicht.
#: * ``"ifcsite*"`` — die IFC-Klasse für das Grundstück. Der Stern steht dort, weil der
#:   Exportweg dieses Projekts Klassennamen mit angehängter GUID liefert; in der
#:   gemessenen Tabelle stehen ``IfcSlab_2eYuY4S8…`` und ``IfcWall_0QOeb014…``. Der
#:   Anhang ist also belegt, die Zeile ``IfcSite_…`` selbst noch **nicht gesehen**.
#: * ``"gelaende"``, ``"gelände"``, ``"terrain"`` — Hausgebrauch, ungemessen.
#:
#: **Warum kein Stern an ``gelaende``.** ``"gelaende*"`` fienge ``Geländer`` mit, also
#: ein Handlauf am Bauwerk. Ein Muster, das ein Bauteil zum Boden erklärt, richtet mehr
#: Schaden an als ein Muster, das einen Boden nicht erkennt — das zweite meldet sich
#: (``gelaende_erkannt=False``), das erste nicht.
#:
#: Die Liste ist ein **Vorschlag mit Namen**, kein Messnormal. Wer ein Modell mit anderer
#: Namensgebung hat, ersetzt sie über ``gelaende_muster`` — dafür ist sie ein Parameter.
GELAENDE_MUSTER: tuple[str, ...] = (
    "ifcsite*", "boden_platte", "gelaende", "gelände", "terrain",
)

#: Geländewörter, die auch als **Namensteil** zählen — auf Wortgrenzen, nicht als Teilstring.
#:
#: **Der Anlass ist eine Messung, und sie ist unangenehm** (HomeStation,
#: `auf-vis-20260824-12`, 24.08.2026): :data:`GELAENDE_MUSTER` vergleicht mit ``fnmatch``
#: gegen den **ganzen** Namen, und nur ``ifcsite*`` trägt einen Platzhalter. Ein Objekt
#: namens ``Gelaende_Hang`` fällt damit durch die Regel — die Maske kommt als ``None``
#: zurück, und `_bester_seed` rendert dann **einen** Startwert statt drei.
#:
#: **Auf zwei von drei Auftragsgeometrien griff die Drei-Seed-Vorgabe deshalb gar nicht.**
#: Das ist eine Owner-Vorgabe vom 22.08., die seither still abgeschaltet war, und das
#: Ergebnis hiess fälschlich «ein Startwert genügt».
#:
#: **Warum Wortgrenzen und nicht ``*gelaende*``.** Der Docstring von :func:`ist_gelaende`
#: nennt den Grund gegen Teilstrings: ``"boden" in "Bodenplatte des 2. OG"`` wäre wahr,
#: und ein Geschossboden ist kein Gelände. Ein blosses Präfix wäre ebenso falsch:
#: ``gelände*`` trifft **``Geländer_Balkon``** — ein Geländer ist kein Gelände. Genau
#: dieselbe Falle wie beim Bauteilwächter, wo «Betonung» bei «Beton» anschlug.
#:
#: Darum wird der Name in **Wörter zerlegt** (an ``_``, ``-``, Leerzeichen, Punkt) und
#: jedes Wort einzeln verglichen. ``Gelaende_Hang`` trägt das Wort, ``Geländer_Balkon``
#: nicht.
#: .. warning::
#:    **Die Kehrseite, gemessen am 26.08.2026.** Bis zu jenem Tag überlebte der IFC-Name
#:    den glb-Export nicht — die Wortregel bekam nur ``IfcSlab_<GlobalId>`` zu sehen und
#:    konnte auf einen *Namen* gar nicht anschlagen. Seit der Knotenname ihn mitträgt,
#:    greift sie auf viel mehr, und das ist ihr Zweck. Aber:
#:
#:    ``IfcWall_Site-A`` gilt damit als **Gelände**, weil ``site`` eines dieser Wörter
#:    ist. Eine so benannte Wand fällt aus der Bauwerksmaske.
#:
#:    *Die sichere Richtung ist trotzdem diese:* Gelände **in** der Maske ist der
#:    schlimmere Fehler — auf einer Bodenszene erreichte weisses Rauschen dort den Score
#:    0,72. Ein zu kleines Bauwerk misst weniger; ein zu grosses misst das Falsche.
#:
#:    Damit ein Fehlausschluss auffällt, nennt ``abholer.befund_kurz`` seit demselben Tag
#:    **namentlich**, was als Gelände eingestuft wurde. Wer dort eine Wand liest, hat den
#:    Fall vor sich.
#: Die Werte von glTF ``extras.role``, mit denen eine Datei einen Knoten als **Boden bzw.
#: Gelände** ausweist (auf-20261021-316, B3). **Die eine Stelle** dafür: Seit Ergebnis 341
#: (23.10.2026) liest auch der Blender-Runner die Rolle (Gelände am Standpunkt), und eine
#: zweite Aufzählung dort wäre eine zweite Regel. ``kosmo_szene.GELAENDE_ROLLEN`` verweist
#: hierher. ``"terrain"`` wird mitgelesen, vorgegeben wird ``"ground"``.
GELAENDE_ROLLEN: tuple[str, ...] = ("ground", "terrain")

GELAENDE_WOERTER: tuple[str, ...] = ("gelaende", "gelände", "terrain", "site",
                                    "toposolid", "gelaendeflaeche")

# **Geräteprobe R56 (23.10.2026): kein neues Wort.** Die Umwandlung liest dieselben Wörter an
# ``ObjectType``/``Name`` eines ``IfcGeographicElement`` (``ifc_to_glb_runner.
# GELAENDE_OBJEKTWOERTER``, Teilmenge hiervon) und schreibt Umlaute dort als ae/oe/ue um —
# «Geländefläche» trifft so ``gelaendeflaeche``, ohne dass diese Liste wächst
# (``tests/test_gelaenderegel_wortgrenzen.py``: höchstens sechs Wörter).

# **``gelaendeflaeche`` ist am 22.10.2026 dazugekommen** (Ergebnis auf-20261022-333): Die
# KosmoDraw-glb nennt ihr Gelände «gelaendeflaeche gewachsen […]» — so schreibt sie es, in
# ASCII. Die Wortregel trennte es nicht, die Bauwerksbox entschied allein die FORM
# (``entschieden_durch: form``). Ein Bauteil dieses Namens gibt es nicht; «Geländer» bleibt
# draussen, weil verglichen wird, was zwischen den Trennern steht, nicht ein Wortanfang.

# **``toposolid`` ist am 01.09.2026 dazugekommen, und als EINZIGES.** Die HomeStation hat
# an einem echten Bestand gemessen: Das Gelände heisst dort ``IfcCovering_Toposolid_1``,
# daneben ``Sub-Division`` und ``Umgebung - Gras``. **Keines der vier bisherigen Wörter
# passt**, und die Bauwerksbox schrumpfte darum um 2,1 % statt um 34,5 %.
#
# Aufgenommen wurde nur ``toposolid``: Es ist der Fachbegriff für den Geländekörper in
# Archicad und Revit, und ein *Bauteil* dieses Namens gibt es nicht. ``umgebung`` und
# ``gras`` sind **ausdrücklich nicht** aufgenommen — sie sind allgemein genug, um ein
# echtes Bauteil still zu Gelände zu machen, und der Gewinn wäre gering.
#
# *Und das Wort löst das Problem nicht, es verkleinert es nur:* Das nächste Büro schreibt
# wieder etwas anderes. Was für jeden Bestand gilt, ist die laute Meldung, wenn die Regel
# fast nichts trennt — nicht ein weiteres Wort. Die eigentliche Lösung ist ein Feld je
# Szene und liegt als ``auf-20260901-67`` beim Vertrags-Worker.

#: **Wörter, die geprüft und abgelehnt sind — mit dem Grund daneben.**
#:
#: Bis zum 02.09.2026 stand diese Entscheidung nur in Fliesstext über
#: :data:`GELAENDE_WOERTER` (*«``umgebung`` und ``gras`` sind ausdrücklich nicht
#: aufgenommen»*). Fliesstext hält niemanden auf: Wer das nächste Mal vor einer Datei
#: sitzt, deren Gelände ``Umgebung 15 - Gras`` heisst, trägt das Wort ein, und der Grund
#: dagegen steht zwanzig Zeilen weiter oben in einem Absatz, den er nicht liest.
#:
#: **Jeder Eintrag ist eine Messung und keine Meinung**, und der teuerste steht zuletzt:
#:
#: * ``boden``, ``platte`` — ein Geschossboden ist kein Gelände; das ist der Grund, aus
#:   dem :func:`ist_gelaende` überhaupt auf Wortgrenzen und nicht auf Teilstrings prüft.
#: * ``umgebung``, ``gras`` — kommen in einer Bestandsdatei als Geländenamen vor
#:   (``Umgebung 15 - Gras``, ``Aussen - Gras``), sind aber allgemein genug, um ein
#:   echtes Bauteil still zu Gelände zu machen. Gewinn gering, Preis unbegrenzt.
#: * ``decke`` — **die unbequemste, weil ein echtes Gelände wirklich so heisst.** Am
#:   02.09.2026 an einem Geländemodell aus einer Bestandsdatei nachgezählt: 112
#:   Mesh-Knoten, davon fasst die Regel genau einen (die ``IfcSite``); die übrigen 111
#:   sind ``IfcSlab``-Knoten namens ``Decke-025`` … ``Decke-046``. Dieselbe Vokabel
#:   benennt in den Gebäudemodellen desselben Projekts die Geschossdecken — in einer
#:   Datei mit 2742 Knoten heissen 418 davon ``Decke``.
#:
#: *Damit ist der Befund nicht, welches Wort noch fehlt, sondern dass es keines gibt.* Wo
#: die Namen die Unterscheidung nicht tragen, muss sie von aussen kommen. Und die
#: Richtung des Fehlers ist entschieden: Gelände IN der Maske ist teurer als Gelände
#: daneben — auf einer Bodenszene erreichte weisses Rauschen dort den Score 0,72.
WOERTER_AUSDRUECKLICH_NICHT: tuple[str, ...] = (
    "boden", "platte", "umgebung", "gras", "decke",
)

#: **Umfeld: weder Bauwerk noch Gelände.** IFC-Klassen für Dinge, die in der Szene stehen
#: und nicht dazugehören — Bäume, Nachbargebäude, Strassenmöbel.
#:
#: *Warum sie nicht in die Geländeliste gehören:* Ein Baum ist kein Boden. Die
#: Bauwerksmaske fragt nicht «ist das Gelände?», sondern «ist das unser Bauwerk?», und für
#: diese Frage sind Gelände und Umfeld zwei verschiedene Nein.
#:
#: Gemessen am selben Bestand (01.09.2026): Bäume als ``IfcGeographicElement``, ein
#: Nachbargebäude als ``IfcCivilElement``. Beide wurden bis dahin als **Bauwerk** gezählt.
#:
#: Verglichen wird gegen den **Klassenanfang** und nicht gegen ein Wort im Namen: Die
#: Klasse steht in diesen Exporten vorn (``IfcCivilElement_Nachbar_1``), und ein Wort
#: mitten im Namen wäre eine viel weichere Regel als eine genormte Klasse.
UMFELD_KLASSEN: tuple[str, ...] = ("ifcgeographicelement", "ifccivilelement")

#: **Umfeld am Namenswort: Vegetation** (Ergebnis auf-20261023-346, F5). Eine glb aus einem
#: Zeichenprogramm trägt Bäume nicht als IFC-Klasse, sondern als ``Baum_Laub``/``Baum_Stamm`` —
#: in «haus-am-hang» lagen sie darum ganz in der Bauwerksmaske (100 % der 48 310 Baum-Punkte),
#: und die Vorschau malte sie als Haus (braun-rosa Lattung). Verglichen wird **auf
#: Wortgrenzen** wie bei :data:`GELAENDE_WOERTER`: ``Baum_Laub`` trifft ``baum``,
#: ``Laubengang`` trifft nichts, ``Stammhaus`` auch nicht.
#:
#: *Warum Vegetation, und nur sie:* Ein Bauteil dieses Namens gibt es nicht — ein Baum, eine
#: Hecke, ein Strauch gehören nie zu unserem Bauwerk. Nicht aufgenommen: ``plant`` (englisch
#: auch «Technikraum», *plant room*), ``gras``/``rasen``/``wiese`` (das ist Boden, nicht Umfeld,
#: und ``gras`` ist als Geländewort ausdrücklich abgelehnt, :data:`WOERTER_AUSDRUECKLICH_NICHT`),
#: ``krone`` (Mauerkrone).
UMFELD_WOERTER: tuple[str, ...] = (
    "baum", "baeume", "bäume", "tree", "trees", "laub", "stamm", "hecke", "hedge",
    "strauch", "straeucher", "sträucher", "busch", "bush", "shrub", "vegetation",
    "pflanze", "pflanzen", "foliage",
)

#: Woran ein Name in Wörter zerfällt.
_WORTTRENNER = re.compile(r"[\s_\-.,;:/\\()\[\]]+")

# ======================================================================================
# Die dritte Antwort, angewandt auf die Geländeregel selbst
# ======================================================================================
#
# **Der Anlass ist eine Rückfrage der HomeStation** (`auf-47`, 26.08.2026). Ihr Modell
# trägt elf benannte Baustoffe — `Beton_Decke`, `Holz_Stuetze`, `Metall_Fassade`, … —,
# keiner davon heisst nach Gelände. Die Regel meldete `gelaende_erkannt: False`, die Maske
# fiel aus, und der Besteller musste `--kein-gelaende` von Hand setzen.
#
# Ihr Einwand, wörtlich: *«Er verlangt, dass der Besteller VORHER weiss, dass kein Gelände
# in der Szene ist. Bei einer fremden glb weiss er das nicht.»* Und ihr Vorschlag: *«Die
# Geräteregel könnte ihren Nullbefund selbst belegen, indem sie meldet, WELCHE Baustoffe
# sie geprüft hat.»*
#
# **Der Punkt ist richtig und trifft eine Verwechslung, die dieses Projekt sonst überall
# auseinanderhält:** `gelaende_erkannt: False` bedeutete bis heute zweierlei —
#
#   * elf lesbare Namen geprüft, keiner nach Gelände → das ist ein **Nullbefund**;
#   * gar nichts Lesbares vorgefunden → das ist **nicht feststellbar**.
#
# Beides ergab `None`, und `None` liest sich wie ein Fehler statt wie eine Enthaltung.

#: Die Regel hat mindestens einen Eintrag als Gelände eingeordnet.
BEFUND_GELAENDE_GEFUNDEN = "gelaende_gefunden"

#: Lesbare Namen geprüft, keiner nach Gelände. **Ein Befund, keine Ratlosigkeit** — aber
#: kein Beweis: Er gilt nur so weit, wie die Regel vollständig ist, und *das* ist an einem
#: einzelnen Lauf nicht messbar. Ein Baustoff namens ``Erdreich`` stünde in keiner
#: Wortliste dieses Projekts und wäre trotzdem Gelände.
BEFUND_KEIN_GELAENDE_BELEGT = "kein_gelaende_belegt"

#: Es gab nichts zu lesen — leere Namen, oder eine Tabelle mit einem einzigen Eintrag
#: (der Klumpenfall: dann ist innerhalb der Geometrie ohnehin nichts trennbar).
BEFUND_NICHT_ENTSCHEIDBAR = "nicht_entscheidbar"

#: Ab wie vielen benannten Einträgen ein Nullbefund überhaupt einer ist.
#:
#: **Zwei**, und die Zahl ist nicht gegriffen: Bei genau einem Eintrag steht der
#: Klumpenfall vor uns — eine 56-MB-Kontext-IFC kam als ein einziges namenloses Bauteil
#: mit 502 002 Dreiecken an (`BEFUND_2026-08-24_IFC-LESER.md`). Dort trennt die Maske noch
#: den Himmel ab und sonst nichts; «kein Gelände gefunden» wäre dann eine Aussage über
#: eine Tabelle, die gar nichts unterscheidet.
MINDESTENS_BENANNT = 2


#: Vorsilbe der IFC-Klassennamen. Kleingeschrieben verglichen; der Exportweg dieses
#: Projekts hängt eine GUID an (``IfcWall_Wand-Nord_1FMjVFy0…``).
IFC_KLASSENPRAEFIX = "ifc"


def ist_ifc_klassenkatalog(namen) -> bool:
    """Besteht diese Namensliste **durchweg** aus IFC-Klassennamen?

    **Warum das eine eigene Frage ist** (Owner-Entscheid 26.08.2026): Ein Nullbefund der
    Geländeregel belegt nur, dass die *Regel* nicht angeschlagen hat — nicht, dass es kein
    Gelände gibt. Beides fällt nur zusammen, wenn die Regel über einen **vollständigen
    Katalog** gelaufen ist.

    Genau das ist bei IFC-Klassennamen der Fall: ``IfcSite`` ist die genormte Klasse für
    das Grundstück und steht in :data:`GELAENDE_MUSTER`. Trägt jeder Eintrag eine
    IFC-Klasse und ist keiner davon ``IfcSite``, dann ist «kein Gelände» ein **Beweis über
    den Katalog** und keine Vermutung über Hausnamen.

    Bei **Materialnamen** gilt das nicht. Echte Projektgeometrie meldet dort «Beton» und
    «kalksandstein» (gemessen, ``docs/MASKE_2026-08-21.md``) — ein Boden hiesse dann
    «Erdreich» oder «Kies» und stünde in keiner Liste. Ein Nullbefund über solchen Namen
    sagt nichts.

    **Alle, nicht die meisten.** Ein einziger Eintrag ohne IFC-Klasse unter hundert mit
    ist genau der, um den es geht: Er könnte der Boden sein. Die Frage ist ein Beweis oder
    sie ist nichts.

    Args:
        namen: Die benannten Einträge der Materialtabelle.

    Returns:
        ``True`` nur, wenn mindestens :data:`MINDESTENS_BENANNT` Namen vorliegen und
        **jeder** mit ``Ifc`` beginnt.
    """
    sauber = [str(n).strip() for n in namen if str(n).strip()]
    if len(sauber) < MINDESTENS_BENANNT:
        return False
    return all(n.lower().startswith(IFC_KLASSENPRAEFIX) for n in sauber)


def gelaende_befund(gelaende_namen, bauwerk_namen) -> dict:
    """Welche der drei Lagen liegt vor — und woran man das sieht.

    Herausgezogen aus :func:`bauwerksmaske`, damit ein Aufrufer sie **ohne Bild** befragen
    kann: Wer eine glb vor sich hat und wissen will, ob ein Lauf ohne ``--kein-gelaende``
    überhaupt Sinn ergibt, braucht dafür keinen Render.

    Args:
        gelaende_namen: Was die Regel als Gelände eingeordnet hat.
        bauwerk_namen: Alles Übrige aus der Tabelle.

    Returns:
        ``{befund, geprueft, benannt, namenlos, begruendung}``. ``geprueft`` ist die
        Namensliste, auf die sich der Befund stützt — **sie wandert mit**, weil ein
        Nullbefund ohne die Liste eine Behauptung ist und mit ihr eine Auskunft.
    """
    gelaende = sorted(set(str(n) for n in gelaende_namen))
    bauwerk = [str(n) for n in bauwerk_namen]
    benannt = sorted({n for n in bauwerk if n.strip()})
    namenlos = sum(1 for n in bauwerk if not n.strip())

    katalog = ist_ifc_klassenkatalog(benannt)

    if gelaende:
        return {"befund": BEFUND_GELAENDE_GEFUNDEN, "geprueft": sorted(set(bauwerk)),
                "benannt": benannt, "namenlos": namenlos, "ifc_katalog": katalog,
                "begruendung": f"Die Regel ordnete {gelaende} als Gelände ein."}

    if len(benannt) >= MINDESTENS_BENANNT and namenlos == 0:
        return {"befund": BEFUND_KEIN_GELAENDE_BELEGT, "geprueft": benannt,
                "benannt": benannt, "namenlos": 0, "ifc_katalog": katalog,
                "begruendung": (
                    f"{len(benannt)} benannte Einträge geprüft, keiner nach Gelände: "
                    f"{benannt}. "
                    + ("Jeder davon trägt eine IFC-Klasse, und IfcSite ist die genormte "
                       "Klasse für das Grundstück — der Nullbefund ist damit ein BEWEIS "
                       "über den Katalog und keine Vermutung über Hausnamen."
                       if katalog else
                       "Die Namen sind keine IFC-Klassen; über sie ist der Nullbefund "
                       "eine Aussage über die REGEL und nicht über die Szene — ein Boden "
                       "namens 'Erdreich' stünde in keiner Liste."))}

    fehlt = ("kein einziger benannter Eintrag" if not benannt
             else f"{namenlos} namenlose Einträge" if namenlos
             else f"nur {len(benannt)} benannter Eintrag (nötig: {MINDESTENS_BENANNT})")
    return {"befund": BEFUND_NICHT_ENTSCHEIDBAR, "geprueft": benannt,
            "benannt": benannt, "namenlos": namenlos, "ifc_katalog": katalog,
            "begruendung": (
                f"Über diese Tabelle lässt sich nichts sagen: {fehlt}. Eine Geländeregel "
                f"über namenlose Flächen ist keine Regel.")}


#: Kurzform des Rechenwegs, wandert in jedes Ergebnis. Dieselbe Bauart wie
#: ``geometrie_qa.METHODE``: Wer später eine Zahl in der Arbeit wiederfindet, soll ihr
#: ansehen, wie sie entstanden ist.
METHODE = ("Bauwerk = Material-ID-Pass ohne Hintergrundfarbe und ohne Geländeeinträge, "
           "Zuordnung Byte-genau über material_id_tabelle, v1")


#: Die ``quelle`` eines Tabelleneintrags, der **nicht zum Modell** gehört: die Umgebung,
#: heute ein Splat (Owner-Entscheid 76, 08.10.2026; geschrieben vom Runner in
#: ``_material_id_zuweisen``).
#:
#: **Warum er vor jeder Regel herausgenommen wird und nicht wie Gelände zählt.** Die
#: Geländeregel und der Katalog-Nullbefund urteilen über die Namen des MODELLS. Ein
#: Eintrag «Kontext_Splat» darin bräche den Katalog — am Testbau gemessen: Mit ihm war
#: «kein Gelände belegt» kein Beweis mehr («die Namen sind keine IFC-Klassen»), und die
#: Maske fiel aus, obwohl sich am Modell nichts geändert hatte. Als Gelände gezählt, stünde
#: er im Befund als Boden, und das ist er nicht. Er ist etwas Drittes: sichtbar, gemessen
#: wird er nicht. Seine Bildpunkte zählen nicht zum Bauwerk (``n_kontext``), und wo er das
#: Bauwerk nicht verdeckt, ist die Maske Punkt für Punkt die ohne ihn.
QUELLE_KONTEXT = "kontext"


class MaskeError(ValueError):
    """Aus dieser Eingabe lässt sich keine Maske machen — und ein Ersatzwert wäre schlimmer.

    Erbt von ``ValueError``, dieselbe Wahl wie ``geometrie_qa.QaError`` und
    ``bildlesen.BildError``: Bestehendes ``except ValueError`` greift weiter, und die
    Trennung der drei Klassen sagt trotzdem, *welche* Naht gerissen ist.

    Bewusst ein Fehler und keine leere Maske: Eine leere Maske sähe aus wie „hier steht
    kein Bauwerk" und wäre in Wahrheit „hier wurde nicht gemessen". Genau diese beiden
    Dinge hält dieses Projekt auseinander.
    """


# ======================================================================================
# Die Regel
# ======================================================================================

#: Blenders Eindeutigkeitssuffix: Ein zweites Objekt desselben Namens heisst ``…​.001``.
#:
#: **Warum die Brücke von der Boxseite es kennen muss.** Gemessen am 08.09.2026
#: (`tools/studie_namensdeckung.py`): Besteht das Gelände aus vier Knoten desselben
#: Namens, trägt die Materialtabelle vier Einträge — und ein Vergleich auf Gleichheit
#: trifft nur den ersten. **Deckung 25 %.** Am echten Bestand sind es *zwanzig*
#: ``IfcCovering_Sub-Division``-Knoten; dort wären es 5 %.
#:
#: *Das ist keine weiche Regel.* Verglichen wird gegen ein Suffix, das Blender selbst
#: nach einer festen Regel anhängt — drei Ziffern nach einem Punkt, sonst nichts. Ein
#: Wort mitten im Namen wäre etwas anderes, und genau davor warnt der Kommentar an
#: :data:`UMFELD_KLASSEN`.
BLENDER_DUBLETTE = re.compile(r"\.\d{3}$")


def deckt_uebertragenen_namen(name: str, uebertragen) -> bool:
    """Trifft dieser Tabelleneintrag einen der von aussen übergebenen Geländenamen?

    Gleichheit — oder Gleichheit nach Abzug von Blenders Dublettensuffix
    (:data:`BLENDER_DUBLETTE`).

    *Warum nicht einfach «fängt an mit»:* Dann träfe ``Wand`` auch ``Wandschrank``, und
    aus einer übertragenen Messung würde eine geratene Regel. Das Suffix ist die einzige
    Abweichung, die eine bekannte Mechanik erzeugt — und nur sie wird zugelassen.
    """
    if not uebertragen:
        return False
    menge = {str(n) for n in uebertragen}
    n = str(name)
    return n in menge or BLENDER_DUBLETTE.sub("", n) in menge


def ist_umfeld(name: str, klassen: Sequence[str] = UMFELD_KLASSEN) -> bool:
    """Gehört ``name`` zum **Umfeld** — also weder zum Bauwerk noch zum Gelände?

    Bäume, Nachbargebäude, Strassenmöbel. Sie stehen in der Szene und gehören nicht dazu.

    **Der Unterschied zu :func:`ist_gelaende` ist keine Wortklauberei.** Die Maske fragt
    *«ist das unser Bauwerk?»*, und darauf gibt es zwei verschiedene Nein: Der Boden
    trägt es, das Umfeld steht daneben. Ein Nachbargebäude als Gelände zu führen wäre
    zudem eine falsche Aussage über die Szene — und die Szene ist genau das, was hier
    beschrieben wird.

    Geprüft wird der **Klassenanfang**, kleingeschrieben und ohne führende Leerzeichen.
    Ein ``IfcCivilElement_Nachbar_1`` gilt, ein ``Wand_IfcCivilElement_Attrappe`` nicht.

    **Ausser der Name sagt Gelände** (Geräteprobe R56, 23.10.2026): Ein
    ``IfcGeographicElement_Gelaendeflaeche_…`` ist die Geländefläche, kein Baum — die
    Geländeregel (:func:`ist_gelaende`) geht hier vor der Klasse. Ebenso geht die Rolle
    (``extras.role``) vor; die prüfen die Aufrufer, die sie kennen (``gelaende_rolle``).
    Der Klassenanfang allein bleibt Umfeld.

    **Und seit Ergebnis auf-20261023-346 die Vegetation am Namenswort**
    (:data:`UMFELD_WOERTER`, auf Wortgrenzen): ``Baum_Laub`` ist Umfeld, ohne IFC-Klasse.
    """
    sauber = str(name or "").strip().lower()
    if ist_gelaende(name):
        return False
    if any(sauber.startswith(k) for k in klassen):
        return True
    # VEGETATION AM NAMENSWORT (auf-20261023-346, F5) — nur mit der Vorgabe der Klassen; wer
    # eigene Klassen übergibt, prüft genau diese.
    return klassen is UMFELD_KLASSEN and any(
        w in UMFELD_WOERTER for w in _WORTTRENNER.split(sauber) if w)


def ist_vegetation(name: str) -> bool:
    """Ist ``name`` ein Baum, Strauch oder eine Hecke des Modells — Umfeld, aber kein Nachbarbau?

    Für das Ausblenden der eigenen Bäume des Modells, wenn das Umfeld CC0-Bäume stellt (Mac-Befund 25.10.2026):
    ein Vegetationswort (:data:`UMFELD_WOERTER`, auf Wortgrenzen) oder die Klasse ``IfcGeographicElement``, nie
    Gelände (:func:`ist_gelaende` geht vor) und nie ``IfcCivilElement`` (Nachbarbauten, Strassenmöbel).
    """
    sauber = str(name or "").strip().lower()
    if ist_gelaende(name) or sauber.startswith("ifccivilelement"):
        return False
    return sauber.startswith("ifcgeographicelement") or any(
        w in UMFELD_WOERTER for w in _WORTTRENNER.split(sauber) if w)


def ist_modellbaum(namen) -> bool:
    """Ist ein Netz ein Baum des Modells? — nach DERSELBEN Regel wie die Maske (C190, «Bäume als Umfeld»).

    Nachprobe 0.3.67: Am Demohaus blieben die Kegelbäume stehen (``modellbaeume_ausgeblendet: 0``), weil nur der
    Objektname geprüft wurde. Die Maske erkennt Bäume aber an den Einträgen ihrer Material-Kennungstabelle — und die
    tragen den **Materialnamen** (``Baum_Laub``, ``Baum_Stamm``), das Objekt heisst oft anders. ``namen`` sind darum
    alle Namen, unter denen die Maske das Netz sehen kann: Objekt, Netz und jedes Material seiner Slots
    (der Ursprungsname, falls umbenannt). Eines davon mit Vegetation (:func:`ist_vegetation`) genügt.
    """
    return any(ist_vegetation(n) for n in namen if n)


def ist_gelaende(name: str, muster: Sequence[str] = GELAENDE_MUSTER) -> bool:
    """Gilt ``name`` nach der Geländeregel als Gelände?

    Die eine Stelle, an der die Regel *angewendet* wird — herausgezogen, damit sie
    einzeln prüfbar ist und damit ein Aufrufer sie befragen kann, ohne ein Bild zu haben.

    Verglichen wird der **ganze** Name nach Kleinschreibung gegen jedes Muster
    (``fnmatch``: ``*`` und ``?`` sind Platzhalter, sonst gilt Gleichheit). Kein
    Teilstring-Vergleich: ``"boden" in "Bodenplatte des 2. OG"`` wäre wahr, und ein
    Geschossboden ist kein Gelände. Wer Teilstrings will, schreibt sie als ``"*boden*"``
    hin — dann steht die Entscheidung wenigstens da.

    **Und seit dem 25.08.2026 zusätzlich auf Wortgrenzen** (:data:`GELAENDE_WOERTER`): Der
    Name wird an ``_``, ``-``, Leerzeichen und Satzzeichen zerlegt, und jedes Wort einzeln
    verglichen. ``Gelaende_Hang`` gilt damit als Gelände, ``Geländer_Balkon`` nicht.

    Der Anlass steht bei :data:`GELAENDE_WOERTER` und ist gemessen: Ohne diese Ergänzung
    fiel auf **zwei von drei** Auftragsgeometrien die Maske aus, und mit ihr still die
    Drei-Startwert-Vorgabe des Owners.

    **Die Wortliste ist nicht dasselbe wie die Musterliste** und darf es nicht werden: Ein
    Muster beschreibt den ganzen Namen, ein Wort einen Teil davon. Wer ``boden`` hier
    einträgt, macht jeden Geschossboden zu Gelände — das ist der Grund, warum genau vier
    Wörter darin stehen und keines davon mehrdeutig ist.

    Args:
        name: Material- oder Objektname aus der Material-ID-Tabelle.
        muster: Die Regel. Leer heisst: keine Regel, nichts ist Gelände — das ist
            zulässig und wird von :func:`bauwerksmaske` als Befund behandelt, nicht als
            Erfolg.

    Returns:
        ``True``, wenn mindestens ein Muster passt.
    """
    n = str(name).strip().lower()
    if any(fnmatchcase(n, str(m).strip().lower()) for m in muster):
        return True
    # Wortgrenzen, nicht Teilstrings — siehe GELAENDE_WOERTER. Nur wirksam, wenn der
    # Aufrufer die Vorgabemuster benutzt: Wer eine EIGENE Regel uebergibt, bekommt genau
    # sie und keine stille Zugabe.
    if tuple(muster) != GELAENDE_MUSTER:
        return False
    return bool(set(_WORTTRENNER.split(n)) & set(GELAENDE_WOERTER))


# ======================================================================================
# Die Tabelle
# ======================================================================================

def _farbe_aus_eintrag(eintrag, stelle: int) -> tuple[int, int, int]:
    """Ein ``farbe_srgb_8bit`` aus der Tabelle prüfen und als Tripel zurückgeben."""
    if not isinstance(eintrag, dict):
        raise MaskeError(
            f"material_id_tabelle[{stelle}] ist {type(eintrag).__name__}, erwartet wird "
            f"ein Eintrag mit 'name' und 'farbe_srgb_8bit'."
        )
    farbe = eintrag.get("farbe_srgb_8bit")
    if not isinstance(farbe, (list, tuple)) or len(farbe) != 3:
        raise MaskeError(
            f"material_id_tabelle[{stelle}] ('{eintrag.get('name')}') hat kein "
            f"'farbe_srgb_8bit' mit drei Werten, sondern {farbe!r}. Die Farbe aus dem "
            f"Index zurückzurechnen wäre möglich — der Runner verteilt die Farbtöne über "
            f"den Goldenen Winkel — aber es wäre Raten: Die Palette ist eine Entscheidung "
            f"des Runners und darf sich ändern, ohne dass dieses Modul davon erfährt. "
            f"Die Tabelle ist der Schlüssel, nicht die Formel."
        )
    try:
        werte = tuple(int(k) for k in farbe)
    except (TypeError, ValueError) as fehler:
        raise MaskeError(
            f"material_id_tabelle[{stelle}] ('{eintrag.get('name')}') trägt die Farbe "
            f"{farbe!r} — keine ganzen Zahlen."
        ) from fehler
    if not all(0 <= k <= 255 for k in werte):
        raise MaskeError(
            f"material_id_tabelle[{stelle}] ('{eintrag.get('name')}') trägt die Farbe "
            f"{werte!r}. Erwartet werden Werte in 0..255."
        )
    return werte  # type: ignore[return-value]


def tabelle_aus_report(report) -> list[dict]:
    """``material_id_tabelle`` aus einem Blender-Report holen — Pfad oder schon geladen.

    **Warum die Tabelle nicht optional ist.** Die Farben des Material-ID-Passes folgen
    einer festen Vorschrift (zuerst der Goldene Winkel, ``h = index * 0.618…``, danach die
    zweite Farbfolge aus ``material_id``), man könnte aus einer Farbe also den Index
    zurückrechnen. Aus dem Index folgt aber **kein Name** — und ohne Namen
    greift keine Geländeregel. Die Rückrechnung führte damit genau zu dem Ergebnis, gegen
    das dieses Modul gebaut ist: einer Maske, die den Boden enthält, ohne es zu sagen.

    Args:
        report: ``dict`` (der geladene Report) oder ein Pfad auf ``blender-report.json``.

    Returns:
        Die Tabelle als Liste von Einträgen, unverändert wie im Report.

    Raises:
        MaskeError: Datei fehlt oder ist kein JSON-Objekt, ``material_id_tabelle`` fehlt,
            ist leer oder ist keine Liste. Eine leere Tabelle heisst in aller Regel: Der
            Lauf lief mit ``--ohne-material-id``. Dann gibt es keine Maske, und das ist
            eine Aussage über den Lauf, nicht über das Bauwerk.
    """
    if isinstance(report, dict):
        daten = report
        herkunft = "übergebener Report"
    else:
        pfad = Path(report)
        try:
            roh = pfad.read_text(encoding="utf-8")
        except OSError as fehler:
            raise MaskeError(f"{pfad} lässt sich nicht lesen: {fehler}") from fehler
        try:
            daten = json.loads(roh)
        except json.JSONDecodeError as fehler:
            raise MaskeError(f"{pfad} ist kein gültiges JSON: {fehler}") from fehler
        if not isinstance(daten, dict):
            raise MaskeError(
                f"{pfad} enthält {type(daten).__name__} statt eines Report-Objekts."
            )
        herkunft = str(pfad)

    tabelle = daten.get("material_id_tabelle")
    if tabelle is None:
        raise MaskeError(
            f"{herkunft}: kein Feld 'material_id_tabelle'. Ohne die Zuordnung "
            f"Farbe → Name ist der Material-ID-Pass ein Bild aus bunten Flächen und "
            f"sonst nichts."
        )
    if not isinstance(tabelle, list):
        raise MaskeError(
            f"{herkunft}: 'material_id_tabelle' ist {type(tabelle).__name__} statt einer "
            f"Liste."
        )
    if not tabelle:
        raise MaskeError(
            f"{herkunft}: 'material_id_tabelle' ist leer. Der Lauf hat keinen "
            f"Material-ID-Pass geschrieben (``--ohne-material-id``) — es gibt hier nichts "
            f"zu maskieren, und eine Maske aus dem Nichts wäre erfunden."
        )
    return tabelle


# ======================================================================================
# Die Maske
# ======================================================================================

def bauwerksmaske(farben: Sequence[Sequence[int]], tabelle: Sequence[dict], *,
                  gelaende_muster: Sequence[str] = GELAENDE_MUSTER,
                  gelaende_erwartet: bool = True,
                  gelaende_zusatz: Sequence[str] = (),
                  bestand_namen: Sequence[str] = (),
                  gelaende_rolle: Sequence[str] = ()) -> dict:
    """Farben eines Material-ID-Passes + Tabelle → Bauwerksmaske. Ohne Dateizugriff.

    **Die Rolle am Knoten zählt vor jedem Namen** (auf-20261021-316, B3): ``gelaende_rolle``
    nennt Knoten- und Materialnamen, die die glb selbst als Boden ausweist
    (``extras.role == "ground"``, gelesen von :func:`aiimaging.kosmo_szene.gelaende_in_glb`).
    Ein solcher Eintrag ist Gelände, auch wenn er «boden» heisst — ein Wort, das die
    Namensregel mit Grund nie aufnimmt (:data:`WOERTER_AUSDRUECKLICH_NICHT`). Verglichen wird
    wie ein übertragener Name; ``gelaende_quelle`` sagt dann ``"name+rolle"`` (wie ``"name+form"``).

    **Der Bestand zählt nicht als Bauwerk** (auf-20261021-313, B1): Ein Bestandskörper
    (Material «Bestand» oder ein Knoten aus ``bestand_namen``, :func:`ist_bestand`) machte in
    313 A 35,9 % der Bauwerksmaske aus und hob ``geom_iou`` von 0,66 auf 0,80 — die Prüfung
    lobte das Bild für den Nachbarn, nicht für den Entwurf. Er fällt hier hinaus wie das
    Umfeld und bleibt in der Kontextmaske (:func:`kontextmaske`); ``bestand_namen`` im
    Ergebnis nennt, was hinausfiel.

    Args:
        farben: Die Bildpunkte als ``(r, g, b)``-Tripel in 0..255, zeilenweise von oben
            nach unten — also genau das, was
            :func:`aiimaging.bildlesen.lies_png_farben` liefert, und damit indexgleich
            zu einer Tiefenkarte desselben Laufs.
        tabelle: ``material_id_tabelle`` aus dem Blender-Report. Jeder Eintrag braucht
            ``name`` und ``farbe_srgb_8bit``.
        gelaende_muster: **Die Geländeregel**, siehe :data:`GELAENDE_MUSTER` und
            :func:`ist_gelaende`. Ersetzbar, weil sie ersetzt werden **muss**, sobald ein
            Modell anders benannt ist.
        gelaende_erwartet: Ob in dieser Szene überhaupt Gelände vorkommt. Die Vorgabe
            ``True`` heisst: „Hier steht ein Boden, und die Regel soll ihn finden."
            Findet sie ihn dann nicht, bleibt ``maske`` ``None``.

            Das ist der Kern der Sache und keine Vorsicht: Aus dem Bild allein ist
            **nicht entscheidbar**, ob die Regel danebengriff oder ob es schlicht keinen
            Boden gibt. Beides sieht gleich aus. Wer es weiss, sagt es — mit ``False``.
            Wer es nicht weiss, bekommt ``None`` und damit eine Frage statt einer
            Antwort.
        gelaende_zusatz: Geländenamen, die **anderswo gemessen** wurden — in der Regel
            ``glbbox.bauwerksbox(...)["gelaende_namen"]`` aus einem Lauf, in dem die
            **Form** entschieden hat (:mod:`aiimaging.gelaendeform`).

            *Keine zweite Regel, sondern ein übertragenes Ergebnis.* Die Namensregel
            läuft unverändert zuerst; die Übertragung überstimmt nichts, sie ergänzt eine
            Lücke. Verglichen wird mit :func:`deckt_uebertragenen_namen` — Gleichheit
            oder Gleichheit nach Blenders Dublettensuffix.

            **Und sie trägt nicht immer.** Gemessen am 08.09.2026
            (`docs/NAMENSDECKUNG_2026-09-08.md`): Bei einer Tabelle aus *Materialnamen*
            ist die Deckung **null** — die Boxseite liest Knotennamen, die Bildseite
            Materialnamen, und die beiden treffen sich nie. Vorgabe ist darum die leere
            Liste: Ohne ausdrückliche Übergabe ändert sich nichts.

    Returns:
        ``{maske, n_bildpunkte, n_bauwerk, n_gelaende, n_hintergrund, n_unbekannt,
        anteil_bauwerk, gelaende_erkannt, gelaende_namen, gelaende_quelle,
        gelaende_von_aussen, bauwerk_namen, quelle, muster, methode, warnungen, auskunft}``

        * ``maske`` — Liste von ``bool``, ``True`` wo das Bauwerk steht; ``None``, wenn
          die Geländeregel auf keinen Eintrag passte und Gelände erwartet war.
          **``None`` ist keine leere Maske, sondern keine Maske.**
        * ``n_bauwerk``/``n_gelaende``/``n_hintergrund``/``n_unbekannt`` — Bildpunkte je
          Sorte. Sie werden **immer** gezählt, auch wenn ``maske`` ``None`` ist: Die
          Zahlen sind der Befund, aus dem der Aufrufer sieht, *warum* nichts vorliegt.
          ``n_bauwerk`` heisst dabei immer dasselbe — „weder Hintergrund noch **erkanntes**
          Gelände". Wenn die Regel nicht griff, ist darin der Boden mitgezählt; genau
          deshalb steht dort dann keine Maske.
        * ``n_unbekannt`` — Punkte in einer Farbe, die in der Tabelle nicht vorkommt. Sie
          zählen **nicht** zum Bauwerk. Eine unbekannte Farbe einer Seite zuzuschlagen
          hiesse zu raten; der Runner schaltet Dithering und Rekonstruktionsfilter
          ausdrücklich ab, damit es sie gar nicht erst gibt (mit Dithering wurden aus 5
          Farben gemessene 19).
        * ``anteil_bauwerk`` — ``n_bauwerk / n_bildpunkte``. Zum Vergleich: Im Messstand
          waren es 17,02 %.
        * ``gelaende_erkannt`` — ob die Regel auf mindestens einen Tabelleneintrag passte.
        * ``gelaende_quelle`` — ``"name"``, ``"name+form"``, ``"name+rolle"`` oder
          ``"name+rolle+form"``. **Eine Maske, der man
          nicht ansieht, woher ihr Gelände stammt, ist die Maske, die den Boden mitzählte,
          ohne es zu sagen.**
        * ``gelaende_von_aussen`` — welche Einträge nur über :attr:`gelaende_zusatz`
          hereinkamen. Leer, wenn keiner gegriffen hat — auch dann, wenn eine Liste
          übergeben wurde.
        * ``gelaende_namen``/``bauwerk_namen`` — was die Regel wohin sortiert hat. Ohne
          diese beiden Listen wäre die Regel eine Blackbox, und eine Regel, deren Wirkung
          man nicht sieht, prüft niemand nach.
        * ``quelle`` — sortierte ``quelle``-Werte der Tabelle: ``material`` (echte
          Materialnamen) oder ``objekt`` (Rückfall des Runners für materiallose Meshes).
          Wer eine Objekt-Maske für eine Material-Maske hält, sucht später den Fehler an
          der falschen Stelle.
        * ``muster``/``methode`` — die verwendete Regel und der Rechenweg, damit ein
          Ergebnis ohne seinen Aufruf lesbar bleibt.
        * ``warnungen`` — Klartextsätze. Leer heisst: nichts aufgefallen.
        * ``auskunft`` — Klartextsätze ohne Abweichung, z. B. «Gelände aus der Datei: …»,
          wenn die Datei ihr Gelände selbst über ``extras.role`` ausweist.

    Raises:
        MaskeError: leere Bildpunktliste, leere oder fehlerhafte Tabelle, ein Eintrag
            ohne brauchbare Farbe, ein Eintrag in der Hintergrundfarbe, oder zwei
            Einträge derselben Farbe, von denen einer Gelände und einer Bauwerk ist.
            Der letzte Fall ist der einzige Kollisionsfall, der wirklich unlösbar ist —
            zwei gleichfarbige Wände stören niemanden, eine gleichfarbige Wand und ein
            gleichfarbiger Boden lassen sich nicht mehr trennen.
    """
    if not farben:
        raise MaskeError("Keine Bildpunkte — es gibt nichts zu maskieren.")
    if not tabelle:
        raise MaskeError(
            "Leere material_id_tabelle. Ohne Zuordnung Farbe → Name ist jede Fläche im "
            "Bild namenlos, und eine Geländeregel über namenlose Flächen ist keine Regel."
        )

    # DER KONTEXT ZUERST HINAUS — vor jeder Regel. Siehe `QUELLE_KONTEXT`. Alles darunter
    # sieht damit dieselbe Tabelle wie ohne Splat.
    kontext_farben: dict[tuple[int, int, int], str] = {}
    modell_tabelle = []
    for stelle, eintrag in enumerate(tabelle):
        if (isinstance(eintrag, dict)
                and str(eintrag.get("quelle", "")).strip().lower() == QUELLE_KONTEXT):
            kontext_farben[_farbe_aus_eintrag(eintrag, stelle)] = str(eintrag.get("name", ""))
        else:
            modell_tabelle.append(eintrag)
    if kontext_farben and not modell_tabelle:
        raise MaskeError(
            "Die material_id_tabelle trägt nur Kontext (Splat) und keinen einzigen Eintrag "
            "des Modells. Ohne Modell gibt es kein Bauwerk zu maskieren.")
    tabelle = modell_tabelle

    # ── Tabelle in eine Farbzuordnung übersetzen ──────────────────────────────────────
    nach_farbe: dict[tuple[int, int, int], dict] = {}
    gelaende_namen: list[str] = []
    bauwerk_namen: list[str] = []
    umfeld_namen: list[str] = []
    bestand_aus: list[str] = []
    zusatz_getroffen: list[str] = []
    rolle_getroffen: list[str] = []
    warnungen: list[str] = []
    auskunft: list[str] = []

    for stelle, eintrag in enumerate(tabelle):
        farbe = _farbe_aus_eintrag(eintrag, stelle)
        name = str(eintrag.get("name", ""))
        # DAS UMFELD ZAEHLT WIE GELAENDE: nicht Bauwerk. Es steht trotzdem in einer
        # eigenen Liste, weil es etwas anderes IST — ein Baum ist kein Boden, und die
        # Namen im Befund sollen sagen, was ausgeschlossen wurde und warum.
        # DIE ROLLE VOR DER UMFELD-KLASSE (Geräteprobe R56, 23.10.2026): Ein
        # `IfcGeographicElement` mit `TERRAIN` traegt nach der Umwandlung `role: ground` — es
        # ist die Gelaendeflaeche und kein Baum. Bis dahin galt die Klasse zuerst, und die
        # Rolle war nur ausserhalb des Umfelds zugelassen.
        umfeld = ist_umfeld(name) and not deckt_uebertragenen_namen(name, gelaende_rolle)
        # DER BESTAND WIE DAS UMFELD: nicht Bauwerk (auf-20261021-313 B1), eigene Liste.
        bestand = not umfeld and ist_bestand(name, bestand_namen)
        # DIE BRUECKE VON DER BOXSEITE — kein neuer Massstab, ein uebertragenes Ergebnis.
        #
        # `glbbox.bauwerksbox` kann Gelaende an der GESTALT erkennen, wenn der Name es
        # nicht traegt (`gelaendeform`, seit 07.09.2026). Hier gibt es keine Gestalt: Die
        # Maske bekommt Bildpunkte und eine Farbtabelle, keine Geometrie. Was sie
        # bekommen kann, ist das ERGEBNIS jener Messung.
        #
        # *Die Reihenfolge ist Absicht.* Erst die Namensregel, dann die Uebertragung —
        # die Uebertragung ueberstimmt nichts, sie ergaenzt eine Luecke. Derselbe
        # Unterschied wie auf der Boxseite: Zweitmeinung, nicht zweite Regel.
        # DIE ROLLE AM KNOTEN (auf-20261021-316, B3): Die Datei sagt selbst, was Boden ist.
        nach_rolle = (not umfeld and not bestand
                      and deckt_uebertragenen_namen(name, gelaende_rolle))
        von_aussen = (not umfeld and not bestand and not nach_rolle
                      and not ist_gelaende(name, gelaende_muster)
                      and deckt_uebertragenen_namen(name, gelaende_zusatz))
        gelaende = (umfeld or bestand or nach_rolle or ist_gelaende(name, gelaende_muster)
                    or von_aussen)
        if von_aussen:
            zusatz_getroffen.append(name)
        if nach_rolle:
            rolle_getroffen.append(name)
        if farbe == HINTERGRUND_FARBE:
            raise MaskeError(
                f"material_id_tabelle[{stelle}] ('{name}') trägt die Hintergrundfarbe "
                f"{HINTERGRUND_FARBE}. Dann wäre nicht mehr unterscheidbar, ob ein "
                f"schwarzer Bildpunkt dieses Material zeigt oder gar nichts. Die Palette "
                f"des Runners kann Schwarz nicht erzeugen (kein Farbwert liegt unter 38), "
                f"diese Tabelle stammt also nicht aus ihr."
            )
        vorher = nach_farbe.get(farbe)
        if vorher is not None:
            if vorher["gelaende"] != gelaende:
                raise MaskeError(
                    f"Farbkollision: '{vorher['name']}' und '{name}' tragen beide "
                    f"{farbe}, werden von der Geländeregel aber verschieden eingeordnet "
                    f"({'Gelände' if vorher['gelaende'] else 'Bauwerk'} gegen "
                    f"{'Gelände' if gelaende else 'Bauwerk'}). Diese Bildpunkte sind "
                    f"nicht zuzuordnen, und eine Seite zu wählen hiesse zu raten."
                )
            warnungen.append(
                f"Zwei Einträge tragen dieselbe Kennfarbe {farbe}: '{vorher['name']}' "
                f"und '{name}'. Für die Maske ist das folgenlos — beide gelten als "
                f"{'Gelände' if gelaende else 'Bauwerk'} —, für jede spätere Auswertung "
                f"je Material aber nicht."
            )
        else:
            nach_farbe[farbe] = {"name": name, "gelaende": gelaende}
        if farbe in kontext_farben:
            raise MaskeError(
                f"Farbkollision: '{name}' (Modell) und '{kontext_farben[farbe]}' (Kontext) "
                f"tragen beide {farbe}. Dann ist nicht zu trennen, was Bauwerk und was "
                f"Umgebung ist.")
        if umfeld:
            umfeld_namen.append(name)
        elif bestand:
            bestand_aus.append(name)
        elif gelaende:
            gelaende_namen.append(name)
        else:
            bauwerk_namen.append(name)

    gelaende_erkannt = bool(gelaende_namen)
    lage = gelaende_befund(gelaende_namen, bauwerk_namen)

    # DIE ZWEITMEINUNG DER BOXSEITE IST HIER NICHT ANWENDBAR — und das gehoert gesagt.
    #
    # Seit dem 07.09.2026 kann `glbbox.bauwerksbox` Gelaende an der GESTALT erkennen.
    # Wer das liest, haelt beide Seiten fuer versorgt. Sie sind es nicht: Diese Tabelle
    # traegt MATERIALNAMEN, die Formregel arbeitet auf KNOTENNAMEN, und gemessen am
    # 08.09.2026 ist die Deckung zwischen beiden **null**
    # (`docs/NAMENSDECKUNG_2026-09-08.md`).
    #
    # *Ein Mangel, der benannt ist, ist kein Loch mehr* — er ist eine Auskunft. Der Satz
    # steht nur da, wo er zutrifft: kein Gelaende gefunden UND Materialnamen. Bei
    # Objektnamen traegt die Bruecke, und dann waere er eine Dauerwarnung.
    quellen = {str(e.get("quelle", "")).strip().lower() for e in tabelle}
    if (not gelaende_erkannt and gelaende_erwartet and quellen == {"material"}
            and not gelaende_zusatz):
        warnungen.append(
            "DIE FORMREGEL KANN HIER NICHT AUSHELFEN. Auf der Boxseite erkennt "
            "`gelaendeform` Gelaende an der Gestalt, wenn der Name es nicht traegt — "
            "diese Tabelle traegt aber MATERIALnamen, und die Formregel arbeitet auf "
            "KNOTENnamen. Gemessen (08.09.2026): Deckung null. Die Boxseite kann das "
            "Gelaende in dieser Szene also finden und die Bildseite nicht; die Rahmung "
            "waere richtig und die Maske trotzdem leer. Wer den Maskenweg hier braucht, "
            "laesst den Lauf Objektnamen vergeben (`quelle: objekt`, der Normalfall "
            "ohne Materialzuordnung) — dann traegt die Uebertragung.")

    if umfeld_namen:
        # NICHT STILL AUSSCHLIESSEN. Der einzige ernsthafte Einwand gegen das
        # Ausschliessen ist ein Bauteil unseres Baus, das faelschlich als
        # `IfcCivilElement` exportiert waere. Es steht dann hier beim Namen — und ein
        # benannter Ausschluss ist widerlegbar, ein stiller nicht.
        warnungen.append(
            f"UMFELD AUSGESCHLOSSEN: {len(set(umfeld_namen))} Eintrag/Einträge zählen "
            f"weder als Bauwerk noch als Gelände — {sorted(set(umfeld_namen))[:5]}. "
            f"Geprüft wurde gegen den Klassenanfang {list(UMFELD_KLASSEN)} und "
            f"Vegetationswörter wie baum/tree/hecke (UMFELD_WOERTER). Steht "
            f"darunter etwas, das zu unserem Bauwerk gehört, ist es hier zu Unrecht "
            f"draussen; dann stimmt der Export und nicht die Regel.")
        if any(str(n).strip().lower().startswith("ifccivilelement") for n in umfeld_namen):
            # DER VORBEHALT ZUM UMRISSMASS, und er ist gemessen (auf-20260823-37):
            # Steht hinter dem Bauwerk ein Nachbargebaeude statt Himmel, trennt der
            # Kantenanteil ein PERFEKTES Bild nicht mehr von weissem Rauschen
            # (+0.0016 gegen -0.0024). Ein Vorbehalt, den der Leser erbt statt ihn zu
            # sehen, ist keiner.
            warnungen.append(
                "NACHBARGEBAEUDE IN DER SZENE: Der Kantenanteil an der Maskengrenze "
                "könnte hier eingeschränkt sein — **mit einem echten Tiefenschätzer**. "
                "Der Befund stammt von der HomeStation (auf-20260823-37): Steht hinter "
                "dem Bauwerk ein Nachbargebäude statt Himmel, trennt das Umrissmass ein "
                "perfektes Bild nicht mehr von weissem Rauschen (+0.0016 gegen −0.0024). "
                "HIER IST ER NICHT REPRODUZIERBAR: Mit gebauten Karten trennt der "
                "Kantenanteil mit Nachbarn genauso gut wie mit Himmel (0.9431 gegen "
                "0.9480 Abstand, `tools/studie_nachbargebaeude.py`, 02.09.2026) — und "
                "das ist kein Widerspruch, sondern die Eingrenzung: Es ist eine Aussage "
                "über den SCHAETZER und nicht über die Szene. Bei 170 m Abstand ist ein "
                "Nachbar 1 m dahinter ein relativer Unterschied von 0,6 %. "
                "Was daraus folgt: Das Paarurteil kann hier allein auf ρ ruhen — geprüft "
                "ist das nicht.")

    # ── Bildpunkte einsortieren ───────────────────────────────────────────────────────
    n_gelaende = n_hintergrund = n_unbekannt = n_kontext = 0
    roh_maske: list[bool] = []
    kontext_pixel: list[bool] = []
    unbekannte_farben: set[tuple[int, int, int]] = set()

    for stelle, punkt in enumerate(farben):
        if len(punkt) != 3:
            raise MaskeError(
                f"Bildpunkt {stelle} hat {len(punkt)} statt 3 Werte. Erwartet wird "
                f"(r, g, b) — so, wie bildlesen.lies_png_farben es liefert."
            )
        farbe = (int(punkt[0]), int(punkt[1]), int(punkt[2]))
        kontext_pixel.append(farbe in kontext_farben)
        if farbe == HINTERGRUND_FARBE:
            n_hintergrund += 1
            roh_maske.append(False)
            continue
        if farbe in kontext_farben:
            n_kontext += 1
            roh_maske.append(False)
            continue
        eintrag = nach_farbe.get(farbe)
        if eintrag is None:
            n_unbekannt += 1
            unbekannte_farben.add(farbe)
            roh_maske.append(False)
            continue
        if eintrag["gelaende"]:
            n_gelaende += 1
            roh_maske.append(False)
            continue
        roh_maske.append(True)

    n_bildpunkte = len(roh_maske)
    n_bauwerk = sum(roh_maske)

    # ── Befunde ───────────────────────────────────────────────────────────────────────
    if not gelaende_erkannt:
        if gelaende_erwartet and lage["befund"] == BEFUND_KEIN_GELAENDE_BELEGT:
            # DER NULLBEFUND MIT SEINEM BELEG.
            #
            # Er sagt dem Aufrufer die ANTWORT statt der Frage — das ist der Unterschied
            # zum Satz darunter. Die Maske fällt trotzdem aus, und der Grund dafür steht
            # dabei: Ein Nullbefund belegt, dass die REGEL nicht angeschlagen hat, nicht,
            # dass es kein Gelände gibt. Diese beiden Dinge fallen nur zusammen, wenn die
            # Regel vollständig ist, und Vollständigkeit ist an einem Lauf nicht messbar.
            warnungen.append(
                f"KEIN GELAENDE BELEGT: {lage['begruendung']} "
                f"Geprüft wurde gegen {list(gelaende_muster)} und die Wortliste "
                f"{list(GELAENDE_WOERTER)}. "
                + ("Die Maske GILT: Jeder geprüfte Eintrag trägt eine IFC-Klasse, und "
                   "IfcSite ist die genormte Klasse für das Grundstück — über einem "
                   "vollständigen Katalog ist ein Nullbefund ein Beweis. Das Urteil ruht "
                   "damit auf einer Regel, die hier nichts zu finden hatte, und nicht auf "
                   "einer Regel, die versagt haben könnte. "
                   if lage["ifc_katalog"] else
                   "Die Maske fällt trotzdem aus — nicht weil der Befund schwach wäre, "
                   "sondern weil er etwas anderes belegt, als er zu belegen scheint: dass "
                   "die REGEL nicht angeschlagen hat. Die Namen sind keine IFC-Klassen; "
                   "ein Baustoff namens 'Erdreich' oder 'Humus' stünde in keiner der "
                   "beiden Listen und wäre trotzdem Gelände. ") +
                "**Und mit der Maske fällt der ganze Maskenweg aus** — rho_maske, Kante "
                "und Paarurteil bleiben None, und das sind die Masse, die die ABWESENHEIT "
                "eines Bauwerks fangen; der Score über das ganze Bild fängt sie nicht "
                "(ein leeres Grundstück erreichte dort 0.9530 und bestand das Tor, "
                "auf-20260821-26). Seit dem Owner-Entscheid vom 26.08.2026 gibt es dann "
                "gar kein Urteil mehr: `bestanden` steht auf None. "
                "WER DIE NAMEN OBEN LIEST UND KEINEN BODEN DARUNTER FINDET, sagt es mit "
                "gelaende_erwartet=False — an der Kommandozeile: "
                "tools/abholen.py --kein-gelaende. Dann gilt die Maske unter dieser "
                "Erklärung, und das steht auch so im Ergebnis."
            )
        elif gelaende_erwartet:
            warnungen.append(
                "Die Geländeregel passte auf keinen einzigen Tabelleneintrag "
                f"(Muster: {list(gelaende_muster)}; Namen: {sorted(bauwerk_namen)}). "
                f"{lage['begruendung']} "
                "Damit ist nicht entscheidbar, ob diese Szene kein Gelände hat oder ob "
                "die Regel es verfehlt hat — im zweiten Fall steckte der ganze Boden als "
                "Bauwerk in der Maske, und genau das macht die Geometrie-QA stumpf "
                "(gemessen: Rauschen erreichte auf einer Bodenszene den Score 0.72). "
                "Die Maske bleibt None: nicht gemessen, nicht in Ordnung. **Und mit "
                "ihr fällt der ganze Maskenweg aus** — rho_maske, Kante und Paarurteil "
                "bleiben None, und das sind die Masse, die die ABWESENHEIT eines "
                "Bauwerks fangen; der Score über das ganze Bild fängt sie nicht (ein "
                "leeres Grundstück erreichte dort 0.9530 und bestand das Tor, "
                "auf-20260821-26). Wer weiss, dass diese Szene "
                "ohne Gelände gerendert wurde, sagt es mit gelaende_erwartet=False — an "
                "der Kommandozeile: tools/abholen.py --kein-gelaende. "
                "HINWEIS ZUR VORGESCHICHTE: Bis zum 26.08.2026 schlug dieser Satz auch "
                "bei Szenen MIT Gelände an, weil der IFC-Name den glb-Export nicht "
                "überlebte und die Regel nichts zu lesen bekam. Seit der Knotenname ihn "
                "mitträgt, ist ein Treffer hier wieder eine Auskunft."
            )
        else:
            warnungen.append(
                "Die Geländeregel passte auf keinen Tabelleneintrag. Der Aufrufer hat "
                "erklärt, dass diese Szene kein Gelände enthält (gelaende_erwartet="
                "False) — die Maske gilt unter dieser Erklärung und nicht aus eigener "
                "Prüfung."
            )
    elif not gelaende_erwartet and set(gelaende_namen) <= set(rolle_getroffen):
        # DIE DATEI WEISS ES BESSER ALS DER SCHALTER: `--kein-gelaende` sagt «keiner da»,
        # die glb weist einen Knoten als Boden aus. Kein Widerspruch zweier Angaben, sondern
        # eine Auskunft der Datei — sie gilt, und das steht hier.
        #
        # UND DARUM KEINE WARNUNG (Ergebnis auf-20261023-345, S7): Bis dahin stand der Satz
        # «Kein Gelände erwartet, aber …» unter `warnungen` und las sich am echten R57-Export
        # wie eine Abweichung, obwohl das Gelände richtig behandelt war. Der Schalter ist am
        # Heim-PC eine Dauereinstellung (`tools/abholen.py --kein-gelaende`), keine Aussage
        # über diese Datei — eine Datei, die ihr Gelände selbst ausweist, ist der Normalfall.
        # Der Satz dazu steht unten in `auskunft`, für jede Datei mit Rolle gleich.
        pass
    elif not gelaende_erwartet:
        warnungen.append(
            f"Der Aufrufer hat erklärt, diese Szene enthalte kein Gelände — die Regel "
            f"hat aber {sorted(set(gelaende_namen))} als Gelände eingeordnet und diese "
            f"Punkte aus der Maske genommen. Eine der beiden Angaben stimmt nicht."
        )
    if rolle_getroffen:
        auskunft.append(
            f"Gelände aus der Datei: {sorted(set(rolle_getroffen))} — dort selbst als Boden "
            f"ausgewiesen (extras.role 'ground'), nicht zum Bauwerk gezählt.")

    # ── Der Klumpen ───────────────────────────────────────────────────────────────────
    #
    # Gemessen an neun echten IFC (HomeStation, BEFUND_2026-08-24_IFC-LESER.md):
    # `Bestand_Kontext.ifc`, 56 MB, kommt als EIN namenloses Bauteil mit 502 002
    # Dreiecken an — bei beiden Lesern gleich. Keine Klassen, keine Geschosse, keine
    # Materialien.
    #
    # Was das FUER DIE MASKE heisst, ist genauer als «unbrauchbar»: Vom Himmel lässt sich
    # so ein Klumpen sehr wohl trennen — das tut diese Maske weiterhin richtig. Was NICHT
    # geht, ist der Entwurf gegen seine Nachbarschaft. Wer im Kontext rendert, misst dann
    # den ganzen Klumpen und hält das Ergebnis für eine Aussage über sein Bauwerk.
    #
    # Darum eine Warnung und KEIN None: Die Maske ist nicht falsch, sie beantwortet nur
    # eine engere Frage, als der Aufrufer vermutlich meint.
    if len(tabelle) == 1:
        warnungen.append(
            f"Die Materialtabelle hat genau EINEN Eintrag ({sorted(bauwerk_namen) or '—'}). "
            f"Diese Maske trennt die Geometrie noch vom Himmel, aber NICHTS INNERHALB der "
            f"Geometrie — weder Bauwerk von Gelände noch Entwurf von Nachbarschaft. "
            f"Gemessen kommt das an echten Dateien vor: eine 56-MB-Kontext-IFC lieferte "
            f"ein einziges namenloses Bauteil mit 502 002 Dreiecken "
            f"(BEFUND_2026-08-24_IFC-LESER.md). Wird im Kontext gerendert, misst die "
            f"Geometrie-QA den ganzen Klumpen und nicht den Entwurf.")

    if n_bauwerk == 0:
        warnungen.append(
            "Kein einziger Bildpunkt trägt Bauwerk. Entweder steht das Bauwerk ausserhalb "
            "des Bildausschnitts, oder die Geländeregel hat alles eingesammelt "
            f"(als Gelände eingeordnet: {sorted(set(gelaende_namen))}). Eine leere Maske "
            "ist eine gültige Antwort auf die Frage — aber selten die gemeinte."
        )
    if n_unbekannt:
        beispiele = sorted(unbekannte_farben)[:5]
        warnungen.append(
            f"{n_unbekannt} Bildpunkte tragen eine Farbe, die in der Tabelle nicht "
            f"vorkommt (z. B. {beispiele}). Sie zählen nicht zum Bauwerk. Der Runner "
            f"schaltet Dithering und Rekonstruktionsfilter ab, damit an Kanten keine "
            f"Mischfarben entstehen — treten trotzdem welche auf, stammt dieses Bild "
            f"nicht aus dem eingestellten Multipass."
        )

    # DER BELEGTE NULLBEFUND TRAEGT DIE MASKE — aber nur ueber einem IFC-Klassenkatalog.
    #
    # Owner-Entscheid vom 26.08.2026, und er hat einen gemessenen Anlass: Seit der
    # Maskenweg ein zweites Tor ist, kostet eine verworfene Maske das GANZE Urteil. Auf
    # zwei von drei Testszenen verwarf die Regel sie, obwohl dort gar kein Boden steht
    # (141 bzw. 5 benannte Eintraege geprueft, kein IfcSite darunter).
    #
    # Warum die Einschraenkung auf den Katalog: `IfcSite` ist die genormte Klasse fuer das
    # Grundstueck. Traegt jeder Eintrag eine IFC-Klasse und ist keiner davon IfcSite, ist
    # "kein Gelaende" ein Beweis. Ueber MATERIALNAMEN gilt das nicht — echte
    # Projektgeometrie meldet dort "Beton" und "kalksandstein" (docs/MASKE_2026-08-21.md),
    # und ein Boden hiesse "Erdreich" oder "Kies".
    #
    # Der Preis der falschen Entscheidung ist in beide Richtungen gemessen: Steckt der
    # Boden faelschlich in der Maske, sank die Trennschaerfe bei 4,2 % Bodenanteil um
    # 0.042 (0.915 -> 0.873); bei 59,8 % erreichte ein wertloses Bild |rho| 0.92
    # (21.08.2026). Was dazwischen geschieht, ist UNGEMESSEN — und diese Luecke ist der
    # Grund, warum die Ausnahme so eng ist wie sie ist.
    nullbefund_traegt = (lage["befund"] == BEFUND_KEIN_GELAENDE_BELEGT
                         and lage["ifc_katalog"])

    maske: list[bool] | None = roh_maske
    if not gelaende_erkannt and gelaende_erwartet and not nullbefund_traegt:
        maske = None

    return {
        "maske": maske,
        "n_bildpunkte": n_bildpunkte,
        "n_bauwerk": n_bauwerk,
        "n_gelaende": n_gelaende,
        "n_hintergrund": n_hintergrund,
        "n_unbekannt": n_unbekannt,
        # DIE UMGEBUNG (Splat, Entscheid 76): Bildpunkte, die sie zeigt, und ihr Name.
        # Immer da, 0 und leer ohne Splat — sie zaehlen nie zum Bauwerk.
        "n_kontext": n_kontext,
        "kontext_namen": sorted(set(kontext_farben.values())),
        # WO die Umgebung im Bild liegt — je Bildpunkt, nur wenn es sie gibt (sonst
        # `None`, damit der Befund ohne Splat derselbe bleibt). Die Pruefung blendet diese
        # Punkte aus (`tiefenschaetzer.qa_gegen_soll(ausblenden=…)`, auf-20261008-271).
        "kontext_pixel": kontext_pixel if n_kontext else None,
        "anteil_bauwerk": n_bauwerk / n_bildpunkte,
        "gelaende_erkannt": gelaende_erkannt,
        # WOHER DAS GELAENDE STAMMT. `"name+form"` erst dann, wenn ein uebertragener
        # Name wirklich GEGRIFFEN hat — nicht schon, wenn eine Liste uebergeben wurde.
        # *Eine Herkunftsangabe, die eine Absicht meldet statt einer Wirkung, ist keine.*
        "gelaende_quelle": _gelaende_quelle(gelaende_namen, zusatz_getroffen,
                                            rolle_getroffen),
        "gelaende_von_aussen": tuple(dict.fromkeys(zusatz_getroffen)),
        # WAS DIE DATEI SELBST ALS BODEN AUSWEIST (extras.role "ground", auf-20261021-316).
        "gelaende_nach_rolle": tuple(dict.fromkeys(rolle_getroffen)),
        # WELCHE DER DREI LAGEN — und woran man das sieht. Bis zum 26.08.2026 bedeutete
        # `gelaende_erkannt: False` zweierlei: geprüft und nichts gefunden, oder gar
        # nichts zu prüfen gehabt. Auf Rückfrage der HomeStation (auf-47) getrennt.
        "gelaende_befund": lage["befund"],
        # Der Beleg, auf dem die Ausnahme ruht — er wandert mit, weil ein "die Maske
        # gilt" ohne ihn eine Behauptung ist und mit ihm eine Auskunft.
        "ifc_katalog": lage["ifc_katalog"],
        "gelaende_geprueft": lage["geprueft"],
        "gelaende_begruendung": lage["begruendung"],
        "gelaende_namen": sorted(set(gelaende_namen)),
        "bauwerk_namen": sorted(set(bauwerk_namen)),
        # WAS ALS UMFELD AUSGESCHLOSSEN WURDE, mit Namen. Ein faelschlich
        # ausgeschlossenes Bauteil verschwindet damit nicht still — es steht hier.
        "umfeld_namen": sorted(set(umfeld_namen)),
        # WAS ALS BESTAND HINAUSFIEL (auf-20261021-313 B1) — er steht in der Kontextmaske.
        "bestand_namen": sorted(set(bestand_aus)),
        "quelle": sorted({str(e["quelle"]) for e in tabelle
                          if e.get("quelle") is not None}),
        "muster": list(gelaende_muster),
        "methode": METHODE,
        "warnungen": warnungen,
        # BEFUNDE OHNE ABWEICHUNG (auf-20261023-345, S7): was die Maske tat, ohne dass etwas
        # auffällt — heute das Gelände, das die Datei selbst ausweist. Nicht in `warnungen`,
        # weil dort «leer heisst: nichts aufgefallen» gilt.
        "auskunft": auskunft,
    }


def _gelaende_quelle(gelaende_namen, zusatz_getroffen, rolle_getroffen) -> str:
    """``name`` | ``name+form`` | ``name+rolle`` | ``name+rolle+form`` — nach Wirkung.

    **«name» steht immer vorn**: Die Namensregel läuft immer, auch wenn sie nichts findet — so
    hiess es von Anfang an ``name+form``, auch wenn allein die Form den Boden fand. Dahinter
    steht, was **zusätzlich** gegriffen hat: ``+rolle`` (die glb weist den Knoten selbst als
    Boden aus), ``+form`` (ein übertragener Name der Formregel).

    *Angeglichen nach auf-20261021-318 (B2):* Bis dahin hiess es mit Rolle allein ``rolle`` —
    dieselbe Steine-Probe meldete ohne Rolle ``name+form`` und mit Rolle ``rolle``, als sei die
    Namensregel mit der Rolle verschwunden. Jetzt ``name+rolle``: dieselbe Form wie ``name+form``.
    """
    del gelaende_namen   # «name» steht immer; die Liste trägt die Wirkung im Befund selbst
    teile = ["name"]
    if rolle_getroffen:
        teile.append("rolle")
    if zusatz_getroffen:
        teile.append("form")
    return "+".join(teile)


def bauwerksmaske_aus_lauf(material_id_png, report, *,
                           gelaende_zusatz: Sequence[str] = (),
                           gelaende_muster: Sequence[str] = GELAENDE_MUSTER,
                           gelaende_erwartet: bool = True,
                           bestand_namen: Sequence[str] = (),
                           gelaende_rolle: Sequence[str] = ()) -> dict:
    """Wie :func:`bauwerksmaske`, aber von den beiden Dateien eines Blender-Laufs aus.

    Die dünne Schicht darüber — sie liest, sie deutet nicht. Dieselbe Trennung wie
    zwischen ``bildlesen`` und ``geometrie_qa``: Wer eine Maske aus Zahlen im Speicher
    braucht (Tests, andere Quellen, ein späterer Segmentierer), ruft
    :func:`bauwerksmaske` und braucht kein Dateisystem.

    Args:
        material_id_png: Pfad auf ``material_id.png`` aus dem Multipass.
        report: ``blender-report.json`` desselben Laufs — als Pfad oder als schon
            geladenes ``dict``. **Desselben Laufs**: Eine Tabelle aus einem anderen Lauf
            passte womöglich Farbe für Farbe und benennte trotzdem andere Bauteile, denn
            die Indizes hängen an der Objektliste der Szene. Das kann dieses Modul nicht
            prüfen, und darum steht es hier.

    Returns:
        Dasselbe Ergebnis wie :func:`bauwerksmaske`, ergänzt um ``breite``, ``hoehe`` und
        ``material_id_png`` — ohne die Masse liesse sich die Maske nicht wieder zu einem
        Bild zusammensetzen, und ohne den Pfad nicht mehr zurückverfolgen.

    Raises:
        MaskeError: Report unbrauchbar oder ohne Tabelle (siehe
            :func:`tabelle_aus_report`).
        aiimaging.bildlesen.BildError: Das PNG ist keines, ist beschädigt oder hat eine
            andere Bittiefe als 8.
    """
    tabelle = tabelle_aus_report(report)
    farben, breite, hoehe = lies_png_farben(material_id_png)
    ergebnis = bauwerksmaske(
        farben, tabelle,
        gelaende_muster=gelaende_muster, gelaende_erwartet=gelaende_erwartet,
        gelaende_zusatz=gelaende_zusatz, bestand_namen=bestand_namen,
        gelaende_rolle=gelaende_rolle,
    )
    ergebnis["breite"] = breite
    ergebnis["hoehe"] = hoehe
    ergebnis["material_id_png"] = str(material_id_png)
    # GEGLAETTET (Entscheid 77): Die Tiefe fuellt die Luecken der Umgebung; die Pruefung
    # blendet dieselben Punkte aus, sonst stuende dort Himmel im Soll und Laub im Bild.
    # Nur auf dem Kugel-Weg (13.10.2026, `kontext.wird_geglaettet`): Das Netz der
    # Splat-Bruecke hat echte Luecken, und dieselben Punkte wie im Bild sind dann die rohen.
    if ergebnis.get("kontext_pixel") and _wird_geglaettet(report):
        roh = ergebnis["kontext_pixel"]
        ergebnis["kontext_pixel"] = _umgebung_geschlossen(roh, farben, breite, hoehe)
        ergebnis["n_kontext_gefuellt"] = sum(ergebnis["kontext_pixel"]) - sum(roh)
    return ergebnis


def _wird_geglaettet(report) -> bool:
    """:func:`aiimaging.kontext.wird_geglaettet` — auch fuer einen Report als Pfad."""
    from aiimaging import kontext as _kontext
    if not isinstance(report, dict):
        try:
            report = json.loads(Path(report).read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError):
            return True                                  # wie bisher
    return _kontext.wird_geglaettet(report)


def _umgebung_geschlossen(roh, farben, breite: int, hoehe: int) -> list[bool]:
    """Die Umgebung mit geschlossenen Luecken — gefuellt nur auf Hintergrund-Punkten.

    Dieselbe Rechnung wie in ``bildschreiben.tiefe_exr_zu_png`` (dort fuer die Tiefe), damit
    Pruefung und Bild dieselben Punkte meinen (:func:`aiimaging.kontext.schliesse_umgebung`).
    """
    from aiimaging import kontext as _kontext
    frei = [(int(f[0]), int(f[1]), int(f[2])) == HINTERGRUND_FARBE for f in farben]
    return _kontext.schliesse_umgebung(roh, frei, breite, hoehe)


def umgebung_je_bildpunkt(bericht: dict) -> list[bool] | None:
    """Welche Bildpunkte die Umgebung (Splat) zeigt — aus Material-ID-Pass und Tabelle.

    ``None``, wenn es keine Umgebung, keinen Pass oder keine lesbare Tabelle gibt: Dann
    bleibt die Normierung der Tiefe die bisherige. Gebraucht von
    ``seams._tiefe_nachbearbeiten`` (``auf-20261008-271``: die Umgebung streckte die Skala).
    """
    png = (bericht or {}).get("material_id_png")
    tabelle = (bericht or {}).get("material_id_tabelle") or ()
    farben_kontext = set()
    for stelle, eintrag in enumerate(tabelle):
        if (isinstance(eintrag, dict)
                and str(eintrag.get("quelle", "")).strip().lower() == QUELLE_KONTEXT):
            try:
                farben_kontext.add(_farbe_aus_eintrag(eintrag, stelle))
            except MaskeError:
                return None
    if not png or not farben_kontext:
        return None
    try:
        farben, breite, hoehe = lies_png_farben(png)
    except Exception:                                  # noqa: BLE001 — dann wie bisher
        return None
    roh = [(int(f[0]), int(f[1]), int(f[2])) in farben_kontext for f in farben]
    if not any(roh):
        return None
    if not _wird_geglaettet(bericht):
        return roh
    return _umgebung_geschlossen(roh, farben, breite, hoehe)


def maske_aus_bericht(bericht: dict, *, gelaende_erwartet: bool = True,
                      gelaende_zusatz: Sequence[str] = (),
                      bestand_namen: Sequence[str] = (),
                      gelaende_rolle: Sequence[str] = ()) -> dict:
    """Die Bauwerksmaske aus dem Material-ID-Pass — oder eine benannte Lücke.

    **Warum ein Fehlschlag hier den Lauf nicht aufhält.** Die Maske ist die *zusätzliche*
    Messung, nicht die einzige; der Score über das ganze Bild entsteht ohnehin. Ein
    Auftrag, der an einer fehlenden Materialtabelle scheiterte, wäre ein Auftrag ohne
    Bild — und das ist teurer als eine ungemessene Zusatzfrage.

    **Warum er trotzdem nicht verschwindet.** Ohne diesen Befund sähe ein Lauf ohne Maske
    hinterher aus wie einer mit Maske und ohne Auffälligkeit. Genau diese Verwechslung
    ist der Grund, warum das ganze Modul die Dreiteilung durchhält.

    **Und warum ``gelaende_erwartet`` hier durchgereicht wird.** Ein reines Gebäude-IFC
    bringt **gar kein Gelände** mit — der eine ``IfcSite`` darin trägt keine Geometrie und
    taucht in der Ausgabe nicht auf (HomeStation, `BEFUND_2026-08-24_IFC-LESER.md`, an
    neun echten Dateien gemessen). Die Maske meldet dann «kein Gelände erkannt», und das
    ist ein **Fehlalarm und kein Befund**: Es fehlt nichts, es war nie welches da.

    Bis zum 24.08.2026 kam der Schalter hier nicht an — er stand in :mod:`aiimaging.maske`
    und war von aussen nicht erreichbar. Dieselbe Naht-Sache wie bei Brennweite und
    Geländestand: einstellbar im Modul, nicht im Betrieb.

    **``gelaende_zusatz`` wird aus demselben Grund gleich mit durchgereicht.** Ein
    Schalter, der nur im Modul steht, ist keiner — und er wäre hier besonders wertlos:
    Die Namen, die er aufnimmt, entstehen auf der Boxseite, also ausserhalb dieses
    Moduls. *Ein Weg, der an einer Stelle endet, an der niemand steht, ist kein Weg.*

    Returns:
        ``{maske, gemessen, grund, ...}``. ``maske`` ist ``None``, wenn sie sich nicht
        bauen liess — dann bleibt der Maskenweg in der QA ungemessen.
    """
    png = bericht.get("material_id_png")
    if not png:
        return {"maske": None, "gemessen": False, "grund": (
            "Kein Material-ID-Pass im Bericht. Ohne ihn gibt es keine Bauwerksmaske — und "
            "damit keine Antwort auf die Frage, ob im Bild überhaupt ein Bauwerk steht. "
            "Der Lauf geht weiter; die Frage bleibt UNGEMESSEN.")}
    try:
        gebaut = bauwerksmaske_aus_lauf(
            png, bericht, gelaende_erwartet=gelaende_erwartet,
            gelaende_zusatz=gelaende_zusatz, bestand_namen=bestand_namen,
            gelaende_rolle=gelaende_rolle)
    except Exception as fehler:        # noqa: BLE001 — siehe Docstring
        return {"maske": None, "gemessen": False, "grund": (
            f"Bauwerksmaske nicht baubar: {type(fehler).__name__}: {fehler}")}
    if gebaut.get("maske") is None:
        return dict(gebaut, gemessen=False, grund=" ".join(gebaut.get("warnungen") or [])
                    or "Die Geländeregel hat nicht gegriffen.")
    return dict(gebaut, gemessen=True, grund="")


__all__ = [
    "GELAENDE_MUSTER", "HINTERGRUND_FARBE", "METHODE", "MaskeError", "QUELLE_KONTEXT",
    "maske_aus_bericht",
    "bauwerksmaske", "bauwerksmaske_aus_lauf", "ist_gelaende", "tabelle_aus_report",
    # Video-Befund L4-5 (21.10.2026), unten:
    "BESTAND_MATERIAL_NAMEN", "KONTEXT_METHODE", "ist_bestand", "kontextmaske",
    "kontextmaske_aus_lauf", "kontext_vermerk",
]


# ═══════════════════════════════════════════════════════════════════════════════════════
# DIE KONTEXTMASKE — wo im Bild die Umgebung steht (Video-Befund L4-5, 21.10.2026)
# ═══════════════════════════════════════════════════════════════════════════════════════
#
# WARUM ES SIE GIBT. Im Demolauf vom 16.10.2026 wurden Bestand und Gelände als Ausweg
# ausgeblendet; die Varianten standen danach als Riegel im Leeren. Der Vorschlag: der
# Kontext (die nahen Bauten, das Umfeld, ein Splat) als EIGENE Maske, getrennt von der
# Bauwerksmaske, damit das Bildmodell ihn später gezielt bekommen kann — direkt gerendert
# oder mitgemalt, wie es der Architekt am Bild wählt (Entscheid 97a).
#
# WAS SIE IST — und was nicht. Sie ist eine ZWEITE Punktmenge neben der Bauwerksmaske, aus
# demselben Material-ID-Pass, ohne Zusatzkosten. Bis auf-20261021-313 zählte ein
# Bestandskörper aus KosmoOrbit (Material «Bestand», Knoten mit ``extras.role ==
# "existing"``) in der Bauwerksmaske mit, weil sein Name keine Geländeregel trifft. GEMESSEN
# in 313 A: 35,9 % der Bauwerksmaske, ``geom_iou`` 0,80 statt 0,66 ohne Bestand. Seither
# fällt er dort hinaus (:func:`bauwerksmaske`, ``bestand_namen``) und steht nur hier — die
# Schwellen, die an der Maske kalibriert sind, galten für Läufe ohne Bestand und bleiben.
#
# DREI QUELLEN, jede mit ihrem Namen im Ergebnis:
#   * ``splat``   — Einträge mit ``quelle: "kontext"`` (Entscheid 76), wie in der Bauwerksmaske.
#   * ``umfeld``  — die IFC-Klassen in :data:`UMFELD_KLASSEN` (Bäume, Nachbargebäude).
#   * ``bestand`` — das Bestandsmaterial von KosmoOrbit (:data:`BESTAND_MATERIAL_NAMEN`) oder
#     ein Knotenname, den die glb als Bestand trägt (``bestand_namen``, aus
#     ``kosmo_szene.bestand_in_glb``) — verglichen wie ein übertragener Geländename
#     (Gleichheit oder Gleichheit nach Blenders Dublettensuffix).

#: Der Materialname, den KosmoOrbit seinen Bestandskörpern gibt (``derive/gltf.ts``,
#: ``bestand: { name: 'Bestand' }``). Verglichen nach Kleinschreibung, mit Blenders
#: Dublettensuffix (``Bestand.001``). Kein Wortteil: «Bestandsaufnahme» ist kein Körper.
BESTAND_MATERIAL_NAMEN: tuple[str, ...] = ("bestand",)

KONTEXT_METHODE = ("Kontext = Material-ID-Pass, Einträge mit quelle 'kontext' (Splat), "
                   "Umfeld-Klassen und Bestandsmaterial bzw. Bestandsknoten; "
                   "Umfeld und Bestand zählen in der Bauwerksmaske nicht mit "
                   "(Bestand seit auf-20261021-313).")


def ist_bestand(name: str, bestand_namen: Sequence[str] = (),
                material_namen: Sequence[str] = BESTAND_MATERIAL_NAMEN) -> bool:
    """Ist dieser Tabelleneintrag ein Bestandskörper? Material «Bestand» oder ein Bestandsknoten."""
    roh = str(name).strip()
    klein = BLENDER_DUBLETTE.sub("", roh).lower()
    if klein in {m.lower() for m in material_namen}:
        return True
    return deckt_uebertragenen_namen(roh, bestand_namen)


def kontextmaske(farben: Sequence[Sequence[int]], tabelle: Sequence[dict], *,
                 bestand_namen: Sequence[str] = (),
                 gelaende_rolle: Sequence[str] = ()) -> dict:
    """Farben eines Material-ID-Passes + Tabelle → Kontextmaske. Ohne Dateizugriff.

    Returns:
        ``{maske, n_bildpunkte, n_kontext, anteil, quellen, namen, methode}``.
        ``maske`` ist ``None``, wenn kein einziger Bildpunkt Kontext zeigt — **nicht
        «leer», sondern «es gibt keinen»**: dann steht der Entwurf allein im Bild, und genau
        das ist der Befund (``n_kontext == 0``). ``quellen`` zählt die Bildpunkte je Quelle
        (``splat``/``umfeld``/``bestand``), ``namen`` nennt die Einträge.
    """
    if not tabelle:
        raise MaskeError("Leere material_id_tabelle — ohne Zuordnung Farbe → Name gibt es "
                         "keinen Kontext zu erkennen.")
    quelle_je_farbe: dict[tuple[int, int, int], str] = {}
    namen: dict[str, list[str]] = {"splat": [], "umfeld": [], "bestand": []}
    for stelle, eintrag in enumerate(tabelle):
        if not isinstance(eintrag, dict):
            continue
        farbe = _farbe_aus_eintrag(eintrag, stelle)
        name = str(eintrag.get("name", ""))
        if str(eintrag.get("quelle", "")).strip().lower() == QUELLE_KONTEXT:
            art = "splat"
        elif ist_umfeld(name) and not deckt_uebertragenen_namen(name, gelaende_rolle):
            # Ein Knoten mit Bodenrolle ist Gelaende, nicht Umfeld (R56, wie oben).
            art = "umfeld"
        elif ist_bestand(name, bestand_namen):
            art = "bestand"
        else:
            continue
        vorher = quelle_je_farbe.get(farbe)
        if vorher is not None and vorher != art:
            raise MaskeError(f"Farbkollision im Kontext: '{name}' trägt {farbe} wie ein Eintrag "
                             f"der Quelle {vorher!r}.")
        quelle_je_farbe[farbe] = art
        namen[art].append(name)
    zaehler = {"splat": 0, "umfeld": 0, "bestand": 0}
    maske: list[bool] = []
    for punkt in farben:
        if len(punkt) != 3:
            raise MaskeError(f"Bildpunkt mit {len(punkt)} statt 3 Werten.")
        art = quelle_je_farbe.get((int(punkt[0]), int(punkt[1]), int(punkt[2])))
        maske.append(art is not None)
        if art is not None:
            zaehler[art] += 1
    n = len(maske)
    n_kontext = sum(zaehler.values())
    return {
        "maske": maske if n_kontext else None,
        "n_bildpunkte": n,
        "n_kontext": n_kontext,
        "anteil": (n_kontext / n) if n else 0.0,
        "quellen": zaehler,
        "namen": {k: sorted(set(v)) for k, v in namen.items()},
        "methode": KONTEXT_METHODE,
    }


def kontextmaske_aus_lauf(material_id_png, report, *, bestand_namen: Sequence[str] = (),
                          gelaende_rolle: Sequence[str] = ()) -> dict:
    """Wie :func:`kontextmaske`, von den beiden Dateien eines Blender-Laufs aus (+ ``breite``/``hoehe``)."""
    tabelle = tabelle_aus_report(report)
    farben, breite, hoehe = lies_png_farben(material_id_png)
    ergebnis = kontextmaske(farben, tabelle, bestand_namen=bestand_namen,
                            gelaende_rolle=gelaende_rolle)
    ergebnis["breite"] = breite
    ergebnis["hoehe"] = hoehe
    return ergebnis


def kontext_vermerk(befund: dict | None, datei: str | None = None) -> dict | None:
    """Die Kurzform fürs Kameraurteil: Zahlen und Namen, ohne die Bildpunkte.

    ``None`` ohne Befund. Ein Befund ohne Kontext (``n_kontext == 0``) bleibt als Vermerk
    stehen — «der Entwurf steht allein im Bild» ist eine Auskunft, kein Fehlen.
    """
    if not befund:
        return None
    aus = {k: befund[k] for k in ("n_bildpunkte", "n_kontext", "quellen", "namen") if k in befund}
    aus["anteil"] = round(float(befund.get("anteil") or 0.0), 4)
    aus["allein"] = not befund.get("n_kontext")
    if datei:
        aus["datei"] = datei
    return aus
