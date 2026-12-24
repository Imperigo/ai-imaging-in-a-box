"""A1369 «Urteil gehört zum Bild»: Ein ausgetauschtes Bild verliert sein Urteil.

**Der Befund (Bau A1361, 22.12.2026):** Die Mappe führte keine Prüfsumme je Bild. Wer eine
Bilddatei austauschte, bekam ein fremdes Bild mit dem Zeichen «bestanden».

Gefahren über den Weg des Produkts: ``arbeitsgang.rechne`` schreibt die Mappe, der echte
``server.py`` und der Bericht lesen sie, die Seite in Chromium wie in A1361.
"""

import base64
import hashlib
import json
import zlib

import pytest

from aiimaging import arbeitsgang, bericht_pdf, projekt
from conftest import _mini_png
from test_a0851_klick_zum_bild import _Flaeche, _glb, browser, server_modul  # noqa: F401
from test_a1361_ohne_bild import (  # noqa: F401
    BEHAUPTET, FERTIG, KARTE, REIHE, _abdruck, _bericht, _hole, _namen, _strom_nach_laenge, tab)
from test_arbeitsgang import Werkbank
from test_saetze_am_bild import _mappe

#: Rauschen aus einem echten Kodierer: Hier hat kein heiler Datenstrom lange Nullfolgen.
JPEG = base64.b64decode("""
/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDABcQERQRDhcUEhQaGBcbIjklIh8fIkYyNSk5UkhXVVFIUE5bZoNvW2F8Yk5QcptzfI
eLkpSSWG2grJ+OqoOPko3/2wBDARgaGiIeIkMlJUONXlBejY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2N
jY2NjY2NjY2NjY3/wAARCAAwADgDASIAAhEBAxEB/8QAGAAAAwEBAAAAAAAAAAAAAAAAAAIDAQT/xAAuEAACAgEDBAECBQQDAA
AAAAABAgMRIQASMQQTIkFRFGEyQnGBkSMkM7FiodH/xAAUAQEAAAAAAAAAAAAAAAAAAAAA/8QAFBEBAAAAAAAAAAAAAAAAAAAA
AP/aAAwDAQACEQMRAD8AyUxywytNG/aQlht5UlRgEDPO3N1tHGnd4uoWu+rOVSXyG4+uBVjCgkUR+2dJEZ45oe6WYQoqLQKq4O
ANwJoGhmqP+6BPqAyO7SRxMUJcUzkvhQCfEk45HI4oaBe6sMjyNAwAt4xOTv8Ay5F8kAE3f61qbLCHEWyNJGp2kjjOyioA3ZsL
9/uODpYpCES2BUD+mGViCAfGrr4+17RzZ1aRFh2iFJGRSGjLNTSeJANgfwMA2fnQURRLNvTclFU2SRMG+zWL/fgc/bWFIoY+83
nG42Qua8BVDx/hsZ5wKFxSSB+oZ5JGhhBZ2UFQUNmmK1V4Auje6uc6Tqumao1eVX6hl3LQJJWgAavDYGLq6r2CFOnki6fqZFWV
A4Vdo3H8QLFgcE/iPJvjn1o0x6gxdC6gbVZAY5N4OCLC8WCcEDJqvjBoNCyCaKYRyQyO6hWlYrvzW03Rs+x8Ba+NMO2vVdvvL2
r7ncaubq7UC/Ln4q+NT7M/WRuJFMW8+KHaAGJsrRzjF8cG6snQSYd5XtuQqsWibduxj3wCTWQeNBN8d3psiNWMSgSmznxINHy9
UP8AQNU2ieBnGZGjZVkc0SatReSbzdnO7FgHQGMYdANhkVEWdAQSwYjyH5R6F5oXeMZN1X1EEzw06gjeuQt0KYDBN1QFijnQEY
VY7Tc2wFNxoAbRQYEgUaG68nC4IB1sm6Tp0imBbelhVBMoNBTeMAirOcfbTKsssVM0KO5EskhFlKBI33x7Gf8A3SyyRFlRdqrZ
2Rxiwbb4xakKx94xixoEk/tTHslpgSPKPKH2PggeVDFX8G9GrRxJulWtnckKEqafPq8ezRBPu8Vo0DGSd5449vZjjKl7TeLssQ
wxn2cf9gEtsgVGaImWIABZUUfgF+Is+xYvm7v0Nc7RsJiHKOu1Vaov8jEXQG6hgKLwDjFady03cmZCjO3dKJLgYZbvxFmm9+rz
7CMfUo0sc00SB08VLncxOclrH/E38DB+WE8yw/279xkcgqygGjuJOfymwTfr3700CuqxohScpJtJQq+8ENQyRjPF1RP31vfklE
qyrGZjGMYy1ej+GveD+13oM+nkWEfVSbFBLRsxLqrFcoQaAF/P3Hydaf67Mpi3utvbCgbGAo+eKzjA9DSneknUQp3Ujc2likJw
yijwTkEV7H6auiBmB2IzGTuHaA4YZo0QDy1huCf0A0CTFt8axxAOAA5Y0CxX0WzROLIN3zi9GspNqPujAlkIqRDThByVq7PAHH
8izQf/2Q==
""")
WEBP = base64.b64decode("""
UklGRuwBAABXRUJQVlA4IOABAAAQCACdASooACAAPv1mqVArJaOitUgBYB+JaQASAH00YB2VpgUi3kCGf+LJ7J5Mw677xqWdzA
C0oXP4RWGt73WT7sletvElJw0AAMobpD1dvl087428bpzPbiQn4oP5h+v05ti3K3JUBt1NRoH1W+TcYqbsTDPK1PqsqbXiCXMD
fWRH87Il1QeCYQLbP2RlXVBjXm6z3pchU8u0j2ZKyjA9qofv5xjAvLI9pTBETtyqPDeMceXoal8GnFtShfWkZoUt0tQdXv88EB
8uptrfB/jOC6ADYQfiT0JDErM3d8fajWZ5w03+9Ur1E9uvr6hAfl7StITE/eFbLCjEYx991ppYhb7eRVB73QSUHG72tUqn1Spa
h60NZdaC5gJW0N/N+vRhoKcYHJQNFk9BkmVqs9ZUrwFGEPvWDLJFtMMPl/yEU5saZtHe62tSqCyaefT4WPIaM+rDXbDaywermT
4LbBbWBKw5YZ6SPFxIgl1STv2YnrZTCYFHuF5gNRttaLQkF40OOBW4oWJyyDwYu/T2WvzWiCJK9LCQLyaupWmM2FCd7dfM+Z46
Pe2OvhR6udZsQD4019/VTRfm+QeR+fW6pUB2uo8+Dg+Rl3YFzUENM1w4+b558OlFdEU0Q/i+mp+AAAA=
""")

