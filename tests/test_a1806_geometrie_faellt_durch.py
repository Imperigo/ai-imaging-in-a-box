"""A1806 «Geometrie fällt durch»: Ein schönes Bild mit falschem Haus heisst nie «bestanden».

Anlass: Am 24.12.2026 bestand ein Schrägdach auf einem Flachdachhaus mit Tiefe 0,954. Gefahren werden beide Wege des
Produkts, der Abholer bis in die Ergebnisdatei und die Mappe bis zu Seite und Bericht; siehe ``test_a1806_werkbank``.
"""
from __future__ import annotations

import copy
import itertools
import json
import re
import shutil
import sys
import zlib
from pathlib import Path

import pytest

from aiimaging import abholer, bericht_pdf, bruecke, geometrie_qa as qa, kette, kosmo_szene, projekt, seams, varianten
from test_a1806_werkbank import DACH, FENSTER, HEIL, bestellung, eintraege, mappe, paesse, tiefenlob

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "oberflaeche"))
import server  # noqa: E402

TIEFE = {"bestanden": True, "score": 0.954, "schwelle": 0.65}
HEILE_TEILE = {"gemessen": True, "bestanden": True, "bauteile": [], "erfunden": [], "ungeklaert": [],
               "vorbehalt": "Fassaden im Eigenschatten sind nicht geprüft."}
KANTEN = {"kanten_iou": 0.7, "schwelle": 0.25}


def urteile(**anders):
    return qa.geometrieurteil(anders.pop("tiefe", TIEFE), **{"bauteile": HEILE_TEILE, "kanten": KANTEN, **anders})


def text_des_pdf(wurzel) -> str:
    """Der Text aller Seiten, Zeilen mit Leerzeichen verbunden."""
    roh = bericht_pdf.baue(projekt.oeffne(wurzel)["projekt"], wurzel)
    aus = []
    for daten in re.findall(rb"stream\n(.*?)\nendstream", roh, re.S):
        try:
            klar = zlib.decompress(daten)
        except zlib.error:
            continue
        if b" Tj" in klar:
            for t in re.findall(rb"\((.*?)(?<!\\)\) Tj", klar):
                t = re.sub(rb"\\([0-7]{3})", lambda m: bytes([int(m[1], 8)]), t)
                aus.append(re.sub(rb"\\(.)", rb"\1", t).decode("cp1252"))
    return " ".join(aus)


@pytest.fixture(scope="module")
def fertig(tmp_path_factory):
    """Eine gerechnete Mappe je Bild, je Probe als eigene Kopie: Die Bauteilsuche braucht rund sieben Sekunden."""
    vorrat = {}

    def hole(bild, ziel):
        if bild not in vorrat:
            with pytest.MonkeyPatch.context() as mp:
                vorrat[bild] = mappe(tmp_path_factory.mktemp("mappe"), mp, bild)
        return shutil.copytree(vorrat[bild], ziel / "kopie")
    return hole


def vertrag(ordner) -> dict:
    return json.loads((ordner / bruecke.DATEI_ERGEBNIS).read_text(encoding="utf-8"))


# ------------------------------------------------------------------ Satz 1: ein Mangel genügt

@pytest.mark.parametrize("anders,fund", [
    ({"bauteile": {**HEILE_TEILE, "bestanden": False, "bauteile": [
        {"kennung": "Tuer", "art": "Öffnung", "lage": "Süd", "befund": "fehlt", "grund": "weg"}]}}, "Tuer fehlt (weg)"),
    ({"bauteile": {**HEILE_TEILE, "bestanden": False, "erfunden": [
        {"art": "Fenster", "an": "Wand", "ort": "links, an Wand", "anzahl": 1}]}}, "erfunden: Fenster (links, an Wand)"),
    ({"bauteile": {**HEILE_TEILE, "bestanden": False}}, "Kein Bauteil des Hauses ist im Bild wiederzufinden"),
    ({"fenster": {"gehalten": False, "anteil": 0.4999, "schwelle": 0.5}},
     "Fenster: nur 0,49 der Glasfläche gehalten, Schwelle 0,50"),
    ({"fenster": {"gehalten": True, "anteil": 0.9, "schwelle": 0.5, "bauteil_uebermalt": [1],
                  "bauteil_hinweis": "Ein Fenster links"}}, "Ein Fenster links"),
    ({"kanten": {"kanten_iou": 0.2499, "schwelle": 0.25}}, "Kanten am Haus 0,24, Schwelle 0,25"),
    ({"tiefe": {"bestanden": False, "score": 0.3, "schwelle": 0.65}}, "Tiefe 0,30, Schwelle 0,65"),
])
@pytest.mark.parametrize("vorschau", [False, True])
def test_ein_mangel_genuegt_auch_bei_guter_tiefe(anders, fund, vorschau):
    u = urteile(vorschau=vorschau, **anders)
    assert u["bestanden"] is False and u["funde"] == [fund] and u["stand"] == "durchgefallen"


