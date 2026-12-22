"""A1435 «Ersetzen räumt nichts weg»: Beim Ersetzen bleibt das bisherige Modell immer erhalten.

Fund aus A1423: Liegt das Modell als ``modell.glb`` in der Mappe selbst (angelegt über den Pfad), räumte
«Neue Fassung» es weg, denn dorthin gehört sonst die umgewandelte glb. Und scheiterte erst das
Speichern, war die alte glb schon fort, während der Satz «Nichts ist geändert» sagte.

Der erste Fall fährt gegen den echten ``server.py``. Synthetische Geometrie (Regel 3).
"""
from __future__ import annotations

import errno
import json
import os
import shutil
import urllib.parse

import pytest

from aiimaging import arbeitsgang, modellladen, projekt
from test_a0851_klick_zum_bild import _Flaeche, server_modul  # noqa: F401
from test_a1339_gleicher_name import _antworte, _frage, _lade, _ruf, _stand
from test_modell_laden import ZWEI_TEILE, IfcAttrappe, _glb, _ifc_bytes, start  # noqa: F401

ALT, NEU = _glb(), _glb(ZWEI_TEILE)
VOLL = OSError(errno.ENOSPC, "No space left on device")


def _abzug(mappe) -> dict:
    return {str(d.relative_to(mappe)): d.read_bytes() for d in mappe.rglob("*") if d.is_file()}


def _fruehere(mappe) -> bytes:
    """Die Datei, auf die der Verlauf für die vorige Fassung zeigt."""
    return projekt.loese_pfad(projekt.oeffne(mappe)["projekt"]["modell_fassungen"][-1]["pfad"],
                              mappe).read_bytes()


@pytest.fixture
def mappe(start):
    """Angelegt über den Pfad, mit dem Modell in der Mappe selbst."""
    ort = start.parent / "modell"
    ort.mkdir()
    (ort / "modell.glb").write_bytes(ALT)
    arbeitsgang.lege_an(ort, ort / "modell.glb")
    return ort


def _aendere(mappe, tu) -> None:
    p = projekt.oeffne(mappe)["projekt"]
    tu(p)
    projekt.speichere(p, mappe)


@pytest.fixture
def neu(tmp_path):
    datei = tmp_path / "neu" / "haus.glb"
    datei.parent.mkdir()
    datei.write_bytes(NEU)
    return datei


# ---------------------------------------------------------------- 1: es bleibt, vollständig

def test_ueber_die_flaeche_ersetzt_bleibt_das_alte_modell_in_der_mappe(server_modul, start):
    mappe = start.parent / "modell"
    mappe.mkdir()
    (mappe / "modell.glb").write_bytes(ALT)
    with _Flaeche(server_modul, start) as adresse:
        code, d = _ruf(adresse, "api/anlegen", json.dumps(
            {"ordner": str(mappe), "modell": str(mappe / "modell.glb")}).encode(),
            {"Content-Type": "application/json"})
        assert code == 200, d
        assert _ruf(adresse, "api/projekt?ordner=" + urllib.parse.quote(str(mappe)))[0] == 200
        _lade(adresse, NEU, "modell.glb")
        assert _frage(adresse)["mappe"] == "modell"
        assert _antworte(adresse, "neue_fassung")[0] == 202
        laden = _stand(adresse)["laden"]
    assert (laden["stand"], laden["fassung"]) == ("geladen", 2), laden
    assert (mappe / "quelle" / "f1" / "modell.glb").read_bytes() == ALT == _fruehere(mappe)
    assert (mappe / "quelle" / "f2" / "modell.glb").read_bytes() == NEU
    assert projekt.oeffne(mappe)["modell_stand"] == projekt.MODELL_UNVERAENDERT
    assert not (mappe / "modell.glb").exists(), "dort läge ein Modell, das nicht das der Mappe ist"


