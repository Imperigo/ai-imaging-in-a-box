"""A1566: Keine ausgegebene Kopie enthält eine Zahl, die den Ort verrät. Geprüft wird ihr fertiger Text."""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import pytest

from aiimaging import seams

WURZEL = Path(__file__).resolve().parents[1]
PRUEFER = WURZEL / "src" / "aiimaging" / "runners" / "ort_pruefen.py"
WERKZEUG = WURZEL / "tools" / "ifc_neutralisieren.py"
OST, NORD = 2_600_012.25, 1_200_034.5
KEINE_KOPIE = "Darum wurde keine Kopie geschrieben"


def _ifc_python():
    try:
        return seams.finde_ifc_python()
    except seams.SeamError:
        return None


mit_ifc = pytest.mark.skipif(_ifc_python() is None, reason="kein .venv-ifc auf diesem Gerät")


def _haus(*mehr: str, mm: bool = False, gelaende: str = "", ort=(0.0, 0.0), rahmen: str = "#3", grundstueck: str = "$,$,$,$,$",
          extra_inhalt: str = "") -> str:
    """Eine Wand am Ursprung, dazu ein Gelände mit der Form ``gelaende`` (Zeilen ab #60, die Form ist #60)."""
    k = 1000.0 if mm else 1.0
    z = ["#1=IFCCARTESIANPOINT((0.,0.,0.));", f"#2=IFCCARTESIANPOINT(({ort[0]},{ort[1]},0.));", "#3=IFCAXIS2PLACEMENT3D(#1,$,$);",
         "#4=IFCAXIS2PLACEMENT3D(#2,$,$);", "#5=IFCDIRECTION((0.,0.,1.));",
         f"#6=IFCGEOMETRICREPRESENTATIONCONTEXT($,'Model',3,1.E-05,{rahmen},$);",
         f"#7=IFCSIUNIT(*,.LENGTHUNIT.,{'.MILLI.' if mm else '$'},.METRE.);", "#8=IFCUNITASSIGNMENT((#7));",
         f"#9=IFCPROJECT('{0:022d}',$,'P',$,$,$,$,(#6),#8);", "#10=IFCLOCALPLACEMENT($,#4);",
         f"#11=IFCSITE('{1:022d}',$,'S',$,$,#10,$,$,.ELEMENT.,{grundstueck});",
         f"#12=IFCBUILDINGSTOREY('{2:022d}',$,'EG',$,$,#10,$,$,.ELEMENT.,0.);",
         f"#13=IFCRELAGGREGATES('{3:022d}',$,$,$,#9,(#11));", f"#14=IFCRELAGGREGATES('{4:022d}',$,$,$,#11,(#12));",
         f"#20=IFCRECTANGLEPROFILEDEF(.AREA.,$,$,{5 * k},{0.3 * k});", f"#21=IFCEXTRUDEDAREASOLID(#20,#3,#5,{2.5 * k});",
         "#22=IFCSHAPEREPRESENTATION(#6,'Body','SweptSolid',(#21));", "#23=IFCPRODUCTDEFINITIONSHAPE($,$,(#22));",
         "#24=IFCLOCALPLACEMENT(#10,#3);", f"#25=IFCWALL('{5:022d}',$,'W',$,$,#24,#23,$,$);",
         f"#26=IFCRELCONTAINEDINSPATIALSTRUCTURE('{6:022d}',$,$,$,(#25{',#50' if gelaende else ''}{extra_inhalt}),#12);"]
    if gelaende:
        art = "Curve3D" if "CURVE" in gelaende else "Tessellation"
        z += [f"#50=IFCGEOGRAPHICELEMENT('{7:022d}',$,'G',$,$,#24,#51,$,.TERRAIN.);", "#51=IFCPRODUCTDEFINITIONSHAPE($,$,(#52));",
              f"#52=IFCSHAPEREPRESENTATION(#6,'{'Axis' if 'CURVE' in gelaende else 'Body'}','{art}',(#60));", gelaende]
    return ("ISO-10303-21;\nHEADER;\nFILE_DESCRIPTION(('ViewDefinition [CoordinationView]'),'2;1');\n"
            "FILE_NAME('m.ifc','2026-12-23T06:00:00',(''),(''),'','','');\nFILE_SCHEMA(('IFC4'));\nENDSEC;\nDATA;\n"
            + "\n".join([*z, *mehr]) + "\nENDSEC;\nEND-ISO-10303-21;\n")


