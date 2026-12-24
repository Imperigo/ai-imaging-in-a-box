"""A1592 «Verlängertes Haus fällt auf»: Die Prüfung sagt nur noch «gut», wenn Form und Lage des Hauses stimmen.

Anlass: An 18 echten Bildern (Heim-PC, 23.12.2026) bestanden alle vier falschen Häuser mit 0,95 bis 0,97, und ein nach
unten verlängertes Haus bestand mit der Trennhilfe an jedem Standpunkt. Drei Stufen statt «bestanden»: gut, unsicher,
anderes Haus.

Gefahren werden die zwei echten Wege: ``kette.qa_ausfuehrer`` und ein ganzer Auftrag durch ``abholer.hole_einen``. Die
Bilder sind gerechnet (Quader mit Fenstern, eigene Farben für Cycles- und KI-Bild), ersetzt ist nur das Tiefenmodell; es
sieht ohne Fehler. Ob die Grenzen am echten Schätzer trennen, zeigen die Zahlen vom Gerät, die unten festgehalten sind.
"""
from __future__ import annotations

import json
import math
import random
import re
import shutil
from functools import lru_cache
from pathlib import Path

import pytest

from aiimaging import (abholer, arbeitsgang, bericht_pdf, bildlesen, bildschreiben, bruecke, haustreue, kette,
                       kosmo_szene, messboden, tiefenschaetzer, vorfuehrkette)
from aiimaging.graph import Knoten
from test_a1343_kopie import FLAECHE
from test_a1591_boden_ist_nicht_haus import Bank, mappe  # noqa: F401
from test_kettenlauf_26august import _auftragsordner, _kette

B, H = 360, 240
AUGEN = (1.7, 3.0, 4.5, 6.0, 8.0, 10.0, 12.0, 14.0)
HAUS = (((-6, -4, 0), (4, 4, 6)), ((4, -2, 0), (8, 3, 3)))
STREIFEN, UEBERALL = (-9, 9, -6, 6), (-300, 300, -300, 300)
WAND, BODEN, LEER = (165, 255, 38), (255, 38, 38), (0, 0, 0)
BILDER = {
    "richtig": HAUS,
    "nach unten verlängert": tuple(((a, b, -12), oben) for (a, b, _), oben in HAUS),
    "ein Geschoss höher und schmaler": (((-3, -4, 0), (1, 4, 11)),),
    "flache Halle": (((-14, -4, 0), (14, 4, 2.2)),),
    "verschoben": tuple(((a + 7, b, c), (d + 7, e, f)) for (a, b, c), (d, e, f) in HAUS),
    "gespiegelt": tuple(((-d, b, c), (-a, e, f)) for (a, b, c), (d, e, f) in HAUS),
    "leeres Grundstück": (),
}


def _kamera(auge_z):
    return {"auge": [0.0, -23.0, auge_z], "blick_auf": [0.0, 0.0, 3.0], "brennweite_mm": 40.0,
            "sensor_breite_mm": 36.0, "shift_y": 0.0, "gelaende_z": 0.0}


@lru_cache(maxsize=None)
def _strahlen(auge_z):
    return [messboden.sehstrahl(_kamera(auge_z), B, H, x, y) for y in range(H) for x in range(B)]


@lru_cache(maxsize=None)
def _szene(auge_z, koerper, boden):
    """Je Bildpunkt ``(Abstand zur Bildebene, was, Helligkeit)``. Ein verlängertes Haus steht VOR dem Boden."""
    auge, aus = _kamera(auge_z)["auge"], []
    for d, achse in _strahlen(auge_z):
        nah, treffer = math.inf, ("himmel", 1.0)
        for lo, hi in koerper:
            ein, weg, seite = 0.0, math.inf, 0
            for i in range(3):
                r = d[i] or 1e-15
                p, q = sorted(((lo[i] - auge[i]) / r, (hi[i] - auge[i]) / r))
                if p > ein:
                    ein, seite = p, i
                weg = min(weg, q)
            if ein <= weg and ein < nah:
                x, y, z = (auge[i] + ein * d[i] for i in range(3))
                offen = seite != 2 and .8 < z % 3 < 2.3 and .7 < (x if seite == 1 else y) % 2.5 < 1.9
                nah, treffer = ein, ("fenster" if offen else "wand", (.65, 1.0, .85)[seite])
        if boden and d[2] < 0:
            t = -auge[2] / d[2]
            px, py = auge[0] + t * d[0], auge[1] + t * d[1]
            if boden[0] <= px <= boden[1] and boden[2] <= py <= boden[3] and (
                    t < nah and not any(lo[2] < 0 for lo, _ in koerper) or treffer[0] == "himmel"):
                nah, treffer = t, ("boden", 1.0)
        aus.append((nah * sum(a * b for a, b in zip(d, achse)), *treffer))
    return tuple(aus)


