"""A1445 «Ersetzen auch im Randfall»: Drei seltene Lagen beim Ersetzen enden sauber, und nach einem
harten Abbruch zeigt kein Eintrag im Verlauf auf einen fremden Inhalt."""
from __future__ import annotations

import errno
import json
import multiprocessing
import os
import shutil
import signal
from pathlib import Path

import pytest

from aiimaging import arbeitsgang, modellladen, projekt
from test_a1435_ersetzen_behaelt import (ALT, NEU, VOLL, ZWEI_TEILE, IfcAttrappe, _abzug,  # noqa: F401
                                         _glb, _ifc_bytes, mappe, start)

#: Zwei Umwandlungen, die weder dem alten noch dem neuen Modell gleichen.
HAUS, ANBAU = ((*ZWEI_TEILE, (name, (90.0, 0, 0), (91.0, breite, 1))) for name, breite in (("H", 1), ("A", 2)))


def _verlauf(ordner: Path) -> list[bytes]:
    """Der Inhalt jeder Fassung; jeder gehört zum Abdruck seines Eintrags."""
    p = projekt.oeffne(ordner)["projekt"]
    inhalte = []
    for v in [*(p.get("modell_fassungen") or []), p["modell"]]:
        datei = projekt.loese_pfad(v["pfad"], ordner)
        assert projekt.fingerabdruck(datei)["summe"] == v["abdruck"]["summe"], v["pfad"]
        inhalte.append(datei.read_bytes())
    assert projekt.glb_stand(p, ordner)["stand"] == projekt.GLB_UNVERAENDERT
    return inhalte


@pytest.fixture
def ifc(tmp_path, monkeypatch) -> Path:
    IfcAttrappe(monkeypatch, HAUS)
    datei = tmp_path / "haus.ifc"
    datei.write_bytes(_ifc_bytes(tmp_path))
    return datei


# ---------------------------------------------------------------- 1: ohne Hartverweise, Platte voll

def test_ohne_hartverweise_bleibt_keine_halbe_datei(mappe, ifc, monkeypatch):
    vorher = _abzug(mappe)
    echt = shutil.copyfileobj

    def link(*_, **__):
        raise OSError(errno.EPERM, "Operation not permitted")

    def copyfileobj(von, nach, *rest):
        if Path(nach.name).parent != mappe:
            return echt(von, nach, *rest)
        nach.write(ALT[:50])
        assert not list(mappe.glob(".modell-vorig-f1*")), "nach einem Abbruch gälte sie als ganz"
        raise VOLL

    monkeypatch.setattr(os, "link", link)
    monkeypatch.setattr(shutil, "copyfileobj", copyfileobj)
    with pytest.raises(OSError) as fehler:
        arbeitsgang.ersetze_modell(mappe, ifc)
    assert fehler.value.errno == errno.ENOSPC and _abzug(mappe) == vorher


# ---------------------------------------------------------------- 2: gespeichert, dann ein Fehler

@pytest.mark.parametrize("fehler", [OSError(errno.EIO, "Input/output error"), KeyboardInterrupt()],
                         ids=["laufwerk", "strg-c"])
def test_was_gespeichert_ist_wird_nicht_zurueckgenommen(mappe, ifc, monkeypatch, fehler):
    echt = projekt.speichere

    def speichere(p, wurzel):
        echt(p, wurzel)
        raise fehler

    with monkeypatch.context() as m:
        m.setattr(projekt, "speichere", speichere)
        if isinstance(fehler, OSError):
            ergebnis = arbeitsgang.ersetze_modell(mappe, ifc)
            assert ergebnis["ersetzt"] and ergebnis["pfad"] == mappe / "projekt.json"
            assert ergebnis["projekt"]["stand_nr"] == projekt.oeffne(mappe)["projekt"]["stand_nr"]
        else:
            with pytest.raises(KeyboardInterrupt):
                arbeitsgang.ersetze_modell(mappe, ifc)
    assert _verlauf(mappe) == [ALT, ifc.read_bytes()]
    assert not list(mappe.glob(".modell*"))


