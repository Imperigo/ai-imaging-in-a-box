"""A1586 «Mappe schreibt nie hinaus» — alles, was die Visbox in eine Mappe schreibt, bleibt in ihr.

Zeigte in einer fremden Mappe der Ordner «eingang» als Verknüpfung hinaus, legte das Rechnen einer
Skizze ihr Startbild draussen ab. Die Hauptprobe kennt keine Liste von Orten: Sie fährt jeden Weg
einmal, merkt sich, was er in der Mappe schreibt, und stellt danach an **jede** dieser Stellen eine
Verknüpfung nach draussen. Schreibt ein neuer Weg später an einen neuen Ort, prüft sie den von selbst.
"""
from __future__ import annotations

import contextlib
import http.client
import json
import os
import shutil
import stat
import urllib.parse
from pathlib import Path
from types import SimpleNamespace

import pytest

from aiimaging import (abholer, arbeitsgang, assistent, bericht_pdf, bruecke, kette, knotenweg, modellladen,
                       projekt, vorfuehrkette)
from conftest import _mini_png
from test_a1197_z_oben import SZENE_Y_OBEN, _schreibe as _glb
from test_a1285_bericht_knopf import _Flaeche, server_modul  # noqa: F401
from test_durchsicht_w2b_kern_server import ROT, _Modell, _rgba_png, _tabelle
from test_knotenweg import SZENE, _formular
from test_schalterprobe import _werkzeug

pytestmark = pytest.mark.skipif(os.name == "nt", reason="Verknüpfungen brauchen unter Windows Rechte.")

SKIZZE = "skizze-a.png"


# ================================================================================ Handgriffe

@pytest.fixture
def ort(tmp_path):
    """Eine heile Mappe zum Kopieren, daneben ein Ordner, in den niemand schreiben darf."""
    haus = tmp_path / "quelle" / "Haus.glb"
    haus.parent.mkdir()
    _glb(haus, SZENE_Y_OBEN)
    vorlage = tmp_path / "vorlage" / "Haus"
    vorlage.parent.mkdir()
    arbeitsgang.lege_an(vorlage, haus, name="Haus", einstellungen={"prompt": "Abend", "up_axis": "Y", "qa": False})
    _rgba_png(vorlage / SKIZZE, 4, 4, {(0, 0): (*ROT, 255)})
    p = projekt.oeffne(vorlage)["projekt"]
    projekt.vermerke_skizze(p, skizze=SKIZZE, ueber=None, bemerkung="ein Vordach")
    projekt.speichere(p, vorlage)
    return tmp_path


def _frisch(ort: Path) -> Path:
    for name in ("mappen", "draussen", "ablage"):
        shutil.rmtree(ort / name, ignore_errors=True)
    (ort / "draussen").mkdir()
    return Path(shutil.copytree(ort / "vorlage", ort / "mappen", symlinks=True)) / "Haus"


def _stand(wurzel: Path) -> dict:
    """Alles darunter mit Inhalt; einer Verknüpfung wird nicht gefolgt."""
    return {p.relative_to(wurzel).as_posix(): p.read_bytes() if p.is_file() and not p.is_symlink()
            else os.readlink(p) if p.is_symlink() else None for p in sorted(wurzel.rglob("*"))}


def _spuren(wurzel: Path) -> list:
    """Wie :func:`_stand`, mit den Zeiten: Auch was angelegt und wieder entfernt wurde, fällt auf."""
    return [_stand(wurzel), {str(p): p.lstat().st_mtime_ns for p in (wurzel, *wurzel.rglob("*"))}]


def _post(adresse: str, weg: str, rumpf: bytes, typ: str = "application/json"):
    leitung = http.client.HTTPConnection(urllib.parse.urlparse(adresse).netloc, timeout=20)
    try:
        leitung.request("POST", weg, body=rumpf, headers={"Content-Type": typ})
        antwort = leitung.getresponse()
        return antwort.status, json.loads(antwort.read())
    finally:
        leitung.close()


# ------------------------------------------------ die Wege, die in eine Mappe schreiben

def _rechne(mappe, ort, modul):
    arbeitsgang.rechne(mappe, ausfuehrer=_tabelle(_Modell()))


def _rechne_skizze(mappe, ort, modul):
    arbeitsgang.rechne_skizze(mappe, SKIZZE, ausfuehrer=_tabelle(_Modell()))