FARBEN = {"cycles": {"himmel": (190, 200, 215), "boden": (150, 150, 145), "wand": (225, 222, 215), "fenster": (70, 80, 95)},
          "ki": {"himmel": (120, 165, 225), "boden": (95, 130, 70), "wand": (235, 215, 180), "fenster": (45, 50, 55)}}


@lru_cache(maxsize=None)
def _farben(auge_z, koerper, boden, malart):
    wuerfel, ton = random.Random(5), FARBEN[malart]
    return [tuple(max(0, min(255, round(k * hell + (wuerfel.gauss(0, 5) if malart == "ki" else 0)))) for k in ton[was])
            for _, was, hell in _szene(auge_z, koerper, boden)]


def _naehe(szene):
    return [1.0 / t if math.isfinite(t) else 0.0 for t, *_ in szene]


class Stand:
    """Ein Standpunkt mit Soll-Karte, Material-ID-Pass und Cycles-Bild, und die zwei Wege des Produkts."""

    def __init__(self, ordner, monkeypatch, auge_z=1.7, gelaende=UEBERALL):
        self.ordner, self.auge_z, self.gelaende, self.karten, self.gefragt = ordner, auge_z, gelaende, {}, []
        soll = _szene(auge_z, HAUS, gelaende)
        self.soll = [t for t, *_ in soll]
        kennung = {"himmel": LEER, "boden": BODEN}
        self.bericht = {
            "depth_exr": "t.exr", "kamera": _kamera(auge_z),
            "material_id_png": str(bildschreiben.schreibe_farb_png(
                ordner / "id.png", [kennung.get(was, WAND) for _, was, _ in soll], B, H)),
            "material_id_tabelle": [
                {"index": 0, "name": "IfcWall_0QOeb014", "farbe_srgb_8bit": list(WAND), "quelle": "material"},
                {"index": 1, "name": "Boden_Platte", "farbe_srgb_8bit": list(BODEN), "quelle": "material"}],
            "beauty_png": self.male("cycles", HAUS, gelaende)}
        monkeypatch.setattr(bildlesen, "tiefen_aus_report", lambda report, **kw: (list(self.soll), B, H))

    def male(self, malart, koerper, boden, name=None):
        pfad = str(self.ordner / f"{name or malart}.png")
        bildschreiben.schreibe_farb_png(pfad, _farben(self.auge_z, koerper, boden, malart), B, H)
        self.karten[pfad] = _naehe(_szene(self.auge_z, koerper, boden))
        return pfad

    def modell(self, parameter):
        self.gefragt.append(Path(parameter["bild_png"]).name)
        return self.karten[str(parameter["bild_png"])]

    def kette(self, bild):
        params = kette.baue_kette(ifc_path="/tmp/a.ifc", prompt="x").knoten[kette.KNOTEN_QA].params
        return kette.qa_ausfuehrer(modell=self.modell)(
            knoten=Knoten(id="qa", art=kette.ART_QA, params=dict(params),
                          eingaenge=(kette.KNOTEN_MULTIPASS, kette.KNOTEN_RENDER)),
            eingaben=[self.bericht, {"bild_png": bild}], out_dir=self.ordner)

    def abholer(self, bild):
        """Ein ganzer Auftrag mit einer Kamera, bis zur geschriebenen Ergebnisdatei."""
        auftrag = _auftragsordner(self.ordner / "auftrag")
        szene = json.loads((auftrag / bruecke.DATEI_SZENE).read_text(encoding="utf-8"))
        (auftrag / bruecke.DATEI_SZENE).write_text(json.dumps(szene), encoding="utf-8")
        _, attrappen = _kette(self.ordner)
        multipass, rendere = attrappen["_multipass"], attrappen["_rendere"]

        def male(a, **kw):
            ergebnis = rendere(a, **kw)
            Path(a.ausgabe_png).write_bytes(Path(bild).read_bytes())
            self.karten[str(a.ausgabe_png)] = self.karten[bild]
            return ergebnis

        verarbeite = abholer.verarbeiter(
            out_wurzel=self.ordner / "aus", nullprobe=False, auto_richtungen=("s",), seeds=(1,),
            rahmung_pruefen=False, _multipass=lambda *a, **k: {**multipass(*a, **k), **self.bericht}, _rendere=male,
            _tiefen_modell=self.modell)
        antwort = abholer.hole_einen(auftrag, fremde_freigabe_gilt=True, verarbeite=verarbeite)
        assert antwort["tat"] == abholer.TAT_VERARBEITET, antwort["grund"]
        return abholer.lies_befund(auftrag)["kameras"][0], json.loads(
            (auftrag / bruecke.DATEI_ERGEBNIS).read_text(encoding="utf-8"))