#: Stufenweise aufgebaut, 800x800, fast ganz weiss: heil, und doch über 512 Nullen am Stück.
STUFENWEISE = zlib.decompress(base64.b64decode("""
eNr7f+P/AwYBLzdPNwZGRgYGRiBk+H+bwZmBl5OLm4uDl5uLm4+Pl19YQVRYSEhYXUZOXEFP09BAT1NXx9jKy87YzM1cR9ch3NHN
xy8oOMjILioxKiDBKzDIH2QIIx8fn7CgsJqoqJq/qa6pP8ng/yEGQQ5mBSBkVGJgEmRkFmT8f4RBAuhURpBrEYCNiZEZKCOCKgoC
/28x8DAzMjAJMAsAvbecYRSMglEwCkbBKBhqQI2r5J5XyoaVfheJUDx30Qzr6e7Wk6cGizwgrFr1lap/vE3OBZHPxKlm2b9UYfLX
5cImBwirlgfWzPICDExMzAxABAOMTAyCQooJSkZOBReAlTQHsOpmZGX64xq+vHvLwr5IzSC18PO9W6K2BKUu0F58XiAsvSn12eG0
U01bz0d7Z5zjNjzBFNmw+bz6Cp2DrEdW5DGE7ny4oExCUFpttvHTb/ygtoAgeltgA9gaZkZGe0YZfzwqmOAqtAUYGJmZmZmYOeGu
ZhBUZDJ0FApMSCxUSrooDHR948SNFz5CfcBmz/RXad0K1ii5g0Gstnf0nksGRX66GbLlanuffTRXbfCJbBHWo1s2WXWXH8pPczSz
WzVxyc0lx+UnXN4kEr9aKbVN1ob9ZWr1F81ba3f8Z2hQvPJm1tmnp7oWf9gn/ulQUsn+z/29DpZ8TFk690tFawNVzmcv0uT5ZtK9
4Nac3Dx71uqWOTwLvkqcjszc687PVROaamJ332A/0BsaAsCwZWZiZYEHP6Mgg6KhY2JgYePCDwkbDz6ceLEA7gdGe8V/E8OC2s9+
vcGb+/n6FLNZ92N3XdQ03DVzf1WCcEmH84G047MCXOee+juvYNkjjgVn/PP9JzDJSUo/nutxRiUlUbXfbKWk4Aulbwo1vbd2HFY0
kHCuzr+2ju2S0sE7v9PWc8oxHLu42LqqVpktwUhd/LLE30tqoRYOv7uOdD7cuub259umYkGv1WUrHm1ondrTx3n53bwEtYC4+PWf
L7+e7lZYuG9buvtanwNBFxfy39/Kqnso6Wvx4oglB9IbZj8/V/aIs9b7+++zIkpPpu9e8ODgyw9LzjTyHxQ5dmj2ft/qokUXWTSe
XTDTnjL5wO5L+obB3exSB455Oc9efnz5OzXRGYZ2v8pXb4jdKKRz//76qL35sVNv/Ak9PCVVZnHby2tLRZ7sOfp0rm6wQZfQIZvX
efNPxMNalgygQBUYLZ1GwSgYBaNgFAw9cIiDsBpGjQlEmOTAT4RRDAoORCgi0IgTINiIg6hQFACPFiG1PhkFFQ0ZHIFNuILChRvh
jU97gf8MHatMJjIHXWb0X1e23CY4slPER61h+5dDXm9eTY2IlLulvL7gUoXCwQ22txzmSrLMftg6McMrqGvf6pKEzQcyw0oY5IN6
ZrBl/K3ZcJvna5XTtv1CtlEPhBgOtCxo+pdsW3GkwphBn8Fj240aQQ3pIu5Apx1SevMsEwtl/UsSld82nGfU+xClwdl0yvxP/3rZ
Vt4KDbdsh+IpcSze2QluBzz63CJdPqqcOtJxaMIRz+7drB++TyzQletsKWiYvE9Ed922Kd0eq5ctTPOObjGcfqD/kcvDXz9FplX7
M3H9qt+4i3PBzCcKgiwLix1XHE7Uz+jVVXNmc2TXOBe+pWGCkJbYn6IfHQK7E10kls/x2OggfeCodywXu3zF99dfL6u+Sdfl9Oj4
9bzR6+4KvmoDbr7X7mw5Lc5ctlrnagKKWNrfLgxnWKTWn55Q0WnkmXJR063q6zSGcxx8KrGcATqN1/OvX+zWXZZo9kHyXIEiC0uy
wmmVaWal4ocW3gxkOco0qWCzYYlk4QrBBXPZWg7+DGl+YRXBXJ8k//powp0nuReffrsmsKResf7/TQCFnT7l
"""))

