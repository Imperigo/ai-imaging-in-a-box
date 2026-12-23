"""A1607 «Keine Probe schläft still»: Der Lauf nennt, was er auslässt, und der Bericht zeigt sein Zeichen."""
from __future__ import annotations

import ast
import gc
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

import auslassungen
from aiimaging import abholer, bericht_pdf, geometrie_qa
from conftest import blender_fehlt, gleiche_kamera, ifc_fehlt
from test_a1210_bericht_pdf import mappe, textauszug  # noqa: F401

PROBEN = Path(__file__).resolve().parent
WURZEL = PROBEN.parent


# --------------------------------------------------------------------------------- Der Prüflauf

def _lauf(tmp_path, name: str, text: str, **umgebung) -> subprocess.CompletedProcess:
    """Ein eigener Prüflauf mit unserer ``conftest.py`` und einer erfundenen Probendatei."""
    ordner = tmp_path / "tests"
    ordner.mkdir(exist_ok=True)
    for datei in ("conftest.py", "auslassungen.py"):
        shutil.copy(PROBEN / datei, ordner / datei)
    (ordner / name).write_text("import pytest\n" + text, encoding="utf-8")
    env = {k: w for k, w in os.environ.items() if not k.startswith(("AIIMAGING_", "PYTEST_"))}
    env["PYTHONPATH"] = os.pathsep.join([str(WURZEL / "src"), *sys.path])
    return subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--rootdir", str(tmp_path),
         str(ordner / name)],
        capture_output=True, text=True, timeout=120, env={**env, **umgebung}, cwd=tmp_path)


AUS = 'def test_gut():\n    pass\n\n@pytest.mark.skipif(True, reason="{}")\ndef test_aus():\n    assert False\n'


def test_eine_neue_auslassung_macht_den_lauf_rot(tmp_path):
    lauf = _lauf(tmp_path, "test_neu.py", AUS.format("heute keine Lust"))
    assert lauf.returncode == 1, lauf.stdout
    assert "1 x heute keine Lust\n    tests/test_neu.py::test_aus\n" in lauf.stdout
    # Am Zeilenanfang: So findet sie der Schritt «Die Proben» in pruefung.yml.
    assert ("\nERROR tests/test_neu.py::test_aus - ausgelassen, steht nicht in "
            "tests/auslassungen.py: heute keine Lust\n") in lauf.stdout


@pytest.mark.parametrize("text", [
    'pytest.skip("heute keine Lust", allow_module_level=True)\n',
    '@pytest.fixture\ndef f():\n    pytest.skip("heute keine Lust")\ndef test_aus(f):\n    pass\n',
    'def test_aus():\n    pytest.skip("heute keine Lust")\n',
    '@pytest.mark.skip\ndef test_aus():\n    pass\n',
], ids=["ganze Datei", "Vorrichtung", "in der Probe", "ohne Grund"])
def test_jede_art_auslassung_wird_gesehen(tmp_path, text):
    lauf = _lauf(tmp_path, "test_neu.py", text)
    assert lauf.returncode == 1, lauf.stdout
    assert "\nERROR tests/test_neu.py" in lauf.stdout


def test_ohne_blender_bleibt_der_lauf_gruen_und_nennt_die_probe(tmp_path):
    lauf = _lauf(tmp_path, "test_neu.py", AUS.format("Blender fehlt"),
                 AIIMAGING_BLENDER=str(tmp_path / "gibt es nicht"))
    assert lauf.returncode == 0, lauf.stdout
    assert "1 Proben ausgelassen" in lauf.stdout
    assert "1 x Blender fehlt\n    tests/test_neu.py::test_aus\n" in lauf.stdout


@pytest.mark.parametrize("grund", ["Blender fehlt", "Blender oder .venv-ifc fehlt"])
def test_blender_fehlt_gilt_nicht_wo_das_produkt_es_findet(tmp_path, grund):
    """Der Fall der sechs Proben: Blender war da, sie suchten es am falschen Ort."""
    da = {"AIIMAGING_BLENDER": sys.executable, "AIIMAGING_IFC_PYTHON": sys.executable}
    lauf = _lauf(tmp_path, "test_neu.py", AUS.format(grund), **da)
    assert lauf.returncode == 1, lauf.stdout
    assert "der Grund stimmt nicht" in lauf.stdout


def test_eine_weggefallene_auslassung_und_ein_roter_lauf_bleiben_wie_sie_sind(tmp_path):
    assert _lauf(tmp_path, "test_gut.py", "def test_gut():\n    pass\n").returncode == 0
    rot = _lauf(tmp_path, "test_rot.py", "def test_rot():\n    assert False\n")
    assert rot.returncode == 1 and "ausgelassen" not in rot.stdout


def _gruende(datei: Path):
    """Jeder Grund, den eine Probendatei nennen kann, auch wo er hier nicht eintritt."""
    def wort(k):
        if isinstance(k, ast.Constant):
            return str(k.value)
        if isinstance(k, ast.JoinedStr):
            return "".join(v.value if isinstance(v, ast.Constant) else "X" for v in k.values)
        if isinstance(k, ast.BinOp):
            links, rechts = wort(k.left), wort(k.right)
            return None if links is None else links + (rechts or "X")
        return None

    for k in ast.walk(ast.parse(datei.read_text(encoding="utf-8"))):
        ruf = ast.unparse(k.func) if isinstance(k, ast.Call) else ""
        if ruf in ("pytest.skip", "pytest.importorskip", "pytest.mark.skip", "pytest.mark.skipif"):
            grund = next((s.value for s in k.keywords if s.arg == "reason"), None)
            if grund is None and ruf == "pytest.importorskip":
                yield f"could not import '{wort(k.args[0])}'"
            elif (text := wort(grund or (k.args[0] if k.args else None))) is not None:
                yield text


