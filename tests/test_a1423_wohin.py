"""A1423 «Laden sagt wohin»: Heisst die offene Mappe anders als die Datei, wird gefragt, bevor etwas
entsteht, und nach dem Laden steht da, in welcher Mappe das Modell liegt und was in der alten blieb.

Der Fund (Gegenlesung A1388): Aus der offenen «Umbau» und einer haus.glb wurde still die Mappe
«haus»; Bilder und Skizzen lagen in «Umbau», und niemand sagte es.

Gefahren wie A1339 gegen den echten ``server.py``, die Seite und die Knotenansicht in Chromium.
"""
from __future__ import annotations

import json
import shutil
import time
import urllib.parse

import pytest

from aiimaging import modellladen, projekt
from conftest import _mini_png
from test_a0851_klick_zum_bild import _Flaeche, _Offen, server_modul  # noqa: F401
from test_a1197_z_oben import SZENE_Y_OBEN, _schreibe
from test_a1339_gleicher_name import (FENSTER, _KNOTENFRAGE, _abzug, _antworte, _fassung, _frage,
                                      _knotenansicht, _lade, _ruf, _stand, _waehle_datei,
                                      browser, haeuser)  # noqa: F401

DATEI = "haus.glb"
EINSTELLUNGEN = {"prompt": "Seehaus", "auge": [1.0, 2.0, 1.6], "blick_auf": [5.0, 5.0, 4.0],
                 "up_axis": "Y"}
BLEIBT = ("bilder", "skizzen", "laeufe", "einstellungen", "name")
GEBLIEBEN = "Bilder und Skizzen bleiben in der Mappe «Umbau»."


def _oeffne(adresse, mappe) -> None:
    code, d = _ruf(adresse, "api/projekt?ordner=" + urllib.parse.quote(str(mappe)))
    assert code == 200, d
    # Der Server antwortet, bevor er die Mappe vermerkt (A1481). Die zweite Anfrage wartet in der Reihe,
    # bis das geschehen ist.
    assert _ruf(adresse, "api/projekt")[1]["ordner"] == str(mappe)


def _laden(adresse) -> dict:
    return _ruf(adresse, "knoten/modell-laden")[1]["laden"]


@pytest.fixture
def lage(server_modul, tmp_path, haeuser):
    """Offen ist «Umbau» mit dem Modell haus.glb, zwei Bildern, einer Skizze, einer Notiz."""
    ort = tmp_path / "mappen"
    ort.mkdir()
    with _Flaeche(server_modul, ort / "Start") as adresse:
        assert _lade(adresse, haeuser[0], DATEI)["stand"] == "geladen"
        mappe = ort / "Umbau"
        (ort / "haus").rename(mappe)
        auf = projekt.oeffne(mappe)["projekt"]
        auf["einstellungen"].update(EINSTELLUNGEN)
        for name in ("bild_001.png", "bild_002.png"):
            (mappe / name).write_bytes(_mini_png(960, 540))
            projekt.vermerke_bild(auf, bild=name, schicht="ai-imaging-layer")
        (mappe / "skizze_001.png").write_bytes(_mini_png(960, 540))
        projekt.vermerke_skizze(auf, skizze="skizze_001.png", ueber="bild_001.png", bemerkung="Dach prüfen")
        projekt.speichere(auf, mappe)
        _oeffne(adresse, mappe)
        yield adresse, mappe, ort


#: Der Kontrast jedes Knopfs der Frage, sein Grund Schicht für Schicht zusammengesetzt: Der betonte
#: Knopf hat einen halbdurchsichtigen, den die Messung aus A1339 für deckend hielte.
_KONTRAST = """(() => { const c = document.createElement('canvas').getContext('2d', {willReadFrequently: true});
  const punkt = () => [...c.getImageData(0, 0, 1, 1).data];
  const male = (f) => { c.fillStyle = f; c.fillRect(0, 0, 1, 1); };
  const hell = ([r, g, b]) => { const l = [r, g, b].map((v) => { v /= 255;
    return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; });
    return 0.2126 * l[0] + 0.7152 * l[1] + 0.0722 * l[2]; };
  return [...document.querySelectorAll('[data-testid=modell-frage] [data-testid^=modell-antwort]')].map((k) => {
    const lagen = []; for (let e = k; e; e = e.parentElement) lagen.unshift(getComputedStyle(e).backgroundColor);
    male('white'); lagen.forEach(male); const grund = hell(punkt());
    male(getComputedStyle(k).color); const schrift = hell(punkt());
    return (Math.max(grund, schrift) + 0.05) / (Math.min(grund, schrift) + 0.05); }); })()"""


def _mappen(ort) -> list[str]:
    return sorted(m.parent.name for m in ort.glob(f"*/{projekt.PROJEKTDATEI}"))


# ---------------------------------------------------------------------------- Satz 1

