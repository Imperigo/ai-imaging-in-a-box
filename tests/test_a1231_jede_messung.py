"""A1231 «Jede Messung für sich»: die Box eines Modells hängt nie von einer früheren Messung ab.

**Befund (G-A1228 R2):** Die Proben aus A1197 und A1228 fangen je eine bestimmte
Abschwächung. Die Sabotage N1ry (fehlt bei einer Teilmessung das Mass, liefert
``szenenbox`` für Y die Box einer *früheren* Szene, still 30,5 m statt Fehler) überlebte sie
alle, denn jede Probe misst genau **eine** Szene in einem frischen Prozess. Ein Fehler, der
nur durch eine vorangegangene Messung entsteht, ist dort unsichtbar.

Diese Datei prüft zwei **Fehlerklassen** statt einzelner Sabotagen:

(a) **Zustandslosigkeit.** Dieselbe Messung einer Szene ergibt dasselbe Ergebnis, gleich
    welche Szenen vorher gemessen wurden. Bezugswert ist das Urteil eines **frischen
    Prozesses**, der nur diese eine Szene misst. Gefahren werden: alle geordneten Paare
    (A dann B, also jede Zwischenmessung vor jeder Szene), vertauschte Reihenfolgen und
    lange Folgen mit festem Samen, in denen Szenen mehrfach wiederkehren.

(b) **Zufallsmodelle mit festem Samen.** Mindestens 200 erzeugte Modelle, in denen eine
    zufällige Teilmenge der Primitive oder Achsen kein ``min``/``max`` trägt. Jedes ergibt
    ``GlbError`` (Szenenbox Y und Z, Bauwerksbox, Kette «abgelehnt»), keines eine Zahl. Vor
    jedem solchen Modell wird ein vollständiges gemessen und mit der von Hand gerechneten
    Box verglichen: das fängt zugleich einen Rest aus der Vormessung und eine falsche
    Hülle.

Regel 3: alle Geometrie ist synthetisch, aus ``tools/make_test_glb.py``.
"""
from __future__ import annotations

import copy
import json
import os
import random
import subprocess
import sys
from pathlib import Path

import pytest

from aiimaging import glbbox, kette

from test_a1197_z_oben import SZENE_Y_OBEN, _durch_die_kette, _erzeuger, _hoehe, _z_oben
from test_a1228_ohne_mass import (STRASSE, _glb_aus_json, _haus_primitive, _json_der_glb)

_QUELLE = Path(__file__).resolve().parents[1] / "src"

#: Ein zweites, anderes Haus (30,5 m statt 15,5 m): das Gift von N1ry, wenn es hängen bleibt.
ANDERES_HAUS = (
    ("Gelaendeplatte", (-14.0, -0.5, -12.0), (26.0, 0.0, 18.0)),
    ("Haus", (0.0, 0.0, 0.0), (12.0, 30.0, 9.0)),
)


# --------------------------------------------------------------------------------------
# Das Urteil über eine Messung: eine Zahl oder die Meldung, nie ein Absturz
# --------------------------------------------------------------------------------------

def _runde(box):
    return [[round(float(v), 6) for v in ecke] for ecke in box]


def _urteil(pfad, achse):
    """Alles, was die Wege einer Datei sagen, als vergleichbarer Text.

    Szenenbox und (nur für Y) Bauwerksbox. Eine Ausnahme ist Teil des Urteils (Klasse und
    Wortlaut), kein Abbruch: ob sie *dieselbe* ist wie im frischen Prozess, ist die Frage.
    """
    teile = []
    wege = [("szenenbox", lambda: glbbox.szenenbox(pfad, up_axis=achse))]
    if achse == "Y":
        wege.append(("bauwerksbox", lambda: glbbox.bauwerksbox(pfad, up_axis="Y")))
    for name, aufruf in wege:
        try:
            wert = aufruf()
            if isinstance(wert, dict):
                wert = {k: v for k, v in wert.items() if k != "dauer_s"}   # Uhrzeit ist kein Zustand
            teile.append(f"{name}: {json.dumps(wert, sort_keys=True, default=_json_zahl)}")
        except Exception as e:  # noqa: BLE001 — die Ausnahme IST das Urteil
            teile.append(f"{name}: {type(e).__name__}: {e}")
    return "\n".join(teile)