def _satz(*eigenschaften: str, art: str = "IFCPROPERTYSET") -> str:
    """Ein Satz Eigenschaften an der Wand."""
    zeilen = [f"#{80 + i}={e};" for i, e in enumerate(eigenschaften)]
    liste = ",".join(f"#{80 + i}" for i in range(len(eigenschaften)))
    kopf = f"$,({liste})" if art == "IFCPROPERTYSET" else f"$,$,({liste})"
    return "\n".join([*zeilen, f"#70={art}('{8:022d}',$,'Masse',{kopf});", f"#71=IFCRELDEFINESBYPROPERTIES('{9:022d}',$,$,$,(#25),#70);"])


def _zweiter_satz(*eigenschaften: str) -> str:
    """Ein weiterer Satz an derselben Wand."""
    text = _satz(*eigenschaften)
    for alt, neu in (("#8", "#18"), ("#70", "#170"), ("#71", "#171"), (f"{8:022d}", f"{18:022d}"), (f"{9:022d}", f"{19:022d}")):
        text = text.replace(alt, neu)
    return text


def _wert(name: str, wert: str) -> str:
    return f"IFCPROPERTYSINGLEVALUE('{name}',$,{wert},$)"


def _netz(form: str, k: float, von=(OST, NORD)) -> str:
    ecken = [(0, 0, 0), (20, 0, 1), (20, 20, 0), (0, 20, 1)]
    p3 = ",".join(f"({(von[0] + x) * k},{(von[1] + y) * k},{z * k:.1f})" for x, y, z in ecken)
    p2 = ",".join(f"({(von[0] + x) * k},{(von[1] + y) * k})" for x, y, _ in ecken)
    return {
        "dreiecke": f"#60=IFCTRIANGULATEDFACESET(#61,$,.F.,((1,2,3),(1,3,4)),$);\n#61=IFCCARTESIANPOINTLIST3D(({p3}));",
        "vielecke": f"#60=IFCPOLYGONALFACESET(#61,.F.,(#62,#63),$);\n#61=IFCCARTESIANPOINTLIST3D(({p3}));\n"
                    "#62=IFCINDEXEDPOLYGONALFACE((1,2,3));\n#63=IFCINDEXEDPOLYGONALFACE((1,3,4));",
        "kurve": f"#60=IFCINDEXEDPOLYCURVE(#61,$,.F.);\n#61=IFCCARTESIANPOINTLIST3D(({p3}));",
        "kurve2d": f"#60=IFCINDEXEDPOLYCURVE(#61,$,.F.);\n#61=IFCCARTESIANPOINTLIST2D(({p2}));",
    }[form]


def _ein(tmp_path, inhalt: str) -> tuple[Path, Path]:
    ein, aus = tmp_path / "ein.ifc", tmp_path / "aus.ifc"
    ein.write_text(inhalt, encoding="ascii")
    return ein, aus


def _pruefer(datei) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-I", "-S", str(PRUEFER), str(datei)], capture_output=True, text=True, check=False)


def _verschweigt(satz: str) -> bool:
    """Der Satz nennt den Ort nicht."""
    return not re.search(r"2600|1200|600012|200034|46\.9|7\.4", satz)


# ============================================================ Satz 1: keine Kopie, die den Ort nennt


