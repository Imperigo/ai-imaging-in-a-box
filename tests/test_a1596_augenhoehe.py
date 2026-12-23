"""A1596 «Augenhöhe über dem Boden»: Die Kamera steht nie unter dem Gelände.

Zwei Schichten. Die Rechnung (``kameras``) und das Stellen im Runner laufen überall, der Runner mit
einem nachgebauten ``bpy``. Dieselben Szenen gehen am Ende durch das echte Blender, wo es eines gibt.
Alle Szenen sind erfunden und entstehen hier.
"""
from __future__ import annotations

import importlib.util
import re
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import pytest

from aiimaging import glbbox, kameras, komposition, seams

WURZEL = Path(__file__).resolve().parents[1]
RUNNER = WURZEL / "src" / "aiimaging" / "runners" / "blender_depth_stage.py"
HAUS = ((-6.0, -5.0, 0.0), (6.0, 5.0, 8.0))
AUGE = kameras.AUGENHOEHE_M


# ───────────────────────────────────────────────────────────── erfundene Szenen, Welt mit Z oben

def _quader(lo, hi) -> list:
    (x, y, z), (a, b, c) = lo, hi
    e = [(x, y, z), (a, y, z), (a, b, z), (x, b, z), (x, y, c), (a, y, c), (a, b, c), (x, b, c)]
    return [[e[i] for i in f] for f in
            ((3, 2, 1, 0), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7))]


def _platte(x0, y0, x1, y1, z) -> list:
    return [[(x0, y0, z), (x1, y0, z), (x1, y1, z), (x0, y1, z)]]


def _ring(innen, aussen, z) -> list:
    """Gelände auf ``z`` mit einem Loch ums Haus."""
    i, a = innen, aussen
    return (_platte(-a, -a, a, -i, z) + _platte(-a, i, a, a, z)
            + _platte(-a, -i, -i, i, z) + _platte(i, -i, a, i, z))


def _ringkoerper(innen, aussen, unten, oben) -> list:
    i, a = innen, aussen
    return (_quader((-a, -a, unten), (a, -i, oben)) + _quader((-a, i, unten), (a, a, oben))
            + _quader((-a, -i, unten), (-i, i, oben)) + _quader((i, -i, unten), (a, i, oben)))


def _breiter_fuss() -> list:
    """Ein Geländekörper, dessen Unterseite auf -10 weiter hinausreicht als die Oberseite."""
    o, u = 12, 16
    e = [(-u, -u, -10), (u, -u, -10), (u, u, -10), (-u, u, -10),
         (-o, -o, 0), (o, -o, 0), (o, o, 0), (-o, o, 0)]
    return [[e[i] for i in f] for f in
            ((3, 2, 1, 0), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7))]


def _hang(y0, z0, y1, z1) -> list:
    return [[(-60, y0, z0), (60, y0, z0), (60, y1, z1), (-60, y1, z1)]]


def _boden(flaechen, x, y, haus=HAUS):
    return kameras.boden_fuer_standpunkt(kameras.gelaende_dreiecke(flaechen), x, y, haus)


# ───────────────────────────────────────────────────────────── welcher Boden zählt

@pytest.mark.parametrize("name, flaechen, ort, z, hier", [
    ("eben", _platte(-60, -60, 60, 60, 0), (0, -30), 0.0, True),
    ("Körper bis -10 unter dem Standpunkt", _ringkoerper(7, 60, -10, 0), (0, -30), 0.0, True),
    ("Loch am Standpunkt, Gelände beim Haus", _ring(7, 15, 0), (0, -30), 0.0, False),
    ("Körper bis -10 beim Haus", _ringkoerper(7, 15, -10, 0), (0, -30), 0.0, False),
    ("Unterseite breiter als die Oberseite", _breiter_fuss(), (0, -60), 0.0, False),
    ("tiefer Rest auf der Sichtlinie", _ring(7, 12, 0) + _platte(-1, -34, 1, -32, -9), (0, -60), 0.0, False),
    ("tiefer Rest neben der Sichtlinie", _ring(7, 12, 0) + _platte(8, -34, 10, -32, -9), (0, -60), 0.0, False),
    ("Hang fällt zur Kamera", _hang(-20, -5, 20, 5), (0, -25), -5.0, False),
    ("Hang steigt zur Kamera", _hang(-20, 5, 20, -5), (0, -25), 5.0, False),
    ("tiefer liegendes flaches Gelände vor einem Sockel",
     _platte(-90, -90, 90, 90, -4) + _quader((-15, -12, -4), (15, 14, 0)), (0, -200), -4.0, False),
    ("Platte über dem Kopf", _platte(-60, -60, 60, 60, 0) + _quader((-20, -60, 3), (20, -10, 3.3)),
     (0, -20), 0.0, True),
    ("nur neben der Sichtlinie", _platte(20, -20, 40, 20, 1.5), (0, -30), 1.5, False),
])
def test_welcher_boden_zaehlt(name, flaechen, ort, z, hier):
    b = _boden(flaechen, *ort)
    assert b["z"] == pytest.approx(z, abs=0.02), name
    assert (b["bezug"] == "terrain_an_kamera") is hier
    assert (b["abstand_m"] == 0) is hier


