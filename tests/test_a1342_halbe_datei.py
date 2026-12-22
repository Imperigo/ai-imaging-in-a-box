"""A1342 «Halbe Datei wird erkannt»: eine abgeschnittene Datei wird abgewiesen, eine ganze nie.

Der Befund der Suche vom 22.12.2026: Der Einlass sah nur den Kopf an. Aus einer beim Kopieren
abgebrochenen IFC wurden 3 statt 8 Bauteile, mit dem Satz «Damit lässt sich rechnen».

Geprüft wird der Weg des Produkts (``modellladen.lade``, ``arbeitsgang.ersetze_modell``) und
der Einlass selbst. Die Endformen unten sind an echten Exporten abgelesen (rund 60 öffentliche
Dateien, Tabelle beim Auftrag); die Dateien hier sind synthetisch (Regel 3).
"""
from __future__ import annotations

import importlib.util
import json
import struct
import sys
import time
from pathlib import Path

import pytest

from aiimaging import arbeitsgang, einlass, kette, modellladen, projekt

WURZEL = Path(__file__).resolve().parents[1]
MB = 1024 * 1024


def _werkzeug(datei: str):
    name = datei.removesuffix(".py") + "_fuer_a1342"
    spez = importlib.util.spec_from_file_location(name, WURZEL / "tools" / datei)
    modul = importlib.util.module_from_spec(spez)
    sys.modules[name] = modul
    spez.loader.exec_module(modul)
    return modul


GLB = _werkzeug("make_test_glb.py").baue_glb(
    [("Wand", (0, 0, 0), (6, 3, 0.3)), ("Decke", (0, 3, 0), (6, 3.2, 4))])


@pytest.fixture(scope="module")
def ifc(tmp_path_factory) -> bytes:
    ziel = tmp_path_factory.mktemp("ifc") / "haus.ifc"
    return _werkzeug("make_test_ifc.py").erzeuge_ifc(ziel).read_bytes()


@pytest.fixture
def umwandlung(monkeypatch):
    """Umwandlung und Raumleser der IFC an der Prozessgrenze; gezählt wird, was ankam."""
    angekommen: list[str] = []

    def wandle(quelle, ziel, **kw):
        angekommen.append(Path(quelle).name)
        Path(ziel).write_bytes(GLB)
        return {"status": "ok", "glb_path": str(ziel), "up_axis": "Y", "n_elements": 2}

    monkeypatch.setattr(kette.seams, "ifc_zu_glb", wandle)
    monkeypatch.setattr(kette.seams, "ifc_raeume",
                        lambda pfad, **kw: {"status": "ok", "raeume": []})
    return angekommen


@pytest.fixture
def start(tmp_path):
    return tmp_path / "mappen" / "Startbau"


def _sichte(tmp_path, name: str, inhalt: bytes) -> dict:
    pfad = tmp_path / name
    pfad.write_bytes(inhalt)
    return einlass.sichte(pfad)


def _ist_absage(satz: str) -> None:
    assert "unvollständig übertragen" in satz, satz
    assert "noch einmal" in satz, f"kein nächster Schritt: {satz}"


# ================================================== IFC: abgeschnitten

@pytest.mark.parametrize("anteil", [0.4, 0.7, 0.95])
def test_halbe_ifc_gibt_keine_mappe(ifc, umwandlung, start, anteil):
    ergebnis = modellladen.lade(start, "Haus.ifc", ifc[:int(len(ifc) * anteil)])
    assert ergebnis["stand"] == "fehler", ergebnis
    _ist_absage(ergebnis["satz"])
    assert "Schlusszeile" in ergebnis["satz"]
    assert umwandlung == [], "die halbe Datei ging trotzdem in die Umwandlung"
    assert not (start.parent / "Haus").exists()


