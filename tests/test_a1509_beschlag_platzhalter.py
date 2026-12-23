"""A1509: Der Platzhalter eines Beschlags aus KosmoOrbit steht nicht im Bild.

Anlass (Gegenlesung A1497, 23.12.2026): KosmoOrbit schreibt jeden zugewiesenen Beschlag als Würfel von
4 × 4 × 2 cm in die Mitte der Öffnung. Er sagt, dass es den Beschlag gibt, und ist keine Form. Im Bild
stand ein schwarzes Klötzchen in der Scheibe.

``KOSMOORBIT`` ist eine unveränderte Ausfuhr von KosmoOrbit: eine Wand, ein Fenster mit Griff, eine Tür
mit Drücker und Band. Alle Fälle gehen durch den echten Umwandler (``.venv-ifc``), der Weg bis zur Seite
durch die echte Fläche.
"""
from __future__ import annotations

import http.client
import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from aiimaging import modellladen, seams

WURZEL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WURZEL / "oberflaeche"))
import server as flaeche  # noqa: E402

sys.path.remove(str(WURZEL / "oberflaeche"))


def _ifc_python():
    try:
        return seams.finde_ifc_python()
    except seams.SeamError:
        return None


mit_ifc = pytest.mark.skipif(_ifc_python() is None, reason="kein .venv-ifc auf diesem Gerät")
SATZ_3 = "3 Beschläge stehen in der IFC nur als Angabe, ohne eigene Form. Sie sind darum nicht im Bild."

