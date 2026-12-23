"""A1578 «Gerät sichert nur, was es darf»: Ein gekoppeltes Gerät schreibt nirgends hin, wo es nicht auch
lesen darf, auch nicht mit einem selbst gerechneten ``platz`` (M1 aus der Gegenlesung A1511 Runde 2).
Und Name, Modell und Graph der Knotenansicht gehören immer zur selben Mappe, auch wenn die erste noch
nicht oder nie gelesen war und das Lesen der neuen abbricht (M2).

Gefahren gegen den echten ``server.py``, die Knotenansicht in Chromium.
"""
from __future__ import annotations

import base64
import hashlib
import http.client
import json
import time
import urllib.parse

import pytest

from test_a0851_klick_zum_bild import server_modul  # noqa: F401
from test_a1339_gleicher_name import _knotenansicht, _waehle_datei, browser, haeuser  # noqa: F401
from test_a1423_wohin import lage  # noqa: F401
from test_knotenweg import SZENE
from test_a1471_nur_mappen import (KENNWORT, SCHREIBWEGE, _dienst, _mappe, _stand, geraet, modul, platte,  # noqa: F401
                                   rechner)
from test_a1494_ohne_rueckweg import FELD, NETZ, ZEILE, _hat
from test_a1511_wechsel_sichert import GROESSE, _bereit, _datei, _tippe

GRAPH = {"graphen": [{"id": "visgraph_1", "kind": "visgraph", "name": "Fremdwort", "nodes": [], "edges": []}]}

#: Die schreibenden Wege der Knotenansicht und der Brücke, die nicht in ``WEGTAFEL`` stehen.
KNOTEN_SCHREIBWEGE = ("/knoten/graph", "/knoten/modell-laden", "/bruecke/jobs")


@pytest.fixture(autouse=True)
def frisch(modul):
    """Was der Server sich merkt, liegt auf der Klasse: Jede Probe beginnt ohne."""
    k = modul.Flaeche
    k.plaetze.clear()
    k.orte.clear()
    k.am_rechner_geoeffnet = frozenset()
    k.zuletzt_geoeffnet = None


def _platz(ordner) -> str:
    return hashlib.sha256(str(ordner.resolve()).encode()).hexdigest()[:16]


def _formular(dienst, weg, felder: dict) -> None:
    """Ein Formular mit Datei, wie die Ansicht es schickt: Nur so erreicht es den schreibenden Code."""
    g = "----a1578"
    rumpf = b""
    for name, wert in felder.items():
        datei = '; filename="modell.glb"' if name in ("datei", "model") else ""
        rumpf += f'--{g}\r\nContent-Disposition: form-data; name="{name}"{datei}\r\n\r\n'.encode()
        rumpf += (wert if isinstance(wert, bytes) else str(wert).encode()) + b"\r\n"
    wer = base64.b64encode(f"{dienst.modul.BENUTZER}:{KENNWORT}".encode()).decode()
    anschluss = dienst.server.server_address[1]
    leitung = (http.client.HTTPConnection("127.0.0.1", anschluss, timeout=10) if dienst.kontext is None
               else http.client.HTTPSConnection("127.0.0.1", anschluss, timeout=10, context=dienst.kontext))
    try:
        leitung.request("POST", weg, rumpf + f"--{g}--\r\n".encode(),
                        {"Authorization": f"Basic {wer}", **dienst.koepfe,
                         "Content-Type": f"multipart/form-data; boundary={g}",
                         "X-Mappe-Am-Mac": "Fremd", "X-Mappe-Am-Heim-PC": "Fremd"})
        leitung.getresponse().read()
    except (ConnectionError, http.client.HTTPException):
        pass                    # abgewiesen, bevor der Rumpf gelesen war
    finally:
        leitung.close()


def _sichere(dienst, mappe, **mehr):
    frage = urllib.parse.urlencode({"mappe": mappe.name, "platz": _platz(mappe), **mehr})
    code, roh = dienst.frage("POST", f"/knoten/graph?{frage}", GRAPH)
    return code, json.loads(roh)


# ---------------------------------------------------------------------------- M1: die drei Lagen


