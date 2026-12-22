"""A1212 «Kette in einem Befehl»: ``visbox --kette MAPPE`` über den echten Einstieg, als eigener Prozess.

Gestellt sind nur die vier Stufen der Kette (:class:`Werkbank`, dieselben Attrappen wie bei
``arbeitsgang``), an der Tabelle ``kette.AUSFUEHRER``. Mappe, Urteil, Reihe und PDF sind echt.
Ohne Karte, ohne Blender, ohne Netz (Ollama zeigt auf einen toten Anschluss auf 127.0.0.1).
"""
from __future__ import annotations

import json
import os
import re
import signal
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import pytest

from aiimaging import arbeitsgang, bericht_pdf, knotenweg, projekt
from test_mappe_fuer_die_app import glb, mappe  # noqa: F401  (Fixtures)

SRC = Path(__file__).resolve().parent.parent / "src"
PROTOKOLL = "kettenprotokoll.txt"

#: Der Prozess: Attrappen einhängen, dann ``start.main``. ``fall`` stört gezielt eine Stufe.
KIND = """
import json, os, signal, sys, time
from pathlib import Path
from aiimaging import kette, start
from test_mappe_fuer_die_app import Werkbank, _png
a = json.loads(sys.argv[1])
# Wie an einem frischen Terminal, auch wenn die Sammlung selbst unter nohup läuft.
signal.signal(signal.SIGINT, signal.default_int_handler)
signal.signal(signal.SIGTERM, signal.SIG_DFL)
signal.signal(signal.SIGHUP, signal.SIG_IGN if a["fall"] == "nohup" else signal.SIG_DFL)
bank, spur, zahl, fertig = Werkbank(), Path(a["spur"]), {"render": 0, "qa": 0}, []

def multipass(*, knoten, eingaben, out_dir):
    p = {k: v for k, v in knoten.params.items() if v is not None}
    fehler = kette.standpunkt_widerspruch(p)
    if fehler:
        return {"status": "fehler", "error": fehler}
    with open(spur, "a") as d:
        d.write(json.dumps(p, default=str) + "\\n")
    return bank.multipass(knoten=knoten, eingaben=eingaben, out_dir=out_dir)

def render(*, knoten, eingaben, out_dir):
    zahl["render"] += 1
    with open(str(spur) + ".render", "a") as d:
        d.write(f"{knoten.params['seed']}\\n")
    if a["fall"] in ("haengt", "nohup") and zahl["render"] == a["bei"]:
        Path(str(spur) + ".haengt").write_text("da")
        time.sleep(60 if a["fall"] == "haengt" else 2)
    if a["fall"] == "wirft" and zahl["render"] == a["bei"]:
        raise RuntimeError(f"Die Karte ist voll |\\nin {out_dir}/geheim.bin und /home/jemand/daten/x.png")
    if a["fall"] == "meldet" and zahl["render"] == a["bei"]:
        return {"status": "fehler", "error": "Die Karte ist voll."}
    r = bank.render(knoten=knoten, eingaben=eingaben, out_dir=out_dir)
    if a["anders"]:                    # dieselbe Bestellung, anderes Bild (andere Karte, neues Modell)
        _png(Path(r["bild_png"]), (9, 9, 9, 9))
    if a["fall"] == "haengt_danach" and zahl["render"] == a["bei"]:
        Path(str(spur) + ".haengt").write_text("da")
        time.sleep(60)
    if a["fall"] == "loescht" and zahl["render"] == a["bei"]:
        Path(fertig[0]).unlink()
    fertig.append(r["bild_png"])
    if a["fall"] == "kaputt" and zahl["render"] == a["bei"]:
        Path(r["bild_png"]).write_bytes(b"kein Bild")
    return r

def qa(*, knoten, eingaben, out_dir):
    zahl["qa"] += 1
    r = bank.qa(knoten=knoten, eingaben=eingaben, out_dir=out_dir)
    if a["anders"]:
        r["bestanden"] = False
    if a["fall"] == "urteile":
        r["bestanden"] = [True, False, None][(zahl["qa"] - 1) % 3]
    return r

kette.AUSFUEHRER.update({**bank.tabelle(), kette.ART_MULTIPASS: multipass, kette.ART_RENDER: render, kette.ART_QA: qa})
kette.render_ausfuehrer = lambda **_: render      # mit einem Melder holt arbeitsgang die Bildstufe hier
if a["fall"] == "bericht":
    from aiimaging import bericht_pdf
    def kein_bericht(*_a, **_k):
        raise bericht_pdf.BerichtError("Kein Platz auf der Platte.")
    bericht_pdf.erzeuge = kein_bericht
from aiimaging import arbeitsgang, assistent, vorfuehrkette
frei = assistent.gib_karte_frei
def gib_frei(*x, **k):
    Path(str(spur) + ".frei").write_text(str(zahl["render"]))
    return frei(*x, **k)
assistent.gib_karte_frei = gib_frei
if a["fall"] == "vergisst":
    bericht = vorfuehrkette._Lauf._bericht
    def vergesslich(lauf):
        datei = lauf.wurzel / "projekt.json"
        d = json.loads(datei.read_text(encoding="utf-8"))
        d["bilder"].pop()
        datei.write_text(json.dumps(d), encoding="utf-8")
        return bericht(lauf)
    vorfuehrkette._Lauf._bericht = vergesslich
if a["fall"] == "halbe_reihe":
    rechne = arbeitsgang.rechne
    def halb(*x, **k):
        r = rechne(*x, **k)
        return {**r, "laeufe": r["laeufe"][:-1]}
    arbeitsgang.rechne = halb
sys.exit(start.main(a["argv"]))
"""


