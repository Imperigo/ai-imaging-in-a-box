"""A1379 «Zwilling am Mac wird gefragt»: Auch vom Mac kommt ein gleichnamiges anderes Modell nie
ungefragt in die Mappe am Mac.

Befund der Gegenlesung zu A1339: War die Zwillingsmappe am Heim-PC gerade offen, galt sie nicht als
gleichnamig. Der Server fragte nicht, legte «Modell-2» an, und die Mac-App holte sie in die offene
Mappe am Mac. Dasselbe geschah, wenn der Mac keinen Zwilling nannte.

Der Mac holt ein Modell nur, wenn der Stand «geladen» heisst und ihn nennt (``am_mac``); daran misst
diese Probe, ob ungefragt etwas zu ihm käme. Gefahren gegen den echten ``server.py``, synthetische
Geometrie (Regel 3).
"""
from __future__ import annotations

import urllib.request

import pytest

from aiimaging import modellladen
from test_a0851_klick_zum_bild import server_modul  # noqa: F401
from test_a1339_gleicher_name import (  # noqa: F401
    _abzug, _antworte, _fassung, _frage, _lade, _lade_daneben, _ruf, _stand, haeuser, lage)

OHNE_ZWILLING = {"X-Mappe-Am-Mac": "Haus%20am%20Mac"}
MIT_ZWILLING = {**OHNE_ZWILLING, "X-Mappe-Heim": "Modell"}
KOEPFE = pytest.mark.parametrize("koepfe", [MIT_ZWILLING, OHNE_ZWILLING],
                                 ids=["Zwilling", "ohne Zwilling"])


def _oeffne(adresse, mappe) -> None:
    assert _ruf(adresse, "api/projekt?ordner=" + urllib.request.quote(str(mappe)))[0] == 200


def _holt_der_mac(laden) -> bool:
    return laden["stand"] == "geladen" and bool(laden.get("am_mac"))


# ---------------------------------------------------------------------- Satz 1, 3 und 5

@KOEPFE
@pytest.mark.parametrize("offen", ["Modell", "Anderes"])
def test_vom_mac_wird_gefragt_was_auch_am_heim_pc_offen_ist(lage, haeuser, koepfe, offen):
    adresse, mappe, ort = lage
    _lade_daneben(adresse, haeuser[0], "Anderes.glb")
    _oeffne(adresse, ort / offen)
    vorher = _abzug(ort)
    laden = _lade(adresse, haeuser[1], koepfe=koepfe)
    assert not _holt_der_mac(laden) and _abzug(ort) == vorher, "ohne Antwort bleibt alles"
    # Eine ältere Mac-App kennt nur den Satz.
    assert laden["satz"].startswith("Nichts geändert. Entscheide auf der Web-Seite"), laden
    frage = _frage(adresse)
    assert frage["kennung"] == laden["frage"] and frage["am_mac"] == "Haus am Mac"
    assert str(ort) not in str(frage) and str(ort) not in laden["satz"]
    # Noch einmal laden ist auch hier keine Antwort.
    noch = _lade(adresse, haeuser[1], koepfe=koepfe)
    assert not _holt_der_mac(noch) and noch["frage"] == laden["frage"] and _abzug(ort) == vorher


# ---------------------------------------------------------------------------- Satz 2

