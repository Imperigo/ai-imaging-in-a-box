#!/usr/bin/env python3
"""Welche Probendateien fährt Teil ``<teil>`` von ``<von>``? Eine Datei je Zeile.

    python tools/proben_teil.py 2 4

Die Prüfstrecke (``.github/workflows/pruefung.yml``) fährt die Sammlung in vier gleichzeitigen
Teilen. Es gibt keine Liste der Probendateien: Gesammelt wird, was unter ``tests/`` nach den
Vorgabemustern von pytest heisst. Fest sind nur die Gewichte der wenigen langen Dateien; jede
andere, auch eine neue, zählt gleich viel wie der Rest.
"""
from __future__ import annotations

import os
import sys
from fnmatch import fnmatch
from pathlib import Path

WURZEL = Path(__file__).resolve().parents[1]

#: Gemessene Sekunden je Datei (A1300, voller Lauf an d12e794a, Cloud mit 4 Kernen).
#: Nur die langen. Ein veralteter Eintrag verschiebt die Last, lässt aber nichts aus.
GEWICHTE: dict[str, int] = {
    "tests/test_fenster_bauteile_runde2_a0291.py": 156,
    "tests/test_fenster_vorsichtig_a0291.py": 145,
    "tests/test_assistent_server.py": 132,
    "tests/test_a1239_abbruch_fest.py": 110,
    "tests/test_a1249_abbruch_sofort.py": 102,
    "tests/test_freie_sicht_schwellen.py": 90,
    "tests/test_freie_sicht.py": 80,
    "tests/test_a1229_shell_adresse.py": 67,
    "tests/test_a1288_herkunft.py": 51,
    "tests/test_a1231_jede_messung.py": 44,
    "tests/test_a1180_beenden.py": 36,
    "tests/test_fenster_bauteile_a0291.py": 34,
    "tests/test_auftraege.py": 33,
    "tests/test_fluegel_gruppierung.py": 28,
    "tests/test_a1229_bausteine_erlaubnis.py": 28,
    "tests/test_fenster_g1_g2_a0291.py": 28,
    "tests/test_a1284_lot_browser.py": 26,
    "tests/test_a1177_ein_befehl.py": 25,
    "tests/test_a1206_bausteine.py": 24,
    "tests/test_a1178_linux_paket.py": 24,
    "tests/test_a1231_glbbox_waechter.py": 24,
    "tests/test_a1195_gescheitert.py": 20,
    "tests/test_a0849_standpunkt_anleitung.py": 19,
    "tests/test_skizze_format_368.py": 18,
    "tests/test_a1203_selbsttest.py": 16,
    "tests/test_readme.py": 15,
    "tests/test_schalterprobe.py": 15,
    "tests/test_a1236_skript_fassung.py": 14,
    "tests/test_grundriss_schnell.py": 12,
}

#: Gemessene mittlere Sekunden aller übrigen Dateien.
UEBRIGE = 1


def _weiterwerfen(fehler: OSError) -> None:
    raise fehler


def probendateien(wurzel: Path = WURZEL) -> list[str]:
    """Alle Probendateien unter ``tests/``, in der Reihenfolge, in der pytest sie sammelt.

    Verborgene Ordner lässt pytest aus, also auch hier. Ein unlesbarer Ordner bricht ab,
    statt still ohne seine Dateien weiterzurechnen.
    """
    funde = []
    for ordner, unter, namen in os.walk(wurzel / "tests", onerror=_weiterwerfen):
        unter[:] = [u for u in unter if not u.startswith(".") and u != "__pycache__"]
        funde += [
            (Path(ordner) / n).relative_to(wurzel)
            for n in namen
            if fnmatch(n, "test_*.py") or fnmatch(n, "*_test.py")
        ]
    return [p.as_posix() for p in sorted(funde, key=lambda p: p.parts)]


def teile(von: int, wurzel: Path = WURZEL) -> list[list[str]]:
    """Die Aufteilung: Schwerste Datei zuerst, jeweils in den bisher leichtesten Teil."""
    dateien = probendateien(wurzel)
    faecher: list[set[str]] = [set() for _ in range(von)]
    last = [0] * von
    for datei in sorted(dateien, key=lambda d: (-GEWICHTE.get(d, UEBRIGE), d)):
        nr = min(range(von), key=lambda i: (last[i], i))
        faecher[nr].add(datei)
        last[nr] += GEWICHTE.get(datei, UEBRIGE)
    return [[d for d in dateien if d in fach] for fach in faecher]


def main(argumente: list[str]) -> int:
    try:
        teil, von = (int(a) for a in argumente)
    except ValueError:
        teil = von = 0
    if not 1 <= teil <= von:
        print("Aufruf: proben_teil.py <teil> <von>, mit 1 <= teil <= von", file=sys.stderr)
        return 2
    dateien = teile(von)[teil - 1]
    if not dateien:
        # Eine leere Liste hiesse für pytest «alles»; das darf nie stillschweigend geschehen.
        print(f"Teil {teil} von {von} hätte keine Probendatei", file=sys.stderr)
        return 1
    print("\n".join(dateien))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
