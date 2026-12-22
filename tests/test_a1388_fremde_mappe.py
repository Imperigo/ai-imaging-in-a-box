"""«Fremde Mappe bleibt heil» (A1388): zwei Restfälle aus der Gegenlesung von A1358.

H1 · Eine alte Mappe, das Modell ist eine glb bei einer anderen Person, und die Datei fehlt genau
beim ersten Speichern. Kam sie wieder, war das Modell da, aber ``import.glb`` zeigte auf nichts.
H2 · Die Mappe liegt im Heim der anderen Person, das Modell steht mit vollem Weg darin. Beim
Speichern wurde aus ``../../u.ply`` ein ``../<nutzer>/u.ply``.

Echte Mappen auf der Platte, gerechnet wird über den Weg des Produkts (``arbeitsgang``, ``knotenweg``).
"""
from __future__ import annotations

import json
import os

import pytest

from aiimaging import arbeitsgang, knotenweg, projekt
from test_a1302_geteilter_ordner import _gefunden, _glb
from test_a1358_kein_fremder_name import (  # noqa: F401 — die Lagen sind dieselben
    KOLLEGIN, PLATZ, _anders, _fehlt, _gross, _text, heime, kleine_schwelle)


def _schreibe(mappe, p) -> None:
    (mappe / projekt.PROJEKTDATEI).write_text(json.dumps(p), encoding="utf-8")


def _alte_mappe(mappe, modell, **aendern) -> dict:
    """Wie die 0.3.77 sie schrieb: der Name im relativen Weg, kein gemerkter Abdruck."""
    arbeitsgang.lege_an(mappe, modell)
    p = json.loads(_text(mappe))
    p.pop("verborgene_wege", None)
    p["import"].pop("glb_abdruck", None)
    p["modell"]["pfad"] = p["import"]["glb"] = os.path.relpath(modell, mappe)
    p.update(aendern)
    _schreibe(mappe, p)
    return p


def _speichere(mappe) -> dict:
    projekt.speichere(projekt.oeffne(mappe)["projekt"], mappe)
    return json.loads(_text(mappe))


def _speichere_ohne(mappe, modell) -> dict:
    """Speichern, während die Datei gerade fehlt; danach ist sie wieder da."""
    weg = modell.with_name("gerade-weg")
    modell.rename(weg)
    p = _speichere(mappe)
    weg.rename(modell)
    return p


# ------------------------------------------------------------ Satz 1: die glb kommt wieder

def test_die_glb_die_beim_ersten_speichern_fehlt_wird_wieder_gefunden(heime):
    ich, sie = heime
    modell, mappe = _glb(sie / "haus.glb"), ich / "mappe"
    _alte_mappe(mappe, modell)
    p = _speichere_ohne(mappe, modell)
    assert KOLLEGIN not in _text(mappe) and str(sie.parent) not in _text(mappe)
    assert p["import"]["glb"] == p["modell"]["pfad"] == f"../../{PLATZ}/haus.glb"
    _gefunden(projekt.oeffne(mappe), mappe, modell)
    assert knotenweg.glb_der_mappe(mappe).samefile(modell)
    for _ in range(3):                                  # und es bleibt so
        q = _speichere(mappe)
        assert knotenweg.glb_der_mappe(mappe).samefile(modell)
        assert projekt.glb_stand(q, mappe)["stand"] == projekt.GLB_UNVERAENDERT