@pytest.fixture(params=AUGEN, ids=lambda z: f"auge-{z}m")
def stand(request, tmp_path, monkeypatch):
    return Stand(tmp_path, monkeypatch, request.param)


@pytest.fixture()
def einer(tmp_path, monkeypatch):
    return Stand(tmp_path, monkeypatch)


# ------------------------------------------------------------------- Satz 1 und 2: beide Wege, acht Standpunkte
@pytest.mark.parametrize("boden", (UEBERALL, STREIFEN), ids=("boden-gemalt", "ohne-gemalten-boden"))
@pytest.mark.parametrize("gelaende", (UEBERALL, STREIFEN), ids=("modell-mit-gelaende", "modell-mit-streifen"))
def test_das_verlaengerte_haus_ist_nie_gut(tmp_path, monkeypatch, gelaende, boden):
    for auge_z in AUGEN:
        s = Stand(tmp_path, monkeypatch, auge_z, gelaende)
        falsch = s.male("ki", BILDER["nach unten verlängert"], boden)
        k, a = s.kette(falsch), s.abholer(falsch)[0]
        for urteil in (k, a):
            if gelaende == UEBERALL:
                assert urteil["bestanden"] is False, (auge_z, urteil["haustreue"])
                assert urteil["haustreue"]["grund"] in (haustreue.GRUND_WAND, haustreue.GRUND_FORM, haustreue.GRUND_TIEFE)
            else:
                # Das Cycles-Bild zeigt unter dem Haus nur einen Streifen Boden: Der Verlauf ist nicht sicher lesbar.
                assert urteil["bestanden"] is not True, (auge_z, urteil["haustreue"])
        shutil.rmtree(tmp_path / "auftrag"), shutil.rmtree(tmp_path / "aus")


@pytest.mark.parametrize("fall", ("Rasen", "Vorplatz"))
def test_das_richtige_haus_mit_gemaltem_boden_ist_gut(stand, fall, monkeypatch):
    if fall == "Vorplatz":
        monkeypatch.setitem(FARBEN["ki"], "boden", (150, 142, 130))
    _farben.cache_clear()
    bild = stand.male("ki", HAUS, UEBERALL)
    for urteil in (stand.kette(bild), stand.abholer(bild)[0]):
        assert urteil["bestanden"] is True, urteil["haustreue"]
        assert urteil["begruendung"] == haustreue.KOPF[haustreue.GUT]
        assert urteil["haustreue"]["stufe"] == haustreue.GUT and urteil["gesamtwert_anwendbar"] is True
    _farben.cache_clear()


@pytest.mark.parametrize("auge_z", (1.7, 6.0, 14.0))
@pytest.mark.parametrize("fall", [f for f in BILDER if f not in ("richtig", "nach unten verlängert")])
def test_kein_anderes_haus_ist_gut(tmp_path, monkeypatch, fall, auge_z):
    stand = Stand(tmp_path, monkeypatch, auge_z)
    urteil = stand.kette(stand.male("ki", BILDER[fall], UEBERALL))
    assert urteil["bestanden"] is not True, urteil["haustreue"]


