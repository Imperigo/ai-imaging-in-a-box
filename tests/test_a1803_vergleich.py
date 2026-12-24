"""A1803 · Vergleichstafel: Wege A bis E, Ablage, Wiederaufnahme, Regel und Tafel.

Geprüft wird das Werkzeug an seinem eigenen Befehl (``lauf.py rechne``) mit dem Ersatzmodell. Vor
ihm steht der echte Produktweg (``abholer.verarbeiter``); ersetzt ist nur Blender, durch eine
gezeichnete Szene. Ohne GPU, ohne Netz, alles synthetisch.
"""
from __future__ import annotations

import dataclasses
import json
import os
import re
import shutil
import signal
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
ORDNER = REPO / "werkzeuge" / "vergleich"
sys.path.insert(0, str(ORDNER))

import ersatz                                              # noqa: E402
import grundlage                                           # noqa: E402
import haeuser                                             # noqa: E402
import lauf                                                # noqa: E402
import messen                                              # noqa: E402
import regel                                               # noqa: E402
import tafel                                               # noqa: E402
import wege                                                # noqa: E402
from aiimaging import abholer, bildschreiben, kosmo_szene, render  # noqa: E402

B, H = 1024, 128
FARBEN = {"Gelaende_Wiese": (47, 255, 38), "Putz_Hell": (255, 38, 111), "Glas_Klar": (38, 255, 219)}


def _szene(x, y):
    if 300 <= x < 760 and 20 <= y < 100:
        return "Glas_Klar" if (x - 300) % 110 > 55 and 40 <= y < 80 else "Putz_Hell"
    return "Gelaende_Wiese" if y >= 70 else None


def _blender(glb, aus, **kw):
    """Steht für ``seams.glb_zu_multipass``: Haus mit Fenstern vor einer Wiese, gezeichnet."""
    assert Path(glb).read_bytes()[:4] == b"glTF" and kw["aufloesung"] == B and kw["hoehe"] == H
    aus = Path(aus)
    aus.mkdir(parents=True, exist_ok=True)
    schoen, kennung, tiefe = [], [], []
    for y in range(H):
        for x in range(B):
            s = _szene(x, y)
            schoen.append({"Putz_Hell": (200, 190, 175), "Glas_Klar": (50, 70, 95),
                           "Gelaende_Wiese": (80, 110, 50), None: (150, 180, 215)}[s])
            kennung.append(FARBEN.get(s, (0, 0, 0)))
            m = {"Putz_Hell": 20.0, "Glas_Klar": 20.2, None: None}.get(s, 60.0 - 50.0 * (y - 70) / (H - 70))
            tiefe.append(0.0 if m is None else 0.05 + 0.95 * (60.0 - m) / 50.0)
    bildschreiben.schreibe_farb_png(aus / "beauty_.png", schoen, B, H)
    bildschreiben.schreibe_farb_png(aus / "material_id.png", kennung, B, H)
    bildschreiben.schreibe_graustufen_png(aus / "tiefe_norm.png", tiefe, B, H, bittiefe=16)
    return {
        "status": "ok", "beauty_png": str(aus / "beauty_.png"), "depth_png": str(aus / "tiefe_norm.png"),
        "material_id_png": str(aus / "material_id.png"), "aufloesung": B, "hoehe": H,
        "depth_normalisierung": {"min_m": 10.0, "max_m": 60.0, "boden": 0.05,
                                 "konvention": "nah = hell (ControlNet); Hintergrund = 0."},
        "material_id_tabelle": [{"index": i, "name": n, "quelle": "material", "farbe_srgb_8bit": list(f)}
                                for i, (n, f) in enumerate(FARBEN.items())],
        "kamera": {"weg": "vorgegeben", "kuerzel": None, "fuellgrad": 0.5},
        "bbox": [[-40, -30, 0], [40, 50, 9]], "bbox_bauwerk": [[0, 0, 0], [11, 8, 9]]}


def _befehl(ziel, *mehr, seeds="0", haeuser_="satteldach"):
    return lauf.leser().parse_args(["rechne", "--ziel", str(ziel), "--modell", "ersatz", "--stimmung", "keine",
                                    "--seeds", seeds, "--haeuser", haeuser_, *mehr])


@pytest.fixture(autouse=True)
def _klein(monkeypatch):
    monkeypatch.setattr(grundlage, "BREITE", B)
    monkeypatch.setattr(grundlage, "HOEHE", H)


@pytest.fixture(scope="module")
def fertig(tmp_path_factory):
    """Ein ganzer Lauf: ein Haus, zwei Seeds, alle Wege."""
    ziel = tmp_path_factory.mktemp("vergleich")
    mp = pytest.MonkeyPatch()
    mp.setattr(grundlage, "BREITE", B)
    mp.setattr(grundlage, "HOEHE", H)
    try:
        rc = lauf.befehl_rechne(_befehl(ziel, seeds="0,1"), _multipass=_blender)
    finally:
        mp.undo()
    ordner = [p for p in ziel.iterdir() if p.is_dir()]
    assert len(ordner) == 1
    return rc, ordner[0]


def _zellen(ordner, haus="satteldach", seeds=(0, 1), weg_namen="ABCDE"):
    return [lauf.lies_zelle(ordner, haus, s, w) for s in seeds for w in weg_namen]


def _grund(ordner):
    return lauf.grundlage_des_hauses(ordner, "satteldach")[0]


def _alles(ordner) -> dict:
    return {p.relative_to(ordner).as_posix(): p.read_bytes() for p in ordner.rglob("*")
            if p.is_file() and p.name not in ("tafel.html", "lauf.sperre")}


# ================================================================ Satz 1: die Wege

def test_die_wege_heissen_wie_im_auftrag_und_f_steht_auf_der_tafel(fertig):
    assert list(wege.WEGE) == ["A", "B", "C", "D", "E"]
    text = (fertig[1] / "tafel.html").read_text(encoding="utf-8")
    assert "Normalen" in text and "entfällt" in text
    for titel, _ in wege.WEGE.values():
        assert titel in text


