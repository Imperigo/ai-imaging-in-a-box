"""A1209 «3DM öffnet»: eine Rhino-Datei kommt ohne Umweg herein.

Die Dateien unter ``tests/daten/a1209/`` schreibt ``erzeuge.py`` dort; ihre Masse sind von Hand
nachrechenbar. Geprüft wird an der geschriebenen glb, nicht am Bericht des Lesers.

Der Leser (rhino3dm) ist kein Teil der Visbox. Fehlt er, werden die Proben am echten Leser mit Grund
übersprungen; die Proben zu Sätzen, Prozessgrenze und Einlass laufen überall.
"""
from __future__ import annotations

import ast
import json
import math
import os
import re
import shutil
import struct
import subprocess
import sys
from pathlib import Path

import pytest

from aiimaging import einlass, importeur, modellladen, seams

WURZEL = Path(__file__).resolve().parents[1]
DATEN = WURZEL / "tests" / "daten" / "a1209"
ENV = "AIIMAGING_3DM_PYTHON"
EXPORT = "Rhino: Datei → Auswahl exportieren …, als Dateityp glTF (.glb) oder Wavefront OBJ (.obj)"


def _leser() -> str | None:
    kandidat = os.environ.get(ENV)
    if not kandidat and hasattr(importeur, "finde_3dm_python"):
        try:
            kandidat = importeur.finde_3dm_python()
        except importeur.ImporteurError:
            return None
    if not kandidat:
        return None
    probe = subprocess.run([kandidat, "-I", "-c", "import rhino3dm"], capture_output=True, check=False)
    return kandidat if probe.returncode == 0 else None


LESER = _leser()
mit_leser = pytest.mark.skipif(LESER is None, reason="Der 3DM-Leser (rhino3dm) ist hier nicht eingerichtet.")


@pytest.fixture
def ohne_leser(monkeypatch, tmp_path):
    """Kein Leser auffindbar: weder Einstellung noch Bausteine noch Projektordner."""
    monkeypatch.delenv(ENV, raising=False)
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "leer"))
    echt = Path.exists
    monkeypatch.setattr(Path, "exists", lambda p, *a, **k: (
        False if ".venv-3dm" in p.as_posix() else echt(p, *a, **k)))


@pytest.fixture
def eingerichtet(monkeypatch):
    monkeypatch.setenv(ENV, LESER)


def _oeffne(name, tmp_path, **k):
    ziel = tmp_path / "aus" / "modell.glb"
    return importeur.importiere(DATEN / name, ziel, **k), ziel


def _teile(pfad) -> dict:
    """Name → Kasten (Meter, Z oben), Fläche, Volumen, Material, Eckpunkte; gerechnet aus der glb."""
    d = Path(pfad).read_bytes()
    assert d[:4] == b"glTF" and struct.unpack_from("<II", d, 4) == (2, len(d))
    n = struct.unpack_from("<I", d, 12)[0]
    j, b = json.loads(d[20:20 + n]), d[28 + n:]

    def werte(i):
        a = j["accessors"][i]
        breite, art = (3, "f") if a["type"] == "VEC3" else (1, "I")
        w = struct.unpack_from(f"<{a['count'] * breite}{art}", b, j["bufferViews"][a["bufferView"]]["byteOffset"])
        return [w[k:k + 3] for k in range(0, len(w), 3)] if breite == 3 else w
    aus = {}
    for knoten in j["nodes"]:
        teil = j["meshes"][knoten["mesh"]]["primitives"][0]
        m = knoten.get("matrix") or [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]
        det = (m[0] * (m[5] * m[10] - m[6] * m[9]) - m[4] * (m[1] * m[10] - m[2] * m[9])
               + m[8] * (m[1] * m[6] - m[2] * m[5]))
        welt = [tuple(sum(m[4 * s + z] * (*p, 1.0)[s] for s in range(4)) for z in range(3))
                for p in werte(teil["attributes"]["POSITION"])]
        welt = [(x, -z, y) for x, y, z in welt]
        flaeche = volumen = 0.0
        w = werte(teil["indices"])
        raender = {}
        for a, c, e in zip(w[::3], w[1::3], w[2::3]):
            for k in ((a, c), (c, e), (e, a)):
                raender[frozenset(k)] = raender.get(frozenset(k), 0) + 1
        for a, c, e in zip(w[::3], w[1::3], w[2::3]):
            p, u, v = welt[a], *[[welt[k][i] - welt[a][i] for i in range(3)] for k in (c, e)]
            q = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
            flaeche += math.hypot(*q) / 2
            volumen += sum(p[i] * q[i] for i in range(3)) / 6 * (1 if det > 0 else -1)
        aus[knoten["name"]] = {
            "kasten": [[f(p[i] for p in welt) for i in range(3)] for f in (min, max)],
            "flaeche": flaeche, "volumen": volumen, "material": j["materials"][teil["material"]],
            "ebene": knoten.get("extras", {}).get("ebene"), "netz": knoten["mesh"], "punkte": welt,
            "rand": sum(math.dist(*(welt[i] for i in k)) for k, n in raender.items() if n == 1)}
    return aus


