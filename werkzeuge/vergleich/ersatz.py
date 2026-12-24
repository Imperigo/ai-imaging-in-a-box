"""Ersatz für Bildmodell und Tiefenschätzer: prüft Ablauf und Ablage ohne Karte und ohne torch.

Es entstehen keine KI-Bilder. Jeder Weg bekommt ein anderes, wiederholbares Bild, das nur von
Prompt, Seed und den wirksamen Steuerbildern abhängt. Die Tafel sagt es gross.
"""
from __future__ import annotations

import hashlib

from aiimaging import bildlesen, bildschreiben, render


def bildmodell(parameter: dict) -> dict:
    tiefe, breite, hoehe = bildlesen.lies_png_graustufen(parameter["depth_png"])
    keim = hashlib.sha256(f"{parameter['prompt']}|{parameter['seed']}".encode()).digest()
    if parameter["modus"] == render.MODUS_BILD_UND_TIEFE:
        basis, _, _ = bildlesen.lies_png_farben(parameter["beauty_png"])
        zug = [(b % 13) - 6 for b in keim[:3]]
    else:
        w = parameter["controlnet_staerke"]
        basis = [(v, v, v) for v in (int(127 + w * (255 * t - 127)) for t in tiefe)]
        zug = [b % 60 for b in keim[:3]]
    schalter = parameter.get("bildweg")
    if schalter:
        zug = [z + 9 for z in zug]
    farben = [tuple(min(255, max(0, k + z)) for k, z in zip(p, zug)) for p in basis]
    bildschreiben.schreibe_farb_png(parameter["ausgabe_png"], farben, breite, hoehe)
    aus = {"bild_png": parameter["ausgabe_png"], "hinweise": ["Ersatzmodell: kein KI-Bild."],
           "schritte_gerechnet": parameter["schritte"], "modus_bestellt": parameter["modus"],
           "modus_gerechnet": parameter["modus"]}
    if parameter.get("umriss_halten_png"):
        aus["umriss_halten_schritte"] = parameter["schritte"]
    return aus


def tiefenmodell(parameter: dict) -> dict:
    werte, breite, hoehe = bildlesen.lies_png_luminanz(parameter["bild_png"])
    return {"tiefen": werte, "breite": breite, "hoehe": hoehe}