def test_c_ist_wort_fuer_wort_der_auftrag_des_produkts(fertig, tmp_path):
    """Derselbe Produktweg ohne ausgeschriebene Schalter (nur «Variante») bestellt dasselbe."""
    ordner = fertig[1]
    grund = _grund(ordner)
    fremd = json.loads((Path(grund["ordner"]) / "auftrag" / "bestellung.json").read_text(encoding="utf-8"))
    fremd["vis"] = {"backbone": fremd["vis"]["backbone"], "variante": True}
    gefangen = []

    class Halt(Exception):
        pass

    def fange(a, **_):
        gefangen.append(a)
        raise Halt

    (tmp_path / "haus.glb").write_bytes(haeuser.satteldach())
    verarbeite = abholer.verarbeiter(out_wurzel=str(tmp_path / "aus"), seeds=(0,), nullprobe=False,
                                     _multipass=_blender, _rendere=fange)
    with pytest.raises(Halt):
        verarbeite({"job_id": "x", "verzeichnis": str(tmp_path), "modell": str(tmp_path / "haus.glb"),
                    "szene": kosmo_szene.lies_szene(fremd, streng=False), "hochachse": "Y", "ausgabe": None})
    heute = dataclasses.asdict(gefangen[0])
    c = dataclasses.asdict(wege.auftrag("C", grund, 0, "x.png")[0])
    pfade = ("depth_png", "beauty_png", "umriss_halten_png")
    assert {k: v for k, v in heute.items() if k not in (*pfade, "ausgabe_png")} == \
           {k: v for k, v in c.items() if k not in (*pfade, "ausgabe_png")}
    for k in pfade:
        assert Path(heute[k]).read_bytes() == Path(c[k]).read_bytes(), k
    assert c["umriss_halten_png"] and c["bildeingang_staerke"] == 0.7


def test_a_und_b_unterscheiden_sich_von_c_nur_um_das_was_sie_ausmacht(fertig):
    grund = _grund(fertig[1])
    a, b, c = (dataclasses.asdict(wege.auftrag(w, grund, 1, "x.png")[0]) for w in "ABC")
    ohne = {"beauty_png": None, "bildeingang_staerke": None, "umriss_halten_png": None}
    assert b == {**c, **ohne}
    assert a == {**b, "controlnet_staerke": 0.0}
    assert c["controlnet_staerke"] == 0.8


def test_das_produkt_sperrt_a_und_b_weiter(fertig):
    grund = _grund(fertig[1])
    for weg in wege.GEGENPROBE:
        a = wege.auftrag(weg, grund, 0, str(fertig[1] / "nie.png"))[0]
        erg = render.rendere(a, modell=lambda p: pytest.fail("darf nicht rechnen"))
        assert erg["status"] == render.STATUS_ABGELEHNT
        assert render.masstreue_satz_ohne_beauty() in erg["maengel"]


def test_a_haengt_nicht_an_tiefe_und_grundrender_b_schon(fertig):
    bilder = {z["weg"]: (z["ordner"] / "bild.png").read_bytes() for z in _zellen(fertig[1], seeds=(0,), weg_namen="ABC")}
    assert len(set(bilder.values())) == 3
    p = {z["weg"]: z["lauf"] for z in _zellen(fertig[1], seeds=(0,), weg_namen="ABC")}
    assert p["A"]["ruf"] == p["B"]["ruf"] == "direkt" and p["C"]["ruf"] == "render.rendere"
    assert p["C"]["modus_gerechnet"] == render.MODUS_BILD_UND_TIEFE
    assert p["A"]["modus_gerechnet"] == render.MODUS_TXT2IMG


def test_d_und_e_sind_ohne_a1802_nicht_gerechnet_und_kein_fehlschlag(fertig):
    if grundlage.linien_da():
        pytest.skip("A1802 ist eingespielt")
    rc, ordner = fertig
    assert rc == lauf.FERTIG
    for z in _zellen(ordner, weg_namen="DE"):
        assert z["status"] == "nicht_gerechnet" and "A1802" in z["grund"]


@dataclasses.dataclass(frozen=True)
class _Schalter:
    linien_png: str | None = None
    linien_staerke: float = 0.0
    haus_halten_png: str | None = None
    haus_halten: float = 0.0


def test_d_und_e_bestellen_die_schalter_aus_a1802(fertig, monkeypatch, tmp_path):
    grund = dict(_grund(fertig[1]), a1802={"linien": "l.png", "haus_halten": "h.png", "grund": None})
    monkeypatch.setattr(render, "Bildwegschalter", _Schalter, raising=False)
    gesehen = {}

    def rendere(a, *, modell, bildweg):
        gesehen[weg] = (a, bildweg)
        Path(a.ausgabe_png).write_bytes(b"x")
        return {"status": "ok", "bild_png": a.ausgabe_png, "modus_gerechnet": render.MODUS_BILD_UND_TIEFE,
                "parameter": {"bildweg": dataclasses.asdict(bildweg), "prompt": a.prompt}}

    monkeypatch.setattr(render, "rendere", rendere)
    for weg in "DE":
        wege.rechne(weg, grund, 0, tmp_path / f"{weg}.png", None)
    c = wege.auftrag("C", grund, 0, str(tmp_path / "D.png"))[0]
    assert gesehen["D"] == (c, _Schalter("l.png", wege.LINIEN_STAERKE))
    a, s = gesehen["E"]
    assert a == dataclasses.replace(c, umriss_halten_png=None, ausgabe_png=str(tmp_path / "E.png"))
    assert s == _Schalter("l.png", wege.LINIEN_STAERKE, "h.png", wege.HAUS_HALTEN)


def test_schalter_ohne_beleg_im_ergebnis_sind_ein_fehlschlag(fertig, monkeypatch, tmp_path):
    grund = dict(_grund(fertig[1]), a1802={"linien": "l.png", "haus_halten": None, "grund": "Haus und Boden gleich"})
    monkeypatch.setattr(render, "Bildwegschalter", _Schalter, raising=False)
    monkeypatch.setattr(render, "rendere", lambda a, **_: {
        "status": "ok", "bild_png": a.ausgabe_png, "modus_gerechnet": render.MODUS_BILD_UND_TIEFE, "parameter": {}})
    with pytest.raises(wege.WegError, match="nicht belegt"):
        wege.rechne("D", grund, 0, tmp_path / "x.png", None)
    with pytest.raises(wege.WegFehlt, match="Haus und Boden gleich"):
        wege.auftrag("E", grund, 0, "x.png")


def test_ein_anders_gerechneter_modus_ist_ein_fehlschlag(fertig, tmp_path):
    def falsch(p):
        return dict(ersatz.bildmodell(p), modus_gerechnet=render.MODUS_IMAGE_EDIT)
    for weg in "BC":
        with pytest.raises(wege.WegError):
            wege.rechne(weg, _grund(fertig[1]), 0, tmp_path / f"{weg}.png", falsch)


# ================================================================ Satz 2: gleiche Eingaben

