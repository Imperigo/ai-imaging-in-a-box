"""Die Wege A bis E: derselbe Bildauftrag, und je Weg genau der Unterschied, der ihn ausmacht.

C ist der Auftrag, den das Produkt heute stellt, unverändert (``grundlage.py`` fängt ihn ab).
Jeder andere Weg wird aus ihm abgeleitet, damit Prompt, Tiefe, Seed und Schritte gleich bleiben.

C, D und E gehen durch ``render.rendere`` wie im Produkt. A und B weist diese Stelle ab
(Masstreue, 30.10.2026), und dabei bleibt es: Dieses Messwerkzeug ruft für sie das geladene Modell
direkt, mit demselben Parametersatz, den auch ``rendere`` baut.
"""
from __future__ import annotations

import dataclasses
from pathlib import Path

from aiimaging import backbone, render

#: Weg → Titel und Satz der Tafel.
WEGE = {
    "A": ("Nur Prompt", "Nur der Prompt aus den Modelldaten. Tiefe und Grundrender wirken nicht mit."),
    "B": ("Nur Tiefe", "Prompt und Tiefenbild. Der Grundrender wirkt nicht mit."),
    "C": ("Grundrender und Tiefe", "Wie heute im Produkt: Start vom Grundrender, dazu die Tiefe; "
                                    "ausserhalb des Hauses bleibt der Grundrender stehen."),
    "D": ("Wie C, mit Linien", "Wie C, dazu die Kanten aus dem 3D-Modell."),
    "E": ("Haus streng, Umgebung frei", "Wie D, aber umgekehrt gehalten: Das Haus hält am Grundrender "
                                        "fest, Himmel, Boden und Bäume malt das Modell frei."),
}
SATZ_F = ("Weg F (Normalen aus dem 3D-Modell) entfällt: Das ControlNet dieses Bildmodells kennt keine "
          "Normalen, nur Canny, HED, Tiefe, Pose und MLSD.")
GEGENPROBE = ("A", "B")

#: Die Werte der Messschalter von A1802 (``anhang/20261224-A1802/schalter.md``).
LINIEN_STAERKE = 0.35
HAUS_HALTEN = 0.5                                          # Vorgabe; die Vorprobe von A1802 legt sie fest

SCHRITTE = 20


class WegError(RuntimeError):
    """Dieser Weg lässt sich hier nicht oder nicht wie beschrieben rechnen."""


class WegFehlt(WegError):
    """Der Weg ist mit dieser Fassung nicht rechenbar; das ist kein Fehlschlag."""


def auftrag_c(grund: dict, seed: int, ausgabe_png) -> render.RenderAuftrag:
    felder = dict(grund["auftrag"], seed=int(seed), ausgabe_png=str(ausgabe_png))
    if felder["schritte"] != SCHRITTE:
        raise WegError(f"Das Produkt bestellt {felder['schritte']} Schritte, erwartet waren {SCHRITTE}.")
    if not (felder["beauty_png"] and felder["bildeingang_staerke"] and felder["umriss_halten_png"]):
        raise WegError("Der Auftrag des Produkts trägt nicht mehr Grundrender, Bildeingang und "
                       "gehaltenen Umriss: C wäre nicht «wie heute».")
    return render.RenderAuftrag(**felder)


