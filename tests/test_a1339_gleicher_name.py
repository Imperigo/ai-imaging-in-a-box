"""A1339 «Gleicher Name, neue Mappe»: ein anderes Modell mit gleichem Dateinamen ersetzt nichts
ungefragt, und jedes Bild sagt, zu welcher Fassung des Modells es gehört.

Funde F2 und F3 der Suche als frischer Nutzer: Eine ``Modell.ifc`` aus einem fremden Projekt wurde
still zur «Neuen Fassung 2», die Quelldatei der ersten war gelöscht, und das alte Bild stand mit
grünem «GEPRÜFT» unter dem neuen Haus.

Gefahren gegen den echten ``server.py``, geladen wie aus der Knotenansicht (Formular an
``/knoten/modell-laden``), die Seite in Chromium ohne Kopf. Synthetische Geometrie (Regel 3).
"""
from __future__ import annotations

import errno
import json
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from contextlib import contextmanager

import pytest

from aiimaging import modellladen, projekt
from conftest import _mini_png
from test_a0851_klick_zum_bild import _Flaeche, _Offen, server_modul  # noqa: F401
from test_a1197_z_oben import SZENE_Y_OBEN, _schreibe
from test_a1285_bericht_knopf import _chromium

FENSTER = ((1024, 640), (1440, 900))
NAME = "Modell.glb"
MAC = {"X-Mappe-Am-Mac": "Haus%20am%20Mac", "X-Mappe-Heim": "Modell"}


@pytest.fixture(scope="module")
def browser():
    with _chromium() as b:
        yield b


def _ruf(adresse, weg, daten=None, koepfe=None) -> tuple[int, dict]:
    try:
        with urllib.request.urlopen(urllib.request.Request(
                adresse + weg, data=daten, headers=koepfe or {}), timeout=60) as a:
            return a.status, json.loads(a.read())
    except urllib.error.HTTPError as fehler:
        return fehler.code, json.loads(fehler.read())


def _stand(adresse) -> dict:
    ende = time.monotonic() + 60
    while time.monotonic() < ende:
        sicht = _ruf(adresse, "knoten/modell-laden")[1]
        if sicht["laden"]["stand"] != "laeuft":
            return sicht
        time.sleep(0.02)
    raise AssertionError("das Laden endet nicht")


def _sende(adresse, inhalt: bytes, name=NAME, koepfe=None) -> tuple[int, dict]:
    """Die Datei schicken wie die Knotenansicht: als Formular."""
    g = "----visbox-probe"
    rumpf = (f"--{g}\r\nContent-Disposition: form-data; name=\"datei\"; filename=\"{name}\"\r\n"
             "Content-Type: application/octet-stream\r\n\r\n").encode() + inhalt \
        + f"\r\n--{g}--\r\n".encode()
    return _ruf(adresse, "knoten/modell-laden", rumpf,
                {"Content-Type": f"multipart/form-data; boundary={g}", **(koepfe or {})})


def _lade(adresse, inhalt: bytes, name=NAME, koepfe=None) -> dict:
    """Schicken und nachfragen, bis es nicht mehr läuft."""
    code, d = _sende(adresse, inhalt, name, koepfe)
    assert code == 202, d
    return _stand(adresse)["laden"]


def _frage(adresse) -> dict | None:
    return _ruf(adresse, "knoten/modell-laden")[1]["rueckfrage"]


def _fassung(mappe) -> int:
    return projekt.modellfassung(projekt.oeffne(mappe)["projekt"])


def _ersetze(adresse, inhalt, **mehr) -> dict:
    """Laden und auf die Frage «Neue Fassung» antworten."""
    assert _lade(adresse, inhalt, **mehr)["stand"] == "fehler"
    assert _antworte(adresse, "neue_fassung")[0] == 202
    return _stand(adresse)["laden"]