@pytest.mark.parametrize("gemerkt", [True, False])
def test_eine_schon_beschaedigte_mappe_heilt_nur_mit_beleg(heime, gemerkt):
    """So liess die Fassung mit A1358 sie zurück: «./» im Weg der glb. Genauso sieht die glb einer
    dritten Person aus (Runde 2). Nur der Abdruck der glb unterscheidet die beiden; ohne ihn sagt
    der Modell-Knoten, welche Datei fehlt, und die Mappe bleibt, wie sie ist."""
    ich, sie = heime
    modell, mappe = _glb(sie / "haus.glb"), ich / "mappe"
    p = _alte_mappe(mappe, modell)
    if gemerkt:
        p["import"]["glb_abdruck"] = projekt.glb_abdruck(modell)
    p["modell"]["pfad"], p["import"]["glb"] = f"../../{PLATZ}/haus.glb", f"../.././{PLATZ}/haus.glb"
    p["verborgene_wege"] = {p["modell"]["pfad"]: p["modell"]["abdruck"]}
    _schreibe(mappe, p)
    assert not projekt.loese_pfad(p["import"]["glb"], mappe).exists()
    q = _speichere(mappe)
    _gefunden(projekt.oeffne(mappe), mappe, modell)
    knoten = knotenweg.mappe_fuer_knoten(mappe)
    satz = knoten["glb_stand"]["satz"]
    if gemerkt:
        assert knotenweg.glb_der_mappe(mappe).samefile(modell) and satz == "" and knoten["glb"]
        return
    assert knotenweg.glb_der_mappe(mappe) is None and q["import"] == p["import"]
    assert "«haus.glb»" in satz and "neu wählen" in satz and PLATZ not in satz
    assert knoten["glb"] is None and knoten["grund"] == satz, "Ohne glb zeigt der Knoten nur den Grund."


def test_eine_mappe_ohne_modell_sagt_weiter_ihren_satz(heime):
    ich, _ = heime
    modell, mappe = _glb(ich / "haus.glb"), ich / "mappe"
    p = _alte_mappe(mappe, modell)
    p["import"] = {}
    _schreibe(mappe, p)
    assert "hat noch kein Modell" in knotenweg.mappe_fuer_knoten(mappe)["grund"]
    arbeitsgang.ersetze_modell(mappe, modell)
    modell.unlink()                                     # im eigenen Heim: wie bisher
    assert "hat noch kein Modell" in knotenweg.mappe_fuer_knoten(mappe)["grund"]


def test_derselbe_weg_an_anderer_stelle_wird_ebenso_gefunden(heime):
    ich, sie = heime
    modell, mappe = _glb(sie / "haus.glb"), ich / "mappe"
    _alte_mappe(mappe, modell, einstellungen={"vergleich": os.path.relpath(modell, mappe)})
    p = _speichere_ohne(mappe, modell)
    assert projekt.loese_pfad(p["einstellungen"]["vergleich"], mappe).samefile(modell)


# ------------------------------------------------------------ Satz 3: nie ein anderes Modell

def test_kommt_eine_andere_datei_zurueck_wird_sie_nicht_genommen(heime):
    ich, sie = heime
    modell, mappe = _glb(sie / "haus.glb"), ich / "mappe"
    _alte_mappe(mappe, modell)
    _speichere_ohne(mappe, modell)
    _anders(modell)
    _anders(sie.parent / "dritter" / "haus.glb")
    _fehlt(projekt.oeffne(mappe))
    assert not projekt.loese_pfad(json.loads(_text(mappe))["import"]["glb"], mappe).exists()


def test_modell_und_vorige_fassung_am_selben_weg_bleiben_getrennt(heime):
    """Die Datei wurde am selben Ort neu ausgegeben: Die glb gehört zum Modell, nicht zur Fassung."""
    ich, sie = heime
    modell, mappe = _glb(sie / "haus.glb"), ich / "mappe"
    alt = projekt.fingerabdruck(modell)
    _anders(modell)
    _alte_mappe(mappe, modell, modell_fassungen=[
        {"fassung": 1, "pfad": os.path.relpath(modell, mappe), "abdruck": alt}])
    p = _speichere_ohne(mappe, modell)
    assert knotenweg.glb_der_mappe(mappe).samefile(modell)
    assert not projekt.loese_pfad(p["modell_fassungen"][0]["pfad"], mappe).exists()


def test_die_gleichnamige_datei_einer_dritten_person_wird_nie_zum_modell(heime):
    """Beide fehlen beim ersten Speichern. Danach unterscheidet sie nur ein «./»."""
    ich, sie = heime
    modell, mappe = _glb(sie / "haus.glb"), ich / "mappe"
    fremd = _anders(sie.parent / "dritter" / "haus.glb")
    _alte_mappe(mappe, modell, einstellungen={"vergleich": os.path.relpath(fremd, mappe)})
    fremd.rename(fremd.with_name("weg"))
    _speichere_ohne(mappe, modell)
    for _ in range(3):
        q = _speichere(mappe)
        assert not projekt.loese_pfad(q["einstellungen"]["vergleich"], mappe).exists()
        assert knotenweg.glb_der_mappe(mappe).samefile(modell)


