"""A1491 «Name bleibt Name»: Ein Name in einem Auftrag schreibt nie ausserhalb der Mappe.

Aus dem Namen einer Kamera macht der Abholer einen Ordner. Gefahren wird der echte Weg,
:func:`abholer.hole_einen` und :func:`abholer.durchgang` mit :func:`abholer.verarbeiter`;
Blender und das Bildmodell sind Attrappen aus ``test_abholer``.
"""
from __future__ import annotations

import ast
import contextlib
import json
import os
import shutil
from pathlib import Path

import pytest

from aiimaging import abholer, arbeitsgang, bruecke, eigene_quelle, jobs, knotenweg, projekt, werkzeuge
import test_skizze_frisch_a0094 as a0094
import test_skizze_reist_mit as mit
from test_abholer import _auftrag, _kette, _minimale_glb


def _szene(*namen) -> dict:
    return {"schema": bruecke.kosmo_szene.SCHEMA_SZENE,
            "geometry": {"path": "model.glb", "format": "glb"},
            "cameras": [{"name": n, "position": [0, -20, 1.3], "target": [0, 0, 1.3], "fov": 60,
                         "up_axis": "z"} for n in namen],
            "render": {"resolution": [512, 512], "samples": 64, "faithful": 0.8},
            "style": {"prompt": "ein Haus"}, "vis": {"backbone": "z-image-turbo"}}


def _stand(wurzel: Path) -> dict:
    """Alles, was da liegt, mit Inhalt. Verweisen wird nicht gefolgt."""
    return {str(p.relative_to(wurzel)): p.read_bytes() if p.is_file() and not p.is_symlink() else None
            for p in sorted(wurzel.rglob("*"))}


class _Lauf:
    """Ein Auftrag der Brücke. ``wurzel``: mit ``--out-wurzel`` wie im Betrieb, sonst im Auftrag."""

    def __init__(self, tmp_path: Path, namen, *, wurzel: bool, **attrappen):
        self.oben = tmp_path
        self.ordner = _auftrag(tmp_path, szene=_szene(*namen))
        self.wurzel = tmp_path / "aus" if wurzel else None
        self.ziel = self.wurzel / self.ordner.name if wurzel else self.ordner / "out"
        self.gerufen, kette = _kette()
        self.attrappen = {**kette, **attrappen}

    def fahre(self) -> dict:
        return abholer.hole_einen(
            self.ordner, fremde_freigabe_gilt=True,
            verarbeite=abholer.verarbeiter(out_wurzel=self.wurzel, **self.attrappen))

    def draussen(self) -> dict:
        """Was nicht zum Auftrag und nicht zu seinem Ausgabeort gehört."""
        erlaubt = [str(p.relative_to(self.oben)) for p in (self.ordner, self.ziel)]
        # Geteilt je Heim-PC: die Grundlagen, deren Dateiname ein Fingerabdruck ist.
        erlaubt.append(str(Path("aus", abholer.GRUNDLAGEN_ORDNER)))
        return {k: v for k, v in _stand(self.oben).items()
                if k != "aus" and not any(k == e or k.startswith(e + "/") for e in erlaubt)}


WURZEL = Path(__file__).resolve().parents[1]
WURZELN = pytest.mark.parametrize("wurzel", [True, False], ids=["out-wurzel", "im-auftrag"])


def _abgewiesen(lauf: _Lauf, antwort: dict) -> None:
    assert antwort["tat"] == abholer.TAT_FEHLER, antwort
    assert "Name" in antwort["grund"] and "Kamera" in antwort["grund"], antwort["grund"]
    zettel = json.loads((lauf.ordner / bruecke.DATEI_LAUFZETTEL).read_text(encoding="utf-8"))
    assert zettel["status"] == bruecke.STATUS_ERROR
    assert "Name" in zettel["error"] and str(lauf.oben) not in zettel["error"], zettel["error"]


def _verweis_gemeldet(antwort: dict, tat=abholer.TAT_FEHLER) -> None:
    assert antwort["tat"] == tat and "ein Verweis" in antwort["grund"], antwort


# ================================================================== Satz 1: der Kameraname

@WURZELN
@pytest.mark.parametrize("name", [
    "../../x", "../x", "..", ".", "x/../../../y", "GANZ", "/", "C:\\x", "C:x", "\\\\rechner\\teil\\x",
    "..\\..\\x", "x\0y", "x\ny", " .. ", "x/y", "C:Neu", "  ", "n" * 101, "ü" * 100 + "x", "👷" * 51])
def test_ein_name_mit_weg_schreibt_nirgends(tmp_path, wurzel, name):
    if name == "GANZ":
        name = str(tmp_path / "ganz")
    lauf = _Lauf(tmp_path, ["Eingang", name], wurzel=wurzel)
    vorher = lauf.draussen()
    antwort = lauf.fahre()
    assert lauf.draussen() == vorher
    _abgewiesen(lauf, antwort)
    assert "der 2. Kamera" in antwort["grund"]
    assert not (lauf.ziel / "Eingang").exists(), "geprüft wird vor der ersten Kamera"


@WURZELN
@pytest.mark.parametrize("name", [".Hof", "..Hof", ".Hof Nord"])
def test_ein_name_mit_punkt_am_anfang_sagt_warum(tmp_path, wurzel, name):
    """Solche Dateien gelten als versteckt, und die Übergabe gibt sie nie heraus (B4)."""
    lauf = _Lauf(tmp_path, [name], wurzel=wurzel)
    vorher = lauf.draussen()
    antwort = lauf.fahre()
    _abgewiesen(lauf, antwort)
    assert "beginnt mit einem Punkt" in antwort["grund"]
    assert not any(lauf.gerufen.values()) and lauf.draussen() == vorher


@WURZELN
def test_ein_name_der_ein_verweis_nach_draussen_ist(tmp_path, wurzel):
    """Der Name ist harmlos, das fertige Ziel nicht."""
    lauf = _Lauf(tmp_path, ["Eingang"], wurzel=wurzel)
    fremd = tmp_path / "fremd"
    fremd.mkdir()
    lauf.ziel.mkdir(parents=True)
    (lauf.ziel / "Eingang").symlink_to(fremd, target_is_directory=True)
    antwort = lauf.fahre()
    assert not list(fremd.iterdir())
    _verweis_gemeldet(antwort)


