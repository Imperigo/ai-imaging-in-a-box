"""A1802, Satz 1: das Linienbild an einem Haus mit bekannter Kantenliste, in echtem Blender.

Geprüft wird in beide Richtungen: Auf jeder sichtbaren Kante der Liste steht eine Linie, und keine
Linie steht abseits einer Kante. Die Wand trägt ein Schachbrett und das Haus wirft Schatten; beides
darf keine Linie ergeben. Ohne Blender entfällt die Datei.
"""
from __future__ import annotations

import json
import math
import shutil
import struct

import pytest

from aiimaging import bildlesen, bildschreiben, maske, seams, umrisshalt


def _blender_da() -> bool:
    try:
        return bool(shutil.which(seams.finde_blender()))
    except seams.SeamError:
        return False


# Gesammelt wird immer: Die Testzahl im README darf nicht vom Rechner abhängen.
pytestmark = pytest.mark.skipif(not _blender_da(), reason="Blender ist auf diesem Rechner nicht da")

B, H, BRENNWEITE = 512, 384, 30.0
AUGE, ZIEL = (-6.0, -13.0, 4.0), (4.0, 2.0, 2.2)


def _quader(lo, hi):
    e = [(x, y, z) for z in (lo[2], hi[2]) for y in (lo[1], hi[1]) for x in (lo[0], hi[0])]
    flaechen = [(0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (2, 6, 7, 3), (0, 4, 6, 2), (1, 3, 7, 5)]
    kanten = [(i, j) for i in range(8) for j in range(i) if bin(i ^ j).count("1") == 1]
    return [[e[i] for i in f] for f in flaechen], [(e[i], e[j]) for i, j in kanten]


def _dach():
    """Satteldach, First längs x, allseitig 0,5 m Überstand."""
    x0, x1, y0, y1, z0, z1, m = -0.5, 8.5, -0.5, 6.5, 3.0, 5.2, 3.0
    a, b, c, d = (x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0)
    f, g = (x0, m, z1), (x1, m, z1)
    return ([[a, d, c, b], [a, b, g, f], [d, f, g, c], [a, f, d], [b, c, g]],
            [(a, b), (b, c), (c, d), (d, a), (f, g), (a, f), (d, f), (b, g), (c, g)])


#: Bauteil: Material, Quader. Die Vorderwand hat eine Öffnung (x 3..5, z 0..2,2).
WAND = [((0, 0, 0), (3, .3, 3)), ((5, 0, 0), (8, .3, 3)), ((3, 0, 2.2), (5, .3, 3)),
        ((0, .3, 0), (.3, 6, 3)), ((7.7, .3, 0), (8, 6, 3)), ((.3, 5.7, 0), (7.7, 6, 3))]
VORDACH = [((2.5, -2, 2.4), (5.5, 0, 2.6))]
STUETZE_L, STUETZE_R = [((2.6, -1.9, 0), (2.8, -1.7, 2.4))], [((5.2, -1.9, 0), (5.4, -1.7, 2.4))]
BODEN = [((-12, -12, -.2), (20, 16, 0))]

#: Die Kanten, die eine Linie brauchen (von Hand aus den Massen; verdeckte Stücke fallen weg).
KANTEN = {
    "Oeffnung": [((3, 0, 0), (3, 0, 2.2)), ((5, 0, 0), (5, 0, 2.2)), ((3, 0, 2.2), (5, 0, 2.2))],
    "Stuetze links": [((2.6, -1.9, 0), (2.6, -1.9, 2.4)), ((2.8, -1.9, 0), (2.8, -1.9, 2.4)),
                      ((2.6, -1.7, 0), (2.6, -1.7, 2.4))],
    "Stuetze rechts": [((5.2, -1.9, 0), (5.2, -1.9, 2.4)), ((5.4, -1.9, 0), (5.4, -1.9, 2.4)),
                       ((5.2, -1.7, 0), (5.2, -1.7, 2.4))],
    "Vordach": [((2.5, -2, z), (5.5, -2, z)) for z in (2.4, 2.6)]
               + [((2.5, -2, z), (2.5, 0, z)) for z in (2.4, 2.6)]
               + [((x, -2, 2.4), (x, -2, 2.6)) for x in (2.5, 5.5)],
    "Dach": [((-.5, -.5, 3), (8.5, -.5, 3)), ((-.5, 3, 5.2), (8.5, 3, 5.2)),
             ((-.5, -.5, 3), (-.5, 3, 5.2)), ((-.5, 6.5, 3), (-.5, 3, 5.2)),
             ((8.5, -.5, 3), (8.5, 3, 5.2)), ((-.5, -.5, 3), (-.5, 6.5, 3))],
    "Hausecke und Fuss": [((0, 0, 0), (0, 0, 3)), ((0, 0, 0), (3, 0, 0)), ((5, 0, 0), (8, 0, 0)),
                          ((8, 0, 0), (8, 0, 3)), ((0, 0, 0), (0, 6, 0))],
}


def _teile():
    def aus(quader):
        fl, ka = [], []
        for lo, hi in quader:
            f, k = _quader(lo, hi)
            fl, ka = fl + f, ka + k
        return fl, ka
    return {"Wand": aus(WAND), "Dach": _dach(), "Vordach": aus(VORDACH), "Stuetze": aus(STUETZE_L),
            "Stuetze rechts": aus(STUETZE_R), "Gelaende": aus(BODEN)}


def _dreiecke():
    return [(f[0], f[i], f[i + 1]) for fl, _ in _teile().values() for f in fl
            for i in range(1, len(f) - 1)]


def _glb(pfad, tmp, stoffname=None, dazu=None, teile=None):
    """glb von Hand: ein Netz je Bauteil, die Wand mit einem Schachbrett als Farbe.

    ``stoffname`` gibt allen Materialien denselben Namen, ``dazu`` nennt weitere Bauteile,
    ``teile`` ersetzt das Haus.
    """
    muster = [1.0 if (x // 4 + y // 4) % 2 else 0.1 for y in range(64) for x in range(64)]
    bildschreiben.schreibe_graustufen_png(tmp / "muster.png", muster, 64, 64, bittiefe=8)
    roh, sichten, zugriffe, netze, knoten, stoffe = b"", [], [], [], [], []
    for nr, (name, (flaechen, _)) in enumerate({**(teile or _teile()), **(dazu or {})}.items()):
        orte, uv = [], []
        for f in flaechen:
            for i in range(1, len(f) - 1):
                for x, y, z in (f[0], f[i], f[i + 1]):
                    orte.append((x, z, -y))                    # glTF: y zeigt nach oben
                    uv.append((x * .5, z * .5))
        for art, werte in (("VEC3", orte), ("VEC2", uv)):
            sichten.append({"buffer": 0, "byteOffset": len(roh), "byteLength":
                            4 * len(werte) * len(werte[0])})
            z = {"bufferView": len(sichten) - 1, "componentType": 5126, "count": len(werte),
                 "type": art}
            if art == "VEC3":
                z.update(min=[min(w[i] for w in werte) for i in range(3)],
                         max=[max(w[i] for w in werte) for i in range(3)])
            zugriffe.append(z)
            roh += b"".join(struct.pack(f"<{len(w)}f", *w) for w in werte)
        netze.append({"name": name, "primitives": [{"attributes": {
            "POSITION": 2 * nr, "TEXCOORD_0": 2 * nr + 1}, "material": nr}]})
        knoten.append({"name": name, "mesh": nr})
        stoffe.append({"name": stoffname or name, "doubleSided": True, "pbrMetallicRoughness": (
            {"baseColorTexture": {"index": 0}} if name == "Wand" else
            {"baseColorFactor": [.7, .7, .7, 1]})})
    bild = (tmp / "muster.png").read_bytes()
    sichten.append({"buffer": 0, "byteOffset": len(roh), "byteLength": len(bild)})
    roh += bild + b"\0" * (-len(bild) % 4)
    kopf = json.dumps({
        "asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": list(range(len(knoten)))}],
        "nodes": knoten, "meshes": netze, "materials": stoffe, "accessors": zugriffe,
        "bufferViews": sichten, "buffers": [{"byteLength": len(roh)}], "textures": [{"source": 0}],
        "images": [{"bufferView": len(sichten) - 1, "mimeType": "image/png"}]}).encode()
    kopf += b" " * (-len(kopf) % 4)
    pfad.write_bytes(struct.pack("<4sII", b"glTF", 2, 28 + len(kopf) + len(roh))
                     + struct.pack("<I4s", len(kopf), b"JSON") + kopf
                     + struct.pack("<I4s", len(roh), b"BIN\0") + roh)


def _minus(a, b):
    return tuple(x - y for x, y in zip(a, b))


def _mal(a, b):
    return sum(x * y for x, y in zip(a, b))


def _kreuz(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _einheit(a):
    n = math.sqrt(_mal(a, a))
    return tuple(x / n for x in a)


VOR = _einheit(_minus(ZIEL, AUGE))
RECHTS = _einheit(_kreuz(VOR, (0, 0, 1)))
OBEN = _kreuz(RECHTS, VOR)


def _im_bild(p):
    d = _minus(p, AUGE)
    t = _mal(d, VOR)
    if t <= 0.1:
        return None
    s = BRENNWEITE / 36.0 * B / t
    return B / 2 + _mal(d, RECHTS) * s, H / 2 - _mal(d, OBEN) * s


def _verdeckt(p, dreiecke):
    d = _minus(p, AUGE)
    for a, b, c in dreiecke:
        e1, e2 = _minus(b, a), _minus(c, a)
        q = _kreuz(d, e2)
        det = _mal(e1, q)
        if abs(det) < 1e-12:
            continue
        s = _minus(AUGE, a)
        u, r = _mal(s, q) / det, _kreuz(s, e1)
        v = _mal(d, r) / det
        if u >= -1e-9 and v >= -1e-9 and u + v <= 1 + 1e-9 and 1e-6 < _mal(e2, r) / det < 1 - 2e-3:
            return True
    return False


def _punkte(kante):
    (p, q), n = kante, 60
    return [tuple(a + (b - a) * (i + .5) / n for a, b in zip(p, q)) for i in range(n)]


@pytest.fixture(scope="module")
def laeufe(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("a1802")
    _glb(tmp / "haus.glb", tmp)
    aus = {}
    for name, starte in (("mit", umrisshalt.starte_mit_linien()), ("ohne", seams._default_starte)):
        aus[name] = seams.glb_zu_multipass(
            tmp / "haus.glb", tmp / name, up_axis="Y", aufloesung=B, hoehe=H, samples=4, auge=AUGE,
            blick_auf=ZIEL, brennweite=BRENNWEITE, _starte=starte)
    return aus


@pytest.fixture(scope="module")
def linien(laeufe):
    werte, b, h = bildlesen.lies_png_graustufen(laeufe["mit"]["linien"]["png"])
    assert (b, h) == (B, H) and set(werte) == {0.0, 1.0}
    return {(i % B, i // B) for i, w in enumerate(werte) if w}


@pytest.mark.parametrize("bauteil", list(KANTEN))
def test_auf_jeder_sichtbaren_kante_steht_eine_linie(linien, bauteil):
    dreiecke, gesehen, getroffen = _dreiecke(), 0, 0
    for kante in KANTEN[bauteil]:
        for p in _punkte(kante):
            ort = _im_bild(p)
            if ort is None or not (2 < ort[0] < B - 2 and 2 < ort[1] < H - 2) \
                    or _verdeckt(p, dreiecke):
                continue
            gesehen += 1
            x, y = int(ort[0]), int(ort[1])
            getroffen += any((x + i, y + j) in linien for i in (-1, 0, 1) for j in (-1, 0, 1))
    assert gesehen >= 60, f"{bauteil}: nur {gesehen} sichtbare Punkte, die Probe prüft nichts"
    assert getroffen >= 0.95 * gesehen, f"{bauteil}: {getroffen} von {gesehen}"


def test_keine_linie_abseits_einer_kante(linien):
    """Schachbrett und Schatten liegen mitten in Flächen; stünden sie im Linienbild, fiele es auf."""
    strecken = [(a, b) for _, ka in _teile().values() for p, q in ka
                if (a := _im_bild(p)) and (b := _im_bild(q))]

    def abstand(x, y, a, b):
        dx, dy = b[0] - a[0], b[1] - a[1]
        l2 = dx * dx + dy * dy or 1e-9
        t = min(1, max(0, ((x - a[0]) * dx + (y - a[1]) * dy) / l2))
        return math.hypot(x - a[0] - t * dx, y - a[1] - t * dy)

    fremd = [(x, y) for x, y in sorted(linien)
             if min(abstand(x + .5, y + .5, a, b) for a, b in strecken) > 1.6]
    assert not fremd, f"{len(fremd)} von {len(linien)}, zum Beispiel {fremd[:8]}"


def test_schoenbild_traegt_wirklich_muster_und_schatten(laeufe):
    """Gegenprobe zur Probe darüber: Im Render sind Schachbrett und Schatten da."""
    werte, _, _ = bildlesen.lies_png_luminanz(laeufe["mit"]["beauty_png"])

    def helligkeit(p):
        x, y = _im_bild(p)
        return werte[int(y) * B + int(x)]

    # Wandstück links der Öffnung, unter dem Schatten der Traufe
    wand = [helligkeit((.3 + i * .05, 0, 1 + j * .05)) for i in range(40) for j in range(20)]
    assert max(wand) - min(wand) > 0.2


def test_ohne_den_schalter_bleibt_alles_wie_vorher(laeufe):
    mit, ohne = laeufe["mit"], laeufe["ohne"]
    assert "linien" not in ohne
    for feld in ("beauty_png", "material_id_png", "depth_png"):
        a, b = (bildlesen.lies_png_luminanz(x[feld])[0] for x in (mit, ohne))
        assert list(a) == list(b), feld


def test_die_maske_dieses_laufs_haelt_nur_das_haus(laeufe, tmp_path):
    """Der ganze Weg am echten Bericht: Material-ID, Haltemaske, Linien nur am Haus."""
    bericht = laeufe["mit"]
    befund = maske.maske_aus_bericht(bericht)
    assert umrisshalt.pruefe_haus_maske(befund, bericht) is None
    stand = umrisshalt.schreibe_haus_halten_png(tmp_path / "h.png", befund, B, H, bericht=bericht)
    werte, _, _ = bildlesen.lies_png_graustufen(tmp_path / "h.png")

    def wert(p):
        x, y = _im_bild(p)
        return werte[int(y) * B + int(x)]

    assert 0 < stand["anteil_haus"] < 0.5
    assert wert((1, 0, 1)) == 1.0 and wert((4, 1, 4)) == 1.0          # Wand, Dach
    assert wert((2.7, -1.9, 1)) == 1.0 and wert((-3, -5, 0)) == 0.0   # Stütze, Boden vorn
    am_haus = umrisshalt.schreibe_linien_am_haus(tmp_path / "l.png", bericht["linien"]["png"],
                                                 befund["maske"], B, H)
    linien, _, _ = bildlesen.lies_png_graustufen(tmp_path / "l.png")
    assert 0 < am_haus["linienpunkte"] < bericht["linien"]["punkte"]
    assert not any(linien[y * B + x] for y in range(H) for x in range(100))   # Horizont weg


def test_heissen_haus_und_boden_gleich_sagt_es_der_lauf(tmp_path):
    _glb(tmp_path / "g.glb", tmp_path, stoffname="Beton")
    bericht = seams.glb_zu_multipass(tmp_path / "g.glb", tmp_path / "aus", up_axis="Y",
                                     aufloesung=128, hoehe=96, samples=1, auge=AUGE, blick_auf=ZIEL,
                                     brennweite=BRENNWEITE)
    with pytest.raises(umrisshalt.UmrissHaltenError, match="heisst alles gleich .Beton"):
        umrisshalt.schreibe_haus_halten_png(tmp_path / "h.png", maske.maske_aus_bericht(bericht),
                                            128, 96, bericht=bericht)
    assert not (tmp_path / "h.png").exists()


def test_ueberlappende_waende_in_einer_ebene_bleiben_ruhig(tmp_path):
    """Runde 2: An «Haus am Hang» füllten sich drei Hausecken mit Zufallslinien, weil sich dort
    zwei Wände in derselben Ebene überlappen. Hier überlappt eine zweite Wand die Hausecke."""
    _glb(tmp_path / "u.glb", tmp_path, dazu={"Wand zwei": _quader((0, 0, 0), (1.5, 4, 3))})
    bericht = seams.glb_zu_multipass(tmp_path / "u.glb", tmp_path / "aus", up_axis="Y",
                                     aufloesung=B, hoehe=H, samples=1, auge=AUGE, blick_auf=ZIEL,
                                     brennweite=BRENNWEITE, _starte=umrisshalt.starte_mit_linien())
    werte, _, _ = bildlesen.lies_png_graustufen(bericht["linien"]["png"])
    nummern = bildlesen.lies_png_farben(bericht["material_id_png"])[0]

    def flaeche(punkte):
        orte = [_im_bild(p) for p in punkte]
        return [int(y) * B + int(x) for x, y in orte]

    vorn = flaeche([(.2 + i * .04, 0, .3 + j * .04) for i in range(28) for j in range(50)])
    seite = flaeche([(0, .2 + i * .1, .3 + j * .04) for i in range(34) for j in range(50)])
    assert len({nummern[i] for i in vorn}) == 2, "kein Wechsel, die Probe prüft nichts"
    assert sum(werte[i] for i in vorn + seite) == 0
    ecke = [_im_bild((0, 0, z / 20)) for z in range(4, 56)]
    assert all(any(werte[int(y) * B + int(x) + d] for d in (-1, 0, 1)) for x, y in ecke)


#: Das Demohaus «Haus am Hang» ohne Bäume und Gelände, Masse aus dem abgelegten glb (sha256
#: 25578916175e…), dort mit y nach oben: Bauteil, kleinste und grösste Ecke in Metern.
HAUS_AM_HANG = (
    ("Sockel", (-8.2, 0.0, -5.2), (8.2, 0.5, 5.2)),
    ("EG_Wand_Nord", (-8.0, 0.5, -5.0), (8.0, 3.5, -4.7)),
    ("EG_Wand_West", (-8.0, 0.5, -5.0), (-7.7, 3.5, 5.0)),
    ("EG_Wand_Ost", (7.7, 0.5, -5.0), (8.0, 3.5, 5.0)),
    ("EG_Wand_Sued_West", (-8.0, 0.5, 4.7), (-3.0, 3.5, 5.0)),
    ("EG_Wand_Sued_Ost", (5.0, 0.5, 4.7), (8.0, 3.5, 5.0)),
    ("EG_Fensterband_Sued", (-3.0, 0.7, 4.87), (5.0, 3.3, 4.93)),
    ("EG_Fensterrahmen_Sued", (-3.1, 3.29, 4.87), (5.1, 3.41, 4.97)),
    ("Decke_EG", (-8.0, 3.5, -5.0), (8.0, 3.8, 5.0)),
    ("OG_Wand_Nord", (-5.0, 3.8, -5.0), (8.0, 6.5, -4.7)),
    ("OG_Wand_West", (-5.0, 3.8, -5.0), (-4.7, 6.5, 7.0)),
    ("OG_Wand_Ost", (7.7, 3.8, -5.0), (8.0, 6.5, 7.0)),
    ("OG_Wand_Sued_West", (-4.7, 3.8, 6.7), (-2.3, 6.5, 7.0)),
    ("OG_Wand_Sued_Ost", (5.5, 3.8, 6.7), (7.7, 6.5, 7.0)),
    ("Dach", (-5.2, 6.5, -5.2), (8.2, 6.8, 7.2)),
)


def test_haus_am_hang_keine_zufallslinien_an_der_hausecke(tmp_path):
    """Runde 2, am echten Haus: Süd- und Westwand überlappen an der Ecke auf 30 cm, bündig."""
    def ort(x, y, z):                                  # die Südwestecke steht bei (0, 0) im Bild
        return x + 8.0, 5.0 - z, y - 0.5
    _glb(tmp_path / "h.glb", tmp_path, teile={
        name: _quader(tuple(map(min, ort(*lo), ort(*hi))), tuple(map(max, ort(*lo), ort(*hi))))
        for name, lo, hi in HAUS_AM_HANG})
    bericht = seams.glb_zu_multipass(tmp_path / "h.glb", tmp_path / "aus", up_axis="Y",
                                     aufloesung=B, hoehe=H, samples=1, auge=AUGE, blick_auf=ZIEL,
                                     brennweite=BRENNWEITE, _starte=umrisshalt.starte_mit_linien())
    werte, _, _ = bildlesen.lies_png_graustufen(bericht["linien"]["png"])

    def wert(p, dx=0, dy=0):
        x, y = _im_bild(p)
        return werte[(int(y) + dy) * B + int(x) + dx]

    sued = [(.12 + i * .04, 0, .3 + j * .04) for i in range(20) for j in range(62)]
    west = [(0, .15 + i * .05, .3 + j * .04) for i in range(20) for j in range(62)]
    assert sum(map(wert, sued + west)) == 0
    # Die echten Kanten daneben: Hausecke über die Wandhöhe und Deckenkante bis an die Ecke.
    assert all(any(wert((0, 0, .1 + j * .05), dx=d) for d in (-1, 0, 1)) for j in range(56))
    assert all(any(wert((.02 + i * .04, 0, 3.0), dy=d) for d in (-1, 0, 1)) for i in range(60))
