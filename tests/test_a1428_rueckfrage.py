"""A1428: Eine zweite Rückfrage beim Laden bringt den Server nicht zum Absturz.

Eine offene Rückfrage (A1339) hält die geladene Datei in einem Zwischenordner. Ersetzte die nächste
Datei die Frage, räumte Python den Ordner nebenbei weg, und unter 3.11 und 3.12 las eine gleichzeitige
Nachfrage freigegebenen Speicher. Hier ist das Wegräumen künstlich langsam, am echten Server.
"""
from __future__ import annotations

import gc
import tempfile
import threading
import time
from pathlib import Path

import pytest

from test_a0851_klick_zum_bild import _Flaeche, _Offen, server_modul  # noqa: F401
from test_a1339_gleicher_name import (  # noqa: F401
    FENSTER, _abzug, _antworte, _fassung, _frage, _lade, _ruf, _sende, _stand, browser, haeuser, lage)

RAEUMEN_S = 2.0
WARTEN_S = 1.0


class _Raeumen:
    """Das Wegräumen der Zwischenordner: dauert, und zählt, was ausdrücklich verlangt wurde.

    Gezählt werden nur Ordner, die ab jetzt entstehen (A1486). Liess eine frühere Probe an ihrem Server eine Frage
    offen, räumt Python deren Ordner irgendwann weg, vielleicht mitten in dieser Probe."""

    def __init__(self, monkeypatch, dauer: float):
        self.laeuft, self.ausdruecklich, self.weg = threading.Event(), [], []
        self.eigene: set[str] = set()
        anlegen = tempfile.TemporaryDirectory.__init__
        rmtree = tempfile.TemporaryDirectory._rmtree.__func__
        cleanup = tempfile.TemporaryDirectory.cleanup

        def merkt(halter, *a, **k):
            anlegen(halter, *a, **k)
            if "visbox-modell-" in halter.name:
                self.eigene.add(halter.name)

        def langsam(klasse, name, *a, **k):
            if str(name) in self.eigene:
                self.laeuft.set()
                time.sleep(dauer)
                self.weg.append(Path(name).name)
            return rmtree(klasse, name, *a, **k)

        def verlangt(halter):
            if halter.name in self.eigene:
                self.ausdruecklich.append(Path(halter.name).name)
            return cleanup(halter)

        monkeypatch.setattr(tempfile.TemporaryDirectory, "__init__", merkt)
        monkeypatch.setattr(tempfile.TemporaryDirectory, "_rmtree", classmethod(langsam))
        monkeypatch.setattr(tempfile.TemporaryDirectory, "cleanup", verlangt)

    def warte(self) -> None:
        """Das Wegräumen läuft nach der Antwort weiter."""
        ende = time.monotonic() + 30
        while not self.weg and time.monotonic() < ende:
            time.sleep(0.02)


@pytest.fixture
def raeumen(monkeypatch):
    return _Raeumen(monkeypatch, RAEUMEN_S)


def _im_hintergrund(tun):
    faden = threading.Thread(target=tun, daemon=True)
    faden.start()
    return faden


def _dauer(adresse) -> tuple[float, dict]:
    beginn = time.monotonic()
    code, sicht = _ruf(adresse, "knoten/modell-laden")
    assert code == 200
    return time.monotonic() - beginn, sicht