@pytest.mark.parametrize("welche", [0, 1], ids=["gleicher-inhalt", "neue-fassung"])
def test_heisst_die_offene_mappe_anders_wird_gefragt_und_nichts_aendert_sich(lage, haeuser, welche):
    adresse, _, ort = lage
    vorher = _abzug(ort)
    laden = _lade(adresse, haeuser[welche], DATEI)
    assert laden["stand"] == "fehler" and _abzug(ort) == vorher and _mappen(ort) == ["Umbau"]
    satz = laden["satz"]
    assert satz.startswith("Nichts geändert. Entscheide auf der Web-Seite der Visbox"), satz
    assert "«Umbau»" in satz and "«haus.glb»" in satz and str(ort) not in satz
    frage = _frage(adresse)
    assert frage["art"] == "andere_mappe" and frage["kennung"] == laden["frage_mappe"] and laden["frage"] is None
    assert (frage["mappe"], frage["neue_mappe"], frage["vorhanden"]) == ("Umbau", "haus", None)
    assert str(ort) not in json.dumps(frage)


def test_noch_einmal_laden_ist_keine_antwort_und_nichts_heisst_nichts(lage, haeuser):
    adresse, _, ort = lage
    vorher = _abzug(ort)
    kennungen = {_lade(adresse, haeuser[1], DATEI)["frage_mappe"] for _ in range(3)}
    assert len(kennungen) == 1
    assert _antworte(adresse, "nichts") == (200, {"laden": None})
    assert _frage(adresse) is None and _abzug(ort) == vorher


def test_eine_andere_datei_mit_gleichem_inhalt_bekommt_ihre_eigene_frage(lage, haeuser):
    adresse, _, ort = lage
    _lade(adresse, haeuser[1], DATEI)
    _lade(adresse, haeuser[1], "garage.glb")
    assert _frage(adresse)["neue_mappe"] == "garage"
    assert _antworte(adresse, "neue_mappe")[0] == 202
    assert _mappen(ort) == ["Umbau", "garage"]


def test_gemeint_ist_die_mappe_des_fensters_das_laedt(lage, haeuser):
    """Ein anderes Gerät hat inzwischen eine andere Mappe geöffnet: Die Knotenansicht nennt ihre."""
    adresse, mappe, ort = lage
    shutil.copytree(mappe, ort / "Fremd")
    _oeffne(adresse, ort / "Fremd")
    # Eine Mappe, die es nicht gibt, hält das Laden nicht auf: Es gilt die zuletzt geöffnete.
    for genannt, gilt in ((b"Umbau", "Umbau"), (b"Weg", "Fremd"), (b"\xff", "Fremd")):
        assert _schicke(adresse, haeuser[1], mappe=genannt)[0] == 202
        assert _frage(adresse)["mappe"] == gilt


def test_gibt_es_schon_eine_mappe_dieser_datei_steht_sie_zur_wahl(lage, haeuser):
    adresse, mappe, ort = lage
    _lade(adresse, haeuser[0], DATEI)
    _antworte(adresse, "neue_mappe")
    _oeffne(adresse, mappe)
    _lade(adresse, haeuser[1], DATEI)
    frage = _frage(adresse)
    assert frage["vorhanden"] == {"mappe": "haus", "fassung": 2} and frage["neue_mappe"] == "haus-2"
    assert _antworte(adresse, "vorhandene")[0] == 202
    laden = _laden(adresse)
    assert (laden["mappe"], laden["fassung"], laden["vorher"]) == ("haus", 2, "Umbau")
    assert laden["satz"].endswith("bleiben. Die Mappe «Umbau» ist unverändert.") and _fassung(mappe) == 1
    assert _mappen(ort) == ["Umbau", "haus"]


def test_die_mappe_mit_genau_dieser_datei_geht_vor(lage, haeuser):
    adresse, mappe, ort = lage
    for haus in haeuser:                  # «haus» bekommt das eine, «haus-2» das andere
        _oeffne(adresse, mappe)
        _lade(adresse, haus, DATEI)
        _antworte(adresse, "neue_mappe")
    for haus, name in zip(haeuser, ("haus", "haus-2")):
        _oeffne(adresse, mappe)
        _lade(adresse, haus, DATEI)
        assert _frage(adresse)["vorhanden"]["mappe"] == name


def test_gross_und_klein_macht_keinen_neuen_namen(lage, haeuser):
    """Neben der offenen «Haus» an einem anderen Ort hiesse «haus» am Mac gleich."""
    adresse, mappe, ort = lage
    offen = ort.parent / "b" / "Haus"
    offen.parent.mkdir()
    _oeffne(adresse, shutil.move(mappe, offen))
    _lade(adresse, haeuser[1], "haus.glb")
    assert _frage(adresse)["neue_mappe"] == "haus-2"


def test_die_neue_mappe_ist_immer_eine_eigene(lage, haeuser):
    """Auch wenn «haus» genau diese Datei schon trägt: Der Knopf sagt «haus-2»."""
    adresse, mappe, ort = lage
    _lade(adresse, haeuser[0], DATEI)
    _antworte(adresse, "neue_mappe")
    _oeffne(adresse, mappe)
    _lade(adresse, haeuser[0], DATEI)
    assert _frage(adresse)["neue_mappe"] == "haus-2"
    _antworte(adresse, "neue_mappe")
    assert _laden(adresse)["mappe"] == "haus-2" and _fassung(ort / "haus") == 1


