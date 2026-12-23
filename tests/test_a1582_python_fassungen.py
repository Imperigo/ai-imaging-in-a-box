"""A1582 · «IFC auch mit neuem Python»: Die IFC-Umgebung richtet sich mit Python 3.11 bis 3.14 ein. Mit jedem anderen sagt
Visbox vor dem ersten Abruf, welche Fassung sie braucht, und lädt dafür nichts.

Kein Netz ausser 127.0.0.1. Die Tabelle ``WHEELS`` ist am Paketindex gelesen und an den geladenen Wheels nachgerechnet
(23.12.2026); dass sich die Umgebung damit wirklich einrichtet und eine IFC-Datei liest, steht in den Belegen zu A1582.
"""
from __future__ import annotations

import re
import subprocess
import sys

import pytest
import test_a1206_bausteine as t

from aiimaging import bausteine as B

server = t.server
_platz = t._platz
LINUX, MAC = "Linux x86_64", "macOS arm64"
#: Paket, Python, Rechner, Prüfsumme. numpy hat für macOS je Fassung zwei Wheels (ab macOS 11 und ab macOS 14).
WHEELS = (
    ("ifcopenshell", "3.11", "Linux x86_64", "612e955ab0975bbc4134fe26c4c36d71a12525fd5c4b391573e6df3cd81713ec"),
    ("ifcopenshell", "3.12", "Linux x86_64", "dd154b121815e25bc4890f030bf2bdd8d99b059448e0d1205ac81388a3d321f4"),
    ("ifcopenshell", "3.13", "Linux x86_64", "c03c47abbfd0afddcbc91b510d984d7c017a222877460da5e0a6496d89f185e4"),
    ("ifcopenshell", "3.14", "Linux x86_64", "15b488347efce0d7f5ab5b6d5561cf30428353b6ee8c7c8a53724f4b10ad4ac6"),
    ("ifcopenshell", "3.11", "macOS arm64", "7dba9a0348600bd59ceb9222333e493b9b1c49fc69251a73bc707e77a445007d"),
    ("ifcopenshell", "3.12", "macOS arm64", "89e60dbe8ea7014174ab332b6caad25465c446c118a896435f594ab24602a10a"),
    ("ifcopenshell", "3.13", "macOS arm64", "9444ed9b924eaa76037653c56261098846bffa2f4732eefa8b83687163addecd"),
    ("ifcopenshell", "3.14", "macOS arm64", "8cf1f7fd49367aeba75eb56682f1454b2f353a979c6111a165bc05bc62148600"),
    ("shapely", "3.11", "Linux x86_64", "5d61088e2ef71dafad0dd4fae8a521cc1f20da4a89d3096bab5b3260b39b3052"),
    ("shapely", "3.12", "Linux x86_64", "650a5f4d8a8e3c96982079d8c99b6ddbe6602bbd1e34c75c2b95dbc0d28ac997"),
    ("shapely", "3.13", "Linux x86_64", "f340e7f99aaee3df5acd6b247cddf723051a7c93d1e1ef09025b80d84e4c0ded"),
    ("shapely", "3.14", "Linux x86_64", "74f4313af38d6e49ea83532d6cedfb4fe5e6c5485d7c40202bd61b19d6ff09bf"),
    ("shapely", "3.15", "Linux x86_64", "fdb599ec540cea5b635ac47bf24fca4cdfd1c39730ffc0b6cf0d2666b0dd9a33"),
    ("shapely", "3.11", "macOS arm64", "7c0b262116bb75b86751440b42e19673911bc0a8f0d5ce723ce294c3d6e4d5c0"),
    ("shapely", "3.12", "macOS arm64", "c36ccbff5c3374c349c370bfdac22c7676b268b4a707c98e9031f498965aa02d"),
    ("shapely", "3.13", "macOS arm64", "d75957716368f919c63016dae1977a0d007e15f06861cd178701edb91b08d2b0"),
    ("shapely", "3.14", "macOS arm64", "0a63e6b68ec785ef3aae3935c4aa9fb8edccced94e23c79d5d85276442c60859"),
    ("shapely", "3.15", "macOS arm64", "556f20346a7d96fefbb71b74640d84ca14041703d60f0d2ff47b29d9b3e0093d"),
    ("numpy", "3.11", "Linux x86_64", "89cd468399cfd2504718f0ba50e410dca55a170b61a02ad92bb18c8a65186e93"),
    ("numpy", "3.12", "Linux x86_64", "90f9849678c75fe7afa2d348ac842c168b0a4d3d61919687216dfc547976d853"),
    ("numpy", "3.13", "Linux x86_64", "a7830bab239b79cda9c08c2da014761cafb48da6150e1da17ac06283f43b6089"),
    ("numpy", "3.14", "Linux x86_64", "a2c306dea656c12c68f51f4cea133cbe78ca7435eb28c735eac1d3ebe73be6e8"),
    ("numpy", "3.11", "macOS arm64", "110f8b71aacb688ec69062bb7f6938a0f8acb01b7c1c4beb453c65b6d234584d"),
    ("numpy", "3.11", "macOS arm64", "4cfe66903cc32a9921a6733d96b19bb6abf310397581bbad89c228f5abaf0ee8"),
    ("numpy", "3.12", "macOS arm64", "ebfb099f8dcf083deef3ac1ca4c1503f387cf76296fcb3816b66f5ecb5f54fdb"),
    ("numpy", "3.12", "macOS arm64", "3213d622a0283a39a93d188f3cf72b26862df52fbb4ca3697f51705016523d41"),
    ("numpy", "3.13", "macOS arm64", "bf162abab1c1a736333192707cef898e735a5ca00f38f27eeedf44b39d9e85eb"),
    ("numpy", "3.13", "macOS arm64", "043191bfa8eab18c776647b62723ac9dddece59743b13f49b2016094129c2b3f"),
    ("numpy", "3.14", "macOS arm64", "38efbc8de75c7a0fc1ac190162d892787f3f47b57cc291231aafee36b80982b7"),
    ("numpy", "3.14", "macOS arm64", "d581b735e177fdcdce6fed8e7e8880a3fb6ee4e3653a3ac6af01c6f4c03effc5"),
)
#: Diese Wheels gelten für jedes Python und jeden Rechner.
UEBERALL = {
    "isodate": "28009937d8031054830160fce6d409ed342816b543597cece116d966c6d99e15",
    "python-dateutil": "a5e246f79eb80475e691bf93862cead98decd8a498cf53ba0516fcdc0f50dc1c",
    "tzdata": "0a10eec6e13ef16b627fabed9a5f2ba61a62b1c67f327305f4e7e412a70b4aec",
    "six": "4721f391ed90541fddacab5acf947aa0d3dc7d27b2e1e8eda2be8970586c3274",
    "lark": "c629b661023a014c37da873b4ff58a817398d12635d3bbb2c5a03be7fe5d1e12",
    "typing-extensions": "481caa481374e813c1b176ada14e97f1f67a4539ce9cfeb3f350d78d6370c2e8",
    "trimesh": "4e0bc8cfa393a2367d3a08a442f9f41e2de36537cb9f258ce7d7cba2d523f503",
}
#: Die Prüfsummen vor A1582, Zeile für Zeile.
VORHER = {
    "ifcopenshell": ["612e955ab0975bbc4134fe26c4c36d71a12525fd5c4b391573e6df3cd81713ec",
                     "dd154b121815e25bc4890f030bf2bdd8d99b059448e0d1205ac81388a3d321f4"],
    "shapely": ["5d61088e2ef71dafad0dd4fae8a521cc1f20da4a89d3096bab5b3260b39b3052",
                "650a5f4d8a8e3c96982079d8c99b6ddbe6602bbd1e34c75c2b95dbc0d28ac997"],
    "numpy": ["89cd468399cfd2504718f0ba50e410dca55a170b61a02ad92bb18c8a65186e93",
              "90f9849678c75fe7afa2d348ac842c168b0a4d3d61919687216dfc547976d853"],
}
FASSUNGEN = {"ifcopenshell": "0.8.5", "shapely": "2.2.0", "numpy": "2.4.6", "isodate": "0.7.2", "python-dateutil": "4.0.0",
             "tzdata": "2026.6", "six": "1.17.0", "lark": "1.3.1", "typing-extensions": "4.16.0", "trimesh": "5.2.5"}