def _lade_daneben(adresse, inhalt, name) -> dict:
    """Eine Datei laden, die anders heisst als die offene Mappe: Seit A1423 wird zuerst gefragt."""
    frage = _lade(adresse, inhalt, name)
    assert frage["stand"] == "fehler" and _frage(adresse)["art"] == "andere_mappe", frage
    assert _antworte(adresse, "neue_mappe")[0] == 202
    return _stand(adresse)["laden"]


def _antworte(adresse, antwort, kennung=None) -> tuple[int, dict]:
    kennung = kennung or _frage(adresse)["kennung"]
    code, d = _ruf(adresse, f"knoten/modell-laden?kennung={kennung}&antwort={antwort}", b"")
    if code == 202:
        _stand(adresse)
    return code, d


@pytest.fixture
def haeuser(tmp_path):
    """Die Dateien zweier Projekte, beide «Modell.glb»."""
    return (_schreibe(tmp_path / "see.glb", SZENE_Y_OBEN).read_bytes(),
            _schreibe(tmp_path / "buero.glb", SZENE_Y_OBEN[:1]).read_bytes())


@pytest.fixture
def lage(server_modul, tmp_path, haeuser):
    """Ein Server, das Seehaus geladen, mit Prompt, Standpunkt und einem bestandenen Bild."""
    ort = tmp_path / "mappen"
    ort.mkdir()
    with _Flaeche(server_modul, ort / "Start") as adresse:
        assert _lade(adresse, haeuser[0])["stand"] == "geladen"
        mappe = ort / "Modell"
        p = projekt.oeffne(mappe)["projekt"]
        p["einstellungen"].update(prompt="Seehaus", auge=[1.0, 2.0, 1.6], blick_auf=[5.0, 5.0, 4.0],
                                  up_axis="Y")
        (mappe / "bild_001.png").write_bytes(_mini_png(960, 540))
        projekt.vermerke_bild(p, bild="bild_001.png", schicht="ai-imaging-layer", urteil=True,
                              score=0.95, schwelle=0.8)
        projekt.speichere(p, mappe)
        yield adresse, mappe, ort


def _abzug(ort) -> dict:
    return {str(d.relative_to(ort)): d.read_bytes() for d in sorted(ort.rglob("*")) if d.is_file()}


# ---------------------------------------------------------------------------- Satz 1

def test_gleicher_name_anderer_inhalt_wird_gefragt_und_nichts_aendert_sich(lage, haeuser):
    adresse, _, ort = lage
    vorher = _abzug(ort)
    laden = _lade(adresse, haeuser[1])
    assert _abzug(ort) == vorher, "ohne Antwort bleibt alles, wie es war"
    # «fehler» ist der Stand, den auch eine ältere Knotenansicht oder Mac-App mit Satz zeigt.
    assert laden["stand"] == "fehler" and laden["mappe"] is None and not laden["ersetzt"]
    satz = laden["satz"]
    assert "«Modell»" in satz and "«Modell.glb»" in satz and str(ort) not in satz
    assert "noch einmal" not in satz, "noch einmal laden ist keine Antwort"
    # Eine ältere Knotenansicht zeigt vier Zeilen zu etwa 30 Zeichen. Der Weg steht vorn.
    assert satz.startswith("Nichts geändert. Entscheide auf der Web-Seite der Visbox"), satz


def test_wiederholtes_laden_ist_nie_ein_ja(lage, haeuser):
    """Die Frage kam nie an, weil die Verbindung nach dem Senden abbrach: Gelesen wird hier nichts,
    die Datei kommt einfach wieder. Es bleibt dieselbe Frage mit derselben Kennung."""
    adresse, mappe, ort = lage
    vorher = _abzug(ort)
    kennungen = set()
    for _ in range(3):
        assert _sende(adresse, haeuser[1])[0] == 202
        assert _stand(adresse)["laden"]["stand"] == "fehler"
        kennungen.add(_frage(adresse)["kennung"])
    assert _abzug(ort) == vorher and len(kennungen) == 1