KOSMOORBIT = r"""ISO-10303-21;
HEADER;
FILE_DESCRIPTION((''),'2;1');
FILE_NAME('Haus.ifc','2026-12-23T00:38:44',(''),(''),'KosmoOrbit V1','KosmoOrbit V1','');
FILE_SCHEMA(('IFC4'));
ENDSEC;
DATA;
#1=IFCCARTESIANPOINT((0.,0.,0.));
#2=IFCDIRECTION((0.,0.,1.));
#3=IFCDIRECTION((1.,0.,0.));
#4=IFCAXIS2PLACEMENT3D(#1,#2,#3);
#5=IFCGEOMETRICREPRESENTATIONCONTEXT($,'Model',3,1.E-05,#4,$);
#6=IFCGEOMETRICREPRESENTATIONSUBCONTEXT('Body','Model',*,*,*,*,#5,$,.MODEL_VIEW.,$);
#7=IFCSIUNIT(*,.LENGTHUNIT.,.MILLI.,.METRE.);
#8=IFCSIUNIT(*,.AREAUNIT.,$,.SQUARE_METRE.);
#9=IFCSIUNIT(*,.VOLUMEUNIT.,$,.CUBIC_METRE.);
#10=IFCUNITASSIGNMENT((#7,#8,#9));
#11=IFCPROJECT('259IEZIdPbnsDSw6wIxNuf',$,'Haus',$,$,$,$,(#5),#10);
#12=IFCLOCALPLACEMENT($,#4);
#13=IFCSITE('0fzI0yK656tsMq$caVqXAI',$,'Parzelle',$,$,#12,$,$,.ELEMENT.,$,$,$,$,$);
#14=IFCLOCALPLACEMENT(#12,#4);
#15=IFCBUILDING('2rV8rGiis7suzlGpWCn7Lw',$,'Haus',$,$,#14,$,$,.ELEMENT.,$,$,$);
#16=IFCRELAGGREGATES('2j9KhHFpPWHimc587toteh',$,$,$,#11,(#13));
#17=IFCRELAGGREGATES('19Ns3wORxu66l541wzP9dC',$,$,$,#13,(#15));
#18=IFCCARTESIANPOINT((0.,0.,0.));
#19=IFCAXIS2PLACEMENT3D(#18,#2,#3);
#20=IFCLOCALPLACEMENT(#14,#19);
#21=IFCBUILDINGSTOREY('2UuhaLtxNOqcwL$IlnAbJb',$,'EG',$,$,#20,$,$,.ELEMENT.,0.);
#22=IFCRELAGGREGATES('2al6NXE4bxPJGhcd8gFbMT',$,$,$,#15,(#21));
#23=IFCCARTESIANPOINT((0.,0.,0.));
#24=IFCDIRECTION((1.,0.,0.));
#25=IFCAXIS2PLACEMENT3D(#23,#2,#24);
#26=IFCLOCALPLACEMENT(#20,#25);
#27=IFCCARTESIANPOINT((0.,100.));
#28=IFCCARTESIANPOINT((6000.,100.));
#29=IFCCARTESIANPOINT((6000.,-100.));
#30=IFCCARTESIANPOINT((0.,-100.));
#31=IFCPOLYLINE((#27,#28,#29,#30,#27));
#32=IFCARBITRARYCLOSEDPROFILEDEF(.AREA.,$,#31);
#33=IFCCARTESIANPOINT((0.,0.,0.));
#34=IFCAXIS2PLACEMENT3D(#33,#2,#3);
#35=IFCEXTRUDEDAREASOLID(#32,#34,#2,3000.);
#36=IFCCOLOURRGB($,0.788,0.773,0.737);
#37=IFCSURFACESTYLESHADING(#36,0.);
#38=IFCSURFACESTYLE('Beton',.BOTH.,(#37));
#39=IFCSTYLEDITEM(#35,(#38),$);
#40=IFCSHAPEREPRESENTATION(#6,'Body','SweptSolid',(#35));
#41=IFCPRODUCTDEFINITIONSHAPE($,$,(#40));
#42=IFCWALL('2CmWMHdsVVgcmF50$jqnQJ',$,'Wand',$,$,#26,#41,$,.SOLIDWALL.);
#43=IFCMATERIAL('beton',$,$);
#44=IFCMATERIALLAYER(#43,200.,$,'beton',$,'LoadBearing',$);
#45=IFCMATERIALLAYERSET((#44),'Wand',$);
#46=IFCMATERIALLAYERSETUSAGE(#45,.AXIS2.,.NEGATIVE.,100.,$);
#47=IFCRELASSOCIATESMATERIAL('07EV_qb25pokAwPrXJDtnF',$,$,$,(#42),#46);
#48=IFCCARTESIANPOINT((900.,110.));
#49=IFCCARTESIANPOINT((2100.,110.));
#50=IFCCARTESIANPOINT((2100.,-110.));
#51=IFCCARTESIANPOINT((900.,-110.));
#52=IFCPOLYLINE((#48,#49,#50,#51,#48));
#53=IFCARBITRARYCLOSEDPROFILEDEF(.AREA.,$,#52);
#54=IFCCARTESIANPOINT((0.,0.,900.));
#55=IFCAXIS2PLACEMENT3D(#54,#2,#3);
#56=IFCEXTRUDEDAREASOLID(#53,#55,#2,1400.);
#57=IFCLOCALPLACEMENT(#26,#4);
#58=IFCSHAPEREPRESENTATION(#6,'Body','SweptSolid',(#56));
#59=IFCPRODUCTDEFINITIONSHAPE($,$,(#58));
#60=IFCOPENINGELEMENT('3aaB4Pa2b2c9xy7kEgwCWK',$,'Fenster',$,$,#57,#59,$,.OPENING.);
#61=IFCRELVOIDSELEMENT('1JzbvDPQLgNXhKbDVic7zh',$,$,$,#42,#60);
#62=IFCCARTESIANPOINT((1500.,0.,1600.));
#63=IFCAXIS2PLACEMENT3D(#62,#2,#24);
#64=IFCLOCALPLACEMENT(#26,#63);
#65=IFCCARTESIANPOINT((-20.,-20.));
#66=IFCCARTESIANPOINT((20.,-20.));
#67=IFCCARTESIANPOINT((20.,20.));
#68=IFCCARTESIANPOINT((-20.,20.));
#69=IFCPOLYLINE((#65,#66,#67,#68,#65));
#70=IFCARBITRARYCLOSEDPROFILEDEF(.AREA.,$,#69);
#71=IFCCARTESIANPOINT((0.,0.,0.));
#72=IFCAXIS2PLACEMENT3D(#71,#2,#3);
#73=IFCEXTRUDEDAREASOLID(#70,#72,#2,20.);
#74=IFCSHAPEREPRESENTATION(#6,'Body','SweptSolid',(#73));
#75=IFCPRODUCTDEFINITIONSHAPE($,$,(#74));
#76=IFCDISCRETEACCESSORY('1apQlHYLeqbOpFhrwIHcTd',$,'Fenstergriff (Olive)',$,$,#64,#75,$,$);
#77=IFCCARTESIANPOINT((4050.,110.));
#78=IFCCARTESIANPOINT((4950.,110.));
#79=IFCCARTESIANPOINT((4950.,-110.));
#80=IFCCARTESIANPOINT((4050.,-110.));
#81=IFCPOLYLINE((#77,#78,#79,#80,#77));
#82=IFCARBITRARYCLOSEDPROFILEDEF(.AREA.,$,#81);
#83=IFCCARTESIANPOINT((0.,0.,0.));
#84=IFCAXIS2PLACEMENT3D(#83,#2,#3);
#85=IFCEXTRUDEDAREASOLID(#82,#84,#2,2100.);
#86=IFCLOCALPLACEMENT(#26,#4);
#87=IFCSHAPEREPRESENTATION(#6,'Body','SweptSolid',(#85));
#88=IFCPRODUCTDEFINITIONSHAPE($,$,(#87));
#89=IFCOPENINGELEMENT('06jaFj358QeHkJB7Xcc72g',$,'T\X2\00FC\X0\r',$,$,#86,#88,$,.OPENING.);
#90=IFCRELVOIDSELEMENT('0cL6RJ4rp0xlTAvzcQfvvY',$,$,$,#42,#89);
#91=IFCCARTESIANPOINT((4500.,0.,1050.));
#92=IFCAXIS2PLACEMENT3D(#91,#2,#24);
#93=IFCLOCALPLACEMENT(#26,#92);
#94=IFCCARTESIANPOINT((-20.,-20.));
#95=IFCCARTESIANPOINT((20.,-20.));
#96=IFCCARTESIANPOINT((20.,20.));
#97=IFCCARTESIANPOINT((-20.,20.));
#98=IFCPOLYLINE((#94,#95,#96,#97,#94));
#99=IFCARBITRARYCLOSEDPROFILEDEF(.AREA.,$,#98);
#100=IFCCARTESIANPOINT((0.,0.,0.));
#101=IFCAXIS2PLACEMENT3D(#100,#2,#3);
#102=IFCEXTRUDEDAREASOLID(#99,#101,#2,20.);
#103=IFCSHAPEREPRESENTATION(#6,'Body','SweptSolid',(#102));
#104=IFCPRODUCTDEFINITIONSHAPE($,$,(#103));
#105=IFCDISCRETEACCESSORY('1063LhL0Pdi486ikfGAUyY',$,'T\X2\00FC\X0\rdr\X2\00FC\X0\cker (Garnitur)',$,$,#93,#104,$,$);
#106=IFCCARTESIANPOINT((4500.,0.,1050.));
#107=IFCAXIS2PLACEMENT3D(#106,#2,#24);
#108=IFCLOCALPLACEMENT(#26,#107);
#109=IFCCARTESIANPOINT((-20.,-20.));
#110=IFCCARTESIANPOINT((20.,-20.));
#111=IFCCARTESIANPOINT((20.,20.));
#112=IFCCARTESIANPOINT((-20.,20.));
#113=IFCPOLYLINE((#109,#110,#111,#112,#109));
#114=IFCARBITRARYCLOSEDPROFILEDEF(.AREA.,$,#113);
#115=IFCCARTESIANPOINT((0.,0.,0.));
#116=IFCAXIS2PLACEMENT3D(#115,#2,#3);
#117=IFCEXTRUDEDAREASOLID(#114,#116,#2,20.);
#118=IFCSHAPEREPRESENTATION(#6,'Body','SweptSolid',(#117));
#119=IFCPRODUCTDEFINITIONSHAPE($,$,(#118));
#120=IFCDISCRETEACCESSORY('0154RT_sTsVMGcxGa_e$6c',$,'T\X2\00FC\X0\rband / Scharnier',$,$,#108,#119,$,$);
#121=IFCCARTESIANPOINTLIST3D(((900.,-5.,2300.),(2100.,-5.,2300.),(2100.,5.,2300.),(900.,5.,2300.),(900.,-5.,900.),(2100.,-5.,900.),(2100.,5.,900.),(900.,5.,900.),(900.,-5.,900.),(2100.,-5.,900.),(2100.,-5.,2300.),(900.,-5.,2300.),(2100.,-5.,900.),(2100.,5.,900.),(2100.,5.,2300.),(2100.,-5.,2300.),(2100.,5.,900.),(900.,5.,900.),(900.,5.,2300.),(2100.,5.,2300.),(900.,5.,900.),(900.,-5.,900.),(900.,-5.,2300.),(900.,5.,2300.)));
#122=IFCTRIANGULATEDFACESET(#121,$,$,((3,4,1),(3,1,2),(7,5,8),(7,6,5),(9,10,11),(9,11,12),(13,14,15),(13,15,16),(17,18,19),(17,19,20),(21,22,23),(21,23,24)),$);
#123=IFCCOLOURRGB($,0.87,0.921,0.936);
#124=IFCSURFACESTYLESHADING(#123,0.75);
#125=IFCSURFACESTYLE('Glas',.BOTH.,(#124));
#126=IFCSTYLEDITEM(#122,(#125),$);
#127=IFCCARTESIANPOINTLIST3D(((900.,-100.,2300.),(960.,-100.,2300.),(960.,100.,2300.),(900.,100.,2300.),(900.,-100.,900.),(960.,-100.,900.),(960.,100.,900.),(900.,100.,900.),(900.,-100.,900.),(960.,-100.,900.),(960.,-100.,2300.),(900.,-100.,2300.),(960.,-100.,900.),(960.,100.,900.),(960.,100.,2300.),(960.,-100.,2300.),(960.,100.,900.),(900.,100.,900.),(900.,100.,2300.),(960.,100.,2300.),(900.,100.,900.),(900.,-100.,900.),(900.,-100.,2300.),(900.,100.,2300.)));
#128=IFCTRIANGULATEDFACESET(#127,$,$,((3,4,1),(3,1,2),(7,5,8),(7,6,5),(9,10,11),(9,11,12),(13,14,15),(13,15,16),(17,18,19),(17,19,20),(21,22,23),(21,23,24)),$);
#129=IFCCOLOURRGB($,0.894,0.867,0.808);
#130=IFCSURFACESTYLESHADING(#129,0.);
#131=IFCSURFACESTYLE('Fensterrahmen',.BOTH.,(#130));
#132=IFCSTYLEDITEM(#128,(#131),$);
#133=IFCCARTESIANPOINTLIST3D(((2040.,-100.,2300.),(2100.,-100.,2300.),(2100.,100.,2300.),(2040.,100.,2300.),(2040.,-100.,900.),(2100.,-100.,900.),(2100.,100.,900.),(2040.,100.,900.),(2040.,-100.,900.),(2100.,-100.,900.),(2100.,-100.,2300.),(2040.,-100.,2300.),(2100.,-100.,900.),(2100.,100.,900.),(2100.,100.,2300.),(2100.,-100.,2300.),(2100.,100.,900.),(2040.,100.,900.),(2040.,100.,2300.),(2100.,100.,2300.),(2040.,100.,900.),(2040.,-100.,900.),(2040.,-100.,2300.),(2040.,100.,2300.)));
#134=IFCTRIANGULATEDFACESET(#133,$,$,((3,4,1),(3,1,2),(7,5,8),(7,6,5),(9,10,11),(9,11,12),(13,14,15),(13,15,16),(17,18,19),(17,19,20),(21,22,23),(21,23,24)),$);
#135=IFCSTYLEDITEM(#134,(#131),$);
#136=IFCCARTESIANPOINTLIST3D(((960.,-100.,960.),(2040.,-100.,960.),(2040.,100.,960.),(960.,100.,960.),(960.,-100.,900.),(2040.,-100.,900.),(2040.,100.,900.),(960.,100.,900.),(960.,-100.,900.),(2040.,-100.,900.),(2040.,-100.,960.),(960.,-100.,960.),(2040.,-100.,900.),(2040.,100.,900.),(2040.,100.,960.),(2040.,-100.,960.),(2040.,100.,900.),(960.,100.,900.),(960.,100.,960.),(2040.,100.,960.),(960.,100.,900.),(960.,-100.,900.),(960.,-100.,960.),(960.,100.,960.)));
#137=IFCTRIANGULATEDFACESET(#136,$,$,((3,4,1),(3,1,2),(7,5,8),(7,6,5),(9,10,11),(9,11,12),(13,14,15),(13,15,16),(17,18,19),(17,19,20),(21,22,23),(21,23,24)),$);
#138=IFCSTYLEDITEM(#137,(#131),$);
#139=IFCCARTESIANPOINTLIST3D(((960.,-100.,2300.),(2040.,-100.,2300.),(2040.,100.,2300.),(960.,100.,2300.),(960.,-100.,2240.),(2040.,-100.,2240.),(2040.,100.,2240.),(960.,100.,2240.),(960.,-100.,2240.),(2040.,-100.,2240.),(2040.,-100.,2300.),(960.,-100.,2300.),(2040.,-100.,2240.),(2040.,100.,2240.),(2040.,100.,2300.),(2040.,-100.,2300.),(2040.,100.,2240.),(960.,100.,2240.),(960.,100.,2300.),(2040.,100.,2300.),(960.,100.,2240.),(960.,-100.,2240.),(960.,-100.,2300.),(960.,100.,2300.)));
#140=IFCTRIANGULATEDFACESET(#139,$,$,((3,4,1),(3,1,2),(7,5,8),(7,6,5),(9,10,11),(9,11,12),(13,14,15),(13,15,16),(17,18,19),(17,19,20),(21,22,23),(21,23,24)),$);
#141=IFCSTYLEDITEM(#140,(#131),$);
#142=IFCSHAPEREPRESENTATION(#6,'Body','Tessellation',(#122,#128,#134,#137,#140));
#143=IFCPRODUCTDEFINITIONSHAPE($,$,(#142));
#144=IFCLOCALPLACEMENT(#20,#4);
#145=IFCWINDOW('2vy8h6BK$07T_FKP4PTpXI',$,'Fenster',$,$,#144,#143,$,1400.,1200.,.WINDOW.,$,$);
#146=IFCRELFILLSELEMENT('3GzjGkqF7MWib5ryeskMV9',$,$,$,#60,#145);
#147=IFCCARTESIANPOINTLIST3D(((4050.,-100.,2100.),(4075.,-100.,2100.),(4075.,100.,2100.),(4050.,100.,2100.),(4050.,-100.,0.),(4075.,-100.,0.),(4075.,100.,0.),(4050.,100.,0.),(4050.,-100.,0.),(4075.,-100.,0.),(4075.,-100.,2100.),(4050.,-100.,2100.),(4075.,-100.,0.),(4075.,100.,0.),(4075.,100.,2100.),(4075.,-100.,2100.),(4075.,100.,0.),(4050.,100.,0.),(4050.,100.,2100.),(4075.,100.,2100.),(4050.,100.,0.),(4050.,-100.,0.),(4050.,-100.,2100.),(4050.,100.,2100.)));
#148=IFCTRIANGULATEDFACESET(#147,$,$,((3,4,1),(3,1,2),(7,5,8),(7,6,5),(9,10,11),(9,11,12),(13,14,15),(13,15,16),(17,18,19),(17,19,20),(21,22,23),(21,23,24)),$);
#149=IFCCOLOURRGB($,0.69,0.553,0.369);
#150=IFCSURFACESTYLESHADING(#149,0.);
#151=IFCSURFACESTYLE('Holz',.BOTH.,(#150));
#152=IFCSTYLEDITEM(#148,(#151),$);
#153=IFCCARTESIANPOINTLIST3D(((4925.,-100.,2100.),(4950.,-100.,2100.),(4950.,100.,2100.),(4925.,100.,2100.),(4925.,-100.,0.),(4950.,-100.,0.),(4950.,100.,0.),(4925.,100.,0.),(4925.,-100.,0.),(4950.,-100.,0.),(4950.,-100.,2100.),(4925.,-100.,2100.),(4950.,-100.,0.),(4950.,100.,0.),(4950.,100.,2100.),(4950.,-100.,2100.),(4950.,100.,0.),(4925.,100.,0.),(4925.,100.,2100.),(4950.,100.,2100.),(4925.,100.,0.),(4925.,-100.,0.),(4925.,-100.,2100.),(4925.,100.,2100.)));
#154=IFCTRIANGULATEDFACESET(#153,$,$,((3,4,1),(3,1,2),(7,5,8),(7,6,5),(9,10,11),(9,11,12),(13,14,15),(13,15,16),(17,18,19),(17,19,20),(21,22,23),(21,23,24)),$);
#155=IFCSTYLEDITEM(#154,(#151),$);
#156=IFCCARTESIANPOINTLIST3D(((4075.,-100.,2100.),(4925.,-100.,2100.),(4925.,100.,2100.),(4075.,100.,2100.),(4075.,-100.,2075.),(4925.,-100.,2075.),(4925.,100.,2075.),(4075.,100.,2075.),(4075.,-100.,2075.),(4925.,-100.,2075.),(4925.,-100.,2100.),(4075.,-100.,2100.),(4925.,-100.,2075.),(4925.,100.,2075.),(4925.,100.,2100.),(4925.,-100.,2100.),(4925.,100.,2075.),(4075.,100.,2075.),(4075.,100.,2100.),(4925.,100.,2100.),(4075.,100.,2075.),(4075.,-100.,2075.),(4075.,-100.,2100.),(4075.,100.,2100.)));
#157=IFCTRIANGULATEDFACESET(#156,$,$,((3,4,1),(3,1,2),(7,5,8),(7,6,5),(9,10,11),(9,11,12),(13,14,15),(13,15,16),(17,18,19),(17,19,20),(21,22,23),(21,23,24)),$);
#158=IFCSTYLEDITEM(#157,(#151),$);
#159=IFCCARTESIANPOINTLIST3D(((4078.,60.,2072.),(4922.,60.,2072.),(4922.,100.,2072.),(4078.,100.,2072.),(4078.,60.,8.),(4922.,60.,8.),(4922.,100.,8.),(4078.,100.,8.),(4078.,60.,8.),(4922.,60.,8.),(4922.,60.,2072.),(4078.,60.,2072.),(4922.,60.,8.),(4922.,100.,8.),(4922.,100.,2072.),(4922.,60.,2072.),(4922.,100.,8.),(4078.,100.,8.),(4078.,100.,2072.),(4922.,100.,2072.),(4078.,100.,8.),(4078.,60.,8.),(4078.,60.,2072.),(4078.,100.,2072.)));
#160=IFCTRIANGULATEDFACESET(#159,$,$,((3,4,1),(3,1,2),(7,5,8),(7,6,5),(9,10,11),(9,11,12),(13,14,15),(13,15,16),(17,18,19),(17,19,20),(21,22,23),(21,23,24)),$);
#161=IFCSTYLEDITEM(#160,(#151),$);
#162=IFCSHAPEREPRESENTATION(#6,'Body','Tessellation',(#148,#154,#157,#160));
#163=IFCPRODUCTDEFINITIONSHAPE($,$,(#162));
#164=IFCLOCALPLACEMENT(#20,#4);
#165=IFCDOOR('2qurnEfSMnOIncHm$EeaZZ',$,'T\X2\00FC\X0\r',$,$,#164,#163,$,2100.,900.,.DOOR.,$,$);
#166=IFCRELFILLSELEMENT('36GO6PFAhcKGgTZjASGkMt',$,$,$,#89,#165);
#167=IFCRELCONTAINEDINSPATIALSTRUCTURE('0TJhbrCP_t3PfQ$hwD9dc1',$,$,$,(#42,#76,#105,#120,#145,#165),#21);
ENDSEC;
END-ISO-10303-21;
"""