def test_ohne_vorhandene_mappe_ist_diese_antwort_keine(lage, haeuser):
    adresse, _, ort = lage
    vorher = _abzug(ort)
    _lade(adresse, haeuser[1], DATEI)
    assert _antworte(adresse, "vorhandene")[0] == 400
    assert _frage(adresse) and _abzug(ort) == vorher


@pytest.mark.parametrize("antwort,geaendert", [("neue_fassung", "Umbau"), ("vorhandene", "haus")])
def test_hat_sich_die_gemeinte_mappe_seither_geaendert_gilt_die_antwort_nicht(
        lage, haeuser, antwort, geaendert):
    adresse, mappe, ort = lage
    _lade(adresse, haeuser[0], DATEI)
    _antworte(adresse, "neue_mappe")
    _oeffne(adresse, mappe)
    _lade(adresse, haeuser[1], DATEI)
    modellladen.arbeitsgang.ersetze_modell(ort / geaendert, ort / "Umbau/quelle/f1" / DATEI)
    vorher = _abzug(ort)
    code, d = _antworte(adresse, antwort)
    assert code == 409 and f"«{geaendert}»" in d["fehler"] and _abzug(ort) == vorher


# ---------------------------------------------------------------------------- Satz 2

def test_die_neue_mappe_sagt_was_in_der_alten_blieb_und_es_geht_zurueck(lage, haeuser):
    adresse, mappe, ort = lage
    alt = _abzug(mappe)
    _lade(adresse, haeuser[1], DATEI)
    _antworte(adresse, "neue_mappe")
    laden = _laden(adresse)
    assert laden["satz"].startswith(f"Mappe «haus» angelegt. {GEBLIEBEN}"), laden["satz"]
    assert laden["mappe"] == "haus" and laden["vorher"] == "Umbau" and _abzug(mappe) == alt
    assert str(ort) not in json.dumps(laden) and "vorher_pfad" not in laden
    assert _ruf(adresse, "api/projekt")[1]["ordner"].endswith("haus")
    neu = _abzug(ort / "haus")
    assert _ruf(adresse, "knoten/modell-laden?zurueck=falsch", b"")[0] == 409
    code, d = _ruf(adresse, f"knoten/modell-laden?zurueck={laden['kennung']}", b"")
    assert code == 200 and d["laden"]["veraltet"] and not d["laden"]["zuletzt_geoeffnet"]
    assert _ruf(adresse, "api/projekt")[1]["ordner"].endswith("Umbau")
    assert _abzug(mappe) == alt and _abzug(ort / "haus") == neu, "zurück ändert an keiner Mappe etwas"


def test_ist_die_alte_mappe_weg_sagt_zurueck_es(lage, haeuser):
    adresse, mappe, ort = lage
    _lade(adresse, haeuser[1], DATEI)
    _antworte(adresse, "neue_mappe")
    mappe.rename(ort.parent / "verschoben")
    code, d = _ruf(adresse, f"knoten/modell-laden?zurueck={_laden(adresse)['kennung']}", b"")
    assert code == 404 and "«Umbau»" in d["fehler"] and str(ort) not in d["fehler"]
    assert _ruf(adresse, "api/projekt")[1]["ordner"].endswith("haus")


# ---------------------------------------------------------------------------- Satz 3

@pytest.mark.parametrize("welche", [0, 1], ids=["gleicher-inhalt", "anderer-inhalt"])
def test_ersetzen_behaelt_alles_und_das_alte_modell_bleibt_liegen(lage, haeuser, welche):
    adresse, mappe, ort = lage
    (mappe / "knotengraph.json").write_text(json.dumps({"format": "visbox.knotengraph/v1", "graphen": [
        {"id": "g1", "kind": "visgraph", "name": "Mit Kamera",
             "nodes": [{"id": "k", "type": "kamera", "x": 0, "y": 0, "params": {"notiz": "Hof"}}], "edges": []}]}))
    vorher, alt = projekt.oeffne(mappe)["projekt"], _abzug(mappe)
    _lade(adresse, haeuser[welche], DATEI)
    assert _antworte(adresse, "neue_fassung")[0] == 202
    laden = _laden(adresse)
    assert (laden["mappe"], laden["fassung"], laden["vorher"]) == ("Umbau", 2, None), laden
    assert "«Umbau»" in laden["satz"] and laden["vorher"] is None
    nachher = projekt.oeffne(mappe)["projekt"]
    assert {k: nachher.get(k) for k in BLEIBT} == {k: vorher.get(k) for k in BLEIBT}
    neu = _abzug(mappe)
    assert all(neu[n] == alt[n] for n in alt if n.endswith((".png", "knotengraph.json")))
    assert neu[f"quelle/f2/{DATEI}"] == haeuser[welche] and _mappen(ort) == ["Umbau"]
    if welche:
        assert neu[f"quelle/f1/{DATEI}"] == haeuser[0], "das alte Modell bleibt liegen"
    else:
        assert f"quelle/f1/{DATEI}" not in neu, "dieselbe Datei läge zweimal da (A1339)"


