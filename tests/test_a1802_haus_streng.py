"""A1802 «Haus streng, Umgebung frei»: Schalter, Haltemaske und Linien, ohne torch und ohne Blender.

Die Rechnung im Bildmodell prüft ``test_a1802_rechnung_cpu.py`` (kleine Zufallsmodelle), das
Linienbild am gerenderten Haus ``test_a1802_linien_blender.py``.
"""
from __future__ import annotations

import dataclasses
import subprocess

import pytest

from aiimaging import backbone, bildlesen, bildschreiben, maske, render, seams, umrisshalt

B, H = 64, 48


def _bild(pfad, werte, b=B, h=H):
    bildschreiben.schreibe_graustufen_png(pfad, werte, b, h, bittiefe=8)
    return str(pfad)


def _haus(b=B, h=H, x0=24, x1=40, y0=16, y1=40):
    return [x0 <= x < x1 and y0 <= y < y1 for y in range(h) for x in range(b)]


@pytest.fixture
def auftrag(tmp_path):
    tiefe = _bild(tmp_path / "tiefe.png", [0.5] * (B * H))
    schoen = _bild(tmp_path / "beauty.png", [0.25] * (B * H))
    return render.RenderAuftrag(depth_png=tiefe, beauty_png=schoen, prompt="house", schritte=10,
                                bildeingang_staerke=0.7, ausgabe_png=str(tmp_path / "aus.png"))


@pytest.fixture
def schalter(tmp_path):
    return dict(linien_png=_bild(tmp_path / "linien.png", [0.0] * (B * H)), linien_staerke=0.35,
                haus_halten_png=_bild(tmp_path / "halten.png", [float(m) for m in _haus()]),
                haus_halten=0.5)


def _modell(gesehen):
    def modell(parameter):
        gesehen.append(dict(parameter))
        with open(parameter["ausgabe_png"], "wb") as f:
            f.write(b"x")
        return {"bild_png": parameter["ausgabe_png"], "modus_bestellt": parameter["modus"],
                "modus_gerechnet": parameter["modus"],
                **({"bildweg": {"haus_gehalten_bis": 7}} if "bildweg" in parameter else {})}
    return modell


# ------------------------------------------------------------------ die Schalter

def test_alle_schalter_sind_aus():
    s = render.Bildwegschalter()
    assert dataclasses.asdict(s) == {"linien_png": None, "linien_staerke": None,
                                     "haus_halten_png": None, "haus_halten": None}


def test_ohne_schalter_ist_der_parametersatz_der_heutige(auftrag):
    ohne, leer = [], []
    assert render.rendere(auftrag, modell=_modell(ohne))["status"] == "ok"
    e = render.rendere(auftrag, modell=_modell(leer), bildweg=render.Bildwegschalter())
    assert e["status"] == "ok"
    assert ohne == leer and "bildweg" not in ohne[0]
    assert "bildweg" not in e["parameter"]


def test_die_schalter_kommen_an_und_stehen_im_ergebnis(auftrag, schalter):
    gesehen = []
    e = render.rendere(auftrag, modell=_modell(gesehen), bildweg=render.Bildwegschalter(**schalter))
    assert e["status"] == "ok"
    assert gesehen[0]["bildweg"] == schalter
    assert e["parameter"]["bildweg"] == dict(schalter, haus_gehalten_bis=7)


@pytest.mark.parametrize("aenderung, wort", [
    ({"linien_staerke": None}, "linien_staerke"),
    ({"linien_png": None}, "linien_png"),
    ({"haus_halten": None}, "haus_halten"),
    ({"haus_halten_png": None}, "haus_halten_png"),
    ({"haus_halten": 1.5}, "haus_halten"),
    ({"haus_halten": True}, "haus_halten"),
    ({"linien_staerke": -0.1}, "linien_staerke"),
    ({"linien_png": "/gibt/es/nicht.png"}, "linien_png"),
])
def test_ein_falscher_schalter_wird_vor_dem_rechnen_abgelehnt(auftrag, schalter, aenderung, wort):
    gesehen = []
    e = render.rendere(auftrag, modell=_modell(gesehen),
                       bildweg=render.Bildwegschalter(**dict(schalter, **aenderung)))
    assert e["status"] == "abgelehnt" and gesehen == []
    assert wort in e["error"]