def _hole_ab(mappe, ort, modul):
    """Der Auftrag aus der Knotenansicht: Der Abholer rechnet die Skizze in der Mappe."""
    szene = {**SZENE, "skizze": {"quelle": "mappe", "name": SKIZZE, "anweisung": "ein Vordach"}}
    szene.pop("cameras", None)
    ablage, kennung = ort / "ablage", "vis-1700000000-abcdef"
    zettel = knotenweg.lege_an(ablage, szene, (ort / "quelle/Haus.glb").read_bytes(), "model.glb",
                               kennung=kennung, mappe=mappe.name, mappe_pfad=mappe)
    knotenweg.freigeben(ablage, kennung, zettel["approval_token"])

    def rechne(wurzel, skizze, **kw):
        return arbeitsgang.rechne_skizze(wurzel, skizze, **{**kw, "ausfuehrer": _tabelle(_Modell())})
    antwort = abholer.hole_einen(ablage / kennung, darf_rechnen=lambda: (True, "frei"),
                                 verarbeite=abholer.verarbeiter(_rechne_skizze=rechne, nullprobe=False))
    if antwort["tat"] != abholer.TAT_VERARBEITET:
        raise abholer.AbholerError(antwort["grund"])


def _lade_fassung(mappe, ort, modul):
    ergebnis = modellladen.lade(mappe.parent / "Start", "Haus.glb",
                                _glb(ort / "quelle/neu.glb", SZENE_Y_OBEN[:1]).read_bytes(),
                                antwort=modellladen.NEUE_FASSUNG, ziel=mappe, offen=mappe)
    if ergebnis.get("stand") != "geladen":
        raise arbeitsgang.ArbeitsgangError(str(ergebnis))



def _umgewandelt(monkeypatch):
    """Ein Umwandler, der wie Blender unmittelbar an das genannte Ziel schreibt."""
    def importiere(modell, ziel, **_):
        Path(ziel).write_bytes(b"glTF-neu")
        Path(ziel).with_name(Path(ziel).stem + "_import.json").write_text("{}", "utf-8")
        return {"status": "ok", "weg": arbeitsgang.importeur.WEG_BLENDER, "glb_path": str(ziel),
                "format": "Autodesk FBX", "treue": {}, "hinweise": [], "bericht": {"up_axis": "Y"}}
    monkeypatch.setattr(arbeitsgang.importeur, "importiere", importiere)


def _ersetze_umgewandelt(mappe, ort, modul):
    fbx = ort / "quelle/Haus.fbx"
    fbx.write_bytes(b"Kaydara")
    arbeitsgang.ersetze_modell(mappe, fbx)


def _lege_an_umgewandelt(mappe, ort, modul):
    fbx = ort / "quelle/Haus.fbx"
    fbx.write_bytes(b"Kaydara")
    (mappe / projekt.PROJEKTDATEI).unlink(missing_ok=True)      # ein Ordner, noch ohne Projekt
    arbeitsgang.lege_an(mappe, fbx)


def _lege_skizze_ab(mappe, ort, modul):
    import base64
    with _Flaeche(modul, mappe) as adresse:
        code, d = _post(adresse, "/api/skizze", json.dumps({
            "ordner": str(mappe), "png_base64": base64.b64encode(_mini_png(4, 4)).decode()}).encode())
    assert code == 200, d


def _bestelle(mappe, ort, modul):
    """Ohne ausdrückliche Ablage liegen die Aufträge der Knotenansicht in der Mappe."""
    rumpf, typ = _formular({"scene": (None, json.dumps(SZENE).encode()),
                            "model": ("m.glb", b"glTF" + bytes(64))})
    with _Flaeche(modul, mappe) as adresse:
        code, d = _post(adresse, "/bruecke/jobs", rumpf, typ)
        if code != 200:
            raise knotenweg.KnotenwegError(str(d), code)
        knotenweg.freigeben(mappe / "knotenweg", d["job_id"], d["approval_token"])


def _frage_den_assistenten(mappe, ort, modul):
    with assistent.frage_vermerkt(mappe / "knotenweg"):
        pass


def _melde_ablage(mappe, ort, modul):
    """Der Abholer merkt sich in der Ablage, dass eine andere fehlt."""
    (mappe / "knotenweg").mkdir(exist_ok=True)
    _werkzeug("abholen").melde_fehlende_ablagen([("eigene", mappe / "knotenweg", None), ("andere", ort / "fehlt", None)])


def _sichere_graph(mappe, ort, modul):
    knotenweg.schreibe_graph(mappe, [], stand=knotenweg.graph_stand(mappe))


def _erzeuge_bericht(mappe, ort, modul):
    bericht_pdf.erzeuge(mappe)


