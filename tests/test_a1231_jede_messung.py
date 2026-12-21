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
import math
import os
import random
import struct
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


def _urteil(pfad, achse, *, rueckwaerts=False):
    """Alles, was die Wege einer Datei sagen, als vergleichbarer Text.

    Szenenbox, (nur für Y) Bauwerksbox und (seit A1231 R2) die Bauwerksbox mit Achse Z. Eine
    Ausnahme ist Teil des Urteils (Klasse und Wortlaut), kein Abbruch: ob sie *dieselbe* ist
    wie im frischen Prozess, ist die Frage. ``rueckwaerts`` fährt die Wege in umgekehrter
    Reihenfolge (Bauwerksbox zuerst) und gibt die Zeilen in der gewohnten Ordnung zurück.
    """
    teile = []
    wege = [("szenenbox", lambda: glbbox.szenenbox(pfad, up_axis=achse))]
    if achse == "Y":
        wege.append(("bauwerksbox", lambda: glbbox.bauwerksbox(pfad, up_axis="Y")))
    wege.append(("bauwerksbox_z", lambda: glbbox.bauwerksbox(pfad, up_axis="Z")))
    if rueckwaerts:
        wege = list(reversed(wege))
    for name, aufruf in wege:
        try:
            wert = aufruf()
            if isinstance(wert, dict):
                wert = {k: v for k, v in wert.items() if k != "dauer_s"}   # Uhrzeit ist kein Zustand
            teile.append(f"{name}: {json.dumps(wert, sort_keys=True, default=_json_zahl)}")
        except Exception as e:  # noqa: BLE001 — die Ausnahme IST das Urteil
            teile.append(f"{name}: {type(e).__name__}: {e}")
    if rueckwaerts:
        teile = list(reversed(teile))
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


def _haus_achse(wert, seite="max", achse=1):
    def bearbeite(js):
        for p in _haus_primitive(js):
            js["accessors"][p["attributes"]["POSITION"]][seite][achse] = wert
    return bearbeite


def _haus_max_leer(js):
    for p in _haus_primitive(js):
        js["accessors"][p["attributes"]["POSITION"]]["max"] = []


def _haus_ohne_position(js):
    for p in _haus_primitive(js):
        p["attributes"]["POSITION_ALT"] = p["attributes"].pop("POSITION")


def _ohne_meshes(js):
    """Eine Szene ohne einen einzigen Mesh-Knoten: die Antwort ist ``None``, nie eine alte Box."""
    for n in js["nodes"]:
        n.pop("mesh", None)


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
        # A1231 R2: Werte, die keine endliche Zahl sind, und Formen, die frueher durchrutschten.
        ("max_null_in_y", SZENE_Y_OBEN, _haus_achse(None), True),
        ("min_nan", SZENE_Y_OBEN, _haus_achse(float("nan"), "min", 0), True),
        ("max_inf", SZENE_Y_OBEN, _haus_achse(float("inf")), True),
        ("max_text", SZENE_Y_OBEN, _haus_achse("12", "max", 0), True),
        ("max_bool", SZENE_Y_OBEN, _haus_achse(True, "max", 2), True),
        ("max_leer", SZENE_Y_OBEN, _haus_max_leer, True),
        ("ohne_position", SZENE_Y_OBEN, _haus_ohne_position, True),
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
# (a) Runde 2: Bauwerksbox zuerst, leere Szene, gleicher Pfad neu geschrieben, die Kette
#     mit einem angenommenen Modell davor, ein frischer Prozess NACH vielen Messungen
# --------------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def bestand_r2(bestand, tmp_path_factory):
    """Der Bestand aus (a), dazu die leere Szene (kein Mesh-Knoten: ``None``, nie eine alte Box)."""
    szenen, frisch = bestand
    tmp = tmp_path_factory.mktemp("a1231_bestand_r2")
    dazu = []
    for achse in ("Y", "Z"):
        datei = _z_oben(SZENE_Y_OBEN) if achse == "Z" else SZENE_Y_OBEN
        dazu.append((f"leer_{achse}", _glb(datei, tmp, f"leer_{achse}.glb", _ohne_meshes), achse, False))
    frisch = dict(frisch)
    frisch.update({name: _urteil_frisch(pfad, achse) for name, pfad, achse, _ in dazu})
    return list(szenen) + dazu, frisch


def test_a6_bauwerksbox_zuerst_und_die_leere_szene_jedes_paar(bestand_r2):
    """A dann B, aber B mit der Bauwerksbox zuerst (Y und Z), und die leere Szene im Bestand.

    Deckt Zustand, der nur hängen bleibt, wenn die Bauwerksbox einer Datei direkt nach einer
    anderen Datei gemessen wird (G-A1231 R1, Mangel 6), und eine leere Szene, die die Box der
    Vormessung erbt (``None`` ist die einzige richtige Antwort).
    """
    szenen, frisch = bestand_r2
    assert "szenenbox: null" in frisch["leer_Y"] and "szenenbox: null" in frisch["leer_Z"]
    abweichungen = []
    for na, pa, aa, _ in szenen:
        for nb, pb, ab, _ in szenen:
            _urteil(pa, aa, rueckwaerts=True)
            if _urteil(pb, ab, rueckwaerts=True) != frisch[nb]:
                abweichungen.append((na, nb))
    assert not abweichungen, f"{len(abweichungen)} Paare weichen ab, zuerst {abweichungen[:5]}"


def test_a7_dieselbe_datei_neu_geschrieben_wird_neu_gemessen(tmp_path):
    """Gleicher Pfad, neuer Inhalt: das Urteil folgt dem Inhalt, nie einer früheren Messung.

    Fängt einen Merker je Pfad (G1: 15 m statt 30 m nach einem neuen Export), auch wenn der
    neue Inhalt gleich gross ist oder ein Modell ohne Mass ist.
    """
    pfad = tmp_path / "modell.glb"
    folge = [("ganz", SZENE_Y_OBEN, None), ("anderes_haus", ANDERES_HAUS, None),
             ("haus_ohne_mass", SZENE_Y_OBEN, _haus_ohne_mass), ("ganz", SZENE_Y_OBEN, None),
             ("max_null", SZENE_Y_OBEN, _haus_achse(None)), ("anderes_haus", ANDERES_HAUS, None),
             ("leer", SZENE_Y_OBEN, _ohne_meshes), ("ganz", SZENE_Y_OBEN, None)]
    for achse in ("Y", "Z"):
        for name, szene, bearbeite in folge * 2:
            datei = _z_oben(szene) if achse == "Z" else szene
            _glb(datei, tmp_path, "modell.glb", bearbeite)
            jetzt = _urteil(pfad, achse)
            # Derselbe Inhalt unter einem Namen, den nie jemand gemessen hat: der Bezug.
            neu = _glb(datei, tmp_path, f"einmal_{name}_{achse}_{len(list(tmp_path.iterdir()))}.glb",
                       bearbeite)
            assert jetzt == _urteil(neu, achse), (achse, name)


def _kette_urteil(pfad, achse, out):
    aus = _durch_die_kette(pfad, achse, out)
    return {"status": aus["status"], "bbox": None if aus.get("bbox") is None else _runde(aus["bbox"]),
            "torwaechter": (aus.get("torwaechter") or {}).get("entscheidung")}


_FRISCH_KETTE = r"""
import json, sys, pathlib, tempfile
sys.path[:0] = [sys.argv[1], sys.argv[2]]
from test_a1231_jede_messung import _kette_urteil
print(json.dumps(_kette_urteil(sys.argv[3], sys.argv[4], pathlib.Path(tempfile.mkdtemp()))))
"""


def _kette_frisch(pfad, achse):
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    lauf = subprocess.run(
        [sys.executable, "-I", "-c", _FRISCH_KETTE, str(_QUELLE), str(Path(__file__).parent),
         str(pfad), achse], capture_output=True, text=True, env=env, timeout=120)
    assert lauf.returncode == 0, lauf.stderr[-2000:]
    return json.loads(lauf.stdout)


def test_a8_die_kette_nach_einem_angenommenen_modell(bestand_r2, tmp_path):
    """Erst ein Modell, das die Kette annimmt, dann eines ohne Mass: «abgelehnt», keine Box.

    Und für jedes Modell des Bestands dasselbe Urteil wie im frischen Prozess, der nur dieses
    eine Modell durch die Kette schickt.
    """
    szenen, _frisch = bestand_r2
    pfade = {name: (pfad, achse, soll) for name, pfad, achse, soll in szenen}
    abweichungen = []
    for vorher in ("ganz_Y", "ganz_Z", "anderes_haus_Y", "anderes_haus_Z"):
        pv, av, _ = pfade[vorher]
        for name, (pfad, achse, soll_meldung) in pfade.items():
            angenommen = _kette_urteil(pv, av, tmp_path)
            assert angenommen["status"] == kette.STATUS_OK, (vorher, angenommen)
            jetzt = _kette_urteil(pfad, achse, tmp_path)
            if soll_meldung or name.startswith("leer"):
                if jetzt["status"] != kette.STATUS_ABGELEHNT or jetzt["bbox"] is not None:
                    abweichungen.append((vorher, name, jetzt))
    for name, (pfad, achse, _soll) in pfade.items():
        _kette_urteil(pfade["ganz_Y"][0], "Y", tmp_path)
        if _kette_urteil(pfad, achse, tmp_path) != _kette_frisch(pfad, achse):
            abweichungen.append(("frisch", name))
    assert not abweichungen, abweichungen[:5]