def test_an_der_schwelle_besteht_es_wie_bisher_und_keine_schwelle_ist_gesunken():
    assert urteile(kanten={"kanten_iou": 0.25, "schwelle": 0.25})["bestanden"] is True
    assert (varianten.DECKUNG_KANTEN_IOU_SCHWELLE, varianten.FENSTER_GEHALTEN_SCHWELLE, qa.SCHWELLE_GEOMETRIE) == (
        0.25, 0.5, 0.65)


@pytest.mark.parametrize("anders,stand", [
    ({"bauteile": None}, "nicht gemessen"), ({"bauteile": {"gemessen": False, "grund": "x"}}, "nicht gemessen"),
    ({"bauteile": {**HEILE_TEILE, "bestanden": None, "ungeklaert": ["Tuer"]}}, "offen"),
    ({"kanten": None}, "offen"), ({"tiefe": {"bestanden": None}}, "offen"), ({"tiefe": None}, "offen"),
])
def test_ohne_messung_heisst_es_nie_bestanden_und_nie_durchgefallen(anders, stand):
    u = urteile(**anders)
    assert u["bestanden"] is None and u["stand"] == stand and "bestanden" not in u["wort"]


def test_ein_mangel_geht_vor_offen():
    u = urteile(bauteile={**HEILE_TEILE, "bestanden": None, "ungeklaert": ["Tuer"]},
                kanten={"kanten_iou": 0.1, "schwelle": 0.25})
    assert u["bestanden"] is False


def test_die_bestellung_faellt_durch_und_die_datei_nennt_das_dach(tmp_path):
    """Zwei Kameras, die erste heil: Das falsche Dach geht vor, obwohl beide dieselbe Tiefennote tragen."""
    ordner, _ = bestellung(tmp_path, [HEIL, DACH])
    e = vertrag(ordner)
    assert e["qa"]["verdict"]["passed"] is False and e["qa"]["geometry"]["passed"] is False
    assert "Dach verändert" in e["qa"]["verdict"]["reason"]
    assert [g["wort"] for g in e["geometrie"]] == ["bestanden", "durchgefallen"]
    assert [b["kennung"] for b in e["geometrie"][1]["bauteile"]] == ["Dach"]
    assert e["bildqualitaet"]["wort"] == "noch nicht beurteilt"
    assert any("Eigenschatten" in h for h in e["qa"]["verdict"]["hinweise"])
    assert [k["geometry"]["passed"] for k in e["qa_je_kamera"]] == [True, False]
    befund = abholer.lies_befund(ordner)
    assert [k["geometrie"]["bestanden"] for k in befund["kameras"]] == [True, False]
    kurz = str(abholer.befund_kurz(befund))
    assert "durchgefallen. Dach verändert" in kurz and "Tiefe allein: 0.95" in kurz and "Geometrie: 0.95" not in kurz


