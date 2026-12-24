"""A1521 «Render-Knoten zeigt das neue Bild»: Ein ausgetauschtes Bild erscheint auch am Render-Knoten.

**Der Befund (Bau A1485):** Das Ergebnis eines Laufs trug keine Prüfsumme. Der Render-Knoten zeigte
nach einem Austausch darum das alte Bild, und nach einem Neuladen das neue unter dem alten Urteil.
Ein Bild aus einer Skizze liegt zudem zweimal da: in der Mappe, wo die Seite es zeigt, und als Kopie
beim Auftrag, die der Knoten zeigte. Ein Austausch in der Mappe kam dort nie an.

Gefahren gegen den echten ``server.py`` und den eingecheckten Bau der Knotenansicht in Chromium ohne
Kopf. Welches Bild zu sehen ist, sagt seine Breite.
"""
from __future__ import annotations

import json
import os
import threading
import time
import urllib.error
import urllib.request

import pytest

from aiimaging import bruecke, knotenweg, projekt
from conftest import _mini_png
from test_a0851_klick_zum_bild import _Flaeche, browser, server_modul  # noqa: F401
from test_a1361_ohne_bild import _namen, tab  # noqa: F401
from test_a1369_urteil_zum_bild import mappe  # noqa: F401
from test_a1485_neues_bild import _lege, _Offen
from test_a1549_schlange_mappe import SCHLANGE, _oeffne, _skizze, andere  # noqa: F401
from test_knotenweg import _glb

ALT, NEU, ANDERS = 640, 300, 420
JOB, ALTER_JOB = "vis-1790000000-abc123", "vis-1780000000-abc123"
URTEIL = {"status": "ok", "score": 0.9, "bestanden": True}
SZENE = {"schema": "kosmovis.render-scene/v1", "cameras": "auto", "geometry": {"format": "glb"},
         "render": {"resolution": [1600, 1000], "samples": 128, "faithful": 0.8},
         "style": {"mode": "none", "prompt": "Wohnhaus"}, "vis": {"skip": False}}
#: Womit bestellt wurde (`memoKey`). Weicht es vom Plan ab, zeigt der Knoten «veraltet» statt des Bildes.
SCHLUESSEL = "0.8|128|ki|kein-preset|Abendlicht"
GEAENDERT, UNBEKANNT = "Bild geändert", "Stand unbekannt"

KNOTEN = "document.querySelector('[data-testid=\"render-hauptbild\"]')"
BREITE = "((document.querySelector('img[data-testid=\"render-bild\"]') || {}).naturalWidth || null)"
MARKE = "((document.querySelector('[data-testid=\"render-bild-stand\"]') || {}).textContent || null)"
FUSS = "document.querySelector('[data-testid=\"render-verlauf-gross-ablage-satz\"]').textContent"
#: Bei jedem Bildaufbau: welches Bild, welche Marke. So fällt auf, wenn beide kurz nicht zusammenpassen.
MITSCHRIFT = ("(() => { window.paare = new Set(); const auf = () => { const b = %s; "
              "if (b) paare.add(b + ' ' + %s); requestAnimationFrame(auf); }; auf(); return 1; })()" % (BREITE, MARKE))


def _fertig(mappe, bild=None, job=JOB, breite=ALT):  # noqa: F811
    """Ein fertiger Lauf in der Ablage der Mappe, geschrieben auf dem Weg des Abholers."""
    ablage = mappe / "knotenweg"
    knotenweg.lege_an(ablage, dict(SZENE), b"glTF", "model.glb", kennung=job)
    ordner = ablage / job
    if bild:                                    # wie bei einer Bestellung mit Skizze
        (ordner / knotenweg.DATEI_MAPPE).write_text(json.dumps({"pfad": str(mappe.resolve())}))
    else:
        bild = ordner / "out" / "nSW" / "nSW.png"
        bild.parent.mkdir(parents=True)
        _lege(bild, breite)
    bruecke.schreibe_ergebnis(ordner, [bild], geometrie_urteil=URTEIL)
    return ordner