def test_die_verbindung_bricht_nach_dem_senden_ab(lage, haeuser):
    adresse, mappe, ort = lage
    vorher = _abzug(ort)
    ziel = urllib.parse.urlparse(adresse)
    g = "----visbox-probe"
    rumpf = (f"--{g}\r\nContent-Disposition: form-data; name=\"datei\"; filename=\"{NAME}\"\r\n"
             "Content-Type: application/octet-stream\r\n\r\n").encode() + haeuser[1] \
        + f"\r\n--{g}--\r\n".encode()
    for _ in range(2):
        with socket.create_connection((ziel.hostname, ziel.port), timeout=20) as s:
            s.sendall((f"POST /knoten/modell-laden HTTP/1.1\r\nHost: {ziel.netloc}\r\n"
                       f"Content-Type: multipart/form-data; boundary={g}\r\n"
                       f"Content-Length: {len(rumpf)}\r\n\r\n").encode() + rumpf)
        ende = time.monotonic() + 20
        while _frage(adresse) is None and time.monotonic() < ende:
            time.sleep(0.05)
        assert _stand(adresse)["laden"]["stand"] == "fehler"
    assert _frage(adresse) and _abzug(ort) == vorher


def test_dieselbe_anfrage_doppelt_kurz_nacheinander(lage, haeuser):
    adresse, mappe, ort = lage
    vorher = _abzug(ort)
    codes = []
    faeden = [threading.Thread(target=lambda: codes.append(_sende(adresse, haeuser[1])[0]))
              for _ in range(4)]
    for f in faeden:
        f.start()
    for f in faeden:
        f.join(60)
    _stand(adresse)
    assert len(codes) == 4 and set(codes) <= {202, 409}, codes
    assert _abzug(ort) == vorher and _frage(adresse)["fassung"] == 2


def test_ein_anderes_geraet_wird_selbst_gefragt(lage, haeuser):
    """Die Frage ging an die Mappe am Mac. Lädt danach jemand am Heim-PC dieselbe Datei, war das
    keine Antwort, und umgekehrt."""
    adresse, mappe, ort = lage
    assert _lade_daneben(adresse, haeuser[0], "Anderes.glb")["stand"] == "geladen"   # eine andere offen
    vorher = _abzug(ort)
    for koepfe in (MAC, None, MAC):
        assert _lade(adresse, haeuser[1], koepfe=koepfe)["stand"] == "fehler"
        assert _frage(adresse)["am_mac"] == ("Haus am Mac" if koepfe else None)
        assert _abzug(ort) == vorher


def test_eine_zweite_antwort_auf_dieselbe_frage_tut_nichts(lage, haeuser):
    adresse, mappe, _ = lage
    _lade(adresse, haeuser[1])
    kennung = _frage(adresse)["kennung"]
    assert _antworte(adresse, "neue_fassung", kennung)[0] == 202
    assert _antworte(adresse, "neue_fassung", kennung)[0] == 409
    assert _fassung(mappe) == 2


def test_eine_dritte_datei_bekommt_ihre_eigene_frage(lage, haeuser):
    adresse, mappe, _ = lage
    _lade(adresse, haeuser[1])
    erste = _frage(adresse)["kennung"]
    assert _lade(adresse, haeuser[1] + b"\0\0\0\0")["stand"] == "fehler"
    assert _frage(adresse)["kennung"] != erste
    assert _antworte(adresse, "neue_fassung", erste)[0] == 409, "sie galt einer anderen Datei"
    assert _fassung(mappe) == 1


@pytest.mark.parametrize("antwort", ["neue_fassung", "neue_mappe", "nichts"])
def test_die_antwort_auf_der_seite(lage, haeuser, antwort):
    adresse, mappe, ort = lage
    vorher = _abzug(mappe)
    _lade(adresse, haeuser[1])
    code, _ = _antworte(adresse, antwort)
    assert code == (200 if antwort == "nichts" else 202)
    fassung = projekt.modellfassung(projekt.oeffne(mappe)["projekt"])
    if antwort == "neue_fassung":
        assert fassung == 2 and not (ort / "Modell-2").exists()
    else:
        assert _abzug(mappe) == vorher
        assert (ort / "Modell-2").exists() == (antwort == "neue_mappe")
    if antwort == "neue_mappe":
        neu = projekt.oeffne(ort / "Modell-2")["projekt"]
        assert not neu["einstellungen"].get("prompt") and not neu["bilder"]
        # Dieselbe Datei gehört ab jetzt dorthin, ohne neue Frage.
        assert _lade(adresse, haeuser[1])["mappe"] == "Modell-2"
        assert _abzug(mappe) == vorher