@WURZELN
def test_ein_verweis_im_ordner_der_kamera(tmp_path, wurzel):
    """Eine liegende Datei mit dem Namen des Bilds, die nach draussen zeigt."""
    lauf = _Lauf(tmp_path, ["Eingang"], wurzel=wurzel)
    fremd = tmp_path / "fremd.png"
    fremd.write_bytes(b"meins")
    (lauf.ziel / "Eingang").mkdir(parents=True)
    (lauf.ziel / "Eingang" / "Eingang.png").symlink_to(fremd)
    antwort = lauf.fahre()
    assert fremd.read_bytes() == b"meins"
    _verweis_gemeldet(antwort)


@WURZELN
def test_der_ausgabeort_selbst_ist_ein_verweis(tmp_path, wurzel):
    lauf = _Lauf(tmp_path, ["Eingang"], wurzel=wurzel)
    fremd = tmp_path / "fremd"
    fremd.mkdir()
    lauf.ziel.parent.mkdir(parents=True, exist_ok=True)
    lauf.ziel.symlink_to(fremd, target_is_directory=True)
    antwort = lauf.fahre()
    assert not list(fremd.iterdir())
    _verweis_gemeldet(antwort)


@WURZELN
def test_ein_verweis_als_datei_im_ausgabeort(tmp_path, wurzel):
    """Etwa unter dem Namen der glb, die aus einer IFC entsteht."""
    lauf = _Lauf(tmp_path, ["Eingang"], wurzel=wurzel)
    lauf.ziel.mkdir(parents=True)
    (lauf.ziel / abholer.DATEI_UMGEWANDELT).symlink_to(tmp_path / "gibt-es-noch-nicht")
    antwort = lauf.fahre()
    assert not (tmp_path / "gibt-es-noch-nicht").exists()
    _verweis_gemeldet(antwort)


@WURZELN
def test_ein_verweis_tief_im_ausgabeort(tmp_path, wurzel):
    lauf = _Lauf(tmp_path, ["Eingang"], wurzel=wurzel)
    verweis = lauf.ziel / "Eingang" / "tief" / "drin"
    verweis.parent.mkdir(parents=True)
    verweis.symlink_to(tmp_path)
    _verweis_gemeldet(lauf.fahre())


def test_der_ausgabeort_ist_der_ordner_eines_anderen_auftrags(tmp_path):
    """In der Bildablage, aber nicht der eigene Platz: Die Bilder des anderen blieben nicht heil."""
    lauf = _Lauf(tmp_path, ["Eingang"], wurzel=True)
    (lauf.wurzel / "vis-anderer").mkdir(parents=True)
    lauf.ziel.symlink_to(lauf.wurzel / "vis-anderer", target_is_directory=True)
    _verweis_gemeldet(lauf.fahre())
    assert not list((lauf.wurzel / "vis-anderer").iterdir())


# ================================================================== Satz 2: der Auftragsordner selbst

@WURZELN
@pytest.mark.parametrize("name", [
    abholer.DATEI_BEFUND, abholer.DATEI_BEFUND_RASTER, "render-result.json.teil", "render-result.json.tmp",
    "Eingang.png", "Eingang.png.teil", "Eingang__vorschau.png.teil", ".skizzenmappe"])
def test_ein_verweis_im_auftragsordner_nimmt_nichts_mit(tmp_path, wurzel, name):
    lauf = _Lauf(tmp_path, ["Eingang"], wurzel=wurzel)
    fremd = tmp_path / "fremd"
    fremd.write_bytes(b"meins")
    (lauf.ordner / name).symlink_to(fremd)
    antwort = lauf.fahre()
    assert fremd.read_bytes() == b"meins"
    _verweis_gemeldet(antwort)
    zettel = json.loads((lauf.ordner / bruecke.DATEI_LAUFZETTEL).read_text(encoding="utf-8"))
    assert zettel["status"] == bruecke.STATUS_ERROR and "Verweis" in zettel["error"]


@pytest.mark.parametrize("name", ["job.json.teil", "job.json.sperre"])
def test_fuehrt_der_laufzettel_hinaus_bleibt_der_auftrag_liegen(tmp_path, name):
    """Dann darf auch der Satz nicht in den Laufzettel: Er ginge durch den Verweis."""
    lauf = _Lauf(tmp_path, ["Eingang"], wurzel=True)
    (lauf.ordner / name).symlink_to(tmp_path / "fremd")
    vorher = _stand(tmp_path)
    _verweis_gemeldet(lauf.fahre(), abholer.TAT_LIEGENGELASSEN)
    assert _stand(tmp_path) == vorher


def test_der_auftragsordner_ist_selbst_ein_verweis(tmp_path):
    lauf = _Lauf(tmp_path, ["Eingang"], wurzel=True)
    anderswo = tmp_path / "anderswo"
    lauf.ordner.rename(anderswo)
    lauf.ordner.symlink_to(anderswo, target_is_directory=True)
    vorher = _stand(anderswo)
    _verweis_gemeldet(lauf.fahre(), abholer.TAT_LIEGENGELASSEN)
    assert _stand(anderswo) == vorher


def test_ein_auftrag_ohne_freigabe_wird_auch_so_nicht_beendet(tmp_path):
    lauf = _Lauf(tmp_path, ["Eingang"], wurzel=True)
    zettel = lauf.ordner / bruecke.DATEI_LAUFZETTEL
    zettel.write_text(json.dumps({**json.loads(zettel.read_text(encoding="utf-8")),
                                  "status": bruecke.STATUS_AWAITING}), encoding="utf-8")
    (lauf.ordner / "lose").symlink_to(tmp_path)
    vorher = zettel.read_bytes()
    _verweis_gemeldet(lauf.fahre(), abholer.TAT_LIEGENGELASSEN)
    assert zettel.read_bytes() == vorher


def test_ein_verweis_innerhalb_des_auftrags_stoert_nicht(tmp_path):
    lauf = _Lauf(tmp_path, ["Eingang"], wurzel=True)
    (lauf.ordner / "nochmals.glb").symlink_to(lauf.ordner / bruecke.DATEI_MODELL)
    assert lauf.fahre()["tat"] == abholer.TAT_VERARBEITET