def test_grundrender_kamera_prompt_seed_und_schritte_sind_gleich_und_belegt(fertig):
    zellen = [z for z in _zellen(fertig[1]) if z["status"] == "ok"]
    assert len(zellen) == 6
    for feld in ("glb", "grundrender", "tiefe", "kamera", "prompt"):
        assert len({z["lauf"]["pruefsummen"][feld] for z in zellen}) == 1, feld
    assert {z["lauf"]["schritte_bestellt"] for z in zellen} == {wege.SCHRITTE}
    for z in zellen:
        assert z["lauf"]["seed"] == z["seed"] == z["lauf"]["einstellungen"]["seed"]
        assert z["lauf"]["prompt"] == z["lauf"]["einstellungen"]["prompt"]
        assert z["lauf"]["pruefsummen"]["bild"] == grundlage.datei_sha(z["ordner"] / "bild.png")
    assert tafel.gleichheit(zellen)[0] is True


def test_die_tafel_sagt_wenn_die_eingaben_nicht_gleich_sind(fertig):
    zellen = [z for z in _zellen(fertig[1]) if z["status"] == "ok"]
    zellen[1]["lauf"]["pruefsummen"]["prompt"] = "0" * 64
    gleich, satz = tafel.gleichheit(zellen)
    assert gleich is False and "prompt" in satz


def test_der_prompt_kommt_nur_aus_der_glb_und_steht_bei_jedem_bild(fertig):
    plan = json.loads((fertig[1] / "plan.json").read_text(encoding="utf-8"))
    eigen = plan["haeuser"]["satteldach"]["prompt"]
    assert eigen == haeuser.prompt_aus_glb(haeuser.satteldach(), haeuser.HAEUSER["satteldach"]["form"])
    assert "light plaster" in eigen and "chimney" in eigen
    text = (fertig[1] / "tafel.html").read_text(encoding="utf-8")
    assert text.count(f"{eigen}</p>") == 6


def test_kein_text_nennt_ein_dach(fertig):
    """Das Wort «roof» liess das Modell ein Schrägdach auf ein Flachdach malen (Fehlbild vom 24.12.2026)."""
    for name, h in haeuser.HAEUSER.items():
        assert not re.search("roof|dach|gable", haeuser.prompt_aus_glb(h["bau"](), h["form"]), re.I), name
    fremd = {"materials": [{"name": "Dach_Blech"}, {"name": "Fassade_Holz"}], "nodes": []}
    js = json.dumps(fremd).encode()
    text = haeuser.prompt_aus_glb(b"glTF" + bytes(8) + len(js).to_bytes(4, "little") + b"JSON" + js, "house")
    assert "Fassade Holz" in text and "Dach" not in text
    for z in _zellen(fertig[1], weg_namen="ABC"):
        assert "roof" not in z["lauf"]["prompt"].lower(), "auch nicht im Text, der beim Modell ankommt"


# ================================================================ Bild und Messung getrennt

def _verboten(*_):
    raise AssertionError("dieses Modell darf hier nicht geladen werden")


def test_eine_geaenderte_bauteilsuche_laesst_die_bilder_stehen(tmp_path, monkeypatch):
    a = _befehl(tmp_path, "--wege", "A,C")
    assert lauf.befehl_rechne(a, _multipass=_blender) == lauf.FERTIG
    ordner = next(p for p in tmp_path.iterdir())
    bilder = {p: p.read_bytes() for p in ordner.glob("bilder/**/*") if p.is_file()}
    echt = messen.quelltexte
    neu = tmp_path.parent / f"{tmp_path.name}-bauteilsuche.py"
    neu.write_text("# geändert", encoding="utf-8")
    monkeypatch.setattr(messen, "quelltexte", lambda teil: echt(teil) + ([str(neu)] if teil == "pruefung" else []))
    monkeypatch.setattr(lauf, "_lade_bildmodell", _verboten)
    monkeypatch.setattr(lauf, "_lade_tiefenmodell", _verboten)
    monkeypatch.setattr(lauf, "pruefe_karte", _verboten)
    alt = lauf.lies_zelle(ordner, "satteldach", 0, "C")["messung"]
    assert alt["status"] == "fehler" and "lauf.py pruefe" in alt["grund"], "ein alter Befund gilt nicht als heutiger"
    assert lauf.main(["tafel", str(ordner)]) == lauf.MIT_FEHLERN
    assert lauf.main(["pruefe", str(ordner)]) == lauf.FERTIG
    ort = lauf.lies_zelle(ordner, "satteldach", 0, "C")["ordner"]
    assert sorted(p.name for p in ort.glob("*-0*.json")) == ["messung-01.json", "pruefung-01.json", "pruefung-02.json"]
    assert all(p.read_bytes() == b for p, b in bilder.items())
    assert lauf.befehl_rechne(a, _multipass=_verboten) == lauf.FERTIG and len(list(tmp_path.iterdir())) == 1


TABELLENTEIL = """GRENZE = 3
ANDERES = 1


def _hilf(x):
    return x < GRENZE


def plane_bauteile(objekte):
    return [o for o in objekte if _hilf(o)]


def daecher_vermessen(tabelle, flaechen):
    pass


def suche(bild):
    return ANDERES
"""


def test_eine_veraltete_bauteiltabelle_heisst_nie_ok(tmp_path, monkeypatch):
    """Die Tabelle entsteht im Blender-Durchgang aus derselben Datei: Ändert sich dieser Teil, sagt es die Tafel."""
    datei = tmp_path / "bauteilsuche.py"
    datei.write_text(TABELLENTEIL, encoding="utf-8")
    echt = lauf.tabellenquelle
    monkeypatch.setattr(lauf, "tabellenquelle", lambda: echt(datei))
    a = _befehl(tmp_path / "z", "--wege", "C")
    assert lauf.befehl_rechne(a, _multipass=_blender) == lauf.FERTIG
    ordner = next((tmp_path / "z").iterdir())
    datei.write_text(TABELLENTEIL.replace("ANDERES = 1", "ANDERES = 2").replace("return ANDERES", "return 7"),
                     encoding="utf-8")
    assert lauf.main(["pruefe", str(ordner)]) == lauf.FERTIG, "nur die Suche ist neu"
    for alt, neu in (("GRENZE = 3", "GRENZE = 4"), ("x < GRENZE", "x > GRENZE"), ("    pass", "    return 1")):
        datei.write_text(TABELLENTEIL.replace(alt, neu), encoding="utf-8")
        assert lauf.main(["pruefe", str(ordner)]) == lauf.MIT_FEHLERN, alt
        z = lauf.lies_zelle(ordner, "satteldach", 0, "C")
        assert z["status"] == "ok" and z["messung"]["status"] == "fehler", "das Bild bleibt, der Befund gilt nicht"
        assert "älteren Stand der Bauteilsuche" in (ordner / "tafel.html").read_text(encoding="utf-8")


