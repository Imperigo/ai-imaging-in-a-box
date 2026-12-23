"""«Noch einmal laden» ist für ein gekoppeltes Gerät kein Weg an den bekannten Mappen vorbei (A1406 mit A1471).

``POST /knoten/modell-laden?weiter=<Mappe>`` (A1406) nennt eine Mappe, aber nicht unter ``ordner``. Ein Gerät
konnte damit eine fremde Mappe mit abgebrochenem Laden öffnen, und danach galten auch ihre Nachbarn als bekannt.
"""
from __future__ import annotations

import json
import time
import urllib.parse

import pytest
from test_a1197_z_oben import SZENE_Y_OBEN
from test_a1339_gleicher_name import _schreibe
from test_a1471_nur_mappen import geraet, modul, platte, rechner  # noqa: F401 (Vorrichtungen)


def _angefangen(mappe):
    (mappe / "quelle" / "f1").mkdir(parents=True)
    _schreibe(mappe / "quelle" / "f1" / "haus.glb", SZENE_Y_OBEN)
    return mappe


def _weiter(dienst, mappe) -> tuple[int, dict]:
    code, rumpf = dienst.frage("POST", "/knoten/modell-laden?weiter=" + urllib.parse.quote(str(mappe)))
    return code, json.loads(rumpf)


def _fertig(dienst) -> dict:
    for _ in range(100):
        laden = json.loads(dienst.frage("GET", "/knoten/modell-laden")[1]).get("laden") or {}
        if laden.get("stand") != "laeuft":
            break
        time.sleep(0.1)
    return laden


@pytest.mark.parametrize("wo", ["privat/Angefangen", "mappen/Haus/../../privat/Angefangen", "verweis"])
def test_ein_geraet_laedt_keine_fremde_mappe_fertig(geraet, platte, wo):  # noqa: F811
    mappe = _angefangen(platte / "privat" / "Angefangen")
    (platte / "verweis").symlink_to(mappe)
    code, antwort = _weiter(geraet, platte / wo)
    assert not _fertig(geraet)
    assert code == 404 and sorted(p.name for p in mappe.iterdir()) == ["quelle"]
    # Derselbe Satz, gleich ob dort etwas liegt: Sonst liesse sich die Platte abfragen.
    assert _weiter(geraet, platte / "privat" / "gibt-es-nicht") == (code, antwort)
    assert _weiter(geraet, platte / "privat" / "Fremd") == (code, antwort)
    assert str(platte) not in antwort["fehler"]
    assert geraet.frage("GET", "/api/projekt", ordner=str(platte / "privat" / "Fremd"))[0] == 404


def test_am_rechner_laedt_es_fertig(rechner, platte):  # noqa: F811
    mappe = _angefangen(platte / "privat" / "Angefangen")
    assert _weiter(rechner, mappe)[0] == 202
    assert _fertig(rechner)["stand"] == "geladen" and (mappe / "projekt.json").is_file()