@KOEPFE
@pytest.mark.parametrize("antwort", ["neue_fassung", "neue_mappe", "nichts"])
def test_die_antwort_bei_offener_mappe_am_heim_pc(lage, haeuser, koepfe, antwort):
    adresse, mappe, ort = lage
    vorher = _abzug(ort)
    _lade(adresse, haeuser[1], koepfe=koepfe)
    code, _ = _antworte(adresse, antwort)
    laden = _stand(adresse)["laden"]
    assert {k: v for k, v in _abzug(ort).items() if k in vorher} == vorher, "die offene bleibt"
    assert _ruf(adresse, "knoten/mappe")[1]["mappe"] == "Modell"
    if antwort == "nichts":
        assert code == 200 and not (ort / "Modell-2").exists() and _frage(adresse) is None
        return
    assert code == 202 and laden["stand"] == "geladen" and laden["mappe"] == "Modell-2", laden
    assert laden["zuletzt_geoeffnet"] is False and _fassung(ort / "Modell-2") == 1
    assert (ort / "Modell-2" / "quelle" / "f1" / "Modell.glb").read_bytes() == haeuser[1]
    if antwort == "neue_fassung":
        assert laden["am_mac"] == "Haus am Mac" and "nur_am_heim_pc" not in laden
        assert laden["satz"] == ("Neue Fassung für die Mappe am Mac. Am Heim-PC liegt sie als "
                                 "eigene Mappe «Modell-2».")
    else:
        assert laden["nur_am_heim_pc"] is True and not _holt_der_mac(laden)


def test_ein_nicht_offener_zwilling_bekommt_die_fassung_weiterhin_selbst(lage, haeuser):
    adresse, mappe, ort = lage
    _lade_daneben(adresse, haeuser[0], "Anderes.glb")
    _lade(adresse, haeuser[1], koepfe=MIT_ZWILLING)
    assert _antworte(adresse, "neue_fassung")[0] == 202
    laden = _stand(adresse)["laden"]
    assert (laden["mappe"], laden["fassung"]) == ("Modell", 2) and _holt_der_mac(laden)


@KOEPFE
def test_was_nicht_zu_fragen_ist_laedt_wie_bisher(lage, haeuser, koepfe):
    """Dieselbe Datei, oder ein Name, den es noch nicht gibt."""
    adresse, _, ort = lage
    laden = _lade(adresse, haeuser[0], koepfe=koepfe)
    assert _holt_der_mac(laden) and laden["mappe"] == "Modell-2", laden
    laden = _lade(adresse, haeuser[1], "Neubau.glb", koepfe=koepfe)
    assert _holt_der_mac(laden) and laden["mappe"] == "Neubau", laden


def test_ein_zwilling_mit_anderem_dateinamen_wird_nicht_verwechselt(lage, haeuser):
    """Der Zwilling heisst anders als die Datei: Das ist «Andere Datei …», keine Verwechslung."""
    adresse, _, ort = lage
    _lade(adresse, haeuser[0], "Hof.glb")
    laden = _lade(adresse, haeuser[1], "Neubau.glb", koepfe={**OHNE_ZWILLING, "X-Mappe-Heim": "Hof"})
    assert _holt_der_mac(laden) and laden["mappe"] == "Neubau"


def test_ein_verschwundener_zwilling_zaehlt_wie_keiner(lage, haeuser):
    adresse, _, ort = lage
    vorher = _abzug(ort)
    laden = _lade(adresse, haeuser[1], koepfe={**OHNE_ZWILLING, "X-Mappe-Heim": "Weg"})
    assert not _holt_der_mac(laden) and _frage(adresse) and _abzug(ort) == vorher


def test_die_bibliothek_fragt_nur_nach_den_genannten_mappen(lage, haeuser):
    _, mappe, ort = lage
    start = ort / "Start"
    kw = {"ersetzbar": set(), "am_mac": True, "antwort": None}
    assert modellladen.lade(start, "Modell.glb", haeuser[1], auch_fragen={mappe}, **kw)["stand"] == "frage"
    assert modellladen.lade(start, "Modell.glb", haeuser[1], auch_fragen=None, **kw)["stand"] == "frage"
    assert not (ort / "Modell-2").exists()
    assert modellladen.lade(start, "Modell.glb", haeuser[1], **kw)["stand"] == "geladen"


