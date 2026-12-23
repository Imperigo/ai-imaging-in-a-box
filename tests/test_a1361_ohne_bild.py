"""A1361 «Ohne Bild kein Geprüft»: Fehlt die Bilddatei, behauptet die Visbox kein Urteil.

**Der Befund (Bau A1343, 22.12.2026):** Stand ein Bild in der Mappe und die Datei war weg,
schrieb die Seite «GEPRÜFT · 0.90» neben «Die Datei gibt es nicht (mehr)», und der Bericht
zählte es als bestanden.

Gefahren gegen den echten ``server.py``, die Seite in Chromium ohne Kopf mit dem
DevTools-Teil aus A0851, ohne neue Abhängigkeit (E8). Ohne Chromium überspringen nur diese.
"""

import hashlib
import json
import re
import urllib.parse
import urllib.request
import zlib

import pytest

from aiimaging import bericht_pdf, projekt
from conftest import _mini_png
from test_a0851_klick_zum_bild import (  # noqa: F401
    _Flaeche, _mappe_mit, browser, server_modul)
from test_a1299_bericht_tempo import _png
import test_a1210_bericht_pdf as a1210

#: Wörter, die ein Urteil behaupten. «NICHT GEPRÜFT» wäre keines, kommt hier aber auch nicht vor.
BEHAUPTET = re.compile(r"geprüft|bestanden|durchgefallen|0[.,]\d\d", re.IGNORECASE)


@pytest.fixture(autouse=True)
def _strom_nach_laenge(monkeypatch):
    """Der Helfer aus A1210 schneidet am Ende ``\\r`` und ``\\n`` ab, auch wenn sie zum
    gepackten Strom gehören. Hier zählt ``/Length``."""
    def strom(objekt):
        n = int(re.search(rb"/Length (\d+)", objekt).group(1))
        i = objekt.index(b"stream\n") + 7
        return zlib.decompress(objekt[i:i + n])
    monkeypatch.setattr(a1210, "_strom", strom)


@pytest.fixture
def mappe(tmp_path):
    """Eine Reihe aus drei bestandenen Bildern, mit Zahl."""
    wurzel = _mappe_mit(tmp_path, 3)
    p = projekt.oeffne(wurzel)["projekt"]
    for b in p["bilder"]:
        b.update(geometrie_bestanden=True, geometrie_gemessen=True, score=0.91, schwelle=0.65)
        b["herkunft"]["grund"] = "Geometrie bestanden."
    projekt.speichere(p, wurzel)
    return wurzel


def _namen(mappe):
    return [b["bild"] for b in projekt.oeffne(mappe)["projekt"]["bilder"]]


def _hole(adresse, mappe):
    weg = adresse + "api/projekt?" + urllib.parse.urlencode({"ordner": str(mappe)})
    with urllib.request.urlopen(weg) as a:
        return json.loads(a.read())["bilder"]


def _bericht(mappe):
    return a1210.textauszug(bericht_pdf.baue(projekt.oeffne(mappe)["projekt"], mappe))


def _abdruck(mappe):
    return {p.relative_to(mappe): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in mappe.rglob("*") if p.is_file()}


# ------------------------------------------------------------------ der Server

def test_der_server_nennt_fuer_ein_fehlendes_bild_kein_urteil(server_modul, mappe):  # noqa: F811
    weg = _namen(mappe)[1]
    with _Flaeche(server_modul, mappe) as adresse:
        vorher = _hole(adresse, mappe)
        inhalt = (mappe / weg).read_bytes()
        (mappe / weg).unlink()
        stand = _abdruck(mappe)
        b = _hole(adresse, mappe)
        assert b[0] == vorher[0] and b[2] == vorher[2], "die anderen bleiben, wie sie sind"
        assert b[1]["vorhanden"] is False and b[1]["zeichen"] == "nicht-gemessen"
        assert b[1]["satz"].startswith("Bild fehlt") and not BEHAUPTET.search(b[1]["satz"])
        assert b[1]["score"] is None and b[1]["schwelle"] is None
        assert _abdruck(mappe) == stand, "Ansehen ändert nichts in der Mappe"
        (mappe / weg).write_bytes(inhalt)
        assert _hole(adresse, mappe) == vorher, "wieder da: dasselbe Urteil wie vorher"


