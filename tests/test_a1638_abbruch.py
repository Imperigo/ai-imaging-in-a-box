"""Wer das Koppeln am Heim-PC abbricht, macht damit das Bild und den Link ungültig (A1638).

Gefragt wird der echte Befehl in einem echten Fenster aus Zeichen gegen den echten Dienst, der weiterläuft.
"""
from __future__ import annotations

import os
import signal
import socket
import threading
import time
from types import SimpleNamespace

import pytest

from aiimaging import kopplung
from test_a1529_koppelbild import _LINK, _nachher, _tailscale, daheim, dienst, fenster, modul  # noqa: F401

#: So lange darf es vom Abbrechen bis zum Ende des Befehls dauern.
HOECHSTENS_S = 1.0


def _steht(f) -> str:
    """Warten, bis das Bild steht; zurück kommt der Schlüssel darin."""
    f.bis(lambda t: "Strg+C" in t)
    time.sleep(0.3)
    return _LINK.search(f.text)[0].partition("#")[2]


def _strg_c(f):
    f.lauf.send_signal(signal.SIGINT)


def _ende(f):
    f.lauf.send_signal(signal.SIGTERM)


def _fenster_zu(f):
    f.lauf.send_signal(signal.SIGHUP)


@pytest.mark.parametrize("womit", [_strg_c, _ende, _fenster_zu])
def test_abbrechen_nimmt_bild_und_schluessel_weg(daheim, fenster, womit):
    f = fenster()
    schluessel = _steht(f)
    beginn = time.monotonic()
    womit(f)
    assert f.lauf.wait(10) == 0
    assert time.monotonic() - beginn <= HOECHSTENS_S
    text = f.bis(lambda t: "Der Link gilt nicht mehr." in t, frist=5)
    assert "█" not in _nachher(text) and schluessel not in _nachher(text)
    assert daheim.verbinde(schluessel=schluessel)[0] == 403, "der Dienst läuft weiter und nimmt ihn nicht mehr"


def test_schliesst_das_fenster_wirklich_gilt_der_schluessel_nicht_mehr(daheim, fenster):
    """Das andere Ende ist weg: Jede Ausgabe scheitert, und der Schlüssel geht trotzdem."""
    f = fenster()
    schluessel = _steht(f)
    ersatz = os.open(os.devnull, os.O_RDWR)
    beginn = time.monotonic()
    os.dup2(ersatz, f.meister)
    os.close(ersatz)
    f.lauf.send_signal(signal.SIGHUP)                  # das schickt das Terminal seinem Vordergrund
    assert f.lauf.wait(10) == 0
    assert time.monotonic() - beginn <= HOECHSTENS_S
    assert daheim.verbinde(schluessel=schluessel)[0] == 403


def test_auch_ohne_signal_endet_es_mit_dem_fenster(daheim, fenster):
    f = fenster()
    schluessel = _steht(f)
    ersatz = os.open(os.devnull, os.O_RDWR)
    os.dup2(ersatz, f.meister)
    os.close(ersatz)
    assert f.lauf.wait(10) == 0
    assert daheim.verbinde(schluessel=schluessel)[0] == 403


def test_ein_zweites_strg_c_stoert_das_aufraeumen_nicht(daheim, fenster):
    f = fenster()
    schluessel = _steht(f)
    for _ in range(3):
        _strg_c(f)
        time.sleep(0.005)
    # Faellt eines erst in das Herunterfahren von Python, endet der Befehl daran. Da ist schon alles weg.
    assert f.lauf.wait(10) in (0, -signal.SIGINT)
    assert "█" not in _nachher(f.bis(lambda t: "Abgebrochen." in t, frist=5))
    assert daheim.verbinde(schluessel=schluessel)[0] == 403


def test_vor_dem_bild_abgebrochen_erscheint_keines(daheim, fenster, tmp_path):
    programm = tmp_path / "bin" / "tailscale"
    programm.write_text(f"#!/bin/sh\ntouch {tmp_path}/laeuft\nexec sleep 3\n")
    f = fenster()
    ende = time.monotonic() + 30
    while not (tmp_path / "laeuft").exists() and time.monotonic() < ende:
        time.sleep(0.01)
    beginn = time.monotonic()
    _strg_c(f)
    assert f.lauf.wait(10) == 0
    assert time.monotonic() - beginn <= HOECHSTENS_S
    text = f.bis(lambda t: "Abgebrochen." in t, frist=5)
    assert "█" not in text and "/koppeln#" not in text


def test_ein_haengender_dienst_haelt_das_ende_nicht_auf_und_es_steht_da(daheim, fenster, monkeypatch):
    f = fenster()
    _steht(f)
    halt = threading.Event()
    echt = kopplung.schluesselstand
    monkeypatch.setattr(kopplung, "schluesselstand", lambda *a, **k: (halt.wait(20), echt(*a, **k))[1])
    try:
        time.sleep(1.2)                                # die laufende Frage hängt schon
        beginn = time.monotonic()
        _strg_c(f)
        assert f.lauf.wait(10) == 0
        assert time.monotonic() - beginn <= HOECHSTENS_S
        text = f.bis(lambda t: "nicht bestätigt" in t, frist=5)
        assert "gilt nicht mehr" not in text and "█" not in _nachher(text)
    finally:
        halt.set()


