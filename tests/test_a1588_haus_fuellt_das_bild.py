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

from aiimaging import abholer, arbeitsgang, bericht_pdf, glbbox, kameras, kette, projekt, seams, vorfuehrkette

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
    # Wie der Runner: Steht etwas neben dem Haus, das nicht dazugehört, folgt die Box des Hauses allein.
    allein = [{"box": [list(e) for e in kameras._box_um(haus)], "luecke_m": None, "weggelassen": 0,
               "aehnliche": 0}] if haus else []
    return kamera, kameras.haus_ins_bild(kamera, box, _strahlen(teile),
                                         gruppen=[*allein, *kameras.hausgruppen(haus or _boxen(teile, ""))])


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


# Beiwerk ohne Klasse und ohne sprechenden Namen, wie es in einem Büromodell steht.
BEIWERK = {
    "zaun": [_q(f"Zaun_{i}", *b) for i, b in enumerate([(-80, -80, 0, 80, -79.9, 1.8), (-80, 79.9, 0, 80, 80, 1.8),
                                                        (-80, -80, 0, -79.9, 80, 1.8), (79.9, -80, 0, 80, 80, 1.8)])],
    "vorplatz": [_q("Vorplatz", -20, -35, 0, 20, -5, .15)],
    "parkplatz": [_q("Zufahrt", -2, -60, 0, 2, -5, .1), _q("Parkplatz", -30, -90, 0, 30, -60, .1)],
    "gartenmauer": [_q("Mauer", -25, -22, 0, 25, -21.7, 2)],
    "stuetzmauer": [_q("Wand", -40, -22, 0, 40, -21.6, 3)],
    "tiefgarage": [_q("Halle", -40, -30, -4, 40, 30, -.6)],
}


def _zellen(lo, hi):
    return {(x, y): (lo[2], hi[2]) for x in range(math.floor(lo[0]), math.ceil(hi[0]))
            for y in range(math.floor(lo[1]), math.ceil(hi[1]))}


def _haus_aus(teile, boden=None):
    """Zellen und Boxen des Hauses aus Quadern, wie der Runner sie aus den Netzen liest."""
    boxen = [(a, b) for _, a, b in teile]
    zellen = [_zellen(a, b) for a, b in boxen]
    haus = kameras.hauszellen(zellen, boden=boden)
    return haus, kameras.hausboxen(zellen, boxen, haus)


@pytest.mark.parametrize("was", ["zaun", "vorplatz", "parkplatz", "gartenmauer", "tiefgarage"])
def test_zaun_vorplatz_und_zufahrt_sind_kein_haus(was):
    haus, boxen = _haus_aus([HAUS, *BEIWERK[was]], boden=lambda x, y: 0.0)
    assert set(haus) == set(_zellen(HAUS[1], HAUS[2]))
    assert all(lo[i] >= HAUS[1][i] and hi[i] <= HAUS[2][i] for lo, hi in boxen for i in range(3))


def test_ein_vorplatz_im_selben_netz_ist_auch_kein_haus():
    netz = {**_zellen((-20, -35, 0), (20, -5, .15)), **_zellen(HAUS[1], HAUS[2])}
    haus = kameras.hauszellen([netz])
    assert kameras.hausboxen([netz], [((-20, -35, 0), (20, 5, 9))], haus) == [([-7, -5, 0], [7, 5, 9])]


def test_dach_ohne_boden_und_vordach_gehoeren_zum_haus():
    waende = [_q("W", -7, -5, 0, 7, -4, 6), _q("W", -7, 4, 0, 7, 5, 6), _q("W", -7, -4, 0, -6, 4, 6),
              _q("W", 6, -4, 0, 7, 4, 6)]
    haus, boxen = _haus_aus([*waende, _q("Dach", -9, -7, 6, 9, 7, 6.3), _q("Terrasse", -7, 5, 0, 7, 12, .2)])
    assert set(haus) == set(_zellen((-9, -7, 0), (9, 7, 0))) and kameras._box_um(boxen) == ((-9, -7, 0), (9, 7, 6.3))


