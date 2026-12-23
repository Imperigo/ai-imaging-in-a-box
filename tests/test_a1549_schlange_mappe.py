"""A1549 «Schlange gehört zur Mappe»: Skizzen und begonnener Text bleiben bei ihrer Mappe.

**Der Befund (Gegenlesen A1485 Runde 2, 23.12.2026):** Das Nachsehen läuft beim Server neben der Reihe.
Wurde derweil eine andere Mappe geöffnet, zeichnete die späte Antwort dort die Skizzen der vorigen, und
eine begonnene Anweisung war weg.

Gefahren wie A1485 gegen den echten ``server.py`` in Chromium ohne Kopf, ohne neue Abhängigkeit (E8).
"""
from __future__ import annotations

import json
import shutil
import threading

import pytest

from aiimaging import projekt
from test_a1485_neues_bild import (  # noqa: F401
    ALT, KARTE, NACHSEHEN, NEU, _breite, _lege, _namen, _Offen, _verwerfen, browser, mappe, server_modul, tab)

SCHLANGE = "[...document.querySelectorAll('#schlange .marke')].map((i) => i.alt)"
ANWEISUNG = "document.querySelector('#schlange .anweisung').value"
TEXT = "heller, mit Bäumen"


def _skizze(ordner, name, bemerkung=""):
    _lege(ordner / name, 80, 60)
    p = projekt.oeffne(ordner)["projekt"]
    projekt.vermerke_skizze(p, skizze=name, bemerkung=bemerkung)
    projekt.speichere(p, ordner)


@pytest.fixture
def andere(mappe, tmp_path):  # noqa: F811
    ziel = tmp_path / "andere"
    shutil.copytree(mappe, ziel)
    return ziel


def _oeffne(tab, ordner, zeigt=None):  # noqa: F811
    tab.werte(f"(document.getElementById('ordner').value = {json.dumps(str(ordner))}, "
              "document.getElementById('laden').click(), 1)")
    _verwerfen(tab)
    if zeigt:
        tab.warte_auf(f"{SCHLANGE}.includes({json.dumps(zeigt)}) && offenerOrdner === {json.dumps(str(ordner))}")


class _Spaet:
    """Hält die nächste Antwort fest: Gelesen ist sie, unterwegs noch nicht."""

    def __init__(self, server, monkeypatch, *, bilder=False):
        self.gelesen, self.weiter = threading.Event(), threading.Event()
        echt = server.warteschlange

        def spaet(*a, alle_bilder=False, **k):
            d = echt(*a, alle_bilder=alle_bilder, **k)
            if alle_bilder == bilder and not self.gelesen.is_set():
                self.gelesen.set()
                self.weiter.wait(15)
            return d
        monkeypatch.setattr(server, "warteschlange", spaet)

    def frage(self, tab):  # noqa: F811
        tab.werte(f"(window.fertig = false, {NACHSEHEN}.then(() => {{ window.fertig = true; }}), 1)")
        assert self.gelesen.wait(10)

    def kommt_an(self, tab):  # noqa: F811
        self.weiter.set()
        tab.warte_auf("window.fertig")


# ------------------------------------------------------------------ Satz 1: die späte Antwort

@pytest.mark.parametrize("wann", ["vor-der-neuen-mappe", "nach-der-neuen-mappe", "nach-der-rueckkehr"])
def test_die_spaete_antwort_aendert_nichts(server_modul, mappe, andere, tab, monkeypatch, wann):  # noqa: F811
    _skizze(mappe, "nur_hier.png")
    _skizze(andere, "nur_dort.png")
    with _Offen(server_modul, tab, mappe) as seite:
        assert tab.werte(SCHLANGE) == ["nur_hier.png"]
        spaet = _Spaet(server_modul, monkeypatch)
        spaet.frage(tab)
        if wann == "vor-der-neuen-mappe":
            darf = threading.Event()
            seite.davor = lambda weg: darf.wait(15) if weg.startswith("/api/projekt") else None
            _oeffne(tab, andere)
            spaet.kommt_an(tab)
            assert tab.werte(SCHLANGE) == ["nur_hier.png"]
            darf.set()
            tab.warte_auf(f"{SCHLANGE}.includes('nur_dort.png')")
        else:
            _oeffne(tab, andere, "nur_dort.png")
            if wann == "nach-der-rueckkehr":
                _skizze(mappe, "eben_da.png")
                _oeffne(tab, mappe, "eben_da.png")
            spaet.kommt_an(tab)
        soll = ["eben_da.png", "nur_hier.png"] if wann == "nach-der-rueckkehr" else ["nur_dort.png"]
        assert tab.werte(SCHLANGE) == soll
        tab.werte(NACHSEHEN)
        assert tab.werte(SCHLANGE) == soll


