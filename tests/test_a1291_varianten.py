"""A1291 «Reihe sagt was fehlt»: eine Variantenreihe mit Fehlschlag steht nicht grün auf «fertig».

Befunde 1 bis 3 der Gegenlesung G-A1195: Der Server gab nur den letzten Lauf einer Reihe weiter.
Scheiterte die erste oder die mittlere Variante, stand auf der Seite grün «fertig», und der Grund
fehlte. Dazu zählte «Erledigt:» gescheiterte Schritte mit, und wer während des Laufs eine andere
Mappe öffnete, las den Schlusssatz neben der falschen Mappe.

Gefahren in Chromium ohne Kopf gegen den echten ``server.py`` und die echte Kette; nur die
Rechenschritte selbst (Blender, Bildmodell) sind die Attrappen der Werkbank. Synthetische Mappen
(Regel 3), DevTools-Teil aus A0851, keine neue Abhängigkeit (E8).
"""
from __future__ import annotations

import contextlib
import json
import re
import threading
import time
import urllib.request
from pathlib import Path

import pytest

from aiimaging import arbeitsgang, kette, projekt
from conftest import _mini_png
from test_a0851_klick_zum_bild import (  # noqa: F401 (Vorrichtungen)
    _Flaeche, _glb, _Offen, server_modul)
from test_a1285_bericht_knopf import _chromium
from test_arbeitsgang import Werkbank

#: Die Startwerte der drei Varianten: Die Reihe zählt vom Startwert der Mappe aus hoch.
ERSTE, MITTLERE, LETZTE = 7, 8, 9
GRUND = "Die Karte ist voll."
FENSTER = ((1024, 640), (1440, 900))


@pytest.fixture(scope="module")
def browser():
    with _chromium() as b:
        yield b


class _Werk(Werkbank):
    """Die Werkbank, deren Bildschritt je Startwert scheitert oder auf ein Zeichen wartet."""

    def __init__(self, gruende: dict, halt_bei=None):
        super().__init__()
        self.gruende, self.halt_bei = gruende, halt_bei
        self.erreicht, self.weiter = threading.Event(), threading.Event()

    def render(self, *, knoten, eingaben, out_dir):
        startwert = knoten.params["seed"]
        if startwert == self.halt_bei:
            self.erreicht.set()
            assert self.weiter.wait(60), "die Probe hat den Lauf nie weitergeschickt"
        if startwert in self.gruende:
            return {"status": "fehler", "error": self.gruende[startwert]}
        bild = Path(out_dir) / "bild.png"
        bild.write_bytes(_mini_png(480, 270))
        return {"status": "ok", "bild_png": str(bild), "seed": startwert}


@pytest.fixture
def werk(monkeypatch):
    """Setzt die Attrappen dort ein, wo der Server die echten Rechenschritte holt."""
    offen = []

    def setze(gruende=(), halt_bei=None) -> _Werk:
        w = _Werk({s: GRUND for s in gruende} if not isinstance(gruende, dict) else gruende,
                  halt_bei)
        for art, schritt in w.tabelle().items():
            monkeypatch.setitem(kette.AUSFUEHRER, art, schritt)
        monkeypatch.setattr(kette, "render_ausfuehrer", lambda **_k: w.render)
        offen.append(w)
        return w

    yield setze
    for w in offen:
        w.weiter.set()


def _mappe(ort: Path, name: str = "Haus A") -> Path:
    ort.mkdir(parents=True, exist_ok=True)
    arbeitsgang.lege_an(ort / name, _glb(ort / f"fuer-{name}"), einstellungen={
        "prompt": "Abendlicht", "seed": ERSTE, "up_axis": "Y"})
    return ort / name


_LESE = """(() => {
  const el = (id) => document.getElementById(id);
  const sichtbar = (e) => !!e && e.getClientRects().length > 0;
  return {stand: el('stand').textContent.trim(), knoten: el('laufknoten').textContent.trim(),
          zeichen: el('laufzeichen').textContent.trim(), klassen: [...el('laufzeichen').classList],
          gruen: [...document.querySelectorAll('#lauf .bestanden')].filter(sichtbar).length,
          satz: el('laufsatz').textContent.trim(), fertige: el('lauffertige').textContent.trim(),
          abbruchsatz: el('abbruchsatz').textContent.trim(),
          karten: document.querySelectorAll('#bilder .bild').length,
          geladen: [...document.querySelectorAll('#bilder .bild img')]
                     .filter((b) => b.complete && b.naturalWidth > 0).length,
          quer: document.documentElement.scrollWidth - window.innerWidth,
          ueberstand: ['laufsatz', 'lauffertige', 'stand'].filter(
              (i) => el(i).scrollWidth > el(i).clientWidth + 1)};
})()"""


