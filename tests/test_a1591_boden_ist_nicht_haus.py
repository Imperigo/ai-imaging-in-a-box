"""A1591 «Boden ist nicht Haus»: Das Bildurteil der Kette lehnt ein richtiges Bild nicht mehr ab, nur weil Boden davor
gemalt ist.

Anlass: Gegenprobe am Gerät, 23.12.2026. Selbst die eigene Vorgabe des Demohauses fiel in der Kette durch (Score
0,223), weil «die nächsten Punkte» den Boden vor dem Haus nahmen. Mit der Trennhilfe des Abholers (Owner-Entscheid 78)
besteht sie, aber dann bestehen auch falsche Bilder. Darum drei Antworten: besteht ohne Trennhilfe, «bestanden»; besteht
auch mit ihr nicht, «durchgefallen»; besteht nur mit ihr, «nicht beurteilbar».

Gefahren wird der echte Weg: ``kette.qa_ausfuehrer`` mit gemessener Maske aus einem Material-ID-Pass. Nur das
Tiefenmodell ist ersetzt; es sieht die nachgestellte Szene ohne Fehler. Was der echte Schätzer dazu sagt, zeigt nur
das Gerät.
"""
from __future__ import annotations

import json
import math
import sys
from functools import lru_cache

import pytest

from aiimaging import abholer, arbeitsgang, bildlesen, bildschreiben, haustreue, kette, messboden, tiefenschaetzer
from aiimaging.graph import FASSUNG_ANFANG, Knoten
from test_a1343_kopie import FLAECHE, Werkbank, _png
from test_a1397_rahmen_z_oben import MIT_GELAENDE, _schreibe
from test_tiefenschaetzer import attrappe

B, H = 72, 48
#: Augenhöhe, erhöht, Vogelschau. Je höher das Auge, desto mehr vom Haus liegt unter dem Horizont.
AUGEN = (1.7, 4.0, 8.0)
HAUS = (((-6, -4, 0), (4, 4, 6)), ((4, -2, 0), (8, 3, 3)))          # Bau mit Anbau rechts
GELAENDE = (-9, 9, -6, 6)                                           # schmaler Streifen, wie beim Demohaus
UEBERALL = (-math.inf, math.inf, -math.inf, math.inf)               # der gemalte Boden reicht bis zur Kamera
WAND, BODEN, LEER = (165, 255, 38), (255, 38, 38), (0, 0, 0)


def _kamera(auge_z):
    return {"auge": [0.0, -23.0, auge_z], "blick_auf": [0.0, 0.0, min(auge_z, 3.0)], "brennweite_mm": 40.0,
            "sensor_breite_mm": 36.0, "shift_y": 0.0, "gelaende_z": 0.0}


@lru_cache(maxsize=None)
def _tiefe(auge_z, koerper=(), boden=None):
    """Abstand zur Bildebene je Bildpunkt: Quader ``(min, max)`` und ein Bodenrechteck auf Höhe 0."""
    kamera, aus = _kamera(auge_z), []
    auge = kamera["auge"]
    for y in range(H):
        for x in range(B):
            d, achse = messboden.sehstrahl(kamera, B, H, x, y)
            nah = math.inf
            for lo, hi in koerper:
                ein, weg = 0.0, math.inf
                for i in range(3):
                    r = d[i] or 1e-15
                    p, q = sorted(((lo[i] - auge[i]) / r, (hi[i] - auge[i]) / r))
                    ein, weg = max(ein, p), min(weg, q)
                if ein <= weg:
                    nah = min(nah, ein)
            if boden and d[2] < 0:
                t = -auge[2] / d[2]
                px, py = auge[0] + t * d[0], auge[1] + t * d[1]
                if boden[0] <= px <= boden[1] and boden[2] <= py <= boden[3]:
                    nah = min(nah, t)
            aus.append(nah * sum(a * b for a, b in zip(d, achse)))
    return tuple(aus)


def _naehe(tiefe):
    """Was der Schätzer liefert: grösser heisst näher."""
    return [1.0 / w if math.isfinite(w) else 0.0 for w in tiefe]


def _versetzt(dx):
    return tuple(((a + dx, b, c), (d + dx, e, f)) for (a, b, c), (d, e, f) in HAUS)