def _liste() -> dict[str, tuple[str, list[str]]]:
    """``{paket: (fassung, prüfsummen)}``, gelesen wie pip: Eine Zeile mit Rückstrich geht weiter."""
    zeilen = B.IFC_ANFORDERUNGEN.replace("\\\n", " ").splitlines()
    return {(k := z.split())[0].split("==")[0]: (k[0].split("==")[1], [h.removeprefix("--hash=sha256:") for h in k[1:]])
            for z in zeilen}


# ------------------------------------------------------------------------------------- Die Liste
@pytest.mark.parametrize("rechner", [LINUX, MAC])
@pytest.mark.parametrize("python", ["3.11", "3.12", "3.13", "3.14"])
def test_jedes_paket_hat_fuer_diese_fassung_eine_pruefsumme(python, rechner):
    liste = _liste()
    for paket in liste:
        soll = {UEBERALL[paket]} if paket in UEBERALL else {h for p, f, r, h in WHEELS if (p, f, r) == (paket, python, rechner)}
        assert soll and soll <= set(liste[paket][1]), (paket, python, rechner)


def test_die_liste_nennt_genau_diese_wheels_und_keines_mehr():
    soll = {p: {h} for p, h in UEBERALL.items()}
    for p, _f, _r, h in WHEELS:
        soll.setdefault(p, set()).add(h)
    assert {p: set(h) for p, (_, h) in _liste().items()} == soll
    assert all(len(h) == len(set(h)) for _, h in _liste().values()), "keine Prüfsumme doppelt"


