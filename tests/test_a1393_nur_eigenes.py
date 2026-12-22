"""A1393 «Bausteine räumen nur Eigenes»: Beim Holen der Bausteine verschwindet nie eine fremde Datei.

Der Befund (Gegenlesung A1363 Runde 2, 22.12.2026): Fehlte im Blender-Ordner das Programm, kam der ganze Ordner
weg, samt eigenen Add-ons. Und jede Datei «….teil» im Ordner der Bausteine galt als halb geladen. Gefahren wird
der echte Lauf gegen den Stellvertreter aus A1206.
"""
from __future__ import annotations

import dataclasses
import io
import os
import py_compile
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest
import test_a1206_bausteine as T
from test_a1206_bausteine import _platz, server  # noqa: F401 (Fixtures)

from aiimaging import bausteine as B

ALT = f"{T.TOP}.alt"


@pytest.fixture
def lauf(server, tmp_path, monkeypatch):  # noqa: F811
    T._heim(monkeypatch, tmp_path)
    return T._lauf(server)


def _schreibe(p: Path, inhalt: bytes = b"meins") -> Path:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(inhalt)
    return p


def _ohne_programm(lauf) -> Path:
    """Einmal geholt, dann fehlt das Programm: der Ordner, wie Visbox ihn angelegt hat, ohne «blender»."""
    assert T._holen(lauf)[0] == 0
    top = lauf.ordner / "blender" / T.TOP
    (top / "blender").unlink()
    return top


def _haenge_ein(monkeypatch, *orte):
    monkeypatch.setattr("aiimaging.gewichte_abruf._eingehaengt", lambda p: Path(p) in orte)


# ------------------------------------------------------------------------------------- Satz 1
def test_eigenes_im_blender_ordner_bleibt_und_der_satz_sagt_wo(lauf):
    top = _ohne_programm(lauf)
    _schreibe(top / "5.2" / "scripts" / "addons" / "meins.py")
    rc, aus, fehler = T._holen(lauf)
    assert rc == 0 and B.da(lauf, "blender"), fehler
    assert (top.with_name(ALT) / "5.2" / "scripts" / "addons" / "meins.py").read_bytes() == b"meins"
    (satz,) = [z for z in aus.splitlines() if ALT in z]
    assert "gelöscht" in satz and str(lauf.ordner) not in satz, satz


def test_eine_geaenderte_datei_ist_auch_etwas_eigenes(lauf):
    top = _ohne_programm(lauf)
    datei = next((p for p in sorted(top.rglob("*")) if p.is_file()), None) or top / "blender"
    _schreibe(datei, b"von mir umgeschrieben")
    datei.chmod(0o644)
    assert T._holen(lauf)[0] == 0 and B.da(lauf, "blender")
    assert (top.with_name(ALT) / datei.relative_to(top)).read_bytes() == b"von mir umgeschrieben"


def test_ein_leerer_eigener_ordner_bleibt_auch(lauf):
    top = _ohne_programm(lauf)
    (top / "portable" / "config").mkdir(parents=True)
    assert T._holen(lauf)[0] == 0 and (top.with_name(ALT) / "portable" / "config").is_dir()


def test_ein_zweites_mal_ueberschreibt_das_erste_nicht(lauf):
    for n in range(3):
        _schreibe(_ohne_programm(lauf) / "notiz.txt", str(n).encode())
        assert T._holen(lauf)[0] == 0
    alte = sorted(lauf.ordner.glob(f"blender/{ALT}*/notiz.txt"))
    assert sorted(p.read_bytes() for p in alte) == [b"0", b"1", b"2"]


def test_liegt_nur_von_visbox_angelegtes_da_bleibt_kein_alter_ordner(lauf):
    """Ein alter Blender belegt 1,2 GB; ohne Eigenes darin wird er ersetzt wie bisher."""
    _ohne_programm(lauf)
    rc, aus, _ = T._holen(lauf)
    assert rc == 0 and B.da(lauf, "blender") and "«" + ALT not in aus
    assert sorted(p.name for p in (lauf.ordner / "blender").iterdir()) == ["_geladen", T.TOP]


@pytest.mark.parametrize("da", [True, False], ids=["mit Ziel", "ohne Ziel"])
def test_ist_der_blender_ordner_ein_verweis_bleibt_sein_ziel(lauf, tmp_path, da):
    eigene = tmp_path / "eigene"
    if da:
        _schreibe(eigene / "foto.jpg")
    top = lauf.ordner / "blender" / T.TOP
    top.parent.mkdir(parents=True)
    top.symlink_to(eigene, target_is_directory=True)
    rc, _, fehler = T._holen(lauf)
    assert rc == 0 and B.da(lauf, "blender") and not top.is_symlink(), fehler
    assert os.readlink(top.with_name(ALT)) == str(eigene)
    assert not da or os.listdir(eigene) == ["foto.jpg"]