def _json_zahl(o):
    if isinstance(o, float):
        return round(o, 6)
    raise TypeError(type(o))


_FRISCH = r"""
import json, sys
sys.path[:0] = [sys.argv[1], sys.argv[2]]
from test_a1231_jede_messung import _urteil
print(_urteil(sys.argv[3], sys.argv[4]), end="")
"""


def _urteil_frisch(pfad, achse):
    """Dasselbe Urteil in einem neuen Prozess, der nur diese eine Datei misst."""
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    lauf = subprocess.run(
        [sys.executable, "-I", "-c", _FRISCH, str(_QUELLE), str(Path(__file__).parent),
         str(pfad), achse],
        capture_output=True, text=True, env=env, timeout=120)
    assert lauf.returncode == 0, lauf.stderr[-2000:]
    return lauf.stdout


# --------------------------------------------------------------------------------------
# Der Bestand an Szenen: vollständige, und solche, denen Mass fehlt (je Y und Z)
# --------------------------------------------------------------------------------------

def _glb(szene, tmp, name, bearbeite=None):
    js, rest = _json_der_glb(_erzeuger().baue_glb(szene))
    if bearbeite is not None:
        bearbeite(js)
    pfad = tmp / name
    pfad.write_bytes(_glb_aus_json(js, rest))
    return pfad


def _ohne(acc, *seiten):
    for s in seiten:
        acc.pop(s)


def _haus_ohne_mass(js):
    for p in _haus_primitive(js):
        _ohne(js["accessors"][p["attributes"]["POSITION"]], "min", "max")


def _haus_nur_min(js):
    for p in _haus_primitive(js):
        _ohne(js["accessors"][p["attributes"]["POSITION"]], "max")


def _haus_nur_max(js):
    for p in _haus_primitive(js):
        _ohne(js["accessors"][p["attributes"]["POSITION"]], "min")


def _haus_zweites_primitiv_ohne_mass(js):
    prims = _haus_primitive(js)
    zweites = copy.deepcopy(prims[0])
    acc = copy.deepcopy(js["accessors"][zweites["attributes"]["POSITION"]])
    _ohne(acc, "min", "max")
    js["accessors"].append(acc)
    zweites["attributes"]["POSITION"] = len(js["accessors"]) - 1
    prims.append(zweites)


def _haus_achse_fehlt(js):
    for p in _haus_primitive(js):
        acc = js["accessors"][p["attributes"]["POSITION"]]
        acc["min"], acc["max"] = acc["min"][:2], acc["max"][:2]


def _szenen(tmp):
    """``[(name, pfad, achse, soll_meldung)]``: der Bestand, an dem jede Reihenfolge läuft."""
    drei = SZENE_Y_OBEN + (STRASSE,)
    fabrik = [
        ("ganz", SZENE_Y_OBEN, None, False),
        ("anderes_haus", ANDERES_HAUS, None, False),
        ("drei_knoten", drei, None, False),
        ("haus_ohne_mass", SZENE_Y_OBEN, _haus_ohne_mass, True),
        ("drei_haus_ohne_mass", drei, _haus_ohne_mass, True),
        ("nur_min", SZENE_Y_OBEN, _haus_nur_min, True),
        ("nur_max", SZENE_Y_OBEN, _haus_nur_max, True),
        ("zweites_primitiv_ohne_mass", SZENE_Y_OBEN, _haus_zweites_primitiv_ohne_mass, True),
        ("achse_fehlt", SZENE_Y_OBEN, _haus_achse_fehlt, True),
    ]
    aus = []
    for name, szene, bearbeite, soll_meldung in fabrik:
        for achse in ("Y", "Z"):
            datei = _z_oben(szene) if achse == "Z" else szene
            aus.append((f"{name}_{achse}", _glb(datei, tmp, f"{name}_{achse}.glb", bearbeite),
                        achse, soll_meldung))
    return aus


