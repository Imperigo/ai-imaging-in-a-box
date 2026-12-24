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
import errno
import html
import json
import os
import re
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path
from urllib.parse import unquote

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
    hier ein zweites Mal, weil dieser Prozess das Produkt nicht importiert. Was schon als Text
    hinausführt, wird nicht angefasst (A1524)."""
    try:
        wurzel, kurz = Path(ordner).resolve(), Path(os.path.normpath(os.path.abspath(ziel)))
        if not any(kurz.is_relative_to(w) for w in (wurzel, Path(os.path.abspath(ordner)))):
            return True
        return not all(Path(z).resolve().is_relative_to(wurzel) for z in (ziel, kurz))
    except (OSError, ValueError, RuntimeError):
        return True


def _bilder_von_draussen(ordner, *auch) -> int:
    """Jedes Bild entfernen, das ausserhalb von ``ordner`` liegt, und zählen (A1492).

    Eingebettete Bilder kamen aus der Datei selbst und bleiben. Gezählt wird der Verweis, nicht
    ob es die Datei dort gibt: Auch das wäre eine Auskunft über diesen Rechner. ``auch`` nennt den
    zweiten Ordner, wenn eine Kopie gelesen wird.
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
        if any(all(_liegt_draussen(w, o) for o in (ordner, *auch)) for w in wege):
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


#: ``http:``, ``file:``, ``C:`` … Auch unter Linux nie ein Name neben der Datei.
_SCHEMA = re.compile(r"\s*[A-Za-z][A-Za-z0-9+.\-]*:")


def _fuehrt_hinaus(verweis: str, von, ordner) -> bool:
    return bool(_SCHEMA.match(verweis)) or any(
        _liegt_draussen(os.path.join(von, v), ordner) for v in (verweis, verweis.replace("\\", "/")))


class _Bildsuche:
    """Ersetzt Blenders Bildsuche für FBX und X3D (A1524): gesucht wird nur im Ordner der Datei.

    Blenders eigene probiert den Pfad aus der Datei zuerst, also auch auf diesem Rechner und im
    Netz. Für jedes nicht gefundene Bild steht ein Platzhalter, in den ein eingebettetes noch
    hineinkommt; :meth:`raeume_auf` zählt und entfernt, was leer blieb.
    """

    def __init__(self, ordner: Path):
        self.ordner, self.leer = ordner, []

    def __call__(self, imagepath, dirname="", **_):
        weg = os.fsdecode(imagepath) if isinstance(imagepath, bytes) else str(imagepath)
        weg = weg.strip().strip('"')
        von = dirname or str(self.ordner)
        name = re.split(r"[/\\]", weg)[-1]
        draussen = _fuehrt_hinaus(weg, von, self.ordner)
        kandidaten = [] if draussen else [os.path.join(von, w) for w in (weg, weg.replace("\\", "/"))]
        for kandidat in [*kandidaten, os.path.join(self.ordner, name), *self._im_ordner(name)]:
            if name and not _liegt_draussen(kandidat, self.ordner) and os.path.isfile(kandidat):
                try:
                    return bpy.data.images.load(kandidat)
                except RuntimeError:
                    break
        bild = bpy.data.images.new(name or "Bild", 1, 1)
        # Im leeren Arbeitsordner: Neben der Datei kann unter diesem Namen eine Verknüpfung hinaus liegen.
        bild.filepath, bild.source = os.path.join(os.getcwd(), name or "Bild"), "FILE"
        bild["fehlt"] = "weg" if draussen else "fehlt"
        self.leer.append(weg)
        return bild

    def _im_ordner(self, name):
        for ordner, _, dateien in os.walk(self.ordner):
            yield from (os.path.join(ordner, d) for d in dateien if d.lower() == name.lower())

    def raeume_auf(self) -> dict:
        zahl = {"weg": 0, "fehlt": 0}
        for bild in list(bpy.data.images):
            if "fehlt" in bild and not bild.packed_file:
                zahl[bild["fehlt"]] += 1
                bpy.data.images.remove(bild)
        return zahl