def test_was_nirgends_hoch_ist_bleibt_wie_es_ist():
    haus, boxen = _haus_aus([_q("Bank", 0, 0, 0, 3, 1, .5), _q("Beet", 5, 0, 0, 8, 2, .3)])
    assert len(boxen) == 2 and len(haus) == 9


def test_eine_lange_mauer_ist_nicht_das_haus():
    haus, boxen = _haus_aus([HAUS, *BEIWERK["stuetzmauer"]])
    assert set(haus) == set(_zellen(HAUS[1], HAUS[2])) and boxen == [([-7, -5, 0], [7, 5, 9])]
    allein, _ = _haus_aus(BEIWERK["stuetzmauer"])
    assert allein, "steht sonst nichts da, ist die Mauer das Bauwerk"


def test_das_haus_steht_auf_einem_gelaende_ohne_namen():
    haus, boxen = _haus_aus([HAUS, _q("Fläche", -60, -60, -.5, 60, 60, 0)])
    assert set(haus.values()) == {0} and boxen == [([-7, -5, 0], [7, 5, 9])]


# ------------------------------------------------------------------------------------------ Die Kamera, ohne Blender

@pytest.mark.parametrize("richtung", RICHTUNGEN)
@pytest.mark.parametrize("lage", ["teil_500m", "gruppen", "zwei_haeuser"])
def test_das_haus_fuellt_ein_viertel_und_ein_satz_sagt_wonach_sich_das_bild_richtet(lage, richtung):
    _, aus = _stelle(LAGEN[lage], richtung)
    befund = aus["haus_im_bild"]
    assert befund["anteil_vorher"] < 0.02 and befund["anteil"] >= kameras.HAUS_ANTEIL_MINDESTENS
    assert befund["genuegt"] and befund["nachgestellt"] and aus["kamera"]["vollstaendig"]
    assert ("mehrere ähnlich grosse Häuser" if lage == "zwei_haeuser" else "richtet sich nur nach dem Haus") \
        in befund["satz"]


@pytest.mark.parametrize("richtung", RICHTUNGEN)
@pytest.mark.parametrize("form", ["hang", "zwischen_nachbarn"])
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
    assert befund["satz"].startswith("Von Süden ist zu wenig vom Haus zu sehen")


def test_eine_kamera_die_genuegt_wird_nicht_noch_groesser_gestellt():
    """Näher ginge es; bestellt ist aber dasselbe Bild wie bisher, sobald das Haus ein Viertel füllt."""
    kamera, box = _satz([HAUS], "sSE")
    messen = _strahlen([HAUS])
    assert messen(kamera["auge"], kamera["blick_auf"], kamera["shift_mm"]) < 0.35
    assert kameras.haus_ins_bild(kamera, box, messen)["kamera"] is kamera


@pytest.mark.parametrize("neu, gilt", [(0.15, False), (0.169, False), (0.171, True)])
def test_die_neue_kamera_braucht_einen_klaren_vorsprung(neu, gilt):
    """Entscheid der Steuerung: mindestens 0,02 mehr Anteil, sonst bleibt die alte."""
    kamera, box = _satz(LAGEN["teil_500m"], "s")
    aus = kameras.haus_ins_bild(kamera, box, lambda auge, *_: 0.15 if auge == kamera["auge"] else neu,
                                gruppen=kameras.hausgruppen(_boxen(LAGEN["teil_500m"], "")))
    assert (aus["kamera"] is not kamera) == gilt
    assert aus["haus_im_bild"]["anteil"] == (neu if gilt else 0.15)