def _ohne_beschlaege(ifc: str) -> str:
    """Dieselbe Datei, als wären in KosmoOrbit keine Beschläge gewählt."""
    nummern = re.findall(r"^(#\d+)=IFCDISCRETEACCESSORY", ifc, re.M)
    ifc = re.sub(r"^#\d+=IFCDISCRETEACCESSORY.*\n", "", ifc, flags=re.M)
    for n in nummern:
        ifc = ifc.replace(f",{n},", ",")
    return ifc


def _wandle(tmp_path, ifc: str, name="haus") -> tuple[dict, dict]:
    """Bericht und Inhalt der glb (JSON-Teil)."""
    datei, glb = tmp_path / f"{name}.ifc", tmp_path / f"{name}.glb"
    datei.write_text(ifc, encoding="ascii")
    bericht = seams.ifc_zu_glb(datei, glb)
    roh = glb.read_bytes()
    return bericht, json.loads(roh[20:20 + int.from_bytes(roh[12:16], "little")])


def _netze(glb: dict) -> list:
    """Je Knoten mit Netz: Name, Merkmale, Material und Grenzen jedes Stücks."""
    zugriff, stoffe = glb["accessors"], glb.get("materials") or []
    return sorted((k["name"], json.dumps(k.get("extras"), sort_keys=True), json.dumps(
        [[(stoffe[p["material"]]["name"] if "material" in p else None), zugriff[p["indices"]]["count"],
          zugriff[p["attributes"]["POSITION"]]["min"], zugriff[p["attributes"]["POSITION"]]["max"]]
         for p in glb["meshes"][k["mesh"]]["primitives"]])) for k in glb["nodes"] if "mesh" in k)