def _nahe(kasten, unten, oben, genau=2e-4):
    assert kasten[0] == pytest.approx(unten, abs=genau) and kasten[1] == pytest.approx(oben, abs=genau), kasten


def _klartext(satz):
    """Ein Satz für einen Menschen: nächster Schritt, Exportweg, kein Pfad, kein Programmtext."""
    assert "Nächster Schritt: " in satz and EXPORT in satz, satz
    for verboten in ("Traceback", "venv", "AIIMAGING", "Errno", "None", "File \"", "\n", "up_axis", "rhino3dm.",
                     "/home/", "/usr/", "/tmp/", "Error", str(WURZEL)):
        assert verboten not in satz, (verboten, satz)
    return satz


# ================================================================ Lizenz und Prozessgrenze

def test_die_lizenzpruefung_nennt_leser_fassung_lizenz_und_urteil():
    text = (WURZEL / "docs" / "LIZENZPRUEFUNG_3DM_2026-12.md").read_text(encoding="utf-8")
    zeile = next(z for z in text.splitlines() if z.startswith("| rhino3dm | 9.2.0 |"))
    assert "MIT (Metadaten und Lizenzdatei)" in zeile and "**zulässig, gewählt**" in zeile
    assert importeur.LESER_3DM_FASSUNG == "9.2.0"


def test_hinweis_lizenzen_nennt_den_leser_mit_fassung_lizenz_und_bezugsort():
    text = (WURZEL / "packaging" / "linux" / "HINWEIS-LIZENZEN.txt").read_text(encoding="utf-8")
    absatz = " ".join(text[text.index("6 · Rhino-Leser"):].split())
    for wort in ("rhino3dm", "Fassung 9.2.0", "Lizenz MIT", "https://pypi.org/project/rhino3dm/", "3dm-venv",
                 "vom Nutzer zu holen", "openNURBS", "FreeType"):
        assert wort in absatz, wort


def test_die_lizenzpapiere_nennen_rsa_md5_und_schliessen_python_311_nicht_aus():
    """Die MD5-Lizenz verlangt die Nennung im Wortlaut; ein eigenes Wheel für Python 3.11 gibt es."""
    pruefung = (WURZEL / "docs" / "LIZENZPRUEFUNG_3DM_2026-12.md").read_text(encoding="utf-8")
    hinweis = (WURZEL / "packaging" / "linux" / "HINWEIS-LIZENZEN.txt").read_text(encoding="utf-8")
    hinweis = hinweis[hinweis.index("6 · Rhino-Leser"):]
    for text in (pruefung, hinweis):
        glatt = " ".join(text.split())
        assert "RSA Data Security, Inc. MD5 Message-Digest Algorithm" in glatt
        assert "Copyright (C) 1991-2, RSA Data Security, Inc. Created 1991. All rights reserved." in glatt
    assert "Python ab 3.11" in hinweis and "3.12" not in hinweis
    assert "600704a2afb84f71c733b6f1247fb09b074c03eee3f438b078218e16b43d839e" in pruefung


def test_der_kern_laedt_den_leser_nie():
    lauf = subprocess.run([sys.executable, "-c", "import sys, aiimaging, aiimaging.importeur, aiimaging.einlass, "
                           "aiimaging.modellladen; print('rhino3dm' in sys.modules)"],
                          capture_output=True, text=True, check=True, env={**os.environ, "PYTHONPATH": str(WURZEL / "src")})
    assert lauf.stdout.strip() == "False"
    orte = []
    for pfad in (WURZEL / "src").rglob("*.py"):
        baum = ast.parse(pfad.read_text(encoding="utf-8"))
        for aussen in baum.body:
            for k in ast.walk(aussen):
                namen = [a.name for a in k.names] if isinstance(k, ast.Import) else (
                    [k.module or ""] if isinstance(k, ast.ImportFrom) else [])
                if any(n.split(".")[0] == "rhino3dm" for n in namen):
                    orte.append((pfad.name, getattr(aussen, "name", "?")))
    assert orte == [("importeur.py", "_leser_3dm")], "nur die Funktion, die im eigenen Prozess läuft"