@pytest.mark.parametrize("richtung", RICHTUNGEN)
def test_der_turm_bleibt_ganz_im_bild_und_reicht_fuer_ein_urteil(richtung):
    turm = _boxen(FORMEN["turm"])
    _, aus = _stelle(FORMEN["turm"], richtung, turm)
    k = aus["kamera"]
    assert aus["haus_im_bild"]["anteil"] >= kameras.HAUS_ANTEIL_URTEIL and aus["haus_im_bild"]["richtung"] == richtung
    assert kameras.ecken_im_bild(k["auge"], k["blick_auf"], turm[0], shift_mm=k["shift_mm"], seitenverhaeltnis=1.0,
                                 brennweite_mm=k["brennweite_mm"])["passt"]


def test_eine_gewaehlte_richtung_wird_nur_gemessen():
    for teile, wort in ((VERSTELLT, "aus dieser Richtung fast nichts"), (FORMEN["turm"], "näher am Haus")):
        kamera, box = _satz(teile, "s")
        aus = kameras.haus_ins_bild(kamera, box, _strahlen(teile), nur_messen=True)
        assert aus["kamera"] is kamera and wort in aus["haus_im_bild"]["satz"]


def test_die_grenze_fuer_den_satz_ist_die_der_pruefung():
    from aiimaging import geometrie_qa
    assert kameras.HAUS_ANTEIL_URTEIL == geometrie_qa.ANTEIL_GEMESSEN_NIEDRIG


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


def test_das_protokoll_nennt_den_grund_neben_dem_bild_ohne_urteil(monkeypatch, mappe):  # noqa: F811
    monkeypatch.setattr(Werkbank, "qa", lambda self, **_: {"status": "ok", "bestanden": None, "begruendung": ZU_KLEIN,
                                                            "gesamtwert_anwendbar": False})
    rc, protokoll = _kette(monkeypatch, mappe, leer=set())
    assert rc == 0 and protokoll.count(KURZ_KLEIN) == 6


def test_sind_alle_richtungen_leer_sagt_die_kette_was_zu_tun_ist(monkeypatch, mappe):  # noqa: F811
    rc, protokoll = _kette(monkeypatch, mappe, leer=set(RICHTUNGEN))
    assert rc == 1 and "Standpunkt von Hand setzen" in protokoll and "Aus keiner Richtung" in protokoll


@pytest.mark.parametrize("gesetzt", [{"rahmung": "szene"}, {"kamera_huellbox": [[0, 0, 0], [8, 5, 3]]},
                                     {"deckungsgrad": 0.5}, {}])
def test_eine_gesetzte_rahmung_gilt_auch_in_der_vorfuehrkette(mappe, gesetzt):  # noqa: F811
    p = projekt.oeffne(mappe)["projekt"]
    p["einstellungen"] = {**(p.get("einstellungen") or {}), **gesetzt}
    _, standpunkte = vorfuehrkette.standpunkte(p, mappe)
    assert len(standpunkte) == 3
    assert {s["angaben"].get("rahmung") for s in standpunkte} == {None if gesetzt else kette.RAHMUNG_HAUS}


def test_wich_die_kamera_aus_heisst_das_bild_nach_der_gezeigten_richtung(monkeypatch, mappe, server):  # noqa: F811
    bank = Werkbank()

    def multipass(**kw):
        return {**bank.multipass(**kw), "kamera": {"haus_im_bild": {"richtung": "e", "satz": "Ein Satz."}}}
    tabelle = {**bank.tabelle(), kette.ART_MULTIPASS: multipass}
    r = arbeitsgang.rechne(mappe, ausfuehrer=tabelle, cache=None)
    b = server._bild_fuer_die_flaeche(r["projekt"]["bilder"][-1])
    assert b["standpunkt_vorgabe"] == "Kein Standpunkt bestellt — von Osten gerechnet." and b["standpunkt_richtung"] == "O"
    monkeypatch.setattr(kette, "AUSFUEHRER", tabelle)
    monkeypatch.setattr(kette, "render_ausfuehrer", lambda **_: bank.render)
    assert vorfuehrkette.fahre(mappe, varianten=2) == 0
    zeilen = [z for z in (mappe / vorfuehrkette.PROTOKOLLDATEI).read_text(encoding="utf-8").splitlines()
              if "| Bild " in z]
    assert len(zeilen) == 6 and all("(von Osten)" in z for z in zeilen)


