"""A1472 «Eigene glb bleibt liegen»: «Noch einmal laden» überschreibt keine Datei, die jemand selbst in
die Mappe gelegt hat.

**Der Befund (Bau A1406, 22.12.2026):** Eine angefangene Mappe erkennt die Visbox an den Namen darin. Lag
dort eine eigene ``modell.glb``, schrieb der zweite Versuch darüber; war sie eine Verknüpfung, traf es die
Datei dahinter, irgendwo auf der Platte.

Gefahren wie A1406: echter ``server.py``, Umwandler als eigener Prozess mit dem echten Runner.
"""
from __future__ import annotations

import json
import os
import struct
import sys
from pathlib import Path

import pytest

from aiimaging import modellladen
from test_a0851_klick_zum_bild import server_modul  # noqa: F401 (Vorrichtung)
from test_a1339_gleicher_name import _abzug, _lade, _ruf, _stand
from test_a1383_grosse_ifc import FERTIG, IFC, OBJ, umwandler  # noqa: F401 (Vorrichtung)
from test_a1406_wahrer_grund import SPEICHER, _angefangen, _weiter, adresse, ort  # noqa: F401 (Vorrichtungen)


def _glb(kopf: dict, daten: bytes = b"geometrie...") -> bytes:
    text = json.dumps(kopf, separators=(",", ":")).encode()
    text += b" " * (-len(text) % 4)
    return (struct.pack("<4sIIII", b"glTF", 2, 28 + len(text) + len(daten), len(text), 0x4E4F534A) + text
            + struct.pack("<II", len(daten), 0x004E4942) + daten)


#: Wie die glb zuerst auf der Platte steht, bevor der Runner die Merkmale einträgt (``glb_nachtragen``).
ZUERST = _glb({"asset": {"version": "2.0"}, "nodes": [{"name": "Wand", "mesh": 0}, {"name": "Fenster", "mesh": 1}],
               "materials": [{"pbrMetallicRoughness": {"roughnessFactor": 1.0}, "name": "Glas"}, {"name": "Glas\0" "1"}]})
#: Schreibt die glb wie der echte Umwandler: ganz, dann noch einmal mit den Merkmalen.
WANDELT = (f"melde('schreiben'); pathlib.Path(glb).write_bytes({ZUERST!r})\n"
           "runner.glb_nachtragen(glb, {'Wand': {'kind': 'wall'}}, {'Glas': 0.7}, "
           "{'Glas\\0' '1': {'name': 'Glas', 'farbe_srgb': None}})\n"
           f"return {FERTIG!r} | {{'glb_path': glb}}")
#: Blender: schreibt die glb und einen Bericht. Mit ``ohne`` endet er ohne ein Wort.
BLENDER = '''#!{python}
import json, pathlib, sys
a = sys.argv
if {ohne!r}: sys.exit(1)
glb = a[a.index("--glb") + 1]
pathlib.Path(glb).write_bytes({glb!r})
pathlib.Path(a[a.index("--report") + 1]).write_text(json.dumps({fertig!r} | {{"glb_path": glb}}))
'''
FREMD = _glb({"asset": {"version": "2.0", "generator": "anderes Programm"}}, b"mein Haus...")
NAMEN = {"modell.glb": FREMD, "modell.glb.teil": FREMD[:40], "modell_import.json": b'{"mein": 1}'}
LIEGT = "Die bisherige «{}» liegt jetzt in der Mappe «haus» als «{}»."


@pytest.fixture
def blender(tmp_path, monkeypatch):
    def stelle(ohne=False):
        programm = tmp_path / "blender"
        programm.write_text(BLENDER.format(python=sys.executable, ohne=ohne, glb=ZUERST, fertig=FERTIG))
        programm.chmod(0o755)
        monkeypatch.setenv("AIIMAGING_BLENDER", str(programm))
    return stelle


