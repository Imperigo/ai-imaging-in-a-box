"""A1541 «Mappe schaut nie hinaus» — auch Öffnen, Bericht, Skizze und Speichern bleiben in der Mappe.

Lag in einer fremden Mappe eine Verknüpfung, die hinauszeigt, sah der Server beim Öffnen, im
Bericht und bei der Skizze draussen nach, was dort liegt. Und stand ein fremder Weg im Titel oder in
der Bemerkung statt im Bildnamen, las das Speichern die Datei ganz und legte ihre Prüfsumme in die
Mappe. Gemessen wird wie in A1528 an den Dateizugriffen selbst, gegen den echten ``server.py``, und
strenger: Auch wo das System einer Verknüpfung von selbst folgt, zählt der Ort, an dem es ankommt.
"""
from __future__ import annotations

import contextlib
import json
import os
import stat
import sys
import urllib.parse
from pathlib import Path, PureWindowsPath
from types import SimpleNamespace

import pytest

from aiimaging import abholer, arbeitsgang, bericht_pdf, knotenweg, mappenpaket, projekt
from conftest import _mini_png
from test_a1197_z_oben import SZENE_Y_OBEN, _schreibe as _glb
from test_a1285_bericht_knopf import _Flaeche, _frage, _Offen, browser, server_modul  # noqa: F401
from test_a1528_bildname_speichern import FREMD, _lies, _schreibe, lage, verknuepft  # noqa: F401
from test_durchsicht_w2b_kern_server import _Modell, _tabelle

SATZ = ("Bild fehlt: Die Datei liegt nicht in der Mappe. Eine Verknüpfung zeigt hinaus, und dort wird nicht "
        "nachgesehen.")
ARTEN = ["Datei", "Ordner", "relativ", "Kette", "ins Leere"]


_mitschrift: list[str] | None = None


def _merke(ereignis, angaben):
    if _mitschrift is not None and ereignis in ("open", "os.listdir", "os.scandir", "shutil.copyfile"):
        _mitschrift.extend(os.fsdecode(a) for a in angaben if isinstance(a, (str, bytes, os.PathLike)))


sys.addaudithook(_merke)


# ================================================================================ Handgriffe

@pytest.fixture
def zugriffe(monkeypatch):
    """Was auf der Platte angesehen wird, als Ort, an dem der Zugriff ankommt."""
    @contextlib.contextmanager
    def messen():
        global _mitschrift
        roh: list[str] = []
        orte: list[str] = []
        with monkeypatch.context() as m:
            for name in ("stat", "lstat", "readlink", "access"):
                def fuehle(pfad, *a, _echt=getattr(os, name), _name=name, **k):
                    if isinstance(pfad, (str, bytes, os.PathLike)):
                        text = os.path.abspath(os.fsdecode(pfad))
                        folgt = _name in ("stat", "access") and k.get("follow_symlinks", True)
                        # «lstat» und «readlink» folgen nur den Ordnern davor, nicht dem Letzten.
                        roh.append(text if folgt else os.path.dirname(text) + "/./" + os.path.basename(text))
                    return _echt(pfad, *a, **k)
                m.setattr(os, name, fuehle)
            _mitschrift = roh
            try:
                yield orte
            finally:
                _mitschrift = None
        for text in roh:
            davor, punkt, letztes = text.partition("/./")
            orte.append(os.path.join(os.path.realpath(davor), letztes) if punkt else os.path.realpath(text))
    return messen


def _fremde(liste) -> list[str]:
    return [z for z in liste if FREMD in z]


@verknuepft
def test_die_messung_sieht_auch_was_das_system_von_selbst_tut(lage, zugriffe):  # noqa: F811
    mappe, fremd = lage
    (mappe / "zeiger.png").symlink_to(fremd)
    (mappe / "tor").symlink_to(fremd.parent, target_is_directory=True)
    for fragt in ((mappe / "zeiger.png").is_file, (mappe / "zeiger.png").read_bytes, (mappe / "tor/x.png").lstat):
        with zugriffe() as liste, contextlib.suppress(OSError):
            fragt()
        assert _fremde(liste), fragt
    with zugriffe() as liste:
        (mappe / "zeiger.png").lstat()
    assert liste and not _fremde(liste)