def test_ein_leerer_standpunkt_von_hand_haelt_weiter_an(monkeypatch, mappe):  # noqa: F811
    pfad = mappe / projekt.PROJEKTDATEI
    d = json.loads(pfad.read_text(encoding="utf-8"))
    d.setdefault("einstellungen", {})["kamera"] = "e"
    pfad.write_text(json.dumps(d), encoding="utf-8")
    assert _kette(monkeypatch, mappe, leer={"e"})[0] == 1


# ----------------------------------------------------------------------------------------------- Die Sätze am Bild

ZU_KLEIN = ("Nicht beurteilbar — das Haus füllt nur 6.4 % des Bildes, weniger als 20 %; der Gesamtwert ist hier nicht "
            "anwendbar. Gemessen war: Score 0.31 < Schwelle 0.65.")
KURZ_KLEIN = "Das Haus füllt nur 6 % des Bildes. Ein Urteil gibt es ab 20 %."


def _eintrag(grund=ZU_KLEIN, *, urteil=None, anwendbar=False, **herkunft):
    return {"bild": "a.png", "geometrie_bestanden": urteil,
            "herkunft": {"grund": grund, "messung": {"gesamtwert_anwendbar": anwendbar}, **herkunft}}


@pytest.fixture(scope="module")
def server():
    import sys
    from pathlib import Path
    flaeche = str(Path(__file__).resolve().parents[1] / "oberflaeche")
    sys.path.insert(0, flaeche)
    try:
        import server as modul
        return modul
    finally:
        sys.path.remove(flaeche)


def test_ein_zu_kleines_haus_steht_als_kurzer_satz_da():
    assert bericht_pdf.kurzer_grund(_eintrag()) == KURZ_KLEIN
    knapp = bericht_pdf.kurzer_grund(_eintrag(ZU_KLEIN.replace("6.4 %", "20.0 %")))
    assert knapp.startswith("Das Haus füllt nur 20 %") and bericht_pdf.kurzer_grund(
        _eintrag(ZU_KLEIN.replace("6.4 %", "19.6 %"))).startswith("Das Haus füllt nur 19 %")


@pytest.mark.parametrize("lauf, wort", [
    ({}, "nicht eingeschaltet"), ({"qa": {"status": kette.STATUS_FEHLER}}, "nicht gelaufen oder gescheitert"),
    ({"qa": {"status": kette.STATUS_ABGEBROCHEN}}, "angehalten"),
    ({"qa": {"status": "ok", "ausgaben": {"bestanden": None, "begruendung": "Score 0.9 über der Schwelle."}}},
     "unvollständig")])
def test_jeder_grund_der_mappe_hat_einen_kurzen_satz(lauf, wort):
    """Die langen Sätze kommen aus ``arbeitsgang._urteil_zu``; ändert dort jemand den Wortlaut, fällt es hier auf."""
    from types import SimpleNamespace
    knoten = {"qa": SimpleNamespace(art=kette.ART_QA, eingaenge=["tiefe", "bild"])} if lauf else {}
    urteil, grund, _ = arbeitsgang._urteil_zu(SimpleNamespace(knoten=knoten), lauf, "bild")
    satz = bericht_pdf.kurzer_grund(_eintrag(grund, anwendbar=None))
    assert urteil is None and wort in satz and len(satz) <= 100 and "NICHT" not in satz


def test_ein_bild_mit_urteil_und_ein_entwurf_brauchen_keinen_grund():
    for urteil in (True, False):
        assert bericht_pdf.kurzer_grund(_eintrag("Score 0.9", urteil=urteil, anwendbar=True)) is None
    assert bericht_pdf.kurzer_grund({**_eintrag(), "entwurf": True}) is None


