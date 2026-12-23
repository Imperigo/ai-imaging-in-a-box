"""«Noch einmal laden» ist für ein gekoppeltes Gerät kein Weg an den bekannten Mappen vorbei (A1406 mit A1471).

``POST /knoten/modell-laden?weiter=<Mappe>`` (A1406) nennt eine Mappe, aber nicht unter ``ordner``. Ein Gerät
konnte damit eine fremde Mappe mit abgebrochenem Laden öffnen, und danach galten auch ihre Nachbarn als bekannt.

Nachbarn zählen nur von der Mappe vom Start und von der offenen, wenn sie am Rechner selbst geöffnet wurde (A1530).
Was ein Gerät öffnet oder lädt, bleibt die zuletzt geöffnete Mappe, gibt aber nichts daneben frei.
"""
from __future__ import annotations

import contextlib
import json
import time
import urllib.parse

import pytest
from test_a1197_z_oben import SZENE_Y_OBEN
from test_a1339_gleicher_name import _schreibe
from test_a1471_nur_mappen import (  # noqa: F401 (Vorrichtungen)
    UEBER_TAILSCALE, _dienst, _Dienst, _mappe, geraet, modul, platte, rechner)

from aiimaging.modellladen import NEUE_FASSUNG, NEUE_MAPPE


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


# ------------------------------------------------------------------ Runde 2: kein Gerät gibt Nachbarn frei

def _offen(geraet, mappe) -> bool:  # noqa: F811
    """Kommt ein Gerät an diese Mappe, auf einem der Wege: Ort, Bild, Name, Liste?"""
    ort = str(mappe)
    antworten = {
        "Bild": geraet.frage("GET", "/bild", ordner=ort, name="bild.png")[0] == 200,
        "Knoten": geraet.frage("GET", "/knoten/mappe", ordner=ort)[0] == 200,
        "Name": geraet.frage("GET", "/knoten/mappe", mappe=mappe.name)[0] == 200,
        "Paket": geraet.frage("GET", "/knoten/mappe-paket", mappe=mappe.name)[0] == 200,
        "Liste": mappe.name in [m["mappe"] for m in json.loads(geraet.frage("GET", "/knoten/mappen")[1])["mappen"]]}
    assert len(set(antworten.values())) == 1, antworten
    return antworten["Bild"]


def _oeffne(dienst, mappe=None) -> int:
    return dienst.frage("GET", "/api/projekt", **({"ordner": str(mappe)} if mappe else {}))[0]


@pytest.fixture
def beide(rechner, platte):  # noqa: F811
    """Rechner und Gerät am selben Server. ``A`` und ``B`` liegen nebeneinander an einem anderen Ort."""
    _mappe(platte / "anderswo" / "A")
    _mappe(platte / "anderswo" / "B")
    return rechner, _Dienst(rechner.modul, rechner.server, UEBER_TAILSCALE)


def test_oeffnet_ein_geraet_eine_mappe_bleiben_ihre_nachbarn_zu(beide, platte):
    rechner, geraet = beide  # noqa: F811
    a, b, haus = platte / "anderswo" / "A", platte / "anderswo" / "B", platte / "mappen" / "Haus"
    assert _oeffne(rechner, a) == 200
    assert _offen(geraet, b)                       # wie in der Anleitung: bis der Rechner die nächste öffnet
    assert _oeffne(rechner, haus) == 200
    assert not _offen(geraet, b)
    assert _oeffne(geraet, a) == 200 and _offen(geraet, a)
    assert not _offen(geraet, b)
    assert json.loads(geraet.frage("GET", "/api/projekt")[1])["ordner"] == str(a)      # sie bleibt die zuletzt geöffnete
    # Speichern, Umbenennen, noch einmal öffnen: Nichts davon gibt B frei.
    assert geraet.frage("POST", "/api/einstellungen", {"ordner": str(a), "einstellungen": {"prompt": "Abend"}})[0] == 200
    graph = {"id": "g", "name": "Graph", "knoten": [], "kanten": []}
    geraet.frage("POST", "/knoten/graph", {"graphen": [graph]})
    assert _oeffne(geraet) == 200 and _oeffne(geraet, a) == 200
    assert not _offen(geraet, b)
    # Danach eine gewohnte: A bleibt bekannt, B nicht.
    assert _oeffne(geraet, haus) == 200
    assert not _offen(geraet, b) and _oeffne(geraet, a) == 200


def test_folgt_die_seite_am_rechner_dem_geraet_gibt_sie_nichts_frei(beide, platte):
    """Die Seite am Rechner zeigt beim Start die zuletzt geöffnete Mappe und fragt sie danach mit Ort ab."""
    rechner, geraet = beide  # noqa: F811
    a, b, haus = platte / "anderswo" / "A", platte / "anderswo" / "B", platte / "mappen" / "Haus"
    _oeffne(rechner, a), _oeffne(rechner, haus), _oeffne(geraet, a)
    assert _oeffne(rechner) == 200 and _oeffne(rechner, a) == 200
    assert not _offen(geraet, b)
    _oeffne(rechner, haus), _oeffne(rechner, a)    # selbst gewechselt: Das ist wieder eine Freigabe
    assert _offen(geraet, b)