def test_ist_der_blender_ordner_eingehaengt_wird_nichts_geladen(lauf, monkeypatch):
    top = lauf.ordner / "blender" / T.TOP
    foto = _schreibe(top / "foto.jpg")
    _haenge_ein(monkeypatch, top)
    geladen, echt = [], B.lade
    monkeypatch.setattr(B, "lade", lambda url, *a, **k: (geladen.append(url), echt(url, *a, **k)))
    rc, _, fehler = T._holen(lauf)
    assert rc == 3 and foto.read_bytes() == b"meins"
    (satz,) = [z for z in fehler.splitlines() if "Blender" in z]
    assert "aushängen" in satz and T.TOP in satz and str(lauf.ordner) not in satz
    assert not [u for u in geladen if T.TOP in u]


# ------------------------------------------------ Satz 1, Patch 0002: was Blender selbst anlegt, und der Inhalt
QUELLE, UEBERSETZT = "5.2/scripts/start.py", "5.2/scripts/__pycache__/start.cpython-313.pyc"


@pytest.fixture
def gestartet(server, tmp_path, monkeypatch):  # noqa: F811
    """Wie ``_ohne_programm``, nur liegen im Archiv auch eine Python-Quelle und ein Verweis, wie im echten."""
    puffer = io.BytesIO()
    with tarfile.open(fileobj=puffer, mode="w:xz") as t:
        for name, daten in (("blender", b"#!/bin/sh\n"), (QUELLE, b"a = 1\n"), ("lib/libx.so.1", b"eins"),
                            ("lib/libx.so.2", b"zwei")):
            info = tarfile.TarInfo(f"{T.TOP}/{name}")
            info.size, info.mode = len(daten), 0o755
            t.addfile(info, io.BytesIO(daten))
        info = tarfile.TarInfo(f"{T.TOP}/lib/libx.so")
        info.type, info.linkname = tarfile.SYMTYPE, "libx.so.1"
        t.addfile(info)
    echt = T._inhalt
    monkeypatch.setattr(T, "_inhalt", lambda f: puffer.getvalue() if f.schluessel == "blender" else echt(f))
    T._heim(monkeypatch, tmp_path)
    lauf = T._lauf(server)
    return lauf, _ohne_programm(lauf)


def _alte(top: Path) -> list[str]:
    return sorted(p.name for p in top.parent.iterdir() if p.name.startswith(ALT))


@pytest.mark.parametrize("stufe", [-1, 1, 2])
def test_was_python_beim_start_uebersetzt_ist_nichts_eigenes(gestartet, stufe):
    """Ein einziger Start von Blender legt rund 480 solche Einträge an; sonst blieben jedes Mal 1,2 GB liegen."""
    lauf, top = gestartet
    p = py_compile.compile(str(top / QUELLE), optimize=stufe, doraise=True)
    assert Path(p).parent.name == "__pycache__"
    rc, aus, fehler = T._holen(lauf)
    assert rc == 0 and B.da(lauf, "blender") and not (top / UEBERSETZT).parent.exists(), fehler
    assert _alte(top) == [] and ALT not in aus


def test_massgebend_ist_die_quelle_im_archiv_nicht_die_im_alten_ordner(gestartet):
    lauf, top = gestartet
    _schreibe(top / UEBERSETZT)
    (top / QUELLE).unlink()
    assert T._holen(lauf)[0] == 0 and _alte(top) == [] and (top / QUELLE).is_file()


@pytest.mark.parametrize("name", [
    "5.2/scripts/__pycache__/meins.cpython-313.pyc", "5.2/scripts/__pycache__/notiz.txt",
    "5.2/scripts/__pycache__/start.py", "5.2/scripts/__pycache__/start.pyc", "5.2/scripts/start.cpython-313.pyc",
    "5.2/scripts/__pycache__/start.cpython-313.jpg",
    "5.2/scripts/__pycache__/start.cpython-313.pyc/foto.jpg", "5.2/scripts/__pycache__/fotos/start.cpython-313.pyc",
    "5.2/addons/meins/__pycache__/start.cpython-313.pyc", "__pycache__/start.cpython-313.pyc"])
def test_alles_andere_in_pycache_bleibt_eigenes(gestartet, name):
    lauf, top = gestartet
    _schreibe(top / UEBERSETZT) if not name.startswith(UEBERSETZT) else None
    _schreibe(top / name)
    assert T._holen(lauf)[0] == 0
    assert _alte(top) == [ALT] and (top.with_name(ALT) / name).read_bytes() == b"meins"


