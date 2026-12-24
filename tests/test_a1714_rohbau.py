"""«Rohbau bleibt im Bild» (A1714): fünf Mängel aus der Gegenlesung zu A1595.

M1 Ein Rohbau ohne Dach steckt am Hang bergseits im Boden und galt darum als freie Mauer.
M2 Der Satz zur Mauer stand auch bei einer Mauer in 60 m Entfernung.
M3 Ein Nachbar, der nur im Material «Bestand» heisst, wurde statt des Entwurfs gerahmt.
M4 «Näher heran» schrieb den Standort einer fremden Mappe in die offene.
M5 Auf Gelände war ein Haus angeschnitten, das ganz genug füllt, und kein Satz sagte es.
"""
from __future__ import annotations

import json
import struct

import pytest
from PIL import Image
from test_a1588_haus_fuellt_das_bild import SEITENPROBE, _eintrag, _strahlen, server  # noqa: F401
from test_a1595_am_hang import _gelaende, _hoehe, _q
from test_a1596_augenhoehe import _flaechen_glb
from test_multipass import ohne_blender

from aiimaging import glbbox, kameras, seams

RICHTUNGEN = kameras.VORGABE_RICHTUNGEN


def _ring(x0, y0, x1, y1, unten, oben, d=.3):
    return [*_q(x0, y0, unten, x1, y0 + d, oben), *_q(x0, y1 - d, unten, x1, y1, oben),
            *_q(x0, y0 + d, unten, x0 + d, y1 - d, oben), *_q(x1 - d, y0 + d, unten, x1, y1 - d, oben)]


def _kasten(x0, y0, x1, y1, hoehe):
    return [*_ring(x0, y0, x1, y1, -1, hoehe), *_q(x0, y0, hoehe, x1, y1, hoehe + .3)]


ROHBAU = _ring(-7, -5, 7, 5, -1, 3)
HAUS = _kasten(-7, -5, 7, 5, 6)


def _mit_material(glb, stoffe):
    """``stoffe``: Name des Netzes zu den Namen seiner Materialien, je eines für einen gleich grossen Teil."""
    roh = glb.read_bytes()
    lang = struct.unpack("<I", roh[12:16])[0]
    j, rest = json.loads(roh[20:20 + lang]), roh[20 + lang:]
    j["materials"] = []
    for k in j["nodes"]:
        netz, namen = j["meshes"][k["mesh"]], stoffe.get(k["name"], ["Putz"])
        nr = netz["primitives"][0]["attributes"]["POSITION"]
        ganz, teile = j["accessors"][nr], []
        je = ganz["count"] // 3 // len(namen) * 3
        for i, name in enumerate(namen):
            j["accessors"].append({**ganz, "byteOffset": 12 * je * i,
                                   "count": je if i + 1 < len(namen) else ganz["count"] - je * i})
            j["materials"].append({"name": name})
            teile.append({"attributes": {"POSITION": len(j["accessors"]) - 1}, "material": len(j["materials"]) - 1})
        netz["primitives"] = teile
    js = json.dumps(j).encode()
    js += b" " * (-len(js) % 4)
    glb.write_bytes(roh[:8] + struct.pack("<II", 20 + len(js) + len(rest), len(js)) + b"JSON" + js + rest)


def _bild(tmp_path, netze, richtung, z=None, stoffe=None, gross=True):
    """``(Kamera, Anteil des Hauses, Pixel des Hauses am Bildrand)``, gezählt im Kennfarbenbild."""
    glb = _flaechen_glb(tmp_path / "m.glb", {**netze, **({"gelaende": _gelaende(z)} if z else {})})
    if stoffe:
        _mit_material(glb, stoffe)
    box = glbbox.rahmungsbox(glb, up_axis="Y")["box"]
    b = seams.glb_zu_multipass(glb, tmp_path / "aus", up_axis="Y", aufloesung=128, samples=1, beauty=False,
                               material_id=True, kamera=richtung, haus_gross=gross,
                               **({"kamera_huellbox": box} if box else {"kamera_ausschnitt": True}))
    farben = {tuple(e["farbe_srgb_8bit"]) for e in b["material_id_tabelle"] if e["name"].startswith("Haus")}
    bild = Image.open(b["material_id_png"]).convert("RGB")
    (breite, hoehe), px = bild.size, bild.load()
    voll = [(x, y) for x in range(breite) for y in range(hoehe) if px[x, y] in farben]
    return b["kamera"], len(voll) / (breite * hoehe), sum(x in (0, breite - 1) or y in (0, hoehe - 1) for x, y in voll)