@pytest.mark.parametrize("weg", ["laden", "umgewandelt"])
def test_das_umbenennen_meldet_einen_fehler_und_hat_doch_gewirkt(mappe, start, ifc, monkeypatch, weg):
    """Netzlaufwerk: Die Antwort geht verloren, projekt.json ist trotzdem die neue."""
    echt, vorher = os.replace, projekt.oeffne(mappe)["projekt"]["stand_nr"]

    def replace(von, nach):
        echt(von, nach)
        if Path(nach).name == "projekt.json":
            monkeypatch.setattr(os, "replace", echt)
            raise OSError(errno.EIO, "Input/output error")

    monkeypatch.setattr(os, "replace", replace)
    if weg == "laden":
        laden = modellladen.lade(start, "modell.glb", NEU)
        assert laden["stand"] == "geladen" and laden["fassung"] == 2, laden
    else:
        projekt.speichere(arbeitsgang.ersetze_modell(mappe, ifc)["projekt"], mappe)   # zählt weiter
        assert projekt.oeffne(mappe)["projekt"]["stand_nr"] == vorher + 2
    assert _verlauf(mappe) == [ALT, NEU if weg == "laden" else ifc.read_bytes()]


def test_ein_anderes_fenster_ist_nicht_das_eigene_speichern(mappe, ifc, monkeypatch):
    echt = projekt.neue_fassung

    def neue_fassung(p, wurzel, modell):
        anderes = projekt.oeffne(mappe)["projekt"]
        projekt.speichere(anderes, mappe)
        return echt(p, wurzel, modell)

    monkeypatch.setattr(projekt, "neue_fassung", neue_fassung)
    with pytest.raises(projekt.ProjektKollision):
        arbeitsgang.ersetze_modell(mappe, ifc)
    assert _verlauf(mappe) == [ALT] and sorted(_abzug(mappe)) == ["modell.glb", "projekt.json"]


def test_laesst_sich_die_laufsperre_nicht_raeumen_gilt_das_ersetzen(mappe, start, monkeypatch, caplog):
    echt = Path.unlink

    def unlink(self, *args, **kw):
        if self.name == arbeitsgang.SPERRDATEI:
            raise OSError(errno.EIO, "Input/output error")
        return echt(self, *args, **kw)

    with monkeypatch.context() as m:
        m.setattr(Path, "unlink", unlink)
        laden = modellladen.lade(start, "modell.glb", NEU)
    assert laden["stand"] == "geladen" and _verlauf(mappe) == [ALT, NEU], laden
    assert "Laufsperre liess sich nicht wegräumen" in caplog.text
    assert modellladen.lade(start, "modell.glb", ALT)["stand"] == "geladen", "die Mappe bleibt nicht gesperrt"


@pytest.mark.parametrize("gewirkt", [True, False], ids=["gespeichert", "nicht-gespeichert"])
@pytest.mark.parametrize("weg", ["laden", "umgewandelt"])
def test_auch_das_nachsehen_scheitert_dann_wird_nichts_geraeumt(
        mappe, start, ifc, monkeypatch, gewirkt, weg):
    """Netzlaufwerk weg: Ob gespeichert ist, weiss niemand. Alles bleibt liegen."""
    echt, lies, weg_ist = os.replace, Path.read_text, []

    def replace(von, nach):
        if Path(nach).name != "projekt.json":
            return echt(von, nach)
        if gewirkt:
            echt(von, nach)
        weg_ist.append(1)
        raise OSError(errno.EIO, "Input/output error")

    def read_text(self, *args, **kw):
        if weg_ist and self.name == "projekt.json":
            raise OSError(errno.EIO, "Input/output error")
        return lies(self, *args, **kw)

    with monkeypatch.context() as m:
        m.setattr(os, "replace", replace)
        m.setattr(Path, "read_text", read_text)
        if weg == "laden":
            assert modellladen.lade(start, "modell.glb", NEU)["stand"] == "fehler"
        else:
            with pytest.raises(OSError):
                arbeitsgang.ersetze_modell(mappe, ifc)
    p = projekt.oeffne(mappe)["projekt"]
    assert projekt.modellfassung(p) == (2 if gewirkt else 1) and ALT in _abzug(mappe).values()
    if gewirkt:
        assert _verlauf(mappe) == [ALT, NEU if weg == "laden" else ifc.read_bytes()]
    dritte = start.parent / "dritte.glb"
    dritte.write_bytes(_glb(ANBAU))
    arbeitsgang.ersetze_modell(mappe, dritte)
    assert _verlauf(mappe)[0] == ALT and _verlauf(mappe)[-1] == _glb(ANBAU)
    assert not list(mappe.glob(".modell*"))