def _knoten(mappe, *jobs, dazu=(), kanten=()):  # noqa: F811
    """Ein Plan mit Prompt und je Lauf einem Render-Knoten, der ihn als letzten kennt."""
    knotenweg.schreibe_graph(mappe, [{
        "id": "visgraph_1", "kind": "visgraph", "name": "Bilder",
        "edges": [{"id": f"e{i}", "from": "p", "fromPort": "prompt", "to": f"r{i}", "toPort": "prompt"}
                  for i, _ in enumerate(jobs)] + [*kanten],
        "nodes": [*dazu, {"id": "p", "typ": "prompt", "x": -300, "y": 40, "params": {"text": "Abendlicht"}}] + [
            {"id": f"r{i}", "typ": "render", "x": 60 + 400 * i, "y": 0,
             "params": {"letzterLauf": json.dumps({"jobId": j, "memoKey": SCHLUESSEL})}}
            for i, j in enumerate(jobs)]}])


@pytest.fixture
def plan(server_modul, tab, mappe):  # noqa: F811
    """Öffnet die Knotenansicht und wartet auf das Bild am Render-Knoten."""
    offen = []

    def auf(breite=ALT):
        seite = _Offen(server_modul, tab, mappe)
        offen.append(seite)
        seite.__enter__()
        tab.gehe(seite.adresse + "knoten/")
        tab.warte_auf(f"{BREITE} === {breite}", frist=30)
        tab.werte(MITSCHRIFT)
        return seite
    yield auf
    for seite in offen:
        seite.__exit__()


def _nach_vorne(tab):  # noqa: F811
    tab.werte("window.dispatchEvent(new Event('focus'))")


def _paare(tab):  # noqa: F811
    return set(tab.werte("[...paare]"))


# ------------------------------------------------------------------ Satz 1: das neue Bild, nie unter dem alten Urteil

def test_von_selbst_nach_hoechstens_zehn_sekunden(mappe, tab, plan):  # noqa: F811
    ordner = _fertig(mappe)
    _knoten(mappe, JOB)
    plan()
    assert tab.werte(MARKE) is None
    _lege(ordner / "nSW.png", NEU)
    beginn = time.monotonic()
    tab.warte_auf(f"{BREITE} === {NEU}", frist=15)
    assert time.monotonic() - beginn < 10.5
    assert tab.werte(MARKE) == GEAENDERT
    assert f"{NEU} null" not in _paare(tab)


def test_beim_zurueckkommen_und_wieder_zurueckgelegt(mappe, tab, plan):  # noqa: F811
    ordner = _fertig(mappe)
    _knoten(mappe, JOB)
    plan()
    datei = ordner / "nSW.png"
    echt = datei.read_bytes()
    for breite in (NEU, ANDERS):
        _lege(datei, breite)
        _nach_vorne(tab)
        tab.warte_auf(f"{BREITE} === {breite}", frist=4)
        assert tab.werte(MARKE) == GEAENDERT
    datei.write_bytes(echt)
    _nach_vorne(tab)
    tab.warte_auf(f"{BREITE} === {ALT}", frist=4)
    assert tab.werte(MARKE) is None
    assert not _paare(tab) & {f"{NEU} null", f"{ANDERS} null"}


def test_nach_dem_neuladen_steht_das_neue_nicht_unter_dem_alten_urteil(mappe, tab, plan):  # noqa: F811
    ordner = _fertig(mappe)
    _knoten(mappe, JOB)
    _lege(ordner / "nSW.png", NEU)
    plan(NEU)
    tab.warte_auf(f"{MARKE} === '{GEAENDERT}'", frist=2)
    assert f"{NEU} null" not in _paare(tab)


