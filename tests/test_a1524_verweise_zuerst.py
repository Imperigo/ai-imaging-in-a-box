"""Verweise zuerst geprüft: Ein fremdes Modell bringt Blender nie dazu, Dateien ausserhalb zu öffnen (A1524).

Ob eine Datei geöffnet wird, meldet hier der Kern des Betriebssystems und nicht das Programm.
"""
from __future__ import annotations

import ctypes
import gzip
import importlib.util
import json
import os
import struct
import subprocess
import sys
import time
import types
import zipfile
from pathlib import Path
from xml.etree import ElementTree

import pytest

WURZEL = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(WURZEL / "src"), str(WURZEL / "tests")]

from test_a1492_glb_verweis import USDA, _glb, _gltf, _png, mit_blender, platte  # noqa: E402, F401

from aiimaging import einlass, importeur, seams  # noqa: E402

OBJ = "mtllib {}\nv 0 0 0\nv 1 0 0\nv 0 1 0\nvt 0 0\nvt 1 0\nvt 0 1\nusemtl M\nf 1/1 2/2 3/3\n"
DAE = '''<?xml version="1.0"?><COLLADA xmlns="http://www.collada.org/2005/11/COLLADASchema" version="1.4.1">
<asset><unit meter="1"/><up_axis>Z_UP</up_axis></asset>
<library_images>{}</library_images>
<library_effects><effect id="e"><profile_COMMON><newparam sid="s"><surface type="2D"><init_from>i0</init_from>
</surface></newparam><newparam sid="t"><sampler2D><source>s</source></sampler2D></newparam><technique sid="c">
<lambert><diffuse><texture texture="t" texcoord="U"/></diffuse></lambert></technique></profile_COMMON></effect>
</library_effects><library_materials><material id="m"><instance_effect url="#e"/></material></library_materials>
<library_geometries><geometry id="g"><mesh><source id="p"><float_array id="pa" count="9">0 0 0 1 0 0 0 1 0
</float_array><technique_common><accessor source="#pa" count="3" stride="3"><param name="X" type="float"/>
<param name="Y" type="float"/><param name="Z" type="float"/></accessor></technique_common></source>
<source id="u"><float_array id="ua" count="6">0 0 1 0 0 1</float_array><technique_common>
<accessor source="#ua" count="3" stride="2"><param name="S" type="float"/><param name="T" type="float"/></accessor>
</technique_common></source><vertices id="v"><input semantic="POSITION" source="#p"/></vertices>
<triangles count="1" material="M"><input semantic="VERTEX" source="#v" offset="0"/>
<input semantic="TEXCOORD" source="#u" offset="0" set="0"/><p>0 1 2</p></triangles></mesh></geometry>
</library_geometries><library_visual_scenes><visual_scene id="s"><node id="n"><instance_geometry url="#g">
<bind_material><technique_common><instance_material symbol="M" target="#m"/></technique_common></bind_material>
</instance_geometry></node></visual_scene></library_visual_scenes><scene><instance_visual_scene url="#s"/></scene>
</COLLADA>'''


def _dae(*bilder) -> str:
    return DAE.format("".join(f'<image id="i{n}"><init_from>{b}</init_from></image>' for n, b in enumerate(bilder)))


def _hat(operator: str) -> bool:
    """Kennt dieses Blender das Format? Collada gibt es ab 5 nicht mehr, X3D ab 4.2."""
    try:
        blender = seams.finde_blender()
    except seams.SeamError:
        return False
    if operator not in _hat.antworten:
        teil, name = operator.split(".")
        aus = subprocess.run([blender, "-b", "--factory-startup", "--python-expr",
                              f"import bpy; print('HAT', {name!r} in dir(bpy.ops.{teil}))"],
                             capture_output=True, text=True, timeout=120).stdout
        _hat.antworten[operator] = "HAT True" in aus
    return _hat.antworten[operator]


_hat.antworten = {}


class Waechter:
    """Zählt, wie oft irgendein Prozess in einem Ordner etwas öffnet (inotify)."""

    def __init__(self, *ordner):
        if not sys.platform.startswith("linux"):
            pytest.skip("der Wächter braucht Linux")
        self.c = ctypes.CDLL(None, use_errno=True)
        self.fd = self.c.inotify_init1(os.O_NONBLOCK)
        assert self.fd >= 0
        for o in ordner:
            assert self.c.inotify_add_watch(self.fd, os.fsencode(o), 0x20 | 0x01) >= 0

    def __enter__(self):
        return self

    def geoeffnet(self) -> list[str]:
        namen, roh = [], b""
        try:
            while stueck := os.read(self.fd, 1 << 16):
                roh += stueck
        except BlockingIOError:
            pass
        while roh:
            laenge = struct.unpack_from("iIII", roh)[3]
            namen.append(roh[16:16 + laenge].rstrip(b"\0").decode() or ".")
            roh = roh[16 + laenge:]
        return namen

    def __exit__(self, *_):
        os.close(self.fd)


def test_der_waechter_merkt_ein_oeffnen(tmp_path):
    (tmp_path / "a").write_text("x")
    with Waechter(tmp_path) as w:
        assert not w.geoeffnet()
        (tmp_path / "a").read_text()
        assert "a" in w.geoeffnet()


# ── was hinausführt, je Format ────────────────────────────────────────────────────────