def _fahre_kette(mappe, neu=False):
    """«visbox --kette»: der echte Ablauf, nur Blender und das Bildmodell sind Attrappen."""
    def pruefe(*, knoten, eingaben, out_dir):
        return {"bestanden": True, "score": 0.9}
    with pytest.MonkeyPatch.context() as m:
        for art, tut in {**_tabelle(_Modell()), kette.ART_QA: pruefe}.items():
            m.setitem(kette.AUSFUEHRER, art, tut)
        render = kette.AUSFUEHRER[kette.ART_RENDER]        # mit einem Melder kommt die Bildstufe von hier
        m.setattr(kette, "render_ausfuehrer", lambda **_: render)
        m.setattr(vorfuehrkette.assistent, "gib_karte_frei", lambda *a, **k: None)
        return vorfuehrkette.fahre(mappe, neu=neu)


def _kette(mappe, ort, modul):
    _fahre_kette(mappe)


def _kette_neu(mappe, ort, modul):
    _fahre_kette(mappe, neu=True)


WEGE = {"Vorführkette": _kette, "Vorführkette neu": _kette_neu, "rechnen": _rechne, "Skizze rechnen": _rechne_skizze, "abholen": _hole_ab,
        "neue Fassung laden": _lade_fassung, "Modell umwandeln": _ersetze_umgewandelt,
        "Mappe anlegen": _lege_an_umgewandelt, "Skizze ablegen": _lege_skizze_ab, "bestellen": _bestelle,
        "Frage vermerken": _frage_den_assistenten, "Ablage melden": _melde_ablage, "Graph sichern": _sichere_graph,
        "Bericht erzeugen": _erzeuge_bericht}
#: Hier nennt der Aufrufer die Ablage selbst, und sie darf überall liegen; geprüft wird, was darin geschieht.
GENANNT = ("Frage vermerken", "Ablage melden")
#: Was ein Weg sagen darf, wenn er nicht schreibt. Alles andere wäre ein Absturz.
ABSAGE = (arbeitsgang.ArbeitsgangError, projekt.ProjektError, abholer.AbholerError, knotenweg.KnotenwegError,
          bericht_pdf.BerichtError, OSError)


def _geschrieben(monkeypatch, mappe: Path, tue) -> list[str]:
    """Jeder Name in der Mappe, den der Weg zum Schreiben öffnet, anlegt oder ersetzt, samt den Ordnern davor."""
    namen: set[str] = set()

    def merke(pfad, dir_fd=None):
        if isinstance(pfad, int):
            return
        if dir_fd is not None:
            pfad = os.path.join(os.readlink(f"/proc/self/fd/{dir_fd}"), os.fspath(pfad))
        voll = os.path.join(os.path.realpath(os.path.dirname(os.path.abspath(pfad))), os.path.basename(pfad))
        with contextlib.suppress(ValueError):
            rel = Path(voll).relative_to(mappe.resolve())
            namen.update(p.as_posix() for p in (rel, *rel.parents) if p != Path("."))

    with monkeypatch.context() as m:
        import builtins
        import io
        echt_open, echt_os = builtins.open, os.open

        def offen(datei, mode="r", *a, **k):
            if set(mode) & set("wax+"):
                merke(datei)
            return echt_open(datei, mode, *a, **k)

        def os_offen(pfad, flags, *a, dir_fd=None, **k):
            if flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT):
                merke(pfad, dir_fd)
            return echt_os(pfad, flags, *a, dir_fd=dir_fd, **k)
        m.setattr(builtins, "open", offen)
        m.setattr(io, "open", offen)
        m.setattr(os, "open", os_offen)
        for name in ("mkdir", "replace", "rename", "link", "symlink"):
            def tu(*a, _echt=getattr(os, name), _name=name, **k):
                merke(a[0] if _name == "mkdir" else a[1], k.get("dir_fd", k.get("dst_dir_fd")))
                return _echt(*a, **k)
            m.setattr(os, name, tu)
        vorher = _stand(mappe)
        tue()
    namen.update(k for k, v in _stand(mappe).items() if vorher.get(k, "neu") != v)
    return sorted(namen)


#: Was ein Aufräumer für seins halten könnte: Einträge des Zwischenspeichers, heil und kaputt.
KOEDER = {"a" * 64 + ".json": json.dumps({"art": kette.ART_QA}), "b" * 64 + ".json": "{", "fremd.json": "[1, 2]"}


def _stelle_falle(mappe: Path, draussen: Path, name: str, art: str) -> None:
    """An die Stelle ``name`` eine Verknüpfung nach draussen; was dort lag, liegt danach am Ziel."""
    hier, ziel = mappe / name, draussen / "ziel"
    if hier.is_dir():
        shutil.copytree(hier, ziel)
        shutil.rmtree(hier)
    elif hier.exists():
        shutil.copyfile(hier, ziel)
        hier.unlink()
    elif art == "Ordner":
        ziel.mkdir()
        for koeder, inhalt in KOEDER.items():
            (ziel / koeder).write_text(inhalt, "utf-8")
    elif art == "Datei":
        ziel.write_bytes(b"gehoert jemand anderem")
    hier.parent.mkdir(parents=True, exist_ok=True)
    hier.symlink_to(ziel, target_is_directory=art == "Ordner")


