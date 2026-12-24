"""GLBBOX — die Hüllbox der gebauten Substanz, aus einer glb, ohne Blender.

Warum dieses Modul existiert
----------------------------
Der Schalter ``--kamera-huellbox`` ist seit dem 26.08.2026 durch die ganze Kette
verdrahtet, und seine Wirkung ist gemessen: Bauwerksanteil im Bild **0,0788 → 0,1730**,
Faktor 2,2 (``abholer.py``, am Aufrufort). Offen war nicht der Schalter, sondern die
**Herkunft der Box**. Drei Wege standen dort mit Preisschild:

* **(a) ein zweiter Blender-Lauf** — der erste liefert ``bbox_bauwerk``, der zweite rahmt
  danach. Rund **+40 s je Kamera**.
* **(b) ein leichter Läufer**, der die glb nur liest — *gab es nicht, geschätzt 1–2 s.*
* **(c) der IFC-Report** — auf dem gemessenen Fall falsch: Sein Typfilter ist
  ``("IfcSite",)``, die Geländeplatte ist ein ``IfcSlab`` namens ``Gelaende``.

Dies ist Weg (b), und die Schätzung war **um mehr als eine Zehnerpotenz zu pessimistisch**:
gemessen an einer echten Bestandsdatei mit 4771 Meshes und 25 MB liegt der ganze Durchgang
bei **0,06 s** (Datei lesen 0,02 s, Boxen rechnen 0,04 s). Das ist nicht die Hälfte von
(a), das ist sein Sechshundertstel.

Warum ohne jede Bibliothek — und warum das kein Geiz ist
--------------------------------------------------------
``pyproject.toml`` führt ``dependencies = []``. Der Kern dieses Projekts hat **keine
einzige Laufzeitabhängigkeit**, und das ist eine Lizenzentscheidung (Regel 1), keine
Sparsamkeit. Der naheliegende Griff wäre ``trimesh`` gewesen — es liegt im ``.venv-ifc``
und kann das. Nur läge dieses Modul dann **jenseits einer Prozessgrenze**, die es gar
nicht braucht, und der Abholer müsste einen Unterprozess starten, um eine Zahl zu
erfahren, die in den ersten drei Megabyte der Datei steht.

Denn das ist der Befund, auf dem alles hier steht: **glTF 2.0 verlangt für jeden
POSITION-Accessor ``min`` und ``max``** (Spezifikation, Abschnitt 3.6.2.1: *„POSITION
accessor **MUST** have its min and max properties defined"*). Die Hüllbox eines Knotens
steht also im **JSON-Kopf** der Datei; die Dreiecke selbst müssen nie angefasst werden.
An der Bestandsdatei nachgezählt: **4771 von 4771** POSITION-Accessors tragen beides.

Was passiert, wenn ein Erzeuger sich nicht daran hält, steht bei :func:`knotenboxen`: Es
gibt **keinen** Rückfall auf eine kleinere Box. Eine zu kleine Bauwerksbox zöge die Kamera
näher heran, als das Bauwerk gross ist — sie schnitte es an, und niemand sähe der Zahl an,
dass sie unvollständig ist.

Die Geländeregel wird geliehen, nicht nachgebaut
------------------------------------------------
Entschieden wird mit :func:`aiimaging.maske.ist_gelaende` — **derselben** Regel, mit der
später die Maske gebaut wird und mit der der Blender-Runner seine ``bbox_bauwerk``
rechnet. Sie steht an genau einer Stelle und wird hier importiert, nicht abgeschrieben.
*Eine Regel an zwei Stellen ist an einer davon bereits falsch.*

.. warning::
   **Gemessen am 01.09.2026 an einer echten Bestandsdatei: Die Namensregel greift dort
   fast nicht** — und das ist der wichtigste Befund dieses Moduls, wichtiger als seine
   Geschwindigkeit.

   Die Datei trägt ihr Gelände nicht als ein Objekt namens „Gelände", sondern als eine
   **Familie von Aussenflächen**: ein ``IfcCovering`` namens ``Toposolid_1``
   (135,50 × 130,12 m Grundfläche — das grösste Einzelobjekt der Szene), dazu
   ``Sub-Division``, ``Umgebung 15 - Gras``, ``Aussen - Gras``, Bäume als
   ``IfcGeographicElement`` und ein Nachbargebäude als ``IfcCivilElement``. Kein einziger
   dieser Namen enthält eines der vier Wörter aus
   :data:`aiimaging.maske.GELAENDE_WOERTER`.

   Was das kostet, in derselben Rechnung wie der Lauf vom 28.08.2026 (Kamera sSE, 1:1)::

       Szenenbox            135,75 × 136,50 × 25,60 m   →  Abstand 358,02 m
       Bauwerksbox (Regel)  135,75 × 130,12 × 25,60 m   →  Abstand 350,33 m   −2,1 %
       nur der Hochbau       94,50 ×  82,75 × 25,60 m   →  Abstand 234,43 m   −34,5 %

   Weg (b) liefert also, was er verspricht, und die Rahmung wird belegbar enger — aber
   **die Regel, die er befragt, sieht dieses Gelände nicht.** Darum führt das Ergebnis
   :func:`bauwerksbox` das Feld ``schrumpfung`` mit: wie viel die Box gegenüber der Szene
   überhaupt verloren hat. Eine Bauwerksbox, die 2 % kleiner ist als die Szene, ist keine
   Bauwerksbox — und ohne diese Zahl sähe sie im Bericht genauso aus wie eine, die trägt.

Abhängigkeiten: keine. Reine stdlib, kein numpy, kein ``bpy`` (Regel 2), aus Python heraus
ohne jede Oberfläche aufrufbar (Regel 4).
"""
from __future__ import annotations

import json
import math
import struct
import time
from pathlib import Path

from .maske import ist_gelaende

#: ``glTF`` als vier Bytes, wie es im Dateikopf steht.
GLB_MAGIC = 0x46546C67

#: Kennung des JSON-Blocks (``JSON``) und des Binärblocks (``BIN\0``) einer glb.
CHUNK_JSON = 0x4E4F534A
CHUNK_BIN = 0x004E4942

#: Ab wann eine Bauwerksbox als „hat nicht gegriffen" gemeldet wird.
#:
#: **5 % ist eine Setzung und keine Messung**, und die Unterscheidung ist in diesem Projekt
#: keine Formalie. Belegt ist nur, was die Schwelle einrahmt: Am 28.08.2026 brachte die
#: Regel an einer Bestandsdatei **2,1 %** (wirkungslos), das Gelände dieser Datei richtig
#: erkannt hätte **34,5 %** gebracht, und am Testbau mit Geländeplatte vom 26.08.2026
#: waren es 40 % (0,0788 → 0,1730 Bauwerksanteil, Faktor 2,2). Zwischen 2 und 34 liegt
#: eine Grössenordnung; die Schwelle darf darum grob sein.
GERINGE_SCHRUMPFUNG = 0.05


#: Die Hochachsen, die dieses Modul in Weltkoordinaten umrechnen kann.
#:
#: **``"Z"`` fehlt hier mit Absicht, und die Lücke ist ehrlicher als eine Zahl.** Der
#: Produktivweg erzeugt ausschliesslich Y-up: ``ifc_to_glb_runner`` dreht −90° um X und
#: meldet ``up_axis: "Y"``. Für eine Z-up-Quelle setzt ``seams`` zusätzlich
#: ``--rotiere-z-up``, und was dabei in Blender **wirklich** herauskommt, ist hier nicht
#: gemessen — die Importkonvention und die nachgeschaltete Drehung ergeben je nach
#: Vorzeichen dieselbe Box oder eine um 180° gedrehte, und beide Antworten sähen im
#: Bericht gleich plausibel aus.
#:
#: Dieses Projekt zählt bereits drei unvereinbare Kameraverträge (``kameras`` §Modulkopf).
#: Eine geratene vierte Achsenkonvention danebenzustellen wäre derselbe Fehler noch
#: einmal. Wer Z-up braucht, misst einen Lauf und trägt die Umrechnung hier ein.
HOCHACHSEN = ("Y",)


class GlbError(ValueError):
    """Aus dieser Datei lässt sich keine Hüllbox lesen — und ein Ersatzwert wäre schlimmer.

    Erbt von ``ValueError``, dieselbe Wahl wie ``maske.MaskeError`` und
    ``geometrie_qa.QaError``: Bestehendes ``except ValueError`` greift weiter, und die
    Trennung der Klassen sagt trotzdem, *welche* Naht gerissen ist.
    """


def lies_gltf_json(pfad, *, mit_bin: bool = False):
    """Den JSON-Kopf einer ``.glb`` (oder einer ``.gltf``) lesen.

    Bei einer ``.glb`` wird **nur der erste Block** gelesen — bei der gemessenen
    Bestandsdatei sind das 2,8 von 25 MB, und die restlichen 22 MB Dreiecke werden nie
    angefasst. Das ist der ganze Grund, warum dieser Weg 0,02 s statt 40 s braucht.

    ``mit_bin`` (seit A1237): Rueckgabe ``(js, binaer)``. ``binaer`` ist der Binaerblock einer
    glb, gelesen ueber denselben Griff, aber **nur**, wenn der JSON-Kopf ``"animations"`` und
    ``"weights"`` traegt (eine Animation der Morph-Gewichte ist moeglich; ihre Werte stehen im
    Binaerblock und werden gelesen, nicht vermutet). Sonst und bei einer ``.gltf`` ``None``.

    Raises:
        GlbError: Datei fehlt, Kopf unlesbar, oder der erste Block ist kein JSON.
    """
    p = Path(pfad)
    # Seit A1235: genau EINE lesende Stelle im ganzen Modul (der Waechter prueft es), an dem
    # Namen, der aus ``pfad`` entsteht. Eine .gltf wird darum ueber denselben Griff ganz gelesen.
    ist_gltf = p.suffix.lower() == ".gltf"
    laenge = 0
    binaer = None
    try:
        with p.open("rb") as f:
            if ist_gltf:
                roh_js = f.read()
            else:
                kopf = f.read(12)
                if len(kopf) < 12:
                    raise GlbError(f"{p} ist mit {len(kopf)} Byte zu kurz für einen glb-Kopf.")
                magic, version, _ = struct.unpack("<III", kopf)
                if magic != GLB_MAGIC:
                    raise GlbError(
                        f"{p} beginnt nicht mit der glb-Kennung 'glTF' (gelesen: {magic:#010x}). "
                        "Eine .gltf-Datei im JSON-Format wird an der Endung erkannt — diese "
                        "hier ist weder das eine noch das andere.")
                if version != 2:
                    raise GlbError(
                        f"{p} ist glb-Version {version}; gelesen wird nur Version 2. Der "
                        "Vertrag über min/max am POSITION-Accessor, auf dem dieses Modul "
                        "steht, gilt erst ab glTF 2.0.")
                block = f.read(8)
                if len(block) < 8:
                    raise GlbError(f"{p} bricht vor dem ersten Block ab.")
                laenge, art = struct.unpack("<II", block)
                if art != CHUNK_JSON:
                    raise GlbError(
                        f"{p}: Der erste Block ist {art:#010x} und nicht JSON. Der glb-Vertrag "
                        "verlangt den JSON-Block an erster Stelle.")
                roh_js = f.read(laenge)
                if mit_bin and b'"animations"' in roh_js and b'"weights"' in roh_js:
                    kopf_bin = f.read(8)
                    if len(kopf_bin) == 8:
                        laenge_bin, art_bin = struct.unpack("<II", kopf_bin)
                        if art_bin == CHUNK_BIN:
                            binaer = f.read(laenge_bin)
                            if len(binaer) < laenge_bin:
                                raise GlbError(f"{p}: Binaerblock angekuendigt mit {laenge_bin} "
                                               f"Byte, gelesen {len(binaer)}.")
    except OSError as e:
        raise GlbError(f"{p} nicht lesbar: {e}") from e
    if ist_gltf:
        try:
            js = _json_laden(roh_js)
        except (ValueError, RecursionError) as e:
            # RecursionError seit A1235: ein JSON, tiefer verschachtelt als der Leser traegt,
            # ist eine unlesbare Datei, kein Absturz der Kette.
            raise GlbError(f"{p} ist kein lesbares glTF-JSON: {type(e).__name__}: {e}") from e
        if not isinstance(js, dict):
            raise GlbError(f"{p}: Das glTF-JSON ist kein Objekt, sondern {type(js).__name__}.")
        return (js, None) if mit_bin else js
    if len(roh_js) < laenge:
        raise GlbError(f"{p}: JSON-Block angekündigt mit {laenge} Byte, gelesen {len(roh_js)}.")
    try:
        js = _json_laden(roh_js.decode("utf-8"))
    except (ValueError, RecursionError) as e:
        raise GlbError(f"{p}: JSON-Block nicht lesbar: {type(e).__name__}: {e}") from e
    if not isinstance(js, dict):
        raise GlbError(f"{p}: Der JSON-Block ist kein Objekt, sondern {type(js).__name__}.")
    return (js, binaer) if mit_bin else js


