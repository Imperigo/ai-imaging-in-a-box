"""Steht im KI-Bild das Haus des Modells? Form und Lage, gemessen am Cycles-Bild (A1592).

**Warum es das gibt.** Der Score (``geometrie_qa``) vergleicht Tiefe und Umriss. An 18 echten Bildern liess er alle
vier falschen Häuser mit 0,95 bis 0,97 bestehen und drei gute mit 0,43 durchfallen. Hier wird das Bild direkt gegen die
Vorgabe gehalten:

* ``muster``: Laufen die Kanten auf dem Haus dort und in der Richtung, in der sie im Cycles-Bild laufen? 1 = gleich.
* ``traufe``: Liegt an der oberen Hauskante des Modells auch im Bild eine Kante, mehr als an zufälligen Stellen
  daneben? 0,5 = Zufall.
* ``wert``: das Mittel der beiden. Einzeln fängt keines alle vier falschen Häuser, zusammen fangen sie alle.

**Drei Stufen.** «Bestanden» sagt die Prüfung nicht mehr, denn Fenster und Türen prüft sie nicht:

* ``gut``: Form und Lage stimmen, und die Tiefe passt.
* ``unsicher``: alles andere, auch wenn eine Zahl fehlt. Weder Erfolg noch Fehler.
* ``anderes_haus``: klarer Abstand in der Form, wie ihn nur vertauschte, gespiegelte und verschobene Bilder erreichen,
  eine Wand unter dem Haus, oder Tiefe und Umriss passen nicht und die Form bestätigt das Haus nicht.

**Die Grenzen sind geeicht, aber an wenigen Bildern** (Heim-PC, 23.12.2026, zwei Projekte): 11 gute, 4 falsche, 105
sicher falsche Gegenproben. Damit sind alle vier falschen und vier gute «unsicher», keine Gegenprobe ist
«gut».

Reine Standardbibliothek. Die Rechnung ist dieselbe wie im Messwerkzeug der Eichung (``anhang/20261224-A1592/messen.py``
der Zentrale); eine Änderung hier verschiebt die Zahlen und verlangt neue Grenzen.
"""
from __future__ import annotations

import math
from bisect import bisect_left, bisect_right
from collections.abc import Callable, Sequence

GUT = "gut"
UNSICHER = "unsicher"
ANDERES_HAUS = "anderes_haus"

#: Ab hier stimmen Form und Lage. Falsche Häuser: 0,580 bis 0,692; gute: 0,675 bis 0,770, drei davon darunter.
GUT_AB = 0.71
#: Darunter ist es ein anderes Haus. Kein echtes Bild lag tiefer als 0,580; 118 von 120 Gegenproben liegen unter 0,60.
ANDERES_UNTER = 0.56
#: Der Verlauf unter dem Haus: 1 = kommt nach unten näher wie der Boden im Modell, 0 = bleibt stehen wie eine Wand.
#: Gemalte Verlängerungen: 0,01 bis 0,03, um ein halbes Geschoss 0,20 bis 0,23. Boden: ab 0,85, gute Bilder bis
#: 0,33 und eines 0,27. Das eine ist lieber «unsicher», als dass eine Verlängerung «gut» heisst.
BODEN_AB = 0.5
WAND_UNTER = 0.08
WAND_VERDACHT_UNTER = 0.3

KOPF = {
    GUT: "Grobprüfung gut: Form und Lage stimmen, Einzelheiten bitte selbst ansehen.",
    UNSICHER: "Unsicher, bitte ansehen:",
    ANDERES_HAUS: "Anderes Haus:",
}
GRUND_FORM = "Form und Lage des Hauses weichen vom Modell ab."
GRUND_FORM_UNKLAR = "Form und Lage des Hauses passen nur teilweise zum Modell."
GRUND_NICHT_MESSBAR = "Form und Lage liessen sich nicht messen."
GRUND_TIEFE = "Tiefe und Umriss im Bild passen nicht zum Modell."
GRUND_WAND = "Das Haus reicht im Bild vermutlich tiefer als im Modell."
GRUND_BODEN_UNKLAR = "Ob unter dem Haus Boden oder eine Wand steht, ist nicht sicher lesbar."

FERN = 1.0e6                    # ab hier ist die Tiefenkarte Hintergrund
MIN_HAUS = 400                  # Bildpunkte
MIN_KANTE = 20
MAX_KANTE = 4000                # mehr Punkte ändern die Zahl nicht, nur die Rechenzeit