def test_der_abstand_ist_der_zum_rand_des_benutzten_gelaendes():
    assert _boden(_ring(7, 15, 0), 0, -30)["abstand_m"] == pytest.approx(15.0, abs=0.01)
    assert _boden(_platte(20, -20, 40, 20, 1), 0, 0)["abstand_m"] == pytest.approx(20.0)


def test_ohne_gelaende_oder_nur_mit_senkrechtem_gibt_es_keinen_boden():
    assert _boden([], 0, -30) is None
    assert _boden([[(-5, -10, 0), (5, -10, 0), (5, -10, 3), (-5, -10, 3)]], 0, -30) is None


@pytest.mark.parametrize("ueber, bleibt", [
    (1.7, True), (1.32, True), (1.97, True), (2.2, True), (1.2, True),
    (2.3, False), (1.1, False), (0.9, False), (0.0, False), (-8.3, False), (7.7, False)])
def test_ein_halber_meter_spiel_und_nie_unter_einem_meter(ueber, bleibt):
    assert kameras.augenhoehe_bleibt(5 + ueber, 5, AUGE) is bleibt


def test_auch_eine_bestellte_tiefe_augenhoehe_bleibt_nicht_unter_einem_meter_stehen():
    assert kameras.augenhoehe_bleibt(1.0, 0, 1.2) and not kameras.augenhoehe_bleibt(0.95, 0, 1.2)


# ───────────────────────────────────────────────────────────── unter dem Gelände

@pytest.mark.parametrize("name, flaechen, auge, ziel, unten", [
    ("im Geländekörper", _ringkoerper(7, 60, -10, 0), (0, -30, -5.6), (0, 0, 4), True),
    ("unter der Haut, Blick durchs Loch", _ring(7, 60, 0), (0, -9, -5.6), (0, 0, 4), True),
    ("neben dem Gelände, tiefer", _ring(7, 15, 0), (0, -30, -5.6), (0, 0, 4), True),
    ("waagrecht unter der Erde", _platte(-60, -60, 60, 60, 0), (0, -30, -5), (0, -20, -5), True),
    ("tief unten, Blick vom Haus weg", _ring(7, 15, 0), (0, -80, -30), (0, -90, -30), True),
    ("auf dem Boden", _ringkoerper(7, 60, -10, 0), (0, -30, 1.7), (0, 0, 4), False),
    ("im Keller", _ringkoerper(7, 60, -10, 0), (-3, -3, -1.4), (3, 3, -1.5), False),
    ("im Keller unter durchlaufendem Gelände", _platte(-60, -60, 60, 60, 0), (-3, -3, -1.4),
     (3, 3, -1.5), False),
    ("talwärts vor dem Rand, Haus sichtbar", _ring(7, 15, 0), (0, -80, -1.0), (0, 0, 4), False),
    ("unter einer Platte", _platte(-60, -60, 60, 60, 0) + _quader((-20, -60, 3), (20, -10, 3.3)),
     (0, -20, 1.7), (0, 0, 4), False),
])
def test_wann_die_kamera_unter_dem_gelaende_steht(name, flaechen, auge, ziel, unten):
    dreiecke = kameras.gelaende_dreiecke(flaechen)
    haus = ((-6.0, -5.0, -3.3), HAUS[1]) if "Keller" in name else HAUS
    boden = kameras.boden_fuer_standpunkt(dreiecke, *auge[:2], haus)
    assert kameras.steht_unter_gelaende(dreiecke, auge, ziel, haus, boden) is unten, name


def test_der_satz_nennt_die_zahl_fuer_das_feld_der_flaeche():
    """Das Beispiel des Entscheids: bisher 1,7 m eingetragen, 4,6 m unter dem Gelände."""
    satz = kameras.satz_unter_gelaende(auge_z=-4.3, boden_z=0.3, unterkante=-6.0)
    assert satz == ("Die Kamera stünde 4,6 m unter dem Gelände. Trage als Augenhöhe mindestens 8,0 m ein, "
                    "dann stehst du 1,7 m über dem Boden.")
    assert len(satz) <= 200, "Die Fläche zeigt 200 Zeichen"
    ohne = kameras.satz_unter_gelaende(-4.3, 0.3, None)
    assert "grössere Augenhöhe" in ohne and "mindestens" not in ohne