def test_ersetzen_auch_mit_einer_datei_die_anders_heisst(lage, haeuser):
    adresse, mappe, ort = lage
    _lade(adresse, haeuser[1], "haus-neu.glb")
    _antworte(adresse, "neue_fassung")
    assert _laden(adresse)["mappe"] == "Umbau" and _mappen(ort) == ["Umbau"]
    assert (mappe / "quelle/f1" / DATEI).read_bytes() == haeuser[0]
    assert (mappe / "quelle/f2/haus-neu.glb").read_bytes() == haeuser[1]


@pytest.fixture
def in_der_wurzel(lage, haeuser):
    """Angelegt über den Pfad: Das Modell liegt als modell.glb in der Mappe selbst, nicht in quelle/."""
    adresse, _, ort = lage
    mappe = ort / "Neu"
    mappe.mkdir()
    (mappe / "modell.glb").write_bytes(haeuser[0])
    modellladen.arbeitsgang.lege_an(mappe, mappe / "modell.glb", name="Neu")
    _oeffne(adresse, mappe)
    return adresse, mappe


def test_ein_modell_in_der_mappe_selbst_bleibt_beim_ersetzen(in_der_wurzel, haeuser):
    adresse, mappe = in_der_wurzel
    _lade(adresse, haeuser[1], DATEI)
    _antworte(adresse, "neue_fassung")
    assert _laden(adresse)["fassung"] == 2, _laden(adresse)
    alt = projekt.oeffne(mappe)["projekt"]["modell_fassungen"][-1]["pfad"]
    assert projekt.loese_pfad(alt, mappe).read_bytes() == haeuser[0], alt


def test_scheitert_das_ersetzen_ist_die_mappe_wie_vorher(in_der_wurzel, haeuser):
    adresse, mappe = in_der_wurzel
    _lade(adresse, haeuser[1][:200], DATEI)          # beginnt wie eine glb und ist keine
    vorher = _abzug(mappe)
    _antworte(adresse, "neue_fassung")
    assert _laden(adresse)["stand"] == "fehler", _laden(adresse)
    assert _abzug(mappe) == vorher


# ---------------------------------------------------------------------------- Satz 4

def test_ohne_offene_mappe_wie_bisher(server_modul, tmp_path, haeuser):
    ort = tmp_path / "mappen"
    ort.mkdir()
    with _Flaeche(server_modul, ort / "Start") as adresse:
        laden = _lade(adresse, haeuser[0], DATEI)
        assert (laden["stand"], laden["satz"], laden.get("vorher")) == ("geladen", "Mappe «haus» angelegt.", None)
        assert _frage(adresse) is None


@pytest.mark.parametrize("name", ["haus", "haus-2"])
def test_die_gleichnamige_datei_der_offenen_mappe_wie_bisher(lage, haeuser, name):
    """Gleicher Inhalt: still eine neue Fassung. Anderer Inhalt: die Frage aus A1339."""
    adresse, mappe, ort = lage
    if name == "haus-2":
        shutil.copytree(mappe, ort / "haus")
    _oeffne(adresse, mappe.rename(ort / name))
    laden = _lade(adresse, haeuser[0], DATEI)
    assert (laden["stand"], laden["mappe"], laden["fassung"]) == ("geladen", name, 2), laden
    assert laden["satz"] == f"Neue Fassung 2 in der Mappe «{name}» — Bilder und Skizzen bleiben."
    _lade(adresse, haeuser[1], DATEI)
    frage = _frage(adresse)
    assert (frage.get("art", "gleicher_name"), frage["mappe"], frage["fassung"]) == ("gleicher_name", name, 3)


def test_vom_mac_wird_nicht_nach_der_offenen_am_heim_pc_gefragt(lage, haeuser):
    """Am Mac ist die Mappe am Mac offen; was am Heim-PC offen ist, sieht dort niemand."""
    adresse, _, ort = lage
    laden = _lade(adresse, haeuser[1], "garage.glb", {"X-Mappe-Am-Mac": "Villa"})
    assert (laden["stand"], laden["mappe"]) == ("geladen", "garage"), laden
    assert _frage(adresse) is None and "Umbau" not in laden["satz"] and _mappen(ort) == ["Umbau", "garage"]


# ------------------------------------------------- mit A1406: ein Laden wurde nicht fertig

@pytest.fixture
def abgebrochen(lage, haeuser):
    """Neben der offenen «Umbau» liegt «haus»: Ihr Laden mit genau dieser Datei brach ab."""
    ablage = lage[2] / "haus" / "quelle" / "f1"
    ablage.mkdir(parents=True)
    (ablage / DATEI).write_bytes(haeuser[1])
    return lage


