"""A1360 «Grundriss auch bei Z oben»: Ein Modell mit Z als Hochachse bekommt denselben Grundriss.

Befund aus A1198: Wer ein Modell aus Rhino lud und «Z ist oben» bestätigte, las statt des
Grundrisses einen Satz und konnte seinen Standpunkt nicht anklicken.

Dieselbe Geometrie liegt zweimal vor, einmal mit Y und einmal mit Z oben; die zweite Fassung baut
A1197 von Hand, nicht mit der Umrechnung des geprüften Moduls. Gefahren in Chromium ohne Kopf gegen
den echten ``server.py``. Welche Fassade im Bild steht, sagt der echte Blender-Durchgang, wo es
Blender gibt. Synthetische Geometrie (Regel 3).
"""
from __future__ import annotations

import json
from collections import Counter

import pytest

from aiimaging import glbbox, seams
from aiimaging.bildlesen import lies_png_farben
from test_a0851_klick_zum_bild import _Flaeche, _Offen, server_modul  # noqa: F401
from test_a1197_z_oben import SZENE_Y_OBEN, _schreibe, _z_oben
from test_a1198_hochachse_vorschlag import _druecke, _gespeichert, _mappe
from test_a1291_varianten import FENSTER, browser  # noqa: F401
from test_a1338_einstellungen import _standpunkt
from test_multipass import ohne_blender

#: Einmal erkennt die Regel das Gelände am Namen, einmal verrät es nur seine Form.
MIT_NAMEN = (("Terrain", *SZENE_Y_OBEN[0][1:]), SZENE_Y_OBEN[1])
OHNE_NAMEN = tuple((f"Koerper {i}", lo, hi) for i, (_, lo, hi) in enumerate(SZENE_Y_OBEN))

#: Haus und Gelände, vor jeder Fassade eine eigene Wand (Y oben: Süden ist +z).
FASSADEN = SZENE_Y_OBEN + (
    ("Suedwand", (0.0, 0.0, 9.0), (12.0, 15.0, 9.2)),
    ("Nordwand", (0.0, 0.0, -0.2), (12.0, 15.0, 0.0)),
    ("Ostwand", (12.0, 0.0, 0.0), (12.2, 15.0, 9.0)),
    ("Westwand", (-0.2, 0.0, 0.0), (0.0, 15.0, 9.0)),
)

_RISS = "JSON.stringify({da: !document.getElementById('rissblock').hidden, bbox: riss.bbox," \
        " grund: document.getElementById('rissgrund').textContent," \
        " text: document.getElementById('risssatz').textContent})"


def _seite(tab) -> dict:
    return json.loads(tab.werte(_RISS))


def _nah(a, b) -> bool:
    return all(x == pytest.approx(y, abs=1e-6) for p, q in zip(a, b, strict=True)
               for x, y in zip(p, q, strict=True))


# ---------------------------------------------------------------------------- Satz 1

@pytest.mark.parametrize("szene,erkannt", [(MIT_NAMEN, "name"), (OHNE_NAMEN, "form"),
                                           (FASSADEN, "form")], ids=["Name", "Form", "Fassaden"])
def test_lage_und_masse_stimmen_mit_der_fassung_mit_y_oben_ueberein(tmp_path, szene, erkannt):
    y = glbbox.grundrissbox(_schreibe(tmp_path / "y.glb", szene), up_axis="Y")
    z = glbbox.grundrissbox(_schreibe(tmp_path / "z.glb", _z_oben(szene)), up_axis="Z")
    assert _nah(y["bbox_bauwerk"], z["bbox_bauwerk"]) and _nah(y["bbox_szene"], z["bbox_szene"])
    if szene is not FASSADEN:
        assert _nah(z["bbox_bauwerk"], [[0, -9, 0], [12, 0, 15]]), "das Haus, nicht das Gelände"
    for feld in ("gelaende_namen", "entschieden_durch", "note"):
        assert y[feld] == z[feld], feld
    assert z["n_gelaende"] == 1 and z["entschieden_durch"] == erkannt
    assert y["schrumpfung"] == pytest.approx(z["schrumpfung"])