def test_die_fassungen_der_pakete_und_die_alten_pruefsummen_bleiben():
    liste = _liste()
    assert {p: f for p, (f, _) in liste.items()} == FASSUNGEN
    for p, alt in VORHER.items():
        assert liste[p][1][:2] == alt, p


def test_die_genannten_fassungen_sind_die_mit_allen_wheels():
    """Heute 3.11 bis 3.14: Für 3.15 gibt es nur shapely."""
    je = [{f for p, f, r, _ in WHEELS if (p, r) == (paket, rechner)} for paket in VORHER for rechner in (LINUX, MAC)]
    assert set(B.IFC_FASSUNGEN) == set.intersection(*je) and "3.15" in set.union(*je)


# ------------------------------------------------------------------------------------- Die Frage nach dem Python
def _als(fassung: tuple, name: str = "cpython", ohne_gil: int | None = 0) -> str:
    return (f"import sys, sysconfig, types\nsys.version_info = {fassung}\n"
            f"sys.implementation = types.SimpleNamespace(name={name!r})\nsysconfig.get_config_var = lambda n: {ohne_gil}\n")


@pytest.mark.parametrize("vor,urteil", [
    (_als((3, 10, 9), ohne_gil=None), "Python 3.10"), (_als((3, 11, 0), ohne_gil=None), ""), (_als((3, 12, 3)), ""),
    (_als((3, 13, 1)), ""), (_als((3, 14, 6)), ""), (_als((3, 15, 0)), "Python 3.15"), (_als((3, 1, 4)), "Python 3.1"),
    (_als((3, 14, 0), ohne_gil=1), "Python 3.14 ohne GIL"), (_als((3, 11, 13), "pypy", None), "PyPy 3.11"),
    (_als((3, 12, 0), "graalpy", None), "graalpy 3.12")])
def test_das_urteil_ueber_ein_python(vor, urteil):
    r = subprocess.run([sys.executable, "-I", "-c", vor + B.IFC_PYTHON], capture_output=True, text=True)
    assert (r.returncode, r.stdout.strip(), r.stderr) == (0, urteil, "")


class _Mit(t._Ausfuehren):
    """Der Stellvertreter aus A1206; nur die Frage nach dem Python beantwortet er für vorgegebene Fassungen, mit dem
    echten Text aus ``IFC_PYTHON`` in einem echten Interpreter. ``ohne_venv``: Pythons, denen ensurepip fehlt."""

    def __init__(self, hier=(3, 15, 0), ohne_venv=(), **kw):
        super().__init__(**kw)
        self.hier, self.ohne_venv = hier, ohne_venv

    def __call__(self, argv, **kw):
        if "-c" in argv and argv[-1].endswith(B.IFC_PYTHON):
            self.aufrufe.append(list(argv))
            m = re.search(r"python3\.(\d+)$", argv[0])
            vor = "import ensurepip, venv\n" + _als((3, int(m[1]), 0) if m else self.hier)
            if m and f"3.{m[1]}" in self.ohne_venv:
                vor += "sys.modules['ensurepip'] = None\n"
            return subprocess.run([sys.executable, "-I", "-c", vor + argv[-1]], capture_output=True, text=True)
        return super().__call__(argv, **kw)