def _mal(a, b):
    """Zwei 4×4-Matrizen als Zeilenlisten multiplizieren."""
    return [[sum(a[r][k] * b[k][c] for k in range(4)) for c in range(4)] for r in range(4)]


#: Unveraenderlich (Tupel), seit A1231 R2: In diesem Modul lebt kein Zustand zwischen zwei
#: Messungen, auch kein veraenderliches Objekt auf Modulebene, das einer fuellen koennte.
_EINHEIT = ((1.0, 0.0, 0.0, 0.0), (0.0, 1.0, 0.0, 0.0),
            (0.0, 0.0, 1.0, 0.0), (0.0, 0.0, 0.0, 1.0))

#: Wie viele Werte ``min``/``max`` eines Accessors je Typ tragen muessen (glTF 2.0, 3.6.2).
ANZAHL_JE_TYP = (("SCALAR", 1), ("VEC2", 2), ("VEC3", 3), ("VEC4", 4),
                 ("MAT2", 4), ("MAT3", 9), ("MAT4", 16))


def _endlich(v) -> bool:
    """Eine endliche Zahl im Sinn des Masses: ``int`` oder ``float``, nie ``bool``, nie Text.

    ``bool`` ist in Python ein ``int`` (``True == 1``), im glTF-JSON aber ``true`` und damit
    keine Zahl. Eine sehr grosse ganze Zahl aus dem JSON (``1e400`` als Ziffernfolge) laesst
    sich nicht als ``float`` darstellen; sie gilt wie ``Infinity`` als nicht endlich.
    """
    if type(v) is int:
        try:
            return math.isfinite(float(v))
        except OverflowError:
            return False
    return type(v) is float and math.isfinite(v)


def _zahlen(werte, anzahl: int, was: str) -> list[float]:
    """``werte`` als Liste von genau ``anzahl`` endlichen Zahlen, sonst :class:`GlbError` mit Satz."""
    if not isinstance(werte, list):
        raise GlbError(f"{was} ist keine Liste, sondern {type(werte).__name__}.")
    if len(werte) != anzahl:
        raise GlbError(f"{was} traegt {len(werte)} Werte, verlangt sind genau {anzahl}.")
    for i, v in enumerate(werte):
        if not _endlich(v):
            raise GlbError(f"{was}[{i}] ist keine endliche Zahl: {_zeig(v)}.")
    return [float(v) for v in werte]