def test_gross_und_im_satz(mappe, tab, plan):  # noqa: F811
    """Die grosse Ansicht nennt statt des Urteils den Grund, solange sie offen ist."""
    ordner = _fertig(mappe)
    _knoten(mappe, JOB)
    plan()
    tab.werte(KNOTEN + ".click()")
    urteil = "document.querySelector('[data-testid=\"render-verlauf-gross-urteil\"]')"
    tab.warte_auf(urteil + " && " + urteil + ".dataset.urteil === 'bestanden'")
    _lege(ordner / "nSW.png", NEU)
    _nach_vorne(tab)
    tab.warte_auf(urteil + ".dataset.urteil === 'bild-geaendert'", frist=4)
    assert tab.werte("document.querySelector('img[data-testid=\"render-verlauf-gross-bild\"]').naturalWidth") == NEU
    assert "Urteil gilt nicht" in tab.werte(FUSS)
    assert "Urteil gilt nicht" in tab.werte("document.querySelector('[data-testid=\"render-verlauf-gross-grund\"]').textContent")


def test_ein_bild_aus_einer_skizze_folgt_der_mappe(mappe, tab, plan):  # noqa: F811
    """Die Seite zeigt das Bild der Mappe, der Knoten zeigte eine Kopie davon."""
    datei = mappe / _namen(mappe)[1]
    breite = 64
    ordner = _fertig(mappe, bild=datei)
    _knoten(mappe, JOB)
    plan(breite)
    assert tab.werte(MARKE) is None
    _lege(datei, NEU)
    _nach_vorne(tab)
    tab.warte_auf(f"{BREITE} === {NEU}", frist=4)
    assert tab.werte(MARKE) == GEAENDERT
    assert (ordner / datei.name).read_bytes() != datei.read_bytes()    # die Kopie bleibt


def test_ein_halbes_bild_ersetzt_nichts(mappe, tab, plan):  # noqa: F811
    ordner = _fertig(mappe)
    _knoten(mappe, JOB)
    plan()
    datei = ordner / "nSW.png"
    datei.write_bytes(_mini_png(NEU, 200)[:60])
    _nach_vorne(tab)
    time.sleep(0.7)
    assert tab.werte(BREITE) == ALT and tab.werte(MARKE) is None
    _lege(datei, NEU)
    _nach_vorne(tab)
    tab.warte_auf(f"{BREITE} === {NEU}", frist=4)
    assert tab.werte(MARKE) == GEAENDERT


def test_unveraendert_wird_nichts_uebertragen(mappe, tab, plan):  # noqa: F811
    _fertig(mappe)
    _knoten(mappe, JOB)
    plan()
    tab.werte("(() => { const a = window.fetch; window.antworten = []; window.fetch = async (w, o) => { const r = await a(w, o); "
              "if (String(w).includes('artifacts')) antworten.push(r.status); return r; }; return 1; })()")
    bild = tab.werte("document.querySelector('img[data-testid=\"render-bild\"]').src")
    for _ in range(2):
        _nach_vorne(tab)
        time.sleep(0.4)
    assert tab.werte("antworten") == [304, 304]
    assert tab.werte("document.querySelector('img[data-testid=\"render-bild\"]').src") == bild


# ------------------------------------------------------------------ Zwei Bilder in einem Lauf (Lesung zu A1602)

def _zwei_kameras(ordner, namen, *, deckung=(None, None), **mehr):
    """Ein Ergebnis mit zwei Bildern, wie der Abholer es schreibt."""
    bilder = []
    for name in namen:
        bilder.append(ordner / "out" / name / f"{name}.png")
        bilder[-1].parent.mkdir(parents=True)
        _lege(bilder[-1], ALT)
    bruecke.schreibe_ergebnis(ordner, bilder, geometrie_urteil=URTEIL, **mehr, je_kamera=[
        {"kamera": n, "lieferstatus": "geliefert", "bilder_soll": 1, "bilder_ist": 1, **({} if d is None else {"deckung": d})}
        for n, d in zip(namen, deckung)])


