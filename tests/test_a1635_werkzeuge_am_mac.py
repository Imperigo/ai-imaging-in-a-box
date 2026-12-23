"""A1635 «Lots Stand auch am Mac»: Der Heim-PC kennt jedes Werkzeug, das nur die Mac-App hat.

Sonst steht unter einer Antwort, für die Lot bloss die Mappe las, «Stand unklar, bitte im Graphen nachsehen».
Die Liste und die Sätze kommen aus dem Quelltext der App: Ein neues Werkzeug dort macht diese Datei rot.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from aiimaging import assistent

QUELLE = (Path(__file__).resolve().parents[1] / "ipad/Visbox.swiftpm/Kern/Kibedienung.swift").read_text("utf-8")
WERKZEUGE = QUELLE[QUELLE.index("public enum Macwerkzeuge {"):QUELLE.index("public enum Kibedienen {")]
NAMEN = dict(re.findall(r'static let (\w+)Name = "(\w+)"', WERKZEUGE))
ARTEN = {NAMEN[name]: art for name, art in re.findall(
    r"static let (\w+) = Mcpwerkzeug\(.*?\bart: \.(\w+)\)", WERKZEUGE, re.S)}
UNKLAR, NICHTS, KARTE = "Stand unklar, bitte im Graphen nachsehen", "Nichts geändert", "Vorschlag liegt bereit"
LIEGT = {"werkzeug": "vis_nodeSetzen", "ergebnis": "VORSCHLAG A-2 liegt als Karte beim Architekten: Kamera."}


def _satz(werkzeug: str, ergebnis: str, *danach: dict) -> str:
    return assistent.stand_der_antwort([{"werkzeug": werkzeug, "ergebnis": ergebnis}, *danach])["satz"]


def test_jedes_werkzeug_der_mac_app_ist_eingeordnet():
    alle = re.search(r"static let alle = \[(.*?)\]", WERKZEUGE, re.S)[1].replace(" ", "").split(",")
    assert sorted(NAMEN[name] for name in alle) == sorted(ARTEN) == sorted(NAMEN.values()), "Quelltext anders gebaut"
    assert {n for n, art in ARTEN.items() if art == "lesen"} == assistent.STAND_LESEN_AM_MAC
    assert {n for n, art in ARTEN.items() if art != "lesen"} == assistent.STAND_ANHALTEN_AM_MAC


@pytest.mark.parametrize("werkzeug", sorted(n for n, art in ARTEN.items() if art == "lesen"))
@pytest.mark.parametrize("ergebnis", ["Mappe «Haus»: Modell geladen, 2 Skizze(n).\n{}", "Der Heim-PC antwortete mit 500.",
                                      "ANGEWENDET: alles", "VORSCHLAG A-9 liegt als Karte"])
def test_lesen_am_mac_aendert_nichts(werkzeug, ergebnis):
    assert _satz(werkzeug, ergebnis) == NICHTS
    assert _satz(werkzeug, ergebnis, LIEGT) == KARTE


@pytest.mark.parametrize("ergebnis, satz", [
    ("Lauf j-1 abgebrochen — die Grafikkarte ist frei.", "Lauf abgebrochen"),
    ("Lauf j-1 war schon beendet (done); nichts geändert.", NICHTS),
    ("«jobId» fehlt oder ist keine gültige Kennung — nichts wurde ausgeführt.", NICHTS),
    ("Kein Heim-PC eingerichtet. Nichts wurde ausgeführt.", NICHTS),
    # Ob der Lauf noch rechnet, weiss hier niemand.
    ("Lauf j-1: Der Heim-PC nannte keinen Stand.", UNKLAR),
    ("Der Heim-PC antwortete mit 500.", UNKLAR),
])
def test_abgebrochen_steht_nur_da_wenn_er_abgebrochen_ist(ergebnis, satz):
    assert _satz("lauf_abbrechen", ergebnis) == satz
    assert _satz("lauf_abbrechen", ergebnis, LIEGT) == (KARTE if satz == NICHTS else f"{satz} · {KARTE}")


def test_der_satz_gilt_nur_fuer_dieses_werkzeug():
    assert _satz("vis_nodeSetzen", "Lauf j-1 abgebrochen") == UNKLAR