def _fbx(platte, bild: str, ziel: Path, *, eingebettet=False) -> None:
    """Eine FBX, die ``bild`` nennt; geschrieben von Blender, die Namen danach eingesetzt."""
    lang = "x" * len(bild)
    (platte / "sub" / lang).write_bytes(_png((9, 8, 7)))
    code = f'''
import bpy
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.mesh.primitive_plane_add()
m = bpy.data.materials.new("M"); m.use_nodes = True
t = m.node_tree.nodes.new("ShaderNodeTexImage"); t.image = bpy.data.images.load({str(platte / "sub" / lang)!r})
b = [n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED"][0]
m.node_tree.links.new(t.outputs[0], b.inputs["Base Color"])
bpy.context.object.data.materials.append(m)
bpy.ops.export_scene.fbx(filepath={str(ziel)!r}, path_mode={"COPY" if eingebettet else "STRIP"!r}, embed_textures={eingebettet})
'''
    subprocess.run([seams.finde_blender(), "-b", "--factory-startup", "--python-expr", code], check=True,
                   capture_output=True, timeout=300)
    (platte / "sub" / lang).unlink()
    roh = ziel.read_bytes()
    assert roh.count(lang.encode()) >= 2
    ziel.write_bytes(roh.replace(lang.encode(), bild.encode()))


def _baue(art: str, platte: Path, verweis: str) -> Path:
    """Ein Modell im Ordner ``platte``, das ``verweis`` nennt."""
    if art == "obj-bild":
        (platte / "haus.mtl").write_text(f"newmtl M\nKd 1 1 1\nmap_Kd {verweis}\n")
        (platte / "haus.obj").write_text(OBJ.format("haus.mtl"))
        return platte / "haus.obj"
    if art == "obj-material":
        (platte / "haus.obj").write_text(OBJ.format(verweis))
        return platte / "haus.obj"
    if art in ("dae-bild", "dae-teil"):
        text = _dae(verweis if art == "dae-bild" else "eigen.png")
        if art == "dae-teil":
            text = text.replace('instance_geometry url="#g"', f'instance_geometry url="{verweis}#g"')
        (platte / "haus.dae").write_text(text)
        return platte / "haus.dae"
    if art == "x3d-bild":
        (platte / "haus.x3d").write_text(
            f'<X3D version="3.0"><Scene><Shape><Appearance><Material/><ImageTexture url="{verweis}"/></Appearance>'
            f'<IndexedFaceSet coordIndex="0 1 2 -1"><Coordinate point="0 0 0 1 0 0 0 1 0"/></IndexedFaceSet>'
            f'</Shape></Scene></X3D>')
        return platte / "haus.x3d"
    if art == "fbx-bild":
        _fbx(platte, verweis, platte / "haus.fbx")
        return platte / "haus.fbx"
    if art == "gltf-bild":
        (platte / "haus.gltf").write_text(json.dumps(_gltf(verweis)))
        return platte / "haus.gltf"
    ziel = platte / "haus.usda"
    kopf, rumpf = "#usda 1.0\n( defaultPrim = \"W\" )\n", USDA.format("").split("\n", 2)[2]
    texte = {
        "usd-bild": USDA.format(verweis),
        "usd-ebene": f'#usda 1.0\n( defaultPrim = "W"\n subLayers = [@{verweis}@] )\n' + rumpf,
        "usd-verweis": kopf + rumpf + f'def Xform "Y" ( prepend references = @{verweis}@ ) {{}}\n',
        "usd-nutzlast": kopf + rumpf + f'def Xform "Y" ( prepend payload = @{verweis}@ ) {{}}\n',
        "usd-variante": kopf + rumpf + 'def Xform "Y" (\n variants = {\n string v = "a"\n }\n prepend variantSets = "v"\n)\n'
                        '{\n variantSet "v" = {\n "a" {\n }\n "b" ( prepend references = @' + verweis + '@ ) {\n }\n }\n}\n',
        "usd-zeit": USDA.format("").replace("asset inputs:file = @@", "asset inputs:file.timeSamples = { 1: @"
                                            + verweis + "@, 2: @eigen.png@ }"),
        "usd-clip": kopf + rumpf + 'def Xform "Y" ( clips = { dictionary default = {\n asset[] assetPaths = [@'
                    + verweis + '@]\n string primPath = "/W"\n double2[] active = [(0, 0)]\n'
                    ' double2[] times = [(0, 0)] } } ) {}\n',
        "usd-clip-vorlage": kopf + rumpf + 'def Xform "Y" ( clips = { dictionary default = {\n'
                            f' string templateAssetPath = "{verweis}"\n string primPath = "/W"\n'
                            ' double templateStartTime = 0\n double templateEndTime = 1\n double templateStride = 1 } } ) {}\n',
        "usd-formel": kopf + rumpf + f'def Xform "Y" ( prepend references = @`"{verweis}"`@ ) {{}}\n',
        "usd-in-ebene": '#usda 1.0\n( defaultPrim = "W"\n subLayers = [@sub/teil.usda@] )\n',
        "usd-stoff": kopf + rumpf + 'def "Y" ( prepend references = @stoff.mtlx@</MaterialX> ) {}\n',
    }
    ziel.write_text(texte[art])
    if art == "usd-in-ebene":
        (platte / "sub" / "teil.usda").write_text(USDA.format(verweis if os.path.isabs(verweis) else "../" + verweis))
    if art == "usd-stoff":
        (platte / "stoff.mtlx").write_text(
            '<?xml version="1.0"?><materialx version="1.38"><image name="i" type="color3">'
            f'<input name="file" type="filename" value="{verweis}"/></image></materialx>')
    return ziel