def test_im_bildvergleich_ist_nur_das_getauschte_bild_geaendert(mappe, tab, server_modul):  # noqa: F811
    """M2: Das unberührte zweite Bild behält sein Urteil."""
    ablage = mappe / "knotenweg"
    knotenweg.lege_an(ablage, dict(SZENE), b"glTF", "model.glb", kennung=JOB)
    _zwei_kameras(ablage / JOB, ["nSW", "nSE"])
    bestellung = {"nr": 1, "zeilen": ["nSW", "nSE"], "stimmungen": ["abend"], "anzahl": 2,
                  "entwuerfe": [{"id": "e", "name": "Entwurf"}],
                  "gruppen": [{"laufId": "v#abend#e", "stimmung": "abend", "entwurf": "e",
                               "standpunkte": ["nSW", "nSE"], "jobId": JOB}]}
    knotenweg.schreibe_graph(mappe, [{
        "id": "visgraph_1", "kind": "visgraph", "name": "Bilder",
        "edges": [{"id": "e1", "from": "v", "fromPort": "bilder", "to": "b", "toPort": "bild1"}],
        "nodes": [{"id": "v", "typ": "varianten", "x": 0, "y": 0, "params": {"letzteBestellung": json.dumps(bestellung)}},
                  {"id": "b", "typ": "vergleich", "x": 420, "y": 0, "params": {}}]}])
    urteile = ("[...document.querySelectorAll('[data-testid^=\"varianten-zelle-\"][data-testid$=\"-urteil\"]')]"
               ".map((e) => e.dataset.urteil).join()")
    with _Offen(server_modul, tab, mappe) as seite:
        tab.gehe(seite.adresse + "knoten/")
        tab.warte_auf(urteile + " === 'bestanden,bestanden'", frist=30)
        # Erst tauschen, wenn beide Bilder stehen: Ist noch keines da, fragt die Seite erst im nächsten Takt nach.
        tab.warte_auf("[...document.querySelectorAll('[data-testid^=\"varianten-zelle-\"] img')]"
                      f".map((b) => b.naturalWidth).join() === '{ALT},{ALT}'", frist=30)
        _lege(ablage / JOB / "nSW.png", NEU)
        _nach_vorne(tab)
        tab.warte_auf(urteile + ".includes('bild-geaendert')", frist=4)
        assert tab.werte(urteile) == "bild-geaendert,bestanden"


def test_die_form_gilt_nach_dem_tausch_als_ungeprueft(mappe, tab, plan, tmp_path):  # noqa: F811
    """M1: Das Hauptbild wich ab, das der zweiten Kamera nicht. Nach dem Tausch hiess die Reihe «deckungsgleich»,
    mit der Zahl der zweiten Kamera. Bestellt wird mit den Knöpfen, das Ergebnis schreibt der Weg des Abholers."""
    _fertig(mappe)
    _knoten(mappe, JOB, dazu=[{"id": "m", "typ": "modell", "x": -300, "y": 300, "params": {}}],
            kanten=[{"id": "em", "from": "m", "fromPort": "szene", "to": "r0", "toPort": "szene"}])
    haus = knotenweg.glb_der_mappe(mappe)       # ohne Umriss sind die Knöpfe gesperrt
    haus.write_bytes(_glb(tmp_path).read_bytes())
    plan()
    ablage = mappe / "knotenweg"
    grundlage = {"id": "gl-0123456789abcdef", "wiederverwendet": False}

    def bestelle(knopf):
        vorher = {o.name for o in ablage.iterdir()}
        k = f"document.querySelector('[data-testid=\"{knopf}\"]')"
        tab.warte_auf(f"{k} && !{k}.disabled", frist=10)
        tab.werte(k + ".click()")
        ende = time.monotonic() + 10
        while not (neu := [o for o in ablage.iterdir() if o.name not in vorher and (o / "job.json").is_file()]):
            assert time.monotonic() < ende, tab.werte("document.body.innerText.slice(-600)")
            time.sleep(0.1)
        return neu[0]

    _zwei_kameras(bestelle("render-grundlage"), ["nSW", "nSE"], grundlage=grundlage)
    lauf = bestelle("render-ausfuehren")
    _zwei_kameras(lauf, ["nSW", "nSE"], deckung=(0.15, 0.4), grundlage=grundlage)
    tab.warte_auf("document.querySelectorAll('[data-testid=\"render-status\"]')[0].textContent.startsWith('fertig')", frist=15)
    tab.werte(KNOTEN + ".click()")
    reihe = "(document.querySelector('[data-testid=\"render-verlauf-gross-deckung\"]') || {dataset: {}})"
    tab.warte_auf("!!document.querySelector('[data-testid=\"render-verlauf-gross-modus\"]')")
    tab.werte("document.querySelector('[data-testid=\"render-verlauf-gross-nebeneinander\"]').click()")
    tab.warte_auf(reihe + ".dataset.deckung === 'weicht-ab'")
    _lege(lauf / "nSW.png", NEU)
    _nach_vorne(tab)
    tab.warte_auf("!!document.querySelector('[data-testid=\"render-verlauf-gross-reihe-bild-stand\"]')", frist=4)
    assert tab.werte(reihe + ".textContent") == "gleiche Grundlage · Form ungeprüft"
    assert tab.werte("document.querySelectorAll('[data-testid=\"render-verlauf-gross-reihe-deckung\"]').length") == 0