def test_die_leserfunktion_wird_im_kern_nirgends_aufgerufen():
    baum = ast.parse(Path(importeur.__file__).read_text(encoding="utf-8"))
    assert not [k for k in ast.walk(baum) if isinstance(k, ast.Call) and getattr(k.func, "id", "") == "_leser_3dm"]


def test_kein_rueckfall_auf_das_python_der_visbox(ohne_leser):
    with pytest.raises(importeur.ImporteurError):
        importeur.finde_3dm_python()


def test_die_bausteine_werden_ohne_einstellung_gefunden(ohne_leser, monkeypatch, tmp_path):
    p = tmp_path / "daten" / "visbox" / "bausteine" / "3dm-venv" / "bin" / "python"
    p.parent.mkdir(parents=True)
    p.touch()
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "daten"))
    assert importeur.finde_3dm_python() == str(p)


# ================================================================ Einlass

def test_der_einlass_laesst_eine_echte_3dm_durch_und_kennt_die_hochachse():
    for name in ("haus_mm.3dm", "weit_m.3dm", "alt_v4.3dm"):
        befund = einlass.sichte(DATEN / name)
        assert befund["brauchbar"] is True and "Rhino" in befund["format"], befund
        assert (befund["hochachse"], befund["hochachse_steht_fest"]) == ("Z", True)


def test_eine_3dm_mit_falscher_endung_bekommt_den_rat_umzubenennen(tmp_path):
    p = tmp_path / "haus.bin"
    shutil.copy(DATEN / "weit_m.3dm", p)
    befund = einlass.sichte(p)
    assert befund["brauchbar"] is False and ".3dm" in befund["naechster_schritt"] and "glTF" in befund["naechster_schritt"]


def test_ein_blosser_kopf_ohne_inhalt_bleibt_abgelehnt(tmp_path):
    for i, inhalt in enumerate((b"3D Geometry File Format 3.0" + b"\0" * 64, b"3D Geometry File Format ",
                                b"3D Geometry File Format       80")):
        p = tmp_path / f"h{i}.3dm"
        p.write_bytes(inhalt)
        befund = einlass.sichte(p)
        assert befund["brauchbar"] is False and "Rhino" in befund["format"] and "glTF" in befund["naechster_schritt"]


# ================================================================ Der Leser an echten Formen

@mit_leser
def test_millimeter_ebenen_und_bloecke_kommen_massgenau_an(eingerichtet, tmp_path):
    bericht, ziel = _oeffne("haus_mm.3dm", tmp_path)
    assert (bericht["status"], bericht["weg"], bericht["bericht"]["einheit"]) == ("ok", "3dm", "Millimeters"), bericht
    t = _teile(ziel)
    assert sorted(re.sub(r"_\d+$", "", n) for n in t) == [
        "Aussenwand_Nordwand", "Aussenwand_Südwand", "Dach_Dachplatte", "Fenster_Scheibe", "Fenster_Scheibe",
        "Fenster_Scheibe", "Gelände_Netz"]
    sued = t["Aussenwand_Südwand_1"]
    _nahe(sued["kasten"], (0, 0, 0), (8, 0.3, 3))
    assert sued["volumen"] == pytest.approx((8 * 3 - 1.5 * 1.2) * 0.3, rel=1e-4), "die Fensteröffnung ist offen"
    assert sued["ebene"] == "Haus::Aussenwand"
    assert t["Aussenwand_Nordwand_2"]["volumen"] == pytest.approx(7.2, rel=1e-4)
    assert t["Dach_Dachplatte_3"]["volumen"] == pytest.approx(12.0, rel=1e-4), "das gespeicherte Netz"
    _nahe(t["Gelände_Netz_4"]["kasten"], (-5, -5, 0), (13, 11, 0))
    _nahe(t["Fenster_Scheibe_5"]["kasten"], (2, 0.12, 1), (3.5, 0.18, 2.2))
    _nahe(t["Fenster_Scheibe_6"]["kasten"], (4, 5.8, 1), (7, 5.86, 2.2))      # gespiegelt, doppelt breit
    _nahe(t["Fenster_Scheibe_7"]["kasten"], (-0.06, 1, 1), (0, 2.5, 2.2))      # Block im Block, gedreht
    assert t["Fenster_Scheibe_6"]["volumen"] == pytest.approx(3 * 0.06 * 1.2, rel=1e-3), "Aussen bleibt aussen"
    assert len({t[f"Fenster_Scheibe_{i}"]["netz"] for i in (5, 6, 7)}) == 1, "ein Block steht einmal in der Datei"
    glas = t["Fenster_Scheibe_5"]["material"]
    assert glas["name"] == "Glas" and glas["extensions"]["KHR_materials_transmission"]["transmissionFactor"] == 0.85
    rot, gruen, blau, deckt = sued["material"]["pbrMetallicRoughness"]["baseColorFactor"]
    assert rot > gruen > blau and deckt == 1.0 and rot == pytest.approx(0.5776, abs=1e-3), "Ebenenfarbe, linear"
    assert min(t["Dach_Dachplatte_3"]["material"]["pbrMetallicRoughness"]["baseColorFactor"]) > 0.5, "nie schwarz"