@pytest.fixture
def fertig(umwandler, tmp_path) -> bytes:  # noqa: F811
    """Stellt den Umwandler ein und gibt die glb zurück, die er schreibt."""
    umwandler(WANDELT)
    (tmp_path / "vorlauf" / "Start").mkdir(parents=True)
    r = modellladen.lade(tmp_path / "vorlauf" / "Start", "haus.ifc", IFC)
    assert r["satz"].startswith("Mappe «haus» angelegt.")
    inhalt = (r["mappe"] / "modell.glb").read_bytes()
    assert inhalt != ZUERST and b"transmissionFactor" in inhalt and b"u0000" not in inhalt
    return inhalt


def _noch_einmal(ort, name="haus.ifc", inhalt=IFC) -> dict:  # noqa: F811
    r = modellladen.lade(ort / "Start", name, inhalt)
    assert r["stand"] != "geladen" or r["mappe"] == ort / "haus", r["satz"]
    return r


# ------------------------------------------------------------------ Satz 1: die eigene glb

@pytest.mark.parametrize("weg", ["Knopf", "Datei"])
def test_starttest_die_eigene_glb_liegt_daneben(fertig, adresse, ort, weg):  # noqa: F811
    mappe = _angefangen(ort)
    (mappe / "modell.glb").write_bytes(FREMD)
    if weg == "Knopf":
        assert _ruf(adresse, _weiter(mappe), b"")[0] == 202
        laden = _stand(adresse)["laden"]
    else:
        laden = _lade(adresse, IFC, "haus.ifc")
    assert laden["stand"] == "geladen" and laden["mappe"] == "haus"
    assert (mappe / "modell-beiseite.glb").read_bytes() == FREMD
    assert (mappe / "modell.glb").read_bytes() == fertig
    assert LIEGT.format("modell.glb", "modell-beiseite.glb") in laden["satz"]


@pytest.mark.parametrize("ziel", ["fremd", "gleich"])
@pytest.mark.parametrize("gelingt", [True, False])
def test_hinter_einer_verknuepfung_bleibt_die_datei_unberuehrt(fertig, umwandler, ort, tmp_path, ziel, gelingt):  # noqa: F811
    dahinter = tmp_path / "Haus Archiv.glb"
    dahinter.write_bytes(FREMD if ziel == "fremd" else fertig)
    vorher = (dahinter.read_bytes(), dahinter.stat().st_ino, dahinter.stat().st_mtime_ns)
    mappe = _angefangen(ort)
    (mappe / "modell.glb").symlink_to(dahinter)
    if not gelingt:
        umwandler("pathlib.Path(glb).write_bytes(b'glTF' + bytes(8)); raise MemoryError()")
    satz = _noch_einmal(ort)["satz"]
    assert (dahinter.read_bytes(), dahinter.stat().st_ino, dahinter.stat().st_mtime_ns) == vorher
    link = mappe / ("modell-beiseite.glb" if gelingt else "modell.glb")
    assert os.readlink(link) == str(dahinter)
    if gelingt:
        assert not (mappe / "modell.glb").is_symlink() and (mappe / "modell.glb").read_bytes() == fertig
        assert LIEGT.format("modell.glb", "modell-beiseite.glb") in satz
    else:
        assert satz == SPEICHER and sorted(p.name for p in mappe.iterdir()) == ["modell.glb", "quelle"]


# ------------------------------------------------------------------ Satz 2: jeder andere Name

@pytest.mark.parametrize("name", NAMEN)
@pytest.mark.parametrize("quelle", ["haus.ifc", "haus.obj"])
def test_jede_datei_unter_einem_namen_des_ladens_bleibt(fertig, blender, ort, quelle, name):  # noqa: F811
    blender()
    inhalt = {"haus.ifc": IFC, "haus.obj": OBJ}[quelle]
    mappe = _angefangen(ort, inhalt, quelle)
    (mappe / name).write_bytes(NAMEN[name])
    r = _noch_einmal(ort, quelle, inhalt)
    assert r["stand"] == "geladen"
    (wo,) = [p.name for p in mappe.iterdir() if p.is_file() and p.read_bytes() == NAMEN[name]]
    assert (wo == name) is ("bisherige" not in r["satz"]), "genannt wird, was nicht mehr so heisst"
    assert wo == name or LIEGT.format(name, wo) in r["satz"]