GEAENDERT = "Bild geändert, Urteil gilt nicht"


class Bank(Werkbank):
    """Die Werkbank mit echten PNG: jedes gerechnete Bild ist ein anderes."""

    gerechnet = 0

    def render(self, *, knoten, eingaben, out_dir):
        antwort = super().render(knoten=knoten, eingaben=eingaben, out_dir=out_dir)
        Bank.gerechnet += 1
        with open(antwort["bild_png"], "wb") as datei:
            datei.write(_mini_png(64, 40 + Bank.gerechnet % 200))
        return antwort


@pytest.fixture
def mappe(tmp_path):
    """Drei Varianten, gerechnet und beurteilt, mit dem Zwischenspeicher der Mappe."""
    wurzel = _mappe(tmp_path, _glb(tmp_path))
    arbeitsgang.rechne(wurzel, ausfuehrer=Bank().tabelle(), varianten=3)
    return wurzel


def _eintraege(mappe):
    return json.loads((mappe / projekt.PROJEKTDATEI).read_text(encoding="utf-8"))["bilder"]


def _tausche(mappe, nummer=1):
    """Ein heiles, fremdes Bild an die Stelle des beurteilten."""
    datei = mappe / _namen(mappe)[nummer]
    alt = datei.read_bytes()
    datei.write_bytes(_mini_png(300, 200))
    return datei, alt


