"""RENDER — die Bildmodell-Stufe: Tiefenkarte hinein, Bild heraus.

Warum dieses Modul existiert
----------------------------
Zwischen der Geometrie (Blender-Multipass) und der QA (Geometrie- und Stil-Gate) fehlte
bisher das Stück, das überhaupt ein Bild erzeugt. Es ist zugleich das Stück mit der
grössten Versuchung, unprüfbar zu werden: Ein Bildmodell braucht eine GPU, 20 GB
Gewichte und ``torch``. Wäre die Verdrahtung an diese drei Dinge gebunden, liesse sich
hier — im Entwicklungscontainer ohne GPU — kein einziger Satz über sie beweisen.

Darum ist dieses Modul in zwei Teile geschnitten, und der Schnitt ist der eigentliche
Entwurf:

* Der **Kern** — Parameterprüfung, Backbone-Auflösung, Lizenzentscheid, Aufbau des
  Parameter- und Ergebnissatzes — ist reine stdlib. Er ist hier vollständig prüfbar.
* Die **Naht zum Modell** ist ein einziger injizierbarer Aufruf. Im Test ist das eine
  Attrappe, auf der HomeStation der Aufruf des echten Modells. Dieselbe Bauform wie
  ``_starte`` in ``seams.py`` und ``einbetter`` in ``stil_qa.py``.

Auf der HomeStation (RTX 5090, 32 GB) wird nur die Attrappe durch echte Gewichte
ersetzt. Alles andere — welcher Backbone erlaubt ist, welche Parameter unsinnig sind,
was im Ergebnis steht — ist dann bereits geprüft.

Warum nicht ComfyUI
-------------------
ComfyUI steht unter **GPL-3.0** und ist als Kernbestandteil unter Regel 1
ausgeschlossen. Die Bilderzeugung läuft deshalb direkt über ``diffusers``
(Apache-2.0) — nicht als Notlösung, sondern weil das die einzige Variante ist, die als
Bibliothek in ein permissiv lizenziertes Produkt eingeht (Regel 4: ohne Oberfläche
aufrufbar).

Der Vertrag zwischen Geometrie und Bild: die Depth-ControlNet-Naht
-------------------------------------------------------------------
Die in Blender gerenderte, normalisierte Tiefenkarte (``tiefe_norm.png``, nah = hell)
konditioniert das Modell. Das ist der ganze Punkt des Projekts: Das Modell soll die
**echte Kubatur übernehmen**, statt sich eine plausible auszudenken. Ein Render ohne
diese Konditionierung ist ein hübsches Bild von irgendeinem Haus — genau der Fall, den
``gate.py`` als belegten Anlass des Doppel-Gates beschreibt.

Daraus folgt eine harte Ablehnung: Backbones mit ``integriertes_edit`` (FLUX.2, HiDream)
haben **keine** Depth-ControlNet-Naht. Für sie fehlt eine eigene Adapterschicht. Dieses
Modul tut nicht so, als ginge es — es lehnt ab und sagt warum.

Regel 1 im ausführbaren Pfad
----------------------------
``backbone.pruefe_lizenz`` entscheidet, ob gerendert wird. Ein nicht kommerziell
nutzbares Modell (FLUX.1-dev, FLUX.2-dev) wird abgelehnt, **bevor** irgendetwas geladen
wird. Eine Lizenzregel, die nur in der Doku steht, wird beim nächsten „probier doch mal
FLUX" umgangen; eine, die den Lauf abbricht, nicht.

Warum Ablehnungen ein Ergebnis sind und keine Ausnahme
-------------------------------------------------------
:func:`rendere` wirft bei einer Ablehnung **nicht**, sondern liefert ein Ergebnis mit
``status='abgelehnt'`` und einer Begründung. Die Überlegung ist dieselbe wie in
``gate.py``: Eine Ausnahme kann jemand fangen und weiterlaufen; ein protokolliertes
``status='abgelehnt'`` mit ``bild_png=None`` kann niemand mit einem Erfolg verwechseln.
Dazu kommt der praktische Grund: Das Ergebnis reist über ``auftrag.baue_ergebnis``
zurück von der HomeStation, und dessen Statuswörter (``ok``, ``fehler``, ``abgelehnt``)
sind genau die hier verwendeten. Eine Ausnahme müsste der Ausführende erst wieder in
einen Satz übersetzen — und dabei ginge die Begründung verloren.

Geworfen wird nur dort, wo es gar kein sinnvolles Ergebnis geben kann: in
:func:`lade_modell` (kein ``torch``, keine Gewichte) und wenn :func:`rendere` etwas
bekommt, das gar kein :class:`RenderAuftrag` ist — dann gibt es keine Parameter, die man
protokollieren könnte.

Wo die Gewichte liegen — und warum das eine Startsperre war
------------------------------------------------------------
Bis zum 18.09.2026 stand hier ``VORGABE_MODELLWURZEL = "/ai"``. Das ist eine Konvention
der HomeStation; auf dem MacBook, das jetzt die Zielhardware ist, liegt ``/ai`` direkt
unter der nicht beschreibbaren Systemwurzel, und auf Windows gibt es den Pfad gar nicht.
Der erste Start einer fremden Maschine endete damit in einem Rechtefehler aus dem Inneren
einer Bibliothek, bevor ein einziges Modell geladen war.

Neu gilt eine Leiter aus drei Stufen (:func:`modellwurzel`): ``$AIIMAGING_MODELLE``,
dann ``/ai`` **falls vorhanden**, dann der Anwendungsdatenort des Betriebssystems
(:func:`anwendungsdaten_wurzel`).

Was sich für die HomeStation ändert — und was nicht
....................................................
Sie fährt denselben Code aus demselben Repo; ein ``git pull`` dort darf ihr Verhalten
nicht unangesagt ändern. **Gemessen** (`auf-20260823-36`, `auf-20260826-42`) läuft sie
mit gesetztem ``AIIMAGING_MODELLE=/mnt/data/ai-models/diffusers`` — Stufe 1, und die ist
unverändert. Für jeden Lauf, der die Variable setzt, ändert sich also nichts.

``/ai`` existiert dort **nicht**: `auf-20260823-36` sagt es ausdrücklich, und
`auf-20260823-38` zeigt es gemessen (*«unter '/ai/sdxl-juggernaut' (Verzeichnis
existiert: False)»*). Stufe 2 trifft auf der HomeStation also nicht — sie ist kein
Bestandsschutz, sondern eine Rückfalllinie für jede Maschine, die ``/ai`` doch führt.

Damit bleibt **eine** Verhaltensänderung drüben, und sie wird hier benannt statt
behauptet weg zu sein: Ein Lauf **ohne** ``AIIMAGING_MODELLE`` nannte bisher
``/ai/<modell>`` in seiner Meldung und nennt jetzt den Anwendungsdatenort. Der Lauf
scheitert in beiden Fällen (die Gewichte liegen weder hier noch dort) — nur der genannte
Pfad ist ein anderer. Das ist die Art Änderung, die nach CLAUDE.md angesagt gehört,
bevor sie ankommt.

Abhängigkeiten: keine. Reine stdlib. ``torch`` und ``diffusers`` werden **ausschliesslich
innerhalb** von :func:`lade_modell` importiert — ein Import auf Modulebene machte
``import aiimaging.render`` auf jedem Rechner ohne GPU-Stack unmöglich und hinge damit
die halbe Bildkette an Hardware, die es hier nicht gibt.
"""
from __future__ import annotations

import contextlib
import contextvars
import gc
import json
import math
import os
import platform
import re
import shlex
import sys
import tempfile
import time
from dataclasses import asdict, dataclass
from pathlib import Path, PurePosixPath, PureWindowsPath

from aiimaging import backbone, sprache

#: Die Konditionierung, die dieses Modul bedient. Alles andere braucht eine eigene
#: Adapterschicht und wird abgelehnt (siehe Modul-Docstring).
KOND_DEPTH_CONTROLNET = backbone.KOND_DEPTH_CONTROLNET
KOND_INTEGRIERTES_EDIT = backbone.KOND_INTEGRIERTES_EDIT
KONDITIONIERUNGEN = backbone.KONDITIONIERUNGEN

#: Vorgabe-Backbone, aus der Registry übernommen statt hier zweitgeschrieben. Ein
#: eigener Vorgabewert an dieser Stelle liefe beim nächsten Registry-Wechsel auseinander.
VORGABE_BACKBONE = backbone.VORGABE_BACKBONE

# --------------------------------------------------------------------------------------
# Wo die Gewichte liegen — drei Stufen, und die erste gehört der Umgebung
# --------------------------------------------------------------------------------------

#: Umgebungsvariable für die Modellwurzel. Sie hat Vorrang vor allem anderen: Wer eine
#: eigene Ablage hat, nennt sie hier und behält sie. Dasselbe Muster wie
#: ``AIIMAGING_BLENDER`` in ``seams.py``.
UMGEBUNG_MODELLE = "AIIMAGING_MODELLE"

#: Die Ablage der HomeStation (siehe ``auftrag.py``): Dort liegen die Gewichte unter
#: ``/ai``, jedes Modell in einem eigenen Unterordner mit seinem Registry-Namen.
#:
#: Der Pfad wird **vor** dem Betriebssystem-Vorgabeort geprüft — aber nur, wenn es ihn
#: als Verzeichnis wirklich gibt. Auf einem MacBook gibt es ihn nicht (``/`` ist dort die
#: nicht beschreibbare Wurzel), auf Windows kennt ihn niemand; dort fällt die Stufe still
#: weg. Sie kostet einen ``is_dir``-Aufruf.
#:
#: **Diese Stufe ist NICHT der Bestandsschutz der HomeStation** — das wäre eine bequeme
#: Behauptung, und sie ist gemessen falsch: `auf-20260823-36` hält fest, dass ``/ai``
#: *«auf dieser Maschine nicht existiert»*, und `auf-20260823-38` zeigt es im Lauf
#: (*«Verzeichnis existiert: False»*). Die HomeStation bleibt bei ihrer Ablage, weil sie
#: ``AIIMAGING_MODELLE`` setzt — Stufe 1, gemessen in `auf-20260823-36` und
#: `auf-20260826-42`. Was diese Stufe leistet, ist schmaler: Jede Maschine, die ``/ai``
#: **doch** führt, behält es, ohne etwas zu setzen. Der Rest steht im Modul-Docstring,
#: samt der einen Verhaltensänderung, die drüben bleibt.
ALTWURZEL_HOMESTATION = "/ai"

#: Woher die Wurzel stammt. Die Auskunft gehört ins Ergebnis: „nicht gefunden" braucht
#: je nach Herkunft einen anderen Handgriff (Variable setzen / Variable berichtigen /
#: Ordner anlegen).
HERKUNFT_UMGEBUNG = "umgebung"
HERKUNFT_ALTWURZEL = "altwurzel"
HERKUNFT_ANWENDUNGSDATEN = "anwendungsdaten"
#: Aus der Einheit des Abholers gelesen (auf-20261021-301, A6) — siehe :func:`modellwurzel`.
HERKUNFT_ABHOLER = "abholer-einheit"

#: Die Nutzereinheit des Abholers. Sie traegt ``Environment=AIIMAGING_MODELLE=…`` (siehe
#: ``betrieb/kosmo-abholer.service``) — die Einstellung, mit der der Abholer seine Gewichte
#: findet. Ein Prozess ausserhalb des Dienstes erbt diese Umgebung nicht.
EINHEIT_ABHOLER = "kosmo-abholer.service"

#: Ordnername unter den Anwendungsdaten. Gross auf macOS und Windows, klein unter XDG —
#: so schreiben es die jeweiligen Konventionen, und ein Ordner, der aussieht wie die
#: Nachbarn, wird von seinem Besitzer wiedererkannt.
ANWENDUNG = "Visbox"
ANWENDUNG_KLEIN = "visbox"

#: Unterordner unter dem Anwendungsordner. Getrennt, weil unter denselben Anwendungsdaten
#: später anderes liegen kann (Zwischenstände, Protokolle) und Gewichte zweistellige
#: Gigabyte gross sind — wer aufräumt, soll einen Ordner treffen können.
UNTERORDNER_MODELLE = "modelle"


def _ist_absolut(wert, system) -> bool:
    """Ist dieser Pfad **auf dem gemeinten System** absolut?

    **Der Anlass** (Gegenpruefung 18.09.2026, gemessen und nicht vermutet): Bis dahin
    stand hier schlicht ``Path(wert).is_absolute()``. ``Path`` ist aber der Pfadtyp des
    *laufenden* Rechners — auf Linux eine ``PosixPath``, und die haelt
    ``C:/Users/nutzer/AppData/Local`` fuer **relativ**. Der Windows-Zweig fiel damit auf
    jedem Linux-Rechner immer durch die Pruefung; was danach herauskam, war der Rueckfall
    ``heim/AppData/Local`` und nie der gelesene Wert. Belegt wurde das so: Ersetzt man in
    :func:`anwendungsdaten_wurzel` ``LOCALAPPDATA`` durch ``APPDATA``, blieben vorher
    **alle** Proben gruen — ein Waechter, der nicht faellt, bewacht nichts.

    Die Naht ``system=`` gibt es genau dafuer, dass der Windows- und der macOS-Weg auch
    auf einem Linux-Container belegbar sind. Eine Naht, die etwas anderes rechnet als die
    Zielmaschine, belegt aber nichts — also wird hier nach den Regeln des **gemeinten**
    Systems gerechnet: ``PureWindowsPath`` fuer Windows, sonst ``PurePosixPath``. Beide
    rechnen rein, ohne das Dateisystem anzufassen.

    Auf echtem Windows ist ``Path`` eine ``WindowsPath`` und damit selbst eine
    ``PureWindowsPath``; dort aendert sich das Urteil nicht. Was sich aendert, steht bei
    :func:`anwendungsdaten_wurzel`.
    """
    # `os.fspath` und nicht der Wert selbst: Wird ein fertiger Pfad eines **anderen**
    # Geschmacks uebergeben (eine `PosixPath` etwa), uebernimmt `PureWindowsPath` dessen
    # bereits zerlegte Teile, statt neu zu zerlegen — `PureWindowsPath(PosixPath(
    # "C:/Users/nutzer")).is_absolute()` ergibt **False** (gemessen, Python 3.11). Ueber
    # die Zeichenkette wird neu gelesen, und nur das beantwortet die gestellte Frage.
    text = os.fspath(wert)
    if system == "Windows":
        return PureWindowsPath(text).is_absolute()
    return PurePosixPath(text).is_absolute()


def anwendungsdaten_wurzel(*, system=None, umgebung=None, heim=None) -> Path:
    """Der Ort, an dem dieses Betriebssystem Anwendungsdaten erlaubt.

    **Der Anlass** (18.09.2026, Umstellung auf Visbox): Zielhardware war damals der Laptop
    einer Studierenden — ein MacBook M1 Max, nicht mehr die HomeStation. *Diese Prämisse
    ist am 21.09.2026 zurückgenommen worden (E21); diese Funktion bleibt.* Sie ersetzt
    einen Pfad, der nur auf einer Maschine existiert, durch den je System üblichen Ort —
    das ist unter Regel 4 richtig, gleich welche Maschine die Referenz ist. Der bisherige
    Vorgabepfad ``/ai`` ist dort ein Ordner direkt unter der Systemwurzel, und die ist
    nicht beschreibbar. Wer Visbox startet, bekommt einen Rechtefehler aus dem Inneren
    einer Bibliothek, bevor ein einziges Modell geladen wird. Auf Windows gibt es ``/ai``
    überhaupt nicht.

    Gewählt wird je System der übliche Ort — **gesetzt** nach der jeweiligen Konvention,
    nicht gemessen:

    * **macOS**: ``~/Library/Application Support/Visbox/modelle``. Apple sieht
      *Application Support* für Daten vor, die eine Anwendung selbst anlegt und die der
      Benutzer nicht direkt bearbeitet.
    * **Windows**: ``%LOCALAPPDATA%\\Visbox\\modelle`` — **Local**, nicht *Roaming*:
      Roaming wird zwischen Maschinen synchronisiert, und zwanzig Gigabyte Gewichte durch
      ein Firmennetz zu schieben ist kein Versehen, das man einer Studentin zumutet.
    * **Linux und alles übrige**: ``$XDG_DATA_HOME/visbox/modelle``, ersatzweise
      ``~/.local/share/visbox/modelle`` (XDG Base Directory Specification).

    Die XDG-Spezifikation verlangt ausdrücklich, eine **relative** Angabe in
    ``XDG_DATA_HOME`` zu ignorieren; dasselbe gilt hier für ``LOCALAPPDATA``. Ein
    relativer Modellpfad zeigte je nach Arbeitsverzeichnis woandershin — das ist genau
    die Sorte Fehler, die als Modellfehler missverstanden wird.

    **Und dasselbe gilt für ``heim``** (Gegenprüfung 18.09.2026): Bis dahin prüfte diese
    Funktion die beiden Variablen und das Heimverzeichnis nicht. ``heim="~"`` ergab
    ``~/.local/share/visbox/modelle`` — relativ, also genau der Fehler, den der Absatz
    darüber beschreibt. Erreichbar ist das nicht nur über die Naht: ``expanduser("~")``
    gibt ``"~"`` unverändert zurück, wenn sich weder ``HOME`` noch ein Eintrag in der
    Benutzerdatenbank finden lässt. Siehe den Ersatz unten im Code.

    **Absolut nach den Regeln welches Systems?** Nach denen von ``system`` — siehe
    :func:`_ist_absolut`. Das ist eine **Verhaltensänderung** gegenüber dem Stand vor dem
    18.09.2026, und sie betrifft genau einen Fall: einen Aufruf mit ``system="Windows"``
    auf einem Nicht-Windows-Rechner. Ein Windows-Pfad mit Laufwerksbuchstabe
    (``C:/…``) galt dort bisher als relativ und wurde still verworfen; jetzt gilt er als
    absolut und wird verwendet — also so, wie es die Zielmaschine täte. Auf echtem
    Windows, macOS und Linux ändert sich nichts.

    Args:
        system: Naht für die Probe. ``None`` heisst :func:`platform.system`. Nur so lässt
            sich der macOS- und der Windows-Weg auf einem Linux-Container belegen — ohne
            diese Naht wäre der Befund, um den es hier geht, unprüfbar.
        umgebung: Naht für die Probe. ``None`` heisst ``os.environ``.
        heim: Naht für die Probe. ``None`` heisst das Heimverzeichnis dieses Benutzers.

    Reine Pfadrechnung — mit **einer** Ausnahme, und die steht hier, weil ein Satz, der
    eine Eigenschaft behauptet, die nicht gilt, schlimmer ist als gar keiner: Lässt sich
    das Heimverzeichnis nicht ermitteln, fragt der Ersatz einmal
    :func:`tempfile.gettempdir`, und der legt beim ersten Aufruf eine Probedatei an und
    entfernt sie wieder. Auf jedem Rechner mit Heimverzeichnis — also in jedem normalen
    Lauf — wird nichts angelegt, nichts geprüft und nichts geladen.
    """
    system = platform.system() if system is None else system
    umgebung = os.environ if umgebung is None else umgebung
    # `expanduser("~")` statt `Path.home()`: Es wirft nicht, wenn sich das
    # Heimverzeichnis nicht ermitteln lässt. Ein Import, der wegen eines fehlenden HOME
    # abbricht, machte das ganze Modul unbenutzbar — und dieses Modul wird importiert,
    # lange bevor jemand ein Gewicht sucht.
    heim = Path(os.path.expanduser("~")) if heim is None else Path(heim)
    if not _ist_absolut(heim, system):
        # Der Ersatz ist der Temporärordner: absolut, vorhanden, beschreibbar. Er ist
        # keine gute Ablage für zwanzig Gigabyte Gewichte — aber `modellwurzel_lage`
        # nennt ihn dann im Klartext samt Handgriff, und das ist mehr, als ein relativer
        # Pfad je zugelassen hätte. Abbrechen fällt aus (siehe oben), und ein relatives
        # Ergebnis durchzulassen wäre das, was diese Funktion für `XDG_DATA_HOME` und
        # `LOCALAPPDATA` ausdrücklich abwehrt.
        heim = Path(tempfile.gettempdir())

    if system == "Darwin":
        return heim / "Library" / "Application Support" / ANWENDUNG / UNTERORDNER_MODELLE
    if system == "Windows":
        lokal = umgebung.get("LOCALAPPDATA")
        basis = Path(lokal) if lokal and _ist_absolut(lokal, system) \
            else heim / "AppData" / "Local"
        return basis / ANWENDUNG / UNTERORDNER_MODELLE
    xdg = umgebung.get("XDG_DATA_HOME")
    basis = Path(xdg) if xdg and _ist_absolut(xdg, system) \
        else heim / ".local" / "share"
    return basis / ANWENDUNG_KLEIN / UNTERORDNER_MODELLE


#: Der Vorgabeort dieses Rechners, einmal beim Import gerechnet. Er bleibt ein
#: beschreibbarer Name (und keine Funktion), weil Proben ihn ersetzen und weil ein
#: Herkunftspfad, den man nicht nennen kann, in keiner Fehlermeldung auftaucht.
#: **Setzung**, keine Messung: Ob dort etwas liegt, sagt :func:`modellwurzel_lage`.
VORGABE_MODELLWURZEL = str(anwendungsdaten_wurzel())


def abholer_einheit_pfad(*, umgebung=None, heim=None) -> Path:
    """Wo systemd die Nutzereinheit des Abholers sucht: ``$XDG_CONFIG_HOME`` oder ``~/.config``.

    Reine Pfadrechnung. Dieselbe Rechnung wie ``tests/test_betriebseinheiten.py``.
    """
    umgebung = os.environ if umgebung is None else umgebung
    heim = Path(os.path.expanduser("~")) if heim is None else Path(heim)
    xdg = umgebung.get("XDG_CONFIG_HOME")
    basis = Path(xdg) if xdg and Path(xdg).is_absolute() else heim / ".config"
    return basis / "systemd" / "user" / EINHEIT_ABHOLER


def modellwurzel_der_einheit(pfad, *, heim=None) -> Path | None:
    """Die Modellwurzel, die eine systemd-Einheit in ``Environment=`` setzt — oder ``None``.

    **Der Anlass (auf-20261021-301, A6):** Ausserhalb des Abholers suchte der Tiefenschaetzer
    seine Gewichte im Benutzerordner und meldete einen Fehler — der Abholer kennt die Ablage
    nur, weil seine Einheit ``AIIMAGING_MODELLE`` setzt. Gelesen wird darum **dieselbe
    Einstellung**, statt einen Pfad ins Repo zu schreiben (Regel 3).

    Gilt die letzte Zuweisung (so liest es systemd). ``%h`` wird zum Heimverzeichnis. Nur ein
    absoluter Pfad zaehlt. Eine fehlende oder unlesbare Einheit ist ``None`` — kein Fehler.
    """
    try:
        text = Path(pfad).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    heim = os.path.expanduser("~") if heim is None else str(heim)
    gefunden = None
    for zeile in text.splitlines():
        zeile = zeile.strip()
        if not zeile.startswith("Environment="):
            continue
        try:
            teile = shlex.split(zeile[len("Environment="):])
        except ValueError:
            continue
        for teil in teile:
            name, gleich, wert = teil.partition("=")
            if gleich and name == UMGEBUNG_MODELLE:
                gefunden = wert.replace("%h", heim)
    if not gefunden or not Path(gefunden).is_absolute():
        return None
    return Path(gefunden)

#: Obergrenze für die Schrittzahl. Nicht physikalisch begründet, sondern als Schutz vor
#: dem Tippfehler: ``schritte=2000`` läuft nicht falsch, es läuft stundenlang und
#: blockiert die einzige GPU des Projekts. Wer mehr braucht, hebt die Grenze bewusst an.
MAX_SCHRITTE = 200

#: Obergrenze für den Seed. 2**32-1 ist die Grenze, die ``numpy`` verträgt; ``torch``
#: könnte mehr, aber ein Seed, der nur in einem der beiden Räume gültig ist, ist für die
#: Reproduzierbarkeit wertlos.
MAX_SEED = 2 ** 32 - 1

#: Statuswörter. Wortgleich mit ``auftrag.baue_ergebnis`` — ein Render-Ergebnis soll
#: ohne Übersetzung in ein HomeStation-Ergebnis passen.
STATUS_OK = "ok"
STATUS_ABGELEHNT = "abgelehnt"
STATUS_FEHLER = "fehler"
STATUSSE = (STATUS_OK, STATUS_ABGELEHNT, STATUS_FEHLER)

#: Betriebsarten. Beide konditionieren über die Tiefenkarte; sie unterscheiden sich
#: darin, ob es ein Ausgangsbild gibt, das überschrieben wird.
MODUS_TXT2IMG = "txt2img"
MODUS_IMAGE_EDIT = "image_edit"

#: A0062 (Owner 31.10.2026): Ein Modell mit ``Backbone.nur_forschung`` rechnet nur vom
#: Beauty-Render — ein Lauf ohne ``beauty_png`` wird in :func:`pruefe_auftrag` abgewiesen,
#: bevor etwas geladen wird. Gilt fuer jedes Forschungsmodell, nicht nur fuer FLUX 3.
SATZ_FORSCHUNG_NUR_VOM_RENDER = "FORSCHUNGSMODELL NUR VOM RENDER"
#: A0062b: Die hoechste Staerke (``denoise``), mit der ein Forschungsmodell vom Beauty-Render aus
#: neu malt — dieselbe Grenze wie der Bildeingang (A0051c, gemessen bis 0,8).
FORSCHUNG_DENOISE_HOECHSTENS = 0.8

#: Nur als ``modus_gerechnet``: Bestellt war ``txt2img``, die Pipeline hat aber keinen
#: Steuereingang, und die Tiefenkarte ging als Eingangsbild hin. Bis zum 30.09.2026 stand
#: dort ``txt2img`` — eine Bearbeitung der Tiefenkarte ist aber kein Text-zu-Bild-Lauf
#: (Befund auf-20260929-178).
MODUS_TIEFE_ALS_BILD = "tiefe_als_bild"
#: Cycles-Bild **und** Tiefe zugleich (Entscheid 117, 21.10.2026): bestellt nur über
#: ``RenderAuftrag.bildeingang_staerke`` (Messschalter ``vis.bildeingang``), gerechnet über den
#: vorbereiteten Weg des Eintrags (:data:`aiimaging.backbone.BILDEINGANG_EIGENER_START`).
#: **Am Gerät ungemessen** — auf-20261021-298 misst, ob das Bild ankommt.
MODUS_BILD_UND_TIEFE = "bild_und_tiefe"
#: A0065 · Die Modi, in denen der Beauty-Render ins Modell geht. Nur ein Lauf, dessen Modell genau
#: einen davon so meldet, wie er bestellt war, liefert ein Bild (:func:`engstelle_vom_render`).
MODI_VOM_RENDER = (MODUS_IMAGE_EDIT, MODUS_BILD_UND_TIEFE)


def masstreue_satz_ohne_beauty() -> str:
    """Der Satz, wenn ein Lauf ohne Beauty-Render (``beauty_png``) bestellt ist (A0065)."""
    from aiimaging import kosmo_szene as _ks  # noqa: PLC0415 — oertlich, kein Ring beim Laden
    return (f"{_ks.SATZ_MASSTREUE}: Kein Beauty-Render (beauty_png) im Auftrag — ein Lauf nur aus "
            f"Text und Tiefe wird nicht gerechnet. Jedes KI-Bild startet vom Beauty-Render derselben "
            f"Kamera (Owner-Entscheid 31.10.2026 «Immer vom Render»).")


def masstreue_satz_engstelle(modus_bestellt, modus_gerechnet) -> str:
    """Der Satz der Engstelle (A0065): das Grundbild ist nicht nachweislich angekommen."""
    from aiimaging import kosmo_szene as _ks  # noqa: PLC0415 — oertlich, kein Ring beim Laden
    if modus_bestellt == MODUS_BILD_UND_TIEFE:
        # Derselbe Wortlaut wie seit A0051c (Mangel 3) — Proben und Anzeigen lesen ihn.
        return _ks.masstreue_satz_nicht_angekommen(modus_gerechnet)
    beleg = ("das Modell meldete keinen Modus — ein unbelegter Lauf gilt nicht als vom Render"
             if modus_gerechnet is None else
             f"gerechnet wurde {modus_gerechnet!r} — das Grundbild ist NICHT angekommen")
    return (f"{_ks.SATZ_MASSTREUE}: Bestellt war {modus_bestellt!r} vom Beauty-Render, {beleg}. Ein Bild "
            f"ohne angekommenen Beauty-Render wird nicht geliefert (Owner-Entscheid 31.10.2026 "
            f"«Immer vom Render»).")


def engstelle_vom_render(beauty_png, modus_bestellt, modus_gerechnet) -> str | None:
    """**A0065 · Die eine Engstelle am letzten Schritt vor dem Bild.** ``None``: das Bild darf raus.

    Geliefert wird nur, wenn ein Beauty-Render bestellt war, der Modus einer mit Grundbild ist
    (:data:`MODI_VOM_RENDER`) und das Modell **genau diesen** Modus gerechnet zu haben meldet.
    ``None`` als gerechneter Modus (Modell als Pfad, fremde Naht) ist kein Beleg. Gilt für jedes
    Modell und jeden Weg, weil jeder Weg durch :func:`rendere` geht (Knoten, Nachrender,
    Abholer, Bibliothek, Homeworker). Sonst: der Satz, mit dem der Lauf ohne Bild endet.
    """
    if not beauty_png:
        return masstreue_satz_ohne_beauty()
    if modus_bestellt not in MODI_VOM_RENDER or modus_gerechnet != modus_bestellt:
        return masstreue_satz_engstelle(modus_bestellt, modus_gerechnet)
    return None


class RenderError(RuntimeError):
    """Der Render kann nicht einmal versucht werden.

    Bewusst eine Ausnahme und kein Ergebnis: Sie fliegt nur dort, wo es nichts zu
    protokollieren gäbe — kein ``torch``, keine Gewichte, oder gar kein Auftrag. Alles,
    was einen Auftrag hat, wird als Ergebnis mit ``status`` und ``error`` beantwortet
    (siehe Modul-Docstring).
    """


@dataclass(frozen=True)
class RenderAuftrag:
    """Ein Bildauftrag — alles, was einen Render vollständig bestimmt.

    Args:
        depth_png: Normalisierte Tiefenkarte aus dem Blender-Multipass (nah = hell).
            **Pflicht.** Ohne sie gäbe es keine Konditionierung, und das Modell erfände
            eine Kubatur — genau der Fall, gegen den dieses Projekt antritt.
        prompt: Was zu sehen sein soll. Die Kubatur kommt aus der Tiefenkarte, der Prompt
            trägt Material, Licht und Stimmung.
        negativ_prompt: Was nicht zu sehen sein soll.
        backbone: Name aus :data:`aiimaging.backbone.BACKBONES`. **Kein freier Text** —
            der Eintrag entscheidet über Lizenz und Konditionierungsart.
        seed: Startwert des Zufalls. Gehört zwingend ins Ergebnis: Ohne ihn ist ein
            Render nicht wiederholbar, und ohne Wiederholbarkeit gibt es keine
            Schwellenstudie.
        schritte: Anzahl Diffusionsschritte.
        controlnet_staerke: Wie stark die Tiefenkarte das Bild bindet, 0..1. Klein heisst
            freier und schöner, gross heisst geometrietreuer. Diese Zahl ist der
            eigentliche Regler des Projekts — sie gehört deshalb ins Ergebnis.
        fuehrung: ``guidance_scale`` — wie stark der Prompt das Bild zwingt. ``None``
            übernimmt den Wert des Backbones; hat auch der keinen, greift die Vorgabe von
            ``diffusers``, und das Ergebnis sagt es als Hinweis. Unterhalb von 1.0 ist der
            **negative Prompt wirkungslos**, weil die klassifikatorfreie Führung dann
            abgeschaltet ist.
        denoise: Wie stark das Ausgangsbild überschrieben wird, 0..1. Wirkt nur, wenn
            ``beauty_png`` gesetzt ist (Modus ``image_edit``); ohne Ausgangsbild gibt es
            nichts zu überschreiben. Der Wert wird dann nicht heimlich verworfen, sondern
            als Hinweis im Ergebnis vermerkt.
        beauty_png: Beauty-Pass aus dem Multipass als Anker. Gesetzt heisst echtes
            Image-Edit statt txt2img — das Modell arbeitet am gerenderten Bild weiter,
            statt aus dem Nichts zu beginnen.
        ausgabe_png: Wohin das Bild geschrieben werden soll. ``None`` überlässt die Wahl
            dem Modell — dann entfällt allerdings der Schutz gegen ein liegengebliebenes
            Bild aus einem früheren Lauf (siehe :func:`rendere`).
        modell_wurzel: Verzeichnis der Gewichte dieses Backbones. ``None`` heisst
            :func:`standard_modell_wurzel`. Wird **nicht** geprüft, solange ein fertiges
            Modell übergeben wird — sonst wäre kein Testlauf ohne Gewichte möglich.

    ``frozen=True``: Ein Auftrag ist das Protokoll dessen, was gerechnet wurde. Würde ihn
    jemand während des Laufs verändern, stimmte das protokollierte Ergebnis nicht mehr
    mit der Rechnung überein — und die Reproduzierbarkeit wäre eine Behauptung.
    """

    depth_png: str
    prompt: str
    negativ_prompt: str = ""
    backbone: str = VORGABE_BACKBONE
    seed: int = 0
    schritte: int = 20
    controlnet_staerke: float = 0.8
    denoise: float = 0.6
    fuehrung: float | None = None
    beauty_png: str | None = None
    ausgabe_png: str | None = None
    modell_wurzel: str | None = None
    #: Der Messschalter «Cycles-Bild und Tiefe» (Entscheid 117): eine Stärke in (0, 1] —
    #: wie viel vom Fahrplan neu gemalt wird. ``None`` (Vorgabe) heisst aus, und dann ist
    #: der Lauf Wort für Wort der von vorher. Verlangt ``beauty_png`` und einen Eintrag mit
    #: ``bildeingang_weg``.
    bildeingang_staerke: float | None = None
    #: Der Messschalter «Umriss halten im Lauf» (Strang Treue, 21.10.2026): Pfad einer
    #: Freigabemaske (weiss = die KI malt, schwarz = das Cycles-Bild ``beauty_png`` bleibt),
    #: siehe :mod:`aiimaging.umrisshalt`. ``None`` (Vorgabe) heisst aus, und dann ist der Lauf
    #: Wort für Wort der von vorher. Verlangt ``beauty_png``.
    umriss_halten_png: str | None = None