def test_haus_halten_braucht_den_grundrender_als_start(auftrag, schalter):
    a = dataclasses.replace(auftrag, bildeingang_staerke=None)
    e = render.rendere(a, modell=_modell([]), bildweg=render.Bildwegschalter(**schalter))
    assert e["status"] == "abgelehnt" and "bildeingang_staerke" in e["error"]


def test_haus_halten_und_umriss_halten_schliessen_sich_aus(auftrag, schalter):
    a = dataclasses.replace(auftrag, umriss_halten_png=schalter["haus_halten_png"])
    e = render.rendere(a, modell=_modell([]), bildweg=render.Bildwegschalter(**schalter))
    assert e["status"] == "abgelehnt" and "umriss_halten_png" in e["error"]


def test_nur_am_gelesenen_bildmodell(auftrag, schalter):
    fremd = next(n for n, b in backbone.BACKBONES.items()
                 if b.controlnet_familie != "z-image" and b.nur_forschung is None
                 and backbone.pruefe_lizenz(n).get("darf_ins_produkt", True))
    a = dataclasses.replace(auftrag, backbone=fremd, bildeingang_staerke=None)
    e = render.rendere(a, modell=_modell([]), bildweg=render.Bildwegschalter(
        linien_png=schalter["linien_png"], linien_staerke=0.3))
    assert e["status"] == "abgelehnt" and "ControlNet von Z-Image" in e["error"]


def test_etwas_anderes_als_schalter_wird_nicht_gedeutet(auftrag):
    e = render.rendere(auftrag, modell=_modell([]), bildweg={"haus_halten": 1})
    assert e["status"] == "abgelehnt" and "Bildwegschalter" in e["error"]


# ------------------------------------------------------------------ wie lange das Haus gehalten wird

@pytest.mark.parametrize("schritte, staerke, halten, bis", [
    (20, 0.7, 0.0, 6),        # wie heute: das Haus beginnt bei der Stufe des Bildeingangs
    (20, 0.7, 0.5, 13),
    (20, 0.7, 1.0, 20),       # ganz: das Haus bleibt der Grundrender
    (20, 0.5, 0.0, 10),
    (8, 0.5, 0.5, 6),
])
def test_haltedauer(schritte, staerke, halten, bis):
    assert render.haus_gehalten_bis(schritte, staerke, halten) == bis


# ------------------------------------------------------------------ die Haltemaske

def _befund(**mehr):
    return dict({"maske": _haus(), "gemessen": True, "gelaende_befund": maske.BEFUND_GELAENDE_GEFUNDEN,
                 "gelaende_namen": ["Terrain"], "bauwerk_namen": ["Putz", "Glas"], "grund": ""}, **mehr)


def test_das_haus_ist_ganz_weiss_und_der_rand_liegt_ausserhalb(tmp_path):
    ziel = tmp_path / "halten.png"
    v = umrisshalt.schreibe_haus_halten_png(ziel, _befund(), B, H, rand=6)
    werte, b, h = bildlesen.lies_png_graustufen(ziel)
    assert (b, h) == (B, H) and v["rand_px"] == 6
    haus, abstand = _haus(), umrisshalt.abstand_px(_haus(), B, H)
    for w, m, d in zip(werte, haus, abstand):
        if m:
            assert w == 1.0                       # kein Hauspunkt wird kuerzer gehalten
        elif d >= 6:
            assert w == 0.0                       # dort rechnet das Modell frei
        else:
            assert 0.0 < w < 1.0                  # der Rand, nur ausserhalb
    # nach aussen nie laenger gehalten: kein zweiter Umriss
    zeile = werte[20 * B + 39:20 * B + 50]
    assert all(a >= c for a, c in zip(zeile, zeile[1:]))


@pytest.mark.parametrize("befund, wort", [
    (_befund(maske=None, grund="Kein Material-ID-Pass im Bericht."), "Kein Material-ID-Pass"),
    (_befund(gelaende_befund=maske.BEFUND_NICHT_ENTSCHEIDBAR, gelaende_namen=[],
             bauwerk_namen=[""]), "keine brauchbaren"),
    (_befund(bauwerk_namen=["Putz", ""]), "namenlos"),
    (_befund(bauwerk_namen=["Beton"], gelaende_namen=["beton.001"]), "gleich"),
    (_befund(maske=[False] * (B * H)), "kein Haus"),
    (_befund(maske=[True] * (B * H)), "ganze Bild"),
])
def test_ohne_brauchbare_materialnamen_sagt_es_der_lauf(tmp_path, befund, wort):
    ziel = tmp_path / "halten.png"
    ziel.write_bytes(b"alt")
    with pytest.raises(umrisshalt.UmrissHaltenError, match=wort):
        umrisshalt.schreibe_haus_halten_png(ziel, befund, B, H)
    assert not ziel.exists(), "eine alte Maske darf nicht liegen bleiben"


