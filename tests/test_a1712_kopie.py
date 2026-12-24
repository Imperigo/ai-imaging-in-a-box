"""Die Kopie vor dem Speichern ist ganz und nur für das eigene Konto (A1712).

Gespeichert wird auf dem echten Weg: öffnen, speichern.
"""
from __future__ import annotations

import errno
import os
import stat
import sys
from pathlib import Path

import pytest

WURZEL = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(WURZEL / "src"), str(WURZEL / "tests"), str(WURZEL / "oberflaeche")]

from test_a1492_glb_verweis import platte  # noqa: E402, F401
from test_a1519_alte_mappe import geraet  # noqa: E402, F401
from test_a1553_abdruck_text import _aendere, _seite, mappe  # noqa: E402, F401
from test_a1630_felder import FELDER, _satz  # noqa: E402

from aiimaging import projekt  # noqa: E402

posix = pytest.mark.skipif(os.name != "posix", reason="Dateirechte und Verknüpfungen")
VORHER = projekt.PROJEKTDATEI + ".vorher"


def _speichere(mappe):
    projekt.speichere(projekt.oeffne(mappe)["projekt"], mappe)


def _kopien(mappe) -> list[str]:
    return sorted(p.name for p in mappe.iterdir() if "vorher" in p.name or p.suffix in (".teil", ".tmp"))


def _schaden(mappe) -> bytes:
    return _aendere(mappe, ("einstellungen",), "eins")


# ── Rechte ──────────────────────────────────────────────────────────────────────────────────
@posix
@pytest.mark.parametrize("original, erwartet", [(0o600, 0o600), (0o644, 0o600), (0o664, 0o600), (0o400, 0o400)])
def test_die_kopie_liest_nur_das_eigene_konto(mappe, original, erwartet):
    _schaden(mappe)
    (mappe / projekt.PROJEKTDATEI).chmod(original)
    alt = os.umask(0o000)
    try:
        _speichere(mappe)
    finally:
        os.umask(alt)
    assert stat.S_IMODE((mappe / VORHER).stat().st_mode) == erwartet


@posix
def test_eine_schon_liegende_offene_kopie_wird_zugemacht(mappe):
    roh = _schaden(mappe)
    (mappe / VORHER).write_bytes(roh)
    (mappe / VORHER).chmod(0o644)
    _speichere(mappe)
    assert _kopien(mappe) == [VORHER] and stat.S_IMODE((mappe / VORHER).stat().st_mode) == 0o600


# ── Voller Datenträger, Abbruch ─────────────────────────────────────────────────────────────
@pytest.mark.parametrize("fehler", [OSError(errno.ENOSPC, "voll"), KeyboardInterrupt()], ids=["voll", "abbruch"])
def test_eine_halbe_kopie_bleibt_nie_liegen(mappe, monkeypatch, fehler):
    roh = _schaden(mappe)
    echt = os.fsync

    def bricht(fd):
        raise fehler

    monkeypatch.setattr(os, "fsync", bricht)
    with pytest.raises(projekt.ProjektError if isinstance(fehler, OSError) else KeyboardInterrupt) as e:
        _speichere(mappe)
    if isinstance(fehler, OSError):
        assert "Kopie" in str(e.value) and "unverändert" in str(e.value)
    assert _kopien(mappe) == [] and (mappe / projekt.PROJEKTDATEI).read_bytes() == roh
    monkeypatch.setattr(os, "fsync", echt)
    _speichere(mappe)
    assert _kopien(mappe) == [VORHER] and (mappe / VORHER).read_bytes() == roh


def test_ein_harter_abbruch_hinterlaesst_nichts_das_als_kopie_gilt(mappe):
    roh = _schaden(mappe)
    (mappe / f".{VORHER}-abc.teil").write_bytes(roh[:10])
    _speichere(mappe)
    assert (mappe / VORHER).read_bytes() == roh


def test_ohne_harte_verknuepfungen_entsteht_die_kopie_trotzdem(mappe, monkeypatch):
    roh = _schaden(mappe)

    def geht_nicht(*a, **k):
        raise OSError(errno.EPERM, "nicht unterstützt")

    monkeypatch.setattr(os, "link", geht_nicht)
    _speichere(mappe)
    assert _kopien(mappe) == [VORHER] and (mappe / VORHER).read_bytes() == roh


# ── Verknüpfungen ───────────────────────────────────────────────────────────────────────────
@posix
@pytest.mark.parametrize("wohin", ["projektdatei", "sich-selbst", "kreis", "draussen", "haengend"])
def test_eine_verknuepfung_zaehlt_nie_als_kopie_und_wird_genannt(mappe, tmp_path_factory, wohin):
    roh = _schaden(mappe)
    aussen = tmp_path_factory.mktemp("aussen") / "fremd.json"
    aussen.write_bytes(roh)
    ziel = {"projektdatei": mappe / projekt.PROJEKTDATEI, "sich-selbst": mappe / VORHER,
            "kreis": mappe / "kreis", "draussen": aussen, "haengend": aussen.parent / "fehlt"}[wohin]
    if wohin == "kreis":
        ziel.symlink_to(mappe / VORHER)
    (mappe / VORHER).symlink_to(ziel)
    satz = [h for h in _seite(mappe)["import"]["hinweise"] if VORHER in h and "Verknüpfung" in h]
    assert len(satz) == 1, satz
    _speichere(mappe)
    kopie = mappe / (VORHER + "-2")
    assert kopie.is_file() and not kopie.is_symlink() and kopie.read_bytes() == roh
    assert (mappe / VORHER).is_symlink() and aussen.read_bytes() == roh
    assert "Verknüpfung" not in (mappe / projekt.PROJEKTDATEI).read_text(encoding="utf-8")


@posix
def test_eine_projektdatei_von_aussen_wird_nicht_in_die_mappe_kopiert(mappe, tmp_path_factory):
    roh = _schaden(mappe)
    aussen = tmp_path_factory.mktemp("aussen") / "projekt.json"
    aussen.write_bytes(roh)
    (mappe / projekt.PROJEKTDATEI).unlink()
    (mappe / projekt.PROJEKTDATEI).symlink_to(aussen)
    satz = [h for h in _seite(mappe)["import"]["hinweise"] if "Verknüpfung" in h]
    assert satz and "keine Kopie" in satz[0]
    _speichere(mappe)
    assert _kopien(mappe) == [] and aussen.read_bytes() == roh


def test_eine_heile_mappe_bekommt_weder_kopie_noch_satz(mappe):
    _speichere(mappe)
    assert _kopien(mappe) == []
    assert not [h for h in _seite(mappe)["import"].get("hinweise") or [] if "Verknüpfung" in h]


# ── B6: zwei Lücken der Proben aus A1630 ────────────────────────────────────────────────────
@pytest.mark.parametrize("feld", FELDER)
def test_der_satz_sagt_was_wegen_des_schadens_fehlt(mappe, feld):
    _aendere(mappe, FELDER[feld][0], "abc")
    assert projekt._FELDER[feld][2] in _satz(_seite(mappe), feld)[0]


def test_sind_alle_namen_belegt_wird_nicht_still_ohne_kopie_gespeichert(mappe):
    roh = _schaden(mappe)
    for nummer in range(1, 1000):
        (mappe / (VORHER + (f"-{nummer}" if nummer > 1 else ""))).write_bytes(b"x")
    with pytest.raises(projekt.ProjektError):
        _speichere(mappe)
    assert (mappe / projekt.PROJEKTDATEI).read_bytes() == roh
