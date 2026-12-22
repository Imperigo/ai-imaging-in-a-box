"""Schreibt die Rhino-Dateien dieses Ordners. Läuft im Python des 3DM-Lesers, nie in der Visbox:

    <3dm-venv>/bin/python -I tests/daten/a1209/erzeuge.py tests/daten/a1209 [name …]

Alle Formen sind erfunden und von Hand nachrechenbar; Namen, Pfade und Programme stehen keine darin.
"""
import math
import sys

import rhino3dm as r

X = r.Transform


def P(*a):
    return r.Point3d(*map(float, a))


def zug(*punkte):
    return r.PolylineCurve([P(*p) for p in (*punkte, punkte[0])])


def quader(x, y, z, dx, dy, dz):
    return r.BoundingBox(P(x, y, z), P(x + dx, y + dy, z + dz)).ToBrep()


def netz_aus(ecken, vierecke, doppelt=False):
    m = r.Mesh()
    m.Vertices.UseDoublePrecisionVertices = doppelt
    for e in ecken:
        m.Vertices.Add(P(*e)) if doppelt else m.Vertices.Add(*map(float, e))
    for v in vierecke:
        m.Faces.AddFace(*v)
    m.Normals.ComputeNormals()
    return m


def datei(einheit):
    f = r.File3dm()
    f.Settings.ModelUnitSystem = einheit
    return f


def ebene(f, name, farbe=(0, 0, 0, 255), eltern=None, sichtbar=True):
    e = r.Layer()
    e.Name, e.Color, e.IsVisible = name, farbe, sichtbar
    if eltern is not None:
        e.ParentLayerId = f.Layers.FindIndex(eltern).Id
    f.Layers.Add(e)
    return len(f.Layers) - 1


def attribute(ebene_nr, name="", **felder):
    a = r.ObjectAttributes()
    a.LayerIndex, a.Name = ebene_nr, name
    for k, v in felder.items():
        setattr(a, k, v)
    return a


def haus_mm(ziel):
    """Millimeter, Fassung 8: 8 x 6 x 3 m. Ebenen mit Unterebene, Block doppelt und gespiegelt."""
    f = datei(r.UnitSystem.Millimeters)
    haus = ebene(f, "Haus")
    wand = ebene(f, "Aussenwand", (200, 60, 40, 255), haus)
    dach = ebene(f, "Dach", (0, 0, 0, 255), haus)
    gelaende = ebene(f, "Gelände", (90, 140, 70, 255))
    moebel = ebene(f, "Möbel", (0, 0, 0, 255), None, False)
    stuhl = ebene(f, "Stühle", (0, 0, 0, 255), moebel)
    fenster = ebene(f, "Fenster", (0, 0, 0, 255), haus)
    glas = r.Material()
    glas.Name, glas.DiffuseColor, glas.Transparency = "Glas", (200, 220, 230, 255), 0.85
    f.Materials.Add(glas)
    # Wand als Extrusion mit Fensteröffnung, Profil in der xz-Ebene, 300 mm dick.
    e = r.Extrusion.Create(zug((0, 0, 0), (8000, 0, 0), (8000, 3000, 0), (0, 3000, 0)), 300.0, True)
    e.AddInnerProfile(zug((2000, 1000, 0), (3500, 1000, 0), (3500, 2200, 0), (2000, 2200, 0)))
    e.Transform(X.Rotation(math.pi / 2, r.Vector3d(1.0, 0.0, 0.0), P(0, 0, 0)))
    e.Transform(X.Translation(0.0, 300.0, 0.0))
    f.Objects.AddExtrusion(e, attribute(wand, "Südwand"))
    f.Objects.AddBrep(quader(0, 5700, 0, 8000, 300, 3000), attribute(wand, "Nordwand"))
    # Dachplatte mit gespeichertem Netz je Fläche, wie Rhino es nach «Schattiert» schreibt.
    platte = quader(0, 0, 3000, 8000, 6000, 250)
    for flaeche in platte.Faces:
        ecken = []
        for rand in flaeche.OuterLoop.Trims:
            q = rand.PointAt(rand.Domain.T0)
            q = flaeche.PointAt(q.X, q.Y)
            ecken.append((q.X, q.Y, q.Z))
        flaeche.SetMesh(r.MeshType.Render, netz_aus(ecken, [(0, 1, 2, 3)]))
    f.Objects.AddBrep(platte, attribute(dach, "Dachplatte"))
    f.Objects.AddMesh(netz_aus([(-5000, -5000, 0), (13000, -5000, 0), (13000, 11000, 0), (-5000, 11000, 0)],
                               [(0, 1, 2, 3)]), attribute(gelaende))
    # Fensterblock: Rahmen und Glas; einmal gesetzt, einmal gespiegelt und doppelt so breit.
    nur_block = dict(MaterialIndex=0, MaterialSource=r.ObjectMaterialSource.MaterialFromObject)
    nr = f.InstanceDefinitions.Add(
        "Fenster 1", "", "", "", P(0, 0, 0), [quader(0, 0, 0, 1500, 60, 1200)],
        [attribute(fenster, "Scheibe", **nur_block)])
    f.Objects.AddInstanceObject(nr, X.Translation(2000.0, 120.0, 1000.0), attribute(fenster))
    f.Objects.AddInstanceObject(nr, X.Multiply(X.Translation(7000.0, 5800.0, 1000.0), X.Diagonal(-2.0, 1.0, 1.0)),
                                attribute(fenster))
    # Verschachtelt und gedreht: ein Block, der den Fensterblock enthält.
    innen = r.InstanceReferenceGeometry(f.InstanceDefinitions.FindIndex(nr).Id, X.Translation(0.0, 0.0, 0.0))
    aussen = f.InstanceDefinitions.Add("Fensterband", "", "", "", P(0, 0, 0), [innen], [attribute(fenster)])
    f.Objects.AddInstanceObject(aussen, X.Multiply(X.Translation(0.0, 1000.0, 1000.0), X.Rotation(
        math.pi / 2, r.Vector3d(0.0, 0.0, 1.0), P(0, 0, 0))), attribute(fenster))
    f.Objects.AddBrep(quader(1000, 1000, 0, 500, 500, 900), attribute(stuhl, "Stuhl"))
    f.Objects.AddBrep(quader(90000, 0, 0, 500, 500, 900), attribute(wand, "Rest", Visible=False))
    f.Objects.AddLine(P(0, 0, 0), P(8000, 0, 0), attribute(haus))
    f.Objects.AddTextDot("Achse A", P(0, 0, 0), attribute(haus))
    f.Write(f"{ziel}/haus_mm.3dm", 8)