@mit_ifc
@pytest.mark.parametrize("mm", [False, True])
@pytest.mark.parametrize("form", ["dreiecke", "vielecke", "kurve", "kurve2d"])
def test_ein_gelaende_in_punktlisten_gibt_keine_kopie(tmp_path, form, mm):
    """Der Fund der Gegenlesung: Das Haus liegt am Ursprung, nur das Gelände trägt Landeskoordinaten."""
    ein, aus = _ein(tmp_path, _haus(mm=mm, gelaende=_netz(form, 1000.0 if mm else 1.0)))
    with pytest.raises(seams.SeamError, match=KEINE_KOPIE) as f:
        seams.ifc_neutralisieren(ein, aus)
    assert re.search(r"Ifc\w+ ×\d", str(f.value)) and _verschweigt(str(f.value))
    assert [p.name for p in tmp_path.iterdir()] == ["ein.ifc"]
    werkzeug = subprocess.run([sys.executable, str(WERKZEUG), str(ein), str(aus)], capture_output=True, text=True, check=False)
    assert werkzeug.returncode != 0 and not aus.exists()


@mit_ifc
def test_ein_rahmen_in_landeskoordinaten_steht_in_der_kopie_auf_null(tmp_path):
    """Bis A1564 gab es hier keine Kopie."""
    ein, aus = _ein(tmp_path, _haus(f"#60=IFCCARTESIANPOINT(({OST},{NORD},0.));", "#61=IFCAXIS2PLACEMENT3D(#60,$,$);", rahmen="#61"))
    seams.ifc_neutralisieren(ein, aus)
    assert _verschweigt(aus.read_text(encoding="ascii").partition("DATA;")[2]) and _pruefer(aus).returncode == 0


@mit_ifc
def test_ein_gitter_in_landeskoordinaten_gibt_keine_kopie(tmp_path):
    mehr = [f"#60=IFCCARTESIANPOINT(({OST},{NORD}));", "#61=IFCCARTESIANPOINT((0.,0.));", "#62=IFCPOLYLINE((#60,#61));",
            "#63=IFCGRIDAXIS('A',#62,.T.);", "#64=IFCGRIDAXIS('1',#62,.T.);", f"#65=IFCGRID('{7:022d}',$,'R',$,$,#24,$,(#63),(#64),$,$);"]
    ein, aus = _ein(tmp_path, _haus(*mehr, extra_inhalt=",#65"))
    with pytest.raises(seams.SeamError, match=KEINE_KOPIE) as f:
        seams.ifc_neutralisieren(ein, aus)
    assert _verschweigt(str(f.value)) and not aus.exists()


EIGENSCHAFTEN = {
    "real": (_wert("a", f"IFCREAL({OST})"), _wert("b", f"IFCREAL({NORD})")),
    "laenge": (_wert("a", f"IFCLENGTHMEASURE({OST})"), _wert("b", f"IFCLENGTHMEASURE({NORD})")),
    "alt": (_wert("a", "IFCREAL(600012.25)"), _wert("b", "IFCREAL(200034.5)")),
    "ganz": (_wert("a", "IFCINTEGER(2600012)"), _wert("b", "IFCINTEGER(1200034)")),
    "grad": (_wert("a", "IFCREAL(46.951082)"), _wert("b", "IFCREAL(7.438632)")),
    "winkel": (_wert("a", "IFCCOMPOUNDPLANEANGLEMEASURE((46,57,3))"),),
    "nur ost": (_wert("a", "IFCREAL(2600012.)"),),
    "nur nord": (_wert("a", f"IFCLENGTHMEASURE({NORD})"),),
    "mit kennung": (_wert("a", "IFCINTEGER(2600012)"), _wert("b", "IFCINTEGER(1200034)"), _wert("c", "IFCINTEGER(4711815)")),
    "alt rund": (_wert("a", "IFCREAL(600012.)"), _wert("b", "IFCREAL(200034.)")),
    "alt ganz": (_wert("a", "IFCINTEGER(600012)"), _wert("b", "IFCINTEGER(200034)")),
    "utm rund": (_wert("a", "IFCLENGTHMEASURE(465123.)"), _wert("b", "IFCLENGTHMEASURE(5247456.)")),
    "grad grob": (_wert("a", "IFCREAL(46.951)"), _wert("b", "IFCREAL(7.438)")),
}