# ── USD (A1524) ─────────────────────────────────────────────────────────────────────────
#
# Jede Ebene wird EINZELN geöffnet, ohne das, was sie nennt. Erst wenn alle Verweise drinnen
# bleiben, liest Blender die Datei. Führt nur ein Bild hinaus, liest es eine Kopie ohne dieses.

_USD_EBENE = (".usd", ".usda", ".usdc", ".usdz")
#: Endungen, bei denen USD den Inhalt als Teil der Szene liest, nicht als Bild.
_USD_TEIL = (*_USD_EBENE, ".mtlx", ".abc", ".sdf")


class _UsdHalt(Exception):
    """Die Datei wird nicht gelesen; der Text ist der Satz dazu."""


def _pfade(wert, tun, Sdf):
    """``tun(Pfad, ist_teil)`` für jeden Dateiverweis in einem Wert; der neue Wert, ``None``: gleich."""
    if isinstance(wert, Sdf.AssetPath):
        neu = tun(wert.path, wert.path.lower().endswith(_USD_TEIL)) if wert.path else wert.path
        return None if neu == wert.path else Sdf.AssetPath(neu)
    if isinstance(wert, Sdf.AssetPathArray) or isinstance(wert, (list, tuple)):
        neu = [_pfade(w, tun, Sdf) for w in wert]
        if all(n is None for n in neu):
            return None
        neu = [w if n is None else n for w, n in zip(wert, neu)]
        return Sdf.AssetPathArray(neu) if isinstance(wert, Sdf.AssetPathArray) else neu
    if isinstance(wert, dict):
        neu = {k: _pfade(w, tun, Sdf) for k, w in wert.items()}
        return None if all(n is None for n in neu.values()) else {
            k: w if neu[k] is None else neu[k] for k, w in wert.items()}
    return None


def _ebene_durchgehen(ebene, tun, Sdf) -> bool:
    """Jeden Dateiverweis einer Ebene ``tun`` zeigen und ersetzen, was es zurückgibt. Geändert?

    Auch in nicht gewählten Varianten, Zeitfolgen und Clips: Durchgegangen wird, was in der Datei
    steht, nicht was gerade gilt.
    """
    geaendert = False
    neu = [tun(p, True) or p for p in ebene.subLayerPaths]        # leer darf hier nichts werden
    if neu != list(ebene.subLayerPaths):
        ebene.subLayerPaths[:] = neu
        geaendert = True
    orte = []
    ebene.Traverse(Sdf.Path.absoluteRootPath, orte.append)
    for ort in orte:
        spez = ebene.pseudoRoot if ort == Sdf.Path.absoluteRootPath else ebene.GetObjectAtPath(ort)
        if spez is None:
            continue
        for name in spez.ListInfoKeys():
            if name in ("subLayers", "subLayerOffsets", "timeSamples"):     # siehe oben und unten
                continue
            wert = spez.GetInfo(name)
            if name in ("references", "payload"):
                for liste in ("explicitItems", "addedItems", "prependedItems", "appendedItems",
                              "deletedItems", "orderedItems"):
                    eintraege = list(getattr(wert, liste))
                    anders = [type(e)(assetPath=tun(e.assetPath, True) or e.assetPath, primPath=e.primPath,
                                      layerOffset=e.layerOffset) if e.assetPath else e for e in eintraege]
                    if anders != eintraege:
                        setattr(wert, liste, anders)
                        spez.SetInfo(name, wert)
                        geaendert = True
                continue
            if name == "clips":
                for satz in wert.values():
                    vorlage = satz.get("templateAssetPath") if isinstance(satz, dict) else None
                    if vorlage:
                        tun(str(vorlage), True)
            ersatz = _pfade(wert, tun, Sdf)
            if ersatz is not None:
                spez.SetInfo(name, ersatz)
                geaendert = True
        for zeit in ebene.ListTimeSamplesForPath(ort) if ort.IsPropertyPath() else ():
            ersatz = _pfade(ebene.QueryTimeSample(ort, zeit), tun, Sdf)
            if ersatz is not None:
                ebene.SetTimeSample(ort, zeit, ersatz)
                geaendert = True
    return geaendert


