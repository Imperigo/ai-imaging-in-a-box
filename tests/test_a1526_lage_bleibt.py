"""A1526: In der anonymen Kopie steht jedes Teil genau dort, wo es im Original steht.

Anlass (Gegenlesung A1509, 23.12.2026): Fiel ein Schild weg, das sich die Richtung mit seiner Wand teilte,
stand die Wand in der Kopie verdreht, und der Bericht sagte «ok». Seither vergleicht der Runner die Kopie
mit dem Original, bevor es sie gibt.

Alle Fälle mit IFC gehen durch den echten Runner (``.venv-ifc``). ``LESE`` misst unabhängig von ihm: Lage
und fertige Eckpunkte jedes Teils.
"""
from __future__ import annotations

import functools
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

from aiimaging import seams

WURZEL = Path(__file__).resolve().parents[1]


def _ifc_python():
    try:
        return seams.finde_ifc_python()
    except seams.SeamError:
        return None


mit_ifc = pytest.mark.skipif(_ifc_python() is None, reason="kein .venv-ifc auf diesem Gerät")
RICHTUNGEN = ("0.,1.,0.", "0.6,0.8,0.", "-1.,0.,0.", "0.8,-0.6,0.")
GEHEIM = "Muster Areal"


def _haus(weg: str = "schild", haengt_an: str = "bauteil", *, ort=(0.0, 0.0), herkunft="Anderes") -> str:
    """Vier Wände in vier Richtungen, je mit Öffnung, dazu je ein Teil, das in der Kopie wegfällt.

    Es teilt sich die Zeile mit der Richtung mit seiner Wand, wie es Programme oft schreiben.
    """
    z = [f"#1=IFCCARTESIANPOINT(({ort[0]},{ort[1]},0.));", "#2=IFCDIRECTION((0.,0.,1.));", "#3=IFCCARTESIANPOINT((0.,0.,0.));",
         "#4=IFCAXIS2PLACEMENT3D(#1,$,$);", "#5=IFCAXIS2PLACEMENT3D(#3,#2,$);",
         "#6=IFCGEOMETRICREPRESENTATIONCONTEXT($,'Model',3,1.E-05,#5,$);", "#7=IFCSIUNIT(*,.LENGTHUNIT.,$,.METRE.);",
         "#8=IFCUNITASSIGNMENT((#7));", f"#9=IFCPROJECT('{0:022d}',$,'{GEHEIM}',$,$,$,$,(#6),#8);",
         "#10=IFCLOCALPLACEMENT($,#4);", f"#11=IFCBUILDINGSTOREY('{1:022d}',$,'EG',$,$,#10,$,$,.ELEMENT.,0.);",
         f"#12=IFCRELAGGREGATES('{2:022d}',$,$,$,#9,(#11));"]

    def koerper(n, laenge, breite, hoehe, text=False):
        ecken = ((0.0, 0.0), (laenge, 0.0), (laenge, breite), (0.0, breite))
        z.extend(f"#{n + i}=IFCCARTESIANPOINT(({x},{y}));" for i, (x, y) in enumerate(ecken))
        z.append(f"#{n + 4}=IFCPOLYLINE((#{n},#{n + 1},#{n + 2},#{n + 3},#{n}));")
        z.append(f"#{n + 5}=IFCARBITRARYCLOSEDPROFILEDEF(.AREA.,'{GEHEIM}',#{n + 4});")
        z.append(f"#{n + 6}=IFCEXTRUDEDAREASOLID(#{n + 5},#5,#2,{hoehe});")
        mehr = ""
        if text:
            z.append(f"#{n + 9}=IFCTEXTLITERAL('{GEHEIM}',#5,.RIGHT.);")
            mehr = f",#{n + 9}"
        z.append(f"#{n + 7}=IFCSHAPEREPRESENTATION(#6,'Body','SweptSolid',(#{n + 6}{mehr}));")
        z.append(f"#{n + 8}=IFCPRODUCTDEFINITIONSHAPE($,$,(#{n + 7}));")
        return f"#{n + 8}"

    inhalt = []
    for i, richtung in enumerate(RICHTUNGEN):
        n = 100 * (i + 1)
        z += [f"#{n}=IFCDIRECTION(({richtung}));", f"#{n + 1}=IFCCARTESIANPOINT(({9.0 * i},{2.0 * i},0.));",
              f"#{n + 2}=IFCAXIS2PLACEMENT3D(#{n + 1},#2,#{n});", f"#{n + 3}=IFCLOCALPLACEMENT(#10,#{n + 2});"]
        form = koerper(n + 10, 5.0, 0.2, 2.5, text=weg == "text")
        z.append(f"#{n + 4}=IFCWALL('{n:022d}',$,'Wand {GEHEIM}',$,$,#{n + 3},{form},$,$);")
        z += [f"#{n + 5}=IFCAXIS2PLACEMENT3D(#3,#2,#{n});", f"#{n + 6}=IFCLOCALPLACEMENT(#{n + 3},#{n + 5});"]
        form = koerper(n + 20, 1.0, 0.2, 1.0)
        z.append(f"#{n + 7}=IFCOPENINGELEMENT('{n + 1:022d}',$,'Oeffnung',$,$,#{n + 6},{form},$,$);")
        z.append(f"#{n + 8}=IFCRELVOIDSELEMENT('{n + 2:022d}',$,$,$,#{n + 4},#{n + 7});")
        inhalt.append(f"#{n + 4}")
        if weg == "text":
            continue
        eltern = {"geschoss": "#10", "bauteil": f"#{n + 3}", "oeffnung": f"#{n + 6}"}[haengt_an]
        z.append(f"#{n + 30}=IFCAXIS2PLACEMENT3D(#{n + 1},#2,#{n});")
        z.append(f"#{n + 31}=IFCLOCALPLACEMENT({eltern},#{n + 30});")
        if weg == "beschlag":
            z += [f"#{n + 40 + j}=IFCCARTESIANPOINT(({x},{y}));" for j, (x, y) in enumerate(
                ((-0.02, -0.02), (0.02, -0.02), (0.02, 0.02), (-0.02, 0.02)))]
            z += [f"#{n + 44}=IFCPOLYLINE((#{n + 40},#{n + 41},#{n + 42},#{n + 43},#{n + 40}));",
                  f"#{n + 45}=IFCARBITRARYCLOSEDPROFILEDEF(.AREA.,$,#{n + 44});",
                  f"#{n + 46}=IFCEXTRUDEDAREASOLID(#{n + 45},#5,#2,0.02);",
                  f"#{n + 47}=IFCSHAPEREPRESENTATION(#6,'Body','SweptSolid',(#{n + 46}));",
                  f"#{n + 48}=IFCPRODUCTDEFINITIONSHAPE($,$,(#{n + 47}));"]
            form = f"#{n + 48}"
        else:
            form = koerper(n + 40, 0.5, 0.02, 0.3)
        kopf = f"('{n + 3:022d}',$,'{'Schild' if weg == 'schild' else 'Teil'}',$,$,#{n + 31},{form}"
        z.append(f"#{n + 32}=" + {"schild": f"IFCBUILDINGELEMENTPROXY{kopf},$,$);", "anmerkung": f"IFCANNOTATION{kopf});",
                                  "tafel": f"IFCSIGN{kopf},$,$);", "beschlag": f"IFCDISCRETEACCESSORY{kopf},$,$);"}[weg])
        inhalt.append(f"#{n + 32}")
    z.append(f"#13=IFCRELCONTAINEDINSPATIALSTRUCTURE('{3:022d}',$,$,$,({','.join(inhalt)}),#11);")
    schema = "IFC4X3_ADD2" if weg == "tafel" else "IFC4"
    return ("ISO-10303-21;\nHEADER;\nFILE_DESCRIPTION((''),'2;1');\n"
            f"FILE_NAME('x.ifc','2026-01-01T00:00:00',(''),(''),'','{herkunft}','');\nFILE_SCHEMA(('{schema}'));\n"
            "ENDSEC;\nDATA;\n" + "\n".join(z) + "\nENDSEC;\nEND-ISO-10303-21;\n")