@mit_ifc
@pytest.mark.parametrize("ort", [(0.0, 0.0), (OST, NORD)])
@pytest.mark.parametrize("was", EIGENSCHAFTEN)
def test_eigenschaften_nennen_den_ort_in_keiner_kopie(tmp_path, was, ort):
    """Die Angabe fällt weg wie jede, die etwas verrät. Die Dicke daneben bleibt, wo der Satz bleibt."""
    ein, aus = _ein(tmp_path, _haus(_satz(*EIGENSCHAFTEN[was], _wert("d", "IFCREAL(0.31)")), ort=ort))
    assert _pruefer(ein).returncode == 3
    seams.ifc_neutralisieren(ein, aus)
    text = aus.read_text(encoding="ascii")
    assert not re.search(r"26000|12000|600012|200034|465123|5247456|46\.95|7\.438|\(46,57", text) and "IFCREAL(0.31" in text
    assert _pruefer(aus).returncode == 0


@mit_ifc
@pytest.mark.parametrize("was", ["real", "ganz", "alt", "alt ganz", "utm rund", "grad"])
def test_auf_zwei_saetze_verteilt_bleibt_der_ort_auch_nicht(tmp_path, was):
    eins, zwei = EIGENSCHAFTEN[was]
    ein, aus = _ein(tmp_path, _haus(_satz(eins, _wert("d", "IFCREAL(0.31)")), _zweiter_satz(zwei)))
    assert _pruefer(ein).returncode == 3
    seams.ifc_neutralisieren(ein, aus)
    text = aus.read_text(encoding="ascii")
    assert not re.search(r"26000|12000|600012|200034|465123|5247456|46\.95|7\.438", text) and "IFCREAL(0.31" in text


@mit_ifc
@pytest.mark.parametrize("wert", ["IFCINTEGER(2600012)", "IFCREAL(600012.)"])
def test_liegt_das_haus_dort_genuegt_eine_einzelne_zahl(tmp_path, wert):
    """Für sich könnte sie eine Kennung sein. Das Original sagt aber, dass sein Haus genau dort steht."""
    ein, aus = _ein(tmp_path, _haus(_satz(_wert("a", wert), _wert("d", "IFCREAL(0.31)")), ort=(OST, NORD)))
    seams.ifc_neutralisieren(ein, aus)
    text = aus.read_text(encoding="ascii")
    assert "600012" not in text and "IFCREAL(0.31" in text


@mit_ifc
def test_meter_in_einer_millimeterdatei_nennen_den_ort_auch(tmp_path):
    """Manche Programme schreiben die Lage in Meter, obwohl die Datei in Millimeter steht."""
    ein, aus = _ein(tmp_path, _haus(_satz(*EIGENSCHAFTEN["laenge"]), mm=True))
    seams.ifc_neutralisieren(ein, aus)
    assert "26000" not in aus.read_text(encoding="ascii")


@mit_ifc
def test_kennungen_wie_ein_ort_weisen_die_datei_nicht_ab(tmp_path):
    """Zwei ganze Zahlen wie Ost und Nord sind von Landeskoordinaten nicht zu unterscheiden: Sie dürfen fehlen, der Rest nicht."""
    ein, aus = _ein(tmp_path, _haus(_satz(_wert("a", "IFCINTEGER(2600012)"), _wert("b", "IFCINTEGER(1200034)"), _wert("d", "IFCINTEGER(76123456)"))))
    seams.ifc_neutralisieren(ein, aus)
    assert "IFCINTEGER(76123456)" in aus.read_text(encoding="ascii")


@mit_ifc
def test_mengen_nennen_den_ort_in_keiner_kopie(tmp_path):
    satz = _satz(f"IFCQUANTITYLENGTH('x',$,$,{OST},$)", "IFCQUANTITYLENGTH('l',$,$,5.25,$)", art="IFCELEMENTQUANTITY")
    ein, aus = _ein(tmp_path, _haus(satz, ort=(OST, NORD)))
    seams.ifc_neutralisieren(ein, aus)
    text = aus.read_text(encoding="ascii")
    assert "26000" not in text and "5.25" in text


