"""«Aussenwände sind ein Haus» (A1595): Ein Ring aus Aussenwänden gilt bei der Kamera nie als Gartenmauer.

Befund der Gegenlesung zu A1588: Hat ein Haus keine Bodenplatte, oder gilt sie ohne Gelände als Boden, dann ist
im Grundriss nur der Ring seiner Wände hoch. Lang und dünn ist auch eine Gartenmauer. Die Kamera richtete sich
darum nach der Garage oder dem Mast daneben, und der Bericht meldete «genügt».
"""
from __future__ import annotations

import re
import shutil

import pytest
from PIL import Image
from test_a1588_haus_fuellt_das_bild import (
    BEIWERK,
    GELAENDE,
    HAUS,
    RICHTUNGEN,
    _anteil,
    _haus_aus,
    _q,
    _rechne,
    _zellen,
)
from test_multipass import ohne_blender

from aiimaging import kameras, seams


def _haus(x0=-7, y0=-5, x1=7, y1=5, hoehe=6.0, dicke=.3, *, dach=True, platte=False, offen=()):
    """Ein Haus aus einzelnen Aussenwänden, wie es ein IFC trägt; ``offen`` lässt Seiten weg."""
    waende = {"s": (x0, y0, 0, x1, y0 + dicke, hoehe), "n": (x0, y1 - dicke, 0, x1, y1, hoehe),
              "w": (x0, y0 + dicke, 0, x0 + dicke, y1 - dicke, hoehe),
              "o": (x1 - dicke, y0 + dicke, 0, x1, y1 - dicke, hoehe)}
    teile = [_q(f"Haus_Wand_{s}", *b) for s, b in waende.items() if s not in offen]
    if dach:
        teile.append(_q("Haus_Dach", x0, y0, hoehe, x1, y1, hoehe + .3))
    if platte:
        teile.append(_q("Haus_Bodenplatte", x0, y0, -.3, x1, y1, 0))
    return teile


GARAGE = _q("Garage", 25, -3, 0, 31, 3, 3)
MAST = _q("Mast", 500, 0, 0, 501, 1, 4)
FERNE = [_q("P1", 300, 40, 0, 303, 43, 3), _q("P2", -420, 90, 0, -417, 93, 3)]


def _hof(halb=15, hoehe=3.0):
    return _haus(-halb, -halb, halb, halb, hoehe, dach=False)


# Ein Haus schräg im Raster, die Wände aus kurzen Stücken, ohne Dach.
SCHRAEG = [_q(f"Haus_{a}{k}", x - .15, y - .15, 0, x + .15, y + .15, 6)
           for a, ((x0, y0), (x1, y1)) in enumerate([((-8, -1), (2, -8)), ((2, -8), (9, 1)), ((9, 1), (-1, 8)),
                                                     ((-1, 8), (-8, -1))])
           for k in range(48) for x, y in [(x0 + (x1 - x0) * k / 48, y0 + (y1 - y0) * k / 48)]]
GARTEN = [_q("Hof_W", -7, -20, 0, -6.7, -5, 3), _q("Hof_S", -7, -20, 0, 7, -19.7, 3), _q("Hof_O", 6.7, -20, 0, 7, -5, 3)]


@ohne_blender
@pytest.mark.parametrize("richtung", RICHTUNGEN)
@pytest.mark.parametrize("gelaende", [False, True])
@pytest.mark.parametrize("platte", [False, True])
def test_haus_mit_garage_zeigt_das_haus(tmp_path, platte, gelaende, richtung):
    teile = [*_haus(platte=platte), GARAGE, *([GELAENDE] if gelaende else [])]
    (tmp_path / "alt").mkdir(), (tmp_path / "neu").mkdir()
    alt = _anteil(_rechne(tmp_path / "alt", teile, richtung))
    bericht = _rechne(tmp_path / "neu", teile, richtung, haus_gross=True)
    neu, befund = _anteil(bericht), bericht["kamera"]["haus_im_bild"]
    assert neu >= alt and (neu >= 0.20 or befund["satz"]), (alt, neu, befund)
    assert befund["anteil"] == pytest.approx(neu, abs=0.03)


@ohne_blender
@pytest.mark.parametrize("richtung", RICHTUNGEN)
def test_mit_garage_daneben_wird_das_haus_nicht_angeschnitten(tmp_path, richtung):
    """Die gewöhnliche Kamera für «Haus und Garage zusammen» schnitt beim Ausweichen das Haus selbst an."""
    bericht = _rechne(tmp_path, [*SCHRAEG, GARAGE, GELAENDE], richtung, haus_gross=True)
    farben = {tuple(e["farbe_srgb_8bit"]) for e in bericht["material_id_tabelle"] if e["name"].startswith("Haus")}
    bild = Image.open(bericht["material_id_png"]).convert("RGB")
    b, h = bild.size
    rand = [y for y in range(h) for x in (0, b - 1) if bild.getpixel((x, y)) in farben]
    # Aus Nordwest steht die Kamera der Basis: Ganz im Bild wäre das Haus nicht 0,02 grösser.
    assert bericht["kamera"]["haus_im_bild"]["nachgestellt"] == (richtung != "nNW")
    assert not rand or richtung == "nNW", bericht["kamera"]
    assert _anteil(bericht) >= 0.15