LESE = """
import json, sys, ifcopenshell, ifcopenshell.geom as g, ifcopenshell.util.placement as p
m = ifcopenshell.open(sys.argv[1]); s = g.settings(); s.set("use-world-coords", True)
teile = {}
for e in m.by_type("IfcProduct"):
    if e.ObjectPlacement and e.Representation:
        form = g.create_shape(s, e)      # festhalten: ohne Namen gibt ifcopenshell den Speicher frei
        teile[e.id()] = [e.is_a(), p.get_local_placement(e.ObjectPlacement).round(6).tolist(),
                         [round(x, 5) for x in form.geometry.verts]]
print(json.dumps(teile))
"""


def _teile(datei) -> dict:
    return json.loads(subprocess.run([str(_ifc_python()), "-c", LESE, str(datei)], check=True,
                                     capture_output=True, text=True).stdout)


def _ein(tmp_path, inhalt: str) -> tuple[Path, Path]:
    ein, aus = tmp_path / "ein.ifc", tmp_path / "aus.ifc"
    ein.write_text(inhalt, encoding="ascii")
    return ein, aus


# ============================================================ jeder Weg, auf dem etwas wegfällt

WEGE = [(w, h) for w in ("schild", "anmerkung", "tafel", "beschlag") for h in ("geschoss", "bauteil", "oeffnung")]


