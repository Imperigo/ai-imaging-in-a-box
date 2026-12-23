"""Haus und Gelände einer glb, ohne Blender gelesen, und die Kameras darüber (A1597, A1604).

Die Seite fragt hier nach dem Boden an einem Punkt, die Vorschau der Knotenansicht und die Planung des
Umfelds stellen damit dieselbe Kamera wie der Blender-Runner. Gerechnet wird in :mod:`aiimaging.kameras`.
"""
from __future__ import annotations

import os
import struct
import threading

from . import glbbox, kameras, kosmo_szene, maske, umfeld


#: Das zuletzt gelesene Gelände: ein Eintrag, denn gefragt wird bei jedem Punkt nach demselben Modell.
_ZULETZT: list = [None, None]              # Schlüssel und Inhalt
_SPERRE = threading.Lock()
#: Mehr Dreiecke liest die Seite nicht. Darüber sagt sie, dass sich das Gelände nicht lesen lässt.
DREIECKE_HOECHSTENS = 1_000_000


def dreiecke_der_knoten(glb, namen, achse) -> list | None:
    """Die Dreiecke dieser Knoten in Weltmetern mit Z oben, ``None``, wenn eines nicht lesbar ist."""
    js, binaer = umfeld._glb_teile(glb)
    if any(glbbox.EXT_INSTANZEN in (k.get("extensions") or {}) for k in js.get("nodes") or ()
           if str(k.get("name") or "") in namen):
        return None
    try:
        dreiecke = umfeld._dreiecke(js, binaer, namen, hoechstens=DREIECKE_HOECHSTENS)
    except (KeyError, ValueError, IndexError, TypeError, struct.error):
        return None
    if dreiecke is not None and achse == "Z":       # gelesen wird wie mit Y oben, das geht hier zurück
        dreiecke = [tuple((x, z, -y) for x, y, z in d) for d in dreiecke]
    return dreiecke


def lies(glb, achse: str) -> dict:
    """Haus und Gelände des Modells, nach denselben Regeln wie der Runner: Name, Form, ``extras.role``.

    ``dreiecke`` ist leer, wenn kein Gelände erkannt ist, und ``None``, wenn es sich nicht lesen lässt.
    """
    stand = os.stat(glb)
    schluessel = (str(glb), stand.st_mtime_ns, stand.st_size, achse)
    with _SPERRE:
        if _ZULETZT[0] == schluessel:
            return _ZULETZT[1]
        riss = glbbox.grundrissbox(glb, up_axis=achse)
        knoten = [(name, *(glbbox.nach_welt(lo, hi, up_axis="Y") if achse == "Y" else (lo, hi)))
                  for name, lo, hi in glbbox.knotenboxen(*glbbox.lies_gltf_json(glb, mit_bin=True))["knoten"]]
        rolle = (kosmo_szene.gelaende_in_glb(glb) or {}).get("knoten") or ()
        namen = {name for name, _, _ in knoten
                 if name in riss["gelaende_namen"] or name in rolle or maske.ist_gelaende(name)}
        haus = [k for k in knoten if k[0] not in namen]
        box = [[f(k[i][a] for k in haus) for a in range(3)] for i, f in ((1, min), (2, max))] if haus else None
        inhalt = {"glb": glb, "achse": achse, "haus": haus, "box": box,
                  "unterkante": riss["bbox_bauwerk"][0][2] if riss["bbox_bauwerk"] else None,
                  "dreiecke": dreiecke_der_knoten(glb, namen, achse) if namen and haus else []}
        _ZULETZT[:] = [schluessel, inhalt]
        return inhalt


def kamerasatz_ueber_dem_boden(glb, achse: str, box, *, kuerzel, **fest) -> dict:
    """:func:`aiimaging.kameras.kamerasatz`, mit jeder Kamera über dem Gelände wie im Runner.

    Ohne erkanntes oder lesbares Gelände ist es der Satz wie bisher. ``gelaende`` sagt, was galt:
    ``da``, ``keines`` oder ``unlesbar``.
    """
    satz = kameras.kamerasatz(box, kuerzel=list(kuerzel), **fest)
    try:
        g = lies(glb, achse)
    except (glbbox.GlbError, OSError, ValueError):
        g = {"dreiecke": None}
    if not g["dreiecke"]:
        return {**satz, "gelaende": "unlesbar" if g["dreiecke"] is None else "keines"}
    boden = {"dreiecke": g["dreiecke"], "haus": g["box"]}
    augenhoehe = satz["augenhoehe_m"]
    gestellt = []
    for eines in kuerzel:
        angaben = {"kuerzel": [eines], **fest}
        gestellt.extend(kameras.satz_ueber_dem_boden(kameras.kamerasatz(box, **angaben), box, boden,
                                                     augenhoehe, angaben)["kameras"])
    return {**satz, "kameras": gestellt, "gelaende": "da"}