def test_halbe_neue_fassung_ersetzt_das_modell_nicht(ifc, umwandlung, start):
    mappe = modellladen.lade(start, "Haus.ifc", ifc)["mappe"]
    vorher = (mappe / "projekt.json").read_bytes(), (mappe / "modell.glb").read_bytes()
    ergebnis = modellladen.lade(start, "Haus.ifc", ifc[:len(ifc) // 2])
    assert ergebnis["stand"] == "fehler", ergebnis
    _ist_absage(ergebnis["satz"])
    assert ((mappe / "projekt.json").read_bytes(), (mappe / "modell.glb").read_bytes()) == vorher


def test_halbe_ifc_ueber_den_pfad_wird_abgelehnt(ifc, umwandlung, tmp_path):
    quelle = tmp_path / "haus.ifc"
    quelle.write_bytes(ifc[:len(ifc) // 2])
    bericht = arbeitsgang.lege_an(tmp_path / "mappe", quelle)["import_bericht"]
    assert bericht["status"] == "abgelehnt" and umwandlung == []
    _ist_absage(f"{bericht['grund']} {bericht['naechster_schritt']}")


@pytest.mark.parametrize("rest", [
    pytest.param(lambda b: b[:b.rindex(b"END-ISO")], id="genau vor der Schlusszeile"),
    pytest.param(lambda b: b[:b.rindex(b"END-ISO") + 9], id="mitten in der Schlusszeile"),
    pytest.param(lambda b: b[:len(b) // 2] + bytes(len(b) - len(b) // 2),
                 id="Platz reserviert, Rest Nullen"),
    pytest.param(lambda b: b[:len(b) // 2] + bytes(5 * MB), id="lange Nullen"),
])
def test_ifc_ohne_schlusszeile(ifc, tmp_path, rest):
    befund = _sichte(tmp_path, "haus.ifc", rest(ifc))
    assert befund["brauchbar"] is False, befund["grund"]
    _ist_absage(f"{befund['grund']} {befund['naechster_schritt']}")


# ================================================== IFC: ganz

ENDE = b"END-ISO-10303-21;"


@pytest.mark.parametrize("endung", [
    pytest.param(b"ENDSEC;\n" + ENDE + b"\n", id="KosmoOrbit, Blender mit Bonsai"),
    pytest.param(b"ENDSEC;\r\n" + ENDE + b"\r\n", id="Archicad 27 bis 29"),
    pytest.param(b"ENDSEC;\r\n\r\n" + ENDE + b"\r\n", id="Archicad 20, Revit bis 22, Tekla"),
    pytest.param(b"ENDSEC;\r\n\r\n" + ENDE, id="Revit ab 23, ohne Zeilenende"),
    pytest.param(b"\r\n\r\nENDSEC;\r\n" + ENDE + b"\r\n", id="SketchUp"),
    pytest.param(b"ENDSEC;\r" + ENDE + b"\r", id="Mac-Zeilenende"),
    pytest.param(b"ENDSEC;" + ENDE, id="alles auf einer Zeile"),
    pytest.param(b"ENDSEC;\n" + ENDE + b"\n\n \t\n\n", id="Leerzeilen und Leerzeichen"),
    pytest.param(b"ENDSEC;\n" + ENDE + b"\n/* geprueft */\n", id="Kommentar danach"),
    pytest.param(b"ENDSEC;\n/* Ende */" + ENDE + b"\n", id="Kommentar davor"),
    pytest.param(b"ENDSEC;\n" + ENDE + b"\n/*" + b"x" * 200_000 + b"*/\n", id="langer Kommentar"),
    pytest.param(b"ENDSEC;\n" + ENDE + b"\nSIGNATURE;\nTUlJ\nENDSEC;\n", id="Signatur nach Norm"),
    pytest.param(b"ENDSEC;\nEND-ISO-10303-21 ;\n", id="Leerzeichen vor dem Strichpunkt"),
    pytest.param(b"ENDSEC;\nEND-ISO-10303-21\n", id="ohne Strichpunkt"),
    pytest.param(b"endsec;\nend-iso-10303-21;\n", id="klein geschrieben"),
    pytest.param(b"ENDSEC;\n" + ENDE + b"\n\x1a", id="DOS-Dateiende"),
    pytest.param(b"ENDSEC;\n" + ENDE + bytes(4096), id="mit Nullen aufgefuellt"),
    pytest.param(b"ENDSEC;\n" + ENDE + b"\n" * (5 * MB), id="sehr viele Leerzeilen"),
])
def test_ganze_ifc_bleibt_zugelassen(ifc, tmp_path, endung):
    rumpf = ifc[:ifc.rindex(b"ENDSEC;")]
    befund = _sichte(tmp_path, "haus.ifc", rumpf + endung)
    assert befund["brauchbar"] is True, befund["grund"]


def test_ganze_ifc_wird_zur_mappe(ifc, umwandlung, start):
    ergebnis = modellladen.lade(start, "Haus.ifc", ifc.replace(b"\n", b"\r\n").rstrip())
    assert ergebnis["stand"] == "geladen", ergebnis
    assert projekt.oeffne(ergebnis["mappe"])["projekt"]["import"]["status"] == "ok"


@pytest.mark.parametrize("ende", [b"", ENDE], ids=["halb", "ganz"])
def test_500_mb_unter_einer_sekunde(ifc, tmp_path, ende):
    """Gelesen wird nur das Ende. Die Datei ist dünn belegt und kostet keinen Plattenplatz."""
    pfad = tmp_path / "gross.ifc"
    with pfad.open("wb") as datei:
        datei.write(ifc[:2000])
        datei.seek(500 * MB)
        datei.write(b"#9=IFCWALL();\n" * 1000 + ende)
    beginn = time.monotonic()
    fehlt = einlass._ist_abgeschnitten(pfad, "IFC")
    assert time.monotonic() - beginn < 1.0
    assert bool(fehlt) is (ende == b"")


# ================================================== glb und glTF

def test_halbe_glb_gibt_keine_mappe(start):
    ergebnis = modellladen.lade(start, "Haus.glb", GLB[:-40])
    assert ergebnis["stand"] == "fehler", ergebnis
    _ist_absage(ergebnis["satz"])
    assert not (start.parent / "Haus").exists()


@pytest.mark.parametrize("inhalt", [GLB, GLB + b"\0" * 7], ids=["genau", "laenger als gemeldet"])
def test_ganze_glb_bleibt_zugelassen(tmp_path, inhalt):
    assert _sichte(tmp_path, "haus.glb", inhalt)["brauchbar"] is True


def test_alte_glb_fassung_bekommt_ihren_eigenen_satz(tmp_path):
    """An einer echten Datei gefunden: Fassung 1 mit falscher Länge ist zu alt, nicht halb."""
    alt = b"glTF" + struct.pack("<II", 1, len(GLB) + 33) + GLB[12:]
    befund = _sichte(tmp_path, "haus.glb", alt)
    assert befund["brauchbar"] is False and "Fassung 1" in befund["grund"], befund["grund"]


def _gltf(puffer: list) -> bytes:
    return json.dumps({"asset": {"version": "2.0"}, "buffers": puffer}).encode()


def test_halbe_gltf_ist_kein_lesbarer_text(tmp_path):
    befund = _sichte(tmp_path, "haus.gltf", _gltf([])[:-5])
    assert befund["brauchbar"] is False
    _ist_absage(befund["naechster_schritt"])


def test_gltf_mit_halber_nebendatei(tmp_path):
    (tmp_path / "haus süd.bin").write_bytes(bytes(60))
    text = _gltf([{"uri": "haus%20s%C3%BCd.bin", "byteLength": 100}])
    befund = _sichte(tmp_path, "haus.gltf", text)
    assert befund["brauchbar"] is False
    assert "haus süd.bin" in befund["grund"]
    _ist_absage(f"{befund['grund']} {befund['naechster_schritt']}")


@pytest.mark.parametrize("puffer", [
    [{"uri": "haus.bin", "byteLength": 100}],
    [{"uri": "haus.bin", "byteLength": 98}],
    [{"uri": "data:application/octet-stream;base64,AAAA", "byteLength": 3}],
    [{"uri": "https://beispiel.invalid/haus.bin", "byteLength": 9}],
    [{"uri": "fehlt.bin", "byteLength": 9}],
    [{"byteLength": 9}, {"uri": 5, "byteLength": 9}, {"uri": "haus.bin", "byteLength": "x"}, 7],
], ids=["genau", "aufgefuellt", "eingebettet", "Netz", "fehlt", "kaputte Angaben"])
def test_gltf_ohne_beleg_bleibt_zugelassen(tmp_path, puffer):
    (tmp_path / "haus.bin").write_bytes(bytes(100))
    assert _sichte(tmp_path, "haus.gltf", _gltf(puffer))["brauchbar"] is True


# ================================================== FBX

def _fbx(fassung: int, *, abschluss: bool = True) -> bytes:
    """Eine binäre FBX aus drei obersten Knoten, wie die Programme sie schreiben."""
    form = "<QQQB" if fassung >= 7500 else "<IIIB"
    roh = b"Kaydara FBX Binary  \x00\x1a\x00" + struct.pack("<I", fassung)
    for name, laenge in ((b"FBXHeaderExtension", 200), (b"Objects", 90_000), (b"Connections", 80)):
        ende = len(roh) + struct.calcsize(form) + len(name) + laenge
        roh += struct.pack(form, ende, 0, 0, len(name)) + name + b"\x01" * laenge
    if abschluss:
        roh += bytes(struct.calcsize(form)) + b"\xfa\xbc\xab" * 40
    return roh


@pytest.mark.parametrize("fassung", [7400, 7700])
def test_fbx_ganz_und_halb(tmp_path, fassung):
    roh = _fbx(fassung)
    assert _sichte(tmp_path, "haus.fbx", roh)["brauchbar"] is True
    knoten = len(_fbx(fassung, abschluss=False))
    mitten_im_abschluss = knoten + (15 if fassung >= 7500 else 10)
    for laenge in (100, 5000, 90_000, knoten - 1, mitten_im_abschluss):
        befund = _sichte(tmp_path, "haus.fbx", roh[:laenge])
        assert befund["brauchbar"] is False, laenge
        _ist_absage(f"{befund['grund']} {befund['naechster_schritt']}")


@pytest.mark.parametrize("inhalt", [
    _fbx(7400, abschluss=False),
    b"Kaydara FBX Binary  \x00\x1a\x01" + b"\x01" * 400,
    b"Kaydara FBX Binary  \x00\x1a\x00" + struct.pack("<I", 7400) + struct.pack("<IIIB", 5, 0, 0, 1)
    + b"\x01" * 400,
], ids=["ohne Abschluss", "andere Byte-Reihenfolge", "Kette laeuft rueckwaerts"])
def test_fbx_ohne_beleg_bleibt_zugelassen(tmp_path, inhalt):
    assert _sichte(tmp_path, "haus.fbx", inhalt)["brauchbar"] is True


# ================================================== OBJ: kein Ende im Format

def test_obj_sagt_dass_vollstaendigkeit_offen_ist(tmp_path):
    befund = _sichte(tmp_path, "haus.obj", b"v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n")
    assert befund["brauchbar"] is True
    assert any("weder Länge noch Schlusszeile" in h for h in befund["hinweise"]), befund["hinweise"]
