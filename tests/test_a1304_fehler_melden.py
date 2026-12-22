"""A1304 — Fehler melden mit Vorlage, deutsch und englisch, und die Anleitung dazu.

Geprüft wird, was eine Maschine entscheiden kann: dass jedes Paar dieselben Abschnitte in
derselben Reihenfolge hat, dass die Vorlage nach dem Nötigen fragt, dass die genannten Befehle
am **installierten** Paket liefern, was die Vorlage verlangt, und dass der Selbsttest, wie die
Vorlage ihn einfügen lässt, keinen Benutzernamen mitbringt.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

WURZEL = Path(__file__).resolve().parents[1]
VORLAGEN = WURZEL / ".github" / "ISSUE_TEMPLATE"
FEHLER = ("fehler.md", "fehler.en.md")
WUNSCH = ("wunsch.md", "wunsch.en.md")
ANLEITUNG = ("FEHLER_MELDEN.md", "FEHLER_MELDEN.en.md")

#: Abschnitt deutsch → englisch. Eine Liste und kein blosses Zählen: Zwei vertauschte
#: Abschnitte hätten dieselbe Zahl.
ABSCHNITTE = {
    FEHLER: [
        ("Was Sie erwartet haben", "What you expected"),
        ("Was stattdessen passiert ist", "What happened instead"),
        ("Gemessen oder vermutet?", "Measured or suspected?"),
        ("Wie man es wiederholt", "How to reproduce it"),
        ("Umgebung", "Environment"),
        ("Wo es passiert ist", "Where it happened"),
        ("Falls eine Messung beteiligt ist", "If a measurement is involved"),
        ("Sonstiges", "Anything else"),
    ],
    WUNSCH: [
        ("Welches Problem lösen Sie damit?", "Which problem does it solve?"),
        ("Wie sieht es aus, wenn es da ist?", "What does it look like once it is there?"),
        ("Woran würde man MESSEN, dass es wirklich funktioniert?",
         "How would you MEASURE that it really works?"),
        ("Und die Gegenprobe?", "And the counter-check?"),
        ("Berührt es eine der vier Regeln?", "Does it touch one of the four rules?"),
        ("Was es ausdrücklich NICHT sein soll", "What it should explicitly NOT be"),
        ("Gibt es das schon halb?", "Does it already half exist?"),
    ],
}


def _lies(name: str) -> str:
    return (VORLAGEN / name).read_text(encoding="utf-8")


def _sichtbar(text: str) -> str:
    """Ohne Kommentare: GitHub zeigt ihren Inhalt niemandem an."""
    return re.sub(r"<!--.*?-->", "", text, flags=re.S)


def _abschnitte(text: str) -> list[str]:
    return re.findall(r"^## (.+?)\s*$", _sichtbar(text), flags=re.M)


# --- Satz 1: die Paare ----------------------------------------------------------------

@pytest.mark.parametrize("paar", ABSCHNITTE, ids=lambda p: p[0])
def test_beide_sprachen_haben_dieselben_abschnitte_in_derselben_folge(paar):
    deutsch, englisch = (_abschnitte(_lies(name)) for name in paar)
    assert deutsch == [d for d, _ in ABSCHNITTE[paar]]
    assert englisch == [e for _, e in ABSCHNITTE[paar]]


@pytest.mark.parametrize("paar", ABSCHNITTE, ids=lambda p: p[0])
def test_beide_sprachen_haben_je_abschnitt_gleich_viele_kaestchen_und_zeilen(paar):
    def gestalt(name):
        teile = re.split(r"^## .+$", _sichtbar(_lies(name)), flags=re.M)
        return [(len(re.findall(r"^- \[ \]", t, flags=re.M)), len(re.findall(r"^\|", t, flags=re.M)),
                 t.count("```")) for t in teile]
    assert gestalt(paar[0]) == gestalt(paar[1])


@pytest.mark.parametrize("name", FEHLER + WUNSCH)
def test_der_kopf_ist_einer_den_github_annimmt(name):
    yaml = pytest.importorskip("yaml")
    _, kopf, _ = _lies(name).split("---\n", 2)
    kopf = yaml.safe_load(kopf)
    assert kopf["name"] and kopf["about"]
    assert kopf["labels"] == ("fehler" if name in FEHLER else "wunsch")


def test_die_vorlagen_heissen_in_der_auswahl_verschieden():
    namen = [re.search(r"^name: (.+)$", _lies(n), flags=re.M).group(1) for n in FEHLER + WUNSCH]
    assert len(set(namen)) == 4


# --- Satz 2 und 6: die Fehler-Vorlage -------------------------------------------------

@pytest.mark.parametrize("name, system, karte, regel3", [
    ("fehler.md", "Betriebssystem", "Grafikkarte",
     "Pfade mit Benutzernamen und echte Projektdaten gehören nicht hierher"),
    ("fehler.en.md", "Operating system", "Graphics card",
     "Paths containing a user name and real project data do not belong here"),
])
def test_die_fehlervorlage_fragt_nach_dem_noetigen(name, system, karte, regel3):
    text = _sichtbar(_lies(name))
    umgebung = text.split("## Umgebung" if name == "fehler.md" else "## Environment")[1]
    umgebung = umgebung.split("\n## ")[0]
    for gesucht in (system, karte, "`visbox --version`", "visbox --selbsttest"):
        assert gesucht in umgebung, f"{name} fragt nicht nach {gesucht}"
    assert regel3 in " ".join(umgebung.split()), "der Satz steht nicht dort, wo eingefügt wird"


@pytest.mark.parametrize("name, gemessen, vermutet, keine", [
    ("fehler.md", "Gemessen", "Vermutet", "NICHT GEMESSEN"),
    ("fehler.en.md", "Measured", "Suspected", "NOT MEASURED")])
def test_gemessen_oder_vermutet_und_die_drei_antworten_bleiben(name, gemessen, vermutet, keine):
    text = _lies(name)
    assert f"- [ ] **{gemessen}**" in text and f"- [ ] **{vermutet}**" in text
    messung = text.split("## Falls eine Messung" if name == "fehler.md" else "## If a measure")[1]
    antworten = re.findall(r"^  (\S+) {2,}\S", messung.split("\n## ")[0], flags=re.M)
    assert len(antworten) == 3 and antworten[2] == "None" and keine in messung


# --- Satz 3: die Auswahlseite ---------------------------------------------------------

def test_leere_issues_sind_aus_und_luecken_gehen_nach_security():
    yaml = pytest.importorskip("yaml")
    einstellung = yaml.safe_load(_lies("config.yml"))
    assert einstellung["blank_issues_enabled"] is False
    luecke = [k for k in einstellung["contact_links"]
              if "Sicherheitslücke" in k["name"] and "Security" in k["name"]]
    assert len(luecke) == 1 and (WURZEL / "SECURITY.md").is_file()
    assert luecke[0]["about"].count("SECURITY.md") == 2, "deutsch und englisch"
    assert luecke[0]["url"].startswith("https://docs.github.com/")
    for eintrag in einstellung["contact_links"]:
        assert set(eintrag) == {"name", "url", "about"}, "GitHub verlangt genau diese drei"
        assert "@" not in str(eintrag), "keine Kontaktadresse"


# --- Satz 4: die Anleitung ------------------------------------------------------------

@pytest.mark.parametrize("name", ANLEITUNG)
def test_die_anleitung_passt_auf_eine_bildschirmseite(name):
    zeilen = (WURZEL / "docs" / name).read_text(encoding="utf-8").splitlines()
    assert len(zeilen) <= 40 and max(map(len, zeilen)) <= 110
    text = "\n".join(zeilen)
    for gesucht in ("/issues/new/choose", "visbox --version", "visbox --selbsttest", "SECURITY.md"):
        assert gesucht in text
    assert len(re.findall(r"^## ", text, flags=re.M)) == 3, "wo, was mit, was nicht"


@pytest.mark.parametrize("name", ANLEITUNG)
def test_jeder_verweis_der_anleitung_fuehrt_irgendwohin(name):
    text = (WURZEL / "docs" / name).read_text(encoding="utf-8")
    ziele = re.findall(r"\]\(([^)#]+)", text)
    # Die Seite liegt auf GitHub unter `…/blob/<zweig>/docs/`; drei Stufen höher liegt das Repo.
    ziele.remove("../../../issues/new/choose")
    assert ziele and all((WURZEL / "docs" / z).is_file() for z in ziele), ziele


def test_readme_und_mitwirken_verweisen_auf_die_anleitung():
    readme = (WURZEL / "README.md").read_text(encoding="utf-8")
    dokumente = readme.split("\n## Dokumente\n")[1].split("\n## ")[0]
    mitwirken = (WURZEL / "CONTRIBUTING.md").read_text(encoding="utf-8")
    for name in ANLEITUNG:
        assert f"](docs/{name})" in dokumente and f"](docs/{name})" in mitwirken


def test_mitwirken_nennt_die_pruefung_die_es_gibt():
    text = (WURZEL / "CONTRIBUTING.md").read_text(encoding="utf-8")
    assert "Es gibt heute keine CI" not in text
    assert "Kein Lauf prüft Ihren Pull Request" not in text
    assert "](.github/workflows/pruefung.yml)" in text
    ablauf = (WURZEL / ".github" / "workflows" / "pruefung.yml").read_text(encoding="utf-8")
    assert re.search(r"^  pull_request:", ablauf, flags=re.M) and "name: Proben\n" in ablauf


# --- Satz 5: das erste Zielgerät ------------------------------------------------------

@pytest.mark.parametrize("name, zuerst", [("wunsch.md", "Heim-PC mit Grafikkarte"),
                                          ("wunsch.en.md", "home PC with a graphics card")])
def test_der_wunsch_nennt_zuerst_den_heim_pc(name, zuerst):
    text = " ".join(_lies(name).split())
    assert zuerst in text
    assert "MacBook" not in text or text.index(zuerst) < text.index("MacBook")


# --- Die Befehle, am installierten Paket ----------------------------------------------

@pytest.fixture(scope="module")
def befehl(tmp_path_factory) -> Path:
    """``visbox``, wie ``pip install`` ihn anlegt, ohne Netz (wie in ``test_a1203_selbsttest``).

    Gebaut wird aus einer Kopie, der Checkout bleibt rein.
    """
    ordner = tmp_path_factory.mktemp("paket")
    quelle = ordner / "quelle"
    shutil.copytree(WURZEL / "src", quelle / "src",
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.egg-info"))
    for datei in ("pyproject.toml", "README.md"):
        shutil.copy2(WURZEL / datei, quelle / datei)
    bau = subprocess.run([sys.executable, "-m", "pip", "wheel", "--no-deps", "--no-index",
                          "--no-build-isolation", "--disable-pip-version-check", "-q", "-w",
                          str(ordner / "rad"), str(quelle)], capture_output=True, text=True)
    if bau.returncode != 0:
        pytest.skip("Wheel nicht baubar (setuptools dieser Umgebung): " + bau.stderr[-300:])
    rad, = (ordner / "rad").glob("*.whl")
    subprocess.run([sys.executable, "-m", "venv", str(ordner / "v")], check=True)
    bin_ = ordner / "v" / ("Scripts" if os.name == "nt" else "bin")
    r = subprocess.run([str(bin_ / "python"), "-m", "pip", "install", "--no-deps", "--no-index",
                        "--quiet", "--disable-pip-version-check", str(rad)],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-1500:]
    return bin_ / ("visbox.exe" if os.name == "nt" else "visbox")


def _umgebung(befehl: Path, heim: Path) -> dict:
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("AIIMAGING", "PYTHON", "XDG", "VISBOX"))}
    return {**env, "HOME": str(heim), "PATH": f"{befehl.parent}{os.pathsep}{env.get('PATH', '')}"}


def test_version_liefert_die_fassung(befehl, tmp_path):
    r = subprocess.run([str(befehl), "--version"], env=_umgebung(befehl, tmp_path),
                       capture_output=True, text=True, timeout=120)
    fassung = tomllib.loads((WURZEL / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    assert r.returncode == 0 and r.stdout.strip() == f"Visbox {fassung}"


@pytest.mark.skipif(os.name == "nt", reason="die Zeile der Vorlage ist für Linux und macOS")
@pytest.mark.parametrize("name", [f".github/ISSUE_TEMPLATE/{n}" for n in FEHLER]
                         + [f"docs/{n}" for n in ANLEITUNG])
def test_die_zeile_der_vorlage_liefert_den_selbsttest_ohne_benutzernamen(befehl, tmp_path, name):
    """Der Selbsttest nennt den Modellordner im Heim. Die Vorlage verlangt ihn und muss darum
    selbst dafür sorgen, dass der Name des Benutzers nicht mitkommt."""
    zeilen = set(re.findall(r"visbox --selbsttest \|[^`\n]+",
                            (WURZEL / name).read_text(encoding="utf-8")))
    assert len(zeilen) == 1, f"{name}: genau eine Zeile zum Kopieren, gefunden {zeilen}"
    heim = tmp_path / "erika.muster"
    heim.mkdir()
    env = _umgebung(befehl, heim)
    roh = subprocess.run([str(befehl), "--selbsttest"], env=env, capture_output=True, text=True,
                         timeout=120)
    assert roh.returncode == 0 and "erika.muster" in roh.stdout, "sonst prüft das Folgende nichts"
    r = subprocess.run(["sh", "-c", zeilen.pop()], env=env, capture_output=True, text=True,
                       timeout=120)
    assert r.returncode == 0 and "erika.muster" not in r.stdout + r.stderr
    for gesucht in ("Visbox ", "Grafikkarte:", "Blender:", "Gewichte", "Modellordner: ~/"):
        assert gesucht in r.stdout


def _zeile(name: str) -> str:
    zeile, = set(re.findall(r"visbox --selbsttest \|[^`\n]+",
                            (WURZEL / name).read_text(encoding="utf-8")))
    return zeile


def _attrappe(ordner: Path, name: str, rumpf: str) -> None:
    (ordner / name).write_text("#!/bin/sh\n" + rumpf + "\n", encoding="utf-8")
    (ordner / name).chmod(0o755)


MIT_ZEILE = [f".github/ISSUE_TEMPLATE/{n}" for n in FEHLER] + [f"docs/{n}" for n in ANLEITUNG]


@pytest.mark.skipif(os.name == "nt", reason="die Zeile der Vorlage ist für Linux und macOS")
@pytest.mark.parametrize("name", MIT_ZEILE)
def test_auch_ein_modellordner_auf_der_wechselplatte_nennt_keinen_namen(befehl, tmp_path, name):
    """Linux hängt eine Wechselplatte unter dem Namen des Benutzers ein, ausserhalb des Heims."""
    heim, eigene = tmp_path / "heim", tmp_path / "eigene"
    platte = tmp_path / "media" / "erika.muster" / "Platte" / "modelle"
    for o in (heim, eigene, platte):
        o.mkdir(parents=True)
    _attrappe(eigene, "id", "echo erika.muster")
    env = {**_umgebung(befehl, heim), "AIIMAGING_MODELLE": str(platte)}
    env["PATH"] = f"{eigene}{os.pathsep}{env['PATH']}"
    roh = subprocess.run([str(befehl), "--selbsttest"], env=env, capture_output=True, text=True,
                         timeout=120)
    assert "/media/erika.muster/Platte" in roh.stdout, "sonst prüft das Folgende nichts"
    r = subprocess.run(["sh", "-c", _zeile(name)], env=env, capture_output=True, text=True,
                       timeout=120)
    assert r.returncode == 0 and "erika" not in r.stdout + r.stderr
    assert "/Platte/modelle" in r.stdout, "der Rest des Pfades ist die Auskunft und bleibt"


@pytest.mark.skipif(os.name == "nt", reason="die Zeile der Vorlage ist für Linux und macOS")
@pytest.mark.parametrize("name", MIT_ZEILE)
@pytest.mark.parametrize("roh, erwartet", [
    ("/media/erika/Platte/m", "/media/<>/Platte/m"),
    ("/run/media/erika/Platte/m", "/run/media/<>/Platte/m"),
    ("/mnt/erika", "/mnt/<>"),
    ("/mnt/erika (fehlt)", "/mnt/<> (fehlt)"),
    ("/mnt/erika-platte/m und /mnt/erika/n", "/mnt/<>-platte/m und /mnt/<>/n"),
    ("/mnt/erikas/m", "/mnt/<>s/m"),             # lieber einmal zu viel als ein Name zu wenig
    ("/heim/erika/m", "~/m"),
])
def test_die_zeile_ersetzt_den_namen_an_jeder_stelle_eines_pfades(tmp_path, name, roh, erwartet):
    _attrappe(tmp_path, "id", "echo erika")
    _attrappe(tmp_path, "visbox", f"echo 'Modellordner: {roh}'")
    env = {"HOME": "/heim/erika", "PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}"}
    r = subprocess.run(["sh", "-c", _zeile(name)], env=env, capture_output=True, text=True, timeout=60)
    platz = "<user>" if ".en." in name else "<nutzer>"
    assert r.stdout == f"Modellordner: {erwartet.replace('<>', platz)}\n", r.stderr


@pytest.mark.skipif(os.name == "nt", reason="die Zeile der Vorlage ist für Linux und macOS")
@pytest.mark.parametrize("name", MIT_ZEILE)
@pytest.mark.parametrize("wer", ["erika+m", "erika.m", "erika-m", "erika_m", "e(rika)", "1rika"])
def test_auch_ein_name_mit_sonderzeichen_verschwindet(tmp_path, name, wer):
    _attrappe(tmp_path, "id", f"echo '{wer}'")
    _attrappe(tmp_path, "visbox", f"echo '/heim/{wer}/a /media/{wer}/b'")
    env = {"HOME": f"/heim/{wer}", "PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}"}
    r = subprocess.run(["sh", "-c", _zeile(name)], env=env, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0 and "rika" not in r.stdout and r.stdout.startswith("~/a /media/<")


@pytest.mark.parametrize("name, satz", [
    ("fehler.md", "nur die Ausgabe, nicht die Eingabezeile"),
    ("fehler.en.md", "only the output, not the command line"),
    ("FEHLER_MELDEN.md", "nur die Ausgabe, nicht die Eingabezeile"),
    ("FEHLER_MELDEN.en.md", "only the output, not the command line")])
def test_die_eingabezeile_bleibt_draussen(name, satz):
    """Vor der Eingabe stehen in den meisten Konsolen Benutzer- und Rechnername."""
    ordner = VORLAGEN if name in FEHLER else WURZEL / "docs"
    assert satz in " ".join((ordner / name).read_text(encoding="utf-8").split())


# --- Regel 3 und Schreibung -----------------------------------------------------------

@pytest.mark.parametrize("pfad", [f".github/ISSUE_TEMPLATE/{n}" for n in FEHLER + WUNSCH + ("config.yml",)]
                         + [f"docs/{n}" for n in ANLEITUNG])
def test_schweizer_schreibung_und_keine_adresse(pfad):
    text = (WURZEL / pfad).read_text(encoding="utf-8")
    assert "\N{LATIN SMALL LETTER SHARP S}" not in text
    assert not re.search(r"[\w.]+@[\w-]+\.\w+", text)