@pytest.mark.parametrize("urteil", [True, False, None])
def test_jedes_urteil_weicht_auch_das_durchgefallene(server_modul, tmp_path, urteil):  # noqa: F811
    d = server_modul._bild_fuer_die_flaeche(
        {"bild": "weg.png", "geometrie_bestanden": urteil, "score": 0.4, "schwelle": 0.65}, tmp_path)
    assert (d["zeichen"], d["score"]) == ("nicht-gemessen", None)
    assert d["satz"].startswith("Bild fehlt")


def test_ohne_ordner_bleibt_das_urteil(server_modul):  # noqa: F811
    """Wo niemand nachgesehen hat, steht nicht «fehlt»."""
    assert server_modul._bild_fuer_die_flaeche(
        {"bild": "a.png", "geometrie_bestanden": True})["zeichen"] == "bestanden"


def test_eine_fehlende_unterlage_gibt_kein_geerbtes_urteil(server_modul, tmp_path):  # noqa: F811
    (tmp_path / "a.png").write_bytes(_mini_png(4, 4))
    eintrag = {"bild": "a.png", "geometrie_bestanden": None,
               "basis": {"bild": "unten.png", "geometrie_bestanden": True, "grund": "bestanden"}}
    b = server_modul._bild_fuer_die_flaeche(eintrag, tmp_path)["basis"]
    assert b["geometrie_bestanden"] is None and b["vorhanden"] is False
    assert not BEHAUPTET.search(b["grund"])
    assert eintrag["basis"]["geometrie_bestanden"] is True, "die Mappe bleibt unberührt"
    (tmp_path / "unten.png").write_bytes(_mini_png(4, 4))
    assert server_modul._bild_fuer_die_flaeche(eintrag, tmp_path)["basis"] == eintrag["basis"]


# ------------------------------------------------------------------ der Bericht

def test_der_bericht_zaehlt_ein_fehlendes_bild_nicht_zu_den_bestandenen(mappe):
    vorher = _bericht(mappe)
    assert "3 Bilder. Grobprüfung: 3 bestanden, 0 durchgefallen, 0 ohne Urteil." in vorher[0]
    weg = _namen(mappe)[1]
    inhalt = (mappe / weg).read_bytes()
    (mappe / weg).unlink()
    seiten = _bericht(mappe)
    deckblatt = " ".join(seiten[0].split())
    assert ("3 Bilder. Grobprüfung: 2 bestanden, 0 durchgefallen, 0 ohne Urteil, "
            "1 ohne Bilddatei (Bild fehlt).") in deckblatt
    assert "Urteil: Bild fehlt" in seiten[2] and not BEHAUPTET.search(seiten[2]), seiten[2]
    assert seiten[1] == vorher[1] and seiten[3] == vorher[3]
    (mappe / weg).write_bytes(inhalt)
    assert _bericht(mappe) == vorher


def test_auch_ein_durchgefallenes_bild_ohne_datei_zaehlt_nicht(mappe):
    p = projekt.oeffne(mappe)["projekt"]
    p["bilder"][0]["geometrie_bestanden"] = False
    projekt.speichere(p, mappe)
    (mappe / _namen(mappe)[0]).unlink()
    seiten = _bericht(mappe)
    assert "2 bestanden, 0 durchgefallen" in " ".join(seiten[0].split())
    assert "Urteil: Bild fehlt" in seiten[1]


# ------------------------------------------------------------------ die Seite

KARTE = "document.querySelectorAll('#bilder > .bild')[%d].innerText"
REIHE = "document.querySelector('#bilder > .reihe').children[%d].innerText"
FERTIG = "document.querySelectorAll('#bilder > .bild').length === 3"