def test_braucht_das_laden_den_namen_nicht_heisst_die_datei_weiter_so(ort):  # noqa: F811
    """Eine glb wird nicht umgewandelt: Die Mappe zeigt auf die Quelldatei."""
    mappe = _angefangen(ort, FREMD, "haus.glb")
    for name, inhalt in NAMEN.items():
        (mappe / name).write_bytes(inhalt)
    r = _noch_einmal(ort, "haus.glb", FREMD)
    assert r["stand"] == "geladen" and "bisherige" not in r["satz"]
    assert {n: (mappe / n).read_bytes() for n in NAMEN} == NAMEN and len(list(mappe.iterdir())) == 5


def test_ein_fremder_bericht_gilt_nicht_als_antwort_von_blender(blender, ort):  # noqa: F811
    blender(ohne=True)
    mappe = _angefangen(ort, OBJ, "haus.obj")
    (mappe / "modell_import.json").write_text(json.dumps(FERTIG | {"glb_path": "/anderswo/modell.glb"}))
    (mappe / "modell.glb").write_bytes(FREMD)
    vorher = _abzug(mappe)
    assert _noch_einmal(ort, "haus.obj", OBJ)["stand"] == "fehler" and _abzug(mappe) == vorher


def test_ist_der_platz_daneben_belegt_wird_gezaehlt(fertig, ort):  # noqa: F811
    mappe = _angefangen(ort)
    (mappe / "modell.glb").write_bytes(FREMD)
    (mappe / "modell-beiseite.glb").write_bytes(FREMD + b"2")
    satz = _noch_einmal(ort)["satz"]
    assert (mappe / "modell-beiseite.glb").read_bytes() == FREMD + b"2"
    assert (mappe / "modell-beiseite-2.glb").read_bytes() == FREMD
    assert LIEGT.format("modell.glb", "modell-beiseite-2.glb") in satz


# ------------------------------------------------------------------ Satz 3: der eigene Rest

def _reste(fertig: bytes, mappe) -> dict:
    bericht = json.dumps(FERTIG | {"glb_path": str(mappe / "modell.glb")}).encode()
    return {"leere glb": ("modell.glb", b""), "halbe glb": ("modell.glb", fertig[:-5]),
            "ganze glb": ("modell.glb", fertig), "vor den Merkmalen": ("modell.glb", ZUERST),
            "halb vor den Merkmalen": ("modell.glb", ZUERST[:-5]),
            "vor den Merkmalen, halber Kopf": ("modell.glb", ZUERST[:ZUERST.index(b'"Glas\\u') + 3]),
            "halbe Zwischendatei": ("modell.glb.teil", fertig[:60]),
            "Bericht": ("modell_import.json", bericht), "leerer Bericht": ("modell_import.json", b""),
            "halber Bericht": ("modell_import.json", bericht[:30]),
            "Bericht einer Absage": ("modell_import.json", b'{"status": "error", "glb_path": null, "error": "zu"}'),
            "halbe Projektdatei": ("tmpab_1cd2e.tmp", b'{\n  "schema": "visbox.projekt/v1",\n  "na'),
            "leere Projektdatei": ("tmpab_1cd2e.tmp", b"")}


