"""Jedes Feld darf verbogen sein: Die Mappe geht auf, nennt das Feld und verliert nichts (A1630).

Geöffnet wird über den Dienst, wie die Seite es tut.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

WURZEL = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(WURZEL / "src"), str(WURZEL / "tests"), str(WURZEL / "oberflaeche")]

from test_a1492_glb_verweis import platte  # noqa: E402, F401
from test_a1519_alte_mappe import _rechne, geraet  # noqa: E402, F401
from test_a1553_abdruck_text import _aendere, _seite, mappe  # noqa: E402, F401

from aiimaging import arbeitsgang, mappenpaket, projekt  # noqa: E402

#: Feld → (Weg in der Datei, was es sein müsste)
FELDER = {
    "einstellungen": (("einstellungen",), dict), "bilder": (("bilder",), list), "skizzen": (("skizzen",), list),
    "modell_fassungen": (("modell_fassungen",), list), "import.hinweise": (("import", "hinweise"), list),
    "modell.einlass": (("modell", "einlass"), dict),
}
WERTE = {"text": "abc", "zahl": 7, "liste": [1], "objekt": {"a": 1}, "leerer-text": "", "wahr": True,
         "leere-liste": [], "leeres-objekt": {}, "null": None}


def _falsch(feld, wert) -> bool:
    return wert is not None and not isinstance(wert, FELDER[feld][1])


FAELLE = [(feld, name) for feld in FELDER for name in WERTE]
NAMEN = [f"{f}-{n}" for f, n in FAELLE]


def _satz(seite, feld) -> list[str]:
    return [h for h in seite["import"]["hinweise"] if h.startswith(projekt.FELD_ANFANG) and f"«{feld}»" in h]


@pytest.mark.parametrize("feld, name", FAELLE, ids=NAMEN)
def test_die_mappe_geht_auf_nennt_das_feld_und_bleibt_wie_sie_ist(mappe, feld, name):
    wert = WERTE[name]
    vorher = _aendere(mappe, FELDER[feld][0], wert)
    seite = _seite(mappe)
    # Eine Liste mit fremden Einträgen ist selbst richtig, ihre Einträge sind es nicht.
    fremde_eintraege = name == "liste" and FELDER[feld][1] is list
    assert bool(_satz(seite, feld)) == (_falsch(feld, wert) or fremde_eintraege)
    assert (mappe / projekt.PROJEKTDATEI).read_bytes() == vorher
    assert not list(mappe.glob(projekt.PROJEKTDATEI + ".vorher*"))


@pytest.mark.parametrize("feld, name", FAELLE, ids=NAMEN)
def test_neu_laden_und_speichern_verlieren_nichts(mappe, platte, feld, name):
    wert = WERTE[name]
    vorher = _aendere(mappe, FELDER[feld][0], wert)
    assert arbeitsgang.ersetze_modell(mappe, platte / "haus.obj")["ersetzt"]
    projekt.speichere(projekt.oeffne(mappe)["projekt"], mappe)
    datei = (mappe / projekt.PROJEKTDATEI).read_text(encoding="utf-8")
    assert projekt.FELD_ANFANG not in datei                                   # der Satz wird nicht gespeichert
    kopien = list(mappe.glob(projekt.PROJEKTDATEI + ".vorher*"))
    if _falsch(feld, wert) or (name == "liste" and FELDER[feld][1] is list):
        assert [k.read_bytes() for k in kopien] == [vorher]
        assert projekt.BESCHAEDIGT in json.loads(datei)
    else:
        assert not kopien


@pytest.mark.parametrize("feld", ["bilder", "skizzen", "modell_fassungen", "import.hinweise"])
def test_heile_eintraege_daneben_bleiben(mappe, feld):
    heil = {"import.hinweise": "Bitte ansehen.", "bilder": {"bild": "a.png"}, "skizzen": {"skizze": "s.png"},
            "modell_fassungen": {"fassung": 1, "pfad": "haus.obj"}}[feld]
    _aendere(mappe, FELDER[feld][0], [7, heil, ["x"]])
    p = projekt.oeffne(mappe)["projekt"]
    liste = p["import"]["hinweise"] if feld == "import.hinweise" else p[feld]
    assert heil in liste and 7 not in liste and ["x"] not in liste
    projekt.speichere(p, mappe)
    weg = json.loads((mappe / projekt.PROJEKTDATEI).read_text(encoding="utf-8"))[projekt.BESCHAEDIGT]
    assert (weg[f"{feld}[0]"], weg[f"{feld}[2]"]) == (7, ["x"])


def test_ein_kaputter_weg_in_einer_frueheren_fassung_haelt_das_ersetzen_nicht_auf(mappe, platte):
    _aendere(mappe, ("modell_fassungen",), [{"fassung": 1, "pfad": "a\x00b"}])
    assert _satz(_seite(mappe), "modell_fassungen")
    assert arbeitsgang.ersetze_modell(mappe, platte / "haus.obj")["ersetzt"]


def test_ein_zweiter_schaden_ueberschreibt_den_ersten_nicht(mappe):
    for wert in ("eins", "zwei"):
        _aendere(mappe, ("einstellungen",), wert)
        projekt.speichere(projekt.oeffne(mappe)["projekt"], mappe)
    p = projekt.oeffne(mappe)["projekt"]
    assert {"eins", "zwei"} <= set(p[projekt.BESCHAEDIGT].values())
    assert len(list(mappe.glob(projekt.PROJEKTDATEI + ".vorher*"))) == 2


def test_beschaedigte_hinweise_machen_den_import_nicht_kaputt(mappe):
    _aendere(mappe, ("import", "hinweise"), 7)
    assert projekt.oeffne(mappe)["modell_stand"] == projekt.MODELL_UNVERAENDERT


@pytest.mark.parametrize("feld", FELDER)
def test_gerechnet_wird_ohne_das_beschaedigte_und_ohne_bestanden(mappe, feld):
    _aendere(mappe, FELDER[feld][0], "abc")
    knoten, gerechnet, _ = _rechne(mappe)
    assert (knoten["status"], gerechnet) == ("ok", 1)
    assert _seite(mappe)["bilder"] == []


def test_derselbe_schaden_ein_zweites_mal_bekommt_auch_eine_kopie(mappe):
    stände = []
    for name in ("Haus", "Hof"):
        _aendere(mappe, ("name",), name)
        stände.append(_aendere(mappe, ("einstellungen",), "eins"))
        projekt.speichere(projekt.oeffne(mappe)["projekt"], mappe)
    assert sorted(k.read_bytes() for k in mappe.glob(projekt.PROJEKTDATEI + ".vorher*")) == sorted(stände)


def test_ein_ordner_mit_dem_namen_der_kopie_haelt_das_speichern_nicht_auf(mappe):
    vorher = _aendere(mappe, ("einstellungen",), "eins")
    (mappe / (projekt.PROJEKTDATEI + ".vorher")).mkdir()
    projekt.speichere(projekt.oeffne(mappe)["projekt"], mappe)
    assert (mappe / (projekt.PROJEKTDATEI + ".vorher-2")).read_bytes() == vorher


# ── Runde 2 ─────────────────────────────────────────────────────────────────────────────────
# M1: ein fremder ganzer Block zusammen mit jedem anderen Feld.
ALLE_WEGE = {**{f: weg for f, (weg, _) in FELDER.items()}, "import": ("import",), "modell": ("modell",)}
PAARE = [(block, feld, wert) for block in ("import", "modell") for feld, weg in ALLE_WEGE.items()
         if feld != block and weg[0] != block for wert in ("null", "text", "zahl", "liste", "wahr")]


@pytest.mark.parametrize("block, feld, name", PAARE, ids=["-".join(p) for p in PAARE])
def test_zwei_schaeden_halten_die_mappe_nicht_auf(mappe, platte, block, feld, name):
    _aendere(mappe, ALLE_WEGE[feld], "abc")
    vorher = _aendere(mappe, (block,), WERTE[name])
    assert _seite(mappe)["import"] is not None
    assert (mappe / projekt.PROJEKTDATEI).read_bytes() == vorher
    assert arbeitsgang.ersetze_modell(mappe, platte / "haus.obj")["ersetzt"]
    assert _seite(mappe)["modell"]["stand"]


# B1: Ist ein Feld wieder heil, geht sein Satz; die Kopie bleibt.
def _speichere(mappe, aendern=lambda p: None):
    p = projekt.oeffne(mappe)["projekt"]
    aendern(p)
    projekt.speichere(p, mappe)


HEILUNG = {
    "einstellungen": lambda p: p.setdefault("einstellungen", {}).update(prompt="neu"),
    "bilder": lambda p: p.setdefault("bilder", []).append({"bild": "neu.png"}),
    "skizzen": lambda p: p.setdefault("skizzen", []).append({"skizze": "neu.png"}),
}


@pytest.mark.parametrize("feld", FELDER)
def test_der_satz_bleibt_solange_nichts_neues_dasteht(mappe, feld):
    _aendere(mappe, FELDER[feld][0], "abc")
    for _ in range(3):
        _speichere(mappe, lambda p: p.update(name="anders"))
        assert _satz(_seite(mappe), feld)


@pytest.mark.parametrize("feld", HEILUNG)
def test_neu_gewaehlt_nimmt_den_satz_weg_und_laesst_die_kopie(mappe, feld):
    vorher = _aendere(mappe, FELDER[feld][0], "abc")
    _speichere(mappe, HEILUNG[feld])
    assert not _satz(_seite(mappe), feld)
    assert [k.read_bytes() for k in mappe.glob(projekt.PROJEKTDATEI + ".vorher*")] == [vorher]


@pytest.mark.parametrize("feld", ["modell.einlass", "import.hinweise", "modell_fassungen"])
def test_modell_neu_geladen_nimmt_den_satz_weg(mappe, platte, feld):
    _aendere(mappe, FELDER[feld][0], "abc")
    assert arbeitsgang.ersetze_modell(mappe, platte / "haus.obj")["ersetzt"]
    assert not _satz(_seite(mappe), feld)


def test_ein_fremder_eintrag_bleibt_genannt_bis_die_liste_sich_aendert(mappe):
    _aendere(mappe, ("bilder",), [7, {"bild": "a.png"}])
    _speichere(mappe)
    assert _satz(_seite(mappe), "bilder")
    _speichere(mappe, HEILUNG["bilder"])
    assert not _satz(_seite(mappe), "bilder")


def test_ein_neuer_schaden_wird_wieder_genannt(mappe):
    _aendere(mappe, ("einstellungen",), "abc")
    _speichere(mappe, HEILUNG["einstellungen"])
    assert not _satz(_seite(mappe), "einstellungen")
    _speichere(mappe)                                                        # «heil» steht jetzt in der Datei
    _aendere(mappe, ("einstellungen",), "def")
    assert _satz(_seite(mappe), "einstellungen")
    _speichere(mappe)
    assert _satz(_seite(mappe), "einstellungen")


@pytest.mark.parametrize("feld, leer", [("einstellungen", {}), ("bilder", []), ("skizzen", [])])
def test_nur_angelegt_ist_nicht_neu_gewaehlt(mappe, feld, leer):
    _aendere(mappe, FELDER[feld][0], "abc")
    _speichere(mappe, lambda p: p.setdefault(feld, leer))
    assert _satz(_seite(mappe), feld)


# B2: Die Liste am Heim-PC.
def test_die_liste_am_heim_pc_nennt_eine_offene_mappe_nicht_unlesbar(mappe):
    _aendere(mappe, ("bilder",), 7)
    zeile = mappenpaket._auskunft(mappe)
    assert zeile["hinweis"] == mappenpaket.SATZ_BILDERLISTE
    _speichere(mappe)
    assert mappenpaket._auskunft(mappe)["hinweis"] == mappenpaket.SATZ_BILDERLISTE
    _speichere(mappe, HEILUNG["bilder"])
    assert mappenpaket._auskunft(mappe)["hinweis"] != mappenpaket.SATZ_BILDERLISTE