def test_auch_wenn_eine_umgewandelte_glb_an_seinen_ort_kommt(mappe, tmp_path, monkeypatch):
    IfcAttrappe(monkeypatch, ZWEI_TEILE)
    ifc = tmp_path / "haus.ifc"
    ifc.write_bytes(_ifc_bytes(tmp_path))
    aus = arbeitsgang.ersetze_modell(mappe, ifc)
    assert aus["ersetzt"] and _fruehere(mappe) == ALT
    assert (mappe / "modell.glb").read_bytes() == NEU
    p = projekt.oeffne(mappe)["projekt"]
    assert p["import"]["glb"] == "modell.glb" and p["import"]["glb_abdruck"]["summe"]
    assert projekt.glb_stand(p, mappe) == projekt.glb_stand(aus["projekt"], mappe)
    assert sorted(_abzug(mappe)) == ["modell.glb", "projekt.json", "quelle/f1/modell.glb"]


def test_wer_dieselbe_stelle_neu_beschreibt_verliert_das_neue_nicht(mappe):
    """Das neue Modell liegt selbst als modell.glb in der Mappe: Es ist nicht überzählig."""
    (mappe / "modell.glb").write_bytes(NEU)
    assert arbeitsgang.ersetze_modell(mappe, mappe / "modell.glb")["ersetzt"]
    assert (mappe / "modell.glb").read_bytes() == NEU


def test_dieselbe_datei_noch_einmal_der_verlauf_zeigt_nicht_ins_leere(mappe, start):
    (mappe / "quelle" / "f1").mkdir(parents=True)
    (mappe / "quelle" / "f1" / "notiz.txt").write_text("von mir")
    assert modellladen.lade(start, "modell.glb", ALT)["fassung"] == 2
    assert _fruehere(mappe) == ALT and (mappe / "quelle" / "f1" / "notiz.txt").exists()
    (mappe / "quelle" / "f2" / "plan.pdf").write_text("von mir")
    assert modellladen.lade(start, "modell.glb", ALT)["fassung"] == 3
    fassungen = projekt.oeffne(mappe)["projekt"]["modell_fassungen"]
    assert all(v["gleicher_inhalt_wie_die_naechste"] for v in fassungen)
    assert [projekt.loese_pfad(v["pfad"], mappe).read_bytes() for v in fassungen] == [ALT, ALT]
    assert sorted(_abzug(mappe)) == ["projekt.json", "quelle/f1/notiz.txt", "quelle/f2/plan.pdf",
                                      "quelle/f3/modell.glb"]


def test_eine_von_hand_ersetzte_glb_bleibt_auch_beim_gleichen_inhalt(mappe, start):
    """Gleich ist der Inhalt nur nach dem Abdruck in der Mappe; dort liegt inzwischen eine andere."""
    (mappe / "modell.glb").write_bytes(NEU)
    assert modellladen.lade(start, "modell.glb", ALT)["fassung"] == 2
    assert _fruehere(mappe) == NEU


@pytest.mark.parametrize("neues", ["glb", "ifc"])
@pytest.mark.parametrize("lage", ["pfad-ins-leere", "ohne-import"])
def test_auch_wenn_die_mappe_es_nicht_mehr_genau_weiss(mappe, tmp_path, monkeypatch, neu, lage, neues):
    IfcAttrappe(monkeypatch, ZWEI_TEILE)
    if neues == "ifc":
        neu = tmp_path / "haus.ifc"
        neu.write_bytes(_ifc_bytes(tmp_path))
    _aendere(mappe, lambda p: p["modell"].update(pfad="weg/modell.glb") if lage == "pfad-ins-leere"
             else p.pop("import"))
    arbeitsgang.ersetze_modell(mappe, neu)
    assert ALT in _abzug(mappe).values()


