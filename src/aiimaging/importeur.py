"""Schritt 1 — **das 3D-Modell kommt herein.** Ein Aufruf, beliebig viele Formate.

Der Auftrag, und warum er der erste ist
---------------------------------------
Diese Software soll eine Architektin herunterladen, ihr Modell hineinziehen und ein Bild
bekommen. Der erste Schritt ist damit nicht das Rendern, sondern der **Import** — und er
entscheidet, ob es überhaupt einen zweiten gibt.

Stand bis zum 21.09.2026: Das Projekt kannte **drei** Formate — ``glb``, ``gltf``,
``ifc``. Alles andere lief gegen eine Absage mit einem Rat, zum Beispiel: *«Blender liest
FBX und schreibt glTF: Datei → Exportieren → glTF 2.0.»*

Der Rat ist sachlich richtig, und er ist eine Zumutung. Er verlangt von jemandem, der
Bilder machen will, dass er zuerst ein Programm installiert und bedient, **das diese
Software selbst schon aufruft** — Blender steht seit August als Subprozess hinter der
Multipass-Stufe.

    *Ein Werkzeug, das den Weg kennt und ihn dem Benutzer aufträgt, hat die Arbeit nicht
    getan, sondern verteilt.*

Die vier Wege, und warum es nicht einer ist
-------------------------------------------
======================  ================================================================
:data:`WEG_DURCHGEREICHT`  ``glb``/``gltf`` — das Zielformat selbst. Es wird **nicht**
                           durch Blender geschickt, obwohl Blender es lesen könnte: Jede
                           Umwandlung kann etwas verlieren, und eine Umwandlung ohne
                           Zweck kann nur verlieren.
:data:`WEG_IFC`            ``ifc`` — über :func:`aiimaging.seams.ifc_zu_glb` und das
                           ``.venv-ifc``. IfcOpenShell ist LGPL und bleibt hinter seiner
                           eigenen Prozessgrenze (Regel 1).
:data:`WEG_3DM`            ``3dm`` — über einen eigenen Leser (rhino3dm, MIT) in
                           seinem eigenen Python (A1209). Der Kern lädt ihn nie.
:data:`WEG_BLENDER`        alles Übrige — ``obj``, ``fbx``, ``dae``, ``stl``, ``ply``,
                           ``usd``, ``abc``, ``x3d``. Über
                           ``blender --background --python`` (Regel 2).
======================  ================================================================

**IFC geht nicht über Blender, obwohl Blender IFC lesen kann.** Der Weg dorthin hiesse
BlenderBIM, und BlenderBIM ist GPL — als Add-on im Produktprozess wäre das genau die
Verbindung, die Regel 2 ausschliesst. Der eigene IFC-Weg ist darum kein Umweg, sondern
die Bedingung dafür, dass diese Software permissiv bleiben darf.

Was dieses Modul ausdrücklich NICHT tut
---------------------------------------
* **Es repariert nichts.** Falsche Einheit, gekippte Achse, Modell im Nullpunkt-Abseits:
  gemeldet, nicht behoben. *Ein stillschweigend behobener Fehler wandert unbemerkt durch
  die ganze Kette und taucht am Ende als unerklärliche Zahl wieder auf.*
* **Es prüft die Umwandlung nicht von selbst.** Ob aus den Dreiecken das Gebäude wurde,
  das in der Datei stand, kann niemand wissen, der die Wahrheit nicht kennt. Wer sie
  kennt, übergibt sie als ``erwartung`` — dann läuft
  :func:`aiimaging.konversionstreue.pruefe_konversion` mit, und das Ergebnis steht im
  Bericht. Ohne ``erwartung`` steht dort ``treue: None``, und ``None`` heisst hier
  **nicht geprüft**, nicht «in Ordnung».
* **Es entscheidet nicht über die Hochachse.** Es reicht weiter, was
  :mod:`aiimaging.einlass` darüber sagt, samt der Angabe, ob sie feststeht.

Regel 4: Alles hier ist aus reinem Python aufrufbar, ohne Oberfläche.
"""
from __future__ import annotations

import errno
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from aiimaging import einlass, herkunft, konversionstreue, seams

__all__ = [
    "FASSUNGSABHAENGIG", "FORMATE_BLENDER", "ImporteurError", "NEU_AUSGEBEN", "WEGE", "WEG_BLENDER", "WEG_DURCHGEREICHT",
    "WEG_3DM", "WEG_IFC", "finde_3dm_python", "importiere", "kann_importieren", "satz_zum_fehlschlag", "weg_fuer_endung",
]


class ImporteurError(ValueError):
    """Der Import **selbst** ist gescheitert — nicht die Datei.

    Derselbe Unterschied wie bei :class:`aiimaging.einlass.EinlassError`: Eine
    unbrauchbare Datei ist ein *Befund* und kommt als Bericht mit ``status: "abgelehnt"``
    zurück. Ein fehlendes Blender, ein unlesbares Verzeichnis, ein abgestürzter
    Subprozess sind *Fehler des Werkzeugs* und fliegen.

    Wer beides zusammenwirft, kann später nicht mehr unterscheiden, ob die Datei schlecht
    war oder die Einrichtung.
    """


#: Das Zielformat kommt unverändert durch.
WEG_DURCHGEREICHT = "durchgereicht"
#: Über das ``.venv-ifc`` und IfcOpenShell.
WEG_IFC = "ifc"
#: Über einen Blender-Subprozess.
WEG_BLENDER = "blender"
#: Über den Rhino-Leser in seinem eigenen Python (:func:`_leser_3dm`).
WEG_3DM = "3dm"

#: Endung → Anzeigename, für alles, was über Blender hereinkommt.
#:
#: **Gleichlautend mit** ``runners/blender_import_runner.IMPORTEURE``, und das ist eine
#: bewusste Doppelung: Der Runner darf aus dem Produkt nicht importiert werden (er braucht
#: ``bpy``), also kann diese Seite seine Tabelle nicht lesen. ``tests/test_importeur.py``
#: hält die beiden deckungsgleich — *eine Doppelung ohne Wächter wird zur Abweichung.*
FORMATE_BLENDER: dict[str, str] = {
    ".obj": "Wavefront OBJ",
    ".fbx": "Autodesk FBX",
    ".dae": "Collada",
    ".stl": "STL",
    ".ply": "Stanford PLY",
    ".usd": "USD",
    ".usdc": "USD (binär)",
    ".usda": "USD (Text)",
    ".abc": "Alembic",
    ".x3d": "X3D",
}

#: Formate, die **nicht jede Blender-Fassung** liest — gemessen, nicht vermutet.
#:
#: ``auf-20260921-126`` (HomeStation, 21.09.2026, **Blender 5.2.1 LTS**): Collada und X3D
#: sind dort **ganz entfernt**, nicht umbenannt — und zwar in beide Richtungen, Import wie
#: Export. Auf Blender 4.2 gibt es beide.
#:
#: **Warum sie trotzdem in der Tabelle bleiben.** Eine ganze Fassungsreihe kann sie, und
#: wer sie hat, soll sie benutzen können. Was **nicht** bleibt, ist die Zusage: Der
#: Einlass sagt seither *«sofern die vorhandene Blender-Fassung es noch liest»* statt
#: *«wird umgewandelt»*, und der Runner nennt beim Fehlschlag die Fassung, die ihn
#: verursacht.
#:
#:     *Ein Versprechen, das von einer fremden Fassung abhängt, ist ohne diesen Zusatz
#:     keine Zusage, sondern eine Wette.*
#:
#: Die sechs übrigen sind an derselben Messung belegt: Rundreise über alle sechs, Hüllbox
#: **auf den Millimeter**, Dreieckszahl exakt.
FASSUNGSABHAENGIG: dict[str, str] = {
    ".dae": "In Blender 5.2 ist Collada entfernt; Blender 4.2 liest es.",
    ".x3d": "In Blender 5.2 ist X3D entfernt; Blender 4.2 liest es.",
}

#: Endung → Weg. Die einzige Stelle, an der entschieden wird, wohin eine Datei geht.
WEGE: dict[str, str] = {
    ".glb": WEG_DURCHGEREICHT,
    ".gltf": WEG_DURCHGEREICHT,
    ".ifc": WEG_IFC,
    ".3dm": WEG_3DM,
    **{endung: WEG_BLENDER for endung in FORMATE_BLENDER},
}

#: Wie lange ein Blender-Import höchstens dauern darf.
#:
#: **GESETZT, nicht gemessen** — und das steht hier, weil es sonst niemand wüsste. Der
#: Wert ist derselbe wie bei den IFC-Läufen (300 s), aus demselben Grund: Ein Import
#: schreibt seinen Bericht erst am Ende, es wächst währenddessen nichts nachweislich, und
#: die Gesamtfrist ist darum der einzige Riegel. Auf einer langsamen Maschine ist der Weg
#: ``AIIMAGING_ZEITFAKTOR``, nicht ``None``.
GESAMTFRIST_BLENDER_S = 300


def weg_fuer_endung(endung: str) -> str | None:
    """Welcher Weg gilt für diese Endung — oder ``None``, wenn wir sie nicht können.

    ``None`` heisst **nicht** «kaputte Datei». Es heisst, dass dieses Projekt für dieses
    Format keinen Weg hat, und das ist eine Aussage über uns, nicht über die Datei.
    """
    return WEGE.get(str(endung).lower())


def kann_importieren(endung: str) -> bool:
    """Gibt es für diese Endung einen Weg? Die kurze Form von :func:`weg_fuer_endung`."""
    return weg_fuer_endung(endung) is not None


def _ablehnung(befund: dict, quelle: Path, grund: str, naechster_schritt: str) -> dict:
    """Ein Bericht, der sagt: nein — **und wie es doch gehen könnte.**

    *Eine Absage ohne Ausweg ist eine halbe Auskunft.* Jede Ablehnung hier trägt darum
    ``naechster_schritt``, und der ist ein Satz in der Sprache dessen, der die Datei hat,
    nicht in der des Programms.
    """
    return {
        "status": "abgelehnt",
        "glb_path": None,
        "weg": None,
        "quelle": quelle.name,
        "format": befund.get("format") if befund else None,
        "grund": grund,
        "naechster_schritt": naechster_schritt,
        "hochachse": befund.get("hochachse") if befund else None,
        "hochachse_steht_fest": befund.get("hochachse_steht_fest") if befund else None,
        "treue": None,
        "hinweise": list(befund.get("hinweise") or []) if befund else [],
        "bericht": None,
        "error": None,
    }


def _erfolg(*, glb: Path, weg: str, quelle: Path, befund: dict | None,
            bericht: dict, hinweise: list[str], treue: dict | None) -> dict:
    return {
        "status": "ok",
        "glb_path": str(glb),
        "weg": weg,
        "quelle": quelle.name,
        "format": (befund or {}).get("format"),
        "grund": None,
        "naechster_schritt": None,
        "hochachse": (befund or {}).get("hochachse"),
        "hochachse_steht_fest": (befund or {}).get("hochachse_steht_fest"),
        # NICHT GEPRUEFT IST NICHT IN ORDNUNG. Ohne `erwartung` weiss niemand, ob aus der
        # Datei das wurde, was darin stand — und `None` sagt genau das. Ein `True` an
        # dieser Stelle waere die teuerste Luege des ganzen Moduls: Sie wuerde eine
        # verdrehte Geometrie durch die ganze Kette tragen und am Ende als schlechte
        # Bildqualitaet erscheinen.
        "treue": treue,
        "hinweise": hinweise,
        "bericht": bericht,
        "error": None,
    }