def _hinaus(art: str, mappe: Path, fremd: Path) -> str:
    """Legt die Verknüpfung in die Mappe und gibt den Bildnamen zurück, der über sie hinausführt."""
    if art == "Ordner":
        (mappe / "tor").symlink_to(fremd.parent, target_is_directory=True)
        return "tor/geheim.png"
    if art == "Kette":
        (mappe / "erst.png").symlink_to(fremd)
        (mappe / "zeiger.png").symlink_to("erst.png")
    else:
        (mappe / "zeiger.png").symlink_to({"Datei": fremd, "relativ": os.path.relpath(fremd, mappe),
                                           "ins Leere": fremd.with_name("gibt-es-nicht.png")}[art])
    return "zeiger.png"


def _setze(mappe: Path, feld: str, name: str) -> list[str]:
    """``name`` an diese Stelle der Mappe; zurück kommen die Namen der heilen Bilder."""
    p = _lies(mappe)
    heil = [b["bild"] for b in p["bilder"]]
    letztes = p["bilder"][-1]
    p["skizzen"] = [{"skizze": heil[0], "ueber": heil[0], "stand": "offen", "ergebnis": None, "bemerkung": "Balkon"}]
    if feld == "bild":
        letztes.update(bild=name, geometrie_bestanden=True, titel="Hof")
        heil.pop()
    elif feld == "basis":
        letztes["basis"] = {"bild": name, "geometrie_bestanden": True}
    elif feld == "unterlage":                    # nur ein Bild der Mappe gilt als Vorher
        letztes["herkunft"] = {"unterlage": {"bild": name}}
        p["bilder"][1]["bild"] = name
        heil.pop(1)
    else:
        p["skizzen"][0][feld] = name
    _schreibe(mappe, p)
    return heil


def _oeffne(adresse: str, mappe: Path) -> dict:
    code, _, rumpf = _frage(adresse, "/api/projekt?ordner=" + urllib.parse.quote(str(mappe), safe=""))
    assert code == 200, rumpf
    return json.loads(rumpf)


def _wege(mappe: Path, name: str) -> list[str]:
    o, n = urllib.parse.quote(str(mappe), safe=""), urllib.parse.quote(name, safe="")
    return [f"/api/projekt?ordner={o}", f"/api/bericht?ordner={o}", f"/api/warteschlange?ordner={o}",
            f"/knoten/mappe?ordner={o}", f"/knoten/graph?ordner={o}", f"/knoten/standpunkte?ordner={o}",
            f"/bild?ordner={o}&name={n}", f"/knoten/skizze?ordner={o}&name={n}"]


# ================================================= Satz 1: kein Zugriff und keine Frage draussen

@verknuepft
@pytest.mark.parametrize("feld", ["bild", "basis", "unterlage", "skizze", "ueber", "ergebnis"])
@pytest.mark.parametrize("art", ARTEN)
def test_oeffnen_bericht_und_skizze_sehen_draussen_nicht_nach(server_modul, lage, zugriffe, art, feld):  # noqa: F811
    mappe, fremd = lage
    name = _hinaus(art, mappe, fremd)
    _setze(mappe, feld, name)
    with _Flaeche(server_modul, mappe) as adresse:
        for weg in _wege(mappe, name):
            with zugriffe() as liste:
                code, _, rumpf = _frage(adresse, weg)
            assert not _fremde(liste), weg
            if "name=" in weg:
                assert code == 404 and "liegt nicht in der Mappe" in json.loads(rumpf)["fehler"]
            elif weg.startswith("/api"):
                assert code == 200 and liste, rumpf