@mit_ifc
@pytest.mark.parametrize("weg, haengt_an", [*WEGE, ("text", "bauteil")])
def test_was_bleibt_steht_wie_im_original(tmp_path, weg, haengt_an):
    ein, aus = _ein(tmp_path, _haus(weg, haengt_an, herkunft="KosmoOrbit" if weg == "beschlag" else "Anderes"))
    seams.ifc_neutralisieren(ein, aus)
    vorher, nachher = _teile(ein), _teile(aus)
    assert sorted(k for k, *_ in nachher.values()) == ["IfcOpeningElement"] * 4 + ["IfcWall"] * 4
    assert nachher == {i: t for i, t in vorher.items() if i in nachher}
    assert len({str(t[1]) for t in nachher.values() if t[0] == "IfcWall"}) == 4
    assert GEHEIM not in aus.read_text(encoding="ascii")


#: Was sich das Schild (#{n+40} und folgende) mit seiner Wand (#{n+10} und folgende) teilt: Zeile, vorher, nachher.
FORMEN = {
    "die ganze Form": [(32, 48, 18)], "die Darstellung": [(48, 47, 17)], "den Körper": [(47, 46, 16)], "das Profil": [(46, 45, 15)],
    "die Vorlage": [],
}


@mit_ifc
@pytest.mark.parametrize("was", FORMEN)
def test_die_wand_behaelt_ihre_form_und_farbe_auch_wenn_das_schild_sie_teilt(tmp_path, was):
    zeilen = _haus().split("\n")
    neu = []
    for n in (100, 200, 300, 400):
        for zeile, alt, statt in FORMEN[was]:
            i = next(i for i, z in enumerate(zeilen) if z.startswith(f"#{n + zeile}="))
            assert f"#{n + alt}" in zeilen[i]
            zeilen[i] = zeilen[i].replace(f"#{n + alt}", f"#{n + statt}")
        if was == "die Vorlage":
            for basis in (n + 10, n + 40):
                i = next(i for i, z in enumerate(zeilen) if z.startswith(f"#{basis + 7}="))
                zeilen[i] = f"#{basis + 7}=IFCSHAPEREPRESENTATION(#6,'Body','MappedRepresentation',(#{basis + 9}));"
                neu.append(f"#{basis + 9}=IFCMAPPEDITEM(#{n + 60},#{n + 62});")
            neu += [f"#{n + 60}=IFCREPRESENTATIONMAP(#5,#{n + 61});", f"#{n + 61}=IFCSHAPEREPRESENTATION(#6,'Body','SweptSolid',(#{n + 16}));",
                    f"#{n + 62}=IFCCARTESIANTRANSFORMATIONOPERATOR3D($,$,#3,$,$);"]
        neu += [f"#{n + 70}=IFCCOLOURRGB($,0.5,0.4,0.3);", f"#{n + 71}=IFCSURFACESTYLESHADING(#{n + 70},$);",
                f"#{n + 72}=IFCSURFACESTYLE($,.BOTH.,(#{n + 71}));", f"#{n + 73}=IFCSTYLEDITEM(#{n + 16},(#{n + 72}),$);",
                f"#{n + 74}=IFCSTYLEDITEM(#{n + 46},(#{n + 72}),$);"]
    ein, aus = _ein(tmp_path, "\n".join(zeilen).replace("ENDSEC;\nEND-ISO", "\n".join(neu) + "\nENDSEC;\nEND-ISO"))
    seams.ifc_neutralisieren(ein, aus)
    vorher, nachher, kopie = _teile(ein), _teile(aus), aus.read_text(encoding="ascii")
    assert len(nachher) == 8 and nachher == {i: t for i, t in vorher.items() if i in nachher}
    # Farbe der Wand bleibt; vom Schild bleibt nichts, auch sein Körper und seine Farbe nicht.
    for n in (100, 200, 300, 400):
        assert f"#{n + 73}=IFCSTYLEDITEM(#{n + 16},(#{n + 72})" in kopie
        if was in ("die ganze Form", "die Darstellung", "den Körper", "die Vorlage"):
            continue                                  # dort gehörte der eigene Körper schon im Original niemandem
        assert not [k for k in (30, 31, 32, 46, 47, 48, 74) if f"\n#{n + k}=" in kopie]


