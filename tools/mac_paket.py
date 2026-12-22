"""Baut das Mac-Vorabpaket von Visbox: Rad, Blatt, Lizenzhinweis und Prüfsummen (A1356).

    python3 tools/mac_paket.py                    # nach dist/
    python3 tools/mac_paket.py --ausgabe <ordner>
    python3 tools/mac_paket.py --freigabe         # genau die setuptools-Fassung der Freigabe

Ergebnis: ``visbox-<fassung>-macos-arm64-vorab.tar.gz`` mit einem Ordner gleichen Namens. Das Rad
ist dasselbe wie im Linux-Paket und kommt aus :mod:`linux_paket`; dessen Regeln gelten auch hier
(gleicher Kopf und gleiche Bauumgebung, gleiche Bytes; keine Gewichte, keine Benutzerpfade; ohne
Netz). ``SHA256SUMS`` liegt **im** Archiv: Daneben überschriebe es in ``dist/`` das des
Linux-Pakets. Die Summe des Archivs selbst steht in der Ausgabe.

Kein Installationsskript, keine Rechen-Umgebung: Am Mac zeigt Visbox nur die Fläche. Ob sie dort
startet, prüft ``.github/workflows/mac.yml``.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import linux_paket as lp  # noqa: E402

MAC = lp.WURZEL / "packaging" / "mac"
BEIGABEN = ("LIESMICH-MAC.txt", "HINWEIS-LIZENZEN.txt")


def lies_beigaben() -> dict[str, bytes]:
    teile = {}
    for b in BEIGABEN:
        try:
            teile[b] = (MAC / b).read_bytes()
        except OSError as e:
            raise lp.PaketFehler(f"Beigabe fehlt oder ist nicht lesbar in packaging/mac/: {b} "
                                 f"({e.strerror or type(e).__name__}). Ohne sie wird kein Archiv "
                                 "geschrieben; nächster Schritt: den Stand des Repos prüfen.") from e
    return teile


def pruefe(whl: Path, beigaben: dict[str, bytes]) -> None:
    """Dieselbe Regel wie beim Linux-Paket: kein Gewicht, kein Benutzerpfad, in keiner Datei."""
    funde: list[str] = []
    with zipfile.ZipFile(whl) as z:
        for name in z.namelist():
            lp._pruefe_inhalt(name, z.read(name), funde, [])
    for name, daten in beigaben.items():
        lp._pruefe_inhalt(name, daten, funde, [])
    if funde:
        raise lp.PaketFehler("Das Paket wird nicht geschrieben:\n  " + "\n  ".join(funde))


def packe(teile: dict[str, bytes], zeit: int) -> bytes:
    """Das Archiv als Bytes, mit ``SHA256SUMS`` über alle übrigen Dateien."""
    summen = "".join(f"{hashlib.sha256(d).hexdigest()}  {n}\n" for n, d in sorted(teile.items()))
    teile = {**teile, "SHA256SUMS": summen.encode("utf-8")}
    stamm = f"visbox-{lp.fassung()}-macos-arm64-vorab"
    roh = io.BytesIO()
    with tarfile.open(fileobj=roh, mode="w", format=tarfile.PAX_FORMAT) as t:
        t.addfile(lp._tarinfo(stamm, 0, 0o755, zeit, ordner=True))
        for name, daten in sorted(teile.items()):
            t.addfile(lp._tarinfo(f"{stamm}/{name}", len(daten), 0o644, zeit), io.BytesIO(daten))
    gepackt = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=gepackt, mtime=zeit, compresslevel=9) as g:
        g.write(roh.getvalue())
    daten = gepackt.getvalue()
    if len(daten) >= lp.GRENZE_BYTE:
        raise lp.PaketFehler(f"Das Archiv ist {len(daten) / 1e6:.1f} MB gross, erlaubt sind unter 50 MB.")
    return daten


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Baut das Mac-Vorabpaket von Visbox (tar.gz mit Rad und Blatt).")
    p.add_argument("--ausgabe", default=str(lp.WURZEL / "dist"), help="Zielordner (Vorgabe: dist/)")
    p.add_argument("--freigabe", action="store_true",
                   help=f"Bau für eine Freigabe: verlangt genau setuptools {lp.SETUPTOOLS} (sonst Ausgang 2)")
    a = p.parse_args(argv)
    zeit = lp.zeitpunkt()
    try:
        beigaben = lies_beigaben()
        lp.pruefe_bauumgebung(freigabe=a.freigabe)
        with tempfile.TemporaryDirectory(prefix="visbox-mac-") as tmp:
            whl = lp.baue_wheel(Path(tmp), zeit)
            pruefe(whl, beigaben)
            daten = packe({whl.name: whl.read_bytes(), **beigaben}, zeit)
        ausgabe = Path(a.ausgabe)
        ausgabe.mkdir(parents=True, exist_ok=True)
        archiv = ausgabe / f"visbox-{lp.fassung()}-macos-arm64-vorab.tar.gz"
        archiv.write_bytes(daten)
    except lp.FreigabeFehler as e:
        print(f"mac_paket: {e}", file=sys.stderr)
        return 2
    except (lp.PaketFehler, OSError) as e:
        print(f"mac_paket: {e}", file=sys.stderr)
        return 1
    print(f"{archiv.name}  {len(daten) / 1e6:.2f} MB")
    print(f"Archiv sha256 {hashlib.sha256(daten).hexdigest()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
