"""Umriss halten: ausserhalb des Hauses bleibt das Grundbild (Messschalter ``vis.umriss_halten``).

**Anlass** (Strang «Treue», 21.10.2026; Planblatt ``docs/PLAN_MATERIAL_UND_UMRISS_2026-10-21.md``):
Das Bildmodell baut fast immer über den Umriss hinaus — ``ausserhalb_umriss_anteil`` liegt
bei den Aussenbildern aus 295–300 bei rund 2,0–2,3, nur das Gipsmodell bleibt darin. Weder
der Zusatz «empty background, no other buildings» noch ``faithful`` 1,0 noch ein Negativprompt
(Führung 0,0) halten das Haus. Dieses Modul hält darum den Bereich **ausserhalb** des Hauses
fest: Dort gilt das Cycles-Bild der Grundlage (Himmel, Boden, Umgebung), innen malt die KI.

Zwei Arten, beide Messschalter, **Vorgabe aus**:

* ``nachher`` (:func:`halte_datei`) — Maskenmischung **nach** dem KI-Schritt. Rechnet ohne
  Grafikkarte, an jedem Bildmodell. Grenze: Die KI hat ohne Wissen um die Mischung gemalt;
  was sie neben das Haus gesetzt hat, wird abgeschnitten, nicht neu gemalt. An der Kante
  kann eine Naht stehen.
* ``im_lauf`` (:func:`halte_latenten`, angewandt in ``render._pipeline_adapter``) — der
  Hintergrund wird **in jedem Schritt** des Fahrplans auf das verrauschte Cycles-Bild
  zurückgesetzt (bekannt als «blended latent diffusion»). Das Modell sieht dabei in jedem
  Schritt, was neben dem Haus steht, und malt die Kante passend. Nur an Pipelines, die
  ``callback_on_step_end`` mit ``latents`` annehmen (Z-Image, gelesen an diffusers 0.39.0
  und am Stand 0.42.0.dev0).

**Was es nicht ist:** keine Formkorrektur **im** Haus. Was die KI innerhalb des Umrisses
falsch baut (Stufe Hauptbau/Anbau, Dachaufbau), bleibt. Und der Bereich ausserhalb ist danach
das Cycles-Bild — mit Stimmung ein Himmel mit Licht, ohne Stimmung der graue Hintergrund.

Die Bauwerksmaske kommt aus dem Material-ID-Pass (:func:`aiimaging.maske.maske_aus_bericht`):
``True``, wo das Bauwerk steht — ohne Gelände, ohne Umgebung (Splat). Gelände und Umgebung
sind Grundlage und bleiben damit, wie Cycles sie zeigt (E97: Grundlagen werden direkt
dargestellt). Um das Haus bleibt ein **Rand** frei (:data:`RAND_ANTEIL`, dieselbe Zahl, mit
der ``baumasse`` den Rand um die Silhouette auslässt), damit Dachkanten und Vorsprünge, die
die KI ein paar Bildpunkte versetzt, nicht abgeschnitten werden.

Abhängigkeiten: nur :mod:`aiimaging.bildlesen`, :mod:`aiimaging.bildschreiben`,
:mod:`aiimaging.baumasse` — reine stdlib, kein numpy (der Kern rechnet ohne). Die Rechnung
in :func:`halte_latenten` ist reine Arithmetik und nimmt torch-Tensoren wie Zahlen.
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import Sequence

from . import baumasse, bildlesen, bildschreiben

#: Die beiden Arten des Schalters — wörtlich die Werte von ``vis.umriss_halten``.
ART_NACHHER = "nachher"
ART_IM_LAUF = "im_lauf"
ARTEN = (ART_NACHHER, ART_IM_LAUF)

#: Kennung der Methode im Vermerk.
METHODE_NACHHER = "maskenmischung_nach_dem_ki_schritt"
METHODE_IM_LAUF = "hintergrund_im_fahrplan_festgehalten"

#: Der freie Rand um das Haus, als Anteil der langen Bildseite. **Dieselbe Zahl wie
#: ``baumasse.RAND_ANTEIL``** (2 %): Was die Messung als Rand der Silhouette nicht zählt,
#: darf die KI auch malen. Gesetzt, nicht gemessen.
RAND_ANTEIL = baumasse.RAND_ANTEIL
RAND_MIN_PX = baumasse.RAND_MIN_PX

#: Der weiche Übergang ausserhalb des Rands, als Anteil der langen Bildseite (1 %, bei
#: 960 px rund 10 Bildpunkte). Gesetzt, nicht gemessen — gegen eine harte Naht.
WEICH_ANTEIL = 0.01

#: Unterordner neben den Kamerabildern, in dem das KI-Bild **ohne** Halten liegen bleibt —
#: für die Tafel und die Nachprüfung (wie beim Farbabgleich).
ORDNER_OHNE = "_ohne_umriss_halten"

#: Unterordner für die Freigabemaske der Art ``im_lauf`` (weiss = die KI malt).
ORDNER_MASKE = "_umriss_halten"

#: Der Anfang aller Sätze dieses Schalters — Proben und Auswerter suchen danach.
SATZ = "UMRISS HALTEN (Messschalter vis.umriss_halten)"


class UmrissHaltenError(ValueError):
    """Bild, Grundbild und Maske passen nicht zusammen (Grösse, leer)."""


def rand_px(breite: int, hoehe: int, anteil: float = RAND_ANTEIL) -> int:
    """Der freie Rand in Bildpunkten — mindestens :data:`RAND_MIN_PX`."""
    return max(RAND_MIN_PX, int(round(float(anteil) * max(int(breite), int(hoehe)))))


def weich_px(breite: int, hoehe: int, anteil: float = WEICH_ANTEIL) -> int:
    """Die Breite des weichen Übergangs in Bildpunkten (0 heisst harte Kante)."""
    return max(0, int(round(float(anteil) * max(int(breite), int(hoehe)))))


def _pruefe_maske(maske, breite: int, hoehe: int) -> None:
    if breite <= 0 or hoehe <= 0:
        raise UmrissHaltenError(f"Bildgroesse {breite} x {hoehe} ist leer.")
    if maske is None or len(maske) != breite * hoehe:
        raise UmrissHaltenError(
            f"Die Bauwerksmaske hat {0 if maske is None else len(maske)} Punkte, das Bild "
            f"{breite} x {hoehe} = {breite * hoehe}.")


def abstand_px(maske: Sequence[bool], breite: int, hoehe: int) -> list[float]:
    """Abstand jedes Bildpunkts zum nächsten Hauspunkt, in Bildpunkten (0 auf dem Haus).

    Zwei Durchgänge mit Gewichten 1 (gerade) und √2 (schräg) — eine Näherung des
    euklidischen Abstands auf wenige Prozent, ohne numpy. Ohne Hauspunkt überall ``inf``.
    """
    _pruefe_maske(maske, breite, hoehe)
    inf = math.inf
    d = [0.0 if m else inf for m in maske]
    s2 = math.sqrt(2.0)
    b = breite
    for y in range(hoehe):
        z = y * b
        for x in range(b):
            i = z + x
            v = d[i]
            if v == 0.0:
                continue
            if x > 0 and d[i - 1] + 1.0 < v:
                v = d[i - 1] + 1.0
            if y > 0:
                o = i - b
                if d[o] + 1.0 < v:
                    v = d[o] + 1.0
                if x > 0 and d[o - 1] + s2 < v:
                    v = d[o - 1] + s2
                if x < b - 1 and d[o + 1] + s2 < v:
                    v = d[o + 1] + s2
            d[i] = v
    for y in range(hoehe - 1, -1, -1):
        z = y * b
        for x in range(b - 1, -1, -1):
            i = z + x
            v = d[i]
            if v == 0.0:
                continue
            if x < b - 1 and d[i + 1] + 1.0 < v:
                v = d[i + 1] + 1.0
            if y < hoehe - 1:
                u = i + b
                if d[u] + 1.0 < v:
                    v = d[u] + 1.0
                if x < b - 1 and d[u + 1] + s2 < v:
                    v = d[u + 1] + s2
                if x > 0 and d[u - 1] + s2 < v:
                    v = d[u - 1] + s2
            d[i] = v
    return d


def freigabe(maske: Sequence[bool], breite: int, hoehe: int, *, rand: int,
             weich: int = 0) -> list[float]:
    """Wie viel vom KI-Bild je Bildpunkt gilt: 1 auf dem Haus und im Rand, 0 weit weg.

    Zwischen ``rand`` und ``rand + weich`` fällt der Wert linear ab. ``weich`` 0 heisst
    harte Kante (so für die Maske der Art ``im_lauf``, die danach ohnehin auf die Zellen des
    Modells gerundet wird).
    """
    abstand = abstand_px(maske, breite, hoehe)
    rand = float(max(0, rand))
    weich = float(max(0, weich))
    aus = []
    for d in abstand:
        if d <= rand:
            aus.append(1.0)
        elif weich > 0 and d < rand + weich:
            aus.append(1.0 - (d - rand) / weich)
        else:
            aus.append(0.0)
    return aus


def mische(ki: Sequence[Sequence[int]], grund: Sequence[Sequence[int]],
           anteil_ki: Sequence[float]) -> list[tuple[int, int, int]]:
    """Je Bildpunkt ``a·KI + (1−a)·Grund``, gerundet auf 8 Bit."""
    if not (len(ki) == len(grund) == len(anteil_ki)):
        raise UmrissHaltenError(
            f"Ungleiche Laengen: KI {len(ki)}, Grundbild {len(grund)}, Maske {len(anteil_ki)}.")
    aus = []
    for k, g, a in zip(ki, grund, anteil_ki):
        if a >= 1.0:
            aus.append((int(k[0]), int(k[1]), int(k[2])))
        elif a <= 0.0:
            aus.append((int(g[0]), int(g[1]), int(g[2])))
        else:
            aus.append(tuple(int(round(a * kk + (1.0 - a) * gg)) for kk, gg in zip(k[:3], g[:3])))
    return aus


def halte_datei(ki_png, grund_png, maske: Sequence[bool], breite: int, hoehe: int,
                ziel_png, *, rand: int | None = None, weich: int | None = None) -> dict:
    """Art ``nachher``: das KI-Bild ausserhalb des Hauses durch das Grundbild ersetzen.

    ``ki_png`` und ``grund_png`` müssen die Grösse der Maske haben (die Grundlage; das
    KI-Bild ist zu diesem Zeitpunkt schon auf sie zurückgebracht). ``ziel_png`` darf
    ``ki_png`` sein — gelesen wird zuerst, geschrieben am Ende.

    Returns:
        Der Vermerk ``{angewandt, art, methode, rand_px, weich_px, anteil_ki, anteil_grund,
        anteil_haus, punkte_geaendert}`` — ``punkte_geaendert`` zählt Bildpunkte, deren Farbe
        sich durch das Halten änderte (0 hiesse: die KI hatte ausserhalb schon das Grundbild).
    """
    _pruefe_maske(maske, breite, hoehe)
    ki, kb, kh = bildlesen.lies_png_farben(ki_png)
    grund, gb, gh = bildlesen.lies_png_farben(grund_png)
    if (kb, kh) != (breite, hoehe) or (gb, gh) != (breite, hoehe):
        raise UmrissHaltenError(
            f"Groessen passen nicht: KI-Bild {kb} x {kh}, Grundbild {gb} x {gh}, Maske "
            f"{breite} x {hoehe}.")
    if not any(maske):
        raise UmrissHaltenError("Die Bauwerksmaske ist leer — es gaebe nichts zu halten.")
    r = rand_px(breite, hoehe) if rand is None else int(rand)
    w = weich_px(breite, hoehe) if weich is None else int(weich)
    anteil = freigabe(maske, breite, hoehe, rand=r, weich=w)
    neu = mische(ki, grund, anteil)
    geaendert = sum(1 for a, b in zip(ki, neu) if tuple(a[:3]) != b)
    bildschreiben.schreibe_farb_png(ziel_png, neu, breite, hoehe)
    n = float(breite * hoehe)
    return {
        "angewandt": True,
        "art": ART_NACHHER,
        "methode": METHODE_NACHHER,
        "rand_px": r,
        "weich_px": w,
        "anteil_haus": round(sum(1 for m in maske if m) / n, 4),
        "anteil_ki": round(sum(1 for a in anteil if a > 0.0) / n, 4),
        "anteil_grund": round(sum(1 for a in anteil if a <= 0.0) / n, 4),
        "punkte_geaendert": geaendert,
    }


def schreibe_freigabe_png(ziel_png, maske: Sequence[bool], breite: int, hoehe: int, *,
                          rand: int | None = None) -> dict:
    """Art ``im_lauf``: die Freigabemaske als Graustufen-PNG (weiss = die KI malt).

    Hart, ohne Übergang: Das Bildmodell rundet sie ohnehin auf seine Zellen (16 Bildpunkte bei
    Z-Image) und gilt dort als frei, wo **irgendein** Punkt der Zelle frei ist
    (``render._umriss_halten_vorbereiten``). Den weichen Übergang malt das Modell selbst.
    """
    _pruefe_maske(maske, breite, hoehe)
    if not any(maske):
        raise UmrissHaltenError("Die Bauwerksmaske ist leer — es gaebe nichts freizugeben.")
    r = rand_px(breite, hoehe) if rand is None else int(rand)
    werte = freigabe(maske, breite, hoehe, rand=r, weich=0)
    Path(ziel_png).parent.mkdir(parents=True, exist_ok=True)
    bildschreiben.schreibe_graustufen_png(ziel_png, werte, breite, hoehe, bittiefe=8)
    return {"art": ART_IM_LAUF, "methode": METHODE_IM_LAUF, "rand_px": r,
            "anteil_frei": round(sum(werte) / float(breite * hoehe), 4)}


def halte_latenten(latenten, hintergrund, rauschen, frei, sigma: float):
    """Ein Schritt der Art ``im_lauf``: ausserhalb ``frei`` gilt das verrauschte Grundbild.

    ``frei·x + (1−frei)·(σ·Rauschen + (1−σ)·Grundbild)`` — dieselbe Verrauschung wie
    ``scale_noise`` des Fluss-Fahrplans von Z-Image (σ = 1 reines Rauschen, σ = 0 das Bild).
    Reine Arithmetik: torch-Tensoren, numpy-Felder und Zahlen gehen gleich.
    """
    s = float(sigma)
    return frei * latenten + (1.0 - frei) * (s * rauschen + (1.0 - s) * hintergrund)


# ═══════════════════════════════════════════════════════════════════════════════════════
# HAUS HALTEN (A1802, «Haus streng, Umgebung frei», 24.12.2026): das Gegenteil von oben
# ═══════════════════════════════════════════════════════════════════════════════════════
#
# ``im_lauf`` hält das Grundbild AUSSERHALB des Hauses fest und gibt das Haus frei. Hier bleibt
# das HAUS am Grundrender, und die Umgebung rechnet frei aus Text und Tiefe. Messschalter
# (``render.Bildwegschalter``), Vorgabe aus; kein Weg des Abholers.

#: Der Anfang aller Sätze zu «Haus halten».
SATZ_HAUS = "HAUS HALTEN (Messschalter haus_halten)"

#: Ab diesem Winkel zwischen zwei Flächen steht eine Linie (Grad). Gesetzt, nicht gemessen: unter
#: 25 Grad liegen die Flächen einer gerundeten Stütze ab 16 Ecken, darüber jede Kante am Haus.
LINIE_WINKEL_GRAD = 25.0
#: Ab diesem Abstand zur Ebene des Nachbarn gilt ein Sprung als Kante (Meter). Gesetzt.
LINIE_SPRUNG_M = 0.02


def _ohne_dublette(name) -> str:
    from . import maske as _maske  # noqa: PLC0415
    return _maske.BLENDER_DUBLETTE.sub("", str(name)).strip().casefold()


def pruefe_haus_maske(befund: dict, bericht: dict | None = None) -> str | None:
    """Trennt diese Bauwerksmaske das Haus wirklich vom Boden? ``None`` heisst ja, sonst ein Satz.

    ``befund`` ist das Ergebnis von :func:`aiimaging.maske.maske_aus_bericht`. ``bericht`` (der des
    Blender-Laufs) deckt einen Fall mehr auf: Der Boden ist dort als Körper erkannt, sein Material
    heisst aber wie das des Hauses, und die Maske zählte ihn zum Haus.
    """
    from . import maske as _maske  # noqa: PLC0415
    m = (befund or {}).get("maske")
    if m is None:
        namen = [str(e.get("name") or "").strip() for e in
                 (bericht or {}).get("material_id_tabelle") or ()]
        vorn = ""
        if namen and not any(namen):
            vorn = "Das Modell ist namenlos, Haus und Boden sind nicht zu trennen. "
        elif len(namen) > 1 and len({_ohne_dublette(n) for n in namen}) == 1:
            vorn = f"Im Modell heisst alles gleich ({namen[0]}), Haus und Boden sind nicht zu trennen. "
        elif len(namen) == 1:
            vorn = f"Haus und Boden tragen dasselbe Material ({namen[0]}) und sind nicht zu trennen. "
        return (f"{vorn}Es gibt keine Bauwerksmaske: "
                f"{(befund or {}).get('grund') or 'ohne Grund gemeldet'}")
    haus = [str(n) for n in befund.get("bauwerk_namen") or ()]
    boden = [str(n) for n in befund.get("gelaende_namen") or ()]
    if befund.get("gelaende_befund") == _maske.BEFUND_NICHT_ENTSCHEIDBAR:
        return ("Das Modell trägt keine brauchbaren Materialnamen, Haus und Boden sind nicht zu "
                f"trennen. {befund.get('gelaende_begruendung') or ''}").strip()
    if any(not n.strip() for n in haus + boden):
        return "Ein Teil des Modells ist namenlos; ob er zum Haus oder zum Boden gehört, ist offen."
    gleich = {_ohne_dublette(n) for n in haus} & {_ohne_dublette(n) for n in boden}
    if gleich:
        return f"Haus und Boden heissen gleich ({', '.join(sorted(gleich))})."
    koerper = [str(n) for n in (bericht or {}).get("bbox_bauwerk_gelaende_namen") or ()]
    if koerper and not boden:
        return (f"Der Boden ({', '.join(koerper[:3])}) trägt ein Material, das gleich heisst wie "
                f"eines am Haus; die Maske zählte ihn zum Haus.")
    if not any(m):
        return "In der Maske steht kein Haus."
    if all(m):
        return "Die Maske zählt das ganze Bild zum Haus, eine Umgebung bliebe nicht."
    return None


def schreibe_haus_halten_png(ziel_png, befund: dict, breite: int, hoehe: int, *,
                             rand: int | None = None, bericht: dict | None = None) -> dict:
    """Die Haltemaske: weiss auf dem Haus, aussen über ``rand`` abfallend, schwarz in der Ferne.

    Der Rand liegt **ganz ausserhalb** des Hauses: Dach- und Stützenkanten bleiben so lange
    gehalten wie das Haus selbst. Nach aussen wird immer kürzer gehalten, damit der Übergang
    über mehrere Zellen des Modells läuft und nicht an einer steht.

    Raises:
        UmrissHaltenError: mit dem Satz aus :func:`pruefe_haus_maske`. Eine ältere Datei an
            ``ziel_png`` ist dann schon weg.
    """
    Path(ziel_png).unlink(missing_ok=True)
    grund = pruefe_haus_maske(befund, bericht)
    if grund:
        raise UmrissHaltenError(f"{SATZ_HAUS}: nicht gerechnet. {grund}")
    maske = befund["maske"]
    _pruefe_maske(maske, breite, hoehe)
    r = rand_px(breite, hoehe) if rand is None else max(1, int(rand))
    werte = [max(0.0, 1.0 - d / r) for d in abstand_px(maske, breite, hoehe)]
    Path(ziel_png).parent.mkdir(parents=True, exist_ok=True)
    bildschreiben.schreibe_graustufen_png(ziel_png, werte, breite, hoehe, bittiefe=8)
    n = float(breite * hoehe)
    return {"rand_px": r, "anteil_haus": round(sum(1 for w in werte if w >= 1.0) / n, 4),
            "anteil_rand": round(sum(1 for w in werte if 0.0 < w < 1.0) / n, 4)}


def schreibe_linien_am_haus(ziel_png, linien_png, maske: Sequence[bool], breite: int,
                            hoehe: int) -> dict:
    """Vom Linienbild des ganzen Modells nur die Linien auf dem Haus behalten."""
    _pruefe_maske(maske, breite, hoehe)
    werte, b, h = bildlesen.lies_png_graustufen(linien_png)
    if (b, h) != (breite, hoehe):
        raise UmrissHaltenError(f"Linienbild {b} x {h}, Maske {breite} x {hoehe}.")
    neu = [w if m else 0.0 for w, m in zip(werte, maske)]
    bildschreiben.schreibe_graustufen_png(ziel_png, neu, breite, hoehe, bittiefe=8)
    return {"linienpunkte": sum(1 for w in neu if w > 0.0)}


def starte_mit_linien(starte=None):
    """Ein ``_starte`` für ``seams.glb_zu_multipass``, das den Runner um das Linienbild bittet.

    So kommt ein Messlauf an ``linien.png`` (Bericht, Block ``linien``), ohne dass
    ``glb_zu_multipass`` einen Parameter mehr bekommt; dessen Parameter zählt die Naht des
    Abholers. Mit einem eigenen ``_starte`` läuft Blender ohne Herzschlagwache, nur mit Frist.
    """
    from . import seams as _seams  # noqa: PLC0415
    innen = starte or _seams._default_starte

    def starten(cmd, frist):
        if str(_seams.BLENDER_RUNNER) in cmd:
            cmd = [*cmd, "--linien"]
        return innen(cmd, frist)

    return starten


#: So weit um eine Überlappung (Bildpunkte) gilt der Wechsel zwischen ihren zwei Bauteilen nicht
#: als Kante. Gesetzt, geprüft an «Haus am Hang» und der Variante A bei 1600 x 1000.
UEBERLAPPUNG_PX = 8


def _ohne_deckungsgleiche(kennung, paare) -> None:
    """Nimmt Zufallslinien aus ``paare`` (Runde 2 von A1802, Befund am «Haus am Hang»).

    Überlappen zwei Bauteile in derselben Ebene, trifft der Strahl zufällig das eine oder das
    andere. Erkannt wird das an Punkten, die auf mindestens drei Seiten an dasselbe andere Bauteil
    grenzen, wenn auch dieses Punkte hat, die links und rechts oder oben und unten umgeben sind.
    Neben einer dünnen schrägen Sprosse gibt es die nicht, sie behält ihre Linie. Weg fällt nur
    der Wechsel zwischen genau diesen zwei Bauteilen und nur in der Nähe; Knick, Sprung, Umriss
    und die Grenze zu jedem dritten Bauteil bleiben.
    """
    import numpy as np  # noqa: PLC0415

    nachbar = np.repeat(kennung[None], 4, axis=0)   # links, rechts, oben, unten; sonst man selbst
    for i, (a, b, _, _, _, nur_bauteil) in enumerate(paare):
        nachbar[2 * i][b] = np.where(nur_bauteil, kennung[a], kennung[b])
        nachbar[2 * i + 1][a] = np.where(nur_bauteil, kennung[b], kennung[a])
    # Umgeben: links und rechts, oder oben und unten, liegt dasselbe andere Bauteil.
    quer = (nachbar[0] == nachbar[1]) & (nachbar[0] != kennung)
    zeile, spalte = np.nonzero(quer | ((nachbar[2] == nachbar[3]) & (nachbar[2] != kennung)))
    um, selbst = nachbar[:, zeile, spalte], kennung[zeile, spalte]
    anderes = np.where(quer[zeile, spalte], um[0], um[2])
    drei = (um == anderes).sum(0) >= 3
    for k1, k2 in {tuple(sorted((int(x), int(y)))) for x, y in zip(selbst[drei], anderes[drei])}:
        eins, zwei = (selbst == k1) & (anderes == k2), (selbst == k2) & (anderes == k1)
        if not (eins.any() and zwei.any()):
            continue
        kern = (eins | zwei) & drei
        z, s = zeile[kern], spalte[kern]
        oben, links = (max(0, int(x.min()) - UEBERLAPPUNG_PX) for x in (z, s))
        nah = np.zeros((int(z.max()) + UEBERLAPPUNG_PX + 1 - oben,
                        int(s.max()) + UEBERLAPPUNG_PX + 1 - links), dtype=bool)
        nah[z - oben, s - links] = True
        for _ in range(UEBERLAPPUNG_PX):
            nah[1:] |= nah[:-1].copy()
            nah[:-1] |= nah[1:].copy()
            nah[:, 1:] |= nah[:, :-1].copy()
            nah[:, :-1] |= nah[:, 1:].copy()
        feld = np.zeros(kennung.shape, dtype=bool)
        h, b = feld[oben:oben + nah.shape[0], links:links + nah.shape[1]].shape
        feld[oben:oben + h, links:links + b] = nah[:h, :b]
        feld &= (kennung == k1) | (kennung == k2)
        for paar in paare:
            paar[5] = paar[5] & ~(feld[paar[0]] & feld[paar[1]])


def linien_aus_paessen(normalen, orte, kennung, abstand, *, winkel_grad: float = LINIE_WINKEL_GRAD,
                       sprung_m: float = LINIE_SPRUNG_M):
    """Kanten aus der Geometrie, ein Bildpunkt breit; Rückgabe: Feld ``bool`` (Höhe x Breite).

    Zwei Nachbarpunkte trennt eine Linie, wenn (1) nur einer von beiden das Modell trifft, (2) sie
    zu verschiedenen Bauteilen gehören (ausser im Zufallsmuster zweier Bauteile, die sich in einer Ebene überlappen, siehe
    :func:`_ohne_deckungsgleiche`), (3) ihre Flächen um mehr als ``winkel_grad`` geneigt sind
    oder (4) der eine aus der Ebene des anderen springt. Schatten und Texturen kommen in keinem
    der Eingänge vor. Die Linie liegt auf dem **näheren** Punkt, am Umriss also auf dem Haus.

    Zu (4): Verglichen wird mit der Ebene des Nachbarn und nicht mit seiner Tiefe; ein flach
    gesehener Boden hat grosse Tiefensprünge und trotzdem keine Kante.

    Args:
        normalen: Flächenrichtung (Höhe, Breite, 3), Länge 1.
        orte: Ort in Metern (Höhe, Breite, 3), im selben Bezugssystem.
        kennung: ganze Zahl je Bauteil (Höhe, Breite); 0 heisst Himmel.
        abstand: Abstand zur Kamera (Höhe, Breite).

    Nimmt numpy-Felder; das Paket selbst braucht numpy nicht, nur wer diese Funktion ruft.
    """
    cos_grenze = math.cos(math.radians(winkel_grad))
    sin_grenze = math.sin(math.radians(winkel_grad))
    linie = kennung != kennung                      # überall False, in der Form des Bildes
    paare = []
    for a, b in (((slice(None), slice(None, -1)), (slice(None), slice(1, None))),
                 ((slice(None, -1), slice(None)), (slice(1, None), slice(None)))):
        da, db = kennung[a] != 0, kennung[b] != 0
        weg = orte[b] - orte[a]
        laenge = (weg * weg).sum(-1) ** 0.5
        kante = (normalen[a] * normalen[b]).sum(-1) < cos_grenze
        for x in (a, b):
            sprung = abs((normalen[x] * weg).sum(-1))
            kante = kante | ((sprung > sprung_m) & (sprung > sin_grenze * laenge))
        paare.append([a, b, da, db, kante, da & db & (kennung[a] != kennung[b]) & ~kante])
    _ohne_deckungsgleiche(kennung, paare)
    for a, b, da, db, kante, nur_bauteil in paare:
        beide = (da & db & kante) | nur_bauteil
        a_naeher = abstand[a] <= abstand[b]
        linie[a] |= (da & ~db) | (beide & a_naeher)
        linie[b] |= (db & ~da) | (beide & ~a_naeher)
    return linie


__all__ = [
    "LINIE_SPRUNG_M", "LINIE_WINKEL_GRAD", "SATZ_HAUS", "linien_aus_paessen", "pruefe_haus_maske",
    "schreibe_haus_halten_png", "schreibe_linien_am_haus", "starte_mit_linien",
    "ART_IM_LAUF", "ART_NACHHER", "ARTEN", "METHODE_IM_LAUF", "METHODE_NACHHER", "ORDNER_MASKE",
    "ORDNER_OHNE", "RAND_ANTEIL", "RAND_MIN_PX", "SATZ", "UmrissHaltenError", "WEICH_ANTEIL",
    "abstand_px", "freigabe", "halte_datei", "halte_latenten", "mische", "rand_px",
    "schreibe_freigabe_png", "weich_px",
]
