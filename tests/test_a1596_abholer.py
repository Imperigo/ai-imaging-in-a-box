"""A1596: Eine Kamera unter dem Gelände hält den Auftrag nicht auf.

Der Runner lehnt den Standpunkt mit einem Satz ab. Im Auftrag mit mehreren Kameras fehlt danach nur
dieses eine Bild, die übrigen kommen, und das Ergebnis nennt die Kamera und den Satz. Jeder andere
Fehler aus Blender hält den Auftrag an wie bisher. Gefahren wird der Produktweg bis zur geschriebenen
Ergebnisdatei, mit den Attrappen aus ``test_kettenlauf_26august``.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

from aiimaging import abholer, bruecke, kameras, kosmo_szene, seams

from test_kettenlauf_26august import _auftragsordner, _kette, _lauf

WURZEL = Path(__file__).resolve().parents[1]
UNTEN = kameras.satz_unter_gelaende(-4.3, 0.3, -6.0)
KOERPER = "Die Kamera stünde in einem Bauteil des Modells. Setze den Standpunkt daneben."


def _fehler(satz):
    return seams.SeamError(f"Blender endete mit Code 1:\n{satz}\n(RuntimeError in blender_depth_stage.py, Zeile 9)")


def _fahre(tmp_path, abgelehnt: dict):
    """``cameras: auto`` (s, sSE, nNW); ``abgelehnt`` ordnet einer Richtung ihren Fehler zu."""
    ordner = _auftragsordner(tmp_path)
    protokoll, attrappen = _kette(tmp_path)
    echt = attrappen["_multipass"]

    def multipass(glb, aus, **kw):
        if kw.get("kamera") in abgelehnt:
            raise abgelehnt[kw["kamera"]]
        return echt(glb, aus, **kw)

    antwort = _lauf(tmp_path, ordner, dict(attrappen, _multipass=multipass))
    datei = ordner / bruecke.DATEI_ERGEBNIS
    return antwort, json.loads(datei.read_text(encoding="utf-8")) if datei.is_file() else None, protokoll, ordner


@pytest.mark.parametrize("satz", [UNTEN, KOERPER])
@pytest.mark.parametrize("wer", ["s", "sSE", "nNW"])
def test_die_uebrigen_bilder_kommen_und_die_kamera_nennt_den_grund(tmp_path, wer, satz):
    antwort, ergebnis, protokoll, ordner = _fahre(tmp_path, {wer: _fehler(satz)})
    assert antwort["tat"] == abholer.TAT_VERARBEITET, antwort["grund"]
    assert len(ergebnis["images"]) == len(protokoll["render"]) == 2
    je = {k["camera"] if "camera" in k else k["kamera"]: k for k in ergebnis["qa_je_kamera"]}
    assert je[wer]["lieferstatus"] == kosmo_szene.LIEFERSTATUS_FEHLGESCHLAGEN
    assert je[wer]["lieferstatus_grund"] == f"NICHT GERENDERT (Standpunkt), {wer}: {satz}"
    assert (je[wer]["bilder_soll"], je[wer]["bilder_ist"]) == (1, 0)
    assert all(k["lieferstatus"] == "geliefert" for n, k in je.items() if n != wer)
    assert "2 von 3 Kameras geliefert" in ergebnis["lieferstatus_grund"]
    assert satz.rstrip(".") in ergebnis["qa"]["verdict"]["reason"]
    zeilen = abholer.befund_kurz(abholer.lies_befund(ordner))
    assert [z for z in zeilen if satz in z] and not [z for z in zeilen if "sagt auch nicht, warum" in z]


def test_zwei_abgelehnte_kameras_behalten_je_ihre_zahl(tmp_path):
    anders = kameras.satz_unter_gelaende(-1.0, 2.0, -6.0)
    assert anders != UNTEN
    _antwort, ergebnis, _p, _o = _fahre(tmp_path, {"s": _fehler(UNTEN), "nNW": _fehler(anders)})
    grund = ergebnis["qa"]["verdict"]["reason"]
    assert f"s: {UNTEN[:-1]}" in grund and f"nNW: {anders[:-1]}" in grund and len(ergebnis["images"]) == 1


def test_sind_alle_abgelehnt_kommt_trotzdem_eine_antwort(tmp_path):
    antwort, ergebnis, _p, _o = _fahre(tmp_path, {k: _fehler(UNTEN) for k in ("s", "sSE", "nNW")})
    assert antwort["tat"] == abholer.TAT_VERARBEITET, antwort["grund"]
    assert ergebnis["images"] == [] and UNTEN[:-1] in ergebnis["qa"]["verdict"]["reason"]
    assert ergebnis["lieferstatus"] == kosmo_szene.LIEFERSTATUS_FEHLGESCHLAGEN


def test_jeder_andere_fehler_haelt_den_auftrag_an_wie_bisher(tmp_path):
    antwort, _e, _p, _o = _fahre(tmp_path, {"sSE": _fehler("Cycles: out of memory")})
    assert antwort["tat"] == abholer.TAT_FEHLER and "out of memory" in antwort["grund"]


def test_die_saetze_des_runners_beginnen_so_wie_der_abholer_sie_sucht():
    """Der Runner schreibt den Körpersatz selbst, weil ihm ``kameras`` fehlen kann."""
    text = (WURZEL / "src/aiimaging/runners/blender_depth_stage.py").read_text(encoding="utf-8")
    saetze = re.findall(r'RuntimeError\("(Die Kamera [^"]*)"', text)
    assert saetze and all(s.startswith(kameras.SATZ_STANDPUNKT_ANFANG) for s in saetze)
    assert kameras.satz_zum_standpunkt(_fehler(UNTEN)) == UNTEN
    assert kameras.satz_zum_standpunkt(_fehler("Eine Kamera fehlt")) is None


@pytest.mark.parametrize("satz", [UNTEN, KOERPER])
def test_die_flaeche_schiebt_es_nicht_auf_blender(satz):
    sys.path.insert(0, str(WURZEL / "oberflaeche"))
    try:
        import server
    finally:
        sys.path.pop(0)
    assert server.klartext(f"multipass: SeamError: {_fehler(satz)}") == satz
    assert server.klartext(str(_fehler("Kamera ausserhalb der Szene"))).startswith("Blender konnte nicht rechnen:")
