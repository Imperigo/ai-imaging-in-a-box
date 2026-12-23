#!/usr/bin/env python3
"""Erzeugt das Demomodell «Haus am Hang» als GLB — frei erfunden, kein echtes Projekt (Regel 3).

Jedes Bauteil hat einen sprechenden Namen und ein eigenes Material mit klar getrennter Farbe,
damit Visbox die Bauteile über den Farb-/Materialpass den Material-Knoten zuordnen kann.
Achse: glTF ist Y-oben, Meter. Nur Standardbibliothek.

Aufruf: python3 demohaus_glb.py ziel.glb
"""
import json
import math
import struct
import sys

# name: (rgba, metallic, roughness)
MATERIALIEN = {
    "Gelaende_Rasen":   ((0.30, 0.45, 0.20, 1.0), 0.0, 0.95),
    "Sockel_Beton":     ((0.45, 0.45, 0.44, 1.0), 0.0, 0.85),
    "Fassade_Sichtbeton": ((0.78, 0.77, 0.74, 1.0), 0.0, 0.80),
    "Fassade_Holz":     ((0.55, 0.36, 0.20, 1.0), 0.0, 0.70),
    "Dach_Blech":       ((0.20, 0.21, 0.23, 1.0), 0.6, 0.45),
    "Fenster_Glas":     ((0.35, 0.55, 0.70, 0.45), 0.0, 0.05),
    "Fensterrahmen_Metall": ((0.10, 0.10, 0.11, 1.0), 0.8, 0.35),
    "Terrasse_Holzdeck": ((0.68, 0.52, 0.34, 1.0), 0.0, 0.75),
    "Weg_Kies":         ((0.70, 0.67, 0.60, 1.0), 0.0, 1.00),
    "Baum_Laub":        ((0.18, 0.38, 0.16, 1.0), 0.0, 0.90),
    "Baum_Stamm":       ((0.30, 0.22, 0.15, 1.0), 0.0, 0.90),
}

# Bauteile: (name, material, mitte x, y(oben), z, breite x, hoehe y, tiefe z)
# x = Ost, z = Süd (glTF +Z zeigt zum Betrachter), y = oben
BAUTEILE = [
    ("Gelaende", "Gelaende_Rasen", 0, -0.15, 0, 60, 0.3, 50),
    ("Sockel", "Sockel_Beton", 0, 0.25, 0, 16.4, 0.5, 10.4),
    # Erdgeschoss Sichtbeton 16 x 10 x 3
    ("EG_Wand_Nord", "Fassade_Sichtbeton", 0, 2.0, -4.85, 16, 3.0, 0.3),
    ("EG_Wand_West", "Fassade_Sichtbeton", -7.85, 2.0, 0, 0.3, 3.0, 10),
    ("EG_Wand_Ost", "Fassade_Sichtbeton", 7.85, 2.0, 0, 0.3, 3.0, 10),
    ("EG_Wand_Sued_West", "Fassade_Sichtbeton", -5.5, 2.0, 4.85, 5.0, 3.0, 0.3),
    ("EG_Wand_Sued_Ost", "Fassade_Sichtbeton", 6.5, 2.0, 4.85, 3.0, 3.0, 0.3),
    ("EG_Fensterband_Sued", "Fenster_Glas", 1.0, 2.0, 4.9, 8.0, 2.6, 0.06),
    ("EG_Fensterrahmen_Sued", "Fensterrahmen_Metall", 1.0, 3.35, 4.92, 8.2, 0.12, 0.1),
    ("Decke_EG", "Fassade_Sichtbeton", 0, 3.65, 0, 16, 0.3, 10),
    # Obergeschoss Holz, nach Süden 2 m auskragend, nach Westen eingerückt
    ("OG_Wand_Nord", "Fassade_Holz", 1.5, 5.15, -4.85, 13, 2.7, 0.3),
    ("OG_Wand_West", "Fassade_Holz", -4.85, 5.15, 1.0, 0.3, 2.7, 12),
    ("OG_Wand_Ost", "Fassade_Holz", 7.85, 5.15, 1.0, 0.3, 2.7, 12),
    ("OG_Wand_Sued_West", "Fassade_Holz", -3.5, 5.15, 6.85, 2.4, 2.7, 0.3),
    ("OG_Wand_Sued_Ost", "Fassade_Holz", 6.6, 5.15, 6.85, 2.2, 2.7, 0.3),
    ("OG_Fenster_Sued", "Fenster_Glas", 1.55, 5.15, 6.9, 7.9, 2.2, 0.06),
    ("OG_Fenster_Ost", "Fenster_Glas", 7.9, 5.15, 2.0, 0.06, 1.6, 3.0),
    ("Dach", "Dach_Blech", 1.5, 6.65, 1.0, 13.4, 0.3, 12.4),
    ("Dach_Attika", "Dach_Blech", 1.5, 6.95, -4.95, 13.4, 0.3, 0.2),
    # Aussenraum
    ("Terrasse", "Terrasse_Holzdeck", -3.0, 0.35, 8.0, 9.0, 0.2, 5.5),
    ("Zugangsweg", "Weg_Kies", 6.5, 0.05, 11.0, 2.0, 0.1, 12.0),
    ("Gartenmauer", "Sockel_Beton", -9.5, 0.6, 9.0, 0.3, 1.2, 9.0),
]