@mit_leser
def test_ausgeschaltetes_und_verstecktes_bleibt_weg_und_wird_gesagt(eingerichtet, tmp_path):
    bericht, ziel = _oeffne("haus_mm.3dm", tmp_path)
    assert not [n for n in _teile(ziel) if "Stuhl" in n or "Rest" in n]
    alle = " ".join(bericht["hinweise"])
    assert "1 Objekt auf ausgeschalteten Ebenen ist nicht dabei." in alle, "die Unterebene erbt das Aus"
    assert "1 verstecktes Objekt ist nicht dabei." in alle and "2 Objekte ohne Fläche sind nicht dabei" in alle


@mit_leser
def test_landeskoordinaten_bleiben_auf_den_millimeter_scharf(eingerichtet, tmp_path):
    bericht, ziel = _oeffne("weit_m.3dm", tmp_path)
    t = _teile(ziel)
    _nahe(t["Bestand_Turnhalle_1"]["kasten"], (0.25, 0.75, 431.5), (10.25, 8.75, 437.5), 1e-4)
    _nahe(t["Bestand_Lasche_2"]["kasten"], (20.01, 0.02, 431.5), (20.06, 0.05, 431.5), 1e-4)
    assert t["Bestand_Turnhalle_1"]["volumen"] == pytest.approx(480, rel=1e-4), "ohne gespeichertes Netz"
    assert bericht["bericht"]["verschoben_um_m"] == [-2600000.0, -1200000.0, 0.0]
    alle = " ".join(bericht["hinweise"])
    assert "2 600 000 m in X" in alle and "6 Flächen hatten kein gespeichertes Netz" in alle


@mit_leser
def test_rhino_4_mit_krummen_flaechen_ohne_netz(eingerichtet, tmp_path):
    bericht, ziel = _oeffne("alt_v4.3dm", tmp_path)
    assert bericht["bericht"]["fassung_3dm"] == 4 and bericht["bericht"]["einheit"] == "Centimeters"
    t = _teile(ziel)
    saeule, kugel, tonne = (t[f"Tragwerk_{n}"] for n in ("Säule_1", "Kugel_2", "Tonne_3"))
    assert saeule["volumen"] == pytest.approx(math.pi * 0.25 * 3, rel=0.01)
    assert saeule["flaeche"] == pytest.approx(math.pi * 3 + math.pi * 0.5, rel=0.01)
    assert kugel["volumen"] == pytest.approx(4 / 3 * math.pi, rel=0.01)
    assert max(abs(math.dist(p, (5, 0, 1)) - 1) for p in kugel["punkte"]) < 1e-3
    assert tonne["flaeche"] == pytest.approx(math.pi * 2 * 10, rel=0.01)


@mit_leser
def test_fehlt_die_einheit_wird_es_gesagt_und_nicht_geraten(eingerichtet, tmp_path):
    bericht, ziel = _oeffne("ohne_einheit.3dm", tmp_path)
    assert bericht["bericht"]["einheit"] is None and "keine Masseinheit" in bericht["hinweise"][0]
    assert next(iter(_teile(ziel).values()))["volumen"] == pytest.approx(480, rel=1e-4)


@mit_leser
def test_die_treue_rechnet_mit(eingerichtet, tmp_path):
    bericht, _ = _oeffne("weit_m.3dm", tmp_path, erwartung={"huellbox_m": (19.81, 8.73, 6.0), "n_bauteile": 2})
    assert bericht["treue"] is not None and bericht["bericht"]["up_axis"] == "Y"