def test_auch_der_verlauf_vor_der_letzten_fassung_zeigt_auf_die_kopie(mappe, tmp_path, monkeypatch, neu):
    """Ohne Eintrag ``import`` bleibt modell.glb beim ersten Ersetzen liegen, beim zweiten nicht."""
    IfcAttrappe(monkeypatch, ZWEI_TEILE)
    _aendere(mappe, lambda p: p.pop("import"))
    arbeitsgang.ersetze_modell(mappe, neu)
    ifc = tmp_path / "haus.ifc"
    ifc.write_bytes(_ifc_bytes(tmp_path))
    arbeitsgang.ersetze_modell(mappe, ifc)
    erste = projekt.oeffne(mappe)["projekt"]["modell_fassungen"][0]
    assert projekt.loese_pfad(erste["pfad"], mappe).read_bytes() == ALT


def test_dieselbe_datei_geladen_die_datei_ausserhalb_der_mappe_bleibt(start, tmp_path):
    draussen = tmp_path / "vorlagen" / "Startbau.glb"
    assert modellladen.lade(start, "Startbau.glb", ALT)["fassung"] == 2
    assert draussen.read_bytes() == ALT == _fruehere(start)


def test_eine_von_hand_ersetzte_umwandlung_bleibt(start, tmp_path, monkeypatch, neu):
    attrappe = IfcAttrappe(monkeypatch)
    mappe = modellladen.lade(start, "haus.ifc", _ifc_bytes(tmp_path))["mappe"]
    von_hand = _glb(ZWEI_TEILE[:1])
    (mappe / "modell.glb").write_bytes(von_hand)
    assert von_hand != attrappe.glb
    arbeitsgang.ersetze_modell(mappe, neu)
    assert von_hand in _abzug(mappe).values()


# ---------------------------------------------------------------- 2: gelingt es nicht, wird nicht ersetzt

@pytest.mark.parametrize("fehler,wort", [
    (VOLL, "kein Speicherplatz mehr frei"),
    (OSError(errno.EDQUOT, "Disk quota exceeded"), "kein Speicherplatz mehr frei"),
    (PermissionError(errno.EACCES, "Permission denied"), "beschreibbar"),
    (None, "beschreibbar"),
], ids=["volle-platte", "kontingent", "kein-schreibrecht", "halbe-kopie"])
def test_laesst_es_sich_nicht_aufbewahren_wird_nicht_ersetzt(mappe, start, monkeypatch, fehler, wort):
    def kopiere(quelle, ziel, *_):
        ziel.write(ALT[:100])
        if fehler:
            raise fehler

    vorher = _abzug(mappe)
    monkeypatch.setattr(shutil, "copyfileobj", kopiere)
    for _ in range(3):                                  # Reste sperrten sonst den nächsten Versuch
        laden = modellladen.lade(start, "modell.glb", NEU)
        assert laden["stand"] == "fehler" and _abzug(mappe) == vorher
        assert not list((mappe / "quelle").glob("*"))
        assert "bisherige Modell" in laden["satz"] and wort in laden["satz"], laden["satz"]
        assert "Nichts ist geändert" in laden["satz"] and str(mappe) not in laden["satz"]
    monkeypatch.undo()
    assert modellladen.lade(start, "modell.glb", NEU)["fassung"] == 2 and _fruehere(mappe) == ALT


class _MitBericht(IfcAttrappe):
    """Schreibt wie der echte Weg noch etwas neben die glb."""

    def umwandlung(self, quelle, ziel, **kw):
        ziel = str(ziel)
        with open(ziel.removesuffix(".glb") + ".bericht.json", "wb") as d:
            d.write(b"%d" % len(self.glb))
        return super().umwandlung(quelle, ziel, **kw)


def _ifc_mappe(start, ifc, monkeypatch):
    attrappe = _MitBericht(monkeypatch)
    mappe = modellladen.lade(start, "haus.ifc", ifc)["mappe"]
    attrappe.glb = NEU
    return mappe


def test_der_bericht_neben_der_glb_geht_mit(start, tmp_path, monkeypatch):
    ifc = _ifc_bytes(tmp_path)
    mappe = _ifc_mappe(start, ifc, monkeypatch)
    assert (mappe / "modell.bericht.json").read_bytes() == b"%d" % len(ALT)
    modellladen.lade(start, "haus.ifc", ifc + b"\n")
    assert (mappe / "modell.glb").read_bytes() == NEU
    assert (mappe / "modell.bericht.json").read_bytes() == b"%d" % len(NEU)
    assert not list(mappe.glob(".modell*"))