def test_ein_lauf_ohne_angabe_zur_tabelle_gilt_als_stand_von_runde_3(fertig, tmp_path, monkeypatch):
    kopie = tmp_path / "k"
    shutil.copytree(fertig[1], kopie)
    for p in kopie.glob("grundlagen/*/versuch-*/tabelle.json"):
        p.unlink()
    monkeypatch.setattr(lauf, "tabellenquelle", lambda: lauf.TABELLE_OHNE_ANGABE)
    assert lauf.tabelle_veraltet(kopie, "satteldach") is None
    monkeypatch.setattr(lauf, "tabellenquelle", lambda: "neu")
    assert lauf.tabelle_veraltet(kopie, "satteldach")


def test_die_pruefsumme_der_bilder_kennt_die_bauteilsuche_nicht(tmp_path, monkeypatch):
    for ort in ("src/aiimaging", "werkzeuge/vergleich"):
        shutil.copytree(REPO / ort, tmp_path / ort, ignore=shutil.ignore_patterns("__pycache__"))
    monkeypatch.setattr(lauf, "WURZEL", tmp_path)
    monkeypatch.setattr(lauf, "HIER", tmp_path / "werkzeuge" / "vergleich")
    vorher = lauf.bildquellen()
    for name in messen.NUR_PRUEFUNG:
        (tmp_path / "src/aiimaging" / name).write_text("# anders", encoding="utf-8")
        assert lauf.bildquellen() == vorher, name
    for name in ("render.py", "kosmo_szene.py", "runners/blender_depth_stage.py"):
        with open(tmp_path / "src/aiimaging" / name, "a", encoding="utf-8") as f:
            f.write("# anders")
        neu = lauf.bildquellen()
        assert neu != vorher, name
        vorher = neu


def test_nur_karte_laesst_die_pruefung_fuer_spaeter(tmp_path, monkeypatch):
    def voll(art):
        raise RuntimeError("Karte belegt")
    monkeypatch.setattr(messen, "pruefe_bild", _verboten)
    a, echt = _befehl(tmp_path, "--wege", "A,C", "--nur-karte"), lauf._lade_tiefenmodell
    monkeypatch.setattr(lauf, "_lade_tiefenmodell", voll)
    assert lauf.befehl_rechne(a, _multipass=_blender) == lauf.MIT_FEHLERN, "ohne Form ist die Karte nicht fertig"
    monkeypatch.setattr(lauf, "_lade_tiefenmodell", echt)
    assert lauf.befehl_rechne(a, _multipass=_blender) == lauf.FERTIG
    ordner = next(p for p in tmp_path.iterdir())
    assert "Bildprüfung: noch offen" in (ordner / "tafel.html").read_text(encoding="utf-8")
    monkeypatch.undo()
    assert lauf.main(["pruefe", str(ordner)]) == lauf.FERTIG
    assert lauf.lies_zelle(ordner, "satteldach", 0, "C")["messung"]["status"] == "ok"


# ================================================================ Satz 3: Ablage

def test_je_bild_liegt_alles_in_einem_ordner_mit_datum(fertig):
    ordner = fertig[1]
    assert re.fullmatch(r"\d{8}-\d{6}-vergleich", ordner.name)
    for z in _zellen(ordner, weg_namen="ABC"):
        assert {p.name for p in z["ordner"].iterdir()} == {"beginn.json", "bild.png", "lauf.json", "messung-01.json",
                                                        "pruefung-01.json"}
        for feld in ("einstellungen", "seed", "pruefsummen", "beginn", "ende", "dauer_s", "speicher", "versionen"):
            assert z["lauf"][feld] is not None, feld
        assert z["lauf"]["speicher"]["arbeitsspeicher_spitze_mib"] > 0
        assert set(z["messung"]["geometrie"]) == {"tiefe", "zwei_tore", "kanten", "fenster", "bauteile"}
        assert set(z["messung"]["bildqualitaet"]) == {"haus", "umgebung"}


def test_kein_plattenpfad_in_den_eintraegen(fertig):
    for p in fertig[1].glob("bilder/**/*.json"):
        text = p.read_text(encoding="utf-8")
        assert str(fertig[1]) not in text and str(Path.home()) + "/" not in text, p.name
    assert str(fertig[1]) not in (fertig[1] / "tafel.html").read_text(encoding="utf-8")


def test_ein_gescheitertes_bild_bleibt_mit_grund_und_wird_begrenzt_wiederholt(tmp_path, monkeypatch):
    rufe = []

    def kaputt(p):
        if p["modus"] == render.MODUS_BILD_UND_TIEFE:
            rufe.append(1)
            raise RuntimeError("Karte voll")
        return ersatz.bildmodell(p)

    monkeypatch.setattr(lauf, "_lade_bildmodell", lambda art: kaputt)
    a = _befehl(tmp_path, "--wege", "A,C")
    for erwartet in (1, 2, 2):
        assert lauf.befehl_rechne(a, _multipass=_blender) == lauf.MIT_FEHLERN
        assert len(rufe) == erwartet
    ordner = next(p for p in tmp_path.iterdir())
    z = lauf.lies_zelle(ordner, "satteldach", 0, "C")
    assert z["status"] == "fehler" and "Karte voll" in z["grund"] and z["fehlschlaege"] == 2
    text = (ordner / "tafel.html").read_text(encoding="utf-8")
    assert "Gescheitert" in text and "Karte voll" in text


@pytest.mark.parametrize("stelle, was", [("_lade_bildmodell", "Bildmodell"), ("_lade_tiefenmodell", "Tiefenschätzer")])
def test_laesst_sich_ein_modell_nicht_laden_gibt_es_die_tafel_mit_grund(tmp_path, monkeypatch, stelle, was):
    echt = getattr(lauf, stelle)

    def voll(art):
        raise RuntimeError("Karte belegt: 20 GB fehlen")
    monkeypatch.setattr(lauf, stelle, voll)
    a = _befehl(tmp_path, "--wege", "A,C")
    for _ in range(3):
        assert lauf.befehl_rechne(a, _multipass=_blender) == lauf.MIT_FEHLERN
    ordner = next(p for p in tmp_path.iterdir())
    assert f"{was} nicht geladen: RuntimeError: Karte belegt" in (ordner / "tafel.html").read_text(encoding="utf-8")
    monkeypatch.setattr(lauf, stelle, echt)                # Karte wieder frei: derselbe Befehl, kein Versuch verloren
    assert lauf.befehl_rechne(a, _multipass=_blender) == lauf.FERTIG
    assert "nicht geladen" not in (ordner / "tafel.html").read_text(encoding="utf-8")
    assert [lauf.lies_zelle(ordner, "satteldach", 0, w)["fehlschlaege"] for w in "AC"] == [0, 0]