def test_ein_unbekannter_grund_wird_gekuerzt_und_ein_fehlender_benannt():
    kurz = "Ein neuer Grund. Und noch einer."
    assert bericht_pdf.kurzer_grund(_eintrag(kurz, anwendbar=None)) == kurz
    assert bericht_pdf.kurzer_grund(_eintrag(kurz + " Und mehr." * 20, anwendbar=None)) == "Ein neuer Grund."
    assert len(bericht_pdf.kurzer_grund(_eintrag("wort " * 90, anwendbar=None))) <= 160
    assert bericht_pdf.kurzer_grund({"bild": "a.png", "herkunft": None}) == "In der Mappe steht kein Grund."


def test_die_sicht_traegt_grund_satz_und_naeheren_standort(server):
    haus = {"satz": "Sechs Teile liegen weit weg.", "auge": [4.0, -56.0, 1.6], "blick_auf": [4.0, 4.0, 3.0]}
    b = server._bild_fuer_die_flaeche(_eintrag(haus_im_bild=haus))
    assert b["kurz"] == KURZ_KLEIN and b["standpunkt_satz"] == haus["satz"] and b["satz"] == ZU_KLEIN
    # 6,4 % auf 27 %: der Abstand schrumpft auf die Wurzel des Verhältnisses.
    assert b["naeher"]["ziel"] == [4.0, 4.0] and b["naeher"]["auge"][0] == 4.0
    assert b["naeher"]["auge"][1] == pytest.approx(4.0 - 60.0 * math.sqrt(0.064 / 0.27), abs=0.01)


@pytest.mark.parametrize("eintrag", [
    _eintrag("Score 0.9", urteil=True, anwendbar=True), _eintrag(haus_im_bild={"auge": [1, 2], "blick_auf": "x"}),
    _eintrag(haus_im_bild={"auge": [4.0, 0.0, 1.6], "blick_auf": [4.0, 4.0, 3.0]}), _eintrag(haus_im_bild="kaputt")])
def test_naeher_heran_fehlt_wo_es_nichts_zu_raten_gibt(server, eintrag):
    assert "naeher" not in server._bild_fuer_die_flaeche(eintrag)


def test_ein_fehlendes_bild_bekommt_keinen_grund_der_pruefung(server, tmp_path):
    b = server._bild_fuer_die_flaeche(_eintrag(), tmp_path)
    assert b["vorhanden"] is False and "kurz" not in b and "naeher" not in b


def test_der_grund_steht_im_bericht(mappe):  # noqa: F811
    from test_a1210_bericht_pdf import textauszug
    from test_a0846_verborgen import _png
    (mappe / "a.png").write_bytes(_png())
    p = projekt.oeffne(mappe)["projekt"]
    p["bilder"] = [_eintrag(haus_im_bild={"satz": "Ein Teil liegt weit weg."})]
    text = " ".join(" ".join(textauszug(bericht_pdf.baue(p, mappe))).split())
    assert "Warum: " + KURZ_KLEIN in text and "Standpunkt: Ein Teil liegt weit weg." in text
    assert "Urteil: nicht beurteilbar" in text
    assert text.index("Urteil: ") < text.index("Begründung: ") < text.index("Warum: ") < text.index("Standpunkt: ")


def test_ein_langer_grund_verdraengt_die_kurzen_saetze_im_bericht_nicht(mappe):  # noqa: F811
    from test_a1210_bericht_pdf import textauszug
    from test_a0846_verborgen import _png
    (mappe / "a.png").write_bytes(_png())
    p = projekt.oeffne(mappe)["projekt"]
    p["bilder"] = [_eintrag(haus_im_bild={"satz": "Ein Teil liegt weit weg."})]
    p["bilder"][0]["herkunft"]["grund"] += " Noch ein Messwert steht hier." * 300
    text = " ".join(" ".join(textauszug(bericht_pdf.baue(p, mappe))).split())
    assert "Warum: " + KURZ_KLEIN in text and "Standpunkt: Ein Teil liegt weit weg." in text
    assert "Herkunft Modell: " in text and "Marke: " in text