def test_auch_ohne_rechenbares_bildmodell(tmp_path):
    """Dann schreibt der Abholer nur das Urteil je Kamera, vor Blender. Auch das ist ein Weg."""
    lauf = _Lauf(tmp_path, ["../../x"], wurzel=True,
                 _pipeline_lage=lambda name: {"rechenbar": False, "satz": "Das Modell fehlt hier."})
    vorher = lauf.draussen()
    antwort = lauf.fahre()
    assert lauf.draussen() == vorher
    _abgewiesen(lauf, antwort)


def test_ueber_die_ganze_warteschlange_geht_der_naechste_auftrag_weiter(tmp_path):
    """Ein schlechter Auftrag hält den Durchgang nicht auf."""
    schlange = tmp_path / "jobs"
    schlecht = _auftrag(schlange, "vis-1787123048-aaaaaa", szene=_szene("../../x"))
    gut = _auftrag(schlange, "vis-1787123049-bbbbbb", szene=_szene("Eingang"))
    _, attrappen = _kette()
    bericht = abholer.durchgang(
        schlange, fremde_freigabe_gilt=True, hoechstens=5, darf_rechnen=lambda: (True, "frei"),
        verarbeite=abholer.verarbeiter(out_wurzel=tmp_path / "aus", **attrappen))
    taten = {Path(e["verzeichnis"]).name: e["tat"] for e in bericht["ergebnisse"]}
    assert taten == {schlecht.name: abholer.TAT_FEHLER, gut.name: abholer.TAT_VERARBEITET}


# ================================================================== B5: auch ein Verweis, der erst später kommt

ZIELNAMEN = [
    "job.json.teil", "job.json.sperre", "Eingang.png", "Eingang.png.teil", "render-result.json",
    "render-result.json.teil", "render-result.json.json.tmp", abholer.DATEI_BEFUND, abholer.DATEI_BEFUND_RASTER,
    "Eingang__vorschau.png", "Eingang__vorschau.png.teil"]


def _waehrend_gerechnet_wird(lauf: _Lauf, tat) -> dict:
    """Fährt den Auftrag und ruft ``tat`` mitten im Rechnen, also nach jeder Prüfung am Anfang."""
    blender = lauf.attrappen["_multipass"]

    def multipass(*a, **kw):
        tat()
        return blender(*a, **kw)
    lauf.attrappen["_multipass"] = multipass
    antwort = lauf.fahre()
    assert lauf.gerufen["multipass"], antwort
    return antwort


@pytest.mark.parametrize("art", ["symlink_to", "hardlink_to"])
@pytest.mark.parametrize("name", ZIELNAMEN)
def test_ein_verweis_waehrend_gerechnet_wird_nimmt_nichts_mit(tmp_path, name, art):
    lauf, fremd = _Lauf(tmp_path, ["Eingang"], wurzel=True), tmp_path / "fremd"
    fremd.write_bytes(b"meins")

    def lege():
        (lauf.ordner / name).unlink(missing_ok=True)
        getattr(lauf.ordner / name, art)(fremd)
    antwort = _waehrend_gerechnet_wird(lauf, lege)
    assert antwort["tat"] == abholer.TAT_VERARBEITET, antwort
    assert fremd.read_bytes() == b"meins"
    for datei in ("Eingang.png", "render-result.json", abholer.DATEI_BEFUND, bruecke.DATEI_LAUFZETTEL):
        assert (lauf.ordner / datei).is_file() and not (lauf.ordner / datei).is_symlink(), datei
        assert (lauf.ordner / datei).stat().st_nlink == 1, datei


def test_ein_verweis_ins_leere_legt_draussen_nichts_an(tmp_path):
    lauf = _Lauf(tmp_path, ["Eingang"], wurzel=True)

    def lege():
        for name in ZIELNAMEN:
            (lauf.ordner / name).unlink(missing_ok=True)
            (lauf.ordner / name).symlink_to(tmp_path / f"neu-{name}")
    _waehrend_gerechnet_wird(lauf, lege)
    assert not list(tmp_path.glob("neu-*"))


def test_der_auftragsordner_wird_waehrend_des_rechnens_ausgetauscht(tmp_path):
    lauf, anderswo = _Lauf(tmp_path, ["Eingang"], wurzel=True), tmp_path / "anderswo"

    def tausche():
        lauf.ordner.rename(tmp_path / "weg")
        anderswo.mkdir()
        for name in (bruecke.DATEI_LAUFZETTEL, "Eingang.png"):
            (anderswo / name).write_text('{"status": "running"}')
        lauf.ordner.symlink_to(anderswo, target_is_directory=True)
        tausche.vorher = _stand(anderswo)
    try:
        _waehrend_gerechnet_wird(lauf, tausche)
    except (OSError, ValueError):
        pass
    assert _stand(anderswo) == tausche.vorher


def test_ein_ausgetauschter_auftrag_haelt_den_naechsten_nicht_auf(tmp_path):
    schlange, anderswo = tmp_path / "jobs", tmp_path / "anderswo"
    schlecht = _auftrag(schlange, "vis-1787123048-aaaaaa", szene=_szene("Eingang"))
    gut = _auftrag(schlange, "vis-1787123049-bbbbbb", szene=_szene("Eingang"))
    _, attrappen = _kette()
    blender = attrappen["_multipass"]

    def multipass(*a, **kw):
        if not anderswo.exists():
            schlecht.rename(anderswo)
            schlecht.symlink_to(anderswo, target_is_directory=True)
        return blender(*a, **kw)
    bericht = abholer.durchgang(
        schlange, fremde_freigabe_gilt=True, hoechstens=5, darf_rechnen=lambda: (True, "frei"),
        verarbeite=abholer.verarbeiter(out_wurzel=tmp_path / "aus", **{**attrappen, "_multipass": multipass}))
    taten = {Path(e["verzeichnis"]).name: e["tat"] for e in bericht["ergebnisse"]}
    assert taten == {schlecht.name: abholer.TAT_FEHLER, gut.name: abholer.TAT_VERARBEITET}