def _starte(mappe, *argv, fall="", bei=1, spur="spur", anders=False):
    env = {**os.environ, "PYTHONPATH": os.pathsep.join([str(SRC), str(Path(__file__).parent)]),
           "AIIMAGING_OLLAMA": "http://127.0.0.1:9", "PYTHONDONTWRITEBYTECODE": "1"}
    plan = {"argv": ["--kette", str(mappe), *argv], "fall": fall, "bei": bei, "anders": anders, "spur": str(mappe.parent / spur)}
    return subprocess.Popen([sys.executable, "-c", KIND, json.dumps(plan)], env=env, text=True,
                            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)


def _fahre(mappe, *argv, **kw):
    p = _starte(mappe, *argv, **kw)
    try:
        aus = p.communicate(timeout=120)[0]
    finally:
        p.kill()
    assert "Traceback" not in aus, aus
    return p.returncode, aus


def _knoten(wurzel, zu="kameras", **params):
    """Den Knoten «Kamera» samt Kante zum Render in die Mappe legen, über den Weg der Fläche."""
    knotenweg.schreibe_graph(wurzel, [{
        "id": "g1", "kind": "visgraph", "nodes": [{"id": "k", "typ": "kamera", "params": params},
                                                  {"id": "r", "typ": "render", "params": {}}],
        "edges": [{"from": "k", "fromPort": "kameras", "to": "r", "toPort": zu}]}])


ZWEI = [{"name": "A", "position": [10.0, 1.6, 12.0], "target": [4.0, 1.6, 2.0], "fov": 54.4},
        {"name": "B", "position": [-9.0, 1.6, 12.0], "target": [4.0, 3.6, 2.0], "fov": 54.4}]


@pytest.fixture
def zwei(mappe):  # noqa: F811
    _knoten(mappe, art="manuell", kameras=json.dumps(ZWEI))
    return mappe


def _spur(wurzel, name="spur"):
    pfad = wurzel.parent / name
    return [json.loads(z) for z in pfad.read_text().splitlines()] if pfad.exists() else []