def test_die_neue_mappe_ist_die_angefangene_und_die_frage_nennt_sie(abgebrochen, haeuser):
    adresse, _, ort = abgebrochen
    vorher = _abzug(ort)
    _lade(adresse, haeuser[1], DATEI)
    assert _frage(adresse)["neue_mappe"] == "haus" and _abzug(ort) == vorher
    _antworte(adresse, "neue_mappe")
    laden = _laden(adresse)
    assert (laden["stand"], laden["mappe"], laden["vorher"]) == ("geladen", "haus", "Umbau"), laden
    assert _mappen(ort) == ["Umbau", "haus"] and GEBLIEBEN in laden["satz"]


def test_ersetzen_geht_in_die_offene_und_nicht_in_die_angefangene(abgebrochen, haeuser):
    adresse, mappe, ort = abgebrochen
    vorher = _abzug(ort / "haus")
    _lade(adresse, haeuser[1], DATEI)
    _antworte(adresse, "neue_fassung")
    laden = _laden(adresse)
    assert (laden["stand"], laden["mappe"], laden["fassung"]) == ("geladen", "Umbau", 2), laden
    assert _fassung(mappe) == 2 and _abzug(ort / "haus") == vorher and _mappen(ort) == ["Umbau"]


@pytest.mark.parametrize("name", ["haus", "Haus"])
def test_eine_angefangene_die_heisst_wie_die_offene_wird_es_nicht(abgebrochen, haeuser, name):
    """Zwei «haus» könnte niemand auseinanderhalten, und «Haus» ist am Mac dasselbe."""
    adresse, mappe, ort = abgebrochen
    offen = ort.parent / "woanders" / name
    offen.parent.mkdir()
    shutil.copytree(mappe, offen)
    _oeffne(adresse, offen)
    _lade(adresse, haeuser[1], DATEI)
    assert _frage(adresse)["neue_mappe"] == "haus-2"
    _antworte(adresse, "neue_mappe")
    assert _laden(adresse)["mappe"] == "haus-2" and _mappen(ort) == ["Umbau", "haus-2"]


def test_heisst_sie_nur_so_und_traegt_eine_andere_datei_wird_gefragt(lage, haeuser):
    """Aus «haus» mit haus-neu.glb entstünde sonst still «haus-2»."""
    adresse, mappe, ort = lage
    _oeffne(adresse, mappe.rename(ort / "haus"))
    _lade(adresse, haeuser[1], "haus-neu.glb")
    _antworte(adresse, "neue_fassung")
    _lade(adresse, haeuser[0], DATEI)
    frage = _frage(adresse)
    assert (frage["art"], frage["mappe"], frage["neue_mappe"]) == ("andere_mappe", "haus", "haus-2")


def test_gleicher_name_an_einem_anderen_ort(lage, haeuser):
    """Die offene «haus» liegt nicht neben der Start-Mappe. Alle Namen der Frage sind verschieden."""
    adresse, mappe, ort = lage
    anderswo = ort.parent / "b" / "haus"
    anderswo.parent.mkdir()
    mappe.rename(anderswo)
    _oeffne(adresse, anderswo)
    _lade(adresse, haeuser[1], DATEI)
    frage = _frage(adresse)
    assert (frage["mappe"], frage["neue_mappe"], frage["vorhanden"]) == ("haus", "haus-2", None)
    _antworte(adresse, "neue_mappe")
    assert _laden(adresse)["mappe"] == "haus-2" and _fassung(anderswo) == 1


def _schicke(adresse, inhalt, **felder) -> tuple[int, dict]:
    g = "----visbox-probe"
    rumpf = b"".join(f"--{g}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n".encode() + w + b"\r\n"
                     for k, w in felder.items())
    rumpf += (f"--{g}\r\nContent-Disposition: form-data; name=\"datei\"; filename=\"{DATEI}\"\r\n\r\n"
              ).encode() + inhalt + f"\r\n--{g}--\r\n".encode()
    code, d = _ruf(adresse, "knoten/modell-laden", rumpf, {"Content-Type": f"multipart/form-data; boundary={g}"})
    if code == 202:
        _stand(adresse)
    return code, d


def _ort(adresse) -> bytes:
    """Das Kennzeichen, das eine Ansicht bekommt, wenn sie jetzt geöffnet wird."""
    antwort = _ruf(adresse, "knoten/mappe")[1]
    assert "/" not in antwort["ort"]
    return antwort["ort"].encode()


def test_von_zwei_mappen_gleichen_namens_ist_die_der_ansicht_gemeint(lage, haeuser):
    adresse, mappe, ort = lage
    andere = ort.parent / "b" / "Umbau"
    shutil.copytree(mappe, andere)
    _oeffne(adresse, andere)
    ansicht = _ort(adresse)
    assert ansicht == _ort(adresse)
    # Ein anderes Gerät öffnet inzwischen die gleichnamige, dann eine dritte.
    dritte = ort / "Dritte"
    shutil.copytree(mappe, dritte)
    for fassung, dort in ((2, mappe), (3, dritte)):
        _oeffne(adresse, dort)
        assert _ort(adresse) != ansicht
        assert _schicke(adresse, haeuser[fassung % 2], mappe=b"Umbau", ort=ansicht)[0] == 202
        _antworte(adresse, "neue_fassung")
        assert (_fassung(andere), _fassung(mappe), _fassung(dritte)) == (fassung, 1, 1)