# ------------------------------------------------------------------- Satz 3: die Zahlen vom Gerät
#: Heim-PC, 23.12.2026: Kennung, Wort der Sichtung, Score ohne Trennhilfe, muster, traufe, Verlauf (None: nicht lesbar).
GERAET = [
    ("P1-S-0", "fast", 0.43, 0.6787, 0.862, 1.1277),
    ("P1-S-1", "fast", 0.43, 0.6883, 0.8341, 1.1964),
    ("P1-S-2", "fast", 0.42, 0.6879, 0.8483, 0.9831),
    ("P1-SO-0", "fast", 0.98, 0.7181, 0.7336, 1.0672),
    ("P1-SO-1", "fast", 0.97, 0.7222, 0.7213, 0.2686),
    ("P1-SO-2", "anderes", 0.97, 0.6741, 0.71, 0.8503),
    ("P1-NW-0", "unbrauchbar", 0.59, 0.7266, 0.7048, None),
    ("P1-NW-1", "unbrauchbar", 0.46, 0.733, 0.7051, None),
    ("P1-NW-2", "unbrauchbar", 0.5, 0.7176, 0.6499, None),
    ("P2-SO-0", "anderes", 0.95, 0.6856, 0.6403, 1.4872),
    ("P2-SO-1", "fast", 0.97, 0.7362, 0.6374, 0.9111),
    ("P2-SO-2", "fast", 0.95, 0.7043, 0.6531, 1.0965),
    ("P2-NW-0", "anderes", 0.96, 0.6074, 0.5528, 1.0034),
    ("P2-NW-1", "anderes", 0.96, 0.753, 0.5536, 0.9561),
    ("P2-NW-2", "fast", 0.97, 0.793, 0.5562, 0.9942),
    ("P2-SW-0", "fast", 0.94, 0.8614, 0.6576, 1.9813),
    ("P2-SW-1", "fast", 0.95, 0.8913, 0.6339, 1.9502),
    ("P2-SW-2", "fast", 0.94, 0.8825, 0.6264, 5.0552),
]
#: Dieselben Bilder gegen eine fremde Ansicht, gespiegelt und um ein Viertel verschoben: ``(muster, traufe)``.
SICHER_FALSCH = [
    (0.3816, 0.5322), (0.4205, 0.5131), (0.4756, 0.5541), (0.5147, 0.5464), (0.3221, 0.4852), (0.3569, 0.5175),
    (0.2532, 0.5251), (0.3931, 0.5308), (0.4005, 0.4911), (0.4654, 0.5548), (0.5031, 0.5481), (0.2942, 0.481),
    (0.3553, 0.5029), (0.2382, 0.5045), (0.4091, 0.5317), (0.4264, 0.5199), (0.4911, 0.5527), (0.4969, 0.5197),
    (0.3966, 0.4541), (0.3492, 0.4981), (0.287, 0.4986), (0.4009, 0.5285), (0.436, 0.5259), (0.4835, 0.492),
    (0.4078, 0.5139), (0.3485, 0.4729), (0.3425, 0.4917), (0.3052, 0.4924), (0.3704, 0.5075), (0.4064, 0.515),
    (0.4513, 0.4744), (0.449, 0.5259), (0.3802, 0.4362), (0.3259, 0.4908), (0.2576, 0.4664), (0.4029, 0.5032),
    (0.4435, 0.5182), (0.5016, 0.485), (0.4116, 0.4991), (0.3771, 0.4573), (0.3544, 0.5028), (0.2512, 0.4635),
    (0.4499, 0.4888), (0.3427, 0.4989), (0.3651, 0.4813), (0.4157, 0.5078), (0.4603, 0.4787), (0.2613, 0.5003),
    (0.4493, 0.5396), (0.4321, 0.5138), (0.3169, 0.4826), (0.3785, 0.5072), (0.4198, 0.4936), (0.4881, 0.5297),
    (0.2605, 0.4928), (0.4177, 0.5332), (0.3928, 0.4995), (0.2733, 0.5097), (0.3522, 0.4948), (0.3817, 0.4885),
    (0.4586, 0.4831), (0.2381, 0.4824), (0.4121, 0.5668), (0.2991, 0.5107), (0.395, 0.4916), (0.4003, 0.5041),
    (0.396, 0.4852), (0.3631, 0.4662), (0.3079, 0.4823), (0.4906, 0.5021), (0.2606, 0.5103), (0.3474, 0.509),
    (0.367, 0.4939), (0.3541, 0.4923), (0.345, 0.4741), (0.2313, 0.4957), (0.3127, 0.4918), (0.2368, 0.4894),
    (0.3218, 0.4925), (0.416, 0.4965), (0.3871, 0.5155), (0.3192, 0.4808), (0.2406, 0.4658), (0.3057, 0.4978),
    (0.6039, 0.5972), (0.5551, 0.5118), (0.2629, 0.4955), (0.3232, 0.4855), (0.3517, 0.4952), (0.4198, 0.514),
    (0.313, 0.4929), (0.5675, 0.604), (0.514, 0.5088), (0.2825, 0.5119), (0.3183, 0.4685), (0.3544, 0.549),
    (0.4386, 0.4857), (0.3196, 0.4952), (0.5683, 0.5915), (0.5225, 0.4987), (0.2859, 0.5072), (0.3201, 0.4971),
    (0.3708, 0.5335), (0.4488, 0.5001), (0.3181, 0.4912),
]


def _stufe(score, muster, traufe, verlauf):
    return haustreue.stufe_aus(score >= 0.65, True, (muster + traufe) / 2, lambda: verlauf)[0]