def _zeilen(wurzel, lauf=1):
    """Das Protokoll eines Laufs, jede Zeile zerlegt. Wirft, wenn eine Zeile zu nichts gehört."""
    aus = []
    for z in (wurzel / PROTOKOLL).read_text(encoding="utf-8").splitlines():
        felder = z.split(" | ")
        assert len(felder) == 6, z
        n, wer, beginn, dauer, ergebnis, was = felder
        assert re.fullmatch(r"Lauf \d+", n) and re.fullmatch(r"(Schritt|Bild) \d+( von \d+)?", wer), z
        datetime.strptime(beginn, "%Y-%m-%dT%H:%M:%SZ")
        assert re.fullmatch(r"\d+\.\d s", dauer) and ergebnis and was, z
        if n == f"Lauf {lauf}":
            aus.append((wer, float(dauer[:-2]), ergebnis, was))
    return aus


# ------------------------------------------------------------------------------------- Satz 1

def test_satz1_zwei_standpunkte_ergeben_bild_urteil_reihe_und_ein_pdf(zwei):
    rc, aus = _fahre(zwei)
    assert rc == 0, aus
    p = projekt.oeffne(zwei)["projekt"]
    gruppen = {}
    for b in p["bilder"]:
        assert (zwei / b["bild"]).is_file() and b["geometrie_bestanden"] is True
        gruppen.setdefault(b["variantengruppe"]["id"], []).append(b)
    assert [len(g) for g in gruppen.values()] == [3, 3]
    for g in gruppen.values():
        assert len({b["variantengruppe"]["seed"] for b in g}) == 3
        assert len({json.dumps(b["herkunft"]["standpunkt"], sort_keys=True) for b in g}) == 1
    pdf = (zwei / "pruefbericht.pdf").read_bytes()
    assert pdf.startswith(b"%PDF") and [f.name for f in zwei.glob("*.pdf")] == ["pruefbericht.pdf"]
    assert int(re.search(rb"/Count (\d+)", pdf).group(1)) == bericht_pdf.seitenzahl(p) == 7
    assert "Fertig nach" in aus and "6 bestanden" in aus
    assert not list(zwei.glob(".*pdf*"))


def test_satz1_die_standpunkte_vom_knoten_kommen_unveraendert_in_der_rechnung_an(zwei):
    assert _fahre(zwei, "--varianten", "2")[0] == 0
    a, b = _spur(zwei)                       # je Standpunkt einmal: die Reihe teilt den Multipass
    assert a["auge"] == pytest.approx([10.0, -12.0, 1.6]) and a["blick_auf"] == pytest.approx([4.0, -2.0, 1.6])
    # «senkrecht» ist die Vorgabe der Fläche: Ziel auf Augenhöhe, dafür der Objektiv-Shift
    assert b["blick_auf"][2] == pytest.approx(1.6) and b["shift_y"] > 0
    assert a["brennweite"] == pytest.approx(35.0, abs=0.1) and "kamera" not in a


def test_satz1_ein_zweiter_lauf_rechnet_dieselben_standpunkte_und_neu_heisst_neu(zwei):
    assert _fahre(zwei)[0] == 0
    render = zwei.parent / "spur.render"
    assert len(render.read_text().split()) == 6
    rc, aus = _fahre(zwei)
    assert rc == 0 and len(render.read_text().split()) == 6, "der Speicher der Mappe griff nicht"
    assert all("aus dem Speicher" in was for wer, _, _, was in _zeilen(zwei, 2) if wer.startswith("Bild"))
    rc, aus = _fahre(zwei, "--neu")
    assert rc == 0 and len(render.read_text().split()) == 12
    bilder = [was for wer, _, _, was in _zeilen(zwei, 3) if wer.startswith("Bild")]
    assert len(bilder) == 6 and all("gerechnet" in w for w in bilder)
    assert len({(json.dumps(s["auge"]), json.dumps(s["blick_auf"])) for s in _spur(zwei)}) == 2


def test_satz1_nicht_bestanden_und_nicht_gemessen_sind_ergebnisse_und_kein_fehler(zwei):
    rc, aus = _fahre(zwei, fall="urteile")
    assert rc == 0, aus
    assert [e for w, _, e, _ in _zeilen(zwei) if w.startswith("Bild")] == [
        "bestanden", "nicht bestanden", "nicht gemessen"] * 2
    assert "2 bestanden, 2 nicht bestanden, 2 nicht gemessen" in aus