@mit_ifc
@pytest.mark.parametrize("eingriff", [
    "m.create_entity('IfcMapConversion', m.by_type('IfcGeometricRepresentationContext')[0], "
    "m.create_entity('IfcProjectedCRS', 'Lokal'), 2600012.25, 1200034.5, 0.)",
    "m.by_type('IfcSite')[0].RefLatitude = (46, 57, 3)",
    "m.create_entity('IfcCartesianPointList2D', ((2600012.25, 1200034.5), (0., 0.)))",
    "p = m.by_type('IfcCartesianPoint')[-1]; p.Coordinates = (0., 2600012.25, 0.)",
    "p = [m.create_entity('IfcPropertySingleValue', n, None, m.create_entity('IfcReal', w), None) for n, w in (('a', 2600012.25), ('b', 1200034.5))]; "
    "m.create_entity('IfcPropertySet', 'x' * 22, None, 'M', None, p)",
])
def test_was_die_kopie_noch_nennt_faellt_am_fertigen_text_auf(tmp_path, eingriff):
    """Gleich wodurch es hineinkommt: kurz vor dem Schreiben von Hand hineingesetzt, das Haus liegt am Ursprung."""
    def starte(cmd, frist):
        quelle = ("import sys; sys.path.insert(0, sys.argv.pop(1)); import ifcopenshell, ifc_neutral_runner as r\n"
                  "echt = ifcopenshell.file.write\n"
                  f"def write(m, *a, **k):\n    {eingriff}\n    return echt(m, *a, **k)\n"
                  "ifcopenshell.file.write = write\nsys.exit(r.main(sys.argv[1:]))\n")
        return subprocess.run([str(cmd[0]), "-c", quelle, str(Path(cmd[1]).parent), *map(str, cmd[2:])], capture_output=True,
                              text=True, timeout=frist, check=False)

    ein, aus = _ein(tmp_path, _haus())
    with pytest.raises(seams.SeamError, match=KEINE_KOPIE) as f:
        seams.ifc_neutralisieren(ein, aus, _starte=starte)
    assert _verschweigt(str(f.value)) and [p.name for p in tmp_path.iterdir()] == ["ein.ifc"]


@mit_ifc
def test_ein_verwaistes_netz_haelt_die_kopie_nicht_auf(tmp_path):
    """Eine Punktliste, auf die nichts zeigt, geht weg wie ein einzelner Punkt."""
    ein, aus = _ein(tmp_path, _haus(f"#90=IFCCARTESIANPOINTLIST3D((({OST},{NORD},0.),(0.,0.,0.)));"))
    seams.ifc_neutralisieren(ein, aus)
    assert "POINTLIST" not in aus.read_text(encoding="ascii") and _pruefer(aus).returncode == 0


@mit_ifc
@pytest.mark.parametrize("mm", [False, True])
@pytest.mark.parametrize("form", ["dreiecke", "kurve"])
@pytest.mark.parametrize("weitere", [0, 3])
def test_der_satz_nennt_nur_was_landeskoordinaten_traegt(tmp_path, form, weitere, mm):
    """Gegenlesung M4: nur das Gelände, nicht die Wände. Auch wenn mehr Gelände als Haus da ist."""
    mehr = [f"#{100 + i}=IFCGEOGRAPHICELEMENT('{20 + i:022d}',$,'G',$,$,#24,#51,$,.TERRAIN.);" for i in range(weitere)]
    ein, aus = _ein(tmp_path, _haus(*mehr, mm=mm, gelaende=_netz(form, 1000.0 if mm else 1.0), extra_inhalt="".join(f",#{100 + i}" for i in range(weitere))))
    with pytest.raises(seams.SeamError, match=KEINE_KOPIE) as f:
        seams.ifc_neutralisieren(ein, aus)
    assert "Landeskoordinaten in der eigenen Form" in str(f.value) and "IfcWall" not in str(f.value)
    assert f"(IfcGeographicElement ×{1 + weitere})" in str(f.value)


