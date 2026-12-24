"""Die drei synthetischen Häuser der Vergleichstafel (A1803): glb, Kamera und Prompt.

Frei erfunden (Regel 3), im Repo erzeugbar, reine stdlib. Jedes Bauteil ist ein eigener Knoten
mit eigenem Namen (``Fenster_Sued_EG_1_Rahmen``) und benanntem Material; Öffnungen sind echte
Löcher in der Wand, weil die Wand um sie herum aus Quadern zusammengesetzt ist.

Gebaut wird in Metern mit Z oben und Süden bei kleinem y; geschrieben wird glTF (Y oben).

Der Prompt kommt nur aus der glb (Knotennamen und Materialien), damit Weg A «Prompt aus den
Modelldaten» heissen darf. Er ist für dieselbe Datei immer derselbe.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import struct
from pathlib import Path

#: Material → (Grundfarbe RGBA linear, Rauheit, englisches Wort für den Prompt).
STOFFE = {
    "Putz_Hell": ((0.78, 0.75, 0.69, 1.0), 0.9, "light plaster"),
    "Sichtbeton": ((0.42, 0.42, 0.41, 1.0), 0.8, "exposed concrete"),
    "Holz_Laerche": ((0.42, 0.24, 0.12, 1.0), 0.7, "larch wood"),
    "Ziegel_Rot": ((0.36, 0.11, 0.06, 1.0), 0.8, "red clay tiles"),
    "Metall_Dunkel": ((0.06, 0.06, 0.07, 1.0), 0.4, "dark metal"),
    "Glas_Klar": ((0.10, 0.15, 0.18, 1.0), 0.05, "clear glass"),
    "Kies_Weg": ((0.45, 0.42, 0.37, 1.0), 1.0, "gravel"),
    "Gelaende_Wiese": ((0.12, 0.22, 0.05, 1.0), 1.0, "meadow"),
    "Baum_Laub": ((0.06, 0.16, 0.03, 1.0), 1.0, "trees"),
    "Baum_Stamm": ((0.13, 0.08, 0.04, 1.0), 1.0, None),
}


class Bau:
    """Sammelt je Knoten Dreiecke mit einem Material und schreibt daraus eine glb."""

    def __init__(self):
        self.knoten: list[tuple[str, str, list]] = []

    def teil(self, name, stoff, dreiecke):
        if stoff not in STOFFE:
            raise ValueError(f"unbekanntes Material {stoff!r}")
        if any(k[0] == name for k in self.knoten):
            raise ValueError(f"Knoten {name!r} doppelt")
        self.knoten.append((name, stoff, list(dreiecke)))

    def quader(self, name, stoff, *boxen):
        self.teil(name, stoff, [d for lo, hi in boxen for d in quader(lo, hi)])

    def glb(self) -> bytes:
        stoffe = sorted({s for _, s, _ in self.knoten})
        teile, versatz = [], 0
        views, accessors, meshes, nodes = [], [], [], []
        for name, stoff, dreiecke in self.knoten:
            punkte, normalen = [], []
            for a, b, c in dreiecke:
                n = _normale(a, b, c)
                punkte += [a, b, c]
                normalen += [n, n, n]
            punkte = [(x, z, -y) for x, y, z in punkte]            # Z oben → Y oben
            normalen = [(x, z, -y) for x, y, z in normalen]
            for werte, grenzen in ((punkte, True), (normalen, False)):
                roh = b"".join(struct.pack("<fff", *p) for p in werte)
                views.append({"buffer": 0, "byteOffset": versatz, "byteLength": len(roh)})
                acc = {"bufferView": len(views) - 1, "componentType": 5126,
                       "count": len(werte), "type": "VEC3"}
                if grenzen:
                    f32 = [struct.unpack("<fff", struct.pack("<fff", *p)) for p in werte]
                    acc["min"] = [min(p[i] for p in f32) for i in range(3)]
                    acc["max"] = [max(p[i] for p in f32) for i in range(3)]
                accessors.append(acc)
                teile.append(roh)
                versatz += len(roh)
            meshes.append({"name": name, "primitives": [{
                "attributes": {"POSITION": len(accessors) - 2, "NORMAL": len(accessors) - 1},
                "material": stoffe.index(stoff)}]})
            nodes.append({"name": name, "mesh": len(meshes) - 1})
        binaer = b"".join(teile)
        kopf = {
            "asset": {"version": "2.0", "generator": "visbox werkzeuge/vergleich/haeuser.py"},
            "scene": 0, "scenes": [{"nodes": list(range(len(nodes)))}],
            "nodes": nodes, "meshes": meshes, "accessors": accessors, "bufferViews": views,
            "buffers": [{"byteLength": len(binaer)}],
            "materials": [{"name": s, "doubleSided": True, "pbrMetallicRoughness": {
                "baseColorFactor": list(STOFFE[s][0]), "metallicFactor": 0.0,
                "roughnessFactor": STOFFE[s][1]}} for s in stoffe],
        }
        js = json.dumps(kopf, separators=(",", ":"), sort_keys=True).encode()
        js += b" " * (-len(js) % 4)
        binaer += b"\0" * (-len(binaer) % 4)
        return (struct.pack("<III", 0x46546C67, 2, 28 + len(js) + len(binaer))
                + struct.pack("<II", len(js), 0x4E4F534A) + js
                + struct.pack("<II", len(binaer), 0x004E4942) + binaer)


def _normale(a, b, c):
    u = [b[i] - a[i] for i in range(3)]
    v = [c[i] - a[i] for i in range(3)]
    n = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
    laenge = math.sqrt(sum(k * k for k in n)) or 1.0
    return tuple(k / laenge for k in n)


def _viereck(a, b, c, d):
    return [(a, b, c), (a, c, d)]


def quader(lo, hi):
    (x0, y0, z0), (x1, y1, z1) = lo, hi
    if not (x0 < x1 and y0 < y1 and z0 < z1):
        raise ValueError(f"leerer Quader {lo} {hi}")
    return prisma([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], z0, z1)


def prisma(grund, z0, z1):
    """Senkrechtes Prisma über einem konvexen Grundriss (gegen den Uhrzeiger)."""
    unten = [(x, y, z0) for x, y in grund]
    oben = [(x, y, z1) for x, y in grund]
    aus = []
    for i in range(1, len(grund) - 1):
        aus += [(oben[0], oben[i], oben[i + 1]), (unten[0], unten[i + 1], unten[i])]
    for i in range(len(grund)):
        j = (i + 1) % len(grund)
        aus += _viereck(unten[i], unten[j], oben[j], oben[i])
    return aus


def profil_y(profil, y0, y1):
    """Ein konvexes Profil in x/z (gegen den Uhrzeiger, von Süden gesehen), gezogen von y0 bis y1."""
    vorn = [(x, y0, z) for x, z in profil]
    hinten = [(x, y1, z) for x, z in profil]
    aus = []
    for i in range(1, len(profil) - 1):
        aus += [(vorn[0], vorn[i], vorn[i + 1]), (hinten[0], hinten[i + 1], hinten[i])]
    for i in range(len(profil)):
        j = (i + 1) % len(profil)
        aus += _viereck(vorn[j], vorn[i], hinten[i], hinten[j])
    return aus


def kegel(mitte, radius, z0, z1, n=14):
    cx, cy = mitte
    ring = [(cx + radius * math.cos(2 * math.pi * i / n),
             cy + radius * math.sin(2 * math.pi * i / n), z0) for i in range(n)]
    return [d for i in range(n) for d in (
        (ring[i], ring[(i + 1) % n], (cx, cy, z1)), ((cx, cy, z0), ring[(i + 1) % n], ring[i]))]


def baum(bau, nr, x, y, z, hoehe):
    r = hoehe * 0.035
    bau.quader(f"Baum_Stamm_{nr}", "Baum_Stamm",
               ((x - r, y - r, z - 0.3), (x + r, y + r, z + hoehe * 0.35)))
    bau.teil(f"Baum_Laub_{nr}", "Baum_Laub",
             kegel((x, y), hoehe * 0.26, z + hoehe * 0.22, z + hoehe * 0.72)
             + kegel((x, y), hoehe * 0.19, z + hoehe * 0.50, z + hoehe))


#: Seite → (Achse der Wandlänge, Vorzeichen der Aussenrichtung quer dazu).
SEITEN = {"Sued": ("x", -1), "Nord": ("x", 1), "West": ("y", -1), "Ost": ("y", 1)}


def wand(bau, name, seite, stoff, *, aussen, s0, s1, z0, z1, dicke=0.35, oeffnungen=()):
    """Wand mit echten Öffnungen: ein Raster aus Quadern, die Löcher bleiben leer.

    ``aussen`` ist die Lage der Aussenfläche quer zur Wand, ``s0``/``s1`` Anfang und Ende
    entlang der Wand. Eine Öffnung ist ``(name, s0, s1, z0, z1, art, teilung)``; ``art`` ist
    ``Fenster`` oder ``Tuer``, ``teilung`` die Zahl der Felder.
    """
    achse, richtung = SEITEN[seite]

    def box(a0, a1, h0, h1, t0, t1):
        """Tiefe ``t`` zählt von der Aussenfläche nach innen."""
        q0, q1 = sorted((aussen - richtung * t0, aussen - richtung * t1))
        return (((a0, q0, h0), (a1, q1, h1)) if achse == "x" else ((q0, a0, h0), (q1, a1, h1)))

    laengen = sorted({s0, s1, *(v for o in oeffnungen for v in o[1:3])})
    hoehen = sorted({z0, z1, *(v for o in oeffnungen for v in o[3:5])})
    if laengen[0] < s0 or laengen[-1] > s1 or hoehen[0] < z0 or hoehen[-1] > z1:
        raise ValueError(f"{name}: Öffnung ausserhalb der Wand")
    felder = [box(a0, a1, h0, h1, 0, dicke)
              for a0, a1 in zip(laengen, laengen[1:]) for h0, h1 in zip(hoehen, hoehen[1:])
              if not any(o[1] <= a0 and a1 <= o[2] and o[3] <= h0 and h1 <= o[4]
                         for o in oeffnungen)]
    bau.quader(name, stoff, *felder)
    for on, a0, a1, h0, h1, art, teilung in oeffnungen:
        r, t0, t1 = 0.09, 0.12, 0.22                      # Rahmenbreite, Lage in der Leibung
        kn = f"{art}_{seite}_{on}"
        bau.quader(f"{kn}_Rahmen", "Holz_Laerche",
                   box(a0, a1, h0, h0 + r, t0, t1), box(a0, a1, h1 - r, h1, t0, t1),
                   box(a0, a0 + r, h0 + r, h1 - r, t0, t1), box(a1 - r, a1, h0 + r, h1 - r, t0, t1))
        if art == "Tuer":
            bau.quader(f"{kn}_Blatt", "Holz_Laerche", box(a0 + r, a1 - r, h0 + r, h1 - r, 0.15, 0.20))
            continue
        bau.quader(f"{kn}_Glas", "Glas_Klar", box(a0 + r, a1 - r, h0 + r, h1 - r, 0.17, 0.19))
        for i in range(1, teilung):
            m = a0 + (a1 - a0) * i / teilung
            bau.quader(f"{kn}_Sprosse_{i}", "Holz_Laerche",
                       box(m - 0.04, m + 0.04, h0 + r, h1 - r, 0.13, 0.215))


def satteldach() -> bytes:
    b = Bau()
    b.quader("Gelaende_Platte", "Gelaende_Wiese", ((-40, -30, -0.6), (40, 50, 0.0)))
    b.quader("Weg_Kies", "Kies_Weg", ((1.6, -30, -0.05), (3.4, -0.02, 0.03)))
    hoch, first, breite, tiefe = 5.4, 9.0, 11.0, 8.0
    wand(b, "Wand_Sued", "Sued", "Putz_Hell", aussen=0.0, s0=0, s1=breite, z0=0, z1=hoch, oeffnungen=(
        ("EG_1", 4.6, 6.4, 0.9, 2.3, "Fenster", 2), ("EG_2", 7.8, 9.6, 0.9, 2.3, "Fenster", 2),
        ("Haus", 2.0, 3.0, 0.02, 2.3, "Tuer", 1),
        ("OG_1", 1.5, 2.9, 3.4, 4.7, "Fenster", 2), ("OG_2", 4.8, 6.2, 3.4, 4.7, "Fenster", 2),
        ("OG_3", 8.0, 9.4, 3.4, 4.7, "Fenster", 2)))
    wand(b, "Wand_Nord", "Nord", "Putz_Hell", aussen=tiefe, s0=0, s1=breite, z0=0, z1=hoch)
    for seite, x in (("Ost", breite), ("West", 0.0)):
        wand(b, f"Wand_{seite}", seite, "Putz_Hell", aussen=x, s0=0.35, s1=tiefe - 0.35, z0=0, z1=hoch,
             oeffnungen=(("EG_1", 2.6, 5.4, 0.3, 2.3, "Fenster", 3),
                         ("OG_1", 3.1, 4.9, 3.4, 4.7, "Fenster", 2)))
        x0, x1 = sorted((x, x - 0.35 if seite == "Ost" else x + 0.35))
        b.teil(f"Giebel_{seite}", "Putz_Hell",
               _profil_x([(0, hoch), (tiefe, hoch), (tiefe / 2, first)], x0, x1))
    # Dachflächen mit Vorsprung: je eine Platte, der First liegt entlang x.
    u, d, vor = 0.6, 0.28, 0.5
    neig = (first - hoch) / (tiefe / 2)
    for name, y0 in (("Dach_Sued", -u), ("Dach_Nord", tiefe + u)):
        trauf = hoch - neig * u
        profil = [(y0, trauf), (tiefe / 2, first), (tiefe / 2, first + d), (y0, trauf + d)]
        b.teil(name, "Ziegel_Rot", _profil_x(profil, -vor, breite + vor))
    b.quader("Kamin", "Sichtbeton", ((7.6, 4.7, 8.0), (8.4, 5.5, 10.2)))
    for nr, (x, y, h) in enumerate(((-7.6, 2.3, 8.5), (13.6, 9.6, 6.5), (-14.0, 9.0, 11.0)), 1):
        baum(b, nr, x, y, 0.0, h)
    return b.glb()


def _profil_x(profil, x0, x1):
    """Ein Profil in y/z, gezogen von x0 bis x1."""
    return [tuple((p[1], p[0], p[2]) for p in d) for d in profil_y(profil, x0, x1)]


def vordach() -> bytes:
    b = Bau()
    b.quader("Gelaende_Platte", "Gelaende_Wiese", ((-40, -30, -0.6), (44, 50, 0.0)))
    b.quader("Vorplatz", "Kies_Weg", ((-0.5, -7.0, -0.05), (10.5, -0.02, 0.04)))
    breite, tiefe, hoch = 14.0, 9.0, 6.6
    wand(b, "Wand_Sued", "Sued", "Sichtbeton", aussen=0.0, s0=0, s1=breite, z0=0, z1=hoch, oeffnungen=(
        ("EG_1", 1.0, 4.2, 0.1, 2.7, "Fenster", 3), ("Haus", 5.2, 6.4, 0.05, 2.7, "Tuer", 1),
        ("EG_2", 7.2, 9.4, 0.1, 2.7, "Fenster", 2), ("EG_3", 11.2, 13.0, 0.9, 2.7, "Fenster", 2),
        ("OG_1", 1.0, 3.0, 4.2, 5.7, "Fenster", 2), ("OG_2", 4.4, 6.4, 4.2, 5.7, "Fenster", 2),
        ("OG_3", 7.8, 9.8, 4.2, 5.7, "Fenster", 2), ("OG_4", 11.2, 13.2, 4.2, 5.7, "Fenster", 2)))
    wand(b, "Wand_Nord", "Nord", "Sichtbeton", aussen=tiefe, s0=0, s1=breite, z0=0, z1=hoch)
    for seite, x in (("Ost", breite), ("West", 0.0)):
        wand(b, f"Wand_{seite}", seite, "Sichtbeton", aussen=x, s0=0.35, s1=tiefe - 0.35, z0=0, z1=hoch,
             oeffnungen=(("EG_1", 2.0, 4.4, 0.9, 2.7, "Fenster", 2),
                         ("OG_1", 2.0, 4.4, 4.2, 5.7, "Fenster", 2),
                         ("OG_2", 5.6, 7.2, 4.2, 5.7, "Fenster", 2)))
    b.quader("Dach_Platte", "Metall_Dunkel", ((-0.35, -0.35, hoch), (breite + 0.35, tiefe + 0.35, hoch + 0.35)))
    b.quader("Vordach_Platte", "Metall_Dunkel", ((0.2, -4.2, 3.15), (10.2, -0.001, 3.45)))
    for nr, x in enumerate((0.6, 3.6, 6.8, 9.8), 1):
        b.quader(f"Stuetze_{nr}", "Metall_Dunkel", ((x - 0.11, -3.95, 0.04), (x + 0.11, -3.73, 3.15)))
    for nr, (x, y, h) in enumerate(((-10.6, 1.4, 9.0), (16.6, 11.2, 7.5), (-15.0, 11.0, 12.0)), 1):
        baum(b, nr, x, y, 0.0, h)
    return b.glb()


def am_hang() -> bytes:
    """Eigener Nachbau eines Hauses am Hang: das Gelände steigt nach Norden, das Sockelgeschoss
    steht vorn frei, davor eine Terrasse mit Stützmauer."""
    b = Bau()

    def hang(y):
        return 0.0 if y <= 0 else min(3.0, y * 3.0 / 9.0)

    b.teil("Gelaende_Hang", "Gelaende_Wiese", _profil_x(
        [(-32, -1.0), (52, -1.0), (52, 3.0), (9, 3.0), (0, 0.0), (-32, 0.0)], -40, 50))
    breite, tiefe = 12.0, 9.0
    wand(b, "Sockel_Sued", "Sued", "Sichtbeton", aussen=0.0, s0=0, s1=breite, z0=0, z1=3.0, oeffnungen=(
        ("UG_1", 1.0, 3.6, 0.1, 2.4, "Fenster", 2), ("Haus", 5.0, 6.1, 0.05, 2.4, "Tuer", 1),
        ("UG_2", 8.0, 11.0, 0.1, 2.4, "Fenster", 3)))
    for seite, x in (("Ost", breite), ("West", 0.0)):
        wand(b, f"Sockel_{seite}", seite, "Sichtbeton", aussen=x, s0=0.35, s1=tiefe, z0=0, z1=3.0,
             oeffnungen=(("UG_1", 0.9, 2.5, 1.1, 2.4, "Fenster", 1),))
    wand(b, "Wand_Sued", "Sued", "Holz_Laerche", aussen=-1.2, s0=0, s1=breite, z0=3.0, z1=6.2, oeffnungen=(
        ("OG_1", 0.8, 4.0, 3.4, 5.6, "Fenster", 3), ("OG_2", 5.0, 7.0, 3.9, 5.6, "Fenster", 2),
        ("OG_3", 8.0, 11.2, 3.4, 5.6, "Fenster", 3)))
    wand(b, "Wand_Nord", "Nord", "Holz_Laerche", aussen=tiefe, s0=0, s1=breite, z0=3.0, z1=6.2)
    for seite, x in (("Ost", breite), ("West", 0.0)):
        wand(b, f"Wand_{seite}", seite, "Holz_Laerche", aussen=x, s0=-0.85, s1=tiefe - 0.35, z0=3.0, z1=6.2,
             oeffnungen=(("OG_1", 0.4, 2.4, 3.9, 5.6, "Fenster", 2),
                         ("OG_2", 4.6, 6.8, 3.9, 5.6, "Fenster", 2)))
    b.quader("Decke_Auskragung", "Sichtbeton", ((0, -1.2, 2.8), (breite, 0, 3.0)))
    b.quader("Dach_Platte", "Metall_Dunkel", ((-0.6, -1.9, 6.2), (breite + 0.6, tiefe + 0.5, 6.5)))
    b.quader("Terrasse", "Sichtbeton", ((-1.0, -5.5, -0.4), (breite + 1.0, -0.02, 0.05)))
    b.quader("Stuetzmauer", "Sichtbeton", ((breite + 1.0, -5.5, -0.4), (breite + 1.35, 2.2, 1.0)))
    for nr, (x, y, h) in enumerate(((-8.6, 2.2, 8.0), (15.7, 4.9, 6.5), (-13.0, 9.0, 11.0)), 1):
        baum(b, nr, x, y, hang(y), h)
    return b.glb()


#: Die Häuser. Kamera in Weltkoordinaten der glb (Y oben), so wie die Bestellung sie nimmt.
HAEUSER = {
    "am-hang": {
        "titel": "Haus am Hang", "bau": am_hang, "form": "house on a slope",
        "kamera": {"position": [22.0, 2.2, 20.0], "target": [6.2, 3.1, -2.5], "fov": 44.0},
        "herkunft": "eigener Nachbau, frei erfunden",
        # Für die vorhandene Datei am Gerät (``--haus-glb am-hang=…``): Standpunkt der Läufe vom
        # 24.10.2026, engerer Bildwinkel, damit das Haus die Bildbreite füllt.
        "kamera_geraet": {"position": [23.869, 1.7, 38.237], "target": [-0.71, 3.0, 3.1345], "fov": 38.0},
    },
    "satteldach": {
        "titel": "Haus mit Satteldach", "bau": satteldach, "form": "house",
        "kamera": {"position": [21.0, 1.9, 17.5], "target": [5.6, 4.0, -3.0], "fov": 44.0},
        "herkunft": "frei erfunden",
    },
    "vordach": {
        "titel": "Haus mit Vordach und Stützen", "bau": vordach,
        "form": "two-storey house with an entrance canopy",
        "kamera": {"position": [23.0, 1.9, 19.0], "target": [7.0, 3.0, -2.5], "fov": 50.0},
        "herkunft": "frei erfunden",
    },
}


def lies_kopf(glb: bytes) -> dict:
    """Der JSON-Kopf einer glb."""
    if len(glb) < 20 or glb[:4] != b"glTF":
        raise ValueError("keine glb-Datei")
    laenge, art = struct.unpack("<II", glb[12:20])
    if art != 0x4E4F534A:
        raise ValueError("glb ohne JSON-Kopf an erster Stelle")
    return json.loads(glb[20:20 + laenge])


_BAUM = re.compile(r"^(Baum|Hecke|Strauch|Busch)(_|$)")


def ohne_baeume(glb: bytes) -> tuple[bytes, list[str]]:
    """Die glb ohne ihre Stellvertreterbäume und deren Namen; alles andere bleibt Punkt für Punkt gleich.

    Die KI hält fest, was in der Tiefe steht: Ein Kegel bleibt ein Kegel (O-20261224-09). Bäume
    kommen darum nur noch als Wort in den Prompt.
    """
    kopf = lies_kopf(glb)
    knoten = kopf.get("nodes", [])
    weg = {i for i, k in enumerate(knoten) if _BAUM.match(k.get("name", ""))}
    if not weg:
        return glb, []
    if any(set(knoten[i].get("children", ())) - weg for i in weg) or kopf.get("skins") or kopf.get("animations"):
        raise ValueError("An einem Baum hängt noch etwas anderes; so lässt er sich nicht weglassen.")
    namen = [knoten[i]["name"] for i in sorted(weg)]

    def rest(liste, bleibt):
        neu = {alt: nr for nr, alt in enumerate(sorted(bleibt))}
        return [liste[i] for i in sorted(bleibt)], neu
    kopf["nodes"], nr = rest(knoten, set(range(len(knoten))) - weg)
    for traeger, feld in [(k, "children") for k in kopf["nodes"]] + [(s, "nodes") for s in kopf.get("scenes", [])]:
        if feld in traeger:
            traeger[feld] = [nr[i] for i in traeger[feld] if i in nr]
            if not traeger[feld]:
                del traeger[feld]
    kopf["meshes"], nr = rest(kopf["meshes"], {k["mesh"] for k in kopf["nodes"] if "mesh" in k})
    for k in kopf["nodes"]:
        if "mesh" in k:
            k["mesh"] = nr[k["mesh"]]
    teile = [p for m in kopf["meshes"] for p in m["primitives"] if "material" in p]
    if teile:
        kopf["materials"], nr = rest(kopf["materials"], {p["material"] for p in teile})
        for p in teile:
            p["material"] = nr[p["material"]]
    js = json.dumps(kopf, separators=(",", ":"), ensure_ascii=False).encode()
    js += b" " * (-len(js) % 4)
    alt = struct.unpack("<I", glb[12:16])[0]
    hinten = glb[20 + alt:]
    return (struct.pack("<III", 0x46546C67, 2, 20 + len(js) + len(hinten))
            + struct.pack("<II", len(js), 0x4E4F534A) + js + hinten), namen


#: Dinge, die der Prompt mit Anzahl nennt. Fenster nicht: Die glb kennt auch die der abgewandten
#: Seite, und eine zu hohe Zahl lüde das Modell ein, welche zu erfinden.
_ZAEHLUNG = (("column", "columns", re.compile(r"^Stuetze_\d+$")),
             ("chimney", "chimneys", re.compile(r"^Kamin")))
#: Bauteil am Namensanfang → Wort im Prompt, mit dem Material des ersten Treffers. Das Dach fehlt mit
#: Absicht: Das Wort «roof» liess das Modell ein Schrägdach auf ein Flachdach malen. Seine Form sagt die Tiefe.
_BAUTEILE = (("walls", ("Wand_",)), ("window frames", ("Fenster_",)), ("base", ("Sockel_",)),
             ("canopy", ("Vordach_",)), ("terrace", ("Terrasse",)),
             ("path", ("Weg_", "Vorplatz")))


def prompt_aus_glb(glb: bytes, form: str = "house") -> str:
    """Der Prompt aus Knotennamen und Materialien der glb, sonst aus nichts."""
    kopf = lies_kopf(glb)
    stoffnamen = [m.get("name", "") for m in kopf.get("materials", [])]
    stoff_je_knoten, namen = {}, []
    for k in kopf.get("nodes", []):
        if "mesh" not in k:
            continue
        name = k.get("name", "")
        namen.append(name)
        prim = kopf["meshes"][k["mesh"]]["primitives"][0]
        if "material" in prim:
            stoff_je_knoten[name] = stoffnamen[prim["material"]]
    saetze = [f"photorealistic architectural photograph of a {form}"]
    for wort, anfaenge in _BAUTEILE:
        treffer = [n for n in namen if n.startswith(anfaenge)]
        stoff = STOFFE.get(stoff_je_knoten.get(treffer[0], ""), (None, None, None))[2] if treffer else None
        if stoff:
            saetze.append(f"{wort} in {stoff}")
    zaehlung = [f"{n} {eins if n == 1 else viele}" for eins, viele, muster in _ZAEHLUNG
                if (n := sum(bool(muster.match(k)) for k in namen))]
    if zaehlung:
        saetze.append(", ".join(zaehlung))
    if len(saetze) == 1:
        # Fremde glb ohne unsere Namen: die Materialnamen sind das Einzige, was sie sagt.
        saetze += [re.sub(r"[_\W]+", " ", s).strip() for s in stoffnamen[:8]
                   if s.strip() and not re.search(r"dach|roof", s, re.I)]
    umfeld = [w for s, w in (("Gelaende_Wiese", "meadow"), ("Baum_Laub", "trees")) if s in stoffnamen]
    if umfeld:
        saetze.append("surrounded by " + " and ".join(umfeld))
    return ", ".join([*saetze, "natural daylight, clear sky"])


def sha256(daten: bytes) -> str:
    return hashlib.sha256(daten).hexdigest()


def schreibe(ordner, namen=None) -> dict:
    """Die glb-Dateien schreiben; gibt je Haus Pfad und Prüfsumme zurück."""
    aus = {}
    for name in namen or HAEUSER:
        ziel = Path(ordner) / f"{name}.glb"
        ziel.parent.mkdir(parents=True, exist_ok=True)
        daten, _ = ohne_baeume(HAEUSER[name]["bau"]())
        ziel.write_bytes(daten)
        aus[name] = {"pfad": str(ziel), "sha256": sha256(daten)}
    return aus