@pytest.mark.parametrize("wie", ["ordner-weg", "dateien-weg", "ergebnis-ist-ein-ordner", "sperre-ist-ein-ordner"])
def test_ein_verstellter_auftrag_haelt_den_naechsten_nicht_auf(tmp_path, wie):
    schlange = tmp_path / "jobs"
    schlecht = _auftrag(schlange, "vis-1787123048-aaaaaa", szene=_szene("Eingang"))
    gut = _auftrag(schlange, "vis-1787123049-bbbbbb", szene=_szene("Eingang"))
    _, attrappen = _kette()
    blender, getan = attrappen["_multipass"], []

    def multipass(*a, **kw):
        if not getan:
            getan.append(1)
            if wie == "ordner-weg":
                shutil.rmtree(schlecht)
            elif wie == "dateien-weg":
                for datei in schlecht.iterdir():
                    datei.unlink()
            else:
                name = "render-result.json" if wie.startswith("ergebnis") else "job.json.sperre"
                (schlecht / name).unlink(missing_ok=True)
                (schlecht / name).mkdir()
        return blender(*a, **kw)
    bericht = abholer.durchgang(
        schlange, fremde_freigabe_gilt=True, hoechstens=5, darf_rechnen=lambda: (True, "frei"),
        verarbeite=abholer.verarbeiter(out_wurzel=tmp_path / "aus", **{**attrappen, "_multipass": multipass}))
    taten = {Path(e["verzeichnis"]).name: e["tat"] for e in bericht["ergebnisse"]}
    assert taten[gut.name] == abholer.TAT_VERARBEITET and taten[schlecht.name] != abholer.TAT_VERARBEITET


@pytest.mark.parametrize("name", ["render-result.json", "render-result.json.neu", abholer.DATEI_BEFUND,
                                  abholer.DATEI_BEFUND_RASTER, "ordner"])
def test_auch_die_eigene_ablage_folgt_keinem_verweis(tmp_path, monkeypatch, name):
    """So läuft der Dienst: ``--eigener-store`` mit ``--out-wurzel``."""
    ablage, fremd, anderswo = tmp_path / "eigene", tmp_path / "fremd", tmp_path / "anderswo"
    fremd.write_bytes(b"meins")
    anderswo.mkdir()
    monkeypatch.setenv(werkzeuge.UMGEBUNG_JOBS, str(ablage))
    glb = tmp_path / "modell.glb"
    glb.write_bytes(_minimale_glb())
    bestellt = werkzeuge.enqueue_render({
        "glb_path": str(glb), "up_axis": "Y", "bbox": [[0, 0, 0], [20, 15, 10]],
        "out_dir": str(tmp_path / "bilder"), "approval_token": jobs.TOKEN_PRAEFIX + "TEST"})
    assert bestellt["error"] is None, bestellt
    ordner = [Path(o) for o in eigene_quelle.offene_auftraege(ablage)][0]
    _, attrappen = _kette()
    blender = attrappen["_multipass"]

    def multipass(*a, **kw):
        if name == "ordner":
            ordner.rename(tmp_path / "weg")
            ordner.symlink_to(anderswo, target_is_directory=True)
        else:
            (ordner / name).unlink(missing_ok=True)
            (ordner / name).symlink_to(fremd)
        return blender(*a, **kw)
    bericht = abholer.durchgang(
        ablage, quelle=eigene_quelle, darf_rechnen=lambda: (True, "frei"),
        verarbeite=abholer.verarbeiter(out_wurzel=tmp_path / "aus", **{**attrappen, "_multipass": multipass}))
    assert fremd.read_bytes() == b"meins" and not list(anderswo.iterdir())
    assert bericht["verarbeitet"] == (name != "ordner"), bericht["ergebnisse"]


def test_die_ausgelagerten_raster_folgen_keinem_verweis(tmp_path):
    fremd, ziel = tmp_path / "fremd", tmp_path / "vis-1" / abholer.DATEI_BEFUND_RASTER
    ziel.parent.mkdir()
    fremd.write_bytes(b"meins")
    ziel.symlink_to(fremd)
    abholer._raster_schreiben(ziel, {"a": [1]})
    assert fremd.read_bytes() == b"meins" and not ziel.is_symlink() and ziel.is_file()


def test_eine_abweisung_folgt_keinem_verweis(tmp_path):
    lauf, fremd = _Lauf(tmp_path, ["Eingang"], wurzel=True), tmp_path / "fremd"
    fremd.write_bytes(b"meins")

    def scheitere(auftrag):
        for name in ("render-result.json", "render-result.json.tmp"):
            (lauf.ordner / name).symlink_to(fremd)
        raise abholer.AbholerError("Es geht nicht.")
    antwort = abholer.hole_einen(lauf.ordner, fremde_freigabe_gilt=True, verarbeite=scheitere)
    assert antwort["tat"] == abholer.TAT_FEHLER and fremd.read_bytes() == b"meins"


@pytest.mark.parametrize("tat", ["abbrechen", "freigeben"])
@pytest.mark.parametrize("name", ["job.json.teil", "job.json.sperre"])
def test_abbrechen_und_freigeben_folgen_keinem_verweis(tmp_path, name, tat):
    ordner, fremd = _auftrag(tmp_path, szene=_szene("Eingang"), status=bruecke.STATUS_AWAITING), tmp_path / "fremd"
    fremd.write_bytes(b"meins")
    (ordner / name).symlink_to(fremd)
    if tat == "abbrechen":
        assert knotenweg.abbrechen(tmp_path, ordner.name)["status"] == bruecke.STATUS_CANCELLED
    else:
        zettel = knotenweg.freigeben(tmp_path, ordner.name, "CONFIRMED_RENDER_a1b2c3d4")
        assert zettel["status"] == bruecke.STATUS_QUEUED
    assert fremd.read_bytes() == b"meins"


@pytest.mark.parametrize("name", ["job.json.teil", "Eingang.png.teil", "render-result.json.teil"])
def test_eine_liegengebliebene_zwischendatei_haelt_nichts_auf(tmp_path, name):
    lauf = _Lauf(tmp_path, ["Eingang"], wurzel=True)
    (lauf.ordner / name).write_bytes(b"halb")
    assert lauf.fahre()["tat"] == abholer.TAT_VERARBEITET
    assert not [p.name for p in lauf.ordner.iterdir() if p.name.endswith(".teil") and p.name != name]