def _zeichen(server_modul, mappe):  # noqa: F811
    with _Flaeche(server_modul, mappe) as adresse:
        return [b["zeichen"] for b in _hole(adresse, mappe)]


# ------------------------------------------------------------------ die Mappe

def test_ein_geprueftes_bild_traegt_seine_pruefsumme(mappe):
    eintraege = _eintraege(mappe)
    assert len(eintraege) == 3
    for b in eintraege:
        daten = (mappe / b["bild"]).read_bytes()
        assert b["geometrie_bestanden"] is True
        assert b["bild_abdruck"] == {
            "art": "voll", "groesse_byte": len(daten),
            "summe": hashlib.sha256(daten + str(len(daten)).encode()).hexdigest()}


def test_ohne_urteil_keine_pruefsumme(tmp_path):
    wurzel = _mappe(tmp_path, _glb(tmp_path))
    arbeitsgang.rechne(wurzel, ausfuehrer=Bank(urteil=None).tabelle())
    assert [("bild_abdruck" in b, b["geometrie_bestanden"]) for b in _eintraege(wurzel)] == [
        (False, None)]


def test_ein_unsicheres_bild_verliert_seine_stufe_mit_seiner_datei(server_modul, mappe):  # noqa: F811
    """Naht A1369 und A1592: «unsicher» trägt kein Urteil, gehört aber ebenso zu genau dieser Datei."""
    name = _namen(mappe)[1]
    p = projekt.oeffne(mappe)["projekt"]
    projekt.vermerke_bild(p, bild=name, schicht="geometrielayer", abdruck=projekt.bild_abdruck(mappe / name),
                          herkunft={"grund": "Unsicher, bitte ansehen.",
                                    "messung": {"stufe": "unsicher", "gesamtwert_anwendbar": False}})
    projekt.speichere(p, mappe)
    with _Flaeche(server_modul, mappe) as adresse:
        assert _hole(adresse, mappe)[1]["stufe"] == "unsicher"
        _tausche(mappe)
        b = _hole(adresse, mappe)[1]
    assert "stufe" not in b and b["zeichen"] == "nicht-gemessen" and b["geaendert"] is True
    assert f"Urteil: {GEAENDERT}" in _bericht(mappe)[2]


def test_speichern_und_benennen_schreiben_die_pruefsumme_nicht_neu(mappe):
    vorher = [b["bild_abdruck"] for b in _eintraege(mappe)]
    _tausche(mappe)
    projekt.speichere(projekt.oeffne(mappe)["projekt"], mappe)
    projekt.benenne(mappe, bild=_namen(mappe)[1], titel="Ansicht Süd")
    assert [b["bild_abdruck"] for b in _eintraege(mappe)] == vorher


def test_ohne_pruefsumme_der_pruefung_wird_keine_gebildet(tmp_path):
    wurzel = _mappe(tmp_path, _glb(tmp_path))
    (wurzel / "a.png").write_bytes(_mini_png(4, 4))
    p = projekt.oeffne(wurzel)["projekt"]
    projekt.vermerke_bild(p, bild="a.png", schicht="geometrielayer", urteil=True)
    projekt.speichere(p, wurzel)
    assert ["bild_abdruck" in b for b in _eintraege(wurzel)] == [False]


# ------------------------------------------------------------------ Fläche und Bericht