# ------------------------------------------------------------------------- Woher die Standpunkte

def _nur_standpunkte(wurzel):
    from aiimaging import vorfuehrkette
    return vorfuehrkette.standpunkte(projekt.oeffne(wurzel)["projekt"], wurzel)


def test_ohne_gesetzten_standpunkt_gelten_die_drei_richtungen_und_bleiben_es(mappe):  # noqa: F811
    from aiimaging import abholer
    rc, aus = _fahre(mappe, "--varianten", "2")
    assert rc == 0, aus
    assert [s["kamera"] for s in _spur(mappe)] == list(abholer.AUTO_RICHTUNGEN)
    assert [s["angaben"]["kamera"] for s in _nur_standpunkte(mappe)[1]] == list(abholer.AUTO_RICHTUNGEN)


def test_richtungen_am_knoten_gelten_mit_ihren_werten(mappe):  # noqa: F811
    _knoten(mappe, art="auto", richtungen='["w","n","quatsch"]', brennweite=24, augenhoehe=2.5,
            abstandArt="fest", abstandM=30, fuellt=7)
    rc, aus = _fahre(mappe, "--varianten", "2")
    assert rc == 0, aus
    assert [(s["kamera"], s["brennweite"], s["augenhoehe"], s["abstand_fest_m"]) for s in _spur(mappe)] == [
        ("n", 24, 2.5, 30), ("w", 24, 2.5, 30)]


def test_der_standpunkt_der_mappe_gilt_und_wird_nicht_doppelt_gerechnet(tmp_path, glb):  # noqa: F811
    wurzel = tmp_path / "projekt"
    arbeitsgang.lege_an(wurzel, glb, name="Probehaus", einstellungen={
        "prompt": "Abendlicht", "seed": 7, "up_axis": "Y", "auge": [10, -12, 1.6], "blick_auf": [4, -2, 1.6]})
    assert _fahre(wurzel, "--varianten", "2")[0] == 0
    woher, plan = _nur_standpunkte(wurzel)      # die Bilder des ersten Laufs tragen denselben Blick
    assert len(plan) == 1 and "Mappe" in woher


def test_der_standpunkt_der_mappe_mischt_sich_nicht_in_den_vom_knoten(tmp_path, glb):  # noqa: F811
    wurzel = tmp_path / "projekt"
    arbeitsgang.lege_an(wurzel, glb, name="Probehaus", einstellungen={
        "prompt": "Abendlicht", "seed": 7, "up_axis": "Y", "kamera": "s", "deckungsgrad": 0.5, "augenhoehe": 9})
    _knoten(wurzel, art="blick", perspektive="frei", blickKamera=json.dumps(ZWEI[1]))
    rc, aus = _fahre(wurzel, "--varianten", "2")
    assert rc == 0, aus
    (s,) = _spur(wurzel)
    assert not {"kamera", "deckungsgrad", "augenhoehe"} & set(s) and s["blick_auf"][2] == pytest.approx(3.6)


@pytest.mark.parametrize("params", [{"art": "manuell"}, {"art": "manuell", "kameras": "[{}]"}, {"art": "blick"},
                                    {"art": "blick", "blickKamera": '{"position":[1,1,1],"target":[1,1,1],"fov":50}'},
                                    {"art": "manuell", "kameras": '[{"position":[1,2],"target":[0,0,0],"fov":50}]'}])
def test_ein_unlesbarer_knoten_endet_mit_satz_statt_mit_anderen_standpunkten(mappe, params):  # noqa: F811
    _knoten(mappe, **params)
    rc, aus = _fahre(mappe)
    assert rc == 1 and "Schritt 1" in aus and "Nächster Schritt" in aus and not _spur(mappe)