def test_an_den_bildern_vom_geraet_ist_kein_falsches_haus_gut():
    je = {}
    for kennung, wort, *zahlen in GERAET:
        je.setdefault(wort, {})[kennung] = _stufe(*zahlen)
    assert set(je["anderes"].values()) == {haustreue.UNSICHER} and len(je["anderes"]) == 4
    assert set(je["unbrauchbar"].values()) == {haustreue.UNSICHER}
    gut = list(je["fast"].values())
    assert gut.count(haustreue.GUT) == 7 and gut.count(haustreue.UNSICHER) == 4


def test_vertauscht_gespiegelt_und_verschoben_ist_nie_gut():
    assert len(SICHER_FALSCH) == 105
    stufen = [_stufe(0.95, m, t, 1.0) for m, t in SICHER_FALSCH]
    assert stufen.count(haustreue.ANDERES_HAUS) == 102 and stufen.count(haustreue.UNSICHER) == 3


@pytest.mark.parametrize("ohne,mit,wert,verlauf,erwartet", [
    (True, None, 0.80, 1.0, haustreue.GUT),
    (True, None, 0.80, 0.33, haustreue.GUT),              # das tiefste gute Bild der Gegenlesung
    (True, None, 0.80, 0.27, haustreue.UNSICHER),         # ein gutes Bild vom Gerät, lieber einmal zu viel
    (True, None, 0.80, 0.23, haustreue.UNSICHER),         # ein halbes Geschoss tiefer (Gegenlesung: 0,20 bis 0,23)
    (False, True, 0.80, 0.9, haustreue.GUT),              # nur mit Trennhilfe, aber darunter liegt sicher Boden
    (False, True, 0.80, 0.27, haustreue.UNSICHER),
    (True, None, 0.80, None, haustreue.UNSICHER),         # der Verlauf ist nicht lesbar
    (True, None, 0.80, 0.10, haustreue.UNSICHER),
    (True, None, 0.80, 0.03, haustreue.ANDERES_HAUS),     # eine Wand
    (True, None, 0.70, 1.0, haustreue.UNSICHER),
    (True, None, None, 1.0, haustreue.UNSICHER),
    (True, True, 0.50, 1.0, haustreue.ANDERES_HAUS),
    (False, False, 0.80, 1.0, haustreue.UNSICHER),        # die Form widerspricht dem Score
    (False, False, 0.80, 0.03, haustreue.ANDERES_HAUS),   # und darunter steht eine Wand
    (False, False, 0.65, 1.0, haustreue.ANDERES_HAUS),
    (False, None, None, None, haustreue.ANDERES_HAUS),    # wie bisher durchgefallen
])
def test_die_regel(ohne, mit, wert, verlauf, erwartet):
    stufe, grund = haustreue.stufe_aus(ohne, mit, wert, lambda: verlauf)
    assert stufe == erwartet and (grund is None) == (stufe == haustreue.GUT)


# ------------------------------------------------------------------- Satz 4: Score bleibt, Unlesbares wird gesagt
def test_score_und_schwelle_bleiben(einer):
    bild = einer.male("ki", BILDER["verschoben"], UEBERALL)
    maske = abholer._maske_bauen(einer.bericht, gelaende_erwartet=True)["maske"]
    roh = tiefenschaetzer.qa_gegen_soll(bild, einer.soll, modell=einer.modell, breite=B, hoehe=H, maske=maske)
    heute = einer.kette(bild)
    for feld in ("score", "spearman", "geom_iou", "schwelle", "anteil_soll"):
        assert heute[feld] == roh[feld]
    assert heute["schwelle"] == 0.65
    assert heute["score"] == pytest.approx(math.sqrt(-heute["spearman"] * heute["geom_iou"]))
    assert heute["haustreue"]["satz_des_scores"] == roh["begruendung"]


@pytest.mark.parametrize("was,satz", [
    ("cycles fehlt", "Ob unter dem Haus Boden oder eine Wand steht, ist nicht sicher lesbar."),
    ("schätzer liest den Boden nicht", "Ob unter dem Haus Boden oder eine Wand steht, ist nicht sicher lesbar."),
    ("bild kaputt", "Form und Lage liessen sich nicht messen."),
])
def test_was_nicht_lesbar_ist_wird_gesagt_und_besteht_nicht(einer, was, satz):
    bild = einer.male("ki", HAUS, UEBERALL)
    if was == "cycles fehlt":
        del einer.bericht["beauty_png"]
    elif was == "bild kaputt":
        Path(bild).write_bytes(b"\x89PNG\r\n\x1a\n")
    else:
        einer.karten[einer.bericht["beauty_png"]] = [0.5] * (B * H)
    urteil = einer.kette(bild)
    assert urteil["bestanden"] is None and urteil["gesamtwert_anwendbar"] is False
    assert urteil["begruendung"] == f"Unsicher, bitte ansehen: {satz}"