@verknuepft
@pytest.mark.parametrize("feld", ["skizze", "ueber"])
@pytest.mark.parametrize("art", ARTEN)
def test_auch_das_rechnen_der_skizze_nicht(lage, zugriffe, art, feld):  # noqa: F811
    mappe, fremd = lage
    name = _hinaus(art, mappe, fremd)
    _setze(mappe, feld, name)
    p = _lies(mappe)
    p["bilder"].append({"bild": name})           # eine Unterlage muss die Mappe als Bild führen
    skizze = p["skizzen"][0]["skizze"]
    with zugriffe() as liste, pytest.raises(arbeitsgang.ArbeitsgangError, match="liegt nicht"):
        pfad, _, ueber = arbeitsgang._skizze_der_mappe(p, mappe, skizze, "Balkon")
        arbeitsgang._eingangsbild(p, mappe, skizze, pfad, ueber)
    assert not _fremde(liste)


@pytest.mark.parametrize("weg", ["aufwärts", "ganzer Pfad"])
def test_eine_skizze_mit_fremdem_weg_wird_nicht_gerechnet(lage, zugriffe, weg):  # noqa: F811
    mappe, fremd = lage
    name = str(fremd) if weg == "ganzer Pfad" else os.path.relpath(fremd, mappe)
    _setze(mappe, "skizze", name)
    with zugriffe() as liste, pytest.raises(arbeitsgang.ArbeitsgangError, match="liegt nicht in der Mappe"):
        arbeitsgang._skizze_der_mappe(_lies(mappe), mappe, name, "Balkon")
    assert not _fremde(liste)


@verknuepft
@pytest.mark.parametrize("art", ARTEN)
def test_auch_die_skizze_im_auftrag_nicht(lage, zugriffe, monkeypatch, art):  # noqa: F811
    """Der Auftrag aus der Knotenansicht nennt die Skizze; der Abholer schlägt sie in der Mappe nach."""
    mappe, fremd = lage
    name = _hinaus(art, mappe, fremd)
    _setze(mappe, "skizze", name)
    monkeypatch.setattr(knotenweg, "mappe_des_auftrags", lambda _: mappe)
    with zugriffe() as liste, pytest.raises(abholer.AbholerError, match="liegt nicht in der Mappe"):
        abholer.skizze_fuer_frische_grundlage({"szene": {"skizze": {"name": name}}, "verzeichnis": mappe})
    assert not _fremde(liste)


@verknuepft
def test_auch_der_graph_der_knotenansicht_nicht(server_modul, lage, zugriffe):  # noqa: F811
    mappe, fremd = lage
    graph = fremd.with_name("graph.json")
    graph.write_text(json.dumps({"format": knotenweg.GRAPH_FORMAT, "graphen": []}), "utf-8")
    vorher = graph.read_bytes()
    (mappe / knotenweg.GRAPH_DATEI).symlink_to(graph)
    with zugriffe() as liste:
        gelesen = knotenweg.lies_graph(mappe)
        assert gelesen["graphen"] == [] and "liegt nicht in der Mappe" in gelesen["satz"]
        assert knotenweg.graph_stand(mappe) == knotenweg.GRAPH_STAND_LEER
    assert liste and not _fremde(liste)
    with zugriffe() as liste:
        knotenweg.schreibe_graph(mappe, [], stand=knotenweg.GRAPH_STAND_LEER)
    assert not _fremde(liste) and graph.read_bytes() == vorher
    assert not (mappe / knotenweg.GRAPH_DATEI).is_symlink()
    assert knotenweg.lies_graph(mappe)["satz"] is None


# ------------------------------- Runde 2: geöffnet wird die geprüfte Datei, keine zweite Lesart des Namens

def _attrappe_im_heim(mappe: Path, monkeypatch) -> str:
    """«~/Bilder/privat.png» gibt es im Heim und, als Attrappe, in einem Ordner «~» der Mappe."""
    heim = mappe.parent
    monkeypatch.setenv("HOME", str(heim))
    for ort, breite in ((heim, 9), (mappe / "~", 3)):
        (ort / "Bilder").mkdir(parents=True)
        (ort / "Bilder" / "privat.png").write_bytes(_mini_png(breite, 3))
    return "~/Bilder/privat.png"


