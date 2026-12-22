"""A1363 · «Nur Geprüftes im Modellordner»: Aus der Werkstatt des Abrufs wandert nur, was in der Tabelle steht.

Seit A1202 bleibt der Ordner eines angefangenen Gewichts liegen und wird am Ende ganz umbenannt. Der
Stellvertreter der Quelle ist der aus A1202 (127.0.0.1), der Abruf ist der echte.
"""
from __future__ import annotations

import dataclasses
import os
import re
import shutil
import stat
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_a1202_abruf_fortsetzen import BILD, TIEFE, buehne  # noqa: F401 (Fixture)

from aiimaging import gewichte_abruf as ga


def _halb(b, schluessel=BILD, datei="teil-2.safetensors"):
    """Ein Abruf, der in ``datei`` abbrach; der Ordner des Gewichts in der Werkstatt."""
    b.halb(datei)
    assert b.lauf(schluessel) == 3
    b.quelle.antwort = None
    ort = b.ordner / ga.WERKSTATT / schluessel
    assert ort.is_dir()
    return ort


def _egal(ordner):
    """Unterscheidet das Laufwerk Gross und Klein nicht?"""
    return (ordner / ga.WERKSTATT.upper()).exists()


def _soll(b, schluessel):
    return sorted(f"{schluessel}/{d.pfad}" for d in b.eintrag(schluessel).dateien)


# ------------------------------------------------------------------------------------- Satz 1
FREMD = {
    "fremde Datei": "notiz.txt",
    "fremde Datei im Unterordner": "transformer/fremd.safetensors",
    "Datei einer alten Aufteilung": "transformer/teil-1-von-3.safetensors",
    "bekannter Name am falschen Ort": "vae/teil-1.safetensors",
    "alter Unterordner": "alt/tief/teil-9.safetensors",
    "übriger Stand": "transformer/teil-1.safetensors.stand",
    "halber Stand": "vae/teil-2.safetensors.stand-neu",
    "verstecktes": ".DS_Store",
    "Name mit Zeilenumbruch": "a\nb.bin",
    "andere Endung": "Model_Index.json.bak",
    "nur Gross und Klein verschieden": "Model_Index.json",
    "Unterordner nur Gross und Klein verschieden": "VAE/teil-2.safetensors",
}


@pytest.mark.parametrize("fall", FREMD)
def test_was_nicht_in_der_tabelle_steht_kommt_nicht_in_den_modellordner(buehne, fall):  # noqa: F811
    fremd = _halb(buehne) / FREMD[fall]
    if "Gross und Klein" in fall and _egal(buehne.ordner):
        pytest.skip("hier wäre das dieselbe Datei")
    fremd.parent.mkdir(parents=True, exist_ok=True)
    fremd.write_bytes(b"x" * 100)
    assert buehne.lauf(BILD) == 0, buehne.text
    assert buehne.dateien() == _soll(buehne, BILD) and buehne.richtig(BILD)
    ordner = {str(p.relative_to(buehne.ordner / BILD)) for p in (buehne.ordner / BILD).rglob("*") if p.is_dir()}
    assert ordner == {"transformer", "vae"}
    assert buehne.bereiche[0].startswith("bytes="), "das Angefangene wurde fortgesetzt, nicht neu geholt"


def test_neue_aufteilung_laesst_keine_alten_gewichte_liegen(buehne):  # noqa: F811
    """Eine neue Visbox teilt dasselbe Gewicht anders auf: Was sie nicht kennt, geht vor der Platzfrage weg."""
    ort = _halb(buehne)
    g = buehne.eintrag(BILD)
    neu = dataclasses.replace(g, dateien=tuple(d for d in g.dateien if d.pfad != "transformer/teil-1.safetensors"))
    gewichte = tuple(neu if x is g else x for x in buehne.gewichte)
    platz = []

    def frei(_):
        platz.append((ort / "transformer").exists())
        return 1 << 50
    assert buehne.lauf(BILD, gewichte=gewichte, frei=frei) == 0, buehne.text
    assert platz[-1] is False, "die alte Datei belegte noch Platz, als er gezählt wurde"
    assert buehne.dateien() == sorted(f"{BILD}/{d.pfad}" for d in neu.dateien)


def test_was_waehrend_des_ladens_dazukommt_bleibt_auch_draussen(buehne):  # noqa: F811
    ort = buehne.ordner / ga.WERKSTATT / TIEFE

    def antwort(h):
        (ort / "dazu").mkdir(exist_ok=True)
        (ort / "dazu" / "x.bin").write_bytes(b"x")
        return False
    buehne.quelle.antwort = antwort
    assert buehne.lauf() == 0 and buehne.dateien() == _soll(buehne, TIEFE)
    assert not (buehne.ordner / TIEFE / "dazu").exists()