def test_ein_alter_ladefehler_gilt_nach_geglueckten_laden_nicht_mehr(tmp_path):
    def voll():
        raise RuntimeError("Karte belegt")
    with pytest.raises(lauf.NichtGeladen):
        lauf._lade(tmp_path, lauf.BILDMODELL, voll, lauf.Halt())
    assert "Karte belegt" in lauf.ladefehler(tmp_path, lauf.BILDMODELL)
    assert lauf.ladefehler(tmp_path, lauf.SCHAETZER) is None
    lauf._lade(tmp_path, lauf.BILDMODELL, object, lauf.Halt())
    assert lauf.ladefehler(tmp_path, lauf.BILDMODELL) is None


@pytest.mark.parametrize("a1802, ausgang", [(True, lauf.MIT_FEHLERN), (False, lauf.FERTIG)])
def test_d_und_e_ohne_linienbild_sind_mit_a1802_ein_mangel(a1802, ausgang):
    z = {"status": "nicht_gerechnet", "messung": None}
    assert lauf._abschluss([z], {"a1802_da": a1802}) == ausgang


def test_eine_gescheiterte_grundlage_bleibt_mit_grund(tmp_path):
    def nichts(*a, **k):
        raise RuntimeError("Blender endete mit Code 1")
    a = _befehl(tmp_path)
    for _ in range(3):
        assert lauf.befehl_rechne(a, _multipass=nichts) == lauf.MIT_FEHLERN
    ordner = next(p for p in tmp_path.iterdir())
    assert len(list(ordner.glob("grundlagen/satteldach/versuch-*/fehler.json"))) == lauf.VERSUCHE
    assert "Blender endete mit Code 1" in (ordner / "tafel.html").read_text(encoding="utf-8")


def test_eine_veraenderte_grundlage_wird_nicht_verwendet(fertig, tmp_path):
    kopie = tmp_path / "k"
    shutil.copytree(fertig[1], kopie)
    beauty = Path(_grund(kopie)["auftrag"]["beauty_png"])
    assert kopie in beauty.parents, "nach einem Umzug zeigen die Pfade in den neuen Ordner"
    beauty.write_bytes(beauty.read_bytes() + b"x")
    with pytest.raises(grundlage.GrundlageError):
        _grund(kopie)


def test_neu_legt_einen_zweiten_ordner_an_und_laesst_den_ersten_stehen(fertig, tmp_path):
    kopie = tmp_path / fertig[1].name
    shutil.copytree(fertig[1], kopie)
    vorher = _alles(kopie)
    plan, dateien = lauf.baue_plan(_befehl(tmp_path, seeds="0,1"))
    assert lauf.finde_oder_lege_an(tmp_path, plan, dateien, neu=False) == kopie
    zweiter = lauf.finde_oder_lege_an(tmp_path, plan, dateien, neu=True)
    dritter = lauf.finde_oder_lege_an(tmp_path, plan, dateien, neu=True)
    assert len({kopie, zweiter, dritter}) == 3 and _alles(kopie) == vorher


def test_andere_einstellung_ist_ein_anderer_lauf(tmp_path):
    plaene = [lauf.baue_plan(_befehl(tmp_path, *m))[0] for m in ((), ("--samples", "64"), ("--haus-halten", "0.25"))]
    assert len({p["fingerabdruck"] for p in plaene}) == 3


def test_die_haltedauer_aus_der_vorprobe_kommt_bei_e_an(tmp_path, monkeypatch):
    a = _befehl(tmp_path, "--haus-halten", "0.25", "--wege", "C")
    lauf.befehl_rechne(a, _multipass=_blender)
    grund = dict(_grund(next(tmp_path.iterdir())), a1802={"linien": "l.png", "haus_halten": "h.png", "grund": None})
    monkeypatch.setattr(render, "Bildwegschalter", _Schalter, raising=False)
    assert wege.auftrag("E", grund, 0, "x.png")[1]["haus_halten"] == 0.25


# ================================================================ Satz 4: Unterbrechen, Karte

def test_halt_an_jedem_bild_und_derselbe_befehl_setzt_fort(tmp_path, monkeypatch):
    """SIGINT während jedes Bildes: das Bild wird fertig, nichts wird doppelt gerechnet oder überschrieben."""
    rufe = []

    def mit_halt(p):
        aus = ersatz.bildmodell(p)
        rufe.append((p["seed"], p["ausgabe_png"]))
        os.kill(os.getpid(), signal.SIGINT)
        return aus

    monkeypatch.setattr(lauf, "_lade_bildmodell", lambda art: mit_halt)
    alt = signal.getsignal(signal.SIGINT)
    a = _befehl(tmp_path, "--wege", "A,B,C")
    vorher: dict = {}
    for n in (1, 2, 3):
        assert lauf.befehl_rechne(a, _multipass=_blender) == lauf.UNTERBROCHEN
        ordner = next(p for p in tmp_path.iterdir())
        assert len(rufe) == n and len(list(tmp_path.iterdir())) == 1
        jetzt = _alles(ordner)
        assert {k: jetzt[k] for k in vorher} == vorher
        vorher = jetzt
    assert lauf.befehl_rechne(a, _multipass=lambda *x, **k: pytest.fail("Grundlage liegt schon")) == lauf.FERTIG
    assert len(rufe) == 3 and signal.getsignal(signal.SIGINT) == alt
    jetzt = _alles(ordner)
    assert {k: jetzt[k] for k in vorher} == vorher


def test_ein_hart_beendeter_versuch_bleibt_liegen_und_zaehlt_nicht_als_bild(fertig, tmp_path):
    kopie = tmp_path / "k"
    shutil.copytree(fertig[1], kopie)
    ort = lauf.zellenort(kopie, "satteldach", 0, "C") / "versuch-01"
    (ort / "lauf.json").unlink()                           # so sieht SIGKILL mitten im Bild aus
    z = lauf.lies_zelle(kopie, "satteldach", 0, "C")
    assert z["status"] == "offen" and z["abbrueche"] == 1
    plan = json.loads((kopie / "plan.json").read_text(encoding="utf-8"))
    lauf.rechne_bild(kopie, _grund(kopie), plan, "satteldach", 0, "C", ersatz.bildmodell)
    assert (ort / "bild.png").is_file()
    assert lauf.lies_zelle(kopie, "satteldach", 0, "C")["ordner"].name == "versuch-02"