BILD = ["obj-bild", "usd-bild", "usd-zeit", "usd-in-ebene", "dae-bild", "x3d-bild", "fbx-bild"]
TEIL = ["gltf-bild", "dae-teil", "usd-ebene", "usd-verweis", "usd-nutzlast", "usd-variante", "usd-clip",
        "usd-clip-vorlage", "usd-formel", "usd-stoff"]
ENDUNG = {"obj-material": ".mtl", "dae-teil": ".dae", "usd-ebene": ".usda", "usd-verweis": ".usda",
          "usd-nutzlast": ".usda", "usd-variante": ".usda", "usd-clip": ".usda", "usd-clip-vorlage": ".usda",
          "usd-formel": ".usda"}


@pytest.fixture
def fremd(platte):                                                                  # noqa: F811
    """Ein Ordner daneben, in dem von allem etwas liegt."""
    ordner = platte.parent / "fremd"
    ordner.mkdir()
    (ordner / "da.png").write_bytes(_png((201, 17, 99)))
    (ordner / "da.mtl").write_text("newmtl M\nKd 0.1 0.2 0.3\n")
    (ordner / "da.dae").write_text(_dae("x.png"))
    (ordner / "da.usda").write_text(USDA.format(""))
    return ordner


def _lade(datei: Path, aus: Path):
    """Status und Sätze, wie das Laden sie meldet."""
    try:
        b = importeur.importiere(datei, aus)
    except importeur.ImporteurError as fehler:
        return "fehler", str(fehler)
    return b["status"], b.get("grund"), [h for h in b.get("hinweise") or () if "ACHTUNG" in h], b


@mit_blender
@pytest.mark.parametrize("wie", ["absolut", "relativ"])
@pytest.mark.parametrize("art", [*BILD, "obj-material", *TEIL])
def test_nichts_von_ausserhalb_wird_geoeffnet_und_die_antwort_verraet_nichts(platte, fremd, art, wie):  # noqa: F811
    if art.startswith("dae") and not _hat("wm.collada_import") or art == "x3d-bild" and not _hat("import_scene.x3d"):
        pytest.skip("dieses Blender liest das Format nicht")
    if art == "fbx-bild" and wie == "absolut":
        wie = "relativ"                             # Blender hängt einen absoluten Pfad an den Ordner an
    antworten = []
    with Waechter(platte.parent, fremd) as w:
        for name in ("da", "nicht"):
            verweis = f"{'../fremd' if wie == 'relativ' else fremd}/{name}{ENDUNG.get(art, '.png')}"
            datei = _baue(art, platte, verweis)
            w.geoeffnet()
            ergebnis = _lade(datei, platte / "aus" / "modell.glb")
            offen = [n for n in w.geoeffnet() if n not in ("laden", ".")]
            assert not offen, f"geöffnet: {offen}"
            antworten.append(ergebnis[:3])
    assert antworten[0] == antworten[1]
    if art in BILD:
        assert ergebnis[0] == "ok" and any("Ein Bild kommt nicht mit" in h for h in ergebnis[2]), ergebnis[:3]
    elif art == "obj-material":
        assert ergebnis[0] == "ok" and any("Farben kommen nicht mit" in h for h in ergebnis[2])
    else:
        assert ergebnis[0] == "abgelehnt" and "fremd" not in ergebnis[1], ergebnis[:3]


@mit_blender
@pytest.mark.parametrize("art", BILD)
def test_eigene_bilder_kommen_mit_und_fehlende_werden_gezaehlt(platte, art):               # noqa: F811
    if art == "dae-bild" and not _hat("wm.collada_import") or art == "x3d-bild" and not _hat("import_scene.x3d"):
        pytest.skip("dieses Blender liest das Format nicht")
    ergebnis = _lade(_baue(art, platte, "eigen.png"), platte / "aus" / "modell.glb")
    assert ergebnis[0] == "ok" and not any("Bild" in h and ("fehlt" in h or "kommt" in h) for h in ergebnis[2]), ergebnis
    if art != "usd-zeit":                           # welches Bild einer Folge gilt, wählt Blender
        assert (platte / "eigen.png").read_bytes() in Path(ergebnis[3]["glb_path"]).read_bytes()
    ergebnis = _lade(_baue(art, platte, "vergessen.png"), platte / "aus" / "modell.glb")
    assert ergebnis[0] == "ok" and any("Ein Bild fehlt neben der Datei" in h for h in ergebnis[2]), ergebnis
    assert not any("ausserhalb" in h for h in ergebnis[2])


def test_auch_eine_gltf_nennt_was_fehlt(platte):                                           # noqa: F811
    (platte / "haus.gltf").write_text(json.dumps(_gltf("vergessen.png", images=[])))
    assert einlass.gltf_bilder_fehlen(platte / "haus.gltf") == 1
    assert any("Ein Bild fehlt" in h for h in _lade(platte / "haus.gltf", platte / "x.glb")[2])
    (platte / "haus.glb").write_bytes(_glb(_gltf("sub/eigen.png")))
    assert not _lade(platte / "haus.glb", platte / "x.glb")[2]