def test_ein_dienst_der_nie_antwortet_gilt_nicht_als_bestaetigt(modul, tmp_path):
    datei = tmp_path / "kennwort"
    datei.write_text("x\n")
    with socket.create_server(("127.0.0.1", 0)) as stumm:
        beginn = time.monotonic()
        satz = modul._nimm_link_zurueck(datei, stumm.getsockname()[1], {"schluessel": "x"})
    assert time.monotonic() - beginn < HOECHSTENS_S and "nicht bestätigt" in satz


def test_eine_aeltere_fassung_am_dienst_wird_nicht_fuer_bestaetigt_gehalten(modul, monkeypatch):
    """Sie kennt nur die Frage nach dem Stand."""
    monkeypatch.setattr(modul, "_frage_kopplung", lambda *_: (200, {"stand": "offen"}))
    assert "nicht bestätigt" in modul._nimm_link_zurueck("x", 1, {"schluessel": "x"})


def test_hat_sich_gerade_jemand_verbunden_steht_das_da(modul, daheim):
    antwort = daheim.hole()
    assert daheim.verbinde(schluessel=antwort["schluessel"])[0] == 200
    satz = modul._nimm_link_zurueck(daheim.datei, daheim.anschluss, antwort)
    assert "Ein Gerät hat sich damit verbunden" in satz and "Abgebrochen" not in satz


def test_zuruecknehmen_trifft_nur_den_eigenen_schluessel_und_nur_angemeldet(daheim):
    def zurueck(wert, **wie):
        return daheim.frage(daheim.modul.WEG_KOPPLUNG, {"stand": wert, "zurueck": True}, **wie)

    alt, neu = daheim.hole()["schluessel"], daheim.hole()["schluessel"]
    assert zurueck(neu)[0] == 401
    for fremd in (alt, None, 7, "ä", neu[:-1]):
        assert zurueck(fremd, angemeldet=True) == (200, {"stand": "abgelaufen"})
    assert daheim.frage(daheim.modul.WEG_KOPPLUNG, {"stand": neu}, angemeldet=True)[1] == {"stand": "offen"}
    assert zurueck(neu, angemeldet=True) == (200, {"stand": "abgelaufen"})
    assert daheim.verbinde(schluessel=neu)[0] == 403
    assert daheim.klasse.kopplung_offen is None, "das öffnet keine Zahl"
    assert daheim.verbinde(schluessel=daheim.hole()["schluessel"])[0] == 200, "ein neuer Link geht"


def _weg(_sekunden):
    raise OSError("weg")


@pytest.mark.parametrize("stelle", ["zeichnen", "wegnehmen"])
def test_auch_wenn_es_an_unerwarteter_stelle_endet(modul, daheim, monkeypatch, stelle):
    """Ein Fehler beim Zeichnen und ein Signal genau beim Wegnehmen lassen weder Bild noch Schlüssel zurück."""
    geschrieben, geworfen = [], []

    class Schirm:
        fileno = staticmethod(lambda: 1)
        flush = staticmethod(lambda: None)

        @staticmethod
        def write(text):
            if stelle == "wegnehmen" and text == "\x1b[?1049l" and not geworfen:
                geworfen.append(1)
                raise KeyboardInterrupt
            geschrieben.append(text)
            if stelle == "zeichnen" and "█" in text:
                raise ValueError("Probe")

    monkeypatch.setattr(modul.os, "get_terminal_size", lambda *_: os.terminal_size((100, 60)))
    monkeypatch.setattr(modul.sys, "stdout", Schirm)
    if stelle == "wegnehmen":
        # Nur im Befehl (A1729): Im selben Prozess wartet der Dienst mit ``time.sleep`` auf Tailscale.
        monkeypatch.setattr(modul, "time", SimpleNamespace(**{**vars(time), "sleep": _weg}))
        assert modul._koppeln_am_heim_pc(daheim.datei, daheim.anschluss, None) == 0
    else:
        with pytest.raises(ValueError, match="Probe"):
            modul._koppeln_am_heim_pc(daheim.datei, daheim.anschluss, None)
    monkeypatch.undo()
    assert "\x1b[?1049l" in geschrieben
    assert not kopplung.schluessel_gilt(daheim.klasse.schluessel_offen)


def test_ohne_abbruch_bleibt_ein_abgeschriebener_link_gueltig(daheim, fenster, monkeypatch, tmp_path):
    """Ohne Bild endet der Befehl sofort und mit Absicht: Der Link ist zum Abschreiben da."""
    _tailscale(monkeypatch, tmp_path / "bin", "{}")
    f = fenster()
    text = f.bis(lambda t: "/koppeln#" in t and "ein Gerät." in t)
    assert f.lauf.wait(10) == 0
    schluessel = text.partition("/koppeln#")[2][:43]
    assert daheim.verbinde(schluessel=schluessel)[0] == 200


def test_stirbt_der_befehl_hart_endet_der_schluessel_mit_seiner_frist(daheim, fenster):
    f = fenster()
    schluessel = _steht(f)
    f.lauf.kill()
    f.lauf.wait(10)
    offen = daheim.klasse.schluessel_offen
    assert offen.wert == schluessel and 0 < offen.faellig - time.monotonic() <= 300
    assert kopplung.schluessel_gilt(offen, jetzt=offen.faellig - 0.001)
    assert not kopplung.schluessel_gilt(offen, jetzt=offen.faellig)
    offen.faellig = time.monotonic()
    assert daheim.verbinde(schluessel=schluessel)[0] == 403