def test_a9_ein_frischer_prozess_nach_vielen_messungen_sagt_dasselbe(bestand_r2):
    """Erst messen (alle Szenen, mehrfach), DANN frische Prozesse: kein Erbe über Prozessgrenzen.

    Der Bezugswert aus der Vorrichtung entstand vor diesen Messungen; ein Kindprozess, der die
    zuletzt im Elternprozess gemessene Box erbt (G5, über eine Datei oder die Umgebung), gibt
    jetzt ein anderes Urteil. Ausserdem absolut: jedes Modell ohne Mass meldet sich.
    """
    szenen, frisch = bestand_r2
    for _ in range(3):
        for _name, pfad, achse, _ in szenen:
            _urteil(pfad, achse)
    abweichungen = []
    for name, pfad, achse, soll_meldung in szenen:
        nachher = _urteil_frisch(pfad, achse)
        if nachher != frisch[name]:
            abweichungen.append((name, "anders als vorher"))
        if soll_meldung and "szenenbox: GlbError" not in nachher:
            abweichungen.append((name, "keine Meldung"))
    assert not abweichungen, abweichungen[:5]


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


# --------------------------------------------------------------------------------------
# (b) Runde 2: Bäume statt flacher Listen, geteilte Meshes, Instanzen, jeder kaputte Wert
# --------------------------------------------------------------------------------------
#
# G-A1231 R1: der erste Erzeuger baute nur flache Modelle mit 2 bis 7 Knoten und kannte nur
# fehlende oder gekürzte Listen. Sabotagen, die erst ab 8 Knoten, nur bei Kindknoten, nur bei
# Instanzen oder nur bei ``max == []`` wirken, blieben grün (G2, G3, G6, G7). Dieser Erzeuger
# baut Bäume mit 2 bis 40 Knoten, Transformationen (Verschiebung, Drehung, Skalierung, Matrix),
# geteilte Meshes und ``EXT_mesh_gpu_instancing``, und er beschädigt jedes Mass auf jede Art,
# die im JSON stehen kann. Die wahre Box eines vollständigen Modells rechnet er selbst, mit
# eigener Matrixrechnung (spaltenweise wie glTF), nicht mit ``glbbox``.

ANZAHL_BAEUME = 240
SAMEN_BAUM = 2026121902

#: Wie ein Mass kaputt geht. «seite» ist min oder max, «achse» eine Stelle der Liste.
DEFEKTE_R2 = ("ohne_beide", "ohne_min", "ohne_max", "leer_min", "leer_max", "kurz", "lang",
              "null_liste", "null_achse", "nan", "plus_inf", "minus_inf", "text", "zahltext",
              "bool", "riesig", "min_ueber_max", "typ", "typ_liste", "typ_objekt")

#: Worauf der Defekt trifft: ein POSITION-Accessor, ein Accessor einer Instanz, ein Primitiv
#: ohne POSITION.
ZIELE_R2 = ("position", "instanz", "ohne_position")


def _mal4(a, b):
    """Zwei 4×4-Matrizen, spaltenweise als 16 Zahlen (wie glTF), multipliziert."""
    return [sum(a[k * 4 + r] * b[c * 4 + k] for k in range(4)) for c in range(4) for r in range(4)]


def _trs_spalten(t, q, s):
    x, y, z, w = q
    zeilen = [[w * w + x * x - y * y - z * z, 2 * (x * y - w * z), 2 * (x * z + w * y)],
              [2 * (x * y + w * z), w * w - x * x + y * y - z * z, 2 * (y * z - w * x)],
              [2 * (x * z - w * y), 2 * (y * z + w * x), w * w - x * x - y * y + z * z]]
    m = [0.0] * 16
    for r in range(3):
        for c in range(3):
            m[c * 4 + r] = zeilen[r][c] * s[c]
        m[12 + r] = t[r]
    m[15] = 1.0
    return m


def _knoten_spalten(n):
    if "matrix" in n:
        return list(n["matrix"])
    return _trs_spalten(n.get("translation", (0.0, 0.0, 0.0)), n.get("rotation", (0.0, 0.0, 0.0, 1.0)),
                        n.get("scale", (1.0, 1.0, 1.0)))


def _punkt(m, p):
    return [m[r] * p[0] + m[4 + r] * p[1] + m[8 + r] * p[2] + m[12 + r] for r in range(3)]


def _ecken(lo, hi):
    return [(a, b, c) for a in (lo[0], hi[0]) for b in (lo[1], hi[1]) for c in (lo[2], hi[2])]


def _einhuellen(punkte):
    return ([min(p[i] for p in punkte) for i in range(3)], [max(p[i] for p in punkte) for i in range(3)])


def _einheitsquaternion(rng):
    q = [rng.gauss(0, 1) for _ in range(4)]
    laenge = sum(v * v for v in q) ** 0.5
    return [v / laenge for v in q]


def _transform(rng):
    art = rng.choice(("keine", "verschiebung", "trs", "trs", "matrix"))
    t = [rng.uniform(-20, 20) for _ in range(3)]
    q = _einheitsquaternion(rng)
    s = [rng.uniform(0.5, 2.0) for _ in range(3)]
    if art == "keine":
        return {}
    if art == "verschiebung":
        return {"translation": t}
    if art == "trs":
        return {"translation": t, "rotation": q, "scale": s}
    return {"matrix": _trs_spalten(t, q, s)}


def _prim_boxen(js, prim, gewichte=None):
    """Die Box eines Primitivs, wie A1237 sie verlangt (ersetzt die Einzelziel-Regel aus
    A1235 R2): die Basis plus die gewichtete SUMME der Morph-Ziele. Der Erzeuger setzt feste
    Gewichte (``mesh.weights``, keine Animation); je Ziel und Achse traegt ``w · [min, max]``
    bei, bei negativem ``w`` mit vertauschten Enden. Ohne ``weights`` gilt 0 (glTF-Vorgabe).
    Eigene Rechnung, nicht ``glbbox._intervall_mal``."""
    basis = js["accessors"][prim["attributes"]["POSITION"]]
    lo, hi = list(basis["min"]), list(basis["max"])
    ziele = prim.get("targets", [])
    gew = gewichte if gewichte is not None else [0.0] * len(ziele)
    for w, ziel in zip(gew, ziele):
        d = js["accessors"][ziel["POSITION"]]
        for i in range(3):
            a, b = w * d["min"][i], w * d["max"][i]
            lo[i] += a if a < b else b
            hi[i] += b if a < b else a
    return [(lo, hi)]


def _morph_ziele_dazu(js, samen):
    """Haengt an etwa jedes dritte Mesh ein bis zwei Morph-Ziele (eigener Zufallsstrom).

    Die Verschiebung eines Ziels hat min und max wie jeder POSITION-Accessor; ``weights``
    steht am Mesh, seit A1237 auch ueber 1 und unter 0, und zaehlt als Summe (A1237).
    Returns die Zahl der Ziele."""
    rng = random.Random(f"morph-{samen}")
    anzahl = 0
    for mesh in js["meshes"]:
        if rng.random() >= 0.35:
            continue
        prim = rng.choice(mesh["primitives"])
        prim["targets"] = []
        for _ in range(rng.randint(1, 2)):
            lo = [rng.uniform(-8, 2) for _ in range(3)]
            js["accessors"].append({"componentType": 5126, "count": 3, "type": "VEC3",
                                    "min": lo, "max": [v + rng.uniform(0, 40) for v in lo]})
            prim["targets"].append({"POSITION": len(js["accessors"]) - 1})
            anzahl += 1
        mesh["weights"] = [rng.choice((0.0, 0.5, 1.0, 2.0, -1.5)) for _ in prim["targets"]]
    return anzahl


