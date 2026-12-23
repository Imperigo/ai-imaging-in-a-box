"""A1617 «Knoten rechnet mit deiner Achse»: Sagt der Architekt «Z oben», steht das Haus auch im Bild aus
der Knotenansicht aufrecht. Hüllbox, Standpunkte, Vorschau und Bild nehmen dieselbe Achse.

Der Fund (Bau A1481): Der Auftrag aus der Knotenansicht trug die Achse nirgends, der Abholer nahm immer Y.
Dazu M1 der Gegenlesung: Eine alte Ansicht setzt nie die Achse eines inzwischen ersetzten Modells.

Gefahren gegen den echten ``server.py`` und den echten Abholer. Statt Blender steht hier ein Stellvertreter,
der festhält, womit er gerufen wird; mit einem Blender auf dem Rechner rechnet eine Probe das Bild wirklich.
"""
from __future__ import annotations

import json
import shutil
import time

import pytest

from aiimaging import abholer, arbeitsgang, knotenweg, projekt, seams, umfeld
from test_a0851_klick_zum_bild import server_modul  # noqa: F401
from test_a1285_bericht_knopf import _chromium
from test_a1197_z_oben import SZENE_Y_OBEN, _schreibe, _z_oben
from test_a1339_gleicher_name import FENSTER, _Flaeche, _knotenansicht, _lade, _ruf
from test_knotenweg import _formular

JSON = {"Content-Type": "application/json"}
SZENE = {"schema": "kosmovis.render-scene/v1", "cameras": "auto",
         "render": {"resolution": [640, 400], "samples": 8, "faithful": 0.8, "passes": "alle"},
         "style": {"mode": "none", "prompt": "Haus"}, "vis": {"skip": True}, "geometry": {"format": "glb"}}
HAUS = [[0.0, -9.0, 0.0], [12.0, 0.0, 15.0]]                      # aufrecht: 15 m hoch


@pytest.fixture
def glb(tmp_path):
    """Dasselbe Haus, einmal mit Z oben und einmal mit Y oben geschrieben."""
    return {"Z": _schreibe(tmp_path / "z.glb", _z_oben(SZENE_Y_OBEN)).read_bytes(),
            "Y": _schreibe(tmp_path / "y.glb", SZENE_Y_OBEN).read_bytes()}


@pytest.fixture
def lage(server_modul, tmp_path, glb):
    ort = tmp_path / "mappen"
    ort.mkdir()
    with _Flaeche(server_modul, ort / "Start") as adresse:
        assert _lade(adresse, glb["Z"], "haus.glb")["stand"] == "geladen"
        yield adresse, ort / "haus", ort


def _sage(mappe, achse) -> None:
    p = projekt.oeffne(mappe)["projekt"]
    p["einstellungen"].pop("up_axis", None)
    if achse:
        p["einstellungen"]["up_axis"] = achse
    projekt.speichere(p, mappe)


def _bestelle(adresse, modell, kopf=None, zeigt=None, **vis) -> tuple[int, dict]:
    """``zeigt``: die Hochachse, die die Ansicht nennt. ``None`` ist eine Ansicht von vor A1617."""
    szene = {**SZENE, "vis": {**SZENE["vis"], **vis}}
    felder = {"scene": (None, json.dumps(szene).encode())}
    if zeigt is not None:
        felder["hochachse"] = (None, zeigt.encode())
    if modell is not None:
        felder["model"] = ("szene.glb", modell)
    rumpf, typ = _formular(felder)
    return _ruf(adresse, "bruecke/jobs", rumpf, {"Content-Type": typ, **(kopf or {})})


def _rechne(ort, zettel, **wie) -> list[str]:
    """Den Auftrag durch den echten Abholer schicken: unter welcher Achse rechnet Blender?"""
    ordner = next(ort.rglob(zettel["job_id"]))
    gerufen = []

    def multipass(*_, **argumente):
        gerufen.append(argumente)
        raise seams.SeamError("hier endet die Probe")

    ergebnis = abholer.hole_einen(ordner, verarbeite=abholer.verarbeiter(
        out_wurzel=ort / "out", _multipass=multipass, **wie), fremde_freigabe_gilt=True,
        darf_rechnen=lambda: (True, "frei"))
    assert gerufen, ergebnis["grund"]
    return [seams.needs_rotation(a["up_axis"]) for a in gerufen]