@pytest.mark.parametrize("feld", ["skizze", "ueber"])
def test_ein_name_mit_schlange_fuehrt_nicht_ins_heim(lage, zugriffe, monkeypatch, feld):  # noqa: F811
    """Bis zum Bildmodell: Dort kam sonst die private Datei an und lag danach in «eingang»."""
    mappe, _ = lage
    name = _attrappe_im_heim(mappe, monkeypatch)
    _setze(mappe, feld, name)
    p = _lies(mappe)
    p["bilder"].append({"bild": name})
    if feld == "skizze":
        p["skizzen"][0]["ueber"] = None              # sonst zählt die Breite der Unterlage
    glb = _glb(mappe / "haus.glb", SZENE_Y_OBEN)
    p.update({"import": {"status": "ok", "glb": "haus.glb"}, "modell": {"pfad": "haus.glb"}})
    p["einstellungen"] = {"prompt": "Abend", "up_axis": "Y", "qa": False}
    _schreibe(mappe, p)
    modell = _Modell()
    with zugriffe() as liste:
        arbeitsgang.rechne_skizze(mappe, p["skizzen"][0]["skizze"], ausfuehrer=_tabelle(modell), trotz_aenderung=True)
    assert glb.is_file() and [b for _, b, _ in modell.eingaenge] == [3], "die Datei aus der Mappe, nicht die im Heim"
    assert not [z for z in liste if z.startswith(str(mappe.parent / "Bilder"))]


def test_auch_der_auftrag_nicht(lage, monkeypatch):  # noqa: F811
    mappe, _ = lage
    name = _attrappe_im_heim(mappe, monkeypatch)
    _setze(mappe, "skizze", name)
    monkeypatch.setattr(knotenweg, "mappe_des_auftrags", lambda _: mappe)
    d = abholer.skizze_fuer_frische_grundlage({"szene": {"skizze": {"name": name}}, "verzeichnis": mappe})
    assert Path(d["pfad"]) == mappe.resolve() / name


@pytest.mark.parametrize("weg", ["skizze", "ueber", "Auftrag"])
def test_ein_verborgener_name_sucht_nicht_draussen(lage, zugriffe, monkeypatch, weg):  # noqa: F811
    """Mit ``<nutzer>`` im Namen suchte ``loese_pfad`` die Ordner nebenan durch, bevor geprüft war."""
    mappe, fremd = lage
    name = f"../../{projekt.NUTZER_ERSATZ}/{fremd.name}"
    _setze(mappe, "ueber" if weg == "ueber" else "skizze", name)
    p = _lies(mappe)
    p["bilder"].append({"bild": name})
    p[projekt.VERBORGENE_WEGE] = {name: projekt._erkenne(fremd)}
    _schreibe(mappe, p)
    assert projekt.loese_pfad(name, mappe) == fremd.resolve(), "die Falle ist echt"
    monkeypatch.setattr(knotenweg, "mappe_des_auftrags", lambda _: mappe)
    with zugriffe() as liste, pytest.raises((arbeitsgang.ArbeitsgangError, abholer.AbholerError),
                                            match="liegt nicht|er bleibt in der Mappe"):
        if weg == "Auftrag":
            abholer.skizze_fuer_frische_grundlage({"szene": {"skizze": {"name": name}}, "verzeichnis": mappe})
        elif weg == "skizze":
            arbeitsgang._skizze_der_mappe(p, mappe, name, "Balkon")
        else:
            arbeitsgang._eingangsbild(p, mappe, "s", mappe / p["bilder"][0]["bild"], name)
    assert not _fremde(liste)


@pytest.mark.parametrize("roh, ziel", [("\\\\?\\UNC\\server\\teil\\x", "\\\\server\\teil\\x"),
                                       ("\\\\?\\C:\\teil\\x", "C:\\teil\\x"), ("teil/x", "teil/x")])
def test_das_ziel_einer_verknuepfung_unter_windows(monkeypatch, roh, ziel):
    monkeypatch.setattr(os, "readlink", lambda _: roh)
    assert projekt._verweisziel("x") == ziel
    assert PureWindowsPath(ziel).is_absolute() == (roh != "teil/x")


# =================================================== Satz 2: das eine Bild mit Namen, alle anderen da