# ── Bildrechnung auf flachen Listen ─────────────────────────────────────────────────────────────────
class _Feld:
    """Ein Ausschnitt ``[y0, y1) × [x0, x1)`` eines Bildes, als Liste von Zeilen."""

    def __init__(self, zeilen, y0, x0):
        self.z, self.y0, self.x0 = zeilen, y0, x0


def _kern(s):
    r = 3 * math.ceil(s)
    k = [math.exp(-0.5 * (i / s) ** 2) for i in range(-r, r + 1)]
    summe = sum(k)
    return [v / summe for v in k], r


def _weich(zeilen, s):
    """Gauss-Weichzeichner; am Rand gilt der letzte Wert weiter."""
    k, r = _kern(s)
    paare = [(k[r - i], i) for i in range(1, r + 1)]

    def summe(spuren):
        aus = [k[r] * v for v in spuren[r]]
        for w, i in paare:
            aus = [a + w * (p + q) for a, p, q in zip(aus, spuren[r - i], spuren[r + i])]
        return aus

    h = len(zeilen)
    hoch = [summe([zeilen[min(max(y + i, 0), h - 1)] for i in range(-r, r + 1)]) for y in range(h)]
    aus = []
    for z in hoch:
        n, lang = len(z), [z[0]] * r + z + [z[-1]] * r
        aus.append(summe([lang[i:i + n] for i in range(2 * r + 1)]))
    return aus


def _gefaelle(zeilen):
    """Steigung nach x und y, innen über zwei Nachbarn, am Rand über einen."""
    h, b = len(zeilen), len(zeilen[0])
    gx = [[z[1] - z[0]] + [(r - l) / 2 for l, r in zip(z, z[2:])] + [z[-1] - z[-2]] for z in zeilen] if b > 1 \
        else [[0.0] * b for _ in zeilen]
    gy = [[(u - o) / 2 for o, u in zip(zeilen[y - 1], zeilen[y + 1])] if 0 < y < h - 1
          else [u - o for o, u in zip(zeilen[max(y - 1, 0)], zeilen[min(y + 1, h - 1)])] for y in range(h)]
    return gx, gy


def _hell(farben, breite, kasten):
    y0, y1, x0, x1 = kasten
    return [[.299 * r + .587 * g + .114 * b for r, g, b in farben[y * breite + x0:y * breite + x1]]
            for y in range(y0, y1)]


def _bildkanten(farben, breite, hoehe, kasten):
    """Kantenstärke (gx, gy) im Kasten, gerechnet mit den echten Nachbarn ausserhalb."""
    y0, y1, x0, x1 = kasten
    a = (max(y0 - 4, 0), min(y1 + 4, hoehe), max(x0 - 4, 0), min(x1 + 4, breite))
    gx, gy = _gefaelle(_weich(_hell(farben, breite, a), 1.0))
    o, l = y0 - a[0], x0 - a[2]
    return tuple(_Feld([z[l:l + x1 - x0] for z in g[o:o + y1 - y0]], y0, x0) for g in (gx, gy))