def modellwurzel(*, umgebung=None, einheit=None) -> tuple[Path, str]:
    """Welche Modellwurzel auf diesem Rechner gilt — **und woher sie kommt**.

    Drei Stufen, in dieser Reihenfolge, und die Reihenfolge ist der ganze Entwurf:

    1. ``$AIIMAGING_MODELLE`` — die Umgebung gewinnt immer. Sie ist der Weg, auf dem eine
       Maschine ihre Ablage festschreibt, ohne dass wir Code ändern.

       **1b. Die Einheit des Abholers** (seit auf-20261021-301, A6): Ist die Variable nicht
       gesetzt, gilt ``AIIMAGING_MODELLE`` aus der installierten Nutzereinheit
       :data:`EINHEIT_ABHOLER` — **nur, wenn der Ordner dort existiert**. So findet ein
       Prozess ausserhalb des Dienstes (ein Messskript, der Tiefenschaetzer von Hand)
       dieselbe Ablage wie der Abholer. Wo die Einheit fehlt (Mac, Container), faellt die
       Stufe still weg. Mit ``umgebung=`` nur, wenn auch ``einheit=`` genannt ist.
    2. :data:`ALTWURZEL_HOMESTATION` (``/ai``) — **aber nur, wenn es den Ordner gibt.**
       Wer ``/ai`` führt, behält es, ohne etwas zu setzen; bei einer Studentin fällt die
       Stufe durch. Sie ist ausdrücklich **nicht** der Bestandsschutz der HomeStation:
       Dort gibt es ``/ai`` gemessen nicht (`auf-20260823-36`, `auf-20260823-38`), dort
       trifft Stufe 1. Siehe :data:`ALTWURZEL_HOMESTATION`.
    3. :data:`VORGABE_MODELLWURZEL` — der Anwendungsdatenort dieses Betriebssystems
       (siehe :func:`anwendungsdaten_wurzel`).

    Returns:
        ``(wurzel, herkunft)`` mit ``herkunft`` aus :data:`HERKUNFT_UMGEBUNG`,
        :data:`HERKUNFT_ALTWURZEL`, :data:`HERKUNFT_ANWENDUNGSDATEN`.

    Args:
        umgebung: Naht für die Probe. ``None`` heisst ``os.environ`` — **und nur dann**
            liefert Stufe 3 die Modulkonstante :data:`VORGABE_MODELLWURZEL`.

            Das war bis zum 18.09.2026 anders, und es war eine halbe Naht (gemessen):
            ``modellwurzel(umgebung={"XDG_DATA_HOME": "/erfundenes/xdg"})`` ergab den
            Anwendungsdatenort *dieses* Rechners, während
            ``anwendungsdaten_wurzel(umgebung=dasselbe)`` ``/erfundenes/xdg/…`` ergab.
            Stufe 3 las eben die Konstante, und die wird **einmal beim Import** gerechnet.
            Eine Naht, die nur zwei von drei Stufen erreicht, kann die dritte nicht
            prüfen — sie sieht bloss so aus.

            Neu: Wird eine Umgebung übergeben, rechnet auch Stufe 3 mit ihr. Das ist eine
            **Verhaltensänderung**, und sie trifft ausschliesslich Aufrufe mit
            ``umgebung=``; ohne Argument bleibt alles, wie es war — auch für Proben, die
            :data:`VORGABE_MODELLWURZEL` ersetzen.
    """
    # WARUM vorher gemerkt: Eine Zeile später ist `umgebung` in beiden Fällen belegt, und
    # die Unterscheidung wäre verloren. Sie lautet nicht „ist das os.environ?", sondern
    # „hat der Aufrufer eine Umgebung genannt?" — nur im zweiten Fall darf Stufe 3 die
    # Modulkonstante übergehen, die Proben absichtlich ersetzen.
    eigene_umgebung = umgebung is not None
    umgebung = os.environ if umgebung is None else umgebung
    if (gesetzt := umgebung.get(UMGEBUNG_MODELLE)):
        return Path(gesetzt), HERKUNFT_UMGEBUNG
    # 1b: DIESELBE EINSTELLUNG WIE DER ABHOLER (auf-20261021-301, A6).
    if einheit is None and not eigene_umgebung:
        einheit = abholer_einheit_pfad()
    if einheit is not None:
        aus_einheit = modellwurzel_der_einheit(einheit)
        try:
            einheit_trifft = aus_einheit is not None and aus_einheit.is_dir()
        except OSError:
            einheit_trifft = False
        if einheit_trifft:
            return aus_einheit, HERKUNFT_ABHOLER
    alt = Path(ALTWURZEL_HOMESTATION)
    try:
        alt_vorhanden = alt.is_dir()
    except OSError:
        # Ein unlesbarer Ort ist keine Antwort, also zählt er nicht als Treffer. Auf
        # einem gesperrten Laufwerk soll der Start nicht an dieser Frage scheitern.
        alt_vorhanden = False
    if alt_vorhanden:
        return alt, HERKUNFT_ALTWURZEL
    if eigene_umgebung:
        return anwendungsdaten_wurzel(umgebung=umgebung), HERKUNFT_ANWENDUNGSDATEN
    return Path(VORGABE_MODELLWURZEL), HERKUNFT_ANWENDUNGSDATEN


def standard_modell_wurzel(backbone_name: str) -> Path:
    """Wo die Gewichte eines Backbones vermutet werden, wenn nichts angegeben ist.

    :func:`modellwurzel` plus der Registry-Name als Unterordner. Die Umgebungsvariable
    hat Vorrang, damit die Ablage austauschbar bleibt — dasselbe Muster wie
    ``AIIMAGING_BLENDER`` in ``seams.py``.

    Es wird **nichts geladen und nichts angelegt** — aber der Satz „nichts geprüft", der
    hier bis zum 18.09.2026 stand, war falsch (Gegenprüfung desselben Tages): Stufe 2 von
    :func:`modellwurzel` fragt das Dateisystem einmal, ob es
    :data:`ALTWURZEL_HOMESTATION` als Verzeichnis gibt. Ein ``is_dir``-Aufruf, mehr nicht,
    und ein Fehler daraus wird dort gefangen.

    Was der Satz sagen wollte, gilt weiterhin: Diese Funktion ist auch dort aufrufbar, wo
    kein einziges Gewicht liegt, und sie sagt nichts darüber, ob dort etwas liegt — das
    beantwortet :func:`modellwurzel_lage`.
    """
    return modellwurzel()[0] / backbone_name


def wurzel_fuer(name: str) -> Path:
    """Die Standard-Modellwurzel eines **Registereintrags** — samt ``gewichte_ordner``.

    Anlass (`auf-20260930-199`): ``z-image-turbo-union21`` teilt die Basis mit
    ``z-image-turbo``; aus dem Namen allein fand der Ladeweg sie nicht. Ein Name, den das
    Register nicht kennt, bleibt sein eigener Ordner (so bisher).
    """
    return standard_modell_wurzel(_gewichte_ordner(name))


def _gewichte_ordner(name: str) -> str:
    """Der Ordnername der Gewichte eines Eintrags — ``gewichte_ordner`` oder der Name."""
    try:
        eintrag = backbone.hole(name)
    except backbone.BackboneError:
        return name
    return getattr(eintrag, "gewichte_ordner", None) or eintrag.name


def schreibprobe(pfad) -> dict:
    """Dürfte dort etwas angelegt werden? — gefragt am nächsten vorhandenen Elternordner.

    Warum der Elternordner: Die Modellwurzel selbst gibt es ja gerade nicht, sonst stünde
    die Frage nicht. Beschreibbar sein muss der Ort, an dem sie entstünde.

    Returns:
        ``{pfad, anker, beschreibbar, grund}``. ``beschreibbar`` ist ``None``, wenn die
        Frage **nicht gemessen** werden konnte — nicht ``False``: „darf nicht" und „weiss
        nicht" verlangen verschiedene Handgriffe, und die dritte Antwort dieses Projekts
        heisst nicht „in Ordnung".

    Reine Dateisystemauskunft, kein Schreibversuch: Eine Probedatei in einem fremden
    Ordner anzulegen ist eine Nebenwirkung, und Nebenwirkungen beim Nachsehen sind der
    Anfang von Schäden. ``os.access`` kann bei ausgefallenen Rechtemodellen (ACLs,
    Netzlaufwerke) irren — deshalb trägt die Meldung einen Handgriff und kein Urteil.
    """
    ziel = Path(pfad).expanduser()
    anker = None
    for kandidat in (ziel, *ziel.parents):
        try:
            if kandidat.is_dir():
                anker = kandidat
                break
        except OSError as fehler:
            return {"pfad": str(ziel), "anker": None, "beschreibbar": None,
                    "grund": f"Der Ort liess sich nicht befragen ({fehler})."}
    if anker is None:
        return {"pfad": str(ziel), "anker": None, "beschreibbar": None,
                "grund": "Kein vorhandener Elternordner gefunden — nicht gemessen."}
    try:
        erlaubt = os.access(anker, os.W_OK | os.X_OK)
    except OSError as fehler:
        return {"pfad": str(ziel), "anker": str(anker), "beschreibbar": None,
                "grund": f"Die Rechte liessen sich nicht lesen ({fehler})."}
    return {"pfad": str(ziel), "anker": str(anker), "beschreibbar": bool(erlaubt),
            "grund": ""}


def _wegweiser(wurzel: Path, probe: dict) -> str:
    """Der Satz, der aus einer Diagnose einen Handgriff macht.

    Ohne ihn endet die Meldung bei „gibt es nicht", und der Leser darf raten, ob er einen
    Ordner anlegen, eine Variable setzen oder den Rechner wechseln soll.
    """
    if probe["beschreibbar"] is None:
        return (f" Ob sich {str(wurzel)!r} anlegen lässt, wurde NICHT GEMESSEN "
                f"({probe['grund']}). Handgriff: einen Ordner anlegen, in dem Sie "
                f"schreiben dürfen, und {UMGEBUNG_MODELLE} darauf setzen.")
    if probe["beschreibbar"]:
        return (f" Der Ort lässt sich anlegen ({probe['anker']!r} ist beschreibbar): "
                f"Ordner {str(wurzel)!r} erzeugen und die Gewichte hineinlegen — oder "
                f"{UMGEBUNG_MODELLE} auf eine vorhandene Ablage setzen.")
    return (f" Und dort darf nichts angelegt werden: {probe['anker']!r} ist für Sie "
            f"nicht beschreibbar. Das ist kein Modellfehler und keine kaputte "
            f"Installation. Handgriff: {UMGEBUNG_MODELLE} auf einen Ordner setzen, in "
            f"dem Sie schreiben dürfen.")


def modellwurzel_lage(backbone_name: str) -> dict:
    """Liegt dort, wo die Gewichte vermutet werden, überhaupt etwas? — **und woher der Pfad kommt**.

    **Der Anlass ist ein stiller Rückfall** (HomeStation, `auf-vis-20260826-16`,
    26.08.2026): Ohne gesetztes ``AIIMAGING_MODELLE`` fällt der Lauf auf
    :data:`VORGABE_MODELLWURZEL` zurück und bricht erst viel später ab mit
    *«Gewichte für 'z-image-turbo' unvollständig»*. Die Meldung nennt das Modell und
    verschweigt, dass der Pfad, unter dem gesucht wurde, gar nicht existiert — und der
    Suchende prüft dann das Modell statt die Umgebung.

    *Ein Ersatzpfad, der nirgends existiert, ist keine Vorgabe, sondern ein Ratefehler mit
    Schrägstrich.*

    **Der zweite Anlass** (18.09.2026): Auf einem MacBook war der Ersatzpfad ``/ai`` nicht
    nur leer, sondern unanlegbar — ``/`` ist dort nicht beschreibbar. Wer der bisherigen
    Meldung folgte und den Ordner anlegte, bekam einen Rechtefehler statt einer Antwort.
    Darum steht hier jetzt auch, **ob** sich der Ort anlegen lässt.

    Returns:
        ``{wurzel, herkunft, aus_umgebung, existiert, beschreibbar, schreibanker,
        umgebung, grund}``. ``grund`` ist ``""``, wenn nichts zu sagen ist;
        ``beschreibbar`` ist ``None``, wenn die Frage nicht gemessen werden konnte, und
        ebenfalls ``None``, wenn sie sich nicht stellt (der Ordner ist da).

    Reine Pfad- und Dateisystemauskunft: Es wird nichts geladen und nichts angelegt. Damit
    bleibt die Funktion dort prüfbar, wo kein einziges Gewicht liegt — also hier.
    """
    basis, herkunft = modellwurzel()
    # Der ORDNER, nicht der Name (auf-20260930-201: Die Vorpruefung suchte
    # «z-image-turbo-union21», der Ladeweg haette die Basis unter «z-image-turbo» gefunden —
    # zwei Stellen, zwei Antworten. Beide gehen jetzt ueber das Register.)
    ordner = _gewichte_ordner(backbone_name)
    wurzel = basis / ordner
    existiert = wurzel.is_dir()

    if existiert:
        # Keine Schreibprobe: Zum Laden von Gewichten muss niemand schreiben dürfen, und
        # eine Meldung, die bei jedem gesunden Lauf mitläuft, wird nach drei Tagen
        # überlesen.
        return {"wurzel": str(wurzel), "herkunft": herkunft,
                "aus_umgebung": herkunft == HERKUNFT_UMGEBUNG, "existiert": True,
                "beschreibbar": None, "schreibanker": None,
                "umgebung": UMGEBUNG_MODELLE, "grund": ""}

    probe = schreibprobe(wurzel)
    if herkunft == HERKUNFT_UMGEBUNG:
        grund = (f"{UMGEBUNG_MODELLE} zeigt auf {str(wurzel.parent)!r}, und dort liegt "
                 f"kein Ordner {ordner!r}. Der Pfad ist gesetzt und trifft nicht.")
    elif herkunft == HERKUNFT_ABHOLER:
        grund = (f"{UMGEBUNG_MODELLE} ist NICHT gesetzt; es gilt die Ablage aus der Einheit "
                 f"des Abholers ({EINHEIT_ABHOLER}) {str(wurzel.parent)!r}, und dort liegt "
                 f"kein Ordner {ordner!r}.")
    elif herkunft == HERKUNFT_ALTWURZEL:
        grund = (f"{UMGEBUNG_MODELLE} ist NICHT gesetzt; es gilt die vorhandene Ablage "
                 f"{ALTWURZEL_HOMESTATION!r}, und dort liegt kein Ordner "
                 f"{ordner!r}. Das ist keine Aussage ueber das Modell, sondern "
                 f"ueber die Umgebung (auf-vis-20260826-16).")
    else:
        grund = (f"{UMGEBUNG_MODELLE} ist NICHT gesetzt; es gilt der Vorgabeort dieses "
                 f"Betriebssystems {str(wurzel.parent)!r}, und dort liegt kein Ordner "
                 f"{ordner!r}. Das ist keine Aussage ueber das Modell, sondern "
                 f"ueber die Umgebung — wer hier das Modell prueft, sucht am falschen "
                 f"Ort (auf-vis-20260826-16).")
    grund += _wegweiser(wurzel, probe)

    return {"wurzel": str(wurzel), "herkunft": herkunft,
            "aus_umgebung": herkunft == HERKUNFT_UMGEBUNG, "existiert": False,
            "beschreibbar": probe["beschreibbar"], "schreibanker": probe["anker"],
            "umgebung": UMGEBUNG_MODELLE, "grund": grund}


# --------------------------------------------------------------------------------------
# Prüfung — der ganze Entscheid, bevor irgendetwas Teures passiert
# --------------------------------------------------------------------------------------

#: Der Anfang des Satzes, wenn das Haus gehalten wird (``umrisshalt.SATZ_HAUS``, hier ohne Import).
SATZ_HAUS_START = "HAUS HALTEN (Messschalter haus_halten)"


@dataclass(frozen=True)
class Bildwegschalter:
    """Messschalter für «Haus streng, Umgebung frei» (A1802, O-20261224-06). **Alle aus.**

    Ein Argument von :func:`rendere` und kein Feld von :class:`RenderAuftrag`, aus demselben Grund
    wie ``tiefe_invertieren``: Dessen Felder sind die Bestellung und werden an der Naht des
    Abholers gezählt. Ins Protokoll kommen die Schalter als ``parameter["bildweg"]``.

    Args:
        linien_png: Linienbild aus dem 3D-Modell, hell auf dunkel wie das Canny-Bild der
            Modellkarte. Geht je Schritt in einem **zweiten Durchgang** durch dasselbe ControlNet;
            die Zusätze beider Durchgänge werden addiert.
        linien_staerke: Gewicht dieses Durchgangs, 0..1. Bei 0 entfällt er, das Bild ist bitgleich.
        haus_halten_png: Haltemaske aus :func:`aiimaging.umrisshalt.schreibe_haus_halten_png`.
        haus_halten: 0..1, der Anteil der Schritte **nach** dem Startpunkt des Bildeingangs, in
            denen das Haus am Grundrender bleibt (:func:`haus_gehalten_bis`).
    """

    linien_png: str | None = None
    linien_staerke: float | None = None
    haus_halten_png: str | None = None
    haus_halten: float | None = None


def haus_gehalten_bis(schritte, staerke, haus_halten) -> int:
    """Bis zu welchem Schritt das Haus am Grundrender bleibt.

    **Warum Haus und Umgebung verschieden beginnen müssen:** Die Umgebung soll frei sein, also bei
    reinem Rauschen beginnen und alle Schritte rechnen. Das Haus soll vom Grundrender kommen
    («Immer vom Render»). Ein Lauf hat aber nur eine Rauschstufe je Schritt. Gelöst wird es mit dem
    Halten: Ein Bereich, der bis Schritt ``n`` auf dem verrauschten Grundrender festgehalten wird,
    ist danach ein Bildeingang, der bei Stufe ``n`` beginnt.

    ``haus_halten`` 0 endet darum am Startpunkt des heutigen Bildeingangs und nicht bei Schritt 0;
    das Haus rechnet dann wie heute. 1 hält bis zum letzten Schritt.
    """
    rest = bildeingang_schritte(schritte, staerke)
    return int(schritte) - rest + int(float(haus_halten) * rest + 0.5)


def _pruefe_bildweg(a, bildweg, eintrag) -> list[str]:
    """Alle Mängel der Messschalter auf einmal, wie :func:`pruefe_auftrag`."""
    if not isinstance(bildweg, Bildwegschalter):
        return [f"bildweg muss ein render.Bildwegschalter sein, war {type(bildweg).__name__}."]
    maengel: list[str] = []
    for png, zahl in (("linien_png", "linien_staerke"), ("haus_halten_png", "haus_halten")):
        pfad, wert = getattr(bildweg, png), getattr(bildweg, zahl)
        if (pfad is None) != (wert is None):
            maengel.append(f"{png} und {zahl} gehen nur zusammen; es fehlt "
                           f"{png if pfad is None else zahl}.")
            continue
        if pfad is not None:
            _pruefe_datei(pfad, png, maengel)
            _pruefe_anteil(wert, zahl, maengel)
    if eintrag is not None and eintrag.controlnet_familie != "z-image":
        maengel.append(f"bildweg an {eintrag.name!r}: Gelesen und gebaut ist der Weg nur für das "
                       f"ControlNet von Z-Image.")
    if bildweg.haus_halten_png is not None:
        if a.beauty_png is None or a.bildeingang_staerke is None:
            maengel.append("haus_halten braucht beauty_png und bildeingang_staerke: Ohne sie "
                           "käme das Haus nicht vom Grundrender.")
        if a.umriss_halten_png is not None:
            maengel.append("haus_halten und umriss_halten_png zugleich: Der eine hält das Haus, "
                           "der andere alles ausser dem Haus.")
    return maengel


def _pruefe_bildeingang(a, eintrag, maengel: list[str]) -> None:
    """Der Messschalter «Cycles-Bild und Tiefe» (Entscheid 117) — nur, wenn gesetzt."""
    wert = a.bildeingang_staerke
    if isinstance(wert, bool) or not isinstance(wert, (int, float)) \
            or not math.isfinite(float(wert)) or not (0.0 < float(wert) <= 1.0):
        maengel.append(f"bildeingang_staerke {wert!r}: erwartet eine Zahl ueber 0 bis 1.")
    elif isinstance(a.schritte, int) and not isinstance(a.schritte, bool) and a.schritte >= 1 \
            and bildeingang_schritte(a.schritte, wert) >= a.schritte:
        # A0051c (b), «Immer vom Render»: rechnet der eigene Start ALLE Schritte (t_start = 0),
        # beginnt er bei σ = 1 — nichts vom Beauty-Render bleibt im Start. Fuer jeden Aufrufer
        # (Abholer, Knotenweg, Bibliothek), mit der Schrittzahl genau dieses Laufs.
        from aiimaging import kosmo_szene as _ks  # noqa: PLC0415 — oertlich, kein Ring beim Laden
        maengel.append(_ks.masstreue_satz_ohne_rest(wert, a.schritte))
    if a.beauty_png is None:
        maengel.append("bildeingang_staerke ohne beauty_png: Es gibt kein Cycles-Bild, das "
                       "ins Modell gehen koennte.")
    if eintrag is not None and not getattr(eintrag, "bildeingang_weg", None):
        maengel.append(
            f"bildeingang_staerke an {eintrag.name!r}: Fuer dieses Modell ist kein Weg "
            f"vorbereitet, auf dem das Cycles-Bild zusaetzlich zur Tiefe ankommt "
            f"(bildeingang_traegt={eintrag.bildeingang_traegt!r}).")


def _pruefe_anteil(wert, bezeichnung: str, maengel: list[str]) -> None:
    """Eine Zahl in ``[0, 1]``. ``bool`` zählt nicht als Zahl.

    ``True`` als Stärke wäre 1.0 und liefe stillschweigend durch — es ist aber immer ein
    Irrtum, und stillschweigend zurechtbiegen tut dieses Projekt nirgends.
    """
    if isinstance(wert, bool) or not isinstance(wert, (int, float)):
        maengel.append(f"{bezeichnung} ist keine Zahl: {wert!r}")
        return
    zahl = float(wert)
    if not math.isfinite(zahl):
        maengel.append(f"{bezeichnung} ist nicht endlich: {wert!r}")
    elif not (0.0 <= zahl <= 1.0):
        maengel.append(
            f"{bezeichnung} liegt mit {zahl} ausserhalb von 0..1. Ausserhalb dieses "
            f"Bereichs ist der Wert nicht definiert — er wird nicht geklemmt."
        )


def _pruefe_datei(pfad, bezeichnung: str, maengel: list[str]) -> None:
    """Ein Eingabebild muss vorliegen. Existenz, nicht Inhalt.

    Warum überhaupt: Ein fehlendes Bild fällt sonst erst auf, nachdem 20 GB Gewichte
    geladen sind. Dieselbe Überlegung wie ``backbone.vorhandene_dateien`` — die billige
    Frage zuerst stellen.
    """
    if not isinstance(pfad, str) or not pfad.strip():
        maengel.append(f"{bezeichnung} fehlt oder ist kein Pfad: {pfad!r}")
        return
    if not Path(pfad).is_file():
        maengel.append(f"{bezeichnung} liegt nicht vor: {pfad!r}")


def pruefe_auftrag(a: RenderAuftrag) -> list[str]:
    """Alle Mängel eines Auftrags auf einmal. Leere Liste heisst: in Ordnung.

    Returns:
        Liste von Sätzen für Menschen. **Alle** Mängel, nicht nur der erste — wer einen
        Auftrag von Hand baut, soll nicht fünfmal hintereinander scheitern.

    Geprüft wird, in dieser Reihenfolge:

    1. **Lizenz** (Regel 1) — ein nicht kommerziell nutzbares Modell ist ausgeschlossen,
       und zwar bevor eine einzige Datei angefasst wird.
    2. **Konditionierungsart** — bis zum 18.08.2026 wies diese Prüfung alles ab, was
       nicht ``depth_controlnet`` war, mit der Begründung, es fehle eine Adapterschicht.
       **Der erste echte Render hat das widerlegt** (`auf-20260818-09`): Der Adapter
       trägt ``integriertes_edit`` sehr wohl — er übergibt die Tiefenkarte als ``image``.
       Was er nicht kann, ist ein Regler dafür; das meldet er je Lauf als Hinweis.
       Abgewiesen wird darum nur noch eine **unbekannte** Art.
    3. Eingabedateien, dann Zahlenbereiche.

    Die Reihenfolge ist Absicht: Die bindendste und billigste Prüfung zuerst. Ein
    FLUX-dev-Auftrag soll nicht daran scheitern, dass zufällig auch der Prompt leer war —
    er soll an der Lizenz scheitern.

    Diese Funktion rührt **kein** Modell an und prüft **nicht**, ob Gewichte vorliegen.
    Das ist der Grund, warum sie hier ohne GPU vollständig geprüft werden kann; ob die
    Gewichte da sind, weiss erst :func:`lade_modell`.
    """
    if not isinstance(a, RenderAuftrag):
        return [f"Kein RenderAuftrag, sondern {type(a).__name__}."]

    maengel: list[str] = []

    # --- Backbone, Lizenz, Konditionierung ------------------------------------------
    try:
        eintrag = backbone.hole(a.backbone)
    except backbone.BackboneError as fehler:
        # Der Registry-Fehler nennt bereits die bekannten Namen — nicht umformulieren,
        # sonst geht die Liste verloren.
        maengel.append(str(fehler))
        eintrag = None

    if eintrag is not None:
        # Nicht `pruefe_lizenz` direkt: Die Forschungs-Ausnahme (Owner-Entscheid
        # 29.09.2026, `backbone.ladefreigabe`) laesst ein nicht verkaufbares Modell mit
        # gesetztem Schalter rechnen. Ohne Schalter ist die Antwort dieselbe wie bisher.
        freigabe = backbone.ladefreigabe(eintrag.name)
        if not freigabe["darf"]:
            maengel.append(
                f"Backbone {eintrag.name!r} ist unter Regel 1 ausgeschlossen: "
                f"{freigabe['begruendung']}"
            )
        if eintrag.nur_forschung and a.beauty_png is None:
            # A0062 (31.10.2026): Ein Forschungsmodell rechnet nur vom Beauty-Render derselben
            # Kamera (Masstreue «Immer vom Render»). Vor dem Laden, wie jeder andere Mangel.
            maengel.append(
                f"{SATZ_FORSCHUNG_NUR_VOM_RENDER}: {eintrag.name!r} ist ein Forschungsmodell "
                f"und rechnet nur vom Cycles-Bild derselben Kamera (beauty_png fehlt).")
        if eintrag.nur_forschung and isinstance(a.denoise, (int, float)) \
                and not isinstance(a.denoise, bool) \
                and float(a.denoise) > FORSCHUNG_DENOISE_HOECHSTENS:
            # A0062b: bei denoise 1,0 bleibt vom Beauty-Render nichts — wie Staerke 1,0 (A0051c).
            maengel.append(
                f"{SATZ_FORSCHUNG_NUR_VOM_RENDER}: {eintrag.name!r} ist ein Forschungsmodell; "
                f"denoise {a.denoise!r} liegt ueber {FORSCHUNG_DENOISE_HOECHSTENS:g} — vom "
                f"Beauty-Render bliebe im Start zu wenig (Masstreue «Immer vom Render»).")
        if eintrag.konditionierung not in KONDITIONIERUNGEN:
            maengel.append(
                f"Backbone {eintrag.name!r} nennt eine unbekannte Konditionierungsart "
                f"{eintrag.konditionierung!r}. Bekannt: {', '.join(KONDITIONIERUNGEN)}."
            )

    # --- Eingaben --------------------------------------------------------------------
    _pruefe_datei(a.depth_png, "Tiefenkarte (depth_png)", maengel)
    if a.beauty_png is not None:
        _pruefe_datei(a.beauty_png, "Ausgangsbild (beauty_png)", maengel)
    else:
        # A0065 «Immer vom Render»: ohne Beauty-Render kein Lauf, fuer jedes Modell — vor dem Laden.
        # Die Engstelle in `rendere` sagt dasselbe noch einmal am Ende; hier spart es das Laden.
        maengel.append(masstreue_satz_ohne_beauty())

    if not isinstance(a.prompt, str) or not a.prompt.strip():
        maengel.append(
            "Prompt ist leer. Die Tiefenkarte gibt die Kubatur vor, aber Material, "
            "Licht und Stimmung stehen nur im Prompt."
        )
    if not isinstance(a.negativ_prompt, str):
        maengel.append(f"negativ_prompt ist kein Text: {a.negativ_prompt!r}")

    # --- Zahlen ----------------------------------------------------------------------
    if isinstance(a.seed, bool) or not isinstance(a.seed, int):
        maengel.append(f"seed ist keine ganze Zahl: {a.seed!r}")
    elif not (0 <= a.seed <= MAX_SEED):
        maengel.append(
            f"seed {a.seed} liegt ausserhalb von 0..{MAX_SEED}. Ein Seed ausserhalb "
            f"dieses Bereichs wird von den Zufallsgeneratoren unterschiedlich gedeutet "
            f"— derselbe Auftrag ergäbe dann je nach Rechner ein anderes Bild."
        )

    if isinstance(a.schritte, bool) or not isinstance(a.schritte, int):
        maengel.append(f"schritte ist keine ganze Zahl: {a.schritte!r}")
    elif a.schritte <= 0:
        maengel.append(
            f"schritte muss positiv sein, war {a.schritte}. Null Schritte ergeben kein "
            f"Bild, sondern Rauschen — und würden trotzdem als Render protokolliert."
        )
    elif a.schritte > MAX_SCHRITTE:
        maengel.append(
            f"schritte {a.schritte} übersteigt die Grenze {MAX_SCHRITTE}. Das ist fast "
            f"immer ein Tippfehler und blockiert die einzige GPU des Projekts."
        )

    _pruefe_anteil(a.controlnet_staerke, "controlnet_staerke", maengel)
    _pruefe_anteil(a.denoise, "denoise", maengel)
    if a.bildeingang_staerke is not None:
        _pruefe_bildeingang(a, eintrag, maengel)
    if a.umriss_halten_png is not None:
        _pruefe_datei(a.umriss_halten_png, "umriss_halten_png", maengel)
        if a.beauty_png is None:
            maengel.append("umriss_halten_png ohne beauty_png: Es gibt kein Cycles-Bild, das "
                           "ausserhalb des Hauses gehalten werden koennte.")

    # --- Ausgabeort ------------------------------------------------------------------
    if a.ausgabe_png is not None:
        if not isinstance(a.ausgabe_png, str) or not a.ausgabe_png.strip():
            maengel.append(f"ausgabe_png ist kein Pfad: {a.ausgabe_png!r}")
        else:
            elternteil = Path(a.ausgabe_png).parent
            if not elternteil.is_dir():
                # Vor dem Lauf feststellbar, nach dem Lauf teuer: Ein Bild, das nach
                # zwei Minuten Rechenzeit nirgends hin geschrieben werden kann, ist ein
                # verlorener Lauf.
                maengel.append(
                    f"Ausgabeverzeichnis {str(elternteil)!r} existiert nicht — das Bild "
                    f"könnte nach dem Lauf nicht abgelegt werden."
                )

    return maengel


# --------------------------------------------------------------------------------------
# Die Naht zum Modell
# --------------------------------------------------------------------------------------

#: Was die Bildmodell-Stufe zum Rechnen importiert. :func:`umgebung_da` fragt genau diese.
RENDER_PAKETE = ("torch", "diffusers")


