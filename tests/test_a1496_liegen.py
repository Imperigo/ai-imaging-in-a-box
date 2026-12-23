"""A1496 «Nichts bleibt liegen»: Klappt das Laden nicht, ist entweder nichts Neues da, oder der Satz sagt,
was da ist. Geräumt wird nur, was dieses Laden selbst angelegt hat.

Gefahren gegen den echten ``server.py`` und :func:`modellladen.lade`; der Umwandler ist der Stellvertreter
aus ``test_a1383``. Synthetische Dateien (Regel 3), kein Abruf im Netz.
"""
from __future__ import annotations

import errno
import os
import pathlib

import pytest

from aiimaging import modellladen, projekt
from test_a0851_klick_zum_bild import server_modul  # noqa: F401 (Vorrichtung)
from test_a1339_gleicher_name import _abzug, _lade, _stand, haeuser  # noqa: F401
from test_a1383_grosse_ifc import IFC, umwandler  # noqa: F401
from test_a1406_wahrer_grund import _angefangen, _ruf, _weiter, adresse, ort  # noqa: F401

FERTIG = " Die Mappe «haus» ist trotzdem fertig geworden und bleibt. Öffne sie und sieh nach, ob alles da ist."
OHNE_MODELL = " Die Mappe «haus» bleibt liegen. Ein fertiges Modell ist nicht darin."


def _baum(ort) -> list[str]:
    return sorted(str(p.relative_to(ort)) for p in ort.rglob("*") if p.relative_to(ort).parts[0] != "Start")


def _mkdir_scheitert(monkeypatch, name: str, nummer: int = errno.EACCES) -> None:
    echt = pathlib.Path.mkdir

    def mkdir(pfad, *a, **k):
        if pfad.name == name:
            raise OSError(nummer, os.strerror(nummer), str(pfad))
        return echt(pfad, *a, **k)
    monkeypatch.setattr(pathlib.Path, "mkdir", mkdir)


def _speichern_meldet_fehler(monkeypatch, nummer: int) -> None:
    """Gespeichert ist, und erst danach kommt der Fehler, zum Beispiel vom Netzlaufwerk."""
    echt = projekt.speichere

    def speichere(*a, **k):
        echt(*a, **k)
        raise OSError(nummer, os.strerror(nummer))
    monkeypatch.setattr(projekt, "speichere", speichere)


# ---------------------------------------------------------------- Satz 1: der Quellordner

@pytest.mark.parametrize("nummer", [errno.EACCES, errno.ENOSPC], ids=["keine Rechte", "Platte voll"])
@pytest.mark.parametrize("ordner", ["quelle", "f1"])
def test_laesst_sich_der_quellordner_nicht_anlegen_bleibt_keine_leere_mappe(
        adresse, ort, haeuser, monkeypatch, ordner, nummer):  # noqa: F811
    _mkdir_scheitert(monkeypatch, ordner, nummer)
    laden = _lade(adresse, haeuser[0], "haus.glb")
    assert laden["stand"] == "fehler" and _baum(ort) == [], laden["satz"]
    assert "bleibt" not in laden["satz"]
    assert ("Nichts ist geändert." in laden["satz"]) == (nummer == errno.ENOSPC)


@pytest.mark.parametrize("da", [True, False], ids=["leer da", "nicht da"])
def test_in_einer_bestehenden_mappe_geht_nur_der_eigene_quellordner(umwandler, ort, haeuser, monkeypatch, da):  # noqa: F811
    assert modellladen.lade(ort / "Start", "haus.glb", haeuser[0])["stand"] == "geladen"
    quelle, weg = ort / "haus" / "quelle", ort / "weg"
    quelle.rename(weg)
    if da:
        quelle.mkdir()
    vorher = _abzug(ort)
    monkeypatch.setattr(modellladen, "_gleicher_inhalt", lambda *a: False)
    _mkdir_scheitert(monkeypatch, "f2")
    laden = modellladen.lade(ort / "Start", "haus.glb", haeuser[1], ersetzbar=[ort / "haus"])
    assert laden["stand"] == "fehler" and _abzug(ort) == vorher and quelle.exists() == da, laden["satz"]