def test_die_kette_fragt_den_schaetzer_je_bild_einmal(einer):
    einer.kette(einer.male("ki", HAUS, UEBERALL))
    assert sorted(einer.gefragt) == ["cycles.png", "ki.png"]


def test_ein_altes_urteil_aus_dem_speicher_gilt_nicht_mehr():
    assert kette.fassung_von(kette.ART_QA) == kette.FASSUNG_ANFANG + 2


# ------------------------------------------------------------------- Die drei Stufen, überall dieselben
WORT = {"richtig": ("bestanden", "Grobprüfung gut", haustreue.KOPF[haustreue.GUT]),
        "gespiegelt": ("nicht-beurteilbar", "unsicher, bitte ansehen",
                       "Unsicher, bitte ansehen: Form und Lage des Hauses passen nur teilweise zum Modell."),
        "leeres Grundstück": ("durchgefallen", "anderes Haus",
                              "Anderes Haus: Form und Lage des Hauses weichen vom Modell ab.")}


@pytest.mark.parametrize("fall", WORT)
def test_mappe_seite_pdf_und_vorfuehrkette_sagen_dasselbe(einer, mappe, fall, monkeypatch):  # noqa: F811
    urteil = einer.kette(einer.male("ki", BILDER[fall], UEBERALL))
    arbeitsgang.rechne(mappe, ausfuehrer=Bank(urteil).tabelle())
    monkeypatch.syspath_prepend(str(FLAECHE))
    import server
    (bild,) = server.sicht(mappe)["bilder"]
    zeichen, wort, satz = WORT[fall]
    assert (bild["zeichen"], bild["stufe"], bild["satz"]) == (zeichen, urteil["haustreue"]["stufe"], satz)
    # Eine Zahl steht nur neben dem Wort, das sie stützt: Auch das leere Grundstück hat einen Score über 0,65.
    assert urteil["score"] > urteil["schwelle"]
    assert (bild["score"], bild["schwelle"]) == ((urteil["score"], 0.65) if fall == "richtig" else (None, None))
    from aiimaging import projekt
    (eintrag,) = projekt.oeffne(mappe)["projekt"]["bilder"]
    assert bericht_pdf._urteilswort(eintrag) == vorfuehrkette._wort(eintrag) == wort
    seite = (FLAECHE / "seite.html").read_text(encoding="utf-8")
    assert f'"{urteil["haustreue"]["stufe"]}": "{wort}"' in seite


def test_ein_altes_urteil_behaelt_sein_wort():
    alt = {"geometrie_bestanden": True, "herkunft": {"messung": {"gesamtwert_anwendbar": True}}}
    assert bericht_pdf._urteilswort(alt) == "Grobprüfung bestanden" and vorfuehrkette._wort(alt) == "bestanden"
    unklar = {"geometrie_bestanden": None, "herkunft": {"messung": {"gesamtwert_anwendbar": False}}}
    assert bericht_pdf._urteilswort(unklar) == vorfuehrkette._wort(unklar) == "nicht beurteilbar"


def test_unsicher_ist_im_auftrag_weder_erfolg_noch_fehler(einer):
    urteil, ergebnis = einer.abholer(einer.male("ki", BILDER["gespiegelt"], UEBERALL))
    assert urteil["bestanden"] is None and len(ergebnis["images"]) == 1
    assert ergebnis["lieferstatus"] == kosmo_szene.LIEFERSTATUS_GELIEFERT
    grund = ergebnis["qa"]["verdict"]["reason"]
    assert urteil["begruendung"] in grund and "heisst hier nicht durchgefallen, sondern unsicher" in grund
    assert "20 %" not in grund, "das Haus ist gross genug, der alte Satz wäre falsch"


# ------------------------------------------------------------------- Runde 2: der Satz des ganzen Auftrags
VARIANTEN_DIFF = Path(__file__).resolve().parents[1] / "kosmovis/apps/kosmo-orbit/src/modules/vis/varianten-diff.ts"