@pytest.fixture
def tab(browser):  # noqa: F811
    t, kennung = browser.neuer_tab()
    t.fenster(1440, 900)
    yield t
    browser.schliesse_tab(t, kennung)


def test_die_seite_zeigt_bild_fehlt_in_mappe_reihe_und_urteil(server_modul, mappe, tab):  # noqa: F811
    weg = _namen(mappe)[1]
    inhalt = (mappe / weg).read_bytes()
    (mappe / weg).unlink()
    with _Flaeche(server_modul, mappe) as adresse:
        tab.gehe(adresse)
        tab.warte_auf(FERTIG)
        for ort in (KARTE, REIHE):
            text = tab.werte(ort % 1)
            assert "BILD FEHLT" in text and not BEHAUPTET.search(text), text
            assert "GROB GEPRÜFT" in tab.werte(ort % 0)
        assert "Bild fehlt" in tab.werte(KARTE % 1).splitlines()[0]
        assert "2 von 3 Bildern da" in tab.werte("document.getElementById('bilder').innerText")
        gruen = "document.querySelectorAll('#bilder > .bild')[1].querySelectorAll('.bestanden').length"
        assert tab.werte(gruen) == 0
        (mappe / weg).write_bytes(inhalt)
        tab.werte("laden()")
        tab.warte_auf(f"({KARTE % 1}).includes('GROB GEPRÜFT')")
        assert "0.91" in tab.werte(KARTE % 1)


def test_ein_entwurf_ohne_datei_sagt_bild_fehlt(server_modul, mappe, tab):  # noqa: F811
    p = projekt.oeffne(mappe)["projekt"]
    p["bilder"][1].update(entwurf=True, geometrie_bestanden=None, score=None, schwelle=None)
    projekt.speichere(p, mappe)
    (mappe / _namen(mappe)[1]).unlink()
    with _Flaeche(server_modul, mappe) as adresse:
        tab.gehe(adresse)
        tab.warte_auf(FERTIG)
        text = tab.werte(KARTE % 1)
        assert "BILD FEHLT" in text and "ENTWURF" not in text.upper(), text


def test_eine_fehlende_unterlage_steht_nicht_als_bestanden_da(server_modul, mappe, tab):  # noqa: F811
    p = projekt.oeffne(mappe)["projekt"]
    p["bilder"][1].update(geometrie_bestanden=None, score=None, schwelle=None, basis={
        "bild": "laeufe/unten.png", "geometrie_bestanden": True, "grund": "Geometrie bestanden."})
    p["bilder"][1]["herkunft"]["grund"] = "Nicht gemessen."
    projekt.speichere(p, mappe)
    with _Flaeche(server_modul, mappe) as adresse:
        tab.gehe(adresse)
        tab.warte_auf(FERTIG)
        text = tab.werte("document.querySelectorAll('#bilder > .bild')[1].querySelector('.basis').innerText")
        assert "dieses Bild fehlt" in text and not BEHAUPTET.search(text), text


def test_ein_bild_das_sich_nicht_laden_laesst_traegt_kein_urteil(server_modul, mappe, tab):  # noqa: F811
    """Der Server hält die Datei für heil, der Browser lehnt sie ab, oder sie ging eben weg."""
    (mappe / _namen(mappe)[1]).write_bytes(_png(0, 8, 2, 8, b"kein Strom"))
    with _Flaeche(server_modul, mappe) as adresse:
        tab.gehe(adresse)
        tab.warte_auf(FERTIG)
        for ort, feld in ((KARTE, "#bilder > .bild"), (REIHE, "#bilder > .reihe > div")):
            tab.werte(f"document.querySelectorAll('{feld}')[1].scrollIntoView()")
            tab.warte_auf(f"({ort % 1}).includes('BILD NICHT GELADEN')")
            assert not BEHAUPTET.search(tab.werte(ort % 1)), tab.werte(ort % 1)
        assert "GROB GEPRÜFT" in tab.werte(KARTE % 0)
