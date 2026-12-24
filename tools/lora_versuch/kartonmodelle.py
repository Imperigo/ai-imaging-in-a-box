"""Trainingsbilder für den LoRA-Versuch: erfundene Häuser als Architekturmodelle aus Karton.

Läuft IN Blender, als eigener Prozess (Regel 2):

    blender --background --python tools/lora_versuch/kartonmodelle.py -- ZIEL [ANZAHL] [KANTE] [PROBEN]

Je Bild entsteht `kNN.png` und `kNN.txt` (die Bildbeschreibung), dazu `liste.json`. Alles ist aus
einem festen Startwert gewürfelt und frei erfunden (Regel 3).

Zwei Dinge hängen an diesem Skript:

* Das «Haus am Hang» kommt hier NICHT vor, auch kein anderes Haus aus zwei verschobenen Kisten. Es ist das Prüfhaus. Ein Training darauf könnte das
  Haus auswendig lernen, und die Messung «bleibt es dasselbe Haus?» wäre wertlos.
* Die Beschreibung nennt, WAS zu sehen ist, und als festes Wort nur den Stil. So lernt die
  Zusatzschicht den Karton und nicht eine bestimmte Hausform.
"""
from __future__ import annotations

import json
import math
import random
import sys
from pathlib import Path

import bpy
from mathutils import Vector

STARTWERT = 20261224
STILWORT = "kartonmod cardboard architectural model"
WAND = 0.28  # Kartonstärke im Massstab des Hauses, in Metern


# --------------------------------------------------------------------------- Bausteine

def koerper(name, ecken, flaechen, mat, fase=0.015):
    netz = bpy.data.meshes.new(name)
    netz.from_pydata(ecken, [], flaechen)
    netz.update()
    ob = bpy.data.objects.new(name, netz)
    bpy.context.collection.objects.link(ob)
    netz.materials.append(mat)
    if fase:
        m = ob.modifiers.new("Fase", "BEVEL")
        m.width, m.segments = fase, 1
    return ob