def _api(adresse: str) -> dict:
    with urllib.request.urlopen(adresse + "api/fortschritt", timeout=20) as a:
        return json.loads(a.read())


def _starte(tab, varianten: int = 3) -> None:
    tab.werte(f"document.getElementById('varianten').value = '{varianten}'")
    assert tab.werte("document.getElementById('varianten').value") == str(varianten)
    tab.werte("document.getElementById('rechnen').scrollIntoView({block: 'center'})")
    tab.klicke("#rechnen")


def _bis_zum_ende(tab, adresse: str) -> dict:
    """Wartet, bis der Lauf vorbei ist und die Seite es gesehen und die Mappe neu geladen hat."""
    tab.warte_auf("""(() => { const l = document.getElementById('lauf');
        return !l.hidden && document.getElementById('abbrechen').hidden
               && /fertig|fehlgeschlagen|angehalten/.test(
                   document.getElementById('laufzeichen').textContent)
               && /Bild/.test(document.getElementById('stand').textContent)
               && !laufUhr && !endeAusstehend; })()""", frist=30)
    assert _api(adresse)["laeuft"] is False
    # Die Seite schreibt den Kopf nach dem Laden der Mappe; das ist eine Anfrage spaeter.
    time.sleep(0.4)
    # Die Bilder laden erst, wenn sie ins Fenster kommen.
    tab.warte_auf("""[...document.querySelectorAll('#bilder .bild img')].every((b) => {
        if (!b.complete) b.scrollIntoView(); return b.complete; })""")
    return tab.werte(_LESE)


def _fahre(browser, server_modul, mappe, *, varianten=3, fenster=FENSTER[0]):
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse, *fenster) as tab:
        _starte(tab, varianten)
        gelesen = _bis_zum_ende(tab, adresse)
        gelesen["api"] = _api(adresse)
        return gelesen


def _bilder(mappe) -> list:
    return projekt.oeffne(mappe)["projekt"]["bilder"]


def _ist_rot(g: dict) -> None:
    assert g["zeichen"] == "fehlgeschlagen" and "durchgefallen" in g["klassen"], g
    assert g["gruen"] == 0 and "fertig" not in (g["zeichen"], g["knoten"]), g


# ------------------------------------------------------------- Sätze 1 und 3: eine scheitert

@pytest.mark.parametrize("fenster", FENSTER, ids=lambda f: f"{f[0]}x{f[1]}")
@pytest.mark.parametrize("startwert", [ERSTE, MITTLERE, LETZTE],
                         ids=["erste", "mittlere", "letzte"])
def test_scheitert_eine_von_dreien_sagt_die_seite_was_fehlt_und_warum(
        browser, server_modul, werk, tmp_path, startwert, fenster):
    werk([startwert])
    mappe = _mappe(tmp_path)
    g = _fahre(browser, server_modul, mappe, fenster=fenster)
    _ist_rot(g)
    assert g["satz"].startswith("2 Bilder eingetragen, 1 Variante fehlgeschlagen — "), g
    assert g["satz"].endswith(GRUND) and g["satz"].count(GRUND) == 1, g
    assert g["stand"].startswith("Lauf fehlgeschlagen. 2 Bilder ansehen"), g
    # Satz 3: Die gelungenen Bilder sind eingetragen und zu sehen.
    assert len(_bilder(mappe)) == g["karten"] == g["geladen"] == 2, g
    assert g["quer"] <= 0 and not g["ueberstand"], g


