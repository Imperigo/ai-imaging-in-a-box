"""KAMERAS — wo eine Kamera stehen muss, damit das Gebäude im Bild ist.

Warum dieses Modul existiert
----------------------------
Der Vorläufer KosmoVis hat diese Rechnung schon einmal gelöst, und zwar gut. Die
Bestandsaufnahme (``docs/BLENDER_ADDON_BESTAND_2026-08-18.md``, Teil A.1/A.2) hat sie
in 83 Modulen gefunden: ``archviz_pipeline_v6_camera_math.py`` und ihren Vorläufer
``archviz_camera.py``. Beide liegen jenseits einer ``import bpy``-Zeile, die zwei ihrer
vier Funktionen gar nicht brauchen. Dieses Modul ist der Nachbau der rechnenden Hälfte
diesseits der Grenze — mit den Verbesserungen, die beim Vergleich der beiden Fassungen
sichtbar wurden.

Was hier NICHT drin ist: der Verdeckungstest per Strahlenschuss. Der braucht die Szene
und gehört in den Runner. Was hier drin ist, ist seine **Schrittlogik** — die
Sichtprüfung wird als Funktion hereingereicht (``_sicht_frei``), damit der Ablauf ohne
Blender prüfbar bleibt. Das ist die Trennung, die der Bestand nicht macht.

Der Kameravertrag — eine Entscheidung, keine Fundsache
-------------------------------------------------------
Der Bestand trägt **drei unvereinbare Kameraverträge und drei Augenhöhen**:
``look_at`` gegen ``rotation_euler`` gegen ``azimut``/``elevation``; 1.70 m absolut
gegen 1.70 m über dem Gebäudefuss gegen 1.65 m. Das ist keine Rundung, sondern eine
andere Annahme über den Menschen im Bild. Hier gilt:

* **``blick_auf`` ist die führende Form.** Ein Blickziel ist erklärbar und unabhängig
  von Rotationskonventionen. Eine Blender-Rotation lässt sich daraus jederzeit ableiten;
  zurück geht es **nicht** eindeutig, weil ein Blickvektor keine Zielentfernung kennt.
  Wer die verlustbehaftete Form führt, kann die andere nie zurückgewinnen.
* **Die Augenhöhe misst 1.70 m — über dem GELÄNDE, nicht über der Nulllinie.**
  1.70 m, weil das ausgereifteste Verfahren des Bestands und die Mehrheit der
  Fundstellen es so halten.

  Der Bezugspunkt hat mich zuerst einen Irrtum gekostet, und der gehört hierher.
  Zunächst stand hier **absolut**, mit der Begründung: Der Betrachter steht auf dem
  Gelände und nicht auf der Unterkante der Hüllbox — bei einem Gebäude mit Untergeschoss
  sind das zwei verschiedene Orte. Das Argument stimmt und die Folgerung war falsch.
  Absolut heisst nämlich: über **z = 0**, und das ist nur dort das Gelände, wo das Modell
  zufällig auf Meereshöhe sitzt. Ein Bauwerk mit Fuss auf 400 m über Meer bekam eine
  Kamera auf 1.70 m — **400 Meter unter dem Erdgeschoss**. Aufgefallen an einem Test über
  die Höhenlage, nicht an einem Bild.

  Beide Bezüge sind also falsch, wenn man sie zum Naturgesetz macht. Richtig ist der
  **Geländestand**, und den kennt die Hüllbox nicht. Darum: ``gelaende_z`` ist ein
  Parameter. Wer ihn kennt, gibt ihn an. Ohne Angabe gilt die Unterkante der Hüllbox —
  die einzige Bodenreferenz, die in den Daten steckt, und im Zweifel um eine
  Geschosshöhe daneben statt um vierhundert Meter.

  Eine solche Angabe wird **nicht nachgeprüft** und darum auch so gemeldet
  (Bezugspunkt ``gesetzt``, «Geländeangabe … NICHT GEPRÜFT»), auf beiden Kamerawegen —
  Owner-Entscheid vom 22.09.2026.

Und ein vierter Vertrag, diesmal in einer anderen Sprache
---------------------------------------------------------
Seit dem 01.09.2026 ist bekannt, dass die Rechnung ein zweites Mal existiert: in
KosmoOrbit, als ``packages/kosmo-kernel/src/derive/kamera.ts``. Die beiden widersprechen
einander in zwei Punkten:

===============  ===============================  ===========================
Frage            ``kamera.ts``                    dieses Modul
===============  ===============================  ===========================
Augenhöhe        **1600 mm** über ``b.minZ``      **1700 mm** über *Gelände*
Standpunkte      2–3, im Quelltext benannt        12 gerechnet, 3 gewählt
Rahmung          fester Rückzug, ``fov`` 45–65    Bildwinkel + Eckentest
===============  ===============================  ===========================

**Dieses Modul führt.** Die Begründung ist nicht „hier steht mehr Code", sondern ein
Unterschied in der Sache:

1. **Der Streit um die Augenhöhe ist nicht der Streit, der zählt.** 1,70 gegen 1,60 m
   sind zehn Zentimeter. Der **Bezugspunkt** dagegen ist auf beiden Seiten ein anderer,
   und er ist unbegrenzt: ``kamera.ts`` misst von ``b.minZ``, dem tiefsten Punkt
   *irgendeiner* Geometrie — das ist ``huellbox_unterkante``, und
   :data:`aiimaging.komposition.BEZUGSPUNKTE` führt genau diesen Bezug mit
   ``verlaesslich: False``. Die Seite dort hat es selbst gemessen (P-AUGENHOEHE,
   26.08.2026): Bei einer 300 mm dicken Bodenplatte standen 1,30 m statt der
   versprochenen 1,60 m. Beim kommenden Projekt mit **zwei Untergeschossen** sind es
   mehrere Meter. Hier ist derselbe Bezug nur die *Rückfallebene*, und ``gelaende_z``
   ist ein Parameter — der Unterschied zwischen einer Annahme und einer Angabe.
2. **``blick_auf`` ist die verlustfreie Form** (siehe oben). ``kamera.ts`` führt
   ``position``/``target`` ebenso — hier gibt es also keinen Streit, und das ist der
   Grund, warum eine Übernahme in die andere Richtung überhaupt möglich ist.
3. **Der Eckentest fehlt drüben ganz.** Ein fester Rückzug (``max(spanne · 0,8; 4 m)``)
   beantwortet nicht, ob das Bauwerk im Bild steht; er nimmt es an. Dieses Modul rechnet
   es nach und meldet, wenn es nicht aufgeht (``unvollstaendig``).

**Was das für die andere Seite heisst** — und es ist ausdrücklich *keine* Aufforderung,
diesen Code dort nachzubauen: ``kamera.ts`` gehört zum Vertrag von KosmoOrbit und damit
in die Hand des ``cloud``-Workers. Nötig ist dort nur, was hier nicht entschieden werden
kann: dass die Augenhöhe einen **benannten Bezugspunkt** bekommt statt ``b.minZ``
stillschweigend, und dass der Vorschlag ihn mitliefert. Der Auftrag dazu liegt in
``auftraege/offen/``. Solange er offen ist, gilt: *Wo die beiden sich widersprechen,
gilt diese Datei — und der Widerspruch bleibt hier sichtbar stehen statt weggeräumt.*

Was dieses Modul bewusst *nicht* tut
------------------------------------
Es setzt keine Kamera. Es rechnet Positionen und gibt sie mit ihrer Begründung zurück.
Das Setzen ist Sache des Runners jenseits der Prozessgrenze.

Abhängigkeiten: keine. Reine stdlib, kein numpy, kein ``bpy`` (Regel 2), aus Python
heraus ohne jede Oberfläche aufrufbar (Regel 4).
"""
from __future__ import annotations

import bisect
import functools
import itertools
import math
import re
import time

from .torwaechter import _lies_bbox
# Kein Zirkelimport: `geometrie_qa` zieht selbst nur `math` und `collections.abc`
# und kennt `kameras` an keiner Stelle — am 12.09.2026 nachgesehen. Wäre es anders,
# stünde dieser Import in der Funktion.
from . import geometrie_qa

# --------------------------------------------------------------------------------------
# Die Zahlen, und warum sie so stehen
# --------------------------------------------------------------------------------------

#: Sensorbreite in Millimetern. 36 mm ist Kleinbild — die Bezugsgrösse, auf die sich
#: jede Brennweitenangabe in der Architekturfotografie stillschweigend bezieht.
SENSOR_BREITE_MM = 36.0

#: Vorgabe-Brennweite in Millimetern, Kleinbild.
#:
#: **35 mm ist eine SETZUNG des Owners (23.08.2026), keine Ableitung.** Er hat sie als
#: eigene Vorliebe benannt, und genau so steht sie hier — die Unterscheidung zwischen
#: „belegt" und „gesetzt" ist in diesem Projekt keine Formalie (siehe
#: :mod:`aiimaging.komposition`).
#:
#: **Die Recherche sagt etwas anderes, und das gehört danebengeschrieben:** Der
#: HABS-Objektivsatz ergibt umgerechnet 18/25/42/59 mm Kleinbild, und die heutige
#: Ratgeberliteratur trifft sich unabhängig davon bei 24–25 mm
#: (`docs/recherche/KOMPOSITION_AUSSEN.md` §4.2). Zwei unabhängige Quellen gegen eine
#: Vorliebe — die Vorliebe gewinnt, weil es das Bild des Owners ist, und der Widerspruch
#: bleibt sichtbar statt weggeräumt.
#:
#: Vorher stand hier 28 mm, hergeleitet aus dem KosmoVis-Bestand (V6 nutzt 28, der
#: Vorläufer 35). **Nachgemessen, was der Wechsel kostet:** Die Kamera steht rund 19 %
#: weiter weg (bei 15 m Bauhöhe 106 statt 90 m), der Füllgrad bleibt beim angeforderten
#: Wert, und der sichtbare Flächenanteil steigt sogar leicht (0.0623 → 0.0672), weil das
#: längere Objektiv weniger staucht. Kein Eckentest schlägt fehl, keine neue Warnung.
#:
#: **Einstellbar bleibt sie überall**: ``kamerasatz(brennweite_mm=…)``,
#: ``verarbeiter(brennweite_mm=…)``, ``--brennweite`` am Runner, und je Kamera über das
#: Feld ``brennweite_mm`` einer fremden ``CameraSpec``.
BRENNWEITE_MM = 35.0

#: Augenhöhe in Metern, gemessen **über dem Geländestand** — siehe Modulkopf.
#: Ohne bekannten Geländestand über der Unterkante der Hüllbox.
AUGENHOEHE_M = 1.70

#: Der Wortlaut der Warnung, wenn ``gelaende_z`` fehlt — siehe die lange Begründung am
#: Ende von :func:`kamerasatz`.
#:
#: Als Konstante und nicht als f-String an der Fundstelle, weil ein Test sie wiedererkennen
#: können muss, ohne den Satz abzuschreiben. *Eine Warnung, deren Wortlaut in zwei Dateien
#: steht, ist an einer davon bereits eine andere Warnung.*
GELAENDE_UNBEKANNT = (
    "GELAENDESTAND NICHT FESTSTELLBAR: 'gelaende_z' wurde nicht angegeben; als Boden gilt "
    "darum die Huellbox-Unterkante bei z = {fuss:.3f} m, die Kamera steht auf "
    "{auge_z:.3f} m ({augenhoehe:.2f} m darueber). Bei einem Bauwerk MIT Untergeschoss "
    "liegt diese Kante im Erdreich, und die Kamera steht dann im Keller — je Untergeschoss "
    "rund eine Geschosshoehe zu tief. Am 28.08.2026 gemessen: 3,238 m unter dem "
    "Erdgeschossfussboden und 12 mm ueber dem Kellerboden, gemeldet wurde nichts. Aus der "
    "Huellbox allein ist der Fall NICHT unterscheidbar — wer den Gelaendestand kennt, gibt "
    "ihn an (kamerasatz(gelaende_z=...), --gelaende-z am Runner)."
)

#: Anteil der Bildbreite, den das Gebäude füllen soll. Ein Wert unter 1 schiebt die Kamera
#: weiter weg und lässt Luft — das ist die „2/3-Komposition" als Zahl.
#:
#: **0.70 seit dem 25.08.2026 (Owner-Entscheid). Vorher 0.55, aus dem Bestand übernommen
#: und dort erprobt — aber gemessen zu wenig.**
#:
#: Der Anlass ist eine Messung der HomeStation (`auf-13`, 24.08.2026) und ein Befund
#: daraus, der beim Bauen von :func:`rahmungsverhaeltnis` anfiel: Das Geometrie-Tor
#: überschreitet die Schwelle erst zwischen **0,5991 und 0,6488** Bildbreite; bei 0,70
#: besteht **jeder von drei Startwerten** mit Abstand 0,301, bei 0,65 steht einer bei
#: 0,114. Die alte Vorgabe von 0,55 lag also **unter dem Knie** — auch dann, wenn gar kein
#: Gelände in der Szene war.
#:
#: **Das war die zweite Hälfte einer Erklärung, die eine Woche lang fehlte.** Dass die
#: Schwelle 0,65 als unerreichbar galt, lag zum einen an der Rahmung der ganzen Szene
#: statt des Bauwerks — und zum anderen daran, dass die Vorgabe selbst zu weit stand.
#:
#: **Was der Wechsel kostet, ist nachgerechnet und nicht geraten:** Der Abstand sinkt um
#: den Faktor 0,55/0,70 ≈ 0,79. Über drei Bauformen (Flachbau 8 m, Wohnhaus 15 m, Turm
#: 45 m) und alle zwölf Richtungen bleibt der Eckentest vollständig, und **kein einziger
#: Shift** überschreitet :data:`MAX_SHIFT_MM`. Der Preis ist gestalterisch: weniger
#: Umgebung, mehr Bauwerk — und das war die Frage, die der Owner entschieden hat.
DECKUNGSGRAD = 0.70

#: Sicherheitsrand beim Eckentest: 8 % des Bildes bleiben frei. Ohne ihn sitzt eine
#: Gebäudeecke rechnerisch genau auf der Bildkante — und liegt nach der ersten
#: Objektivverzeichnung draussen.
BILDRAND = 0.92

#: Das Blickziel liegt nicht auf Augenhöhe, sondern um diesen Anteil der Gebäudehöhe
#: darüber. Die Kamera kippt dadurch leicht nach oben, das Gebäude sitzt tiefer im Bild.
#: Der übliche Griff der Architekturfotografie.
ZIEL_ANTEIL_HOEHE = 0.20

#: Obergrenze für das Blickziel, als Anteil der Gebäudehöhe über dem Fuss.
#:
#: **Das Blickziel darf das Bauwerk nicht verlassen.** Ohne diese Schranke rechnet
#: ``AUGENHOEHE_M + dz · ZIEL_ANTEIL_HOEHE`` bei niedrigen Bauten ein Ziel ÜBER dem Dach:
#: Ein 2 m hoher Körper bekäme ein Ziel auf 2,1 m, die Kamera schaute über ihn hinweg, und
#: der Rahmen wäre zur Hälfte mit Boden und Himmel gefüllt. Am echten Blender-Lauf
#: aufgefallen (18.08.2026): 2,4 % der Bildpunkte trugen Tiefe.
#:
#: Für Gebäudemasse ändert die Schranke nichts — bei 20 m Höhe liegt das ungeschränkte
#: Ziel bei 5,7 m und die Schranke bei 10 m, es gewinnt weiterhin das erste. Sie greift
#: genau dort, wo die absolute Augenhöhe das Verfahren sonst aus dem Tritt bringt: bei
#: Bauten, die kaum höher sind als der Betrachter.
#:
#: Die Vorlage aus dem Bestand hat diese Schranke nicht. Sie ist dort nie aufgefallen,
#: weil nur echte Gebäude gerendert wurden.
ZIEL_HOECHSTANTEIL = 0.5

#: Mindestabstand zur Fassade in Metern, zusätzlich zur halben Grundrissseite. Verhindert,
#: dass die analytische Rechnung eine Kamera in die Wand stellt.
#:
#: **Bis zum 24.09.2026 stand hier 10,0 — und die Zahl hat mehr getan als ihr Zweck.**
#: Gesetzt, nie gemessen, und ihr einziger Grund steht im Satz oben: keine Kamera in der
#: Wand. Dafür sind 10 m ein Vielfaches des Nötigen, und bei kleinen Bauten entschied sie
#: statt des Bildwinkels über den Abstand. Gemessen an der HomeStation (`auf-20260924-164`):
#: Am synthetischen Testbau (8 × 5 × 3 m) standen die beiden Über-Eck-Kameras der
#: Automatik ``sSE`` und ``nNW`` auf der Untergrenze, füllten 63,9 % statt der verlangten
#: 70 % (:data:`DECKUNGSGRAD`, Owner-Entscheid 28.08.2026) — und der eigene Rahmungsriegel
#: (:data:`BILDBREITE_ABBRUCH` 0,65, gemessen) liess sie nicht rendern. **Zwei Regeln
#: desselben Moduls sperrten einander**, und zwei von drei Standardansichten gingen verloren.
#:
#: Nachgerechnet mit :func:`kamerasatz` über fünf Bauformen und alle zwölf Richtungen
#: (Protokoll Sitzung 71 §13):
#:
#:     Wandabstand     Kiosk 3×2   Pavillon 4×4   Testbau 8×5   ab 12 m Kante
#:     10 m (alt)      0,432       0,518          0,517–0,699   0,700
#:      3 m (neu)      0,699       0,699          0,697–0,700   0,700 (bitgleich)
#:
#: Mit 3 m greift die Untergrenze in keinem dieser Fälle mehr: Die Kameras stehen dann
#: mindestens 6,2 m vor der nächsten Fassade, der Bildwinkel entscheidet, und der
#: Objektivversatz bleibt weit unter :data:`MAX_SHIFT_MM` (höchstens 2,2 mm). Für Bauten ab
#: rund 12 m Kante ändert sich nichts. **Die Rahmungsschwelle wurde NICHT gesenkt** — sie
#: ist gemessen; gesenkt wurde eine Zahl, die nie eine Messung war.
WANDABSTAND_M = 3.0

#: Seitlicher Versatz bei frontalen Ansichten, als Anteil der Gebäudebreite. Eine exakt
#: mittige Frontale ist symmetrisch und damit bildlich tot.
FRONTAL_VERSATZ = 0.10

#: Vorgabe für ``bias_grad`` — siehe ``richtungen``.
BIAS_GRAD = 35.0

# --------------------------------------------------------------------------------------
# Waagrechte Kamera und Shift — die einzige verbindliche Regel des Fachs
# --------------------------------------------------------------------------------------

#: Die Kamera kippt, um zu rahmen. Bisheriger und **weiterhin vorgegebener** Modus.
#:
#: Er verletzt die einzige institutionell verbindliche Regel der Architekturfotografie
#: (HABS/NPS: senkrechte Kanten bleiben senkrecht). Er bleibt trotzdem die Vorgabe, weil
#: ein Wechsel **jede bisher gemessene Aufnahme** verändern würde und am Gerät gemessen
#: ist, dass er dem Tiefenschätzer nichts nimmt (``auf-20260822-29``: über Eck −0,9835
#: gekippt gegen −0,9650 waagrecht, alle drei innerhalb von 0,019).
#:
#: **Seit dem 23.08.2026 ist er nicht mehr die Vorgabe** — siehe :data:`MODUS_SHIFT`.
#: Er bleibt vollständig erhalten und ist mit ``modus=MODUS_GEKIPPT`` zu haben: Jede vor
#: diesem Tag gemessene Aufnahme ist damit weiterhin bitgleich reproduzierbar, und
#: ``auf-33`` hat genau das nachgewiesen.
#:
#: **Wieviel er kippt — nachgemessen, zweimal, und beide Male anders als behauptet.**
#:
#: Vier Dokumente dieses Projekts sagten „`kameras.py` kippt 9,46°". Diese Zahl ist
#: ``atan(0.20 / 1.2)`` und gilt bei einem Abstand von **1,2 × Gebäudehöhe** — einem
#: Abstand, den :func:`kamerasatz` nie einnimmt (``DECKUNGSGRAD`` stellt die
#: Kamera auf 2,5–5,5 × Gebäudehöhe).
#:
#: Meine Richtigstellung vom 23.08. lautete **1,92°–4,70°** und war ebenfalls zu eng.
#: Gemessen hatte ich über vier Gebäudehöhen und **zwei** Formate — quer und quadratisch.
#: Die HomeStation fuhr am selben Tag ein Hochformat (``auf-33``) und mass **5,985°**.
#: Über flache Bauten, hohe Türme und drei Formate hinweg liegt die Spanne bei
#: **−0,51° bis +5,98°**; negativ, weil ``ZIEL_HOECHSTANTEIL`` das Blickziel bei
#: niedrigen Bauten unter die Augenhöhe holt und die Kamera dann leicht nach unten sieht.
#:
#: Die Lehre ist nicht die Zahl, sondern der Weg dorthin: **Eine Spanne, die aus einer
#: Stichprobe stammt, ist eine Aussage über die Stichprobe.** Ich hatte die negativen
#: Werte am 3-m-Bau sogar gesehen und sie nicht in die genannte Spanne aufgenommen.
MODUS_GEKIPPT = "gekippt"

#: Die Kamera bleibt waagrecht, das Objektiv wird verschoben. Der normgerechte Weg.
#:
#: **Seit dem 23.08.2026 die Vorgabe** (Owner-Entscheid, unter der Bedingung, dass
#: ``auf-33`` das Verhalten am Gerät bestätigt — was es getan hat).
#:
#: **Was er kostet und was er bringt, ist gemessen und nicht behauptet:** Er bringt
#: senkrechte Senkrechte — und er bringt der Bildqualität nach heutigem Stand *nichts*
#: (``auf-20260822-29``). Wer ihn wählt, wählt die Norm, nicht eine bessere Zahl.
#:
#: **Am Gerät nachgewiesen** (``auf-33``, 23.08.2026), in fünf Fällen:
#:
#: * **Die Senkrechten werden senkrecht.** Gekippt weichen die senkrechten
#:   Gebäudekanten um **0,47°–0,98°** von der Bildsenkrechten ab, geshiftet um
#:   **0,004°–0,016°** — und das ist der Rauschboden der Messung.
#: * **Der Umbau war additiv, bis auf das letzte Bit.** Der Stand vor dem Umbau, der
#:   danach und HEAD mit ``--brennweite=28`` liefern bildpunktgleiche Tiefen-, Beauty-
#:   und Material-ID-Ausgaben. Was sich änderte, war die Brennweite, nicht der Umbau.
#: * **Die Rahmung bleibt.** Der Flächenanteil ändert sich um 0,02 %, 2,45 % und 5,05 %
#:   relativ — und in allen drei Fällen rahmt der Shift *grosszügiger*, nicht enger.
#: * **Blender bildet mit genau der Kamera ab, die wir meinen:** Eine unabhängige
#:   Lochkamera-Rechnung trifft die gekippten Kantenwinkel auf 0,004°.
MODUS_SHIFT = "shift"

#: Beide, in der Reihenfolge ihrer Vorgabe.
MODI = (MODUS_GEKIPPT, MODUS_SHIFT)

#: Grösster Shift eines wirklichen Kleinbild-Shift-Objektivs, in Millimetern.
#:
#: **Belegt** (`docs/recherche/KOMPOSITION_AUSSEN.md`, §2): 11 mm ist der übliche
#: Höchstwert von PC/TS-E-Objektiven, neuere Modelle erreichen 12 mm. Die Grenze ist
#: physikalisch — jenseits davon reicht der **Bildkreis** des Objektivs nicht mehr.
#:
#: Unsere Kamera ist gerechnet und kennt diese Grenze nicht; sie könnte beliebig
#: schieben. Genau darum steht die Zahl hier: Ein Bild jenseits von 12 mm ist mit einer
#: wirklichen Kamera nicht aufnehmbar, und die Behauptung „so fotografiert man
#: Architektur" hört dort auf zu gelten. Gemeldet wird das, nicht verboten — die Grenze
#: ist eine Aussage über Objektive, keine über Geometrie.
#:
#: **Für unsere Kameras ist sie bequem eingehalten:** über dieselben vier Gebäudehöhen
#: und zwölf Richtungen gemessen, verlangt der Shift-Modus **0,94–2,30 mm**, also weniger
#: als ein Fünftel des Verfügbaren. Das ist die andere Seite des weiten Abstands aus
#: :data:`MODUS_GEKIPPT`: Wer weit weg steht, muss wenig schieben. Der normgerechte Modus
#: ist damit nicht eine Annäherung an das Machbare, sondern deutlich innerhalb davon.
MAX_SHIFT_MM = 12.0

#: Ab welchem Anteil der ungeschobenen Rahmengrenze eine Rahmenhälfte als entartet gilt.
#:
#: Siehe die Begründung in :func:`ecken_im_bild`: Der Fall „Achse genau auf der
#: Rahmenkante" ist bei 12 mm Shift im Querformat exakt erreicht, und ein Gleitkomma-ULP
#: entscheidet sonst zwischen einer Meldung und einer Zahl mit sechzehn Stellen.
DEGENERIERT_ANTEIL = 1e-9



#: Das Band, in dem eine Perspektive **augenhoch** heisst — in Metern über Geländestand.
#:
#: **Gemessen wird gegen ein Band und nicht gegen einen Punkt.** :data:`AUGENHOEHE_M` ist
#: die Höhe, in der dieses Projekt seine eigenen Kameras SETZT. Sie taugt nicht als
#: Prüfung fremder Standpunkte: Eine Kamera bei 1.62 m ist augenhoch, ohne 1.70 zu sein,
#: und eine Prüfung auf Gleichheit würde sie verwerfen. Die Untergrenze steht bei 1.60 m,
#: die Obergrenze bei der eigenen Setzhöhe.
#:
#: **Warum diese Prüfung nichts abbricht.** Eine Vogelperspektive ist mit Absicht nicht
#: augenhoch, und für sie gibt es bereits eine eigene Regel (die Kamera über dem Dach).
#: Was hier fehlte, war die andere Richtung: Bis zum 03.09.2026 konnte niemand sagen,
#: **wieviele** der bestellten augenhohen Perspektiven auch welche waren. Bestellt waren
#: drei; Demolauf 16 und 17 lieferten zwei Standpunkte, von denen genau einer auf
#: Augenhöhe stand — und keine Zahl im Lauf sagte das.
AUGENHOEHE_BAND_M = (1.60, AUGENHOEHE_M)


#: Toleranz der Bandgrenzen in Metern (Ergebnis auf-20261022-341, b).
#:
#: **Der Anlass:** Die Auto-Kameras stehen 1,70 m über ihrem Bezug, gesetzt mit
#: :data:`AUGENHOEHE_M` — und gemeldet wurde ``1.7000000059604645``, «zu hoch». Blender
#: speichert Orte in einfacher Genauigkeit (float32), und schon ``1.3 + 0.4`` ist in Python
#: ``1.7000000000000002``. Eine Bandgrenze, die die eigene Setzhöhe wegen der letzten Stelle
#: verwirft, prüft das Zahlenformat und nicht den Standpunkt. 0,1 mm ist weit unter allem, was
#: im Bild zu sehen ist, und weit über dem Rechenrauschen — auch bei Landeskoordinaten
#: (float32 um 400 m: rund 3·10⁻⁵ m). Dieselbe Art Grenze wie
#: ``GLAS_RAUHEIT_TOLERANZ`` im Blender-Runner.
AUGENHOEHE_TOLERANZ_M = 1e-4

#: Wie die Bezüge im Satz heissen — der Name aus ``gelaende_bezug`` bzw.
#: ``komposition.BEZUGSPUNKTE``, in Worten. Bis zum 23.10.2026 hiess hier JEDER Bezug
#: «ueber Gelaende», auch die Hüllbox-Unterkante (Ergebnis 341, a).
BEZUG_IM_SATZ = {
    "terrain_an_kamera": "dem Gelaende am Standpunkt",
    "huellbox_unterkante": "der Huellbox-Unterkante",
    "gesetzt": "dem gesetzten Gelaendestand (gelaende_z)",
    "okff": "OK EG (referenzpunkt 'okff' der Bestellung)",
    "weltnull": "Weltnull (referenzpunkt 'weltnull' der Bestellung)",
    "gelaende_in_der_naehe": "dem Gelaende in der Naehe",
}

#: Wie weit das «Gelände in der Nähe» vom Standpunkt weg liegen darf, damit es als Bezug der
#: Augenhöhe zählt (Ergebnis auf-20261023-343, 2). **Gesetzt, nicht gemessen:** Am Demohaus
#: reicht die Geländefläche 8 m über das Haus hinaus, die Kameras stehen 26–34 m vom Blickziel;
#: 50 m deckt das mit Abstand und schliesst eine Fläche am anderen Ende eines Grossmodells aus.
#: Der Abstand steht in jedem Satz, der sich auf diesen Bezug stützt.
GELAENDE_NAHE_MAX_M = 50.0

#: Die Reihenfolge der Bezüge für das Urteil der Augenhöhe (Ergebnis auf-20261023-343, 2): der
#: erste vorhandene gilt. Dokumentiert als Konstante, damit eine Probe sie wiedererkennt.
BEZUGSFOLGE_AUGENHOEHE = ("terrain_an_kamera", "referenzpunkt", "gelaende_in_der_naehe",
                          "huellbox_unterkante")


def _endliche_zahl(wert) -> float | None:
    """``wert`` als endliche Zahl — oder ``None`` (auch für ``True``/``False``)."""
    if isinstance(wert, bool) or not isinstance(wert, (int, float)):
        return None
    wert = float(wert)
    return wert if math.isfinite(wert) else None


def gelaende_hoehe_am_punkt(flaechen, x: float, y: float) -> float | None:
    """Die Höhe der obersten Fläche genau über/unter ``(x, y)`` — oder ``None``.

    **Wozu (Ergebnis auf-20261022-341, a):** Die Auto-Kameras stehen 1,70 m über der
    Hüllbox-Unterkante (Bodenplatte, −0,40 m). Das Gelände vor dem Haus liegt bei −0,02 m —
    das Auge also 1,32 m darüber. Die Prüfung kannte diese Zahl nicht und urteilte «zu hoch»,
    obwohl der Standpunkt eher zu tief steht. Hier wird sie **gemessen**: an den Flächen der
    Objekte, die als Gelände erkannt sind, genau an der Stelle der Kamera.

    Reine Arithmetik, kein ``bpy`` (Regel 2): Der Runner reicht die Flächen in Weltkoordinaten
    herein. Senkrechte Flächen (eine Schürze) haben im Grundriss keine Fläche und zählen nicht;
    liegen mehrere Flächen übereinander, gilt die oberste — auf ihr steht man.

    Args:
        flaechen: je Fläche die Eckpunkte ``(x, y, z)`` (drei oder mehr, Z oben); Vielecke
            werden als Fächer zerlegt.
        x, y: der Grundrisspunkt.

    Returns:
        die Höhe in Metern, oder ``None``, wenn keine Fläche über dem Punkt liegt.
    """
    x, y = float(x), float(y)
    rand = 1e-9
    beste = None
    for flaeche in flaechen or ():
        punkte = [(float(p[0]), float(p[1]), float(p[2])) for p in flaeche]
        if len(punkte) < 3:
            continue
        if (x < min(p[0] for p in punkte) - rand or x > max(p[0] for p in punkte) + rand
                or y < min(p[1] for p in punkte) - rand or y > max(p[1] for p in punkte) + rand):
            continue
        a = punkte[0]
        for b, c in zip(punkte[1:-1], punkte[2:]):
            det = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1])
            if abs(det) < 1e-12:
                continue
            l1 = ((b[1] - c[1]) * (x - c[0]) + (c[0] - b[0]) * (y - c[1])) / det
            l2 = ((c[1] - a[1]) * (x - c[0]) + (a[0] - c[0]) * (y - c[1])) / det
            l3 = 1.0 - l1 - l2
            if min(l1, l2, l3) < -rand:
                continue
            z = l1 * a[2] + l2 * b[2] + l3 * c[2]
            beste = z if beste is None else max(beste, z)
    return beste


def gelaende_naechster_punkt(flaechen, x: float, y: float) -> dict | None:
    """Der Punkt der Geländefläche, der ``(x, y)`` im Grundriss am nächsten liegt — mit Höhe.

    **Wozu (Ergebnis auf-20261023-343, 2):** Die Geländefläche des Demohauses reicht 8 m über
    das Haus hinaus, die Kameras stehen weiter weg. :func:`gelaende_hoehe_am_punkt` findet dort
    nichts, und das Urteil fiel auf die Hüllbox-Unterkante zurück (−0,40 statt −0,02) — die
    Auto-Kamera auf 1,32 m über dem Boden hiess «augenhoch». Hier wird die Höhe am nächsten
    Rand der Fläche gemessen, und der Abstand dazu steht daneben. Das ist **nicht** das
    Gelände am Standpunkt und heisst darum «Gelaende in der Naehe».

    Reine Arithmetik wie :func:`gelaende_hoehe_am_punkt` (Regel 2). Liegt der Punkt über einer
    Fläche, ist der Abstand 0. Senkrechte Flächen zählen nicht.

    Returns:
        ``{z, abstand_m, punkt}`` oder ``None``, wenn keine waagrecht ausgedehnte Fläche da ist.
    """
    x, y = float(x), float(y)
    beste = None
    for flaeche in flaechen or ():
        punkte = [(float(p[0]), float(p[1]), float(p[2])) for p in flaeche]
        if len(punkte) < 3:
            continue
        a = punkte[0]
        for b, c in zip(punkte[1:-1], punkte[2:]):
            det = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1])
            if abs(det) < 1e-12:
                continue                       # senkrecht oder entartet: keine Grundrissfläche
            innen = gelaende_hoehe_am_punkt([(a, b, c)], x, y)
            if innen is not None:
                kandidat = (0.0, innen, (x, y))
            else:
                kandidat = None
                for p, q in ((a, b), (b, c), (c, a)):
                    dx, dy = q[0] - p[0], q[1] - p[1]
                    laenge2 = dx * dx + dy * dy
                    t = 0.0 if laenge2 <= 0.0 else max(0.0, min(1.0, (
                        (x - p[0]) * dx + (y - p[1]) * dy) / laenge2))
                    px, py = p[0] + t * dx, p[1] + t * dy
                    d = math.hypot(x - px, y - py)
                    if kandidat is None or d < kandidat[0] - 1e-9:
                        kandidat = (d, p[2] + t * (q[2] - p[2]), (px, py))
            if (beste is None or kandidat[0] < beste[0] - 1e-9
                    or (abs(kandidat[0] - beste[0]) <= 1e-9 and kandidat[1] > beste[1])):
                beste = kandidat
    if beste is None:
        return None
    return {"z": beste[1], "abstand_m": beste[0], "punkt": [beste[2][0], beste[2][1]]}


#: Wie weit das Auge neben der bestellten Augenhöhe über dem Gelände stehen darf, ohne dass die
#: Kamera neu gestellt wird, und wie hoch es dabei mindestens über dem Gelände steht (A1596,
#: Entscheid der Steuerung vom 23.12.2026). Am Demohaus sind es 0,38 m: Dort bleibt das Bild gleich.
AUGENHOEHE_SPIEL_M = 0.5
AUGENHOEHE_MINDESTENS_M = 1.0

#: Steiler als das (Höhe je Meter) steht niemand: die Flanke eines Geländekörpers, kein Boden.
GELAENDE_STEIL = 1.0

_SPIEL_BODENLINIE_M = 0.1
_UEBER_DEM_HAUSFUSS_M = 0.5
_HAUS_MINDESTENS_M = 0.5
_UNTER_DEM_DACH_M = 2.5


def gelaende_dreiecke(flaechen) -> list:
    """Die Geländeflächen als Dreiecke aus Zahlentripeln, Vielecke als Fächer."""
    aus = []
    for flaeche in flaechen or ():
        punkte = [(float(p[0]), float(p[1]), float(p[2])) for p in flaeche]
        aus.extend((punkte[0], b, c) for b, c in zip(punkte[1:-1], punkte[2:]))
    return aus


class Gelaendenetz(list):
    """Die Dreiecke des Geländes mit einem Gitter im Grundriss (A1604).

    Es bleibt eine Liste in derselben Reihenfolge und ergibt dieselben Zahlen. Nur sucht, wer nach einem
    Punkt oder einer Strecke fragt, nicht jedes Mal alle Dreiecke ab.
    """

    def __init__(self, dreiecke=()):
        super().__init__(dreiecke)
        self.merk: dict = {}
        self._felder: dict = {}
        self._gross: list[int] = []
        kaesten = [(min(a[0], b[0], c[0]), min(a[1], b[1], c[1]), max(a[0], b[0], c[0]), max(a[1], b[1], c[1]))
                   for a, b, c in self]
        self.rand = tuple(f((k[i] for k in kaesten), default=0.0) for i, f in enumerate((min, min, max, max)))
        weite = max(self.rand[2] - self.rand[0], self.rand[3] - self.rand[1])
        self._feld = max(weite / max(1, min(512, int(math.sqrt(len(self) / 2.0)))), 1e-3)
        for n, (x0, y0, x1, y1) in enumerate(kaesten):
            i0, j0, i1, j1 = self._nummer(x0, 0), self._nummer(y0, 1), self._nummer(x1, 0), self._nummer(y1, 1)
            if (i1 - i0 + 1) * (j1 - j0 + 1) > 256:
                self._gross.append(n)           # liegt fast überall und wird immer mitgeprüft
                continue
            for i in range(i0, i1 + 1):
                for j in range(j0, j1 + 1):
                    self._felder.setdefault((i, j), []).append(n)

    def _nummer(self, wert: float, achse: int) -> int:
        return math.floor((wert - self.rand[achse]) / self._feld)

    def _aus(self, felder) -> list:
        nummern = set(self._gross)
        for f in felder:
            nummern.update(self._felder.get(f, ()))
        return [self[n] for n in sorted(nummern)]

    def im_rechteck(self, x0: float, y0: float, x1: float, y1: float) -> list:
        """Alle Dreiecke, die das Rechteck berühren, und einige daneben."""
        x0, y0, x1, y1 = (max(x0, self.rand[0]), max(y0, self.rand[1]), min(x1, self.rand[2]), min(y1, self.rand[3]))
        # Ein Feld mehr nach jeder Seite: Wer genau auf einer Gitterlinie steht, zählt so immer mit.
        return self._aus((i, j) for i in range(self._nummer(x0, 0) - 1, self._nummer(x1, 0) + 2)
                         for j in range(self._nummer(y0, 1) - 1, self._nummer(y1, 1) + 2))

    def an_der_strecke(self, von, nach) -> list:
        """Alle Dreiecke in den Feldern, durch die die Strecke führt, und in den Feldern daneben."""
        (x0, y0), (x1, y1) = sorted((tuple(von[:2]), tuple(nach[:2])))
        felder = set()
        for i in range(max(self._nummer(x0, 0) - 1, -1), min(self._nummer(x1, 0) + 1, self._nummer(self.rand[2], 0) + 1) + 1):
            links, rechts = (self.rand[0] + (i + k) * self._feld for k in (-1, 2))
            a, b = (min(max((g - x0) / (x1 - x0), 0.0), 1.0) if x1 - x0 > 1e-12 else k
                    for g, k in ((links, 0.0), (rechts, 1.0)))
            unten, oben = sorted((y0 + a * (y1 - y0), y0 + b * (y1 - y0)))
            felder.update((i, j) for j in range(self._nummer(max(unten, self.rand[1]), 1) - 1,
                                                self._nummer(min(oben, self.rand[3]), 1) + 2))
        return self._aus(felder)


def _grundriss_flaeche(d) -> float:
    a, b, c = d
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _steil(d) -> bool:
    a, b, c = d
    u, v = [b[i] - a[i] for i in range(3)], [c[i] - a[i] for i in range(3)]
    quer = math.hypot(u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2])
    return quer > GELAENDE_STEIL * abs(_grundriss_flaeche(d))


def _schichten(dreiecke, x: float, y: float) -> list:
    """Jede Geländefläche über und unter ``(x, y)``: ``[(z, steil)]``, von unten nach oben."""
    aus = {}
    if isinstance(dreiecke, Gelaendenetz):
        dreiecke = dreiecke.im_rechteck(x, y, x, y)
    for d in dreiecke:
        z = gelaende_hoehe_am_punkt((d,), x, y)
        if z is not None:
            aus[round(z, 6)] = _steil(d)
    return sorted(aus.items())


def _entlang(dreiecke, von, nach) -> list:
    """Nur die Dreiecke, über die die Strecke ``von`` → ``nach`` im Grundriss führt."""
    (x0, y0), (x1, y1) = von[:2], nach[:2]
    links, rechts, unten, oben = min(x0, x1), max(x0, x1), min(y0, y1), max(y0, y1)
    dx, dy, aus = x1 - x0, y1 - y0, []
    if isinstance(dreiecke, Gelaendenetz):
        dreiecke = dreiecke.an_der_strecke((x0, y0), (x1, y1))
    for d in dreiecke:
        (ax, ay, _), (bx, by, _), (cx, cy, _) = d
        if (max(ax, bx, cx) < links or min(ax, bx, cx) > rechts
                or max(ay, by, cy) < unten or min(ay, by, cy) > oben):
            continue
        seiten = [dx * (py - y0) - dy * (px - x0) for px, py in ((ax, ay), (bx, by), (cx, cy))]
        if min(seiten) <= 1e-9 and max(seiten) >= -1e-9:
            aus.append(d)
    return aus


def _trifft(d, von, nach) -> bool:
    """Schneidet die Strecke dieses Dreieck, auch ein senkrechtes?"""
    a, b, c = d
    e1, e2 = [b[i] - a[i] for i in range(3)], [c[i] - a[i] for i in range(3)]
    r = [nach[i] - von[i] for i in range(3)]
    p = (r[1] * e2[2] - r[2] * e2[1], r[2] * e2[0] - r[0] * e2[2], r[0] * e2[1] - r[1] * e2[0])
    det = sum(e1[i] * p[i] for i in range(3))
    if abs(det) < 1e-12:
        return False
    t = [von[i] - a[i] for i in range(3)]
    u = sum(t[i] * p[i] for i in range(3)) / det
    q = (t[1] * e1[2] - t[2] * e1[1], t[2] * e1[0] - t[0] * e1[2], t[0] * e1[1] - t[1] * e1[0])
    v = sum(r[i] * q[i] for i in range(3)) / det
    w = sum(e2[i] * q[i] for i in range(3)) / det
    return u >= -1e-9 and v >= -1e-9 and u + v <= 1 + 1e-9 and 1e-6 < w < 1 - 1e-6


def _proben(von, nach) -> list[float]:
    n = max(40, min(400, int(math.hypot(nach[0] - von[0], nach[1] - von[1]) / 0.5)))
    return [i / n for i in range(1, n + 1)]


def _versperrt(dreiecke, von, nach) -> bool:
    return any(_trifft(d, von, nach) for d in _entlang(dreiecke, von, nach))


def _sieht(dreiecke, von, nach) -> bool:
    """Führt der Blick ``von`` → ``nach`` durch die Luft über dem Gelände?

    Er darf keine Geländefläche treffen, und wo Gelände ist, liegt welches unter ihm. Das Zweite
    fängt den Blick von unten durch das Loch, das im Gelände um das Haus ausgespart ist.
    """
    if _versperrt(dreiecke, von, nach):
        return False
    nah = _entlang(dreiecke, von, nach)
    for t in _proben(von, nach):
        x, y, z = (von[i] + t * (nach[i] - von[i]) for i in range(3))
        lagen = _schichten(nah, x, y)
        if lagen and lagen[0][0] > z:
            return False
    return True


def _boden_am_haus(dreiecke, haus) -> float | None:
    """Auf welcher Höhe das Gelände rund ums Haus liegt: der Median aus 16 Richtungen.

    Je Richtung zählt die oberste Fläche nahe der Hauskante. Eine Platte auf einer Seite oder
    ein tiefer Rest verschiebt den Median nicht.
    """
    (x0, y0), (x1, y1) = haus[0][:2], haus[1][:2]
    netz = dreiecke if isinstance(dreiecke, Gelaendenetz) else None
    if netz is not None and (x0, y0, x1, y1) in netz.merk:
        return netz.merk[x0, y0, x1, y1]
    mitte = ((x0 + x1) / 2.0, (y0 + y1) / 2.0)
    werte = []
    for weite in (10.0, 30.0, 100.0):
        nah = [d for d in (dreiecke if netz is None else
                           netz.im_rechteck(x0 - weite, y0 - weite, x1 + weite, y1 + weite))
               if max(p[0] for p in d) >= x0 - weite and min(p[0] for p in d) <= x1 + weite
               and max(p[1] for p in d) >= y0 - weite and min(p[1] for p in d) <= y1 + weite]
        neu = []
        for k in range(16):
            c, s = math.cos(k * math.pi / 8), math.sin(k * math.pi / 8)
            kante, ende = (min(((x1 - x0) / 2.0 + w) / abs(c) if abs(c) > 1e-9 else math.inf,
                               ((y1 - y0) / 2.0 + w) / abs(s) if abs(s) > 1e-9 else math.inf)
                           for w in (0.1, weite))
            strahl = _entlang(nah, mitte, (mitte[0] + c * ende, mitte[1] + s * ende))
            lagen = [_schichten(strahl, mitte[0] + c * r, mitte[1] + s * r)
                     for r in (kante + i * (ende - kante) / 20.0 for i in range(21))]
            oben = [lage[-1][0] for lage in lagen if lage]
            if oben:
                neu.append(max(oben))
        werte = neu or werte
        if len(werte) >= 8:
            break
    ergebnis = sorted(werte)[len(werte) // 2] if werte else None
    if netz is not None:
        netz.merk[x0, y0, x1, y1] = ergebnis
    return ergebnis


def _hausmitte(dreiecke, haus) -> tuple:
    """Die Mitte des Hausteils über dem Gelände.

    Nicht die Mitte der ganzen Box: Mit tiefen Untergeschossen liegt die selbst unter dem Boden, und
    eine Kamera in der Erde «sähe» das Haus.
    """
    lo, hi = [[float(v) for v in p] for p in haus]
    boden = _boden_am_haus(dreiecke, (lo, hi))
    fuss = lo[2] if boden is None else max(lo[2], min(boden, hi[2] - _HAUS_MINDESTENS_M))
    return ((lo[0] + hi[0]) / 2.0, (lo[1] + hi[1]) / 2.0, (fuss + hi[2]) / 2.0)


def _folge(dreiecke, punkte, z: float) -> list:
    """Dem Boden von der Höhe ``z`` aus über ``punkte`` nachgehen: je Punkt ``(z, liegt zuoberst)``.

    ``None``, wo keine Fläche in Reichweite eines Schritts liegt. ``punkte`` liegen höchstens 0,5 m
    auseinander, ein Schritt steigt höchstens 1 m.
    """
    aus = []
    for nach in punkte[1:]:
        lagen = [lage for lage, _ in _schichten(dreiecke, *nach)]
        neu = min(lagen, key=lambda lage: abs(lage - z), default=None)
        if neu is None or abs(neu - z) > 1.0:
            aus.append(None)
            continue
        z = neu
        aus.append((z, neu == lagen[-1]))
    return aus


def _teile(von, nach) -> list:
    """Die Strecke in Schritten von höchstens 0,5 m, mit beiden Enden."""
    n = max(1, math.ceil(math.hypot(nach[0] - von[0], nach[1] - von[1]) / 0.5))
    return [tuple(von[i] + k / n * (nach[i] - von[i]) for i in range(2)) for k in range(n + 1)]


def _ist_boden_ums_haus(dreiecke, von, z: float, haus) -> bool:
    """Ist die Fläche auf der Höhe ``z`` bei ``von`` der Boden rund ums Haus?

    So unterscheidet sich der Boden unter einem Vordach von einer Schicht unter der Erde: Geht man auf
    ihm ums Haus, liegt er meist unter freiem Himmel, die Schicht nie. Gegangen wird 5, 10 und 20 m
    vor der Hauskante, also ausserhalb des Lochs, das im Gelände oft um das Haus ausgespart ist. Steht
    man weiter weg, auch auf dieser Weite: Ein grosser Aushub kann über die 20 m hinausreichen.
    """
    mitte = [(float(haus[0][i]) + float(haus[1][i])) / 2.0 for i in range(2)]
    weg_vom_haus = max(abs(von[i] - mitte[i]) - (float(haus[1][i]) - float(haus[0][i])) / 2.0 for i in range(2))
    gegangen = False
    for weite in (5.0, 10.0, 20.0, *([weg_vom_haus] if weg_vom_haus > 20.0 else [])):
        (x0, y0), (x1, y1) = ([float(haus[k][i]) + s * weite for i in range(2)] for k, s in ((0, -1), (1, 1)))
        r = [von[0] - mitte[0], von[1] - mitte[1]]
        if math.hypot(*r) < 1e-9:
            return False
        t = min(h / abs(v) for h, v in ((mitte[0] - x0, r[0]), (mitte[1] - y0, r[1])) if abs(v) > 1e-9)
        start = (mitte[0] + t * r[0], mitte[1] + t * r[1])
        weg = _folge(_entlang(dreiecke, von, start), _teile(von, start), z)
        z_hier = next((w[0] for w in reversed(weg) if w), z)
        # Einmal herum, ab der Seite, auf der man ankommt.
        ecken = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
        seite = min(range(4), key=lambda k: abs((ecken[k][1] if k % 2 == 0 else ecken[k][0])
                                                - (start[1] if k % 2 == 0 else start[0])))
        runde = [start, *(ecken[(seite + 1 + k) % 4] for k in range(4)), start]
        oben = belegt = 0
        for a, b in zip(runde, runde[1:]):
            streifen, punkte = _entlang(dreiecke, a, b), _teile(a, b)
            gefolgt = _folge(streifen, punkte, z_hier)
            z_hier = next((w[0] for w in reversed(gefolgt) if w), z_hier)
            belegt += sum(bool(_schichten(streifen, *p)) for p in punkte[1:])
            oben += sum(bool(w and w[1]) for w in gefolgt)
        if belegt and oben < 0.5 * belegt:
            return False
        gegangen = gegangen or belegt > 0
    return gegangen


def boden_fuer_standpunkt(dreiecke, x: float, y: float, haus, *, augenhoehe_m: float = AUGENHOEHE_M,
                          gesetzt: bool = False) -> dict | None:
    """Das Gelände, ab dem die Augenhöhe an diesem Standpunkt zählt (A1596).

    1. **Gelände am Standpunkt.** Liegen dort mehrere Flächen übereinander, gilt die unterste, von
       der aus man das Haus sieht, sonst die oberste. So zählt der Boden unter einer Platte und nicht
       ihre Oberseite, und nie die Unterseite eines Geländekörpers oder eine verdeckte Schicht.
    2. **Gelände zwischen Standpunkt und Haus:** das nächste, von dem aus kein Gelände den Fuss des
       Hauses verdeckt. Ein tiefer Rest oder die Flanke eines Geländekörpers fällt damit weg.
    3. **Gelände daneben:** das nächste überhaupt.

    Args:
        dreiecke: aus :func:`gelaende_dreiecke`.
        haus: ``[lo, hi]`` des Bauwerks ohne Gelände.
        gesetzt: Ein Mensch hat den Standpunkt gewählt. Dann zählt der Boden unter einem Vordach auch,
            wo das Vordach den Blick zur Hausmitte verdeckt (A1604).

    Returns:
        ``{z, abstand_m, bezug}`` oder ``None`` ohne Geländefläche. ``bezug`` ist
        ``terrain_an_kamera`` oder ``gelaende_in_der_naehe``.
    """
    ort, mitte = (float(x), float(y)), _hausmitte(dreiecke, haus)
    hier = _schichten(dreiecke, *ort)
    if hier:
        # Unter einer Fläche, die näher als die Augenhöhe darüber liegt, steht niemand: Es ist die
        # Unterseite einer dünnen Platte.
        z = next((z for (z, _), (darueber, _) in zip(hier, hier[1:])
                  if darueber > z + augenhoehe_m and (_sieht(dreiecke, (*ort, z + augenhoehe_m), mitte)
                                                      or (gesetzt and _ist_boden_ums_haus(dreiecke, ort, z, haus)))),
                 hier[-1][0])
        return {"z": z, "abstand_m": 0.0, "bezug": "terrain_an_kamera"}
    # Ein Dachgarten liegt auf jeder Blicklinie zum Haus und ist kein Boden für die Kamera.
    def kein_dachgarten(d):
        return (min(p[2] for p in d) < float(haus[1][2]) - _UNTER_DEM_DACH_M
                or any(not float(haus[0][i]) <= p[i] <= float(haus[1][i]) for p in d for i in range(2)))

    nah = [d for d in _entlang(dreiecke, ort, mitte) if kein_dachgarten(d)]

    def oberste(t):
        lagen = _schichten(nah, *(ort[i] + t * (mitte[i] - ort[i]) for i in range(2)))
        return lagen[-1] if lagen else None

    proben = _proben(ort, mitte)
    linie = [(t, *o) for t in proben if (o := oberste(t)) is not None]
    if linie:
        gipfel = max(z for _, z, _ in linie)
        t_ende, z_ende = [(t, z) for t, z, _ in linie if z >= gipfel - _SPIEL_BODENLINIE_M][-1]
        for i, (t, z, steil) in enumerate(linie):
            auge, fuss = z + augenhoehe_m, z_ende + _UEBER_DEM_HAUSFUSS_M
            if not steil and all(zj <= auge + (fuss - auge) * tj / t_ende
                                 for tj, zj, _ in linie[i:] if tj <= t_ende):
                break
        else:
            t, z = t_ende, z_ende
        # Der Rand liegt zwischen dieser Probe und der davor.
        leer = t - proben[0]
        for _ in range(20):
            halb = (leer + t) / 2.0
            o = oberste(halb)
            if o is None or o[1] or abs(o[0] - z) > _SPIEL_BODENLINIE_M:
                leer = halb
            else:
                t, z = halb, o[0]
        weite = math.hypot(mitte[0] - ort[0], mitte[1] - ort[1])
        return {"z": z, "abstand_m": t * weite, "bezug": "gelaende_in_der_naehe"}
    def raender_von(dreiecke):
        return [n for d in dreiecke if not _steil(d) and kein_dachgarten(d)
                and (n := gelaende_naechster_punkt((d,), *ort))]

    if isinstance(dreiecke, Gelaendenetz):
        # Von innen nach aussen, bis das nächste Gelände sicher im abgesuchten Rechteck liegt.
        ganz = max(abs(ort[i % 2] - r) for i, r in enumerate(dreiecke.rand))
        weit = min(ganz, 5.0)
        while True:
            raender = raender_von(dreiecke.im_rechteck(*(o - weit for o in ort), *(o + weit for o in ort)))
            if weit >= ganz or (raender and min(n["abstand_m"] for n in raender) + 0.02 < weit):
                break
            weit = min(ganz, 2.0 * weit)
    else:
        raender = raender_von(dreiecke)
    if not raender:
        return None
    bester = min(raender, key=lambda n: (round(n["abstand_m"], 2), -n["z"]))
    return {"z": bester["z"], "abstand_m": bester["abstand_m"], "bezug": "gelaende_in_der_naehe"}


def satz_ueber_dem_boden(satz, huelle, boden, augenhoehe, fest, genau_am_hang=False) -> dict:
    """Den Kamerasatz stellen, bis das Auge über dem Gelände steht, ab dem es zählt.

    Mehr als einmal, weil der Standpunkt mit der Höhe leicht wandert und am Hang darum anderes
    Gelände unter sich hat. Kommt die Suche so nicht an, weil der Hang zu steil ist, sucht sie noch
    einmal mit dem Blickziel am Haus (``ziel_am_haus``); dann wandert der Standpunkt kaum.

    ``boden`` ist ``{dreiecke, haus}``, ``fest`` sind die übrigen Angaben des :func:`kamerasatz`.

    ``genau_am_hang``: Für nachgestellte Kameras (A1595). Der Spielraum von 0,5 m gilt dann nur, wo
    das Gelände rund ums Haus eben ist. Dort bleibt so die Kamera, die das Haus allein bekäme.
    """
    def abstand(s):
        return math.hypot(*(s["kameras"][0]["auge"][i] - s["mitte"][i] for i in range(2)))

    def boden_bei(x, y):
        return boden_fuer_standpunkt(boden["dreiecke"], x, y, boden["haus"], augenhoehe_m=augenhoehe)

    def bleibt(auge, z):
        if not augenhoehe_bleibt(auge[2], z, augenhoehe):
            return False
        if not genau_am_hang or abs(auge[2] - z - augenhoehe) <= 0.05:
            return True
        # Eben ist es, wo der Boden im selben Abstand auf den drei anderen Seiten gleich hoch liegt.
        dx, dy = (auge[i] - satz["mitte"][i] for i in range(2))
        rundum = [boden_bei(satz["mitte"][0] + x, satz["mitte"][1] + y) for x, y in ((-dy, dx), (-dx, -dy), (dy, -dx))]
        return all(b is not None and abs(b["z"] - z) <= 0.05 for b in rundum)

    def suche(satz, runden, am_haus=False):
        """Der gefundene Satz und wie weit er danebenliegt, 0 heisst angekommen. Springt die Höhe an
        einer Stufe hin und her, ist es der höhere."""
        gestellt = []
        for runde in range(runden + 1):
            auge = satz["kameras"][0]["auge"]
            b = boden_bei(auge[0], auge[1])
            if b is not None:
                # Auf den Millimeter: Am steilen Hang wüchse ein Lesefehler sonst mit jeder Runde.
                b = {**b, "z": round(b["z"], 3)}
            if b is None or (runde == 0 and bleibt(auge, b["z"])):
                return satz, 0.0
            daneben = abs(auge[2] - b["z"] - augenhoehe)
            if runde == runden == 0:
                return satz, daneben
            if runde:
                if daneben <= (0.05 if runde == runden else 0.01):
                    return satz, 0.0
                gestellt.append((satz, daneben))
            if runde < runden:
                dazu = dict(ziel_am_haus=True, abstand_mindestens_m=abstand(satz)) if am_haus else {}
                satz = kamerasatz(huelle, gelaende_z=b["z"], gelaende_bezug=b["bezug"], **fest, **dazu)
        hoehen = [s["gelaende_z"] for s, _ in gestellt]
        if any((b - a) * (c - b) < 0 for a, b, c in zip(hoehen, hoehen[1:], hoehen[2:])):
            return max(gestellt, key=lambda g: g[0]["gelaende_z"])
        return gestellt[-1]

    def unter(s):
        return steht_unter_gelaende(boden["dreiecke"], s["kameras"][0]["auge"], None) is not None

    neu, daneben = suche(satz, 5)
    # Auch wer ankommt, kann dabei vom Haus weggerückt sein; dann stünde es unnötig klein im Bild.
    weit = abstand(neu) > 1.1 * abstand(satz)
    if daneben or weit:
        am_haus, rest = suche(kamerasatz(huelle, **fest, ziel_am_haus=True), 20, am_haus=True)
        if rest < daneben or (weit and not rest and abstand(am_haus) < abstand(neu)):
            neu, daneben = am_haus, rest
    # Im Zweifel die Kamera wie ohne Geländesuche: wenn die neue unter Gelände läge oder weiter von
    # der bestellten Höhe weg wäre. Steht die bisherige selbst unter Gelände, gilt immer die neue.
    if (unter(neu) or daneben > suche(satz, 0)[1]) and not unter(satz):
        return satz
    return neu


def augenhoehe_bleibt(auge_z: float, boden_z: float, augenhoehe_m: float) -> bool:
    """Steht das Auge nahe genug an der bestellten Höhe über dem Boden, um es stehen zu lassen?"""
    ueber = float(auge_z) - float(boden_z)
    return (ueber >= AUGENHOEHE_MINDESTENS_M
            and abs(ueber - float(augenhoehe_m)) <= AUGENHOEHE_SPIEL_M + AUGENHOEHE_TOLERANZ_M)


def steht_unter_gelaende(dreiecke, auge, boden: dict | None, bauteil_z: float | None = None) -> float | None:
    """Steht das Auge unter dem Gelände? Dann die Höhe dieses Geländes, sonst ``None``.

    1. Liegt am Standpunkt Gelände, von dem aus man das Haus sieht (``boden``), und das Auge nicht
       tiefer, steht es darüber, auch unter einem Vordach oder einer Platte.
    2. Kommt nach oben zuerst ein Bauteil (``bauteil_z``), ist es ein Innenraum.
    3. Kommt zuerst Gelände, steht das Auge darunter.
    4. Liegt keines darüber, gilt ``boden``, das nächste Gelände: mehr als 0,5 m darunter.
    """
    z = float(auge[2])
    lagen = [lage for lage, _ in _schichten(dreiecke, float(auge[0]), float(auge[1]))]
    ueber = [lage for lage in lagen if lage > z]
    if boden is not None and z >= boden["z"]:
        return None
    if bauteil_z is not None and (not ueber or bauteil_z < ueber[0]):
        return None
    if ueber:
        return max(ueber[0], boden["z"] if boden else ueber[0])
    if boden is None or boden["z"] - z <= 0.5:
        return None
    return boden["z"]


def _raumwinkel(d, p) -> float:
    """Wie viel dieses Dreieck von ``p`` aus vom ganzen Umkreis deckt, mit Vorzeichen (van Oosterom)."""
    a, b, c = ([e[i] - p[i] for i in range(3)] for e in d)
    la, lb, lc = (math.hypot(*v) for v in (a, b, c))
    unten = la * lb * lc + _punkt(a, b) * lc + _punkt(b, c) * la + _punkt(c, a) * lb
    return math.atan2(_punkt(a, _kreuz(b, c)), unten) / (2.0 * math.pi)


def _zusammenhang(dreiecke) -> list:
    """Die zusammenhängenden Teile eines Netzes: je Teil die Dreiecke, ob ihre Seiten stimmen und ob
    jede Kante eine gerade Zahl von Dreiecken hat."""
    ecken: dict = {}
    wurzel: list[int] = []

    def finde(n):
        while wurzel[n] != n:
            wurzel[n] = n = wurzel[wurzel[n]]
        return n

    nummern = []
    dreiecke = [d for d in dreiecke if any(v > 0.0 for v in map(abs, _kreuz(_minus(d[1], d[0]), _minus(d[2], d[0]))))]
    for d in dreiecke:
        drei = [ecken.setdefault(tuple(round(v, 4) for v in e), len(ecken)) for e in d]
        wurzel.extend(range(len(wurzel), len(ecken)))
        for n in drei[1:]:
            wurzel[finde(n)] = finde(drei[0])
        nummern.append(drei)
    teile: dict = {}
    for d, drei in zip(dreiecke, nummern):
        teile.setdefault(finde(drei[0]), []).append((d, drei))
    aus = []
    for teil in teile.values():
        kanten: dict = {}
        for _, (a, b, c) in teil:
            for von, nach in ((a, b), (b, c), (c, a)):
                kanten.setdefault(frozenset((von, nach)), [0, 0])[von < nach] += 1
        aus.append(([d for d, _ in teil], all(hin == her for hin, her in kanten.values()),
                    not any((hin + her) % 2 for hin, her in kanten.values())))
    return aus


def in_geschlossenem_koerper(dreiecke, punkt, teile=None) -> bool:
    """Steckt ``punkt`` in der Masse eines geschlossenen Körpers (A1604)?

    ``dreiecke`` sind die eines Objekts, in Weltmetern. Ein geschlossener Körper umgibt den Punkt ganz,
    eine offene Fläche nie, und ein Hohlraum hebt seine Hülle auf: Wer im Zimmer steht, steht frei. Wo
    die Seiten nicht stimmen oder jede Fläche doppelt liegt, zählt, wie oft ein Strahl die Hülle trifft.
    Wer mehrere Punkte fragt, gibt ``teile`` aus :func:`_zusammenhang` mit.
    """
    p = [float(v) for v in punkt]
    if not any(max(e[2] for e in d) > p[2] and all(min(e[i] for e in d) <= p[i] <= max(e[i] for e in d) for i in range(2))
               for d in dreiecke):
        return False
    umgeben, treffer = 0, [0] * len(_STRAHLEN)
    for teil, richtig, geschlossen in _zusammenhang(dreiecke) if teile is None else teile:
        umgibt = sum(_raumwinkel(d, p) for d in teil)
        if round(umgibt) and abs(umgibt - round(umgibt)) < 1e-3:
            umgeben += round(umgibt)
            continue
        if not geschlossen:
            continue
        # Stimmen die Seiten überall und es bleibt Inhalt, liegt der Punkt draussen, ohne weitere
        # Rechnung. Sonst zählen die Strahlen: Die Hülle ist geschlossen, jede Kante hat eine gerade Zahl von Dreiecken.
        if richtig:
            volumen = sum(_punkt(_minus(d[0], p), _kreuz(_minus(d[1], p), _minus(d[2], p))) for d in teil) / 6.0
            flaeche = sum(_laenge(_kreuz(_minus(d[1], d[0]), _minus(d[2], d[0]))) for d in teil) / 2.0
            if abs(volumen) > KOERPER_DUENN_M / 2.0 * flaeche:
                continue
        # Nur so lang wie nötig: `_trifft` übergeht den Anfang der Strecke.
        lang = 1.0 + max(math.dist(p, e) for d in teil for e in d)
        for n, r in enumerate(_STRAHLEN):
            ende = [p[i] + lang * r[i] for i in range(3)]
            weiten = []
            for d in teil:
                if _trifft(d, p, ende):
                    quer = _kreuz(_minus(d[1], d[0]), _minus(d[2], d[0]))
                    weiten.append(_punkt(quer, _minus(d[0], p)) / _punkt(quer, r))
            # Ohne Inhalt liegt jede Fläche doppelt, von beiden Seiten.
            weiten.sort()
            treffer[n] += (sum(b - a > 0.001 for a, b in zip([-1.0, *weiten], weiten)) if richtig else len(weiten))
    return umgeben != 0 or all(n % 2 for n in treffer)


#: Schräg, damit keiner die Kante eines achsenparallelen Körpers trifft, und nach allen Seiten: Aus einer
#: offenen Schale findet einer hinaus.
_STRAHLEN = tuple((v * a, v * b, v * c) for v in (1, -1)
                  for a, b, c in ((0.1207, 0.2293, 0.9658), (0.9511, -0.1873, 0.2461), (-0.2217, 0.9419, 0.2525)))
#: Dünner als das ist ein Teil auf null gedrückt und kein Körper.
KOERPER_DUENN_M = 0.001


_RAUM = re.compile(r"\s*(ifc)?(spaces?|raum|räume|raeume|rooms?|zimmer|zone)(?![a-zäöü])", re.IGNORECASE)


def ist_raumname(name) -> bool:
    """Heisst das Teil wie ein Raum («Raum_101», «IfcSpace_12»)? Dann ist es Luft und keine Masse."""
    return _RAUM.match(str(name)) is not None


def ist_huelle(dreiecke, teile) -> bool:
    """Umschliesst dieser geschlossene Körper den grössten Teil des übrigen Modells (A1604)?

    So stehen Himmelskugel, Baufeld, Dunst und ein Haus ohne Wandstärke im Modell. ``teile`` sind die
    übrigen Teile als ``(kasten, ecken)``, ``ecken`` eine Funktion ohne Angaben. Gewogen wird nach dem
    Inhalt der Kästen, unter den fünf grössten. Ein Teil zählt, wenn es im
    Grundriss ganz und in der Höhe um seine Mitte im Körper liegt: Ein Haus im Baufeld reicht mit dem
    Keller oft unten hinaus.
    """
    def inhalt(k):
        return math.prod(max(k[1][i] - k[0][i], 0.001) for i in range(3))

    lo, hi = eigen = [[f(e[i] for d in dreiecke for e in d) for i in range(3)] for f in (min, max)]
    # Eine Hülle um diese Hülle zählt nicht, und fast gleich gross ist es dasselbe Teil ein zweites Mal.
    grosse = sorted((t for t in teile if inhalt(t[0]) <= 0.9 * inhalt(eigen)
                     or any(t[0][0][i] > lo[i] + 0.01 or t[0][1][i] < hi[i] - 0.01 for i in range(3))),
                    key=lambda t: -inhalt(t[0]))[:5]
    halb, drin, zusammen = 0.5 * sum(inhalt(k) for k, _ in grosse), 0.0, None
    for k, hole in grosse:
        if any(k[0][i] < lo[i] - 0.01 or k[1][i] > hi[i] + 0.01 for i in range(2)):
            continue
        ecken = hole()
        mitte = [(k[0][i] + k[1][i]) / 2.0 for i in range(3)]
        rand = [f(ecken, key=lambda e: e[i]) for i in range(2) for f in (min, max)]
        # Leicht nach innen gerückt, damit ein Teil an der Hülle nicht auf ihrer Fläche liegt.
        zusammen = zusammen or _zusammenhang(dreiecke)
        if all(in_geschlossenem_koerper(dreiecke, [mitte[i] + 0.98 * (e[i] - mitte[i]) for i in range(2)]
                                        + [mitte[2] + s * (k[1][2] - k[0][2])], zusammen)
               for e in rand for s in (-0.15, 0.15)):
            drin += inhalt(k)
            if drin > halb:
                return True
    return False


def satz_im_koerper(name) -> str:
    """Warum es kein Bild gibt, wenn das Auge in einem Teil des Modells steckt (A1604)."""
    name = " ".join(str(name).split())
    name = name if len(name) <= 60 else name[:59] + "…"
    return f"{SATZ_STANDPUNKT_ANFANG}mitten in «{name}». Setze den Standpunkt daneben, dann gibt es ein Bild."


def warnung_im_koerper(name) -> str:
    """Der Satz am Bild, wenn die Kamera in einem Teil steckt und trotzdem etwas anderes sieht (A1604)."""
    name = " ".join(str(name).split())
    name = name if len(name) <= 60 else name[:59] + "…"
    return f"Die Kamera steht mitten in «{name}», das kann Teile des Bildes verdecken."


#: Näher als das steht ein Körper «dicht vor der Kamera» (A1640).
VERSTELLT_NAH_M = 5.0
#: Verdeckt er mehr als diesen Anteil des Hauses, weicht die Vorgabe-Kamera aus oder warnt.
VERSTELLT_AB = 0.25
#: Eine neue Kamera hat freie Sicht, wenn so ein Körper höchstens diesen Anteil verdeckt.
VERSTELLT_FREI = 0.05
#: Die nachgestellte Kamera (A1588) steht genau auf :data:`BILDRAND`. Ein Hauch mehr, damit das Runden im
#: Bericht nicht entscheidet, ob das Haus vorher ganz im Bild war.
VERSTELLT_BILDRAND = BILDRAND + 0.01
#: So weit dreht die Kamera um das Haus, in Grad, und so viel rückt sie vor oder zurück.
AUSWEICHEN_GRAD = tuple(2.5 * n for n in range(11))
AUSWEICHEN_ABSTAND = (1.0, 1.1, 0.9, 1.2, 0.8, 1.35)
#: Ein Gebäude unter diesem Anteil am Gewicht des grössten ist eher ein Nebenbau als das Haus.
NEBENBAU_ANTEIL = 0.2
#: Ab dieser Höhe, kürzeren Seite und Grundfläche kann ein Gebäude ein Haus sein (A1640). Knapp angesetzt: Im
#: Zweifel gibt es ein Bild und einen Satz, keine Absage.
HAUS_AB_HOEHE_M, HAUS_AB_SEITE_M, HAUS_AB_GRUND_M2 = 2.2, 3.0, 12.0
#: So hoch und so lang ist auch ein schmaler Bau oder eine Fassade ohne Tiefe ein mögliches Haus (A1730). Von einer
#: Mauer dieser Grösse ist sie an den Massen nicht zu unterscheiden, also gibt es auch dort ein Bild und einen Satz.
SCHMAL_AB_HOEHE_M, SCHMAL_AB_LAENGE_M = 4.0, 5.0
#: Auf so viel Grund steht höchstens eine Doppelgarage.
GARAGE_BIS_GRUND_M2 = 45.0


def kann_haus_sein(huelle) -> bool:
    """Kann in dieser Hülle ``(lo, hi)`` ein Haus stehen, oder ist es sicher keines (A1640)?"""
    breit, tief, hoch = (o - u for u, o in zip(*huelle))
    return hat_platz_fuer_raeume(huelle) or (hoch >= SCHMAL_AB_HOEHE_M and max(breit, tief) >= SCHMAL_AB_LAENGE_M)


def hat_platz_fuer_raeume(huelle) -> bool:
    """Ist die Hülle auch tief genug für ein Zimmer? Eine hohe Wand ist es nicht (A1730)."""
    breit, tief, hoch = (o - u for u, o in zip(*huelle))
    return hoch >= HAUS_AB_HOEHE_M and min(breit, tief) >= HAUS_AB_SEITE_M and breit * tief >= HAUS_AB_GRUND_M2


def gebaeude(huellen, luecke_m: float = 0.3) -> list:
    """Was beisammensteht, ist ein Gebäude (A1640): je Hülle ``(lo, hi)`` die Nummer ihres Gebäudes.

    Zwei Teile gehören zusammen, wenn ihre Hüllen sich bis auf ``luecke_m`` berühren. So weit steht eine
    Fassade vor ihrer Wand.
    """
    wurzel = list(range(len(huellen)))

    def finde(n):
        while wurzel[n] != n:
            wurzel[n] = n = wurzel[wurzel[n]]
        return n

    offen: list = []
    for n in sorted(wurzel[:], key=lambda n: huellen[n][0][0]):
        (x0, y0, z0), (_x1, y1, z1) = huellen[n]
        offen = [m for m in offen if huellen[m][1][0] + luecke_m >= x0]
        # Ausgeschrieben, weil hier bei Tausenden Bauteilen die Zeit bleibt.
        for m in offen:
            (_, u, a), (_, o, b) = huellen[m]
            if u <= y1 + luecke_m and y0 <= o + luecke_m and a <= z1 + luecke_m and z0 <= b + luecke_m:
                wurzel[finde(m)] = finde(n)
        offen.append(n)
    return [finde(n) for n in range(len(huellen))]


def ist_himmel(huellen, n: int) -> bool:
    """Umschliesst diese Hülle alle anderen und ist weit grösser, wie eine Himmelskugel (A1640)?

    Was darin steht, muss selbst ein Haus sein können: Ein Zimmer umschliesst auch seine Möbel.
    """
    andere = [h for m, h in enumerate(huellen) if m != n]
    if not andere:
        return False
    lo, hi = ([f(h[k][i] for h in andere) for i in range(3)] for k, f in ((0, min), (1, max)))
    aussen = huellen[n]
    if hi[2] - lo[2] < 2.5 or not all(aussen[0][i] <= lo[i] and hi[i] <= aussen[1][i] for i in (0, 1)) \
            or aussen[1][2] < hi[2]:
        return False
    return math.prod(o - u for u, o in zip(*aussen)) > 20.0 * math.prod(max(o - u, 0.1) for u, o in zip(lo, hi))


def eigenes_haus(huellen, nummern, flaechen, *, ohne=None) -> tuple:
    """Welches Gebäude das eigene Haus ist: ``(haupt, moeglich)``, die Nummer des grössten und die Menge
    aller, die es sein könnten (A1640).

    Gross heisst: Oberfläche (``flaechen``, je Hülle in m²) mal Höhe. Am Volumen der Hülle gemessen, wäre
    eine Mauer rund ums Grundstück das grösste Gebäude. Das Modell sagt es nicht. Sicher ist es darum nur,
    wenn ``moeglich`` ein einziges Gebäude nennt.
    ``ohne`` ist das Gebäude, in dessen Körper die Kamera steckt: Steht daneben noch eines, ist es nicht
    das Haus. Ohne Gebäude kommt ``(None, set())``.
    """
    masse: dict = {}
    for (lo, hi), nr, m2 in zip(huellen, nummern, flaechen):
        unten, oben, summe = masse.get(nr, (lo[2], hi[2], 0.0))
        masse[nr] = min(unten, lo[2]), max(oben, hi[2]), summe + m2
    if ohne in masse and len(masse) > 1:
        del masse[ohne]
    inhalt = {nr: (oben - unten) * summe for nr, (unten, oben, summe) in masse.items()}
    if not inhalt:
        return None, set()
    haupt = max(inhalt, key=inhalt.get)
    return haupt, {nr for nr, v in inhalt.items() if v >= NEBENBAU_ANTEIL * inhalt[haupt]}


def ausweichstellen(auge, blick_auf, shift_mm: float, bbox, *, brennweite_mm: float, seitenverhaeltnis: float,
                    boden=None, abstand_fest: bool = False):
    """Die Stellen neben der gerechneten Kamera, die nächste zuerst (A1640).

    Die Kamera dreht um das Haus oder rückt auf ihrer Linie vor und zurück. Die Augenhöhe über dem Boden
    bleibt, das Blickziel auch. Eine Stelle, die das Haus anschneidet oder kleiner als neun Zehntel zeigt,
    kommt nicht vor. ``boden(x, y)`` ist die Höhe des Geländes dort oder ``None``.

    Liefert ``{auge, blick_auf, shift_mm, abstand_m, grad, boden_z}``.
    """
    mitte = [(bbox[0][i] + bbox[1][i]) / 2.0 for i in range(2)]
    masse = dict(brennweite_mm=brennweite_mm, seitenverhaeltnis=seitenverhaeltnis)
    weit = math.dist(auge[:2], blick_auf[:2])
    if weit <= 0.0:
        return
    ziel_z = blick_auf[2] + shift_mm / brennweite_mm * weit
    vorher = flaechenanteil(auge, blick_auf, bbox, shift_mm=shift_mm, **masse)
    ganz = ecken_im_bild(auge, blick_auf, bbox, shift_mm=shift_mm, **masse)["passt"]
    waagrecht = abs(blick_auf[2] - auge[2]) < 1e-6
    unten = boden(auge[0], auge[1]) if boden else None

    def gedreht(p, grad):
        s, c = math.sin(math.radians(grad)), math.cos(math.radians(grad))
        x, y = p[0] - mitte[0], p[1] - mitte[1]
        return mitte[0] + c * x - s * y, mitte[1] + s * x + c * y

    stellen = []
    for grad in AUSWEICHEN_GRAD:
        for teil in (1.0,) if abstand_fest else AUSWEICHEN_ABSTAND:
            for g in {grad, -grad}:
                if g or teil != 1.0:
                    ort = gedreht([blick_auf[i] + (auge[i] - blick_auf[i]) * teil for i in range(2)], g)
                    stellen.append((round(math.dist(ort, auge[:2]), 6), g, teil, ort))
    for _, g, teil, (x, y) in sorted(stellen):
        zx, zy = gedreht(blick_auf, g)
        hier = boden(x, y) if boden else None
        z = auge[2] + (hier - unten if hier is not None and unten is not None else 0.0)
        neu, blick = (x, y, z), (zx, zy, z if waagrecht else ziel_z)
        schub = (ziel_z - z) / (weit * teil) * brennweite_mm if waagrecht else shift_mm
        if ganz and not ecken_im_bild(neu, blick, bbox, shift_mm=schub, **masse)["passt"]:
            continue
        if flaechenanteil(neu, blick, bbox, shift_mm=schub, **masse) < 0.9 * vorher:
            continue
        yield {"auge": neu, "blick_auf": blick, "shift_mm": schub, "abstand_m": weit * teil, "grad": g,
               "boden_z": hier}


def _davor(name, abstand_m: float, anteil: float) -> str:
    return f"«{name}» steht {_meter(abstand_m)} m vor der Kamera und verdeckt {round(100 * anteil)} % des Hauses"


def satz_verstellt(name, abstand_m: float, anteil: float, gesetzt: bool) -> str:
    """Das Haus ist verstellt, und das Bild wird trotzdem gerechnet (A1640)."""
    return (_davor(name, abstand_m, anteil) + "." + (" Setze den Standpunkt daneben, dann ist es frei zu sehen."
            if gesetzt else " Daneben fand sich keine freie Sicht. Setze den Standpunkt von Hand."))


def satz_haus_vor_haus(name, abstand_m: float, anteil: float) -> str:
    """Vor dem grössten Gebäude steht eines, das selbst das eigene Haus sein kann (A1640)."""
    return (f"«{name}» steht {_meter(abstand_m)} m vor der Kamera und verdeckt {round(100 * anteil)} % des grössten "
            "Gebäudes. Ist es dein Haus, stimmt das Bild, sonst setze den Standpunkt daneben.")


def satz_ausgewichen(name, abstand_m: float, anteil: float, weg_m: float) -> str:
    """Die Vorgabe-Kamera steht neben ihrer gerechneten Stelle (A1640)."""
    return (f"Die Kamera steht {_meter(weg_m)} m neben der Vorgabe: Dort stand «{name}» {_meter(abstand_m)} m vor ihr "
            f"und verdeckte {round(100 * anteil)} % des Hauses.")


def satz_ohne_haus(name=None) -> str:
    """Kein Bild, weil das Haus nicht darauf wäre (A1640)."""
    wo = f"hinter «{name}» und sähe das Haus nicht" if name else "so, dass das Haus nicht im Bild ist"
    return f"{SATZ_STANDPUNKT_ANFANG}{wo}. Setze den Standpunkt mit freier Sicht auf das Haus, dann gibt es ein Bild."


def warnung_haus_unklar() -> str:
    return ("Das grösste Gebäude des Modells ist nicht im Bild. Ist ein anderes dein Haus, stimmt das Bild, "
            "sonst setze den Standpunkt neu.")


def groesser_als_garage(huelle) -> bool:
    """Steht das auf mehr Grund als eine Doppelgarage, ist es neben einer hohen Mauer das Haus (A1730)."""
    return (huelle[1][0] - huelle[0][0]) * (huelle[1][1] - huelle[0][1]) > GARAGE_BIS_GRUND_M2


def warnung_nur_schmaler_bau(name) -> str:
    """Im Bild steht ein schmaler Bau, das grösste Gebäude nicht: Es kann das Haus sein oder eine Mauer (A1730)."""
    return (f"Vielleicht zeigt das Bild nur «{name}» und nicht dein Haus. Ist «{name}» dein Haus, stimmt das Bild, "
            "sonst setze den Standpunkt neu.")


def _meter(wert: float) -> str:
    return f"{wert:.1f}".replace(".", ",")


#: So beginnt jeder Satz, mit dem der Runner einen Standpunkt ablehnt (A1596).
SATZ_STANDPUNKT_ANFANG = "Die Kamera stünde "


def satz_zum_standpunkt(text) -> str | None:
    """Der Satz des Runners zum Standpunkt aus einer Fehlermeldung, oder ``None``: ein anderer Fehler."""
    return next((z.strip() for z in str(text).splitlines()
                 if z.strip().startswith(SATZ_STANDPUNKT_ANFANG)), None)


def satz_unter_gelaende(auge_z: float, boden_z: float, unterkante: float | None) -> str:
    """Warum es kein Bild gibt und welche Zahl die Kamera auf den Boden stellt.

    Die Fläche rechnet die Höhe eines gesetzten Standpunkts als Unterkante des Bauwerks plus
    eingetragene Augenhöhe; ``unterkante`` ist darum die aus ``glbbox.grundrissbox``.
    """
    tief = max(0.1, float(boden_z) - float(auge_z))
    anfang = f"{SATZ_STANDPUNKT_ANFANG}{_meter(tief)} m unter dem Gelände. "
    if unterkante is None:
        return anfang + "Setze den Standpunkt auf die Geländefläche oder trage eine grössere Augenhöhe ein."
    zahl = math.ceil((float(boden_z) + AUGENHOEHE_M - float(unterkante)) * 10 - 1e-3) / 10
    return (anfang + f"Trage als Augenhöhe mindestens {_meter(zahl)} m ein, dann stehst du "
            f"{_meter(AUGENHOEHE_M)} m über dem Boden.")


def satz_augenhoehe_ab(auge_z: float, boden: dict) -> str:
    """Ab welcher Höhe die Augenhöhe zählt und wie weit das benutzte Gelände entfernt ist."""
    wo = ("am Standpunkt" if boden["bezug"] == "terrain_an_kamera"
          else f"{_meter(boden['abstand_m'])} m vom Standpunkt entfernt")
    ueber = float(auge_z) - boden["z"]
    return (f"Das Auge steht {abs(ueber):.2f} m {'über' if ueber >= 0 else 'unter'} dem Gelände bei "
            f"z = {boden['z']:.2f} m, gemessen {wo}.")


def satzwarnungen(satz: dict) -> list[str]:
    """Die Warnungen eines :func:`kamerasatz`, die keiner einzelnen Kamera gehören.

    **Anlass (Ergebnis auf-20261022-341, d):** «GELAENDESTAND NICHT FESTSTELLBAR» legt
    :func:`kamerasatz` in die Warnungen des ganzen Satzes, der Blender-Runner übernahm in den
    Kamerabericht nur die Warnungen je Kamera — die Warnung kam nirgends an. Die Warnungen
    je Kamera stehen im Satz mit ``"<kürzel>: "`` davor; alles andere gehört dem Satz.
    """
    kuerzel = [str(k.get("kuerzel")) for k in (satz or {}).get("kameras") or ()
               if isinstance(k, dict) and k.get("kuerzel")]
    return [str(w) for w in (satz or {}).get("warnungen") or ()
            if not any(str(w).startswith(f"{k}: ") for k in kuerzel)]


def augenhoehe_befund(kamera: dict, *, band_m: tuple = AUGENHOEHE_BAND_M,
                      toleranz_m: float = AUGENHOEHE_TOLERANZ_M) -> dict:
    """Steht dieser Standpunkt wirklich auf Augenhöhe? Eine Auskunft, kein Abbruch.

    Gerechnet wird ``auge[2] − gelaende_z``, also **über dem Bezug der Kamera** und nicht
    über der Nulllinie — dieselbe Rechnung wie in ``kamerasatz`` und im Dachriegel des
    Abholers. Ein Standpunkt im Kellergeschoss stünde sonst bei −1.6 m und wäre
    formal «zu tief», obwohl er im Raum auf Augenhöhe steht.

    **Seit Ergebnis auf-20261022-341 (23.10.2026):**

    * Der Satz nennt den Bezug, über dem gemessen ist (``gelaende_bezug``, in Worten
      :data:`BEZUG_IM_SATZ`) — bis dahin hiess auch die Hüllbox-Unterkante «Gelaende».
    * Trägt der Kamerabericht ``gelaende_am_standpunkt_z`` (vom Runner **gemessen** an den als
      Gelände erkannten Flächen, :func:`gelaende_hoehe_am_punkt`), stützt sich das Urteil auf
      die Höhe über diesem Gelände (Bezug ``terrain_an_kamera``); die Höhe über dem Bezug der
      Kamera steht daneben (``ueber_bezug_m``). Die Kamera selbst wird dadurch NICHT anders
      gestellt — das ist eine Frage an den Owner.
    * Die Bandgrenzen gelten mit :data:`AUGENHOEHE_TOLERANZ_M`.
    * ``referenzpunkt`` der Bestellung (CameraSpec) wird mitgeführt, wenn der Bericht ihn trägt.

    **Seit Ergebnis auf-20261023-343 (23.10.2026)** gilt eine Reihenfolge der Bezüge
    (:data:`BEZUGSFOLGE_AUGENHOEHE`), der erste vorhandene trägt das Urteil: Gelände am
    Standpunkt (gemessen) → ``referenzpunkt`` der bestellten Kamera (``okff``: ``okff_z`` aus
    der Szene, sonst Weltnull; ``weltnull``: 0) → Gelände in der Nähe (``gelaende_nahe_z``,
    höchstens :data:`GELAENDE_NAHE_MAX_M` entfernt, nur statt der Hüllbox-Unterkante) → Bezug
    der Kamera. Der Satz nennt den Bezug; ``bezug_z`` ist seine Höhe.

    Args:
        kamera: der Kamerablock des Blender-Berichts (``auge``, ``gelaende_z``, optional
            ``gelaende_bezug``, ``gelaende_am_standpunkt_z``, ``referenzpunkt``).
        band_m: ``(unten, oben)`` in Metern. Vorgabe :data:`AUGENHOEHE_BAND_M`.
        toleranz_m: Toleranz der Bandgrenzen. Vorgabe :data:`AUGENHOEHE_TOLERANZ_M`.

    Returns:
        ``{gemessen, kamerahoehe_m, augenhoch, band_m, grund, bezug, ueber_bezug_m,
        bezug_der_kamera, ueber_gelaende_m, gelaende_am_standpunkt_z, referenzpunkt}`` —
        ``kamerahoehe_m`` ist die Höhe, auf die sich das Urteil stützt.

        ``augenhoch`` ist ``None``, wenn die Zahlen fehlen — **nicht** ``False``. Eine
        fehlende Zahl heisst in diesem Projekt *nicht gemessen* und nicht *durchgefallen*;
        ein ``False`` hier wäre ein Urteil über etwas, das niemand angesehen hat.
    """
    unten, oben = float(band_m[0]), float(band_m[1])
    k = kamera if isinstance(kamera, dict) else {}
    bezug_kamera = k.get("gelaende_bezug") if isinstance(k.get("gelaende_bezug"), str) else None
    referenzpunkt = k.get("referenzpunkt") if isinstance(k.get("referenzpunkt"), str) else None
    try:
        auge_z = float(k["auge"][2])
        ueber_bezug = auge_z - float(k["gelaende_z"])
    except (TypeError, ValueError, IndexError, KeyError):
        return {"gemessen": False, "kamerahoehe_m": None, "augenhoch": None,
                "band_m": (unten, oben), "bezug": None, "ueber_bezug_m": None,
                "bezug_der_kamera": bezug_kamera, "ueber_gelaende_m": None,
                "gelaende_am_standpunkt_z": None, "gelaende_nahe_z": None,
                "gelaende_nahe_abstand_m": None, "bezug_z": None,
                "referenzpunkt": referenzpunkt,
                "grund": ("Ohne `auge` und `gelaende_z` ist die Augenhöhe NICHT GEMESSEN. "
                          "Das ist etwas anderes als 'steht nicht auf Augenhöhe'.")}
    gelaende = _endliche_zahl(k.get("gelaende_am_standpunkt_z"))
    nahe_z = _endliche_zahl(k.get("gelaende_nahe_z"))
    nahe_abstand = _endliche_zahl(k.get("gelaende_nahe_abstand_m"))
    okff_z = _endliche_zahl(k.get("okff_z"))
    # DIE REIHENFOLGE DER BEZUEGE (Ergebnis auf-20261023-343, 2; BEZUGSFOLGE_AUGENHOEHE). Bis
    # dahin hiess es: Gelaende am Standpunkt, sonst der Bezug der Kamera — und das war bei den
    # Auto-Kameras die Huellbox-Unterkante (-0,40, Unterkante Bodenplatte). Reichte die
    # Gelaendeflaeche nicht unter den Standpunkt, kehrten sich die Urteile um: die bestellte
    # Kamera auf 1,60 m ueber OK EG hiess «2.00 m, zu hoch», die Auto-Kamera auf 1,32 m ueber
    # dem Boden «augenhoch». Jetzt gilt der erste vorhandene Bezug:
    #   1. Gelaende am Standpunkt, gemessen;
    #   2. der referenzpunkt der bestellten Kamera (okff = OK EG, `okff_z` aus der Szene, sonst
    #      Weltnull; weltnull = 0) — die Bestellung sagt selbst, worauf ihre Hoehe bezogen ist;
    #   3. das Gelaende in der Naehe (naechster Rand der erkannten Flaeche, mit Abstand) — nur,
    #      wo die Kamera sonst auf die unzuverlaessige Huellbox-Unterkante fiele;
    #   4. der Bezug der Kamera (Huellbox-Unterkante, gesetztes gelaende_z, aeltere Berichte).
    # Die Kamera steht danach, wo sie stand: Das ist ein Urteil, keine Stellung.
    zusatz = ""
    bezug_z = None
    if gelaende is not None:
        hoehe, bezug, bezug_z = auge_z - gelaende, "terrain_an_kamera", gelaende
    elif referenzpunkt in ("okff", "weltnull"):
        bezug = referenzpunkt
        if referenzpunkt == "okff" and okff_z is not None:
            bezug_z = okff_z
            zusatz = f" OK EG liegt bei z = {okff_z:.2f} m (aus der Szene)."
        else:
            bezug_z = 0.0
            if referenzpunkt == "okff":
                zusatz = (" OK EG = Weltnull angenommen (z = 0): Die Szene nennt keine "
                          "EG-Kote.")
        hoehe = auge_z - bezug_z
    elif nahe_z is not None and (
            bezug_kamera == "gelaende_in_der_naehe"        # A1596: danach gestellt, auch von weiter weg
            or bezug_kamera == "huellbox_unterkante"
            and (nahe_abstand is None or nahe_abstand <= GELAENDE_NAHE_MAX_M)):
        hoehe, bezug, bezug_z = auge_z - nahe_z, "gelaende_in_der_naehe", nahe_z
        abstand = "" if nahe_abstand is None else f"{nahe_abstand:.1f} m vom Standpunkt, "
        zusatz = (f" Gelaende in der Naehe: naechster Rand der erkannten Gelaendeflaeche "
                  f"({abstand}z = {nahe_z:.2f} m) — NICHT am Standpunkt gemessen, die Flaeche "
                  f"reicht nicht darunter.")
    else:
        hoehe, bezug = ueber_bezug, bezug_kamera
    wort = BEZUG_IM_SATZ.get(bezug, "dem Bezug 'gelaende_z'" if bezug is None
                             else f"dem Bezug {bezug!r}")
    tol = float(toleranz_m)
    augenhoch = unten - tol <= hoehe <= oben + tol
    if augenhoch:
        grund = f"Standpunkt {hoehe:.2f} m ueber {wort} — augenhoch ({unten:.2f}–{oben:.2f} m)."
    else:
        wohin = "zu tief" if hoehe < unten else "zu hoch"
        grund = (f"Standpunkt {hoehe:.2f} m ueber {wort} — KEINE Augenhoehe, {wohin} "
                 f"(Band {unten:.2f}–{oben:.2f} m). Das ist kein Abbruch: Eine "
                 f"Vogelperspektive soll nicht augenhoch sein. Es heisst nur, dass dieser "
                 f"Standpunkt eine bestellte augenhohe Perspektive NICHT erfuellt.")
    grund += zusatz
    if gelaende is not None:
        grund += (f" Gestellt wurde die Kamera {ueber_bezug:.2f} m ueber "
                  f"{BEZUG_IM_SATZ.get(bezug_kamera, 'ihrem Bezug')}; das Gelaende am "
                  f"Standpunkt liegt bei z = {gelaende:.2f} m (gemessen).")
    elif bezug != bezug_kamera:
        grund += (f" Ueber {BEZUG_IM_SATZ.get(bezug_kamera, 'dem Bezug der Kamera')} sind es "
                  f"{ueber_bezug:.2f} m. Das Gelaende am Standpunkt ist NICHT gemessen.")
    elif bezug_kamera == "huellbox_unterkante":
        grund += (" Wie hoch das ueber dem Gelaende ist, ist NICHT gemessen: Unter dem "
                  "Standpunkt wurde keine Gelaendeflaeche erkannt.")
    return {"gemessen": True, "kamerahoehe_m": hoehe, "augenhoch": augenhoch,
            "band_m": (unten, oben), "grund": grund, "bezug": bezug,
            "bezug_z": bezug_z,
            "ueber_bezug_m": ueber_bezug, "bezug_der_kamera": bezug_kamera,
            "ueber_gelaende_m": hoehe if gelaende is not None else None,
            "gelaende_am_standpunkt_z": gelaende, "gelaende_nahe_z": nahe_z,
            "gelaende_nahe_abstand_m": nahe_abstand, "referenzpunkt": referenzpunkt}


def augenhohe_standpunkte(kameras, *, bestellt: int | None = None,
                          band_m: tuple = AUGENHOEHE_BAND_M) -> dict:
    """Wieviele der gelieferten Standpunkte stehen auf Augenhöhe — und wieviele fehlen?

    **Der Anlass.** Bestellt waren drei augenhohe Perspektiven. Demolauf 16 und 17
    lieferten zwei Standpunkte, von denen einer augenhoch war und einer bei 54.35 m stand.
    Beide Läufe meldeten das nicht als Fehlbetrag, sondern gar nicht: Der eine Standpunkt
    wurde vor der Diffusion abgelehnt (richtig, 54 m sind keine Augenhöhe), der andere
    gerendert — und die Frage «waren es drei?» stellte niemand.

    ``bestellt`` ist ausdrücklich ein **Parameter und keine Konstante**: Wieviele
    Perspektiven bestellt sind, gehört zum Auftrag und nicht zur Bibliothek. Ohne Angabe
    wird nur gezählt, nicht verglichen.

    Returns:
        ``{n_gelieferte, n_augenhoch, n_ungemessen, bestellt, fehlbetrag, je_kamera,
        warnungen}``. ``fehlbetrag`` ist ``None``, solange niemand sagt, wieviele bestellt
        waren — eine Lücke gegen eine ungenannte Zahl wäre keine.
    """
    liste = list(kameras or [])
    je = [dict(augenhoehe_befund(k, band_m=band_m),
               kamera=(k.get("name") if isinstance(k, dict) else None))
          for k in liste]
    n_augenhoch = sum(1 for b in je if b["augenhoch"] is True)
    n_ungemessen = sum(1 for b in je if not b["gemessen"])

    fehlbetrag = None
    warnungen = []
    if bestellt is not None:
        fehlbetrag = max(0, int(bestellt) - n_augenhoch)
        if fehlbetrag:
            warnungen.append(
                f"Bestellt waren {int(bestellt)} augenhohe Perspektiven, geliefert sind "
                f"{n_augenhoch} — es fehlen {fehlbetrag}. Von {len(liste)} Standpuenkten "
                f"stehen {len(liste) - n_augenhoch - n_ungemessen} ausserhalb des Bandes "
                f"{band_m[0]:.2f}–{band_m[1]:.2f} m und {n_ungemessen} sind ungemessen. "
                f"Ein abgelehnter Standpunkt ist KEIN gelieferter: Wer nur die Bilder "
                f"zaehlt, zaehlt die Ablehnung als Erfolg mit.")
    if n_ungemessen:
        warnungen.append(
            f"{n_ungemessen} Standpunkt(e) ohne `auge`/`gelaende_z`: NICHT GEMESSEN. Sie "
            f"zaehlen weder als augenhoch noch als daneben.")
    return {"n_gelieferte": len(liste), "n_augenhoch": n_augenhoch,
            "n_ungemessen": n_ungemessen, "bestellt": bestellt,
            "fehlbetrag": fehlbetrag, "je_kamera": je, "warnungen": warnungen}

def shift_aus_ziel(auge, blick_auf, *, brennweite_mm: float = BRENNWEITE_MM) -> dict:
    """Wieviel Shift ersetzt genau diese Kippung?

    **Der Kern in einem Satz:** ``shift_mm = brennweite_mm · tan(Neigungswinkel)``. Der
    Shift in Tangenseinheiten ist nichts anderes als der Winkel, um den sonst gekippt
    würde — ``s = Δh / d``, Höhenunterschied durch waagrechten Abstand.

    Daraus folgt die Eigenschaft, die alles Weitere trägt: Ein Shift verschiebt den
    **Rahmen**, er dreht ihn nicht. Der Rahmen ist danach **nicht mehr symmetrisch zur
    Achse** — oben bleibt mehr Platz, unten weniger. Das ist der Grund, warum ein
    stärkerer Shift den Gebäudefuss aus dem Bild drängt und die Kamera weiter
    zurückzwingt (Recherche §4.3: der zweite Term, den man übersieht).

    Args:
        auge: Standort der Kamera.
        blick_auf: Das Ziel, das der **gekippte** Modus anvisieren würde.
        brennweite_mm: Kleinbild-Brennweite.

    Returns:
        ``{shift_mm, shift_tangens, neigung_grad, waagrechtes_ziel, abstand_m,
        ueber_grenze, grenze_mm, warnungen}``.

        ``waagrechtes_ziel`` ist das Ziel, das die Kamera im Shift-Modus tatsächlich
        anschaut: dieselbe Richtung in der Grundrissebene, aber auf Augenhöhe. Damit ist
        die Achse waagrecht, und senkrechte Kanten bleiben senkrecht.

        ``shift_mm`` ist ``0.0``, wenn das Ziel schon auf Augenhöhe liegt — dann ist
        nichts zu ersetzen, und der Shift-Modus liefert dasselbe Bild wie der gekippte.
    """
    ax, ay, az = float(auge[0]), float(auge[1]), float(auge[2])
    zx, zy, zz = float(blick_auf[0]), float(blick_auf[1]), float(blick_auf[2])
    abstand = math.hypot(zx - ax, zy - ay)
    waagrecht = (zx, zy, az)

    if abstand <= 1e-9:
        # Ein Ziel senkrecht über oder unter der Kamera. Kein Shift der Welt bildet das
        # mit waagrechter Achse ab — gemeldet, nicht durch eine Zahl überspielt.
        return {"shift_mm": 0.0, "shift_tangens": 0.0, "neigung_grad": 0.0,
                "waagrechtes_ziel": waagrecht, "abstand_m": 0.0,
                "ueber_grenze": False, "grenze_mm": float(MAX_SHIFT_MM),
                "warnungen": (
                    "Das Blickziel liegt senkrecht über oder unter der Kamera "
                    "(waagrechter Abstand 0). Mit waagrechter Achse ist es nicht "
                    "abzubilden; der Shift-Modus kann hier nichts leisten.",)}

    tangens = (zz - az) / abstand
    shift_mm = float(brennweite_mm) * tangens
    ueber = abs(shift_mm) > MAX_SHIFT_MM

    warnungen = []
    if ueber:
        warnungen.append(
            f"Der nötige Shift beträgt {shift_mm:.1f} mm und übersteigt damit die "
            f"{MAX_SHIFT_MM:.0f} mm, die ein wirkliches Kleinbild-Shift-Objektiv leistet "
            f"(Bildkreis). Gerechnet wird er trotzdem — unsere Kamera hat keinen "
            f"Bildkreis. Aber dieses Bild ist mit einer wirklichen Kamera nicht "
            f"aufnehmbar, und es ist damit kein Beleg dafür, wie Architektur fotografiert "
            f"wird. Wer es echt haben will: weiter weg oder längere Brennweite."
        )

    return {
        "shift_mm": shift_mm,
        "shift_tangens": tangens,
        "neigung_grad": math.degrees(math.atan(tangens)),
        "waagrechtes_ziel": waagrecht,
        "abstand_m": abstand,
        "ueber_grenze": ueber,
        "grenze_mm": float(MAX_SHIFT_MM),
        "warnungen": tuple(warnungen),
    }


def blender_shift_y(shift_mm: float,
                    sensor_breite_mm: float = SENSOR_BREITE_MM) -> float:
    """Millimeter auf dem Sensor → Blenders ``shift_y``.

    Blender gibt den Shift als **Anteil der Sensorkante an, die ``sensor_fit``
    bestimmt** — nicht in Millimetern und, anders als hier zuerst stand, auch nicht
    pauschal als Anteil der grösseren *Bild*kante. Bei uns ist die Bezugskante immer
    ``SENSOR_BREITE_MM``, denn :func:`bildwinkel` setzt die Sensorbreite fest auf 36 mm
    und leitet die Höhe aus dem Seitenverhältnis ab.

    **Am Gerät geprüft** (``auf-33``, 23.08.2026), und die Prüfung war nötig: Ein Shift
    von 0,34 verschob das Bild um **174,088 Bildpunkte** gegen 174,080 vorhergesagte —
    exakt linear. Im Hochformat ergaben sich **36,595 Bildpunkte** gegen 36,616
    vorhergesagte; die Alternative „Anteil der grösseren Bildkante" hätte 54,924
    verlangt und ist damit **widerlegt**.

    ``shift_mm / 36`` ist also richtig — **aber nur, weil der Runner ``sensor_fit``
    ausdrücklich stellt.** Mit Blenders Vorgabe ``AUTO`` wäre die Sensorbreite im
    Hochformat 24 statt 36 mm und der waagrechte Bildwinkel 37,8° statt 54,4°. Die
    Vorsichtsmassnahme war also nicht überflüssig, sondern tragend.
    """
    return float(shift_mm) / float(sensor_breite_mm)

#: Ab welchem Anteil des angeforderten Deckungsgrads eine Kamera als „zu weit weg"
#: gemeldet wird.
#:
#: Der Grund ist am echten Lauf aufgefallen (18.08.2026): Bei einem 2-m-Körper setzt
#: nicht der Bildwinkel den Abstand, sondern die Untergrenze aus Wandabstand — die Kamera
#: steht 11 m von einem 2-m-Objekt, und das Bauwerk füllt gut 2 % der Bildfläche. Das ist
#: kein Fehler: ``WANDABSTAND_M`` und ``AUGENHOEHE_M`` sind Gebäudemasse, und für ein
#: Gebäude stimmt die Rechnung. Aber der Torwächter lässt Bauwerke ab 1 m durch, und über
#: diesen unteren Teil der Spanne liefert das Verfahren eine schlechte Komposition.
#:
#: **Gemeldet statt stillschweigend geliefert.** Ein Bild, auf dem das Bauwerk ein Fleck
#: ist, sieht wie ein Fehler des Bildmodells aus — die Ursache liegt aber in der Kamera,
#: und niemand würde dort suchen. 0.6 ist eine Setzung: deutlich unter dem Angeforderten,
#: aber nicht schon bei jeder Abweichung.
FUELLGRAD_WARNSCHWELLE = 0.6

#: Höchstzahl der Rückschub-Durchläufe. Danach wird die letzte Position geliefert und
#: als unvollkommen gekennzeichnet. Verweigern wäre schlechter: eine Kamera, die knapp
#: schneidet, ist brauchbarer als keine.
MAX_DURCHLAEUFE = 20

#: Punkte näher als das gelten als hinter der Kamera. Nicht 0, weil die perspektivische
#: Division dort gegen unendlich läuft.
MIN_TIEFE_M = 0.5

#: Anteil der Reststrecke je Schritt beim Heranziehen vor einer Verdeckung.
ZIEH_SCHRITT = 0.12

#: Untergrenze beim Heranziehen. Näher als 6 m an das Blickziel ergibt kein Gebäudebild
#: mehr, sondern einen Fassadenausschnitt.
MIN_ZIEH_ABSTAND_M = 6.0

#: Sicherheitsabstand um die Hüllbox beim Heranziehen. Die Kamera darf nie hinein.
HUELLBOX_PUFFER_M = 3.0

#: Höchstzahl der Zieh-Schritte.
MAX_ZIEH_SCHRITTE = 8


# --------------------------------------------------------------------------------------
# Vektorrechnung, klein gehalten
# --------------------------------------------------------------------------------------

def _minus(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _plus(a, b):
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _mal(a, s):
    return (a[0] * s, a[1] * s, a[2] * s)


def _punkt(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _kreuz(a, b):
    return (a[1] * b[2] - a[2] * b[1],
            a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0])


def _laenge(a):
    return math.sqrt(_punkt(a, a))


def _normiert(a):
    """Einheitsvektor, oder ``None`` bei Nulllänge.

    ``None`` statt einer Ausnahme, weil der einzige Weg hierher ein entarteter Fall ist
    (Kamera exakt im Blickziel), den die Aufrufer als Befund melden sollen — nicht als
    Absturz.
    """
    laenge = _laenge(a)
    if laenge <= 0.0 or not math.isfinite(laenge):
        return None
    return (a[0] / laenge, a[1] / laenge, a[2] / laenge)


# --------------------------------------------------------------------------------------
# Bildwinkel
# --------------------------------------------------------------------------------------

def bildwinkel(brennweite_mm: float = BRENNWEITE_MM, *,
               seitenverhaeltnis: float = 16 / 9,
               sensor_breite_mm: float = SENSOR_BREITE_MM) -> tuple[float, float]:
    """Brennweite → ``(horizontal, vertikal)`` als Öffnungswinkel im Bogenmass.

    Der vertikale Winkel wird aus dem **Seitenverhältnis** abgeleitet, nicht aus einer
    festen Sensorhöhe. Das ist der Punkt, an dem die Bildproportion überhaupt in die
    Rechnung eingeht: Ein 16:9-Bild braucht bei gleichem Gebäude einen anderen Abstand
    als ein 4:3-Bild. Die Hauptfundstelle des Bestands rechnet mit fest verdrahteten
    27 mm Sensorhöhe und übersieht das; ihr Vorläufer macht es richtig. Hier gewinnt
    der Vorläufer.

    Raises:
        ValueError: Brennweite, Seitenverhältnis oder Sensorbreite nicht positiv-endlich.
            Ein Bildwinkel aus einer Brennweite von 0 wäre 180° — eine Zahl, die
            entsteht, aber nichts bedeutet.
    """
    for name, wert in (("brennweite_mm", brennweite_mm),
                       ("seitenverhaeltnis", seitenverhaeltnis),
                       ("sensor_breite_mm", sensor_breite_mm)):
        if not isinstance(wert, (int, float)) or isinstance(wert, bool):
            raise ValueError(f"{name} muss eine Zahl sein, war: {wert!r}")
        if not math.isfinite(float(wert)) or float(wert) <= 0.0:
            raise ValueError(f"{name} muss positiv und endlich sein, war: {wert!r}")

    sensor_hoehe_mm = sensor_breite_mm / seitenverhaeltnis
    hfov = 2.0 * math.atan(sensor_breite_mm / (2.0 * brennweite_mm))
    vfov = 2.0 * math.atan(sensor_hoehe_mm / (2.0 * brennweite_mm))
    return hfov, vfov


# --------------------------------------------------------------------------------------
# Richtungen
# --------------------------------------------------------------------------------------

#: Die zwölf Richtungen: Kürzel → (Grundazimut in Grad, Vielfaches von ``bias_grad``).
#:
#: Der Azimut zählt im Uhrzeigersinn ab Nord und beschreibt, **wo die Kamera steht** —
#: ``n`` heisst: nördlich des Gebäudes, mit Blick nach Süden.
#:
#: Vier frontal, senkrecht auf eine Fassade. Acht diagonal: Primärrichtung, dann um
#: ``bias_grad`` in einen Quadranten gedreht. ``nNE`` liest sich als „von Norden, nach
#: Nordost gedreht" — die Nordfassade führt, die Ostfassade begleitet.
#:
#: **Diese Vorzeichen sind die Stelle, an der sich der Bestand nachweislich vertan hat**
#: (die N/S-Diagonalen waren invertiert und tragen dort einen Korrekturkommentar). Darum
#: stehen sie hier als Tabelle statt als Rechnung, und darum prüft der Test jede der acht
#: Diagonalen bei ``bias_grad=45`` gegen ihre Himmelsrichtung.
RICHTUNGEN = {
    "n":   (0.0, 0),
    "e":   (90.0, 0),
    "s":   (180.0, 0),
    "w":   (270.0, 0),
    "nNE": (0.0, +1),
    "nNW": (0.0, -1),
    "eEN": (90.0, -1),
    "eES": (90.0, +1),
    "sSE": (180.0, -1),
    "sSW": (180.0, +1),
    "wWS": (270.0, -1),
    "wWN": (270.0, +1),
}

#: **Deutsche Kürzel als Gleichwort** (auf-20261021-314, B2): «nNO» für «nNE» liess einen
#: Auftrag mit Mängeln still in der Warteschlange liegen. Eindeutig, weil der einzige
#: Unterschied «O» (Ost) statt «E» ist und kein englisches Kürzel ein «O» trägt; N, S und W
#: heissen in beiden Sprachen gleich. Gelesen wird immer das englische Kürzel; was umgedeutet
#: wurde, sagt das Ergebnis.
GLEICHWORTE_DEUTSCH = {"o": "e", "nNO": "nNE", "oON": "eEN", "oOS": "eES", "sSO": "sSE"}


def kuerzel_lesen(kuerzel):
    """``(englisch, umgedeutet)`` — ein deutsches Kürzel aus :data:`GLEICHWORTE_DEUTSCH` wird
    zum englischen; jedes andere bleibt, wie es ist (``umgedeutet`` False)."""
    if isinstance(kuerzel, str) and kuerzel in GLEICHWORTE_DEUTSCH:
        return GLEICHWORTE_DEUTSCH[kuerzel], True
    return kuerzel, False


#: Die zwölf Kürzel in der Reihenfolge, in der sie ausgegeben werden: erst die vier
#: Frontalen, dann die acht Diagonalen im Uhrzeigersinn ab Nord.
RICHTUNGSFOLGE = ("n", "e", "s", "w",
                  "nNE", "eEN", "eES", "sSE", "sSW", "wWS", "wWN", "nNW")


def richtungen(bias_grad: float = BIAS_GRAD) -> dict:
    """Die zwölf Kürzel → Azimut in Grad.

    ``bias_grad`` regelt das Verhältnis der beiden sichtbaren Fassaden bei den
    Diagonalen — das ist architektonisches Bildwissen, keine Programmierung:

    * **30°** — die primäre Fassade dominiert, etwa 2/3 zu 1/3.
    * **35°** — ausgewogen, etwa 60/40. Vorgabe.
    * **45°** — echter Eckblick, 50/50. Bei genau 45° fallen je zwei Diagonalen auf
      dieselbe Himmelsrichtung; aus zwölf Richtungen werden acht verschiedene Blicke.
      Das ist kein Fehler, sondern die Aussage des Reglers.

    Raises:
        ValueError: ``bias_grad`` liegt nicht in ``(0, 90)``. Bei 0 fällt die Diagonale
            mit der Frontalen zusammen, bei 90 mit der nächsten Frontalen — in beiden
            Fällen entstünden Doppelbilder statt Eckblicken.
    """
    if isinstance(bias_grad, bool) or not isinstance(bias_grad, (int, float)):
        raise ValueError(f"bias_grad muss eine Zahl sein, war: {bias_grad!r}")
    bias = float(bias_grad)
    if not math.isfinite(bias) or not (0.0 < bias < 90.0):
        raise ValueError(
            f"bias_grad muss zwischen 0 und 90 Grad liegen (ausschliesslich), war: {bias}. "
            "Bei 0 fiele die Diagonale auf die Frontale, bei 90 auf die nächste Frontale."
        )
    return {kuerzel: (grund + faktor * bias) % 360.0
            for kuerzel, (grund, faktor) in RICHTUNGEN.items()}


def _achsen_aus_azimut(azimut_grad: float) -> tuple[tuple, tuple]:
    """Azimut → ``(standort_richtung, blick_richtung)`` in der XY-Ebene.

    Nord ist ``+Y``, Ost ``+X``, gezählt im Uhrzeigersinn — die Konvention des Kompasses,
    nicht die des Einheitskreises. Wer hier ``cos``/``sin`` vertauscht, dreht die ganze
    Anlage um 90°, und zwar unauffällig.
    """
    a = math.radians(azimut_grad)
    standort = (math.sin(a), math.cos(a), 0.0)
    return standort, (-standort[0], -standort[1], 0.0)


def sichtbare_breite(masse, azimut_grad: float) -> float:
    """Wie breit das Gebäude aus dieser Richtung erscheint, in Metern.

    Die Hüllbox ist achsparallel; aus schräger Sicht wird ihre Silhouette breiter als
    jede einzelne Seite. Die Breite quer zur Blickrichtung ist ``|dx·sin a| + |dy·cos a|``
    — für die Frontale genau ``dx`` bzw. ``dy``, für die 45°-Ecke eines quadratischen
    Grundrisses genau die Diagonale.

    **Das ist eine Verbesserung gegenüber dem Bestand, keine Übernahme.** Dort steht
    ``max(breite, tiefe, grundriss_diagonale)`` — und weil die Diagonale eines Rechtecks
    *immer* mindestens so gross ist wie jede seiner Seiten, gewinnt sie ausnahmslos. Das
    ``max`` ist toter Code, und die Folge ist eine Kamera, die auch bei der Frontalen auf
    Diagonalabstand steht. Bei einem 60 × 12 m langen Riegel sind das 61 m statt 60 m —
    harmlos. Bei einem 30 × 30 m Kubus 42 m statt 30 m: das Gebäude füllt nur noch gut
    zwei Drittel des vorgesehenen Anteils. Richtungsabhängig gerechnet verschwindet der
    Fehler ganz.
    """
    return sum(sichtbare_fassaden(masse, azimut_grad))


def sichtbare_fassaden(masse, azimut_grad: float) -> tuple[float, float]:
    """Die **zwei Summanden** von :func:`sichtbare_breite`, absteigend sortiert.

    ``sichtbare_breite`` addiert ``|dx·cos a|`` und ``|dy·sin a|``, und diese beiden Zahlen
    sind keine Rechenzwischenschritte: Es sind die **Bildbreiten der beiden sichtbaren
    Fassaden**. Bei einer Frontalen ist eine davon null — man sieht eine Fassade und
    keinen Körper. Bei 45° auf einem quadratischen Grundriss sind sie gleich.

    Herausgezogen, weil :func:`zweite_fassade` und damit die Standpunktwahl genau auf
    dieser Zerlegung steht — und weil eine Grösse, auf der eine Auswahl beruht, einzeln
    prüfbar sein muss.
    """
    dx, dy, _ = masse
    a = math.radians(azimut_grad)
    w1 = abs(float(dx) * math.cos(a))
    w2 = abs(float(dy) * math.sin(a))
    return (w1, w2) if w1 >= w2 else (w2, w1)


def zweite_fassade(masse, azimut_grad: float) -> float:
    """Wie stark die **schwächere** der beiden sichtbaren Fassaden mitträgt, 0…1.

    ``0`` heisst: nur eine Fassade im Bild — eine Aufrissaufnahme, kein Körper. ``1``
    heisst: beide gleich breit, der echte Eckblick.

    **Warum das überhaupt ein Mass braucht.** ``kamerasatz`` selbst nennt eine exakt
    mittige Frontale „symmetrisch und damit bildlich tot" und schiebt sie deshalb um
    :data:`FRONTAL_VERSATZ` zur Seite; :func:`richtungen` begründet den Bias damit, dass
    er „das Verhältnis der beiden sichtbaren Fassaden" regelt. Die Grösse stand also
    schon zweimal im Code — beide Male als Begründung, nie als Zahl. Hier ist sie die
    Zahl, mit der sich eine Auswahl treffen lässt.

    Ohne Grundrissausdehnung ist die Frage sinnlos; dann kommt ``0.0`` zurück, weil ein
    Körper ohne Grundfläche auch keine zweite Fassade hat.
    """
    breit, schmal = sichtbare_fassaden(masse, azimut_grad)
    if breit <= 0.0:
        return 0.0
    anteil = schmal / breit
    # RUNDUNGSRAUSCHEN AUF NULL ZIEHEN, und das ist hier kein Schoenheitsfehler.
    #
    # `math.cos(math.radians(90.0))` ist 6.1e-17 und nicht 0. Bei der Frontalen nach
    # Osten kommt darum ein Anteil von rund 1e-18 heraus statt der glatten Null — und
    # eine Auswahl, die „zweite Fassade vorhanden?" mit `> 0` fragt, laesst sie durch.
    # Gemessen: Von den vier Frontalen fiel so nur `n` heraus (dort ist `sin(0)` exakt
    # null), waehrend `e`, `s` und `w` als Kandidaten weiterliefen. Der Filter sah
    # richtig aus und war zu drei Vierteln unwirksam.
    #
    # Dieselbe Schwelle wie `DEGENERIERT_ANTEIL` und aus demselben Grund: Unterhalb davon
    # ist eine Flaeche keine Flaeche mehr, sondern Rest einer Division.
    return anteil if anteil > DEGENERIERT_ANTEIL else 0.0


def sichtbare_tiefe(masse, azimut_grad: float) -> float:
    """Wie tief das Gebäude in Blickrichtung ausgedehnt ist, in Metern.

    Die Gegenrechnung zu ``sichtbare_breite``: ``|dx·cos a| + |dy·sin a|``. Gebraucht,
    weil der Abstand zur Gebäude**mitte** gerechnet wird, die vordere Fassade aber um die
    halbe Tiefe näher steht.
    """
    dx, dy, _ = masse
    a = math.radians(azimut_grad)
    return abs(dx * math.sin(a)) + abs(dy * math.cos(a))


# --------------------------------------------------------------------------------------
# Der analytische Abstand
# --------------------------------------------------------------------------------------

def _grundrissecken(masse, azimut_grad: float):
    """Die vier Grundrissecken als ``(quer, tiefe)`` im Kamerasystem, Mitte = Ursprung.

    ``quer`` ist der seitliche Abstand von der Blickachse, ``tiefe`` der Versatz LÄNGS ihr:
    positiv heisst näher an der Kamera. Die beiden Achsen sind dieselben, auf denen
    :func:`sichtbare_breite` und :func:`sichtbare_tiefe` stehen.
    """
    a = math.radians(azimut_grad)
    hx, hy = float(masse[0]) / 2.0, float(masse[1]) / 2.0
    return [(sx * hx * math.cos(a) - sy * hy * math.sin(a),
             sx * hx * math.sin(a) + sy * hy * math.cos(a))
            for sx in (-1.0, 1.0) for sy in (-1.0, 1.0)]


def silhouettenbreite(ecken, abstand_m: float) -> float:
    """Wie breit die Silhouette im Bild steht, in Brennweiten — oder ``inf``.

    Jede Ecke wird EINZELN projiziert (``quer / Abstand zur Kamera``), und zwar an ihrer
    eigenen Tiefe. Der Bildrand ist die Spanne zwischen dem linkesten und dem rechtesten
    dieser Punkte. Steht eine Ecke in oder hinter der Kameraebene, ist die Frage
    unbeantwortbar und die Antwort ``inf`` — nicht eine grosse Zahl.
    """
    xs = []
    for quer, tiefe in ecken:
        d = abstand_m - tiefe
        if d <= 1e-9:
            return math.inf
        xs.append(quer / d)
    return max(xs) - min(xs)


def _abstand_fuer_silhouettenbreite(ecken, ziel: float, untergrenze: float) -> float:
    """Der Abstand, bei dem die Silhouette genau ``ziel`` Brennweiten breit steht.

    ``silhouettenbreite`` fällt streng monoton mit dem Abstand — darum ist die Nullstelle
    eindeutig und eine Intervallhalbierung exakt bis auf die Rechengenauigkeit. Eine
    geschlossene Formel gäbe es auch, aber nur je Fall: welche der vier Ecken den Rand
    setzt, wechselt mit dem Blickwinkel. Die Halbierung braucht diese Fallunterscheidung
    nicht und kann sie darum auch nicht falsch treffen.
    """
    if not (ziel > 0.0) or not math.isfinite(ziel):
        return untergrenze
    lo = untergrenze + 1e-9              # näher stünde die Kamera IM Bauwerk
    hi = max(lo * 2.0, 1.0)
    for _ in range(200):                 # Obergrenze suchen, bis die Silhouette klein genug ist
        if silhouettenbreite(ecken, hi) <= ziel:
            break
        hi *= 2.0
    else:
        return hi
    for _ in range(200):                 # 200 Halbierungen — weit unter die Rechengenauigkeit
        mitte = (lo + hi) / 2.0
        if mitte <= lo or mitte >= hi:
            break
        if silhouettenbreite(ecken, mitte) > ziel:
            lo = mitte
        else:
            hi = mitte
    return hi


def abstand_aus_bildwinkel(masse, azimut_grad: float, *,
                           hoehe_ueber_grund: float,
                           brennweite_mm: float = BRENNWEITE_MM,
                           seitenverhaeltnis: float = 16 / 9,
                           deckungsgrad: float = DECKUNGSGRAD) -> dict:
    """Wie weit die Kamera stehen muss, damit das Gebäude den vorgesehenen Anteil füllt.

    Zwei Kandidaten, der grössere gewinnt: einer, damit die Breite passt, einer für die
    Höhe. Der vertikale Bedarf wird **von der Zielhöhe aus asymmetrisch** gemessen — nach
    oben bis zur Traufe, nach unten bis zum Fuss, der grössere zählt. Eine halbe
    Gebäudehöhe anzusetzen wäre falsch, weil das Blickziel bei einem hohen Bau eben
    **nicht** in der Mitte der Fassade sitzt; bei einem zwanziggeschossigen Haus liegt es
    im ersten Fünftel.

    Args:
        masse: Kantenlängen ``(dx, dy, dz)`` in Metern.
        azimut_grad: Wo die Kamera steht, im Uhrzeigersinn ab Nord.
        hoehe_ueber_grund: Höhe des Blickziels über der Gebäudeunterkante, in Metern.

    Returns:
        dict mit ``abstand_m`` und den Zwischenwerten, die dazu geführt haben
        (``breite_m``, ``tiefe_m``, ``abstand_breite_m``, ``abstand_hoehe_m``,
        ``untergrenze_m``, ``massgebend``). Wer einen Abstand für falsch hält, soll
        nachsehen können, welcher der drei Kandidaten ihn gesetzt hat.

    Raises:
        ValueError: ``deckungsgrad`` liegt nicht in ``(0, 1]``, oder eines der Masse ist
            negativ bzw. nicht endlich.
    """
    if isinstance(deckungsgrad, bool) or not isinstance(deckungsgrad, (int, float)):
        raise ValueError(f"deckungsgrad muss eine Zahl sein, war: {deckungsgrad!r}")
    deckung = float(deckungsgrad)
    if not math.isfinite(deckung) or not (0.0 < deckung <= 1.0):
        raise ValueError(
            f"deckungsgrad muss in (0, 1] liegen, war: {deckung}. Über 1 hiesse, das "
            "Gebäude solle grösser als das Bild sein — dann ist jeder Abstand zu klein."
        )
    masse = tuple(float(m) for m in masse)
    if len(masse) != 3 or any(not math.isfinite(m) or m < 0.0 for m in masse):
        raise ValueError(f"masse muss drei nichtnegative endliche Zahlen sein, war: {masse!r}")

    hfov, vfov = bildwinkel(brennweite_mm, seitenverhaeltnis=seitenverhaeltnis)
    breite = sichtbare_breite(masse, azimut_grad)
    tiefe = sichtbare_tiefe(masse, azimut_grad)

    # Asymmetrisch von der Zielhöhe aus, siehe Docstring.
    nach_oben = max(0.0, masse[2] - hoehe_ueber_grund)
    nach_unten = max(0.0, hoehe_ueber_grund)
    halbe_hoehe = max(nach_oben, nach_unten)

    d_breite = (breite / 2.0) / math.tan(hfov / 2.0) / deckung
    d_hoehe = halbe_hoehe / math.tan(vfov / 2.0) / deckung

    # Wie tief liegen die Punkte, die die Silhouette seitlich begrenzen?
    #
    # Für die HÖHE ist die Antwort die halbe Tiefe: oben und unten begrenzt dieselbe, dem
    # Betrachter zugewandte Gebäudekante das Bild, und die steht um `tiefe/2` näher als die
    # Mitte. `d_hoehe + tiefe/2` ist damit genau richtig, und daran ändert sich nichts.
    #
    # Für die BREITE ist es nicht die Vorderkante, und das hat bis zum 01.09.2026 zu viel
    # Abstand gekostet — an einem schräg gesehenen Baukörper 206,66 m statt 152,23 m, und das
    # Bauwerk füllte 50,9 % der Bildbreite statt der angeforderten 70 %. Seitlich begrenzen
    # zwei einander diagonal gegenüberliegende Grundrissecken das Bild, eine näher und eine
    # ferner als die Mitte — nicht die Vorderkante.
    #
    # **Eine Formel für den Tiefenversatz dieser Ecken reicht nicht**, und der Irrtum gehört
    # hierher: Bei der FRONTALEN fällt der seitliche Rand nicht auf eine Ecke, sondern auf
    # eine senkrechte KANTE, die von vorn nach hinten läuft. Im Bild zählt dann ihr vorderes
    # Ende. Wer stattdessen mit dem Tiefenversatz der Ecke rechnet, setzt die Kamera bei der
    # Frontalen zu nah — gemessen an einem 8 × 5 m Bau: 64,7 % statt der richtigen 77,6 %.
    #
    # Darum wird nicht der Versatz gerechnet, sondern die Silhouette selbst: jede der vier
    # Grundrissecken einzeln projiziert, an ihrer eigenen Tiefe, und der Abstand gesucht, bei
    # dem der Abstand zwischen linkestem und rechtestem Bildpunkt genau `deckung` der
    # Bildbreite misst. Welche Ecke dabei gewinnt, entscheidet die Projektion, nicht eine
    # Fallunterscheidung im Kopf.
    _ecken = _grundrissecken(masse, azimut_grad)
    d_breite_exakt = _abstand_fuer_silhouettenbreite(
        _ecken, 2.0 * deckung * math.tan(hfov / 2.0), tiefe / 2.0)
    # Der Tiefenversatz der beiden BREITENECKEN — als Auskunft, nicht als Rechenweg.
    seit = min(abs(t) for q, t in _ecken if abs(abs(q) - breite / 2.0) < 1e-9)

    # Die halbe Tiefe kommt dazu, weil bis hier zur Gebäudemitte gerechnet wurde.
    untergrenze = tiefe / 2.0 + WANDABSTAND_M
    kandidaten = {"breite": d_breite_exakt,
                  "hoehe": d_hoehe + tiefe / 2.0,
                  "untergrenze": untergrenze}
    massgebend = max(kandidaten, key=kandidaten.__getitem__)

    return {
        "abstand_m": kandidaten[massgebend],
        "massgebend": massgebend,
        "breite_m": breite,
        "tiefe_m": tiefe,
        "halbe_hoehe_m": halbe_hoehe,
        "seitenecken_tiefe_m": seit,
        "abstand_breite_m": kandidaten["breite"],
        "abstand_hoehe_m": kandidaten["hoehe"],
        "untergrenze_m": untergrenze,
        "hfov_grad": math.degrees(hfov),
        "vfov_grad": math.degrees(vfov),
    }


# --------------------------------------------------------------------------------------
# Der Eckentest — passt das Gebäude wirklich ins Bild?
# --------------------------------------------------------------------------------------

def _kamerabasis(auge, blick_auf):
    """``(vorwaerts, rechts, oben)`` aus Standort und Blickziel, oder ``None``.

    ``None`` in zwei Fällen: Kamera steht im Blickziel, oder sie schaut exakt senkrecht.
    Senkrecht ist entartet, weil Welt-Z dann keine Referenz für „oben" mehr hergibt — die
    Bildrotation wäre frei wählbar. Das kommt bei Augenhöhen-Perspektiven nicht vor, aber
    eine Draufsicht ist ein legitimer Wunsch, und dann soll die Antwort ein Befund sein
    und kein stiller Unsinn.
    """
    vorwaerts = _normiert(_minus(blick_auf, auge))
    if vorwaerts is None:
        return None
    rechts = _normiert(_kreuz(vorwaerts, (0.0, 0.0, 1.0)))
    if rechts is None:
        return None
    oben = _kreuz(rechts, vorwaerts)
    return vorwaerts, rechts, oben


def _huellen_flaeche(punkte) -> float:
    """Fläche der konvexen Hülle einer Punktmenge in der Ebene.

    Andrews Monotone Chain plus Schnürsenkelformel — beides Lehrbuch, beides in dreissig
    Zeilen. Für acht Punkte ist jede Bibliothek dafür zu schwer, und eine Abhängigkeit ist
    in diesem Projekt eine Lizenzentscheidung (Regel 1).
    """
    p = sorted(set(punkte))
    if len(p) < 3:
        return 0.0

    def halb(pp):
        stapel = []
        for q in pp:
            while len(stapel) >= 2:
                (ax, ay), (bx, by) = stapel[-2], stapel[-1]
                if (bx - ax) * (q[1] - ay) - (by - ay) * (q[0] - ax) > 0:
                    break
                stapel.pop()
            stapel.append(q)
        return stapel[:-1]

    huelle = halb(p) + halb(list(reversed(p)))
    flaeche = 0.0
    for i in range(len(huelle)):
        x1, y1 = huelle[i]
        x2, y2 = huelle[(i + 1) % len(huelle)]
        flaeche += x1 * y2 - x2 * y1
    return abs(flaeche) / 2.0


#: Ab welchem Verhältnis von sichtbarer Breite zu Höhe ein Bauwerk «lang und flach» ist
#: (Entscheid 75, 08.10.2026). **GESETZT, nicht gemessen:** Der Anlass war eine Halle von
#: 66 × 10 × 3,45 m (Splat-Demo der HomeStation, Verhältnis rund 19); der Testbau (8 × 5 ×
#: 3,25 m, rund 2,5) und ein Wohnhaus bleiben weit darunter und unberührt.
LANG_FLACH_VERHAELTNIS = 4.0

#: Unter welchem sichtbaren Bildanteil der Hüllbox die ganze Ansicht eines langen, flachen
#: Bauwerks zu klein ist (Entscheid 75). An die Grenze der Prüfung angelehnt: Unter 20 %
#: Bauwerksanteil ist das Urteil «nicht beurteilbar» (Entscheid 70); die Hüllbox ist voller
#: als der Bau, darum liegt diese Schwelle etwas darüber. **GESETZT, nicht gemessen.**
AUSSCHNITT_SCHWELLE = 0.25

#: Welchen sichtbaren Bildanteil der Hüllbox der Ausschnitt anstrebt. Der Owner sagte
#: «mindestens rund ein Viertel des Bildes» für das Bauwerk; die Hüllbox ist eine
#: Obergrenze der Silhouette, darum hier 0,35. **GESETZT, nicht gemessen** — die Messung am
#: Splat-Demo steht als Auftrag an.
AUSSCHNITT_ZIEL = 0.35


def _beschnitten(polygon, *, grenze: float = 0.5):
    """Ein konvexes Polygon auf das Bildquadrat ``[-grenze, grenze]²`` geschnitten
    (Sutherland–Hodgman). Die Koordinaten sind die normierten Bildkoordinaten aus
    :func:`flaechenanteil`, in denen der Bildrand bei ±0,5 liegt."""
    def schneide(punkte, innen, schnitt):
        aus = []
        for i, p in enumerate(punkte):
            q = punkte[i - 1]
            if innen(p):
                if not innen(q):
                    aus.append(schnitt(q, p))
                aus.append(p)
            elif innen(q):
                aus.append(schnitt(q, p))
        return aus

    def an_x(wert):
        return lambda a, b: (wert, a[1] + (b[1] - a[1]) * (wert - a[0]) / (b[0] - a[0]))

    def an_y(wert):
        return lambda a, b: (a[0] + (b[0] - a[0]) * (wert - a[1]) / (b[1] - a[1]), wert)

    punkte = list(polygon)
    for innen, schnitt in ((lambda p: p[0] <= grenze, an_x(grenze)),
                           (lambda p: p[0] >= -grenze, an_x(-grenze)),
                           (lambda p: p[1] <= grenze, an_y(grenze)),
                           (lambda p: p[1] >= -grenze, an_y(-grenze))):
        if not punkte:
            break
        punkte = schneide(punkte, innen, schnitt)
    return punkte


def sichtbarer_flaechenanteil(auge, blick_auf, bbox, *,
                              brennweite_mm: float = BRENNWEITE_MM,
                              seitenverhaeltnis: float = 16 / 9,
                              shift_mm: float = 0.0) -> float:
    """Wie :func:`flaechenanteil`, aber nur der Teil **innerhalb des Bildes**.

    :func:`flaechenanteil` kappt bei 1,0 und zählt sonst auch, was über den Bildrand
    hinausragt — für die ganze Ansicht ist das gleichgültig, weil dort alles im Bild liegt.
    Beim Ausschnitt eines langen Bauwerks (Entscheid 75) laufen die Enden absichtlich
    hinaus, und gezählt werden darf nur, was man sieht.
    """
    gelesen = _lies_bbox(bbox)
    basis = _kamerabasis(auge, blick_auf)
    if gelesen is None or basis is None:
        return 0.0
    vorwaerts, rechts, oben = basis
    hfov, vfov = bildwinkel(brennweite_mm, seitenverhaeltnis=seitenverhaeltnis)
    grenze_h, grenze_v = math.tan(hfov / 2.0), math.tan(vfov / 2.0)
    versatz = float(shift_mm) / float(brennweite_mm)
    unten, obenecke = gelesen
    flach = []
    for x in (unten[0], obenecke[0]):
        for y in (unten[1], obenecke[1]):
            for z in (unten[2], obenecke[2]):
                v = _minus((x, y, z), auge)
                tiefe = _punkt(v, vorwaerts)
                if tiefe < MIN_TIEFE_M:
                    return 0.0
                flach.append((_punkt(v, rechts) / tiefe / grenze_h / 2.0,
                              (_punkt(v, oben) / tiefe - versatz) / grenze_v / 2.0))
    huelle = _konvexe_huelle(flach)
    beschnitten = _beschnitten(huelle)
    return min(1.0, _polygonflaeche(beschnitten)) if len(beschnitten) >= 3 else 0.0


def _konvexe_huelle(punkte):
    """Konvexe Hülle (Andrew), gegen den Uhrzeigersinn."""
    pts = sorted(set(punkte))
    if len(pts) <= 2:
        return pts

    def kreuz(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    untere, obere = [], []
    for p in pts:
        while len(untere) >= 2 and kreuz(untere[-2], untere[-1], p) <= 0:
            untere.pop()
        untere.append(p)
    for p in reversed(pts):
        while len(obere) >= 2 and kreuz(obere[-2], obere[-1], p) <= 0:
            obere.pop()
        obere.append(p)
    return untere[:-1] + obere[:-1]


def _polygonflaeche(punkte) -> float:
    return abs(sum(punkte[i - 1][0] * punkte[i][1] - punkte[i][0] * punkte[i - 1][1]
                   for i in range(len(punkte)))) / 2.0


def flaechenanteil(auge, blick_auf, bbox, *,
                   brennweite_mm: float = BRENNWEITE_MM,
                   seitenverhaeltnis: float = 16 / 9,
                   shift_mm: float = 0.0) -> float:
    """Welchen Anteil der BILDFLÄCHE die Hüllbox einnimmt.

    Warum diese Zahl neben ``fuellgrad`` stehen muss
    ------------------------------------------------
    ``fuellgrad`` misst die führende Länge — Breite oder Höhe, je nachdem welche den
    Abstand gesetzt hat. Das ist richtig für die Frage „wurde der Deckungsgrad
    eingehalten", und es ist **blind für das, was ein Mensch sieht.**

    Am 19.08.2026 an zwölf echten Blender-Läufen gemessen (40 × 26 × 15 m, quadratischer
    Rahmen): Der gemeldete Füllgrad lag bei **allen zwölf** zwischen 0.548 und 0.550 —
    praktisch konstant. Die tatsächlich eingenommene Bildfläche schwankte von **3.3 % bis
    9.6 %**, also um den Faktor drei. Die Zahl war richtig und sagte nichts.

    Der Grund ist keine Fehlfunktion, sondern Geometrie: Ein breiter, niedriger Bau kann
    einen quadratischen Rahmen gar nicht füllen. Erfüllt er die Breite, ist die Höhe
    zwangsläufig leer. Das ist eine Frage des **Formats** oder des **Vordergrunds**, nicht
    des Abstands — und darum gehört die Zahl gemeldet und nicht wegoptimiert.

    Gerechnet als konvexe Hülle der acht projizierten Hüllbox-Ecken. Das ist für einen
    Quader exakt und für ein Gebäude eine **Obergrenze**: Die Hüllbox ist voller als der
    Bau. Die gemessenen 3.3–9.6 % liegen entsprechend darunter.

    Returns:
        Anteil in ``[0, 1]``. ``0.0``, wenn die Kamerabasis entartet ist oder Ecken hinter
        der Kamera liegen — dort ist die Projektion keine Fläche mehr.
    """
    gelesen = _lies_bbox(bbox)
    basis = _kamerabasis(auge, blick_auf)
    if gelesen is None or basis is None:
        return 0.0
    vorwaerts, rechts, oben = basis
    hfov, vfov = bildwinkel(brennweite_mm, seitenverhaeltnis=seitenverhaeltnis)
    grenze_h = math.tan(hfov / 2.0)
    grenze_v = math.tan(vfov / 2.0)
    # Der Shift verschiebt den Rahmen gegen die Achse — in Tangenseinheiten ist er
    # ``shift_mm / brennweite``. Bei 0 fällt der Term weg und die Rechnung ist die alte.
    versatz = float(shift_mm) / float(brennweite_mm)

    unten, obenecke = gelesen
    flach = []
    for x in (unten[0], obenecke[0]):
        for y in (unten[1], obenecke[1]):
            for z in (unten[2], obenecke[2]):
                v = _minus((x, y, z), auge)
                tiefe = _punkt(v, vorwaerts)
                if tiefe < MIN_TIEFE_M:
                    return 0.0
                # Auf den Bildrahmen normiert: -0.5 .. +0.5 ist der sichtbare Bereich.
                flach.append((_punkt(v, rechts) / tiefe / grenze_h / 2.0,
                              (_punkt(v, oben) / tiefe - versatz) / grenze_v / 2.0))
    return min(1.0, _huellen_flaeche(flach))


def ecken_im_bild(auge, blick_auf, bbox, *,
                  brennweite_mm: float = BRENNWEITE_MM,
                  seitenverhaeltnis: float = 16 / 9,
                  bildrand: float = BILDRAND,
                  shift_mm: float = 0.0) -> dict:
    """Liegen alle acht Hüllbox-Ecken im Bild?

    Geprüft werden **alle acht Ecken einzeln**, nicht die Box als Ganzes. Für jede Ecke
    wird die Tiefe entlang der Blickachse gebildet, die seitlichen Anteile werden durch
    diese Tiefe geteilt — das ist die perspektivische Division — und gegen die
    Tangenswerte des Bildwinkels verglichen.

    Der Eckentest ist der Grund, warum die analytische Rechnung allein nicht genügt: Sie
    arbeitet mit einer Ersatzausdehnung und einem Ziel in der Mitte; der Eckentest prüft
    die Wirklichkeit einschliesslich der Kippung.

    ``shift_mm`` verschiebt den Rahmen gegen die Blickachse (Shift-Objektiv). Der Rahmen
    ist dann **nicht mehr symmetrisch**: nach oben ``grenze_v + s``, nach unten
    ``grenze_v - s``. Die Umstellung nach dem Rückschub bleibt geschlossen lösbar, weil
    ``s`` nicht von der Tiefe abhängt — nur wird jede Ecke jetzt gegen *ihre* Grenze
    gerechnet statt gegen eine gemeinsame. Bei ``shift_mm=0`` ist es Zeile für Zeile die
    frühere Rechnung.

    Mitgeliefert wird ``noetiger_rueckschub_m``: **wie weit** die Kamera entlang ihrer
    Blickachse zurück muss, damit alle acht Ecken hineinpassen. Diese Zahl ist nicht
    geschätzt, sondern umgestellt. Ein Rückschub um Δ entlang der Blickachse erhöht die
    Tiefe jeder Ecke um genau Δ und lässt ihre seitlichen Anteile unberührt; aus
    ``seitlich / (tiefe + Δ) ≤ grenze`` folgt unmittelbar ``Δ ≥ seitlich / grenze −
    tiefe``. Das Maximum über die acht Ecken ist die Antwort — in einem Schritt, ohne
    Tasten.

    Returns:
        dict mit ``passt`` (bool), ``max_ueberstehen`` (1.0 = genau auf der Kante,
        1.2 = 20 % zu gross fürs Bild), ``noetiger_rueckschub_m``,
        ``ecken_hinter_kamera`` und ``begruendung``. Bei entarteter Basis ``passt=False``
        mit der Begründung — nie eine Ausnahme.
    """
    gelesen = _lies_bbox(bbox)
    if gelesen is None:
        return {"passt": False, "max_ueberstehen": float("inf"),
                "noetiger_rueckschub_m": None, "ecken_hinter_kamera": 0,
                "begruendung": f"bbox unbrauchbar: {bbox!r}"}

    basis = _kamerabasis(auge, blick_auf)
    if basis is None:
        return {"passt": False, "max_ueberstehen": float("inf"),
                "noetiger_rueckschub_m": None, "ecken_hinter_kamera": 0,
                "begruendung": "Kamerabasis entartet — Kamera im Blickziel oder exakt senkrecht."}
    vorwaerts, rechts, oben = basis

    hfov, vfov = bildwinkel(brennweite_mm, seitenverhaeltnis=seitenverhaeltnis)
    grenze_h = math.tan(hfov / 2.0) * bildrand
    grenze_v = math.tan(vfov / 2.0) * bildrand

    # **Hier steckt die ganze Wirkung des Shifts.** Er verschiebt den Rahmen gegen die
    # Achse, und damit ist der Rahmen nicht mehr symmetrisch: Nach oben reicht er
    # ``grenze_v + versatz``, nach unten nur noch ``grenze_v - versatz``. Genau das ist
    # der Grund, warum ein stärkerer Shift den Gebäudefuss aus dem Bild drängt und die
    # Kamera weiter zurückzwingt (Recherche §4.3 — der Term, den man übersieht).
    versatz = float(shift_mm) / float(brennweite_mm)
    grenze_oben = grenze_v + versatz
    grenze_unten = grenze_v - versatz
    # **Relativ verglichen, nicht gegen die harte Null.** Der Grenzfall ist erreichbar
    # und keineswegs exotisch: Bei 24 mm Sensorhöhe (Kleinbild quer) verlässt die Achse
    # den Rahmen bei genau 12 mm Shift — dem Höchstwert wirklicher Objektive (Recherche
    # §4.4). Dort ist ``grenze_v`` rechnerisch exakt gleich ``versatz``, im Gleitkomma
    # aber um ein ULP daneben. Auf der falschen Seite dieses ULP liefert die Umstellung
    # keinen Fehler, sondern einen Rückschub von 1,5·10^16 Metern — eine Zahl, die
    # entsteht und nichts bedeutet. Der Vergleich ist darum relativ.
    if min(grenze_oben, grenze_unten) <= grenze_v * DEGENERIERT_ANTEIL:
        return {"passt": False, "max_ueberstehen": float("inf"),
                "noetiger_rueckschub_m": None, "ecken_hinter_kamera": 0,
                "begruendung": (
                    f"Der Shift von {shift_mm:.1f} mm ist bei {brennweite_mm:.0f} mm "
                    f"Brennweite grösser als der halbe Bildwinkel: Die Blickachse liegt "
                    f"dann ausserhalb des Rahmens. Rechnerisch möglich, fotografisch "
                    f"sinnlos — und keine Rückschubweite bringt das in Ordnung.")}

    unten, obenecke = gelesen
    ecken = [(x, y, z)
             for x in (unten[0], obenecke[0])
             for y in (unten[1], obenecke[1])
             for z in (unten[2], obenecke[2])]

    hinter = 0
    max_ueberstehen = 0.0
    noetig = 0.0
    for ecke in ecken:
        v = _minus(ecke, auge)
        tiefe = _punkt(v, vorwaerts)
        hoch = _punkt(v, oben)
        # Die Tiefe, die diese Ecke MINDESTENS braucht, um in den Rahmen zu passen.
        # Waagrecht symmetrisch, senkrecht getrennt nach oben und unten — bei
        # ``shift_mm=0`` sind beide Grenzen gleich und der Ausdruck fällt auf das
        # frühere ``max(|rechts|/grenze_h, |oben|/grenze_v)`` zurück.
        seitlich = max(abs(_punkt(v, rechts)) / grenze_h,
                       hoch / grenze_oben if hoch > 0.0 else 0.0,
                       -hoch / grenze_unten if hoch < 0.0 else 0.0)

        # Die Tiefe, ab der diese Ecke im Bild läge — und was daran heute fehlt.
        # MIN_TIEFE_M steht mit im Maximum, damit eine Ecke direkt auf der Blickachse
        # (seitlich = 0) nicht als „passt schon" durchgeht, während sie hinter der
        # Kamera liegt.
        noetig = max(noetig, max(seitlich, MIN_TIEFE_M) - tiefe)

        if tiefe < MIN_TIEFE_M:
            hinter += 1
            continue
        max_ueberstehen = max(max_ueberstehen, seitlich / tiefe)

    if hinter:
        return {"passt": False, "max_ueberstehen": float("inf"),
                "noetiger_rueckschub_m": noetig, "ecken_hinter_kamera": hinter,
                "begruendung": f"{hinter} von 8 Hüllbox-Ecken liegen hinter der Kamera "
                               f"(Tiefe unter {MIN_TIEFE_M} m). Die Kamera steckt im "
                               f"Gebäude; {noetig:.1f} m Rückschub bringen sie heraus."}

    passt = max_ueberstehen <= 1.0
    return {
        "passt": passt,
        "max_ueberstehen": max_ueberstehen,
        "noetiger_rueckschub_m": max(0.0, noetig),
        "ecken_hinter_kamera": 0,
        "begruendung": ("Alle acht Ecken im Bild."
                        if passt else
                        f"Grösstes Überstehen {max_ueberstehen:.3f} — das Gebäude ist um "
                        f"{(max_ueberstehen - 1.0) * 100:.1f} % zu gross für den Rahmen. "
                        f"{noetig:.1f} m Rückschub schaffen Platz."),
    }


def _shift_zu_steil(shift_mm: float, *, brennweite_mm: float, seitenverhaeltnis: float,
                    bildrand: float) -> bool:
    """Ob dieser Shift die Blickachse aus dem Rahmen schiebt — dieselbe Grenze wie in
    ``ecken_im_bild``, damit beide Stellen über denselben Fall gleich urteilen."""
    _, vfov = bildwinkel(brennweite_mm, seitenverhaeltnis=seitenverhaeltnis)
    grenze_v = math.tan(vfov / 2.0) * bildrand
    versatz = abs(float(shift_mm)) / float(brennweite_mm)
    return grenze_v - versatz <= grenze_v * DEGENERIERT_ANTEIL


def schiebe_bis_im_bild(auge, blick_auf, bbox, *,
                        shift_mm: float = 0.0,
                        brennweite_mm: float = BRENNWEITE_MM,
                        seitenverhaeltnis: float = 16 / 9,
                        bildrand: float = BILDRAND,
                        max_durchlaeufe: int = MAX_DURCHLAEUFE) -> dict:
    """Schiebt die Kamera zurück, bis alle acht Ecken im Bild liegen.

    Der Rückschub folgt **nur der horizontalen Blickrichtung**; die Augenhöhe bleibt
    konstant. Das ist der Grund, warum das Verfahren Augenhöhen-Perspektiven liefert und
    keine Drohnenbilder — eine Kamera, die auch nach oben ausweichen darf, landet über
    kurz oder lang im Vogelflug, weil das immer die bequemere Lösung ist.

    Der Schritt ist der **gerechnete** Rückschub aus ``ecken_im_bild``, nicht ein
    getasteter. Weil er die Blickachse betrifft, die Kamera aber waagrecht ausweichen
    soll, wird er durch den Kosinus der Neigung geteilt: Ein um 20° geneigter Blick
    gewinnt bei einem Meter waagrechtem Rückschub nur 94 cm Tiefe.

    Es bleibt eine Schleife, obwohl die Rechnung exakt ist — denn der waagrechte Schub
    ändert die Blickrichtung leicht, und mit ihr die Zerlegung in „seitlich" und „tief".
    In der Praxis sind es ein bis zwei Durchläufe statt der zwanzig, die der Bestand
    veranschlagt.

    **Der Bestand tastet stattdessen**: ``(überstehen − 1) · abstand · 0.6 + 3``. Das ist
    an beiden Enden schlecht. Der Faktor 0.6 dämpft auf 60 % des Nötigen, also braucht es
    mehr Durchläufe. Und bei einer Kamera dicht an der Fassade wird das Überstehen
    zweistellig — derselbe Ausdruck erzeugt dann einen Sprung über Kilometer, und die
    Kamera steht am Ende so weit weg, dass das Gebäude ein Fleck ist. Der Eckentest sagt
    dazu „passt", denn zu klein ist er nie aufgefallen.

    Nach ``max_durchlaeufe`` wird die letzte Position geliefert und ``vollstaendig=False``
    gesetzt. **Verweigern wäre schlechter als eine gekennzeichnet unvollkommene Antwort** —
    aber stillschweigend als gelöst gelten darf sie nicht.
    """
    aktuell = (float(auge[0]), float(auge[1]), float(auge[2]))
    ziel = (float(blick_auf[0]), float(blick_auf[1]), float(blick_auf[2]))
    augenhoehe = aktuell[2]

    for durchlauf in range(max_durchlaeufe):
        pruefung = ecken_im_bild(aktuell, ziel, bbox, shift_mm=shift_mm,
                                 brennweite_mm=brennweite_mm,
                                 seitenverhaeltnis=seitenverhaeltnis, bildrand=bildrand)
        if pruefung["passt"]:
            return {"auge": aktuell, "vollstaendig": True, "durchlaeufe": durchlauf,
                    "max_ueberstehen": pruefung["max_ueberstehen"],
                    "begruendung": pruefung["begruendung"]}

        richtung = _normiert((ziel[0] - aktuell[0], ziel[1] - aktuell[1], 0.0))
        if richtung is None:
            return {"auge": aktuell, "vollstaendig": False, "durchlaeufe": durchlauf,
                    "max_ueberstehen": pruefung["max_ueberstehen"],
                    "begruendung": "Kamera steht senkrecht über dem Blickziel — ein "
                                   "horizontaler Rückschub hat keine Richtung."}

        # Der Rückschub gilt entlang der Blickachse; ausgewichen wird waagrecht.
        # Bei geneigtem Blick bringt ein waagrechter Meter weniger als einen Meter Tiefe.
        # Kein Rückschub bekannt (Hüllbox unlesbar, Kamerabasis entartet, Shift jenseits
        # des halben Bildwinkels): Weiterschieben wäre Raten. Die Position geht
        # gekennzeichnet zurück, mit dem Grund des Eckentests — nie ein TypeError.
        if pruefung["noetiger_rueckschub_m"] is None:
            return {"auge": aktuell, "vollstaendig": False, "durchlaeufe": durchlauf,
                    "max_ueberstehen": pruefung["max_ueberstehen"],
                    "begruendung": pruefung["begruendung"]}

        voll = _normiert(_minus(ziel, aktuell))
        neigung = abs(voll[2]) if voll else 0.0
        waagrecht = math.sqrt(max(1.0 - neigung * neigung, 1e-6))
        schub = max(pruefung["noetiger_rueckschub_m"] / waagrecht, 0.5)
        aktuell = (aktuell[0] - richtung[0] * schub,
                   aktuell[1] - richtung[1] * schub,
                   augenhoehe)

    letzte = ecken_im_bild(aktuell, ziel, bbox, shift_mm=shift_mm,
                           brennweite_mm=brennweite_mm,
                           seitenverhaeltnis=seitenverhaeltnis, bildrand=bildrand)
    return {
        "auge": aktuell,
        "vollstaendig": letzte["passt"],
        "durchlaeufe": max_durchlaeufe,
        "max_ueberstehen": letzte["max_ueberstehen"],
        "begruendung": (f"Nach {max_durchlaeufe} Durchläufen: {letzte['begruendung']} "
                        "Die Position wird geliefert, ist aber nicht bestätigt."),
    }


# --------------------------------------------------------------------------------------
# Heranziehen vor einer Verdeckung — Schrittlogik ohne Blender
# --------------------------------------------------------------------------------------

def ziehe_bis_frei(auge, blick_auf, bbox, _sicht_frei, *,
                   schritt: float = ZIEH_SCHRITT,
                   min_abstand: float = MIN_ZIEH_ABSTAND_M,
                   puffer: float = HUELLBOX_PUFFER_M,
                   max_schritte: int = MAX_ZIEH_SCHRITTE) -> dict:
    """Zieht die Kamera heran, solange etwas die Sicht verstellt.

    Steht ein Nachbargebäude im Weg, hilft kein Rückschub — die Antwort ist, **näher**
    heranzugehen, bis der Blick am Hindernis vorbei geht. Das ist die Gegenrichtung zu
    ``schiebe_bis_im_bild``, und die beiden ziehen damit gegeneinander: Der Eckentest
    schiebt weg, der Verdeckungstest holt heran. Im Bestand laufen sie nacheinander, nicht
    in einer gemeinsamen Schleife; ob das schwingt, ist dort nie geprüft worden. Hier ist
    die Reihenfolge dieselbe, aber der Ausgang wird protokolliert — wer eine Kamera findet,
    die zwischen zwei Läufen springt, sieht es an ``schritte`` und ``abbruch``.

    **Seit A0306 hat die Schrittlogik ihren Aufrufer:** :func:`freie_sicht_mit_rahmung`
    reicht ihr nicht die blosse Sichtprüfung herein, sondern die eine Frage «hält hier die
    Rahmung UND ist die Sicht frei». Damit zieht nichts mehr gegeneinander.

    Ob die Sicht frei ist, weiss nur die Szene. Darum wird ``_sicht_frei(auge, blick_auf)``
    **hereingereicht**: im Runner ein Strahlenschuss gegen den Depsgraph, im Test eine
    Funktion mit drei Zeilen. Die Schrittlogik selbst — 12 % der Reststrecke, Untergrenze,
    Stopp am erweiterten Hüllbox-Rand, konstante Augenhöhe — ist reine Rechnung und
    gehört diesseits der Grenze. **Der Bestand macht diesen Schnitt nicht**; dort steht
    ``bpy`` im Modulkopf und die halbe Datei ist dadurch unprüfbar.

    Returns:
        dict mit ``auge``, ``frei`` (bool), ``schritte`` und ``abbruch`` — eines von
        ``sicht_frei``, ``untergrenze``, ``huellbox``, ``schritte_erschoepft``,
        ``entartet``.
    """
    aktuell = (float(auge[0]), float(auge[1]), float(auge[2]))
    ziel = (float(blick_auf[0]), float(blick_auf[1]), float(blick_auf[2]))
    augenhoehe = aktuell[2]
    gelesen = _lies_bbox(bbox)

    def _in_huellbox(p):
        if gelesen is None:
            return False
        unten, oben = gelesen
        return all(min(unten[i], oben[i]) - puffer <= p[i] <= max(unten[i], oben[i]) + puffer
                   for i in range(2))

    for n in range(max_schritte):
        if _sicht_frei(aktuell, ziel):
            return {"auge": aktuell, "frei": True, "schritte": n, "abbruch": "sicht_frei"}

        richtung = _normiert((ziel[0] - aktuell[0], ziel[1] - aktuell[1], 0.0))
        if richtung is None:
            return {"auge": aktuell, "frei": False, "schritte": n, "abbruch": "entartet"}
        abstand = _laenge((ziel[0] - aktuell[0], ziel[1] - aktuell[1], 0.0))

        naechster = (aktuell[0] + richtung[0] * abstand * schritt,
                     aktuell[1] + richtung[1] * abstand * schritt,
                     augenhoehe)
        rest = _laenge((ziel[0] - naechster[0], ziel[1] - naechster[1], 0.0))
        if rest < min_abstand:
            return {"auge": aktuell, "frei": False, "schritte": n, "abbruch": "untergrenze"}
        if _in_huellbox(naechster):
            return {"auge": aktuell, "frei": False, "schritte": n, "abbruch": "huellbox"}
        aktuell = naechster

    frei = bool(_sicht_frei(aktuell, ziel))
    return {"auge": aktuell, "frei": frei, "schritte": max_schritte,
            "abbruch": "sicht_frei" if frei else "schritte_erschoepft"}


# --------------------------------------------------------------------------------------
# Freie Sicht UND Rahmung in einem Ablauf (A0306)
# --------------------------------------------------------------------------------------
#
# `ziehe_bis_frei` holt heran, `schiebe_bis_im_bild` schiebt weg. Nacheinander geschaltet
# ziehen die zwei gegeneinander, und das ist gemessen (A0306, 384 Fälle, siehe
# `tests/test_freie_sicht.py`): Rückt die Kamera mit unveränderter Brennweite heran, steht
# das Haus nach wenigen Schritten über den Bildrand; der Eckentest schiebt sie wieder
# zurück, und in 50 von 82 verdeckten Fällen steht sie erneut hinter dem Nachbarbau.
#
# Der Ausweg ist der eines Fotografen: **näher heran und ein weiteres Objektiv**. Rückt die
# Kamera heran, wird die Brennweite so weit verkürzt, dass das Haus denselben Teil des
# Bildes füllt wie vorher. Damit gibt es an jedem Standpunkt EINE Frage statt zweier
# Regeln: «Hält hier die Rahmung, und ist die Sicht frei?» Die Schrittlogik bleibt die von
# `ziehe_bis_frei`; sie bekommt diese eine Frage hereingereicht.

#: Kürzeste Brennweite in Millimetern, auf die beim Heranziehen verkürzt wird.
#:
#: 24 mm ist das weiteste Objektiv, das der Knoten «Kamera» anbietet
#: (``kosmo_szene.KAMERAS_AUTO_BRENNWEITEN``, eine Probe hält die zwei Zahlen gleich).
#: Weiter wäre rechnerisch möglich, aber darunter verzieht ein Haus sichtbar, und kein
#: Architekt hat das bestellt. Die Zahl ist gesetzt, nicht gemessen.
ZIEH_BRENNWEITE_MIN_MM = 24.0

#: Ab welcher Verkürzung der Brennweite die Kamera eine Warnung trägt, als Anteil der
#: bestellten: mehr als 15 % darunter (bei 35 mm also unter 29,75 mm). Gesetzt mit dem
#: Auftrag (Runde 2, M5). Eine feste Untergrenze des Anteils wird NICHT gesetzt: Das ist
#: eine Gestaltungsfrage und liegt beim Owner.
BRENNWEITE_WARNANTEIL = 0.15

#: Schrittweite der Feinsuche in Metern, wenn die groben Schritte keinen Standpunkt finden.
#:
#: Die groben Schritte (:data:`ZIEH_SCHRITT`, 12 % der Reststrecke) überspringen bei 30 m
#: Abstand mehr als drei Meter; ein freier Streifen zwischen zwei Nachbarbauten kann
#: schmaler sein. Die Feinsuche geht darum denselben Weg in Schritten von fünf Zentimetern
#: ab.
#:
#: **Dieselbe Zahl ist der Spielraum, den ein Standpunkt haben muss.** Angenommen wird ein
#: Standpunkt nur, wenn auch fünf Zentimeter weiter vorn noch alles stimmt, und die Kamera
#: steht dann in der Mitte dazwischen. Ein Standpunkt, der nur auf einer Messerschneide
#: frei ist, gilt nicht als gefunden: So genau stellt niemand ein Stativ, und am Gerät
#: entscheidet dort die Rundung. Daraus folgt, was die Suche zusagt: Ein freies,
#: regelgerechtes Wegstück von mindestens zehn Zentimetern findet sie immer; eines unter
#: fünf Zentimetern nie.
ZIEH_FEINSCHRITT_M = 0.05

#: Wie dicht die Sicht auf einer Fassade geprüft wird: Abstand der Prüfpunkte in Metern,
#: waagrecht und senkrecht, dazu Mindest- und Höchstzahl je Richtung.
#:
#: **Bis zur ersten Gegenlese-Runde standen hier fünf mal drei Punkte, ohne die Ränder.**
#: Das war blind (G-A0306, M2): Ein Nachbarbau, der nur einen Streifen an der Hauskante
#: verdeckt, oder ein Mast zwischen zwei Punkten galt als «frei». An erfundenen Szenen
#: waren es bis 9,8 % der Fassade.
#:
#: Jetzt liegt alle 25 cm eine Spalte und alle 50 cm eine Zeile, **bis an die Kanten und
#: an den Fuss** (einen Millimeter eingerückt). Der Abstand ist in Metern gesetzt und nicht
#: als Anzahl, weil ein Hindernis eine Breite in Metern hat: Was schmaler ist als 25 cm und
#: nicht an einer Kante liegt, kann zwischen zwei Spalten durchfallen. Das ist die Grenze
#: dieses Verfahrens, und sie steht hier, damit sie niemand für null hält. Die Zahlen sind
#: gesetzt, nicht gemessen.
SICHTRASTER_SPALTE_M = 0.25
SICHTRASTER_ZEILE_M = 0.50
SICHTRASTER_MINDESTENS = (21, 11)
SICHTRASTER_HOECHSTENS = (161, 81)

#: **Mastzeilen.** Ein Mast, ein Laternenpfahl, ein Stamm ist schmaler als 25 cm und fiele
#: zwischen zwei Spalten durch, obwohl er über die ganze Höhe im Bild steht. Auf drei
#: Höhen (ein Viertel, die Hälfte, drei Viertel der Fassade) liegt darum zusätzlich alle
#: 5 cm ein Punkt. Was schmal UND hoch ist, kreuzt mindestens eine dieser Zeilen; was
#: schmal und niedrig ist, verdeckt weniger als ein Prozent. Unbemerkt bleibt damit nur,
#: was schmaler ist als 5 cm.
SICHTRASTER_MASTZEILEN = (0.25, 0.5, 0.75)
SICHTRASTER_MAST_M = 0.05
SICHTRASTER_MAST_HOECHSTENS = 2001

#: Bis zu welchem verdeckten Anteil die Kamera NICHT herangezogen wird.
#:
#: Ein Prozent, die Zahl des Auftrags (Runde 2): «Frei heisst höchstens 1 % verdeckt.» Die
#: Lösung nennt eine solche Kamera trotzdem nicht «frei», sondern «teilverdeckt, 0,x %»,
#: und lässt sie stehen. Der Grund für die Vorsicht steht bei :func:`sichtbefund`: Zwei
#: Raster zählen dieselbe Fläche nie gleich.
SICHT_GERINGFUEGIG = 0.01

#: Wie weit die äussersten Prüfpunkte von Kante und Fuss eingerückt sind, in Metern. Nicht
#: null, weil ein Punkt genau auf der Hauskante rechnerisch auch auf der Wand eines
#: angebauten Nachbarn liegt.
SICHTRAND_M = 0.001

#: Jede wievielte Spalte und Zeile ZUERST geprüft wird. Die Reihenfolge ändert kein Urteil,
#: nur die Dauer: Ein verdeckter Standpunkt fällt meist schon am groben Teilraster auf.
SICHTRASTER_GROB = (8, 4)


def _rasterzahl(laenge_m: float, schritt_m: float, mindestens: int, hoechstens: int) -> int:
    return max(mindestens, min(hoechstens, int(math.ceil(laenge_m / schritt_m)) + 1))


def sichtpunkte(bbox, auge) -> list[tuple[float, float, float]]:
    """Die Punkte am Haus, zu denen die Sicht frei sein muss.

    Ein dichtes Raster auf jeder Fläche der Hüllbox, die dem Auge zugewandt ist: eine
    Fassade bei der Frontalen, zwei über Eck, dazu das Dach, wenn das Auge darüber steht.
    Dichte und Ränder: siehe :data:`SICHTRASTER_SPALTE_M`.

    Die Punkte liegen **auf** der Hüllbox, nicht im Haus. Das ist für den Strahlenschuss am
    Gerät gewählt: Was ein Strahl **vor** einem solchen Punkt trifft, liegt ausserhalb der
    Hüllbox des Hauses und ist damit nicht das Haus selbst.

    Die Reihenfolge ist grob vor fein (Ränder und jedes achte, vierte Raster zuerst): Wer
    beim ersten verdeckten Punkt aufhört, hört so früh auf.

    Leere Liste, wenn keine Fläche zugewandt ist (das Auge steht im Grundriss, unter dem
    Dach) oder die Hüllbox unlesbar ist.
    """
    return list(_sichtpunkte(bbox, auge)[0])


def _sichtpunkte(bbox, auge) -> tuple:
    """Wie :func:`sichtpunkte`, aber gemerkt: ``(punkte, ist_mastzeile)``, zwei gleich
    lange, unveränderliche Tupel. Der zweite sagt je Punkt, ob er zu einer Mastzeile
    gehört: Die zählen beim Entdecken mit, aber nicht beim Flächenanteil.

    Die Punkte hängen vom Auge nur darüber ab, WELCHE Flächen ihm zugewandt sind. Auf dem
    Weg einer Kamera zum Haus sind das immer dieselben; die Suche fragt hunderte Male und
    bekommt dieselbe Liste, statt sie jedes Mal neu zu bauen.
    """
    gelesen = _lies_bbox(bbox)
    if gelesen is None:
        return (), ()
    unten, oben = gelesen
    lo = tuple(min(unten[i], oben[i]) for i in range(3))
    hi = tuple(max(unten[i], oben[i]) for i in range(3))
    ax, ay, az = float(auge[0]), float(auge[1]), float(auge[2])
    return _sichtpunkte_der_flaechen(lo, hi, (ax < lo[0], ax > hi[0], ay < lo[1],
                                              ay > hi[1], az > hi[2]))


@functools.lru_cache(maxsize=64)
def _sichtpunkte_der_flaechen(lo: tuple, hi: tuple, zugewandt: tuple) -> tuple:
    west, ost, sued, nord, dach = zugewandt

    def _lagen(von, bis, schritt, nr):
        n = _rasterzahl(bis - von, schritt, SICHTRASTER_MINDESTENS[nr],
                        SICHTRASTER_HOECHSTENS[nr])
        rand = min(SICHTRAND_M, (bis - von) / 4.0)
        a, b = von + rand, bis - rand
        return [a + (b - a) * i / (n - 1) for i in range(n)]

    grob, fein, mast = [], [], []

    def _flaeche(us, vs, punkt):
        for i, u in enumerate(us):
            for k, v in enumerate(vs):
                vorn = (i in (0, len(us) - 1) or k in (0, len(vs) - 1)
                        or (i % SICHTRASTER_GROB[0] == 0 and k % SICHTRASTER_GROB[1] == 0))
                (grob if vorn else fein).append(punkt(u, v))

    def _mastzeilen(von, bis, punkt):
        n = max(SICHTRASTER_MINDESTENS[0],
                min(SICHTRASTER_MAST_HOECHSTENS,
                    int(math.ceil((bis - von) / SICHTRASTER_MAST_M)) + 1))
        rand = min(SICHTRAND_M, (bis - von) / 4.0)
        for anteil in SICHTRASTER_MASTZEILEN:
            z = lo[2] + (hi[2] - lo[2]) * anteil
            mast.extend(punkt(von + rand + (bis - von - 2.0 * rand) * i / (n - 1), z)
                        for i in range(n))

    hoehen = _lagen(lo[2], hi[2], SICHTRASTER_ZEILE_M, 1)
    for x_fest in ([lo[0]] if west else []) + ([hi[0]] if ost else []):
        _flaeche(_lagen(lo[1], hi[1], SICHTRASTER_SPALTE_M, 0), hoehen,
                 lambda u, v, x=x_fest: (x, u, v))
        _mastzeilen(lo[1], hi[1], lambda u, v, x=x_fest: (x, u, v))
    for y_fest in ([lo[1]] if sued else []) + ([hi[1]] if nord else []):
        _flaeche(_lagen(lo[0], hi[0], SICHTRASTER_SPALTE_M, 0), hoehen,
                 lambda u, v, y=y_fest: (u, y, v))
        _mastzeilen(lo[0], hi[0], lambda u, v, y=y_fest: (u, y, v))
    if dach:
        _flaeche(_lagen(lo[0], hi[0], SICHTRASTER_ZEILE_M, 0),
                 _lagen(lo[1], hi[1], SICHTRASTER_ZEILE_M, 0),
                 lambda u, v: (u, v, hi[2]))
    # Reihenfolge: grobes Raster, dann die Mastzeilen, dann der Rest. Doppelte fallen weg
    # (eine Mastzeile kann eine Rasterzeile treffen); der Rasterpunkt bleibt.
    raster = dict.fromkeys(grob + fein)
    nur_mast = [p for p in dict.fromkeys(mast) if p not in raster]
    punkte = grob + nur_mast + fein
    return tuple(punkte), tuple([False] * len(grob) + [True] * len(nur_mast)
                                + [False] * len(fein))


def _antwort_frei(antwort):
    """Die Antwort einer Sichtprüfung auf ``True`` / ``False`` / ``None`` (nicht gemessen).

    Die Prüfung darf einen Wahrheitswert liefern oder die Antwort des Runners (ein
    Verzeichnis mit ``frei``). ``None`` bleibt ``None``: nicht gemessen ist nicht «frei».
    """
    if isinstance(antwort, dict):
        frei = antwort.get("frei")
        return None if frei is None else bool(frei)
    return None if antwort is None else bool(antwort)


def sichtbefund(auge, bbox, sicht_frei) -> dict:
    """Ist das Haus von diesem Standpunkt frei zu sehen? Alle :func:`sichtpunkte` geprüft.

    Returns:
        ``{frei, punkte, verdeckt, nicht_gemessen, anteil, objekt}``. ``frei`` ist ``True``
        nur, wenn **jeder** Punkt gemessen und **kein einziger** verdeckt ist. ``False``,
        sobald ein Punkt verdeckt ist. ``None`` (nicht entscheidbar), wenn nichts zu
        prüfen war oder kein Punkt verdeckt ist, aber mindestens einer nicht gemessen
        werden konnte: Aus «teils frei, teils unbekannt» wird nicht «frei» geraten.

        ``anteil`` ist der verdeckte Anteil der gemessenen Rasterpunkte (0 bis 1), ``None``
        ohne Messung. Die Rasterpunkte liegen in festem Abstand, ihr Anteil ist darum
        nahezu der Anteil der Fassadenfläche. Die Mastzeilen zählen dabei nicht mit, sonst
        wögen drei Höhen mehr als der Rest; nur wenn allein eine Mastzeile etwas findet
        (ein schmaler Mast zwischen zwei Spalten), steht dort ihr Anteil. ``objekt`` nennt
        den ersten Verdecker, soweit die Prüfung ihn nennt.

    **«Frei» heisst hier: kein Punkt verdeckt, nicht «wenig verdeckt».** Der Auftrag lässt
    bis 1 % zu; die Lösung nimmt sich diesen Spielraum nicht, weil zwei Raster dieselbe
    Fläche nie gleich zählen und ein «0,8 %, also frei» am Mass eines anderen 1,2 % wäre.
    """
    punkte, ist_mast = _sichtpunkte(bbox, auge)
    verdeckt = ungemessen = 0
    zahl = {False: [0, 0], True: [0, 0]}            # je Sorte: gemessen, verdeckt
    objekt = None
    for punkt, mast in zip(punkte, ist_mast):
        antwort = sicht_frei(auge, punkt)
        frei = _antwort_frei(antwort)
        if frei is None:
            ungemessen += 1
            continue
        zahl[mast][0] += 1
        if not frei:
            verdeckt += 1
            zahl[mast][1] += 1
            if objekt is None and isinstance(antwort, dict):
                objekt = antwort.get("objekt")
    if verdeckt:
        urteil = False
    elif not punkte or ungemessen:
        urteil = None
    else:
        urteil = True
    anteil = None
    if zahl[False][0] or zahl[True][0]:
        anteil = (zahl[False][1] / zahl[False][0]) if zahl[False][0] else 0.0
        if anteil == 0.0 and zahl[True][1]:
            anteil = zahl[True][1] / zahl[True][0]
    return {"frei": urteil, "punkte": len(punkte), "verdeckt": verdeckt,
            "nicht_gemessen": ungemessen, "anteil": anteil, "objekt": objekt}


def _hat_freie_sicht(auge, bbox, sicht_frei, merk: dict | None = None) -> bool:
    """Wie :func:`sichtbefund`, bricht aber beim ersten verdeckten Punkt ab (Suchschleife).

    ``merk`` trägt von Standpunkt zu Standpunkt, WELCHER Punkt zuletzt verdeckt war: Der
    wird beim nächsten zuerst gefragt. Ein Streifen an der Hauskante bleibt über viele
    Schritte verdeckt, und so kostet jeder dieser Schritte einen Strahl statt tausend.
    """
    punkte = _sichtpunkte(bbox, auge)[0]
    zuerst = merk.get("punkt") if merk else None
    if zuerst is not None and zuerst < len(punkte):
        if _antwort_frei(sicht_frei(auge, punkte[zuerst])) is not True:
            return False
    for nr, punkt in enumerate(punkte):
        # Nicht gemessen zählt hier wie verdeckt: Auf einen Standpunkt, dessen Sicht
        # niemand bestätigen kann, wird die Kamera nicht gestellt.
        if _antwort_frei(sicht_frei(auge, punkt)) is not True:
            if merk is not None:
                merk["punkt"] = nr
            return False
    return bool(punkte)


def _zuletzt_verdeckter_punkt_frei(auge, bbox, sicht_frei, merk: dict) -> bool:
    """Ist der Punkt, der am vorigen Standpunkt verdeckt war, von hier aus frei? ``True``
    auch, wenn es noch keinen solchen Punkt gibt. Ein Strahl, keine Entscheidung: Wer hier
    ``True`` bekommt, muss die Sicht noch ganz prüfen."""
    nr = merk.get("punkt")
    if nr is None:
        return True
    punkte = _sichtpunkte(bbox, auge)[0]
    return nr >= len(punkte) or _antwort_frei(sicht_frei(auge, punkte[nr])) is True


def prozent(anteil: float) -> str:
    """Ein Anteil als Text mit einer Nachkommastelle und Dezimalkomma: ``0.098 → '9,8 %'``."""
    return f"{anteil * 100.0:.1f}".replace(".", ",") + " %"


def _verdeckt_wort(anteil) -> str:
    """«verdeckt» nur, wenn praktisch alles verdeckt ist; sonst «teilverdeckt», mit Zahl."""
    if anteil is None:
        return "verdeckt"
    return (f"verdeckt, {prozent(anteil)}" if anteil >= 0.995
            else f"teilverdeckt, {prozent(anteil)}")


def rahmung_am_standpunkt(auge, ziel, bbox, *, azimut_grad: float,
                          brennweite_mm: float = BRENNWEITE_MM,
                          seitenverhaeltnis: float = 16 / 9,
                          bildrand: float = BILDRAND,
                          modus: str = MODUS_SHIFT) -> dict:
    """Hält das Haus an diesem Standpunkt mit dieser Brennweite die Rahmungsregel?

    Die Rahmungsregel hat zwei Hälften, und beide stehen schon im Modul: Der **Eckentest**
    (:func:`ecken_im_bild`, alle acht Ecken im Bild) und der **Riegel**
    :data:`BILDBREITE_ABBRUCH` (das Haus füllt mindestens 65 % des Bildes, gemessen wie
    in :func:`kamerasatz`). Diese Funktion rechnet beide für eine gegebene Stellung.

    ``ziel`` ist das angehobene Blickziel (wie in :func:`kamerasatz`); im Shift-Modus
    schaut die Kamera waagrecht und der Höhenunterschied wandert in den Shift.

    Returns:
        ``{haelt, ecken_passt, fuellgrad, fuellgrad_breite, fuellgrad_hoehe, blick_auf,
        shift_mm, abstand_m}``.
    """
    gelesen = _lies_bbox(bbox)
    if gelesen is None:
        raise ValueError(f"bbox unbrauchbar: {bbox!r}")
    unten, oben = gelesen
    masse = tuple(abs(oben[i] - unten[i]) for i in range(3))
    fuss = min(unten[2], oben[2])
    if modus == MODUS_SHIFT:
        schief = shift_aus_ziel(auge, ziel, brennweite_mm=brennweite_mm)
        blick, shift_mm = schief["waagrechtes_ziel"], schief["shift_mm"]
    else:
        blick, shift_mm = (float(ziel[0]), float(ziel[1]), float(ziel[2])), 0.0
    ecken = ecken_im_bild(auge, blick, bbox, brennweite_mm=brennweite_mm,
                          seitenverhaeltnis=seitenverhaeltnis, bildrand=bildrand,
                          shift_mm=shift_mm)
    hfov, vfov = bildwinkel(brennweite_mm, seitenverhaeltnis=seitenverhaeltnis)
    abstand = _laenge((blick[0] - auge[0], blick[1] - auge[1], 0.0))
    hoehe_ueber_grund = float(ziel[2]) - fuss
    halbe_hoehe = max(max(0.0, masse[2] - hoehe_ueber_grund), max(0.0, hoehe_ueber_grund))
    f_breite, f_hoehe = _fuellgrade(masse, azimut_grad, abstand,
                                    tiefe_m=sichtbare_tiefe(masse, azimut_grad),
                                    halbe_hoehe_m=halbe_hoehe, hfov=hfov, vfov=vfov)
    fuellgrad = max(f_breite, f_hoehe)
    return {"haelt": bool(ecken["passt"]) and fuellgrad >= BILDBREITE_ABBRUCH,
            "ecken_passt": bool(ecken["passt"]), "fuellgrad": fuellgrad,
            "fuellgrad_breite": f_breite, "fuellgrad_hoehe": f_hoehe,
            "blick_auf": blick, "shift_mm": shift_mm, "abstand_m": abstand}


def freie_sicht_mit_rahmung(auge, ziel, bbox, sicht_frei, *, azimut_grad: float,
                            brennweite_mm: float = BRENNWEITE_MM,
                            seitenverhaeltnis: float = 16 / 9,
                            bildrand: float = BILDRAND,
                            modus: str = MODUS_SHIFT,
                            min_brennweite_mm: float = ZIEH_BRENNWEITE_MIN_MM,
                            feinschritt_m: float = ZIEH_FEINSCHRITT_M) -> dict:
    """Rückt die Kamera heran, bis kein Nachbarbau das Haus verdeckt, und hält die Rahmung.

    **Ein Ablauf, kein Gegeneinander.** An jedem Standpunkt auf dem Weg zum Haus wird
    zuerst die Brennweite gesucht, mit der das Haus so gross im Bild steht wie vorher
    (höchstens so lang wie bestellt, mindestens :data:`ZIEH_BRENNWEITE_MIN_MM`); geht der
    Eckentest damit nicht auf, die längste, mit der er aufgeht. Hält die Rahmungsregel
    (:func:`rahmung_am_standpunkt`), wird die Sicht geprüft (:func:`sichtpunkte`). Der
    erste Standpunkt, an dem beides stimmt, ist die Antwort.

    **Die Schritte** sind die von :func:`ziehe_bis_frei` (12 % der Reststrecke, Untergrenze
    zum Blickziel, Puffer um die Hüllbox, gleiche Augenhöhe, gleiche Blickrichtung). Finden
    sie nichts, geht die Feinsuche denselben Weg in Schritten von ``feinschritt_m`` ab.
    Angenommen wird ein Standpunkt nur mit Spielraum (siehe :data:`ZIEH_FEINSCHRITT_M`).

    **Was bleibt, wie es ist:** Ist die Sicht am Ausgangspunkt frei, kommt genau dieser
    zurück (``bewegt: False``), ohne dass etwas neu gerechnet wird. Gibt es auf dem ganzen
    Weg keinen Standpunkt, bleibt die Kamera ebenfalls stehen, und ``frei`` ist ``False``
    mit ``abbruch: "kein_freier_standpunkt"``: gemeldet, nicht still verdeckt geliefert.

    Args:
        auge: Der Standpunkt, wie :func:`kamerasatz` ihn gerechnet hat.
        ziel: Das angehobene Blickziel (nicht das waagrechte des Shift-Modus).
        sicht_frei: ``(auge, punkt) → bool`` oder die Antwort des Runners (Verzeichnis mit
            ``frei``). Im Betrieb der Strahlenschuss, in den Proben
            ``sichtstrahl.pruefer``.
        azimut_grad: Die Richtung der Kamera, für das Mass des Füllgrads.

    Returns:
        ``{urteil, verdeckt_anteil, frei, bewegt, abbruch, auge, blick_auf, shift_mm,
        brennweite_mm, abstand_m, fuellgrad, schritte, feinsuche, vorher, vermerk}``.
        ``urteil`` ist ``frei``, ``teilverdeckt``, ``verdeckt`` oder ``nicht_pruefbar``;
        ``verdeckt_anteil`` der verdeckte Anteil der Sichtpunkte an der gelieferten
        Kamera. ``abbruch`` ist eines von ``sicht_frei`` (am Ausgangspunkt frei),
        ``herangezogen``, ``kein_freier_standpunkt``, ``geringfuegig`` (bis 1 % verdeckt,
        nicht bewegt), ``nicht_pruefbar``. Der Vermerk
        einer nicht frei gestellten Kamera beginnt mit «teilverdeckt, x %» (oder
        «verdeckt, 100 %»).
    """
    start = (float(auge[0]), float(auge[1]), float(auge[2]))
    z = (float(ziel[0]), float(ziel[1]), float(ziel[2]))
    f0 = float(brennweite_mm)
    kw = {"azimut_grad": azimut_grad, "seitenverhaeltnis": seitenverhaeltnis,
          "bildrand": bildrand, "modus": modus}
    basis = rahmung_am_standpunkt(start, z, bbox, brennweite_mm=f0, **kw)
    d0 = basis["abstand_m"]
    befund = sichtbefund(start, bbox, sicht_frei)
    vorher = {"abstand_m": d0, "brennweite_mm": f0, "fuellgrad": basis["fuellgrad"],
              "sichtpunkte": befund["punkte"], "verdeckte_punkte": befund["verdeckt"],
              "verdeckt_anteil": befund["anteil"], "verdeckt_durch": befund["objekt"]}

    def _antwort(frei, bewegt, abbruch, vermerk, *, stand=None, schritte=0, fein=False):
        s = stand or {"auge": start, "blick_auf": basis["blick_auf"],
                      "shift_mm": basis["shift_mm"], "brennweite_mm": f0,
                      "abstand_m": d0, "fuellgrad": basis["fuellgrad"]}
        urteil = ("nicht_pruefbar" if frei is None else "frei" if frei else
                  "verdeckt" if (befund["anteil"] or 0.0) >= 0.995 else "teilverdeckt")
        return {"urteil": urteil, "verdeckt_anteil": (0.0 if frei else befund["anteil"]),
                "frei": frei, "bewegt": bewegt, "abbruch": abbruch, "auge": s["auge"],
                "blick_auf": s["blick_auf"], "shift_mm": s["shift_mm"],
                "brennweite_mm": s["brennweite_mm"], "abstand_m": s["abstand_m"],
                "fuellgrad": s["fuellgrad"], "schritte": schritte, "feinsuche": fein,
                "vorher": vorher, "vermerk": vermerk}

    if befund["frei"] is None:
        return _antwort(None, False, "nicht_pruefbar",
                        "Sicht NICHT GEPRÜFT: Von diesem Standpunkt aus ist keine Fassade "
                        "der Hüllbox zugewandt, oder nicht jeder Sichtpunkt liess sich "
                        "messen. Nicht entscheidbar; die Kamera bleibt, wo sie war.")
    if befund["frei"]:
        return _antwort(True, False, "sicht_frei", "")

    wer = f" ({befund['objekt']})" if befund["objekt"] else ""
    wort = _verdeckt_wort(befund["anteil"])
    if befund["anteil"] is not None and befund["anteil"] <= SICHT_GERINGFUEGIG:
        # GERINGFÜGIG: bis 1 % verdeckt gilt nach dem Auftrag noch als freie Sicht, und
        # Fälle ohne Verdeckung sollen dieselbe Kamera behalten. Die Kamera bleibt darum
        # stehen. «Frei» heisst sie trotzdem nicht: Die Zahl steht da.
        return _antwort(False, False, "geringfuegig",
                        f"{wort}{wer}: {befund['verdeckt']} von {befund['punkte']} "
                        f"Sichtpunkten des Hauses sind verdeckt. Das liegt unter "
                        f"{prozent(SICHT_GERINGFUEGIG)}; die Kamera bleibt, wo sie "
                        f"gerechnet war.")
    richtung = _normiert((start[0] - z[0], start[1] - z[1], 0.0))
    if richtung is None or d0 <= 0.0:
        return _antwort(False, False, "kein_freier_standpunkt",
                        f"{wort}{wer}: Die Kamera steht senkrecht über dem Blickziel, "
                        f"es gibt keine Richtung zum Heranziehen.")

    # Das Mass, das zu halten ist: so gross wie vorher, aber nie unter dem Riegel. Stand
    # das Haus schon vorher kleiner im Bild als der Riegel verlangt, hält an keinem
    # Standpunkt die Regel, und die Suche unten findet nichts: gemeldet, nicht gesenkt.
    ziel_fuellgrad = basis["fuellgrad"]
    f_min = min(float(min_brennweite_mm), f0)

    def _stand(abstand):
        """Die beste Stellung im Abstand ``abstand`` zum Blickziel, oder ``None``."""
        ort = (z[0] + richtung[0] * abstand, z[1] + richtung[1] * abstand, start[2])
        # Der Füllgrad wächst gleichmässig mit der Brennweite (beide Bildwinkel gehen mit
        # 1/f). Die Brennweite, die das alte Mass hält, ist darum ein Dreisatz.
        bei_f0 = rahmung_am_standpunkt(ort, z, bbox, brennweite_mm=f0, **kw)
        if bei_f0["fuellgrad"] <= 0.0:
            return None
        f = min(f0, max(f_min, f0 * ziel_fuellgrad / bei_f0["fuellgrad"]))
        lage = rahmung_am_standpunkt(ort, z, bbox, brennweite_mm=f, **kw)
        if not lage["ecken_passt"]:
            # Der Eckentest geht mit dieser Brennweite nicht auf. Er geht mit jeder
            # kürzeren eher auf; gesucht ist die längste, mit der er aufgeht.
            unten_f = rahmung_am_standpunkt(ort, z, bbox, brennweite_mm=f_min, **kw)
            if not unten_f["ecken_passt"]:
                return None
            lo, hi = f_min, f
            for _ in range(40):
                mitte_f = (lo + hi) / 2.0
                if rahmung_am_standpunkt(ort, z, bbox, brennweite_mm=mitte_f,
                                         **kw)["ecken_passt"]:
                    lo = mitte_f
                else:
                    hi = mitte_f
            f = lo
            lage = rahmung_am_standpunkt(ort, z, bbox, brennweite_mm=f, **kw)
        if not lage["haelt"]:
            return None
        return {"auge": ort, "blick_auf": lage["blick_auf"], "shift_mm": lage["shift_mm"],
                "brennweite_mm": f, "abstand_m": lage["abstand_m"],
                "fuellgrad": lage["fuellgrad"]}

    gefunden: dict = {}
    schritt = max(float(feinschritt_m), 1e-3)
    gelesen = _lies_bbox(bbox)
    lo_b = [min(gelesen[0][i], gelesen[1][i]) - HUELLBOX_PUFFER_M for i in range(2)]
    hi_b = [max(gelesen[0][i], gelesen[1][i]) + HUELLBOX_PUFFER_M for i in range(2)]
    gemerkt: dict = {}
    merk: dict = {}
    zu_nah: set = set()          # Abstände, an denen die Rahmung nicht mehr hält

    def _zulaessig(abstand):
        """Die Stellung in diesem Abstand, wenn dort Grenzen, Rahmung UND Sicht stimmen."""
        if abstand not in gemerkt:
            ort = (z[0] + richtung[0] * abstand, z[1] + richtung[1] * abstand, start[2])
            stand = None
            if abstand >= MIN_ZIEH_ABSTAND_M and not all(
                    lo_b[i] <= ort[i] <= hi_b[i] for i in range(2)):
                # Zuerst der eine Strahl, der am vorigen Standpunkt verdeckt war: Ist er
                # es noch, braucht es hier weder Rahmungsrechnung noch das ganze Raster.
                if _zuletzt_verdeckter_punkt_frei(ort, bbox, sicht_frei, merk):
                    stand = _stand(abstand)
                    if stand is None:
                        zu_nah.add(abstand)
                    elif not _hat_freie_sicht(stand["auge"], bbox, sicht_frei, merk):
                        stand = None
            gemerkt[abstand] = stand
        return gemerkt[abstand]

    def _frei_und_gerahmt_im(abstand):
        if abstand >= d0 - 1e-9:
            # Der Ausgangspunkt ist oben geprüft und verdeckt.
            return False
        # MIT SPIELRAUM: hier, einen Feinschritt weiter vorn und in der Mitte dazwischen.
        # Die Kamera steht in der Mitte, mit Luft nach beiden Seiten.
        if _zulaessig(abstand) is None or _zulaessig(abstand - schritt) is None:
            return False
        mitte_stand = _zulaessig(abstand - schritt / 2.0)
        if mitte_stand is None:
            return False
        gefunden["stand"] = mitte_stand
        return True

    def _frei_und_gerahmt(ort, _ziel):
        return _frei_und_gerahmt_im(_laenge((ort[0] - z[0], ort[1] - z[1], 0.0)))

    grob = ziehe_bis_frei(start, z, bbox, _frei_und_gerahmt)
    fein = False
    schritte = grob["schritte"]
    if grob["frei"]:
        # SO WENIG HERAN WIE NÖTIG (G-A0306, M5). Der grobe Schritt hat einen freien
        # Standpunkt gefunden, aber er springt 12 % der Reststrecke und landet damit oft
        # weiter vorn als nötig, mit kürzerer Brennweite als nötig. Zwischen dem letzten
        # verdeckten und diesem Schritt wird darum in Feinschritten der Standpunkt
        # gesucht, der am weitesten vom Haus liegt.
        grob_stand = gefunden["stand"]
        vorher_d = grob_stand["abstand_m"] / (1.0 - ZIEH_SCHRITT)
        n = max(1, int(math.ceil((d0 - min(vorher_d, d0)) / schritt)))
        while d0 - n * schritt > grob_stand["abstand_m"]:
            schritte += 1
            if _frei_und_gerahmt_im(d0 - n * schritt):
                break
            n += 1
        else:
            gefunden["stand"] = grob_stand
    else:
        # DIE FEINSUCHE: derselbe Weg, dieselben Grenzen, kleinere Schritte.
        fein = True
        n = 1
        while True:
            abstand = d0 - n * schritt
            ort = (z[0] + richtung[0] * abstand, z[1] + richtung[1] * abstand, start[2])
            if abstand < MIN_ZIEH_ABSTAND_M or all(
                    lo_b[i] <= ort[i] <= hi_b[i] for i in range(2)):
                break
            schritte += 1
            if _frei_und_gerahmt_im(abstand):
                break
            if abstand in zu_nah:
                # Hier hält die Rahmung nicht mehr, auch nicht mit dem weitesten
                # Objektiv, und näher am Haus erst recht nicht (eine Probe hält das an
                # Zufallsstellungen fest). Weiter vorn gibt es nichts zu finden.
                break
            n += 1

    if "stand" in gefunden:
        stand = gefunden["stand"]
        return _antwort(
            True, True, "herangezogen",
            f"HERANGEZOGEN{wer}: Am gerechneten Standpunkt waren "
            f"{prozent(befund['anteil'])} der Sichtpunkte des Hauses verdeckt "
            f"({befund['verdeckt']} von {befund['punkte']}). Die Kamera steht jetzt "
            f"{stand['abstand_m']:.1f} m statt {d0:.1f} m vor dem Blickziel, mit "
            f"{stand['brennweite_mm']:.1f} mm statt {f0:.0f} mm Brennweite; das Haus füllt "
            f"{stand['fuellgrad']:.0%} des Bildes (vorher {basis['fuellgrad']:.0%}).",
            stand=stand, schritte=schritte, fein=fein)
    return _antwort(
        False, False, "kein_freier_standpunkt",
        f"{wort}{wer}: {befund['verdeckt']} von {befund['punkte']} Sichtpunkten des "
        f"Hauses sind verdeckt, und auf dem Weg zum Haus gibt es keinen Standpunkt, an dem "
        f"die Sicht ganz frei ist UND das Haus die Rahmungsregel hält (alle Ecken im Bild, "
        f"mindestens {BILDBREITE_ABBRUCH:.0%} gefüllt, Brennweite nicht unter "
        f"{f_min:.0f} mm). Die Kamera bleibt, wo sie gerechnet war; dieses Bild zeigt das "
        f"Haus {'verdeckt' if (befund['anteil'] or 0.0) >= 0.995 else 'teilweise verdeckt'}.",
        schritte=schritte, fein=fein)


def _fuellgrade(masse, azimut_grad: float, abstand_m: float, *, tiefe_m: float,
                halbe_hoehe_m: float, hfov: float, vfov: float) -> tuple[float, float]:
    """Wie viel der Bildbreite und der Bildhöhe das Bauwerk füllt: ``(breite, hoehe)``.

    ``abstand_m`` ist der waagrechte Abstand zur Mitte der Hüllbox. Die Rechnung stand bis
    A0306 in :func:`kamerasatz` und ist wortgleich hierher gezogen, mit ihren Gründen:

    HÖHE an der nahen Fassade: oben und unten begrenzt dieselbe zugewandte Kante das
    Bild, die um die halbe Bautiefe näher steht. Das Mass ist hier richtig.
    BREITE nicht. Die seitlichen Silhouettenkanten sind zwei diagonal gegenüberliegende
    Ecken, eine näher und eine ferner als die Mitte (`seitenecken_tiefe_m`) — nicht die
    Vorderkante. An der nahen Fassade gemessen kam **immer genau der angeforderte
    Deckungsgrad heraus, auch wenn das Bauwerk nur halb so gross im Bild stand**: Der
    Abstand wurde bis zum 01.09.2026 mit demselben falschen Versatz gerechnet, mit dem
    hier gemessen wurde. Zwei Fehler, die einander aufhoben — und eine Probe, die gar
    nicht widersprechen konnte. Gemessen wird jetzt die wirklich projizierte Breite.
    """
    nah = max(abstand_m - tiefe_m / 2.0, 1e-6)
    bildhoehe = 2.0 * math.tan(vfov / 2.0) * nah
    f_hoehe = (2.0 * halbe_hoehe_m / bildhoehe) if bildhoehe > 0.0 else 0.0
    _ecken = _grundrissecken(masse, azimut_grad)
    _sil = silhouettenbreite(_ecken, abstand_m)
    f_breite = (_sil / (2.0 * math.tan(hfov / 2.0))) if math.isfinite(_sil) else 0.0
    return f_breite, f_hoehe


# --------------------------------------------------------------------------------------
# Der Kamerasatz
# --------------------------------------------------------------------------------------

#: Unterhalb dieser Kantenlänge in Metern gilt eine Achse der Hüllbox als **leer**.
#:
#: Zehn Zentimeter. Ein Bauwerk, das in einer Richtung weniger misst, ist keines — und
#: die Zahl ist bewusst absolut und nicht relativ: Ein Anteil an der grössten Kante liesse
#: eine 200 m lange, 10 cm hohe Platte als „normal" durchgehen.
LEERE_KANTE_M = 0.10


def huellbox_taugt(bbox) -> dict:
    """Steht in dieser Hüllbox überhaupt ein Bauwerk? — **vor** allem anderen.

    **Der Anlass ist ein Demolauf, der nicht bei uns lag** (HomeStation, 24.08.2026): Der
    Modell-Knoten meldete den ganzen Lauf «Szene: 0 Bauteile (GLB)», weil das aktive
    Projekt den Stationswechsel nicht überlebte. Was danach kommt, ist unsere Sache: Aus
    einer leeren Szene entsteht eine Hüllbox ohne Ausdehnung, und :func:`kamerasatz`
    rechnet darauf weiter.

    **Der leere Fall warnt bereits** — «das Bauwerk füllt 0.0 % des Bildes». Der
    gefährlichere ist der andere: Eine Hüllbox **ohne Höhe** — Gelände ohne Bauwerk, oder
    ein Bauwerk, dessen Umwandlung stillschweigend nichts lieferte — ergibt einen
    Kamerasatz, der **völlig gesund aussieht**: Füllgrad 0,549, keine einzige Warnung. Die
    Kamera steht dann sauber gerahmt vor einer Platte.

    Returns:
        ``{taugt, masse_m, leere_achsen, grund}``. ``taugt`` ist ``False``, wenn eine
        Achse unter :data:`LEERE_KANTE_M` liegt.

    Raises:
        ValueError: Die Hüllbox hat nicht die Form zweier Punkte mit je drei Zahlen.
    """
    try:
        unten, oben = bbox
        masse = tuple(float(oben[i]) - float(unten[i]) for i in range(3))
    except (TypeError, ValueError, IndexError) as fehler:
        raise ValueError(
            f"bbox braucht zwei Punkte mit je drei Zahlen, war {bbox!r}.") from fehler

    leer = [name for name, wert in zip("XYZ", masse) if wert < LEERE_KANTE_M]
    if not leer:
        return {"taugt": True, "masse_m": masse, "leere_achsen": (), "grund": ""}

    if len(leer) == 3:
        grund = ("Die Hüllbox hat in KEINER Richtung Ausdehnung — die Szene ist leer. "
                 "Ein Kamerasatz darauf beschreibt einen Standpunkt um einen Punkt; jede "
                 "Zahl, die danach entsteht, ist Unsinn mit Dezimalpunkt.")
    elif leer == ["Z"]:
        grund = (f"Die Hüllbox hat keine HÖHE ({masse[2]:.3f} m) — das ist Gelände ohne "
                 f"Bauwerk, oder das Bauwerk ist bei der Umwandlung stillschweigend "
                 f"ausgefallen. Der gefährlichere der beiden Fälle: Der Kamerasatz sieht "
                 f"danach völlig gesund aus, Füllgrad und alles, und die Kamera steht "
                 f"sauber gerahmt vor einer Platte.")
    else:
        grund = (f"Die Hüllbox hat in {', '.join(leer)} keine Ausdehnung "
                 f"({', '.join(f'{w:.3f} m' for w in masse)}). Ein Bauwerk, das in einer "
                 f"Richtung nichts misst, ist keines.")
    return {"taugt": False, "masse_m": masse, "leere_achsen": tuple(leer),
            "grund": grund}


#: Bildbreite, ab der das Geometrie-Tor **gemessen** bestehen kann.
#:
#: Abgelesen am Knie der Rampe (HomeStation, 24.08.2026): Der Score steigt ab rund 0,50,
#: überschreitet die Schwelle zwischen **0,5991 und 0,6488** und liegt linear bei 0,61.
#: Die Bestellempfehlung ist **0,70**, nicht 0,65 — dort besteht jeder von drei Startwerten
#: mit Abstand 0,301, bei 0,65 steht einer bei 0,114.
#:
#: Hier steht die **untere** Kante des Knies: Alles darunter ist gemessen zu wenig.
#: Zwischen ihr und 0,70 liegt der Bereich, in dem es auf den Startwert ankommt.
BILDBREITE_KNIE = 0.5991

#: Bildbreite, **unter der nicht mehr gerendert wird**.
#:
#: **Der Anlass ist ein Owner-Einwand** (`auf-vis-20260825-15`, Posten 1, 25.08.2026),
#: nachdem die Kette zum ersten Mal ganz durchgelaufen war:
#:
#:   *«Das sollte natuerlich gar nicht so weit kommen — die Modelle muessen pruefen, ob
#:   die Geometrie richtig ist und richtig darstellt, BEVOR AI Imaging startet.»*
#:
#: Bis dahin prüfte die Kette **danach**. Ein Auftrag, bei dem das Bauwerk 17,5 % der
#: Bildbreite füllt, lief bis in die Diffusion — und das Bildmodell erfand eine
#: Fassadendetail-Aufnahme, weil ihm die Vorlage fehlte.
#:
#: Gemessen (HomeStation, `auf-20260824-36`/`-37`), gefüllte Bildbreite → Deckungsmass::
#:
#:     17,5 %  0.0002      50 %  0.001      70 %  0.932
#:     30 %    0.0         65 %  0.637
#:
#: **Der Verlauf ist nicht monoton**: 30 % ist gemessen *schlechter* als 17,5 %. Zwischen
#: den Stützstellen wird darum nicht interpoliert, und die Schwelle steht dort, wo
#: gemessen etwas besteht.
#:
#: .. danger::
#:    **Diese Zahl und** :data:`BILDBREITE_KNIE` **widersprechen einander im Band
#:    0,50–0,65, und der Widerspruch wird hier nicht aufgelöst.** Die Kniemessung vom
#:    24.08. sah die Schwelle zwischen 0,5991 und 0,6488 fallen; die Kettenmessung vom
#:    25.08. sieht bei 50 % noch 0.001. Zwei Messungen, zwei Bedingungen — und die
#:    Regel dieses Projekts lautet, dass eine Zahl an die Bedingung gehört, unter der sie
#:    entstanden ist. Genommen wird die **vorsichtigere**: In einem Band, in dem eine von
#:    zwei Messungen 0.001 sagt, ist ein Renderlauf GPU-Zeit gegen ein Ergebnis, das
#:    niemand verteidigen kann. Wer das Band öffnen will, misst es — und senkt nicht
#:    diese Zahl.
BILDBREITE_ABBRUCH = 0.65

#: Unter welchem Strukturwert einer Tiefenkarte :func:`rahmungsverhaeltnis` **warnt**.
#:
#: **Der Anlass** (HomeStation, 12.09.2026, erster Lauf von der Szene bis zum Bild): Der
#: Riegel oben misst nur den Füllgrad und entschied damit falsch herum. Er wies die
#: brauchbare Übersichtskamera ab (59,9 % Bildbreite, nötig 65 %) und liess die
#: nutzlose Nahaufnahme durch — 100 % Füllgrad, 5,1 m vor einer fensterlosen Wand, die
#: Tiefenkarte ein reiner Verlauf ohne jede Kante. Das Bildmodell hat dort frei erfunden.
#:
#: Gemessen mit :func:`geometrie_qa.tiefenstruktur` an 16x16-Karten (12.09.2026)::
#:
#:     reiner Verlauf   struktur 0,0000      harte Kante     struktur 0,0714
#:     Raum mit Boden   struktur 0,0402
#:
#: .. warning::
#:    **Diese Zahl ist NICHT KALIBRIERT.** Sie ist gesetzt, nicht gemessen: ein Viertel
#:    der schwächsten brauchbaren Karte (0,0402) und weit über dem reinen Verlauf
#:    (0,0000) — gewählt, damit sie nur dort anschlaegt, wo nachweislich nichts ist.
#:    Eine Schwelle aus zwei Fällen wäre an zwei Fällen geeicht; die Messreihe, die
#:    sie tragen könnte, liegt als `auf-20260912-108` bei der HomeStation. Bis dahin
#:    **entscheidet sie nichts** — sie schreibt einen Satz in ``warnungen``.
STRUKTUR_WARNSCHWELLE = 0.01


def rahmungsverhaeltnis(szene_bbox, bauwerk_bbox, *,
                        deckungsgrad: float = DECKUNGSGRAD,
                        gemessener_fuellgrad: float | None = None,
                        tiefenkarte=None,
                        tiefenbreite: int | None = None) -> dict:
    """Wieviel Bild füllt das **Bauwerk**, wenn die Kamera die **Szene** rahmt?

    **Die Frage, die vor dem Renderlauf beantwortet gehört** — und bis zum 25.08.2026 gar
    nicht beantwortbar war, weil der Runner nur *eine* Hüllbox führte.

    :func:`kamerasatz` stellt die Kamera so, dass die übergebene Box ``deckungsgrad`` der
    Bildbreite einnimmt. Ist das die Box der **ganzen Szene**, füllt das Bauwerk darin nur
    seinen Anteil davon. Gemessen (`auf-13`): Ein Quader auf einer Platte mit zehnfacher
    Grundfläche kommt so auf 1,9 % des Bildes, und das Tor kann rechnerisch nicht bestehen.

    **Das ist eine Rechnung und keine Messung**, und der Unterschied gehört dazu: Der
    Breitenanteil folgt aus den beiden Boxen, der Flächenanteil im Bild hängt zusätzlich
    an der Form des Bauwerks und am Blickwinkel. Die Zahl hier sagt darum, ob die
    **Rahmung** trägt — nicht, welchen Wert die QA erreichen wird.

    .. warning::
       **Nicht zu verwechseln mit** ``kamera.fuellgrad`` **im Multipass-Bericht.** Die
       beiden Zahlen sehen gleich aus und beantworten verschiedene Fragen:

       * ``kamera.fuellgrad`` ist **gemessen** und sagt, wieviel Bild die Box füllt, die
         :func:`kamerasatz` gerahmt hat. Auf dem heutigen Produktivweg ist das die Box der
         **ganzen Szene** — der Runner reicht ``--kamera-huellbox`` nicht durch.
       * ``wirksame_bildbreite`` hier ist **gerechnet** und sagt, wieviel davon auf das
         **Bauwerk** entfällt.

       Bei einem Bauwerk, das die Szene füllt, sind beide gleich; bei einem Bauwerk auf
       einem Grundstück ist ``fuellgrad`` hoch und ``wirksame_bildbreite`` klein — und
       genau diese Kombination ist der Fall, den der Riegel fangen soll. *Wer sich beim
       Lesen eines Berichts in der Zahl irrt, hält eine gute Rahmung für belegt.*

    Returns:
        ``{breitenanteil, wirksame_bildbreite, traegt, knie, abbruch, abbruch_grund,
        grund, struktur, warnungen}``. ``traegt`` ist ``None``, wenn eine der Boxen
        fehlt — **nicht** ``False``.

        ``traegt`` und ``abbruch`` beantworten **zwei verschiedene Fragen** und stehen
        darum nebeneinander:

        * ``traegt`` — steht die Rahmung der Messung im Weg? Massstab ist
          :data:`BILDBREITE_KNIE` (0,5991), die untere Kante des gemessenen Knies.
        * ``abbruch`` — soll dieser Lauf **gar nicht erst gerendert** werden? Massstab
          ist :data:`BILDBREITE_ABBRUCH` (0,65), die Stützstelle, an der gemessen etwas
          besteht. ``None`` heisst *nicht feststellbar* und führt **nie** zum Abbruch:
          Wer keine Bauwerksbox hat — und das sind alle Aufnahmen vor dem 25.08.2026 —,
          rendert wie bisher.

        Im Band dazwischen ist ``traegt`` wahr und ``abbruch`` ebenfalls. Das ist kein
        Widerspruch im Code, sondern einer zwischen zwei Messungen; er steht bei
        :data:`BILDBREITE_ABBRUCH`.

        Liegt eine Tiefenkarte bei (``tiefenkarte`` **und** ``tiefenbreite``), kommen
        ``struktur`` (das ganze Ergebnis von :func:`geometrie_qa.tiefenstruktur`) und
        ``warnungen`` dazu. Ohne Karte ist ``struktur`` ``None`` — **nicht gemessen**,
        nicht *strukturlos*.

    **Die Struktur ändert das Urteil NICHT, und das ist eine Entscheidung.**

    Der Anlass, sie ueberhaupt zu messen, ist ein Fehlurteil dieses Riegels (HomeStation,
    12.09.2026): Er wies die brauchbare Übersichtskamera ab — *«Das Bauwerk fuellt
    59.9 % der Bildbreite, gemessen nötig sind 65 %»* — und liess die nutzlose
    Nahaufnahme durch: 100 % Füllgrad, 5,1 m vor einer fensterlosen Wand, die
    Tiefenkarte ein reiner Verlauf ohne jede Kante. Das Bildmodell hat dort frei erfunden.

    ``abbruch`` hängt trotzdem **allein am Füllgrad**. Eine Schwelle aus zwei Fällen
    wäre an zwei Fällen geeicht — dieselbe Zurückhaltung wie bei den Paarschwellen.
    Die Messreihe, die aus der Zahl ein zweites Tor machen könnte, liegt als
    `auf-20260912-108` bei der HomeStation. Bis sie zurueck ist, ist die Struktur eine
    **Auskunft neben dem Urteil**: Sie steht da, sie warnt, und sie bricht nichts ab.
    *Wer eine Schwelle vorzieht, verliert die Messung, mit der er sie hätte eichen
    können* — denn ab dann läuft der Fall gar nicht mehr durch.

    Gewarnt wird nur, wo der Füllgrad ueberhaupt bekannt ist. Fehlt eine Hüllbox, steht
    ``struktur`` trotzdem da (die Karte ist gemessen), aber die Paarung *hoher Füllgrad
    und strukturlose Karte* ist dann NICHT FESTSTELLBAR und wird nicht behauptet.

    Raises:
        ValueError: Eine Box hat nicht die Form zweier Punkte mit je drei Zahlen — oder
            von ``tiefenkarte``/``tiefenbreite`` liegt nur eine Hälfte vor.
        QaError: ``tiefenbreite`` passt nicht zur Länge der Karte (aus
            :func:`geometrie_qa.tiefenstruktur` durchgereicht).
    """
    # Karte und Breite gehören zusammen: Eine Zahlenreihe ohne Breite hat keine Form.
    # Wer nur eine Hälfte übergibt, bekäme sonst stillschweigend ``struktur is None`` —
    # und None heisst in diesem Haus NICHT GEMESSEN, nicht «ein Argument vergessen». Der
    # Aufrufer läse seinen eigenen Fehler als Befund, und das ist die teuerste Art, ihn
    # zu machen. Ein Wahrheitswert ist ebenso wenig eine Breite: ``True`` würde zu 1 und
    # ergäbe eine ein Punkt breite Spalte samt Scheinzahl (nachgerechnet 16.09.2026:
    # struktur 0,1260 statt 0,0000 an derselben Karte).
    if (tiefenkarte is None) != (tiefenbreite is None):
        fehlt = "tiefenbreite" if tiefenbreite is None else "tiefenkarte"
        raise ValueError(
            f"tiefenkarte und tiefenbreite gehören zusammen, es fehlt {fehlt}. Ohne "
            f"beide bliebe struktur None — und das hiesse NICHT GEMESSEN, obwohl die "
            f"Messung nur an einem vergessenen Argument scheitert.")
    if isinstance(tiefenbreite, bool):
        raise ValueError(
            f"tiefenbreite muss eine ganze Zahl sein, kein Wahrheitswert: "
            f"{tiefenbreite!r} würde zu {int(tiefenbreite)} und ergäbe eine "
            f"Scheinmessung an einer ein Punkt breiten Spalte.")

    # VOR den Ausstiegen unten: Die Karte hängt nicht an den Hüllboxen. Wer keine
    # Bauwerksbox hat, hat trotzdem eine gemessene Tiefenkarte — und sie hier
    # wegzulassen hiesse, eine vorhandene Messung zu verschweigen, weil eine andere
    # fehlt. `struktur_nachtragen` hält das durch: Es misst die Karte auch dann, wenn
    # der Füllgrad NICHT FESTSTELLBAR ist.
    antwort = _fuellgradbefund(szene_bbox, bauwerk_bbox, deckungsgrad=deckungsgrad,
                               gemessener_fuellgrad=gemessener_fuellgrad)
    if tiefenkarte is None:
        return antwort
    # EINE Umsetzung der Strukturlogik, nicht zwei. Der Block stand bis zum 16.09.2026
    # hier drin; seit der Produktivpfad die Karte erst NACH dem Riegel lesen kann
    # (`abholer`, Kostengrund dort), braucht er dieselbe Rechnung ein zweites Mal — und
    # zwei Umsetzungen derselben Frage sind zwei Wahrheiten, die getrennt veralten.
    return struktur_nachtragen(antwort, tiefenkarte, breite=int(tiefenbreite))


def _fuellgradbefund(szene_bbox, bauwerk_bbox, *, deckungsgrad: float,
                     gemessener_fuellgrad: float | None) -> dict:
    """Der Füllgradteil von :func:`rahmungsverhaeltnis` — **ohne** die Tiefenkarte.

    Steht seit dem 16.09.2026 als eigene Funktion da, weil die Struktur nachgetragen
    werden kann: Der Füllgrad folgt aus den beiden Hüllboxen und ist sofort zu haben,
    die Tiefenkarte gibt es im Produktivpfad erst zwanzig Zeilen später. ``struktur``
    ist hier darum ``None`` und ``warnungen`` leer — **nicht gemessen**, nicht
    *strukturlos* und nicht *in Ordnung*.

    Nicht öffentlich: Wer den Befund ohne Karte will, ruft :func:`rahmungsverhaeltnis`
    ohne ``tiefenkarte``; wer ihn danach ergänzt, :func:`struktur_nachtragen`.
    """
    antwort = {"breitenanteil": None, "wirksame_bildbreite": None, "traegt": None,
               "knie": BILDBREITE_KNIE, "abbruch": None, "abbruch_grund": "",
               "grundlage": None, "basis": None, "grund": "",
               "struktur": None, "warnungen": []}

    if bauwerk_bbox is None or szene_bbox is None:
        antwort["grund"] = (
            "Eine der beiden Hüllboxen fehlt. Ohne die Box der gebauten Substanz ist der "
            "Bruch zwischen Rahmung und Messung NICHT FESTSTELLBAR — das ist etwas "
            "anderes als 'die Rahmung ist in Ordnung'.")
        return antwort

    szene = huellbox_taugt(szene_bbox)["masse_m"]
    bau = huellbox_taugt(bauwerk_bbox)["masse_m"]
    # Die WAAGRECHTE Ausdehnung entscheidet über die Bildbreite. Die grössere der beiden
    # Grundrisskanten, wie in `kamerasatz`: Eine Kamera über Eck sieht die Diagonale, eine
    # frontale die längere Seite — die kleinere anzusetzen unterschätzte den Bedarf.
    szene_breit = max(szene[0], szene[1])
    bau_breit = max(bau[0], bau[1])
    if szene_breit <= 0.0:
        antwort["grund"] = ("Die Szenenbox hat keine waagrechte Ausdehnung — siehe "
                            "huellbox_taugt. NICHT FESTSTELLBAR.")
        return antwort

    anteil = bau_breit / szene_breit
    # WAS DIE KAMERA WIRKLICH ERREICHT HAT, wenn es dasteht — sonst der Sollwert.
    #
    # **Gemessen am 26.08.2026 durch Blender, nicht angenommen:** Der Deckungsgrad ist
    # eine Vorgabe, kein Ergebnis. `kamerasatz` hält ihn ab etwa 8 m Bauwerkskante exakt
    # ein (Füllgrad 0.700 bei Soll 0.70, über alle Grössen bis 100 m). **Darunter
    # übernimmt der Mindestabstand:** Bei einer Kante von 4 m steht dort
    # ``massgebend = "untergrenze"`` und der Füllgrad ist **0.553** statt 0.700.
    #
    # Rechnete dieser Riegel weiter mit dem Sollwert, wäre er für kleine Bauwerke **zu
    # milde** — er nähme 0.70 an, wo 0.553 gemessen ist, und 0.553 liegt unter dem Knie
    # 0.5991. Ein Pavillon käme durch, dessen Rahmung nachweislich nicht trägt.
    #
    # *Eine gemessene Zahl schlägt eine gerechnete, wenn beide vorliegen.*
    grundlage = "deckungsgrad"
    basis = float(deckungsgrad)
    if isinstance(gemessener_fuellgrad, (int, float)) and \
            not isinstance(gemessener_fuellgrad, bool):
        basis = float(gemessener_fuellgrad)
        grundlage = "gemessener_fuellgrad"

    wirksam = basis * anteil
    antwort["breitenanteil"] = anteil
    antwort["grundlage"] = grundlage
    antwort["basis"] = basis
    antwort["wirksame_bildbreite"] = wirksam
    antwort["traegt"] = wirksam >= BILDBREITE_KNIE
    # Die zweite, schaerfere Frage — und die einzige, die einen Renderlauf verhindert.
    antwort["abbruch"] = wirksam < BILDBREITE_ABBRUCH
    if antwort["abbruch"]:
        antwort["abbruch_grund"] = (
            f"NICHT RENDERN: Das Bauwerk fuellt {wirksam:.1%} der Bildbreite, gemessen "
            f"noetig sind {BILDBREITE_ABBRUCH:.0%} (auf-vis-20260825-15, Posten 1: bei "
            f"17,5 % entstand 0.0002, bei 30 % sogar 0.0, bei 65 % dagegen 0.637). "
            f"Ein Lauf hier kostet GPU-Zeit fuer ein Bild, das die Vorlage nicht traegt "
            f"— das Bildmodell erfindet dann, was es nicht sieht. Abhilfe ist eine "
            f"naehere Kamera oder die Bauwerksbox als Rahmen.")
        if antwort["traegt"]:
            antwort["abbruch_grund"] += (
                f" Achtung: Der Wert liegt UEBER dem Knie {BILDBREITE_KNIE:.4f} und "
                f"trotzdem unter der Abbruchschwelle — die beiden Messungen sind sich in "
                f"diesem Band uneinig, siehe BILDBREITE_ABBRUCH.")

    if antwort["traegt"]:
        antwort["grund"] = (
            f"Das Bauwerk misst {anteil:.1%} der Szenenbreite; bei Deckungsgrad "
            f"{deckungsgrad:.2f} füllt es {wirksam:.1%} der Bildbreite und liegt damit "
            f"über dem gemessenen Knie von {BILDBREITE_KNIE:.2f}. Über das Bild sagt das "
            f"nichts — nur, dass die Rahmung der Messung nicht im Weg steht.")
    else:
        antwort["grund"] = (
            f"RAHMUNG ZU WEIT: Das Bauwerk misst nur {anteil:.1%} der Szenenbreite. Bei "
            f"Deckungsgrad {deckungsgrad:.2f} füllt es {wirksam:.1%} der Bildbreite, "
            f"gemessen nötig sind mindestens {BILDBREITE_KNIE:.2f} (Empfehlung 0.70). "
            f"Die Kamera rahmt die SZENE, gemessen wird das BAUWERK — auf einer grossen "
            f"Geländeplatte kann das Tor so rechnerisch nicht bestehen (auf-13). Abhilfe "
            f"ist eine nähere Kamera oder die Bauwerksbox als Rahmen, keine gesenkte "
            f"Schwelle.")
    return antwort


def struktur_nachtragen(lage: dict, tiefenkarte, *, breite: int) -> dict:
    """Einen **fertigen** Rahmungsbefund um den Strukturwert der Tiefenkarte ergänzen.

    **Der Anlass ist eine Reihenfolge, die nicht zu ändern ist** (16.09.2026): Im
    Produktivpfad (:func:`aiimaging.abholer.verarbeiter`) fällt der Rahmungsriegel, bevor
    irgendetwas Geld kostet — und die Soll-Tiefenkarte gibt es erst danach, weil ihr
    Lesen im EXR-Rückfall einen zweiten Blender-Prozess startet (Zeitlimit 300 s). Den
    Riegel nach hinten zu schieben, damit die Struktur früher danebensteht, hiesse: *ein
    billiger Abbruch wird teuer.* Das ist eine Verschlechterung, auch wenn die neue Zahl
    schöner aussieht.

    Also wird die Zahl **nachgetragen**, statt den Riegel zu verschieben.

    Die Warnung kommt dadurch trotzdem **vor der Diffusion** — sie ist rechtzeitig, nur
    nicht mehr vor dem Multipass. Und weil die Struktur ``abbruch`` ohnehin nicht
    anfasst, verliert das Nachtragen nichts: Es gab nie etwas, das sie hätte abbrechen
    können.

    Args:
        lage: ein Befund von :func:`rahmungsverhaeltnis` (oder derselben Form). Er wird
            **nicht verändert**; zurück kommt ein neues Dictionary, auch die Liste
            ``warnungen`` ist eine neue.
        tiefenkarte: die Tiefenwerte, zeilenweise — dasselbe, was
            :func:`geometrie_qa.tiefenstruktur` erwartet.
        breite: die Bildbreite dieser Karte in Punkten.

    Returns:
        ``dict(lage, struktur=…, warnungen=[…])``.

    .. important::
       ``abbruch`` und ``abbruch_grund`` werden **durchgereicht wie sie sind**. Diese
       Funktion kann einen Lauf weder abbrechen noch freigeben — die Warnschwelle
       :data:`STRUKTUR_WARNSCHWELLE` ist gesetzt und nicht kalibriert (Messreihe
       `auf-20260912-108` bei der HomeStation). Geprüft wird das mit einer Probe und
       nicht mit diesem Absatz.

    **Gewarnt wird nur, wo der Füllgrad bekannt ist.** Ohne ``wirksame_bildbreite`` steht
    die gemessene Struktur trotzdem da, aber die Paarung *hoher Füllgrad und strukturlose
    Karte* ist NICHT FESTSTELLBAR und wird nicht behauptet.

    Raises:
        ValueError: ``tiefenkarte`` ist ``None`` oder ``breite`` ist ein Wahrheitswert.
        QaError: ``breite`` passt nicht zur Länge der Karte (aus
            :func:`geometrie_qa.tiefenstruktur` durchgereicht).
    """
    if tiefenkarte is None:
        raise ValueError(
            "struktur_nachtragen ohne Tiefenkarte: Es gibt nichts nachzutragen. Wer "
            "keine Karte hat, lässt den Befund wie er ist — struktur bleibt dann None, "
            "und das heisst NICHT GEMESSEN.")
    # Derselbe Wächter wie in `rahmungsverhaeltnis`, und aus demselben Grund: ``True``
    # würde zu 1 und ergäbe eine ein Punkt breite Spalte samt Scheinzahl (nachgerechnet
    # 16.09.2026: struktur 0,1260 statt 0,0000 an derselben Karte).
    if isinstance(breite, bool):
        raise ValueError(
            f"breite muss eine ganze Zahl sein, kein Wahrheitswert: {breite!r} würde zu "
            f"{int(breite)} und ergäbe eine Scheinmessung an einer ein Punkt breiten "
            f"Spalte.")

    struktur = geometrie_qa.tiefenstruktur(tiefenkarte, breite=int(breite))
    warnungen = list(lage.get("warnungen") or [])
    wirksam = lage.get("wirksame_bildbreite")
    abbruch = lage.get("abbruch")
    wert = struktur.get("struktur")

    # Die zweite Auskunft — ausdruecklich OHNE `abbruch` anzufassen.
    if wirksam is None:
        # Kein Füllgrad, keine Paarung. Die Karte ist trotzdem gemessen.
        pass
    elif wert is None:
        warnungen.append(
            "Die Tiefenkarte liegt vor, ihr Strukturwert ist aber NICHT GEMESSEN "
            "(siehe struktur.warnungen). Das heisst NICHT strukturlos und NICHT in "
            "Ordnung — es heisst, dass diese Frage offen bleibt.")
    elif wert >= STRUKTUR_WARNSCHWELLE:
        # Die Karte hat Kanten. Kein Wort — eine Warnung, die auch bei der guten Karte
        # käme, wäre keine.
        pass
    elif abbruch is True:
        warnungen.append(
            f"Die Tiefenkarte ist fast strukturlos (struktur {wert:.4f}), der Lauf "
            f"wird aber ohnehin schon am Füllgrad abgewiesen. Die Zahl steht hier "
            f"als Auskunft, nicht als zweiter Grund.")
    elif abbruch is False and wirksam >= BILDBREITE_ABBRUCH:
        # **Der Füllgrad wird an der ZAHL geprüft und nicht an ``abbruch``**, obwohl die
        # beiden in :func:`rahmungsverhaeltnis` dasselbe sagen. Auf dem Produktivweg tun
        # sie es nicht immer: `abholer._rahmung_abgeschaltet` setzt ``abbruch`` auf False
        # für einen Lauf, der abgebrochen WORDEN WÄRE — der Schalter ist da, damit eine
        # Messung eine schlechte Rahmung sehen kann. Ein Satz «Der Füllgrad traegt
        # (30.0 % der Bildbreite, nötig 65 %)» wäre dort in sich falsch, und ein
        # Fehlschlag, der wie ein Erfolg aussieht, wird nicht gefunden — er wird geglaubt.
        warnungen.append(
            f"ACHTUNG, DIESER FALL IST BEKANNT: Der Füllgrad traegt "
            f"({wirksam:.1%} der Bildbreite, nötig {BILDBREITE_ABBRUCH:.0%}), aber "
            f"die Tiefenkarte ist fast strukturlos (struktur {wert:.4f}, gewarnt "
            f"wird unter {STRUKTUR_WARNSCHWELLE}). Genau so sah am 12.09.2026 die "
            f"Nahaufnahme vor der fensterlosen Wand aus: 100 % Füllgrad, 5,1 m "
            f"Abstand, die Karte ein reiner Verlauf — und das Bildmodell hat frei "
            f"erfunden, was es nicht sah. NICHT ABGEBROCHEN wird trotzdem: Die "
            f"Warnschwelle ist gesetzt und nicht kalibriert, die Messreihe dazu "
            f"liegt als auf-20260912-108 bei der HomeStation.")
    else:
        # **Gerendert wird, aber der Füllgrad steht nicht dafür gerade.** Aus
        # :func:`rahmungsverhaeltnis` kommt dieser Fall nie — dort heisst ``abbruch is
        # False`` genau ``wirksam >= BILDBREITE_ABBRUCH``. Aus dem Abholer kommt er auf
        # zwei Wegen:
        #
        # * ``abbruch is None`` — die Kamera kam als Zahlenpaar herein statt aus der
        #   Hüllbox, der Deckungsgrad beschreibt diesen Lauf darum nicht
        #   (`_rahmung_vor_dem_render`). **So schickt die Oberfläche ihre Kameras.**
        # * ``abbruch is False`` bei zu kleiner Bildbreite — der Riegel wurde
        #   abbestellt (`_rahmung_abgeschaltet`), damit eine Messung eine schlechte
        #   Rahmung überhaupt SEHEN kann.
        #
        # In beiden Fällen entsteht ein Bild, die Warnung darf also nicht ausfallen. Sie
        # darf aber auch nicht «der Füllgrad traegt» sagen: Im ersten Fall gilt die Zahl
        # für diesen Lauf nicht, im zweiten sagt sie das Gegenteil. Ein Satz, der eine
        # ungeprüfte Grösse behauptet, ist schlimmer als keiner.
        warnungen.append(
            f"ACHTUNG: Die Tiefenkarte ist fast strukturlos (struktur {wert:.4f}, "
            f"gewarnt wird unter {STRUKTUR_WARNSCHWELLE}) — so sah am 12.09.2026 die "
            f"Nahaufnahme vor der fensterlosen Wand aus, bei der das Bildmodell frei "
            f"erfunden hat, was es nicht sah. Dass der Füllgrad diesen Lauf traegt, ist "
            f"hier NICHT BELEGT: gerechnet sind {wirksam:.1%} der Bildbreite bei "
            f"{BILDBREITE_ABBRUCH:.0%} noetigen, und abbruch steht auf {abbruch!r}. "
            f"Abgebrochen wird von dieser Seite trotzdem nichts: Die Warnschwelle ist "
            f"gesetzt und nicht kalibriert, die Messreihe dazu liegt als "
            f"auf-20260912-108 bei der HomeStation.")

    return dict(lage, struktur=struktur, warnungen=warnungen)


def berichtsfelder_aus_stellung(auge, blick_auf, bbox, *,
                                brennweite_mm: float = BRENNWEITE_MM,
                                gelaende_z: float | None = None) -> dict:
    """Die Felder, die die Kompositionsprüfung braucht — aus einer **gestellten** Kamera.

    **Der Anlass ist ein Wächter, der auf dem Produktivweg nie greift** (HomeStation,
    24.08.2026): *«`komposition.beurteilt` ist bei ausdrücklichen Kameras immer false.»*

    Und das ist der schlechteste denkbare Ort dafür. Kommt der Kamerastandort als Zahlen
    herein — und **so schickt ihn die Oberfläche** —, rechnet :func:`kamerasatz` gar
    nicht, und der Bericht trägt ``abstand_m``, ``gelaende_z``, ``gelaende_bezug`` und
    ``gebaeudehoehe_m`` nicht. :func:`aiimaging.komposition.beurteile_bericht` antwortet
    dann völlig richtig «nicht beurteilbar» — und zwar bei **jedem** Auftrag, der über die
    Oberfläche kommt. Die vierte tote Kante dieser Woche, und die folgenreichste: Das
    Regelwerk läuft genau dort nicht, wo Bilder für Menschen entstehen.

    **Die Zahlen fehlen nicht, sie wurden nur nie ausgerechnet.** Standort, Blickziel und
    Hüllbox liegen alle vor.

    **Warum das hier steht und nicht im Runner.** Es ist reine Arithmetik. Im Runner wäre
    es eine Fähigkeit, die ohne Blender niemand hätte — Regel 4. Der Runner ruft es auf,
    wenn er dieses Modul erreicht, und schreibt sonst gar nichts, statt zu raten.

    Args:
        auge: Standort der Kamera, ``(x, y, z)`` im Weltsystem.
        blick_auf: Punkt, auf den sie zielt.
        bbox: ``[[xmin,ymin,zmin],[xmax,ymax,zmax]]`` der Szene.
        gelaende_z: Geländestand, oder ``None`` für die Unterkante der Hüllbox — dieselbe
            Regel wie in :func:`kamerasatz`.

    Returns:
        ``{abstand_m, gelaende_z, gelaende_bezug, gebaeudehoehe_m, brennweite_mm}``.

    .. note::
       ``abstand_m`` ist hier die **waagrechte Entfernung vom Auge zum Blickziel**. Auf dem
       gerechneten Weg ist es die Komponente **längs der Blickachse**; die beiden
       unterscheiden sich um den seitlichen Versatz (:data:`FRONTAL_VERSATZ`) und fallen
       ohne ihn zusammen. Für ein Urteil über die Aufnahme ist die Aufnahmeentfernung die
       gemeinte Grösse — der Unterschied steht hier, damit ihn niemand für einen Fehler
       hält.

    Raises:
        ValueError: Punkte oder Hüllbox haben nicht drei Zahlen. ``ValueError`` und keine
            eigene Klasse — dieses Modul wirft durchgehend ``ValueError``, und eine
            zweite Fehlerart für dieselbe Sorte Fehler zwänge jeden Aufrufer, beide zu
            fangen.
    """
    def _punkt(p, name):
        try:
            x, y, z = (float(w) for w in p)
        except (TypeError, ValueError) as fehler:
            raise ValueError(f"{name} braucht drei Zahlen, war {p!r}.") from fehler
        return x, y, z

    ax, ay, _az = _punkt(auge, "auge")
    zx, zy, _zz = _punkt(blick_auf, "blick_auf")
    try:
        unten, oben = bbox
    except (TypeError, ValueError) as fehler:
        raise ValueError(f"bbox braucht zwei Punkte, war {bbox!r}.") from fehler
    _ux, _uy, uz = _punkt(unten, "bbox[min]")
    _ox, _oy, oz = _punkt(oben, "bbox[max]")

    grund = float(uz) if gelaende_z is None else float(gelaende_z)
    # `gesetzt` ist eine HERKUNFT, kein Ort: Die Zahl hat der Betreiber angegeben, und
    # niemand hat sie am Modell geprueft. Bis zum 22.09.2026 kannte
    # `komposition.BEZUGSPUNKTE` diesen Namen nicht — wer den Gelaendestand setzte, wie
    # der Abholer es empfiehlt, bekam «Komposition NICHT beurteilbar». Der Name bleibt,
    # der Eintrag dort ist nachgetragen (mit `verlaesslich: None`, nicht True).
    bezug = "huellbox_unterkante" if gelaende_z is None else "gesetzt"
    return {
        "abstand_m": round(math.hypot(ax - zx, ay - zy), 4),
        "gelaende_z": round(grund, 4),
        "gelaende_bezug": bezug,
        "gebaeudehoehe_m": round(float(oz) - grund, 4),
        "brennweite_mm": float(brennweite_mm),
    }


def kamerasatz(bbox, *,
               brennweite_mm: float = BRENNWEITE_MM,
               seitenverhaeltnis: float = 16 / 9,
               deckungsgrad: float = DECKUNGSGRAD,
               augenhoehe_m: float = AUGENHOEHE_M,
               gelaende_z: float | None = None,
               gelaende_bezug: str | None = None,
               bias_grad: float = BIAS_GRAD,
               bildrand: float = BILDRAND,
               modus: str = MODUS_SHIFT,
               kuerzel=None,
               ausschnitt: bool = False,
               abstand_fest_m: float | None = None,
               sicht_frei=None,
               ziel_am_haus: bool = False,
               abstand_mindestens_m: float = 0.0) -> dict:
    """Aus einer Hüllbox die zwölf Kameras — mit Begründung je Kamera.

    **Lange, flache Bauwerke** (Entscheid 75, 08.10.2026; ``ausschnitt=True``): Ist
    die sichtbare Breite mindestens :data:`LANG_FLACH_VERHAELTNIS`-mal die Höhe und füllt die
    ganze Ansicht weniger als :data:`AUSSCHNITT_SCHWELLE` des Bildes, rückt die Kamera auf
    :data:`AUSSCHNITT_ZIEL` heran; die Enden dürfen hinauslaufen, der Eckentest entfällt
    für diese Kamera (``ausschnitt: True``, ``vollstaendig: False``, aber NICHT unter
    ``unvollstaendig`` — es ist gewollt, kein gescheiterter Eckentest).

    Der Ablauf je Richtung: analytischer Abstand aus dem Bildwinkel, Standort auf
    Augenhöhe, Blickziel angehoben, dann der Eckentest mit Rückschub. Der Verdeckungstest
    braucht die Szene und läuft darum nur, wenn ``sicht_frei`` hereingereicht wird
    (seit A0306; bis dahin stand hier, er werde «im Runner nachgeschaltet», und niemand
    schaltete ihn nach).

    Args:
        bbox: ``[[xmin,ymin,zmin],[xmax,ymax,zmax]]`` in Metern, **im Weltsystem**.
        gelaende_bezug: Woher ``gelaende_z`` kommt, wenn es gemessen ist (A1596):
            ``terrain_an_kamera`` oder ``gelaende_in_der_naehe``. Ohne Angabe ``gesetzt``.
        gelaende_z: Höhe des Geländes im Weltsystem, in Metern. ``None`` nimmt die
            Unterkante der Hüllbox. Angeben, wenn das Bauwerk ein **Untergeschoss** hat —
            sonst steht die Kamera im Keller. Nicht angeben heisst nicht „egal", sondern
            „die Unterkante ist die beste Schätzung, die die Daten hergeben".
        ziel_am_haus: Für steile Hänge (A1609). Das Blickziel sitzt am Bauwerk statt über dem Auge.
            Sonst sinkt es mit dem Boden unter das Haus, und die Kamera weicht je Meter rund vier
            Meter zurück; ab etwa 24 % Gefälle gibt es dann keinen Standpunkt mehr. Der Shift bleibt
            in dem, was ein wirkliches Objektiv leistet; den Rest holt der Eckentest.
        abstand_mindestens_m: Untere Grenze für den gerechneten Abstand (A1609). Der Runner reicht
            damit den schon gefundenen herein, damit die Suche am Hang nicht hin und her springt.
        modus: ``MODUS_SHIFT`` (Vorgabe seit 23.08.2026) oder ``MODUS_GEKIPPT``.

            Im Shift-Modus bleibt die Achse **waagrecht** und das Objektiv wird
            verschoben; senkrechte Kanten bleiben damit senkrecht. Der Shift wird am
            **analytischen** Abstand bestimmt und danach nicht mehr nachgeführt — ein
            wirkliches Shift-Objektiv verstellt sich auch nicht von selbst, wenn der
            Fotograf einen Schritt zurücktritt. Schiebt der Eckentest die Kamera zurück,
            sitzt das Bauwerk darum etwas tiefer im Rahmen als im gekippten Modus. Das
            ist kein Fehler der Rechnung, sondern was eine Kamera tut.
        kuerzel: Auswahl aus ``RICHTUNGSFOLGE``, oder ``None`` für alle zwölf.
        abstand_fest_m: **Fester Abstand** in Metern, waagrecht von der Mitte der Hüllbox
            (Knoten «Kamera», ``cameras_auto.abstand {art: 'fest'}``, 20.10.2026). Dann
            entfallen der analytische Abstand, der Rückschub des Eckentests und der
            Ausschnitt: Der Eckentest wird nur **gemeldet** (``vollstaendig``,
            ``unvollstaendig``), die Kamera bleibt, wo sie bestellt ist. ``None`` (Vorgabe):
            wie bisher, der Abstand aus Bildwinkel und ``deckungsgrad``.
        sicht_frei: Die Sichtprüfung der Szene, ``(auge, punkt) → bool`` oder die Antwort
            des Runners (A0306). ``None`` (Vorgabe): keine Prüfung, jede Kamera wie
            bisher und ohne das Feld ``sicht``. Mit Prüfung: Verdeckt ein Nachbarbau das
            Haus, rückt die Kamera heran und die Brennweite wird nachgeführt
            (:func:`freie_sicht_mit_rahmung`); die Kamera trägt dann ihre eigene
            ``brennweite_mm``. Ist die Sicht frei, bleibt die Kamera Zahl für Zahl
            dieselbe. Gibt es keinen freien Standpunkt, bleibt sie stehen, steht unter
            ``verdeckt`` und trägt «teilverdeckt, x %». Kameras mit festem Abstand,
            Ausschnitt-Kameras und solche, deren Eckentest nicht aufging, werden nur
            geprüft, nie bewegt. Steigt die Prüfung mit einem Fehler aus, bleibt die
            Kamera die ohne Prüfung, mit Vermerk.

    Returns:
        dict mit ``kameras`` (Liste in der Reihenfolge von ``RICHTUNGSFOLGE``),
        ``masse_m``, ``mitte``, ``bias_grad``, ``unvollstaendig`` — die Kürzel der
        Kameras, deren Eckentest nicht aufging; eine leere Liste dort ist die einzige
        Auskunft, die „alle zwölf sitzen" bedeutet — und ``warnungen``.

        Nur mit ``sicht_frei``: ``verdeckt`` (die Kürzel der Kameras, die das Haus ganz
        oder teilweise verdeckt zeigen), ``sichtfehler`` (Kameras, deren Sichtprüfung mit
        einem Fehler ausstieg) und je Kamera ``sicht``: ``urteil`` (``frei``,
        ``teilverdeckt``, ``verdeckt``, ``nicht_pruefbar``), ``verdeckt_anteil``, ``frei``,
        ``bewegt``, ``abbruch``, ``vermerk``, ``vorher``, dazu ``strahlen`` und
        ``dauer_s`` (was die Prüfung dieser Kamera gekostet hat).

        Je Kamera stehen ``abstand_m`` und ``fuellgrad`` dabei: wie weit sie am Ende
        steht und welchen Anteil der Bildbreite das Bauwerk dort einnimmt. **Der
        Eckentest allein genügt als Auskunft nicht** — er meldet „passt", auch wenn das
        Bauwerk ein Fleck in der Bildmitte ist. Zu klein fällt keiner Prüfung auf, die
        nur nach „passt es hinein" fragt.

        Je Kamera stehen ausserdem ``modus``, ``neigung_grad``, ``shift_mm`` und
        ``shift_y``. ``neigung_grad`` steht **auch im gekippten Modus** dabei, und zwar
        absichtlich: Es sind rund 9,5°, sie verletzen die einzige verbindliche Regel des
        Fachs, und diese Tatsache gehört an jedes einzelne Bild statt in ein Dokument,
        das niemand neben dem Bild liest.

    Raises:
        ValueError: bbox unbrauchbar, ``modus`` unbekannt, oder ``kuerzel`` enthält
            einen unbekannten Namen.
    """
    if modus not in MODI:
        raise ValueError(
            f"Unbekannter Kameramodus {modus!r}. Bekannt: {', '.join(MODI)}."
        )
    gelesen = _lies_bbox(bbox)
    if gelesen is None:
        raise ValueError(
            "bbox unbrauchbar. Erwartet [[xmin,ymin,zmin],[xmax,ymax,zmax]] mit sechs "
            f"endlichen Zahlen, war: {bbox!r}"
        )
    unten, oben = gelesen
    masse = tuple(abs(oben[i] - unten[i]) for i in range(3))
    mitte = tuple((oben[i] + unten[i]) / 2.0 for i in range(3))
    fuss = min(unten[2], oben[2])

    if kuerzel is None:
        gewaehlt = list(RICHTUNGSFOLGE)
    else:
        gewaehlt = list(kuerzel)
        unbekannt = [k for k in gewaehlt if k not in RICHTUNGEN]
        if unbekannt:
            raise ValueError(
                f"Unbekannte Richtungskürzel: {unbekannt}. "
                f"Bekannt sind: {', '.join(RICHTUNGSFOLGE)}"
            )

    azimute = richtungen(bias_grad)
    # Der Geländestand ist der Bezug — ohne Angabe die Unterkante der Hüllbox. Siehe
    # Modulkopf: Weder „absolut" noch „über der Hüllbox" ist allgemein richtig, aber die
    # Unterkante liegt im Zweifel eine Geschosshöhe daneben und nicht vierhundert Meter.
    grund = fuss if gelaende_z is None else float(gelaende_z)
    # WOHER der Nullpunkt kommt, nicht nur wie hoch er liegt.
    #
    # „Eine Zahl ohne Bezugspunkt ist keine Zahl" — der Satz steht seit dem Raumleser im
    # Projekt, und hier fehlte er noch. Der Unterschied ist nicht kosmetisch: Die
    # Hüllbox-Unterkante liegt bei einem Untergeschoss im Erdreich, und dann steht die
    # Kamera im Keller. `komposition.BEZUGSPUNKTE` führt genau diese Unterscheidung samt
    # ihrer Verlässlichkeit — ohne dieses Feld könnte die Beurteilung sie nicht treffen.
    #
    # EIN GESETZTER GELAENDESTAND IST EINE ANGABE, KEIN BEZUG AM GELAENDE (Owner-Entscheid
    # 22.09.2026). Bis dahin hiess dieselbe Zahl des Betreibers (`gelaende_z`) hier
    # `terrain_an_kamera` — verlaesslich, ohne Warnung — und in
    # `berichtsfelder_aus_stellung` (vorgegebener Weg) `gesetzt`, also ungeprueft. Die
    # Durchsicht vom 22.09.2026 hat das mit einem Lauf ueber
    # `abholer._komposition_vor_dem_render` bestaetigt: gleiche Eingabe, auf dem
    # gerechneten Weg keine Warnung, auf dem vorgegebenen «NICHT GEPRÜFT». Jetzt sagen
    # beide Wege `gesetzt` (`tests/test_gelaendestand_nicht_geprueft.py`).
    #
    # `terrain_an_kamera` und `gelaende_in_der_naehe` nennt nur, wer wirklich GEMESSEN hat:
    # seit A1596 der Runner, über `gelaende_bezug`.
    gelaende_bezug = ("huellbox_unterkante" if gelaende_z is None
                      else gelaende_bezug or "gesetzt")
    auge_z = grund + augenhoehe_m
    # Das Blickziel liegt darüber, aber niemals über dem Bauwerk hinaus (ZIEL_HOECHSTANTEIL).
    ziel_z = min((fuss + augenhoehe_m if ziel_am_haus else auge_z) + masse[2] * ZIEL_ANTEIL_HOEHE,
                 fuss + masse[2] * ZIEL_HOECHSTANTEIL)
    hoehe_ueber_grund = ziel_z - fuss

    def _schief(auge_, ziel_):
        schief_ = shift_aus_ziel(auge_, ziel_, brennweite_mm=brennweite_mm)
        if ziel_am_haus and modus == MODUS_SHIFT:
            _, vfov = bildwinkel(brennweite_mm, seitenverhaeltnis=seitenverhaeltnis)
            grenze = min(MAX_SHIFT_MM, 0.9 * brennweite_mm * math.tan(vfov / 2.0) * bildrand)
            if abs(schief_["shift_mm"]) > grenze:
                schief_ = dict(schief_, shift_mm=math.copysign(grenze, schief_["shift_mm"]), warnungen=())
        return schief_

    kameras = []
    unvollstaendig = []
    verdeckt: list[str] = []
    sichtfehler: list[str] = []
    alle_warnungen: list[str] = []
    if abstand_fest_m is not None and not (
            isinstance(abstand_fest_m, (int, float)) and not isinstance(abstand_fest_m, bool)
            and math.isfinite(abstand_fest_m) and abstand_fest_m > 0):
        raise ValueError(f"abstand_fest_m muss eine positive Zahl sein, war {abstand_fest_m!r}.")
    fest = abstand_fest_m is not None
    for k in gewaehlt:
        azimut = azimute[k]
        rechnung = abstand_aus_bildwinkel(
            masse, azimut, hoehe_ueber_grund=hoehe_ueber_grund,
            brennweite_mm=brennweite_mm, seitenverhaeltnis=seitenverhaeltnis,
            deckungsgrad=deckungsgrad)
        if fest:
            # DER BESTELLTE ABSTAND GILT — kein Bildwinkel, kein Rueckschub (20.10.2026).
            rechnung = dict(rechnung, abstand_m=float(abstand_fest_m), massgebend="fest")
        elif rechnung["abstand_m"] < abstand_mindestens_m:
            rechnung = dict(rechnung, abstand_m=float(abstand_mindestens_m))

        standort, _ = _achsen_aus_azimut(azimut)
        ziel = (mitte[0], mitte[1], ziel_z)

        # Seitlicher Versatz nur bei den Frontalen: eine exakt mittige Frontale ist
        # symmetrisch und damit bildlich tot. Bei den Diagonalen erledigt das der Bias.
        versatz = masse[0] * FRONTAL_VERSATZ if RICHTUNGEN[k][1] == 0 else 0.0
        quer = (standort[1], -standort[0], 0.0)

        auge = (mitte[0] + standort[0] * rechnung["abstand_m"] + quer[0] * versatz,
                mitte[1] + standort[1] * rechnung["abstand_m"] + quer[1] * versatz,
                auge_z)

        # Der Modus entscheidet nur, WIE gerahmt wird — nicht, WAS. Das Ziel oben ist in
        # beiden Fällen dasselbe; im Shift-Modus wird es auf Augenhöhe zurückgeholt und
        # der Höhenunterschied wandert in den Shift.
        schief = _schief(auge, ziel)
        # **Ein Shift, der die Blickachse aus dem Rahmen schiebt, ist keine Rahmung.**
        # Bei kleinen Körpern unter Augenhöhe steht die Kamera seit dem Wandabstand von
        # 3 m (24.09.2026) so nah, dass der Blick steil nach unten müsste — der Shift
        # wird dann grösser als der halbe Bildwinkel, und der Eckentest kann das durch
        # keinen Rückschub heilen (er verschiebt die Kamera, nicht den Shift). Hier wird
        # die Kamera darum VOR dem Eckentest waagrecht so weit zurückgenommen, dass der
        # Shift auf das Mass eines wirklichen Shift-Objektivs fällt. Das betrifft nur
        # Fälle, die vorher mit einem TypeError abbrachen; jeder andere Standort bleibt
        # bitgleich.
        if not fest and modus == MODUS_SHIFT and _shift_zu_steil(
                schief["shift_mm"], brennweite_mm=brennweite_mm,
                seitenverhaeltnis=seitenverhaeltnis, bildrand=bildrand):
            # Ziel ist höchstens die HALBE Rahmenhälfte als Shift, und nie mehr als ein
            # wirkliches Objektiv leistet. Die 12 mm allein reichen nicht: Bei 16:9 ist
            # die halbe Sensorhöhe nur 10,1 mm, die Achse läge also noch immer draussen.
            # Mit der halben Rahmenhälfte bleibt unter der Achse Platz für den Fuss.
            _, _vfov = bildwinkel(brennweite_mm, seitenverhaeltnis=seitenverhaeltnis)
            ziel_shift = min(MAX_SHIFT_MM,
                             0.5 * float(brennweite_mm) * math.tan(_vfov / 2.0) * bildrand)
            noetig = float(brennweite_mm) * abs(ziel[2] - auge_z) / ziel_shift
            auge = (mitte[0] + standort[0] * noetig + quer[0] * versatz,
                    mitte[1] + standort[1] * noetig + quer[1] * versatz,
                    auge_z)
            alle_warnungen.append(
                f"{k}: Der Körper liegt so tief unter Augenhöhe, dass der Standort im "
                f"gerechneten Abstand einen Shift jenseits des halben Bildwinkels "
                f"verlangt hätte. Die Kamera wurde auf {noetig:.1f} m zurückgenommen, "
                f"wo {ziel_shift:.1f} mm Shift genügen; das Bauwerk steht darum "
                f"kleiner im Bild als angefordert.")
            schief = shift_aus_ziel(auge, ziel, brennweite_mm=brennweite_mm)
        if modus == MODUS_SHIFT:
            blick = schief["waagrechtes_ziel"]
            shift_mm = schief["shift_mm"]
            alle_warnungen.extend(f"{k}: {w}" for w in schief["warnungen"])
        else:
            blick, shift_mm = ziel, 0.0

        ausgeschnitten = False
        sichtbar = None
        if not fest and ausschnitt and masse[2] > 0.0 and \
                rechnung["breite_m"] / masse[2] >= LANG_FLACH_VERHAELTNIS:
            # LANG UND FLACH (Entscheid 75): Die ganze Ansicht — Breite auf 70 % — liess
            # an einer 66 m langen, 3,45 m hohen Halle 3,8–4,5 % des Bildes Bauwerk
            # (Splat-Demo, HomeStation 08.10.2026); das Urteil ist dort «nicht
            # beurteilbar». Dann naeher heran, bis die SICHTBARE Huellbox das Ziel fuellt.
            # OHNE den seitlichen Versatz der Frontalen: Er komponiert die GANZE Ansicht;
            # nah an einem langen Bau schoebe er eine Ecke hinter die Kamera (nachgerechnet
            # an der Halle: sichtbarer Anteil 0 bei 10,4 m).
            def _gestellt(abstand):
                augen = (mitte[0] + standort[0] * abstand,
                         mitte[1] + standort[1] * abstand, auge_z)
                if modus == MODUS_SHIFT:
                    s = _schief(augen, ziel)
                    return augen, s["waagrechtes_ziel"], s["shift_mm"]
                return augen, ziel, 0.0

            def _anteil(abstand):
                augen, ziel_b, sh = _gestellt(abstand)
                return sichtbarer_flaechenanteil(
                    augen, ziel_b, bbox, brennweite_mm=brennweite_mm,
                    seitenverhaeltnis=seitenverhaeltnis, shift_mm=sh)

            fern = _laenge((blick[0] - auge[0], blick[1] - auge[1], 0.0))
            if _anteil(fern) < AUSSCHNITT_SCHWELLE:
                nah = rechnung["tiefe_m"] / 2.0 + WANDABSTAND_M
                # VON FERN NACH NAH, nicht halbiert: Der sichtbare Anteil waechst mit der
                # Naehe nur, solange keine Ecke hinter die Kamera geraet — danach meldet die
                # Projektion 0. Genommen wird der FERNSTE Abstand, der das Ziel erreicht
                # (moeglichst viel Bauwerk im Bild), sonst der mit dem groessten Anteil.
                stufen = 64
                bester_d, bester_a = fern, _anteil(fern)
                vorher_d = fern
                gewaehlt_d = None
                for i in range(1, stufen + 1):
                    d = fern * (nah / fern) ** (i / stufen)
                    a_d = _anteil(d)
                    if a_d > bester_a:
                        bester_d, bester_a = d, a_d
                    if a_d >= AUSSCHNITT_ZIEL:
                        lo, hi = d, vorher_d
                        for _ in range(32):
                            m = (lo + hi) / 2.0
                            if _anteil(m) >= AUSSCHNITT_ZIEL:
                                lo = m
                            else:
                                hi = m
                        gewaehlt_d = lo
                        break
                    vorher_d = d
                if gewaehlt_d is None:
                    gewaehlt_d = bester_d
                auge, blick, shift_mm = _gestellt(gewaehlt_d)
                ausgeschnitten = True
                sichtbar = _anteil(gewaehlt_d)
        if ausgeschnitten:
            geschoben = {
                "auge": auge, "vollstaendig": False, "durchlaeufe": 0,
                "begruendung": (
                    f"AUSSCHNITT (Entscheid 75): Das Bauwerk ist "
                    f"{rechnung['breite_m'] / masse[2]:.0f}-mal so breit wie hoch; ganz im "
                    f"Bild hätte es weniger als {AUSSCHNITT_SCHWELLE:.0%} gefüllt. Die "
                    f"Kamera steht näher, die sichtbare Hüllbox füllt {sichtbar:.0%}, die "
                    f"Enden laufen aus dem Bild — gewollt, kein gescheiterter Eckentest."),
            }
        elif fest:
            # NUR MELDEN, NICHT NACHSCHIEBEN: Der Abstand ist bestellt.
            ecken = ecken_im_bild(auge, blick, bbox, brennweite_mm=brennweite_mm,
                                  seitenverhaeltnis=seitenverhaeltnis, bildrand=bildrand,
                                  shift_mm=shift_mm)
            geschoben = {
                "auge": auge, "vollstaendig": bool(ecken["passt"]), "durchlaeufe": 0,
                "begruendung": (
                    f"FESTER ABSTAND: {float(abstand_fest_m):.1f} m waagrecht von der Mitte, "
                    f"wie bestellt. " + ("Alle acht Ecken der Huellbox liegen im Bild."
                                         if ecken["passt"] else
                                         "Nicht alle Ecken der Huellbox liegen im Bild — "
                                         "gemeldet, nicht nachgeschoben."))}
            if not ecken["passt"]:
                unvollstaendig.append(k)
        else:
            geschoben = schiebe_bis_im_bild(auge, blick, bbox, shift_mm=shift_mm,
                                            brennweite_mm=brennweite_mm,
                                            seitenverhaeltnis=seitenverhaeltnis,
                                            bildrand=bildrand)
            if not geschoben["vollstaendig"]:
                unvollstaendig.append(k)

        # FREIE SICHT (A0306), nur wenn die Szene gefragt werden kann. Bewegt wird allein
        # die frei gerechnete, vollständig gerahmte Kamera: Ein bestellter Abstand gilt,
        # ein Ausschnitt ist gewollt nah, und eine Kamera, deren Eckentest nicht aufging,
        # hat keine Rahmung, die sich halten liesse. Diese drei werden geprüft und
        # gemeldet. `brennweite_k` ist die Brennweite DIESER Kamera; ohne Heranziehen ist
        # sie die bestellte, und jede Zeile unten rechnet dann wie bisher.
        brennweite_k = brennweite_mm
        sicht = None
        if sicht_frei is not None:
            # Wie viele Strahlen diese Kamera gekostet hat und wie lange: Das ist die
            # Zahl, die am Gerät gemessen werden soll (dort ist jeder Strahl ein Schuss
            # in die Szene). Sie steht in `sicht`, nicht in der Kamera selbst.
            strahlen = [0]

            def sicht_gezaehlt(auge_, punkt_, _frage=sicht_frei, _zahl=strahlen):
                _zahl[0] += 1
                return _frage(auge_, punkt_)

            sicht_beginn = time.perf_counter()
            # BEI JEDEM FEHLER ZURÜCK AUF DIE UNBEWEGTE KAMERA (G-A0306, M3). Die Prüfung
            # kommt von aussen (am Gerät der Strahlenschuss in Blender) und darf den Lauf
            # nicht abbrechen: Ein Bild ohne Sichtprüfung ist besser als kein Bild. Darum
            # wird erst gerechnet und erst nach Erfolg übernommen; nach einem Fehler steht
            # unten jede Zahl wie ohne Sichtprüfung, und der Vermerk sagt, was fehlte.
            try:
                if fest or ausgeschnitten or not geschoben["vollstaendig"]:
                    gemessen = sichtbefund(geschoben["auge"], bbox, sicht_gezaehlt)
                    warum = ("der Abstand ist bestellt" if fest else
                             "die Kamera zeigt einen gewollten Ausschnitt" if ausgeschnitten
                             else "ihr Eckentest ging nicht auf")
                    wort = _verdeckt_wort(gemessen["anteil"])
                    sicht = {
                        "urteil": ("frei" if gemessen["frei"] else
                                   "nicht_pruefbar" if gemessen["frei"] is None else
                                   wort.split(",")[0]),
                        "verdeckt_anteil": gemessen["anteil"],
                        "frei": gemessen["frei"], "bewegt": False,
                        "abbruch": ("sicht_frei" if gemessen["frei"] else
                                    "nicht_pruefbar" if gemessen["frei"] is None else
                                    "nicht_nachgefuehrt"),
                        "schritte": 0, "feinsuche": False,
                        "vorher": {"sichtpunkte": gemessen["punkte"],
                                   "verdeckte_punkte": gemessen["verdeckt"],
                                   "verdeckt_anteil": gemessen["anteil"],
                                   "verdeckt_durch": gemessen["objekt"]},
                        "vermerk": ("" if gemessen["frei"] else
                                    "Sicht NICHT GEPRÜFT: nicht jeder Sichtpunkt liess sich "
                                    "messen. Nicht entscheidbar."
                                    if gemessen["frei"] is None else
                                    f"{wort}: {gemessen['verdeckt']} von "
                                    f"{gemessen['punkte']} Sichtpunkten des Hauses sind "
                                    f"verdeckt. Die Kamera wurde nicht herangezogen, denn "
                                    f"{warum}.")}
                    gezogen = None
                else:
                    gezogen = freie_sicht_mit_rahmung(
                        geschoben["auge"], ziel, bbox, sicht_gezaehlt, azimut_grad=azimut,
                        brennweite_mm=brennweite_mm, seitenverhaeltnis=seitenverhaeltnis,
                        bildrand=bildrand, modus=modus)
                    sicht = {schluessel: gezogen[schluessel] for schluessel in
                             ("urteil", "verdeckt_anteil", "frei", "bewegt", "abbruch",
                              "schritte", "feinsuche", "vorher", "vermerk")}
                    if gezogen["bewegt"]:
                        neu_schief = shift_aus_ziel(gezogen["auge"], ziel,
                                                    brennweite_mm=gezogen["brennweite_mm"])
                        _hfov, _vfov = bildwinkel(gezogen["brennweite_mm"],
                                                  seitenverhaeltnis=seitenverhaeltnis)
                        neu_rechnung = dict(rechnung, hfov_grad=math.degrees(_hfov),
                                            vfov_grad=math.degrees(_vfov))
                        neu_geschoben = dict(geschoben, auge=gezogen["auge"],
                                             begruendung=gezogen["vermerk"])
                        # ERST HIER, nach allem, was scheitern kann, wird übernommen.
                        brennweite_k = gezogen["brennweite_mm"]
                        blick, shift_mm = gezogen["blick_auf"], gezogen["shift_mm"]
                        schief, rechnung, geschoben = neu_schief, neu_rechnung, neu_geschoben
            except Exception as fehler:                          # noqa: BLE001
                sicht = {
                    "urteil": "nicht_pruefbar", "verdeckt_anteil": None, "frei": None,
                    "bewegt": False, "abbruch": "fehler", "schritte": 0, "feinsuche": False,
                    "vorher": {},
                    "vermerk": (f"Sicht NICHT GEPRÜFT: Die Sichtprüfung ist mit einem Fehler "
                                f"ausgestiegen ({type(fehler).__name__}: {fehler}). Die "
                                f"Kamera bleibt, wo sie gerechnet war.")}
                sichtfehler.append(f"{k}: {sicht['vermerk']}")
            sicht["strahlen"] = strahlen[0]
            sicht["dauer_s"] = round(time.perf_counter() - sicht_beginn, 4)
            if sicht["frei"] is False:
                verdeckt.append(k)

        # Wie viel des Bildes das Bauwerk am ENDGÜLTIGEN Standort füllt — nicht am
        # analytisch gerechneten. Der Eckentest kann die Kamera noch zurückgeschoben
        # haben, und dann sagt der analytische Abstand nichts mehr über das Bild aus.
        #
        # BEIDE Richtungen, und gewertet wird die grössere. Der Deckungsgrad wird auf
        # Breite und Höhe getrennt angesetzt, und der grössere Bedarf gewinnt — bei einem
        # hohen Bau in einem 16:9-Rahmen ist das die Höhe. Nur die Breite zu messen ergäbe
        # dann eine Warnung für jedes Hochhaus, obwohl der Rahmen vertikal gut gefüllt
        # ist. (Genau dieser Fehler stand hier zuerst: Ein 30 × 30 × 20 m Kubus meldete
        # 27 % Füllung, während er die Bildhöhe zu 46 % einnahm.)
        endgueltig = _laenge((blick[0] - geschoben["auge"][0],
                              blick[1] - geschoben["auge"][1], 0.0))
        hfov = math.radians(rechnung["hfov_grad"])
        vfov = math.radians(rechnung["vfov_grad"])
        # Gemessen an der NAHEN Fassade, nicht in der Gebäudemitte. Der Abstand wird zur
        # Mitte gerechnet; die zugewandte Fassade steht um die halbe Bautiefe näher und
        # ist das, was ein Betrachter als „so gross ist das Haus im Bild" sieht. In der
        # Mitte gemessen erschiene ein 60 m langer Riegel von der Schmalseite als winzig,
        # obwohl seine Stirnfassade den Rahmen füllt — eine Warnung dafür wäre ein
        # Fehlalarm. Die Probe darauf, dass dies das richtige Mass ist: An der nahen
        # Fassade kommt genau der angeforderte Deckungsgrad heraus.
        # Die Rechnung steht seit A0306 in `_fuellgrade`, weil das Heranziehen vor einer
        # Verdeckung dieselbe Zahl braucht: eine Rechnung, nicht zwei.
        f_breite, f_hoehe = _fuellgrade(masse, azimut, endgueltig,
                                        tiefe_m=rechnung["tiefe_m"],
                                        halbe_hoehe_m=rechnung["halbe_hoehe_m"],
                                        hfov=hfov, vfov=vfov)
        fuellgrad = max(f_breite, f_hoehe)

        flaeche = flaechenanteil(geschoben["auge"], blick, bbox,
                                 brennweite_mm=brennweite_k,
                                 seitenverhaeltnis=seitenverhaeltnis,
                                 shift_mm=shift_mm)

        warnungen = []
        # Eine verdeckte Kamera ist ein Befund über DIESES Bild und steht darum vorn.
        if sicht is not None and sicht["frei"] is False:
            warnungen.append(sicht["vermerk"])
        # Ebenso eine Sichtprüfung, die mit einem Fehler ausgestiegen ist.
        if sicht is not None and sicht["abbruch"] == "fehler":
            warnungen.append(sicht["vermerk"])
        # Und ein deutlich weiteres Objektiv als bestellt (G-A0306, M5): Die Perspektive
        # ist dann steiler, und das soll nicht nur in der Begründung stehen.
        if float(brennweite_k) < float(brennweite_mm) * (1.0 - BRENNWEITE_WARNANTEIL):
            warnungen.append(
                f"Brennweite {float(brennweite_k):.1f} statt bestellt "
                f"{float(brennweite_mm):.0f} mm: Die Kamera wurde vor einer Verdeckung "
                f"herangezogen und steht auf {endgueltig:.1f} m. Das Bild ist weitwinkliger "
                f"als bestellt, die Perspektive steiler.")
        # Beim festen Abstand ist der Fuellgrad die Folge der Bestellung, kein Befund.
        if not fest and fuellgrad < deckungsgrad * FUELLGRAD_WARNSCHWELLE:
            warnungen.append(
                f"Das Bauwerk füllt nur {fuellgrad:.1%} des Bildes statt der "
                f"angeforderten {deckungsgrad:.0%} (Breite {f_breite:.1%}, Höhe "
                f"{f_hoehe:.1%}, Fläche {flaeche:.1%}) — massgebend war "
                f"'{rechnung['massgebend']}'. "
                + (f"Bei kleinen Bauten setzt der Mindestabstand von {WANDABSTAND_M:.0f} m "
                   "den Standort, nicht der Bildwinkel; das Verfahren ist auf "
                   "Gebäudemasse ausgelegt. "
                   if rechnung["massgebend"] == "untergrenze" else
                   "Der Eckentest hat die Kamera zurückgeschoben. ")
                + "Ein Bild, auf dem das Bauwerk ein Fleck ist, sieht wie ein Fehler des "
                  "Bildmodells aus — die Ursache liegt hier."
            )
        alle_warnungen.extend(f"{k}: {w}" for w in warnungen)

        kameras.append({
            "kuerzel": k,
            "azimut_grad": azimut,
            "auge": geschoben["auge"],
            "blick_auf": blick,
            "modus": modus,
            # Wie stark die Achse gegen die Waagrechte geneigt ist. Im Shift-Modus 0.0 —
            # das IST die Aussage des Modus. Im gekippten Modus rund 9,5°, und die Zahl
            # steht hier, damit die Normverletzung an jedem Bild klebt.
            "neigung_grad": (0.0 if modus == MODUS_SHIFT else schief["neigung_grad"]),
            "shift_mm": float(shift_mm),
            "shift_y": blender_shift_y(shift_mm),
            "shift_ueber_grenze": bool(modus == MODUS_SHIFT and schief["ueber_grenze"]),
            "brennweite_mm": float(brennweite_k),
            "seitenverhaeltnis": float(seitenverhaeltnis),
            "abstand_analytisch_m": rechnung["abstand_m"],
            "massgebend": rechnung["massgebend"],
            "durchlaeufe": geschoben["durchlaeufe"],
            "vollstaendig": geschoben["vollstaendig"],
            "abstand_m": endgueltig,
            "fuellgrad": fuellgrad,
            "fuellgrad_breite": f_breite,
            "fuellgrad_hoehe": f_hoehe,
            # Was ein MENSCH sieht — siehe `flaechenanteil`. Der Füllgrad oben war über
            # zwölf gemessene Kameras praktisch konstant, während diese Zahl um den
            # Faktor drei schwankte.
            "flaechenanteil": flaeche,
            # Entscheid 75: gewollter Ausschnitt eines langen, flachen Bauwerks — und was
            # davon im Bild SICHTBAR ist (``flaechenanteil`` zaehlt auch, was hinausragt).
            "ausschnitt": ausgeschnitten,
            "flaechenanteil_sichtbar": sichtbar,
            "warnungen": tuple(warnungen),
            "begruendung": geschoben["begruendung"],
        })
        if sicht is not None:
            kameras[-1]["sicht"] = sicht

    # Steht ueberhaupt ein Bauwerk in dieser Huellbox? Die Antwort gehoert nach VORN in
    # die Warnungen, denn wenn sie nein lautet, sind alle uebrigen Zahlen Auskunft ueber
    # eine leere Szene. Der leere Fall warnt ohnehin ueber den Fuellgrad; der Fall OHNE
    # HOEHE tat es bis zum 24.08.2026 nicht — dort sah der ganze Satz gesund aus.
    tauglich = huellbox_taugt(bbox)
    if not tauglich["taugt"]:
        alle_warnungen.insert(0, tauglich["grund"])

    # UND: Steht die Kamera ueberhaupt auf dem Boden? Diese Warnung ist am 01.09.2026
    # dazugekommen, und der Anlass ist ein Lauf, der GESUND AUSSAH.
    #
    # Den Vorbehalt gab es vorher schon: `komposition.BEZUGSPUNKTE` fuehrt
    # `huellbox_unterkante` mit `verlaesslich: False` und dem Satz „Bei einem
    # Untergeschoss liegt sie im Erdreich — die Kamera steht im Keller".
    #
    # **Die erste Vermutung war, dass diese Warnung nirgends ankommt. Sie war falsch, und
    # der Irrtum gehoert hierher.** Nachgemessen am Bericht des Laufs vom 28.08.2026:
    #
    #   kamerasatz(...)["warnungen"]                        ()        <- LEER
    #   Blender-Bericht, kamera.warnungen                   []        <- LEER
    #   komposition.beurteile_kamerasatz(...)               1 Eintrag <- ohne Aufrufer
    #   komposition.beurteile_bericht(bericht["kamera"])    1 Eintrag <- KOMMT AN
    #
    # Die letzte Zeile ruft der Abholer wirklich auf. Die Warnung war also da, sie war
    # richtig, und sie stand im Urteil — und die Kamera stand trotzdem 3,238 m unter dem
    # Erdgeschossfussboden und 12 mm ueber dem Kellerboden.
    #
    # Was fehlt, ist damit nicht die Warnung, sondern ihr ORT. Sie steht in einem Urteil
    # ueber das fertige Bild, eine Modulgrenze von der Zahl entfernt, die sie betrifft;
    # wer den Kamerasatz liest, den Blender-Bericht oeffnet oder das Bild ansieht,
    # bekommt sie nicht zu sehen. Sie steht deshalb jetzt ZUSAETZLICH an der Quelle und
    # reist mit dem Kamerasatz mit — dasselbe Argument, mit dem `neigung_grad` auch im
    # Shift-Modus mitgefuehrt wird: Die Tatsache gehoert an jedes einzelne Bild statt in
    # ein Dokument, das niemand neben dem Bild liest.
    #
    # Und sie sagt hier mehr als dort: WELCHE Kante genommen wurde, WO die Kamera dadurch
    # steht, und was der Fehler je Untergeschoss kostet. „Kann schiefgehen" laesst sich
    # ueberlesen; drei Zahlen schwerer.
    #
    # WARUM SIE IMMER KOMMT, wenn `gelaende_z` fehlt, und nicht nur „im Verdachtsfall":
    # Aus einer Huellbox laesst sich nicht ablesen, ob ein Untergeschoss darin steckt —
    # eine Box mit Fuss auf 394,83 m sieht mit und ohne Keller identisch aus. Die Warnung
    # sagt darum NICHT „die Kamera steht im Keller", sondern „es ist nicht feststellbar".
    # Das ist die dritte Antwort dieses Projekts, und sie verschwindet nicht dadurch, dass
    # sie oft vorkommt.
    #
    # ANS ENDE und nicht nach vorn, und das ist gemessen entschieden: Vorn stehen die
    # Befunde ueber DIESEN Satz — „die Huellbox hat keine Hoehe", „das Bauwerk fuellt nur
    # 17 % des Bildes". Der Gelaendestand ist etwas anderes: ein stehender Vorbehalt, der
    # bei JEDEM Satz ohne `gelaende_z` gilt. Vorn haette er zwei Tests gebrochen, die
    # genau darauf bestehen, dass die dringende Meldung zuerst kommt
    # (`test_leere_szene`, `test_multipass`) — und sie haben recht: Ein Vorbehalt, der
    # immer gilt, verdraengt sonst den Befund, der nur heute gilt.
    if gelaende_z is None:
        alle_warnungen.append(GELAENDE_UNBEKANNT.format(fuss=fuss, augenhoehe=augenhoehe_m,
                                                        auge_z=auge_z))

    if sicht_frei is not None:
        # Nur mit Sichtprüfung: Ohne sie bleibt der Satz Schlüssel für Schlüssel der alte.
        zusatz = {"verdeckt": verdeckt, "sichtfehler": sichtfehler}
    else:
        zusatz = {}
    return {
        **zusatz,
        "kameras": kameras,
        "huellbox_taugt": tauglich["taugt"],
        "leere_achsen": tauglich["leere_achsen"],
        "masse_m": masse,
        "mitte": mitte,
        "bias_grad": float(bias_grad),
        "augenhoehe_m": float(augenhoehe_m),
        "gelaende_z": grund,
        "gelaende_bezug": gelaende_bezug,
        "abstand_fest_m": float(abstand_fest_m) if fest else None,
        "unvollstaendig": unvollstaendig,
        "warnungen": tuple(alle_warnungen),
    }


# --------------------------------------------------------------------------------------
# Die Wahl — welche drei der zwölf
# --------------------------------------------------------------------------------------

#: Wie viele Standpunkte :func:`standpunkte` vorschlägt, wenn niemand etwas anderes sagt.
#:
#: **Drei ist eine Setzung des Owners** (01.09.2026: „drei Standpunkte auf Augenhöhe"),
#: keine Ableitung — und sie passt zu dem, was die Nachbarseite tut: ``kamera.ts`` in
#: KosmoOrbit schlägt 2–3 benannte Standpunkte vor. Zwölf Richtungen zu rechnen und drei
#: zu zeigen ist kein Widerspruch: :func:`kamerasatz` rechnet den Vorrat, hier wird
#: gewählt.
STANDPUNKTE_ANZAHL = 3

#: Wie stark die schwächere Fassade mindestens mittragen muss, damit ein Standpunkt
#: überhaupt in die Wahl kommt.
#:
#: **0.0 heisst „echt grösser als null", und das ist kein willkürlicher Schwellenwert,
#: sondern genau der Ausschluss der Frontalen.** :func:`zweite_fassade` ist bei den vier
#: frontalen Richtungen exakt 0 und bei allen acht diagonalen echt positiv — gemessen
#: über drei Bauformen (Bestandsriegel 94,5 × 82,75 m, Riegel 60 × 12 m, Kubus 20 × 20 m).
#: Die Schwelle trennt also nicht nach Geschmack, sondern nach der Frage, ob überhaupt
#: ein Körper im Bild steht oder nur ein Aufriss.
#:
#: **Warum die Frontale nicht einfach mitspielen darf, obwohl sie besser abschneidet:**
#: Gemessen füllt sie mehr Bild als jede Diagonale — beim Bestandsriegel 0,2672 gegen
#: 0,1170 Flächenanteil, mehr als das Doppelte. Der Grund ist rechnerisch und harmlos:
#: Ihre Silhouette ist schmaler, also stellt der Deckungsgrad sie näher heran. Wer nach
#: „viel Bauwerk im Bild" auswählt, bekommt darum **vier Aufrissaufnahmen** — und genau
#: dieses Bild nennt :func:`kamerasatz` selbst „bildlich tot". Die beiden messbaren
#: Kriterien ziehen hier gegeneinander, und das ist die Stelle, an der es entschieden
#: wird statt zufällig auszugehen.
MIN_ZWEITE_FASSADE = 0.0

def _idealer_abstand(anzahl: int) -> float:
    """Der ideale Winkelabstand von ``anzahl`` Standpunkten, in Grad — ``360 / anzahl``.

    Als Rechnung und nicht als feste Zahl, weil ``anzahl`` einstellbar ist: Bei zwei
    Standpunkten sind 180° ideal, bei dreien 120°, bei vieren 90°.
    """
    return 360.0 / max(int(anzahl), 1)


def _winkelabstand(a: float, b: float) -> float:
    """Der kürzere der beiden Wege zwischen zwei Azimuten, in Grad (0…180)."""
    d = abs(float(a) - float(b)) % 360.0
    return min(d, 360.0 - d)


#: Auf so viele Stellen wird verglichen, wenn zwei Standpunktsaetze auf Gleichstand
#: geprüft werden. *Zwei Werte, die sich erst in der dreizehnten Stelle unterscheiden,
#: sind kein Vorsprung, sondern Rundung.*
GLEICHSTAND_STELLEN = 12

#: Wie viele gleichwertige Standpunktsätze der Befund höchstens zeigt.
#:
#: **Warum überhaupt gedeckelt:** Auf einem Würfel erreichen 16 von 56 Kombinationen den
#: Bestwert. Alle sechzehn in einen Befund zu schreiben macht ihn unlesbar — und unlesbar
#: heisst in diesem Projekt: wird nicht gelesen.
#:
#: **Warum die Kürzung ausgewiesen wird** (``gleichwertige_gekuerzt``): Eine stille
#: Kürzung wäre schlimmer als keine Liste. Dann stünde dort eine Auswahl, die vollständig
#: aussieht und keine ist — und der Leser hielte fünf für alle.
GLEICHWERTIGE_HOECHSTENS = 5


def guete_standpunkt(kamera, masse, *, bester_flaechenanteil: float) -> dict:
    """Wie gut ein einzelner Standpunkt ist — als Zahl, mit ihren beiden Hälften.

    **Die eigentliche Frage dieses Moduls, und sie ist messbar zu beantworten.** Gefragt
    ist nicht, welcher Blick gefällt, sondern welche zwei Grössen einen brauchbaren
    Standpunkt von einem unbrauchbaren trennen — und ob sie das überhaupt tun.

    Was **nicht** taugt, und das ist gemessen: ``fuellgrad``. Über alle zwölf Richtungen
    und drei Bauformen liegt er zwischen 0,697 und 0,700. Er ist die *Vorgabe*, die
    :func:`kamerasatz` einhält, und eine eingehaltene Vorgabe kann nichts unterscheiden.
    Wer nach ihm auswählt, wählt in Wahrheit die Reihenfolge der Liste.

    Was taugt, sind zwei Zahlen, die verschiedene Fragen beantworten:

    * ``flaechenanteil`` — **wie viel Bild das Bauwerk wirklich trägt.** Die konvexe Hülle
      der acht Ecken, in Bildfläche. Normiert auf den besten Wert dieses Satzes, weil nur
      der Rang innerhalb einer Szene interessiert; der Absolutwert hängt an Bauform und
      Brennweite.

      **Die Zahlen dazu sind am 01.09.2026 berichtigt worden, und das Urteil mit ihnen.**
      Hier stand «Faktor 2,3 bis 1,9 — sie *kann* also unterscheiden». Beide Werte waren
      mit einem um 24 bis 25 % zu grossen Kameraabstand gemessen; ein grosser Teil der
      Spanne **war der Abstandsfehler**. Nachgemessen (`tools/studie_standpunkte.py`,
      sechs Formen):

      ===============  ========  ==========
      Form             Spanne    Güteklassen
      ===============  ========  ==========
      Würfel           1,07 ×    **1**
      Langriegel       1,17 ×    2
      gedrungen        1,20 ×    2
      Turm / Flachbau  1,33 ×    2
      Riegel           2,25 ×    2
      ===============  ========  ==========

      *Sie kann unterscheiden — aber fast nur bei langgestreckten Grundrissen, und selbst
      dort entscheidet sie den besten Standpunkt in **einer von sechs** Formen. Beim
      Riegel zeigt sie sogar in die andere Richtung: Der Sieger hat 92 % Flächenanteil,
      die Unterlegenen 100 %, und `zweite_fassade` überstimmt sie.*

    **Und die härtere Zahl daneben:** Über acht taugliche Standpunkte kennt diese Güte
    **höchstens zwei verschiedene Werte** — auf einem Würfel nur einen. Eine Hüllbox ist
    symmetrisch; spiegelbildliche Standpunkte sind gleich gut, und davon hat eine Box
    viele. Die Funktion ordnet also nicht acht Dinge, sie teilt sie in zwei Haufen. Wer
    aus ihrer Rangfolge mehr liest, liest etwas, das nicht gemessen ist —
    :func:`standpunkte` meldet den Gleichstand darum ausdrücklich.
    * ``zweite_fassade`` — **ob ein Körper im Bild steht oder ein Aufriss.** Siehe
      :data:`MIN_ZWEITE_FASSADE`: allein nach Fläche gewählt gewinnen die vier Frontalen,
      und das ist die falsche Antwort auf die richtige Rechnung.

    Verrechnet werden sie als **Produkt** und nicht als Summe. Der Unterschied ist nicht
    kosmetisch: Eine Summe liesse sich mit einem sehr guten Wert erkaufen, während der
    andere bei null steht — eine Frontale mit doppeltem Flächenanteil käme durch. Beim
    Produkt ist eine Null eine Null, und das ist genau die gewünschte Aussage: *Ein
    Standpunkt ohne zweite Fassade ist kein guter Standpunkt, so viel Bild er auch füllt.*

    Args:
        kamera: Ein Eintrag aus ``kamerasatz(...)["kameras"]``.
        masse: Die Kantenlängen ``(dx, dy, dz)`` desselben Satzes.
        bester_flaechenanteil: Der grösste ``flaechenanteil`` im Satz, als Bezug.

    Returns:
        dict mit ``guete`` (0…1), ``flaechenanteil``, ``flaeche_norm``,
        ``zweite_fassade``, ``taugt`` und ``grund``.
    """
    flaeche = float(kamera.get("flaechenanteil") or 0.0)
    bezug = float(bester_flaechenanteil)
    norm = (flaeche / bezug) if bezug > 0.0 else 0.0
    zweite = zweite_fassade(masse, float(kamera["azimut_grad"]))

    gruende = []
    if not kamera.get("vollstaendig", True):
        # Ausschluss und kein Abzug: Ein Standpunkt, an dem der Eckentest nicht aufgeht,
        # zeigt das Bauwerk angeschnitten. Das ist kein schlechteres Bild derselben Art,
        # sondern ein anderes.
        gruende.append("Der Eckentest geht nicht auf — das Bauwerk ist angeschnitten.")
    if kamera.get("shift_ueber_grenze"):
        gruende.append(
            f"Der Shift von {float(kamera.get('shift_mm') or 0.0):.1f} mm liegt über "
            f"{MAX_SHIFT_MM:.0f} mm; ein wirkliches Shift-Objektiv kann das nicht.")
    if zweite <= MIN_ZWEITE_FASSADE:
        gruende.append(
            "Nur eine Fassade im Bild — eine Aufrissaufnahme, kein Körper. Sie füllt "
            "gemessen MEHR Bild als jede Diagonale und ist trotzdem der andere "
            "Bildtyp (siehe MIN_ZWEITE_FASSADE).")

    taugt = not gruende
    return {
        "kuerzel": kamera.get("kuerzel"),
        "guete": (norm * zweite) if taugt else 0.0,
        "flaechenanteil": flaeche,
        "flaeche_norm": norm,
        "zweite_fassade": zweite,
        "taugt": taugt,
        "grund": " ".join(gruende),
    }


def standpunkte(bbox, *, anzahl: int = STANDPUNKTE_ANZAHL,
                bauwerk_bbox=None, **kamerasatz_argumente) -> dict:
    """Aus den zwölf gerechneten Richtungen die ``anzahl`` besten **auswählen**.

    **Die Lücke, die dieses Projekt auf beiden Seiten hatte.** ``kamerasatz`` kann zwölf
    Richtungen und lässt über ``kuerzel`` eine Auswahl zu — es fehlte die *Wahl*. Wer
    ``kuerzel`` nicht setzt, bekommt zwölf; wer es setzt, hat selbst entschieden. Auf der
    Nachbarseite (``kamera.ts``) stehen zwei bis drei Standpunkte fest im Quelltext, ohne
    dass eine Zahl sie begründet.

    Woran die Auswahl einen guten Standpunkt erkennt, steht bei :func:`guete_standpunkt`
    — kurz: **so viel Bauwerk wie möglich, aber nur wo zwei Fassaden stehen.** Was hier
    dazukommt, ist die Frage, die sich erst bei mehreren stellt:

    **Drei gute Standpunkte sind nicht dasselbe wie ein guter Standpunkt, dreimal.**
    Die vier besten Einzelwerte des Bestandsriegels liegen auf ``nNE``, ``sSE``, ``sSW``,
    ``nNW`` und sind bis auf vier Nachkommastellen gleich; wer schlicht die drei besten
    nimmt, bekommt drei Blicke, von denen zwei 70° auseinanderliegen und einer die
    Rückseite gar nicht zeigt. Darum wird nicht nach Einzelwerten sortiert, sondern über
    **alle Kombinationen** gerechnet: Bei zwölf Kandidaten und drei Plätzen sind das 220
    Fälle — vollständig aufzählbar, also wird nichts geschätzt.

    Bewertet wird eine Kombination als ``mittel(güte) · streuung``:

    * ``mittel`` ist das **geometrische** Mittel. Es bestraft einen schwachen Standpunkt
      stärker als das arithmetische — zwei sehr gute und ein untauglicher sollen nicht
      dasselbe ergeben wie drei ordentliche.
    * ``streuung`` ist der **kleinste** paarweise Winkelabstand, geteilt durch den idealen
      (``360/anzahl``, bei drei Standpunkten 120°). Der kleinste und nicht der mittlere:
      Zwei Kameras, die nebeneinanderstehen, sind ein Standpunkt — und ein Mittelwert
      würde das mit einem weit entfernten dritten verrechnen.

    **Das Verhältnis der beiden Faktoren ist eine Setzung** (gleiches Gewicht, als
    Produkt) und keine Messung. Es steht hier, damit man es ändern kann, ohne es zu
    suchen. Gemessen ist die *Wirkung*: Am Bestandsriegel wählt die Rechnung ohne den
    Streuungsfaktor drei Richtungen mit 70° kleinstem Abstand, mit ihm 90°.

    Args:
        bbox: Wie bei :func:`kamerasatz` — **die Box, nach der gerahmt wird.** Für die
            Bauwerksbox statt der Szenenbox siehe :mod:`aiimaging.glbbox`.
        anzahl: Wie viele Standpunkte. Vorgabe :data:`STANDPUNKTE_ANZAHL`.
        bauwerk_bbox: Die Box der gebauten Substanz, falls ``bbox`` die Szene ist. Nur
            zum **Prüfen**: :func:`rahmungsverhaeltnis` sagt dann, ob die Rahmung
            überhaupt ein Bild zulässt, und das Urteil steht im Ergebnis. Es wird nicht
            heimlich umgerahmt — wer die Bauwerksbox rahmen will, übergibt sie als ``bbox``.
        **kamerasatz_argumente: Alles Weitere geht unverändert an :func:`kamerasatz`
            (``brennweite_mm``, ``deckungsgrad``, ``gelaende_z`` …). ``kuerzel`` ist hier
            nicht zulässig — es wäre die Auswahl, die diese Funktion treffen soll.

    Returns:
        dict mit ``standpunkte`` (die gewählten Kameras, jede mit ihrem ``guete``-Block
        und einer ``wahl_begruendung``), ``kandidaten`` (alle bewerteten, auch die
        ausgeschiedenen), ``verworfen``, ``streuung_grad``, ``rahmung``, ``satz`` (der
        ganze Kamerasatz, damit nichts zweimal gerechnet werden muss) und ``warnungen``.

        ``standpunkte`` kann **kürzer als ``anzahl``** sein. Das ist ein Befund und kein
        Fehler: Es heisst, dass nicht genug Richtungen die Prüfungen bestehen — und drei
        Plätze mit untauglichen Blicken zu füllen wäre die schlechtere Antwort.

    Raises:
        ValueError: ``anzahl`` ist kleiner als 1, oder ``kuerzel`` wurde übergeben.
    """
    if "kuerzel" in kamerasatz_argumente:
        raise ValueError(
            "standpunkte() nimmt kein 'kuerzel'. Die Auswahl ist der Zweck dieser "
            "Funktion — wer sie mitgibt, will kamerasatz(kuerzel=...) und nicht diese hier.")
    if isinstance(anzahl, bool) or not isinstance(anzahl, int) or anzahl < 1:
        raise ValueError(f"anzahl muss eine ganze Zahl ab 1 sein, war: {anzahl!r}")

    satz = kamerasatz(bbox, **kamerasatz_argumente)
    masse = satz["masse_m"]
    alle = satz["kameras"]
    warnungen = list(satz["warnungen"])

    # Die Rahmungsfrage VOR der Auswahl, nicht danach: Wenn das Bauwerk in dieser Rahmung
    # ohnehin zu klein im Bild steht, ist die beste der zwölf Richtungen immer noch zu
    # weit weg. Die Auswahl wird trotzdem getroffen — sie ist dann die beste von zwölf
    # schlechten, und das Urteil steht daneben statt an ihrer Stelle.
    rahmung = rahmungsverhaeltnis(
        bbox, bauwerk_bbox,
        deckungsgrad=kamerasatz_argumente.get("deckungsgrad", DECKUNGSGRAD),
        gemessener_fuellgrad=(max((float(k["fuellgrad"]) for k in alle), default=None)))
    if rahmung["abbruch"]:
        warnungen.insert(0, rahmung["abbruch_grund"])
    elif rahmung["traegt"] is None:
        warnungen.append(
            "Ohne 'bauwerk_bbox' ist NICHT FESTSTELLBAR, ob die Rahmung das Bauwerk "
            "gross genug zeigt — nur, dass sie die uebergebene Box gross genug zeigt. "
            "Auf einer Gelaendeplatte sind das zwei verschiedene Aussagen "
            "(aiimaging.glbbox liefert die Bauwerksbox in rund 0,1 s).")

    bester = max((float(k.get("flaechenanteil") or 0.0) for k in alle), default=0.0)
    bewertet = [guete_standpunkt(k, masse, bester_flaechenanteil=bester) for k in alle]
    nach_kuerzel = {b["kuerzel"]: b for b in bewertet}
    tauglich = [k for k in alle if nach_kuerzel[k["kuerzel"]]["taugt"]]
    verworfen = tuple((b["kuerzel"], b["grund"]) for b in bewertet if not b["taugt"])

    ergebnis = {"standpunkte": [], "kandidaten": tuple(bewertet), "verworfen": verworfen,
                "streuung_grad": None, "wert": None, "rahmung": rahmung, "satz": satz,
                "anzahl_gewuenscht": int(anzahl), "warnungen": ()}

    if not tauglich:
        warnungen.append(
            f"Keine der {len(alle)} gerechneten Richtungen besteht die Pruefungen; es "
            f"wird KEIN Standpunkt vorgeschlagen. Die Gruende stehen je Richtung in "
            f"'verworfen'. Ein Vorschlag aus lauter untauglichen Blicken waere schlechter "
            f"als keiner.")
        ergebnis["warnungen"] = tuple(warnungen)
        return ergebnis

    if len(tauglich) < anzahl:
        warnungen.append(
            f"Nur {len(tauglich)} von {len(alle)} Richtungen bestehen die Pruefungen, "
            f"gefragt waren {anzahl}. Es kommen alle tauglichen zurueck — die Liste ist "
            f"kuerzer, weil die Auswahl kleiner ist, nicht weil etwas fehlt.")

    ziel = min(int(anzahl), len(tauglich))
    ideal = _idealer_abstand(ziel)

    def bewerte(gruppe):
        guete = [nach_kuerzel[k["kuerzel"]]["guete"] for k in gruppe]
        mittel = math.prod(guete) ** (1.0 / len(guete))
        if len(gruppe) < 2:
            return mittel, None
        eng = min(_winkelabstand(a["azimut_grad"], b["azimut_grad"])
                  for a, b in itertools.combinations(gruppe, 2))
        return mittel * min(eng / ideal, 1.0), eng

    # Vollstaendige Aufzaehlung. Bei zwoelf Richtungen und drei Plaetzen sind es 220
    # Kombinationen; selbst bei sechs Plaetzen waeren es 924. Ein gieriges Verfahren
    # waere schneller und koennte danebenliegen — hier ist Genauigkeit gratis.
    # Reihenfolge von `itertools.combinations` folgt RICHTUNGSFOLGE, damit ein
    # Gleichstand IMMER gleich aufgeloest wird und nicht nach Laune der Sortierung.
    # UND ES WIRD GEZAEHLT, WIE VIELE DENSELBEN WERT ERREICHEN.
    #
    # Gemessen am 01.09.2026: Auf einem Wuerfel erreichen **16 von 56** Kombinationen den
    # Hoechstwert, auf den uebrigen Formen 4 bis 8. Das ist kein Fehler — eine Huellbox
    # ist symmetrisch, und spiegelbildliche Standpunkte SIND gleich gut. Aber die
    # Begruendung unten liest sich wie DIE Antwort, und sie ist eine von vielen.
    #
    # *Genau diesen Vorwurf macht `guete_standpunkt` dem Fuellgrad — «wer nach ihm
    # auswaehlt, waehlt in Wahrheit die Reihenfolge der Liste». Eine Ebene hoeher galt er
    # fuer die Auswahl selbst, und niemand sagte es.*
    #
    # Gezaehlt wird auf `GLEICHSTAND_STELLEN` Stellen: Zwei Werte, die sich erst in der
    # dreizehnten unterscheiden, sind kein Vorsprung, sondern Rundung.
    beste, bester_wert, beste_streuung = None, -1.0, None
    werte: list[float] = []
    # DIE KOMBINATIONEN WERDEN MITGEFUEHRT UND NICHT NUR GEZAEHLT — Owner-Entscheid vom
    # 07.09.2026 zu «Entscheidung A».
    #
    # Bis dahin bekam der Betreiber die ZAHL der gleichwertigen Saetze und trotzdem nur
    # einen Vorschlag. Das ist die unbequemste Form von Auskunft: Sie sagt, dass die
    # Antwort eine von acht ist, und nennt die anderen sieben nicht.
    #
    # Der Anlass ist eine Messung, die eine Vermutung widerlegt hat. Die Empfehlung
    # lautete: nichts aendern, bis ein echtes Gebaeude gemessen ist — ein Bau mit Vor-
    # und Ruecksprüngen habe mehr Silhouettenklassen, dann ordne die Guete von selbst.
    # Am 06.09.2026 kam die Messung an einer echten KosmoOrbit-glb zurueck, einem
    # 9-geschossigen Bau mit 10625 Netzen: **8 von 56** Kombinationen teilen sich den
    # Bestwert — wie an den Quadern.
    #
    # *Also ordnet die Guete hier nicht, und sie wird es auch nicht.* Dann ist das
    # Ehrliche, die gleichwertigen Saetze auszuweisen, statt eine Rangfolge
    # vorzutaeuschen — derselbe Vorwurf, den `guete_standpunkt` dem Fuellgrad macht.
    # VERGLICHEN WIRD DER GERUNDETE WERT, und das ist eine Berichtigung vom 07.09.2026.
    #
    # Hier stand `if wert > bester_wert` — der ROHE Wert. Damit entschied bei einem
    # Gleichstand die dreizehnte Nachkommastelle, welcher Satz gewaehlt wird. Genau das
    # nennt der Kommentar oben zwei Absaetze weiter «Rundung, kein Vorsprung», und die
    # Zeile darueber verspricht, ein Gleichstand werde «IMMER gleich aufgeloest und nicht
    # nach Laune der Sortierung».
    #
    # *Beides stand da, und keines von beidem stimmte.* Aufgefallen ist es erst, als die
    # gleichwertigen Saetze ausgegeben wurden: Der gewaehlte stand an zweiter Stelle.
    # Solange nur eine ZAHL herauskam, war der Fehler unsichtbar.
    #
    # Jetzt gewinnt der erste in der Aufzaehlung — und die folgt RICHTUNGSFOLGE.
    alle_gruppen: list[tuple] = []
    for gruppe in itertools.combinations(tauglich, ziel):
        wert, eng = bewerte(gruppe)
        gerundet = round(wert, GLEICHSTAND_STELLEN)
        werte.append(gerundet)
        alle_gruppen.append((gerundet, gruppe, eng))
        if gerundet > round(bester_wert, GLEICHSTAND_STELLEN):
            beste, bester_wert, beste_streuung = gruppe, wert, eng

    n_gleichstand = werte.count(round(bester_wert, GLEICHSTAND_STELLEN)) if werte else 0

    gewaehlt = []
    for k in beste:
        eintrag = dict(k)
        g = nach_kuerzel[k["kuerzel"]]
        eintrag["guete"] = g
        eintrag["wahl_begruendung"] = (
            f"{g['flaeche_norm']:.0%} des besten Flaechenanteils dieses Satzes "
            f"({g['flaechenanteil']:.4f}), zweite Fassade {g['zweite_fassade']:.0%} der "
            f"ersten — Guete {g['guete']:.4f}."
            + (f" Kleinster Winkelabstand im Satz: {beste_streuung:.0f}° "
               f"(ideal {ideal:.0f}°)." if beste_streuung is not None else "")
            # DIE BEGRUENDUNG SAGT SELBST, DASS SIE EINE VON MEHREREN IST. Sie las sich
            # bis zum 07.09.2026 wie DIE Antwort — und «8 von 56» stand nur in einer
            # Warnung daneben, die ein Leser der Begruendung nicht sehen muss.
            + (f" EINE VON {n_gleichstand} GLEICHWERTIGEN — siehe `gleichwertige`."
               if n_gleichstand > 1 else ""))
        gewaehlt.append(eintrag)

    if n_gleichstand > 1:
        warnungen.append(
            f"GLEICHSTAND: {n_gleichstand} von {len(werte)} Kombinationen erreichen "
            f"denselben Wert {bester_wert:.4f}. Die gewaehlte ist EINE davon, "
            f"aufgeloest nach RICHTUNGSFOLGE — nicht die beste. Der Grund ist die "
            f"Symmetrie der Huellbox: Spiegelbildliche Standpunkte sind gleich gut, und "
            f"eine Box hat davon viele. Wer hier eine Rangfolge liest, liest eine, die "
            f"nicht gemessen ist.")

    # DIE GLEICHWERTIGEN SAETZE ZUR AUSWAHL, in der Reihenfolge, in der sie entstehen —
    # also nach RICHTUNGSFOLGE, damit sie sich zwischen zwei Laeufen nicht vertauschen.
    # Der erste Eintrag IST der gewaehlte; das bleibt so, damit nichts umspringt.
    spitze = round(bester_wert, GLEICHSTAND_STELLEN)
    gewaehlte_kuerzel = tuple(k["kuerzel"] for k in beste)
    gleichwertige = tuple(
        {"kuerzel": tuple(k["kuerzel"] for k in gruppe),
         "streuung_grad": eng,
         "gewaehlt": tuple(k["kuerzel"] for k in gruppe) == gewaehlte_kuerzel}
        for wert, gruppe, eng in alle_gruppen if wert == spitze)

    # GEDECKELT, UND DIE DECKELUNG STEHT DANEBEN. Auf einem Wuerfel sind es 16 Saetze;
    # sie alle in einen Befund zu schreiben, macht ihn unlesbar, und unlesbar heisst:
    # wird nicht gelesen. *Eine stille Kuerzung waere schlimmer als keine Liste* — dann
    # stuende dort eine Auswahl, die vollstaendig aussieht und keine ist.
    gezeigt = gleichwertige[:GLEICHWERTIGE_HOECHSTENS]
    ergebnis["standpunkte"] = gewaehlt
    ergebnis["streuung_grad"] = beste_streuung
    ergebnis["wert"] = bester_wert
    ergebnis["n_gleichstand"] = n_gleichstand
    ergebnis["n_kombinationen"] = len(werte)
    ergebnis["gleichwertige"] = gezeigt
    ergebnis["gleichwertige_gekuerzt"] = len(gleichwertige) - len(gezeigt)
    ergebnis["warnungen"] = tuple(warnungen)
    return ergebnis


# --------------------------------------------------------------------------------------
# Situationsmodell, Vogelschau und Sichtweite (24.10.2026, Demo 29.10.2026)
# --------------------------------------------------------------------------------------
#
# ANLASS (Ergebnis auf-20261024-354): Das Wettbewerbsmodell des Owners ist kein Haus, sondern
# eine ganze Anlage — rund 577 x 500 x 26 m, 111 Platten, kein Dach. Die Auto-Kamera sSE stand
# 1,70 m ueber der Huellbox-Unterkante und sah die Anlage als duennes Band am Horizont; kein
# Hauptgebaeude, kein Gelaende als Flaeche. Die ganze Kette war an einem Haus von rund 15 m
# eingestellt. Eine Augenhoehe ist fuer ein Haus die richtige Frage, fuer eine Anlage von
# einem halben Kilometer nicht: Dort zeigt erst ein erhoehter Blick, was wo steht.

#: Ab welcher Grundrissbreite (laengere Kante der Bauwerksbox) ein Modell als
#: **Situationsmodell** gilt. GESETZT: das Demohaus hat rund 15 m, die lange Halle 120 m —
#: die zweite Bedingung (:data:`SITUATION_TIEFE_M`) haelt die Halle draussen.
SITUATION_BREITE_M = 80.0
#: ... und die kuerzere Kante mindestens so viel. Ohne sie waere jede lange, flache Halle
#: (120 x 30 x 12 m) ein Situationsmodell — fuer sie gilt aber der Ausschnitt in Augenhoehe
#: (Entscheid 75), nicht die Vogelschau.
SITUATION_TIEFE_M = 40.0
#: ... und die Hoehe hoechstens dieser Anteil der Breite (flach). Ein Hochhaus von 90 m
#: Grundriss und 60 m Hoehe bleibt ein Haus.
SITUATION_FLACHHEIT = 0.15
#: Die Hoehe der Vogelschau ueber dem Horizont, in Grad, wenn die Auto-Kameras sie stellen.
#: 40 Grad liegen in der Mitte der bestellten 35 bis 45 Grad: steil genug, dass die Bauten
#: nicht hintereinander verschwinden, flach genug, dass Fassaden noch als Flaechen lesbar sind.
VOGELSCHAU_GRAD = 40.0
#: Ab diesem Hoehenwinkel ist die Vogelschau eine **Draufsicht** (Plan). Genau 90 Grad wird
#: nicht gestellt: Senkrecht nach unten ist «oben» im Bild unbestimmt, und Blenders
#: Ausrichtung (`to_track_quat`) waehlt dann irgendeine. Bei 89 Grad zeigt «oben» im Bild
#: von der Kamera weg — fuer eine Kamera im Sueden also nach Norden.
DRAUFSICHT_GRAD = 89.0
#: Das Kuerzel einer Vogelschau-Kamera beginnt so (``vogelschau-sSE``) — daran erkennt der
#: Abholer, dass hier mit Absicht von oben geschaut wird.
VOGELSCHAU_VORSATZ = "vogelschau-"


def ist_situationsmodell(bbox, *, breite_m: float = SITUATION_BREITE_M,
                         tiefe_m: float = SITUATION_TIEFE_M,
                         flachheit: float = SITUATION_FLACHHEIT) -> dict:
    """Ist das ein **Situationsmodell** (eine Anlage) statt eines Hauses? — mit Satz.

    Die Regel (alle drei): die längere Grundrisskante über ``breite_m``, die kürzere über
    ``tiefe_m``, die Höhe höchstens ``flachheit`` mal die längere Kante. Gemeint ist die
    Box der **Bauteile** (ohne Gelände), wo es eine gibt: Ein Haus auf einer grossen
    Geländeplatte ist kein Situationsmodell.

    Returns:
        ``{ja, breite_m, tiefe_m, hoehe_m, flachheit, grund}``. ``ja`` ist ``None``, wenn die
        Box nicht lesbar ist — nicht ``False``.
    """
    gelesen = _lies_bbox(bbox)
    if gelesen is None:
        return {"ja": None, "breite_m": None, "tiefe_m": None, "hoehe_m": None,
                "flachheit": None, "grund": "Keine lesbare Huellbox — NICHT BEURTEILT."}
    lo, hi = gelesen
    dx, dy, dz = (abs(hi[i] - lo[i]) for i in range(3))
    breite, tiefe = max(dx, dy), min(dx, dy)
    verh = (dz / breite) if breite > 0 else float("inf")
    ja = breite > breite_m and tiefe > tiefe_m and verh <= flachheit
    masse = f"{breite:.0f} x {tiefe:.0f} x {dz:.0f} m"
    if ja:
        grund = (f"SITUATIONSMODELL ({masse}, Hoehe {verh:.0%} der Breite): eine Anlage, "
                 f"kein einzelnes Haus — in Augenhoehe nur ein Band am Horizont. Die "
                 f"Auto-Kameras schauen darum aus der Vogelschau.")
    else:
        grund = (f"Kein Situationsmodell ({masse}): Regel Breite > {breite_m:.0f} m, Tiefe > "
                 f"{tiefe_m:.0f} m und Hoehe <= {flachheit:.0%} der Breite.")
    return {"ja": bool(ja), "breite_m": breite, "tiefe_m": tiefe, "hoehe_m": dz,
            "flachheit": verh, "grund": grund}


def _vogel_basis(azimut_grad: float, hoehe_grad: float):
    """``(nach_kamera, rechts, oben, vorwaerts)`` — Einheitsvektoren, Z oben, Nord +Y.

    ``nach_kamera`` zeigt vom Ziel zur Kamera. ``rechts`` liegt immer waagrecht und hängt
    nur am Azimut — darum bleibt die Basis auch bei einer Draufsicht bestimmt.
    """
    az, e = math.radians(azimut_grad), math.radians(hoehe_grad)
    nach_kamera = (math.sin(az) * math.cos(e), math.cos(az) * math.cos(e), math.sin(e))
    vorwaerts = _mal(nach_kamera, -1.0)
    rechts = (-math.cos(az), math.sin(az), 0.0)
    oben = _kreuz(rechts, vorwaerts)
    return nach_kamera, rechts, oben, vorwaerts


def vogelschau(bbox, *, kuerzel: str = "sSE", hoehe_grad: float = VOGELSCHAU_GRAD,
               brennweite_mm: float = BRENNWEITE_MM, seitenverhaeltnis: float = 16 / 10,
               bias_grad: float = BIAS_GRAD, bildrand: float = BILDRAND) -> dict:
    """Eine erhöhte Schrägansicht (Vogelschau) auf die ganze Box — mit Begründung.

    Das Ziel ist die **Mitte der Box** (gemeint: der Bauteile, nicht des Geländes). Der
    Abstand ist der kleinste, bei dem **alle acht Ecken** im Bild liegen, und zwar mit
    ``bildrand`` als Anteil des halben Bildwinkels — waagrecht mit dem horizontalen, senkrecht
    mit dem vertikalen Bildwinkel des Seitenverhältnisses (wie C181). Die Rechnung ist
    geschlossen, nicht iterativ: Für eine Ecke ``p`` (relativ zum Ziel) gilt
    ``abstand >= |p·rechts| / tan(hfov/2) + p·nach_kamera`` und dasselbe senkrecht.

    Args:
        bbox: ``[[xmin,ymin,zmin],[xmax,ymax,zmax]]`` in Metern, Z oben.
        kuerzel: eine Richtung aus :data:`RICHTUNGEN` — wo die Kamera steht.
        hoehe_grad: Höhenwinkel über dem Horizont, 5 bis :data:`DRAUFSICHT_GRAD`.

    Returns:
        ``{kuerzel, richtung, auge, blick_auf, abstand_m, hoehe_grad, azimut_grad,
        brennweite_mm, seitenverhaeltnis, fuellgrad, kamerahoehe_m, draufsicht, begruendung}``
        — ``kuerzel`` ist ``vogelschau-<richtung>`` (bzw. ``draufsicht-<richtung>``).

    Raises:
        ValueError: Box unbrauchbar, Richtung unbekannt, Höhenwinkel ausserhalb.
    """
    gelesen = _lies_bbox(bbox)
    if gelesen is None:
        raise ValueError(f"bbox unbrauchbar: {bbox!r}")
    if kuerzel not in RICHTUNGEN:
        raise ValueError(f"Unbekannte Richtung {kuerzel!r}. Bekannt: {', '.join(RICHTUNGSFOLGE)}.")
    if (isinstance(hoehe_grad, bool) or not isinstance(hoehe_grad, (int, float))
            or not math.isfinite(hoehe_grad) or not 5.0 <= float(hoehe_grad) <= DRAUFSICHT_GRAD):
        raise ValueError(f"hoehe_grad muss zwischen 5 und {DRAUFSICHT_GRAD:g} Grad liegen, "
                         f"war {hoehe_grad!r}. Genau 90 Grad ist oben im Bild unbestimmt.")
    if not 0.1 <= float(bildrand) <= 1.0:
        raise ValueError(f"bildrand muss zwischen 0.1 und 1 liegen, war {bildrand!r}.")
    lo, hi = gelesen
    mitte = tuple((lo[i] + hi[i]) / 2.0 for i in range(3))
    azimut = richtungen(bias_grad)[kuerzel]
    hfov, vfov = bildwinkel(brennweite_mm, seitenverhaeltnis=seitenverhaeltnis)
    th, tv = math.tan(hfov / 2.0) * bildrand, math.tan(vfov / 2.0) * bildrand
    nach_kamera, rechts, oben, _ = _vogel_basis(azimut, float(hoehe_grad))
    abstand = 0.0
    for ecke in itertools.product(*((lo[i], hi[i]) for i in range(3))):
        p = _minus(ecke, mitte)
        tief = _punkt(p, nach_kamera)
        abstand = max(abstand, abs(_punkt(p, rechts)) / th + tief,
                      abs(_punkt(p, oben)) / tv + tief)
    # Nie in der Box: wenigstens die halbe Diagonale dazu (eine flache Box von oben).
    diagonale = _laenge(_minus(hi, lo))
    abstand = max(abstand, diagonale / 2.0 + MIN_TIEFE_M)
    auge = _plus(mitte, _mal(nach_kamera, abstand))
    # Wie viel der Bildbreite die Box tatsaechlich einnimmt (gemessen am Ergebnis).
    breite = 0.0
    for ecke in itertools.product(*((lo[i], hi[i]) for i in range(3))):
        p = _minus(ecke, mitte)
        tiefe = abstand - _punkt(p, nach_kamera)
        breite = max(breite, abs(_punkt(p, rechts)) / tiefe / math.tan(hfov / 2.0))
    draufsicht = float(hoehe_grad) >= DRAUFSICHT_GRAD
    name = ("draufsicht-" if draufsicht else VOGELSCHAU_VORSATZ) + kuerzel
    art = "DRAUFSICHT (Plan, Norden oben)" if draufsicht and kuerzel == "s" else (
        "DRAUFSICHT" if draufsicht else "VOGELSCHAU")
    return {
        "kuerzel": name, "richtung": kuerzel,
        "auge": [round(v, 4) for v in auge], "blick_auf": [round(v, 4) for v in mitte],
        "abstand_m": round(abstand, 3), "hoehe_grad": float(hoehe_grad),
        "azimut_grad": azimut, "brennweite_mm": float(brennweite_mm),
        "seitenverhaeltnis": float(seitenverhaeltnis), "fuellgrad": round(breite, 4),
        "kamerahoehe_m": round(auge[2] - min(lo[2], hi[2]), 3), "draufsicht": draufsicht,
        "begruendung": (f"{art} aus {kuerzel}, {float(hoehe_grad):.0f} Grad ueber dem "
                        f"Horizont, {abstand:.0f} m vom Mittelpunkt der Bauteile: alle Ecken "
                        f"im Bild mit Rand {bildrand:.0%}. Mit Absicht von oben — keine "
                        f"Augenhoehe, kein Fehler."),
    }


def vogelschau_aus_box(bbox, richtungen_kuerzel, *, hoehe_grad: float = VOGELSCHAU_GRAD,
                       brennweite_mm: float = BRENNWEITE_MM,
                       seitenverhaeltnis: float = 16 / 10) -> dict:
    """Für die Auto-Kameras: **Situationsmodell?** — dann je Richtung eine Vogelschau.

    Returns:
        ``{situation, kameras}`` — ``situation`` aus :func:`ist_situationsmodell`,
        ``kameras`` eine Liste aus :func:`vogelschau` (leer, wenn es kein Situationsmodell ist).
    """
    situation = ist_situationsmodell(bbox)
    if not situation["ja"]:
        return {"situation": situation, "kameras": []}
    return {"situation": situation,
            "kameras": [vogelschau(bbox, kuerzel=k, hoehe_grad=hoehe_grad,
                                   brennweite_mm=brennweite_mm,
                                   seitenverhaeltnis=seitenverhaeltnis)
                        for k in richtungen_kuerzel]}


def ist_vogelschau(kuerzel) -> bool:
    """Trägt dieses Kamerakürzel eine Vogelschau oder Draufsicht?"""
    return isinstance(kuerzel, str) and (kuerzel.startswith(VOGELSCHAU_VORSATZ)
                                         or kuerzel.startswith("draufsicht-"))


#: Die Sichtweite (``clip_end``) liegt so viel hinter der weitesten Ecke der Szene. Die Luft
#: ist fuer das, was nach der Messung der Box noch dazukommt (Umfeld am Rand).
SICHTWEITE_LUFT = 1.25
SICHTWEITE_ZUSATZ_M = 10.0


def sichtweite(bbox, auge, *, clip_start_m: float = 0.1,
               clip_end_vorher_m: float | None = None) -> dict:
    """Wie weit die Kamera sehen muss, damit nichts der Szene abgeschnitten wird.

    **Anlass:** Die Blender-Kamera wurde ohne Sichtweite angelegt (``cameras.new``); es galt
    Blenders Vorgabe. Alles hinter ihr fehlt im Bild und in der Tiefenkarte — still, ohne
    Fehler. Für ein Haus von 15 m war das nie eine Frage; für eine Anlage von 500 m aus der
    Vogelschau steht die ferne Ecke weit über einen Kilometer weg.

    Die Sichtweite wird nur **verlängert**, nie gekürzt (``clip_end_vorher_m`` ist die
    Untergrenze): Ein Haus rendert damit genau wie bisher.

    Returns:
        ``{clip_start_m, clip_end_m, clip_end_vorher_m, weiteste_m, naechste_m, verlaengert,
        nah_abgeschnitten, grund}``.
    """
    gelesen = _lies_bbox(bbox)
    try:
        a = tuple(float(v) for v in auge)
        if len(a) != 3 or not all(math.isfinite(v) for v in a):
            raise ValueError
    except (TypeError, ValueError):
        a = None
    if gelesen is None or a is None:
        return {"clip_start_m": clip_start_m, "clip_end_m": clip_end_vorher_m,
                "clip_end_vorher_m": clip_end_vorher_m, "weiteste_m": None,
                "naechste_m": None, "verlaengert": False, "nah_abgeschnitten": None,
                "grund": "Box oder Standpunkt nicht lesbar — Sichtweite NICHT GEPRUEFT."}
    lo, hi = gelesen
    weiteste = max(_laenge(_minus(e, a))
                   for e in itertools.product(*((lo[i], hi[i]) for i in range(3))))
    naechste = _laenge(tuple(max(lo[i] - a[i], 0.0, a[i] - hi[i]) for i in range(3)))
    noetig = weiteste * SICHTWEITE_LUFT + SICHTWEITE_ZUSATZ_M
    vorher = float(clip_end_vorher_m) if clip_end_vorher_m is not None else 0.0
    ende = max(noetig, vorher)
    verlaengert = ende > vorher
    nah = naechste < clip_start_m and naechste > 0.0
    grund = (f"Sichtweite {clip_start_m:g} bis {ende:.0f} m; die weiteste Ecke der Szene liegt "
             f"{weiteste:.0f} m vom Standpunkt"
             + (f" — VERLAENGERT von {vorher:.0f} m, sonst waere die Szene hinten "
                f"abgeschnitten" if verlaengert and vorher and weiteste > vorher else
                " — verlaengert" if verlaengert else "")
             + ".")
    return {"clip_start_m": float(clip_start_m), "clip_end_m": round(ende, 3),
            "clip_end_vorher_m": clip_end_vorher_m, "weiteste_m": round(weiteste, 3),
            "naechste_m": round(naechste, 3), "verlaengert": bool(verlaengert),
            "haette_abgeschnitten": bool(clip_end_vorher_m is not None and weiteste > vorher),
            "nah_abgeschnitten": bool(nah), "grund": grund}


#: Das Raster über der Draufsicht: Spalten A–D (links nach rechts), Zeilen 1–4 (oben nach unten).
RASTER_SPALTEN = "ABCD"
RASTER_ZEILEN = 4


def bodenpunkt_aus_bild(auge, blick_auf, u: float, v: float, *, boden_z: float,
                        brennweite_mm: float = BRENNWEITE_MM,
                        seitenverhaeltnis: float = 16 / 10):
    """Bildpunkt ``(u, v)`` (0..1, ``v`` von oben) → Punkt auf der Ebene ``z = boden_z``.

    Dieselbe Lochkamera wie in Blender (Sensor waagrecht 36 mm, gekippt, ohne Shift).
    ``None``, wenn der Strahl die Ebene nicht vor der Kamera trifft.
    """
    vorwaerts = _normiert(_minus(blick_auf, auge))
    rechts = _kreuz(vorwaerts, (0.0, 0.0, 1.0))
    if _laenge(rechts) < 1e-9:
        return None
    rechts = _normiert(rechts)
    oben = _kreuz(rechts, vorwaerts)
    hfov, vfov = bildwinkel(brennweite_mm, seitenverhaeltnis=seitenverhaeltnis)
    x = (2.0 * float(u) - 1.0) * math.tan(hfov / 2.0)
    y = (1.0 - 2.0 * float(v)) * math.tan(vfov / 2.0)
    strahl = _plus(_plus(vorwaerts, _mal(rechts, x)), _mal(oben, y))
    if abs(strahl[2]) < 1e-12:
        return None
    t = (float(boden_z) - float(auge[2])) / strahl[2]
    if t <= 0:
        return None
    return tuple(float(auge[i]) + t * strahl[i] for i in range(3))


def _rasterzelle_lesen(text: str, ganz: str) -> tuple[int, int]:
    """``"B3"`` → (Spalte, Zeile) ab 0; sonst ValueError mit dem ganzen Wunsch im Satz."""
    if (len(text) != 2 or text[0] not in RASTER_SPALTEN
            or not text[1].isdigit() or not 1 <= int(text[1]) <= RASTER_ZEILEN):
        raise ValueError(f"Rasterzelle {ganz!r} unbekannt — erwartet A1 bis "
                         f"{RASTER_SPALTEN[-1]}{RASTER_ZEILEN} oder ein Gebiet wie B2:C3.")
    return RASTER_SPALTEN.index(text[0]), int(text[1]) - 1


def rasterzelle_bereich(zelle: str, auge, blick_auf, *, boden_z: float, hoehe_m: float,
                        brennweite_mm: float = BRENNWEITE_MM,
                        seitenverhaeltnis: float = 16 / 10) -> list:
    """Eine Zelle des Rasters über der Draufsicht (``"B3"``) oder ein Gebiet (``"B2:C3"``) → Box am Boden.

    Gedacht für den Klick des Owners auf die Draufsicht (Auftrag 356): Die vier Ecken der Zelle
    bzw. des Gebiets werden auf die Ebene ``z = boden_z`` zurückgeworfen; die Box reicht von
    dort ``hoehe_m`` nach oben. Danach stellt :func:`vogelschau` auf genau diese Box. Ein Gebiet
    gibt es, weil der Owner in 356 keine Zelle wählte, sondern den Kreuzpunkt B2/B3/C2/C3 —
    er denkt in Gebieten, nicht in Zellen; die zwei Ecken dürfen in beliebiger Reihenfolge stehen.

    Raises:
        ValueError: Zelle unbekannt, oder eine Ecke trifft den Boden nicht.
    """
    ganz = str(zelle or "").strip().upper()
    teile = ganz.split(":")
    if len(teile) not in (1, 2):
        raise ValueError(f"Rasterzelle {zelle!r} unbekannt — erwartet A1 bis "
                         f"{RASTER_SPALTEN[-1]}{RASTER_ZEILEN} oder ein Gebiet wie B2:C3.")
    ecken = [_rasterzelle_lesen(t.strip(), str(zelle)) for t in teile]
    s0, s1 = min(e[0] for e in ecken), max(e[0] for e in ecken) + 1
    z0, z1 = min(e[1] for e in ecken), max(e[1] for e in ecken) + 1
    text = ganz
    n_s = len(RASTER_SPALTEN)
    punkte = []
    for su, zv in ((s0, z0), (s1, z0), (s0, z1), (s1, z1)):
        p = bodenpunkt_aus_bild(auge, blick_auf, su / n_s, zv / RASTER_ZEILEN,
                                boden_z=boden_z, brennweite_mm=brennweite_mm,
                                seitenverhaeltnis=seitenverhaeltnis)
        if p is None:
            raise ValueError(f"Die Ecke der Zelle {text} trifft den Boden nicht — keine "
                             f"Draufsicht?")
        punkte.append(p)
    return [[min(p[0] for p in punkte), min(p[1] for p in punkte), float(boden_z)],
            [max(p[0] for p in punkte), max(p[1] for p in punkte),
             float(boden_z) + float(hoehe_m)]]


# --------------------------------------------------------------------------------------
# Das Haus gross ins Bild (A1588)
# --------------------------------------------------------------------------------------

#: So viel des Bildes soll das Haus füllen, wenn die Visbox den Standpunkt selbst wählt. Unter
#: 20 % gibt es kein Urteil (``geometrie_qa.ANTEIL_GEMESSEN_NIEDRIG``); 25 % lassen Luft dazu.
#: Eine Kamera, die das heute schon erreicht, bleibt Zahl für Zahl dieselbe.
HAUS_ANTEIL_MINDESTENS = 0.25

#: Auf so viel wird nachgestellt. Etwas mehr als verlangt, weil gezählte Strahlen und fertiges
#: Bild an den Kanten um Bruchteile eines Prozents auseinanderliegen.
HAUS_ANTEIL_ZIEL = 0.27

#: Darunter fällt die Prüfung kein Urteil (``geometrie_qa.ANTEIL_GEMESSEN_NIEDRIG``), und ein Satz
#: sagt, dass das Haus zu klein steht. Zwischen hier und 25 % genügt die beste ganze Ansicht.
HAUS_ANTEIL_URTEIL = 0.20

#: So weit rückt die Kamera heran, wo das Haus ganz zu klein bliebe (A1714): der Anteil fürs Urteil und ein Punkt
#: dazu, weil die Strahlen das Bild auf rund einen halben Punkt treffen.
HAUS_ANTEIL_ANGESCHNITTEN = HAUS_ANTEIL_URTEIL + 0.01

#: So viel grösser muss das Haus mindestens stehen, damit eine andere Kamera gilt als die gewöhnliche.
#: Gezählte Strahlen und Kennfarbenbild lagen bis 0,012 auseinander; weniger ist kein Gewinn.
HAUS_ANTEIL_VORSPRUNG = 0.02

#: Darunter gilt das Haus als nicht im Bild, und die Vorgabe versucht die nächste Richtung.
HAUS_ANTEIL_LEER = 0.02

#: Ab dieser Höhe zählt im Grundriss etwas als Haus. Darunter liegen Zaun, Gartenmauer, Vorplatz,
#: Zufahrt und Parkplatz; das niedrigste Geschoss eines Hauses ist höher.
HAUS_HOEHE_MINDESTENS = 2.5

#: Ab dieser Länge in Zellen gilt etwas, das nur eine oder zwei Zellen breit ist, als Mauer.
MAUER_LAENGE = 8

#: So viel niedriger als das Haus muss etwas mindestens sein, damit es sicher eine Mauer davor ist.
MAUER_NIEDRIGER_M = 1.0

#: Bis so viele Zellen breit gilt eine Lücke in einem Ring als Tor oder Tür: Er ist trotzdem geschlossen.
TOR_ZELLEN = 5

#: Ab diesem Anteil gefüllten Grundrisses je Zelle ist etwas dicker als eine Mauer.
MAUER_FUELLUNG = 0.6

#: So hoch muss es unter einem Dach mindestens frei sein, damit man darunter stehen kann.
DACH_FREI_M = 1.9

#: So viele Zellen gross ist, was in einem Ring steht, mindestens, damit der Ring sicher nur eine Hofmauer ist.
HOF_HAUS_ZELLEN = 30

#: So viele Zellen freie Fläche ohne Wand und Dach darin sind ein Hof und kein Raum.
HOF_ZELLEN = 200

#: So viele Zellen Luft zwischen Ring und Inhalt gibt es in einem Hof, aber kaum je zwischen zwei Wänden eines Hauses.
HOF_FREI_ZELLEN = 6

#: Ein geschlossener Ring ab dieser Höhe ist keine Hofmauer mehr, auch wenn darin etwas steht.
HOFMAUER_HOEHE = 4.0

#: Kantenlänge der Zellen im Grundriss, in denen die Höhe gemessen wird, in Metern.
HAUS_ZELLE_M = 1.0

#: So viele Zellen weit gehört ein Vordach oder Balkon noch zur hohen Stelle daneben.
HAUS_AUSKRAGUNG = 4

#: Lücken in Metern, an denen Bauteile in Gruppen zerfallen, die grösste zuerst: So fällt immer
#: nur weg, was am weitesten vom Haus entfernt steht. Unter 3 m wird nichts mehr getrennt.
GRUPPEN_LUECKEN_M = (100.0, 50.0, 25.0, 12.0, 6.0, 3.0)

#: Ab diesem Verhältnis der Ansichtsflächen zählt nicht mehr die Grösse, sondern die Lage.
GRUPPE_GLEICH_GROSS = 0.9

#: Die drei Richtungen, aus denen ein Lauf ohne gesetzten Standpunkt rechnet
#: (``abholer.AUTO_RICHTUNGEN``). Eine Ausweichrichtung nimmt sie zuletzt: Sonst zeigten zwei
#: der drei Bilder dasselbe.
VORGABE_RICHTUNGEN = ("s", "sSE", "nNW")

#: Ab diesem Verhältnis der Ansichtsflächen gilt eine zweite Gruppe als ähnlich grosses Haus.
GRUPPE_EBENBUERTIG = 0.5

#: Wie hoch die Bildmitte am Haus liegen darf, als Anteil der Haushöhe über dem Auge. Der erste
#: Wert ist der jeder anderen Kamera; die höheren nutzen das Bild bei hohen Häusern besser aus.
ZIELHOEHEN = (ZIEL_ANTEIL_HOEHE, 0.3, 0.4, 0.45, 0.5)

#: Mehr verschiedene Teilboxen vergleicht :func:`hausgruppen` nicht; darüber wird gröber gerastert.
GRUPPEN_TEILE_HOECHSTENS = 1500


def _luecke(a, b) -> float:
    """Der waagrechte Abstand zweier Boxen in Metern, null wenn sie sich überdecken."""
    dx = max(a[0][0] - b[1][0], b[0][0] - a[1][0], 0.0)
    dy = max(a[0][1] - b[1][1], b[0][1] - a[1][1], 0.0)
    return math.hypot(dx, dy)


def _box_um(boxen) -> tuple:
    return (tuple(min(b[0][i] for b in boxen) for i in range(3)),
            tuple(max(b[1][i] for b in boxen) for i in range(3)))


def _gerastert(boxen) -> list[list[int]]:
    """Die Teile, zusammengelegt nach fast gleicher Lage: höchstens :data:`GRUPPEN_TEILE_HOECHSTENS`."""
    if len(boxen) <= GRUPPEN_TEILE_HOECHSTENS:
        return [[i] for i in range(len(boxen))]
    raster = 0.5
    while True:
        faecher: dict = {}
        for i, (lo, hi) in enumerate(boxen):
            faecher.setdefault(tuple(math.floor(v / raster) for v in (*lo[:2], *hi[:2])), []).append(i)
        if len(faecher) <= GRUPPEN_TEILE_HOECHSTENS:
            return list(faecher.values())
        raster *= 2.0


def _zerlege(huellen, nummern, luecke: float) -> list[list[int]]:
    """Gruppen, in denen jedes Teil höchstens ``luecke`` vom nächsten entfernt ist."""
    offen, gruppen = list(nummern), []
    while offen:
        rand, gruppe = [offen.pop()], []
        while rand:
            n = rand.pop()
            gruppe.append(n)
            nah = {m for m in offen if _luecke(huellen[n], huellen[m]) <= luecke}
            if nah:
                offen = [m for m in offen if m not in nah]
                rand.extend(nah)
        gruppen.append(sorted(gruppe))
    return gruppen


def hauszellen(teile, *, boden=None, zelle: float = HAUS_ZELLE_M) -> dict:
    """Die Zellen aus :func:`hauptkoerper`, ohne die Auskunft, ob er klar ist."""
    return hauptkoerper(teile, boden=boden, zelle=zelle)[0]


def hauptkoerper(teile, *, boden=None, zelle: float = HAUS_ZELLE_M, stelle=None) -> tuple[dict, bool]:
    """``(zellen, klar)`` aus :func:`haus_und_mauern`."""
    alles = haus_und_mauern(teile, boden=boden, zelle=zelle, stelle=stelle)
    return alles["zellen"], alles["klar"]


def haus_und_mauern(teile, *, boden=None, zelle: float = HAUS_ZELLE_M, stelle=None, mauern_zaehlen: bool = False
                    ) -> dict:
    """Wo im Grundriss ein Haus steht und nicht Zaun, Vorplatz oder Zufahrt (A1588, A1595).

    Der Name eines Bauteils sagt es oft nicht, und ein Vorplatz kann mit dem Haus ein Netz sein.
    Darum zählt die Höhe an der Stelle: was über dem Boden mindestens
    :data:`HAUS_HOEHE_MINDESTENS` aufragt. Dazu kommt das Dach zwischen solchen Stellen, was davon
    umschlossen ist, und was bis :data:`HAUS_AUSKRAGUNG` Zellen weit in dieser Höhe auskragt.

    Was sicher eine freie Mauer ist, zählt nicht. Im Zweifel bleibt ein Teil beim Haus (:func:`_mauern`).

    Args:
        teile: Je Bauteil ``{(ix, iy): (z_unten, z_oben)}``, die Zellen, die es berührt.
        boden: ``(x, y) -> Höhe`` des Geländes oder ``None``. Was darunter liegt, zählt nicht.
        stelle: ``(zelle, fuss) -> (füllung, gedeckt)``: welcher Anteil der Zelle im Grundriss gebaut
            ist, und ob dort ein Dach mit Raum darunter liegt. ``None``: Es zählen nur die Bauteile.
        mauern_zaehlen: Nichts weglassen, auch keine freie Mauer.

    Returns:
        ``zellen``: ``{zelle: fuss}``, die Zellen des Hauses mit der Höhe, auf der es dort steht. Ragt
        nirgends etwas so hoch auf, sind es alle Zellen. ``klar`` ist es dann nicht, und auch nicht,
        wenn neben den Mauern nur ein kleiner Rest bliebe; die Mauern zählen dann mit. ``zweifel``
        sind Mauern am Haus, die auch ein Anbau sein können: Sie gehören ins Bild, zählen aber nicht
        zum Haus. ``mauern`` sind die weggelassenen, ``hof`` davon die Ringe, die etwas umschliessen.
    """
    alle_teile, teile = teile, _ohne_terrassen(teile)
    terrasse = {z for vorher, nachher in zip(alle_teile, teile) if not nachher for z in vorher}
    hoehen: dict = {}
    for teil in teile:
        for z, (unten, oben) in teil.items():
            u, o = hoehen.get(z, (math.inf, -math.inf))
            hoehen[z] = (min(u, unten), max(o, oben))
    eigen = {z for z, (u, o) in hoehen.items() if o - u >= HAUS_HOEHE_MINDESTENS}
    if boden is not None:
        for z, (unten, oben) in list(hoehen.items()):
            g = boden((z[0] + 0.5) * zelle, (z[1] + 0.5) * zelle)
            if g is not None and g > unten:
                if oben <= g:
                    del hoehen[z]
                else:
                    hoehen[z] = (g, oben)
    fuss = {z: u for z, (u, o) in hoehen.items() if o - u >= HAUS_HOEHE_MINDESTENS}
    # Am Hang steckt eine Aussenwand bergseits im Boden: Hängt sie an einer hohen, gehört sie dazu. Zur Hälfte muss
    # sie zu sehen sein oder so hoch reichen wie diese: Der Deckel einer Tiefgarage liegt weit unter der Traufe.
    for fleck in _flecken(eigen & hoehen.keys()):
        hoch = [hoehen[z][1] for z in fleck if z in fuss]
        fuss.update({z: hoehen[z][0] for z in fleck if hoch and (
            hoehen[z][1] - hoehen[z][0] >= HAUS_HOEHE_MINDESTENS / 2 or hoehen[z][1] >= min(hoch) - 0.5)})
    if not fuss:
        return {"zellen": {z: -math.inf for teil in alle_teile for z in teil}, "klar": False, "zweifel": {}, "mauern": {},
                "hof": []}
    # DAS DACH ZUERST, dann die Mauern: Ohne Bodenplatte ist nur der Ring der Aussenwände hoch, und
    # der ist im Grundriss so lang und dünn wie eine Gartenmauer.
    fuss.update(_dach_dazwischen(hoehen, fuss))

    def masse(zellen):
        return sum(hoehen[z][1] - fuss[z] for z in zellen)

    @functools.cache
    def gebaut(z):
        # Die Terrasse hinter einer Stützmauer ist kein Dach über ihr.
        voll, gedeckt = stelle(z, fuss[z]) if stelle is not None and z not in terrasse else (0.0, False)
        return voll, gedeckt or any(z in teil and teil[z][0] >= fuss[z] + DACH_FREI_M for teil in teile)

    lose, hof, zweifel = ([], [], []) if mauern_zaehlen else _mauern(hoehen, fuss, gebaut)
    weg = {z for f in (*lose, *hof) for z in f}
    offen_ = {z for f in zweifel for z in f}
    rest = masse(z for z in fuss if z not in weg and z not in offen_)
    # Eine Hofmauer umschliesst das Haus, da ist kein Zweifel. Sonst muss mehr übrig bleiben als wegfällt.
    klar = rest > 0.0 and rest >= masse(z for f in lose for z in f)
    zweifel, mauern = {}, {}
    if klar:
        zweifel, mauern = {z: fuss[z] for z in offen_}, {z: fuss[z] for z in weg}
        for z in (*weg, *offen_):
            del fuss[z], hoehen[z]

    def daneben(z):
        return (z[0] + 1, z[1]), (z[0] - 1, z[1]), (z[0], z[1] + 1), (z[0], z[1] - 1)

    rand = list(fuss)
    for _ in range(HAUS_AUSKRAGUNG):
        neu = {}
        for z in rand:
            for n in daneben(z):
                if n in hoehen and n not in fuss and hoehen[n][1] - fuss[z] >= HAUS_HOEHE_MINDESTENS:
                    neu[n] = min(fuss[z], neu.get(n, math.inf))
        fuss.update(neu)
        rand = list(neu)

    # UMSCHLOSSEN IST, was von aussen nicht zu erreichen ist, ohne eine hohe Stelle zu kreuzen.
    offen = set(hoehen) - set(fuss)
    while offen:
        start = offen.pop()
        fleck, stapel, draussen = {start}, [start], False
        while stapel:
            for n in daneben(stapel.pop()):
                if n in offen:
                    offen.discard(n)
                    fleck.add(n)
                    stapel.append(n)
                elif n not in fuss and n not in fleck:
                    draussen = True
        if not draussen:
            fuss.update(dict.fromkeys(fleck, -math.inf))

    # WORAUF DAS HAUS STEHT: Ein flaches Teil, das zum grösseren Teil neben dem Haus liegt, ist Platz
    # oder Gelände ohne Namen. Das Haus beginnt an seiner Oberseite.
    for teil in teile:
        drin = [z for z in teil if z in fuss]
        if drin and 2 * len(drin) < len(teil) and all(teil[z][1] - teil[z][0] < HAUS_HOEHE_MINDESTENS for z in drin):
            for z in drin:
                if teil[z][0] <= fuss[z] < teil[z][1]:
                    fuss[z] = teil[z][1]
    return {"zellen": fuss, "klar": klar, "zweifel": zweifel, "mauern": mauern, "hof": hof if klar else []}


def _ragt_auf(zellen, boden, zelle: float):
    """``(zelle, oben) -> bool``: Reicht etwas dort so hoch wie ein Haus? ``zellen`` aus :func:`haus_und_mauern`."""
    tief = min(zellen.values(), default=0.0)

    def ragt(z, oben):
        if z not in zellen or oben >= zellen[z] + HAUS_HOEHE_MINDESTENS:
            return z in zellen
        grund = boden((z[0] + 0.5) * zelle, (z[1] + 0.5) * zelle) if boden else tief
        return grund is not None and oben >= grund + HAUS_HOEHE_MINDESTENS

    return ragt


def ist_angebaut(teile, am_stoff, zellen, *, boden=None, zelle: float = HAUS_ZELLE_M) -> bool:
    """Steht neben einem Haus aus «Bestand» ein neues und berührt es, wie in einer Baulücke (A1799)?

    Beide gelten dann als ein Haus, denn an den Körpern ist das vom Umbau mit Anbau nicht zu unterscheiden. Ein neues
    Dach, eine Aufstockung oder eine neue Wand stehen nicht neben dem alten Haus, sondern darin oder darauf.

    Args:
        teile, am_stoff: Je Bauteil des Hauses seine Zellen und ob alle seine Materialien «Bestand» heissen.
        zellen, boden: Wie in :func:`fremde_teile`.
    """
    ragt = _ragt_auf(zellen, boden, zelle)
    alt, neu = ({z for teil, a in zip(teile, am_stoff, strict=True) if a is wie for z, (_u, oben) in teil.items()
                 if ragt(z, oben)} for wie in (True, False))
    # Was die alten Wände umschliessen, gehört zum alten Haus, auch unter einem neuen Dach.
    frei = zellen.keys() - alt
    for fleck in _flecken(frei):
        if all(n in alt or n in frei for x, y in fleck for n in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1))):
            alt.update(fleck)
    seite = range(math.ceil(HAUS_AB_SEITE_M / zelle))

    def breit(menge):
        """Was davon so breit ist wie ein Haus: keine Wand und keine Mauer."""
        aus = set()
        for x, y in menge:
            feld = {(x + i, y + j) for i in seite for j in seite}
            if feld <= menge:
                aus |= feld
        return aus

    haus = breit(alt)
    return any(not haus.isdisjoint(((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1))) for x, y in breit(neu - alt))


def fremde_teile(teile, boxen, am_stoff, zellen, *, boden=None, zelle: float = HAUS_ZELLE_M) -> set:
    """Welche Bauteile zu einem Nachbarhaus gehören, das nur in seinen Materialien so heisst (A1714).

    Beim Umbau heissen auch die alten Wände des eigenen Hauses «Bestand». Fremd ist ein Gebäude darum erst, wenn
    alle seine Bauteile so heissen und ein anderes dasteht. Was ein Gebäude ist, sagt je Bauteil nur, was davon so
    hoch reicht wie ein Haus und dort steht, wo eines ist: Vorplatz, Gartenmauer und Tiefgarage verbinden zwei
    Häuser nicht zu einem, auch wenn sie mit einem davon ein Netz sind.

    Args:
        teile, boxen: Je Bauteil seine Zellen und seine Box.
        am_stoff: Je Bauteil, ob alle seine Materialien fremd heissen.
        zellen: Die Zellen des Hauses aus :func:`haus_und_mauern`, mit allen Bauteilen gerechnet.
        boden: ``(x, y) -> Höhe`` des Geländes oder ``None``. Über einem Raum ohne Bodenplatte steht in ``zellen``
            die Höhe des Dachs; die Höhe eines Bauteils zählt vom Gelände.

    Returns:
        Die Nummern der fremden Bauteile.
    """
    ragt = _ragt_auf(zellen, boden, zelle)
    wem, huellen, flecken = [], [], []
    for n, (teil, (lo, hi)) in enumerate(zip(teile, boxen)):
        for fleck in _flecken({z for z, (_u, oben) in teil.items() if ragt(z, oben)}):
            wem.append(n)
            flecken.append(fleck)
            huellen.append(([max(lo[i], min(z[i] for z in fleck) * zelle) for i in (0, 1)] + [lo[2]],
                            [min(hi[i], (max(z[i] for z in fleck) + 1) * zelle) for i in (0, 1)] + [hi[2]]))
    nummern, ganz, sicher, wer = {}, {}, set(), {}
    for n, nr, huelle, fleck in zip(wem, gebaeude(huellen), huellen, flecken):
        nummern.setdefault(n, set()).add(nr)
        for z in fleck:
            wer.setdefault(z, set()).add(nr)
        ganz[nr] = _box_um([ganz[nr], huelle]) if nr in ganz else huelle
    # Eine hohe Mauer von Haus zu Haus gehört zu beiden und sagt über keines etwas.
    for n, wo in nummern.items():
        if len(wo) == 1:
            sicher |= wo
    eigene = {nr for n, wo in nummern.items() if not am_stoff[n] for nr in wo if len(wo) == 1 or nr not in sicher}
    # Ein neues Fenster ist niedrig und macht den Altbau doch zum Umbau: Es sitzt im Grundriss ganz in ihm. Ein Platz
    # im Winkel eines Hauses liegt nur in dessen Hülle.
    for n, (lo, hi) in enumerate(boxen):
        if n not in nummern and not am_stoff[n]:
            for nr in {nr for z in teile[n] for nr in wer.get(z, ())} - eigene:
                u, o = ganz[nr]
                if all(u[i] - 0.3 <= lo[i] and hi[i] <= o[i] + 0.3 for i in (0, 1)):
                    eigene.add(nr)
    # Steht sonst nichts Neues da, das so hoch reicht wie ein Haus, sagt auch eine niedrige Garage oder Treppe, welcher
    # Altbau umgebaut wird: der, an dem sie steht.
    if not eigene:
        eigene = {nr for n, teil in enumerate(teile) if n not in nummern and not am_stoff[n]
                  for x, y in teil for i in (-1, 0, 1) for j in (-1, 0, 1) for nr in wer.get((x + i, y + j), ())}
    if not eigene:
        return set()
    aus = {n for n, wo in nummern.items() if am_stoff[n] and not wo & eigene}
    # Vorplatz und Gartenmauer des Nachbarn gehen mit ihm, ausser sie berühren das eigene Haus.
    mein = [ganz[nr] for nr in eigene]
    for n, (lo, hi) in enumerate(boxen) if aus else ():
        if n not in nummern and am_stoff[n] and not any(
                u[0] <= hi[0] + 0.3 and lo[0] <= o[0] + 0.3 and u[1] <= hi[1] + 0.3 and lo[1] <= o[1] + 0.3
                and u[2] <= hi[2] + 0.3 and lo[2] <= o[2] + 0.3 for u, o in mein):
            aus.add(n)
    return aus


def ist_decke(platte, boxen) -> bool:
    """Ist diese Fläche, die nach ihrer Gestalt Gelände sein könnte, die Decke eines Geschosses?

    Dann stehen darunter Wände oder Stützen, und sie reichen auf allen Seiten bis an ihren Rand. Ein
    Gelände ragt über einen Keller hinaus.
    """
    (lo, hi), traeger = platte, []
    for a, b in boxen:
        if (b[2] - a[2] >= DACH_FREI_M and a[2] < lo[2] - DACH_FREI_M and lo[2] - 0.3 <= b[2] <= hi[2] + 0.3
                and all(a[i] < hi[i] and b[i] > lo[i] for i in range(2))):
            traeger.append((a, b))
    if not traeger:
        return False
    um = _box_um(traeger)
    return all(um[0][i] <= lo[i] + 3.0 and um[1][i] >= hi[i] - 3.0 for i in range(2))


def _ohne_terrassen(teile) -> list:
    """Die Bauteile ohne die Platten, auf denen ein Haus steht wie auf einer Terrasse (Gegenlesen A1595, M4).

    So eine Platte ist flach, liegt zum weitaus grösseren Teil neben dem Haus darauf und ist darunter
    von einer Seite her offen. Ein Geschoss mit einem kleineren darüber hat Wände rundum, ein Parkdeck
    Stützen in der Fläche: Die bleiben.
    """
    aus = list(teile)
    for n, platte in enumerate(teile):
        if len(platte) < HOF_HAUS_ZELLEN or any(o - u > 1.0 for u, o in platte.values()):
            continue
        unten = min(u for u, _ in platte.values())
        darauf, waende = set(), set()
        for m, teil in enumerate(teile):
            for z in teil.keys() & platte.keys() if m != n else ():
                if teil[z][0] >= platte[z][1] - 0.3 and teil[z][1] >= platte[z][1] + HAUS_HOEHE_MINDESTENS:
                    darauf.add(z)
            waende |= {z for z, (u, o) in teil.items() if m != n and u <= unten - DACH_FREI_M and o >= unten - 0.3}
        if not darauf or not waende:
            continue
        lo, hi = ([f(z[i] for z in platte) for i in range(2)] for f in (min, max))
        haus = {(x, y) for x, y in platte if min(z[0] for z in darauf) <= x <= max(z[0] for z in darauf)
                and min(z[1] for z in darauf) <= y <= max(z[1] for z in darauf)}
        zu = _umschlossen(waende, lo, hi)
        if any(all(lo[i] + 3 <= z[i] <= hi[i] - 3 for i in range(2)) for z in waende & platte.keys()):
            continue
        if len(platte) >= 4 * len(haus) and 2 * len(platte.keys() - zu - waende) > len(platte):
            aus[n] = {}
    return aus


def _dach_dazwischen(hoehen: dict, fuss: dict) -> dict:
    """``{zelle: fuss}`` für das Dach oder den Sturz zwischen zwei hohen Stellen derselben Reihe.

    Oben zählt über dem höheren der beiden Füsse: Das Gelände hinter einer Stützmauer liegt so hoch
    wie das Haus darauf steht und ist darum keines.
    """
    aus: dict = {}
    for i in range(2):
        reihen: dict = {}
        for z in fuss:
            reihen.setdefault(z[1 - i], []).append(z[i])
        for reihe in reihen.values():
            reihe.sort()
        for z, (_unten, oben) in hoehen.items():
            reihe = reihen.get(z[1 - i], ())
            n = bisect.bisect(reihe, z[i])
            if z in fuss or z in aus or not 0 < n < len(reihe):
                continue
            grund = max(fuss[(w, z[1]) if i == 0 else (z[0], w)] for w in (reihe[n - 1], reihe[n]))
            if oben - grund >= HAUS_HOEHE_MINDESTENS:
                aus[z] = grund
    return aus


def _mauern(hoehen: dict, fuss: dict, gebaut) -> tuple[list, list, list]:
    """``(lose, hof, zweifel)``: Flecken, die sicher eine freie Mauer oder eine Hofmauer sind, und unsichere.

    Weggelassen wird nur, was sicher eine Mauer ist: lang, dünn, nicht gedeckt, und am Haus oder rund
    ums Haus niedriger als dieses. Umschliesst sie eine Fläche, in der nichts Hohes steht, sind es die
    Aussenwände eines Hauses ohne Dach. Unsicher ist eine Mauer am Haus, die mit ihm eine Fläche
    umschliesst oder gleich hoch ist: Das kann ein Garten sein oder ein Anbau ohne Dach. Ab
    :data:`HOF_ZELLEN` freier Fläche ist es ein Hof. Ein Ring ist
    sicher eine Hofmauer, wenn darin ein Haus steht, das ihn überragt oder ein Dach hat, oder wenn er weiter davon weg
    steht, als ein Raum breit ist. Sonst können es die Aussenwände um ein Bad sein, und er bleibt.
    """
    lose, hof, zweifel = [], [], []

    def duenn(fleck):
        werte = [gebaut(z) for z in fleck]
        return (2 * sum(g for _, g in werte) <= len(werte)
                and sum(v for v, _ in werte) < MAUER_FUELLUNG * len(werte))

    def oben(fleck):
        werte = sorted(hoehen[z][1] for z in fleck)
        return werte[len(werte) // 2]

    def niedrig(fleck):
        return max(hoehen[z][1] - fuss[z] for z in fleck) < HOFMAUER_HOEHE

    for fleck in _flecken(fuss):
        # ANGEBAUT: Was vom breiten Teil als lange, dünne und niedrige Zeile wegläuft, ist auch eine Mauer.
        breit = _breit(set(fleck))
        if breit:
            for f in _flecken(set(fleck) - breit):
                lo, hi = ([g(z[i] for z in f) for i in range(2)] for g in (min, max))
                if max(hi[i] - lo[i] + 1 for i in range(2)) < MAUER_LAENGE or not niedrig(f) or not duenn(f):
                    continue
                niedriger = oben(f) <= oben(breit) - MAUER_NIEDRIGER_M
                rand = {(x + i, y + j) for x, y in f for i, j in ((1, 0), (-1, 0), (0, 1), (0, -1))}
                flaeche = _umschlossen(_ohne_tore(set(fleck)), *([g(z[i] for z in fleck) for i in range(2)]
                                                                 for g in (min, max)))
                # Kein Raum ist so gross ohne eine Wand darin: Dahinter liegt ein Hof.
                hoefe = [h for h in _flecken(flaeche) if len(h) >= HOF_ZELLEN and not rand.isdisjoint(h)]
                if niedriger and (hoefe or rand.isdisjoint(flaeche)):
                    lose.append(f)
                    continue
                if niedriger:
                    # Unsicher ist nur das Stück um die Fläche. Was darüber hinaus wegläuft, steht frei.
                    um = {(x + i, y + j) for x, y in flaeche for i in (-1, 0, 1) for j in (-1, 0, 1)}
                    frei = [z for g in _flecken(set(f) - um) if max(
                        max(z[i] for z in g) - min(z[i] for z in g) + 1 for i in range(2)) >= MAUER_LAENGE for z in g]
                    lose += [frei] if frei else []
                    f = [z for z in f if z not in set(frei)]
                if len(f) < len(breit):
                    zweifel.append(f)
            continue
        lo, hi = ([f(z[i] for z in fleck) for i in range(2)] for f in (min, max))
        laenge = [hi[i] - lo[i] + 1 for i in range(2)]
        if max(laenge) < MAUER_LAENGE or len(fleck) > 2 * sum(laenge) or not duenn(fleck):
            continue
        innen = _umschlossen(_ohne_tore(set(fleck)), lo, hi) if min(laenge) > 2 else set()
        darin = [z for z in innen if z in fuss]
        if not innen:
            lose.append(fleck)
        elif niedrig(fleck):
            flaeche = len(set(darin) | _umschlossen(_ohne_tore(set(darin)), lo, hi)) if darin else 0
            gross = flaeche >= min(HOF_HAUS_ZELLEN, 0.4 * len(fleck))
            frei = max(max(min(z[i] for z in darin) - lo[i], hi[i] - max(z[i] for z in darin)) - 1
                       for i in range(2)) if darin else 0
            if gross and (frei >= HOF_FREI_ZELLEN or flaeche >= HOF_HAUS_ZELLEN
                          and (oben(fleck) <= oben(darin) - MAUER_NIEDRIGER_M or not duenn(darin))):
                hof.append(fleck)
    return lose, hof, zweifel


def _ohne_tore(fleck: set) -> set:
    """Die Zellen und dazu die Lücken in einer Reihe, die nicht breiter sind als ein Tor."""
    aus = set(fleck)
    for x, y in fleck:
        for i, j in ((1, 0), (0, 1)):
            weite = next((n for n in range(1, TOR_ZELLEN + 2) if (x + n * i, y + n * j) in fleck), 0)
            aus |= {(x + n * i, y + n * j) for n in range(1, weite)}
    return aus


def _breit(fleck: set) -> set:
    """Die Zellen, die in einem vollen Feld von drei mal drei Zellen liegen."""
    feld = [(i, j) for i in (-1, 0, 1) for j in (-1, 0, 1)]
    mitten = [z for z in fleck if all((z[0] + i, z[1] + j) in fleck for i, j in feld)]
    return {(x + i, y + j) for x, y in mitten for i, j in feld}


def _umschlossen(fleck: set, lo, hi) -> set:
    """Die Zellen zwischen ``lo`` und ``hi``, die von aussen nur über ``fleck`` zu erreichen sind."""
    draussen = {(x, y) for x in range(lo[0] - 1, hi[0] + 2) for y in (lo[1] - 1, hi[1] + 1)}
    draussen |= {(x, y) for y in range(lo[1] - 1, hi[1] + 2) for x in (lo[0] - 1, hi[0] + 1)}
    frei = {(x, y) for x in range(lo[0], hi[0] + 1) for y in range(lo[1], hi[1] + 1)} - fleck
    stapel = list(draussen)
    while stapel:
        x, y = stapel.pop()
        for n in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if n in frei:
                frei.discard(n)
                stapel.append(n)
    return frei


def _flecken(zellen) -> list[list]:
    """Zellen, die sich berühren, auch über Eck, zu Flecken gesammelt."""
    offen, aus = set(zellen), []
    while offen:
        fleck = [offen.pop()]
        for x, y in fleck:
            nahe = {(x + i, y + j) for i in (-1, 0, 1) for j in (-1, 0, 1)} & offen
            offen -= nahe
            fleck += nahe
        aus.append(fleck)
    return aus


def hausboxen(teile, boxen, zellen, *, zelle: float = HAUS_ZELLE_M) -> list:
    """Je Bauteil die Box dessen, was davon in ``zellen`` steht, auf seine eigene Box beschnitten.

    Was unter dem Fuss des Hauses liegt, eine Tiefgarage etwa, macht es nicht höher.
    """
    aus = []
    for teil, (lo, hi) in zip(teile, boxen, strict=True):
        drin = [(z, (max(h[0], zellen[z]), h[1])) for z, h in teil.items() if z in zellen and h[1] > zellen[z]]
        if drin:
            aus.append((
                [max(lo[i], min(z[i] for z, _ in drin) * zelle) for i in range(2)] + [min(h[0] for _, h in drin)],
                [min(hi[i], (max(z[i] for z, _ in drin) + 1) * zelle) for i in range(2)]
                + [max(h[1] for _, h in drin)]))
    return aus


def hausgruppen(boxen) -> list[dict]:
    """Welche Bauteile zum Haus gehören, wenn andere weit weg liegen (A1588).

    Ein Teil am anderen Ende der Parzelle bläht die Hüllbox auf, und die Kamera zielt auf die
    leere Mitte. Hier fällt Lücke um Lücke weg, was abseits steht; übrig bleibt je Stufe die Gruppe
    mit der grössten Ansichtsfläche. Sind mehrere fast gleich gross, gewinnt die nähere zur Mitte aller Teile.

    Args:
        boxen: ``(lo, hi)`` je Bauteil in Metern, Z oben, ohne Gelände.

    Returns:
        Je Stufe, die etwas weglässt, ``{luecke_m, box, teile, weggelassen, aehnliche}``, die mit
        der grössten Lücke zuerst. ``luecke_m`` ist der wirkliche Abstand zum nächsten
        weggelassenen Teil. Leer, wenn alles beisammensteht.
    """
    boxen = [(tuple(map(float, lo)), tuple(map(float, hi))) for lo, hi in boxen]
    if len(boxen) < 2:
        return []
    faecher = _gerastert(boxen)
    huellen = [_box_um([boxen[i] for i in f]) for f in faecher]

    def ansicht(gruppe):
        return sum(math.hypot(boxen[i][1][0] - boxen[i][0][0], boxen[i][1][1] - boxen[i][0][1])
                   * (boxen[i][1][2] - boxen[i][0][2]) for n in gruppe for i in faecher[n])

    ganz = _box_um(huellen)
    mitte = [(ganz[0][i] + ganz[1][i]) / 2.0 for i in range(2)]

    def lage(gruppe):
        b = _box_um([huellen[n] for n in gruppe])
        return round(math.hypot(*((b[0][i] + b[1][i]) / 2.0 - mitte[i] for i in range(2))), 1), b[0]

    stufen, haus, aehnlich = [], list(range(len(huellen))), 0
    for luecke in GRUPPEN_LUECKEN_M:
        gruppen = [(ansicht(g), g) for g in _zerlege(huellen, haus, luecke)]
        if len(gruppen) == 1:
            continue
        gross = max(a for a, _ in gruppen)
        haus = min((g for a, g in gruppen if a >= gross * GRUPPE_GLEICH_GROSS), key=lage)
        aehnlich += sum(1 for a, g in gruppen if g is not haus and gross > 0.0 and a >= gross * GRUPPE_EBENBUERTIG)
        # Was innerhalb seiner Aussenwände steht, liegt nicht daneben, auch wenn es sie nirgends berührt.
        um = _box_um([huellen[n] for n in haus])
        haus = [n for n in range(len(huellen)) if n in haus or all(
            um[0][i] <= huellen[n][0][i] and huellen[n][1][i] <= um[1][i] for i in range(2))]
        drin = set(haus)
        rest = [n for n in range(len(huellen)) if n not in drin]
        if not rest:
            continue
        stufen.append({
            "luecke_m": min(_luecke(huellen[a], huellen[b]) for a in haus for b in rest),
            "box": [list(v) for v in _box_um([huellen[n] for n in haus])],
            "teile": sum(len(faecher[n]) for n in haus),
            "weggelassen": sum(len(faecher[n]) for n in rest),
            "aehnliche": aehnlich})
    return stufen


#: So genau trifft die Suche nach einer näheren Kamera die Augenhöhe über dem Boden.
AUGENHOEHE_TOLERANZ_HANG_M = 0.02


def haus_ins_bild(kamera: dict, box, messen, *, gruppen=(), gewoehnlich=None, boden=None,
                  gelaende_z: float | None = None, bias_grad: float = BIAS_GRAD, augenhoehe_m: float = AUGENHOEHE_M,
                  bildrand: float = BILDRAND, nur_messen: bool = False, klar: bool = True,
                  messen_alle=None, angebaut: bool = False) -> dict:
    """Die Vorgabe-Kamera nachstellen, bis das Haus gross genug im Bild steht (A1588).

    Gemessen wird am Modell und nicht an der Hüllbox: Eine Box ist auch dort voll, wo zwischen den
    Bauteilen nichts steht. Füllt das Haus mit der Kamera von heute schon
    :data:`HAUS_ANTEIL_MINDESTENS` und steht ganz darin, bleibt sie, wie sie ist. Sonst der Reihe nach, bis es genügt:

    1. die gewöhnliche Kamera, gerechnet ohne die abseits stehenden Teile: Dasselbe Haus soll
       gleich dastehen, ob am anderen Ende der Parzelle ein Mast steht oder nicht;
    2. so nah wie möglich, das ganze Haus im Bild;
    3. bleibt es unter :data:`HAUS_ANTEIL_URTEIL`, dasselbe aus der nächsten Richtung.

    GANZ GEHT VOR (A1714): Füllt das ganze Haus von der bestellten Seite, frontal oder leicht gedreht, mindestens
    :data:`HAUS_ANTEIL_URTEIL`, steht es ganz im Bild, auch wo :func:`kamerasatz` es als langes Bauwerk anschneiden
    würde (Entscheid 75). Sonst läuft es links und rechts über den Rand, nur so weit wie dafür nötig, und der Satz
    sagt es. Von einer anderen Seite kommt das Bild erst, wenn auch das nicht geht. In der Höhe muss
    es dort ganz ins Bild, wo die Blickachse aus ihm tritt: Ein Turm bleibt ganz, und ist er so zu klein, sagt das der
    Satz. Verdeckt eine hohe Hecke das Haus, bis die Kamera davor steht, ragt in schräger Ansicht die nahe Ecke auch
    oben hinaus. Der Satz sagt auch das als angeschnitten.

    Args:
        kamera: Der Eintrag aus :func:`kamerasatz`.
        box: Die Hüllbox, nach der ``kamera`` gestellt ist.
        messen: ``(auge, blick_auf, shift_mm) -> Anteil`` des Bildes, den das Haus füllt, 0 bis 1.
        gruppen: Aus :func:`hausgruppen`.
        gewoehnlich: ``(box, kuerzel) -> Eintrag`` aus :func:`kamerasatz`, mit den Angaben von ``kamera``.
        boden: ``(x, y) -> Höhe`` des Geländes oder ``None``. Die nachgestellte Kamera steht auf Augenhöhe
            darüber; ohne Gelände zählt die Unterkante des Hauses.
        gelaende_z: Ein bestellter Geländestand, wie in :func:`kamerasatz`.
        nur_messen: Die Richtung hat jemand gewählt. Die Kamera bleibt, nur der Satz kommt dazu.
        messen_alle: Wie ``messen``, aber mit jedem Haus im Modell. ``messen`` zählt dann nur das
            eine, nach dem sich das Bild richtet: Eine Kamera in der Garage daneben sieht sonst
            lauter Haus (A1595). Zeigt die gewöhnliche Kamera alle zusammen gross genug, bleibt sie.
        klar: Aus :func:`hauptkoerper`. ``False``: Die Kamera bleibt, und der Satz sagt es (A1595).
        angebaut: Aus :func:`ist_angebaut`. Entwurf und Haus aus «Bestand» stehen dann von der bestellten Seite beide
            ganz im Bild, auch wenn sie es wenig füllen, und der Satz sagt es (A1799).

    Returns:
        ``{kamera, box, haus_im_bild}``. ``kamera`` ist dieselbe wie bestellt, wenn nichts zu
        ändern war. ``haus_im_bild`` nennt ``anteil``, ``anteil_vorher``, ``genuegt``,
        ``nachgestellt``, ``weggelassen``, ``luecke_m``, ``richtung``,
        ``richtung_bestellt`` und ``satz``.
    """
    vorher = eines = float(messen(kamera["auge"], kamera["blick_auf"], kamera["shift_mm"]))
    bestellt, befund_von = kamera["kuerzel"], functools.partial(_haus_befund, angebaut=angebaut)

    def mit_satz(befund):
        return befund if klar else {**befund, "satz": f"{SATZ_KEIN_KLARES_HAUS} {befund['satz']}".strip()}

    if messen_alle is not None:
        alle = float(messen_alle(kamera["auge"], kamera["blick_auf"], kamera["shift_mm"]))
        if not klar or (alle >= HAUS_ANTEIL_MINDESTENS
                        and (2.0 * vorher >= alle or any(g["aehnliche"] for g in gruppen))):
            vorher = alle
    brennweite, verhaeltnis = kamera["brennweite_mm"], kamera["seitenverhaeltnis"]
    optik = {"brennweite_mm": brennweite, "seitenverhaeltnis": verhaeltnis}
    stufen = [{"box": box, "luecke_m": None, "weggelassen": 0, "aehnliche": 0}, *gruppen]

    def ragt_hinaus(k, rand=0.99):
        """Läuft das Haus über den Rand des Bildes, oder liegt es daran an?"""
        return not ecken_im_bild(k["auge"], k["blick_auf"], stufen[-1]["box"], bildrand=rand, shift_mm=k["shift_mm"],
                                 **optik)["passt"]

    # Ein Hundertstel Luft je Seite: Liegt es fast an, wird lieber neu gestellt.
    beschnitten = (not nur_messen or bool(kamera.get("ausschnitt"))) and ragt_hinaus(kamera, 0.98)
    # Zeigt die bisherige Kamera nichts, wird auch ohne klares Haus weitergesucht (Entscheid zu M3).
    if not klar and (nur_messen or eines >= HAUS_ANTEIL_LEER):
        return {"kamera": kamera, "box": box,
                "haus_im_bild": mit_satz(befund_von(vorher, vorher, bestellt, nur_gemessen=True,
                                                      beschnitten=beschnitten))}
    vorher = vorher if klar else eines
    if nur_messen or vorher >= HAUS_ANTEIL_MINDESTENS and not beschnitten:
        return {"kamera": kamera, "box": box,
                "haus_im_bild": befund_von(vorher, vorher, bestellt, nur_gemessen=nur_messen,
                                             beschnitten=beschnitten)}
    # Was das ganze Haus schlagen muss: Ein angeschnittenes ist kein Grund, bei dieser Kamera zu bleiben.
    huerde = 0.0 if beschnitten else vorher

    def standplatz(stufe, azimut, seitlich, abstand):
        lo, hi = stufe["box"]
        standort, _ = _achsen_aus_azimut(azimut)
        quer = seitlich * (hi[0] - lo[0]) * FRONTAL_VERSATZ
        return ((lo[0] + hi[0]) / 2.0 + standort[0] * abstand + standort[1] * quer,
                (lo[1] + hi[1]) / 2.0 + standort[1] * abstand - standort[0] * quer)

    def stelle(stufe, azimut, seitlich, anteil_hoehe, abstand, grund):
        """Eine Kamera im Abstand zur Mitte der Box, oder ``None``, wo keine stehen kann."""
        lo, hi = stufe["box"]
        mitte = [(lo[i] + hi[i]) / 2.0 for i in range(3)]
        hoehe = hi[2] - lo[2]
        x, y = standplatz(stufe, azimut, seitlich, abstand)
        auge = (x, y, grund + augenhoehe_m)
        # Am Hang unter dem Haus sitzt das Blickziel am Haus, sonst sänke es mit dem Boden darunter (A1609).
        ziel = (mitte[0], mitte[1], min(max(auge[2], lo[2] + augenhoehe_m) + hoehe * anteil_hoehe,
                                        lo[2] + hoehe * ZIEL_HOECHSTANTEIL))
        if kamera["modus"] != MODUS_SHIFT:
            blick, shift = ziel, 0.0
        else:
            s = shift_aus_ziel(auge, ziel, brennweite_mm=brennweite)
            if s["ueber_grenze"] or _shift_zu_steil(s["shift_mm"], bildrand=bildrand, **optik):
                return None
            blick, shift = s["waagrechtes_ziel"], s["shift_mm"]
        return {"auge": auge, "blick_auf": blick, "shift_mm": shift, "grund": grund, "azimut": azimut,
                "abstand": math.hypot(x - mitte[0], y - mitte[1])}

    def ganz_im_bild(k, stufe):
        return k is not None and ecken_im_bild(k["auge"], k["blick_auf"], stufe["box"], bildrand=bildrand,
                                               shift_mm=k["shift_mm"], **optik)["passt"]

    def nah_und_fern(stufe, azimut):
        lo, hi = stufe["box"]
        nah = sichtbare_tiefe([hi[i] - lo[i] for i in range(3)], azimut) / 2.0 + WANDABSTAND_M
        return nah, max(nah, 4.0 * math.dist(lo, hi) + 20.0)

    def nahe_kamera(stufe, azimut, seitlich, anteil_hoehe, grund):
        """Die nächste Kamera, die das ganze Haus zeigt, mit dem Auge auf dieser Bodenhöhe."""
        def bei(abstand):
            return stelle(stufe, azimut, seitlich, anteil_hoehe, abstand, grund)

        nah, fern = nah_und_fern(stufe, azimut)
        if not ganz_im_bild(bei(fern), stufe):
            return None
        lo, hi = nah, nah if ganz_im_bild(bei(nah), stufe) else fern
        for _ in range(24 if hi > lo else 0):
            m = (lo + hi) / 2.0
            if ganz_im_bild(bei(m), stufe):
                hi = m
            else:
                lo = m
        return bei(hi)

    def ueber_dem_boden(stufe, *wie):
        """Dieselbe, bis das Auge über dem Boden steht, der dort liegt. ``None``, wo das nicht gelingt."""
        grund = stufe["box"][0][2] if gelaende_z is None else float(gelaende_z)
        for _ in range(12):
            k = nahe_kamera(stufe, *wie, grund)
            unter = boden(*k["auge"][:2]) if k and boden is not None and gelaende_z is None else None
            if unter is None or abs(unter - grund) <= AUGENHOEHE_TOLERANZ_HANG_M:
                return k
            grund = float(unter)
        return None

    def angeschnitten(kuerzel, azimut):
        """Das Haus über den linken und rechten Rand hinaus, nur bis es genügt; ``None``, wo das nicht geht."""
        stufe = stufen[-1]
        lo, hi = stufe["box"]
        standort, _ = _achsen_aus_azimut(azimut)
        # Wo die Blickachse aus dem Haus tritt: Dort muss es in der Höhe ins Bild passen.
        halb = min((hi[i] - lo[i]) / 2.0 / abs(standort[i]) for i in range(2) if abs(standort[i]) > 1e-9)
        vorn = [(lo[i] + hi[i]) / 2.0 + standort[i] * halb for i in range(2)]
        mitte = {"box": [[*vorn, lo[2]], [*vorn, hi[2]]]}
        nah, fern = halb + WANDABSTAND_M, nah_und_fern(stufe, azimut)[1]

        def bei(anteil_hoehe, abstand):
            """Die Kamera in diesem Abstand über dem Boden dort und der Anteil, den das Haus füllt."""
            grund = lo[2] if gelaende_z is None else float(gelaende_z)
            if boden is not None and gelaende_z is None:
                unter = boden(*standplatz(stufe, azimut, 0.0, abstand))
                grund = grund if unter is None else float(unter)
            k = stelle(stufe, azimut, 0.0, anteil_hoehe, abstand, grund)
            if not ganz_im_bild(k, mitte):
                return None
            return {**k, "anteil": float(messen(k["auge"], k["blick_auf"], k["shift_mm"])), "stufe": stufe,
                    "kuerzel": kuerzel, "ausschnitt": ragt_hinaus(k)}

        for anteil_hoehe in ZIELHOEHEN:
            weit = fern
            for n in range(1, 41):
                abstand = fern * (nah / fern) ** (n / 40.0)
                k = bei(anteil_hoehe, abstand)
                if k is None or k["anteil"] < HAUS_ANTEIL_ANGESCHNITTEN:
                    weit = abstand
                    continue
                for _ in range(8):
                    m = (abstand + weit) / 2.0
                    dort = bei(anteil_hoehe, m)
                    if dort is None or dort["anteil"] < HAUS_ANTEIL_ANGESCHNITTEN:
                        weit = m
                    else:
                        abstand, k = m, dort
                return k
        return None

    def versuche(kuerzel, azimut):
        """``(beste Stellung, genügt)`` aus einer Richtung."""
        seitlich = 1.0 if RICHTUNGEN[kuerzel][1] == 0 else 0.0
        bestes = None

        def miss(k, stufe):
            nonlocal bestes
            # Die Hüllbox füllt immer mindestens so viel wie das Haus darin: Wo sie nicht reicht,
            # spart das die Strahlen. Mit der Kamera in der Box sagt sie nichts.
            oben = sichtbarer_flaechenanteil(k["auge"], k["blick_auf"], stufe["box"], shift_mm=k["shift_mm"],
                                             **optik)
            if 0.0 < oben < HAUS_ANTEIL_LEER:
                return 0.0
            a = float(messen(k["auge"], k["blick_auf"], k["shift_mm"]))
            if bestes is None or a > bestes["anteil"]:
                bestes = {**k, "anteil": a, "stufe": stufe, "kuerzel": kuerzel}
            return a

        # Die erste Stufe aus der bestellten Richtung ist ``kamera`` selbst, die ist schon gemessen.
        for stufe in stufen[kuerzel == bestellt:] if gewoehnlich else ():
            k = gewoehnlich(stufe["box"], kuerzel)
            if not ganz_im_bild(k, stufen[-1]):
                continue
            if miss({**{n: k[n] for n in ("auge", "blick_auf", "shift_mm")}, "fertig": k}, stufe) \
                    >= HAUS_ANTEIL_MINDESTENS:
                return bestes, True
        for stufe in stufen:
            for anteil_hoehe in ZIELHOEHEN:
                k = ueber_dem_boden(stufe, azimut, seitlich, anteil_hoehe)
                if k is not None and miss(k, stufe) >= HAUS_ANTEIL_ZIEL:
                    return bestes, True
        # Aus der bestellten Richtung genügt es nur, wenn die Kamera nachher auch gilt (Gegenlesen A1595, M5).
        return bestes, (bestes is not None and bestes["anteil"] >= HAUS_ANTEIL_URTEIL
                        and (kuerzel != bestellt or bestes["anteil"] - huerde >= HAUS_ANTEIL_VORSPRUNG - 1e-9))

    winkel = richtungen(bias_grad)
    bestes, genuegt = versuche(bestellt, kamera["azimut_grad"])
    # Von der Seite stünde nur das alte Haus da, und angeschnitten wird nichts (A1799).
    genuegt = genuegt or angebaut and bestes is not None
    folge = sorted((r for r in RICHTUNGSFOLGE if r != bestellt),
                   key=lambda r: (r in VORGABE_RICHTUNGEN, round(_winkelabstand(winkel[r], kamera["azimut_grad"]), 6)))
    # Zwei Vorgabebilder derselben Seite zeigen nie dieselbe Ansicht: Nur die erste dreht, auf eine freie Richtung.
    erste = next((r for r in VORGABE_RICHTUNGEN if r[0] == bestellt[0]), bestellt) == bestellt
    seite = [r for r in folge if erste and r[0] == bestellt[0] and r not in VORGABE_RICHTUNGEN]
    ganz_von = None
    if not genuegt and huerde < HAUS_ANTEIL_URTEIL:
        hier = max(huerde, bestes["anteil"] if bestes else 0.0)

        def ganz_aus(richtungen_):
            nonlocal bestes
            for r in richtungen_:
                neu, reicht = versuche(r, winkel[r])
                if reicht:
                    return neu
                # Reicht keine Richtung, bleibt die bestellte, solange dort überhaupt etwas zu sehen ist.
                if neu is not None and hier < HAUS_ANTEIL_LEER and (bestes is None or neu["anteil"] > bestes["anteil"]):
                    bestes = neu
            return None

        def schnitt_aus(richtungen_):
            return next(filter(None, (angeschnitten(r, winkel[r]) for r in richtungen_)), None)

        # ERST DIESE SEITE, ganz und dann angeschnitten: Eine Häuserzeile zeigt sonst nur ihren Giebel (A1714).
        rest = [r for r in folge if r[0] == bestellt[0] and r not in seite]
        andere = [r for r in folge if r[0] != bestellt[0]] + rest
        neu = ganz_aus(seite)
        if neu is None and (neu := schnitt_aus((bestellt, *seite))) is not None and neu["ausschnitt"]:
            ganz_von = next((r for r in andere if r not in rest and versuche(r, winkel[r])[1]), None)
        neu = neu or ganz_aus(andere) or schnitt_aus(andere)
        if neu is not None:
            bestes, huerde = neu, 0.0
        elif beschnitten and (vorher >= HAUS_ANTEIL_URTEIL or bestes is None or 2.0 * bestes["anteil"] < vorher):
            bestes = None                 # genug zu sehen, oder ganz nicht halb so gross: Es bleibt dabei, mit Satz
    if bestes is None or bestes["anteil"] - huerde < HAUS_ANTEIL_VORSPRUNG - 1e-9:
        return {"kamera": kamera, "box": box,
                "haus_im_bild": mit_satz(befund_von(vorher, vorher, bestellt, beschnitten=beschnitten))}

    ausschnitt = bool(bestes.get("ausschnitt"))
    stufe, befund = bestes["stufe"], mit_satz(befund_von(bestes["anteil"], vorher, bestellt, bestes,
                                                           beschnitten=ausschnitt, ganz_von=ganz_von))
    if "fertig" in bestes:
        return {"kamera": bestes["fertig"], "box": stufe["box"], "haus_im_bild": befund}
    lo, hi = stufe["box"]
    masse = tuple(hi[i] - lo[i] for i in range(3))
    hfov, vfov = bildwinkel(brennweite, seitenverhaeltnis=verhaeltnis)
    breite, hoehe = _fuellgrade(masse, bestes["azimut"], bestes["abstand"], hfov=hfov, vfov=vfov,
                                tiefe_m=sichtbare_tiefe(masse, bestes["azimut"]),
                                halbe_hoehe_m=masse[2] / 2.0)
    neu = dict(kamera, kuerzel=bestes["kuerzel"], azimut_grad=bestes["azimut"], auge=bestes["auge"],
               blick_auf=bestes["blick_auf"], shift_mm=bestes["shift_mm"],
               shift_y=blender_shift_y(bestes["shift_mm"]), shift_ueber_grenze=False,
               neigung_grad=(0.0 if kamera["modus"] == MODUS_SHIFT else
                             shift_aus_ziel(bestes["auge"], bestes["blick_auf"])["neigung_grad"]),
               massgebend="haus_im_bild", durchlaeufe=0, vollstaendig=not ausschnitt,
               abstand_m=bestes["abstand"], fuellgrad=max(breite, hoehe), fuellgrad_breite=breite,
               fuellgrad_hoehe=hoehe, ausschnitt=ausschnitt, warnungen=(),
               begruendung=befund["satz"], gelaende_z=bestes["grund"],
               gebaeudehoehe_m=hi[2] - bestes["grund"])
    return {"kamera": neu, "box": stufe["box"], "haus_im_bild": befund}


def naeher_heran(auge, blick_auf, anteil) -> dict | None:
    """``{auge, ziel}`` im Grundriss, von wo das Haus gross genug wird: dieselbe Linie, nur näher (A1588).

    Halber Abstand heisst doppelte Grösse und vierfache Fläche. ``None``, wenn eine Angabe fehlt, das
    Haus schon genügt, gar nicht zu sehen ist oder die Kamera danach näher als :data:`WANDABSTAND_M`
    am Blickziel stünde.
    """
    try:
        a, z, anteil = [float(v) for v in auge[:2]], [float(v) for v in blick_auf[:2]], float(anteil)
        if len(a) != 2 or len(z) != 2 or not 0.0 < anteil < HAUS_ANTEIL_ZIEL:
            return None
    except (TypeError, ValueError):                    # fehlt, oder eine von Hand geänderte Mappe
        return None
    teil = math.sqrt(anteil / HAUS_ANTEIL_ZIEL)
    if not WANDABSTAND_M <= math.dist(a, z) * teil < math.inf:
        return None
    return {"auge": [round(z[i] + (a[i] - z[i]) * teil, 2) for i in range(2)], "ziel": z}


#: Wenn die Regeln im Grundriss kein Haus finden, dem die Kamera folgen dürfte (A1595).
SATZ_MAUER_FEHLT = ("Eine Mauer beim Haus ist nicht ganz im Bild. Gehört sie zum Haus: einen Standpunkt von Hand "
                    "setzen.")
#: Ganz wäre das Haus zu klein, darum läuft es über den Rand (A1714).
SATZ_ANGESCHNITTEN = ("Das Haus ist angeschnitten, weil es ganz zu klein im Bild stünde. Soll es ganz ins Bild: einen "
                      "Standpunkt von Hand setzen.")
#: Entwurf und Haus aus «Bestand» gelten als eines (A1799).
SATZ_ANGEBAUT = ("Der Entwurf ist an ein Haus aus «Bestand» angebaut, darum richtet sich das Bild nach beiden. Näher "
                 "heran geht es mit einem Standpunkt von Hand.")
SATZ_KEIN_KLARES_HAUS = ("Im Modell ist kein einzelnes Haus klar zu erkennen, darum richtet sich das Bild nach allem, "
                         "was gebaut ist.")

#: Die Richtung, aus der ein Kürzel blickt, wie sie in einem Satz steht.
VON_RICHTUNG = {
    "n": "Norden", "e": "Osten", "s": "Süden", "w": "Westen",
    "nNE": "Norden, leicht von Osten", "nNW": "Norden, leicht von Westen",
    "eEN": "Osten, leicht von Norden", "eES": "Osten, leicht von Süden",
    "sSE": "Süden, leicht von Osten", "sSW": "Süden, leicht von Westen",
    "wWS": "Westen, leicht von Süden", "wWN": "Westen, leicht von Norden",
}


def _satz_zu_klein(prozent) -> str:
    return f"Das Haus füllt nur {prozent} % des Bildes. Nächster Schritt: einen Standpunkt näher am Haus setzen."


def haus_befund_nachher(befund: dict, anteil: float, mauer_fehlt: bool | None = None) -> dict:
    """Der Befund, nachdem die Kamera einem Körper davor ausgewichen ist (A1640): Zahl und Satz gelten für das Bild.

    ``mauer_fehlt``: ob eine Mauer am Haus am neuen Ort angeschnitten ist; ``None`` lässt den Satz, wie er ist.
    """
    satz = re.sub(_satz_zu_klein("@").replace("@", r"\d+"), "", befund["satz"])
    if mauer_fehlt is not None:
        satz = satz.replace(SATZ_MAUER_FEHLT, "")
    genuegt = anteil >= HAUS_ANTEIL_URTEIL
    saetze = [" ".join(satz.split()), "" if genuegt or anteil < HAUS_ANTEIL_LEER else _satz_zu_klein(
        math.floor(anteil * 100)), SATZ_MAUER_FEHLT if mauer_fehlt else ""]
    return {**befund, "anteil": round(anteil, 4), "genuegt": genuegt, "satz": " ".join(filter(None, saetze))}


def _haus_befund(anteil: float, vorher: float, bestellt: str, wahl: dict | None = None, *,
                 nur_gemessen: bool = False, beschnitten: bool = False, ganz_von: str | None = None,
                 angebaut: bool = False) -> dict:
    """Was die Visbox zum Standpunkt sagt: Zahlen und ein kurzer Satz, leer wenn nichts zu sagen ist."""
    stufe = (wahl or {}).get("stufe") or {}
    weg, luecke = stufe.get("weggelassen") or 0, stufe.get("luecke_m")
    richtung = (wahl or {}).get("kuerzel") or bestellt
    saetze = []
    if richtung != bestellt:
        saetze.append(f"Von {VON_RICHTUNG[bestellt]} ist zu wenig vom Haus zu sehen, "
                      f"darum zeigt das Bild es von {VON_RICHTUNG[richtung]}.")
    if stufe.get("aehnliche"):
        saetze.append("Im Modell stehen mehrere ähnlich grosse Häuser; das Bild richtet sich nach einem davon. "
                      "Für ein anderes den Standpunkt von Hand setzen.")
    elif weg:
        saetze.append(f"{'Ein Teil des Modells liegt' if weg == 1 else f'{weg} Teile des Modells liegen'} "
                      f"mindestens {luecke:.0f} m neben dem Haus. Der Bildausschnitt richtet sich nur nach dem "
                      f"Haus.")
    if angebaut and not beschnitten and anteil >= HAUS_ANTEIL_LEER:
        saetze.append(SATZ_ANGEBAUT)
    genuegt = anteil >= HAUS_ANTEIL_URTEIL
    if anteil < HAUS_ANTEIL_LEER:
        saetze.append(f"Vom Haus ist aus {'dieser' if nur_gemessen else 'keiner'} Richtung "
                      f"{'fast nichts' if nur_gemessen else 'etwas'} zu sehen. Nächster Schritt: einen Standpunkt "
                      f"von Hand setzen.")
    elif not genuegt:
        # Abgerundet: Neben der Grenze von 20 % darf nicht «20 %» stehen.
        saetze.append(_satz_zu_klein(math.floor(anteil * 100)))
    if beschnitten and anteil >= HAUS_ANTEIL_LEER:
        saetze.append(SATZ_ANGESCHNITTEN)
        if ganz_von:
            saetze.append(f"Von {VON_RICHTUNG[ganz_von]} stünde es ganz im Bild.")
    return {"anteil": round(anteil, 4), "anteil_vorher": round(vorher, 4), "genuegt": genuegt,
            "nachgestellt": wahl is not None,
            "weggelassen": weg, "luecke_m": None if luecke is None else round(luecke, 1),
            "richtung": richtung, "richtung_bestellt": bestellt, "satz": " ".join(saetze)}
