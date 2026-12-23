"""A1500 «Prüflauf hat Luft»: Kein Teil der Prüfung kommt in die Nähe der Zeitgrenze.

Gerechnet wird mit dem, was ``tools/proben_teil.py`` über jede Datei weiss: gemessene Sekunden,
auf die Maschinen von GitHub umgerechnet, oder für Dateien ohne Messwert eine Schätzung aus der
Zahl ihrer Fälle. Gefahren wird der echte Weg: die Befehle aus ``pruefung.yml`` und das Werkzeug.
"""
from __future__ import annotations

import importlib.util
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

WURZEL = Path(__file__).resolve().parents[1]
WERKZEUG = WURZEL / "tools" / "proben_teil.py"
ABLAUF = WURZEL / ".github" / "workflows" / "pruefung.yml"

#: Aus dem Auftrag: höchstens zehn Minuten je Teil.
HOECHSTENS = 600


def _werkzeug():
    spec = importlib.util.spec_from_file_location("proben_teil", WERKZEUG)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


def _von() -> int:
    """So viele Teile fährt GitHub wirklich: aus der Matrix der Prüfstrecke."""
    jobs = yaml.safe_load(ABLAUF.read_text(encoding="utf-8"))["jobs"]
    return len(jobs["proben"]["strategy"]["matrix"]["teil"])


def _gerechnet(werkzeug, wurzel: Path) -> list[int]:
    """Sekunden je Teil: Auftakt des Jobs plus die Gewichte seiner Dateien."""
    return [
        round(werkzeug.AUFTAKT + sum(werkzeug.gewicht(d, wurzel) for d in teil))
        for teil in werkzeug.teile(_von(), wurzel)
    ]


def _nachbau(tmp_path: Path) -> Path:
    """Die ganze Sammlung als Kopie, in die eine Probe Dateien legen darf."""
    shutil.copytree(WURZEL / "tests", tmp_path / "tests",
                    ignore=shutil.ignore_patterns("__pycache__"))
    return tmp_path


def test_jeder_teil_bleibt_gerechnet_unter_zehn_minuten():
    zeiten = _gerechnet(_werkzeug(), WURZEL)
    assert max(zeiten) <= HOECHSTENS, zeiten


def test_eine_neue_datei_ohne_messwert_wird_nach_ihren_faellen_geschaetzt(tmp_path):
    werkzeug = _werkzeug()
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_wenig.py").write_text(
        "def test_a():\n    pass\n", encoding="utf-8")
    (tmp_path / "tests" / "test_viel.py").write_text(
        "import pytest\n"
        "@pytest.mark.parametrize('x', [1, 2, 3, 4, 5])\n"
        "@pytest.mark.parametrize('y', ('a', 'b'))\n"
        "def test_b(x, y):\n    pass\n"
        "class TestC:\n"
        "    def test_d(self):\n        pass\n"
        "    async def test_e(self):\n        pass\n",
        encoding="utf-8")
    assert werkzeug.faelle(tmp_path / "tests" / "test_wenig.py") == 1
    assert werkzeug.faelle(tmp_path / "tests" / "test_viel.py") == 12
    wenig = werkzeug.gewicht("tests/test_wenig.py", tmp_path)
    viel = werkzeug.gewicht("tests/test_viel.py", tmp_path)
    assert viel == pytest.approx(12 * wenig)
    assert wenig > 0


def test_mehrere_hundert_neue_proben_kippen_keinen_teil(tmp_path):
    """Was die 0.4.1 noch bringt: 20 neue Dateien mit je 40 Fällen, keine mit Messwert."""
    werkzeug = _werkzeug()
    wurzel = _nachbau(tmp_path)
    vorher = sum(_gerechnet(werkzeug, wurzel))
    for i in range(20):
        (wurzel / "tests" / f"test_neu_{i:02}.py").write_text(
            "".join(f"def test_{n}():\n    pass\n" for n in range(40)), encoding="utf-8")
    nachher = _gerechnet(werkzeug, wurzel)
    assert sum(nachher) - vorher > 60, "die neuen Fälle zählen nicht"
    assert max(nachher) <= HOECHSTENS, nachher