def test_die_mappe_laesst_das_falsche_dach_durchfallen(tmp_path, fertig):
    wurzel = fertig(DACH, tmp_path)
    (e,) = eintraege(wurzel)
    assert e["geometrie_bestanden"] is False and e["score"] == 0.954
    f = server._bild_fuer_die_flaeche(e, wurzel)
    assert f["zeichen"] == "durchgefallen" and f["geometrie"]["wort"] == "durchgefallen"
    assert f["geometrie"]["funde"][0].startswith("Dach verändert")
    assert f["bildqualitaet"]["wort"] == "noch nicht beurteilt"
    pdf = text_des_pdf(wurzel)
    assert "Geometrie: durchgefallen" in pdf and "Dach verändert" in pdf and "0 bestanden, 1 durchgefallen" in pdf
    assert "Bildqualität: noch nicht beurteilt" in pdf and "Eigenschatten" in pdf


def test_die_mappe_laesst_das_heile_haus_bestehen_mit_vorbehalt(tmp_path, fertig):
    wurzel = fertig(HEIL, tmp_path)
    (e,) = eintraege(wurzel)
    f = server._bild_fuer_die_flaeche(e, wurzel)
    assert e["geometrie_bestanden"] is True and f["zeichen"] == "bestanden" and "Eigenschatten" in f["satz"]
    pdf = text_des_pdf(wurzel)
    assert "Geometrie: bestanden" in pdf and "Eigenschatten" in pdf and "1 bestanden, 0 durchgefallen" in pdf


def test_ohne_bauteilpass_heisst_kein_bild_bestanden(tmp_path, monkeypatch):
    """Etwa auf einer Grundlage von vor A1806: Dort fehlt der Pass."""
    ohne = paesse(bauteil_id_png=None, bauteil_grund="Kein Bauteilpass bestellt.")
    ordner, _ = bestellung(tmp_path / "a", [HEIL], bericht=ohne)
    e = vertrag(ordner)
    assert e["qa"]["verdict"]["passed"] is False and "NICHT durchgefallen" in e["qa"]["verdict"]["reason"], (
        "an diesem Wort erkennt die Knotenansicht «kein Urteil»")
    assert e["geometrie"][0]["wort"] == "nicht gemessen"
    wurzel = mappe(tmp_path, monkeypatch, HEIL, bericht=ohne)
    (b,) = eintraege(wurzel)
    assert b["geometrie_bestanden"] is None and b["score"] is None
    f = server._bild_fuer_die_flaeche(b, wurzel)
    assert f["zeichen"] == "nicht-gemessen" and "Kein Bauteilpass bestellt" in f["satz"]


@pytest.mark.parametrize("weg", ["abholer", "kette"])
def test_beide_wege_bestellen_den_bauteilpass_mit_wache(tmp_path, monkeypatch, weg):
    """Am Kommando für Blender abgelesen; der Prozess selbst ist ersetzt."""
    befehle = []

    def mit_wache(wache, *, takt_s):
        assert wache is not None

        def starte(cmd, frist):
            befehle.append(cmd)
            raise seams.SeamError("bis hierher")
        return starte
    monkeypatch.setattr(seams, "starter_mit_wache", mit_wache)
    monkeypatch.setattr(seams, "finde_blender", lambda: "blender")
    glb = tmp_path / "haus.glb"
    glb.write_bytes(b"glTF")
    with pytest.raises(seams.SeamError, match="bis hierher"):
        if weg == "abholer":
            abholer.multipass_mit_bauteilen(glb, tmp_path / "aus", up_axis="Y", kamera="sSE")
        else:
            knoten = kette.baue_kette(ifc_path="/tmp/a.ifc", prompt="x").knoten[kette.KNOTEN_MULTIPASS]
            kette._fuehre_multipass(knoten=knoten, eingaben=[{"glb_path": str(glb), "up_axis": "Y"}],
                                    out_dir=tmp_path / "aus")
    assert befehle and befehle[0][-1] == "--bauteile"


# ------------------------------------------------------------------ Satz 2: zwei Angaben

@pytest.mark.parametrize("angabe,wort", [
    (None, "noch nicht beurteilt"), ({}, "noch nicht beurteilt"), ({"urteil": "  "}, "noch nicht beurteilt"),
    ({"urteil": "gut", "von": "mensch"}, "gut"), ({"urteil": "gut", "von": "ki"}, "KI-Urteil: gut"),
    ({"urteil": "gut"}, "Herkunft unbekannt: gut"), ({"urteil": "gut", "von": ["ki"]}, "Herkunft unbekannt: gut"),
    ("gut", "noch nicht beurteilt"),
])
def test_ein_ki_urteil_zur_bildqualitaet_heisst_so(angabe, wort):
    assert qa.bildqualitaet(angabe)["wort"] == wort