def umgebung_da(*, finde=None) -> dict:
    """Kann **dieser** Python die Bildmodell-Stufe rechnen? — ohne etwas zu importieren.

    Der Befund, aus dem das entstand (`auf-20260924-164`, B4): Die HomeStation startete den
    Abholer mit dem System-Python. Die Probe meldete den Auftrag «frei», und erst beim
    Rendern kam «torch/diffusers nicht verfügbar» — der Auftrag endete mit Fehler. Der
    Dienst läuft mit einer eigenen Render-Umgebung; ein Aufruf von Hand mit dem falschen
    Python fällt erst auf, wenn es zu spät ist.

    Gefragt wird mit ``importlib.util.find_spec``: Es sagt, ob ein Paket **gefunden**
    würde, ohne es zu laden. ``torch`` zu importieren kostete Sekunden und Speicher — für
    eine Probe, die nur wissen will, ob es da ist, der falsche Preis.

    Returns:
        ``{"da": bool, "fehlend": tuple[str, ...], "satz": str}``
    """
    import importlib.util

    finde = finde or importlib.util.find_spec
    fehlend = []
    for name in RENDER_PAKETE:
        try:
            gefunden = finde(name) is not None
        except (ImportError, ValueError):
            gefunden = False
        if not gefunden:
            fehlend.append(name)
    if not fehlend:
        return {"da": True, "fehlend": (), "satz": "da (" + ", ".join(RENDER_PAKETE) + ")"}
    return {"da": False, "fehlend": tuple(fehlend),
            "satz": (f"FEHLT — {', '.join(fehlend)} mit diesem Python nicht auffindbar. "
                     f"Ein Auftrag würde angenommen und scheiterte erst beim Rendern. Den "
                     f"Abholer mit der Render-Umgebung starten (der, mit der der Dienst "
                     f"läuft).")}


def _diffusers_ohne_gewichte():
    """Das ``diffusers``-Modul, wenn es da ist — sonst ``None``. Lädt kein Modell.

    Zuerst ``sys.modules`` (dort steht es, sobald einmal geladen wurde, und dort setzt eine
    Probe ihr Ersatzmodul ein), dann ``find_spec``: Ist es nicht auffindbar, wird es auch
    nicht importiert — dieselbe Zurückhaltung wie :func:`umgebung_da`. ``diffusers`` selbst
    lädt seine Pipelines erst beim Zugriff; der Import kostet keine Gewichte.
    """
    import importlib
    import importlib.util

    modul = sys.modules.get("diffusers")
    if modul is not None:
        return modul
    try:
        if importlib.util.find_spec("diffusers") is None:
            return None
        return importlib.import_module("diffusers")
    except Exception:                      # noqa: BLE001 — eine Auskunft, kein Lauf
        return None


def _pipeline_klassen(eintrag, modell_wurzel=None) -> tuple[tuple[str, ...], str]:
    """Welche ``diffusers``-Klassen das Laden dieses Eintrags braucht — und woher das kommt.

    Dieselbe Wahl wie :func:`lade_modell`: getrenntes ControlNet → die beiden Klassen
    seiner Familie; sonst die Klasse am Register-Eintrag; sonst ``_class_name`` aus der
    ``model_index.json`` der Gewichte — genau die Angabe, nach der
    ``DiffusionPipeline.from_pretrained`` sucht. Leer heisst: nicht bekannt.
    """
    if eintrag.konditionierung == KOND_DEPTH_CONTROLNET and eintrag.controlnet_id:
        klassen = CONTROLNET_KLASSEN.get(eintrag.controlnet_familie)
        return (tuple(klassen) if klassen else ()), "controlnet_familie"
    if getattr(eintrag, "pipeline_klasse", None):
        return (eintrag.pipeline_klasse,), "register"
    try:
        wurzel = (Path(modell_wurzel) if modell_wurzel is not None
                  else wurzel_fuer(eintrag.name))
        index = json.loads((wurzel / "model_index.json").read_text(encoding="utf-8"))
        name = index.get("_class_name")
    except Exception:                      # noqa: BLE001 — fehlt, unlesbar: nicht bekannt
        return (), "unbekannt"
    return ((str(name),) if isinstance(name, str) and name else ()), "model_index.json"


#: Prozessor-Klassen von ``transformers``, die immer auch einen Video-Prozessor bauen. Der verlangt
#: ``torchvision``, auch wenn nie ein Video kommt (G-A1347, M1).
PROZESSOREN_MIT_TORCHVISION = frozenset({"Qwen2VLProcessor", "Qwen2_5_VLProcessor", "Qwen3VLProcessor"})


def _paket_da(name: str) -> bool:
    """Ist das Paket mit diesem Python auffindbar? Nachgesehen, nicht importiert."""
    import importlib.util

    if sys.modules.get(name) is not None:
        return True
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def _karte_gesamt_mib() -> int | None:
    """Der ganze Speicher der ersten Grafikkarte in MiB; ``None`` heisst: keine Karte oder unbekannt."""
    import shutil
    import subprocess

    programm = shutil.which("nvidia-smi")
    if programm is None:
        return None
    try:
        lauf = subprocess.run([programm, "--query-gpu=memory.total", "--format=csv,noheader,nounits"],
                              capture_output=True, text=True, timeout=10, check=False)
        mib = int(float(lauf.stdout.splitlines()[0]))
    except (OSError, subprocess.SubprocessError, IndexError, ValueError):
        return None
    return mib if lauf.returncode == 0 and mib > 0 else None


def _braucht_torchvision(eintrag, modell_wurzel=None) -> bool:
    """Baut der Prozessor dieser Gewichte einen Video-Prozessor? Gelesen aus den Gewichten."""
    try:
        wurzel = Path(modell_wurzel) if modell_wurzel is not None else wurzel_fuer(eintrag.name)
        if (wurzel / "processor" / "video_preprocessor_config.json").is_file():
            return True
        index = json.loads((wurzel / "model_index.json").read_text(encoding="utf-8"))
        return index["processor"][1] in PROZESSOREN_MIT_TORCHVISION
    except Exception:                      # noqa: BLE001 — ohne Gewichte ist nichts bekannt
        return False


def _fehlende_pakete(eintrag, modell_wurzel=None) -> tuple[tuple[str, ...], str]:
    """Pakete, ohne die dieses Bildmodell hier nicht lädt oder nicht auf die Karte passt.

    ``accelerate`` braucht nur, wer auslagert (:func:`_lege_auf_geraet`). Verglichen wird darum mit
    dem **ganzen** Speicher der Karte: Reicht nicht einmal der, muss jeder Lauf auslagern. Was gerade
    frei ist, zählt hier nicht, denn der Abholer räumt die Karte erst später. Ohne Karte rechnet die
    CPU, das geht ohne ``accelerate``.
    """
    fehlend, saetze = [], []
    if not _paket_da("torchvision") and _braucht_torchvision(eintrag, modell_wurzel):
        fehlend.append("torchvision")
        saetze.append(f"In der Render-Umgebung fehlt torchvision, ohne dieses Paket lädt "
                      f"{eintrag.name} nicht.")
    erwartet = _erwarteter_bedarf(eintrag)
    if erwartet is not None and not _paket_da("accelerate"):
        karte = _karte_gesamt_mib()
        zuschlag = MESSUNG_ZUSCHLAG if _bedarf_ist_gemessen(eintrag) else GERAETE_ZUSCHLAG
        verlangt = erwartet[0] * zuschlag / 2**20
        if karte is not None and karte < verlangt:
            fehlend.append("accelerate")
            saetze.append(f"{eintrag.name} braucht {verlangt / 1024:.1f} GiB Grafikspeicher, die Karte hat "
                          f"{karte / 1024:.1f} GiB. Einen Teil in den Arbeitsspeicher auslagern kann die "
                          f"Visbox nur mit dem Paket accelerate, und das fehlt hier. Nächster Schritt: unter "
                          f"Linux «./install-linux.sh» aus dem entpackten Paket erneut starten.")
    return tuple(fehlend), " ".join(saetze)


def pipeline_lage(backbone_name: str, *, diffusers_modul=None, modell_wurzel=None) -> dict:
    """Kennt die installierte ``diffusers`` die Pipeline-Klasse dieses Bildmodells?

    **Der Befund (`auf-20261001-230`, Sammel-Nachprobe am echten KosmoOrbit v0.1.6):**
    qwen-image-2.1 ist bestellbar (E128), aber ``.venv-render`` führt diffusers 0.39.0,
    und die kennt ``QwenImage21Pipeline`` nicht — die Messungen 178/208 liefen in einem
    eigenen Forschungs-venv. Der Auftrag scheiterte darum erst beim Laden, nach dem
    Blender-Lauf, mit «AttributeError: module diffusers has no attribute …». Die Frage ist
    vorher zu beantworten, und zwar ohne Gewichte: ein Name in einem Modul.

    Gefragt wird zuerst mit ``dir()``: ``diffusers`` lädt seine Klassen erst beim Zugriff,
    ``hasattr`` würde eine vorhandene Pipeline samt ``torch`` laden. Nur ein Name, den
    ``dir()`` nicht nennt, wird danach mit ``hasattr`` nachgefragt — bei einer echten
    diffusers ist das genau ein fehlender, und der lädt nichts; ein Modul, das seine Namen
    erst auf Anfrage bildet, kommt so trotzdem richtig an.

    **Die Klasse allein genügt nicht (G-A1347):** Qwen-Image-2.1 galt als rechenbar und brach beim
    Laden ab, weil sein Prozessor ``torchvision`` verlangt; ausgelagert wird nur mit ``accelerate``.
    Beides fragt :func:`_fehlende_pakete`, ebenfalls ohne etwas zu laden.

    Args:
        diffusers_modul: das Modul, das gefragt wird; ``None`` heisst das installierte
            (:func:`_diffusers_ohne_gewichte`). Für Proben ein Ersatzmodul.

    Returns:
        ``{rechenbar, klassen, fehlend, fassung, quelle, satz}``. ``rechenbar`` ist
        ``None`` — NICHT GEPRUEFT, nicht «ja» —, wenn diffusers nicht auffindbar ist (das
        meldet :func:`umgebung_da`) oder keine Klasse bekannt ist. Abgewiesen wird nur
        bei ``False``.
    """
    eintrag = backbone.BACKBONES.get(backbone_name)
    if eintrag is None:
        return {"rechenbar": None, "klassen": (), "fehlend": (), "fassung": None,
                "quelle": "unbekannt",
                "satz": f"NICHT GEPRUEFT: Backbone {backbone_name!r} ist unbekannt."}
    klassen, quelle = _pipeline_klassen(eintrag, modell_wurzel)
    modul = diffusers_modul if diffusers_modul is not None else _diffusers_ohne_gewichte()
    fassung = (str(getattr(modul, "__version__", "") or "unbekannt")
               if modul is not None else None)
    if not klassen:
        return {"rechenbar": None, "klassen": (), "fehlend": (), "fassung": fassung,
                "quelle": quelle,
                "satz": (f"NICHT GEPRUEFT: Fuer {eintrag.name!r} ist keine Pipeline-Klasse "
                         f"bekannt (weder im Register noch in einer model_index.json).")}
    if modul is None:
        return {"rechenbar": None, "klassen": klassen, "fehlend": (), "fassung": None,
                "quelle": quelle,
                "satz": "NICHT GEPRUEFT: diffusers ist mit diesem Python nicht auffindbar."}
    try:
        namen = set(dir(modul))
    except Exception:                      # noqa: BLE001 — ein kaputtes Modul ist ungeprüft
        namen = None
    if namen is None:
        return {"rechenbar": None, "klassen": klassen, "fehlend": (), "fassung": fassung,
                "quelle": quelle, "satz": "NICHT GEPRUEFT: diffusers gibt keine Namen her."}
    def _hat(name: str) -> bool:
        try:
            return hasattr(modul, name)
        except Exception:                  # noqa: BLE001 — wer beim Fragen wirft, hat sie nicht
            return False

    fehlend = tuple(k for k in klassen if k not in namen and not _hat(k))
    if not fehlend:
        pakete, satz = _fehlende_pakete(eintrag, modell_wurzel)
        if pakete:
            return {"rechenbar": False, "klassen": klassen, "fehlend": pakete,
                    "fassung": fassung, "quelle": quelle,
                    "satz": f"{satz} Dieses Bildmodell ist hier nicht rechenbar."}
        return {"rechenbar": True, "klassen": klassen, "fehlend": (), "fassung": fassung,
                "quelle": quelle,
                "satz": f"da ({', '.join(klassen)}, diffusers {fassung})"}
    return {"rechenbar": False, "klassen": klassen, "fehlend": fehlend, "fassung": fassung,
            "quelle": quelle,
            "satz": (f"In der Render-Umgebung fehlt {', '.join(fehlend)} (diffusers "
                     f"{fassung}) — dieses Bildmodell ist hier nicht rechenbar.")}


def lade_modell(backbone_name: str, modell_wurzel=None, *, schrittzaehler=None,
                bildeingang: bool = False):
    """Ein Bildmodell laden — die einzige Stelle, die ``torch`` und ``diffusers`` kennt.

    Args:
        backbone_name: Name aus der Registry.
        modell_wurzel: Verzeichnis der Gewichte. ``None`` heisst
            :func:`standard_modell_wurzel`.
        bildeingang: Wird für einen Lauf mit ``bildeingang_staerke`` geladen (Messschalter
            ``vis.bildeingang``, Entscheid 117)? Dann entscheidet die **gemessene** Spitze mit
            Bildeingang (:func:`bildeingang_bedarf`, auf-20261021-298) statt ``vram_gb``, und
            zwar **vor** dem Lesen der Gewichte: Reicht der freie Speicher nicht, endet das
            Laden mit :class:`RenderError` und dem Satz — kein Auslagerungsweg, denn der ist
            mit Bildeingang ungemessen.

    Returns:
        Ein **Aufrufbares** ``modell(parameter: dict) -> str | dict``. Der Rückgabewert
        ist der Pfad des geschriebenen PNG (oder ein Wörterbuch mit ``bild_png``).

        Der Vertrag der Naht ist absichtlich so schmal: ein Wörterbuch hinein, ein Pfad
        heraus. Alles, was Tensoren, Bildobjekte oder CUDA-Geräte kennt, bleibt hinter
        dieser Funktion. Deshalb kommt :func:`rendere` ohne ``torch`` aus — und deshalb
        genügt im Test eine Funktion von drei Zeilen als Modell.

    Raises:
        RenderError: Backbone unbekannt, unter Regel 1 ausgeschlossen, falsche
            Konditionierungsart, Gewichte unvollständig, oder ``torch``/``diffusers``
            nicht vorhanden.

    Die Prüfreihenfolge ist bindend: **Lizenz zuerst.** Ein ausgeschlossenes Modell soll
    nicht daran scheitern, dass seine Gewichte fehlen — es soll an Regel 1 scheitern,
    auch dann, wenn jemand die 24 GB bereits heruntergeladen hat.

    Warum der Import hier drin steht
    --------------------------------
    ``import torch`` auf Modulebene machte ``import aiimaging.render`` auf jedem Rechner
    ohne GPU-Stack unmöglich — und damit auch die Parameterprüfung, die Backbone-Wahl
    und jeden Test darüber. Der Import gehört in die Funktion, die das Modell wirklich
    lädt. ``tests/test_render.py`` hält das fest.
    """
    eintrag = _hole_oder_wirf(backbone_name)

    freigabe = backbone.ladefreigabe(eintrag.name)
    if not freigabe["darf"]:
        raise RenderError(
            f"Backbone {eintrag.name!r} wird nicht geladen: {freigabe['begruendung']}"
        )
    if eintrag.konditionierung not in KONDITIONIERUNGEN:
        raise RenderError(
            f"Backbone {eintrag.name!r} nennt eine unbekannte Konditionierungsart "
            f"{eintrag.konditionierung!r}. Bekannt: {', '.join(KONDITIONIERUNGEN)}."
        )

    wurzel = Path(modell_wurzel) if modell_wurzel is not None else wurzel_fuer(eintrag.name)
    bestand = backbone.vorhandene_dateien(eintrag.name, wurzel)
    if not bestand["vollstaendig"]:
        raise RenderError(
            f"Gewichte für {eintrag.name!r} unvollständig unter {bestand['wurzel']!r} "
            f"(Verzeichnis existiert: {bestand['wurzel_existiert']}). Es fehlen: "
            f"{', '.join(bestand['fehlend'])}."
            + _einzeldatei_hinweis(eintrag, wurzel)
        )

    try:
        # NUR HIER. Siehe Docstring — und tests/test_render.py, das prüft, dass diese
        # beiden Namen nach 'import aiimaging.render' nicht in sys.modules liegen.
        import torch
        from diffusers import DiffusionPipeline
    except ImportError as fehler:
        raise RenderError(
            f"torch/diffusers nicht verfügbar ({fehler}). Die Bildmodell-Stufe läuft nur "
            f"dort, wo der GPU-Stack installiert ist — im Entwicklungscontainer gibt es "
            f"ihn nicht. Für Tests und Trockenläufe 'modell=' oder '_lader=' übergeben."
        ) from fehler

    # DIE KLASSE VOR DEN GEWICHTEN (auf-20261001-230): Kennt diese diffusers die Pipeline
    # nicht, gibt es den Satz jetzt — nicht als `AttributeError` aus `from_pretrained`,
    # nachdem die Gewichte schon gelesen werden.
    lage = pipeline_lage(eintrag.name, diffusers_modul=sys.modules.get("diffusers"),
                         modell_wurzel=wurzel)
    if lage["rechenbar"] is False:
        raise RenderError(lage["satz"])

    # DER BILDEINGANG ENTSCHEIDET VOR DEN GEWICHTEN (auf-20261021-298, B3): +3880 MiB
    # gegenueber dem Lauf ohne. Reicht es nicht, wird nicht geladen — ein Satz statt eines
    # Speicherfehlers mitten im Lauf.
    bildeingang_bericht = None
    if bildeingang and torch.cuda.is_available():
        frei, _gesamt = torch.cuda.mem_get_info()
        # DER EIGENE PROZESS IST NICHT FREMD (auf-20261021-300, N1): `mem_get_info` legt den
        # CUDA-Kontext dieses Prozesses an (~500 MiB) und zaehlt ihn danach als belegt. Der
        # gemessene Bedarf enthaelt ihn schon — ohne `eigen_mib` wies 0.3.13 hier jeden Lauf
        # ab (30364 < 30587), den die Vorpruefung im Abholer eben durchgelassen hatte (30868).
        # Dieselbe Rechnung wie dort: frei + was dieser Prozess selbst haelt.
        lage_bi = pruefe_bildeingang_karte(eintrag.name, frei_mib=int(frei // 2**20),
                                           eigen_mib=eigener_grafikspeicher_mib())
        if lage_bi["reicht"] is False:
            raise RenderError(lage_bi["satz"])
        bildeingang_bericht = lage_bi

    if eintrag.konditionierung == KOND_DEPTH_CONTROLNET and eintrag.controlnet_id:
        pipeline, weg = _lade_mit_controlnet(eintrag, wurzel, torch)
    else:
        pipeline = DiffusionPipeline.from_pretrained(str(wurzel), torch_dtype=torch.bfloat16,
                                                     local_files_only=True)
        weg = None

    if bildeingang_bericht is not None and bildeingang_bericht["reicht"] is True:
        # Gemessen ist der Lauf mit Bildeingang auf dem vollen Weg; dieser Weg ist es.
        pipeline.to("cuda")
        b = bildeingang_bericht["bedarf"]
        geraet, entflechtung = "cuda", None
        bedarf = _bedarfsbericht(
            quelle=QUELLE_BILDEINGANG, summe=b["verlangt_frei_mib"] * 2**20,
            groesster=None, zuschlag=1.0, frei=bildeingang_bericht["frei_mib"] * 2**20,
            grund=(f"Entschieden an {QUELLE_BILDEINGANG}: {b['lauf_mib']} MiB gemessen + "
                   f"{b['reserve_mib']} MiB Reserve = {b['verlangt_frei_mib']} MiB verlangt, "
                   f"{bildeingang_bericht['frei_mib']} MiB frei ({b['beleg']})."))
    else:
        erwartet = _erwarteter_bedarf(eintrag)
        geraet, entflechtung, bedarf = _lege_auf_geraet(
            pipeline, wurzel, torch, erwartet=erwartet,
            erwartet_gemessen=_bedarf_ist_gemessen(eintrag))

    modell = _pipeline_adapter(pipeline, eintrag, torch, schrittzaehler=schrittzaehler)
    modell.geraet = geraet
    modell.entflechtung = entflechtung
    modell.bedarf = bedarf
    # DIE ZWEITE PRUEFUNG SAGT IHRE ZAHLEN (auf-20261021-301, A2): verfuegbar, frei, eigen,
    # verlangt — `tools/abholen.py` schreibt den Satz ins Journal. `None`: ohne Bildeingang.
    modell.bildeingang_pruefung = (bildeingang_bericht or {}).get("satz") or None
    if weg:
        modell.ladeweg = weg
    return modell


#: Zahl der Steuerblöcke in der Gewichtsdatei → an welchen Schichten des Transformers sie ansetzen. Das
#: Einzige am Bauplan, was die Datei nicht selbst sagt. Quelle: ``config/z_image/z_image_control.yaml`` und
#: ``z_image_control_2.1.yaml`` im Repo VideoX-Fun der Urheber (Apache-2.0), gelesen am 22.12.2026.
Z_IMAGE_STEUERSCHICHTEN = {6: tuple(range(0, 30, 5)), 15: tuple(range(0, 30, 2))}


def _z_image_controlnet_bauplan(datei) -> dict | None:
    """Der Bauplan eines Z-Image-ControlNet, gelesen aus dem Kopf der Gewichtsdatei.

    **Der Anlass (A1371, G-A1347 B1):** Ohne Bauplan fragt ``from_single_file`` bei einer fremden Ablage
    auf Hugging Face nach einer ``config.json``, ohne feste Fassung und ohne Lizenzangabe. Ohne Netz
    scheiterte das Laden, obwohl alle Gewichte da waren. Alle Masse stehen aber in der Datei selbst.

    ``None`` heisst: kein bekannter Aufbau. Dann wird nicht geladen.
    """
    import struct

    try:
        with open(datei, "rb") as f:
            laenge = struct.unpack("<Q", f.read(8))[0]
            if laenge > 50_000_000:
                return None
            kopf = json.loads(f.read(laenge))
            form = {name: teil["shape"] for name, teil in kopf.items() if name != "__metadata__"}
            bloecke = {name.split(".")[1] for name in form if name.startswith("control_layers.")}
            verfeiner = {name.split(".")[1] for name in form if name.startswith("control_noise_refiner.")}
            schichten = Z_IMAGE_STEUERSCHICHTEN.get(len(bloecke))
            if schichten is None:
                return None
            breite, eingang = form["control_all_x_embedder.2-1.weight"]
            kopfbreite = form["control_layers.0.attention.norm_q.weight"][0]
            schluesselbreite = form["control_layers.0.attention.to_k.weight"][0]
            art = None
            if len(bloecke) == 15:
                # 2.0 und 2.1 haben denselben Aufbau. In 2.0 ist dieser Teil leer oder fehlt.
                teil = kopf.get("control_noise_refiner.0.before_proj.weight")
                art = "control_layers"
                if teil is not None:
                    von, bis = teil["data_offsets"]
                    f.seek(8 + laenge + von)
                    if any(f.read(bis - von)):
                        art = "control_noise_refiner"
    except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError, struct.error):
        return None
    return {
        "_class_name": "ZImageControlNetModel",
        "control_layers_places": list(schichten),
        "control_refiner_layers_places": [0, 1] if art else None,
        "add_control_noise_refiner": art,
        "control_in_dim": eingang // 4,
        "all_patch_size": [2], "all_f_patch_size": [1],
        "dim": breite, "n_refiner_layers": len(verfeiner) or 2,
        "n_heads": breite // kopfbreite, "n_kv_heads": schluesselbreite // kopfbreite,
        "norm_eps": 1e-05, "qk_norm": True,
    }


def _lade_controlnet_ohne_netz(klasse, eintrag, datei, torch):
    """``from_single_file`` mit eigenem Bauplan und gesperrtem Netz (A1371).

    Ohne Bauplan wird ``diffusers`` bei Z-Image nicht gerufen (G-A1371, M1): Dann holt ``huggingface_hub``
    eine Liste aus dem Netz, bevor ``local_files_only`` gilt.
    """
    import tempfile

    angaben = {"torch_dtype": torch.bfloat16, "local_files_only": True}
    if eintrag.controlnet_familie != "z-image":
        return klasse.from_single_file(str(datei), **angaben)
    bauplan = _z_image_controlnet_bauplan(datei)
    if bauplan is None:
        raise RenderError(
            f"Die Visbox kennt den Aufbau von {datei.name} nicht und lädt die Datei nicht. Im Netz fragt sie "
            f"dafür nicht nach. Nächster Schritt: die Datei aus dem Ordner {datei.parent.name} nehmen und das "
            f"ControlNet für {eintrag.name} mit dem Abruf der Visbox neu holen.")
    with tempfile.TemporaryDirectory(prefix="visbox-bauplan-") as ordner:
        (Path(ordner) / "config.json").write_text(json.dumps(bauplan), encoding="utf-8")
        return klasse.from_single_file(str(datei), config=ordner, **angaben)


def _lade_mit_controlnet(eintrag, wurzel, torch):
    """Basis **plus** ControlNet — der Ladeweg, ohne den es keine Konditionierung gibt.

    **Der Befund, aus dem das entstand (Demolauf 2, 19.08.2026):** Bis hierher rief
    :func:`lade_modell` schlicht ``DiffusionPipeline.from_pretrained`` und bekam für
    ``z-image-turbo`` eine blanke ``ZImagePipeline`` — reines Text-zu-Bild, **ohne
    Steuereingang**. Der Adapter reichte die Tiefenkarte darum als ``image`` durch, und
    auch das kennt sie nicht: ``TypeError: got an unexpected keyword argument 'image'``.

    Bitter daran ist nicht der Fehler, sondern was er über die Messungen sagt: Jede Zahl
    dieses Projekts zu ``z-image-turbo`` — `auf-13`, `auf-21`, `auf-22` — entstand über
    eine **von Hand** gebaute ``ZImageControlNetPipeline`` in einem Messskript. Der Weg,
    den die Anwendung geht, hat diese Pipeline nie bekommen. Die Messungen bleiben
    gültig; sie haben einen Pfad gemessen, den niemand ausser dem Messenden benutzt.

    **Warum ``from_single_file``:** Das ControlNet-Repo liefert **kein**
    diffusers-Verzeichnis; ``from_pretrained`` bricht dort mit *«Error no file named
    config.json»* ab (`auf-20260818-13`). Die Einzeldatei ist nicht der bequemere, sondern
    der einzige Weg.
    """
    # Die Prüfungen stehen VOR dem Import: Ein fehlender Ordner ist kein Grund,
    # erst 20 GB Bibliothekscode zu laden — und so bleiben sie ohne GPU-Stack prüfbar,
    # dieselbe Trennung wie in `lade_modell` selbst.
    #
    # Zuerst die Familie (Befund 22.09.2026, `auf-20260922-138`): Bis dahin standen hier
    # die Z-Image-Klassen fest, für jeden Eintrag. Jetzt folgen sie aus
    # `eintrag.controlnet_familie`, und eine Familie ohne bekannte Klassen wird
    # abgewiesen — eine fremde Klasse zu nehmen, hiesse ein Modell mit dem Bauplan eines
    # anderen zu laden, und der Fehler käme erst nach dem Herunterladen der Gewichte.
    klassen = CONTROLNET_KLASSEN.get(eintrag.controlnet_familie)
    if klassen is None:
        raise RenderError(
            f"Backbone {eintrag.name!r} nennt ein ControlNet ({eintrag.controlnet_id!r}), "
            f"aber für seine Familie {eintrag.controlnet_familie!r} ist keine "
            f"Pipeline-Klasse bekannt. Bekannt: {', '.join(sorted(CONTROLNET_KLASSEN))}. "
            f"Mit der Klasse einer anderen Familie wird nicht geladen — das Modell hätte "
            f"den falschen Bauplan."
        )
    modell_klasse, pipeline_klasse = klassen

    if not eintrag.controlnet_ordner:
        raise RenderError(
            f"Backbone {eintrag.name!r} nennt ein ControlNet ({eintrag.controlnet_id!r}), "
            f"aber keinen Ordner, in dem seine Gewichte liegen. Ohne 'controlnet_ordner' "
            f"lässt sich der Ort nicht erraten — die Repo-Kennung ist kein Pfad."
        )
    ordner = Path(wurzel).parent / eintrag.controlnet_ordner
    dateien = sorted(ordner.glob("*.safetensors")) if ordner.is_dir() else []
    if not dateien:
        raise RenderError(
            f"ControlNet-Gewichte für {eintrag.name!r} nicht gefunden: {str(ordner)!r} "
            f"(Verzeichnis existiert: {ordner.is_dir()}). Erwartet wird dort eine "
            f"'.safetensors'-Datei. Ohne sie gibt es keine Konditionierung, und ein Lauf "
            f"ohne sie wäre genau die erfundene Kubatur, gegen die dieses Projekt antritt."
        )

    import diffusers

    fehlend = [k for k in (modell_klasse, pipeline_klasse) if not hasattr(diffusers, k)]
    if fehlend:
        raise RenderError(
            f"Die installierte diffusers-Fassung kennt {', '.join(fehlend)} nicht — für "
            f"{eintrag.name!r} (Familie {eintrag.controlnet_familie!r}) gibt es damit "
            f"keinen ControlNet-Ladeweg."
        )
    ControlNetModell = getattr(diffusers, modell_klasse)
    ControlNetPipeline = getattr(diffusers, pipeline_klasse)

    controlnet = _lade_controlnet_ohne_netz(ControlNetModell, eintrag, dateien[0], torch)
    pipeline = ControlNetPipeline.from_pretrained(str(wurzel), controlnet=controlnet,
                                                  torch_dtype=torch.bfloat16,
                                                  local_files_only=True)
    return pipeline, f"{pipeline_klasse} + from_single_file({dateien[0].name})"


#: Familie -> (ControlNet-Modellklasse, Pipeline-Klasse) in ``diffusers``. Der Schlüssel
#: ist ``Backbone.controlnet_familie``. Namen statt Klassen, weil ``diffusers`` erst im
#: Ladeweg importiert wird — siehe :func:`lade_modell`.
#:
#: **Stand der Belege, 22.09.2026:**
#:
#: * ``"z-image"`` — AM GERÄT GEMESSEN: Diese beiden Klassen sind der Weg, über den
#:   alle Z-Image-Messungen liefen (`auf-20260818-13`, `auf-20260909-92`).
#: * ``"qwen-image"`` — **AM GERÄT UNBESTÄTIGT.** Die Namen sind die Qwen-Image-
#:   ControlNet-Klassen von ``diffusers``, wie sie hier ohne installierte Bibliothek
#:   angenommen werden. Nicht geprüft ist, (a) ob die Fassung auf der HomeStation sie
#:   führt, (b) ob ``from_single_file`` für diese Modellklasse geht und (c) ob das
#:   ControlNet ``alibaba-pai/Qwen-Image-2512-Fun-Controlnet-Union`` überhaupt in diese
#:   Klasse passt. Belegt ist allein, dass es nicht mehr die Z-Image-Klasse ist.
CONTROLNET_KLASSEN: dict[str, tuple[str, str]] = {
    "z-image": ("ZImageControlNetModel", "ZImageControlNetPipeline"),
    "qwen-image": ("QwenImageControlNetModel", "QwenImageControlNetPipeline"),
}


#: Vielfaches der **Plattengrösse**, das frei sein muss, damit das ganze Modell auf der
#: Karte bleiben darf. Gemessen auf der HomeStation (`auf-20260818-09`):
#: Qwen-Image-Edit-2511 in bfloat16 belegt 29,57 GiB auf einer Karte mit 31,36 GiB
#: nutzbar — voll geladen, und dann scheitert die Bilderzeugung an einer Anforderung von
#: **18 MiB**. Die Gewichte passen also, die Aktivierungen nicht mehr. Der Zuschlag deckt
#: genau diese Differenz ab: von den Gewichten zum Laufzeitbedarf.
GERAETE_ZUSCHLAG = 1.25

