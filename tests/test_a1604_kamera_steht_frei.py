"""A1604 «Kamera steht frei»: kein schwarzes Bild ohne Erklärung, und die Vorschau zeigt das Bild.

Drei Schichten: die Rechnung in ``kameras``, die Vorschau der Knotenansicht und derselbe Weg durch das
echte Blender, wo es eines gibt. Alle Szenen sind erfunden und entstehen hier.
"""
from __future__ import annotations

import json
import struct
import time

import pytest

from aiimaging import gelaende, glbbox, kameras, knotenweg, seams, umfeld
from test_a0851_klick_zum_bild import server_modul  # noqa: F401
from test_a1596_augenhoehe import (HAUS, TIEF, ZWEI_LAGEN, _flaechen_glb, _hang, _mit_blender, _platte, _quader,
                                   _ring, _ringkoerper)

NACHBAR = ((-8.0, -36.0, 0.0), (8.0, -24.0, 9.0))
EBENE = _platte(-60, -60, 60, 60, 0)


def _gewendet(flaechen) -> list:
    return [list(reversed(f)) for f in flaechen]


def _in(flaechen, punkt) -> bool:
    return kameras.in_geschlossenem_koerper(kameras.gelaende_dreiecke(flaechen), punkt)


# ───────────────────────────────────────────────────────────── in einem Körper oder nicht

WUERFEL = _quader((0, 0, 0), (4, 4, 4))
HOHL = WUERFEL + _gewendet(_quader((1, 1, 1), (3, 3, 3)))


#: Boden, Decke und zwei Mauern, darüber noch ein Geschoss: ein Netz, Fläche auf Fläche.
BUENDIG = [f for z in (0, 5) for lo, hi in (((0, 0, z), (4, 4, z + 1)), ((0, 0, z + 1), (1, 4, z + 4)),
                                            ((3, 0, z + 1), (4, 4, z + 4)), ((0, 0, z + 4), (4, 4, z + 5)))
           for f in _quader(lo, hi)]


@pytest.mark.parametrize("name, flaechen, punkt, soll", [
    ("im Würfel", WUERFEL, (2, 2, 2), True),
    ("daneben", WUERFEL, (5, 2, 2), False),
    ("darunter", WUERFEL, (2, 2, -1), False),
    ("darüber", WUERFEL, (2, 2, 5), False),
    ("in der Mauer eines hohlen Hauses", HOHL, (0.5, 2, 2), True),
    ("im Hohlraum", HOHL, (2, 2, 2), False),
    ("nach innen gewendet", _gewendet(WUERFEL), (2, 2, 2), True),
    ("nach innen gewendet, in der Mauer", _gewendet(HOHL), (0.5, 2, 2), True),
    ("nach innen gewendet, im Hohlraum", _gewendet(HOHL), (2, 2, 2), False),
    ("im Zimmer, die Bauteile liegen bündig in einem Netz", BUENDIG, (2, 2, 2), False),
    ("daneben, die Bauteile liegen bündig in einem Netz", BUENDIG, (-1, 2, 2), False),
    ("in der Decke, die Bauteile liegen bündig in einem Netz", BUENDIG, (2.3, 2.1, 4.5), True),
    ("im Zimmer, bündig und mit falschen Seiten", _gewendet(BUENDIG[:3]) + BUENDIG[3:], (2, 2, 2), False),
    ("ohne Boden", WUERFEL[1:], (2, 2, 2), False),
    ("ohne Boden, nah unter dem Dach", WUERFEL[1:], (2, 2, 3.9), False),
    ("eine Seite falsch herum", [WUERFEL[0], *_gewendet(WUERFEL[1:3]), *WUERFEL[3:]], (2, 2, 2), True),
    ("eine Seite falsch herum, nah an der Wand", [WUERFEL[0], *_gewendet(WUERFEL[1:3]), *WUERFEL[3:]], (0.03, 2, 2),
     True),
    ("eine Seite falsch herum, daneben", [WUERFEL[0], *_gewendet(WUERFEL[1:3]), *WUERFEL[3:]], (5, 2, 2), False),
    ("jede Fläche doppelt, von beiden Seiten", WUERFEL + _gewendet(WUERFEL), (2, 2, 2), True),
    ("jede Fläche doppelt, daneben", WUERFEL + _gewendet(WUERFEL), (-1, 2, 2), False),
    ("jede Fläche doppelt, im Hohlraum", HOHL + _gewendet(HOHL), (2, 2, 2), False),
    ("mit offener Fläche im selben Netz", WUERFEL + _platte(-9, -9, 9, 9, 7), (2, 2, 2), True),
    ("zwischen vier Mauern", _ringkoerper(2, 3, 0, 3), (0, 0, 1.5), False),
    ("in einer der vier Mauern", _ringkoerper(2, 3, 0, 3), (2.5, 0, 1.5), True),
    ("in zwei Körpern zugleich", WUERFEL + _quader((1, 1, 1), (9, 9, 9)), (2, 2, 2), True),
    ("auf null gedrückt", _quader((0, 0, 2), (4, 4, 2)), (2, 2, 2), False),
    ("offene Fläche", _platte(-9, -9, 9, 9, 3), (2, 2, 2), False),
    ("unter einem offenen Dach, doppelt gezeichnet", WUERFEL[1:] + _gewendet(WUERFEL[1:]), (2, 2, 2), False),
    ("doppelt gezeichnete Wand", _platte(0, 0, 4, 4, 3) + _gewendet(_platte(0, 0, 4, 4, 3)), (2, 2, 2), False),
    ("nichts", [], (2, 2, 2), False),
])
def test_wann_ein_punkt_in_einem_koerper_steckt(name, flaechen, punkt, soll):
    assert _in(flaechen, punkt) is soll
    # Derselbe Körper gedreht und verschoben, weit weg vom Ursprung.
    def dreh(p):
        x, y, z = p
        return (0.8 * x - 0.6 * y + 500, 0.6 * x + 0.8 * y - 300, z + 400)
    assert _in([[dreh(p) for p in f] for f in flaechen], dreh(punkt)) is soll