def _frei(adresse, zettel) -> dict:
    code, d = _ruf(adresse, f"bruecke/jobs/{zettel['job_id']}/approve",
                   json.dumps({"approval_token": zettel["approval_token"]}).encode(), JSON)
    assert code == 200, d
    return zettel


# ---------------------------------------------------------------------------- Satz 1

def test_huellbox_standpunkte_und_bild_nehmen_die_angabe(lage, glb):
    adresse, mappe, ort = lage
    _sage(mappe, "Z")
    knoten = _ruf(adresse, "knoten/mappe")[1]
    assert knoten["hochachse"] == "Z"
    assert [[round(z, 3) + 0.0 for z in p] for p in knoten["huellbox_m"]] == HAUS
    augen = [s["auge"][2] for s in knoten["standpunkte"]["standpunkte"]]
    assert augen and all(1.5 < z < 2.0 for z in augen), augen
    frage = _ruf(adresse, "knoten/standpunkte?richtungen=s")[1]["standpunkte"]
    assert 1.5 < frage[0]["auge"][2] < 2.0
    code, zettel = _bestelle(adresse, glb["Z"])
    assert code == 200, zettel
    assert set(_rechne(ort, _frei(adresse, zettel))) == {True}      # gedreht, also aufrecht


def test_die_angabe_schlaegt_die_umwandlung(lage, glb):
    """Wie auf der Web-Seite: Nennt der Export die Achse falsch, gilt der Architekt."""
    adresse, mappe, ort = lage
    p = projekt.oeffne(mappe)["projekt"]
    p["import"].update(hochachse="Y", hochachse_steht_fest=True)
    projekt.speichere(p, mappe)
    _sage(mappe, "Z")
    assert _ruf(adresse, "knoten/mappe")[1]["huellbox_m"][1][2] == pytest.approx(15.0)
    assert set(_rechne(ort, _frei(adresse, _bestelle(adresse, glb["Z"])[1]))) == {True}


def test_nennt_die_ansicht_keine_achse_weiss_es_die_mappe(lage, glb):
    """Eine Ansicht von vor A1617, oder ein eigenes Skript."""
    adresse, mappe, ort = lage
    erster = _bestelle(adresse, glb["Z"])[1]
    _sage(mappe, "Z")
    zweiter = _bestelle(adresse, glb["Z"])[1]
    assert set(_rechne(ort, _frei(adresse, erster))) == {False}
    assert set(_rechne(ort, _frei(adresse, zweiter))) == {True}


def _kopie(adresse, ort, glb, name="kopie") -> None:
    """Dieselbe glb in einer zweiten Mappe ohne Angabe; sie ist danach die offene."""
    _lade(adresse, glb, f"{name}.glb")
    frage = _ruf(adresse, "knoten/modell-laden")[1]["rueckfrage"]
    if frage:
        assert _ruf(adresse, f"knoten/modell-laden?kennung={frage['kennung']}&antwort=neue_mappe", b"")[0] == 202
        for _ in range(200):
            if (_ruf(adresse, "knoten/modell-laden")[1]["laden"] or {}).get("stand") == "geladen":
                break
            time.sleep(0.05)
    assert _ruf(adresse, "knoten/mappe")[1]["mappe"] == name


def test_dieselbe_datei_in_zwei_mappen_rechnet_wie_ihre_ansicht_sie_zeigt(lage, glb):
    adresse, mappe, ort = lage
    _sage(mappe, "Z")
    _kopie(adresse, ort, glb["Z"])
    assert set(_rechne(ort, _frei(adresse, _bestelle(adresse, glb["Z"], zeigt="Z")[1]))) == {True}
    assert set(_rechne(ort, _frei(adresse, _bestelle(adresse, glb["Z"], zeigt="Y")[1]))) == {False}