# ---------------------------------------------------------------- Satz 2: gespeichert, und doch ein Fehler

@pytest.mark.parametrize("nummer", [errno.EIO, errno.ENOSPC], ids=["Laufwerk", "Platte voll"])
@pytest.mark.parametrize("zweiter", [True, False], ids=["noch einmal laden", "erstes Laden"])
def test_die_fertige_mappe_bleibt_und_wird_genannt(umwandler, adresse, ort, monkeypatch, zweiter, nummer):  # noqa: F811
    umwandler("pass")
    if zweiter:
        _angefangen(ort)
    _speichern_meldet_fehler(monkeypatch, nummer)
    if zweiter:
        assert _ruf(adresse, _weiter(ort / "haus"), b"")[0] == 202
        laden = _stand(adresse)["laden"]
    else:
        laden = _lade(adresse, IFC, "haus.ifc")
    assert laden["stand"] == "fehler" and laden["satz"].endswith(FERTIG), laden["satz"]
    assert "Nichts ist geändert" not in laden["satz"]
    assert projekt.oeffne(ort / "haus")["projekt"]["import"]["status"] == "ok"
    assert (ort / "haus" / "modell.glb").is_file() and (ort / "haus" / "quelle" / "f1" / "haus.ifc").read_bytes() == IFC


@pytest.mark.parametrize("nummer", [errno.EIO, errno.ENOSPC], ids=["Laufwerk", "Platte voll"])
def test_weiss_beim_ersetzen_niemand_ob_gespeichert_ist_sagt_es_der_satz(ort, haeuser, monkeypatch, nummer):  # noqa: F811
    """Das Laufwerk ist weg: Der Fehler kommt nach dem Speichern, und nachsehen lässt sich nicht."""
    assert modellladen.lade(ort / "Start", "haus.glb", haeuser[0])["stand"] == "geladen"
    lies, weg = pathlib.Path.read_text, []

    def read_text(pfad, *a, **k):
        if weg and pfad.name == projekt.PROJEKTDATEI:
            raise OSError(errno.EIO, os.strerror(errno.EIO))
        return lies(pfad, *a, **k)
    echt = projekt.speichere

    def speichere(*a, **k):
        echt(*a, **k)
        weg.append(1)
        raise OSError(nummer, os.strerror(nummer))
    with monkeypatch.context() as m:
        m.setattr(projekt, "speichere", speichere)
        m.setattr(pathlib.Path, "read_text", read_text)
        laden = modellladen.lade(ort / "Start", "haus.glb", haeuser[1], ersetzbar=[ort / "haus"])
    assert laden["stand"] == "fehler" and "Nichts ist geändert" not in laden["satz"], laden["satz"]
    assert laden["satz"].endswith(" Ob die neue Fassung in der Mappe «haus» schon gilt, ist nicht sicher. "
                                  "Öffne die Mappe und sieh nach.")
    p = projekt.oeffne(ort / "haus")["projekt"]
    assert projekt.loese_pfad(p["modell"]["pfad"], ort / "haus").read_bytes() == haeuser[1]


def test_eine_fertige_ohne_modell_heisst_nicht_fertig(umwandler, ort, monkeypatch):  # noqa: F811
    umwandler("pass")
    echt = projekt.speichere

    def speichere(p, wurzel):
        p["import"]["status"] = "abgelehnt"
        echt(p, wurzel)
        raise OSError(errno.EIO, "x")
    monkeypatch.setattr(projekt, "speichere", speichere)
    satz = modellladen.lade(ort / "Start", "haus.ifc", IFC)["satz"]
    assert "fertig geworden" not in satz and "«haus» bleibt liegen" in satz and "«projekt.json»" in satz


# ---------------------------------------------------------------- Satz 3: im Zweifel bleibt es, genannt

def test_die_projektdatei_eines_anderen_wird_genannt(umwandler, ort):  # noqa: F811
    umwandler("(pathlib.Path(glb).parent / 'projekt.json').write_text('fremd'); raise MemoryError()")
    satz = modellladen.lade(ort / "Start", "haus.ifc", IFC)["satz"]
    assert satz.endswith("Die Mappe «haus» bleibt liegen: Darin ist «projekt.json», und ob das von Visbox stammt, "
                         "ist nicht sicher.")
    assert (ort / "haus" / "projekt.json").read_text() == "fremd"