def test_eine_antwort_gilt_nur_der_frage_die_dastand(lage, haeuser):
    adresse, mappe, _ = lage
    _lade(adresse, haeuser[1])
    assert _antworte(adresse, "neue_fassung", "veraltet")[0] == 409
    assert _antworte(adresse, "vielleicht")[0] == 400
    kennung = _ruf(adresse, "knoten/modell-laden")[1]["rueckfrage"]["kennung"]
    p = projekt.oeffne(mappe)["projekt"]
    projekt.neue_fassung(p, mappe, mappe / p["modell"]["pfad"])       # inzwischen weitergearbeitet
    projekt.speichere(p, mappe)
    code, d = _antworte(adresse, "neue_fassung", kennung)
    assert code == 409 and "seither geändert" in d["fehler"]


def test_von_zwei_gleichnamigen_ist_die_offene_gemeint(lage, haeuser):
    adresse, mappe, ort = lage
    _lade(adresse, haeuser[1])
    _antworte(adresse, "neue_mappe")
    assert "«Modell-2»" in _lade(adresse, haeuser[1] + b"\0\0\0\0")["satz"]
    _ruf(adresse, "api/projekt?ordner=" + urllib.request.quote(str(mappe)))
    assert "«Modell»" in _lade(adresse, haeuser[1] + b"\0\0\0\0\0\0\0\0")["satz"]


@pytest.mark.parametrize("groesse", FENSTER, ids=["1024x640", "1440x900"])
def test_die_offene_seite_zeigt_die_knoepfe_sobald_die_frage_kommt(browser, server_modul, lage,
                                                                   haeuser, groesse, monkeypatch):
    """Zusammen mit A1383: Die Seite zeigt den Stand des Ladens. Der Satz «Entscheide auf der
    Web-Seite» darf dort nicht ohne die Knöpfe stehen, und nach der Antwort gar nicht mehr."""
    adresse, mappe, _ = lage
    echt = server_modul.modellladen.lade

    def dauert(*a, **k):
        time.sleep(3)               # länger als der Takt der Seite: Sie sieht das Laden laufen
        return echt(*a, **k)

    monkeypatch.setattr(server_modul.modellladen, "lade", dauert)
    with _Offen(browser, adresse, *groesse) as tab:
        assert _lade(adresse, haeuser[1])["stand"] == "fehler"
        tab.werte("ladenNachsehen()")
        assert tab.werte("ladeKennung !== null"), "die Seite hat das Laden nicht gesehen"
        tab.warte_auf("document.querySelectorAll('#modellfrage button').length === 3", frist=8)
        assert "Entscheide auf der Web-Seite" not in tab.werte("document.body.innerText")
        tab.klicke('#modellfrage button[data-antwort="nichts"]')
        tab.warte_auf("document.getElementById('modellfrage').hidden")
        tab.werte("ladenNachsehen()")
        assert "Entscheide auf der Web-Seite" not in tab.werte("document.body.innerText")
        assert tab.werte("document.getElementById('modellfrage').hidden")
    assert _fassung(mappe) == 1


# ---------------------------------------------------------------------------- Satz 2

def test_gleicher_inhalt_wie_heute_ohne_frage(lage, haeuser):
    adresse, mappe, _ = lage
    laden = _lade(adresse, haeuser[0])
    assert laden["stand"] == "geladen" and laden["ersetzt"] and laden["fassung"] == 2
    assert [d.name for d in (mappe / "quelle").iterdir()] == ["f2"], "nicht zweimal dieselbe Datei"