def test_klemmt_das_aufraeumen_nach_dem_speichern_ist_trotzdem_ersetzt(mappe, neu, monkeypatch):
    def unlink(pfad, **_):
        raise PermissionError(errno.EACCES, "in use")

    with monkeypatch.context() as m:
        m.setattr(type(mappe), "unlink", unlink)
        assert arbeitsgang._setze_ein(
            projekt.oeffne(mappe)["projekt"], mappe, neu,
            {**projekt.oeffne(mappe)["projekt"]["import"], "glb_path": str(neu)}, None, None)
    assert projekt.modellfassung(projekt.oeffne(mappe)["projekt"]) == 2 and _fruehere(mappe) == ALT


def test_klemmt_auch_das_zuruecknehmen_bleibt_der_erste_grund_und_die_kopie(
        mappe, tmp_path, monkeypatch):
    _MitBericht(monkeypatch, ZWEI_TEILE)
    ifc = tmp_path / "haus.ifc"
    ifc.write_bytes(_ifc_bytes(tmp_path))
    ersetze = arbeitsgang.os.replace

    def klemmt(von, nach):
        if ".modell-vorig" in str(von):
            raise PermissionError(errno.EACCES, "in use")
        ersetze(von, nach)

    def voll(*_):
        raise VOLL

    monkeypatch.setattr(arbeitsgang.os, "replace", klemmt)
    monkeypatch.setattr(projekt, "speichere", voll)
    with pytest.raises(OSError) as fehler:
        arbeitsgang.ersetze_modell(mappe, ifc)
    assert fehler.value.errno == errno.ENOSPC
    assert (mappe / "quelle" / "f1" / "modell.glb").read_bytes() == ALT
    assert not (mappe / "modell.bericht.json").exists()


@pytest.mark.parametrize("neues", ["glb", "ifc"])
@pytest.mark.parametrize("altes", ["glb", "glb-ausserhalb", "ifc"])
@pytest.mark.parametrize("grund", ["volle-platte", "anderes-fenster"])
def test_scheitert_erst_das_speichern_ist_die_mappe_wie_vorher(
        mappe, start, tmp_path, monkeypatch, altes, neues, grund):
    attrappe = _MitBericht(monkeypatch)
    ifc = _ifc_bytes(tmp_path)
    if altes == "ifc":
        mappe = modellladen.lade(start, "haus.ifc", ifc)["mappe"]
    elif altes == "glb-ausserhalb":
        mappe = start
    quelle = tmp_path / f"neu.{neues}"
    quelle.write_bytes(NEU if neues == "glb" else ifc)
    attrappe.glb = NEU
    vorher = _abzug(mappe)
    echt = projekt.speichere

    def speichere(p, wurzel):
        if grund == "volle-platte":
            raise VOLL
        anderes = projekt.oeffne(wurzel)["projekt"]     # hat inzwischen eine Einstellung gespeichert
        anderes["einstellungen"]["prompt"] = "Abend"
        echt(anderes, wurzel)
        return echt(p, wurzel)

    monkeypatch.setattr(projekt, "speichere", speichere)
    with pytest.raises((OSError, projekt.ProjektKollision)):
        arbeitsgang.ersetze_modell(mappe, quelle)
    nachher = _abzug(mappe)
    if grund == "anderes-fenster":
        assert json.loads(nachher.pop("projekt.json"))["einstellungen"]["prompt"] == "Abend"
        vorher.pop("projekt.json")
    assert nachher == vorher
    assert (mappe / "quelle").exists() == (altes == "ifc")       # auch kein leerer Ordner


# ---------------------------------------------------------------- 3: nichts wird überschrieben