@pytest.mark.parametrize("beide_fehlen", [True, False])
@pytest.mark.parametrize("gemerkt", [True, False])
def test_die_glb_einer_dritten_person_wird_nie_zum_modell(heime, gemerkt, beide_fehlen):
    """Runde 2, M1: gleicher Dateiname, gleicher restlicher Weg, andere Person. Beim zweiten
    Speichern nahm die Mappe das Modell der Kollegin als glb."""
    ich, sie = heime
    modell, mappe = _glb(sie / "haus.glb"), ich / "mappe"
    fremd = _anders(sie.parent / "dritter" / "haus.glb")
    p = _alte_mappe(mappe, modell)
    p["import"]["glb"] = os.path.relpath(fremd, mappe)
    if gemerkt:
        p["import"]["glb_abdruck"] = projekt.glb_abdruck(fremd)
    _schreibe(mappe, p)
    fremd.rename(fremd.with_name("weg"))
    _speichere_ohne(mappe, modell) if beide_fehlen else _speichere(mappe)
    for _ in range(3):
        assert knotenweg.glb_der_mappe(mappe) is None
        _speichere(mappe)
    _gefunden(projekt.oeffne(mappe), mappe, modell)


def test_eine_glb_an_einem_andern_ort_bekommt_nicht_den_abdruck_des_modells(heime):
    ich, sie = heime
    modell, mappe = _glb(sie / "haus.glb"), ich / "mappe"
    p = _alte_mappe(mappe, modell)
    p["import"]["glb"] = os.path.relpath(sie / "umgewandelt" / "haus.glb", mappe)
    _schreibe(mappe, p)
    p = _speichere(mappe)
    assert p["import"]["glb"] == f"../../{PLATZ}/umgewandelt/haus.glb"
    assert p["import"]["glb"] not in p["verborgene_wege"]


def test_anfang_und_ende_sind_auch_fuer_die_glb_kein_beleg(heime, kleine_schwelle):
    ich, sie = heime
    modell, mappe = _gross(sie / "haus.glb", b"ORIGINAL"), ich / "mappe"
    mappe.mkdir()
    p = projekt.neu(mappe, modell)
    p["import"] = {"glb": p["modell"]["pfad"]}
    _schreibe(mappe, p)
    p = _speichere_ohne(mappe, modell)
    assert "verborgene_wege" not in p
    _gross(sie.parent / "dritter" / "haus.glb", b"VARIANTE")
    assert not projekt.loese_pfad(p["import"]["glb"], mappe).exists()


# ------------------------------------------------------------ Satz 2: relative Wege bleiben

WEGE = ["../../u.ply", "../..", "..", "../u.ply", "../neben/u.ply", "../plan ../../alt.ply",
        "bilder/a.png", "./x.png", "siehe .. und ../.. oben"]


@pytest.mark.parametrize("tiefe", ["mappe", "projekte/mappe", "a/b/mappe"])
def test_relative_wege_bleiben_zeichen_fuer_zeichen(heime, tiefe):
    """Die Mappe liegt im Heim der Kollegin, das Modell steht mit vollem Weg darin."""
    ich, sie = heime
    modell, mappe = _glb(sie / "haus.glb"), sie / tiefe
    p = _alte_mappe(mappe, modell, einstellungen={"wege": WEGE, "../../u.ply": 1})
    p["modell"]["pfad"] = p["import"]["glb"] = str(modell)
    _schreibe(mappe, p)
    for _ in range(2):
        q = _speichere(mappe)
        assert q["einstellungen"] == {"wege": WEGE, "../../u.ply": 1}
        assert KOLLEGIN not in _text(mappe) and str(sie.parent) not in _text(mappe)


def test_die_datei_hinter_dem_relativen_weg_wird_weiter_gefunden(heime):
    ich, sie = heime
    modell, mappe, ply = _glb(sie / "haus.glb"), sie / "projekte" / "mappe", sie / "u.ply"
    ply.write_bytes(b"ply\n")
    p = _alte_mappe(mappe, modell, einstellungen={"kontext_ply": "../../u.ply"})
    p["modell"]["pfad"] = str(modell)
    _schreibe(mappe, p)
    q = _speichere(mappe)
    assert projekt.loese_pfad(q["einstellungen"]["kontext_ply"], mappe).samefile(ply)