def test_eine_grosse_datei_wird_ganz_verglichen(tmp_path, monkeypatch):
    """Der Abdruck einer grossen Datei kennt nur Anfang und Ende. Eine Änderung in der Mitte
    bei gleicher Länge darf nicht als «dieselbe Datei» durchgehen."""
    monkeypatch.setattr(projekt.fingerabdruck, "__kwdefaults__",
                        {**projekt.fingerabdruck.__kwdefaults__, "voll_bis_byte": 10,
                         "fenster_byte": 4})
    alt, neu = b"glTF" + b"a" * 40 + b"ende", b"glTF" + b"b" * 40 + b"ende"
    (tmp_path / "quelle").mkdir()
    (tmp_path / "quelle" / NAME).write_bytes(alt)
    projekt.speichere(projekt.neu(tmp_path, tmp_path / "quelle" / NAME), tmp_path)
    assert modellladen._abdruck(alt)["summe"] == modellladen._abdruck(neu)["summe"], "Vorlage"
    assert modellladen._gleicher_inhalt(tmp_path, alt, modellladen._abdruck(alt))
    assert not modellladen._gleicher_inhalt(tmp_path, neu, modellladen._abdruck(neu))


# ---------------------------------------------------------------------------- Satz 3

def test_die_quelldatei_der_alten_fassung_bleibt(lage, haeuser):
    adresse, mappe, _ = lage
    _ersetze(adresse, haeuser[1])
    assert (mappe / "quelle" / "f1" / NAME).read_bytes() == haeuser[0]
    assert (mappe / "quelle" / "f2" / NAME).read_bytes() == haeuser[1]


# ---------------------------------------------------------------------------- Satz 4

_KARTEN = """[...document.querySelectorAll('#bilder .bild')].map((k) => ({
  text: k.innerText, gruen: k.querySelectorAll('.bestanden').length,
  auflage: k.querySelector('.auflage').innerText}))"""


def test_dieselbe_datei_noch_einmal_laesst_das_urteil_gelten(browser, lage, haeuser):
    """Befund a der Gegenlesung: Das Modell ist dasselbe, also gilt auch die Prüfung. Über zwei
    gleiche Fassungen hinweg, und nicht mehr, sobald ein anderes Haus kommt."""
    adresse, mappe, _ = lage
    for fassung in (2, 3):
        assert _lade(adresse, haeuser[0])["fassung"] == fassung
    with _Offen(browser, adresse) as tab:
        (karte,) = tab.werte(_KARTEN)
        assert "GROB GEPRÜFT" in karte["auflage"] and karte["gruen"], karte
        assert "Die geladene Fassung 3 ist dieselbe Datei" in karte["text"]
        assert "von damals" not in karte["text"]
    _ersetze(adresse, haeuser[1])
    with _Offen(browser, adresse) as tab:
        (karte,) = tab.werte(_KARTEN)
        assert "GEHÖRT ZU FASSUNG 1" in karte["auflage"] and not karte["gruen"], karte


def test_fehlt_das_bild_einer_frueheren_fassung_steht_kein_urteil_da(browser, lage, haeuser):
    """Zusammen mit A1361: Ohne Bild gilt kein Urteil, auch keines «von damals»."""
    adresse, mappe, _ = lage
    _ersetze(adresse, haeuser[1])
    (mappe / "bild_001.png").unlink()
    with _Offen(browser, adresse) as tab:
        (karte,) = tab.werte(_KARTEN)
    assert "BILD FEHLT" in karte["auflage"] and "Gehört zu Fassung 1" in karte["text"], karte
    assert "Urteil" not in karte["text"] and "GEPRÜFT" not in karte["text"], karte
    assert not karte["gruen"], karte