def _saetze(bericht) -> list[str]:
    return [w for w in bericht["warnungen"] if "Beschl" in w]


@mit_ifc
def test_kein_platzhalter_im_modell_fenster_und_tuer_wie_ohne_beschlaege(tmp_path):
    mit, glb_mit = _wandle(tmp_path, KOSMOORBIT)
    ohne, glb_ohne = _wandle(tmp_path, _ohne_beschlaege(KOSMOORBIT), "ohne")
    assert _netze(glb_mit) == _netze(glb_ohne)
    assert not [n for n in _netze(glb_mit) if "Accessory" in n[0] or "Accessory" in n[1]]
    for feld in ("n_elements", "n_triangles", "n_bauwerk", "bbox", "bbox_bauwerk", "materialien",
                 "n_bauteile_ohne_stil", "bestand"):
        assert mit[feld] == ohne[feld], feld


@mit_ifc
def test_der_satz_steht_einmal_da_und_ohne_beschlaege_gar_nicht(tmp_path):
    mit, _ = _wandle(tmp_path, KOSMOORBIT)
    assert _saetze(mit) == [SATZ_3]
    ohne, _ = _wandle(tmp_path, _ohne_beschlaege(KOSMOORBIT), "ohne")
    assert _saetze(ohne) == []
    assert [w for w in mit["warnungen"] if w != SATZ_3] == ohne["warnungen"]