def test_ohne_kennzeichen_wird_bei_zwei_gleichen_namen_nicht_geraten(lage, haeuser):
    """Eine ältere Ansicht nennt nur den Namen."""
    adresse, mappe, ort = lage
    andere = ort.parent / "b" / "Umbau"
    shutil.copytree(mappe, andere)
    shutil.copytree(mappe, andere.parent / "Dritte")
    _oeffne(adresse, andere.parent / "Dritte")
    vorher = _abzug(ort.parent)
    code, d = _schicke(adresse, haeuser[1], mappe=b"Umbau")
    assert code == 409 and "mehrere Mappen namens «Umbau»" in d["fehler"] and _abzug(ort.parent) == vorher


def test_nach_einem_neustart_wird_nicht_geraten(lage, haeuser):
    """Die Ansicht zeigt «Umbau» ausserhalb der bekannten Orte; seither öffnete ein anderes Gerät die
    gleichnamige. Der neu gestartete Server kennt das Kennzeichen nicht mehr."""
    adresse, mappe, ort = lage
    shutil.copytree(mappe, ort.parent / "b" / "Umbau")
    vorher = _abzug(ort.parent)
    code, d = _schicke(adresse, haeuser[1], mappe=b"Umbau", ort=b"von-vor-dem-neustart")
    assert code == 409 and "Lade die Seite neu" in d["fehler"] and _abzug(ort.parent) == vorher
    assert _frage(adresse) is None


def test_oeffnet_waehrend_des_ladens_jemand_eine_mappe_antwortet_der_server(
        lage, haeuser, server_modul, monkeypatch):
    adresse, _, _ = lage
    orte = {}

    class Dazwischen(str):
        """Beim Vergleich kommt eine neue Mappe dazu, wie wenn ein anderer Faden sie einträgt."""
        __hash__ = str.__hash__

        def __eq__(self, anderes):
            orte.setdefault("dazu", "neu")
            return str.__eq__(self, anderes)

    ansicht = _ort(adresse)
    orte.update({"fremd": Dazwischen("fremd"), **server_modul.Flaeche.orte})
    monkeypatch.setattr(server_modul.Flaeche, "orte", orte)
    assert _schicke(adresse, haeuser[1], mappe=b"Umbau", ort=ansicht)[0] == 202
    assert "dazu" in orte and _frage(adresse)["mappe"] == "Umbau"


# ---------------------------------------------------------------------------- die Web-Seite

#: ``window.brich`` lässt die Anfragen ausfallen, auf die es zutrifft.
_AUSFALL = """(() => { const alt = window.fetch; window.brich = () => false;
  window.fetch = (weg, o) => window.brich(String(weg && weg.url || weg), (o && o.method) || 'GET')
    ? Promise.reject(new TypeError('Netz weg')) : alt(weg, o); return 1; })()"""


@pytest.mark.parametrize("gesehen", [True, False], ids=["satz-und-knopf", "nichts"])
def test_nach_einem_aussetzer_steht_wieder_was_dort_stand(browser, lage, haeuser, gesehen):
    adresse, _, _ = lage
    with _Offen(browser, adresse, 1024, 640) as tab:
        if gesehen:
            _lade(adresse, haeuser[1], DATEI)
            tab.werte("window.dispatchEvent(new Event('focus'))")
            tab.warte_auf("!document.getElementById('modellfrage').hidden")
            tab.klicke("#modellfrage button[data-antwort=neue_mappe]")
            tab.warte_auf("!!document.querySelector('#ladesatz .zurueck')", 30)
        satz = "document.getElementById('ladesatz').textContent"
        vorher = tab.werte(satz)
        tab.werte(_AUSFALL)
        tab.werte("(window.brich = (weg) => weg.includes('modell-laden'), 1)")
        tab.warte_auf(f"{satz}.includes('nicht abfragen')", 15)
        tab.werte("(window.brich = () => false, 1)")
        tab.warte_auf(f"!{satz}.includes('nicht abfragen')", 15)
        assert tab.werte(satz) == vorher
        assert tab.werte("!!document.querySelector('#ladesatz .zurueck')") is gesehen