def test_die_zwischendatei_ist_immer_neu(tmp_path, monkeypatch):
    """Auch wer den Namen errät und einen harten Verweis hinlegt, bekommt nichts überschrieben."""
    fremd, ordner = tmp_path / "fremd", tmp_path / "vis-1"
    ordner.mkdir()
    fremd.write_bytes(b"meins")
    monkeypatch.setattr(bruecke.secrets, "token_hex", lambda n: "erraten")
    (ordner / ".erraten.teil").hardlink_to(fremd)
    with pytest.raises(FileExistsError):
        bruecke._schreibe_atomar(ordner / "job.json", {})
    assert fremd.read_bytes() == b"meins"


def test_der_ordner_wechselt_mitten_im_schreiben(tmp_path):
    ordner, anderswo = tmp_path / "vis-1", tmp_path / "anderswo"
    ordner.mkdir()
    anderswo.mkdir()
    (anderswo / "job.json").write_bytes(b"meins")
    with bruecke.ersetze(ordner / "job.json") as datei:
        datei.write(b"neu")
        ordner.rename(tmp_path / "weg")
        ordner.symlink_to(anderswo, target_is_directory=True)
    assert _stand(anderswo) == {"job.json": b"meins"} and _stand(tmp_path / "weg") == {"job.json": b"neu"}


def test_auch_eine_ebene_folgt_keinem_verweis(tmp_path):
    ordner, fremd, quelle = tmp_path / "vis-1", tmp_path / "fremd", tmp_path / "maske.png"
    ordner.mkdir()
    fremd.write_bytes(b"meins")
    quelle.write_bytes(b"ebene")
    (ordner / "Eingang__maske.png").symlink_to(fremd)
    bruecke.ebenen_bereitstellen(ordner, [{"datei": "Eingang__maske.png", "quelle": str(quelle)}])
    assert fremd.read_bytes() == b"meins" and (ordner / "Eingang__maske.png").read_bytes() == b"ebene"


def test_eine_volle_platte_wird_nicht_dem_auftrag_angelastet(tmp_path, monkeypatch):
    """Der Ordner ist noch da: Dann meldet sich der Fehler wie bisher, statt dass weiter gerechnet wird."""
    _auftrag(tmp_path / "jobs", szene=_szene("Eingang"))

    def voll(*_, **__):
        raise OSError(28, "Kein Platz")
    monkeypatch.setattr(bruecke, "_schreibe_atomar", voll)
    with pytest.raises(OSError, match="Kein Platz"):
        abholer.durchgang(tmp_path / "jobs", fremde_freigabe_gilt=True, darf_rechnen=lambda: (True, "frei"),
                          verarbeite=abholer.verarbeiter(out_wurzel=tmp_path / "aus", **_kette()[1]))


def test_scheitert_das_schreiben_bleibt_nichts_halbes(tmp_path):
    ziel = tmp_path / "job.json"
    ziel.write_text("alt")
    with pytest.raises(TypeError):
        bruecke._schreibe_atomar(ziel, {"a": object()})
    with pytest.raises(OSError):
        bruecke._kopiere_atomar(tmp_path / "fehlt.png", ziel)
    assert _stand(tmp_path) == {"job.json": b"alt"}


def test_die_ablage_selbst_darf_ein_verweis_sein(tmp_path):
    """Wer seine Ablage auf eine andere Platte legt, arbeitet weiter wie bisher."""
    (tmp_path / "platte").mkdir()
    (tmp_path / "ablage").symlink_to(tmp_path / "platte", target_is_directory=True)
    with bruecke.laufzettel_sperre(tmp_path / "ablage" / ".zaehler"):
        pass
    ordner = _auftrag(tmp_path / "ablage", szene=_szene("Eingang"))
    assert knotenweg.abbrechen(tmp_path / "ablage", ordner.name)["status"] == bruecke.STATUS_CANCELLED


def test_der_vermerk_der_mappe_fuehrt_nur_in_eine_mappe_mit_dieser_skizze(tmp_path):
    """Ein Skizzenlauf schreibt in die Mappe, die neben dem Auftrag vermerkt ist."""
    fremd = tmp_path / "fremd"
    fremd.mkdir()
    ordner = tmp_path / "vis-1"
    ordner.mkdir()
    (ordner / knotenweg.DATEI_MAPPE).write_text(json.dumps({"pfad": str(fremd)}), encoding="utf-8")
    auftrag = {"verzeichnis": ordner, "szene": {"skizze": {"name": "skizzen/a.png"}, "prompt": "ein Haus"}}
    rechne = lambda *_, **__: pytest.fail("es wurde gerechnet")   # noqa: E731
    with pytest.raises(abholer.AbholerError, match="nicht oeffnen"):
        abholer.skizzenlauf(auftrag, rechne=rechne)
    (fremd / "haus.glb").write_bytes(b"synthetisch")
    projekt.speichere(projekt.neu(fremd, fremd / "haus.glb"), fremd)
    vorher = _stand(fremd)
    with pytest.raises(abholer.AbholerError, match="steht nicht als Skizze in der Mappe"):
        abholer.skizzenlauf(auftrag, rechne=rechne)
    assert _stand(fremd) == vorher


def _mitgereiste_skizze(tmp_path, *, frisch: bool) -> Path:
    """Ein freigegebener Auftrag aus einer Mappe am Mac: Die Skizze liegt im Auftrag, keine Mappe hier."""
    szene = a0094._szene(grundlage="frisch" if frisch else None, name=mit.SKIZZE)
    if not frisch:
        del szene["cameras"]
    zettel = knotenweg.lege_an(tmp_path / "ablage", szene, a0094._glb_bytes(), "model.glb", kennung=mit.KENNUNG,
                               mappe="haus-am-hang", am_mac="haus-am-hang", skizze_anlage=mit._anlage(tmp_path))
    knotenweg.freigeben(tmp_path / "ablage", mit.KENNUNG, zettel["approval_token"])
    return tmp_path / "ablage" / mit.KENNUNG