@verknuepft
@pytest.mark.parametrize("art", ARTEN)
def test_das_bild_steht_mit_namen_da_und_die_anderen_auch(server_modul, lage, art):  # noqa: F811
    mappe, fremd = lage
    name = _hinaus(art, mappe, fremd)
    heil = _setze(mappe, "bild", name)
    vorher = _lies(mappe)
    with _Flaeche(server_modul, mappe) as adresse:
        d = _oeffne(adresse, mappe)
        code, _, rumpf = _frage(adresse, _wege(mappe, name)[1])
    weg = d["bilder"][-1]
    assert (weg["bild"], weg["titel"], weg["vorhanden"], weg["zeichen"]) == (name, "Hof", False, "nicht-gemessen")
    assert weg["satz"] == SATZ + " Das betrifft 1 Bild dieser Mappe."
    assert [b["bild"] for b in d["bilder"] if b["vorhanden"]] == heil and set(d["bildmasse"]) == set(heil)
    assert code == 200 and rumpf.count(b"/Subtype /Image") == len(heil)
    assert bericht_pdf._bild_fehlt(mappe, name) == "die Bilddatei liegt nicht in der Mappe"
    assert _lies(mappe) == vorher


@verknuepft
def test_die_seite_zeigt_es_so(browser, server_modul, lage):  # noqa: F811
    mappe, fremd = lage
    heil = _setze(mappe, "bild", _hinaus("Datei", mappe, fremd))
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse) as tab:
        karten = tab.werte("Array.from(document.querySelectorAll('#bilder .bild'), (k) => k.innerText)")
        assert tab.werte("Array.from(document.querySelectorAll('#bilder .bild img'), (i) => i.alt)") == heil
    weg, = [k for k in karten if "liegt nicht in der Mappe" in k]
    assert "Hof" in weg and len(karten) == len(heil) + 1


# ============================================================ Satz 3: ein Prüfweg für alle

def test_alle_fragen_denselben_pruefweg(server_modul, lage, monkeypatch):  # noqa: F811
    """Sagt er nein, fehlt ein heiles Bild überall."""
    mappe, _ = lage
    name = _lies(mappe)["bilder"][0]["bild"]
    _setze(mappe, "skizze", name)
    assert server_modul.bildpfad(mappe, name).is_file() and bericht_pdf._bild_fehlt(mappe, name) is None
    monkeypatch.setattr(projekt, "ziel_in_der_mappe", lambda *_: None)
    with pytest.raises(server_modul.BildAusserhalb):
        server_modul.bildpfad(mappe, name)
    assert "liegt nicht in der Mappe" in bericht_pdf._bild_fehlt(mappe, name)
    assert not [d for d in mappenpaket.paket(mappe)["dateien"] if d["art"] in ("bild", "skizze")]
    with pytest.raises(arbeitsgang.ArbeitsgangError, match="liegt nicht in der Mappe"):
        arbeitsgang._skizze_der_mappe(_lies(mappe), mappe, name, "Balkon")


def test_eine_abzweigung_unter_windows_fuehrt_auch_nicht_hinaus(lage, monkeypatch):  # noqa: F811
    """Nachgestellt: Eine Junction ist für Python ein Ordner. Ihr Ziel steht mit «\\\\?\\» davor."""
    mappe, fremd = lage
    (mappe / "tor").mkdir()
    (mappe / "tor" / "geheim.png").write_bytes(_mini_png(2, 2))
    echt = Path.lstat
    monkeypatch.setattr(Path, "lstat", lambda p: SimpleNamespace(
        st_mode=stat.S_IFDIR, st_reparse_tag=0xA0000003) if p.name == "tor" else echt(p))
    monkeypatch.setattr(os, "readlink", lambda p: "\\\\?\\" + str(fremd.parent))
    assert projekt.ziel_in_der_mappe(mappe, "tor/geheim.png") is None


# ================================= Sätze 4 und 5: Mappe hinter einer Verknüpfung, Modell draussen