def _wort_der_knotenansicht(ergebnis) -> str:
    """Wie ``qaUrteil`` in varianten-diff.ts, mit den Marken, die dort stehen."""
    quelle = VARIANTEN_DIFF.read_text(encoding="utf-8")
    marke = re.search(r"NICHT_BEURTEILBAR_MARKE = '([^']+)'", quelle)[1]
    keine = re.findall(r"'([^']+)'", re.search(r"KEIN_DURCHFALLEN_MARKEN[^=]*= \[([^\]]+)\]", quelle)[1])
    urteil = ergebnis["qa"]["verdict"]
    if urteil["passed"]:
        return "bestanden"
    if marke in urteil["reason"]:
        return "nicht-beurteilbar"
    return "ohne-qa" if any(m in urteil["reason"] for m in keine) else "durchgefallen"


@pytest.mark.parametrize("fall, wort", [("richtig", "bestanden"), ("gespiegelt", "nicht-beurteilbar"),
                                        ("leeres Grundstück", "durchgefallen")])
def test_die_knotenansicht_sagt_dasselbe_wie_die_mappe(einer, fall, wort):
    urteil, ergebnis = einer.abholer(einer.male("ki", BILDER[fall], UEBERALL))
    assert _wort_der_knotenansicht(ergebnis) == wort
    if fall != "richtig":
        assert urteil["begruendung"].rstrip(".") in ergebnis["qa"]["verdict"]["reason"]


def _kamera_urteil(name, stufe, score):
    satz = {"gut": haustreue.KOPF["gut"], "unsicher": f"{haustreue.KOPF['unsicher']} {haustreue.GRUND_FORM_UNKLAR}",
            "anderes_haus": f"{haustreue.KOPF['anderes_haus']} {haustreue.GRUND_FORM}"}.get(stufe)
    return {"kamera": name, "status": "ok" if score else "nicht_gemessen", "score": score, "schwelle": 0.65,
            "geom_iou": score, "spearman": score and -score, "anteil_soll": 0.4, "begruendung": satz or "Nichts gemessen.",
            "bestanden": {"gut": True, "anderes_haus": False}.get(stufe), "gesamtwert_anwendbar": stufe != "unsicher",
            "paarurteil": {"zustaendig": True, "bestanden": True}, **({"haustreue": {"stufe": stufe}} if stufe else {})}


GUT_, UNSICHER_, ANDERES_ = ("Süd", "gut", 0.70), ("Ost", "unsicher", 0.90), ("Nord", "anderes_haus", 0.98)
OHNE_ = ("West", None, None)


@pytest.mark.parametrize("kameras, schwaechste, wort", [
    ((GUT_, ANDERES_), "Nord", "durchgefallen"),
    ((GUT_, UNSICHER_), "Ost", "nicht-beurteilbar"),
    ((UNSICHER_, ANDERES_), "Nord", "durchgefallen"),
    ((OHNE_, ANDERES_), "Nord", "durchgefallen"),
    ((GUT_, UNSICHER_, OHNE_, ANDERES_), "Nord", "durchgefallen"),
    ((GUT_, ("Ost", "gut", 0.80)), "Süd", "bestanden"),
])
def test_ein_falsches_haus_unter_mehreren_besteht_nie(kameras, schwaechste, wort):
    for reihe in (kameras, kameras[::-1]):
        urteile = [_kamera_urteil(*k) for k in reihe]
        schlecht = abholer._schlechtestes(urteile)
        assert schlecht["kamera"] == schwaechste
        ergebnis = kosmo_szene.als_ergebnis(
            "a", [], geometrie_urteil=schlecht, je_kamera=[{"kamera": u["kamera"], "geometrie_urteil": u} for u in urteile])
        assert _wort_der_knotenansicht(ergebnis) == wort
        grund = ergebnis["qa"]["verdict"]["reason"]
        assert grund.startswith(f"Kamera '{schwaechste}': Anderes Haus") is (wort == "durchgefallen"), grund


