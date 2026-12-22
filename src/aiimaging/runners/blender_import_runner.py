#!/usr/bin/env python3
"""RUNNER — ein fremdes 3D-Format → glb. Läuft INNERHALB von Blender, nie im Produkt.

Warum dieses Skript ein eigener Prozess ist
-------------------------------------------
Blender steht unter GPL-2.0-or-later (Binär-Releases GPL-3.0-or-later). Ein ``import
bpy`` im Produkt-Environment zöge das strengere Linking-Argument nach sich und machte das
Produkt GPL. Regel 2 zieht die Grenze deshalb am **Prozessaufruf**:

    blender --background --python blender_import_runner.py -- <argumente>

Das ist GPL-rechtlich eine Aggregation. Blender bleibt GPL, der Apache-2.0-Code dieses
Projekts bleibt Apache-2.0.

**Dieses Modul darf aus ``aiimaging`` heraus niemals importiert werden** — ausserhalb von
Blender existiert ``bpy`` nicht, und innerhalb wäre der Import die verbotene Verbindung.
``tests/test_prozessgrenze.py`` erzwingt das.

Warum es diesen Runner überhaupt gibt
-------------------------------------
Bis zum 21.09.2026 kannte dieses Projekt **drei** Modellformate: ``glb``, ``gltf``,
``ifc``. Alles andere lief in :mod:`aiimaging.einlass` gegen eine höfliche Absage mit
einem Rat: *«Blender liest FBX und schreibt glTF: Datei → Exportieren → glTF 2.0.»*

Der Rat ist richtig und er ist eine Zumutung. Wer eine Software herunterlädt, die aus
einem Gebäudemodell Bilder macht, soll nicht zuerst ein zweites Programm installieren,
das sie selbst bereits aufruft.

    *Ein Werkzeug, das den Weg kennt und ihn dem Benutzer aufträgt, hat die Arbeit nicht
    getan, sondern verteilt.*

Was er tut, und was ausdrücklich nicht
--------------------------------------
Er **öffnet eine leere Szene**, importiert genau eine Datei, misst, und schreibt eine
glb. Er repariert nichts, er skaliert nichts, er dreht nichts zurecht. Was an der Datei
krumm ist, ist danach immer noch krumm — und steht im Bericht.

Der Bericht trägt dieselben Felder wie der IFC-Runner (``bbox``, ``n_elements``,
``n_triangles``), damit :mod:`aiimaging.konversionstreue` **beide** Wege mit demselben
Mass prüfen kann. Ein zweites Berichtsformat wäre eine zweite Wahrheit.

Aufruf (immer über :mod:`aiimaging.importeur`, nicht von Hand):
    blender --background --python blender_import_runner.py -- \
        --quelle <datei> --glb <ziel.glb> [--report <bericht.json>]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

import bpy                                                        # noqa: E402  (nur in Blender)


#: Endung → (Anzeigename, Name des Blender-Operators).
#:
#: **Nur Formate, die Blender von Haus aus liest.** Ein Format, für das ein Add-on
#: nachinstalliert werden müsste, gehört nicht hierher: Es liefe bei uns und bei der
#: Hälfte der Benutzerinnen nicht, und der Unterschied wäre von aussen unsichtbar.
IMPORTEURE: dict[str, tuple[str, str]] = {
    ".obj": ("Wavefront OBJ", "wm.obj_import"),
    ".fbx": ("Autodesk FBX", "import_scene.fbx"),
    ".dae": ("Collada", "wm.collada_import"),
    ".stl": ("STL", "wm.stl_import"),
    ".ply": ("Stanford PLY", "wm.ply_import"),
    ".usd": ("USD", "wm.usd_import"),
    ".usdc": ("USD (binär)", "wm.usd_import"),
    ".usda": ("USD (Text)", "wm.usd_import"),
    ".abc": ("Alembic", "wm.alembic_import"),
    ".x3d": ("X3D", "import_scene.x3d"),
    ".glb": ("glTF (binär)", "import_scene.gltf"),
    ".gltf": ("glTF", "import_scene.gltf"),
}

#: Formate, die **nur Dreiecke** tragen: keine Bauteile, keine Räume, keine Materialien.
#: Sie laufen durch, aber der Bericht sagt es — denn was hier fehlt, fehlt später der
#: Geometrie-QA, und dort sähe es nach einem Messfehler aus statt nach einer Eigenschaft
#: der Datei.
NUR_DREIECKE = (".stl", ".ply")


#: Formate, die **keine Hochachse tragen** und bei denen der Läufer darum keine behauptet.
#:
#: Eine OBJ kennt keine Achse; Rhino schreibt sie mit Z oben, SketchUp je nach Einstellung
#: mit Y oben. Mit Blenders Vorgabe (``up_axis="Y"``) las der Läufer jede OBJ als Y oben,
#: schrieb ihre Hüllbox in Blenders Z-oben-Achsen (Rhino-OBJ: Höhe 8,0 statt 3,2) und
#: meldete danach «Y» als Tatsache (Gegenlesen G-A1208). Jetzt liest er die Datei **ohne
#: Drehung** (die Achsen der Datei sind die Achsen von Blender), schreibt die glb ebenso
#: ungedreht und meldet **keine** Hochachse. Der Arbeitsgang fragt dann danach, statt Y zu
#: setzen.
OHNE_ACHSE = (".obj",)

#: Die Einheitsachsen für ein Format aus :data:`OHNE_ACHSE`: ausdrücklich keine Drehung
#: (wie ``blender_depth_stage.py``: ``forward_axis="Y"``, ``up_axis="Z"``).
ACHSEN_OHNE_DREHUNG = {"forward_axis": "Y", "up_axis": "Z"}


def _leere_szene() -> None:
    """Alles weg, was Blender beim Start mitbringt — Würfel, Kamera, Lampe.

    **Nicht kosmetisch.** Bliebe der Vorgabewürfel stehen, wanderte er in die glb, in die
    Hüllbox und damit in jede Kameraableitung. Ein zwei Meter grosser Würfel neben einem
    Gebäude verschiebt die Rahmung, und niemand sähe ihm an, woher er kommt.
    """
    bpy.ops.wm.read_factory_settings(use_empty=True)


def _operator(name: str):
    """Den Blender-Operator zu ``"wm.obj_import"`` holen, oder ``None``.

    Blender benennt Importeure zwischen Fassungen um (``import_mesh.stl`` hiess der
    STL-Weg bis 4.0, ``wm.stl_import`` heisst er seit 4.1). Ein fehlender Operator ist
    darum **kein Programmfehler**, sondern eine Auskunft über die vorhandene Fassung —
    und sie gehört in den Bericht, nicht in einen Traceback.
    """
    ziel = bpy.ops
    for teil in name.split("."):
        ziel = getattr(ziel, teil, None)
        if ziel is None:
            return None
    return ziel


def _masse() -> dict:
    """Hüllbox, Objektzahl und Dreieckszahl der geladenen Szene — in Metern, Z oben.

    Die Hüllbox wird aus den **Welt-Koordinaten** der Eckpunkte gerechnet, nicht aus den
    lokalen: Ein Objekt, das über seine Objekt-Transformation verschoben oder skaliert
    ist, steht sonst an der falschen Stelle in der Box. Genau das ist bei FBX aus
    CAD-Programmen der Regelfall.
    """
    minimum = [float("inf")] * 3
    maximum = [float("-inf")] * 3
    n_objekte = 0
    n_dreiecke = 0

    for obj in bpy.context.scene.objects:
        if obj.type != "MESH" or obj.data is None:
            continue
        n_objekte += 1
        netz = obj.data
        netz.calc_loop_triangles()
        n_dreiecke += len(netz.loop_triangles)
        for ecke in netz.vertices:
            welt = obj.matrix_world @ ecke.co
            for i in range(3):
                minimum[i] = min(minimum[i], welt[i])
                maximum[i] = max(maximum[i], welt[i])

    if n_objekte == 0 or minimum[0] == float("inf"):
        return {"bbox": None, "n_elements": n_objekte, "n_triangles": n_dreiecke}
    return {"bbox": [minimum, maximum], "n_elements": n_objekte, "n_triangles": n_dreiecke}


def _liegt_draussen(ziel, ordner) -> bool:
    """Liegt das wirkliche Ziel ausserhalb von ``ordner``? Dasselbe Mass wie ``einlass`` (A1492),
    hier ein zweites Mal, weil dieser Prozess das Produkt nicht importiert."""
    try:
        return not all(Path(z).resolve().is_relative_to(Path(ordner).resolve())
                       for z in (ziel, os.path.normpath(ziel)))
    except (OSError, ValueError, RuntimeError):
        return True


def _bilder_von_draussen(ordner) -> int:
    """Jedes Bild entfernen, das ausserhalb von ``ordner`` liegt, und zählen (A1492).

    Eingebettete Bilder kamen aus der Datei selbst und bleiben. Gezählt wird der Verweis, nicht
    ob es die Datei dort gibt: Auch das wäre eine Auskunft über diesen Rechner.
    """
    weg = 0
    daten = getattr(bpy, "data", None)               # die Nachbildung in A1208 hat keine Bilder
    for bild in list(daten.images) if daten else ():
        if bild.packed_file or bild.source in ("GENERATED", "VIEWER") or not bild.filepath:
            continue
        name = bpy.path.abspath(bild.filepath)
        wege = [name]
        if bild.source == "TILED":                   # ein Verweis, viele Dateien
            for kachel in bild.tiles:
                u, v = (kachel.number - 1001) % 10, (kachel.number - 1001) // 10
                wege.append(name.replace("<UDIM>", str(kachel.number))
                            .replace("<UVTILE>", f"u{u + 1}_v{v + 1}"))
        if any(_liegt_draussen(w, ordner) for w in wege):
            bpy.data.images.remove(bild)
            weg += 1
    return weg


def _materialien_leeren() -> None:
    """Jedes Material durch ein leeres mit demselben Namen ersetzen: Die Werte kamen aus einer
    Materialdatei ausserhalb. Der Name steht in der OBJ selbst und trägt die spätere Zuordnung."""
    for alt in list(bpy.data.materials):
        name = alt.name
        neu = bpy.data.materials.new("leer")
        alt.user_remap(neu)
        bpy.data.materials.remove(alt)
        neu.name = name
    for bild in list(bpy.data.images):
        bpy.data.images.remove(bild)


def _bindet_ein(weg: str) -> bool:
    """Holt eine MaterialX-Datei weitere? Ohne Nullzeichen gelesen gilt das auch in UTF-16."""
    return weg.lower().endswith(".mtlx") and b"include" in Path(weg).read_bytes().replace(b"\0", b"")


def _usd_von_draussen(pfad: Path) -> str | None:
    """Ein Satz, wenn eine USD ganze Teile aus Dateien ausserhalb holt (Ebenen, Archive)."""
    try:
        from pxr import Usd, UsdUtils
    except ImportError:
        return ("Diese Blender-Fassung kann nicht prüfen, welche Dateien eine USD nachlädt.")
    ebenen, beilagen, fehlt = UsdUtils.ComputeAllDependencies(str(pfad))
    buehne = Usd.Stage.Open(str(pfad))                # ohne den Namen sind ihre Ebenen schon weg
    wege = {e.realPath for e in [*ebenen, *buehne.GetUsedLayers()]}
    # Einzelne Bilder fallen beim Bilderfilter weg; ein Bild aus einem Archiv kommt gepackt.
    wege |= {str(b) for b in [*beilagen, *fehlt] if ".usdz[" in str(b).lower()}
    wege = {re.sub(r"(\.usdz)\[.*", r"\1", w, flags=re.DOTALL | re.IGNORECASE) for w in wege if w}
    # Was eine MaterialX-Datei einbindet, zählt USD nicht auf: siehe `_bindet_ein`.
    weg = sum(_liegt_draussen(w, pfad.parent) for w in wege)
    if not weg and any(_bindet_ein(w) for w in wege):
        return f"{pfad.name} nennt eine MaterialX-Datei, die weitere Dateien einbindet. Das liest Visbox nicht."
    return None if not weg else (
        f"{pfad.name} holt Teile aus {'einer Datei' if weg == 1 else f'{weg} Dateien'} ausserhalb "
        f"ihres Ordners. Visbox liest nur, was in der Datei selbst oder neben ihr liegt.")


def importiere(quelle: str, glb: str, ohne_material: bool = False) -> dict:
    """Eine Datei importieren und als glb schreiben. Gibt den Bericht zurück."""
    pfad = Path(quelle)
    endung = pfad.suffix.lower()
    if endung not in IMPORTEURE:
        return {"status": "error", "glb_path": None,
                "error": f"Kein Blender-Importeur für die Endung {endung!r}."}

    name, operator_name = IMPORTEURE[endung]
    operator = _operator(operator_name)
    if operator is None:
        return {"status": "error", "glb_path": None,
                "error": (f"Diese Blender-Fassung ({bpy.app.version_string}) kennt den "
                          f"Operator {operator_name!r} nicht. {name} ist damit hier nicht "
                          f"zu lesen.")}

    _leere_szene()
    try:
        if endung in OHNE_ACHSE:
            operator(filepath=str(pfad), **ACHSEN_OHNE_DREHUNG)
        else:
            operator(filepath=str(pfad))
    except Exception as fehler:                      # Fehler als Bericht, nicht als Traceback
        return {"status": "error", "glb_path": None,
                "error": f"{type(fehler).__name__}: {fehler}"}

    # EIN MODELL LIEST NUR SICH (A1492): was von ausserhalb kam, geht nicht in die glb.
    draussen = _usd_von_draussen(pfad) if operator_name == "wm.usd_import" else None
    if draussen:
        return {"status": "abgelehnt", "glb_path": None, "error": draussen}
    if ohne_material:
        _materialien_leeren()
    bilder_weg = _bilder_von_draussen(pfad.parent)

    gemessen = _masse()
    if gemessen["n_elements"] == 0:
        return {"status": "error", "glb_path": None, "error": (
            f"{name} gelesen, aber die Szene ist leer — keine einzige Fläche. Die Datei "
            f"trägt vermutlich nur Kurven, Punkte oder Hilfsgeometrie."), **gemessen}

    Path(glb).parent.mkdir(parents=True, exist_ok=True)
    # Eine Datei ohne Achse wird nicht auf Y oben gedreht: sonst stünde in der glb eine
    # Achse, die niemand gewusst hat. Die Zahlen bleiben, wie sie in der Datei standen.
    bpy.ops.export_scene.gltf(filepath=str(glb), export_format="GLB",
                              export_yup=endung not in OHNE_ACHSE, use_selection=False)

    warnungen = []
    if ohne_material:
        warnungen.append(
            "ACHTUNG: Die Farben kommen nicht mit, die Materialdatei (.mtl) liegt ausserhalb des "
            "Ordners der Datei. OBJ und MTL in denselben Ordner legen oder als .glb ausgeben.")
    if bilder_weg:
        warnungen.append(
            f"ACHTUNG: {'Ein Bild kommt' if bilder_weg == 1 else f'{bilder_weg} Bilder kommen'} "
            f"nicht mit, {'es liegt' if bilder_weg == 1 else 'sie liegen'} ausserhalb des Ordners "
            f"der Datei. Mit eingebetteten Bildern neu ausgeben, am besten als .glb.")
    if endung in NUR_DREIECKE:
        warnungen.append(
            f"{name} trägt nur Dreiecke — keine Bauteile, keine Räume, keine Materialien. "
            f"Die Geometrie-QA misst danach die Form, aber nichts trennt Bauwerk und "
            f"Gelände. Für eine Architektur-Visualisierung ist IFC oder glTF der bessere "
            f"Weg.")

    if endung in OHNE_ACHSE:
        hochachse = None
        bbox_note = ("bbox und glb stehen in den Achsen der Quelldatei, nichts gedreht. "
                     "Welche Achse oben ist, trägt die Datei nicht: sie muss angegeben "
                     "werden (up_axis).")
        warnungen.append(
            f"{name} trägt keine Hochachse. Die Geometrie bleibt in den Achsen der Datei; "
            f"beim Rechnen muss angegeben werden, welche oben ist (Rhino: Z, SketchUp: "
            f"je nach Export-Einstellung Y oder Z).")
    else:
        hochachse = "Y"
        bbox_note = ("bbox in den Metern der Quelldatei, Z oben — wie beim IFC-Runner. "
                     "Die glb selbst ist Y-up.")

    return {
        "status": "ok",
        "glb_path": str(glb),
        "quelle_format": name,
        "quelle_endung": endung,
        "blender": bpy.app.version_string,
        "up_axis": hochachse,
        "bbox_note": bbox_note,
        "warnungen": warnungen,
        "error": None,
        **gemessen,
    }


def main(argv=None) -> int:
    if argv is None:
        argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser(description="Fremdes 3D-Format → glb. Läuft in Blender.")
    ap.add_argument("--quelle", required=True)
    ap.add_argument("--glb", required=True)
    ap.add_argument("--report", default=None)
    ap.add_argument("--ohne-material", action="store_true")
    a = ap.parse_args(argv)

    try:
        bericht = importiere(a.quelle, a.glb, a.ohne_material)
    except Exception as fehler:                      # Fehler als Bericht, nicht als Traceback
        bericht = {"status": "error", "glb_path": None,
                   "error": f"{type(fehler).__name__}: {fehler}"}

    text = json.dumps(bericht, indent=2, ensure_ascii=False)
    if a.report:
        Path(a.report).parent.mkdir(parents=True, exist_ok=True)
        Path(a.report).write_text(text, encoding="utf-8")
    print(text)
    return 0 if bericht["status"] == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