@pytest.mark.parametrize("rest", _reste(b"", Path("haus")))
def test_vom_eigenen_versuch_bleibt_nichts(fertig, blender, ort, rest):  # noqa: F811
    name, inhalt = _reste(fertig, ort / "haus")[rest]
    quelle, daten = "haus.ifc", IFC
    if "Bericht" in rest:                         # den legt nur Blender ab
        blender()
        quelle, daten = "haus.obj", OBJ
    mappe = _angefangen(ort, daten, quelle)
    (mappe / name).write_bytes(inhalt)
    r = _noch_einmal(ort, quelle, daten)
    assert r["stand"] == "geladen" and "bisherige" not in r["satz"]
    da = {"modell.glb", "projekt.json", "quelle"} | ({"modell_import.json"} if "Bericht" in rest else set())
    assert {p.name for p in mappe.iterdir()} == da


def test_wo_auch_immer_das_schreiben_abbrach_es_ist_der_eigene_rest(fertig, tmp_path):  # noqa: F811
    (tmp_path / "modell.glb").write_bytes(fertig)
    datei = tmp_path / "modell-beiseite.glb"
    ab = ZUERST.index(b",") + 1
    for ganz, von in ((ZUERST, ab), (fertig, 0)):
        for laenge in range(von, len(ganz) + 1):
            datei.write_bytes(ganz[:laenge])
            assert modellladen._eigener_rest(datei, "modell.glb", tmp_path), (laenge, ganz[:laenge][-30:])


def _erst_beim_nachtragen(zuerst: dict) -> dict:
    """Was der Umwandler erst mit den Merkmalen setzt oder wegnimmt (Gegenlesung R1). Steht es schon vorher
    anders da, war es jemand anderes; bis R1 galt die Datei als eigener Rest und wurde gelöscht."""
    def anders(nummer=0, benutzt=None, **felder):
        neu = json.loads(json.dumps(zuerst))
        neu["materials"][nummer].update(felder)
        return _glb(neu | ({"extensionsUsed": [benutzt]} if benutzt else {}))
    glas, lack = "KHR_materials_transmission", "KHR_materials_clearcoat"
    rauh = {"pbrMetallicRoughness": {"roughnessFactor": 0.15}}
    ohne = json.loads(json.dumps(zuerst))
    del ohne["nodes"][0]["mesh"]
    return {"Rauheit": anders(**rauh), "Rauheit am zweiten": anders(1, **rauh),
            "Rauheit, halber Kopf": anders(**rauh)[:-40],
            "eigenes Glas": anders(benutzt=glas, extensions={glas: {"transmissionFactor": 0.9}}),
            "Lack": anders(benutzt=lack, extensions={lack: {"clearcoatFactor": 1}}),
            "Erweiterung nur genannt": anders(benutzt=lack), "durchsichtig": anders(alphaMode="BLEND"),
            "Notiz hinter dem Nullzeichen": anders(1, name="Glas\0" "1 meine Notiz"),
            "eigene Merkmale": anders(extras={"meins": 1}),
            "etwas weggenommen, halber Kopf": _glb(ohne)[:-40]}


def _anders(fertig: bytes) -> dict:
    """Dem eigenen Rest zum Verwechseln ähnlich, und doch von jemandem bearbeitet."""
    kopf = json.loads(fertig[20:20 + int.from_bytes(fertig[12:16], "little")])
    eigenes = json.loads(json.dumps(kopf))
    eigenes["materials"][1]["name"] = "Eiche geölt"
    matt = json.loads(json.dumps(kopf))
    matt["materials"][0]["pbrMetallicRoughness"]["roughnessFactor"] = 0.9
    zuerst = json.loads(ZUERST[20:20 + int.from_bytes(ZUERST[12:16], "little")])
    umbenannt, stoff = json.loads(json.dumps(zuerst)), json.loads(json.dumps(zuerst))
    umbenannt["nodes"][0]["name"] = "Meine Wand"
    stoff["materials"][1]["name"] = "Eiche geölt"
    return _erst_beim_nachtragen(zuerst) | {
            "andere Geometrie": _glb(kopf, b"geometrie..!"), "eigenes Material": _glb(eigenes), "matt": _glb(matt),
            "andere Geometrie, ohne Merkmale": _glb(zuerst, b"geometrie..!"),
            "umbenannt, halber Kopf": _glb(umbenannt)[:ZUERST.index(b'"Glas\\u') + 12],
            "mehr Knoten, halber Kopf": _glb({**zuerst, "nodes": zuerst["nodes"] * 2})[:150],
            "eigenes Material, ohne Merkmale": _glb(stoff), "umbenannt": _glb(umbenannt), "angehängt": fertig + b"mein",
            "anderer Anfang": b"mein" + fertig[4:-5], "kein Bild": b"mein",
            "tief verschachtelt": struct.pack("<4sIIII", b"glTF", 2, 400020, 400000, 0x4E4F534A) + b"[" * 200000
            + b"]" * 200000, "Kopf ohne Inhalt": struct.pack("<4sII", b"glTF", 2, 999) + b"\xff" * 30}