# ── Die zwei Masse ──────────────────────────────────────────────────────────────────────────────────
def _muster(haus, breite, hoehe, bild, cycles):
    """Kantenrichtungen je Zelle auf dem Haus, Bild gegen Cycles."""
    z = max(8, breite // 48)
    ganz = gleich = 0.0
    for zy in range(hoehe // z):
        for zx in range(breite // z):
            y0, x0 = zy * z, zx * z
            if sum(sum(haus[y * breite + x0:y * breite + x0 + z]) for y in range(y0, y0 + z)) * 2 <= z * z:
                continue
            paar = []
            for gx, gy in (bild, cycles):
                t = [0.0] * 8
                for y in range(y0, y0 + z):
                    x = x0 - gx.x0
                    for a, c in zip(gx.z[y - gx.y0][x:x + z], gy.z[y - gy.y0][x:x + z]):
                        if a or c:
                            t[int((math.atan2(c, a) % math.pi) / math.pi * 8) % 8] += math.hypot(a, c)
                n = math.sqrt(sum(v * v for v in t)) + 2.0 * z
                paar.append([v / n for v in t])
            a, c = paar
            na, nc = (math.sqrt(sum(v * v for v in t)) for t in paar)
            gleich += sum(v * w for v, w in zip(a, c)) * nc
            ganz += na * nc * nc
    return gleich / ganz if ganz > 1e-9 else None


def _obere_kante(haus, breite, hoehe):
    """Randpunkte des Hauses, unter denen Haus liegt und über denen keines."""
    aus = []
    for y in range(3, hoehe - 3):
        zeile = haus[y * breite:(y + 1) * breite]
        if not any(zeile):
            continue
        o2, o1, u1, u2 = (haus[(y + d) * breite:(y + d + 1) * breite] for d in (-2, -1, 1, 2))
        for x in range(3, breite - 3):
            if zeile[x] and u2[x] and not o2[x] and not (
                    zeile[x - 1] and zeile[x + 1] and o1[x - 1] and o1[x] and o1[x + 1]
                    and u1[x - 1] and u1[x] and u1[x + 1]):
                aus.append((y, x))
    return aus


def _quer(punkte, breite, hoehe):
    """Je Kantenpunkt die Richtung quer zur Kante, aus den Kantenpunkten der Umgebung."""
    ys, xs = [p[0] for p in punkte], [p[1] for p in punkte]
    y0, y1 = max(min(ys) - 16, 0), min(max(ys) + 17, hoehe)
    x0, x1 = max(min(xs) - 16, 0), min(max(xs) + 17, breite)
    k = [[0.0] * (x1 - x0) for _ in range(y1 - y0)]
    for y, x in punkte:
        k[y - y0][x - x0] = 1.0
    gx, gy = _gefaelle(_weich(k, 1.5))
    xx, yy, xy = (_weich([[p * q for p, q in zip(a, b)] for a, b in zip(u, v)], 2.0)
                  for u, v in ((gx, gx), (gy, gy), (gx, gy)))
    aus = []
    for y, x in punkte:
        j, i = y - y0, x - x0
        w = 0.5 * math.atan2(2 * xy[j][i], xx[j][i] - yy[j][i])
        aus.append((math.cos(w), math.sin(w)))
    return aus


def _traufe(haus, breite, hoehe, bild, r):
    """Anteil der Paare, in denen die Bildkante an der Soll-Kante stärker ist als an einer zufälligen Stelle daneben."""
    punkte = _obere_kante(haus, breite, hoehe)
    if len(punkte) < MIN_KANTE:
        return None
    richtungen = _quer(punkte, breite, hoehe)
    schritt = -(-len(punkte) // MAX_KANTE)
    stellen = [(y, x, nx, ny, [(t * ny, t * nx) for t in range(-r, r + 1)])
               for (y, x), (nx, ny) in list(zip(punkte, richtungen))[::schritt]]
    gx, gy = bild
    zx, zy, oy, ox = gx.z, gy.z, gx.y0, gx.x0

    def staerken(dy, dx):
        aus = []
        for y, x, nx, ny, takt in stellen:
            best = 0.0
            for ty, tx in takt:
                j, i = round(y + dy + ty), round(x + dx + tx)
                if not (0 <= j < hoehe and 0 <= i < breite):
                    break
                v = abs(zx[j - oy][i - ox] * nx + zy[j - oy][i - ox] * ny)
                if v > best:
                    best = v
            else:
                aus.append(best)
        return aus

    echt = staerken(0, 0)
    fremd = sorted(v for k in (4, 7, 11) for a, b in ((0, 1), (0, -1), (1, 0), (-1, 0), (.7, .7), (-.7, -.7),
                                                      (.7, -.7), (-.7, .7))
                   for v in staerken(int(a * k * r), int(b * k * r)))
    if len(echt) < MIN_KANTE or len(fremd) < MIN_KANTE:
        return None
    return sum(bisect_left(fremd, v) + bisect_right(fremd, v) for v in echt) / (2 * len(echt) * len(fremd))


def _haus(soll, maske):
    return [bool(m) and math.isfinite(t) and 0 < t < FERN for m, t in zip(maske, soll)]


def messe(bild_png, cycles_png, soll: Sequence[float], maske: Sequence[bool] | None, breite: int, hoehe: int) -> dict:
    """``{wert, muster, traufe, grund}``. Wirft nie: Was sich nicht messen lässt, ist ``None`` mit Grund."""
    from aiimaging import bildlesen

    leer = {"wert": None, "muster": None, "traufe": None}
    if not maske or len(maske) != breite * hoehe or len(soll) != breite * hoehe:
        return dict(leer, grund="Es fehlt die Maske des Hauses.")
    if not cycles_png:
        return dict(leer, grund="Es fehlt das Cycles-Bild.")
    haus = _haus(soll, maske)
    if sum(haus) < MIN_HAUS:
        return dict(leer, grund="Das Haus ist zu klein im Bild.")
    try:
        paar = []
        for pfad in (bild_png, cycles_png):
            farben, b, h = bildlesen.lies_png_farben(pfad)
            if (b, h) != (breite, hoehe):
                return dict(leer, grund="Bild und Modellansicht sind nicht gleich gross.")
            paar.append(farben)
    except (OSError, ValueError, bildlesen.BildError) as fehler:
        return dict(leer, grund=f"Ein Bild ist nicht lesbar ({type(fehler).__name__}).")
    r = max(2, round(0.005 * breite))
    zeilen = [y for y in range(hoehe) if any(haus[y * breite:(y + 1) * breite])]
    spalten = [x for x in range(breite) if any(haus[x::breite])]
    rand = max(12 * r + 2, breite // 48 + 8)
    kasten = (max(zeilen[0] - rand, 0), min(zeilen[-1] + rand + 1, hoehe),
              max(spalten[0] - rand, 0), min(spalten[-1] + rand + 1, breite))
    bild, cycles = (_bildkanten(f, breite, hoehe, kasten) for f in paar)
    muster, traufe = _muster(haus, breite, hoehe, bild, cycles), _traufe(haus, breite, hoehe, bild, r)
    if muster is None or traufe is None:
        return {"wert": None, "muster": muster, "traufe": traufe,
                "grund": "Das Modell zeigt hier keine Kanten." if muster is None
                else "Die obere Kante des Hauses ist nicht im Bild."}
    return {"wert": (muster + traufe) / 2, "muster": muster, "traufe": traufe, "grund": None}


# ── Boden oder Wand unter dem Haus ──────────────────────────────────────────────────────────────────
def _quantil(werte, q):
    w = sorted(werte)
    p = q * (len(w) - 1)
    i = int(p)
    return w[i] + (w[min(i + 1, len(w) - 1)] - w[i]) * (p - i)


MIN_SPALTEN = 12


def _platz_darunter(haus, breite, hoehe):
    """Ob unter dem Haus genug Bild liegt, um dort etwas zu lesen."""
    grenze = hoehe - 2 - 10 - max(2, round(0.005 * breite)) - 1
    unten = [0] * breite
    for y in range(hoehe):
        for x, da in enumerate(haus[y * breite:(y + 1) * breite]):
            if da:
                unten[x] = y
    return sum(0 < y <= grenze for y in unten) >= MIN_SPALTEN


def boden_verlauf(naehe: Sequence[float], soll: Sequence[float], haus: Sequence[bool], boden: Sequence[float],
                  breite: int, hoehe: int) -> float | None:
    """Kommt das Bild unter dem Haus nach unten näher wie der Boden (1) oder bleibt es stehen wie eine Wand (0)?

    ``naehe`` ist die geschätzte Karte, grösser heisst näher. ``boden`` ist die Soll-Karte samt gedachtem Boden
    (``messboden.mit_messboden``).
    """
    def ist_da(t):
        return math.isfinite(t) and 0 < t < FERN
    himmel = [naehe[i] for i in range(len(soll)) if not ist_da(soll[i]) and not ist_da(boden[i])]
    null = _quantil(himmel, .1) if len(himmel) > 200 else min(naehe)
    r, werte = max(2, round(0.005 * breite)), []
    for x in range(breite):
        spalte = haus[x::breite]
        if True not in spalte:
            continue
        oben, unten = spalte.index(True), len(spalte) - 1 - spalte[::-1].index(True)
        y0 = unten + 1 + r
        y1 = min(hoehe - 2, y0 + max(12, int(.35 * (unten - oben))))
        if y1 - y0 < 10 or any(spalte[y0:y1 + 1]) or not all(
                ist_da(boden[y * breite + x]) for y in range(y0, y1 + 1)):
            continue
        a = sum(naehe[y * breite + x] for y in range(y0, y0 + 3)) / 3 - null
        b = sum(naehe[y * breite + x] for y in range(y1 - 2, y1 + 1)) / 3 - null
        soll_zunahme = boden[(y0 + 1) * breite + x] / boden[(y1 - 1) * breite + x] - 1
        if a > 1e-6 and soll_zunahme > .02:
            werte.append((b / a - 1) / soll_zunahme)
    if len(werte) < MIN_SPALTEN:
        return None
    return _quantil(werte, .5)


def stufe_von(eintrag) -> str | None:
    """Die Stufe an einem Bild der Mappe (``herkunft.messung.stufe``). ``None``: vor A1592 geprüft oder ungeprüft."""
    for feld in ("herkunft", "messung", "stufe"):
        eintrag = eintrag.get(feld) if isinstance(eintrag, dict) else None
    return eintrag if eintrag in (GUT, UNSICHER, ANDERES_HAUS) else None


# ── Das Urteil ──────────────────────────────────────────────────────────────────────────────────────
def stufe_aus(ohne, mit, wert, verlauf) -> tuple[str, str | None]:
    """Stufe und Grund.

    Args:
        ohne: Besteht der Score ohne Trennhilfe? ``mit``: mit ihr (``None``: nicht gerechnet)?
        wert: das Mittel aus :func:`messe`, ``None`` heisst nicht messbar.
        verlauf: ruft :func:`boden_verlauf` und gibt ``None``, wenn der Schätzer den Boden schon am Cycles-Bild nicht
            liest: Dann ist eine Wand unter dem Haus nicht auszuschliessen. Besteht der Score allein dank der
            Trennhilfe, muss dort sicher Boden stehen: Sie zieht mit dem Boden auch eine Wand ab.
    """
    if wert is not None and wert < ANDERES_UNTER:
        return ANDERES_HAUS, GRUND_FORM
    durchgefallen = ohne is not True and mit is not True
    if durchgefallen and (wert is None or wert < GUT_AB):
        return ANDERES_HAUS, GRUND_TIEFE
    v = verlauf()
    if v is not None and v < WAND_VERDACHT_UNTER:
        return (ANDERES_HAUS if v < WAND_UNTER else UNSICHER), GRUND_WAND
    if durchgefallen:
        return UNSICHER, GRUND_TIEFE        # Tiefe und Umriss passen nicht, die Form klar schon
    if v is None or ohne is not True and v < BODEN_AB:
        return UNSICHER, GRUND_BODEN_UNKLAR
    if wert is None:
        return UNSICHER, GRUND_NICHT_MESSBAR
    return (GUT, None) if wert >= GUT_AB else (UNSICHER, GRUND_FORM_UNKLAR)


def urteile(urteil: dict, *, ohne, mit, bild_png, bericht: dict, soll, maske, breite, hoehe,
            schaetze: Callable[[str], Sequence[float]]) -> dict:
    """Das Urteil des Scores um Form und Lage ergänzt: ``bestanden`` heisst danach ``True`` gut, ``None`` unsicher,
    ``False`` anderes Haus. Die Zahlen des Scores und seine Schwelle bleiben, wie sie sind.

    Args:
        urteil: aus ``tiefenschaetzer.qa_gegen_soll``. Hat es nichts gemessen oder darf es nicht urteilen (keine Maske,
            Haus unter 20 % des Bildes), bleibt es unverändert.
        schaetze: Bild → geschätzte Karte, grösser heisst näher.
    """
    if urteil.get("status") == "ok" and urteil.get("gesamtwert_anwendbar") is False:
        return dict(urteil, haustreue={"stufe": UNSICHER, "grund": None})      # der Satz nennt den Hausanteil
    if urteil.get("status") != "ok" or urteil.get("bestanden") is None or not maske:
        return urteil
    form = messe(bild_png, bericht.get("beauty_png"), soll, maske, breite, hoehe)
    boden = {"verlauf": None, "lesbar": None}

    def verlauf():
        from aiimaging import messboden
        if not maske or not bericht.get("beauty_png"):
            return None
        try:
            haus = _haus(soll, maske)
            if not _platz_darunter(haus, breite, hoehe):
                boden["platz"] = False
                return 1.0                  # das Haus reicht bis an den Bildrand, darunter passt keine Wand
            karte, _ = messboden.mit_messboden(soll, breite, hoehe, bericht.get("kamera") or {})
            am_modell = boden_verlauf(schaetze(bericht["beauty_png"]), soll, haus, karte, breite, hoehe)
            boden["lesbar"] = am_modell is not None and am_modell >= BODEN_AB
            boden["verlauf"] = boden_verlauf(schaetze(bild_png), soll, haus, karte, breite, hoehe)
        except Exception:      # noqa: BLE001 — was der Schätzer nicht liest, ist unlesbar und kein Abbruch
            return None
        return boden["verlauf"] if boden["lesbar"] else None

    stufe, grund = stufe_aus(ohne, mit, form["wert"], verlauf)
    satz = KOPF[stufe] + (f" {grund}" if grund else "")
    return dict(urteil, bestanden={GUT: True, UNSICHER: None, ANDERES_HAUS: False}[stufe],
                gesamtwert_anwendbar=stufe != UNSICHER, begruendung=satz,
                haustreue={"stufe": stufe, "grund": grund, "form": form, "boden": boden,
                           "satz_des_scores": urteil.get("begruendung")})