def test_wer_die_seite_neu_laedt_liest_denselben_ausgang(browser, server_modul, werk, tmp_path):
    werk([ERSTE])
    with _Flaeche(server_modul, _mappe(tmp_path)) as adresse:
        with _Offen(browser, adresse) as tab:
            _starte(tab)
            _bis_zum_ende(tab, adresse)
        with _Offen(browser, adresse) as tab:
            tab.warte_auf("!document.getElementById('lauf').hidden")
            g = tab.werte(_LESE)
    _ist_rot(g)
    assert "1 Variante fehlgeschlagen" in g["satz"] and GRUND in g["satz"], g


# ------------------------------------------------------------------------- Angriffsliste

def test_alle_drei_gescheitert_nennt_drei_und_den_gemeinsamen_grund_einmal(
        browser, server_modul, werk, tmp_path):
    werk([ERSTE, MITTLERE, LETZTE])
    g = _fahre(browser, server_modul, _mappe(tmp_path))
    _ist_rot(g)
    assert g["satz"].startswith("0 Bilder eingetragen, 3 Varianten fehlgeschlagen — "), g
    assert g["satz"].count(GRUND) == 1, g


def test_zwei_verschiedene_gruende_stehen_beide_da(browser, server_modul, werk, tmp_path):
    werk({ERSTE: GRUND, LETZTE: "Das Bild kam leer zurück."})
    g = _fahre(browser, server_modul, _mappe(tmp_path))
    _ist_rot(g)
    assert "1 Bild eingetragen, 2 Varianten fehlgeschlagen — " in g["satz"], g
    assert g["satz"].index(GRUND) < g["satz"].index("Das Bild kam leer zurück."), g


def test_ein_einzelner_gescheiterter_lauf_spricht_nicht_von_varianten(
        browser, server_modul, werk, tmp_path):
    werk([ERSTE])
    g = _fahre(browser, server_modul, _mappe(tmp_path), varianten=1)
    _ist_rot(g)
    assert g["satz"].startswith("0 Bilder eingetragen — ") and GRUND in g["satz"], g
    assert "Variante" not in g["satz"], g
    assert g["api"]["ergebnis"].get("varianten_gescheitert") is None


@pytest.mark.parametrize("fenster", FENSTER, ids=lambda f: f"{f[0]}x{f[1]}")
@pytest.mark.parametrize("fuellung", ["x" * 4000, "sehr langer Grund " * 220],
                         ids=["ohne-luecke", "mit-worten"])
def test_ein_sehr_langer_grund_bleibt_lesbar_und_in_der_breite(
        browser, server_modul, werk, tmp_path, fuellung, fenster):
    werk({ERSTE: fuellung + "ENDE"})
    g = _fahre(browser, server_modul, _mappe(tmp_path), fenster=fenster)
    _ist_rot(g)
    assert g["satz"].endswith("ENDE"), g["satz"][-80:]
    assert g["quer"] <= 0 and not g["ueberstand"], (g["quer"], g["ueberstand"])


# ----------------------------------------------------------------------- Satz 2: bleibt

def test_gelingen_alle_bleibt_es_gruen_und_fertig(browser, server_modul, werk, tmp_path):
    werk()
    mappe = _mappe(tmp_path)
    g = _fahre(browser, server_modul, mappe)
    assert g["zeichen"] == "fertig" and "bestanden" in g["klassen"], g
    assert g["satz"] == "3 Bilder eingetragen", g
    assert g["stand"].startswith("3 Bilder ansehen") and len(_bilder(mappe)) == 3, g
    assert g["api"]["ergebnis"]["error"] is None and g["api"]["ergebnis"]["status"] == "ok"
    assert not g["api"]["ergebnis"].get("varianten_gescheitert")