#: Vielfaches einer **gemessenen Spitze**, das frei sein muss. Deutlich kleiner, und das
#: ist der ganze Punkt.
#:
#: **Anlass, und er ist gemessen** (`auf-20260919-123`, HomeStation, 21.09.2026): Der
#: Vorgabe-Backbone lief auf der Werkstattmaschine **überhaupt nicht mehr**. Frei waren
#: 30 717 MiB, gemessen gebraucht hatte derselbe Lauf 25 671 MiB — er passte mit über
#: 5 GiB Luft. Verlangt wurden trotzdem 32 128 MiB, also wurde ausgelagert, und der
#: Auslagerungsweg starb an einem Gerätekonflikt.
#:
#: **Der Fehler war nicht die Zahl, sondern der Zuschlag darauf.** ``GERAETE_ZUSCHLAG``
#: führt von der *Gewichtsgrösse* zum *Laufzeitbedarf* — er bezahlt die Aktivierungen.
#: ``vram_gb`` aus der Registry ist aber bereits eine **Spitze im Betrieb**, Aktivierungen
#: eingeschlossen. Beides zu multiplizieren zählt dieselbe Sache zweimal.
#:
#: **Warum trotzdem nicht 1,0:** Dieselbe Spitze schwankt mit den Bedingungen. Für
#: ``z-image-turbo`` liegen drei Messungen vor — 22,89 / 23,4 / 25,1 GiB —, das sind
#: **9,7 %** zwischen der kleinsten und der grössten. Die Registry trägt bereits die
#: grösste; dieser Zuschlag deckt eine weitere Bedingungsänderung derselben Grösse ab.
#:
#: **Was er NICHT abdeckt, und das steht hier, damit es niemand für abgedeckt hält:**
#: Alle drei Messungen sind bei 512 x 512 entstanden. Ein deutlich grösseres Bild
#: braucht mehr Aktivierungen, und um wie viel mehr, ist nicht gemessen. Der Spielraum
#: einer Entscheidung steht darum in jedem Ergebnis (`geraeteweg.bedarf`).
#:
#: **Und er gilt NUR für eine gemessene Zahl** (berichtigt am 21.09.2026, wenige Stunden
#: nach dem Einbau). Der erste Wurf hat ihn auf jedes ``vram_gb`` der Registry angewandt —
#: dort stehen aber **fünf von sieben** Einträgen als *Schätzung* aus der Parameterzahl.
#: Eine Schätzung ist keine Spitze, und die ganze Begründung dieses Zuschlags
#: («Aktivierungen sind schon drin») trägt für sie nicht.
#:
#: *Ein Zuschlag, der mit einer Messung begründet ist, darf nicht auf eine Schätzung
#: angewandt werden — sonst ist die Begründung eine Erzählung über die eigenen Daten.*
#:
#: Wo ``vram_gemessen`` nicht ``True`` ist, gilt darum weiter ``GERAETE_ZUSCHLAG``. Das ist
#: der Zustand von vor dem 21.09.2026, und die sichere Richtung: Eine unbelegte Zahl
#: bekommt mehr Luft, nicht weniger.
MESSUNG_ZUSCHLAG = 1.10

#: Was mit dem Bildeingang **über** dem gemessenen Bedarf frei bleiben muss (MiB) — ein fester
#: Betrag statt eines Vielfachen, und **gesetzt, nicht gemessen**.
#:
#: **Warum kein Vielfaches** (auf-20261021-298): Der Lauf mit Bildeingang braucht gemessen
#: 30 075 MiB auf einer Karte mit 31 366 MiB frei. ``MESSUNG_ZUSCHLAG`` (1,1) verlangte
#: 33 083 MiB — mehr, als die Karte hat; jeder Lauf würde abgewiesen. Die Spitze war in allen
#: zehn Läufen dieselbe (31 314–31 316 MiB), die Begründung des Vielfachen (9,7 % Streuung
#: zwischen Bedingungen) trägt hier nicht. 512 MiB decken eine zweite Browserseite und das
#: Runden der Messung; ein grösseres KI-Bild als 1024 x 640 deckt diese Zahl **nicht**.
BILDEINGANG_RESERVE_MIB = 512

#: Die Quelle der Ladeentscheidung mit Bildeingang — siehe :func:`bildeingang_bedarf`.
QUELLE_BILDEINGANG = "gemessene Spitze mit Bildeingang (Registry)"


def bildeingang_bedarf(backbone_name) -> dict | None:
    """Wie viel Grafikspeicher ein Lauf **mit Bildeingang** auf diesem Modell frei braucht.

    ``{spitze_mib, grundlast_mib, lauf_mib, reserve_mib, verlangt_frei_mib, beleg}`` —
    ``lauf_mib`` ist die gemessene Spitze der Karte abzüglich ihrer Grundlast vor dem Lauf,
    also das, was der Lauf selbst belegt; ``verlangt_frei_mib`` dazu
    :data:`BILDEINGANG_RESERVE_MIB`. ``None``, wenn das Register keine Messung trägt.

    **Der Anlass** (auf-20261021-298, B3): +3880 MiB gegenüber dem Lauf ohne Bildeingang. Die
    Ladeentscheidung rechnete mit ``vram_gb`` (28 273 MiB verlangt) und hätte neben einem
    fremden Modell geladen und erst im Lauf am Speicher geendet.
    """
    try:
        eintrag = backbone.hole(str(backbone_name))
    except backbone.BackboneError:
        return None
    spitze = getattr(eintrag, "vram_bildeingang_spitze_mib", None)
    grundlast = getattr(eintrag, "vram_bildeingang_grundlast_mib", None)
    if spitze is None or grundlast is None:
        return None
    lauf = int(spitze) - int(grundlast)
    return {"spitze_mib": int(spitze), "grundlast_mib": int(grundlast), "lauf_mib": lauf,
            "reserve_mib": BILDEINGANG_RESERVE_MIB,
            "verlangt_frei_mib": lauf + BILDEINGANG_RESERVE_MIB,
            "beleg": eintrag.vram_bildeingang_beleg}


#: Was der CUDA-Kontext **eines** Prozesses auf der Karte hält, ohne in
#: ``torch.cuda.memory_reserved`` zu stehen (MiB). **Gemessen** am Heim-PC (auf-20261021-300,
#: 3a): vor dem Lauf 30 868 MiB frei laut ``nvidia-smi``, im Abholer-Prozess danach 30 364 laut
#: ``torch.cuda.mem_get_info()`` — 504 MiB, die torch selbst nicht als belegt meldet. Nur der
#: Rückfall, wenn ``nvidia-smi`` den eigenen Prozess nicht nennt (siehe
#: :func:`eigener_grafikspeicher_mib`); eine andere Karte, ein anderer Treiber hält anders viel.
CUDA_KONTEXT_MIB = 504