@pytest.fixture(scope="module")
def bestand(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("a1231_bestand")
    szenen = _szenen(tmp)
    frisch = {name: _urteil_frisch(pfad, achse) for name, pfad, achse, _ in szenen}
    return szenen, frisch


# --------------------------------------------------------------------------------------
# (a) Zustandslosigkeit
# --------------------------------------------------------------------------------------

def test_a0_der_bestand_ist_ernst_gemeint(bestand):
    """Der Bezugswert selbst ist sinnvoll: vollständige Szenen messen, die anderen melden."""
    szenen, frisch = bestand
    for name, _pfad, achse, soll_meldung in szenen:
        if soll_meldung:
            assert "szenenbox: GlbError" in frisch[name], (name, frisch[name])
            assert "min/max" in frisch[name], (name, frisch[name])
        else:
            assert "szenenbox: [[" in frisch[name], (name, frisch[name])
    # Zwei vollständige Szenen unterscheiden sich in der Höhe: sonst fände ein Rest keinen Halt.
    assert frisch["ganz_Y"] != frisch["anderes_haus_Y"]
    assert frisch["ganz_Z"] != frisch["anderes_haus_Z"]


def test_a1_jedes_geordnete_paar_gibt_dasselbe_urteil_wie_ein_frischer_prozess(bestand):
    """A dann B: B gibt dasselbe Urteil wie allein im frischen Prozess, für jedes A und jedes B.

    Deckt jede Spur, die genau eine Vormessung hinterlässt (zuletzt gemessene Box, Cache des
    letzten Meshes, gemerkte Datei, gemerkte Achse).
    """
    szenen, frisch = bestand
    abweichungen = []
    for _na, pa, aa, _ in szenen:
        for nb, pb, ab, _ in szenen:
            _urteil(pa, aa)                                    # die Vormessung
            if _urteil(pb, ab) != frisch[nb]:
                abweichungen.append((_na, nb))
    assert len(szenen) * len(szenen) >= 300
    assert not abweichungen, f"{len(abweichungen)} Paare weichen ab, zuerst {abweichungen[:5]}"


def test_a2_vertauschte_reihenfolgen_geben_dasselbe_urteil(bestand):
    szenen, frisch = bestand
    folgen = [list(szenen), list(reversed(szenen)),
              sorted(szenen, key=lambda s: (s[3], s[0])), sorted(szenen, key=lambda s: (not s[3], s[0]))]
    for samen in range(30):
        mischung = list(szenen)
        random.Random(samen).shuffle(mischung)
        folgen.append(mischung)
    abweichungen = []
    for folge in folgen:
        for name, pfad, achse, _ in folge:
            if _urteil(pfad, achse) != frisch[name]:
                abweichungen.append(name)
    assert not abweichungen, sorted(set(abweichungen))


def test_a3_lange_folgen_mit_wiederkehr_und_dieselbe_szene_zweimal(bestand):
    """Zwischenmessungen eingestreut: lange Folgen mit festem Samen, Szenen kehren wieder."""
    szenen, frisch = bestand
    abweichungen = []
    for samen in range(40):
        rng = random.Random(1231_000 + samen)
        for name, pfad, achse, _ in rng.choices(szenen, k=40):
            if _urteil(pfad, achse) != frisch[name]:
                abweichungen.append((samen, name))
    assert not abweichungen, abweichungen[:5]


def test_a4_dieselbe_messung_zweimal_hintereinander_ist_gleich(bestand):
    szenen, frisch = bestand
    for name, pfad, achse, _ in szenen:
        eins, zwei = _urteil(pfad, achse), _urteil(pfad, achse)
        assert eins == zwei == frisch[name], name


def test_a5_die_achse_der_vormessung_klebt_nicht(bestand):
    """Dieselbe Datei in Y, dann in Z, dann wieder Y: jedes Urteil für sich."""
    szenen, _frisch = bestand
    for name, pfad, _achse, _ in szenen:
        y1 = _urteil(pfad, "Y")
        _urteil(pfad, "Z")
        y2 = _urteil(pfad, "Y")
        assert y1 == y2, name


# --------------------------------------------------------------------------------------
# (b) Zufallsmodelle mit festem Samen: eine Teilmenge der Primitive oder Achsen ohne Mass
# --------------------------------------------------------------------------------------

ANZAHL_MODELLE = 240
SAMEN = 20261219

#: Wie ein Accessor sein Mass verliert. «achse»: die Liste trägt weniger als drei Achsen.
DEFEKTE = ("beide", "min", "max", "achse_min", "achse_max", "leer_min")


def _zufallsquader(rng, anzahl):
    quader = []
    for i in range(anzahl):
        lo = [rng.choice((-30, -12, -4, 0, 3, 8)) + rng.random() for _ in range(3)]
        gross = [0.5 + rng.random() * 14 for _ in range(3)]
        quader.append((f"Teil{i}", tuple(lo), tuple(l + g for l, g in zip(lo, gross))))
    return tuple(quader)


def _zerstoere(acc, defekt):
    if defekt == "beide":
        acc.pop("min"), acc.pop("max")
    elif defekt == "min":
        acc.pop("min")
    elif defekt == "max":
        acc.pop("max")
    elif defekt == "achse_min":
        acc["min"] = acc["min"][: random_achsen(acc)]
    elif defekt == "achse_max":
        acc["max"] = acc["max"][: random_achsen(acc)]
    elif defekt == "leer_min":
        acc["min"] = []
    else:  # pragma: no cover
        raise AssertionError(defekt)


def random_achsen(acc):
    """Wie viele Achsen übrig bleiben: stabil aus dem Accessor, ohne zweiten Zufallsstrom."""
    return 1 + int(abs(sum(acc["min"] if "min" in acc else acc["max"]) * 1000)) % 2


def _zufallsmodell(rng, tmp, nummer, *, beschaedigt):
    """Ein Modell: 2 bis 7 Knoten, je 1 bis 4 Primitive; ``beschaedigt`` lässt eine Teilmenge ohne Mass.

    Returns:
        ``(pfad, quader, beschaedigte_namen, uebrige_primitive_mit_mass)``
    """
    quader = _zufallsquader(rng, rng.randint(2, 7))
    js, rest = _json_der_glb(_erzeuger().baue_glb(quader))
    knoten = {n["name"]: n for n in js["nodes"] if n.get("name")}
    primitive = []                                     # (name, index im Mesh, Accessor-Nr.)
    for name, _lo, _hi in quader:
        prims = js["meshes"][knoten[name]["mesh"]]["primitives"]
        for _ in range(rng.randint(0, 3)):             # bis zu drei weitere Primitive
            kopie = copy.deepcopy(prims[0])
            js["accessors"].append(copy.deepcopy(js["accessors"][kopie["attributes"]["POSITION"]]))
            kopie["attributes"]["POSITION"] = len(js["accessors"]) - 1
            prims.append(kopie)
        primitive += [(name, i, p["attributes"]["POSITION"]) for i, p in enumerate(prims)]
    beschaedigte = []
    mit_mass_im_beschaedigten_knoten = 0
    if beschaedigt:
        wahl = rng.sample(primitive, rng.randint(1, max(1, min(len(primitive), 5))))
        for name, _i, acc_nr in wahl:
            _zerstoere(js["accessors"][acc_nr], rng.choice(DEFEKTE))
            beschaedigte.append(name)
        namen = set(beschaedigte)
        mit_mass_im_beschaedigten_knoten = sum(
            1 for n, _i, a in primitive
            if n in namen and "min" in js["accessors"][a] and "max" in js["accessors"][a]
            and len(js["accessors"][a]["min"]) >= 3 and len(js["accessors"][a]["max"]) >= 3)
    pfad = tmp / f"zufall_{nummer}.glb"
    pfad.write_bytes(_glb_aus_json(js, rest))
    erste = next(n for n, _lo, _hi in quader if n in set(beschaedigte)) if beschaedigte else None
    return pfad, quader, erste, mit_mass_im_beschaedigten_knoten


def _wahre_szenenbox_y(quader):
    lo = [min(q[1][i] for q in quader) for i in range(3)]
    hi = [max(q[2][i] for q in quader) for i in range(3)]
    return [[lo[0], -hi[2], lo[1]], [hi[0], -lo[2], hi[1]]]


def test_b_zufallsmodelle_ohne_teilmass_ergeben_nie_eine_zahl(tmp_path):
    rng = random.Random(SAMEN)
    fehler = []
    gezaehlt = {"modelle": 0, "teilmenge_im_knoten": 0, "achse": 0, "nur_eine_seite": 0}
    for nummer in range(ANZAHL_MODELLE):
        # Die Vormessung: ein vollständiges Modell, dessen Box von Hand nachgerechnet wird.
        gut, gut_quader, _e, _m = _zufallsmodell(rng, tmp_path, f"g{nummer}", beschaedigt=False)
        erwartet = _wahre_szenenbox_y(gut_quader)
        gemessen = glbbox.szenenbox(gut, up_axis="Y")
        if gemessen is None or any(abs(a - b) > 1e-4 for ea, eb in zip(gemessen, erwartet)
                                   for a, b in zip(ea, eb)):
            fehler.append((nummer, "vollstaendig", gemessen, erwartet))

        pfad, quader, erster, mit_mass = _zufallsmodell(
            rng, tmp_path, f"d{nummer}", beschaedigt=True)
        gezaehlt["modelle"] += 1
        gezaehlt["teilmenge_im_knoten"] += mit_mass > 0
        for achse in ("Y", "Z"):
            try:
                box = glbbox.szenenbox(pfad, up_axis=achse)
            except glbbox.GlbError as e:
                text = str(e)
                if "min/max" not in text or erster not in text:
                    fehler.append((nummer, achse, "Meldung ohne min/max oder ohne Knoten", text))
            except Exception as e:  # noqa: BLE001
                fehler.append((nummer, achse, "falsche Ausnahme", type(e).__name__, str(e)))
            else:
                fehler.append((nummer, achse, "Zahl statt Meldung", box))
        try:
            aus = glbbox.bauwerksbox(pfad, up_axis="Y")
        except glbbox.GlbError:
            pass
        except Exception as e:  # noqa: BLE001
            fehler.append((nummer, "bauwerksbox", "falsche Ausnahme", type(e).__name__, str(e)))
        else:
            fehler.append((nummer, "bauwerksbox", "Zahl statt Meldung", aus.get("bbox_szene")))
        if nummer % 4 == 0:                            # die Kette: «abgelehnt», keine Box
            ergebnis = _durch_die_kette(pfad, "Y" if nummer % 8 == 0 else "Z", tmp_path)
            if ergebnis["status"] != kette.STATUS_ABGELEHNT or ergebnis["bbox"] is not None:
                fehler.append((nummer, "kette", ergebnis["status"], ergebnis["bbox"]))
    assert gezaehlt["modelle"] >= 200
    # Die Erzeugung deckt beide Formen ab: Teilmenge im Knoten (ein Primitiv hat Mass, ein
    # anderes nicht) kommt mehrfach vor, sonst prüfte die Probe nur den leichten Fall.
    assert gezaehlt["teilmenge_im_knoten"] >= 20, gezaehlt
    assert not fehler, f"{len(fehler)} Fälle: {fehler[:3]}"


def test_b_die_zufallsmodelle_sind_wirklich_verschieden_und_stabil(tmp_path):
    """Fester Samen heisst: dieselben Modelle bei jedem Lauf, und mehr als ein Modell."""
    def lauf():
        rng = random.Random(SAMEN)
        return [_zufallsmodell(rng, tmp_path, f"s{i}", beschaedigt=True)[0].read_bytes()
                for i in range(30)]
    eins, zwei = lauf(), lauf()
    assert eins == zwei
    assert len(set(eins)) >= 25