@pytest.mark.parametrize("groesse", FENSTER, ids=["1024x640", "1440x900"])
def test_die_web_seite_fragt_sagt_wohin_und_fuehrt_zurueck(browser, lage, haeuser, groesse):
    adresse, _, _ = lage
    with _Offen(browser, adresse, *groesse) as tab:
        _lade(adresse, haeuser[1], DATEI)
        tab.werte("window.dispatchEvent(new Event('focus'))")
        tab.warte_auf("!document.getElementById('modellfrage').hidden")
        text = tab.werte("document.getElementById('modellfrage').innerText")
        assert "«haus.glb» geladen, offen ist die Mappe «Umbau»" in text, text
        assert "liegt schon eine Datei dieses Namens" not in text
        assert tab.werte("[...document.querySelectorAll('#modellfrage button')].map((k) => k.textContent)") == [
            "Neue Mappe anlegen («haus»)", "In dieser Mappe ersetzen («Umbau»)", "Nichts ändern"]
        assert tab.werte("document.activeElement.dataset.antwort") == "neue_mappe", "die Vorgabe"
        unten = tab.werte("document.getElementById('modellfrage').getBoundingClientRect().bottom")
        assert unten <= groesse[1], "die Frage liegt nicht ganz im Fenster"
        tab.klicke("#modellfrage button[data-antwort=neue_mappe]")
        tab.warte_auf("!!document.querySelector('#stand .zurueck') && !!document.querySelector('#ladesatz .zurueck')", 30)
        # IM FENSTER, ohne zu rollen: Darunter fragt die neue Mappe zuerst nach der Hochachse.
        kopf = tab.werte("document.getElementById('stand').innerText")
        assert GEBLIEBEN in kopf and "Zurück zu «Umbau»" in kopf
        assert tab.werte("""(() => { const k = document.querySelector('#stand .zurueck'),
            r = k.getBoundingClientRect(); return r.top >= 0 && r.right <= innerWidth && r.bottom <= innerHeight
            && k === document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2); })()""")
        satz = tab.werte("document.getElementById('ladesatz').innerText")
        assert f"Mappe «haus» angelegt. {GEBLIEBEN}" in satz and "Zurück zu «Umbau»" in satz
        assert tab.werte("/haus$/.test(document.getElementById('ordner').value)")
        # Das Nachsehen alle zwei Sekunden zeichnet den Knopf nicht neu, er behält den Fokus.
        tab.werte("document.querySelector('#ladesatz .zurueck').focus({preventScroll: true})")
        tab.werte("(window.gesehen = false, ladenNachsehen().then(() => { window.gesehen = true; }), 1)")
        tab.warte_auf("window.gesehen")
        assert tab.werte("document.activeElement.matches('#ladesatz .zurueck')")
        tab.klicke("#stand .zurueck")
        tab.warte_auf("/Umbau$/.test(document.getElementById('ordner').value)")
        tab.warte_auf("document.getElementById('ladesatz').hidden")
        assert "2 Bilder" in tab.werte("document.getElementById('stand').textContent")


def test_wer_tippt_verliert_den_fokus_nicht(browser, lage, haeuser):
    adresse, _, _ = lage
    with _Offen(browser, adresse, 1440, 900) as tab:
        tab.werte("document.getElementById('ordner').focus()")
        _lade(adresse, haeuser[1], DATEI)
        tab.werte("window.dispatchEvent(new Event('focus'))")
        tab.warte_auf("!document.getElementById('modellfrage').hidden")
        assert tab.werte("document.activeElement.id") == "ordner"


# ---------------------------------------------------------------------------- der Modell-Knoten

@pytest.mark.parametrize("groesse", FENSTER, ids=["1024x640", "1440x900"])
@pytest.mark.parametrize("antwort,wo", [("neue_mappe", "modell-zurueck"), ("neue_mappe", "modell-zurueck-unten"),
                                        ("neue_fassung", None)])
def test_der_modell_knoten_fragt_sagt_wohin_und_fuehrt_zurueck(
        browser, lage, haeuser, tmp_path, antwort, wo, groesse):
    adresse, mappe, ort = lage
    datei = tmp_path / "neu" / DATEI
    datei.parent.mkdir()
    datei.write_bytes(haeuser[1])
    with _knotenansicht(browser, adresse, groesse) as tab:
        tab.warte_auf("!!document.querySelector('[data-testid=modell-mappe]')", 30)
        _waehle_datei(tab, datei)
        tab.warte_auf("!!document.querySelector('[data-testid=modell-frage]')", 30)
        assert _mappen(ort) == ["Umbau"] and _fassung(mappe) == 1
        frage = tab.werte(_KNOTENFRAGE)
        assert "«haus.glb» geladen, offen ist die Mappe «Umbau»" in frage["text"]
        assert "liegt schon eine Datei dieses" not in frage["text"]
        assert frage["knoepfe"] == ["Neue Mappe anlegen («haus»)", "In dieser Mappe ersetzen («Umbau»)",
                                    "Nichts ändern"]
        assert frage["frei"] and frage["schrift"] >= 12, frage
        kontrast = tab.werte(_KONTRAST)
        assert len(kontrast) == 3 and min(kontrast) >= 4.5, kontrast
        assert tab.werte("document.activeElement.dataset.testid") == "modell-antwort-neue_mappe"
        tab.klicke(f"[data-testid=modell-antwort-{antwort}]")
        tab.warte_auf("!!document.querySelector('[data-testid=modell-mappe]')", 30)
        zeile = "document.querySelector('[data-testid=modell-mappe]').textContent"
        # Die Zeile kommt schon aus der Mappe, der Satz erst mit dem Ende des Ladens.
        tab.warte_auf("!!document.querySelector('[data-testid=modell-satz]')", 30)
        if antwort == "neue_fassung":
            assert "«Umbau» · Fassung 2" in tab.werte(zeile)
            assert not tab.werte("!!document.querySelector('[data-testid^=modell-zurueck]')")
            return
        assert "«haus»" in tab.werte(zeile)
        assert GEBLIEBEN in tab.werte("document.querySelector('[data-testid=modell-satz]').title")
        assert tab.werte("document.querySelector('[data-testid=modell-zurueck]').textContent") \
            == "Zurück zu «Umbau»"
        # Die Ansicht öffnet so klein, dass im Knoten niemand liest: Unten steht es lesbar, mit Knopf.
        unten = "document.querySelector('[data-testid=meldung-info]')"
        assert GEBLIEBEN in tab.werte(unten + ".innerText")
        assert tab.werte(f"""(() => {{ const k = document.querySelector('[data-testid=modell-zurueck-unten]'),
            r = k.getBoundingClientRect(), t = {unten}.querySelector('.k-meldung-text');
            return r.top >= 0 && r.left >= 0 && r.bottom <= innerHeight && r.right <= innerWidth
              && k.contains(document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2))
              && parseFloat(getComputedStyle(t).fontSize) >= 12 && t.scrollWidth <= t.clientWidth + 1; }})()""")
        tab.klicke(f"[data-testid={wo}]")
        tab.warte_auf(f"/«Umbau»/.test({zeile})", 30)
        assert not tab.werte("!!document.querySelector('[data-testid=modell-zurueck]')")
        tab.warte_auf(f"!{unten}")
    assert _ruf(adresse, "api/projekt")[1]["ordner"].endswith("Umbau") and _mappen(ort) == ["Umbau", "haus"]


