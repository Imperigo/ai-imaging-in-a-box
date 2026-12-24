"""Jedes Bauteil wird gesucht (A1805): Welches Bauteil des Modells fehlt im KI-Bild, welches ist erfunden?

**Anlass.** ``bestanden`` hing nur an der Tiefennote. Ein Bild ohne das Vordach des Eingangs bestand
mit 0.946, eine Vorschau ohne das obere Fensterband mit 0.947.

Zwei Hälften:

* :func:`plane_bauteile` teilt die Objekte einer Szene in **Bauteile** (Öffnung, Fensterteilung, Stütze,
  Vordach, Dachkante, Volumen) und gibt jedem eine Kennfarbe, unabhängig vom Material. Der Runner
  zeichnet damit den **Bauteilpass** (``bauteil_id.png``).
* :func:`suche` sucht jedes Bauteil des Passes im KI-Bild.
"""
from __future__ import annotations

import math
import re
import warnings
from statistics import median

from . import bildlesen, fenster_bauteile, varianten

ART_OEFFNUNG = "Öffnung"
ART_TEILUNG = "Fensterteilung"
ART_STUETZE = "Stütze"
ART_VORDACH = "Vordach"
ART_DACHKANTE = "Dachkante"
ART_VOLUMEN = "Volumen"
#: Gelände, Bäume, Autos: Sie verdecken, werden aber nicht gesucht.
ART_UMGEBUNG = "Umgebung"
ARTEN = (ART_OEFFNUNG, ART_TEILUNG, ART_STUETZE, ART_VORDACH, ART_DACHKANTE, ART_VOLUMEN)

# ------------------------------------------------------------------ Bauteile aus den Objekten

#: ``extras.kind`` der KosmoOrbit-glb und die Klassen der IFC, vor jedem Namen.
KIND_ZU_ART = {"opening": ART_OEFFNUNG, "dachfenster": ART_OEFFNUNG, "zonentuer": ART_OEFFNUNG,
               "column": ART_STUETZE, "roof": ART_DACHKANTE, "wall": ART_VOLUMEN, "slab": ART_VOLUMEN,
               "terrain": ART_UMGEBUNG, "gelaendeflaeche": ART_UMGEBUNG}
IFC_ZU_ART = {"window": ART_OEFFNUNG, "door": ART_OEFFNUNG, "column": ART_STUETZE, "roof": ART_DACHKANTE,
              "wall": ART_VOLUMEN, "wallstandardcase": ART_VOLUMEN, "footing": ART_VOLUMEN,
              "site": ART_UMGEBUNG, "geographicelement": ART_UMGEBUNG}
#: Ganze Wörter eines Namens (:func:`woerter`), in dieser Reihenfolge. «Stuetzmauer» ist keine Stütze.
WORTE = (
    (ART_TEILUNG, {"sprosse", "sprossen", "kaempfer", "fensterpfosten", "fenstersprosse", "mullion", "transom",
                   "muntin", "fensterteilung"}),
    (ART_VORDACH, {"vordach", "vordaecher", "canopy", "porch", "awning", "carport"}),
    (ART_STUETZE, {"stuetze", "stuetzen", "saeule", "saeulen", "pfeiler", "column", "columns", "pillar", "post"}),
    (ART_OEFFNUNG, {"fenster", "window", "windows", "verglasung", "glazing", "tuer", "tueren", "door", "doors",
                    "haustuer", "eingangstuer", "terrassentuer", "schiebetuer", "fensterband", "dachfenster",
                    "oeffnung", "opening", "tor", "garagentor", "rahmen", "frame", "fensterrahmen",
                    "fensterglas", "fensterfluegel", "tuerrahmen", "tuerblatt"}),
    (ART_DACHKANTE, {"dach", "roof", "satteldach", "flachdach", "walmdach", "pultdach", "attika", "dachkante",
                     "dachrand", "parapet", "eave", "eaves", "traufe", "ortgang"}),
)
#: Teile, die mit ihrer Öffnung EIN Bauteil sind; der Rest des Namens sagt, welche.
TEILWOERTER = {"rahmen", "frame", "glas", "glass", "scheibe", "pane", "blatt", "leaf", "fluegel", "sash",
               "sims", "leibung", "schwelle", "griff", "handle", "panel"}

#: Kennfarben: je Kanal nur jeder fünfte Wert, damit keine Rundung zwei Bauteile verwechselt.
FARBSTUFE, STUFEN = 5, 51
HOECHSTENS = STUFEN ** 3 - 1

_UMLAUTE = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "\u00df": "ss", "Ä": "Ae", "Ö": "Oe", "Ü": "Ue"})
_WORT = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+")
_IFC = re.compile(r"^Ifc([A-Z][A-Za-z0-9]*)_")
#: Schlank und stehend ist eine Stütze, auch wenn ihr Name nichts sagt (Meter, Verhältnis).
STUETZE_HOECHSTENS_DICK, STUETZE_MINDESTENS_HOCH, STUETZE_SCHLANK = 0.6, 1.8, 5.0


def woerter(name) -> list[str]:
    return [w.lower() for w in _WORT.findall(str(name or "").translate(_UMLAUTE))]