BAEUME = [(-12, 12, 6.0), (-14, 2, 7.0), (12, -9, 6.5), (13, 8, 5.5)]  # x, z, höhe


def quader(cx, cy, cz, bx, hy, tz):
    """Achsparalleler Quader: 24 Ecken (flache Normalen), 36 Indizes."""
    x0, x1 = cx - bx / 2, cx + bx / 2
    y0, y1 = cy - hy / 2, cy + hy / 2
    z0, z1 = cz - tz / 2, cz + tz / 2
    flaechen = [
        ((1, 0, 0), [(x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (x1, y0, z1)]),
        ((-1, 0, 0), [(x0, y0, z1), (x0, y1, z1), (x0, y1, z0), (x0, y0, z0)]),
        ((0, 1, 0), [(x0, y1, z0), (x0, y1, z1), (x1, y1, z1), (x1, y1, z0)]),
        ((0, -1, 0), [(x0, y0, z1), (x0, y0, z0), (x1, y0, z0), (x1, y0, z1)]),
        ((0, 0, 1), [(x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]),
        ((0, 0, -1), [(x1, y0, z0), (x0, y0, z0), (x0, y1, z0), (x1, y1, z0)]),
    ]
    pos, nor, idx = [], [], []
    for n, ecken in flaechen:
        b = len(pos)
        pos += ecken
        nor += [n] * 4
        idx += [b, b + 1, b + 2, b, b + 2, b + 3]
    return pos, nor, idx


def kegel(cx, cz, y0, hoehe, radius, seg=10):
    """Baumkrone als Kegel (flache Normalen je Dreieck)."""
    pos, nor, idx = [], [], []
    spitze = (cx, y0 + hoehe, cz)
    for i in range(seg):
        a0, a1 = 2 * math.pi * i / seg, 2 * math.pi * (i + 1) / seg
        p0 = (cx + radius * math.cos(a0), y0, cz + radius * math.sin(a0))
        p1 = (cx + radius * math.cos(a1), y0, cz + radius * math.sin(a1))
        for tri in ((p0, spitze, p1), (p1, (cx, y0, cz), p0)):
            u = [tri[1][k] - tri[0][k] for k in range(3)]
            v = [tri[2][k] - tri[0][k] for k in range(3)]
            n = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
            l = math.sqrt(sum(c * c for c in n)) or 1
            n = tuple(c / l for c in n)
            b = len(pos)
            pos += list(tri)
            nor += [n] * 3
            idx += [b, b + 1, b + 2]
    return pos, nor, idx


def baue(ziel, teile=None, szene="Haus am Hang"):
    """Ohne `teile`: das Grundmodell aus BAUTEILE und BAEUME. Varianten reichen ihre Teile selbst."""
    if teile is None:
        teile = [(n, m, quader(*g)) for n, m, *g in BAUTEILE]
        for i, (x, z, h) in enumerate(BAEUME, 1):
            teile.append((f"Baum_{i}_Stamm", "Baum_Stamm", quader(x, h * 0.2, z, 0.35, h * 0.4, 0.35)))
            teile.append((f"Baum_{i}_Krone", "Baum_Laub", kegel(x, z, h * 0.3, h * 0.7, h * 0.28)))

    mat_namen = list(MATERIALIEN)
    gltf = {"asset": {"version": "2.0", "generator": "Visbox-Demolauf demohaus_glb.py"},
            "scene": 0, "scenes": [{"name": szene, "nodes": []}],
            "nodes": [], "meshes": [], "materials": [], "accessors": [], "bufferViews": [],
            "buffers": []}
    for name in mat_namen:
        rgba, met, rau = MATERIALIEN[name]
        m = {"name": name, "pbrMetallicRoughness": {"baseColorFactor": list(rgba),
             "metallicFactor": met, "roughnessFactor": rau}}
        if rgba[3] < 1:
            m["alphaMode"] = "BLEND"
            m["doubleSided"] = True
        gltf["materials"].append(m)

    blob = bytearray()

    def ansicht(daten, ziel_typ):
        while len(blob) % 4:
            blob.append(0)
        off = len(blob)
        blob.extend(daten)
        gltf["bufferViews"].append({"buffer": 0, "byteOffset": off, "byteLength": len(daten),
                                    "target": ziel_typ})
        return len(gltf["bufferViews"]) - 1

    for name, mat, (pos, nor, idx) in teile:
        pb = b"".join(struct.pack("<3f", *p) for p in pos)
        nb = b"".join(struct.pack("<3f", *n) for n in nor)
        ib = b"".join(struct.pack("<I", i) for i in idx)
        mins = [min(p[k] for p in pos) for k in range(3)]
        maxs = [max(p[k] for p in pos) for k in range(3)]
        a = len(gltf["accessors"])
        gltf["accessors"] += [
            {"bufferView": ansicht(pb, 34962), "componentType": 5126, "count": len(pos),
             "type": "VEC3", "min": mins, "max": maxs},
            {"bufferView": ansicht(nb, 34962), "componentType": 5126, "count": len(nor), "type": "VEC3"},
            {"bufferView": ansicht(ib, 34963), "componentType": 5125, "count": len(idx), "type": "SCALAR"},
        ]
        gltf["meshes"].append({"name": name, "primitives": [{
            "attributes": {"POSITION": a, "NORMAL": a + 1}, "indices": a + 2,
            "material": mat_namen.index(mat)}]})
        gltf["nodes"].append({"name": name, "mesh": len(gltf["meshes"]) - 1})
        gltf["scenes"][0]["nodes"].append(len(gltf["nodes"]) - 1)

    while len(blob) % 4:
        blob.append(0)
    gltf["buffers"].append({"byteLength": len(blob)})
    js = json.dumps(gltf, ensure_ascii=False).encode()
    js += b" " * (-len(js) % 4)
    with open(ziel, "wb") as f:
        f.write(struct.pack("<III", 0x46546C67, 2, 12 + 8 + len(js) + 8 + len(blob)))
        f.write(struct.pack("<II", len(js), 0x4E4F534A) + js)
        f.write(struct.pack("<II", len(blob), 0x004E4942) + bytes(blob))
    print(f"{ziel}: {len(teile)} Bauteile, {len(mat_namen)} Materialien, {len(blob) // 1024} KiB")


if __name__ == "__main__":
    baue(sys.argv[1] if len(sys.argv) > 1 else "haus-am-hang.glb")