# ------------------------------------------------------------------ Satz 2: Ergebnisse von früher

def test_ein_altes_ergebnis_sagt_dass_der_stand_unbekannt_ist(mappe, tab, plan):  # noqa: F811
    ordner = _fertig(mappe)
    for datei in ordner.glob(".bildstaende*"):
        datei.unlink()
    _knoten(mappe, JOB)
    plan()
    tab.warte_auf(f"{MARKE} === '{UNBEKANNT}'", frist=2)
    tab.werte(KNOTEN + ".click()")
    urteil = "document.querySelector('[data-testid=\"render-verlauf-gross-urteil\"]')"
    tab.warte_auf(urteil + " && " + urteil + ".dataset.urteil === 'bestanden'")
    assert "keine Prüfsumme" in tab.werte(FUSS)


def test_bei_unbekanntem_stand_kommt_das_neue_bild_und_spaeter_der_stand(mappe, tab, plan):  # noqa: F811
    ordner = _fertig(mappe)
    vermerk = ordner / knotenweg.DATEI_BILDSTAENDE
    inhalt = vermerk.read_text(encoding="utf-8")
    vermerk.unlink()
    _knoten(mappe, JOB)
    plan()
    tab.warte_auf(f"{MARKE} === '{UNBEKANNT}'", frist=2)
    _lege(ordner / "nSW.png", NEU)
    _nach_vorne(tab)
    tab.warte_auf(f"{BREITE} === {NEU}", frist=4)
    assert tab.werte(MARKE) == UNBEKANNT
    # Die Prüfsumme kommt dazu, das Bild bleibt: Jetzt ist es als geändert erkannt.
    vermerk.write_text(inhalt, encoding="utf-8")
    _nach_vorne(tab)
    tab.warte_auf(f"{MARKE} === '{GEAENDERT}'", frist=4)
    assert tab.werte(BREITE) == NEU


# ------------------------------------------------------------------ Satz 3: der Plan bleibt

def test_plan_eingaben_und_verbindungen_bleiben(mappe, tab, plan):  # noqa: F811
    ordner = _fertig(mappe)
    _fertig(mappe, job=ALTER_JOB)
    _knoten(mappe, JOB, ALTER_JOB)
    plan()
    time.sleep(1)
    vorher = knotenweg.lies_graph(mappe)
    lage = ("JSON.stringify([...document.querySelectorAll('[data-testid=\"vis-node-render\"], [data-testid=\"vis-node-prompt\"]')]"
            ".map((n) => { const r = n.getBoundingClientRect(); return [r.x, r.y, r.width, r.height]; })"
            ".concat([[document.querySelectorAll('path').length]]))")
    alt = tab.werte(lage)
    feld = "document.querySelector('[data-testid=\"vis-node-prompt\"] textarea')"
    tab.werte(feld + ".focus()")
    _lege(ordner / "nSW.png", NEU)
    _nach_vorne(tab)
    tab.warte_auf(f"{BREITE} === {NEU}", frist=4)
    time.sleep(1.5)
    assert tab.werte(lage) == alt and knotenweg.lies_graph(mappe) == vorher
    assert tab.werte("document.activeElement === " + feld)
    zweites = "document.querySelectorAll('img[data-testid=\"render-bild\"]')[1].naturalWidth"
    assert tab.werte(zweites) == ALT        # der andere Lauf bleibt, wie er ist