def quader(name, x0, x1, y0, y1, z0, z1, mat, fase=0.015):
    e = [(x, y, z) for z in (z0, z1) for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]
    f = [(3, 2, 1, 0), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
    return koerper(name, e, f, mat, fase)


def wand(name, achse, fest, a0, a1, z0, z1, loecher, mat):
    """Eine Kartonwand mit ausgeschnittenen Öffnungen, zerlegt in Rechtecke ohne Boolesche Schnitte.

    `achse` 'x': Die Wand läuft entlang x und steht bei y = fest .. fest + WAND.
    """
    xs = sorted({a0, a1, *(v for l in loecher for v in l[:2])})
    for i, (l, r) in enumerate(zip(xs, xs[1:])):
        offen = sorted((u, o) for (p, q, u, o) in loecher if p <= l + 1e-6 and q >= r - 1e-6)
        z = z0
        for u, o in [*offen, (z1, z1)]:
            if u - z > 1e-3:
                g = (l, r, fest, fest + WAND) if achse == "x" else (fest, fest + WAND, l, r)
                quader(f"{name}_{i}", *g, z, u, mat, 0)
            z = o


def fensterreihe(z, a0, a1, h, zufall, art):
    """Öffnungen eines Geschosses: (links, rechts, unten, oben)."""
    laenge = a1 - a0
    if art == "band":
        return [(a0 + 0.9, a1 - 0.9, z + 1.0, z + h - 0.45)]
    if art == "gross":
        n = max(1, int(laenge // 4.2))
        b = laenge / n
        return [(a0 + i * b + 0.45, a0 + (i + 1) * b - 0.45, z + 0.25, z + h - 0.4) for i in range(n)]
    if art == "loch":
        n = max(1, int(laenge // 2.8))
        b = laenge / n
        w = 0.5 + 0.12 * zufall.random()
        return [(a0 + (i + 0.5) * b - w, a0 + (i + 0.5) * b + w, z + 0.95, z + h - 0.55)
                for i in range(n)]
    return []


# --------------------------------------------------------------------------- Stoffe

def stoff(name, farbe, flecken=0.05, lagen=False):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    n, l = m.node_tree.nodes, m.node_tree.links
    b = n["Principled BSDF"]
    b.inputs["Roughness"].default_value = 0.92
    b.inputs["Specular IOR Level"].default_value = 0.15
    ort = n.new("ShaderNodeNewGeometry")
    r = n.new("ShaderNodeTexNoise")
    r.inputs["Scale"].default_value = 9.0
    r.inputs["Detail"].default_value = 8.0
    l.new(ort.outputs["Position"], r.inputs["Vector"])
    rampe = n.new("ShaderNodeValToRGB")
    rampe.color_ramp.elements[0].position, rampe.color_ramp.elements[1].position = 0.3, 0.7
    rampe.color_ramp.elements[0].color = (*[c * (1 - flecken) for c in farbe], 1)
    rampe.color_ramp.elements[1].color = (*[min(1, c * (1 + flecken)) for c in farbe], 1)
    l.new(r.outputs["Fac"], rampe.inputs["Fac"])
    l.new(rampe.outputs["Color"], b.inputs["Base Color"])
    hoehe = n.new("ShaderNodeBump")
    hoehe.inputs["Strength"].default_value = 0.3
    l.new(r.outputs["Fac"], hoehe.inputs["Height"])
    l.new(hoehe.outputs["Normal"], b.inputs["Normal"])
    return m


def stoffe():
    return {
        "weiss": stoff("Karton_weiss", (0.80, 0.78, 0.73), 0.03),
        "grau": stoff("Karton_grau", (0.36, 0.34, 0.31), 0.10),
        "kraft": stoff("Karton_kraft", (0.46, 0.29, 0.155), 0.12),
        "holz": stoff("Balsaholz", (0.62, 0.43, 0.24), 0.10),
        "innen": stoff("Innen", (0.30, 0.26, 0.21), 0.05),
        "tisch": tischstoff(),
    }


def tischstoff():
    """Der Tisch läuft nach aussen durchsichtig aus. So gibt es keinen Horizont im Bild."""
    m = stoff("Hintergrund", (0.50, 0.50, 0.50), 0.0)
    n, l = m.node_tree.nodes, m.node_tree.links
    ort, laenge = n.new("ShaderNodeNewGeometry"), n.new("ShaderNodeVectorMath")
    laenge.operation = "LENGTH"
    stufe = n.new("ShaderNodeMapRange")
    stufe.interpolation_type = "SMOOTHSTEP"
    stufe.inputs["From Min"].default_value, stufe.inputs["From Max"].default_value = 25, 110
    durch, misch = n.new("ShaderNodeBsdfTransparent"), n.new("ShaderNodeMixShader")
    l.new(ort.outputs["Position"], laenge.inputs[0])
    l.new(laenge.outputs["Value"], stufe.inputs["Value"])
    l.new(stufe.outputs["Result"], misch.inputs[0])
    l.new(n["Principled BSDF"].outputs[0], misch.inputs[1])
    l.new(durch.outputs[0], misch.inputs[2])
    l.new(misch.outputs[0], n["Material Output"].inputs["Surface"])
    return m


# --------------------------------------------------------------------------- Haus

def geschoss(name, x0, x1, y0, y1, z, h, arten, mat, zufall):
    """Vier Wände mit Öffnungen, dazu Boden und Decke als dünne Platten."""
    wand(f"{name}_S", "x", y0, x0, x1, z, z + h, fensterreihe(z, x0, x1, h, zufall, arten[0]), mat["wand"])
    wand(f"{name}_N", "x", y1 - WAND, x0, x1, z, z + h, fensterreihe(z, x0, x1, h, zufall, arten[1]), mat["wand"])
    i0, i1 = y0 + WAND, y1 - WAND
    wand(f"{name}_W", "y", x0, i0, i1, z, z + h, fensterreihe(z, i0, i1, h, zufall, arten[2]), mat["wand"])
    wand(f"{name}_O", "y", x1 - WAND, i0, i1, z, z + h, fensterreihe(z, i0, i1, h, zufall, arten[3]), mat["wand"])
    quader(f"{name}_Boden", x0, x1, y0, y1, z - 0.12, z, mat["platte"])
    m = (x0 + x1) / 2
    quader(f"{name}_Innenwand", m - 0.1, m + 0.1, i0, i1, z, z + h, mat["innen"], 0)


def satteldach(x0, x1, y0, y1, z, hoehe, mat, ueber=0.45, dicke=0.24):
    """First entlang x. Zwei Platten und zwei Giebeldreiecke."""
    ym = (y0 + y1) / 2
    for s, ya in ((-1, y0), (1, y1)):
        steig = hoehe / abs(ym - ya)
        yt, zt = ya + s * ueber, z - steig * ueber
        e = [(x, y, zz + d) for d in (0, dicke) for x, y, zz in (
            (x0 - ueber, yt, zt), (x1 + ueber, yt, zt), (x1 + ueber, ym, z + hoehe), (x0 - ueber, ym, z + hoehe))]
        f = [(3, 2, 1, 0), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
        if s > 0:
            f = [tuple(reversed(q)) for q in f]
        koerper("Dach", e, f, mat["dach"])
    for x in (x0, x1 - WAND):
        e = [(x + d, y, zz) for d in (0, WAND) for y, zz in ((y0, z), (y1, z), (ym, z + hoehe))]
        koerper("Giebel", e, [(0, 2, 1), (3, 4, 5), (0, 1, 4, 3), (1, 2, 5, 4), (2, 0, 3, 5)], mat["wand"], 0)


def flachdach(x0, x1, y0, y1, z, mat, ueber=0.0):
    quader("Dach", x0 - ueber, x1 + ueber, y0 - ueber, y1 + ueber, z, z + 0.25, mat["dach"])
    if not ueber:
        for g in ((x0, x1, y0, y0 + WAND), (x0, x1, y1 - WAND, y1), (x0, x0 + WAND, y0 + WAND, y1 - WAND),
                  (x1 - WAND, x1, y0 + WAND, y1 - WAND)):
            quader("Attika", *g, z + 0.25, z + 0.7, mat["dach"], 0)


def baue_haus(typ, zufall, mat):
    """Baut ein Haus und gibt (Beschreibung, Hülle x0 x1 y0 y1, Höhe) zurück."""
    A = lambda: [zufall.choice(["band", "gross", "loch"]), zufall.choice(["loch", "band"]),
                 zufall.choice(["loch", "zu"]), zufall.choice(["loch", "gross", "zu"])]
    h = round(zufall.uniform(2.9, 3.3), 2)
    if typ == "giebel":
        b, t, n = zufall.uniform(10, 16), zufall.uniform(7.5, 10), zufall.choice([1, 2])
        for i in range(n):
            geschoss(f"G{i}", -b / 2, b / 2, -t / 2, t / 2, i * h, h, A(), mat, zufall)
        d = zufall.uniform(2.6, 4.4)
        satteldach(-b / 2, b / 2, -t / 2, t / 2, n * h, d, mat)
        return f"a {['one','two'][n-1]}-storey house with a gable roof", (-b/2, b/2, -t/2, t/2), n * h + d
    if typ == "riegel":
        b, t, n = zufall.uniform(22, 32), zufall.uniform(9, 12), zufall.choice([2, 3, 4])
        for i in range(n):
            geschoss(f"G{i}", -b / 2, b / 2, -t / 2, t / 2, i * h, h, A(), mat, zufall)
            if zufall.random() < 0.6 and i:
                quader("Laube", -b / 2, b / 2, -t / 2 - 1.5, -t / 2, i * h - 0.14, i * h, mat["platte"])
        flachdach(-b / 2, b / 2, -t / 2, t / 2, n * h, mat)
        return f"a long {['','','two','three','four'][n]}-storey apartment building with a flat roof", (-b/2, b/2, -t/2, t/2), n * h
    if typ == "turm":
        b, t, n = zufall.uniform(9, 13), zufall.uniform(9, 13), zufall.choice([6, 7, 8])
        art = A()
        for i in range(n):
            geschoss(f"G{i}", -b / 2, b / 2, -t / 2, t / 2, i * h, h, art, mat, zufall)
        flachdach(-b / 2, b / 2, -t / 2, t / 2, n * h, mat)
        return f"a slender tower with {['six','seven','eight'][n-6]} storeys", (-b/2, b/2, -t/2, t/2), n * h
    if typ == "hof":
        b, t, f = zufall.uniform(20, 26), zufall.uniform(18, 24), zufall.uniform(5.5, 7)
        x0, x1, y0, y1 = -b / 2, b / 2, -t / 2, t / 2
        for i, g in enumerate(((x0, x1, y0, y0 + f), (x0, x1, y1 - f, y1), (x0, x0 + f, y0 + f, y1 - f), (x1 - f, x1, y0 + f, y1 - f))):
            geschoss(f"F{i}", *g, 0, h, A(), mat, zufall)
            quader("Dach", *g, h, h + 0.25, mat["dach"])
        return "a single-storey courtyard house", (x0, x1, y0, y1), h
    if typ == "pult":
        b, t = zufall.uniform(9, 14), zufall.uniform(7, 9)
        geschoss("EG", -b / 2, b / 2, -t / 2, t / 2, 0, h, A(), mat, zufall)
        d = zufall.uniform(1.4, 2.6)
        x0, x1, y0, y1 = -b / 2, b / 2, -t / 2, t / 2
        for x in (x0, x1 - WAND):
            e = [(x + q, y, z) for q in (0, WAND) for y, z in ((y0, h), (y1, h), (y1, h + d))]
            koerper("Keil", e, [(0, 2, 1), (3, 4, 5), (0, 1, 4, 3), (1, 2, 5, 4), (2, 0, 3, 5)], mat["wand"], 0)
        quader("Rueckwand", x0, x1, y1 - WAND, y1, h, h + d, mat["wand"], 0)
        s, u = d / t, 0.5
        e = [(x, y, z + q) for q in (0, 0.22) for x, y, z in ((x0 - u, y0 - u, h - s * u), (x1 + u, y0 - u, h - s * u), (x1 + u, y1 + u, h + d + s * u), (x0 - u, y1 + u, h + d + s * u))]
        koerper("Dach", e, [(3, 2, 1, 0), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)], mat["dach"])
        return "a small pavilion with a sloping shed roof", (x0, x1, y0, y1), h + d
    if typ == "halle":
        b, t, hh = zufall.uniform(20, 28), zufall.uniform(12, 15), zufall.uniform(5, 6.5)
        x0, x1, y0, y1 = -b / 2, b / 2, -t / 2, t / 2
        n = int(b // 2.6)
        for i in range(n + 1):
            x = x0 + i * (b - 0.35) / n
            for y in (y0, y1 - 0.35):
                quader("Stuetze", x, x + 0.35, y, y + 0.35, 0, hh, mat["holz"])
            quader("Traeger", x, x + 0.35, y0, y1, hh, hh + 0.7, mat["holz"])
        quader("Kern", x0 + 3, x1 - 3, y0 + 3, y1 - 3, 0, hh, mat["wand"])
        quader("Dach", x0 - 1, x1 + 1, y0 - 1, y1 + 1, hh + 0.7, hh + 0.95, mat["dach"])
        return "an open timber hall with columns and a thin flat roof", (x0, x1, y0, y1), hh
    raise ValueError(typ)


def gelaende(huelle, zufall, mat, hang):
    """Grundplatte aus Karton. Bei `hang`: geschichtete Höhenstufen hinter dem Haus."""
    x0, x1, y0, y1 = huelle
    g = 9
    quader("Platte", x0 - g, x1 + g, y0 - g, y1 + g, -0.55, -0.121, mat["boden"], 0.03)
    if not hang:
        return
    # Geschlossene Schichten hinter dem Haus, jede etwas weiter zurück.
    for i in range(zufall.choice([4, 5, 6])):
        rand, stufe = y1 + 1.6 + i * 1.15, 0.42
        n = 26
        ph, a = zufall.uniform(0, 6), zufall.uniform(0.3, 0.7)
        kante = [(x0 - g + k * (x1 - x0 + 2 * g) / n, min(y1 + g - 0.1, rand + a * math.sin(ph + k * 0.42))) for k in range(n + 1)]
        ring = [*kante, (x1 + g, y1 + g), (x0 - g, y1 + g)]
        m = len(ring)
        z = -0.121 + i * stufe
        e = [(*p, z) for p in ring] + [(*p, z + stufe) for p in ring]
        f = [tuple(range(m - 1, -1, -1)), tuple(range(m, 2 * m))] + [(k, (k + 1) % m, m + (k + 1) % m, m + k) for k in range(m)]
        koerper(f"Schicht_{i}", e, f, mat["boden"], 0)


def baeume(huelle, zufall, mat, anzahl):
    """Modellbäume: Kugel oder Kegel auf einem Stab, nie im Haus und nie direkt davor."""
    x0, x1, y0, y1 = huelle
    form = zufall.choice(["kugel", "kegel"])
    for _ in range(anzahl):
        x = zufall.choice([zufall.uniform(x0 - 7.5, x0 - 3), zufall.uniform(x1 + 3, x1 + 7.5)])
        y, h = zufall.uniform(y0 - 6, y1 + 1), zufall.uniform(3.5, 6.5)
        bpy.ops.mesh.primitive_cylinder_add(vertices=10, radius=0.09, depth=h, location=(x, y, h / 2 - 0.12))
        bpy.context.object.data.materials.append(mat["holz"])
        r = h * zufall.uniform(0.2, 0.27)
        if form == "kugel":
            bpy.ops.mesh.primitive_uv_sphere_add(segments=24, ring_count=14, radius=r, location=(x, y, h))
            bpy.ops.object.shade_smooth()
        else:
            bpy.ops.mesh.primitive_cone_add(vertices=20, radius1=r, depth=h * 0.8, location=(x, y, h * 0.75))
        bpy.context.object.data.materials.append(mat["baum"])
    return "ball-shaped" if form == "kugel" else "cone-shaped"


# --------------------------------------------------------------------------- Bild

def leer():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def licht_und_kamera(huelle, hoehe, zufall, blick):
    x0, x1, y0, y1 = huelle
    gross = max(x1 - x0, y1 - y0, hoehe)
    sonne = bpy.data.objects.new("Lampe", bpy.data.lights.new("Lampe", "SUN"))
    sonne.data.energy, sonne.data.angle = 4.2, math.radians(5)
    seite = zufall.choice([-1, 1])
    sonne.rotation_euler = (math.radians(zufall.uniform(38, 58)), 0, math.radians(seite * zufall.uniform(25, 60)))
    bpy.context.collection.objects.link(sonne)
    welt = bpy.data.worlds.new("Raum")
    bpy.context.scene.world = welt
    welt.use_nodes = True
    # Die Kamera sieht ein ruhiges Grau, das Licht kommt heller und leicht kühl.
    n, l = welt.node_tree.nodes, welt.node_tree.links
    himmel = n["Background"]
    himmel.inputs[0].default_value, himmel.inputs[1].default_value = (0.90, 0.94, 1.0, 1), 0.6
    grund, misch, pfad = n.new("ShaderNodeBackground"), n.new("ShaderNodeMixShader"), n.new("ShaderNodeLightPath")
    grund.inputs[0].default_value = (0.72, 0.72, 0.73, 1)
    l.new(pfad.outputs["Is Camera Ray"], misch.inputs[0])
    l.new(himmel.outputs[0], misch.inputs[1])
    l.new(grund.outputs[0], misch.inputs[2])
    l.new(misch.outputs[0], n["World Output"].inputs["Surface"])

    kam = bpy.data.objects.new("Kamera", bpy.data.cameras.new("Kamera"))
    bpy.context.collection.objects.link(kam)
    bpy.context.scene.camera = kam
    kam.data.lens = 50
    winkel = math.radians(zufall.choice([-1, 1]) * zufall.uniform(20, 52))
    ziel = Vector(((x0 + x1) / 2, (y0 + y1) / 2, hoehe * 0.42))
    neig, fern, satz = {"oben": (32, 1.95, "seen from above"), "tief": (7, 1.75, "seen from eye level"),
                        "nah": (14, 1.0, "close-up view")}[blick]
    neig = math.radians(neig + zufall.uniform(-3, 5))
    d = gross * fern + 5
    if blick == "nah":
        ziel = Vector((x1 if winkel > 0 else x0, y0, hoehe * 0.5))
    kam.location = ziel + d * Vector((math.sin(winkel) * math.cos(neig), -math.cos(winkel) * math.cos(neig), math.sin(neig)))
    kam.location.z = max(kam.location.z, 1.5)
    kam.rotation_euler = (ziel - kam.location).to_track_quat("-Z", "Y").to_euler()
    kam.data.dof.use_dof = True
    kam.data.dof.focus_distance = (Vector((ziel.x, y0, ziel.z)) - kam.location).length
    kam.data.dof.aperture_fstop = 0.35 if blick == "nah" else 0.6
    return satz


def rechnen(ziel, kante, proben):
    s = bpy.context.scene
    s.render.engine = "CYCLES"
    s.cycles.samples, s.cycles.use_denoising = proben, True
    s.cycles.seed = 1
    s.render.resolution_x = s.render.resolution_y = kante
    s.view_settings.view_transform = "AgX"
    s.view_settings.look = "AgX - Medium High Contrast"
    s.render.image_settings.file_format = "PNG"
    s.render.filepath = str(ziel)
    try:
        ein = bpy.context.preferences.addons["cycles"].preferences
        for art in ("OPTIX", "CUDA"):
            try:
                ein.compute_device_type = art
            except TypeError:
                continue
            ein.get_devices()
            karten = [g for g in ein.devices if g.type == art]
            if karten:
                for g in ein.devices:
                    g.use = g.type == art
                s.cycles.device = "GPU"
                break
    except KeyError:
        pass
    bpy.ops.render.render(write_still=True)


TYPEN = ["giebel", "riegel", "hof", "pult", "turm", "halle"]
BLICKE = ["tief", "oben", "tief", "nah"]


def ein_bild(nr, ordner, kante, proben):
    zufall = random.Random(STARTWERT + nr)
    leer()
    s = stoffe()
    typ, blick = TYPEN[nr % len(TYPEN)], BLICKE[(nr // len(TYPEN) + nr) % len(BLICKE)]
    wand_, dach = zufall.choice([("weiss", "weiss"), ("weiss", "grau"), ("kraft", "kraft"), ("weiss", "kraft"), ("grau", "weiss")])
    boden = zufall.choice(["kraft", "grau", "weiss"])
    mat = {"wand": s[wand_], "dach": s[dach], "platte": s["grau"], "innen": s["innen"], "holz": s["holz"],
           "boden": s[boden], "baum": s[zufall.choice(["weiss", "holz", "kraft"])]}
    was, huelle, hoehe = baue_haus(typ, zufall, mat)
    hang = zufall.random() < 0.45
    gelaende(huelle, zufall, mat, hang)
    zahl = zufall.choice([0, 2, 4, 6])
    form = baeume(huelle, zufall, mat, zahl) if zahl else None
    quader("Tisch", -900, 900, -900, 900, -0.9, -0.551, s["tisch"], 0)
    satz = licht_und_kamera(huelle, hoehe, zufall, blick)
    farbe = {"weiss": "white", "grau": "grey", "kraft": "brown kraft"}
    text = f"{STILWORT}, {was}, {farbe[wand_]} card walls, {farbe[dach]} card roof"
    text += f", terrain of stacked {farbe[boden]} card layers" if hang else f", flat {farbe[boden]} card base"
    text += f", {form} model trees" if form else ", no trees"
    text += f", {satz}, plain grey background"
    rechnen(ordner / f"k{nr:02d}.png", kante, proben)
    (ordner / f"k{nr:02d}.txt").write_text(text + "\n", encoding="utf-8")
    return {"nr": nr, "typ": typ, "blick": blick, "text": text}


def main():
    arg = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    ordner = Path(arg[0])
    anzahl = int(arg[1]) if len(arg) > 1 else 32
    kante = int(arg[2]) if len(arg) > 2 else 1024
    proben = int(arg[3]) if len(arg) > 3 else 256
    ordner.mkdir(parents=True, exist_ok=True)
    liste = [ein_bild(n, ordner, kante, proben) for n in range(anzahl)]
    (ordner / "liste.json").write_text(json.dumps(
        {"startwert": STARTWERT, "blender": bpy.app.version_string, "kante": kante, "proben": proben,
         "bilder": liste}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
