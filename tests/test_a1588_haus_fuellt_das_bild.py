"""«Haus steht gross da» (A1588): Wählt die Visbox den Standpunkt, füllt das Haus mindestens 25 % des Bildes.

Befund vom Heim-PC (23.12.2026): Zwei echte Modelle bekamen kein Urteil, weil das Haus unter 20 % des Bildes
füllte, und ein Lauf brach ab, weil eine Kamera ins Leere sah. Die Kamera rahmte die Hüllbox aller Teile; ein
Mast am anderen Ende der Parzelle oder die Nachbarn zogen sie weg vom Haus.

Gezählt wird mit echtem Blender am fertigen Material-ID-Bild. Ohne Blender läuft dieselbe Rechnung mit
Strahlen gegen Quader.
"""
from __future__ import annotations

import json
import math

import pytest
from PIL import Image
from test_a1197_z_oben import _schreibe
from test_mappe_fuer_die_app import Werkbank, glb, mappe  # noqa: F401  (Fixtures)
from test_multipass import ohne_blender

from aiimaging import abholer, arbeitsgang, glbbox, kameras, kette, projekt, seams, vorfuehrkette

RICHTUNGEN = abholer.AUTO_RICHTUNGEN


def _q(name, x0, y0, z0, x1, y1, z1):
    """Ein Quader in Metern, Z oben; Süden ist minus y."""
    return name, (x0, y0, z0), (x1, y1, z1)


GELAENDE = _q("Gelaendeplatte", -150, -150, -.5, 150, 150, 0)
HAUS = _q("Haus", -7, -5, 0, 7, 5, 9)
FORMEN = {
    "turm": [_q("Haus", -10, -10, 0, 10, 10, 60), GELAENDE],
    "riegel": [_q("Haus", -40, -6, 0, 40, 6, 9), GELAENDE],
    "pavillon": [_q("Haus", -12, -8, 0, 12, 8, 3.5), GELAENDE],
    "hofhaus": [_q("Haus_S", -20, -20, 0, 20, -12, 9), _q("Haus_N", -20, 12, 0, 20, 20, 9),
                _q("Haus_W", -20, -12, 0, -12, 12, 9), _q("Haus_O", 12, -12, 0, 20, 12, 9), GELAENDE],
    "hang": [HAUS] + [_q(f"Gelaende_{i}", -60, -60 + i * 10, -12, 60, -50 + i * 10, i - 6) for i in range(12)],
    "zwischen_nachbarn": [HAUS, _q("IfcCivilElement_W", -34, -6, 0, -18, 6, 10),
                          _q("IfcCivilElement_O", 18, -6, 0, 34, 6, 10),
                          _q("IfcCivilElement_N", -8, 30, 0, 8, 42, 10), GELAENDE],
}
LAGEN = {
    "teil_500m": [HAUS, _q("Mast", 500, 0, 0, 501, 1, 4)],
    "gruppen": [HAUS] + [_q(f"Klein_{i}", x, y, 0, x + 3, y + 3, 2.5) for i, (x, y) in enumerate(
        [(200, 10), (204, 12), (-180, 90), (-176, 92), (30, -220), (300, 60)])],
    "zwei_haeuser": [_q("Haus_A", -67, -5, 0, -53, 5, 9), _q("Haus_B", 53, -5, 0, 67, 5, 9)],
    "weite_nachbarn": [HAUS, GELAENDE] + [_q(f"IfcCivilElement_{i}", x, y, 0, x + 12, y + 10, 8) for i, (x, y) in
                                          enumerate([(-140, -20), (120, 30), (-90, 110), (70, -130), (-120, -120)])],
}
VERSTELLT = [HAUS, GELAENDE, _q("IfcCivilElement_S", -40, -22, 0, 40, -9, 18)]


def _boxen(teile, wort="Haus"):
    return [(a, b) for n, a, b in teile if n.startswith(wort)]


def _satz(teile, richtung, box=None):
    lo, hi = box or kameras._box_um([(a, b) for n, a, b in teile if not n.startswith("Gelaende")])
    satz = kameras.kamerasatz((lo, hi), kuerzel=(richtung,), seitenverhaeltnis=1.0)
    return satz["kameras"][0], [list(lo), list(hi)]


