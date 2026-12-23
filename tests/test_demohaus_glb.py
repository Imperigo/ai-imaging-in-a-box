"""Das «Haus am Hang» muss sich bytegleich neu erzeugen lassen.

Der Lauf `auf-20261024-347` wird in der Vertiefungsarbeit gezeigt. Wer ihn wiederholen will,
braucht dasselbe Modell. Die Prüfsumme gehört zu der GLB, mit der jener Lauf gerechnet wurde.
Schlägt die Probe an, erzeugt das Skript ein anderes Haus, und die Messwerte gelten nicht mehr.
"""
from __future__ import annotations

import hashlib
import subprocess
import sys
from pathlib import Path

WERKZEUG = Path(__file__).resolve().parents[1] / "tools" / "demohaus_glb.py"
SHA256_DES_LAUFS = "25578916175eb2015cf30220607029b5c9bc99749a7fa71b26e62dea00243012"


def test_haus_am_hang_ist_bytegleich_zum_gemessenen_lauf(tmp_path):
    ziel = tmp_path / "haus-am-hang.glb"
    subprocess.run([sys.executable, str(WERKZEUG), str(ziel)], check=True, capture_output=True)
    assert hashlib.sha256(ziel.read_bytes()).hexdigest() == SHA256_DES_LAUFS