@mit_ifc
def test_vom_schild_bleibt_keine_zeile_zurueck(tmp_path):
    haus = _haus()
    # Ein Darstellungsrahmen, den nur ein Schild benutzt, gehört zum Projekt und bleibt.
    haus = haus.replace("#147=IFCSHAPEREPRESENTATION(#6,", "#14=IFCGEOMETRICREPRESENTATIONSUBCONTEXT("
                        "'Body','Model',*,*,*,*,#6,$,.MODEL_VIEW.,$);\n#147=IFCSHAPEREPRESENTATION(#14,")
    ein, aus = _ein(tmp_path, haus)
    seams.ifc_neutralisieren(ein, aus)
    kopie = aus.read_text(encoding="ascii")
    assert "\n#14=IFCGEOMETRICREPRESENTATIONSUBCONTEXT(" in kopie
    assert not [n + k for n in (100, 200, 300, 400) for k in (30, 31, 32, *range(40, 49)) if f"\n#{n + k}=" in kopie]
    assert all(f"\n#{n + k}=" in kopie for n in (100, 200, 300, 400) for k in range(9))


@mit_ifc
def test_der_gemeinsame_versatz_ist_keine_abweichung(tmp_path):
    ein, aus = _ein(tmp_path, _haus(ort=(2_600_012.25, 1_200_034.5)))
    bericht = seams.ifc_neutralisieren(ein, aus)
    assert bericht["ursprung"]["verschoben"] is True
    a, b = _teile(ein), _teile(aus)
    unterschied = {tuple(round(a[i][1][k][3] - t[1][k][3], 3) for k in range(3)) for i, t in b.items()}
    assert len(unterschied) == 1 and max(next(iter(unterschied))) > 2_000_000


LAND = (2_600_012.25, 1_200_034.5)


def _nur_versatz(vorher: dict, nachher: dict) -> bool:
    """Jeder Eckpunkt ist um denselben Betrag gewandert, und zwar weit."""
    unterschied = {tuple(round(a[2][j + k] - b[2][j + k], 2) for k in range(3))
                   for i, b in nachher.items() for a in [vorher[i]] for j in range(0, len(b[2]), 3)}
    return len(unterschied) == 1 and max(next(iter(unterschied))) > 1_000_000


@mit_ifc
@pytest.mark.parametrize("richtung", ["$", "#16", "#17"])
def test_die_oberste_lage_in_2d_behaelt_ihre_richtung(tmp_path, richtung):
    """Gegenlesung R1, M1a: Beim Verschieben ging sie verloren, und das ganze Haus stand verdreht."""
    haus = _haus(ort=LAND).replace("#4=IFCAXIS2PLACEMENT3D(#1,$,$);", (
        f"#4=IFCAXIS2PLACEMENT2D(#15,{richtung});\n#15=IFCCARTESIANPOINT(({LAND[0]},{LAND[1]}));\n"
        "#16=IFCDIRECTION((0.6,0.8));\n#17=IFCDIRECTION((-3.,4.));"))
    ein, aus = _ein(tmp_path, haus)
    assert seams.ifc_neutralisieren(ein, aus)["ursprung"]["verschoben"] is True
    assert _nur_versatz(_teile(ein), _teile(aus))
    assert "2600012" in ein.read_text(encoding="ascii") and "2600012" not in aus.read_text(encoding="ascii")    # auch #1 nicht, das niemand braucht


@mit_ifc
def test_eine_hoehe_die_in_2d_keinen_platz_hat_gibt_keine_kopie(tmp_path):
    """Der Versatz der ersten Datei trägt auch Höhe: Eine Lage in 2D könnte nur ohne ihre Richtung folgen."""
    ein, aus = _ein(tmp_path, _haus(ort=LAND).replace("#4=IFCAXIS2PLACEMENT3D(#1,$,$);", (
        f"#4=IFCAXIS2PLACEMENT2D(#15,#16);\n#15=IFCCARTESIANPOINT(({LAND[0]},{LAND[1]}));\n#16=IFCDIRECTION((0.6,0.8));")))
    versatz = tmp_path / "v.json"
    seams.ifc_neutralisieren(ein, aus, versatz_schreiben=versatz)
    werte = json.loads(versatz.read_text(encoding="utf-8"))
    werte["versatz_m"][2] = 500.0
    versatz.write_text(json.dumps(werte), encoding="utf-8")
    aus.unlink()
    with pytest.raises(seams.SeamError, match="anders als im Original .*Darum wurde keine Kopie geschrieben"):
        seams.ifc_neutralisieren(ein, aus, versatz_lesen=versatz)
    assert not aus.exists()