def weit_m(ziel):
    """Meter, Fassung 7, Landeskoordinaten: 10 x 8 x 6 m ohne Netz, daneben ein Netz mit Zentimetern."""
    f = datei(r.UnitSystem.Meters)
    nr = ebene(f, "Bestand")
    f.Objects.AddBrep(quader(2600000.25, 1200000.75, 431.5, 10, 8, 6), attribute(nr, "Turnhalle"))
    f.Objects.AddMesh(netz_aus([(2600020.01, 1200000.02, 431.5), (2600020.06, 1200000.02, 431.5),
                                (2600020.06, 1200000.05, 431.5), (2600020.01, 1200000.05, 431.5)],
                               [(0, 1, 2, 3)], True), attribute(nr, "Lasche"))
    f.Write(f"{ziel}/weit_m.3dm", 7)


def alt_v4(ziel):
    """Zentimeter, Fassung 4 (Rhino 4, 2007): Säule, Kugel, Tonnendach; nichts davon hat ein Netz."""
    f = datei(r.UnitSystem.Centimeters)
    nr = ebene(f, "Tragwerk")
    f.Objects.AddBrep(r.Brep.CreateFromCylinder(r.Cylinder(r.Circle(P(0, 0, 0), 50.0), 300.0), True, True),
                      attribute(nr, "Säule"))
    f.Objects.AddBrep(r.Brep.CreateFromSphere(r.Sphere(P(500, 0, 100), 100.0)), attribute(nr, "Kugel"))
    boegen = [r.ArcCurve(r.Arc(P(0, y, 0), P(200, y, 200), P(400, y, 0))) for y in (500, 1500)]
    f.Objects.AddSurface(r.NurbsSurface.CreateRuledSurface(*boegen), attribute(nr, "Tonne"))
    f.Write(f"{ziel}/alt_v4.3dm", 4)


def ohne_einheit(ziel):
    f = datei(getattr(r.UnitSystem, "None"))
    f.Objects.AddBrep(quader(0, 0, 0, 10, 8, 6))
    f.Write(f"{ziel}/ohne_einheit.3dm", 8)