EBEN = _hoehe(0, "tal")


# ─────────────────────────────────────────────────────────────────────────────────── M1

@ohne_blender
@pytest.mark.parametrize("prozent, wohin, richtung", [
    (8, "quer", "s"), (12, "tal", "s"), (12, "tal", "n"), (15, "quer", "n"), (20, "tal", "s"), (20, "quer", "s")])
def test_ein_rohbau_am_hang_steht_im_bild_und_nicht_die_garage(tmp_path, prozent, wohin, richtung):
    z = _hoehe(prozent, wohin)
    garage = _q(40, -3, z(43, 0) - 1, 46, 3, z(43, 0) + 3)
    k, anteil, _ = _bild(tmp_path, {"Haus": ROHBAU, "Garage": garage}, richtung, z)
    assert anteil >= .2, k["haus_im_bild"]
    assert k["haus_im_bild"]["anteil"] == pytest.approx(anteil, abs=.03)


def test_was_im_boden_steckt_und_fuer_sich_steht_ist_nicht_das_haus():
    """Zum Haus gehört nur, was an einer hohen Wand hängt, nicht der Erdkeller daneben."""
    haus = {(x, y): (0., 6.) for x in range(12) for y in range(10)}
    keller = {(x, y): (-2.5, .5) for x in range(30, 36) for y in range(5)}
    bergseits = {(x, 10): (0., 2.5) for x in range(12)}
    aus = kameras.haus_und_mauern([haus, keller, bergseits], boden=lambda x, y: 1.5 if 5 <= y <= 5.5 else 0.)
    assert not keller.keys() & aus["zellen"].keys() and not aus["mauern"]
    assert bergseits.keys() <= aus["zellen"].keys()


# ─────────────────────────────────────────────────────────────────────────────────── M2

@ohne_blender
@pytest.mark.parametrize("weit", [20, 40, 60])
def test_eine_ferne_mauer_ist_keine_mauer_beim_haus(tmp_path, weit):
    netze = {"Haus": HAUS, "Wand": _q(7 + weit, -15, 0, 7.3 + weit, 15, 3)}
    k, anteil, _ = _bild(tmp_path, netze, "s", EBEN)
    assert kameras.SATZ_MAUER_FEHLT not in k["haus_im_bild"]["satz"] and anteil >= .2


@ohne_blender
def test_eine_mauer_in_zehn_metern_bekommt_den_satz(tmp_path):
    netze = {"Haus": HAUS, "Wand": _q(17, -25, 0, 17.3, 15, 3)}
    k, _, _ = _bild(tmp_path, netze, "s", EBEN)
    assert kameras.SATZ_MAUER_FEHLT in k["haus_im_bild"]["satz"]


# ─────────────────────────────────────────────────────────────────────────────────── M3

NACHBAR = _q(20, -12, 0, 44, 12, 9)


@ohne_blender
@pytest.mark.parametrize("richtung", ["s", "nNW"])
@pytest.mark.parametrize("stoff", ["Bestand", "Bestand.001"])
def test_ein_nachbar_mit_material_bestand_ist_nicht_das_haus(tmp_path, stoff, richtung):
    k, anteil, _ = _bild(tmp_path, {"Haus": HAUS, "Koerper": NACHBAR}, richtung, EBEN,
                         {"Haus": ["Haus_Putz"], "Koerper": [stoff]})
    assert anteil >= .2, k["haus_im_bild"]


@ohne_blender
def test_ein_umbau_mit_einzelnen_waenden_bestand_bleibt_das_haus(tmp_path):
    k, anteil, _ = _bild(tmp_path, {"Haus": HAUS}, "s", EBEN, {"Haus": ["Haus_Putz", "Bestand"]})
    assert k["haus_im_bild"]["genuegt"] and anteil > .1


# ─────────────────────────────────────────────────────────────────────────────────── M4