def test_die_mappe_haelt_fest_wo_die_kamera_stand_und_was_sie_tat(monkeypatch, mappe):  # noqa: F811
    bank, kamera = Werkbank(), {"auge": [1.0, 2.0, 3.0], "blick_auf": [0.0, 0.0, 1.0],
                                "haus_im_bild": {"satz": "Ein Satz.", "genuegt": False}}
    ereignisse = []

    def multipass(**kw):
        return {**bank.multipass(**kw), "kamera": kamera}
    r = arbeitsgang.rechne(mappe, ausfuehrer={**bank.tabelle(), kette.ART_MULTIPASS: multipass}, cache=None,
                           melder=ereignisse.append)
    assert r["projekt"]["bilder"][-1]["herkunft"]["haus_im_bild"] == {
        "satz": "Ein Satz.", "genuegt": False, "auge": [1.0, 2.0, 3.0], "blick_auf": [0.0, 0.0, 1.0]}
    # Der Satz kommt, bevor das Bildmodell beginnt.
    satz = next(i for i, e in enumerate(ereignisse) if e.get("hinweis") == "Ein Satz." and e["zu_klein"] is True)
    bild = next(i for i, e in enumerate(ereignisse)
                if e["art"] == "knoten_beginnt" and e["knotenart"] == kette.ART_RENDER)
    assert satz < bild


def test_der_laufstand_reicht_den_satz_an_die_seite(server):
    stand = server.Laufstand()
    stand.melde({"art": "knoten_fertig", "knoten": "m", "knotenart": "multipass", "status": "ok",
                 "hinweis": "Ein Satz.", "zu_klein": True})
    stand.melde({"art": "knoten_fertig", "knoten": "r", "knotenart": "render", "status": "ok"})
    erster, zweiter = stand.sicht()["fertige"]
    assert (erster["hinweis"], erster["zu_klein"]) == ("Ein Satz.", True) and "hinweis" not in zweiter


SEITENPROBE = r"""
(async function () {
  const warte = (ms) => new Promise((r) => setTimeout(r, ms)), el = (id) => document.getElementById(id);
  const aus = { block_sichtbar: true };
  try {
    for (let i = 0; i < 100 && el("rissblock").hidden; i++) await warte(50);
    await warte(200);
    const karte = document.querySelector("[data-bild='a.png']");
    const rahmen = karte.querySelector("img, .rahmen"), zeile = karte.querySelector(".standpunkt.haus");
    aus.karte = karte.innerText; aus.auflage = karte.querySelector(".auflage").innerText;
    aus.nach_bild = !!(rahmen.compareDocumentPosition(zeile) & Node.DOCUMENT_POSITION_FOLLOWING);
    aus.andere = document.querySelector("[data-bild='b.png']").querySelectorAll(".haus").length;
    zeile.querySelector("button").click();
    await warte(100);
    aus.felder = ["standortX", "standortY", "zielX", "zielY"].map((id) => el(id).value);
    aus.status = el("rissstatus").textContent; aus.fokus = document.activeElement.id;
    const stand = { laeuft: true, knotenart: "render", fertige: [
      { knotenart: "multipass", status: "ok", hinweis: "Das Haus steht zu klein.", zu_klein: true,
        naeher: { auge: [1, -12.5], ziel: [0, 0] } }] };
    zeigeLauf(stand); aus.lauf = el("laufhinweis").innerText;
    const weg = el("laufhinweis").querySelector("button");
    zeigeLauf(stand); aus.bleibt = weg.isConnected; weg.click();
    aus.lauffelder = ["standortX", "standortY"].map((id) => el(id).value);
    stand.fertige = []; zeigeLauf(stand); aus.lauf_leer = el("laufhinweis").hidden;
  } catch (e) { aus.fehler = String(e && e.stack || e); }
  const p = document.createElement("pre"); p.id = "a0849-probe"; p.hidden = true;
  p.textContent = JSON.stringify(aus); document.body.appendChild(p);
})();
"""


