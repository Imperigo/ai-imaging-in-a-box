"""A1206 «Bausteine nach dem Skript»: nach ``install-linux.sh`` fehlt kein Baustein ohne Satz.

**Der Anlass** (Sichtung 19.12.2026, Entwurf L13, Abnahmepunkt 2): Nach A1178 installierte das Skript
die Rechen-Umgebung und Visbox, aber Blender, die IFC-Umgebung, die Himmelsbilder, die Texturen, die
Umfeld-Modelle und das Sprachmodell für «Lot» musste der Nutzer selbst finden. Jetzt holt das Skript
auf Wunsch (``--bausteine``) fünf davon von der offiziellen Quelle, jeden mit Fassung und Prüfsumme an
einer Stelle, und das Sprachmodell verlangt es mit einem Satz; ohne den Schalter nennt es für jeden
Baustein den Satz und den Bezugsort. Der Wunsch-Schalter hat einen Grund: Blender allein sind 380 MB,
und die Proben der Reihe 1178 fahren das Skript ohne Netz bis zum Ende.

**Was hier bewiesen wird** (alles ohne Netz: Stellvertreter für die Quellen, ``file://`` und 127.0.0.1):

* Satz 1: ein leerer Heimordner, ``--nur-bausteine`` mit Stellvertretern: jeder der sechs Bausteine ist
  geholt oder mit Satz und Bezugsort verlangt, und die Umgebungsdatei nennt die Orte, an denen Visbox
  sie findet. Dazu die Auskunft ohne Netz (``--bausteine-zeigen``) und der Lauf ohne Schalter.
* Satz 2: eine falsche Prüfsumme bricht den einen Baustein mit Satz ab, nicht das ganze Skript.
* Satz 3: ``HINWEIS-LIZENZEN.txt`` nennt jeden Baustein wie die Tabelle im Skript (Name, Fassung,
  Lizenz, «geholt vom Skript» oder «vom Nutzer zu holen»); der Teil aus A1183 steht unverändert.
* Die Gegenprobe (Skill ``fabrik-bau`` 5b) steht als eigener Abschnitt unten.
"""
from __future__ import annotations

import hashlib
import http.server
import io
import os
import re
import shlex
import shutil
import signal
import socketserver
import subprocess
import tarfile
import threading
import time
import zipfile
from pathlib import Path

import pytest

WURZEL = Path(__file__).resolve().parents[1]
LINUX = WURZEL / "packaging" / "linux"
SKRIPT = LINUX / "install-linux.sh"
HINWEIS = LINUX / "HINWEIS-LIZENZEN.txt"
LIESMICH = LINUX / "LIESMICH-LINUX.txt"
SECHS = ("blender", "ifc", "himmel", "material", "umfeld", "sprache")
KARTEN = ("Color", "Roughness", "NormalGL", "Displacement", "AmbientOcclusion")

#: Länge und Prüfsumme des Hinweises, wie A1184 ihn eingespielt hat (Kopf d7537b53): der Teil zu den
#: nachgeladenen Paketen aus A1183 (Abschnitte 1 bis 4) bleibt Byte für Byte, A1206 hängt nur an.
HINWEIS_BASIS_LAENGE = 9833
HINWEIS_BASIS_SHA256 = "c520c437bccdca0ede73a73d28367a9619780a2829fabace87f927ccb6a123fc"


# ------------------------------------------------------------------------------ die Tabelle lesen
def _tabelle_text() -> str:
    text = SKRIPT.read_text(encoding="utf-8")
    treffer = re.search(r"<<'TABELLE'\n(.*?)\nTABELLE\n", text, re.S)
    assert treffer, "Die Tabelle der Bausteine (Heredoc TABELLE) steht nicht im Skript."
    return treffer.group(1)


def _zeilen(tabelle: str) -> list[list[str]]:
    return [z.split("|") for z in tabelle.splitlines() if z.strip() and not z.lstrip().startswith("#")]


def _bausteine(tabelle: str | None = None) -> dict[str, list[str]]:
    """``B``-Zeilen: Schlüssel → [Schlüssel, Name, Fassung, Lizenz, Zustand, Bezugsort, Satz]."""
    return {z[1]: z[1:] for z in _zeilen(tabelle or _tabelle_text()) if z[0] == "B"}


def _dateien(tabelle: str | None = None) -> list[list[str]]:
    """``F``-Zeilen: [Schlüssel, Datei, Adresse, Prüfsumme, Name]."""
    return [z[1:] for z in _zeilen(tabelle or _tabelle_text()) if z[0] == "F"]


# ------------------------------------------------------------------------------ Stellvertreter
def _sha(daten: bytes) -> str:
    return hashlib.sha256(daten).hexdigest()