@mit_ifc
@pytest.mark.parametrize("wo", ["lage", "form"])
@pytest.mark.parametrize("km", [9, 11, 200])
def test_ein_verirrtes_teil_heisst_nicht_landeskoordinaten(tmp_path, km, wo):
    """Gegenlesung M5: Ein Teil über 10 km weg bleibt eine Absage, aber der Satz behauptet nicht mehr, als er weiss."""
    lage, form = ("#91", "#3") if wo == "lage" else ("#3", "#91")
    saeule = [f"#90=IFCCARTESIANPOINT(({km * 1000}.,0.,0.));", "#91=IFCAXIS2PLACEMENT3D(#90,$,$);", f"#92=IFCEXTRUDEDAREASOLID(#20,{form},#5,3.);",
              "#93=IFCSHAPEREPRESENTATION(#6,'Body','SweptSolid',(#92));", "#94=IFCPRODUCTDEFINITIONSHAPE($,$,(#93));",
              f"#95=IFCLOCALPLACEMENT(#10,{lage});", f"#96=IFCCOLUMN('{30:022d}',$,'F',$,$,#95,#94,$,$);",
              *(f"#{97 + i}=IFCWALL('{31 + i:022d}',$,'W',$,$,#24,#23,$,$);" for i in range(2))]
    ein, aus = _ein(tmp_path, _haus(*saeule, extra_inhalt=",#96,#97,#98"))
    if km < 10:
        seams.ifc_neutralisieren(ein, aus)
        assert _pruefer(aus).returncode == 0
        return
    with pytest.raises(seams.SeamError, match=r"1 Teil liegt mehr als 10 km weit weg vom Haus \(IfcColumn ×1\)\. Vielleicht .*Im CAD") as f:
        seams.ifc_neutralisieren(ein, aus)
    assert "trägt Landeskoordinaten" not in str(f.value) and KEINE_KOPIE in str(f.value) and not aus.exists()


# ============================================================ Satz 2: gewöhnliche grosse Zahlen


GEWOEHNLICH = {
    "hoehe": dict(mehr=(_satz(_wert("h", "IFCLENGTHMEASURE(1560.5)"), _wert("k", "IFCREAL(2061.75)")),)),
    "achse in mm": dict(mm=True, gelaende="#60=IFCINDEXEDPOLYCURVE(#61,$,.F.);\n#61=IFCCARTESIANPOINTLIST3D(((0.,0.,0.),(185000.,0.,0.)));"),
    "kennung": dict(mehr=(_satz(_wert("a", "IFCINTEGER(1234567)"), _wert("b", "IFCINTEGER(998877)"), _wert("c", "IFCINTEGER(4711815)"),
                                _wert("d", "IFCINTEGER(76123456)")),)),
    "einzelne kennung": dict(mehr=(_satz(_wert("a", "IFCINTEGER(2600012)"), _wert("b", "IFCREAL(0.31)")),)),
    "menge": dict(mehr=(_satz(f"IFCQUANTITYAREA('a',$,$,{OST},$)", f"IFCQUANTITYVOLUME('v',$,$,{NORD},$)", art="IFCELEMENTQUANTITY"),)),
    "flaeche in mm2": dict(mm=True, mehr=(_satz(_wert("a", "IFCAREAMEASURE(2600012.25)"), _wert("b", "IFCAREAMEASURE(1200034.5)")),)),
    "masse in mm": dict(mm=True, mehr=(_satz(_wert("a", "IFCLENGTHMEASURE(683000.)"), _wert("b", "IFCLENGTHMEASURE(247000.)")),)),
    "zeitstempel": dict(mehr=(_satz(_wert("a", "IFCTIMESTAMP(1766470000)"), _wert("b", "IFCINTEGER(1766470000)")),)),
    "festigkeit": dict(mehr=(_satz(_wert("a", "IFCPRESSUREMEASURE(2600012.25)"), _wert("b", "IFCMODULUSOFELASTICITYMEASURE(1200034.5)")),)),
    "verhaeltnis": dict(mehr=(_satz(_wert("a", "IFCREAL(46.95)"), _wert("b", "IFCREAL(7.44)")),)),
}