@pytest.mark.parametrize("fremd", [False, True])
def test_naeher_heran_gibt_es_nur_in_der_mappe_des_laufs(server, monkeypatch, fremd):  # noqa: F811
    import test_a0849_standpunkt_anleitung as anleitung
    ordner = "'/eine/andere/Mappe'" if fremd else "offenerOrdner"
    probe = SEITENPROBE.replace("const stand = { laeuft: true,", f"const stand = {{ laeuft: true, ordner: {ordner},")
    probe = probe.replace("aus.bleibt = weg.isConnected; weg.click();", "aus.knopf = !!weg; if (weg) weg.click();")
    # Derselbe Hinweis, während die Mappe wechselt: Der Knopf geht und kommt mit.
    probe = probe.replace("    stand.fertige = [];", """    const eigene = offenerOrdner; aus.wechsel = [];
    for (const m of ["/eine/dritte/Mappe", eigene]) {
      offenerOrdner = m; zeigeLauf(stand); aus.wechsel.push(!!el("laufhinweis").querySelector("button"));
    }
    stand.fertige = [];""")
    assert "aus.knopf" in probe and "aus.wechsel" in probe and ordner in probe
    haus = {"satz": "Sechs Teile liegen weit weg.", "auge": [0.0, -60.0, 1.6], "blick_auf": [0.0, 0.0, 3.0]}
    bilder = [server._bild_fuer_die_flaeche(_eintrag(haus_im_bild=haus)),
              server._bild_fuer_die_flaeche({**_eintrag("Score 0.9", urteil=True, anwendbar=True), "bild": "b.png"})]
    leer = anleitung.mappe()
    monkeypatch.setattr(anleitung, "mappe", lambda: {**leer, "bilder": bilder})
    monkeypatch.setattr(anleitung, "PROBE", probe)
    m, _ = anleitung.fahre("naeher")
    assert m.get("fehler") is None and m["knopf"] is not fremd
    assert m["wechsel"] == [False, not fremd]
    assert m["lauf"].startswith("Das Haus steht zu klein.")          # der Hinweis selbst bleibt
    # Fremd bleiben die Felder, wie der Knopf am Bild der offenen Mappe sie gefüllt hat.
    assert m["lauffelder"] == (m["felder"][:2] if fremd else ["1,00", "-12,50"])


# ─────────────────────────────────────────────────────────────────────────────────── M5

ANBAU = [*HAUS, *_kasten(7, -4, 19, 4, 3)]
CARPORT = [*HAUS, *_q(7, -3, 2.6, 19, 3, 2.8)] + [
    f for x, y in ((13, -3), (13, 2.8), (18.8, -3), (18.8, 2.8)) for f in _q(x, y, -1, x + .2, y + .2, 2.6)]
INNENHOF = [*_kasten(-12, 2, 12, 10, 6), *_kasten(-12, -12, -6, 2, 3), *_kasten(6, -12, 12, 2, 3),
            *_kasten(-6, -12, 6, -8, 3)]
# Die fünf Häuser aus dem Entscheid der Steuerung: Reihenhauszeile, Riegel, Bungalow, Halle, flacher Riegel.
FUENF = {"zeile": _q(-30, -5, -1, 30, 5, 9), "riegel": _q(-20, -4, -1, 20, 4, 7), "bungalow": _q(-9, -5, -1, 9, 5, 3.2),
         "halle": _q(-33, -5, -1, 33, 5, 3.45), "flach": _q(-15, -6, -1, 15, 6, 3.5)}
BAUTEN = {"anbau": ANBAU, "carport": CARPORT, "innenhof": INNENHOF, "eingeschossig": ROHBAU, **FUENF}


@ohne_blender
@pytest.mark.parametrize("richtung", RICHTUNGEN)
@pytest.mark.parametrize("gelaende", [False, True])
@pytest.mark.parametrize("was", BAUTEN)
def test_ganz_geht_vor_und_angeschnitten_nur_so_weit_wie_noetig(tmp_path, was, gelaende, richtung):
    k, anteil, am_rand = _bild(tmp_path, {"Haus": BAUTEN[was]}, richtung, EBEN if gelaende else None)
    befund = k["haus_im_bild"]
    assert anteil >= .2 and befund["genuegt"], befund
    if kameras.SATZ_ANGESCHNITTEN in befund["satz"]:
        assert anteil <= .235 and k["ausschnitt"] and not k["vollstaendig"], befund
    else:
        assert not am_rand and k["vollstaendig"], befund
    if was in FUENF:                                    # die lange Seite, nicht der Giebel
        assert k["kuerzel"][0] == richtung[0], befund


@ohne_blender
def test_leicht_gedreht_und_ganz_geht_vor_dem_anschnitt(tmp_path):
    """Frontal füllt der Bungalow ganz keine 20 %, 35 Grad gedreht schon."""
    k, anteil, am_rand = _bild(tmp_path, {"Haus": FUENF["bungalow"]}, "s")
    assert k["kuerzel"] != "s" and k["kuerzel"][0] == "s" and not am_rand and anteil >= .2, k["haus_im_bild"]