def test_schaut_ein_geraet_nur_mit_bleibt_die_freigabe_bis_es_wechselt(beide, platte):
    rechner, geraet = beide  # noqa: F811
    a, b = platte / "anderswo" / "A", platte / "anderswo" / "B"
    assert _oeffne(rechner, a) == 200 and _oeffne(geraet, a) == 200 and _offen(geraet, b)
    assert _oeffne(geraet, platte / "mappen" / "Haus") == 200
    assert not _offen(geraet, b)                   # offen ist jetzt, was das Gerät wählte (wie A1471)
    assert _oeffne(geraet, a) == 200 and not _offen(geraet, b)


def test_nach_einem_neustart_ist_nur_die_mappe_vom_start_frei(beide, modul, platte):  # noqa: F811
    rechner, geraet = beide  # noqa: F811
    a, b = platte / "anderswo" / "A", platte / "anderswo" / "B"
    _oeffne(rechner, a), _oeffne(geraet, a)
    with _dienst(modul, platte / "mappen" / "Haus", UEBER_TAILSCALE) as neu:
        assert not _offen(neu, a) and not _offen(neu, b) and _offen(neu, platte / "mappen" / "Hof")


@contextlib.contextmanager
def _ohne_start(modul):  # noqa: F811
    with _dienst(modul, None, {}) as rechner:  # noqa: F811
        yield rechner, _Dienst(modul, rechner.server, UEBER_TAILSCALE)


def test_auch_ohne_mappe_beim_start(modul, platte):  # noqa: F811
    a, b, haus = _mappe(platte / "anderswo" / "A"), _mappe(platte / "anderswo" / "B"), platte / "mappen" / "Haus"
    with _ohne_start(modul) as (rechner, geraet):  # noqa: F811
        _oeffne(rechner, a), _oeffne(rechner, haus)
        assert _offen(geraet, platte / "mappen" / "Hof") and not _offen(geraet, b)
        _oeffne(geraet, a)
        assert _offen(geraet, a) and not _offen(geraet, b)


def test_was_am_rechner_fertig_laedt_zaehlt_wie_am_rechner_geoeffnet(beide, platte):
    """Die Knotenansicht am Rechner lädt, ohne die Mappe danach noch einmal zu öffnen."""
    rechner, geraet = beide  # noqa: F811
    neu = _angefangen(platte / "privat" / "Angefangen")
    _oeffne(rechner, platte / "anderswo" / "A")
    assert _weiter(rechner, neu)[0] == 202 and _fertig(rechner)["stand"] == "geladen"
    assert not _offen(geraet, platte / "anderswo" / "B")          # A ist nicht mehr die letzte
    assert _oeffne(rechner, platte / "mappen" / "Haus") == 200
    assert geraet.frage("GET", "/knoten/mappe", ordner=str(neu))[0] == 200


def _schicke(dienst, platte, **felder) -> int:
    """Eine neue Datei laden, dazu ``mappe`` oder ``ort`` wie die Knotenansicht."""
    datei, rand = platte / "scheune.glb", "grenze"
    _schreibe(datei, SZENE_Y_OBEN)
    teile = "".join(f'--{rand}\r\nContent-Disposition: form-data; name="{n}"\r\n\r\n{w}\r\n' for n, w in felder.items())
    rumpf = ((teile + f'--{rand}\r\nContent-Disposition: form-data; name="datei"; filename="scheune.glb"\r\n\r\n').encode()
             + datei.read_bytes() + f"\r\n--{rand}--\r\n".encode())
    return _roh(dienst, "/knoten/modell-laden", rumpf, {"Content-Type": f"multipart/form-data; boundary={rand}"})


def _rueckfrage(dienst) -> dict:
    _fertig(dienst)
    return json.loads(dienst.frage("GET", "/knoten/modell-laden")[1]).get("rueckfrage") or {}


def _antworte(dienst, antwort: str) -> dict:
    kennung = _rueckfrage(dienst)["kennung"]
    assert dienst.frage("POST", f"/knoten/modell-laden?kennung={kennung}&antwort={antwort}")[0] == 202
    return _fertig(dienst)


@pytest.mark.parametrize("zuletzt_am_rechner", ["mappen/Haus", "anderswo/A"])
def test_laedt_ein_geraet_eine_datei_kommt_nur_die_neue_mappe_dazu(beide, platte, zuletzt_am_rechner):
    rechner, geraet = beide  # noqa: F811
    _oeffne(rechner, platte / "anderswo" / "A"), _oeffne(rechner, platte / zuletzt_am_rechner)
    _oeffne(geraet, platte / "anderswo" / "A")
    vorher = _offen(geraet, platte / "anderswo" / "B")
    assert _schicke(geraet, platte) == 202
    assert _antworte(geraet, NEUE_MAPPE)["stand"] == "geladen"
    neu = platte / "mappen" / "scheune"
    assert geraet.frage("GET", "/knoten/mappe", ordner=str(neu))[0] == 200
    assert vorher == (zuletzt_am_rechner == "anderswo/A") and not _offen(geraet, platte / "anderswo" / "B")