def test_ein_altes_modell_gleichen_namens_wird_nicht_ueberschrieben(mappe, neu):
    for ordner in ("f1", "f1-2"):
        (mappe / "quelle" / ordner).mkdir(parents=True)
        (mappe / "quelle" / ordner / "modell.glb").write_bytes(ordner.encode())
    arbeitsgang.ersetze_modell(mappe, neu)
    assert _fruehere(mappe) == ALT
    assert [(mappe / "quelle" / o / "modell.glb").read_bytes() for o in ("f1", "f1-2")] == [b"f1", b"f1-2"]


@pytest.mark.parametrize("neues", [NEU, NEU[:200]], ids=["ersetzt", "abgelehnt"])
def test_die_neue_datei_ueberschreibt_nichts_in_quelle(mappe, start, neues):
    vorher = {f"quelle/{o}/modell.glb": o.encode() for o in ("f1", "f2", "f2-2")}
    for weg, inhalt in vorher.items():
        (mappe / weg).parent.mkdir(parents=True)
        (mappe / weg).write_bytes(inhalt)
    laden = modellladen.lade(start, "modell.glb", neues)
    assert laden["stand"] == ("geladen" if neues is NEU else "fehler"), laden
    nachher = _abzug(mappe)
    assert {w: nachher[w] for w in vorher} == vorher
    p = projekt.oeffne(mappe)["projekt"]
    assert projekt.loese_pfad(p["modell"]["pfad"], mappe).read_bytes() == (NEU if neues is NEU else ALT)
    assert ALT in nachher.values() and len(nachher) == (6 if neues is NEU else 5)


@pytest.mark.parametrize("neue_mappe", [False, True], ids=["ersetzen", "neue-mappe"])
def test_zwei_zugleich_der_abgewiesene_raeumt_nur_das_eigene(mappe, start, monkeypatch, neue_mappe):
    """Der zweite kommt, während der erste seine Datei schon abgelegt hat."""
    griff = "lege_an" if neue_mappe else "ersetze_modell"
    name, echt = ("neubau.glb" if neue_mappe else "modell.glb"), getattr(arbeitsgang, griff)
    ziel = start.parent / "neubau" if neue_mappe else mappe
    zweiter = []

    def erster(*args, **kw):
        monkeypatch.setattr(arbeitsgang, griff, abgewiesen)
        zweiter.append(modellladen.lade(start, name, NEU))
        return echt(*args, **kw)

    def abgewiesen(*_, **__):
        raise arbeitsgang.ArbeitsgangError("In dieser Mappe läuft schon eine Rechnung.")

    if neue_mappe:                                  # beide sahen den Namen noch frei
        monkeypatch.setattr(modellladen, "ziel_fuer", lambda *_, **__: (ziel, False))
    monkeypatch.setattr(arbeitsgang, griff, erster)
    laden = modellladen.lade(start, name, NEU)
    assert zweiter[0]["stand"] == "fehler" and laden["stand"] == "geladen", laden
    p = projekt.oeffne(ziel)["projekt"]
    assert projekt.loese_pfad(p["modell"]["pfad"], ziel).read_bytes() == NEU
    assert len(list((ziel / "quelle").iterdir())) == (1 if neue_mappe else 2)


@pytest.mark.parametrize("art", ["datei", "verweis-ins-leere"])
def test_taugt_quelle_nicht_als_ordner_aendert_sich_nichts(mappe, start, art):
    quelle = mappe / "quelle"
    quelle.write_text("von mir") if art == "datei" else quelle.symlink_to(mappe / "weg")
    vorher = _abzug(mappe)
    laden = modellladen.lade(start, "modell.glb", NEU)
    assert laden["stand"] == "fehler" and _abzug(mappe) == vorher and str(mappe) not in laden["satz"]
    assert os.path.lexists(quelle)


# ---------------------------------------------------------------- 4: sonst wie bisher

