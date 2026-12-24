"""Eine Mappe aus einer neueren Visbox rechnet weiter und sagt, was sie nicht versteht (A1641).

Gefragt wird über den Dienst, wie die Seite und die Knotenansicht es tun.
"""
from __future__ import annotations

import json
import sys
import threading
import urllib.request
from pathlib import Path

import pytest

WURZEL = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(WURZEL / "src"), str(WURZEL / "tests"), str(WURZEL / "oberflaeche")]

from test_a1492_glb_verweis import platte  # noqa: E402, F401
from test_a1519_alte_mappe import geraet  # noqa: E402, F401
from test_a1553_abdruck_text import _aendere, _seite, mappe as _leere_mappe  # noqa: E402, F401
from test_arbeitsgang import Werkbank  # noqa: E402
import test_skizze_folge as folge  # noqa: E402
from test_skizze_folge import mappe as _skizzen_mappe  # noqa: E402, F401

import server  # noqa: E402
from aiimaging import arbeitsgang, kette, knotenweg, mappenpaket, projekt  # noqa: E402

FREMD = {"belichtung_neu": 3, "stil_neu": {"art": "kreide"}}
SATZ = "mit nicht verstandener Einstellung gerechnet"


@pytest.fixture
def mappe(_leere_mappe):
    """Eine Mappe, wie die Seite sie führt: mit Prompt und Hochachse."""
    _aendere(_leere_mappe, ("einstellungen",), {"prompt": "ein Haus", "up_axis": "Y"})
    return _leere_mappe


def _mische(mappe, **neu) -> dict:
    alt = json.loads((mappe / projekt.PROJEKTDATEI).read_text(encoding="utf-8")).get("einstellungen") or {}
    werte = {**alt, **neu}
    _aendere(mappe, ("einstellungen",), werte)
    return werte


def _gespeichert(mappe) -> dict:
    return json.loads((mappe / projekt.PROJEKTDATEI).read_text(encoding="utf-8"))["einstellungen"]