def test_der_satz_nennt_das_teil_und_bleibt_ein_satz_zum_standpunkt(server_modul):
    satz = kameras.satz_im_koerper("Nachbar\n Nord")
    assert satz.startswith("Die Kamera stünde mitten in «Nachbar Nord». ") and kameras.satz_zum_standpunkt(satz) == satz
    assert len(kameras.satz_im_koerper("x" * 500)) < 160
    gezeigt = server_modul.klartext(f"SeamError: Blender endete mit Code 1:\n{satz}\n(StandpunktFehler in x.py)")
    assert gezeigt == satz, "der Knopf «Auf den Boden stellen» hülfe hier nicht"


# ───────────────────────────────────────────────────────────── welcher Boden zählt

def test_seitlich_zaehlt_das_naechste_gelaende_nicht_das_hoechste():
    """Gelände nur östlich, vom Standpunkt weg ansteigend."""
    steigt = [[(20, -40, 1.0), (40, -40, 11.0), (40, 40, 11.0), (20, 40, 1.0)],
              *_platte(22, -44, 40, -41, 6.0)]
    boden = kameras.boden_fuer_standpunkt(kameras.gelaende_dreiecke(steigt), 0, -39, HAUS)
    assert boden["z"] == pytest.approx(1.0, abs=0.01) and boden["abstand_m"] == pytest.approx(20.0, abs=0.01)


def _querhang(neigung, kante=-6.0) -> list:
    """Hang von West nach Ost und davor ein Vordach, das auch «Gelände» heisst, 3 m darüber."""
    def flaeche(x, y0, y1, h):
        return [[(-x, y0, -x * neigung + h), (x, y0, x * neigung + h), (x, y1, x * neigung + h),
                 (-x, y1, -x * neigung + h)]]
    return flaeche(60, -60, 60, 0) + flaeche(10, -60, kante, 3)


@pytest.mark.parametrize("neigung", [0.0, 0.1, 0.2, 0.3])
@pytest.mark.parametrize("ort", [(0, -20), (-6, -20), (6, -20), (0, -40)])
def test_unter_dem_vordach_am_querhang_steht_man_auf_dem_boden(neigung, ort):
    dreiecke = kameras.gelaende_dreiecke(_querhang(neigung))
    haus = ((-6, -5, -6 * neigung), (6, 5, 8))
    boden = kameras.boden_fuer_standpunkt(dreiecke, *ort, haus, gesetzt=True)
    assert boden["z"] == pytest.approx(neigung * ort[0], abs=0.01)
    assert kameras.steht_unter_gelaende(dreiecke, (*ort, boden["z"] + 1.7), boden) is None
    assert kameras.steht_unter_gelaende(dreiecke, (*ort, boden["z"] - 1.5), boden) == pytest.approx(boden["z"])


