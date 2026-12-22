"""A1391 «Eigener Ordner bleibt voll»: Was jemand selbst eingehängt hat, löscht der Abruf nie.

Der Befund (Gegenlesung A1363 Runde 2, 22.12.2026): War «.abruf-teil» selbst eingehängt, galt alles darin
als unbekannt und kam weg. Gefahren wird der echte Abruf gegen den Stellvertreter aus A1202.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest
from test_a1202_abruf_fortsetzen import BILD, TIEFE, buehne  # noqa: F401 (Fixture)
from test_a1363_nur_geprueft import _beim_laden, _eigener, _halb, _soll

from aiimaging import gewichte_abruf as ga


def _haenge_ein(monkeypatch, *orte):
    monkeypatch.setattr(ga, "_eingehaengt", lambda p: Path(p) in orte)


def _abgewiesen(b):
    satz = b.aus[-1]
    assert f"«{ga.WERKSTATT}»" in satz and "Nächster Schritt" in satz and str(b.ordner) not in satz, satz
    assert not b.quelle.anfragen, "nichts laden, was nicht ankommen darf"
    return satz


# ------------------------------------------------------------------------------------- Satz 1
def test_ist_die_werkstatt_eingehaengt_haelt_der_abruf_an(buehne, monkeypatch):  # noqa: F811
    buehne.ordner.mkdir()
    ort = _eigener(buehne.ordner / ga.WERKSTATT)
    _haenge_ein(monkeypatch, ort)
    assert buehne.lauf() == 2, buehne.text
    assert len(list(ort.iterdir())) == 3 and "aushängen" in _abgewiesen(buehne)


def test_ist_die_werkstatt_ein_verweis_haelt_der_abruf_an(buehne, tmp_path):  # noqa: F811
    buehne.ordner.mkdir()
    eigene = _eigener(tmp_path / "eigene")
    (buehne.ordner / ga.WERKSTATT).symlink_to(eigene, target_is_directory=True)
    assert buehne.lauf() == 2, buehne.text
    assert len(list(eigene.iterdir())) == 3 and "Verweis entfernen" in _abgewiesen(buehne)


@pytest.mark.skipif(os.name != "nt", reason="Junctions gibt es nur unter Windows")
def test_ist_die_werkstatt_eine_junction_haelt_der_abruf_an(buehne, tmp_path):  # noqa: F811
    import _winapi
    buehne.ordner.mkdir()
    eigene = _eigener(tmp_path / "eigene")
    _winapi.CreateJunction(str(eigene), str(buehne.ordner / ga.WERKSTATT))
    assert buehne.lauf() == 2, buehne.text
    assert len(list(eigene.iterdir())) == 3 and _abgewiesen(buehne)


ECHT = """
import subprocess, sys
from pathlib import Path
from aiimaging import gewichte_abruf as ga
o, wo = Path(sys.argv[1]), sys.argv[2]
ort = o / "modelle" / ga.WERKSTATT / wo
ort.mkdir(parents=True)
subprocess.run(["mount", "--bind", str(o / "eigene"), str(ort)], check=True)
try:
    with ga._werkstatt(o / "modelle", ga.GEWICHTE):
        print("betreten", end=" ")
except ga.Abgewiesen:
    print("abgewiesen", end=" ")