def test_eine_nur_angeschaute_private_mappe_nimmt_vom_geraet_nichts(geraet, rechner, platte):
    fremd = platte / "privat" / "Fremd"
    assert "platz" in json.loads(rechner.frage("GET", "/knoten/graph", ordner=str(fremd))[1])
    assert geraet.frage("GET", "/knoten/graph", ordner=str(fremd))[0] == 404
    vorher = _stand(platte)
    assert _sichere(geraet, fremd)[0] == 404
    assert _stand(platte) == vorher


def test_nach_dem_neustart_oeffnet_der_platz_keine_nachbarmappe(geraet, rechner, modul, platte):
    """Am Rechner war eine private Mappe offen, dann wieder «Haus»; die Nachbarin der privaten bleibt zu."""
    fremd = platte / "privat" / "Fremd"
    nachbar = _mappe(platte / "privat" / "Nachbar")
    haus = platte / "mappen" / "Haus"
    assert geraet.frage("GET", "/knoten/graph", ordner=str(nachbar))[0] == 404
    modul.Flaeche.plaetze.clear()                                    # Neustart
    for offen in (fremd, haus):
        assert geraet.frage("GET", "/api/projekt", ordner=str(haus))[0] == 200
        geraet.server.RequestHandlerClass.zuletzt_geoeffnet = str(offen)
        if offen == fremd:                  # der Server findet die Nachbarin, das Gerät darf sie nicht
            vorher = _stand(platte)
            code, d = _sichere(geraet, nachbar)
            assert code == 404, (code, d)
            assert _stand(platte) == vorher


@pytest.mark.parametrize("neustart", [False, True], ids=["laufend", "neu-gestartet"])
@pytest.mark.parametrize("datei", ["projekt", "graph"])
def test_zeigt_eine_datei_der_mappe_hinaus_wird_nichts_geschrieben(geraet, rechner, modul, platte, datei,
                                                                    neustart):
    hof = platte / "mappen" / "Hof"
    assert "platz" in json.loads(geraet.frage("GET", "/knoten/graph", ordner=str(hof))[1])
    name = modul.projekt.PROJEKTDATEI if datei == "projekt" else modul.knotenweg.GRAPH_DATEI
    innen, aussen = hof / name, platte / "privat" / name
    if innen.exists():
        innen.rename(aussen)
    else:
        aussen.write_text(json.dumps({"format": 1, "graphen": []}), encoding="utf-8")
    innen.symlink_to(aussen)
    stand = json.loads(rechner.frage("GET", "/knoten/graph", ordner=str(hof))[1]).get("stand")
    if neustart:
        modul.Flaeche.plaetze.clear()
    vorher = aussen.read_bytes()
    assert geraet.frage("GET", "/knoten/graph", ordner=str(hof))[0] == 404
    assert _sichere(geraet, hof, **({"stand": stand} if stand else {}))[0] == 404
    assert innen.is_symlink() and aussen.read_bytes() == vorher


@pytest.mark.parametrize("neustart", [False, True], ids=["laufend", "neu-gestartet"])
def test_in_eine_erlaubte_mappe_sichert_das_geraet_weiter(geraet, modul, platte, neustart):
    hof = platte / "mappen" / "Hof"
    assert geraet.frage("GET", "/knoten/graph", ordner=str(hof))[0] == 200
    if neustart:
        modul.Flaeche.plaetze.clear()
    code, d = _sichere(geraet, hof)
    assert code == 200, d
    assert _hat(hof, "Fremdwort")


def test_am_rechner_sichert_es_auch_in_die_nur_angeschaute(rechner, platte):
    fremd = platte / "privat" / "Fremd"
    assert rechner.frage("GET", "/knoten/graph", ordner=str(fremd))[0] == 200
    assert _sichere(rechner, fremd)[0] == 200 and _hat(fremd, "Fremdwort")


# ---------------------------------------------------------------------------- alle schreibenden Wege