@pytest.mark.parametrize("fehlt", [False, True])
def test_der_volle_weg_im_selben_heim_wird_relativ_und_das_modell_bleibt(heime, fehlt):
    """Relativ zur Mappe nennt er niemanden, und es ist derselbe Ort: Nichts wird gesucht."""
    ich, sie = heime
    modell, mappe = _glb(sie / "haus.glb"), sie / "projekte" / "mappe"
    p = _alte_mappe(mappe, modell)
    p["modell"]["pfad"] = p["import"]["glb"] = str(modell)
    _schreibe(mappe, p)
    p = _speichere_ohne(mappe, modell) if fehlt else _speichere(mappe)
    assert p["modell"]["pfad"] == p["import"]["glb"] == "../../haus.glb"
    assert p["regel3_ersetzt"] >= 2
    _gefunden(projekt.oeffne(mappe), mappe, modell)
    assert knotenweg.glb_der_mappe(mappe).samefile(modell)


def test_ein_voller_weg_zu_einer_andern_person_wird_nicht_relativ(heime):
    ich, sie = heime
    modell, mappe = _glb(sie / "haus.glb"), ich / "mappe"
    p = _alte_mappe(mappe, modell)
    p["modell"]["pfad"] = str(modell)
    _schreibe(mappe, p)
    p = _speichere(mappe)
    assert KOLLEGIN not in _text(mappe)
    assert p["modell"]["pfad"].endswith(f"home/{PLATZ}/haus.glb")
    _fehlt(projekt.oeffne(mappe))


def test_der_volle_weg_ins_eigene_heim_wird_heimrelativ(heime, tmp_path):
    """Dieselbe Regel, die Mappe liegt auf einem Datenlaufwerk: «~» nennt niemanden."""
    ich, _ = heime
    modell, mappe = _glb(ich / "haus.glb"), tmp_path / "daten" / "mappe"
    p = _alte_mappe(mappe, modell)
    p["modell"]["pfad"] = p["import"]["glb"] = str(modell)
    _schreibe(mappe, p)
    assert _speichere(mappe)["modell"]["pfad"] == "~/haus.glb"
    _gefunden(projekt.oeffne(mappe), mappe, modell)


def test_der_relative_weg_durch_einen_namen_ersetzt_den_vollen_nicht(heime, tmp_path, monkeypatch):
    """Ein Verweis im gemeinsamen Heim führt zu einer dritten Person."""
    ich, sie = heime
    dritte = _glb(sie.parent / "dritte-person" / "haus.glb")
    (sie / "geteilt").symlink_to(dritte.parent, target_is_directory=True)
    mappe = sie / "mappe"
    p = _alte_mappe(mappe, dritte)
    p["modell"]["pfad"] = str(sie / "geteilt" / "haus.glb")
    _schreibe(mappe, p)
    _speichere(mappe)
    assert "dritte-person" not in _text(mappe) and KOLLEGIN not in _text(mappe)


def test_der_name_im_relativen_weg_faellt_weiterhin(heime):
    """Gegenprobe zu Satz 2: Nur wer niemanden nennt, bleibt stehen."""
    ich, sie = heime
    modell, mappe = _glb(sie / "haus.glb"), ich / "projekte" / "mappe"
    _alte_mappe(mappe, modell, einstellungen={"notiz": f"liegt unter ../../../{KOLLEGIN}/plan"})
    q = _speichere(mappe)
    assert q["einstellungen"]["notiz"] == f"liegt unter ../../../{PLATZ}/plan"


def test_ohne_summe_ist_ein_abdruck_kein_beleg():
    leer = {"art": None, "groesse_byte": None, "summe": None}
    voll = {"art": "voll", "groesse_byte": 5, "summe": "a"}
    assert projekt._selbe_datei(voll, dict(voll, vermerkt="heute"))
    for a, b in ((leer, leer), (None, None), (voll, leer), (voll, dict(voll, groesse_byte=6))):
        assert not projekt._selbe_datei(a, b)