@WURZELN
@pytest.mark.parametrize("frisch", [False, True], ids=["skizzenlauf", "frische-grundlage"])
@pytest.mark.parametrize("wann", ["beim-anlegen", "beim-rechnen"])
def test_eine_mitgereiste_skizze_rechnet_nie_im_auftrag(tmp_path, monkeypatch, wurzel, frisch, wann):
    """Der Ordner der Skizze im Auftrag wird ein Verweis, während die Mappe entsteht oder Blender rechnet."""
    ordner = _mitgereiste_skizze(tmp_path, frisch=frisch)
    fremd = tmp_path / "fremd"
    fremd.mkdir()
    (fremd / "projekt.json").write_bytes(b"meins")
    (fremd / "modell.glb").write_bytes(b"meins")
    vorher, getauscht = _stand(fremd), []

    def tausche() -> None:
        platz = ordner / knotenweg.ORDNER_SKIZZENMAPPE
        if platz.is_dir() and not platz.is_symlink():
            platz.rename(tmp_path / "beiseite")
        if not platz.is_symlink():
            platz.symlink_to(fremd, target_is_directory=True)
        getauscht.append(1)

    if wann == "beim-anlegen":
        lege_an = arbeitsgang.lege_an
        monkeypatch.setattr(arbeitsgang, "lege_an", lambda *a, **k: (tausche(), lege_an(*a, **k))[1])
    _, naehte = a0094._attrappen()
    if frisch:
        rechne = naehte["_multipass"]
        naehte["_multipass"] = lambda *a, **k: (tausche(), rechne(*a, **k))[1]
    else:
        del naehte["_rechne_skizze"]
        tabelle = mit._tabelle(mit._Modell())
        naehte["_skizzen_ausfuehrer"] = {
            art: (lambda tat: lambda **k: (tausche(), tat(**k))[1])(tat) for art, tat in tabelle.items()}
    antwort = abholer.hole_einen(ordner, darf_rechnen=lambda: (True, "frei"), verarbeite=abholer.verarbeiter(
        out_wurzel=tmp_path / "aus" if wurzel else None, **naehte))
    assert getauscht and _stand(fremd) == vorher
    assert antwort["tat"] == abholer.TAT_VERARBEITET, antwort["grund"]
    assert list(ordner.glob("*.png")), "das Bild kommt trotzdem im Auftrag an"


@pytest.mark.parametrize("frisch", [False, True], ids=["skizzenlauf", "frische-grundlage"])
def test_eine_mitgereiste_skizze_folgt_keinem_verweis_in_der_bildablage(tmp_path, frisch):
    ordner = _mitgereiste_skizze(tmp_path, frisch=frisch)
    fremd = tmp_path / "fremd"
    fremd.mkdir()
    (tmp_path / "aus").mkdir()
    (tmp_path / "aus" / ordner.name).symlink_to(fremd, target_is_directory=True)
    _, naehte = a0094._attrappen()
    if not frisch:
        del naehte["_rechne_skizze"]
    antwort = abholer.hole_einen(ordner, darf_rechnen=lambda: (True, "frei"), verarbeite=abholer.verarbeiter(
        out_wurzel=tmp_path / "aus", _skizzen_ausfuehrer=mit._tabelle(mit._Modell()), **naehte))
    assert not list(fremd.iterdir())
    _verweis_gemeldet(antwort)


@WURZELN
def test_von_der_mitgereisten_skizze_bleibt_im_auftrag_nur_die_projektdatei(tmp_path, wurzel):
    ordner = _mitgereiste_skizze(tmp_path, frisch=False)
    _, naehte = a0094._attrappen()
    del naehte["_rechne_skizze"]
    antwort = abholer.hole_einen(ordner, darf_rechnen=lambda: (True, "frei"), verarbeite=abholer.verarbeiter(
        out_wurzel=tmp_path / "aus" if wurzel else None, _skizzen_ausfuehrer=mit._tabelle(mit._Modell()), **naehte))
    assert antwort["tat"] == abholer.TAT_VERARBEITET, antwort["grund"]
    platz = ordner / knotenweg.ORDNER_SKIZZENMAPPE
    assert [p.name for p in platz.rglob("*")] == [projekt.PROJEKTDATEI]
    text = (platz / projekt.PROJEKTDATEI).read_text(encoding="utf-8")
    assert str(tmp_path) not in text and "visbox-skizze-" not in text
    p = projekt.oeffne(platz)["projekt"]
    assert Path(projekt.loese_pfad(p["modell"]["pfad"], platz)).resolve() == (ordner / "model.glb").resolve()


# ================================================================== Satz 3 und 4: was weiter geht

@WURZELN
@pytest.mark.parametrize("name", ["Süd Ost", "Küche 1.OG", "Zu\u0308rich", "Hof_Nord", "Hof∕Nord",
                                  "Blick: Garten", "A: Eingang", "a\u00a0b", "👩\u200d🎨", "n" * 100, "Hof..", "Hof..", "a b", "s"])
def test_gewoehnliche_namen_gehen_wie_bisher(tmp_path, wurzel, name):
    lauf = _Lauf(tmp_path, [name], wurzel=wurzel)
    antwort = lauf.fahre()
    assert antwort["tat"] == abholer.TAT_VERARBEITET, antwort["grund"]
    assert (lauf.ziel / name).is_dir()


@WURZELN
def test_ein_zweiter_lauf_in_denselben_ordner_geht(tmp_path, wurzel):
    lauf = _Lauf(tmp_path, ["Eingang"], wurzel=wurzel)
    (lauf.ziel / "Eingang").mkdir(parents=True)
    (lauf.ziel / "Eingang" / "alt.png").write_bytes(b"alt")
    assert lauf.fahre()["tat"] == abholer.TAT_VERARBEITET


def test_der_besitzer_darf_seinen_bilderordner_verlegen(tmp_path):
    """``--out-wurzel`` als Verweis auf eine andere Platte ist seine Wahl."""
    platte = tmp_path / "platte"
    platte.mkdir()
    (tmp_path / "aus").symlink_to(platte, target_is_directory=True)
    lauf = _Lauf(tmp_path, ["Eingang"], wurzel=True)
    assert lauf.fahre()["tat"] == abholer.TAT_VERARBEITET
    assert (platte / lauf.ordner.name / "Eingang").is_dir()