@pytest.mark.parametrize("was", ["bild", "urteil"])
def test_kein_bild_und_kein_urteil_der_vorigen_mappe(server_modul, mappe, andere, tab, monkeypatch, was):  # noqa: F811
    """In der alten Mappe ist ein Bild oder sein Urteil neu; die Antwort dazu kommt, wenn die neue schon dasteht."""
    _skizze(andere, "nur_dort.png")
    with _Offen(server_modul, tab, mappe):
        name = _namen(mappe)[1]
        if was == "bild":
            _lege(mappe / name, NEU)
        else:
            p = projekt.oeffne(mappe)["projekt"]
            projekt.vermerke_bild(p, bild=name, schicht=p["bilder"][1]["schicht"], urteil=False, score=0.2,
                                  schwelle=0.6, abdruck=projekt.bild_abdruck(mappe / name))
            projekt.speichere(p, mappe)
        spaet = _Spaet(server_modul, monkeypatch, bilder=True)
        spaet.frage(tab)
        _oeffne(tab, andere, "nur_dort.png")
        spaet.kommt_an(tab)
        tab.werte("document.querySelectorAll('#bilder > .bild')[1].scrollIntoView()")
        tab.warte_auf(f"document.querySelectorAll('#bilder > .bild')[1].querySelector('.rahmen > img').naturalWidth === {ALT}")
        assert _breite(tab) == ALT and "GEPRÜFT" in tab.werte(KARTE % 1)
        assert "GEÄNDERT" not in tab.werte("document.getElementById('bilder').innerText")
        assert "0.2" not in tab.werte(KARTE % 1)


# ------------------------------------------------------------------ Satz 2: der begonnene Text

def test_der_text_in_der_neuen_mappe_bleibt(server_modul, mappe, andere, tab, monkeypatch):  # noqa: F811
    _skizze(mappe, "nur_hier.png")
    _skizze(andere, "nur_dort.png")
    with _Offen(server_modul, tab, mappe):
        spaet = _Spaet(server_modul, monkeypatch)
        spaet.frage(tab)
        _oeffne(tab, andere, "nur_dort.png")
        tab.werte(f"({ANWEISUNG} = {json.dumps(TEXT)}, 1)")
        spaet.kommt_an(tab)
        tab.werte(NACHSEHEN)
        assert tab.werte(SCHLANGE) == ["nur_dort.png"] and tab.werte(ANWEISUNG) == TEXT


def test_der_text_ist_nach_der_rueckkehr_wieder_da(server_modul, mappe, andere, tab):  # noqa: F811
    """Beide Mappen haben eine Skizze mit demselben Namen: Der Text gehört trotzdem nur zu einer."""
    _skizze(mappe, "skizze.png", "hier")
    _skizze(andere, "skizze.png", "dort")
    entwurf = "document.querySelector('#schlange [data-merk^=\"entwurf:\"]').checked"
    with _Offen(server_modul, tab, mappe):
        tab.werte(f"({ANWEISUNG} = {json.dumps(TEXT)}, {entwurf} = true, "
                  "document.querySelector('#schlange .anweisung').focus(), 1)")
        _oeffne(tab, andere, "skizze.png")
        assert tab.werte(ANWEISUNG) == "dort" and not tab.werte(entwurf)
        _oeffne(tab, mappe, "skizze.png")
        assert tab.werte(ANWEISUNG) == TEXT and tab.werte(entwurf)
        # Der Cursor springt dabei nicht dorthin: Geöffnet wurde eben am Kopf der Seite.
        assert not tab.werte("document.getElementById('schlange').contains(document.activeElement)")
        # Wer den Text verwirft, bekommt ihn später nicht zurück.
        tab.werte(f"({ANWEISUNG} = 'hier', {entwurf} = false, 1)")
        _oeffne(tab, andere, "skizze.png")
        _oeffne(tab, mappe, "skizze.png")
        assert tab.werte(ANWEISUNG) == "hier" and not tab.werte(entwurf)