@mit_ifc
@pytest.mark.parametrize("lage", ["keine", "am Raster", "unter dem Raster"])
def test_was_sich_nicht_mitverschieben_laesst_gibt_keine_kopie(tmp_path, lage):
    """Gegenlesung R1, M1b: Ein Teil ohne eigene Lage blieb stehen, während das Haus wanderte."""
    haus = _haus(ort=LAND).replace("$,$,#103,#118", "$,$,$,#118") if lage == "keine" else _haus(ort=LAND).replace(
        "#103=IFCLOCALPLACEMENT(#10,#102);", "#103=IFCGRIDPLACEMENT(#19,$);\n#19=IFCVIRTUALGRIDINTERSECTION((#20,#21),(0.,0.));\n"
        "#20=IFCGRIDAXIS('1',#22,.T.);\n#21=IFCGRIDAXIS('A',#23,.T.);\n#22=IFCPOLYLINE((#24,#25));\n#23=IFCPOLYLINE((#24,#26));\n"
        "#24=IFCCARTESIANPOINT((0.,0.));\n#25=IFCCARTESIANPOINT((9.,0.));\n#26=IFCCARTESIANPOINT((0.,9.));")
    if lage == "unter dem Raster":
        haus = haus.replace("$,$,#103,#118", "$,$,#27,#118").replace("#24=", "#27=IFCLOCALPLACEMENT(#103,#5);\n#24=")
    ein, aus = _ein(tmp_path, haus)
    with pytest.raises(seams.SeamError, match=r"IfcWall ×1.*Darum wurde keine Kopie geschrieben") as f:
        seams.ifc_neutralisieren(ein, aus)
    assert "2600" not in str(f.value) and [p.name for p in tmp_path.iterdir()] == ["ein.ifc"]


@mit_ifc
@pytest.mark.parametrize("wo", ["die Lage", "die Form"])
def test_platzierungen_im_kreis_halten_den_lauf_nicht_auf(tmp_path, wo):
    """Eine fehlerhafte Datei: Eine Platzierung bezieht sich auf sich selbst. Auch dann endet der Lauf mit einem Satz."""
    haus = _haus(ort=LAND).replace("#103=IFCLOCALPLACEMENT(#10,", "#103=IFCLOCALPLACEMENT(#103,")
    if wo == "die Form":
        haus = haus.replace("IFCCARTESIANPOINT((5.0,0.0));", f"IFCCARTESIANPOINT(({LAND[0]},0.0));")
    ein, aus = _ein(tmp_path, haus)
    with pytest.raises(seams.SeamError, match="Darum wurde keine Kopie geschrieben"):
        seams.ifc_neutralisieren(ein, aus, timeout=60)
    assert not aus.exists()


@mit_ifc
def test_ohne_landeskoordinaten_darf_ein_teil_ohne_lage_bleiben(tmp_path):
    ein, aus = _ein(tmp_path, _haus().replace("$,$,#103,#118", "$,$,$,#118"))
    seams.ifc_neutralisieren(ein, aus)
    vorher, nachher = _teile(ein), _teile(aus)
    assert nachher == {i: t for i, t in vorher.items() if i in nachher}


#: Wo Landeskoordinaten stehen können, ohne mitzuwandern, und was der Satz dazu sagt.
RESTE = {
    "in der Form": "8 Teile tragen Landeskoordinaten in der eigenen Form oder Lage ("
                   "IfcOpeningElement ×4, IfcWall ×4)",
    "ein Teil weit weg": "2 Teile tragen Landeskoordinaten in der eigenen Form oder Lage (IfcOpeningElement ×1, IfcWall ×1)",
}


