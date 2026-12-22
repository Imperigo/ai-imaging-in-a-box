"""A1372 «Alle Urheber genannt»: Wer die Visbox weitergibt, gibt die Vermerke mit.

Der Bau der Knotenansicht (``kosmovis/apps/visbox-knoten/dist/``) reist im Rad und im Linux-Archiv mit.
Seine Bibliotheken stehen unter MIT, und MIT verlangt Urhebervermerk und Lizenztext bei jeder Weitergabe.
Beides steht im ``NOTICE``, das im Rad unter ``dist-info/licenses/`` liegt.

**Woran die Liste gemessen wird.** Ein verkleinertes Bündel nennt seine Pakete nicht. Darum drei Blicke:

* die Importe, die von ``main.tsx`` aus erreichbar sind, samt dem, was die Sperrdatei nachzieht. Dass
  Quelle und Bau zusammengehören, hält ``test_knoten_bau.py``;
* ein Kennzeichen je Eintrag in den Dateien von ``dist/assets/``;
* wo ``node_modules`` eingerichtet ist (dort, wo neu gebaut wird): der echte Bau mit Quellkarte, Byte für
  Byte gegen ``dist/``. Ohne ``node_modules`` wird dieser Fall übersprungen.
"""
from __future__ import annotations

import hashlib
import io
import json
import re
import shutil
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

import pytest

WURZEL = Path(__file__).resolve().parents[1]
KOSMOVIS = WURZEL / "kosmovis"
APP = Path("apps") / "visbox-knoten"
ASSETS = KOSMOVIS / APP / "dist" / "assets"

#: Hilfscode des Bauwerkzeugs. Vite setzt ihn beim Bauen ein; er kommt in keinem Import vor, und auch die
#: Quellkarte nennt ihn nicht.
BAUHILFE = {"vite", "@rollup/plugin-commonjs"}

#: Woran ein Eintrag im Bündel zu erkennen ist. Wo die Fassung im Code steht, gehört sie dazu.
KENNZEICHEN = {
    "react": 'Symbol.for("react.transitional.element")',
    "react-dom": 'reconcilerVersion:"{fassung}"',
    "scheduler": "unstable_scheduleCallback",
    "zod": "major:{0},minor:{1},patch:{2}",
    "zustand": ",getInitialState:()=>",
    "three": 'revision:"{1}"',
    "html-to-image": "fontEmbedCSS",
    "vite": """document.querySelectorAll('link[rel="modulepreload"]')""",
    "@rollup/plugin-commonjs": '.__esModule&&Object.prototype.hasOwnProperty.call(',
}

#: Prüfsumme des MIT-Texts («Permission is hereby granted» bis «IN THE SOFTWARE.») aus den LICENSE-Dateien
#: der Pakete, Leerraum vereinheitlicht. Er ist bei allen Einträgen derselbe.
MIT_SUMME = "fe2a9817987f862eaced948f0468c7f51d2fedfc48c5c505b246a49a3870e9a5"

#: Der Vermerk je Eintrag, wörtlich aus der LICENSE des Pakets. Er steht hier ein zweites Mal, damit ein
#: Verschreiben im NOTICE auch ohne ``node_modules`` auffällt.
META = "Copyright (c) Meta Platforms, Inc. and affiliates."
VERMERK = {
    "react": META, "react-dom": META, "scheduler": META,
    "zod": "Copyright (c) 2025 Colin McDonnell",
    "zustand": "Copyright (c) 2019 Paul Henschel",
    "three": "Copyright © 2010-2026 three.js authors",
    "html-to-image": "Copyright (c) 2017-2025 W.Y.",
    "vite": "Copyright (c) 2019-present, VoidZero Inc. and Vite contributors",
    "@rollup/plugin-commonjs": "Copyright (c) 2019 RollupJS Plugin Contributors",
}

#: «name fassung: Vermerk» oder, für das in Vite eingebaute Teil, «name (in vite fassung): Vermerk».
ZEILE = re.compile(r"^  (@?[a-z][\w./-]*) (?:\(in vite )?(\d+\.\d+\.\d+)\)?: (Copyright \S.*)$", re.M)


def _liste(notice: str) -> dict[str, tuple[str, str]]:
    """Name → (Fassung, Vermerk) aus dem Abschnitt der Knotenansicht."""
    abschnitt = notice.split("Die Knotenansicht im Browser (kosmovis/)", 1)[1].split("\n" + "-" * 80, 1)[0]
    zeilen = ZEILE.findall(abschnitt)
    assert len({z[0] for z in zeilen}) == len(zeilen), "Eine Bibliothek steht zweimal im NOTICE."
    return {name: (fassung, vermerk) for name, fassung, vermerk in zeilen}


def _pruefe_text(notice: str) -> None:
    """Jeder Eintrag trägt seinen Vermerk, und der ganze MIT-Text steht dabei."""
    assert {n: v for n, (_, v) in _liste(notice).items()} == VERMERK
    text = " ".join(notice.split())
    assert "Permission is hereby granted, free of charge" in text, "Der MIT-Text fehlt im NOTICE."
    anfang = text.index("Permission is hereby granted, free of charge")
    schluss = "DEALINGS IN THE SOFTWARE."
    ende = text.index(schluss, anfang) + len(schluss)
    assert hashlib.sha256(text[anfang:ende].encode()).hexdigest() == MIT_SUMME, "Der MIT-Text ist verändert."