# ── gemischt: das Fremde fällt weg, das Eigene kommt mit ──────────────────────────────

@mit_blender
@pytest.mark.parametrize("wie", ["obj", "usda", "usdc", "dae", "dae.gz"])
def test_neben_einem_fremden_bild_kommen_die_eigenen_mit(platte, fremd, wie):              # noqa: F811
    if wie.startswith("dae") and not _hat("wm.collada_import"):
        pytest.skip("dieses Blender liest das Format nicht")
    fern, eigen = str(fremd / "da.png"), str(platte / "sub" / "eigen.png")
    datei = platte / f"haus.{wie.partition('.')[0]}"
    if wie == "obj":
        (platte / "sub" / "haus.mtl").write_text(
            f"newmtl M\nKd 1 1 1\nmap_Kd eigen.png\nmap_Bump -bm 0.5 ../../fremd/da.png\nnewmtl N\nmap_Kd {eigen}\n")
        datei.write_text(OBJ.format("sub/haus.mtl"))
    elif wie.startswith("dae"):
        text = _dae("sub/eigen.png", fern).encode()
        datei.write_bytes(gzip.compress(text) if wie.endswith("gz") else text)
    else:
        text = USDA.format("sub/eigen.png").replace('info:id = "UsdUVTexture"', 'info:id = "UsdUVTexture"\n'
                                                    f'   asset inputs:zweites = @{fern}@')
        (platte / "quelle.usda").write_text(text)
        if wie == "usda":
            datei.write_text(text)
        else:
            subprocess.run([seams.finde_blender(), "-b", "--factory-startup", "--python-expr",
                            f"from pxr import Sdf; Sdf.Layer.FindOrOpen({str(platte / 'quelle.usda')!r})"
                            f".Export({str(datei)!r})"], check=True, capture_output=True, timeout=300)
    vorher = {p: p.read_bytes() for p in platte.rglob("*") if p.is_file()}
    with Waechter(fremd) as w:
        ergebnis = _lade(datei, platte.parent / "aus" / "modell.glb")
        assert not w.geoeffnet()
    assert ergebnis[0] == "ok", ergebnis
    assert [h for h in ergebnis[2] if "Bild" in h and "mit, es liegt ausserhalb" in h], ergebnis[2]
    assert not any("fehlt" in h for h in ergebnis[2]), ergebnis[2]
    if not wie.startswith("dae"):
        assert Path(eigen).read_bytes() in Path(ergebnis[3]["glb_path"]).read_bytes()
    assert {p: p.read_bytes() for p in platte.rglob("*") if p.is_file()} == vorher, "das Modell bleibt, wie es war"


@mit_blender
def test_ein_in_der_fbx_eingebettetes_bild_kommt_mit(platte, fremd):                       # noqa: F811
    _fbx(platte, "../fremd/da.png", platte / "haus.fbx", eingebettet=True)
    with Waechter(fremd) as w:
        ergebnis = _lade(platte / "haus.fbx", platte / "aus" / "modell.glb")
        assert not w.geoeffnet()
    assert ergebnis[0] == "ok" and not ergebnis[2], ergebnis
    assert _png((9, 8, 7)) in Path(ergebnis[3]["glb_path"]).read_bytes()


@mit_blender
def test_eine_fbx_findet_ihr_bild_im_unterordner_wie_bisher(platte):                       # noqa: F811
    (platte / "sub" / "Wand.png").write_bytes(_png((7, 7, 7)))
    _fbx(platte, "../Alt/Wand.png", platte / "haus.fbx")
    ergebnis = _lade(platte / "haus.fbx", platte / "aus" / "modell.glb")
    assert ergebnis[0] == "ok" and not ergebnis[2], ergebnis
    assert _png((7, 7, 7)) in Path(ergebnis[3]["glb_path"]).read_bytes()


@mit_blender
@pytest.mark.parametrize("verweis", ["{fremd}/da.png", "../fremd/da.png", "http://192.0.2.1/b.png", "bild.png"])
def test_ein_archiv_daneben_nennt_nichts_ausserhalb(platte, fremd, verweis):               # noqa: F811
    with zipfile.ZipFile(platte / "teil.usdz", "w") as z:
        z.writestr("teil.usda", USDA.format(verweis.format(fremd=fremd)))
        z.write(platte / "eigen.png", "bild.png")
    with Waechter(fremd) as w:
        ergebnis = _lade(_baue("usd-verweis", platte, "teil.usdz"), platte / "aus" / "modell.glb")
        assert not w.geoeffnet()
    assert ergebnis[0] == ("ok" if verweis == "bild.png" else "abgelehnt"), ergebnis


TIEF = "/".join("abcdefghijkl")
USD_EBENE = '#usda 1.0\n( defaultPrim = "W"\n subLayers = [@{}@] )\n'


def _hinauf(platte, verweis) -> str:
    """Zwölf Stufen hinauf: aus :data:`TIEF` nur bis zum Modell, vom Arbeitsordner bis zuoberst."""
    return "../" * 12 + str((platte / verweis).resolve())[1:]