def test_auch_beim_zweiten_versuch_wird_die_projektdatei_eines_anderen_genannt(umwandler, ort):  # noqa: F811
    umwandler("(pathlib.Path(glb).parent / 'projekt.json').write_text('fremd'); raise MemoryError()")
    _angefangen(ort)
    assert "Darin ist «projekt.json»" in modellladen.lade(ort / "Start", "haus.ifc", IFC)["satz"]


@pytest.mark.parametrize("name", ["plan.pdf", "haus.ifc"])
def test_scheitert_das_ersetzen_wird_genannt_was_ein_anderer_hinlegte(umwandler, ort, name):  # noqa: F811
    umwandler("pass")
    assert modellladen.lade(ort / "Start", "haus.ifc", IFC)["stand"] == "geladen"
    vorher = _abzug(ort / "haus")
    umwandler(f"(pathlib.Path(ifc).parent / {name!r}).write_bytes(b'mein'); raise MemoryError()")
    satz = modellladen.lade(ort / "Start", "haus.ifc", IFC + b"\n", ersetzbar=[ort / "haus"])["satz"]
    assert satz.endswith(f" In der Mappe «haus» bleibt «{name}» liegen. Ob das von Visbox stammt, ist nicht sicher.")
    assert _abzug(ort / "haus") == vorher | {f"quelle/f2/{name}": b"mein"}


def test_eine_veraenderte_quelldatei_bleibt_und_wird_genannt(umwandler, ort):  # noqa: F811
    umwandler("(pathlib.Path(glb).parent / 'quelle/f1/haus.ifc').write_bytes(b'mein'); raise MemoryError()")
    satz = modellladen.lade(ort / "Start", "haus.ifc", IFC)["satz"]
    assert "«haus» bleibt liegen: Darin ist «haus.ifc»" in satz
    assert (ort / "haus" / "quelle" / "f1" / "haus.ifc").read_bytes() == b"mein"


@pytest.mark.parametrize("was", ["Ordner", "Dateimanager", "Verweis"])
def test_was_sonst_noch_daliegt_haelt_die_mappe_und_sie_wird_genannt(umwandler, ort, was):  # noqa: F811
    umwandler({"Ordner": "(pathlib.Path(glb).parent / 'Fotos').mkdir()",
               "Dateimanager": "(pathlib.Path(glb).parent / '.DS_Store').write_bytes(b'x')",
               "Verweis": "(pathlib.Path(glb).parent / 'plan').symlink_to('weg')"}[was] + "; raise MemoryError()")
    satz = modellladen.lade(ort / "Start", "haus.ifc", IFC)["satz"]
    assert satz.endswith(OHNE_MODELL), satz
    assert len(_baum(ort)) == 2


def test_laesst_sich_nicht_raeumen_wird_die_mappe_genannt(ort, haeuser, monkeypatch):  # noqa: F811
    echt = pathlib.Path.rmdir

    def rmdir(pfad):
        if pfad.name == "haus":
            raise OSError(errno.EACCES, "x")
        echt(pfad)
    monkeypatch.setattr(pathlib.Path, "rmdir", rmdir)
    _mkdir_scheitert(monkeypatch, "quelle", errno.ENOSPC)
    satz = modellladen.lade(ort / "Start", "haus.glb", haeuser[0])["satz"]
    assert satz.endswith(OHNE_MODELL) and "Nichts ist geändert" not in satz and _baum(ort) == ["haus"]


def test_scheitert_schon_das_anlegen_der_mappe_wird_nichts_genannt(ort, haeuser, monkeypatch):  # noqa: F811
    _mkdir_scheitert(monkeypatch, "haus", errno.ENOSPC)
    satz = modellladen.lade(ort / "Start", "haus.glb", haeuser[0])["satz"]
    assert "Nichts ist geändert." in satz and "bleibt" not in satz and _baum(ort) == []