def test_ein_knoten_der_nicht_am_render_haengt_zaehlt_nicht(mappe):  # noqa: F811
    _knoten(mappe, zu="szene", art="manuell", kameras=json.dumps(ZWEI))
    woher, plan = _nur_standpunkte(mappe)
    assert len(plan) == 3 and "Vorgabe" in woher


def test_ein_halb_geschriebener_graph_endet_mit_satz_statt_mit_der_vorgabe(mappe):  # noqa: F811
    (mappe / "knotengraph.json").write_text("{halb", encoding="utf-8")
    rc, aus = _fahre(mappe)
    assert rc == 1 and "Schritt 1" in aus and "Kameraknoten neu setzen" in aus and not _spur(mappe)


# ------------------------------------------------------------------------------------- Satz 2

def test_satz2_jede_zeile_des_protokolls_gehoert_zu_einem_bild_oder_schritt(zwei):
    assert _fahre(zwei)[0] == 0
    zeilen = _zeilen(zwei)
    schritte = [(w, was) for w, _, _, was in zeilen if w.startswith("Schritt")]
    assert [w for w, _ in schritte] == [f"Schritt {i} von 5" for i in range(1, 6)]
    for (_, was), wort in zip(schritte, ["Modell geöffnet", "Standpunkt 1 von 2", "Standpunkt 2 von 2",
                                         "Bericht geschrieben", "Ganzer Lauf"]):
        assert was.startswith(wort), was
    namen = {b["bild"]: b for b in projekt.oeffne(zwei)["projekt"]["bilder"]}
    bilder = [(w, e, was) for w, _, e, was in zeilen if w.startswith("Bild")]
    assert [w for w, _, _ in bilder] == [f"Bild {i}" for i in range(1, 7)]
    genannt = [was.rsplit(": ", 1)[1] for _, _, was in bilder]
    assert sorted(genannt) == sorted(namen)                     # jedes Bild genau einmal
    for (_, urteil, was), name in zip(bilder, genannt):
        assert urteil == bericht_pdf._urteil(namen[name])
        assert f"Startwert {namen[name]['variantengruppe']['seed']}," in was
    ganz = zeilen[-1][1]
    assert ganz + 0.3 >= sum(d for w, d, _, _ in zeilen[:-1] if w.startswith("Schritt"))


def test_satz2_das_protokoll_waechst_an_und_nennt_weder_pfad_noch_namen(zwei):
    assert _fahre(zwei)[0] == 0
    erster = (zwei / PROTOKOLL).read_text(encoding="utf-8")
    (zwei / PROTOKOLL).write_text(erster + "Lauf 1 | halb", encoding="utf-8")      # Stromausfall
    assert _fahre(zwei, fall="wirft", bei=1, spur="b")[0] == 0                      # alles aus dem Speicher
    assert _fahre(zwei, "--neu", fall="wirft", bei=2, spur="c")[0] == 1
    text = (zwei / PROTOKOLL).read_text(encoding="utf-8")
    assert text.startswith(erster) and "\nLauf 2 | Schritt 1 " in text and "\nLauf 3 | Schritt 1 " in text
    for wort in (str(zwei), str(zwei.parent), "jemand", "Probehaus", "/home"):
        assert wort not in text


# ------------------------------------------------------------------------------------- Satz 3

@pytest.mark.parametrize("fall", ["wirft", "meldet", "kaputt"])
def test_satz3_eine_gescheiterte_rechnung_endet_mit_dem_schritt_und_ohne_bericht(zwei, fall):
    rc, aus = _fahre(zwei, fall=fall, bei=5)
    assert rc == 1, aus
    assert re.search(r"gescheitert in Schritt 3 von 5, Standpunkt 2 von 2 \(von Hand gesetzt\), Bild 2 von 3: ", aus)
    if fall == "kaputt":
        assert "mit --neu" in aus             # sonst käme das kaputte Bild jedes Mal aus dem Speicher
    else:
        assert "Die Karte ist voll" in aus
        assert len((zwei.parent / "spur.render").read_text().split()) == 5, "nach dem Fehler rechnete er weiter"
    assert "/home/jemand" not in aus and str(zwei) not in aus
    assert not (zwei / "pruefbericht.pdf").exists() and "keinen Bericht geschrieben" in aus and "Fertig nach" not in aus
    zeilen = _zeilen(zwei)
    assert [z[2] for z in zeilen[-2:]] == ["gescheitert"] * 2 and zeilen[-2][0] == "Schritt 3 von 5"
    assert "vollständig" not in [z[2] for z in zeilen]