def test_ein_verweis_wird_entfernt_und_sein_ziel_bleibt(buehne, tmp_path):  # noqa: F811
    ausserhalb = tmp_path / "eigene"
    ausserhalb.mkdir()
    (ausserhalb / "bild.png").write_bytes(b"meins")
    ort = buehne.ordner / ga.WERKSTATT / TIEFE

    def antwort(h):
        if not (ort / "verweis").is_symlink():
            (ort / "verweis").symlink_to(ausserhalb, target_is_directory=True)
        return False
    buehne.quelle.antwort = antwort
    assert buehne.lauf() == 0, buehne.text
    assert buehne.dateien() == _soll(buehne, TIEFE) and not (buehne.ordner / TIEFE / "verweis").is_symlink()
    assert (ausserhalb / "bild.png").read_bytes() == b"meins"


def test_laesst_sich_fremdes_nicht_entfernen_kommt_nichts_in_den_modellordner(buehne, monkeypatch):  # noqa: F811
    fremd = _halb(buehne) / "notiz.txt"
    fremd.write_bytes(b"x")
    echt = os.unlink

    def unlink(p, *a, **k):
        if os.fspath(p).endswith("notiz.txt"):
            raise PermissionError(13, "nein", str(p))
        return echt(p, *a, **k)
    monkeypatch.setattr(os, "unlink", unlink)
    assert buehne.lauf(BILD) in (2, 3)
    assert not (buehne.ordner / BILD).exists() and "geprüft im Modellordner" not in buehne.text
    satz = next(z for z in buehne.aus if "wurde nicht geholt" in z)
    assert str(buehne.ordner) not in satz and "notiz" not in satz and "Nächster Schritt" in satz, satz


def test_ein_unterbrochener_abruf_behaelt_was_er_fortsetzen_kann(buehne):  # noqa: F811
    ort = _halb(buehne)
    da = sorted(str(p.relative_to(ort)) for p in ort.rglob("*") if p.is_file())
    assert da == ["model_index.json", "transformer/teil-1.safetensors", "vae/teil-2.safetensors.stand",
                  "vae/teil-2.safetensors.teil"]


# ------------------------------------------------------------------------------------- Satz 2
def test_ein_anderes_konto_hat_begonnen_der_satz_sagt_wer_handeln_muss(buehne, monkeypatch):  # noqa: F811
    _halb(buehne)
    echt = os.geteuid()
    monkeypatch.setattr(os, "geteuid", lambda: echt + 1)
    assert buehne.lauf(BILD) == 2
    satz = buehne.aus[-1]
    assert "einem anderen Konto" in satz and "Nächster Schritt" in satz
    assert re.search(r"^Das andere Konto muss .*fortsetzen.* oder .*löschen", satz.split("Nächster Schritt: ")[1], re.I), satz
    assert "AIIMAGING_MODELLE" in satz, "der Weg, der ohne das andere Konto geht"
    import pwd
    assert pwd.getpwuid(echt).pw_name not in satz and str(echt) not in satz and str(buehne.ordner) not in satz