def _da(monkeypatch, *fassungen: str) -> None:
    """Auf dem Rechner liegen ausser dem laufenden genau diese Pythons."""
    echt = B.shutil.which
    monkeypatch.setattr(B.shutil, "which", lambda n, *a, **k: (
        (f"/usr/bin/{n}" if n[6:] in fassungen else None) if n.startswith("python3.") else echt(n, *a, **k)))


# ------------------------------------------------------------------------------------- Der Satz statt des Abrufs
def test_ohne_passendes_wheel_steht_der_satz_vor_dem_ersten_abruf_und_nichts_entsteht(server, tmp_path, monkeypatch):
    t._heim(monkeypatch, tmp_path)
    _da(monkeypatch)
    ausfuehren = _Mit()
    lauf, vorher = t._lauf(server, ausfuehren=ausfuehren), []
    echt = B.Lauf.lade
    monkeypatch.setattr(B.Lauf, "lade", lambda self, *a, **k: (vorher.append(sys.stdout.getvalue()), echt(self, *a, **k))[1])
    rc, aus, fehler = t._holen(lauf)
    satz = ("Die IFC-Umgebung lässt sich hier nicht einrichten, denn sie braucht Python 3.11 bis 3.14, und Visbox läuft hier mit "
            "Python 3.15. Dafür wird nichts geladen. Nächster Schritt: Python 3.12 installieren und Visbox damit neu einrichten "
            "(«./install-linux.sh --python <Pfad>»), danach «visbox --nur-bausteine».")
    assert vorher and satz in vorher[0] and aus.count("Nächster Schritt: Python") == 1, aus
    assert rc == 3 and "IFC-Umgebung" not in fehler and "Netz und freien Platz" not in fehler + aus and "IFC-Umgebung 65 MB" not in aus
    zeilen = t._bericht(aus)
    assert zeilen["ifc"][0] == "abgebrochen" and "Python 3.15" in zeilen["ifc"][1]
    assert {zeilen[k][0] for k in ("blender", "himmel", "material")} == {"geholt"}
    assert not [a for a in ausfuehren.aufrufe if "ifc" in " ".join(a[1:]) and ("venv" in a or "install" in a)], ausfuehren.aufrufe
    assert not [p.name for p in t._ordner().iterdir() if "ifc" in p.name or p.name.startswith(".entpackt")]

    rc, aus, _ = t._holen(lauf)      # alles andere ist da
    assert rc == 3 and satz in aus and "Alle anderen Bausteine sind da, es wird nichts geholt." in aus and "Hole" not in aus


def test_der_satz_steht_auch_vor_der_frage(server, tmp_path, monkeypatch, capsys):
    t._heim(monkeypatch, tmp_path)
    _da(monkeypatch)
    gesehen = []
    monkeypatch.setattr(B, "_frage", lambda _t: gesehen.append(capsys.readouterr().out) or False)
    anzahl = len(server.log)
    assert B.holen(t._lauf(server, ausfuehren=_Mit()), fragen=True) == 0
    oben, unten = gesehen[0].split("Zu holen:")
    assert "Python 3.11 bis 3.14" in oben and "IFC-Umgebung" not in unten and "Blender" in unten
    assert len(server.log) == anzahl