def _inhalt(schluessel: str, datei: str) -> bytes:
    """Was der Stellvertreter für eine Datei der Tabelle ausliefert (Form wie die echte Quelle)."""
    if schluessel == "blender":
        puffer = io.BytesIO()
        top = datei.removesuffix(".tar.xz")
        with tarfile.open(fileobj=puffer, mode="w:xz") as t:
            daten = b"#!/bin/sh\necho Blender stellvertreter\n"
            info = tarfile.TarInfo(f"{top}/blender")
            info.size, info.mode = len(daten), 0o755
            t.addfile(info, io.BytesIO(daten))
        return puffer.getvalue()
    if schluessel == "himmel":
        return b"#?RADIANCE\nFORMAT=32-bit_rle_rgbe\n" + datei.encode()
    if datei.endswith(".zip"):
        puffer = io.BytesIO()
        basis = datei.removesuffix(".zip")
        with zipfile.ZipFile(puffer, "w") as z:
            if schluessel == "material":
                for karte in KARTEN:
                    z.writestr(f"{basis}_{karte}.jpg", b"jpg " + karte.encode())
                z.writestr(f"{basis}.blend", b"nicht gebraucht")
            else:
                raise AssertionError(f"kein Stellvertreter für {schluessel}/{datei}")
        return puffer.getvalue()
    raise AssertionError(f"kein Stellvertreter für {schluessel}/{datei}")


def _quellen(tmp: Path, *, falsch: dict[str, str] | None = None, tabelle: str | None = None) -> tuple[Path, Path]:
    """Stellvertreter-Quellen und eine Tabelle, die auf sie zeigt (Zeilen B unverändert aus dem Skript).

    ``falsch``: Schlüssel → Datei, deren Prüfsumme in der Tabelle falsch eingetragen wird.
    """
    quellen = tmp / "quellen"
    quellen.mkdir(exist_ok=True)
    original = tabelle or _tabelle_text()
    ausgabe = []
    for z in _zeilen(original):
        if z[0] == "F":
            _, schluessel, datei, _adresse, _sha_alt, name = z[:6]
            daten = _inhalt(schluessel, datei)
            (quellen / datei).write_bytes(daten)
            soll = "0" * 64 if (falsch or {}).get(schluessel) == datei else _sha(daten)
            z = ["F", schluessel, datei, (quellen / datei).as_uri(), soll, name]
        ausgabe.append("|".join(z))
    ziel = tmp / "tabelle.txt"
    ziel.write_text("\n".join(ausgabe) + "\n", encoding="utf-8")
    return quellen, ziel


def _rad(ordner: Path, name: str, fassung: str, code: str) -> Path:
    """Ein winziges Wheel (nur Python), damit pip die IFC-Umgebung ohne Netz anlegen kann."""
    ordner.mkdir(parents=True, exist_ok=True)
    datei = ordner / f"{name}-{fassung}-py3-none-any.whl"
    info = f"{name}-{fassung}.dist-info"
    inhalt = {
        f"{name}/__init__.py": code,
        f"{info}/METADATA": f"Metadata-Version: 2.1\nName: {name}\nVersion: {fassung}\n",
        f"{info}/WHEEL": "Wheel-Version: 1.0\nGenerator: probe\nRoot-Is-Purelib: true\nTag: py3-none-any\n",
    }
    with zipfile.ZipFile(datei, "w") as z:
        for pfad, text in inhalt.items():
            z.writestr(pfad, text)
        z.writestr(f"{info}/RECORD", "".join(f"{p},,\n" for p in inhalt) + f"{info}/RECORD,,\n")
    return datei


def _ifc(tmp: Path, *, falsch: bool = False) -> tuple[Path, Path]:
    rad = _rad(tmp / "raeder", "ifcopenshell", "0.8.5", "version = '0.8.5'\n")
    summe = "0" * 64 if falsch else _sha(rad.read_bytes())
    anf = tmp / "anforderungen-ifc.txt"
    anf.write_text(f"ifcopenshell==0.8.5 \\\n    --hash=sha256:{summe}\n", encoding="utf-8")
    return anf, rad.parent


def _python() -> str:
    for kandidat in ("python3.12", "python3.11"):
        pfad = shutil.which(kandidat)
        if pfad:
            probe = subprocess.run([pfad, "-c", "import venv, ensurepip"], capture_output=True)
            if probe.returncode == 0:
                return pfad
    pytest.skip("kein Python 3.11 oder 3.12 mit venv und ensurepip auf diesem Rechner")


def _schein(tmp: Path, **befehle: str) -> Path:
    """Stellvertreter-Befehle vorne im Suchpfad: ``id`` (kein root), ``df`` und was die Probe verlangt."""
    ordner = tmp / "schein"
    ordner.mkdir(exist_ok=True)
    befehle.setdefault("id", "#!/bin/sh\necho 1000\n")
    for name, text in befehle.items():
        (ordner / name).write_text(text, encoding="utf-8")
        (ordner / name).chmod(0o755)
    return ordner


