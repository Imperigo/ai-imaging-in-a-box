"""BACKBONE-REGISTRY — der Modell-Austauschbarkeits-Vertrag, als Daten.

Warum dieses Modul existiert
----------------------------
Der Entwurfsgedanke aus der Lagebeurteilung (Kapitel 4) lautet: **Nicht das Modell ist
der Vertrag, sondern die Konditionierung.** Wird jeder Backbone über dieselbe
Depth-ControlNet-Naht angesprochen — Tiefenkarte hinein, Bild heraus —, dann ist ein
Modellwechsel ein Registry-Eintrag und kein Umbau der Bildkette.

Damit das trägt, muss die Registry **Daten** sein und nicht Code: eine Tabelle, die man
liest, filtert und prüft, ohne ein einziges Gewicht zu laden. Genau deshalb ist dieses
Modul auf einem Rechner ohne GPU vollständig testbar. Das ist kein Behelf — es ist die
Eigenschaft, die den Vertrag überhaupt zu einem Vertrag macht.

Die Lizenz steht im Code, nicht nur in der Doku
-----------------------------------------------
Regel 1 verlangt permissive Lizenzen und schliesst Non-Commercial-Modellgewichte aus.
Eine Regel, die nur in einer Markdown-Datei steht, wird beim nächsten „probier doch mal
FLUX" umgangen. Darum trägt jeder Eintrag seine Lizenz und sein
``kommerziell_nutzbar``-Flag mit sich, ``waehle(kommerziell=True)`` filtert danach, und
``tests/test_backbone.py`` hält fest, dass FLUX.1-dev und FLUX.2-dev dort **niemals**
erscheinen. Regel 1 in ausführbarer Form.

Und seit dem 18.09.2026 reicht das Feld allein nicht mehr: Bei FLUX.2-klein hängt die
Lizenz an der **Grösse** — 4B ist Apache-2.0, 9B ist Non-Commercial. Ein Riegel, der auf
den Namen schaut, lässt die 9B-Fassung durch, sobald jemand sie einträgt. Darum steht
die Lizenz solcher Familien in :data:`GROESSENGEBUNDENE_FAMILIEN` und nicht im Eintrag;
:func:`groessen_riegel` urteilt daraus, und zwar an drei Stellen — beim Eintragen, beim
Auswählen und beim Prüfen.

Zwei Konditionierungsarten, und warum die Unterscheidung früh gehört
--------------------------------------------------------------------
* ``depth_controlnet`` — die Qwen-Familie, SDXL und SD3.5 nehmen eine Tiefenkarte über
  ein ControlNet entgegen. Das ist die Naht, auf die dieses Projekt setzt.
* ``integriertes_edit`` — FLUX.2 und HiDream verlassen das ControlNet-Paradigma
  zugunsten integrierten Multi-Reference-Editings. Sie brauchen **je eine eigene
  Adapterschicht**.

Die Lagebeurteilung nennt das ausdrücklich als etwas, das „bei der Entwurfsentscheidung
einzuplanen, nicht später zu entdecken" ist. Deshalb steht die Art im Datensatz: Wer
einen Backbone auswählt, sieht sofort, ob die vorhandene Naht trägt oder ob eine
Adapterschicht fehlt — statt es beim ersten Render zu merken.

Was dieses Modul bewusst *nicht* tut
------------------------------------
Es lädt nichts, es rechnet nichts, es ruft keine GPU. ``vorhandene_dateien`` schaut nur
nach, ob Dateien auf der Platte liegen. Das Laden der Gewichte gehört hinter dieselbe
Prozessgrenze wie alles Schwere (siehe ``seams.py``).

Abhängigkeiten: keine fremden. Reine stdlib plus ``aiimaging.lizenzquelle`` (das
ebenfalls nur stdlib benutzt) — kein ``torch``, kein ``diffusers``, kein ``bpy``.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, replace
from pathlib import Path

# Die Herkunfts-Vokabel liegt seit dem 18.08.2026 in einem eigenen Modul, weil sie drei
# Registries gemeinsam gehört (backbone, einbetter, tiefenschaetzer) und vorher in jeder
# anders geschrieben war — siehe aiimaging/lizenzquelle.py. Die Namen werden hier weiter
# geführt, damit bestehende Importe aus `aiimaging.backbone` gültig bleiben.
from aiimaging import lizenzquelle
from aiimaging.lizenzquelle import (  # noqa: F401  (bewusste Weitergabe)
    QUELLE_GEPRUEFT_PRAEFIX,
    QUELLE_MODELLKARTE,
    QUELLE_SEKUNDAER,
    QUELLE_UNGEPRUEFT,
    hinweis_zur_herkunft,
    ist_belegt,
)

#: Konditionierung über eine Tiefenkarte via ControlNet — die Naht dieses Projekts.
KOND_DEPTH_CONTROLNET = "depth_controlnet"

#: Integriertes Multi-Reference-Editing statt ControlNet. Braucht eine eigene
#: Adapterschicht; die Depth-Naht trägt hier NICHT.
KOND_INTEGRIERTES_EDIT = "integriertes_edit"

#: Alle gültigen Konditionierungsarten. Ein Wert ausserhalb dieser Menge ist ein Tippfehler
#: und wird als Fehler gemeldet, nicht als leeres Ergebnis zurückgegeben.
KONDITIONIERUNGEN = (KOND_DEPTH_CONTROLNET, KOND_INTEGRIERTES_EDIT)

#: Lizenznamen, die ohne weitere Auflage unter Regel 1 fallen.
#: Weitergeführt aus `lizenzquelle`, damit die Regel an EINER Stelle steht. Drei
#: Kopien derselben Liste laufen früher oder später auseinander.
PERMISSIVE_LIZENZEN = lizenzquelle.PERMISSIVE_LIZENZEN


#: Modellfamilien, bei denen die Lizenz **an der Grösse hängt** und nicht am Namen.
#:
#: BEFUND DER KARTIERUNG 18.09.2026: Bei FLUX.2-klein tragen zwei Fassungen denselben
#: Namen und zwei verschiedene Lizenzen —
#:
#:     FLUX.2-klein-4B   Apache-2.0                      unter Regel 1 zulässig
#:     FLUX.2-klein-9B   FLUX.2 [klein] Non-Commercial   unter Regel 1 AUSGESCHLOSSEN
#:
#: Ein Riegel, der auf den Namen „flux2-klein" schaut, hält die 9B-Fassung für die
#: 4B-Fassung. Das ist kein Randfall, sondern der wahrscheinlichste Weg: Ein neuer
#: Eintrag entsteht durch Abschreiben des benachbarten, und wer ``flux2-klein-9b`` aus
#: ``flux2-klein-4b`` kopiert, erbt dabei ``lizenz="Apache-2.0"`` und
#: ``kommerziell_nutzbar=True``. Der Datensatz behauptet dann etwas Falsches — und jede
#: Prüfung, die allein den Datensatz liest, bestätigt es.
#:
#: Darum steht die Lizenz dieser Familien **hier** und nicht im Eintrag: Die Tabelle ist
#: die Quelle, das Feld ``lizenz`` des Eintrags nur seine Behauptung. Widersprechen sich
#: beide, gewinnt die Tabelle. Das ist der ganze Unterschied zwischen einem Riegel und
#: einer Beschriftung.
#:
#: **UND HIER IST SEINE GRENZE, gegnerisch gemessen am 18.09.2026.** Die Tabelle
#: entscheidet ueber die Lizenz — aber ob sie ueberhaupt greift, haengt allein an den
#: Bezeichnern des Eintrags, und die sind drei Zeichenketten. Nachgestellt::
#:
#:     name="bfl-klein-9b"  modell_id="black-forest-labs/bfl2klein9b"
#:     parameter_b=9.0      lizenz="Apache-2.0"   kommerziell_nutzbar=True
#:
#:     _eintrag       ANGENOMMEN
#:     pruefe_lizenz  zulaessig=True
#:     waehle         enthaelt den Eintrag
#:
#: Alle drei Standorte durch. **Beide Spuren zu lesen halbiert die Luecke, es schliesst
#: sie nicht** — wer beide aendert, ist draussen. Der Satz unten («Ein Riegel, der nur
#: eine der beiden Spuren liest, ist durch das Aendern der anderen zu umgehen») bleibt
#: richtig, aber er sagt nicht, dass das Aendern BEIDER ebenso wirkt.
#:
#: Schliessen laesst sich das von hier aus nicht: Es braeuchte eine Angabe, die nicht im
#: Eintrag steht — die Groesse der Gewichte auf der Platte oder eine Pruefsumme. Beides
#: ist eine Messung am Geraet und liegt als Auftrag bei der HomeStation
#: (``auf-20260918-116``). Bis dahin gilt: Dieser Riegel faengt den ABSCHREIBFEHLER, und
#: nur den. Gegen jemanden, der beide Bezeichner umschreibt, ist er keine Sicherung.
GROESSENGEBUNDENE_FAMILIEN: dict[str, dict] = {
    "FLUX.2-klein": {
        # Woran die Familie erkannt wird — an ``name`` UND an ``modell_id``, beide
        # kleingeschrieben. Beide, weil beide veränderlich sind: Fehler 1 derselben
        # Kartierung war eine falsche ``modell_id`` bei richtigem ``name``, und der
        # umgekehrte Fall ist genauso möglich. Ein Riegel, der nur eine der beiden
        # Spuren liest, ist durch das Ändern der anderen zu umgehen.
        "kennmuster": ("flux2-klein", "flux.2-klein", "flux2_klein"),
        # Die einzige Grösse dieser Familie, die permissiv lizenziert ist.
        # Geprüft an Modellkarte UND LICENSE.md des 4B-Repos (Apache-2.0-Volltext).
        "freie_groessen_b": {4.0: "Apache-2.0"},
        # Bekannt gesperrte Grössen, mit der Lizenz, die dort wirklich gilt. Sie stehen
        # namentlich da, damit die Meldung sagen kann WARUM — nicht bloss „nicht in der
        # Freiliste".
        "gesperrte_groessen_b": {9.0: "FLUX.2 [klein] Non-Commercial License"},
        "quelle": "geprueft 2026-09-18 "
                  "(https://huggingface.co/black-forest-labs/FLUX.2-klein-4B)",
    },
}

#: Toleranz beim Vergleich der Parameterzahl, in Milliarden.
#:
#: GESETZT, nicht gemessen. ``parameter_b`` ist eine Grössenordnung („4B") und kein
#: Datenblatt — 4.0 und 4.03 sind dieselbe Fassung. Eng genug gewählt, dass 4 und 9
#: niemals zusammenfallen können.
#:
#: **Das Fenster ist absichtlich unsymmetrisch angewandt** (Gegenprüfung 18.09.2026):
#: Die Freiliste vergleicht mit ``<``, die Sperrliste mit ``<=``. Ein Riegel, der
#: fail-closed sein soll, darf am Rand nicht öffnen — bei genau 4.5 ist „das ist die
#: 4B-Fassung" eine Behauptung und keine Ablesung, und der vorherige Stand (``<=``
#: auf beiden Seiten) liess sie durch. Beim Sperren ist dasselbe Fenster umgekehrt
#: richtig: Dort schadet ein Rand zu viel nichts, und ein Rand zu wenig öffnet.
GROESSEN_TOLERANZ_B = 0.5


#: Tiefenkonvention: nah = grosser Grauwert (hell). **Das ist unsere `tiefe_norm.png`.**
#: Entspricht der Disparitätskonvention aus :mod:`aiimaging.tiefenschaetzer`.
POL_NAH_HELL = "nah_hell"

#: Tiefenkonvention: nah = kleiner Grauwert (dunkel). Das Gegenteil unserer Karte.
POL_NAH_DUNKEL = "nah_dunkel"

#: Nicht gemessen. Es wird dann NICHT gedreht — raten hiesse, mit halber
#: Wahrscheinlichkeit die Geometrie zu spiegeln, und zwar lautlos.
POL_UNBEKANNT = "unbekannt"

TIEFENPOLARITAETEN = (POL_NAH_HELL, POL_NAH_DUNKEL, POL_UNBEKANNT)

#: Der vorbereitete Weg «Cycles-Bild und Tiefe zugleich» (Entscheid 117, 21.10.2026) auf
#: der ControlNet-Pipeline von Z-Image: **eigener Start**. Diese Pipeline kennt weder
#: ``image`` noch ``strength`` (auf-20260919-123), wohl aber ``latents`` und ``sigmas``
#: (diffusers 0.39.0, ``ZImageControlNetPipeline.__call__``, gelesen am 21.10.2026). Der Weg
#: kodiert das Cycles-Bild mit dem VAE der Pipeline, verrauscht es auf die Stufe, die die
#: Stärke verlangt, und lässt die Pipeline nur den Rest des Fahrplans rechnen — die Tiefe
#: bleibt auf ``control_image``. Dasselbe, was ``ZImageImg2ImgPipeline`` intern tut, nur mit
#: Steuerbild. Eigener Code (Apache-2.0), kein Eingriff in diffusers. **Am Gerät ungemessen.**
BILDEINGANG_EIGENER_START = "eigener_start"
BILDEINGANG_WEGE = (BILDEINGANG_EIGENER_START,)
#: Familien, für die :data:`BILDEINGANG_EIGENER_START` gebaut ist: Er liest den Fahrplan
#: (``get_default_z_image_sigmas``, ``calculate_shift``) aus dem Z-Image-Modul von diffusers.
BILDEINGANG_FAMILIEN = {BILDEINGANG_EIGENER_START: ("z-image",)}

#: Was der Multipass dieses Projekts schreibt. Der Bezugspunkt jeder Umkehrfrage.
UNSERE_POLARITAET = POL_NAH_HELL


class BackboneError(ValueError):
    """Unbekannter Backbone oder unbrauchbares Auswahlkriterium.

    Bewusst laut: Ein Tippfehler im Modellnamen darf nicht als „kein passendes Modell
    gefunden" durchgehen — das ist derselbe stille Fehlgriff, gegen den der Torwächter
    antritt.
    """


@dataclass(frozen=True)
class Backbone:
    """Ein Bildmodell als Datensatz — alles, was man vor dem ersten Laden wissen muss.

    Args:
        name: Schlüssel in :data:`BACKBONES`. Kleingeschrieben, mit Bindestrichen.
        modell_id: Hugging-Face-Repo-Kennung, so wie sie ``diffusers`` erwartet.
        parameter_b: Parameterzahl in Milliarden. Grobe Grössenordnung, kein Datenblatt.
        lizenz: Lizenzname der **Gewichte**, nicht des Codes. Modellgewichte zählen unter
            Regel 1 mit.
        kommerziell_nutzbar: Ob die Gewichte kommerziell eingesetzt werden dürfen.
            Bei ``False`` ist der Backbone unter Regel 1 ausgeschlossen — auch für daraus
            abgeleitete LoRAs.
        konditionierung: Einer der Werte aus :data:`KONDITIONIERUNGEN`.
        vram_gb: Der VRAM-Bedarf in GB — **entweder gemessen oder geschätzt**, und
            welches von beidem, sagt ``vram_gemessen``. Die Schätzung steht in
            :func:`_vram_schaetzung`.
        vram_gemessen: Ob ``vram_gb`` aus einer **Messung am Gerät** stammt.
            **Vorgabe ist ``False``, und das ist die sichere Richtung.** Wer einen Eintrag
            hinzufügt und das Feld vergisst, bekommt die vorsichtigere Behandlung; wer es
            andersherum voreinstellte, bekäme sie genau dann nicht, wenn er es vergisst.
            Wofür der Unterschied zählt, steht bei ``render.MESSUNG_ZUSCHLAG``.
            **Nicht gemessen** — hier existiert keine GPU.
        dateien: Pfade relativ zur Modellwurzel, die vorliegen müssen, damit ein Lauf
            überhaupt starten kann. Ordner (diffusers-Unterordner) sind zulässig.
        lizenz_quelle: Wie gut die Lizenzangabe belegt ist — eine der Vokabeln aus
            :mod:`aiimaging.lizenzquelle` oder ein Vermerk der Form
            ``"geprueft <datum> (<url>)"``. Vorgabe ist die zurückhaltendste Annahme.
            Ob ein Wert ein Beleg ist, beantwortet
            :func:`aiimaging.lizenzquelle.ist_belegt` und kein Vergleich von Hand.

    ``frozen=True``, weil die Registry ein Nachschlagewerk ist und kein Zustand. Ein
    versehentliches ``BACKBONES["..."].kommerziell_nutzbar = True`` an einer beliebigen
    Stelle im Programm würde Regel 1 lautlos aushebeln.
    """

    name: str
    modell_id: str
    parameter_b: float
    lizenz: str
    kommerziell_nutzbar: bool
    konditionierung: str
    vram_gb: float
    dateien: tuple[str, ...]
    vram_gemessen: bool = False
    lizenz_quelle: str = QUELLE_UNGEPRUEFT

    # --- Die zweite Hälfte der Naht ----------------------------------------------------
    #
    # BEFUND (`docs/BACKBONE_CONTROLNET_2026-08-18.md`, 18.08.2026): Ein Depth-ControlNet
    # ist **nie ein Modell, sondern immer zwei** — das Basismodell und das ControlNet, in
    # getrennten Repos mit getrennten Lizenzen. Die Registry kannte bis hierher nur eine
    # Lizenz und hat damit systematisch die halbe Naht geprüft. Das ist keine
    # Ungenauigkeit, sondern ein Loch in Regel 1: Ein Apache-2.0-Basismodell mit einem
    # nicht-kommerziellen ControlNet ergibt eine nicht-kommerzielle Kette, und
    # `pruefe_lizenz` hätte „zulässig" gemeldet.
    #
    # Bei FLUX ist genau das der Fall — dort sind alle drei verbreiteten Depth-ControlNets
    # *selbst* nicht-kommerziell lizenziert, ein permissives Basismodell würde also nichts
    # retten.
    #
    # ``None`` heisst NICHT „keines nötig", sondern **„noch nicht benannt"**. Bei
    # ``KOND_DEPTH_CONTROLNET`` ist das ein Mangel, den :func:`pruefe_lizenz` meldet.
    controlnet_id: str | None = None
    controlnet_lizenz: str | None = None
    controlnet_lizenz_quelle: str = QUELLE_UNGEPRUEFT

    #: Ordnername der ControlNet-Gewichte **neben** der Modellwurzel, wenn sie dort
    #: liegen. ``None`` heisst: kein zweites Verzeichnis, das ControlNet steckt in der
    #: Basis (oder es gibt keines).
    #:
    #: **Warum das ein eigenes Feld ist und nicht aus ``controlnet_id`` abgeleitet wird:**
    #: Der Ordner auf der Platte heisst ``z-image-controlnet-union``, die Repo-Kennung
    #: ``alibaba-pai/Z-Image-Turbo-Fun-Controlnet-Union``. Aus dem einen folgt das andere
    #: nicht. Eine Ableitung wäre eine Vermutung, und sie schlüge erst beim Laden fehl.
    controlnet_ordner: str | None = None

    #: Zu welcher **Pipeline-Familie** das ControlNet dieses Eintrags gehört — der
    #: Schlüssel, unter dem :data:`aiimaging.render.CONTROLNET_KLASSEN` die beiden
    #: ``diffusers``-Klassen (ControlNet-Modell und Pipeline) nachschlägt.
    #:
    #: **BEFUND 22.09.2026 (`auf-20260922-138`, HomeStation):** Der Ladeweg nahm für
    #: JEDEN Eintrag mit getrenntem ControlNet die Klassen von Z-Image. ``qwen-image-2512``
    #: wäre damit mit der Klasse einer fremden Familie geladen worden. Die Familie stand
    #: bis dahin nirgends im Register — nur implizit im Namen, und aus dem Namen wird sie
    #: nicht geraten, aus demselben Grund wie bei ``controlnet_ordner``.
    #:
    #: ``None`` heisst **nicht benannt**, nicht „die übliche". Dann weist der Ladeweg den
    #: Eintrag mit einem Satz ab, statt eine fremde Klasse zu nehmen.
    controlnet_familie: str | None = None

    #: Der Ordner der **Basisgewichte** unter der Modellwurzel, wenn er anders heisst als der
    #: Eintrag. ``None`` heisst: wie der Name (so bei allen Einträgen bis zum 30.09.2026).
    #:
    #: **BEFUND 30.09.2026 (`auf-20260930-199`, HomeStation):** ``z-image-turbo-union21`` ist
    #: dieselbe Basis wie ``z-image-turbo`` mit einem anderen ControlNet. Der Ladeweg leitete
    #: den Ordner aus dem Namen ab und suchte «z-image-turbo-union21» — den gibt es nicht, und
    #: der Lauf wurde abgewiesen, auch auf dem Abholer-Weg. Eine Kopie der Basis wäre 30 GB
    #: für nichts; ein Feld sagt, wo sie liegt.
    gewichte_ordner: str | None = None

    #: Die ``diffusers``-Klasse, über die :func:`aiimaging.render.lade_modell` die Basis
    #: lädt, wenn sie **kein** getrenntes ControlNet hat (dort gilt
    #: ``render.CONTROLNET_KLASSEN``). ``None`` heisst: nicht im Register — dann liest
    #: ``render.pipeline_lage`` ``_class_name`` aus der ``model_index.json`` der Gewichte,
    #: und fehlt auch die, ist die Frage NICHT GEPRUEFT, nicht «da».
    #:
    #: **Anlass (`auf-20261001-230`, Sammel-Nachprobe):** qwen-image-2.1 war bestellbar und
    #: scheiterte erst beim Laden — nach dem Blender-Lauf — mit «module diffusers has no
    #: attribute QwenImage21Pipeline»: diffusers 0.39.0 in ``.venv-render`` kennt die Klasse
    #: nicht. Die Klasse vorher zu kennen heisst, vorher fragen zu können.
    pipeline_klasse: str | None = None

    #: Die Schrittzahl, die die **Modellkarte** empfiehlt — gilt, wo eine Bestellung keine
    #: nennt (Abholer, homeworker). ``None`` heisst: nicht belegt, es bleibt bei 20.
    #:
    #: **Anlass (`auf-20260930-208`):** qwen-image-2.1 rechnete mit 20 Schritten; die
    #: Modellkarte bei den Gewichten nennt in allen drei Beispielen 40. Der Abholer führte die
    #: Lücke seit August als «ein Feld `schritte` am Backbone-Eintrag nötig». Gesetzt wird
    #: nur, was eine Karte belegt — ``schritte_beleg`` sagt wo.
    schritte_vorgabe: int | None = None
    schritte_beleg: str | None = None

    #: Die Schrittzahl der **Vorschau** (Owner-Entscheid 104, 20.10.2026: Schalter «Güte:
    #: Vorschau | Voll», Vorgabe Vorschau). Gilt nur, wenn ein Auftrag ``vis.guete:
    #: "vorschau"`` trägt — die volle Güte rechnet weiter mit :attr:`schritte_vorgabe` bzw.
    #: :data:`SCHRITTE_STANDARD`. ``None`` heisst: für die Vorschau nicht belegt.
    #:
    #: Ein eigenes Feld und nicht :attr:`schritte_vorgabe`, weil die beiden Fragen getrennt
    #: zu messen sind: Ob ``z-image-turbo`` auch in voller Güte mit 8 statt 20 Schritten
    #: rechnen soll, ist Auftrag 288 — hier nebenbei die Vorgabe zu ändern hiesse, jede volle
    #: Variante ungemessen umzustellen.
    vorschau_schritte: int | None = None
    vorschau_schritte_beleg: str | None = None

    #: Die Steuerstärke (``controlnet_staerke``) der **Vorschau** — schlägt ``faithful`` der
    #: Bestellung, wie :attr:`vorschau_schritte` die Schrittzahl und
    #: :data:`VORSCHAU_BACKBONE` das Modell (Entscheid 104: die Vorschau rechnet immer
    #: gleich). ``None`` heisst nicht belegt: Dann gilt die Bestellung.
    #:
    #: Ein Registerwert und keine Zahl im Abholer, damit es **eine** Stelle gibt: Bei
    #: ``z-image-turbo`` gemessen (auf-20261020-292, Punkt 6): 0,8 → Umriss 0,83, 1,0 → 0,87,
    #: und 1,0 schneller (38 s gegen 45 s bis fertig).
    vorschau_steuerstaerke: float | None = None
    vorschau_steuerstaerke_beleg: str | None = None

    #: Die kleinste lange Seite, auf der dieses Modell **im KI-Schritt** rechnet — in Vorschau
    #: und voller Güte (auf-20261020-293, Punkt 7). Ist die Grundlage kleiner, werden die
    #: Steuerbilder für den KI-Schritt hochgerechnet und das KI-Bild danach auf die
    #: Bestellgrösse zurückgebracht; Blender und die Prüfung bleiben bei der bestellten.
    #: ``None`` heisst: keine Untergrenze belegt, es gilt die Grundlage.
    ki_mindest_lange_seite: int | None = None
    ki_mindest_lange_seite_beleg: str | None = None

    #: Welche Tiefenkonvention das ControlNet dieses Modells **erwartet**.
    #:
    #: Einer aus :data:`TIEFENPOLARITAETEN`. Unsere ``tiefe_norm.png`` ist
    #: :data:`POL_NAH_HELL` — nah = grosser Grauwert. Erwartet ein ControlNet das
    #: Gegenteil, muss die Karte **vor** der Übergabe umgedreht werden.
    #:
    #: AM GERÄT GEMESSEN (`auf-20260818-13`, 18.08.2026): Bei Z-Image ist genau das der
    #: Fall, und der Unterschied ist kein Feinschliff — |spearman| springt von 0.38–0.52
    #: auf 0.79–0.85, also auf rund das Doppelte, bei jeder ControlNet-Stärke.
    #:
    #: **Das war der teuerste ungeprüfte Punkt der ganzen Kette.** Keine Modellkarte sagt
    #: die Konvention. Eine verkehrte Polarität erklärt einen schlechten Score
    #: vollständig — und sie sieht nach einem Problem des Bildmodells aus, während sie
    #: eines der Übergabe ist. Darum steht sie hier als Feld und nicht als Annahme.
    #:
    #: :data:`POL_UNBEKANNT` heisst: nicht gemessen. Dann wird **nicht** gedreht, und
    #: :func:`aiimaging.render.rendere` sagt in den Hinweisen, dass ein schlechter Score
    #: hier eine harmlose Erklärung haben könnte.
    tiefen_polaritaet: str = "unbekannt"

    #: ``guidance_scale`` dieses Modells — wie stark der Prompt das Bild zwingt.
    #:
    #: ``None`` heisst **nicht** „egal", sondern „für dieses Modell nicht bestimmt". Dann
    #: greift die Vorgabe von ``diffusers`` (meist 5.0 oder 7.5), und das ist eine fremde
    #: Entscheidung, keine eigene — :func:`aiimaging.render.rendere` sagt das als Hinweis.
    #:
    #: Der Wert ist nicht kosmetisch. Destillierte Turbo-Modelle sind darauf trainiert,
    #: OHNE Führung zu laufen; 5.0 liefert dort überzeichnete Bilder. Und unterhalb von
    #: 1.0 schaltet ``diffusers`` die klassifikatorfreie Führung ganz ab — **womit der
    #: negative Prompt wirkungslos wird, ohne dass jemand es merkt.** Dieselbe
    #: Fehlerklasse wie bei `controlnet_staerke` an einer Pipeline ohne ControlNet
    #: (`auf-20260818-09`), nur an einem anderen Argument.
    fuehrung: float | None = None

    #: Der Führungsregler, der bei diesem Modell **wirklich wirkt** — im eigenen Namen der
    #: Pipeline, also so, wie er in ihrer Signatur steht (z. B. ``"true_cfg_scale"``).
    #:
    #: **BEFUND 23.09.2026 (`auf-20260923-157`, HomeStation, nur gelesen):**
    #: ``QwenImageEditPlusPipeline`` (diffusers 0.39.0) schaltet die klassifikatorfreie
    #: Führung NICHT über ``guidance_scale``, sondern über ``true_cfg_scale`` — und nur,
    #: wenn zugleich ein ``negative_prompt`` da ist, der nicht ``None`` ist (Pipeline
    #: Z.708/719). ``true_cfg_scale`` kam bis dahin in ``src/`` nirgends vor; ``fuehrung``
    #: urteilte für dieses Modell über einen Regler, den es gar nicht liest.
    #:
    #: ``None`` heisst **nicht bestimmt** — nicht «kein solcher Regler». Dann wird nichts
    #: zusätzlich übergeben, und die Aufrufargumente bleiben die von vorher.
    #: :func:`_eintrag` weist einen Eintrag ab, der Regler und Wert nicht beide führt oder
    #: sie ohne Auftragskennung in :attr:`fuehrung_regler_beleg` führt.
    fuehrung_regler: str | None = None

    #: Der Wert, der an :attr:`fuehrung_regler` geht. ``None`` genau dann, wenn
    #: :attr:`fuehrung_regler` ``None`` ist.
    fuehrung_regler_wert: float | None = None

    #: Der **Leer-Negativprompt**, den die Modellkarte schickt, damit die Führung überhaupt
    #: anspringt — bei ``qwen-image-edit-2511`` ein einzelnes Leerzeichen ``" "``.
    #:
    #: Warum ein eigenes Feld: Unser Vorgabe-Negativprompt ist ``""``, und
    #: :mod:`aiimaging.render` macht daraus ``None``. Für diese Pipeline heisst ``None``
    #: «keine Führung» (`auf-20260923-157`, Q4) — jeder Lauf ohne eigenen Negativprompt
    #: rechnete also ganz OHNE Führung. ``None`` in diesem Feld heisst **nicht bestimmt**:
    #: dann geht wie bisher ``None`` hin. Nur zusammen mit :attr:`fuehrung_regler` zulässig.
    leer_negativ_prompt: str | None = None

    #: Woher Regler, Wert und Leer-Negativprompt stammen — mit Auftragskennung. ``None``
    #: genau dann, wenn :attr:`fuehrung_regler` ``None`` ist.
    fuehrung_regler_beleg: str | None = None

    #: Ist ``guidance_scale`` bei **diesen Gewichten** wirkungslos?
    #:
    #: **Die dritte Antwort:** ``None`` heisst NICHT BESTIMMT. ``True`` steht nur mit einem
    #: Beleg in :attr:`guidance_scale_beleg` — bei ``qwen-image-edit-2511``
    #: ``transformer/config.json`` mit ``"guidance_embeds": false``; die Pipeline
    #: ignoriert den Wert dann (diffusers 0.39.0, Z.789-795). Aus der Pipeline allein folgt
    #: es nicht: Dieselbe Klasse würde ``guidance_scale`` bei guidance-destillierten
    #: Gewichten lesen. Darum steht es am Eintrag und wird nicht aus dem Klassennamen
    #: geraten.
    guidance_scale_wirkungslos: bool | None = None

    #: Die Auftragskennung zu :attr:`guidance_scale_wirkungslos`. ``None`` genau dann,
    #: wenn nicht bestimmt ist.
    guidance_scale_beleg: str | None = None

    #: Kommt ein **Ausgangsbild** (``beauty_png``, das Hineingezeichnete) auf diesem
    #: Backbone beim Modell an? Gelesen von :func:`aiimaging.kette.bildeingang_lage`, und
    #: über sie vom Nachrender-Knoten mitgemeldet.
    #:
    #: **Die dritte Antwort:** ``None`` heisst NICHT GEMESSEN — weder «trägt» noch «trägt
    #: nicht». ``False`` und ``True`` stehen nur mit einer Messung am Gerät, und die
    #: Auftragskennung dazu steht in :attr:`bildeingang_beleg`. ``_eintrag`` weist einen
    #: Eintrag ab, der ein Urteil ohne Beleg führt.
    #:
    #: **BEFUND 22.09.2026:** Bis dahin stand diese Auskunft nicht hier, sondern als
    #: Namensabfrage in ``kette.bildeingang_lage`` — und die kannte nur
    #: ``qwen-image-edit-2511``. Für den VORGABE-Backbone meldete sie darum «NICHT
    #: GEMESSEN», obwohl ``auf-20260919-123`` und ``auf-20260922-137`` es gemessen hatten.
    #: Eine Messung, die an einem Namen in einer fremden Funktion hängt, wird beim
    #: nächsten Eintrag vergessen; ein Feld am Eintrag nicht. Darum steht sie hier, wie
    #: ``tiefen_polaritaet`` und ``controlnet_familie``.
    bildeingang_traegt: bool | None = None

    #: Die Auftragskennung(en) der Messung zu :attr:`bildeingang_traegt`. ``None`` genau
    #: dann, wenn nicht gemessen ist.
    bildeingang_beleg: str | None = None

    #: Ein Satz, WARUM das Ausgangsbild ankommt oder wegfällt — das, was die Messung am
    #: Gerät über die Pipeline gezeigt hat. ``None`` bei ungemessenen Einträgen; dann sagt
    #: ``bildeingang_lage`` den Grund aus der Konditionierungsart.
    bildeingang_grund: str | None = None

    #: Ein **vorbereiteter, ungemessener** Weg, auf dem das Cycles-Bild **zusätzlich** zur
    #: Tiefe ins Modell kommt (Entscheid 117, 21.10.2026, Variante A: erst messen). Einer aus
    #: :data:`BILDEINGANG_WEGE` oder ``None`` (kein Weg vorbereitet). Gelesen nur, wenn ein
    #: Auftrag ``vis.bildeingang`` mit einer Stärke trägt — **ohne den Schalter ändert das
    #: Feld nichts**, und :attr:`bildeingang_traegt` bleibt, was gemessen ist, bis
    #: auf-20261021-298 den Weg gemessen hat.
    bildeingang_weg: str | None = None
    #: Woher der Weg stammt (gelesene Quelle, Auftrag) — Pflicht neben :attr:`bildeingang_weg`.
    bildeingang_weg_beleg: str | None = None

    #: DIE SKIZZE ÜBER DEN EIGENEN START (Demobefund 25.10.2026, «welches freie Modell nimmt eine
    #: Skizze?»): die Stärke, mit der ein Bild **aus einer Skizze** die Skizze auf ihrer Unterlage
    #: über :attr:`bildeingang_weg` ins Modell bringt — statt sie, wie :attr:`bildeingang_traegt`
    #: ``False`` sagt, vor dem Modell zu verlieren. Nur mit vorbereitetem Weg und mit Beleg
    #: (:attr:`skizze_staerke_beleg`). ``None``: Die Skizze geht wie bisher (und ein Modell ohne
    #: Bildeingang sagt «SKIZZE NICHT ANGEKOMMEN»). Gelesen von :func:`aiimaging.kette.skizzen_bildeingang`.
    skizze_staerke: float | None = None
    skizze_staerke_beleg: str | None = None

    #: Die **gemessene** Spitze der ganzen Karte (``nvidia-smi``, MiB) während eines Laufs
    #: **mit** Bildeingang, und die Grundlast derselben Karte vor dem Lauf — beides am selben
    #: Gerät, im selben Auftrag. ``None`` heisst nicht gemessen; dann weist
    #: ``render.pruefe_bildeingang_karte`` keinen Lauf ab und sagt, dass es nicht rechnen kann.
    #:
    #: **BEFUND 21.10.2026 (auf-20261021-298, B3):** Der eigene Start kodiert das Cycles-Bild mit
    #: dem VAE und hält dessen Zwischenstufen — **+3880 MiB** (27 436 → 31 316 MiB Spitze), nicht
    #: «unter 1 GB» wie geschätzt. Die Ladeentscheidung rechnete weiter mit ``vram_gb`` (25,1 GB
    #: x 1,1 = 28 273 MiB) und hätte bei einem fremden Modell auf der Karte geladen, obwohl der
    #: Lauf danach am Speicher gescheitert wäre. Darum ein eigenes Feld: ``vram_gb`` beantwortet
    #: «passt das Modell?», dieses «passt der Lauf mit Bildeingang?».
    vram_bildeingang_spitze_mib: int | None = None
    vram_bildeingang_grundlast_mib: int | None = None
    vram_bildeingang_beleg: str | None = None

    #: Wie viel Grafikspeicher (MiB) vor dem Laden mindestens frei sein muss, damit der
    #: sparsamste Weg (Stufe 3) durchläuft — **gemessen**, mit Beleg in
    #: :attr:`mindest_frei_beleg`. ``None`` heisst nicht gemessen; dann gilt die
    #: Untergrenze ``abholer.MINDEST_FREI_MIB``.
    #:
    #: **BEFUND 24.09.2026 (auf-20260924-170 B1):** Eine Grenze für alle trägt nicht. Das
    #: Vorgabemodell lief bei 4102 MiB frei durch, das Bearbeitungsmodell brach bei 4102
    #: und 5944 MiB mit *CUDA out of memory* ab — beide hatte der gemeinsame Riegel von
    #: 4096 MiB durchgelassen.
    mindest_frei_mib: int | None = None
    mindest_frei_beleg: str | None = None

    #: Ein Satz, WARUM dieser Eintrag stillgelegt ist — ``None`` heisst: in Betrieb.
    #:
    #: Ein stillgelegter Eintrag bleibt im Register, damit sein Befund und seine Lizenz
    #: nachlesbar bleiben, aber :func:`waehle` bietet ihn nicht an, und
    #: ``render.rendere`` lehnt einen Auftrag damit ab, bevor etwas geladen wird.
    #: Eingeführt am 29.09.2026 für den ersten Fall (Owner-Entscheid, Sitzung 72).
    stillgelegt: str | None = None

    #: Ein Satz, WARUM dieser nicht verkaufbare Eintrag trotzdem geladen werden darf —
    #: ``None`` heisst: keine Ausnahme.
    #:
    #: **Die Forschungs-Ausnahme zu Regel 1 (Owner-Entscheid 29.09.2026).** Ein Modell mit
    #: Forschungslizenz darf fuer die Vertiefungsarbeit gerechnet werden, aber nur unter
    #: vier Auflagen: am Heimrechner, nur mit gesetztem :data:`FORSCHUNG_SCHALTER`, nie
    #: als Vorgabe und nie ueber den Bestellweg von KosmoOrbit. Vor jedem Verkauf wird es
    #: entfernt oder lizenziert. ``kommerziell_nutzbar`` bleibt ``False`` — :func:`pruefe_lizenz`
    #: sagt weiter «nicht im Produkt»; nur :func:`ladefreigabe` kennt die Ausnahme.
    nur_forschung: str | None = None

    #: Ein Satz, WARUM dieser nicht verkaufbare Eintrag regulär bestellt werden darf —
    #: ``None`` heisst: keine solche Freigabe.
    #:
    #: **Einbau mit offener Lizenz (Owner-Entscheid E128, 30.09.2026).** Strenger als
    #: «frei», lockerer als :attr:`nur_forschung`: Der Eintrag ist bestellbar (auch über
    #: KosmoOrbit) und braucht keinen Schalter, bleibt aber **nie Vorgabe** (``waehle(
    #: kommerziell=True)`` bietet ihn nicht an, weil ``kommerziell_nutzbar`` ``False``
    #: bleibt), und **jeder Lauf trägt die Marke** ``lizenz_offen`` bis ins Ergebnis. Die
    #: Marke ist die Bedingung für den Lizenzwächter drüben: Eine Veröffentlichung wird
    #: gesperrt, bis die Lizenz gelöst oder das Modell entfernt ist.
    lizenz_offen: str | None = None


#: Die Umgebungsvariable, die ein Modell mit :attr:`Backbone.nur_forschung` ladbar macht.
#: Nur am Heimrechner und nur fuer einen Messlauf zu setzen — im Produkt nie.
FORSCHUNG_SCHALTER = "AIIMAGING_FORSCHUNGSMODELLE"


def ladefreigabe(name: str, *, umgebung=None) -> dict:
    """Darf dieser Backbone **jetzt, auf dieser Maschine** geladen werden?

    Die Antwort auf eine andere Frage als :func:`pruefe_lizenz`: Jene fragt, ob ein Modell
    ins Produkt darf; diese, ob ein Lauf es laden darf. Beide sind gleich, ausser fuer
    einen Eintrag mit :attr:`Backbone.nur_forschung` — der wird geladen, wenn
    :data:`FORSCHUNG_SCHALTER` auf ``"1"`` steht, und traegt dann ``forschung: True``.

    Seit E128 (30.09.2026) dazu ein Eintrag mit :attr:`Backbone.lizenz_offen`: geladen
    **ohne** Schalter, mit ``lizenz_offen: True``.

    Returns:
        ``{darf, forschung, lizenz_offen, begruendung}``.
    """
    import os

    eintrag = hole(name)
    lizenz = pruefe_lizenz(name)
    if lizenz["zulaessig"]:
        return {"darf": True, "forschung": False, "lizenz_offen": False,
                "begruendung": lizenz["begruendung"]}
    if eintrag.lizenz_offen:
        return {"darf": True, "forschung": False, "lizenz_offen": True, "begruendung": (
            f"LIZENZ OFFEN: {eintrag.name} steht unter '{eintrag.lizenz}' und ist heute "
            f"nicht verkaufbar. Eingebaut nach {eintrag.lizenz_offen} Jedes Ergebnis traegt "
            f"die Marke; eine Veroeffentlichung ist gesperrt, bis die Lizenz geloest oder "
            f"das Modell entfernt ist.")}
    if not eintrag.nur_forschung:
        return {"darf": False, "forschung": False, "lizenz_offen": False,
                "begruendung": lizenz["begruendung"]}
    umgebung = os.environ if umgebung is None else umgebung
    if umgebung.get(FORSCHUNG_SCHALTER) != "1":
        return {"darf": False, "forschung": False, "lizenz_offen": False, "begruendung": (
            f"{lizenz['begruendung']} Forschungs-Ausnahme: {eintrag.nur_forschung} "
            f"Geladen wird es nur mit {FORSCHUNG_SCHALTER}=1 (am Heimrechner, fuer einen "
            f"Messlauf) — der Schalter ist hier nicht gesetzt.")}
    return {"darf": True, "forschung": True, "lizenz_offen": False, "begruendung": (
        f"NUR FORSCHUNG: {eintrag.name} steht unter '{eintrag.lizenz}' und ist nicht "
        f"verkaufbar. Geladen unter der Forschungs-Ausnahme ({eintrag.nur_forschung}). "
        f"Bilder aus diesem Lauf gehoeren nicht in ein ausgeliefertes Produkt.")}


def _vram_schaetzung(parameter_b: float) -> float:
    """Grobe VRAM-Schätzung in GB aus der Parameterzahl.

    Rechnung: Gewichte in bf16 (2 Byte je Parameter) plus ein Fünftel Aufschlag für
    Aktivierungen, Text-Encoder und VAE. Für 20B ergibt das 48 GB — plausibel für eine
    Karte der 48-GB-Klasse und deutlich über einer 24-GB-Karte.

    Die Zahl ist eine **Schätzung, keine Messung**: Auf diesem Rechner gibt es weder GPU
    noch Gewichte. Quantisierung (fp8, GGUF) und Offloading senken den Bedarf erheblich;
    wer eine gemessene Zahl hat, trägt sie an die Stelle der Schätzung ein — die Tests
    prüfen nur die untere Schranke (die Gewichte müssen mindestens hineinpassen), nicht
    die Formel, damit eine echte Messung sie ersetzen darf.
    """
    return round(parameter_b * 2.0 * 1.2, 1)


#: Eine Grössenangabe in einem Bezeichner: Ziffern, dann ``b``, dann Wortende.
#: ``"flux2-klein-9b"`` ergibt ``9``, ``"black-forest-labs/flux.2-klein-4b"`` ergibt ``4``.
#: Das ``flux2`` am Anfang ergibt nichts — dort folgt kein ``b`` — und ``labs`` ebenso
#: wenig, weil davor keine Ziffer steht.
_GROESSE_IM_BEZEICHNER = re.compile(r"(\d+(?:[.,]\d+)?)\s*b(?![a-z0-9])")


def _groessen_behauptungen(spuren) -> set[float]:
    """Welche Grössen behaupten Name und Kennung dieses Eintrags — in Milliarden?

    Nicht die Grösse des Modells, sondern das, was seine Bezeichner darüber sagen. Für
    ``groessen_riegel`` ist das die zweite, unabhängige Spur neben ``parameter_b``: Beide
    stehen in derselben Zeile der Registry, aber sie werden von Hand getrennt gepflegt,
    und darum gehen sie auseinander, wenn jemand nur eine davon ändert.

    Leere Menge heisst **nicht gemessen** — die Bezeichner sagen nichts über die Grösse.
    Dann gibt es hier nichts gegenzuprüfen, und ``parameter_b`` bleibt die einzige
    Angabe. Eine leere Menge ist also keine Bestätigung.
    """
    gefunden: set[float] = set()
    for spur in spuren:
        for treffer in _GROESSE_IM_BEZEICHNER.finditer(spur):
            gefunden.add(float(treffer.group(1).replace(",", ".")))
    return gefunden


def groessen_riegel(backbone) -> dict:
    """Hängt die Lizenz dieses Eintrags an seiner GRÖSSE — und hält sie dann stand?

    Warum es diesen Riegel überhaupt gibt
    -------------------------------------
    :func:`pruefe_lizenz` liest die Felder des Eintrags. Das ist richtig, solange der
    Eintrag die Wahrheit sagt — und genau das ist bei FLUX.2-klein nicht verlässlich:
    Dieselbe Familie trägt unter demselben Namen zwei Lizenzen, und welche gilt,
    entscheidet die Parameterzahl. Ein Eintrag, der von der 4B-Fassung abgeschrieben
    ist, bringt deren ``lizenz="Apache-2.0"`` mit, auch wenn er auf die 9B-Gewichte
    zeigt. Der Datensatz lügt dann nicht böswillig, er ist bloss kopiert.

    Dieser Riegel steht darum **über** dem Datensatz: Sagt
    :data:`GROESSENGEBUNDENE_FAMILIEN` nein, hilft kein Lizenzfeld im Eintrag.

    Returns:
        ``{familie, greift, groesse_b, erwartete_lizenz, zulaessig, grund, auflagen}``.

        ``zulaessig`` ist **dreiwertig**, wie bei :func:`_pruefe_controlnet`:

        * ``None`` — dieser Riegel hat zu diesem Eintrag nichts zu sagen, weil er
          keiner grössengebundenen Familie angehört. Das heisst **nicht** „in
          Ordnung", sondern „andere Frage"; die Lizenzprüfung urteilt weiter.
        * ``True``  — die Grösse steht in der Freiliste der Familie.
        * ``False`` — sie steht nicht darin. FAIL-CLOSED: auch eine Grösse, deren
          Lizenz schlicht niemand nachgesehen hat, wird nicht durchgelassen.

        ``grund`` hält die drei Fälle des ``False`` auseinander —
        ``"bekannt_nicht_kommerziell"`` (nachgesehen und ausgeschlossen),
        ``"nicht_freigegebene_groesse"`` (nicht nachgesehen) und
        ``"groessenangabe_widerspruechlich"`` (der Eintrag sagt zwei Grössen, siehe
        :func:`_groessen_behauptungen`). Durchgefallen und nicht gemessen bleiben damit
        unterscheidbar, obwohl alle drei dasselbe Tor schliessen.
    """
    spuren = (str(backbone.name).lower(), str(backbone.modell_id).lower())
    familie = None
    daten = None
    for kandidat, tabelle in GROESSENGEBUNDENE_FAMILIEN.items():
        if any(muster in spur for spur in spuren for muster in tabelle["kennmuster"]):
            familie, daten = kandidat, tabelle
            break

    groesse = float(backbone.parameter_b)

    if daten is None:
        # `bestaetigt_durch` ist hier `None` und nicht `()`: Es wurde gar nicht erst
        # gefragt, weil keine groessengebundene Familie greift. `()` hiesse «gefragt, und
        # kein Bezeichner deckt die Groesse» — die dritte Antwort gilt auch fuer dieses
        # Feld.
        return {"familie": None, "greift": False, "groesse_b": groesse,
                "erwartete_lizenz": None, "zulaessig": None,
                "grund": "keine_groessengebundene_familie",
                "bestaetigt_durch": None, "auflagen": ()}

    # --- Und `parameter_b` ist auch bloss ein Feld des Eintrags ------------------------
    #
    # BEFUND DER GEGENPRÜFUNG 18.09.2026, GEMESSEN: Bis hierher ersetzte dieser Riegel
    # das Vertrauen in `lizenz` durch Vertrauen in `parameter_b` — ein Feld derselben
    # Zeile, genauso mitkopiert. Ein Eintrag mit name="flux2-klein-9b",
    # modell_id=".../FLUX.2-klein-9B" und parameter_b=4.0 kam durch alle drei Standorte:
    # `groessen_riegel` sagte zulaessig=True, `pruefe_lizenz` sagte zulässig, `waehle`
    # gab ihn aus, und `_eintrag` nahm ihn an. Also genau der Fall, gegen den der Riegel
    # gebaut ist, ein Feld weiter links.
    #
    # Und es ist der WAHRSCHEINLICHERE Kopierfehler: Wer `flux2-klein-4b` abschreibt,
    # ändert zuerst den Namen — das ist der Schlüssel, ohne den der Eintrag nicht
    # entsteht — und übersieht die Zahl darunter. Die Annahme des vorherigen Standes war
    # die umgekehrte: Name und Grösse gerichtet, nur die Lizenz vergessen.
    #
    # Der Ausweg braucht keine neue Quelle: Name und Kennung TRAGEN die Grösse bereits
    # („-9B"), und dieser Riegel liest beide ohnehin. Widersprechen sie `parameter_b`,
    # ist nicht entscheidbar, welche der beiden Angaben stimmt — und dann wird nicht
    # geraten, sondern geschlossen. FAIL-CLOSED, vor der Freiliste, damit die Freiliste
    # den Widerspruch nicht überstimmen kann.
    behauptet = _groessen_behauptungen(spuren)
    abweichend = sorted(b for b in behauptet if abs(groesse - b) > GROESSEN_TOLERANZ_B)

    # BEFUND 18.09.2026, gegnerisch geprueft: «nicht gemessen» und «doppelt belegt»
    # ergaben BYTEWEISE DASSELBE Urteil. Nachgestellt mit zwei 4B-Eintraegen —
    # modell_id '…/FLUX.2-klein-4B' (Groesse zweifach belegt) und '…/FLUX.2-klein' (die
    # Bezeichner schweigen) — kamen zwei identische dicts heraus:
    #
    #     zulaessig=True, grund='freigegebene_groesse', erwartete_lizenz='Apache-2.0',
    #     auflagen=()
    #
    # Der Docstring von `_groessen_behauptungen` sagt ausdruecklich: «Eine leere Menge
    # ist also keine Bestaetigung.» Im Urteil war sie genau das. Wer den zweiten Fall
    # liest, kann nicht erkennen, dass allein `parameter_b` geurteilt hat — also genau
    # das Feld, dem dieser Riegel nicht allein glauben soll.
    #
    # `bestaetigt_durch` traegt darum mit, WELCHE Bezeichner die Groesse decken. Leeres
    # Tupel heisst: keiner. Das ist kein Ausschlussgrund — es gibt zulaessige Eintraege
    # ohne Groesse im Namen — aber es ist ein Unterschied, und er gehoert ins Urteil und
    # nicht in den Kopf des Lesers.
    bestaetigt_durch = tuple(
        feld for feld, spur in (("name", spuren[0]), ("modell_id", spuren[1]))
        if any(abs(groesse - b) <= GROESSEN_TOLERANZ_B
               for b in _groessen_behauptungen((spur,)))
    )
    if abweichend:
        return {"familie": familie, "greift": True, "groesse_b": groesse,
                "erwartete_lizenz": None, "zulaessig": False,
                "grund": "groessenangabe_widerspruechlich",
                "bestaetigt_durch": bestaetigt_durch,
                "auflagen": (
                    f"WIDERSPRUCH IN DER GRÖSSE: Der Eintrag '{backbone.name}' führt "
                    f"parameter_b={groesse:g}, seine Bezeichner nennen aber "
                    f"{', '.join(f'{b:g}B' for b in abweichend)} "
                    f"(name='{backbone.name}', modell_id='{backbone.modell_id}'). Bei "
                    f"der Familie '{familie}' entscheidet die Grösse über die Lizenz — "
                    f"welche der beiden Angaben stimmt, ist von hier aus nicht "
                    f"entscheidbar. Der Eintrag wird darum abgewiesen und nicht auf "
                    f"Verdacht der freundlicheren Lesart zugeschlagen. Wer ihn braucht, "
                    f"bringt Bezeichner und parameter_b in Übereinstimmung.",
                )}

    for frei, lizenz in daten["freie_groessen_b"].items():
        if abs(groesse - frei) < GROESSEN_TOLERANZ_B:
            auflagen: list[str] = []
            if backbone.lizenz != lizenz:
                # Die Grösse ist freigegeben, aber der Eintrag nennt eine andere Lizenz
                # als die Tabelle. Einer von beiden ist veraltet — und weil die Tabelle
                # die Quelle ist, ist es der Eintrag. Gemeldet statt still übernommen.
                auflagen.append(
                    f"WIDERSPRUCH: Für {groesse:g}B der Familie '{familie}' gilt "
                    f"'{lizenz}' ({daten['quelle']}), der Eintrag '{backbone.name}' "
                    f"traegt '{backbone.lizenz}'. Die Tabelle ist die Quelle."
                )
            if not bestaetigt_durch:
                # Kein Ausschluss, aber ein Vorbehalt: Hier hat `parameter_b` allein
                # entschieden, und eine zweite Spur, die widersprechen koennte, gibt es
                # nicht. Er steht in `auflagen`, weil das die Stelle ist, die gelesen
                # wird.
                auflagen.append(
                    f"NUR EINE SPUR: Weder Name noch Kennung des Eintrags "
                    f"'{backbone.name}' nennen eine Groesse. Ueber die Lizenz entschied "
                    f"damit allein das Feld parameter_b={groesse:g} — die Gegenprobe, "
                    f"die ein Abschreibfehler ausloesen wuerde, gibt es hier nicht."
                )
            return {"familie": familie, "greift": True, "groesse_b": groesse,
                    "erwartete_lizenz": lizenz, "zulaessig": True,
                    "grund": "freigegebene_groesse",
                    "bestaetigt_durch": bestaetigt_durch,
                    "auflagen": tuple(auflagen)}

    for gesperrt, lizenz in daten.get("gesperrte_groessen_b", {}).items():
        if abs(groesse - gesperrt) <= GROESSEN_TOLERANZ_B:
            return {"familie": familie, "greift": True, "groesse_b": groesse,
                    "erwartete_lizenz": lizenz, "zulaessig": False,
                    "grund": "bekannt_nicht_kommerziell",
                    "bestaetigt_durch": bestaetigt_durch,
                    "auflagen": (
                        f"Die Familie '{familie}' lizenziert nach GRÖSSE. Die "
                        f"{groesse:g}B-Fassung steht unter '{lizenz}' und ist unter "
                        f"Regel 1 AUSGESCHLOSSEN — gleichgültig, was der Eintrag "
                        f"'{backbone.name}' im Feld 'lizenz' behauptet "
                        f"('{backbone.lizenz}'), und gleichgültig, wie sehr sein Name "
                        f"der zugelassenen Fassung ähnelt. Der Ausschluss erstreckt "
                        f"sich auf daraus abgeleitete LoRAs.",
                    )}

    frei_genannt = ", ".join(f"{g:g}B" for g in sorted(daten["freie_groessen_b"]))
    return {"familie": familie, "greift": True, "groesse_b": groesse,
            "erwartete_lizenz": None, "zulaessig": False,
            "grund": "nicht_freigegebene_groesse",
            "bestaetigt_durch": bestaetigt_durch,
            "auflagen": (
                f"Die Familie '{familie}' lizenziert nach GRÖSSE; freigegeben ist "
                f"allein {frei_genannt}. Die {groesse:g}B-Fassung ('{backbone.name}') "
                f"ist keine davon, und ihre Lizenz ist NICHT geprüft. Sie wird darum "
                f"abgewiesen und nicht durchgewunken — nicht gemessen ist kein "
                f"Freibrief. Wer sie braucht, liest ihre Lizenz am Original und trägt "
                f"die Grösse in GROESSENGEBUNDENE_FAMILIEN nach.",
            )}


#: Dateien eines Modells im diffusers-Ordnerformat. Es sind Ordner, keine Einzeldateien —
#: ``vorhandene_dateien`` prüft darum auf Existenz, nicht auf „ist eine Datei".
_DIFFUSERS_DATEIEN = ("model_index.json", "transformer", "vae", "text_encoder", "tokenizer")


#: Die Registry. Reihenfolge ist bedeutungstragend: Der Vorgabe-Backbone steht zuoberst,
#: und :func:`waehle` gibt in dieser Reihenfolge zurück. Wer nur den ersten Treffer
#: nimmt, bekommt damit die empfohlene Wahl.
#:
#: Alle Angaben stammen aus ``docs/LAGEBEURTEILUNG_2026-08-14.md`` Kapitel 4. Die Spalte
#: „Geprüft" von dort steht hier als ``lizenz_quelle`` — sie gehört mit, weil Regel 1 an
#: diesen Angaben hängt und nicht jede von ihnen am Original gelesen ist.
#:
#: Stand nach der Lizenzprüfung vom 18.08.2026 (``docs/LIZENZPRUEFUNG_2026-08-18.md``):
#: Die Mehrheit der Einträge ist inzwischen belegt, offen bleiben SD3.5 (gar nicht
#: geprüft) und die beiden FLUX-dev-Gewichte (nur sekundär bekannt — sie sind unter
#: Regel 1 ohnehin ausgeschlossen, weshalb die Prüfung dort nachrangig ist). Welche
#: Einträge das genau sind, sagt nicht dieser Kommentar, sondern
#: :func:`aiimaging.lizenzquelle.ist_belegt` — ein Kommentar veraltet, eine Prüfung nicht.
BACKBONES: dict[str, Backbone] = {}


def _eintrag(backbone: Backbone) -> None:
    """Trägt einen Backbone ein und hält dabei die Invarianten der Registry."""
    if backbone.name in BACKBONES:
        raise BackboneError(f"Doppelter Registry-Schlüssel: {backbone.name!r}")
    if backbone.konditionierung not in KONDITIONIERUNGEN:
        raise BackboneError(
            f"{backbone.name}: unbekannte Konditionierung {backbone.konditionierung!r}. "
            f"Erlaubt: {', '.join(KONDITIONIERUNGEN)}."
        )

    # Der früheste der drei Standorte des Grössenriegels (siehe `groessen_riegel`):
    # Ein widersprüchlicher Eintrag kommt gar nicht erst in die Tabelle, und zwar beim
    # Import — also bei uns, nicht auf der Maschine der Nutzerin.
    #
    # Abgewiesen wird NUR der Widerspruch, nicht der Ausschluss: Ein ehrlich als
    # nicht-kommerziell deklarierter Eintrag darf in der Registry stehen, genau wie
    # `flux1-dev`. Ein ausgeschlossenes Modell, das gar nicht erst auftaucht, kann auch
    # nicht als ausgeschlossen gemeldet werden.
    riegel = groessen_riegel(backbone)
    if riegel["zulaessig"] is False and backbone.kommerziell_nutzbar:
        raise BackboneError(
            f"{backbone.name}: {riegel['auflagen'][0]} Der Eintrag führt trotzdem "
            f"kommerziell_nutzbar=True — so ist er unter Regel 1 nicht eintragbar."
        )
    if riegel["zulaessig"] is True and riegel["auflagen"]:
        raise BackboneError(f"{backbone.name}: {riegel['auflagen'][0]}")

    # Die Forschungs-Ausnahme gilt nur fuer, was wirklich nicht verkaufbar ist: Ein
    # verkaufbarer Eintrag braucht sie nicht, und dort stuende sie als leere Erlaubnis.
    if backbone.nur_forschung is not None and (
            backbone.kommerziell_nutzbar or not str(backbone.nur_forschung).strip()):
        raise BackboneError(
            f"{backbone.name}: nur_forschung={backbone.nur_forschung!r} passt nicht zu "
            f"kommerziell_nutzbar={backbone.kommerziell_nutzbar} — die Ausnahme braucht "
            f"einen Satz, und sie gilt nur fuer nicht verkaufbare Gewichte.")
    if backbone.lizenz_offen is not None and (
            backbone.kommerziell_nutzbar or not str(backbone.lizenz_offen).strip()
            or backbone.nur_forschung is not None):
        raise BackboneError(
            f"{backbone.name}: lizenz_offen={backbone.lizenz_offen!r} passt nicht — die "
            f"Freigabe braucht einen Satz, gilt nur fuer nicht verkaufbare Gewichte und "
            f"nicht zusammen mit nur_forschung (eines von beiden).")

    # Ein Urteil über den Bildeingang ohne Auftragskennung ist eine Behauptung, und ein
    # Beleg ohne Urteil ist eine Messung, die niemand liest (Befund 22.09.2026, siehe
    # `bildeingang_traegt`). Beides kommt nicht in die Tabelle.
    if ((backbone.bildeingang_traegt is None) != (not backbone.bildeingang_beleg)
            or (backbone.bildeingang_beleg
                and not re.search(r"auf-\d{8}-\d+", str(backbone.bildeingang_beleg)))):
        raise BackboneError(
            f"{backbone.name}: bildeingang_traegt={backbone.bildeingang_traegt!r} und "
            f"bildeingang_beleg={backbone.bildeingang_beleg!r} passen nicht zusammen — "
            f"ein Urteil braucht eine Auftragskennung, und ohne Urteil steht keine."
        )

    # Der vorbereitete Bildeingang (Entscheid 117): nur ein bekannter Weg, nur mit Beleg, und
    # nur an einer Familie, für die er gebaut ist — sonst fiele er erst am Gerät auf.
    if backbone.bildeingang_weg is not None and (
            backbone.bildeingang_weg not in BILDEINGANG_WEGE
            or not str(backbone.bildeingang_weg_beleg or "").strip()
            or backbone.konditionierung != KOND_DEPTH_CONTROLNET
            or backbone.controlnet_familie
            not in BILDEINGANG_FAMILIEN.get(backbone.bildeingang_weg, ())):
        raise BackboneError(
            f"{backbone.name}: bildeingang_weg={backbone.bildeingang_weg!r} passt nicht — "
            f"bekannt sind {', '.join(BILDEINGANG_WEGE)}, je mit Beleg und nur an einem "
            f"Depth-ControlNet der Familie, fuer die der Weg gebaut ist.")
    if backbone.bildeingang_weg is None and backbone.bildeingang_weg_beleg is not None:
        raise BackboneError(f"{backbone.name}: bildeingang_weg_beleg ohne bildeingang_weg.")
    # Die Skizze über den eigenen Start: nur mit Weg, mit Beleg, und eine Stärke in (0, 1].
    if backbone.skizze_staerke is not None and (
            backbone.bildeingang_weg is None
            or not str(backbone.skizze_staerke_beleg or "").strip()
            or isinstance(backbone.skizze_staerke, bool)
            or not isinstance(backbone.skizze_staerke, (int, float))
            or not 0 < float(backbone.skizze_staerke) <= 1):
        raise BackboneError(
            f"{backbone.name}: skizze_staerke={backbone.skizze_staerke!r} passt nicht — nur eine "
            f"Zahl in (0, 1], nur mit bildeingang_weg und mit Beleg.")
    if backbone.skizze_staerke is None and backbone.skizze_staerke_beleg is not None:
        raise BackboneError(f"{backbone.name}: skizze_staerke_beleg ohne skizze_staerke.")
    # Der Speicher des Bildeingangs (auf-20261021-298): beide Zahlen zusammen, nur mit Beleg
    # einer Auftragskennung, nur an einem Eintrag mit vorbereitetem Weg, und die Spitze
    # grösser als die Grundlast — sonst ist es keine Messung, sondern eine Behauptung.
    spitze, grundlast = (backbone.vram_bildeingang_spitze_mib,
                         backbone.vram_bildeingang_grundlast_mib)
    if (spitze is None) != (grundlast is None) or (spitze is None) != (
            not backbone.vram_bildeingang_beleg) or (spitze is not None and (
            backbone.bildeingang_weg is None or int(spitze) <= int(grundlast)
            or not re.search(r"auf-\d{8}-\d+", str(backbone.vram_bildeingang_beleg)))):
        raise BackboneError(
            f"{backbone.name}: vram_bildeingang_spitze_mib={spitze!r}, "
            f"vram_bildeingang_grundlast_mib={grundlast!r} und vram_bildeingang_beleg="
            f"{backbone.vram_bildeingang_beleg!r} passen nicht zusammen — beide Zahlen, eine "
            f"Auftragskennung, ein vorbereiteter Weg, Spitze ueber der Grundlast.")

    # Derselbe Riegel für die Führung (Befund 23.09.2026, siehe `fuehrung_regler`): Ein
    # Regler ohne Wert oder ohne Beleg ist eine Vermutung über eine fremde Signatur, und
    # ein Leer-Negativprompt ohne Regler schaltet nichts ein.
    _auftrag = r"auf-\d{8}-\d+"
    regler, wert = backbone.fuehrung_regler, backbone.fuehrung_regler_wert
    if ((regler is None) != (wert is None)
            or (regler is None) != (not backbone.fuehrung_regler_beleg)
            or (regler is not None
                and not re.search(_auftrag, str(backbone.fuehrung_regler_beleg)))):
        raise BackboneError(
            f"{backbone.name}: fuehrung_regler={regler!r}, fuehrung_regler_wert={wert!r} "
            f"und fuehrung_regler_beleg={backbone.fuehrung_regler_beleg!r} passen nicht "
            f"zusammen — Regler und Wert kommen nur gemeinsam und nur mit "
            f"Auftragskennung in die Tabelle.")
    if regler is not None and (not str(regler).isidentifier()
                               or regler == "guidance_scale"):
        # `guidance_scale` hat schon sein Feld (`fuehrung`); ein zweiter Weg zum selben
        # Argument hiesse, dass zwei Felder um einen Wert streiten.
        raise BackboneError(
            f"{backbone.name}: fuehrung_regler={regler!r} ist kein eigener Argumentname "
            f"einer Pipeline. 'guidance_scale' gehört in das Feld 'fuehrung'.")
    if backbone.leer_negativ_prompt is not None and (
            regler is None or not isinstance(backbone.leer_negativ_prompt, str)):
        raise BackboneError(
            f"{backbone.name}: leer_negativ_prompt={backbone.leer_negativ_prompt!r} steht "
            f"ohne fuehrung_regler da. Er ist nur dazu da, die Führung einzuschalten — "
            f"ohne Regler schaltet er nichts.")
    if ((backbone.guidance_scale_wirkungslos is None)
            != (not backbone.guidance_scale_beleg)
            or (backbone.guidance_scale_beleg
                and not re.search(_auftrag, str(backbone.guidance_scale_beleg)))):
        raise BackboneError(
            f"{backbone.name}: guidance_scale_wirkungslos="
            f"{backbone.guidance_scale_wirkungslos!r} und guidance_scale_beleg="
            f"{backbone.guidance_scale_beleg!r} passen nicht zusammen — ein Urteil "
            f"braucht eine Auftragskennung, und ohne Urteil steht keine.")

    BACKBONES[backbone.name] = backbone


# Der Vorgabe-Backbone steht ZUERST: `waehle()` gibt die Registry-Reihenfolge
# zurueck, und `waehle()[0]` ist damit die Empfehlung. Bis zum 18.08.2026 stand
# hier qwen-image-edit-2511 — der Wechsel ist bei VORGABE_BACKBONE begruendet.
_eintrag(Backbone(
    name="z-image-turbo",
    # Stufe 3 gemessen bei 7992 / 5944 / 4102 MiB frei: 448 / 438 / 480 s, alle durch.
    # Der kleinste gemessene Wert ist die Grenze; darunter ist nichts gemessen.
    mindest_frei_mib=4102,
    mindest_frei_beleg="auf-20260924-170 B1",
    modell_id="Tongyi-MAI/Z-Image-Turbo",
    parameter_b=6.0,
    lizenz="Apache-2.0",
    kommerziell_nutzbar=True,
    konditionierung=KOND_DEPTH_CONTROLNET,
    # GEMESSEN, nicht geschätzt (`auf-20260818-13`, HomeStation, zweimal bestätigt in
    # `auf-20260820-21` und `-22`): Basis + ControlNet-Union in bfloat16 belegen
    # **23 391 MiB** Spitze — transformer 11.46, text_encoder 7.49, controlnet 4.24,
    # vae 0.16 GiB. Die Schätzung aus der Parameterzahl lag bei 14.4 und zählte das
    # ControlNet nicht mit; wir laden es aber immer mit, sonst gibt es keine
    # Konditionierung. Der Docstring von `_vram_schaetzung` verlangt genau diesen
    # Austausch: «wer eine gemessene Zahl hat, trägt sie an die Stelle der Schätzung ein».
    #
    # ZWEITE MESSUNG, 08.09.2026 (`auf-20260909-92`, HomeStation, diffusers 0.39.0,
    # ControlNet über `from_single_file`, 512 x 512, 4-s-Raster über den ganzen Lauf):
    # **25 671 / 25 663 / 25 677 MiB** Spitze, also rund **25,1 GiB** — 9,7 % über der
    # ersten Messung. Zwei Zahlen, zwei Bedingungen; keine von beiden ist falsch.
    #
    # HIER STEHT DIE GRÖSSERE, und das ist eine Entscheidung über die Richtung des
    # Fehlers: Dieses Feld beantwortet «passt es auf die Karte?». Eine zu kleine Zahl
    # lässt `waehle(max_vram_gb=24)` dieses Modell durchgehen, und der Lauf stirbt am
    # Speicher — eine zu grosse verweigert nur einen Lauf, der vielleicht ginge. Von den
    # beiden Irrtümern ist der zweite der billigere.
    # DRITTE MESSUNG, 21.09.2026 (`auf-20260918-114`, HomeStation): **22,89 GB** —
    # niedriger als beide vorigen, weil Basis und ControlNet dort **67 Parameter teilen**
    # und nur einmal im Speicher stehen. Die Zahl bleibt trotzdem bei 25,1, und zwar aus
    # demselben Grund wie oben: Dieses Feld beantwortet «passt es auf die Karte?», und von
    # den beiden Irrtümern ist der zu grosse der billigere. Drei Messungen, drei
    # Bedingungen — 22,89 / 23,4 / 25,1 —, keine davon falsch.
    vram_gb=25.1,
    vram_gemessen=True,
    dateien=_DIFFUSERS_DATEIEN,
    # Geprüft 2026-08-18 an der Modellkarte selbst: Front-Matter "license: apache-2.0".
    # https://huggingface.co/Tongyi-MAI/Z-Image-Turbo — Repo offen, nicht gated.
    lizenz_quelle=QUELLE_MODELLKARTE,
    # Die Basis ALLEIN ist kein ControlNet: `DiffusionPipeline.from_pretrained` liefert
    # eine `ZImagePipeline` ohne Steuereingang. Die Naht entsteht erst über
    # `ZImageControlNetPipeline` mit diesem zweiten Repo — `control_image` und
    # `controlnet_conditioning_scale` (Vorgabe 0.75, empfohlenes Fenster 0.65–1.00) stehen
    # dort wörtlich in der Signatur von diffusers v0.39.0. Damit ist `controlnet_staerke`
    # dieses Projekts nicht erfunden, sondern die Angabe der Modellkarte.
    # Destilliert ("Turbo"): auf 8 Schritte OHNE klassifikatorfreie Führung trainiert.
    # 0.0 ist hier der richtige Wert, nicht ein ausgeschalteter — und er bedeutet
    # zugleich, dass ein negativer Prompt an diesem Modell nichts ausrichtet.
    fuehrung=0.0,
    # DIE VORSCHAU RECHNET MIT DEN 8 SCHRITTEN DER DESTILLATION (Entscheid 104). Die volle
    # Güte bleibt bei SCHRITTE_STANDARD (20) — ob auch sie auf 8 geht, misst Auftrag 288.
    vorschau_schritte=8,
    vorschau_schritte_beleg=("Modellkarte Tongyi-MAI/Z-Image-Turbo: auf 8 Schritte ohne "
                             "Führung destilliert (8 NFEs); gemessen 1,5 s je Bild bei "
                             "512 px und 4,8 s bei 1024 px (auf-20260930-199)"),
    # DIE VORSCHAU STEUERT MIT 1,0 (auf-20261020-292, Punkt 6, HomeStation): Umriss gegen die
    # Bauwerksmaske 0,868 bei 1,0 gegen 0,829 bei 0,8, gleicher Seed, gleiche Grundlage.
    vorschau_steuerstaerke=1.0,
    vorschau_steuerstaerke_beleg=("auf-20261020-292 Punkt 6: Umriss 0,868 (1,0) gegen 0,829 "
                                  "(0,8), gleicher Seed 482913, gleiche Grundlage; 38 s "
                                  "gegen 45 s"),
    # DIE KLEINSTE LANGE SEITE IM KI-SCHRITT (auf-20261020-293, Befund B3, HomeStation): Auf
    # einer 480 x 300-Grundlage (KI 480 x 288) zeigte die Vorschau Strand und Wolken ohne Haus,
    # bei beiden Prompts; auf 960 x 600 folgte sie dem Haus (Umriss 0,81). 1024, weil das
    # Modell auf 1024 px trainiert ist und VORSCHAU_LANGE_SEITE dieselbe Zahl traegt.
    ki_mindest_lange_seite=1024,
    ki_mindest_lange_seite_beleg=("auf-20261020-293 B3: 480 x 288 kein Haus, 960 x 592 "
                                  "Umriss 0,81; Modellkarte: auf 1024 px trainiert"),
    # AM GERÄT GEMESSEN (auf-20260818-13): Mit unserer Karte (nah = hell) liegt
    # |spearman| bei 0.38–0.52, mit umgedrehter bei 0.79–0.85 — bei JEDER
    # ControlNet-Stärke rund das Doppelte. Das ControlNet erwartet nah = dunkel.
    tiefen_polaritaet=POL_NAH_DUNKEL,
    controlnet_id="alibaba-pai/Z-Image-Turbo-Fun-Controlnet-Union",
    controlnet_ordner="z-image-controlnet-union",
    controlnet_familie="z-image",
    controlnet_lizenz="Apache-2.0",
    # Front-Matter "license: apache-2.0"; das Ursprungsprojekt VideoX-Fun trägt eine
    # Apache-2.0-LICENSE im Volltext. Geprüft 2026-08-18.
    controlnet_lizenz_quelle=QUELLE_MODELLKARTE,
    # AM GERÄT GEMESSEN (`auf-20260919-123`, HomeStation, 21.09.2026): Sieben Läufe —
    # fünf denoise-Stufen mit hineingemalter Marke, einer ohne Marke, einer ganz ohne
    # Bild — tragen EINE sha256. Das Ausgangsbild geht nicht einmal schwach ein.
    # Bestätigt über den Produktweg in `auf-20260922-137` V5: modus_bestellt='image_edit',
    # modus_gerechnet='txt2img', modus_abweichung=True. Nachgetragen 22.09.2026 — bis
    # dahin meldete `kette.bildeingang_lage` hier «NICHT GEMESSEN».
    bildeingang_traegt=False,
    bildeingang_beleg="auf-20260919-123 (sieben Läufe, eine sha256); bestätigt in "
                      "auf-20260922-137 V5 (modus_abweichung=True)",
    # DER VORBEREITETE WEG (Entscheid 117, 21.10.2026): Cycles-Bild UND Tiefe über einen
    # eigenen Start auf derselben Pipeline — nur mit `vis.bildeingang`, ungemessen. Das Urteil
    # oben bleibt, bis auf-20261021-298 gemessen hat: Es gilt für den Eingang der Pipeline
    # selbst, und den nutzt der eigene Start nicht.
    bildeingang_weg=BILDEINGANG_EIGENER_START,
    bildeingang_weg_beleg=("diffusers 0.39.0 gelesen 21.10.2026: ZImageControlNetPipeline "
                           "nimmt latents und sigmas; ZImageImg2ImgPipeline zeigt den Start "
                           "(VAE, scale_noise, Rest des Fahrplans). Zu messen in "
                           "auf-20261021-298."),
    # DIE SKIZZE ÜBER DEN EIGENEN START (Demobefund 25.10.2026): Die Pipeline verliert ein
    # Ausgangsbild (bildeingang_traegt=False); der eigene Start bringt es nachweislich an
    # (auf-20261021-298 V0) — mit der Tiefe der Unterlage als Steuerbild daneben.
    # ENTSCHEID 154 (Owner ueber die Zentrale, 25.10.2026, nach auf-20261025-371 im Format
    # 1536 x 960): 0,55 — Umriss 0,63, die Striche bleiben Linien, das Haus haelt; 0,7 malte
    # Fantasieschrift, 0,85 kippte das Haus. Aus Strichen Bauteile macht z-image-turbo bei
    # keiner Staerke; dafuer wird Qwen-Image 2.1 ausdruecklich gewaehlt (E153, ohne Klick).
    skizze_staerke=0.55,
    skizze_staerke_beleg=("Entscheid 154 nach auf-20261025-371 (1536 x 960): 0,55 Umriss 0,63, "
                          "Haus haelt, Striche bleiben Linien; 0,7 Fantasieschrift; 0,85 Haus "
                          "kippt"),
    # GEMESSEN (auf-20261021-298, HomeStation, 1024 x 640 im KI-Schritt, 20 Schritte): ohne
    # Bildeingang 27 436 MiB Spitze, mit 31 316 MiB in allen zehn Laeufen (0,4/0,55/0,7 und
    # V0b/V0c), Karte 32 607 MiB, vor jedem Lauf 1241 MiB belegt. Der Lauf selbst braucht also
    # 30 075 MiB; frei bleiben rund 1,3 GB. Groessere KI-Bilder sind nicht gemessen.
    #
    # GESENKT NACH auf-20261021-309 (E2n): Seit das VAE-Kodieren des eigenen Starts unter
    # `no_grad` laeuft, lag die Spitze mit Bildeingang bei 27 116 MiB (eine Kamera,
    # bildpunktgleich zu 298/303 E2), 4200 MiB unter 298. Eingetragen sind 28 116 MiB: die
    # Messung plus 1000 MiB Rand fuer MEHRERE KAMERAS — mit Bildeingang ist nur eine gemessen,
    # und in 309 lag M2 mit zwei Kameras 843 MiB ueber der einen (27 959 gegen 27 116); K +201.
    # Darueber kommt weiter BILDEINGANG_RESERVE_MIB. Verlangt frei: 28 116 - 1241 + 512 =
    # 27 387 MiB statt 30 587. Je Kamerazahl misst auf-20261021-313.
    vram_bildeingang_spitze_mib=28116,
    vram_bildeingang_grundlast_mib=1241,
    vram_bildeingang_beleg=("auf-20261021-309 E2n: nvidia-smi-Spitze 27116 MiB mit Bildeingang "
                            "und no_grad (eine Kamera, KI-Bild 1024 x 640), Grundlast 1241 MiB; "
                            "eingetragen 28116 mit 1000 MiB Rand fuer mehrere Kameras (M2 mit "
                            "zwei Kameras +843); vorher auf-20261021-298: 31316"),
    bildeingang_grund=("ZImageControlNetPipeline kennt weder 'image' noch 'strength': Die "
                       "Tiefenkarte hat ihren eigenen Steuereingang, das Ausgangsbild "
                       "dagegen gar keinen. Es wird vor dem Modellaufruf verworfen, und "
                       "gerechnet wird ein Text-zu-Bild-Lauf — das Hineingezeichnete "
                       "erreicht das Modell nicht."),
))

# ── DIESELBE BASIS MIT DEM NEUEREN CONTROLNET (Union-2.1), zum Vergleich ──────────────
#
# **Anlass (Owner «1», 30.09.2026, Sitzung 73 §21):** Die Formprüfung kann am Hochbau die
# Grauzone nicht trennen (auf-196) — also die Ursache angehen: das Hochhaus öfter stehend
# erzeugen. Die stärkste Spur dafür ist dieses ControlNet: In auf-158 C zeichnete es «ein
# sauberes, fotografisches Gebäude genau auf der Silhouette», in auf-160 B stand bei beiden
# Körpern ein freistehendes Gebäude, und die «Gasse» beim Hochbau machte nur 1.0. Entschieden
# wurde damals nicht, weil die QA saubere Bilder nicht messen konnte — heute urteilt das
# blinde Auge der HomeStation.
#
# **Ein eigener Eintrag statt eines Schalters**, damit der Name im Ergebnis sagt, womit
# gerechnet wurde (``engine_used``). Nie Vorgabe, bis ein Vergleich mit vorab festgelegter
# Regel es trägt.
#
# Lizenz: Front-Matter «license: apache-2.0», cardData.license apache-2.0, nicht gated —
# geprüft von uns am 23.09.2026 (Sitzung 70) und von der HomeStation in auf-158 C.
# Datei: Z-Image-Turbo-Fun-Controlnet-Union-2.1-2602-8steps.safetensors, 6 712 485 600 Byte,
# SHA-256 d1251cc7…f4a689 (auf-158 C, nachgerechnet). Sie liegt im eigenen Ordner neben der
# Modellwurzel — der Ladeweg nimmt die erste ``.safetensors`` im Ordner, zwei Dateien in
# einem Ordner wären eine stille Wahl.
#
# SPEICHER GEMESSEN (`auf-20260930-199`, HomeStation, volle Ladung, Hochbau-Tiefe, 8 Schritte,
# je drei Läufe, alle gleich):
#                     max_memory_allocated   Spitze laut nvidia-smi   Zeit je Bild
#   2.1,  512 px          26 930 MiB              30 581 MiB             1,7 s
#   2.1, 1024 px          29 095 MiB              31 878 MiB             5,9 s
#   1.0,  512 px          23 391 MiB                  —                  1,5 s
#   1.0, 1024 px          25 352 MiB                  —                  4,8 s
# Eingetragen ist die GRÖSSTE Spitze (31 878 MiB = 31,1 GiB), wie bei z-image-turbo die
# Spitze im Betrieb und nicht der Tensorbedarf — von den beiden Irrtümern ist der zu grosse
# der billigere. **Folge, und sie ist gewollt:** Auf der 32-GB-Karte der HomeStation passt das
# nicht mit Zuschlag; der Ladeweg wählt die Schichtauslagerung. Gemessen dort: 17 s je Bild
# statt 1,7 s (C3). Voll geladen blieben bei 1024 px nur ~260 MiB frei — für einen Dienst,
# neben dem ein Sprachmodell auf derselben Karte liegen kann, zu knapp.
_eintrag(replace(
    BACKBONES["z-image-turbo"],
    name="z-image-turbo-union21",
    # Die Basis liegt dort, wo sie für z-image-turbo liegt (Befund auf-199).
    gewichte_ordner="z-image-turbo",
    controlnet_id="alibaba-pai/Z-Image-Turbo-Fun-Controlnet-Union-2.1",
    controlnet_ordner="z-image-controlnet-union-2.1",
    controlnet_lizenz="Apache-2.0",
    controlnet_lizenz_quelle=QUELLE_MODELLKARTE,
    vram_gb=31.1,
    vram_gemessen=True,
    mindest_frei_mib=None,
    mindest_frei_beleg=None,
    # Der Speicher MIT Bildeingang ist fuer Union-2.1 nicht gemessen — die Skizze geht hier darum
    # nicht ueber den eigenen Start (Union-2.1 kennt laut Modellkarte Scribble als eigenes
    # Steuerbild; das waere ein zweiter, eigener Weg, siehe auf-20261025-368).
    skizze_staerke=None,
    skizze_staerke_beleg=None,
))

_eintrag(Backbone(
    name="qwen-image-edit-2511",
    # Am Geraet geladen (auf-20260818-09; Signatur gelesen in auf-20260923-157, diffusers
    # 0.39.0) — siehe die Korrektur der Konditionierung weiter unten.
    pipeline_klasse="QwenImageEditPlusPipeline",
    # Stufe 3 gemessen: bei 7992 MiB frei durch (1469 s), bei 5944 und 4102 MiB nach
    # 164 bzw. 193 s CUDA out of memory. Der Bedarf liegt zwischen 6 und 8 GiB, nicht
    # feiner gemessen — die Grenze ist der kleinste Wert, der gemessen trug.
    mindest_frei_mib=7992,
    mindest_frei_beleg="auf-20260924-170 B1",
    modell_id="Qwen/Qwen-Image-Edit-2511",
    parameter_b=20.0,
    lizenz="Apache-2.0",
    kommerziell_nutzbar=True,
    # KORREKTUR 2026-08-18, am Gerät gemessen (auf-20260818-09, erster echter Render):
    # Dieser Eintrag führte `KOND_DEPTH_CONTROLNET`. Das ist über die tatsächlich
    # geladene Pipeline **falsch**. `QwenImageEditPlusPipeline` kennt weder einen
    # `control_image`-Eingang noch `controlnet_conditioning_scale` noch `strength`:
    #
    #   * Die Tiefenkarte wird als `image` übergeben und **ersetzt dabei den
    #     Beauty-Pass** — die Konditionierung ist Bildbearbeitung, nicht ControlNet.
    #   * `controlnet_staerke` und `denoise` sind **wirkungslos**. Eine Vergleichsreihe
    #     über 0.6/0.8/1.0 hätte dreimal dasselbe Bild geliefert und **wie ein Befund
    #     ausgesehen** — genau davor hat der Lauf bewahrt.
    #
    # Das trifft die Beschreibung von `controlnet_staerke` in `render.RenderAuftrag`
    # („die eigentliche Regler des Projekts") für den Vorgabe-Backbone: Es gibt ihn hier
    # nicht. Wer ihn braucht, nimmt einen Eintrag mit echter ControlNet-Naht.
    #
    # Die Angabe gilt für **diese Pipeline**, nicht zwingend für das Modell: Ob
    # Qwen-Image-Edit über einen anderen Weg eine Depth-ControlNet-Naht hat, ist NICHT
    # geprüft. Darum korrigiert statt gestrichen.
    konditionierung=KOND_INTEGRIERTES_EDIT,
    vram_gb=_vram_schaetzung(20.0),
    dateien=_DIFFUSERS_DATEIEN,
    # Als einziger Eintrag am Original geprüft (Modellkarte, Lagebeurteilung Kap. 4).
    # Das ist der Grund, warum gerade dieses Modell die Vorgabe ist: permissiv UND belegt.
    lizenz_quelle=QUELLE_MODELLKARTE,
    # PRÄZISIERUNG 19.08.2026 (`docs/KI_MODULE_BESTAND_2026-08-19.md`): `auf-20260818-09`
    # hat gemessen, dass `QwenImageEditPlusPipeline` **kein** ControlNet ist — das bleibt
    # richtig. Es war aber nicht die ganze Geschichte: Für die Qwen-Familie existiert ein
    # **separates** ControlNet (`qwen_image_controlnet_union`), das der ältere Bestand
    # über den ComfyUI-Weg einbindet. `KOND_INTEGRIERTES_EDIT` beschreibt also die
    # Pipeline, die wir benutzen, und NICHT die Familie.
    #
    # Wer daraus liest „Qwen kann kein ControlNet", liest falsch. Nachgetragen, damit die
    # Registry nicht eine engere Aussage macht, als die Messung hergibt — der Eintrag
    # `qwen-image-2512` trägt den ControlNet-Weg bereits.
    #
    # Der Bildeingang, am Gerät gemessen in derselben Messung (auf-20260818-09): Die
    # Pipeline hat genau einen Bildeingang, und den bekommt die Tiefenkarte. Stand bis
    # 22.09.2026 als Namensabfrage in `kette.bildeingang_lage`; jetzt am Eintrag.
    bildeingang_traegt=False,
    bildeingang_beleg="auf-20260818-09, am Gerät gemessen",
    bildeingang_grund=("Diese Pipeline hat genau einen Bildeingang, und den bekommt die "
                       "Tiefenkarte. Das Ausgangsbild wird überschrieben — das "
                       "Hineingezeichnete erreicht das Modell nicht."),
    # DIE FÜHRUNG, NACHGELESEN AM 23.09.2026 (`auf-20260923-157`, HomeStation, ohne GPU,
    # nur gelesen). Bis dahin lief jeder Lauf ohne eigenen Negativprompt GANZ OHNE
    # Führung: Wir schickten `negative_prompt=None`, und die Pipeline rechnet die
    # klassifikatorfreie Führung nur mit `true_cfg_scale > 1` UND einem Negativprompt,
    # der nicht None ist (pipeline_qwenimage_edit_plus.py Z.708/719, diffusers 0.39.0).
    #
    # Regler und Wert: die Signatur sagt `true_cfg_scale: float = 4.0` (Q1, gemessen), die
    # Modellkarte schickt 4.0 (README Z.53-62). Der Docstring derselben Pipeline sagt
    # «defaults to 1.0» — ein Widerspruch in diffusers selbst; wir schicken den Wert
    # darum ausdrücklich, statt uns auf eine der beiden Vorgaben zu verlassen.
    fuehrung_regler="true_cfg_scale",
    fuehrung_regler_wert=4.0,
    # Die Modellkarte schickt ein einzelnes Leerzeichen, «damit CFG anspringt» — der
    # Docstring der Pipeline sagt es wörtlich: «even an empty negative prompt like " "».
    leer_negativ_prompt=" ",
    fuehrung_regler_beleg=("auf-20260923-157: Modellkarte bei den Gewichten, README "
                           "Z.53-62 (Code-Beispiel: true_cfg_scale 4.0, negative_prompt "
                           "' '); Signatur QwenImageEditPlusPipeline, diffusers 0.39.0: "
                           "true_cfg_scale=4.0"),
    # Q3 derselben Antwort: transformer/config.json führt "guidance_embeds": false, und
    # dann ignoriert die Pipeline guidance_scale (Z.789-795) — jeden Wert.
    guidance_scale_wirkungslos=True,
    guidance_scale_beleg=("auf-20260923-157: transformer/config.json "
                          "\"guidance_embeds\": false; pipeline_qwenimage_edit_plus.py "
                          "Z.789-795 (diffusers 0.39.0) ignoriert guidance_scale dann"),
))

_eintrag(Backbone(
    name="qwen-image-2512",
    modell_id="Qwen/Qwen-Image-2512",
    parameter_b=20.0,
    lizenz="Apache-2.0",
    kommerziell_nutzbar=True,
    konditionierung=KOND_DEPTH_CONTROLNET,
    vram_gb=_vram_schaetzung(20.0),
    dateien=_DIFFUSERS_DATEIEN,
    # Geprüft 2026-08-18 an der Modellkarte selbst: Front-Matter "license: apache-2.0".
    # https://huggingface.co/Qwen/Qwen-Image-2512 — Repo offen, nicht gated.
    lizenz_quelle=QUELLE_MODELLKARTE,
    # Geprüft 2026-08-18 an der Modellkarte: Front-Matter "license: apache-2.0".
    controlnet_id="alibaba-pai/Qwen-Image-2512-Fun-Controlnet-Union",
    # 22.09.2026 (`auf-20260922-138`): Familie benannt, damit der Ladeweg nicht mehr die
    # Z-Image-Klassen nimmt. Ein `controlnet_ordner` steht hier weiterhin NICHT — wie
    # der Ordner auf der HomeStation heisst, ist nicht gemessen und wird nicht geraten.
    # Bis er eingetragen ist, bricht `_lade_mit_controlnet` an genau dieser Stelle ab.
    controlnet_familie="qwen-image",
    controlnet_lizenz="Apache-2.0",
    controlnet_lizenz_quelle=QUELLE_MODELLKARTE,
    # STILLGELEGT AM 29.09.2026 — Owner-Entscheid auf Empfehlung (Sitzung 72, Posten C16).
    stillgelegt=("Owner-Entscheid 29.09.2026: nicht geladen. Das Grundmodell (rund 48 GB) "
                 "liegt nicht auf der HomeStation, dem ControlNet dort fehlt die "
                 "config.json, und die vorhandene Datei ist nicht im Format des "
                 "eingetragenen Modells — Herkunft und Lizenz ungeprüft (auf-20260922-139). "
                 "Der Vorgabeweg z-image-turbo trägt; 48 GB für ein ungeprüftes Modell "
                 "lohnen nicht."),
))


_eintrag(Backbone(
    name="sdxl-juggernaut",
    modell_id="RunDiffusion/Juggernaut-XL-v9",
    # UNet ~2.6B plus zwei Text-Encoder — Grössenordnung, kein Datenblatt.
    parameter_b=3.5,
    # KORREKTUR 2026-08-18 (Lizenzprüfung, docs/LIZENZPRUEFUNG_2026-08-18.md): Der Eintrag
    # führte "OpenRAIL++-M". Die Modellkarte deklariert aber die ältere Variante —
    # Front-Matter "license: creativeml-openrail-m", im Text "CreativeML Open RAIL-M
    # license". Beides ist nutzungsbeschränkt und damit unter Regel 1 gleich zu behandeln;
    # der Bezeichner war trotzdem falsch und wird hier auf die belegte Fassung gesetzt.
    # ACHTUNG, ungelöst: Dieselbe Modellkarte verbietet zusätzlich den Einsatz "behind
    # paid API services" ohne gesonderte Lizenz. Diese Schranke trägt das Feld
    # kommerziell_nutzbar=True nicht — Owner-Entscheid nötig, siehe Prüfbericht.
    lizenz="CreativeML OpenRAIL-M",
    kommerziell_nutzbar=True,
    konditionierung=KOND_DEPTH_CONTROLNET,
    vram_gb=_vram_schaetzung(3.5),
    # Einzeldatei-Checkpoint plus separates Depth-ControlNet: SDXL bringt die Naht nicht
    # mit, das ControlNet ist ein eigenes Modell. Dafür ist das Ökosystem riesig — das
    # macht SDXL zum Rückfall, wenn für einen neueren Backbone kein ControlNet existiert.
    dateien=("juggernaut_xl.safetensors", "controlnet-depth-sdxl"),
    # Am Original gelesen, in der reichen Form: Der Vermerk trägt Datum UND URL und sagt
    # damit nicht nur, DASS geprüft wurde, sondern wogegen. `ist_belegt` erkennt ihn seit
    # dem 18.08.2026 als Beleg — vorher tat es das nicht, und `pruefe_lizenz` meldete
    # diesen Eintrag weiter als "NICHT geprüft" (Prüfbericht Abschnitt 5). Der Vermerk
    # bleibt bewusst in dieser Form stehen statt auf QUELLE_MODELLKARTE einzudampfen:
    # Das Schlagwort wäre die ärmere Angabe.
    lizenz_quelle="geprueft 2026-08-18 (https://huggingface.co/RunDiffusion/Juggernaut-XL-v9)",
    # Front-Matter "license: apache-2.0", KEINE LICENSE-Datei im Repo. Geprüft
    # 2026-08-18. Das ControlNet ist damit freier als das Basismodell — die
    # Regel-1-Spannung dieses Eintrags liegt allein auf der Basis.
    controlnet_id="xinsir/controlnet-depth-sdxl-1.0",
    controlnet_lizenz="Apache-2.0",
    controlnet_lizenz_quelle=QUELLE_MODELLKARTE,
))

_eintrag(Backbone(
    name="sd35-large",
    modell_id="stabilityai/stable-diffusion-3.5-large",
    parameter_b=8.0,
    lizenz="Stability AI Community License",
    # Frei unter 1 Mio USD Jahresumsatz — also kommerziell nutzbar, aber an eine
    # Bedingung geknüpft, die kein Code prüfen kann. pruefe_lizenz meldet die Auflage.
    kommerziell_nutzbar=True,
    konditionierung=KOND_DEPTH_CONTROLNET,
    vram_gb=_vram_schaetzung(8.0),
    dateien=_DIFFUSERS_DATEIEN,
    lizenz_quelle=QUELLE_UNGEPRUEFT,
    # Anders als das Basismodell ist das ControlNet-Repo NICHT gated und trägt die
    # LICENSE.md im Volltext (Stability AI Community License, 5. Juli 2024). Geprüft
    # 2026-08-18 — der einzige Eintrag, dessen zweite Hälfte besser belegt ist als seine
    # erste.
    controlnet_id="stabilityai/stable-diffusion-3.5-large-controlnet-depth",
    controlnet_lizenz="Stability AI Community License",
    controlnet_lizenz_quelle=QUELLE_MODELLKARTE,
))

_eintrag(Backbone(
    name="flux2-klein-4b",
    # KORREKTUR 18.09.2026 (Kartierung): Hier stand "black-forest-labs/FLUX.2-klein".
    # Diese Kennung gibt es auf Hugging Face nicht — der Abruf endet mit 401, weil ein
    # nicht existierendes Repo von einem gesperrten nicht zu unterscheiden ist. Die
    # Gewichte liegen unter ".../FLUX.2-klein-4B".
    #
    # WO DAS AUFSCHLÄGT — und wo nicht (nachgeprüft 18.09.2026): NICHT beim Laden. Kein
    # Pfad dieser Software lädt je über `modell_id`; `render.lade_modell` liest ein
    # lokales Verzeichnis, und das leitet `render.standard_modell_wurzel` aus `name` ab,
    # nicht aus der Kennung. Die einzige Stelle, die `modell_id` überhaupt anfasst, ist
    # das Berichtsfeld in `render` — sie wird gelesen, nicht aufgerufen.
    #
    # Genau deshalb ist die Zeile trotzdem keine Kleinigkeit: Sie ist die Anweisung an
    # den Menschen, der die Gewichte holt. Falsch, gibt Hugging Face 401 zurück, weil ein
    # nicht existierendes Repo von einem gesperrten nicht zu unterscheiden ist — die
    # Meldung spricht dann von Zugangsrechten, wo ein Tippfehler steht, und sie erscheint
    # bei der Nutzerin, nie bei uns. Eine falsche Angabe, gegen die kein Lauf anschlägt,
    # braucht eine Probe.
    modell_id="black-forest-labs/FLUX.2-klein-4B",
    # 4.0 ist hier nicht nur Grössenordnung, sondern LIZENZTRAGEND: Für diese Familie
    # entscheidet die Parameterzahl über die Lizenz (siehe GROESSENGEBUNDENE_FAMILIEN).
    # Wer sie ändert, ändert die Lizenzlage — `groessen_riegel` hält dagegen.
    parameter_b=4.0,
    lizenz="Apache-2.0",
    kommerziell_nutzbar=True,
    # Die Falle dieses Eintrags: permissiv lizenziert und damit unter Regel 1 einwandfrei
    # — aber OHNE klassisches Depth-ControlNet. Wer nur nach der Lizenz filtert, wählt
    # ein Modell, für das die Naht dieses Projekts nicht existiert.
    konditionierung=KOND_INTEGRIERTES_EDIT,
    # GEMESSEN, nicht mehr geschätzt (`auf-20260918-114`, HomeStation, 21.09.2026, über
    # 78 Läufe, Spitze auf der Karte): **15,55 GB**. Die Schätzung aus der Parameterzahl
    # stand bei **9,6** und war um 62 Prozent zu klein.
    #
    # DER GRUND IST LEHRREICH UND GILT NICHT NUR HIER: Der Textgeber (Qwen3) ist bei
    # diesem Modell **so gross wie der Transformer selbst**. Eine Schätzung, die von der
    # Parameterzahl des Bildteils ausgeht, kann ihn darum nicht kennen — sie unterschätzt
    # jedes Modell mit grossem Textgeber, und zwar systematisch.
    #
    #     *Eine Faustformel, die einen ganzen Bestandteil nicht sieht, irrt nicht zufällig.*
    #
    # WAS SICH DADURCH AM PRODUKT ÄNDERT: Der Auftrag `auf-20260918-114` nannte dieses
    # Modell «9,6 GB, laptoptauglich» und das grosse «34 GB, zu gross». Beide Zahlen waren
    # falsch. Gemessen stehen sich **15,55** und **22,89** GB gegenüber — auf einem
    # MacBook M1 Max mit 32 GB Gesamtspeicher ist das kleine bequem und das grosse knapp,
    # aber nicht ausgeschlossen. Wer die Grenze zieht, zieht sie an diesen zwei Zahlen.
    #
    # NACHTRAG 21.09.2026 (E21): Die Frage nach dem Laptop ist zurueckgezogen — Referenz
    # ist wieder die HomeStation, und der Vorgabe-Backbone bleibt `z-image-turbo`. Die
    # gemessene Zahl bleibt trotzdem hier stehen: Sie ist eine Messung und keine Meinung,
    # und sie ersetzt eine Schaetzung, die um 62 Prozent danebenlag. *Was gemessen ist,
    # wird nicht dadurch unrichtig, dass die Frage sich erledigt hat.*
    vram_gb=15.55,
    vram_gemessen=True,
    dateien=_DIFFUSERS_DATEIEN,
    # Geprüft 2026-08-18 an Modellkarte UND LICENSE.md des 4B-Repos: Front-Matter
    # "license: apache-2.0", LICENSE.md ist der Apache-2.0-Volltext.
    # https://huggingface.co/black-forest-labs/FLUX.2-klein-4B
    # Zwei Befunde dazu im Prüfbericht, beide am 18.09.2026 gerichtet: (a) die frühere
    # modell_id "black-forest-labs/FLUX.2-klein" existiert nicht (401) — steht oben
    # richtig; (b) Apache-2.0 gilt nur für die 4B-Grösse, FLUX.2-klein-9B steht unter der
    # FLUX Non-Commercial License. Die Lizenz hängt an der Grösse, und seit (b) hängt
    # auch der Riegel dort: GROESSENGEBUNDENE_FAMILIEN statt Namensvergleich.
    lizenz_quelle=QUELLE_MODELLKARTE,
))

_eintrag(Backbone(
    name="flux1-dev",
    modell_id="black-forest-labs/FLUX.1-dev",
    parameter_b=12.0,
    lizenz="FLUX.1 [dev] Non-Commercial License",
    # AUSGESCHLOSSEN unter Regel 1. Der Eintrag bleibt trotzdem in der Registry: Ein
    # ausgeschlossenes Modell, das gar nicht erst auftaucht, kann auch nicht als
    # ausgeschlossen gemeldet werden — und die Testprobe „waehle(kommerziell=True) gibt
    # es niemals zurück" wäre ohne den Eintrag vakuös.
    kommerziell_nutzbar=False,
    konditionierung=KOND_DEPTH_CONTROLNET,
    vram_gb=_vram_schaetzung(12.0),
    dateien=_DIFFUSERS_DATEIEN,
    lizenz_quelle=QUELLE_SEKUNDAER,
    # FLUX ist BEIDSEITIG zu: Alle drei verbreiteten Depth-ControlNets stehen selbst
    # unter der FLUX.1-[dev]-Non-Commercial-Lizenz. Selbst ein permissives
    # FLUX-Basismodell würde die Naht darum nicht retten. Geprüft 2026-08-18.
    controlnet_id="jasperai/Flux.1-dev-Controlnet-Depth",
    controlnet_lizenz="FLUX.1 [dev] Non-Commercial License",
    controlnet_lizenz_quelle=QUELLE_MODELLKARTE,
))

_eintrag(Backbone(
    name="flux2-dev",
    modell_id="black-forest-labs/FLUX.2-dev",
    parameter_b=32.0,
    lizenz="FLUX.2 [dev] Non-Commercial License",
    kommerziell_nutzbar=False,
    konditionierung=KOND_INTEGRIERTES_EDIT,
    vram_gb=_vram_schaetzung(32.0),
    dateien=_DIFFUSERS_DATEIEN,
    lizenz_quelle=QUELLE_SEKUNDAER,
))


_eintrag(Backbone(
    name="qwen-image-2.1",
    # Die Klasse, die `DiffusionPipeline.from_pretrained` fuer diese Gewichte sucht —
    # woertlich aus dem Fehler der Nachprobe (auf-20261001-230: «module diffusers has no
    # attribute QwenImage21Pipeline»). Veroeffentlicht ist sie ab diffusers 0.41.0 (0.39.0 und
    # 0.40.0 kennen sie nicht, gelesen am 22.12.2026 an den Raedern vom Paketindex); das
    # Linux-Paket legt 0.41.0 fest (A1347). Die Modellkarte verlangte noch den Quellstand.
    pipeline_klasse="QwenImage21Pipeline",
    # DIE FÜHRUNG, NACHGELESEN AM 06.10.2026 im Quellstand, mit dem der Heim-PC rechnet
    # (diffusers @031b279, pipeline_qwenimage21.py): Signatur `true_cfg_scale: float = 1.0`
    # (Z.510), Führung nur mit `true_cfg_scale > 1` UND Negativprompt (Z.669). Die
    # Modellkarte nennt keinen Regler (auf-208 B1/B3) — gerechnet wird also OHNE Führung.
    # Der Regler steht hier mit genau dem Wert der Signatur: Die Rechnung bleibt dieselbe,
    # aber das Ergebnis kann jetzt `guidance_applied: false` sagen statt zu schweigen
    # (auf-20261002-238, Auffälligkeit 1).
    fuehrung_regler="true_cfg_scale",
    fuehrung_regler_wert=1.0,
    fuehrung_regler_beleg=("auf-20261002-238: QwenImage21Pipeline, diffusers @031b279 "
                           "(pipeline_qwenimage21.py Z.510 true_cfg_scale=1.0, Z.669 "
                           "Fuehrung nur mit >1 und Negativprompt); Modellkarte ohne Regler "
                           "(auf-20260930-208 B1/B3)"),
    schritte_vorgabe=40,
    schritte_beleg=("auf-20260930-208 B2: Modellkarte bei den Gewichten (README.md, Z. 67, 90, "
                    "105) — num_inference_steps=40 in allen drei Beispielen. Führung und "
                    "Negativprompt nennt die Karte NICHT (B1, B3): kein Regler gesetzt."),
    modell_id="Qwen/Qwen-Image-2.1",
    # 7 Mrd. Parameter im Bildteil (Modellkarte). Den Textkodierer nennt die Karte nicht;
    # die Speicherschaetzung ist darum eine Untergrenze und ungemessen.
    parameter_b=7.0,
    lizenz="Qwen Research License Agreement",
    # Gelesen am 29.09.2026 an LICENSE und Modellkarte (license_name: qwen-research):
    # «Non-Commercial shall mean for research or evaluation purposes only»; kommerziell
    # nur mit eigener Lizenz auf Anfrage.
    kommerziell_nutzbar=False,
    # Kein ControlNet (Modellkarte nennt keines); Erzeugen UND Bearbeiten mit bis zu zehn
    # Referenzbildern. Geladen ueber DiffusionPipeline -> QwenImage21Pipeline (laut Karte
    # diffusers aus git; veroeffentlicht ab 0.41.0, siehe oben). Ob unser Bildeingang dort
    # ankommt, ist UNGEMESSEN (auf-20260929-178).
    konditionierung=KOND_INTEGRIERTES_EDIT,
    # GEMESSEN (auf-20260929-178, 30.09.2026): Die Schaetzung 16,8 GB lag daneben — ohne
    # Auslagerung schon beim Laden «out of memory» auf 32 GB. Mit enable_model_cpu_offload
    # Spitze 19,5 GiB bei 1024 px (~19 s) und 29,6 GiB bei 2048 px (59 s, nur mit
    # expandable_segments).
    #
    # BERICHTIGT NACH auf-20260930-184: Hier stand 19,5 — die Spitze MIT Auslagerung. Der
    # Lader liest das Feld aber als Bedarf fuer den VOLLEN Weg (`render._erwarteter_bedarf`,
    # mal 1,1): 21,5 GiB passten auf die Karte, er waehlte den vollen Weg und starb mit
    # «out of memory» (Gewichte 30,9 GiB). Eingetragen ist darum der Bedarf fuer den vollen
    # Weg: die ganzen Gewichte in bfloat16. Damit waehlt der Lader auf der 5090 die
    # Auslagerung je Komponente — genau den Weg, der gemessen traegt.
    vram_gb=30.9,
    vram_gemessen=True,
    # Der Ordner hat `processor/`, nicht `tokenizer/` (auf-178): Mit der Standardliste
    # meldete die Vollstaendigkeitspruefung «Es fehlen: tokenizer» bei vollstaendigen
    # Gewichten (31 GB: Transformer 14, Textkodierer 17, VAE 1,3).
    dateien=("model_index.json", "transformer", "vae", "text_encoder", "processor"),
    lizenz_quelle=QUELLE_MODELLKARTE,
    # 29.09.2026 als Forschungs-Ausnahme eingetragen (nur mit Schalter); am 30.09.2026
    # durch E128 ersetzt: regulär bestellbar, Lizenz vor der Veröffentlichung lösen.
    lizenz_offen=("Owner-Entscheid E128 (30.09.2026): regulaer eingebaut; die Lizenz wird "
                  "vor einer Veroeffentlichung geloest (kommerzielle Lizenz oder Tausch), "
                  "sonst wird das Modell entfernt."),
))


_eintrag(Backbone(
    name="flux3-image-klein",
    # A0062 (Owner 31.10.2026: «wir nehmens mal auf und testen»). Ein TEST als
    # Forschungsmodell, keine Produktfreigabe. Die destillierte Fassung fuer Erzeugen und
    # Bearbeiten (16 Schritte, ohne Fuehrung laut Modellkarte); die Base-Fassung ist fuer
    # Feinabstimmung gedacht und hier nicht eingetragen.
    modell_id="black-forest-labs/flux-3-image-klein",
    # 5,6 Mrd. im Bildteil (Modellkarte). Der Textgeber Qwen3-VL-4B kommt dazu — die
    # Lehre von flux2-klein-4b gilt: Eine Schaetzung aus dem Bildteil unterschaetzt.
    parameter_b=5.6,
    # Der Zusatz in Klammern ist die Ueberschrift von §2.b, woertlich: Er traegt das Verbot
    # im Namen, wie es `test_flag_und_lizenzname_widersprechen_sich_nie` verlangt.
    lizenz="FLUX Kommunity License v1.0 (Non-Commercial Use Only)",
    # WOERTLICH GELESEN am 31.10.2026 (LICENSE.md der Modellkarte): Nutzung frei fuer
    # «Non-Commercial Purposes» (§1.c, §2.a(i)); Ergebnisse kommerziell nur als «Qualifying
    # User» unter 5 Mio. USD Jahresumsatz (§1.e, §2.a(ii)); Weitergabe der Gewichte nur
    # nicht-kommerziell und mit Lizenz und Hinweis (§2.b, §3); widerrufbar (§8.b). Fuer ein
    # verkauftes Produkt reicht das nicht — darum False.
    kommerziell_nutzbar=False,
    # Kein ControlNet; Bearbeiten mit bis zu zehn Referenzbildern. Gerechnet wird darum
    # nur VOM BEAUTY-RENDER (render.SATZ_FORSCHUNG_NUR_VOM_RENDER).
    konditionierung=KOND_INTEGRIERTES_EDIT,
    # NICHT VON UNS GEMESSEN: Modellkarte, Referenzcode auf B200, 1024 px, ohne
    # Prompt-Aufbereiter: 31 GB in BF16 (FP8 26, NVFP4 25); der Aufbereiter (eigenes
    # 9-Mrd.-Modell) braucht rund 28 GB dazu. Die Messung macht der Heim-PC (A0062 Satz 3).
    vram_gb=31.0,
    vram_gemessen=False,
    # Das Paket der Modellkarte (Abschnitt «Download»): kein model_index.json, sondern
    # ein modulares Paket. Ob render.lade_modell es laden kann, ist UNGEPRUEFT (A0062, offen).
    dateien=("model.safetensors", "config.json", "manifest.json", "ae.safetensors",
             "text_encoder"),
    lizenz_quelle=("geprueft 2026-10-31 "
                   "(https://huggingface.co/black-forest-labs/flux-3-image-klein/blob/main/"
                   "LICENSE.md)"),
    nur_forschung=("Owner 31.10.2026 (A0062): als Forschungsmodell testen, keine "
                   "Produktfreigabe. Nur am Heimrechner, nur mit Schalter, nur vom "
                   "Beauty-Render (Masstreue «Immer vom Render»); nie ueber die Bruecke. Vor "
                   "einem Verkauf entfernen oder lizenzieren, auch darauf trainierte LoRAs."),
))


#: Der Vorgabe-Backbone — **gewechselt am 18.08.2026, nach drei Messungen.**
#:
#: Bis dahin stand hier ``qwen-image-edit-2511``, mit der Begründung „Apache-2.0, am
#: Original geprüft, natives Depth-ControlNet". Der dritte Teil war schlicht falsch, und
#: das ist am Gerät herausgekommen:
#:
#: * ``auf-20260818-09``: ``QwenImageEditPlusPipeline`` kennt weder ``control_image`` noch
#:   ``controlnet_conditioning_scale``. **Es ist kein ControlNet.** Die Angabe stammte aus
#:   einem einzigen Satz einer Lagebeurteilung, der Qwen-Edit gar nicht nannte.
#: * ``auf-20260818-10``: Was daraus folgt — die Nullprobe durch die ganze Kette ergibt
#:   spearman **+0.005**. Von der Tiefenordnung bleibt nichts übrig; drei verschieden
#:   gestörte Vorgaben ergeben auf zwölf Stellen denselben Score.
#: * ``auf-20260818-13``: ``z-image-turbo`` + Fun-ControlNet-Union kommt unter denselben
#:   Bedingungen auf **-0.853**, ist rund **hundertfach schneller** (1.4 s statt 150 s je
#:   Bild), und die ControlNet-Stärke wirkt nachweislich — alle sechs Prüfsummen
#:   verschieden. Beide Repos Apache-2.0, beide am Original geprüft.
#:
#: **Warum überhaupt gewechselt wird, obwohl der Score noch durchfällt:** Er hängt an
#: ``geom_iou``, und dessen Deckel ist nach ``auf-20260818-12`` eine Sache der
#: Silhouetten-Auswahl, nicht des Backbones — selbst ein perfektes Bild kam unter der
#: alten Regel nur auf 0.256. Die beiden Baustellen sind unabhängig. Einen Vorgabewert
#: stehenzulassen, von dem **gemessen** ist, dass er die Geometrie gar nicht überträgt,
#: wäre die schlechtere Wahl — auch wenn der Nachfolger die Schwelle noch nicht reisst.
#:
#: Ehrliche Grenze: Ein Lauf, eine Szene, ein Seed. Dass Z-Image über verschiedene
#: Bauwerke trägt, ist damit nicht gezeigt.
VORGABE_BACKBONE = "z-image-turbo"

#: Der frühere Vorgabewert. Steht hier, damit ein alter Lauf im Protokoll deutbar bleibt
#: und niemand ihn versehentlich für einen Messfehler hält.
FRUEHERER_VORGABE_BACKBONE = "qwen-image-edit-2511"

#: Der schnelle Pfad für Vorschauen: 6B, 8 Schritte, Apache-2.0. Ein Vorschaubild soll in
#: Sekunden dastehen; die Geometrie-QA läuft trotzdem, nur eben auf einem gröberen Bild.
VORSCHAU_BACKBONE = "z-image-turbo"

#: Der Rückfall: riesiges ControlNet-Ökosystem. Wenn für einen neueren Backbone kein
#: passendes Depth-ControlNet existiert, trägt SDXL die Naht sicher.
RUECKFALL_BACKBONE = "sdxl-juggernaut"


#: Schrittzahl, wenn weder Bestellung noch Registereintrag eine nennen.
SCHRITTE_STANDARD = 20


def schritte_fuer(name: str | None, standard: int = SCHRITTE_STANDARD) -> int:
    """Die Schrittzahl eines Eintrags nach seiner Modellkarte, sonst ``standard``."""
    eintrag = BACKBONES.get(name or "")
    wert = getattr(eintrag, "schritte_vorgabe", None) if eintrag else None
    return wert if wert else standard


def bildeingang_weg_fuer(name: str | None) -> str | None:
    """Der vorbereitete Weg «Cycles-Bild und Tiefe» eines Eintrags (Entscheid 117) oder ``None``."""
    eintrag = BACKBONES.get(name or "")
    return getattr(eintrag, "bildeingang_weg", None) if eintrag else None


#: Die beiden Güten am Render-Knoten (Owner-Entscheid 104, 20.10.2026). Fehlt das Feld in
#: der Bestellung, gilt :data:`GUETE_VOLL` — so rechnet jeder Auftrag von vor dem Schalter
#: weiter wie bisher.
GUETE_VORSCHAU = "vorschau"
GUETE_VOLL = "voll"
GUETEN = (GUETE_VORSCHAU, GUETE_VOLL)

#: Die längste Seite des KI-Bilds einer Vorschau, in Pixeln. Gewählt, weil
#: ``z-image-turbo`` bei 1024 px gemessen 4,8 s je Bild braucht (auf-20260930-199) und
#: 1024 die Grösse ist, auf die das Modell trainiert ist; die Vorgabe der Gegenseite
#: (1600 x 1000) wird damit zu 1024 x 640.
VORSCHAU_LANGE_SEITE = 1024

#: Auf welches Vielfache die Seiten des KI-Bilds gerundet werden. 16, weil der VAE der
#: Diffusionsmodelle dieses Registers um den Faktor 8 verkleinert und der Transformer die
#: Fläche in Felder von 2 x 2 teilt — eine Seite, die nicht durch 16 geht, schneidet die
#: Pipeline still zu.
PIXEL_RASTER = 16


def vorschau_schritte_fuer(name: str | None) -> int:
    """Die Schrittzahl der Vorschau: :attr:`Backbone.vorschau_schritte`, sonst die volle.

    Ohne belegten Wert fällt sie auf :func:`schritte_fuer` zurück — eine Vorschau ohne
    Beleg rechnet also nicht schneller, aber auch nicht mit einer erfundenen Zahl.
    """
    eintrag = BACKBONES.get(name or "")
    wert = getattr(eintrag, "vorschau_schritte", None) if eintrag else None
    return wert if wert else schritte_fuer(name)


def vorschau_steuerstaerke_fuer(name: str | None) -> float | None:
    """Die Steuerstärke der Vorschau: :attr:`Backbone.vorschau_steuerstaerke`, sonst ``None``
    (dann gilt, was die Bestellung sagt)."""
    eintrag = BACKBONES.get(name or "")
    return getattr(eintrag, "vorschau_steuerstaerke", None) if eintrag else None


def ki_mindest_lange_seite_fuer(name: str | None) -> int | None:
    """:attr:`Backbone.ki_mindest_lange_seite` des Eintrags — ``None`` ohne Beleg."""
    eintrag = BACKBONES.get(name or "")
    return getattr(eintrag, "ki_mindest_lange_seite", None) if eintrag else None


def auf_lange_seite(breite: int, hoehe: int, lange_seite: int, *,
                    raster: int = PIXEL_RASTER) -> tuple[int, int]:
    """Seitenverhältnis gehalten, lange Seite auf das grösste Vielfache von ``raster`` bis
    ``lange_seite``, kurze aus dem Verhältnis auf das nächste Vielfache (mindestens eines)."""
    breite, hoehe = int(breite), int(hoehe)
    if breite <= 0 or hoehe <= 0:
        raise BackboneError(f"Keine Bildgrösse: {breite} x {hoehe}.")
    lang = max(raster, (int(lange_seite) // raster) * raster)
    kurz_roh = lang * min(breite, hoehe) / max(breite, hoehe)
    kurz = max(raster, int(kurz_roh / raster + 0.5) * raster)
    return (lang, kurz) if breite >= hoehe else (kurz, lang)


def ki_groesse(breite: int, hoehe: int, *, vorschau: bool, mindest: int | None = None,
               lange_seite: int = VORSCHAU_LANGE_SEITE,
               raster: int = PIXEL_RASTER) -> tuple[int, int]:
    """Die Grösse, in der das Bildmodell rechnet — Vorschau oder voll, mit Untergrenze.

    Erst wie bisher (:func:`vorschau_groesse` bzw. :func:`ki_raster_groesse`); ist die lange
    Seite danach kleiner als ``mindest`` (:attr:`Backbone.ki_mindest_lange_seite`), wird auf
    ``mindest`` hochgerechnet (auf-20261020-293, Punkt 7: auf 480 px fand die Vorschau das
    Haus nicht). Hochgerechnet werden nur die Steuerbilder des KI-Schritts.
    """
    groesse = (vorschau_groesse(breite, hoehe, lange_seite=lange_seite, raster=raster)
               if vorschau else ki_raster_groesse(breite, hoehe, raster=raster))
    # Kleiner als ein Rasterfeld: keine Grundlage, sondern ein Platzhalter — dort waere jede
    # Groesse falsch (dieselbe Ausnahme wie beim Raster, `abholer._schon_im_raster_oder_zu_klein`).
    if mindest and min(int(breite), int(hoehe)) >= raster and max(groesse) < int(mindest):
        return auf_lange_seite(breite, hoehe, int(mindest), raster=raster)
    return groesse


def ki_raster_groesse(breite: int, hoehe: int, *, raster: int = PIXEL_RASTER) -> tuple[int, int]:
    """Die Grösse, in der das Bildmodell rechnet — abwärts auf ``raster``, mindestens eines.

    Seit auf-20261020-292 (Befund B5) rechnet Blender die **bestellte** Grösse; nur der
    KI-Schritt braucht Vielfache von 16 und bekommt seine Steuerbilder in dieser Grösse. Sein
    Bild wird danach auf die bestellte Grösse zurückgebracht.
    """
    breite, hoehe = int(breite), int(hoehe)
    if breite <= 0 or hoehe <= 0:
        raise BackboneError(f"Keine Bildgrösse: {breite} x {hoehe}.")
    return max(raster, breite - breite % raster), max(raster, hoehe - hoehe % raster)


def vorschau_groesse(breite: int, hoehe: int, *, lange_seite: int = VORSCHAU_LANGE_SEITE,
                     raster: int = PIXEL_RASTER) -> tuple[int, int]:
    """Die Grösse des KI-Bilds einer Vorschau — Seitenverhältnis gehalten, auf ``raster``.

    Ist die Vorlage schon nicht grösser als ``lange_seite``, bleibt sie in ihrer Grösse,
    nur auf das Raster abgerundet (:func:`ki_raster_groesse`): Die Vorschau soll nicht
    hochrechnen, und sie rechnet dann wie die volle Güte.

    Sonst wird die lange Seite auf das grösste Vielfache von ``raster`` unter
    ``lange_seite`` gesetzt und die kurze aus dem Seitenverhältnis gerechnet, auf das
    nächste Vielfache gerundet (mindestens eines). 1600 x 1000 → 1024 x 640.
    """
    breite, hoehe = int(breite), int(hoehe)
    if breite <= 0 or hoehe <= 0:
        raise BackboneError(f"Keine Bildgrösse: {breite} x {hoehe}.")
    if max(breite, hoehe) <= lange_seite:
        # Nicht hochrechnen — aber aufs Raster (auf-20261020-292, B5): Seit Blender die
        # bestellte Grösse rechnet, kann eine kleine Vorlage 800 x 500 sein.
        return ki_raster_groesse(breite, hoehe, raster=raster)
    lang = max(raster, (lange_seite // raster) * raster)
    kurz_roh = lang * min(breite, hoehe) / max(breite, hoehe)
    kurz = max(raster, int(kurz_roh / raster + 0.5) * raster)
    return (lang, kurz) if breite >= hoehe else (kurz, lang)


def hole(name: str) -> Backbone:
    """Backbone nach Namen — oder ein Fehler, der die bekannten Namen nennt.

    Raises:
        BackboneError: Name unbekannt, leer oder kein String. Die Meldung listet die
            vorhandenen Schlüssel, weil ein Tippfehler sonst zu einer Suche im Quelltext
            zwingt.
    """
    if not isinstance(name, str) or not name.strip():
        raise BackboneError(f"Backbone-Name fehlt oder ist kein Text: {name!r}")
    try:
        return BACKBONES[name]
    except KeyError:
        raise BackboneError(
            f"Unbekannter Backbone {name!r}. Bekannt: {', '.join(sorted(BACKBONES))}."
        ) from None


def waehle(*, kommerziell: bool = True, max_vram_gb: float | None = None,
           konditionierung: str | None = None) -> list[Backbone]:
    """Alle Backbones, die den Anforderungen genügen — in Registry-Reihenfolge.

    Args:
        kommerziell: ``True`` (Vorgabe) verlangt kommerzielle Nutzbarkeit und schliesst
            damit FLUX.1-dev und FLUX.2-dev aus. ``False`` **lockert** diese Anforderung;
            es filtert nicht auf Non-Commercial, sondern hebt den Filter auf. Der Fall
            existiert für Forschung und Vergleichsmessungen — nicht für Auslieferung.
        max_vram_gb: Obergrenze für die geschätzte VRAM-Last. ``None`` heisst „egal".
        konditionierung: Auf eine Konditionierungsart einschränken. Wer die
            Depth-ControlNet-Naht bedienen will, gibt hier :data:`KOND_DEPTH_CONTROLNET`
            an und bekommt garantiert kein Modell, das eine eigene Adapterschicht bräuchte.

    Returns:
        Liste, möglicherweise leer. Die Reihenfolge ist die der Registry, und die stellt
        den Vorgabe-Backbone nach vorn — ``waehle()[0]`` ist damit die empfohlene Wahl,
        solange sie die Kriterien erfüllt.

    Raises:
        BackboneError: ``konditionierung`` ist unbekannt oder ``max_vram_gb`` ist keine
            positive Zahl. Beides würde sonst eine leere Liste erzeugen, und eine leere
            Liste liest sich wie „kein Modell passt" statt wie „deine Anfrage war falsch".

    Regel 1 lebt in der Vorgabe ``kommerziell=True``: Wer nichts sagt, bekommt nichts
    Ausgeschlossenes. ``tests/test_backbone.py`` hält das fest.
    """
    if konditionierung is not None and konditionierung not in KONDITIONIERUNGEN:
        raise BackboneError(
            f"Unbekannte Konditionierung {konditionierung!r}. "
            f"Erlaubt: {', '.join(KONDITIONIERUNGEN)}."
        )
    if max_vram_gb is not None:
        if isinstance(max_vram_gb, bool) or not isinstance(max_vram_gb, (int, float)):
            raise BackboneError(f"max_vram_gb ist keine Zahl: {max_vram_gb!r}")
        if max_vram_gb <= 0:
            raise BackboneError(f"max_vram_gb muss positiv sein, war {max_vram_gb!r}")

    treffer = []
    for backbone in BACKBONES.values():
        # Stillgelegt ist stillgelegt — auch für Forschung (29.09.2026, Sitzung 72).
        if backbone.stillgelegt:
            continue
        if kommerziell and not backbone.kommerziell_nutzbar:
            continue
        # Der zweite Standort des Grössenriegels, und der unumgehbare: `waehle` liest
        # die Registry direkt und ruft `pruefe_lizenz` nicht auf. Ein Riegel allein in
        # der Lizenzprüfung liesse also genau den Weg offen, über den ein Modell
        # tatsächlich ausgewählt wird.
        #
        # Er hängt an `kommerziell` wie der Filter darüber — aus demselben Grund:
        # `kommerziell=False` lockert die Anforderung für Forschung und
        # Vergleichsmessungen, und es wäre inkonsequent, dort `flux1-dev` zu zeigen,
        # aber eine 9B-Fassung zu verbergen. Für die Auslieferung zählt die Vorgabe,
        # und die ist `True`.
        if kommerziell and groessen_riegel(backbone)["zulaessig"] is False:
            continue
        # DER DRITTE FILTER, und aus demselben Grund wie der Grössenriegel darüber:
        # `waehle` liest die Registry direkt und ruft `pruefe_lizenz` nicht auf. Stünde
        # der Owner-Entscheid vom 22.09.2026 nur in der Lizenzprüfung, bliebe genau der
        # Weg offen, über den ein Modell tatsächlich ausgewählt wird — `sdxl-juggernaut`
        # ist `kommerziell_nutzbar` und käme durch den ersten Filter.
        #
        #     *Eine Sperre an einem von zwei Wegen ist keine Sperre.*
        if kommerziell and not lizenzquelle.ist_permissiv(backbone.lizenz):
            continue
        if max_vram_gb is not None and backbone.vram_gb > max_vram_gb:
            continue
        if konditionierung is not None and backbone.konditionierung != konditionierung:
            continue
        treffer.append(backbone)
    return treffer


def _pruefe_controlnet(backbone) -> dict:
    """Die Lizenz der **zweiten** Hälfte einer ControlNet-Naht.

    Warum das eine eigene Prüfung braucht
    -------------------------------------
    Ein Depth-ControlNet ist nie ein Modell, sondern immer zwei: das Basismodell und das
    ControlNet, in getrennten Repos, unter getrennten Lizenzen. Die Registry kannte bis
    zum 18.08.2026 nur eine Lizenz — und hat damit bei jedem Eintrag mit
    ``KOND_DEPTH_CONTROLNET`` die halbe Naht beurteilt und die andere Hälfte als geprüft
    ausgegeben.

    Das ist nicht theoretisch. Bei FLUX sind **alle drei** verbreiteten Depth-ControlNets
    selbst nicht-kommerziell lizenziert; ein permissives FLUX-Basismodell hätte hier
    „zulässig" ergeben, und die Kette wäre trotzdem unverkäuflich gewesen
    (`docs/BACKBONE_CONTROLNET_2026-08-18.md`, Kap. 2.1 und 4.5).

    Returns:
        dict mit ``noetig``, ``benannt``, ``id``, ``lizenz``, ``lizenz_quelle``,
        ``lizenz_belegt``, ``zulaessig`` und ``auflagen``.

        ``zulaessig`` ist **dreiwertig**: ``True`` (permissiv belegt), ``False``
        (ausgeschlossen), ``None`` (nicht beurteilbar, weil nicht benannt). ``None`` ist
        nicht dasselbe wie ``True`` — und genau diese Gleichsetzung war der Fehler.
    """
    noetig = backbone.konditionierung == KOND_DEPTH_CONTROLNET
    benannt = backbone.controlnet_id is not None
    auflagen: list[str] = []

    if not noetig:
        # Ein integriertes Edit-Modell braucht kein zweites Repo. Ist trotzdem eines
        # eingetragen, ist das ein Widerspruch im Datensatz und kein stiller Zusatz.
        if benannt:
            auflagen.append(
                f"Widerspruch im Datensatz: '{backbone.name}' ist als "
                f"'{backbone.konditionierung}' geführt, trägt aber ein ControlNet "
                f"('{backbone.controlnet_id}'). Eines von beidem ist falsch."
            )
        return {"noetig": False, "benannt": benannt, "id": backbone.controlnet_id,
                "lizenz": backbone.controlnet_lizenz,
                "lizenz_quelle": backbone.controlnet_lizenz_quelle,
                "lizenz_belegt": False, "zulaessig": None, "auflagen": tuple(auflagen)}

    if not benannt:
        # NICHT `zulaessig=False` — das wäre eine Behauptung über eine Lizenz, die
        # niemand gelesen hat. Aber auch nicht `True`: Die Naht ist unvollständig
        # beschrieben, und wer sie bauen will, muss das zweite Repo erst suchen.
        auflagen.append(
            f"UNVOLLSTÄNDIG: '{backbone.name}' ist als Depth-ControlNet geführt, aber "
            f"das dazugehörige ControlNet-Repo ist nicht benannt. Damit ist die halbe "
            f"Naht ungeprüft — Basismodell und ControlNet tragen getrennte Lizenzen, und "
            f"die Kette ist so frei wie ihr unfreiestes Glied."
        )
        return {"noetig": True, "benannt": False, "id": None,
                "lizenz": None, "lizenz_quelle": backbone.controlnet_lizenz_quelle,
                "lizenz_belegt": False, "zulaessig": None, "auflagen": tuple(auflagen)}

    lizenz = backbone.controlnet_lizenz or ""
    belegt = ist_belegt(backbone.controlnet_lizenz_quelle)

    if lizenz in PERMISSIVE_LIZENZEN:
        zulaessig = True
    elif "Non-Commercial" in lizenz or "non-commercial" in lizenz:
        zulaessig = False
        auflagen.append(
            f"Das ControlNet '{backbone.controlnet_id}' steht unter '{lizenz}' und ist "
            f"damit nicht kommerziell nutzbar — unabhängig davon, wie frei das "
            f"Basismodell ist."
        )
    else:
        zulaessig = True
        auflagen.append(
            f"Das ControlNet '{backbone.controlnet_id}' steht unter '{lizenz}' — keine "
            f"der unter Regel 1 genannten permissiven Lizenzen. Vor Auslieferung im "
            f"Original prüfen, so wie beim Basismodell auch."
        )

    hinweis = hinweis_zur_herkunft(backbone.controlnet_lizenz_quelle)
    if hinweis is not None:
        auflagen.append(
            f"ControlNet '{backbone.controlnet_id}': {hinweis} — vor produktivem Einsatz "
            f"an der Modellkarte prüfen."
        )

    return {"noetig": True, "benannt": True, "id": backbone.controlnet_id,
            "lizenz": backbone.controlnet_lizenz,
            "lizenz_quelle": backbone.controlnet_lizenz_quelle,
            "lizenz_belegt": belegt, "zulaessig": zulaessig, "auflagen": tuple(auflagen)}


def pruefe_lizenz(name: str) -> dict:
    """Darf dieser Backbone unter Regel 1 in ein ausgeliefertes Produkt?

    Returns:
        ``{name, lizenz, kommerziell_nutzbar, zulaessig, auflagen, lizenz_quelle,
        lizenz_belegt, lizenz_hinweis, begruendung, controlnet, groessen_riegel,
        regel_1_spannung}``.

        ``controlnet`` und ``groessen_riegel`` tragen die beiden Teilurteile als Daten
        weiter, statt sie nur als Satz in ``auflagen`` abzulegen — ein Aufrufer soll sie
        nicht aus Text zurückgewinnen müssen. In beiden heisst ``zulaessig: None`` „andere
        Frage", nicht „in Ordnung".

        ``zulaessig`` ist die Antwort auf „darf verwendet werden", ``auflagen`` sagt
        „unter welchen Bedingungen". Beides getrennt, weil zwei Einträge (SDXL mit den
        CreativeML-OpenRAIL-M-Nutzungsauflagen **und** der Anbieterschranke gegen
        entgeltliche API-Dienste, SD3.5 mit der Umsatzschwelle) kommerziell nutzbar sind,
        aber eben nicht bedingungslos. Ein einzelnes Ja/Nein müsste eines von beidem
        unterschlagen.

    Raises:
        BackboneError: Backbone unbekannt.

    Die Prüfung liest nur den Datensatz. Sie ersetzt keine juristische Prüfung — und wo
    die Lizenzangabe selbst nicht am Original geprüft ist (``lizenz_quelle``), sagt die
    Begründung das ausdrücklich, statt eine Sicherheit vorzutäuschen.
    """
    backbone = hole(name)
    auflagen: list[str] = []

    if not backbone.kommerziell_nutzbar:
        zulaessig = False
        begruendung = (
            f"{backbone.name}: Lizenz '{backbone.lizenz}' erlaubt keine kommerzielle "
            f"Nutzung. Unter Regel 1 AUSGESCHLOSSEN — Modellgewichte zählen mit. Der "
            f"Ausschluss erstreckt sich auf abgeleitete LoRAs: Ein darauf trainierter "
            f"Stil ist genauso wenig verkaufbar wie das Modell selbst. Ein "
            f"verkaufbarer Stil muss auf einem Apache-2.0-Backbone aufsetzen."
        )
    elif backbone.lizenz in PERMISSIVE_LIZENZEN:
        zulaessig = True
        begruendung = (
            f"{backbone.name}: '{backbone.lizenz}' ist permissiv und ohne weitere "
            f"Auflage mit Regel 1 vereinbar. Auch abgeleitete LoRAs bleiben frei."
        )
    else:
        # Kommerziell nutzbar, aber die Lizenz ist keine der vier permissiven aus
        # Regel 1.
        #
        # OWNER-ENTSCHEID 22.09.2026: «Nur zum Messen, nie ausgeliefert» — wie FLUX.
        #
        # Bis dahin stand hier `zulaessig = True`, und das war seit dem 18.08.2026
        # ausdrücklich als offene Frage markiert (`lizenzquelle.regel_1_spannung`): Der
        # Einbetter schloss DINOv3 mit der Begründung aus, Regel 1 verlange «permissiv,
        # nicht bloss erlaubt», und diese Registry liess dieselbe Klasse von Lizenz zu.
        # Dieselbe Frage, entgegengesetztes Urteil — einen Monat lang.
        #
        # *Eine Spannung, die man meldet und nicht auflöst, wird nach einem Monat nicht
        # mehr gelesen.* Aufgelöst hat sie der Owner, nicht dieser Code.
        #
        # Die Auflagen werden trotzdem weiter gesammelt: Wer das Modell zum Vergleich
        # heranzieht, soll wissen, woran er wäre, wenn er es je ausliefern wollte.
        zulaessig = False
        if "Community" in backbone.lizenz:
            auflagen.append(
                "Freie Nutzung nur unterhalb der Umsatzschwelle von 1 Mio USD pro Jahr. "
                "Darüber ist eine kommerzielle Lizenz nötig — das ist eine Bedingung, "
                "die kein Code prüfen kann und die beim Wachsen des Betriebs zutrifft."
            )
            # Nachgetragen 2026-08-18 aus dem Volltext der LICENSE.md, die im
            # ControlNet-Repo lesbar ist (das Basismodell selbst ist gated). Beide
            # Auflagen standen bisher nirgends — und beide treffen genau das, was dieses
            # Projekt tut.
            auflagen.append(
                "NENNUNGSPFLICHT: Die Lizenz verlangt den Hinweis 'Powered by Stability "
                "AI' bei Weitergabe. Das betrifft nicht nur das NOTICE, sondern jede "
                "Auslieferung eines damit erzeugten Bildes im Produkt."
            )
            auflagen.append(
                "Die Ausgaben dürfen NICHT verwendet werden, um fremde Basismodelle zu "
                "verbessern oder zu trainieren. Für dieses Projekt unmittelbar "
                "einschlägig: Ein LoRA auf Bildern dieses Modells wäre ein Verstoss, "
                "auch wenn das LoRA selbst auf einem freien Backbone sässe."
            )
        if "OpenRAIL" in backbone.lizenz:
            auflagen.append(
                f"'{backbone.lizenz}' enthält Nutzungsauflagen (verbotene "
                f"Verwendungszwecke), die an jeden Weitergabeempfänger durchgereicht "
                f"werden müssen."
            )
        if backbone.name == "sdxl-juggernaut":
            # Wörtlich von der Modellkarte, abgerufen 2026-08-18: "This model may not be
            # deployed behind paid API services without explicit licensing."
            #
            # Diese Schranke liegt OBERHALB der RAIL-Lizenz und ist an keiner der
            # bisherigen Kategorien ablesbar: `kommerziell_nutzbar=True` bleibt richtig
            # (persönliche und gestalterische Arbeit ist frei), aber unvollständig. Ein
            # eigenes Feld dafür wäre eine Registry für Einzelfälle — darum steht sie hier
            # als benannte Auflage, wo sie gelesen wird.
            auflagen.append(
                "ZUSÄTZLICH, oberhalb der Lizenz: Der Anbieter untersagt den Einsatz "
                "'behind paid API services' ohne gesonderte Lizenz (Modellkarte, geprüft "
                "2026-08-18). Für einen lokal laufenden Arbeitsplatz unerheblich — für "
                "einen entgeltlichen Renderdienst nicht. Wer das vorhat, klärt es vorher."
            )
        if not auflagen:
            auflagen.append(
                f"'{backbone.lizenz}' ist keine der unter Regel 1 genannten permissiven "
                f"Lizenzen. Vor Auslieferung im Original prüfen."
            )
        begruendung = (
            f"{backbone.name}: '{backbone.lizenz}' erlaubt kommerzielle Nutzung, ist aber "
            f"keine der vier Lizenzen, die Regel 1 nennt (MIT, Apache-2.0, BSD, MPL-2.0). "
            f"Owner-Entscheid 22.09.2026: nur zum Messen und Vergleichen, NIE im "
            f"ausgelieferten Produkt — dieselbe Behandlung wie FLUX. Was eine Auslieferung "
            f"verlangen würde: " + " ".join(auflagen)
        )

    # --- Die Lizenz hängt manchmal an der GRÖSSE, nicht am Namen ------------------------
    #
    # Der dritte Standort des Grössenriegels — der, an dem geurteilt wird. Alles bis
    # hierher liest die Felder des Eintrags; genau die sind es aber, die beim Abschreiben
    # eines benachbarten Eintrags mitwandern. Der Riegel steht darum ÜBER dem Datensatz:
    # Sagt die Tabelle nein, hilft kein `lizenz="Apache-2.0"` im Eintrag.
    # Der Stand VOR dem Riegel, und er entscheidet unten, ob die Begründung ersetzt oder
    # ergänzt wird. Eine leere Liste heisst: Der Satz oben behauptet Bedingungslosigkeit.
    # Eine gefüllte heisst: Er trägt seine Auflagen bereits mit — dann ist er nicht
    # widerlegt, sondern unvollständig, und Ersetzen wäre Löschen.
    auflagen_vor_dem_riegel = list(auflagen)

    riegel = groessen_riegel(backbone)
    if riegel["zulaessig"] is False:
        auflagen.extend(riegel["auflagen"])
        if zulaessig:
            begruendung = (
                f"{backbone.name}: Nach dem Lizenzfeld des Eintrags wäre dieses Modell "
                f"zulässig — nach seiner GRÖSSE ist es das nicht. "
                + " ".join(riegel["auflagen"])
            )
        else:
            # Der ältere Ausschlussgrund bleibt stehen; zwei Gründe sind zwei Gründe.
            begruendung += " HINZU KOMMT: " + " ".join(riegel["auflagen"])
        zulaessig = False
    elif riegel["auflagen"]:
        auflagen.extend(riegel["auflagen"])
        # Die Begründung wird ERSETZT, nicht ergänzt — aber nur dort, wo bis hierher ein
        # Freispruch stand. GEMESSEN 18.09.2026: Bis dahin wanderte der WIDERSPRUCH nur
        # in `auflagen`, während `begruendung` weiterhin wörtlich „ist permissiv und OHNE
        # WEITERE AUFLAGE mit Regel 1 vereinbar" sagte — ein Satz bestritt den anderen.
        # Wer nur die Begründung liest (und das tut jede Fehlermeldung, die sie
        # durchreicht), erfuhr nie, dass Tabelle und Eintrag auseinandergehen.
        #
        # Anhängen genügt dort nicht: Der alte Satz behauptet Bedingungslosigkeit, und die
        # ist jetzt widerlegt. Eine widerlegte Behauptung mit einem „aber" stehen zu
        # lassen, heisst sie stehen zu lassen.
        #
        # BERICHTIGT AM 18.09.2026, und der erste Anlauf war schlimmer als das Problem:
        # Ersetzt wurde BEDINGUNGSLOS, mit der Begründung «Der Ausgang bleibt
        # `zulaessig=True` — die Grösse ist ja freigegeben». Diese Prämisse ist falsch.
        # `zulaessig` kann hier längst `False` sein, denn die Lizenzprüfung oben läuft
        # zuerst. Nachgestellt mit einem 4B-Eintrag, dessen Lizenzfeld auf
        # nicht-kommerziell steht:
        #
        #     zulaessig         False          (richtig)
        #     begruendung       „Die Grösse ist unter Regel 1 freigegeben, aber …"
        #     verschwunden      „erlaubt keine kommerzielle Nutzung",
        #                       „Unter Regel 1 AUSGESCHLOSSEN", der Satz über LoRAs
        #
        # Das Urteil war richtig und der Satz daneben las sich wie ein Etikettenstreit.
        # **Ein Fehlschlag, der wie ein Erfolg aussieht, wird nicht gefunden — er wird
        # geglaubt**, und hier ging es um einen Lizenzausschluss.
        #
        # Steht also schon ein Ausschlussgrund, wird er VORANGESTELLT und der Widerspruch
        # kommt hinzu: zwei Gründe sind zwei Gründe, genau wie im Zweig darüber.
        #
        # ZWEITER BEFUND DERSELBEN DURCHSICHT: Ersetzt wurde auch dort, wo die alte
        # Begründung ihre eigenen Auflagen schon mittrug. Nachgestellt mit einem
        # 4B-Eintrag auf 'Stability AI Community License': `zulaessig` blieb `True`, und
        # aus der Begründung fielen die Umsatzschwelle von 1 Mio USD, die Nennungspflicht
        # 'Powered by Stability AI' und das Trainingsverbot heraus — alle drei standen
        # danach nur noch in `auflagen`. Dasselbe Loch, eine Ebene tiefer.
        #
        # Die Unterscheidung ist darum nicht `zulaessig`, sondern **ob der alte Satz
        # etwas behauptet hat, das jetzt widerlegt ist**:
        #
        #   keine Auflagen vorher  → der Satz sagt „bedingungslos". Widerlegt. ERSETZEN.
        #   Auflagen vorher        → der Satz trägt seine Bedingungen mit. Nicht
        #                            widerlegt, nur unvollständig. ERGÄNZEN.
        if zulaessig and not auflagen_vor_dem_riegel:
            begruendung = (
                f"{backbone.name}: Die Grösse ist unter Regel 1 freigegeben, aber die "
                f"Lizenzangabe des Eintrags deckt sich nicht mit der geprüften Quelle. "
                + " ".join(riegel["auflagen"])
            )
        else:
            begruendung += (
                " HINZU KOMMT: Die Grösse selbst wäre unter Regel 1 freigegeben, aber "
                "die Lizenzangabe des Eintrags deckt sich nicht mit der geprüften "
                "Quelle. " + " ".join(riegel["auflagen"])
            )

    # --- Die zweite Hälfte der Naht ---------------------------------------------------
    #
    # Ein Depth-ControlNet ist immer zwei Modelle. Bis zum 18.08.2026 hat diese Funktion
    # nur das Basismodell geprüft und damit systematisch die halbe Naht beurteilt.
    controlnet = _pruefe_controlnet(backbone)
    auflagen.extend(controlnet["auflagen"])
    if controlnet["zulaessig"] is False:
        # Die Kette ist so frei wie ihr unfreiestes Glied. Ein permissives Basismodell
        # rettet ein nicht-kommerzielles ControlNet nicht — beide Gewichte laufen im
        # selben Bild zusammen.
        #
        # Die Begründung wird ERGÄNZT, nicht ersetzt. War das Basismodell schon
        # ausgeschlossen, ist das der ältere und schwerere Grund; ihn zu überschreiben
        # hiesse, einen Ausschluss durch einen anderen zu verdecken — und dabei ginge
        # der Satz über die abgeleiteten LoRAs verloren, der beim Stil-Training zuschlägt.
        if zulaessig:
            begruendung = (
                f"{backbone.name}: Das Basismodell wäre zulässig, das dazugehörige "
                f"ControlNet '{backbone.controlnet_id}' ({backbone.controlnet_lizenz}) "
                f"ist es nicht. Unter Regel 1 AUSGESCHLOSSEN — eine Naht ist so frei wie "
                f"ihr unfreiestes Glied."
            )
        else:
            begruendung += (
                f" HINZU KOMMT: Auch das ControlNet '{backbone.controlnet_id}' steht "
                f"unter '{backbone.controlnet_lizenz}'. Die Naht ist damit BEIDSEITIG "
                f"zu — selbst ein permissives Basismodell derselben Familie würde sie "
                f"nicht retten."
            )
        zulaessig = False

    hinweis = hinweis_zur_herkunft(backbone.lizenz_quelle)
    if hinweis is not None:
        # Auch ein 'zulaessig: True' bleibt eine Behauptung, solange die Lizenz nicht am
        # Original gelesen wurde. Das gehört in dieselbe Antwort, nicht in eine Fussnote.
        auflagen.append(f"{hinweis} — vor produktivem Einsatz an der Modellkarte prüfen.")
        begruendung += f" ({hinweis}.)"

    return {
        # Sichtbar, nicht entschieden — siehe lizenzquelle.regel_1_spannung.
        "regel_1_spannung": lizenzquelle.regel_1_spannung(
            backbone.name, backbone.lizenz, zulaessig),
        "name": backbone.name,
        # Die zweite Hälfte der Naht, als eigenes Feld statt als Textprobe in `auflagen`.
        "controlnet": controlnet,
        # Die Grössenfrage ebenso: als Datum, nicht als Satz, den ein Aufrufer wieder
        # auseinandernehmen müsste. `zulaessig: None` heisst hier „andere Frage", nicht
        # „in Ordnung" — siehe `groessen_riegel`.
        "groessen_riegel": riegel,
        "lizenz": backbone.lizenz,
        "kommerziell_nutzbar": backbone.kommerziell_nutzbar,
        "zulaessig": zulaessig,
        "auflagen": tuple(auflagen),
        "lizenz_quelle": backbone.lizenz_quelle,
        # Die Antwort auf „ist die Herkunft ein Beleg?" als Datum statt als Textprobe.
        # Ohne dieses Feld musste ein Aufrufer auf Zeichenketten suchen — und traf dabei
        # das Wort „geprüft" auch in Auflagen, die mit der Herkunft nichts zu tun haben
        # (Juggernaut: „Modellkarte, geprüft 2026-08-18"). Genau daran ist ein Test
        # hängengeblieben, der etwas anderes zu prüfen glaubte.
        "lizenz_belegt": ist_belegt(backbone.lizenz_quelle),
        # Derselbe Satz, den die Auflage oben trägt — hier noch einmal für sich, damit
        # alle drei Registries dieselbe Form beantworten (``None`` heisst: belegt).
        "lizenz_hinweis": hinweis,
        "begruendung": begruendung,
    }


def vorhandene_dateien(name: str, modell_wurzel) -> dict:
    """Welche der benötigten Dateien liegen unter ``modell_wurzel`` — und welche fehlen?

    Args:
        name: Backbone-Name.
        modell_wurzel: Verzeichnis, in dem die Gewichte dieses Backbones liegen
            (``str`` oder ``Path``).

    Returns:
        ``{name, wurzel, wurzel_existiert, vorhanden, fehlend, vollstaendig}``.

        ``vollstaendig`` ist nur dann ``True``, wenn nichts fehlt. Eine nicht existierende
        Wurzel ist kein Fehler, sondern der Normalfall vor dem ersten Download: Dann
        fehlen schlicht alle Dateien und ``wurzel_existiert`` sagt, warum.

    Raises:
        BackboneError: Backbone unbekannt.

    Geprüft wird nur **Existenz**, nicht Grösse, Hash oder Ladbarkeit. Das ist Absicht:
    Diese Funktion soll auf jedem Rechner laufen, auch ohne GPU und ohne Gewichte, und
    beantworten „lohnt sich der Versuch überhaupt?" — bevor ein Subprozess startet und
    nach zwei Minuten mit einem Traceback zurückkommt.
    """
    backbone = hole(name)
    wurzel = Path(modell_wurzel)

    vorhanden: list[str] = []
    fehlend: list[str] = []
    for eintrag in backbone.dateien:
        # exists() statt is_file(): diffusers legt Modelle in Unterordnern ab
        # (transformer/, vae/), und ein Ordner ist hier eine ebenso gültige Einheit.
        (vorhanden if (wurzel / eintrag).exists() else fehlend).append(eintrag)

    return {
        "name": backbone.name,
        "wurzel": str(wurzel),
        "wurzel_existiert": wurzel.is_dir(),
        "vorhanden": tuple(vorhanden),
        "fehlend": tuple(fehlend),
        "vollstaendig": not fehlend,
    }