def _anfrage(mappe, weg, leib=None):
    dienst = server.baue_server(ordner=mappe, anschluss=0)
    faden = threading.Thread(target=dienst.serve_forever, daemon=True)
    faden.start()
    try:
        adresse = f"http://127.0.0.1:{dienst.server_address[1]}{weg}"
        anfrage = urllib.request.Request(
            adresse, data=None if leib is None else json.dumps(leib).encode(),
            headers={} if leib is None else {"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(anfrage, timeout=60) as antwort:
                return antwort.status, json.loads(antwort.read())
        except urllib.error.HTTPError as fehler:
            return fehler.code, json.loads(fehler.read())
    finally:
        dienst.shutdown()
        dienst.server_close()


def _am_bild(bild: dict) -> list[str]:
    """Was die Seite an diesem Bild zeigt: die Hinweise und, wo nicht gemessen ist, den eigenen Satz."""
    return [h for h in (*(bild["hinweise"] or ()), bild.get("unterlage_hinweis")) if h]


def _nennt_beide(satz: str) -> bool:
    return all(f"«{name}»" in satz for name in FREMD)


# ── 1: nichts bricht ab, ein Satz nennt sie, gerechnet wird mit den bekannten ───────────────
def _rechne(mappe, **mehr) -> dict:
    """Der Weg des Produkts, mit der Werkbank an Stelle von Blender und Bildmodell."""
    return arbeitsgang.rechne(mappe, ausfuehrer=Werkbank().tabelle(), cache=None, **mehr)


def test_eine_unbekannte_einstellung_bricht_das_rechnen_nicht_ab(mappe):
    _mische(mappe, **FREMD)
    ergebnis = _rechne(mappe)
    assert ergebnis["vermerkt"] >= 1 and _nennt_beide(ergebnis["einstellungen_hinweis"])


def test_die_seite_baut_den_baum_und_nennt_die_einstellung(mappe):
    _mische(mappe, **FREMD)
    seite = _seite(mappe)
    assert seite["knotenbaum"] and not seite["knotenbaum_fehler"]
    assert [h for h in seite["import"]["hinweise"] if _nennt_beide(h)]
    # Die Bedienfelder wissen weiter, wohin ein bekanntes Feld wirkt.
    assert {f["name"]: f for f in seite["bedienfelder"]}["prompt"]["wirkt_auf"] != server.WIRKT_UNBEKANNT


def test_gerechnet_wird_mit_den_bekannten(mappe):
    _mische(mappe, seed=41, **FREMD)
    _rechne(mappe)
    assert projekt.oeffne(mappe)["projekt"]["bilder"][-1]["herkunft"]["seed"] == 41


@pytest.mark.parametrize("wie", ["entwurf", "varianten"])
def test_auch_entwurf_und_varianten_rechnen(mappe, wie):
    _mische(mappe, **FREMD)
    angabe = {"entwurf": True} if wie == "entwurf" else {"varianten": 2}
    ergebnis = _rechne(mappe, **angabe)
    assert ergebnis["vermerkt"] >= 1 and _nennt_beide(ergebnis["einstellungen_hinweis"])


def test_eine_unbekannte_angabe_im_aufruf_bleibt_ein_fehler(mappe):
    with pytest.raises(TypeError):
        _rechne(mappe, belichtung_neu=3)


# ── 2: sie bleibt beim Speichern erhalten ───────────────────────────────────────────────────
def test_speichern_ueber_die_seite_behaelt_die_unbekannte(mappe):
    werte = _mische(mappe, **FREMD)
    status, antwort = _anfrage(mappe, "/api/einstellungen",
                               {"ordner": str(mappe), "einstellungen": {"seed": 5}, "gesehen": {"seed": werte.get("seed")}})
    assert status == 200, antwort
    assert {n: _gespeichert(mappe)[n] for n in FREMD} == FREMD and _gespeichert(mappe)["seed"] == 5


def test_rechnen_behaelt_die_unbekannte_fuer_die_neuere_fassung(mappe):
    _mische(mappe, **FREMD)
    _rechne(mappe)
    assert {n: _gespeichert(mappe)[n] for n in FREMD} == FREMD


def test_eine_neu_geschickte_unbekannte_wird_weiter_abgewiesen(mappe):
    vorher = (mappe / projekt.PROJEKTDATEI).read_bytes()
    status, antwort = _anfrage(mappe, "/api/einstellungen",
                               {"ordner": str(mappe), "einstellungen": {"tipfehler": 1}, "gesehen": {}})
    assert status != 200 and "tipfehler" in antwort["fehler"]
    assert (mappe / projekt.PROJEKTDATEI).read_bytes() == vorher


# ── 3: es steht am Bild ─────────────────────────────────────────────────────────────────────
def test_am_bild_steht_dass_etwas_nicht_verstanden_wurde(mappe):
    _mische(mappe, **FREMD)
    _rechne(mappe)
    hinweise = _am_bild(_seite(mappe)["bilder"][-1])
    assert [h for h in hinweise if SATZ.lower() in h.lower() and _nennt_beide(h)]


def test_ohne_unbekannte_steht_nichts_da(mappe):
    _rechne(mappe)
    seite = _seite(mappe)
    texte = [*_am_bild(seite["bilder"][-1]), *seite["import"]["hinweise"]]
    assert not [h for h in texte if "nicht verstanden" in h.lower() or "versteht" in h]


def test_der_satz_am_bild_bleibt_auch_wenn_die_einstellung_weg_ist(mappe):
    werte = _mische(mappe, **FREMD)
    _rechne(mappe)
    _aendere(mappe, ("einstellungen",), {k: v for k, v in werte.items() if k not in FREMD})
    assert [h for h in _am_bild(_seite(mappe)["bilder"][-1]) if SATZ.lower() in h.lower()]


# ── 4: die Knotenansicht ────────────────────────────────────────────────────────────────────
def _knoten(mappe) -> dict:
    status, antwort = _anfrage(mappe, server.WEG_KNOTEN_MAPPE)
    assert status == 200, antwort
    return antwort


@pytest.mark.parametrize("abdruck", [None, {}, "abc"], ids=["fehlt", "leer", "text"])
def test_die_knotenansicht_sagt_modell_neu_laden(mappe, abdruck):
    vorher = _aendere(mappe, ("modell", "abdruck"), abdruck)
    # Die Handlung zuerst: Der Knoten schneidet nach vier Zeilen ab.
    assert _knoten(mappe)["glb_stand"]["satz"].startswith("Modell neu laden")
    assert (mappe / projekt.PROJEKTDATEI).read_bytes() == vorher


def test_die_knotenansicht_nennt_die_unbekannte_einstellung(mappe):
    _mische(mappe, **FREMD)
    assert _nennt_beide(_knoten(mappe)["glb_stand"]["satz"])


def test_auch_das_mappenpaket_fuer_den_mac_traegt_den_satz(mappe):
    _aendere(mappe, ("modell", "abdruck"), None)
    knoten = mappenpaket.paket(mappe)["knoten"]
    assert knoten["glb_stand"]["satz"].startswith("Modell neu laden") and "mappe_hinweis" not in knoten


def test_die_knotenansicht_schweigt_bei_heiler_mappe(mappe):
    assert _knoten(mappe)["glb_stand"]["satz"] == ""


# ── Die Trennung selbst ─────────────────────────────────────────────────────────────────────
def test_alles_was_die_kette_nimmt_gilt_als_bekannt():
    import inspect

    alle = dict.fromkeys(inspect.signature(kette.baue_kette).parameters, 1)
    assert kette.trenne_einstellungen(alle) == (alle, [])


# ── Runde 2 ─────────────────────────────────────────────────────────────────────────────────
def test_die_skizze_aus_der_knotenansicht_traegt_den_vermerk_am_ergebnis(tmp_path, _skizzen_mappe):
    u = folge._bild_von_hand(_skizzen_mappe, auge=folge.AUGE, blick_auf=folge.ZIEL)
    folge._skizze_auf(_skizzen_mappe, "skizze-b.png", u)
    _mische(_skizzen_mappe, **FREMD)
    ordner = folge._bestellen_und_freigeben(tmp_path / "ablage", _skizzen_mappe, folge._szene(name="skizze-b.png"))
    folge._abholen(ordner, folge._Modell())
    ergebnis = folge._ergebnis(ordner)
    assert _nennt_beide(json.dumps(ergebnis, ensure_ascii=False))
    assert SATZ.lower() in json.dumps(ergebnis, ensure_ascii=False).lower()


def test_ohne_messung_bleibt_es_nicht_gemessen_und_der_vermerk_steht_trotzdem():
    bild = server._hinweise_zum_bild({"herkunft": {"nicht_verstanden": list(FREMD)}})
    assert bild["hinweise"] is None
    assert SATZ.lower() in bild["unterlage_hinweis"].lower() and _nennt_beide(bild["unterlage_hinweis"])


def test_beim_anlegen_wird_ein_unbekannter_name_abgelehnt(mappe, tmp_path):
    modell = tmp_path / "m.glb"
    modell.write_bytes(b"glTF\x02\x00\x00\x00")
    status, antwort = _anfrage(mappe, "/api/anlegen", {"ordner": str(tmp_path / "neu"), "modell": str(modell),
                                                       "einstellungen": {"promt": "ein Haus"}})
    assert status != 200 and "«promt»" in antwort["fehler"]
    assert not (tmp_path / "neu" / projekt.PROJEKTDATEI).exists()


def test_der_hinweis_verdraengt_den_satz_am_modell_nicht():
    antwort = {"glb": True, "grund": "", "glb_stand": {"satz": "Bauteile fehlen."}, "mappe_hinweis": "Neu."}
    assert knotenweg.mit_mappe_hinweis(antwort)["glb_stand"]["satz"] == "Bauteile fehlen. Neu."


def test_ohne_modell_steht_der_hinweis_beim_grund(mappe):
    _mische(mappe, **FREMD)
    (mappe / "modell.glb").unlink(missing_ok=True)
    _aendere(mappe, ("import", "glb"), None)
    antwort = _knoten(mappe)
    assert not antwort["glb"] and _nennt_beide(antwort["grund"])