def _sichte(quelle: Path) -> dict | None:
    """Der Sichtgang, und ein gescheiterter Sichtgang hält hier nichts auf.

    Anders als bei :func:`aiimaging.seams.ifc_zu_glb` **darf** hier abgewiesen werden:
    Das ist ein neuer Weg und kein laufender, und ein Tor, das nichts sperrt, was gestern
    lief, kostet niemanden etwas. Kommt der Sichtgang selbst nicht durch (Rechte,
    Netzlaufwerk), gilt weiter die Endung — *ein Wächter, der den Betrieb anhält, weil er
    selbst nicht laufen kann, ist schlimmer als keiner.*
    """
    try:
        return einlass.sichte(quelle)
    except einlass.EinlassError:
        return None


def _blender_import(quelle: Path, ziel: Path, *, timeout: float, starte) -> dict:
    """Der Subprozess-Aufruf. Wirft :class:`ImporteurError`, wenn das Werkzeug fehlt."""
    blender = seams.finde_blender()
    runner = Path(seams.__file__).parent / "runners" / "blender_import_runner.py"
    bericht_datei = ziel.parent / f"{ziel.stem}_import.json"
    ziel.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as buehne:
        # A1524: Blender bekommt nur, was im Ordner bleibt; das Übrige erfährt es gar nicht.
        bereit = einlass.bereite_vor(quelle, buehne)
        cmd = [blender, "--background", "--factory-startup", "--python", str(runner), "--",
               "--quelle", str(bereit["datei"]), "--glb", str(ziel), "--report", str(bericht_datei)]
        if bereit["datei"] != quelle:
            cmd += ["--ordner", str(quelle.parent)]
        if bereit["ohne_material"]:
            cmd.append("--ohne-material")                   # A1492: die Farben bleiben weg
        ergebnis = starte(cmd, int(timeout))

    # DER BERICHT ZUERST, DER RUECKGABEWERT DANACH — und die Reihenfolge ist ein Entscheid.
    #
    # Blender gibt auf manchen Maschinen auch bei gelungenem Lauf einen Code ungleich null
    # zurueck (Treiberwarnungen beim Beenden). Wer zuerst den Code liest, wirft einen
    # gelungenen Import weg. Wer zuerst den Bericht liest, hat die Auskunft aus erster
    # Hand — und faellt nur dann auf den Code zurueck, wenn gar kein Bericht da ist.
    if bericht_datei.exists():
        try:
            bericht = json.loads(bericht_datei.read_text(encoding="utf-8"))
        except (OSError, ValueError) as fehler:
            raise ImporteurError(
                f"Der Import-Bericht liess sich nicht lesen ({fehler}). Das ist ein "
                f"Fehler der Einrichtung, nicht der Datei.") from fehler
        if bericht.get("status") in ("ok", "abgelehnt"):
            bericht["warnungen"] = [*(bericht.get("warnungen") or ()), *einlass.satz_bilder(
                bereit["weg"] + (bericht.get("bilder_weg") or 0),
                bereit["fehlen"] + (bericht.get("bilder_fehlen") or 0)), *einlass.satz_fehlende_namen(
                [*bereit.get("namen", ()), *(bericht.get("bilder_fehlen_namen") or ())]),
                *einlass.satz_gleiche_bilder([*bereit.get("gleich", ()), *(bericht.get("bilder_gleich_namen") or ())]),
                *einlass.satz_zuviel(bereit.get("zuviel") or bericht.get("bilder_zuviel"))]
            return bericht
        raise ImporteurError(
            f"Blender konnte {quelle.name} nicht lesen: {bericht.get('error')}")

    hinweis = (ergebnis.stderr or ergebnis.stdout or "").strip()
    raise ImporteurError(
        f"Der Blender-Lauf hat keinen Bericht geschrieben (Rückgabewert "
        f"{ergebnis.returncode}). {hinweis[:400]}")


# ======================================================================================
# RHINO (.3dm) — A1209 «3DM öffnet»
# ======================================================================================
#
# rhino3dm (MIT, Hersteller von Rhino) liest die Datei. Lizenz und Fassung stehen in
# ``docs/LIZENZPRUEFUNG_3DM_2026-12.md``. Der Leser hat sein eigenes Python und ist nie eine
# Abhängigkeit der Visbox; was er liest, prüft und rechnet :func:`_leser_3dm`.

#: Die geprüfte Fassung. Eine andere ist eine neue Lizenzprüfung.
LESER_3DM_FASSUNG = "9.2.0"

#: Der Exportweg aus A1208 bis zur Einheit. Was dort zur Hochachse folgt, richtet sich an
#: Aufrufer in Python und gehört nicht in einen Satz auf der Oberfläche.
_EXPORT_3DM = einlass.EXPORTWEG_RHINO.partition(" Die Achse")[0]

#: Lädt :func:`_leser_3dm` aus dem Quelltext dieses Moduls, ohne das Modul zu laden, und
#: ruft sie auf. Volle Platte und fehlende Rechte melden sich über den Rückgabewert.
_START_3DM = """
import ast, sys
with open(sys.argv[1], encoding="utf-8") as datei:
    baum = ast.parse(datei.read())
baum.body = [k for k in baum.body if getattr(k, "name", "") == "_leser_3dm"]
raum = {}
exec(compile(baum, "leser_3dm", "exec"), raum)
try:
    raum["_leser_3dm"](*sys.argv[3:6], int(sys.argv[2]))
except MemoryError:
    with open(sys.argv[5], "w", encoding="utf-8") as datei:
        datei.write('{"status": "fehler", "fall": "speicher"}')
except OSError as fehler:
    if fehler.errno in (13, 28, 30):
        sys.exit(fehler.errno)
    raise
"""

#: Fall im Bericht des Lesers → was mit der Datei ist, und was vor dem Exportweg hilft.
_ABSAGEN_3DM: dict[str, tuple[str, str]] = {
    "unlesbar": ("Diese Rhino-Datei ist beschädigt, unvollständig kopiert oder aus einer neueren "
                 "Rhino-Fassung, als der Leser kennt.",
                 "Die Datei in Rhino öffnen und mit «Speichern unter» als Rhino 8 neu ablegen. "),
    "leer": ("In dieser Rhino-Datei steht kein einziges Objekt.",
             "In Rhino nachsehen, ob die richtige Datei gewählt ist. "),
    "nur_linien": ("In dieser Rhino-Datei stehen nur Linien, Punkte oder Texte und keine einzige Fläche.",
                   "In Rhino Flächen oder Körper bauen oder die richtige Datei wählen. "),
    "ausgeblendet": ("In dieser Rhino-Datei ist alles ausgeblendet: Jeder Körper liegt auf einer "
                     "ausgeschalteten Ebene oder ist versteckt.",
                     "In Rhino die gewünschten Ebenen einschalten und speichern. "),
    "block_leer": ("Diese Rhino-Datei besteht nur aus Blöcken, deren Inhalt in anderen Dateien liegt.",
                   "In Rhino im Blockmanager die verknüpften Blöcke einbetten und speichern. "),
    "nicht_lesbar": ("Die Objekte in dieser Rhino-Datei liessen sich nicht lesen.",
                     "Die Datei in Rhino öffnen, mit «Prüfen» ansehen und neu speichern. "),
    "ohne_netz": ("Die Flächen in dieser Rhino-Datei haben kein gespeichertes Netz und liessen sich auch "
                  "hier nicht vernetzen.",
                  "In Rhino die Ansicht auf Schattiert stellen und ohne «Klein speichern» neu speichern. "),
}


def _absage_3dm(bericht: dict) -> tuple[str, str]:
    grund, hilfe = _ABSAGEN_3DM[bericht["fall"]]
    return grund, f"{hilfe}Oder die Datei ausgeben: {_EXPORT_3DM}"


def _fehlschlag_3dm(was: str, hilfe: str = "") -> ImporteurError:
    """Der ganze Satz als Ausnahme: jeder Weg zeigt denselben, keiner muss ihn übersetzen."""
    return ImporteurError(f"{was} Nächster Schritt: {hilfe}die Datei ausgeben und so laden. {_EXPORT_3DM}")


def _leser_fehlt() -> ImporteurError:
    from aiimaging import start  # noqa: PLC0415 — nur hier gebraucht

    papier = "HINWEIS-LIZENZEN.txt im Abschnitt «Rhino-Leser»"
    if os.environ.get("AIIMAGING_3DM_PYTHON"):   # sie geht vor: Holen allein änderte nichts
        schritt = ("im Terminal «visbox --selbsttest» eingeben. Eine eigene Einstellung nennt einen Ort ohne Leser; der "
                   f"Selbsttest sagt, was zu ändern ist (mehr dazu in {papier}).")
    elif start._bausteine_holbar():
        schritt = (f"im Terminal «{start.BEFEHL_BAUSTEINE}» eingeben. Der Befehl zeigt Quelle, Grösse und Lizenz, fragt "
                   f"und holt ihn; danach die Datei noch einmal laden (mehr dazu in {papier}).")
    else:
        schritt = f"ihn einrichten, wie es in {papier} steht, und noch einmal laden."
    # Der Knoten zeigt vier Zeilen: Der Befehl steht darum vor allen Einzelheiten.
    return ImporteurError(
        f"Zum direkten Öffnen fehlt der Rhino-Leser. Nächster Schritt: {schritt} Es ist ein kleiner freier Zusatz "
        f"(rhino3dm {LESER_3DM_FASSUNG}, Bezugsort pypi.org). Ohne ihn geht es über die Ausgabe: {_EXPORT_3DM}")


def _hilfe_leser(einstellung: str) -> str:
    """Der Befehl, der bei einem unbrauchbaren Leser hilft (A1390). Eine eigene Einstellung geht vor, Holen allein änderte
    dann nichts; ihren Namen nennt der Selbsttest, und die laufende Visbox kennt nur die alte Angabe."""
    from aiimaging import start  # noqa: PLC0415 — nur hier gebraucht

    if os.environ.get("AIIMAGING_3DM_PYTHON"):
        return (f"im Terminal «visbox --selbsttest» eingeben; {einstellung}. Danach Visbox neu starten und die Datei noch "
                "einmal laden, oder ")
    holen = (f"im Terminal «{start.BEFEHL_BAUSTEINE}» eingeben" if start._bausteine_holbar() else
             "ihn neu einrichten, wie es in HINWEIS-LIZENZEN.txt im Abschnitt «Rhino-Leser» steht,")
    return f"{holen} und die Datei noch einmal laden, oder "


def _leser_startet_nicht() -> ImporteurError:
    """Am Ort des Lesers liegt kein lauffähiges Python (A1390)."""
    grund = ": Eine eigene Einstellung nennt einen falschen Ort" if os.environ.get("AIIMAGING_3DM_PYTHON") else ""
    return _fehlschlag_3dm(f"Der Rhino-Leser startet nicht{grund}.",
                           _hilfe_leser("er sagt, welche Angabe zu berichtigen oder zu entfernen ist"))


def finde_3dm_python() -> str:
    """Das Python des 3DM-Lesers: Einstellung, dann der Ordner der Bausteine, dann das Projekt.

    **Kein Rückfall auf ``sys.executable``**, wie bei :func:`aiimaging.seams.finde_ifc_python`:
    Der Leser gehört nicht in den Prozess der Visbox.
    """
    if (env := os.environ.get("AIIMAGING_3DM_PYTHON")):
        return env
    from aiimaging import bausteine  # noqa: PLC0415 — nur hier gebraucht

    ordner = bausteine.datenordner() / "visbox" / "bausteine"
    if not (ordner / "3dm-venv").exists():   # ein abgebrochener Wechsel lässt den fertigen Leser daneben liegen (A1390)
        if satz := bausteine.rhino_aufraeumen(ordner):
            print(satz, file=sys.stderr, flush=True)
    for kandidat in (ordner / "3dm-venv" / "bin" / "python",
                     Path(__file__).resolve().parents[2] / ".venv-3dm" / "bin" / "python"):
        if kandidat.exists():
            return str(kandidat)
    raise _leser_fehlt()