@pytest.mark.parametrize("urteil", [True, False])
def test_ein_ausgetauschtes_bild_verliert_sein_urteil(server_modul, tmp_path, urteil):  # noqa: F811
    wurzel = _mappe(tmp_path, _glb(tmp_path))
    arbeitsgang.rechne(wurzel, ausfuehrer=Bank(urteil=urteil).tabelle(), varianten=3)
    bericht = _bericht(wurzel)
    with _Flaeche(server_modul, wurzel) as adresse:
        vorher = _hole(adresse, wurzel)
        datei, alt = _tausche(wurzel)
        stand = _abdruck(wurzel)
        b = _hole(adresse, wurzel)
        assert b[0] == vorher[0] and b[2] == vorher[2] and "geaendert" not in b[0]
        assert b[1]["zeichen"] == "nicht-gemessen" and b[1]["geaendert"] is True
        assert b[1]["satz"].startswith(GEAENDERT) and not BEHAUPTET.search(b[1]["satz"])
        assert b[1]["score"] is None and b[1]["vorhanden"] is True and "lesbar" not in b[1]

        deckblatt, _, seite, _ = _bericht(wurzel)
        flach = " ".join(deckblatt.split())
        zahlen = "2 bestanden, 0" if urteil else "0 bestanden, 2"
        assert (f"3 Bilder. Grobprüfung: {zahlen} durchgefallen, 0 ohne Urteil, "
                "1 mit geändertem Bild (Urteil gilt nicht).") in flach
        assert f"Urteil: {GEAENDERT}" in seite and not BEHAUPTET.search(seite), seite
        assert _abdruck(wurzel) == stand, "Ansehen ändert nichts in der Mappe"

        datei.write_bytes(alt)
        assert _hole(adresse, wurzel) == vorher and _bericht(wurzel) == bericht


def test_eine_kaputte_datei_heisst_weiter_nicht_lesbar(server_modul, mappe):  # noqa: F811
    (mappe / _namen(mappe)[1]).write_bytes(b"")
    with _Flaeche(server_modul, mappe) as adresse:
        b = _hole(adresse, mappe)[1]
    assert b["satz"].startswith("Bild nicht lesbar") and "geaendert" not in b
    assert "Urteil: Bild nicht lesbar" in _bericht(mappe)[2]


def test_die_seite_sagt_bild_geaendert(server_modul, mappe, tab):  # noqa: F811
    _tausche(mappe)
    with _Flaeche(server_modul, mappe) as adresse:
        tab.gehe(adresse)
        tab.warte_auf(FERTIG)
        for ort in (KARTE, REIHE):
            text = tab.werte(ort % 1)
            assert GEAENDERT in text and "BILD GEÄNDERT" in text, text
            assert not BEHAUPTET.search(text), text
            assert "GEPRÜFT" in tab.werte(ort % 0)
        karte = "document.querySelectorAll('#bilder > .bild')[1]"
        assert tab.werte(karte + ".querySelector('.kopf .zeichen').innerText").lower() == "bild geändert"
        assert tab.werte(karte + ".querySelectorAll('.bestanden').length") == 0
        assert tab.werte(karte + ".querySelectorAll('.rahmen img').length") == 1, "das Bild bleibt sichtbar"
        assert "3 von 3 Bildern da" in tab.werte("document.body.innerText")


def test_eine_geaenderte_unterlage_traegt_kein_geerbtes_urteil(server_modul, mappe):  # noqa: F811
    unten = _namen(mappe)[1]
    basis = {"bild": unten, "geometrie_bestanden": True, "grund": "Geometrie bestanden."}
    eintrag = {"bild": _namen(mappe)[0], "geometrie_bestanden": None, "basis": basis}

    def lies():
        return server_modul._bild_fuer_die_flaeche(
            eintrag, mappe, bilder_der_mappe=_eintraege(mappe))["basis"]
    assert lies() == basis
    _tausche(mappe)
    jetzt = lies()
    assert jetzt["geometrie_bestanden"] is None and jetzt["geaendert"] is True
    assert jetzt["grund"].startswith(GEAENDERT)


# ------------------------------------------------------------------ noch einmal rechnen

def test_ein_urteil_aus_dem_speicher_macht_das_fremde_bild_nicht_gut(server_modul, mappe):  # noqa: F811
    """«Rechnen» ohne Änderung misst nicht: Bild und Urteil kommen aus dem Speicher."""
    _tausche(mappe)
    zahl = Bank.gerechnet
    lauf = arbeitsgang.rechne(mappe, ausfuehrer=Bank().tabelle(), varianten=3)
    assert Bank.gerechnet == zahl and lauf["bilder"], "der Lauf kam aus dem Speicher"
    assert _zeichen(server_modul, mappe) == ["bestanden", "nicht-gemessen", "bestanden"]