@verknuepft
def test_eine_mappe_hinter_einer_verknuepfung_geht_auf_wie_bisher(server_modul, lage, tmp_path):  # noqa: F811
    mappe, _ = lage
    heil = [b["bild"] for b in _lies(mappe)["bilder"]]
    (mappe / "unter").mkdir()
    (mappe / heil[0]).rename(mappe / "unter" / "tief.png")
    (mappe / heil[0]).symlink_to(os.path.relpath(mappe / "unter" / "tief.png", (mappe / heil[0]).parent))
    (mappe / "ganz.png").write_bytes(_mini_png(5, 5))
    for nr, ziel in enumerate((mappe, mappe.parent)):                     # die Mappe selbst, oder ihr Ordner
        tuer = tmp_path / f"wolke{nr}"
        tuer.symlink_to(ziel, target_is_directory=True)
        offen = tuer if ziel == mappe else tuer / mappe.name
        (mappe / heil[1]).unlink()
        (mappe / heil[1]).symlink_to(offen / "ganz.png")                  # der ganze Weg, wie die Mappe heisst
        with _Flaeche(server_modul, offen) as adresse:
            d = _oeffne(adresse, offen)
            code, _, rumpf = _frage(adresse, _wege(offen, heil[0])[1])
            assert _frage(adresse, _wege(offen, heil[0])[6])[0] == 200
        assert [b["vorhanden"] for b in d["bilder"]] == [True] * 3 and set(d["bildmasse"]) == set(heil)
        assert code == 200 and rumpf.count(b"/Subtype /Image") == 3


def test_ein_modell_draussen_geht_weiter(server_modul, lage):  # noqa: F811
    mappe, fremd = lage
    glb = fremd.with_name("haus.glb")
    glb.write_bytes(b"glTF" + bytes(20))
    p = projekt.neu(mappe.with_name("Neu"), glb)
    p["import"] = {"glb": os.path.relpath(glb, mappe)}
    neu = mappe.with_name("Neu")
    for _ in range(2):
        projekt.speichere(p, neu)
        auf = projekt.oeffne(neu)
        p = auf["projekt"]
        assert auf["modell_stand"] == projekt.MODELL_UNVERAENDERT
        assert knotenweg.glb_der_mappe(neu).samefile(glb)
    with _Flaeche(server_modul, neu) as adresse:
        code, _, rumpf = _frage(adresse, "/knoten/modell.glb?ordner=" + urllib.parse.quote(str(neu), safe=""))
    assert code == 200 and rumpf == glb.read_bytes()


# ============================ Zusatz der Steuerung: freier Text ist beim Speichern nie ein Weg

FREI = {"titel": lambda p, t: p["bilder"][0].update(titel=t),
        "bemerkung": lambda p, t: p.update(skizzen=[{"skizze": "s.png", "bemerkung": t, "stand": "offen"}]),
        "prompt": lambda p, t: p["einstellungen"].update(prompt=t),
        "negativ_prompt": lambda p, t: p["einstellungen"].update(negativ_prompt=t),
        "unbekannte Einstellung": lambda p, t: p["einstellungen"].update(vergleich=t),
        "Liste": lambda p, t: p["einstellungen"].update(orte=[{"a": [t]}]),
        "Schlüssel": lambda p, t: p["einstellungen"].update({t: 1}),
        "name": lambda p, t: p.update(name=t),
        "grund": lambda p, t: p["bilder"][0].update(herkunft={"grund": t}),
        "lauf": lambda p, t: p.update(laeufe=[{"einstellungen": {"prompt": t}}])}


@pytest.mark.parametrize("feld", FREI)
def test_ein_fremder_weg_im_text_wird_nie_gelesen(lage, zugriffe, feld):  # noqa: F811
    mappe, fremd = lage
    p = _lies(mappe)
    p["einstellungen"] = dict(p.get("einstellungen") or {})
    FREI[feld](p, os.path.relpath(fremd, mappe))
    _schreibe(mappe, p)
    p = projekt.oeffne(mappe)["projekt"]
    for _ in range(2):
        with zugriffe() as liste:
            projekt.speichere(p, mappe)
        assert liste and not _fremde(liste)
        danach = projekt.oeffne(mappe)["projekt"]
        assert projekt.VERBORGENE_WEGE not in danach
        # Gesäubert wird weiter: Der Name der Nachbarin geht, der Rest des Textes bleibt.
        text = json.dumps(danach, ensure_ascii=False)
        assert FREMD not in text and f"{projekt.NUTZER_ERSATZ}/geheim.png" in text
        p = danach


