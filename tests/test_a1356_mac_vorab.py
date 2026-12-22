"""A1356 «Mac-Vorabpaket startet»: ein Archiv, ein Blatt, drei Befehle, eine ehrliche Grenze.

Am Mac gilt die Browser-Fläche des Pakets (O-20261219-03), gerechnet wird am Heim-PC. Ob sie
dort startet, zeigt nur ein Mac: Das fährt ``.github/workflows/mac.yml`` auf ``macos-15``. Hier
steht, was ohne Mac prüfbar ist: Inhalt und Wiederholbarkeit des Archivs, das Blatt, und dass
Blatt und Prüfstrecke dieselben drei Befehle meinen. Gebaut und installiert wird ohne Netz.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys
import tarfile
import tomllib
import zipfile
from pathlib import Path

import pytest

WURZEL = Path(__file__).resolve().parents[1]
FASSUNG = tomllib.loads((WURZEL / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
WERKZEUG = WURZEL / "tools" / "mac_paket.py"
MAC = WURZEL / "packaging" / "mac"
BLATT = MAC / "LIESMICH-MAC.txt"
ABLAUF = WURZEL / ".github" / "workflows" / "mac.yml"
NAME = f"visbox-{FASSUNG}-macos-arm64-vorab"
RAD = f"visbox-{FASSUNG}-py3-none-any.whl"
BEIGABEN = ("LIESMICH-MAC.txt", "HINWEIS-LIZENZEN.txt")
ABSCHNITTE = ("Drei Befehle", "Was am Mac geht", "Was noch nicht geht",
              "So rechnest du heute vom Mac aus")


# ================================================================================ Handgriffe

def _baue(ausgabe: Path, umask: int = 0o022) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(WERKZEUG), "--ausgabe", str(ausgabe)],
                          capture_output=True, text=True, cwd=ausgabe.parent, timeout=600, umask=umask)


@pytest.fixture(scope="module")
def archiv(tmp_path_factory) -> Path:
    aus = tmp_path_factory.mktemp("mac") / "dist"
    r = _baue(aus)
    assert r.returncode == 0, r.stdout[-1500:] + r.stderr[-1500:]
    # Nur das Archiv: ein SHA256SUMS daneben überschriebe in ``dist/`` das des Linux-Pakets.
    assert [p.name for p in aus.iterdir()] == [f"{NAME}.tar.gz"]
    return aus / f"{NAME}.tar.gz"


@pytest.fixture(scope="module")
def ordner(archiv, tmp_path_factory) -> Path:
    """Das entpackte Archiv, wie es nach dem Doppelklick im Finder daliegt."""
    ziel = tmp_path_factory.mktemp("entpackt")
    with tarfile.open(archiv, "r:gz") as t:
        t.extractall(ziel, filter="data")
    return ziel / NAME


def _blatt() -> str:
    return BLATT.read_text(encoding="utf-8")


def _befehle() -> list[str]:
    """Die Befehle des Blatts: genau die um vier Zeichen eingerückten Zeilen."""
    return [z.strip() for z in _blatt().splitlines() if z.startswith("    ")]


def _abschnitt(titel: str) -> str:
    """Der Text unter ``titel``, Umbrüche als Leerzeichen."""
    text = _blatt()
    treffer = re.search(rf"^{re.escape(titel)}\n-+\n(.*?)(?=^[^\n]+\n-+\n|\Z)", text, re.M | re.S)
    assert treffer, f"Abschnitt «{titel}» fehlt im Blatt"
    return " ".join(treffer[1].split())


def _ablauf() -> dict:
    yaml = pytest.importorskip("yaml")
    return yaml.safe_load(ABLAUF.read_text(encoding="utf-8"))


def _schritte() -> list[dict]:
    (auftrag,) = _ablauf()["jobs"].values()
    return auftrag["steps"]


# ==================================================================== Satz 3: das Archiv

def test_das_archiv_traegt_genau_die_vier_dateien(archiv):
    with tarfile.open(archiv, "r:gz") as t:
        glieder = t.getmembers()
    assert glieder[0].isdir() and glieder[0].name == NAME
    assert sorted(m.name for m in glieder[1:]) == sorted(
        f"{NAME}/{d}" for d in (RAD, *BEIGABEN, "SHA256SUMS"))
    for m in glieder[1:]:
        assert m.isfile() and m.mode == 0o644 and (m.uid, m.gid, m.uname, m.gname) == (0, 0, "", "")


def test_die_beigaben_sind_die_aus_dem_repo_und_die_summen_stimmen(ordner):
    for b in BEIGABEN:
        assert (ordner / b).read_bytes() == (MAC / b).read_bytes()
    soll = {d: hashlib.sha256((ordner / d).read_bytes()).hexdigest() for d in (RAD, *BEIGABEN)}
    zeilen = (ordner / "SHA256SUMS").read_text(encoding="utf-8").splitlines()
    assert {z.split("  ", 1)[1]: z.split("  ", 1)[0] for z in zeilen} == soll and len(zeilen) == 3


def test_das_rad_traegt_die_flaeche_und_die_knotenansicht(ordner):
    namen = zipfile.ZipFile(ordner / RAD).namelist()
    for teil in ("oberflaeche/server.py", "oberflaeche/seite.html",
                 "kosmovis/apps/visbox-knoten/dist/index.html"):
        assert f"aiimaging/_beilage/{teil}" in namen, teil


def test_zwei_laeufe_ergeben_dasselbe_archiv(archiv, tmp_path):
    """Auch unter einer anderen umask: Die Rechte im Archiv hängen nicht vom Konto ab."""
    r = _baue(tmp_path / "zweiter", umask=0o002)
    assert r.returncode == 0, r.stderr[-1500:]
    zweites = tmp_path / "zweiter" / archiv.name
    assert hashlib.sha256(zweites.read_bytes()).digest() == hashlib.sha256(archiv.read_bytes()).digest()


def _werkzeug():
    spec = importlib.util.spec_from_file_location("mac_paket", WERKZEUG)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


@pytest.mark.parametrize("stoerung", ["fehlt", "benutzerpfad"])
def test_eine_schlechte_beigabe_endet_mit_satz_und_ohne_archiv(stoerung, tmp_path, capsys):
    modul = _werkzeug()
    mac = tmp_path / "mac"
    mac.mkdir()
    for b in BEIGABEN:
        (mac / b).write_bytes((MAC / b).read_bytes())
    if stoerung == "fehlt":
        (mac / BEIGABEN[1]).unlink()
    else:
        (mac / BEIGABEN[1]).write_text("siehe /Users/" + "erfunden/Visbox", encoding="utf-8")
    modul.MAC = mac
    assert modul.main(["--ausgabe", str(tmp_path / "aus")]) == 1
    fehler = capsys.readouterr().err
    assert BEIGABEN[1] in fehler and "Traceback" not in fehler
    assert not (tmp_path / "aus").exists()


#: Was im Bau der Knotenansicht mitreist, mit dem Vermerk aus der LICENSE des npm-Pakets.
MIT_VERMERKE = {
    "react": "Copyright (c) Meta Platforms, Inc. and affiliates.",
    "react-dom": "Copyright (c) Meta Platforms, Inc. and affiliates.",
    "scheduler": "Copyright (c) Meta Platforms, Inc. and affiliates.",
    "three": "Copyright © 2010-2026 three.js authors",
    "zustand": "Copyright (c) 2019 Paul Henschel",
    "zod": "Copyright (c) 2025 Colin McDonnell",
    "html-to-image": "Copyright (c) 2017-2025 W.Y.",
}


MIT_SUMME = "fe2a9817987f862eaced948f0468c7f51d2fedfc48c5c505b246a49a3870e9a5"


@pytest.mark.parametrize("paket", MIT_VERMERKE)
def test_der_lizenzhinweis_traegt_den_urhebervermerk_in_der_gelieferten_fassung(paket):
    """Die Fassung steht dabei, damit ein neuer Bau mit neuem Paket hier auffällt: Dann ist die
    LICENSE neu zu lesen, denn die Jahreszahl im Vermerk wandert mit."""
    pakete = json.loads((WURZEL / "kosmovis" / "package-lock.json").read_text(encoding="utf-8"))["packages"]
    fassung = pakete[f"node_modules/{paket}"]["version"]
    zeilen = [" ".join(z.split()) for z in (MAC / BEIGABEN[1]).read_text(encoding="utf-8").splitlines()]
    assert f"{paket} {fassung}: {MIT_VERMERKE[paket]}" in zeilen


def test_der_lizenzhinweis_traegt_den_ganzen_mit_text():
    text = " ".join((MAC / BEIGABEN[1]).read_text(encoding="utf-8").split())
    anfang = text.index("Permission is hereby granted, free of charge")
    ende = text.index("DEALINGS IN THE SOFTWARE.") + len("DEALINGS IN THE SOFTWARE.")
    # Prüfsumme des Texts aus den LICENSE-Dateien der sieben Pakete, Leerraum vereinheitlicht.
    assert hashlib.sha256(text[anfang:ende].encode()).hexdigest() == MIT_SUMME


# ==================================================================== Satz 4: das Blatt

def test_das_blatt_ist_kurz_und_hat_seine_abschnitte_in_dieser_reihenfolge():
    text = _blatt()
    assert len(text.splitlines()) <= 40
    orte = [text.index(f"\n{a}\n---") for a in ABSCHNITTE]
    assert orte == sorted(orte)
    assert len(_befehle()) == 3


def test_das_blatt_nennt_nur_die_fassungen_der_pruefstrecke():
    (zeile,) = re.findall(r"^Geprüft auf macOS (\d+) mit Python (.+?)\. ", _blatt(), re.M)
    (auftrag,) = _ablauf()["jobs"].values()
    assert (f"macos-{zeile[0]}", zeile[1].split(" und ")) == (
        auftrag["runs-on"], auftrag["strategy"]["matrix"]["python"])


def test_das_blatt_sagt_wie_lange_der_erste_start_dauert():
    """Drei Mac-Läufe brauchten 35,6 bis 35,7 s bis zur ersten Antwort. Ohne den Satz hält man den
    Verbindungsfehler im Browser für das Ende."""
    text = " ".join(_abschnitt("Drei Befehle").split())
    assert "Im Prüflauf brauchte der erste Start rund 36 Sekunden" in text
    assert "Verbindungsfehler" in text


def test_das_blatt_sagt_was_geht_und_was_nicht():
    geht, nicht = _abschnitt("Was am Mac geht"), _abschnitt("Was noch nicht geht")
    for wort in ("Fläche ansehen", "Mappen vom Heim-PC öffnen", "Bericht"):
        assert wort in geht, wort
    for wort in ("Rechnen: Auf dem Mac entstehen keine Bilder", "Modelle holen:", "IFC umwandeln",
                 "Blender", "--selbsttest", "install-linux.sh", "gilt am Mac nicht"):
        assert wort in nicht, wort
    weg = _abschnitt("So rechnest du heute vom Mac aus")
    assert "Fläche des Heim-PCs" in weg and "Browser" in weg and "betrieb/README.md" in weg


def test_das_blatt_sagt_wie_der_knopf_rechnen_am_mac_endet():
    """Er lässt nichts liegen, er scheitert sofort (Gegenlesung R1, am echten Server gemessen)."""
    seite = (WURZEL / "oberflaeche" / "seite.html").read_text(encoding="utf-8")
    assert ">Rechnen</button>" in seite and '"Lauf fehlgeschlagen. "' in seite
    assert "Der Knopf «Rechnen» endet mit «Lauf fehlgeschlagen»" in _abschnitt("Was noch nicht geht")


def test_das_blatt_nennt_beim_entfernen_beide_ordner(monkeypatch):
    """Der Ort kommt aus dem Code, nicht aus der Erinnerung: Ändert er sich, wird das Blatt rot."""
    from aiimaging import render, start
    monkeypatch.setattr(render.platform, "system", lambda: "Darwin")
    daten = "~/" + start.datenordner().relative_to(Path.home()).as_posix()
    (zeile,) = re.findall(r"^Entfernen: .*?(?=\n\n|\Z)", _blatt(), re.M | re.S)
    assert "visbox-mac" in zeile and daten in " ".join(zeile.split())


def test_die_knoepfe_und_felder_im_blatt_gibt_es_auf_der_seite():
    seite = (WURZEL / "oberflaeche" / "seite.html").read_text(encoding="utf-8")
    geht = _abschnitt("Was am Mac geht")
    namen = re.findall(r"«([^»]+)»", geht)
    assert namen, "das Blatt nennt weder Feld noch Knopf"
    for name in namen:
        assert f">{name}<" in seite or f'placeholder="{name}"' in seite, name


@pytest.mark.parametrize("vorher", ["leeres Heim", "Umgebung mit zu altem Python"])
def test_die_ersten_zwei_befehle_installieren_ohne_netz_und_der_dritte_ist_echt(vorher, ordner, tmp_path):
    """Wörtlich aus dem Blatt, im entpackten Ordner, in einem leeren Heim. Den Start selbst
    (fester Anschluss 8731) fährt die Prüfstrecke; hier nur, dass es Befehl und Schalter gibt.

    Der zweite Fall: ``python3`` von Apple ist zu alt, pip lehnt ab, der Nutzer holt ein neues und
    beginnt von vorn. ``venv`` behielte in der vorhandenen Umgebung das alte Python."""
    heim, programme = tmp_path / "heim", tmp_path / "bin"
    heim.mkdir(), programme.mkdir()
    # Ein Verweis namens ``python3`` auf das Python hinter dieser Umgebung: ``venv`` benennt sein
    # Programm nach dem Aufruf, und am Mac heissen das alte und das neue Python gleich.
    (programme / "python3").symlink_to(Path(sys._base_executable).resolve())
    if vorher != "leeres Heim":
        alt = heim / "visbox-mac" / "bin"
        alt.mkdir(parents=True)
        zu_alt = tmp_path / "zu-alt"
        zu_alt.write_text("#!/bin/sh\necho zu alt >&2; exit 9\n")
        zu_alt.chmod(0o755)
        # Ein Verweis wie in jeder echten Umgebung: Nur den lässt ``venv`` stehen.
        (alt / "python3").symlink_to(zu_alt)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PYTHON", "PIP_", "VIRTUAL_ENV"))}
    env.update(HOME=str(heim), PATH=f"{programme}{os.pathsep}{env['PATH']}")
    eins, zwei, drei = _befehle()
    r = subprocess.run(["bash", "-ec", f"{eins}\n{zwei}\n{drei} --trocken\n"
                        f"{drei.split()[0]} --version"],
                       cwd=ordner, env=env, capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, r.stdout[-1500:] + r.stderr[-1500:]
    assert f"Visbox {FASSUNG}" in r.stdout.splitlines()
    assert "Fläche:" in r.stdout and "_beilage/oberflaeche/server.py" in r.stdout
    assert "Abholer:" not in r.stdout


# ============================================================== Sätze 1 und 3: die Prüfstrecke

def test_die_pruefstrecke_faehrt_genau_die_drei_befehle_des_blatts():
    zeilen = [z.strip() for s in _schritte() for z in s.get("run", "").splitlines()]
    # Der Start darf umgeleitet und in den Hintergrund gestellt sein, sonst nichts dahinter.
    ohne_umleitung = [re.sub(r'\s*>\s*\S+ 2>&1 &$', "", z) for z in zeilen]
    orte = []
    for b in _befehle():
        assert ohne_umleitung.count(b) == 1, f"nicht genau einmal in mac.yml: {b}"
        orte.append(ohne_umleitung.index(b))
    assert orte == sorted(orte)
    # Kein zweiter Weg daneben, der das Blatt besser aussehen liesse, als es ist.
    assert sum("pip install" in z and "visbox-mac" in z for z in zeilen) == 1


def test_die_pruefstrecke_startet_nur_bei_ihren_pfaden_und_darf_nur_lesen():
    ablauf = _ablauf()
    # PyYAML liest den Schlüssel ``on`` als Wahrheitswert (YAML 1.1).
    ausloeser = ablauf.get("on", ablauf.get(True))
    assert set(ausloeser) == {"push", "workflow_dispatch"}
    assert sorted(ausloeser["push"]["paths"]) == [
        ".github/workflows/mac.yml", "packaging/mac/**", "tools/mac_paket.py"]
    assert "tags" not in ausloeser["push"]
    assert ablauf["permissions"] == {"contents": "read"}
    (auftrag,) = ablauf["jobs"].values()
    assert auftrag["runs-on"] == "macos-15" and "permissions" not in auftrag
    assert not any(s.get("continue-on-error") for s in auftrag["steps"])


def test_die_pruefstrecke_misst_die_namensabfrage_erst_nach_dem_start():
    """Davor gemessen, könnte das System die Antwort behalten, und der Start wäre schneller als beim Nutzer."""
    laeufe = [s.get("run", "") for s in _schritte()]
    (messung,) = [i for i, r in enumerate(laeufe) if "socket.getfqdn(" in r]
    (start,) = [i for i, r in enumerate(laeufe) if "--ohne-abholer" in r]
    assert messung > start


def test_die_pruefstrecke_legt_das_archiv_ab():
    (ablage,) = [s for s in _schritte() if s.get("uses", "").startswith("actions/upload-artifact@")]
    assert ablage["with"]["path"].endswith("-macos-arm64-vorab.tar.gz")
    assert ablage["with"]["if-no-files-found"] == "error"