# ---------------------------------------------------------------- 3: zwei Prozesse in quelle/

def _lege_und_raeume(quelle, mal, fertig):
    fehler = 0
    for _ in range(mal):
        try:
            arbeitsgang.raeume_ordner(arbeitsgang.neuer_ordner(quelle, "f2"))
        except OSError:
            fehler += 1
    fertig.put(fehler)


def test_zwei_prozesse_legen_und_raeumen_zugleich(tmp_path):
    fertig = multiprocessing.Queue()
    beide = [multiprocessing.Process(target=_lege_und_raeume, args=(tmp_path / "quelle", 3000, fertig))
             for _ in range(2)]
    for prozess in beide:
        prozess.start()
    fehler = [fertig.get(timeout=120) for _ in beide]
    for prozess in beide:
        prozess.join()
    assert fehler == [0, 0]


@pytest.mark.parametrize("wann", ["vor-dem-ordner", "beim-nachsehen"])
def test_quelle_verschwindet_im_selben_augenblick(tmp_path, monkeypatch, wann):
    quelle, echt, offen = tmp_path / "quelle", Path.mkdir, [1]

    def mkdir(self, *args, **kw):
        if offen and wann == "vor-dem-ordner" and self.name == "f2":
            offen.clear()
            quelle.rmdir()
        if offen and wann == "beim-nachsehen" and self == quelle:
            offen.clear()
            raise FileExistsError(errno.EEXIST, "File exists")
        return echt(self, *args, **kw)

    monkeypatch.setattr(Path, "mkdir", mkdir)
    assert arbeitsgang.neuer_ordner(quelle, "f2") == quelle / "f2"
    assert not offen and (quelle / "f2").is_dir()


def test_laesst_sich_nichts_anlegen_endet_es_mit_einem_fehler(tmp_path, monkeypatch):
    monkeypatch.setattr(arbeitsgang, "_ANLEGEVERSUCHE", 5)
    echt = Path.mkdir

    def mkdir(self, *args, **kw):
        if self.name == "f2":
            raise FileNotFoundError(errno.ENOENT, "No such file or directory")
        return echt(self, *args, **kw)

    monkeypatch.setattr(Path, "mkdir", mkdir)
    with pytest.raises(OSError):
        arbeitsgang.neuer_ordner(tmp_path / "quelle", "f2")


# ---------------------------------------------------------------- 4: harter Abbruch vor dem Speichern

VORIG = ".modell-vorig-f1.glb"
VORIG_MIT_SPERRE = ".modell-vorig-f1-????????.glb"


def _brich_ab(ordner: Path, modell: Path) -> None:
    """Ersetzen in einem eigenen Prozess, hart beendet genau vor dem Speichern."""
    def lauf():
        projekt.speichere = lambda *_: os.kill(os.getpid(), signal.SIGKILL)
        arbeitsgang.ersetze_modell(ordner, modell)

    prozess = multiprocessing.get_context("fork").Process(target=lauf)
    prozess.start()
    prozess.join(60)
    assert prozess.exitcode == -signal.SIGKILL and list(ordner.glob(VORIG_MIT_SPERRE))


def _lehne_ab(monkeypatch) -> None:
    monkeypatch.setattr(arbeitsgang.importeur, "importiere",
                        lambda *_, **__: {"status": "abgelehnt", "grund": "leer"})


@pytest.fixture
def ifc_mappe(start, monkeypatch, ifc) -> Path:
    """Das Modell ist die IFC in quelle/, die glb ihre Umwandlung (HAUS); die nächste wird ANBAU."""
    ordner = modellladen.lade(start, "haus.ifc", ifc.read_bytes())["mappe"]
    IfcAttrappe(monkeypatch, ANBAU)
    return ordner