def test_das_ki_urteil_steht_auf_seite_und_bericht_und_aendert_die_geometrie_nicht(tmp_path, fertig):
    wurzel = fertig(DACH, tmp_path)
    p = projekt.oeffne(wurzel)["projekt"]
    p["bilder"][0]["herkunft"]["bildqualitaet"] = {"urteil": "sehr schön", "von": "ki"}
    projekt.speichere(p, wurzel)
    f = server._bild_fuer_die_flaeche(eintraege(wurzel)[0], wurzel)
    assert f["bildqualitaet"]["wort"] == "KI-Urteil: sehr schön" and f["zeichen"] == "durchgefallen"
    pdf = text_des_pdf(wurzel)
    assert "Bildqualität: KI-Urteil: sehr schön" in pdf and "Geometrie: durchgefallen" in pdf


# ------------------------------------------------------------------ Satz 3: die Vorschau

def test_eine_vorschau_heisst_nie_bestanden_auch_in_der_datei(tmp_path, monkeypatch):
    monkeypatch.setattr(abholer, "ki_mindest_lange_seite", lambda _name: None)
    ordner, antwort = bestellung(tmp_path, [HEIL, FENSTER], vis={"guete": "vorschau"}, vorschau_lange_seite=128)
    assert antwort["tat"] == abholer.TAT_VERARBEITET, antwort["grund"]
    e = vertrag(ordner)
    assert e["guete"] == "vorschau" and e["qa"]["verdict"]["passed"] is False
    assert e["qa"]["verdict"]["reason"].startswith(kosmo_szene.VORSCHAU_ANFANG)
    assert [g["wort"] for g in e["geometrie"]] == ["Vorschau, Geometrie geprüft"] * 2
    assert [g["bestanden"] for g in e["geometrie"]] == [None, False]
    assert any(f.startswith("OG_Fenster_Sued fehlt") for f in e["geometrie"][1]["funde"])
    assert [k["geometry"]["passed"] for k in e["qa_je_kamera"]] == [False, False]


@pytest.mark.parametrize("funde", [False, True])
def test_eine_vorschau_in_der_mappe_steht_am_bild_in_der_liste_und_im_bericht(tmp_path, fertig, funde):
    wurzel = fertig(HEIL, tmp_path)
    p = projekt.oeffne(wurzel)["projekt"]
    e = p["bilder"][0]
    kanten = {"kanten_iou": 0.1, "schwelle": 0.25} if funde else KANTEN
    haus = urteile(vorschau=True, kanten=kanten)
    e["herkunft"]["geometrie"], e["geometrie_bestanden"] = haus, haus["bestanden"]
    projekt.speichere(p, wurzel)
    f = server._bild_fuer_die_flaeche(eintraege(wurzel)[0], wurzel)
    assert f["geometrie"]["wort"] == "Vorschau, Geometrie geprüft"
    assert f["zeichen"] == ("durchgefallen" if funde else "nicht-beurteilbar")
    pdf = text_des_pdf(wurzel)
    assert "Geometrie: Vorschau, Geometrie geprüft" in pdf and ", 1 Vorschau" in pdf and "0 bestanden" in pdf
    assert ("Kanten am Haus 0,10" in pdf) is funde


# ------------------------------------------------------------------ Satz 4: ältere Ergebnisse

