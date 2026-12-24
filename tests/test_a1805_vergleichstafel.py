"""A1805 trifft A1803: Die Vergleichstafel bestellt den Bauteilpass, und ihre Messung bekommt ein Urteil."""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

import pytest

from aiimaging import bauteilsuche, seams

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "werkzeuge" / "vergleich"))

import grundlage                                           # noqa: E402
import haeuser                                             # noqa: E402
import messen                                              # noqa: E402
import regel                                               # noqa: E402
import tafel                                               # noqa: E402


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


@pytest.mark.parametrize("ungeklaert, befund, stand, sagt", [
    ([], "nicht_messbar", regel.BESTANDEN, "alle messbaren gefunden"),
    (["Fenster_1"], "nicht_messbar", regel.OFFEN, "offen, bitte ansehen: Fenster_1"),
    (["Fenster_1"], "fehlt", regel.DURCHGEFALLEN, "Fenster_1 fehlt")])
def test_ein_unklares_bauteil_heisst_auf_der_tafel_offen(ungeklaert, befund, stand, sagt):
    zelle = {"weg": "E", "haus": "h", "seed": 0, "status": "ok", "ki_urteil": None}
    zelle["messung"] = {"status": "ok", "geometrie": {
        "tiefe": {"bestanden": True, "score": 0.9, "schwelle": 0.65}, "kanten": {"kanten_iou": 0.4, "schwelle": 0.25},
        "fenster": None, "bauteile": {
            "gemessen": True, "quelle": regel.QUELLE_SUCHE_NAME, "erfunden": [], "ungeklaert": ungeklaert, "bauteile": [
                {"kennung": "Dach", "art": "Dachkante", "befund": "gefunden"},
                {"kennung": "Fenster_1", "art": "Öffnung", "befund": befund}]}}}
    assert regel.bauteile_der_zelle(zelle)["stand"] == stand
    ausgang = regel.urteile([zelle], ("E",))["E"]["ausgang"]
    assert ausgang == {regel.BESTANDEN: regel.AUSGANG_OWNER, regel.OFFEN: regel.AUSGANG_OFFEN,
                       regel.DURCHGEFALLEN: regel.AUSGANG_AUS}[stand]
    html = tafel._geometrie(zelle)
    zeile = html[html.index("<dt>Bauteile</dt>"):].split("</div>")[0]
    assert sagt in zeile and "nicht gemessen" not in zeile
    # Bei jedem Bild, das nicht durchfällt, steht dabei, was die Suche nicht prüft (G-A1805 R4).
    assert (regel.VORBEHALT in html) is (stand != regel.DURCHGEFALLEN)


def test_die_tafel_sagt_oben_was_die_suche_nicht_prueft():
    assert regel.VORBEHALT == bauteilsuche.VORBEHALT and "Eigenschatten" in regel.VORBEHALT
    plan = {"wege_gewaehlt": ["E"], "modell": "echt", "haeuser": {}, "seeds": [0], "fingerabdruck": "0" * 64}
    seite = tafel.baue(plan, {}, [])
    kopf = seite[seite.index("<header>"):seite.index("</header>")]
    assert regel.VORBEHALT in kopf