def _usdz_pruefen(datei: Path, name: str, Sdf) -> None:
    """Ein USDZ neben der Datei darf nur nennen, was in ihm steckt."""
    halt = _UsdHalt(f"{name} nennt ein Archiv, das auf Dateien ausserhalb verweist. Visbox liest nur, was "
                    f"in der Datei selbst oder neben ihr liegt.")

    def tun(verweis, _):
        if (_SCHEMA.match(verweis) or verweis.startswith(("/", "\\", "`"))
                or ".." in re.split(r"[/\\]", verweis) or ".usdz" in verweis.lower()):
            raise halt
        return verweis
    try:
        with zipfile.ZipFile(datei) as archiv:
            namen = archiv.namelist()
    except (zipfile.BadZipFile, OSError):
        raise halt from None
    for eintrag in namen:
        if eintrag.lower().endswith((".usdz", ".mtlx")):
            raise halt
        if eintrag.lower().endswith(_USD_EBENE):
            ebene = Sdf.Layer.FindOrOpen(f"{datei}[{eintrag}]")
            if ebene is not None:
                _ebene_durchgehen(ebene, tun, Sdf)


def _mtlx_pruefen(datei: Path, name: str, ordner: Path) -> None:
    if _bindet_ein(str(datei)):
        raise _UsdHalt(f"{name} nennt eine MaterialX-Datei, die weitere Dateien einbindet. Das liest Visbox nicht.")
    text = html.unescape(datei.read_bytes().replace(b"\0", b"").decode("utf-8", "replace"))
    if "<!ENTITY" in text or any(_fuehrt_hinaus(w, datei.parent, ordner) for paar in re.findall(
            r"""(?:value|fileprefix)\s*=\s*(?:"([^"]*)"|'([^']*)')""", text) for w in paar if w.strip()):
        raise _UsdHalt(f"{name} nennt eine MaterialX-Datei, die auf Dateien ausserhalb verweist. Visbox liest "
                       f"nur, was in der Datei selbst oder neben ihr liegt.")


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


#: So viel sucht Visbox für eine USD höchstens (A1562): je Name hundert Schritte, je Datei im Ordner einer bei Kacheln.
#: Das reicht für 20 000 Bilder und ist in Sekunden getan.
SUCHE_HOECHSTENS = 2_000_000
#: Ein Name, unter dem USD einen Teil der Szene läse: am Ende, vor einem Eintrag im Archiv oder vor Angaben.
_TEIL_NAME = re.compile(r"\.(?:usd[acz]?|mtlx|abc|sdf)(?:[\s.]*$|[\[:])", re.IGNORECASE)


def _gibt_es(frage) -> bool:
    """``pfad.is_file`` oder ``pfad.is_dir``. Fasst das Dateisystem den Namen nicht, gibt es ihn nicht (A1562)."""
    try:
        return frage()
    except OSError as fehler:
        if fehler.errno != errno.ENAMETOOLONG:
            raise
        return False