@pytest.mark.parametrize("text, soll", [
    ("../../anna.muster", "../../<nutzer>"), ("../../anna.muster/plan.pdf", "../../<nutzer>/plan.pdf"),
    ("../../firma/anna/plan.pdf", "../../<nutzer>/<nutzer>/plan.pdf"), ("../../firma/anna.muster", "../../<nutzer>/<nutzer>"),
    ("../../firma/plan.pdf", "../../<nutzer>/plan.pdf"), ("../Hof/plan.pdf", "../Hof/plan.pdf")])
def test_freier_text_verliert_auch_diese_namen(lage, zugriffe, text, soll):  # noqa: F811
    """Kontoname mit Punkt am Ende, Heim im Firmenordner; ohne nachzusehen (Gegenlesung, M3)."""
    mappe, _ = lage
    p = _lies(mappe)
    p["bilder"][0]["titel"] = text
    with zugriffe() as liste:
        projekt.speichere(p, mappe)
    assert _lies(mappe)["bilder"][0]["titel"] == soll
    assert not [z for z in liste if "firma" in z or "anna.muster" in z]


def test_ein_heim_ausserhalb_von_home_nach_der_liste_der_konten(lage, monkeypatch):  # noqa: F811
    mappe, _ = lage
    heim = mappe.resolve().parent.parent.parent / "platte" / "anna"
    monkeypatch.setattr(projekt, "_heime_der_konten", lambda: {str(heim)})
    p = _lies(mappe)
    p["bilder"][0]["titel"] = os.path.relpath(heim, mappe.resolve()) + "/plan.pdf"
    projekt.speichere(p, mappe)
    assert _lies(mappe)["bilder"][0]["titel"].endswith("platte/<nutzer>/plan.pdf")


@pytest.mark.parametrize("text", ["..", "../", "... und noch eins", "../../plan.pdf", "..\\Haus", "../Hof und Garten"])
def test_ein_text_ohne_person_bleibt_zeichen_fuer_zeichen(lage, text):  # noqa: F811
    mappe, _ = lage
    p = _lies(mappe)
    p["bilder"][0]["titel"] = text
    projekt.speichere(p, mappe)
    assert _lies(mappe)["bilder"][0]["titel"] == text


@pytest.mark.parametrize("feld", ["eingangsbild", "kontext_ply", "umgebung_hdr"])
def test_die_gewaehlte_datei_geht_weiter(lage, feld):  # noqa: F811
    """Wer eine Datei draussen gewählt hat, findet sie nach dem Speichern wieder, auch im Firmenordner."""
    mappe, fremd = lage
    p = _lies(mappe)
    p["einstellungen"] = {**(p.get("einstellungen") or {}), feld: os.path.relpath(fremd, mappe)}
    for _ in range(2):
        projekt.speichere(p, mappe)
        p = _lies(mappe)
        assert projekt.loese_pfad(p["einstellungen"][feld], mappe).samefile(fremd)


def test_ein_freier_text_wird_nie_zum_modell(tmp_path):
    """Nennen Modell und Titel zwei gleichnamige Dateien zweier Personen, bleiben sie nach dem Säubern
    verschieden."""
    ablage, mappe = tmp_path / "home", tmp_path / "home" / "ich" / "Mappe"
    for wer in ("anna", "bea"):
        (ablage / wer).mkdir(parents=True)
        (ablage / wer / "haus.glb").write_bytes(b"glTF" + wer.encode() * 9)
    p = projekt.neu(mappe, ablage / "anna" / "haus.glb")
    p["modell"]["pfad"] = "../../anna/haus.glb"
    p["einstellungen"]["notiz"] = "../../bea/haus.glb"
    projekt.speichere(p, mappe)
    danach = _lies(mappe)
    assert "bea" not in json.dumps(danach) and danach["einstellungen"]["notiz"] != danach["modell"]["pfad"]