@pytest.mark.parametrize("urteil,wort", [(True, "Grobprüfung bestanden"), (False, "durchgefallen")])
def test_ein_aelteres_bild_behaelt_sein_urteil_mit_datum_und_verfahren(tmp_path, fertig, urteil, wort):
    wurzel = fertig(DACH, tmp_path)
    p = projekt.oeffne(wurzel)["projekt"]
    e = p["bilder"][0]
    del e["herkunft"]["geometrie"]
    e.update(geometrie_bestanden=urteil, zuletzt_vermerkt="2026-10-24T09:00:00Z")
    projekt.speichere(p, wurzel)
    datei = (wurzel / projekt.PROJEKTDATEI).read_bytes()
    alt = eintraege(wurzel)[0]
    vorher = copy.deepcopy(alt)
    f = server._bild_fuer_die_flaeche(alt, wurzel)
    assert f["zeichen"] == ("bestanden" if urteil else "durchgefallen") and f["score"] == 0.954
    assert f["geometrie"]["frueher"] is True and f["geometrie"]["wort"] is None
    pdf = text_des_pdf(wurzel)
    assert f"Urteil: {wort}" in pdf
    assert "Damaliges Urteil: 24.10.2026, Verfahren: nur Tiefe, ohne Bauteilsuche" in pdf
    assert alt == vorher and (wurzel / projekt.PROJEKTDATEI).read_bytes() == datei


def test_eine_aeltere_ergebnisdatei_entsteht_wie_bisher():
    e = kosmo_szene.als_ergebnis("x", [], geometrie_urteil=dict(tiefenlob(), kamera="S"))
    assert "geometrie" not in e and "bildqualitaet" not in e and e["qa"]["verdict"]["passed"] is True


@pytest.mark.parametrize("zeit,wort", [("2026-12-24T10:00:00Z", "24.12.2026"), (None, "Datum unbekannt"),
                                      (5, "Datum unbekannt"), ("gestern", "Datum unbekannt")])
def test_ein_unlesbares_datum_wird_nicht_erfunden(zeit, wort):
    assert qa.tag(zeit) == wort


# ------------------------------------------------------------------ Offen, und kaputte Eingaben

def test_offen_ist_weder_bestanden_noch_durchgefallen(tmp_path, monkeypatch):
    offen = {**HEILE_TEILE, "bestanden": None, "ungeklaert": ["EG_Tuer"]}
    monkeypatch.setattr("aiimaging.bauteilsuche.suche", lambda *a, **k: offen)
    wurzel = mappe(tmp_path, monkeypatch, HEIL)
    (e,) = eintraege(wurzel)
    f = server._bild_fuer_die_flaeche(e, wurzel)
    assert e["geometrie_bestanden"] is None and f["zeichen"] == "nicht-beurteilbar"
    assert f["geometrie"]["wort"] == "offen, bitte ansehen" and "EG_Tuer" in f["satz"] and "Eigenschatten" in f["satz"]
    pdf = text_des_pdf(wurzel)
    assert bericht_pdf._urteil(e) == "offen, bitte ansehen", "so zählt die Vorführkette"
    assert "Geometrie: offen, bitte ansehen" in pdf and "0 bestanden, 0 durchgefallen, 0 ohne Urteil, 1 offen" in pdf


def test_eine_gescheiterte_suche_haelt_den_lauf_nicht_auf_und_besteht_nicht(monkeypatch):
    def kaputt(*a, **k):
        raise KeyError("farbe")
    monkeypatch.setattr("aiimaging.bauteilsuche.suche", kaputt)
    u = abholer.geometrie_der_kamera("weg.png", {}, TIEFE, deckung=KANTEN)
    assert u["bestanden"] is None and u["satz"] == "Bauteile nicht gemessen: Die Bauteilsuche ist gescheitert (KeyError)."


@pytest.mark.parametrize("block", [None, "x", 5, [], {}, {"wort": ""}])
def test_ein_kaputter_eintrag_stoert_die_anzeige_nicht(block):
    e = {"bild": "a.png", "geometrie_bestanden": None, "herkunft": {"geometrie": block}}
    assert qa.zwei_angaben(e)["geometrie"] is None
    assert server._bild_fuer_die_flaeche(e)["zeichen"] == "nicht-gemessen"


GANZ = {"gemessen": True, "bestanden": True}
GUT = {"bestanden": True, "score": 0.95, "schwelle": 0.65}


@pytest.mark.parametrize("kanten", [{"kanten_iou": float("nan"), "schwelle": 0.25}, {"kanten_iou": None, "schwelle": 0.25},
                                    {"kanten_iou": "0.9", "schwelle": 0.25}, {}, None])