def test_jeder_grund_der_sammlung_steht_in_der_liste():
    """Sonst wird der Lauf erst auf dem Rechner rot, auf dem der Grund zum ersten Mal eintritt."""
    fehlt = {"blender_fehlt": True, "ifc_fehlt": True}
    offen = [f"{d.name}: {g}" for d in sorted(PROBEN.glob("test_*.py")) if d != Path(__file__)
             for g in _gruende(d) if auslassungen.mangel(d.name, g, **fehlt)]
    assert offen == []


def test_niemand_sucht_blender_auf_eigene_faust():
    eigen = [d.name for d in sorted(PROBEN.glob("test_*.py")) if d != Path(__file__)
             and 'which("blender")' in d.read_text(encoding="utf-8")]
    assert eigen == []


# ---------------------------------------------------------------------- Was die sechs Proben prüfen

@pytest.mark.skipif(blender_fehlt() or ifc_fehlt(), reason="Blender oder .venv-ifc fehlt")
def test_von_sich_aus_rahmt_der_abholer_das_bauwerk_und_rechnet(tmp_path):
    """Gegenstück zu den zwei Grundstücks-Proben in ``test_kettenlauf_echt``, die nach der Szene rahmen."""
    from test_kettenlauf_echt import _auftragsordner, _echte_glb, _lauf as kettenlauf
    assert abholer.RAHMUNG_NACH_BAUWERK is True
    glb = _echte_glb(tmp_path, "--gelaende")
    antwort, protokoll, _ = kettenlauf(tmp_path, _auftragsordner(tmp_path, glb))
    assert protokoll["render"] and antwort["ergebnis"]["images"]
    assert "NICHT GERENDERT (Rahmung)" not in antwort["ergebnis"]["qa"]["verdict"]["reason"]


def _kamera(weiteste: float, naechste: float, **mehr) -> dict:
    return {"auge": [1.0, 2.0, 1.7], "sichtweite": {
        "clip_end_m": 1000.0, "weiteste_m": weiteste, "naechste_m": naechste,
        "grund": f"die weiteste Ecke der Szene liegt {weiteste:.0f} m vom Standpunkt."}, **mehr}


def test_die_kamera_mit_umgebung_darf_nur_weiter_sehen():
    ohne = _kamera(16.9, 11.1)
    gleiche_kamera(ohne, _kamera(33.2, 0.0))
    falsch = [_kamera(12.0, 0.0), _kamera(33.2, 14.0), _kamera(33.2, 0.0, auge=[1.0, 2.0, 1.8]),
              _kamera(33.2, 0.0, neu=1)]
    satz, ende = _kamera(33.2, 0.0), _kamera(33.2, 0.0)
    satz["sichtweite"]["grund"] = ohne["sichtweite"]["grund"]
    ende["sichtweite"]["clip_end_m"] = 900.0
    for mit in (*falsch, satz, ende):
        with pytest.raises(AssertionError):
            gleiche_kamera(ohne, mit)


# ------------------------------------------------------------------------ Die wacklige Probe A1428

def test_ein_fremder_ordner_zaehlt_nicht_zum_eigenen_wegraeumen(monkeypatch):
    from test_a1428_rueckfrage import _Raeumen
    fremd = [tempfile.TemporaryDirectory(prefix="visbox-modell-", ignore_cleanup_errors=True)]
    raeumen = _Raeumen(monkeypatch, 0)
    pfad = Path(fremd[0].name)
    with pytest.warns(ResourceWarning):
        fremd.clear()
        gc.collect()
    assert not pfad.exists()
    assert not raeumen.laeuft.is_set() and raeumen.weg == raeumen.ausdruecklich == []
    eigen = tempfile.TemporaryDirectory(prefix="visbox-modell-")
    eigen.cleanup()
    assert raeumen.weg == raeumen.ausdruecklich == [Path(eigen.name).name]


# --------------------------------------------------------------------------------- Der Satz im PDF

def _seite(mappe, grund: str) -> str:  # noqa: F811
    projekt, wurzel = mappe
    projekt["bilder"][0]["herkunft"]["grund"] = grund
    return " ".join(textauszug(bericht_pdf.baue(projekt, wurzel))[1].split())


def test_der_satz_der_pruefung_steht_ohne_fragezeichen_im_pdf(mappe):  # noqa: F811
    karte = [float(i % 7 + i // 16) for i in range(256)]
    satz = geometrie_qa.geometrie_gate(karte, karte)["begruendung"]
    assert satz.startswith("Score 1.000 ≥ Schwelle 0.65"), satz
    seite = _seite(mappe, satz)
    assert "Begründung: Score 1.000, Schwelle 0.65 (" in seite
    assert "?" not in seite


def test_darunter_bleibt_das_zeichen_und_andere_saetze_bleiben_unberuehrt(mappe):  # noqa: F811
    assert "Score 0.310 < Schwelle 0.65" in _seite(mappe, "Score 0.310 < Schwelle 0.65 (x).")
    assert "Breite ? 3 m" in _seite(mappe, "Breite ≥ 3 m")