@mit_leser
def test_von_der_datei_bis_zur_grundlage(eingerichtet, tmp_path, monkeypatch):
    monkeypatch.setenv(modellladen.MAPPEN_ORDNER_ENV, str(tmp_path / "mappen"))
    ergebnis = modellladen.lade(None, "haus.3dm", (DATEN / "haus_mm.3dm").read_bytes())
    assert ergebnis["stand"] == "geladen", ergebnis
    glb = list((tmp_path / "mappen").rglob("*.glb"))
    assert len(glb) == 1 and len(_teile(glb[0])) == 7


@mit_leser
def test_nur_linien_ist_eine_auskunft_und_kein_fehler(eingerichtet, tmp_path):
    bericht, ziel = _oeffne("nur_linien.3dm", tmp_path)
    assert bericht["status"] == "abgelehnt" and "nur Linien" in bericht["grund"] and not ziel.exists()
    assert EXPORT in bericht["naechster_schritt"]


@mit_leser
@pytest.mark.parametrize("rest", [200, 3000])
def test_eine_abgeschnittene_datei_bekommt_einen_satz(eingerichtet, tmp_path, rest):
    p = tmp_path / "halb.3dm"
    p.write_bytes((DATEN / "haus_mm.3dm").read_bytes()[:-rest])
    bericht = importeur.importiere(p, tmp_path / "m.glb")
    assert bericht["status"] == "abgelehnt" and "beschädigt" in bericht["grund"], bericht
    assert EXPORT in bericht["naechster_schritt"]


# ================================================================ Runde 2: nichts geht still verloren

def _erzeuge(tmp_path, name):
    subprocess.run([LESER, "-I", str(DATEN / "erzeuge.py"), str(tmp_path), name], check=True, capture_output=True)
    return tmp_path / f"{name}.3dm"


@mit_leser
def test_physikalische_materialien_behalten_farbe_deckkraft_metall_und_rauheit(eingerichtet, tmp_path):
    bericht = importeur.importiere(_erzeuge(tmp_path, "verluste"), tmp_path / "m.glb")
    m = {t["material"]["name"]: t["material"] for t in _teile(bericht["glb_path"]).values()}
    kupfer = m["Kupfer"]["pbrMetallicRoughness"]
    # 0.9 / 0.3 / 0.1 sind Anzeigewerte wie jede Farbe in Rhino; die glb verlangt sie linear.
    assert kupfer["baseColorFactor"] == pytest.approx([0.7874, 0.0732, 0.0100, 1.0], abs=2e-4)
    assert (kupfer["metallicFactor"], kupfer["roughnessFactor"]) == pytest.approx((1.0, 0.15))
    glas = m["Scheibenglas"]
    assert glas["extensions"]["KHR_materials_transmission"]["transmissionFactor"] == pytest.approx(0.9)
    assert glas["pbrMetallicRoughness"]["roughnessFactor"] == pytest.approx(0.02)
    eiche = m["Eiche"]["pbrMetallicRoughness"]
    assert (eiche["metallicFactor"], eiche["roughnessFactor"]) == (0.0, 0.8) and "extensions" not in m["Eiche"]


@mit_leser
def test_texturen_blockteile_und_layout_werden_gezaehlt_und_gesagt(eingerichtet, tmp_path):
    bericht = importeur.importiere(_erzeuge(tmp_path, "verluste"), tmp_path / "m.glb")
    alle = " ".join(bericht["hinweise"])
    assert "1 Material hat eine Textur" in alle and "eiche.jpg" not in alle
    assert "ACHTUNG: 1 Teil eines Blocks fehlt" in alle, "einmal je Block, nicht je Einsatz"
    assert "1 Objekt aus dem Layout ist nicht dabei" in alle
    assert bericht["bericht"]["n_elements"] == 5


@mit_leser
def test_eine_datei_die_den_speicher_fuellt_bekommt_ihren_satz(eingerichtet, monkeypatch, tmp_path):
    quelle = _erzeuge(tmp_path, "speicherfresser")
    assert quelle.stat().st_size < 200_000
    monkeypatch.setattr(importeur, "_speichergrenze_3dm", lambda: 400_000_000)
    with pytest.raises(importeur.ImporteurError) as f:
        importeur.importiere(quelle, tmp_path / "aus" / "m.glb")
    satz = _klartext(importeur.satz_zum_fehlschlag("haus.3dm", f.value))
    assert "zu gross für den Speicher" in satz
    assert [p.name for p in (tmp_path / "aus").iterdir()] in ([], ["m_import.json"]), "keine halbe Datei"
    assert _oeffne("haus_mm.3dm", tmp_path)[0]["bericht"]["n_elements"] == 7, "Gewöhnliches öffnet unverändert"