@mit_ifc
def test_der_platzhalter_zaehlt_weder_als_verloren_noch_als_teil(tmp_path):
    """A1421/A1425 zählen, was der Umwandler nicht bilden konnte; der Stand beim Laden zählt die Teile."""
    datei = tmp_path / "haus.ifc"
    datei.write_text(KOSMOORBIT, encoding="ascii")
    lesen, halten = os.pipe()             # reisst diese Leitung, beendet sich der Umwandler
    try:
        lauf = subprocess.run([_ifc_python(), str(seams.IFC_RUNNER), str(datei), str(tmp_path / "haus.glb"),
                               "--fortschritt"], capture_output=True, text=True, stdin=lesen, check=True)
    finally:
        os.close(lesen)
        os.close(halten)
    bericht = json.loads(lauf.stdout)
    gemeldet = [json.loads(z.removeprefix("@fortschritt ")) for z in lauf.stderr.splitlines()
                if z.startswith("@fortschritt ")]
    assert bericht["fehlende_bauteile"] == bericht["geometrie_fehler"] == bericht["ohne_geometrie"] == {}
    assert bericht["n_elements"] == 3
    assert {m["gesamt"] for m in gemeldet if m["phase"] == "bauteile"} == {3}
    assert bericht["uebersprungen"] == {"IfcDiscreteAccessory": 3, "IfcOpeningElement": 2}


#: Je Fall eine Änderung an der Datei und wie viele der drei Teile danach im Bild stehen müssen.
BLEIBT = {
    "anderes Programm": (lambda t: t.replace("KosmoOrbit V1", "CAD 27"), 3),
    "schiefe Grundfläche": (lambda t: t.replace(
        "#69=IFCPOLYLINE((#65,#66,#67,#68,#65));",
        "#900=IFCCARTESIANPOINT((-15.,-20.));\n#69=IFCPOLYLINE((#65,#66,#900,#68,#65));"), 1),
    "grösseres Quadrat": (lambda t: t.replace("#66=IFCCARTESIANPOINT((20.,-20.));", "#66=IFCCARTESIANPOINT((60.,-20.));")
                          .replace("#67=IFCCARTESIANPOINT((20.,20.));", "#67=IFCCARTESIANPOINT((60.,20.));"), 1),
    "andere Höhe": (lambda t: t.replace("#73=IFCEXTRUDEDAREASOLID(#70,#72,#2,20.);",
                                        "#73=IFCEXTRUDEDAREASOLID(#70,#72,#2,120.);"), 1),
    "mit Farbe": (lambda t: t.replace("#74=", "#900=IFCSTYLEDITEM(#73,(#38),$);\n#74="), 1),
    "mit Material": (lambda t: t.replace(
        "ENDSEC;\nEND-ISO", "#900=IFCRELASSOCIATESMATERIAL('1apQlHYLeqbOpFhrwIHcTe',$,$,$,(#76),#43);\nENDSEC;\nEND-ISO"), 1),
    "zweiter Körper": (lambda t: t.replace(
        "#74=IFCSHAPEREPRESENTATION(#6,'Body','SweptSolid',(#73));",
        "#900=IFCEXTRUDEDAREASOLID(#70,#72,#2,140.);\n#74=IFCSHAPEREPRESENTATION(#6,'Body','SweptSolid',(#73,#900));"), 1),
    "fertige Form aus Dreiecken": (lambda t: t.replace(
        "#74=IFCSHAPEREPRESENTATION(#6,'Body','SweptSolid',(#73));",
        "#74=IFCSHAPEREPRESENTATION(#6,'Body','Tessellation',(#148));"), 1),
    "andere Art von Teil": (lambda t: t.replace("IFCDISCRETEACCESSORY(", "IFCMEMBER("), 3),
    "in Metern gezeichnet": (lambda t: t.replace(".LENGTHUNIT.,.MILLI.", ".LENGTHUNIT.,$"), 3),
}