def test_ohne_zwilling_erspart_eine_andere_mappe_mit_dieser_datei_die_frage_nicht(lage, haeuser):
    """Zwei gleichnamige am Heim-PC, eine davon genau diese Datei. Am Mac kann das andere Haus liegen."""
    adresse, _, ort = lage
    _lade(adresse, haeuser[1])
    assert _antworte(adresse, "neue_mappe")[0] == 202
    vorher = _abzug(ort)
    laden = _lade(adresse, haeuser[1], koepfe=OHNE_ZWILLING)
    assert not _holt_der_mac(laden) and _abzug(ort) == vorher
    assert _frage(adresse)["mappe"] == "Modell", "gefragt wird nach der mit dem anderen Inhalt"
    # Nennt der Mac die Mappe mit genau dieser Datei, ist nichts zu verwechseln.
    laden = _lade(adresse, haeuser[1], koepfe={**OHNE_ZWILLING, "X-Mappe-Heim": "Modell-2"})
    assert _holt_der_mac(laden)


# ------------------------------------------- Runde 2: der Ordner heisst anders als die Datei

def _eigener_name(lage, haeuser) -> str:
    """«Haus A» mit einer Modell.glb: so angelegt über die Web-Seite, oder umbenannt."""
    lage[1].rename(lage[2] / "Haus A")
    return "Haus A"


def _luecke(lage, haeuser) -> str:
    """«Modell-2» ohne «Modell»: Jemand hat die erste Mappe verschoben."""
    adresse, mappe, ort = lage
    _lade(adresse, haeuser[0], koepfe=MIT_ZWILLING)
    mappe.rename(ort.parent / "verschoben")
    return "Modell-2"


@pytest.mark.parametrize("offen", [True, False], ids=["offen", "nicht offen"])
@pytest.mark.parametrize("genannt", [True, False], ids=["Zwilling", "ohne Zwilling"])
@pytest.mark.parametrize("stelle", [_eigener_name, _luecke], ids=["Haus A", "Modell-2"])
def test_gefragt_wird_auch_wenn_der_ordner_anders_heisst(lage, haeuser, stelle, genannt, offen):
    adresse, _, ort = lage
    name = stelle(lage, haeuser)
    _lade(adresse, haeuser[0], "Anderes.glb")
    _oeffne(adresse, ort / (name if offen else "Anderes"))
    koepfe = {**OHNE_ZWILLING, **({"X-Mappe-Heim": urllib.request.quote(name)} if genannt else {})}
    vorher = _abzug(ort)
    laden = _lade(adresse, haeuser[1], koepfe=koepfe)
    assert not _holt_der_mac(laden) and _abzug(ort) == vorher, laden
    assert _frage(adresse)["mappe"] == name, _frage(adresse)


@pytest.mark.parametrize("antwort", ["neue_fassung", "neue_mappe", "nichts"])
@pytest.mark.parametrize("stelle", [_eigener_name, _luecke], ids=["Haus A", "Modell-2"])
def test_die_antwort_wenn_der_ordner_anders_heisst(lage, haeuser, stelle, antwort):
    adresse, _, ort = lage
    name = stelle(lage, haeuser)
    _oeffne(adresse, ort / name)
    vorher = _abzug(ort)
    _lade(adresse, haeuser[1], koepfe={**OHNE_ZWILLING, "X-Mappe-Heim": urllib.request.quote(name)})
    code, _ = _antworte(adresse, antwort)
    assert {k: v for k, v in _abzug(ort).items() if k in vorher} == vorher, "die genannte bleibt"
    if antwort == "nichts":
        assert code == 200 and _abzug(ort) == vorher
        return
    laden = _stand(adresse)["laden"]
    assert code == 202 and laden["stand"] == "geladen" and laden["mappe"] == "Modell", laden
    assert (ort / "Modell" / "quelle" / "f1" / "Modell.glb").read_bytes() == haeuser[1]
    assert bool(laden.get("nur_am_heim_pc")) == (antwort == "neue_mappe"), laden


def test_dieselbe_datei_in_einem_anders_genannten_ordner_laedt_ohne_frage(lage, haeuser):
    adresse, _, ort = lage
    name = _eigener_name(lage, haeuser)
    _oeffne(adresse, ort / name)
    laden = _lade(adresse, haeuser[0], koepfe={**OHNE_ZWILLING, "X-Mappe-Heim": "Haus%20A"})
    assert _holt_der_mac(laden) and _frage(adresse) is None, laden