@mit_ifc
@pytest.mark.parametrize("was", GEWOEHNLICH)
def test_gewoehnliche_grosse_zahlen_bleiben_stehen(tmp_path, was):
    fall = dict(GEWOEHNLICH[was])
    ein, aus = _ein(tmp_path, _haus(*fall.pop("mehr", ()), **fall))
    assert _pruefer(ein).returncode == 0
    seams.ifc_neutralisieren(ein, aus)
    zahlen = [re.findall(r"=IFC(?:PROPERTYSINGLEVALUE|QUANTITY\w+|CARTESIANPOINTLIST3D)\(", p.read_text(encoding="ascii")) for p in (ein, aus)]
    assert zahlen[0] == zahlen[1] and _pruefer(aus).returncode == 0


# ============================================================ Satz 3: der Prüfer für sich


@pytest.mark.parametrize("inhalt, klasse", [
    (_haus(gelaende=_netz("dreiecke", 1.0)), "IfcCartesianPointList3D ×8"),
    (_haus(gelaende=_netz("dreiecke", 1000.0), mm=True), "IfcCartesianPointList3D ×8"),
    (_haus(ort=(OST, NORD)), "IfcCartesianPoint ×2"),
    (_haus(grundstueck="(46,57,3),(7,26,19),$,$,$"), "IfcSite ×2"),
    (_haus(_satz(*EIGENSCHAFTEN["alt"])), "IfcPropertySingleValue ×2"),
    (_haus("#90=IFCMAPCONVERSION(#6,#91,2600012.25,1200034.5,0.,$,$,$);", "#91=IFCPROJECTEDCRS('x',$,$,$,$,$,$);"), "IfcMapConversion ×2"),
    (_haus(_satz(_wert("a", "IFCLABEL('E 2''600''012 / N 1''200''034')"))), "IfcPropertySingleValue ×1"),
])
def test_der_pruefer_nennt_klasse_und_anzahl(tmp_path, inhalt, klasse):
    ein, _aus = _ein(tmp_path, inhalt)
    r = _pruefer(ein)
    assert r.returncode == 3 and klasse in r.stdout and "NICHT WEITERGEBEN" in r.stdout and not r.stderr
    assert _verschweigt(r.stdout) and "ein.ifc" not in r.stdout and str(tmp_path) not in r.stdout


def test_der_pruefer_sagt_gut_und_liest_ueber_zeilen_hinweg(tmp_path):
    ein, _aus = _ein(tmp_path, _haus())
    r = _pruefer(ein)
    assert (r.returncode, r.stdout.strip()) == (0, "gut")
    ein.write_text(_haus(gelaende=_netz("dreiecke", 1.0)).replace("),(", "),\n  (").replace("=IFC", " = Ifc"), encoding="ascii")
    assert "IfcCartesianPointList3D ×8" in _pruefer(ein).stdout


@pytest.mark.parametrize("inhalt", ["", "kein IFC", _haus()[:-30]])
def test_was_sich_nicht_pruefen_laesst_ist_nicht_gut(tmp_path, inhalt):
    ein, _aus = _ein(tmp_path, inhalt)
    for datei in (ein, tmp_path / "fehlt.ifc"):
        r = _pruefer(datei)
        assert r.returncode == 1 and "gut" not in r.stdout.split() and str(tmp_path) not in r.stdout + r.stderr


def test_der_pruefer_braucht_nur_die_standardbibliothek():
    quelle = PRUEFER.read_text(encoding="utf-8")
    assert set(re.findall(r"^\s*(?:import|from) (\w+)", quelle, re.M)) == {"__future__", "re", "sys"}


# ============================================================ Satz 4: ohne Ursprung


@mit_ifc
def test_ohne_ursprung_bleibt_der_satz_nicht_anonym(tmp_path):
    ein, aus = _ein(tmp_path, _haus(gelaende=_netz("dreiecke", 1.0)))
    r = subprocess.run([sys.executable, str(WERKZEUG), str(ein), str(aus), "--ohne-ursprung"], capture_output=True, text=True, check=False)
    assert r.returncode == 0 and aus.exists() and "NICHT anonym" in r.stdout + r.stderr