def _lauf(tmp: Path, *args: str, tabelle: Path | None = None, ifc: tuple[Path, Path] | None = None,
          heim: Path | None = None, schein: Path | None = None, env: dict[str, str] | None = None,
          timeout: int = 180, python: str | None = None) -> subprocess.CompletedProcess:
    heim = heim or tmp / "heim"
    heim.mkdir(parents=True, exist_ok=True)
    umgebung = {"PATH": f"{schein or _schein(tmp)}:/usr/bin:/bin", "HOME": str(heim), "PIP_NO_INDEX": "1",
                "PIP_DISABLE_PIP_VERSION_CHECK": "1"}
    if tabelle:
        umgebung["VISBOX_BAUSTEINE_TABELLE"] = str(tabelle)
    if ifc:
        umgebung["VISBOX_IFC_ANFORDERUNGEN"] = str(ifc[0])
        umgebung["PIP_FIND_LINKS"] = str(ifc[1])
    umgebung.update(env or {})
    return subprocess.run(["bash", str(SKRIPT), *args, "--python", python or _python()],
                          capture_output=True, text=True, env=umgebung, timeout=timeout, cwd=tmp)


def _bericht(ausgabe: str) -> dict[str, tuple[str, str]]:
    """Die Berichtszeilen ``  <schluessel>  <zustand>  <rest>`` des Skripts."""
    zeilen = {}
    for z in ausgabe.splitlines():
        t = re.match(r"^\s{2}(\w+)\s+(geholt|vorhanden|verlangt|abgebrochen)\b\s*(.*)$", z)
        if t and t.group(1) in SECHS:
            zeilen[t.group(1)] = (t.group(2), t.group(3))
    return zeilen


def _bausteine_ordner(heim: Path) -> Path:
    return heim / ".local" / "share" / "visbox" / "bausteine"


@pytest.fixture(scope="module")
def geholt(tmp_path_factory):
    """Ein Lauf für Satz 1 (die Umgebung der IFC-Umgebung anzulegen dauert einige Sekunden)."""
    tmp = tmp_path_factory.mktemp("a1206")
    quellen, tabelle = _quellen(tmp)
    ifc = _ifc(tmp)
    r = _lauf(tmp, "--nur-bausteine", tabelle=tabelle, ifc=ifc)
    return tmp, r, quellen, tabelle, ifc


# ------------------------------------------------------------------------------ Satz 1
def test_satz1_jeder_der_sechs_bausteine_ist_geholt_oder_mit_satz_verlangt(geholt):
    tmp, r, *_ = geholt
    assert r.returncode == 0, (r.stdout[-2000:], r.stderr[-2000:])
    zeilen = _bericht(r.stdout)
    assert set(zeilen) == set(SECHS), zeilen
    for schluessel, (zustand, rest) in zeilen.items():
        assert zustand in ("geholt", "verlangt"), (schluessel, zustand)
        if zustand == "verlangt":
            assert "https://" in rest and len(rest) > 40, f"{schluessel}: verlangt ohne Satz und Bezugsort: {rest!r}"
    assert zeilen["sprache"][0] == "verlangt"
    assert [s for s, (z, _) in zeilen.items() if z == "geholt"] == ["blender", "ifc", "himmel", "material"]
    assert zeilen["umfeld"][0] == "verlangt" and "AIIMAGING_UMFELD_ORDNER" in zeilen["umfeld"][1]


def test_satz1_die_dateien_liegen_dort_wo_visbox_sie_findet(geholt):
    tmp, r, *_ = geholt
    ordner = _bausteine_ordner(tmp / "heim")
    assert os.access(ordner / "blender" / "blender-5.2.2-linux-x64" / "blender", os.X_OK)
    assert (ordner / "ifc-venv" / "bin" / "python").exists()
    himmel = sorted(p.name for p in (ordner / "himmel").glob("*.hdr"))
    assert len(himmel) == 8 and all(re.fullmatch(r"[a-z-]+__[a-z0-9_]+_2k\.hdr", n) for n in himmel), himmel
    material = {p.name for p in (ordner / "material").glob("*.jpg")}
    assert len(material) == 11 * len(KARTEN), sorted(material)
    assert "sichtbeton-sandgestrahlt__Concrete037_1K-JPG_Color.jpg" in material
    assert (ordner / "umfeld").is_dir(), "der Ordner für das, was Visbox selbst lädt, fehlt"
    env = (ordner / "umgebung.sh").read_text(encoding="utf-8")
    for name in ("AIIMAGING_BLENDER", "AIIMAGING_IFC_PYTHON", "AIIMAGING_HIMMEL_ORDNER",
                 "AIIMAGING_MATERIAL_ORDNER", "AIIMAGING_UMFELD_ORDNER"):
        zeile = [z for z in env.splitlines() if z.startswith(f"export {name}=")]
        assert len(zeile) == 1, (name, env)
        pfad = shlex.split(zeile[0].split("=", 1)[1])[0]
        assert Path(pfad).exists(), (name, pfad)
    assert "/home/" not in r.stdout + r.stderr or str(tmp) in r.stdout  # nur Pfade aus dem Heim der Probe


def test_satz1_ein_zweiter_lauf_holt_nichts_neu(geholt):
    tmp, _r, quellen, tabelle, ifc = geholt
    stillgelegt = quellen.rename(tmp / "quellen-weg")  # ist etwas zu holen, fehlt die Quelle
    try:
        r = _lauf(tmp, "--nur-bausteine", tabelle=tabelle, ifc=ifc)
    finally:
        stillgelegt.rename(quellen)
    assert r.returncode == 0, (r.stdout[-1500:], r.stderr[-1500:])
    zeilen = _bericht(r.stdout)
    assert [zeilen[s][0] for s in SECHS[:4]] == ["vorhanden"] * 4, zeilen


