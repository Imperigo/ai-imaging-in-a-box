"""A1805 trifft A1803: Die Vergleichstafel bestellt den Bauteilpass, und ihre Messung bekommt ein Urteil."""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

import pytest

from aiimaging import seams

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "werkzeuge" / "vergleich"))

import grundlage                                           # noqa: E402
import haeuser                                             # noqa: E402
import messen                                              # noqa: E402


def _blender_fehlt() -> bool:
    try:
        return not Path(seams.finde_blender()).exists()
    except seams.SeamError:
        return True


def test_die_grundlage_bestellt_linien_und_bauteile_in_einem_lauf(tmp_path, monkeypatch):
    befehle = []

    def blender(cmd, frist):
        befehle.append(cmd)
        raise seams.SeamError("nur der Befehl zählt")
    monkeypatch.setattr(seams, "_default_starte", blender)
    monkeypatch.setattr(seams, "finde_blender", lambda *a, **k: "blender")
    haus = haeuser.HAEUSER["vordach"]
    (tmp_path / "haus.glb").write_bytes(haeuser.vordach())
    with pytest.raises(Exception):
        grundlage.rechne(tmp_path / "g", tmp_path / "haus.glb", haus["kamera"], "a house", stimmung=None)
    assert befehle and all(b.count("--bauteile") == 1 and b.count("--linien") == 1 for b in befehle
                           if str(seams.BLENDER_RUNNER) in b)


@pytest.mark.skipif(_blender_fehlt(), reason="Blender nicht vorhanden")
def test_die_messung_der_tafel_urteilt_ueber_bauteile(tmp_path):
    haus = haeuser.HAEUSER["vordach"]
    (tmp_path / "haus.glb").write_bytes(haeuser.vordach())
    g = grundlage.rechne(tmp_path / "g", tmp_path / "haus.glb", haus["kamera"], "a house", stimmung=None, samples=8)
    bericht = grundlage.absolut(g["bericht"], str(tmp_path / "g"))
    bild = tmp_path / "ki.png"
    shutil.copyfile(bericht["beauty_png"], bild)
    e = messen.bauteile(bild, bericht, None)
    assert e["gemessen"] is True, e["grund"]
    assert [b for b in e["bauteile"] if b["befund"] in ("fehlt", "veraendert")] == [] and e["erfunden"] == []
    assert "Vordach" in {b["art"] for b in e["bauteile"] if b["befund"] == "gefunden"}