def test_eine_unbrauchbare_kantenzahl_heisst_offen_und_nicht_bestanden(kanten):
    haus = qa.geometrieurteil(GUT, bauteile=GANZ, kanten=kanten)
    assert (haus["bestanden"], haus["wort"]) == (None, qa.WORT_OFFEN)


def test_knapp_unter_der_kantenschwelle_faellt_durch_auch_wenn_die_datei_gerundet_ist():
    haus = qa.geometrieurteil(GUT, bauteile=GANZ, kanten=varianten.deckung(True, 0.24996))
    assert haus["werte"]["kanten"] == 0.25 and haus["bestanden"] is False


@pytest.mark.parametrize("grund, bestanden", [("Keine Fassade neben dem Glas — nicht gemessen.", None),
                                              ("Zu wenig Glas im Bild (3 Bildpunkte, unter 0.2%) — nicht gemessen.", True)])
def test_glas_ohne_messung_heisst_offen_ausser_es_ist_kaum_glas_im_bild(grund, bestanden):
    haus = qa.geometrieurteil(GUT, bauteile=GANZ, kanten={"kanten_iou": 0.7, "schwelle": 0.25},
                                        fenster={"anteil": None, "gehalten": None, "grund": grund})
    assert haus["bestanden"] is bestanden


def test_aeltere_leser_der_vertragsdatei_finden_jedes_feld_wie_bisher():
    """Neu sind nur zusätzliche Felder; kein bisheriges verschwindet oder wechselt seine Art."""
    alt = {**GUT, "geom_iou": 0.9, "spearman": 0.95}
    haus = qa.geometrieurteil(alt, bauteile={"gemessen": True, "bestanden": None, "ungeklaert": ["Tuer"],
                                             "vorbehalt": "Satz."}, kanten={"kanten_iou": 0.7, "schwelle": 0.25})

    def datei(urteil):
        return json.loads(json.dumps(kosmo_szene.als_ergebnis("x", [], geometrie_urteil=urteil)))

    def arten(wert, weg=""):
        yield weg, bool if isinstance(wert, bool) else type(wert)
        for k, v in wert.items() if isinstance(wert, dict) else ():
            yield from arten(v, f"{weg}/{k}")

    vorher, nachher = dict(arten(datei(alt))), dict(arten(datei({**alt, "geometrie": haus, "bestanden": None})))
    assert {k: nachher.get(k) for k in vorher} == vorher
    assert {k.split("/")[1] for k in nachher.keys() - vorher.keys() if k.count("/") == 1} == {"geometrie", "bildqualitaet"}


OHNE_TIEFE = {"status": "fehler", "score": None, "bestanden": False, "geom_iou": None, "error": "Schätzer nicht geladen"}


def _kamera(name, stand):
    teile = {"durchgefallen": {"bauteile": [{"kennung": "Dach", "befund": "fehlt", "grund": None}], "bestanden": False},
             "offen": {"bestanden": None, "ungeklaert": ["Tuer"]}}.get(stand, {})
    tiefe = OHNE_TIEFE if stand == "nicht gemessen" else GUT
    haus = qa.geometrieurteil(tiefe, bauteile={**GANZ, **teile}, kanten={"kanten_iou": 0.7, "schwelle": 0.25})
    assert haus["stand"] == stand
    return {**tiefe, "kamera": name, "geometrie": haus, "bestanden": haus["bestanden"]}


@pytest.mark.parametrize("staende", list(itertools.permutations(["durchgefallen", "nicht gemessen", "offen", "bestanden"])))
def test_die_rangfolge_haengt_nicht_an_der_reihenfolge_der_kameras(staende):
    kameras = [_kamera(str(i), stand) for i, stand in enumerate(staende)]
    for erwartet in ("durchgefallen", "nicht gemessen", "offen", "bestanden"):
        assert abholer._schlechtestes(kameras)["geometrie"]["stand"] == erwartet
        kameras = [k for k in kameras if k["geometrie"]["stand"] != erwartet]