def test_mit_y_oben_ist_es_die_bisherige_box(tmp_path):
    pfad = _schreibe(tmp_path / "y.glb", SZENE_Y_OBEN)
    neu, alt = glbbox.grundrissbox(pfad, up_axis="Y"), glbbox.bauwerksbox(pfad, up_axis="Y")
    assert {**neu, "dauer_s": 0} == {**alt, "dauer_s": 0}


@pytest.mark.parametrize("achse", ["X", "", "oben"])
def test_eine_andere_achse_wird_nicht_geraten(tmp_path, achse):
    with pytest.raises(glbbox.GlbError):
        glbbox.grundrissbox(_schreibe(tmp_path / "z.glb", _z_oben(SZENE_Y_OBEN)), up_axis=achse)


# ------------------------------------------------------------------------ Satz 1 bis 3

@pytest.mark.parametrize("groesse", FENSTER, ids=lambda f: f"{f[0]}x{f[1]}")
def test_bestaetigen_und_den_standpunkt_anklicken(browser, server_modul, tmp_path, groesse):
    """Vom geladenen Modell bis zum gespeicherten Standpunkt, in beiden Fassungen gleich."""
    ergebnis = {}
    for achse, szene in (("Y", SZENE_Y_OBEN), ("Z", _z_oben(SZENE_Y_OBEN))):
        (tmp_path / achse).mkdir()
        mappe = _mappe(tmp_path / achse, szene)
        with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse, *groesse) as tab:
            g = _seite(tab)
            assert not g["da"] and g["bbox"] is None, "ohne Bestätigung wird keine Achse angenommen"
            assert "was oben ist" in g["grund"], g
            _druecke(tab, achse)
            g = _seite(tab)
            assert g["da"], g
            assert "up_axis" not in g["text"] and "None" not in g["text"], g
            assert _standpunkt(tab, 0.5, 0.95).startswith("Standpunkt übernommen")
            e = _gespeichert(mappe)["einstellungen"]
            ergebnis[achse] = (g["bbox"], [e["auge"], e["blick_auf"]])
    assert _nah(ergebnis["Y"][0], ergebnis["Z"][0])
    assert _nah(ergebnis["Y"][1], ergebnis["Z"][1])
    auge, blick = ergebnis["Z"][1]
    assert auge[1] < -9 and 0 < auge[0] < 12, "südlich vor dem Haus, wo geklickt wurde"
    assert auge[2] == pytest.approx(1.6) and blick[2] == pytest.approx(7.5), "Höhe über dem Fuss"


# ---------------------------------------------------------------------------- Satz 2

def _anteile(bericht) -> dict:
    """Wie viele Bildpunkte jede Wand im Kennfarbenbild füllt."""
    farben = {tuple(e["farbe_srgb_8bit"]): e["name"] for e in bericht["material_id_tabelle"]}
    return Counter(farben.get(tuple(p)) for p in lies_png_farben(bericht["material_id_png"])[0])


@ohne_blender
@pytest.mark.parametrize("auge,fassade", [((6.0, -45.0, 1.6), "Suedwand"),
                                          ((55.0, -4.5, 1.6), "Ostwand")])
def test_das_bild_zeigt_die_fassade_vor_dem_standpunkt(tmp_path, auge, fassade):
    bilder = {}
    for achse, szene in (("Y", FASSADEN), ("Z", _z_oben(FASSADEN))):
        glb = _schreibe(tmp_path / f"{achse}.glb", szene)
        lo, hi = glbbox.grundrissbox(glb, up_axis=achse)["bbox_bauwerk"]
        bericht = seams.glb_zu_multipass(
            glb, tmp_path / achse, up_axis=achse, aufloesung=128, samples=1, beauty=False,
            auge=list(auge), blick_auf=[(a + b) / 2 for a, b in zip(lo, hi, strict=True)])
        bilder[achse] = _anteile(bericht)
        assert _nah(bericht["bbox"], glbbox.grundrissbox(glb, up_axis=achse)["bbox_szene"]), \
            "Blender stellt das Modell dorthin, wo der Grundriss es zeichnet"
        waende = {n: a for n, a in bilder[achse].items() if n and n.endswith("wand")}
        assert max(waende, key=waende.get) == fassade and waende[fassade] > 300, waende
    for name in bilder["Y"].keys() | bilder["Z"].keys():
        assert abs(bilder["Y"].get(name, 0) - bilder["Z"].get(name, 0)) <= 40, bilder