def _strahlen(teile, raster=24):
    """``messen`` ohne Blender: Strahlen gegen Quader. Ein Teil zählt als Haus, wenn es so heisst."""
    def treffer(auge, r):
        nah, wer = math.inf, ""
        for name, lo, hi in teile:
            ein, aus = 1e-6, math.inf
            for i in range(3):
                if abs(r[i]) < 1e-12:
                    if not lo[i] <= auge[i] <= hi[i]:
                        ein = math.inf
                    continue
                a, b = sorted(((lo[i] - auge[i]) / r[i], (hi[i] - auge[i]) / r[i]))
                ein, aus = max(ein, a), min(aus, b)
            if ein <= aus and ein < nah:
                nah, wer = ein, name
        return wer

    def messen(auge, blick_auf, shift_mm):
        vor, rechts, oben = kameras._kamerabasis(auge, blick_auf)
        halb, n = kameras.SENSOR_BREITE_MM / 2 / kameras.BRENNWEITE_MM, 0
        for z in range(raster):
            for s in range(raster):
                u = (2 * (s + .5) / raster - 1) * halb
                v = (2 * (z + .5) / raster - 1) * halb + shift_mm / kameras.BRENNWEITE_MM
                n += treffer(auge, [vor[i] + u * rechts[i] + v * oben[i] for i in range(3)]).startswith("Haus")
        return n / raster ** 2
    return messen


def _stelle(teile, richtung, haus=None):
    kamera, box = _satz(teile, richtung)
    return kamera, kameras.haus_ins_bild(kamera, box, _strahlen(teile),
                                         gruppen=kameras.hausgruppen(haus or _boxen(teile, "")))


# ---------------------------------------------------------------------------------- Welche Teile das Haus sind

def test_ein_teil_500_m_weit_weg_gehoert_nicht_zum_haus():
    stufe = kameras.hausgruppen(_boxen(LAGEN["teil_500m"], ""))[-1]
    assert stufe["box"] == [[-7, -5, 0], [7, 5, 9]]
    assert (stufe["teile"], stufe["weggelassen"], stufe["aehnliche"]) == (1, 1, 0)
    assert stufe["luecke_m"] == pytest.approx(493.0)


def test_kleine_gruppen_ziehen_die_kamera_nicht_vom_haus_weg():
    stufe = kameras.hausgruppen(_boxen(LAGEN["gruppen"], ""))[-1]
    assert stufe["box"] == [[-7, -5, 0], [7, 5, 9]] and stufe["weggelassen"] == 6


def test_das_groessere_haus_gewinnt_und_bei_gleichstand_das_naehere_zur_mitte():
    klein, gross = ((-60, -5, 0), (-50, 5, 6)), ((50, -5, 0), (70, 5, 12))
    assert kameras.hausgruppen([klein, gross])[-1]["box"] == [list(map(float, e)) for e in gross]
    mitte, rand = ((-5, -5, 0), (5, 5, 9)), ((95, -5, 0), (105, 5, 9))
    ferner = ((-65, -5, 0), (-55, 5, 9))
    for reihe in ([mitte, rand, ferner], [ferner, rand, mitte]):
        stufe = kameras.hausgruppen(reihe)[-1]
        assert stufe["box"][0][0] == -5.0 and stufe["aehnliche"] == 2


def test_was_beisammensteht_bleibt_beisammen():
    assert kameras.hausgruppen(_boxen(FORMEN["hofhaus"])) == []
    assert kameras.hausgruppen([((0, 0, 0), (1, 1, 1))]) == kameras.hausgruppen([]) == []