@pytest.mark.parametrize("groesse", FENSTER, ids=["1024x640", "1440x900"])
def test_das_alte_bild_steht_nicht_als_urteil_unter_dem_neuen_modell(
        browser, lage, haeuser, groesse):
    adresse, mappe, _ = lage
    with _Offen(browser, adresse, *groesse) as tab:
        (karte,) = tab.werte(_KARTEN)
        assert "GROB GEPRÜFT" in karte["auflage"] and karte["gruen"], karte
        assert "Gehört zu Fassung 1" in karte["text"]
    _ersetze(adresse, haeuser[1])
    p = projekt.oeffne(mappe)["projekt"]
    (mappe / "bild_002.png").write_bytes(_mini_png(960, 540))
    projekt.vermerke_bild(p, bild="bild_002.png", schicht="ai-imaging-layer", urteil=True,
                          score=0.91, schwelle=0.8)
    projekt.speichere(p, mappe)
    with _Offen(browser, adresse, *groesse) as tab:
        alt, neu = tab.werte(_KARTEN)
        assert "GEPRÜFT" not in alt["text"] and not alt["gruen"], alt
        assert "GEHÖRT ZU FASSUNG 1" in alt["auflage"] and "0.95" in alt["auflage"]
        assert "Geladen ist Fassung 2" in alt["auflage"]
        assert "Für Fassung 1: Grobprüfung bestanden." in alt["auflage"]
        # A1593: Der Rat zum Vergleich gilt dem geladenen Modell, und das ist hier ein anderes.
        assert "mit deinem Modell" not in alt["auflage"] and "mit deinem Modell" in neu["auflage"]
        assert "GROB GEPRÜFT" in neu["auflage"] and neu["gruen"]
        assert "Gehört zu Fassung 2 des Modells, sie ist geladen." in neu["text"]
        assert tab.werte("document.documentElement.scrollWidth - window.innerWidth") <= 0


def test_ein_bild_das_nach_dem_wechsel_neu_gerechnet_wurde_gehoert_zum_neuen(server_modul):
    p = {"modell": {"fassung": 2},
         "modell_fassungen": [{"fassung": 1, "bilder_bis_dahin": 2,
                               "ersetzt": "2026-12-22T10:00:00Z"}],
         "bilder": [{"bild": "a.png", "zuletzt_vermerkt": "2026-12-22T11:00:00Z"},
                    {"bild": "b.png", "zuletzt_vermerkt": "2026-12-22T09:00:00Z"},
                    {"bild": "c.png"}]}
    assert [server_modul._fassung_des_bildes(p, i) for i in range(3)] == [2, 1, 2]


# ---------------------------------------------------------------------------- Satz 5 und die Seite

@pytest.mark.parametrize("antwort", ["neue_fassung", "neue_mappe"])
def test_eine_frage_vom_mac(lage, haeuser, antwort):
    """Beantwortet wird sie am Mac oder auf der Web-Seite. Eine neue Mappe darf nicht in die offene
    am Mac: Der Stand nennt den Mac dann nicht, also holt er sie nicht ab."""
    adresse, mappe, ort = lage
    assert _lade_daneben(adresse, haeuser[0], "Anderes.glb")["stand"] == "geladen"   # eine andere offen
    laden = _lade(adresse, haeuser[1], koepfe=MAC)
    assert laden["stand"] == "fehler" and laden["frage"] == _frage(adresse)["kennung"]
    assert _antworte(adresse, antwort)[0] == 202
    laden = _stand(adresse)["laden"]
    assert laden["stand"] == "geladen" and laden["zuletzt_geoeffnet"] is False
    if antwort == "neue_fassung":
        assert (laden["mappe"], laden["fassung"], laden["am_mac"]) == ("Modell", 2, "Haus am Mac")
    else:
        assert laden["mappe"] == "Modell-2" and laden["nur_am_heim_pc"] is True
        assert "am_mac" not in laden and _fassung(mappe) == 1
    assert _ruf(adresse, "knoten/mappe")[1]["mappe"] == "Anderes", "die offene Mappe bleibt"


def test_vom_mac_nie_in_die_mappe_die_am_heim_pc_offen_ist(lage, haeuser):
    adresse, mappe, _ = lage
    _lade_daneben(adresse, haeuser[0], "Anderes.glb")
    _lade(adresse, haeuser[1], koepfe=MAC)
    kennung = _frage(adresse)["kennung"]
    _ruf(adresse, "api/projekt?ordner=" + urllib.request.quote(str(mappe)))
    code, d = _antworte(adresse, "neue_fassung", kennung)
    assert code == 409 and "am Heim-PC offen" in d["fehler"] and _fassung(mappe) == 1