@pytest.mark.parametrize("danach", ["neue", "bisherige", "andere"])
def test_nach_dem_abbruch_stimmt_der_verlauf(mappe, start, ifc, danach):
    _brich_ab(mappe, ifc)
    assert "abgebrochen" in projekt.oeffne(mappe)["modell_grund"]
    if danach == "neue":
        arbeitsgang.ersetze_modell(mappe, ifc)
    else:
        laden = modellladen.lade(start, "modell.glb", NEU if danach == "andere" else ALT)
        assert laden["stand"] == "geladen" and laden["mappe"] == mappe, laden
    neu = {"neue": ifc.read_bytes(), "bisherige": ALT, "andere": NEU}[danach]
    assert _verlauf(mappe) == [ALT, neu]
    assert projekt.oeffne(mappe)["modell_stand"] == projekt.MODELL_UNVERAENDERT
    assert not list(mappe.glob(".modell*"))


@pytest.mark.parametrize("danach", ["neue", "bisherige"])
def test_eine_ifc_mappe_rechnet_nach_dem_abbruch_nicht_mit_der_falschen_glb(
        ifc_mappe, start, monkeypatch, ifc, danach):
    p = projekt.oeffne(ifc_mappe)["projekt"]
    (ifc_mappe / "bild.png").write_bytes(b"bild")
    projekt.vermerke_bild(p, bild="bild.png", schicht="ai-imaging-layer", urteil=True, score=.95, schwelle=.8)
    projekt.speichere(p, ifc_mappe)
    bilder = projekt.oeffne(ifc_mappe)["projekt"]["bilder"]
    _brich_ab(ifc_mappe, ifc)
    auf = projekt.oeffne(ifc_mappe)
    assert auf["modell_stand"] == projekt.MODELL_VERAENDERT and str(ifc_mappe) not in auf["modell_grund"]
    with pytest.raises(arbeitsgang.ArbeitsgangError, match="abgebrochen"):
        arbeitsgang.rechne(ifc_mappe)

    if danach == "bisherige":
        IfcAttrappe(monkeypatch, HAUS)
    laden = modellladen.lade(start, "haus.ifc", ifc.read_bytes())
    assert laden["stand"] == "geladen" and laden["mappe"] == ifc_mappe, laden
    auf = projekt.oeffne(ifc_mappe)
    assert auf["modell_stand"] == projekt.MODELL_UNVERAENDERT and auf["projekt"]["bilder"] == bilder
    assert auf["projekt"]["modell_fassungen"][0]["bilder_bis_dahin"] == 1
    assert (ifc_mappe / "modell.glb").read_bytes() == _glb(ANBAU if danach == "neue" else HAUS)
    assert _glb(HAUS) in _abzug(ifc_mappe).values()


@pytest.mark.parametrize("abdruck", ["da", "fehlt", "falsch-nachgetragen"])
def test_auch_wenn_die_naechste_datei_abgelehnt_wird_ist_die_alte_glb_zurueck(
        ifc_mappe, monkeypatch, ifc, abdruck):
    if abdruck != "da":                                     # eine Mappe von vor A0004
        p = projekt.oeffne(ifc_mappe)["projekt"]
        assert p["import"].pop("glb_abdruck")
        (ifc_mappe / "projekt.json").write_text(json.dumps(p))
    _brich_ab(ifc_mappe, ifc)
    if abdruck == "falsch-nachgetragen":                    # etwa die Mappe umbenannt
        projekt.speichere(projekt.oeffne(ifc_mappe)["projekt"], ifc_mappe)
    assert projekt.oeffne(ifc_mappe)["modell_stand"] == projekt.MODELL_VERAENDERT
    _lehne_ab(monkeypatch)
    assert not arbeitsgang.ersetze_modell(ifc_mappe, ifc)["ersetzt"]
    auf = projekt.oeffne(ifc_mappe)
    assert (ifc_mappe / "modell.glb").read_bytes() == _glb(HAUS) and not list(ifc_mappe.glob(".modell*"))
    assert auf["modell_stand"] == projekt.MODELL_UNVERAENDERT
    assert projekt.glb_stand(auf["projekt"], ifc_mappe)["stand"] != projekt.GLB_GEAENDERT