def test_ein_bild_das_zweimal_am_speicher_stirbt_haelt_die_anderen_nicht_auf(fertig, tmp_path):
    """Das System beendet den Prozess mitten in D: Danach kommen die übrigen Bilder dran, D steht mit Grund da."""
    kopie = tmp_path / "k"
    shutil.copytree(fertig[1], kopie)
    d, c = (lauf.zellenort(kopie, "satteldach", 0, w) for w in "DC")
    for ort in (d, c):
        shutil.rmtree(ort)
    vorher = {p: p.read_bytes() for p in kopie.glob("bilder/**/bild.png")}
    for nr in (1, 2):
        (d / f"versuch-{nr:02d}").mkdir(parents=True)
    plan = json.loads((kopie / "plan.json").read_text(encoding="utf-8"))
    lauf.rechne_bilder(kopie, plan, lauf.Halt(), lambda: ersatz.bildmodell)
    z = lauf.lies_zelle(kopie, "satteldach", 0, "D")
    assert z["status"] == "fehler" and "2 Mal mitten im Rechnen beendet" in z["grund"]
    assert len(list(d.iterdir())) == 2 and lauf.lies_zelle(kopie, "satteldach", 0, "C")["status"] == "ok"
    assert all(p.read_bytes() == b for p, b in vorher.items())


@pytest.mark.parametrize("text, soll", [
    ("fehlt: /mnt/platte 7/geheim/modell.bin", "geheim"), ("'/data/x/y.safetensors' defekt", "/data/x"),
])
def test_ein_grund_nennt_keinen_ordner_einer_anderen_platte(text, soll):
    satz = lauf._satz(RuntimeError(text + ", siehe https://example.org/a/b"))
    assert soll not in satz and "https://example.org/a/b" in satz


def test_halt_waehrend_blender_ist_kein_fehlschlag(tmp_path):
    def abgeschossen(*a, **k):
        os.kill(os.getpid(), signal.SIGINT)
        raise RuntimeError("Blender endete mit Signal 2")
    a = _befehl(tmp_path)
    assert lauf.befehl_rechne(a, _multipass=abgeschossen) == lauf.UNTERBROCHEN
    assert not list(tmp_path.glob("*/grundlagen/*/*/fehler.json"))


def test_die_ausgaenge_beruehren_die_von_gpu_lauf_nicht():
    assert not {lauf.FERTIG, lauf.NICHT_GESTARTET, lauf.MIT_FEHLERN, lauf.UNTERBROCHEN} & {75, 76, 77}


def test_ohne_gpu_lauf_startet_der_echte_lauf_nicht(tmp_path):
    umgebung = dict(os.environ, KOSMO_GPU_SPERRE=str(tmp_path / "sperre"))
    erg = subprocess.run([sys.executable, str(ORDNER / "lauf.py"), "rechne", "--ziel", str(tmp_path / "z")],
                         capture_output=True, text=True, env=umgebung, timeout=60)
    assert erg.returncode == lauf.NICHT_GESTARTET and "gpu-lauf" in erg.stderr
    assert not (tmp_path / "z").exists()


def test_die_sperre_muss_die_eigene_gruppe_nennen(tmp_path, monkeypatch):
    monkeypatch.setenv("KOSMO_GPU_SPERRE", str(tmp_path))
    wer = tmp_path / "wer.txt"
    kopf = "heim-pc-warteschlange gpu-lauf seit 2026-12-24T12:00:00Z pid=1 start=2"
    for text in (kopf, f"{kopf} gruppe={os.getpgrp() + 1}", f"von Hand gruppe={os.getpgrp()}"):
        wer.write_text(text, encoding="utf-8")
        with pytest.raises(lauf.LaufError):
            lauf.pruefe_karte(warten_s=0)
    wer.write_text(f"{kopf} gruppe={os.getpgrp()}\n", encoding="utf-8")
    lauf.pruefe_karte(warten_s=0)


def test_zwei_laeufe_im_selben_ordner_schliessen_sich_aus(tmp_path):
    with lauf._allein(tmp_path):
        with pytest.raises(lauf.LaufError):
            with lauf._allein(tmp_path):
                pass


# ================================================================ Satz 5: die Tafel

def test_tafel_eine_zeile_je_seed_eine_spalte_je_weg(fertig):
    text = (fertig[1] / "tafel.html").read_text(encoding="utf-8")
    zeilen = text.split("<h3 class=seed>")[1:]
    assert len(zeilen) == 2
    for z in zeilen:
        assert re.findall(r"<h4><span class=buchstabe>(\w)</span>", z) == list("ABCDE")
    assert text.count("<h5>Geometrie</h5>") == text.count("<h5>Bildqualität</h5>") == 6
    assert "viewport" in text and "Ersatzmodell" in text
    assert not re.search(r'(?:src|href)="(?!data:)', text), "keine Verweise nach aussen"


def test_das_feld_des_owners_ist_leer_und_ki_urteile_heissen_so(fertig):
    ordner = fertig[1]
    text = (ordner / "tafel.html").read_text(encoding="utf-8")
    felder = re.findall(r"<textarea [^>]*data-feld=[^>]*>(.*?)</textarea>", text, re.S)
    assert felder == [""] * 6
    zellen = _zellen(ordner)
    plan = json.loads((ordner / "plan.json").read_text(encoding="utf-8"))
    zellen[2]["ki_urteil"] = {"geometrie": "Dach <stimmt>", "bildqualitaet": "Boden flach", "fehlt": ["Kamin"]}
    neu = tafel.baue(plan, {"satteldach": {"bild": None, "grund": "x"}}, zellen)
    stelle = neu.index("Dach &lt;stimmt&gt;")
    assert "KI-Urteil" in neu[stelle - 250:stelle] and "Kamin" in neu


def test_die_tafel_verrechnet_nichts(fertig):
    for z in _zellen(fertig[1], weg_namen="ABC"):
        assert not {"note", "gesamt", "gesamtnote"} & set(z["messung"])


# ================================================================ Satz 6: die Regel

def test_die_regel_liegt_vor_dem_ersten_bild_im_ordner(tmp_path):
    gesehen = []

    def blender(*a, **k):
        """Merkt nur; ein ``assert`` hier finge der Lauf als gescheiterte Grundlage ab."""
        ordner = next(p for p in tmp_path.iterdir())
        regel_da = ordner / "REGEL.md"
        gesehen.append((regel_da.read_bytes() if regel_da.exists() else None, list(ordner.glob("bilder/**/*"))))
        raise RuntimeError("genug")
    lauf.befehl_rechne(_befehl(tmp_path), _multipass=blender)
    assert gesehen == [((ORDNER / "REGEL.md").read_bytes(), [])]
    plan = json.loads(next(tmp_path.glob("*/plan.json")).read_text(encoding="utf-8"))
    assert plan["regel_sha256"] == grundlage.datei_sha(ORDNER / "REGEL.md")