def test_satz1_ohne_schalter_nennt_das_skript_je_baustein_satz_und_bezugsort(tmp_path):
    """Auskunft ohne Netz und ohne etwas anzulegen: sechs Zeilen, je mit Satz und Adresse."""
    r = _lauf(tmp_path, "--bausteine-zeigen")
    assert r.returncode == 0, (r.stdout, r.stderr)
    zeilen = _bericht(r.stdout)
    assert set(zeilen) == set(SECHS), r.stdout
    for schluessel, (zustand, rest) in zeilen.items():
        assert zustand == "verlangt", (schluessel, zustand)
        assert "https://" in rest and len(rest) > 40, (schluessel, rest)
    assert "--bausteine" in r.stdout, "der Satz nennt nicht, wie das Skript die Bausteine holt"
    assert not _bausteine_ordner(tmp_path / "heim").exists(), "Auskunft darf nichts anlegen"


def test_satz1_der_lauf_ohne_schalter_holt_nichts_und_nennt_die_bausteine(tmp_path):
    """Die Reihe 1178 fährt das Skript ohne Netz bis zum Ende; das bleibt so (kein Abruf ohne Wunsch)."""
    import test_a1178_linux_paket as t1178
    r, _ziel, heim = t1178._lauf(tmp_path)
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert set(_bericht(r.stdout)) == set(SECHS), r.stdout
    assert not _bausteine_ordner(heim).exists()


# ------------------------------------------------------------------------------ Satz 2
def test_satz2_eine_falsche_pruefsumme_bricht_nur_diesen_baustein_ab(tmp_path):
    himmel = [d for d in _dateien() if d[0] == "himmel"][3][1]
    _q, tabelle = _quellen(tmp_path, falsch={"himmel": himmel})
    r = _lauf(tmp_path, "--nur-bausteine", tabelle=tabelle, ifc=_ifc(tmp_path))
    assert r.returncode == 3, (r.stdout[-1500:], r.stderr[-1500:])
    zeilen = _bericht(r.stdout)
    assert zeilen["himmel"][0] == "abgebrochen"
    assert [zeilen[s][0] for s in ("blender", "ifc", "material")] == ["geholt"] * 3, zeilen
    assert "Prüfsumme" in r.stderr and himmel in r.stderr and "Nächster Schritt" in r.stderr, r.stderr
    ordner = _bausteine_ordner(tmp_path / "heim") / "himmel"
    assert not (ordner / himmel).exists(), "die falsche Datei darf nicht liegen bleiben"
    assert not list(ordner.glob("*.teil")), "keine halbe Datei zurücklassen"


def test_satz2_eine_falsche_pruefsumme_der_ifc_umgebung_bricht_nur_sie_ab(tmp_path):
    _q, tabelle = _quellen(tmp_path)
    r = _lauf(tmp_path, "--nur-bausteine", tabelle=tabelle, ifc=_ifc(tmp_path, falsch=True))
    assert r.returncode == 3, (r.stdout[-1500:], r.stderr[-1500:])
    zeilen = _bericht(r.stdout)
    assert zeilen["ifc"][0] == "abgebrochen"
    assert [zeilen[s][0] for s in ("blender", "himmel", "material")] == ["geholt"] * 3, zeilen
    assert "IFC-Umgebung" in r.stderr and "Nächster Schritt" in r.stderr, r.stderr


def test_das_skript_nennt_kein_schema_und_haelt_die_probe_der_reihe_1178_gruen():
    """A1206 braucht Fremdadressen im Skript, die Probe A1178 verbietet ``http(s)://`` dort: Adressen ohne Schema."""
    assert re.findall(r"https?://\S+", SKRIPT.read_text(encoding="utf-8")) == []
    assert all("://" not in z[6] for z in _zeilen(_tabelle_text()) if z[0] == "B")


def test_satz2_jeder_geholte_baustein_hat_fassung_und_pruefsumme_an_einer_stelle():
    bausteine = _bausteine()
    assert set(bausteine) == set(SECHS)
    for schluessel, b in bausteine.items():
        assert len(b) == 7 and all(b[1:3]) and b[4] in ("geholt", "verlangt"), (schluessel, b)
    for schluessel, datei, adresse, summe, name in _dateien():
        assert bausteine[schluessel][4] == "geholt", (schluessel, "Datei für einen verlangten Baustein")
        # Ohne Schema: die Probe der Reihe 1178 verbietet «http(s)://» im Skript; das Skript setzt https:// davor.
        assert "://" not in adresse and re.fullmatch(r"[a-z0-9.-]+\.[a-z]+/\S+", adresse), (datei, adresse)
        assert re.fullmatch(r"[0-9a-f]{64}", summe), (datei, summe)
    for schluessel in ("blender", "himmel", "material"):
        assert [d for d in _dateien() if d[0] == schluessel], f"{schluessel}: keine Datei in der Tabelle"
    skript = SKRIPT.read_text(encoding="utf-8")
    anforderungen = re.search(r"<<'IFCANFORDERUNGEN'\n(.*?)\nIFCANFORDERUNGEN\n", skript, re.S)
    assert anforderungen, "die Anforderungen der IFC-Umgebung stehen nicht im Skript"
    zeilen = [z for z in anforderungen.group(1).splitlines() if re.match(r"^[A-Za-z]", z)]
    assert any(z.startswith("ifcopenshell==" + bausteine["ifc"][2].split()[-1]) for z in zeilen), zeilen
    assert anforderungen.group(1).count("--hash=sha256:") >= len(zeilen)
    assert "--require-hashes" in skript