def test_scheitert_das_zurueckholen_holt_es_der_naechste_versuch_nach(ifc_mappe, monkeypatch, ifc):
    p = projekt.oeffne(ifc_mappe)["projekt"]
    p["import"].pop("glb_abdruck")
    (ifc_mappe / "projekt.json").write_text(json.dumps(p))
    _brich_ab(ifc_mappe, ifc)
    projekt.speichere(projekt.oeffne(ifc_mappe)["projekt"], ifc_mappe)          # trägt falsch nach

    def voll(*_):
        raise VOLL

    with monkeypatch.context() as m, pytest.raises(OSError):
        m.setattr(projekt, "speichere", voll)
        arbeitsgang.ersetze_modell(ifc_mappe, ifc)
    assert projekt.oeffne(ifc_mappe)["modell_stand"] == projekt.MODELL_VERAENDERT
    _lehne_ab(monkeypatch)
    arbeitsgang.ersetze_modell(ifc_mappe, ifc)
    auf = projekt.oeffne(ifc_mappe)
    assert (ifc_mappe / "modell.glb").read_bytes() == _glb(HAUS)
    assert auf["modell_stand"] == projekt.MODELL_UNVERAENDERT
    assert projekt.glb_stand(auf["projekt"], ifc_mappe)["stand"] == projekt.GLB_UNVERAENDERT


# ---------------------------------------------------------------- ein gesundes Ersetzen ist kein Abbruch

@pytest.mark.parametrize("marke", [True, False], ids=["", "ohne-laufmarke"])
def test_waehrend_ersetzt_wird_heisst_nichts_abgebrochen(ifc_mappe, monkeypatch, ifc, marke):
    """Geöffnet im engsten Augenblick: getauscht, noch nicht gespeichert."""
    if not marke:                                           # Netzlaufwerk: nur die Frist gilt
        monkeypatch.setattr(arbeitsgang, "_rechnerkennung", lambda: None)
    echt, gesehen = projekt.speichere, []

    def speichere(p, wurzel):
        gesehen.append((bool(list(ifc_mappe.glob(VORIG_MIT_SPERRE))), projekt.oeffne(ifc_mappe)["modell_stand"]))
        return echt(p, wurzel)

    monkeypatch.setattr(projekt, "speichere", speichere)
    arbeitsgang.ersetze_modell(ifc_mappe, ifc)
    assert gesehen == [(True, projekt.MODELL_UNVERAENDERT)]


def test_wird_es_waehrend_des_oeffnens_fertig_ist_es_auch_kein_abbruch(ifc_mappe, monkeypatch, ifc):
    _brich_ab(ifc_mappe, ifc)

    def laeuft(wurzel, rest):
        rest.unlink()                                       # eben fertig: Rest weg, Sperre weg
        return False

    monkeypatch.setattr(arbeitsgang, "ersetzen_laeuft", laeuft)
    assert projekt.oeffne(ifc_mappe)["modell_stand"] == projekt.MODELL_UNVERAENDERT


@pytest.mark.parametrize("fehler", ["kollision", "laufwerk"])
def test_die_fassung_eines_anderen_ist_nicht_die_eigene(mappe, start, ifc, monkeypatch, fehler):
    """Die Laufsperre hielt nicht, und der andere hat zuerst seine Fassung 2 gespeichert."""
    echt, dran = arbeitsgang._setze_ein, []
    fremd = start.parent / "fremd.glb"
    fremd.write_bytes(NEU)

    def setze_ein(p, wurzel, *rest):
        if not dran:
            dran.append(1)
            (mappe / arbeitsgang.SPERRDATEI).unlink()
            arbeitsgang.ersetze_modell(mappe, fremd)
            if fehler == "laufwerk":
                def speichere(*_):
                    raise OSError(errno.EIO, "Input/output error")
                monkeypatch.setattr(projekt, "speichere", speichere)
        return echt(p, wurzel, *rest)

    monkeypatch.setattr(arbeitsgang, "_setze_ein", setze_ein)
    with pytest.raises(projekt.ProjektKollision if fehler == "kollision" else OSError):
        arbeitsgang.ersetze_modell(mappe, ifc)
    p = projekt.oeffne(mappe)["projekt"]
    assert projekt.modellfassung(p) == 2 and p["modell"]["pfad"].endswith("fremd.glb")
    assert ALT in _abzug(mappe).values()