@ohne_blender
@pytest.mark.parametrize("was, von", [("zeile", "Osten"), ("riegel", "Osten"), ("halle", None), ("flach", None)])
def test_der_satz_nennt_die_seite_von_der_das_haus_ganz_im_bild_stuende(tmp_path, was, von):
    k, _, _ = _bild(tmp_path, {"Haus": FUENF[was]}, "s", EBEN)
    assert k["haus_im_bild"]["satz"] == " ".join(
        [kameras.SATZ_ANGESCHNITTEN, *([f"Von {von} stünde es ganz im Bild."] if von else [])])
    assert "Standpunkt von Hand" in kameras.SATZ_ANGESCHNITTEN


@ohne_blender
@pytest.mark.parametrize("gelaende", [False, True])
@pytest.mark.parametrize("was", ["zeile", "bungalow", "anbau", "innenhof", "eingeschossig"])
def test_die_drei_vorgabebilder_zeigen_drei_ansichten(tmp_path, was, gelaende):
    blicke = set()
    for r in RICHTUNGEN:
        (tmp_path / r).mkdir()
        blicke.add(_bild(tmp_path / r, {"Haus": BAUTEN[was]}, r, EBEN if gelaende else None)[0]["kuerzel"])
    assert len(blicke) == 3


@ohne_blender
def test_die_gewaehlte_richtung_behaelt_die_kamera_und_sagt_den_anschnitt(tmp_path):
    k, anteil, am_rand = _bild(tmp_path, {"Haus": FUENF["halle"]}, "s", EBEN, gross=False)
    assert not k["haus_im_bild"]["nachgestellt"] and k["ausschnitt"] and am_rand and anteil > .25
    assert k["haus_im_bild"]["satz"] == kameras.SATZ_ANGESCHNITTEN


def _stelle(box, richtung="s"):
    kamera = kameras.kamerasatz(box, kuerzel=(richtung,), seitenverhaeltnis=1.0, ausschnitt=True)["kameras"][0]
    return kameras.haus_ins_bild(kamera, box, _strahlen([("Haus", *box)], raster=96))


def test_der_turm_wird_in_der_hoehe_nicht_angeschnitten():
    """Ganz füllt er keine 20 %, und links und rechts gibt es nichts abzuschneiden."""
    aus = _stelle([[-2, -2, 0], [2, 2, 40]])
    assert not aus["kamera"]["ausschnitt"] and kameras.SATZ_ANGESCHNITTEN not in aus["haus_im_bild"]["satz"]
    assert not aus["haus_im_bild"]["genuegt"]


@pytest.mark.parametrize("richtung", RICHTUNGEN)
def test_angeschnitten_wird_von_der_bestellten_seite_bis_es_genuegt(richtung):
    aus = _stelle([[-33, -5, 0], [33, 5, 3.45]], richtung)
    assert aus["kamera"]["kuerzel"] == richtung and aus["kamera"]["ausschnitt"]
    assert kameras.HAUS_ANTEIL_URTEIL <= aus["haus_im_bild"]["anteil"] <= .225         # eine Zeile Strahlen mehr


def test_geht_es_weder_ganz_noch_weniger_angeschnitten_bleibt_die_kamera():
    """Nur von hier ist genug zu sehen: lieber dieses Bild mit Satz als ein ganzes Haus mit 5 %."""
    box = [[-33, -5, 0], [33, 5, 3.45]]
    kamera = kameras.kamerasatz(box, kuerzel=("s",), seitenverhaeltnis=1.0, ausschnitt=True)["kameras"][0]
    aus = kameras.haus_ins_bild(kamera, box, lambda auge, *_: .3 if auge == kamera["auge"] else .05)
    assert aus["kamera"] is kamera and aus["haus_im_bild"]["anteil"] == .3
    assert aus["haus_im_bild"]["satz"] == kameras.SATZ_ANGESCHNITTEN


def test_ist_die_seite_verstellt_steht_das_haus_von_der_anderen_ganz_im_bild():
    """Erst wenn von der Seite der Vorgabe nichts geht, wechselt die Kamera, und auch dort geht ganz vor."""
    box = [[-5, -30, 0], [5, 30, 9]]
    kamera = kameras.kamerasatz(box, kuerzel=("s",), seitenverhaeltnis=1.0, ausschnitt=True)["kameras"][0]
    frei = _strahlen([("Haus", *box)], raster=96)
    aus = kameras.haus_ins_bild(kamera, box, lambda auge, *w: frei(auge, *w) if auge[1] > -12 else 0.0)
    befund = aus["haus_im_bild"]
    assert befund["genuegt"] and befund["richtung"][0] == "n" and not aus["kamera"]["ausschnitt"], befund
    assert kameras.SATZ_ANGESCHNITTEN not in befund["satz"], befund