def auftrag(weg: str, grund: dict, seed: int, ausgabe_png) -> tuple[render.RenderAuftrag, dict | None]:
    """``(RenderAuftrag, bildweg)`` eines Wegs; ``bildweg`` sind die Schalter von A1802 oder None."""
    c = auftrag_c(grund, seed, ausgabe_png)
    if weg == "C":
        return c, None
    if weg in GEGENPROBE:
        ohne = dataclasses.replace(c, beauty_png=None, bildeingang_staerke=None, umriss_halten_png=None)
        # A: Die Pipeline verlangt ein Steuerbild. Mit Gewicht 0 wird jeder Zusatz des ControlNet mit
        # null multipliziert; das Tiefenbild kann das Bild nicht ändern (Probe mit echter Pipeline).
        return (dataclasses.replace(ohne, controlnet_staerke=0.0) if weg == "A" else ohne), None
    if weg not in WEGE:
        raise WegError(f"unbekannter Weg {weg!r}")
    a1802 = grund.get("a1802") or {}
    if not hasattr(render, "Bildwegschalter"):
        raise WegFehlt("Diese Fassung kennt die Schalter von A1802 nicht.")
    if not a1802.get("linien"):
        raise WegFehlt(f"Kein Linienbild. {a1802.get('grund') or ''}".strip())
    schalter = {"linien_png": a1802["linien"], "linien_staerke": LINIEN_STAERKE}
    if weg == "D":
        return c, schalter
    if not a1802.get("haus_halten"):
        raise WegFehlt(f"Keine Haltemaske. {a1802.get('grund') or ''}".strip())
    return (dataclasses.replace(c, umriss_halten_png=None),
            dict(schalter, haus_halten_png=a1802["haus_halten"], haus_halten=grund.get("haus_halten", HAUS_HALTEN)))


def rechne(weg: str, grund: dict, seed: int, ausgabe_png, modell) -> dict:
    """Ein Bild rechnen. Wirft mit Grund, wenn es nicht der beschriebene Weg war."""
    a, schalter = auftrag(weg, grund, seed, ausgabe_png)
    if weg in GEGENPROBE:
        antwort = _direkt(a, modell)
        erwartet = render.MODUS_TXT2IMG
    else:
        zusatz = {"bildweg": render.Bildwegschalter(**schalter)} if schalter else {}
        antwort = render.rendere(a, modell=modell, **zusatz)
        if antwort["status"] != render.STATUS_OK:
            raise WegError(antwort.get("error") or "; ".join(antwort.get("maengel") or ()) or "ohne Grund")
        erwartet = render.MODUS_BILD_UND_TIEFE
    if antwort.get("modus_gerechnet") != erwartet:
        raise WegError(f"Bestellt war {erwartet!r}, gerechnet wurde {antwort.get('modus_gerechnet')!r}.")
    if Path(str(antwort.get("bild_png"))).resolve() != Path(ausgabe_png).resolve():
        raise WegError("Das Bild liegt nicht am bestellten Ort.")
    parameter = antwort["parameter"]
    if schalter and not isinstance(parameter.get("bildweg"), dict):
        raise WegError("Die Schalter von A1802 stehen nicht im Ergebnis; ob sie wirkten, ist nicht belegt.")
    if parameter.get("umriss_halten_png") and not parameter.get("umriss_halten_schritte"):
        raise WegError("«Umriss halten» war bestellt, gehalten wurde nichts.")
    return {"parameter": parameter, "hinweise": list(antwort.get("hinweise") or ()),
            "schritte_gerechnet": antwort.get("schritte_gerechnet"),
            "modus_gerechnet": antwort.get("modus_gerechnet"),
            "ruf": "direkt" if weg in GEGENPROBE else "render.rendere"}


def _direkt(a: render.RenderAuftrag, modell) -> dict:
    """A und B: alle Prüfungen des Produkts gelten, ausser der einen, um die es hier geht."""
    maengel = [m for m in render.pruefe_auftrag(a) if m != render.masstreue_satz_ohne_beauty()]
    if maengel:
        raise WegError("; ".join(maengel))
    parameter = render._baue_parameter(a, backbone.hole(a.backbone))
    antwort = modell(parameter)
    if not Path(a.ausgabe_png).is_file():
        raise WegError("Das Modell hat kein Bild geschrieben.")
    return dict(antwort, parameter=parameter)


def beschreibung() -> dict:
    """Was den Vergleich bestimmt; geht in den Fingerabdruck des Laufs."""
    return {"wege": {k: list(v) for k, v in WEGE.items()}, "schritte": SCHRITTE,
            "linien_staerke": LINIEN_STAERKE, "f": SATZ_F}