@ohne_blender
@pytest.mark.parametrize("richtung", RICHTUNGEN)
@pytest.mark.parametrize("was", ["schraeg_mit_garage", "angebaute_mauer", "umbauter_garten"])
def test_gemessen_wird_nur_das_eine_haus(tmp_path, was, richtung):
    """Beim Ausweichen stand die Kamera in der Garage und zählte deren Innenwände: «100 %», im Bild kein Haus."""
    teile = {"schraeg_mit_garage": [*SCHRAEG, GARAGE],
             "angebaute_mauer": [*_haus(), _q("Mauer", 7, -5, 0, 25, -4.7, 3), GELAENDE],
             "umbauter_garten": [*_haus(), *GARTEN, GELAENDE]}[was]
    bericht = _rechne(tmp_path, teile, richtung, haus_gross=True)
    befund = bericht["kamera"]["haus_im_bild"]
    assert befund["anteil"] == pytest.approx(_anteil(bericht), abs=0.03), befund
    # Schräg im Raster füllt ein Haus seine Hüllbox schlecht: an der Basis 2 bis 4 %, hier 16 %, und der Satz sagt es.
    assert _anteil(bericht) >= (0.15 if was == "schraeg_mit_garage" else 0.20)
    assert befund["genuegt"] or "füllt nur 16 %" in befund["satz"]


@ohne_blender
@pytest.mark.parametrize("richtung", RICHTUNGEN)
def test_projekt_2_ohne_bodenplatte_wie_mit(tmp_path, richtung):
    """Haus weit vom Ursprung, zwei ferne Kleinteile, kein Gelände; der Mast ändert daran nichts."""
    def bild(name, **haus):
        (tmp_path / name).mkdir()
        teile = [*_haus(-45, -9, 45, 9, 14, **haus), *FERNE, *([MAST] if name == "mast" else [])]
        teile = [(n, (a[0] + 1200, a[1] - 900, a[2] + 412), (b[0] + 1200, b[1] - 900, b[2] + 412)) for n, a, b in teile]
        bericht = _rechne(tmp_path / name, teile, richtung, haus_gross=True)
        return _anteil(bericht), bericht["kamera"]
    (mit, _), (ohne, k_ohne), (mast, k_mast) = bild("mit", platte=True), bild("ohne"), bild("mast")
    assert min(mit, ohne, mast) >= 0.30
    assert ohne == pytest.approx(mit, abs=0.03) and mast == pytest.approx(ohne, abs=0.005)
    assert k_mast["auge"] == pytest.approx(k_ohne["auge"], abs=0.05)
    assert k_ohne["haus_im_bild"]["anteil"] == pytest.approx(ohne, abs=0.03)


@ohne_blender
def test_bei_grossen_modellen_entfaellt_das_messen_der_gewaehlten_richtung(tmp_path, monkeypatch):
    """Die Grenze steht in einer Kopie des Runners auf 20 Dreiecken; Haus und Mast haben 24."""
    paket = shutil.copytree(seams.BLENDER_RUNNER.parents[1], tmp_path / "aiimaging")
    runner = paket / "runners" / seams.BLENDER_RUNNER.name
    text, n = re.subn(r"(?m)^(MESSEN_HOECHSTENS_DREIECKE) = .*$", r"\1 = 20", runner.read_text(encoding="utf-8"))
    assert n == 1
    runner.write_text(text, encoding="utf-8")
    bilder = {}
    for name in ("mit", "ohne", "vorgabe"):
        (tmp_path / name).mkdir()
        if name == "ohne":
            monkeypatch.setattr(seams, "BLENDER_RUNNER", runner)
        bilder[name] = _rechne(tmp_path / name, [HAUS, MAST], "s", haus_gross=name == "vorgabe")["kamera"]
    assert "haus_im_bild" in bilder["mit"] and "haus_im_bild" not in bilder["ohne"]
    assert bilder["ohne"]["auge"] == bilder["mit"]["auge"]
    assert bilder["vorgabe"]["haus_im_bild"]["genuegt"], "die Vorgabe misst immer"


# ------------------------------------------------------------------------------------------------- Ohne Blender

def _rand(zellen):
    return {(x, y) for x, y in zellen if not {(x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)} <= zellen}


def test_die_grenze_liegt_weit_unter_fuenf_millionen_dreiecken():
    """Bei 5 Millionen kostete das Messen der gewählten Richtung mehrere Sekunden für nichts als einen Hinweis."""
    zahl = re.search(r"(?m)^MESSEN_HOECHSTENS_DREIECKE = ([\d_]+)$", seams.BLENDER_RUNNER.read_text(encoding="utf-8"))
    assert int(zahl[1]) <= 1_000_000


GRUND = {"mit Gelände": lambda x, y: 0.0, "ohne Gelände": None}