# ================================================= Satz 2 und 3: alle Wege, jede Stelle

@pytest.mark.parametrize("weg", WEGE)
def test_kein_weg_schreibt_durch_eine_verknuepfung(ort, server_modul, monkeypatch, weg):  # noqa: F811
    if weg in ("Modell umwandeln", "Mappe anlegen"):
        _umgewandelt(monkeypatch)
    mappe = _frisch(ort)
    namen = _geschrieben(monkeypatch, mappe, lambda: WEGE[weg](mappe, ort, server_modul))
    assert namen, "der Weg schreibt nichts in die Mappe: Die Probe misst nicht"
    durch = []
    for name in namen:
        if weg in GENANNT and name == "knotenweg":
            continue
        for art in ("Ordner", "Datei", "ins Leere"):
            mappe = _frisch(ort)
            _stelle_falle(mappe, ort / "draussen", name, art)
            vorher = _spuren(ort / "draussen")
            with contextlib.suppress(*ABSAGE):
                WEGE[weg](mappe, ort, server_modul)
            if _spuren(ort / "draussen") != vorher:
                durch.append(f"{name} ({art})")
    assert not durch


def test_die_probe_kennt_die_orte_die_es_heute_gibt(ort, server_modul, monkeypatch):  # noqa: F811
    """Sonst wäre sie grün, weil sie nichts misst."""
    _umgewandelt(monkeypatch)
    soll = {"Vorführkette neu": {"laeufe", "speicher", vorfuehrkette.PROTOKOLLDATEI, "pruefbericht.pdf"},
            "Skizze rechnen": {"eingang", "laeufe", "speicher", "projekt.json"}, "rechnen": {"laeufe", "speicher"},
            "abholen": {"eingang", "laeufe", "speicher"}, "bestellen": {"knotenweg"},
            "Frage vermerken": {"knotenweg"}, "Modell umwandeln": {"modell.glb", "projekt.json"},
            "Mappe anlegen": {"modell.glb"}, "Graph sichern": {knotenweg.GRAPH_DATEI}}
    for weg, orte in soll.items():
        mappe = _frisch(ort)
        namen = _geschrieben(monkeypatch, mappe, lambda: WEGE[weg](mappe, ort, server_modul))
        assert orte <= set(namen), (weg, namen)


# ========================================== Satz 1: der Satz nennt den Ordner und den nächsten Schritt

@pytest.mark.parametrize("ordner", ["eingang", "laeufe", "speicher", "laeufe/bildstufe-0123456789abcdef"])
@pytest.mark.parametrize("wie", ["ganz", "relativ", "Kette", "ins Leere", "im Kreis"])
def test_die_skizze_wird_nicht_gerechnet_und_ein_satz_sagt_warum(ort, monkeypatch, ordner, wie):
    def nie(*_):
        raise AssertionError("vor der Absage ist schon die Sperre geschrieben")
    monkeypatch.setattr(arbeitsgang, "_nimm_sperre", nie)
    mappe, draussen = _frisch(ort), ort / "draussen"
    (draussen / "ziel").mkdir()
    hier = mappe / ordner
    hier.parent.mkdir(exist_ok=True)
    if wie == "Kette":
        (mappe / "zwischen").symlink_to(draussen / "ziel")
        hier.symlink_to(mappe / "zwischen")
    else:
        hier.symlink_to({"ganz": draussen / "ziel", "relativ": os.path.relpath(draussen / "ziel", hier.parent),
                         "ins Leere": draussen / "fehlt", "im Kreis": hier}[wie])
    vorher = _stand(ort)
    with pytest.raises(arbeitsgang.ArbeitsgangError) as absage:
        arbeitsgang.rechne_skizze(mappe, SKIZZE, ausfuehrer=_tabelle(_Modell()))
    satz = str(absage.value)
    assert f"«{ordner}»" in satz and "Entferne diese Verknüpfung" in satz and str(ort) not in satz
    assert _stand(ort) == vorher, "auch in der Mappe selbst ist nichts geschrieben"