def test_boden_mit_dem_material_des_hauses_faellt_auf():
    """Der Boden heisst als Körper «Terrain», trägt aber «Beton» wie die Wände: Die Tabelle kennt
    nur Beton, die Maske hielte den Boden für das Haus."""
    b = _befund(gelaende_befund=maske.BEFUND_KEIN_GELAENDE_BELEGT, gelaende_namen=[],
                bauwerk_namen=["Beton", "Glas"])
    assert umrisshalt.pruefe_haus_maske(b) is None
    satz = umrisshalt.pruefe_haus_maske(b, {"bbox_bauwerk_gelaende_namen": ["Terrain"]})
    assert "Terrain" in satz and "gleich" in satz


def test_linien_nur_am_haus(tmp_path):
    alle = _bild(tmp_path / "linien.png", [1.0] * (B * H))
    v = umrisshalt.schreibe_linien_am_haus(tmp_path / "am_haus.png", alle, _haus(), B, H)
    werte, _, _ = bildlesen.lies_png_graustufen(tmp_path / "am_haus.png")
    assert [w > 0 for w in werte] == _haus()
    assert v["linienpunkte"] == sum(_haus())


def test_der_linienschalter_geht_nur_an_den_render_lauf():
    rufe = []

    def starte(cmd, frist):
        rufe.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, "", "")
    s = umrisshalt.starte_mit_linien(starte)
    s(["blender", "--python", str(seams.BLENDER_RUNNER), "--", "--glb", "x"], 10)
    s(["blender", "--python", "blender_exr_lesen.py", "--", "--exr", "x"], 10)
    assert rufe[0][-1] == "--linien" and "--linien" not in rufe[1]


# ------------------------------------------------------------------ die Linien aus den Pässen

def _paesse(np, h=20, b=30):
    """Eine Wand quer zum Blick, 5 m entfernt, 2 cm je Bildpunkt."""
    n = np.zeros((h, b, 3))
    n[..., 2] = 1.0
    yy, xx = np.mgrid[0:h, 0:b]
    p = np.stack([xx * 0.02, yy * 0.02, np.zeros((h, b))], axis=-1)
    return n, p, np.ones((h, b), dtype=int), np.full((h, b), 5.0)


def test_linie_an_ruecksprung_knick_und_bauteilgrenze_sonst_keine():
    np = pytest.importorskip("numpy")
    n, p, k, t = _paesse(np)
    assert not umrisshalt.linien_aus_paessen(n, p, k, t).any()
    # Rücksprung einer Öffnung um 12 cm: Linie auf der näheren Seite
    p2, t2 = p.copy(), t.copy()
    p2[5:15, 10:20, 2] -= 0.12
    t2[5:15, 10:20] += 0.12
    r = umrisshalt.linien_aus_paessen(n, p2, k, t2)
    assert r[10, 9] and r[10, 20] and r[4, 12] and r[15, 12]
    assert not r[5:15, 10:20].any() and r.sum() == 40
    # Knick von 40 Grad: Linie; 10 Grad (gerundete Stütze aus Flächen): keine
    for grad, erwartet in ((40, True), (10, False)):
        n3, p3 = n.copy(), p.copy()
        w = np.radians(grad)
        n3[:, 15:] = [np.sin(w), 0, np.cos(w)]
        p3[:, 15:, 2] = -(p3[:, 15:, 0] - 0.29) * np.tan(w)
        assert umrisshalt.linien_aus_paessen(n3, p3, k, t).any() == erwartet
    # Fensterrahmen bündig in der Wand: nur die Bauteilgrenze trennt
    k4 = k.copy()
    k4[:, 15:] = 2
    assert umrisshalt.linien_aus_paessen(n, p, k4, t)[:, 14:16].any(axis=1).all()


def test_umriss_gegen_den_himmel_liegt_auf_dem_haus():
    np = pytest.importorskip("numpy")
    n, p, k, t = _paesse(np)
    k[:, :10] = 0
    r = umrisshalt.linien_aus_paessen(n, p, k, t)
    assert r[:, 10].all() and not r[:, :10].any()