def test_jeder_schreibende_weg_steht_in_der_probe(modul):
    """Kommt ein Weg dazu, gehört er in eine der beiden Listen, und damit unter die Probe darunter."""
    ohne = {modul.WEG_VERBINDEN, modul.WEG_ABBRECHEN, modul.WEG_KOPPLUNG, modul.WEG_KOPPLUNG_ANFORDERN}
    assert set(modul.WEGTAFEL) == set(SCHREIBWEGE) | ohne
    quelle = __import__("inspect").getsource(modul.Flaeche._knotenweg_handeln)
    wege = {name for name in __import__("re").findall(r"pfad == (WEG_\w+)", quelle)}
    assert wege == {"WEG_KNOTEN_MODELL_LADEN", "WEG_KNOTEN_GRAPH"}, wege
    zweige = set(__import__("re").findall(r'teile\[2\] in \(([^)]*)\)|teile == \["(\w+)"\]', quelle))
    assert zweige == {('"approve", "cancel"', ""), ("", "jobs")}, zweige


@pytest.mark.parametrize("weg", [*SCHREIBWEGE, *KNOTEN_SCHREIBWEGE])
def test_kein_schreibender_weg_aendert_eine_private_mappe(geraet, rechner, platte, weg):
    """Die private Mappe ist am Rechner angeschaut, ihr Platz also bekannt. Jeder Weg bekommt sie genannt."""
    fremd = platte / "privat" / "Fremd"
    rechner.frage("GET", "/knoten/graph", ordner=str(fremd))
    vorher = _stand(platte / "privat")
    nennt = {"ordner": str(fremd), "platz": _platz(fremd), "mappe": "Fremd", "ort": "geraten"}
    if weg == "/knoten/graph":
        for zusatz in ({"platz": _platz(fremd), "mappe": "Fremd"}, {"ordner": str(fremd)}, {"mappe": "Fremd"}):
            geraet.frage("POST", f"{weg}?{urllib.parse.urlencode(zusatz)}", GRAPH)
    elif weg == "/knoten/modell-laden":
        for zusatz in ({"mappe": "Fremd"}, {"mappe": "Fremd", "ort": "geraten"}):
            _formular(geraet, weg, {"datei": b"glTF", **zusatz})
    elif weg == "/bruecke/jobs":
        _formular(geraet, weg, {"scene": json.dumps(SZENE), "model": b"glTF", "mappe": "Fremd"})
    else:
        rumpf = {**SCHREIBWEGE[weg], **nennt}
        geraet.frage("POST", f"{weg}?{urllib.parse.urlencode({'ordner': str(fremd)})}", rumpf)
        geraet.frage("POST", weg, rumpf)
    time.sleep(0.3)
    assert _stand(platte / "privat") == vorher


# ---------------------------------------------------------------------------- M2


#: Jedes Lesen der Mappe, das vor dem ersten «Datei laden …» beginnt (Knoten «Skizze» und Seite lesen sie
#: beide): es scheitert, oder es geht erst los, wenn ``window.kommt()`` gerufen ist.
ERSTES = """(() => { const alt = window.fetch; let geladen = false;
  const frei = new Promise((f) => { window.kommt = f; });
  window.fetch = async (weg, o) => { const w = String(weg).split('?')[0];
    if (w === './modell-laden' && o && o.method === 'POST') geladen = true;
    if (w === './mappe' && !geladen) { window.gehalten = (window.gehalten || 0) + 1; WIE }
    return alt(weg, o); }; })();"""
WIE = {"nie": "throw new TypeError('Netz weg');", "spaet": "await frei;"}


def _ohne_erstes_lesen(tab, adresse, wie: str) -> None:
    tab.rufe("Page.enable")
    tab.rufe("Page.addScriptToEvaluateOnNewDocument", source=ERSTES.replace("WIE", WIE[wie]))
    tab.gehe(adresse + "knoten/?")
    tab.warte_auf(f"window.gehalten > 0 && !!{FELD}", 30)
    time.sleep(2)


def _lade(tab, datei) -> None:
    _waehle_datei(tab, datei)
    tab.warte_auf("!!document.querySelector('[data-testid=modell-antwort-neue_mappe]')", 30)