def test_zwanzigtausend_teile_werden_in_kurzer_zeit_gruppiert():
    import time
    teile = [((i % 200 * .4, i // 200 * .4, 0), (i % 200 * .4 + .3, i // 200 * .4 + .3, 3)) for i in range(20000)]
    beginn = time.perf_counter()
    stufe = kameras.hausgruppen([*teile, ((900, 0, 0), (901, 1, 4))])[-1]
    assert stufe["weggelassen"] == 1 and stufe["teile"] == 20000
    assert time.perf_counter() - beginn < 20


# ------------------------------------------------------------------------------------------ Die Kamera, ohne Blender

@pytest.mark.parametrize("richtung", RICHTUNGEN)
@pytest.mark.parametrize("lage", ["teil_500m", "gruppen", "zwei_haeuser"])
def test_das_haus_fuellt_ein_viertel_und_ein_satz_sagt_wonach_sich_das_bild_richtet(lage, richtung):
    _, aus = _stelle(LAGEN[lage], richtung)
    befund = aus["haus_im_bild"]
    assert befund["anteil_vorher"] < 0.02 and befund["anteil"] >= kameras.HAUS_ANTEIL_MINDESTENS
    assert befund["genuegt"] and befund["nachgestellt"] and not befund["ausschnitt"]
    assert ("mehrere ähnlich grosse Häuser" if lage == "zwei_haeuser" else "richtet sich nur nach dem Haus") \
        in befund["satz"]


@pytest.mark.parametrize("richtung", RICHTUNGEN)
@pytest.mark.parametrize("form", ["pavillon", "riegel", "hofhaus"])
def test_wo_es_heute_reicht_bleibt_die_kamera_dieselbe(form, richtung):
    lang = _boxen(FORMEN[form])
    satz = kameras.kamerasatz(kameras._box_um(lang), kuerzel=(richtung,), seitenverhaeltnis=1.0, ausschnitt=True)
    kamera = satz["kameras"][0]
    vorher = json.dumps(kamera, sort_keys=True, default=str)
    aus = kameras.haus_ins_bild(kamera, kameras._box_um(lang), _strahlen(FORMEN[form]),
                                gruppen=kameras.hausgruppen(lang))
    assert aus["kamera"] is kamera and json.dumps(kamera, sort_keys=True, default=str) == vorher
    assert not aus["haus_im_bild"]["nachgestellt"] and aus["haus_im_bild"]["satz"] == ""


def test_steht_etwas_davor_kommt_das_bild_aus_einer_anderen_richtung():
    _, aus = _stelle(VERSTELLT, "s", _boxen(VERSTELLT))
    befund = aus["haus_im_bild"]
    assert befund["genuegt"] and befund["richtung"] not in RICHTUNGEN
    assert aus["kamera"]["kuerzel"] == befund["richtung"]
    assert befund["satz"].startswith("Von Süden steht etwas vor dem Haus")


def test_eine_kamera_die_genuegt_wird_nicht_noch_groesser_gestellt():
    """Näher ginge es; bestellt ist aber dasselbe Bild wie bisher, sobald das Haus ein Viertel füllt."""
    kamera, box = _satz([HAUS], "sSE")
    messen = _strahlen([HAUS])
    assert messen(kamera["auge"], kamera["blick_auf"], kamera["shift_mm"]) < 0.35
    assert kameras.haus_ins_bild(kamera, box, messen)["kamera"] is kamera


def test_die_ausweichrichtung_ist_nicht_das_bild_eines_anderen_standpunkts():
    """Nur von Süden verstellt: Am nächsten läge «sSE», doch dieses Bild rechnet die Vorgabe ohnehin."""
    kamera, box = _satz([HAUS], "s")

    def messen(auge, blick_auf, shift_mm):
        von_sueden = abs(auge[0]) < 3 and auge[1] < 0
        return 0.0 if von_sueden else 0.5
    befund = kameras.haus_ins_bild(kamera, box, messen)["haus_im_bild"]
    assert befund["richtung"] == "sSW"


def test_ist_nirgends_etwas_zu_sehen_bleibt_die_kamera_und_der_satz_nennt_den_naechsten_schritt():
    kamera, box = _satz([HAUS], "s")
    aus = kameras.haus_ins_bild(kamera, box, lambda *_: 0.0)
    assert aus["kamera"] is kamera and not aus["haus_im_bild"]["genuegt"]
    assert "Nächster Schritt: einen Standpunkt von Hand setzen." in aus["haus_im_bild"]["satz"]


def test_die_kamera_steht_auf_dem_gelaende_und_nicht_darunter():
    kamera, box = _satz(LAGEN["teil_500m"], "s")
    aus = kameras.haus_ins_bild(kamera, box, _strahlen([HAUS]), gruppen=kameras.hausgruppen(
        _boxen(LAGEN["teil_500m"], "")), boden=lambda x, y: 2.0)
    assert aus["kamera"]["auge"][2] == pytest.approx(2.0 + kameras.AUGENHOEHE_M)


def test_die_ausweichrichtung_kennt_die_drei_der_vorgabe():
    assert kameras.VORGABE_RICHTUNGEN == abholer.AUTO_RICHTUNGEN


# --------------------------------------------------------------------------- Nur die Vorgabe, nie ein Standpunkt von Hand

def _multipass_params(monkeypatch, mappe, **angaben):  # noqa: F811
    bank, gesehen = Werkbank(), []

    def multipass(*, knoten, eingaben, out_dir):
        gesehen.append(dict(knoten.params))
        return bank.multipass(knoten=knoten, eingaben=eingaben, out_dir=out_dir)
    arbeitsgang.rechne(mappe, ausfuehrer={**bank.tabelle(), kette.ART_MULTIPASS: multipass}, **angaben)
    return gesehen[0]


def test_ohne_standpunkt_stellt_die_visbox_das_haus_gross(monkeypatch, mappe):  # noqa: F811
    assert _multipass_params(monkeypatch, mappe)["rahmung"] == kette.RAHMUNG_HAUS
    p = projekt.oeffne(mappe)["projekt"]
    bild = p["bilder"][-1]
    # Eine Skizze auf dieses Bild rechnet von genau hier; ohne die Angabe läge ihre Tiefe daneben.
    assert projekt.standpunkt_des_bildes(p, bild["bild"])["rahmung"] == kette.RAHMUNG_HAUS


@pytest.mark.parametrize("angaben", [{"kamera": "s"}, {"auge": [10.0, 1.6, 12.0], "blick_auf": [4.0, 1.6, 2.0]}])
def test_ein_gesetzter_standpunkt_bleibt_wie_er_ist(monkeypatch, mappe, angaben):  # noqa: F811
    assert _multipass_params(monkeypatch, mappe, **angaben)["rahmung"] == "bauwerk"


def test_die_kette_gibt_den_schalter_nur_mit_der_vorgabe_weiter(monkeypatch, tmp_path):
    datei = _schreibe(tmp_path / "m.glb", [("Haus", (0, 0, 0), (4, 5, 6))])
    gesehen = []

    def naht(*a, **kw):
        gesehen.append(kw.get("haus_gross"))
        return {"status": "ok", "depth_png": "x"}
    monkeypatch.setattr(seams, "glb_zu_multipass", naht)
    for angaben in ({"kamera": "s", "rahmung": kette.RAHMUNG_HAUS}, {"kamera": "s"},
                    {"auge": [9., 9., 2.], "blick_auf": [0., 0., 2.], "rahmung": kette.RAHMUNG_HAUS}):
        graph = kette.baue_kette(glb_path=str(datei), up_axis="Y", prompt="ein Haus", **angaben)
        kette._fuehre_multipass(knoten=graph.knoten[kette.KNOTEN_MULTIPASS], out_dir=tmp_path,
                                eingaben=[{"glb_path": str(datei), "up_axis": "Y"}])
    assert gesehen == [True, None, None]


def test_der_schalter_steht_nur_mit_der_vorgabe_im_aufruf_an_blender(tmp_path):
    ohne = seams.baue_kommando_multipass("m.glb", tmp_path, up_axis="Y", kamera="s")
    mit = seams.baue_kommando_multipass("m.glb", tmp_path, up_axis="Y", kamera="s", haus_gross=True)
    assert "--haus-gross" not in ohne and [t for t in mit if t != "--haus-gross"] == ohne


# ------------------------------------------------------------------------------------- Kein Abbruch der Vorführkette

def _kette(monkeypatch, mappe, leer):  # noqa: F811
    bank = Werkbank()

    def multipass(*, knoten, eingaben, out_dir):
        r = bank.multipass(knoten=knoten, eingaben=eingaben, out_dir=out_dir)
        r["kamera"] = {"haus_im_bild": {"satz": "Ein Satz zum Standpunkt."}}
        if knoten.params.get("kamera") not in leer:
            return r
        return {**r, "status": kette.STATUS_FEHLER, "error": "kein Tiefenbild", "depth_png_fehler":
                "SchreibError: Tiefenbild enthält keinen einzigen Geometriepixel"}
    monkeypatch.setattr(kette, "AUSFUEHRER", {**bank.tabelle(), kette.ART_MULTIPASS: multipass})
    monkeypatch.setattr(kette, "render_ausfuehrer", lambda **_: bank.render)
    rc = vorfuehrkette.fahre(mappe, varianten=2)
    return rc, (mappe / vorfuehrkette.PROTOKOLLDATEI).read_text(encoding="utf-8")


def test_eine_leere_richtung_haelt_die_anderen_nicht_auf(monkeypatch, mappe):  # noqa: F811
    rc, protokoll = _kette(monkeypatch, mappe, leer={"sSE"})
    assert rc == 0, protokoll
    assert len(projekt.oeffne(mappe)["projekt"]["bilder"]) == 4
    assert protokoll.count("ausgelassen: Aus dieser Richtung ist nichts vom Modell zu sehen") == 1
    assert protokoll.count("Ein Satz zum Standpunkt.") == 2


def test_sind_alle_richtungen_leer_sagt_die_kette_was_zu_tun_ist(monkeypatch, mappe):  # noqa: F811
    rc, protokoll = _kette(monkeypatch, mappe, leer=set(RICHTUNGEN))
    assert rc == 1 and "Standpunkt von Hand setzen" in protokoll and "Aus keiner Richtung" in protokoll


def test_ein_leerer_standpunkt_von_hand_haelt_weiter_an(monkeypatch, mappe):  # noqa: F811
    pfad = mappe / projekt.PROJEKTDATEI
    d = json.loads(pfad.read_text(encoding="utf-8"))
    d.setdefault("einstellungen", {})["kamera"] = "e"
    pfad.write_text(json.dumps(d), encoding="utf-8")
    assert _kette(monkeypatch, mappe, leer={"e"})[0] == 1


# ------------------------------------------------------------------------------------------------ Mit echtem Blender

def _rechne(tmp_path, teile, richtung, **schalter):
    # Z oben → glTF (Y oben), dieselbe Rahmung wie auf dem Weg der Kette.
    datei = _schreibe(tmp_path / "m.glb", [(n, (a[0], a[2], -b[1]), (b[0], b[2], -a[1])) for n, a, b in teile])
    box = glbbox.rahmungsbox(datei, up_axis="Y")["box"]
    if box is not None:
        schalter["kamera_huellbox"] = box
    return seams.glb_zu_multipass(datei, tmp_path / "aus", up_axis="Y", aufloesung=128, samples=1, beauty=False,
                                  material_id=True, kamera=richtung, **schalter)


def _anteil(bericht):
    """Der Anteil des Bildes in den Kennfarben des Hauses."""
    farben = {f: n for n, f in Image.open(bericht["material_id_png"]).convert("RGB").getcolors(1 << 24)}
    return sum(farben.get(tuple(e["farbe_srgb_8bit"]), 0) for e in bericht["material_id_tabelle"]
               if e["name"].startswith("Haus")) / sum(farben.values())


@ohne_blender
@pytest.mark.parametrize("richtung", RICHTUNGEN)
@pytest.mark.parametrize("form", FORMEN)
def test_sechs_formen_fuellen_in_den_drei_richtungen_ein_viertel(tmp_path, form, richtung):
    bericht = _rechne(tmp_path, FORMEN[form], richtung, haus_gross=True)
    assert _anteil(bericht) >= 0.25, bericht["kamera"]["haus_im_bild"]
    assert bericht["kamera"]["haus_im_bild"]["richtung"] == richtung


@ohne_blender
@pytest.mark.parametrize("lage", LAGEN)
def test_die_vier_lagen_des_befunds_vorher_und_nachher(tmp_path, lage):
    (tmp_path / "ohne").mkdir(), (tmp_path / "mit").mkdir()
    ohne = _rechne(tmp_path / "ohne", LAGEN[lage], "s")
    mit = _rechne(tmp_path / "mit", LAGEN[lage], "s", haus_gross=True)
    assert _anteil(ohne) < 0.20 <= 0.25 <= _anteil(mit)
    # Aus dem Modell fällt nichts weg; nur die Rahmung ist eine andere.
    assert mit["material_id_tabelle"] == ohne["material_id_tabelle"]
    assert (mit["bbox"], mit["bbox_bauwerk"]) == (ohne["bbox"], ohne["bbox_bauwerk"])


@ohne_blender
def test_der_schalter_aendert_keine_kamera_die_schon_genuegt(tmp_path):
    (tmp_path / "ohne").mkdir(), (tmp_path / "mit").mkdir()
    ohne = _rechne(tmp_path / "ohne", FORMEN["hang"], "sSE")
    mit = _rechne(tmp_path / "mit", FORMEN["hang"], "sSE", haus_gross=True)
    befund = mit["kamera"].pop("haus_im_bild")
    assert mit["kamera"] == ohne["kamera"] and not befund["nachgestellt"]
    # Bildpunkte und nicht Dateien: Blender schreibt Uhrzeit und Rechendauer ins PNG.
    bild = [Image.open(b["material_id_png"]).tobytes() for b in (ohne, mit)]
    assert bild[0] == bild[1]


@ohne_blender
def test_eine_verstellte_sicht_weicht_auch_in_blender_aus(tmp_path):
    bericht = _rechne(tmp_path, VERSTELLT, "s", haus_gross=True)
    assert _anteil(bericht) >= 0.25 and bericht["kamera"]["kuerzel"] == "e"