def _baummodell(rng, tmp, nummer, *, beschaedigt, einzeln=None):
    """Ein Baum aus 2 bis 40 Knoten. Returns ``(pfad, wahr, beschaedigte_knoten, info)``.

    ``wahr`` ist bei einem vollständigen Modell ``(lo, hi, genau)`` in glTF-Koordinaten:
    ``genau`` heisst, ``glbbox`` muss genau diese Box liefern (die Hülle der lokalen Box jedes
    Knotens, in die Welt gerechnet); sonst (Instanzen mit Drehung oder Skalierung) darf die
    gemessene Box nur grösser sein, nie kleiner.

    ``einzeln`` (A1235) ist ``(defekt, i)``: dann trägt jedes Mesh mindestens zwei Primitive,
    und das Modell bekommt **genau diesen einen** Defekt, bei ungeradem ``i`` am letzten
    Primitiv seines Meshes (die übrigen Primitive tragen ein gutes Mass und dürfen die Lücke
    nicht verdecken), bei ``i % 6 == 5`` an einer Instanz, wenn es eine gibt.
    """
    n_knoten = rng.randint(2, 40)
    n_meshes = rng.randint(1, max(1, (2 * n_knoten) // 3))
    js, rest = _json_der_glb(_erzeuger().baue_glb(_zufallsquader(rng, n_meshes)))
    for mesh in js["meshes"]:                          # 0 bis 2 weitere Primitive mit eigenem Mass
        for _ in range(rng.randint(1, 2) if einzeln else rng.randint(0, 2)):
            kopie = copy.deepcopy(mesh["primitives"][0])
            acc = copy.deepcopy(js["accessors"][kopie["attributes"]["POSITION"]])
            lo = [rng.uniform(-10, 10) for _ in range(3)]
            acc["min"], acc["max"] = lo, [v + rng.uniform(0.2, 8) for v in lo]
            js["accessors"].append(acc)
            kopie["attributes"]["POSITION"] = len(js["accessors"]) - 1
            mesh["primitives"].append(kopie)
    knoten, eltern = [], []
    for k in range(n_knoten):
        n = {"name": f"B{nummer}_{k}", **_transform(rng)}
        if rng.random() < 0.75 or k == n_knoten - 1:
            n["mesh"] = rng.randrange(n_meshes)
        knoten.append(n)
        eltern.append(rng.randrange(k) if k and rng.random() < 0.7 else None)
    for k, e in enumerate(eltern):
        if e is not None:
            knoten[e].setdefault("children", []).append(k)
    instanz_acc = {}                                   # Knoten → [Accessor-Nummern]
    genau = True
    instanzen_echt = {}
    for k, n in enumerate(knoten):
        if "mesh" in n and rng.random() < 0.2:
            lagen = [([rng.uniform(-6, 6) for _ in range(3)], _einheitsquaternion(rng),
                      [rng.uniform(0.5, 1.5) for _ in range(3)]) for _ in range(rng.randint(1, 4))]
            attribute = {}
            for name, stelle, typ in (("TRANSLATION", 0, "VEC3"), ("ROTATION", 1, "VEC4"), ("SCALE", 2, "VEC3")):
                if name != "TRANSLATION" and rng.random() < 0.6:
                    continue
                werte = [l[stelle] for l in lagen]
                js["accessors"].append({"componentType": 5126, "count": len(lagen), "type": typ,
                                        "min": [min(v[i] for v in werte) for i in range(len(werte[0]))],
                                        "max": [max(v[i] for v in werte) for i in range(len(werte[0]))]})
                attribute[name] = len(js["accessors"]) - 1
            n["extensions"] = {glbbox.EXT_INSTANZEN: {"attributes": attribute}}
            instanz_acc[k] = list(attribute.values())
            genau = genau and set(attribute) == {"TRANSLATION"}
            instanzen_echt[k] = [(l[0], l[1] if "ROTATION" in attribute else [0.0, 0.0, 0.0, 1.0],
                                  l[2] if "SCALE" in attribute else [1.0, 1.0, 1.0]) for l in lagen]
    if instanz_acc:
        js["extensionsUsed"] = [glbbox.EXT_INSTANZEN]
    morph = _morph_ziele_dazu(js, f"{SAMEN_BAUM}-{nummer}")
    js["nodes"] = knoten
    js["scenes"] = [{"nodes": [k for k, e in enumerate(eltern) if e is None]}]
    js["scene"] = 0

    # Die wahre Box (eigene Rechnung) und welche Knoten an welchem Accessor hängen.
    welt = {}
    for k in range(n_knoten):
        kette_k, e = [k], eltern[k]
        while e is not None:
            kette_k.append(e)
            e = eltern[e]
        m = [1.0, 0, 0, 0, 0, 1.0, 0, 0, 0, 0, 1.0, 0, 0, 0, 0, 1.0]
        for j in reversed(kette_k):
            m = _mal4(m, _knoten_spalten(knoten[j]))
        welt[k] = m
    lokal, echt = [], []
    nutzer = {}                                       # Accessor → Knoten
    for k, n in enumerate(knoten):
        if "mesh" not in n:
            continue
        prims = js["meshes"][n["mesh"]]["primitives"]
        for p in prims:
            nutzer.setdefault(("position", p["attributes"]["POSITION"]), set()).add(k)
            nutzer.setdefault(("prim", id(p)), set()).add(k)
        # Seit A1237: je Primitiv die Basis plus die gewichtete Summe der Morph-Ziele.
        gew = js["meshes"][n["mesh"]].get("weights")
        ecken_echt = [e for p in prims for mn, mx in _prim_boxen(js, p, gew) for e in _ecken(mn, mx)]
        lo, hi = _einhuellen(ecken_echt)
        if k in instanzen_echt:
            for a in instanz_acc[k]:
                nutzer.setdefault(("instanz", a), set()).add(k)
            lagen = instanzen_echt[k]
            ecken_echt = [_punkt(_trs_spalten(t, q, s), e) for t, q, s in lagen for e in ecken_echt]
            tmin = [min(t[i] for t, _q, _s in lagen) for i in range(3)]
            tmax = [max(t[i] for t, _q, _s in lagen) for i in range(3)]
            lo, hi = [lo[i] + tmin[i] for i in range(3)], [hi[i] + tmax[i] for i in range(3)]
        lokal += [_punkt(welt[k], e) for e in _ecken(lo, hi)]
        echt += [_punkt(welt[k], e) for e in ecken_echt]
    info = {"knoten": n_knoten, "meshes": n_meshes, "instanzen": len(instanz_acc), "morph": morph,
            "tiefe": _tiefe(eltern),
            "geteilt": n_meshes < sum(1 for n in knoten if "mesh" in n), "defekte": [],
            "teilmenge_im_knoten": False}
    wahr = (_einhuellen(lokal), _einhuellen(echt), genau)

    beschaedigte = set()
    if einzeln:
        beschaedigte = _ein_defekt(rng, js, nutzer, einzeln, info)
    elif beschaedigt:
        ziele = [z for z in nutzer if z[0] in ("position", "instanz")]
        prim_ziele = [z for z in nutzer if z[0] == "prim"]
        prim_nach_id = {id(p): p for m in js["meshes"] for p in m["primitives"]}
        getroffen = set()                              # jeder Accessor höchstens einmal beschädigt
        for _ in range(rng.randint(1, 5)):
            art = rng.choice(ZIELE_R2)
            if art == "ohne_position":
                z = rng.choice(prim_ziele)
                p = prim_nach_id[z[1]]
                if "POSITION" in p["attributes"]:
                    p["attributes"]["POSITION_ALT"] = p["attributes"].pop("POSITION")
                info["defekte"].append(("ohne_position", "ohne_position"))
            else:
                passend = [z for z in ziele if z[0] == art and z not in getroffen] \
                    or [z for z in ziele if z not in getroffen]
                if not passend:
                    continue
                z = rng.choice(passend)
                getroffen.add(z)
                defekt = rng.choice(DEFEKTE_R2)
                _zerstoere_r2(rng, js["accessors"][z[1]], defekt)
                info["defekte"].append((defekt, z[0]))
            beschaedigte |= nutzer[z]
        # Teilmenge im Knoten: ein beschädigter Knoten trägt daneben ein unversehrtes Primitiv.
        info["teilmenge_im_knoten"] = any(len(js["meshes"][knoten[k]["mesh"]]["primitives"]) > 1
                                          for k in beschaedigte)
    pfad = tmp / f"baum_{nummer}.glb"
    pfad.write_bytes(_glb_aus_json(js, rest))
    return pfad, wahr, {knoten[k]["name"] for k in beschaedigte}, info


def _ein_defekt(rng, js, nutzer, einzeln, info):
    """Genau ein Defekt in einem Mesh mit mehreren Primitiven (A1235, Rest B der G-A1231 R2)."""
    defekt, i = einzeln
    genutzt = sorted({m for m, mesh in enumerate(js["meshes"])
                      for p in mesh["primitives"] if ("prim", id(p)) in nutzer})
    m = rng.choice(genutzt)
    prims = js["meshes"][m]["primitives"]
    assert len(prims) >= 2
    p = prims[-1] if i % 2 else rng.choice(prims)
    instanzen = [z for z in nutzer if z[0] == "instanz"
                 and nutzer[z] & nutzer[("prim", id(prims[0]))]]
    if defekt == "ohne_position":
        p["attributes"]["POSITION_ALT"] = p["attributes"].pop("POSITION")
        ziel, getroffen = "ohne_position", nutzer[("prim", id(p))]
    elif i % 6 == 5 and instanzen:
        z = rng.choice(instanzen)
        _zerstoere_r2(rng, js["accessors"][z[1]], defekt)
        ziel, getroffen = "instanz", nutzer[z]
    else:
        stelle = p["attributes"]["POSITION"]
        assert sum(q["attributes"].get("POSITION") == stelle
                   for mesh in js["meshes"] for q in mesh["primitives"]) == 1
        _zerstoere_r2(rng, js["accessors"][stelle], defekt)
        ziel, getroffen = "position", nutzer[("prim", id(p))]
    info["defekte"] = [(defekt, ziel)]
    info["einzeln"] = {"primitive": len(prims), "letztes": p is prims[-1]}
    info["teilmenge_im_knoten"] = True
    return set(getroffen)


def _tiefe(eltern):
    tiefe = 0
    for k in range(len(eltern)):
        d, e = 1, eltern[k]
        while e is not None:
            d, e = d + 1, eltern[e]
        tiefe = max(tiefe, d)
    return tiefe


def _zerstoere_r2(rng, acc, defekt):
    seite = rng.choice(("min", "max"))
    n = len(acc[seite])
    achse = rng.randrange(n)
    if defekt == "ohne_beide":
        acc.pop("min"), acc.pop("max")
    elif defekt == "ohne_min":
        acc.pop("min")
    elif defekt == "ohne_max":
        acc.pop("max")
    elif defekt == "leer_min":
        acc["min"] = []
    elif defekt == "leer_max":
        acc["max"] = []
    elif defekt == "kurz":
        acc[seite] = acc[seite][: rng.randrange(1, n)]
    elif defekt == "lang":
        acc[seite] = acc[seite] + [acc[seite][0]]
    elif defekt == "null_liste":
        acc[seite] = None
    elif defekt == "null_achse":
        acc[seite][achse] = None
    elif defekt == "nan":
        acc[seite][achse] = float("nan")
    elif defekt == "plus_inf":
        acc[seite][achse] = float("inf")
    elif defekt == "minus_inf":
        acc[seite][achse] = float("-inf")
    elif defekt == "text":
        acc[seite][achse] = "Haus"
    elif defekt == "zahltext":
        acc[seite][achse] = str(acc[seite][achse])
    elif defekt == "bool":
        acc[seite][achse] = rng.choice((True, False))
    elif defekt == "riesig":
        acc[seite][achse] = 10 ** 400 * rng.choice((1, -1))
    elif defekt == "min_ueber_max":
        acc["min"][achse] = acc["max"][achse] + 1.0 + rng.random()
    elif defekt == "typ":
        acc["type"] = rng.choice(("VEC2", "SCALAR", "VEC4" if acc["type"] == "VEC3" else "VEC3", "MAT4"))
    elif defekt == "typ_liste":                       # A1235: nicht hashbar, frueher TypeError
        acc["type"] = [acc["type"]]
    elif defekt == "typ_objekt":
        acc["type"] = {acc["type"]: rng.randint(1, 4)}
    else:  # pragma: no cover
        raise AssertionError(defekt)


def _box_gleich(gemessen, erwartet, tol=1e-6):
    return gemessen is not None and all(
        abs(a - b) <= tol * max(1.0, abs(b)) for ea, eb in zip(gemessen, erwartet) for a, b in zip(ea, eb))


def _y_welt(lo, hi):
    return [[lo[0], -hi[2], lo[1]], [hi[0], -lo[2], hi[1]]]


def _baeume(tmp):
    """Die Folge (vollständig, beschädigt) je Nummer, mit festem Samen."""
    rng = random.Random(SAMEN_BAUM)
    for nummer in range(ANZAHL_BAEUME):
        gut = _baummodell(rng, tmp, f"g{nummer}", beschaedigt=False)
        schlecht = _baummodell(rng, tmp, f"d{nummer}", beschaedigt=True)
        yield nummer, gut, schlecht


def test_b2_baeume_vollstaendig_genau_beschaedigt_nie_eine_zahl(tmp_path):
    fehler = []
    for nummer, (gut, wahr, _l, _i), (pfad, _w, beschaedigte, info) in _baeume(tmp_path):
        # Die Vormessung: das vollständige Modell, gegen die eigene Rechnung.
        (lo, hi), (elo, ehi), genau = wahr
        for achse, erwartet in (("Z", [lo, hi]), ("Y", _y_welt(lo, hi))):
            try:
                box = glbbox.szenenbox(gut, up_axis=achse)
            except Exception as e:  # noqa: BLE001
                fehler.append((nummer, "vollstaendig", achse, type(e).__name__, str(e)[:200]))
                continue
            if genau and not _box_gleich(box, erwartet):
                fehler.append((nummer, "vollstaendig", achse, box, erwartet))
            echt = [elo, ehi] if achse == "Z" else _y_welt(elo, ehi)
            if box is None or any(box[0][i] > echt[0][i] + 1e-6 or box[1][i] < echt[1][i] - 1e-6
                                  for i in range(3)):
                fehler.append((nummer, "kleiner als wahr", achse, box, echt))
        bw = glbbox.bauwerksbox(gut, up_axis="Y")
        if not _box_gleich(bw["bbox_szene"], _y_welt(lo, hi)) and genau:
            fehler.append((nummer, "bauwerksbox vollstaendig", bw["bbox_szene"]))

        # Das beschädigte Modell: auf jedem Weg GlbError mit «min/max» und einem beschädigten Knoten.
        wege = [("szenenbox Y", lambda: glbbox.szenenbox(pfad, up_axis="Y")),
                ("szenenbox Z", lambda: glbbox.szenenbox(pfad, up_axis="Z")),
                ("bauwerksbox Y", lambda: glbbox.bauwerksbox(pfad, up_axis="Y")),
                ("bauwerksbox Z", lambda: glbbox.bauwerksbox(pfad, up_axis="Z"))]
        for weg, aufruf in wege:
            try:
                wert = aufruf()
            except glbbox.GlbError as e:
                text = str(e)
                if "min/max" not in text or not any(f"'{b}'" in text for b in beschaedigte):
                    fehler.append((nummer, weg, "Meldung ohne min/max oder ohne Knoten", text[:300]))
            except Exception as e:  # noqa: BLE001
                fehler.append((nummer, weg, "falsche Ausnahme", type(e).__name__, str(e)[:200], info["defekte"]))
            else:
                fehler.append((nummer, weg, "Zahl statt Meldung", str(wert)[:200], info["defekte"]))
        if nummer % 4 == 0:
            ergebnis = _durch_die_kette(pfad, "Y" if nummer % 8 == 0 else "Z", tmp_path)
            if ergebnis["status"] != kette.STATUS_ABGELEHNT or ergebnis["bbox"] is not None:
                fehler.append((nummer, "kette", ergebnis["status"], ergebnis["bbox"]))
    assert not fehler, f"{len(fehler)} Fälle: {fehler[:3]}"


def verteilung(tmp):
    """Was der Erzeuger wirklich erzeugt: für die Meldung und für die Abdeckungsprobe."""
    import collections
    z = collections.Counter()
    defekte = collections.Counter()
    knoten = collections.Counter()
    for _n, (_g, _w, _l, gi), (_p, _w2, beschaedigte, info) in _baeume(tmp):
        for i in (gi, info):
            knoten["2-7" if i["knoten"] <= 7 else "8-20" if i["knoten"] <= 20 else "21-40"] += 1
            z["mit_instanzen"] += i["instanzen"] > 0
            z["geteilte_meshes"] += i["geteilt"]
            z["tiefe_ab_3"] += i["tiefe"] >= 3
            z["max_knoten"] = max(z["max_knoten"], i["knoten"])
            z["min_knoten"] = min(z["min_knoten"] or 99, i["knoten"])
        z["beschaedigte_modelle"] += 1
        z["teilmenge_im_knoten"] += info["teilmenge_im_knoten"]
        z["beschaedigte_knoten_ab_2"] += len(beschaedigte) >= 2
        for defekt, ziel in info["defekte"]:
            defekte[defekt] += 1
            defekte["ziel:" + ziel] += 1
    return dict(z), dict(knoten), dict(defekte)


def test_b2_der_erzeuger_deckt_was_er_verspricht(tmp_path):
    z, knoten, defekte = verteilung(tmp_path)
    assert z["beschaedigte_modelle"] >= 200
    assert z["min_knoten"] == 2 and z["max_knoten"] >= 38, z
    assert knoten["8-20"] >= 80 and knoten["21-40"] >= 80, knoten
    assert z["mit_instanzen"] >= 100 and z["geteilte_meshes"] >= 200 and z["tiefe_ab_3"] >= 200, z
    assert z["teilmenge_im_knoten"] >= 50, z
    for defekt in DEFEKTE_R2:
        assert defekte.get(defekt, 0) >= 10, (defekt, defekte)
    assert defekte["ziel:instanz"] >= 50 and defekte["ziel:ohne_position"] >= 50, defekte


def test_b2_die_baeume_sind_stabil(tmp_path):
    def lauf(unter):
        unter.mkdir()
        return [schlecht[0].read_bytes() for _n, _g, schlecht in
                (next(_b) for _b in [iter(_baeume(unter))] for _ in range(20))]
    eins, zwei = lauf(tmp_path / "eins"), lauf(tmp_path / "zwei")
    assert eins == zwei and len(set(eins)) == 20


# --------------------------------------------------------------------------------------
# (b2, A1235) Jeder Defekt allein, in einem Mesh mit mehreren Primitiven
# --------------------------------------------------------------------------------------
# G-A1231 R2 §3: im gemischten Erzeuger kamen bool, nan, null_achse und zahltext nie als
# EINZIGER Defekt vor; ein zweiter Defekt im selben Modell verdeckte dann die Lücke (V2 bis V4
# überlebten). Hier trägt jedes Modell genau einen Defekt, jede Art mindestens zehnmal.

SAMEN_EINZEL = 2026121935
EINZEL_JE_DEFEKT = 12
DEFEKTE_EINZEL = DEFEKTE_R2 + ("ohne_position",)


def _einzelbaeume(tmp):
    rng = random.Random(SAMEN_EINZEL)
    for defekt in DEFEKTE_EINZEL:
        for i in range(EINZEL_JE_DEFEKT):
            yield _baummodell(rng, tmp, f"e_{defekt}_{i}", beschaedigt=False, einzeln=(defekt, i))


def _nie_eine_zahl(pfad, beschaedigte, info, nummer, tmp, mit_kette):
    fehler = []
    for weg, aufruf in (("szenenbox Y", lambda: glbbox.szenenbox(pfad, up_axis="Y")),
                        ("szenenbox Z", lambda: glbbox.szenenbox(pfad, up_axis="Z")),
                        ("bauwerksbox Y", lambda: glbbox.bauwerksbox(pfad, up_axis="Y")),
                        ("bauwerksbox Z", lambda: glbbox.bauwerksbox(pfad, up_axis="Z"))):
        try:
            wert = aufruf()
        except glbbox.GlbError as e:
            text = str(e)
            if "min/max" not in text or not any(f"'{b}'" in text for b in beschaedigte):
                fehler.append((nummer, weg, "Meldung ohne min/max oder ohne Knoten", text[:300]))
        except Exception as e:  # noqa: BLE001
            fehler.append((nummer, weg, "falsche Ausnahme", type(e).__name__, str(e)[:200], info["defekte"]))
        else:
            fehler.append((nummer, weg, "Zahl statt Meldung", str(wert)[:200], info["defekte"]))
    if mit_kette:
        ergebnis = _durch_die_kette(pfad, "Y", tmp)
        if ergebnis["status"] != kette.STATUS_ABGELEHNT or ergebnis["bbox"] is not None:
            fehler.append((nummer, "kette", ergebnis["status"], ergebnis["bbox"], info["defekte"]))
    return fehler


def test_b2_jeder_defekt_allein_in_mehreren_primitiven_nie_eine_zahl(tmp_path):
    fehler = []
    for nummer, (pfad, _w, beschaedigte, info) in enumerate(_einzelbaeume(tmp_path)):
        fehler += _nie_eine_zahl(pfad, beschaedigte, info, f"{nummer} {info['defekte']}",
                                 tmp_path, mit_kette=nummer % 3 == 0)
    assert not fehler, f"{len(fehler)} Fälle: {fehler[:3]}"


def test_b2_einzeln_der_erzeuger_deckt_jede_art_zehnmal_allein(tmp_path):
    import collections
    allein, am_letzten, ziele = collections.Counter(), collections.Counter(), collections.Counter()
    for pfad, _w, beschaedigte, info in _einzelbaeume(tmp_path):
        js, _rest = _json_der_glb(pfad.read_bytes())
        assert len(info["defekte"]) == 1 and beschaedigte, info
        defekt, ziel = info["defekte"][0]
        assert info["einzeln"]["primitive"] >= 2, info
        assert all(len(m["primitives"]) >= 2 for m in js["meshes"])
        allein[defekt] += 1
        am_letzten[defekt] += info["einzeln"]["letztes"]
        ziele[ziel] += 1
    for defekt in DEFEKTE_EINZEL:
        assert allein[defekt] >= 10, (defekt, allein)
        assert am_letzten[defekt] >= 6, (defekt, am_letzten)
    assert {"typ_liste", "typ_objekt"} <= set(allein)
    assert ziele["instanz"] >= 10 and ziele["position"] >= 150, ziele


def test_b2_einzeln_ohne_defekt_ist_dasselbe_modell_messbar(tmp_path):
    """Gegenprobe: derselbe Erzeuger mit mehreren Primitiven, ohne Defekt, misst eine Zahl.

    Sonst wäre «nie eine Zahl» oben auch dann grün, wenn schon das Mehr an Primitiven die
    Messung bräche."""
    rng = random.Random(SAMEN_EINZEL)
    for i in range(12):
        pfad, wahr, _b, _i = _baummodell(rng, tmp_path, f"heil_{i}", beschaedigt=False)
        (lo, hi), _echt, genau = wahr
        box = glbbox.szenenbox(pfad, up_axis="Z")
        assert box is not None
        if genau:
            assert _box_gleich(box, [lo, hi]), (i, box, [lo, hi])


# --------------------------------------------------------------------------------------
# (b3, A1235) type kein Text, zu tiefes JSON: GlbError, nie TypeError oder RecursionError
# --------------------------------------------------------------------------------------

TYP_KEIN_TEXT = (["VEC3"], {"VEC3": 3}, 3, None, True, [])


def _position_des_hauses(js):
    return _haus_primitive(js)[0]["attributes"]["POSITION"]


@pytest.mark.parametrize("wert", TYP_KEIN_TEXT, ids=[repr(w) for w in TYP_KEIN_TEXT])
def test_b3_typ_kein_text_ergibt_glberror(tmp_path, wert):
    def setze(js):
        js["accessors"][_position_des_hauses(js)]["type"] = wert
    pfad = _glb(SZENE_Y_OBEN, tmp_path, "typ.glb", setze)
    for achse in ("Y", "Z"):
        with pytest.raises(glbbox.GlbError):
            glbbox.szenenbox(pfad, up_axis=achse)
        with pytest.raises(glbbox.GlbError):
            glbbox.bauwerksbox(pfad, up_axis=achse)
        ergebnis = _durch_die_kette(pfad, achse, tmp_path)
        assert ergebnis["status"] == kette.STATUS_ABGELEHNT and ergebnis["bbox"] is None, (wert, achse)


@pytest.mark.parametrize("wert", TYP_KEIN_TEXT, ids=[repr(w) for w in TYP_KEIN_TEXT])
def test_b3_typ_kein_text_an_einer_instanz_ergibt_glberror(tmp_path, wert):
    def setze(js):
        haus = [n for n in js["nodes"] if n.get("name") == "Haus"][0]
        js["accessors"].append({"componentType": 5126, "count": 1, "type": wert,
                                "min": [0.0, 0.0, 0.0], "max": [1.0, 0.0, 0.0]})
        haus["extensions"] = {glbbox.EXT_INSTANZEN: {"attributes": {
            "TRANSLATION": len(js["accessors"]) - 1}}}
    pfad = _glb(SZENE_Y_OBEN, tmp_path, "instanz.glb", setze)
    with pytest.raises(glbbox.GlbError):
        glbbox.szenenbox(pfad, up_axis="Y")
    ergebnis = _durch_die_kette(pfad, "Y", tmp_path)
    assert ergebnis["status"] == kette.STATUS_ABGELEHNT and ergebnis["bbox"] is None


def _glb_roh(js_bytes: bytes) -> bytes:
    js_bytes += b" " * (-len(js_bytes) % 4)
    return (struct.pack("<4sII", b"glTF", 2, 12 + 8 + len(js_bytes))
            + struct.pack("<II", len(js_bytes), 0x4E4F534A) + js_bytes)


@pytest.mark.parametrize("tiefe", (100_000, 200_000))
@pytest.mark.parametrize("form", ("liste", "objekt"))
@pytest.mark.parametrize("endung", (".glb", ".gltf"))
def test_b3_zu_tiefes_json_ergibt_glberror(tmp_path, tiefe, form, endung):
    innen = ("[" * tiefe + "]" * tiefe) if form == "liste" else ('{"a":' * tiefe + "1" + "}" * tiefe)
    roh = ('{"asset": {"version": "2.0"}, "nodes": ' + innen + "}").encode("utf-8")
    pfad = tmp_path / f"tief{endung}"
    pfad.write_bytes(_glb_roh(roh) if endung == ".glb" else roh)
    with pytest.raises(glbbox.GlbError):
        glbbox.lies_gltf_json(pfad)
    with pytest.raises(glbbox.GlbError):
        glbbox.szenenbox(pfad, up_axis="Y")
    ergebnis = _durch_die_kette(pfad, "Y", tmp_path)
    assert ergebnis["status"] == kette.STATUS_ABGELEHNT and ergebnis["bbox"] is None


def test_b3_eine_gltf_wird_ueber_denselben_griff_gelesen_wie_eine_glb(tmp_path):
    """A1235 liest .gltf und .glb an derselben Stelle; die .gltf misst dasselbe wie die .glb."""
    glb = _glb(SZENE_Y_OBEN, tmp_path, "haus.glb")
    js, _rest = _json_der_glb(glb.read_bytes())
    gltf = tmp_path / "haus.gltf"
    gltf.write_text(json.dumps(js), encoding="utf-8")
    assert glbbox.lies_gltf_json(gltf) == js
    assert glbbox.szenenbox(gltf, up_axis="Y") == glbbox.szenenbox(glb, up_axis="Y")
    with pytest.raises(glbbox.GlbError):
        glbbox.lies_gltf_json(tmp_path / "fehlt.gltf")
    with pytest.raises(glbbox.GlbError):
        glbbox.lies_gltf_json(tmp_path)                     # ein Ordner ist keine Datei


# --------------------------------------------------------------------------------------
# (b3) Kaputte Form der Datei: kein Knoten, kein Primitiv, keine Instanz still übergangen
# --------------------------------------------------------------------------------------

def _gruppe_mit_haus(js):
    haus = next(i for i, n in enumerate(js["nodes"]) if n.get("name") == "Haus")
    js["nodes"].append({"name": "Gruppe", "children": [haus], "translation": [1.0, 0.0, 0.0]})
    js["scenes"][0]["nodes"] = [i for i in js["scenes"][0]["nodes"] if i != haus] + [len(js["nodes"]) - 1]
    return haus, len(js["nodes"]) - 1


def _form(name):
    def bearbeite(js):
        haus, gruppe = _gruppe_mit_haus(js)
        g = js["nodes"][gruppe]
        h = js["nodes"][haus]
        if name == "kind_ins_leere":
            g["children"].append(99)
        elif name == "kind_ist_true":
            g["children"].append(True)
        elif name == "kind_ist_text":
            g["children"].append("0")
        elif name == "zyklus":
            h["children"] = [gruppe]
        elif name == "knoten_zweimal":
            js["scenes"][0]["nodes"].append(haus)
        elif name == "szene_ins_leere":
            js["scene"] = 5
        elif name == "szene_ist_text":
            js["scene"] = "0"
        elif name == "matrix_15":
            g.pop("translation")
            g["matrix"] = [1.0, 0, 0, 0, 0, 1.0, 0, 0, 0, 0, 1.0, 0, 0, 0, 0]
        elif name == "matrix_null":
            g.pop("translation")
            g["matrix"] = None
        elif name == "verschiebung_null":
            g["translation"] = [None, 0.0, 0.0]
        elif name == "verschiebung_nan":
            g["translation"] = [float("nan"), 0.0, 0.0]
        elif name == "drehung_text":
            g["rotation"] = ["0", "0", "0", "1"]
        elif name == "skalierung_inf":
            g["scale"] = [1.0, float("inf"), 1.0]
        elif name == "ueberlauf":
            g["translation"] = [1e308, 0.0, 0.0]
            g["scale"] = [1e308, 1e308, 1e308]
        elif name == "mesh_ist_true":
            h["mesh"] = True
        elif name == "mesh_ins_leere":
            h["mesh"] = 99
        elif name == "mesh_ohne_primitive":
            js["meshes"][h["mesh"]]["primitives"] = []
        elif name == "primitive_null":
            js["meshes"][h["mesh"]]["primitives"] = None
        elif name == "attribute_null":
            js["meshes"][h["mesh"]]["primitives"][0]["attributes"] = None
        elif name == "erweiterungen_liste":
            h["extensions"] = []
        elif name == "instanz_ohne_attribute":
            h["extensions"] = {glbbox.EXT_INSTANZEN: {}}
        elif name == "instanz_leere_attribute":
            h["extensions"] = {glbbox.EXT_INSTANZEN: {"attributes": {}}}
        elif name == "instanz_null":
            h["extensions"] = {glbbox.EXT_INSTANZEN: None}
        elif name == "instanz_verweis_ins_leere":
            h["extensions"] = {glbbox.EXT_INSTANZEN: {"attributes": {"TRANSLATION": 999}}}
        elif name == "kinder_kein_array":
            g["children"] = haus
        elif name == "knoten_kein_objekt":
            js["nodes"].append(["Haus"])
            g["children"].append(len(js["nodes"]) - 1)
        else:  # pragma: no cover
            raise AssertionError(name)
    return bearbeite


FORMEN = ("kind_ins_leere", "kind_ist_true", "kind_ist_text", "zyklus", "knoten_zweimal",
          "szene_ins_leere", "szene_ist_text", "matrix_15", "matrix_null", "verschiebung_null",
          "verschiebung_nan", "drehung_text", "skalierung_inf", "ueberlauf", "mesh_ist_true",
          "mesh_ins_leere", "mesh_ohne_primitive", "primitive_null", "attribute_null",
          "erweiterungen_liste", "instanz_ohne_attribute", "instanz_leere_attribute", "instanz_null",
          "instanz_verweis_ins_leere", "kinder_kein_array", "knoten_kein_objekt")


@pytest.mark.parametrize("form", FORMEN)
def test_b3_kaputte_form_ergibt_glberror_nie_eine_zahl(tmp_path, form):
    pfad = _glb(SZENE_Y_OBEN, tmp_path, f"{form}.glb", _form(form))
    for weg, aufruf in (("szenenbox Y", lambda: glbbox.szenenbox(pfad, up_axis="Y")),
                        ("szenenbox Z", lambda: glbbox.szenenbox(pfad, up_axis="Z")),
                        ("bauwerksbox Y", lambda: glbbox.bauwerksbox(pfad, up_axis="Y")),
                        ("bauwerksbox Z", lambda: glbbox.bauwerksbox(pfad, up_axis="Z"))):
        with pytest.raises(glbbox.GlbError):
            aufruf()
    for achse in ("Y", "Z"):
        ergebnis = _durch_die_kette(pfad, achse, tmp_path)
        assert ergebnis["status"] == kette.STATUS_ABGELEHNT and ergebnis["bbox"] is None, (form, achse)


def test_b3_dieselbe_gruppe_ohne_fehler_misst_genau(tmp_path):
    """Gegenprobe zu (b3): die Gruppe selbst ist zulässig, das Haus wird verschoben mitgemessen."""
    def nur_gruppe(js):
        _gruppe_mit_haus(js)
    box = glbbox.szenenbox(_glb(SZENE_Y_OBEN, tmp_path, "gruppe.glb", nur_gruppe), up_axis="Y")
    ohne = glbbox.szenenbox(_glb(SZENE_Y_OBEN, tmp_path, "ohne.glb"), up_axis="Y")
    assert box is not None and ohne is not None
    assert _hoehe(box) == pytest.approx(_hoehe(ohne))


def test_b3_der_json_kopf_ist_kein_objekt(tmp_path):
    for inhalt in ("[]", "null", "12", '"glTF"'):
        pfad = tmp_path / "liste.glb"
        pfad.write_bytes(_glb_aus_json(json.loads(inhalt), b""))
        with pytest.raises(glbbox.GlbError):
            glbbox.szenenbox(pfad, up_axis="Y")
        ergebnis = _durch_die_kette(pfad, "Y", tmp_path)
        assert ergebnis["status"] == kette.STATUS_ABGELEHNT and ergebnis["bbox"] is None


# --------------------------------------------------------------------------------------
# (b4, A1235 R2) M1 Ueberlauf und M2 Morph-Ziele (G-A1235 R1, funde.py)
# --------------------------------------------------------------------------------------
# M1: Ein sehr grosses Mass an einem Mesh mit Instanzen warf OverflowError (``** 2``), und die
#     Kette stuerzte. Jeder Ueberlauf und jeder nicht endliche Zwischenwert ist GlbError.
# M2: Ein Morph-Ziel verschiebt die Punkte. Seit A1237 (ersetzt den Entscheid 2 aus A1235 R2)
#     als gewichtete Summe: Basis plus Σ Gewicht mal Ziel, die Gewichte aus Knoten, Mesh und
#     Animation (Einzelheiten in test_a1237_morph_summe.py).
#     Fehlt einem POSITION-Ziel min oder max (glTF verlangt beides), ist das GlbError.

def _vec3(mn, mx):
    return {"type": "VEC3", "min": list(mn), "max": list(mx), "componentType": 5126, "count": 3}


def _vec4(mn, mx):
    return {**_vec3(mn, mx), "type": "VEC4"}


def _modell(nodes, accs, meshes, szene=(0,)):
    return {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": list(szene)}],
            "nodes": nodes, "accessors": accs, "meshes": meshes}


def _schreibe_modell(tmp, name, js):
    pfad = tmp / f"{name}.glb"
    pfad.write_bytes(_glb_roh(json.dumps(js).encode("utf-8")))
    return pfad


def _wege(pfad):
    return (("szenenbox Y", lambda: glbbox.szenenbox(pfad, up_axis="Y")),
            ("szenenbox Z", lambda: glbbox.szenenbox(pfad, up_axis="Z")),
            ("bauwerksbox Y", lambda: glbbox.bauwerksbox(pfad, up_axis="Y")))


def _nur_glberror(pfad, tmp):
    """Jeder Weg ergibt GlbError (nie eine andere Ausnahme, nie eine Zahl); die Kette lehnt ab."""
    for _weg, aufruf in _wege(pfad):
        with pytest.raises(glbbox.GlbError):
            aufruf()
    ergebnis = _durch_die_kette(pfad, "Y", tmp)
    assert ergebnis["status"] == kette.STATUS_ABGELEHNT and ergebnis["bbox"] is None


def _instanz_knoten(attribut, **mehr):
    return {"name": "Stein", "mesh": 0,
            "extensions": {glbbox.EXT_INSTANZEN: {"attributes": attribut}}, **mehr}


_EIN_MESH = [{"primitives": [{"attributes": {"POSITION": 0}}]}]

M1_FAELLE = {
    # POSITION max 1e200: das Quadrat laeuft ueber (Python wirft OverflowError, kein inf)
    "rotation_1e200": lambda: _modell(
        [_instanz_knoten({"ROTATION": 1})],
        [_vec3([0, 0, 0], [1e200, 1, 1]), _vec4([0, 0, 0, -1], [0, 0, 0, 1])], _EIN_MESH),
    # SCALE max 2, POSITION 1e160: dasselbe Quadrat, eine andere Eintrittsstelle
    "scale_1e160": lambda: _modell(
        [_instanz_knoten({"SCALE": 1})],
        [_vec3([0, 0, 0], [1e160, 1, 1]), _vec3([1, 1, 1], [2, 2, 2])], _EIN_MESH),
    # Radius selbst endlich, mal der groessten Skalierung nicht mehr
    "radius_mal_scale": lambda: _modell(
        [_instanz_knoten({"SCALE": 1})],
        [_vec3([0, 0, 0], [1e200, 1, 1]), _vec3([1, 1, 1], [1e200, 1e200, 1e200])], _EIN_MESH),
    # Summe aus Mass und Verschiebung laeuft ueber (1,7e308 + 1,7e308)
    "verschiebung_summe": lambda: _modell(
        [_instanz_knoten({"TRANSLATION": 1})],
        [_vec3([0, 0, 0], [1.7e308, 1, 1]), _vec3([0, 0, 0], [1.7e308, 1, 1])], _EIN_MESH),
    # Elternskalierung mal Kindskalierung laeuft ueber, ohne Instanzen
    "eltern_mal_kind": lambda: _modell(
        [{"name": "Eltern", "scale": [1e200, 1e200, 1e200], "children": [1]},
         {"name": "Kind", "mesh": 0, "scale": [1e200, 1e200, 1e200]}],
        [_vec3([0, 0, 0], [1, 1, 1])], _EIN_MESH),
    # Drehung mit riesigen Quaternionswerten: x*y laeuft ueber
    "quaternion_1e200": lambda: _modell(
        [{"name": "Dreh", "mesh": 0, "rotation": [1e200, 1e200, 0.0, 0.0]}],
        [_vec3([0, 0, 0], [1, 1, 1])], _EIN_MESH),
}


@pytest.mark.parametrize("fall", sorted(M1_FAELLE))
def test_b4_m1_ueberlauf_ergibt_glberror_nie_overflowerror(tmp_path, fall):
    pfad = _schreibe_modell(tmp_path, fall, M1_FAELLE[fall]())
    _nur_glberror(pfad, tmp_path)


def test_b4_m1_gegenprobe_grosse_endliche_werte_bleiben_messbar(tmp_path):
    """Nicht jedes grosse Mass ist ein Fehler: 1e100 an Drehung und Skalierung ist endlich."""
    js = _modell([_instanz_knoten({"ROTATION": 1, "SCALE": 2})],
                 [_vec3([0, 0, 0], [1e100, 1, 1]), _vec4([0, 0, 0, -1], [0, 0, 0, 1]),
                  _vec3([1, 1, 1], [2, 2, 2])], _EIN_MESH)
    pfad = _schreibe_modell(tmp_path, "gross_endlich", js)
    box = glbbox.szenenbox(pfad, up_axis="Z")
    assert box is not None and box[1][0] >= 1e100
    assert all(math.isfinite(v) for ecke in box for v in ecke)
    assert _durch_die_kette(pfad, "Y", tmp_path)["bbox"] is not None


def _morph_modell(ziele, *, weights=None, instanz=False, basis_max=(1, 2, 3)):
    """Ein Mesh, ein Primitiv, Basis [0,0,0] bis ``basis_max``; ``ziele`` ist eine Liste von
    ``(min, max)`` der Verschiebung oder ein fertiger Eintrag fuer ``targets``."""
    accs = [_vec3([0, 0, 0], basis_max)]
    targets = []
    for z in ziele:
        if isinstance(z, dict):
            targets.append(z)
            continue
        accs.append(_vec3(*z))
        targets.append({"POSITION": len(accs) - 1})
    mesh = {"primitives": [{"attributes": {"POSITION": 0}, "targets": targets}]}
    if weights is not None:
        mesh["weights"] = weights
    knoten = {"name": "Haus", "mesh": 0}
    if instanz:
        accs.append(_vec4([0, 0, 0, -1], [0, 0, 0, 1]))
        knoten = _instanz_knoten({"ROTATION": len(accs) - 1})
    return _modell([knoten], accs, [mesh])


def test_b4_m2_ein_morph_ziel_vergroessert_die_box(tmp_path):
    pfad = _schreibe_modell(tmp_path, "morph", _morph_modell([([0, 0, 0], [0, 100, 0])], weights=[1.0]))
    assert glbbox.szenenbox(pfad, up_axis="Z") == [[0.0, 0.0, 0.0], [1.0, 102.0, 3.0]]
    assert glbbox.szenenbox(pfad, up_axis="Y")[1][2] == 102.0           # Welt-Z ist Datei-Y
    assert glbbox.bauwerksbox(pfad, up_axis="Y")["bbox_szene"][1][2] == 102.0
    assert _durch_die_kette(pfad, "Y", tmp_path)["bbox"][1][2] >= 102.0


def test_b4_m2_die_gewichte_zaehlen_als_summe(tmp_path):
    """Seit A1237 (ersetzt «die Gewichte zaehlen nicht» aus A1235 R2, Entscheid der Steuerung):
    das Gewicht skaliert die Verschiebung, auch ueber 1 und unter 0; ohne ``weights`` gilt 0."""
    erwartet = {0: [[0.0, 0.0, 0.0], [1.0, 2.0, 3.0]], 1: [[0.0, 0.0, 0.0], [1.0, 102.0, 3.0]],
                2: [[0.0, -300.0, 0.0], [1.0, 2.0, 3.0]], 3: [[0.0, 0.0, 0.0], [1.0, 5002.0, 3.0]],
                4: [[0.0, 0.0, 0.0], [1.0, 2.0, 3.0]]}
    for i, gew in enumerate(([0.0], [1.0], [-3.0], [50.0], None)):
        pfad = _schreibe_modell(tmp_path, f"gew{i}",
                                _morph_modell([([0, 0, 0], [0, 100, 0])], weights=gew))
        assert glbbox.szenenbox(pfad, up_axis="Z") == erwartet[i], gew


def test_b4_m2_negative_verschiebung_und_mehrere_ziele(tmp_path):
    pfad = _schreibe_modell(tmp_path, "mehrere", _morph_modell(
        [([0, 0, 0], [0, 100, 0]), ([0, -40, -5], [0, 0, 0]), ([0, 0, 0], [7, 0, 0])],
        weights=[1.0, 1.0, 1.0]))                                  # A1237: ohne weights gilt 0
    assert glbbox.szenenbox(pfad, up_axis="Z") == [[0.0, -40.0, -5.0], [8.0, 102.0, 3.0]]


def test_b4_m2_ein_ziel_ohne_position_aendert_nichts(tmp_path):
    ohne = _schreibe_modell(tmp_path, "ohne", _morph_modell([]))
    nur_normal = _schreibe_modell(tmp_path, "normal", _morph_modell([{"NORMAL": 0}]))
    assert glbbox.szenenbox(nur_normal, up_axis="Z") == glbbox.szenenbox(ohne, up_axis="Z")


def test_b4_m2_morph_an_einer_instanz_wird_mitgemessen(tmp_path):
    pfad = _schreibe_modell(tmp_path, "inst", _morph_modell([([0, 0, 0], [0, 100, 0])], weights=[1.0],
                                                             instanz=True))
    box = glbbox.szenenbox(pfad, up_axis="Z")
    assert box[1][1] >= 102.0 and box[0][1] <= -102.0            # Kugel um den Ursprung, nie kleiner


def _kaputt(aendere):
    js = _morph_modell([([0, 0, 0], [0, 100, 0])])
    aendere(js)
    return js


def _prim0(js):
    return js["meshes"][0]["primitives"][0]


M2_KAPUTT = {
    "ziel_ohne_min": lambda js: js["accessors"][1].pop("min"),
    "ziel_ohne_max": lambda js: js["accessors"][1].pop("max"),
    "ziel_ohne_beides": lambda js: (js["accessors"][1].pop("min"), js["accessors"][1].pop("max")),
    "ziel_max_nan": lambda js: js["accessors"][1].__setitem__("max", [0.0, float("nan"), 0.0]),
    "ziel_max_text": lambda js: js["accessors"][1].__setitem__("max", [0, "100", 0]),
    "ziel_typ_liste": lambda js: js["accessors"][1].__setitem__("type", ["VEC3"]),
    "ziel_typ_vec2": lambda js: js["accessors"][1].__setitem__("type", "VEC2"),
    "ziel_verweis_ins_leere": lambda js: _prim0(js)["targets"].__setitem__(0, {"POSITION": 99}),
    "ziel_verweis_true": lambda js: _prim0(js)["targets"].__setitem__(0, {"POSITION": True}),
    "ziel_kein_objekt": lambda js: _prim0(js)["targets"].__setitem__(0, 5),
    "targets_keine_liste": lambda js: _prim0(js).__setitem__("targets", {"POSITION": 1}),
    "targets_null": lambda js: _prim0(js).__setitem__("targets", None),
}


@pytest.mark.parametrize("fall", sorted(M2_KAPUTT))
def test_b4_m2_ein_kaputtes_morph_ziel_ergibt_glberror(tmp_path, fall):
    _nur_glberror(_schreibe_modell(tmp_path, fall, _kaputt(M2_KAPUTT[fall])), tmp_path)


def test_b4_m2_jeder_defekt_am_ziel_allein_neben_einem_guten_primitiv(tmp_path):
    """Jede der 20 Defektarten, am Ziel eines Primitivs neben einem zweiten, guten Primitiv."""
    rng = random.Random(2026121940)
    fehler = []
    for defekt in DEFEKTE_R2:
        for i in range(6):
            js = _morph_modell([([0, 0, 0], [0, 100, 0])])
            js["accessors"].append(_vec3([-2, -2, -2], [5, 5, 5]))
            js["meshes"][0]["primitives"].insert(0, {"attributes": {"POSITION": len(js["accessors"]) - 1}})
            _zerstoere_r2(rng, js["accessors"][1], defekt)
            pfad = _schreibe_modell(tmp_path, f"z_{defekt}_{i}", js)
            fehler += _nie_eine_zahl(pfad, {"Haus"}, {"defekte": [(defekt, "ziel")]},
                                     f"{defekt} {i}", tmp_path, mit_kette=i == 0)
    assert not fehler, f"{len(fehler)} Fälle: {fehler[:3]}"


def test_b4_der_erzeuger_baut_morph_ziele_und_rechnet_sie_mit(tmp_path):
    """Der Zufallsbaum traegt Morph-Ziele; seine wahre Box (eigene Rechnung) enthaelt sie, und
    ``test_b2_baeume_vollstaendig_genau_beschaedigt_nie_eine_zahl`` misst sie exakt nach."""
    mit, wirkt = 0, 0
    for _n, (gut, _wahr, _l, info), (_p, _w, _b, info2) in _baeume(tmp_path):
        mit += (info["morph"] > 0) + (info2["morph"] > 0)
        if info["morph"]:
            js, _rest = _json_der_glb(gut.read_bytes())
            for mesh in js["meshes"]:
                for p in mesh["primitives"]:
                    basis = js["accessors"][p["attributes"]["POSITION"]]
                    # Seit A1237 mit den Gewichten des Meshes; ein negatives Gewicht waechst nach unten.
                    wirkt += any(b[1][i] > basis["max"][i] + 1e-9 or b[0][i] < basis["min"][i] - 1e-9
                                 for b in _prim_boxen(js, p, mesh.get("weights")) for i in range(3))
    assert mit >= 150, mit
    assert wirkt >= 100, wirkt


# --- sehr grosse Werte im Zufallsbaum ---------------------------------------------------

ANZAHL_GROSS = 160
SAMEN_GROSS = 2026121951


def _gross_machen(rng, js):
    """Skaliert Masse und Knotenwerte auf 1e50 bis 1e308; manches laeuft dabei ueber."""
    for acc in js["accessors"]:
        if "min" in acc and rng.random() < 0.5:
            f = 10.0 ** rng.randint(50, 308)
            acc["min"] = [v * f for v in acc["min"]]
            acc["max"] = [v * f for v in acc["max"]]
    for n in js["nodes"]:
        if rng.random() < 0.3:
            f = 10.0 ** rng.randint(50, 308)
            if "matrix" in n:
                n["matrix"] = [v * f for v in n["matrix"]]
            elif "scale" in n:
                n["scale"] = [v * f for v in n["scale"]]
            elif "translation" in n:
                n["translation"] = [v * f for v in n["translation"]]
            else:
                n["scale"] = [f, f, f]
        if "rotation" in n and rng.random() < 0.1:
            n["rotation"] = [v * 1e200 for v in n["rotation"]]


def _grosse_baeume(tmp):
    rng = random.Random(SAMEN_GROSS)
    for nummer in range(ANZAHL_GROSS):
        pfad, _w, _b, info = _baummodell(rng, tmp, f"gross{nummer}", beschaedigt=False)
        js, rest = _json_der_glb(pfad.read_bytes())
        _gross_machen(rng, js)
        pfad.write_bytes(_glb_aus_json(js, rest))
        yield nummer, pfad, info


def test_b4_sehr_grosse_werte_ergeben_eine_endliche_zahl_oder_glberror(tmp_path):
    fehler, zahl, meldung = [], 0, 0
    for nummer, pfad, info in _grosse_baeume(tmp_path):
        for weg, aufruf in _wege(pfad):
            try:
                wert = aufruf()
            except glbbox.GlbError:
                meldung += 1
            except BaseException as e:  # noqa: BLE001 — jede fremde Ausnahme ist der Fund
                fehler.append((nummer, weg, type(e).__name__, str(e)[:120], info))
            else:
                zahl += 1
                box = wert["bbox_szene"] if isinstance(wert, dict) else wert
                if box is not None and not all(math.isfinite(v) for ecke in box for v in ecke):
                    fehler.append((nummer, weg, "Box nicht endlich", box))
        if nummer % 4 == 0:
            try:
                ergebnis = _durch_die_kette(pfad, "Y", tmp_path)
            except BaseException as e:  # noqa: BLE001
                fehler.append((nummer, "kette", type(e).__name__, str(e)[:120]))
            else:
                if ergebnis["status"] not in (kette.STATUS_OK, kette.STATUS_ABGELEHNT):
                    fehler.append((nummer, "kette", ergebnis["status"]))
    assert not fehler, f"{len(fehler)} Fälle: {fehler[:3]}"
    assert meldung >= 100 and zahl >= 40, (meldung, zahl)      # beide Ausgaenge kommen vor


M1_SAETZE = {"radius_mal_scale": "Radius ist nicht endlich",
             "rotation_1e200": "Radius ist nicht endlich", "scale_1e160": "Radius ist nicht endlich",
             "verschiebung_summe": "Instanz-Box nicht endlich"}


@pytest.mark.parametrize("fall", sorted(M1_SAETZE))
def test_b4_m1_die_meldung_nennt_die_stelle_der_rechnung(tmp_path, fall):
    """Die Pruefung sitzt an der Rechnung, nicht erst spaeter: die Meldung nennt sie."""
    pfad = _schreibe_modell(tmp_path, fall, M1_FAELLE[fall]())
    for glbbox_weg in (lambda: glbbox.szenenbox(pfad, up_axis="Y"),
                       lambda: glbbox.bauwerksbox(pfad, up_axis="Y")):
        with pytest.raises(glbbox.GlbError) as e:
            glbbox_weg()
        assert M1_SAETZE[fall] in str(e.value), str(e.value)[:300]
