"""A1460 «Schreibgeschützt ist kein Hindernis»: Ohne Hartverweise lässt sich auch ein schreibgeschütztes
Modell ersetzen, und wer nur nachschaut, stört das erneute Laden nach einem Abbruch nicht."""
from __future__ import annotations

import errno
import json
import multiprocessing
import os
import stat
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

from aiimaging import arbeitsgang, projekt
from test_a1435_ersetzen_behaelt import ALT, mappe, start  # noqa: F401
from test_a1445_ersetzen_randfall import _brich_ab, _verlauf, ifc, ifc_mappe  # noqa: F401


@pytest.fixture
def ohne_hartverweise(monkeypatch):
    """Ein exFAT- oder Netzlaufwerk; auch root bekommt hier kein Schreibrecht geschenkt."""
    def link(*_, **__):
        raise OSError(errno.EPERM, "Operation not permitted")

    def oeffne(datei, modus="r", *rest, **kw):
        if set(modus) & set("wa+") and os.path.exists(datei) and not os.stat(datei).st_mode & 0o200:
            raise PermissionError(errno.EACCES, "Permission denied")
        return open(datei, modus, *rest, **kw)

    monkeypatch.setattr(os, "link", link)
    monkeypatch.setattr(arbeitsgang, "open", oeffne, raising=False)


@pytest.mark.parametrize("rechte", [0o444, 0o400])
def test_ein_schreibgeschuetztes_modell_laesst_sich_ersetzen(mappe, ifc, ohne_hartverweise, rechte):
    (mappe / "modell.glb").chmod(rechte)
    arbeitsgang.ersetze_modell(mappe, ifc)
    assert _verlauf(mappe) == [ALT, ifc.read_bytes()] and not list(mappe.glob(".modell*"))
    alte = projekt.loese_pfad(projekt.oeffne(mappe)["projekt"]["modell_fassungen"][0]["pfad"], mappe)
    assert stat.S_IMODE(alte.stat().st_mode) == rechte, "der Schreibschutz ist weg"


def test_scheitert_das_speichern_ist_auch_der_schreibschutz_zurueck(mappe, ifc, ohne_hartverweise, monkeypatch):
    def speichere(*_):
        raise OSError(errno.ENOSPC, "No space left on device")

    (mappe / "modell.glb").chmod(0o444)
    vorher = sorted(d.relative_to(mappe) for d in mappe.rglob("*"))
    monkeypatch.setattr(projekt, "speichere", speichere)
    with pytest.raises(OSError):
        arbeitsgang.ersetze_modell(mappe, ifc)
    assert (mappe / "modell.glb").read_bytes() == ALT
    assert stat.S_IMODE((mappe / "modell.glb").stat().st_mode) == 0o444
    assert sorted(d.relative_to(mappe) for d in mappe.rglob("*")) == vorher


def test_kennt_das_laufwerk_keine_rechte_gelingt_das_ersetzen(mappe, ifc, ohne_hartverweise, monkeypatch):
    def chmod(*_, **__):
        raise PermissionError(errno.EPERM, "Operation not permitted")

    monkeypatch.setattr(os, "chmod", chmod)
    arbeitsgang.ersetze_modell(mappe, ifc)
    assert _verlauf(mappe) == [ALT, ifc.read_bytes()]


def _schau(ordner, halt):
    while not halt.is_set():
        projekt.oeffne(ordner)


def test_wer_nachschaut_stoert_das_erneute_laden_nicht(ifc_mappe, ifc):
    """Die Seite fragt nach einem Abbruch dauernd nach, während die Datei noch einmal geladen wird."""
    _brich_ab(ifc_mappe, ifc)
    inhalt = (ifc_mappe / arbeitsgang.SPERRDATEI).read_text()
    marke = arbeitsgang._marken_ordner() / json.loads(inhalt)["marke"]
    fork = multiprocessing.get_context("fork")
    halt = fork.Event()
    andere = [fork.Process(target=_schau, args=(ifc_mappe, halt)) for _ in range(2)]
    for prozess in andere:
        prozess.start()
    try:
        for _ in range(300):                                # jedes Mal wieder die Sperre des Toten
            marke.write_text(inhalt)
            (ifc_mappe / arbeitsgang.SPERRDATEI).write_text(inhalt)
            arbeitsgang._gib_sperre_frei(arbeitsgang._nimm_sperre(ifc_mappe))
        arbeitsgang.ersetze_modell(ifc_mappe, ifc)
    finally:
        halt.set()
        for prozess in andere:
            prozess.join(60)
    assert projekt.oeffne(ifc_mappe)["modell_stand"] == projekt.MODELL_UNVERAENDERT