@WURZELN
@pytest.mark.parametrize("feld", ["out", "out_dir"])
def test_ueber_die_bruecke_setzt_niemand_den_ausgabeort(tmp_path, wurzel, feld):
    """Weder ein Gerät noch ein geteilter Ordner: ``out`` zählt nicht, ``out_dir`` kennt der Vertrag
    gar nicht und rechnet darum nichts."""
    lauf = _Lauf(tmp_path, ["Eingang"], wurzel=wurzel)
    fremd = tmp_path / "fremd"
    for datei in (bruecke.DATEI_SZENE, bruecke.DATEI_LAUFZETTEL):
        weg = lauf.ordner / datei
        weg.write_text(json.dumps({**json.loads(weg.read_text(encoding="utf-8")), feld: str(fremd)}),
                       encoding="utf-8")
    antwort = lauf.fahre()
    assert not fremd.exists()
    if feld == "out":
        assert antwort["tat"] == abholer.TAT_VERARBEITET and (lauf.ziel / "Eingang").is_dir()
    else:
        assert antwort["tat"] == abholer.TAT_LIEGENGELASSEN and "out_dir" in antwort["grund"]


def test_die_annahme_ueberschreibt_den_ausgabeort_des_bestellers(tmp_path):
    """Was ein gekoppeltes Gerät schickt, geht durch diese Annahme."""
    fremd = str(tmp_path / "fremd")
    zettel = knotenweg.lege_an(tmp_path / "ablage", {**_szene("Eingang"), "out": fremd, "out_dir": fremd},
                               _minimale_glb(), "model.glb")
    szene = json.loads((tmp_path / "ablage" / zettel["job_id"] / bruecke.DATEI_SZENE).read_text(encoding="utf-8"))
    assert szene["out"] == str(tmp_path / "ablage" / zettel["job_id"] / "out")


@pytest.mark.parametrize("mit_wurzel", [False, True], ids=["ohne", "out-wurzel"])
def test_die_eigene_warteschlange_schreibt_wohin_der_besteller_will(tmp_path, monkeypatch, mit_wurzel):
    """``out_dir`` ist am MCP-Einlass ein Pflichtfeld und bleibt, was es war. Mit ``--out-wurzel``,
    also im Betrieb, zählt es nie."""
    ablage = tmp_path / "eigene"
    monkeypatch.setenv(werkzeuge.UMGEBUNG_JOBS, str(ablage))
    glb = tmp_path / "modell.glb"
    glb.write_bytes(_minimale_glb())
    bestellt = werkzeuge.enqueue_render({
        "glb_path": str(glb), "up_axis": "Y", "bbox": [[0, 0, 0], [20, 15, 10]],
        "out_dir": str(tmp_path / "bilder"), "approval_token": jobs.TOKEN_PRAEFIX + "TEST"})
    assert bestellt["error"] is None, bestellt
    _, attrappen = _kette()
    bericht = abholer.durchgang(
        ablage, quelle=eigene_quelle, darf_rechnen=lambda: (True, "frei"),
        verarbeite=abholer.verarbeiter(out_wurzel=tmp_path / "aus" if mit_wurzel else None, **attrappen))
    assert bericht["verarbeitet"] == 1, bericht["ergebnisse"]
    assert (tmp_path / "bilder").exists() is not mit_wurzel
    assert mit_wurzel or (tmp_path / "bilder" / "s").is_dir()


@pytest.mark.parametrize("wohin", ["fremd", "im-kreis"])
def test_auch_am_ort_des_bestellers_ist_ein_kameraordner_kein_verweis(tmp_path, monkeypatch, wohin):
    """Die Prüfung am Anfang sieht nur den Auftragsordner. ``out_dir`` liegt woanders."""
    ablage, fremd = tmp_path / "eigene", tmp_path / "fremd"
    fremd.mkdir()
    (tmp_path / "bilder").mkdir()
    (tmp_path / "bilder" / "s").symlink_to(fremd if wohin == "fremd" else tmp_path / "bilder" / "s")
    monkeypatch.setenv(werkzeuge.UMGEBUNG_JOBS, str(ablage))
    glb = tmp_path / "modell.glb"
    glb.write_bytes(_minimale_glb())
    bestellt = werkzeuge.enqueue_render({
        "glb_path": str(glb), "up_axis": "Y", "bbox": [[0, 0, 0], [20, 15, 10]],
        "out_dir": str(tmp_path / "bilder"), "approval_token": jobs.TOKEN_PRAEFIX + "TEST"})
    assert bestellt["error"] is None, bestellt
    _, attrappen = _kette()
    bericht = abholer.durchgang(ablage, quelle=eigene_quelle, darf_rechnen=lambda: (True, "frei"),
                                verarbeite=abholer.verarbeiter(**attrappen))
    assert bericht["fehler"] == 1, bericht["ergebnisse"]
    assert wohin == "im-kreis" or "Kamera" in bericht["ergebnisse"][0]["grund"], bericht["ergebnisse"]
    assert not list(fremd.iterdir())


# ── dieselbe Bauart im ganzen Quelltext ───────────────────────────────────────────────