@pytest.mark.parametrize("was", ["Ordner", "Datei"])
def test_ein_verweis_statt_des_uebersetzten_bleibt_eigenes(gestartet, tmp_path, was):
    lauf, top = gestartet
    ziel = _schreibe(tmp_path / "eigene" / Path(UEBERSETZT).name)
    p = top / UEBERSETZT
    p, ziel = (p.parent, ziel.parent) if was == "Ordner" else (p, ziel)
    p.parent.mkdir(exist_ok=True)
    p.symlink_to(ziel)
    assert T._holen(lauf)[0] == 0 and _alte(top) == [ALT] and ziel.exists()
    assert os.readlink(top.with_name(ALT) / p.relative_to(top)) == str(ziel)


def test_gleich_gross_und_gleich_alt_ist_noch_nicht_gleich(gestartet):
    lauf, top = gestartet
    p = top / QUELLE
    vorher = p.stat()
    p.write_bytes(b"a = 2\n")
    os.utime(p, ns=(vorher.st_atime_ns, vorher.st_mtime_ns))
    assert T._holen(lauf)[0] == 0 and (top.with_name(ALT) / QUELLE).read_bytes() == b"a = 2\n"


def test_ein_verweis_ins_leere_auf_dem_ablagenamen_bleibt(gestartet, tmp_path):
    lauf, top = gestartet
    _schreibe(top / "foto.jpg")
    top.with_name(ALT).symlink_to(tmp_path / "nicht-da")
    assert T._holen(lauf)[0] == 0 and _alte(top) == [ALT, f"{ALT}-2"]
    assert os.readlink(top.with_name(ALT)) == str(tmp_path / "nicht-da")
    assert (top.with_name(f"{ALT}-2") / "foto.jpg").read_bytes() == b"meins"


def test_eingehaengtes_im_alten_ordner_gilt_als_eigenes(gestartet, monkeypatch):
    """Auch wenn der Inhalt zufällig gleich ist: Was darunter liegt, ist eine andere Platte."""
    lauf, top = gestartet
    _haenge_ein(monkeypatch, top / "lib")
    assert T._holen(lauf)[0] == 0 and _alte(top) == [ALT]
    assert (top.with_name(ALT) / "lib" / "libx.so.1").read_bytes() == b"eins"


def test_ein_umgebogener_verweis_ist_etwas_eigenes(gestartet):
    lauf, top = gestartet
    (top / "lib" / "libx.so").unlink()
    (top / "lib" / "libx.so").symlink_to("libx.so.2")
    assert T._holen(lauf)[0] == 0 and os.readlink(top.with_name(ALT) / "lib" / "libx.so") == "libx.so.2"


def test_unveraendert_samt_verweis_wird_ersetzt(gestartet):
    lauf, top = gestartet
    assert T._holen(lauf)[0] == 0 and _alte(top) == [] and os.readlink(top / "lib" / "libx.so") == "libx.so.1"


# ------------------------------------------------------------------------------------- Satz 2
FREMD = ["plan.teil", "himmel/plan.teil", "umfeld/baum.glb.teil", "material/_zips/eigenes.zip.teil",
         "blender/skizze.teil", f"umfeld/{B.DATEIEN[1].datei}.teil", "blender/.entpackt-fotos/a.jpg",
         "umfeld/.entpackt-abcd1234/a.jpg"]


def test_fremde_teil_dateien_bleiben(lauf):
    for f in FREMD:
        _schreibe(lauf.ordner / f)
    assert T._holen(lauf)[0] == 0
    assert [f for f in FREMD if not (lauf.ordner / f).is_file()] == []


def test_auch_beim_abbruch_bleiben_fremde_teil_dateien(lauf, monkeypatch):
    for f in FREMD:
        _schreibe(lauf.ordner / f)
    halb = _schreibe(lauf.ordner / "himmel" / f"{B.DATEIEN[1].datei}.teil")

    def abbruch(_lauf):
        raise KeyboardInterrupt
    monkeypatch.setattr(B, "holen", abbruch)
    assert B.main([]) == 130
    assert [f for f in FREMD if not (lauf.ordner / f).is_file()] == [] and not halb.exists()


def _eigene_reste(ordner: Path) -> list[Path]:
    """Jeder Name, unter dem Visbox selbst etwas halb liegen lassen kann, aus der Tabelle gerechnet."""
    aus = [ordner / "umgebung.sh.teil"]
    for f in B.DATEIEN:
        if f.schluessel == "material":
            aus.append(ordner / "material" / "_zips" / f"{f.datei}.teil")
            aus += [ordner / "material" / f"{f.name}__{f.datei[:-4]}_{k}.jpg.teil" for k in B.KARTEN]
        else:
            aus.append(ordner / {"blender": "blender/_geladen", "himmel": "himmel"}[f.schluessel] / f"{f.datei}.teil")
    return aus