@pytest.mark.parametrize("stelle", ["abdruck", "frage", "ablegen"])
def test_volle_platte_ohne_pfad_und_ohne_programmtext(
        lage, haeuser, server_modul, monkeypatch, stelle):
    adresse, mappe, ort = lage
    vorher = _abzug(ort)

    def voll(*_a, **_k):
        raise OSError(errno.ENOSPC, "No space left on device", str(ort / "Modell" / "x"))
    if stelle == "abdruck":
        monkeypatch.setattr(modellladen, "_abdruck", voll)
    elif stelle == "frage":
        monkeypatch.setattr(server_modul.tempfile, "TemporaryDirectory", voll)
        monkeypatch.setattr(modellladen, "_abdruck", lambda _i: {"art": "voll", "summe": "x"})
    else:
        monkeypatch.setattr(modellladen.arbeitsgang, "lege_an", voll)
    satz = (_lade_daneben(adresse, haeuser[1], "Neu.glb") if stelle == "ablegen"
            else _lade(adresse, haeuser[1], NAME))["satz"]
    assert "kein Speicherplatz" in satz and "No space" not in satz and str(ort) not in satz, satz
    assert _abzug(ort) == vorher


@pytest.mark.parametrize("groesse", FENSTER, ids=["1024x640", "1440x900"])
@pytest.mark.parametrize("antwort,danach", [("neue_fassung", "Modell"), ("neue_mappe", "Modell-2")])
def test_die_frage_steht_auf_der_seite_und_ein_klick_beantwortet_sie(
        browser, lage, haeuser, antwort, danach, groesse):
    adresse, _, _ = lage
    with _Offen(browser, adresse, *groesse) as tab:
        assert tab.werte("document.getElementById('modellfrage').hidden")
        _lade(adresse, haeuser[1])
        tab.werte("window.dispatchEvent(new Event('focus'))")
        tab.warte_auf("!document.getElementById('modellfrage').hidden")
        text = tab.werte("document.getElementById('modellfrage').innerText")
        assert "«Modell.glb»" in text and "«Modell-2»" in text and "Noch ist nichts geändert" in text
        unten = tab.werte("document.getElementById('modellfrage').getBoundingClientRect().bottom")
        assert unten <= groesse[1], "die Frage liegt nicht ganz im Fenster"
        tab.klicke(f"#modellfrage button[data-antwort={antwort}]")
        tab.warte_auf("document.getElementById('modellfrage').hidden", 30)
        tab.warte_auf(f"/{danach}$/.test(document.getElementById('ordner').value)")
        tab.warte_auf("/Mappe «/.test(document.getElementById('stand').textContent)")


# ---------------------------------------------------------------------------- Satz 7: der Modell-Knoten

_KNOTENFRAGE = """(() => { const f = document.querySelector('[data-testid=modell-frage]');
  if (!f) return null;
  const hell = (farbe) => { const c = document.createElement('canvas').getContext('2d');
    c.fillStyle = farbe; c.fillRect(0, 0, 1, 1);
    const [r, g, b] = [...c.getImageData(0, 0, 1, 1).data].map((v) => { v /= 255;
      return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; });
    return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
  const grund = (e) => { for (; e; e = e.parentElement) { const g = getComputedStyle(e).backgroundColor;
      if (!/, 0\\)$|transparent/.test(g)) return g; } return 'white'; };
  const kontrast = (e) => { const a = hell(getComputedStyle(e).color), b = hell(grund(e));
    return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05); };
  const teile = [...f.querySelectorAll('p, [data-testid^=modell-antwort]')];
  return {text: f.innerText,
    knoepfe: [...f.querySelectorAll('[data-testid^=modell-antwort]')].map((b) => b.textContent),
    schrift: Math.min(...teile.map((e) => parseFloat(getComputedStyle(e).fontSize) *
      e.getBoundingClientRect().height / e.offsetHeight)),
    kontrast: Math.min(...teile.map(kontrast)),
    frei: teile.every((e) => { const k = e.getBoundingClientRect();
      return k.top >= 0 && k.left >= 0 && k.bottom <= innerHeight && k.right <= innerWidth &&
        e.scrollWidth <= e.clientWidth + 1 &&
        e.contains(document.elementFromPoint(k.x + k.width / 2, k.y + k.height / 2)); })}; })()"""