@mit_ifc
@pytest.mark.parametrize("wo", RESTE)
def test_landeskoordinaten_stehen_in_keiner_kopie(tmp_path, monkeypatch, capsys, wo):
    """Was nicht mitwandert, verriete den Ort: keine Kopie, und der Satz nennt Klasse, Zahl und nächsten Schritt."""
    haus = _haus(ort=LAND)
    if wo == "in der Form":
        for x, y in ((0.0, 0.0), (5.0, 0.0), (5.0, 0.2), (0.0, 0.2)):
            haus = haus.replace(f"IFCCARTESIANPOINT(({x},{y}));", f"IFCCARTESIANPOINT(({x + LAND[0]},{y + LAND[1]}));")
    elif wo == "ein Teil weit weg":                   # das Haus liegt lokal, nur eine Wand in Landeskoordinaten
        haus = _haus().replace("#103=IFCLOCALPLACEMENT(#10,#102);", "#103=IFCLOCALPLACEMENT($,#15);\n"
                               f"#15=IFCAXIS2PLACEMENT3D(#16,$,$);\n#16=IFCCARTESIANPOINT(({LAND[0]},{LAND[1]},0.));")
    ein, aus = _ein(tmp_path, haus)
    werkzeug = _werkzeug(monkeypatch)
    assert werkzeug.main([str(ein), str(aus)]) == werkzeug.GESCHEITERT == 1
    satz = capsys.readouterr().err
    assert RESTE[wo] + ", das verriete den Ort. Darum wurde keine Kopie geschrieben. Im CAD " in satz
    assert satz.endswith("ohne Landeskoordinaten ausgeben.\n") and "2600" not in satz
    assert "diese Teile weglassen oder" in satz
    assert [p.name for p in tmp_path.iterdir()] == ["ein.ifc"]
    # Die bewusste Ausnahme: Die Kopie entsteht, und die Ausgabe sagt, was sie ist.
    assert werkzeug.main([str(ein), str(aus), "--ohne-ursprung"]) == werkzeug.OK
    ausgabe = capsys.readouterr()
    assert "Die Kopie ist NICHT anonym" in ausgabe.err and "Die Kopie ist NICHT anonym" in ausgabe.out and aus.exists()


@mit_ifc
def test_landeskoordinaten_im_rahmen_gehen_dort_weg(tmp_path, monkeypatch, capsys):
    """Der Darstellungsrahmen steht danach auf null, und das Haus bleibt in sich gleich (A1564, vorher keine Kopie)."""
    haus = _haus(ort=LAND).replace(
        "#6=IFCGEOMETRICREPRESENTATIONCONTEXT($,'Model',3,1.E-05,#5,$);",
        f"#6=IFCGEOMETRICREPRESENTATIONCONTEXT($,'Model',3,1.E-05,#15,$);\n#15=IFCAXIS2PLACEMENT3D(#16,$,$);\n"
        f"#16=IFCCARTESIANPOINT(({LAND[0]},{LAND[1]},0.));")
    ein, aus = _ein(tmp_path, haus)
    bericht = seams.ifc_neutralisieren(ein, aus)
    assert any("Darstellungsrahmen" in w and "auf null" in w for w in bericht["warnungen"])
    assert _nur_versatz(_teile(ein), _teile(aus)) and len(_teile(aus)) == 8       # nur das Schild geht, wie sonst auch
    assert "2600012" not in aus.read_text(encoding="ascii") and "1200034" not in aus.read_text(encoding="ascii")
    # Die bewusste Ausnahme bleibt: ohne Verschieben steht der Rahmen noch da, und die Ausgabe sagt, was die Kopie ist.
    werkzeug = _werkzeug(monkeypatch)
    assert werkzeug.main([str(ein), str(tmp_path / "ohne.ifc"), "--ohne-ursprung"]) == werkzeug.OK
    ausgabe = capsys.readouterr()
    assert "Die Kopie ist NICHT anonym" in ausgabe.err and "Die Kopie ist NICHT anonym" in ausgabe.out
    # Trägt nur der Rahmen die Zahlen und nicht das Haus, gilt dasselbe.
    nur_rahmen = haus.replace(f"#1=IFCCARTESIANPOINT(({LAND[0]},{LAND[1]},0.));", "#1=IFCCARTESIANPOINT((0.,0.,0.));")
    assert nur_rahmen != haus
    ein.write_text(nur_rahmen, encoding="ascii")
    assert werkzeug.main([str(ein), str(tmp_path / "ohne2.ifc"), "--ohne-ursprung"]) == werkzeug.OK
    assert "Die Kopie ist NICHT anonym" in capsys.readouterr().err


@mit_ifc
def test_eigene_namen_an_form_und_darstellung_weisen_die_kopie_nicht_ab(tmp_path):
    """Gegenlesung R1, M2: Getilgter Text in einer Unterzeile galt als andere Form."""
    haus = _haus().replace("IFCSHAPEREPRESENTATION(#6,'Body'", f"IFCSHAPEREPRESENTATION(#6,'{GEHEIM}'").replace(
        "IFCPRODUCTDEFINITIONSHAPE($,$", f"IFCPRODUCTDEFINITIONSHAPE('{GEHEIM}','{GEHEIM}'")
    ein, aus = _ein(tmp_path, haus)
    seams.ifc_neutralisieren(ein, aus)
    vorher, nachher = _teile(ein), _teile(aus)
    assert len(nachher) == 8 and nachher == {i: t for i, t in vorher.items() if i in nachher}
    assert GEHEIM not in aus.read_text(encoding="ascii")


# ============================================================ der eigene Vergleich vor dem Schreiben