@pytest.mark.parametrize("boden, unterkante", [(0.3, -6.0), (4.658, 0.0), (-0.02, -0.4), (12.349, 3.111)])
def test_die_genannte_zahl_stellt_das_auge_auf_den_boden(boden, unterkante):
    satz = kameras.satz_unter_gelaende(-9, boden, unterkante)
    zahl = float(re.search(r"mindestens ([\d,]+) m", satz)[1].replace(",", "."))
    assert -0.002 <= unterkante + zahl - boden - AUGE < 0.1, "aufgerundet auf die Stelle, die da steht"


# ───────────────────────────────────────────────────────────── Bericht und Bezug

def test_der_bezug_steht_im_satz_und_die_kompositionspruefung_kennt_ihn():
    satz = kameras.kamerasatz(HAUS, kuerzel=["s"], gelaende_z=2.0, gelaende_bezug="gelaende_in_der_naehe")
    assert satz["gelaende_bezug"] == "gelaende_in_der_naehe" and satz["kameras"][0]["auge"][2] == 3.7
    assert kameras.kamerasatz(HAUS, kuerzel=["s"], gelaende_z=2.0)["gelaende_bezug"] == "gesetzt"
    assert kameras.kamerasatz(HAUS, kuerzel=["s"])["gelaende_bezug"] == "huellbox_unterkante"
    hoehe = komposition.kamerahoehe(1.7, bezugspunkt="gelaende_in_der_naehe")
    assert not any("von Hand" in w or "schiefgegangen" in w for w in hoehe["warnungen"])


@pytest.mark.parametrize("abstand", [15.0, 333.8])
def test_die_auskunft_nennt_hoehe_und_abstand_des_benutzten_gelaendes(abstand):
    befund = kameras.augenhoehe_befund({
        "auge": [0, -30, 2.2], "gelaende_z": 0.5, "gelaende_bezug": "gelaende_in_der_naehe",
        "gelaende_am_standpunkt_z": None, "gelaende_nahe_z": 0.5, "gelaende_nahe_abstand_m": abstand})
    assert befund["augenhoch"] and befund["bezug"] == "gelaende_in_der_naehe"
    assert f"{abstand:.1f} m vom Standpunkt" in befund["grund"] and "z = 0.50" in befund["grund"]


def test_der_satz_im_bericht():
    b = {"z": -0.02, "abstand_m": 41.7, "bezug": "gelaende_in_der_naehe"}
    assert kameras.satz_augenhoehe_ab(1.3, b) == (
        "Das Auge steht 1.32 m über dem Gelände bei z = -0.02 m, gemessen 41,7 m vom Standpunkt entfernt.")
    b = {"z": 0.0, "abstand_m": 0.0, "bezug": "terrain_an_kamera"}
    assert kameras.satz_augenhoehe_ab(-1.4, b).startswith("Das Auge steht 1.40 m unter dem Gelände")


# ───────────────────────────────────────────────────────────── der Runner, ohne Blender

class _Welt:
    def __matmul__(self, co):
        return co


def _mesh(name, flaechen, rolle=None):
    eigen = {"role": rolle} if rolle else {}
    ecken = [e for f in flaechen for e in f]
    n, polygone = 0, []
    for f in flaechen:
        polygone.append(SimpleNamespace(vertices=range(n, n + len(f))))
        n += len(f)
    return SimpleNamespace(name=name, type="MESH", matrix_world=_Welt(), get=eigen.get,
                           data=SimpleNamespace(vertices=[SimpleNamespace(co=e) for e in ecken],
                                                polygons=polygone))


@pytest.fixture
def runner(monkeypatch):
    bpy = mock.MagicMock()
    monkeypatch.setitem(sys.modules, "bpy", bpy)
    monkeypatch.setitem(sys.modules, "mathutils", mock.MagicMock())
    spez = importlib.util.spec_from_file_location("blender_pruefling_1596", RUNNER)
    modul = importlib.util.module_from_spec(spez)
    spez.loader.exec_module(modul)
    monkeypatch.setattr(modul, "_im_koerper", lambda auge, ziel: False)
    monkeypatch.setattr(modul, "_unterkante_der_flaeche", lambda a: 0.0)
    modul.bpy.data.objects = []
    return modul