class Pruefstand:
    """Ein Standpunkt mit Soll-Karte und Material-ID-Pass; ``urteil`` fährt den Prüfknoten der Kette."""

    def __init__(self, ordner, monkeypatch, auge_z, *, material_id=True, haus=HAUS, gelaende=GELAENDE):
        self.ordner, self.auge_z = ordner, auge_z
        self.soll = list(_tiefe(auge_z, haus, gelaende))
        haus = _tiefe(auge_z, haus)
        farben = [WAND if math.isfinite(h) and h <= s else BODEN if math.isfinite(s) else LEER
                  for h, s in zip(haus, self.soll)]
        self.bericht = {"depth_exr": "t.exr", "kamera": _kamera(auge_z)}
        if material_id:
            self.bericht.update(
                material_id_png=str(bildschreiben.schreibe_farb_png(ordner / "id.png", farben, B, H)),
                material_id_tabelle=[
                    {"index": 0, "name": "IfcWall_0QOeb014", "farbe_srgb_8bit": list(WAND), "quelle": "material"},
                    {"index": 1, "name": "Boden_Platte", "farbe_srgb_8bit": list(BODEN), "quelle": "material"}])
        self.bild = ordner / "bild.png"
        self.bild.write_bytes(b"\x89PNG\r\n\x1a\n")
        monkeypatch.setattr(bildlesen, "tiefen_aus_report", lambda report, **kw: (list(self.soll), B, H))

    def kette(self, ist, *, _lader=None, **params):
        vorgabe = dict(kette.baue_kette(ifc_path="/tmp/a.ifc", prompt="x").knoten[kette.KNOTEN_QA].params)
        naht = {"_lader": _lader} if _lader else {"modell": attrappe(_naehe(ist))}
        return kette.qa_ausfuehrer(**naht)(
            knoten=Knoten(id="qa", art=kette.ART_QA, params={**vorgabe, **params},
                          eingaenge=(kette.KNOTEN_MULTIPASS, kette.KNOTEN_RENDER)),
            eingaben=[self.bericht, {"bild_png": str(self.bild)}], out_dir=self.ordner)

    def direkt(self, ist, *, mit_hilfe):
        """Dieselbe Prüfung mit den Bausteinen des Abholers; ``mit_hilfe=False`` ist die Kette vor A1591."""
        maske = abholer._maske_bauen(self.bericht, gelaende_erwartet=True)
        hilfe = abholer._mit_messboden(self.soll, B, H, self.bericht, maske)[1] if mit_hilfe else None
        assert not mit_hilfe or any(hilfe)
        return tiefenschaetzer.qa_gegen_soll(self.bild, self.soll, modell=attrappe(_naehe(ist)), breite=B, hoehe=H,
                                             maske=maske["maske"], trennhilfe=hilfe)

    def bild_von(self, fall, boden):
        """Die Tiefen des Bildes; das verlängerte Haus steht VOR dem Boden, nicht darin."""
        ist = _tiefe(self.auge_z, BILDER[fall], boden)
        if fall == "nach unten verlängert":
            ist = [h if math.isfinite(h) else b for h, b in zip(_tiefe(self.auge_z, BILDER[fall]), ist)]
        return ist


@pytest.fixture(params=AUGEN, ids=lambda z: f"auge-{z}m")
def stand(request, tmp_path, monkeypatch):
    return Pruefstand(tmp_path, monkeypatch, request.param)


def _ohne_zeit(urteil):
    return {k: v for k, v in urteil.items() if k != "dauer_s"}


#: Was im Bild steht. Nur das erste ist das bestellte Haus.
BILDER = {
    "richtig": HAUS,
    "anderes Haus am selben Ort": (((-2, -4, 0), (1, 4, 11)),),
    "flache Halle am selben Ort": (((-14, -4, 0), (14, 4, 2.2)),),
    "um eine halbe Breite verschoben": _versetzt(7),
    "leeres Grundstück": (),
    "nach unten verlängert": tuple(((a, b, -12), oben) for (a, b, _), oben in HAUS),
}
FALSCH = [f for f in BILDER if f != "richtig"]
mit_und_ohne_boden = pytest.mark.parametrize("boden", (GELAENDE, UEBERALL),
                                             ids=("ohne-gemalten-boden", "mit-gemaltem-boden"))


# ------------------------------------------------------------------------------------- Satz 1
@mit_und_ohne_boden
@pytest.mark.parametrize("fall", BILDER)
def test_faellt_ein_bild_durch_rechnet_die_kette_die_trennhilfe_wie_der_abholer(stand, fall, boden):
    ist = stand.bild_von(fall, boden)
    ohne, mit, heute = stand.direkt(ist, mit_hilfe=False), stand.direkt(ist, mit_hilfe=True), stand.kette(ist)
    if ohne["bestanden"] is True:
        assert heute["messboden"] == {"angewandt": False, "grund": "Das Bild besteht ohne Trennhilfe.",
                                      "score_ohne_trennhilfe": ohne["score"]}
        return
    assert heute["messboden"]["angewandt"] is True
    assert heute["messboden"]["score_ohne_trennhilfe"] == ohne["score"]
    zahlen = heute["messboden"]["mit_trennhilfe"]
    assert zahlen["n_trennhilfe"] > 0 and zahlen == {k: mit[k] for k in zahlen}
    assert heute["bestanden"] is (None if mit["bestanden"] else False), "nur drei Antworten"