@pytest.mark.parametrize("name, flaechen", [
    ("Geländekörper", _ringkoerper(7, 60, -10, 0)), ("dünner Geländekörper", _ringkoerper(7, 60, -3, 0)),
    ("zwei Flächen", ZWEI_LAGEN), ("zwei Flächen, grosses Loch", _ring(8, 60, 0) + _platte(-60, -60, 60, 60, -5)),
    ("zwei Flächen, die obere fehlt im Norden", _platte(-60, -60, 60, -7, 0) + _platte(-60, -7, -7, 60, 0)
     + _platte(7, -7, 60, 60, 0) + _platte(-60, -60, 60, 60, -5))])
@pytest.mark.parametrize("neigung", [0.0, 0.3])
@pytest.mark.parametrize("haus", [HAUS, TIEF], ids=["ohne Keller", "mit Tiefgarage"])
def test_eine_schicht_unter_der_erde_wird_nie_zum_boden(name, flaechen, neigung, haus):
    dreiecke = [tuple((x, y, z + neigung * x) for x, y, z in d) for d in kameras.gelaende_dreiecke(flaechen)]
    for ort in ((0, -30), (25, -25), (-35, 10), (0, -15), (-8, -20), (0, 20)):
        assert (kameras.boden_fuer_standpunkt(dreiecke, *ort, haus, gesetzt=True)
                == kameras.boden_fuer_standpunkt(dreiecke, *ort, haus)), ort


def test_die_seite_zaehlt_unter_dem_vordach_ab_demselben_boden(server_modul, tmp_path):
    glb = _flaechen_glb(tmp_path / "m.glb", {"Wand": _quader(*HAUS), "gelaende": _querhang(0.2)})
    d = server_modul.boden_am_punkt(str(glb), "Y", 6, -20, augenhoehe=1.7, auge_z=2.9)
    assert d["z"] == pytest.approx(1.2, abs=0.01) and d["unter"] is None


# ───────────────────────────────────────────────────────────── die Vorschau

#: Je Szene steht die Kamera ohne Gelände falsch: im Hang, im Loch, tief unter dem Boden.
SZENEN = {"Hang": {"Wand": _quader(*HAUS), "gelaende": _hang(-150, -30, 150, 30)},
          "Untergeschoss": {"Wand": _quader((-6, -5, -6), (6, 5, 8)), "gelaende": _ring(12, 60, 1.5)},
          "Gelände nur daneben": {"Wand": _quader(*HAUS), "gelaende": _platte(20, -40, 60, 40, 2.5)}}


def _vorschau(glb, **k) -> dict:
    return {s["kuerzel"]: s for s in knotenweg.heim_standpunkte(str(glb), "Y", **k)["standpunkte"]}


@pytest.mark.parametrize("szene", list(SZENEN))
def test_die_vorschau_steht_ueber_dem_gelaende(tmp_path, szene):
    glb = _flaechen_glb(tmp_path / "m.glb", SZENEN[szene])
    g = gelaende.lies(str(glb), "Y")
    for s in _vorschau(glb).values():
        boden = kameras.boden_fuer_standpunkt(g["dreiecke"], *s["auge"][:2], g["box"])
        assert s["auge"][2] - boden["z"] == pytest.approx(1.7, abs=0.51), s["kuerzel"]


def test_ohne_gelaende_bleibt_die_vorschau_wie_sie_war(tmp_path):
    glb = _flaechen_glb(tmp_path / "m.glb", {"Wand": _quader(*HAUS)})
    assert {s["auge"][2] for s in _vorschau(glb).values()} == {1.7}


def test_unlesbares_gelaende_steht_an_der_vorschau(tmp_path, monkeypatch):
    monkeypatch.setattr(gelaende, "DREIECKE_HOECHSTENS", 1)
    glb = _flaechen_glb(tmp_path / "m.glb", SZENEN["Hang"])
    d = knotenweg.heim_standpunkte(str(glb), "Y")
    assert len(d["standpunkte"]) == 3 and "Gelände lässt sich hier nicht lesen" in d["satz"]