@pytest.mark.parametrize("gescheitert", [False, True], ids=["ohne-fehlschlag", "mit-fehlschlag"])
def test_angehalten_bleibt_angehalten_und_verschweigt_den_fehlschlag_nicht(
        browser, server_modul, werk, tmp_path, gescheitert):
    w = werk([ERSTE] if gescheitert else [], halt_bei=MITTLERE)
    mappe = _mappe(tmp_path)
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse) as tab:
        _starte(tab)
        assert w.erreicht.wait(30)
        tab.warte_auf("!document.getElementById('abbrechen').hidden && !!gesehenerLauf")
        tab.werte("document.getElementById('abbrechen').scrollIntoView({block: 'center'})")
        tab.klicke("#abbrechen")
        ende = time.monotonic() + 15
        while not _api(adresse)["abbruch_verlangt"]:
            assert time.monotonic() < ende, "der Abbruch kam nie an"
            time.sleep(0.05)
        w.weiter.set()
        g = _bis_zum_ende(tab, adresse)
    n = len(_bilder(mappe))
    assert g["zeichen"] == "angehalten" and "nicht-gemessen" in g["klassen"], g
    assert g["gruen"] == 0 and g["knoten"] != "fertig", g
    assert g["satz"].startswith(f"Angehalten — {n} Bild"), g
    assert "1 Variante nicht begonnen" in g["satz"], g
    assert ("1 Variante fehlgeschlagen" in g["satz"]) is gescheitert, g
    # Der Grund steht hinter der gescheiterten Variante, nicht hinter der nicht begonnenen.
    assert g["satz"].endswith("1 Variante fehlgeschlagen — render: " + GRUND) is gescheitert, g
    assert "fehlgeschlagen" not in g["stand"], g


# ------------------------------------------------------------- Satz 4: «Erledigt:» und Mappe

def _erledigt(fertige: list) -> str:
    return "Erledigt: " + ", ".join(
        k["knotenart"] + (" (aus dem Speicher)" if k["aus_cache"] else "")
        for k in fertige if k["status"] == "ok")


@pytest.fixture(params=[False, True], ids=["ohne Halt", "die Seite sah den Schritt davor"])
def zwischenstand(request, server_modul, monkeypatch):  # noqa: F811
    """Erzwingt den Zwischenstand, der sonst nur unter Last vorkommt (A1414): Die zweite Variante rechnet
    erst weiter, wenn die Seite sie bei einem Schritt VOR dem Bild gesehen hat. Bis zum nächsten Nachsehen,
    eine Sekunde später, zeigt die Seite dann weniger, als der Server schon weiss."""
    if not request.param:
        return
    gesehen, melde, sicht = threading.Event(), server_modul.Laufstand.melde, server_modul.Laufstand.sicht

    def haelt(lauf, ereignis):
        melde(lauf, ereignis)
        if (ereignis.get("art"), ereignis.get("knotenart")) == ("knoten_beginnt", "multipass") \
                and (lauf.variante or {}).get("nummer") == 2:
            assert gesehen.wait(20), "die Seite sah nie nach"

    def merkt(lauf):
        stand = sicht(lauf)
        if stand["laeuft"] and stand["knotenart"] == "multipass" and stand["variante"]["nummer"] == 2:
            gesehen.set()
        return stand

    monkeypatch.setattr(server_modul.Laufstand, "melde", haelt)
    monkeypatch.setattr(server_modul.Laufstand, "sicht", merkt)


def test_unter_erledigt_stehen_nur_gelungene_schritte(
        browser, server_modul, werk, tmp_path, zwischenstand):
    w = werk([ERSTE], halt_bei=MITTLERE)
    with _Flaeche(server_modul, _mappe(tmp_path)) as adresse, _Offen(browser, adresse) as tab:
        _starte(tab)
        assert w.erreicht.wait(30)
        # WAEHREND DES LAUFS: Die erste Variante ist gescheitert, die zweite rechnet.
        # Der Server steht jetzt im Bildschritt still. Die Seite fragt jede Sekunde nach; verglichen wird
        # erst, wenn sie diesen Schritt zeigt, sonst gilt ihr Stand von vorher (A1414).
        tab.warte_auf("/^render .*Variante 2 von 3/.test("
                      "document.getElementById('laufknoten').textContent)")
        waehrend, api = tab.werte(_LESE), _api(adresse)
        assert any(k["status"] == "fehler" for k in api["fertige"])
        assert waehrend["fertige"] == _erledigt(api["fertige"])
        assert "render" not in waehrend["fertige"], waehrend
        w.weiter.set()
        # DANACH: der ganze Lauf, nicht der Stand des letzten Nachsehens.
        nachher, api = _bis_zum_ende(tab, adresse), _api(adresse)
        assert nachher["fertige"] == _erledigt(api["fertige"])
        assert len(re.findall(r"\brender\b", nachher["fertige"])) == 2, nachher