def nur_linien(ziel):
    f = datei(r.UnitSystem.Meters)
    f.Objects.AddLine(P(0, 0, 0), P(8, 0, 0))
    f.Objects.AddCircle(r.Circle(P(0, 0, 0), 2.0))
    f.Write(f"{ziel}/nur_linien.3dm", 8)


def stolpersteine(ziel):
    """Meter. Nur für die Proben am echten Leser, liegt nicht als Datei bei."""
    f = datei(r.UnitSystem.Meters)
    rot, blau = ebene(f, "Rot", (255, 0, 0, 255)), ebene(f, "Blau", (0, 0, 255, 255))
    f.Objects.AddBrep(r.Brep.CreateTrimmedPlane(r.Plane(P(0, 0, 0), r.Vector3d(0.0, 0.0, 1.0)), zug(
        (0, 0, 0), (6, 0, 0), (6, 2, 0), (2, 2, 0), (2, 5, 0), (0, 5, 0))), attribute(rot, "Winkel"))
    platte = r.Extrusion.Create(zug((0, 0, 0), (10, 0, 0), (10, 5, 0), (0, 5, 0)), 1.0, True)
    for k in range(4):
        platte.AddInnerProfile(zug(*((1 + 2 * k + x, 1 + y, 0) for x, y in ((0, 0), (1, 0), (1, 1), (0, 1)))))
    platte.AddInnerProfile(r.ArcCurve(r.Circle(P(5, 3.5, 0), 1.0)))
    f.Objects.AddExtrusion(platte, attribute(rot, "Lochplatte"))
    f.Objects.AddBrep(r.Brep.CreateFromTorus(r.Torus(r.Plane(P(20, 20, 0), r.Vector3d(0.0, 0.0, 1.0)), 4.0, 1.0)),
                      attribute(rot, "Ring"))
    f.Objects.AddSurface(r.NurbsSurface.CreateRuledSurface(
        r.LineCurve(P(0, 40, 0), P(10, 40, 5)), r.LineCurve(P(0, 50, 5), P(10, 50, 0))), attribute(rot, "Schale"))
    vom_block = dict(ColorSource=r.ObjectColorSource.ColorFromParent,
                     MaterialSource=r.ObjectMaterialSource.MaterialFromParent)
    kern = f.InstanceDefinitions.Add("Kern", "", "", "", P(0, 0, 0), [quader(0, 0, 0, 1, 1, 1)],
                                     [attribute(rot, "Kern", **vom_block)])
    dreh = X.Rotation(math.pi / 4, r.Vector3d(0.0, 0.0, 1.0), P(0, 0, 0))
    for sx in (3.0, -3.0):                            # erst drehen, dann strecken: eine Scherung
        f.Objects.AddInstanceObject(kern, X.Multiply(X.Diagonal(sx, 1.0, 1.0), dreh), attribute(blau))
    fremd = f.InstanceDefinitions.AddLinked("fremd.3dm", "Verknüpft", "")
    f.Objects.AddInstanceObject(fremd, X.Translation(0.0, 0.0, 0.0), attribute(blau))
    kaputt = netz_aus([(0, 0, 0), (1, 0, 0), (1, 1, 0)], [(0, 1, 2)])
    kaputt.Vertices.SetVertex(2, float("nan"), 0.0, 0.0)
    f.Objects.AddMesh(kaputt, attribute(rot))
    f.Objects.AddBrep(quader(9e6, 0, 0, 1, 1, 1), attribute(rot, "Verirrt"))
    f.Write(f"{ziel}/stolpersteine.3dm", 8)


def weit_rund(ziel):
    """Millimeter bei 2600 km, Netze einfach genau gespeichert: schon in der Datei auf 256 mm gerundet."""
    def rund(netz):
        netz.Vertices.UseDoublePrecisionVertices = False
        return netz
    f = datei(r.UnitSystem.Millimeters)
    haus = quader(2.6e9 + 77, 1.2e9 + 33, 0, 10000, 8000, 6000)
    for flaeche in haus.Faces:
        ecken = [flaeche.PointAt(*(lambda q: (q.X, q.Y))(t.PointAt(t.Domain.T0))) for t in flaeche.OuterLoop.Trims]
        flaeche.SetMesh(r.MeshType.Render, rund(netz_aus([(q.X, q.Y, q.Z) for q in ecken], [(0, 1, 2, 3)])))
    f.Objects.AddBrep(haus)
    f.Objects.AddMesh(rund(netz_aus([(2.6e9, 1.2e9, 0), (2.6e9 + 1000, 1.2e9, 0), (2.6e9, 1.2e9 + 1000, 0)],
                                    [(0, 1, 2)])))
    f.Write(f"{ziel}/weit_rund.3dm", 8)