def test_auf_der_seite_steht_der_grund_am_bild_und_naeher_heran_fuellt_die_felder(server, monkeypatch):
    import test_a0849_standpunkt_anleitung as anleitung
    haus = {"satz": "Sechs Teile liegen weit weg.", "auge": [0.0, -60.0, 1.6], "blick_auf": [0.0, 0.0, 3.0]}
    bilder = [server._bild_fuer_die_flaeche(_eintrag(haus_im_bild=haus)),
              server._bild_fuer_die_flaeche({**_eintrag("Score 0.9", urteil=True, anwendbar=True), "bild": "b.png"})]
    leer = anleitung.mappe()
    monkeypatch.setattr(anleitung, "mappe", lambda: {**leer, "bilder": bilder})
    monkeypatch.setattr(anleitung, "PROBE", SEITENPROBE)
    m, anfragen = anleitung.fahre("naeher")
    assert m["auflage"] == "NICHT BEURTEILBAR · " + KURZ_KLEIN and ZU_KLEIN in m["karte"] and haus["satz"] in m["karte"]
    assert m["nach_bild"] and m["andere"] == 0
    assert m["felder"] == ["0,00", "-29,21", "0,00", "0,00"] and m["fokus"] == "rissuebernehmen"
    assert "Standpunkt übernehmen" in m["status"]
    assert not anleitung._einstellungen(anfragen), "gespeichert wird erst mit dem Knopf"
    assert m["lauf"].split("\n") == ["Das Haus steht zu klein.", "Näher heran"] and m["lauf_leer"]
    assert m["bleibt"] and m["lauffelder"] == ["1,00", "-12,50"]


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


def _am_rand(bericht):
    """Bildpunkte des Hauses am Bildrand; leer heisst, es ist nicht angeschnitten."""
    farben = {tuple(e["farbe_srgb_8bit"]) for e in bericht["material_id_tabelle"] if e["name"].startswith("Haus")}
    bild = Image.open(bericht["material_id_png"]).convert("RGB")
    b, h = bild.size
    rand = [(x, y) for x in range(b) for y in (0, h - 1)] + [(x, y) for y in range(h) for x in (0, b - 1)]
    return [p for p in rand if bild.getpixel(p) in farben]


@ohne_blender
@pytest.mark.parametrize("richtung", RICHTUNGEN)
@pytest.mark.parametrize("form", FORMEN)
def test_sechs_formen_fuellen_in_den_drei_richtungen_ein_viertel(tmp_path, form, richtung):
    bericht = _rechne(tmp_path, FORMEN[form], richtung, haus_gross=True)
    # Der Turm bleibt ganz im Bild und erreicht darum kein Viertel, aber genug für ein Urteil. Was ganz zu klein
    # wäre, ist nur so weit angeschnitten, bis es für ein Urteil genügt (A1714).
    befund = bericht["kamera"]["haus_im_bild"]
    flach = form in ("riegel", "pavillon", "hofhaus")
    assert _anteil(bericht) >= (0.20 if flach or form == "turm" else 0.25), befund
    assert befund["richtung"] == richtung
    assert bool(_am_rand(bericht)) == (kameras.SATZ_ANGESCHNITTEN in befund["satz"]) and (flach or not _am_rand(bericht))


@ohne_blender
@pytest.mark.parametrize("richtung", RICHTUNGEN)
def test_der_turm_ist_nicht_angeschnitten(tmp_path, richtung):
    assert not _am_rand(_rechne(tmp_path, FORMEN["turm"], richtung, haus_gross=True))