def test_erledigt_zeigt_nie_die_schritte_des_laufs_davor(browser, server_modul, werk, tmp_path):
    """Ein Lauf ohne gelungenen Schritt laesst die Zeile leer, nicht auf dem alten Stand."""
    werk()
    with _Flaeche(server_modul, _mappe(tmp_path)) as adresse, _Offen(browser, adresse) as tab:
        _starte(tab, 1)
        _bis_zum_ende(tab, adresse)
        tab.werte("""zeigeLauf({laeuft: false, fehler: null, fertige:
            [{knotenart: 'geometrie', status: 'fehler', aus_cache: false}],
            ergebnis: {vermerkt: 0, error: 'geometrie: fehlt', status: 'fehler'}})""")
        assert tab.werte(_LESE)["fertige"] == ""


@contextlib.contextmanager
def _lauf_in_a_offen_ist_b(browser, server_modul, w, tmp_path, b_name="Haus B"):
    a, b = _mappe(tmp_path / "eins"), _mappe(tmp_path / "zwei", b_name)
    with _Flaeche(server_modul, a) as adresse, _Offen(browser, adresse) as tab:
        _starte(tab)
        assert w.erreicht.wait(30)
        tab.warte_auf("!!laufUhr")
        _oeffne(tab, b)
        w.weiter.set()
        yield tab, adresse, a, b


def _oeffne(tab, mappe, nachgestellt: str = "") -> None:
    tab.werte(f"document.getElementById('ordner').value = {json.dumps(str(mappe) + nachgestellt)};"
              "oeffnen()")
    tab.warte_auf(f"offeneMappe === {json.dumps(str(mappe) + nachgestellt)} && "
                  "/Bild/.test(document.getElementById('stand').textContent)")


@pytest.mark.parametrize("b_name", ["Haus B", "Haus A"], ids=["anderer-name", "gleicher-name"])
def test_der_schlusssatz_nennt_die_mappe_zu_der_er_gehoert(
        browser, server_modul, werk, tmp_path, b_name):
    w = werk([ERSTE], halt_bei=MITTLERE)
    with _lauf_in_a_offen_ist_b(browser, server_modul, w, tmp_path, b_name) as (tab, adresse, a, b):
        g = _bis_zum_ende(tab, adresse)
        _ist_rot(g)
        assert g["satz"].startswith(
            "In der anderen Mappe «Haus A»: 2 Bilder eingetragen, 1 Variante fehlgeschlagen"), g
        assert g["stand"].startswith("Lauf in der anderen Mappe «Haus A» fehlgeschlagen. "
                                     f"Offen ist «{b_name}»: 0 Bilder, 0 Läufe"), g
        assert str(tmp_path) not in g["stand"] + g["satz"], "ein Plattenpfad steht auf der Seite"
        # ZURUECK ZU HAUS A: Der Satz gehoert jetzt zur offenen Mappe und braucht keinen Namen.
        _oeffne(tab, a)
        zurueck = tab.werte(_LESE)
        assert zurueck["satz"].startswith("2 Bilder eingetragen, 1 Variante fehlgeschlagen"), zurueck


def test_auch_der_gelungene_lauf_nennt_seine_mappe(browser, server_modul, werk, tmp_path):
    w = werk(halt_bei=MITTLERE)
    with _lauf_in_a_offen_ist_b(browser, server_modul, w, tmp_path) as (tab, adresse, _a, _b):
        g = _bis_zum_ende(tab, adresse)
        assert g["zeichen"] == "fertig", g
        assert g["satz"] == "In der anderen Mappe «Haus A»: 3 Bilder eingetragen", g


def test_dieselbe_mappe_anders_geschrieben_ist_keine_andere(browser, server_modul, werk, tmp_path):
    werk([ERSTE])
    a = _mappe(tmp_path)
    with _Flaeche(server_modul, a) as adresse, _Offen(browser, adresse) as tab:
        _oeffne(tab, a, "/")
        _starte(tab)
        g = _bis_zum_ende(tab, adresse)
        assert "anderen Mappe" not in g["satz"] + g["stand"], g
        # Und wer sie erst danach anders schreibt, liest dasselbe.
        _oeffne(tab, a)
        assert "anderen Mappe" not in tab.werte(_LESE)["satz"]