def test_die_autos_werden_um_dieselbe_kamera_geplant(tmp_path, monkeypatch):
    glb = _flaechen_glb(tmp_path / "m.glb", SZENEN["Untergeschoss"])
    gemerkt = {}
    echt = umfeld.plane
    monkeypatch.setattr(umfeld, "plane", lambda **k: gemerkt.update(k) or echt(**k))
    umfeld.plane_fuer_glb(str(glb), wunsch={"kategorien": ["autos"]}, seitenverhaeltnis=1.6)
    soll = _vorschau(glb, seitenverhaeltnis=1.6)
    assert len(gemerkt["kameras"]) == 3
    for k in gemerkt["kameras"]:
        assert list(k["auge"]) == pytest.approx(soll[k["kuerzel"]]["auge"], abs=0.002)


# ───────────────────────────────────────────────────────────── durch das echte Blender

echt = pytest.mark.skipif(not _mit_blender(), reason="kein Blender in dieser Umgebung")
VOR_DEM_HAUS = {"auge": (0, -30, 1.7), "blick_auf": (0, 0, 4)}


def _rechne(glb, aus, **k):
    return seams.glb_zu_multipass(glb, aus, up_axis="Y", aufloesung=64, samples=1, **k)["kamera"]


def _mit_knoten(glb, **knoten):
    """Knoten der glb ergänzen, etwa um eine Skalierung. Die Eckpunkte bleiben."""
    roh = glb.read_bytes()
    laenge = struct.unpack("<I", roh[12:16])[0]
    js = json.loads(roh[20:20 + laenge])
    for k in js["nodes"]:
        k.update(knoten.get(k["name"], {}))
    neu = json.dumps(js).encode()
    neu += b" " * (-len(neu) % 4)
    rest = roh[20 + laenge:]
    glb.write_bytes(struct.pack("<4sIIII", b"glTF", 2, 20 + len(neu) + len(rest), len(neu), 0x4E4F534A) + neu + rest)
    return glb


def _mal(flaechen, faktor) -> list:
    return [[tuple(v * faktor for v in p) for p in f] for f in flaechen]


@echt
@pytest.mark.parametrize("skalierung", [1.0, 0.001, -1.0])
def test_echt_im_nachbarhaus_gibt_es_kein_bild_sondern_den_namen(tmp_path, skalierung):
    teil = _mal(_quader(*NACHBAR), 1 / skalierung)       # gespiegelt sind im Netz die Seiten noch richtig
    glb = _mit_knoten(_flaechen_glb(tmp_path / "m.glb", {
        "Wand": _quader(*HAUS), "gelaende": EBENE, "Nachbar_Nord": _gewendet(teil) if skalierung < 0 else teil}),
        Nachbar_Nord={"scale": [skalierung] * 3})
    with pytest.raises(seams.SeamError) as f:
        _rechne(glb, tmp_path / "aus", **VOR_DEM_HAUS)
    assert kameras.satz_zum_standpunkt(f.value) == kameras.satz_im_koerper("Nachbar_Nord")
    assert _rechne(glb, tmp_path / "aus", auge=(12, -30, 1.7), blick_auf=(0, 0, 4))["auge"][0] == 12


@echt
def test_echt_ein_name_mit_dateipfad_kommt_nicht_in_den_satz(tmp_path):
    glb = _flaechen_glb(tmp_path / "m.glb", {
        "Wand": _quader(*HAUS), "gelaende": EBENE, "/srv/plan/nachbar.dwg": _quader(*NACHBAR)})
    with pytest.raises(seams.SeamError) as f:
        _rechne(glb, tmp_path / "aus", **VOR_DEM_HAUS)
    assert kameras.satz_zum_standpunkt(f.value) == kameras.satz_im_koerper("ein Bauteil")


@echt
def test_echt_auch_eine_vorgabe_kamera_im_nachbarhaus_sagt_es(tmp_path):
    glb = _flaechen_glb(tmp_path / "m.glb", {"Wand": _quader(*HAUS), "Nachbar": _quader((-9, -60, 0), (9, -9, 9))})
    with pytest.raises(seams.SeamError, match="mitten in «Nachbar»"):
        _rechne(glb, tmp_path / "aus", kamera="s", kamera_huellbox=[list(HAUS[0]), list(HAUS[1])])


@echt
@pytest.mark.parametrize("name, teil, skala", [
    ("offen", _quader(*NACHBAR)[1:], None), ("gelaende huegel", _quader((-8, -36, -4), (8, -24, 0.5)), None),
    ("flach", _quader(*NACHBAR), [1, 0, 1])])
def test_echt_offenes_flaches_und_gelaende_zaehlen_nie_als_koerper(tmp_path, name, teil, skala):
    glb = _flaechen_glb(tmp_path / "m.glb", {"Wand": _quader(*HAUS), "gelaende": EBENE, name: teil})
    if skala:
        _mit_knoten(glb, **{name: {"scale": skala}})
    assert _rechne(glb, tmp_path / "aus", **VOR_DEM_HAUS)["auge"] == [0, -30, 1.7]