def _zelle(weg="C", *, befund="gefunden", erfunden=(), tiefe=True, iou=0.4, fenster=True, ki=None, gemessen=True):
    return {"weg": weg, "haus": "h", "seed": 0, "status": "ok", "ki_urteil": ki, "messung": {"status": "ok", "geometrie": {
        "tiefe": {"bestanden": tiefe, "score": 0.9, "schwelle": 0.65},
        "kanten": None if iou is None else {"kanten_iou": iou, "schwelle": 0.25},
        "fenster": {"gehalten": fenster, "anteil": 0.4, "schwelle": 0.5},
        "bauteile": {"gemessen": gemessen, "quelle": regel.QUELLE_SUCHE_NAME, "erfunden": list(erfunden), "bauteile": [
            {"kennung": "Dach", "art": "Dachkante", "befund": "gefunden"},
            {"kennung": "Stuetze_1", "art": "Stütze", "befund": befund}]}}}}


@pytest.mark.parametrize("zelle, ausgang", [
    (_zelle(), regel.AUSGANG_OWNER),
    (_zelle(befund="nicht_messbar"), regel.AUSGANG_OWNER),
    (_zelle(befund="fehlt"), regel.AUSGANG_AUS),
    (_zelle(befund="veraendert"), regel.AUSGANG_AUS),
    (_zelle(erfunden=[{"art": "Öffnung", "ort": "oben"}]), regel.AUSGANG_AUS),
    (_zelle(tiefe=False), regel.AUSGANG_AUS),
    (_zelle(iou=0.249), regel.AUSGANG_AUS),
    (_zelle(iou=None), regel.AUSGANG_OFFEN),
    (_zelle(fenster=False), regel.AUSGANG_AUS),
    (_zelle(fenster=None), regel.AUSGANG_OFFEN),
    (_zelle(gemessen=False), regel.AUSGANG_OFFEN),
    (_zelle(gemessen=False, ki={"fehlt": ["Vordach"]}), regel.AUSGANG_AUS),
    (_zelle("A"), regel.AUSGANG_GEGENPROBE),
    ({"weg": "C", "haus": "h", "seed": 0, "status": "fehler", "grund": "x"}, regel.AUSGANG_OFFEN),
])
def test_die_regel_je_fall(zelle, ausgang):
    assert regel.urteile([zelle], [zelle["weg"]])[zelle["weg"]]["ausgang"] == ausgang


def test_ein_schlechtes_bild_genuegt_und_ein_fehlendes_ist_kein_bestandenes():
    gut, schlecht = _zelle(), _zelle(befund="fehlt")
    assert regel.urteile([gut, gut, schlecht], "C")["C"]["ausgang"] == regel.AUSGANG_AUS
    assert regel.urteile([], "C")["C"]["ausgang"] == regel.AUSGANG_OFFEN


def test_das_ki_urteil_bleibt_als_quelle_bezeichnet():
    b = regel.bauteile_der_zelle(_zelle(gemessen=False, ki={"geometrie": "alles da", "fehlt": [], "veraendert": [], "erfunden": []}))
    assert b["stand"] == regel.BESTANDEN and b["quelle"] == "KI-Urteil"


def test_keine_eigene_schwelle_im_werkzeug(fertig):
    """Die Schwellen am Messwert sind die des Produkts."""
    from aiimaging import geometrie_qa, varianten
    g = _zellen(fertig[1], weg_namen="C")[0]["messung"]["geometrie"]
    assert g["tiefe"]["schwelle"] == geometrie_qa.SCHWELLE_GEOMETRIE
    assert g["kanten"]["schwelle"] == varianten.DECKUNG_KANTEN_IOU_SCHWELLE
    assert g["fenster"]["schwelle"] == varianten.FENSTER_GEHALTEN_SCHWELLE


def test_die_bauteilsuche_wird_angeschlossen_und_geprueft(monkeypatch):
    class Suche:
        @staticmethod
        def suche(png, bericht, maske=None):
            return {"gemessen": True, "bauteile": [{"kennung": "x", "befund": "vielleicht"}], "erfunden": []}
    monkeypatch.setattr(messen, "bauteilsuche", None)
    assert messen.bauteile("x", {}, None)["gemessen"] is False
    monkeypatch.setattr(messen, "bauteilsuche", Suche)
    with pytest.raises(ValueError, match="vielleicht"):
        messen.bauteile("x", {}, None)


@pytest.mark.parametrize("ki, stand", [
    ({"bildqualitaet": "schön"}, "offen"), ({"fehlt": "keine"}, "offen"), ({"fehlt": []}, "offen"), ("gut", "offen"),
    ({"fehlt": [], "veraendert": [], "erfunden": []}, "bestanden"), ({"fehlt": ["Kamin"]}, "durchgefallen"),
])
def test_ein_ki_urteil_ohne_angabe_zu_bauteilen_ist_offen(ki, stand):
    z = {"status": "ok", "messung": None, "ki_urteil": ki}
    assert regel.bauteile_der_zelle(z)["stand"] == stand


def test_nicht_beurteilbar_ist_nicht_durchgefallen():
    z = _zelle()
    z["messung"]["geometrie"]["tiefe"].update(bestanden=None, begruendung="das Haus füllt nur 12 %")
    b = regel.schwellen_der_zelle(z)
    assert b["stand"] == regel.OFFEN and "nicht beurteilbar: das Haus" in b["gruende"][0]


# ================================================================ die Häuser

@pytest.mark.parametrize("name", list(haeuser.HAEUSER))
def test_die_haeuser_sind_wiederholbar_und_haben_benannte_bauteile(name, tmp_path):
    eins = haeuser.HAEUSER[name]["bau"]()
    assert eins == haeuser.HAEUSER[name]["bau"]()
    kopf = haeuser.lies_kopf(eins)
    knoten = [k["name"] for k in kopf["nodes"]]
    assert len(set(knoten)) == len(knoten) and all("_" in k or k in ("Terrasse", "Kamin", "Vorplatz", "Stuetzmauer")
                                                   for k in knoten)
    assert all(m["name"] in haeuser.STOFFE for m in kopf["materials"])
    assert sum(k.startswith("Fenster_") and k.endswith("_Glas") for k in knoten) >= 6
    assert any(k.startswith("Dach_") for k in knoten) and any(k.startswith("Baum_Laub") for k in knoten)
    if name == "vordach":
        assert "Vordach_Platte" in knoten and sum(bool(re.match(r"Stuetze_\d$", k)) for k in knoten) == 4