@pytest.mark.parametrize("boden", GRUND.values(), ids=GRUND)
@pytest.mark.parametrize("wie", [{}, {"dach": False}, {"offen": "s"}, {"offen": "so"}, {"offen": "sn"}, {"hoehe": 2.8},
                                 {"platte": True}])
def test_ein_ring_oder_etwas_gedecktes_ist_keine_mauer(wie, boden):
    haus, boxen = _haus_aus([*_haus(**wie), GARAGE], boden=boden)
    ring = set(_zellen((-7, -5, 0), (7, 5, 1)))
    if wie.get("dach", True):
        assert ring <= set(haus)
    lo, hi = kameras._box_um([b for b in boxen if b[1][0] < 20])
    assert lo[:2] == (-7, -5) and hi[:2] == (7, 5)
    if not wie.get("offen"):                      # auch neben etwas viel Grösserem
        gross = [_zellen(a, b) for _, a, b in [*_haus(**wie), _q("Halle", 40, -10, 0, 70, 15, 9)]]
        zellen, klar = kameras.hauptkoerper(gross, boden=boden)
        assert klar and _rand(ring) <= set(zellen)


@pytest.mark.parametrize("boden", GRUND.values(), ids=GRUND)
@pytest.mark.parametrize("wie", [{}, {"platte": True}])
def test_mauern_bleiben_ausgenommen(wie, boden):
    nur_haus = set(_haus_aus(_haus(**wie), boden=boden)[0])
    for mauern in (_hof(), BEIWERK["stuetzmauer"], BEIWERK["zaun"], BEIWERK["gartenmauer"],
                   GARTEN, [_q("Angebaut", 7, -5, 0, 25, -4.7, 3)],
                   [_q("L1", -25, -20, 0, 25, -19.7, 3), _q("L2", 24.7, -20, 0, 25, 15, 3)]):
        assert set(_haus_aus([*_haus(**wie), *mauern], boden=boden)[0]) == nur_haus, mauern[0]


def test_gelaende_hinter_der_stuetzmauer_ist_kein_dach():
    """Das Haus steht oben, 3 m über dem Fuss der Mauer, und dazwischen liegt eine Fläche ohne Namen."""
    haus = [(n, (*a[:2], a[2] + 3), (*b[:2], b[2] + 3)) for n, a, b in _haus()]
    zellen, _ = _haus_aus([*haus, _q("Wand", -20, -15, 0, 20, -14.7, 3), _q("Flaeche", -20, -14.7, 2.9, 20, 20, 3)])
    assert not [z for z in zellen if z[1] < -9]


def test_bleibt_nur_ein_kleiner_rest_bleibt_die_kamera_der_basis():
    def klar(teile):
        return kameras.hauptkoerper([_zellen(a, b) for _, a, b in teile])[1]
    assert klar([HAUS, *BEIWERK["stuetzmauer"]]) and klar([*_haus(), *_hof()])
    assert not klar([_q("Bank", 0, 0, 0, 3, 1, .5)]), "nichts ragt auf"
    assert not klar([_q("Huette", 0, 0, 0, 3, 3, 2.6), *BEIWERK["stuetzmauer"]])
    kamera = kameras.kamerasatz(([-40, -22, 0], [40, 5, 9]), kuerzel=("s",), seitenverhaeltnis=1.0)["kameras"][0]
    for vorher in (0.05, 0.4):
        aus = kameras.haus_ins_bild(kamera, [[-40, -22, 0], [40, 5, 9]], lambda auge, *_, v=vorher: v if auge == kamera[
            "auge"] else 0.5, gruppen=kameras.hausgruppen([HAUS[1:]]), klar=False)
        assert aus["kamera"] is kamera and aus["haus_im_bild"]["anteil"] == vorher
        assert aus["haus_im_bild"]["satz"].startswith(kameras.SATZ_KEIN_KLARES_HAUS)


def test_das_eine_haus_zaehlt_und_die_bisherige_kamera_bleibt_wo_alle_zusammen_genuegen():
    kamera, box = kameras.kamerasatz(([-7, -5, 0], [31, 5, 9]), kuerzel=("s",), seitenverhaeltnis=1.0)["kameras"][0], None
    box = [[-7, -5, 0], [31, 5, 9]]

    def stelle(eines, alle, aehnliche=0):
        def immer(wert):
            return lambda auge, *_: wert if auge == kamera["auge"] else 0.4
        gruppe = {"box": [[-7, -5, 0], [7, 5, 9]], "luecke_m": 18.0, "weggelassen": 1, "aehnliche": aehnliche}
        return kameras.haus_ins_bild(kamera, box, immer(eines), messen_alle=immer(alle), gruppen=[gruppe])
    assert stelle(0.2, 0.3)["kamera"] is kamera, "das Haus ist der grössere Teil davon"
    assert stelle(0.11, 0.26, aehnliche=1)["kamera"] is kamera, "zwei gleiche Häuser, beide im Bild"
    assert stelle(0.05, 0.3)["kamera"] is not kamera, "fast nur Garage im Bild"
    assert stelle(0.05, 0.1)["haus_im_bild"]["anteil_vorher"] == 0.05