# ------------------------------------------------------------------------------------- Satz 2
@mit_und_ohne_boden
def test_das_richtige_haus_faellt_nie_durch(stand, boden):
    urteil = stand.kette(stand.bild_von("richtig", boden))
    assert urteil["bestanden"] is not False, urteil["begruendung"]
    if boden == GELAENDE:
        # Seit A1592 gehört zum «gut» auch das Cycles-Bild; dieser Prüfstand hat keines (siehe test_a1592).
        assert urteil["messboden"]["grund"] == "Das Bild besteht ohne Trennhilfe."


def test_der_befund_vom_geraet_ist_jetzt_nicht_beurteilbar(tmp_path, monkeypatch):
    """Auf Augenhöhe: fast keine Überdeckung, obwohl das Haus genau stimmt."""
    stand = Pruefstand(tmp_path, monkeypatch, 1.7)
    ist = stand.bild_von("richtig", UEBERALL)
    frueher = stand.direkt(ist, mit_hilfe=False)
    assert frueher["bestanden"] is False and frueher["geom_iou"] < 0.1
    heute = stand.kette(ist)
    assert heute["bestanden"] is None and heute["gesamtwert_anwendbar"] is False
    assert heute["begruendung"] == f"{haustreue.KOPF[haustreue.UNSICHER]} {haustreue.GRUND_BODEN_UNKLAR}"
    assert heute["score"] == frueher["score"] < 0.65 < heute["messboden"]["mit_trennhilfe"]["score"]


# ------------------------------------------------------------------------------------- Satz 3
@mit_und_ohne_boden
@pytest.mark.parametrize("fall", FALSCH)
def test_kein_falsches_bild_bekommt_ein_bestanden_das_es_vorher_nicht_hatte(stand, fall, boden):
    ist = stand.bild_von(fall, boden)
    if stand.direkt(ist, mit_hilfe=False)["bestanden"] is not True:
        assert stand.kette(ist)["bestanden"] is not True


@mit_und_ohne_boden
@pytest.mark.parametrize("fall", [f for f in FALSCH if f != "nach unten verlängert"])
def test_diese_falschen_bilder_fallen_weiter_durch(stand, fall, boden):
    assert stand.kette(stand.bild_von(fall, boden))["bestanden"] is False


def test_ein_leeres_grundstueck_das_mit_trennhilfe_besteht_bekommt_kein_bestanden(tmp_path, monkeypatch):
    """Fund der Gegenlesung: nah und auf Augenhöhe liegt der Boden im Umriss und zählt mit Trennhilfe als Haus."""
    haus = (((-6, 0, 0), (6, 8, 6)), ((6, 2, 0), (9, 7, 3.2)))
    monkeypatch.setattr(sys.modules[__name__], "_kamera", lambda auge_z: {
        "auge": [0.0, -15.0, auge_z], "blick_auf": [0.0, 0.0, 2.5], "brennweite_mm": 28.0,
        "sensor_breite_mm": 36.0, "shift_y": 0.0, "gelaende_z": 0.0})
    _tiefe.cache_clear()
    try:
        stand = Pruefstand(tmp_path, monkeypatch, 1.7, haus=haus, gelaende=(-6, 9, -0.5, 8))
        ist = _tiefe(1.7, (), UEBERALL)
        assert stand.direkt(ist, mit_hilfe=True)["bestanden"] is True, "die Falle, um die es geht"
        assert stand.kette(ist)["bestanden"] is None
    finally:
        _tiefe.cache_clear()


# ------------------------------------------------------------------------------------- Satz 4
def test_schwelle_und_vorgaben_sind_unveraendert(stand):
    params = kette.baue_kette(ifc_path="/tmp/a.ifc", prompt="x").knoten[kette.KNOTEN_QA].params
    assert (params["schwelle"], params["hintergrund_strategie"]) == (0.65, tiefenschaetzer.HG_WIE_SOLL)
    urteil = stand.kette(stand.bild_von("richtig", GELAENDE))
    assert urteil["schwelle"] == 0.65
    assert urteil["score"] == pytest.approx(math.sqrt(-urteil["spearman"] * urteil["geom_iou"]))


@mit_und_ohne_boden
def test_ohne_gemessene_maske_bleibt_das_urteil_bytegleich(tmp_path, monkeypatch, boden):
    stand = Pruefstand(tmp_path, monkeypatch, 1.7, material_id=False)
    ist = stand.bild_von("richtig", boden)
    frueher = _ohne_zeit(tiefenschaetzer.qa_gegen_soll(
        stand.bild, stand.soll, modell=attrappe(_naehe(ist)), breite=B, hoehe=H, maske=None))
    heute = stand.kette(ist)
    assert json.dumps({k: heute[k] for k in frueher}) == json.dumps(frueher)
    assert heute["messboden"]["angewandt"] is False and heute["messboden"]["grund"]