@pytest.mark.parametrize("bricht", ["/graph", "/modell.glb"])
@pytest.mark.parametrize("wie", ["nie", "spaet"])
def test_war_die_erste_mappe_nicht_gelesen_und_die_neue_bricht_ab(browser, lage, haeuser, tmp_path, wie,
                                                                 bricht):
    adresse, umbau, ort = lage
    satz = "[...document.querySelectorAll('.k-meldung-text')].map((t) => t.textContent).join(' ')"
    knoten = ("['modell-mappe','modell-noch'].map((n) => (document.querySelector('[data-testid=' + n + ']') "
              "|| {}).textContent || '').join(' ')")
    with _knotenansicht(browser, adresse, GROESSE) as tab:
        _ohne_erstes_lesen(tab, adresse, wie)
        _tippe(tab, "Merksatz")
        time.sleep(2)
        tab.werte(NETZ)
        _lade(tab, _datei(tmp_path, haeuser[1]))
        tab.werte(f"(window.brich = (w, wie) => wie === 'GET' && w.includes('{bricht}'), 1)")
        tab.klicke("[data-testid=modell-antwort-neue_mappe]")
        tab.warte_auf(f"{satz}.includes('Hier bleibt «Umbau» offen')", 30)
        tab.werte("(window.brich = () => false, window.kommt && window.kommt(), 1)")
        time.sleep(2)                                            # ein spätes erstes Lesen kommt jetzt an
        assert "«haus»" not in tab.werte(knoten), tab.werte(knoten)
        _tippe(tab, "Danach")
        time.sleep(3)
        assert tab.werte(f"{FELD}.value") == "Danach"
    assert _hat(umbau, "Danach") and not _hat(ort / "haus", "Danach")


@pytest.mark.parametrize("wie", ["nie", "spaet"])
def test_war_die_erste_mappe_nicht_gelesen_und_die_neue_kommt_an(browser, lage, haeuser, tmp_path, wie):
    adresse, umbau, ort = lage
    with _knotenansicht(browser, adresse, GROESSE) as tab:
        _ohne_erstes_lesen(tab, adresse, wie)
        _tippe(tab, "Merksatz")                                  # weniger als die Sekunde bis zum Sichern
        _lade(tab, _datei(tmp_path, haeuser[1]))
        tab.klicke("[data-testid=modell-antwort-neue_mappe]")
        tab.warte_auf(f"{ZEILE}.includes('«haus»')", 30)
        tab.werte("(window.kommt && window.kommt(), 1)")
        time.sleep(2)
        assert "«haus»" in tab.werte(ZEILE)
        _tippe(tab, "Nachher")
        time.sleep(3)
    assert _hat(umbau, "Merksatz") and _hat(ort / "haus", "Nachher") and not _hat(umbau, "Nachher")


def test_ist_das_netz_ganz_weg_bleibt_die_bisherige_mappe(browser, lage, haeuser, tmp_path):
    """Gegenlesung A1560: Nach der Wahl geht nichts mehr durch als das Nachsehen, ob geladen ist."""
    adresse, umbau, ort = lage
    with _knotenansicht(browser, adresse, GROESSE) as tab:
        _bereit(tab)
        _tippe(tab, "Merksatz")
        time.sleep(2)
        tab.werte(NETZ)
        _lade(tab, _datei(tmp_path, haeuser[1]))
        tab.werte("(window.brich = (w) => !w.includes('modell-laden'), 1)")
        tab.klicke("[data-testid=modell-antwort-neue_mappe]")
        satz = "[...document.querySelectorAll('.k-meldung-text')].map((t) => t.textContent).join(' ')"
        tab.warte_auf(f"{satz}.includes('Hier bleibt «Umbau» offen')", 30)
        _tippe(tab, "Ohnenetz")
        time.sleep(3)
        assert not _hat(umbau, "Ohnenetz") and not _hat(ort / "haus", "Ohnenetz")
        tab.werte("(window.brich = () => false, 1)")
        _tippe(tab, "Wiederda")
        time.sleep(3)
    assert _hat(umbau, "Wiederda") and not _hat(ort / "haus", "Wiederda")