@pytest.mark.parametrize("bilder", [[HEIL, DACH], [DACH, HEIL]])
def test_durchgefallen_geht_vor_nicht_gemessen_und_die_andere_kamera_steht_daneben(tmp_path, bilder):
    offen = iter(bilder)
    ordner, _ = bestellung(tmp_path, bilder, qa=lambda *a, **k: (
        dict(OHNE_TIEFE) if next(offen) == HEIL else tiefenlob(*a, **k)))
    e = vertrag(ordner)
    dach, heil = [("s", "sSE")[bilder.index(b)] for b in (DACH, HEIL)]
    grund = e["qa"]["verdict"]["reason"]
    assert grund.startswith(f"GEOMETRIE: durchgefallen, Kamera '{dach}': Dach verändert")
    assert f"GEOMETRIE: nicht gemessen, Kamera '{heil}': Tiefe nicht gemessen: Schätzer nicht geladen" in grund
    assert e["qa"]["geometry"]["geometry_fidelity"] == 0.954, "die Zahlen gehören zur durchgefallenen Kamera"
    assert {g["kamera"]: g["wort"] for g in e["geometrie"]} == {dach: "durchgefallen", heil: "nicht gemessen"}
    assert abholer.lies_befund(ordner)["geometrie_urteil"]["geometrie"]["stand"] == "durchgefallen"
    tore = e["geometry_gates"]
    assert (tore["passed"], tore["released"]) == (False, False) and f"haus_nicht_bestanden:{dach}" in tore["fail_reasons"]


def test_faellt_auch_die_tiefe_durch_nennt_der_grund_trotzdem_das_bauteil():
    haus = qa.geometrieurteil({**GUT, "bestanden": False, "score": 0.4}, kanten={"kanten_iou": 0.7, "schwelle": 0.25},
                              bauteile={**GANZ, "bauteile": [{"kennung": "Dach", "befund": "fehlt", "grund": None}]})
    e = kosmo_szene.als_ergebnis("x", [], geometrie_urteil={**GUT, "score": 0.4, "bestanden": False, "geometrie": haus})
    assert "Dach fehlt" in e["qa"]["verdict"]["reason"]


# ---------------------------------------------------------------- Kein Feld der Datei widerspricht dem Gesamturteil
def _lob_mit_toren(*a, **k):
    """Beide Tore der Tiefe gemessen und erreicht; ohne diese Zahlen bliebe ``geometry_gates`` leer."""
    return {**tiefenlob(*a, **k), "rho_maske": {"rho": 0.93, "gerichtet": 0.93, "anteil_maske": 0.3}}


TEILE = {"bestanden": GANZ,
         "offen": {**GANZ, "bestanden": None, "ungeklaert": ["Tuer"]},
         "nicht gemessen": {"gemessen": False, "bestanden": None, "grund": "Der Lauf hat keinen Bauteilpass."},
         "durchgefallen": {**GANZ, "bestanden": False, "bauteile": [{"kennung": "Dach", "befund": "fehlt", "grund": None}]}}
#: Einzelmessungen, keine Urteile: Die Tiefe kann ihre Schwelle erreichen, während das Haus falsch ist.
EINZELMESSUNG = {"rho_mask_passed", "geom_iou_passed"}
WAHR_HEISST_BESTANDEN = {"passed", "released", "bestanden"}


def _felder(wert, weg=()):
    if isinstance(wert, (dict, list)):
        for k, v in wert.items() if isinstance(wert, dict) else enumerate(wert):
            yield from _felder(v, (*weg, k))
    else:
        yield weg, wert


def _sagt_bestanden(weg, wert) -> bool:
    if wert is True:
        name = str(weg[-1])
        return name not in EINZELMESSUNG and (name in WAHR_HEISST_BESTANDEN or name.endswith(("_passed", "bestanden")))
    if not isinstance(wert, str):
        return False
    rest = re.sub(r"(?i)nicht[ _]bestanden|ohne Urteil «bestanden»|'passed: true'", "", wert)
    return re.search(r"(?i)bestanden", rest) is not None


@pytest.mark.parametrize("vorschau", [False, True])
@pytest.mark.parametrize("staende", [*((s,) for s in TEILE), ("bestanden", "offen"), ("bestanden", "nicht gemessen"),
                                     ("offen", "durchgefallen"), ("nicht gemessen", "durchgefallen")])