def _knotenmatrix(knoten) -> list[list[float]]:
    """Die lokale Matrix eines glTF-Knotens — aus ``matrix`` oder aus ``T·R·S``.

    glTF speichert ``matrix`` **spaltenweise**; hier wird zeilenweise gerechnet, also
    transponiert eingelesen. Wer das verwechselt, bekommt bei reinen Verschiebungen
    (dem häufigsten Fall) eine Box, die *fast* stimmt — und merkt es nie.
    """
    if not isinstance(knoten, dict):
        raise GlbError(f"Ein Knoten ist kein Objekt, sondern {type(knoten).__name__}.")
    name = str(knoten.get("name") or "")
    if "matrix" in knoten:
        # Seit A1231 R2 streng: eine Matrix mit 15 Werten, mit null oder Text wurde frueher
        # still uebergangen (dann galt T·R·S, meist die Einheit) — eine Box an falscher Stelle.
        m = _zahlen(knoten["matrix"], 16, f"Knoten '{name}': matrix")
        return [[m[c * 4 + r] for c in range(4)] for r in range(4)]

    t = _zahlen(knoten["translation"], 3, f"Knoten '{name}': translation") \
        if "translation" in knoten else (0.0, 0.0, 0.0)
    r = _zahlen(knoten["rotation"], 4, f"Knoten '{name}': rotation") \
        if "rotation" in knoten else (0.0, 0.0, 0.0, 1.0)
    s = _zahlen(knoten["scale"], 3, f"Knoten '{name}': scale") \
        if "scale" in knoten else (1.0, 1.0, 1.0)
    x, y, z, w = r
    sx, sy, sz = s
    # Quaternion → Drehmatrix, Lehrbuchform. glTF speichert (x, y, z, w), nicht (w, x, y, z).
    dreh = [
        [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
        [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
        [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
    ]
    skal = (sx, sy, sz)
    return [[dreh[i][j] * skal[j] for j in range(3)] + [float(t[i])] for i in range(3)] + \
           [[0.0, 0.0, 0.0, 1.0]]


def _eintrag(js: dict, feld: str, index, was: str):
    """``js[feld][index]`` als Objekt, sonst :class:`GlbError` (auch fuer ``True`` als Index)."""
    liste = js.get(feld)
    if not isinstance(liste, list):
        raise GlbError(f"{was}: die Datei traegt keine Liste '{feld}'.")
    if type(index) is not int or not 0 <= index < len(liste):
        raise GlbError(f"{was}: Verweis {_zeig(index)} zeigt nicht auf einen Eintrag in "
                       f"'{feld}' (0 bis {len(liste) - 1}).")
    eintrag = liste[index]
    if not isinstance(eintrag, dict):
        raise GlbError(f"{was}: '{feld}'[{index}] ist kein Objekt.")
    return eintrag


def _accessor_mass(js: dict, stelle, typ: str, was: str):
    """``(min, max)`` eines Accessors, geprueft — sonst :class:`GlbError` mit dem Grund.

    Verlangt (A1231 R2): der Accessor hat den Typ ``typ``; ``min`` und ``max`` sind beide da
    und tragen **genau** so viele Werte, wie der Typ verlangt; jeder Wert ist eine endliche
    Zahl (nie ``null``, NaN, ±Inf, Text oder ``true``); kein ``min`` liegt ueber seinem ``max``.
    """
    acc = _eintrag(js, "accessors", stelle, was)
    art = acc.get("type")
    # Seit A1235: zuerst die Art des Werts. Ein ``type`` als Liste oder Objekt ist nicht
    # hashbar; als Schluessel gesucht ergab er einen TypeError, der die Kette stuerzte.
    if type(art) is not str or art != typ:
        raise GlbError(f"{was}: Accessor {stelle} hat den Typ {art!r}, verlangt {typ}.")
    anzahl = dict(ANZAHL_JE_TYP).get(art)
    if anzahl is None:
        raise GlbError(f"{was}: Accessor {stelle} hat den Typ {art!r}, verlangt {typ}.")
    if "min" not in acc or "max" not in acc:
        fehlt = " und ".join(s for s in ("min", "max") if s not in acc)
        raise GlbError(f"{was}: Accessor {stelle} traegt kein {fehlt}.")
    mn = _zahlen(acc["min"], anzahl, f"{was}: Accessor {stelle} min")
    mx = _zahlen(acc["max"], anzahl, f"{was}: Accessor {stelle} max")
    for i in range(anzahl):
        if mn[i] > mx[i]:
            raise GlbError(f"{was}: Accessor {stelle} hat min[{i}] = {mn[i]} ueber "
                           f"max[{i}] = {mx[i]}.")
    return mn, mx


def _intervall_mal(a, b):
    """Das Produkt zweier Intervalle ``a = (a0, a1)`` und ``b = (b0, b1)``: ``(min, max)`` der
    vier Eckprodukte (Regel der Intervallrechnung, seit A1237).

    Rein: keine Seiteneffekte, die Eingaben bleiben unberuehrt. Fuer endliche Eingaben ist kein
    Eckprodukt nan; ein Ueberlauf ergibt ±inf, und den faengt der Aufrufer.
    """
    ecken = (a[0] * b[0], a[0] * b[1], a[1] * b[0], a[1] * b[1])
    return min(ecken), max(ecken)


#: Groesse in Byte je ``componentType`` (glTF 2.0, 3.6.2.2).
KOMPONENTEN_GROESSE = ((5120, 1), (5121, 1), (5122, 2), (5123, 2), (5125, 4), (5126, 4))

#: Die Interpolationen eines Animations-Samplers (glTF 2.0, 3.11).
INTERPOLATIONEN = ("LINEAR", "STEP", "CUBICSPLINE")

#: Puffer in der Datei selbst (``data:``-URI, base64). Ein Puffer in einer anderen Datei wird
#: nicht gelesen: dieses Modul liest genau eine Datei (Waechter A1231/A1235).
DATEN_PRAEFIXE = ("data:application/octet-stream;base64,", "data:application/gltf-buffer;base64,")

#: Das Alphabet von base64 (RFC 4648), in Wertfolge.
B64_ZEICHEN = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"

#: Mehr Werte liest ein Sampler nicht (2^24): eine Animation mit mehr Schluesseln ist keine
#: echte Eingabe, und der Leser rechnet in reinem Python.
GRENZE_WERTE = 16777216


#: Mehr Stellen hat keine Ganzzahl im glTF-JSON (A1237 Runde 2, M1 aus G-A1237 R1). 20 Stellen
#: reichen fuer jede Zahl, die ein glTF braucht (2^64 hat 20); alles darueber ist keine echte
#: Eingabe. Python wandelt eine Ganzzahl mit mehr als 4300 Stellen nicht in Text; jede Meldung, die
#: sie nennt, warf ValueError statt GlbError. Die Ursache wird beim Lesen geschlossen.
GRENZE_STELLEN = 20

#: Obergrenze fuer jeden Index, Offset und jede Laenge (``_ganz``): ein glb kann keine Zahl ueber
#: 2^32 - 1 tragen (Kopf- und Blocklaengen sind uint32). Gelesen wird erst, was darunter liegt, und
#: ob es in der Datei liegt, pruefen dann ``_bytes`` und ``_b64_spanne`` an der echten Groesse.
GRENZE_BYTES = 4294967295


class _Gelesen(dict):
    """Das glTF-JSON, in dem eine Ganzzahl mit mehr als ``GRENZE_STELLEN`` Stellen stand.

    Ein ``dict`` wie jedes andere (gleich, iterierbar, mit ``get``); nur der Typ sagt es.
    :func:`knotenboxen` lehnt ein solches JSON ab (:class:`GlbError`), wenn nicht schon ein Knoten
    mit seinem eigenen Satz scheitert. Der Typ statt eines Felds oder eines Durchlaufs: kein
    Zustand im Modul, keine Spur im JSON, und der Regelfall (keine solche Zahl) kostet nichts."""


def _json_laden(text):
    """``json.loads`` mit der Grenze ``GRENZE_STELLEN`` fuer Ganzzahlen (A1237 Runde 2, M1).

    Eine Ganzzahl mit mehr Stellen wird beim Lesen zu ``±inf``: dort, wo das Modul sie liest, ist
    sie nie eine ganze Zahl (``_ganz`` und ``type(...) is int`` lehnen sie ab) und nie eine
    endliche (``_endlich``), und keine Meldung muss sie je als Text nennen. Gab es eine, kommt ein
    :class:`_Gelesen` zurueck, und ``knotenboxen`` lehnt es ab, auch wenn die Zahl in einem Feld
    steht, das dieses Modul nie liest. Scheitert zugleich ein Knoten an einer solchen Zahl, gilt
    sein Satz mit dem Knotennamen (die A1231-Proben verlangen ihn fuer ``min``/``max``)."""
    gesehen = []

    def ganz(zahl: str):
        stellen = len(zahl) - 1 if zahl[:1] == "-" else len(zahl)
        if stellen <= GRENZE_STELLEN:
            return int(zahl)
        gesehen.append(stellen)
        return -math.inf if zahl[:1] == "-" else math.inf

    js = json.loads(text, parse_int=ganz)
    return _Gelesen(js) if gesehen and isinstance(js, dict) else js


def _zeig(wert) -> str:
    """``wert`` als Text fuer eine Meldung. Eine Ganzzahl ueber der Stellengrenze von Python (4300)
    laesst sich nicht in Text wandeln; sie wird nie in voller Laenge genannt."""
    try:
        return f"{wert!r}"
    except ValueError:
        return f"<{type(wert).__name__} mit Ganzzahl ueber der Stellengrenze von Python>"


def _ganz(wert, was: str, mindestens: int = 0, hoechstens=None) -> int:
    """``wert`` als ganze Zahl von ``mindestens`` bis ``hoechstens`` (nie ``bool``, nie ``float``;
    ohne Angabe gilt ``GRENZE_BYTES``), sonst GlbError. Die Obergrenze gilt, bevor mit der Zahl
    gelesen oder gerechnet wird."""
    if hoechstens is None:
        hoechstens = GRENZE_BYTES
    if type(wert) is not int or not mindestens <= wert <= hoechstens:
        raise GlbError(f"{was} ist keine ganze Zahl von {mindestens} bis {hoechstens}: "
                       f"{_zeig(wert)}.")
    return wert


def _gewichtsliste(werte, was: str) -> list[float]:
    """Morph-Gewichte (``weights`` an Knoten oder Mesh) als Liste endlicher Zahlen, sonst GlbError."""
    if not isinstance(werte, list):
        raise GlbError(f"{was} ist keine Liste, sondern {type(werte).__name__}.")
    for i, v in enumerate(werte):
        if not _endlich(v):
            raise GlbError(f"{was}[{i}] ist keine endliche Zahl: {_zeig(v)}.")
    return [float(v) for v in werte]


def _b64_spanne(text: str, anfang: int, ende: int, laenge: int, was: str):
    """Die Bytes ``[anfang, ende)`` eines base64-Texts als Liste von Zahlen 0 bis 255.

    ``laenge`` ist die ``byteLength`` des Puffers; der Text muss mindestens so viele Bytes
    tragen. Dekodiert werden nur die Vierergruppen, die die Spanne beruehren; geprueft wird der
    ganze Text (Zeichen und Fuellzeichen), damit ein kaputter Puffer nie halb gilt.
    """
    if len(text) % 4:
        raise GlbError(f"{was}: base64 mit {len(text)} Zeichen, kein Vielfaches von 4.")
    fuell = 2 if text[-2:] == "==" else 1 if text[-1:] == "=" else 0
    if not set(text) <= set(B64_ZEICHEN + "=") or "=" in text[:len(text) - fuell]:
        raise GlbError(f"{was}: der base64-Text traegt Zeichen ausserhalb des Alphabets.")
    gesamt = len(text) // 4 * 3 - fuell
    if gesamt < laenge or not 0 <= anfang <= ende <= laenge:
        raise GlbError(f"{was}: der Puffer traegt {gesamt} Byte, verlangt sind {laenge} "
                       f"(gelesen wuerde {anfang} bis {ende}).")
    werte = {c: i for i, c in enumerate(B64_ZEICHEN)}
    erste = anfang // 3
    aus = []
    for g in range(erste, (ende + 2) // 3):
        n = 0
        for c in text[g * 4:g * 4 + 4]:
            n = n * 64 + werte.get(c, 0)
        aus += [n // 65536, n // 256 % 256, n % 256]
    return aus[anfang - erste * 3:ende - erste * 3]


def _bytes(js: dict, view_nr, anfang: int, anzahl: int, binaer, was: str):
    """``anzahl`` Bytes ab ``anfang`` in der ``bufferView`` ``view_nr`` — Zahlen 0 bis 255.

    Quellen (seit A1237): der Binaerblock der glb (Puffer 0 ohne ``uri``) oder eine
    ``data:``-URI. Ein Puffer in einer anderen Datei, eine Ansicht ausserhalb ihres Puffers
    oder ein zu kurzer Puffer ergeben GlbError: lieber keine Box als eine geratene.
    """
    view = _eintrag(js, "bufferViews", view_nr, was)
    v_off = _ganz(view.get("byteOffset", 0), f"{was}: bufferView {view_nr} byteOffset")
    v_len = _ganz(view.get("byteLength"), f"{was}: bufferView {view_nr} byteLength", 1)
    if anfang + anzahl > v_len:
        raise GlbError(f"{was}: gelesen wuerde bis Byte {anfang + anzahl}, die bufferView "
                       f"{view_nr} traegt {v_len}.")
    nr = view.get("buffer")
    puffer = _eintrag(js, "buffers", nr, f"{was}: bufferView {view_nr}")
    p_len = _ganz(puffer.get("byteLength"), f"{was}: Puffer {nr} byteLength", 1)
    if v_off + v_len > p_len:
        raise GlbError(f"{was}: bufferView {view_nr} reicht bis Byte {v_off + v_len}, der "
                       f"Puffer {nr} traegt {p_len}.")
    start = v_off + anfang
    if "uri" not in puffer:
        if nr != 0 or binaer is None or len(binaer) < p_len:
            raise GlbError(f"{was}: Puffer {nr} ohne uri, aber die Datei traegt keinen "
                           f"Binaerblock mit {p_len} Byte.")
        return binaer[start:start + anzahl]
    uri = puffer["uri"]
    if type(uri) is str:
        for praefix in DATEN_PRAEFIXE:
            if uri[:len(praefix)] == praefix:
                return _b64_spanne(uri[len(praefix):], start, start + anzahl, p_len, was)
    raise GlbError(f"{was}: Puffer {nr} liegt nicht in dieser Datei ({str(uri)[:60]!r}); "
                   "gelesen werden nur der Binaerblock und data:-URIs mit base64.")


def _komponente(roh, stelle: int, art: int, normiert: bool, was: str):
    """Ein Wert der Art ``art`` (little endian) ab ``stelle`` in ``roh`` (Zahlen 0 bis 255).

    ``5126`` ist float32 (IEEE 754, von Hand gerechnet: ``struct`` liest keine Liste); NaN und
    ±Inf ergeben GlbError. Ganzzahlen sind ``normiert`` nach glTF 2.0, 3.11 (``c / 255``,
    ``max(c / 127, −1)`` …), sonst die Zahl selbst (Indizes).
    """
    if art == 5126:
        bits = roh[stelle] + roh[stelle + 1] * 256 + roh[stelle + 2] * 65536 \
            + roh[stelle + 3] * 16777216
        hoch = bits // 8388608 % 256
        rest = bits % 8388608
        vorzeichen = -1.0 if bits >= 2147483648 else 1.0
        if hoch == 255:
            raise GlbError(f"{was}: ein Wert ist nicht endlich (NaN oder Inf).")
        if hoch == 0:
            return vorzeichen * rest * 2.0 ** -149
        return vorzeichen * (1.0 + rest / 8388608) * 2.0 ** (hoch - 127)
    groesse = dict(KOMPONENTEN_GROESSE)[art]
    n = sum(roh[stelle + i] * 256 ** i for i in range(groesse))
    if art in (5120, 5122) and n >= 2 ** (8 * groesse - 1):
        n -= 2 ** (8 * groesse)
    if not normiert:
        return n
    if art in (5120, 5122):
        return max(n / (2 ** (8 * groesse - 1) - 1), -1.0)
    return n / (2 ** (8 * groesse) - 1)


def _accessor_werte(js: dict, stelle, binaer, was: str, *, normiert_erlaubt: bool) -> list:
    """Alle Werte eines SCALAR-Accessors, gelesen (seit A1237, fuer Animations-Sampler).

    Verlangt: Typ ``SCALAR``; ``float`` oder, wenn ``normiert_erlaubt`` (Ausgabe von Gewichten),
    eine normierte Ganzzahl; ``count`` ab 1; jede Stelle liegt in ihrer Ansicht und ihrem
    Puffer. ``byteStride`` und ``sparse`` werden beachtet. Sonst GlbError mit dem Grund.
    """
    acc = _eintrag(js, "accessors", stelle, was)
    art_typ = acc.get("type")
    if type(art_typ) is not str or art_typ != "SCALAR":
        raise GlbError(f"{was}: Accessor {stelle} hat den Typ {art_typ!r}, verlangt SCALAR.")
    art = acc.get("componentType")
    normiert = acc.get("normalized", False)
    if type(art) is not int or art not in dict(KOMPONENTEN_GROESSE) or type(normiert) is not bool:
        raise GlbError(f"{was}: Accessor {stelle} hat componentType {art!r}, normalized "
                       f"{normiert!r}.")
    if not (art == 5126 and not normiert) and not (normiert and normiert_erlaubt
                                                   and art in (5120, 5121, 5122, 5123)):
        raise GlbError(f"{was}: Accessor {stelle} hat componentType {art} (normalized "
                       f"{normiert}); verlangt float"
                       + (" oder eine normierte Ganzzahl." if normiert_erlaubt else "."))
    anzahl = _ganz(acc.get("count"), f"{was}: Accessor {stelle} count", 1)
    if anzahl > GRENZE_WERTE:
        raise GlbError(f"{was}: Accessor {stelle} traegt {anzahl} Werte, gelesen werden "
                       f"hoechstens {GRENZE_WERTE}.")
    groesse = dict(KOMPONENTEN_GROESSE)[art]
    werte = [0.0] * anzahl
    if "bufferView" in acc:
        versatz = _ganz(acc.get("byteOffset", 0), f"{was}: Accessor {stelle} byteOffset")
        view = _eintrag(js, "bufferViews", acc["bufferView"], was)
        schritt = _ganz(view.get("byteStride", groesse),
                        f"{was}: bufferView {acc['bufferView']} byteStride", groesse)
        roh = _bytes(js, acc["bufferView"], versatz, (anzahl - 1) * schritt + groesse, binaer, was)
        werte = [_komponente(roh, i * schritt, art, normiert, was) for i in range(anzahl)]
    if "sparse" in acc:
        werte = _sparse(js, acc["sparse"], werte, art, normiert, binaer,
                        f"{was}: Accessor {stelle} sparse")
    return werte


def _sparse(js: dict, sparse, werte: list, art: int, normiert: bool, binaer, was: str) -> list:
    """``werte`` mit den Ersetzungen eines ``sparse``-Blocks (glTF 2.0, 3.6.2.3), als neue Liste."""
    if not isinstance(sparse, dict):
        raise GlbError(f"{was} ist kein Objekt.")
    zahl = _ganz(sparse.get("count"), f"{was} count", 1)
    indizes, ersatz = sparse.get("indices"), sparse.get("values")
    if zahl > len(werte) or not isinstance(indizes, dict) or not isinstance(ersatz, dict):
        raise GlbError(f"{was}: count {zahl} bei {len(werte)} Werten, oder indices/values fehlen.")
    i_art = indizes.get("componentType")
    if type(i_art) is not int or i_art not in (5121, 5123, 5125):
        raise GlbError(f"{was}: indices componentType {i_art!r}, verlangt 5121, 5123 oder 5125.")
    i_groesse = dict(KOMPONENTEN_GROESSE)[i_art]
    groesse = dict(KOMPONENTEN_GROESSE)[art]
    roh_i = _bytes(js, indizes.get("bufferView"),
                   _ganz(indizes.get("byteOffset", 0), f"{was}: indices byteOffset"),
                   zahl * i_groesse, binaer, was)
    roh_w = _bytes(js, ersatz.get("bufferView"),
                   _ganz(ersatz.get("byteOffset", 0), f"{was}: values byteOffset"),
                   zahl * groesse, binaer, was)
    neu = list(werte)
    vorher = -1
    for j in range(zahl):
        i = _komponente(roh_i, j * i_groesse, i_art, False, was)
        if i <= vorher or i >= len(neu):
            raise GlbError(f"{was}: Index {i} steigt nicht streng oder liegt ausserhalb "
                           f"(0 bis {len(neu) - 1}).")
        vorher = i
        neu[i] = _komponente(roh_w, j * groesse, art, normiert, was)
    return neu


def _sampler_spannen(js: dict, sampler, ziele: int, binaer, was: str) -> list:
    """Je Morph-Ziel ``(lo, hi)`` der Gewichte, die ein Sampler auf ``weights`` annehmen kann.

    LINEAR und STEP bleiben zwischen den Schluesselwerten. CUBICSPLINE kann ueberschwingen;
    die Kurve eines Abschnitts liegt in der Huelle ihrer vier Bezier-Punkte ``v_k``,
    ``v_k + dt·b_k/3``, ``v_{k+1} − dt·a_{k+1}/3``, ``v_{k+1}`` (Hermite nach Bezier). Vor dem
    ersten und nach dem letzten Schluessel gilt dessen Wert.
    """
    if not isinstance(sampler, dict):
        raise GlbError(f"{was}: der Sampler ist kein Objekt.")
    art = sampler.get("interpolation", "LINEAR")
    if type(art) is not str or art not in INTERPOLATIONEN:
        raise GlbError(f"{was}: Interpolation {art!r} ist keine von {INTERPOLATIONEN}.")
    zeiten = _accessor_werte(js, sampler.get("input"), binaer, f"{was}, input",
                             normiert_erlaubt=False)
    werte = _accessor_werte(js, sampler.get("output"), binaer, f"{was}, output",
                            normiert_erlaubt=True)
    for k in range(1, len(zeiten)):
        if not zeiten[k - 1] < zeiten[k]:
            raise GlbError(f"{was}: die Zeiten steigen nicht streng ({zeiten[k - 1]}, {zeiten[k]}).")
    je = 3 if art == "CUBICSPLINE" else 1
    if len(werte) != je * len(zeiten) * ziele:
        raise GlbError(f"{was}: {len(werte)} Ausgabewerte, verlangt {je} mal {len(zeiten)} "
                       f"Schluessel mal {ziele} Ziele.")
    spannen = []
    for j in range(ziele):
        if art == "CUBICSPLINE":
            v = [werte[(3 * s + 1) * ziele + j] for s in range(len(zeiten))]
            reihe = list(v)
            for s in range(len(zeiten) - 1):
                dauer = zeiten[s + 1] - zeiten[s]
                reihe.append(v[s] + dauer * werte[(3 * s + 2) * ziele + j] / 3)
                reihe.append(v[s + 1] - dauer * werte[3 * (s + 1) * ziele + j] / 3)
        else:
            reihe = [werte[s * ziele + j] for s in range(len(zeiten))]
        # Schutz: mit float32-Daten nicht erreichbar (|dt·b/3| bleibt unter 1,2e77, gemessen mit
        # der Sabotage SB14 in A1237); er bleibt, falls ein Leser fuer double dazukommt.
        if not all(math.isfinite(w) for w in reihe):
            raise GlbError(f"{was}: ein Gewicht des Ziels {j} ist nicht endlich.")
        spannen.append((min(reihe), max(reihe)))
    return spannen


def _gewichts_kanaele(js: dict) -> dict:
    """Knoten → ``[(wo, sampler), …]`` aller Animationskanaele mit ``path: "weights"``.

    Eine Animation, deren Form nicht lesbar ist (keine Liste, ein Kanal ohne Ziel), koennte
    Gewichte treffen; sie ergibt GlbError. Ein Kanal ohne ``node`` trifft keinen Knoten.
    """
    animationen = js.get("animations", [])
    if not isinstance(animationen, list):
        raise GlbError("'animations' ist keine Liste.")
    knoten = js.get("nodes", [])
    kanaele = {}
    for a, anim in enumerate(animationen):
        liste = anim.get("channels", []) if isinstance(anim, dict) else None
        if not isinstance(liste, list):
            raise GlbError(f"Animation {a}: kein Objekt oder 'channels' ist keine Liste.")
        for c, kanal in enumerate(liste):
            wo = f"Animation {a}, Kanal {c}"
            if not isinstance(kanal, dict) or not isinstance(kanal.get("target"), dict):
                raise GlbError(f"{wo}: kein Objekt oder ohne Objekt 'target'.")
            ziel = kanal["target"]
            if ziel.get("path") != "weights" or "node" not in ziel:
                continue
            nummer = ziel["node"]
            if type(nummer) is not int or not 0 <= nummer < len(knoten):
                raise GlbError(f"{wo}: Knoten {_zeig(nummer)} gibt es nicht.")
            sampler = _eintrag(anim, "samplers", kanal.get("sampler"), wo)
            kanaele[nummer] = kanaele.get(nummer, []) + [(wo, sampler)]
    return kanaele


def _knotengewichte(js: dict, knoten: dict, kanaele, binaer):
    """Je Morph-Ziel das Intervall ``(lo, hi)`` des Gewichts an diesem Knoten, oder ``None``.

    Entscheid der Steuerung (A1237): ``node.weights``, sonst ``mesh.weights``, sonst 0. Zielt
    eine Animation auf ``weights`` dieses Knotens, umfasst das Intervall das Ruhegewicht und
    alle Werte, die ihre Sampler annehmen koennen (:func:`_sampler_spannen`). ``None`` heisst:
    weder Knoten- noch Gewichtsanimation; dann gelten die Ruhegewichte des Meshes.
    """
    mesh = _eintrag(js, "meshes", knoten["mesh"], f"Mesh {_zeig(knoten['mesh'])}")
    name = str(knoten.get("name") or "")
    ruhe = None
    if "weights" in knoten:
        ruhe = _gewichtsliste(knoten["weights"], f"Knoten '{name}': weights")
    elif "weights" in mesh:
        ruhe = _gewichtsliste(mesh["weights"], f"Mesh {knoten['mesh']}: weights")
    if ruhe is not None and not kanaele:
        return [(w, w) for w in ruhe]
    if not kanaele:
        return None
    prims = mesh.get("primitives") if isinstance(mesh.get("primitives"), list) else []
    ziele = len(ruhe) if ruhe is not None else max(
        (len(p["targets"]) for p in prims if isinstance(p, dict) and isinstance(p.get("targets"), list)),
        default=0)
    spannen = [(w, w) for w in (ruhe if ruhe is not None else [0.0] * ziele)]
    if not spannen:
        return spannen               # kein Ziel: eine Animation der Gewichte bewegt keinen Punkt
    for wo, sampler in kanaele:
        for j, (s_lo, s_hi) in enumerate(_sampler_spannen(js, sampler, ziele, binaer,
                                                          f"Knoten '{name}', {wo}")):
            spannen[j] = (min(spannen[j][0], s_lo), max(spannen[j][1], s_hi))
    return spannen


def _mesh_befund(js: dict, index, gewichte=None):
    """``((lo, hi), "")`` eines Meshes aus den POSITION-Accessors, oder ``(None, grund)``.

    ``gewichte`` (seit A1237) ist je Morph-Ziel das Intervall ``(lo, hi)`` seines Gewichts
    (:func:`_knotengewichte`); ``None`` heisst: die Ruhegewichte des Meshes, sonst 0.

    ``None`` heisst: **mindestens ein** Primitiv traegt kein brauchbares Mass. Seit A1231 R2
    wird kein Primitiv mehr uebergangen: eines ohne POSITION, ein Mesh ohne Primitive und
    jedes Mass mit falscher Zahl von Werten oder einem Wert, der keine endliche Zahl ist,
    ergeben ``None`` mit dem Grund — nie eine Box aus dem Rest.
    """
    try:
        mesh = _eintrag(js, "meshes", index, f"Mesh {_zeig(index)}")
        primitive = mesh.get("primitives")
        if not isinstance(primitive, list) or not primitive:
            raise GlbError(f"Mesh {index}: traegt keine Primitive.")
        lo = [math.inf] * 3
        hi = [-math.inf] * 3
        for nummer, prim in enumerate(primitive):
            was = f"Mesh {index}, Primitiv {nummer}"
            attribute = prim.get("attributes") if isinstance(prim, dict) else None
            if not isinstance(attribute, dict) or "POSITION" not in attribute:
                raise GlbError(f"{was}: traegt keinen POSITION-Accessor.")
            mn, mx = _accessor_mass(js, attribute["POSITION"], "VEC3", was)
            plo, phi = list(mn), list(mx)
            # Seit A1237 (ersetzt A1235 R2): Morph-Ziele als gewichtete SUMME, wie glTF 2.0 sie
            # rechnet: Punkt = Basis + Σ_k weights[k] · Ziel[k], Gewichte ohne Bereichsgrenze.
            # Je Achse: Basis-Intervall plus Σ_k (Gewichtsintervall mal Ziel-Intervall). Das ist
            # eine sichere obere Schranke fuer jede Gewichtskombination in den Intervallen.
            if "targets" in prim:
                if not isinstance(prim["targets"], list):
                    raise GlbError(f"{was}: 'targets' ist keine Liste, sondern "
                                   f"{type(prim['targets']).__name__}.")
                gew = gewichte
                if gew is None:
                    gew = [(0.0, 0.0)] * len(prim["targets"])
                    if "weights" in mesh:
                        gew = [(w, w) for w in _gewichtsliste(mesh["weights"],
                                                              f"Mesh {index}: weights")]
                if len(gew) != len(prim["targets"]):
                    raise GlbError(f"{was}: {len(prim['targets'])} Morph-Ziele, aber {len(gew)} "
                                   "Gewichte; glTF 2.0 verlangt gleich viele.")
                for z, ziel in enumerate(prim["targets"]):
                    if not isinstance(ziel, dict):
                        raise GlbError(f"{was}, Morph-Ziel {z}: kein Objekt, sondern "
                                       f"{type(ziel).__name__}.")
                    if "POSITION" not in ziel:
                        continue          # ein Ziel ohne POSITION verschiebt keine Punkte
                    dmn, dmx = _accessor_mass(js, ziel["POSITION"], "VEC3",
                                              f"{was}, Morph-Ziel {z}")
                    for i in range(3):
                        dlo, dhi = _intervall_mal(gew[z], (dmn[i], dmx[i]))
                        plo[i] = plo[i] + dlo
                        phi[i] = phi[i] + dhi
                # Ein Ueberlauf (1e300 mal 1e10) oder inf minus inf (nan) ist kein Mass.
                if not all(math.isfinite(v) for v in plo + phi):
                    raise GlbError(f"{was}: die gewichtete Summe der Morph-Ziele ist nicht "
                                   f"endlich ({plo}, {phi}).")
            for i in range(3):
                lo[i] = min(lo[i], plo[i])
                hi[i] = max(hi[i], phi[i])
    except GlbError as e:
        return None, str(e)
    return (lo, hi), ""


def _mesh_grenzen(js: dict, index: int):
    """``(lo, hi)`` eines Meshes aus den POSITION-Accessors, oder ``None`` (Grund: :func:`_mesh_befund`)."""
    return _mesh_befund(js, index)[0]


#: Die glTF-Erweiterung fuer Instanzen: ein Mesh, viele Lagen (Anfrage 21.10.2026, Steine als
#: Instanzen, 19'610 je Referenzhaus).
EXT_INSTANZEN = "EXT_mesh_gpu_instancing"


#: Die Attribute der Instanz-Erweiterung und ihr verlangter Accessor-Typ.
INSTANZ_TYPEN = (("TRANSLATION", "VEC3"), ("ROTATION", "VEC4"), ("SCALE", "VEC3"))


def _accessor_spanne(js: dict, stelle, typ: str = "VEC3"):
    """``(min, max)`` eines Accessors als Listen, oder ``None`` ohne brauchbares Mass."""
    try:
        return _accessor_mass(js, stelle, typ, "Instanz")
    except GlbError:
        return None


def _instanz_grenzen(js: dict, grenzen, ext):
    """Die Huelle ALLER Instanzen eines Knotens mit ``EXT_mesh_gpu_instancing`` — im Knotenraum.

    **Warum (Anfrage 21.10.2026):** Mit der Erweiterung steht ein Stein EINMAL als Mesh im Kopf,
    seine 19'610 Lagen stehen als Accessors ``TRANSLATION``/``ROTATION``/``SCALE`` in den
    Binaerdaten. Ohne diese Stelle haette die Box nur den einen Stein am Knotenursprung gesehen
    — zu klein, und eine zu kleine Box schneidet das Bauwerk an (Modulkopf).

    Gelesen wird weiter **nur der JSON-Kopf**: die ``min``/``max`` der Accessors. Die Huelle ist
    **nie kleiner** als die wahre: Verschiebung als Spanne; sind Drehung oder Skalierung dabei,
    wird der Stein als Kugel um den Knotenursprung genommen (Radius bis zur fernsten Ecke, mal
    der groessten Skalierung). Fehlt ``min``/``max`` an der Verschiebung (die Spezifikation
    verlangt es dort nicht), gibt es **keine** Box (``None``) — derselbe Weg wie ein Mesh ohne
    Grenzen: lieber keine Auskunft als eine zu kleine.
    """
    return _instanz_befund(js, grenzen, ext)[0]


def _instanz_befund(js: dict, grenzen, ext):
    """Wie :func:`_instanz_grenzen`, aber ``(box | None, grund)``.

    Seit A1231 R2: eine Erweiterung, die kein Objekt ist, keine ``attributes`` traegt oder
    keines der drei Attribute nennt, ergibt keine Box (``None`` mit Grund) — frueher galt
    dann still das eine Mesh am Knotenursprung.
    """
    if not isinstance(ext, dict) or not isinstance(ext.get("attributes"), dict):
        return None, f"{EXT_INSTANZEN} ohne Objekt 'attributes'."
    attribute = ext["attributes"]
    lo, hi = grenzen
    spannen = {}
    for name, typ in INSTANZ_TYPEN:
        if name in attribute:
            try:
                spannen[name] = _accessor_mass(js, attribute[name], typ, f"Instanz {name}")
            except GlbError as e:
                return None, str(e)
    if not spannen:
        return None, f"{EXT_INSTANZEN} nennt weder TRANSLATION noch ROTATION noch SCALE."
    if "ROTATION" in spannen or "SCALE" in spannen:
        groesste = 1.0
        if "SCALE" in spannen:
            mn, mx = spannen["SCALE"]
            groesste = max(abs(v) for v in mn + mx)
        # Seit A1235 R2: kein ``** 2`` mehr. Ein Quadrat von mehr als etwa 1,3e154 wirft in
        # Python OverflowError (kein inf) und stuerzte die Kette. ``m * m`` laeuft dagegen zu
        # inf ueber und wirft nichts; ist die Summe der Quadrate oder der Radius (auch mal
        # der groessten Skalierung) nicht endlich, ist das Mass nicht rechenbar: GlbError
        # ueber den Grund, an der Stelle der Rechnung und ohne breites ``except``.
        fern = [max(abs(lo[i]), abs(hi[i])) for i in range(3)]
        radius = math.sqrt(sum(m * m for m in fern)) * groesste
        if not math.isfinite(radius):
            return None, (f"Instanz mit Drehung oder Skalierung: der Radius ist nicht endlich "
                          f"(Mass bis {max(fern)}, groesste Skalierung {groesste}).")
        lo, hi = [-radius] * 3, [radius] * 3
    if "TRANSLATION" in spannen:
        tmin, tmax = spannen["TRANSLATION"]
        lo = [lo[i] + tmin[i] for i in range(3)]
        hi = [hi[i] + tmax[i] for i in range(3)]
    if not all(math.isfinite(v) for v in lo + hi):
        return None, f"Instanz-Box nicht endlich ({lo}, {hi})."
    return (lo, hi), ""


def knotenboxen(js: dict, binaer=None) -> dict:
    """Alle Mesh-Knoten einer glTF-Struktur mit Name und Welt-Hüllbox — in glTF-Koordinaten.

    Der Szenengraph wird von den Wurzeln der aktiven Szene aus durchlaufen und die
    Elternmatrizen werden mitgeführt. Die acht Ecken der lokalen Box werden **einzeln**
    transformiert und danach neu eingehüllt; bei einer gedrehten Wand wäre alles andere
    zu klein.

    ``binaer`` (seit A1237) ist der Binaerblock der glb (:func:`lies_gltf_json` mit
    ``mit_bin``); er wird nur fuer Animationen der Morph-Gewichte gelesen. Fehlt er, wo er
    gebraucht wird, traegt der Knoten kein Mass (``ohne_grenzen``), nie ein zu kleines.

    Returns:
        ``{"knoten": [(name, lo, hi), …], "ohne_grenzen": [name, …], "besucht": n}``.

        ``ohne_grenzen`` sind Knoten, deren Mesh kein ``min``/``max`` trug. Sie sind
        **nicht** in ``knoten`` enthalten, und :func:`bauwerksbox` verweigert daraufhin
        die Auskunft — siehe Modulkopf: eine zu kleine Box zöge die Kamera zu nah heran
        und schnitte das Bauwerk an, ohne dass es der Zahl anzusehen wäre.
    """
    knoten = js.get("nodes", [])
    szenen = js.get("scenes", [])
    if not isinstance(knoten, list) or not isinstance(szenen, list):
        raise GlbError("'nodes' und 'scenes' muessen Listen sein.")
    for i, n in enumerate(knoten):
        if not isinstance(n, dict):
            raise GlbError(f"Knoten {i} ist kein Objekt.")
        if not isinstance(n.get("children", []), list):
            raise GlbError(f"Knoten {i}: 'children' ist keine Liste.")
    if "scene" in js or szenen:
        nummer = js.get("scene", 0)
        szene = _eintrag(js, "scenes", nummer, "Szene")
        wurzeln = szene.get("nodes", [])
        if not isinstance(wurzeln, list):
            raise GlbError(f"Szene {nummer}: 'nodes' ist keine Liste.")
    else:
        # Keine Szene benannt: alles nehmen, was kein Kind ist. Ein glTF ohne `scenes`
        # ist zulässig (die Datei ist dann eine Bibliothek von Knoten).
        kinder = {k for n in knoten for k in n.get("children", []) if type(k) is int}
        wurzeln = [i for i in range(len(knoten)) if i not in kinder]

    kanaele = _gewichts_kanaele(js)
    gefunden: list[tuple[str, list[float], list[float]]] = []
    ohne: list[str] = []
    maengel: list[str] = []
    besucht = 0
    # Kein rekursiver Abstieg: 4771 Knoten sind harmlos, aber ein glTF mit einer Kette
    # von zehntausend Knoten sprengte die Rekursionsgrenze — und ein Zyklus (unzulässig,
    # aber schreibbar) liefe endlos. Beides fängt der eigene Stapel mit `gesehen`.
    stapel = [(i, _EINHEIT) for i in reversed(wurzeln)]
    gesehen: set[int] = set()
    while stapel:
        index, eltern = stapel.pop()
        # Seit A1231 R2 wird kein Knoten still uebergangen: ein Verweis ins Leere, ein Knoten,
        # der zweimal im Baum haengt, oder ein Zyklus ist ein Fehler der Datei, keine Luecke.
        if type(index) is not int or not (0 <= index < len(knoten)):
            raise GlbError(f"Knotenverweis {_zeig(index)} zeigt nicht auf einen Knoten "
                           f"(0 bis {len(knoten) - 1}).")
        if index in gesehen:
            raise GlbError(f"Knoten {index} haengt mehr als einmal im Szenenbaum (Zyklus "
                           "oder geteilter Knoten); glTF 2.0 verlangt einen Baum.")
        gesehen.add(index)
        besucht += 1
        n = knoten[index]
        welt = _mal(eltern, _knotenmatrix(n))
        if "mesh" in n:
            try:
                gewichte = _knotengewichte(js, n, kanaele.get(index, []), binaer)
            except GlbError as e:
                grenzen, grund = None, str(e)
            else:
                grenzen, grund = _mesh_befund(js, n["mesh"], gewichte)
            erweiterungen = n.get("extensions", {})
            if not isinstance(erweiterungen, dict):
                grenzen, grund = None, "'extensions' ist kein Objekt."
            instanzen = erweiterungen.get(EXT_INSTANZEN) if grenzen is not None else None
            if grenzen is not None and EXT_INSTANZEN in erweiterungen:
                grenzen, grund = _instanz_befund(js, grenzen, instanzen)
            name = str(n.get("name") or "")
            if grenzen is None:
                ohne.append(name)
                maengel.append(f"'{name}': {grund}")
            else:
                lo, hi = grenzen
                elo = [math.inf] * 3
                ehi = [-math.inf] * 3
                endlich = True
                for bx in (lo[0], hi[0]):
                    for by in (lo[1], hi[1]):
                        for bz in (lo[2], hi[2]):
                            for i in range(3):
                                v = (welt[i][0] * bx + welt[i][1] * by
                                     + welt[i][2] * bz + welt[i][3])
                                # Seit A1235 R2 je Ecke: ein nan (inf mal 0) wuerde von
                                # min/max still uebergangen und liesse eine zu kleine Box.
                                endlich = endlich and math.isfinite(v)
                                elo[i] = min(elo[i], v)
                                ehi[i] = max(ehi[i], v)
                if endlich:
                    gefunden.append((name, elo, ehi))
                else:
                    # Endliche Werte, aber die Transformation laeuft ueber (1e300 · 1e300).
                    ohne.append(name)
                    maengel.append(f"'{name}': die Box im Weltraum ist nicht endlich "
                                   f"({elo}, {ehi}).")
        for kind in reversed(n.get("children", [])):
            stapel.append((kind, welt))
    if type(js) is _Gelesen and not maengel:
        # Seit A1237 Runde 2: eine Ganzzahl mit mehr als GRENZE_STELLEN Stellen steht irgendwo in
        # der Datei (Feld, das niemand liest, oder gelesen ohne Fehler). Keine Messung aus so einer
        # Datei; scheitert ein Knoten, steht sein Satz in ``maengel`` und gilt vor diesem.
        raise GlbError(f"die Datei traegt eine Ganzzahl mit mehr als {GRENZE_STELLEN} Stellen; "
                       "ein glTF mit solchen Zahlen wird nicht gemessen.")
    return {"knoten": gefunden, "ohne_grenzen": ohne, "maengel": maengel, "besucht": besucht}


def _maengel_satz(gelesen: dict) -> str:
    """Der Grund des ersten fehlerhaften Knotens als Satz — damit die Meldung sagt, WAS fehlt."""
    maengel = gelesen.get("maengel") or ()
    return f" Grund beim ersten: {maengel[0]}" if maengel else ""


def nach_welt(lo, hi, up_axis: str = "Y"):
    """glTF-Koordinaten → Weltkoordinaten (Z oben), wie sie im Blender-Bericht stehen.

    Blenders glTF-Import rechnet Y-up nach Z-up um: ``welt = (x, −z, y)``. Die Umrechnung
    ist **nicht geraten, sondern nachgerechnet**: Auf die Bestandsdatei angewandt ergibt
    sie ``[135.75, 136.50, 25.60]`` — genau die ``bbox_size_m`` des Laufs vom 28.08.2026 —
    und daraus denselben Abstand von **358,02 m**, den der Bericht meldet.

    Raises:
        GlbError: ``up_axis`` ist nicht ``"Y"``. Siehe :data:`HOCHACHSEN`, warum hier
            keine geratene zweite Konvention steht.
    """
    achse = str(up_axis).strip().upper()
    if achse not in HOCHACHSEN:
        raise GlbError(
            f"up_axis={up_axis!r} wird von diesem Modul nicht umgerechnet; bekannt ist "
            f"{', '.join(HOCHACHSEN)}. Der Produktivweg (ifc_to_glb_runner) liefert "
            "immer 'Y'. Für Z-up setzt `seams` zusätzlich --rotiere-z-up, und was dabei "
            "in Blender herauskommt, ist NICHT GEMESSEN. Eine geratene Achsenkonvention "
            "wäre der vierte unvereinbare Vertrag in diesem Projekt.")
    return ([lo[0], -hi[2], lo[1]], [hi[0], -lo[2], hi[1]])


def szenenbox(pfad, *, up_axis: str = "Y"):
    """Die Hüllbox der **ganzen Szene** einer glb in Weltkoordinaten (Z oben), ohne Blender.

    **Seit A1197 («Z oben fällt nicht durch») auch für Dateien, deren Hochachse Z ist.**
    Bis dahin kam ``None`` heraus, sobald die Datei Z oben trug (``nach_welt`` weigert
    sich), und der Torwächter lehnte ein gültiges Modell mit «keine brauchbare bbox» ab.

    * ``"Y"`` — wie bisher :func:`nach_welt`: ``welt = (x, −z, y)``.
    * ``"Z"`` — **die Welt ist die Datei**: ``welt = (x, y, z)``. Das ist keine neue
      Konvention, sondern die Verkettung der zwei gemessenen: Blenders glTF-Import dreht
      Y-up nach Z-up (``R_x(+90)``, das ist :func:`nach_welt`), und für eine Quelle, die
      schon Z-up ist, nimmt ``contracts.DREHUNG_Z_UP_GRAD`` (−90°, gemessen am 01.09.2026)
      diese Drehung wieder zurück. ``R_x(−90) ∘ R_x(+90)`` ist die Einheit. **Die Probe
      am echten Blender-Lauf mit einer Z-glb fährt der Heim-PC** (A1197, Satz 4).

    Das ist nur die **Szenenbox** für den Torwächter (Massstab, Georeferenz). Die
    Bauwerksbox für die Kamera, :func:`bauwerksbox`, verweigert Z weiterhin: Dort hängt
    an der Achse eine Geländeregel und eine Rahmung, und die ist für Z nicht gemessen.

    Returns:
        ``[[xmin,ymin,zmin],[xmax,ymax,zmax]]``, oder ``None``, wenn die Datei keinen
        einzigen Mesh-Knoten trägt (eine leere Szene hat keine Ausdehnung).

    Raises:
        GlbError: Datei unlesbar, ein Mesh ohne ``min``/``max``, oder eine Achse, die
            weder Y noch Z ist (X und Unsinn werden nicht geraten).
    """
    achse = str(up_axis).strip().upper()
    if achse not in ("Y", "Z"):
        raise GlbError(
            f"up_axis={up_axis!r} ist keine Hochachse, die diese Box kennt (Y oder Z).")
    js, binaer = lies_gltf_json(pfad, mit_bin=True)
    gelesen = knotenboxen(js, binaer)
    if gelesen["ohne_grenzen"]:
        fehlend = gelesen["ohne_grenzen"]
        raise GlbError(
            f"{len(fehlend)} Mesh-Knoten tragen keinen POSITION-Accessor mit min/max, "
            f"zuerst: {fehlend[:3]}. Es wird KEINE Box aus dem Rest gebildet."
            + _maengel_satz(gelesen))
    alle = gelesen["knoten"]
    if not alle:
        return None
    lo, hi = _huelle(alle)
    if achse == "Z":
        return [list(lo), list(hi)]
    return [list(v) for v in nach_welt(lo, hi, up_axis="Y")]


def _knoten_darin(knoten, szene) -> set:
    """Die Nummern aller Knoten einer Szene, mit ihren Kindern."""
    dabei, stapel = set(), list(szene.get("nodes") or ())
    while stapel:
        nummer = stapel.pop()
        if nummer not in dabei:
            dabei.add(nummer)
            stapel += knoten[nummer].get("children") or ()
    return dabei


def weitere_szenen(pfad) -> int:
    """Wie viele Szenen der Datei neben der gerechneten noch eigene Körper tragen (A1672).

    Gerechnet wird überall nur die Standardszene (``scene``, sonst die erste), wie in :func:`knotenboxen`. ``0`` auch
    bei einer Datei, die sich nicht lesen lässt: Das sagt der Weg, der sie braucht.
    """
    try:
        js = lies_gltf_json(pfad)
        knoten, szenen, nummer = js.get("nodes") or [], js.get("scenes") or [], js.get("scene", 0)
        if len(szenen) < 2:
            return 0
        je_szene = [{n for n in _knoten_darin(knoten, szene) if "mesh" in knoten[n]} for szene in szenen]
        return sum(bool(koerper - je_szene[nummer]) for koerper in je_szene)
    except Exception:                                        # noqa: BLE001
        return 0


def ausserhalb_der_standardszene(pfad) -> bool:
    """Ob eine Datei mit mehreren Szenen ausserhalb der gerechneten Körper hat, auch in keiner Szene, oder Lichter
    (A1672). Ihr Bild war vorher ein anderes; danach fragen nur die Schlüssel der Speicher."""
    try:
        js = lies_gltf_json(pfad)
        knoten, szenen = js.get("nodes") or [], js.get("scenes") or []
        if len(szenen) < 2:
            return False
        dabei = _knoten_darin(knoten, szenen[js.get("scene", 0)])
        return any(n not in dabei and ("mesh" in k or bool(k.get("extensions"))) for n, k in enumerate(knoten))
    except Exception:                                        # noqa: BLE001
        return False


def _huelle(eintraege):
    lo = [math.inf] * 3
    hi = [-math.inf] * 3
    for _, l, h in eintraege:
        for i in range(3):
            lo[i] = min(lo[i], l[i])
            hi[i] = max(hi[i], h[i])
    return lo, hi


def _unklar_satz(ergebnis: dict) -> str:
    """Was die Form **nicht** entschieden hat — und warum es dastehen muss.

    *Eine Regel, die bei der Hälfte passt, sieht ohne diese Zahl aus wie eine, die alles
    trifft.* Wer die Bauwerksbox liest, soll wissen, wie viele Körper weder als Gelände
    noch als Bauwerk feststanden.
    """
    befund = ergebnis.get("form_befund") or {}
    unklar = befund.get("unklar") or ()
    if not unklar:
        return ""
    namen = ", ".join(f"'{n}'" for n in unklar[:3])
    return (f" NICHT ENTSCHEIDBAR blieben {len(unklar)} Koerper ({namen}"
            f"{', …' if len(unklar) > 3 else ''}): gross und flach, aber zu hoch — "
            f"Gelaendesockel und Tiefgaragendecke sehen an der Form gleich aus. Sie "
            f"zaehlen als BAUWERK, weil Gelaende IN der Maske teurer ist als Gelaende "
            f"daneben; geraten wurde nicht.")


def _zweitmeinung(alle, *, hoch: int, hatte_namen: bool) -> dict:
    """Die Form fragen, wenn die Namensregel nichts getrennt hat.

    Returns:
        Nur die Felder, die sich ändern — ``entschieden_durch``, ``form_befund`` und, bei
        einem Treffer, ``gelaende_namen``.

    **Die Höhenachse ``hoch`` ist die der Datei** (Y: 1, Z: 2), nicht die der Welt: Die
    Knotenboxen aus :func:`knotenboxen` stehen in Dateikoordinaten, und die Umrechnung nach
    Welt geschieht erst danach. *Die Form an bereits gedrehten Boxen zu messen wäre derselbe
    Vorzeichenfehler, der am 01.09.2026 ein Gebäude auf den Kopf gestellt hat.*
    """
    from . import gelaendeform as _gf

    try:
        befund = _gf.gelaende_knoten(alle, hoch=hoch)
    except _gf.GelaendeformError:
        # KEINE AUSKUNFT IST BESSER ALS EINE GERATENE. Eine Szene ohne Ausdehnung gibt
        # keine Anteile her; dann bleibt es bei dem, was die Namensregel ergeben hat.
        return {}

    aus = {"form_befund": {"gelaende": befund["gelaende"], "unklar": befund["unklar"],
                           "urteile": tuple(
                               {"name": u["name"], "urteil": u["urteil"],
                                "grund": u["grund"], **u["merkmale"]}
                               for u in befund["urteile"]
                               if u["urteil"] != _gf.BAUWERK)}}
    if not befund["gelaende"]:
        return aus
    # ALLES WAERE GELAENDE — dann trennt die Form nichts, und eine leere Bauwerksbox
    # waere schlimmer als eine zu grosse. Derselbe Grund wie bei der Namensregel.
    if len(befund["gelaende"]) == len(alle):
        return aus
    if hatte_namen:
        # DIE NAMENSREGEL HAT ETWAS GEFUNDEN, nur zu wenig. Dann bleibt sie zustaendig:
        # Die Form ergaenzt hier NICHT, sie ersetzt auch nicht. *Zwei Regeln, die sich
        # eine Szene teilen, sind zwei Regeln — und dann ist eine davon falsch.*
        return aus
    aus["entschieden_durch"] = "form"
    aus["gelaende_namen"] = tuple(befund["gelaende"])
    return aus


def bauwerksbox(pfad, *, up_axis: str = "Y", regel=ist_gelaende) -> dict:
    """Die Hüllbox der gebauten Substanz einer glb — Weg (b), ohne Blender.

    Das Gegenstück zu ``blender_depth_stage._bbox_bauwerk`` diesseits der Prozessgrenze:
    dieselbe Frage, dieselbe Regel, dieselbe Weigerung, auf die Szenenbox zurückzufallen —
    nur ohne die 40 s Blender.

    Args:
        pfad: Die ``.glb`` (oder ``.gltf``).
        up_axis: Hochachse der Datei. Nur ``"Y"`` — siehe :data:`HOCHACHSEN`.
        regel: Die Geländeregel. Vorgabe ist :func:`aiimaging.maske.ist_gelaende`, und
            der Parameter ist zum **Prüfen** da, nicht zum Ausweichen: Wer hier eine
            eigene Regel übergibt, hat eine zweite Regel, und dann ist eine von beiden
            falsch.

    Returns:
        dict mit

        * ``bbox_szene`` / ``bbox_bauwerk`` — ``[[xmin,ymin,zmin],[xmax,ymax,zmax]]`` in
          **Weltkoordinaten**, unmittelbar an ``kamerasatz`` oder ``--kamera-huellbox``
          übergebbar. ``bbox_bauwerk`` ist ``None``, wenn nichts feststellbar war.
        * ``note`` — **warum** ``None``, oder welcher Vorbehalt an der Box klebt. Leer
          heisst: nichts anzumerken.
        * ``schrumpfung`` — wie viel Grundriss-Breite die Bauwerksbox gegenüber der Szene
          verloren hat, als Anteil (``0.0`` = die Regel hat nichts gefunden, was die
          Rahmung ändert). **Die Zahl, an der man sieht, ob die Regel überhaupt
          gegriffen hat** — siehe die Warnung im Modulkopf.
        * ``n_bauwerk`` / ``n_gelaende`` / ``gelaende_namen`` — was wohin gezählt wurde.
        * ``dauer_s`` — gemessen, nicht geschätzt.

    Raises:
        GlbError: Datei unlesbar, ``up_axis`` unbekannt, oder ein Mesh ohne ``min``/``max``
            (siehe :func:`knotenboxen`).
    """
    return _bauwerksbox(pfad, up_axis=up_axis, regel=regel, hoch=1,
                        welt=lambda lo, hi: nach_welt(lo, hi, up_axis=up_axis))


def grundrissbox(pfad, *, up_axis: str) -> dict:
    """:func:`bauwerksbox` für den Grundriss, in dem ein Mensch seinen Standpunkt anklickt (A1360).

    Mit Y oben ist es dieselbe Antwort. Mit Z oben ist die Welt die Datei, wie in
    :func:`szenenbox` begründet; seit dem 01.09.2026 ist das am echten Blender-Lauf gemessen
    (``contracts.DREHUNG_Z_UP_GRAD``). Der angeklickte Punkt gilt damit in beiden Fassungen
    für dieselbe Stelle am Haus.

    :func:`bauwerksbox` verweigert Z weiterhin, und mit ihr die Rahmung einer Kamera ohne
    eigenen Standpunkt: Daran ändert ein Grundriss nichts.

    Raises:
        GlbError: wie :func:`bauwerksbox`; jede Achse ausser Y und Z wird abgelehnt.
    """
    if str(up_axis).strip().upper() != "Z":
        return bauwerksbox(pfad, up_axis=up_axis)
    return _bauwerksbox(pfad, up_axis=up_axis, regel=ist_gelaende, hoch=2,
                        welt=lambda lo, hi: (list(lo), list(hi)))


def _bauwerksbox(pfad, *, up_axis: str, regel, hoch: int, welt) -> dict:
    """Der gemeinsame Rumpf: ``hoch`` ist die Höhenachse der Datei, ``welt`` rechnet um."""
    beginn = time.monotonic()
    js, binaer = lies_gltf_json(pfad, mit_bin=True)
    gelesen = knotenboxen(js, binaer)
    if gelesen["ohne_grenzen"]:
        fehlend = gelesen["ohne_grenzen"]
        raise GlbError(
            f"{len(fehlend)} Mesh-Knoten tragen keinen POSITION-Accessor mit min/max, "
            f"zuerst: {fehlend[:3]}. glTF 2.0 verlangt beides (Abschnitt 3.6.2.1); diese "
            "Datei hält den Vertrag nicht. Es wird KEINE Box aus dem Rest gebildet: Sie "
            "wäre zu klein, die Kamera stünde zu nah, und das Bauwerk wäre angeschnitten "
            "— ohne dass der Zahl etwas anzusehen wäre. Wer diese Datei rahmen will, "
            "nimmt den Blender-Weg (a)." + _maengel_satz(gelesen))

    alle = gelesen["knoten"]
    ergebnis = {"bbox_szene": None, "bbox_bauwerk": None, "note": "",
                "schrumpfung": None, "n_bauwerk": 0, "n_gelaende": 0,
                "groesster_bauwerksknoten": None,
                # WELCHE REGEL ENTSCHIEDEN HAT — seit dem 07.09.2026.
                #
                # *Eine Box, der man nicht ansieht, woher sie kommt, ist die Box, die am
                # echten Bestand um 2,32 % schrumpfte und wie eine Loesung aussah.*
                # "name" = die Wortliste, "form" = die Zweitmeinung aus
                # `gelaendeform`, "keine" = nichts hat getrennt.
                "entschieden_durch": "keine", "form_befund": None,
                "gelaende_namen": (), "n_knoten": len(alle),
                "dauer_s": 0.0, "up_axis": str(up_axis).strip().upper()}

    if not alle:
        ergebnis["note"] = (
            "Die Datei trägt keinen einzigen Mesh-Knoten. Das ist kein Gelände-Befund, "
            "sondern eine leere Szene — und über eine leere Szene sagt keine Rahmung etwas.")
        ergebnis["dauer_s"] = time.monotonic() - beginn
        return ergebnis

    ergebnis["bbox_szene"] = [list(v) for v in welt(*_huelle(alle))]

    gelaende = [k for k in alle if regel(k[0])]
    bauwerk = [k for k in alle if not regel(k[0])]
    if gelaende:
        ergebnis["entschieden_durch"] = "name"
    ergebnis["n_gelaende"] = len(gelaende)
    ergebnis["n_bauwerk"] = len(bauwerk)
    ergebnis["gelaende_namen"] = tuple(n for n, _, _ in gelaende)

    if not bauwerk:
        # Wortgleich mit `blender_depth_stage._bbox_bauwerk`, und das ist Absicht: Zwei
        # Wege zur selben Zahl sollen bei derselben Lage dieselbe Auskunft geben.
        ergebnis["note"] = (
            f"Kein einziger Mesh-Knoten blieb nach der Gelaenderegel uebrig "
            f"({len(gelaende)} als Gelaende erkannt). Entweder besteht die Szene nur aus "
            f"Gelaende — dann ist der Auftrag ohne Bauwerk —, oder die Namen tragen die "
            f"Unterscheidung nicht. Es wird NICHT auf die Szenenbox zurueckgefallen.")
        ergebnis["dauer_s"] = time.monotonic() - beginn
        return ergebnis

    ergebnis["bbox_bauwerk"] = [list(v) for v in welt(*_huelle(bauwerk))]

    # Die Zahl, die einen wirkungslosen Filter von einem wirksamen unterscheidet.
    #
    # Gemessen an der **Grundriss-Diagonale**, und die Wahl ist hergeleitet, nicht bequem:
    # Den Abstand setzt `sichtbare_breite = |dx·sin a| + |dy·cos a|`, und deren Grösstwert
    # über alle Blickrichtungen ist genau `sqrt(dx² + dy²)`. Die Diagonale ist also die
    # Kante, an der die weiteste der zwölf Kameras hängt.
    #
    # `max(dx, dy)` — die Form, die `rahmungsverhaeltnis` benutzt — wäre hier irreführend:
    # An der Bestandsdatei vom 28.08.2026 schrumpft nur dy (136,50 → 130,12), dx bleibt.
    # Über `max` gemessen ergäbe das **0,5 %**, über die Diagonale **2,3 %** — und die
    # zweite Zahl ist die, die zur gemessenen Abstandsänderung von 2,1 % passt.
    def breite(box):
        return math.hypot(box[1][0] - box[0][0], box[1][1] - box[0][1])

    b_szene = breite(ergebnis["bbox_szene"])
    b_bau = breite(ergebnis["bbox_bauwerk"])
    ergebnis["schrumpfung"] = (1.0 - b_bau / b_szene) if b_szene > 0.0 else 0.0

    # DIE ZWEITMEINUNG — sie spricht NUR, wenn die Namensregel schweigt.
    #
    # *Keine zweite Regel, sondern eine Zweitmeinung.* Der Unterschied ist der ganze Bau:
    # Eine zweite Regel widerspricht der ersten, dann sind zwei im Spiel und eine davon
    # ist falsch — genau davor warnt der Docstring beim Parameter `regel`. Eine
    # Zweitmeinung ueberstimmt nichts; sie wird gefragt, wenn die erste nichts gefunden
    # hat.
    #
    # Die Bedingung ist dieselbe Schwelle, die hier ohnehin schon warnt. Am echten
    # Bestand greift sie: 2,32 % Schrumpfung, also weit unter GERINGE_SCHRUMPFUNG.
    if regel is ist_gelaende and ergebnis["schrumpfung"] < GERINGE_SCHRUMPFUNG:
        ergebnis.update(_zweitmeinung(alle, hoch=hoch, hatte_namen=bool(gelaende)))
        if ergebnis["entschieden_durch"] == "form":
            gelaende = [k for k in alle if k[0] in set(ergebnis["gelaende_namen"])]
            bauwerk = [k for k in alle if k[0] not in set(ergebnis["gelaende_namen"])]
            ergebnis["n_gelaende"], ergebnis["n_bauwerk"] = len(gelaende), len(bauwerk)
            ergebnis["bbox_bauwerk"] = [list(v) for v in welt(*_huelle(bauwerk))]
            b_bau = breite(ergebnis["bbox_bauwerk"])
            ergebnis["schrumpfung"] = (1.0 - b_bau / b_szene) if b_szene > 0.0 else 0.0

    if not gelaende:
        ergebnis["note"] = (
            "Kein Knoten wurde als Gelaende erkannt; die Bauwerksbox ist hier gleich der "
            "Szenenbox. Das ist ein gueltiges Ergebnis und kein Rueckfall — aber ein "
            "Bruch zwischen Rahmung und Messung ist damit auch nicht feststellbar."
            + _unklar_satz(ergebnis))
    elif ergebnis["entschieden_durch"] == "form":
        ergebnis["note"] = (
            f"DIE NAMENSREGEL HAT NICHTS GETRENNT — die FORM hat entschieden. "
            f"{len(gelaende)} Knoten sind an ihrer Gestalt als Gelaende erkannt "
            f"(gross im Grundriss, flach, unten), die Rahmung wird dadurch um "
            f"{ergebnis['schrumpfung']:.1%} enger. Die Namen dieser Knoten tragen keines "
            f"der Woerter aus maske.GELAENDE_WOERTER; welches Merkmal je Knoten "
            f"entschieden hat, steht in `form_befund`."
            + _unklar_satz(ergebnis))
    elif ergebnis["schrumpfung"] < GERINGE_SCHRUMPFUNG:
        # UND ER NENNT DEN GROESSTEN VERDAECHTIGEN BEIM NAMEN.
        #
        # Bis zum 01.09.2026 nannte diese Meldung das Beispiel VOM 01.09. — 'Toposolid',
        # 'Sub-Division', 'Umgebung - Gras'. Fuer genau diesen Bestand war das die
        # Auskunft; fuer den naechsten ist es eine fremde Anekdote. Was der Betreiber
        # braucht, ist der groesste Knoten, den die Regel in DIESER Datei als Bauwerk
        # gezaehlt hat: Wenn ein einziges Objekt die halbe Szene aufspannt, ist es das
        # Gelaende, und sein Name sagt, welches Wort der Regel fehlt.
        groesster = max(bauwerk, key=lambda k: breite(welt(k[1], k[2])))
        b_gross = breite(welt(groesster[1], groesster[2]))
        ergebnis["groesster_bauwerksknoten"] = {
            "name": groesster[0], "breite_m": round(b_gross, 3),
            "anteil_szene": round(b_gross / b_szene, 4) if b_szene > 0.0 else None}
        ergebnis["note"] = (
            f"Die Gelaenderegel hat {len(gelaende)} Knoten aussortiert, die Rahmung wird "
            f"davon aber nur um {ergebnis['schrumpfung']:.1%} enger — unter "
            f"{GERINGE_SCHRUMPFUNG:.0%}. Das SIEHT nach einer Bauwerksbox aus und wirkt "
            f"wie keine. DER GROESSTE KNOTEN, DEN DIE REGEL HIER ALS BAUWERK ZAEHLT, "
            f"heisst '{groesster[0]}' und spannt {b_gross:.2f} m auf, also "
            f"{b_gross / b_szene:.0%} der Szene — wenn das kein Bauteil ist, fehlt der "
            f"Regel genau sein Wort. Wer eine wirksame Box braucht, ergaenzt die REGEL an "
            f"ihrer einen Stelle (maske.GELAENDE_WOERTER) — nicht diesen Aufruf. "
            f"Gemessen am 01.09.2026 an einem Bestand, dessen Gelaende "
            f"'IfcCovering_Toposolid_1' hiess: Abstand sank um 2,1 % statt um 34,5 %.")

    ergebnis["dauer_s"] = time.monotonic() - beginn
    return ergebnis


#: Unter diesem Schrumpf gilt die Bauwerksbox als nicht verschieden von der Szene: Die
#: Namensregel hat kein Gelände gefunden, und eine Rahmung danach änderte nichts.
MINDEST_SCHRUMPFUNG = 0.02


def rahmungsbox(pfad, *, up_axis: str = "Y") -> dict:
    """Die Box, nach der eine Kamera rahmen soll: das **Bauwerk**, wo es erkennbar ist.

    **Anlass (Owner-Entscheid 30.09.2026, Sitzung 73 §12/§13).** Gerahmt nach der Szene
    füllte der Testbau mit Geländeplatte 2,0 % des Bildes, nach dem Bauwerk 21,0 % (echtes
    Blender, Material-ID gezählt). Ein Gebäude auf 2 % ist für das Bildmodell ein Detail —
    die Tiefensteuerung hatte kaum etwas zu steuern.

    Returns:
        ``{box, nach, grund}`` — ``box`` ist die Bauwerksbox oder ``None`` (dann rahmt
        der Aufrufer nach der Szene wie bisher), ``nach`` ist ``"bauwerk"`` oder
        ``"szene"``, ``grund`` sagt warum. Nie eine Ausnahme: Eine unlesbare Datei heisst
        «nach der Szene», nicht «kein Bild».

    Mit Z oben liest sie dieselbe Box über :func:`grundrissbox` (A1397); vorher rahmte die Kamera dort
    immer das ganze Gelände. ``szene_ist_bauwerk`` steht weiter nur bei Y oben: Der Abholer schaltet
    damit den Ausschnitt langer, flacher Bauten ein, und ohne Gelände soll sich bei Z oben nichts ändern.
    """
    try:
        aus = grundrissbox(pfad, up_axis=up_axis)
    except Exception as fehler:                          # noqa: BLE001
        # Nur die Art des Fehlers, nicht sein Text: Der nennt den Pfad, und ein Pfad
        # dieser Maschine gehoert nicht in ein Ergebnis (Regel 3).
        return {"box": None, "nach": "szene",
                "grund": f"Bauwerksbox nicht lesbar ({type(fehler).__name__}) — nach der "
                         f"Szene gerahmt."}
    box = aus.get("bbox_bauwerk")
    schrumpf = aus.get("schrumpfung")
    if box is None:
        return {"box": None, "nach": "szene",
                "grund": f"Kein Bauwerk erkennbar: {aus.get('note') or 'ohne Angabe'}."}
    if not isinstance(schrumpf, (int, float)) or schrumpf < MINDEST_SCHRUMPFUNG:
        return {"box": None, "nach": "szene", "szene_ist_bauwerk": aus["up_axis"] == "Y",
                "grund": (f"Die Bauwerksbox ist praktisch die Szene (Schrumpfung "
                          f"{schrumpf!r}) — die Namensregel fand kein Gelände.")}
    return {"box": box, "nach": "bauwerk",
            "grund": f"Gerahmt nach dem Bauwerk (Grundriss {schrumpf:.0%} schmaler als die Szene)."}


def _main(argv=None) -> int:                              # pragma: no cover
    import argparse

    ap = argparse.ArgumentParser(
        description="Hüllbox der gebauten Substanz aus einer glb — ohne Blender.")
    ap.add_argument("glb")
    ap.add_argument("--up-axis", default="Y")
    ap.add_argument("--nur-huellbox", action="store_true",
                    help="Nur die sechs Zahlen für --kamera-huellbox, sonst nichts.")
    a = ap.parse_args(argv)

    try:
        aus = bauwerksbox(a.glb, up_axis=a.up_axis)
    except GlbError as e:
        print(str(e), flush=True)
        return 2
    if a.nur_huellbox:
        if aus["bbox_bauwerk"] is None:
            print(aus["note"], flush=True)
            return 1
        lo, hi = aus["bbox_bauwerk"]
        print(",".join(f"{v:.6f}" for v in (*lo, *hi)), flush=True)
        return 0
    aus = dict(aus)
    aus["gelaende_namen"] = list(aus["gelaende_namen"])[:20]
    print(json.dumps(aus, indent=2, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":                                # pragma: no cover
    raise SystemExit(_main())