def _speichergrenze_3dm() -> int | None:
    """Wie viele Byte der Leser belegen darf: die Hälfte dessen, was beim Start frei ist.

    Wenige KB können beim Lesen Gigabyte ergeben. Ohne Grenze träfe das den ganzen Rechner und,
    läuft die Visbox als Dienst, auch sie selbst. ``None``, wo es ``/proc`` nicht gibt.
    """
    try:
        for zeile in Path("/proc/meminfo").read_text(encoding="ascii").splitlines():
            if zeile.startswith("MemAvailable:"):
                return int(zeile.split()[1]) * 1024 // 2
    except (OSError, ValueError, IndexError):
        pass
    return None


def _rhino_import(quelle: Path, ziel: Path, *, timeout: float, starte) -> dict:
    """Der Subprozess-Aufruf. Der Bericht hat ``status`` «ok» oder «abgelehnt» mit bekanntem
    ``fall``; alles andere fliegt als :class:`ImporteurError` mit fertigem Satz."""
    python = finde_3dm_python()
    try:
        with quelle.open("rb"):
            pass                                # sonst hiesse «keine Rechte» im Leser «beschädigt»
    except OSError as fehler:
        raise _fehlschlag_3dm("Visbox darf diese Rhino-Datei nicht öffnen.", "die Rechte der Datei prüfen "
                              "und noch einmal laden, oder ") from fehler
    bericht_datei = ziel.parent / f"{ziel.stem}_import.json"
    ziel.parent.mkdir(parents=True, exist_ok=True)
    bericht_datei.unlink(missing_ok=True)       # sonst gälte der Bericht eines früheren Laufs
    try:
        ergebnis = starte([python, "-I", "-c", _START_3DM, __file__, str(_speichergrenze_3dm() or 0), str(quelle),
                           str(ziel), str(bericht_datei)], int(timeout))
    except subprocess.TimeoutExpired as fehler:
        raise _fehlschlag_3dm("Das Lesen dieser Rhino-Datei hat das Zeitlimit überschritten und wurde "
                              "abgebrochen.", "ein kleineres Modell speichern, zum Beispiel ohne "
                              "Möblierung, oder ") from fehler
    except OSError as fehler:
        raise _leser_startet_nicht() from fehler
    finally:
        Path(f"{ziel}.teil").unlink(missing_ok=True)    # ein abgebrochener Lauf lässt nichts liegen
    platte = {errno.ENOSPC: "Der Speicherplatz ist voll", errno.EACCES: "Visbox hat dort keine Rechte",
              errno.EROFS: "Visbox darf dort nicht schreiben"}.get(ergebnis.returncode)
    if platte:
        raise _fehlschlag_3dm(f"Das Modell liess sich nicht ablegen: {platte}.",
                              "Platz und Rechte des Projektordners prüfen und noch einmal laden, oder ")
    try:
        bericht = json.loads(bericht_datei.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        bericht = None
    bericht = bericht if isinstance(bericht, dict) else {}
    fall = bericht.get("fall")
    if bericht.get("status") == "ok" and bericht.get("glb_path") == str(ziel) and ziel.is_file():
        return bericht
    if bericht.get("status") == "abgelehnt" and fall in _ABSAGEN_3DM:
        return bericht
    if fall == "leser":
        raise _leser_fehlt()
    if fall == "leser_alt":
        raise _fehlschlag_3dm(f"Der eingerichtete Rhino-Leser ist zu alt, Visbox braucht Fassung {LESER_3DM_FASSUNG}.",
                              _hilfe_leser("er sagt, welche eigene Einstellung auf den alten Leser zeigt"))
    if fall == "speicher":
        raise _fehlschlag_3dm("Diese Rhino-Datei ist zu gross für den Speicher dieses Rechners.",
                              "andere Programme schliessen, in einer Kopie der Datei feine Netze löschen "
                              "(Bäume, Möbel, Gelände) und diese laden, oder ")
    if fall == "zu_gross":
        raise _fehlschlag_3dm("Dieses Modell ist zu gross für eine einzelne glTF-Datei (über 4 GB).",
                              "Ebenen ausschalten, die im Bild nicht vorkommen, und neu speichern, oder ")
    raise _fehlschlag_3dm("Der Rhino-Leser ist beim Lesen dieser Datei abgebrochen.",
                          "die Datei in Rhino öffnen und neu speichern, oder ")


def _leser_3dm(quelle, ziel, berichtpfad, grenze=0):
    """Der 3DM-Leser: liest eine Rhino-Datei und schreibt eine glb und einen Bericht.

    **LÄUFT NIE IN DIESEM PROZESS.** Sie steht hier als Quelltext und wird von
    :data:`_START_3DM` im eigenen Python des Lesers (``3dm-venv``) ausgeführt, wie die
    Runner für IFC und Blender. Darum lädt sie alles selbst, benutzt nichts aus diesem Modul
    und ausser ``rhino3dm`` nur die Standardbibliothek.

    Was sie tut, und was sie meldet statt zu raten:

    * **Einheit** aus der Datei; fehlt sie, gelten Meter, und das steht in den Hinweisen.
    * **Ebenen**: ausgeschaltete Ebenen und versteckte Objekte bleiben weg und werden gezählt.
      Der Knotenname beginnt mit der Ebene, denn daran hängen Gelände und Materialwahl.
    * **Blöcke**: samt Verschachtelung, Skalierung und Spiegelung. Ein Block steht einmal in
      der glb und wird so oft gesetzt, wie er vorkommt.
    * **Flächen ohne gespeichertes Netz**: rhino3dm hat keinen Vernetzer. Was keine Netze
      mitbringt, wird hier selbst zerlegt (``_zerlege``), höchstens ``TOLERANZ_M`` neben der Form.
    * **Weit vom Nullpunkt** (Landeskoordinaten): glb speichert Orte einfach genau, bei
      2600 km auf 25 cm. Das Modell wird darum um runde 100 m verschoben, in doppelter
      Genauigkeit, und der Betrag steht im Bericht.
    * **Speicher**: Belegt sie mehr als ``grenze`` Byte, beendet ein kleiner Wächterprozess sie.
      ``RLIMIT_AS`` taugt dafür nicht: openNURBS lässt bei verweigertem Speicher Objekte still
      weg, und ein halbes Modell käme als ganzes heraus.
    """
    import atexit
    import bisect
    import json
    import math
    import os
    import signal
    import struct
    import time
    from array import array

    TOLERANZ_M = 0.005          # so weit darf ein Netz höchstens neben der Fläche liegen
    WEIT_M = 5000.0             # ab hier wird verschoben: einfach genau sind das 0,5 mm
    GROB_M = 0.002              # gröber darf ein gespeichertes Netz nicht gerundet sein

    def melde(**felder):
        with open(berichtpfad, "w", encoding="utf-8") as datei:
            json.dump(felder, datei, ensure_ascii=False)

    leser = os.getpid()
    waechter = os.fork() if grenze and os.path.exists(f"/proc/{leser}/statm") else None
    if waechter:
        atexit.register(lambda: (os.kill(waechter, signal.SIGKILL), os.waitpid(waechter, 0)))
    elif waechter == 0:
        try:
            leer = os.open(os.devnull, os.O_RDWR)
            for k in range(3):                        # sonst wartet der Kern auf diese Ausgabe
                os.dup2(leer, k)
            while os.getppid() == leser:              # endet mit dem Leser, wie auch immer er endet
                with open(f"/proc/{leser}/statm", encoding="ascii") as datei:
                    belegt = int(datei.read().split()[1]) * os.sysconf("SC_PAGE_SIZE")
                if belegt > grenze:
                    os.kill(leser, signal.SIGSTOP)    # erst der Bericht, dann das Ende
                    try:
                        melde(status="fehler", fall="speicher", error=None)
                    finally:
                        os.kill(leser, signal.SIGKILL)
                    break
                time.sleep(0.02)
        finally:
            os._exit(0)

    try:
        import rhino3dm as r3
        haupt = int(str(getattr(r3, "__version__", "0")).split(".")[0])
    except Exception as fehler:                       # noqa: BLE001 — wird ein Satz
        return melde(status="fehler", fall="leser", error=type(fehler).__name__)
    if haupt < 9:
        return melde(status="fehler", fall="leser_alt", error=str(haupt))

    try:
        modell = r3.File3dm.Read(quelle)
    except MemoryError:
        raise
    except Exception:                                 # noqa: BLE001 — wird ein Satz
        modell = None
    if modell is None:
        return melde(status="abgelehnt", fall="unlesbar", error=None)

    zahl = {}                                         # was weggelassen wurde, je Grund
    warnungen = []

    def zaehle(grund, n=1):
        zahl[grund] = zahl.get(grund, 0) + n

    # ── Einheit ────────────────────────────────────────────────────────────────────────
    einheit = modell.Settings.ModelUnitSystem
    einheit_name = str(einheit).rsplit(".", 1)[-1]
    masstab = 0.0
    if einheit_name not in ("None", "None_", "Unset", "CustomUnits"):
        masstab = float(r3.RhinoMath.UnitScale(einheit, r3.UnitSystem.Meters))
    if not (math.isfinite(masstab) and masstab > 0):
        masstab, einheit_name = 1.0, None
        warnungen.append("In der Rhino-Datei steht keine Masseinheit, die der Leser umrechnen kann. Die Zahlen gelten hier als "
                         "Meter; stimmt die Grösse nicht, in Rhino unter Dokumenteigenschaften, "
                         "Einheiten, die Einheit setzen und neu speichern.")

    # ── Ebenen ─────────────────────────────────────────────────────────────────────────
    ebenen, nach_id = {}, {}
    for e in modell.Layers:
        ebenen[e.Index] = e
        nach_id[str(e.Id)] = e

    def ebene_sichtbar(e):
        for _ in range(100):
            if e is None:
                return True
            if not e.IsVisible:
                return False
            e = nach_id.get(str(e.ParentLayerId))
        return True

    sichtbar = {i: ebene_sichtbar(e) for i, e in ebenen.items()}

    # ── Materialien ────────────────────────────────────────────────────────────────────
    materialien, material_nr, mit_textur = [], {}, set()

    def linear(c):
        c = min(max(c / 255.0, 0.0), 1.0)
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    def material_fuer(attribute, eltern):
        """Nummer des glb-Materials. Gibt es kein Rhino-Material, gilt die Anzeigefarbe wie in
        Rhinos eigener glTF-Ausgabe; reines Schwarz (Vorgabe jeder neuen Ebene) wird hellgrau."""
        ebene = ebenen.get(attribute.LayerIndex)
        ebenenname = ebene.Name if ebene is not None else ""
        quelle_m = str(attribute.MaterialSource)
        if quelle_m.endswith("Parent") and eltern is not None:
            return material_fuer(eltern, None)
        nr = attribute.MaterialIndex if quelle_m.endswith("Object") else (
            ebene.RenderMaterialIndex if ebene is not None else -1)
        m = modell.Materials.FindIndex(nr) if nr is not None and nr >= 0 else None
        metall, rauheit = 0.0, None
        if m is not None:
            farbe, durch = tuple(m.DiffuseColor)[:3], float(m.Transparency)
            name = m.Name or ebenenname or "Material"
            p = m.PhysicallyBased
            if p is not None:                         # die alte Farbe daneben ist nur eine Näherung
                werte = [float(w) for w in (p.BaseColor.R, p.BaseColor.G, p.BaseColor.B, p.Opacity, p.Alpha,
                                            p.Metallic, p.Roughness)]
                if all(map(math.isfinite, werte)):
                    werte = [min(max(w, 0.0), 1.0) for w in werte]
                    farbe, durch = tuple(round(w * 255.0, 3) for w in werte[:3]), 1.0 - werte[3] * werte[4]
                    metall, rauheit = werte[5], werte[6]
            if nr not in mit_textur and any(
                    m.GetTexture(art) is not None for wort, art in r3.TextureType.__members__.items()
                    if wort not in ("None", "None_", "Emap")):
                mit_textur.add(nr)
        else:
            quelle_f = str(attribute.ColorSource)
            if quelle_f.endswith("Parent") and eltern is not None:
                return material_fuer(eltern, None)
            farbe = attribute.ObjectColor if quelle_f.endswith("Object") else (
                ebene.Color if ebene is not None else (0, 0, 0))
            farbe, durch = tuple(farbe)[:3], 0.0
            if farbe == (0, 0, 0):
                farbe = (204, 204, 204)
            name = ebenenname or "Ohne Ebene"
        durch = durch if math.isfinite(durch) and durch > 0.01 else 0.0
        if rauheit is None:
            rauheit = 0.05 if durch else 0.8
        schluessel = (name, farbe, round(durch, 3), round(metall, 3), round(rauheit, 3))
        if schluessel not in material_nr:
            material_nr[schluessel] = len(materialien)
            eintrag = {"name": name, "doubleSided": True, "pbrMetallicRoughness": {
                "baseColorFactor": [round(linear(c), 6) for c in farbe] + [1.0],
                "metallicFactor": round(metall, 4), "roughnessFactor": round(rauheit, 4)}}
            if durch:
                # Wie beim IFC-Weg: Durchlass statt Alpha, sonst spiegelt Glas nicht.
                eintrag["extensions"] = {
                    "KHR_materials_transmission": {"transmissionFactor": round(min(durch, 1.0), 4)}}
            materialien.append(eintrag)
        return material_nr[schluessel]

    # ── Vernetzen, was kein Netz mitbringt ─────────────────────────────────────────────
    def _zerlege(kanten, xschnitte, yschnitte, eps_x, eps_y):
        """Ein Gebiet aus geschlossenen Kantenzügen (aussen und Löcher, Richtung egal) in Dreiecke
        zerlegen: waagrechte Streifen, darin Trapeze. Löcher ergeben sich von selbst.
        ``xschnitte``/``yschnitte`` teilen zusätzlich (Gitter für gekrümmte Flächen).

        Ecken treffen auf Ecken: jedes Trapez nimmt die Punkte seines Nachbarn auf der gemeinsamen
        Linie mit. Sonst zeichnet jede Kantenanzeige dort eine Linie quer über die Wand."""
        def stufen_aus(werte, eps):
            aus = []
            for w in sorted(werte):
                if not aus or w - aus[-1] > eps:
                    aus.append(w)
            return aus

        def naechster(reihe, w):
            i = bisect.bisect_left(reihe, w)
            return i - 1 if i == len(reihe) or (i > 0 and w - reihe[i - 1] < reihe[i] - w) else i

        if xschnitte:                                 # schräge Ränder folgen auch dem Gitter
            geteilt = []
            for x0, y0, x1, y1 in kanten:
                stellen = [(x0, y0)]
                for x in sorted((x for x in xschnitte if min(x0, x1) < x < max(x0, x1)), reverse=x1 < x0):
                    stellen.append((x, y0 + (y1 - y0) * (x - x0) / (x1 - x0)))
                stellen.append((x1, y1))
                geteilt += [(*p, *q) for p, q in zip(stellen, stellen[1:])]
            kanten = geteilt
        ys = [y for k in kanten for y in (k[1], k[3])]
        if not ys:
            return
        lo, hi = min(ys), max(ys)
        stufen = stufen_aus(ys + [y for y in yschnitte if lo < y < hi], eps_y)
        beginnt, punkte = {}, [[] for _ in stufen]
        for x0, y0, x1, y1 in kanten:
            a, b = naechster(stufen, y0), naechster(stufen, y1)
            punkte[a].append(x0)
            punkte[b].append(x1)
            if a > b:
                a, b, x0, x1 = b, a, x1, x0
            if a < b:
                beginnt.setdefault(a, []).append((a, b, x0, x1))
        streifen, aktiv = [], []
        for i in range(len(stufen) - 1):
            aktiv = [k for k in aktiv if k[1] > i] + beginnt.get(i, [])
            reihe = []
            for a, b, x0, x1 in aktiv:
                h = stufen[b] - stufen[a]
                reihe.append((x0 + (x1 - x0) * (stufen[i] - stufen[a]) / h,
                              x0 + (x1 - x0) * (stufen[i + 1] - stufen[a]) / h))
            reihe.sort(key=lambda p: p[0] + p[1])
            streifen.append(list(zip(reihe[::2], reihe[1::2])))
            for unten, oben in reihe:
                punkte[i].append(unten)
                punkte[i + 1].append(oben)
        punkte = [stufen_aus([*reihe, *xschnitte], eps_x) for reihe in punkte]
        for i, trapeze in enumerate(streifen):
            for links, rechts in trapeze:
                unten, oben = ([(x, stufen[i + k]) for x in punkte[i + k][
                    naechster(punkte[i + k], links[k]):naechster(punkte[i + k], rechts[k]) + 1]] for k in (0, 1))
                a = b = 0
                while a < len(unten) - 1 or b < len(oben) - 1:
                    # Den Zug zuerst weiterführen, der im Verhältnis zurückliegt.
                    ta = (unten[a + 1][0] - links[0]) / ((rechts[0] - links[0]) or 1.0) if a < len(unten) - 1 else 2.0
                    tb = (oben[b + 1][0] - links[1]) / ((rechts[1] - links[1]) or 1.0) if b < len(oben) - 1 else 2.0
                    if ta <= tb:
                        yield unten[a], unten[a + 1], oben[b]
                        a += 1
                    else:
                        yield unten[a], oben[b + 1], oben[b]
                        b += 1

    def _abstand(p, a, b):
        ab = [b[i] - a[i] for i in range(3)]
        ap = [p[i] - a[i] for i in range(3)]
        q = sum(c * c for c in ab)
        t = min(max(sum(x * y for x, y in zip(ap, ab)) / q, 0.0), 1.0) if q > 0 else 0.0
        return math.sqrt(sum((ap[i] - t * ab[i]) ** 2 for i in range(3)))

    def _tol(diagonale):
        return max(min(TOLERANZ_M / masstab, diagonale * 0.01), 0.0001 / masstab)

    def flaeche_vernetzen(flaeche):
        """Punkte, Dreiecke und Normalen einer beschnittenen Fläche, oder ``None``."""
        traeger = flaeche.UnderlyingSurface()

        def ort(u, v):
            p = traeger.PointAt(u, v)
            return (p.X, p.Y, p.Z)

        kasten = flaeche.GetBoundingBox(True)
        if not kasten.IsValid:
            return None
        lang = math.dist((kasten.Min.X, kasten.Min.Y, kasten.Min.Z),
                         (kasten.Max.X, kasten.Max.Y, kasten.Max.Z))
        tol = _tol(lang)
        eben = traeger.IsPlanar(tol * 0.1)

        def zug(kurve):
            """Ein Randstück als Punkte im Parameterraum, so fein wie seine Krümmung im Raum."""
            t0, t1 = kurve.Domain.T0, kurve.Domain.T1

            def uv(t):
                p = kurve.PointAt(t)
                return (p.X, p.Y)
            gerade = kurve.IsLinear(1e-9 * max(1.0, abs(t1 - t0)))
            if gerade and not eben:
                return [uv(t0)]                       # das Gitter teilt sie ohnehin
            stellen = [t0, t1]
            try:
                stellen = sorted({t0, t1, *(t for t in kurve.SpanVector() if t0 < t < t1)})
            except MemoryError:
                raise
            except Exception:                         # noqa: BLE001 — dann gleichmässig
                pass
            if not gerade and kurve.Degree > 1:
                stellen = [a + (b - a) * k / 4 for a, b in zip(stellen, stellen[1:])
                           for k in range(4)] + [t1]
            aus = []

            def teile(a, pa, b, pb, tiefe):
                m = (a + b) / 2
                pm = uv(m)
                if tiefe < 7 and _abstand(ort(*pm), ort(*pa), ort(*pb)) > tol:
                    teile(a, pa, m, pm, tiefe + 1)
                    teile(m, pm, b, pb, tiefe + 1)
                else:
                    aus.append(pa)
            for a, b in zip(stellen, stellen[1:]):
                teile(a, uv(a), b, uv(b), 0)
            return aus

        schleifen = []
        for schleife in flaeche.Loops:
            if str(schleife.LoopType).rsplit(".", 1)[-1] not in ("Outer", "Inner"):
                continue
            punkte = [p for rand in schleife.Trims for p in zug(rand)]
            if len(punkte) >= 2:
                schleifen.append(punkte)
        if not schleifen:
            u, v = traeger.Domain(0), traeger.Domain(1)
            schleifen = [[(u.T0, v.T0), (u.T1, v.T0), (u.T1, v.T1), (u.T0, v.T1)]]
        punkte, dreiecke, normalen, nummer = [], [], [], {}
        gedreht = flaeche.OrientationIsReversed

        if eben:
            raum = [[ort(*p) for p in s] for s in schleifen]
            # Die Ebene aus der grössten Schleife (Newell), die x-Achse entlang ihrer längsten
            # Kante: so gibt eine rechteckige Wand mit Fenstern wenige, grosse Dreiecke.
            bester, n = 0.0, None
            for s in raum:
                q = [0.0, 0.0, 0.0]
                bx, by, bz = s[0]
                for a, b in zip(s, s[1:] + s[:1]):
                    ax, ay, az = a[0] - bx, a[1] - by, a[2] - bz
                    cx, cy, cz = b[0] - bx, b[1] - by, b[2] - bz
                    q[0] += ay * cz - az * cy
                    q[1] += az * cx - ax * cz
                    q[2] += ax * cy - ay * cx
                betrag = math.sqrt(sum(c * c for c in q))
                if betrag > bester:
                    bester, n, aussen = betrag, [c / betrag for c in q], s
            if n is None or bester <= tol * tol:
                return None
            nm = flaeche.NormalAt(*_mitte(flaeche))
            if n[0] * nm.X + n[1] * nm.Y + n[2] * nm.Z < 0:
                n = [-c for c in n]
            a, b = max(zip(aussen, aussen[1:] + aussen[:1]), key=lambda k: math.dist(*k))
            laenge = math.dist(a, b)
            ex = [(b[i] - a[i]) / laenge for i in range(3)]
            ey = [n[1] * ex[2] - n[2] * ex[1], n[2] * ex[0] - n[0] * ex[2], n[0] * ex[1] - n[1] * ex[0]]
            kanten = []
            for s in raum:
                fl = [(sum((p[i] - a[i]) * ex[i] for i in range(3)),
                       sum((p[i] - a[i]) * ey[i] for i in range(3))) for p in s]
                kanten += [(*p, *q) for p, q in zip(fl, fl[1:] + fl[:1])]

            def nr(p):
                k = (round(p[0] / tol * 100), round(p[1] / tol * 100))
                if k not in nummer:
                    nummer[k] = len(punkte)
                    punkte.append(tuple(a[i] + p[0] * ex[i] + p[1] * ey[i] for i in range(3)))
                    normalen.append(tuple(n))
                return nummer[k]
            zerlegt = _zerlege(kanten, (), (), tol * 0.02, tol * 0.02)
        else:
            xs = [p[0] for s in schleifen for p in s]
            ys = [p[1] for s in schleifen for p in s]
            u, v = _gitter(traeger, ort, min(xs), max(xs), min(ys), max(ys), tol)
            kanten = [(*p, *q) for s in schleifen for p, q in zip(s, s[1:] + s[:1])]
            spanne_u, spanne_v = (max(xs) - min(xs)) or 1.0, (max(ys) - min(ys)) or 1.0

            def nr(p):
                k = (round(p[0] / spanne_u * 1e7), round(p[1] / spanne_v * 1e7))
                if k not in nummer:
                    nummer[k] = len(punkte)
                    punkte.append(ort(*p))
                    q = flaeche.NormalAt(*p)
                    normalen.append((q.X, q.Y, q.Z))
                return nummer[k]
            zerlegt = _zerlege(kanten, u, v, spanne_u * 2e-7, spanne_v * 2e-7)

        for ecken in zerlegt:
            drei = tuple(nr(p) for p in ecken)
            if len(set(drei)) == 3:
                dreiecke.extend(drei if eben or not gedreht else drei[::-1])
        return (punkte, dreiecke, normalen) if dreiecke else None

    def _mitte(f):
        return ((f.Domain(0).T0 + f.Domain(0).T1) / 2, (f.Domain(1).T0 + f.Domain(1).T1) / 2)

    def _gitter(traeger, ort, u0, u1, v0, v1, tol):
        """Gitterlinien so dicht, dass die Sehnen höchstens ``tol`` neben der Fläche liegen."""
        def linien(richtung, a, b, quer):
            stellen = sorted({a, b, *(t for t in traeger.GetSpanVector(richtung) if a < t < b)})
            aus = []
            for s, e in zip(stellen, stellen[1:]):
                k = 1
                while k < 64:
                    schlimm = 0.0
                    for q in quer:
                        for i in range(k):
                            x, y = s + (e - s) * i / k, s + (e - s) * (i + 1) / k
                            pt = (lambda t, q=q: ort(t, q)) if richtung == 0 else (lambda t, q=q: ort(q, t))
                            px, py = pt(x), pt(y)
                            for anteil in (0.25, 0.5, 0.75):
                                schlimm = max(schlimm, _abstand(pt(x + (y - x) * anteil), px, py))
                                if schlimm > tol:
                                    break
                            if schlimm > tol:
                                break
                        if schlimm > tol:
                            break
                    if schlimm <= tol:
                        break
                    k *= 2
                aus += [s + (e - s) * i / k for i in range(k)]
            return aus + [b]
        us = linien(0, u0, u1, [v0 + (v1 - v0) * t for t in (0.0, 0.31, 0.5, 0.77, 1.0)])
        vs = linien(1, v0, v1, [u0 + (u1 - u0) * t for t in (0.0, 0.31, 0.5, 0.77, 1.0)])
        # Verwundene Flächen (Dachschale aus Geraden) haben gerade Ränder und sind doch nicht eben.
        while (len(us) - 1) * (len(vs) - 1) <= 1024:
            schlimm = 0.0
            for ua, ub in zip(us, us[1:]):
                for va, vb in zip(vs, vs[1:]):
                    m = ort((ua + ub) / 2, (va + vb) / 2)
                    schlimm = max(schlimm, min(_abstand(m, ort(ua, va), ort(ub, vb)),
                                               _abstand(m, ort(ub, va), ort(ua, vb))))
            if schlimm <= tol:
                break
            us = sorted(us + [(a + b) / 2 for a, b in zip(us, us[1:])])
            vs = sorted(vs + [(a + b) / 2 for a, b in zip(vs, vs[1:])])
        return us[1:-1], vs[1:-1]

    # ── Geometrie eines Objekts: Punkte in Dateieinheiten, doppelt genau ───────────────
    def aus_netz(netz):
        flach = netz.Faces.ToIntArray(True)
        n = len(netz.Vertices)
        if n == 0 or not flach:
            return None
        if netz.Vertices.UseDoublePrecisionVertices:
            punkte = [(p.X, p.Y, p.Z) for p in netz.Vertices.ToPoint3dArray()]
            grob = False
        else:
            z = netz.Vertices.ToFloatArray()
            punkte = list(zip(z[::3], z[1::3], z[2::3]))
            weit = max(max(map(abs, z)), 0.0) * masstab
            grob = weit * 2.0 ** -23 > GROB_M
        normalen = None
        if len(netz.Normals) == n:
            z = netz.Normals.ToFloatArray()
            normalen = list(zip(z[::3], z[1::3], z[2::3]))
        return punkte, list(flach), normalen, grob

    def zusammen(stuecke):
        punkte, dreiecke, normalen = [], [], []
        for p, d, n in stuecke:
            start = len(punkte)
            punkte += p
            dreiecke += [start + i for i in d]
            normalen = normalen + n if normalen is not None and n is not None else None
        return punkte, dreiecke, normalen

    def aus_brep(brep):
        stuecke, fehlen = [], 0
        for flaeche in brep.Faces:
            gespeichert = flaeche.GetMesh(r3.MeshType.Any)
            fertig = aus_netz(gespeichert) if gespeichert is not None else None
            if fertig is None or fertig[3]:
                try:
                    selbst = flaeche_vernetzen(flaeche)
                except MemoryError:
                    raise
                except Exception:                     # noqa: BLE001 — gezählt, nicht verschluckt
                    selbst = None
                if selbst is not None:
                    zaehle("selbst_vernetzt")
                    fertig = (*selbst, False)
                elif fertig is None:
                    fehlen += 1
                    continue
            if fertig[3]:
                zaehle("gerundet")
            stuecke.append(fertig[:3])
        if fehlen:
            zaehle("ohne_netz", fehlen)
        return zusammen(stuecke) if stuecke else None

    def form(geometrie):
        """``(art, (punkte, dreiecke, normalen) | None)``; art ``None`` heisst: kein Körper."""
        typ = type(geometrie).__name__
        if typ == "Mesh":
            fertig = aus_netz(geometrie)
            if fertig is not None and fertig[3]:
                zaehle("gerundet")
            return "Netz", fertig and fertig[:3]
        if typ == "Extrusion":
            gespeichert = geometrie.GetMesh(r3.MeshType.Any)
            fertig = aus_netz(gespeichert) if gespeichert is not None else None
            if fertig is not None and not fertig[3]:
                return "Extrusion", fertig[:3]
            return "Extrusion", aus_brep(geometrie.ToBrep(True))
        if typ == "SubD":
            fein = geometrie.Duplicate()
            fein.Subdivide(2)
            fertig = aus_netz(r3.Mesh.CreateFromSubDControlNet(fein))
            if fertig:
                zaehle("subd")
            return "SubD", fertig and fertig[:3]
        if typ == "Brep":
            return "Volumen", aus_brep(geometrie)
        if typ.startswith("Clipping") or not isinstance(geometrie, r3.Surface):
            return None, None
        return "Fläche", aus_brep(r3.Brep.TryConvertBrep(geometrie))

    formen = {}

    def form_von(obj):
        k = str(obj.Attributes.ObjectId)
        if k not in formen:
            try:
                formen[k] = form(obj.Geometry)
                if formen[k][0] is None:
                    zaehle("kein_koerper")
                elif formen[k][1] is None:
                    zaehle("leere_koerper")
            except MemoryError:
                raise
            except Exception:                         # noqa: BLE001 — gezählt, nicht verschluckt
                formen[k] = ("", None)
                zaehle("nicht_lesbar")
        return formen[k]

    # ── Objekte und Blöcke einsammeln ──────────────────────────────────────────────────
    EINS = (1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0)

    def mal(a, b):
        return tuple(sum(a[4 * i + k] * b[4 * k + j] for k in range(3)) + (a[4 * i + 3] if j == 3 else 0.0)
                     for i in range(3) for j in range(4))

    bloecke = {str(d.Id): d for d in modell.InstanceDefinitions}
    objekte = {str(o.Attributes.ObjectId): o for o in modell.Objects}
    block_glieder = {}
    gesetzt = []            # (Objekt, Name, Lage oder None, Eltern-Attribute)
    HOECHSTENS = 100000

    def sammle(obj, lage, eltern, pfad, blockname):
        if len(gesetzt) >= HOECHSTENS:                # auch sonst wüchse Block in Block endlos
            zahl["zu_viele"] = 1
            return None
        a = obj.Attributes
        if not a.Visible or str(a.Mode).endswith("Hidden"):
            return zaehle("versteckt")
        if not sichtbar.get(a.LayerIndex, True):
            return zaehle("ebene_aus")
        if str(a.Space).endswith("PageSpace"):
            return zaehle("layout")
        g = obj.Geometry
        if g is None:
            return zaehle("nicht_lesbar")
        if type(g).__name__ != "InstanceReferenceGeometry":
            gesetzt.append((obj, a.Name or blockname, lage, eltern))
            return None
        k = str(g.ParentIdefId)
        block = bloecke.get(k)
        if block is None or k in pfad:                # ein Block, der sich selbst enthält
            return zaehle("block_kaputt")
        if k not in block_glieder:
            kennungen = [str(i) for i in block.GetObjectIds()]
            block_glieder[k] = [objekte[i] for i in kennungen if i in objekte]
            if block_glieder[k] and len(block_glieder[k]) < len(kennungen):
                zaehle("block_teile", len(kennungen) - len(block_glieder[k]))
        if not block_glieder[k]:
            return zaehle("block_leer")
        x = g.Xform
        z = (x.M00, x.M01, x.M02, x.M03, x.M10, x.M11, x.M12, x.M13, x.M20, x.M21, x.M22, x.M23)
        if not all(map(math.isfinite, z)):
            return zaehle("block_kaputt")
        zaehle("bloecke")
        eigene = a
        if eltern is not None and (str(a.ColorSource).endswith("Parent")
                                   or str(a.MaterialSource).endswith("Parent")):
            eigene = eltern
        for glied in block_glieder[k]:
            if "zu_viele" in zahl:
                break
            sammle(glied, mal(lage or EINS, z), eigene, pfad | {k}, a.Name or block.Name)
        return None

    for obj in modell.Objects:
        if not obj.Attributes.IsInstanceDefinitionObject:
            sammle(obj, None, None, frozenset(), "")

    teile = []
    for obj, name, lage, eltern in gesetzt:
        art, netz = form_von(obj)
        if netz is None:
            continue
        kasten = formen.get(("kasten", str(obj.Attributes.ObjectId)))
        if kasten is None:
            endlich = [p for p in netz[0] if all(map(math.isfinite, p))]
            if len(endlich) != len(netz[0]) or not endlich:
                formen[str(obj.Attributes.ObjectId)] = (art, None)
                zaehle("nicht_lesbar")
                continue
            kasten = ([min(p[i] for p in endlich) for i in range(3)],
                      [max(p[i] for p in endlich) for i in range(3)])
            formen[("kasten", str(obj.Attributes.ObjectId))] = kasten
        teile.append((obj, name, art, netz, lage, eltern, kasten))

    sichtbare_ebenen = sorted({e.FullPath for i, e in ebenen.items() if sichtbar[i]})
    grunddaten = {"einheit": einheit_name, "fassung_3dm": int(modell.ArchiveVersion or 0),
                  "ebenen": sichtbare_ebenen, "gezaehlt": zahl}
    if not teile:
        fall = "ohne_netz" if zahl.get("ohne_netz") or zahl.get("leere_koerper") else (
            "ausgeblendet" if zahl.get("ebene_aus") or zahl.get("versteckt") else (
                "block_leer" if zahl.get("block_leer") else (
                    "nicht_lesbar" if zahl.get("nicht_lesbar") else (
                        "nur_linien" if zahl.get("kein_koerper") else "leer"))))
        return melde(status="abgelehnt", fall=fall, error=None, **grunddaten)

    # ── Nullpunkt ──────────────────────────────────────────────────────────────────────
    def lege(lage, p):
        if lage is None:
            return p
        return tuple(lage[4 * i] * p[0] + lage[4 * i + 1] * p[1] + lage[4 * i + 2] * p[2] + lage[4 * i + 3]
                     for i in range(3))

    mitten = []
    for t in teile:
        m = lege(t[4], tuple((lo + hi) / 2 for lo, hi in zip(*t[6])))
        mitten.append(tuple(c * masstab for c in m))
    # Die Mitte der Mehrheit, nicht der Mittelwert: ein verirrtes Objekt zieht das Haus nicht mit.
    # Steht es unentschieden, bleibt die Seite stehen, die näher am Nullpunkt liegt.
    median = []
    for i in range(3):
        reihe = sorted(m[i] for m in mitten)
        median.append(min(reihe[(len(reihe) - 1) // 2], reihe[len(reihe) // 2], key=abs))
    schub = [0.0, 0.0, 0.0]
    if max(abs(median[0]), abs(median[1])) > WEIT_M:
        schub[0], schub[1] = round(median[0], -2), round(median[1], -2)
    if abs(median[2]) > WEIT_M:
        schub[2] = round(median[2], -2)
    if any(schub):
        def meter(x):
            return f"{int(x):,}".replace(",", " ")
        warnungen.append(
            "Das Modell liegt weit vom Nullpunkt (Landeskoordinaten oder Ähnliches). Damit die Kanten "
            f"scharf bleiben, wurde es um {meter(-schub[0])} m in X, {meter(-schub[1])} m in Y und "
            f"{meter(-schub[2])} m in der Höhe zum Nullpunkt geschoben. Grösse und Lage der Teile "
            "zueinander sind unverändert.")
    abseits = sum(1 for m in mitten if math.dist(m, median) > WEIT_M)
    if abseits:
        warnungen.append(f"{abseits} {'Objekt liegt' if abseits == 1 else 'Objekte liegen'} mehr als 5 km vom übrigen "
                         "Modell weg. Für ein gutes Bild in Rhino prüfen und löschen oder ausschalten.")

    # ── glb schreiben ──────────────────────────────────────────────────────────────────
    knoten, netze, sichten, zugriffe, binaer = [], [], [], [], bytearray()
    kasten_min, kasten_max = [math.inf] * 3, [-math.inf] * 3
    n_dreiecke = 0
    geteilt, vorkommen = {}, {}
    for t in teile:
        k = str(t[0].Attributes.ObjectId)
        vorkommen[k] = vorkommen.get(k, 0) + 1

    def sicht(daten, ziel_nr):
        sichten.append({"buffer": 0, "byteOffset": len(binaer), "byteLength": len(daten), "target": ziel_nr})
        binaer.extend(daten)
        return len(sichten) - 1

    def hinein(werte, typ):
        feld = array(typ, werte)
        if struct.pack("=H", 1) != struct.pack("<H", 1):
            feld.byteswap()
        return feld.tobytes()

    def netz_schreiben(punkte, dreiecke, normalen, material, name, spiegeln):
        """Punkte in Metern, Z oben. Die glb hat Y oben: (x, y, z) wird (x, z, -y)."""
        if spiegeln:
            dreiecke = [i for a, b, c in zip(dreiecke[::3], dreiecke[1::3], dreiecke[2::3]) for i in (a, c, b)]
        flach = array("f", [c for x, y, z in punkte for c in (x, z, -y)])
        eintrag = {"POSITION": len(zugriffe)}
        zugriffe.append({"bufferView": sicht(hinein(flach, "f"), 34962), "componentType": 5126,
                         "count": len(punkte), "type": "VEC3",
                         "min": [min(flach[i::3]) for i in range(3)],
                         "max": [max(flach[i::3]) for i in range(3)]})
        if normalen is not None and len(normalen) == len(punkte):
            eintrag["NORMAL"] = len(zugriffe)
            zugriffe.append({"bufferView": sicht(hinein([c for x, y, z in normalen for c in (x, z, -y)], "f"),
                                                 34962),
                             "componentType": 5126, "count": len(punkte), "type": "VEC3"})
        zugriffe.append({"bufferView": sicht(hinein(dreiecke, "I"), 34963), "componentType": 5125,
                         "count": len(dreiecke), "type": "SCALAR"})
        netze.append({"name": name, "primitives": [
            {"attributes": eintrag, "indices": len(zugriffe) - 1, "material": material, "mode": 4}]})
        return len(netze) - 1

    def einheitlich(normalen, lage):
        """Normalen durch die Kofaktoren der Lage drehen, damit sie auch gestreckt stimmen."""
        if normalen is None:
            return None
        k = None
        if lage is not None:
            a, b, c, _, d, e, f, _, g, h, i, _ = lage
            k = (e * i - f * h, f * g - d * i, d * h - e * g, c * h - b * i, a * i - c * g, b * g - a * h,
                 b * f - c * e, c * d - a * f, a * e - b * d)
            if determinante(lage) < 0:
                k = tuple(-w for w in k)
        aus = []
        for x, y, z in normalen:
            if k is not None:
                x, y, z = (k[0] * x + k[1] * y + k[2] * z, k[3] * x + k[4] * y + k[5] * z,
                           k[6] * x + k[7] * y + k[8] * z)
            q = math.sqrt(x * x + y * y + z * z)
            if not (math.isfinite(q) and q > 0):
                return None                           # lieber keine als eine falsche
            aus.append((x / q, y / q, z / q))
        return aus

    def determinante(m):
        return (m[0] * (m[5] * m[10] - m[6] * m[9]) - m[1] * (m[4] * m[10] - m[6] * m[8])
                + m[2] * (m[4] * m[9] - m[5] * m[8]))

    def rechtwinklig(m):
        s = [[m[j], m[4 + j], m[8 + j]] for j in range(3)]
        q = [math.sqrt(sum(c * c for c in v)) for v in s]
        if min(q) <= 1e-9:
            return False
        return all(abs(sum(x * y for x, y in zip(s[i], s[j]))) <= 1e-5 * q[i] * q[j]
                   for i, j in ((0, 1), (0, 2), (1, 2)))

    for nr, (obj, name, art, netz, lage, eltern, kasten) in enumerate(teile, 1):
        a = obj.Attributes
        ebene = ebenen.get(a.LayerIndex)
        punkte, dreiecke, normalen = netz
        mat = material_fuer(a, eltern)
        kurz = "_".join(f"{ebene.Name if ebene is not None else ''} {name or art}".split())[:52]
        eintrag = {"name": f"{kurz}_{nr}"}
        if ebene is not None:
            eintrag["extras"] = {"ebene": ebene.FullPath}
        nah = max(abs(c) for ecke in kasten for c in ecke) * masstab < 1000.0
        if lage is not None and nah and rechtwinklig(lage):
            schluessel = (str(a.ObjectId), mat)
            if schluessel not in geteilt:
                geteilt[schluessel] = netz_schreiben(
                    [tuple(c * masstab for c in p) for p in punkte], dreiecke,
                    einheitlich(normalen, None), mat, kurz, False)
            eintrag["mesh"] = geteilt[schluessel]
            t = [lage[4 * i + 3] * masstab - schub[i] for i in range(3)]
            m = lage
            # C · M · C^-1 mit C: (x, y, z) -> (x, z, -y), spaltenweise geschrieben.
            eintrag["matrix"] = [m[0], m[8], -m[4], 0.0, m[2], m[10], -m[6], 0.0,
                                 -m[1], -m[9], m[5], 0.0, t[0], t[2], -t[1], 1.0]
            rand = punkte
            if len(punkte) * vorkommen[str(a.ObjectId)] > 20_000_000:      # tausend grosse Bäume
                rand = [(x, y, z) for x in (kasten[0][0], kasten[1][0]) for y in (kasten[0][1], kasten[1][1])
                        for z in (kasten[0][2], kasten[1][2])]
            grenzen = []
            for i in range(3):
                p, q, w = lage[4 * i:4 * i + 3]
                werte = [p * x + q * y + w * z for x, y, z in rand]
                grenzen.append((min(werte) * masstab + t[i], max(werte) * masstab + t[i]))
        else:
            welt = [tuple(c * masstab - s for c, s in zip(lege(lage, p), schub)) for p in punkte]
            eintrag["mesh"] = netz_schreiben(welt, dreiecke, einheitlich(normalen, lage), mat, kurz,
                                             lage is not None and determinante(lage) < 0)
            grenzen = [(min(reihe), max(reihe)) for reihe in zip(*welt)]
        for i, (unten, oben) in enumerate(grenzen):
            kasten_min[i], kasten_max[i] = min(kasten_min[i], unten), max(kasten_max[i], oben)
        n_dreiecke += len(dreiecke) // 3
        knoten.append(eintrag)

    kopf = {"asset": {"version": "2.0", "generator": "Visbox 3DM-Leser (rhino3dm)"}, "scene": 0,
            "scenes": [{"nodes": list(range(len(knoten)))}], "nodes": knoten, "meshes": netze,
            "materials": materialien, "accessors": zugriffe, "bufferViews": sichten,
            "buffers": [{"byteLength": len(binaer)}]}
    if any("extensions" in m for m in materialien):
        kopf["extensionsUsed"] = ["KHR_materials_transmission"]
    text = json.dumps(kopf, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")
    text += b" " * (-len(text) % 4)
    gesamt = 28 + len(text) + len(binaer)
    if gesamt >= 2 ** 32:
        return melde(status="fehler", fall="zu_gross", error=None, **grunddaten)
    vorlaeufig = f"{ziel}.{os.urandom(8).hex()}.teil"       # neu und exklusiv: nie durch einen Verweis (A1491)
    try:
        with open(vorlaeufig, "xb") as datei:
            datei.write(struct.pack("<4sIIII", b"glTF", 2, gesamt, len(text), 0x4E4F534A) + text)
            datei.write(struct.pack("<II", len(binaer), 0x004E4942))
            datei.write(binaer)
        os.replace(vorlaeufig, ziel)
    except OSError:
        if os.path.exists(vorlaeufig):
            os.unlink(vorlaeufig)
        raise

    # ── Was der Mensch wissen soll ─────────────────────────────────────────────────────
    if mit_textur:
        zaehle("textur", len(mit_textur))
    saetze = (
        ("ohne_netz", "ACHTUNG: {} liess sich nicht vernetzen und fehlt im Bild|ACHTUNG: {} liessen sich "
         "nicht vernetzen und fehlen im Bild", "Fläche|Flächen",
         ". In Rhino die Ansicht auf Schattiert stellen und ohne «Klein speichern» neu speichern, oder als "
         "glTF ausgeben."),
        ("block_teile", "ACHTUNG: {} fehlt in der Datei und im Bild|ACHTUNG: {} fehlen in der Datei und im Bild",
         "Teil eines Blocks|Teile von Blöcken", ". In Rhino den Block prüfen und neu speichern."),
        ("gerundet", "{} liegt so weit vom Nullpunkt, dass das Netz schon in der Datei gerundet ist|{} "
         "liegen so weit vom Nullpunkt, dass die Netze schon in der Datei gerundet sind", "Netz|Netze",
         "; Kanten können zackig sein. In Rhino näher an den Nullpunkt schieben und neu speichern."),
        ("textur", "{} hat eine Textur, die hier nicht mitkommt|{} haben Texturen, die hier nicht mitkommen",
         "Material|Materialien", "; es gilt die Grundfarbe. Mit Textur geht es über die Ausgabe als glTF (.glb)."),
        ("subd", "{} wurde angenähert|{} wurden angenähert", "SubD-Körper|SubD-Körper", "."),
        ("ebene_aus", "{} auf ausgeschalteten Ebenen ist nicht dabei|{} auf ausgeschalteten Ebenen sind "
         "nicht dabei", "Objekt|Objekte", "."),
        ("layout", "{} aus dem Layout ist nicht dabei|{} aus dem Layout sind nicht dabei", "Objekt|Objekte", "."),
        ("versteckt", "{} ist nicht dabei|{} sind nicht dabei", "verstecktes Objekt|versteckte Objekte", "."),
        ("kein_koerper", "{} ohne Fläche ist nicht dabei|{} ohne Fläche sind nicht dabei",
         "Objekt|Objekte", " (Kurven, Punkte, Texte, Masse, Schraffuren, Lichter)."),
        ("block_leer", "{} ist leer oder liegt in einer anderen Datei und fehlt im Bild|{} sind leer oder "
         "liegen in einer anderen Datei und fehlen im Bild", "Block|Blöcke",
         ". Verknüpfte Blöcke in Rhino im Blockmanager einbetten."),
        ("block_kaputt", "{} liess sich nicht auflösen und fehlt im Bild|{} liessen sich nicht auflösen und "
         "fehlen im Bild", "Block|Blöcke", "."),
        ("nicht_lesbar", "{} war nicht lesbar und fehlt im Bild|{} waren nicht lesbar und fehlen im Bild",
         "Objekt|Objekte", "."),
        ("leere_koerper", "{} hat keine Fläche und fehlt im Bild|{} haben keine Fläche und fehlen im Bild",
         "Körper|Körper", "."),
        ("selbst_vernetzt", "{} hatte kein gespeichertes Netz und wurde hier vernetzt|{} hatten kein "
         "gespeichertes Netz und wurden hier vernetzt", "Fläche|Flächen",
         ", höchstens 5 mm neben der Form. Für Rhinos eigenes Netz die Ansicht auf Schattiert stellen und "
         "ohne «Klein speichern» neu speichern."),
    )
    if "zu_viele" in zahl:
        warnungen.insert(0, f"ACHTUNG: Das Modell hat mit allen Blöcken mehr als {HOECHSTENS} Teile. Die übrigen "
                            "fehlen im Bild. In Rhino Ebenen ausschalten, die im Bild nicht vorkommen.")
    for schluessel, satz, wort, ende in saetze:
        n = zahl.get(schluessel, 0)
        if n:
            stelle = 0 if n == 1 else 1
            warnungen.append(satz.split("|")[stelle].format(f"{n} {wort.split('|')[stelle]}") + ende)
    return melde(status="ok", glb_path=ziel, up_axis="Y", bbox=[kasten_min, kasten_max],
                 bbox_note="bbox in Metern, Z oben, nach dem Verschieben; die glb selbst hat Y oben.",
                 verschoben_um_m=[0.0 - s for s in schub], n_elements=len(knoten), n_triangles=n_dreiecke,
                 warnungen=warnungen, leser=f"rhino3dm {r3.__version__}", error=None, **grunddaten)


def importiere(quelle, ziel_glb, *, erwartung: dict | None = None,
               timeout: float | None = None, _starte=None) -> dict:
    """Ein 3D-Modell hereinholen — **ein Aufruf für alle Formate, die wir können.**

    Args:
        quelle: Die Modelldatei, in irgendeinem der Formate aus :data:`WEGE`.
        ziel_glb: Wohin die glb geschrieben wird. Beim Weg
            :data:`WEG_DURCHGEREICHT` wird **nichts geschrieben** und ``glb_path`` zeigt
            auf die Quelle selbst — eine Kopie wäre eine zweite Wahrheit auf der Platte.
        erwartung: Die bekannte Wahrheit über das Modell, falls es eine gibt:
            ``{"huellbox_m": (x, y, z), "n_bauteile": int|None, "n_dreiecke": int|None}``.
            Nur dann wird die Umwandlung nachgeprüft. Bei einer echten Datei kennt
            niemand diese Zahlen — *man müsste sie mit demselben Werkzeug ausrechnen, das
            man prüfen will.*
        timeout: Gesamtfrist des Subprozesses in Sekunden. ``None``: die Vorgabe des Wegs —
            Blender und Rhino-Leser :data:`GESAMTFRIST_BLENDER_S`; eine IFC darf laufen, solange sie
            vorankommt (:func:`seams.ifc_zu_glb`, A1383).

    Returns:
        Ein Bericht mit ``status`` (``"ok"`` oder ``"abgelehnt"``), ``glb_path``, ``weg``,
        ``format``, ``hochachse``, ``hochachse_steht_fest``, ``treue``, ``hinweise`` und
        dem rohen ``bericht`` des jeweiligen Wegs.

        **``status: "abgelehnt"`` ist kein Fehler**, sondern eine Auskunft: Die Datei
        kommt hier nicht durch, ``grund`` sagt warum und ``naechster_schritt`` sagt, was
        zu tun wäre.

    Raises:
        ImporteurError: Das Werkzeug fehlt oder der Lauf ist gescheitert — Blender nicht
            gefunden, ``.venv-ifc`` oder Rhino-Leser nicht da, Subprozess ohne Bericht.
    """
    quelle = Path(quelle)
    ziel = Path(ziel_glb)
    starte = _starte or seams._default_starte

    befund = _sichte(quelle)

    if not quelle.exists():
        return _ablehnung(befund or {}, quelle,
                          "Diese Datei gibt es nicht.",
                          "Pfad prüfen — Tippfehler, oder die Datei liegt woanders.")

    # DER SICHTGANG SCHLAEGT VOR DER ENDUNG ZU, und nicht umgekehrt.
    #
    # Eine JPG mit dem Namen `modell.glb` hat eine Endung, die wir koennen, und einen
    # Inhalt, den wir nicht koennen. Wer die Endung zuerst fragt, schickt sie in den
    # Subprozess und bekommt einen Fehler aus einer fremden Bibliothek zurueck.
    if befund is not None and befund["brauchbar"] is False:
        return _ablehnung(befund, quelle, befund["grund"], befund["naechster_schritt"])

    endung = quelle.suffix.lower()
    weg = weg_fuer_endung(endung)
    if weg is None:
        return _ablehnung(
            befund or {}, quelle,
            f"Für {endung or 'eine Datei ohne Endung'} hat dieses Programm keinen Weg.",
            einlass.exportweg_fuer_endung(endung) + " Die meisten CAD-Programme können "
            "glTF 2.0 (.glb) oder IFC ausgeben — beides kommt hier direkt herein.")

    # EIN MODELL LIEST NUR SICH (A1492): hier streng, auch was unlesbar ist oder ins Netz zeigt.
    fremde = einlass.satz_fremde_verweise(quelle)
    if fremde:
        return _ablehnung(befund or {}, quelle, fremde, einlass.NEU_MIT_BILDERN)

    hinweise = list((befund or {}).get("hinweise") or [])

    if weg == WEG_DURCHGEREICHT:
        # NICHTS TUN IST HIER DIE ARBEIT. Eine glb durch Blender zu schicken, um eine glb
        # zu bekommen, kann nur verlieren: Materialien, Namen, Hierarchie. Der Bericht
        # sagt darum ausdruecklich, dass nichts umgewandelt wurde — sonst sieht ein
        # Durchreichen spaeter aus wie eine gelungene Konversion.
        bericht = {"status": "ok", "glb_path": str(quelle), "umgewandelt": False,
                   "note": "Zielformat — nichts umgewandelt, nichts kopiert."}
        hinweise += einlass.satz_bilder(0, einlass.gltf_bilder_fehlen(quelle))      # A1524
        return _erfolg(glb=quelle, weg=weg, quelle=quelle, befund=befund,
                       bericht=bericht, hinweise=hinweise, treue=None)

    if weg == WEG_IFC:
        # `_starte` wird unveraendert durchgereicht, auch als `None`: `ifc_zu_glb` setzt
        # dann selbst seinen Vorgabeweg ein. Hier eine zweite Vorgabe zu treffen hiesse,
        # dieselbe Entscheidung an zwei Stellen zu haben.
        frist = {} if timeout is None else {"timeout": timeout}
        bericht = seams.ifc_zu_glb(quelle, ziel, _starte=_starte, **frist)
        # WAS DER DATEI FEHLT (auf-20261022-331): kein Dach, Fenster nur als Löcher, keine
        # Farben — der Runner sagt es in Sätzen, und sie gehören zu den Hinweisen wie die
        # Warnungen des Blender-Wegs. Sonst sieht man es erst im Bild.
        hinweise += list(bericht.get("warnungen") or [])
        # A1542: Die Einheit sagt jetzt ein Satz mit der Grösse, die erst hier feststeht.
        hinweise = herkunft.einheit_in_klartext(hinweise, (befund or {}).get("kopf"), bericht,
                                                 pfad=quelle)
    elif weg == WEG_3DM:
        bericht = _rhino_import(
            quelle, ziel, timeout=GESAMTFRIST_BLENDER_S if timeout is None else timeout,
            starte=starte)
        if bericht["status"] == "abgelehnt":
            return _ablehnung(befund or {}, quelle, *_absage_3dm(bericht))
        hinweise += list(bericht.get("warnungen") or [])
    else:
        bericht = _blender_import(
            quelle, ziel, timeout=GESAMTFRIST_BLENDER_S if timeout is None else timeout,
            starte=starte)
        if bericht["status"] == "abgelehnt":                # A1492: eine USD holt Teile von draussen
            return _ablehnung(befund or {}, quelle, bericht["error"], einlass.NEU_MIT_BILDERN)
        hinweise += list(bericht.get("warnungen") or [])

    treue = None
    if erwartung is not None:
        treue = konversionstreue.pruefe_konversion(
            bericht,
            huellbox_m=erwartung["huellbox_m"],
            n_bauteile=erwartung.get("n_bauteile"),
            n_dreiecke=erwartung.get("n_dreiecke"))

    return _erfolg(glb=ziel, weg=weg, quelle=quelle, befund=befund,
                   bericht=bericht, hinweise=hinweise, treue=treue)


#: Der nächste Schritt, wenn die Datei selbst nicht durchkam. Eine glb geht ohne Umwandlung durch.
NEU_AUSGEBEN = ("Nächster Schritt: die Datei im CAD neu ausgeben, wenn möglich als glTF (.glb), "
                "und noch einmal laden.")

#: Der Satz, wenn beim Laden etwas geschah, womit niemand gerechnet hat (A1383). Was es war,
#: steht im Protokoll und nicht hier: Der Text einer fremden Ausnahme trägt Pfade und Englisch.
SATZ_UNERWARTET = (
    "Das Laden ist an einem unerwarteten Fehler gescheitert. Nächster Schritt: noch einmal "
    "laden. Bleibt der Fehler, die Einrichtung mit «visbox --selbsttest» prüfen; die "
    "Einzelheiten stehen im Protokoll von Visbox.")


def satz_angefangen(mappe, datei: str, ganz: bool) -> str:
    """Der Satz zu einer Mappe, in der das Laden abgebrochen wurde (A1406)."""
    return (f"In der Mappe «{Path(mappe).name}» wurde das Laden von «{datei}» nicht fertig, "
            f"wahrscheinlich wurde Visbox dabei beendet. Gelöscht ist nichts. Nächster Schritt: "
            + ("die Datei noch einmal laden, sie liegt schon in der Mappe." if ganz else
               "die Datei noch einmal laden; in der Mappe liegt nur ein Teil davon."))


#: Der Satz, wenn der Arbeitsspeicher nicht reicht.
SATZ_SPEICHER = (
    "Dieses Modell ist zu gross für den Arbeitsspeicher dieses Rechners. Nächster "
    "Schritt: andere Programme schliessen oder ein kleineres Modell ausgeben, zum "
    "Beispiel geschossweise oder ohne Möblierung, und noch einmal laden.")
#: Woran ein Mangel an Arbeitsspeicher in der Diagnose zu erkennen ist (A1406). Fehlt er schon beim
#: Start, melden ihn der Kern oder die Rechenbibliothek, und die Umgebung sieht unvollständig aus.
_SPEICHER_AUS = re.compile(r"MemoryError|bad_alloc|Cannot allocate memory|\[Errno 12\]|"
                           r"failed to map segment|Memory allocation still failed")
#: Woran ein fehlender Teil des Umwandlers zu erkennen ist: Paket, Bibliothek oder Python selbst.
_TEIL_FEHLT = re.compile(r"\b(?:ModuleNotFound|Import)Error\b|module '[\w.]+' has no attribute|"
                         r"error while loading shared libraries")

#: Zeilen, die keine Diagnose sind, sondern Rauschen eines Programms.
_RAUSCHEN = re.compile(r"Exception ignored|Warning|\(keine Ausgabe\)|\.py\b|^None$|^File ")
#: Wo ein Plattenpfad beginnt: ``/…``, ``~/…``, ``./…``, ``C:\\…``, ``\\\\Rechner…``.
_PFADANFANG = r"(?<![\w.])(?:~|\.{1,2}|[A-Za-z]:)?[/\\]"


def _grund(text: str, name: str) -> str:
    """Die erste brauchbare Zeile aus der Meldung eines Runners, Pfade auf den Dateinamen
    gekürzt. Leer, wenn keine da ist: lieber kein Grund als ein zufälliger."""
    for zeile in text.split("Traceback")[0].splitlines():
        # «RuntimeError: Error: …» — der Name der Ausnahme sagt dem Menschen nichts.
        zeile = re.sub(r"^\s*(?:(?:\w*(?:Error|Exception)|Python):\s*)+", "", zeile).strip()
        if not zeile or _RAUSCHEN.search(zeile):
            continue
        # Drei Schritte, weil Ordnernamen Leerzeichen haben: bis zum bekannten Dateinamen,
        # sonst bis zum Anführungszeichen, sonst bis zum letzten Schrägstrich der Zeile.
        zeile = re.sub(_PFADANFANG + ".*" + re.escape(name), lambda _: name, zeile)
        zeile = re.sub(r"(['\"])[^'\"]*[/\\]([^'\"/\\]*)\1", r"\2", zeile)
        zeile = re.sub(_PFADANFANG + r"(?:.*[/\\])?", "", zeile)
        return "" if re.search(r"[/\\]", zeile) else zeile[:200].rstrip(" .")
    return ""


def _wieder_holen(variable: str, was: str) -> str:
    """Wie ein fehlender oder unvollständiger Umwandler wiederkommt: der Befehl, der ihn holt, und
    danach Neustart und Selbsttest (A1406). Eine eigene Einstellung geht dem Geholten vor; ihren
    Namen nennt der Selbsttest."""
    from aiimaging import start  # noqa: PLC0415 — nur hier gebraucht

    holen = f"im Terminal «{start.BEFEHL_BAUSTEINE}» starten, das installiert {was}"
    if start._bausteine_holbar():
        if os.environ.get(variable) and variable not in start._GESETZTE_ORTE:
            holen = f"die eigene Einstellung entfernen, die der Selbsttest nennt, und {holen}"
    else:
        holen = (f"{was} von Hand installieren («{start.BEFEHL_BAUSTEINE}» holt sie nur unter Linux "
                 f"auf einem 64-Bit-Rechner von Intel oder AMD)")
    return (f"Nächster Schritt: {holen}; danach Visbox neu starten und mit «visbox --selbsttest» "
            f"prüfen.")


def satz_zum_fehlschlag(modell, fehler: BaseException) -> str:
    """Der Satz für «Anlegen» und den Modell-Knoten, wenn die Umwandlung gar nicht zu einem
    Bericht kam.

    Er nennt das fehlende Teil und den nächsten Schritt und **keinen Plattenpfad**: Die
    Meldungen aus :mod:`aiimaging.seams` tragen Pfade und Tracebacks. Ob das Werkzeug
    fehlt, wird hier nachgesehen statt aus dem Fehlertext geraten, ausser es lief schon.
    """
    from aiimaging import heimstand, start  # noqa: PLC0415 — beide laden dieses Modul mit

    # Der 3DM-Weg fasst jeden Fehlschlag schon selbst in seinen Satz (A1209).
    if weg_fuer_endung(Path(modell).suffix) == WEG_3DM and isinstance(fehler, ImporteurError):
        return str(fehler)
    if isinstance(fehler, seams.IfcAbbruch):
        return str(fehler)                 # schon der Satz für den Menschen (A1383)
    name = Path(modell).name
    teil, finde, nachsehen, was, variable = {
        WEG_IFC: ("der IFC-Umgebung", seams.finde_ifc_python, heimstand.ifc_umgebung,
                  "ein Zusatz von Visbox, die IFC-Umgebung", "AIIMAGING_IFC_PYTHON"),
        WEG_BLENDER: ("Blender", seams.finde_blender, heimstand.blender,
                      "das Programm Blender", "AIIMAGING_BLENDER"),
    }.get(weg_fuer_endung(Path(modell).suffix), (None,) * 5)
    selbsttest = "mit «visbox --selbsttest» prüfen"
    werkzeug = None
    # Ein Lauf mit Rückgabewert, Bericht oder Fristablauf beweist, dass das Werkzeug da ist.
    diagnose = re.search(r"fehlgeschlagen \(Code -?\d+\):\s*(.*)", str(fehler), re.DOTALL)
    lief = (diagnose or str(fehler).startswith("Runner lieferte kein JSON")
            or isinstance(fehler, (ImporteurError, subprocess.TimeoutExpired)))
    if teil is not None and not lief:
        try:
            werkzeug = finde()
        except seams.SeamError:
            return f"Zum Umwandeln dieser Datei fehlt {was}. {_wieder_holen(variable, was.split(', ')[-1])}"
        if not nachsehen()["da"]:
            if variable in start._GESETZTE_ORTE:       # von Visbox geholt und nicht mehr da
                return (f"Zum Umwandeln dieser Datei fehlt {was}. "
                        f"{_wieder_holen(variable, was.split(', ')[-1])}")
            return (f"{teil.replace('der ', 'Die ')} ist eingestellt, aber das Programm fehlt am "
                    f"eingestellten Ort oder lässt sich nicht starten. Nächster Schritt: im "
                    f"Terminal «visbox --selbsttest» starten. Der Selbsttest nennt die "
                    f"Einstellung; sie berichtigen, oder sie entfernen und «{start.BEFEHL_BAUSTEINE}» "
                    f"starten, und danach Visbox neu starten.")
    if isinstance(fehler, subprocess.TimeoutExpired):
        return (f"Die Umwandlung hat das Zeitlimit überschritten und wurde abgebrochen. "
                f"Nächster Schritt: ein kleineres Modell ausgeben, zum Beispiel ohne "
                f"Möblierung, und noch einmal laden. Bleibt der Fehler, die Einrichtung "
                f"{selbsttest}.")
    if isinstance(fehler, OSError) and werkzeug is not None and fehler.filename == werkzeug:
        return (f"Die Umwandlung mit {teil} ist gescheitert, das Programm startet nicht. "
                f"Nächster Schritt: es neu installieren, dann Visbox neu starten und "
                f"{selbsttest}.")
    # Auch ein Fehler der Platte, den der Umwandler meldet (A1383): Dort hilft Platz und nicht,
    # die Datei neu auszugeben.
    gemeldet = re.search(r"\[Errno (\d+)\]", diagnose.group(1)) if diagnose else None
    if ((diagnose and _SPEICHER_AUS.search(diagnose.group(1)))
            or getattr(fehler, "errno", None) == errno.ENOMEM):
        return SATZ_SPEICHER
    if isinstance(fehler, OSError) or teil is None or gemeldet:
        nummer = int(gemeldet.group(1)) if gemeldet else getattr(fehler, "errno", None)
        ursache = {errno.ENOSPC: ": Der Speicherplatz ist voll",
                   errno.EDQUOT: ": Der Speicherplatz ist voll",
                   errno.EACCES: ": Visbox hat dort keine Rechte",
                   errno.EPERM: ": Visbox hat dort keine Rechte",
                   errno.EROFS: ": Visbox darf dort nicht schreiben",
                   }.get(nummer, "")
        return (f"Das Modell liess sich nicht lesen oder ablegen{ursache}. Nächster Schritt: "
                f"freien Platz und Rechte des Projektordners prüfen und noch einmal laden.")
    satz = str(fehler)
    kopf = f"Blender konnte {name} nicht lesen"
    if isinstance(fehler, ImporteurError) and satz.startswith(kopf + ": "):
        grund = _grund(satz[len(kopf) + 2:], name)
        return f"{kopf}: {grund}" if grund else f"{kopf}. {NEU_AUSGEBEN}"
    # Eine Diagnose gibt es nur aus dem Bericht des IFC-Runners. Schrieb Blender keinen
    # Bericht, ist sein Ausgabetext zufällig («Read prefs: …») und kein Befund.
    grund = _grund(diagnose.group(1), name) if diagnose else ""
    if diagnose and teil == "der IFC-Umgebung":
        # A1354: «beschädigt» nur, wenn der Leser an der Datei scheiterte; fehlt ein Paket oder kennt
        # er die Fassung nicht (A1406), ist sie heil. Einen kaputten Kopf meldet er als «parse» oder
        # als nackte Schlüsselzahl; die schreibt er beim Aufräumen auch nach einer fremden Fassung.
        text = diagnose.group(1)
        if _TEIL_FEHLT.search(text):
            return (f"Die IFC-Umgebung ist unvollständig, mit der Datei hat das nichts zu tun. "
                    f"{_wieder_holen(variable, 'die fehlenden Teile')}")
        fassung = re.search(r"Unsupported schema:[ \t]*([A-Za-z0-9_]{1,40})?", text)
        if fassung:
            genannt = f"der Fassung {fassung.group(1).upper()}" if fassung.group(1) else "einer Fassung"
            return (f"Diese IFC ist in {genannt} geschrieben, und die liest Visbox nicht. Nächster "
                    f"Schritt: das Modell im CAD als IFC4 oder IFC2x3 neu ausgeben, oder als glTF 2.0 "
                    f"(.glb), und noch einmal laden.")
        if re.search(r"\bparse\b|\bKeyError: \d+", text):
            grund = f"Die Datei ist beschädigt oder unvollständig{f' ({grund})' if grund else ''}"
        elif "keine Geometrie" in grund:
            grund = f"In der Datei steht kein Bauteil mit einer Form ({grund})"
        else:
            grund = ""                             # fremder Programmtext, der steht im Protokoll
        if not grund and re.match(r"IFC→glb fehlgeschlagen \(Code -\d+\)", str(fehler)):
            # ABGESTÜRZT, ohne ein Wort dazu: Der Speicher ist möglich und nicht belegt.
            return ("Die Umwandlung ist mitten in der Arbeit abgestürzt. Das kann am Arbeitsspeicher "
                    "liegen oder an einem Bauteil der Datei. Nächster Schritt: andere Programme "
                    "schliessen und noch einmal laden. Bleibt der Fehler, das Modell im CAD kleiner "
                    "neu ausgeben, zum Beispiel geschossweise oder ohne Möblierung.")
    return (f"Die Umwandlung mit {teil} ist gescheitert.{f' Befund: {grund}.' if grund else ''} "
            f"{NEU_AUSGEBEN} Bleibt der Fehler, die Einrichtung {selbsttest}.")
