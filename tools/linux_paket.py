"""Baut das Linux-Paket von Visbox: eine Datei für eine GitHub-Freigabe (A1178).

    python3 tools/linux_paket.py                  # nach dist/
    python3 tools/linux_paket.py --ausgabe <ordner>
    python3 tools/linux_paket.py --freigabe       # Bau für eine Freigabe: genau setuptools 78.1.1

Ergebnis: ``visbox-<fassung>-linux-x86_64.tar.gz`` und ``SHA256SUMS`` daneben. Im Archiv liegt
ein Ordner gleichen Namens mit genau fünf Dateien:

* ``visbox-<fassung>-py3-none-any.whl``: das Paket ``aiimaging`` und unter
  ``aiimaging/_beilage/`` die Fläche (``oberflaeche/``), der Abholer (``tools/abholen.py``)
  und der Bau der Knotenansicht (``kosmovis/apps/visbox-knoten/dist/``), im selben Baum wie
  im Repo. So tragen die relativen Pfade in ``server.py`` und ``abholen.py`` ohne Änderung,
  und ``visbox`` (A1177) findet beide neben dem Paket. Die Beilage wird nur in einen
  Zwischenordner kopiert, nie ins Repo.
* ``install-linux.sh``, ``anforderungen-linux.txt``, ``LIESMICH-LINUX.txt`` und der geprüfte
  Lizenzhinweis ``HINWEIS-LIZENZEN.txt`` (A1183, seit A1184 im Archiv) aus ``packaging/linux/``.

Gleicher Kopf, gleiche Bytes: Zeitstempel kommen aus ``SOURCE_DATE_EPOCH`` (sonst aus der Zeit
des letzten Commits), Eigentümer und Rechte im Archiv sind fest. Ohne Netz: das Wheel wird ohne
Build-Isolation mit dem setuptools des aufrufenden Pythons gebaut. Dessen Fassung geht in die
Bytes des Wheels ein. Der gewöhnliche Bau (Proben, Repo-Prüfung) nimmt die vorhandene Fassung und
nennt sie in der Ausgabe; nur der Bau für eine Freigabe (``--freigabe``) verlangt genau
``SETUPTOOLS`` und endet sonst mit Satz und Ausgang 2 (A1181: die Festlegung macht die Datei
der Freigabe reproduzierbar, sie soll nicht die Proben in fremden Umgebungen rot machen).
Die Dateirechte der Kopie sind fest (644, ausführbare Dateien und Ordner 755) und der Bau läuft
unter umask 022: ein Klon unter umask 002 ergibt dasselbe Wheel wie einer unter 022 (Runde 2).

Vor dem Schreiben wird geprüft: keine Modellgewichte, kein Benutzer- oder Plattenpfad in einer
Datei des Pakets, Archiv unter 50 MB. Sonst Ausgang 1 mit Satz und kein Archiv.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import tomllib
import zipfile
from pathlib import Path

WURZEL = Path(__file__).resolve().parents[1]
LINUX = WURZEL / "packaging" / "linux"
BEIGABEN = ("install-linux.sh", "anforderungen-linux.txt", "LIESMICH-LINUX.txt", "HINWEIS-LIZENZEN.txt")
#: Was als Beilage ins Wheel geht, relativ zum Repo (Quelle) und zu ``_beilage/`` (Ziel).
BEILAGE = ("oberflaeche/server.py", "oberflaeche/seite.html", "oberflaeche/rundruf.py",
           "tools/abholen.py", "kosmovis/apps/visbox-knoten/dist")
#: Was den Inhalt des Pakets bestimmt (für die Zeit, siehe :func:`zeitpunkt`).
INHALT_PFADE = ("src", "pyproject.toml", "README.md", "LICENSE", "NOTICE", "packaging/linux",
                "tools/linux_paket.py", *BEILAGE)
GEWICHTE = (".safetensors", ".bin", ".ckpt", ".pt", ".gguf")
#: ``/home/<x>`` und ``/Users/<x>``; erlaubt sind nur die Platzhalter, die der Code in Beispielen nennt.
BENUTZERPFAD = re.compile(rb"(?:/home|/Users|[A-Za-z]:[/\\\\]Users)[/\\\\]([A-Za-z0-9._-]+)")
PLATZHALTER = {b"nutzer", b"benutzer", b"user", b"vorname-nachname", b"name", b"runner"}
#: Plattenpfade sind kein Abbruchgrund, werden aber genannt (Befund an die Steuerung).
PLATTENPFAD = re.compile(rb"/mnt/[A-Za-z0-9._-]+")
GRENZE_BYTE = 50 * 1024 * 1024
#: Die setuptools-Fassung, mit der das Wheel gebaut wird; eine andere ergibt andere Bytes.
SETUPTOOLS = "78.1.1"
#: Kontonamen, die keine Person nennen: als Name des Bauenden kein Fund (Bau als root im Container).
ALLGEMEINE_KONTEN = {"root", "runner", "user", "nobody", "builder"}


class PaketFehler(Exception):
    pass


def fassung() -> str:
    return tomllib.loads((WURZEL / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]


def zeitpunkt() -> int:
    if os.environ.get("SOURCE_DATE_EPOCH", "").isdigit():
        return int(os.environ["SOURCE_DATE_EPOCH"])
    try:
        # Die Zeit des letzten Commits, der den Inhalt des Pakets ändert: ein Commit, der nur
        # Proben oder Unterlagen anfasst, ändert die Bytes des Pakets dann nicht.
        r = subprocess.run(["git", "-C", str(WURZEL), "log", "-1", "--format=%ct", "--", *INHALT_PFADE],
                           capture_output=True, text=True, timeout=30)
        if r.returncode == 0 and r.stdout.strip().isdigit():
            return int(r.stdout.strip())
    except OSError:
        pass
    return 315532800  # 01.01.1980, die früheste Zeit, die ein Zip kennt


def _setuptools_fassung() -> str:
    r = subprocess.run([sys.executable, "-c", "import setuptools; print(setuptools.__version__)"],
                       capture_output=True, text=True, timeout=60)
    return r.stdout.strip() if r.returncode == 0 else ""


class FreigabeFehler(PaketFehler):
    """Der Bau für eine Freigabe läuft nicht mit der festgelegten setuptools-Fassung (Ausgang 2)."""


def pruefe_bauumgebung(freigabe: bool = True) -> str:
    """Gibt die gefundene setuptools-Fassung zurück.

    ``freigabe=True`` (Bau für eine Freigabe, und die Vorgabe dieser Funktion): nur genau
    ``SETUPTOOLS``, sonst :class:`FreigabeFehler`. ``freigabe=False`` (gewöhnlicher Bau): jede
    vorhandene Fassung; fehlt setuptools ganz, :class:`PaketFehler`, denn ohne es baut nichts.
    """
    gefunden = _setuptools_fassung()
    if not gefunden and not freigabe:
        raise PaketFehler(
            "setuptools fehlt im aufrufenden Python; ohne es lässt sich das Wheel nicht bauen (ohne Netz, "
            "ohne Build-Isolation). Nächster Schritt: «python3 -m pip install setuptools» in der "
            "Umgebung, mit deren Python das Werkzeug läuft.")
    if freigabe and gefunden != SETUPTOOLS:
        raise FreigabeFehler(
            f"setuptools {gefunden or '(fehlt)'} im aufrufenden Python, festgelegt ist setuptools {SETUPTOOLS}; "
            "eine andere Fassung ergibt ein Wheel mit anderen Bytes. Nächster Schritt: in einer eigenen "
            f"Umgebung «python3 -m pip install setuptools=={SETUPTOOLS}» und das Werkzeug mit deren "
            "Python aufrufen. Für einen gewöhnlichen Bau ohne Freigabe genügt der Aufruf ohne --freigabe.")
    return gefunden


def pruefe_beigaben() -> None:
    """Jede Beigabe liegt lesbar in ``packaging/linux/``; sonst :class:`PaketFehler` mit Satz (A1184).

    Vor dem Bau des Wheels: fehlt etwa der Lizenzhinweis, endet das Werkzeug mit Ausgang 1 und
    schreibt nichts, statt nach dem Bau mit einem Traceback abzubrechen.
    """
    fehlt = []
    for b in BEIGABEN:
        try:
            (LINUX / b).read_bytes()
        except OSError as e:
            fehlt.append(f"{b} ({e.strerror or type(e).__name__})")
    if fehlt:
        raise PaketFehler("Beigabe fehlt oder ist nicht lesbar in packaging/linux/: " + ", ".join(fehlt)
                          + ". Ohne sie wird kein Archiv geschrieben; nächster Schritt: den Stand des "
                          "Repos prüfen.")


def _rechte_festlegen(wurzel: Path) -> None:
    """644 für Dateien, 755 für Ordner und ausführbare Dateien: unabhängig von umask und Checkout."""
    for pfad in [wurzel, *wurzel.rglob("*")]:
        if pfad.is_symlink():
            continue
        if pfad.is_dir() or pfad.stat().st_mode & 0o100:
            pfad.chmod(0o755)
        else:
            pfad.chmod(0o644)


def _quelle_vorbereiten(ziel: Path, zeit: int) -> None:
    """Kopie von pyproject, README, LICENSE, NOTICE, src/ und Beilage in einen Zwischenordner."""
    ohne = shutil.ignore_patterns("__pycache__", "*.pyc", "*.egg-info")
    shutil.copytree(WURZEL / "src", ziel / "src", ignore=ohne)
    for datei in ("pyproject.toml", "README.md", "LICENSE", "NOTICE"):
        if (WURZEL / datei).exists():
            shutil.copy2(WURZEL / datei, ziel / datei)
    beilage = ziel / "src" / "aiimaging" / "_beilage"
    for teil in BEILAGE:
        quelle = WURZEL / teil
        if not quelle.exists():
            raise PaketFehler(f"Beilage fehlt im Repo: {teil}. Ohne sie startet die Fläche aus dem "
                              f"Wheel nicht; nächster Schritt: den Stand des Repos prüfen.")
        if quelle.is_dir():
            shutil.copytree(quelle, beilage / teil, ignore=ohne)
        else:
            (beilage / teil).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(quelle, beilage / teil)
    _rechte_festlegen(ziel)
    for pfad in sorted(ziel.rglob("*")):
        os.utime(pfad, (zeit, zeit), follow_symlinks=False)


def baue_wheel(arbeit: Path, zeit: int) -> Path:
    quelle = arbeit / "quelle"
    _quelle_vorbereiten(quelle, zeit)
    aus = arbeit / "wheel"
    env = dict(os.environ, SOURCE_DATE_EPOCH=str(zeit), PYTHONDONTWRITEBYTECODE="1")
    r = subprocess.run([sys.executable, "-m", "pip", "wheel", "--no-deps", "--no-build-isolation",
                        "--no-index", "--disable-pip-version-check", "--quiet", "-w", str(aus), str(quelle)],
                       capture_output=True, text=True, env=env, cwd=arbeit, timeout=600,
                       preexec_fn=lambda: os.umask(0o022))
    if r.returncode != 0:
        raise PaketFehler("Das Wheel liess sich nicht bauen (gebraucht: pip und setuptools im aufrufenden "
                          "Python, ohne Netz).\n" + r.stderr[-1500:])
    gefunden = sorted(aus.glob("visbox-*-py3-none-any.whl"))
    if len(gefunden) != 1:
        raise PaketFehler(f"Erwartet genau ein Wheel, gefunden: {[p.name for p in gefunden]}")
    whl = gefunden[0]
    namen = zipfile.ZipFile(whl).namelist()
    if "aiimaging/_beilage/oberflaeche/server.py" not in namen or "aiimaging/_beilage/tools/abholen.py" not in namen:
        raise PaketFehler("Im Wheel fehlt die Beilage (Fläche oder Abholer). Nächster Schritt: "
                          "[tool.setuptools.package-data] in pyproject.toml prüfen.")
    return whl


def benutzerpfade(daten: bytes) -> list[bytes]:
    """Echte Benutzerpfade in ``daten``: ``/home/<x>`` ohne Platzhalter, dazu Heim und Name des Bauenden.

    Das Heim des Bauenden zählt nur als Pfadteil, also mit einem Namen darunter (``/root/x``,
    nicht das blosse ``"/root"`` im Quelltext, Runde 2); allgemeine Kontonamen wie ``root`` nennen
    keine Person und zählen als Name nicht.
    """
    treffer = [m.group(0) for m in BENUTZERPFAD.finditer(daten) if m.group(1).lower() not in PLATZHALTER]
    heim = os.path.expanduser("~").rstrip("/").encode()
    if len(heim) > 1 and re.search(rb"(?<![A-Za-z0-9._-])" + re.escape(heim) + rb"/[A-Za-z0-9._-]", daten):
        treffer.append(heim)
    name = os.environ.get("USER", "")
    if len(name) >= 3 and name.lower() not in ALLGEMEINE_KONTEN and re.search(
            rb"(?<![A-Za-z0-9])" + re.escape(name.encode()) + rb"(?![A-Za-z0-9])", daten):
        treffer.append(b"<Benutzername>")
    return treffer


def _pruefe_inhalt(name: str, daten: bytes, funde: list[str], hinweise: list[str]) -> None:
    if name.lower().endswith(GEWICHTE):
        funde.append(f"Modellgewicht: {name}")
    if benutzerpfade(daten):
        funde.append(f"Benutzerpfad in: {name}")
    if PLATTENPFAD.search(daten):
        hinweise.append(name)


def pruefe(whl: Path) -> None:
    funde: list[str] = []
    hinweise: list[str] = []
    z = zipfile.ZipFile(whl)
    for n in z.namelist():
        _pruefe_inhalt(n, z.read(n), funde, hinweise)
    for b in BEIGABEN:
        _pruefe_inhalt(b, (LINUX / b).read_bytes(), funde, hinweise)
    if hinweise:
        print("Hinweis: Plattenpfad (/mnt/…) im Code, kein Abbruch: " + ", ".join(hinweise), file=sys.stderr)
    if funde:
        raise PaketFehler("Das Paket wird nicht geschrieben:\n  " + "\n  ".join(funde))


def _tarinfo(name: str, groesse: int, modus: int, zeit: int, ordner: bool = False) -> tarfile.TarInfo:
    ti = tarfile.TarInfo(name)
    ti.size = 0 if ordner else groesse
    ti.mode = modus
    ti.mtime = zeit
    ti.uid = ti.gid = 0
    ti.uname = ti.gname = ""
    ti.type = tarfile.DIRTYPE if ordner else tarfile.REGTYPE
    return ti


def schreibe_archiv(whl: Path, ausgabe: Path, zeit: int) -> Path:
    stamm = f"visbox-{fassung()}-linux-x86_64"
    teile = [(whl.name, whl.read_bytes(), 0o644)]
    for b in BEIGABEN:
        teile.append((b, (LINUX / b).read_bytes(), 0o755 if b.endswith(".sh") else 0o644))
    roh = io.BytesIO()
    with tarfile.open(fileobj=roh, mode="w", format=tarfile.PAX_FORMAT) as t:
        t.addfile(_tarinfo(stamm, 0, 0o755, zeit, ordner=True))
        for name, daten, modus in sorted(teile):
            t.addfile(_tarinfo(f"{stamm}/{name}", len(daten), modus, zeit), io.BytesIO(daten))
    gepackt = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=gepackt, mtime=zeit, compresslevel=9) as g:
        g.write(roh.getvalue())
    daten = gepackt.getvalue()
    if len(daten) >= GRENZE_BYTE:
        raise PaketFehler(f"Das Archiv ist {len(daten) / 1e6:.1f} MB gross, erlaubt sind unter 50 MB.")
    ausgabe.mkdir(parents=True, exist_ok=True)
    archiv = ausgabe / f"{stamm}.tar.gz"
    archiv.write_bytes(daten)
    (ausgabe / "SHA256SUMS").write_text(f"{hashlib.sha256(daten).hexdigest()}  {archiv.name}\n",
                                        encoding="utf-8")
    return archiv


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Baut das Linux-Paket von Visbox (tar.gz mit Wheel und Skript).")
    p.add_argument("--ausgabe", default=str(WURZEL / "dist"), help="Zielordner (Vorgabe: dist/)")
    p.add_argument("--freigabe", action="store_true",
                   help=f"Bau für eine Freigabe: verlangt genau setuptools {SETUPTOOLS} (sonst Ausgang 2)")
    a = p.parse_args(argv)
    zeit = zeitpunkt()
    try:
        pruefe_beigaben()
        st = pruefe_bauumgebung(freigabe=a.freigabe)
        print(f"Bau mit setuptools {st}" + (" (festgelegt für die Freigabe)" if a.freigabe else
              f" (gewöhnlicher Bau; für eine Freigabe --freigabe, verlangt setuptools {SETUPTOOLS})"))
        with tempfile.TemporaryDirectory(prefix="visbox-linux-") as tmp:
            whl = baue_wheel(Path(tmp), zeit)
            pruefe(whl)
            archiv = schreibe_archiv(whl, Path(a.ausgabe), zeit)
            wheel_summe = hashlib.sha256(whl.read_bytes()).hexdigest()
    except FreigabeFehler as e:
        print(f"linux_paket: {e}", file=sys.stderr)
        return 2
    except PaketFehler as e:
        print(f"linux_paket: {e}", file=sys.stderr)
        return 1
    print(f"{archiv.name}  {archiv.stat().st_size / 1e6:.2f} MB")
    print(f"Wheel sha256 {wheel_summe}")
    print(f"SHA256SUMS   {(archiv.parent / 'SHA256SUMS').read_text().split()[0]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