def test_schraeg_gesehener_boden_erzeugt_keine_linie():
    np = pytest.importorskip("numpy")
    n, p, k, t = _paesse(np)
    n[...] = [0, 1, 0]
    p[..., 2] = np.arange(20)[:, None] ** 2 * 0.3      # nach hinten immer grössere Sprünge
    p[..., 1] = 0.0
    assert not umrisshalt.linien_aus_paessen(n, p, k, t + p[..., 2]).any()


@pytest.mark.parametrize("anteil", (0.5, 0.3))
def test_deckungsgleiche_bauteile_ergeben_keine_zufallslinien(anteil):
    """Runde 2, Befund am «Haus am Hang»: Überlappen zwei Wände in derselben Ebene, trifft der
    Strahl zufällig die eine oder andere. Die echte Ecke daneben bleibt."""
    np = pytest.importorskip("numpy")
    n, p, k, t = _paesse(np, 60, 60)
    k[:, 40:] = 2
    zufall = np.random.default_rng(3).random((60, 60)) < anteil
    streifen = np.zeros((60, 60), dtype=bool)
    streifen[:, 28:40] = True
    k[streifen & zufall] = 2
    n[:, 50:] = [1, 0, 0]                              # Hausecke, die Seitenwand läuft nach hinten
    p[:, 50:, 2] -= p[:, 50:, 0] - p[:, 49:50, 0]
    p[:, 50:, 0] = p[:, 49:50, 0]
    r = umrisshalt.linien_aus_paessen(n, p, k, t)
    assert r[:, 49:51].any(axis=1).all()
    r[:, 49:51] = False
    assert r.sum() <= 0.01 * streifen.sum(), r.sum()


def test_buendige_bauteile_behalten_ihre_linie():
    """Die Gegenseite: Rahmen, schmale Sprosse und schräge Grenze in einer Ebene sind Kanten."""
    np = pytest.importorskip("numpy")
    n, p, k, t = _paesse(np, 60, 60)
    zeile, spalte = np.mgrid[0:60, 0:60]
    k[10:50, 5:25] = 2                                 # Feld
    k[:, 40] = 3                                       # Sprosse, ein Bildpunkt breit
    k[(spalte > 45) & (spalte - 45 > zeile * 0.2)] = 4  # schräge Grenze
    schraeg = spalte + zeile == 30                     # Sprosse unter 45 Grad, ein Bildpunkt breit
    k[schraeg & (k == 2)] = 5
    r = umrisshalt.linien_aus_paessen(n, p, k, t)
    assert r[10:50, 4:6].any(axis=1).all() and r[10:50, 24:26].any(axis=1).all()
    assert r[9:11, 5:25].any(axis=0).all() and r[49:51, 5:25].any(axis=0).all()
    assert r[:, 39:42].any(axis=1).all()
    assert r[:, 45:].any(axis=1).all()
    assert r[schraeg & (k == 5)].all()


def test_schmale_ueberlappung_am_umriss_bleibt_ruhig():
    """Zwei Bildpunkte breit vor dem Himmel, wie die Ecke oben rechts am «Haus am Hang»."""
    np = pytest.importorskip("numpy")
    n, p, k, t = _paesse(np, 60, 60)
    k[::2, 29] = 2                       # nur Bauteil 2 hat drei fremde Nachbarn, Bauteil 1 zwei
    k[:, 30:] = 0
    r = umrisshalt.linien_aus_paessen(n, p, k, t)
    assert r[:, 29].all() and r.sum() == 60


def test_grenze_zum_dritten_bauteil_bleibt_neben_einer_ueberlappung():
    """Die Deckenkante läuft bis zur Hausecke, auch wenn sich dort zwei Wände überlappen."""
    np = pytest.importorskip("numpy")
    n, p, k, t = _paesse(np, 60, 60)
    k[:, 40:] = 2
    zufall = np.random.default_rng(3).random((60, 60)) < 0.5
    zufall[:, :28] = zufall[:, 40:] = False
    k[zufall] = 2
    k[:20] = 3                                         # Decke, bündig mit beiden Wänden
    r = umrisshalt.linien_aus_paessen(n, p, k, t)
    assert r[19:21].any(axis=0).all()
    r[19:21] = False
    assert not r.any()