# ------------------------------------------------------------------------------ Satz 3
def test_satz3_der_hinweis_nennt_jeden_baustein_wie_die_tabelle():
    text = HINWEIS.read_text(encoding="utf-8")
    assert "5 · Bausteine nach dem Skript" in text
    teil = text.split("5 · Bausteine nach dem Skript", 1)[1]
    for schluessel, (_k, name, fassung, lizenz, zustand, bezug, _satz) in _bausteine().items():
        zeilen = [z for z in teil.splitlines() if z.startswith("- ") and name in z]
        assert len(zeilen) == 1, (schluessel, name, zeilen)
        z = zeilen[0]
        assert fassung in z and lizenz in z, (schluessel, z)
        erwartet = "geholt vom Skript" if zustand == "geholt" else "vom Nutzer zu holen"
        assert erwartet in z, (schluessel, erwartet, z)
        assert "https://" + bezug in teil, (schluessel, bezug)
    assert len([z for z in teil.splitlines() if z.startswith("- ")]) == len(SECHS)


def test_satz4_der_teil_aus_a1183_steht_unveraendert():
    daten = HINWEIS.read_bytes()
    assert len(daten) > HINWEIS_BASIS_LAENGE
    assert hashlib.sha256(daten[:HINWEIS_BASIS_LAENGE]).hexdigest() == HINWEIS_BASIS_SHA256


def test_das_liesmich_nennt_den_schalter_und_nicht_mehr_nur_nicht_im_paket():
    text = LIESMICH.read_text(encoding="utf-8")
    assert "--bausteine" in text and "HINWEIS-LIZENZEN.txt" in text


def test_das_skript_ist_gueltiges_bash_und_ohne_sudo():
    assert subprocess.run(["bash", "-n", str(SKRIPT)], capture_output=True).returncode == 0
    text = SKRIPT.read_text(encoding="utf-8")
    assert not re.search(r"(^|[\s;&|(])sudo\s", text), "das Skript braucht kein sudo"
    assert "curl | sh" not in text and "| sh" not in text and "| bash" not in text


def test_keine_fremden_programme_im_produkt_und_keine_regel_3_verletzung():
    """Regel 2 und 3: kein ``import bpy``, kein Benutzerpfad; Blender nur als entpacktes Binary."""
    skript = SKRIPT.read_text(encoding="utf-8")
    assert "import bpy" not in skript
    for text in (skript, HINWEIS.read_text(encoding="utf-8"), LIESMICH.read_text(encoding="utf-8")):
        assert not re.search(r"/(home|Users)/[A-Za-z]", text), "Benutzerpfad"


# ============================================================================ Gegenprobe (5b)
# Angriffsliste in den sieben Kategorien aus A0970; Eingabe, erwartetes und gemessenes Urteil je Fall
# stehen in ``anhang/20261219-A1206/gegenprobe.md`` der Zentrale. Jeder Fall hier ist ein Test.
def _tabelle_mit(tmp: Path, aendere, **kw) -> Path:
    """Die Stellvertreter-Tabelle, danach Zeile für Zeile durch ``aendere(felder) -> felder|None`` geschickt."""
    _q, tabelle = _quellen(tmp, **kw)
    neu = []
    for z in tabelle.read_text(encoding="utf-8").splitlines():
        felder = aendere(z.split("|"))
        if felder is not None:
            neu.append("|".join(felder))
    tabelle.write_text("\n".join(neu) + "\n", encoding="utf-8")
    return tabelle


def _nur_baustein(r, schluessel: str) -> str:
    return _bericht(r.stdout)[schluessel][0]


def _kein_rest(heim: Path) -> None:
    rest = [p for p in heim.rglob("*") if p.name.endswith(".teil") or ".entpackt-" in p.name]
    assert not rest, f"halbe Dateien liegen geblieben: {rest}"


# 1 · Kaputte Eingaben
def test_gp1a_eine_quelle_die_es_nicht_mehr_gibt_bricht_nur_diesen_baustein_ab(tmp_path):
    def f(z):
        if z[0] == "F" and z[1] == "himmel" and z[2].startswith("winter"):
            z[3] = (tmp_path / "gibt-es-nicht.hdr").as_uri()
        return z
    r = _lauf(tmp_path, "--nur-bausteine", tabelle=_tabelle_mit(tmp_path, f), ifc=_ifc(tmp_path))
    assert r.returncode == 3 and _nur_baustein(r, "himmel") == "abgebrochen", (r.stdout[-800:], r.stderr[-800:])
    assert "winter__snow_field_2k.hdr" in r.stderr and "Traceback" not in r.stderr
    assert _nur_baustein(r, "material") == "geholt"
    _kein_rest(tmp_path / "heim")