# ==================================================================== Was wirklich mitreist

IMPORT = re.compile(
    r"""(?:^|[;\n])\s*(?:import|export)\s+(?!type\b)(?:[^'";]*?\sfrom\s*)?['"]([^'"]+)['"]"""
    r"""|\bimport\(\s*['"]([^'"]+)['"]\s*\)""")


def _datei(basis: Path) -> Path | None:
    for kandidat in (basis, *(basis.with_name(basis.name + e) for e in (".ts", ".tsx", ".js", ".css", ".json")),
                     basis / "index.ts", basis / "index.tsx"):
        if kandidat.is_file():
            return kandidat
    return None


def _npm_importe(kosmovis: Path) -> set[str]:
    """Alle npm-Pakete, die von der Wirtsseite aus erreichbar sind; eigene Pakete werden verfolgt."""
    eigene = {}
    for p in (*kosmovis.glob("apps/*/package.json"), *kosmovis.glob("packages/*/package.json")):
        d = json.loads(p.read_text(encoding="utf-8"))
        eigene[d["name"]] = (p.parent, d.get("exports", {}))
    pakete, gesehen, offen = set(), set(), [kosmovis / APP / "src" / "main.tsx"]
    while offen:
        datei = offen.pop()
        if datei in gesehen:
            continue
        gesehen.add(datei)
        if datei.suffix not in (".ts", ".tsx", ".js"):
            continue
        for a, b in IMPORT.findall(datei.read_text(encoding="utf-8")):
            wort = (a or b).split("?")[0]
            if wort.startswith("."):
                ziel = _datei(datei.parent / wort)
            else:
                teile = wort.split("/")
                name = "/".join(teile[:2]) if wort.startswith("@") else teile[0]
                if name not in eigene:
                    pakete.add(name)
                    continue
                ordner, exporte = eigene[name]
                rest = wort[len(name):].lstrip("/")
                ziel = _datei(ordner / exporte.get(f"./{rest}" if rest else ".", rest))
            assert ziel, f"{datei.name}: der Import {wort!r} lässt sich nicht auflösen."
            offen.append(ziel.resolve())
    assert len(gesehen) > 100, f"Nur {len(gesehen)} Dateien erreicht, die Suche greift nicht mehr."
    return pakete


def _ausgeliefert(kosmovis: Path) -> dict[str, str]:
    """npm-Pakete im Bau mit ihrer Fassung: die Importe und deren Abhängigkeiten laut Sperrdatei."""
    sperre = json.loads((kosmovis / "package-lock.json").read_text(encoding="utf-8"))["packages"]
    fertig: dict[str, str] = {}
    offen = sorted(_npm_importe(kosmovis))
    while offen:
        name = offen.pop()
        if name in fertig:
            continue
        assert f"node_modules/{name}" in sperre, f"{name} wird importiert, fehlt aber in der Sperrdatei."
        eintrag = sperre[f"node_modules/{name}"]
        fertig[name] = eintrag["version"]
        offen += eintrag.get("dependencies", {})
    return fertig


def _notice() -> str:
    return (WURZEL / "NOTICE").read_text(encoding="utf-8")


def test_die_liste_nennt_genau_die_bibliotheken_des_baus_in_ihrer_fassung():
    liste = {n: f for n, (f, _) in _liste(_notice()).items() if n not in BAUHILFE}
    assert liste == _ausgeliefert(KOSMOVIS), (
        "NOTICE und Bau nennen nicht dieselben Bibliotheken. Vermerk aus der LICENSE des npm-Pakets in "
        "der gelieferten Fassung nachtragen, Abschnitt «Die Knotenansicht im Browser».")


def test_eine_neue_bibliothek_faellt_auf(tmp_path):
    """Die Gegenprobe: Ohne sie wüsste niemand, ob die Suche oben etwas Neues überhaupt sieht."""
    kopie = tmp_path / "kosmovis"
    shutil.copytree(KOSMOVIS, kopie, ignore=shutil.ignore_patterns("node_modules", "dist", "public"))
    vorher = _ausgeliefert(kopie)
    blatt = kopie / "packages" / "kosmo-ui" / "src" / "index.ts"
    blatt.write_text("import { neu } from 'neue-bibliothek/teil';\n" + blatt.read_text(encoding="utf-8"),
                     encoding="utf-8")
    sperre = kopie / "package-lock.json"
    d = json.loads(sperre.read_text(encoding="utf-8"))
    d["packages"]["node_modules/neue-bibliothek"] = {"version": "1.2.3", "dependencies": {"ihr-anhang": "^4.0.0"}}
    d["packages"]["node_modules/ihr-anhang"] = {"version": "4.5.6"}
    sperre.write_text(json.dumps(d), encoding="utf-8")
    assert _ausgeliefert(kopie) == {**vorher, "neue-bibliothek": "1.2.3", "ihr-anhang": "4.5.6"}