def _in_die_neue(tab, haeuser, tmp_path) -> None:
    """Aus der offenen «Umbau» in die neue «haus», bis der Knopf zurück dasteht."""
    datei = tmp_path / "neu" / DATEI
    datei.parent.mkdir()
    datei.write_bytes(haeuser[1])
    tab.warte_auf("!!document.querySelector('[data-testid=modell-mappe]')", 30)
    _waehle_datei(tab, datei)
    tab.warte_auf("!!document.querySelector('[data-testid=modell-antwort-neue_mappe]')", 30)
    tab.klicke("[data-testid=modell-antwort-neue_mappe]")
    tab.warte_auf("!!document.querySelector('[data-testid=modell-zurueck]')", 30)
    tab.warte_auf("!!document.querySelector('[data-testid=prompt-text]')", 30)
    tab.werte(_AUSFALL)


_TIPPE = """(() => { const feld = document.querySelector('[data-testid=prompt-text]');
  Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set.call(feld, 'Merksatz');
  feld.dispatchEvent(new Event('input', {bubbles: true}));
  feld.dispatchEvent(new FocusEvent('focusout', {bubbles: true})); return 1; })()"""


def _hat_merksatz(mappe) -> bool:
    graph = mappe / "knotengraph.json"
    return graph.exists() and "Merksatz" in graph.read_text(encoding="utf-8")


def test_zurueck_sichert_zuerst_die_letzte_aenderung(browser, lage, haeuser, tmp_path):
    adresse, mappe, ort = lage
    with _knotenansicht(browser, adresse, (1440, 900)) as tab:
        _in_die_neue(tab, haeuser, tmp_path)
        # Geht es nicht, bleibt die Mappe mit der Änderung offen, auch am Heim-PC.
        tab.werte("(window.brich = (weg, wie) => wie === 'POST' && weg.includes('/graph'), 1)")
        tab.werte(_TIPPE)
        tab.klicke("[data-testid=modell-zurueck]")
        tab.warte_auf("/letzte Änderung ist nicht gesichert/.test(document.querySelector('[data-testid=modell-satz]').title)", 15)
        assert _ruf(adresse, "api/projekt")[1]["ordner"].endswith("haus") and not _hat_merksatz(ort / "haus")
        tab.werte("(window.brich = () => false, 1)")
        tab.klicke("[data-testid=modell-zurueck]")
        tab.warte_auf("/«Umbau»/.test((document.querySelector('[data-testid=modell-mappe]') || {}).textContent)", 30)
        assert _hat_merksatz(ort / "haus")
        time.sleep(2)                     # länger als die Sekunde bis zum nächsten Sichern
    assert not _hat_merksatz(mappe)


@pytest.mark.parametrize("was", ["/mappe", "/modell.glb"])
def test_laesst_sich_die_bisherige_nicht_lesen_steht_nicht_weiter_die_andere_da(
        browser, lage, haeuser, tmp_path, was):
    adresse, _, _ = lage
    with _knotenansicht(browser, adresse, (1440, 900)) as tab:
        _in_die_neue(tab, haeuser, tmp_path)
        tab.werte(f"(window.brich = (weg) => weg.includes('{was}'), 1)")
        tab.klicke("[data-testid=modell-zurueck]")
        tab.warte_auf("/Lade die Seite neu/.test((document.querySelector('[data-testid=meldung-fehler]') || {}).innerText)", 15)
        assert "«haus»" not in tab.werte("(document.querySelector('[data-testid=modell-mappe]') || {}).textContent || ''")
    assert _ruf(adresse, "api/projekt")[1]["ordner"].endswith("Umbau")