def test_das_oeffnen_wartet_nicht_auf_eine_andere_mappe(ifc_mappe, ifc):
    """Ein Lauf woanders hält die gemeinsame Reihenfolge, etwa weil sein Netzlaufwerk nicht antwortet."""
    _brich_ab(ifc_mappe, ifc)
    fertig = []
    with arbeitsgang._einer_nach_dem_andern():
        blick = threading.Thread(target=lambda: fertig.append(projekt.oeffne(ifc_mappe)["modell_stand"]),
                                 daemon=True)
        blick.start()
        blick.join(5)
        assert fertig == [projekt.MODELL_VERAENDERT], "das Öffnen hängt an einer anderen Mappe"


def test_eine_belegte_marke_haelt_nur_kurz_auf(ifc_mappe, ifc):
    """Bleibt sie belegt, lebt der Lauf; das steht nach einem Augenblick fest."""
    _brich_ab(ifc_mappe, ifc)
    inhalt = (ifc_mappe / arbeitsgang.SPERRDATEI).read_text()
    griff = os.open(arbeitsgang._marken_ordner() / json.loads(inhalt)["marke"], os.O_RDWR)
    try:
        assert arbeitsgang._sperre_griff(griff)
        beginn = time.monotonic()
        assert projekt.oeffne(ifc_mappe)["modell_stand"] == projekt.MODELL_UNVERAENDERT
        assert time.monotonic() - beginn < 3
    finally:
        os.close(griff)


def test_eine_neue_sperre_gilt_nicht_als_die_alte(ifc_mappe, ifc, monkeypatch):
    """Zwischen zwei Blicken in lauf.sperre kann schon der nächste Lauf begonnen haben."""
    _brich_ab(ifc_mappe, ifc)
    alte, echt, gelesen = (ifc_mappe / arbeitsgang.SPERRDATEI).read_text(), arbeitsgang._lies_sperre, []

    def lies(pfad):
        gelesen.append(1)
        return alte if len(gelesen) == 1 else echt(pfad)

    sperre = arbeitsgang._nimm_sperre(ifc_mappe)
    monkeypatch.setattr(arbeitsgang, "_lies_sperre", lies)
    try:
        assert projekt.oeffne(ifc_mappe)["modell_stand"] == projekt.MODELL_VERAENDERT
    finally:
        arbeitsgang._gib_sperre_frei(sperre)


def test_ohne_laufmarke_gilt_nach_der_frist_der_abbruch(ifc_mappe, monkeypatch, ifc):
    monkeypatch.setattr(arbeitsgang, "_rechnerkennung", lambda: None)
    _brich_ab(ifc_mappe, ifc)
    assert projekt.oeffne(ifc_mappe)["modell_stand"] == projekt.MODELL_UNVERAENDERT
    monkeypatch.setattr(arbeitsgang, "_sperralter", lambda _: arbeitsgang.SPERRFRIST_S + 1)
    assert projekt.oeffne(ifc_mappe)["modell_stand"] == projekt.MODELL_VERAENDERT


def test_zwei_blicke_auf_einen_abbruch_stoeren_sich_nicht(ifc_mappe, ifc):
    _brich_ab(ifc_mappe, ifc)
    with ThreadPoolExecutor(4) as viele:
        gesehen = set(viele.map(lambda _: projekt.oeffne(ifc_mappe)["modell_stand"], range(2000)))
    assert gesehen == {projekt.MODELL_VERAENDERT}