def test_die_speichergrenze_haengt_am_freien_speicher():
    grenze = importeur._speichergrenze_3dm()
    assert grenze is None or 0 < grenze < os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")


@mit_leser
def test_die_hinweise_stehen_nach_dem_laden_im_satz_des_knotens(eingerichtet, tmp_path, monkeypatch):
    monkeypatch.setenv(modellladen.MAPPEN_ORDNER_ENV, str(tmp_path / "mappen"))
    inhalt = _erzeuge(tmp_path, "verluste").read_bytes()
    for beginn in ("Mappe «haus» angelegt. ACHTUNG: 1 Teil eines Blocks fehlt", "Neue Fassung 2 in der Mappe «haus»"):
        satz = modellladen.lade(None, "haus.3dm", inhalt)["satz"]
        assert satz.startswith(beginn) and "1 Material hat eine Textur" in satz, satz


def test_die_hinweise_stehen_bei_jedem_format_im_satz_und_verluste_zuerst(monkeypatch, tmp_path):
    monkeypatch.setenv(modellladen.MAPPEN_ORDNER_ENV, str(tmp_path / "mappen"))

    def importiere(quelle, ziel, **_):
        Path(ziel).write_bytes(b"glTF")
        return {"status": "ok", "weg": "blender", "glb_path": str(ziel), "format": "OBJ", "hochachse": None,
                "hinweise": ["Vorab gesehen.", "Zwei Lichter fehlen", "ACHTUNG: Ein Dach fehlt.", "Vorab gesehen."],
                "bericht": {"status": "ok", "warnungen": ["Zwei Lichter fehlen", "ACHTUNG: Ein Dach fehlt."]},
                "treue": None}
    monkeypatch.setattr(importeur, "importiere", importiere)
    ergebnis = modellladen.lade(None, "haus.obj", b"v 0 0 0\n")
    assert ergebnis["satz"] == ("Mappe «haus» angelegt. ACHTUNG: Ein Dach fehlt. Zwei Lichter fehlen. "
                                "Vorab gesehen."), ergebnis


def test_eine_durchgereichte_glb_bekommt_keine_fachsaetze_nach_dem_laden():
    """Dort wurde nichts umgewandelt, also ging nichts verloren; der Blick auf die Datei redet in
    Fachworten über die Hochachse («Phase-0-Befund») und stünde sonst nach jedem Laden da."""
    hinweise = ["glTF 2.0 kennt kein Up-Achsen-Feld (Phase-0-Befund).", "ACHTUNG: Ein Dach fehlt."]
    bericht = {"weg": importeur.WEG_DURCHGEREICHT, "hinweise": hinweise, "bericht": {"status": "ok"}}
    assert modellladen._import_hinweise(bericht) == ["ACHTUNG: Ein Dach fehlt."]


# ================================================================ Gegenprobe am echten Leser