def blocklawine(ziel):
    """Sieben Stufen zu je zehn Blöcken: 40 KB auf der Platte, zehn Millionen Teile im Bild."""
    f = datei(r.UnitSystem.Meters)
    a = r.ObjectAttributes()
    nr = f.InstanceDefinitions.Add("Stein", "", "", "", P(0, 0, 0), [quader(0, 0, 0, 1, 1, 1)], [a])
    for k in range(7):
        kennung = f.InstanceDefinitions.FindIndex(nr).Id
        nr = f.InstanceDefinitions.Add(f"Stufe {k}", "", "", "", P(0, 0, 0), [
            r.InstanceReferenceGeometry(kennung, X.Translation(float(q * 2 ** k), 0.0, 0.0)) for q in range(10)],
            [a] * 10)
    f.Objects.AddInstanceObject(nr, X.Translation(0.0, 0.0, 0.0))
    f.Write(f"{ziel}/blocklawine.3dm", 8)


def verluste(ziel):
    """Meter. Physikalische Materialien, eine Textur, ein halber Block und ein Körper im Layout."""
    f = datei(r.UnitSystem.Meters)
    nr = ebene(f, "Ausbau")
    kupfer, glas, holz = r.Material(), r.Material(), r.Material()
    kupfer.Name, glas.Name, holz.Name = "Kupfer", "Scheibenglas", "Eiche"
    kupfer.ToPhysicallyBased()
    p = kupfer.PhysicallyBased
    p.BaseColor, p.Metallic, p.Roughness = r.Color4f(0.9, 0.3, 0.1, 1.0), 1.0, 0.15
    glas.ToPhysicallyBased()
    glas.PhysicallyBased.Opacity, glas.PhysicallyBased.Roughness = 0.1, 0.02
    holz.DiffuseColor = (150, 100, 60, 255)
    holz.SetBitmapTexture("eiche.jpg")
    for k, m in enumerate((kupfer, glas, holz)):
        f.Materials.Add(m)
        f.Objects.AddBrep(quader(3 * k, 0, 0, 1, 1, 1), attribute(
            nr, m.Name, MaterialIndex=k, MaterialSource=r.ObjectMaterialSource.MaterialFromObject))
    halb = f.InstanceDefinitions.Add("Halb", "", "", "", P(0, 0, 0), [quader(0, 5, 0, 1, 1, 1), quader(2, 5, 0, 1, 1, 1)],
                                     [attribute(nr, "bleibt"), attribute(nr, "weg")])
    for x in (0.0, 5.0):
        f.Objects.AddInstanceObject(halb, X.Translation(x, 0.0, 0.0), attribute(nr))
    for o in list(f.Objects):
        if o.Attributes.Name == "weg":
            f.Objects.Delete(o.Attributes.ObjectId)
    f.Objects.AddBrep(quader(0, 0, 0, 9, 9, 9), attribute(nr, "Plankopf", Space=r.ActiveSpace.PageSpace))
    f.Write(f"{ziel}/verluste.3dm", 8)


def speicherfresser(ziel):
    """Zwei Millionen Punkte an einem Ort: rund 70 KB auf der Platte, ein knappes Gigabyte beim Lesen."""
    f = datei(r.UnitSystem.Meters)
    m = r.Mesh()
    for _ in range(2000000):
        m.Vertices.Add(0.0, 0.0, 0.0)
    m.Vertices.Add(1.0, 0.0, 0.0)
    m.Vertices.Add(0.0, 1.0, 0.0)
    m.Faces.AddFace(0, 2000000, 2000001)
    f.Objects.AddMesh(m)
    f.Write(f"{ziel}/speicherfresser.3dm", 8)


BEILAGE = (haus_mm, weit_m, alt_v4, ohne_einheit, nur_linien)

if __name__ == "__main__":
    for schreibe in [globals()[n] for n in sys.argv[2:]] or BEILAGE:
        schreibe(sys.argv[1])