def test_gp1b_eine_fehlerseite_statt_des_zips_wird_nicht_als_textur_genommen(tmp_path):
    """Die Quelle liefert HTML und die Tabelle trägt (wie nach einem Quellwechsel) deren Prüfsumme."""
    html = b"<!DOCTYPE html><title>Fehler</title>"
    quelle = tmp_path / "fehler.zip"
    quelle.write_bytes(html)

    def f(z):
        if z[0] == "F" and z[1] == "material" and z[2].startswith("Wood096"):
            z[3], z[4] = quelle.as_uri(), _sha(html)
        return z
    r = _lauf(tmp_path, "--nur-bausteine", tabelle=_tabelle_mit(tmp_path, f), ifc=_ifc(tmp_path))
    assert r.returncode == 3 and _nur_baustein(r, "material") == "abgebrochen", (r.stdout[-800:], r.stderr[-800:])
    assert "Zip" in r.stderr and "Wood096" in r.stderr
    assert not list((_bausteine_ordner(tmp_path / "heim") / "material").glob("fichte__*")), "Karten aus einem Nicht-Zip"


@pytest.mark.parametrize("zeile", ["B|blender|nur|vier", "F|himmel|datei|adresse", "X|was|ist|das", ""], ids=["B-kurz", "F-kurz", "Art", "leer"])
def test_gp1c_eine_kaputte_tabelle_endet_mit_satz_und_ohne_abruf(tmp_path, zeile):
    _q, tabelle = _quellen(tmp_path)
    tabelle.write_text(tabelle.read_text(encoding="utf-8") + zeile + "\n", encoding="utf-8")
    r = _lauf(tmp_path, "--nur-bausteine", tabelle=tabelle, ifc=_ifc(tmp_path))
    if zeile == "":
        assert r.returncode == 0, (r.stdout[-500:], r.stderr[-500:])  # Leerzeilen sind erlaubt
        return
    assert r.returncode == 1 and "Tabelle der Bausteine ist fehlerhaft" in r.stderr, (r.stdout, r.stderr)
    assert "Traceback" not in r.stderr and not _bausteine_ordner(tmp_path / "heim").exists()


# 2 · Abbruch und Signale
class _Quelle:
    """Eine Quelle auf 127.0.0.1, die eine halbe Antwort schickt («halb») oder gar nicht antwortet («stumm»)."""

    def __init__(self, modus: str):
        outer = self
        self.angefragt, self.frei = threading.Event(), threading.Event()

        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802
                outer.angefragt.set()
                if modus == "halb":
                    self.send_response(200)
                    self.send_header("Content-Length", "5000000")
                    self.end_headers()
                    self.wfile.write(b"x" * 4096)
                    self.wfile.flush()
                outer.frei.wait(60)

            def log_message(self, *a):  # noqa: D401
                pass

        socketserver.ThreadingTCPServer.allow_reuse_address = True
        self.server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), H)
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.adresse = f"http://127.0.0.1:{self.server.server_address[1]}/blender.tar.xz"

    def zu(self):
        self.frei.set()
        self.server.shutdown()
        self.server.server_close()


def _blender_von(tmp: Path, adresse: str) -> Path:
    def f(z):
        if z[0] == "F" and z[1] == "blender":
            z[3] = adresse
        return z
    return _tabelle_mit(tmp, f)


def test_gp2_ein_signal_mitten_im_abruf_laesst_keine_halbe_datei_und_ein_neuer_lauf_setzt_fort(tmp_path):
    quelle = _Quelle("halb")
    try:
        tabelle = _blender_von(tmp_path, quelle.adresse)
        ifc = _ifc(tmp_path)
        heim = tmp_path / "heim"
        heim.mkdir()
        umg = {"PATH": f"{_schein(tmp_path)}:/usr/bin:/bin", "HOME": str(heim), "PIP_NO_INDEX": "1",
               "VISBOX_BAUSTEINE_TABELLE": str(tabelle), "VISBOX_IFC_ANFORDERUNGEN": str(ifc[0]),
               "PIP_FIND_LINKS": str(ifc[1])}
        p = subprocess.Popen(["bash", str(SKRIPT), "--nur-bausteine", "--python", _python()], env=umg,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, cwd=tmp_path)
        assert quelle.angefragt.wait(30), "das Skript hat nie angefragt"
        time.sleep(0.5)
        p.send_signal(signal.SIGTERM)
        out, err = p.communicate(timeout=30)
        assert p.returncode == 130, (p.returncode, out, err)
        assert "abgebrochen (Signal)" in err
        _kein_rest(heim)
        assert not list((heim / ".local/share/visbox/bausteine/blender").glob("blender-5*/*")), "halber Baustein"
    finally:
        quelle.zu()
    (tmp_path / "zwei").mkdir()
    _q, gut = _quellen(tmp_path / "zwei")
    r = _lauf(tmp_path, "--nur-bausteine", tabelle=gut, ifc=ifc, heim=heim)
    assert r.returncode == 0 and _nur_baustein(r, "blender") == "geholt", (r.stdout[-800:], r.stderr[-800:])


