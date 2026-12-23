"""A1500 «Prüflauf hat Luft»: Kein Teil der Prüfung kommt in die Nähe der Zeitgrenze.

Gerechnet wird mit dem, was ``tools/proben_teil.py`` über jede Datei weiss: gemessene Sekunden,
auf die Maschinen von GitHub umgerechnet, oder für Dateien ohne Messwert eine Schätzung aus der
Zahl ihrer Fälle. Gefahren wird der echte Weg: die Befehle aus ``pruefung.yml`` und das Werkzeug.
"""
from __future__ import annotations

import importlib.util
import os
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
    ("[1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14]", True),
    ("[1, 1, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14]", False),  # Teil 1 doppelt, Teil 2 fiele weg
    ("[1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13]", False),
    ("[1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 15]", False),
])
def test_jeder_teil_prueft_selbst_dass_die_matrix_lueckenlos_ist(tmp_path, matrix, gruen):
    """Die Proben, die das sonst prüfen, liegen selbst in einem Teil: fiele er weg, schwiege alles."""
    (tmp_path / "tools").mkdir()
    (tmp_path / ".github" / "workflows").mkdir(parents=True)
    shutil.copy(WERKZEUG, tmp_path / "tools" / "proben_teil.py")
    text = ABLAUF.read_text(encoding="utf-8")
    echt = "teil: [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14]"
    assert echt in text
    (tmp_path / ".github" / "workflows" / "pruefung.yml").write_text(
        text.replace(echt, f"teil: {matrix}"), encoding="utf-8")
    lauf = subprocess.run(
        [sys.executable, str(tmp_path / "tools" / "proben_teil.py"), "wache", "14"],
        capture_output=True, text=True, timeout=60)
    assert (lauf.returncode == 0) is gruen, lauf.stderr
    assert lauf.stdout == ""


def test_die_wache_steht_im_probenschritt_jedes_teils():
    jobs = yaml.safe_load(ABLAUF.read_text(encoding="utf-8"))["jobs"]
    lauf = next(s for s in jobs["proben"]["steps"] if s.get("name") == "Die Proben")["run"]
    wache = "python tools/proben_teil.py wache ${{ strategy.job-total }}"
    assert wache in lauf and lauf.index(wache) < lauf.index("python -m pytest")


# --------------------------------------------------------------------------------------
# Runde 2: die langsamen Dateien der Kette Teil 2, und was eine neue langsame Datei verrät
# --------------------------------------------------------------------------------------

@pytest.mark.parametrize("datei, cloud", [
    ("tests/test_a1444_lauf_in_jedem_fenster.py", 175),
    ("tests/test_a1432_knopf_platz.py", 30),
    ("tests/test_a1470_halbe_anfrage.py", 17),
])
def test_die_langsamen_dateien_der_kette_teil_2_zaehlen_mit_ihrem_messwert(datei, cloud):
    assert (WURZEL / datei).is_file()
    assert _werkzeug().gewicht(datei) == pytest.approx(cloud * 1.51, rel=0.02)


def _junit(pfad: Path, zeiten: dict[str, float]) -> None:
    faelle = "".join(
        f'<testcase file="{d}" classname="x" name="t{i}" time="{s / 2}"/>'
        f'<testcase file="{d}" classname="x" name="u{i}" time="{s / 2}"/>'
        for i, (d, s) in enumerate(zeiten.items()))
    pfad.write_text(f"<testsuites><testsuite>{faelle}</testsuite></testsuites>", encoding="utf-8")


def _hinweis(xml: Path, sekunden: int) -> str:
    lauf = subprocess.run([sys.executable, str(WERKZEUG), "hinweis", str(xml), str(sekunden)],
                          capture_output=True, text=True, timeout=60)
    assert lauf.returncode == 0, lauf.stderr
    return lauf.stdout


def test_ueber_zehn_minuten_nennt_der_hinweis_die_langsamsten_dateien_ohne_messwert(tmp_path):
    bekannt = max(_werkzeug().GEWICHTE, key=_werkzeug().GEWICHTE.get)
    zeiten = {bekannt: 900.0, "tests/test_neu_langsam.py": 300.0}
    zeiten.update({f"tests/test_neu_{i}.py": float(i) for i in range(1, 9)})
    _junit(tmp_path / "p.xml", zeiten)
    text = _hinweis(tmp_path / "p.xml", 700)
    assert text.startswith("::warning::") and len(text.splitlines()) == 1
    assert "745 s" in text
    assert "tests/test_neu_langsam.py 300 s, tests/test_neu_8.py 8 s" in text
    assert bekannt not in text
    assert "tests/test_neu_1.py" not in text, "nur die fünf langsamsten"


def test_bis_zehn_minuten_schweigt_der_hinweis(tmp_path):
    _junit(tmp_path / "p.xml", {"tests/test_neu.py": 500.0})
    werkzeug = _werkzeug()
    assert _hinweis(tmp_path / "p.xml", HOECHSTENS - werkzeug.AUFTAKT) == ""
    assert _hinweis(tmp_path / "p.xml", HOECHSTENS - werkzeug.AUFTAKT + 1) != ""


def test_ohne_lesbare_zeiten_bleibt_der_hinweis_auf_die_dauer(tmp_path):
    (tmp_path / "kaputt.xml").write_text("<testsuites>", encoding="utf-8")
    for xml in ("kaputt.xml", "fehlt.xml"):
        assert _hinweis(tmp_path / xml, 800).startswith("::warning::")


@pytest.mark.skipif(shutil.which("bash") is None, reason="ohne bash")
@pytest.mark.parametrize("pytest_ausgang", [0, 1])
def test_der_probenschritt_fragt_den_hinweis_auch_bei_einem_roten_teil(tmp_path, pytest_ausgang):
    jobs = yaml.safe_load(ABLAUF.read_text(encoding="utf-8"))["jobs"]
    text = next(s for s in jobs["proben"]["steps"] if s.get("name") == "Die Proben")["run"]
    text = text.replace("${{ matrix.teil }}", "2").replace("${{ strategy.job-total }}", "10")
    attrappe = tmp_path / "bin" / "python"
    attrappe.parent.mkdir()
    attrappe.write_text(
        "#!/bin/bash\n"
        'echo "$*" >> aufrufe.txt\n'
        'if [ "$1" = "tools/proben_teil.py" ]; then echo tests/test_a.py; exit 0; fi\n'
        f"exit {pytest_ausgang}\n", encoding="utf-8")
    attrappe.chmod(0o755)
    umgebung = dict(os.environ, PATH=f"{attrappe.parent}{os.pathsep}{os.environ['PATH']}")
    lauf = subprocess.run(["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", text],
                          cwd=tmp_path, env=umgebung, capture_output=True, text=True, timeout=60)
    aufrufe = (tmp_path / "aufrufe.txt").read_text(encoding="utf-8").splitlines()
    assert lauf.returncode == pytest_ausgang
    assert "--junitxml=proben.xml" in aufrufe[2] and "junit_family=xunit1" in aufrufe[2]
    assert aufrufe[3].startswith("tools/proben_teil.py hinweis proben.xml ")