#: Zwischendatei mit festem Namen, dann umbenannt: Wer dort schreiben darf, legt vorher einen Verweis hin.
#: Diese Orte gehören nur dem Besitzer; in einem Auftrag oder einer Mappe liegt keiner davon.
FESTER_NAME = {
    ("oberflaeche/server.py", "erneuere_kennwort"): "Kennwortdatei des Dienstes",
    ("src/aiimaging/geraetebuch.py", "schreibe"): "Gerätebuch in den Einstellungen",
    ("src/aiimaging/bausteine.py", "lade"): "Ordner der Bausteine",
    ("src/aiimaging/bausteine.py", "hole_material"): "Ordner der Bausteine",
    ("src/aiimaging/bausteine.py", "umgebungsdatei"): "Einrichtung",
    ("src/aiimaging/gewichte_abruf.py", "_stand_schreiben"): "Ordner der Bildmodelle",
    ("src/aiimaging/gewichte_abruf.py", "_lade_ab"): "Ordner der Bildmodelle",
    ("src/aiimaging/gewichte_abruf.py", "_hole"): "Ordner der Bildmodelle",
    ("src/aiimaging/umfeld.py", "_schreibe"): "Zwischenspeicher des Umfelds",
    ("tools/abholen.py", "melde_fehlende_ablagen"): "Merkdatei des Abholers",
    ("src/aiimaging/abholer.py", "_ersetze_pulsdatei"): "in der Ablage, nicht im Auftrag; ein Verweis geht vorher weg",
    ("src/aiimaging/runners/ifc_neutral_runner.py", "neutralisieren"): "Werkzeug auf der Kommandozeile, Ziel nennt der Besitzer",
    ("src/aiimaging/arbeitsgang.py", "_setze_ein"): "der Name kommt aus ersetze_modell, dort mit Kennung",
    ("src/aiimaging/arbeitsgang.py", "_lege_daneben"): "ein liegengebliebener Verweis geht vorher weg (_hole_abgebrochenes_zurueck)",
    ("src/aiimaging/arbeitsgang.py", "_hole_abgebrochenes_zurueck"): "benennt nur um, schreibt nichts hinein",
    ("src/aiimaging/modellladen.py", "_lege_beiseite"): "benennt nur um, schreibt nichts hinein",
    ("src/aiimaging/modellladen.py", "_lege_zurueck"): "benennt nur um, schreibt nichts hinein",
    ("src/aiimaging/modellladen.py", "lade"): "neuer Ordner, oder angefangen() lehnt Verweise darin vorher ab",
    ("src/aiimaging/bausteine.py", "_alten_weglegen"): "Ordner der Bausteine",
    ("src/aiimaging/bausteine.py", "_beiseite"): "Ordner der Bausteine",
    ("src/aiimaging/bausteine.py", "_einsetzen"): "Ordner der Bausteine",
    ("src/aiimaging/bausteine.py", "_pfade_nachfuehren"): "Ordner der Bausteine",
    ("src/aiimaging/bausteine.py", "rhino_aufraeumen"): "Ordner der Bausteine",
}


def _umbenennungen(baum):
    """(Funktion, ihr Text) für jedes Umbenennen: ``os.replace``, ``os.rename``, ``shutil.move``, ``pfad.replace``."""
    def geh(knoten, funktion):
        for kind in ast.iter_child_nodes(knoten):
            hier = kind if isinstance(kind, (ast.FunctionDef, ast.AsyncFunctionDef)) else funktion
            if isinstance(kind, ast.Call) and isinstance(kind.func, ast.Attribute):
                von = kind.func.value.id if isinstance(kind.func.value, ast.Name) else ""
                if (kind.func.attr in ("replace", "rename", "move") and von != "dataclasses"
                        and (von in ("os", "shutil") or len(kind.args) == 1)):
                    yield funktion
            yield from geh(kind, hier)
    yield from geh(baum, None)


def test_keine_neue_zwischendatei_mit_festem_namen():
    fest = set()
    for ordner in ("src", "oberflaeche", "tools"):
        for datei in sorted((WURZEL / ordner).rglob("*.py")):
            for funktion in _umbenennungen(ast.parse(datei.read_text(encoding="utf-8"))):
                text = ast.unparse(funktion) if funktion else ""
                if not any(w in text for w in ("mkstemp", "mkdtemp", "TemporaryDirectory", "token_hex", "urandom")):
                    fest.add((datei.relative_to(WURZEL).as_posix(), getattr(funktion, "name", "")))
    assert fest == set(FESTER_NAME), "neu: mit bruecke.ersetze schreiben, oder begründen, warum nur der Besitzer herankommt"


def test_die_suche_findet_die_bauart():
    schlecht = "def f(ziel):\n    t = ziel.with_suffix('.neu')\n    t.write_text('x')\n    t.replace(ziel)\n"
    assert [f.name for f in _umbenennungen(ast.parse(schlecht))] == ["f"]
    assert not list(_umbenennungen(ast.parse("def f(a):\n    return a.replace('x', 'y')\n")))


def test_der_puls_folgt_keinem_bereitliegenden_verweis(tmp_path):
    fremd, ablage = tmp_path / "fremd", tmp_path / "ablage"
    ablage.mkdir()
    fremd.write_bytes(b"meins")
    (ablage / f"{abholer.DATEI_PULS}.{os.getpid()}.schreibt").symlink_to(fremd)
    abholer.durchgang(ablage, darf_rechnen=lambda: (True, "frei"), verarbeite=lambda _: {})
    assert fremd.read_bytes() == b"meins" and not (ablage / abholer.DATEI_PULS).is_symlink()


def test_der_graph_der_mappe_folgt_keinem_verweis(tmp_path):
    fremd, mappe = tmp_path / "fremd", tmp_path / "mappe"
    mappe.mkdir()
    fremd.write_bytes(b"meins")
    for name in (knotenweg.GRAPH_DATEI, Path(knotenweg.GRAPH_DATEI).with_suffix(".json.neu").name):
        (mappe / name).unlink(missing_ok=True)
        (mappe / name).symlink_to(fremd)
        with contextlib.suppress(knotenweg.KnotenwegError):
            knotenweg.schreibe_graph(mappe, [], stand=knotenweg.graph_stand(mappe))
        assert fremd.read_bytes() == b"meins"


def test_das_neue_modell_geht_durch_keinen_bereitliegenden_verweis(tmp_path, monkeypatch):
    fremd, mappe, modell = tmp_path / "fremd", tmp_path / "mappe", tmp_path / "haus.obj"
    fremd.write_bytes(b"meins")
    modell.write_text("v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n")

    def importiere(quelle, ziel, **_):
        Path(ziel).write_bytes(_minimale_glb())
        return {"status": "ok", "glb_path": str(ziel), "weg": "blender", "format": "OBJ", "treue": None,
                "hinweise": [], "bericht": {"up_axis": "Y"}}
    monkeypatch.setattr(arbeitsgang.importeur, "importiere", importiere)
    arbeitsgang.lege_an(mappe, modell)
    (mappe / arbeitsgang.ZWISCHEN_GLB).symlink_to(fremd)
    assert arbeitsgang.ersetze_modell(mappe, modell)["ersetzt"]
    assert fremd.read_bytes() == b"meins" and not (mappe / "modell.glb").is_symlink()