def test_ersetzt_ein_geraet_das_modell_bleiben_die_nachbarn_zu(beide, platte):
    rechner, geraet = beide  # noqa: F811
    a, b = platte / "anderswo" / "A", platte / "anderswo" / "B"
    _oeffne(rechner, a), _oeffne(rechner, platte / "mappen" / "Haus"), _oeffne(geraet, a)
    assert _schicke(geraet, platte) == 202
    assert _antworte(geraet, NEUE_FASSUNG)["mappe"] == "A"
    assert _offen(geraet, a) and not _offen(geraet, b)


def test_beim_laden_nennt_ein_geraet_keinen_nachbarn_beim_namen(beide, platte):
    """Die Ansicht nennt beim Laden ihre Mappe (A1423). Gefunden wird nur, was für ein Gerät offen ist."""
    rechner, geraet = beide  # noqa: F811
    a, b, haus = platte / "anderswo" / "A", platte / "anderswo" / "B", platte / "mappen" / "Haus"
    _oeffne(rechner, a), _oeffne(rechner, haus), _oeffne(geraet, a)
    vorher = (b / "projekt.json").read_bytes()
    assert _schicke(geraet, platte, mappe="B") == 202
    assert _rueckfrage(geraet)["mappe"] == "A"     # wie ohne Angabe: die offene
    assert _antworte(geraet, NEUE_MAPPE)["stand"] == "geladen"
    assert (b / "projekt.json").read_bytes() == vorher and not _offen(geraet, b)
    # Am Rechner geöffnet, wird der Nachbar gefunden wie bisher.
    _oeffne(rechner, a)
    assert _schicke(geraet, platte, mappe="B") == 202 and _rueckfrage(geraet)["mappe"] == "B"


def test_ein_frueher_bekommener_ort_gilt_nur_solange_die_mappe_offen_ist(beide, platte):
    """``ort`` ist das Kennzeichen, das die Knotenansicht mit ihrer Mappe bekam (A1423)."""
    rechner, geraet = beide  # noqa: F811
    a, b, haus = platte / "anderswo" / "A", platte / "anderswo" / "B", platte / "mappen" / "Haus"
    _oeffne(rechner, a)
    ort = json.loads(geraet.frage("GET", "/knoten/mappe", ordner=str(b))[1])["ort"]
    assert _schicke(geraet, platte, ort=ort) == 202 and _rueckfrage(geraet)["mappe"] == "B"
    geraet.frage("POST", f"/knoten/modell-laden?kennung={_rueckfrage(geraet)['kennung']}&antwort=nichts")
    _oeffne(rechner, haus)
    assert not _offen(geraet, b)
    assert _schicke(geraet, platte, ort=ort) == 404 and not _rueckfrage(geraet)
    assert not (platte / "mappen" / "scheune").exists() and not _offen(geraet, b)
    assert _schicke(rechner, platte, ort=ort) == 202 and _rueckfrage(rechner)["mappe"] == "B"


@pytest.mark.parametrize("antwort", [NEUE_FASSUNG, NEUE_MAPPE])
def test_auch_eine_alte_rueckfrage_oeffnet_keinen_nachbarn(beide, platte, antwort):
    """Gefragt, solange B offen war, geantwortet, als sie wieder zu war."""
    rechner, geraet = beide  # noqa: F811
    a, b = platte / "anderswo" / "A", platte / "anderswo" / "B"
    _oeffne(rechner, a)
    assert _schicke(geraet, platte, mappe="B") == 202
    weg = f"/knoten/modell-laden?kennung={_rueckfrage(geraet)['kennung']}&antwort={antwort}"
    _oeffne(rechner, platte / "mappen" / "Haus")
    assert geraet.frage("POST", weg)[0] == 404 and not _offen(geraet, b)
    assert not (b / "quelle").exists() and not (platte / "mappen" / "scheune").exists()
    assert rechner.frage("POST", weg)[0] == 202    # die Frage steht noch, am Rechner gilt die Antwort
    assert _fertig(rechner)["stand"] == "geladen"


def _roh(dienst, weg, rumpf: bytes, koepfe) -> int:
    import base64
    import http.client

    from test_a1471_nur_mappen import KENNWORT
    wer = base64.b64encode(f"{dienst.modul.BENUTZER}:{KENNWORT}".encode()).decode()
    leitung = http.client.HTTPConnection("127.0.0.1", dienst.server.server_address[1], timeout=10)
    with contextlib.closing(leitung):
        leitung.request("POST", weg, rumpf, {"Authorization": f"Basic {wer}", **dienst.koepfe, **koepfe})
        return leitung.getresponse().status