class _Suche:
    """Was neben der Datei liegt. Jeder Ordner wird einmal gelesen und jede Datei einmal beurteilt."""

    def __init__(self, ordner: Path):
        self.ordner, self.rest, self.zuviel = ordner, SUCHE_HOECHSTENS, False
        self.inhalt: dict[Path, list[str]] = {}
        self.bilder: dict[Path, bool] = {}
        self.gefunden: dict[tuple, tuple[Path, list[Path]] | None] = {}

    def _reicht(self, schritte: int) -> bool:
        self.rest -= schritte
        self.zuviel = self.zuviel or self.rest < 0
        return self.rest >= 0

    def kacheln(self, datei: Path) -> list[Path] | None:
        """Was zu einem Namen mit Platzhalter («holz.<UDIM>.png», «teil.#.usd») im Ordner liegt. ``None``: zu viel."""
        if len(datei.name) > 1000:                          # so lang ist kein Dateiname
            return []
        von = datei.parent
        if von not in self.inhalt:
            self.inhalt[von] = os.listdir(von) if _gibt_es(von.is_dir) else []
        if not self._reicht(len(self.inhalt[von])):
            return None
        # Stück um Stück und nie zurück: Viele Platzhalter in einem Namen kosten so nicht mehr als einer.
        vorn, *mitte = re.split(r"<[^>]*>|#+", datei.name)
        hinten = mitte.pop() if mitte else None

        def passt(name: str) -> bool:
            if hinten is None:
                return name == vorn
            if len(name) < len(vorn) + len(hinten) or not name.startswith(vorn) or not name.endswith(hinten):
                return False
            stelle, ende = len(vorn), len(name) - len(hinten)
            for stueck in mitte:
                stelle = name.find(stueck, stelle, ende)
                if stelle < 0:
                    return False
                stelle += len(stueck)
            return True
        return [von / name for name in self.inhalt[von] if passt(name)]

    def _bild(self, datei: Path) -> bool:
        if datei not in self.bilder:
            self.bilder[datei] = (_gibt_es(lambda: not datei.is_symlink() and datei.is_file())
                                  and not _liegt_draussen(datei, self.ordner) and _ist_bild(datei))
        return self.bilder[datei]

    def bild_daneben(self, ziel: str, von: Path) -> tuple[Path, list[Path]] | None:
        """Das gleichnamige Bild neben der Ebene, die ``ziel`` nennt, oder neben dem Modell (A1562): sein Ort und
        die Dateien dazu. Vom fremden Pfad zählt nur der letzte Teil. Eine Verknüpfung gilt nicht, und das wird
        geprüft, bevor ihr jemand folgt."""
        namen = tuple(dict.fromkeys(re.split(r"[/\\]", z)[-1].strip() for z in (ziel, unquote(ziel))))
        if (namen, von) not in self.gefunden:
            self.gefunden[namen, von] = self._bild_daneben(namen, von) if self._reicht(100) else None
        return self.gefunden[namen, von]

    def _bild_daneben(self, namen, von: Path) -> tuple[Path, list[Path]] | None:
        for name in namen:
            if len(name) > 1000:                            # so lang ist kein Dateiname
                return None
            klar, vorher = name, None
            while klar != vorher:
                klar, vorher = unquote(klar), klar
            # Aufgelöst kann aus dem Bild ein Teil der Szene werden («clip%2Eusda»). Den hätte niemand geprüft.
            if _TEIL_NAME.search(klar):
                return None
        for ort in dict.fromkeys((von, self.ordner)):
            for name in namen:
                if name in ("", ".", "..") or "\0" in name or _SCHEMA.match(name):
                    continue
                dateien = self.kacheln(ort / name) if "<" in name else [ort / name]
                if dateien and all(map(self._bild, dateien)):
                    return ort / name, dateien
        return None


def _herkunft(verweis: str, von: Path) -> str:
    """Der Ordner, den ``verweis`` nennt, damit zwei gleiche Namen von verschiedenen Orten auffallen."""
    klar = re.sub(r"^file:/*", "", unquote(verweis).strip().replace("\\", "/"), flags=re.IGNORECASE).rpartition("/")[0]
    fest = klar.startswith("/") or _SCHEMA.match(klar)
    return os.path.normpath(klar if fest else os.path.join(von, klar)).lstrip("/").casefold()