def test_die_seite_bekommt_denselben_satz(ort, server_modul):  # noqa: F811
    mappe = _frisch(ort)
    (mappe / "knotenweg").symlink_to(ort / "draussen")
    rumpf, typ = _formular({"scene": (None, json.dumps(SZENE).encode()), "model": ("m.glb", b"glTF" + bytes(64))})
    with _Flaeche(server_modul, mappe) as adresse:
        code, d = _post(adresse, "/bruecke/jobs", rumpf, typ)
    assert code == 409 and "«knotenweg»" in json.dumps(d, ensure_ascii=False)
    assert not _stand(ort / "draussen")


def test_die_frage_an_den_assistenten_vermerkt_nichts_draussen(ort, server_modul):  # noqa: F811
    """Der Server gibt ihr die Ablage der Mappe nur, wenn sie in der Mappe liegt."""
    mappe = _frisch(ort)
    server = server_modul.baue_server(ordner=str(mappe), anschluss=0)
    try:
        klasse = server.RequestHandlerClass
        anfrage = klasse.__new__(klasse)
        assert anfrage._ablage_oder_keine() == mappe / "knotenweg"
        (mappe / "knotenweg").symlink_to(ort / "draussen")
        assert anfrage._ablage_oder_keine() is None
    finally:
        server.server_close()
    quelle = Path(server_modul.__file__).read_text(encoding="utf-8")
    assert quelle.count("type(self).ablage\n") == 1 and "(type(self).ablage)" not in quelle


def test_eine_genannte_ablage_darf_liegen_wo_sie_will(ort, server_modul):  # noqa: F811
    mappe = _frisch(ort)
    tuer = mappe / "knotenweg"
    tuer.symlink_to(ort / "draussen")
    server = server_modul.baue_server(ordner=str(mappe), anschluss=0, ablage=tuer)
    try:
        klasse = server.RequestHandlerClass
        assert klasse._ablage(klasse.__new__(klasse)) == tuer
    finally:
        server.server_close()


# ================================================= Satz 4: getauscht zwischen Prüfen und Schreiben

def _tausche(ordner: Path, ziel: Path) -> None:
    if ordner.exists():
        ordner.rename(ordner.with_name(ordner.name + "-weg"))
    ordner.symlink_to(ziel, target_is_directory=True)


@pytest.mark.skipif(not bruecke._IM_ORDNER, reason="geht hier nur relativ zu einem offenen Ordner")
@pytest.mark.parametrize("wann", ["nach dem Prüfen", "beim Öffnen", "nach dem Öffnen"])
@pytest.mark.parametrize("ordner", ["eingang", "speicher"])
def test_ein_tausch_dazwischen_schreibt_nicht_hinaus(ort, monkeypatch, ordner, wann):
    mappe, draussen = _frisch(ort), ort / "draussen"
    (mappe / ordner).mkdir()
    getauscht = []

    def tausche_einmal():
        if not getauscht:
            getauscht.append(1)
            _tausche(mappe / ordner, draussen)
    if wann == "beim Öffnen":
        echt_mkdir = os.mkdir

        def mkdir(pfad, *a, **k):
            if pfad == ordner and k.get("dir_fd") is not None:
                tausche_einmal()
            return echt_mkdir(pfad, *a, **k)
        monkeypatch.setattr(os, "mkdir", mkdir)
    elif wann == "nach dem Prüfen":
        echt = projekt._fuehrt_hinaus

        def fuehrt_hinaus(wurzel, name):
            antwort = echt(wurzel, name)
            if name == ordner:
                tausche_einmal()
            return antwort
        monkeypatch.setattr(projekt, "_fuehrt_hinaus", fuehrt_hinaus)
    else:
        echt_im = bruecke.ersetze_im

        def ersetze_im(griff, pfad, name):
            if pfad.name == ordner:
                tausche_einmal()
            return echt_im(griff, pfad, name)
        monkeypatch.setattr(bruecke, "ersetze_im", ersetze_im)
    with contextlib.suppress(*ABSAGE, kette.GraphError):
        arbeitsgang.rechne_skizze(mappe, SKIZZE, ausfuehrer=_tabelle(_Modell()))
    assert getauscht and not _stand(draussen)
    assert not list(mappe.glob("*.json.teil")) and not list(mappe.glob(f"{Path(SKIZZE).stem}-*.png"))


def test_wird_laeufe_zwischen_zwei_schritten_getauscht_haelt_der_naechste_an(ort):
    """Vor jedem Schritt wird neu geprüft; der Ordner entsteht nie durch die Verknüpfung."""
    mappe, draussen = _frisch(ort), ort / "draussen"
    tabelle = _tabelle(_Modell())
    echt = tabelle[kette.ART_GEOMETRIE]

    def geometrie(**kw):
        antwort = echt(**kw)
        _tausche(mappe / "laeufe", draussen)
        return antwort
    ergebnis = arbeitsgang.rechne_skizze(mappe, SKIZZE, ausfuehrer={**tabelle, kette.ART_GEOMETRIE: geometrie})
    assert not _stand(draussen) and not ergebnis["bilder"]
    assert "hinauszeigt" in json.dumps(ergebnis["lauf"], ensure_ascii=False, default=str)