def test_das_tiefenmodell_wird_nur_einmal_geladen_und_gefragt(tmp_path, monkeypatch):
    stand = Pruefstand(tmp_path, monkeypatch, 1.7)
    ist, gerufen = stand.bild_von("richtig", UEBERALL), []

    def lader(name, wurzel):
        gerufen.append(("laden", name, wurzel))
        return lambda parameter: gerufen.append("fragen") or _naehe(ist)

    urteil = stand.kette(ist, _lader=lader)
    assert urteil["messboden"]["angewandt"] is True
    assert gerufen == [("laden", urteil["schaetzer"], None), "fragen"]


def test_ohne_lesbare_kamera_sagt_der_bericht_dass_die_trennhilfe_fehlte(tmp_path, monkeypatch):
    stand = Pruefstand(tmp_path, monkeypatch, 1.7)
    del stand.bericht["kamera"]
    urteil = stand.kette(stand.bild_von("richtig", UEBERALL))
    assert urteil["bestanden"] is False and "mit_trennhilfe" not in urteil["messboden"]
    assert urteil["messboden"]["angewandt"] is False and urteil["messboden"]["grund"]


def test_wer_nichts_trennen_laesst_bekommt_auch_keine_trennhilfe(tmp_path, monkeypatch):
    """Bei «keine» ist das ganze Bild die Silhouette, und nur darum gilt die Obergrenze im Urteil."""
    stand = Pruefstand(tmp_path, monkeypatch, 1.7)
    urteil = stand.kette(_tiefe(1.7, HAUS, UEBERALL), hintergrund_strategie=tiefenschaetzer.HG_KEINE)
    assert urteil["geom_iou_obergrenze_gilt"] is True
    assert urteil["geom_iou"] <= urteil["geom_iou_obergrenze"] + 1e-12
    assert urteil["messboden"]["angewandt"] is False


# ------------------------------------------------------------------------------------- Satz 5
class Bank(Werkbank):
    """Die Werkbank der Mappe mit einer eigenen Prüfung."""

    def __init__(self, pruefung):
        super().__init__()
        self.pruefung = pruefung

    def render(self, **kw):
        return {**super().render(**kw), "bild_png": _png(kw["out_dir"] / "bild.png", 30)}

    def qa(self, **kw):
        return {**super().qa(**kw), **self.pruefung}


@pytest.fixture()
def mappe(tmp_path):
    ordner = tmp_path / "Haus am Hang"
    ordner.mkdir()
    arbeitsgang.lege_an(ordner, _schreibe(ordner / "haus.glb", MIT_GELAENDE, "Y"), einstellungen={
        "prompt": "Abendlicht", "seed": 7, "up_axis": "Y", "aufloesung": 160, "samples": 1})
    return ordner


def test_eine_alte_mappe_urteilt_neu_und_rechnet_kein_bild_neu(mappe):
    def rechne(bestanden):
        bank = Bank({"bestanden": bestanden})
        lauf = arbeitsgang.rechne(mappe, ausfuehrer=bank.tabelle())["lauf"]
        return bank.aufrufe, lauf["knoten"][kette.KNOTEN_QA]["ausgaben"]["bestanden"]

    with pytest.MonkeyPatch.context() as frueher:
        frueher.setitem(kette.FASSUNGEN, kette.ART_QA, FASSUNG_ANFANG)
        assert rechne(False) == (["geometrie", "multipass", "render", "qa"], False)
        assert rechne(True) == ([], False), "auf der alten Fassung kommt das alte Urteil aus dem Speicher"
    assert rechne(True) == (["qa"], True), "nur die Prüfung läuft neu"
    assert rechne(False) == ([], True), "und nur einmal"


# ------------------------------------------------------------------------- Der Satz am Bild
def test_am_bild_steht_nicht_beurteilbar_mit_dem_satz_und_ohne_zahl(mappe, tmp_path, monkeypatch):
    stand = Pruefstand(tmp_path, monkeypatch, 1.7)
    urteil = stand.kette(stand.bild_von("richtig", UEBERALL))
    arbeitsgang.rechne(mappe, ausfuehrer=Bank(urteil).tabelle())
    monkeypatch.syspath_prepend(str(FLAECHE))
    import server
    (bild,) = server.sicht(mappe)["bilder"]
    assert (bild["zeichen"], bild["satz"]) == (
        "nicht-beurteilbar", f"{haustreue.KOPF[haustreue.UNSICHER]} {haustreue.GRUND_BODEN_UNKLAR}")
    assert bild["score"] is None, "eine Zahl ohne Urteil läse sich wie eines"