def _usd_vorbereiten(pfad: Path, buehne: Path) -> tuple[Path, int, list[str], dict]:
    """``(was Blender liest, Bilder von draussen, fehlende Bilder, was der Bericht dazu nennt)``.

    Raises:
        _UsdHalt: Ein Teil der Szene käme von ausserhalb, oder es lässt sich nicht prüfen.
    """
    try:
        from pxr import Sdf
    except ImportError:
        raise _UsdHalt("Diese Blender-Fassung kann nicht prüfen, welche Dateien eine USD nachlädt.") from None
    ordner = pfad.parent
    ebenen, offen, neben = {}, [pfad], set()
    weg, fehlt, teile, ersetzt = set(), set(), set(), {}
    suche, geurteilt = _Suche(ordner), {}

    def ersatz(verweis: str, ziel: str, ist_teil: bool, von: Path, wohin: set) -> str:
        """Was so nicht mitkommt: Für ein Bild gilt das daneben (A1562), für einen Teil nichts."""
        nah = None if ist_teil else suche.bild_daneben(ziel, von)
        if nah is None:
            wohin.add(verweis)
            return ""
        neben.update(nah[1])
        ersetzt.setdefault(nah[0], set()).add(_herkunft(ziel, von))
        return "./" + os.path.relpath(nah[0], von).replace(os.sep, "/")

    def beurteile(verweis: str, ist_teil: bool, von: Path) -> str:
        if (verweis, ist_teil, von) not in geurteilt:       # derselbe Verweis steht oft tausendfach da
            geurteilt[verweis, ist_teil, von] = urteil(verweis, ist_teil, von)
        return geurteilt[verweis, ist_teil, von]

    def urteil(verweis: str, ist_teil: bool, von: Path) -> str:
        # «teil.usda:SDF_FORMAT_ARGS:a=b» ist die Datei «teil.usda».
        ziel = re.sub(r"(\.usdz)\[.*", r"\1", verweis.partition(":SDF_FORMAT_ARGS:")[0],
                      flags=re.DOTALL | re.IGNORECASE)
        ist_teil = ist_teil or ziel.lower().endswith(_USD_TEIL) and not ziel == verweis
        if verweis.startswith("`"):
            raise _UsdHalt(f"{pfad.name} nennt eine Datei über eine Formel. Das liest Visbox nicht.")
        if _fuehrt_hinaus(ziel, von, ordner):
            return ersatz(verweis, ziel, ist_teil, von, teile if ist_teil else weg)
        datei = Path(os.path.normpath(von / ziel))
        if "<" in ziel or "#" in ziel and ist_teil:         # Kacheln und Zeitfolgen: viele Dateien
            nah = suche.kacheln(datei)
            if nah is None:
                raise _UsdHalt(f"{pfad.name} nennt zu viele Dateien mit Platzhalter, um sie zu prüfen.")
        else:
            nah = [datei] if _gibt_es(datei.is_file) else []
        if any(_liegt_draussen(n, ordner) for n in nah):
            return ersatz(verweis, ziel, ist_teil, von, teile if ist_teil else weg)
        if not nah and not ist_teil:                        # Blender suchte es sonst im Arbeitsordner
            return ersatz(verweis, ziel, False, von, fehlt)
        if not nah and not ziel.startswith(("./", "../")) and os.path.normpath(ziel).startswith(".."):
            teile.add(verweis)                              # ebenso, von dort führt «..» irgendwohin
        for n in nah:
            if n.suffix.lower() in _USD_EBENE:
                offen.append(n)
            else:
                neben.add(n)
                if n.suffix.lower() == ".mtlx":
                    _mtlx_pruefen(n, pfad.name, ordner)
        if os.path.isabs(verweis):                          # in der Kopie gilt der Platz daneben
            return "./" + os.path.relpath(datei, von).replace(os.sep, "/") + verweis[len(ziel):]
        return verweis

    while offen:
        datei = offen.pop()
        if datei in ebenen:
            continue
        if len(ebenen) > 10_000:
            raise _UsdHalt(f"{pfad.name} besteht aus zu vielen Teilen, um sie zu prüfen.")
        if datei.suffix.lower() == ".usdz":
            _usdz_pruefen(datei, pfad.name, Sdf)
            ebenen[datei] = None
            continue
        try:
            ebene = Sdf.Layer.FindOrOpen(str(datei))
        except Exception:                                   # was USD nicht lesen kann, liest Blender auch nicht
            ebene = None
        ebenen[datei] = ebene
        if ebene is not None:
            ebene.SetPermissionToSave(False)
            _ebene_durchgehen(ebene, lambda v, teil, von=datei.parent: beurteile(v, teil, von), Sdf)
    if teile:
        raise _UsdHalt(
            f"{pfad.name} holt Teile aus {'einer Datei' if len(teile) == 1 else f'{len(teile)} Dateien'} "
            f"ausserhalb ihres Ordners. Visbox liest nur, was in der Datei selbst oder neben ihr liegt.")
    if not weg and not fehlt and not ersetzt:
        ebenen.clear()
        return pfad, 0, [], {}
    kopien = buehne / "kopie"
    for datei, ebene in ebenen.items():
        ziel = kopien / datei.relative_to(ordner)
        ziel.parent.mkdir(parents=True, exist_ok=True)
        if ebene is None:
            neben.add(datei)
        elif not ebene.Export(str(ziel)):
            raise _UsdHalt(f"{pfad.name} liess sich nicht ohne die fremden Bilder lesen.")
    for datei in neben:
        ziel = kopien / datei.relative_to(ordner)
        if not ziel.exists():
            ziel.parent.mkdir(parents=True, exist_ok=True)
            try:
                os.link(datei.resolve(), ziel)
            except OSError:
                shutil.copyfile(datei, ziel)
    return kopien / pfad.name, len(weg), sorted(fehlt), {
        "bilder_gleich_namen": sorted(ort.name for ort, woher in ersetzt.items() if len(woher) > 1),
        "bilder_zuviel": suche.zuviel}