def _prozesse_auf_der_karte() -> dict | None:
    """``{pid: belegt_mib}`` laut ``nvidia-smi --query-compute-apps`` — ``None``, wenn unbekannt."""
    import shutil  # noqa: PLC0415
    import subprocess  # noqa: PLC0415
    werkzeug = shutil.which("nvidia-smi")
    if not werkzeug:
        return None
    try:
        roh = subprocess.run(
            [werkzeug, "--query-compute-apps=pid,used_memory", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=15, check=True).stdout
    except (subprocess.SubprocessError, OSError):
        return None
    aus = {}
    for zeile in roh.splitlines():
        teile = [t.strip() for t in zeile.split(",")]
        if len(teile) >= 2 and teile[0].isdigit() and teile[1].isdigit():
            aus[int(teile[0])] = aus.get(int(teile[0]), 0) + int(teile[1])
    return aus


def eigener_grafikspeicher_mib(*, _prozesse=None, _pid=None) -> int:
    """Was **dieser Prozess** auf der Karte hält, **mit** seinem CUDA-Kontext (MiB) — liest nur.

    Die eine Stelle für die Frage «was davon ist unser?» vor einem Lauf mit Bildeingang — die
    Vorprüfung im Abholer (``tools/abholen.bildeingang_karte``) und :func:`lade_modell` im
    Prozess fragen beide hier, und :func:`pruefe_bildeingang_karte` rechnet ``frei + eigen``.

    **Der Anlass** (auf-20261021-300, N1): Vor dem Lauf hält der Prozess nichts (30 868 frei,
    0 eigen); in :func:`lade_modell` hat ``mem_get_info`` den Kontext schon angelegt (30 364 frei)
    und :func:`grafikspeicher_des_prozesses` sieht ihn nicht (``memory_reserved`` 0). So wurde
    derselbe Lauf zweimal verschieden gerechnet und im Prozess abgewiesen.

    In dieser Reihenfolge:

    1. torch nicht geladen oder CUDA noch nicht angelegt → ``0`` (kein Kontext, nichts belegt;
       torch wird dafür **nicht** geladen).
    2. ``nvidia-smi`` nennt diesen Prozess → dessen Zahl (Kontext und Gewichte zusammen).
    3. sonst ``torch.cuda.memory_reserved`` + :data:`CUDA_KONTEXT_MIB` (gemessen, Rückfall).
    """
    torch = sys.modules.get("torch")
    if torch is None:
        return 0
    try:
        cuda = torch.cuda
        angelegt = getattr(cuda, "is_initialized", None)
        if not (angelegt() if callable(angelegt) else cuda.is_available()):
            return 0
    except Exception:                                   # noqa: BLE001 — Auskunft, kein Urteil
        return 0
    prozesse = _prozesse_auf_der_karte() if _prozesse is None else _prozesse
    pid = os.getpid() if _pid is None else _pid
    if isinstance(prozesse, dict) and isinstance(prozesse.get(pid), int):
        return int(prozesse[pid])
    try:
        reserviert = int(round(cuda.memory_reserved() / (1024 * 1024)))
    except Exception:                                   # noqa: BLE001 — Auskunft, kein Urteil
        reserviert = 0
    return reserviert + CUDA_KONTEXT_MIB


#: Der Anfang jedes Abweis-Satzes zum Bildeingang — der Abholer erkennt daran eine Abweisung
#: im Prozess und legt sie als Ergebnis ab (auf-20261021-300, N2).
ABWEIS_BILDEINGANG = "ABGEWIESEN: Bildeingang"


def bildeingang_abweisung_in(text) -> str | None:
    """Der Abweis-Satz zum Bildeingang aus einer Fehlermeldung — ab seinem Anfang, sonst ``None``."""
    text = str(text or "")
    stelle = text.find(ABWEIS_BILDEINGANG)
    return text[stelle:].strip() if stelle >= 0 else None


def _modellname(modell) -> str:
    """``qwen3:14b:latest`` → ``qwen3:14b`` — dieselbe Grundform wie :func:`assistent.geschuetzt`."""
    name = str(modell or "").strip().lower()
    return name[:-len(":latest")] if name.endswith(":latest") else name


def pruefe_bildeingang_karte(backbone_name, *, frei_mib=None, eigen_mib=0,
                             fremde_modelle=None) -> dict:
    """Darf ein Lauf **mit Bildeingang** jetzt starten? — ``{reicht, satz, ...}``.

    Zwei Bedingungen, in dieser Reihenfolge:

    1. **Kein fremdes Modell auf der Karte** (``fremde_modelle``: was Ollama laut ``/api/ps``
       hält). In der Nacht von auf-20261021-298 lag dort ein 17-GB-Modell. Seit Entscheid 127
       (22.10.2026) gibt der Abholer vor jedem Auftrag **alle** Modelle frei
       (:func:`aiimaging.assistent.gib_karte_frei`); liegt hier trotzdem eines, blieb es oder
       kam es gleich wieder — der Satz sagt das.
    2. **Genug frei für den gemessenen Bedarf** (:func:`bildeingang_bedarf`):
       ``frei_mib + eigen_mib`` — was frei ist, und was dieser Prozess schon selbst hält (ein
       geladenes Bildmodell ist unser Speicher, kein fremder) — mindestens
       ``verlangt_frei_mib``.

    ``reicht`` ist ``True``, ``False`` oder ``None``. ``None`` heisst **nicht geprüft** (keine
    Messung im Register, oder keine Auskunft über den Speicher) — dann wird gerechnet wie bis
    zum 21.10.2026, und der Satz sagt es. ``fremde_modelle=None`` heisst: Ollama gab keine
    Auskunft; dann entscheidet der Speicher allein.

    Reine Funktion: keine Karte, kein Netz. Die Auskünfte reicht der Aufrufer herein
    (``tools/abholen.py``: ``nvidia-smi``, :func:`grafikspeicher_des_prozesses`, Ollama).
    """
    bedarf = bildeingang_bedarf(backbone_name)
    aus = {"reicht": None, "satz": "", "bedarf": bedarf, "frei_mib": frei_mib,
           "eigen_mib": eigen_mib, "fremde_modelle": (list(fremde_modelle)
                                                      if fremde_modelle is not None else None)}
    # JEDES MODELL EINMAL (auf-20261021-300, N3): Ollama nennt je Modell `name` und `model`,
    # der Satz sagte darum «qwen3:14b, qwen3:14b» und jeden Grund doppelt.
    fremde = []
    for m in fremde_modelle or ():
        if _modellname(m) and _modellname(m) not in fremde:
            fremde.append(_modellname(m))
    if fremde:
        from . import assistent as _assistent  # noqa: PLC0415 — nur fuer den Satz
        # DAS EIGENE ASSISTENZMODELL IST KEIN FREMDES (N3). Es blockiert den Lauf trotzdem;
        # entladen wird es nur auf dem Weg des Abholers (`karte_oder_eigenes_entladen`).
        genannt, gruende = [], []
        for m in fremde:
            grund = _assistent.geschuetzt(m)
            if grund:
                # ENTSCHEID 127 (22.10.2026): Vor dem Auftrag wurde freigegeben — auch fremde
                # Modelle. Liegt eines noch da, liess es sich nicht freigeben oder ein anderes
                # Programm hat es gleich wieder geladen.
                grund = (f"{m} gehört einem anderen Programm; der Abholer gab vor dem Auftrag "
                         f"alle Modelle frei (Entscheid 127) — dieses blieb oder kam gleich wieder.")
            genannt.append(f"{m} ({'fremdes Modell' if grund else 'eigenes Assistenzmodell'})")
            gruende.append(grund or (
                f"{m} ist das eigene Assistenzmodell der Visbox; der Abholer entlaedt es nur "
                f"vor einem Auftrag mit «nur bei freier Karte» (idle_window_only) und ohne "
                f"laufende Frage — hier nicht."))
        aus.update(reicht=False, satz=(
            f"{ABWEIS_BILDEINGANG} (Messschalter vis.bildeingang) rechnet nur, wenn kein "
            f"anderes Modell auf der Grafikkarte liegt — dort liegt {', '.join(genannt)}. "
            f"{' '.join(gruende)} Der Lauf mit Bildeingang braucht "
            + (f"{bedarf['lauf_mib']} MiB (gemessen, {bedarf['beleg']})"
               if bedarf else "mehr Speicher als ohne")
            + ". Nicht geladen, nichts gerechnet; neu bestellen, wenn die Karte frei ist."))
        return aus
    if bedarf is None:
        aus["satz"] = (f"Bildeingang an {backbone_name}: kein gemessener Speicherbedarf im "
                       f"Register — nicht geprueft, gerechnet wird.")
        return aus
    if frei_mib is None or isinstance(frei_mib, bool) or not isinstance(frei_mib, (int, float)):
        aus["satz"] = ("Bildeingang: freier Grafikspeicher unbekannt (keine Auskunft) — nicht "
                       "geprueft, gerechnet wird.")
        return aus
    eigen = int(eigen_mib or 0) if isinstance(eigen_mib, (int, float)) else 0
    verfuegbar = int(frei_mib) + eigen
    aus["verfuegbar_mib"] = verfuegbar
    if verfuegbar >= bedarf["verlangt_frei_mib"]:
        aus.update(reicht=True, satz=(
            f"Bildeingang: {verfuegbar} MiB verfuegbar ({int(frei_mib)} frei"
            + (f" + {eigen} eigene" if eigen else "")
            + f"), verlangt {bedarf['verlangt_frei_mib']} MiB ({bedarf['lauf_mib']} gemessen "
              f"+ {bedarf['reserve_mib']} Reserve)."))
        return aus
    aus.update(reicht=False, satz=(
        f"{ABWEIS_BILDEINGANG} (Messschalter vis.bildeingang) braucht "
        f"{bedarf['verlangt_frei_mib']} MiB frei ({bedarf['lauf_mib']} MiB gemessen, "
        f"{bedarf['beleg']}, + {bedarf['reserve_mib']} Reserve); verfuegbar sind "
        f"{verfuegbar} MiB ({int(frei_mib)} frei"
        + (f" + {eigen} eigene" if eigen else "")
        + "). Auf die Auslagerung wird mit Bildeingang NICHT ausgewichen — sie ist dafuer "
          "ungemessen. Nicht geladen, nichts gerechnet; meist haelt ein anderes Programm "
          "Speicher auf der Karte."))
    return aus


def _gewichte_byte(wurzel) -> tuple[int, int]:
    """Wie gross die Gewichte auf der Platte sind — insgesamt und als grösster Einzelteil.

    Der zweite Wert ist der entscheidende: Komponentenweises Auslagern hilft nur, solange
    die **grösste einzelne** Komponente noch auf die Karte passt. Bei
    ``Qwen-Image-Edit-2511`` ist der Transformer allein 38 GiB — mehr als eine
    32-GiB-Karte hat. Die Summe hätte das nicht verraten.

    Returns:
        ``(summe, groesster_teil)`` in Byte; ``(0, 0)``, wenn sich nichts lesen lässt.
    """
    try:
        wurzel = Path(wurzel)
        summe = 0
        groesster = 0
        for teil in wurzel.iterdir():
            if teil.name.startswith("."):
                continue
            gross = (sum(p.stat().st_size for p in teil.rglob("*") if p.is_file())
                     if teil.is_dir() else teil.stat().st_size)
            summe += gross
            groesster = max(groesster, gross)
        return summe, groesster
    except OSError:
        return 0, 0


def _geteilte_parameter(a, b) -> set:
    """Parameterobjekte, die **beiden** Modulen gehören — erkannt an ihrer Identität.

    Nicht am Wert und nicht am Namen: Zwei Module können denselben Tensor tragen, ohne
    dass die Namen es verraten, und zwei gleich aussehende Tensoren sind noch keine
    geteilten. ``id()`` beantwortet genau die gestellte Frage.
    """
    ids_b = {id(t) for t in b.parameters()}
    return {id(t) for t in a.parameters()} & ids_b


def _entflechte_controlnet(pipeline) -> dict:
    """Dem ControlNet **eigene** Kopien der Untermodule geben, die es mit dem Transformer teilt.

    **Der Befund ist gemessen** (HomeStation, `auf-vis-20260825-14`, 25.08.2026):
    ``ZImageControlNetPipeline`` teilt **67 Parameter** zwischen ControlNet und
    Transformer — darunter den **ersten**. ``accelerate`` prüft beim Auslagern nur, wo der
    erste Parameter eines Moduls liegt; sobald das ControlNet umgezogen ist, gilt der
    Transformer damit als erledigt, und **454 von 521** seiner Parameter bleiben auf der
    CPU. Der erste Diffusionsschritt stirbt dann an
    ``Expected all tensors to be on the same device``.

    **Es ist kein Rückfall im Code.** Beide Fassungen sind seit dem 18.08.2026
    unberührt; ausgelöst hat es der **freie** Kartenspeicher. Voll auf der Karte läuft
    derselbe Auftrag in 26 Sekunden durch.

    .. important::
       **Nur vor dem Auslagern rufen, nie auf dem vollen Weg.** Die Kopien kosten rund
       1,35 GiB. Auf einer Karte, auf der 29,25 GiB verlangt und 28,89 frei waren, wäre
       das genau die Sorte Zuschlag, die einen gesunden Lauf erst in den Auslagerungsweg
       drängt — die Reparatur würde den Schaden anrichten, gegen den sie gebaut ist.

    Kopiert werden die **direkten Kinder** des ControlNets, die geteilte Parameter
    führen. Nicht das ganze ControlNet: Das wäre dieselbe Wirkung zum vielfachen Preis.

    Returns:
        ``{noetig, kopiert, vorher, nachher, grund}``. ``nachher > 0`` heisst, dass die
        Entflechtung **nicht** durchgriff — dann steht es da, statt dass ein Lauf später
        an einer Stelle stirbt, an der niemand mehr nach der Ursache sucht.
    """
    import copy

    controlnet = getattr(pipeline, "controlnet", None)
    transformer = getattr(pipeline, "transformer", None)
    if controlnet is None or transformer is None:
        return {"noetig": False, "kopiert": (), "vorher": None, "nachher": None,
                "grund": ("Diese Pipeline führt kein ControlNet neben einem Transformer "
                          "— die Verflechtung kann hier nicht auftreten.")}

    try:
        vorher = len(_geteilte_parameter(controlnet, transformer))
    except Exception as fehler:                    # noqa: BLE001 — siehe unten
        return {"noetig": None, "kopiert": (), "vorher": None, "nachher": None,
                "grund": (f"Die geteilten Parameter liessen sich nicht zaehlen "
                          f"({type(fehler).__name__}: {fehler}). UNBEKANNT — nicht "
                          f"'keine'.")}

    if not vorher:
        return {"noetig": False, "kopiert": (), "vorher": 0, "nachher": 0,
                "grund": "ControlNet und Transformer teilen keinen Parameter."}

    kopiert = []
    try:
        for name, kind in list(controlnet.named_children()):
            if _geteilte_parameter(kind, transformer):
                setattr(controlnet, name, copy.deepcopy(kind))
                kopiert.append(name)
        nachher = len(_geteilte_parameter(controlnet, transformer))
    except Exception as fehler:                    # noqa: BLE001
        # Bewusst breit und bewusst ohne Abbruch: Ohne diese Reparatur stirbt der Lauf
        # auf dem Auslagerungsweg ohnehin. Ein Fehlschlag HIER darf ihn nicht zusaetzlich
        # um die Meldung bringen, an der die Ursache erkennbar ist.
        return {"noetig": True, "kopiert": tuple(kopiert), "vorher": vorher,
                "nachher": None,
                "grund": (f"Die Entflechtung ist gescheitert ({type(fehler).__name__}: "
                          f"{fehler}). Der Lauf geht weiter und wird auf dem "
                          f"Auslagerungsweg voraussichtlich an einem Geraetekonflikt "
                          f"sterben — die Ursache steht damit wenigstens hier.")}

    if nachher:
        grund = (f"NICHT DURCHGEGRIFFEN: {nachher} von {vorher} Parametern sind weiter "
                 f"geteilt, obwohl {len(kopiert)} Untermodule kopiert wurden. Das "
                 f"Auslagern wird voraussichtlich scheitern.")
    else:
        grund = (f"{vorher} geteilte Parameter aufgeloest, indem {len(kopiert)} "
                 f"Untermodule kopiert wurden ({', '.join(kopiert)}). Kosten rund "
                 f"1,35 GiB (gemessen, auf-vis-20260825-14).")
    return {"noetig": True, "kopiert": tuple(kopiert), "vorher": vorher,
            "nachher": nachher, "grund": grund}


def _bedarf_ist_gemessen(eintrag) -> bool:
    """Steht in ``vram_gb`` dieses Eintrags eine **Messung** oder eine Schätzung?

    Alles, was nicht ausdrücklich ``True`` sagt, gilt als Schätzung — auch ein fehlendes
    Feld und auch ein fremdes Objekt ohne dieses Feld. *Die sichere Richtung: Eine Zahl,
    von der niemand weiss, woher sie kommt, ist keine Messung.*
    """
    return getattr(eintrag, "vram_gemessen", False) is True


def _erwarteter_bedarf(eintrag) -> tuple[int, int] | None:
    """Der Bedarf aus der **Registry**, oder ``None``, wenn dort keine Messung steht.

    Die Registry trägt für manche Backbones eine GEMESSENE Spitze; die Platte trägt eine
    irreführende Zahl (s. :func:`_lege_auf_geraet`). Die grösste Einzelkomponente wird als
    Hälfte der Summe angesetzt — grob, aber auf der sicheren Seite: sie ist nie grösser,
    und ein zu grosser Wert wählt höchstens den langsameren Weg.

    **Eigene Funktion seit dem 21.09.2026**, und zwar damit eine Probe sie rufen kann.
    Solange die Rechnung mitten in :func:`lade_modell` stand, liess sich die eine Frage,
    an der `auf-20260919-123` hing — *wählt der Vorgabe-Backbone auf dieser Karte den
    vollen Weg?* — nur beantworten, indem man sie in der Probe nachbaute. *Eine Probe, die
    die geprüfte Rechnung nachbaut, prüft ihre eigene Kopie.*
    """
    if not getattr(eintrag, "vram_gb", None):
        return None
    summe = int(eintrag.vram_gb * 2**30)
    return summe, summe // 2


#: Woher die Zahl stammt, mit der über den Ladeweg entschieden wurde. Vier Werte, weil es
#: vier Lagen gibt — und die letzte ist nicht «null», sondern **unbekannt**.
#:
#: Die Registry liefert **zwei** davon: eine Messung am Gerät oder eine Schätzung aus der
#: Parameterzahl. Sie stehen im selben Feld und sind nicht dasselbe; welches von beidem,
#: sagt ``Backbone.vram_gemessen``.
QUELLE_MESSUNG = "gemessene Spitze (Registry)"
QUELLE_SCHAETZUNG = "Schaetzung aus der Parameterzahl (Registry)"
QUELLE_PLATTE = "Groesse der Gewichtsdateien auf der Platte"
QUELLE_KEINE = "nicht bestimmbar"


def _bedarfsbericht(*, quelle, summe, groesster, zuschlag, frei, grund="") -> dict:
    """Mit welcher Zahl und mit wie viel Spielraum der Ladeweg entschieden wurde.

    **Der Anlass ist ein Lauf, der drei Wochen lang falsch entschied, ohne es zu sagen**
    (`auf-20260919-123`): Frei 30 717 MiB, wirklich gebraucht 25 671 MiB, verlangt
    32 128 MiB. Aus dem Ergebnis war keine dieser drei Zahlen zu lesen — nur der gewählte
    Weg, und der sah aus wie eine Eigenschaft der Maschine statt wie eine Rechnung.

    *Eine Entscheidung, deren Eingangszahlen nirgends stehen, ist von aussen nicht von
    einer Eigenschaft der Maschine zu unterscheiden.*

    ``spielraum_byte`` ist ``frei - verlangt``. **Negativ heisst ausgelagert**, und je
    näher an null, desto knapper war es — genau die Zahl, an der sich später ablesen
    lässt, ob ein Zuschlag getroffen hat oder bloss Glück hatte.

    Returns:
        ``{quelle, summe_byte, groesster_byte, zuschlag, verlangt_byte, frei_byte,
        spielraum_byte, grund}``. Jedes Feld darf ``None`` sein und heisst dann
        **unbekannt** — nie null.
    """
    verlangt = int(summe * zuschlag) if (summe and zuschlag) else None
    spielraum = (frei - verlangt) if (verlangt is not None and frei is not None) else None
    if not grund:
        grund = (f"Entschieden an {quelle}: {summe / 2**20:.0f} MiB x {zuschlag} = "
                 f"{verlangt / 2**20:.0f} MiB verlangt, {frei / 2**20:.0f} MiB frei."
                 if verlangt is not None and frei is not None else "")
    return {"quelle": quelle, "summe_byte": summe, "groesster_byte": groesster,
            "zuschlag": zuschlag, "verlangt_byte": verlangt, "frei_byte": frei,
            "spielraum_byte": spielraum, "grund": grund}


def _lege_auf_geraet(pipeline, wurzel, torch, *, erwartet=None,
                     erwartet_gemessen=None) -> tuple[str, dict | None, dict]:
    """Modell auf die Karte legen — ganz, komponentenweise, schichtweise, oder gar nicht.

    ``erwartet`` ist ``(summe_byte, groesster_byte)`` und **schlägt die Plattengrösse**.

    **Warum es das gibt (Demolauf 2, 19.08.2026):** Die Plattengrösse ist keine
    Speichergrösse. ``z-image-turbo`` liegt mit einem **fp32**-Transformer auf der Platte —
    23 GB — und wiegt in bfloat16 11,46 GiB. Wer die Datei misst, kommt auf 38,6 GiB,
    entscheidet sich gegen die Karte und lagert aus, obwohl 23,4 GiB bequem hineinpassen.
    Genau das ist passiert, und die Auslagerung scheiterte danach an einem Geräte-
    konflikt. Eine gemessene Zahl aus der Registry ist hier richtiger als jede Datei.

    Entschieden wird an dem, was die Karte **jetzt** frei hat, nicht an ihrem Namen und
    nicht an einer Fassungsnummer: ``torch.cuda.mem_get_info`` fragt den Treiber. Dieselbe
    Karte kann je nach dem, was sonst darauf liegt (ein Sprachmodell etwa), verschiedene
    Antworten verdienen. Ein Schwellenwert nach Kartenmodell wäre schon falsch, sobald
    jemand daneben ein zweites Modell lädt.

    Die drei Stufen kosten aufsteigend Zeit und retten aufsteigend mehr:

    ============================  =====================================================
    ``cuda``                      alles resident — schnellster Weg
    ``cuda+auslagerung``          je eine Komponente resident (``model_cpu_offload``)
    ``cuda+schichtauslagerung``   je ein Untermodul resident (``sequential_cpu_offload``)
    ============================  =====================================================

    Belegt auf der HomeStation (`auf-20260818-09`): Auf der RTX 5090 (31,4 GiB nutzbar)
    scheitert Stufe 1 an einer Anforderung von 18 MiB bei 29,57 GiB belegt, und Stufe 2
    scheitert ebenfalls — weil der Transformer mit 38 GiB grösser ist als die Karte.
    Erst Stufe 3 trägt. Wer nur die Summe prüft, wählt Stufe 2 und scheitert erneut.

    **Der Zuschlag hängt daran, WOHER die Zahl kommt** (Befund `auf-20260919-123`): Eine
    Plattengrösse ist noch kein Laufzeitbedarf und bekommt ``GERAETE_ZUSCHLAG``; eine
    gemessene Spitze *ist* der Laufzeitbedarf und bekommt nur ``MESSUNG_ZUSCHLAG``. Wer
    beide gleich behandelt, zählt die Aktivierungen zweimal — und schickt einen Lauf, der
    mit 5 GiB Luft auf die Karte passt, auf den Auslagerungsweg.

    ``erwartet_gemessen`` sagt, ob ``erwartet`` aus einer Messung stammt. **Nur ``True``
    bekommt den kleinen Zuschlag**; ``False`` und ``None`` (unbekannt) bekommen den
    grossen. Eine Registry-Zahl kann auch eine Schätzung aus der Parameterzahl sein, und
    auf die trifft die Begründung des kleinen Zuschlags nicht zu.

    Returns:
        **Drei** Werte, nicht zwei — die Annotation behauptete bis zum 21.09.2026 zwei.
        Gemeldet von der HomeStation (`auf-20260921-131`), die diese Naht fuer eine Probe
        ersetzt hat und an ``ValueError: too many values to unpack (expected 2, got 3)``
        scheiterte. *Wer eine Naht fuer eine Probe ersetzt — und genau dafuer ist sie
        gebaut —, liest die Annotation und baut danach.* Ausgerechnet der dritte Wert ist
        der interessanteste: Er traegt Quelle, Zuschlag und Spielraum.

        ``(weg, entflechtung, bedarf)``. ``entflechtung`` ist ``None`` auf den beiden
        Wegen, die **nicht** auslagern — dort wird :func:`_entflechte_controlnet` bewusst
        nicht gerufen, weil seine 1,35 GiB einen gesunden Lauf erst in die Auslagerung
        drängen könnten. ``None`` heisst hier also *nicht nötig gewesen*, und der Grund
        steht in dieser Zeile. ``bedarf`` sagt, mit welcher Zahl und mit wie viel
        Spielraum entschieden wurde — siehe :func:`_bedarfsbericht`.
    """
    if not torch.cuda.is_available():
        pipeline.to("cpu")
        return "cpu", None, _bedarfsbericht(
            quelle=QUELLE_KEINE, summe=None, groesster=None, zuschlag=None, frei=None,
            grund="Keine CUDA-Karte sichtbar — es gab nichts zu entscheiden.")

    frei, _gesamt = torch.cuda.mem_get_info()
    if erwartet is None:
        summe, groesster = _gewichte_byte(wurzel)
        quelle, zuschlag = QUELLE_PLATTE, GERAETE_ZUSCHLAG
    elif erwartet_gemessen is True:
        summe, groesster = erwartet
        quelle, zuschlag = QUELLE_MESSUNG, MESSUNG_ZUSCHLAG
    else:
        summe, groesster = erwartet
        quelle, zuschlag = QUELLE_SCHAETZUNG, GERAETE_ZUSCHLAG
    platte_groesster = None
    if erwartet is not None and erwartet_gemessen is not True:
        # DER GROESSTE BROCKEN NIE KLEINER ALS AUF DER PLATTE (Befund `auf-20260923-160`
        # C3, HomeStation, 24.09.2026). Die Schaetzung setzt ihn als Haelfte der Summe an
        # — bei `qwen-image-edit-2511` 24 GiB, auf der Platte ist der Transformer aber
        # 40,9 GB. Mit 30,6 GiB frei waehlte das Stufe 2, die den ganzen Transformer auf
        # die Karte legen muss: CUDA out of memory, auf dem Abholer-Weg bei JEDER
        # KosmoOrbit-Bestellung ohne Modellangabe. Lief nur, wenn zufaellig ein
        # Sprachmodell daneben lag und Stufe 3 erzwang. Eine Plattengroesse kann zu gross
        # sein (fp32 auf der Platte), nie zu klein — und ein zu grosser Wert waehlt
        # hoechstens den langsameren Weg. Eine GEMESSENE Spitze bleibt davon unberuehrt.
        _summe_platte, platte_groesster = _gewichte_byte(wurzel)
        groesster = max(groesster or 0, platte_groesster) or groesster

    if not summe:                                  # nichts messbar: wie bisher verfahren
        pipeline.to("cuda")
        return "cuda", None, _bedarfsbericht(
            quelle=QUELLE_KEINE, summe=None, groesster=None, zuschlag=None, frei=frei,
            grund=("Der Bedarf liess sich nicht bestimmen. Dann wird der volle Weg "
                   "gewaehlt — UNBEKANNT ist kein Grund zum Auslagern, und der volle Weg "
                   "meldet sein Scheitern wenigstens sofort."))

    bericht = _bedarfsbericht(quelle=quelle, summe=summe, groesster=groesster,
                              zuschlag=zuschlag, frei=frei)
    if platte_groesster and platte_groesster >= groesster and erwartet is not None \
            and platte_groesster > erwartet[1]:
        bericht["grund"] += (f" Groesster Einzelteil nach der Platte: "
                             f"{platte_groesster / 2**20:.0f} MiB (die Schaetzung sagte "
                             f"{erwartet[1] / 2**20:.0f} MiB).")

    if frei >= summe * zuschlag:
        pipeline.to("cuda")
        return "cuda", None, bericht

    # Ab hier wird ausgelagert — und erst ab hier ist die Verflechtung toedlich. Siehe
    # `_entflechte_controlnet`: Sie kostet Speicher, und Speicher ist genau das, woran
    # dieser Weg schon haengt.
    entflechtung = _entflechte_controlnet(pipeline)

    # STUFE 2 NICHT MIT CONTROLNET (24.09.2026, auf-20260924-170 B2). Mit ControlNet endet
    # sie gemessen im Gerätekonflikt — «Expected all tensors to be on the same device …
    # mat1 is on cuda:0, different from other tensors on cpu», nach 23 s, z-image-turbo
    # bei 20 280 MiB frei; derselbe Fehler seit auf-123, trotz Entflechtung. Stufe 3 läuft
    # dagegen am selben Modell nachweislich durch (448 s bei 8 GiB, 480 s bei 4 GiB frei).
    # Ein langsamer Lauf, der ankommt, schlägt einen schnellen, der abbricht.
    mit_controlnet = getattr(pipeline, "controlnet", None) is not None
    if frei >= groesster * zuschlag and mit_controlnet:
        bericht["grund"] += (" Stufe 2 (Auslagerung je Komponente) übersprungen: Mit "
                             "ControlNet endet sie im Gerätekonflikt (gemessen auf-123, "
                             "auf-20260924-170 B2); Stufe 3 läuft durch.")
    elif frei >= groesster * zuschlag:
        # diffusers holt jede Komponente einzeln auf die Karte und legt sie danach zurück.
        pipeline.enable_model_cpu_offload()
        return "cuda+auslagerung", entflechtung, bericht

    # Selbst die grösste Komponente passt nicht am Stück. Dann wandern die Untermodule
    # einzeln — deutlich langsamer, aber der Lauf kommt durch. Ein Abbruch kostet ihn ganz.
    pipeline.enable_sequential_cpu_offload()
    return "cuda+schichtauslagerung", entflechtung, bericht


#: Orte, an denen eine Einzeldatei-Ablage vermutet wird, wenn das diffusers-Verzeichnis
#: fehlt. Die ComfyUI-Pfade stehen hier, weil ComfyUI im Ökosystem die verbreitetste
#: Ablage ist — nicht, weil dieses Projekt es benutzt (es ist GPL, siehe Lagebeurteilung).
EINZELDATEI_SUCHORTE = (
    "/ai", "/mnt/data/ComfyUI/models/diffusion_models",
    "/mnt/data/ComfyUI/models/checkpoints", "/mnt/data/ComfyUI/models/unet",
)

#: Endungen, die eine Einzeldatei-Ablage von Gewichten tragen kann.
EINZELDATEI_ENDUNGEN = (".safetensors", ".ckpt", ".gguf", ".sft")


def finde_einzeldatei_gewichte(eintrag, wurzel, *, suchorte=None) -> list[str]:
    """Liegen die Gewichte vielleicht als **Einzeldatei** statt als diffusers-Verzeichnis?

    Der Befund, aus dem das entstand (HomeStation, `auf-20260818-07`): Die Gewichte für
    Qwen-Image-Edit **waren** auf der Maschine — als
    `qwen_image_edit_2511_fp8mixed.safetensors`, eine ComfyUI-Einzeldatei. Der Adapter
    meldete „Gewichte unvollständig … es fehlen model_index.json, transformer, vae,
    text_encoder, tokenizer" und liess damit den Eindruck entstehen, es sei nichts da.

    Das ist derselbe Unterschied wie bei :func:`aiimaging.herkunft.pruefe_einheit_gegen_masse`:
    Ein **Verdacht** („da fehlt etwas") kostet jedes Mal einen Menschen, der nachsieht;
    eine **Diagnose** („es ist da, aber im falschen Format, und zwar hier") sagt ihm, wo.

    Gesucht wird nach Namensbestandteilen des Backbones. Die Suche ist bewusst flach und
    auf wenige Orte begrenzt: Sie soll einen Hinweis geben, nicht die Platte durchkämmen.

    Args:
        suchorte: Naht für Tests. ``None`` nimmt :data:`EINZELDATEI_SUCHORTE`.

    Returns:
        Gefundene Pfade als Text, höchstens fünf. Leer heisst: nichts gefunden — was
        **nicht** heisst, dass nichts da ist.
    """
    teile = [t for t in re.split(r"[-_]", eintrag.name.lower()) if len(t) > 2]
    orte = [Path(o) for o in (suchorte if suchorte is not None else EINZELDATEI_SUCHORTE)]
    orte.append(Path(wurzel).parent)

    treffer: list[str] = []
    gesehen: set[str] = set()
    for ort in orte:
        try:
            if not ort.is_dir():
                continue
            for datei in sorted(ort.iterdir()):
                if not datei.is_file() or datei.suffix.lower() not in EINZELDATEI_ENDUNGEN:
                    continue
                klein = datei.name.lower()
                # Alle Namensteile müssen vorkommen — sonst meldete "qwen" auch jedes
                # andere Qwen-Modell, und ein falscher Hinweis ist schlechter als keiner.
                if all(t in klein for t in teile) and str(datei) not in gesehen:
                    gesehen.add(str(datei))
                    treffer.append(str(datei))
                    if len(treffer) >= 5:
                        return treffer
        except OSError:
            continue                                   # unlesbarer Ort ist kein Fehler
    return treffer


def _einzeldatei_hinweis(eintrag, wurzel) -> str:
    """Der Satz, der aus „fehlt" ein „liegt hier, aber falsch" macht. Leer, wenn nichts da."""
    treffer = finde_einzeldatei_gewichte(eintrag, wurzel)
    if not treffer:
        return ""
    return (
        "\n\nABER: Es liegen Gewichte mit passendem Namen als EINZELDATEI vor:\n  "
        + "\n  ".join(treffer)
        + "\n\nDas ist kein Pfadproblem, sondern ein FORMATPROBLEM. Diese Naht ruft "
          "`DiffusionPipeline.from_pretrained` und braucht das diffusers-Verzeichnis "
          "(model_index.json plus je einen Unterordner für transformer, vae, "
          "text_encoder, tokenizer). Eine ComfyUI-Einzeldatei bringt dieselben Gewichte "
          "mit, aber ohne die Konfigurationsdateien, aus denen diffusers die Pipeline "
          "zusammensetzt. `modell_wurzel` umzustellen hilft darum nicht.\n"
          "Wege: das diffusers-Repo des Modells laden, oder die Einzeldatei umwandeln — "
          "beides ist ein Owner-Entscheid und passiert nicht stillschweigend hier."
    )


def _hole_oder_wirf(backbone_name: str):
    """Registry-Eintrag holen; ``BackboneError`` wird zu ``RenderError``.

    Warum die Umwandlung: Wer ``render`` benutzt, soll ``RenderError`` fangen müssen und
    nicht zusätzlich die Ausnahmeklasse eines Nachbarmoduls kennen. Die ursprüngliche
    Meldung (mit der Liste der bekannten Namen) bleibt vollständig erhalten.
    """
    try:
        return backbone.hole(backbone_name)
    except backbone.BackboneError as fehler:
        raise RenderError(str(fehler)) from fehler


def _generator_geraet(pipeline, torch) -> str:
    """Auf welchem Gerät der Zufallsgenerator sitzt.

    Nicht ``pipeline.device``: Bei schichtweiser Auslagerung liegt kein Modulteil mehr
    fest auf der Karte, und diffusers meldet dann ``meta`` — ein Platzhalter ohne
    Speicher. ``torch.Generator(device="meta")`` bricht mit *„META device type not an
    accelerator"* ab, und zwar erst beim Aufruf, nicht beim Laden (belegt auf der
    HomeStation, `auf-20260818-09`).

    Der Seed muss aber genau dann tragen, wenn ausgelagert wird — sonst ist die
    Wiederholvorschrift ausgerechnet auf der kleinen Karte keine mehr. Darum wird ein
    **echtes** Gerät gewählt, und ``cpu`` ist dabei der verlässliche Boden: Ein
    CPU-Generator funktioniert in jeder Auslagerungsstufe und liefert überall dieselbe
    Folge.
    """
    geraet = getattr(pipeline, "device", None)
    art = getattr(geraet, "type", None)
    if art in (None, "meta"):
        return "cuda" if torch.cuda.is_available() else "cpu"
    return str(geraet)


def _als_diffusers_rueckruf(schrittzaehler):
    """Unseren einfachen Zähler in die Gestalt bringen, die ``diffusers`` erwartet.

    Deren ``callback_on_step_end`` wird als ``(pipe, schritt, zeit, wörterbuch)`` gerufen
    und **muss** ein Wörterbuch zurückgeben — gibt es ``None`` zurück, bricht der Lauf
    mitten im Sampling ab. Unser Zähler soll davon nichts wissen müssen; er bekommt nur
    die Schrittnummer.

    Der Zähler wird **abgeschirmt**: Wirft er, wird das geschluckt. Ein Fortschrittszähler,
    der einen laufenden Render abbricht, kostet mehr, als er je einbringt — und der
    Abbruch käme dazu als Fehler des Renderers daher, nicht als seiner.
    """
    def rueckruf(pipe, schritt, zeit, kwargs):
        try:
            schrittzaehler(int(schritt) + 1)
        except Exception:      # noqa: BLE001 — siehe Docstring
            pass
        return kwargs

    return rueckruf


class _UnbelegteSignatur(list):
    """Eine leere Verworfen-Liste, die sagt: **nicht gelesen**, nicht «nichts verworfen».

    A0062d (Gegenlese A0062c, Mangel 1): Bei ``**kwargs`` oder unlesbarer Signatur reicht
    :func:`_vertraegliche_argumente` alles durch — und ``[]`` sah dann aus wie «alles genommen».
    ``ModularPipeline.__call__(state, output, **kwargs)`` (diffusers 0.42.1) nimmt aber jedes
    Argument entgegen und verwirft unbekannte nur mit einer Warnung. Als Liste verhält sich diese
    Marke wie ``[]`` (jeder bisherige Leser bleibt unverändert); wer fragen will, ob die
    Signatur gelesen wurde, prüft ``isinstance(verworfen, _UnbelegteSignatur)``.
    """

    __slots__ = ()


def _vertraegliche_argumente(pipeline, argumente: dict) -> tuple[dict, list[str]]:
    """Nur übergeben, was die Pipeline auch entgegennimmt.

    Gelesen wird die Signatur von ``pipeline.__call__`` — also das, was die geladene
    Pipeline **kann**, nicht das, was ihr Name vermuten lässt. Nimmt sie ``**kwargs``
    entgegen, lässt sich nichts ausschliessen, und es geht alles durch.

    Warum überhaupt filtern statt einfach zu übergeben: Ein ``TypeError`` mitten im Lauf
    kostet den ganzen Auftrag, und die Meldung nennt immer nur das **erste** unbekannte
    Argument. Wer drei falsche Argumente hat, erfährt das in drei Läufen.

    Returns:
        ``(genommen, verworfen)`` — die übergebbaren Argumente und die Namen der
        weggelassenen, sortiert.
    """
    import inspect

    try:
        parameter = inspect.signature(pipeline.__call__).parameters
    except (TypeError, ValueError):
        # Eine Pipeline ohne lesbare Signatur ist kein Grund, den Lauf abzubrechen —
        # dann gilt wieder „alles durchreichen", wie vor dieser Weiche. A0062d: UNBELEGT markiert.
        return dict(argumente), _UnbelegteSignatur()

    if any(p.kind is inspect.Parameter.VAR_KEYWORD for p in parameter.values()):
        return dict(argumente), _UnbelegteSignatur()

    genommen = {k: v for k, v in argumente.items() if k in parameter}
    return genommen, sorted(set(argumente) - set(genommen))


def ist_controlnet_naht(pipeline, genommene_argumente) -> bool:
    """Trägt diese Pipeline ein ControlNet — auch wenn sie kein ``control_image`` kennt?

    Warum diese Frage nicht am Namen entschieden wird
    -------------------------------------------------
    Die ControlNet-Familien nennen ihren Steuereingang verschieden.
    ``QwenImageControlNetPipeline``, ``StableDiffusion3ControlNetPipeline`` und
    ``ZImageControlNetPipeline`` nehmen ``control_image``;
    **``StableDiffusionXLControlNetPipeline`` nennt ihn schlicht ``image``** und kennt
    ``control_image`` überhaupt nicht (dort heisst so das Ausgangsbild der
    Img2Img-Variante — dieselbe Zeichenkette, die andere Bedeutung).

    Ohne diese Unterscheidung meldete der Adapter für SDXL, die Konditionierung sei
    „Bildbearbeitung, nicht ControlNet". Das ist der **spiegelbildliche Fehler** zu
    `auf-20260818-09`: dort wurde eine fehlende Naht für vorhanden gehalten, hier würde
    eine tragende für kaputt erklärt. Beide kosten dasselbe — einen Menschen, der
    nachsieht, und beim zweiten Mal sieht er nicht mehr nach.

    Entschieden wird an zwei ablesbaren Merkmalen, keinem geratenen: Wer
    ``controlnet_conditioning_scale`` annimmt, hat eine ControlNet-Stärke zu regeln; wer
    ein ``controlnet``-Attribut trägt, hat ein ControlNet geladen. Der Modellname und
    die Fassungsnummer bleiben aussen vor — beide haben sich in diesem Projekt schon
    einmal als unzuverlässig erwiesen.

    Args:
        pipeline: Die ``diffusers``-Pipeline.
        genommene_argumente: Die Argumente, die sie tatsächlich annimmt
            (aus :func:`_vertraegliche_argumente`).
    """
    if "controlnet_conditioning_scale" in genommene_argumente:
        return True
    return getattr(pipeline, "controlnet", None) is not None


def fuehrung_angewandt(eintrag, parameter: dict, genommen: dict) -> bool | None:
    """Lief in diesem Aufruf klassifikatorfreie Führung — ``True``, ``False`` oder ``None``.

    **Der Anlass (C35, Sammel-Nachprobe ``auf-20261001-230``):** ``guidance_applied`` fehlte
    in jedem Ergebnis. Es stand nur, wenn ``fuehrung_regler_angekommen`` ein Wahrheitswert
    war — und das ist es nur bei einem Eintrag mit eigenem Regler, also nie bei der
    Vorgabe ``z-image-turbo``. Ihr Vertrag will einen Wahrheitswert und nie ``null``;
    ``None`` heisst hier darum: **nicht belegt**, und dann fehlt das Feld weiter.

    Belegt ist es an zwei Stellen, und nur dort wird geantwortet:

    * **Eigener Regler** (``fuehrung_regler``, heute ``true_cfg_scale`` bei
      ``qwen-image-edit-2511``): Die Pipeline führt genau dann, wenn der Regler über
      :data:`FUEHRUNG_MINDESTENS` liegt UND ein Negativprompt da ist, der nicht ``None``
      ist (``pipeline_qwenimage_edit_plus.py`` Z.708/719, gelesen in auf-20260923-157).
      Nahm die Pipeline den Regler nicht, ist es unbekannt — nicht «nein».
    * **``guidance_scale`` genommen, mit einem Wert bis** :data:`FUEHRUNG_MINDESTENS`:
      ``False``. Ohne zweiten, ungeführten Durchlauf gibt es keine klassifikatorfreie
      Führung — die Bauart des Verfahrens, nicht eine Setzung. So läuft ``z-image-turbo``
      (``fuehrung=0.0``, «auf 8 Schritte OHNE klassifikatorfreie Führung trainiert»).

    Nicht beantwortet wird: ``guidance_scale`` über 1.0 (ob daraus echte Führung wird oder
    ein eingebetteter Wert, hängt an der Pipeline — destillierte Modelle lesen ihn als
    Eingabe), ein ``None`` (dann gilt die Vorgabe der Pipeline, die wir nicht kennen), und
    ein Eintrag, dessen ``guidance_scale`` belegt wirkungslos ist.
    """
    regler = parameter.get("fuehrung_regler")
    regler_wert = parameter.get("fuehrung_regler_wert")
    if regler is not None and regler_wert is not None:
        if regler not in genommen:
            return None
        return (float(genommen[regler]) > FUEHRUNG_MINDESTENS
                and genommen.get("negative_prompt") is not None)
    if getattr(eintrag, "guidance_scale_wirkungslos", None) is True:
        return None
    wert = genommen.get("guidance_scale")
    if isinstance(wert, bool) or not isinstance(wert, (int, float)):
        return None
    if float(wert) <= FUEHRUNG_MINDESTENS:
        return False
    return None


def _tiefe_als_rgb(bild):
    """Tiefenkarte nach RGB — **skaliert, nicht geklippt**.

    **DER FEHLER, DEN DAS BEHEBT (20.08.2026), und er erklärt ein halbes Dutzend
    Messungen rückwirkend.** Unser Multipass schreibt ``tiefe_norm.png`` als 16-Bit-PNG
    (PIL-Modus ``I;16``). Bis hierher stand an dieser Stelle schlicht
    ``Image.open(pfad).convert("RGB")`` — und PIL **klippt** dabei bei 255, statt den
    Wertebereich zu skalieren. Am Gerät gemessen, an unserer eigenen Karte::

        roh (I;16)              235 verschiedene Werte, sauberer Tiefenverlauf
        nach convert("RGB")       2 verschiedene Werte — 40 % schwarz, 60 % weiss

    **Das ControlNet hat nie eine Tiefenkarte gesehen. Es hat eine Schwarzweiss-Schablone
    gesehen.** Damit ist erklärt, was `auf-20260820-22` gemessen und nicht verstanden hat:
    *«die Naht transportiert die Silhouette und nicht die Tiefenordnung»* — eine Silhouette
    war buchstäblich alles, was ankam. Und warum |ρ| dort über **alle** Varianten flach
    bei 0.45–0.49 lag, auch mit abgeschalteter Konditionierung: Eine Schablone trägt keine
    Ordnung, die sich übertragen liesse.

    **Der Beleg, dass es die Ursache war** (gleiche Szene, gleicher Prompt, n = 3 Seeds,
    ρ über der Bauwerksmaske — je negativer, desto besser)::

        16 Bit, geklippt      Mittel -0.1393   stdabw 0.1004
        8 Bit, skaliert       Mittel -0.7445   stdabw 0.1635
        perfektes Blenderbild        -0.9874
        weisses Rauschen             -0.5207

    Der Unterschied ist das 3,7-Fache der grösseren Streuung, und **jeder** skalierte Lauf
    schlägt **jeden** geklippten. Der beste erreicht −0.9059 und liegt damit nahe am
    perfekten Bild.

    *Warum es so lange unentdeckt blieb:* Die Schablone trägt die **Silhouette** exakt —
    und ``geom_iou`` misst genau die. Die eine Zahl, die wir hatten, war blind für den
    Verlust; sie lag bei 0.95, während die Tiefe verschwunden war.
    """
    from PIL import Image                     # Pillow (MIT-CMU) — nur hier
    # `getattr` statt `bild.mode`: Die Tests dieses Moduls reichen eine Bild-Attrappe
    # herein, die nur `convert` kann. Sie soll den Weg unten nehmen, nicht hier abstuerzen
    # — die Naht ist fuer Attrappen gebaut, und das gilt auch fuer diese Abzweigung.
    if getattr(bild, "mode", "") in ("I;16", "I;16B", "I;16L", "I", "I;32"):
        # NumPy — verzögert und nur für diesen Fall. **Die Lizenzangabe „BSD-3"
        # stand hier bis zum 26.08.2026 allein, und das ist genau der Fehler, den
        # die eigene Binärprüfung dieses Projekts benannt hat:** Das numpy-Wheel
        # liefert `libquadmath` (LGPL-2.1-or-later) statisch mit, ohne es in seiner
        # Kurzangabe zu nennen (`docs/LIZENZPRUEFUNG_BINAER_2026-08-18.md`).
        # Dies ist die **einzige** Stelle, an der numpy den Produktprozess erreicht
        # — und damit die einzige, an der eine LGPL-Komponente diesseits der
        # Prozessgrenze landet. Der Zustand ist im `NOTICE` benannt und liegt als
        # Frage beim Owner; hier wird er nicht stillschweigend geändert.
        import numpy as np
        werte = np.asarray(bild, dtype=np.float64)
        spanne = float(werte.max())
        # Skaliert wird auf den TATSÄCHLICHEN Höchstwert, nicht auf 65535: Die Karte ist
        # bereits je Bild normiert, und eine zweite Normierung auf die formale Obergrenze
        # verschenkte Kontrast, sobald der Höchstwert darunter liegt.
        acht = (werte / spanne * 255.0).round().clip(0, 255).astype(np.uint8) if spanne \
            else np.zeros_like(werte, dtype=np.uint8)
        return Image.fromarray(acht, mode="L").convert("RGB")
    return bild.convert("RGB")


def bildeingang_schritte(schritte, staerke) -> int:
    """Wie viele Schritte der eigene Start bei dieser Stärke rechnet — ohne torch.

    Dieselbe Rechnung wie ``get_timesteps`` der Img2img-Pipelines:
    ``t_start = int(schritte - min(schritte * staerke, schritte))``, gerechnet wird der Rest.
    Gemessen in auf-20261021-298 bei 20 Schritten: 0,4 → 8, 0,55 → 11, 0,7 → 14.
    """
    schritte = int(schritte)
    t_start = int(max(schritte - min(schritte * float(staerke), schritte), 0))
    return schritte - t_start


def schrittsatz(gerechnet: int, parameter: dict) -> str:
    """Der Satz, wenn weniger Schritte gerechnet wurden als bestellt — mit der richtigen Rechnung.

    **Befund auf-20261021-298 (B2):** Der Satz rechnete auch beim Bildeingang mit ``denoise``
    («20 x 0.6 = 12»), gerechnet wurde aber mit der Stärke des Bildeingangs (0,55 → 11). Im
    Modus ``bild_und_tiefe`` gilt darum :func:`bildeingang_schritte`, sonst wie bisher
    ``schritte x denoise``.
    """
    bestellt = parameter["schritte"]
    if parameter.get("modus") == MODUS_BILD_UND_TIEFE and \
            parameter.get("bildeingang_staerke") is not None:
        staerke = float(parameter["bildeingang_staerke"])
        rechnung = (f"Mit dem Bildeingang (eigener Start) laufen nur die Schritte ab der Stufe "
                    f"der Staerke (hier {bestellt} Schritte, Staerke {staerke:g} → "
                    f"{bildeingang_schritte(bestellt, staerke)})")
    else:
        rechnung = (f"Im Bildbearbeitungsmodus laufen nur 'schritte x denoise' Schritte "
                    f"(hier {bestellt} x {parameter['denoise']} = "
                    f"{int(bestellt * parameter['denoise'])})")
    return (f"Gerechnet wurden {gerechnet} Diffusionsschritte, bestellt waren {bestellt}. Das "
            f"ist kein Fehler, sondern die Rechnung mancher Pipelines: {rechnung}. **Der "
            f"Parametersatz nennt die bestellte Zahl** — wer zwei Läufe über die Schrittzahl "
            f"vergleicht, vergleicht in Wahrheit diese hier.")


def _eigener_start(pipeline, torch, bild, *, breite: int, hoehe: int, schritte: int,
                   staerke: float, generator) -> tuple[dict, str]:
    """Cycles-Bild als Startpunkt auf der ControlNet-Pipeline von Z-Image (Entscheid 117).

    **Ungeprüft, wie der ganze Adapter** — hier gibt es weder torch noch Gewichte; gemessen
    wird in auf-20261021-298 (Marke ins Cycles-Bild, sha256 mit und ohne). Nachgebaut ist,
    was ``ZImageImg2ImgPipeline`` in diffusers 0.39.0 tut (gelesen 21.10.2026):

    1. Fahrplan wie die Pipeline: ``get_default_z_image_sigmas(schritte)``; davon bleibt der
       Rest ab ``t_start = int(schritte - min(schritte * staerke, schritte))`` — dieselbe
       Rechnung wie ``get_timesteps``.
    2. Die Verschiebung ``mu`` aus der Bildgrösse (``calculate_shift`` mit den Werten des
       Schedulers); der Scheduler wird einmal mit dem Rest gestellt, um die erste
       **verschobene** Rauschstufe zu lesen — die Pipeline stellt ihn danach gleich.
    3. Das Cycles-Bild durch den VAE der Pipeline (``argmax`` wie beim Steuerbild), skaliert
       wie dort, und verrauscht wie ``scale_noise``: ``σ·Rauschen + (1−σ)·Bild``.

    Returns:
        ``({"latents": …, "sigmas": …}, Satz für die Hinweise)``.
    """
    from diffusers.pipelines.z_image import pipeline_z_image_controlnet as zmod  # noqa: PLC0415
    from diffusers.utils.torch_utils import randn_tensor                           # noqa: PLC0415

    voll = zmod.get_default_z_image_sigmas(int(schritte))
    t_start = int(schritte) - bildeingang_schritte(schritte, staerke)
    rest = voll[t_start:]
    if not rest:
        raise RenderError(f"bildeingang_staerke {staerke}: bei {schritte} Schritten bleibt "
                          f"kein Schritt zu rechnen.")
    faktor = pipeline.vae_scale_factor * 2
    lat_h, lat_w = 2 * (int(hoehe) // faktor), 2 * (int(breite) // faktor)
    konf = pipeline.scheduler.config
    mu = zmod.calculate_shift((lat_h // 2) * (lat_w // 2),
                              konf.get("base_image_seq_len", 256),
                              konf.get("max_image_seq_len", 4096),
                              konf.get("base_shift", 0.5), konf.get("max_shift", 1.15))
    geraet = pipeline._execution_device
    pipeline.scheduler.set_timesteps(sigmas=rest, device=geraet, mu=mu)
    sigma0 = float(pipeline.scheduler.sigmas[0])
    vae = pipeline.vae
    # UNTER `no_grad` (auf-20261021-303, Nebenbefund): Ausserhalb von `pipeline.__call__` gilt
    # dessen Abschaltung der Gradienten nicht, und ein Graph am Ergebnis hielte die
    # Aktivierungen des VAE bis zum Ende fest. «Umriss halten im Lauf» kodiert dasselbe Bild
    # unter `no_grad` und brauchte 320 MiB WENIGER als ohne Schalter; der Bildeingang ohne
    # `no_grad` 3880 MiB MEHR. Die Zahlen des Bilds aendert das nicht — nur den Speicher.
    with torch.no_grad():
        eingang = pipeline.image_processor.preprocess(bild, height=hoehe, width=breite).to(
            device=geraet, dtype=vae.dtype)
        lat = zmod.retrieve_latents(vae.encode(eingang), generator=generator,
                                    sample_mode="argmax")
        lat = ((lat - vae.config.shift_factor) * vae.config.scaling_factor).to(torch.float32)
    rauschen = randn_tensor(lat.shape, generator=generator, device=lat.device,
                            dtype=torch.float32)
    start = sigma0 * rauschen + (1.0 - sigma0) * lat
    satz = (f"BILD UND TIEFE (Messschalter, Entscheid 117): eigener Start aus dem Cycles-Bild, "
            f"Staerke {float(staerke):.2f} — {len(rest)} von {schritte} Schritten gerechnet, "
            f"erste Rauschstufe {sigma0:.3f}. Am Geraet gemessen: das Cycles-Bild kommt an "
            f"(auf-20261021-298, rote Marke).")
    return {"latents": start, "sigmas": rest}, satz


def _umriss_halten_vorbereiten(pipeline, torch, bild, maske_png, *, breite: int, hoehe: int,
                               seed: int) -> dict:
    """Grundbild und Freigabe für «Umriss halten im Lauf» (Strang Treue, Messschalter).

    **Ungeprüft am Gerät, wie der ganze Adapter.** Das Cycles-Bild geht durch den VAE der
    Pipeline (``argmax``, skaliert wie das Steuerbild, wie :func:`_eigener_start`) — hier
    **unter** ``torch.no_grad()``: Ausserhalb von ``pipeline.__call__`` gilt die Abschaltung
    der Gradienten nicht, und ein Graph am Ergebnis hielte die Aktivierungen des VAE fest.
    Das Rauschen kommt aus einem **eigenen** Generator mit demselben Startwert, damit der
    Generator der Pipeline nicht weiterläuft — im Haus rechnet das Modell dann dasselbe
    Anfangsrauschen wie ohne Schalter. Die Maske wird auf die Zellen der Latenten gebracht
    (``BOX``), und eine Zelle gilt als frei, wo irgendein Punkt frei ist.
    """
    from diffusers.pipelines.z_image import pipeline_z_image_controlnet as zmod  # noqa: PLC0415
    from diffusers.utils.torch_utils import randn_tensor                           # noqa: PLC0415
    from PIL import Image                                                          # noqa: PLC0415

    faktor = pipeline.vae_scale_factor * 2
    lat_h, lat_w = 2 * (int(hoehe) // faktor), 2 * (int(breite) // faktor)
    geraet = pipeline._execution_device
    vae = pipeline.vae
    with torch.no_grad():
        # Auf das Raster der Latenten gebracht (16 px), damit die Form immer passt — die
        # Pipeline rundet Hoehe und Breite ebenso ab.
        eingang = pipeline.image_processor.preprocess(
            bild, height=lat_h * pipeline.vae_scale_factor,
            width=lat_w * pipeline.vae_scale_factor).to(device=geraet, dtype=vae.dtype)
        lat = zmod.retrieve_latents(vae.encode(eingang), sample_mode="argmax")
        lat = ((lat - vae.config.shift_factor) * vae.config.scaling_factor).to(torch.float32)
    if tuple(lat.shape[-2:]) != (lat_h, lat_w):
        raise RenderError(f"umriss_halten: Grundbild ergibt Latente {tuple(lat.shape[-2:])}, "
                          f"das Modell rechnet {(lat_h, lat_w)}.")
    eigener = torch.Generator(device=_generator_geraet(pipeline, torch)).manual_seed(int(seed))
    rauschen = randn_tensor(lat.shape, generator=eigener, device=lat.device, dtype=torch.float32)
    maske = Image.open(maske_png).convert("L").resize((lat_w, lat_h), Image.BOX)
    frei = (torch.tensor(list(maske.getdata()), dtype=torch.float32, device=lat.device)
            .reshape(1, 1, lat_h, lat_w) > 0).to(torch.float32)
    return {"hintergrund": lat, "rauschen": rauschen, "frei": frei, "schritte": 0,
            "anteil_frei": round(float(frei.mean()), 4), "zellen": (lat_h, lat_w)}


def _umriss_halten_rueckruf(innen, umriss: dict):
    """Der Rückruf je Schritt: erst zählen (``innen``), dann den Hintergrund festhalten.

    Nach Schritt ``i`` liegen die Latenten auf der Rauschstufe ``scheduler.sigmas[i + 1]``
    (der Fahrplan hängt die 0 an); auf dieser Stufe wird das Grundbild verrauscht und
    ausserhalb der Freigabe eingesetzt (:func:`aiimaging.umrisshalt.halte_latenten`). Ein
    Fehler hier wird **nicht** geschluckt: Ein Lauf, der still ohne Halten weiterrechnete,
    sähe aus wie einer mit.
    """
    from . import umrisshalt as _uh  # noqa: PLC0415

    def rueckruf(pipe, schritt, zeit, kwargs):
        kwargs = innen(pipe, schritt, zeit, kwargs)
        lat = kwargs.get("latents")
        if lat is not None:
            sigma = float(pipe.scheduler.sigmas[int(schritt) + 1])
            kwargs["latents"] = _uh.halte_latenten(
                lat, umriss["hintergrund"], umriss["rauschen"], umriss["frei"], sigma
            ).to(lat.dtype)
            umriss["schritte"] += 1
        return kwargs

    return rueckruf


def _umriss_halten_satz(umriss: dict, angekommen: bool) -> str:
    from . import umrisshalt as _uh  # noqa: PLC0415
    if not angekommen:
        return (f"{_uh.SATZ}: NICHT angekommen — diese Pipeline kennt 'callback_on_step_end' "
                f"nicht; das Bild ist ohne Halten gerechnet.")
    return (f"{_uh.SATZ}: Hintergrund im Fahrplan festgehalten (Art '{_uh.ART_IM_LAUF}'), "
            f"frei fuer die KI {umriss['anteil_frei'] * 100:.0f} % der Zellen "
            f"{umriss['zellen'][1]} x {umriss['zellen'][0]}. {SATZ_UMRISS_SPEICHER}")


#: Was «Umriss halten im Lauf» an Grafikspeicher kostet — **gemessen**, je Kamerazahl
#: (auf-20261021-314, B1; zuvor stand hier nur die Messung mit 1 Kamera aus 303, «wie ohne
#: Schalter», und das galt ab 2 Kameras nicht mehr). M2 (Material vorne + Umriss im Lauf) gegen
#: K: 1 Kamera 27231 gegen 27551 MiB, 2 Kameras 27909 gegen 27587, 4 Kameras 27909 gegen 27591.
#: Die Spitze bleibt unter dem eingetragenen Rand der Karte (32 GB).
SATZ_UMRISS_SPEICHER = ("Grafikspeicher: bei 1 Kamera nicht mehr als ohne Schalter, ab 2 Kameras "
                        "rund 320 MiB mehr (auf-20261021-314: Spitze 27909 gegen 27587 MiB).")


def _haus_halten_vorbereiten(pipeline, torch, bild, maske_png, *, breite: int, hoehe: int,
                             schritte: int, staerke: float, haus_halten: float,
                             generator) -> tuple[dict, dict]:
    """Start und Haltestufen für «Haus halten» (A1802): Umgebung ab Rauschen, Haus vom Render.

    Start ist überall reines Rauschen, gerechnet wird der ganze Fahrplan. Das Rauschen ist
    **dasselbe**, mit dem das Haus gehalten wird, und derselbe erste Zug des Generators wie in
    :func:`_eigener_start`: Mit ``haus_halten`` 0 steht das Haus am Startpunkt des heutigen
    Bildeingangs auf denselben Zahlen wie heute.

    Die Maske kommt mit dem **Höchstwert** je Zelle auf das Raster der Latenten: Trägt eine Zelle
    einen einzigen Hauspunkt, wird sie so lange gehalten wie das Haus. Eine dünne Stütze ginge
    beim Mitteln verloren.

    Returns:
        ``(Argumente für die Pipeline, Haltezustand für :func:`_haus_halten_rueckruf`)``.
    """
    from diffusers.pipelines.z_image import pipeline_z_image_controlnet as zmod  # noqa: PLC0415
    from diffusers.utils.torch_utils import randn_tensor                           # noqa: PLC0415
    from PIL import Image                                                          # noqa: PLC0415

    lat = _bild_kodieren(pipeline, torch, zmod, bild, breite=breite, hoehe=hoehe).to(torch.float32)
    rauschen = randn_tensor(lat.shape, generator=generator, device=lat.device, dtype=torch.float32)
    lat_h, lat_w = lat.shape[-2:]
    maske = Image.open(maske_png).convert("L")
    w = torch.tensor(list(maske.tobytes()), dtype=torch.float32, device=lat.device).reshape(
        1, 1, maske.height, maske.width) / 255.0
    w = torch.nn.functional.adaptive_max_pool2d(w, (lat_h, lat_w))
    bis = haus_gehalten_bis(schritte, staerke, haus_halten)
    zustand = {"hintergrund": lat, "rauschen": rauschen, "gewicht": w, "bis": bis,
               "anteil_haus": round(float((w >= 1.0).float().mean()), 4),
               "anteil_rand": round(float(((w > 0.0) & (w < 1.0)).float().mean()), 4)}
    return {"latents": rauschen,
            "sigmas": zmod.get_default_z_image_sigmas(int(schritte))}, zustand


def _bild_kodieren(pipeline, torch, zmod, bild, *, breite: int, hoehe: int):
    """Ein Bild durch den VAE, skaliert wie das Steuerbild der Pipeline, ohne Gradienten."""
    vae = pipeline.vae
    with torch.no_grad():
        eingang = pipeline.image_processor.preprocess(bild, height=hoehe, width=breite).to(
            device=pipeline._execution_device, dtype=vae.dtype)
        lat = zmod.retrieve_latents(vae.encode(eingang), sample_mode="argmax")
        return (lat - vae.config.shift_factor) * vae.config.scaling_factor


def _haus_halten_rueckruf(innen, zustand: dict):
    """Je Schritt: erst zählen (``innen``), dann das Haus auf den Grundrender zurücksetzen.

    Nach Schritt ``i`` liegen die Latenten auf ``scheduler.sigmas[i + 1]``. Eine Zelle mit Gewicht
    ``w`` wird bis Schritt ``w * bis`` gehalten: das Haus ganz, der Rand nach aussen immer kürzer.
    """
    from . import umrisshalt as _uh  # noqa: PLC0415

    def rueckruf(pipe, schritt, zeit, kwargs):
        kwargs = innen(pipe, schritt, zeit, kwargs)
        lat, naechster = kwargs.get("latents"), int(schritt) + 1
        if lat is not None and naechster <= zustand["bis"]:
            frei = (zustand["gewicht"] * zustand["bis"] < naechster - 1e-3).to(lat.dtype)
            kwargs["latents"] = _uh.halte_latenten(
                lat, zustand["hintergrund"], zustand["rauschen"], frei,
                float(pipe.scheduler.sigmas[naechster])).to(lat.dtype)
            zustand["gehalten"] = naechster
        return kwargs

    return rueckruf


def _linien_kodieren(pipeline, torch, linien_png, haus_png, *, breite: int, hoehe: int):
    """Das Linienbild als Steuer-Latente, wie die Pipeline ihr eigenes Steuerbild baut.

    Kleiner gerechnet wird mit dem Höchstwert, sonst verschwänden Linien von einem Bildpunkt.
    Mit ``haus_png`` bleiben nur die Linien auf dem Haus: Ausserhalb rechnet das Modell frei.
    """
    from diffusers.pipelines.z_image import pipeline_z_image_controlnet as zmod  # noqa: PLC0415
    from PIL import Image, ImageChops                                              # noqa: PLC0415

    bild = Image.open(linien_png).convert("L")
    if haus_png is not None:
        haus = Image.open(haus_png).convert("L").resize(bild.size, Image.NEAREST)
        bild = ImageChops.multiply(bild, haus.point(lambda v: 255 if v == 255 else 0))
    if bild.size != (breite, hoehe):
        bild = bild.resize((breite, hoehe), Image.BOX).point(lambda v: 255 if v else 0)
    lat = _bild_kodieren(pipeline, torch, zmod, bild.convert("RGB"), breite=breite,
                         hoehe=hoehe).unsqueeze(2)
    fehlt = pipeline.controlnet.config.control_in_dim - lat.shape[1]
    if fehlt:                       # Bauart 2.x: die Pipeline füllt mit Nullen auf
        null = torch.zeros(lat.shape[0], fehlt, *lat.shape[2:], device=lat.device, dtype=lat.dtype)
        lat = torch.cat([lat, null], dim=1)
    return lat


@contextlib.contextmanager
def _linien_dazu(pipeline, linien, staerke: float, zaehler: dict):
    """Für die Dauer des Blocks rechnet das ControlNet je Aufruf zweimal: Tiefe, dann Linien.

    Die Pipeline ruft ihr ControlNet je Schritt genau einmal und reicht dessen Zusätze an den
    Transformer weiter (gelesen in diffusers 0.39.0 und 0.41.0). Ersetzt wird darum nur ``forward``
    an diesem einen Modul: dieselben Gewichte, kein zweites Laden, kein Eingriff in diffusers. Beim
    Auslagern sitzt an dieser Stelle schon der Haken von ``accelerate``; er wird eingehüllt und
    danach wieder eingesetzt. Die zweiten Zusätze werden auf die ersten addiert und gleich
    losgelassen.
    """
    netz = pipeline.controlnet
    vorher = netz.__dict__.get("forward")
    echt = netz.forward

    def forward(x, t, cap_feats, control_context, *rest, conditioning_scale=1.0, **mehr):
        if rest:
            raise RenderError("Diese diffusers-Fassung ruft das ControlNet anders als die gelesene; "
                              "die Linien werden nicht dazugerechnet.")
        summe = echt(x, t, cap_feats, control_context, conditioning_scale=conditioning_scale, **mehr)
        dazu = echt(x, t, cap_feats, linien.expand(len(control_context), -1, -1, -1, -1),
                    conditioning_scale=staerke, **mehr)
        if summe.keys() != dazu.keys():
            raise RenderError("Tiefe und Linien liefern Zusätze an verschiedenen Stellen.")
        for ort in summe:
            summe[ort] = summe[ort] + dazu.pop(ort)
        zaehler["linien_durchgaenge"] += 1
        return summe

    netz.forward = forward
    try:
        yield
    finally:
        if vorher is None:
            del netz.forward
        else:
            netz.forward = vorher


def _grafikspeicher_spitze_mib(torch, eintrag) -> int | None:
    """Die Spitze dieses Laufs, vergleichbar mit der gemessenen Zahl im Register (MiB).

    Das Register nennt, was ``nvidia-smi`` für die ganze Karte zeigte, Grundlast eingeschlossen.
    ``None``: keine Karte.
    """
    if not torch.cuda.is_available():
        return None
    return (int(round(torch.cuda.max_memory_reserved() / (1024 * 1024))) + CUDA_KONTEXT_MIB
            + int(getattr(eintrag, "vram_bildeingang_grundlast_mib", None) or 0))


def _pruefe_speicher_spitze(torch, eintrag, stand: dict) -> None:
    """Über der gemessenen Spitze des Registers bricht ein Lauf mit Messschaltern ab."""
    spitze, grenze = (_grafikspeicher_spitze_mib(torch, eintrag),
                      getattr(eintrag, "vram_bildeingang_spitze_mib", None))
    stand["speicher_spitze_mib"] = spitze
    if spitze is not None and grenze is not None and spitze > grenze:
        raise RenderError(f"Der Lauf braucht {spitze} MiB Grafikspeicher, mehr als die gemessene "
                          f"Spitze von {grenze} MiB. Er wurde abgebrochen, es gibt kein Bild. "
                          f"Ohne Linien oder mit einem kleineren Bild rechnet er.")


def _pipeline_adapter(pipeline, eintrag, torch, *, schrittzaehler=None):
    """Aus einer ``diffusers``-Pipeline ein Modell im Sinne dieses Moduls machen.

    **Ungeprüft.** Diese Funktion ist die einzige Stelle des Moduls, die hier nie
    ausgeführt werden kann: Es gibt weder ``torch`` noch Gewichte. Sie ist bewusst so
    kurz wie möglich gehalten, damit die ungeprüfte Fläche klein bleibt — alles
    Entscheidbare (Lizenz, Konditionierung, Parameter, Ergebnisaufbau) liegt ausserhalb
    und ist geprüft.

    Die genaue Verdrahtung des ControlNet unterscheidet sich je Backbone-Familie
    (Qwen, SDXL, SD3.5 nehmen die Tiefenkarte an verschiedenen Argumenten entgegen).
    Welche Argumente eine Pipeline annimmt, wird darum **an ihr selbst abgelesen**
    (:func:`_vertraegliche_argumente`) und nicht aus ihrem Namen oder ihrer Fassung
    geschlossen. Eine Pipeline ohne ``control_image`` bekommt die Tiefenkarte als
    ``image``; was sie gar nicht kennt, wird nicht übergeben, sondern **gemeldet**.

    ``schrittzaehler`` wird als ``callback_on_step_end`` an die Pipeline gereicht — der
    einzige **belegte Fortschritt**, den dieses Projekt hat: Er zählt Diffusionsschritte,
    die wirklich gerechnet wurden, statt zu bezeugen, dass ein Prozess noch lebt.
    Kennt eine Pipeline das Argument nicht, wird es wie jedes andere **gemeldet und nicht
    stillschweigend verschluckt** — ein Rückruf, der nie gerufen wird, sähe von aussen
    genauso aus wie ein hängender Lauf.

    Belegt auf der HomeStation (`auf-20260818-09`, 18.08.2026): ``Qwen-Image-Edit-2511``
    ist über ``QwenImageEditPlusPipeline`` **kein ControlNet**. Ihr ``__call__`` kennt
    weder ``control_image`` noch ``controlnet_conditioning_scale`` noch ``strength``.
    Die frühere Fassung reichte alle drei durch und scheiterte an einem ``TypeError``;
    hätte diffusers sie bloss verschluckt, wären ``controlnet_staerke`` und ``denoise``
    stillschweigend wirkungslos gewesen — und eine Vergleichsreihe über die
    ControlNet-Stärke hätte dreimal dasselbe Bild ergeben und wie ein Befund ausgesehen.
    """
    def modell(parameter: dict) -> dict:
        from PIL import Image           # Pillow (MIT-CMU) — ebenfalls nur hier

        tiefe = _tiefe_als_rgb(Image.open(parameter["depth_png"]))
        if parameter["tiefe_invertiert"]:
            # Umgedreht, weil das ControlNet dieses Backbones nah = DUNKEL erwartet und
            # unsere Karte nah = hell schreibt. Kein Kunstgriff, sondern eine Übersetzung
            # zwischen zwei Konventionen — und sie steht im Parametersatz, damit ein
            # späterer Leser nicht rätselt, welche Karte das Modell gesehen hat.
            from PIL import ImageOps                # noqa: PLC0415 — nur hier gebraucht
            tiefe = ImageOps.invert(tiefe)
        generator = torch.Generator(device=_generator_geraet(pipeline, torch)).manual_seed(
            parameter["seed"]
        )

        argumente = {
            "prompt": parameter["prompt"],
            "negative_prompt": parameter["negativ_prompt"] or None,
            "control_image": tiefe,
            "controlnet_conditioning_scale": parameter["controlnet_staerke"],
            "num_inference_steps": parameter["schritte"],
            # Ohne Angabe greift die Vorgabe der jeweiligen Pipeline — bei diffusers
            # meist 5.0 oder 7.5. Für ein destilliertes Turbo-Modell ist das falsch: Es
            # ist darauf trainiert, OHNE Führung zu laufen, und ein Wert von 5.0 liefert
            # überzeichnete Bilder bei doppelter Rechenzeit. Der Wert gehört darum in den
            # Parametersatz und nicht in die Vorgabe einer fremden Bibliothek.
            "guidance_scale": parameter["fuehrung"],
            "generator": generator,
            # Das Bild muss die Tiefenkarte treffen, sonst ist es nicht bewertbar:
            # `geometrie_qa` vergleicht Soll und Ist **indexweise** und lehnt bei
            # ungleicher Länge ab — zu Recht, denn Zuschneiden wäre eine stille
            # Reparatur. Ohne Vorgabe wählt die Pipeline ihre Lieblingsgrösse; auf der
            # HomeStation kam aus einer 512er Tiefenkarte ein 1024er Bild, und die
            # Bewertung fiel nach 184 s aus (`auf-20260818-09`). Pipelines ohne
            # `height`/`width` verlieren die Angabe unten wieder.
            "height": tiefe.height,
            "width": tiefe.width,
        }
        gerechnet = [0]

        def zaehlen(schritt: int) -> None:
            gerechnet[0] = schritt
            if schrittzaehler is not None:
                schrittzaehler(schritt)

        argumente["callback_on_step_end"] = _als_diffusers_rueckruf(zaehlen)
        if parameter["modus"] == MODUS_IMAGE_EDIT:
            argumente["image"] = Image.open(parameter["beauty_png"]).convert("RGB")
            argumente["strength"] = parameter["denoise"]
        start_satz = None
        haus_gehalten = (parameter.get("bildweg") or {}).get("haus_halten_png") is not None
        if parameter["modus"] == MODUS_BILD_UND_TIEFE and not haus_gehalten:
            # Entscheid 117: das Cycles-Bild als Start, die Tiefe weiter als Steuerbild.
            start, start_satz = _eigener_start(
                pipeline, torch, Image.open(parameter["beauty_png"]).convert("RGB"),
                breite=tiefe.width, hoehe=tiefe.height, schritte=parameter["schritte"],
                staerke=parameter["bildeingang_staerke"], generator=generator)
            argumente.update(start)
        umriss = None
        if parameter.get("umriss_halten_png"):
            # Strang Treue: ausserhalb des Hauses gilt in jedem Schritt das verrauschte
            # Cycles-Bild. Der Rueckruf zaehlt weiter und haelt danach den Hintergrund fest.
            umriss = _umriss_halten_vorbereiten(
                pipeline, torch, Image.open(parameter["beauty_png"]).convert("RGB"),
                parameter["umriss_halten_png"], breite=tiefe.width, hoehe=tiefe.height,
                seed=parameter["seed"])
            argumente["callback_on_step_end"] = _umriss_halten_rueckruf(
                argumente["callback_on_step_end"], umriss)
        # A1802 «Haus streng, Umgebung frei»: nur mit Messschalter, sonst bleibt alles darueber.
        bildweg, weg_stand, haus, linien = parameter.get("bildweg"), None, None, None
        if bildweg:
            weg_stand = {"linien_durchgaenge": 0, "schritte": parameter["schritte"]}
            if torch.cuda.is_available():
                torch.cuda.reset_peak_memory_stats()
            if bildweg["haus_halten_png"] is not None:
                start, haus = _haus_halten_vorbereiten(
                    pipeline, torch, Image.open(parameter["beauty_png"]).convert("RGB"),
                    bildweg["haus_halten_png"], breite=tiefe.width, hoehe=tiefe.height,
                    schritte=parameter["schritte"], staerke=parameter["bildeingang_staerke"],
                    haus_halten=bildweg["haus_halten"], generator=generator)
                argumente.update(start)
                argumente["callback_on_step_end"] = _haus_halten_rueckruf(
                    argumente["callback_on_step_end"], haus)
                start_satz = (
                    f"{SATZ_HAUS_START}: Haus bis Schritt {haus['bis']} von {parameter['schritte']} "
                    f"am Grundrender, Umgebung ab reinem Rauschen "
                    f"({haus['anteil_haus'] * 100:.0f} % der Zellen Haus, "
                    f"{haus['anteil_rand'] * 100:.0f} % Rand).")
            if bildweg["linien_staerke"]:
                linien = _linien_kodieren(pipeline, torch, bildweg["linien_png"],
                                          bildweg["haus_halten_png"], breite=tiefe.width,
                                          hoehe=tiefe.height)
            innen_ruf = argumente["callback_on_step_end"]

            def mit_speicherwache(pipe, schritt, zeit, kwargs):
                _pruefe_speicher_spitze(torch, eintrag, weg_stand)
                return innen_ruf(pipe, schritt, zeit, kwargs)

            argumente["callback_on_step_end"] = mit_speicherwache

        # DER REGLER, DER WIRKT (23.09.2026, `auf-20260923-157`): Bei
        # `QwenImageEditPlusPipeline` schaltet `true_cfg_scale` die Führung, und nur
        # zusammen mit einem Negativprompt, der nicht None ist. Bis hierher ging bei leerem
        # Negativprompt `None` hin — jeder solche Lauf rechnete ohne Führung. Nur wenn der
        # Eintrag Regler UND Wert führt, kommt etwas dazu; sonst bleibt `argumente`, wie
        # es war.
        regler = parameter.get("fuehrung_regler")
        regler_wert = parameter.get("fuehrung_regler_wert")
        karte = parameter.get("negativ_prompt_karte")
        if regler is not None and regler_wert is not None:
            argumente[regler] = regler_wert
            if karte is not None:
                argumente["negative_prompt"] = karte

        genommen, verworfen = _vertraegliche_argumente(pipeline, argumente)
        if (genommen.get("guidance_scale", 0.0) is None
                and not isinstance(verworfen, _UnbelegteSignatur)):
            # Nicht bestimmt heisst weglassen, nicht `None` übergeben (A1385): Nur dann greift die
            # Vorgabe der Pipeline, wie der Hinweis im Bericht es sagt. FLUX.2 klein vergleicht den
            # Wert mit einer Zahl und brach an `None` ab. Ohne lesbare Signatur ist nicht bekannt,
            # ob es eine Vorgabe gibt; dort bleibt es beim ausdrücklichen `None`.
            del genommen["guidance_scale"]
        hinweise = [start_satz] if start_satz else []

        if regler is not None and regler in verworfen:
            # NICHTS DAVON, auch nicht der Leer-Negativprompt: Er ist nur dazu da, die
            # Führung über diesen Regler einzuschalten. An einer Pipeline, die den Regler
            # nicht kennt, wäre er ein Eingriff in eine Rechnung, die niemand gelesen hat.
            # Es geht dann hin, was vor dem 23.09.2026 hinging.
            if karte is not None and "negative_prompt" in genommen:
                genommen["negative_prompt"] = parameter["negativ_prompt"] or None
            hinweise.append(
                f"'{regler}' ({regler_wert}) kennt diese Pipeline nicht und wurde nicht "
                f"übergeben — und mit ihm auch nicht der Leer-Negativprompt der "
                f"Modellkarte ({karte!r}); als Negativprompt ging "
                f"{genommen.get('negative_prompt')!r} hin. Der Eintrag "
                f"'{eintrag.name}' erwartet diesen Regler "
                f"({getattr(eintrag, 'fuehrung_regler_beleg', None)}); die geladene "
                f"Pipeline ist offenbar nicht die belegte. Ob hier klassifikatorfreie "
                f"Führung läuft, ist UNBEKANNT — nicht nein."
            )

        schoenbild_bleibt = False
        if "control_image" in verworfen:
            # BIS ZUM 30.09.2026 GALT HIER: «Ohne eigenen Steuereingang ist die Tiefenkarte
            # das Bild selbst — ein Beauty-Pass tritt dahinter zurück.» Gemessen ist das
            # Gegenteil (auf-20260929-178, Qwen-Image-2.1, 1024 px, angesehen): Mit der
            # Tiefenkarte als Eingangsbild entsteht ein ZUFAELLIGES Hochhaus; mit dem
            # Blender-Schoenbild steht ein Haus an der richtigen Stelle (Form falsch). Die
            # Tiefenkarte als Bild traegt die Geometrie also NICHT — das Schoenbild traegt
            # wenigstens die Lage. Seither: Liegt ein Schoenbild vor (Modus image_edit),
            # bleibt ES der Bildeingang, und die Tiefenkarte erreicht das Modell nicht.
            # Nur ohne Schoenbild geht die Tiefenkarte als Bild hin (Modus tiefe_als_bild).
            #
            # ABER: Ein fehlendes `control_image` ist NICHT gleichbedeutend mit „kein
            # ControlNet". `StableDiffusionXLControlNetPipeline` nennt ihr Steuerbild
            # schlicht `image` und kennt `control_image` gar nicht — dort ist die
            # Tiefenkarte als `image` die richtige und einzige Übergabe. Die frühere
            # Fassung hätte für SDXL gemeldet, die Konditionierung sei „Bildbearbeitung,
            # nicht ControlNet": der spiegelbildliche Fehler zu `auf-20260818-09`, eine
            # tragende Naht als kaputt gemeldet. Ein Fehlalarm kostet dasselbe wie ein
            # übersehener Fehler — einen Menschen, der nachsieht.
            #
            # Unterschieden wird an der Pipeline selbst, nicht an ihrem Namen: Wer
            # `controlnet_conditioning_scale` annimmt oder ein `controlnet`-Attribut
            # trägt, hat ein ControlNet. Beides ist ablesbar, keines ist geraten.
            if ist_controlnet_naht(pipeline, genommen):
                hinweise.append(
                    "Diese Pipeline nimmt das Steuerbild als 'image' entgegen und kennt "
                    "kein 'control_image' (so hält es die SDXL-ControlNet-Familie). Die "
                    "Tiefenkarte wurde dorthin übergeben — die ControlNet-Naht trägt."
                )
            elif "image" in genommen and parameter["modus"] == MODUS_IMAGE_EDIT:
                schoenbild_bleibt = True
                hinweise.append(
                    "Diese Pipeline hat keinen 'control_image'-Eingang und kein "
                    "erkennbares ControlNet. Das Schoenbild geht als 'image' hin; die "
                    "Tiefenkarte erreicht das Modell NICHT. Gemessen (auf-20260929-178): "
                    "Das Schoenbild traegt die Lage des Gebaeudes, die Tiefenkarte als Bild "
                    "nicht einmal die. Die Geometrietreue dieses Laufs ist darum nicht "
                    "gesteuert, nur angelehnt."
                )
            else:
                hinweise.append(
                    "Diese Pipeline hat keinen 'control_image'-Eingang und kein "
                    "erkennbares ControlNet, und ein Schoenbild lag nicht vor. Die "
                    "Tiefenkarte wurde als 'image' übergeben — die Konditionierung ist "
                    "damit Bildbearbeitung einer Tiefenkarte, nicht ControlNet. Gemessen "
                    "(auf-20260929-178): So entsteht ein zufaelliges Gebaeude."
                )
            if not schoenbild_bleibt:
                genommen["image"] = tiefe

        for name, wert in (("controlnet_conditioning_scale", parameter["controlnet_staerke"]),
                           ("guidance_scale", parameter["fuehrung"]),
                           ("strength", parameter["denoise"])):
            if name in verworfen:
                hinweise.append(
                    f"'{name}' ({wert}) kennt diese Pipeline nicht und wurde nicht "
                    f"übergeben. Der Wert ist wirkungslos — eine Vergleichsreihe darüber "
                    f"würde identische Bilder liefern."
                )

        if "callback_on_step_end" in verworfen:
            hinweise.append(
                "Diese Pipeline kennt 'callback_on_step_end' nicht. Der Schrittzähler "
                "wurde NICHT verdrahtet — es gibt für diesen Lauf also kein belegtes "
                "Fortschrittszeichen, sondern höchstens ein Lebenszeichen. Und die Zahl "
                "der wirklich gerechneten Schritte bleibt unbekannt: 'schritte_gerechnet' "
                "ist dann None und heisst UNGEMESSEN, nicht null."
            )

        uebrig = [n for n in verworfen
                  if n not in ("control_image", "controlnet_conditioning_scale",
                               "guidance_scale", "strength", "callback_on_step_end",
                               regler)]
        if uebrig:
            hinweise.append(f"Nicht übergeben, weil unbekannt: {', '.join(uebrig)}.")

        # ══ WAS WURDE WIRKLICH GERECHNET? ══════════════════════════════════════════
        #
        # Gemessen am 21.09.2026 (`auf-20260919-123`, HomeStation, sieben Laeufe): Auf
        # `z-image-turbo` kommt das Eingangsbild UEBERHAUPT NICHT an — die Pipeline kennt
        # weder `image` noch `strength`. Alle sieben Laeufe, mit Bild und ohne, mit
        # fuenf verschiedenen `denoise`-Werten, tragen **dieselbe sha256**.
        #
        # Das heisst: Jeder Lauf mit Beauty-Anker auf diesem Backbone lief in Wahrheit
        # als `txt2img`. Und weil `modus` aus dem BESTELLTEN Anker abgeleitet wird
        # (`image_edit if beauty_png else txt2img`), stand im Parametersatz die ganze
        # Zeit `image_edit`.
        #
        #     Ein Lauf, der anders gerechnet wird als bestellt, und dessen Parametersatz
        #     die Bestellung nennt, ist nicht reproduzierbar — er ist nachstellbar mit
        #     demselben falschen Ergebnis.
        #
        # ES WIRD DARUM NICHT ABGEBROCHEN, und das ist ein Entscheid: Das Bild ist ein
        # gueltiges txt2img-Bild, die Tiefenkarte hat ueber `control_image` getragen, und
        # ein Abbruch machte den Vorgabeweg dieses Projekts unbenutzbar. Was falsch war,
        # ist nicht der Lauf — es ist die AUSKUNFT ueber ihn.
        #
        # Der Ausgang ist darum ein eigenes Feld statt eines Hinweises unter fuenfzehn:
        # `modus_gerechnet` neben `modus_bestellt`. Ein Hinweis wird gelesen oder nicht;
        # ein Feld laesst sich vergleichen, ablegen und pruefen.
        modus_bestellt = parameter["modus"]
        modus_gerechnet = modus_bestellt
        if modus_bestellt == MODUS_IMAGE_EDIT:
            # `image` allein genuegt NICHT als Beleg: Faellt `control_image` weg, wird die
            # Tiefenkarte oben in `genommen["image"]` geschrieben und ueberschreibt den
            # Anker. Dann ist `image` belegt und der Anker trotzdem verloren — genau der
            # Fall, der am 18.08.2026 an Qwen-Image-Edit gemessen wurde.
            anker_kam_an = ("image" in genommen
                            and "image" not in verworfen
                            and ("control_image" not in verworfen or schoenbild_bleibt))
            if not anker_kam_an:
                modus_gerechnet = MODUS_TXT2IMG
                hinweise.append(
                    f"BESTELLT WAR '{MODUS_IMAGE_EDIT}', GERECHNET WURDE "
                    f"'{MODUS_TXT2IMG}': Das Ausgangsbild ist bei dieser Pipeline nicht "
                    f"angekommen. Das Bild ist gueltig, aber es ist NICHT das, was "
                    f"bestellt war — eine Vergleichsreihe ueber 'denoise' liefert hier "
                    f"bitgleiche Bilder."
                )
        elif modus_bestellt == MODUS_BILD_UND_TIEFE:
            # Angekommen heisst: Start UND Fahrplan genommen, und die Tiefe auf ihrem eigenen
            # Eingang. Fehlt eines, war es ein Text-zu-Bild-Lauf mit verworfenem Start.
            if not all(n in genommen and n not in verworfen
                       for n in ("latents", "sigmas", "control_image")):
                modus_gerechnet = MODUS_TXT2IMG
                hinweise.append(
                    f"BESTELLT WAR '{MODUS_BILD_UND_TIEFE}', GERECHNET WURDE "
                    f"'{MODUS_TXT2IMG}': Diese Pipeline nimmt den eigenen Start "
                    f"(latents/sigmas) oder das Steuerbild nicht — das Cycles-Bild ist nicht "
                    f"angekommen.")
        elif ("control_image" in verworfen and "image" in genommen
              and "image" not in verworfen and not ist_controlnet_naht(pipeline, genommen)):
            # Bestellt war txt2img, gerechnet wurde eine Bearbeitung der Tiefenkarte. Bis
            # zum 30.09.2026 stand hier weiter 'txt2img' (auf-178).
            modus_gerechnet = MODUS_TIEFE_ALS_BILD

        # A0062d (Gegenlese A0062c, Mangel 1): Bei **kwargs oder unlesbarer Signatur ist NICHT
        # belegt, dass `image` und `strength` ankamen — ein «genommen» waere geraten. Zunaechst
        # NUR fuer Forschungsmodelle: Dort stehen beide Felder als unbelegt (None), und `rendere`
        # liefert dann kein Bild. Freigegebene Modelle bleiben, wie sie waren, bis der Heim-PC
        # ihre Signaturen gemessen hat (liste_heim_pc Punkt 2 aus G-A0065) — sonst koennte das
        # Vorgabemodell gesperrt werden.
        signatur_unbelegt = (isinstance(verworfen, _UnbelegteSignatur)
                             and bool(getattr(eintrag, "nur_forschung", None)))
        if signatur_unbelegt:
            modus_gerechnet = None
            hinweise.append(
                f"SIGNATUR UNBELEGT: Die Pipeline ({type(pipeline).__name__}) nimmt **kwargs "
                f"oder ihre Signatur ist nicht lesbar — ob 'image' und 'strength' ankamen, ist "
                f"nicht belegt. Bestellt war {modus_bestellt!r}; gerechnet: unbelegt. Ein "
                f"Forschungsmodell liefert dann kein Bild.")

        if umriss is not None:
            hinweise.append(_umriss_halten_satz(umriss, "callback_on_step_end" not in verworfen))

        if haus is not None and "callback_on_step_end" in verworfen:
            raise RenderError("haus_halten: Diese Pipeline kennt keinen Rückruf je Schritt, das Haus "
                              "liesse sich nicht halten. Nicht gerechnet.")
        if linien is not None:
            hinweise.append(f"LINIEN (Messschalter linien_staerke): zweiter Durchgang je Schritt mit "
                            f"Gewicht {float(bildweg['linien_staerke']):g}, Tiefe mit "
                            f"{parameter['controlnet_staerke']:g}.")
        with (_linien_dazu(pipeline, linien, float(bildweg["linien_staerke"]), weg_stand)
              if linien is not None else contextlib.nullcontext()):
            bild = pipeline(**genommen).images[0]
        if weg_stand is not None:
            _pruefe_speicher_spitze(torch, eintrag, weg_stand)      # der Decoder kommt zuletzt
        if haus is not None:
            weg_stand.update(haus_gehalten_bis=haus.get("gehalten", 0),
                             anteil_haus=haus["anteil_haus"], anteil_rand=haus["anteil_rand"])

        bestellt = parameter["schritte"]
        if "callback_on_step_end" not in verworfen and gerechnet[0] != bestellt:
            hinweise.append(schrittsatz(gerechnet[0], parameter))

        ziel = parameter["ausgabe_png"] or str(
            Path(parameter["depth_png"]).with_name(f"render_{parameter['seed']}.png")
        )
        bild.save(ziel)
        return {"bild_png": ziel, "hinweise": hinweise,
                "schritte_gerechnet": gerechnet[0] or None,
                # KAM DER FUEHRUNGSREGLER AN? (Durchsicht Runde 12.) Der Parametersatz
                # nennt, was der Eintrag BESTELLT; ob die geladene Pipeline es nahm, weiss
                # nur diese Stelle. None: kein Regler bestellt.
                "fuehrung_regler_angekommen": (None if regler is None or regler_wert is None
                                               else regler in genommen),
                # LIEF KLASSIFIKATORFREIE FUEHRUNG? — `guidance_applied` im Vertrag (C35).
                # Erst hier bekannt: Es haengt daran, was die Pipeline GENOMMEN hat.
                "fuehrung_angewandt": fuehrung_angewandt(eintrag, parameter, genommen),
                # ZWEI FELDER, NICHT EINES. Sie sind meistens gleich, und genau darum
                # faellt der Fall auf, in dem sie es nicht sind.
                "modus_bestellt": modus_bestellt,
                "modus_gerechnet": modus_gerechnet,
                # A0062c: KAM `strength` AN? Ohne `strength` rechnet ein Bearbeitungslauf alle
                # Schritte ab Rauschen, der Beauty-Render ist dann nur Referenz. None: nicht bestellt.
                # A0062d: None auch, wenn die Signatur eines Forschungsmodells unbelegt ist.
                "strength_genommen": (None if "strength" not in argumente or signatur_unbelegt
                                      else ("strength" in genommen
                                            and "strength" not in verworfen)),
                # Strang Treue: wie oft der Hintergrund wirklich festgehalten wurde — nur mit
                # Schalter; 0 heisst: Rueckruf verworfen oder nie gerufen.
                **({"umriss_halten_schritte": umriss["schritte"]} if umriss is not None
                   else {}),
                # A1802: was die Messschalter wirklich taten, nur mit Schalter.
                **({"bildweg": weg_stand} if weg_stand is not None else {})}

    modell.backbone = eintrag.name       # zur Fehlersuche: welches Modell steckt drin
    return modell


# --------------------------------------------------------------------------------------
# Der Lauf
# --------------------------------------------------------------------------------------

def _baue_parameter(a: RenderAuftrag, eintrag, *,
                    tiefe_invertieren: bool | None = None) -> dict:
    """Alles, was den Lauf bestimmt, in einem Wörterbuch — die Wiederholvorschrift.

    Warum vollständig und nicht nur „das Wichtigste": Die Schwellenstudie (Phase 4)
    vergleicht Läufe miteinander. Fehlt ein einziger Parameter im Protokoll, lässt sich
    ein Unterschied zwischen zwei Bildern nicht mehr einer Ursache zuordnen — und die
    Messung ist wertlos. Der Satz ist zugleich das, was die Naht an das Modell übergibt:
    Was nicht hier steht, kann das Modell nicht benutzt haben.
    """
    modus = MODUS_IMAGE_EDIT if a.beauty_png else MODUS_TXT2IMG
    # DER MESSSCHALTER «BILD UND TIEFE» (Entscheid 117): eigener Modus und zwei Schluessel —
    # nur, wenn gesetzt. Ohne ihn ist der Satz Wort fuer Wort der von vorher.
    zusatz = {}
    if a.bildeingang_staerke is not None:
        modus = MODUS_BILD_UND_TIEFE
        zusatz = {"bildeingang_staerke": float(a.bildeingang_staerke),
                  "bildeingang_weg": getattr(eintrag, "bildeingang_weg", None)}
    wurzel = a.modell_wurzel if a.modell_wurzel is not None else str(
        wurzel_fuer(eintrag.name)
    )
    return {
        "backbone": eintrag.name,
        "modell_id": eintrag.modell_id,
        "konditionierung": eintrag.konditionierung,
        "modus": modus,
        "depth_png": a.depth_png,
        "beauty_png": a.beauty_png,
        "ausgabe_png": a.ausgabe_png,
        "prompt": a.prompt,
        "negativ_prompt": a.negativ_prompt,
        "seed": a.seed,
        "schritte": a.schritte,
        "controlnet_staerke": float(a.controlnet_staerke),
        "denoise": float(a.denoise),
        # Was das Modell erwartet, und ob wir darum drehen. Beides in den Parametersatz:
        # Die Tiefenkarte auf der Platte ist unverändert, das Modell sieht aber
        # womöglich ihr Negativ — ohne diesen Eintrag wäre ein Lauf nicht nachvollziehbar.
        "tiefen_polaritaet_modell": getattr(eintrag, "tiefen_polaritaet",
                                            backbone.POL_UNBEKANNT),
        #
        # DER MESSSCHALTER (23.09.2026) schlaegt das Register, und nur er. Ohne ihn ist die
        # Zeile die von vorher; mit ihm steht daneben, dass und womit ueberschrieben wurde
        # — `None` heisst: nicht ueberschrieben, das Register galt.
        "tiefe_invertiert": (bool(tiefe_invertieren) if tiefe_invertieren is not None
                             else getattr(eintrag, "tiefen_polaritaet",
                                          backbone.POL_UNBEKANNT)
                             == backbone.POL_NAH_DUNKEL),
        "tiefe_invertiert_ueberschrieben": tiefe_invertieren,
        # Auftrag schlägt Registry schlägt fremde Vorgabe. `None` bleibt `None` und wird
        # unten als solches gemeldet — ein eingesetzter Ersatzwert wäre eine Erfindung.
        "fuehrung": (float(a.fuehrung) if a.fuehrung is not None
                     else (float(eintrag.fuehrung) if getattr(eintrag, "fuehrung", None)
                           is not None else None)),
        # DER REGLER, DER WIRKT (23.09.2026, `auf-20260923-157`): Bei
        # `qwen-image-edit-2511` ist das `true_cfg_scale`, nicht `guidance_scale`. Name und
        # Wert stehen am Eintrag; `None` heisst nicht bestimmt, und dann geht NICHTS
        # zusätzlich an die Pipeline — die Argumente aller übrigen Einträge bleiben die
        # von vorher (tests/test_runde12_fuehrung.py, Schnappschuss).
        "fuehrung_regler": getattr(eintrag, "fuehrung_regler", None),
        "fuehrung_regler_wert": (float(eintrag.fuehrung_regler_wert)
                                 if getattr(eintrag, "fuehrung_regler_wert", None)
                                 is not None else None),
        # Der Leer-Negativprompt der Modellkarte, wie er BESTELLT ist: nur bei leerem
        # eigenem Negativprompt und nur, wenn der Eintrag ihn führt. Ob er ankam, sagt
        # `fuehrung_regler_angekommen` (Durchsicht Runde 12: vorher behauptete dieser
        # Kommentar «wenn er hingeht», auch an einer Pipeline, die ihn verwarf). `None` heisst
        # — wie bei `tiefe_invertiert_ueberschrieben` — nicht ersetzt; dann geht der
        # eigene Negativprompt unverändert hin. `negativ_prompt` oben bleibt die
        # Bestellung und wird nicht umgeschrieben.
        "negativ_prompt_karte": (getattr(eintrag, "leer_negativ_prompt", None)
                                 if not a.negativ_prompt
                                 and getattr(eintrag, "fuehrung_regler", None) is not None
                                 else None),
        # Ob Regler (und Leerprompt) bei der geladenen Pipeline ANKAMEN — erst nach dem
        # Lauf bekannt, von `rendere` aus der Antwort des Adapters eingetragen. `None`
        # heisst: kein Regler bestellt, oder die Naht meldet es nicht (Attrappe, fremdes
        # Modell) — nicht «nein».
        "fuehrung_regler_angekommen": None,
        # Ob klassifikatorfreie Fuehrung LIEF (`guidance_applied`, C35) — wie
        # `fuehrung_regler_angekommen` erst nach dem Lauf bekannt. `None`: nicht belegt.
        "fuehrung_angewandt": None,
        "modell_wurzel": str(wurzel),
        **zusatz,
        # DER MESSSCHALTER «UMRISS HALTEN IM LAUF» (Strang Treue) — nur, wenn gesetzt.
        **({"umriss_halten_png": a.umriss_halten_png}
           if a.umriss_halten_png is not None else {}),
    }


#: Unterhalb dieser Führung ist die klassifikatorfreie Führung abgeschaltet — und damit
#: der negative Prompt wirkungslos. Keine Setzung dieses Projekts, sondern die Bauart des
#: Verfahrens: Ohne zweiten, ungeführten Durchlauf gibt es nichts, wovon sich der negative
#: Prompt abziehen liesse.
FUEHRUNG_MINDESTENS = 1.0

#: Bildmodelle, deren Pipeline ``guidance_scale`` annimmt und übergeht (A1385): Bei
#: ``Flux2KleinPipeline`` schaltet ``is_distilled`` die Führung ab, gelesen in diffusers 0.41.0
#: und nachgerechnet, mit 1.0, mit 4.0 und ohne Angabe entsteht dasselbe Bild.
FUEHRUNG_UEBERGANGEN = {
    "flux2-klein-4b": "Am Bild ändert das nichts: Dieses Modell ist destilliert und rechnet ohne Führung.",
}


def negativ_wirksam(backbone_name: str, *, fuehrung: float | None = None) -> dict:
    """Kann ein negativer Prompt auf diesem Backbone **überhaupt** etwas bewirken?

    **Die Frage ist vor dem Rendern zu stellen und nicht danach.** Ein negativer Prompt,
    der unterhalb von :data:`FUEHRUNG_MINDESTENS` mitgeschickt wird, erscheint im
    Protokoll und ändert kein einziges Bildpunkt. Das ist die unangenehmste Sorte
    Wirkungslosigkeit: Sie sieht wie Sorgfalt aus.

    Und sie trifft **unseren Vorgabefall**: ``z-image-turbo`` ist ein destilliertes
    Turbo-Modell und läuft mit ``fuehrung = 0.0``.

    Args:
        fuehrung: Ausdrücklich gesetzte Führung; ``None`` heisst «die des Backbones».

    Returns:
        ``{wirksam, fuehrung, mindestens, backbone, grund}``. ``wirksam`` ist ``None``,
        wenn die Führung **unbestimmt** ist — dann greift die Vorgabe von ``diffusers``,
        eine fremde Entscheidung, und was sie ist, wissen wir hier nicht. Nicht ``False``:
        Das hiesse «wirkt nicht», und behauptet würde damit etwas Ungemessenes.

        **Geurteilt wird über den Regler, der wirkt** (Befund 23.09.2026,
        `auf-20260923-157`). Führt der Eintrag einen eigenen
        :attr:`~aiimaging.backbone.Backbone.fuehrung_regler` (bei
        ``qwen-image-edit-2511``: ``true_cfg_scale``), dann entscheidet dessen Wert gegen
        :data:`FUEHRUNG_MINDESTENS`, nicht ``fuehrung``/``guidance_scale`` — die dort
        nichts schaltet. ``fuehrung`` in der Antwort ist dann der Wert dieses Reglers; ein
        mitgegebenes ``fuehrung`` ändert das Urteil nicht und wird im Grund genannt.
    """
    eintrag = backbone.BACKBONES.get(backbone_name)
    regler = getattr(eintrag, "fuehrung_regler", None)
    regler_wert = getattr(eintrag, "fuehrung_regler_wert", None)
    if regler is not None and regler_wert is not None:
        return _negativ_wirksam_ueber_regler(eintrag, fuehrung)
    wert = fuehrung
    if wert is None and eintrag is not None:
        wert = getattr(eintrag, "fuehrung", None)

    antwort = {"wirksam": None, "fuehrung": wert, "mindestens": FUEHRUNG_MINDESTENS,
               "backbone": backbone_name, "grund": ""}
    if eintrag is None and fuehrung is None:
        antwort["grund"] = (
            f"Backbone {backbone_name!r} ist unbekannt, und es wurde keine Führung "
            f"mitgegeben. Ob ein negativer Prompt wirkt, ist damit UNBEKANNT — nicht nein.")
        return antwort
    if wert is None:
        antwort["grund"] = (
            f"Für {backbone_name!r} ist keine Führung bestimmt; es greift die Vorgabe von "
            f"diffusers. Ob ein negativer Prompt wirkt, hängt damit an einer fremden "
            f"Entscheidung und ist hier UNBEKANNT — nicht nein.")
        return antwort

    antwort["wirksam"] = wert > FUEHRUNG_MINDESTENS
    if antwort["wirksam"]:
        antwort["grund"] = (
            f"Führung {wert} liegt über {FUEHRUNG_MINDESTENS} — die klassifikatorfreie "
            f"Führung ist aktiv, ein negativer Prompt kann wirken.")
    else:
        antwort["grund"] = (
            f"Führung {wert} schaltet die klassifikatorfreie Führung ab. Ein negativer "
            f"Prompt bliebe WIRKUNGSLOS: Er stünde im Protokoll und nicht im Bild. Wer "
            f"ihn braucht, setzt die Führung über {FUEHRUNG_MINDESTENS}; wer das "
            f"Turbo-Modell braucht, verzichtet auf ihn.")
    return antwort


def _guidance_satz(eintrag, fuehrung) -> str:
    """Was ``fuehrung`` (``guidance_scale``) bei diesem Eintrag ausrichtet — ein Satz.

    Nur bei BELEGTER Wirkungslosigkeit (``guidance_scale_wirkungslos is True``) gibt es
    einen Satz; sonst ist das nicht bestimmt, und die Aufrufer sagen es mit ihren
    bisherigen Worten. Leer heisst: kein Beleg.
    """
    if getattr(eintrag, "guidance_scale_wirkungslos", None) is not True:
        return ""
    genannt = ("Es ist keine gesetzt" if fuehrung is None
               else f"fuehrung={fuehrung} geht zwar als guidance_scale hin")
    regler = getattr(eintrag, "fuehrung_regler", None)
    folge = (f"die Führung läuft über '{regler}'" if regler is not None
             else "der Wert richtet nichts aus")
    return (f"guidance_scale ist bei den Gewichten von '{eintrag.name}' belegt "
            f"WIRKUNGSLOS ({eintrag.guidance_scale_beleg}). {genannt} — das ist hier "
            f"keine fremde Entscheidung, sondern gleichgültig: {folge}.")


def _negativ_wirksam_ueber_regler(eintrag, fuehrung) -> dict:
    """:func:`negativ_wirksam` für einen Eintrag mit eigenem Führungsregler.

    Dieselbe Rückgabeform ``{wirksam, fuehrung, mindestens, backbone, grund}``. Die
    Schwelle ist dieselbe wie bei ``guidance_scale``: diffusers rechnet die Führung bei
    ``QwenImageEditPlusPipeline`` nur mit ``true_cfg_scale > 1`` (Z.719,
    `auf-20260923-157`) — und mit einem Negativprompt, der nicht None ist. Ein
    mitgegebener Negativprompt ist nie None; fehlt er, geht der Leer-Negativprompt der
    Modellkarte hin, sofern der Eintrag ihn führt.
    """
    regler, wert = eintrag.fuehrung_regler, float(eintrag.fuehrung_regler_wert)
    wirksam = wert > FUEHRUNG_MINDESTENS
    teile = [f"Auf '{eintrag.name}' schaltet '{regler}' die klassifikatorfreie Führung, "
             f"nicht guidance_scale ({eintrag.fuehrung_regler_beleg})."]
    if wirksam:
        teile.append(
            f"'{regler}' = {wert} liegt über {FUEHRUNG_MINDESTENS} — die Führung läuft, ein "
            f"negativer Prompt kann wirken.")
        if getattr(eintrag, "leer_negativ_prompt", None) is not None:
            teile.append(
                f"Ohne eigenen Negativprompt geht der Leer-Negativprompt der Modellkarte "
                f"({eintrag.leer_negativ_prompt!r}) hin, damit sie anspringt.")
    else:
        teile.append(
            f"'{regler}' = {wert} liegt nicht über {FUEHRUNG_MINDESTENS} — die Führung ist "
            f"abgeschaltet, ein negativer Prompt bliebe WIRKUNGSLOS.")
    if fuehrung is not None:
        satz = _guidance_satz(eintrag, fuehrung)
        teile.append(satz or f"Die mitgegebene fuehrung={fuehrung} (guidance_scale) "
                             f"entscheidet hier nicht darüber.")
    return {"wirksam": wirksam, "fuehrung": wert, "mindestens": FUEHRUNG_MINDESTENS,
            "backbone": eintrag.name, "grund": " ".join(teile)}


def _hinweise(a: RenderAuftrag, parameter: dict, lizenz: dict) -> tuple[str, ...]:
    """Was auffällt, ohne ein Mangel zu sein.

    Der Unterschied zu einem Mangel: Ein Hinweis hält den Lauf nicht auf. Er verhindert
    aber, dass etwas **stillschweigend** wirkungslos bleibt — ein gesetztes ``denoise``
    ohne Ausgangsbild wird nicht kommentarlos verworfen, sondern benannt.
    """
    hinweise: list[str] = []

    # Die letzte Stelle, an der ein deutscher Prompt noch auffallen kann.
    #
    # Übersetzt wird weiter vorne (`kosmo_szene.lies_szene`, `prompts.komponiere`) — hier
    # steht nur noch die Kontrolle. Sie ist trotzdem nötig: Ein `RenderAuftrag` lässt sich
    # von Hand bauen, aus einem Skript, aus einem Auftrag, und dann kommt der Text an
    # keiner Übersetzung vorbei. Eine Warnung im Ergebnis erreicht denjenigen, der das
    # Bild ansieht; ein Hinweis in einem Modul, das nicht aufgerufen wurde, erreicht
    # niemanden. Sie warnt nur beim entschiedenen Fall — siehe `sprache.sprachwarnung`.
    warnung = sprache.sprachwarnung(a.prompt if isinstance(a.prompt, str) else "")
    if warnung:
        hinweise.append(warnung)
    if isinstance(a.negativ_prompt, str) and a.negativ_prompt.strip() \
            and sprache.sprachwarnung(a.negativ_prompt):
        hinweise.append(
            "Auch der Negativ-Prompt sieht nicht englisch aus. Er wirkt damit "
            "doppelt wenig: schon der positive Teil wird auf Deutsch schlechter "
            "verstanden, und der negative wirkt ohnehin nur oberhalb einer Führung "
            "von 1.0."
        )

    if parameter["modus"] == MODUS_BILD_UND_TIEFE:
        hinweise.append(
            f"MESSSCHALTER bildeingang_staerke={parameter['bildeingang_staerke']}: Das "
            f"Cycles-Bild geht als Start ins Modell, die Tiefe bleibt das Steuerbild "
            f"(Weg '{parameter['bildeingang_weg']}', Entscheid 117). Nie Vorgabe; dass das Bild "
            f"ankommt, ist gemessen (auf-20261021-298).")
    if parameter["modus"] == MODUS_TXT2IMG and a.denoise != 0.0:
        hinweise.append(
            f"denoise={a.denoise} bleibt im Modus '{MODUS_TXT2IMG}' wirkungslos: Ohne "
            f"'beauty_png' gibt es kein Ausgangsbild, das überschrieben werden könnte."
        )
    if parameter.get("tiefe_invertiert_ueberschrieben") is not None:
        # MESSSCHALTER STATT REGISTER. Die beiden Saetze darunter sprechen vom Register
        # («am Geraet gemessen», «nicht gemessen») — sie stimmten hier nicht mehr.
        register = (parameter["tiefen_polaritaet_modell"] == backbone.POL_NAH_DUNKEL)
        hinweise.append(
            f"MESSSCHALTER tiefe_invertieren={parameter['tiefe_invertiert_ueberschrieben']}"
            f": Die Tiefenkarte wird für '{parameter['backbone']}' "
            f"{'UMGEDREHT' if parameter['tiefe_invertiert'] else 'NICHT umgedreht'} "
            f"übergeben — das Register "
            f"({parameter['tiefen_polaritaet_modell']}) hätte "
            f"{'gedreht' if register else 'nicht gedreht'}. Nur für Messungen; die "
            f"Datei auf der Platte bleibt unverändert.")
    elif parameter["tiefe_invertiert"]:
        hinweise.append(
            f"Die Tiefenkarte wird für '{parameter['backbone']}' UMGEDREHT übergeben: "
            f"Unsere Karte schreibt nah = hell, dieses ControlNet erwartet nah = dunkel "
            f"(am Gerät gemessen). Die Datei auf der Platte bleibt unverändert — das "
            f"Modell sieht ihr Negativ."
        )
    elif parameter["tiefen_polaritaet_modell"] == backbone.POL_UNBEKANNT:
        # NICHT drehen. Raten hiesse, mit halber Wahrscheinlichkeit die Geometrie zu
        # spiegeln, und zwar lautlos. Aber schweigen wäre schlimmer: Ein schlechter Score
        # hat hier womöglich eine harmlose Erklärung, und ohne diesen Satz sucht jemand
        # tagelang am Bildmodell.
        hinweise.append(
            f"Für '{parameter['backbone']}' ist nicht gemessen, welche Tiefenkonvention "
            f"sein ControlNet erwartet. Es wird NICHT gedreht — raten hiesse, mit halber "
            f"Wahrscheinlichkeit die Geometrie zu spiegeln. Falls der Geometrie-Score "
            f"schlecht ausfällt: Das kann allein daran liegen. Bei z-image-turbo hat die "
            f"Umkehrung |spearman| von 0.38–0.52 auf 0.79–0.85 gehoben."
        )

    # ÜBER DEN REGLER, DER WIRKT (Befund 23.09.2026, `auf-20260923-157`). Bei
    # `qwen-image-edit-2511` sprach der Satz darunter von guidance_scale und einer
    # «fremden Entscheidung» — über einen Regler, den diese Gewichte gar nicht lesen,
    # während die Führung über `true_cfg_scale` lief oder (ohne Negativprompt) gar nicht.
    eintrag = backbone.BACKBONES.get(parameter["backbone"])
    regler = parameter.get("fuehrung_regler")
    if regler is not None and parameter.get("fuehrung_regler_wert") is not None:
        wert = parameter["fuehrung_regler_wert"]
        beleg = getattr(eintrag, "fuehrung_regler_beleg", None)
        if parameter.get("negativ_prompt_karte") is not None:
            negativ = (
                f"Ohne eigenen Negativprompt ist der Leer-Negativprompt der Modellkarte "
                f"({parameter['negativ_prompt_karte']!r}) bestellt statt None — mit None "
                f"schaltet die Pipeline die Führung ab, und genau so liefen solche Läufe "
                f"bis zum 23.09.2026. Ob Regler und Leerprompt ankamen, steht im Feld "
                f"'fuehrung_regler_angekommen'.")
        elif a.negativ_prompt:
            negativ = (f"Der eigene Negativprompt ({a.negativ_prompt!r}) geht "
                       f"unverändert hin.")
        else:
            negativ = ("Ein Leer-Negativprompt ist für dieses Modell nicht bestimmt; es "
                       "geht None hin. Ob die Pipeline dann führt, ist UNBEKANNT.")
        if wert > FUEHRUNG_MINDESTENS:
            # Die zwei Durchgänge nur, wo ein Negativprompt hingeht — sonst ist unbekannt,
            # ob überhaupt geführt wird (Durchsicht Runde 12).
            doppelt = ("" if parameter.get("negativ_prompt_karte") is None
                       and not a.negativ_prompt else
                       " Die Führung rechnet zwei Transformer-Durchgänge je Schritt statt "
                       "einem; wie viel Rechenzeit das kostet, ist nicht gemessen.")
            hinweise.append(
                f"FÜHRUNG über '{regler}' = {wert} für '{parameter['backbone']}' "
                f"({beleg}). {negativ}{doppelt} Kennt die geladene Pipeline '{regler}' "
                f"nicht, geht beides nicht hin, und ein eigener Hinweis sagt das.")
        else:
            hinweise.append(
                f"'{regler}' = {wert} für '{parameter['backbone']}' liegt nicht über "
                f"{FUEHRUNG_MINDESTENS} — die klassifikatorfreie Führung ist abgeschaltet, "
                f"ein negativer Prompt bleibt WIRKUNGSLOS ({beleg}).")

    guidance = _guidance_satz(eintrag, parameter["fuehrung"])
    if guidance:
        hinweise.append(guidance)
    elif parameter["fuehrung"] is None:
        hinweise.append(
            f"Für '{parameter['backbone']}' ist keine Führung (guidance_scale) bestimmt. "
            f"Es greift die Vorgabe von diffusers — eine fremde Entscheidung, keine "
            f"eigene. " + FUEHRUNG_UEBERGANGEN.get(
                parameter["backbone"],
                "Bei einem destillierten Turbo-Modell ist sie nachweislich falsch.")
        )
    elif parameter["fuehrung"] <= 1.0 and a.negativ_prompt and regler is None:
        # Nur ohne eigenen Regler: Wo einer steht, urteilt der Satz oben (23.09.2026).
        # Der stille Fall: Der negative Prompt steht im Protokoll, im Bild wirkt er nicht.
        hinweise.append(
            f"fuehrung={parameter['fuehrung']} schaltet die klassifikatorfreie Führung "
            f"ab. Der negative Prompt ({a.negativ_prompt!r}) bleibt damit WIRKUNGSLOS — "
            f"er steht im Protokoll, aber nicht im Bild. Wer ihn braucht, setzt die "
            f"Führung über 1.0; wer das Turbo-Modell braucht, verzichtet auf ihn."
        )
    if a.ausgabe_png is None:
        hinweise.append(
            "Ohne 'ausgabe_png' bestimmt das Modell den Ablageort. Damit entfällt der "
            "Schutz gegen ein liegengebliebenes Bild aus einem früheren Lauf."
        )
    hinweise.extend(lizenz["auflagen"])
    return tuple(hinweise)


def _geraeteweg(modell) -> dict:
    """Auf welchem Weg das Modell wirklich gelaufen ist — für das Protokoll.

    **Der Anlass sind drei verlorene Stunden** (HomeStation, `auf-vis-20260825-15`,
    Posten 4): :func:`lade_modell` setzt ``modell.geraet`` und ``modell.ladeweg`` seit
    dem 19.08.2026 — und **kein Aufrufer hat sie je irgendwohin geschrieben**. Darum sah
    der Unterschied zwischen dem gelungenen Lauf vom 20.08. und dem Fehlschlag vom
    25.08. wie ein Rückfall im Code aus, obwohl sich am Code nichts geändert hatte: Es
    war der freie Kartenspeicher, der zwischen zwei Ladewegen entschied. Zwei bis vier
    Zehntel Gigabyte.

    Der billigste Posten der ganzen Liste, und der mit dem grössten Hebel: Eine Zahl, die
    gemessen wird und nirgends landet, ist für jede spätere Untersuchung nicht vorhanden.

    Returns:
        ``{geraet, ladeweg, entflechtung, bedarf, gemeldet, grund}``. ``gemeldet`` ist ``False``, wenn kein
        Modell geladen wurde **oder** das übergebene Modell die Angaben nicht führt — die
        Dreiteilung dieses Projekts: ``geraet=None`` heisst **unbekannt**, nie „CPU".
    """
    if modell is None:
        return {"geraet": None, "ladeweg": None, "entflechtung": None, "bedarf": None,
                "gemeldet": False,
                "grund": "Es wurde nichts geladen — der Auftrag kam nicht so weit."}
    geraet = getattr(modell, "geraet", None)
    if geraet is None:
        return {"geraet": None, "ladeweg": getattr(modell, "ladeweg", None),
                "entflechtung": getattr(modell, "entflechtung", None),
                "bedarf": getattr(modell, "bedarf", None),
                "gemeldet": False,
                "grund": ("Das Modell fuehrt keine Geraeteangabe. So sieht eine Attrappe "
                          "aus, und so saehe auch ein fremder Lader aus — UNBEKANNT ist "
                          "hier nicht dasselbe wie 'auf der CPU'.")}
    bedarf = getattr(modell, "bedarf", None)
    return {"geraet": str(geraet), "ladeweg": getattr(modell, "ladeweg", None),
            # Ob dem ControlNet vor dem Auslagern eigene Kopien gegeben wurden. `None`
            # auf den Wegen, die nicht auslagern — siehe `_lege_auf_geraet`.
            "entflechtung": getattr(modell, "entflechtung", None),
            # Mit welcher Zahl und mit wie viel Spielraum der Weg gewaehlt wurde. Ohne
            # dieses Feld sieht eine Rechnung von aussen aus wie eine Eigenschaft der
            # Maschine — genau der Irrtum von `auf-20260919-123`.
            "bedarf": bedarf,
            "gemeldet": True, "grund": _geraeteweg_grund(geraet, bedarf)}


def _geraeteweg_grund(geraet, bedarf) -> str:
    """Der Satz zu einem **gemeldeten** Weg — nie leer.

    **Bis zum 30.09.2026 stand hier ``""``**, und die HomeStation las es so, wie es
    aussah (`auf-20260924-173`, Zusatz A4): je Kamera ``"grund": ""``, also LEER — obwohl
    eine Zeile tiefer, unter ``bedarf.grund``, die ganze Rechnung stand. Ein leeres Feld
    neben einem gefüllten sagt dem Leser nicht «siehe nebenan», sondern «nichts».

    Darum trägt ``grund`` jetzt den Satz, mit dem entschieden wurde — denselben wie
    ``bedarf.grund``, vorn der gewählte Weg. Führt der Lader keine Rechnung (ein fremder
    Lader, eine Attrappe), sagt der Satz genau das: gemeldet ist der Weg, **nicht** wie
    er gewählt wurde. Die dritte Antwort, wieder: *nicht gesagt* ist nicht *nichts*.
    """
    satz = bedarf.get("grund") if isinstance(bedarf, dict) else None
    if isinstance(satz, str) and satz.strip():
        return f"Weg {geraet}. {satz.strip()}"
    return (f"Weg {geraet}, vom Lader gemeldet. Wie er gewaehlt wurde, sagt der Lader "
            f"nicht (kein bedarf mit Grund) — UNBEKANNT, nicht «ohne Entscheidung».")


def _ergebnis(status: str, parameter: dict, *, bild_png=None, dauer_s: float = 0.0,
              error=None, maengel=(), lizenz=None, hinweise=(),
              schritte_gerechnet=None, geraeteweg=None,
              modus_bestellt=None, modus_gerechnet=None, laden_s=None) -> dict:
    """Der Ergebnissatz — eine Form für alle drei Ausgänge.

    Ein einheitlicher Satz ist kein Selbstzweck: Wer ein Ergebnis auswertet, soll
    ``ergebnis['seed']`` lesen können, ohne vorher den Status zu verzweigen. Auch eine
    Ablehnung trägt darum die vollständigen Parameter — gerade sie: Sonst steht im
    Protokoll „abgelehnt" ohne die Angabe, was abgelehnt wurde.
    """
    return {
        "status": status,
        "bild_png": bild_png,
        "seed": parameter["seed"],
        "backbone": parameter["backbone"],
        "parameter": parameter,
        "dauer_s": round(float(dauer_s), 3),
        # WIE VIEL DAVON LADEN WAR (Ergebnis auf-20261024-347: KI-Zeit 52,8 s statt 33 s bei
        # gleicher Bestellung, Ursache offen). ``dauer_s`` zählt das Laden der Gewichte mit;
        # ohne diese Zahl ist ein kalter Plattenzugriff nicht von langsameren Schritten zu
        # trennen. ``None``: in diesem Aufruf nicht geladen (Modell aus dem Vorrat oder
        # übergeben) — dann ist ``dauer_s`` reine Rechenzeit.
        "laden_s": None if laden_s is None else round(float(laden_s), 3),
        "error": error,
        "maengel": tuple(maengel),
        "lizenz": lizenz,
        "hinweise": tuple(hinweise),
        # None heisst UNGEMESSEN und nicht null — dieselbe Dreiteilung wie überall in
        # diesem Projekt. Eine Pipeline ohne `callback_on_step_end` lässt uns darüber im
        # Dunkeln, und das ist etwas anderes, als hätte sie keinen Schritt gerechnet.
        "schritte_gerechnet": schritte_gerechnet,
        # Auf welchem Weg das Modell lief. Steht auch bei einer Ablehnung da — dann
        # eben mit `gemeldet: False` und dem Grund. Siehe `_geraeteweg`.
        "geraeteweg": geraeteweg if geraeteweg is not None else _geraeteweg(None),
        # WAS BESTELLT WAR UND WAS GERECHNET WURDE — und bis zum 21.09.2026 stand hier
        # NICHTS davon.
        #
        # Die beiden Felder wurden im Adapter gebaut, mit einem langen Kommentar
        # begruendet («ein Hinweis wird gelesen oder nicht; ein Feld laesst sich
        # vergleichen») — und dann in `rendere` nie aus der Antwort gelesen. Die
        # HomeStation hat es an drei Laeufen gemessen (`auf-20260921-134`): beide Felder
        # None, obwohl ein Ausgangsbild bestellt und von der Pipeline verworfen worden
        # war. Genau der Fall, fuer den sie gebaut sind.
        #
        # *Eine Auskunft, die eine Funktion frueher wegwirft als der Leser sie braucht,
        # gibt es fuer den Leser nicht.*
        #
        # `modus_bestellt` ist immer bekannt — es steht im Auftrag. `modus_gerechnet`
        # darf None sein: Dann hat die Naht nichts gemeldet, und das ist die dritte
        # Antwort und kein «war gleich».
        "modus_bestellt": modus_bestellt if modus_bestellt is not None
                          else parameter.get("modus"),
        "modus_gerechnet": modus_gerechnet,
        # Eine Zahl statt eines Satzes: Wer zwei Laeufe vergleicht, fragt dieses Feld ab
        # und liest keine Hinweisliste. None heisst auch hier NICHT GEMESSEN.
        "modus_abweichung": (None if modus_gerechnet is None
                             else bool(modus_gerechnet != (modus_bestellt
                                                           if modus_bestellt is not None
                                                           else parameter.get("modus")))),
    }



def _leere_grafikspeicher() -> None:
    """``torch.cuda.empty_cache()``, wenn es torch und eine Karte gibt — sonst nichts."""
    try:
        import torch  # noqa: PLC0415 — nur hier, und nur wenn schon ein Fehler da ist
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    except Exception:                                   # noqa: BLE001 — Aufräumen, kein Urteil
        pass

#: Ab wie viel Grafikspeicher **dieses Prozesses** ein Bildmodell als geladen gilt —
#: **gesetzt, nicht gemessen**: Ein Bildmodell belegt zweistellige GB (z-image-turbo
#: gemessen 25,3 GB, ``auf-20261001-218``), der Rest eines Tiefenschätzers oder ein
#: leerer torch-Zwischenspeicher bleibt weit darunter. Was darunter liegt, soll den
#: Assistenten nicht sperren.
BILDMODELL_GELADEN_AB_MIB = 1024


def grafikspeicher_des_prozesses() -> dict:
    """Wie viel Grafikspeicher **dieser Prozess** über torch hält — **liest nur**.

    ``{"belegt_mib": int | None, "haelt_bildmodell": bool, "satz"}``. Gefragt wird
    ``torch.cuda.memory_reserved`` — **nur, wenn torch schon geladen ist**: Ein Prozess,
    der nie ein Bild gerechnet hat, hält nichts, und torch zu laden, nur um das zu
    erfahren, kostete Sekunden und eben den Speicher, nach dem gefragt wird. ``None``
    heisst **nicht gemessen** (torch antwortete nicht), nicht null.

    **Der Anlass** (``auf-20261001-218``): Nach einem Lauf hielt der Dienst das Bildmodell
    weiter auf der Karte (25,3 GB laut ``nvidia-smi`` je Prozess). Der Assistent hielt das
    für «bereit», und seine nächste Frage hätte das Sprachmodell daneben geladen.
    """
    torch = sys.modules.get("torch")
    if torch is None:
        return {"belegt_mib": 0, "haelt_bildmodell": False,
                "satz": "Dieser Prozess hat kein Bildmodell geladen."}
    try:
        if not torch.cuda.is_available():
            return {"belegt_mib": 0, "haelt_bildmodell": False,
                    "satz": "Dieser Prozess rechnet ohne Grafikkarte."}
        belegt = int(round(torch.cuda.memory_reserved() / (1024 * 1024)))
    except Exception:                                   # noqa: BLE001 — Auskunft, kein Urteil
        return {"belegt_mib": None, "haelt_bildmodell": False,
                "satz": "Der Grafikspeicher dieses Prozesses liess sich nicht messen."}
    if belegt >= BILDMODELL_GELADEN_AB_MIB:
        return {"belegt_mib": belegt, "haelt_bildmodell": True,
                "satz": f"Das Bildmodell liegt noch auf der Grafikkarte "
                        f"({belegt / 1024:.1f} GB in diesem Prozess)."}
    return {"belegt_mib": belegt, "haelt_bildmodell": False,
            "satz": "Die Grafikkarte ist von diesem Prozess frei."}


def gib_grafikspeicher_frei() -> dict:
    """Was ein fertiger Lauf auf der Karte liegen liess, freigeben — dann messen.

    ``gc.collect()`` zuerst: Eine Pipeline mit Auslagerungshaken hängt in Zyklen, die
    der Referenzzähler allein nicht auflöst — sie bliebe nach ``rendere`` liegen, obwohl
    niemand sie mehr hält. Danach ``torch.cuda.empty_cache()``: Was torch freigegeben,
    aber für sich zurückbehalten hat, geht an den Treiber zurück, und erst dann kann ein
    anderes Programm (Ollama) es nehmen. **torch wird dafür nicht geladen** — siehe
    :func:`grafikspeicher_des_prozesses`.

    Gibt dieselbe Form zurück wie :func:`grafikspeicher_des_prozesses`, gemessen
    **nach** dem Freigeben. Wirft nie: Aufräumen ist kein Urteil, und ein Fehler hier darf
    weder einen Lauf noch eine Frage zum Absturz bringen.
    """
    try:
        gc.collect()
        torch = sys.modules.get("torch")
        if torch is not None and torch.cuda.is_available():
            torch.cuda.empty_cache()
    except Exception:                                   # noqa: BLE001 — Aufräumen, kein Urteil
        pass
    return grafikspeicher_des_prozesses()


class Modellvorrat:
    """Ein Bildmodell für die Dauer **eines** Auftrags — und danach nicht mehr.

    **Der Befund** (HomeStation, ``auf-20261001-221``, 01.10.2026): Drei Varianten über
    «Anwenden» an der Fläche, im Dienstprotokoll dreimal «Loading pipeline components», je
    rund 1–2 s. :func:`rendere` lädt sein Modell, wenn ihm keines übergeben wird, und auf
    dem Weg über die Mappe (:func:`aiimaging.arbeitsgang.rechne`) übergibt ihm niemand eines.
    Also lud es **je Variante** — dieselben Gewichte, dreimal hintereinander.

    **Was der Vorrat hält:** höchstens **ein** Modell, unter dem Schlüssel
    ``(backbone, modell_wurzel, lader, schrittzaehler)``. Ist der Schlüssel derselbe, kommt
    dasselbe Modell zurück. Ist er ein anderer, wird das alte **zuerst losgelassen und der
    Grafikspeicher freigegeben** (:func:`gib_grafikspeicher_frei`), dann erst geladen.

    Warum nie zwei zugleich: Die Stufenwahl in :func:`_lege_auf_geraet` entscheidet an dem,
    was die Karte **jetzt** frei hat. Hielte der Vorrat das alte Modell noch fest, sähe der
    zweite Ladevorgang eine volle Karte und wählte die Auslagerung — der Renderer
    konkurrierte mit sich selbst. Genau das ist am 01.09.2026 auf dem Abholer-Weg gemessen
    worden (``tools/abholen.py``, ``EinmalGeladen``: 30 476 MiB frei vor der ersten Ladung,
    7 464 vor der zweiten, Weg ``cuda+schichtauslagerung``).

    **Was er nicht ändert:** die Ladeentscheidung selbst. Geladen wird mit derselben
    Funktion und denselben Argumenten wie ohne Vorrat — nur seltener. Die erste Ladung
    eines Auftrags findet die Karte so vor wie bisher.

    **Ein Fehler im Modellaufruf verwirft das Modell** (:meth:`verwirf`): Die nächste
    Variante bekommt ein frisch geladenes, wie vor dem 07.10.2026 jede Variante. Was nach
    einem Speicherfehler oder einer Ausnahme mitten in der Pipeline an Zustand übrig ist,
    weiss niemand — und das Laden kostet Sekunden, ein zweiter Fehler den nächsten Lauf.

    Geöffnet wird ein Vorrat mit :func:`ein_modell_je_auftrag`; von Hand nur in Proben.
    """

    def __init__(self) -> None:
        self._schluessel = None
        self._modell = None
        #: Liegt seit dem letzten Freigeben etwas Losgelassenes auf der Karte?
        self._frei_vor_dem_laden = False
        #: Wie oft in diesem Auftrag wirklich geladen wurde.
        self.ladungen = 0
        #: Wie oft der Freigabe-Pfad gerufen wurde (Wechsel und Ende).
        self.freigaben = 0

    @property
    def haelt_modell(self) -> bool:
        return self._modell is not None

    def hole(self, schluessel, laden):
        """Das Modell zu ``schluessel`` — gehalten, oder mit ``laden()`` frisch geladen."""
        if self._modell is not None and self._schluessel == schluessel:
            return self._modell
        if self._modell is not None:
            self._modell = self._schluessel = None
            self._frei_vor_dem_laden = True
        if self._frei_vor_dem_laden:
            self._frei_vor_dem_laden = False
            self.freigaben += 1
            gib_grafikspeicher_frei()                       # wirft nie
        modell = laden()
        self._modell, self._schluessel = modell, schluessel
        self.ladungen += 1
        return modell

    def verwirf(self) -> None:
        """Nach einem Fehler im Modellaufruf: nicht behalten, vor dem nächsten Laden
        freigeben."""
        if self._modell is not None:
            self._modell = self._schluessel = None
            self._frei_vor_dem_laden = True

    def gib_frei(self) -> dict | None:
        """Das Ende des Auftrags: loslassen und freigeben — **nur, wenn hier geladen
        wurde.** Ein Auftrag, der nichts geladen hat (fertiges ``modell=`` übergeben, alles
        aus dem Zwischenspeicher, abgelehnt), ruft den Freigabe-Pfad nicht: Für ihn soll
        sich nichts ändern, auch nicht ein ``gc.collect`` mehr."""
        geladen = self.ladungen > 0
        self._modell = self._schluessel = None
        self._frei_vor_dem_laden = False
        if not geladen:
            return None
        self.freigaben += 1
        return gib_grafikspeicher_frei()


#: Der Vorrat des laufenden Auftrags — oder ``None``. Eine Kontextvariable und kein
#: Modulattribut: Der Dienst der Fläche rechnet jeden Lauf in einem eigenen Faden,
#: und ein zweiter Faden soll den Vorrat des ersten nicht sehen.
_VORRAT: contextvars.ContextVar = contextvars.ContextVar("aiimaging_render_vorrat",
                                                         default=None)


@contextlib.contextmanager
def ein_modell_je_auftrag():
    """Innerhalb dieses Blocks lädt :func:`rendere` ein Bildmodell **einmal** und behält es.

    Am Ende des Blocks wird es losgelassen und :func:`gib_grafikspeicher_frei` gerufen —
    **auch nach einer Ausnahme oder einem Abbruch** (``finally``). Ausserhalb eines Blocks
    lädt :func:`rendere` wie bisher bei jedem Aufruf.

    Benutzt von :func:`aiimaging.arbeitsgang.rechne` (eine Variantenreihe ist ein Auftrag)
    und vom Abholer (``abholer.verarbeiter``: alle Kameras und Startwerte einer Bestellung).

    **Verschachtelt** gibt erst der äussere Block frei; der innere bekommt denselben Vorrat.
    Ein Auftrag, der innerhalb eines anderen läuft, ist ein Teil von ihm.

    **Ein übergebenes ``modell=`` geht am Vorrat vorbei.** ``tools/abholen.py`` hält mit
    ``EinmalGeladen`` sein Modell über den ganzen Prozess; daran ändert dieser Block nichts.

    Yields:
        Den :class:`Modellvorrat` — für Proben, die ``ladungen`` zählen wollen.
    """
    offen = _VORRAT.get()
    if offen is not None:
        yield offen
        return
    vorrat = Modellvorrat()
    marke = _VORRAT.set(vorrat)
    try:
        yield vorrat
    finally:
        _VORRAT.reset(marke)
        vorrat.gib_frei()


def rendere(a: RenderAuftrag, *, modell=None, _lader=None,
            schrittzaehler=None, tiefe_invertieren: bool | None = None,
            bildweg: Bildwegschalter | None = None) -> dict:
    """Einen Bildauftrag ausführen — oder begründet ablehnen.

    Args:
        a: Der Auftrag.
        modell: Ein fertiges Modell ``modell(parameter: dict) -> str | dict``. Übergeben
            heisst: nichts wird geladen. **Das ist die Test-Naht** — mit einer Attrappe
            läuft diese Funktion ohne GPU, ohne ``torch`` und ohne ein einziges Gewicht
            vollständig durch. Dieselbe Bauform wie ``_starte`` in ``seams.py``.
        _lader: Ersatz für :func:`lade_modell`, Signatur
            ``(backbone_name, modell_wurzel) -> modell``. Für Tests, die auch das Laden
            beobachten wollen. Unterstrich, weil es eine Naht ist und keine Einstellung.
        schrittzaehler: ``(schritt: int) -> None``, gerufen nach **jedem**
            Diffusionsschritt. **Das ist der einzige belegte Fortschritt, den dieses
            Projekt hat** — er zählt Schritte, die wirklich gerechnet wurden, nicht bloss
            das Weiterleben eines Prozesses (vergleiche den Herzschlag des Blender-Laufs,
            der ausdrücklich ein *Lebens*zeichen ist).
            Kennt die Pipeline ``callback_on_step_end`` nicht, steht das als Hinweis im
            Ergebnis; verdrahtet wird dann nichts. Ein Rückruf, der nie gerufen wird,
            sähe von aussen genauso aus wie ein hängender Lauf.
        tiefe_invertieren: **Messschalter, nur für Messungen** (23.09.2026). ``None``
            (Vorgabe): Das Register entscheidet (``tiefen_polaritaet`` des Backbones).
            ``True``/``False`` überschreiben es; ``parameter['tiefe_invertiert']`` ist
            dann dieser Wert, ``parameter['tiefe_invertiert_ueberschrieben']`` nennt ihn,
            und ein Hinweis sagt, was das Register getan hätte. Anderes als
            ``None``/``True``/``False`` wird **abgelehnt**, nicht gedeutet.
            **Bewusst kein Feld von** :class:`RenderAuftrag`: Dessen Felder sind die
            Bestellung und werden an der Naht des Abholers gezählt
            (``abholer.RENDER_DURCHGEREICHT``/``RENDER_STEHENGEBLIEBEN``); ein
            Messschalter gehört nicht in diese Zählung. Ins Protokoll kommt er trotzdem —
            über den Parametersatz.
        bildweg: **Messschalter, nur für Messungen** (A1802): :class:`Bildwegschalter` mit
            Linienbild und «Haus halten». ``None`` (Vorgabe) oder lauter leere Felder: Der Lauf
            ist der ohne diesen Schalter.

    Returns:
        ``{status, bild_png, seed, backbone, parameter, dauer_s, error, maengel, lizenz,
        hinweise, schritte_gerechnet, geraeteweg}``.

        ``geraeteweg`` sagt, **auf welchem Weg** das Modell lief (``cuda``,
        ``cuda+auslagerung``, ``cuda+schichtauslagerung``, ``cpu``) — siehe
        :func:`_geraeteweg`. Die Angabe wurde seit dem 19.08.2026 gemessen und bis zum
        26.08. nirgends geschrieben.

        ``schritte_gerechnet`` ist die Zahl der **wirklich gerechneten**
        Diffusionsschritte, gezählt am Rückruf der Pipeline. Sie kann von
        ``parameter['schritte']`` abweichen — im Bildbearbeitungsmodus rechnen viele
        Pipelines nur ``schritte × denoise``. ``None`` heisst **ungemessen** (die Pipeline
        kennt keinen Rückruf), nicht null.

        * ``status='ok'`` — ``bild_png`` zeigt auf eine Datei, die es wirklich gibt.
        * ``status='abgelehnt'`` — der Auftrag verletzt den Vertrag (Lizenz,
          Konditionierung, Parameter, fehlende Eingabe). **Es wurde nichts geladen und
          nichts gerechnet.** ``maengel`` nennt alle Gründe.
        * ``status='fehler'`` — es wurde versucht, und es ging schief. ``error`` trägt
          die Meldung.

    Raises:
        RenderError: nur, wenn ``a`` gar kein :class:`RenderAuftrag` ist. Dann gibt es
            keine Parameter, die man in ein Ergebnis schreiben könnte.

    Reihenfolge, und warum sie so ist
    ---------------------------------
    1. Prüfen (:func:`pruefe_auftrag`) — **vor** jedem Ladeversuch. Regel 1 entscheidet,
       bevor 20 GB Gewichte auf die GPU wandern.
    2. Ein liegengebliebenes ``ausgabe_png`` löschen. Diese Lehre hat das Projekt schon
       einmal bezahlt (``seams.py``, Sitzung 05): Ein abgestürzter Lauf meldete sich am
       Bild des Vorlaufs gesund. Die Existenz einer Datei ist kein Beleg für ihren
       Inhalt — also wird abgeräumt statt geprüft.
    3. Modell holen, Modell rufen.
    4. Nachsehen, ob die versprochene Datei wirklich existiert. Ein Modell, das einen
       Pfad zurückgibt, ohne etwas zu schreiben, ist ein Fehlschlag — kein Erfolg mit
       fehlender Datei.
    """
    if not isinstance(a, RenderAuftrag):
        raise RenderError(
            f"rendere() braucht einen RenderAuftrag, bekam {type(a).__name__}. Ohne "
            f"Auftrag gibt es keine Parameter — und ohne Parameter kein Ergebnis, das "
            f"man protokollieren könnte."
        )

    maengel = pruefe_auftrag(a)
    if not (tiefe_invertieren is None or isinstance(tiefe_invertieren, bool)):
        # Ein Mangel und keine Ausnahme: Es gibt einen Auftrag, also gibt es ein Ergebnis.
        # Gedeutet wird nicht — «ja» oder 1 als wahr zu lesen hiesse raten, welche Karte
        # das Modell sehen sollte.
        maengel = list(maengel) + [
            f"tiefe_invertieren muss None, True oder False sein, war "
            f"{tiefe_invertieren!r}."]
        tiefe_invertieren = None

    # Der Eintrag kann fehlen (unbekannter Backbone). Dann trägt das Ergebnis den
    # angefragten Namen und einen Ersatzsatz — besser als gar kein Protokoll.
    try:
        eintrag = backbone.hole(a.backbone)
    except backbone.BackboneError:
        eintrag = None

    if bildweg == Bildwegschalter():
        bildweg = None
    if bildweg is not None:
        maengel = [*maengel, *_pruefe_bildweg(a, bildweg, eintrag)]

    if eintrag is None:
        parameter = {
            "backbone": a.backbone, "modell_id": None, "konditionierung": None,
            "modus": MODUS_IMAGE_EDIT if a.beauty_png else MODUS_TXT2IMG,
            "depth_png": a.depth_png, "beauty_png": a.beauty_png,
            "ausgabe_png": a.ausgabe_png, "prompt": a.prompt,
            "negativ_prompt": a.negativ_prompt, "seed": a.seed, "schritte": a.schritte,
            "controlnet_staerke": a.controlnet_staerke, "denoise": a.denoise,
            "modell_wurzel": a.modell_wurzel,
        }
        return _ergebnis(STATUS_ABGELEHNT, parameter, error="; ".join(maengel),
                         maengel=maengel)

    if eintrag.stillgelegt:
        # Vor dem Laden, wie jeder andere Mangel: kein Ladeversuch für ein Modell, das
        # nicht mehr angeboten wird (backbone.Backbone.stillgelegt).
        maengel = list(maengel) + [
            f"Backbone {eintrag.name!r} ist stillgelegt: {eintrag.stillgelegt}"]

    lizenz = backbone.pruefe_lizenz(eintrag.name)
    parameter = _baue_parameter(a, eintrag, tiefe_invertieren=tiefe_invertieren)
    if isinstance(bildweg, Bildwegschalter):
        parameter["bildweg"] = asdict(bildweg)
    hinweise = _hinweise(a, parameter, lizenz)
    freigabe = backbone.ladefreigabe(eintrag.name)
    if freigabe["forschung"]:
        # Steht am Lauf, nicht nur im Register: Wer ein Bild dieses Laufs findet, soll
        # sehen, dass es nicht verkaufbar ist.
        parameter["nur_forschung"] = True
        hinweise = (freigabe["begruendung"], *hinweise)
    if freigabe["lizenz_offen"]:
        # E128: Die Marke reist mit dem Lauf bis ins Ergebnis (`engine_license_open`), wo
        # der Lizenzwaechter von KosmoOrbit sie liest.
        parameter["lizenz_offen"] = True
        hinweise = (freigabe["begruendung"], *hinweise)

    if maengel:
        # Kein Laden, kein Rechnen, keine GPU. Die Ablehnung ist das Ergebnis.
        return _ergebnis(STATUS_ABGELEHNT, parameter, error="; ".join(maengel),
                         maengel=maengel, lizenz=lizenz, hinweise=hinweise)

    if a.ausgabe_png is not None:
        # Siehe Docstring, Punkt 2: abräumen statt hinterher prüfen.
        Path(a.ausgabe_png).unlink(missing_ok=True)

    if modell is None and _lader is None and a.modell_wurzel is None:
        # Erst hier, und nicht in `pruefe_auftrag`: Wer ein fertiges Modell oder einen
        # eigenen Lader uebergibt, sucht nichts auf der Platte — eine Ablehnung waere
        # dort eine Aussage ueber eine Ablage, die niemand benutzt.
        lage = modellwurzel_lage(eintrag.name)
        if not lage["existiert"]:
            return _ergebnis(
                STATUS_ABGELEHNT, parameter, lizenz=lizenz,
                hinweise=tuple(hinweise) + (lage["grund"],),
                error=lage["grund"], maengel=(lage["grund"],))

    beginn = time.perf_counter()
    # EIN MODELL JE AUFTRAG (07.10.2026, auf-20261001-221): Läuft ein Auftrag
    # (`ein_modell_je_auftrag`), kommt das Modell aus seinem Vorrat. Ausserhalb wird wie
    # bisher je Aufruf geladen. Ein übergebenes `modell` geht am Vorrat vorbei.
    vorrat = _VORRAT.get() if modell is None else None
    aus_dem_vorrat = False
    laden_dauer = [None]           # gesetzt nur, wenn in diesem Aufruf wirklich geladen wird
    try:
        if modell is None:
            lader = _lader or lade_modell

            def laden():
                # Der Zähler geht NUR an den echten Lader. Ein Test-Lader mit fester
                # Signatur soll nicht daran scheitern, dass wir hier ein Argument mehr
                # durchreichen — und ein Test, der den Zähler beobachten will, übergibt
                # ein `modell` und braucht den Lader gar nicht.
                # Ebenso der Bildeingang (auf-20261021-298): Nur der echte Lader kennt ihn,
                # und nur mit Schalter geht er mit — ohne ist der Aufruf der von vorher.
                mehr = {}
                if _lader is None and schrittzaehler is not None:
                    mehr["schrittzaehler"] = schrittzaehler
                if _lader is None and a.bildeingang_staerke is not None:
                    mehr["bildeingang"] = True
                t_laden = time.perf_counter()
                geladen = lader(eintrag.name, a.modell_wurzel, **mehr)
                laden_dauer[0] = time.perf_counter() - t_laden
                return geladen

            if vorrat is None:
                modell = laden()
            else:
                # Der Schrittzähler gehört zum Schlüssel: Er wird beim Laden in das
                # Modell gebunden, und ein Modell mit fremdem Zähler meldete fremde
                # Schritte.
                # Der Bildeingang gehoert dazu: Ein ohne ihn geladenes Modell ist an der
                # kleineren Zahl entschieden worden (auf-20261021-298).
                schluessel = (eintrag.name, a.modell_wurzel, lader, schrittzaehler)
                if a.bildeingang_staerke is not None:
                    schluessel += ("bildeingang",)
                modell = vorrat.hole(schluessel, laden)
                aus_dem_vorrat = True
        antwort = modell(parameter)
    except Exception as fehler:                       # noqa: BLE001 — bewusst breit
        if aus_dem_vorrat:
            # Nicht behalten, was gerade gescheitert ist — siehe `Modellvorrat`.
            vorrat.verwirf()
        # Bewusst jede Ausnahme: Was ein fremdes Modell wirft, ist nicht vorhersagbar
        # (CUDA-OOM, kaputte Gewichte, ein Fehler in unserem eigenen Adapter). Ein
        # Stapelabbruch mitten in einer Serie kostet die ganze Serie; ein
        # 'status=fehler' mit Meldung kostet einen Auftrag und bleibt protokolliert.
        #
        # GRAFIKSPEICHER (B161/B1, 24.09.2026): Der Satz steht VOR der Ausnahme, und der
        # Zwischenspeicher von torch wird geleert — sonst hält der gescheiterte Versuch
        # den Speicher fest, den der nächste Auftrag braucht.
        text = f"{type(fehler).__name__}: {fehler}"
        if "OutOfMemoryError" in text or "out of memory" in text.lower():
            _leere_grafikspeicher()
            text = ("Grafikspeicher reichte nicht (Weg "
                    f"{getattr(modell, 'geraet', None) or 'unbekannt'}) — " + text)
        return _ergebnis(
            STATUS_FEHLER, parameter, dauer_s=time.perf_counter() - beginn,
            error=text, lizenz=lizenz, hinweise=hinweise,
            # Gerade hier: Ein Fehlschlag SAGT erst etwas, wenn dabeisteht, auf welchem
            # Weg er passiert ist. `modell` kann noch None sein, wenn schon das Laden
            # scheiterte — dann steht das da, und nicht nichts.
            geraeteweg=_geraeteweg(modell),
            # A0062d (H4): Die Ladezeit ist gemessen, auch wenn danach etwas warf.
            laden_s=laden_dauer[0],
        )
    dauer = time.perf_counter() - beginn
    geraeteweg = _geraeteweg(modell)

    if isinstance(antwort, dict):
        bild_png = antwort.get("bild_png")
        # Was der Adapter beim Aufruf bemerkt hat, gehört ins Protokoll und nicht in die
        # Konsole: erst hier ist bekannt, welche Argumente die geladene Pipeline wirklich
        # genommen hat. Ein wirkungsloser Parameter, der nur im Auftrag steht und nirgends
        # ankommt, ist genau die stillschweigende Unwirksamkeit, die `_hinweise` verhindert.
        # DIE ABWEICHUNG STEHT VORNE UND NICHT UNTER FUENFZEHN ANDEREN.
        #
        # Die HomeStation hat es am 21.09.2026 aus der Praxis gemeldet
        # (`auf-20260921-130`): In `auf-20260919-123` stand die entscheidende Auskunft
        # woertlich da — als Hinweis unter vier anderen, und darum ueberlesen. Wer
        # Hinweise ueberfliegt, sieht den einen nicht, der den Lauf entwertet.
        eigene = tuple(antwort.get("hinweise") or ())
        vorn = tuple(h for h in eigene if h.startswith("BESTELLT WAR"))
        hinweise = vorn + tuple(hinweise) + tuple(h for h in eigene if h not in vorn)
        gerechnet = antwort.get("schritte_gerechnet")
        parameter["fuehrung_regler_angekommen"] = antwort.get("fuehrung_regler_angekommen")
        parameter["fuehrung_angewandt"] = antwort.get("fuehrung_angewandt")
        # A0062c: ob `strength` (denoise) bei der Pipeline ankam — None: nicht gemeldet/bestellt.
        parameter["strength_genommen"] = antwort.get("strength_genommen")
        if "umriss_halten_png" in parameter:
            # Nur mit Schalter (Strang Treue): ob und wie oft der Hintergrund gehalten wurde.
            # None heisst: die Naht hat es nicht gemeldet (Attrappe, fremdes Modell).
            parameter["umriss_halten_schritte"] = antwort.get("umriss_halten_schritte")
        if "bildweg" in parameter:
            # A1802: was die Messschalter taten. Fehlt es, hat das Modell sie nicht gemeldet.
            parameter["bildweg"] = {**parameter["bildweg"], **(antwort.get("bildweg") or {})}
        modus_bestellt = antwort.get("modus_bestellt")
        modus_gerechnet = antwort.get("modus_gerechnet")
    else:
        bild_png = antwort
        gerechnet = None
        modus_bestellt = None
        modus_gerechnet = None
    if parameter.get("nur_forschung") and modus_gerechnet != parameter["modus"]:
        # A0062b (Mangel 1 der Gegenlese): Ein Forschungsmodell rechnet nur vom Beauty-Render. Hat
        # die Pipeline das Bild verworfen (`image` nicht genommen → 'txt2img'), oder meldet die
        # Naht gar keinen Modus, ist der Lauf kein Lauf vom Render — kein Bild wird geliefert.
        return _ergebnis(
            STATUS_FEHLER, parameter, dauer_s=dauer, lizenz=lizenz, hinweise=hinweise,
            geraeteweg=geraeteweg, modus_bestellt=modus_bestellt,
            modus_gerechnet=modus_gerechnet,
            schritte_gerechnet=gerechnet, laden_s=laden_dauer[0],          # A0062d (H4)
            error=(f"{SATZ_FORSCHUNG_NUR_VOM_RENDER}: bestellt war {parameter['modus']!r}, "
                   f"gerechnet wurde {modus_gerechnet!r} — der Beauty-Render ist nicht als "
                   f"Ausgangsbild angekommen. Ein Forschungsmodell liefert dann kein Bild."))
    if parameter.get("nur_forschung") and parameter["modus"] == MODUS_IMAGE_EDIT \
            and parameter.get("strength_genommen") is not True:
        # A0062c (Gegenlese A0062b, Mangel 2): Die Grenze denoise ≤ 0,8 wirkt nur, wenn `strength`
        # ankommt. Verwirft die Pipeline es, rechnet der Lauf alle Schritte ab reinem Rauschen,
        # der Beauty-Render ist nur Referenz — kein Rest im Start (Steuerungs-Entscheid b).
        return _ergebnis(
            STATUS_FEHLER, parameter, dauer_s=dauer, lizenz=lizenz, hinweise=hinweise,
            geraeteweg=geraeteweg, modus_bestellt=modus_bestellt,
            modus_gerechnet=modus_gerechnet,
            schritte_gerechnet=gerechnet, laden_s=laden_dauer[0],          # A0062d (H4)
            error=(f"{SATZ_FORSCHUNG_NUR_VOM_RENDER}: 'strength' (denoise {parameter['denoise']!r}) "
                   f"ist bei der Pipeline nicht angekommen (gemeldet: "
                   f"{parameter.get('strength_genommen')!r}) — der Lauf rechnete ab reinem "
                   f"Rauschen, der Beauty-Render war nur Referenz. Ein Forschungsmodell liefert "
                   f"dann kein Bild."))
    if not isinstance(bild_png, str) or not bild_png.strip():
        return _ergebnis(
            STATUS_FEHLER, parameter, dauer_s=dauer, lizenz=lizenz, hinweise=hinweise,
            geraeteweg=geraeteweg,
            schritte_gerechnet=gerechnet, laden_s=laden_dauer[0],          # A0062d (H4)
            error=(f"Das Modell lieferte keinen Bildpfad, sondern {antwort!r}. Der "
                   f"Vertrag der Naht ist: ein Pfad, oder ein Wörterbuch mit 'bild_png'."),
        )
    if not Path(bild_png).is_file():
        return _ergebnis(
            STATUS_FEHLER, parameter, dauer_s=dauer, lizenz=lizenz, hinweise=hinweise,
            geraeteweg=geraeteweg,
            schritte_gerechnet=gerechnet, laden_s=laden_dauer[0],          # A0062d (H4)
            error=(f"Das Modell meldete {bild_png!r}, dort liegt aber keine Datei. Ein "
                   f"gemeldeter Pfad ist kein Bild — deshalb wird nachgesehen."),
        )

    engstelle = engstelle_vom_render(a.beauty_png, parameter["modus"], modus_gerechnet)
    if engstelle is not None:
        # A0065 · DIE EINE ENGSTELLE (Owner-Entscheid 31.10.2026 «Immer vom Render»). Bis A0051c
        # stand hier nur der Fall «bild_und_tiefe bestellt, ein anderer Text gemeldet»; ein
        # image_edit, dessen Bild nicht ankam, und ein Lauf ohne gemeldeten Modus wurden geliefert
        # (G-A0051 R4, Mangel 2a/2b). Seither: kein Bildpfad im Ergebnis, die Datei bleibt ungenannt.
        return _ergebnis(
            STATUS_FEHLER, parameter, dauer_s=dauer, lizenz=lizenz, hinweise=hinweise,
            geraeteweg=geraeteweg, modus_bestellt=modus_bestellt,
            modus_gerechnet=modus_gerechnet, error=engstelle,
            schritte_gerechnet=gerechnet, laden_s=laden_dauer[0])          # A0062d (H4)
    return _ergebnis(STATUS_OK, parameter, bild_png=bild_png, dauer_s=dauer,
                     lizenz=lizenz, hinweise=hinweise, schritte_gerechnet=gerechnet,
                     geraeteweg=geraeteweg, modus_bestellt=modus_bestellt,
                     modus_gerechnet=modus_gerechnet, laden_s=laden_dauer[0])


__all__ = [
    "MAX_SCHRITTE", "MAX_SEED", "MODI_VOM_RENDER", "engstelle_vom_render",
    "masstreue_satz_ohne_beauty", "masstreue_satz_engstelle", "MODUS_BILD_UND_TIEFE", "MODUS_IMAGE_EDIT", "MODUS_TIEFE_ALS_BILD", "MODUS_TXT2IMG",
    "STATUSSE", "STATUS_ABGELEHNT", "STATUS_FEHLER", "STATUS_OK",
    "VORGABE_BACKBONE", "RenderAuftrag", "RenderError",
    "Bildwegschalter", "haus_gehalten_bis",
    "BILDMODELL_GELADEN_AB_MIB", "gib_grafikspeicher_frei", "grafikspeicher_des_prozesses",
    "Modellvorrat", "ein_modell_je_auftrag",
    "BILDEINGANG_RESERVE_MIB", "QUELLE_BILDEINGANG", "bildeingang_bedarf",
    "bildeingang_schritte", "pruefe_bildeingang_karte", "schrittsatz",
    "eigener_grafikspeicher_mib", "CUDA_KONTEXT_MIB", "ABWEIS_BILDEINGANG",
    "bildeingang_abweisung_in",
    "ALTWURZEL_HOMESTATION", "EINHEIT_ABHOLER", "HERKUNFT_ABHOLER", "HERKUNFT_ALTWURZEL",
    "HERKUNFT_ANWENDUNGSDATEN", "abholer_einheit_pfad", "modellwurzel_der_einheit",
    "HERKUNFT_UMGEBUNG", "UMGEBUNG_MODELLE", "VORGABE_MODELLWURZEL",
    "anwendungsdaten_wurzel", "fuehrung_angewandt", "lade_modell", "modellwurzel",
    "modellwurzel_lage", "pipeline_lage", "pruefe_auftrag", "rendere", "schreibprobe", "standard_modell_wurzel", "wurzel_fuer",
]