def _tief(platte, name, inhalt, oben, rahmen) -> Path:
    (platte / TIEF).mkdir(parents=True, exist_ok=True)
    (platte / TIEF / name).write_text(inhalt)
    (platte / oben).write_text(rahmen.replace("{}", f"{TIEF}/{name}"))
    return platte / oben


def _mit_verweis(platte, verweis) -> Path:
    (platte / "link.png").unlink(missing_ok=True)
    (platte / "link.png").symlink_to(platte / verweis)
    return platte


def _usd_kacheln(platte, verweis) -> Path:
    (platte / "k.1001.png").unlink(missing_ok=True)
    (platte / "k.1001.png").symlink_to(platte / verweis)
    (platte / "haus.usda").write_text(USDA.format("./k.<UDIM>.png"))
    return platte / "haus.usda"


TRICK = {                                                   # alles gemessen: So öffnete Blender die fremde Datei
    "mtl-steuerzeichen": lambda p, v: _obj_mit(p, f"map_Kd\x01{v}"),
    "mtl-nullzeichen": lambda p, v: _obj_mit(p, f"\x00map_Kd {v}"),
    "mtl-anfuehrung": lambda p, v: _obj_mit(p, f'map_Kd sub/."."/."."/{v[3:]}'),
    "mtl-fortsetzung": lambda p, v: _obj_mit(p, f"Ks 1 1 1 \\\nmap_Kd {v}"),
    "mtl-bemerkung": lambda p, v: _obj_mit(p, f"# x \\  \nmap_Kd {v}"),
    "mtl-letzter-teil": lambda p, v: _obj_mit(_mit_verweis(p, v), "map_Kd gibtsnicht/link.png"),
    "mtl-klettert": lambda p, v: _tief(p, "haus.mtl", f"newmtl M\nmap_Kd {_hinauf(p, v)}\n", "haus.obj", OBJ),
    "dae-klettert": lambda p, v: _tief(p, "teil.dae", _dae(_hinauf(p, v)), "haus.dae",
                                       _dae("eigen.png").replace('geometry url="#g"', 'geometry url="{}#g"')),
    "usd-klettert": lambda p, v: _tief(p, "teil.usda", USDA.format(_hinauf(p, v)), "haus.usda", USD_EBENE),
    "usd-ebene-klettert": lambda p, v: _tief(p, "teil.usda", USD_EBENE.format(
        "x/../" + _hinauf(p, v).replace(".png", ".usda")), "haus.usda", USD_EBENE),
    "usd-ebene-klettert-gleich": lambda p, v: _tief(p, "teil.usda", USD_EBENE.format(
        "./" + _hinauf(p, v).replace(".png", ".usda")), "haus.usda", USD_EBENE),
    "usd-kacheln": lambda p, v: _usd_kacheln(p, v),
    "fbx-name-daneben": lambda p, v: _fbx(_mit_verweis(p, v), "C:/x/link.png", p / "haus.fbx") or p / "haus.fbx",
    "usd-format": lambda p, v: _usd_mit(p, "./teil.usda:SDF_FORMAT_ARGS:a=b", v),
    "dae-zwei-ref": lambda p, v: _dae_mit(p, f"<ref>eigen.png</ref><ref>{v}</ref>"),
}


def _obj_mit(platte, zeile) -> Path:
    (platte / "haus.mtl").write_text(f"newmtl M\n{zeile}\n")
    (platte / "haus.obj").write_text(OBJ.format("haus.mtl"))
    return platte / "haus.obj"


def _usd_mit(platte, verweis, fremd) -> Path:
    (platte / "teil.usda").write_text(f'#usda 1.0\n( subLayers = [@{fremd.replace(".png", ".usda")}@] )\n')
    (platte / "haus.usda").write_text(f'#usda 1.0\n( defaultPrim = "W"\n subLayers = [@{verweis}@] )\n'
                                      + USDA.format("").split("\n", 2)[2])
    return platte / "haus.usda"


def _dae_mit(platte, inhalt) -> Path:
    (platte / "haus.dae").write_text(_dae(inhalt))
    return platte / "haus.dae"


@mit_blender
@pytest.mark.parametrize("trick", TRICK)
def test_auch_ein_versteckter_verweis_oeffnet_nichts(platte, fremd, trick):                # noqa: F811
    if trick.startswith("dae") and not _hat("wm.collada_import"):
        pytest.skip("dieses Blender liest das Format nicht")
    antworten = []
    with Waechter(platte.parent, fremd) as w:
        for name in ("da", "nicht"):
            datei = TRICK[trick](platte, f"../fremd/{name}.png")
            w.geoeffnet()
            antworten.append(_lade(datei, platte / "aus" / "modell.glb")[:3])
            assert not [n for n in w.geoeffnet() if n not in ("laden", ".")]
    assert antworten[0] == antworten[1]


@mit_blender
@pytest.mark.parametrize("art, endung", [("obj-bild", ".png"), ("usd-bild", ".png"), ("dae-bild", ".png"),
                                         ("usd-ebene", ".usda")])