def test_satz3_ein_alter_bericht_wird_nicht_als_der_neue_ausgegeben(zwei):
    assert _fahre(zwei)[0] == 0
    vorher = (zwei / "pruefbericht.pdf").read_bytes()
    rc, aus = _fahre(zwei, "--neu", fall="wirft")
    assert rc == 1 and "ist von früher" in aus and "nimmt sie wieder auf" not in aus
    assert (zwei / "pruefbericht.pdf").read_bytes() == vorher


def test_satz3_scheitert_der_bericht_steht_das_mit_seinem_schritt_da(zwei):
    rc, aus = _fahre(zwei, fall="bericht")
    assert rc == 1 and "gescheitert in Schritt 4 von 5, Bericht schreiben: Kein Platz" in aus and "Fertig nach" not in aus


def test_satz3_nach_einem_fehler_nimmt_derselbe_befehl_die_fertigen_bilder_wieder_auf(zwei):
    assert _fahre(zwei, fall="wirft", bei=5)[0] == 1
    rc, aus = _fahre(zwei)
    assert rc == 0, aus
    assert len((zwei.parent / "spur.render").read_text().split()) == 5 + 2


def test_satz3_ein_veraendertes_modell_scheitert_beim_oeffnen(zwei, glb):  # noqa: F811
    glb.write_bytes(glb.read_bytes() + b"    ")
    rc, aus = _fahre(zwei)
    assert rc == 1 and "Schritt 1, Modell öffnen: " in aus and not _spur(zwei)


def _bis_sie_rechnet(wurzel, p):
    ende = time.monotonic() + 60
    while not (wurzel.parent / "spur.haengt").exists():
        assert time.monotonic() < ende and p.poll() is None, "die Rechnung begann nicht"
        time.sleep(0.05)


def test_unter_nohup_geht_der_lauf_nach_dem_schliessen_des_terminals_weiter(zwei):
    p = _starte(zwei, fall="nohup", bei=2)
    try:
        _bis_sie_rechnet(zwei, p)
        p.send_signal(signal.SIGHUP)
        aus = p.communicate(timeout=60)[0]
    finally:
        p.kill()
    assert p.returncode == 0 and "6 bestanden" in aus, aus


@pytest.mark.parametrize("nr", [signal.SIGTERM, signal.SIGINT, signal.SIGHUP])
def test_ein_beende_signal_endet_mit_satz_und_gibt_die_mappe_frei(zwei, nr):
    p = _starte(zwei, fall="haengt", bei=2)
    try:
        _bis_sie_rechnet(zwei, p)
        rc, aus = _fahre(zwei, spur="b")
        assert rc == 1 and "läuft schon eine Vorführkette" in aus
        p.send_signal(nr)
        while p.poll() is None:                                # ungeduldig: bis zum Ende immer wieder
            p.send_signal(signal.SIGTERM)
            time.sleep(0.003)
        aus = p.communicate(timeout=30)[0]
    finally:
        p.kill()
    assert p.returncode == 130 and "Traceback" not in aus, aus
    assert "abgebrochen in Schritt 2 von 5, Standpunkt 1 von 2" in aus and "Bild 2 von 3" in aus
    assert _zeilen(zwei)[-1][2] == "abgebrochen"
    assert _fahre(zwei)[0] == 0                                # Sperre und Protokoll sind frei


# --------------------------------------------------- Runde 2: Der Bericht passt zur Rechnung