#: Was in der Kopie schiefgehen könnte, als Eingriff kurz vor dem Schreiben, und wen der Satz nennt.
FEHLER = {
    "Wand verdreht": ("m.by_id(102).RefDirection = None", "2 Teile", "IfcOpeningElement ×1, IfcWall ×1"),
    "Richtung gelöscht": ("m.remove(m.by_id(200))", "2 Teile", "IfcOpeningElement ×1, IfcWall ×1"),
    "Wand verschoben": ("m.by_id(301).Coordinates = (18.0, 4.001, 0.0)", "2 Teile", "IfcOpeningElement ×1, IfcWall ×1"),
    "Öffnung verschoben": ("m.by_id(105).Location = m.by_id(101)", "1 Teil", "IfcOpeningElement ×1"),
    "Wand kürzer": ("m.by_id(111).Coordinates = (4.99, 0.0)", "1 Teil", "IfcWall ×1"),
    "Wand niedriger": ("m.by_id(116).Depth = 2.4", "1 Teil", "IfcWall ×1"),
    # Jeder Umriss trägt einen Namen, der getilgt wird; nur bei einem ändert sich auch die Form.
    "Umriss vertauscht": ("m.by_id(215).OuterCurve = m.by_id(224)", "1 Teil", "IfcWall ×1"),
    # Aufzählungen bestimmen die Form mit (Gegenlesung R1, B1).
    "Abziehen wird Vereinen": ("m.by_id(127).Items[0].Operator = 'UNION'", "1 Teil", "IfcOpeningElement ×1"),
    "Form weg": ("m.by_id(104).Representation = None", "1 Teil", "IfcWall ×1"),
    "Lage weg": ("m.by_id(104).ObjectPlacement = None", "1 Teil", "IfcWall ×1"),
    "Körper aus der Darstellung": ("m.by_id(117).Items = [m.by_id(126)]", "1 Teil", "IfcWall ×1"),
    "Öffnung schneidet nicht mehr": ("m.remove(m.by_id(108))", "1 Teil", "IfcWall ×1"),
    "Geschoss verschoben": ("m.by_id(1).Coordinates = (1.0, 0.0, 0.0)", "9 Teile",
                            "IfcBuildingStorey ×1, IfcOpeningElement ×4, IfcWall ×4"),
}


def _mit_eingriff(eingriff: str):
    """Der echte Runner im eigenen Prozess; nur das Schreiben greift vorher einmal daneben."""
    vorspann = (
        "import sys, ifcopenshell\nfrom pathlib import Path\nrunner = Path(sys.argv[1])\n"
        "sys.path.insert(0, str(runner.parent))\nimport ifc_neutral_runner as r\n"
        "echt = ifcopenshell.file.write\n"
        f"def daneben(m, *a, **k):\n    {eingriff}\n    return echt(m, *a, **k)\n"
        "ifcopenshell.file.write = daneben\nsys.exit(r.main(sys.argv[2:]))\n")

    def starte(cmd, frist):
        return subprocess.run([str(cmd[0]), "-c", vorspann, *map(str, cmd[1:])], capture_output=True, text=True,
                              timeout=frist, check=False)
    return starte


@mit_ifc
@pytest.mark.parametrize("fall", FEHLER)
def test_steht_etwas_anders_gibt_es_keine_kopie(tmp_path, fall):
    eingriff, wieviel, wer = FEHLER[fall]
    haus = _haus()
    if fall == "Abziehen wird Vereinen":
        haus = haus.replace("'SweptSolid',(#126));", "'CSG',(#29));\n#29=IFCBOOLEANRESULT(.DIFFERENCE.,#126,#116);")
    ein, aus = _ein(tmp_path, haus)
    with pytest.raises(seams.SeamError) as f:
        seams.ifc_neutralisieren(ein, aus, _starte=_mit_eingriff(eingriff))
    satz = str(f.value)
    assert f"{wieviel} " in satz and f"({wer})" in satz
    assert satz.endswith("in der Kopie anders als im Original " + f"({wer}). Darum wurde keine Kopie geschrieben.")
    assert GEHEIM not in satz and str(tmp_path) not in satz
    assert [p.name for p in tmp_path.iterdir()] == ["ein.ifc"]


@mit_ifc
def test_eine_andere_einheit_sagt_der_satz_ohne_bauteil(tmp_path):
    ein, aus = _ein(tmp_path, _haus())
    with pytest.raises(seams.SeamError, match="Einheiten oder Achsen der Kopie weichen vom Original ab"):
        seams.ifc_neutralisieren(ein, aus, _starte=_mit_eingriff("m.by_id(7).Prefix = 'MILLI'"))
    ein.write_text(_haus().replace("$,.METRE.", ".MILLI.,.METRE."), encoding="ascii")
    with pytest.raises(seams.SeamError, match="Einheiten oder Achsen"):
        seams.ifc_neutralisieren(ein, aus, _starte=_mit_eingriff("m.by_id(7).Prefix = 'CENTI'"))
    assert not aus.exists()