@mit_ifc
@pytest.mark.parametrize("fall", BLEIBT)
def test_im_zweifel_bleibt_das_teil(tmp_path, fall):
    aendere, bleiben = BLEIBT[fall]
    datei = aendere(KOSMOORBIT)
    assert datei != KOSMOORBIT
    bericht, glb = _wandle(tmp_path, datei)
    assert bericht["n_elements"] == 3 + bleiben
    assert [n for n in _netze(glb) if "Fenstergriff" in n[0]], "Der geänderte Griff muss im Bild stehen."
    weg = 3 - bleiben
    assert len(_saetze(bericht)) == (weg > 0)
    if weg:
        assert _saetze(bericht)[0].startswith("2 Beschläge stehen")


@mit_ifc
def test_auch_die_alte_ausfuhr_ohne_neunte_angabe_laesst_sich_rechnen(tmp_path):
    """Vor A1497 schrieb KosmoOrbit den Beschlag mit acht Angaben; der Umwandler brach daran ab."""
    alt = re.sub(r"(IFCDISCRETEACCESSORY\(.*),\$\);", r"\1);", KOSMOORBIT)
    assert alt != KOSMOORBIT
    bericht, _ = _wandle(tmp_path, alt)
    assert bericht["n_elements"] == 3 and _saetze(bericht) == [SATZ_3]


@mit_ifc
def test_ein_kopf_ohne_herkunft_haelt_das_laden_nicht_auf(tmp_path):
    bericht, _ = _wandle(tmp_path, KOSMOORBIT.replace("'KosmoOrbit V1','KosmoOrbit V1'", "$,$"))
    assert bericht["n_elements"] == 6 and _saetze(bericht) == []


@mit_ifc
def test_ein_beschaedigter_wuerfel_haelt_das_laden_nicht_auf(tmp_path):
    bericht, _ = _wandle(tmp_path, KOSMOORBIT.replace("#70=IFCARBITRARYCLOSEDPROFILEDEF(.AREA.,$,#69);",
                                                      "#70=IFCARBITRARYCLOSEDPROFILEDEF(.AREA.,$,$);"))
    assert bericht["n_beschlag_platzhalter"] == 2 and bericht["n_elements"] == 3


@pytest.mark.parametrize("zahl,satz", [
    (0, ""), (None, ""), (True, ""), ("3", ""), (-1, ""),
    (1, "1 Beschlag steht in der IFC nur als Angabe, ohne eigene Form. Er ist darum nicht im Bild."),
    (3, SATZ_3)])
def test_der_satz(zahl, satz):
    assert seams.satz_beschlag_platzhalter(zahl) == satz


@mit_ifc
def test_auch_die_anonyme_kopie_hat_keinen_platzhalter(tmp_path):
    """Die Kopie nennt KosmoOrbit nicht mehr; der Würfel wäre dort nicht mehr zu erkennen."""
    ein, aus = tmp_path / "haus.ifc", tmp_path / "neutral.ifc"
    ein.write_text(KOSMOORBIT, encoding="ascii")
    bericht = seams.ifc_neutralisieren(ein, aus, ueberschreiben=True)
    text = aus.read_text(encoding="ascii")
    assert "IFCDISCRETEACCESSORY" not in text and "KosmoOrbit" not in text
    assert text.count("IFCWINDOW(") == text.count("IFCDOOR(") == 1
    assert _saetze(bericht) == [SATZ_3.replace("in der IFC", "in der Datei").replace(
        "Sie sind darum nicht im Bild.", "Sie sind in der Kopie weggelassen.")]
    ein.write_text(_ohne_beschlaege(KOSMOORBIT), encoding="ascii")
    assert _saetze(seams.ifc_neutralisieren(ein, tmp_path / "zwei.ifc")) == []


#: Wie Fensterwand und Griff in KosmoOrbit stehen: Beide teilen sich die Zeile mit der Richtung.
QUER = KOSMOORBIT.replace("#24=IFCDIRECTION((1.,0.,0.));", "#24=IFCDIRECTION((0.,1.,0.));")


@mit_ifc
@pytest.mark.parametrize("teil", ["Beschlag", "Schild aus einem anderen Programm"])
def test_in_der_anonymen_kopie_bleibt_die_wand_wo_sie_ist(tmp_path, teil):
    """Was weggelassen wird, nimmt nichts mit, das die Wand noch braucht (Gegenlesung R1, M1)."""
    datei = QUER
    if teil != "Beschlag":
        datei = re.sub(r"(=IFCDISCRETEACCESSORY\('[^']*',\$,)'[^']*'", r"\1'Schild'", QUER.replace("KosmoOrbit", "Anderes"))
        assert datei.count(",$,'Schild',") == 3
    ein, aus = tmp_path / "ein.ifc", tmp_path / "aus.ifc"
    glb, zeilen = {}, {}
    for name, inhalt in (("mit", datei), ("ohne", _ohne_beschlaege(datei))):
        ein.write_text(inhalt, encoding="ascii")
        seams.ifc_neutralisieren(ein, aus, ueberschreiben=True)
        kopie = aus.read_text(encoding="ascii")
        zeilen[name] = [kopie.count(f"={k}(") for k in ("IFCWALL", "IFCDIRECTION", "IFCDISCRETEACCESSORY")]
        glb[name] = _wandle(tmp_path, kopie, name)[1]
    assert zeilen["mit"] == zeilen["ohne"]
    # Die Kennung am Ende des Namens vergibt die Kopie jedesmal neu.
    netze = {name: sorted((re.match(r".*?_\d+(?=_)", n[0])[0], *n[1:]) for n in _netze(g)) for name, g in glb.items()}
    assert netze["mit"] == netze["ohne"]
    wand = json.loads(next(n for n in netze["mit"] if "Wall" in n[0])[2])
    masse = [max(st[3][i] for st in wand) - min(st[2][i] for st in wand) for i in range(3)]
    assert masse[1] > 5 > 1 > masse[0], "Die Wand muss quer zur x-Richtung stehen."


