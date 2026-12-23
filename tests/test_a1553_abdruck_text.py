"""Von Hand geändert bricht nichts: Eine beschädigte Angabe in der Projektdatei bricht die Mappe nicht (A1553).

Geöffnet wird so, wie die Seite es tut: über den Dienst (``GET /api/projekt``). Statt Blender zählt eine Attrappe.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

WURZEL = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(WURZEL / "src"), str(WURZEL / "tests"), str(WURZEL / "oberflaeche")]

import server  # noqa: E402
from test_a1492_glb_verweis import _glb, _gltf, platte  # noqa: E402, F401
from test_a1519_alte_mappe import _mappe, _rechne, _stand, geraet  # noqa: E402, F401
from test_a1524_verweise_zuerst import OBJ, _dae  # noqa: E402

from aiimaging import arbeitsgang, kette, mappenpaket, projekt  # noqa: E402

FEHLT = object()
#: Name → Wert, wie ihn jemand von Hand in die Datei schreibt.
KEIN_TEXT = {"text": "abc", "zahl": 7, "liste": [1], "wahr": True}
KEIN_WEG = {"zahl": 7, "liste": ["a"], "wahr": True, "nullzeichen": "a\x00b", "halbes-zeichen": "a\ud800b",
            "woerterbuch": {"a": 1}}
FAELLE = (
    [(("modell", "abdruck"), n, w) for n, w in KEIN_TEXT.items()]
    + [(("modell", "abdruck"), n, w) for n, w in
       (("leerer-text", ""), ("leere-liste", []), ("leer", {}), ("null", None), ("weg", FEHLT))]
    + [(("modell",), n, w) for n, w in KEIN_TEXT.items()]
    + [(("modell", "pfad"), n, w) for n, w in KEIN_WEG.items()]
    + [(("import",), n, w) for n, w in KEIN_TEXT.items()]
    + [(("import", "glb"), n, w) for n, w in KEIN_WEG.items()]
)
NAMEN = [f"{'.'.join(weg)}-{name}" for weg, name, _ in FAELLE]


@pytest.fixture
def mappe(platte, monkeypatch):
    return _mappe(platte, monkeypatch, "haus.obj", "v 0 0 0\n", alt=False)


def _aendere(mappe: Path, weg, wert) -> bytes:
    datei = mappe / projekt.PROJEKTDATEI
    daten = json.loads(datei.read_text(encoding="utf-8"))
    ziel = daten
    for schluessel in weg[:-1]:
        ziel = ziel[schluessel]
    if wert is FEHLT:
        del ziel[weg[-1]]
    else:
        ziel[weg[-1]] = wert
    datei.write_text(json.dumps(daten), encoding="utf-8")           # mit ``\udXXX``, wie ein Editor
    return datei.read_bytes()


def _seite(mappe: Path) -> dict:
    """Was die Seite beim Öffnen bekommt, über den Dienst."""
    dienst = server.baue_server(ordner=mappe, anschluss=0)
    faden = threading.Thread(target=dienst.serve_forever, daemon=True)
    faden.start()
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{dienst.server_address[1]}/api/projekt", timeout=30) as a:
            return json.loads(a.read())
    finally:
        dienst.shutdown()
        dienst.server_close()
        faden.join(timeout=30)


@pytest.mark.parametrize("weg, name, wert", FAELLE, ids=NAMEN)
def test_die_mappe_geht_auf_sagt_es_und_bleibt_wie_sie_ist(mappe, weg, name, wert):
    vorher = _aendere(mappe, weg, wert)
    seite = _seite(mappe)
    assert seite["modell"]["stand"] == projekt.MODELL_NICHT_PRUEFBAR      # nie «unveraendert»
    assert seite["modell"]["grund"] == projekt.SATZ_BESCHAEDIGT
    assert "«Andere Datei …»" in projekt.SATZ_BESCHAEDIGT and "neu laden" in projekt.SATZ_BESCHAEDIGT
    assert (mappe / projekt.PROJEKTDATEI).read_bytes() == vorher


@pytest.mark.parametrize("weg, name, wert", FAELLE, ids=NAMEN)
def test_neu_laden_hilft_und_das_beschaedigte_bleibt_erhalten(mappe, platte, weg, name, wert):
    _aendere(mappe, weg, wert)
    assert arbeitsgang.ersetze_modell(mappe, platte / "haus.obj")["ersetzt"]
    offen = projekt.oeffne(mappe)
    assert offen["modell_stand"] == projekt.MODELL_UNVERAENDERT
    # Was von Hand dastand, ist nicht gelöscht. ``None``, leer und gefehlt ist nichts aufzuheben.
    if wert not in (None, "", [], {}) and wert is not FEHLT:
        assert offen["projekt"][projekt.BESCHAEDIGT][".".join(weg)] == wert


@pytest.mark.parametrize("weg, wert", [(("modell",), "x"), (("modell", "pfad"), 7), (("modell", "abdruck"), "x"),
                                       (("import",), [1]), (("import", "glb"), "a\ud800b")])
def test_speichern_macht_aus_beschaedigt_nicht_geprueft(mappe, weg, wert):
    _aendere(mappe, weg, wert)
    for _ in range(2):
        projekt.speichere(projekt.oeffne(mappe)["projekt"], mappe)
        offen = projekt.oeffne(mappe)
        assert (offen["modell_stand"], offen["modell_grund"]) == (
            projekt.MODELL_NICHT_PRUEFBAR, projekt.SATZ_BESCHAEDIGT)
        assert offen["projekt"][projekt.BESCHAEDIGT][".".join(weg)] == wert


@pytest.mark.parametrize("wert", ["../a\x00b", "../a\ud800b"], ids=["nullzeichen", "halbes-zeichen"])
def test_auch_ein_weg_mit_punkten_haelt_das_speichern_nicht_auf(mappe, wert):
    _aendere(mappe, ("modell", "pfad"), wert)
    projekt.speichere(projekt.oeffne(mappe)["projekt"], mappe)
    assert projekt.oeffne(mappe)["modell_stand"] == projekt.MODELL_NICHT_PRUEFBAR


@pytest.mark.parametrize("weg, wert", [(("modell",), "x"), (("modell", "pfad"), 7), (("modell", "pfad"), FEHLT),
                                       (("modell", "abdruck"), "x"), (("modell", "abdruck"), [1])])
def test_beim_rechnen_gilt_das_modell_nicht_als_geprueft(mappe, weg, wert):
    assert _rechne(mappe)[2]["modell_hinweis"] is None                    # heil und hier geladen
    _aendere(mappe, weg, wert)
    knoten, gerechnet, lauf = _rechne(mappe)
    assert (knoten["status"], gerechnet, lauf["modell_hinweis"]) == ("ok", 1, kette.NICHT_GEPRUEFT)


@pytest.mark.parametrize("name", ["haus.obj", "haus.dae"])
def test_ein_spaeter_ausgetauschtes_bild_faellt_auf(platte, monkeypatch, name):
    """Gegenlesen A1519, B1: Das Bild neben dem Modell führte nach draussen und wurde später ein echtes."""
    (platte / "haus.mtl").write_text("newmtl M\nmap_Kd bild.png\n")
    (platte / "bild.png").write_bytes((platte / "eigen.png").read_bytes())
    mappe = _mappe(platte, monkeypatch, name, OBJ.format("haus.mtl") if name.endswith(".obj") else _dae("bild.png"))
    assert _rechne(mappe)[2]["modell_hinweis"] is None
    spaeter = time.time() + 60
    os.utime(platte / "bild.png", (spaeter, spaeter))
    knoten, _, lauf = _rechne(mappe)
    assert (knoten["status"], lauf["modell_hinweis"]) == ("ok", kette.NICHT_GEPRUEFT)


def test_eine_heile_mappe_bleibt_ohne_ein_wort(mappe, platte):
    vorher = _stand(platte, mappe)
    seite = _seite(mappe)
    assert seite["modell"]["stand"] == projekt.MODELL_UNVERAENDERT
    projekt.speichere(projekt.oeffne(mappe)["projekt"], mappe)
    assert projekt.BESCHAEDIGT not in projekt.oeffne(mappe)["projekt"]
    assert {k: v for k, v in _stand(platte, mappe).items() if projekt.PROJEKTDATEI not in k} == {
        k: v for k, v in vorher.items() if projekt.PROJEKTDATEI not in k}


def test_auch_das_weggelegte_nennt_beim_speichern_niemanden(mappe):
    _aendere(mappe, ("modell",), ["/home/jemand/laden/haus.obj"])
    projekt.speichere(projekt.oeffne(mappe)["projekt"], mappe)
    assert "/home/jemand" not in (mappe / projekt.PROJEKTDATEI).read_text(encoding="utf-8")


def test_die_liste_fuer_den_mac_nennt_sie_nach_dem_neuladen_wieder_lesbar(mappe, platte):
    _aendere(mappe, ("modell",), ["haus.obj"])
    zeile = lambda: mappenpaket.mappen_am_heim(mappe, rueckfall=platte / "leer")["mappen"][0]  # noqa: E731
    assert zeile()["hinweis"] == mappenpaket.SATZ_NICHT_LESBAR
    arbeitsgang.ersetze_modell(mappe, platte / "haus.obj")
    assert zeile()["hinweis"] is None and zeile()["modell"]