def test_blender_sucht_nicht_wo_die_visbox_gestartet_ist(platte, fremd, monkeypatch, art, endung):  # noqa: F811
    if art.startswith("dae") and not _hat("wm.collada_import"):
        pytest.skip("dieses Blender liest das Format nicht")
    monkeypatch.chdir(fremd)
    antworten = []
    with Waechter(fremd) as w:
        for name in ("da", "gibt-es-nicht"):
            datei = _baue(art, platte, name + endung)
            w.geoeffnet()
            antworten.append(_lade(datei, platte / "aus" / "modell.glb")[:3])
            assert not [n for n in w.geoeffnet() if n != "."]
    assert antworten[0] == antworten[1]


# ── Netz und Rechner: abgewiesen, bevor jemand hinsieht ───────────────────────────────

NETZ = ["//rechner/freigabe/b.png", "\\\\rechner\\freigabe\\b.png", "file://rechner/freigabe/b.png",
        "http://192.0.2.1/b.png", "FILE:////rechner/b.png", "C:/b.png", "%5C%5Crechner%5Cb.png"]


@pytest.mark.parametrize("verweis", NETZ)
def test_ein_netzpfad_wird_nicht_angefasst(platte, monkeypatch, verweis):                  # noqa: F811
    angefasst = []
    echt = os.lstat
    monkeypatch.setattr(os, "lstat", lambda p, *a, **k: angefasst.append(str(p)) or echt(p, *a, **k))
    monkeypatch.setattr(os, "stat", lambda p, *a, **k: angefasst.append(str(p)) or echt(p))
    assert einlass.liegt_draussen(verweis, platte)
    assert not [p for p in angefasst if "rechner" in p or "b.png" in p]


@pytest.mark.parametrize("verweis", NETZ[:4])
def test_auch_der_umwandler_fasst_keinen_netzpfad_an(platte, monkeypatch, verweis):         # noqa: F811
    monkeypatch.setitem(sys.modules, "bpy", types.ModuleType("bpy"))
    datei = Path(importeur.__file__).parent / "runners" / "blender_import_runner.py"
    spec = importlib.util.spec_from_file_location("umwandler_ohne_blender", datei)
    umwandler = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(umwandler)
    angefasst = []
    echt = os.lstat
    monkeypatch.setattr(os, "lstat", lambda p, *a, **k: angefasst.append(str(p)) or echt(p, *a, **k))
    monkeypatch.setattr(os, "stat", lambda p, *a, **k: angefasst.append(str(p)) or echt(p))
    assert umwandler._fuehrt_hinaus(verweis, platte, platte)
    # Mit «\\» ist es hier ein Name im Ordner; unter Windows wäre es der Rechner im Netz.
    assert not [p for p in angefasst if ("rechner" in p or "b.png" in p) and not p.startswith(str(platte))]


@mit_blender
@pytest.mark.parametrize("verweis", NETZ[:4])
@pytest.mark.parametrize("art", ["obj-bild", "usd-bild", "usd-verweis", "dae-bild", "fbx-bild"])
def test_ein_netzpfad_erreicht_blender_nicht(platte, tmp_path, monkeypatch, art, verweis):  # noqa: F811
    if art == "dae-bild" and not _hat("wm.collada_import"):
        pytest.skip("dieses Blender liest das Format nicht")
    ergebnis = _lade(_baue(art, platte, verweis), platte / "aus" / "modell.glb")
    assert ergebnis[0] == ("abgelehnt" if art == "usd-verweis" else "ok"), ergebnis
    if art != "usd-verweis":
        assert any("Bild" in h for h in ergebnis[2]), ergebnis
    assert "rechner" not in str(ergebnis[:3])


# ── ohne Blender: was es zu lesen bekommt ─────────────────────────────────────────────

@pytest.mark.parametrize("zeile", [
    "map_Kd ../b.png", "MAP_KD ../b.png", "\tmap_Kd -o 1 1 1 ../b.png", "bump -bm 0.2 ../b.png", "norm ../b.png",
    "map_Kd eigen.png ../b.png", "map_Kd ../b.png eigen.png", 'map_Kd "../b.png"', "refl -type sphere ../b.png",
    "map_Kd \\\n../b.png", "map_Kd sub/../../b.png", "map_Kd ..\\b.png", "map_Kd ordner/b.png", "map_Kd ../a b.png",
    "map_Kd verknuepft.png", "map_Kd weg/verknuepft.png", "map_Kd weg/../../b.png \\\n -s 1 1 1", "map_Kd " + "x " * 80 + "../b.png",
    "map_Kd\x01../b.png", "\x00map_Kd ../b.png", "\x02 map_Kd\x0b\x7f\x01../b.png", 'map_Kd sub/."."/."."/b.png',
    'map_Kd "sub/"../"../b.png', "map_Kd ein_ordner/b.png"])
def test_blender_bekommt_die_zeile_nicht_zu_sehen(platte, tmp_path, zeile):                # noqa: F811
    (platte / "ein ordner").symlink_to(tmp_path)            # Unterstriche liest Blender auch als Leerzeichen
    (platte / "haus.mtl").write_text(f"newmtl M\n{zeile}\nKd 0.5 0.5 0.5\nmap_Ks eigen.png\n")
    (platte / "haus.obj").write_text(OBJ.format("haus.mtl"))
    buehne = tmp_path / "buehne"
    buehne.mkdir()
    bereit = einlass.bereite_vor(platte / "haus.obj", buehne)
    assert bereit["weg"] == 1 and bereit["datei"].parent == buehne
    assert (buehne / "haus.mtl").read_text().split() == "newmtl M Kd 0.5 0.5 0.5 map_Ks eigen.png".split()
    assert (buehne / "eigen.png").read_bytes() == (platte / "eigen.png").read_bytes()
    assert zeile in (platte / "haus.mtl").read_text(), "die eigene Datei bleibt, wie sie war"