# ------------------------------------------------------------------ der Server

def _hole(adresse, name="nSW.png", marke=None, job=JOB):
    anfrage = urllib.request.Request(adresse + f"bruecke/jobs/{job}/artifacts/{name}",
                                     headers={"If-None-Match": marke} if marke else {})
    try:
        with urllib.request.urlopen(anfrage) as a:
            return a.status, a.read(), a.headers["X-Bild-Stand"], a.headers["ETag"]
    except urllib.error.HTTPError as e:
        return e.code, e.read(), e.headers["X-Bild-Stand"], e.headers["ETag"]


def test_der_server_nennt_den_stand_aus_denselben_bytes(server_modul, mappe):  # noqa: F811
    ordner = _fertig(mappe)
    datei = ordner / "nSW.png"
    echt = datei.read_bytes()
    with _Flaeche(server_modul, mappe) as adresse:
        status, roh, stand, marke = _hole(adresse)
        assert (status, roh, stand) == (200, echt, "gleich")
        assert _hole(adresse, marke=marke)[:3] == (304, b"", "gleich")
        st = datei.stat()
        neu = bytes(reversed(echt))                         # gleich gross, gleiche Zeit
        datei.write_bytes(neu)
        os.utime(datei, ns=(st.st_atime_ns, st.st_mtime_ns))
        assert _hole(adresse, marke=marke)[:3] == (200, neu, "geaendert")
        assert _hole(adresse, name=knotenweg.DATEI_BILDSTAENDE)[0] == 404
        # Eine Datei, die kein Bild des Ergebnisses ist, etwa ein Zwischenbild: kein Wort dazu.
        _lege(ordner / "zwischen.png", NEU)
        assert _hole(adresse, "zwischen.png")[2:] == (None, None)


def test_das_ergebnis_selbst_bleibt_wie_es_ist(server_modul, mappe):  # noqa: F811
    """Der Vertrag mit KosmoOrbit kennt keine Prüfsumme, und kein Pfad geht hinaus."""
    ordner = _fertig(mappe, bild=mappe / _namen(mappe)[1])
    with _Flaeche(server_modul, mappe) as adresse, urllib.request.urlopen(adresse + "bruecke/jobs/" + JOB) as a:
        text = a.read().decode()
    assert '"summe"' not in text and "in_der_mappe" not in text
    assert (ordner / knotenweg.DATEI_BILDSTAENDE).is_file()


def test_ein_neuer_lauf_in_der_mappe_aendert_den_alten_nicht(server_modul, mappe):  # noqa: F811
    """Schreibt ein späterer Lauf unter demselben Namen, gehört das Bild der Mappe zu ihm. Der alte
    Lauf zeigt weiter seine Kopie, denn dort hat niemand etwas ausgetauscht."""
    datei = mappe / _namen(mappe)[1]
    echt = datei.read_bytes()
    _fertig(mappe, bild=datei)
    _lege(datei, NEU)
    p = projekt.oeffne(mappe)["projekt"]
    eintrag = next(b for b in p["bilder"] if b["bild"] == datei.relative_to(mappe).as_posix())
    eintrag["zuletzt_vermerkt"] = "2099-01-01T00:00:00+00:00"
    eintrag[projekt.BILD_ABDRUCK] = projekt.bild_abdruck(datei)
    projekt.speichere(p, mappe)
    with _Flaeche(server_modul, mappe) as adresse:
        assert _hole(adresse, datei.name)[:3] == (200, echt, "gleich")