@mit_leser
def test_gp_loecher_ring_schale_scherung_und_ein_verirrtes_objekt(eingerichtet, tmp_path):
    bericht = importeur.importiere(_erzeuge(tmp_path, "stolpersteine"), tmp_path / "m.glb")
    t = {re.sub(r"_\d+$", "", n) + ("" if "Kern" not in n else n[-1]): v for n, v in _teile(bericht["glb_path"]).items()}
    assert t["Rot_Winkel"]["flaeche"] == pytest.approx(18, rel=1e-4)
    assert t["Rot_Lochplatte"]["volumen"] == pytest.approx(50 - 4 - math.pi, rel=2e-3)
    assert t["Rot_Ring"]["volumen"] == pytest.approx(2 * math.pi ** 2 * 4, rel=0.01)
    # Nur echte Ränder sind offen. Stiesse ein Dreieck mitten auf die Seite eines anderen, zeichnete
    # die Kantenanzeige dort eine Linie quer über die Wand (gesehen in der Vorschau des Modell-Knotens).
    assert t["Rot_Winkel"]["rand"] == pytest.approx(22, rel=1e-4)
    assert t["Rot_Lochplatte"]["rand"] == pytest.approx(2 * (46 + 2 * math.pi) + 68 + 64 + 4 * math.pi + 2, rel=2e-3)
    assert t["Rot_Schale"]["rand"] == pytest.approx(4 * math.sqrt(125), rel=1e-3)
    assert t["Rot_Ring"]["rand"] == pytest.approx(2 * (10 * math.pi + 2 * math.pi), rel=0.01), "nur die Naht"
    # z = u*5 + v*5 - 2*u*v*5 über 10 x 10 m: jeder Punkt des Netzes liegt auf der Schale.
    assert max(abs(z - (x / 10 * 5 + (y - 40) / 10 * 5 - 10 * (x / 10) * ((y - 40) / 10)))
               for x, y, z in t["Rot_Schale"]["punkte"]) < 1e-3
    kerne = [v for n, v in t.items() if "Kern" in n]
    assert len(kerne) == 2 and all(k["volumen"] == pytest.approx(3, rel=1e-4) for k in kerne), "geschert, auch gespiegelt"
    for k in kerne:
        _nahe(k["kasten"], (-3 * math.sqrt(0.5), 0, 0), (3 * math.sqrt(0.5), math.sqrt(2), 1))
        assert k["material"]["pbrMetallicRoughness"]["baseColorFactor"][:3] == [0.0, 0.0, 1.0], "Farbe vom Block"
    assert bericht["bericht"]["verschoben_um_m"] == [0.0, 0.0, 0.0], "ein Ausreisser zieht das Haus nicht mit"
    alle = " ".join(bericht["hinweise"])
    for satz in ("1 Objekt liegt mehr als 5 km", "1 Objekt war nicht lesbar", "1 Block ist leer oder liegt in einer anderen"):
        assert satz in alle, satz


@mit_leser
def test_gp_ein_grob_gerundetes_netz_wird_durch_die_genaue_flaeche_ersetzt(eingerichtet, tmp_path):
    bericht = importeur.importiere(_erzeuge(tmp_path, "weit_rund"), tmp_path / "m.glb")
    haus = next(v for n, v in _teile(bericht["glb_path"]).items() if n.startswith("Volumen"))
    _nahe(haus["kasten"], (0.077, 0.033, 0), (10.077, 8.033, 6))
    assert "1 Netz liegt so weit vom Nullpunkt" in " ".join(bericht["hinweise"])


@mit_leser
def test_gp_eine_blocklawine_endet_mit_einem_satz(eingerichtet, tmp_path):
    bericht = importeur.importiere(_erzeuge(tmp_path, "blocklawine"), tmp_path / "m.glb")
    assert bericht["bericht"]["n_elements"] == 100000 and "mehr als 100000 Teile" in bericht["hinweise"][0]


@mit_leser
@pytest.mark.parametrize("name", ["Büro Süd «neu».3dm", "-quelle.3dm", "a'b\"c $(x).3DM", "Wa\u0308nde 🏠.3dm"])
def test_gp_dateinamen_mit_sonderzeichen(eingerichtet, tmp_path, monkeypatch, name):
    shutil.copy(DATEN / "weit_m.3dm", tmp_path / name)
    monkeypatch.chdir(tmp_path)
    assert importeur.importiere(name, tmp_path / "aus ü" / "m.glb")["status"] == "ok"


def test_gp_eine_datei_ohne_leserecht_heisst_nicht_beschaedigt(monkeypatch, tmp_path):
    echt = Path.open

    def zu(p, *a, **k):
        if p.name == "weit_m.3dm":
            raise PermissionError(13, "Permission denied")
        return echt(p, *a, **k)
    monkeypatch.setenv(ENV, "/bin/false")
    monkeypatch.setattr(Path, "open", zu)
    assert "darf diese Rhino-Datei nicht öffnen" in _satz(tmp_path)


def test_gp_ein_abgewuergter_lauf_laesst_keine_halbe_datei_liegen(monkeypatch, tmp_path):
    ziel = tmp_path / "aus" / "modell.glb"
    _stellvertreter(monkeypatch, tmp_path, f"echo halb > '{ziel}.teil'; kill -9 $$")
    _satz(tmp_path)
    assert list(ziel.parent.iterdir()) == []


# ================================================================ Was nicht geht, bekommt einen Satz

def _satz(tmp_path, **k):
    with pytest.raises(importeur.ImporteurError) as f:
        _oeffne("weit_m.3dm", tmp_path, **k)
    satz = importeur.satz_zum_fehlschlag("weit_m.3dm", f.value)
    assert satz == str(f.value), "derselbe Satz auf jedem Weg"
    return _klartext(satz)