print(len(list((o / "eigene").iterdir())))
"""


@pytest.mark.parametrize("wo,wie", [("", "abgewiesen"), ("unbekannt", "betreten"), (BILD, "betreten"),
                                    (f"{BILD}/transformer", "betreten"), ("a/b/c", "betreten")])
def test_wirklich_eingehaengt_bleibt_voll(tmp_path, wo, wie):
    unshare = shutil.which("unshare")
    if not unshare or subprocess.run([unshare, "-rm", "true"], capture_output=True).returncode:
        pytest.skip("hier darf die Probe nichts einhängen")
    _eigener(tmp_path / "eigene")
    r = subprocess.run([unshare, "-rm", sys.executable, "-c", ECHT, str(tmp_path), wo], capture_output=True,
                       text=True, env={**os.environ, "PYTHONPATH": str(Path(ga.__file__).parents[1])}, timeout=60)
    assert r.stdout.split() == [wie, "3"], r.stdout + r.stderr


# ------------------------------------------------------------------------------------- Satz 2
@pytest.mark.parametrize("wo", ["", BILD, f"{BILD}/vae", "unbekannt", "unbekannt/tief"])
def test_die_regel_gilt_fuer_jeden_ordner_den_das_raeumen_betritt(buehne, monkeypatch, wo):  # noqa: F811
    """Direkt am Räumen: Das Eingehängte bleibt, das Übrige daneben kommt trotzdem weg."""
    werkstatt = buehne.ordner / ga.WERKSTATT
    ort = werkstatt / wo
    ort.mkdir(parents=True, exist_ok=True)
    for n in range(3):
        (ort / f"foto{n}.jpg").write_bytes(b"meins")
    _haenge_ein(monkeypatch, ort)
    if wo:
        (werkstatt / "rest.bin").write_bytes(b"x")
        (ort.parent / "rest.bin").write_bytes(b"x")
    ga._aufraeumen(werkstatt, buehne.ordner, buehne.gewichte)
    assert len(list(ort.glob("foto*.jpg"))) == 3
    assert not list(werkstatt.rglob("rest.bin"))


def test_waehrend_des_ladens_eingehaengt_bleibt_auch_voll(buehne, monkeypatch):  # noqa: F811
    ort, orte = buehne.ordner / ga.WERKSTATT, []
    monkeypatch.setattr(ga, "_eingehaengt", lambda p: Path(p) in orte)

    def tun():
        (ort / "foto.jpg").write_bytes(b"meins")
        orte.append(ort)
    _beim_laden(buehne, tun)
    buehne.lauf()
    assert (ort / "foto.jpg").read_bytes() == b"meins"


def test_eine_eingehaengte_datei_zieht_nicht_mit_um(buehne, monkeypatch):  # noqa: F811
    datei = _halb(buehne) / "transformer" / "teil-1.safetensors"
    orte = []
    monkeypatch.setattr(ga, "_eingehaengt", lambda p: Path(p) in orte)
    _beim_laden(buehne, lambda: orte.append(datei))
    assert buehne.lauf(BILD) == 3 and datei.exists() and not (buehne.ordner / BILD).exists()


# ------------------------------------------------------------------------------------- Satz 3
def test_ein_gewoehnlicher_rest_wird_geraeumt_oder_fortgesetzt(buehne):  # noqa: F811
    werkstatt = _halb(buehne).parent
    (werkstatt / "alt" / "tief").mkdir(parents=True)
    (werkstatt / "alt" / "tief" / "x.bin").write_bytes(b"x")
    (werkstatt / "lose.bin").write_bytes(b"x")
    (werkstatt / TIEFE).mkdir()
    (werkstatt / TIEFE / "model.safetensors.teil").write_bytes(b"x")      # zu klein zum Fortsetzen
    assert buehne.lauf(BILD) == 0, buehne.text
    assert buehne.bereiche[0].startswith("bytes="), "fortgesetzt, nicht neu geholt"
    assert buehne.dateien() == _soll(buehne, BILD) and buehne.richtig(BILD) and not werkstatt.exists()


@pytest.mark.skipif(not os.path.isdir("/dev/shm") or not os.access("/dev/shm", os.W_OK),
                    reason="hier gibt es kein zweites Laufwerk")
def test_ein_modellordner_auf_einem_anderen_laufwerk_ist_kein_hindernis(buehne):  # noqa: F811
    """Der Modellordner als Verweis auf die grosse Platte: üblich, und kein Grund anzuhalten."""
    with tempfile.TemporaryDirectory(dir="/dev/shm") as gross:
        buehne.ordner.symlink_to(gross, target_is_directory=True)
        _halb(buehne)
        assert buehne.lauf(BILD) == 0, buehne.text
        assert buehne.bereiche[0].startswith("bytes=") and buehne.richtig(BILD)
        assert os.listdir(gross) == [BILD]


def test_laesst_sich_eines_nicht_loeschen_kommt_das_uebrige_trotzdem_weg(buehne, monkeypatch):  # noqa: F811
    """Ein Rest kann viele GB gross sein; eine einzelne sperrige Datei darf ihn nicht festhalten."""
    ort = buehne.ordner / ga.WERKSTATT / "alt"
    ort.mkdir(parents=True)
    for n in range(5):
        (ort / f"{n}.bin").write_bytes(b"x")
    echt = os.unlink

    def unlink(p, *a, **k):
        if os.path.basename(os.fspath(p)) == "2.bin":
            raise PermissionError(13, "nein", str(p))
        return echt(p, *a, **k)
    monkeypatch.setattr(os, "unlink", unlink)
    assert buehne.lauf() == 0, buehne.text
    assert [p.name for p in ort.iterdir()] == ["2.bin"]