@pytest.mark.parametrize("fall", ["weg", "hinaus", "kaputt"])
def test_ohne_das_bild_der_mappe_gilt_die_kopie(server_modul, mappe, tmp_path, fall):  # noqa: F811
    datei = mappe / _namen(mappe)[1]
    echt = datei.read_bytes()
    ordner = _fertig(mappe, bild=datei)
    if fall == "hinaus":
        fremd = tmp_path / "fremd.png"
        _lege(fremd, NEU)
        datei.unlink()
        datei.symlink_to(fremd)
    elif fall == "weg":
        datei.unlink()
    else:
        (mappe / projekt.PROJEKTDATEI).write_text("{", encoding="utf-8")
    with _Flaeche(server_modul, mappe) as adresse:
        assert _hole(adresse, datei.name)[:3] == (200, echt, "gleich")
    assert (ordner / datei.name).is_file()


def test_auch_die_eigene_ablage_merkt_den_stand(tmp_path):
    """Aufträge aus der eigenen Ablage gehen denselben Weg, mit den Ebenen dabei."""
    _lege(tmp_path / "a.png", NEU)
    knotenweg.merke_bildstaende(tmp_path, ["a.png", "fehlt.png"])
    assert json.loads((tmp_path / knotenweg.DATEI_BILDSTAENDE).read_text()) == {
        "a.png": {"summe": projekt.bild_abdruck(tmp_path / "a.png")["summe"]}}


# ------------------------------------------------------------------ Satz 5: der gespeicherte Name

_FELD = "document.querySelector('#schlange .benennen input')"


@pytest.mark.parametrize("fall", ["gespeichert", "weitergetippt", "anderswo"])
def test_ein_gespeicherter_name_gilt_nicht_als_fremder(server_modul, tab, mappe, andere, fall):  # noqa: F811
    """Fund H1 der Lesung zu A1549: Gespeichert, während die andere Mappe schon lädt. Nach der Rückkehr
    hiess es, der Name sei an anderer Stelle geändert worden. Wurde er es wirklich, steht der Satz da."""
    _skizze(mappe, "skizze.png")
    _skizze(andere, "nur_dort.png")
    darf = threading.Event()
    with _Offen(server_modul, tab, mappe) as seite:
        tab.werte("(document.querySelector('#schlange .benennen button').click(), 1)")
        tab.werte(f"({_FELD}.value = 'Mein Name', 1)")
        seite.davor = lambda weg: darf.wait(10) if weg.startswith("/api/projekt") else None
        tab.werte("(() => { const a = window.fetch; window.los = null; window.fetch = (w, o) => String(w) === '/api/benennen'"
                  " ? new Promise((r) => { window.los = r; }).then(() => a(w, o)) : a(w, o); return 1; })()")
        _oeffne(tab, andere)
        if fall != "anderswo":
            tab.werte("([...document.querySelectorAll('#schlange .benennen button')]"
                      ".find((b) => b.textContent === 'Speichern').click(), 1)")
            tab.warte_auf("window.los !== null")
        if fall == "weitergetippt":
            tab.werte(f"({_FELD}.value = 'Mein Name, neu', 1)")
        darf.set()
        tab.warte_auf(SCHLANGE + ".includes('nur_dort.png')")
        if fall == "anderswo":
            p = projekt.oeffne(mappe)["projekt"]
            p["skizzen"][0]["titel"] = "Fremder Name"
            projekt.speichere(p, mappe)
        else:
            tab.werte("(window.los(), 1)")
            ende = time.monotonic() + 5
            while projekt.oeffne(mappe)["projekt"]["skizzen"][0].get("titel") != "Mein Name":
                assert time.monotonic() < ende
                time.sleep(0.05)
            time.sleep(0.6)
        _oeffne(tab, mappe, "skizze.png")
        zeile = tab.werte("document.querySelector('#schlange .benennen').innerText")
        wert = tab.werte(f"({_FELD} || {{}}).value || null")
    assert wert == {"gespeichert": None, "weitergetippt": "Mein Name, neu", "anderswo": "Mein Name"}[fall]
    assert ("an anderer Stelle in «Fremder Name»" in zeile) == (fall == "anderswo")
    assert fall == "anderswo" or "anderer Stelle" not in zeile