def _stellvertreter(monkeypatch, tmp_path, rumpf):
    p = tmp_path / "leser"
    p.write_text("#!/bin/sh\n" + rumpf + "\n", encoding="utf-8")
    p.chmod(0o755)
    monkeypatch.setenv(ENV, str(p))


#: Der Bericht ist das letzte Argument.
BERICHT = "for b; do :; done; printf '%%s' '%s' > \"$b\""


def test_fehlt_der_leser_steht_bezugsort_und_exportweg(ohne_leser, tmp_path):
    satz = _satz(tmp_path)
    assert "fehlt der Rhino-Leser" in satz and "rhino3dm" in satz and "pypi.org" in satz and "HINWEIS-LIZENZEN" in satz


def test_ein_python_ohne_leser_wird_erkannt(monkeypatch, tmp_path):
    """Echter Lauf: das eigene Python kennt rhino3dm nicht. So startet der Leser auch ohne ihn einmal."""
    if subprocess.run([sys.executable, "-I", "-c", "import rhino3dm"], capture_output=True).returncode == 0:
        pytest.skip("Dieses Python hat rhino3dm.")
    monkeypatch.setenv(ENV, sys.executable)
    assert "fehlt der Rhino-Leser" in _satz(tmp_path)


@pytest.mark.parametrize("rumpf,teil", [
    ("echo 'Traceback (most recent call last):' >&2; exit 1", "abgebrochen"),
    ("kill -9 $$", "abgebrochen"),
    ("exit 28", "Speicherplatz ist voll"),
    ("exit 13", "keine Rechte"),
    (BERICHT % "{kein json", "abgebrochen"),
    (BERICHT % "[1]", "abgebrochen"),
    (BERICHT % '{"status": "ok"}', "abgebrochen"),
    (BERICHT % '{"status": "fehler", "fall": "leser_alt", "error": "8"}', "zu alt"),
    (BERICHT % '{"status": "fehler", "fall": "zu_gross"}', "zu gross"),
    (BERICHT % '{"status": "abgelehnt", "fall": "neu und unbekannt"}', "abgebrochen"),
])
def test_ein_leser_der_scheitert_ergibt_einen_satz(monkeypatch, tmp_path, rumpf, teil):
    _stellvertreter(monkeypatch, tmp_path, rumpf)
    assert teil in _satz(tmp_path)


def test_ein_leser_der_nicht_startet_ergibt_einen_satz(monkeypatch, tmp_path):
    for ort in (tmp_path / "gibt es nicht", tmp_path):
        monkeypatch.setenv(ENV, str(ort))
        assert "startet nicht" in _satz(tmp_path)


def test_die_zeitgrenze_ergibt_einen_satz(monkeypatch, tmp_path):
    _stellvertreter(monkeypatch, tmp_path, "exec sleep 30")
    assert "Zeitlimit" in _satz(tmp_path, timeout=1)


def test_ein_alter_bericht_gilt_nicht_fuer_einen_neuen_lauf(monkeypatch, tmp_path):
    (tmp_path / "aus").mkdir()
    (tmp_path / "aus" / "modell.glb").write_bytes(b"alt")
    (tmp_path / "aus" / "modell_import.json").write_text('{"status": "ok"}', encoding="utf-8")
    _stellvertreter(monkeypatch, tmp_path, "exit 0")
    assert "abgebrochen" in _satz(tmp_path)


def test_der_modellknoten_sagt_denselben_satz(ohne_leser, monkeypatch, tmp_path):
    monkeypatch.setenv(modellladen.MAPPEN_ORDNER_ENV, str(tmp_path / "mappen"))
    ergebnis = modellladen.lade(None, "haus.3dm", (DATEN / "weit_m.3dm").read_bytes())
    satz = _klartext(ergebnis["satz"])
    assert ergebnis["stand"] == "fehler" and "Rhino-Leser" in satz
    assert satz.count("Nächster Schritt") == 1
    assert not list((tmp_path / "mappen").glob("*")), "keine halbe Mappe"


def test_andere_fehler_beim_ablegen_behalten_ihren_satz():
    satz = importeur.satz_zum_fehlschlag("haus.3dm", OSError(28, "No space left on device"))
    assert "Der Speicherplatz ist voll" in satz


def test_die_endung_steht_in_der_auswahl():
    assert importeur.WEGE[".3dm"] == importeur.WEG_3DM == "3dm" and importeur.kann_importieren(".3DM")