def test_nach_einem_neustart_rechnet_die_offene_ansicht_was_sie_zeigt(lage, glb, server_modul, monkeypatch):
    adresse, mappe, ort = lage
    _sage(mappe, "Z")
    _kopie(adresse, ort, glb["Y"])
    monkeypatch.setattr(server_modul.Flaeche, "orte", {})
    monkeypatch.setattr(server_modul.Flaeche, "zuletzt_geoeffnet", None)
    assert set(_rechne(ort, _frei(adresse, _bestelle(adresse, glb["Z"], zeigt="Z")[1]))) == {True}


def test_hat_ein_anderes_fenster_gewechselt_gilt_was_die_ansicht_zeigt(lage, glb):
    """Dann nennt auch der Schlüssel am Bild die alte Achse, und es steht nach dem Neuladen als veraltet."""
    adresse, mappe, ort = lage
    _sage(mappe, "Z")
    zettel = _frei(adresse, _bestelle(adresse, glb["Z"], zeigt="Y")[1])
    assert set(_rechne(ort, zettel)) == {False}


@pytest.mark.parametrize("zeigt", ["X", "", "z", "Y_UP", "\u0396", "Z" * 5000])
def test_eine_andere_achse_als_y_oder_z_wird_abgewiesen(lage, glb, zeigt):
    adresse, _, ort = lage
    code, d = _bestelle(adresse, glb["Z"], zeigt=zeigt)
    assert code == 400 and d["fehler"] == "Die Hochachse der Bestellung ist weder Y noch Z.", d


def test_ohne_klick_reist_die_achse_mit(lage, glb):
    adresse, _, ort = lage
    code, zettel = _bestelle(adresse, glb["Z"], {knotenweg.KOPF_OHNE_KLICK: knotenweg.WERT_OHNE_KLICK}, zeigt="Z")
    assert code == 200, zettel
    assert knotenweg.hochachse_des_auftrags(next(ort.rglob(zettel["job_id"]))) == "Z"


def test_eine_skizze_rechnet_mit_der_achse_ihrer_bestellung(tmp_path, monkeypatch):
    """Wechselt die Mappe zwischen Bestellen und Rechnen, meint der Auftrag die alte Achse."""
    gerechnet = []

    def rechne(*_, up_axis=None, **__):
        gerechnet.append(up_axis)
        raise arbeitsgang.ArbeitsgangError("hier endet die Probe")

    def eintrag(*_, **__):
        return {"name": "a", "_hochachse_der_mappe": ("Z", "mappe")}

    monkeypatch.setattr(abholer, "_pruefe_skizzenname", eintrag)
    monkeypatch.setattr(knotenweg, "mappe_des_auftrags", lambda _: tmp_path)
    for vermerk, erwartet in ((None, None), ("Z", None), ("Y", "Y")):
        ordner = tmp_path / str(vermerk)
        ordner.mkdir()
        if vermerk:
            (ordner / knotenweg.DATEI_HOCHACHSE).write_text(json.dumps({"hochachse": vermerk}))
        with pytest.raises(abholer.AbholerError):
            abholer.skizzenlauf({"verzeichnis": str(ordner), "szene": {"skizze": {"name": "a"}, "prompt": "Haus"}},
                                rechne=rechne)
        assert gerechnet[-1] == erwartet


def test_vogelschau_und_situation_messen_auch_mit_z_oben(tmp_path):
    """Eine Anlage ohne erkanntes Gelände: Hier zählt die Box der Szene, und mit Z oben gab es bis A1617 keine."""
    anlage = (("Bau", (0.0, 0.0, 0.0), (120.0, 10.0, 60.0)),)
    y, z = (_schreibe(tmp_path / n, s) for n, s in (("y.glb", anlage), ("z.glb", _z_oben(anlage))))
    situation = abholer.situation_des_modells(y, "Y")
    assert situation["ja"] and abholer.situation_des_modells(z, "Z") == situation
    von_oben = abholer.vogelschau_der_auto_kameras(y, "Y", ["s"])
    assert von_oben["aufgaben"] and abholer.vogelschau_der_auto_kameras(z, "Z", ["s"]) == von_oben