@echt
@pytest.mark.parametrize("art", ["ein Netz mit Hohlraum", "einzelne Bauteile"])
def test_echt_ein_innenraum_bleibt_moeglich(tmp_path, art):
    huelle, raum = _quader(*HAUS), _gewendet(_quader((-5.7, -4.7, 0.3), (5.7, 4.7, 2.7)))
    teile = {"ein Netz mit Hohlraum": {"Haus": huelle + raum}, "einzelne Bauteile": {"Boden": _quader((-6, -5, 0), (6, 5, 0.3)), "Decke": _quader((-6, -5, 2.7), (6, 5, 3)),
                                   "West": _quader((-6, -5, 0.3), (-5.7, 5, 2.7)),
                                   "Ost": _quader((5.7, -5, 0.3), (6, 5, 2.7)),
                                   "Nord": _quader((-5.7, 4.7, 0.3), (5.7, 5, 2.7))}}[art]
    glb = _flaechen_glb(tmp_path / "m.glb", teile)
    assert _rechne(glb, tmp_path / "aus", auge=(-3, -3, 1.6), blick_auf=(4, 4, 1.5))["auge"][2] == 1.6
    with pytest.raises(seams.SeamError, match="mitten in «"):
        _rechne(glb, tmp_path / "aus", auge=(-5.85, 0, 1.6), blick_auf=(4, 4, 1.5))


@echt
def test_echt_das_zimmer_im_untergeschoss_steckt_nicht_im_gelaendekoerper(tmp_path):
    """Das Gelände ist ein voller Körper und geht durch das Haus hindurch, wie es viele Programme abgeben."""
    glb = _flaechen_glb(tmp_path / "m.glb", {
        "Boden": _quader((-6, -5, -4), (6, 5, -3.7)), "Decke": _quader((-6, -5, -0.3), (6, 5, 0)),
        "Wand": _quader((-6, 4.7, -3.7), (6, 5, -0.3)), "gelaende": _quader((-60, -60, -10), (60, 60, -0.1))})
    assert _rechne(glb, tmp_path / "aus", auge=(-3, -3, -2.1), blick_auf=(4, 4.7, -2))["auge"][2] == -2.1


@echt
def test_echt_unter_dem_vordach_am_querhang_gibt_es_ein_bild(tmp_path):
    glb = _flaechen_glb(tmp_path / "m.glb", {"Wand": _quader(*HAUS), "gelaende": _querhang(0.2)})
    kamera = _rechne(glb, tmp_path / "aus", auge=(6, -20, 2.9), blick_auf=(0, 0, 4))
    assert kamera["augenhoehe_ab"]["z"] == pytest.approx(1.2, abs=0.01)
    with pytest.raises(seams.SeamError, match="unter dem Gelände"):
        _rechne(glb, tmp_path / "aus", auge=(6, -20, -0.5), blick_auf=(0, 0, 4))


@echt
@pytest.mark.parametrize("szene", list(SZENEN))
def test_echt_vorschau_und_bild_zeigen_dieselbe_kamera(tmp_path, szene):
    glb = _flaechen_glb(tmp_path / "m.glb", SZENEN[szene])
    box = glbbox.rahmungsbox(str(glb), up_axis="Y")["box"]
    for kuerzel, s in _vorschau(glb, seitenverhaeltnis=1.6).items():
        kamera = _rechne(glb, tmp_path / "aus", hoehe=40, kamera=kuerzel, kamera_huellbox=box)
        assert kamera["auge"] == pytest.approx(s["auge"], abs=0.05), kuerzel
        assert kamera["blick_auf"] == pytest.approx(s["blick_auf"], abs=0.05), kuerzel


def test_ein_grosses_modell_haelt_nicht_auf():
    """200 000 Dreiecke um den Standpunkt, ein Haus aus einem Netz."""
    n = 316
    dach = [[(x, y, 9.0), (x + 1, y, 9.0), (x + 1, y + 1, 9.0), (x, y + 1, 9.0)] for x in range(n) for y in range(n)]
    beginn = time.monotonic()
    assert _in(dach + _quader((0, 0, 0), (n, n, 8)), (50.5, 50.5, 2.0)) is True
    assert time.monotonic() - beginn < 20