def test_beim_ersetzen_liest_jede_nachfrage_die_neue_frage(lage, haeuser, raeumen):
    adresse, mappe, _ = lage
    _lade(adresse, haeuser[1])
    alt = _frage(adresse)["kennung"]
    assert _sende(adresse, haeuser[1] + bytes(4))[0] == 202
    assert raeumen.laeuft.wait(30)
    # ZUERST DAS, dann nachfragen: Räumt Python nebenbei, stürzt unter 3.11 und 3.12 bei der ersten
    # Nachfrage der ganze Probenlauf ab.
    assert len(raeumen.ausdruecklich) == 1, "den Ordner der alten Frage räumt Python nebenbei"
    gesehen = []
    while not raeumen.weg:
        dauer, sicht = _dauer(adresse)
        gesehen.append((dauer, (sicht["rueckfrage"] or {}).get("kennung")))
        time.sleep(0.01)
    _stand(adresse)
    assert len(gesehen) > 20, "während des Wegräumens wurde kaum nachgefragt"
    assert max(d for d, _ in gesehen) < WARTEN_S
    assert {k for _, k in gesehen} == {_frage(adresse)["kennung"]} and alt not in {k for _, k in gesehen}
    assert raeumen.weg == raeumen.ausdruecklich
    assert _fassung(mappe) == 1


def test_die_ersetzte_frage_ist_nicht_beantwortet(lage, haeuser):
    adresse, mappe, ort = lage
    vorher = _abzug(ort)
    _lade(adresse, haeuser[1])
    alt = _frage(adresse)["kennung"]
    _lade(adresse, haeuser[1] + bytes(4))
    assert _frage(adresse)["kennung"] != alt
    for antwort in ("neue_fassung", "neue_mappe", "nichts"):
        assert _antworte(adresse, antwort, kennung=alt)[0] == 409
    assert _abzug(ort) == vorher
    # Die Antwort auf die neue Frage nimmt die neue Datei.
    assert _antworte(adresse, "neue_fassung")[0] == 202
    assert _fassung(mappe) == 2
    assert (mappe / "quelle" / "f2" / "Modell.glb").read_bytes() == haeuser[1] + bytes(4)


@pytest.mark.parametrize("antwort", ["nichts", "neue_fassung", "neue_mappe"])
def test_beim_beantworten_wartet_niemand_auf_das_wegraeumen(lage, haeuser, raeumen, antwort):
    adresse, _, _ = lage
    _lade(adresse, haeuser[1])
    kennung = _frage(adresse)["kennung"]
    faden = _im_hintergrund(
        lambda: _ruf(adresse, f"knoten/modell-laden?kennung={kennung}&antwort={antwort}", b""))
    assert raeumen.laeuft.wait(30)
    dauer, sicht = _dauer(adresse)
    assert dauer < WARTEN_S, f"eine andere Anfrage wartete {dauer:.1f} s"
    assert sicht["rueckfrage"] is None
    faden.join(30)
    if antwort != "nichts":
        _stand(adresse)
    raeumen.warte()
    assert raeumen.weg == raeumen.ausdruecklich and len(raeumen.weg) == 1


def test_reisst_die_verbindung_beim_antworten_wird_trotzdem_ausdruecklich_geraeumt(
        lage, haeuser, monkeypatch, server_modul):  # noqa: F811
    adresse, _, _ = lage
    raeumen = _Raeumen(monkeypatch, 0)
    _lade(adresse, haeuser[1])
    kennung, echt = _frage(adresse)["kennung"], server_modul.Flaeche._sende

    def abgerissen(anfrage, daten, *a, **k):
        if anfrage.command == "POST":
            raise BrokenPipeError
        return echt(anfrage, daten, *a, **k)

    monkeypatch.setattr(server_modul.Flaeche, "_sende", abgerissen)
    with pytest.raises(OSError):
        _ruf(adresse, f"knoten/modell-laden?kennung={kennung}&antwort=nichts", b"")
    raeumen.warte()
    assert _frage(adresse) is None
    assert raeumen.weg == raeumen.ausdruecklich and len(raeumen.weg) == 1