def test_das_umfeld_steht_auch_mit_z_oben(tmp_path):
    """Seit A1629. Vorher rechnete das Bild ohne Bäume und Autos und sagte es."""
    berichte = []
    for achse, szene in (("Y", SZENE_Y_OBEN), ("Z", _z_oben(SZENE_Y_OBEN))):
        berichte.append(abholer.umfeld_vorbereiten(
            tmp_path, {"umfeld": {"kategorien": ["baeume"], "dichte": "mittel", "seed": 1}},
            _schreibe(tmp_path / f"{achse}.glb", szene), hochachse=achse,
            umgebung={umfeld.SCHALTER_ENV: "0", umfeld.ORDNER_ENV: str(tmp_path / "leer")})["bericht"])
    assert berichte[0]["geplant"]["baeume"] > 0 and berichte[1] == berichte[0]
    assert not any("Z oben" in satz or "nicht geplant" in satz for satz in berichte[1]["saetze"])


def test_ein_fremdes_modell_bekommt_die_angabe_der_mappe_nicht(lage, glb):
    adresse, mappe, ort = lage
    _sage(mappe, "Z")
    assert set(_rechne(ort, _frei(adresse, _bestelle(adresse, glb["Y"])[1]))) == {False}
    # Auch nicht eines von genau gleicher Grösse: Es zählt der Inhalt.
    anders = glb["Z"].replace(b'"version":"2.0"', b'"version":"2.1"').replace(b'"version": "2.0"', b'"version": "2.1"')
    assert anders != glb["Z"] and len(anders) == len(glb["Z"])
    assert set(_rechne(ort, _frei(adresse, _bestelle(adresse, anders)[1]))) == {False}


@pytest.mark.skipif(not (shutil.which("blender") or __import__("os").environ.get("AIIMAGING_BLENDER")),
                    reason="kein Blender auf diesem Rechner")
def test_mit_echtem_blender_steht_das_haus_aufrecht(lage, glb):
    from PIL import Image
    adresse, mappe, ort = lage
    _sage(mappe, "Z")
    zettel = _frei(adresse, _bestelle(adresse, glb["Z"])[1])
    ordner = next(ort.rglob(zettel["job_id"]))
    abholer.hole_einen(ordner, verarbeite=abholer.verarbeiter(out_wurzel=ort / "out"),
                       fremde_freigabe_gilt=True, darf_rechnen=lambda: (True, "frei"))
    assert abholer.lies_befund(ordner)["hochachse"] == {"wert": "Z", "quelle": "auftrag"}
    bild = Image.open(next((ort / "out").rglob("s/material_id.png"))).convert("RGB")
    punkte = [(x, y) for x in range(bild.width) for y in range(bild.height)
              if (lambda f: f[2] > 200 and f[0] < 100)(bild.getpixel((x, y)))]     # das Haus ist blau
    breite = max(x for x, _ in punkte) - min(x for x, _ in punkte)
    hoehe = max(y for _, y in punkte) - min(y for _, y in punkte)
    assert hoehe / breite == pytest.approx(15 / 12, rel=0.1)


# ---------------------------------------------------------------------------- Satz 2

def test_ohne_angabe_bleibt_es_bei_y(lage, glb):
    adresse, _, ort = lage
    knoten = _ruf(adresse, "knoten/mappe")[1]
    assert knoten["hochachse"] is None and knoten["huellbox_m"][1][2] == pytest.approx(12.0)
    zettel = _frei(adresse, _bestelle(adresse, glb["Z"])[1])
    ordner = next(ort.rglob(zettel["job_id"]))
    assert not (ordner / knotenweg.DATEI_HOCHACHSE).exists() and "hochachse" not in zettel
    assert set(_rechne(ort, zettel)) == {False}
    # Auch wenn die Ansicht ihr Y nennt, bleibt es im Bericht eine Annahme.
    neu = next(ort.rglob(_bestelle(adresse, glb["Z"], zeigt="Y")[1]["job_id"]))
    assert knotenweg.hochachse_des_auftrags(neu) == "Y"
    assert knotenweg.hochachse_des_auftrags(neu, nur_gesagt=True) is None