def test_eine_abzweigung_unter_windows_gilt_auch(ort, monkeypatch):
    mappe = _frisch(ort)
    (mappe / "eingang").mkdir()
    echt = Path.lstat
    monkeypatch.setattr(Path, "lstat", lambda p: SimpleNamespace(
        st_mode=stat.S_IFDIR, st_reparse_tag=0xA0000003) if p.name == "eingang" else echt(p))
    monkeypatch.setattr(os, "readlink", lambda p: "\\\\?\\" + str(ort / "draussen"))
    with pytest.raises(projekt.SchreibtHinaus, match="«eingang»"):
        projekt.pruefe_schreibwege(mappe, "eingang")


def test_ohne_offene_ordner_schreibt_es_auch(ort, monkeypatch):
    """Der Weg von Windows, nachgestellt: prüfen, dann schreiben."""
    monkeypatch.setattr(bruecke, "_IM_ORDNER", False)
    mappe = _frisch(ort)
    assert arbeitsgang.rechne_skizze(mappe, SKIZZE, ausfuehrer=_tabelle(_Modell()))["bilder"]
    assert len(list((mappe / "eingang").glob("*.png"))) == 1
    shutil.rmtree(mappe / "eingang")
    (mappe / "eingang").symlink_to(ort / "draussen")
    with pytest.raises(projekt.SchreibtHinaus), projekt.ersetze_in_der_mappe(mappe, "eingang", "x.png"):
        pass
    assert not _stand(ort / "draussen")


# ================================================= Satz 5: in der Mappe bleibt alles, wie es war

@pytest.mark.parametrize("wie", ["gewöhnlich", "Ordner in der Mappe", "ganzer Weg"])
def test_verknuepfungen_in_der_mappe_gehen_weiter(ort, wie):
    mappe = _frisch(ort)
    if wie != "gewöhnlich":
        for name in ("eingang", "laeufe", "speicher"):
            ziel = mappe / "gross" / name
            ziel.mkdir(parents=True)
            (mappe / name).symlink_to(ziel if wie == "ganzer Weg" else f"gross/{name}", target_is_directory=True)
    for _ in range(2):                                            # das zweite Mal aus dem Speicher
        ergebnis = arbeitsgang.rechne_skizze(mappe, SKIZZE, ausfuehrer=_tabelle(_Modell()))
        assert len(ergebnis["bilder"]) == 1
        assert projekt.datei_in_der_mappe(mappe, ergebnis["bilder"][0])
    eingang, = (mappe / "eingang").glob("*.png")
    assert arbeitsgang.bildlesen.lies_png_farben(eingang)[0][0] == ROT
    assert not [p for p in mappe.rglob("*") if p.name.endswith((".teil", ".tmp"))]
    assert any(k["aus_cache"] for k in ergebnis["lauf"]["knoten"].values())


def test_eine_mappe_hinter_einer_verknuepfung_rechnet_wie_bisher(ort):
    mappe = _frisch(ort)
    tuer = ort / "wolke"
    tuer.symlink_to(mappe, target_is_directory=True)
    assert arbeitsgang.rechne_skizze(tuer, SKIZZE, ausfuehrer=_tabelle(_Modell()))["bilder"]
    assert (mappe / "eingang").is_dir()


def test_an_der_stelle_des_startbilds_liegt_eine_verknuepfung_in_der_mappe(ort):
    """Ersetzt wird die Verknüpfung; die Zeichnung, auf die sie zeigt, bleibt heil."""
    mappe = _frisch(ort)
    (mappe / "eingang").mkdir()
    ziel = mappe / "eingang" / arbeitsgang._eingangsname(SKIZZE)
    ziel.symlink_to(mappe / SKIZZE)
    vorher = (mappe / SKIZZE).read_bytes()
    assert arbeitsgang.rechne_skizze(mappe, SKIZZE, ausfuehrer=_tabelle(_Modell()))["bilder"]
    assert (mappe / SKIZZE).read_bytes() == vorher and not ziel.is_symlink()


# ================================================= Runde 2: die Vorführkette löscht auch

@pytest.mark.parametrize("neu", [False, True])
def test_die_vorfuehrkette_laeuft_mit_diesen_attrappen_durch(ort, neu):
    """Sonst wären ihre Proben grün, weil sie früh scheitert."""
    assert _fahre_kette(_frisch(ort), neu=neu) == 0


