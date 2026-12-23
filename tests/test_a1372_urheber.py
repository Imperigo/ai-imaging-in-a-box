"""A1372 «Alle Urheber genannt»: Wer die Visbox weitergibt, gibt die Vermerke mit.

Der Bau der Knotenansicht (``kosmovis/apps/visbox-knoten/dist/``) reist im Rad und im Linux-Archiv mit.
Seine Bibliotheken stehen unter MIT, und MIT verlangt Urhebervermerk und Lizenztext bei jeder Weitergabe.
Beides steht im ``NOTICE``, das im Rad unter ``dist-info/licenses/`` liegt. Dort steht auch, was diese
Bibliotheken ihrerseits von anderen übernommen haben (Runde 2).

**Woran die Liste gemessen wird.** Ein verkleinertes Bündel nennt seine Pakete nicht. Darum drei Blicke:

* die Importe, die von ``main.tsx`` aus erreichbar sind, samt dem, was die Sperrdatei nachzieht. Dass
  Quelle und Bau zusammengehören, hält ``test_knoten_bau.py``;
* ein Kennzeichen je Eintrag in den Dateien von ``dist/assets/``;
* wo ``node_modules`` eingerichtet ist (dort, wo neu gebaut wird): der echte Bau mit Quellkarte, Byte für
  Byte gegen ``dist/``. Ohne ``node_modules`` wird dieser Fall übersprungen.

**Übernommener Code** verrät sich nur in Kommentaren der Quelle. Wo ``node_modules`` liegt, sammelt eine
Probe diese Hinweise und verlangt zu jedem ein Urteil (``BEURTEILT``). Ohne ``node_modules`` hält die
Bindung an die Fassung: Ein neues three, zod, html-to-image oder vite macht die Liste rot.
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

#: Das Bauwerkzeug setzt beim Bauen Hilfscode ein; er kommt in keinem Import vor, und auch die Quellkarte
#: nennt ihn nicht.
BAUHILFE = {"vite"}

#: Woran ein Eintrag im Bündel zu erkennen ist. Wo die Fassung im Code steht, gehört sie dazu.
KENNZEICHEN = {
    "react": 'Symbol.for("react.transitional.element")',
    "react-dom": 'reconcilerVersion:"{fassung}"',
    "scheduler": "unstable_scheduleCallback",
    "zod": "major:{0},minor:{1},patch:{2}",
    "zustand": ",getInitialState:()=>",
    "three": 'revision:"{1}"',
    "html-to-image": "fontEmbedCSS",
    "vite": '="modulepreload",',
}

#: Name → (Träger, Zusatz im NOTICE, Vermerk als ganze Zeilen, Kennzeichen im Bündel).
UEBERNOMMEN = {
    "@rollup/plugin-commonjs": (
        "vite", "", ("Copyright (c) 2019 RollupJS Plugin Contributors "
                     "(https://github.com/rollup/plugins/graphs/contributors)",),
        ('.__esModule&&Object.prototype.hasOwnProperty.call(',)),
    "es-module-shims": (
        "vite", "", ("Copyright (C) 2018-2021 Guy Bedford",),
        ("""document.querySelectorAll('link[rel="modulepreload"]')""",)),
    "gl-matrix": (
        "three", "", ("Copyright (c) 2015-2025, Brandon Jones, Colin MacKenzie IV.",),
        ("p=e[15],S=t*o-n*a,",)),
    "dom-to-image": (
        "html-to-image", "", ("Copyright 2015 Anatolii Saienko, https://github.com/tsayen",
                              "Copyright 2012 Paul Bakaus, http://paulbakaus.com/"),
        ("document.implementation.createHTMLDocument()", '"application/font-woff"')),
    "model-viewer": (
        "three", ", RoomEnvironment", ("Copyright 2021 Google LLC. All Rights Reserved.",),
        ('this.name="RoomEnvironment"',)),
    "Filament": (
        "three", ", Shader", ("https://github.com/google/filament",),
        ("float D_Charlie(", "vec3 AgXToneMapping(")),
    "glTF-Sample-Viewer": (
        "three", ", Shader", ("https://github.com/KhronosGroup/glTF-Sample-Viewer",),
        ("getIBLVolumeRefraction(",)),
    "GeometricTools": (
        "three", "", ("David Eberly, Geometric Tools, Redmond WA 98052", "Copyright (c) 1998-2018",
                      "Distributed under the Boost Software License, Version 1.0."),
        ("distanceSqToSegment(", "intersectTriangle(")),
    "ltc_code": (
        "three", ", Shader", ("Copyright (c) 2017, Eric Heitz, Jonathan Dupuy, Stephen Hill and David Neubelt.",
                              "All rights reserved."),
        ("vec2 LTC_Uv(", "vec3 LTC_Evaluate(", "vec3 RRTAndODTFit(")),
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
}

#: «name fassung: Vermerk» und, für Übernommenes, «name (in träger fassung, stelle): Vermerk».
ZEILE = re.compile(r"^  (@?[a-z][\w./-]*) (\d+\.\d+\.\d+): (Copyright \S.*)$", re.M)
ZEILE_UEBERNOMMEN = re.compile(r"^  (@?[\w./-]+) \(in ([a-z-]+) (\d+\.\d+\.\d+)(?:, [^)]*)?\): ", re.M)

#: Prüfsumme der Boost Software License 1.0 («Boost Software License - Version 1.0» bis zum Schluss).
BOOST_SUMME = "a796d5730b60337084397744dbaaad751d2995d421f96e8842e4a22007ee284f"

#: Prüfsumme der LICENSE von selfshadow/ltc_code am Commit 31e5e96b, ab «Redistribution and use».
LTC_SUMME = "e578db2467ae248bc96126fbbe88ffca2a2b466403128604647614ef86250c8c"


def _abschnitt(notice: str) -> str:
    return notice.split("Die Knotenansicht im Browser (kosmovis/)", 1)[1].split("\n" + "-" * 80, 1)[0]


def _liste(notice: str) -> dict[str, tuple[str, str]]:
    """Name → (Fassung, Vermerk) aus dem Abschnitt der Knotenansicht."""
    zeilen = ZEILE.findall(_abschnitt(notice))
    assert len({z[0] for z in zeilen}) == len(zeilen), "Eine Bibliothek steht zweimal im NOTICE."
    return {name: (fassung, vermerk) for name, fassung, vermerk in zeilen}


def _textsumme(notice: str, anfang: str, ende: str = "DEALINGS IN THE SOFTWARE.") -> str:
    text = " ".join(_abschnitt(notice).split())
    assert anfang in text, f"Im NOTICE fehlt der Lizenztext, der mit «{anfang}» beginnt."
    i = text.index(anfang)
    return hashlib.sha256(text[i:text.index(ende, i) + len(ende)].encode()).hexdigest()


def _pruefe_text(notice: str) -> None:
    """Jeder Eintrag trägt seinen Vermerk, und die Lizenztexte stehen dabei."""
    liste = _liste(notice)
    assert {n: v for n, (_, v) in liste.items()} == VERMERK
    assert _textsumme(notice, "Permission is hereby granted, free of charge, to any person obtaining a copy of this") \
        == MIT_SUMME, "Der MIT-Text ist verändert."
    assert {z[0] for z in ZEILE_UEBERNOMMEN.findall(_abschnitt(notice))} == set(UEBERNOMMEN)
    zeilen = notice.splitlines()
    for name, (traeger, zusatz, vermerk, _) in UEBERNOMMEN.items():
        kopf = f"  {name} (in {traeger} {liste[traeger][0]}{zusatz}): "
        block = [kopf + vermerk[0], *(" " * len(kopf) + v for v in vermerk[1:])]
        assert any(zeilen[i:i + len(block)] == block for i in range(len(zeilen))), (
            f"NOTICE: Der Vermerk von {name} fehlt, ist verändert oder nennt nicht die gelieferte Fassung "
            f"von {traeger}. Erwartet:\n" + "\n".join(block))
    assert _textsumme(notice, "Boost Software License - Version 1.0") == BOOST_SUMME, "Der Boost-Text ist verändert."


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


def test_das_bauwerkzeug_steht_in_der_fassung_der_sperrdatei():
    sperre = json.loads((KOSMOVIS / "package-lock.json").read_text(encoding="utf-8"))["packages"]
    liste = _liste(_notice())
    assert BAUHILFE <= set(liste), "Der Hilfscode des Bauwerkzeugs fehlt im NOTICE."
    assert {n: liste[n][0] for n in BAUHILFE} == {n: sperre[f"node_modules/{n}"]["version"] for n in BAUHILFE}


def test_uebernommener_code_traegt_seinen_vermerk():
    _pruefe_text(_notice())


def test_der_lizenztext_von_ltc_code_liegt_bei():
    """BSD-3-Clause verlangt Bedingungen und Haftungsausschluss auch in gebauter Form, ltc_code dazu die
    Nennung des Aufsatzes. Verglichen wird der ganze Text."""
    notice = _notice()
    assert _textsumme(notice, "Redistribution and use in source and binary forms",
                      "EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.") == LTC_SUMME, (
        "Der Lizenztext von ltc_code fehlt oder ist verändert.")
    assert "OFFEN:" not in _abschnitt(notice)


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
    for name, (_, _, _, kennzeichen) in UEBERNOMMEN.items():
        for zeichen in kennzeichen:
            assert zeichen in code, f"{name}: {zeichen!r} steht nicht in dist/assets. Reist der Code noch mit?"


@pytest.fixture(scope="module")
def echter_bau(tmp_path_factory) -> Path:
    """Die Knotenansicht mit Quellkarte gebaut, wo ``npm ci`` gelaufen ist."""
    vite = KOSMOVIS / "node_modules" / "vite" / "bin" / "vite.js"
    if not vite.is_file() or not shutil.which("node"):
        pytest.skip("kosmovis/node_modules ist nicht eingerichtet (npm ci)")
    bau = tmp_path_factory.mktemp("knoten") / "bau"
    r = subprocess.run(["node", str(vite), "build", "--sourcemap", "hidden", "--emptyOutDir", "--outDir", str(bau)],
                       cwd=KOSMOVIS / APP, capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, r.stderr[-1500:]
    return bau / "assets"


def _npm_quellen(bau: Path) -> dict[str, str]:
    """«paket/datei» → Text, für jede npm-Datei, aus der etwas im Bündel liegt."""
    quellen = {}
    for karte in bau.glob("*.map"):
        d = json.loads(karte.read_text(encoding="utf-8"))
        for name, text in zip(d["sources"], d["sourcesContent"]):
            if "node_modules/" in (name or ""):
                quellen[name.rsplit("node_modules/", 1)[1]] = text or ""
    return quellen


def test_der_echte_bau_enthaelt_genau_die_liste(echter_bau):
    def abdruck(ordner: Path) -> dict[str, str]:
        return {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                for p in ordner.iterdir() if p.suffix in (".js", ".css")}

    assert abdruck(echter_bau) == abdruck(ASSETS), "dist/ ist nicht der Bau dieser Quelle."
    liste = _liste(_notice())
    assert {re.match(r"(?:@[^/]+/)?[^/]+", q)[0] for q in _npm_quellen(echter_bau)} == set(liste) - BAUHILFE
    for name, (_, vermerk) in liste.items():
        ordner = KOSMOVIS / "node_modules" / name
        (lizenz,) = [p for p in ordner.iterdir() if re.fullmatch(r"licen[cs]e(\.\w+)?", p.name, re.I)]
        assert vermerk in lizenz.read_text(encoding="utf-8").splitlines(), f"{name}: anderer Vermerk in {lizenz.name}"


#: Hinweise auf fremden Code in den Kommentaren der mitgelieferten Pakete, jeder mit Urteil.
BEURTEILT = {
    "github.com/toji/gl-matrix": "im NOTICE",
    "github.com/pmjoniak/GeometricTools": "im NOTICE",
    "github.com/google/model-viewer": "im NOTICE",
    "github.com/google/filament": "im NOTICE",
    "github.com/selfshadow/ltc_code": "im NOTICE",
    "github.com/KhronosGroup/glTF-Sample-Viewer": "im NOTICE",
    "github.com/tsayen/dom-to-image": "im NOTICE",
    "(c) 2005 Elsevier": "Ericson, Real-Time Collision Detection: Buch im NOTICE genannt",
    "github.com/mapbox/earcut": "nicht im Bündel (Quellkarte: 0 Zeilen)",
    "github.com/evanw/lightgl.js": "nicht im Bündel (Quellkarte: 0 Zeilen)",
    "Adapted from valibot": "nicht im Bündel (Quellkarte: 0 Zeilen)",
    "github.com/mrdoob/eventdispatcher.js": "vom Urheber von three",
    "github.com/mrdoob/three.js": "three selbst",
    "github.com/KhronosGroup/glTF": "Verweis auf die Formatbeschreibung",
    "github.com/takahirox/three-gltf-extensions": "Verweis auf eine Erweiterung, nicht eingebunden",
    "github.com/needle-tools/three-animation-pointer": "Verweis auf eine Erweiterung, nicht eingebunden",
    "github.com/needle-tools/gltf-progressive": "Verweis auf eine Erweiterung, nicht eingebunden",
    "github.com/cloudflare/workerd": "Verweis auf eine Fehlermeldung",
    "github.com/paralleldrive/cuid": "Verweis auf eine Formatbeschreibung",
    "Adapted from https://stackoverflow.com": "einzelner Ausdruck aus einem Forum, nicht einzeln beurteilt",
    "Copied from Object3D.toJSON": "three selbst",
}
HINWEIS = re.compile(r"github\.com/[\w.-]+/[\w-]+(?:\.js)?|\(c\) (?:19|20)\d\d \w+"
                     r"|\b(?:adapted|ported|copied|borrowed|taken) from (?:https?://[\w.-]+|[\w.]+)", re.I)


def test_jeder_hinweis_auf_fremden_code_ist_beurteilt(echter_bau):
    """Sieht nur, was die Quellen selbst nennen. Der Hilfscode von vite trägt im npm-Paket keinen Hinweis."""
    quellen = _npm_quellen(echter_bau)
    module = KOSMOVIS / "node_modules"
    # Die Shader liegen im Bündel als Text; ihre Kommentare fehlen im npm-Bau und stehen nur in src/.
    for datei in (module / "three" / "src" / "renderers" / "shaders").rglob("*.js"):
        quellen[str(datei.relative_to(module))] = datei.read_text(encoding="utf-8")
    # Eine Abspaltung sagt es im README.
    for name in _liste(_notice()):
        text = (module / name / "README.md").read_text(encoding="utf-8")
        quellen[f"{name}/README.md"] = "\n".join(
            z for z in text.splitlines() if re.search(r"\bfork(ed)? (from|of)\b", z, re.I))
    bekannt = {b.lower() for b in BEURTEILT}
    offen = {h: q for q, text in quellen.items() for h in HINWEIS.findall(text) if h.lower() not in bekannt}
    assert not offen, (f"Hinweise auf fremden Code ohne Urteil: {offen}. Lizenz lesen, dann NOTICE und "
                       "BEURTEILT nachführen.")
    assert "github.com/toji/gl-matrix" in HINWEIS.findall(quellen["three/build/three.core.js"]), (
        "Die Suche greift nicht mehr.")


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
    assert notice == _notice(), "Das Rad trägt ein anderes NOTICE als das Repo."


def test_zwei_bauten_ergeben_dieselbe_pruefsumme(archive):
    a, b = (hashlib.sha256(p.read_bytes()).hexdigest() for p in archive)
    assert a == b