def _urteile(wurzel):
    return [b["geometrie_bestanden"] for b in projekt.oeffne(wurzel)["projekt"]["bilder"]]


def _einstellen(wurzel, **neu):
    """Wie «Speichern» unter «Einstellungen» auf der Fläche."""
    p = projekt.oeffne(wurzel)["projekt"]
    p["einstellungen"] = {**p["einstellungen"], **neu}
    projekt.speichere(p, wurzel)


def test_r2_nach_neu_gilt_das_neue_urteil_auch_im_naechsten_lauf(zwei):
    assert "6 bestanden" in _fahre(zwei)[1]
    rc, aus = _fahre(zwei, "--neu", anders=True)
    assert rc == 0 and "0 bestanden, 6 nicht bestanden" in aus, aus
    rc, aus = _fahre(zwei, spur="c")
    assert rc == 0 and "0 bestanden, 6 nicht bestanden" in aus, aus
    assert _urteile(zwei) == [False] * 6 and not (zwei.parent / "c.render").exists(), "die Bilder aus --neu gelten"


@pytest.mark.parametrize("fall", ["haengt", "haengt_danach"])
def test_r2_nach_abgebrochenem_neu_bekommt_kein_neues_bild_ein_altes_urteil(zwei, fall):
    """«haengt_danach»: Das dritte Bild ist schon überschrieben, sein Urteil steht noch aus."""
    assert _fahre(zwei, spur="a")[0] == 0
    p = _starte(zwei, "--neu", fall=fall, bei=3, anders=True)
    try:
        _bis_sie_rechnet(zwei, p)
        p.send_signal(signal.SIGINT)
        aus = p.communicate(timeout=60)[0]
    finally:
        p.kill()
    assert p.returncode == 130, aus
    rc, aus = _fahre(zwei, spur="c", anders=True)
    assert rc == 0 and _urteile(zwei) == [False] * 6, aus
    # Zwei kommen aus dem abgebrochenen --neu, das dritte wird gerechnet, die übrigen sind die alten, neu beurteilt.
    assert len((zwei.parent / "c.render").read_text().split()) == 1


def test_r2_ein_unlesbarer_eintrag_im_speicher_haelt_neu_nicht_auf(zwei):
    assert _fahre(zwei)[0] == 0
    for name, inhalt in (("halb", "{halb"), ("liste", "[]")):
        (zwei / arbeitsgang.SPEICHERORDNER / f"{name}.json").write_text(inhalt, encoding="utf-8")
    rc, aus = _fahre(zwei, "--neu", spur="b")
    assert rc == 0 and "6 bestanden" in aus, aus


@pytest.mark.parametrize("neu", [{"prompt": "Mitternacht im Regen"}, {"qa_schwelle": 0.1}, {"backbone": "sdxl"}])
@pytest.mark.parametrize("bei", [2, 5])
def test_r2_geaenderte_einstellungen_beenden_den_lauf_statt_den_bericht_zu_mischen(zwei, neu, bei):
    p = _starte(zwei, fall="nohup", bei=bei)
    try:
        _bis_sie_rechnet(zwei, p)
        _einstellen(zwei, **neu)
        aus = p.communicate(timeout=60)[0]
    finally:
        p.kill()
    assert p.returncode == 1 and "Einstellungen dieser Mappe wurden während des Laufs geändert" in aus, aus
    assert "Nächster Schritt" in aus and "nimmt sie wieder auf" not in aus
    assert not (zwei / "pruefbericht.pdf").exists() and "Fertig nach" not in aus
    # Angehalten wird nach dem laufenden Standpunkt, nicht erst vor dem Bericht.
    assert len((zwei.parent / "spur.render").read_text().split()) == (3 if bei == 2 else 6)
    assert _fahre(zwei, spur="b")[0] == 0