@pytest.mark.parametrize("name", ["speicher", "laeufe", "eingang", vorfuehrkette.PROTOKOLLDATEI])
def test_die_vorfuehrkette_sagt_warum_sie_nicht_beginnt(ort, capsys, name):
    mappe, draussen = _frisch(ort), ort / "draussen"
    for koeder, inhalt in KOEDER.items():
        (draussen / koeder).write_text(inhalt, "utf-8")
    (mappe / name).symlink_to(draussen / "fremd.json" if name.endswith(".txt") else draussen)
    vorher = _spuren(ort)
    assert _fahre_kette(mappe, neu=True) == 1
    satz = capsys.readouterr().out
    assert f"«{name}»" in satz and "Entferne diese Verknüpfung" in satz and str(ort) not in satz
    assert _spuren(ort) == vorher, "auch in der Mappe ist nichts geschrieben und nichts gelöscht"


def test_mit_neu_geht_nur_was_die_kette_selbst_angelegt_hat(ort):
    mappe = _frisch(ort)
    assert _fahre_kette(mappe) == 0
    speicher = mappe / "speicher"
    urteile = [p for p in speicher.glob("*.json") if json.loads(p.read_text("utf-8"))["art"] == kette.ART_QA]
    fremd = {"fremd.json": "[1, 2]", "kaputt.json": "{", "urteil.json": json.dumps({"art": kette.ART_QA}),
             "notiz.txt": "x", ("A" * 64) + ".json": "{"}
    for name, inhalt in fremd.items():
        (speicher / name).write_text(inhalt, "utf-8")
    eigen = speicher / ("c" * 64 + ".json")
    eigen.write_text("{", "utf-8")
    with contextlib.suppress(RuntimeError):
        with pytest.MonkeyPatch.context() as m:
            m.setattr(vorfuehrkette._Lauf, "alles", lambda *_: (_ for _ in ()).throw(RuntimeError("nur bis hierher")))
            _fahre_kette(mappe, neu=True)
    assert urteile and not any(p.exists() for p in urteile) and not eigen.exists()
    assert {n: (speicher / n).read_text("utf-8") for n in fremd} == fremd


@pytest.mark.skipif(not bruecke._IM_ORDNER, reason="geht hier nur relativ zu einem offenen Ordner")
def test_wird_speicher_beim_loeschen_getauscht_bleibt_draussen_alles(ort, monkeypatch):
    mappe, draussen = _frisch(ort), ort / "draussen"
    (mappe / "speicher").mkdir()
    for ordner in (mappe / "speicher", draussen):
        (ordner / ("a" * 64 + ".json")).write_text("{}", "utf-8")
    speicher = arbeitsgang.SpeicherDerMappe(mappe)
    vorher = _stand(draussen)
    _tausche(mappe / "speicher", draussen)
    with pytest.raises(kette.GraphError, match="hinauszeigt"):
        speicher.verwirf("a" * 64)
    assert _stand(draussen) == vorher


def test_das_protokoll_darf_in_der_mappe_verknuepft_sein(ort):
    mappe = _frisch(ort)
    (mappe / "akten").mkdir()
    (mappe / "akten" / "p.txt").write_text("", "utf-8")
    (mappe / vorfuehrkette.PROTOKOLLDATEI).symlink_to("akten/p.txt")
    assert _fahre_kette(mappe) == 0 and _fahre_kette(mappe) == 0
    assert "Lauf 2 | " in (mappe / "akten" / "p.txt").read_text("utf-8")


# ------------------------------------------------- Runde 2: heile Mappen rechnen weiter

@pytest.mark.parametrize("name", ["eingang", "laeufe", "speicher"])
def test_ein_ganzer_weg_ueber_den_namen_unter_dem_die_mappe_offen_ist(ort, name):
    mappe = _frisch(ort)
    (ort / "wolke").symlink_to(mappe.parent, target_is_directory=True)
    offen = ort / "wolke" / mappe.name
    (mappe / "gross" / name).mkdir(parents=True)
    (mappe / name).symlink_to(offen / "gross" / name, target_is_directory=True)
    assert len(arbeitsgang.rechne_skizze(offen, SKIZZE, ausfuehrer=_tabelle(_Modell()))["bilder"]) == 1


def _sperre_ordner(monkeypatch, *enden: str) -> None:
    """Wie ``chmod 000``; die Proben laufen auch als root, und der liest alles."""
    def zu(pfad):
        return any(str(pfad).endswith(e) for e in enden)
    echt_scandir, echt_lstat = os.scandir, Path.lstat

    def scandir(pfad="."):
        if zu(pfad):
            raise PermissionError(13, "Permission denied", str(pfad))
        return echt_scandir(pfad)

    def lstat(pfad):
        if zu(pfad.parent):
            raise PermissionError(13, "Permission denied", str(pfad))
        return echt_lstat(pfad)
    monkeypatch.setattr(os, "scandir", scandir)
    monkeypatch.setattr(Path, "lstat", lstat)