def test_die_bauhilfe_steht_in_der_fassung_der_sperrdatei():
    """Vite bringt das Rollup-Teil fertig eingebaut mit; darum gilt für beide seine Fassung."""
    sperre = json.loads((KOSMOVIS / "package-lock.json").read_text(encoding="utf-8"))["packages"]
    liste = _liste(_notice())
    assert BAUHILFE <= set(liste), "Der Hilfscode des Bauwerkzeugs fehlt im NOTICE."
    assert {liste[n][0] for n in BAUHILFE} == {sperre["node_modules/vite"]["version"]}


def test_jeder_eintrag_ist_im_buendel_zu_finden():
    liste = _liste(_notice())
    assert set(liste) == set(KENNZEICHEN), "Zu jedem Eintrag im NOTICE gehört ein Kennzeichen und umgekehrt."
    code = "\n".join(p.read_text(encoding="utf-8") for p in sorted(ASSETS.glob("*.js")))
    for name, (fassung, _) in liste.items():
        zeichen = KENNZEICHEN[name]
        if name in ("zod", "three"):
            zeichen = zeichen.format(*fassung.split("."))
        zeichen = zeichen.replace("{fassung}", fassung)
        assert zeichen in code, f"{name} {fassung}: {zeichen!r} steht nicht in dist/assets."


@pytest.mark.skipif(not (KOSMOVIS / "node_modules" / "vite").is_dir() or not shutil.which("node"),
                    reason="kosmovis/node_modules ist nicht eingerichtet (npm ci)")
def test_der_echte_bau_enthaelt_genau_die_liste(tmp_path):
    vite = KOSMOVIS / "node_modules" / "vite" / "bin" / "vite.js"
    r = subprocess.run(["node", str(vite), "build", "--sourcemap", "hidden", "--emptyOutDir",
                        "--outDir", str(tmp_path / "bau")],
                       cwd=KOSMOVIS / APP, capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, r.stderr[-1500:]
    neu = tmp_path / "bau" / "assets"
    abdruck = lambda ordner: {p.name: hashlib.sha256(p.read_bytes()).hexdigest()  # noqa: E731
                              for p in ordner.iterdir() if p.suffix in (".js", ".css")}
    assert abdruck(neu) == abdruck(ASSETS), "dist/ ist nicht der Bau dieser Quelle."
    pakete = set()
    for karte in neu.glob("*.map"):
        for quelle in json.loads(karte.read_text(encoding="utf-8"))["sources"]:
            pakete |= set(re.findall(r".*node_modules/((?:@[^/]+/)?[^/]+)/", quelle or ""))
    liste = _liste(_notice())
    assert pakete == set(liste) - BAUHILFE
    for name, (_, vermerk) in liste.items():
        ordner = KOSMOVIS / "node_modules" / ("vite" if name in BAUHILFE else name)
        (lizenz,) = [p for p in ordner.iterdir() if re.fullmatch(r"licen[cs]e(\.\w+)?", p.name, re.I)]
        assert vermerk in lizenz.read_text(encoding="utf-8"), f"{name}: anderer Vermerk in {lizenz.name}"


# ==================================================================== Das gebaute Archiv und das Rad


@pytest.fixture(scope="module")
def archive(tmp_path_factory) -> list[Path]:
    """Zwei Bauten auf dem Weg des Produkts."""
    fertig = []
    for nr in (1, 2):
        aus = tmp_path_factory.mktemp(f"bau{nr}")
        r = subprocess.run([sys.executable, str(WURZEL / "tools" / "linux_paket.py"), "--ausgabe", str(aus)],
                           capture_output=True, text=True, cwd=WURZEL, timeout=600)
        assert r.returncode == 0, r.stdout[-1500:] + r.stderr[-1500:]
        fertig += aus.glob("visbox-*.tar.gz")
    assert len(fertig) == 2
    return fertig


def test_das_rad_im_archiv_traegt_name_fassung_vermerk_und_lizenztext(archive):
    with tarfile.open(archive[0], "r:gz") as t:
        (rad,) = [m for m in t.getmembers() if m.name.endswith(".whl")]
        daten = t.extractfile(rad).read()
    with zipfile.ZipFile(io.BytesIO(daten)) as z:
        (ort,) = [n for n in z.namelist() if n.endswith(".dist-info/licenses/NOTICE")]
        notice = z.read(ort).decode("utf-8")
        buendel = [n for n in z.namelist() if "/visbox-knoten/dist/assets/" in n and n.endswith(".js")]
    assert len(buendel) == len(list(ASSETS.glob("*.js"))), "Der Bau der Knotenansicht fehlt im Rad."
    liste = _liste(notice)
    assert {n: f for n, (f, _) in liste.items() if n not in BAUHILFE} == _ausgeliefert(KOSMOVIS)
    assert BAUHILFE <= set(liste)
    _pruefe_text(notice)


def test_zwei_bauten_ergeben_dieselbe_pruefsumme(archive):
    a, b = (hashlib.sha256(p.read_bytes()).hexdigest() for p in archive)
    assert a == b