def _stelle(runner, flaechen, huelle, *, richtung="s", augenhoehe=AUGE):
    runner.bpy.data.objects = [_mesh("Wand", _quader(*HAUS)), _mesh("gelaende neu", flaechen)]
    boden = runner._boden_der_szene((), HAUS)
    fest = dict(kuerzel=[richtung], augenhoehe_m=augenhoehe)
    alt = kameras.kamerasatz(huelle, **fest)
    neu = runner._satz_ueber_dem_boden(kameras, alt, huelle, boden, augenhoehe, fest)
    return alt, neu


@pytest.mark.parametrize("richtung", ["s", "sSE", "nNW", "e"])
def test_die_vorgabe_kamera_steht_ueber_dem_gelaende(runner, richtung):
    alt, neu = _stelle(runner, _ringkoerper(7, 15, -10, 0), [[-15, -15, -10], [15, 15, 8]],
                       richtung=richtung)
    assert alt["kameras"][0]["auge"][2] == pytest.approx(-8.3), "so stand sie bisher"
    assert neu["kameras"][0]["auge"][2] == pytest.approx(1.7)
    assert neu["gelaende_bezug"] == "gelaende_in_der_naehe"
    assert not any(w.startswith("GELAENDESTAND") for w in neu["warnungen"])


def test_wo_das_auge_schon_passt_bleibt_der_satz_derselbe(runner):
    """Das Demohaus: Gelände auf -0,02, Unterkante der Bodenplatte auf -0,40."""
    alt, neu = _stelle(runner, _ring(7, 15, -0.02), [[-15, -15, -0.4], [15, 15, 8]])
    assert neu is alt


def test_am_hang_wandert_der_standpunkt_mit_bis_die_hoehe_stimmt(runner):
    _alt, neu = _stelle(runner, _hang(-80, 20, 80, -20), [list(HAUS[0]), list(HAUS[1])])
    x, y, z = neu["kameras"][0]["auge"]
    assert z - (-y * 0.25) == pytest.approx(AUGE, abs=0.02)


def _args(**k):
    return SimpleNamespace(**{"gelaende_z": None, "glb": "x.glb", "rotiere_z_up": False, **k})


def _kamera(auge, weg="vorgegeben"):
    return {"weg": weg, "auge": auge, "blick_auf": [0, 0, 4]}


def test_ein_gesetzter_standpunkt_unter_dem_gelaende_haelt_an(runner):
    runner.bpy.data.objects = [_mesh("boden", _ringkoerper(7, 60, -10, 0), rolle="ground")]
    boden = runner._boden_der_szene((), HAUS)
    with pytest.raises(RuntimeError, match="5,6 m unter dem Gelände. Trage als Augenhöhe mindestens 1,7 m"):
        runner._standpunkt_pruefen(_args(), _kamera([0, -30, -5.6]), boden)
    befund = runner._standpunkt_pruefen(_args(), _kamera([0, -30, 1.7]), boden)
    assert befund["augenhoehe_ab"]["z"] == 0 and befund["gelaende_am_standpunkt_z"] == 0
    assert "am Standpunkt" in befund["augenhoehe_ab"]["satz"]


def test_die_gelaendehoehe_von_hand_geht_vor(runner):
    runner.bpy.data.objects = [_mesh("gelaende", _ringkoerper(7, 60, -10, 0))]
    boden = runner._boden_der_szene((), HAUS)
    assert runner._standpunkt_pruefen(_args(gelaende_z=-7.3), _kamera([0, -30, -5.6]), boden) == {}


def test_ohne_erkanntes_gelaende_gibt_es_keinen_boden(runner):
    runner.bpy.data.objects = [_mesh("Wand", _quader(*HAUS))]
    assert runner._boden_der_szene((), HAUS) is None
    assert runner._standpunkt_pruefen(_args(), _kamera([0, -30, -50]), None) == {}
    runner.bpy.data.objects = [_mesh("gelaende", _platte(-9, -9, 9, 9, 0))]
    assert runner._boden_der_szene((), (None, None)) is None, "nur Gelände, kein Haus"


@pytest.mark.parametrize("weg, rat", [("vorgegeben", "daneben"), ("abgeleitet", "andere Richtung")])
def test_im_bauteil_haelt_er_an_und_sagt_was_zu_tun_ist(runner, monkeypatch, weg, rat):
    monkeypatch.setattr(runner, "_im_koerper", lambda auge, ziel: True)
    with pytest.raises(RuntimeError, match=f"in einem Bauteil des Modells.*{rat}"):
        runner._standpunkt_pruefen(_args(), _kamera([0, -30, 1.7], weg), None)