@pytest.mark.parametrize("fall", ["andere Geometrie", "eigenes Material", "matt", "umbenannt", "angehängt",
                                  "andere Geometrie, ohne Merkmale", "eigenes Material, ohne Merkmale",
                                  "umbenannt, halber Kopf", "mehr Knoten, halber Kopf",
                                  "anderer Anfang", "kein Bild", "tief verschachtelt",
                                  "Kopf ohne Inhalt", *_erst_beim_nachtragen({"nodes": [{"mesh": 0}], "materials": [{}, {}]})])
def test_im_zweifel_bleibt_die_datei(fertig, ort, fall):  # noqa: F811
    mappe = _angefangen(ort)
    inhalt = _anders(fertig)[fall]
    (mappe / "modell.glb").write_bytes(inhalt)
    assert LIEGT.format("modell.glb", "modell-beiseite.glb") in _noch_einmal(ort)["satz"]
    assert (mappe / "modell-beiseite.glb").read_bytes() == inhalt


def test_der_bericht_zu_einer_anderen_mappe_bleibt(blender, ort):  # noqa: F811
    blender()
    mappe = _angefangen(ort, OBJ, "haus.obj")
    bericht = json.dumps(FERTIG | {"glb_path": str(ort / "turm" / "modell.glb")}).encode()
    (mappe / "modell_import.json").write_bytes(bericht)
    assert LIEGT.format("modell_import.json", "modell_import-beiseite.json") in _noch_einmal(ort, "haus.obj", OBJ)["satz"]
    assert (mappe / "modell_import-beiseite.json").read_bytes() == bericht


@pytest.mark.parametrize("dazu", [{"meins": "Dach fehlt noch"}, {"warnungen": ["Dach fehlt noch"]},
                                  {"status": "error", "glb_path": None, "error": "zu", "meins": 1}],
                         ids=["dazugeschrieben", "geändert", "Absage mit Zusatz"])
def test_ein_bericht_mit_fremdem_zusatz_bleibt(blender, ort, dazu):  # noqa: F811
    blender()
    mappe = _angefangen(ort, OBJ, "haus.obj")
    bericht = json.dumps(dazu if "status" in dazu else FERTIG | {"glb_path": str(mappe / "modell.glb")} | dazu).encode()
    (mappe / "modell_import.json").write_bytes(bericht)
    assert LIEGT.format("modell_import.json", "modell_import-beiseite.json") in _noch_einmal(ort, "haus.obj", OBJ)["satz"]
    assert (mappe / "modell_import-beiseite.json").read_bytes() == bericht


def test_eine_fremde_tmp_datei_bleibt(fertig, ort):  # noqa: F811
    mappe = _angefangen(ort)
    (mappe / "tmpab_1cd2e.tmp").write_bytes(b"mein")
    _noch_einmal(ort)
    assert (mappe / "tmpab_1cd2e.tmp").read_bytes() == b"mein"


# ------------------------------------------------------------------ der zweite Versuch gelingt nicht