@pytest.mark.parametrize("da,ohne_venv,soll", [
    (("3.11", "3.12", "3.14"), (), "Python 3.12 ist auf diesem Rechner schon da; Visbox damit neu einrichten («./install-linux.sh --python python3.12»)"),
    (("3.11", "3.13"), (), "Python 3.11 ist auf diesem Rechner schon da; Visbox damit neu einrichten («./install-linux.sh --python python3.11»)"),
    (("3.13", "3.14"), (), "Python 3.14 ist auf diesem Rechner schon da; Visbox in einer neuen Umgebung mit «python3.14» einrichten"),
    (("3.12", "3.13"), ("3.12",), "Python 3.13 ist auf diesem Rechner schon da; Visbox in einer neuen Umgebung mit «python3.13» einrichten"),
    (("3.12",), ("3.12",), "Python 3.12 installieren und Visbox damit neu einrichten («./install-linux.sh --python <Pfad>»)")],
    ids=["zuerst-3.12", "dann-3.11", "dann-das-neueste", "ohne-venv-gilt-nicht", "keines"])
def test_eine_passende_fassung_auf_dem_rechner_wird_genannt(tmp_path, monkeypatch, da, ohne_venv, soll):
    """Das Skript nimmt nur 3.11 und 3.12; für 3.13 und 3.14 nennt der Satz darum nicht das Skript."""
    _da(monkeypatch, *da)
    lauf = B.Lauf(ordner=tmp_path / "b", dateien=(), ausfuehren=_Mit(ohne_venv=ohne_venv), python="/usr/bin/python3")
    grund, schritt = B.ifc_python_fehlt(lauf)
    assert "Python 3.15" in grund and schritt.startswith(f"Nächster Schritt: {soll}, danach «visbox --nur-bausteine».")
    with pytest.raises(B.Fehler) as e:
        B.hole_ifc(lauf)
    assert (str(e.value), e.value.schritt) == (grund, schritt)
    assert not [p.name for p in (tmp_path / "b").iterdir() if p.is_dir()], "keine halbe Umgebung"


def test_das_skript_nimmt_genau_die_fassungen_die_der_satz_mit_ihm_nennt():
    skript = t.SKRIPT.read_text(encoding="utf-8")
    assert re.findall(r'case "\$f" in ([\d.|]+)\)', skript) == ["3.11|3.12"]


def test_die_auskunft_verspricht_keinen_abruf_der_nicht_geht(server, tmp_path, monkeypatch, capsys):
    t._heim(monkeypatch, tmp_path)
    _da(monkeypatch, "3.12")
    assert B.zeigen(t._lauf(server, ausfuehren=_Mit())) == 0
    aus = capsys.readouterr().out
    ifc = next(z for z in aus.splitlines() if z.startswith("  ifc "))
    assert "Python 3.11 bis 3.14" in ifc and "python3.12" in ifc and "holt Visbox" not in ifc
    assert "IFC-Umgebung 65 MB" not in aus


@pytest.mark.parametrize("hier", [(3, 11, 9), (3, 12, 3), (3, 13, 5), (3, 14, 0)], ids=lambda v: f"{v[0]}.{v[1]}")
def test_mit_jeder_genannten_fassung_wird_eingerichtet_wie_bisher(server, tmp_path, monkeypatch, hier):
    t._heim(monkeypatch, tmp_path)
    ausfuehren = _Mit(hier)
    rc, aus, fehler = t._holen(t._lauf(server, ausfuehren=ausfuehren))
    assert rc == 0 and t._bericht(aus)["ifc"][0] == "geholt" and "braucht Python" not in aus, aus + fehler
    pip = next(a for a in ausfuehren.aufrufe if "install" in a)
    assert "--require-hashes" in pip and "--only-binary=:all:" in pip


def test_bei_einer_besonderen_bauart_nennt_der_satz_die_uebliche(tmp_path, monkeypatch):
    _da(monkeypatch)
    for urteil, soll in (("Python 3.14 ohne GIL", True), ("PyPy 3.11", True), ("Python 3.15", False)):
        monkeypatch.setattr(B, "_python_urteil", lambda *_a, u=urteil: u)
        grund = B.ifc_python_fehlt(B.Lauf(ordner=tmp_path))[0]
        assert ("in der üblichen Bauart (CPython mit GIL)" in grund) is soll and grund.endswith(f"hier mit {urteil}")


def test_startet_das_python_nicht_sagt_das_erst_das_anlegen(tmp_path):
    lauf = B.Lauf(ordner=tmp_path / "b", dateien=(), python=str(tmp_path / "keines"))
    assert B.ifc_python_fehlt(lauf) == ("", "")