@pytest.mark.parametrize("angabe", ["quer", 7, ["Z"]])
def test_eine_nicht_deutbare_angabe_gilt_als_keine(lage, glb, angabe):
    adresse, mappe, ort = lage
    _sage(mappe, angabe)
    assert _ruf(adresse, "knoten/mappe")[1]["hochachse"] is None
    assert set(_rechne(ort, _frei(adresse, _bestelle(adresse, glb["Z"])[1]))) == {False}


@pytest.mark.parametrize("inhalt", ["", "{", "[]", '{"hochachse": 3}', '{"hochachse": "quer"}'])
def test_ein_unlesbarer_vermerk_gilt_als_keiner(lage, glb, inhalt):
    adresse, mappe, ort = lage
    _sage(mappe, "Z")
    zettel = _frei(adresse, _bestelle(adresse, glb["Z"])[1])
    (next(ort.rglob(zettel["job_id"])) / knotenweg.DATEI_HOCHACHSE).write_text(inhalt)
    assert set(_rechne(ort, zettel)) == {False}


# ---------------------------------------------------------------------------- Satz 3

def _grundlage(ort, zettel) -> str:
    """Der Auftrag hat eine Grundlage gelegt: nur sein Ergebnis, wie der Abholer es schreibt."""
    kennung = "gl-0123456789abcdef"
    ordner = next(ort.rglob(zettel["job_id"]))
    (ordner / "render-result.json").write_text(json.dumps({"grundlage": {"id": kennung}}))
    return kennung


@pytest.mark.parametrize("mit_modell", [True, False])
def test_eine_variante_auf_der_alten_grundlage_wird_mit_satz_abgewiesen(lage, glb, mit_modell):
    adresse, mappe, ort = lage
    kennung = _grundlage(ort, _bestelle(adresse, glb["Z"])[1])
    modell = glb["Z"] if mit_modell else None
    assert _bestelle(adresse, modell, skip=False, grundlage=kennung)[0] == 200
    _sage(mappe, "Z")
    code, d = _bestelle(adresse, modell, skip=False, grundlage=kennung)
    assert code == 409 and "mit Y oben gerechnet, jetzt gilt Z oben" in d["fehler"], d
    assert "Grundlage rendern" in d["fehler"]


def test_eine_variante_ohne_modell_erbt_die_achse_ihrer_grundlage(lage, glb):
    adresse, mappe, ort = lage
    _sage(mappe, "Z")
    kennung = _grundlage(ort, _bestelle(adresse, glb["Z"])[1])
    shutil.rmtree(mappe)                                               # die Mappe ist weg, die Grundlage nicht
    code, zettel = _bestelle(adresse, None, skip=False, grundlage=kennung)
    assert code == 200, zettel
    assert knotenweg.hochachse_des_auftrags(next(ort.rglob(zettel["job_id"]))) == "Z"


# ---------------------------------------------------------------------------- M1: die alte Ansicht

def _waehle(adresse, knoten, achse, **mehr) -> tuple[int, dict]:
    return _ruf(adresse, "api/einstellungen", json.dumps(
        {"ort": knoten["ort"], "einstellungen": {"up_axis": achse}, "gesehen": {"up_axis": None},
         "modell": knoten["glb_abdruck"], **mehr}).encode(), JSON)


def test_die_wahl_gilt_solange_das_modell_dasselbe_ist(lage):
    adresse, mappe, _ = lage
    assert _waehle(adresse, _ruf(adresse, "knoten/mappe")[1], "Z")[0] == 200
    assert projekt.oeffne(mappe)["projekt"]["einstellungen"]["up_axis"] == "Z"


@pytest.mark.parametrize("modell", ["alt", None, "quatsch", {}])
def test_eine_alte_ansicht_setzt_die_achse_des_neuen_modells_nicht(lage, glb, modell):
    adresse, mappe, _ = lage
    alt = _ruf(adresse, "knoten/mappe")[1]
    ziel = projekt.loese_pfad(projekt.oeffne(mappe)["projekt"]["import"]["glb"], mappe)
    ziel.write_bytes(glb["Y"])
    code, d = _waehle(adresse, alt, "Z", **({} if modell == "alt" else {"modell": modell}))
    assert code == 409 and "inzwischen ein anderes" in d["fehler"] and "Nichts ist geändert" in d["fehler"], d
    assert "up_axis" not in projekt.oeffne(mappe)["projekt"]["einstellungen"]