LAGE = """
import json, sys, ifcopenshell, ifcopenshell.util.placement as p
print(json.dumps([[w.id(), p.get_local_placement(w.ObjectPlacement).round(6).tolist()]
                  for w in ifcopenshell.open(sys.argv[1]).by_type("IfcWall")]))
"""


def _waende(datei) -> list:
    """Lage und Richtung jeder Wand, wie sie in der Datei stehen."""
    return json.loads(subprocess.run([str(_ifc_python()), "-c", LAGE, str(datei)], check=True,
                                     capture_output=True, text=True).stdout)


@mit_ifc
@pytest.mark.parametrize("mit_beschlag", [True, False])
def test_lage_und_richtung_aller_waende_sind_vor_und_nach_dem_anonymisieren_gleich(tmp_path, mit_beschlag):
    """Vier Wände in vier Richtungen, jede mit einem Beschlag, der sich die Richtung mit ihr teilt."""
    neu, teile = [], []
    for i, richtung in enumerate(("0.8,-0.6,0.", "-1.,0.,0.", "0.6,0.8,0."), start=1):
        n = 900 + 10 * i
        neu += [f"#{n}=IFCDIRECTION(({richtung}));", f"#{n + 1}=IFCCARTESIANPOINT(({7000 * i}.,{500 * i}.,0.));",
                f"#{n + 2}=IFCAXIS2PLACEMENT3D(#{n + 1},#2,#{n});", f"#{n + 3}=IFCLOCALPLACEMENT(#20,#{n + 2});",
                f"#{n + 4}=IFCWALL('2CmWMHdsVVgcmF50$jqn{i}J',$,'Wand',$,$,#{n + 3},#41,$,.SOLIDWALL.);",
                f"#{n + 5}=IFCAXIS2PLACEMENT3D(#62,#2,#{n});", f"#{n + 6}=IFCLOCALPLACEMENT(#{n + 3},#{n + 5});",
                f"#{n + 7}=IFCDISCRETEACCESSORY('1apQlHYLeqbOpFhrwIHc{i}d',$,'Fenstergriff (Olive)',$,$,#{n + 6},#75,$,$);"]
        teile += [f"#{n + 4}", f"#{n + 7}"]
    datei = QUER.replace("(#42,#76,", "(#42," + ",".join(teile) + ",#76,").replace(
        "ENDSEC;\nEND-ISO", "\n".join(neu) + "\nENDSEC;\nEND-ISO")
    ein, aus = tmp_path / "ein.ifc", tmp_path / "aus.ifc"
    ein.write_text(datei if mit_beschlag else _ohne_beschlaege(datei), encoding="ascii")
    bericht = seams.ifc_neutralisieren(ein, aus)
    assert "IFCDISCRETEACCESSORY" not in aus.read_text(encoding="ascii")
    assert bool(_saetze(bericht)) == mit_beschlag
    vorher = _waende(ein)
    assert len({str([zeile[:3] for zeile in lage]) for _, lage in vorher}) == 4
    assert _waende(aus) == vorher


#: Was sich am Schild dieselbe Achszeile teilt (#{a}); #{w} ist die Lage der Wand, #{s} die des Schilds.
GETEILT = {
    "Schild auf Schild": ["#{0}=IFCLOCALPLACEMENT(#{s},#{a});", "#{1}=IFCBUILDINGELEMENTPROXY('{g}1',$,'Schild',$,$,#{s},#75,$,$);",
                          "#{2}=IFCBUILDINGELEMENTPROXY('{g}2',$,'Schild',$,$,#{0},#75,$,$);"],
    "das obere zuerst": ["#{0}=IFCLOCALPLACEMENT(#{s},#{a});", "#{1}=IFCBUILDINGELEMENTPROXY('{g}1',$,'Schild',$,$,#{0},#75,$,$);",
                         "#{2}=IFCBUILDINGELEMENTPROXY('{g}2',$,'Schild',$,$,#{s},#75,$,$);"],
    "zwei Lagen ohne Teil dazwischen": ["#{0}=IFCLOCALPLACEMENT(#{s},#{a});", "#{1}=IFCLOCALPLACEMENT(#{0},#{a});",
                                        "#{2}=IFCBUILDINGELEMENTPROXY('{g}1',$,'Schild',$,$,#{1},#75,$,$);"],
    "am Ort der Wand": ["#{0}=IFCBUILDINGELEMENTPROXY('{g}1',$,'Schild',$,$,#{w},#75,$,$);"],
    "Wand auf Schild": ["#{0}=IFCLOCALPLACEMENT(#{s},#{a});", "#{1}=IFCBUILDINGELEMENTPROXY('{g}1',$,'Schild',$,$,#{s},#75,$,$);",
                        "#{2}=IFCWALL('{g}2',$,'Wand',$,$,#{0},#41,$,.SOLIDWALL.);"],
    "Schild mit Öffnung": ["#{0}=IFCLOCALPLACEMENT(#{s},#{a});", "#{1}=IFCBUILDINGELEMENTPROXY('{g}1',$,'Schild',$,$,#{s},#75,$,$);",
                           "#{2}=IFCOPENINGELEMENT('{g}2',$,$,$,$,#{0},#75,$,$);",
                           "#{3}=IFCRELVOIDSELEMENT('{g}3',$,$,$,#{1},#{2});"],
    "Schild mit Anschluss": ["#{0}=IFCLOCALPLACEMENT(#{s},#{a});", "#{1}=IFCBUILDINGELEMENTPROXY('{g}1',$,'Schild',$,$,#{s},#75,$,$);",
                             "#{2}=IFCDISTRIBUTIONPORT('{g}2',$,$,$,$,#{0},$,$,$,$);",
                             "#{3}=IFCRELNESTS('{g}3',$,$,$,#{1},(#{2}));"],
}