def test_ein_modell_ausserhalb_der_mappe_wird_nicht_kopiert(start, neu):
    vorher = projekt.oeffne(start)["projekt"]["modell"]["pfad"]
    arbeitsgang.ersetze_modell(start, neu)
    assert projekt.oeffne(start)["projekt"]["modell_fassungen"][-1]["pfad"] == vorher
    assert _fruehere(start) == ALT and not (start / "quelle").exists()


def test_auch_die_umgewandelte_glb_bleibt_neben_ihrer_ifc(start, tmp_path, monkeypatch, neu):
    IfcAttrappe(monkeypatch)
    ifc = _ifc_bytes(tmp_path)
    mappe = modellladen.lade(start, "haus.ifc", ifc)["mappe"]
    arbeitsgang.ersetze_modell(mappe, neu)
    abzug = _abzug(mappe)
    assert sorted(abzug) == ["projekt.json", "quelle/f1-2/modell.glb", "quelle/f1/haus.ifc"]
    assert _fruehere(mappe) == ifc and abzug["quelle/f1-2/modell.glb"] == ALT


def test_dieselbe_umwandlung_noch_einmal_braucht_keine_kopie(start, tmp_path, monkeypatch):
    IfcAttrappe(monkeypatch)
    ifc = _ifc_bytes(tmp_path)
    mappe = modellladen.lade(start, "haus.ifc", ifc)["mappe"]
    assert modellladen.lade(start, "haus.ifc", ifc)["fassung"] == 2
    assert sorted(_abzug(mappe)) == ["modell.glb", "projekt.json", "quelle/f2/haus.ifc"]


@pytest.mark.parametrize("ohne_hartverweis", [False, True], ids=["", "ohne-hartverweis"])
@pytest.mark.parametrize("scheitert", [False, True], ids=["ersetzt", "gescheitert"])
def test_modell_glb_ist_ein_verweis_nach_aussen(
        start, tmp_path, monkeypatch, scheitert, ohne_hartverweis):
    IfcAttrappe(monkeypatch, ZWEI_TEILE)
    fern, mappe, ifc = tmp_path / "fern.glb", start.parent / "modell", tmp_path / "haus.ifc"
    fern.write_bytes(ALT)
    ifc.write_bytes(_ifc_bytes(tmp_path))
    mappe.mkdir()
    (mappe / "modell.glb").symlink_to(fern)
    arbeitsgang.lege_an(mappe, mappe / "modell.glb")
    if ohne_hartverweis:
        def link(*_, **__):
            raise OSError(errno.EPERM, "Operation not permitted")
        monkeypatch.setattr(os, "link", link)
    if scheitert:
        def voll(*_):
            raise VOLL
        with monkeypatch.context() as m, pytest.raises(OSError):
            m.setattr(projekt, "speichere", voll)
            arbeitsgang.ersetze_modell(mappe, ifc)
        assert (mappe / "modell.glb").is_symlink() and sorted(_abzug(mappe)) == ["modell.glb", "projekt.json"]
    else:
        arbeitsgang.ersetze_modell(mappe, ifc)
        p = projekt.oeffne(mappe)["projekt"]
        assert p["import"]["glb"] == "modell.glb" and (mappe / "modell.glb").read_bytes() == NEU
        assert projekt.glb_stand(p, mappe)["stand"] == projekt.GLB_UNVERAENDERT
        assert (mappe / "quelle" / "f1" / "modell.glb").read_bytes() == ALT
    assert fern.read_bytes() == ALT


def test_in_keinem_augenblick_fehlt_die_glb(mappe, tmp_path, monkeypatch):
    IfcAttrappe(monkeypatch, ZWEI_TEILE)
    ifc = tmp_path / "haus.ifc"
    ifc.write_bytes(_ifc_bytes(tmp_path))
    ersetze, da = os.replace, []

    def replace(von, nach):
        da.append((mappe / "modell.glb").is_file())
        ersetze(von, nach)
        da.append((mappe / "modell.glb").is_file())

    monkeypatch.setattr(os, "replace", replace)
    arbeitsgang.ersetze_modell(mappe, ifc)
    assert len(da) >= 4 and all(da)