def test_beim_beantworten_wartet_niemand_auf_das_lesen_der_datei(lage, haeuser, monkeypatch):
    """Die abgelegte Datei hat bis 768 MB. Gelesen wird sie, ohne andere Anfragen aufzuhalten."""
    adresse, mappe, _ = lage
    _lade(adresse, haeuser[1])
    kennung, liest, echt = _frage(adresse)["kennung"], threading.Event(), Path.read_bytes

    def langsam(pfad):
        if "visbox-modell-" in str(pfad):
            liest.set()
            time.sleep(RAEUMEN_S)
        return echt(pfad)

    monkeypatch.setattr(Path, "read_bytes", langsam)
    faden = _im_hintergrund(
        lambda: _ruf(adresse, f"knoten/modell-laden?kennung={kennung}&antwort=neue_fassung", b""))
    assert liest.wait(30)
    # BIS ZUR ANTWORT, nicht nur einmal: Ein zweites Lesen unter der Sperre käme erst danach.
    dauer = 0.0
    while faden.is_alive():
        dauer = max(dauer, _dauer(adresse)[0])
        time.sleep(0.01)
    assert dauer < WARTEN_S, f"eine andere Anfrage wartete {dauer:.1f} s"
    _stand(adresse)
    assert _fassung(mappe) == 2


@pytest.mark.parametrize("groesse", FENSTER, ids=["1024x640", "1440x900"])
def test_auf_der_flaeche_steht_nur_die_neue_frage(browser, lage, haeuser, groesse):  # noqa: F811
    adresse, mappe, _ = lage
    frage = "document.getElementById('modellfrage')"
    with _Offen(browser, adresse, *groesse) as tab:
        _lade(adresse, haeuser[1])
        tab.warte_auf(f"{frage}.dataset.kennung === '{_frage(adresse)['kennung']}'", frist=8)
        _lade(adresse, haeuser[1] + bytes(4))
        neu = _frage(adresse)["kennung"]
        tab.warte_auf(f"{frage}.dataset.kennung === '{neu}'", frist=8)
        assert tab.werte(f"{frage}.querySelectorAll('h2').length") == 1
        assert tab.werte(f"{frage}.querySelectorAll('button').length") == 3
        tab.klicke('#modellfrage button[data-antwort="nichts"]')
        tab.warte_auf(f"{frage}.hidden")
    assert _frage(adresse) is None and _fassung(mappe) == 1


# ------------------------------------------------------- A1486: gezählt wird nur Eigenes

def _fruehere_probe(server_modul, ort, inhalt) -> tuple[object, Path]:  # noqa: F811
    """Ein anderer Server, an dem eine Rückfrage offen blieb; zurück, was ihn noch hält, und der Ordner der Frage."""
    ort.mkdir()
    flaeche = _Flaeche(server_modul, ort / "Start")
    with flaeche as adresse:
        _lade(adresse, inhalt)
        _lade(adresse, inhalt + bytes(4))
        assert _frage(adresse)
    flaeche.faden.join(30)
    ordner = Path(flaeche.server.RequestHandlerClass.modell_frage["halter"].name)
    assert ordner.is_dir()
    return flaeche, ordner


def test_was_eine_fruehere_probe_liegen_liess_zaehlt_nicht(
        server_modul, lage, haeuser, tmp_path, monkeypatch):  # noqa: F811
    """Python räumt den früheren Server irgendwann weg, auch mitten in dieser Probe."""
    adresse, _, _ = lage
    frueher, fremd = _fruehere_probe(server_modul, tmp_path / "frueher", haeuser[1])
    raeumen = _Raeumen(monkeypatch, 0)
    _lade(adresse, haeuser[1])
    del frueher
    gc.collect()
    assert not fremd.exists(), "der frühere Server ist noch da, die Lage ist nicht nachgestellt"
    assert not raeumen.laeuft.is_set() and raeumen.weg == []
    _antworte(adresse, "nichts")
    raeumen.warte()
    assert raeumen.weg == raeumen.ausdruecklich and len(raeumen.weg) == 1


def test_ein_eigener_ordner_den_python_nebenbei_raeumt_faellt_weiter_auf(monkeypatch):
    raeumen = _Raeumen(monkeypatch, 0)
    halter = tempfile.TemporaryDirectory(prefix="visbox-modell-")
    name = Path(halter.name).name
    del halter
    gc.collect()
    assert raeumen.weg == [name] and raeumen.ausdruecklich == []