def test_ein_skript_ohne_ort_und_ohne_abdruck_setzt_die_achse_wie_bisher(lage):
    adresse, mappe, _ = lage
    assert _ruf(adresse, "api/einstellungen", json.dumps(
        {"ordner": str(mappe), "einstellungen": {"up_axis": "Z"}}).encode(), JSON)[0] == 200


def test_die_web_seite_nennt_ihr_modell_und_eine_alte_kommt_mit_neuladen_weiter(lage, glb):
    adresse, mappe, _ = lage
    seite = _ruf(adresse, f"api/projekt?ordner={mappe}")[1]
    wunsch = {"ordner": str(mappe), "einstellungen": {"up_axis": "Z"}, "modell": seite["glb_abdruck"]}
    assert _ruf(adresse, "api/einstellungen", json.dumps(wunsch).encode(), JSON)[0] == 200
    ziel = projekt.loese_pfad(projekt.oeffne(mappe)["projekt"]["import"]["glb"], mappe)
    ziel.write_bytes(glb["Y"])
    code, d = _ruf(adresse, "api/einstellungen", json.dumps(wunsch).encode(), JSON)
    assert code == 409 and d["fehler"].endswith("Nichts ist geändert. Lade die Seite neu."), d
    wunsch["modell"] = _ruf(adresse, f"api/projekt?ordner={mappe}")[1]["glb_abdruck"]
    assert _ruf(adresse, "api/einstellungen", json.dumps(wunsch).encode(), JSON)[0] == 200


def test_die_web_seite_liest_das_modell_dafuer_nicht_noch_einmal(lage, monkeypatch):
    """Grosse Modelle: Der Abdruck in der Mappe gilt, solange Grösse und Zeit der Datei stimmen."""
    adresse, mappe, _ = lage
    p = projekt.oeffne(mappe)["projekt"]
    ziel, stand = projekt.loese_pfad(p["import"]["glb"], mappe), p["import"]["glb_abdruck"]
    gelesen, echt = [], projekt.glb_abdruck
    monkeypatch.setattr(projekt, "glb_abdruck", lambda pfad: gelesen.append(pfad) or echt(pfad))
    assert knotenweg.abdruck_fuer_ansicht(ziel, stand) == _ruf(adresse, "knoten/mappe")[1]["glb_abdruck"]
    gelesen.clear()
    assert _ruf(adresse, f"api/projekt?ordner={mappe}")[1]["glb_abdruck"]["summe"] == stand["summe"] and not gelesen
    ziel.write_bytes(ziel.read_bytes()[::-1])                        # gleich gross, anderer Inhalt
    assert knotenweg.abdruck_fuer_ansicht(ziel, stand)["summe"] != stand["summe"] and gelesen


def test_die_mappe_merkt_sich_womit_sie_vor_dem_ersten_wechsel_rechnete(lage):
    """Bilder von vor A1617 nennen ihre Achse nicht; so weiss die Ansicht, welche gemeint ist."""
    adresse, _, _ = lage
    zuerst = []
    for achse in ("Y", "Z", "Y", "Z"):
        assert _ruf(adresse, "api/einstellungen", json.dumps(
            {"ort": _ruf(adresse, "knoten/mappe")[1]["ort"], "einstellungen": {"up_axis": achse}}).encode(), JSON)[0] == 200
        zuerst.append(_ruf(adresse, "knoten/mappe")[1]["hochachse_zuerst"])
    assert zuerst == [None, "Y", "Y", "Y"]


# ---------------------------------------------------------------------------- im Browser

@pytest.fixture(scope="module")
def browser():
    """Mit gerechnetem WebGL: Neuere Fassungen von Chrome nehmen es ohne Grafikkarte nicht mehr von selbst."""
    with _chromium("--use-angle=swiftshader", "--enable-unsafe-swiftshader") as b:
        yield b