# 3 · Zeichen-Doppelgänger
@pytest.mark.parametrize("name", ["../draussen.hdr", "ｅvil__x_2k.hdr", ".versteckt.hdr", "a/b.hdr", "a b.hdr", "x..y.hdr"],
                         ids=["Hochpfad", "Vollbreite", "Punkt-vorn", "Schraegstrich", "Leerzeichen", "Doppelpunkt"])
def test_gp3a_ein_dateiname_mit_pfad_oder_doppelgaenger_wird_abgewiesen(tmp_path, name):
    def f(z):
        if z[0] == "F" and z[1] == "himmel" and z[2].startswith("morgen"):
            z[2] = name
        return z
    r = _lauf(tmp_path, "--nur-bausteine", tabelle=_tabelle_mit(tmp_path, f), ifc=_ifc(tmp_path))
    assert r.returncode == 3 and _nur_baustein(r, "himmel") == "abgebrochen", (r.stdout[-600:], r.stderr[-600:])
    assert "nicht erlaubt" in r.stderr
    assert not (tmp_path / "heim" / "draussen.hdr").exists() and not (tmp_path / "draussen.hdr").exists()
    assert not list((tmp_path / "heim").rglob("draussen*"))


def test_gp3b_ein_heim_mit_leerzeichen_und_umlaut_geht(tmp_path):
    heim = tmp_path / "Büro Heim ä"
    _q, tabelle = _quellen(tmp_path)
    r = _lauf(tmp_path, "--nur-bausteine", tabelle=tabelle, ifc=_ifc(tmp_path), heim=heim)
    assert r.returncode == 0, (r.stdout[-600:], r.stderr[-600:])
    assert os.access(_bausteine_ordner(heim) / "blender" / "blender-5.2.2-linux-x64" / "blender", os.X_OK)


# 4 · Zeitgrenzen
def test_gp4_eine_stumme_quelle_haelt_den_lauf_nicht_ewig_auf(tmp_path):
    quelle = _Quelle("stumm")
    try:
        tabelle = _blender_von(tmp_path, quelle.adresse)
        t0 = time.monotonic()
        r = _lauf(tmp_path, "--nur-bausteine", tabelle=tabelle, ifc=_ifc(tmp_path), env={"VISBOX_ABRUF_FRIST": "2"})
        dauer = time.monotonic() - t0
    finally:
        quelle.zu()
    assert r.returncode == 3 and _nur_baustein(r, "blender") == "abgebrochen", (r.stdout[-600:], r.stderr[-600:])
    assert "antwortet nicht innerhalb von 2 s" in r.stderr and dauer < 90
    assert _nur_baustein(r, "himmel") == "geholt"
    _kein_rest(tmp_path / "heim")


# 5 · Form-Löcher
def test_gp5a_ein_blender_archiv_ohne_binary_ist_nicht_geholt(tmp_path):
    puffer = io.BytesIO()
    with tarfile.open(fileobj=puffer, mode="w:xz") as t:
        info = tarfile.TarInfo("blender-5.2.2-linux-x64/LIESMICH")
        info.size = 3
        t.addfile(info, io.BytesIO(b"abc"))
    daten = puffer.getvalue()
    quelle = tmp_path / "leer.tar.xz"
    quelle.write_bytes(daten)

    def f(z):
        if z[0] == "F" and z[1] == "blender":
            z[3], z[4] = quelle.as_uri(), _sha(daten)
        return z
    r = _lauf(tmp_path, "--nur-bausteine", tabelle=_tabelle_mit(tmp_path, f), ifc=_ifc(tmp_path))
    assert r.returncode == 3 and _nur_baustein(r, "blender") == "abgebrochen", (r.stdout[-600:], r.stderr[-600:])
    assert "fehlt blender-5.2.2-linux-x64/blender" in r.stderr
    assert not (_bausteine_ordner(tmp_path / "heim") / "blender" / "blender-5.2.2-linux-x64").exists()
    _kein_rest(tmp_path / "heim")


def test_gp5b_ein_zip_ohne_farbkarte_ist_keine_textur(tmp_path):
    puffer = io.BytesIO()
    with zipfile.ZipFile(puffer, "w") as z:
        z.writestr("Wood096_1K-JPG_Roughness.jpg", b"nur rauheit")
    daten = puffer.getvalue()
    quelle = tmp_path / "ohne-farbe.zip"
    quelle.write_bytes(daten)

    def f(z):
        if z[0] == "F" and z[1] == "material" and z[2].startswith("Wood096"):
            z[3], z[4] = quelle.as_uri(), _sha(daten)
        return z
    r = _lauf(tmp_path, "--nur-bausteine", tabelle=_tabelle_mit(tmp_path, f), ifc=_ifc(tmp_path))
    assert r.returncode == 3 and _nur_baustein(r, "material") == "abgebrochen"
    assert "Farbkarte" in r.stderr