def _ansicht(glb):
    """Je Knoten Name, Stoff und Punkte, wie sie in der Datei stehen."""
    kopf, aus = haeuser.lies_kopf(glb), {}
    binaer = glb[28 + int.from_bytes(glb[12:16], "little"):]
    gerufen = [i for s in kopf["scenes"] for i in s["nodes"]]
    assert sorted(gerufen) == list(range(len(kopf["nodes"])))
    for k in kopf["nodes"]:
        p = kopf["meshes"][k["mesh"]]["primitives"][0]
        v = kopf["bufferViews"][kopf["accessors"][p["attributes"]["POSITION"]]["bufferView"]]
        ab = v.get("byteOffset", 0)
        aus[k["name"]] = (kopf["materials"][p["material"]]["name"], binaer[ab:ab + v["byteLength"]])
    return aus


@pytest.mark.parametrize("name", list(haeuser.HAEUSER))
def test_ohne_baeume_bleibt_alles_andere_gleich(name):
    original = haeuser.HAEUSER[name]["bau"]()
    glb, weg = haeuser.ohne_baeume(original)
    vorher, nachher = _ansicht(original), _ansicht(glb)
    assert len(weg) == 6 and all(n.startswith("Baum_") for n in weg)
    assert nachher == {n: w for n, w in vorher.items() if n not in weg}
    assert int.from_bytes(glb[8:12], "little") == len(glb) and "Baum" not in json.dumps(haeuser.lies_kopf(glb))
    assert haeuser.ohne_baeume(glb) == (glb, [])


def test_ein_baum_mitten_in_der_datei_verschiebt_keine_nummer():
    """In den drei Häusern stehen die Bäume zuletzt; hier stehen sie vorn."""
    glb = haeuser.satteldach()
    kopf = haeuser.lies_kopf(glb)
    ende = 20 + int.from_bytes(glb[12:16], "little")
    for feld in ("nodes", "meshes", "materials"):
        kopf[feld].reverse()
    for k in kopf["nodes"]:
        k["mesh"] = len(kopf["meshes"]) - 1 - k["mesh"]
    for m in kopf["meshes"]:
        m["primitives"][0]["material"] = len(kopf["materials"]) - 1 - m["primitives"][0]["material"]
    js = json.dumps(kopf).encode()
    js += b" " * (-len(js) % 4)
    gedreht = glb[:12] + len(js).to_bytes(4, "little") + b"JSON" + js + glb[ende:]
    ohne, weg = haeuser.ohne_baeume(gedreht)
    assert len(weg) == 6 and _ansicht(ohne) == {n: w for n, w in _ansicht(glb).items() if n not in weg}


def test_der_lauf_rechnet_ohne_baeume_und_nennt_es(fertig):
    plan = json.loads((fertig[1] / "plan.json").read_text(encoding="utf-8"))["haeuser"]["satteldach"]
    glb = (fertig[1] / "haeuser" / "satteldach.glb").read_bytes()
    assert not [n for n in _ansicht(glb) if n.startswith("Baum")]
    assert plan["glb_sha256"] == haeuser.sha256(glb) != plan["original_sha256"]
    assert len(plan["ohne_knoten"]) == 6 and "ohne die Stellvertreterbäume" in plan["herkunft"]
    assert "trees" in plan["prompt"]
    assert "vom Prompt kommen und nicht vom Weg" in (fertig[1] / "tafel.html").read_text(encoding="utf-8")


def test_ein_baum_an_dem_etwas_haengt_wird_nicht_still_weggelassen():
    glb = haeuser.satteldach()
    kopf = haeuser.lies_kopf(glb)
    next(k for k in kopf["nodes"] if k["name"] == "Baum_Laub_1")["children"] = [0]
    js = json.dumps(kopf).encode()
    js += b" " * (-len(js) % 4)
    with pytest.raises(ValueError, match="hängt noch"):
        haeuser.ohne_baeume(glb[:12] + len(js).to_bytes(4, "little") + b"JSON" + js)


def test_eine_oeffnung_ist_ein_loch_in_der_wand():
    b = haeuser.Bau()
    haeuser.wand(b, "Wand", "Sued", "Putz_Hell", aussen=0, s0=0, s1=4, z0=0, z1=3,
                 oeffnungen=(("1", 1, 2, 1, 2, "Fenster", 2),))
    wand = next(d for n, _, d in b.knoten if n == "Wand")

    def trifft(px, pz):
        for d in wand:
            if any(abs(p[1]) > 1e-9 for p in d):
                continue
            (x1, _, z1), (x2, _, z2), (x3, _, z3) = d
            s = [(x2 - x1) * (pz - z1) - (z2 - z1) * (px - x1), (x3 - x2) * (pz - z2) - (z3 - z2) * (px - x2),
                 (x1 - x3) * (pz - z3) - (z1 - z3) * (px - x3)]
            if all(v >= 0 for v in s) or all(v <= 0 for v in s):
                return True
        return False
    assert trifft(0.5, 0.5) and trifft(3, 2.5) and not trifft(1.5, 1.5)


def test_eine_vorhandene_glb_ersetzt_den_nachbau(tmp_path):
    glb = tmp_path / "eigen.glb"
    glb.write_bytes(haeuser.vordach())
    a = _befehl(tmp_path / "z", "--haus-glb", f"am-hang={glb}", haeuser_="am-hang")
    plan, dateien = lauf.baue_plan(a)
    h = plan["haeuser"]["am-hang"]
    assert glb.read_bytes() == haeuser.vordach(), "die Datei am Gerät bleibt unberührt"
    assert dateien["am-hang"] == haeuser.ohne_baeume(haeuser.vordach())[0]
    assert h["herkunft"] == "vorhandene Datei am Gerät, ohne die Stellvertreterbäume"
    assert h["original_sha256"] == haeuser.sha256(glb.read_bytes())
    assert h["kamera"] == haeuser.HAEUSER["am-hang"]["kamera_geraet"]
    assert str(tmp_path) not in json.dumps(plan)


def test_das_werkzeug_bleibt_ausserhalb_des_produkts():
    for p in (REPO / "src").rglob("*.py"):
        assert "werkzeuge/vergleich" not in p.read_text(encoding="utf-8"), p.name
    assert "dependencies = []" in (REPO / "pyproject.toml").read_text(encoding="utf-8")