@contextmanager
def _knotenansicht(browser, adresse, groesse):
    tab, kennung = browser.neuer_tab()
    try:
        tab.fenster(*groesse)
        tab.gehe(adresse + "knoten/")
        yield tab
    finally:
        browser.schliesse_tab(tab, kennung)


def _waehle_datei(tab, pfad) -> None:
    """Die Datei so wählen, wie der Dateiwähler sie dem Knoten gibt."""
    tab.warte_auf("!!document.querySelector('[data-testid=modell-datei-waehler]')", 30)
    e = tab.rufe("Runtime.evaluate",
                 expression="document.querySelector('[data-testid=modell-datei-waehler]')")
    tab.rufe("DOM.setFileInputFiles", files=[str(pfad)], objectId=e["result"]["objectId"])


@pytest.mark.parametrize("groesse", FENSTER, ids=["1024x640", "1440x900"])
@pytest.mark.parametrize("antwort", ["neue_fassung", "neue_mappe", "nichts"])
def test_der_modell_knoten_zeigt_die_frage_ganz_und_ein_klick_beantwortet_sie(
        browser, lage, haeuser, tmp_path, antwort, groesse):
    adresse, mappe, ort = lage
    datei = tmp_path / "neu" / NAME
    datei.parent.mkdir()
    datei.write_bytes(haeuser[1])
    vorher = _abzug(ort)
    with _knotenansicht(browser, adresse, groesse) as tab:
        if antwort != "nichts":     # sonst fällt die Wahl vielleicht, bevor die Mappe da ist
            tab.warte_auf("!!document.querySelector('[data-testid=modell-mappe]')", 30)
        for _ in range(2):          # dieselbe Datei noch einmal ist keine Antwort
            _waehle_datei(tab, datei)
            tab.warte_auf("!!document.querySelector('[data-testid=modell-frage]')", 30)
            assert _quellen(ort) == _quellen_aus(vorher) and _fassung(mappe) == 1
            tab.warte_auf("!!document.querySelector('[data-testid=modell-datei-waehler]')")
        lage_ = tab.werte(_KNOTENFRAGE)
        assert "«Modell.glb»" in lage_["text"] and "Noch ist nichts geändert" in lage_["text"]
        assert lage_["knoepfe"] == ["Neue Fassung 2 von «Modell»", "Neue Mappe «Modell-2»", "Nichts ändern"]
        # LESBAR heisst gemessen am Bildschirm: Die Knotenansicht öffnet mit Zoom 0.37.
        assert lage_["frei"] and lage_["schrift"] >= 12 and lage_["kontrast"] >= 4.5, lage_
        tab.klicke(f"[data-testid=modell-antwort-{antwort}]")
        tab.warte_auf("!!document.querySelector('[data-testid=modell-mappe]')", 30)
        zeile = tab.werte("document.querySelector('[data-testid=modell-mappe]').textContent")
    assert _frage(adresse) is None
    assert _fassung(mappe) == (2 if antwort == "neue_fassung" else 1)
    assert (ort / "Modell-2").exists() == (antwort == "neue_mappe")
    assert ("Fassung 2" in zeile) == (antwort == "neue_fassung")
    assert ("Modell-2" in zeile) == (antwort == "neue_mappe"), zeile


def _quellen_aus(abzug: dict) -> dict:
    return {k: v for k, v in abzug.items() if "/quelle/" in k or k.endswith(".glb")}


def _quellen(ort) -> dict:
    return _quellen_aus(_abzug(ort))