def importiere(quelle: str, glb: str, ohne_material: bool = False, ordner=None) -> dict:
    """Eine Datei importieren und als glb schreiben. Gibt den Bericht zurück.

    ``ordner`` ist der Ordner des Modells, wenn ``quelle`` eine Kopie davon ist (A1524).
    """
    quelle, glb = os.path.abspath(quelle), os.path.abspath(glb)
    ordner = Path(os.path.abspath(ordner or os.path.dirname(quelle)))
    with tempfile.TemporaryDirectory() as buehne:
        # EIN LEERER ARBEITSORDNER: Was Blender neben der Datei nicht findet, sucht es unter demselben
        # Namen dort, wo die Visbox gestartet wurde.
        leer, vorher = Path(buehne, "leer"), os.getcwd()
        leer.mkdir()
        os.chdir(leer)
        try:
            return _importiere(Path(quelle), glb, ohne_material, ordner, Path(buehne))
        finally:
            os.chdir(vorher)                                # Windows löscht keinen Ordner, in dem jemand steht


def _importiere(pfad: Path, glb: str, ohne_material: bool, ordner: Path, buehne: Path) -> dict:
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
    # EIN MODELL LIEST NUR SICH (A1492), UND GEPRÜFT WIRD VOR DEM LESEN (A1524).
    weg = fehlen = 0
    namen: list[str] = []
    dazu: dict = {}
    suche = None
    if operator_name == "wm.usd_import":
        try:
            pfad, weg, namen, dazu = _usd_vorbereiten(pfad, buehne)
            fehlen = len(namen)
        except _UsdHalt as halt:
            return {"status": "abgelehnt", "glb_path": None, "error": str(halt)}
    elif endung in (".fbx", ".x3d"):
        from bpy_extras import image_utils
        suche = image_utils.load_image = _Bildsuche(ordner)
    try:
        if endung in OHNE_ACHSE:
            operator(filepath=str(pfad), **ACHSEN_OHNE_DREHUNG)
        else:
            operator(filepath=str(pfad))
    except Exception as fehler:                      # Fehler als Bericht, nicht als Traceback
        return {"status": "error", "glb_path": None,
                "error": f"{type(fehler).__name__}: {fehler}"}

    if suche:
        leer = suche.raeume_auf()
        weg, fehlen = weg + leer["weg"], fehlen + leer["fehlt"]
    # Das zweite Netz: was trotzdem von ausserhalb kam, geht nicht in die glb.
    draussen = _usd_von_draussen(pfad) if operator_name == "wm.usd_import" else None
    if draussen:
        return {"status": "abgelehnt", "glb_path": None, "error": draussen}
    if ohne_material:
        _materialien_leeren()
    bilder_weg = weg + _bilder_von_draussen(ordner, pfad.parent)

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
            "ACHTUNG: Die Farben kommen nicht mit. Die Materialdatei (.mtl) liegt ausserhalb des "
            "Ordners der Datei oder nennt zu viele Bilder. OBJ und MTL in denselben Ordner legen oder als .glb ausgeben.")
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
        "bilder_weg": bilder_weg,                       # die Sätze dazu: `einlass.satz_bilder`
        "bilder_fehlen": fehlen,
        "bilder_fehlen_namen": [re.split(r"[/\\]", n)[-1] for n in namen],       # nur USD, nie ein Pfad (A1562)
        **dazu,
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
    ap.add_argument("--ordner", default=None)
    a = ap.parse_args(argv)

    try:
        bericht = importiere(a.quelle, a.glb, a.ohne_material, a.ordner)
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