@mit_ifc
def test_eine_fruehere_kopie_und_die_versatzdatei_bleiben_unberuehrt(tmp_path):
    ein, aus = _ein(tmp_path, _haus(ort=(2_600_012.25, 1_200_034.5)))
    aus.write_text("frueher", encoding="ascii")
    versatz = tmp_path / "v.json"
    with pytest.raises(seams.SeamError, match="keine Kopie geschrieben"):
        seams.ifc_neutralisieren(ein, aus, ueberschreiben=True, versatz_schreiben=versatz,
                                 _starte=_mit_eingriff("m.by_id(102).RefDirection = None"))
    assert aus.read_text(encoding="ascii") == "frueher"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["aus.ifc", "ein.ifc"]
    assert seams.ifc_neutralisieren(ein, aus, ueberschreiben=True, versatz_schreiben=versatz)["ursprung"]["versatz_geschrieben"]
    assert versatz.exists() and "frueher" not in aus.read_text(encoding="ascii")


@mit_ifc
def test_ein_falscher_versatz_faellt_auf(tmp_path):
    ein, aus = _ein(tmp_path, _haus(ort=(2_600_012.25, 1_200_034.5)))
    eingriff = "p = m.by_id(10).RelativePlacement.Location; p.Coordinates = (p.Coordinates[0] + 0.01, *p.Coordinates[1:])"
    with pytest.raises(seams.SeamError, match="9 Teile stehen oder sind"):
        seams.ifc_neutralisieren(ein, aus, _starte=_mit_eingriff(eingriff))
    assert not aus.exists()


def _werkzeug(monkeypatch):
    spec = importlib.util.spec_from_file_location("a1526_werkzeug", WURZEL / "tools" / "ifc_neutralisieren.py")
    werkzeug = importlib.util.module_from_spec(spec)
    monkeypatch.setattr(sys, "path", list(sys.path))
    spec.loader.exec_module(werkzeug)
    return werkzeug


@mit_ifc
@pytest.mark.parametrize("wann", ["beim Schreiben", "bei der letzten Prüfung"])
@pytest.mark.parametrize("frueher", [False, True])
def test_nach_einem_absturz_liegt_keine_halbe_kopie_da(tmp_path, monkeypatch, capsys, frueher, wann):
    """Der Lauf bricht hart ab, nachdem die vorläufige Datei geschrieben ist: Selbst aufräumen kann er nicht mehr."""
    werkzeug = _werkzeug(monkeypatch)
    ein, aus = _ein(tmp_path, _haus())
    fremd = tmp_path / ".aus.ungeprueft-1.ifc"
    fremd.write_text("ein anderer Lauf", encoding="ascii")
    if frueher:
        aus.write_text("frueher", encoding="ascii")
    absturz = _mit_eingriff("import os; echt(m, *a, **k); os._exit(134)" if wann == "beim Schreiben"
                            else "import os; r.restpruefung = lambda *_a: os._exit(134)")
    monkeypatch.setattr(werkzeug.seams, "ifc_neutralisieren", functools.partial(seams.ifc_neutralisieren, _starte=absturz))
    assert werkzeug.main([str(ein), str(aus), "--ueberschreiben"]) == werkzeug.GESCHEITERT
    satz = capsys.readouterr().err
    assert "Code 134" in satz and satz.endswith(". Es wurde keine Kopie geschrieben.\n")
    assert {p.name for p in tmp_path.iterdir()} == {"ein.ifc", fremd.name, *(["aus.ifc"] if frueher else [])}
    assert not frueher or aus.read_text(encoding="ascii") == "frueher"


def test_das_werkzeug_endet_mit_1_und_sagt_den_satz(tmp_path, monkeypatch, capsys):
    werkzeug = _werkzeug(monkeypatch)
    ein, aus = _ein(tmp_path, "x")

    def nein(*_a, **_k):
        raise seams.SeamError("1 Teil steht oder ist in der Kopie anders. Darum wurde keine Kopie geschrieben.")
    monkeypatch.setattr(werkzeug.seams, "ifc_neutralisieren", nein)
    assert werkzeug.main([str(ein), str(aus)]) == werkzeug.GESCHEITERT == 1
    assert capsys.readouterr().err.count("keine Kopie geschrieben") == 1
    assert "anders als im Original" in " ".join(werkzeug.__doc__.split())