@mit_ifc
@pytest.mark.parametrize("fall", GETEILT)
def test_geteilte_achszeilen_halten_das_anonymisieren_nicht_auf(tmp_path, fall):
    """Eine Zeile, die zwei Wege nennen, wird einmal entfernt, und die Wand bleibt (Gegenlesung R2, M2)."""
    neu = []
    for i, richtung in enumerate(("0.8,-0.6,0.", "-1.,0.,0.", "0.6,0.8,0."), start=1):
        n = 900 + 20 * i
        neu += [f"#{n}=IFCDIRECTION(({richtung}));", f"#{n + 1}=IFCCARTESIANPOINT(({7000 * i}.,{500 * i}.,0.));",
                f"#{n + 2}=IFCAXIS2PLACEMENT3D(#{n + 1},#2,#{n});", f"#{n + 3}=IFCLOCALPLACEMENT(#20,#{n + 2});",
                f"#{n + 4}=IFCWALL('2CmWMHdsVVgcmF50$jqn{i}J',$,'Wand',$,$,#{n + 3},#41,$,.SOLIDWALL.);",
                f"#{n + 5}=IFCCARTESIANPOINT((0.,0.,{i}.));", f"#{n + 6}=IFCAXIS2PLACEMENT3D(#{n + 5},#2,#{n});",
                f"#{n + 7}=IFCLOCALPLACEMENT(#{n + 3},#{n + 6});"]
        neu += [z.format(*range(n + 10, n + 14), a=n + 6, w=n + 3, s=n + 7, g=f"1apQlHYLeqbOpFhrwIH{i}0") for z in GETEILT[fall]]
    ein, aus = tmp_path / "ein.ifc", tmp_path / "aus.ifc"
    ein.write_text(QUER.replace("KosmoOrbit", "Anderes").replace("ENDSEC;\nEND-ISO", "\n".join(neu) + "\nENDSEC;\nEND-ISO"),
                   encoding="ascii")
    seams.ifc_neutralisieren(ein, aus)
    kopie = aus.read_text(encoding="ascii")
    assert "IFCBUILDINGELEMENTPROXY" not in kopie and "IFCDISTRIBUTIONPORT" not in kopie
    vorher = _waende(ein)
    assert len(vorher) == (7 if fall == "Wand auf Schild" else 4)
    assert _waende(aus) == vorher
    if fall not in ("Wand auf Schild", "am Ort der Wand"):    # dort gehört die Lage des Schilds noch jemandem oder niemandem
        assert not [z for z in kopie.split("\n") for i in (1, 2, 3) if z.startswith((f"#{906 + 20 * i}=", f"#{907 + 20 * i}="))]


@mit_ifc
def test_die_anonyme_kopie_laesst_vom_beschlag_keine_platzierung_zurueck(tmp_path):
    ein, aus = tmp_path / "ein.ifc", tmp_path / "aus.ifc"
    arten = "IFCLOCALPLACEMENT", "IFCAXIS2PLACEMENT3D", "IFCCARTESIANPOINT", "IFCDIRECTION"
    eigene = {*range(62, 76), *range(91, 105), *range(106, 120)}    # Lage und Form der drei Beschläge
    zahl = []
    for inhalt in (QUER, "\n".join(z for z in _ohne_beschlaege(QUER).split("\n")
                                   if not (m := re.match(r"#(\d+)=", z)) or int(m[1]) not in eigene)):
        ein.write_text(inhalt, encoding="ascii")
        seams.ifc_neutralisieren(ein, aus, ueberschreiben=True)
        kopie = aus.read_text(encoding="ascii")
        zahl.append([kopie.count(f"={k}(") for k in arten])
    assert zahl[0] == zahl[1]


# ============================================================ vom Laden bis zur Seite

def _ruf(anschluss, art, weg, rumpf=None, typ="application/json"):
    c = http.client.HTTPConnection("127.0.0.1", anschluss, timeout=30)
    c.request(art, weg, rumpf, {"Content-Type": typ} if rumpf is not None else {})
    antwort = c.getresponse()
    daten = json.loads(antwort.read().decode("utf-8"))
    c.close()
    return antwort.status, daten


@mit_ifc
def test_beim_laden_sagt_es_die_seite_einmal(tmp_path, monkeypatch):
    (tmp_path / "mappen").mkdir()
    monkeypatch.setenv(modellladen.MAPPEN_ORDNER_ENV, str(tmp_path / "mappen"))
    s = flaeche.baue_server(anschluss=0, ablage=tmp_path / "ablage")
    threading.Thread(target=s.serve_forever, daemon=True).start()
    try:
        rumpf = (b'--G\r\nContent-Disposition: form-data; name="datei"; filename="haus.ifc"\r\n'
                 b"Content-Type: application/octet-stream\r\n\r\n" + KOSMOORBIT.encode() + b"\r\n--G--\r\n")
        status, daten = _ruf(s.server_address[1], "POST", flaeche.WEG_KNOTEN_MODELL_LADEN, rumpf,
                             "multipart/form-data; boundary=G")
        assert status in (200, 202), daten
        ende = time.monotonic() + 90
        stand = None
        while time.monotonic() < ende:
            stand = _ruf(s.server_address[1], "GET", flaeche.WEG_KNOTEN_MODELL_LADEN)[1]["laden"]
            if stand and stand["stand"] in ("geladen", "fehler"):
                break
            time.sleep(0.05)
        assert stand["stand"] == "geladen", stand
        assert stand["satz"].count("Beschläge stehen") == 1 and SATZ_3 in stand["satz"], stand["satz"]
        assert "ACHTUNG" not in stand["satz"]
    finally:
        s.shutdown()
        s.server_close()