@pytest.mark.parametrize("wie", ["Ordner", "Verknüpfung in der Mappe"])
def test_ein_alter_ordner_der_sich_nicht_lesen_laesst_haelt_nicht_an(ort, monkeypatch, wie):
    mappe = _frisch(ort)
    (mappe / "laeufe").mkdir()
    if wie == "Ordner":
        (mappe / "laeufe" / "alt").mkdir()
    else:
        (mappe / "archiv" / "alt").mkdir(parents=True)
        (mappe / "laeufe" / "alt").symlink_to("../archiv/alt")
    _sperre_ordner(monkeypatch, "laeufe/alt", "archiv/alt")
    assert len(arbeitsgang.rechne_skizze(mappe, SKIZZE, ausfuehrer=_tabelle(_Modell()))["bilder"]) == 1


def test_in_einen_ordner_der_sich_nicht_lesen_laesst_wird_nicht_gerechnet(ort, monkeypatch):
    """Dort könnte eine Verknüpfung liegen, die niemand sieht."""
    mappe = _frisch(ort)
    (mappe / "laeufe" / "schritt").mkdir(parents=True)
    _sperre_ordner(monkeypatch, "laeufe/schritt")
    with pytest.raises(projekt.ProjektError, match="«laeufe/schritt».*nicht lesen.*Prüfe seine Rechte"):
        projekt.lege_arbeitsordner(mappe, mappe / "laeufe" / "schritt")


# ------------------------------------------------- Runde 2: jede Prüfung mit ihrer Probe

def test_vor_dem_schritt_zaehlt_auch_was_im_ordner_liegt(ort):
    mappe = _frisch(ort)
    schritt = mappe / "laeufe" / "schritt"
    schritt.mkdir(parents=True)
    (schritt / "beauty.png").symlink_to(ort / "draussen" / "fremd.png")
    with pytest.raises(projekt.SchreibtHinaus, match="«laeufe/schritt/beauty.png»"):
        projekt.lege_arbeitsordner(mappe, schritt)


def test_beim_ersetzen_des_modells_kommt_der_satz_vor_der_sperre(ort, monkeypatch):
    mappe = _frisch(ort)
    (mappe / "quelle").symlink_to(ort / "draussen")
    monkeypatch.setattr(arbeitsgang, "_nimm_sperre", lambda *_: pytest.fail("schon die Sperre geschrieben"))
    with pytest.raises(arbeitsgang.ArbeitsgangError, match="«quelle».*Entferne diese Verknüpfung"):
        arbeitsgang.ersetze_modell(mappe, ort / "quelle/Haus.glb")


@pytest.mark.skipif(not bruecke._IM_ORDNER, reason="geht hier nur relativ zu einem offenen Ordner")
def test_wird_speicher_beim_rechnen_getauscht_bleibt_das_bild(ort):
    """Ein Ergebnis, das sich nicht speichern lässt, kostet den Lauf nicht; der Grund steht dabei."""
    mappe, draussen = _frisch(ort), ort / "draussen"
    tabelle = _tabelle(_Modell())
    echt = tabelle[kette.ART_GEOMETRIE]

    def geometrie(**kw):
        _tausche(mappe / "speicher", draussen)
        return echt(**kw)
    ergebnis = arbeitsgang.rechne_skizze(mappe, SKIZZE, ausfuehrer={**tabelle, kette.ART_GEOMETRIE: geometrie})
    assert len(ergebnis["bilder"]) == 1 and not _stand(draussen)
    assert all("hinauszeigt" in k["cache_fehler"] for k in ergebnis["lauf"]["knoten"].values())


def test_der_satz_kommt_auch_bei_einem_grossen_modell_an(ort, server_modul):  # noqa: F811
    """Bleibt der Rumpf ungelesen, reisst die Verbindung ab, bevor der Satz da ist."""
    mappe = _frisch(ort)
    (mappe / "knotenweg").symlink_to(ort / "draussen")
    rumpf, typ = _formular({"scene": (None, json.dumps(SZENE).encode()),
                            "model": ("m.glb", b"glTF" + bytes(24 * 2 ** 20))})
    with _Flaeche(server_modul, mappe) as adresse:
        code, d = _post(adresse, "/bruecke/jobs", rumpf, typ)
    assert code == 409 and "«knotenweg»" in json.dumps(d, ensure_ascii=False) and not _stand(ort / "draussen")