@pytest.mark.parametrize("angabe", ["C:\\Projekt\\tex\\eigen.png", "/anderswo/eigen.png", "../../tex/eigen.png",
                                    "-bm 0.5 ../tex/eigen.png", '"D:/Mein Projekt/eigen.png"'])
def test_ein_pfad_vom_anderen_rechner_nimmt_das_bild_daneben(platte, tmp_path, angabe):    # noqa: F811
    buehne = tmp_path / "buehne"
    buehne.mkdir()
    bereit = einlass.bereite_vor(_obj_mit(platte, f"map_Kd {angabe}\nmap_Ks ../b.png"), buehne)
    assert (bereit["weg"], bereit["fehlen"], bereit["ohne_material"]) == (1, 0, False)
    zeilen = (buehne / "haus.mtl").read_text().split("\n")
    assert zeilen[1] == ("map_Kd -bm 0.5 eigen.png" if angabe.startswith("-") else "map_Kd eigen.png")
    assert (buehne / "eigen.png").read_bytes() == (platte / "eigen.png").read_bytes()


@pytest.mark.parametrize("zeile", ["map_Kd texturen/eigen.png", "map_Kd \\\neigen.png", "map_Kd eigen.png \\\n",
                                   "Ks 1 1 \\\n 1\nmap_Kd eigen.png"])
def test_ehrliche_schreibweisen_bleiben_wie_sie_sind(platte, tmp_path, zeile):             # noqa: F811
    datei = _obj_mit(platte, zeile)
    assert einlass.bereite_vor(datei, tmp_path / "gibt-es-nicht") == {
        "datei": datei, "weg": 0, "fehlen": 0, "ohne_material": False}


@pytest.mark.parametrize("endung", ["obj", "dae"])
def test_was_nur_unter_einem_anderen_namen_da_ist_erfaehrt_blender_nicht(platte, tmp_path, endung):  # noqa: F811
    """Visbox findet das Bild, Blender liest den Namen aber anders und suchte ihn ab dem Arbeitsordner."""
    buehne = tmp_path / "buehne"
    buehne.mkdir()
    (platte / TIEF).mkdir(parents=True)
    if endung == "obj":
        (platte / TIEF / "eigen.png").write_bytes(b"x")
        datei = _tief(platte, "haus.mtl", "newmtl M\nmap_Kd ../fehlt.png eigen.png\n", "haus.obj", OBJ)
        kopie = buehne / TIEF / "haus.mtl"
    else:
        ((platte / TIEF).parent / "b%20c.png").write_bytes(b"x")
        datei = _tief(platte, "teil.dae", _dae("../b%20c.png"), "haus.dae",
                      _dae("eigen.png").replace('geometry url="#g"', 'geometry url="{}#g"'))
        kopie = buehne / TIEF / "teil.dae"
    bereit = einlass.bereite_vor(datei, buehne)
    assert (bereit["weg"], bereit["fehlen"]) == (0, 1)
    assert "../" not in kopie.read_text()


def test_unzaehlige_materialdateien_kommen_nicht_mit(platte, tmp_path):                    # noqa: F811
    (platte / "haus.obj").write_text("".join(f"mtllib m{n}.mtl\n" for n in range(10_001)) + "v 0 0 0\n")
    assert einlass.bereite_vor(platte / "haus.obj", tmp_path)["ohne_material"]


def test_eine_fortgesetzte_bemerkung_kostet_kein_bild(platte, tmp_path):                    # noqa: F811
    buehne = tmp_path / "buehne"
    buehne.mkdir()
    datei = _obj_mit(platte, "# C:\\P\\\nmap_Kd C:\\P\\eigen.png\nmap_Ks fehlt.png \\\nnewmtl B\nmap_Kd eigen.png")
    bereit = einlass.bereite_vor(datei, buehne)
    assert (bereit["weg"], bereit["fehlen"]) == (0, 1)
    zeilen = (buehne / "haus.mtl").read_text().splitlines()
    assert [z for z in zeilen if z.startswith(("map", "newmtl B"))] == ["map_Kd eigen.png", "newmtl B", "map_Kd eigen.png"]


@mit_blender
@pytest.mark.parametrize("davor", ["", "./"])
def test_eine_fehlende_ebene_im_ordner_ist_nicht_ausserhalb(platte, davor):                 # noqa: F811
    (platte / "sub" / "teil.usda").write_text(USD_EBENE.format(davor + "../q.usda"))
    (platte / "haus.usda").write_text(USDA.format("").replace('"W"', '"W"\n subLayers = [@./sub/teil.usda@]', 1))
    status, _, hinweise = _lade(platte / "haus.usda", platte / "aus" / "modell.glb")[:3]
    assert status == "ok" and "ausserhalb" not in str(hinweise)


def test_unterstriche_im_ordner_stoeren_ein_vorhandenes_bild_nicht(platte, tmp_path):      # noqa: F811
    ordner = platte / "mein_projekt"
    ordner.mkdir()
    (ordner / "bild_1.png").write_bytes(b"x")
    assert _obj_mit(ordner, f"map_Kd {ordner / 'bild_1.png'}") == einlass.bereite_vor(
        ordner / "haus.obj", tmp_path)["datei"]