def test_neu_gerechnet_und_neu_gemessen_gilt_das_neue_urteil(server_modul, mappe):  # noqa: F811
    _tausche(mappe)
    vorher = [b["bild_abdruck"] for b in _eintraege(mappe)]
    arbeitsgang.rechne(mappe, ausfuehrer=Bank().tabelle(), varianten=3, cache=None)
    assert all(b["bild_abdruck"] != v for b, v in zip(_eintraege(mappe), vorher))
    assert _zeichen(server_modul, mappe) == ["bestanden"] * 3


class Auge(Bank):
    """Die Prüfung sieht die Datei wirklich an: Das fremde Bild fällt durch."""

    def qa(self, *, knoten, eingaben, out_dir):
        antwort = super().qa(knoten=knoten, eingaben=eingaben, out_dir=out_dir)
        with open(eingaben[1]["bild_png"], "rb") as datei:
            fremd = datei.read(20)[16:] != (64).to_bytes(4, "big")
        return {**antwort, "score": 0.31 if fremd else 0.91, "bestanden": not fremd}


def test_schwelle_verstellt_und_zurueck_das_alte_urteil_bleibt_beim_alten_bild(server_modul, mappe):  # noqa: F811
    """M1 b der Gegenlesung: Das zweite Urteil kommt aus dem Speicher und gehört zum alten Bild."""
    def rechne(**mehr):
        arbeitsgang.rechne(mappe, ausfuehrer=Auge().tabelle(), varianten=3, **mehr)
        return _zeichen(server_modul, mappe)
    datei, alt = _tausche(mappe)
    assert rechne(qa_schwelle=0.8) == ["bestanden", "durchgefallen", "bestanden"]
    assert rechne() == ["bestanden", "nicht-gemessen", "bestanden"]
    datei.write_bytes(alt)
    assert _zeichen(server_modul, mappe) == ["bestanden"] * 3


def test_neu_gemessen_gilt_auch_wenn_das_modell_aus_dem_speicher_kommt(server_modul, mappe):  # noqa: F811
    """Dieselbe Zahl wie vorher, aber frisch gemessen: Dann gehört das Urteil zur Datei, die da liegt."""
    _tausche(mappe)
    for eintrag in (mappe / arbeitsgang.SPEICHERORDNER).rglob("*.json"):
        if json.loads(eintrag.read_text(encoding="utf-8")).get("art") == "qa":
            eintrag.unlink()
    lauf = arbeitsgang.rechne(mappe, ausfuehrer=Bank().tabelle(), varianten=3)
    assert all(x["cache_treffer"] and x["gerechnet"] for x in lauf["laeufe"])
    assert _zeichen(server_modul, mappe) == ["bestanden"] * 3


def test_waehrend_der_pruefung_getauscht_gibt_es_kein_urteil(server_modul, tmp_path):  # noqa: F811
    class Dieb(Bank):
        def qa(self, *, knoten, eingaben, out_dir):
            with open(eingaben[1]["bild_png"], "wb") as datei:
                datei.write(_mini_png(300, 200))
            return super().qa(knoten=knoten, eingaben=eingaben, out_dir=out_dir)
    wurzel = _mappe(tmp_path, _glb(tmp_path))
    arbeitsgang.rechne(wurzel, ausfuehrer=Dieb().tabelle())
    (b,) = _eintraege(wurzel)
    assert b["geometrie_bestanden"] is None and "bild_abdruck" not in b
    arbeitsgang.rechne(wurzel, ausfuehrer=Auge().tabelle())
    assert _zeichen(server_modul, wurzel) == ["durchgefallen"], "gemessen, was jetzt da liegt"


# ------------------------------------------------------------------ ältere Mappen

def test_eine_aeltere_mappe_bekommt_auch_beim_rechnen_nichts(server_modul, mappe):  # noqa: F811
    """M1 a der Gegenlesung: Ihre Urteile im Speicher tragen keine Prüfsumme, also schreibt niemand eine."""
    for eintrag in (mappe / arbeitsgang.SPEICHERORDNER).rglob("*.json"):
        inhalt = json.loads(eintrag.read_text(encoding="utf-8"))
        if inhalt.get("art") == "qa":
            del inhalt["ausgaben"]["bild_abdruck"]
        eintrag.write_text(json.dumps(inhalt), encoding="utf-8")
    p = projekt.oeffne(mappe)["projekt"]
    for b in p["bilder"]:
        b.pop("bild_abdruck", None)
    projekt.speichere(p, mappe)
    datei, alt = _tausche(mappe)
    lauf = arbeitsgang.rechne(mappe, ausfuehrer=Bank().tabelle(), varianten=3)
    assert not any(x["gerechnet"] for x in lauf["laeufe"]), "sie rechnet deswegen nicht neu"
    assert all("bild_abdruck" not in b for b in _eintraege(mappe))
    datei.write_bytes(alt)
    assert _zeichen(server_modul, mappe) == ["bestanden"] * 3