@pytest.mark.parametrize("groesse", FENSTER, ids=["1024x640", "1440x900"])
def test_ein_klick_im_knoten_stellt_das_haus_auf(browser, lage, groesse, tmp_path):
    _ein_klick(browser, lage, groesse, tmp_path)


def test_ohne_webgl_zeigt_der_knoten_den_wechsel_trotzdem(lage, tmp_path):
    with _chromium("--disable-3d-apis") as b:
        assert not _ein_klick(b, lage, FENSTER[0], tmp_path), "hier soll der Browser kein WebGL haben"


def _ein_klick(browser, lage, groesse, tmp_path) -> bool:
    """Die Umwandlung sagt Z, die Angabe Y, der Architekt wählt Z: Hüllbox und Vorschau drehen ohne Neuladen,
    und kein Satz nennt mehr eine Grenze. Gibt zurück, ob der Browser WebGL hat. Ohne WebGL gibt es kein Bild,
    dann zählen die Box und der Satz am Knoten."""
    adresse, mappe, _ = lage
    p = projekt.oeffne(mappe)["projekt"]
    p["import"].update(hochachse="Z", hochachse_steht_fest=True)
    projekt.speichere(p, mappe)
    _sage(mappe, "Y")
    with _knotenansicht(browser, adresse, groesse) as tab:
        webgl = tab.werte("!!document.createElement('canvas').getContext('webgl2')")

        def vorschau(name):
            time.sleep(2.0)
            if not webgl:
                assert tab.werte("document.querySelector('[data-testid=modell-3d-satz]').textContent"
                                 ).startswith("Kein 3D in diesem Fenster")
                offen = tab.werte(
                    "(document.querySelector('[data-testid=modell-oben-oeffnen]') || {}).textContent || ''")
                stand = _ruf(adresse, "knoten/mappe")[1]
                assert ("Angegeben: Y oben" in offen) == (stand["hochachse"] == "Y"), offen
                assert ([[round(z, 3) + 0.0 for z in p] for p in stand["huellbox_m"]] == HAUS) == (
                    stand["hochachse"] == "Z"), stand["huellbox_m"]
                return offen
            tab.bild(tmp_path / f"{name}.png")
            kiste = json.loads(tab.werte("""JSON.stringify((() => { const b = document.querySelector(
              '[data-testid=modell-3d] canvas').getBoundingClientRect(); return [b.x, b.y, b.width, b.height]; })())"""))
            daten = tab.rufe("Page.captureScreenshot", format="png", clip={
                "x": kiste[0], "y": kiste[1], "width": kiste[2], "height": kiste[3], "scale": 2})["data"]
            return daten

        tab.warte_auf("!!document.querySelector('[data-testid=modell-oben-Z], [data-testid=modell-oben-oeffnen]')", 30)
        tab.warte_auf("!!document.querySelector('[data-testid=modell-3d] canvas')", 30)
        if tab.werte("!document.querySelector('[data-testid=modell-oben-Z]')"):
            tab.klicke("[data-testid=modell-oben-oeffnen]")
        tab.warte_auf("!!document.querySelector('[data-testid=modell-oben-Z]')", 30)
        assert "immer mit Y oben" not in tab.werte("document.body.textContent")
        tab.bild(tmp_path / "dialog.png")
        tab.klicke("[data-testid=modell-oben-Z]")
        tab.warte_auf("!document.querySelector('[data-testid=modell-oben-Z]')", 30)
        assert projekt.oeffne(mappe)["projekt"]["einstellungen"]["up_axis"] == "Z"
        gedreht = vorschau("nachher")
        assert _ruf(adresse, "knoten/mappe")[1]["hochachse"] == "Z"
        # Neu geladen steht dasselbe Bild da wie nach dem Klick.
        tab.rufe("Page.reload")
        tab.warte_auf("!!document.querySelector('[data-testid=modell-3d] canvas')", 30)
        assert vorschau("neu-geladen") == gedreht
        _sage(mappe, "Y")
        tab.rufe("Page.reload")
        tab.warte_auf("!!document.querySelector('[data-testid=modell-3d] canvas')", 30)
        assert vorschau("liegend") != gedreht
    return webgl