def test_eine_datei_die_sich_nicht_lesen_laesst_zaehlt_trotzdem(tmp_path):
    """Ein Syntaxfehler gehört pytest, nicht der Aufteilung: Die Datei bleibt im Teil und wird dort rot."""
    werkzeug = _werkzeug()
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_kaputt.py").write_text("def test_(:\n", encoding="utf-8")
    assert werkzeug.gewicht("tests/test_kaputt.py", tmp_path) > 0
    assert werkzeug.teile(1, tmp_path) == [["tests/test_kaputt.py"]]


def test_die_pruefstrecke_nimmt_die_zahl_der_teile_aus_der_matrix():
    """Stünde die Zahl ein zweites Mal da, könnte ein Teil still wegfallen."""
    jobs = yaml.safe_load(ABLAUF.read_text(encoding="utf-8"))["jobs"]
    lauf = next(s for s in jobs["proben"]["steps"] if s.get("name") == "Die Proben")["run"]
    assert "python tools/proben_teil.py ${{ matrix.teil }} ${{ strategy.job-total }}" in lauf
    assert jobs["proben"]["strategy"]["matrix"]["teil"] == list(range(1, _von() + 1))


@pytest.mark.parametrize("teil, von", [(7, 6), (0, 6)])
def test_ein_teil_ausserhalb_der_zahl_bricht_ab(teil, von):
    """Eine Matrix mit Lücke (etwa 1, 2, 3, 7) macht den Lauf rot, statt Dateien auszulassen."""
    lauf = subprocess.run([sys.executable, str(WERKZEUG), str(teil), str(von)],
                          capture_output=True, text=True, timeout=60)
    assert lauf.returncode != 0 and lauf.stdout == ""


@pytest.mark.parametrize("matrix, gruen", [
    ("[1, 2, 3, 4, 5, 6, 7, 8]", True),
    ("[1, 1, 3, 4, 5, 6, 7, 8]", False),  # Teil 1 doppelt, Teil 2 fiele weg
    ("[1, 2, 3, 4, 5, 6, 7]", False),
    ("[1, 2, 3, 4, 5, 6, 7, 9]", False),
])
def test_jeder_teil_prueft_selbst_dass_die_matrix_lueckenlos_ist(tmp_path, matrix, gruen):
    """Die Proben, die das sonst prüfen, liegen selbst in einem Teil: fiele er weg, schwiege alles."""
    (tmp_path / "tools").mkdir()
    (tmp_path / ".github" / "workflows").mkdir(parents=True)
    shutil.copy(WERKZEUG, tmp_path / "tools" / "proben_teil.py")
    text = ABLAUF.read_text(encoding="utf-8")
    echt = "teil: [1, 2, 3, 4, 5, 6, 7, 8]"
    assert echt in text
    (tmp_path / ".github" / "workflows" / "pruefung.yml").write_text(
        text.replace(echt, f"teil: {matrix}"), encoding="utf-8")
    lauf = subprocess.run(
        [sys.executable, str(tmp_path / "tools" / "proben_teil.py"), "wache", "8"],
        capture_output=True, text=True, timeout=60)
    assert (lauf.returncode == 0) is gruen, lauf.stderr
    assert lauf.stdout == ""


def test_die_wache_steht_im_probenschritt_jedes_teils():
    jobs = yaml.safe_load(ABLAUF.read_text(encoding="utf-8"))["jobs"]
    lauf = next(s for s in jobs["proben"]["steps"] if s.get("name") == "Die Proben")["run"]
    wache = "python tools/proben_teil.py wache ${{ strategy.job-total }}"
    assert wache in lauf and lauf.index(wache) < lauf.index("python -m pytest")