def test_der_satz_kommt_ganz_auf_der_flaeche_an(runner):
    sys.path.insert(0, str(WURZEL / "oberflaeche"))
    try:
        import server
    finally:
        sys.path.pop(0)
    satz = kameras.satz_unter_gelaende(-4.3, 0.3, -6.0)
    runner.bpy.data.meshes = runner.bpy.data.materials = []
    assert runner._satz_der_ausnahme(RuntimeError(satz)) == satz
    gezeigt = server.klartext(f"SeamError: Blender endete mit Code 1:\n{satz}\n(RuntimeError in x.py, Zeile 1)")
    assert satz.rstrip(".") in gezeigt


# ───────────────────────────────────────────────────────────── derselbe Weg mit echtem Blender

def _mit_blender() -> bool:
    try:
        return Path(seams.finde_blender()).is_file()
    except seams.SeamError:
        return False


def _glb(ziel, koerper):
    """``koerper``: ``(name, lo, hi)`` in Weltmetern mit Z oben."""
    spez = importlib.util.spec_from_file_location("make_test_glb_1596", WURZEL / "tools" / "make_test_glb.py")
    modul = importlib.util.module_from_spec(spez)
    spez.loader.exec_module(modul)
    ziel.write_bytes(modul.baue_glb([(n, (a[0], a[2], -b[1]), (b[0], b[2], -a[1])) for n, a, b in koerper]))
    return ziel


def _szene(aussen, unten=-10, oben=0):
    i, a = 7, aussen
    return [("Wand", *HAUS), ("Nachbar", (-40, -34, oben), (-30, -26, 9)),
            ("gelaende a", (-a, -a, unten), (a, -i, oben)), ("gelaende b", (-a, i, unten), (a, a, oben)),
            ("gelaende c", (-a, -i, unten), (-i, i, oben)), ("gelaende d", (i, -i, unten), (a, i, oben))]


echt = pytest.mark.skipif(not _mit_blender(), reason="kein Blender in dieser Umgebung")


def _rechne(glb, aus, **k):
    return seams.glb_zu_multipass(glb, aus, up_axis="Y", aufloesung=128, samples=1, **k)["kamera"]


@echt
@pytest.mark.parametrize("aussen", [15, 60])
def test_echt_die_vorgabe_kamera_steht_ueber_dem_gelaende(tmp_path, aussen):
    kamera = _rechne(_glb(tmp_path / "m.glb", _szene(aussen)), tmp_path / "aus", kamera="s")
    assert kamera["auge"][2] == pytest.approx(1.7, abs=0.01)
    assert kamera["augenhoehe_ab"]["z"] == pytest.approx(0.0, abs=0.001)


@echt
def test_echt_die_genannte_zahl_eingetragen_steht_ueber_dem_boden(tmp_path):
    """Wie an der Fläche: Unterkante aus ``grundrissbox`` plus eingetragene Augenhöhe."""
    glb = _glb(tmp_path / "m.glb", _szene(60, unten=-6, oben=3))
    unterkante = glbbox.grundrissbox(glb, up_axis="Y")["bbox_bauwerk"][0][2]
    with pytest.raises(seams.SeamError) as f:
        _rechne(glb, tmp_path / "aus", auge=(0, -30, unterkante + 1.6), blick_auf=(0, 0, 4))
    zahl = float(re.search(r"mindestens ([\d,]+) m", str(f.value))[1].replace(",", "."))
    kamera = _rechne(glb, tmp_path / "aus", auge=(0, -30, unterkante + zahl), blick_auf=(0, 0, 4))
    assert kamera["auge"][2] - 3 == pytest.approx(1.7, abs=0.05)


@echt
def test_echt_im_nachbarhaus_gibt_es_kein_bild_im_keller_schon(tmp_path):
    glb = _glb(tmp_path / "m.glb", _szene(60))
    # Ein Körper um Auge und Ziel ist ein Raum: Innenansicht, kein Halt.
    assert _rechne(glb, tmp_path / "aus", auge=(-3, -3, 1.5), blick_auf=(3, 3, 1.5))["auge"][2] == 1.5
    with pytest.raises(seams.SeamError, match="in einem Bauteil des Modells"):
        _rechne(glb, tmp_path / "aus", auge=(-35, -30, 1.7), blick_auf=(0, 0, 4))
    keller = [("Boden", (-6, -5, -3.3), (6, 5, -3)), ("Decke", (-6, -5, -0.3), (6, 5, 0))]
    glb = _glb(tmp_path / "k.glb", _szene(60) + keller)
    assert _rechne(glb, tmp_path / "aus", auge=(-3, -3, -1.4), blick_auf=(3, 3, -1.5))["auge"][2] == -1.4