def test_die_eigenen_halben_dateien_kommen_alle_weg(tmp_path):
    reste = _eigene_reste(tmp_path)
    for p in (*reste, tmp_path / "blender" / ".entpackt-ab_d1234" / "tief" / "x"):
        _schreibe(p)
    B._halbe_weg(tmp_path)
    assert [p for p in tmp_path.rglob("*") if not p.is_dir()] == []
    assert not list((tmp_path / "blender").glob(".entpackt-*"))


def test_geraeumt_wird_nach_der_tabelle_des_laufs(server, tmp_path, monkeypatch):  # noqa: F811
    """Ein Lauf mit eigener Tabelle räumt deren Namen, nicht die der eingebauten."""
    T._heim(monkeypatch, tmp_path)
    alt = next(f.datei for f in B.DATEIEN if f.schluessel == "himmel")
    lauf = T._lauf(server, dateien=T._dateien(
        server, aendere=lambda f: dataclasses.replace(f, datei=f"neu_{alt}") if f.datei == alt else f))
    _ohne_programm(lauf)
    eigen = _schreibe(lauf.ordner / "himmel" / f"neu_{alt}.teil")
    fremd = _schreibe(lauf.ordner / "himmel" / f"{alt}.teil")
    assert T._holen(lauf)[0] == 0 and not eigen.exists() and fremd.exists()


def test_der_lauf_legt_keine_halbe_datei_unter_einem_unbekannten_namen_an(lauf, monkeypatch):
    """Wächter: Wer eine neue Stelle mit «.teil» baut, muss sie dem Räumen bekannt machen."""
    gesehen, echt = set(), os.replace

    def replace(von, nach, *a, **k):
        if str(von).endswith(".teil"):
            gesehen.add(Path(von))
        return echt(von, nach, *a, **k)
    monkeypatch.setattr(os, "replace", replace)
    assert T._holen(lauf)[0] == 0
    assert len(gesehen) > 20 and gesehen <= set(_eigene_reste(lauf.ordner))


# ------------------------------------------------------------------------------------- Satz 3
@pytest.mark.parametrize("wo", ["", "himmel", "material", "material/_zips", "blender", "blender/_geladen",
                                "blender/.entpackt-abcd1234", "blender/.entpackt-abcd1234/tief"])
@pytest.mark.parametrize("art", ["eingehängt", "Verweis"])
def test_eingehaengtes_und_verknuepftes_betritt_das_raeumen_nie(tmp_path, monkeypatch, wo, art):
    ordner, eigene = tmp_path / "bausteine", tmp_path / "eigene"
    ort = ordner / wo
    ort.parent.mkdir(parents=True, exist_ok=True)
    if art == "Verweis":
        eigene.mkdir()
        ort.symlink_to(eigene, target_is_directory=True)
    else:
        ort.mkdir(exist_ok=True)
        _haenge_ein(monkeypatch, ort)
    drin = [p for p in _eigene_reste(ordner) if p.is_relative_to(ort)] or [ort / "foto.jpg"]
    drin.append(ort / "eigen.teil")
    if wo in ("", "blender"):
        drin.append(ordner / "blender" / ".entpackt-abcd1234" / "foto.jpg")
    for p in drin:
        _schreibe(p)
    voll = [os.path.realpath(p) for p in drin]
    B._halbe_weg(ordner)
    assert [p for p in voll if not os.path.isfile(p)] == []


ECHT = """
import subprocess, sys
from pathlib import Path
from aiimaging import bausteine as B
o, wo = Path(sys.argv[1]), sys.argv[2]
ort = o / "bausteine" / wo
ort.mkdir(parents=True)
subprocess.run(["mount", "--bind", str(o / "eigene"), str(ort)], check=True)
B._halbe_weg(o / "bausteine")
print(len(list((o / "eigene").iterdir())))
"""


@pytest.mark.parametrize("wo", ["", "himmel", "umfeld", "blender/.entpackt-abcd1234", "blender/.entpackt-abcd1234/a"])
def test_wirklich_eingehaengt_bleibt_voll(tmp_path, wo):
    unshare = shutil.which("unshare")
    if not unshare or subprocess.run([unshare, "-rm", "true"], capture_output=True).returncode:
        pytest.skip("hier darf die Probe nichts einhängen")
    for name in ("foto.jpg", "plan.teil", f"{B.DATEIEN[1].datei}.teil"):
        _schreibe(tmp_path / "eigene" / name)
    r = subprocess.run([unshare, "-rm", sys.executable, "-c", ECHT, str(tmp_path), wo], capture_output=True,
                       text=True, env={**os.environ, "PYTHONPATH": str(Path(B.__file__).parents[1])}, timeout=60)
    assert r.stdout.split() == ["3"], r.stdout + r.stderr
