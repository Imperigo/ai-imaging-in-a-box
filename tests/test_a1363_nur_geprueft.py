"""A1363 · «Nur Geprüftes im Modellordner»: Aus der Werkstatt des Abrufs wandert nur, was in der Tabelle steht.

Seit A1202 bleibt der Ordner eines angefangenen Gewichts liegen und wird am Ende ganz umbenannt. Der
Stellvertreter der Quelle ist der aus A1202 (127.0.0.1), der Abruf ist der echte.
"""
from __future__ import annotations

import dataclasses
import os
import re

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
    "andere Schreibweise": "Model_Index.json.bak",
}


@pytest.mark.parametrize("fall", FREMD)
def test_was_nicht_in_der_tabelle_steht_kommt_nicht_in_den_modellordner(buehne, fall):  # noqa: F811
    fremd = _halb(buehne) / FREMD[fall]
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
    assert re.search(r"Dieses Konto .*fortsetzen.* oder .*löschen", satz.split("Nächster Schritt: ")[1], re.I), satz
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