def test_eine_vorher_von_hand_geaenderte_glb_kommt_auch_zurueck(ifc_mappe, monkeypatch, ifc):
    (ifc_mappe / "modell.glb").write_bytes(NEU)
    _brich_ab(ifc_mappe, ifc)
    _lehne_ab(monkeypatch)
    arbeitsgang.ersetze_modell(ifc_mappe, ifc)
    assert (ifc_mappe / "modell.glb").read_bytes() == NEU
    p = projekt.oeffne(ifc_mappe)["projekt"]
    assert projekt.glb_stand(p, ifc_mappe)["stand"] == projekt.GLB_GEAENDERT, "sie ist weiter von Hand"


def test_was_nach_dem_abbruch_von_hand_kam_bleibt(mappe, start, ifc):
    _brich_ab(mappe, ifc)
    (mappe / "modell.glb").unlink()
    (mappe / "modell.glb").write_bytes(_glb(ANBAU))
    assert modellladen.lade(start, "modell.glb", NEU)["stand"] == "geladen"
    assert _verlauf(mappe) == [ALT, NEU] and _glb(ANBAU) in _abzug(mappe).values()


def test_die_datei_am_ort_der_glb_laesst_sich_nach_dem_abbruch_laden(mappe, ifc):
    _brich_ab(mappe, ifc)
    arbeitsgang.ersetze_modell(mappe, mappe / "modell.glb")
    assert _verlauf(mappe) == [ALT, _glb(HAUS)] and not list(mappe.glob(".modell*"))


# ---------------------------------------------------------------- Reste, die nichts bedeuten

@pytest.mark.parametrize("rest", [VORIG, ".modell-vorig-f1-0a1b2c3d.glb", ".modell-vorig-teil.glb", ".modell-vorig.glb"])
def test_ein_blosser_rest_sperrt_die_mappe_nicht(mappe, start, rest):
    (mappe / rest).write_bytes(ALT if "-f1" in rest else ALT[:50])
    assert projekt.oeffne(mappe)["modell_stand"] == projekt.MODELL_UNVERAENDERT
    assert modellladen.lade(start, "modell.glb", NEU)["stand"] == "geladen"
    assert _verlauf(mappe) == [ALT, NEU] and ALT[:50] not in _abzug(mappe).values()
    assert not list(mappe.glob(".modell*"))


def test_ein_rest_sperrt_nicht_wenn_die_glb_anderswo_liegt(start):
    ordner = modellladen.lade(start, "haus.glb", ALT)["mappe"]
    (ordner / VORIG).write_bytes(NEU)
    assert projekt.oeffne(ordner)["modell_stand"] == projekt.MODELL_UNVERAENDERT


def test_ein_rest_nach_dem_speichern_wird_nur_geraeumt(mappe, monkeypatch, ifc):
    """Auch über 64 MB, wo der Abdruck nur Anfang und Ende kennt: Es zählt die Nummer der Fassung."""
    monkeypatch.setattr(arbeitsgang, "_raeume_vorige", lambda *_: None)
    arbeitsgang.ersetze_modell(mappe, ifc)
    bericht = mappe / "modell_import.json"
    bericht.write_text("neu")
    (mappe / ".modell-vorig-f1_import.json").write_text("alt")
    assert list(mappe.glob(VORIG_MIT_SPERRE))
    assert projekt.oeffne(mappe)["modell_stand"] == projekt.MODELL_UNVERAENDERT
    _lehne_ab(monkeypatch)
    arbeitsgang.ersetze_modell(mappe, ifc)
    assert (mappe / "modell.glb").read_bytes() == _glb(HAUS) and bericht.read_text() == "neu"
    assert not list(mappe.glob(".modell*")) and list(_abzug(mappe).values()).count(ALT) == 1