def test_eine_aeltere_mappe_gilt_wie_bisher(server_modul, mappe):  # noqa: F811
    p = projekt.oeffne(mappe)["projekt"]
    for b in p["bilder"]:
        b.pop("bild_abdruck", None)
    projekt.speichere(p, mappe)
    assert all("bild_abdruck" not in b for b in _eintraege(mappe)), "nichts wird nachgetragen"
    _tausche(mappe)
    assert _zeichen(server_modul, mappe) == ["bestanden"] * 3
    assert "3 bestanden" in _bericht(mappe)[0]


# ------------------------------------------------------------------ fremde JPEG und WebP (G-A1374)

def _loch(daten, von, laenge):
    return daten[:von] + bytes(laenge) + daten[von + laenge:]


FILM = b"\0\0\0\x18ftypmp42" + bytes(range(256)) * 4 + b"\xff\xda\xff\xd8 Film"
HEIL = {
    "JPEG": JPEG, "JPEG ohne Endmarke": JPEG[:-2], "JPEG mit Film": JPEG + FILM, "WebP": WEBP,
    "JPEG stufenweise, weisser Himmel": STUFENWEISE,
}
KAPUTT = {
    "JPEG halb": JPEG[:len(JPEG) // 2],
    "JPEG kurz vor dem Ende": JPEG[:-40],
    "JPEG zweite Hälfte Nullen": _loch(JPEG, len(JPEG) // 2, len(JPEG) - len(JPEG) // 2),
    "JPEG Loch in der Mitte": _loch(JPEG, len(JPEG) // 2, 520),
    "JPEG stufenweise, abgeschnitten": STUFENWEISE[:len(STUFENWEISE) // 2],
    "WebP zweite Hälfte Nullen": _loch(WEBP, len(WEBP) // 2, len(WEBP) - len(WEBP) // 2),
    "WebP Loch in der Mitte": _loch(WEBP, len(WEBP) // 2, 100),
}


@pytest.mark.parametrize("fall", [*HEIL, *KAPUTT])
def test_fremde_jpeg_und_webp(server_modul, mappe, fall):  # noqa: F811
    """In einer Mappe ohne Prüfsumme entscheidet allein der Inhalt der Datei."""
    p = projekt.oeffne(mappe)["projekt"]
    p["bilder"][1].pop("bild_abdruck", None)
    projekt.speichere(p, mappe)
    (mappe / _namen(mappe)[1]).write_bytes({**HEIL, **KAPUTT}[fall])
    erwartet = "bestanden" if fall in HEIL else "nicht-gemessen"
    assert _zeichen(server_modul, mappe) == ["bestanden", erwartet, "bestanden"]
    wort = "Grobprüfung bestanden" if fall in HEIL else "Bild nicht lesbar"
    assert f"Urteil: {wort}" in _bericht(mappe)[2]


def test_ein_beurteiltes_jpeg_wird_nicht_noch_einmal_angezweifelt(tmp_path, monkeypatch):
    wurzel = _mappe(tmp_path, _glb(tmp_path))
    datei = wurzel / "a.jpg"
    datei.write_bytes(JPEG)
    p = projekt.oeffne(wurzel)["projekt"]
    projekt.vermerke_bild(p, bild="a.jpg", schicht="geometrielayer", urteil=True,
                          abdruck=projekt.bild_abdruck(datei))
    projekt.speichere(p, wurzel)
    monkeypatch.setattr(bericht_pdf, "_inhalt_mangel", lambda *a, **k: pytest.fail("gezweifelt"))
    assert bericht_pdf.bild_befund(p["bilder"][0], datei) is None