@ohne_blender
def test_wer_die_richtung_selbst_waehlt_behaelt_die_kamera_und_bekommt_den_satz(tmp_path):
    bericht = _rechne(tmp_path, FORMEN["turm"], "s")
    kamera, befund = bericht["kamera"], bericht["kamera"]["haus_im_bild"]
    assert not befund["nachgestellt"] and not befund["genuegt"] and kamera["kuerzel"] == "s"
    assert befund["satz"].startswith("Das Haus füllt nur 7 % des Bildes.")
    hinweis = kette._hinweis_zum_standpunkt(kette.ART_MULTIPASS, {"ausgaben": bericht})
    assert hinweis["zu_klein"] is True and hinweis["naeher"]["ziel"] == pytest.approx(kamera["blick_auf"][:2])
    assert _anteil(_rechne(tmp_path, FORMEN["turm"], "s", kamera_ausschnitt=False)) == _anteil(bericht)


@ohne_blender
@pytest.mark.parametrize("richtung", ["s", "nNW"])
@pytest.mark.parametrize("was", BEIWERK)
def test_mit_beiwerk_steht_das_haus_selbst_gross_und_ganz_im_bild(tmp_path, was, richtung):
    bericht = _rechne(tmp_path, [HAUS, *BEIWERK[was], GELAENDE], richtung, haus_gross=True)
    befund = bericht["kamera"]["haus_im_bild"]
    assert _anteil(bericht) >= 0.25 and befund["anteil"] == pytest.approx(_anteil(bericht), abs=0.03)
    assert befund["richtung"] == richtung and "ähnlich grosse" not in befund["satz"]
    assert not _am_rand(bericht)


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
@pytest.mark.parametrize("form", ["riegel", "turm", "zwischen_nachbarn", "pavillon"])
def test_dasselbe_haus_steht_mit_und_ohne_ferne_teile_gleich_da(tmp_path, form):
    """Entscheid der Steuerung: Der Riegel läuft nach Entscheid 75 über den Rand, der Turm bleibt ganz."""
    (tmp_path / "ohne").mkdir(), (tmp_path / "mit").mkdir()
    fern = [_q("Mast", 500, 0, 0, 501, 3, 4), _q("Trafo", -420, 300, 0, -417, 303, 3)]
    ohne = _rechne(tmp_path / "ohne", FORMEN[form], "s", haus_gross=True)
    mit = _rechne(tmp_path / "mit", [*FORMEN[form], *fern], "s", haus_gross=True)
    werte = [[w for n in ("auge", "blick_auf") for w in b["kamera"][n]] for b in (ohne, mit)]
    assert werte[0] == pytest.approx(werte[1], abs=0.05) and ohne["kamera"]["shift_y"] == pytest.approx(mit["kamera"]["shift_y"], abs=1e-4)
    assert mit["kamera"]["haus_im_bild"]["weggelassen"] >= 2


@ohne_blender
def test_der_schalter_aendert_keine_kamera_die_schon_genuegt(tmp_path):
    (tmp_path / "ohne").mkdir(), (tmp_path / "mit").mkdir()
    ohne = _rechne(tmp_path / "ohne", FORMEN["hang"], "sSE")
    mit = _rechne(tmp_path / "mit", FORMEN["hang"], "sSE", haus_gross=True)
    befund = mit["kamera"]["haus_im_bild"]
    assert mit["kamera"] == ohne["kamera"] and not befund["nachgestellt"] and befund["satz"] == ""
    # Bildpunkte und nicht Dateien: Blender schreibt Uhrzeit und Rechendauer ins PNG.
    bild = [Image.open(b["material_id_png"]).tobytes() for b in (ohne, mit)]
    assert bild[0] == bild[1]


@ohne_blender
def test_eine_verstellte_sicht_weicht_auch_in_blender_aus(tmp_path):
    bericht = _rechne(tmp_path, VERSTELLT, "s", haus_gross=True)
    assert _anteil(bericht) >= 0.25 and bericht["kamera"]["kuerzel"] == "e"