def test_gp5c_ein_ifc_rad_in_der_falschen_fassung_ist_nicht_geholt(tmp_path):
    """Das Rad trägt 0.8.4, die Liste verlangt 0.8.5: pip findet nichts, der Baustein bricht ab."""
    _rad(tmp_path / "raeder", "ifcopenshell", "0.8.4", "version = '0.8.4'\n")
    anf = tmp_path / "anf.txt"
    anf.write_text("ifcopenshell==0.8.5 \\\n    --hash=sha256:" + "0" * 64 + "\n", encoding="utf-8")
    _q, tabelle = _quellen(tmp_path)
    r = _lauf(tmp_path, "--nur-bausteine", tabelle=tabelle, ifc=(anf, tmp_path / "raeder"))
    assert r.returncode == 3 and _nur_baustein(r, "ifc") == "abgebrochen", (r.stdout[-600:], r.stderr[-600:])
    assert _nur_baustein(r, "blender") == "geholt"


def test_gp5d_liegt_eine_datei_dort_wo_ein_ordner_hin_soll_gibt_es_einen_satz(tmp_path):
    heim = tmp_path / "heim"
    ordner = _bausteine_ordner(heim)
    ordner.mkdir(parents=True)
    (ordner / "himmel").write_text("ich bin eine Datei, kein Ordner\n")
    _q, tabelle = _quellen(tmp_path)
    r = _lauf(tmp_path, "--nur-bausteine", tabelle=tabelle, ifc=_ifc(tmp_path))
    assert r.returncode == 3 and _nur_baustein(r, "himmel") == "abgebrochen", (r.stdout[-600:], r.stderr[-600:])
    assert "Traceback" not in r.stderr
    assert (ordner / "himmel").read_text().startswith("ich bin eine Datei"), "die fremde Datei blieb unberührt"


# 6 · Last
def test_gp6a_wenig_platz_wird_vor_dem_abruf_gemeldet(tmp_path):
    schein = _schein(tmp_path, df="#!/bin/sh\nprintf 'Filesystem 1024-blocks Used Available Capacity Mounted on\\nx 1000 900 100 90%% /\\n'\n")
    r = _lauf(tmp_path, "--nur-bausteine", tabelle=_quellen(tmp_path)[1], ifc=_ifc(tmp_path), schein=schein)
    assert r.returncode == 2 and "weniger als 2 GB frei" in r.stderr and "Nächster Schritt" in r.stderr, (r.stdout, r.stderr)
    assert not list(_bausteine_ordner(tmp_path / "heim").rglob("*")) if _bausteine_ordner(tmp_path / "heim").exists() else True


def test_gp6b_eine_riesige_karte_im_zip_wird_nicht_entpackt(tmp_path):
    puffer = io.BytesIO()
    with zipfile.ZipFile(puffer, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("Wood096_1K-JPG_Color.jpg", b"\0" * (201 * 1024 * 1024))
    daten = puffer.getvalue()
    assert len(daten) < 5 * 1024 * 1024
    quelle = tmp_path / "bombe.zip"
    quelle.write_bytes(daten)

    def f(z):
        if z[0] == "F" and z[1] == "material" and z[2].startswith("Wood096"):
            z[3], z[4] = quelle.as_uri(), _sha(daten)
        return z
    r = _lauf(tmp_path, "--nur-bausteine", tabelle=_tabelle_mit(tmp_path, f), ifc=_ifc(tmp_path))
    assert r.returncode == 3 and _nur_baustein(r, "material") == "abgebrochen", (r.stdout[-600:], r.stderr[-600:])
    assert "200 MB" in r.stderr
    assert not list((_bausteine_ordner(tmp_path / "heim") / "material").glob("fichte__*"))


# 7 · Rechte als nobody
def test_gp7_als_nobody_ohne_schreibrecht_im_heim_gibt_es_den_satz_und_nichts_wird_angelegt():
    import tempfile
    if os.geteuid() != 0 or not shutil.which("setpriv"):
        pytest.skip("braucht root und setpriv, um als nobody zu laufen")
    wurzel = Path(tempfile.mkdtemp(dir="/tmp", prefix="a1206-nobody-"))
    try:
        wurzel.chmod(0o755)
        heim = wurzel / "heim"
        heim.mkdir()
        heim.chmod(0o555)
        (wurzel / "schein").mkdir()
        (wurzel / "schein" / "id").write_text("#!/bin/sh\necho 1000\n")
        (wurzel / "schein" / "id").chmod(0o755)
        py = _python()
        r = subprocess.run(["setpriv", "--reuid=65534", "--regid=65534", "--clear-groups", "bash", str(SKRIPT),
                            "--nur-bausteine", "--python", py],
                           capture_output=True, text=True, timeout=60, cwd="/",
                           env={"PATH": f"{wurzel}/schein:/usr/bin:/bin", "HOME": str(heim)})
        assert r.returncode == 2 and "kann nicht geschrieben werden" in r.stderr and "Nächster Schritt" in r.stderr, (r.stdout, r.stderr)
        assert not list(heim.iterdir()), "es wurde etwas angelegt"
    finally:
        subprocess.run(["chmod", "-R", "u+w", str(wurzel)])
        shutil.rmtree(wurzel, ignore_errors=True)