@pytest.mark.parametrize("inhalt", [FREMD, FREMD[:40]], ids=["fremde glb", "halbe glb"])
def test_scheitert_auch_der_zweite_versuch_ist_alles_wie_vorher(umwandler, ort, inhalt):  # noqa: F811
    umwandler("pathlib.Path(glb).write_bytes(b'glTF' + bytes(8)); raise MemoryError()")
    mappe = _angefangen(ort)
    for name in NAMEN:
        (mappe / name).write_bytes(inhalt)
    vorher = _abzug(mappe)
    assert _noch_einmal(ort)["satz"] == SPEICHER and _abzug(mappe) == vorher
    assert modellladen.angefangen(mappe)["datei"] == "haus.ifc"


def test_ist_der_name_danach_besetzt_sagt_der_satz_den_ort(umwandler, ort):  # noqa: F811
    """Während des Versuchs legte jemand noch eine modell.glb hin. Beide bleiben."""
    zweite = _glb({"asset": {"version": "2.0"}}, b"noch ein Haus...")
    umwandler(f"pathlib.Path(glb).write_bytes({zweite!r}); raise MemoryError()")
    mappe = _angefangen(ort)
    (mappe / "modell.glb").write_bytes(FREMD)
    assert _noch_einmal(ort)["satz"] == SPEICHER + " " + LIEGT.format("modell.glb", "modell-beiseite.glb")
    assert (mappe / "modell.glb").read_bytes() == zweite
    assert (mappe / "modell-beiseite.glb").read_bytes() == FREMD


@pytest.mark.parametrize("geht_nicht", NAMEN)
def test_laesst_sich_etwas_nicht_beiseitelegen_beginnt_das_laden_nicht(fertig, ort, monkeypatch, geht_nicht):  # noqa: F811
    mappe = _angefangen(ort)
    for name in NAMEN:
        (mappe / name).write_bytes(FREMD[:40])            # sieht aus wie eine halbe glb des Umwandlers
    vorher, echt = _abzug(mappe), Path.rename

    def rename(datei, ziel):
        if datei.name == geht_nicht:
            raise PermissionError(13, "Permission denied")
        return echt(datei, ziel)
    monkeypatch.setattr(Path, "rename", rename)
    assert _noch_einmal(ort)["stand"] == "fehler" and _abzug(mappe) == vorher


def test_hart_beendet_nach_dem_beiseitelegen_macht_der_dritte_versuch_fertig(fertig, ort):  # noqa: F811
    """Der zweite Versuch legte die fremde glb daneben und endete mitten im Schreiben."""
    mappe = _angefangen(ort)
    (mappe / "modell-beiseite.glb").write_bytes(FREMD)
    (mappe / "modell-beiseite-2.glb").write_bytes(ZUERST)
    (mappe / "modell_import-beiseite.json").write_bytes(b'{"mein": 1}')
    (mappe / "modell.glb").write_bytes(fertig[:-5])
    assert modellladen.angefangen(mappe)["datei"] == "haus.ifc"
    satz = _noch_einmal(ort)["satz"]
    assert LIEGT.format("modell.glb", "modell-beiseite.glb") in satz and satz.count("bisherige") == 1
    assert _abzug(mappe) | {"projekt.json": b""} == {
        "modell.glb": fertig, "modell-beiseite.glb": FREMD, "modell_import.json": b'{"mein": 1}',
        "projekt.json": b"", "quelle/f1/haus.ifc": IFC}


@pytest.mark.parametrize("name", ["modell-beiseite.png", "modell-beiseite-x.glb", "modell-beiseite.glb.zip",
                                  "beiseite.glb", "tmpab_1cd2e-beiseite.tmp"])
def test_andere_namen_machen_die_mappe_weiter_zu_einer_fremden(ort, name):  # noqa: F811
    mappe = _angefangen(ort)
    (mappe / name).write_bytes(b"mein")
    assert modellladen.angefangen(mappe) is None