def test_ein_ehrliches_modell_wird_an_seinem_ort_gelesen(platte, tmp_path):                # noqa: F811
    for art in ("obj-bild", "dae-bild", "usd-bild"):
        datei = _baue(art, platte, "eigen.png")
        assert einlass.bereite_vor(datei, tmp_path / "gibt-es-nicht")["datei"] == datei


@pytest.mark.parametrize("kodierung", ["utf-8", "utf-16"])
def test_aus_dem_collada_fehlt_nur_der_verweis(platte, tmp_path, kodierung):               # noqa: F811
    text = _dae("../b.png", "Fassade &amp; Süd.png", "&#46;./c.png").replace('"1.0"?', f'"1.0" encoding="{kodierung}"?')
    (platte / "haus.dae").write_bytes(text.encode(kodierung))
    buehne = tmp_path / "buehne"
    buehne.mkdir()
    bereit = einlass.bereite_vor(platte / "haus.dae", buehne)
    assert (bereit["weg"], bereit["fehlen"]) == (2, 1)
    assert bereit["datei"].read_bytes().decode(kodierung) == (
        text.replace("../b.png", "").replace("&#46;./c.png", "").replace("Fassade &amp; Süd.png", ""))


@pytest.mark.parametrize("inhalt, weg", [
    ("<ref>eigen.png</ref><ref>../b.png</ref>", "<ref></ref><ref></ref>"), ("<ref>../b.png</ref>", "<ref></ref>"),
    ("<ref>eigen.png</ref>", None), ("sub/<x>y</x>../../b.png", "<x></x>"), ("a/.<x/>./../b.png", "<x/>"),
    ("<![CDATA[../b.png]]>", "<![CDATA[]]>"), (" <![CDATA[eigen.png]]> ", None), ("../<!-- n -->b.png", "")])
def test_ein_verschachtelter_verweis_im_collada(platte, tmp_path, inhalt, weg):            # noqa: F811
    text = _dae(inhalt)
    (platte / "haus.dae").write_text(text)
    buehne = tmp_path / "buehne"
    buehne.mkdir()
    bereit = einlass.bereite_vor(platte / "haus.dae", buehne)
    assert (bereit["weg"], bereit["fehlen"]) == (0 if weg is None else 1, 0)
    assert bereit["datei"].read_text() == (text if weg is None else text.replace(inhalt, weg))
    ElementTree.parse(bereit["datei"])


@pytest.mark.parametrize("davor, zaehlt", [(" " * 200_000, True), ("x" + " " * 200_000, False), ("\x01\t", True),
                                           ("# mtllib a.mtl mtllib ", False), ("v 0 0 0\n", True)])
def test_mtllib_gilt_nur_am_anfang_der_zeile(platte, davor, zaehlt):                       # noqa: F811
    (platte / "haus.obj").write_text(davor + "mtllib ../b.mtl\nv 0 0 0\n")
    assert einlass.obj_material_draussen(platte / "haus.obj") is zaehlt


def test_eine_leere_obj_wirft_nichts_um(platte, tmp_path):                                 # noqa: F811
    (platte / "haus.obj").touch()
    assert einlass.bereite_vor(platte / "haus.obj", tmp_path)["datei"] == platte / "haus.obj"


def _lange(name):
    worte = " ".join(f"w{n}" for n in range(60))
    if name == "gleiche-zeilen":
        return OBJ.format("haus.mtl"), f"map_Kd {worte}\n" * 3000
    if name == "lauter-andere":
        return OBJ.format("haus.mtl"), "".join(f"map_Kd {n} {worte.replace('w', f'w{n}x')}\n" for n in range(3000))
    if name == "mtllib":
        return "mtllib haus.mtl\n" * 20_000, "newmtl M\n"
    return "#" + "mtllib" * 1_300_000 + "\n", "newmtl M\n"


@pytest.mark.parametrize("name", ["gleiche-zeilen", "lauter-andere", "mtllib", "eine-zeile"])
def test_die_pruefung_laesst_sich_nicht_lange_beschaeftigen(platte, tmp_path, name):       # noqa: F811
    obj, mtl = _lange(name)
    (platte / "haus.obj").write_text(obj)
    (platte / "haus.mtl").write_text(mtl)
    (tmp_path / "buehne").mkdir()
    beginn = time.monotonic()
    bereit = einlass.bereite_vor(platte / "haus.obj", tmp_path / "buehne")
    assert time.monotonic() - beginn < 40 and bereit["ohne_material"] is (name == "lauter-andere")


def test_viele_zeilen_dauern_nicht_lange(platte, tmp_path):                                # noqa: F811
    (platte / "haus.mtl").write_text("newmtl M\n" + "map_Kd eigen.png\n" * 20_000 + "map_Kd " + "-s 1 " * 100_000 + "x\n")
    (platte / "haus.obj").write_text(OBJ.format("haus.mtl"))
    (tmp_path / "buehne").mkdir()
    beginn = time.monotonic()
    einlass.bereite_vor(platte / "haus.obj", tmp_path / "buehne")
    assert time.monotonic() - beginn < 20