def test_r2_fehlt_am_ende_ein_bild_heisst_es_nicht_fertig(zwei):
    rc, aus = _fahre(zwei, fall="loescht", bei=5)
    assert rc == 1 and "gescheitert in Schritt 4 von 5, Bericht schreiben: " in aus, aus
    assert "fehlt in der Mappe" in aus and "Nächster Schritt" in aus and "Fertig nach" not in aus
    assert not (zwei / "pruefbericht.pdf").exists()
    rc, aus = _fahre(zwei, spur="b")                  # der genannte Schritt hilft
    assert rc == 0 and len((zwei.parent / "b.render").read_text().split()) == 1, aus


@pytest.mark.parametrize("zusatz", [{"shift_y": 0.1}, {"shift_y": 0.1, "brennweite": 24}])
def test_r2_mit_objektiv_shift_bleibt_es_bei_einem_standpunkt(tmp_path, glb, zusatz):  # noqa: F811
    wurzel = tmp_path / "projekt"
    arbeitsgang.lege_an(wurzel, glb, name="Probehaus", einstellungen={
        "prompt": "Abendlicht", "seed": 7, "up_axis": "Y", "auge": [10, -12, 1.6], "blick_auf": [4, -2, 1.6], **zusatz})
    for spur in "abc":
        rc, aus = _fahre(wurzel, "--varianten", "2", spur=spur)
        assert rc == 0 and "1 Standpunkt (" in aus and "2 Bilder, davon 2 bestanden" in aus, aus
    assert len(projekt.oeffne(wurzel)["projekt"]["bilder"]) == 2


def test_r2_zweimal_derselbe_standpunkt_am_knoten_wird_einmal_gerechnet(mappe):  # noqa: F811
    _knoten(mappe, art="manuell", kameras=json.dumps([ZWEI[0], ZWEI[1], {**ZWEI[0], "name": "C"}]))
    assert len(_nur_standpunkte(mappe)[1]) == 2


def test_r2_geurteilt_wird_auch_wo_die_mappe_es_abgestellt_hat(zwei):
    _einstellen(zwei, qa=False)
    rc, aus = _fahre(zwei)
    assert rc == 0 and "6 bestanden" in aus and _urteile(zwei) == [True] * 6, aus


@pytest.mark.parametrize("fall, satz", [("vergisst", "stehen nicht mehr in der Mappe"),
                                        ("halbe_reihe", "2 von 3 Bildern")])
def test_r2_ein_unvollstaendiger_lauf_ist_nie_fertig(zwei, fall, satz):
    rc, aus = _fahre(zwei, fall=fall)
    assert rc == 1 and satz in aus and "Fertig nach" not in aus, aus


def test_r2_die_karte_wird_vor_dem_ersten_bild_frei(zwei):
    assert _fahre(zwei)[0] == 0 and (zwei.parent / "spur.frei").read_text() == "0"


# ----------------------------------------------------------------------------- Falsche Angaben

@pytest.mark.parametrize("was, satz", [
    ("fehlt", "liegt kein Projekt"), ("datei", "eine Datei und kein Projektordner"),
    ("neun", "2 bis 8"), ("eins", "2 bis 8"), ("leer", "kein Prompt")])
def test_falsche_angaben_enden_mit_einem_satz(tmp_path, mappe, glb, was, satz):  # noqa: F811
    argv = ["--varianten", {"neun": "9", "eins": "1"}[was]] if was in ("neun", "eins") else []
    ziel = {"fehlt": tmp_path / "nichts", "datei": glb}.get(was, mappe)
    if was == "leer":
        d = json.loads((mappe / "projekt.json").read_text())
        d["einstellungen"]["prompt"] = " "
        (mappe / "projekt.json").write_text(json.dumps(d))
    rc, aus = _fahre(ziel, *argv)
    assert rc == 1 and satz in aus and str(tmp_path) not in aus and "None" not in aus


def test_die_schalter_der_kette_gelten_nicht_allein(capsys, monkeypatch):
    from aiimaging import start
    monkeypatch.setattr(start, "finde_flaeche", lambda: None)      # ginge der Schalter durch, startete sonst Visbox
    assert start.main(["--neu"]) == 2
    assert "--kette MAPPE" in capsys.readouterr().out