# ------------------------------------------------------------------------------------- Satz 3
def test_die_daten_sind_auf_der_platte_bevor_der_stand_sie_verspricht(buehne, monkeypatch):  # noqa: F811
    """Gezählt wird, was beim letzten ``fsync`` wirklich in der Datei stand, nicht, was geschrieben wurde."""
    monkeypatch.setattr(ga, "BLOCK", 1000)         # kleiner als der Puffer, damit ein fehlendes flush auffällt
    sicher, staende = {}, []
    fsync, ersetze = os.fsync, os.replace

    def merke(fd):
        fsync(fd)
        st = os.fstat(fd)
        sicher[st.st_ino] = st.st_size

    def pruefe(von, nach, **k):
        if str(nach).endswith(".stand"):
            stand = int(open(von, encoding="ascii").read().split()[1])
            teil = os.stat(str(nach).removesuffix(".stand") + ".teil").st_ino
            staende.append((stand, sicher.get(teil, 0)))
            assert sicher.get(os.stat(von).st_ino) == os.stat(von).st_size, "der Stand selbst war nicht gesichert"
        return ersetze(von, nach, **k)
    monkeypatch.setattr(os, "fsync", merke)
    monkeypatch.setattr(os, "replace", pruefe)
    buehne.halb(bis=buehne.eintrag(TIEFE).groesse // 2 + 333)
    assert buehne.lauf() == 3
    assert len(staende) > 3 and all(auf_platte >= stand for stand, auf_platte in staende), staende


# ------------------------------------------------------------------------------------- Runde 2, M1
FERTIG = "geprüft im Modellordner"


def _beim_laden(b, tun):
    """``tun()`` einmal, während die Quelle die nächste Datei schickt."""
    offen = [tun]

    def antwort(_):
        if offen:
            offen.pop()()
        return False
    b.quelle.antwort = antwort


@pytest.mark.parametrize("fall", ["Verweis", "gelöscht", "kürzer", "Ordner"])
def test_fehlt_am_ende_eine_datei_heisst_es_nie_fertig(buehne, tmp_path, fall):  # noqa: F811
    datei = _halb(buehne) / "transformer" / "teil-1.safetensors"
    eigene = tmp_path / "eigene.safetensors"
    eigene.write_bytes(datei.read_bytes())

    def tun():
        datei.unlink()
        if fall == "Verweis":
            datei.symlink_to(eigene)
        elif fall == "kürzer":
            datei.write_bytes(b"x")
        elif fall == "Ordner":
            datei.mkdir()
    _beim_laden(buehne, tun)
    assert buehne.lauf(BILD) == 3, buehne.text
    assert FERTIG not in buehne.text and not (buehne.ordner / BILD).exists()
    satz = next(z for z in buehne.aus if "wurde nicht geholt" in z)
    assert "fehlt" in satz and "Nächster Schritt" in satz and str(buehne.ordner) not in satz, satz
    assert eigene.exists()
    buehne.quelle.antwort = None
    assert buehne.lauf(BILD) == 0 and buehne.richtig(BILD), "der nächste Lauf holt das Fehlende"
    assert buehne.dateien() == _soll(buehne, BILD)


def test_ein_laufwerk_das_namen_anders_zeigt_verliert_keine_datei(tmp_path, monkeypatch):
    """Manche Laufwerke zeigen «Transformer» als «transformer» und meinen dieselbe Datei."""
    (tmp_path / "Transformer").mkdir()
    (tmp_path / "Transformer" / "Teil-1.bin").write_bytes(b"x")
    (tmp_path / "Transformer" / "fremd.bin").write_bytes(b"x")
    if not _wie_egal(tmp_path, monkeypatch):
        pytest.skip("nur auf einem Laufwerk nachzustellen, das Gross und Klein unterscheidet")
    ga._nur_dateien(tmp_path, {"transformer/teil-1.bin"})
    assert sorted(p.name for p in tmp_path.rglob("*") if p.is_file()) == ["Teil-1.bin"]


def test_eine_zweite_harte_verknuepfung_zaehlt_nicht_als_andere_schreibweise(tmp_path):
    (tmp_path / "teil.bin").write_bytes(b"x")
    try:
        os.link(tmp_path / "teil.bin", tmp_path / "Teil.bin")
    except OSError:
        pytest.skip("hier wäre das dieselbe Datei, oder das Laufwerk kennt keine harten Verknüpfungen")
    ga._nur_dateien(tmp_path, {"teil.bin"})
    assert [p.name for p in tmp_path.iterdir()] == ["teil.bin"]


def _wie_egal(ordner, monkeypatch):
    """``os.stat`` und ``os.lstat`` finden «transformer/teil-1.bin» auch unter der anderen Schreibweise."""
    if (ordner / "transformer").exists():
        return False
    for name in ("stat", "lstat"):
        echt = getattr(os, name)

        def such(p, *a, _echt=echt, **k):
            if isinstance(p, (str, os.PathLike)):
                p = os.fspath(p).replace("transformer", "Transformer").replace("teil-1", "Teil-1")
            return _echt(p, *a, **k)
        monkeypatch.setattr(os, name, such)
    return True


# ------------------------------------------------------------------------------------- Runde 2, M2
def _eigener(ordner):
    ordner.mkdir()
    for n in range(3):
        (ordner / f"foto{n}.jpg").write_bytes(b"meins")
    return ordner


@pytest.mark.parametrize("wann", ["schon im Rest", "während des Ladens"])
def test_ein_eingehaengter_ordner_wird_nie_betreten(buehne, monkeypatch, wann):  # noqa: F811
    ort = _halb(buehne)
    monkeypatch.setattr(ga, "_eingehaengt", lambda p: Path(p).name == "eigene", raising=False)
    if wann == "schon im Rest":
        _eigener(ort / "eigene")
    else:
        _beim_laden(buehne, lambda: _eigener(ort / "eigene"))
    assert buehne.lauf(BILD) == 3, buehne.text
    assert len(list((ort / "eigene").iterdir())) == 3
    assert FERTIG not in buehne.text and not (buehne.ordner / BILD).exists()
    satz = next(z for z in buehne.aus if "wurde nicht geholt" in z)
    assert "eingehängt" in satz and "nicht angerührt" in satz and "Nächster Schritt" in satz
    assert str(buehne.ordner) not in satz and "eigene" not in satz
    if wann == "schon im Rest":
        assert not buehne.quelle.anfragen, "erst laden und dann ablehnen kostet Stunden"
    shutil.rmtree(ort / "eigene")
    buehne.quelle.antwort = None
    assert buehne.lauf(BILD) == 0 and buehne.richtig(BILD) and buehne.dateien() == _soll(buehne, BILD)


@pytest.mark.parametrize("wo", ["unbekannt", f"{BILD}", f"{BILD}/tief/unten"])
def test_auch_ein_rest_der_sonst_wegkommt_behaelt_eingehaengtes(buehne, monkeypatch, wo):  # noqa: F811
    """Zu klein zum Fortsetzen oder ohne Eintrag: Der ganze Ordner käme weg, samt dem Eingehängten."""
    ort = buehne.ordner / ga.WERKSTATT / wo
    ort.mkdir(parents=True)
    monkeypatch.setattr(ga, "_eingehaengt", lambda p: Path(p).name == "eigene", raising=False)
    _eigener(ort / "eigene")
    assert buehne.lauf(TIEFE) == 0, buehne.text
    assert len(list((ort / "eigene").iterdir())) == 3 and buehne.richtig(TIEFE)
    assert any("eingehängt" in z and "nicht angerührt" in z for z in buehne.aus), buehne.text


ECHT = """
import subprocess, sys
from pathlib import Path
from aiimaging import gewichte_abruf as ga
o = Path(sys.argv[1])
subprocess.run(["mount", "--bind", str(o / "eigene"), str(o / "rest/tief/hier")], check=True)
print(ga._eingehaengt(o / "rest/tief/hier"), ga._eingehaengt(o / "rest/tief"), ga._fremder_ort(o / "rest"))
ga._entferne(o / "rest")
print(len(list((o / "eigene").iterdir())), (o / "rest/tief/hier/foto0.jpg").exists())
"""


def test_ein_wirklich_eingehaengter_ordner_wird_erkannt(tmp_path):
    """Auf demselben Laufwerk eingehängt: ``os.path.ismount`` sieht das nicht."""
    unshare = shutil.which("unshare")
    if not unshare or subprocess.run([unshare, "-rm", "true"], capture_output=True).returncode:
        pytest.skip("hier darf die Probe nichts einhängen")
    _eigener(tmp_path / "eigene")
    (tmp_path / "rest" / "tief" / "hier").mkdir(parents=True)
    r = subprocess.run([unshare, "-rm", sys.executable, "-c", ECHT, str(tmp_path)], capture_output=True, text=True,
                       env={**os.environ, "PYTHONPATH": str(Path(ga.__file__).parents[1])}, timeout=60)
    assert r.stdout.split("\n")[:2] == ["True False True", "3 True"], r.stdout + r.stderr


def test_eine_ordnerverknuepfung_unter_windows_wird_erkannt(tmp_path, monkeypatch):
    """Junction: für Python kein Verweis, sondern ein Ordner mit Kennung. Cloud-Ordner haben eine andere."""
    if os.name == "nt":
        import _winapi
        _eigener(tmp_path / "eigene")
        _winapi.CreateJunction(str(tmp_path / "eigene"), str(tmp_path / "verknüpft"))
        assert ga._eingehaengt(tmp_path / "verknüpft") and not ga._eingehaengt(tmp_path / "eigene")
        return
    kennung = {"junction": 0xA0000003, "cloud": 0x9000001A}
    echt = os.lstat

    def lstat(p, *a, **k):
        name = os.path.basename(os.fspath(p))
        if name in kennung:
            return SimpleNamespace(st_mode=stat.S_IFDIR | 0o755, st_reparse_tag=kennung[name], st_dev=1, st_ino=1)
        return echt(p, *a, **k)
    (tmp_path / "junction").mkdir()
    (tmp_path / "cloud").mkdir()
    monkeypatch.setattr(os, "lstat", lstat)
    assert ga._eingehaengt(tmp_path / "junction") and not ga._eingehaengt(tmp_path / "cloud")