@pytest.mark.parametrize("ohne_trennhilfe, stufe", [(True, haustreue.GUT), (False, haustreue.UNSICHER)])
def test_der_abholer_misst_ein_zweites_mal_ohne_trennhilfe(monkeypatch, ohne_trennhilfe, stufe):
    """Verlauf 0,4: Das genügt nur, wenn der Score auch ohne die Hilfe besteht, die eine Wand mit abzöge."""
    gefragt = []

    def messen(bild, soll, **kw):
        gefragt.append("trennhilfe" in kw)
        return {"bestanden": ohne_trennhilfe}
    monkeypatch.setattr(tiefenschaetzer, "qa_gegen_soll", messen)
    monkeypatch.setattr(tiefenschaetzer, "naehe", lambda png, **kw: png)
    monkeypatch.setattr(haustreue, "messe", lambda *a: {"wert": 0.8})
    monkeypatch.setattr(haustreue, "_haus", lambda *a: [])
    monkeypatch.setattr(haustreue, "_platz_darunter", lambda *a: True)
    monkeypatch.setattr(haustreue, "boden_verlauf", lambda karte, *a: 1.0 if karte == "cycles" else 0.4)
    monkeypatch.setattr(messboden, "mit_messboden", lambda *a: (None, None))
    urteil = abholer.haustreue_der_kamera(
        {"status": "ok", "bestanden": True, "begruendung": ""}, bild_png="ki", bericht={"beauty_png": "cycles"}, soll=[1.0],
        maske=[True], breite=1, hoehe=1, trennhilfe=[1.0], ausblenden=None, schwelle=0.65, modell=lambda p: [])
    assert gefragt == [False] and urteil["haustreue"]["stufe"] == stufe


@pytest.mark.parametrize("stufe, bestanden", [("gut", False), ("gut", None), ("unsicher", True), ("anderes_haus", None)])
def test_eine_stufe_die_nicht_zum_urteil_gehoert_kommt_nicht_auf_die_seite(tmp_path, monkeypatch, stufe, bestanden):
    monkeypatch.syspath_prepend(str(FLAECHE))
    import server
    eintrag = {"bild": "b.png", "geometrie_bestanden": bestanden, "score": 0.9, "schwelle": 0.65,
               "herkunft": {"grund": "Ein Satz.", "messung": {"stufe": stufe}}}
    assert haustreue.stufe_von(eintrag) == stufe
    assert "stufe" not in server._bild_fuer_die_flaeche(eintrag)


def test_unter_einem_fuenftel_bleibt_der_satz_zum_hausanteil():
    klein = {"bestanden": None, "gesamtwert_anwendbar": False, "anteil_soll": 0.12, "score": 0.4}
    assert "weniger als 20 %" in kosmo_szene._lage_ohne_urteil(klein)
    assert "weniger als 20 %" in kosmo_szene.geometrie_satz(0.4, 0.65, klein)
    assert "20 %" not in kosmo_szene.geometrie_satz(0.4, 0.65, dict(klein, anteil_soll=0.3))


def test_das_ipad_sagt_nicht_mehr_bestanden():
    wurzel = Path(__file__).resolve().parents[1] / "ipad"
    zeichen = (wurzel / "Visbox.swiftpm/Kern/Pruefzeichen.swift").read_text(encoding="utf-8")
    assert 'return "GROB GEPRÜFT"' in zeichen and 'return "BESTANDEN"' not in zeichen
    vorgefuehrt = (wurzel / "VisboxMac/Vorfuehrmappe/vorfuehrmappe.json").read_text(encoding="utf-8")
    assert "Geometrieprüfung ist bestanden" not in vorgefuehrt and vorgefuehrt.count("Grobprüfung bestanden.") == 7


# ------------------------------------------------------------------- Die Rechnung selbst
def test_gleiches_bild_misst_eins_und_grau_misst_zufall(einer):
    maske = [was in ("wand", "fenster") for _, was, _ in _szene(1.7, HAUS, UEBERALL)]
    cycles = einer.bericht["beauty_png"]
    gleich = haustreue.messe(cycles, cycles, einer.soll, maske, B, H)
    assert gleich["muster"] == pytest.approx(1.0) and gleich["traufe"] > 0.8 and gleich["grund"] is None
    grau = str(bildschreiben.schreibe_farb_png(einer.ordner / "grau.png", [(128, 128, 128)] * (B * H), B, H))
    assert haustreue.messe(grau, cycles, einer.soll, maske, B, H)["wert"] is None or haustreue.messe(
        grau, cycles, einer.soll, maske, B, H)["wert"] < haustreue.ANDERES_UNTER
    klein = str(bildschreiben.schreibe_farb_png(einer.ordner / "klein.png", [(9, 9, 9)] * 100, 10, 10))
    assert haustreue.messe(klein, cycles, einer.soll, maske, B, H)["wert"] is None
    assert haustreue.messe(cycles, cycles, einer.soll, None, B, H)["wert"] is None


def test_reicht_das_haus_bis_zum_bildrand_gibt_es_darunter_nichts_zu_lesen():
    bis_unten = [20 < x < 60 and y > 20 for y in range(80) for x in range(80)]
    assert haustreue._platz_darunter(bis_unten, 80, 80) is False
    assert haustreue._platz_darunter([20 < x < 60 and 20 < y < 50 for y in range(80) for x in range(80)], 80, 80) is True