def test_kein_feld_der_datei_widerspricht_dem_gesamturteil(tmp_path, monkeypatch, staende, vorschau):
    folge = iter(staende)
    monkeypatch.setattr("aiimaging.bauteilsuche.suche", lambda *a, **k: TEILE[next(folge)])
    zusatz = {"vis": {"guete": "vorschau"}, "vorschau_lange_seite": 128} if vorschau else {}
    if vorschau:                                   # Verkleinert ändern sich Kanten und Glas; hier zählt nur der Ausgang.
        monkeypatch.setattr("aiimaging.varianten.deckung_aus_bildern", lambda *a, **k: varianten.deckung(True, 0.7))
        monkeypatch.setattr("aiimaging.varianten.fenster_aus_bildern", lambda *a, **k: {"anteil": 0.9, "gehalten": True})
    ordner, antwort = bestellung(tmp_path, [HEIL] * len(staende), qa=_lob_mit_toren, **zusatz)
    e = vertrag(ordner)
    ganz = set(staende) == {"bestanden"} and not vorschau
    tore = e["geometry_gates"]
    assert e["qa"]["verdict"]["passed"] is ganz and tore["passed"] is ganz and tore["reason"].startswith("BESTANDEN") is ganz
    if not ganz and "durchgefallen" not in staende:
        assert "NICHT durchgefallen" in tore["reason"], tore["reason"]
    heile = {("s", "sSE")[i] for i, stand in enumerate(staende) if stand == "bestanden" and not vorschau}

    def eigenes_urteil(weg):
        """Ein Eintrag je Kamera darf «bestanden» sagen, wenn genau diese Kamera besteht."""
        return weg[0] in ("geometrie", "qa_je_kamera") and e[weg[0]][weg[1]]["kamera"] in heile
    falsch = [(weg, wert) for weg, wert in _felder(e) if _sagt_bestanden(weg, wert) and not eigenes_urteil(weg)]
    assert ganz or not falsch, falsch


# ---------------------------------------------------------------- Kanten und Fenster kommen auf beiden Wegen an
def _durch_beide_wege(tmp_path, monkeypatch, weg, bild, bericht=None):
    monkeypatch.setattr("aiimaging.bauteilsuche.suche", lambda *a, **k: GANZ)
    if weg == "bestellung":
        (haus,) = vertrag(bestellung(tmp_path, [bild], bericht=bericht)[0])["geometrie"]
        return haus["bestanden"], haus["funde"]
    (eintrag,) = eintraege(mappe(tmp_path, monkeypatch, bild, bericht=bericht))
    return eintrag["geometrie_bestanden"], eintrag["herkunft"]["geometrie"]["funde"]


@pytest.mark.parametrize("weg", ["bestellung", "mappe"])
def test_kanten_unter_der_schwelle_lassen_das_bild_auf_beiden_wegen_durchfallen(tmp_path, monkeypatch, weg):
    """Die Bauteile sind als heil gemeldet; die Kanten misst der echte Weg an echten Bildern (0,2084)."""
    bestanden, funde = _durch_beide_wege(tmp_path, monkeypatch, weg, FENSTER)
    assert bestanden is False and "Kanten am Haus 0,20, Schwelle 0,25" in funde


@pytest.mark.parametrize("weg", ["bestellung", "mappe"])
def test_verlorene_fenster_lassen_das_bild_auf_beiden_wegen_durchfallen(tmp_path, monkeypatch, weg):
    """Bauteile heil, Kanten echt gemessen und gut; nur die Glasmessung meldet 0,20."""
    monkeypatch.setattr("aiimaging.varianten.fenster_aus_bildern",
                        lambda *a, **k: {"anteil": 0.2, "gehalten": False, "schwelle": 0.5})
    glas = paesse(material_id_tabelle=[{"name": "Glas", "farbe_srgb_8bit": [1, 2, 3]}])
    bestanden, funde = _durch_beide_wege(tmp_path, monkeypatch, weg, HEIL, glas)
    assert bestanden is False and funde == ["Fenster: nur 0,20 der Glasfläche gehalten, Schwelle 0,50"]