def farbe(nummer: int) -> tuple[int, int, int]:
    """Kennfarbe der Nummer 1, 2, …; Schwarz bleibt «kein Bauteil»."""
    if not 1 <= nummer <= HOECHSTENS:
        raise ValueError(f"Keine Kennfarbe für Nummer {nummer}.")
    # Die Ziffern gestreut, damit benachbarte Nummern auch fürs Auge verschieden sind.
    n = nummer * 48271 % (HOECHSTENS + 1) or HOECHSTENS
    return tuple(FARBSTUFE * z for z in (n % STUFEN, n // STUFEN % STUFEN, n // STUFEN ** 2))


def _art_aus_namen(name) -> str | None:
    worte = set(woerter(name))
    for art, liste in WORTE:
        if worte & liste:
            return art
    return None


def art_des_objekts(objekt: dict) -> str:
    """Die Art eines Objekts: Umgebung, dann ``kind`` und IFC-Klasse, dann der Name, dann die Form."""
    if objekt.get("umgebung"):
        return ART_UMGEBUNG
    ifc = _IFC.match(str(objekt.get("ifc") or objekt["name"]))
    amtlich = (KIND_ZU_ART.get(str(objekt.get("kind") or "").lower())
               or (IFC_ZU_ART.get(ifc.group(1).lower()) if ifc else None))
    aus_namen = next((a for n in (objekt["name"], *(objekt.get("eltern") or ())) if (a := _art_aus_namen(n))), None)
    if amtlich and amtlich != ART_VOLUMEN:
        return ART_TEILUNG if amtlich == ART_OEFFNUNG and aus_namen == ART_TEILUNG else amtlich
    if aus_namen:
        return aus_namen
    if not amtlich and objekt.get("box"):
        lo, hi = objekt["box"]
        dick, hoch = max(hi[0] - lo[0], hi[1] - lo[1]), hi[2] - lo[2]
        if hoch >= STUETZE_MINDESTENS_HOCH and dick <= STUETZE_HOECHSTENS_DICK and hoch >= STUETZE_SCHLANK * dick:
            return ART_STUETZE
    return ART_VOLUMEN


def _gruppe(objekt: dict, art: str) -> str:
    """Der Name des Bauteils: Rahmen, Glas und Blatt einer Öffnung sind zusammen eines."""
    name = str(objekt["name"])
    if art == ART_OEFFNUNG:
        teile = re.split(r"([_\s.-]+)", name)
        rest = [t for t in teile if t.strip("_ .-") and not set(woerter(t)) & TEILWOERTER]
        # «Glas_1» ohne Fensterwort: Der ganze Name bleibt, sonst fielen alle Scheiben zusammen.
        return "_".join(rest) if rest and any(_art_aus_namen(t) for t in rest) else name
    if art in (ART_VOLUMEN, ART_UMGEBUNG):
        return re.sub(r"[._ ]?\d{1,5}$", "", name) or name    # 19 600 Backsteine sind eine Wand
    return name


def _lage(box, haus) -> str:
    """Die nächste Seite des Hauses und die Höhe; Blender-Achsen, Norden ist +Y."""
    x, y = (box[0][0] + box[1][0]) / 2, (box[0][1] + box[1][1]) / 2
    seiten = {"Süd": y - haus[0][1], "Nord": haus[1][1] - y, "West": x - haus[0][0], "Ost": haus[1][0] - x}
    seite = min(seiten, key=seiten.get)
    if seiten[seite] > 0.3 * min(haus[1][0] - haus[0][0], haus[1][1] - haus[0][1]):
        seite = "Mitte"
    return f"{seite}, {box[0][2]:.1f} bis {box[1][2]:.1f} m"


def plane_bauteile(objekte) -> dict:
    """Aus den Objekten der Szene die Bauteile mit Kennung, Art, Lage und Kennfarbe.

    Args:
        objekte: je Netz ``{name, box: [[x,y,z],[x,y,z]], eltern?, ifc?, kind?, umgebung?}``.

    Returns:
        ``{tabelle: [{index, kennung, art, lage, box, farbe_srgb_8bit, objekte}], zuweisung: {name: index}}``.
        ``index`` zählt ab 1. Wird die Farbtafel zu klein, wirft es: Ein Pass mit doppelten
        Farben nennte ein falsches Bauteil.
    """
    gruppen: dict[tuple, list] = {}
    for o in sorted(objekte, key=lambda o: str(o["name"])):
        art = art_des_objekts(o)
        gruppen.setdefault((art, _gruppe(o, art)), []).append(o)
    if len(gruppen) > HOECHSTENS:
        raise ValueError(f"{len(gruppen)} Bauteile, höchstens {HOECHSTENS} sind unterscheidbar.")

    def huelle(menge):
        return [[min(o["box"][0][i] for o in menge) for i in range(3)],
                [max(o["box"][1][i] for o in menge) for i in range(3)]]
    haus = [o for (art, _), menge in gruppen.items() if art != ART_UMGEBUNG for o in menge]
    alles = huelle(haus) if haus else [[0, 0, 0], [0, 0, 0]]
    tabelle, zuweisung = [], {}
    for index, ((art, kennung), menge) in enumerate(sorted(gruppen.items(), key=lambda g: g[0][::-1]), 1):
        box = huelle(menge)
        tabelle.append({"index": index, "kennung": kennung, "art": art, "lage": _lage(box, alles),
                        "box": [[round(v, 3) for v in ecke] for ecke in box],
                        "farbe_srgb_8bit": list(farbe(index)), "objekte": len(menge)})
        zuweisung.update((o["name"], index) for o in menge)
    return {"tabelle": tabelle, "zuweisung": zuweisung}


# ------------------------------------------------------------------ Suche im KI-Bild

GEFUNDEN, FEHLT, VERAENDERT, NICHT_MESSBAR = "gefunden", "fehlt", "veraendert", "nicht_messbar"

#: So weit darf eine Kante neben ihrem Ort liegen: Anteil der Bildbreite, mindestens zwei Punkte.
VERSATZ_ANTEIL = 0.003
#: Ein Umrissstück hat so viele Bildpunkte; quer dazu wird das Farbprofil gemittelt.
STUECK = 16
STUECK_MIN = 6
#: Ab diesem Farbsprung (Anteil der Helligkeit, siehe :func:`_sprung`) ist eine Kante zu sehen:
#: im Grundrender, damit sie überhaupt messbar ist, und im KI-Bild, damit sie gefunden ist.
KANTE_GRUND, KANTE_KI = 0.10, 0.06
#: Im KI-Bild muss sie sich von den Sprüngen daneben abheben (sonst ist sie Textur).
KANTE_UEBER_TEXTUR = 1.5
#: Anteile des messbaren Umrisses: ab hier gefunden, bis hier fehlt; dazwischen verändert.
ANTEIL_GEFUNDEN, ANTEIL_FEHLT = 0.6, 0.3
#: Eine ganze Seite gilt als weg, wenn höchstens dieser Anteil von ihr da ist.
SEITE_FEHLT = 0.25
#: Weniger messbarer Umriss (Bildpunkte, Anteil) heisst «nicht messbar».
MESSBAR_MIN_PUNKTE, MESSBAR_MIN_ANTEIL = 16, 0.3
#: Schmaler ist kein Bauteil zu erkennen (Bildpunkte, zwischen zwei gegenüberliegenden Kanten).
SCHMAL_MIN = 3.0
#: Eine Kante unter KANTE_KI, die sich doch klar von ihrer Umgebung abhebt: helles Vordach vor heller Wand.
#: Sie beweist kein Bauteil, aber auch keinen Verlust. Wo ein Bauteil weg ist, bleibt der Sprung unter 0.02.
KANTE_SCHWACH = 0.025
SCHWACH_UEBER_TEXTUR = 3.0
#: Steht dicht daneben eine weitere Kante (ein Pfosten vor einem Pfosten), hilft der Vergleich mit der Umgebung
#: nicht. Dann muss das ganze Muster quer zum Umriss dem Grundrender entsprechen.
MUSTER_GLEICH = 0.7
#: Fugen und Muster: Steht so weit neben der Kante (Anteil der Bildbreite) eine weitere, die der Grundrender nicht
#: hat und die so viel von ihr erreicht, kann auch die Kante selbst eine Fuge sein. Dann zählt nur noch, ob sie zwei
#: Flächen trennt: eine Fuge hat beidseits dieselbe Wand.
FUGE_WEIT, FUGE_ANTEIL = 0.028, 0.6
#: So viel vom Farbsprung der Flächen im Grundrender muss dann im KI-Bild stehen; darunter ist nur eine Fuge da.
FLAECHE_DA, FLAECHE_WEG = 0.35, 0.15
#: Eine Seite, die weniger als dieser Anteil des messbaren Umrisses ist, trägt allein kein «verändert».
SEITE_MIN_ANTEIL = 0.1
#: Liegt ein Bauteil weiter hinten als sein Nachbar, gehört die Kante dem Nachbarn (Meter).
TIEFE_NAH_M = 0.3

#: Stossen zwei Bauteile aneinander, gehört die Kante dem höheren Rang; das Vordach nicht der Wand dahinter.
RANG = {ART_TEILUNG: 6, ART_OEFFNUNG: 5, ART_STUETZE: 4, ART_VORDACH: 3, ART_DACHKANTE: 2, ART_VOLUMEN: 1,
        ART_UMGEBUNG: 0}

#: Zwischen zwei gleichen Arten gehört die Kante nicht dem Bauteil, das so viel Mal grösser ist.
KLEIN_NEBEN = 4

SEITEN = {(0, -1): "links", (0, 1): "rechts", (-1, 0): "oben", (1, 0): "unten"}


def _zweikanal(farben, breite, kasten) -> tuple[list, list]:
    """Ausschnitt als Helligkeit und Buntheit (Rot gegen Blau)."""
    x0, y0, x1, y1 = kasten
    hell, bunt = [], []
    for y in range(y0, y1):
        for r, g, b in farben[y * breite + x0:y * breite + x1]:
            hell.append((54 * r + 183 * g + 19 * b) / 256)
            bunt.append(float(r - b))
    return hell, bunt


def _sprung(h1, b1, h2, b2) -> float:
    """Farbsprung zwischen zwei Flächen, bezogen auf ihre Helligkeit; der Sockel dämpft fast Schwarzes."""
    return max(abs(h1 - h2), abs(b1 - b2)) / ((h1 + h2) / 2 + 30.0)


def _profil(bild, orte, richtung, weit) -> list[float]:
    """Farbsprung quer zu einem Umrissstück, je Abstand von -weit bis +weit."""
    hell, bunt = bild
    n = len(orte)
    mh, mb = [], []
    for d in range(-weit - 2, weit + 3):
        s = d * richtung
        mh.append(sum(hell[i + s] for i in orte) / n)
        mb.append(sum(bunt[i + s] for i in orte) / n)
    # Zwei Punkte innen gegen zwei aussen; der Umriss selbst liegt zwischen d = 0 und d = 1.
    return [_sprung((mh[k - 1] + mh[k]) / 2, (mb[k - 1] + mb[k]) / 2,
                    (mh[k + 1] + mh[k + 2]) / 2, (mb[k + 1] + mb[k + 2]) / 2)
            for k in range(2, 2 * weit + 3)]


def _flaechensprung(bild, orte, richtung, von: int, bis: int) -> float:
    """Farbsprung zwischen den Flächen beidseits eines Umrissstücks, je ``von`` bis ``bis`` Punkte davon entfernt."""
    hell, bunt = bild

    def mittel(ab):
        alle = [i + d * richtung for d in ab for i in orte]
        return sum(hell[i] for i in alle) / len(alle), sum(bunt[i] for i in alle) / len(alle)
    return _sprung(*mittel(range(-bis, -von + 1)), *mittel(range(von + 1, bis + 2)))


def _nur_fuge(ki, grund, orte, richtung, breite: int, hoehe: int, versatz: int, weit: int, spitze: float,
              schub: int) -> bool | None:
    """Kann die gefundene Kante eine Fuge oder ein Muster sein? ``False`` nein, ``True`` ja, ``None`` unklar."""
    # Über alle Punkte: Bei einer Hausecke liegt die Mitte des Stücks näher am Bildrand als seine Enden.
    spalten, zeilen = [i % breite for i in orte], [i // breite for i in orte]
    x0, x1, y0, y1 = min(spalten), max(spalten), min(zeilen), max(zeilen)
    dy, dx = divmod(schub + breite // 2, breite) if schub else (0, breite // 2)
    dx -= breite // 2
    if abs(richtung) == 1:
        platz = min(x0, x0 + dx, breite - 1 - x1, breite - 1 - x1 - dx)
    else:
        platz = min(y0, y0 + dy, hoehe - 1 - y1, hoehe - 1 - y1 - dy)
    w = min(platz - 4, max(weit, round(FUGE_WEIT * breite)))
    if w <= versatz + 3:
        return False
    dort = [i + schub for i in orte] if schub else orte
    jetzt, vorher = _profil(ki, dort, richtung, w), _profil(grund, orte, richtung, w)
    fremd = {j > w for j in range(len(jetzt))
             if abs(j - w) > versatz + 3 and jetzt[j] >= max(FUGE_ANTEIL * spitze, *jetzt[max(0, j - 2):j + 3])
             and max(vorher[max(0, j - versatz - 2):j + versatz + 3]) < KANTE_GRUND}
    if not fremd:
        return False
    bis = min(w, versatz + 9)
    soll = _flaechensprung(grund, orte, richtung, versatz + 1, bis)
    ist = _flaechensprung(ki, dort, richtung, versatz + 1, bis)
    if soll < KANTE_GRUND:
        return None
    if ist >= max(KANTE_KI, FLAECHE_DA * soll):
        return False
    # Ein Muster läuft beidseits weiter. Steht nur auf einer Seite etwas Neues (ein Fenster daneben), bleibt es offen.
    return True if ist < FLAECHE_WEG * soll and len(fremd) == 2 else None


def _umrisse(ids, tiefe, arten, breite, hoehe, rand, punkte=None) -> dict:
    """Je Bauteil und Seite die Punkte seines Umrisses, geordnet: ``{index: {seite: [(quer, laengs)]}}``."""
    aus: dict[int, dict] = {}

    def gehoert(a, b, i, j) -> bool:
        """Zeigt die Kante zwischen Punkt i (Bauteil a) und j (b) den Umriss von a?"""
        if arten.get(a) in (None, ART_UMGEBUNG):
            return False
        if not b:
            return True
        rang_a, rang_b = RANG[arten[a]], RANG[arten[b]]
        if ART_TEILUNG in (arten[a], arten[b]):
            return arten[a] == ART_TEILUNG and arten[b] == ART_OEFFNUNG
        t_a, t_b = (None, None) if tiefe is None else (tiefe[i], tiefe[j])
        if ART_OEFFNUNG in (arten[a], arten[b]) and {arten[a], arten[b]} <= {ART_OEFFNUNG, ART_VOLUMEN, ART_DACHKANTE}:
            # Eine Öffnung liegt in ihrer Laibung etwas zurück und behält doch ihren Umriss.
            return rang_a > rang_b and (t_a is None or t_b is None or t_a - t_b < 1.0) or rang_a == rang_b
        if t_a is not None and t_b is not None and abs(t_a - t_b) >= TIEFE_NAH_M:
            return t_a < t_b
        if arten[b] == ART_UMGEBUNG:
            return t_a is not None and t_b is not None
        if rang_a == rang_b and punkte:                    # Fensterbank vor Wand: die Kante gehört der Fensterbank
            return punkte[a] < KLEIN_NEBEN * punkte[b]
        return rang_a >= rang_b

    for (dy, dx), seite in SEITEN.items():
        schritt = dy * breite + dx
        for y in range(rand, hoehe - rand):
            for i in range(y * breite + rand, (y + 1) * breite - rand):
                a = ids[i]
                if a and ids[i + schritt] != a and gehoert(a, ids[i + schritt], i, i + schritt):
                    x = i - y * breite
                    aus.setdefault(a, {}).setdefault(seite, []).append((x, y) if dy else (y, x))
    return aus


def _stuecke(punkte: list) -> list[list]:
    """Punkte ``(laengs, quer)`` einer Seite zu zusammenhängenden Stücken von rund :data:`STUECK` Punkten."""
    offen, fertig = [], []
    for laengs, quer in sorted(punkte):
        for kette in offen:
            if laengs - kette[-1][0] == 1 and abs(quer - kette[-1][1]) <= 1:
                kette.append((laengs, quer))
                break
        else:
            offen.append([(laengs, quer)])
        if len(offen) > 40:
            fertig += [k for k in offen if laengs - k[-1][0] > 1]
            offen = [k for k in offen if laengs - k[-1][0] <= 1]
    aus = []
    for kette in fertig + offen:
        teile = max(1, round(len(kette) / STUECK))
        aus += [kette[k * len(kette) // teile:(k + 1) * len(kette) // teile] for k in range(teile)]
    return aus


def _gleichlauf(a: list, b: list) -> float:
    """Korrelation zweier Profile, -1 bis 1."""
    ma, mb = sum(a) / len(a), sum(b) / len(b)
    oben = sum((x - ma) * (y - mb) for x, y in zip(a, b))
    unten = math.sqrt(sum((x - ma) ** 2 for x in a) * sum((y - mb) ** 2 for y in b))
    return oben / unten if unten else 0.0


def _miss_umriss(seiten: dict, ki, grund, breite: int, versatz: int, weit: int, schub: int = 0) -> dict:
    """Je Seite die Länge, das Messbare und das im KI-Bild Gefundene, in Bildpunkten.

    ``schub`` sucht den Umriss im KI-Bild an einem verschobenen Ort (Schritt im Bildfeld).
    """
    aus = {}
    for (dy, dx), seite in SEITEN.items():
        if seite not in seiten:
            continue
        w = {"laenge": 0, "messbar": 0, "da": 0, "schwach": 0}
        for stueck in _stuecke(seiten[seite]):
            w["laenge"] += len(stueck)
            if len(stueck) < STUECK_MIN:
                continue
            orte = [q * breite + l if dy else l * breite + q for l, q in stueck]
            richtung = dy * breite + dx
            vorher = _profil(grund, orte, richtung, weit)
            if max(vorher[weit - 1:weit + 2]) < KANTE_GRUND:
                continue
            w["messbar"] += len(stueck)
            jetzt = _profil(ki, [i + schub for i in orte] if schub else orte, richtung, weit)
            spitze = max(jetzt[weit - versatz:weit + versatz + 1])
            daneben = sorted(jetzt[:weit - versatz - 1] + jetzt[weit + versatz + 2:])
            ruhig = daneben[len(daneben) // 2] if daneben else 0.0
            if spitze >= max(KANTE_KI, KANTE_UEBER_TEXTUR * ruhig) or (
                    not schub and spitze >= KANTE_ERFUNDEN and _gleichlauf(jetzt, vorher) >= MUSTER_GLEICH):
                fuge = _nur_fuge(ki, grund, orte, richtung, breite, len(ki[0]) // breite, versatz, weit, spitze, schub)
                if fuge and len(stueck) < STUECK // 2 + 2:     # zu kurz, um seine Flächen zu vergleichen
                    fuge = None
                if fuge is not True:
                    w["da" if fuge is False else "schwach"] += len(stueck)
            elif spitze >= max(KANTE_SCHWACH, SCHWACH_UEBER_TEXTUR * ruhig):
                w["schwach"] += len(stueck)
        aus[seite] = w
    return aus


def _laengsseite_weg(seiten: dict, weg: list) -> bool:
    """Fehlt einem schlanken Bauteil eine Längsseite? Dann steht dort kein Stab mehr."""
    paar = max((("links", "rechts"), ("oben", "unten")),
               key=lambda p: sum(seiten[s]["laenge"] for s in p if s in seiten))
    return any(s in weg for s in paar)


#: «Nicht messbar», obwohl der Grundrender das Bauteil klar zeigt: Der Zweifel kommt aus dem KI-Bild.
#: Steht bei jedem gemessenen Urteil, auch bei einem bestandenen, bis die Suche auch im Schatten sieht (A1817).
VORBEHALT = "Fassaden im Eigenschatten sind nicht geprüft, dort bitte selbst ansehen."
#: Bei diesen Arten bleibt das Bild dann offen. Sockel, Mauern und Sprossen heben sich auch in treuen Bildern oft
#: kaum ab; sie stehen nur unter «nicht messbar».
ARTEN_OFFEN = (ART_OEFFNUNG, ART_STUETZE, ART_VORDACH, ART_DACHKANTE)
KI_SCHWACH = "hebt sich im KI-Bild kaum von dem ab, was dahinter liegt"
KI_EINE_SEITE = "nur eine Seite seines Umrisses ist zu messen"


def _urteil(art: str, seiten: dict, schmal: float) -> tuple[str, str]:
    """``(befund, grund)`` aus dem Umriss eines Bauteils."""
    laenge = sum(w["laenge"] for w in seiten.values())
    messbar = sum(w["messbar"] for w in seiten.values())
    if schmal < SCHMAL_MIN:
        return NICHT_MESSBAR, f"zu schmal im Bild ({schmal:.1f} Bildpunkte)"
    if messbar < MESSBAR_MIN_PUNKTE or messbar < MESSBAR_MIN_ANTEIL * laenge:
        return NICHT_MESSBAR, "verdeckt, zu klein oder im Grundrender kaum zu sehen"
    anteil = sum(w["da"] for w in seiten.values()) / messbar
    schwach = sum(w["schwach"] for w in seiten.values()) / messbar
    if anteil + schwach <= ANTEIL_FEHLT:
        return FEHLT, f"{anteil:.0%} seines Umrisses im KI-Bild"
    # Der Fuss einer Stütze ist kurz und sagt doch, ob sie dort steht.
    mindest = 0 if art in (ART_STUETZE, ART_TEILUNG) else max(STUECK, SEITE_MIN_ANTEIL * messbar)
    weg = [s for s, w in seiten.items() if w["messbar"] >= max(mindest, w["laenge"] / 2, 1)
           and w["da"] + w["schwach"] <= SEITE_FEHLT * w["messbar"]]
    if art in (ART_STUETZE, ART_TEILUNG) and len(weg) and _laengsseite_weg(seiten, weg):
        return FEHLT, "eine Längsseite ist weg, die andere deckt sich mit einer Kante dahinter"
    if weg:
        return VERAENDERT, "Kante weg oder versetzt: " + ", ".join(weg)
    if anteil < ANTEIL_GEFUNDEN <= anteil + schwach:
        return NICHT_MESSBAR, KI_SCHWACH
    if anteil < ANTEIL_GEFUNDEN and messbar * (1 - anteil) <= STUECK + 1:
        return NICHT_MESSBAR, "zu klein: Das Urteil hinge an einem einzigen Stück seines Umrisses"
    if anteil < ANTEIL_GEFUNDEN:
        return VERAENDERT, f"nur {anteil:.0%} seines Umrisses im KI-Bild"
    if art == ART_OEFFNUNG and sum(w["da"] > 0 for w in seiten.values()) < 2:
        return NICHT_MESSBAR, KI_EINE_SEITE
    return GEFUNDEN, f"{anteil:.0%} seines Umrisses im KI-Bild"


#: So viele Bildpunkte braucht eine Öffnung, damit ihre Fläche etwas sagt, und so weit daneben liegt ihre Wand.
FLAECHE_MIN_PUNKTE, FLAECHE_RAND = 400, 14


def _flaeche_weg(ki, grund, ids, arten, breite: int, hoehe: int, k: int, orte: dict, punkte: dict) -> bool:
    """Hob sich die Öffnung im Grundrender als Fläche von ihrer Wand ab und tut es im KI-Bild nicht mehr?

    Für Fenster, deren Rahmen die Farbe der Wand hat: Dort ist der Umriss nicht zu messen, das Glas aber klar zu sehen.
    """
    if punkte.get(k, 0) < FLAECHE_MIN_PUNKTE:
        return False
    x0, y0, x1, y1 = orte[k]
    drin, wand = [], []
    for y in range(max(0, y0 - FLAECHE_RAND), min(hoehe, y1 + FLAECHE_RAND)):
        for i in range(y * breite + max(0, x0 - FLAECHE_RAND), y * breite + min(breite, x1 + FLAECHE_RAND)):
            if ids[i] == k:
                drin.append(i)
            elif arten.get(ids[i]) == ART_VOLUMEN:
                wand.append(i)
    if len(wand) < FLAECHE_MIN_PUNKTE // 2:
        return False
    mauer = [median(kanal[i] for i in wand) for kanal in grund]
    glas = [i for i in drin if _sprung(grund[0][i], grund[1][i], *mauer) >= KANTE_ERFUNDEN]   # ohne den Rahmen
    if len(glas) < FLAECHE_MIN_PUNKTE:
        return False

    def sprung(bild):
        return _sprung(*(median(kanal[i] for i in wo) for wo in (glas, wand) for kanal in bild))
    return sprung(ki) < FLAECHE_DA * sprung(grund)


#: So weit wird ein Bauteil gesucht, das nicht an seinem Ort steht: Anteil der Bildbreite.
SCHUB_ANTEIL = 0.015
#: Dort muss dann mehr von ihm stehen als sonst, denn gesucht wird an vielen Orten.
SCHUB_ANTEIL_DA = 0.75


def _versetzt(art: str, seiten: dict, ki, grund, breite: int, hoehe: int, kasten, versatz: int, weit: int):
    """Steht das ganze Bauteil daneben? ``(nach rechts, nach unten)`` in Bildpunkten, sonst ``None``."""
    if art not in (ART_STUETZE, ART_VORDACH, ART_OEFFNUNG):
        return None
    bestes = (SCHUB_ANTEIL_DA, None)
    for s in range(-int(SCHUB_ANTEIL * breite), int(SCHUB_ANTEIL * breite) + 1, 2):
        for dx, dy in ((s, 0), (0, s)):
            rand = weit + 3
            if not (rand <= kasten[0] + dx and kasten[2] + dx < breite - rand
                    and rand <= kasten[1] + dy and kasten[3] + dy < hoehe - rand):
                continue
            m = _miss_umriss(seiten, ki, grund, breite, 2, weit, dy * breite + dx)
            messbar = sum(w["messbar"] for w in m.values())
            anteil = sum(w["da"] for w in m.values()) / messbar if messbar else 0.0
            # Beide Seiten, die sich gegenüberliegen: Eine einzelne Kante ist noch kein Bauteil.
            paare = [min(m[a]["da"] / max(1, m[a]["messbar"]), m[b]["da"] / max(1, m[b]["messbar"]))
                     for a, b in (("links", "rechts"), ("oben", "unten")) if a in m and b in m]
            if paare and max(paare) >= SCHUB_ANTEIL_DA and anteil > bestes[0] and abs(s) > versatz:
                bestes = (anteil, (dx, dy))
    return bestes[1]


# ------------------------------------------------------------------ Erfundenes

#: Eine erfundene Kante hebt sich so stark ab und ist mindestens so lang (Anteil der Haushöhe im Bild).
KANTE_ERFUNDEN = 0.16
ERFUNDEN_MIN_HOCH = 0.09
ERFUNDEN_MIN_PUNKTE = 14
#: Anteil einer Seite, auf dem die Kante stehen muss, damit ein Rechteck geschlossen ist.
ERFUNDEN_SEITE = 0.55
#: Ein kleineres Fenster zählt ab so vielen Bildpunkten und diesem Anteil der Haushöhe, wenn alle vier Seiten zu
#: so viel Kante sind und es sich ringsum gleich abhebt.
KLEIN_MIN, KLEIN_MIN_HOCH, KLEIN_SEITE = 14, 0.04, 0.75
#: Eine Teilung läuft über mindestens diesen Anteil der Höhe ihres Fensters.
TEILUNG_ANTEIL = 0.6
#: Eine Linie so nah am Rand des Fensters ist sein verschobener Rand und keine Teilung (Anteil der Breite).
GLASRAND_ANTEIL = 0.35
#: Schmaler als dieser Anteil seiner Höhe heisst Erfundenes «Stütze», breiter «Öffnung».
STAB_ANTEIL = 0.25
#: Ein Anbau: wie weit neben dem Haus gesucht wird, wie hoch er mindestens ist (Anteile der Haushöhe) und auf
#: welchem Anteil seiner Breite oben eine neue Kante bis zur Wand steht.
ANBAU_WEIT = 0.45
ANBAU_MIN_HOCH = 0.15
ANBAU_OBEN = 0.85
#: Ein Aufbau auf dem Dach: so breit und hoch mindestens (Bildpunkte, Anteil der Haushöhe).
AUFBAU_MIN, AUFBAU_MIN_HOCH = 14, 0.04
#: Fällt die Dachlinie von einer Spalte zur nächsten um mehr Bildpunkte ab, endet dort das Dach.
ECKE_STUFE = 12


def _kantenkarte(bild, breite, hoehe, senkrecht: bool, wo) -> dict:
    """Örtliche Höchstwerte des Farbsprungs quer zu senkrechten (oder waagrechten) Kanten, je Bildpunkt."""
    hell, bunt = bild
    quer, laengs = (1, breite) if senkrecht else (breite, 1)
    stark = {}
    for i in wo:
        a = b = c = d = 0.0
        for k in (-2 * laengs, 0, 2 * laengs):             # drei Punkte längs beruhigen die Textur
            a += hell[i + k] + hell[i + k - quer]
            b += bunt[i + k] + bunt[i + k - quer]
            c += hell[i + k + quer] + hell[i + k + 2 * quer]
            d += bunt[i + k + quer] + bunt[i + k + 2 * quer]
        s = _sprung(a / 6, b / 6, c / 6, d / 6)
        if s >= KANTE_ERFUNDEN / 2:
            stark[i] = s
    return {i: s for i, s in stark.items()
            if s >= stark.get(i - quer, 0) and s > stark.get(i + quer, 0) and s >= stark.get(i - 2 * quer, 0)
            and s >= stark.get(i + 2 * quer, 0)}


def _senkrechte(karte: dict, breite: int, min_lang: int, schwelle: float = KANTE_ERFUNDEN) -> list[dict]:
    """Senkrechte Züge ``{x, y0, y1, s}``: je Zeile höchstens ein Punkt Versatz, höchstens zwei Zeilen Lücke."""
    zuege, offen = [], []
    for i in sorted(karte):
        y, x = divmod(i, breite)
        for z in offen:
            if 0 < y - z["y1"] <= 3 and abs(x - z["x"]) <= 1:
                z.update(y1=y, x=x, n=z["n"] + 1, s=z["s"] + karte[i])
                z["xs"].append(x)
                break
        else:
            offen.append({"x": x, "y0": y, "y1": y, "n": 1, "s": karte[i], "xs": [x]})
        if len(offen) > 400:
            zuege += [z for z in offen if y - z["y1"] > 3]
            offen = [z for z in offen if y - z["y1"] <= 3]
    aus = []
    for z in zuege + offen:
        lang = z["y1"] - z["y0"] + 1
        if lang >= min_lang and z["n"] >= 0.75 * lang and z["s"] / z["n"] >= schwelle:
            aus.append({"x": sorted(z["xs"])[len(z["xs"]) // 2], "y0": z["y0"], "y1": z["y1"], "s": z["s"] / z["n"],
                        "streu": max(z["xs"]) - min(z["xs"])})
    return aus


def _durchgehende(stuecke: list[dict], min_lang: int, unterbricht, breite: int) -> list[dict]:
    """Die Züge ab ``min_lang``; dazu kürzere, die ein Fenster unterbricht, zu einem verbunden.

    Eine Stütze vor einem Fenster hat ihre Kante über und unter dem Fenster klar an der Wand, vor
    dem dunklen Glas kaum.
    """
    aus = [z for z in stuecke if z["y1"] - z["y0"] + 1 >= min_lang]
    wand = [z for z in stuecke if not unterbricht((z["y0"] + z["y1"]) // 2 * breite + z["x"])]
    for a in wand:
        for b in wand:
            if b["y0"] <= a["y1"] or abs(a["x"] - b["x"]) > 2:
                continue
            if all(unterbricht(y * breite + a["x"]) for y in range(a["y1"] + 3, b["y0"] - 2)) and (
                    b["y1"] - a["y0"] + 1 >= min_lang):
                aus.append({"x": a["x"], "y0": a["y0"], "y1": b["y1"], "s": min(a["s"], b["s"]), "mitte": a})
    return aus


def _seite_zu(waagrecht: set, ids, breite: int, a: dict, b: dict, ende: str, nah: int) -> tuple[float, float]:
    """Wie weit ein Rechteck oben oder unten zu ist: Anteil mit neuer Kante, Anteil am Rand seiner Wand."""
    x0, x1, band = a["x"], b["x"], max(3, (b["x"] - a["x"]) // 12)
    neu = am_rand = 0
    aussen = -1 if ende == "y0" else 1
    for x in range(x0 + 1, x1):
        y = round(a[ende] + (b[ende] - a[ende]) * (x - x0) / (x1 - x0))
        neu += any((y + d) * breite + x in waagrecht for d in range(-band, band + 1))
        k = ids[y * breite + x]
        am_rand += any(ids[(y + aussen * d) * breite + x] != k for d in range(1, nah + 4))
    n = max(1, x1 - x0 - 1)
    return neu / n, am_rand / n


def _kleines_rechteck(bild, waag_alle: set, waag_neu: set, ids, breite: int, a: dict, b: dict, nah: int) -> bool:
    """Ein Rechteck, das für eine lange Kante zu klein ist: Dafür muss es ringsum zu sein und sich abheben.

    Am Rand eines Schattens, den schon der Grundrender hat, zählt auch dessen Kante mit, solange genug neu ist.
    """
    if abs(a["y0"] - b["y0"]) > nah + 3 or abs(a["y1"] - b["y1"]) > nah + 3 or b["x"] - a["x"] < KLEIN_MIN:
        return False
    for ende in ("y0", "y1"):
        if (_seite_zu(waag_alle, ids, breite, a, b, ende, nah)[0] < KLEIN_SEITE
                or _seite_zu(waag_neu, ids, breite, a, b, ende, nah)[0] < KLEIN_SEITE / 2):
            return False
    hell, bunt = bild
    x0, x1, y0, y1 = a["x"], b["x"], max(a["y0"], b["y0"]), min(a["y1"], b["y1"])
    mx, my = (x1 - x0) // 4, (y1 - y0) // 4

    def mittel(xs, ys):
        orte = [y * breite + x for y in ys for x in xs]
        return sum(hell[i] for i in orte) / len(orte), sum(bunt[i] for i in orte) / len(orte)
    innen = mittel(range(x0 + mx, x1 - mx + 1), range(y0 + my, y1 - my + 1))
    aussen = [mittel(range(x0 - 9, x0 - 4), range(y0 + my, y1 - my + 1)),
              mittel(range(x1 + 6, x1 + 11), range(y0 + my, y1 - my + 1)),
              mittel(range(x0 + mx, x1 - mx + 1), range(y0 - 9, y0 - 4)),
              mittel(range(x0 + mx, x1 - mx + 1), range(y1 + 6, y1 + 11))]
    return all(_sprung(*innen, *q) >= KANTE_ERFUNDEN for q in aussen) and len({innen[0] > q[0] for q in aussen}) == 1


def _streifen(bild, breite: int, a: dict, b: dict) -> str | None:
    """Was zwischen zwei Kanten steht, die eine Wand von oben bis unten teilen.

    ``None``, wenn es sich nicht von BEIDEN Seiten gleich abhebt (dann ist es eine Ecke oder ein
    Farbwechsel) oder nur dunkler ist als sie, in derselben Farbart (dann ist es ein Schatten).
    """
    hell, bunt = bild
    y0, y1 = max(a["y0"], b["y0"]), min(a["y1"], b["y1"])

    def mittel(x):
        orte = [y * breite + x + d for y in range(y0, y1 + 1, 2) for d in (-1, 0, 1)]
        return sum(hell[i] for i in orte) / len(orte), sum(bunt[i] for i in orte) / len(orte)
    innen_l, innen_r = mittel(a["x"] + 3), mittel(b["x"] - 2)
    links, rechts = mittel(a["x"] - 4), mittel(b["x"] + 5)
    if min(_sprung(*links, *innen_l), _sprung(*innen_r, *rechts)) < KANTE_ERFUNDEN:
        return None
    heller = [innen_l[0] > links[0], innen_r[0] > rechts[0]]
    if heller[0] != heller[1]:
        return None
    if not heller[0] and all(abs(i[1] / (i[0] + 10) - w[1] / (w[0] + 10)) < 0.1
                             for i, w in ((innen_l, links), (innen_r, rechts))):
        return None
    return ART_STUETZE if b["x"] - a["x"] <= STAB_ANTEIL * (y1 - y0) else ART_OEFFNUNG


def _stab_im_glas(bild, breite: int, z: dict) -> bool:
    """Steht links und rechts der Linie dasselbe? Dann ist sie ein Stab und kein Rand."""
    hell, bunt = bild

    def mittel(d):
        orte = [y * breite + z["x"] + d + q for y in range(z["y0"], z["y1"] + 1, 2) for q in (-1, 0, 1)]
        return sum(hell[i] for i in orte) / len(orte), sum(bunt[i] for i in orte) / len(orte)
    return min(_sprung(*mittel(-a), *mittel(b)) for a, b in ((5, 9), (9, 5), (7, 7))) < KANTE_GRUND


def _erfundene(ki, grund, ids, arten, breite, hoehe, rand, versatz, haus_hoch) -> tuple[list, dict]:
    """Öffnungen in Wand und Dach und Teilungen in Fenstern, die das Modell nicht hat.

    Dazu ``{nummer: punkte}`` der Fenster, deren Glas an einer Seite schmaler geworden ist.

    Gesucht wird nur, wo Pass UND Grundrender keine Kante haben. Eine Öffnung ist ein geschlossenes
    Rechteck: zwei senkrechte Kanten, oben und unten zu. Ein Schatten, eine Spiegelung, eine Fuge
    und eine Maserung sind das nicht. Oben und unten darf auch der Rand der Wand sein (eine Tür bis
    zum Boden). Waagrechte Linien im Glas zählen nicht: Ein gespiegelter Horizont sieht genauso aus.
    """
    hosts = {k for k, a in arten.items() if a in (ART_VOLUMEN, ART_DACHKANTE, ART_OEFFNUNG)}
    nah = versatz + 2
    frei = [i for y in range(rand, hoehe - rand) for i in range(y * breite + rand, (y + 1) * breite - rand)
            if ids[i] in hosts]
    gesperrt = set()
    for i in frei:
        for schritt in (1, breite):
            if ids[i + schritt] != ids[i] or ids[i - schritt] != ids[i]:
                gesperrt.update(range(i - nah, i + nah + 1)) if schritt == 1 else gesperrt.update(
                    range(i - nah * breite, i + nah * breite + 1, breite))
    min_hoch = max(ERFUNDEN_MIN_PUNKTE, round(ERFUNDEN_MIN_HOCH * haus_hoch))
    # Nur durchgehende Kanten des Grundrenders sperren; der Rand eines Baumschattens tut es nicht.
    for z in _senkrechte(_kantenkarte(grund, breite, hoehe, True, frei), breite, min_hoch // 2, KANTE_GRUND):
        for y in range(z["y0"], z["y1"] + 1):
            gesperrt.update(range(y * breite + z["x"] - nah, y * breite + z["x"] + nah + 1))
    senk = _kantenkarte(ki, breite, hoehe, True, frei)
    waag_alle = set(_kantenkarte(ki, breite, hoehe, False, frei))
    waag = waag_alle - gesperrt
    neu = {i: s for i, s in senk.items() if i not in gesperrt}
    stuecke = _senkrechte(neu, breite, min_hoch // 3)
    zuege = _durchgehende(stuecke, min_hoch, lambda i: (
        i in gesperrt or arten.get(ids[i]) == ART_OEFFNUNG), breite)

    def host(z):
        z = z.get("mitte", z)                              # ein verbundener Zug gehört der Wand über dem Fenster
        return ids[(z["y0"] + z["y1"]) // 2 * breite + z["x"]]
    funde = []
    fenster: dict[int, list] = {}
    for i in frei:
        if arten[ids[i]] == ART_OEFFNUNG:
            y, x = divmod(i, breite)
            k = fenster.setdefault(ids[i], [x, y, x, y])
            k[0], k[1], k[2], k[3] = min(k[0], x), min(k[1], y), max(k[2], x), max(k[3], y)
    schmaler = {}
    je_fenster: dict[int, list] = {}
    for z in zuege:
        k = host(z)
        if arten.get(k) == ART_OEFFNUNG and (
                z["y1"] - z["y0"] + 1 >= TEILUNG_ANTEIL * (fenster[k][3] - fenster[k][1] + 1)):
            je_fenster.setdefault(k, []).append(z)
    for k, linien in je_fenster.items():
        links, _, rechts, _ = fenster[k]
        ab = [min(z["x"] - links, rechts - z["x"]) for z in linien]
        if any(_stab_im_glas(ki, breite, z) for z in linien):
            ab = [rechts - links]                          # beidseits Glas: eine Sprosse, auch am Rand
        if max(ab) < GLASRAND_ANTEIL * (rechts - links + 1):    # nur am Rand: Das Glas ist schmaler, nicht geteilt
            schmaler[k] = max(ab)
        else:
            funde += [{"art": ART_TEILUNG, "in": k, "kasten": [z["x"], z["y0"], z["x"], z["y1"]]} for z in linien]
    wand = sorted(zuege, key=lambda z: z["x"])
    for n, a in enumerate(wand):
        for b in wand[n + 1:]:
            weite = b["x"] - a["x"]
            gemeinsam = min(a["y1"], b["y1"]) - max(a["y0"], b["y0"])
            if weite < 6 or gemeinsam < 0.6 * max(a["y1"] - a["y0"], b["y1"] - b["y0"]):
                continue
            if weite > 6 * gemeinsam:
                break
            im_fenster = [arten.get(host(z)) == ART_OEFFNUNG for z in (a, b)]
            if all(im_fenster):
                continue                                   # das ist Teilung, siehe oben
            if host(a) != host(b):                         # über Wand und Fenster hinweg nur ein freier Stab
                if weite <= STAB_ANTEIL * gemeinsam and _streifen(ki, breite, a, b):
                    funde.append({"art": ART_STUETZE, "in": host(b if im_fenster[0] else a),
                                  "kasten": [a["x"], min(a["y0"], b["y0"]), b["x"], max(a["y1"], b["y1"])]})
                    break
                continue
            seiten = [_seite_zu(waag, ids, breite, a, b, ende, nah) for ende in ("y0", "y1")]
            if min(max(t) for t in seiten) < ERFUNDEN_SEITE:
                continue
            zu = max(t[0] for t in seiten) >= ERFUNDEN_SEITE
            art = (ART_STUETZE if weite <= STAB_ANTEIL * gemeinsam else ART_OEFFNUNG) if zu else _streifen(
                ki, breite, a, b)
            if art:
                funde.append({"art": art, "in": host(a),
                              "kasten": [a["x"], min(a["y0"], b["y0"]), b["x"], max(a["y1"], b["y1"])]})
                break
    klein = max(KLEIN_MIN, round(KLEIN_MIN_HOCH * haus_hoch))
    kurze = sorted((z for z in stuecke if klein <= z["y1"] - z["y0"] + 1 and arten.get(host(z)) != ART_OEFFNUNG),
                   key=lambda z: z["x"])
    for n, a in enumerate(kurze):
        for b in kurze[n + 1:]:
            if b["x"] - a["x"] > 6 * (a["y1"] - a["y0"]):
                break
            if host(a) == host(b) and _kleines_rechteck(ki, waag_alle, waag, ids, breite, a, b, nah):
                funde.append({"art": ART_OEFFNUNG, "in": host(a),
                              "kasten": [a["x"], min(a["y0"], b["y0"]), b["x"], max(a["y1"], b["y1"])]})
                break
    haus = {k for k, a in arten.items() if a != ART_UMGEBUNG}
    funde += _aufbauten(ki, grund, ids, haus, breite, hoehe, rand, versatz, haus_hoch)
    funde += _anbauten(ki, grund, ids, haus, breite, hoehe, rand, versatz, haus_hoch)
    return _zusammen(funde), schmaler


def _gefuellt(bild, breite: int, a: int, b: int, y0: int, y1: int, links_vom_haus: bool) -> bool:
    """Steht zwischen der neuen Kante und der Wand ein Körper, oder geht dort der Garten weiter?

    Hinter einem Baumstamm sieht es gleich aus wie auf seiner anderen Seite, auch wenn die Krone oben
    bis zur Wand reicht. Verglichen wird je Zeile, dicht neben der Kante und weiter weg.
    """
    hell, bunt = bild
    viertel, weit = max(1, (b - a) // 4), max(16, (b - a) // 2)
    aussen = [(a - 9, a - 3), (a - weit - 8, a - weit)] if links_vom_haus else [(b + 3, b + 9), (b + weit, b + weit + 8)]
    aussen = [(max(0, l), min(breite, m)) for l, m in aussen if min(breite, m) - max(0, l) >= 3]
    rand = (y1 - y0) // 10

    def mittel(y, l, m):
        o = y * breite
        return sum(hell[o + l:o + m]) / (m - l), sum(bunt[o + l:o + m]) / (m - l)
    zeilen = range(y0 + rand, y1 - rand)
    anders = 0
    for y in zeilen:
        innen = mittel(y, a + viertel, max(a + viertel + 1, b - viertel))
        anders += all(_sprung(*innen, *mittel(y, l, m)) >= KANTE_KI for l, m in aussen)
    return bool(aussen) and anders >= 0.6 * len(zeilen)


def _anbauten(ki, grund, ids, haus: set, breite, hoehe, rand, versatz, haus_hoch) -> list:
    """Neues neben dem Haus, das an seine Wand anschliesst: ein Anbau, eine angebaute Mauer.

    Verlangt wird eine neue lange senkrechte Kante neben dem Haus und oben eine neue Kante, die von
    ihr bis zur Wand reicht. Ein Baum hat das eine nicht, ein Pfosten im Garten das andere nicht.
    """
    weit = max(round(ANBAU_WEIT * haus_hoch), _rand_mindestens(breite))
    nah = versatz + 2
    links, rechts = {}, {}
    for y in range(rand, hoehe - rand):
        zeile = [x for x in range(breite) if ids[y * breite + x] in haus]
        if zeile:
            links[y], rechts[y] = zeile[0], zeile[-1]
    frei = [y * breite + x for y in links for a, b in ((links[y] - weit, links[y] - nah), (rechts[y] + nah + 1,
                                                                                       rechts[y] + weit + 1))
            for x in range(max(rand, a), min(breite - rand, b)) if ids[y * breite + x] not in haus]
    min_hoch = max(ERFUNDEN_MIN_PUNKTE, round(ANBAU_MIN_HOCH * haus_hoch))
    alt = set()
    for z in _senkrechte(_kantenkarte(grund, breite, hoehe, True, frei), breite, min_hoch // 2, KANTE_GRUND):
        for y in range(z["y0"], z["y1"] + 1):
            alt.update(range(y * breite + z["x"] - nah, y * breite + z["x"] + nah + 1))
    neu = {i: s for i, s in _kantenkarte(ki, breite, hoehe, True, frei).items() if i not in alt}
    waag_alt = _kantenkarte(grund, breite, hoehe, False, frei)
    waag = {i for i in _kantenkarte(ki, breite, hoehe, False, frei)
            if not any(i + d * breite in waag_alt for d in range(-nah, nah + 1))}
    funde = []
    for z in _senkrechte(neu, breite, min_hoch):
        y = z["y0"]
        if y not in links:
            continue
        a, b = (z["x"] + 1, links[y]) if z["x"] < links[y] else (rechts[y] + 1, z["x"])
        if b - a < 8:
            continue                                       # so nah ist es der versetzte Rand der Wand
        band = max(4, (b - a) // 3)

        def zu(zeile):
            """Steht dort eine neue GERADE Kante von der Seite bis zur Wand? Laub und Hecke sind nicht gerade."""
            je = [{d for d in range(-band - 1, band + 2) if (zeile + d) * breite + x in waag} for x in range(a, b)]
            n = b - a
            return any(sum(not je[k].isdisjoint(range((m := round(d0 + (d1 - d0) * (k + 0.5) / n)) - 1, m + 2))
                           for k in range(n)) >= ANBAU_OBEN * n
                       for d0 in range(-band, band + 1) for d1 in range(-band, band + 1))
        steht = z["y1"] >= max(links) - nah - round(0.15 * haus_hoch)    # am Boden; sonst muss er unten zu sein
        if zu(y) and (steht or zu(z["y1"])) and _gefuellt(ki, breite, a, b, y, z["y1"], z["x"] < links[y]):
            wand = ids[y * breite + (links[y] if z["x"] < links[y] else rechts[y])]
            funde.append({"art": ART_VOLUMEN, "in": wand, "kasten": [a, y, b, z["y1"]]})
    return funde


def _gerade_dazwischen(waag: set, breite: int, a: dict, b: dict, ende: str, band: int) -> float:
    """Anteil der Strecke zwischen zwei Kanten, auf dem eine GERADE waagrechte Kante steht."""
    n = b["x"] - a["x"] - 1
    y0, y1 = a[ende], b[ende]
    je = []
    for k in range(n):
        y = round(y0 + (y1 - y0) * (k + 0.5) / n)
        je.append({y + d for d in range(-band - 1, band + 2) if (y + d) * breite + a["x"] + 1 + k in waag})
    best = 0
    for d0 in range(-band, band + 1):
        for d1 in range(-band, band + 1):
            zahl = 0
            for k in range(n):
                y = round(y0 + d0 + (y1 + d1 - y0 - d0) * (k + 0.5) / n)
                zahl += y in je[k] or y - 1 in je[k] or y + 1 in je[k]
            best = max(best, zahl)
    return best / max(1, n)


def _aufbauten(ki, grund, ids, haus: set, breite, hoehe, rand, versatz, haus_hoch) -> list:
    """Neues auf dem Dach, schmaler als eine halbe Dachkante: ein Aufbau, ein Kamin, ein Stück Geschoss.

    Verlangt werden zwei neue senkrechte Kanten, die am Dach beginnen, oben eine gerade Kante dazwischen
    und ein Körper, der sich von beiden Seiten abhebt. Eine Wolke und eine Baumkrone haben das nicht.
    """
    oben = {}
    for x in range(rand, breite - rand):
        y = next((y for y in range(hoehe) if ids[y * breite + x] in haus), None)
        if y is not None:
            oben[x] = y
    if not oben:
        return []
    nah = versatz + 2
    # Wo die Dachlinie aufhört oder tief abfällt, ist eine Ecke; am Bildrand geht das Haus weiter.
    haus_an = dict(oben)
    ecken = [x for x in sorted(oben) if any(
        rand < x + d < breite - rand - 1 and oben.get(x + d, hoehe) - oben[x] > ECKE_STUFE for d in (-1, 1))]
    # Am Kamin ist es umgekehrt: Ein Aufbau, der an ihn stösst, hat dort keine eigene Kante.
    ecken += [x for x in sorted(oben) if any(oben[x] - oben.get(x + d, hoehe) > ECKE_STUFE for d in (-1, 1))]
    for ecke, schritt in ((min(oben), -1), (max(oben), 1)):   # bündig mit der Ecke steht die Kante knapp daneben
        oben.update({x: oben[ecke] for d in range(1, nah + 7) if rand <= (x := ecke + d * schritt) < breite - rand})
    frei = [y * breite + x for x, o in oben.items() for y in range(4, o - 1)]
    min_hoch = max(AUFBAU_MIN, round(AUFBAU_MIN_HOCH * haus_hoch))
    alt = {i + d for i, s in _kantenkarte(grund, breite, hoehe, True, frei).items() if s >= KANTE_GRUND
           for d in range(-nah, nah + 1)}
    neu = {i: s for i, s in _kantenkarte(ki, breite, hoehe, True, frei).items() if i not in alt}
    waag_alt = _kantenkarte(grund, breite, hoehe, False, frei)
    waag = {i for i in _kantenkarte(ki, breite, hoehe, False, frei)
            if not any(i + d * breite in waag_alt for d in range(-nah, nah + 1))}
    hell, bunt = ki

    def dach(z):
        """Die Dachlinie unter einer Kante; an der Ecke steht die Kante knapp neben dem Dach."""
        return min(oben.get(z["x"] + d, hoehe) for d in range(-2, 3))

    def fuss(z):
        return dach(z) - z["y1"] <= nah + 6 + (z["y1"] - z["y0"]) // 4

    def hebt_ab(a, b):
        """Jede Seite in ihren eigenen Zeilen: Auf einem schrägen Dachrand steht die eine höher als die andere."""
        viertel = min(8, max(1, (b["x"] - a["x"]) // 4))     # schmal, sonst ragt es unter einer steilen Oberkante heraus
        for z, innen, aussen in ((a, (a["x"] + 3, a["x"] + 3 + viertel), (a["x"] - 9, a["x"] - 3)),
                                 (b, (b["x"] - 2 - viertel, b["x"] - 2), (b["x"] + 4, b["x"] + 10))):
            if "ecke" in z:
                continue
            zeilen = range(z["y0"] + 3, z["y1"] - 2)
            gut = 0
            for y in zeilen:
                def mittel(l, m, o=y * breite):
                    l, m = max(0, l), min(breite, m)
                    return sum(hell[o + l:o + m]) / (m - l), sum(bunt[o + l:o + m]) / (m - l)
                gut += _sprung(*mittel(*innen), *mittel(*aussen)) >= KANTE_GRUND
            if not zeilen or gut < 0.7 * len(zeilen):
                return False
        return True
    alle = waag | set(neu)

    def oben_zu(a, b):
        """Läuft oben von der einen zur anderen Seite eine Kante, gerade oder gleichlaufend mit der Dachlinie?"""
        steil = abs(a["y0"] - b["y0"]) > 0.6 * (b["x"] - a["x"])
        if _gerade_dazwischen(alle if steil else waag, breite, a, b, "y0", 4) >= ANBAU_OBEN:
            return True
        spalten = range(a["x"] + 1, b["x"])
        hoch = {dach(z) - z["y0"] + d for z in (a, b) for d in range(-4, 5)}
        for h in hoch:
            im_bild = [x for x in spalten if oben.get(x, hoehe) - h >= 6]
            if h >= min_hoch and len(im_bild) >= max(AUFBAU_MIN, len(spalten) / 2) and sum(
                    any((oben.get(x, hoehe) - h + d) * breite + x in alle for d in (-1, 0, 1))
                    for x in im_bild) >= ANBAU_OBEN * len(im_bild):
                return True
        return False

    def eckig(z):
        """Schnurgerade und oben scharf abgewinkelt: Eine Baumkrone ist krumm, und ihre Schulter ist rund."""
        return z["streu"] <= 2 and (z["y0"] <= 8 or any(all(any((z["y0"] + d) * breite + z["x"] + seite * k in alle
                                               for d in range(-3 - k, 4 + k)) for k in (2, 3, 4, 5))
                                       for seite in (-1, 1))) and (
            dach(z) - z["y0"] <= 1.35 * (z["y1"] - z["y0"] + 1))
    kanten = sorted((z for z in _senkrechte(neu, breite, min_hoch) if fuss(z) and eckig(z)), key=lambda z: z["x"])
    funde = []
    for n, a in enumerate(kanten):
        for b in kanten[n + 1:]:
            weite = b["x"] - a["x"]
            hoch = min(a["y1"] - a["y0"], b["y1"] - b["y0"])
            if weite < AUFBAU_MIN or hoch < 0.6 * max(a["y1"] - a["y0"], b["y1"] - b["y0"]) - nah:
                continue
            if oben_zu(a, b) and hebt_ab(a, b):
                x = min(haus_an, key=lambda q: abs(q - (a["x"] + b["x"]) / 2))
                funde.append({"art": ART_VOLUMEN, "in": ids[haus_an[x] * breite + x],
                              "kasten": [a["x"], min(a["y0"], b["y0"]), b["x"], max(a["y1"], b["y1"])]})
                break
    # Bündig mit der Dachecke kann ein Baum dahinter die eine Kante verdecken: Dann genügt die andere, wenn oben
    # eine gerade Kante, gleich geneigt wie das Dach, von ihr bis zur Ecke läuft.
    for z in kanten:
        hoch = dach(z) - z["y0"]
        for x in ecken:
            if sum(y * breite + x in alt for y in range(oben[x] - hoch, oben[x])) < hoch / 3:
                continue                                   # dort wäre die Kante zu sehen
            a, b = sorted((z, {"x": x, "y0": oben[x] - hoch, "y1": oben[x], "ecke": True}), key=lambda e: e["x"])
            if b["x"] - a["x"] >= 2 * AUFBAU_MIN and min(a["y0"], b["y0"]) > 8 and (
                    hebt_ab(a, b) and oben_zu(a, b)):
                funde.append({"art": ART_VOLUMEN, "in": ids[haus_an[x] * breite + x],
                              "kasten": [a["x"], min(a["y0"], b["y0"]), b["x"], max(a["y1"], b["y1"])]})
    return funde


def _zusammen(funde: list) -> list:
    """Funde derselben Art, die sich berühren oder im selben Fenster liegen, zu einem."""
    aus: list[dict] = []
    for f in sorted(funde, key=lambda f: (f["art"], f["kasten"])):
        x0, y0, x1, y1 = f["kasten"]
        for g in aus:
            a0, b0, a1, b1 = g["kasten"]
            if g["art"] == f["art"] and (
                    (f["art"] == ART_TEILUNG and g["in"] == f["in"]) or
                    (f["art"] != ART_TEILUNG and x0 <= a1 + 8 and a0 <= x1 + 8 and y0 <= b1 and b0 <= y1)):
                g["kasten"] = [min(a0, x0), min(b0, y0), max(a1, x1), max(b1, y1)]
                g["anzahl"] += 1
                break
        else:
            aus.append(dict(f, anzahl=1))
    return aus


# ------------------------------------------------------------------ Dachform

FLACH, PULT, SATTEL, ANDERE = "Flachdach", "Pultdach", "Satteldach", "andere Dachform"
FIRST, TRAUFE, ORTGANG, DACHRAND = "First", "Traufe", "Ortgang", "Dachrand"
#: Bis zu dieser Neigung heisst ein Dach flach (Grad); so viel Gefälle braucht auch ein Flachdach.
FLACH_BIS_GRAD = 5.0
#: Eine Dachlinie liegt richtig, wenn so viel von ihr an ihrem Ort steht.
LINIE_DA, LINIE_ANDERSWO, LINIE_DARUEBER = 0.6, 0.7, 0.85
#: So weit neben ihrem Ort wird eine Dachlinie gesucht: Anteil ihrer Länge im Bild.
LINIE_SUCHE = 0.4
LINIE_MIN_PUNKTE = 24
#: Obergrenze dieser Suche, Anteil der Bildbreite. Darüber sucht :func:`_hoch_oben` bis zum Bildrand.
LINIE_SUCHE_BREITE = 0.075
#: Ein Grat, der aus dem Dachrand aufsteigt: Mindestlänge, Mindestanstieg in Bildpunkten, Anteil klarer Stufen.
GRAT_MIN_STUFEN = 8
GRAT_MIN_ANTEIL = 0.2
GRAT_MIN_HOCH = 14
#: Dicht am Dachrand geht der Grat in dessen Kante unter: So viele Stufen darf er bis dorthin verlängert werden.
GRAT_NAH = 3
GRAT_LUECKENLOS = 0.85


def _huelle(punkte: list) -> list:
    """Konvexe Hülle in der Ebene (Monotonkette), ohne Punkte auf den Seiten."""
    punkte = sorted(set(punkte))
    if len(punkte) < 3:
        return punkte

    def halb(folge):
        aus = []
        for p in folge:
            while len(aus) > 1 and ((aus[-1][0] - aus[-2][0]) * (p[1] - aus[-2][1])
                                    - (aus[-1][1] - aus[-2][1]) * (p[0] - aus[-2][0])) <= 1e-4:
                aus.pop()
            aus.append(p)
        return aus[:-1]
    return halb(punkte) + halb(punkte[::-1])


def _normale(ecken) -> tuple:
    """Einheitsnormale und Inhalt eines ebenen Vielecks (Newell)."""
    n = [0.0, 0.0, 0.0]
    for a, b in zip(ecken, [*ecken[1:], ecken[0]]):
        for i, j, k in ((0, 1, 2), (1, 2, 0), (2, 0, 1)):
            n[i] += (a[j] - b[j]) * (a[k] + b[k]) / 2
    inhalt = math.hypot(*n)
    return (tuple(c / inhalt for c in n), inhalt) if inhalt > 1e-9 else ((0.0, 0.0, 0.0), 0.0)


def dachform(flaechen) -> dict | None:
    """Form, Neigung, First und Traufe eines Dachs aus seinen Flächen.

    Args:
        flaechen: je Fläche ihre Ecken der Reihe nach, von aussen gesehen links herum; Welt in Metern, z nach oben.

    Returns:
        ``{form, neigung_grad, first_m, traufe_m, linien: [{art, a, b}]}``; ohne eine nach oben
        gewandte Fläche ``None``.
    """
    oben = [(n, inhalt, ecken) for ecken in flaechen for n, inhalt in [_normale(ecken)] if n[2] > 0.17]
    ebenen: list[dict] = []
    for n, inhalt, ecken in sorted(oben, key=lambda f: -f[1]):
        for e in ebenen:                                   # gleiche Richtung UND gleiche Ebene
            if (sum(a * b for a, b in zip(n, e["n"])) > 0.998
                    and abs(sum(a * (b - c) for a, b, c in zip(e["n"], ecken[0], e["p"]))) < 0.1):
                e["inhalt"] += inhalt
                e["ecken"] += ecken
                break
        else:
            ebenen.append({"n": n, "p": ecken[0], "inhalt": inhalt, "ecken": list(ecken)})
    summe = sum(e["inhalt"] for e in ebenen)
    ebenen = [e for e in ebenen if e["inhalt"] >= 0.05 * summe]
    if not ebenen:
        return None
    for e in ebenen:
        e["grad"] = math.degrees(math.acos(min(1.0, e["n"][2])))
    schraeg = [e for e in ebenen if e["grad"] > FLACH_BIS_GRAD]
    if sum(e["inhalt"] for e in schraeg) < 0.5 * summe:
        form = FLACH
    else:
        richtungen: list[float] = []
        for e in schraeg:
            r = math.degrees(math.atan2(e["n"][1], e["n"][0]))
            if not any(abs((r - q + 180) % 360 - 180) < 20 for q in richtungen):
                richtungen.append(r)
        form = PULT if len(richtungen) == 1 else SATTEL if len(richtungen) == 2 and abs(
            abs((richtungen[0] - richtungen[1] + 180) % 360 - 180) - 180) < 20 else ANDERE
    alle = [p for e in ebenen for p in e["ecken"]]
    hoch, tief = max(p[2] for p in alle), min(p[2] for p in alle)
    linien = []
    for e in ebenen:
        n = e["n"]
        u = (n[1], -n[0], 0.0) if abs(n[0]) + abs(n[1]) > 1e-3 else (1.0, 0.0, 0.0)
        laenge = math.hypot(*u)
        u = tuple(c / laenge for c in u)
        v = (n[1] * u[2] - n[2] * u[1], n[2] * u[0] - n[0] * u[2], n[0] * u[1] - n[1] * u[0])
        orte = {}
        for p in e["ecken"]:
            orte[(round(sum(a * b for a, b in zip(p, u)), 3), round(sum(a * b for a, b in zip(p, v)), 3))] = p
        ring = [orte[k] for k in _huelle(list(orte))]
        for a, b in zip(ring, ring[1:] + ring[:1]):
            if math.dist(a, b) < 0.5:
                continue
            if form == FLACH or e["grad"] <= FLACH_BIS_GRAD:
                art = DACHRAND
            elif min(a[2], b[2]) > hoch - 0.05:
                art = FIRST
            elif abs(a[2] - b[2]) < 0.05:
                art = TRAUFE
            else:
                art = ORTGANG
            if not any({_nah(a, z["a"]), _nah(b, z["b"])} == {True} or {_nah(a, z["b"]), _nah(b, z["a"])} == {True}
                       for z in linien):
                linien.append({"art": art, "a": [round(c, 3) for c in a], "b": [round(c, 3) for c in b]})
    neigung = sum(e["grad"] * e["inhalt"] for e in ebenen) / sum(e["inhalt"] for e in ebenen)
    return {"form": form, "neigung_grad": round(neigung, 1), "first_m": round(hoch, 2), "traufe_m": round(tief, 2),
            "linien": linien}


def _nah(a, b) -> bool:
    return math.dist(a, b) < 0.1


def daecher_vermessen(tabelle, flaechen_je_bauteil: dict) -> None:
    """Jedem Dach der Tabelle seine Dachform (``eintrag["dach"]``).

    Die Form kommt aus allen Dachteilen, die sich berühren: Zwei schräge Platten am selben First
    sind ein Satteldach und nicht zwei Pultdächer. Die Linien bleiben bei ihrem Teil.
    """
    teile = [e for e in tabelle if flaechen_je_bauteil.get(e["index"])]

    def beruehrt(a, b):
        return all(a["box"][0][i] <= b["box"][1][i] + 0.3 and b["box"][0][i] <= a["box"][1][i] + 0.3 for i in range(3))
    for e in teile:
        dach = dachform(flaechen_je_bauteil[e["index"]])
        if dach is None:
            continue
        ganz = dachform([f for t in teile if beruehrt(e, t) for f in flaechen_je_bauteil[t["index"]]])
        e["dach"] = dict(ganz, linien=dach["linien"]) if dach["form"] != FLACH else dach


def _linienprofile(bild, breite, hoehe, a, b, r_minus: int, r_plus: int, stufen: int) -> list:
    """Je Stufe längs der Linie a-b die Farbsprünge quer dazu, von ``-r_minus`` bis ``r_plus``, mit Vorzeichen.

    Positiv zeigt die Querrichtung nach oben im Bild (bei senkrechten Linien nach links).
    """
    hell, bunt = bild
    lang = math.dist(a, b)
    lx, ly = (b[0] - a[0]) / lang, (b[1] - a[1]) / lang
    nx, ny = (ly, -lx) if lx > 0 or (lx == 0 and ly < 0) else (-ly, lx)
    aus = []
    for k in range(stufen):
        t = (k + 0.5) / stufen * lang
        mh, mb = [], []
        for d in range(-r_minus - 2, r_plus + 3):
            h = c = 0.0
            m = 0
            for q in range(-4, 5):
                x = round(a[0] + (t + q) * lx + d * nx)
                y = round(a[1] + (t + q) * ly + d * ny)
                if 0 <= x < breite and 0 <= y < hoehe:
                    h += hell[y * breite + x]
                    c += bunt[y * breite + x]
                    m += 1
            mh.append(h / m if m else None)
            mb.append(c / m if m else None)
        reihe = []
        for j in range(2, len(mh) - 2):
            teile = (mh[j - 2], mh[j - 1], mh[j + 1], mh[j + 2])
            if None in teile:
                reihe.append((0.0, 0.0))
                continue
            boden = sum(teile) / 4 + 30.0
            reihe.append(((teile[0] + teile[1] - teile[2] - teile[3]) / 2 / boden,
                          (mb[j - 2] + mb[j - 1] - mb[j + 1] - mb[j + 2]) / 2 / boden))
        aus.append(reihe)
    return aus


def _klare(profile: list, schwelle: float, glatt: int = 0) -> list[set]:
    """Je Stufe die Abstände, an denen eine klare Kante liegt: stark genug und stärker als die Textur daneben.

    ``glatt`` mittelt so viele Stufen links und rechts mit. Ein Sprung mit gleichem Vorzeichen
    bleibt dabei stehen, Rauschen und Textur heben sich auf.
    """
    aus = []
    for k in range(len(profile)):
        nachbarn = profile[max(0, k - glatt):k + glatt + 1]
        reihe = [max(abs(sum(p[j][0] for p in nachbarn)), abs(sum(p[j][1] for p in nachbarn))) / len(nachbarn)
                 for j in range(len(profile[k]))]
        gut = set()
        for j, s in enumerate(reihe):
            if s >= schwelle and s >= max(reihe[max(0, j - 2):j + 3]):
                daneben = sorted(reihe[max(0, j - 14):max(0, j - 3)] + reihe[j + 4:j + 15])
                if not daneben or s >= KANTE_UEBER_TEXTUR * daneben[len(daneben) // 2]:
                    gut.add(j)
        aus.append(gut)
    return aus


def _beste_gerade(klar: list[set], vorher: list[set], von: int, bis: int, r: int, erlaubt) -> tuple:
    """Die Gerade (Abstand am Anfang, am Ende), auf der die meisten Stufen eine Kante haben: ``(anteil, d0, d1)``.

    Geraden, die schon der Grundrender hat (die Unterkante des Dachs), zählen nicht.
    """
    best = (0.0, 0, 0)
    n = bis - von
    weit = range(-r, r + 1, 2)

    def alt(d0, d1):
        return sum(any(abs(j - r - d0 - (d1 - d0) * (k + 0.5) / n) <= 3 for j in vorher[von + k])
                   for k in range(n)) >= 0.5 * n
    for d0 in weit:
        for d1 in weit:
            if not erlaubt(d0, d1):
                continue
            zahl = 0
            for k in range(n):
                j = round(d0 + (d1 - d0) * (k + 0.5) / n) + r
                g = klar[von + k]
                zahl += j in g or j - 1 in g or j + 1 in g
                if zahl + n - k - 1 <= best[0] * n:
                    break
            if zahl / n > best[0] and not alt(d0, d1):
                best = (zahl / n, d0, d1)
    return best


def _grat(profil: list, vorher: list[set], r: int, versatz: int) -> tuple | None:
    """Eine neue gerade Kante, die aus dem Dachrand aufsteigt: ``(von, bis, d0, d1)`` oder ``None``.

    So beginnt ein aufgemaltes Walm- oder Satteldach: an der Ecke mit einem Grat, der viel kürzer ist
    als der Dachrand. Verlangt werden fast lückenlos klare Sprünge derselben Richtung auf einer
    Geraden. Eine Wolke hat das nicht.
    """
    stufen = len(profil)
    kurz = max(GRAT_MIN_STUFEN, math.ceil(GRAT_MIN_ANTEIL * stufen))
    klar = _klare(profil, KANTE_KI)
    zeichen = {}
    for k in range(stufen):
        for j in klar[k]:
            z = {(kanal, w > 0) for kanal, w in enumerate(profil[k][j]) if abs(w) >= KANTE_KI / 2}
            for q in (j - 1, j, j + 1):
                zeichen.setdefault((k, q), set()).update(z)
    best = None
    for von in range(stufen - kurz + 1):
        for fuss in range(-versatz, 2 * versatz + 7, 2):
            for bis in range(von + kurz, stufen + 1):
                n = bis - von
                for hoch in range(fuss + GRAT_MIN_HOCH, r + 1, 2):
                    if fuss - GRAT_NAH * (hoch - fuss) / n > versatz + 2:
                        continue                           # verlängert trifft sie den Dachrand nicht
                    for d0, d1 in ((fuss, hoch), (hoch, fuss)):
                        zahl: dict = {}
                        offen = n - math.ceil(GRAT_LUECKENLOS * n)
                        neu = 0
                        for k in range(n):
                            q = round(d0 + (d1 - d0) * (k + 0.5) / n) + r
                            z = zeichen.get((von + k, q))
                            if z is None:
                                offen -= 1
                                if offen < 0:
                                    break
                                continue
                            for eins in z:
                                zahl[eins] = zahl.get(eins, 0) + 1
                            neu += not any(abs(j - q) <= 3 for j in vorher[von + k])
                        else:
                            treffer = max(zahl.values(), default=0)
                            if treffer >= GRAT_LUECKENLOS * n and neu >= 0.7 * n and (
                                    best is None or treffer > best[0]):
                                best = (treffer, von, bis, d0, d1)
    return best[1:] if best else None


def _miss_dach(dach: dict, ki, grund, ids, breite: int, hoehe: int, versatz: int) -> dict:
    """First, Traufe, Ortgang und Dachrand im KI-Bild messen, dazu eine Kante über dem Dach suchen.

    Gemessen wird nur, was im Grundrender als Kante zu sehen ist. Danach dreierlei: Die Linie steht
    an ihrem Ort, sie steht anderswo (dann mit ihrer neuen Neigung), oder über dem Dachrand steht
    eine weitere Gerade gegen den Himmel, die der Grundrender nicht hat (ein aufgesetztes Dach).
    """
    aus = []
    for linie in dach["linien"]:
        a, b = linie.get("a_px"), linie.get("b_px")
        if not a or not b:
            continue
        lang = math.dist(a, b)
        eintrag = {"art": linie["art"], "befund": NICHT_MESSBAR, "soll_grad": _steigung(linie, 0, 0)}
        if lang < LINIE_MIN_PUNKTE:
            continue
        stufen = max(8, min(48, int(lang // 6)))
        r = max(10, min(max(120, round(LINIE_SUCHE_BREITE * breite)), round(LINIE_SUCHE * lang)))
        vorher = _klare(_linienprofile(grund, breite, hoehe, a, b, r, r, stufen), KANTE_GRUND, 2)
        sicht = [k for k in range(stufen) if any(abs(j - r) <= 2 for j in vorher[k])]
        if len(sicht) < LINIE_DA * stufen:
            continue                                       # hinten, verdeckt oder ohne Kontrast
        profil = _linienprofile(ki, breite, hoehe, a, b, r, r, stufen)
        am_ort, jetzt = _klare(profil, KANTE_KI, 2), _klare(profil, KANTE_KI)
        anteil = sum(any(abs(j - r) <= versatz for j in am_ort[k]) for k in sicht) / len(sicht)
        eintrag["anteil"] = round(anteil, 2)
        if anteil >= LINIE_DA:
            eintrag.update(befund=GEFUNDEN, ist_grad=eintrag["soll_grad"])
        else:
            # Steht die Linie schon zum Teil an ihrem Ort, ist sie höchstens um eines ihrer Enden gekippt.
            halb = anteil > ANTEIL_FEHLT
            neu, d0, d1 = _beste_gerade(jetzt, vorher, 0, stufen, r, lambda x, y: (
                max(abs(x), abs(y)) > versatz and (not halb or min(abs(x), abs(y)) <= versatz + 2)))
            if _innen(ids, a, b, breite, hoehe, stufen):
                pass                                       # nur Schattierung im selben Bauteil, kein Umriss
            elif neu >= LINIE_ANDERSWO:
                eintrag.update(befund=VERAENDERT, ist_grad=_steigung(linie, d0, d1), versatz_px=[d0, d1])
            elif not halb:
                eintrag["befund"] = FEHLT
        if linie["art"] != ORTGANG and _gegen_himmel(ids, a, b, breite, hoehe, stufen):
            stark = _klare(profil, KANTE_ERFUNDEN)
            for von, bis in ((0, stufen), (0, stufen // 2), (stufen // 2, stufen)):
                hoeher, d0, d1 = _beste_gerade(stark, vorher, von, bis, r,
                                               lambda x, y: min(x, y) >= -versatz and max(x, y) > 2 * versatz + 2)
                if hoeher >= LINIE_DARUEBER:
                    eintrag["darueber"] = {"versatz_px": [d0, d1], "teil": [von / stufen, bis / stufen],
                                           "ist_grad": _steigung(linie, d0, d1, von / stufen, bis / stufen)}
                    break
            else:
                grat = _grat(profil, vorher, r, versatz)
                if grat:
                    von, bis, d0, d1 = grat
                else:
                    oben = _hoch_oben(ki, grund, breite, hoehe, a, b, r, stufen)
                    von, bis, d0, d1 = oben or (0, stufen, 0, 0)
                if grat or oben:
                    eintrag["darueber"] = {"versatz_px": [d0, d1], "teil": [von / stufen, bis / stufen],
                                           "ist_grad": _steigung(linie, d0, d1, von / stufen, bis / stufen)}
        aus.append(eintrag)
    return {"form": dach["form"], "neigung_grad": dach["neigung_grad"], "first_m": dach["first_m"],
            "traufe_m": dach["traufe_m"], **_dachurteil(dach, aus), "linien": aus}


def _hoch_oben(ki, grund, breite: int, hoehe: int, a, b, r: int, stufen: int) -> tuple | None:
    """Eine neue lange gerade Kante höher über dem Dach als ``r``: ``(von, bis, d0, d1)`` oder ``None``.

    Wo die Umgebung frei gerechnet wird, hält den Himmel nichts fest: Ein aufgesetztes Geschoss kann
    beliebig hoch sein. Gesucht wird darum bis zum Bildrand, längs des ganzen Dachrands oder einer Hälfte.
    """
    hoch = int(max(a[1], b[1])) - 4
    if hoch <= r:
        return None
    stark = _klare(_linienprofile(ki, breite, hoehe, a, b, 0, hoch, stufen), KANTE_ERFUNDEN)
    vorher = _klare(_linienprofile(grund, breite, hoehe, a, b, 0, hoch, stufen), KANTE_KI)
    neu = [{j for j in js if not vorher[k].intersection(range(j - 3, j + 4))} for k, js in enumerate(stark)]
    for von, bis in ((0, stufen), (0, stufen // 2), (stufen // 2, stufen)):
        n = bis - von
        rand = max(1, n // 5)                              # 85 % der Stufen: vorn und hinten steht sicher eine
        for k0 in range(von, von + rand):
            for k1 in range(bis - rand, bis):
                for j0 in neu[k0]:
                    for j1 in neu[k1]:
                        je = (j1 - j0) / (k1 - k0)
                        d0, d1 = j0 - je * (k0 - von + 0.5), j1 + je * (bis - k1 - 0.5)
                        if max(d0, d1) <= r or min(d0, d1) < 0:
                            continue
                        fehl = n - math.ceil(LINIE_DARUEBER * n)
                        for k in range(von, bis):
                            j = round(j0 + je * (k - k0))
                            if neu[k].isdisjoint((j - 1, j, j + 1)):
                                fehl -= 1
                                if fehl < 0:
                                    break
                        else:
                            return von, bis, round(d0), round(d1)
    return None


def _innen(ids, a, b, breite, hoehe, stufen) -> bool:
    """Gehört beidseits der Linie alles zum selben Bauteil? Dann zeichnet sie im Bild nur das Licht."""
    lang = math.dist(a, b)
    nx, ny = (b[1] - a[1]) / lang * 5, (a[0] - b[0]) / lang * 5
    gleich = 0
    for k in range(stufen):
        x, y = (a[i] + (b[i] - a[i]) * (k + 0.5) / stufen for i in (0, 1))
        paar = [round(y + v * ny) * breite + round(x + v * nx) for v in (-1, 1)]
        gleich += all(0 <= i < len(ids) for i in paar) and ids[paar[0]] == ids[paar[1]] != 0
    return gleich >= 0.7 * stufen


def _gegen_himmel(ids, a, b, breite, hoehe, stufen) -> bool:
    """Liegt über der Linie kein Bauteil des Hauses?"""
    frei = 0
    for k in range(stufen):
        x = round(a[0] + (b[0] - a[0]) * (k + 0.5) / stufen)
        y = round(a[1] + (b[1] - a[1]) * (k + 0.5) / stufen) - 6
        frei += not (0 <= x < breite and 0 <= y < hoehe) or not ids[y * breite + x]
    return frei >= 0.7 * stufen


def _steigung(linie: dict, d0: float, d1: float, von: float = 0.0, bis: float = 1.0) -> float:
    """Neigung der Linie in Grad, wenn ihre Enden im Bild um ``d0`` und ``d1`` Punkte quer verschoben sind."""
    a, b = linie["a"], linie["b"]
    pa, pb = linie["a_px"], linie["b_px"]
    lang = math.dist(pa, pb)
    quer = max(0.3, abs(pb[0] - pa[0]) / lang)            # Versatz quer zur Linie in Bildhöhe umrechnen
    weit = math.hypot(b[0] - a[0], b[1] - a[1]) * (bis - von)
    je_m = linie["je_m"]
    hub = (b[2] - a[2]) * (bis - von) + d1 / quer / je_m[1] - d0 / quer / je_m[0]
    return round(math.degrees(math.atan2(abs(hub), max(0.01, weit))), 1)


def _dachurteil(dach: dict, linien: list) -> dict:
    gemessen = [z for z in linien if z["befund"] != NICHT_MESSBAR]
    if not gemessen:
        return {"befund": NICHT_MESSBAR, "grund": "keine Dachlinie klar genug zu sehen"}
    for z in gemessen:
        if z["befund"] == VERAENDERT:
            anders = abs(z["ist_grad"] - z["soll_grad"]) >= 2.0
            return {"befund": VERAENDERT, "grund": (
                f"{dach['form']}, {z['art']} " + (f"{z['ist_grad']:.0f}° statt {z['soll_grad']:.0f}°" if anders
                                                   else "verschoben"))}
    for z in gemessen:
        if "darueber" in z:
            ist = z["darueber"]["ist_grad"]
            return {"befund": VERAENDERT, "grund": f"{dach['form']} im Modell, im Bild steht darüber " + (
                f"eine Kante mit {ist:.0f}° statt {z['soll_grad']:.0f}°" if abs(ist - z["soll_grad"]) >= 2.0
                else "eine zweite, gleich geneigte Kante")}
    weg = [z["art"] for z in gemessen if z["befund"] == FEHLT]
    if weg:
        return {"befund": FEHLT if len(weg) == len(gemessen) else VERAENDERT,
                "grund": f"{dach['form']}, nicht im Bild: " + ", ".join(sorted(set(weg)))}
    return {"befund": GEFUNDEN, "grund": f"{dach['form']} {dach['neigung_grad']:.0f}° wie im Modell"}


# ------------------------------------------------------------------ Alles zusammen

def starte_mit_bauteilen(starte=None):
    """Ein ``_starte`` für ``seams.glb_zu_multipass``, das den Runner um den Bauteilpass bittet.

    Ohne diese Bestellung rechnet der Runner wie bisher, und :func:`suche` sagt «nicht gemessen».
    Mit einem eigenen ``_starte`` läuft Blender ohne Herzschlagwache, nur mit Frist.
    """
    from . import seams as _seams  # noqa: PLC0415
    innen = starte or _seams._default_starte

    def starten(cmd, frist):
        if str(_seams.BLENDER_RUNNER) in cmd:
            cmd = [*cmd, "--bauteile"]
        return innen(cmd, frist)

    return starten


def suche(bild_png, bericht: dict, *, maske=None, grund_png=None) -> dict:
    """Jedes Bauteil des Modells im KI-Bild suchen, und was das KI-Bild dazu erfunden hat.

    Args:
        bild_png: das KI-Bild, gleich gross wie der Grundrender.
        bericht: der Bericht aus ``seams.glb_zu_multipass`` (Bauteilpass, Grundrender, Tiefe).
        maske: Bauwerksmaske; ausserhalb wird kein Fenster beurteilt. Ohne sie zählt der Bauteilpass.
        grund_png: ein anderer Grundrender derselben Ansicht als ``bericht["beauty_png"]``.

    Returns:
        ``{gemessen, grund, bestanden, bauteile: [{kennung, art, lage, befund, grund, ort, n_punkte}],
        erfunden: [{art, an, ort, kasten}], ungeklaert: [kennung], dach: [...], vorbehalt}``.
        ``vorbehalt`` ist :data:`VORBEHALT`, sobald gemessen wurde: Er gehört neben jedes «bestanden».
        ``bestanden`` ist ``None``, wenn nicht gemessen wurde oder das Bild offen ist; ``grund`` sagt es.
        ``ungeklaert``: Was der Grundrender klar zeigt und das KI-Bild nicht. Es heisst «nicht messbar», und ohne
        einen Mangel ist das Bild offen, nie bestanden. Verdecktes, zu Kleines und Abgewandtes zählt nicht
        dazu, ebenso Volumen und Sprossen (:data:`ARTEN_OFFEN`).
    """
    def nicht(grund):
        return {"gemessen": False, "grund": grund, "bestanden": None, "bauteile": [], "erfunden": [], "ungeklaert": [],
                "dach": [], "vorbehalt": None}
    if not bericht.get("bauteil_id_png"):
        return nicht(bericht.get("bauteil_grund") or "Der Lauf hat keinen Bauteilpass.")
    try:
        kennung, breite, hoehe = bildlesen.lies_png_farben(bericht["bauteil_id_png"])
        ki, *mass = bildlesen.lies_png_farben(str(bild_png))
        grund, *mass_g = bildlesen.lies_png_farben(str(grund_png or bericht["beauty_png"]))
    except (OSError, ValueError, KeyError) as fehler:
        return nicht(f"Ein Bild ist nicht lesbar ({type(fehler).__name__}).")
    if tuple(mass) != (breite, hoehe) or tuple(mass_g) != (breite, hoehe):
        return nicht(f"KI-Bild {mass[0]} x {mass[1]}, Bauteilpass {breite} x {hoehe}: nicht dieselbe Grösse.")
    tabelle = {tuple(e["farbe_srgb_8bit"]): e for e in bericht["bauteil_tabelle"]}
    nummern = {f: e["index"] for f, e in tabelle.items()}
    alle = [nummern.get(f, 0) for f in kennung]
    arten = {e["index"]: e["art"] for e in tabelle.values()}
    haus = {k for k, a in arten.items() if a != ART_UMGEBUNG}
    kasten = _kasten(alle, haus, breite, hoehe)
    if kasten is None:
        return nicht("Kein Bauteil des Hauses ist im Bild.")
    tiefe = _tiefe(bericht, breite * hoehe)

    x0, y0, x1, y1 = kasten
    b, h = x1 - x0, y1 - y0
    ids = _schneide(alle, breite, kasten)
    nah = None if tiefe is None else _schneide(tiefe, breite, kasten)
    ki2, grund2 = _zweikanal(ki, breite, kasten), _zweikanal(grund, breite, kasten)
    versatz = max(2, round(VERSATZ_ANTEIL * breite))
    weit = versatz + 9
    orte, punkte, schmal = _orte(ids, b)
    umrisse = _umrisse(ids, nah, arten, b, h, RAND, punkte)
    daecher = {e["index"]: _miss_dach(_verschoben(e["dach"], x0, y0), ki2, grund2, ids, b, h, versatz)
               for e in tabelle.values() if e.get("dach") and e["index"] in orte}
    glas = _glasurteile(ki, grund, kennung, alle, arten, bericht, maske, breite)
    hauskasten = _kasten(alle, haus, breite, hoehe, 0)
    neues, schmaler = _erfundene(ki2, grund2, ids, arten, b, h, RAND, versatz, hauskasten[3] - hauskasten[1])
    bauteile = []
    for e in sorted(tabelle.values(), key=lambda e: e["index"]):
        k = e["index"]
        if e["art"] == ART_UMGEBUNG:
            continue
        ort = orte.get(k)
        if ort is None:
            befund, grund_satz = NICHT_MESSBAR, "in dieser Ansicht nicht zu sehen"
        else:
            seiten = _miss_umriss(umrisse.get(k, {}), ki2, grund2, b, versatz, weit)
            befund, grund_satz = _urteil(e["art"], seiten, schmal[k])
            if befund in (FEHLT, VERAENDERT):
                schub = _versetzt(e["art"], umrisse[k], ki2, grund2, b, h, ort, versatz, weit)
                if schub:
                    n, wohin = max((abs(schub[0]), "rechts" if schub[0] > 0 else "links"),
                                   (abs(schub[1]), "unten" if schub[1] > 0 else "oben"))
                    befund, grund_satz = VERAENDERT, f"steht {n} Bildpunkte weiter {wohin}"
            ort = [ort[0] + x0, ort[1] + y0, ort[2] + x0, ort[3] + y0]
            if k in glas and befund in (GEFUNDEN, NICHT_MESSBAR):
                befund, grund_satz = VERAENDERT, glas[k]
            if k in schmaler and befund in (GEFUNDEN, NICHT_MESSBAR):
                befund, grund_satz = VERAENDERT, f"das Glas ist {schmaler[k]} Bildpunkte schmaler"
            d = daecher.get(k)
            if d and d["befund"] in (VERAENDERT, FEHLT) and befund != FEHLT:
                befund, grund_satz = d["befund"], d["grund"]
            elif d and d["befund"] == GEFUNDEN and befund in (VERAENDERT, NICHT_MESSBAR):
                befund, grund_satz = GEFUNDEN, d["grund"]  # längs der ganzen Linie misst es genauer als je Stück
        bauteile.append({"kennung": e["kennung"], "art": e["art"], "lage": e["lage"], "befund": befund,
                         "grund": grund_satz, "ort": ort, "n_punkte": punkte.get(k, 0)})
    namen = {e["index"]: e["kennung"] for e in tabelle.values()}
    nummer = {n: k for k, n in namen.items()}
    # Was der Grundrender klar zeigt und das KI-Bild nicht, darf kein Bild bestehen lassen: Es bleibt offen.
    ungeklaert = [t["kennung"] for t in bauteile if t["art"] in ARTEN_OFFEN and t["befund"] == NICHT_MESSBAR and (
        t["grund"] in (KI_SCHWACH, KI_EINE_SEITE) or t["art"] == ART_OEFFNUNG and _flaeche_weg(
            ki2, grund2, ids, arten, b, h, nummer[t["kennung"]], orte, punkte))]
    erfunden = []
    for f in neues:
        q = [f["kasten"][0] + x0, f["kasten"][1] + y0, f["kasten"][2] + x0, f["kasten"][3] + y0]
        lage = fenster_bauteile._lage_in_worten(                                             # noqa: SLF001
            dict(zip(("x0", "y0", "x1", "y1"), q)), breite, hoehe)
        erfunden.append({"art": f["art"], "an": namen[f["in"]], "ort": f"{lage}, an {namen[f['in']]}", "kasten": q,
                         "anzahl": f["anzahl"]})
    treu = (not erfunden and all(t["befund"] in (GEFUNDEN, NICHT_MESSBAR) for t in bauteile)
            and any(t["befund"] == GEFUNDEN for t in bauteile))
    offen = treu and bool(ungeklaert)
    return {"gemessen": True, "grund": f"offen, bitte ansehen: {', '.join(ungeklaert)}" if offen else None,
            "bestanden": None if offen else treu,
            "bauteile": bauteile, "erfunden": erfunden, "ungeklaert": ungeklaert, "vorbehalt": VORBEHALT,
            "dach": [dict(d, kennung=namen[k]) for k, d in daecher.items()]}


#: So viel Rand bleibt um jeden Punkt, damit die Profile im Ausschnitt liegen.
RAND = 20


def _rand_mindestens(breite: int) -> int:
    """So weit neben dem Haus wird mindestens gesucht: «Umriss halten» gibt dort bis 47 Bildpunkte frei."""
    return max(48, round(0.03 * breite))


def _kasten(ids, haus: set, breite: int, hoehe: int, rand: int = RAND + 4):
    """Der Ausschnitt um das Haus: der ganze Himmel darüber, seitlich Platz für einen Anbau."""
    zeilen = [y for y in range(hoehe) if not haus.isdisjoint(ids[y * breite:(y + 1) * breite])]
    if not zeilen:
        return None
    x0, x1 = breite, 0
    for y in zeilen:
        zeile = ids[y * breite:(y + 1) * breite]
        links = next(x for x, k in enumerate(zeile) if k in haus)
        rechts = breite - next(x for x, k in enumerate(reversed(zeile)) if k in haus)
        x0, x1 = min(x0, links), max(x1, rechts)
    if not rand:
        return (x0, zeilen[0], x1, zeilen[-1] + 1)
    mehr = max((zeilen[-1] - zeilen[0]) // 2, _rand_mindestens(breite))
    return (max(0, x0 - rand - mehr), 0, min(breite, x1 + rand + mehr),
            min(hoehe, zeilen[-1] + 1 + rand))


def _schneide(werte, breite, kasten) -> list:
    x0, y0, x1, y1 = kasten
    return [w for y in range(y0, y1) for w in werte[y * breite + x0:y * breite + x1]]


def _tiefe(bericht: dict, n: int):
    """Tiefe in Metern je Bildpunkt; ``None``, wo keine Fläche ist, und im Ganzen, wenn sie fehlt."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")                # Hintergrund und Fernstes sind hier gleich gut
            roh = bildlesen.tiefen_aus_png(bericht["depth_png"], bericht["depth_normalisierung"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return [None if t == math.inf else t for t in roh] if len(roh) == n else None


def _orte(ids, breite) -> tuple[dict, dict, dict]:
    """Je Bauteil sein Kasten im Bild, seine Punktzahl und seine mittlere schmale Seite."""
    orte, punkte, reihen, spalten = {}, {}, {}, {}
    for i, k in enumerate(ids):
        if not k:
            continue
        y, x = divmod(i, breite)
        o = orte.get(k)
        if o is None:
            orte[k] = [x, y, x + 1, y + 1]
        else:
            o[0], o[2], o[3] = min(o[0], x), max(o[2], x + 1), y + 1
        punkte[k] = punkte.get(k, 0) + 1
        reihen.setdefault(k, set()).add(y)
        spalten.setdefault(k, set()).add(x)
    return orte, punkte, {k: punkte[k] / max(len(reihen[k]), len(spalten[k])) for k in orte}


def _verschoben(dach: dict, x0: int, y0: int) -> dict:
    return dict(dach, linien=[dict(z, **{s: [z[s][0] - x0, z[s][1] - y0] for s in ("a_px", "b_px") if z.get(s)})
                              for z in dach["linien"]])


def _glasurteile(ki, grund, kennung, ids, arten, bericht, maske, breite) -> dict:
    """Fenster, die :mod:`fenster_bauteile` für übermalt hält: ``{index: satz}``.

    Der Bauteilpass sagt, welches Fenster; das Glas darin sagt der Material-ID-Pass.
    """
    glasfarben = varianten.glasfarben(bericht.get("material_id_tabelle"))
    if not glasfarben or not bericht.get("material_id_png"):
        return {}
    try:
        stoff, b, _ = bildlesen.lies_png_farben(bericht["material_id_png"])
    except (OSError, ValueError):
        return {}
    if b != breite or len(stoff) != len(ids):
        return {}
    glas = {k for k, a in arten.items() if a == ART_OEFFNUNG}
    umgebung = {k for k, a in arten.items() if a == ART_UMGEBUNG}
    return fenster_bauteile.uebermalte_oeffnungen(
        ki, grund, stoff, ids, oeffnungen=glas, umgebung=umgebung, glas=glasfarben, maske=maske, breite=breite)
